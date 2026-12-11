"""Cold backups and non-overwriting restores for the Compose application volume."""
import argparse
import json
import os
import re
import subprocess
import tarfile
import tempfile
import uuid
from pathlib import Path


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def backup(compose, archive, *, restart=True):
    """Stop the sole SQLite/media writer and atomically publish a complete archive."""
    if archive.exists():
        raise ValueError(f"Archive already exists: {archive}")
    running = run(*compose, "ps", "--status", "running", "-q", "backend", capture_output=True).stdout.strip()
    if running:
        run(*compose, "stop", "backend")
    try:
        with tempfile.NamedTemporaryFile(dir=archive.parent) as tmp:
            run(*compose, "run", "--no-deps", "--rm", "-T", "backend",
                "sh", "-ec", "test -s /data/sutryn.db && tar -C /data -czf - .", stdout=tmp)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, archive)
    finally:
        if running and restart:
            run(*compose, "start", "backend")


def restore(compose, archive, volume):
    """Extract a private, operator-supplied backup into a fresh named volume."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]+", volume):
        raise ValueError("Invalid recovery volume name")
    volumes = run("docker", "volume", "ls", "--format", "{{.Name}}", capture_output=True, text=True).stdout.splitlines()
    if volume in volumes:
        raise ValueError(f"Restore requires an unused volume name: {volume}")
    with tarfile.open(archive, "r:gz") as contents:
        names = set()
        for entry in contents:
            path = Path(entry.name)
            if path.is_absolute() or ".." in path.parts or not (entry.isdir() or entry.isfile()):
                raise ValueError(f"Unsupported archive entry: {entry.name}")
            names.add(str(path))
        if "sutryn.db" not in names:
            raise ValueError("Backup lacks sutryn.db")
    config = json.loads(run(*compose, "config", "--format", "json", capture_output=True).stdout)
    image = config["services"]["backend"]["image"]
    claim = uuid.uuid4().hex
    label = "org.sutryn.restore"
    run("docker", "volume", "create", "--label", f"{label}={claim}",
        "--label", f"com.docker.compose.project={config['name']}",
        "--label", "com.docker.compose.volume=app_data", volume)
    owner = run("docker", "volume", "inspect", "-f", '{{index .Labels "org.sutryn.restore"}}',
                volume, capture_output=True, text=True).stdout.strip()
    if owner != claim:
        raise ValueError(f"Recovery volume name already claimed: {volume}")
    with archive.open("rb") as stream:
        run("docker", "run", "-i", "--rm", "--network", "none", "--cap-drop", "ALL",
            "-v", f"{volume}:/data", image, "sh", "-ec",
            "test -z \"$(ls -A /data)\" && tar -C /data --no-same-owner -xzf -", stdin=stream)
    run("docker", "run", "--rm", "--network", "none", "-v", f"{volume}:/data:ro", image,
        "python", "-c", "import sqlite3; db=sqlite3.connect('file:/data/sutryn.db?mode=ro', uri=True); "
        "assert db.execute('pragma integrity_check').fetchall() == [('ok',)]")
    print(f"Validated recovery volume {volume}. Select it using SUTRYN_DATA_VOLUME.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("backup").add_argument("archive", type=Path)
    recover = sub.add_parser("restore")
    recover.add_argument("archive", type=Path)
    recover.add_argument("new_volume")
    args = parser.parse_args()
    if args.command == "backup":
        backup(["docker", "compose"], args.archive)
    else:
        restore(["docker", "compose"], args.archive, args.new_volume)
