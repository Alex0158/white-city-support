"""Offline deployment checks. Never start a Mailbox receiver."""
import os
from pathlib import Path
import subprocess
import sys
import unittest


def check_identity(handle):
    return subprocess.run(
        ["sh", "worker.sh", "--check"],
        cwd=Path(__file__).resolve().parents[1],
        env={"PATH": str(Path(sys.executable).parent) + os.pathsep + os.defpath,
             "AGENT_HANDLE": handle, "AGENT_SEED": "fictional-test-only"},
        text=True, capture_output=True, timeout=10,
    )


class CloudTests(unittest.TestCase):
    def test_wrong_seed_cannot_pass_the_cloud_identity_check(self):
        result = check_identity("whitecitysupport")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("address mismatch", result.stderr)
        self.assertNotIn("fictional-test-only", result.stdout + result.stderr)

    def test_wrong_handle_stops_before_the_seed_check(self):
        result = check_identity("fictional-other-agent")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("handle mismatch", result.stderr)

    def test_no_default_live_mode(self):
        result = subprocess.run(
            ["sh", "worker.sh"], cwd=Path(__file__).resolve().parents[1],
            env={}, text=True, capture_output=True, timeout=10,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--check", result.stderr)
        self.assertIn("--live", result.stderr)
