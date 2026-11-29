"""tools/atlas_fetch.py: a release's archive of the atlas (its own repository) checked, then put
in place of the one shipped, its version where it is said; nothing downloaded here."""

import hashlib
import importlib.util
import io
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


def test_the_shipped_atlas_is_the_one_map_typ_imports_and_credits():
    """One atlas shipped, at the version map.typ imports and figure_credits.json credits, its
    page the atlas's repository."""
    (archive,) = atlas_fetch.TARGET.glob("notosaurus-atlas-*.tar.gz")
    version = archive.name.removesuffix(".tar.gz").rsplit("-", 1)[1]
    atlas_fetch.check(archive.read_bytes(), version, None)
    assert f'"@preview/notosaurus-atlas:{version}"' in atlas_fetch.MAP.read_text(encoding="utf-8")
    assert atlas_fetch.with_version(
        atlas_fetch.MAP.read_text(encoding="utf-8"), atlas_fetch.CREDITS.read_text(encoding="utf-8"), version
    ) == (atlas_fetch.MAP.read_text(encoding="utf-8"), atlas_fetch.CREDITS.read_text(encoding="utf-8"))
    assert re.search(
        r'"name": "notosaurus-atlas",[^}]*"url": "https://github.com/cchabanois/notosaurus-atlas"',
        atlas_fetch.CREDITS.read_text(encoding="utf-8"),
    )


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


def test_a_release_installed_in_place_of_the_old_one(tmp_path):
    """The new archive written, the atlas's older one removed (another package's kept),
    map.typ's import and the credit at its version, nothing else changed."""
    raw = _atlas("1.2.3")
    atlas_fetch.check(raw, "1.2.3", f"sha256:{hashlib.sha256(raw).hexdigest()}")
    target = tmp_path / "typst"
    target.mkdir()
    (target / "notosaurus-atlas-0.19.0.tar.gz").write_bytes(b"old")
    (target / "cetz-0.5.2.tar.gz").write_bytes(b"cetz")
    map_typ = tmp_path / "map.typ"
    map_typ.write_text('#import "@preview/notosaurus-atlas:0.19.0": map as atlas-map\n', encoding="utf-8")
    credits = tmp_path / "credits.json"
    credits.write_text(
        '[\n {\n  "name": "zap",\n  "version": "0.6.0"\n },\n'
        ' {\n  "name": "notosaurus-atlas",\n  "version": "0.19.0",\n  "licence": "AGPL-3.0-or-later"\n }\n]\n',
        encoding="utf-8",
    )
    atlas_fetch.install(raw, "1.2.3", target, map_typ, credits)
    assert sorted(p.name for p in target.iterdir()) == ["cetz-0.5.2.tar.gz", "notosaurus-atlas-1.2.3.tar.gz"]
    assert (target / "notosaurus-atlas-1.2.3.tar.gz").read_bytes() == raw
    assert map_typ.read_text(encoding="utf-8") == '#import "@preview/notosaurus-atlas:1.2.3": map as atlas-map\n'
    assert '"version": "1.2.3"' in credits.read_text(encoding="utf-8")
    assert '"version": "0.6.0"' in credits.read_text(encoding="utf-8")
