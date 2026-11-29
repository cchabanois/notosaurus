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
    return _archive({"typst.toml": toml, "lib.typ": "", "atlas.json": "{}", "NOTICE": ""})


def test_the_locked_atlas_is_the_one_map_typ_imports_and_credits():
    """The lock pins a release of the atlas's repository, at the version map.typ imports and
    figure_credits.json credits, its page that repository; its archive the atlas at that version."""
    from notosaurus_core import atlas_lock

    lock = atlas_lock.locked()
    assert lock.url == (
        f"https://github.com/cchabanois/notosaurus-atlas/releases/download/v{lock.version}/"
        f"notosaurus-atlas-{lock.version}.tar.gz"
    )
    atlas_fetch.check(atlas_lock.locked_archive().read_bytes(), lock.version, f"sha256:{lock.sha256}")
    map_typ, credits = atlas_fetch.MAP.read_text(encoding="utf-8"), atlas_fetch.CREDITS.read_text(encoding="utf-8")
    assert f'"@preview/notosaurus-atlas:{lock.version}"' in map_typ
    assert atlas_fetch.with_version(map_typ, credits, lock.version) == (map_typ, credits)
    assert re.search(
        r'"name": "notosaurus-atlas",[^}]*"url": "https://github.com/cchabanois/notosaurus-atlas"', credits
    )
    assert atlas_fetch.LOCK == atlas_lock.LOCK
    assert not list(atlas_fetch.ROOT.glob("core/notosaurus_core/typst/notosaurus-atlas-*.tar.gz")) or (
        atlas_fetch.ROOT / ".gitignore"
    ).read_text().count("core/notosaurus_core/typst/notosaurus-atlas-*.tar.gz")


@pytest.mark.parametrize(
    ("raw", "digest", "said"),
    [
        (_atlas("1.2.3"), "sha256:" + "0" * 64, "sha256"),
        (_atlas("1.2.4"), None, "not notosaurus-atlas 1.2.3"),
        (_atlas("1.2.3", name="other"), None, "not notosaurus-atlas 1.2.3"),
        (_archive({"typst.toml": ""}), None, "lacks lib.typ, atlas.json, NOTICE"),
    ],
    ids=["its-digest", "another-version", "another-package", "no-atlas"],  # (gzip's date in each)
)
def test_an_archive_not_the_releases_refused(raw, digest, said):
    with pytest.raises(ValueError, match=said):
        atlas_fetch.check(raw, "1.2.3", digest)


def test_a_release_locked_its_version_where_it_is_said(tmp_path):
    """The lock written on the release's archive (its URL, its sha256: what atlas_lock reads),
    map.typ's import and the credit at its version, nothing else changed; no archive written."""
    from notosaurus_core import atlas_lock

    raw = _atlas("1.2.3")
    atlas_fetch.check(raw, "1.2.3", f"sha256:{hashlib.sha256(raw).hexdigest()}")
    lock = tmp_path / "atlas.lock.json"
    map_typ = tmp_path / "map.typ"
    map_typ.write_text('#import "@preview/notosaurus-atlas:0.19.0": map as atlas-map\n', encoding="utf-8")
    credits = tmp_path / "credits.json"
    credits.write_text(
        '[\n {\n  "name": "zap",\n  "version": "0.6.0"\n },\n'
        ' {\n  "name": "notosaurus-atlas",\n  "version": "0.19.0",\n  "licence": "AGPL-3.0-or-later"\n }\n]\n',
        encoding="utf-8",
    )
    atlas_fetch.install(raw, "1.2.3", "https://example.org/a.tar.gz", lock, map_typ, credits)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["atlas.lock.json", "credits.json", "map.typ"]
    entry = json.loads(lock.read_text(encoding="utf-8"))["notosaurus-atlas"]
    assert entry == {
        "version": "1.2.3",
        "url": "https://example.org/a.tar.gz",
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    assert map_typ.read_text(encoding="utf-8") == '#import "@preview/notosaurus-atlas:1.2.3": map as atlas-map\n'
    assert '"version": "1.2.3"' in credits.read_text(encoding="utf-8")
    assert '"version": "0.6.0"' in credits.read_text(encoding="utf-8")
    original = atlas_lock.LOCK
    try:
        atlas_lock.LOCK = lock
        assert atlas_lock.locked() == atlas_lock.Locked("1.2.3", "https://example.org/a.tar.gz", entry["sha256"])
    finally:
        atlas_lock.LOCK = original
