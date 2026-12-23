"""What the AI writes in Typst, made what it meant before it is compiled (figures_typst.source
calls these): a package imported again dropped (PACKAGE_IMPORT); a diagram's edges as fletcher
reads them (a bar across a line taken out, marks it can't read made the rule's arrow, a shifted
edge's label on its side) and its texts' new lines as breaks; a circuit's ends a hair apart made
to meet; a variable named after a math symbol renamed where code reads it; a grid's fractional
columns sized by their content; decimal commas as the figure's language writes them; lilaq's
diagram and lines drawn by the preamble's own where it has them (LQ_DIAGRAM, LQ_LINE).
"""

import math
import re
from collections.abc import Callable

# A package imported by the AI though its family's preamble gives it ("#import
# "@preview/lilaq:0.7.0" as lq" again): the line dropped rather than the figure refused, an AI
# call saved; a package the preamble doesn't give then fails as any unknown name (Typst says so)
PACKAGE_IMPORT = re.compile(r'^[ \t]*#import[ \t]+"@preview/[^"\n]+"[^\n]*\n?', re.M)


# An edge's string with a bar in it ("-|>", "-|-", "-|->"): fletcher's marks
EDGE_MARKS = re.compile(r'"([-<>|.=~]*\|[-<>|.=~]*)"')


def unbarred(marks: re.Match) -> str:
    """An edge's bars kept only as part of a head ("<|", "|>"): one elsewhere ("-|-", "-|->")
    draws a bar across the line, which no school diagram asks for; the AI's "-||" (two bars)
    meant an arrow, "-|>". Its bar out, an arrow's head is the filled one ("-|->" → "-|>") as
    every other arrow's: the AI writes "-|->" whatever the rule says of fletcher's marks."""
    s = marks.group(1)
    if s == "-||":
        return '"-|>"'
    kept, i = "", 0
    while i < len(s):
        c, i = s[i], i + 1
        if c != "|" or s[i - 2 : i - 1] == "<" or s[i : i + 1] == ">":
            kept += c
        elif kept[-1:] in ("-", ".", "=", "~"):  # the bar out, the line it cut whole again:
            while s[i : i + 1] == kept[-1]:  # "-|-" a plain line, never "--" dashed
                i += 1
    if kept != s:
        kept = re.sub(r"(?<!\|)>$", "|>", re.sub(r"^<(?!\|)", "<|", kept))
    return f'"{kept or "-"}"'


# An edge's marks string fletcher can't read: the AI's light model writes the arrow "-|>" as
# "-|Side", "-|Cli", "-|_", "-| >" or "-|/", the more as two arrows each way are shifted aside,
# Typst refusing the whole figure. Read: a line ("-", "--", "..", "=", "~") with a head at
# either end or none, as the rule and fletcher write them; or a mark named (its
# default-marks.typ). Anything else a slip, its bars already dropped (unbarred).
HEAD = r"(?:<\||\|>|<<|>>|<|>|\||[xo*@])"
READABLE_MARKS = re.compile(rf"{HEAD}?(?:--|-|\.\.|\.|==|=|~){HEAD}?")
MARK_NAMES = {
    "head", "flexihead", "harpoon", "harpoons", "straight", "corner", "solid", "stealth", "latex", "cone",
    "hollow", "circle", "square", "diamond", "bar", "cross", "bracket", "parenthesis", "hook", "hooks", "loop",
    "crowfoot", "glyph", "tilde",
}  # fmt: skip
EDGE_CALL = re.compile(r"(?<![\w.-])edge\(")
STRING = re.compile(r'"(?:[^"\\]|\\.)*"')


def _marks_string(args: str, string: re.Match[str]) -> bool:
    """A string of an edge's that is its marks: an argument of its own (not part of an
    expression), a line or a head first ("-", "<", ".", "=", "~")."""
    text = string.group(0)
    alone = args[: string.start()].rstrip()[-1:] in ("", ",") and args[string.end() :].lstrip()[:1] in ("", ",")
    return alone and (text[1:2] in ("-", "<", ".", "=", "~") or text[1:3] == "|>")


def edges(body: str, fix: Callable[[str], str]) -> str:
    """Each `edge(…)`'s arguments made `fix(arguments)`."""
    out, i = [], 0
    for m in EDGE_CALL.finditer(body):
        if m.start() < i:
            continue
        depth, j = 1, m.end()
        while j < len(body) and depth:
            depth += {"(": 1, ")": -1}.get(body[j], 0)
            j += 1
        out.append(body[i : m.end()] + fix(body[m.end() : j - 1]) + ")")
        i = j
    return "".join(out) + body[i:]


def _readable_marks(marks: str) -> bool:
    """Marks fletcher reads (READABLE_MARKS, MARK_NAMES)."""
    return bool(READABLE_MARKS.fullmatch(marks)) or any(name in marks for name in MARK_NAMES)


def unworded(args: str) -> str:
    """An edge's marks string fletcher can't read (READABLE_MARKS, MARK_NAMES) made the rule's
    arrow ("-|>", "<|-|>" when it began with a head), or dropped where the edge has its marks
    already (another marks string, `marks:`)."""
    strings = [x for x in STRING.finditer(args) if _marks_string(args, x)]
    bad = [x for x in strings if not _readable_marks(x.group(0)[1:-1])]
    marked = len(strings) > len(bad) or re.search(r"(?<![\w-])marks\s*:", args)
    for x in reversed(bad):
        if marked or x is not bad[0]:
            comma = re.match(r"\s*,?", args[x.end() :])
            args = args[: x.start()] + args[x.end() + (comma.end() if comma else 0) :]
        else:
            args = args[: x.start()] + ('"<|-|>"' if x.group(0).startswith('"<') else '"-|>"') + args[x.end() :]
    return args


# An edge shifted aside (one of two arrows each way between two nodes): its label on the side
# it is shifted to, away from its twin (fletcher: a positive shift to the left), whatever side
# the AI wrote: on the other side, the two arrows' labels meet between them.
SHIFT = re.compile(r"(?<![\w-])shift\s*:\s*(-?)\s*\d*\.?\d+\s*(pt|em|mm|cm)?(?=\s*[,)]|\s*$)")
LABEL_SIDE = re.compile(r"(?<![\w-])label-side\s*:\s*(left|right|center)")


def labels_aside(args: str) -> str:
    """A shifted edge's label on its shift's side (SHIFT)."""
    shift = SHIFT.search(args)
    if not shift or not re.search(r"\d*\.?\d*[1-9]", shift.group(0)):
        return args
    side = "right" if shift.group(1) else "left"
    if LABEL_SIDE.search(args):
        return LABEL_SIDE.sub(f"label-side: {side}", args)
    return args + f", label-side: {side}" if "[" in args else args


def broken_lines(body: str) -> str:
    """A text's new line written as a string's ("Accord avec\\nle sujet") or a "\\" glued to
    the next word ("avant\\le verbe"): in Typst's markup a backslash before a letter only
    escapes it ("avecnle", "avantle"), so it becomes the line break meant ("\\ "). Only in a
    text (within [ ]), outside its maths; a string of the code ("…\\n…") is one already."""
    out: list[str] = []
    depth, math, string, i = 0, False, False, 0
    while i < len(body):
        c = body[i]
        if c == "\\" and i + 1 < len(body):
            after = body[i + 1]
            if depth and not math and after.isalpha() and body[i + 1 : i + 3] != "u{":
                out.append("\\ " if after == "n" else "\\ " + after)
            else:
                out.append(c + after)
            i += 2
            continue
        if string:
            string = c != '"'
        elif depth == 0 and c == '"':
            string = True
        elif c == "[":
            depth += 1
        elif c == "]" and depth:
            depth -= 1
            math = math and depth > 0
        elif c == "$" and depth:
            math = not math
        out.append(c)
        i += 1
    return "".join(out)


# The language the AI says its figure is in (its first line, `#set text(lang: "fr")`, the
# description's): numbers written as that language writes them. A decimal comma in these
# (ISO 639-1); a point in the others (English, Chinese, Japanese…) and when none is said.
LANGUAGE = re.compile(r'#set\s+text\([^)]*\blang:\s*"([a-zA-Z]{2,3})"')
DECIMAL_COMMA = frozenset(
    [
        "fr",
        "de",
        "es",
        "it",
        "pt",
        "nl",
        "ca",
        "eu",
        "gl",
        "ro",
        "pl",
        "cs",
        "sk",
        "sl",
        "hr",
        "sr",
        "bs",
        "bg",
        "ru",
        "uk",
        "be",
        "lt",
        "lv",
        "et",
        "fi",
        "sv",
        "da",
        "no",
        "nb",
        "nn",
        "is",
        "tr",
        "el",
        "hu",
        "sq",
        "mk",
        "az",
        "kk",
        "ka",
        "hy",
        "id",
        "vi",
        "af",
    ]
)
MATH = re.compile(r"\$[^$]*\$")


def decimal_separator(body: str) -> str:
    """ "," when the figure's language (its `#set text(lang: …)`) writes a decimal comma, else "."."""
    said = LANGUAGE.search(body)
    return "," if said and said.group(1).lower() in DECIMAL_COMMA else "."


# Math functions of several values: a comma between digits may separate two of them
# (`$vec(3,2)$`), where any other's is a decimal (`$sqrt(2,5)$`)
LISTS = frozenset(["vec", "mat", "cases"])
PAIRS = frozenset(["frac", "binom", "root"])
QUOTED = re.compile(r'\\?"[^"]*\\?"')


def _separators(math: str) -> set[int]:
    """Where a comma between two digits separates two values of a function rather than being a
    decimal one. A list's (LISTS): all of them, unless it writes its separators with a space
    (`vec(2,5, 3)`: 2.5 and 3). A pair's (PAIRS): the one it needs, unless another comma is
    there for it (`frac(x,2,5)`: x over 2.5)."""
    found: set[int] = set()
    calls: list[tuple[str, list[int], list[int]]] = []  # those open: name, commas between digits, others
    hidden = QUOTED.sub(lambda q: "_" * len(q.group(0)), math)  # quoted text: no code, no comma of ours
    for i, c in enumerate(hidden):
        if c == "(":
            name = re.search(r"[A-Za-z]*$", hidden[:i])
            calls.append((name.group(0) if name else "", [], []))
        elif c == ")" and calls:
            name, digits, others = calls.pop()
            if (name in LISTS and not any(hidden[at + 1].isspace() for at in others)) or (name in PAIRS and not others):
                found.update(digits)
        elif c == "," and calls and hidden[i - 1] != "{":  # LaTeX's `{,}`: always a decimal's
            _, digits, others = calls[-1]
            (digits if hidden[i - 1].isdigit() and hidden[i + 1].isdigit() else others).append(i)
    return found


def decimal_commas(body: str, comma: bool) -> str:
    """A decimal comma in maths as the language writes it: Typst's maths spaces a comma out
    ("0, 3"), a quoted one stays tight ("0,3"). LaTeX's own (`0{,}3`, the AI writing LaTeX)
    meant one whatever the language; a comma between digits only in a language writing one
    (a list "1,2" in English stays as it was), and never one separating a function's values
    (`$vec(3,2)$`: _separators), which Typst then read as a single value."""

    def tight(math: re.Match) -> str:
        # maths written in a string (a table's cell, `"$x = 2,5$"`, set as maths by its
        # function): its quotes escaped, the string never cut in two (Typst refused it)
        line = body[body.rfind("\n", 0, math.start()) + 1 : math.start()]
        quote = '\\"' if len(re.findall(r'(?<!\\)"', line)) % 2 else '"'
        written = math.group(0)
        separators = _separators(written) if comma else set()
        # a number quoted in the formula (`$times "1,5"$`) is text, written as it is: its
        # comma left alone, never cut in two strings ("1", "5": "1, 5")
        quoted = [q.span() for q in QUOTED.finditer(written)]

        def tight_comma(found: re.Match) -> str:
            at = found.start()
            latex = "{" in found.group(0)
            if any(start <= at < end for start, end in quoted) or not (latex or (comma and at not in separators)):
                return found.group(0)
            return f"{quote},{quote}"

        return re.sub(r"(?<=\d)(?:\s*\{,\}\s*|,)(?=\d)", tight_comma, written)

    return MATH.sub(tight, body)


def latex_math(body: str) -> str:
    """LaTeX in a formula, as the AI writes it out of habit, made Typst: a subscript or a
    superscript in braces (`$t_{1/2}$`: Typst writes the braces, "t{½}") in parentheses; a
    quote escaped once too often in a formula outside any string (`$t\\" (s)"$`, its JSON's
    escape kept: Typst wrote the code itself under the axis) unescaped; a text written LaTeX's
    way (`$t\\text{ (jours)}$`: Typst read `\\t` and a variable `ext`, and refused the figure)
    quoted, as Typst writes it. A formula inside a string (a table's cell) is left to its
    family (its escaped quotes kept); quoted text in a formula is left as it is."""

    def braces(part: str) -> str:
        return re.sub(r"([_^])\{([^{}]*)\}", r"\1(\2)", part)

    def texts(math: str, quote: str) -> str:
        # `\text{s}`, or half Typst's way, `\text("s")` (in a string, a table's cell: its
        # family's own, never here)
        latex = r"\\(?:text|textrm|mathrm)(?:\{([^{}\"]*)\}|\(\s*\"([^\"]*)\"\s*\))"
        return re.sub(latex, lambda t: f"{quote}{t.group(1) if t.group(1) is not None else t.group(2)}{quote}", math)

    def fixed(math: re.Match) -> str:
        m = math.group(0)
        # inside a string when the line before it opens one: its quotes counted outside formulas
        line = MATH.sub("", body[body.rfind("\n", 0, math.start()) + 1 : math.start()])
        inside = len(re.findall(r'(?<!\\)"', line)) % 2 == 1
        if not inside:
            m = texts(m.replace('\\"', '"'), '"')
        pieces = re.split(r'(\\?"[^"]*\\?")', m)
        return "".join(p if i % 2 else braces(p) for i, p in enumerate(pieces))

    return MATH.sub(fixed, body)


# Math symbols an AI also names its variables after (`#let lambda = 1.5`): in a formula,
# Typst reads a name as the variable in scope before the symbol, so `$lambda$` wrote "1.5"
GREEK = [
    "alpha",
    "beta",
    "gamma",
    "delta",
    "epsilon",
    "zeta",
    "eta",
    "theta",
    "iota",
    "kappa",
    "lambda",
    "mu",
    "nu",
    "xi",
    "omicron",
    "pi",
    "rho",
    "sigma",
    "tau",
    "upsilon",
    "phi",
    "chi",
    "psi",
    "omega",
]
SYMBOL_NAMES = frozenset(GREEK + [g.capitalize() for g in GREEK])
LET_NAME = re.compile(r"\blet\s+([A-Za-z]+)\b")


def _segments(body: str) -> list[tuple[str, str]]:
    """The body cut into pieces, each "code", "text" (within [ ]) or "math" (between two `$`,
    in a text or straight in the code: `place(1, 2, $lambda$)`), with what it holds. A `$`
    escaped or in a string of the code is no formula; a quote in a text is a character."""
    pieces: list[tuple[str, str]] = []
    start, depth, math, string, i = 0, 0, False, False, 0

    def kind() -> str:
        return "math" if math else "text" if depth else "code"

    while i < len(body):
        c = body[i]
        if c == "\\":
            i += 2
            continue
        if string:
            string = c != '"'
        elif c == '"' and depth == 0 and not math:
            string = True
        elif c in "[]$" and not (math and c != "$") and not (c == "]" and not depth):
            pieces.append((kind(), body[start:i]))
            start = i
            if c == "$":
                math = not math
            else:
                depth += 1 if c == "[" else -1
        i += 1
    pieces.append((kind(), body[start:]))
    return pieces


def unshadowed(body: str) -> str:
    """A variable named after a math symbol (`lambda`, `pi`) renamed wherever code reads it,
    so that the same name in a formula is the symbol again, as the AI meant it: in the code,
    the name alone (not a field, `calc.pi`, nor part of a longer name); in a text or a
    formula, only where code is embedded (`#lambda`, `#str(lambda)`)."""
    names = {n for n in LET_NAME.findall(body) if n in SYMBOL_NAMES}
    if not names:
        return body
    alone = re.compile(rf"(?<![\w.-])({'|'.join(sorted(names))})(?![\w]|-[A-Za-z])")

    def renamed(code: str) -> str:
        return alone.sub(r"\1-value", code)

    def embedded(text: str) -> str:
        # `#name`, or a `#call(…)`'s arguments: code within a text or a formula
        out, i = [], 0
        for m in re.finditer(r"#[\w.-]+(\((?:[^()]|\([^()]*\))*\))?", text):
            out.append(text[i : m.start()])
            out.append(renamed(m.group(0)))
            i = m.end()
        return "".join(out) + text[i:]

    return "".join(renamed(s) if k == "code" else embedded(s) for k, s in _segments(body))


# A grid's or a table's columns (rows) given as fractions of the page (`columns: (1fr, 1fr)`):
# a figure's page is as wide as what it holds, so a fraction of it is nothing, every column
# drawn on the others (four molecules one on another). Each such size made `auto`.
TRACKS = re.compile(r"\b(columns|rows)\s*:\s*(\((?:[^()]|\([^()]*\))*\)|[\d.]+fr\b)")
FRACTION = re.compile(r"(?<![\w.])[\d.]*\d\s*fr\b")


def no_fractions(body: str) -> str:
    """Grids' and tables' fractional tracks sized by their content instead (TRACKS)."""
    return TRACKS.sub(lambda m: f"{m.group(1)}: {FRACTION.sub('auto', m.group(2))}", body)


# A circuit's ends meant to meet, the AI leaving them a hair apart (an arrow ending 0.1 short of
# a lamp): the wire cut there, the circuit drawn open. A wire's, a current's arrow's or a branch's end closer
# than JOIN to a point of the circuit's (ohmage's elements, not shapes drawn with cetz) is moved
# onto it, a component's point first: never two of a circuit's points, at least 0.5 apart.
POINT = re.compile(r"\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)")
CALLER = re.compile(r"([\w.-]+)\s*$")
CONNECTORS = {"wire", "current-arrow", "branch"}
JOIN = 0.15


def _caller(body: str, at: int) -> str:
    """The name of the call whose parentheses hold position `at` ("" for none)."""
    depth = 0
    for i in range(at - 1, -1, -1):
        if body[i] == ")":
            depth += 1
        elif body[i] == "(":
            if depth == 0:
                m = CALLER.search(body, 0, i)
                return m.group(1) if m else ""
            depth -= 1
    return ""


def joined_ends(body: str) -> str:
    """A circuit's wires and current's arrows ending a hair from a point of it made to meet it."""
    points = []
    for m in POINT.finditer(body):
        name = _caller(body, m.start())
        if name and "." not in name:  # ohmage's, not a shape drawn with cetz
            points.append((m, (float(m[1]), float(m[2])), name in CONNECTORS))
    targets = sorted({p for _, p, _ in points}, key=lambda p: min(c for _, q, c in points if q == p))
    # Where each point ends up: two connector ends a hair apart both go to the one met first,
    # never each onto the other's (swapped, still apart); a component's point never moves.
    onto: dict[tuple[float, float], tuple[float, float]] = {}

    def final(p: tuple[float, float]) -> tuple[float, float]:
        while p in onto:
            p = onto[p]
        return p

    fixed = {p for _, p, connector in points if not connector}
    for _, point, connector in points:
        if connector and point not in onto and point not in fixed:
            near = [t for t in targets if 0 < math.dist(point, t) < JOIN and final(t) != point]
            if near:
                onto[point] = near[0]
    if not onto:
        return body
    moved = {m.start(): final(p) for m, p, connector in points if connector and p in onto}
    out, i = [], 0
    for m in POINT.finditer(body):
        if m.start() in moved:
            x, y = moved[m.start()]
            out.append(body[i : m.start()] + f"({x:g}, {y:g})")
            i = m.end()
    return "".join(out) + body[i:]


# A diagram drawn by the preamble's own `diagram-apart` where it has one (graph: the ticks'
# names kept apart, computed), the AI writing lilaq's `lq.diagram(…)` as lilaq documents it
LQ_DIAGRAM = re.compile(r"(?<![\w.-])lq\.diagram(?=\s*\()")
# A line drawn by the preamble's `line-kept` where it has one (graph: lilaq's `lq.line` keeps
# its ends in a closure; kept in sight, the names set along the curves stay clear of it)
LQ_LINE = re.compile(r"(?<![\w.-])lq\.line(?=\s*\()")
