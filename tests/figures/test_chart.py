"""The chart family (our chart function): sectors, bars and lines from their values, what is
written, what is refused."""

import io
import itertools
import re

import pytest

from figures.support import _glyphs, drawn_size
from notosaurus_core import figures, figures_typst, typst_families


def test_a_charts_angles_and_heights_come_from_its_counts():
    """A chart's sectors are its counts' shares (1, 1 and 2, 2 the same half pie), computed,
    never given; large counts and a zero drawn too (the bars' graduation by 20s)."""
    semi = '#chart(kind: "semi", values: (("A", {}), ("B", {})), written: ())'  # the angles only
    halves = {figures_typst.compile_svg("chart", semi.format(n, n)) for n in (1, 2)}
    assert len(halves) == 1
    pie = figures_typst.compile_svg("chart", '#chart(kind: "pie", values: (("A", 1), ("B", 3)))')
    assert pie != figures_typst.compile_svg("chart", '#chart(kind: "pie", values: (("A", 3), ("B", 1)))')
    for kind in ("bars", "pie", "semi"):
        figures_typst.compile_svg("chart", f'#chart(kind: "{kind}", values: (("A", 230), ("B", 5), ("C", 0)))')


@pytest.mark.parametrize(
    ("values", "lines"),
    [
        ('(("0", 0.2), ("1", 0.5), ("2", 0.3))', 5),  # by tenths up to 0.5
        ('(("0", 0.078), ("1", 0.259), ("2", 0.346), ("3", 0.23))', 7),  # by 0.05 up to 0.35
        ('(("A", 12), ("B", 7), ("C", 3))', 12),  # counts: by units, as before
    ],
)
def test_a_bar_charts_graduation_reads_its_values(values, lines):
    """A probability law's bars (values under 1) graduated by tenths or hundredths, a light
    line at each: never 0 and 1 alone, where no value can be read (6 drawings in 6)."""
    svg = figures_typst.compile_svg("chart", f'#chart(kind: "bars", values: {values})')
    assert svg.count('stroke="#cdcdcd"') == lines


def test_a_charts_counts_written_by_default_or_as_asked():
    """A bar chart's or a pie's values written by default (they are what it shows: the energy
    mix's pie had its shares, none written, 3 drawings in 3); none (`written: ()`) for a
    description giving no value, or the labels given."""
    for kind in ("bars", "pie", "semi"):
        body = f'#chart(kind: "{kind}", values: (("Chat", 12), ("Chien", 10), ("Lapin", 5)){{}})'
        bare = figures_typst.compile_svg("chart", body.format(""))
        assert bare == figures_typst.compile_svg("chart", body.format(', written: "all"')), kind
        none = figures_typst.compile_svg("chart", body.format(", written: ()"))
        some = figures_typst.compile_svg("chart", body.format(', written: ("Chien",)'))
        assert len({bare, some, none}) == 3, kind


MIX = (
    '#set text(lang: "fr")\n#chart(kind: "pie", values: (("Pétrole", 31), ("Charbon", 27), ("Gaz", 23), '
    '("Énergies renouvelables", 14), ("Nucléaire", 5)){})'
)


def _glyph_uses(body: str) -> int:
    return len(re.findall(r"<use ", figures_typst.compile_svg("chart", body)))


def test_a_charts_values_written_with_their_unit():
    """A pie of percentages: each share written with its unit, "31 %" (a narrow no-break space
    in French, no glyph of its own): one "%" more for each of the five values."""
    assert _glyph_uses(MIX.format(', unit: "%"')) == _glyph_uses(MIX.format("")) + 5


def test_the_value_a_card_asks_for_written_as_a_question_mark():
    """The card asks the oil's share: "?" instead of "31 %" (one glyph for three), the others
    written; hidden never leaves the number on the chart."""
    every = _glyph_uses(MIX.format(', unit: "%"'))
    asked = MIX.format(', unit: "%", hidden: ("Pétrole",)')
    assert _glyph_uses(asked) == every - 2
    assert figures_typst.compile_svg("chart", asked) != figures_typst.compile_svg("chart", MIX.format(', unit: "%"'))
    with pytest.raises(figures_typst.Unusable, match="hidden and unit are for bars, pies and lines"):
        figures_typst.compile_svg("chart", '#chart(kind: "box", values: (4, 9, 12, 15, 19), unit: "%")')


def test_a_line_starts_its_axes_where_its_measures_are():
    """A line's axes meet at its bottom left, from 0 for measures near it, else from the
    graduation under the lowest (a heart rate from 70, years around them): the measures
    fill the frame. Its graduations every round interval they were taken at."""
    from PIL import Image

    heart = "((0, 70), (2, 72), (4, 120), (6, 145), (8, 150), (10, 150), (12, 110), (14, 85), (16, 75))"
    for values in (heart, "((2000, 6.1), (2005, 6.5), (2010, 6.9), (2015, 7.3), (2020, 7.8))"):
        svg = figures_typst.compile_svg("chart", f'#chart(kind: "line", values: {values}, axes: ("x", "y"))')
        image = Image.open(io.BytesIO(figures.to_png(figures.clean(svg)))).convert("RGB")
        red = [
            y for y in range(image.height) for x in range(0, image.width, 2) if image.getpixel((x, y)) == (176, 58, 46)
        ]
        top, bottom = min(red), max(red)
        # its lowest measure on its x axis, its highest at its top: they fill the frame
        assert bottom - top > image.height * 0.6, values
    line = '#chart(kind: "line", values: ((0, 21), (1, 20.4), (2, 19.6)), axes: ("Temps (min)", "Dioxygène (%)"){})'
    bare, written = (figures_typst.compile_svg("chart", line.format(w)) for w in ("", ", written: (2,)"))
    assert bare != written


def test_lines_of_the_same_measure_share_one_axis():
    """Several lines of one measure (an allele's frequency in two populations) on the same
    graduation, each its colour and a legend: one twice as high as the other is drawn twice
    as high, never stretched to its own axis; `second` (another unit) is a single line's."""
    from PIL import Image

    body = '#chart(kind: "line", values: (("A", ((0, 0), (10, 5))), ("B", ((0, 0), (10, 10)))), axes: ("x", "y"))'
    image = Image.open(io.BytesIO(figures.to_png(figures.clean(figures_typst.compile_svg("chart", body)))))
    image = image.convert("RGB")
    plot = image.crop((0, 0, int(image.width * 0.7), image.height))  # the legend at the right left out

    def height(colour):
        ys = [y for y in range(plot.height) for x in range(0, plot.width, 2) if plot.getpixel((x, y)) == colour]
        return max(ys) - min(ys)

    assert height((31, 95, 168)) == pytest.approx(2 * height((176, 58, 46)), rel=0.1)
    with pytest.raises(figures_typst.Unusable, match="single line"):
        figures_typst.compile_svg("chart", body[:-1] + ', second: (values: ((0, 1), (1, 2)), axis: "z"))')


def test_a_smooth_line_goes_through_its_measures_and_never_beyond():
    """A curve through measures (a concentration over time): through every one, never above
    the highest nor below the lowest between two (a plateau stays flat), drawn by the chart,
    never a function the AI fits to them."""
    from PIL import Image

    body = '#chart(kind: "line", values: ((0, 0), (1, 5), (2, 5), (3, 5), (4, 1)), axes: ("t", "y"){})'

    def reach(extra):
        image = Image.open(
            io.BytesIO(figures.to_png(figures.clean(figures_typst.compile_svg("chart", body.format(extra)))))
        )
        image = image.convert("RGB")
        red = [y for y in range(image.height) for x in range(image.width) if image.getpixel((x, y)) == (176, 58, 46)]
        return min(red), max(red)

    straight, smooth = reach(""), reach(", smooth: true")
    drawn = {figures_typst.compile_svg("chart", body.format(extra)) for extra in ("", ", smooth: true")}
    assert len(drawn) == 2  # a curve, not the straight lines
    assert abs(smooth[0] - straight[0]) <= 1 and abs(smooth[1] - straight[1]) <= 1


def test_a_line_marks_its_events_and_stretches():
    """An event at an x (a dashed line, its label under the axis) and a stretch of x
    (shaded), placed by the chart from their values: each changes the drawing."""
    line = '#chart(kind: "line", values: ((0, 2), (10, 8), (20, 4)), axes: ("t", "y"){})'
    drawn = {
        figures_typst.compile_svg("chart", line.format(extra))
        for extra in ("", ', marks: ((10, "arrêt"),)', ', spans: ((2, 6, "effort"),)')
    }
    assert len(drawn) == 3


def test_a_second_measure_on_its_own_axis():
    """Two measures of different units over the same x: the second on a right axis of its
    own, in another colour, never left out."""
    from PIL import Image

    body = (
        '#chart(kind: "line", values: ((1960, 317), (2020, 414)), axes: ("Année", "A (ppm)"),'
        ' second: (values: ((1960, 0), (2020, 1.0)), axis: "B (°C)"))'
    )
    image = Image.open(io.BytesIO(figures.to_png(figures.clean(figures_typst.compile_svg("chart", body)))))
    blue = sum(1 for p in image.convert("RGB").getdata() if p == (31, 95, 168))
    assert blue > 50  # its line, its numbers


def test_a_line_without_values_shows_no_numbers_on_its_y_axis():
    """numbered: false, the description giving no value for y: its shape only."""
    line = '#chart(kind: "line", values: ((1, 1), (5, 1), (28, 5)), axes: ("Jours", "y"){})'
    numbered, bare = (figures_typst.compile_svg("chart", line.format(n)) for n in ("", ", numbered: false"))
    assert len(bare) < len(numbered)


def test_a_lines_small_values_get_a_graduation_of_their_own_size():
    """Concentrations of 0,002 to 0,010 mol/L: steps of their size (0,002), never one band of
    0,1 where no value can be read; values that change little, 0,49 to 0,51, still graduated
    by tenths (0,4 to 0,6), never zoomed in until small changes look large."""
    small = '#chart(kind: "line", values: ((0, 0.002), (1, 0.006), (2, 0.010)){})'
    graduated = figures_typst.compile_svg("chart", small.format(""))
    assert graduated == figures_typst.compile_svg("chart", small.format(", step: (1, 0.002)"))
    close = '#chart(kind: "line", values: ((0, 0.49), (1, 0.51)){})'
    by_tenths = figures_typst.compile_svg("chart", close.format(", step: (1, 0.1)"))
    assert figures_typst.compile_svg("chart", close.format("")) == by_tenths


def test_a_bar_charts_long_names_never_overlap():
    """Each bar has its name's width at least: long names widen the chart, never overlap."""

    def width(names):
        values = ", ".join(f'("{n}", {i + 1})' for i, n in enumerate(names))
        svg = figures_typst.compile_svg("chart", f'#chart(kind: "bars", values: ({values},))')
        return float(re.search(r'<svg[^>]*\swidth="([\d.]+)', svg).group(1))

    short = width(["A", "B", "C", "D", "E"])
    assert width(["Réfrigérateurs", "Congélateurs", "Lave-vaisselle", "Téléviseurs", "Aspirateurs"]) > 1.5 * short


def test_a_bar_charts_very_long_name_goes_on_lines_of_its_own():
    """« Vide (pas de propagation) » made every bar's room 5 cm, the whole chart 2.6 times as
    wide, its text small on the card (2 drawings in 3): a name longer than 2.4 cm goes on two
    lines."""

    def width(last):
        values = f'(("Air", 340), ("Eau", 1500), ("{last}", 0))'
        svg = figures_typst.compile_svg("chart", f'#chart(kind: "bars", values: {values})')
        return float(re.search(r'<svg[^>]*\swidth="([\d.]+)', svg).group(1))

    # each bar as wide as the widest name: 2.7 cm instead of 1.5 (5 cm before, the chart 2.6 times as wide)
    assert width("Vide (pas de propagation)") < 2 * width("Vide")


def test_bars_lying_when_asked():
    """Horizontal bars asked (the speed of sound in three media, 0 of 3: always standing):
    their names one under the other, the graduation's numbers apart (a step they fit),
    counts of millions graduated too; for bars only."""
    lying = '#chart(kind: "bars", horizontal: true, values: (("Air", 340), ("Eau", 1500), ("Acier", 5900)))'
    standing = lying.replace("horizontal: true, ", "")
    assert figures_typst.compile_svg("chart", lying) != figures_typst.compile_svg("chart", standing)
    # by 2000s (0, 2000, 4000, 6000): 3 lines, never 12 numbers side by side
    assert figures_typst.compile_svg("chart", lying).count('stroke="#cdcdcd"') == 3
    for kind in ("bars", "lying"):
        flag = "horizontal: true, " if kind == "lying" else ""
        cities = '(("Paris", 2100000), ("Lyon", 520000))'
        figures_typst.compile_svg("chart", f'#chart(kind: "bars", {flag}values: {cities})')
    with pytest.raises(figures_typst.Unusable, match="bars only"):
        figures_typst.compile_svg("chart", '#chart(kind: "pie", horizontal: true, values: (("A", 1), ("B", 2)))')


def test_lying_bars_long_name_on_lines_of_its_own():
    """Lying bars, a name longer than 3.2 cm (« Vide (pas de propagation du son) »): on lines
    of its own at its bar's left, never widening the chart (not 1.3 times as wide as with a short
    name), its row as tall as it (the chart taller), the next name below its last line."""

    def chart(first: str) -> str:
        values = f'(("{first}", 0), ("Eau", 1500), ("Acier", 5900))'
        return f'#chart(kind: "bars", horizontal: true, values: {values})'

    long_name = "Vide (pas de propagation du son)"
    (long_width, long_height), (short_width, short_height) = (
        drawn_size("chart", chart(long_name)),
        drawn_size("chart", chart("Vide")),
    )
    assert long_width < 1.3 * short_width
    assert long_height > short_height + 8
    # the names' lines top to bottom: the texts left of the bars' origin (the graduation's 0,
    # the lowest row's first number), not the graduation itself nor the values written at the
    # bars' ends: the long name's three lines, then "Eau" and "Acier", each in a row of its own
    texts = _glyphs(figures_typst.compile_svg("chart", chart(long_name)))
    lowest = max(y for _, y in texts)
    origin = min(x for x, y in texts if y > lowest - 1)
    lines = sorted({round(y, 1) for x, y in texts if y < lowest - 1 and x < origin})
    assert len(lines) == 5, lines
    leading = lines[1] - lines[0]
    assert lines[2] - lines[1] == pytest.approx(leading, abs=1)
    assert lines[3] - lines[2] > 1.5 * leading and lines[4] - lines[3] > 1.5 * leading


def test_a_chart_refuses_what_it_cant_draw():
    for body, said in (
        ('#chart(kind: "bars", values: (("A", 1),), marks: ((1, "x"),))', "not among A"),
        ('#chart(kind: "pie", values: (("A", 1),), marks: (("A", "x"),))', "a line's, or standing bars'"),
        ('#chart(kind: "bars", values: (("A", 1),), smooth: true)', "a line's only"),
        ('#chart(kind: "line", values: ((0, 1), (1, 2)), spans: ((3, 2, "x"),))', "from < to"),
        ('#chart(kind: "line", values: ((0, 1), (1, 2)), marks: (("a", "x"),))', "x a number"),
        ('#chart(kind: "line", values: ((0, 1), (1, 2)), second: (values: ((0, 1),)))', "two measures at least"),
        ('#chart(kind: "line", values: ((0, 1),))', "two at least"),
        ('#chart(kind: "line", values: (("lundi", 1), ("mardi", 2)))', "each a number"),
        ('#chart(kind: "area", values: (("A", 1),))', "kind is"),
        ('#chart(kind: "pie", values: (("A", 0), ("B", 0)))', "add up to more than 0"),
        ('#chart(kind: "pie", values: ("A", "B"))', "pairs"),
    ):
        with pytest.raises(figures_typst.Unusable, match=said):
            figures_typst.compile_svg("chart", body)


@pytest.mark.parametrize(
    "values",
    [
        '(("Classe A", (5, 9, 11, 14, 18)), ("Classe B", (2, 8, 12, 16, 20))), limits: (0, 20)',
        "(12, 35, 48, 62, 95), limits: (0, 100)",
        '(("Groupe 1", (140, 148, 153, 158, 170)), ("Groupe 2", (145, 152, 160, 165, 185)))',
        "(0.21, 0.28, 0.32, 0.37, 0.52)",
        "(1520, 1810, 2050, 2300, 2990)",
    ],
)
def test_box_plots_keep_a_readable_size_whatever_their_values(values):
    """Box plots on one axis about 8 cm long with their names, whatever the values' range:
    the AI, drawing them itself, took the values as centimetres (4 drawings in 6 were 23 cm
    wide, their text shrunk to a third on a card 320 px wide)."""
    width, height = drawn_size("chart", f'#chart(kind: "box", values: {values})')
    assert 7 * 28.35 < width < 9.2 * 28.35
    assert height < 4 * 28.35


def test_box_plots_graduation_is_computed():
    """A round step, at most 10 of them, its numbers apart (0 to 20 by 2s; 0 to 100 by 20s:
    by 10s, "100" would touch "90"); the step the description gives kept; a box's values
    written only when asked."""

    def numbers(body):
        svg = figures_typst.compile_svg("chart", f'#set text(lang: "fr")\n#chart(kind: "box", {body})')
        return len(_glyphs(svg))

    assert numbers("values: (4, 9, 12, 15, 19), limits: (0, 20)") == 11
    assert numbers("values: (12, 35, 48, 62, 95), limits: (0, 100)") == 6
    assert numbers("values: (4, 9, 12, 15, 19), limits: (0, 20), step: 5") == 5
    assert numbers('values: (4, 9, 12, 15, 19), limits: (0, 20), written: "all"') == 16


@pytest.mark.parametrize("value", ["5", "0", "-3", "0.002"])
def test_a_box_plot_of_equal_values_drawn_around_them(value):
    """Every value the same (a box flat at one value): its axis had no length, its step's
    width divided by 0, the figure refused. Drawn on an axis around the value, its usual size."""
    width, _ = drawn_size("chart", f'#chart(kind: "box", values: ({", ".join([value] * 5)}))')
    assert 7 * 28.35 < width < 9.2 * 28.35


def test_box_plots_refuse_what_they_cant_draw():
    for body, said in (
        ('#chart(kind: "box", values: (("A", (5, 9, 8, 14, 18)),))', "go up"),
        ('#chart(kind: "box", values: (("A", (5, 9, 14, 18)),))', "five numbers"),
        ('#chart(kind: "box", values: (1, 2, 3, 4, 5), limits: (20, 0))', "limits"),
        ('#chart(kind: "bars", values: (("A", 1),), limits: (0, 2))', "box plots only"),
    ):
        with pytest.raises(figures_typst.Unusable, match=said):
            figures_typst.compile_svg("chart", body)


def test_box_plots_are_charts():
    """The kinds say box plots are charts (no family had them: the AI drew them in a canvas of
    its own, the values taken as centimetres), and never a graph nor "other"."""
    kinds = dict(re.findall(r'"(\w+)": (.*?)(?=; "\w+": |$)', typst_families.KINDS))
    assert "box plot" in kinds["chart"]
    assert all("never a box plot" in kinds[k] or "nor a box plot" in kinds[k] for k in ("graph", "other"))


def test_a_smooth_line_with_two_measures_at_one_x_refused():
    """Two measures at the same x and `smooth: true`: the curve's slope divided by zero.
    Refused, saying a curve has one value at each x (straight lines still drawn)."""
    values = "((0, 1), (1, 2), (1, 3), (2, 2))"
    with pytest.raises(figures_typst.Unusable, match="two measures with the same x"):
        figures_typst.compile_svg("chart", f'#chart(kind: "line", values: {values}, smooth: true)')
    figures_typst.compile_svg("chart", f'#chart(kind: "line", values: {values})')


PYRAMID = (
    '#chart(kind: "pyramid", classes: ("0-9 ans", "10-19 ans", "20-29 ans", "60 ans et plus"),'
    ' values: (("Hommes", ({})), ("Femmes", ({}))), axis: "% de la population"{})'
)


def _bars_by_row(body):
    """Each side's bars, row by row: {y: (leftmost x, rightmost x)}, the rows where a bar
    touches its side's axis (never the legend's patches)."""
    from PIL import Image

    svg = figures_typst.compile_svg("chart", f'#set text(lang: "fr")\n{body}')
    image = Image.open(io.BytesIO(figures.to_png(figures.clean(svg)))).convert("RGB")
    rows: dict[tuple[int, int, int], dict[int, tuple[int, int]]] = {(156, 201, 232): {}, (242, 167, 173): {}}
    for y in range(image.height):
        for x in range(image.width):
            colour = image.getpixel((x, y))
            if colour in rows:
                low, high = rows[colour].get(y, (x, x))
                rows[colour][y] = (min(low, x), max(high, x))
    left, right = rows.values()
    inner = (max(high for _, high in left.values()), min(low for low, _ in right.values()))
    return (
        {y: span for y, span in left.items() if span[1] >= inner[0] - 1},
        {y: span for y, span in right.items() if span[0] <= inner[1] + 1},
    )


def test_a_pyramid_draws_two_series_back_to_back():
    """A population pyramid (0 drawings of 6: bars on one side, men and women on rows of
    their own): the two series mirrored about the classes' column, a class's two bars at the
    same height, as long as their values on one graduation, the youngest class at the bottom."""
    left, right = _bars_by_row(PYRAMID.format("17, 12, 8, 2.5", "17, 12, 8, 2.5", ""))
    assert left.keys() == right.keys() and len(left) > 20
    middle = (max(high for _, high in left.values()) + min(low for low, _ in right.values())) / 2
    for y in left:
        assert abs((right[y][1] - middle) - (middle - left[y][0])) <= 2, y
    lengths = {y: right[y][1] - right[y][0] for y in right}
    assert lengths[max(lengths)] > 5 * lengths[min(lengths)]  # 17 at the bottom, 2.5 at the top
    # half the value on one side only: that side's bar half as long, the other unchanged
    left, right = _bars_by_row(PYRAMID.format("17, 12, 8, 2.5", "8.5, 12, 8, 2.5", ""))
    bottom = max(left)
    assert abs(2 * (right[bottom][1] - right[bottom][0]) - (left[bottom][1] - left[bottom][0])) <= 6


def test_a_pyramid_is_graduated_alike_on_both_sides():
    """One graduation from 0 at the centre outwards on each side, the same numbers; the values
    written only when asked; a pyramid without values (a shape only) shows no number."""

    def numbers(body):
        return len(_glyphs(figures_typst.compile_svg("chart", f'#set text(lang: "fr")\n{body}')))

    texts = 4 + 2 + 1  # the classes, the series' names, the axis's title
    graduated = numbers(PYRAMID.format("17, 12, 8, 2.5", "16.5, 11.5, 8, 2.5", "")) - texts
    assert graduated % 2 == 0 and graduated >= 6  # 0, 5, 10, 15, 20 on each side
    written = numbers(PYRAMID.format("17, 12, 8, 2.5", "16.5, 11.5, 8, 2.5", ', written: "all"'))
    assert written == graduated + texts + 8
    shape = PYRAMID.format("2, 4, 6, 10", "2, 4, 6, 10", ", numbered: false")
    shape = shape.replace(', axis: "% de la population"', "")
    assert numbers(shape) == 4 + 2


def test_a_pyramid_refuses_what_it_cant_draw():
    for body, said in (
        (PYRAMID.format("17, 12, 8", "16.5, 11.5, 8, 2.5", ""), "one value per class"),
        (PYRAMID.format("17, 12, 8, -2.5", "16.5, 11.5, 8, 2.5", ""), "0 or more"),
        ('#chart(kind: "pyramid", classes: ("A",), values: (("Hommes", (1,)),))', "two series"),
        (PYRAMID.format("1, 2, 3, 4", "1, 2, 3, 4", ', numbered: false, written: "all"'), "shape only"),
        (PYRAMID.format("1, 2, 3, 4", "1, 2, 3, 4", ", horizontal: true"), "a pyramid takes"),
        ('#chart(kind: "bars", classes: ("A",), values: (("A", 1),))', "pyramid only"),
    ):
        with pytest.raises(figures_typst.Unusable, match=said):
            figures_typst.compile_svg("chart", body)


def test_population_pyramids_are_charts():
    """The kinds send a population pyramid (two series back to back, by class) to the chart,
    never to the solids (a pyramid there is a solid's shape)."""
    kinds = dict(re.findall(r'"(\w+)": (.*?)(?=; "\w+": |$)', typst_families.KINDS))
    assert "back to back" in kinds["chart"] and "population" in kinds["chart"]
    assert "never a population pyramid" in kinds["solid"]


def _histogram_bars(body):
    """A histogram's rectangles, left to right: (left, right, height) in pixels, read on the row
    just above its axis (their fill, luma 185), each one's height at its middle."""
    from PIL import Image

    svg = figures_typst.compile_svg("chart", f'#set text(lang: "fr")\n{body}')
    image = Image.open(io.BytesIO(figures.to_png(figures.clean(svg)))).convert("L")
    fill = [(x, y) for y in range(image.height) for x in range(image.width) if image.getpixel((x, y)) == 185]
    bottom = max(y for _, y in fill) - 1
    row = [x for x in range(image.width) if image.getpixel((x, bottom)) == 185]
    bars, start = [], row[0]
    for a, b in zip(row, [*row[1:], None], strict=True):
        if b != a + 1:
            bars.append((start, a))
            start = b
    return (
        image,
        bottom,
        [
            (left, right, sum(1 for y in range(bottom + 1) if image.getpixel(((left + right) // 2, y)) == 185))
            for left, right in bars
        ],
    )


def test_a_histogram_draws_its_classes_side_by_side():
    """A histogram of tall pupils by classes, [150 ; 155[…: drawn as bars, thin sticks apart,
    one per class (0/3). Its rectangles side by side, nothing between two but their border, as
    wide as their class: equal classes as high as their counts."""
    classes = "((150, 155, 6), (155, 160, 12), (160, 165, 17), (165, 170, 10), (170, 175, 5))"
    _, _, bars = _histogram_bars(f'#chart(kind: "histogram", values: {classes})')
    assert len(bars) == 5
    assert all(b[0] - a[1] <= 3 for a, b in itertools.pairwise(bars))  # (only a border between)
    widths = [right - left for left, right, _ in bars]
    assert max(widths) - min(widths) <= 2
    heights = [h for _, _, h in bars]
    assert all(abs(h / heights[2] - c / 17) < 0.03 for h, c in zip(heights, (6, 12, 17, 10, 5), strict=True))


def test_a_histograms_unequal_classes_drawn_by_their_areas():
    """Unequal classes (0–10, 10–15 years): each rectangle's area its count, its height the
    count per unit of width; the counts written on them, no graduation to misread."""
    _, _, bars = _histogram_bars(
        '#chart(kind: "histogram", values: ((0, 10, 20), (10, 15, 30), (15, 20, 25), (20, 40, 25)))'
    )
    widths = [right - left for left, right, _ in bars]
    areas = [w * h for w, (_, _, h) in zip(widths, bars, strict=True)]
    assert abs(widths[0] / widths[1] - 2) < 0.1
    assert all(abs(a / areas[0] - c / 20) < 0.08 for a, c in zip(areas, (20, 30, 25, 25), strict=True))


def test_a_scatter_plots_points_never_joined():
    """A series of two variables (hours of revision, marks): drawn as a line, its points joined
    as a curve's measures (0/3). A scatter plot's points apart, its fitted line drawn and named
    when the description gives it; a line's measures still joined."""
    values = "((1, 8), (2, 9), (3, 11), (4, 12))"
    line = figures_typst.compile_svg("chart", f'#chart(kind: "line", values: {values})')
    scatter = figures_typst.compile_svg("chart", f'#chart(kind: "scatter", values: {values})')
    assert 'stroke="#b03a2e"' in line and 'stroke="#b03a2e"' not in scatter
    assert scatter.count('fill="#b03a2e"') == 4
    fitted = figures_typst.compile_svg("chart", f'#chart(kind: "scatter", values: {values}, fit: (1.4, 6.5))')
    assert "1f5fa8" in fitted and "1f5fa8" not in scatter  # (the line and its name, in their blue)


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ('#chart(kind: "histogram", values: ((0, 10, 5), (5, 15, 3)))', "never overlap"),
        ('#chart(kind: "histogram", values: (("A", 5),))', "from, to, count"),
        ('#chart(kind: "line", values: ((1, 2), (2, 3)), fit: (1, 0))', "fit is a scatter"),
        ('#chart(kind: "scatter", values: ((1, 2), (2, 3)), smooth: true)', "never joined"),
    ],
)
def test_histograms_and_scatter_plots_refuse_what_they_cant_draw(body, said):
    with pytest.raises(figures_typst.Unusable, match=said):
        figures_typst.compile_svg("chart", body)


def test_histograms_and_scatter_plots_are_charts():
    """The kinds send a histogram and a scatter plot to the chart."""
    kinds = dict(re.findall(r'"(\w+)": (.*?)(?=; "\w+": |$)', typst_families.KINDS))
    assert "a histogram" in kinds["chart"] and "a scatter plot" in kinds["chart"]


def test_a_probability_laws_bars_with_its_expectation_and_an_interval():
    """Bienaymé-Tchebychev's figure: the law B(20 ; 0,5) as bars, its expectation marked and
    the interval ]6 ; 14[ coloured. Drawn tiny (21 bars 1.5 cm wide each: 31 cm) and with
    neither (2 drawings in 3): many bars are narrower, the chart about half as wide; `marks` and
    `spans` mark a bar and shade the bars of an interval, found by their names; the rule's
    call compiles."""
    import math

    values = ", ".join(f'("{k}", {math.comb(20, k) / 2**20:.6f})' for k in range(21))
    plain = f'#chart(kind: "bars", values: ({values}), written: ())'
    width, _ = drawn_size("chart", plain)
    assert width < 20 * 28.35, width  # 31 cm before
    marked = plain.replace("written: ()", "written: (), marks: ((10, $E(X) = 10$),), spans: ((7, 13, $]6 ; 14[$),)")
    assert figures_typst.compile_svg("chart", marked) != figures_typst.compile_svg("chart", plain)
    # their values, written by default, on one another over 21 narrow bars: none written then;
    # over a few bars, written as before
    crowded = f'#chart(kind: "bars", values: ({values}))'
    assert figures_typst.compile_svg("chart", crowded) == figures_typst.compile_svg("chart", plain)
    few = '#chart(kind: "bars", values: (("8", 2), ("10", 5), ("12", 7)){})'
    written, none = (figures_typst.compile_svg("chart", few.format(w)) for w in ("", ", written: ()"))
    assert written != none
    rule = typst_families.FAMILIES["chart"].rules
    (marks,) = re.findall(r"`(marks: \(\(10, [^`]*\))`", rule)
    (spans,) = re.findall(r"`(spans: \(\(7, 13[^`]*\))`", rule)
    assert figures_typst.compile_svg(
        "chart", plain.replace("written: ()", f"written: (), {marks}, {spans}")
    ).startswith("<svg")


def test_a_fits_small_slope_never_written_0():
    """A calibration line's slope, 0,00038: its name read « y = 0x + 1 », the slope rounded to
    three decimals. Each coefficient keeps three significant digits: 0,00038 one glyph more
    than 0,0004, where both were « 0 »."""
    fitted = '#chart(kind: "scatter", values: ((0, 1.0), (200, 1.076)), fit: ({}, 1))'
    assert _glyph_uses(fitted.format(0.00038)) == _glyph_uses(fitted.format(0.0004)) + 1


def test_a_line_reversed_reads_its_x_from_right_to_left():
    """An infrared spectrum's wavenumbers run from 4000 at the left to 500 at the right: drawn
    on an x axis growing to the right (0/3). reversed: true puts the largest x at the left."""
    from PIL import Image

    def highest_measure_x(extra):
        svg = figures_typst.compile_svg("chart", f'#chart(kind: "line", values: ((500, 0), (4000, 10)){extra})')
        image = Image.open(io.BytesIO(figures.to_png(figures.clean(svg)))).convert("RGB")
        red = [
            (x, y) for y in range(image.height) for x in range(image.width) if image.getpixel((x, y)) == (176, 58, 46)
        ]
        return min(red, key=lambda p: p[1])[0] / image.width

    assert highest_measure_x("") > 0.6
    assert highest_measure_x(", reversed: true") < 0.4
    with pytest.raises(figures_typst.Unusable, match="reversed is for lines"):
        figures_typst.compile_svg("chart", '#chart(kind: "bars", values: (("A", 1),), reversed: true)')


def test_a_climate_charts_precipitation_as_bars_its_scale_twice_the_temperatures():
    """A diagramme ombrothermique: the AI gave the precipitation as bars with the temperature
    as a `second` line, refused (a line's only), then drew both as lines (3 drawings in 3). Its
    own kind draws a bar a month and the temperature's curve, the scales tied, P = 2T: 40 mm
    as high as 20 °C, 10 mm as 5 °C, computed."""
    svg = figures_typst.compile_svg(
        "chart", '#chart(kind: "climate", values: (("J", 40, 20), ("F", 10, 5)), axes: ("P (mm)", "T (°C)"))'
    )
    tops = [float(y) for y in re.findall(r'fill="#84a7cf"[^>]*translate\([\d.]+ ([\d.]+)\)', svg)]
    centres = [float(y) + 1.700787402 for y in re.findall(r'fill="#b03a2e"[^>]*translate\([\d.]+ ([\d.]+)\)', svg)]
    assert len(tops) == 2 and len(centres) == 2
    assert tops == pytest.approx(centres, abs=0.01)


def test_a_bar_chart_refused_a_second_measure_points_to_the_climate_chart():
    """Bars with a `second` are refused with what to do instead (kind: "climate"), the
    AI's next try then right."""
    with pytest.raises(figures_typst.Unusable, match="climate"):
        figures_typst.compile_svg(
            "chart", '#chart(kind: "bars", values: (("J", 50), ("F", 45)), second: (values: (("J", 5), ("F", 6))))'
        )


def _segments(svg: str, stroke: str, width: str) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """The straight segments a chart's SVG draws in a stroke and a width, each its two ends in pt
    (y downwards): cetz's `M 0 0m a b` then `v`, `h` or `l`, at a translate."""
    found = []
    pattern = rf'<path [^>]*stroke="{stroke}" stroke-width="{width}"[^>]*translate\(([-\d.]+) ([-\d.]+)\)" d="([^"]*)"'
    for tx, ty, d in re.findall(pattern, svg):
        x, y = float(tx), float(ty)
        if moved := re.match(r"M 0 0m ([-\d.]+) ([-\d.]+)", d):
            x, y = x + float(moved[1]), y + float(moved[2])
        if step := re.search(r"v ([-\d.]+)$", d):
            found.append(((x, y), (x, y + float(step[1]))))
        elif step := re.search(r"h ([-\d.]+)$", d):
            found.append(((x, y), (x + float(step[1]), y)))
        elif step := re.search(r"l ([-\d.]+) ([-\d.]+)$", d):
            found.append(((x, y), (x + float(step[1]), y + float(step[2]))))
    return found


def _error_bars(svg: str) -> tuple[list[float], list[float]]:
    """A chart's error bars in red: the vertical ones' lengths, the horizontal ones' (caps
    included, theirs the shortest)."""
    segments = _segments(svg, "#b03a2e", "0.7")
    vertical = [abs(b[1] - a[1]) for a, b in segments if abs(a[0] - b[0]) < 1e-6]
    horizontal = [abs(b[0] - a[0]) for a, b in segments if abs(a[1] - b[1]) < 1e-6]
    return vertical, horizontal


def test_measures_drawn_with_their_error_bars():
    """A physics practical's measures and their uncertainties (U against I, each ± 0,1 V): the
    AI, given no way to draw them, left them out (12 drawings in 12). `errors` draws a bar
    through each point, as long as its uncertainty on the axis, a cap at each end: one for every
    point, one per point, a share of each value, on x too (a cross of uncertainty)."""
    values = "((1, 10), (2, 20), (3, 30))"
    body = f'#chart(kind: "scatter", values: {values}, errors: {{}})'
    per_point = figures_typst.compile_svg("chart", body.format("(1, 2, 3)"))
    assert per_point == figures_typst.compile_svg("chart", body.format("10%"))
    assert per_point == figures_typst.compile_svg("chart", body.format("(y: (1, 2, 3))"))
    vertical, caps = _error_bars(per_point)
    assert len(vertical) == 3 and len(caps) == 6
    one = sorted(vertical)[0]
    assert sorted(vertical) == pytest.approx([one, 2 * one, 3 * one])  # each its own uncertainty
    # on the y axis's scale: 0 to 35 over 5 cm (141.7 pt: the last bar up to 33), ± 1 is 2 × 141.7 / 35 pt
    assert one == pytest.approx(2 * 141.73 / 35, rel=0.01)
    assert _error_bars(figures_typst.compile_svg("chart", f'#chart(kind: "scatter", values: {values})')) == ([], [])
    vertical, horizontal = _error_bars(figures_typst.compile_svg("chart", body.format("(x: 0.25, y: 1)")))
    assert len(vertical) == len(horizontal) == 3 + 6  # a bar each way, the other way's two caps
    line = '#chart(kind: "line", values: (("A", ((0, 1), (1, 2))), ("B", ((0, 2), (1, 3)))), errors: 0.2)'
    vertical, caps = _error_bars(figures_typst.compile_svg("chart", line))
    assert len(vertical) == 2 and len(caps) == 4  # the first line's, in its red (the second's in blue)


def _grid_ys(svg: str) -> list[float]:
    """Where a chart's horizontal grid lines are (pt, downwards)."""
    return sorted(a[1] for a, b in _segments(svg, "#cdcdcd", "0.4") if abs(a[1] - b[1]) < 1e-6)


def test_error_bars_stay_within_the_axes():
    """A point's bar beyond its measures (10 ± 3) widens the axes to hold it, the graduation
    up to 14 as for a measure of 13; measures all 0 or more keep their axis from 0, a bar under
    it cut there, without a cap; a fitted line still from the first point to the last."""
    reached = figures_typst.compile_svg("chart", '#chart(kind: "scatter", values: ((0, 2), (1, 10)), errors: 3)')
    assert _grid_ys(reached) == _grid_ys(
        figures_typst.compile_svg("chart", '#chart(kind: "scatter", values: ((0, 2), (1, 13)))')
    )
    ends = [y for segment in _segments(reached, "#b03a2e", "0.7") for _, y in segment]
    assert min(ends) >= _grid_ys(reached)[0] - 0.01  # under the frame's top line
    cut = figures_typst.compile_svg("chart", '#chart(kind: "scatter", values: ((0, 0.5), (1, 10)), errors: 1)')
    bare = figures_typst.compile_svg("chart", '#chart(kind: "scatter", values: ((0, 0), (1, 11)))')
    assert _grid_ys(cut) == _grid_ys(bare)
    assert "−" not in cut and len(_error_bars(cut)[1]) == 3  # no negative number; the cut end capless
    fitted = '#chart(kind: "scatter", values: ((1, 2), (2, 4), (3, 6)), fit: (2, 0){})'
    widths = []
    for extra in ("", ", errors: (x: 0.4)"):
        svg = figures_typst.compile_svg("chart", fitted.format(extra))
        ((a, b),) = _segments(svg, "#1f5fa8", "1.1")
        xs = sorted({round(x, 3) for segment in _segments(svg, "#b03a2e", "0.7") for x, _ in segment})
        widths.append(b[0] - a[0])
        if extra:  # from the first point (its bar's middle) to the last, never to a bar's end
            assert b[0] - a[0] == pytest.approx((xs[-1] + xs[-2]) / 2 - (xs[0] + xs[1]) / 2, abs=0.2)
    assert widths[1] < widths[0]  # the axis wider, the same line shorter on it


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ('#chart(kind: "bars", values: (("A", 1), ("B", 2)), errors: 0.1)', "a line's or a scatter plot's"),
        (
            '#chart(kind: "scatter", values: ((1, 2), (2, 3), (3, 4)), errors: (0.1, 0.2))',
            r"as many as the measures \(3\)",
        ),
        ('#chart(kind: "scatter", values: ((1, 2), (2, 3)), errors: -0.1)', "0 or more"),
        (
            '#chart(kind: "scatter", values: ((1, 2), (2, 3)), errors: ((1.9, 2.1), (2.9, 3.1)))',
            "never a point's bounds",
        ),
        ('#chart(kind: "scatter", values: ((1, 2), (2, 3)), errors: (z: 0.1))', r"\(x: …, y: …\)"),
        (
            '#chart(kind: "line", values: (("A", ((0, 1), (1, 2))), ("B", ((0, 2), (1, 3)))), errors: (0.1, 0.2))',
            "several lines take one uncertainty",
        ),
    ],
)
def test_error_bars_refuse_what_they_cant_draw(body, said):
    with pytest.raises(figures_typst.Unusable, match=said):
        figures_typst.compile_svg("chart", body)
