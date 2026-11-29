"""The maps' atlas pinned: a Typst package of its own repository
(https://github.com/cchabanois/notosaurus-atlas), its release pinned by LOCK (its version, its
archive's URL and sha256: tools/atlas_fetch.py writes it), its archive never committed. Found
beside the other packages' archives (typst/) when shipped there (the add-on, the Docker images,
CI: `python -m notosaurus_core.atlas_lock` when they are built), else in the cache, downloaded
there once (fetch_locked); nothing downloaded when a figure is compiled (figures_typst.packages).
Only the standard library: the add-on's build runs it without the dependencies.
"""

import hashlib
import json
import os
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import files
from .errors import AppError

ARCHIVES = Path(__file__).parent / "typst"  # figures_typst.ARCHIVES
ATLAS = "notosaurus-atlas"
LOCK = ARCHIVES / "atlas.lock.json"
DOWNLOAD_S = 120


class PackagesUnavailable(AppError):
    """The locked atlas couldn't be downloaded, or wasn't the one locked (its sha256)."""

    status = 503


@dataclass(frozen=True)
class Locked:
    version: str
    url: str
    sha256: str

    @property
    def file(self) -> str:
        return f"{ATLAS}-{self.version}.tar.gz"


def locked() -> Locked:
    """The atlas's release LOCK pins."""
    entry = json.loads(LOCK.read_text(encoding="utf-8"))[ATLAS]
    return Locked(entry["version"], entry["url"], entry["sha256"])


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "notosaurus (figures_typst)"})
    with urllib.request.urlopen(request, timeout=DOWNLOAD_S) as response:
        return response.read()


def fetch_locked(folder: Path | None = None) -> Path:
    """The locked atlas's archive in `folder` (the cache's downloads/ when none), downloaded
    when it isn't there yet: its sha256 checked (PackagesUnavailable, nothing written, when it
    isn't the lock's or can't be downloaded), written aside then renamed, never seen half
    written by another process."""
    lock = locked()
    folder = folder or files.cache_dir("downloads")
    path = folder / lock.file
    if path.is_file():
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


def locked_archive() -> Path:
    """The locked atlas's archive: shipped beside the others, else in the cache (fetched once)."""
    shipped = ARCHIVES / locked().file
    return shipped if shipped.is_file() else fetch_locked()


if __name__ == "__main__":
    # The locked atlas's archive put beside the others (typst/), so that what ships this folder
    # never downloads it
    print(fetch_locked(ARCHIVES))
    sys.exit(0)
