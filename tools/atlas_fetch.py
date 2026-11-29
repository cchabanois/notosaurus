"""The maps' atlas (the figures' "map" family), a Typst package of its own repository
(https://github.com/cchabanois/notosaurus-atlas: its map function, the tool that builds its data,
their tests), pinned here by its release: core/notosaurus_core/typst/atlas.lock.json (its
version, its archive's URL and sha256), the archive fetched from there when needed
(figures_typst.fetch_locked), never committed. This takes a release's archive, checks it (its
sha256 as GitHub gives it, its typst.toml's name and version, its map function and data in it),
writes the lock and the version where it is said (typst_rules/map.typ's import,
figure_credits.json); then commit what it wrote.

  .venv/bin/python tools/atlas_fetch.py <version>

A change of the atlas tried before its release, with the figure bench: NOTOSAURUS_ATLAS_DIR=<a
checkout of notosaurus-atlas> (figures_typst._atlas_dev: its lib.typ, on the data it built).
"""

import hashlib
import io
import json
import re
import sys
import tarfile
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core" / "notosaurus_core"
LOCK = CORE / "typst" / "atlas.lock.json"
MAP = CORE / "typst_rules" / "map.typ"
CREDITS = CORE / "figure_credits.json"
NAME = "notosaurus-atlas"
REPOSITORY = "cchabanois/notosaurus-atlas"
RELEASE = f"https://api.github.com/repos/{REPOSITORY}/releases/tags/v{{}}"
# What an atlas's archive holds, at least: its manifest, its map function, the data every map reads
NEEDED = ("typst.toml", "lib.typ", "atlas.json", "NOTICE")


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": f"notosaurus ({Path(__file__).name})"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def download(version: str) -> tuple[bytes, str, str]:
    """The release's archive, its URL, and its sha256 as GitHub gives it ("sha256:…")."""
    release = json.loads(_get(RELEASE.format(version)))
    asset = next(a for a in release["assets"] if a["name"] == f"{NAME}-{version}.tar.gz")
    if not asset.get("digest"):
        raise ValueError("GitHub gives no sha256 for the release's archive")
    return _get(asset["browser_download_url"]), asset["browser_download_url"], asset["digest"]


def check(raw: bytes, version: str, digest: str | None) -> None:
    """ValueError when the archive isn't the release's (its digest) or isn't the atlas at that
    version."""
    if digest and digest != f"sha256:{hashlib.sha256(raw).hexdigest()}":
        raise ValueError(f"the archive's sha256 is not the release's ({digest})")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        names = set(tar.getnames())
        if missing := [n for n in NEEDED if n not in names]:
            raise ValueError(f"the archive lacks {', '.join(missing)}")
        manifest = tomllib.loads(tar.extractfile("typst.toml").read().decode())["package"]  # type: ignore[union-attr]
    if (manifest["name"], manifest["version"]) != (NAME, version):
        raise ValueError(f"the archive is {manifest['name']} {manifest['version']}, not {NAME} {version}")


def with_version(map_typ: str, credits: str, version: str) -> tuple[str, str]:
    """map.typ's import and the atlas's credit at `version` (the rest as written)."""
    map_typ, imports = re.subn(rf'"@preview/{NAME}:[\d.]+"', f'"@preview/{NAME}:{version}"', map_typ)
    credit = re.compile(rf'("name": "{NAME}",\s*"version": ")[\d.]+(")')
    credits, credited = credit.subn(rf"\g<1>{version}\g<2>", credits)
    if imports != 1 or credited != 1:
        raise ValueError("map.typ's import or the atlas's credit not found")
    return map_typ, credits


def lock(version: str, url: str, raw: bytes) -> str:
    """The lock's text: the release's archive, by its URL and sha256."""
    entry = {"version": version, "url": url, "sha256": hashlib.sha256(raw).hexdigest()}
    return json.dumps({NAME: entry}, indent=1) + "\n"


def install(
    raw: bytes, version: str, url: str, lock_path: Path = LOCK, map_path: Path = MAP, credits: Path = CREDITS
) -> None:
    """The lock on the release's archive, its version where it is said."""
    map_typ, credited = with_version(map_path.read_text(encoding="utf-8"), credits.read_text(encoding="utf-8"), version)
    lock_path.write_text(lock(version, url, raw), encoding="utf-8")
    map_path.write_text(map_typ, encoding="utf-8")
    credits.write_text(credited, encoding="utf-8")


if __name__ == "__main__":
    (wanted,) = sys.argv[1:]
    raw, url, digest = download(wanted)
    check(raw, wanted, digest)
    install(raw, wanted, url)
    print(f"{LOCK.relative_to(ROOT)}: {url}, {len(raw) // 1024} KB, sha256 {hashlib.sha256(raw).hexdigest()}")
