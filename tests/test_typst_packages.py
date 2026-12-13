"""tools/typst_packages.py: the packages' archives fetched again, the others removed."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("typst_packages", ROOT / "tools" / "typst_packages.py")
assert _spec and _spec.loader
typst_packages = importlib.util.module_from_spec(_spec)
sys.modules["typst_packages"] = typst_packages
_spec.loader.exec_module(typst_packages)


def test_an_archive_no_package_needs_removed_never_ours():
    """A package replaced (zap by ohmage): its archive removed. Ours, which the script doesn't
    fetch (the atlas, the icons), kept."""
    fetched = {("ohmage", "26.12.6"), ("cetz", "0.5.3")}
    assert not typst_packages.stale("ohmage-26.12.6.tar.gz", fetched)
    assert typst_packages.stale("zap-0.6.0.tar.gz", fetched)
    assert not typst_packages.stale("notosaurus-icons-0.3.1.tar.gz", fetched)
    assert not typst_packages.stale("notosaurus-atlas-0.26.0.tar.gz", fetched)


def test_newer_versions_on_universe_compared_as_numbers():
    """A package Universe has a newer version of: listed with both versions, 0.10.0 after
    0.9.2. One current, or absent from the index (ours), not listed."""
    index = [
        {"name": "cetz", "version": "0.5.2"},
        {"name": "cetz", "version": "0.10.0"},
        {"name": "cetz", "version": "0.9.2"},
        {"name": "lilaq", "version": "0.6.0"},
        {"name": "zap", "version": "0.7.0"},
    ]
    packages = {"cetz": "0.5.2", "lilaq": "0.6.0", "notosaurus-icons": "0.3.1"}
    assert typst_packages.newer(packages, index) == {"cetz": ("0.5.2", "0.10.0")}
