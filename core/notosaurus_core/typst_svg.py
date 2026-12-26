"""What is done to the SVG Typst draws before it goes on a card (figures_typst.compile_svg): its
icons not drawn dropped, the small ones grown, a Scratch script's blocks checked, a map's paths and
text written short. The cleaning every figure goes through, drawn by Typst or not: figures.py."""

import base64
import contextvars
import functools
import html
import re
from xml.etree import ElementTree

from . import text_size, typst_packages

# The icons a figure asked for and didn't get (a word no icon has, an SVG of its own that can't
# be drawn): nothing drawn in their place, their words kept here when the caller asks (the
# bench: what to tag next)
icons_missing: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar("icons_missing", default=None)
_ICON_IMAGE = re.compile(r'<image\b[^>]*href="data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)"[^>]*/>')


def without_missing_icons(svg: str) -> str:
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


def icons_grown(svg: str, growth: float) -> str:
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


_SVG_IMAGE = re.compile(r'href="data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)"')
_UNKNOWN_BLOCK = re.compile(r'<path[^>]*fill="#bfbfbf"[^>]*/>((?:(?!<path).)*)', re.IGNORECASE | re.DOTALL)


def unknown_blocks(svg: str) -> list[str]:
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
    plugins = typst_packages.packages().glob("preview/blockst/*/libs/scratch/plugins/scratchblocks_wasm.wasm")
    text = "".join(p.read_bytes().decode("utf-8", "replace") for p in plugins)
    return frozenset(m.split()[0] for m in re.findall(r'CONTROL_IF = "([^"%]+)%1', text) if m.split())


def without_if_arrows(svg: str) -> str:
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


# What draws something in Typst's SVG: its page's background is one path, the first
_DRAWING = {"path", "use", "image", "text", "rect", "circle", "ellipse", "line", "polyline", "polygon"}


def blank(svg: str) -> bool:
    """Typst's page with nothing on it but its background."""
    drawn = [e for e in ElementTree.fromstring(svg).iter() if str(e.tag).rsplit("}", 1)[-1] in _DRAWING]
    return len(drawn) <= 1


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


def compact_text(svg: str) -> str:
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


def rounded_paths(svg: str) -> str:
    """Each path's points (its d) to one decimal, written as short as SVG reads them, the same
    drawn: each point's own place rounded, never its step from the one before (_rounded_steps);
    a command's letter not repeated (the one before goes on), a number without its
    leading zero (.8, -.4), no space before a minus nor between a decimal and a "." (1.5.3 is
    1.5 then .3). A map's outlines are most of it: a segment "l -0.8 0.4" becomes "-.8.4"."""

    def one(m: re.Match) -> str:
        return m.group(1) + _short_path(m.group(2)) + m.group(3)

    return re.sub(r'( d=")([^"]*)(")', one, svg)


# A path element as Typst writes it, alone between two others: its attributes, its data
_PATH = re.compile(r'<path\b([^>]*?)\sd="([^"]*)"([^>]*)/>')
# What makes a path more than its shape: never merged (a marker drawn at each end, an id referred to)
_UNMERGED = re.compile(r"\b(marker-start|marker-mid|marker-end|id)=")


def merged_paths(svg: str) -> str:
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


# How many numbers each command of a path takes (an arc's flags apart: not read here)
_SIZES = {"m": 2, "l": 2, "t": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "z": 0}


def _path_box(data: str, stroke: float) -> tuple[float, float, float, float] | None:
    """The box a path's data draws in (its control points within: never smaller than its
    shape), `stroke` round it; None when it can't be read (an arc, an odd command)."""
    tokens = _PATH_TOKEN.findall(data)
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
        if lower not in _SIZES or lower == "z":
            return None
        n = _SIZES[lower]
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


def _rounded_steps(tokens: list[str]) -> list[str]:
    """A path's tokens, its relative steps rounded so that each point falls on its own place to
    the tenth: a step rounded alone moved every point after it, and a border drawn twice (once
    by each of two regions, from another start) showed as two lines. As they are when they
    can't be read."""
    out: list[str] = []
    at, start = [0.0, 0.0], [0.0, 0.0]  # where the path is, and its subpath's start
    drawn, drawn_start = [0.0, 0.0], [0.0, 0.0]  # the same as written, to the tenth
    command = ""
    i = 0
    while i < len(tokens):
        if tokens[i][0].isalpha():
            command = tokens[i]
            out.append(command)
            i += 1
            if command in "Zz":
                at, drawn = list(start), list(drawn_start)
                continue
        lower = command.lower()
        n = _SIZES.get(lower, 0)
        values = tokens[i : i + n]
        if not n or len(values) < n or any(v[0].isalpha() for v in values):
            return tokens
        i += n
        to, drawn_to = list(at), list(drawn)
        for k, value in enumerate(values):
            axis = 1 if lower == "v" else 0 if lower == "h" else k % 2
            to[axis] = float(value) + (at[axis] if command.islower() else 0.0)
            drawn_to[axis] = round(to[axis], 1)
            out.append(f"{drawn_to[axis] - (drawn[axis] if command.islower() else 0.0):.1f}")
        at, drawn = to, drawn_to
        if lower == "m":
            start, drawn_start = list(at), list(drawn)
            command = "l" if command == "m" else "L"  # (its pairs after it: lines)
    return out


def _short_path(data: str) -> str:
    """A path's data (d) rounded to the tenth and written short (rounded_paths)."""
    tokens = _PATH_TOKEN.findall(data)
    if any(t in "Aa" for t in tokens):  # an arc's flags are written 0 or 1 unseparated: left as it is
        return _NUMBER.sub(lambda n: f"{float(n.group()):.1f}", data)
    out: list[str] = []
    command = ""  # the command going on: a letter repeated after it is left out
    previous = ""  # the last thing written: whether the next number needs a space before it
    for token in _rounded_steps(tokens):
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
