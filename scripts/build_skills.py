import argparse
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared"))

from mpba.images import write_once
from mpba.skills import SKILL_IDS, load_skill


def build(root: Path, skill_id: str, output: Path) -> Path:
    skill = load_skill(root / "skills", skill_id)
    skill_path = Path("skills") / skill.id
    included = ["LICENSE", "pyproject.toml", "uv.lock",
                skill_path / "README.md", skill_path / "style.json", skill_path / "references/reference-study.md"]
    included.extend(path.relative_to(root) for path in sorted((root / "shared/mpba").glob("*.py")))
    launcher = (root / "scripts/mpba_cli.py").read_text(encoding="utf-8")
    launcher = launcher.replace("parents[1]", "parent").replace("main(ROOT)", f"main(ROOT, {skill.id!r})")
    output.mkdir(parents=True, exist_ok=True)
    path = output / f"{skill.id}-{skill.version}-p0.zip"
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for relative in included:
            archive.write(root / relative, Path(relative).as_posix())
        archive.writestr("mpba_cli.py", launcher)
        archive.writestr("README.md", "# MPBA P0 integration package\n\n"
                         "Install Python 3.11+ and uv. Run `uv sync --locked --no-dev` and "
                         "`uv run --locked --no-dev python mpba_cli.py check-installation`.\n"
                         "This package validates the standalone engine and contains no release SKILL.md.\n")
    write_once(path, buffer.getvalue())
    return path


def build_skill(root: Path, skill_id: str, output: Path) -> Path:
    skill = load_skill(root / "skills", skill_id)
    folder = root / "skills" / skill.id
    assets = {
        "SKILL.md": folder / "SKILL.md",
        "README.md": folder / "README.md",
        "style.json": folder / "style.json",
        "agents/openai.yaml": folder / "agents/openai.yaml",
        "LICENSE": root / "LICENSE",
        "pyproject.toml": root / "pyproject.toml",
        "uv.lock": root / "uv.lock",
        "references/host-workflow.md": root / "docs/skill-host-workflow.md",
    }
    assets.update({file.relative_to(folder).as_posix(): file for file in sorted((folder / "references").iterdir())
                   if file.is_file() and file.suffix in {".md", ".json"}})
    assets.update({file.relative_to(root).as_posix(): file for file in sorted((root / "shared/mpba").glob("*.py"))})
    launcher = (root / "scripts/mpba_cli.py").read_text(encoding="utf-8")
    launcher = launcher.replace("parents[1]", "parent").replace("main(ROOT)", f"main(ROOT, {skill.id!r}, standalone=True)")
    output.mkdir(parents=True, exist_ok=True)
    path = output / f"{skill.id}-{skill.version}-codex.zip"
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for relative, file in sorted(assets.items()):
            archive.write(file, f"{skill.id}/{relative}")
        archive.writestr(f"{skill.id}/mpba_cli.py", launcher)
    write_once(path, buffer.getvalue())
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build independent Codex Skill ZIPs")
    parser.add_argument("--skill", choices=SKILL_IDS)
    parser.add_argument("--p0", action="store_true", help="build legacy integration packages")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    builder = build if args.p0 else build_skill
    for selected in (args.skill,) if args.skill else SKILL_IDS:
        print(builder(ROOT, selected, args.output))
    if not args.p0:
        installer = args.output / "install_skill.py"
        data = (ROOT / "scripts/install_skill.py").read_bytes()
        if not installer.exists():
            write_once(installer, data)
        elif installer.read_bytes() != data:
            raise ValueError(f"use a fresh build directory rather than overwriting {installer.name}")
