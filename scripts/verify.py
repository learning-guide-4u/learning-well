"""Check the integrity of the project files.

python scripts/verify.py            compare local files with scripts/files.txt
python scripts/verify.py --update   rebuild scripts/files.txt from Git
"""

import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "scripts" / "files.txt"
SOURCE_FOLDERS = ("server/app", "server/tests", "client/src", "client/tests")
SKIPPED_NAMES = {".gitkeep", "package-lock.json", "files.txt"}


def checksum(path: Path) -> str:
    """Hash a file, ignoring line-ending, BOM and trailing newline differences."""
    content = path.read_bytes().removeprefix(b"\xef\xbb\xbf")
    content = content.replace(b"\r\n", b"\n").rstrip(b"\n")
    return hashlib.sha256(content).hexdigest()


def update() -> int:
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode("utf-8")
    names = [n for n in listed.split("\0") if n and Path(n).name not in SKIPPED_NAMES]
    lines = [f"{checksum(ROOT / name)}  {name}" for name in sorted(names)]
    MANIFEST.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Listed {len(lines)} files.")
    return 0


def verify() -> int:
    expected: dict[str, str] = {}
    for line in MANIFEST.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            expected[name] = digest

    problems = []
    for name, digest in expected.items():
        path = ROOT / name
        if not path.is_file():
            problems.append(f"MISSING    {name}")
        elif checksum(path) != digest:
            problems.append(f"DIFFERENT  {name}")

    for folder in SOURCE_FOLDERS:
        for path in sorted((ROOT / folder).rglob("*")):
            name = path.relative_to(ROOT).as_posix()
            ignored = path.name in SKIPPED_NAMES or "__pycache__" in path.parts
            if path.is_file() and not ignored and name not in expected:
                problems.append(f"EXTRA      {name}")

    if problems:
        print("\n".join(problems))
        print(f"\n{len(problems)} problem(s) found.")
        return 1
    print(f"All {len(expected)} files match.")
    return 0


if __name__ == "__main__":
    sys.exit(update() if "--update" in sys.argv[1:] else verify())
