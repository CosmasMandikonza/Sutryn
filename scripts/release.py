"""Single-VM receiver. Install with data.py outside the incoming release tree."""
import argparse
import base64
import hashlib
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import sys
import tarfile
import tempfile
import time
import urllib.request

from data import backend_mount, backup, run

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


def authenticated_bundle(sha, destination):
    """Bind GitHub environment approval to this transfer before touching Docker."""
    challenge = secrets.token_hex(32)
    print(challenge, flush=True)
    line = sys.stdin.buffer.readline(4096)
    match = re.fullmatch(rb"([a-f0-9]{64}) ([a-f0-9]{40}) ([1-9][0-9]{0,10}) ([a-f0-9]{64}) ([A-Za-z0-9+/=]+)\n", line)
    if not match or match[1].decode() != challenge or match[2].decode() != sha:
        raise ValueError("Invalid signed release header")
    with tempfile.NamedTemporaryFile() as signature:
        signature.write(base64.b64decode(match[5], validate=True))
        signature.flush()
        run("ssh-keygen", "-Y", "verify", "-f", str(Path(__file__).with_name("allowed_signers")),
            "-I", "sutryn-production", "-n", "sutryn-release", "-s", signature.name,
            input=b" ".join(match.groups()[:4]), stdout=sys.stderr)
    remaining = int(match[3])
    disk = os.fstatvfs(destination.fileno())
    if remaining * 2 > disk.f_bavail * disk.f_frsize:
        raise ValueError("Insufficient staging space for the signed release")
    digest = hashlib.sha256()
    while remaining:
        chunk = sys.stdin.buffer.read(min(1024 * 1024, remaining))
        if not chunk:
            raise ValueError("Incomplete signed release")
        destination.write(chunk)
        digest.update(chunk)
        remaining -= len(chunk)
    if digest.hexdigest() != match[4].decode() or sys.stdin.buffer.read(1):
        raise ValueError("Release content mismatch")
    destination.seek(0)


def read_bundle(root, sha, stream):
    releases = root / "releases"
    releases.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=releases) as tmp:
        stage = Path(tmp)
        expected = {"compose.yaml", "compose.https.yaml", "image-ids", "images.tar.gz"}
        with tarfile.open(fileobj=stream, mode="r|") as bundle:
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


def preflight(root, sha):
    cmd = select(root, sha)
    config = json.loads(output(*cmd, "config", "--format", "json"))
    services = config["services"]
    if set(services) != set(SERVICES):
        raise ValueError("Unexpected release services")
    for service, expected in image_ids(root / "releases" / sha):
        image = services[service]["image"]
        if image != f"sutryn-{service}:{sha}" or output("docker", "image", "inspect", "-f", "{{.Id}}", image) != expected:
            raise ValueError(f"Unverified image for {service}")
        if services[service].get("network_mode") == "host" or (service != "proxy" and services[service].get("ports")):
            raise ValueError(f"Unexpected network exposure for {service}")
    ports = services["proxy"]["ports"]
    local = [p for p in ports if p["target"] == 8080 and p.get("host_ip") == "127.0.0.1" and p["protocol"] == "tcp"]
    tls = [p for p in ports if p["target"] == 443 and p["published"] == "443" and p["protocol"] == "tcp"
           and p.get("host_ip") not in (None, "", "0.0.0.0", "::")]
    enabled = (root / "enable-https").is_file()
    if len(local) != 1 or len(tls) != int(enabled) or len(ports) != 1 + int(enabled):
        raise ValueError("Unapproved proxy listening address")
    mount = [m for m in services["backend"]["volumes"] if m["target"] == "/data"]
    if len(mount) != 1 or mount[0]["type"] != "volume" or mount[0]["source"] != "app_data":
        raise ValueError("Unexpected backend data mount")
    return config["volumes"]["app_data"]["name"]


def activate(root, sha):
    preflight(root, sha)
    cmd = select(root, sha)
    up = [*cmd, "up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "120"]
    run(*up, "backend", "frontend")
    # Exercise the deployed ORM against the migrated file before admitting traffic.
    run(*cmd, "exec", "-T", "backend", "python", "-c",
        "from app.db import get_engine; from app.models import Case, VideoAsset; "
        "from sqlmodel import Session, select; "
        "s=Session(get_engine()); s.exec(select(Case).limit(1)).first(); "
        "s.exec(select(VideoAsset).limit(1)).first(); s.close()")
    run(*up, "proxy")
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
    with temporary.open("w") as out:
        json.dump(value, out)
        out.write("\n")
        out.flush()
        os.fsync(out.fileno())
    temporary.replace(path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def release(root, command, sha, stream):
    statefile = root / "state.json"
    state = json.loads(statefile.read_text()) if statefile.exists() else {}
    current = state.get("current")
    journal = root / "pending.json"
    if journal.exists():
        pending = json.loads(journal.read_text())
        interrupted = pending["target"]
        recovery = current or interrupted
        volume = preflight(root, recovery)
        if pending.get("volume", volume) != volume or (current and volume not in output("docker", "volume", "ls", "-q").splitlines()):
            raise ValueError("Interrupted release requires its original data volume")
        backend_mount(select(root, recovery), volume)
        if current:
            activate(root, current)
            journal.unlink()
        else:
            run(*select(root, interrupted), "stop")
    if command == "receive":
        read_bundle(root, sha, stream)
    elif command == "rollback":
        sha = state.get("previous")
        if not sha:
            raise ValueError("No previously verified release")
    volume = preflight(root, sha)
    existing = volume in output("docker", "volume", "ls", "-q").splitlines()
    if current:
        prior_volume = preflight(root, current)
        if volume != prior_volume or not existing or not backend_mount(select(root, current), volume):
            raise ValueError("Verify the existing release and mounted data volume before updating")
    elif existing and not journal.exists():
        raise ValueError("First release requires a fresh volume; import existing data through restore")
    if sha == current:
        activate(root, sha)
        return
    atomic_json(journal, {"target": sha, "volume": volume})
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
            try:
                activate(root, current)
            except Exception:
                run(*select(root, current), "stop", "proxy", "backend")
                raise
            journal.unlink()
        else:
            run(*select(root, sha), "stop")
        raise
    journal.unlink()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/srv/sutryn"))
    parser.add_argument("command", choices=("receive", "rollback", "ssh"))
    parser.add_argument("sha", nargs="?")
    args = parser.parse_args()
    remote = args.command == "ssh"
    if remote:
        match = re.fullmatch(r"receive ([0-9a-f]{40})", os.environ.get("SSH_ORIGINAL_COMMAND", ""))
        if not match:
            parser.error("This key accepts only a CI release")
        args.command, args.sha = "receive", match[1]
    if args.command == "receive" and not SHA.fullmatch(args.sha or ""):
        parser.error("Expected a full lowercase commit SHA")
    root = args.root.resolve(strict=True)
    if not (root / "server.env").is_file():
        parser.error("Missing operator-managed server.env")

    def locked_release(stream):
        with (root / "deploy.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            release(root, args.command, args.sha, stream)

    if remote:
        with tempfile.TemporaryFile(dir=root) as verified:
            signal.alarm(600)
            authenticated_bundle(args.sha, verified)
            signal.alarm(0)
            locked_release(verified)
    else:
        locked_release(sys.stdin.buffer)


if __name__ == "__main__":
    main()
