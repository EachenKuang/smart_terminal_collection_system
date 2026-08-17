#!/usr/bin/env python3
"""Package all WorkBuddy Skills as versioned .skill files."""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
EXPECTED_SKILLS = {
    "smart-terminal-collection",
    "discover-terminal-candidates",
    "collect-terminal-basics",
    "export-terminal-basic-excel",
    "quarterly-highlight-voting",
}
PACKAGE_DEPENDENCIES = {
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
INSTALL_PROFILES = {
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
FORBIDDEN_NAMES = {".env", "id_rsa", "id_ed25519"}
FORBIDDEN_SUFFIXES = {".key", ".pem", ".p12", ".pfx"}


def validate_skill(skill_dir: Path) -> None:
    skill_file = skill_dir / "SKILL.md"
    metadata = skill_dir / "agents" / "openai.yaml"
    if not skill_file.is_file() or not metadata.is_file():
        raise SystemExit(f"Invalid Skill directory: {skill_dir}")
    text = skill_file.read_text(encoding="utf-8")
    match = re.match(r"^---\nname:\s*([^\n]+)\ndescription:\s*([^\n]+)\n---\n", text)
    if not match:
        raise SystemExit(f"SKILL.md frontmatter must contain only name and description: {skill_file}")
    if match.group(1).strip() != skill_dir.name:
        raise SystemExit(f"Skill name mismatch: {skill_dir}")
    version_path = skill_dir / "VERSION.json"
    try:
        version = json.loads(version_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Invalid VERSION.json: {version_path}: {exc}") from exc
    if not re.fullmatch(r"\d+\.\d+\.\d+", str(version.get("version") or "")):
        raise SystemExit(f"Invalid semantic version in {version_path}")
    if version.get("contract_version") != "1.0":
        raise SystemExit(f"Unsupported contract version in {version_path}")


def package(skill_dir: Path) -> Path:
    validate_skill(skill_dir)
    output = DIST / f"{skill_dir.name}.skill"
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(skill_dir.rglob("*")):
            if path.is_dir() or "__pycache__" in path.parts or path.name == ".DS_Store":
                continue
            if path.is_symlink():
                raise SystemExit(f"Refusing to package symlink: {path}")
            if path.name in FORBIDDEN_NAMES or path.suffix.lower() in FORBIDDEN_SUFFIXES:
                raise SystemExit(f"Refusing to package secret-like file: {path}")
            relative = Path(skill_dir.name) / path.relative_to(skill_dir)
            info = zipfile.ZipInfo(str(relative), date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
            info.external_attr = mode << 16
            archive.writestr(info, path.read_bytes())
    with zipfile.ZipFile(output) as packaged:
        if packaged.testzip() is not None:
            raise SystemExit(f"Corrupt Skill package: {output}")
    return output


def main() -> int:
    DIST.mkdir(parents=True, exist_ok=True)
    sources = sorted((ROOT / ".workbuddy" / "skills").iterdir())
    source_names = {path.name for path in sources if path.is_dir()}
    if source_names != EXPECTED_SKILLS:
        missing = sorted(EXPECTED_SKILLS - source_names)
        extra = sorted(source_names - EXPECTED_SKILLS)
        raise SystemExit(f"Skill source set mismatch; missing={missing}, extra={extra}")
    packages = [package(path) for path in sources if path.is_dir()]
    lines = []
    for path in sorted(packages):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.name}")
    (DIST / "MANIFEST.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    project_text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    project_version = re.search(r'^version\s*=\s*"([^"]+)"', project_text, re.MULTILINE)
    if not project_version:
        raise SystemExit("pyproject.toml does not declare a project version")
    suite_version = project_version.group(1)
    release = {
        "suite_name": "smart-terminal-collection-system",
        "suite_version": suite_version,
        "contract_version": "1.0",
        "install_profiles": INSTALL_PROFILES,
        "packages": [
            {
                "name": path.stem,
                "version": json.loads(
                    (ROOT / ".workbuddy" / "skills" / path.stem / "VERSION.json").read_text(encoding="utf-8")
                )["version"],
                "filename": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "requires": PACKAGE_DEPENDENCIES[path.stem],
            }
            for path in sorted(packages)
        ],
    }
    (DIST / "release.json").write_text(
        json.dumps(release, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"PACKAGES_OK count={len(packages)} manifest={DIST / 'MANIFEST.sha256'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
