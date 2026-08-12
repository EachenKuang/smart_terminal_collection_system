#!/usr/bin/env python3
"""Package all WorkBuddy Skills as versioned .skill files."""

from __future__ import annotations

import hashlib
import re
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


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


def package(skill_dir: Path) -> Path:
    validate_skill(skill_dir)
    output = DIST / f"{skill_dir.name}.skill"
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(skill_dir.rglob("*")):
            if path.is_dir() or "__pycache__" in path.parts or path.name == ".DS_Store":
                continue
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
    packages = [package(path) for path in sources if path.is_dir()]
    lines = []
    for path in sorted(packages):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.name}")
    (DIST / "MANIFEST.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"PACKAGES_OK count={len(packages)} manifest={DIST / 'MANIFEST.sha256'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
