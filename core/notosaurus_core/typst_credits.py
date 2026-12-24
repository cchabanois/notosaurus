"""What a figure was drawn with, credited: Typst and the packages its own Typst really uses
(made_with); and everything shipped, with its licence and its page (CREDITS)."""

import functools
import json
import posixpath
import re
import tarfile
import tomllib
from pathlib import Path

from . import typst_packages
from .atlas_lock import locked, locked_archive
from .typst_families import FAMILIES

HERE = Path(__file__).parent

# What a figure is drawn with, credited with its licence and its page (the licences page:
# Typst, its packages, the maps' data), in figure_credits.json: one list, served to the
# apps by the relay (/v1/credits) and by the computer (/api/credits), so that a package
# added here is credited without a new app (tests/test_licences.py: every one shipped)
CREDITS: list[dict[str, str]] = json.loads((HERE / "figure_credits.json").read_text(encoding="utf-8"))


# A package's import ("#import "@preview/lilaq:0.7.0" as lq", "…: diagram, node, edge"), and
# what a figure's Typst calls: credited for what it uses only (made_with)
_IMPORT = re.compile(r'^#?import\s+"([^"]+)"\s*(?:as\s+([\w-]+))?\s*(?::\s*([^\n]*))?$', re.M)
_LET = re.compile(r"^#let\s+([A-Za-z][\w-]*)", re.M)
# A function given arguments ahead ("#let map = atlas-map.with(…)"): its name, the one it calls
_GIVEN = re.compile(r"^#let\s+([A-Za-z][\w-]*)\s*=\s*([A-Za-z][\w-]*)\.with\(", re.M)
_NAME = re.compile(r"^[A-Za-z][\w-]*$")


def _items(listed: str) -> set[str]:
    """The names an import lists ("diagram, node, edge as e"): what they're bound to."""
    names = {item.strip().split(" as ")[-1].strip() for item in listed.split(",")}
    return {n for n in names if _NAME.match(n)}


@functools.cache
def _exports(name: str, version: str) -> tuple[frozenset[str], tuple[tuple[str, str, str], ...]]:
    """What a shipped package gives a glob import ("*"): the names its entrypoint defines or
    re-exports, and the packages it imports as modules (their binding, name, version)."""
    path = typst_packages.ARCHIVES / f"{name}-{version}.tar.gz"
    if name in (locks := locked()) and version == locks[name].version:
        path = locked_archive(name)
    if not path.is_file():
        return frozenset(), ()
    with tarfile.open(path, mode="r:gz") as tar:
        try:
            meta = tomllib.loads(tar.extractfile("typst.toml").read().decode())  # type: ignore[union-attr]
        except KeyError:
            return frozenset(), ()
        names: set[str] = set()
        modules: list[tuple[str, str, str]] = []

        def read(file: str, seen: set[str]) -> None:
            if file in seen:
                return
            seen.add(file)
            try:
                text = tar.extractfile(file).read().decode("utf-8", "replace")  # type: ignore[union-attr]
            except KeyError:
                return
            names.update(_LET.findall(text))
            for source, alias, listed in _IMPORT.findall(text):
                listed = listed.strip()
                if source.startswith("@preview/"):
                    package, _, at = source.removeprefix("@preview/").partition(":")
                    if not listed:
                        modules.append((alias or package, package, at))
                    elif listed != "*":
                        names.update(_items(listed))
                elif listed == "*":
                    read(posixpath.normpath(posixpath.join(posixpath.dirname(file), source)), seen)
                elif listed:
                    names.update(_items(listed))

        read(meta["package"]["entrypoint"], set())
    return frozenset(names), tuple(modules)


def _calls(code: str, name: str) -> bool:
    return re.search(rf"(?<![\w.-]){re.escape(name)}\s*\(", code) is not None


ICONS = "notosaurus-icons"  # common.typ's icon(), imported by every family
# A timeline's event with its icon: (date, "text", "word"), the word an icon's
_TIMELINE_ICON = re.compile(r'\(\s*[^()]*?,\s*(?:"[^"]*"|\[[^\]]*\])\s*,\s*"[^"]+"\s*,?\s*\)')


def used_packages(family: str, body: str) -> list[tuple[str, str]]:
    """The packages a figure's Typst really uses, among its family's ("ctz-euclide", "0.3.0"):
    a name it calls or a module it reaches ("lq.", "cetz."); our own functions of the preamble
    (timeline, switch) count with what they use."""
    preamble = FAMILIES[family].preamble if family in FAMILIES else ""
    code = body
    # a package's own function the preamble wraps (chemistry's skeletize, its smiles given
    # defaults) stays the package's
    wrapped: set[str] = set()
    for source, _, listed in _IMPORT.findall(preamble):
        if source.startswith("@preview/") and listed.strip() == "*":
            package, _, at = source.removeprefix("@preview/").partition(":")
            wrapped |= _exports(package, at)[0]
        elif source.startswith("@preview/") and listed.strip():
            wrapped |= _items(listed)
    if any(_calls(body, own) for own in _LET.findall(preamble) if own not in wrapped):
        code += "\n" + preamble.split("\n", 2)[-1]  # what our functions call too
    # the functions called through one of the preamble's that gives them arguments ahead
    given = {called for own, called in _GIVEN.findall(preamble) if _calls(code, own)}
    used: list[tuple[str, str]] = []
    for source, alias, listed in _IMPORT.findall(preamble):
        if not source.startswith("@preview/"):
            continue
        package, _, at = source.removeprefix("@preview/").partition(":")
        listed = listed.strip()
        reached = f"{alias or package}." in code
        if listed == "*":
            names, modules = _exports(package, at)
            reached = reached or any(n in given or _calls(code, n) for n in names)
            for binding, inner, inner_at in modules:
                if f"{binding}." in code and (inner, inner_at) not in used:
                    used.append((inner, inner_at))
        elif listed:
            reached = reached or any(n in given or _calls(code, n) for n in _items(listed))
        if package == ICONS:  # in every preamble (common.typ): only a figure that draws an icon
            reached = _calls(body, "icon") or (family == "timeline" and bool(_TIMELINE_ICON.search(body)))
        if reached and (package, at) not in used:
            used.append((package, at))
    return used


@functools.cache
def typst_version() -> str:
    """Typst's own version, the compiler typst-py ships (Typst 0.15.1 in typst-py 0.15.2): its
    sys.version, else the Python package's; "" without Typst."""
    try:
        import json

        import typst

        return json.loads(typst.query(b"#metadata(str(sys.version)) <v>", "<v>", field="value"))[0]
    except Exception:  # an older typst-py, or none
        from importlib.metadata import PackageNotFoundError, version

        try:
            return version("typst")
        except PackageNotFoundError:
            return ""


def made_with(family: str, body: str) -> list[str]:
    """What a figure was drawn with, to credit them: Typst, then the packages its Typst
    really uses ("ctz-euclide 0.3.0"); [] for no family of ours."""
    if family not in FAMILIES:
        return []
    typst = f"Typst {typst_version()}".strip()
    return [typst] + [f"{name} {at}" for name, at in used_packages(family, body)]
