"""Figures drawn in Typst, each family with the package made for it (FAMILIES): geometry
with ctz-euclide (marks at their segment's middle, angles between their rays), graphs with
lilaq (a curve computed from its function), sets with cetz-venn, diagrams with fletcher,
circuits with ohmage, chemistry with typed-smiles (a molecule from its SMILES, reactions) and
alchemist (Lewis structures, polarity), timelines with cetz (our timeline function),
maps with our atlas (notosaurus-atlas: Natural Earth's countries and cities, a repository of its own),
clocks with cetz (our clock function: its hands placed by the time), solids with cetz (our
cuboid, prism, pyramid in cavalier perspective, their hidden edges computed; cylinder, cone,
sphere as textbooks draw them, in proportion), charts and phylogenetic trees with cetz (our
chart and phylogeny functions: a tree built from what each species has), sequences aligned
in Typst (our sequences function: letters in columns, their differences framed, computed), a body's vectors with cetz
(our mechanics function: each given by its direction, on an orbit, a plane, a slope), tables of
values in Typst (our value-table function: cells measured, totals summed, arrows beside it),
Scratch scripts with blockst (each block drawn from its text, one Scratch doesn't have refused),
light's rays with cetz (our refraction and lens functions: the Snell-Descartes angle, the image
and its rays computed), music with typed-scores (a staff, its notes engraved from their text).
What can be computed is, never placed by eye. Each family's rule and Typst: typst_rules/.

The family is the one the AI gave with the figure's description (models.Card.figure_kind),
else a light call picks it from the description (FAMILY_RULES; none of them: the figure is
drawn as SVG, figure_svg.py); the AI then writes the figure's Typst with that family's
rule (Family.rules), after its preamble (Family.preamble: its packages, the page), its slips
mended first (source(): typst_source.py makes it what the AI meant). It is compiled in a
process of its own, cut after COMPILE_S seconds, with the packages and the fonts shipped here
(typst/: one archive per package, the atlas's pinned by its lock, atlas_lock; unpacked once in
the cache, packages(); fonts/: nothing downloaded), in an empty folder, nothing read or loaded
but them (FORBIDDEN refused first).
The SVG keeps its colours (a lesson's colour code: atoms, a legend) and is cleaned
(figures.clean).
"""

import base64
import contextvars
import functools
import hashlib
import html
import importlib.util
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from xml.etree import ElementTree

from pydantic import BaseModel, Field

from . import figures, files, text_size, typst_source
from .atlas_lock import (  # noqa: F401
    ATLAS,
    HISTORY,
    LOCK,
    PackagesUnavailable,
    fetch_locked,
    is_locked,
    locked,
    locked_archive,
    locked_archives,
)

HERE = Path(__file__).parent
ARCHIVES = HERE / "typst"  # <name>-<version>.tar.gz, as Typst Universe publishes them (tools/typst_packages.py)
FONTS = HERE / "fonts"
COMPILE_S = 15  # a figure compiles in well under a second; a loop never ends
MEMORY = 1024 * 1024 * 1024  # bytes, where the system lets us say so
# The compiler's environment: what Python and the system need to start it, nothing else. The
# server's own (an AI service's key, the relay's secrets) never reaches the process that runs
# Typst on code the AI wrote (a flaw in Typst found one day could read it)
COMPILE_ENV_KEPT = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE")


def compile_env() -> dict[str, str]:
    """The compiling process's environment (COMPILE_ENV_KEPT). Two malloc arenas at most
    (glibc): each thread of Typst's (an image drawn: an icon) reserves an arena of 64 MB of
    address space, counted by MEMORY's limit though unused; a heavy map with icons went past
    it ("memory allocation of 144 bytes failed")."""
    kept = {name: value for name, value in os.environ.items() if name.upper() in COMPILE_ENV_KEPT}
    return {**kept, "MALLOC_ARENA_MAX": "2"}


# Every family's text in the font the SVG figures are drawn in (fonts/, shipped): a figure
# reads the same whichever way it was drawn, plainer for a child than Typst's own serif;
# formulas keep their mathematical font
FONT = '#set text(font: "DejaVu Sans")\n'

# What a figure is drawn with, credited with its licence and its page (the licences page:
# Typst, its packages, the maps' data), in figure_credits.json: one list, served to the
# apps by the relay (/v1/credits) and by the computer (/api/credits), so that a package
# added here is credited without a new app (tests/test_licences.py: every one shipped)
CREDITS: list[dict[str, str]] = json.loads((HERE / "figure_credits.json").read_text(encoding="utf-8"))

# For every family: what to draw exactly, and nothing that loads
COMMON = (HERE / "typst_rules" / "common.md").read_text(encoding="utf-8").removesuffix("\n")


@dataclass(frozen=True)
class Family:
    preamble: str  # its packages, before what the AI writes
    rules: str  # its rule: how its package draws, exactly


# Each family's rule and Typst, in typst_rules/: <family>.md, the rule the AI is given, its
# example where it says {example}; <family>.typ, compiled whole (by the tests, in an editor):
# the preamble (its packages, the page, our own functions), then from EXAMPLE on the example
RULES = HERE / "typst_rules"
EXAMPLE = "// ---- What the AI writes, from here (the rule's example: everything above is given)\n"
# What every preamble shares (the decimal separator, numbers written as the language writes
# them, round steps): typst_rules/common.typ, imported by each family's .typ and inlined in
# its preamble, each figure compiled alone from its source
SHARED = '#import "common.typ": *\n'


def _family(name: str) -> Family:
    typst = (RULES / f"{name}.typ").read_text(encoding="utf-8")
    preamble, example = typst.split(EXAMPLE)
    preamble = preamble.replace(SHARED, (RULES / "common.typ").read_text(encoding="utf-8"), 1)
    rule = (RULES / f"{name}.md").read_text(encoding="utf-8")
    return Family(preamble, rule.replace("{example}", example.removesuffix("\n")))


FAMILIES: dict[str, Family] = {
    name: _family(name)
    for name in (
        "geometry",
        "graph",
        "sets",
        "diagram",
        "circuit",
        "chemistry",
        "timeline",
        "map",
        "clock",
        "solid",
        "chart",
        "sequence",
        "phylogeny",
        "mechanics",
        "table",
        "scratch",
        "optics",
        "field",
        "music",
    )
}

# The kinds of figures, said to the AI that describes a figure (models.Card.figure_kind) or
# picks its family (FAMILY_RULES)
KINDS = (HERE / "typst_rules" / "kinds.md").read_text(encoding="utf-8").removesuffix("\n")
FAMILY_RULES = f"A figure for a pupil's flashcard is described below. Which kind of figure is it? {KINDS}."
# a panel of a figure in panels: any kind but panels
PanelKind = Literal[
    "geometry",
    "graph",
    "sets",
    "diagram",
    "circuit",
    "chemistry",
    "timeline",
    "map",
    "clock",
    "solid",
    "chart",
    "sequence",
    "phylogeny",
    "mechanics",
    "table",
    "scratch",
    "optics",
    "field",
    "music",
    "other",
]
FigureKind = Literal[PanelKind, "panels"]


class Kind(BaseModel):
    family: FigureKind


class Panel(BaseModel):
    """One of a figure's panels: its kind, and what it shows, said as a figure's description."""

    family: PanelKind
    description: str


class Panels(BaseModel):
    panels: list[Panel]


PANELS_RULES = (
    "A figure for a pupil's flashcard is described below: it shows several things of different kinds "
    "side by side. Split it into its panels, from left to right, two or three: for each, its kind and "
    "its own description, written as the figure's description is, with every name, value and unit it "
    "gives for that panel, nothing added; what the panels share (a value, a name) written in each that "
    f"shows it. The kinds: {KINDS}."
)


# What a body may not do: load anything (the packages are given), read a file. Refused as
# names wherever Typst reads them as code (code_view), not only as calls: a name held in a
# variable (`#let r = read`), a package's name in a string imported from it (`#let p =
# "@preview/…"`, `import p`), Typst's own library reached by `std` (`std.read`), are calls
# too. A label's or a comment's words never refused ("import / export", "the json format"):
# a string or a text is used as code only through one of these names, written as code.
# `image`, a name a body's code may hold as a label's word (`content(…, "image")` aside), is
# given another value instead (SHADOWED): the body's `image`, however it is reached, draws
# nothing and says so.
FORBIDDEN_WORDS = ("import", "include", "eval", "std", "read", "json", "csv", "yaml", "toml", "xml", "cbor", "plugin")
# (a data format's text written or read from a string, `json.encode(…)`, reads no file)
FORBIDDEN = re.compile(rf"(?<![\w-])({'|'.join(FORBIDDEN_WORDS)})(?![\w-])(?!\.(?:en|de)code(?![\w-]))")
# after the preamble: its own functions keep Typst's (icon(): a function keeps the names it was
# defined with)
SHADOWED = '#let image(..args) = panic("No image: only drawing commands.")\n'
# The modules a preamble imports whole ("#import "@preview/cetz:0.5.3"", "… as lq"): a body
# may import from them (`import cetz.draw: *`), never anything else; the module it imports
# from never given another value (`cetz = (draw: "@preview/…")`): its name always followed by
# a field
MODULES = sorted(
    {
        alias or source.removeprefix("@preview/").partition(":")[0]
        for family in FAMILIES.values()
        for source, alias, listed in re.findall(
            r'^#import\s+"(@preview/[^"]+)"\s*(?:as\s+([\w-]+))?\s*(?::\s*([^\n]*))?$', family.preamble, re.M
        )
        if alias or not listed
    }
)
_MODULE_IMPORT = re.compile(
    rf"(?<![\w-])import\s+({'|'.join(map(re.escape, MODULES))})(?:\.[A-Za-z_][\w-]*)*(?=[ \t]*(?::|as\b|[;\n}}]|$))"
)


# Statements an embedded `#` starts in a text, that run to the line's end (`#let r = read`)
_STATEMENTS = frozenset(
    ("let", "set", "show", "import", "include", "if", "for", "while", "context", "return", "break", "continue")
)


def _closing(text: str, start: int, end: str) -> int:
    """Where `end` closes what opens at start (a string's quote, a raw's backticks): just
    past it; -1 when it never does."""
    i = start
    while i < len(text):
        if text[i] == "\\" and end == '"':
            i += 2
        elif text.startswith(end, i):
            return i + len(end)
        else:
            i += 1
    return -1


def _comment_end(text: str, i: int) -> int:
    """Just past the comment starting at i (`//` to the line's end, `/* … */` nested); -1
    when a block comment never closes."""
    if text.startswith("//", i):
        end = text.find("\n", i)
        return len(text) if end < 0 else end
    depth = 0
    while i < len(text):
        if text.startswith("/*", i):
            depth, i = depth + 1, i + 2
        elif text.startswith("*/", i):
            depth, i = depth - 1, i + 2
            if not depth:
                return i
        else:
            i += 1
    return -1


def code_view(body: str) -> str | None:
    """The body as Typst reads its code: what is code kept where it stands, the rest (a text,
    a string, a comment, a raw text) blanked, its lines kept. The body is a text (markup): `#`
    starts code there, one expression (`#f(x)[y].z`) or a statement to the line's end (`#let
    …`), `{…}` and `(…)` are code, `[…]` a text again, `$…$` a formula (its names code too).
    Where it can't be told (a string, a comment, a bracket never closed), None: every word then
    checked. What is unsure is taken as code: a text's `[` nests nothing (its first `]` closes
    it), a `//` after `:` is a link, not a comment."""
    out = [c if c == "\n" else " " for c in body]
    stack: list[list] = [["markup", None, True]]  # kind, its closing character, started
    i, n = 0, len(body)
    while i < n:
        kind, closer, started = stack[-1]
        c = body[i]
        if c == "`" and kind != "math":  # a raw text: `x`, ```x```; two alone an empty one
            run = len(body[i:]) - len(body[i:].lstrip("`"))
            end = i + run if run == 2 else _closing(body, i + run, "`" * run)
            if end < 0:
                return None
            if kind == "embed":
                stack[-1][2] = True
            i = end
            continue
        if kind in ("markup", "math"):
            if c == "\\":
                i += 2
            elif body.startswith(("//", "/*"), i) and not (kind == "markup" and body[i - 1 : i] == ":"):
                i = _comment_end(body, i)
                if i < 0:
                    return None
            elif c == "#":
                i += 1
                if i < n and (body[i].isalpha() or body[i] == "_"):
                    word = re.match(r"[^\W\d][\w-]*", body[i:])
                    statement = word is not None and word.group(0) in _STATEMENTS
                    stack.append(["line" if statement else "embed", None, False])
                elif i < n and body[i] in '{(["':
                    stack.append(["embed", None, False])
            elif kind == "math" and c == '"':
                i = _closing(body, i + 1, '"')
                if i < 0:
                    return None
            elif kind == "math" and (c.isalnum() or c == "_"):
                start = i
                while i < n and (body[i].isalnum() or body[i] == "_"):
                    i += 1
                out[start:i] = body[start:i]
            elif c == "$" and kind == "markup":
                stack.append(["math", "$", True])
                i += 1
            elif c == closer:  # a text's `]`, a formula's `$`
                stack.pop()
                i += 1
            else:
                i += 1
            continue
        # code: a block's, an embedded expression's (embed), a statement's (line)
        if kind == "embed" and started and not (c.isalnum() or c in "_-.([{"):
            stack.pop()  # the expression ends: a text again
            continue
        if kind == "line" and c in "\n;":
            rest = body[i + 1 :].lstrip()
            if c == "\n" and re.match(r"else(?![\w-])", rest):  # `}` then `else` on the next line
                i += 1
                continue
            stack.pop()
            continue
        if kind == "line" and (c == "]" or (c == "$" and stack[-2][0] == "math")):
            stack.pop()  # the statement ends with the text or the formula it is in
            continue
        if kind == "embed":
            stack[-1][2] = True
        if c == '"':
            i = _closing(body, i + 1, '"')
            if i < 0:
                return None
        elif body.startswith(("//", "/*"), i):
            i = _comment_end(body, i)
            if i < 0:
                return None
        elif c in "({":
            out[i] = c
            stack.append(["code", ")" if c == "(" else "}", True])
            i += 1
        elif c == "[":
            stack.append(["markup", "]", True])
            i += 1
        elif c == "$":
            stack.append(["math", "$", True])
            i += 1
        elif c in ")}]":
            if kind != "code" or c != closer:
                return None  # closes what isn't open
            out[i] = c
            stack.pop()
            i += 1
        else:
            out[i] = c
            i += 1
    if any(kind in ("code", "math") or (kind == "markup" and closer) for kind, closer, _ in stack):
        return None  # never closed
    return "".join(out)


def forbidden(body: str) -> str:
    """What a body may not write as code (FORBIDDEN), the first found; "" when it has none.
    Its imports from a preamble's module (MODULES) aside, the module's name always a module's.
    A body whose code can't be told (code_view) has every word checked."""
    code = code_view(body)
    code = body if code is None else code
    rest = _MODULE_IMPORT.sub("", code)
    if found := FORBIDDEN.search(rest):
        return found.group(1)
    for module in sorted({m.group(1) for m in _MODULE_IMPORT.finditer(code)}):
        if re.search(rf"(?<![\w.-]){re.escape(module)}(?![\w-])(?!\.)", rest):
            return module
    return ""


# A package's import ("#import "@preview/lilaq:0.7.0" as lq", "…: diagram, node, edge"), and
# what a figure's Typst calls: credited for what it uses only (made_with)
_IMPORT = re.compile(r'^#?import\s+"([^"]+)"\s*(?:as\s+([\w-]+))?\s*(?::\s*([^\n]*))?$', re.M)
_LET = re.compile(r"^#let\s+([A-Za-z][\w-]*)", re.M)
_NAME = re.compile(r"^[A-Za-z][\w-]*$")


def _items(listed: str) -> set[str]:
    """The names an import lists ("diagram, node, edge as e"): what they're bound to."""
    names = {item.strip().split(" as ")[-1].strip() for item in listed.split(",")}
    return {n for n in names if _NAME.match(n)}


@functools.cache
def _exports(name: str, version: str) -> tuple[frozenset[str], tuple[tuple[str, str, str], ...]]:
    """What a shipped package gives a glob import ("*"): the names its entrypoint defines or
    re-exports, and the packages it imports as modules (their binding, name, version)."""
    path = ARCHIVES / f"{name}-{version}.tar.gz"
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
    used: list[tuple[str, str]] = []
    for source, alias, listed in _IMPORT.findall(preamble):
        if not source.startswith("@preview/"):
            continue
        package, _, at = source.removeprefix("@preview/").partition(":")
        listed = listed.strip()
        reached = f"{alias or package}." in code
        if listed == "*":
            names, modules = _exports(package, at)
            reached = reached or any(_calls(code, n) for n in names)
            for binding, inner, inner_at in modules:
                if f"{binding}." in code and (inner, inner_at) not in used:
                    used.append((inner, inner_at))
        elif listed:
            reached = reached or any(_calls(code, n) for n in _items(listed))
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


def available() -> bool:
    """Typst installed (the typst package): else the figures are drawn as SVG."""
    return importlib.util.find_spec("typst") is not None


class Figure(BaseModel):
    typst: str = Field(description="The figure's Typst, as the rule shows it.")


class Unusable(Exception):
    """Not compiled: what Typst said (for the AI to correct it), or why it was refused."""


class TooSmall(Unusable):
    """Drawn, but its text too small to read once fitted to a card (readable_px): its SVG and
    that text's height in px, kept when no drawing again does better."""

    def __init__(self, message: str, svg: str, px: float):
        super().__init__(message)
        self.svg = svg
        self.px = px


CARD_PX = text_size.CARD_PX
# A figure's text under this, once fitted to a card, is too small to read: measured in every
# figure of the subjects' benches (3,000 drawings, 1,100 judged right by eye at 320 px), the
# texts judged unreadable came to 3.3 to 6.9 px (institutions spread 26 cm wide, a cycle in
# one long row); at 7, 18 of the right ones would be drawn again (2 %), at 7.5, 38, none
# more of the unreadable ones caught.
MIN_TEXT_PX = 7.0
# A family whose text and its room are set by its preamble, the AI giving only what it says: a
# timeline's names and years, a tree's species, a chart's bars, read at 6.3 to 7 px (judged
# right, all: a frise of the Second World War, a law of 21 bars); drawn again, the AI could only
# write less. Still refused far below (a box plot's axis spread 65 cm: 4 px).
MIN_TEXT_PX_SET = {"timeline": 6.0, "phylogeny": 6.0, "chart": 6.0}


# An icon under this, once the figure is fitted to a card, is a speck (common.typ's icon(): 1.4
# times its text, a 7 px text's at 10 px): grown round its middle, up to twice its size, so as
# not to lie on what is beside it; smaller still, the figure refused
MIN_ICON_PX = 9.0
MAX_ICON_GROWTH = 2.0
# The icons a figure asked for and didn't get (a word no icon has, an SVG of its own that can't
# be drawn): nothing drawn in their place, their words kept here when the caller asks (the
# bench: what to tag next)
icons_missing: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar("icons_missing", default=None)
_ICON_IMAGE = re.compile(r'<image\b[^>]*href="data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)"[^>]*/>')


def _icons_missing(svg: str) -> str:
    """The figure without the marks of its icons not drawn (common.typ's icon()), their words
    kept in icons_missing."""
    missing = icons_missing.get()

    def drop(m: re.Match) -> str:
        inner = base64.b64decode(m[1]).decode("utf-8", "replace")
        found = re.search(r"<!--notosaurus-icon-missing:(.*?)-->", inner)
        if not found:
            return m[0]
        if missing is not None:
            missing.append(html.unescape(found[1]))
        return ""

    return _ICON_IMAGE.sub(drop, svg)


def _icons_grown(svg: str, growth: float) -> str:
    """The figure, its icons each grown `growth` times round its middle."""

    def grow(m: re.Match) -> str:
        if text_size.ICON_MARK not in base64.b64decode(m[1]).decode("utf-8", "replace"):
            return m[0]
        tag = m[0]
        w = float(re.search(r'\swidth="([\d.]+)"', tag)[1])  # type: ignore[index]
        h = float(re.search(r'\sheight="([\d.]+)"', tag)[1])  # type: ignore[index]
        x = float((re.search(r'\sx="([-\d.]+)"', tag) or [0, 0])[1])
        y = float((re.search(r'\sy="([-\d.]+)"', tag) or [0, 0])[1])
        tag = re.sub(r'\s(x|y|width|height)="[^"]*"', "", tag)
        place = (
            f' x="{x - (growth - 1) * w / 2:.3f}" y="{y - (growth - 1) * h / 2:.3f}"'
            f' width="{w * growth:.3f}" height="{h * growth:.3f}"'
        )
        return tag.replace("<image", "<image" + place, 1)

    return _ICON_IMAGE.sub(grow, svg)


def readable_px(svg: str) -> float | None:
    """The height in px of a figure's smallest text once fitted to a card (text_size); None:
    no text."""
    return text_size.smallest_px(svg)


def too_small(family: str, body: str, svg: str) -> TooSmall | None:
    """The refusal of a figure whose text can't be read on a card, telling the AI its size and
    how to draw it so it can; None when it can be read."""
    px = readable_px(figures_clean(svg) if family == "scratch" else svg)
    least = MIN_TEXT_PX_SET.get(family, MIN_TEXT_PX)
    if px is None or px >= least:
        return None
    width, height = text_size.size(svg)
    said = (
        f"Too small to read on a card: it is {width:.0f} wide and {height:.0f} high (Typst's pt); fitted to a "
        f"phone ({CARD_PX[0]} px wide, {CARD_PX[1]} high), its smallest text is {px:.1f} px high, {least:g} at "
        "least. Draw it more compactly, so that it fits a card at nearly its own size: "
    )
    if family == "diagram":
        said += "fewer boxes side by side, each box's text and each arrow's words shorter, no text made smaller"
        if re.search(r"(?<![\w.-])diagram\s*\(", body):  # fletcher's nodes, placed by the AI
            said += "; boxes joined by arrows that are no chain, cycle or flowchart drawn by #scheme, which places them"
            said += " itself"
        said += "."
    else:
        said += "less wide or less high (a smaller scale, things closer together, shorter words), no text made smaller."
    return TooSmall(said, svg, px)


def figures_clean(svg: str) -> str:
    """The SVG cleaned as a card shows it (figures.clean: blockst's blocks drawn in their place)."""
    try:
        return figures.clean(svg)
    except figures.FigureError:  # refused by the cleaning, as it is on the way to the card
        return svg


# The preambles' (common.typ): the separator their own numbers are written with, set here
SEPARATOR = '#let decimal-separator = "."'


def source(family: str, body: str, lenient: str = "") -> str:
    """The Typst document of a figure of `family`: its preamble, then what the AI wrote (after
    `lenient`, the Typst making its package lenient: LENIENT)."""
    # "<" and ">" written as HTML's entities (an arrow "-|&gt;"): Typst has none of them
    body = typst_source.PACKAGE_IMPORT.sub("", body).replace("&gt;", ">").replace("&lt;", "<")
    if family == "diagram":
        marked = typst_source.EDGE_MARKS.sub(typst_source.unbarred, body)
        edged = typst_source.edges(marked, lambda a: typst_source.labels_aside(typst_source.unworded(a)))
        body = typst_source.broken_lines(edged)
    if family == "circuit":
        body = typst_source.joined_ends(body)
    _refuse_forbidden(body)
    body = typst_source.latex_math(typst_source.no_fractions(typst_source.unshadowed(body)))
    separator = typst_source.decimal_separator(body)
    body = typst_source.decimal_commas(body, separator == ",")
    preamble = FAMILIES[family].preamble.replace(SEPARATOR, f'#let decimal-separator = "{separator}"')
    if "#let diagram-apart(" in preamble:
        body = typst_source.LQ_DIAGRAM.sub("diagram-apart", body)
    if "#let line-kept(" in preamble:
        body = typst_source.LQ_LINE.sub("line-kept", body)
    # checked again as it is compiled: a rewrite may turn what was no code into code (a quote
    # unescaped in a formula ends a string there, what followed it read as code)
    _refuse_forbidden(body)
    return FONT + preamble + SHADOWED + lenient + body.strip() + "\n"


def _refuse_forbidden(body: str) -> None:
    """Unusable, telling the AI the word, when the body writes as code what it may not (forbidden)."""
    if word := forbidden(body):
        raise Unusable(
            "Only drawing commands: no import (but from a module given: import cetz.draw: *), include, "
            f'file or plugin. "{word}" is refused, even held in a variable or in a text: write it otherwise.'
        )


COMPILER = HERE / "typst_compile.py"  # run apart: a figure that loops never stops the server


# The maps' atlas, a repository of its own, its two packages pinned by its lock (atlas_lock:
# their archives never committed, fetched once). A change of them tried before it is released
# (the figure bench): NOTOSAURUS_ATLAS_DIR, a checkout of it, drawn with instead
ATLAS_DIR = "NOTOSAURUS_ATLAS_DIR"


def archives() -> list[Path]:
    """Every package's archive the figures are drawn with: the committed ones (Typst
    Universe's, ours: typst/), and the locked atlas's (an older one left beside them ignored)."""
    committed = [a for a in ARCHIVES.glob("*.tar.gz") if not is_locked(a.name)]
    return sorted([*committed, *locked_archives()], key=lambda a: a.name)


@dataclass(frozen=True)
class _AtlasDev:
    libs: dict[str, list[Path]]  # each locked package's code, the checkout's: its .typ files
    data: dict[str, Path]  # the archive each one's data is read from
    key: str  # what they hold: another key, another folder


def _atlas_dev(shipped: dict[str, Path]) -> _AtlasDev | None:
    """The atlas of NOTOSAURUS_ATLAS_DIR's checkout, when set: each package's code (its .typ
    files, packages/<name>/*.typ: its lib.typ and the files it imports, since 0.25.0 in several),
    on the data of its newest build (dist/, its tools/atlas.py's), else of the locked archive."""
    folder = os.environ.get(ATLAS_DIR)
    if not folder:
        return None
    libs = {name: sorted((Path(folder) / "packages" / name).glob("*.typ")) for name in shipped}
    if missing := [
        str(Path(folder) / "packages" / n / "lib.typ")
        for n, code in libs.items()
        if not any(f.name == "lib.typ" for f in code)
    ]:
        raise FileNotFoundError(f"{ATLAS_DIR}={folder}: no {', '.join(missing)} (a notosaurus-atlas checkout)")
    data = {}
    for name, archive in shipped.items():
        built = sorted(
            (
                a
                for a in Path(folder).glob(f"dist/{name}-*.tar.gz")
                if re.fullmatch(rf"{re.escape(name)}-[\d.]+\.tar\.gz", a.name)
            ),
            key=lambda a: a.stat().st_mtime_ns,
        )
        data[name] = built[-1] if built else archive
    held = b"".join(f.name.encode() + f.read_bytes() for code in libs.values() for f in code)
    stats = " ".join(f"{d.resolve()} {d.stat().st_size} {d.stat().st_mtime_ns}" for d in data.values())
    return _AtlasDev(libs, data, hashlib.sha256(held + stats.encode()).hexdigest())


def _as_locked(lib: str, versions: dict[str, str]) -> str:
    """A checkout's lib.typ importing the locked packages at their locked versions (the folders
    they are unpacked in)."""
    for name, version in versions.items():
        lib = re.sub(rf'"@preview/{re.escape(name)}:[\d.]+"', f'"@preview/{name}:{version}"', lib)
    return lib


def packages() -> Path:
    """The packages' folder Typst reads (preview/<name>/<version>/), unpacked from the
    archives once, in the cache: under a name made of the archives' own (the locked ones'
    sha256 too), so that a package changed is a new folder; written aside then renamed, never
    seen half unpacked. The atlas of NOTOSAURUS_ATLAS_DIR instead of the locked one when set
    (_atlas_dev), at the locked versions (the ones typst_rules/map.typ imports)."""
    every = archives()
    locks = locked()
    shipped = {name: next(a for a in every if a.name == lock.file) for name, lock in locks.items()}
    dev = _atlas_dev(shipped)
    names = [a.name for a in every] + [lock.sha256 for lock in locks.values()] + ([dev.key] if dev else [])
    key = hashlib.sha256("\n".join(names).encode()).hexdigest()[:12]
    folder = files.cache_dir(f"typst-{key}")
    if folder.is_dir():
        return folder
    folder.parent.mkdir(parents=True, exist_ok=True)
    aside = Path(tempfile.mkdtemp(prefix="typst-", dir=folder.parent))
    try:
        for archive in every:
            name, version = archive.name.removesuffix(".tar.gz").rsplit("-", 1)
            unpacked = aside / "preview" / name / version
            checkout = dev is not None and name in dev.libs and archive == shipped[name]
            with tarfile.open(dev.data[name] if dev and checkout else archive, mode="r:gz") as tar:
                tar.extractall(unpacked, filter="data")
            if dev and checkout:
                versions = {n: lock.version for n, lock in locks.items()}
                for code in dev.libs[
                    name
                ]:  # (the checkout's code over the archive's, its imports at the locked versions)
                    (unpacked / code.name).write_text(
                        _as_locked(code.read_text(encoding="utf-8"), versions), encoding="utf-8"
                    )
                manifest = (unpacked / "typst.toml").read_text(encoding="utf-8")
                manifest = re.sub(r'(?m)^version = ".*"$', f'version = "{version}"', manifest)
                (unpacked / "typst.toml").write_text(manifest, encoding="utf-8")
        os.replace(aside, folder)
        _remove_others(folder)
    except OSError:
        if not folder.is_dir():  # not another process's, unpacked meanwhile
            raise
    finally:
        shutil.rmtree(aside, ignore_errors=True)
    return folder


_UNPACKED = re.compile(r"typst-[0-9a-f]{12}")  # packages()'s folders (not one being written aside)


def _remove_others(folder: Path) -> None:
    """The packages unpacked from other archives (an older version's, about 30 MB each)
    removed, `folder` kept: what can't be (another process still reading it) left as it is,
    a link never followed."""
    try:
        others = [p for p in folder.parent.iterdir() if p != folder and _UNPACKED.fullmatch(p.name)]
    except OSError:
        return
    for other in others:
        if not other.is_symlink() and other.is_dir():
            shutil.rmtree(other, ignore_errors=True)


_SVG_IMAGE = re.compile(r'href="data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)"')
_UNKNOWN_BLOCK = re.compile(r'<path[^>]*fill="#bfbfbf"[^>]*/>((?:(?!<path).)*)', re.IGNORECASE | re.DOTALL)


def _unknown_blocks(svg: str) -> list[str]:
    """The blocks blockst drew grey in a Scratch script, as their words read: the ones Scratch
    doesn't have in that language (a block's words of the AI's own, "tourner à droite de"),
    drawn without an error."""
    found = []
    for data in _SVG_IMAGE.findall(svg):
        inner = base64.b64decode(data).decode("utf-8", "replace")
        for after in _UNKNOWN_BLOCK.findall(inner):
            words = re.findall(r"<text[^>]*>([^<]*)</text>", after)
            found.append(html.unescape(" ".join(w.strip() for w in words if w.strip())))
    return found


@functools.cache
def _if_words() -> frozenset[str]:
    """The first word of Scratch's "if" block in each language blockst has ("si", "if",
    "falls"…), read from its own translations (its plugin)."""
    plugins = packages().glob("preview/blockst/*/libs/scratch/plugins/scratchblocks_wasm.wasm")
    text = "".join(p.read_bytes().decode("utf-8", "replace") for p in plugins)
    return frozenset(m.split()[0] for m in re.findall(r'CONTROL_IF = "([^"%]+)%1', text) if m.split())


def _without_if_arrows(svg: str) -> str:
    """blockst draws a loop's arrow at the foot of an "if" block too, as if it looped: the
    arrow kept for loops only (repeat, forever), an "if"'s dropped (its first word its
    language's, _if_words). Another image (an icon) left as it is: written again, it would lose
    its comments, an icon's mark (text_size.ICON_MARK) among them."""

    def inner(m: re.Match) -> str:
        drawn = ElementTree.fromstring(base64.b64decode(m.group(1)).decode("utf-8"))
        dropped = False
        for block in drawn.iter():
            arrows = [c for c in block if c.tag.endswith("use") and c.get("href") == "#sb-loopArrow"]
            first = next((c.text or "" for c in block if c.tag.endswith("text") and (c.text or "").strip()), "")
            if arrows and first.strip() in _if_words():
                for arrow in arrows:
                    block.remove(arrow)
                dropped = True
        if not dropped:
            return m.group(0)
        ElementTree.register_namespace("", "http://www.w3.org/2000/svg")
        out = ElementTree.tostring(drawn, encoding="unicode")
        return f'href="data:image/svg+xml;base64,{base64.b64encode(out.encode()).decode()}"'

    return _SVG_IMAGE.sub(inner, svg)


def compiled(document: str, label: str = "", queried: list | None = None) -> str:
    """A Typst document's SVG, compiled apart (COMPILER); Unusable when Typst refuses it (its
    message) or takes too long. With a `label`, the values of its metadata of that label added
    to `queried`."""
    with tempfile.TemporaryDirectory(prefix="notosaurus-figure-") as folder:
        path = Path(folder) / "figure.typ"
        path.write_text(document, encoding="utf-8")
        command = [sys.executable, "-P", str(COMPILER), str(MEMORY), str(path), folder, str(packages()), str(FONTS)]
        try:
            done = subprocess.run(
                command + ([label] if label else []),
                capture_output=True,
                timeout=COMPILE_S,
                env=compile_env(),
            )
        except subprocess.TimeoutExpired as e:
            raise Unusable("It took too long to compile (a loop?): draw it more simply.") from e
        found = Path(folder) / "queried.json"
        if label and queried is not None and done.returncode == 0 and found.is_file():
            queried.extend(json.loads(found.read_text(encoding="utf-8")))
    if done.returncode != 0 or not done.stdout:
        said = done.stderr.decode("utf-8", "replace").strip()
        raise Unusable(said[:800].replace(str(path), "figure.typ") or "It didn't compile.")
    return done.stdout.decode("utf-8")


# A family whose package can draw leniently, what it would refuse for a name or a small option
# left out rather than the figure stopped (notosaurus-atlas's map(lenient: true)): the Typst
# that makes it so, put before what the AI wrote, and the label of the metadata listing what
# was left out ((kind, name, said) each)
LENIENT = {"map": ("#let map = map.with(lenient: true)\n", "<notosaurus-atlas-left-out>")}
# What a figure drawn leniently left out, (kind, name) each, kept here when the caller asks
left_out: contextvars.ContextVar[list[tuple[str, str]] | None] = contextvars.ContextVar("left_out", default=None)


def compile_svg(family: str, body: str, lenient: bool = False) -> str:
    """The figure's SVG, its colours as drawn; Unusable when Typst refuses it (its message),
    takes too long or draws nothing (an empty answer: a blank page on the card, never redrawn);
    TooSmall when its text can't be read on a card (too_small). `lenient`, for a family of
    LENIENT: what its package would refuse for a name or a small option left out, kept in
    left_out."""
    if lenient:
        line, label = LENIENT[family]
        queried: list = []
        svg = compiled(source(family, body, lenient=line), label, queried)
        if (kept := left_out.get()) is not None:
            kept.extend((str(x.get("kind", "")), str(x.get("name", ""))) for v in queried for x in (v or ()))
    else:
        svg = compiled(source(family, body))
    if _blank(svg):
        raise Unusable("It draws nothing: the page is blank.")
    if family == "scratch" and (unknown := _unknown_blocks(svg)):
        raise Unusable(
            "Scratch has no block "
            + ", ".join(f'"{block}"' for block in unknown)
            + " (drawn grey): write each block in the words Scratch shows in the language given,"
            " a block of your own defined by Scratch's define block and used with call."
        )
    if family == "scratch":
        svg = _without_if_arrows(svg)
    svg = _fitted(svg)
    if refused := too_small(family, body, svg):
        # kept when no drawing again does better: finished as any figure is, its icons grown
        # as much as they may be
        refused.svg = _finished(family, refused.svg, strict=False)
        raise refused
    return _finished(family, svg)


def _finished(family: str, svg: str, strict: bool = True) -> str:
    """The figure as a card shows it: its icons not drawn dropped, its small icons grown (an
    icon too small even so refused, Unusable, when `strict`; else grown all it may be), a map's
    outlines rounded."""
    svg = _icons_missing(svg)
    if (icons := text_size.icons_px(svg)) and min(icons) < MIN_ICON_PX:
        if MIN_ICON_PX / min(icons) > MAX_ICON_GROWTH and strict:
            raise Unusable(
                f"An icon is too small to see on a card: fitted to a phone ({CARD_PX[0]} px wide), it is "
                f"{min(icons):.1f} px high, {MIN_ICON_PX:g} at least. Give the icons a larger size (icon(…, size: "
                "2em)) or draw the figure more compactly."
            )
        svg = _icons_grown(svg, min(MIN_ICON_PX / min(icons), MAX_ICON_GROWTH))
    # A map's outlines: thousands of points, each written to the billionth of a point by
    # Typst: kept to the tenth (nothing seen changes), the figure several times lighter
    return _compact_text(_merged_paths(_rounded_paths(svg)) if family == "map" else svg)


# What draws something in Typst's SVG: its page's background is one path, the first
_DRAWING = {"path", "use", "image", "text", "rect", "circle", "ellipse", "line", "polyline", "polygon"}


def _blank(svg: str) -> bool:
    """Typst's page with nothing on it but its background."""
    drawn = [e for e in ElementTree.fromstring(svg).iter() if str(e.tag).rsplit("}", 1)[-1] in _DRAWING]
    return len(drawn) <= 1


def _fitted(svg: str) -> str:
    """The page grown to what Typst draws past it (an axis's name lilaq writes past the
    diagram's end: "temps (mi"): figures.fitted."""
    return figures.fitted(svg)


_NUMBER = re.compile(r"-?\d+\.\d{2,}")
# Typst's ids (a glyph's, a clip's): a letter and 32 hexadecimal digits, each written again at
# every use of it
_LONG_ID = re.compile(r'id="([A-Za-z])([0-9A-F]{32})"')
# A glyph drawn: its use, alone in a group of its own word's, or its word's letters together
_GLYPHS = re.compile(r"<g( [^>]*)?>((?:<use [^>]*/>)+)</g>")
_ATTRIBUTE = re.compile(r' ([\w:-]+)="([^"]*)"')
# (what a use's own: where and which glyph; the rest its looks, the same for a word's letters)
_OWN = {"xlink:href", "href", "x", "y"}
# (an attribute at the value SVG gives it anyway)
_DEFAULTS = {"fill-rule": "nonzero", "stroke-miterlimit": "4"}  # (a letter's x and y kept: where it is)


def _compact_text(svg: str) -> str:
    """The figure's text written once, as SVG lets it be, the same drawn: each glyph's id short
    (Typst's are 33 characters, written again at every letter), an attribute at its default
    value left out, the looks a group's letters share (their colour, a name's white halo, some
    ten attributes) on the group, inherited. A map's names were most of its weight: 446 letters,
    twice each with their halo, 144 KB of a map of the Americas's 239 (200 the most a figure
    takes)."""
    short = {f"{m.group(1)}{m.group(2)}": f"{m.group(1)}{i:x}" for i, m in enumerate(_LONG_ID.finditer(svg))}
    if short:
        svg = re.sub("|".join(re.escape(long) for long in short), lambda m: short[m.group()], svg)

    def group(m: re.Match) -> str:
        uses = [dict(_ATTRIBUTE.findall(use)) for use in re.findall(r"<use [^>]*/>", m.group(2))]
        own = dict(_ATTRIBUTE.findall(m.group(1) or ""))
        looks = {k: v for k, v in uses[0].items() if k not in _OWN}
        shared = {k: v for k, v in looks.items() if all(u.get(k) == v for u in uses) and k not in own}
        if any(set(u) - _OWN - set(shared) for u in uses):  # (a letter's looks of its own: left as they are)
            shared = {}

        def written(attributes: dict) -> str:
            return "".join(f' {k}="{v}"' for k, v in attributes.items() if _DEFAULTS.get(k) != v)

        letters = "".join(f"<use{written({k: v for k, v in u.items() if k not in shared})}/>" for u in uses)
        return f"<g{written(own)}{written(shared)}>{letters}</g>"

    return _GLYPHS.sub(group, svg)


# A path's data as SVG reads it: a command's letter or a number
_PATH_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _rounded_paths(svg: str) -> str:
    """Each path's numbers (its d) to one decimal, written as short as SVG reads them, the same
    drawn: a command's letter not repeated (the one before goes on), a number without its
    leading zero (.8, -.4), no space before a minus nor between a decimal and a "." (1.5.3 is
    1.5 then .3). A map's outlines are most of it: a segment "l -0.8 0.4" becomes "-.8.4"."""

    def one(m: re.Match) -> str:
        return m.group(1) + _short_path(m.group(2)) + m.group(3)

    return re.sub(r'( d=")([^"]*)(")', one, svg)


# A path element as Typst writes it, alone between two others: its attributes, its data
_PATH = re.compile(r'<path\b([^>]*?)\sd="([^"]*)"([^>]*)/>')
# What makes a path more than its shape: never merged (a marker drawn at each end, an id referred to)
_UNMERGED = re.compile(r"\b(marker-start|marker-mid|marker-end|id)=")


def _merged_paths(svg: str) -> str:
    """Paths one after another drawn alike (the same attributes but their data) made one path,
    each a subpath of it, drawn the same: a map's thousand pieces of land or of a tint in a
    few. Only those apart (their boxes, their strokes' width round them, never meeting): two
    shapes that overlap would, made one, paint their overlap once (a see-through tint) or not
    at all (the fill rule). A map's paths several times fewer, a third of its weight or more."""

    def merged(run: list[re.Match]) -> list[str]:
        out: list[str] = []
        group: list[re.Match] = []
        boxes: list[tuple[float, float, float, float]] = []
        for m in run:
            box = _path_box(m.group(2), _stroke_width(m.group(1) + m.group(3)))
            if group and box is not None and all(not _meet(box, b) for b in boxes):
                group.append(m)
                boxes.append(box)
                continue
            if group:
                out.append(_joined(group))
            group, boxes = [m], [box] if box is not None else []
            if box is None:  # (a shape not read: alone)
                out.append(_joined(group))
                group = []
        if group:
            out.append(_joined(group))
        return out

    pieces: list[str] = []
    run: list[re.Match] = []
    at = 0
    for m in _PATH.finditer(svg):
        between = svg[at : m.start()]
        at = m.end()
        if _UNMERGED.search(m.group(1) + m.group(3)):
            pieces.extend(merged(run))
            pieces.extend((between, m.group(0)))
            run = []
            continue
        if run and between.strip() == "" and _attributes(run[-1]) == _attributes(m):
            run.append(m)  # (the space between two paths alike left out)
            continue
        pieces.extend(merged(run))
        pieces.append(between)
        run = [m]
    pieces.extend(merged(run))
    pieces.append(svg[at:])
    return "".join(pieces)


def _attributes(m: re.Match) -> str:
    return m.group(1).strip() + " " + m.group(3).strip()


def _joined(group: list[re.Match]) -> str:
    first = group[0]
    return f'<path{first.group(1)} d="{"".join(m.group(2) for m in group)}"{first.group(3)}/>'


def _stroke_width(attributes: str) -> float:
    if not re.search(r'\bstroke="(?!none")', attributes):
        return 0.0
    width = re.search(r'\bstroke-width="([-\d.]+)', attributes)
    return float(width.group(1)) if width else 1.0


def _meet(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _path_box(data: str, stroke: float) -> tuple[float, float, float, float] | None:
    """The box a path's data draws in (its control points within: never smaller than its
    shape), `stroke` round it; None when it can't be read (an arc, an odd command)."""
    tokens = _PATH_TOKEN.findall(data)
    sizes = {"m": 2, "l": 2, "t": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "z": 0}
    x = y = sx = sy = 0.0
    xs: list[float] = []
    ys: list[float] = []
    start: tuple[float, float] | None = None  # a moveto's point, in the box once something is drawn from it
    command = ""
    i = 0
    while i < len(tokens):
        if tokens[i][0].isalpha():
            command = tokens[i]
            i += 1
            if command in "Zz":
                x, y = sx, sy
                continue
        lower = command.lower()
        if lower not in sizes or lower == "z":
            return None
        n = sizes[lower]
        values = [float(t) for t in tokens[i : i + n]]
        if len(values) < n:
            return None
        i += n
        relative = command.islower()
        if lower != "m" and start is not None:
            xs.append(start[0])
            ys.append(start[1])
            start = None
        if lower == "h":
            x = x + values[0] if relative else values[0]
        elif lower == "v":
            y = y + values[0] if relative else values[0]
        elif lower == "m":
            x, y = (x + values[0], y + values[1]) if relative else (values[0], values[1])
            sx, sy = x, y
            start = (x, y)
            command = "l" if relative else "L"  # (its pairs after it: lines)
            continue
        else:
            for k in range(0, n, 2):  # its points, control points too
                px = x + values[k] if relative else values[k]
                py = y + values[k + 1] if relative else values[k + 1]
                xs.append(px)
                ys.append(py)
            x, y = xs[-1], ys[-1]
        xs.append(x)
        ys.append(y)
    if not xs:
        return None
    return (min(xs) - stroke, min(ys) - stroke, max(xs) + stroke, max(ys) + stroke)


def _short_path(data: str) -> str:
    """A path's data (d) rounded to the tenth and written short (_rounded_paths)."""
    tokens = _PATH_TOKEN.findall(data)
    if any(t in "Aa" for t in tokens):  # an arc's flags are written 0 or 1 unseparated: left as it is
        return _NUMBER.sub(lambda n: f"{float(n.group()):.1f}", data)
    out: list[str] = []
    command = ""  # the command going on: a letter repeated after it is left out
    previous = ""  # the last thing written: whether the next number needs a space before it
    for token in tokens:
        if token[0].isalpha():
            # (after a moveto, its pairs are linetos: its letter, written again, starts a new subpath)
            if token != command or token in "Mm":
                out.append(token)
                previous = token
            command = "l" if token == "m" else "L" if token == "M" else token
            continue
        number = _short_number(float(token))
        # (a space between two numbers but before a minus, which starts one, and a "." after a
        # number that has its own)
        joined = number[0] == "-" or (number[0] == "." and "." in previous)
        if previous and not previous[0].isalpha() and not joined:
            out.append(" ")
        out.append(number)
        previous = number
    return "".join(out)


def _short_number(value: float) -> str:
    """A number to the tenth, written short: 0.8 as .8, -0.4 as -.4, 2.0 as 2, -0.0 as 0."""
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    if text in ("-0", ""):
        return "0"
    if text.startswith("0."):
        return text[1:]
    if text.startswith("-0."):
        return "-" + text[2:]
    return text
