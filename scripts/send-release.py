"""Send a tested bundle over the restricted SSH channel from the approved CI job."""
import base64
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path


def send(bundle, sha, expected_digest, signing_key, transport):
    with bundle.open("rb") as data:
        digest = hashlib.file_digest(data, "sha256").hexdigest()
        if digest != expected_digest:
            raise ValueError("Downloaded artifact differs from the container job output")
        data.seek(0)
        size = bundle.stat().st_size
        with subprocess.Popen(transport, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as peer:
            try:
                challenge = peer.stdout.readline(100).strip()
                if len(challenge) != 64 or not all(c in b"0123456789abcdef" for c in challenge):
                    raise ValueError("Invalid release challenge")
                message = b" ".join([challenge, sha.encode(), str(size).encode(), digest.encode()])
                sig = subprocess.run(["ssh-keygen", "-Y", "sign", "-q", "-f", signing_key,
                                      "-n", "sutryn-release"], input=message, capture_output=True, check=True)
                peer.stdin.write(message + b" " + base64.b64encode(sig.stdout) + b"\n")
                shutil.copyfileobj(data, peer.stdin)
                peer.stdin.close()
                shutil.copyfileobj(peer.stdout, sys.stdout.buffer)
                if peer.wait():
                    raise RuntimeError("VM rejected the release")
            finally:
                if peer.poll() is None:
                    peer.kill()


if __name__ == "__main__":
    send(Path(sys.argv[1]), *sys.argv[2:5], sys.argv[5:])
