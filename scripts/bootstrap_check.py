#!/usr/bin/env python3
"""Check that a recipient has the complete local delivery package."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILLS = [
    "smart-terminal-collection",
    "discover-terminal-candidates",
    "collect-terminal-basics",
    "export-terminal-basic-excel",
]


def main() -> int:
    errors: list[str] = []
    if sys.version_info < (3, 9):
        errors.append("Python 3.9 or newer is required")
    for skill in SKILLS:
        skill_dir = ROOT / ".workbuddy" / "skills" / skill
        for relative in ["SKILL.md", "agents/openai.yaml"]:
            if not (skill_dir / relative).is_file():
                errors.append(f"Missing {skill}/{relative}")
    template = ROOT / "templates" / "excel" / "cn_terminal_basic_template.xlsx"
    if not template.is_file():
        errors.append("Missing standard Excel template")
    else:
        try:
            with zipfile.ZipFile(template) as workbook:
                required = {"xl/workbook.xml", "xl/worksheets/sheet2.xml", "xl/worksheets/sheet5.xml"}
                missing = required - set(workbook.namelist())
                if missing:
                    errors.append(f"Excel template is incomplete: {sorted(missing)}")
        except zipfile.BadZipFile:
            errors.append("Excel template is not a valid xlsx archive")
    defaults = ROOT / "config" / "defaults.json"
    try:
        json.loads(defaults.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"Invalid defaults.json: {exc}")

    if errors:
        print("BOOTSTRAP_FAILED")
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print("BOOTSTRAP_OK skills=4 template=valid python=compatible")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
