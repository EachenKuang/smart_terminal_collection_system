from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".workbuddy/skills/smart-terminal-collection/scripts/workflow.py"
VALIDATE_CANDIDATES = ROOT / ".workbuddy/skills/discover-terminal-candidates/scripts/validate_candidates.py"
EXPORT = ROOT / ".workbuddy/skills/export-terminal-basic-excel/scripts/export_excel.py"


class WorkflowTests(unittest.TestCase):
    def run_command(self, *args: str, expected: int = 0) -> subprocess.CompletedProcess[str]:
        result = subprocess.run([sys.executable, *args], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(result.returncode, expected, msg=result.stdout + result.stderr)
        return result

    def test_init_is_stable_and_creates_approval_gate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            first = self.run_command(
                str(WORKFLOW), "init", "--start", "2026-07-01", "--end", "2026-07-31", "--output-root", directory
            )
            second = self.run_command(
                str(WORKFLOW), "init", "--start", "2026-07-01", "--end", "2026-07-31", "--output-root", directory
            )
            first_payload = json.loads(first.stdout)
            second_payload = json.loads(second.stdout)
            self.assertEqual(first_payload["run_id"], second_payload["run_id"])
            run_dir = Path(first_payload["run_dir"])
            self.assertTrue((run_dir / "candidate-list.json").is_file())
            self.assertFalse((run_dir / "candidate-approval.json").exists())

    def test_out_of_window_formal_candidate_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate-list.json"
            payload = json.loads((ROOT / "examples/demo-run/candidate-list.json").read_text(encoding="utf-8"))
            payload["candidates"][0]["announce_date_cn"] = "2026-06-15"
            payload["candidates"][0]["first_sale_date_cn"] = "2026-08-20"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(VALIDATE_CANDIDATES), str(path)], cwd=ROOT, text=True, capture_output=True
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("neither China announcement nor first-sale date", result.stdout)

    def test_export_keeps_six_sheet_template(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "demo.xlsx"
            self.run_command(
                str(EXPORT),
                str(ROOT / "examples/demo-run/terminal-basic.json"),
                "--reviews",
                str(ROOT / "examples/demo-run/field-reviews.json"),
                "--output",
                str(output),
            )
            with zipfile.ZipFile(output) as workbook:
                self.assertIn("xl/worksheets/sheet6.xml", workbook.namelist())
                main_sheet = workbook.read("xl/worksheets/sheet2.xml").decode("utf-8")
                self.assertIn("demo_phone_cn", main_sheet)
                review_sheet = workbook.read("xl/worksheets/sheet5.xml").decode("utf-8")
                self.assertNotIn("sample_phone_cn", review_sheet)


if __name__ == "__main__":
    unittest.main()
