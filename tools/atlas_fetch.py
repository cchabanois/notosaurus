"""The maps' atlas (the figures' "map" family), two Typst packages of their own repository
(https://github.com/cchabanois/notosaurus-atlas: notosaurus-atlas, today's world;
notosaurus-atlas-history, the borders of past years, its map the present's given them), pinned
here by their release: core/notosaurus_core/typst/atlas.lock.json (each one's version, its
archive's URL and sha256), the archives fetched from there when needed (atlas_lock), never
committed. This takes a release's two archives, checks them (their sha256 as GitHub gives it,
their typst.toml's name and version, their map function and data in them), writes the lock and
the version where it is said (typst_rules/map.typ's import of the history's map,
figure_credits.json); then commit what it wrote.

  .venv/bin/python tools/atlas_fetch.py <version> [<tag>]   # the tag: v<version> unless said (a pre-release's)

A change of the atlas tried before its release, with the figure bench: NOTOSAURUS_ATLAS_DIR=<a
checkout of notosaurus-atlas> (typst_packages._atlas_dev: its lib.typ, on the data it built).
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
PRESENT, HISTORY = "notosaurus-atlas", "notosaurus-atlas-history"
REPOSITORY = "cchabanois/notosaurus-atlas"
RELEASE = f"https://api.github.com/repos/{REPOSITORY}/releases/tags/{{}}"
# What each archive holds, at least: its manifest, its map function, its licence and notice, the
# data every map reads (the past's: its years and states' names)
NEEDED = {
    PRESENT: ("typst.toml", "lib.typ", "LICENSE", "NOTICE", "atlas.cbor"),
    HISTORY: ("typst.toml", "lib.typ", "LICENSE", "NOTICE", "history.cbor"),
}


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": f"notosaurus ({Path(__file__).name})"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def download(version: str, tag: str | None = None) -> dict[str, tuple[bytes, str, str]]:
    """Each package's archive in the release, its URL, and its sha256 as GitHub gives it ("sha256:…")."""
    release = json.loads(_get(RELEASE.format(tag or f"v{version}")))
    found = {}
    for name in NEEDED:
        asset = next(a for a in release["assets"] if a["name"] == f"{name}-{version}.tar.gz")
        if not asset.get("digest"):
            raise ValueError(f"GitHub gives no sha256 for the release's {asset['name']}")
        found[name] = (_get(asset["browser_download_url"]), asset["browser_download_url"], asset["digest"])
    return found


def check(name: str, raw: bytes, version: str, digest: str | None) -> None:
    """ValueError when the archive isn't the release's (its digest) or isn't that package at
    that version."""
    if digest and digest != f"sha256:{hashlib.sha256(raw).hexdigest()}":
        raise ValueError(f"{name}'s archive's sha256 is not the release's ({digest})")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        names = set(tar.getnames())
        if missing := [n for n in NEEDED[name] if n not in names]:
            raise ValueError(f"{name}'s archive lacks {', '.join(missing)}")
        manifest = tomllib.loads(tar.extractfile("typst.toml").read().decode())["package"]  # type: ignore[union-attr]
    if (manifest["name"], manifest["version"]) != (name, version):
        raise ValueError(f"the archive is {manifest['name']} {manifest['version']}, not {name} {version}")


def with_version(map_typ: str, credits: str, version: str) -> tuple[str, str]:
    """map.typ's import (the history's map) and both packages' credits at `version` (the rest as
    written)."""
    map_typ, imports = re.subn(rf'"@preview/{HISTORY}:[\d.]+"', f'"@preview/{HISTORY}:{version}"', map_typ)
    counts = []
    for name in NEEDED:
        credit = re.compile(rf'("name": "{re.escape(name)}",\s*"version": ")[\d.]+(")')
        credits, credited = credit.subn(rf"\g<1>{version}\g<2>", credits)
        counts.append(credited)
    if imports != 1 or counts != [1, 1]:
        raise ValueError("map.typ's import of the history's map, or a package's credit, not found")
    return map_typ, credits


def lock(version: str, found: dict[str, tuple[bytes, str]]) -> str:
    """The lock's text: each package's archive, by its URL and sha256."""
    entries = {
        name: {"version": version, "url": url, "sha256": hashlib.sha256(raw).hexdigest()}
        for name, (raw, url) in found.items()
    }
    return json.dumps(entries, indent=1) + "\n"


def install(
    found: dict[str, tuple[bytes, str]],
    version: str,
    lock_path: Path = LOCK,
    map_path: Path = MAP,
    credits: Path = CREDITS,
) -> None:
    """The lock on the release's archives, their version where it is said."""
    map_typ, credited = with_version(map_path.read_text(encoding="utf-8"), credits.read_text(encoding="utf-8"), version)
    lock_path.write_text(lock(version, found), encoding="utf-8")
    map_path.write_text(map_typ, encoding="utf-8")
    credits.write_text(credited, encoding="utf-8")


if __name__ == "__main__":
    wanted, *tag = sys.argv[1:]
    downloaded = download(wanted, tag[0] if tag else None)
    for package, (raw, _, digest) in downloaded.items():
        check(package, raw, wanted, digest)
    install({package: (raw, url) for package, (raw, url, _) in downloaded.items()}, wanted)
    for package, (raw, url, _) in downloaded.items():
        print(f"{package}: {url}, {len(raw) // 1024} KB, sha256 {hashlib.sha256(raw).hexdigest()}")
