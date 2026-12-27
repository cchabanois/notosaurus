"""The solid family (our solids, a frame of space): hidden edges and sections computed,
proportions, lengths beside their lines."""

import io
import itertools
import math
import re

import pytest

from figures.support import _glyphs, drawn_size
from notosaurus_core import figures, figures_typst, typst_families


@pytest.mark.parametrize(
    ("body", "hidden"),
    [
        ("#cuboid(5, 3, 2)", 3),  # the three edges at the back bottom left corner
        ("#cuboid(30, 30, 30)", 3),  # a cube, in centimetres: the same, drawn as large
        ("#pyramid(side: 4, height: 5)", 3),  # the base's two back sides, the back edge to the apex
        ('#pyramid(side: 4, height: 5, foot: "O")', 4),  # and its height, inside
        ("#prism(((0, 0), (4, 0), (1, 3)), 4)", 3),  # the base's two back sides, the back edge
        ("#prism(((0, 0), (4, 0), (2, 3)), 6, lying: true)", 3),
        # a section's sides on hidden faces too: the cuboid's back and left, the pyramid's and
        # the prism's two back faces; parallel to the front, its sides on the left and the base
        ("#cuboid(5, 3, 4, section: 2)", 5),
        ('#cuboid(5, 3, 4, names: ("A", "B", "C", "D", "E", "F", "G", "H"), section: (parallel: "ABFE", at: 1))', 5),
        ('#cuboid(5, 3, 4, section: (parallel: "left", at: 1))', 5),
        ("#pyramid(side: 4, height: 6, section: 3)", 5),
        ("#prism(((0, 0), (4, 0), (1, 3)), 4, section: 1)", 5),
        # a round section's back half: with the base's, the sphere's alone (no equator then)
        ("#cylinder(2, 5, section: 2)", 2),
        ("#cone(3, 6, section: 2)", 2),
        ("#sphere(5, section: 3)", 1),
        ('#sphere(5, section: 3, section-centre: "H")', 2),  # and [OH], inside
    ],
)
def test_a_solids_hidden_edges_computed(body, hidden):
    """A polyhedron's hidden edges (dashed) are those whose two faces turn their back to the
    viewer, computed from the solid: never chosen by the AI (an edge dashed in front of a
    cuboid, a hidden one missing: 5 of 8 polyhedra drawn wrong as SVG)."""
    svg = figures.clean(figures_typst.compile_svg("solid", body))
    assert svg.count("stroke-dasharray") == hidden


CUBE_FACES = ", ".join(
    "(" + ", ".join(f'"{v}"' for v in face) + ")" for face in ("ABCD", "EFGH", "ABFE", "BCGF", "CDHG", "DAEH")
)


CUBE_POINTS = (
    "A: (0, 0, 0), B: (1, 0, 0), C: (1, 1, 0), D: (0, 1, 0), E: (0, 0, 1), F: (1, 0, 1), G: (1, 1, 1), H: (0, 1, 1)"
)


@pytest.mark.parametrize(
    ("body", "hidden"),
    [
        ("#space(points: (A: (2, 0, 0), B: (0, 3, 0), C: (0, 0, 1)))", 0),
        # the plane ABC hides the axes from O to where it meets them: three dashed runs
        ('#space(points: (A: (2, 0, 0), B: (0, 3, 0), C: (0, 0, 1)), planes: (("A", "B", "C"),))', 3),
        # a cube by its faces: its three hidden edges
        (f"#space(origin: none, axes: none, units: none, points: ({CUBE_POINTS}), faces: ({CUBE_FACES}))", 3),
    ],
)
def test_a_frame_of_space_computes_what_is_hidden(body, hidden):
    """A frame of space (O ; i, j, k) was drawn as SVG by hand (no family had one): its points
    placed from their coordinates, what a plane or a solid's faces hide dashed, computed."""
    svg = figures.clean(figures_typst.compile_svg("solid", body))
    assert len(re.findall(r'stroke-dasharray="[^"]+"', svg)) == hidden


def test_a_frame_of_space_drawn_as_the_rule_says():
    """The rule's own call compiles; a point's coordinates other than three numbers, or a
    point named but not given, refused saying which."""
    rule = (typst_families.RULES / "solid.md").read_text(encoding="utf-8")
    call = re.search(r"`(space\(points: [^`]*\))`", rule)
    assert call
    assert figures.clean(figures_typst.compile_svg("solid", "#" + call[1])).startswith("<svg")
    with pytest.raises(figures_typst.Unusable, match="three coordinates"):
        figures_typst.compile_svg("solid", "#space(points: (A: (2, 0),))")
    with pytest.raises(figures_typst.Unusable, match="not in points"):
        figures_typst.compile_svg("solid", '#space(points: (A: (2, 0, 0),), segments: (("A", "B"),))')


def test_a_section_outside_its_solid_refused():
    """A section's plane outside the solid, or parallel to a face it hasn't: refused, saying
    why, for the AI to write it again; never a solid drawn without it."""
    for body, said in (
        ("#cuboid(5, 3, 4, section: 4)", "between 0 and 4"),
        ("#pyramid(side: 4, height: 6, section: -1)", "between 0 and 6"),
        ('#cuboid(5, 3, 4, section: (parallel: "ABFE", at: 1))', "names given"),
        ("#cone(3, 6, section: 6)", "between 0 and 6"),
        ("#sphere(5, section: 5)", "between -5 and 5"),
    ):
        with pytest.raises(figures_typst.Unusable, match=said):
            figures_typst.compile_svg("solid", body)


def test_a_solid_drawn_the_same_whatever_its_unit():
    """Lengths in any unit: only their ratio shows (a cuboid 5 × 3 × 2 as 50 × 30 × 20)."""
    small = figures_typst.compile_svg("solid", "#cuboid(5, 3, 2)")
    assert figures_typst.compile_svg("solid", "#cuboid(50, 30, 20)") == small


@pytest.mark.parametrize(
    ("body", "ratio"),
    [
        ("#cone(3, 4)", 6 / (4 + 3 * 0.35)),  # its diameter over its height and the base's front half
        ("#cylinder(2, 6)", 4 / (6 + 2 * 2 * 0.35)),  # its diameter over its height and both bases' halves
        ("#sphere(2)", 1),
    ],
)
def test_a_round_solids_proportions_computed(body, ratio):
    """A round solid in proportion to the lengths given: a cone of radius 3 and height 4 wider
    than tall (drawn as SVG by eye: taller, twice in two; a cylinder 2 by 6 almost square)."""
    width, height = drawn_size("solid", body)
    assert width / height == pytest.approx(ratio, rel=0.01)


def test_solids_compared_at_one_scale():
    """Two cylinders of radius 1 and 3 drawn with the same largest: the second three times as
    wide (each alone would be drawn about 4 cm)."""
    thin = drawn_size("solid", "#cylinder(1, 5, largest: 6)")[0]
    wide = drawn_size("solid", "#cylinder(3, 1, largest: 6)")[0]
    assert wide / thin == pytest.approx(3, rel=0.01)


@pytest.mark.parametrize("cone", ["cone(3, 4", "cone(2, 5", "cone(4, 1.5"])
def test_a_cones_height_beside_it(cone):
    """A cone's height ("4 cm") where it fits, never across its slant or its base: the label
    drawn red, no line's pixel under it."""
    from PIL import Image

    def png(label: str) -> Image.Image:
        svg = figures.clean(figures_typst.compile_svg("solid", f"#{cone}, height-label: {label}[4 cm])"))
        return Image.open(io.BytesIO(figures.to_png(svg))).convert("RGB")

    bare, labelled = png("hide"), png("text(fill: rgb(255, 0, 0))")
    lines = {(x, y) for y in range(bare.height) for x in range(bare.width) if sum(bare.getpixel((x, y))) < 300}
    reddish = lambda p: p[0] > 200 and p[1] < 140  # noqa: E731
    reds = {(x, y) for y in range(labelled.height) for x in range(labelled.width) if reddish(labelled.getpixel((x, y)))}
    assert reds and not lines & reds


def test_a_solids_lengths_beside_its_edges():
    """A cuboid's lengths ("10 mm") beside their edges, outwards, never across an edge: the
    labels drawn red, no edge's pixel under them."""
    from PIL import Image

    def png(labels: str) -> Image.Image:
        svg = figures.clean(figures_typst.compile_svg("solid", f"#cuboid(40, 20, 10{labels})"))
        return Image.open(io.BytesIO(figures.to_png(svg))).convert("RGB")

    labels = ", length-label: {}[40 mm], width-label: {}[20 mm], height-label: {}[10 mm]"
    bare = png(labels.replace("{}", "hide"))  # the same place taken, nothing drawn
    labelled = png(labels.replace("{}", "text(fill: rgb(255, 0, 0))"))
    assert bare.size == labelled.size
    edges = {(x, y) for y in range(bare.height) for x in range(bare.width) if sum(bare.getpixel((x, y))) < 300}
    reddish = lambda p: p[0] > 200 and p[1] < 140  # noqa: E731
    reds = {(x, y) for y in range(labelled.height) for x in range(labelled.width) if reddish(labelled.getpixel((x, y)))}
    assert reds and not edges & reds


@pytest.mark.parametrize(
    "body",
    [
        '#sphere(3, centre-name: "O", radius-label: {}[$R = 3$ cm])',  # too long above: beyond its end
        '#sphere(3, centre-name: "O", radius-label: {}[$R$])',
        '#sphere(5, centre-name: "O", section: 3, section-centre: "H", section-label: {}[$r$], '
        "radius-label: {}[5 cm], distance-label: {}[3 cm])",
        '#sphere(5, centre-name: "O", section: 4, section-centre: "H", section-label: {}[3 cm])',
        # a section through the centre ([OA] on it: its length divided by its height, 0) or
        # below it (its label was left of [OA], across it)
        '#sphere(5, centre-name: "O", section: 0, radius-label: {}[5 cm])',
        '#sphere(5, centre-name: "O", section: -3, section-centre: "H", radius-label: {}[5 cm])',
        '#sphere(5, centre-name: "O", section: -3, section-label: {}[4 cm], radius-label: {}[5 cm])',
        '#sphere(5, centre-name: "O", section: 0.5, radius-label: {}[5 cm])',
    ],
)
def test_a_spheres_lengths_clear_of_its_lines(body):
    """A sphere's lengths (its radius, a section's) beside their segments, clear of every line,
    the equator's or the section's dashed half, and of the centre's name (the radius's label
    against "O", on the equator: 3 drawings in 3). The labels drawn red, no line within 3
    pixels of them."""
    from PIL import Image

    def png(label: str) -> Image.Image:
        svg = figures.clean(figures_typst.compile_svg("solid", body.replace("{}", label)))
        return Image.open(io.BytesIO(figures.to_png(svg))).convert("RGB")

    bare, labelled = png("hide"), png("text(fill: rgb(255, 0, 0))")
    assert bare.size == labelled.size
    lines = {(x, y) for y in range(bare.height) for x in range(bare.width) if sum(bare.getpixel((x, y))) < 300}
    near = {(x + dx, y + dy) for x, y in lines for dx in range(-3, 4) for dy in range(-3, 4)}
    reddish = lambda p: p[0] > 200 and p[1] < 140  # noqa: E731
    reds = {(x, y) for y in range(labelled.height) for x in range(labelled.width) if reddish(labelled.getpixel((x, y)))}
    assert reds and not near & reds


def test_a_pyramids_height_length_clear_of_its_edges():
    """The height's length was written left of [SO] whatever the pyramid: on the hidden edge
    [SD], read as [SA]'s ("6 cm"). Beside [SO] only where it crosses no edge, else beside the
    pyramid on a double arrow as high as it (as the cone's): there, the drawing wider."""
    pyramid = '#pyramid(side: 4, height: 6, names: ("A", "B", "C", "D", "S"), foot: "O"{})'
    with_length = drawn_size("solid", pyramid.format(", height-label: [6 cm]"))[0]
    assert with_length > drawn_size("solid", pyramid.format(""))[0] + 20


def test_a_pyramids_names_clear_of_one_another():
    """A slim pyramid: its foot's name O was set at a fixed place, on D's. Each name now keeps
    clear of the edges, the height, and the names placed before it."""
    svg = figures_typst.compile_svg(
        "solid", '#pyramid(side: 2, height: 6, names: ("A", "B", "C", "D", "S"), foot: "O", side-label: [2 cm])'
    )
    spots = sorted(set(_glyphs(svg)))
    assert len(spots) >= 6
    assert all(math.dist(p, q) > 10 for i, p in enumerate(spots) for q in spots[i + 1 :])


@pytest.mark.parametrize(
    ("body", "beside"),
    [
        ("#pyramid(side: 4, height: 5, height-label: $h${})", False),
        ('#pyramid(side: 4, height: 5, foot: "O", names: ("A", "B", "C", "D", "S"), height-label: $h${})', False),
        ("#prism(((0, 0), (4, 0), (1, 3)), 4, height-label: $h${})", False),
        ("#prism(((0, 0), (4, 0), (2, 3)), 6, lying: true{})", False),
        ("#cuboid(5, 3, 2, length-label: $L$, width-label: $l$, height-label: $h${})", False),
        ('#cylinder(2, 5, centre-names: ("O", "O\'"), height-label: $h${})', False),
        ("#cylinder(2, 5, lying: true{})", False),
        ('#cone(3, 5, centre-name: "O", radius-label: $r$, height-label: $h${})', False),
        # too thin a base for its name: beside the solid, a line to it
        ("#prism(((0, 0), (4, 0), (1, 3)), 14{})", True),
        ('#pyramid(side: 2, height: 9, foot: "O"{})', True),
    ],
)
def test_a_bases_name_written_on_the_base(body, beside):
    """ "A pyramid whose base's area is B": no argument said it, B was written along an edge (6
    drawings in 6), or left out (a prism's, 6 in 6). On the base, tinted, clear of every line."""
    from PIL import Image

    def png(label: str) -> Image.Image:
        svg = figures.clean(figures_typst.compile_svg("solid", body.replace("{}", f", base-label: {label}[B]")))
        return Image.open(io.BytesIO(figures.to_png(svg))).convert("RGB")

    bare, labelled = png("hide"), png("text(fill: rgb(255, 0, 0))")
    assert bare.size == labelled.size
    pixels = [(x, y) for y in range(bare.height) for x in range(bare.width)]
    lines = {p for p in pixels if sum(bare.getpixel(p)) < 300}
    near = {(x + dx, y + dy) for x, y in lines for dx in range(-2, 3) for dy in range(-2, 3)}
    reddish = lambda p: p[0] > 200 and p[1] < 140  # noqa: E731
    reds = {p for p in pixels if reddish(labelled.getpixel(p))}
    assert reds and not near & reds
    tinted = {p for p in pixels if bare.getpixel(p) == (232, 232, 232)}
    assert tinted
    assert (len(reds & tinted) == 0) if beside else (reds <= tinted)


def test_a_bases_name_drawn_as_the_rule_says():
    rule = typst_families.FAMILIES["solid"].rules
    calls = re.findall(r"`((?:pyramid|prism)\([^`]*base-label: [^`]*\))`", rule)
    assert len(calls) == 2
    for call in calls:
        assert figures_typst.compile_svg("solid", "#" + call).startswith("<svg")
    with pytest.raises(figures_typst.Unusable, match="hides its base"):
        figures_typst.compile_svg("solid", "#cuboid(4, 3, 2, cubes: true, base-label: $B$)")


def _ball_fills(svg: str) -> list[str]:
    """The colours of a crystal's balls in the order they are drawn: each ball one circle of its
    colour, its lighter spot after it (left out, as black: the edge's arrows)."""
    fills = re.findall(r'fill="(#[0-9a-f]{6})"', figures.clean(svg).lower())
    return [f for f in fills if f in ("#0074d9", "#ff4136")]


@pytest.mark.parametrize(
    ("body", "blue", "red"),
    [
        ('#crystal(lattice: "simple", cells: 1, species: ((fill: blue), (fill: red)))', 4, 4),
        # a block of 3 × 3 × 3 ions: its corners all of the first species
        ('#crystal(lattice: "simple", cells: 2, species: ((fill: blue), (fill: red)))', 14, 13),
        ('#crystal(lattice: "body-centred", species: (fill: blue))', 9, 0),
        ('#crystal(lattice: "face-centred", species: (fill: blue))', 14, 0),
        ('#crystal(lattice: "body-centred", species: ((fill: blue), (fill: red)))', 8, 1),
        ('#crystal(lattice: "face-centred", species: ((fill: blue), (fill: red)))', 8, 6),
        ('#crystal(lattice: "body-centred", cells: 2, species: (fill: blue))', 27 + 8, 0),
        ('#crystal(lattice: "face-centred", cells: 2, species: (fill: blue))', 27 + 36, 0),
    ],
)
def test_a_crystals_balls_computed(body, blue, red):
    """A crystal's balls were placed by the AI's eye, as SVG (NaCl's 27 ions: 1 drawing in 4
    right): every ball placed and given its species by the lattice, computed."""
    fills = _ball_fills(figures_typst.compile_svg("solid", body))
    assert (fills.count("#0074d9"), fills.count("#ff4136")) == (blue, red)


def test_a_simple_crystals_two_species_alternate():
    """On a simple lattice two species alternate along every line (an ionic crystal): each
    ball's neighbours of the other species, the corners of a block of 3 × 3 × 3 the first's."""
    check = """
#let nodes = _crystal-nodes("simple", 2, true)
#let kind = nodes.map(((p, s)) => (repr(p), s)).to-dict()
#for (p, s) in nodes {
  for axis in range(3) {
    let q = p.map(x => x)
    q.at(axis) += 2
    if repr(q) in kind { assert(kind.at(repr(q)) != s, message: "neighbours alike") }
  }
}
#assert(nodes.filter(((p, _)) => p.all(x => x in (0, 4))).all(((_, s)) => s == 0), message: "a corner")
#crystal()
"""
    figures_typst.compile_svg("solid", check)


def test_a_crystal_drawn_back_to_front():
    """A ball in front hides those behind it: drawn from the farthest to the nearest (balls of
    different planes overlapping the wrong way, as SVG). A body-centred cell: its four back
    corners, then its centre, then its four front corners."""
    body = '#crystal(lattice: "body-centred", species: ((fill: blue), (fill: red)))'
    fills = _ball_fills(figures_typst.compile_svg("solid", body))
    assert fills == ["#0074d9"] * 4 + ["#ff4136"] + ["#0074d9"] * 4


def test_a_crystals_legend_and_edge():
    """Its legend (each species' ball and name) beside the block, its edge's length a double
    arrow below it: the drawing wider and taller, the names and the label written."""
    bare = '#crystal(lattice: "face-centred", species: ((fill: blue), (fill: red)))'
    species = "((name: [A], fill: blue), (name: [B], fill: red))"
    named = f'#crystal(lattice: "face-centred", species: {species}, edge-label: $a$)'
    svg = figures_typst.compile_svg("solid", named)
    assert len(_glyphs(svg)) == 3
    assert _ball_fills(svg)[-2:] == ["#0074d9", "#ff4136"]  # the legend's balls, last
    (w0, h0), (w1, h1) = drawn_size("solid", bare), drawn_size("solid", named)
    assert w1 > w0 + 20 and h1 > h0 + 15


def test_a_crystals_legend_left_out_with_false():
    """`legend: false` (as the AI writes it) drew the legend all the same: only none left it
    out. False now as none: no name written, no legend ball."""
    species = "((name: [A], fill: blue), (name: [B], fill: red))"
    for off in ("none", "false"):
        body = f'#crystal(lattice: "body-centred", species: {species}, legend: {off})'
        svg = figures_typst.compile_svg("solid", body)
        assert not _glyphs(svg) and _ball_fills(svg) == ["#0074d9"] * 4 + ["#ff4136"] + ["#0074d9"] * 4


def test_a_crystals_balls_cut_by_its_cube():
    """cut: true, each ball cut by the cube's faces (a corner's eighth, a face's half): nothing
    drawn beyond the cube, the drawing as wide as the cube's projection (4 cm and its depth)."""
    cut = drawn_size("solid", '#crystal(lattice: "face-centred", compact: true, cut: true, species: (fill: blue))')
    whole = drawn_size("solid", '#crystal(lattice: "face-centred", compact: true, species: (fill: blue))')
    cube = 4 / 2.54 * 72 * (1 + 0.55 * math.cos(math.radians(24)))
    assert cut[0] == pytest.approx(cube, abs=2)
    assert whole[0] > cut[0] + 40


def test_a_crystal_refused_saying_why():
    """A lattice it hasn't, or a colour it doesn't know: refused, saying what it takes."""
    for body, said in (
        ('#crystal(lattice: "hexagonal")', "face-centred"),
        ('#crystal(species: (fill: "violet"))', "a colour"),
        ("#crystal(cells: 0)", "cells"),
    ):
        with pytest.raises(figures_typst.Unusable, match=said):
            figures_typst.compile_svg("solid", body)


def test_a_crystal_drawn_as_the_rule_says():
    """The rule's own crystal call compiles."""
    rule = (typst_families.RULES / "solid.md").read_text(encoding="utf-8")
    call = re.search(r"`(crystal\([^`]*\))`", rule)
    assert call
    assert _ball_fills(figures_typst.compile_svg("solid", "#" + call[1]))


@pytest.mark.parametrize(
    "pyramid", ["pyramid(side: 6, height: 3", "pyramid(side: 4, height: 4", "pyramid(side: 3, height: 6"]
)
def test_a_short_height_length_beside_the_pyramids_height(pyramid):
    """Where it fits (a short length, "h"), the height's length beside [SO]: no double arrow
    beside the pyramid (the drawing no wider), and clear of every edge, the hidden [SD] close
    to [SO] too: the label drawn red, no line within 2 pixels of it, nearer [SO] (the
    drawing's middle) than its sides."""
    from PIL import Image

    body = f'#{pyramid}, names: ("A", "B", "C", "D", "S"), foot: "O"{{}})'

    def png(label: str) -> Image.Image:
        svg = figures.clean(figures_typst.compile_svg("solid", body.format(f", height-label: {label}[h]")))
        return Image.open(io.BytesIO(figures.to_png(svg))).convert("RGB")

    assert drawn_size("solid", body.format(", height-label: [h]")) == pytest.approx(
        drawn_size("solid", body.format(""))
    )
    bare, labelled = png("hide"), png("text(fill: rgb(255, 0, 0))")
    assert bare.size == labelled.size
    lines = {(x, y) for y in range(bare.height) for x in range(bare.width) if sum(bare.getpixel((x, y))) < 300}
    near = {(x + dx, y + dy) for x, y in lines for dx in range(-2, 3) for dy in range(-2, 3)}
    reddish = lambda p: p[0] > 200 and p[1] < 140  # noqa: E731
    reds = {(x, y) for y in range(labelled.height) for x in range(labelled.width) if reddish(labelled.getpixel((x, y)))}
    assert reds and not near & reds
    middle = sum(x for x, _ in reds) / len(reds)
    assert abs(middle - bare.width / 2) < bare.width / 4


def test_a_cuboid_of_unit_cubes_shows_every_cube():
    """A cuboid "of 4 × 3 × 2 unit cubes" was drawn empty, no cube in it (0 drawings in 3):
    `cubes: true` draws every cube's edges on its seen faces (3 + 1 on the front, 3 + 2 on the
    top, 2 + 1 on the right) and no hidden edge (it is full); lengths not whole refused."""
    plain = figures.clean(figures_typst.compile_svg("solid", "#cuboid(4, 3, 2)"))
    cubes = figures.clean(figures_typst.compile_svg("solid", "#cuboid(4, 3, 2, cubes: true)"))
    assert "stroke-dasharray" not in cubes
    assert cubes.count("<path") - (plain.count("<path") - 3) == 3 + 1 + 3 + 2 + 2 + 1
    with pytest.raises(figures_typst.Unusable, match="counts of cubes"):
        figures_typst.compile_svg("solid", "#cuboid(4, 2.5, 2, cubes: true)")
    rule = typst_families.FAMILIES["solid"].rules
    (call,) = re.findall(r"`(cuboid\([^`]*cubes: true\))`", rule)
    assert figures_typst.compile_svg("solid", "#" + call).startswith("<svg")


def test_the_earth_drawn_from_latitudes_and_longitudes():
    """A point of the Earth by its latitude and longitude was drawn as SVG by the AI (3 in 3),
    its names over the ball, its angles unreadable: `globe` places it from its two angles, its
    meridian, parallel and both angles at the centre computed (two values written: 45° and
    30°); a latitude beyond 90° refused; the rule's call compiles."""
    with_angles = figures_typst.compile_svg("solid", "#globe(points: (M: (45, 30)), poles: none, centre-name: none)")
    without = figures_typst.compile_svg(
        "solid", "#globe(points: (M: (45, 30)), angles: false, poles: none, centre-name: none)"
    )
    assert len(_glyphs(with_angles)) - len(_glyphs(without)) == 2
    assert with_angles != figures_typst.compile_svg(
        "solid", "#globe(points: (M: (45, 60)), poles: none, centre-name: none)"
    )
    with pytest.raises(figures_typst.Unusable, match="latitude, longitude"):
        figures_typst.compile_svg("solid", "#globe(points: (M: (120, 30)))")
    rule = typst_families.FAMILIES["solid"].rules
    (call,) = re.findall(r"`(globe\([^`]*\))`", rule)
    assert figures_typst.compile_svg("solid", "#" + call).startswith("<svg")


def test_a_points_coordinates_written_in_a_frame_of_space():
    """A cuboid in a frame of origin A, its point G "of coordinates (4 ; 3 ; 2)": the AI drew
    the frame on the edges with no unit and no coordinates (0 drawings in 3), the rule saying
    so for any frame on a vertex. `coordinates:` writes them after the point's name (more text);
    a name not among the points refused; the rule keeps the axes when the frame has a unit
    of its own."""
    points = "A: (0, 0, 0), B: (4, 0, 0), D: (0, 3, 0), E: (0, 0, 2), G: (4, 3, 2)"
    plain = figures_typst.compile_svg("solid", f'#space(origin: "A", points: ({points}))')
    written = figures_typst.compile_svg("solid", f'#space(origin: "A", points: ({points}), coordinates: ("G",))')
    assert len(_glyphs(written)) > len(_glyphs(plain))
    with pytest.raises(figures_typst.Unusable, match="not in points"):
        figures_typst.compile_svg("solid", f'#space(origin: "A", points: ({points}), coordinates: ("K",))')
    rule = typst_families.FAMILIES["solid"].rules
    assert "a frame with a unit of its own" in rule and 'coordinates: ("G",)' in rule


EARTH = """#layers(((name: [croûte], depth: 30), (name: [manteau supérieur], depth: 670),
  (name: [manteau inférieur], depth: 2900), (name: [noyau externe liquide], depth: 5100),
  (name: [noyau interne solide], depth: 6370)),
  zones: ((name: [lithosphère], from: 0, to: 100), (name: [asthénosphère], from: 100, to: 670)))"""


def test_a_bodys_layers_their_depths_and_names_apart():
    """The Earth's layers drawn as SVG by the AI: its depths piled up (« 0 km » on « 30 km »,
    « 6 370 km » on « 5 100 km »), names on the wrong layer, the crust too thin to see (3
    figures, 2 of them 0/3). `layers` draws a quarter of the body from each layer's bottom
    depth: the depths at their boundaries on its straight edge, spread apart, the names in a
    column right of it, apart too, the crust's band drawn thicker than its 0.5 %."""
    svg = figures_typst.compile_svg("solid", EARTH)
    glyphs = _glyphs(svg)
    width = float(re.search(r'viewBox="0 0 ([\d.]+)', svg)[1])
    # the depths left of the quarter, the names right of it: five each, none on another
    depths = sorted(y for x, y in glyphs if width * 0.15 < x < width * 0.45)
    names = sorted(y for x, y in glyphs if x > width * 0.6)
    assert len(depths) == 5 and len(names) == 5, (depths, names)
    for column in (depths, names):
        assert all(b - a >= 8 for a, b in itertools.pairwise(column)), column


def test_a_bodys_layers_from_the_surface_down():
    """Layers given out of order, or a depth missing: refused, saying how to give them."""
    with pytest.raises(figures_typst.Unusable, match="from the surface down"):
        figures_typst.compile_svg("solid", "#layers(((name: [a], depth: 50), (name: [b], depth: 20)))")
    with pytest.raises(figures_typst.Unusable, match="its bottom's depth"):
        figures_typst.compile_svg("solid", "#layers(((name: [a],), (name: [b], depth: 20)))")


def test_a_bodys_layers_given_by_their_radii():
    """The Sun's zones given from its centre (« jusqu'à 500 000 km du centre »), the Moon's
    core by its radius: each such layer by its radius, written as the lesson gives it, a line
    from the centre to its top below the quarter (a dotted guide up to it), never a depth the
    AI would have computed (196 000 km written for 500 000 km)."""
    sun = figures_typst.compile_svg(
        "solid",
        "#layers(((name: [zone convective], radius: 696000), (name: [zone radiative], radius: 500000),"
        " (name: [noyau], radius: 175000)), surface: [photosphère])",
    )
    assert figures_typst.compile_svg("solid", EARTH).count("stroke-dasharray") == 0
    # a layer's bottom from the next one's radius: the Moon's mantle, between its crust's
    # depth and its core's radius
    moon = "#layers(((name: [croûte], depth: 50), (name: [manteau]), (name: [noyau], radius: 350, depth: 1737)))"
    one = figures_typst.compile_svg("solid", moon).count("stroke-dasharray")
    assert one > 0 and sun.count("stroke-dasharray") == 3 * one  # a guide for each radius
    with pytest.raises(figures_typst.Unusable, match="deeper than the one above"):
        figures_typst.compile_svg("solid", "#layers(((name: [a], radius: 10), (name: [b], radius: 20)))")


PYRAMID = 'names: ("A", "B", "C", "D", "S"), foot: "H"'
CUBOID = 'names: ("A", "B", "C", "D", "E", "F", "G", "H")'


@pytest.mark.parametrize(
    ("body", "hidden"),
    [
        # the base's diagonals, inside (the base turned away): dashed, with the pyramid's own 4
        (f'#pyramid(side: 4, height: 4, {PYRAMID}, segments: (("A", "C"), ("B", "D")))', 6),
        # the height again, in red: dashed as it is (inside)
        (f'#pyramid(side: 4, height: 4, {PYRAMID}, segments: (("S", "H", red),))', 5),
        # an edge seen in red: solid
        (f'#pyramid(side: 4, height: 5, {PYRAMID}, segments: (("S", "A", red),))', 4),
        # a face's diagonal on the front (AF) and the top (EG): solid; the space diagonal AG: dashed
        (f'#cuboid(5, 3, 3, {CUBOID}, segments: (("A", "F"), ("E", "G")))', 3),
        (f'#cuboid(5, 3, 3, {CUBOID}, segments: (("A", "G", blue),))', 4),
        # a segment to the section's point, on the front face: solid
        (
            '#prism(((0, 0), (4, 0), (1, 3)), 4, names: ("A", "B", "C", "D", "E", "F"), section: 2, '
            'section-names: ("I", "J", "K"), segments: (("A", "J"),))',
            5,
        ),
    ],
)
def test_a_solids_segments_dashed_as_computed(body, hidden):
    """A segment the description adds to a solid (a diagonal, a height, an edge in colour), between
    its named points: solid when a face seen holds it, else dashed, computed (asked to add [AC] to
    a pyramid, the AI drew it all again with space(), another view and other names)."""
    svg = figures.clean(figures_typst.compile_svg("solid", body))
    assert svg.count("stroke-dasharray") == hidden


def test_a_solids_colours_drawn():
    """A segment's colour, a face's and the section's, as the description gives them: the segment
    in it, the face and the section tinted (the edges seen through them); « the height in red »
    was said done, the pyramid having no colour."""
    svg = figures.clean(
        figures_typst.compile_svg(
            "solid",
            f'#pyramid(side: 4, height: 4, {PYRAMID}, section: 2, section-names: ("I", "J", "K", "L"), '
            'section-fill: blue, segments: (("S", "H", red),), fills: (("A", "B", "S", yellow),))',
        )
    )
    assert 'stroke="#ff4136"' in svg  # red
    tints = re.findall(r'fill="#([0-9a-f]{6})([0-9a-f]{2})"', svg)
    assert {colour for colour, _ in tints} == {"ffdc00", "0074d9"}  # yellow, blue
    assert all(int(alpha, 16) < 128 for _, alpha in tints)  # see-through


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (f'#pyramid({PYRAMID}, segments: (("A", "X"),))', '"X" is none of the points named (A, B, C, D, S, H)'),
        (f'#pyramid({PYRAMID}, fills: (("A", "B", "Z", blue),))', '"Z" is none of the points named'),
        (f'#pyramid({PYRAMID}, fills: (("A", "B", "S"),))', "fills: each the polygon's points then its colour"),
        (f'#cuboid(2, 2, 2, {CUBOID}, segments: (("A", "G", "red"),))', 'segments: each ("A", "C") or ("A", "C", red)'),
    ],
)
def test_a_solids_segment_refused_saying_why(body, said):
    """A segment or a face whose point isn't named, or written otherwise: refused saying what is
    named and how (Typst's message given back to the AI)."""
    with pytest.raises(figures_typst.Unusable) as error:
        figures_typst.compile_svg("solid", body)
    assert said in str(error.value)


CYLINDER = 'centre-names: ("O", "O\'")'
CONE = 'apex-name: "S", centre-name: "O", base-name: "A"'


@pytest.mark.parametrize(
    ("body", "hidden"),
    [
        # the base's back half, the axis (dashed as drawn): and a radius of the base, behind the side
        (f'#cylinder(3, 5, {CYLINDER}, points: (A: 0), segments: (("O", "A", red),))', 3),
        # a slant line of the side in front: solid; one at the back: dashed
        (f'#cylinder(3, 5, {CYLINDER}, points: (B: 270), top-points: ("C": 270), segments: (("B", "C"),))', 2),
        (f'#cylinder(3, 5, {CYLINDER}, points: (B: 90), top-points: ("C": 90), segments: (("B", "C"),))', 3),
        # a radius of the top: solid
        (f'#cylinder(3, 5, {CYLINDER}, top-points: ("A\'": 0), segments: (("O\'", "A\'"),))', 2),
        # the cone's slant height to A (seen) solid, its height inside dashed; to a point at the back dashed
        (f'#cone(3, 4, {CONE}, segments: (("S", "A", blue),))', 2),
        (f'#cone(3, 4, {CONE}, segments: (("S", "O", red),))', 3),
        (f'#cone(3, 4, {CONE}, points: (B: 100), segments: (("S", "B"),))', 3),
        # on a ball its diameter solid, as drawn
        ('#sphere(3, centre-name: "O", diameter: ("A", "B"), segments: (("A", "B", red),))', 1),
    ],
)
def test_a_round_solids_segments_dashed_as_computed(body, hidden):
    """A segment the description adds to a round solid (a radius, a height, a slant height in colour),
    between its named points: solid when it lies on a surface seen, else dashed, computed (asked for
    a cylinder's radius [OA] in red and its base in blue, a cone's height in red: none drawn)."""
    svg = figures.clean(figures_typst.compile_svg("solid", body))
    assert svg.count("stroke-dasharray") == hidden


@pytest.mark.parametrize(
    "body",
    [
        f'#cylinder(3, 5, {CYLINDER}, points: (A: 0), segments: (("O", "A", red),), fills: (("base", blue),), '
        "section: 2, section-fill: yellow)",
        f'#cone(3, 4, {CONE}, segments: (("S", "O", red),), fills: (("side", blue),), section: 2, '
        "section-fill: yellow)",
        '#sphere(3, diameter: ("A", "B"), segments: (("A", "B", red),), fills: (("ball", blue),), section: 1, '
        "section-fill: yellow)",
        '#hemisphere(3, centre-name: "O", points: (A: 300), segments: (("O", "A", red),), '
        'fills: (("dome", blue), ("base", yellow)))',
    ],
)
def test_a_round_solids_colours_drawn(body):
    """A round solid's segment in its colour, its parts and its section tinted (see-through)."""
    svg = figures.clean(figures_typst.compile_svg("solid", body))
    assert 'stroke="#ff4136"' in svg  # red
    tints = re.findall(r'fill="#([0-9a-f]{6})([0-9a-f]{2})"', svg)
    assert {colour for colour, _ in tints} == {"0074d9", "ffdc00"}  # blue, yellow
    assert all(int(alpha, 16) < 128 for _, alpha in tints)


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (f'#cylinder(3, 5, {CYLINDER}, segments: (("O", "X"),))', '"X" is none of the points named (O, O\')'),
        (f'#cone(3, 4, {CONE}, fills: (("top", blue),))', '"top" is none of this solid\'s parts (base, side)'),
        ('#sphere(3, points: (A: "front"),)', "A's angle on the circle, in degrees"),
        ("#cylinder(3, 5, lying: true, points: (A: 0))", "on a standing cylinder's circles only"),
    ],
)
def test_a_round_solids_segment_refused_saying_why(body, said):
    """A point not named, a part the solid hasn't, an angle that isn't one: refused saying why."""
    with pytest.raises(figures_typst.Unusable) as error:
        figures_typst.compile_svg("solid", body)
    assert said in str(error.value)


def test_a_perspectives_viewer_looks_along_what_it_draws_as_one_point():
    """What is hidden is computed from the way towards the viewer: the one line each perspective
    (the solids', the frame's, a crystal's) draws as a single point. Another would dash the
    wrong edges, without an error."""
    checks = "\n".join(
        f"""#for p in ((0, 0, 0), (1, 2, 3)) {{
  let (a, b) = ({name}-proj(p), {name}-proj(_add(p, {name}-view)))
  assert(_len(_sub(a, b)) < 1e-9, message: "{name}")
}}
#assert(_len({name}-proj((1, 1, 1))) > 0.1)"""
        for name in ("_frame", "_crystal")
    )
    solids = checks.split("#assert")[0].replace("_frame-", "_")
    figures_typst.compile_svg("solid", f"{checks}\n{solids}\n#cuboid(5, 3, 2)")
