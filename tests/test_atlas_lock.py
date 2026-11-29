"""The maps' atlas pinned by its lock (notosaurus_core/atlas_lock.py): its archive fetched once,
checked, written aside then renamed; refused when it isn't the lock's; the figures' packages
unpacked with it, another lock another folder. No network: the lock's URL a local file."""

import hashlib
import io
import json
import os
import tarfile

import pytest

from notosaurus_core import atlas_lock, figures_typst, files

REAL = atlas_lock.locked_archive()  # (fetched by conftest), before any test's lock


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
    """A lock of the locked atlas's version on an archive at a file:// URL, the cache fresh,
    nothing shipped beside the packages: write(raw, sha256=…) sets it."""
    monkeypatch.setattr(files, "_cache_root", lambda: tmp_path / "cache")
    version = atlas_lock.locked().version
    shipped = tmp_path / "shipped"
    shipped.mkdir()
    monkeypatch.setattr(atlas_lock, "ARCHIVES", shipped)
    path = tmp_path / "atlas.lock.json"
    monkeypatch.setattr(atlas_lock, "LOCK", path)

    def write(raw: bytes, sha256: str | None = None) -> str:
        source = tmp_path / "release" / f"notosaurus-atlas-{version}.tar.gz"
        source.parent.mkdir(exist_ok=True)
        source.write_bytes(raw)
        entry = {"version": version, "url": source.as_uri(), "sha256": sha256 or hashlib.sha256(raw).hexdigest()}
        path.write_text(json.dumps({"notosaurus-atlas": entry}), encoding="utf-8")
        return entry["sha256"]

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
    shipped = atlas_lock.fetch_locked(atlas_lock.ARCHIVES)
    assert shipped.parent == tmp_path / "shipped"
    assert atlas_lock.locked_archive() == shipped and not (tmp_path / "cache" / "downloads").exists()
    if os.name == "posix":  # readable by another user (the images: fetched as root, run as another)
        assert shipped.stat().st_mode & 0o044 == 0o044


def test_an_archive_not_the_locks_refused_nothing_installed(lock, tmp_path):
    lock(_repacked("one.txt"), sha256="0" * 64)
    with pytest.raises(atlas_lock.PackagesUnavailable) as refused:
        atlas_lock.locked_archive()
    assert refused.value.code == "figure.packages_unavailable"
    downloads = tmp_path / "cache" / "downloads"
    assert not downloads.exists() or not list(downloads.iterdir())


def test_a_download_that_fails_said_by_its_code(lock, tmp_path):
    lock(b"")
    (tmp_path / "release" / f"notosaurus-atlas-{atlas_lock.locked().version}.tar.gz").unlink()
    with pytest.raises(atlas_lock.PackagesUnavailable) as failed:
        atlas_lock.fetch_locked()
    assert failed.value.code == "figure.packages_unavailable" and failed.value.status == 503


def test_the_packages_unpacked_with_the_locked_atlas_another_lock_another_folder(lock):
    """The figures' packages: the committed archives and the locked atlas; a lock on another
    archive (its sha256), the same version, a folder of its own, that archive's."""
    lock(_repacked("one.txt"))
    version = atlas_lock.locked().version
    first = figures_typst.packages()
    assert (first / "preview" / "notosaurus-atlas" / version / "one.txt").is_file()
    assert (first / "preview" / "cetz").is_dir()
    lock(_repacked("two.txt"))
    (files.cache_dir("downloads") / f"notosaurus-atlas-{version}.tar.gz").unlink()  # (the same file name)
    second = figures_typst.packages()
    assert second != first and (second / "preview" / "notosaurus-atlas" / version / "two.txt").is_file()
