"""tools/atlas_fetch.py: a release's archive of the atlas (its own repository) checked, then
pinned by the lock, its version where it is said; nothing downloaded here."""

import hashlib
import importlib.util
import io
import json
import re
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("atlas_fetch", ROOT / "tools" / "atlas_fetch.py")
assert _spec and _spec.loader
atlas_fetch = importlib.util.module_from_spec(_spec)
sys.modules["atlas_fetch"] = atlas_fetch
_spec.loader.exec_module(atlas_fetch)


def _archive(files: dict[str, str]) -> bytes:
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        for name, text in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(text.encode())
            tar.addfile(info, io.BytesIO(text.encode()))
    return packed.getvalue()


def _atlas(version: str, name: str = "notosaurus-atlas") -> bytes:
    toml = f'[package]\nname = "{name}"\nversion = "{version}"\nentrypoint = "lib.typ"\n'
    data = "history.json" if name == "notosaurus-atlas-history" else "atlas.json"
    return _archive({"typst.toml": toml, "lib.typ": "", "LICENSE": "", "NOTICE": "", data: "{}"})


def test_the_locked_atlas_is_the_one_map_typ_imports_and_credits():
    """The lock pins a release of the atlas's repository, its two packages at one version: the
    one map.typ imports (the history's map) and figure_credits.json credits, their pages that
    repository's; each archive that package at that version."""
    from notosaurus_core import atlas_lock

    locks = atlas_lock.locked()
    assert list(locks) == ["notosaurus-atlas", "notosaurus-atlas-history"]
    (version,) = {lock.version for lock in locks.values()}
    for name, lock in locks.items():
        assert re.fullmatch(
            rf"https://github.com/cchabanois/notosaurus-atlas/releases/download/v{re.escape(version)}[\w.-]*/"
            rf"{name}-{re.escape(version)}\.tar\.gz",
            lock.url,
        ), lock.url
        atlas_fetch.check(name, atlas_lock.locked_archive(name).read_bytes(), version, f"sha256:{lock.sha256}")
    map_typ, credits = atlas_fetch.MAP.read_text(encoding="utf-8"), atlas_fetch.CREDITS.read_text(encoding="utf-8")
    assert f'"@preview/notosaurus-atlas-history:{version}"' in map_typ
    assert atlas_fetch.with_version(map_typ, credits, version) == (map_typ, credits)
    for name in locks:
        assert re.search(rf'"name": "{name}",[^}}]*"url": "https://github.com/cchabanois/notosaurus-atlas[/"]', credits)
    assert atlas_fetch.LOCK == atlas_lock.LOCK
    assert not list(atlas_fetch.ROOT.glob("core/notosaurus_core/typst/notosaurus-atlas-*.tar.gz")) or (
        atlas_fetch.ROOT / ".gitignore"
    ).read_text().count("core/notosaurus_core/typst/notosaurus-atlas-*.tar.gz")


@pytest.mark.parametrize(
    ("name", "raw", "digest", "said"),
    [
        ("notosaurus-atlas", _atlas("1.2.3"), "sha256:" + "0" * 64, "sha256"),
        ("notosaurus-atlas", _atlas("1.2.4"), None, "not notosaurus-atlas 1.2.3"),
        ("notosaurus-atlas", _atlas("1.2.3", name="other"), None, "not notosaurus-atlas 1.2.3"),
        ("notosaurus-atlas", _archive({"typst.toml": ""}), None, "lacks lib.typ, LICENSE, NOTICE, atlas.json"),
        ("notosaurus-atlas-history", _atlas("1.2.3"), None, "lacks history.json"),
    ],
    ids=["its-digest", "another-version", "another-package", "no-atlas", "not-the-history"],  # (gzip's date)
)
def test_an_archive_not_the_releases_refused(name, raw, digest, said):
    with pytest.raises(ValueError, match=said):
        atlas_fetch.check(name, raw, "1.2.3", digest)


def test_a_release_locked_its_version_where_it_is_said(tmp_path):
    """The lock written on the release's two archives (their URLs, their sha256: what atlas_lock
    reads), map.typ's import of the history's map and both credits at their version, nothing else
    changed; no archive written."""
    from notosaurus_core import atlas_lock

    found = {}
    for name in ("notosaurus-atlas", "notosaurus-atlas-history"):
        raw = _atlas("1.2.3", name)
        atlas_fetch.check(name, raw, "1.2.3", f"sha256:{hashlib.sha256(raw).hexdigest()}")
        found[name] = (raw, f"https://example.org/{name}.tar.gz")
    lock = tmp_path / "atlas.lock.json"
    map_typ = tmp_path / "map.typ"
    map_typ.write_text('#import "@preview/notosaurus-atlas-history:0.20.0": map as atlas-map\n', encoding="utf-8")
    credits = tmp_path / "credits.json"
    credits.write_text(
        '[\n {\n  "name": "zap",\n  "version": "0.6.0"\n },\n'
        ' {\n  "name": "notosaurus-atlas",\n  "version": "0.20.0",\n  "licence": "MIT AND Unicode-3.0"\n },\n'
        ' {\n  "name": "notosaurus-atlas-history",\n  "version": "0.20.0",\n'
        '  "licence": "MIT AND GPL-3.0-only"\n }\n]\n',
        encoding="utf-8",
    )
    atlas_fetch.install(found, "1.2.3", lock, map_typ, credits)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["atlas.lock.json", "credits.json", "map.typ"]
    entries = json.loads(lock.read_text(encoding="utf-8"))
    assert entries == {
        name: {"version": "1.2.3", "url": url, "sha256": hashlib.sha256(raw).hexdigest()}
        for name, (raw, url) in found.items()
    }
    assert (
        map_typ.read_text(encoding="utf-8") == '#import "@preview/notosaurus-atlas-history:1.2.3": map as atlas-map\n'
    )
    assert credits.read_text(encoding="utf-8").count('"version": "1.2.3"') == 2
    assert '"version": "0.6.0"' in credits.read_text(encoding="utf-8")
    original = atlas_lock.LOCK
    try:
        atlas_lock.LOCK = lock
        url, sha = found["notosaurus-atlas"][1], entries["notosaurus-atlas"]["sha256"]
        assert atlas_lock.locked()["notosaurus-atlas"] == atlas_lock.Locked("notosaurus-atlas", "1.2.3", url, sha)
    finally:
        atlas_lock.LOCK = original
