#!/usr/bin/env python3
"""Run an offline end-to-end example without web access or model calls."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo-run"


def run(*parts: str) -> None:
    command = [sys.executable, *parts]
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
        raise SystemExit(result.returncode)
    if result.stdout.strip():
        print(result.stdout.strip())


def main() -> int:
    output = DEMO / "output" / "cn_terminal_basic_2026-07-01_to_2026-07-31.xlsx"
    run(
        str(ROOT / ".workbuddy/skills/discover-terminal-candidates/scripts/validate_candidates.py"),
        str(DEMO / "candidate-list.json"),
        "--request",
        str(DEMO / "collection-request.json"),
    )
    run(
        str(ROOT / ".workbuddy/skills/smart-terminal-collection/scripts/workflow.py"),
        "approve",
        "--run-dir",
        str(DEMO),
        "--all-formal",
        "--reviewer",
        "demo_reviewer",
    )
    run(
        str(ROOT / ".workbuddy/skills/collect-terminal-basics/scripts/validate_basics.py"),
        str(DEMO / "terminal-basic.json"),
        str(DEMO / "field-observations.json"),
        "--approval",
        str(DEMO / "candidate-approval.json"),
        "--candidate-list",
        str(DEMO / "candidate-list.json"),
        "--output",
        str(DEMO / "validation.json"),
    )
    run(
        str(ROOT / ".workbuddy/skills/export-terminal-basic-excel/scripts/export_excel.py"),
        str(DEMO / "terminal-basic.json"),
        "--reviews",
        str(DEMO / "field-reviews.json"),
        "--validation",
        str(DEMO / "validation.json"),
        "--output",
        str(output),
    )
    with zipfile.ZipFile(output) as workbook:
        required = {
            "xl/workbook.xml",
            "xl/worksheets/sheet2.xml",
            "xl/worksheets/sheet5.xml",
            "xl/tables/table1.xml",
        }
        if not required.issubset(workbook.namelist()):
            raise SystemExit("Generated workbook is missing required parts")
    print(f"DEMO_OK workbook={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
