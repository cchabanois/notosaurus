"""The maps' atlas pinned: two Typst packages of its own repository
(https://github.com/cchabanois/notosaurus-atlas), notosaurus-atlas (today's world) and
notosaurus-atlas-history (the borders of past years, its map the present's given them), their
release pinned by LOCK (each one's version, its archive's URL and sha256: tools/atlas_fetch.py
writes it), their archives never committed. Each found
beside the other packages' archives (typst/) when shipped there (the add-on, the Docker images,
CI: `python -m notosaurus_core.atlas_lock` when they are built), else in the cache, downloaded
there once (fetch_locked); nothing downloaded when a figure is compiled (typst_packages.packages).
Only the standard library: the add-on's build runs it without the dependencies.
"""

import functools
import hashlib
import json
import os
import re
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import files
from .errors import AppError

ARCHIVES = Path(__file__).parent / "typst"  # typst_packages.ARCHIVES
ATLAS, HISTORY = "notosaurus-atlas", "notosaurus-atlas-history"
LOCK = ARCHIVES / "atlas.lock.json"
DOWNLOAD_S = 120


class PackagesUnavailable(AppError):
    """A locked package couldn't be downloaded, or wasn't the one locked (its sha256)."""

    status = 503


@dataclass(frozen=True)
class Locked:
    name: str
    version: str
    url: str
    sha256: str

    @property
    def file(self) -> str:
        return f"{self.name}-{self.version}.tar.gz"


def locked() -> dict[str, Locked]:
    """The packages LOCK pins, by their names."""
    entries = json.loads(LOCK.read_text(encoding="utf-8"))
    return {name: Locked(name, e["version"], e["url"], e["sha256"]) for name, e in entries.items()}


def is_locked(file: str) -> bool:
    """Whether a file is an archive of a locked package, at any version (an older one fetched
    once beside the others)."""
    return any(re.fullmatch(re.escape(name) + r"-\d+\.\d+\.\d+\.tar\.gz", file) for name in locked())


@functools.lru_cache(maxsize=32)
def _sha256(path: Path, mtime_ns: int, size: int) -> str:
    """A file's sha256, worked out once per version of it (its time and size in the key)."""
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _is_locked_one(path: Path, lock: Locked) -> bool:
    """Whether a file is the lock's archive: there, and its sha256 the lock's. Its name alone
    says nothing: two releases of one version (a candidate, then the release) have the same."""
    try:
        stat = path.stat()
    except FileNotFoundError:
        return False
    return _sha256(path, stat.st_mtime_ns, stat.st_size) == lock.sha256


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "notosaurus (figures_typst)"})
    with urllib.request.urlopen(request, timeout=DOWNLOAD_S) as response:
        return response.read()


def fetch(lock: Locked, folder: Path | None = None) -> Path:
    """A locked package's archive in `folder` (the cache's downloads/ when none), downloaded
    when it isn't there yet, or when the one there isn't the lock's (another release of that
    version, a file of the same name): its sha256 checked (PackagesUnavailable, nothing written, when it
    isn't the lock's or can't be downloaded), written aside then renamed, never seen half
    written by another process."""
    folder = folder or files.cache_dir("downloads")
    path = folder / lock.file
    if _is_locked_one(path, lock):
        return path
    try:
        raw = _download(lock.url)
    except (OSError, ValueError) as e:  # urllib's errors are OSErrors; a URL it can't read, ValueError
        raise PackagesUnavailable("figure.packages_unavailable") from e
    if hashlib.sha256(raw).hexdigest() != lock.sha256:
        raise PackagesUnavailable("figure.packages_unavailable")
    folder.mkdir(parents=True, exist_ok=True)
    handle, aside = tempfile.mkstemp(prefix=f".{lock.file}-", dir=folder)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(raw)
        # readable by every user, as an archive of the package is (mkstemp's are its owner's
        # only): the Docker images fetch it as root, run as another user
        os.chmod(aside, 0o644)
        os.replace(aside, path)
    finally:
        Path(aside).unlink(missing_ok=True)
    return path


def fetch_locked(folder: Path | None = None) -> list[Path]:
    """Every locked package's archive in `folder` (fetch)."""
    return [fetch(lock, folder) for lock in locked().values()]


def locked_archive(name: str = ATLAS) -> Path:
    """A locked package's archive: shipped beside the others when it is the lock's, else in the
    cache (fetched once)."""
    lock = locked()[name]
    shipped = ARCHIVES / lock.file
    return shipped if _is_locked_one(shipped, lock) else fetch(lock)


def locked_archives() -> list[Path]:
    """Every locked package's archive (locked_archive)."""
    return [locked_archive(name) for name in locked()]


if __name__ == "__main__":
    # The locked packages' archives put beside the others (typst/), so that what ships this
    # folder never downloads them
    for path in fetch_locked(ARCHIVES):
        print(path)
    sys.exit(0)
