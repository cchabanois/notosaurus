"""The packages the figures are drawn with (tools/typst_packages.py ships them, atlas_lock.py
fetches the atlas's), unpacked once in the cache for Typst to read."""

import hashlib
import os
import re
import shutil
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import files
from .atlas_lock import is_locked, locked, locked_archives

HERE = Path(__file__).parent
ARCHIVES = HERE / "typst"  # <name>-<version>.tar.gz, as Typst Universe publishes them (tools/typst_packages.py)


# The maps' atlas, a repository of its own, its two packages pinned by its lock (atlas_lock:
# their archives never committed, fetched once). A change of them tried before it is released
# (the figure bench): NOTOSAURUS_ATLAS_DIR, a checkout of it, drawn with instead
ATLAS_DIR = "NOTOSAURUS_ATLAS_DIR"


def archives() -> list[Path]:
    """Every package's archive the figures are drawn with: the committed ones (Typst
    Universe's, ours: typst/), and the locked atlas's (an older one left beside them ignored)."""
    committed = [a for a in ARCHIVES.glob("*.tar.gz") if not is_locked(a.name)]
    return sorted([*committed, *locked_archives()], key=lambda a: a.name)


@dataclass(frozen=True)
class _AtlasDev:
    libs: dict[str, list[Path]]  # each locked package's code, the checkout's: its .typ files
    data: dict[str, Path]  # the archive each one's data is read from
    key: str  # what they hold: another key, another folder


def _atlas_dev(shipped: dict[str, Path]) -> _AtlasDev | None:
    """The atlas of NOTOSAURUS_ATLAS_DIR's checkout, when set: each package's code (its .typ
    files, packages/<name>/*.typ: its lib.typ and the files it imports, since 0.25.0 in several),
    on the data of its newest build (dist/, its tools/atlas.py's), else of the locked archive."""
    folder = os.environ.get(ATLAS_DIR)
    if not folder:
        return None
    libs = {name: sorted((Path(folder) / "packages" / name).glob("*.typ")) for name in shipped}
    if missing := [
        str(Path(folder) / "packages" / n / "lib.typ")
        for n, code in libs.items()
        if not any(f.name == "lib.typ" for f in code)
    ]:
        raise FileNotFoundError(f"{ATLAS_DIR}={folder}: no {', '.join(missing)} (a notosaurus-atlas checkout)")
    data = {}
    for name, archive in shipped.items():
        built = sorted(
            (
                a
                for a in Path(folder).glob(f"dist/{name}-*.tar.gz")
                if re.fullmatch(rf"{re.escape(name)}-[\d.]+\.tar\.gz", a.name)
            ),
            key=lambda a: a.stat().st_mtime_ns,
        )
        data[name] = built[-1] if built else archive
    held = b"".join(f.name.encode() + f.read_bytes() for code in libs.values() for f in code)
    stats = " ".join(f"{d.resolve()} {d.stat().st_size} {d.stat().st_mtime_ns}" for d in data.values())
    return _AtlasDev(libs, data, hashlib.sha256(held + stats.encode()).hexdigest())


def _as_locked(lib: str, versions: dict[str, str]) -> str:
    """A checkout's lib.typ importing the locked packages at their locked versions (the folders
    they are unpacked in)."""
    for name, version in versions.items():
        lib = re.sub(rf'"@preview/{re.escape(name)}:[\d.]+"', f'"@preview/{name}:{version}"', lib)
    return lib


def packages() -> Path:
    """The packages' folder Typst reads (preview/<name>/<version>/), unpacked from the
    archives once, in the cache: under a name made of the archives' own (the locked ones'
    sha256 too), so that a package changed is a new folder; written aside then renamed, never
    seen half unpacked. The atlas of NOTOSAURUS_ATLAS_DIR instead of the locked one when set
    (_atlas_dev), at the locked versions (the ones typst_rules/map.typ imports)."""
    every = archives()
    locks = locked()
    shipped = {name: next(a for a in every if a.name == lock.file) for name, lock in locks.items()}
    dev = _atlas_dev(shipped)
    names = [a.name for a in every] + [lock.sha256 for lock in locks.values()] + ([dev.key] if dev else [])
    key = hashlib.sha256("\n".join(names).encode()).hexdigest()[:12]
    folder = files.cache_dir(f"typst-{key}")
    if folder.is_dir():
        return folder
    folder.parent.mkdir(parents=True, exist_ok=True)
    aside = Path(tempfile.mkdtemp(prefix="typst-", dir=folder.parent))
    try:
        for archive in every:
            name, version = archive.name.removesuffix(".tar.gz").rsplit("-", 1)
            unpacked = aside / "preview" / name / version
            checkout = dev is not None and name in dev.libs and archive == shipped[name]
            with tarfile.open(dev.data[name] if dev and checkout else archive, mode="r:gz") as tar:
                tar.extractall(unpacked, filter="data")
            if dev and checkout:
                versions = {n: lock.version for n, lock in locks.items()}
                for code in dev.libs[
                    name
                ]:  # (the checkout's code over the archive's, its imports at the locked versions)
                    (unpacked / code.name).write_text(
                        _as_locked(code.read_text(encoding="utf-8"), versions), encoding="utf-8"
                    )
                manifest = (unpacked / "typst.toml").read_text(encoding="utf-8")
                manifest = re.sub(r'(?m)^version = ".*"$', f'version = "{version}"', manifest)
                (unpacked / "typst.toml").write_text(manifest, encoding="utf-8")
        os.replace(aside, folder)
        _remove_others(folder)
    except OSError:
        if not folder.is_dir():  # not another process's, unpacked meanwhile
            raise
    finally:
        shutil.rmtree(aside, ignore_errors=True)
    return folder


_UNPACKED = re.compile(r"typst-[0-9a-f]{12}")  # packages()'s folders (not one being written aside)


def _remove_others(folder: Path) -> None:
    """The packages unpacked from other archives (an older version's, about 30 MB each)
    removed, `folder` kept: what can't be (another process still reading it) left as it is,
    a link never followed."""
    try:
        others = [p for p in folder.parent.iterdir() if p != folder and _UNPACKED.fullmatch(p.name)]
    except OSError:
        return
    for other in others:
        if not other.is_symlink() and other.is_dir():
            shutil.rmtree(other, ignore_errors=True)
