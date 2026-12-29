"""Figures on cards: drawn by the AI (Typst, else SVG), told what to draw again, checked when
asked, shown, exported; a figure or a picture decided."""

import asyncio
import json
import math
import re

import apkg
import pytest
from helpers import plain_image

from app import lessons
from figures.support import SQUARE, TRIANGLE, rule_example
from notosaurus_core import (
    figure_labels,
    figure_making,
    figure_svg,
    figures,
    figures_typst,
    llm,
    pictures,
    typst_families,
)
from notosaurus_core.config import AIConfig
from notosaurus_core.errors import AppError


def test_figures_drawn_shown_and_exported(client, tmp_path):
    lesson = client.post("/api/extract", data={"prompt": "Le triangle rectangle (géométrie)"}).json()
    assert all(c["figure"] and not c["picture"] for c in lesson["cards"])
    res = client.post(f"/api/lessons/{lesson['id']}/pictures", json={"draw": True}).json()
    assert res["failures"] == 0
    cards = res["lesson"]["cards"]
    assert all(c["picture"].endswith(".svg") for c in cards)

    # Served as an image that can't run anything, even opened on its own
    r = client.get(f"/api/lessons/{lesson['id']}/pictures/{cards[1]['picture']}")
    assert r.headers["content-type"] == "image/svg+xml"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert "« c »" not in r.text and ">c<" in r.text  # the label from the description

    # In the package: the card with its figure
    body = {"deck": lesson["deck"], "cards": cards, "lesson_id": lesson["id"]}
    package = apkg.export(client, body, tmp_path)
    assert {cards[0]["picture"], cards[1]["picture"]} <= set(package.media_map.values())
    assert any(f'<img src="{cards[0]["picture"]}">' in note[2] for note in package.notes)


def test_each_cards_steps_told_as_they_begin(client):
    """Asked as a stream: each card's steps (drawn, then its picture ready), then the answer
    as without it. Not checked: the user asks it (check)."""
    lesson = client.post("/api/extract", data={"prompt": "Le triangle rectangle (géométrie)"}).json()
    res = client.post(
        f"/api/lessons/{lesson['id']}/pictures", json={"draw": True}, headers={"Accept": "application/x-ndjson"}
    )
    lines = [json.loads(line) for line in res.text.splitlines()]
    steps = [(line["card"], line["step"]) for line in lines if "step" in line]
    for card in lesson["cards"]:
        assert [s for c, s in steps if c == card["id"]] == ["drawing", "ready"]
    answer = lines[-1]["result"]
    assert answer["failures"] == 0 and all(c["picture"].endswith(".svg") for c in answer["lesson"]["cards"])


def test_redraw_a_figure_from_its_description(client):
    lesson = client.post("/api/extract", data={"prompt": "géométrie"}).json()
    card = lesson["cards"][0]
    url = f"/api/lessons/{lesson['id']}/cards/{card['id']}/picture/make"
    res = client.post(url, json={"subject": "Un triangle, l'hypoténuse étiquetée « hypoténuse »"}).json()
    assert res["card"]["figure"].startswith("Un triangle") and res["card"]["picture"].endswith(".svg")
    svg = (lessons.folder(lesson["id"]) / "images" / res["card"]["picture"]).read_text(encoding="utf-8")
    assert "hypoténuse" in svg
    # Asked as a stream ("✨ Image" again, then drawn again): its steps, then the answer as before
    for path, body in (("make", {"subject": "Un triangle rectangle"}), ("draw", None)):
        streamed = client.post(
            url.replace("/make", f"/{path}"), json=body, headers={"Accept": "application/x-ndjson"}
        ).text.splitlines()
        lines = [json.loads(line) for line in streamed]
        assert [line["step"]["step"] for line in lines if "step" in line] == ["drawing"]
        assert lines[-1]["result"]["card"]["picture"].endswith(".svg")
    # No picture any more: a text card again
    gone = client.delete(f"/api/lessons/{lesson['id']}/cards/{card['id']}/picture").json()["card"]
    assert (gone["figure"], gone["picture"]) == ("", "")


def test_a_figure_with_the_answer_goes_on_the_back(client, tmp_path):
    """ "What is a tangent?": the figure belongs to the answer, it shows with it only."""
    lesson = client.post("/api/extract", data={"prompt": "géométrie"}).json()
    cards = client.post(f"/api/lessons/{lesson['id']}/pictures", json={"draw": True}).json()["lesson"]["cards"]
    tangent = next(c for c in cards if c["picture_on_back"])
    assert tangent["front"].startswith("Qu'est-ce qu'une tangente")
    body = {"deck": lesson["deck"], "cards": cards, "lesson_id": lesson["id"]}
    package = apkg.export(client, body, tmp_path)
    note = next(n for n in package.notes if package.fields_by_name(n)["Front"].startswith("Qu'est-ce qu'une tangente"))
    fields = package.fields_by_name(note)
    assert fields["Picture"] == "" and fields["BackPicture"].startswith("<img")  # with the answer only
    (template,) = package.models[note[1]]["tmpls"]  # a text card, as any: its picture with the answer
    assert "{{BackPicture}}" not in template["qfmt"] and "{{BackPicture}}" in template["afmt"]


def test_draw_decides_a_figure_or_a_picture(client, monkeypatch):
    """“🎨 Draw” on a card with nothing: the AI decides from the card (and what was written,
    any language) a figure or a picture, and describes it."""
    from notosaurus_core import llm
    from notosaurus_core.models import PicturePlan

    asked = []

    async def plan(s, front, back, written="", language="English"):
        asked.append((front, back, written, language))
        if "\\cup" in back:
            return PicturePlan(
                kind="figure", description="Deux ensembles A et B, leur réunion hachurée", figure_kind="sets"
            )
        return PicturePlan(kind="picture", description="a red apple", search="red apple")

    async def draw(s, subject):  # the image model: never a real one here (no key on the CI, a cost elsewhere)
        return plain_image(64, 64, "red", "PNG")

    monkeypatch.setattr(llm, "plan_picture", plan)
    monkeypatch.setattr(pictures, "draw", draw)
    lesson = client.post("/api/extract", data={"prompt": "FR → ES"}).json()
    cards = [{**lesson["cards"][0], "front": "La réunion de A et B ?", "back": r"\(A \cup B\)"}, lesson["cards"][1]]
    client.put(f"/api/lessons/{lesson['id']}", json={**lesson, "cards": cards})
    url = f"/api/lessons/{lesson['id']}/cards/{{}}/picture/make"
    french = {"X-Notosaurus-Lang": "fr"}

    union = client.post(url.format(cards[0]["id"]), json={"subject": ""}, headers=french).json()["card"]
    assert union["figure"] == "Deux ensembles A et B, leur réunion hachurée" and union["picture"].endswith(".svg")
    assert union["picture_prompt"] == "" and asked[-1] == ("La réunion de A et B ?", r"\(A \cup B\)", "", "French")
    assert union["figure_kind"] == "sets"  # kept: its figure drawn again without asking it

    apple = client.post(url.format(cards[1]["id"]), json={"subject": "une pomme rouge"}, headers=french).json()["card"]
    assert (apple["picture_prompt"], apple["picture_search"], apple["figure"]) == ("a red apple", "red apple", "")
    assert asked[-1][2] == "une pomme rouge"

    # A figure's own description changed: that figure redrawn, nothing decided again
    count = len(asked)
    again = client.post(url.format(cards[0]["id"]), json={"subject": "Deux ensembles, rien de hachuré"}).json()["card"]
    assert again["figure"] == "Deux ensembles, rien de hachuré" and len(asked) == count
    assert again["figure_kind"] == ""  # another figure: its kind asked when drawn


def test_search_written_in_any_language(client, monkeypatch):
    from notosaurus_core import llm, stock

    async def words(s, written, context=""):
        assert context == "La réunion ? → A ∪ B"
        return "union Venn diagram"

    async def as_found(s, subject, context="", pixabay_key="", credit=False):
        return
        yield

    monkeypatch.setattr(llm, "search_words", words)
    monkeypatch.setattr(stock, "sorted_as_found", as_found)
    res = client.post(
        "/api/pictures/search", json={"subject": r"\(A \cup B\)", "context": "La réunion ? → A ∪ B"}
    ).json()
    assert res == {"results": [], "words": "union Venn diagram"}


def drawing_with(monkeypatch, light_svg=SQUARE, problem="", careful=False):
    """draw_figure with a fake AI: the light drawing `light_svg` (with thinking: B), what a
    check found (`problem`); the calls made, in order."""
    calls = []

    async def answer(s, images, text, schema, system=None, light=False, **options):
        calls.append({"schema": schema.__name__, "light": light, "text": text, "images": len(images)})
        return schema(svg=light_svg if light else SQUARE.replace(">A<", ">B<"))

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    monkeypatch.setattr(figures_typst, "available", lambda: False)  # the circuit, as SVG (Typst: below)
    svg = asyncio.run(llm.draw_figure(AIConfig(llm="gemini"), "un triangle ABC", problem=problem, careful=careful))
    return svg, calls


def test_a_figure_drawn_light_and_not_checked(monkeypatch):
    """Drawn quickly, one call: not checked (the user asks it, check_figure)."""
    svg, calls = drawing_with(monkeypatch)
    assert ">A<" in svg and svg.startswith("<svg") and 'width="400"' in svg  # cleaned
    assert [(c["schema"], c["light"], c["images"]) for c in calls] == [("Drawing", True, 0)]


def test_a_figure_found_wrong_drawn_again_told_why(monkeypatch):
    """Told the problem: quickly first; with the model's thinking when asked (careful)."""
    svg, calls = drawing_with(monkeypatch, problem="The arc is on the wrong side of the line.")
    assert ">A<" in svg and [(c["schema"], c["light"]) for c in calls] == [("Drawing", True)]
    assert "The arc is on the wrong side of the line." in calls[-1]["text"]
    svg, calls = drawing_with(monkeypatch, problem="The arc is on the wrong side of the line.", careful=True)
    assert ">B<" in svg and [(c["schema"], c["light"]) for c in calls] == [("Drawing", False)]
    assert "The arc is on the wrong side of the line." in calls[-1]["text"]


def test_an_unusable_light_figure_drawn_again_with_thinking(monkeypatch):
    svg, calls = drawing_with(monkeypatch, light_svg="no figure")
    assert ">B<" in svg and [c["light"] for c in calls] == [True, False]


def test_typst_turned_off_figures_drawn_as_svg(monkeypatch):
    """The relay's figures.typst switch (AIConfig.typst): no Typst, even with its kind said."""
    monkeypatch.setattr(figures_typst, "available", lambda: True)
    family = lambda s: asyncio.run(figure_making._figure_family(s, "un triangle ABC", "geometry"))  # noqa: E731
    assert family(AIConfig(llm="gemini")) == "geometry"
    assert family(AIConfig(llm="gemini", typst=False)) == "other"


def test_a_figure_on_the_front_is_told_its_cards_answer(monkeypatch):
    """A figure goes on the front: drawn knowing the card's question and answer, so that it
    writes nothing giving the answer away, even where its description (shared by the cards
    of one chart: "each sector with its count") writes it. On the back: told nothing."""
    from notosaurus_core.models import Card

    told = {}

    async def drawn(s, text, description, family, light):
        told["text"] = text
        return llm.MadeFigure("<svg/>", "svg", family, False)

    monkeypatch.setattr("notosaurus_core.figure_making._drawn", drawn)
    description = "Diagramme circulaire : Bus 20, À pied 10, chaque secteur avec son effectif"
    for on_back in (False, True):
        card = Card(
            front="Combien d'élèves viennent à pied ?",
            back="10",
            figure=description,
            figure_kind="chart",
            picture_on_back=on_back,
        )
        asyncio.run(pictures.card_picture(AIConfig(llm="gemini"), card))
        assert ("Combien d'élèves viennent à pied ? → 10" in told["text"]) != on_back
        assert ("gives this answer away" in told["text"]) != on_back


def test_a_figure_on_a_texts_with_gaps_question_never_told_its_answers(monkeypatch):
    """A text with gaps: its answers are in its gaps, its back only an extra. Told as "question
    → back", the figure on its question was drawn knowing neither what to hide nor that the
    gaps' words are the answers. Told the text as its question shows it, each gap hidden (its
    hint kept), and that the words in its gaps are the answers: none of them in what the AI is
    told. On the back: told nothing."""
    from notosaurus_core.models import Card

    told = {}

    async def drawn(s, text, description, family, light):
        told["text"] = text
        return llm.MadeFigure("<svg/>", "svg", family, False)

    monkeypatch.setattr("notosaurus_core.figure_making._drawn", drawn)
    for on_back in (False, True):
        card = Card(
            front="La prise de la {{c1::Bastille}} a lieu en {{c2::1789::une année}}.",
            back="Le début de la Révolution",
            figure="Gravure : la foule devant la forteresse de la Bastille, 14 juillet 1789",
            figure_kind="other",
            picture_on_back=on_back,
        )
        asyncio.run(pictures.card_picture(AIConfig(llm="gemini"), card))
        question = told["text"].split("Figure to draw:")[1].split("\n\n", 1)[-1] if not on_back else ""
        assert ("La prise de la […] a lieu en [une année]." in told["text"]) != on_back
        assert ("words hidden in its gaps are the answers" in told["text"]) != on_back
        assert "{{c" not in told["text"] and "Révolution" not in told["text"]
        assert "Bastille" not in question and "1789" not in question


def test_figures_turned_off_refused():
    """The relay's figures.draw switch (AIConfig.figures): refused before any AI call."""
    with pytest.raises(AppError) as refused:
        asyncio.run(llm.made_figure(AIConfig(llm="gemini", figures=False), "un triangle ABC"))
    assert (refused.value.code, refused.value.params) == ("relay.feature_off", {"feature": "figures.draw"})


def test_a_figure_checked_when_asked(client, monkeypatch):
    """ "🔍 Check": what the AI sees wrong said, nothing changed; drawn again with the problem
    when the user says so, with the model's thinking."""
    lesson = client.post("/api/extract", data={"prompt": "géométrie"}).json()
    lesson = client.post(f"/api/lessons/{lesson['id']}/pictures", json={"draw": True}).json()["lesson"]
    card = lesson["cards"][0]
    url = f"/api/lessons/{lesson['id']}/cards/{card['id']}/picture"
    assert client.post(f"{url}/check").json() == {"ok": True, "problem": ""}  # the demo AI: right
    seen = []

    async def check(s, description, svg, edited=False):
        seen.append((description, svg[:4]))
        return "The angle is at B."

    monkeypatch.setattr(llm, "check_figure", check)
    assert client.post(f"{url}/check").json() == {"ok": False, "problem": "The angle is at B."}
    assert seen == [(card["figure"], "<svg")]
    asked = []
    real = llm.made_figure

    async def draw(s, description, step=None, kind="", problem="", careful=False, front="", *previous, **options):
        asked.append((problem, careful))
        return await real(s, description, step, kind, problem, careful, front, *previous, **options)

    monkeypatch.setattr(llm, "made_figure", draw)
    told = {False: [{"step": "drawing"}], True: [{"step": "redrawing", "problem": "The angle is at B."}]}
    for careful, steps in told.items():  # quickly, told the problem; then with the model's thinking
        body = {"problem": "The angle is at B.", "careful": careful}
        streamed = client.post(f"{url}/draw", json=body, headers={"Accept": "application/x-ndjson"})
        lines = [json.loads(line) for line in streamed.text.splitlines()]
        assert [line["step"] for line in lines if "step" in line] == steps
        assert asked[-1] == ("The angle is at B.", careful)
        assert lines[-1]["result"]["card"]["picture"].endswith(".svg")
    # A card without a figure: nothing to check
    other = client.post("/api/extract", data={"prompt": "FR → ES"}).json()
    assert client.post(f"/api/lessons/{other['id']}/cards/{other['cards'][0]['id']}/picture/check").status_code == 404


def typst_drawing(monkeypatch, bodies, kind="", problem="", careful=False):
    """draw_figure with a fake AI writing the Typst `bodies` in turn (then, asked for SVG,
    SQUARE), its `kind` given or not; the calls made, in order."""
    calls, written = [], iter(bodies)

    async def answer(s, images, text, schema, system=None, light=False, **options):
        calls.append({"schema": schema.__name__, "light": light, "text": text})
        if schema is typst_families.Kind:
            return schema(family="geometry")
        if schema is figures_typst.Figure:
            return schema(typst=next(written))
        return schema(svg=SQUARE)

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    description = "un triangle ABC, l'angle en A marqué"
    svg = asyncio.run(llm.draw_figure(AIConfig(llm="gemini"), description, kind=kind, problem=problem, careful=careful))
    return svg, calls


def test_a_figures_source_says_what_drew_it(monkeypatch):
    """Typst and its family's packages, with their versions (credited where the figure
    shows); an SVG figure, none; careful when drawn with the model's thinking."""
    from notosaurus_core.models import Card

    written = iter([TRIANGLE, TRIANGLE])

    async def answer(s, images, text, schema, system=None, light=False, **options):
        if schema is typst_families.Kind:  # drawn again for a problem: its family asked again, kept
            return schema(family="geometry")
        return schema(typst=next(written)) if schema is figures_typst.Figure else schema(svg=SQUARE)

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    card = Card(front="Ce triangle ?", back="rectangle", figure="un triangle", figure_kind="geometry")
    made = asyncio.run(pictures.card_picture(AIConfig(llm="gemini"), card))
    origin = made.card.picture_source
    assert (origin.engine, origin.careful) == ("typst", False)
    assert origin.made_with[0].startswith("Typst ") and origin.made_with[1] == "ctz-euclide 0.3.0"
    made = asyncio.run(pictures.card_picture(AIConfig(llm="gemini"), card, problem="x", careful=True))
    assert made.card.picture_source.careful
    svg = asyncio.run(pictures.card_picture(AIConfig(llm="gemini"), card.model_copy(update={"figure_kind": "other"})))
    assert (svg.card.picture_source.engine, svg.card.picture_source.made_with) == ("svg", [])


def test_typst_asked_again_with_its_error_then_used(monkeypatch):
    svg, calls = typst_drawing(monkeypatch, ["#ctz-canvas({ ctz-init(", TRIANGLE])
    assert "<use" in svg  # Typst's, its letter
    assert [c["schema"] for c in calls] == ["Kind", "Figure", "Figure"]
    assert "Typst said:" in calls[2]["text"] and "ctz-init(" in calls[2]["text"]
    # Refused twice (a file's import, then unclosed): the SVG drawing, as before
    svg, calls = typst_drawing(monkeypatch, ['#import "other.typ"', "#ctz-canvas({"])
    assert ">A<" in svg and [c["schema"] for c in calls] == ["Kind", "Figure", "Figure", "Drawing"]
    assert "no import" in calls[2]["text"]


def test_the_typst_refused_kept_for_who_asks(monkeypatch):
    """A figure drawn as SVG (Typst refused twice) said nothing of why: the figure bench saw a
    secant's curve drawn wrong as SVG, its Typst gone. Each refused Typst, with what Typst
    said, kept for whoever sets `refusals` (the bench); nobody setting it, nothing kept."""
    from notosaurus_core import figure_making

    kept: list[dict] = []
    token = figure_making.refusals.set(kept)
    try:
        typst_drawing(monkeypatch, ['#import "other.typ"', "#ctz-canvas({"])
    finally:
        figure_making.refusals.reset(token)
    assert [k["typst"] for k in kept] == ['#import "other.typ"', "#ctz-canvas({"]
    assert "no import" in kept[0]["said"] and kept[1]["said"] and kept[0]["family"] == "geometry"
    typst_drawing(monkeypatch, ['#import "other.typ"', "#ctz-canvas({"])
    assert figure_making.refusals.get() is None


def test_a_drawing_too_large_said_so_to_the_ai():
    """Typst's drawing refused for its size was told to the AI as "its SVG was unusable": it
    wrote the same again, then the figure went to SVG. Its size and what makes one so large
    are said."""
    from notosaurus_core import figure_making

    with pytest.raises(figures.FigureError) as e:
        figures.clean("<svg>" + " " * figures.MAX_SIZE + "</svg>")
    said = figure_making._unusable_svg(e.value)
    assert str(figures.MAX_SIZE + 11) in said and "marks" in said
    assert figure_making._unusable_svg(figures.FigureError("figure.invalid")) == "its SVG was unusable"


def test_typst_drawing_nothing_asked_again_then_drawn_as_svg(monkeypatch):
    """An empty answer (a map of what its atlas lacks: the AI leaves it all out) compiles
    to a blank page: refused, asked again, then drawn as SVG, never a blank card."""
    for blank in ("", "#diagram()", "#ctz-canvas({ ctz-init() })"):
        with pytest.raises(figures_typst.Unusable, match="nothing"):
            figures_typst.compile_svg("diagram" if "diagram" in blank else "geometry", blank)
    svg, calls = typst_drawing(monkeypatch, ["", ""])
    assert ">A<" in svg and [c["schema"] for c in calls] == ["Kind", "Figure", "Figure", "Drawing"]
    assert "draws nothing" in calls[2]["text"]


def test_a_figures_kind_given_is_not_asked_again(monkeypatch):
    """Its kind said with its description (Card.figure_kind): one call fewer. Not one of
    the families (an old or a wrong one): asked."""
    _, calls = typst_drawing(monkeypatch, [TRIANGLE], kind="geometry")
    assert [c["schema"] for c in calls] == ["Figure"]
    _, calls = typst_drawing(monkeypatch, [TRIANGLE], kind="a map")
    assert [c["schema"] for c in calls] == ["Kind", "Figure"]


def test_a_typst_figure_found_wrong_drawn_again_with_thinking(monkeypatch):
    _, calls = typst_drawing(monkeypatch, [TRIANGLE], problem="The angle is at B.", careful=True)
    assert [(c["schema"], c["light"]) for c in calls] == [("Kind", True), ("Figure", False)]
    assert "The angle is at B." in calls[-1]["text"]


def test_a_figure_of_no_family_drawn_as_svg(monkeypatch):
    calls = []

    async def answer(s, images, text, schema, system=None, light=False, **options):
        calls.append(schema.__name__)
        if schema is typst_families.Kind:
            return schema(family="other")
        return schema(svg=SQUARE)

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    svg = asyncio.run(llm.draw_figure(AIConfig(llm="gemini"), "un tableau de valeurs"))
    assert ">A<" in svg and calls == ["Kind", "Drawing"]


TUBES = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200" width="400" height="200">
<rect x="70" y="60" width="20" height="100" fill="none" stroke="black"/>
<rect x="190" y="60" width="20" height="100" fill="none" stroke="black"/>
<rect x="310" y="60" width="20" height="100" fill="none" stroke="black"/>
<text x="80" y="40" font-size="14" text-anchor="middle">Cu²⁺ + soude</text>
<text x="200" y="40" font-size="14" text-anchor="middle">Fe²⁺ + soude</text>
<text x="{x}" y="40" font-size="14" text-anchor="middle">Cl⁻ + nitrate d'argent</text>
</svg>"""
SCALE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 60" width="300" height="60">
<line x1="10" y1="20" x2="290" y2="20" stroke="black"/>
"""
SCALE += "".join(f'<text x="{20 + 18 * n}" y="40" font-size="12" text-anchor="middle">{n}</text>' for n in range(15))
SCALE += "</svg>"


def test_labels_written_on_one_another_found():
    """The tubes' labels centred 120 px apart, one 150 px wide: on « Fe²⁺ + soude » (« soudeCl⁻ »),
    or so close beside it that they read as one phrase; 160 px apart, clear. A scale's numbers
    close together, or a word's letters coloured one by one, never phrases: not found."""
    from notosaurus_core import figures

    pair = [("Fe²⁺ + soude", "Cl⁻ + nitrate d'argent")]
    assert figures.touching_labels(TUBES.format(x=310)) == pair  # on it
    assert figures.touching_labels(TUBES.format(x=325)) == pair  # a space's width apart
    assert figures.touching_labels(TUBES.format(x=360)) == []
    assert figures.touching_labels(SCALE) == []


def test_a_figures_labels_on_one_another_drawn_again_told_which(monkeypatch):
    """SVG with labels touching: drawn once again, told which, the new one kept when fewer
    touch and none is left out; else the first."""

    def drawn(second):
        calls = []

        async def answer(s, images, text, schema, system=None, light=False, **options):
            calls.append(text)
            return schema(svg=TUBES.format(x=310) if len(calls) == 1 else second)

        monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
        monkeypatch.setattr(figures_typst, "available", lambda: False)
        svg = asyncio.run(llm.draw_figure(AIConfig(llm="gemini"), "trois tubes à essais"))
        return svg, calls

    svg, calls = drawn(TUBES.format(x=360))
    assert len(calls) == 2 and "« Fe²⁺ + soude » (drawn from x = " in calls[1]
    assert re.search(r"« Cl⁻ \+ nitrate d'argent » \(drawn from x = 2\d\d to x = 3\d\d, 1\d\d wide\)", calls[1])
    assert 'x="360"' in svg
    svg, calls = drawn(TUBES.format(x=312))  # no better: the first kept
    assert len(calls) == 2 and 'x="310"' in svg
    # A label left out (the tubes' reagents dropped to make room): the first kept
    svg, calls = drawn(TUBES.format(x=360).replace("Cu²⁺ + soude", ""))
    assert len(calls) == 2 and 'x="310"' in svg
    svg, calls = drawing_with(monkeypatch)  # nothing touching: one call
    assert len(calls) == 1


CELL = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="white"/>
<ellipse cx="200" cy="150" rx="150" ry="110" fill="#ffdde8" stroke="black" stroke-width="2"/>
<circle cx="210" cy="140" r="40" fill="#ccccee" stroke="black"/>
<ellipse cx="120" cy="190" rx="25" ry="12" fill="#ffcc99" stroke="black"/></svg>"""
# a near point under a far one on the same side: their leaders would cross in the points' order
CELL_NAMES = [
    ("Membrane plasmique", 340, 110),
    ("Mitochondrie", 120, 190),
    ("Réticulum endoplasmique rugueux", 260, 100),
    ("Paroi", 322, 215),  # on the cell's outline
    ("Noyau", 210, 222),
    ("Vacuole", 300, 230),
    ("Plaste", 250, 240),
]


def _placed(svg):
    """The labels set (their texts' boxes) and their leaders, read back from the SVG."""
    from xml.etree import ElementTree

    root = ElementTree.fromstring(svg)
    ns = "{http://www.w3.org/2000/svg}"
    texts = [t for t in root.iter(f"{ns}text")]
    lines = [tuple(float(line.get(k)) for k in ("x1", "y1", "x2", "y2")) for line in root.iter(f"{ns}line")]
    boxes = []
    for t in texts:
        x, y, w = float(t.get("x")), float(t.get("y")), figure_labels._measure(t.text)
        x0 = x - w if t.get("text-anchor") == "end" else x
        boxes.append((x0, y - figure_labels.LABEL_SIZE, x0 + w, y + 3))
    return boxes, lines


def test_a_schemes_labels_set_in_columns_beside_it():
    """A cell drawn by the AI, its names written by eye on its membrane ("Noyau" across it,
    2 drawings in 3): the AI gives each name's point, the names are set in columns outside the
    drawing, none on another, their leaders never crossing, each ending at its point."""
    from notosaurus_core import figures

    names = [figure_labels.Label(text=t, x=x, y=y) for t, x, y in CELL_NAMES]
    svg = figure_labels.labelled(figures.clean(CELL), names)
    boxes, lines = _placed(svg)
    assert len(lines) == len(names)
    for x0, _, x1, _ in boxes:  # beside the cell (its ink from x = 50 to 350)
        assert x1 < 50 or x0 > 350, (x0, x1)
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (a, b)
    for i, (ax1, ay1, ax2, ay2) in enumerate(lines):
        for bx1, by1, bx2, by2 in lines[i + 1 :]:
            assert not figure_labels._cross((ax1, ay1), (ax2, ay2), (bx1, by1), (bx2, by2))
    assert sorted((x2, y2) for _, _, x2, y2 in lines) == sorted((float(x), float(y)) for _, x, y in CELL_NAMES)
    assert ">Réticulum<" in svg or ">Réticulum endoplasmique<" in svg  # a long name on two lines
    assert "rugueux</text>" in svg and "Réticulum endoplasmique rugueux" not in svg
    assert figures.touching_labels(svg) == []  # nothing for #590's check to draw again


def test_a_drawing_without_labels_unchanged_a_label_outside_it_refused():
    from notosaurus_core import figures

    svg = figures.clean(CELL)
    assert figure_labels.labelled(svg, []) == svg
    with pytest.raises(figure_labels.LabelError, match="« Noyau » names the point"):
        figure_labels.labelled(svg, [figure_labels.Label(text="Noyau", x=520, y=140)])
    clamped = figure_labels.labelled(svg, [figure_labels.Label(text="Noyau", x=520, y=140)], clamp=True)
    assert _placed(clamped)[1][0][2:] == (400.0, 140.0)


def test_a_labels_point_outside_asked_again_then_brought_to_the_edge(monkeypatch):
    """A label's point outside the drawing: the AI asked again, told which; still so, the point
    brought to the drawing's edge, the label kept."""
    calls = []

    async def answer(s, images, text, schema, system=None, light=False, **options):
        calls.append(text)
        if schema is typst_families.Kind:
            return schema(family="other")
        return schema(svg=CELL, labels=[{"text": "Noyau", "x": 520, "y": 140}])

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    svg = asyncio.run(llm.draw_figure(AIConfig(llm="gemini"), "une cellule et son noyau"))
    assert "« Noyau » names the point (520, 140)" in calls[-1] and ">Noyau<" in svg


def test_the_ais_svg_drawing_kept_for_who_asks(monkeypatch):
    """A change to how labels are placed was judged on new drawings only, the AI drawing each
    its own way: the AI's SVG drawing, its labels and their points, kept for whoever sets
    `answers` (the bench, to label the same drawings again), with what the app made of it."""

    async def answer(s, images, text, schema, system=None, light=False, **options):
        if schema is typst_families.Kind:
            return schema(family="other")
        return schema(svg=CELL, labels=[{"text": "Noyau", "x": 210, "y": 222}])

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    kept: list[dict] = []
    token = figure_svg.answers.set(kept)
    try:
        svg = asyncio.run(llm.draw_figure(AIConfig(llm="gemini"), "une cellule et son noyau"))
    finally:
        figure_svg.answers.reset(token)
    assert [k["drawing"]["labels"] for k in kept] == [[{"text": "Noyau", "x": 210, "y": 222}]]
    assert kept[0]["drawing"]["svg"] == CELL and kept[0]["svg"] == svg and kept[0]["clamp"] is False
    asyncio.run(llm.draw_figure(AIConfig(llm="gemini"), "une cellule et son noyau"))
    assert figure_svg.answers.get() is None


def test_a_name_for_several_parts_a_line_to_each():
    """A gene's place on both chromosomes of a pair, one name: given at each point, a line to
    each (a single point between them named nothing, 3 drawings in 3), written once on each
    side at most, its lines crossing neither the other chromosome nor one another."""
    from notosaurus_core import figures

    pair = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="white"/>'
        '<rect x="140" y="40" width="30" height="220" rx="12" fill="#dde" stroke="black"/>'
        '<rect x="230" y="40" width="30" height="220" rx="12" fill="#dde" stroke="black"/></svg>'
    )
    gene = "gène du groupe sanguin"
    svg = figure_labels.labelled(
        figures.clean(pair),
        [
            figure_labels.Label(text="allèle A", x=155, y=90),
            figure_labels.Label(text=gene, x=155, y=95),
            figure_labels.Label(text=gene, x=245, y=95),
            figure_labels.Label(text="allèle O", x=245, y=90),
        ],
    )
    _, lines = _placed(svg)
    assert 1 <= svg.count(">gène du groupe<") + svg.count(f">{gene}<") <= 2
    assert len(lines) == 4 and {(x2, y2) for _, _, x2, y2 in lines} >= {(155.0, 95.0), (245.0, 95.0)}
    for i, (ax1, ay1, ax2, ay2) in enumerate(lines):
        for bx1, by1, bx2, by2 in lines[i + 1 :]:
            assert not figure_labels._cross((ax1, ay1), (ax2, ay2), (bx1, by1), (bx2, by2))
        other = (140, 40, 170, 260) if ax2 > 200 else (230, 40, 260, 260)  # the other chromosome
        assert not figure_labels._through((ax1, ay1), (ax2, ay2), other)


# steps side by side, each a cell with its microbe, an arrow between them: each step's name
STEPS = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="white"/>'
    + "".join(
        f'<circle cx="{cx}" cy="150" r="32" fill="#e8f1f8" stroke="black" stroke-width="2"/>'
        f'<circle cx="{cx + 10}" cy="{140 - 30 + 10 * n}" r="7" fill="#e06666" stroke="black"/>'
        for n, cx in enumerate((50, 150, 250, 350))
    )
    + "".join(f'<path d="M {x} 150 h 26" stroke="black" stroke-width="2"/>' for x in (87, 187, 287))
    + "</svg>"
)
STEP_NAMES = [("reconnaissance", 60, 110), ("adhésion", 160, 125), ("ingestion", 260, 135), ("digestion", 360, 150)]


def test_steps_side_by_side_named_under_or_over_each():
    """Four steps side by side, a name for each: set in columns beside the row, their leaders
    ran across the other steps, and which name went to which step was lost (phagocytosis,
    2 drawings in 3). The layouts are tried (two columns, one, a row under or over the drawing)
    and the one whose leaders cross the fewest lines kept: here a row, each name over or under
    its step, no leader across another step."""
    from notosaurus_core import figures

    names = [figure_labels.Label(text=t, x=x, y=y) for t, x, y in STEP_NAMES]
    svg = figure_labels.labelled(figures.clean(STEPS), names)
    boxes, lines = _placed(svg)
    assert len(lines) == 4
    for (x0, y0, x1, y1), (_, px, _) in zip(boxes, STEP_NAMES, strict=True):
        assert y1 < 118 or y0 > 182, (x0, y0)  # over or under the steps, not beside them
        assert x0 - 20 < px < x1 + 20, (x0, x1, px)  # over or under its own step
    for i, (ax1, ay1, ax2, ay2) in enumerate(lines):
        for bx1, by1, bx2, by2 in lines[i + 1 :]:
            assert not figure_labels._cross((ax1, ay1), (ax2, ay2), (bx1, by1), (bx2, by2))


# a flower cut lengthwise: its two petals, one on each side of its pistil
FLOWER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="white"/>'
    '<ellipse cx="110" cy="130" rx="30" ry="80" fill="#f8c8c8" stroke="black" transform="rotate(-25 110 130)"/>'
    '<ellipse cx="290" cy="130" rx="30" ry="80" fill="#f8c8c8" stroke="black" transform="rotate(25 290 130)"/>'
    '<rect x="185" y="60" width="30" height="170" rx="12" fill="#cfe8c8" stroke="black"/>'
    '<ellipse cx="200" cy="240" rx="70" ry="22" fill="#8bbf6a" stroke="black"/></svg>'
)


def test_a_name_on_both_sides_written_on_each():
    """« pétales » named both petals, one on each side of the flower: set in one column, one of
    its lines crossed the whole flower (2 drawings in 3). A name whose points lie on both sides
    is written in both columns, a line to its side's petal from each."""
    from notosaurus_core import figures

    names = [
        figure_labels.Label(text="pétales", x=100, y=110),
        figure_labels.Label(text="pétales", x=300, y=110),
        figure_labels.Label(text="pistil", x=200, y=140),
        figure_labels.Label(text="sépales", x=200, y=245),
    ]
    svg = figure_labels.labelled(figures.clean(FLOWER), names)
    _, lines = _placed(svg)
    assert svg.count(">pétales<") == 2
    for x1, _, x2, _ in lines:  # no line across the pistil to the other side
        assert not (min(x1, x2) < 185 and max(x1, x2) > 215) or 185 <= x2 <= 215, (x1, x2)


FUNNEL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="white"/>'
    '<polygon points="100,60 220,60 160,160" fill="none" stroke="black" stroke-width="3"/></svg>'
)


def test_a_point_beside_its_part_brought_onto_it():
    """The AI's point for « entonnoir » just beside the funnel's edge, on the white ground
    (2 drawings in 3): its line ended in the void. Brought onto the drawing; a point farther
    from any line (a region drawn white) kept."""
    from notosaurus_core import figures

    svg = figure_labels.labelled(figures.clean(FUNNEL), [figure_labels.Label(text="entonnoir", x=200, y=110)])
    (_, _, x2, y2), *_ = _placed(svg)[1]
    assert abs(x2 - 192) < 4 and abs(y2 - 105) < 6, (x2, y2)  # on the funnel's right edge
    kept = figure_labels.labelled(figures.clean(FUNNEL), [figure_labels.Label(text="air", x=300, y=250)])
    assert _placed(kept)[1][0][2:] == (300.0, 250.0)


# an antibody's arm drawn rotated: the AI gives its points as if it were not (45 units off it)
ARM = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="white"/>
<g transform="rotate(35, 200, 200)">
<rect x="194" y="60" width="12" height="140" fill="#4A90E2" stroke="black"/></g></svg>"""


def test_a_point_off_a_rotated_part_brought_onto_it():
    """« chaîne légère » named a point 25 to 47 units beside the antibody's arm, on the open
    ground (the arm drawn rotated, the point given as if it were not): 3 drawings in 3, its line
    ended in the void. A point on the open ground this near a line brought onto it; one far from
    any (the air around a funnel) kept."""
    from notosaurus_core import figures

    svg = figure_labels.labelled(figures.clean(ARM), [figure_labels.Label(text="chaîne légère", x=300, y=150)])
    (_, _, x2, y2), *_ = _placed(svg)[1]
    image = figure_labels._drawn_image(figures.clean(ARM))
    k = image.width / 400
    assert image.getpixel((round(x2 * k), round(y2 * k))) < 248, (x2, y2)  # on the arm
    kept = figure_labels.labelled(figures.clean(FUNNEL), [figure_labels.Label(text="air", x=300, y=250)])
    assert _placed(kept)[1][0][2:] == (300.0, 250.0)


# two membranes face to face, open at both ends: the synaptic cleft between them
CLEFT = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="white"/>'
    '<rect x="100" y="90" width="200" height="20" fill="#f4c27a" stroke="black"/>'
    '<rect x="100" y="150" width="200" height="20" fill="#9ccbe8" stroke="black"/></svg>'
)


def test_a_point_between_two_shapes_kept_in_the_gap():
    """« fente synaptique » named the gap between two membranes, open at its ends (reached
    from the frame through white, as the open ground is): lines on both sides of it, it is a
    region, kept there, never pulled onto a membrane as a point beside a part is."""
    from notosaurus_core import figures

    svg = figure_labels.labelled(figures.clean(CLEFT), [figure_labels.Label(text="fente synaptique", x=200, y=130)])
    assert _placed(svg)[1][0][2:] == (200.0, 130.0)


# a cell drawn white, its outline closing it in
WHITE_CELL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="white"/>'
    '<circle cx="200" cy="150" r="80" fill="white" stroke="black" stroke-width="2"/></svg>'
)


def test_a_point_in_a_region_closed_in_kept():
    """« cytoplasme » named a point inside the cell, 40 units from its outline, the cell drawn
    white: closed in by lines (the frame's white never reaches it), a region kept, never
    pulled onto the outline as a point on the open ground this near a line is."""
    from notosaurus_core import figures

    svg = figure_labels.labelled(figures.clean(WHITE_CELL), [figure_labels.Label(text="cytoplasme", x=200, y=110)])
    assert _placed(svg)[1][0][2:] == (200.0, 110.0)


# a cell cut by its nuclear envelope, drawn from the frame's top to its bottom, a pore in it
# that the messenger RNA goes through: the nucleus left of it, the cytoplasm right of it
ENVELOPE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="white"/>'
    '<path d="M 160 0 L 160 125 M 160 155 L 160 300" stroke="#4a6fa5" stroke-width="6" fill="none"/>'
    '<path d="M 60 60 Q 80 45 100 60 T 140 60" stroke="#2b5c8f" stroke-width="3" fill="none"/>'
    '<path d="M 70 140 L 300 140" stroke="#c53030" stroke-width="3" fill="none"/>'
    '<ellipse cx="290" cy="150" rx="20" ry="12" fill="#e9a94b" stroke="black"/>'
    '<path d="M 260 100 Q 270 80 280 90 T 300 70" stroke="#2f9e44" stroke-width="4" fill="none"/></svg>'
)


def test_a_point_in_a_region_closed_against_the_frame_kept():
    """« noyau » named a point in the nucleus, left of the DNA, the nuclear envelope drawn from
    the frame's top to its bottom (a pore in it, the RNA through it): reached from the frame
    through white, the nucleus was taken for the open ground and its point pulled onto the DNA
    (2 drawings in 3), « cytoplasme » onto the protein. The frame's edge counts as a line, a
    pore's gap as closed: both are regions, their points kept; a point beside the DNA still
    brought onto it."""
    from notosaurus_core import figures

    names = [
        figure_labels.Label(text="noyau", x=40, y=30),  # outside the ink's extent, 30 units from the DNA
        figure_labels.Label(text="cytoplasme", x=340, y=40),  # 35 units from the protein
        figure_labels.Label(text="ADN", x=100, y=70),  # 10 units below the DNA
    ]
    lines = _placed(figure_labels.labelled(figures.clean(ENVELOPE), names))[1]
    ends = {(x2, y2) for _, _, x2, y2 in lines}
    assert (40.0, 30.0) in ends and (340.0, 40.0) in ends, ends
    assert (100.0, 70.0) not in ends  # on the DNA


def test_a_column_beyond_a_point_past_the_drawing():
    """A region's point past the drawing's ink (the cytoplasm, white, right of the shapes): the
    column set beyond it, its line never drawn back across its name."""
    from notosaurus_core import figures

    svg = figure_labels.labelled(figures.clean(FUNNEL), [figure_labels.Label(text="cytoplasme", x=330, y=110)])
    boxes, ((x1, _, x2, _),) = _placed(svg)
    assert boxes[0][0] > 330 and x1 > x2


def test_a_diagram_too_small_to_read_drawn_again_the_more_readable_kept(monkeypatch):
    """A diagram too small to read on a card (figures_typst.TooSmall): drawn again, told its
    text's size; still too small, the more readable of the two kept, never one drawn as SVG
    instead (its texts a guess, its arrows placed by eye)."""

    def row(n: int) -> str:
        step = 'node(({i}, 0), [Une étape numéro {i} du long processus]), edge("-|>", [vers la suivante])'
        return "#diagram(" + ", ".join(step.format(i=i) for i in range(n)) + f", node(({n}, 0), [Fin]))"

    svg, calls = typst_drawing(monkeypatch, [row(7), row(5)], kind="diagram")
    assert [c["schema"] for c in calls] == ["Figure", "Figure"]
    assert "px high" in calls[1]["text"] and "#scheme" in calls[1]["text"]
    assert "<use" in svg  # Typst's
    width = lambda svg: float(re.search(r'viewBox="[-\d.]+ [-\d.]+ ([\d.]+)', svg).group(1))  # noqa: E731
    assert width(svg) == pytest.approx(width(_compiled_anyway(row(5))), rel=0.01)


def _compiled_anyway(body: str) -> str:
    try:
        return figures_typst.compile_svg("diagram", body)
    except figures_typst.TooSmall as e:
        return e.svg


CIRCUIT = rule_example("circuit")


def panels_drawing(monkeypatch, split):
    """A figure in panels drawn by a fake AI: its kind "panels", split as `split` says (a list
    of (family, description), or an unusable answer), a circuit's Typst and a triangle's; the
    figure made and the calls, in order."""
    calls = []

    async def answer(s, images, text, schema, system=None, light=False, **options):
        calls.append((schema.__name__, text))
        if schema is typst_families.Kind:
            return schema(family="panels")
        if schema is typst_families.Panels:
            if split is None:
                raise llm.ExtractionError("llm.invalid_answer")
            return schema(panels=[typst_families.Panel(family=f, description=d) for f, d in split])
        if schema is figures_typst.Figure:
            return schema(typst=CIRCUIT if "circuit" in text else TRIANGLE)
        return schema(svg=SQUARE)

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    description = "un circuit RC et, à côté, un triangle"
    made = asyncio.run(llm.made_figure(AIConfig(llm="gemini"), description))
    return made, calls


def test_a_figure_of_two_kinds_drawn_in_panels(monkeypatch):
    """A capacitor's charge: its circuit and the curve of its voltage, two kinds in one figure,
    drawn in one family (the curve placed by eye in the circuit's, or left out: 1/3). Split
    into its panels, each drawn by its own kind, set side by side; credited to each one's
    packages."""
    split = [("circuit", "le circuit RC"), ("geometry", "un triangle ABC")]
    made, calls = panels_drawing(monkeypatch, split)
    assert [c[0] for c in calls[:2]] == ["Kind", "Panels"]
    assert sorted(c[1].split(": ", 1)[1] for c in calls[2:]) == ["le circuit RC", "un triangle ABC"]
    assert (made.family, made.engine) == ("panels", "typst")
    assert [p.family for p in made.panels] == ["circuit", "geometry"]
    width, height = (float(v) for v in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', made.svg).groups())
    assert width > 1.5 * height  # side by side
    credited = llm.figure_credits(made)
    assert any(c.startswith("ohmage ") for c in credited) and any(c.startswith("ctz-euclide ") for c in credited)


def test_a_figure_not_split_drawn_as_one(monkeypatch):
    """Its panels unusable, or one only: the figure drawn as one, in SVG."""
    for split in (None, [("circuit", "le circuit RC")]):
        made, calls = panels_drawing(monkeypatch, split)
        assert (made.family, made.engine, made.panels) == ("other", "svg", ())
        assert [c[0] for c in calls] == ["Kind", "Panels", "Drawing"]


def test_panels_keep_their_own_ids():
    """Two drawings set side by side: an id they share (Typst names its glyphs alike) kept apart,
    each reference following its own; each panel as tall as the tallest."""
    drawn = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 {}">'
        '<defs><path id="g" d="M0 0h{}"/></defs><use href="#g"/></svg>'
    )
    both = figures.side_by_side([drawn.format(50, 1), drawn.format(100, 2)])
    assert sorted(re.findall(r'\bid="([^"]+)"', both)) == ["p0-g", "p1-g"]
    assert sorted(re.findall(r'href="#([^"]+)"', both)) == ["p0-g", "p1-g"]
    assert 'viewBox="0 0 308 100"' in both  # 100 × 2 (as tall as the other), a gap of 8, then 100


def test_figures_in_panels_are_a_kind():
    """The kinds say when a figure goes in panels (things of different kinds together), and a
    panel is never in panels itself."""
    kinds = dict(re.findall(r'"(\w+)": (.*?)(?=; "\w+": |$)', typst_families.KINDS))
    assert "panels" in kinds and "panels" in typst_families.FigureKind.__args__
    with pytest.raises(ValueError):
        typst_families.Panel(family="panels", description="x")  # type: ignore[arg-type]


TINY = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} 300"><rect width="{w}" height="300" fill="white"/>
<rect x="20" y="100" width="200" height="80" fill="#ccddee" stroke="black"/>
<text x="30" y="150" font-size="16">Rein</text><text x="260" y="150" font-size="16">Vessie</text></svg>"""


def test_an_svg_figure_too_small_to_read_drawn_again_the_more_readable_kept(monkeypatch):
    """The AI's SVG whose text, fitted to a phone's card, is too small to read (a viewBox 1,600
    wide, its text 16: 3.2 px): drawn once again, told its size and the font-size to write; the
    more readable of the two kept, none of its labels left out; readable: one call."""

    def drawn(*svgs):
        calls, answers = [], iter(svgs)

        async def answer(s, images, text, schema, system=None, light=False, **options):
            calls.append(text)
            return schema(svg=next(answers))

        monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
        monkeypatch.setattr(figures_typst, "available", lambda: False)
        return asyncio.run(llm.draw_figure(AIConfig(llm="gemini"), "un rein et la vessie")), calls

    svg, calls = drawn(TINY.format(w=1600), TINY.format(w=400))
    assert len(calls) == 2 and "3.2 px high, 7 at least" in calls[1] and "viewBox is 1600 wide" in calls[1]
    assert 'viewBox="0 0 400 300"' in svg
    svg, calls = drawn(TINY.format(w=1600), TINY.format(w=2400))  # worse: the first kept
    assert len(calls) == 2 and 'viewBox="0 0 1600 300"' in svg
    svg, calls = drawn(TINY.format(w=1600), TINY.format(w=400).replace("Vessie", ""))  # a label dropped
    assert len(calls) == 2 and 'viewBox="0 0 1600 300"' in svg
    svg, calls = drawn(TINY.format(w=400))
    assert len(calls) == 1


def test_any_familys_figure_too_small_drawn_again_the_more_readable_kept(monkeypatch):
    """Not a diagram only: a geometry figure too small to read on a card, drawn again, told
    its text's size; still too small, the more readable of the two kept."""
    wide = '#block(width: {}pt)[#text("Mi 12")]'
    svg, calls = typst_drawing(monkeypatch, [wide.format(900), wide.format(600)], kind="geometry")
    assert [c["schema"] for c in calls] == ["Figure", "Figure"]
    assert "px high, 7 at least" in calls[1]["text"] and "#scheme" not in calls[1]["text"]
    assert 'viewBox="0 0 612' in svg


def _too_small_map(countries: str) -> str:
    return f"#map(countries: ({countries}), insets: false, labels: (countries: true))\n#block(width: 1500pt)[]"


def test_a_map_kept_too_small_is_finished_as_any_map(monkeypatch):
    """A map still too small after being drawn again, kept: its SVG was Typst's raw one, its
    outlines unrounded (twice too heavy for a card: refused by the cleaning, the figure lost).
    Kept finished as any map is, rounded, within a figure's size; one too heavy even so drawn
    as SVG, never an error."""
    body = _too_small_map('"Amérique latine", "Canada"')
    svg, calls = typst_drawing(monkeypatch, [body, body], kind="map")
    assert [c["schema"] for c in calls] == ["Figure", "Figure"]
    assert "<use" in svg and len(svg) < figures.MAX_SIZE
    assert not re.search(r' d="[^"]*\d\.\d\d', svg)
    heavy = _too_small_map('"Europe de l\'Ouest", "Afrique subsaharienne"')
    monkeypatch.setattr(figures, "MAX_SIZE", 100_000)  # (a map of its weight: too heavy, whatever the atlas)
    svg, calls = typst_drawing(monkeypatch, [heavy, heavy], kind="map")
    assert [c["schema"] for c in calls][-1] == "Drawing" and "<use" not in svg


# a chloroplast, what enters it and what leaves it: arrows whose words the AI wrote by eye
CHLOROPLAST = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="white"/>'
    '<ellipse cx="200" cy="150" rx="80" ry="55" fill="#d4edda" stroke="#28a745" stroke-width="2"/></svg>'
)
FLOWS = [
    {"text": "Dioxyde de carbone", "x1": 60, "y1": 120, "x2": 128, "y2": 138},
    {"text": "Eau", "x1": 60, "y1": 180, "x2": 128, "y2": 162},
    {"text": "Glucose", "x1": 272, "y1": 138, "x2": 340, "y2": 120},
    {"text": "Lumière", "x1": 150, "y1": 20, "x2": 170, "y2": 92, "color": "#e67e22"},
]


def test_an_arrows_word_set_beside_it_clear_of_the_drawing():
    """« Dioxyde de carbone », written by the AI on its arrow, lay across the chloroplast's
    outline (3 drawings in 3). The AI gives the arrow and its word; the app draws the arrow and
    sets the word beside it where no ink lies: no word on the drawing, on an arrow or on
    another word, each near its arrow."""
    from xml.etree import ElementTree

    from notosaurus_core import figures

    arrows = [figure_labels.Arrow(**a) for a in FLOWS]
    svg = figure_labels.arrowed(figures.clean(CHLOROPLAST), arrows)
    root = ElementTree.fromstring(svg)
    ns = "{http://www.w3.org/2000/svg}"
    assert len(list(root.iter(f"{ns}polygon"))) == 4  # each arrow's head
    assert 'stroke="#e67e22"' in svg  # the colour given
    texts = list(root.iter(f"{ns}text"))
    rows = [t.text for t in texts]
    assert "Eau" in rows and "Glucose" in rows and "Lumière" in rows and "Dioxyde de" in rows
    without_words = figure_labels._drawn_image(re.sub(r"<text.*?</text>", "", svg))
    k = without_words.width / 400
    boxes = []
    for t in texts:
        x, y, w = float(t.get("x")), float(t.get("y")), figure_labels._measure(t.text or "")
        box = (x - w / 2, y - figure_labels.LABEL_SIZE * 0.75, x + w / 2, y + 2)
        crop = without_words.crop(tuple(round(v * k) for v in box))
        assert crop.getextrema()[0] >= 248, (t.text, box)  # no ink under it
        boxes.append(box)
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (a, b)
    for a in arrows:  # its word within reach of its arrow
        t = next(t for t in texts if a.text.startswith(t.text or "-"))
        mx, my = (a.x1 + a.x2) / 2, (a.y1 + a.y2) / 2
        assert math.hypot(float(t.get("x")) - mx, float(t.get("y")) - my) < 90, a.text


def test_a_drawing_without_arrows_unchanged():
    from notosaurus_core import figures

    svg = figures.clean(CHLOROPLAST)
    assert figure_labels.arrowed(svg, []) == svg
    assert figure_labels.Drawing(svg=CHLOROPLAST).arrows == []


# a chloroplast fed from all four sides: its labels' columns far off, a row over it the shortest
FED = [
    {"text": "Eau", "x1": 10, "y1": 150, "x2": 118, "y2": 150},
    {"text": "Glucose", "x1": 282, "y1": 150, "x2": 390, "y2": 150},
    {"text": "Dioxygène", "x1": 200, "y1": 205, "x2": 200, "y2": 290},
]
_LEADER = re.compile(r'<line x1="([-\d.]+)" y1="([-\d.]+)" x2="([-\d.]+)" y2="([-\d.]+)" stroke="#333333"')


@pytest.mark.parametrize(("start", "point"), [((230, 10), (210, 135)), ((150, 10), (190, 120))])
def test_a_labels_line_clear_of_the_arrows_and_their_words(start, point):
    """« Chloroplaste »'s line ran through « Lumière » and along the light's arrow (the labels
    laid out as if the arrows' words weren't there): the arrows and their words, set first, are
    kept clear of: no leader through a word, none along an arrow."""
    light = {"text": "Lumière", "x1": start[0], "y1": start[1], "x2": 200, "y2": 95}
    drawing = figure_labels.Drawing(
        svg=CHLOROPLAST, labels=[{"text": "chloroplaste", "x": point[0], "y": point[1]}], arrows=[light, *FED]
    )
    svg = figure_svg._labelled(drawing)
    _, marks = figure_labels.arrows_set(figures.clean(CHLOROPLAST), drawing.arrows, [point])
    leaders = [tuple(map(float, m.groups())) for m in _LEADER.finditer(svg)]
    assert len(leaders) == 1 and ">chloroplaste<" in svg
    for x1, y1, x2, y2 in leaders:
        for word in marks.words:
            assert not figure_labels._through((x1, y1), (x2, y2), word), word
        for line in marks.lines:
            assert figure_labels._along((x1, y1), (x2, y2), *line) <= figure_labels.ALONG_LENGTH, line


def test_an_arrows_word_clear_of_a_labels_point():
    """A word set on the white ground a label names (« transcription » on the nucleus's
    point): that label's line could only end on it; the point is kept clear."""
    point = (237, 52)  # where « Lumière » goes beside its arrow, else
    arrows = [figure_labels.Arrow(text="Lumière", x1=200, y1=10, x2=200, y2=95)]
    _, alone = figure_labels.arrows_set(figures.clean(CHLOROPLAST), arrows)
    assert figure_labels._through(point, point, alone.words[0])  # it would lie on the point
    _, marks = figure_labels.arrows_set(figures.clean(CHLOROPLAST), arrows, [point])
    x0, y0, x1, y1 = marks.words[0]
    clear = figure_labels.WORD_CLEAR
    assert not (x0 - clear < point[0] < x1 + clear and y0 - clear < point[1] < y1 + clear)


def test_a_labels_point_never_brought_onto_an_arrows_word():
    """« noyau »'s point, on the white nucleus, was brought onto the nearest ink: the letters of
    « transcription » beside it, its line ending in the word. The arrows' words are no part of
    the drawing: never a point's place."""
    arrows = [figure_labels.Arrow(text="Lumière", x1=200, y1=10, x2=200, y2=95)]
    _, alone = figure_labels.arrows_set(figures.clean(CHLOROPLAST), arrows)
    x0, y0, x1, y1 = alone.words[0]
    point = (x1 + 9, (y0 + y1) / 2)  # on the open ground, the word its nearest ink
    svg, marks = figure_labels.arrows_set(figures.clean(CHLOROPLAST), arrows, [point])
    labelled = figure_labels.labelled(svg, [figure_labels.Label(text="air", x=point[0], y=point[1])], False, marks)
    found = re.search(r'<circle cx="([-\d.]+)" cy="([-\d.]+)" r="2"', labelled)
    assert found is not None
    end = (float(found.group(1)), float(found.group(2)))
    for x0, y0, x1, y1 in marks.words:
        assert not (x0 - 1 <= end[0] <= x1 + 1 and y0 - 1 <= end[1] <= y1 + 1), (end, marks.words)


def test_labels_without_arrows_laid_out_as_before():
    """No arrow: the labels set as before (#674), the frame's words and points untouched."""
    svg = figures.clean(CHLOROPLAST)
    labels = [figure_labels.Label(text="chloroplaste", x=200, y=150), figure_labels.Label(text="stroma", x=230, y=170)]
    assert figure_labels.arrows_set(svg, [], [(200, 150)]) == (svg, figure_labels.Marks())
    assert figure_labels.labelled(svg, labels, False, figure_labels.Marks()) == figure_labels.labelled(svg, labels)


def test_an_ais_arrows_drawn_on_its_figure(monkeypatch):
    """The AI's answer with arrows: drawn on the figure with their words, the labels set beside
    it as before."""

    async def answer(s, images, text, schema, system=None, light=False, **options):
        if schema is typst_families.Kind:
            return schema(family="other")
        return schema(svg=CHLOROPLAST, labels=[{"text": "chloroplaste", "x": 200, "y": 150}], arrows=FLOWS[:2])

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    svg = asyncio.run(llm.draw_figure(AIConfig(llm="gemini"), "le bilan de la photosynthèse"))
    assert ">Eau<" in svg and ">chloroplaste<" in svg and svg.count("<polygon") == 2


def test_a_figure_drawn_again_for_a_problem_asked_its_family_again(monkeypatch):
    """Drawn again told what is wrong (a check's, a correction's): its family asked again, told
    the one it was drawn in and why, kept unless the kind of drawing is what is wrong; one drawn
    as SVG ("other": no family drew it then, as a map before the atlas) given one that draws it
    now. Drawn as usual (no problem): its family not asked. Nothing usable: as it was."""
    monkeypatch.setattr(figures_typst, "available", lambda: True)
    asked = []

    async def answer(s, images, text, schema, rules, light=False, **_):
        asked.append(text)
        return typst_families.Kind(family="map")

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    s = AIConfig(llm="gemini")
    family = lambda kind, problem="": asyncio.run(figure_making._figure_family(s, "L'Europe en 1914", kind, problem))  # noqa: E731

    assert family("other") == "other" and asked == []  # as usual: not asked
    assert family("other", "Les pays sont des formes grossières.") == "map"
    assert "It was drawn as other" in asked[-1] and "des formes grossières" in asked[-1]
    assert family("geometry", "Ce devrait être une vraie carte.") == "map"
    assert "It was drawn as geometry" in asked[-1]

    async def unusable(*args, **kwargs):
        raise llm.ExtractionError("llm.invalid_answer")

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", unusable)
    assert family("geometry", "L'Italie est mal placée.") == "geometry"


def test_a_picture_checked_against_its_card(monkeypatch):
    """A card's picture (a photo found, drawn by the image model, the user's) looked at against
    the card: the picture given, the card's question and answer and what it was to show told;
    its problem said when it doesn't illustrate the card, "" when it does."""
    told = {}

    async def answer(s, images, text, schema, system=None, light=False, **options):
        told.update(images=images, text=text, system=system, light=light)
        return schema(ok=False, problem="Un baby-foot, pas le schisme de 1054.")

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", answer)
    problem = asyncio.run(
        llm.check_picture(
            AIConfig(llm="gemini"),
            "La séparation de 1054 ? → Le schisme",
            "Église → deux Églises",
            b"jpg",
            "image/jpeg",
        )
    )
    assert problem == "Un baby-foot, pas le schisme de 1054."
    assert [(i.data, i.media_type) for i in told["images"]] == [(b"jpg", "image/jpeg")] and told["light"]
    assert "The card: La séparation de 1054 ? → Le schisme" in told["text"]
    assert "meant to show: Église → deux Églises" in told["text"]
    assert "illustrates the card" in told["system"]
