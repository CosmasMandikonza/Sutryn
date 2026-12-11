"""Exercise the SSH release signing protocol without credentials or a Docker daemon."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parent
SHA = "a" * 40


class ReleaseApproval(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for module in ("release.py", "data.py"):
            shutil.copyfile(SCRIPTS / module, self.root / module)
        for name in ("approved", "untrusted"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.root / name], check=True)
        pubkey = (self.root / "approved.pub").read_text()
        (self.root / "allowed_signers").write_text("sutryn-production " + pubkey)
        (self.root / "bundle").write_bytes(b"synthetic archive contents")
        (self.root / "peer.py").write_text(
            "import sys, tempfile\nfrom release import authenticated_bundle\n"
            "with tempfile.TemporaryFile() as dest:\n"
            "    authenticated_bundle(sys.argv[1], dest)\n"
            "    assert dest.read() == b'synthetic archive contents'\n"
        )

    def send(self, key="approved", sha=SHA, digest=None):
        bundle = self.root / "bundle"
        return subprocess.run(
            [sys.executable, SCRIPTS / "send-release.py", bundle, SHA,
             digest or hashlib.sha256(bundle.read_bytes()).hexdigest(), self.root / key,
             sys.executable, self.root / "peer.py", sha], capture_output=True, timeout=15,
        )

    def test_approved(self):
        result = self.send()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_wrong_signer(self):
        self.assertNotEqual(self.send(key="untrusted").returncode, 0)

    def test_wrong_commit(self):
        self.assertNotEqual(self.send(sha="b" * 40).returncode, 0)

    def test_artifact_digest_mismatch(self):
        self.assertNotEqual(self.send(digest="0" * 64).returncode, 0)


if __name__ == "__main__":
    unittest.main()
