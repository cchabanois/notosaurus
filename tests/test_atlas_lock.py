"""The maps' atlas pinned by its lock (notosaurus_core/atlas_lock.py): its two packages' archives
fetched once, checked, written aside then renamed; refused when one isn't the lock's; the
figures' packages unpacked with them, another lock another folder. No network: the lock's URLs
local files."""

import hashlib
import io
import json
import os
import shutil
import tarfile

import pytest

from notosaurus_core import atlas_lock, files, typst_packages

REAL = atlas_lock.locked_archive()  # (fetched by conftest), before any test's lock
REAL_HISTORY = atlas_lock.locked_archive(atlas_lock.HISTORY)


def _repacked(extra: str) -> bytes:
    """The locked atlas's archive with a file of its own added: another archive, its version kept."""
    out = io.BytesIO()
    with tarfile.open(REAL, mode="r:gz") as tar, tarfile.open(fileobj=out, mode="w:gz") as new:
        for member in tar.getmembers():
            new.addfile(member, tar.extractfile(member))
        new.addfile(tarfile.TarInfo(extra), io.BytesIO(b""))
    return out.getvalue()


@pytest.fixture
def lock(monkeypatch, tmp_path):
    """A lock of the locked atlas's version on archives at file:// URLs (the history's the real
    one), the cache fresh, nothing shipped beside the packages: write(raw, sha256=…) sets it,
    `raw` the present package's."""
    monkeypatch.setattr(files, "_cache_root", lambda: tmp_path / "cache")
    version = atlas_lock.locked()[atlas_lock.ATLAS].version
    shipped = tmp_path / "shipped"
    shipped.mkdir()
    monkeypatch.setattr(atlas_lock, "ARCHIVES", shipped)
    path = tmp_path / "atlas.lock.json"
    monkeypatch.setattr(atlas_lock, "LOCK", path)

    def write(raw: bytes, sha256: str | None = None) -> str:
        entries = {}
        for name, data, sha in ((atlas_lock.ATLAS, raw, sha256), (atlas_lock.HISTORY, REAL_HISTORY.read_bytes(), None)):
            source = tmp_path / "release" / f"{name}-{version}.tar.gz"
            source.parent.mkdir(exist_ok=True)
            source.write_bytes(data)
            entries[name] = {
                "version": version,
                "url": source.as_uri(),
                "sha256": sha or hashlib.sha256(data).hexdigest(),
            }
        path.write_text(json.dumps(entries), encoding="utf-8")
        return entries[atlas_lock.ATLAS]["sha256"]

    return write


def test_the_locked_archive_fetched_once_into_the_cache(lock, tmp_path):
    raw = _repacked("one.txt")
    lock(raw)
    fetched = atlas_lock.locked_archive()
    assert fetched.parent == tmp_path / "cache" / "downloads" and fetched.read_bytes() == raw
    assert [p.name for p in fetched.parent.iterdir()] == [fetched.name]  # nothing left aside
    (tmp_path / "release" / fetched.name).unlink()  # the release gone: read from the cache
    assert atlas_lock.locked_archive() == fetched


def test_an_archive_shipped_beside_the_packages_used_first(lock, tmp_path):
    lock(_repacked("one.txt"))
    shipped, history = atlas_lock.fetch_locked(atlas_lock.ARCHIVES)
    assert shipped.parent == history.parent == tmp_path / "shipped"
    assert atlas_lock.locked_archives() == [shipped, history]
    assert atlas_lock.locked_archive() == shipped and not (tmp_path / "cache" / "downloads").exists()
    if os.name == "posix":  # readable by another user (the images: fetched as root, run as another)
        assert shipped.stat().st_mode & 0o044 == 0o044


def test_an_archive_of_the_same_name_not_the_locks_fetched_again(lock, tmp_path):
    # A candidate and its release (0.22.0-rc.1, then 0.22.0) give archives of one name: the one
    # fetched for the candidate is not the release's, whatever its name
    lock(_repacked("candidate.txt"))
    candidate = atlas_lock.locked_archive()
    lock(_repacked("release.txt"))
    released = atlas_lock.locked_archive()
    assert released == candidate  # the same file name…
    assert hashlib.sha256(released.read_bytes()).hexdigest() == atlas_lock.locked()[atlas_lock.ATLAS].sha256


def test_an_archive_shipped_beside_the_packages_not_the_locks_left_out(lock, tmp_path):
    lock(_repacked("candidate.txt"))
    atlas_lock.fetch_locked(atlas_lock.ARCHIVES)  # shipped for the candidate
    sha = lock(_repacked("release.txt"))
    fetched = atlas_lock.locked_archive()
    assert fetched.parent == tmp_path / "cache" / "downloads"  # the release's, not the one shipped
    assert hashlib.sha256(fetched.read_bytes()).hexdigest() == sha


def test_an_archive_not_the_locks_refused_nothing_installed(lock, tmp_path):
    lock(_repacked("one.txt"), sha256="0" * 64)
    with pytest.raises(atlas_lock.PackagesUnavailable) as refused:
        atlas_lock.locked_archive()
    assert refused.value.code == "figure.packages_unavailable"
    downloads = tmp_path / "cache" / "downloads"
    assert not downloads.exists() or not list(downloads.iterdir())


def test_a_download_that_fails_said_by_its_code(lock, tmp_path):
    lock(b"")
    (tmp_path / "release" / f"notosaurus-atlas-{atlas_lock.locked()[atlas_lock.ATLAS].version}.tar.gz").unlink()
    with pytest.raises(atlas_lock.PackagesUnavailable) as failed:
        atlas_lock.fetch_locked()
    assert failed.value.code == "figure.packages_unavailable" and failed.value.status == 503


def test_the_packages_unpacked_with_the_locked_atlas_another_lock_another_folder(lock):
    """The figures' packages: the committed archives and the locked atlas's two; a lock on
    another archive (its sha256), the same version, a folder of its own, that archive's."""
    lock(_repacked("one.txt"))
    version = atlas_lock.locked()[atlas_lock.ATLAS].version
    first = typst_packages.packages()
    assert (first / "preview" / "notosaurus-atlas" / version / "one.txt").is_file()
    assert (first / "preview" / "cetz").is_dir()
    assert (first / "preview" / "notosaurus-atlas-history" / version / "history.cbor").is_file()
    lock(_repacked("two.txt"))
    (files.cache_dir("downloads") / f"notosaurus-atlas-{version}.tar.gz").unlink()  # (the same file name)
    second = typst_packages.packages()
    assert second != first and (second / "preview" / "notosaurus-atlas" / version / "two.txt").is_file()


def test_an_older_atlas_beside_the_packages_left_out(lock, tmp_path, monkeypatch):
    """An atlas of another version left beside the archives (fetched before a new lock): never
    unpacked with the locked one; the committed archives all are."""
    lock(_repacked("one.txt"))
    archives = tmp_path / "archives"
    shutil.copytree(typst_packages.ARCHIVES, archives, ignore=shutil.ignore_patterns("notosaurus-atlas*"))
    (archives / "notosaurus-atlas-0.1.0.tar.gz").write_bytes(b"old")
    (archives / "notosaurus-atlas-history-0.1.0.tar.gz").write_bytes(b"old")
    monkeypatch.setattr(typst_packages, "ARCHIVES", archives)
    names = [a.name for a in typst_packages.archives()]
    assert "notosaurus-atlas-0.1.0.tar.gz" not in names and "notosaurus-atlas-history-0.1.0.tar.gz" not in names
    assert sum(n.startswith("notosaurus-atlas") for n in names) == 2 and any(n.startswith("cetz-") for n in names)
