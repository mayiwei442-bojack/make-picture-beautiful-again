"""Install one or more built MPBA archives into Codex's user Skill directory."""

import argparse
import json
import re
import stat
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

SKILL_IDS = {"poetic-frame", "spatial-echo", "reality-glitch", "memory-spectrum", "visual-odyssey"}
REQUIRED = {"SKILL.md", "style.json", "mpba_cli.py", "agents/openai.yaml", "shared/mpba/cli.py",
            "references/host-workflow.md", "pyproject.toml", "uv.lock"}
SAFE_SEGMENT = re.compile(r"[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*\Z")
RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\.|\Z)", re.IGNORECASE)
MAX_ARCHIVE_BYTES = 16 * 1024 * 1024


def install(archive_path: Path, target: Path) -> Path:
    with ZipFile(archive_path) as archive:
        members = archive.infolist()
        if not members or sum(member.file_size for member in members) > MAX_ARCHIVE_BYTES:
            raise ValueError("unsupported Skill archive size")
        paths = {}
        seen = set()
        for member in members:
            parts = member.filename.split("/")
            if (len(parts) < 2 or any(not SAFE_SEGMENT.fullmatch(part) or RESERVED.match(part) for part in parts)
                    or stat.S_ISLNK(member.external_attr >> 16) or member.filename.casefold() in seen):
                raise ValueError(f"invalid archive member {member.filename!r}")
            seen.add(member.filename.casefold())
            paths[PurePosixPath(*parts)] = member
        roots = {path.parts[0] for path in paths}
        if len(roots) != 1 or not roots <= SKILL_IDS:
            raise ValueError("archive must contain exactly one MPBA Skill")
        skill_id = roots.pop()
        files = {path.relative_to(skill_id): member for path, member in paths.items()}
        if not REQUIRED <= {str(path) for path in files}:
            raise ValueError("archive is missing required Skill files")
        config = json.loads(archive.read(files[PurePosixPath("style.json")]))
        if config.get("id") != skill_id:
            raise ValueError("Skill configuration does not match the archive directory")

        target = target.resolve()
        target.mkdir(parents=True, exist_ok=True)
        destination = target / skill_id
        if destination.resolve() != destination or destination.is_symlink():
            raise ValueError(f"installed path is a link: {destination}")
        if destination.exists():
            for name, member in files.items():
                copy = destination.joinpath(*name.parts)
                if copy.resolve() != copy or not copy.is_file() or copy.read_bytes() != archive.read(member):
                    raise ValueError(f"existing Skill differs: {destination}; install into a separate directory")
            return destination

        with TemporaryDirectory(prefix=".mpba-install-", dir=target) as staging:
            staged = Path(staging) / skill_id
            for name, member in files.items():
                copy = staged.joinpath(*name.parts)
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes(archive.read(member))
            staged.rename(destination)
        return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--skills-dir", type=Path, default=Path.home() / ".agents" / "skills")
    args = parser.parse_args()
    try:
        for path in args.archives:
            print(install(path, args.skills_dir))
    except (OSError, ValueError, BadZipFile) as error:
        parser.exit(2, f"{error}\n")
