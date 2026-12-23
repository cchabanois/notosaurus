"""A map the atlas refuses twice for a name it doesn't have (a town, a color) is drawn by the
atlas leniently, what it refused left out and told to the user under it (picture_source.notes),
never drawn by hand as SVG (rough shapes in place of the countries)."""

import asyncio

from figures.support import SQUARE
from notosaurus_core import figure_svg, figures_typst, pictures, typst_families
from notosaurus_core.config import AIConfig
from notosaurus_core.models import Card, FigureNote

S = AIConfig(llm="gemini", gemini_api_key="k")


def drawing(monkeypatch, typst: str) -> list[str]:
    """The AI draws `typst` (a map), always the same; drawn by hand as SVG: SQUARE, counted."""
    by_hand = []

    async def answer(s, images, text, schema, *args, **kwargs):
        if schema is typst_families.Kind:
            return typst_families.Kind(family="map")
        return figures_typst.Figure(typst=typst)

    async def drawn(*args, **kwargs):
        by_hand.append(1)
        return SQUARE

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    monkeypatch.setattr(figures_typst, "available", lambda: True)
    monkeypatch.setattr(figure_svg, "drawn", drawn)
    return by_hand


def test_a_map_refused_twice_for_a_name_drawn_leniently_what_it_left_out_told(monkeypatch, tmp_path):
    by_hand = drawing(
        monkeypatch,
        '#map(countries: "France", cities: ("Paris", "Calais", "Pau", "Gap"), '
        'groups: ((legend: "Nord", countries: ("Belgique",), colour: "violet"),))',
    )
    card = Card(id="c1", front="Pau ?", back="Béarn", figure="La France avec Paris, Calais, Pau et Gap")
    asyncio.run(pictures.figure_or_picture(S, tmp_path, card))
    assert by_hand == []
    assert card.picture_source is not None and card.picture_source.engine == "typst"
    assert card.picture_source.notes == [
        FigureNote(code="left_out", kind="color", name="violet"),
        FigureNote(code="left_out", kind="city", name="Pau"),
        FigureNote(code="left_out", kind="city", name="Gap"),
    ]


def test_a_map_refused_for_its_form_still_drawn_as_svg(monkeypatch, tmp_path):
    """Refused for what lenient never leaves out (a route of one place): as before, by hand."""
    by_hand = drawing(monkeypatch, '#map(routes: ((legend: "R", places: ("Paris",)),))')
    card = Card(id="c1", front="?", back="!", figure="Une route depuis Paris")
    asyncio.run(pictures.figure_or_picture(S, tmp_path, card))
    assert by_hand == [1]
    assert card.picture_source is not None and card.picture_source.notes == []
