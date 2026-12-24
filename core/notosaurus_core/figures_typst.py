"""Figures drawn in Typst, each family with the package made for it (typst_families.FAMILIES): geometry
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
mended first (source(): typst_source.py makes it what the AI meant), refused when it does more
than draw (typst_check.py). It is compiled in a
process of its own, cut after COMPILE_S seconds, with the packages and the fonts shipped here
(typst/: one archive per package, the atlas's pinned by its lock, atlas_lock; unpacked once in
the cache, typst_packages.py; fonts/: nothing downloaded), in an empty folder, nothing read or loaded
but them.
The SVG keeps its colours (a lesson's colour code: atoms, a legend), is made ready for a card
(typst_svg.py) and cleaned (figures.clean). What it was drawn with is credited: typst_credits.py.
"""

import contextvars
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel, Field

from . import figures, text_size, typst_check, typst_families, typst_packages, typst_source, typst_svg

HERE = Path(__file__).parent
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
    preamble = typst_families.FAMILIES[family].preamble.replace(SEPARATOR, f'#let decimal-separator = "{separator}"')
    if "#let diagram-apart(" in preamble:
        body = typst_source.LQ_DIAGRAM.sub("diagram-apart", body)
    if "#let line-kept(" in preamble:
        body = typst_source.LQ_LINE.sub("line-kept", body)
    # checked again as it is compiled: a rewrite may turn what was no code into code (a quote
    # unescaped in a formula ends a string there, what followed it read as code)
    _refuse_forbidden(body)
    return FONT + preamble + typst_check.SHADOWED + lenient + body.strip() + "\n"


def _refuse_forbidden(body: str) -> None:
    """Unusable, telling the AI the word, when the body writes as code what it may not (typst_check.forbidden)."""
    if word := typst_check.forbidden(body):
        raise Unusable(
            "Only drawing commands: no import (but from a module given: import cetz.draw: *), include, "
            f'file or plugin. "{word}" is refused, even held in a variable or in a text: write it otherwise.'
        )


COMPILER = HERE / "typst_compile.py"  # run apart: a figure that loops never stops the server


def compiled(document: str, label: str = "", queried: list | None = None) -> str:
    """A Typst document's SVG, compiled apart (COMPILER); Unusable when Typst refuses it (its
    message) or takes too long. With a `label`, the values of its metadata of that label added
    to `queried`."""
    with tempfile.TemporaryDirectory(prefix="notosaurus-figure-") as folder:
        path = Path(folder) / "figure.typ"
        path.write_text(document, encoding="utf-8")
        command = [
            sys.executable,
            "-P",
            str(COMPILER),
            str(MEMORY),
            str(path),
            folder,
            str(typst_packages.packages()),
            str(FONTS),
        ]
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
    if typst_svg.blank(svg):
        raise Unusable("It draws nothing: the page is blank.")
    if family == "scratch" and (unknown := typst_svg.unknown_blocks(svg)):
        raise Unusable(
            "Scratch has no block "
            + ", ".join(f'"{block}"' for block in unknown)
            + " (drawn grey): write each block in the words Scratch shows in the language given,"
            " a block of your own defined by Scratch's define block and used with call."
        )
    if family == "scratch":
        svg = typst_svg.without_if_arrows(svg)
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
    svg = typst_svg.without_missing_icons(svg)
    if (icons := text_size.icons_px(svg)) and min(icons) < MIN_ICON_PX:
        if MIN_ICON_PX / min(icons) > MAX_ICON_GROWTH and strict:
            raise Unusable(
                f"An icon is too small to see on a card: fitted to a phone ({CARD_PX[0]} px wide), it is "
                f"{min(icons):.1f} px high, {MIN_ICON_PX:g} at least. Give the icons a larger size (icon(…, size: "
                "2em)) or draw the figure more compactly."
            )
        svg = typst_svg.icons_grown(svg, min(MIN_ICON_PX / min(icons), MAX_ICON_GROWTH))
    # A map's outlines: thousands of points, each written to the billionth of a point by
    # Typst: kept to the tenth (nothing seen changes), the figure several times lighter
    return typst_svg.compact_text(typst_svg.merged_paths(typst_svg.rounded_paths(svg)) if family == "map" else svg)


def _fitted(svg: str) -> str:
    """The page grown to what Typst draws past it (an axis's name lilaq writes past the
    diagram's end: "temps (mi"): figures.fitted."""
    return figures.fitted(svg)
