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
