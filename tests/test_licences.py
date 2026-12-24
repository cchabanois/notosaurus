"""The libraries' licences page (static/licences.js): the page's own as static/vendor ships
them, each with its licence file."""

import re
import tomllib
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"


def test_the_pages_libraries_as_vendor_ships_them():
    script = (STATIC / "licences.js").read_text(encoding="utf-8")
    listed = re.findall(r'version: "([^"]+)", licence: "([^"]+)", file: "([^"]+)"', script)
    readme = (STATIC / "vendor/README.md").read_text(encoding="utf-8")
    shipped = {
        folder: (version, licence)
        for folder, version, licence in re.findall(r"\| `(\w+)/` \|[^|]*\| `[^`]*@([\d.]+)`[^|]*\| (\S+) \|", readme)
    }
    assert len(listed) == len(shipped) == 4
    for version, licence, file in listed:
        folder = file.split("/")[1]
        assert shipped[folder] == (version, licence), folder  # the README's version and licence
        assert (STATIC / file).is_file()  # its licence, shipped next to it


def test_every_figure_package_shipped_is_credited():
    """Each Typst package shipped (core's typst/ archives, ours too) in the figures' credits
    at its version, with its licence and its page; the maps' data credited with them. One
    list, core's: the relay gives it to the phone (/v1/credits), the computer to its page
    (/api/credits), so that a package added is credited without a new app; the page lists
    none of its own."""
    from notosaurus_core.typst_credits import CREDITS

    listed = {(c["name"], c["version"]) for c in CREDITS}
    from notosaurus_core.typst_packages import archives

    shipped = {re.fullmatch(r"(.+)-([\d.]+)\.tar\.gz", a.name).groups() for a in archives()}
    assert shipped <= listed, shipped - listed
    assert ("Natural Earth", "5.1.2") in listed  # notosaurus-atlas's data (its repository)
    assert {("Unicode CLDR", "46.0"), ("Wikidata", "2026-11")} <= listed  # its names, its places of history
    assert all(c["licence"] and c["url"].startswith("https://") for c in CREDITS)
    script = (STATIC / "licences.js").read_text(encoding="utf-8")
    assert "/api/credits" in script and "typst.app/universe" not in script


def test_the_computer_gives_its_page_the_figures_credits(client):
    """The computer draws its figures itself: its own credits, core's, as the relay gives the phone."""
    from notosaurus_core.typst_credits import CREDITS

    res = client.get("/api/credits")
    assert res.status_code == 200 and res.json() == CREDITS


def test_the_atlas_ships_cldrs_licence():
    """The atlas's names from Unicode CLDR: its licence's copyright and permission notice goes
    with every copy of them (as it asks), in the archive the add-on and the app ship."""
    import tarfile

    from notosaurus_core.atlas_lock import locked_archive

    archive = locked_archive()
    with tarfile.open(archive) as tar:
        assert "MIT License" in tar.extractfile("LICENSE").read().decode()  # its code's
        assert not any(n.startswith("borders/") for n in tar.getnames())  # no GPL-3.0 data in it
        notice = tar.extractfile("LICENSE-CLDR").read().decode()
        assert "LICENSE-CLDR" in tar.extractfile("NOTICE").read().decode()
    assert "UNICODE LICENSE V3" in notice and "Copyright © 2004-2024 Unicode, Inc." in notice


def test_the_atlas_ships_the_past_borders_licence():
    """The borders of past years: OpenHistoricalMap's (CC0), but for parts of borders its
    contributors took from national mapping agencies (CC BY 4.0) and OCHA's Common Operational
    Datasets (CC BY-IGO): each credited with the figures' others, each licence's text beside them
    in the archive the add-on and the app ship, the NOTICE naming each source. No GPL-3.0 data
    since 0.24.0 (historical-basemaps, its release candidates')."""
    import tarfile

    from notosaurus_core.atlas_lock import HISTORY, locked_archive
    from notosaurus_core.typst_credits import CREDITS

    assert any(c["name"] == "OpenHistoricalMap" and c["licence"] == "CC0-1.0" for c in CREDITS)
    assert {"CC-BY-4.0", "CC-BY-3.0-IGO"} <= {c["licence"] for c in CREDITS}
    assert not any(c["name"] == "historical-basemaps" for c in CREDITS)  # (its data no longer shipped)
    archive = locked_archive(HISTORY)
    with tarfile.open(archive) as tar:
        licence = tomllib.loads(tar.extractfile("typst.toml").read().decode())["package"]["license"]
        assert licence == "MIT AND CC0-1.0 AND CC-BY-4.0 AND CC-BY-3.0-IGO"
        by = tar.extractfile("LICENSE-CC-BY-4.0").read().decode()
        igo = tar.extractfile("LICENSE-CC-BY-3.0-IGO").read().decode()
        notice = tar.extractfile("NOTICE").read().decode()
        assert {"borders/1914.cbor", "borders/1942.cbor", "borders/1960.cbor"} <= set(tar.getnames())
    assert "Attribution 4.0 International" in by and "IGO" in igo
    assert "OpenHistoricalMap" in notice and "CC0" in notice
    assert "Kartverket" in notice and "OCHA" in notice
