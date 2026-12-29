"""Writes requirements*.txt: every package, ours and theirs, at an exact version, with the
SHA-256 of its files (pip and uv refuse any other file), for every system.

    python tools/lock_requirements.py             # after changing a requirements*.in
    python tools/lock_requirements.py --upgrade   # to raise the versions

A version is taken only once it is a week old: a package taken over is usually found out and
withdrawn within days. A security fix that can't wait, and it alone:

    python tools/lock_requirements.py --upgrade-package pillow --exclude-newer-package pillow=2026-12-29

Needs uv. The tests' files (-dev, -page, -anki) hold the app's own versions: what is tested is
what is installed.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEEK = "7 days"
# The app's first: the others are held to it
NAMES = ("requirements", "requirements-dev", "requirements-page", "requirements-anki")


def command(name: str, asked: list[str]) -> list[str]:
    held = [] if name == NAMES[0] else ["--constraints", f"{NAMES[0]}.txt"]
    return [
        *("uv", "pip", "compile", f"{name}.in", "--output-file", f"{name}.txt", *held),
        *("--universal", "--python-version", "3.13", "--generate-hashes", "--exclude-newer", WEEK),
        *("--custom-compile-command", "python tools/lock_requirements.py", "--no-config", "--quiet", *asked),
    ]


def main() -> None:
    for name in NAMES:
        subprocess.run(command(name, sys.argv[1:]), check=True, cwd=ROOT)


if __name__ == "__main__":
    main()
