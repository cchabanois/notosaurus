"""The Typst packages the figures are drawn with (notosaurus_core/figures_typst.py), kept
in core/notosaurus_core/typst/ so that nothing is downloaded when a figure is drawn: one
archive per package, as Typst Universe publishes it (<name>-<version>.tar.gz), their
versions fixed, their licences inside (LGPL-3.0 for cetz, the others MIT or Apache-2.0).
The figures unpack them once, in the cache (typst_packages.packages). Run again to change a
version (PACKAGES), then commit what it wrote.

  .venv/bin/python tools/typst_packages.py
  .venv/bin/python tools/typst_packages.py --check   # PACKAGES's newer versions on Universe

`--check` writes nothing: a line per package Typst Universe has a newer version of (none when
all are current), for the weekly workflow (typst-packages.yml) to keep an issue open with.
What a package imports itself (lilaq's zero and tiptoe, which graph.typ imports at lilaq's
version to share their settings) follows that package: not checked.
"""

import argparse
import io
import json
import re
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "core" / "notosaurus_core" / "typst"
# The figures' families (typst_families.FAMILIES), each package's version fixed; what they
# import themselves (another cetz, oxifmt, lilaq's) is found in their files and added
PACKAGES = {
    "cetz": "0.5.3",  # the drawing every family but lilaq's builds on (the one most of them import)
    "ctz-euclide": "0.3.0",  # geometry: constructions, marks (tkz-euclide's port)
    "lilaq": "0.7.0",  # graphs of functions
    "cetz-venn": "0.2.0",  # sets
    "fletcher": "0.6.0",  # diagrams: nodes and arrows
    "ohmage": "26.12.6",  # electric circuits (zap's fork: zap is no longer maintained)
    "alchemist": "0.2.0",  # chemistry: Lewis structures, polarity, molecules drawn atom by atom
    "typed-smiles": "0.14.0",  # chemistry: a molecule drawn from its SMILES, reactions
    "blockst": "0.4.3",  # Scratch scripts: its blocks drawn from their text
    "typed-scores": "0.7.0",  # music: a staff, its notes engraved from their text
}

# Imported only inside a function the figures never call: not shipped (Typst reads an import
# when it runs it). Blockst's stage (`scratch-run`, a script's pen drawing) imports its own
# cetz (0.4.2, still in blockst 0.4.3); its blocks don't.
UNUSED = {("cetz", "0.4.2")}

IMPORT = re.compile(r"@preview/([\w-]+):(\d+\.\d+\.\d+)")
COMMENT = re.compile(r"^\s*//.*", re.M)  # an import in a comment line (its docs): not imported
INDEX = "https://packages.typst.org/preview/index.json"  # every version Universe publishes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="list PACKAGES's newer versions, write nothing")
    if parser.parse_args().check:
        with urllib.request.urlopen(INDEX, timeout=60) as res:
            index = json.load(res)
        for name, (version, latest) in newer(PACKAGES, index).items():
            print(f"- [{name}](https://typst.app/universe/package/{name}): {version} → {latest}")
        return
    TARGET.mkdir(parents=True, exist_ok=True)
    todo, done = list(PACKAGES.items()), set()
    while todo:
        name, version = todo.pop()
        if (name, version) in done or (name, version) in UNUSED:
            continue
        done.add((name, version))
        todo += fetch(name, version)
    for old in TARGET.glob("*.tar.gz"):
        if stale(old.name, done):
            old.unlink()
    print(f"{len(done)} packages, {sum(f.stat().st_size for f in TARGET.glob('*.tar.gz')) / 1e6:.2f} MB")


def newer(packages: dict[str, str], index: list[dict]) -> dict[str, tuple[str, str]]:
    """The packages Universe's index has a newer version of: their version and the latest,
    versions compared as numbers (0.10.0 after 0.9.2)."""
    latest: dict[str, tuple[int, ...]] = {}
    for entry in index:
        if entry["name"] in packages:
            latest[entry["name"]] = max(latest.get(entry["name"], ()), _numbers(entry["version"]))
    return {
        name: (version, ".".join(map(str, latest[name])))
        for name, version in packages.items()
        if latest.get(name, ()) > _numbers(version)
    }


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def stale(archive: str, fetched: set[tuple[str, str]]) -> bool:
    """An archive none of the packages fetched is: removed. Never one of ours (notosaurus-*:
    the atlas, its lock's; the icons, tools/icons.py's), which this script doesn't fetch."""
    ours = archive.startswith("notosaurus-")
    return not ours and archive not in {f"{name}-{version}.tar.gz" for name, version in fetched}


def fetch(name: str, version: str) -> list[tuple[str, str]]:
    """One package's archive written in TARGET, as published; the packages it imports."""
    url = f"https://packages.typst.org/preview/{name}-{version}.tar.gz"
    with urllib.request.urlopen(url, timeout=60) as res:
        data = res.read()
    imports = []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name.endswith(".typ"):
                text = archive.extractfile(member).read().decode("utf-8", "replace")  # type: ignore[union-attr]
                imports += IMPORT.findall(COMMENT.sub("", text))
    (TARGET / f"{name}-{version}.tar.gz").write_bytes(data)
    print(f"{name} {version}: {len(data) / 1e3:.0f} kB")
    return imports


if __name__ == "__main__":
    main()
