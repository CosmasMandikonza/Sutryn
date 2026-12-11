"""Single-VM receiver. Install with data.py outside the incoming release tree."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request

from data import backup, run

SERVICES = ("backend", "frontend", "proxy")
SHA = re.compile(r"[0-9a-f]{40}")


def output(*cmd):
    return run(*cmd, capture_output=True, text=True).stdout.strip()


def compose(root, sha):
    args = ["docker", "compose", "--env-file", str(root / "server.env"),
            "-f", str(root / "releases" / sha / "compose.yaml")]
    # This flag is set locally by the operator, never by the CI bundle.
    if (root / "enable-https").is_file():
        args += ["-f", str(root / "releases" / sha / "compose.https.yaml")]
    return args


def select(root, sha):
    os.environ["SUTRYN_IMAGE_TAG"] = sha
    return compose(root, sha)


def read_bundle(root, sha):
    releases = root / "releases"
    releases.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=releases) as tmp:
        stage = Path(tmp)
        expected = {"compose.yaml", "compose.https.yaml", "image-ids", "images.tar.gz"}
        with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as bundle:
            for member in bundle:
                if member.name not in expected or not member.isfile():
                    raise ValueError("Unexpected bundle member")
                expected.remove(member.name)
                with (stage / member.name).open("xb") as dest:
                    shutil.copyfileobj(bundle.extractfile(member), dest)
        if expected:
            raise ValueError("Incomplete release bundle")
        final = releases / sha
        configs = ("compose.yaml", "compose.https.yaml", "image-ids")
        if final.exists():
            for name in configs:
                if (stage / name).read_bytes() != (final / name).read_bytes():
                    raise ValueError(f"Conflicting configuration for {sha}")
            # An approved SHA already installed locally always uses its original images.
            return
        run("docker", "image", "load", "-i", str(stage / "images.tar.gz"))
        (stage / "images.tar.gz").unlink()
        for service, expected_id in image_ids(stage):
            image = f"sutryn-{service}:{sha}"
            if output("docker", "image", "inspect", "-f",
                      '{{.Id}} {{index .Config.Labels "org.opencontainers.image.revision"}}', image) != f"{expected_id} {sha}":
                raise ValueError(f"Revision mismatch for {service}")
        stage.rename(final)


def image_ids(directory):
    ids = (directory / "image-ids").read_text().splitlines()
    if len(ids) != len(SERVICES) or not all(re.fullmatch(r"sha256:[0-9a-f]{64}", i) for i in ids):
        raise ValueError("Invalid image ID manifest")
    return zip(SERVICES, ids)


def activate(root, sha):
    cmd = select(root, sha)
    run(*cmd, "up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "120")
    for service, expected in image_ids(root / "releases" / sha):
        container = output(*cmd, "ps", "-q", service)
        actual = output("docker", "inspect", "-f",
                        '{{.Image}} {{index .Config.Labels "org.opencontainers.image.revision"}}', container)
        if actual != f"{expected} {sha}":
            raise ValueError(f"Running image mismatch for {service}")
    address = output(*cmd, "port", "proxy", "8080")
    host, port = address.rsplit(":", 1)
    if host != "127.0.0.1" or not port.isdecimal():
        raise ValueError("Expected a loopback HTTP listener")
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=10) as response:
        health = json.load(response)
    if health.get("status") != "ok" or health.get("service") != "sutryn-backend":
        raise ValueError("Unexpected application health response")
    print(f"Verified all three running images and proxied health at {sha}", flush=True)


def atomic_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value) + "\n")
    temporary.replace(path)


def release(root, command, sha):
    statefile = root / "state.json"
    state = json.loads(statefile.read_text()) if statefile.exists() else {}
    current = state.get("current")
    journal = root / "pending.json"
    if journal.exists():
        interrupted = json.loads(journal.read_text())["target"]
        if current:
            activate(root, current)
        else:
            run(*select(root, interrupted), "stop")
        journal.unlink()
    if command == "receive":
        read_bundle(root, sha)
    elif command == "rollback":
        sha = state.get("previous")
        if not sha:
            raise ValueError("No previously verified release")
    if sha == current:
        activate(root, sha)
        return
    atomic_json(journal, {"target": sha})
    try:
        if current:
            cmd = select(root, current)
            run(*cmd, "stop", "proxy")
            backups = root / "backups"
            backups.mkdir(exist_ok=True)
            backup(cmd, backups / f"{time.time_ns()}-{current}.tar.gz", restart=False)
        activate(root, sha)
        atomic_json(statefile, {"current": sha, "previous": current})
    except Exception:
        if current:
            activate(root, current)
        else:
            run(*select(root, sha), "stop")
        journal.unlink()
        raise
    journal.unlink()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/srv/sutryn"))
    parser.add_argument("command", choices=("receive", "rollback", "ssh"))
    parser.add_argument("sha", nargs="?")
    args = parser.parse_args()
    if args.command == "ssh":
        match = re.fullmatch(r"receive ([0-9a-f]{40})", os.environ.get("SSH_ORIGINAL_COMMAND", ""))
        if not match:
            parser.error("This key accepts only a CI release")
        args.command, args.sha = "receive", match[1]
    if args.command == "receive" and not SHA.fullmatch(args.sha or ""):
        parser.error("Expected a full lowercase commit SHA")
    root = args.root.resolve(strict=True)
    if not (root / "server.env").is_file():
        parser.error("Missing operator-managed server.env")
    with (root / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        release(root, args.command, args.sha)


if __name__ == "__main__":
    main()
