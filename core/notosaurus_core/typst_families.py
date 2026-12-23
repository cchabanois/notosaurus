"""The families of figures drawn in Typst (figures_typst.py): each one's preamble (its packages,
the page, our functions) and rule, read in typst_rules/; and the kinds of figures as the AI is told
them, to describe a figure or to pick its family."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

HERE = Path(__file__).parent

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
