#!/usr/bin/env python3
"""Run an offline end-to-end example without web access or model calls."""

from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo-run"


def run(*parts: str, expected_warning: str = "", warning_note: str = "") -> None:
    command = [sys.executable, *parts]
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
        raise SystemExit(result.returncode)
    output_lines = result.stdout.splitlines()
    warning_seen = False
    for line in output_lines:
        if expected_warning and expected_warning in line:
            warning_seen = True
            continue
        print(line)
    if expected_warning:
        if not warning_seen:
            raise SystemExit(f"Expected demo warning was not emitted: {expected_warning}")
        print(f"DEMO_NOTE {warning_note}")


def main() -> int:
    output = DEMO / "output" / "cn_terminal_basic_2026-07-01_to_2026-07-31.xlsx"
    request = json.loads((DEMO / "collection-request.json").read_text(encoding="utf-8"))
    (DEMO / "run-state.json").write_text(
        json.dumps(
            {
                "contract_version": "1.0",
                "run_id": request["run_id"],
                "phase": "candidate_discovery",
                "updated_at": None,
                "next_action": "Validate demo candidates and create demo approval.",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    run(
        str(ROOT / ".workbuddy/skills/discover-terminal-candidates/scripts/validate_candidates.py"),
        str(DEMO / "candidate-list.json"),
        "--request",
        str(DEMO / "collection-request.json"),
        expected_warning="brand is not in the official-domain registry",
        warning_note="离线样例品牌未登记是预期行为；真实任务仍需官网注册表或人工核验。",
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
    manifest = DEMO / "export-manifest.json"
    if not manifest.is_file():
        raise SystemExit("Demo export did not create export-manifest.json")
    voting_demo = ROOT / "examples" / "q3-voting-demo"
    validator = ROOT / ".workbuddy/skills/quarterly-highlight-voting/scripts/validate_voting.py"
    for round_name in ["round-1", "round-2", "round-3"]:
        run(str(validator), str(voting_demo / round_name / "voting-result.json"))
    run(
        str(ROOT / ".workbuddy/skills/quarterly-highlight-voting/scripts/consolidate_rounds.py"),
        str(voting_demo / "round-1/voting-result.json"),
        str(voting_demo / "round-2/voting-result.json"),
        str(voting_demo / "round-3/voting-result.json"),
        "--output",
        str(voting_demo / "output/consolidated-ranking.json"),
    )
    print(f"DEMO_OK workbook={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
