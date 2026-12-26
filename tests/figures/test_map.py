"""The map family: the atlas's map function (notosaurus-atlas, a package of its own:
https://github.com/cchabanois/notosaurus-atlas, its own tests there) as a figure draws it:
within a figure's size, with the icons of common.typ, picked by the kinds."""

import re

import cbor2
import pytest

from notosaurus_core import atlas_lock, figures, figures_typst, typst_families, typst_packages, typst_svg


def test_a_map_stays_light():
    """Only what the frame shows is drawn (the countries cut to it, a point the eye wouldn't
    see skipped), its numbers to the tenth: well within a figure's size, Russia included; Canada,
    its thousands of islands and lakes, within it (the preamble's detail: 2pt)."""
    for country in ("France", "United States of America", "Russia"):
        svg = figures.clean(figures_typst.compile_svg("map", f'#map(countries: ("{country}",))'))
        assert len(svg) < figures.MAX_SIZE / 2, country
    assert len(figures.clean(figures_typst.compile_svg("map", '#map(countries: ("Canada",))'))) < figures.MAX_SIZE


def test_a_map_with_everything_stays_within_a_figures_size():
    """Rivers, reliefs, waters and regions drawn as the countries are (cut to the frame, thinned):
    a full map of France, or the world's oceans, within a figure's size."""
    for body in (
        '#map(countries: ("France",), regions: ("Bretagne", "Occitanie"), rivers: ("Loire", "Seine", "Rhône"), '
        'reliefs: ("Alpes", "Pyrénées"), waters: ("Manche", "mer Méditerranée"), cities: ("Paris", "Lyon"))',
        '#map(waters: ("océan Pacifique", "océan Atlantique", "océan Indien"))',
    ):
        assert len(figures.clean(figures_typst.compile_svg("map", body))) < figures.MAX_SIZE, body


def test_a_map_centred_on_a_pole():
    """The Arctic of a HGGSP lesson (its countries, its ocean, the sea routes along Russia and
    through Canada's islands) and Antarctica: drawn as seen from above the pole, never as a
    band across the top of a world map; within a figure's size, every Arctic coast in it."""
    arctic = (
        '#map(pole: "north", countries: ("Russie", "Canada", "États-Unis", "Norvège", "Groenland"), '
        'waters: ("océan Arctique",), routes: ((legend: "Route maritime du Nord", places: ("Mourmansk", '
        '"mer de Kara", "mer de Laptev", "mer des Tchouktches"), by: "sea"), (legend: "Passage du Nord-Ouest", '
        'places: ("mer de Baffin", "passage du Nord-Ouest", "mer de Beaufort", "mer des Tchouktches"), by: "sea")))'
    )
    south = '#map(pole: "south", countries: ("Antarctique",), waters: ("océan Austral",))'
    flat = '#map(countries: ("Russie", "Canada", "États-Unis", "Norvège", "Groenland"))'
    drawn = [figures.clean(figures_typst.compile_svg("map", body)) for body in (arctic, south, flat)]
    assert all(len(svg) < figures.MAX_SIZE for svg in drawn)
    assert drawn[0] != drawn[2]
    with pytest.raises(figures_typst.Unusable, match="pole"):
        figures_typst.compile_svg("map", '#map(pole: "arctic", countries: ("Canada",))')


def test_real_places_are_a_map_a_plan_is_not():
    """The kinds sent a map of real places with a lesson's own sites or areas to "other" (sites
    of an event, rural areas: "no map"), drawn as free SVG with invented coasts, and let a
    town's sectors go to the map (a country with its capital, no sector). Real towns and areas
    of real land are the map's; a town's inside, a plan, a front drawn across the land are
    other's."""
    kinds = dict(re.findall(r'"(\w+)": (.*?)(?=; "\w+": |$)', typst_families.KINDS))
    assert "sites of an event, are its cities" in kinds["map"]
    assert "rural areas" in kinds["map"] and "regions or countries coloured by group" in kinds["map"]
    assert "a town's inside" in kinds["map"] and "a front" in kinds["map"]
    assert "a plan or a sketch of a town" in kinds["other"]
    assert "never a box plot nor a crystal, nor real countries, regions or towns" in kinds["other"]


def _city_degrees(name: str) -> tuple[float, float]:
    """A city of the atlas, (latitude, longitude) in degrees, as the atlas keeps it."""
    version = atlas_lock.locked()[atlas_lock.ATLAS].version
    folder = typst_packages.packages() / "preview" / "notosaurus-atlas" / version
    atlas = cbor2.loads((folder / "atlas.cbor").read_bytes())
    city = next(c for c in atlas["cities"] if name in c["n"])
    return city["y"] / atlas["scale"], city["x"] / atlas["scale"]


def test_an_icon_on_a_map_in_place_of_its_dot_with_its_legend():
    """Icons on a map (a sketch map's symbols): each drawn at its place (a city of the atlas, or
    by its coordinates) in place of the dot, the legend built from their labels, each once."""
    plain = figures_typst.compile_svg("map", '#map(countries: ("France",), cities: ("Rouen",))')
    svg = figures_typst.compile_svg(
        "map",
        '#map(countries: ("France",), points: ((at: "Rouen", icon: "harbor", legend: "Port"),'
        ' (at: (49.49, 0.11), icon: "harbor", legend: "Port"), (at: (48.3, 1.6), icon: "silo", legend: "Silos")),'
        " zoom: false)",
    )
    # three icons on the map and two in the legend (Port once); no zoom inset (Rouen and Le Havre
    # close enough for one, its icons drawn again)
    assert svg.count("<image") - plain.count("<image") == 5


def test_an_unknown_icon_word_draws_the_dot_and_is_told():
    """A word no icon has: the place's dot drawn, the figure kept, the word told to the app."""
    token = typst_svg.icons_missing.set([])
    try:
        svg = figures_typst.compile_svg(
            "map", '#map(countries: ("France",), points: ((at: "Rouen", icon: "zzqqblorp", legend: "X"),))'
        )
        assert typst_svg.icons_missing.get() == ["zzqqblorp"]
    finally:
        typst_svg.icons_missing.reset(token)
    assert svg.startswith("<svg") and "<image" not in svg


def test_names_keep_clear_of_icons():
    """An icon where a city's name would go (right of its dot): the name moved off it."""
    lat, lon = _city_degrees("Lyon")

    def name_at(icons: str) -> list[str]:
        svg = figures_typst.compile_svg("map", f'#map(countries: ("France",), cities: ("Lyon",){icons})')
        # (a name: a translated group, its white box, its glyphs flipped in it)
        return re.findall(r'<g transform="translate\(([^)]+)\)">(?:<path[^>]*/>)?<g transform="matrix\(1 0 0 -1', svg)

    alone = name_at("")
    beside = name_at(f', points: ((at: ({lat}, {lon + 0.9}), icon: "factory"),)')
    assert alone and beside and alone != beside


def test_icons_on_a_map_with_flows_compile():
    """Icons on a heavy map (three flows across the world): it compiles within the memory a
    figure is given (the threads an image starts reserved more than the limit, unused)."""
    flows = ", ".join(
        f'(from: "États-Unis", to: "{to}", legend: "F")' for to in ("Europe", "Asie de l'Est", "Amérique latine")
    )
    svg = figures_typst.compile_svg(
        "map",
        f'#map(countries: ("États-Unis",), points: ((at: "New York", icon: "harbor", legend: "P"),'
        f' (at: "Houston", icon: "harbor", legend: "P")), flows: ({flows},))',
    )
    assert svg.count("<image") >= 2


def test_a_map_of_a_past_year_drawn_with_the_borders_of_then():
    """The family's map is notosaurus-atlas-history's (map.typ): `year` draws the states of then
    (the German Empire, not today's Germany), the rest as notosaurus-atlas draws it."""
    today = figures_typst.compile_svg("map", '#map(countries: ("Allemagne",))')
    assert figures_typst.compile_svg("map", '#map(year: 1914, countries: ("Allemagne",))') != today
    assert figures_typst.compile_svg("map", '#map(year: 2005, countries: ("Allemagne",))') == today
    assert '"@preview/notosaurus-atlas-history:' in (typst_families.RULES / "map.typ").read_text(encoding="utf-8")


def test_cities_sized_only_by_the_descriptions_numbers():
    """The largest cities of a continent, no numbers given, were drawn as proportional circles
    of the atlas's own populations (Natural Earth's, circa 2010) under a legend that read as
    today's. Circles only for the description's numbers, else the cities' dots: the rule says
    so, and the atlas refuses `"population"` for its values (since 0.21.0)."""
    rule = (typst_families.RULES / "map.md").read_text(encoding="utf-8")
    assert '"population"' not in rule and "only when the description writes each city's number" in rule
    with pytest.raises(figures_typst.Unusable, match="population"):
        figures_typst.compile_svg("map", '#map(cities: ("Tokyo",), circles: (values: "population", unit: "millions"))')


def test_regions_capitals_and_large_cities_are_on_the_map():
    """A région's capital (Rennes) and a city of half a million (Bonn) were refused, left out of
    the map: the atlas has every first-level division's capital and every city that large
    (since 0.21.0), and the rule tells the AI so."""
    rule = (typst_families.RULES / "map.md").read_text(encoding="utf-8")
    assert "its regions' capitals" in rule
    for body in (
        '#map(countries: ("France",), cities: ("Paris", "Rennes"))',
        '#map(countries: ("Allemagne",), cities: ("Berlin", "Bonn"))',
    ):
        assert figures_typst.compile_svg("map", body).startswith("<svg")


def test_places_by_their_codes_and_names_in_the_figures_language():
    """A map of France drew "Brest" in Belarus, and "Georgia" framed a map of the United States
    on the Caucasus. The rule tells the AI to name an ambiguous place by its code (ISO 3166-1,
    ISO 3166-2, "Name, CC"), which the atlas (since 0.24.0) takes, and its labels follow the figure's
    language whatever the name given."""
    rule = (typst_families.RULES / "map.md").read_text(encoding="utf-8")
    assert '"US-GA"' in rule and '"Valencia, VE"' in rule and "follow the figure's language" in rule
    fr = '#set text(lang: "fr")\n'
    assert figures_typst.compile_svg("map", fr + '#map(countries: ("France",), cities: ("Brest",))') == (
        figures_typst.compile_svg("map", fr + '#map(countries: ("FR",), cities: ("Brest, FR",))')
    )
    assert figures_typst.compile_svg("map", fr + '#map(countries: ("France",), regions: ("FR-BRE",))') == (
        figures_typst.compile_svg("map", fr + '#map(countries: ("France",), regions: ("Bretagne",))')
    )
    assert figures_typst.compile_svg("map", fr + '#map(cities: ("München",))') == (
        figures_typst.compile_svg("map", fr + '#map(cities: ("Munich",))')
    )
    us = fr + '#map(countries: ("États-Unis",), regions: ("{}", "Floride"), frame: ("{}", "Floride"))'
    assert figures_typst.compile_svg("map", us.format("Georgia", "Georgia")) == (
        figures_typst.compile_svg("map", us.format("US-GA", "US-GA"))
    )


def test_the_rule_teaches_the_atlas_syntax_of_0_24_0():
    """notosaurus-atlas 0.24.0 renamed its map's words (legend for what the legend says, points
    with their icons, circles, labels for every kind's names, a flow's end of several places,
    icon-set): the rule teaches those only, the AI never writing a form the atlas refuses."""
    rule = (typst_families.RULES / "map.md").read_text(encoding="utf-8")
    for old in (
        "kind:",
        "from-name",
        "to-name",
        "`icons`",
        "icons:",
        "`names`",
        "names:",
        "`values`",
    ):
        assert old not in rule.replace("circles: (values:", ""), old
    assert not re.search(r'\(name: "…", (countries|regions|places|empire)', rule)
    for new in (
        '(legend: "…", countries:',
        '(legend: "…", places:',
        "legend:",
        "circles: (values:",
        "labels: (countries: true)",
        '(places: ("Maroc"',
        '(at: "Rouen", icon: "harbor", legend:',
    ):
        assert new in rule, new
    assert "icon-set: icon" in (typst_families.RULES / "map.typ").read_text(encoding="utf-8")


def test_the_rule_teaches_shades_numbers_parallels_scale_and_north():
    """The atlas draws a choropleth from a description's values (shades), places marked by
    numbers for an exercise (a kind's labels: "numbers"), the equator and the tropics
    (parallels), a scale and a north arrow; the rule taught none of them, and the AI made a
    choropleth's classes of its own (groups), placed numbered cities by coordinates from
    memory, drew the tropics by hand as lines, left the scale and the north out. The rule
    teaches each, and each compiles as a figure."""
    rule = (typst_families.RULES / "map.md").read_text(encoding="utf-8")
    for taught in ("`shades`", 'labels: (rivers: "numbers")', "`parallels: true`", "`scale: true`", "`north: true`"):
        assert taught in rule, taught
    assert 'never `labels: "numbers"` alone' in rule  # (the countries shown numbered too)
    for body in (
        '#map(shades: (values: ("France": 105, "Allemagne": 233, "Pologne": 121), unit: "hab./km²"))',
        '#map(countries: "France", rivers: ("Seine", "Loire"), labels: (rivers: "numbers"))',
        '#map(countries: "Espagne", cities: ("Madrid", "Séville"), labels: (cities: "numbers"))',
        '#map(countries: "France", cities: ("Paris",), scale: true, north: true)',
    ):
        assert figures_typst.compile_svg("map", body).startswith("<svg"), body
    assert figures_typst.compiled(figures_typst.source("map", '#map(countries: "Brésil", parallels: true)'))


def test_a_map_with_parallels_is_readable_on_a_card():
    """notosaurus-atlas 0.25.0 named its parallels at 6.5pt, its other names at 7pt or more: a map
    with parallels too small to read on a phone (drawn again twice, then kept); 0.26.0's at 7.5pt."""
    figures_typst.compile_svg("map", '#map(countries: "Brésil", parallels: true)')


def test_the_rule_teaches_the_lessons_colours_the_atlas_has():
    """A description often names its groups' colours (the Triple Entente in blue), as the
    lesson's own sketch map draws them; the rule never taught `colour`, and the atlas chose
    each, the card unlike the lesson's map. The rule teaches it with every colour the atlas
    locked names (read.typ's colour-names: a colour added there, taught here too), and a group
    so coloured compiles."""
    rule = (typst_families.RULES / "map.md").read_text(encoding="utf-8")
    atlas = typst_packages.packages() / "preview" / "notosaurus-atlas"
    read = next(atlas.glob("*/read.typ")).read_text(encoding="utf-8")
    names = re.search(r"#let colour-names = \(([^)]*)\)", read)
    assert names, "the atlas's colour-names"
    assert "`colour`" in rule
    for name in re.findall(r'"([^"]+)"', names.group(1)):
        assert f'`"{name}"`' in rule, name
    body = '#map(groups: ((legend: "Triple Entente", countries: ("France", "Royaume-Uni"), colour: "blue"),))'
    assert figures_typst.compile_svg("map", body).startswith("<svg")


def test_the_rule_teaches_shades_classes_and_a_center():
    """notosaurus-atlas 0.26.0 shades up to 9 classes and diverges from a center (an average,
    zero: the places above and below it); the rule teaches both, only when the description
    says them, and a choropleth so asked compiles."""
    rule = (typst_families.RULES / "map.md").read_text(encoding="utf-8")
    assert "`classes: <2 to 9>`" in rule and "`center: <its number>`" in rule
    body = '#map(shades: (values: ("France": 82.3, "Pologne": 77.6, "Nigeria": 52.7), unit: "ans", center: 71.2))'
    assert figures_typst.compile_svg("map", body).startswith("<svg")


def test_the_rule_teaches_the_atlas_towns():
    """notosaurus-atlas 0.26.1 has every town of Natural Earth's populated places (Calais,
    Inverness), not only capitals and the largest cities: the rule says so, the AI naming a
    middling town rather than placing it by coordinates from memory, and such a town compiles."""
    rule = (typst_families.RULES / "map.md").read_text(encoding="utf-8")
    assert "Natural Earth's populated places" in rule
    body = '#map(countries: "France", cities: ("Paris", "Calais", "Agen"))'
    assert figures_typst.compile_svg("map", body).startswith("<svg")


def test_the_rule_teaches_the_atlas_0_30_0():
    """notosaurus-atlas 0.30.0 tints the land by its altitude (elevation), draws meridians and
    parallels in degrees (grid), enlarges places named in an inset (zoom), and has peaks,
    volcanoes and landforms with no outline in its reliefs; the rule taught none of them, and the
    AI drew a relief map with the ranges' names only, a map to read latitudes on with no lines.
    The rule teaches each, the kinds say such maps are maps, and each compiles."""
    rule = (typst_families.RULES / "map.md").read_text(encoding="utf-8")
    for taught in (
        "`elevation: true`",
        "`grid: true`",
        '`zoom: ("Paris", "Versailles")`',
        '`"Etna"`',
        '`"Bassin parisien"`',
    ):
        assert taught in rule, taught
    kinds = (typst_families.RULES / "kinds.md").read_text(encoding="utf-8")
    assert "tints of its altitude" in kinds and "meridians and parallels in degrees" in kinds
    for body in (
        '#map(countries: "France", reliefs: ("Alpes", "mont Blanc", "Bassin parisien"), elevation: true)',
        '#map(countries: "Italie", reliefs: ("Vésuve", "Etna", "Stromboli"))',
        '#map(countries: "France", cities: ("Paris",), grid: true)',
        '#map(countries: "France", cities: ("Paris", "Versailles", "Roissy"), zoom: ("Paris", "Versailles", "Roissy"))',
    ):
        assert figures_typst.compile_svg("map", body).startswith("<svg"), body


def test_the_rule_teaches_the_atlas_0_31_0():
    """notosaurus-atlas 0.31.0 draws a line on the border two sides share (between), through cities
    by their names, in a colour, and has Berlin's two halves; the rule taught lines by coordinates
    alone, which the AI gives from memory, off the border the map draws. The rule teaches each,
    the kinds say divided Berlin is a map, and each compiles; so do the borders of 1939 (Poland
    whole) and of 1990 (Germany one again)."""
    rule = (typst_families.RULES / "map.md").read_text(encoding="utf-8")
    for taught in ("`between: (…, …)`", '`through: ("…", "…")`', '`"Berlin-Ouest"`', "its `colour` only when"):
        assert taught in rule, taught
    assert "Berlin divided in two" in (typst_families.RULES / "kinds.md").read_text(encoding="utf-8")
    wall = 'name: "Mur", style: "wall"'
    for body in (
        f'#map(year: 1985, frame: "Europe", lines: (({wall}, between: (("RFA", "Autriche"),'
        ' ("RDA", "Tchécoslovaquie", "Hongrie"))),))',
        f'#map(year: 1970, countries: ("Berlin-Ouest", "Berlin-Est"), lines: (({wall},'
        ' between: ("Berlin-Ouest", "RDA")),))',
        '#map(countries: "France", regions: ("Bretagne", "Pays de la Loire"), lines: ((name: "Limite",'
        ' style: "border", colour: "blue", between: ("Bretagne", "Pays de la Loire")),))',
        '#map(countries: "France", lines: ((name: "LGV", style: "rail", through: ("Paris", "Lyon", "Marseille")),))',
        '#map(year: 1939, countries: ("Pologne", "Allemagne"))',
        '#map(year: 1990, countries: "Allemagne")',
    ):
        assert figures_typst.compile_svg("map", body).startswith("<svg"), body


def test_a_paths_data_written_short():
    """A path's numbers to the tenth, written as SVG reads them, shortest: a command's letter not
    repeated (after a moveto, its pairs are linetos), no leading zero, no space before a minus
    nor between a decimal and a "." that starts the next number."""
    short = typst_svg._short_path
    assert short("M 0 0m 229.5 0.3l -0.8 0.4l 0.8 1.3l -0.7 1.2Z ") == "M0 0m229.5.3-.8.4.8 1.3-.7 1.2Z"
    assert short("M 115.1 136.5l -1.1 0.5c 0 0 -0.5 1.5 -0.5 1.5Z") == "M115.1 136.5l-1.1.5c0 0-.5 1.5-.5 1.5Z"
    assert short("M 1 2 L 3.04 -0.04 M 5 6 L 2.0 7") == "M1 2 3 0M5 6 2 7"  # a new subpath's M kept
    assert short("M 0 0 A 5 5 0 0 1 10.04 0") == "M 0 0 A 5 5 0 0 1 10.0 0"  # an arc: only rounded


def test_a_map_written_short_draws_the_same():
    """A map's outlines written short (most of its weight), its paths drawn alike made one: a
    quarter lighter or more, drawn the same to the pixel as the same numbers written long."""
    import io

    from PIL import Image, ImageChops

    body = '#map(countries: ("France",), regions: ("Bretagne", "Normandie"))'
    typst = figures_typst.compiled(figures_typst.source("map", body))  # as Typst writes it
    short = figures_typst.compile_svg("map", body)
    # (the same map's paths only rounded: the long way)
    rounded = re.sub(
        r'(?<= d=")[^"]*',
        lambda m: " ".join(typst_svg._rounded_steps(typst_svg._PATH_TOKEN.findall(m.group()))),
        typst,
    )
    long = typst_svg.compact_text(rounded)
    shown = [Image.open(io.BytesIO(figures.to_png(figures.clean(svg)) or b"")).convert("RGB") for svg in (short, long)]
    assert ImageChops.difference(*shown).getbbox() is None
    long_paths = sum(map(len, re.findall(r' d="([^"]*)"', long)))
    short_paths = sum(map(len, re.findall(r' d="([^"]*)"', short)))
    assert short_paths < 0.8 * long_paths
    assert short.count("<path") < 0.8 * long.count("<path")  # (paths drawn alike made one)


def _path_points(data: str) -> list[tuple[float, float]]:
    """Where a path's points are on the page (its curves' last ones; no arc)."""
    points, at, start, command = [], (0.0, 0.0), (0.0, 0.0), ""
    tokens = typst_svg._PATH_TOKEN.findall(data)
    while tokens:
        if tokens[0].isalpha():
            command = tokens.pop(0)
        if command in "Zz":
            at = start
            continue
        size = {"h": 1, "v": 1, "c": 6}.get(command.lower(), 2)
        values = [float(t) for t in tokens[:size]]
        del tokens[:size]
        x, y = at if command.islower() else (0.0, 0.0)
        if command in "Hh":
            at = (x + values[0], at[1])
        elif command in "Vv":
            at = (at[0], y + values[0])
        else:
            at = (x + values[-2], y + values[-1])
        points.append(at)
        if command in "Mm":
            start, command = at, "l" if command == "m" else "L"
    return points


def test_an_outlines_points_stay_in_their_place():
    """Each point to the tenth of its own place, never moved by the points before it: a step
    rounded alone added up along an outline, and the border of two regions, drawn by each from
    its own start, showed as two lines (the coast's grey one beside the black)."""
    short = typst_svg._short_path
    assert short("M 0 0m 0.04 0l 0.04 0l 0.04 0l 0.04 0") == "M0 0m0 0 .1 0 0 0 .1 0"  # 0, .1, .1, .2
    assert short("M 0 0h 1.04h 1.04v 1.04v 1.04") == "M0 0h1 1.1v1 1.1"
    assert short("M 0 0m 1.04 1.04l 1.04 0Zl 1.04 0") == "M0 0m1 1 1.1 0Zl1.1 0"  # Z: its start again
    typst = figures_typst.compiled(
        figures_typst.source("map", '#map(countries: "France", regions: "Occitanie", labels: false)')
    )
    paths = [d for d in re.findall(r' d="([^"]*)"', typst) if "A" not in d and "a" not in d]
    assert max(map(len, paths)) > 5000  # (outlines of hundreds of points)
    for path in paths:
        for (x, y), (short_x, short_y) in zip(_path_points(path), _path_points(short(path)), strict=True):
            assert abs(x - short_x) < 0.051 and abs(y - short_y) < 0.051


def test_paths_drawn_alike_made_one_when_apart():
    """Paths one after another with the same attributes made one, each a subpath, in their
    order; never two that overlap (made one, their overlap would be painted once, or not at all
    by the fill rule), nor paths drawn otherwise, nor one with an id or a marker."""
    merged = typst_svg.merged_paths
    a = '<path fill="red" d="M0 0m1 1 2 0 0 2Z"/>'
    b = '<path fill="red" d="M0 0m10 10 2 0 0 2Z"/>'
    assert merged(f"<g>{a}\n{b}</g>") == '<g><path fill="red" d="M0 0m1 1 2 0 0 2ZM0 0m10 10 2 0 0 2Z"/></g>'
    overlapping = '<path fill="red" d="M0 0m2 2 2 0 0 2Z"/>'
    assert merged(a + overlapping) == a + overlapping
    blue = b.replace("red", "blue")
    assert merged(a + blue) == a + blue
    with_id = b.replace("<path", '<path id="x"')
    assert merged(a + with_id + b) == a + with_id + b
    stroked = '<path fill="none" stroke="#000" stroke-width="3" d="M0 0m1 1 1 0"/>'
    near = '<path fill="none" stroke="#000" stroke-width="3" d="M0 0m4 1 1 0"/>'  # within its stroke
    assert merged(stroked + near) == stroked + near
