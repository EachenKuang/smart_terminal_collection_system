#!/usr/bin/env python3
"""Check that a recipient has the complete local delivery package."""

from __future__ import annotations

import json
import hashlib
import re
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILLS = [
    "smart-terminal-collection",
    "discover-terminal-candidates",
    "collect-terminal-basics",
    "export-terminal-basic-excel",
    "quarterly-highlight-voting",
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
        skill_file = skill_dir / "SKILL.md"
        if skill_file.is_file():
            for target in re.findall(r"\]\(([^)#]+)", skill_file.read_text(encoding="utf-8")):
                if "://" not in target and not (skill_dir / target).is_file():
                    errors.append(f"Broken Skill reference {skill}/{target}")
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
    template_copies = [
        template,
        ROOT / ".workbuddy/skills/collect-terminal-basics/assets/cn_terminal_basic_template.xlsx",
        ROOT / ".workbuddy/skills/export-terminal-basic-excel/assets/cn_terminal_basic_template.xlsx",
    ]
    if all(path.is_file() for path in template_copies):
        hashes = {hashlib.sha256(path.read_bytes()).hexdigest() for path in template_copies}
        if len(hashes) != 1:
            errors.append("Excel template copies have drifted")
    defaults = ROOT / "config" / "defaults.json"
    try:
        json.loads(defaults.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"Invalid defaults.json: {exc}")

    official_domain_copies = [
        ROOT / "reference-data" / "official-domains-cn.json",
        ROOT / ".workbuddy" / "skills" / "discover-terminal-candidates" / "assets" / "official-domains-cn.json",
        ROOT / ".workbuddy" / "skills" / "collect-terminal-basics" / "assets" / "official-domains-cn.json",
    ]
    registries = []
    for path in official_domain_copies:
        try:
            registries.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"Invalid official-domain registry {path}: {exc}")
    if len(registries) == len(official_domain_copies) and any(item != registries[0] for item in registries[1:]):
        errors.append("Official-domain registry copies have drifted")

    if errors:
        print("BOOTSTRAP_FAILED")
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    voting_scripts = ROOT / ".workbuddy" / "skills" / "quarterly-highlight-voting" / "scripts"
    for name in ["validate_voting.py", "consolidate_rounds.py"]:
        if not (voting_scripts / name).is_file():
            errors.append(f"Missing voting script {name}")
    manifest = ROOT / "dist" / "MANIFEST.sha256"
    if manifest.is_file():
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            expected, name = line.split(maxsplit=1)
            package = ROOT / "dist" / name.strip()
            if not package.is_file() or hashlib.sha256(package.read_bytes()).hexdigest() != expected:
                errors.append(f"Package checksum mismatch: {name.strip()}")
    if errors:
        print("BOOTSTRAP_FAILED")
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print("BOOTSTRAP_OK skills=5 template=valid official_domains=aligned voting=available python=compatible")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
