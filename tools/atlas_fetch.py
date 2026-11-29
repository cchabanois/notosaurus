"""The maps' atlas (the figures' "map" family), a Typst package of its own repository
(https://github.com/cchabanois/notosaurus-atlas: its map function, the tool that builds its data,
their tests), shipped here as its release's archive: core/notosaurus_core/typst/
notosaurus-atlas-<version>.tar.gz, unpacked with the others (figures_typst.packages). This takes
a release's archive, checks it (its sha256 as GitHub gives it, its typst.toml's name and version,
its map function and data in it), puts it in place of the one shipped, and the version where it
is said (typst_rules/map.typ's import, figure_credits.json); then commit what it wrote.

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
TARGET = CORE / "typst"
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


def download(version: str) -> tuple[bytes, str | None]:
    """The release's archive, and its sha256 as GitHub gives it ("sha256:…"; none for an old
    release)."""
    release = json.loads(_get(RELEASE.format(version)))
    asset = next(a for a in release["assets"] if a["name"] == f"{NAME}-{version}.tar.gz")
    return _get(asset["browser_download_url"]), asset.get("digest")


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


def install(raw: bytes, version: str, target: Path = TARGET, map_path: Path = MAP, credits: Path = CREDITS) -> Path:
    """The archive in place of the atlas's others, its version where it is said."""
    map_typ, credited = with_version(map_path.read_text(encoding="utf-8"), credits.read_text(encoding="utf-8"), version)
    archive = target / f"{NAME}-{version}.tar.gz"
    for old in target.glob(f"{NAME}-*.tar.gz"):
        if old != archive:
            old.unlink()
    archive.write_bytes(raw)
    map_path.write_text(map_typ, encoding="utf-8")
    credits.write_text(credited, encoding="utf-8")
    return archive


if __name__ == "__main__":
    (wanted,) = sys.argv[1:]
    raw, digest = download(wanted)
    check(raw, wanted, digest)
    written = install(raw, wanted)
    print(f"{written.relative_to(ROOT)}: {len(raw) // 1024} KB, sha256 {hashlib.sha256(raw).hexdigest()}")
