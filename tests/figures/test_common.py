"""What every family's preamble shares (typst_rules/common.typ): numbers written once, as the
figure's language writes them, and round graduation steps for any size of values."""

import itertools
import json
import re

import pytest
import typst

from notosaurus_core import figures_typst, typst_families, typst_packages


def _value(tmp_path, expression: str, separator: str = "."):
    """What common.typ computes, read back (a Typst value, as JSON)."""
    common = (typst_families.RULES / "common.typ").read_text(encoding="utf-8")
    page = tmp_path / "query.typ"
    page.write_text(
        common.replace(figures_typst.SEPARATOR, f'#let decimal-separator = "{separator}"')
        + f"\n#metadata({expression}) <value>\n",
        encoding="utf-8",
    )
    return json.loads(
        typst.query(
            str(page), "<value>", field="value", one=True, format="json", package_path=str(typst_packages.packages())
        )
    )


def test_every_family_gets_its_decimal_separator_from_common():
    """One separator, set by figures_typst.source in one place: a family defining its own would
    keep a point in French."""
    for name, family in typst_families.FAMILIES.items():
        typ = (typst_families.RULES / f"{name}.typ").read_text(encoding="utf-8")
        assert "#let decimal-separator" not in typ, name
        if "decimal-separator" in typ or "written-number(" in typ:
            assert typst_families.SHARED in typ and figures_typst.SEPARATOR in family.preamble, name


@pytest.mark.parametrize(
    ("x", "options", "separator", "written"),
    [
        (0.5, "", ",", "0,5"),
        (0.5, "", ".", "0.5"),
        (3 * 0.1, "", ",", "0,3"),  # 0.30000000000000004 as Typst's str writes it
        (-2, "", ",", "−2"),
        (-0.0000001, "", ",", "0"),  # no "−0"
        (3, "digits: 1, zeros: true", ",", "3,0"),
        (2.96, "digits: 1", ",", "3"),
        (-1.25, "digits: 2, zeros: true", ".", "−1.25"),
        (9999, "", ",", "9999"),
        (2500000, "", ",", "2 500 000"),
        (12345.5, "", ",", "12 345,5"),
    ],
)
def test_a_number_written_as_the_language_writes_it(tmp_path, x, options, separator, written):
    args = f"{x!r}" + (f", {options}" if options else "")
    assert _value(tmp_path, f"written-number({args})", separator) == written


@pytest.mark.parametrize(
    ("span", "most", "step"),
    [(10, 10, 1), (8, 10, 1), (25, 10, 2.5), (2500000, 10, 250000), (90000, 8, 20000), (0.05, 10, 0.005)],
)
def test_a_round_step_for_any_size_of_values(tmp_path, span, most, step):
    """A city's inhabitants (millions) as well as a probability (hundredths): the steps once
    stopped at 10 000 and started at 0,1."""
    assert _value(tmp_path, f"round-step({span}, {most})") == pytest.approx(step)


def test_a_line_chart_of_millions_draws():
    """A population over the years: the graduation's step once came back none past 80 000."""
    body = '#chart(kind: "line", values: ((1990, 1200000), (2000, 1900000), (2010, 2500000)))'
    assert figures_typst.compile_svg("chart", body).startswith("<svg")


@pytest.mark.parametrize(
    ("family", "body"),
    [
        (
            "geometry",
            "#ctz-canvas({ ctz-init()\n"
            " ctz-draw-axes(xmin: -1, xmax: 1.5, ymin: -1, ymax: 1.5, xstep: 0.5, ystep: 0.5) })",
        ),
        ("mechanics", '#mechanics(support: "plane", vectors: (("F", 30.5),), marked: ("F",))'),
    ],
)
def test_numbers_the_preamble_computes_follow_the_language(family, body):
    """An axis's 0,5 and a marked angle's 30,5° were written with a point in French."""
    french, english = (figures_typst.compile_svg(family, f'#set text(lang: "{lang}")\n{body}') for lang in ("fr", "en"))
    assert french != english


def test_no_family_writes_again_what_common_shares():
    """A helper copied into a family drifts from the shared one (four ways of writing a number,
    three of them wrong): each family uses common.typ's, never a #let of the same name."""
    common = (typst_families.RULES / "common.typ").read_text(encoding="utf-8")
    shared = set(re.findall(r"^#let ([\w-]+)", common, re.M))
    assert {"written-number", "_add", "_off", "_gap", "_plain"} <= shared
    for name in typst_families.FAMILIES:
        typ = (typst_families.RULES / f"{name}.typ").read_text(encoding="utf-8")
        again = {
            n for n in shared if re.search(rf"^\s*#?let {re.escape(n)}(?![\w-])", typ, re.M)
        }  # a Typst name goes on past "-"
        assert not again, (name, again)


def test_a_vectors_name_with_its_arrow():
    """`$vec(n)$` written for a vector's name came out "(n)", Typst's column of coordinates
    (2 drawings in 3): a single name gets its arrow, several entries stay a column."""
    one = figures_typst.compile_svg(
        "graph", "#lq.diagram(width: 4cm, height: 4cm, lq.plot((0, 1), (0, 1)), lq.place(0.5, 0.5, $vec(n)$))"
    )
    arrow = figures_typst.compile_svg(
        "graph", "#lq.diagram(width: 4cm, height: 4cm, lq.plot((0, 1), (0, 1)), lq.place(0.5, 0.5, $arrow(n)$))"
    )
    assert one == arrow
    column = figures_typst.compile_svg(
        "graph", "#lq.diagram(width: 4cm, height: 4cm, lq.plot((0, 1), (0, 1)), lq.place(0.5, 0.5, $vec(1, 2)$))"
    )
    assert column != arrow


@pytest.mark.parametrize(
    ("obstacle", "gap"),
    [
        ("(point: (3, 0))", 2),  # beside the box's right edge (x = 1)
        ("(point: (0.5, 0))", -0.5),  # inside: how deep
        ("(segment: ((-3, 0), (3, 0)))", -1),  # across it, both ends outside: through its middle
        ("(segment: ((2, -3), (2, 3)))", 1),  # parallel to its right edge
        ("(segment: ((3, 3), (4, 4)))", 2),  # from its corner (1, 1), the box grown squarely
        ("(segment: ((0, 3), (3, 0)))", 0.5),  # slanted past its corner: never rounded off
        ("(circle: ((0, 0), 5))", 5 - 2**0.5),  # round it: from its farthest corner
        ("(circle: ((0, 0), 1))", 0),  # through it
        ("(box: _label-box((4, 0), 1, 1))", 2),
        ("(box: _label-box((1.5, 0), 1, 1))", -0.5),  # on it: how deep
    ],
)
def test_a_names_gap_to_what_is_drawn(tmp_path, obstacle, gap):
    """A name's box (centre 0, 0; half sizes 1, 1) and each kind of obstacle a family draws."""
    assert _value(tmp_path, f"_box-gap(_label-box((0, 0), 1, 1), {obstacle})") == pytest.approx(gap)


def test_a_name_placed_first_clear_else_roomiest(tmp_path):
    """The first spot clear by its margin, in the order the family prefers; none clear: the one
    farthest from what is drawn, never merely the first."""
    spots = "(_label-box((0, 0), 0.5, 0.2), _label-box((2, 0), 0.5, 0.2), _label-box((4, 0), 0.5, 0.2))"
    first = f"_place-label({spots}, ((point: (0, 0)),), margin: 0.1).c"
    assert _value(tmp_path, first) == [2, 0]  # the first one is on the point
    roomiest = f"_place-label({spots}, ((point: (0, 0)), (point: (2.2, 0)), (point: (4, 0.25))), margin: 1).c"
    assert _value(tmp_path, roomiest) == [4, 0]  # none clear by 1: the two first on a point, this 0.05 off
    margins = f"_place-label({spots}, ((point: (0, 0)), (point: (2, 0.6), margin: 0.5)), margin: 0.1).c"
    assert _value(tmp_path, margins) == [4, 0]  # a point's own margin kept


@pytest.mark.parametrize(
    "points",
    [
        [(0, 100), (1, 50), (2, 25), (3, 12), (4, 6)],  # falls all the way, ever slower
        [(0, 0), (1, 8), (5, 10), (6, 30), (20, 31)],  # measures unevenly apart
        [(0, 4), (1, 4), (2, 9), (3, 2), (4, 2)],  # flat, a peak, flat
        [(0, 1), (3, 5)],
    ],
)
def test_a_curve_through_points_never_passes_them(tmp_path, points):
    """The one interpolation of the charts and the graphs: through each point, and between two
    never above nor below them nor turning back (a bump would say what no measure does)."""
    xs, ys = (f"({', '.join(map(str, v))})" for v in zip(*points, strict=True))
    stretches = _value(
        tmp_path,
        f"range({len(points) - 1}).map(k => range(21).map(i => "
        f"_cubic({xs}, {ys}, _monotone-slopes({xs}, {ys}), k, i / 20)))",
    )
    for curve, ((_, start), (_, end)) in zip(stretches, itertools.pairwise(points), strict=True):
        assert (curve[0], curve[-1]) == pytest.approx((start, end))
        steps = [b - a for a, b in itertools.pairwise(curve)]
        assert all(s * (1 if end >= start else -1) >= -1e-9 for s in steps), curve
        if start == end:
            assert curve == pytest.approx([start] * 21)
