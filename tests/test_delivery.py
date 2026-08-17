from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / "scripts/bootstrap_check.py"


class DeliveryTests(unittest.TestCase):
    def test_bootstrap_supports_machine_readable_success(self) -> None:
        result = subprocess.run(
            [sys.executable, str(BOOTSTRAP), "--json"],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["skill_count"], 5)

    def test_release_declares_supported_installation_sets(self) -> None:
        release = json.loads((ROOT / "dist/release.json").read_text(encoding="utf-8"))
        self.assertEqual(
            release["install_profiles"]["collection"],
            [
                "smart-terminal-collection",
                "discover-terminal-candidates",
                "collect-terminal-basics",
                "export-terminal-basic-excel",
            ],
        )
        packages = {item["name"]: item for item in release["packages"]}
        self.assertEqual(
            packages["smart-terminal-collection"]["requires"],
            [
                "discover-terminal-candidates",
                "collect-terminal-basics",
                "export-terminal-basic-excel",
            ],
        )


if __name__ == "__main__":
    unittest.main()
