#!/usr/bin/env python3
"""Check that a recipient has the complete local delivery package."""

from __future__ import annotations

import argparse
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
EXPECTED_INSTALL_PROFILES = {
    "collection": [
        "smart-terminal-collection",
        "discover-terminal-candidates",
        "collect-terminal-basics",
        "export-terminal-basic-excel",
    ],
    "collection_and_voting": [
        "smart-terminal-collection",
        "discover-terminal-candidates",
        "collect-terminal-basics",
        "export-terminal-basic-excel",
        "quarterly-highlight-voting",
    ],
}
EXPECTED_DEPENDENCIES = {
    "smart-terminal-collection": [
        "discover-terminal-candidates",
        "collect-terminal-basics",
        "export-terminal-basic-excel",
    ],
    "discover-terminal-candidates": [],
    "collect-terminal-basics": [],
    "export-terminal-basic-excel": [],
    "quarterly-highlight-voting": [],
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit a machine-readable result")
    args = parser.parse_args()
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

    voting_scripts = ROOT / ".workbuddy" / "skills" / "quarterly-highlight-voting" / "scripts"
    for name in ["validate_voting.py", "consolidate_rounds.py"]:
        if not (voting_scripts / name).is_file():
            errors.append(f"Missing voting script {name}")
    manifest = ROOT / "dist" / "MANIFEST.sha256"
    expected_packages = {f"{skill}.skill" for skill in SKILLS}
    manifest_entries: dict[str, str] = {}
    if not manifest.is_file():
        errors.append("Missing dist/MANIFEST.sha256; run python3 scripts/package_skills.py")
    else:
        for line_number, line in enumerate(manifest.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            match = re.fullmatch(r"([0-9a-f]{64})\s{2}([^/\\]+\.skill)", line)
            if not match:
                errors.append(f"Invalid manifest line {line_number}")
                continue
            digest, name = match.groups()
            if name in manifest_entries:
                errors.append(f"Duplicate manifest entry: {name}")
                continue
            manifest_entries[name] = digest
        if set(manifest_entries) != expected_packages:
            errors.append(
                f"Manifest package set mismatch; missing={sorted(expected_packages - set(manifest_entries))}, "
                f"extra={sorted(set(manifest_entries) - expected_packages)}"
            )
        for name, expected in manifest_entries.items():
            package = ROOT / "dist" / name
            if not package.is_file():
                errors.append(f"Missing package: {name}")
                continue
            if hashlib.sha256(package.read_bytes()).hexdigest() != expected:
                errors.append(f"Package checksum mismatch: {name}")
                continue
            try:
                with zipfile.ZipFile(package) as archive:
                    corrupt = archive.testzip()
                    if corrupt:
                        errors.append(f"Corrupt package member: {name}/{corrupt}")
                    root = name.removesuffix(".skill")
                    members = set(archive.namelist())
                    for relative in ["SKILL.md", "VERSION.json", "agents/openai.yaml"]:
                        if f"{root}/{relative}" not in members:
                            errors.append(f"Package missing {root}/{relative}")
                    wrong_roots = sorted({member.split("/", 1)[0] for member in members if member} - {root})
                    if wrong_roots:
                        errors.append(f"Package has unexpected root entries {name}: {wrong_roots}")
                    skill_dir = ROOT / ".workbuddy" / "skills" / root
                    source_members = {
                        f"{root}/{path.relative_to(skill_dir)}": path
                        for path in skill_dir.rglob("*")
                        if path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts and path.name != ".DS_Store"
                    }
                    if members != set(source_members):
                        errors.append(f"Package contents do not match current source: {name}")
                    else:
                        changed = [member for member, path in source_members.items() if archive.read(member) != path.read_bytes()]
                        if changed:
                            errors.append(f"Package is stale for {name}: {changed[0]}")
            except zipfile.BadZipFile:
                errors.append(f"Package is not a valid zip archive: {name}")

    release_path = ROOT / "dist" / "release.json"
    if not release_path.is_file():
        errors.append("Missing dist/release.json; run python3 scripts/package_skills.py")
    else:
        try:
            release = json.loads(release_path.read_text(encoding="utf-8"))
            if release.get("suite_name") != "smart-terminal-collection-system":
                errors.append("release.json has an unexpected suite_name")
            project_text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
            project_version = re.search(r'^version\s*=\s*"([^"]+)"', project_text, re.MULTILINE)
            if not project_version or release.get("suite_version") != project_version.group(1):
                errors.append("release.json suite_version does not match pyproject.toml")
            if release.get("contract_version") != "1.0":
                errors.append("release.json has an unsupported contract_version")
            if release.get("install_profiles") != EXPECTED_INSTALL_PROFILES:
                errors.append("release.json install_profiles do not match the supported installation sets")
            release_packages = {item.get("filename"): item for item in release.get("packages", [])}
            if set(release_packages) != expected_packages:
                errors.append("release.json package set does not match the required Skills")
            for name, entry in release_packages.items():
                if manifest_entries and entry.get("sha256") != manifest_entries.get(name):
                    errors.append(f"release.json checksum does not match manifest: {name}")
                skill = name.removesuffix(".skill")
                try:
                    source_version = json.loads(
                        (ROOT / ".workbuddy" / "skills" / skill / "VERSION.json").read_text(encoding="utf-8")
                    )["version"]
                except (OSError, json.JSONDecodeError, KeyError):
                    source_version = None
                if entry.get("version") != source_version:
                    errors.append(f"release.json version does not match source: {name}")
                if entry.get("requires") != EXPECTED_DEPENDENCIES.get(skill):
                    errors.append(f"release.json dependencies do not match the supported Skill graph: {name}")
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"Invalid dist/release.json: {exc}")
    if errors:
        if args.json:
            print(json.dumps({"status": "failed", "error_count": len(errors), "errors": errors}, ensure_ascii=False, indent=2))
            return 1
        print("BOOTSTRAP_FAILED")
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    if args.json:
        print(
            json.dumps(
                {
                    "status": "ok",
                    "skill_count": len(SKILLS),
                    "template": "valid",
                    "official_domains": "aligned",
                    "voting": "available",
                    "python": "compatible",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print("BOOTSTRAP_OK skills=5 template=valid official_domains=aligned voting=available python=compatible")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
