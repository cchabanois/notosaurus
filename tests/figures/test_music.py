"""The music family (typed-scores): a staff and its notes engraved from their text."""

import re
import tarfile

import pytest

from notosaurus_core import figures_typst, typst_credits, typst_families, typst_packages


def test_the_music_rules_example_compiles_and_credits_typed_scores():
    """The rule's example draws its staff, credited to typed-scores alone (its score given
    defaults by the preamble stays the package's)."""
    example = typst_families.FAMILIES["music"].rules.split("exactly so:\n")[1].split("\n- ")[0]
    assert figures_typst.compile_svg("music", example).startswith("<svg")
    assert typst_credits.made_with("music", example)[1:] == ["typed-scores 0.7.0"]


def test_a_melody_of_several_bars_reads_on_a_card():
    """Four bars with their words under the notes: at typed-scores' own sizes, on one line,
    its words were refused as too small to read; wrapped at a phone's width, they read."""
    melody = (
        '#score(key: "F", bars: ((notes: "f4:q g a f", lyrics: "Frè -- re Jac -- ques"), '
        '(notes: "f4:q g a f", lyrics: "Frè -- re Jac -- ques"), '
        '(notes: "a4:q bb c5:h", lyrics: "Dor -- mez vous"), (notes: "a4:q bb c5:h", lyrics: "Dor -- mez vous")))'
    )
    svg = figures_typst.compile_svg("music", melody)
    assert figures_typst.readable_px(svg) >= 9


def test_eighths_beamed_as_a_school_book_shows_them():
    """Two eighths joined by a beam, not each with its flag: typed-scores flags them unless asked."""
    beamed = figures_typst.compile_svg("music", '#score(bars: ((notes: "c5:e d e f g:h"),))')
    flagged = figures_typst.compile_svg("music", '#score(beams: false, bars: ((notes: "c5:e d e f g:h"),))')
    assert beamed != flagged


@pytest.mark.parametrize(
    "notes",
    [
        'clef: "bass", bars: ((notes: "c3:w"),)',
        'key: "Am", time: "3/4", bars: ((notes: "a4:h."),)',
        'clef: "percussion", bars: ((notes: "c5:q c c:e c r:q"),)',
        'bars: ((notes: "(c4 e g):h r:h"),)',
    ],
)
def test_the_rules_clefs_keys_rests_and_chords_compile(notes):
    assert figures_typst.compile_svg("music", f"#score({notes})").startswith("<svg")


def test_a_measure_that_doesnt_fill_its_time_is_refused_saying_why():
    """Three quarters in a 4/4 measure: refused, typed-scores saying the measure's length (for
    the AI to correct it), never drawn wrong."""
    with pytest.raises(figures_typst.Unusable) as refused:
        figures_typst.compile_svg("music", '#score(bars: ((notes: "c4:q d e"),))')
    assert re.search(r"bar|measure|duration", str(refused.value), re.I)


def test_typed_scores_ships_bravuras_licence():
    """Its glyphs are Bravura's (OFL-1.1): the licence's text goes with every copy of them, in
    the archive the add-on and the app ship."""
    with tarfile.open(typst_packages.ARCHIVES / "typed-scores-0.7.0.tar.gz") as tar:
        notice = tar.extractfile("src/assets/glyphs/BRAVURA-OFL.txt").read().decode()  # type: ignore[union-attr]
    assert "SIL OPEN FONT LICENSE" in notice.upper() and "Steinberg" in notice


def test_rests_shown_apart_each_named_under_it():
    """The rests and their names: typed-scores names notes only (a rest's word refused), and a
    rest alone fills no measure; symbols draws each on its own staff, its name under it."""
    svg = figures_typst.compile_svg("music", '#symbols(("r:w", [pause]), ("r:q", [soupir]))')
    assert figures_typst.readable_px(svg) >= 9


def test_the_music_rules_calls_compile():
    rules = typst_families.FAMILIES["music"].rules
    calls = re.findall(r"`#?((?:symbols|score)\([^`]*\))`", rules)
    assert calls
    for call in calls:
        assert figures_typst.compile_svg("music", "#" + call).startswith("<svg"), call
