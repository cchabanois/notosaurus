"""Generating a lesson: from photos or from the prompt alone, again in place, the
decks the AI is told about, the PDF pages' text, the fun facts, the AI correction."""

import json

import pytest
from conftest import extract_lesson
from helpers import run

from app import settings
from app.models import Generated, LessonIn
from notosaurus_core import ai, correction, llm, prompts
from notosaurus_core.models import Card, Mask
from notosaurus_core.prompts import ExtractOptions


def test_extract_fake(client):
    files = [("images", ("p1.jpg", b"\xff\xd8fake", "image/jpeg"))] * 2
    res = client.post("/api/extract", files=files, data={"prompt": "FR → ES", "voice": "es-ES-ElviraNeural"})
    assert res.status_code == 201
    lesson = res.json()
    assert lesson["deck"].startswith("Espagnol")
    assert "2 photo(s)" in lesson["cards"][-1]["front"]
    assert lesson["photo_count"] == 2
    assert lesson["voice"] == "es-ES-ElviraNeural"
    assert lesson["prompt"] == "FR → ES"


def test_the_demo_ai_is_a_provider_like_the_others():
    """The demo answers through ai._ask_provider, as the services do: a free call
    recorded, its cards told one by one, its diagram boxes kept exactly (already
    fractions of the photo, even an unreadable one). No answer for a request: said."""
    import pytest

    from notosaurus_core.calls import recording
    from notosaurus_core.config import AIConfig
    from notosaurus_core.figure_labels import Drawing

    demo, told = AIConfig(llm="fake"), []

    async def on_card(card):
        told.append(card)

    async def extract():
        with recording("extract") as calls:
            photo = llm.Image(b"not a photo", "image/jpeg")
            found = await llm.extract_cards(demo, [photo], "Le schéma", on_card=on_card)
        return found, calls

    found, calls = run(extract())
    boxes = [[0.1, 0.1, 0.35, 0.2], [0.55, 0.4, 0.85, 0.5], [0.2, 0.7, 0.5, 0.8]]
    assert [c.mask.box for c in found.deck.cards if c.mask] == boxes
    assert (found.turns, found.frames, found.back_language) == ([0], [], "es-ES")
    assert [c["back"] for c in told] == ["la bouche", "le cœur", "l'estomac"]
    assert [(c.provider, c.model, c.cost) for c in calls] == [("fake", "fake", 0.0)]

    assert run(llm.check(demo)) == {"vision": True, "json": True, "answer": "red"}
    assert run(llm.pick_picture(demo, [], "x", "y")) is None
    with pytest.raises(llm.ExtractionError) as e:
        run(ai._ask_provider(demo, [], "x", Drawing))
    assert e.value.code == "llm.empty_answer"


def test_extract_rejects_non_image(client):
    files = [("images", ("a.pdf", b"%PDF", "application/pdf"))]
    res = client.post("/api/extract", files=files, data={"prompt": "x"})
    assert res.status_code == 400


def test_failed_extraction_creates_no_lesson(client, monkeypatch):
    monkeypatch.setenv("NOTOSAURUS_LLM", "inconnu")
    files = [("images", ("p.jpg", b"x", "image/jpeg"))]
    assert client.post("/api/extract", files=files, data={"prompt": "x"}).status_code == 502
    assert client.get("/api/lessons").json() == []


def test_lesson_from_the_prompt_alone(client):
    res = client.post("/api/extract", data={"prompt": "Cards with: le chat, le chien"})
    assert res.status_code == 201, res.text
    lesson = res.json()
    assert (lesson["photo_count"], lesson["prompt"]) == (0, "Cards with: le chat, le chien")
    assert "0 photo(s)" in lesson["cards"][-1]["front"]  # the fake provider got no image
    assert client.get(f"/api/lessons/{lesson['id']}").status_code == 200
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "instruction": "add the colours"}
    assert client.post(f"/api/lessons/{lesson['id']}/revise", json=body).status_code == 200  # no photos to send

    # Neither a photo nor a prompt: nothing to work from
    res = client.post("/api/extract", data={"prompt": "  "})
    assert (res.status_code, res.json()["detail"]["code"]) == (400, "extract.no_input")


def test_prompt_only_tells_the_ai_there_is_no_photo():
    from notosaurus_core.models import Deck

    assert "no photo" in prompts._user_text("Cards with: le chat", ExtractOptions(), 0)
    assert "no photo" not in prompts._user_text("Vocabulary", ExtractOptions(), 2)
    assert "these instructions (no photo)" in prompts._revision_text("p", Deck(deck="D", cards=[]), "x", "en", photos=0)


def test_corrections_never_show_the_ai_what_notosaurus_sets():
    """A correction (the lesson's, one card's) shows the AI the cards as it writes them: not a
    picture's file nor where it comes from (its packages, sources, licence…), which it never
    writes; what to draw (figure, picture_prompt, picture_search) shown, to keep or change it."""
    from notosaurus_core.models import Card, Deck, PictureSource, SourceFile

    origin = PictureSource(
        source="drawn",
        engine="typst",
        made_with=["typst 0.14.2", "notosaurus-atlas 0.9.0"],
        sources=[SourceFile(file="picture-abc123-source.typ")],
        licence="CC0",
        page="https://example.org/figure-page",
    )
    card = Card(
        id="abc123",
        front="Où est Lyon ?",
        back="Au confluent du Rhône et de la Saône",
        figure="A map of France, Lyon marked",
        figure_kind="map",
        picture="picture-abc123-1.jpg",
        picture_source=origin,
        voice="fr-FR-DeniseNeural",
    )
    texts = [
        prompts._revision_text("p", Deck(deck="D", cards=[card]), "x", "French", photos=0),
        prompts._fix_text("p", "D", card, [], "x", "French", photos=0),
    ]
    for text in texts:
        assert "A map of France, Lyon marked" in text and '"figure_kind": "map"' in text
        for detail in ("picture_source", "notosaurus-atlas", "source.typ", "example.org", "picture-abc123", "abc123"):
            assert detail not in text, detail
        assert "DeniseNeural" not in text


def test_extract_fake_cloze(client):
    res = client.post("/api/extract", data={"prompt": "Texte à trous"})
    assert res.status_code == 201
    fronts = [c["front"] for c in res.json()["cards"]]
    assert all("{{c1::" in f for f in fronts)


def test_existing_decks_given_to_the_ai(anki, client, monkeypatch):
    from app import lessons
    from app.routes import generation

    anki.decks.update({"Maths": 1, "Maths::Fractions": 2, "Espagnol": 3})
    # Lessons: their decks count too (with their parents), another profile's private ones don't
    lessons.create(Generated(LessonIn(deck="Histoire::La Révolution", cards=[]), [], prompt="p", profile="Léa"))
    lessons.create(Generated(LessonIn(deck="Secret::De Paul", cards=[]), [], prompt="p", profile="Paul"))
    expected = ["Espagnol", "Histoire", "Histoire::La Révolution", "Maths", "Maths::Fractions"]
    assert client.get("/api/decks").json() == expected  # Léa's view, without Anki's "Default"

    seen = {}

    async def extract_cards(s, images, prompt, options, **kwargs):
        seen["decks"] = options.decks
        return await llm.extract_cards(s, images, prompt, options)

    monkeypatch.setattr(generation, "extract_cards", extract_cards)
    assert client.post("/api/extract", data={"prompt": "Les fractions"}).status_code == 201
    assert seen["decks"] == expected
    text = prompts._user_text("Les fractions", ExtractOptions(deck="{matière}::{leçon}", decks=expected), 1)
    assert "Existing decks: Espagnol; Histoire; Histoire::La Révolution; Maths; Maths::Fractions" in text


def test_existing_decks_without_anki(client):
    from app import lessons

    lessons.create(Generated(LessonIn(deck="Anglais::Leçon 2", cards=[]), [], prompt="p"))
    assert client.get("/api/decks").json() == ["Anglais", "Anglais::Leçon 2"]


def test_fun_facts_as_the_settings_say(client):
    # Asked only then: otherwise the AI isn't told about them
    assert prompts.FUN_FACTS not in prompts._user_text("Vocabulary", ExtractOptions(), 1)
    assert prompts.FUN_FACTS in prompts._user_text("Vocabulary", ExtractOptions(fun_facts=True), 1)
    files = [("images", ("p.png", b"img", "image/png"))]
    asked = client.post("/api/extract", files=files, data={"prompt": "FR → ES"}).json()
    assert asked["cards"][0]["fun_fact"]  # on by default
    settings.save({"fun_facts": False})
    plain = client.post("/api/extract", files=files, data={"prompt": "FR → ES"}).json()
    assert not any(c["fun_fact"] for c in plain["cards"])
    settings.save({"fun_facts": True})
    again = client.post(f"/api/lessons/{plain['id']}/regenerate", data={"prompt": "FR → ES"})
    assert again.json()["cards"][0]["fun_fact"]  # generated again with them


def test_pictures_as_the_settings_say(client, monkeypatch):
    """Pictures where they truly help, even unasked by the prompt: told to the AI as the
    settings say (on at first)."""
    from app.routes import generation

    assert prompts.PICTURES not in prompts._user_text("Q/R", ExtractOptions(), 1)
    assert prompts.PICTURES in prompts._user_text("Q/R", ExtractOptions(pictures=True), 1)
    asked = []

    async def extract_cards(s, images, prompt, options, **kwargs):
        asked.append(options.pictures)
        return await llm.extract_cards(s, images, prompt, options)

    monkeypatch.setattr(generation, "extract_cards", extract_cards)
    client.post("/api/extract", data={"prompt": "Q/R"})
    settings.save({"pictures": False})
    client.post("/api/extract", data={"prompt": "Q/R"})
    assert asked == [True, False]


def test_each_lesson_has_a_deck_of_its_own(anki, client):
    first = extract_lesson(client)
    assert first["deck"] == "Espagnol::Leçon 5 - La famille"
    # The same lesson made again: its own deck, next to the first one's
    second = extract_lesson(client)
    assert second["deck"] == "Espagnol::Leçon 5 - La famille (2)"
    assert extract_lesson(client)["deck"] == "Espagnol::Leçon 5 - La famille (3)"

    # A deck the user has in Anki counts too, whatever its case
    client.delete(f"/api/lessons/{second['id']}")
    anki.decks["espagnol::leçon 5 - la famille (2)"] = 99
    assert extract_lesson(client)["deck"] == "Espagnol::Leçon 5 - La famille (4)"

    # Sent to Anki, then generated again: the lesson keeps its own deck
    client.post("/api/anki/send", json={"deck": first["deck"], "cards": first["cards"], "lesson_id": first["id"]})
    again = client.post(f"/api/lessons/{first['id']}/regenerate", data={"prompt": "FR → ES"}).json()
    assert again["deck"] == "Espagnol::Leçon 5 - La famille"


def test_a_lesson_made_again_is_not_shown_its_own_deck(client, monkeypatch):
    """The AI makes a deck no lesson has (rules/system.md): shown the lesson's own deck among the
    existing ones when it is made again, it made another, "Les aires urbaines (3)" for one at
    "(2)" (release test 1.2.0, SCH-01). Its own deck is left out, the others' stay."""
    from app.routes import generation
    from notosaurus_core import llm

    seen = {}

    async def extract_cards(s, images, prompt, options, **kwargs):
        seen["decks"] = options.decks
        return await llm.extract_cards(s, images, prompt, options)

    monkeypatch.setattr(generation, "extract_cards", extract_cards)
    first = extract_lesson(client)
    second = extract_lesson(client)
    assert second["deck"] == f"{first['deck']} (2)"
    client.post(f"/api/lessons/{second['id']}/regenerate", data={"prompt": "FR → ES"})
    assert first["deck"] in seen["decks"] and second["deck"] not in seen["decks"]


def test_a_card_made_again_keeps_its_note(anki, client):
    """A lesson made again in its place: each card the same keeps its id (cards.kept_ids), its
    note's key: sent again, its note is updated, its history kept. The demo's last card says how
    many photos came: its front written otherwise, its back the lesson's only one, still the
    same card (ID-02's dictation, its words)."""
    lesson = extract_lesson(client)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "lesson_id": lesson["id"]}
    client.post("/api/anki/send", json=body)
    notes = set(anki.notes)
    again = client.post(f"/api/lessons/{lesson['id']}/regenerate", data={"prompt": "FR → ES"}).json()
    assert lesson["cards"][-1]["front"] != again["cards"][-1]["front"]  # "(2 photo(s)…" / "(0 photo(s)…"
    assert [c["id"] for c in again["cards"]] == [c["id"] for c in lesson["cards"]]
    r = client.post("/api/anki/send", json={**body, "cards": again["cards"]}).json()
    assert r["added"] == 0 and r["leftovers"] == [] and set(anki.notes) == notes


def test_regenerate_replaces_the_lesson(client, tmp_path):
    from app import lessons

    lesson = extract_lesson(client)
    url = f"/api/lessons/{lesson['id']}"
    folder = lessons.folder(lesson["id"])
    (folder / "images").mkdir()
    (folder / "images" / "picture-old-12345678.jpg").write_bytes(b"old picture")

    # Another prompt, one photo instead of two: the same lesson, its content replaced
    files = [("images", ("p.jpg", b"new photo", "image/jpeg"))]
    new = client.post(f"{url}/regenerate", files=files, data={"prompt": "Texte à trous", "voice": "auto"}).json()
    assert new["id"] == lesson["id"] and new["created_at"] == lesson["created_at"]
    assert new["prompt"] == "Texte à trous" and new["deck"] == "Histoire::La Révolution française"
    assert all("{{c" in c["front"] for c in new["cards"])
    assert (new["photo_count"], (folder / "page-1.jpg").read_bytes()) == (1, b"new photo")
    assert not (folder / "page-2.jpg").exists()
    assert len(new["ai_calls"]) == 2  # the first generation's, then this one
    assert [x["id"] for x in client.get("/api/lessons").json()] == [lesson["id"]]  # no second lesson
    assert (folder / "images" / "picture-old-12345678.jpg").exists()  # kept for "Undo"

    # "Undo": the page sends the old version back, prompt included
    old = {k: lesson[k] for k in ("deck", "cards", "voice", "frames", "prompt", "choice")}
    undone = client.put(url, json=old).json()
    assert (undone["prompt"], undone["deck"], undone["cards"]) == (lesson["prompt"], lesson["deck"], lesson["cards"])

    # Pictures no card uses any more: not at an export (an undo may still need them), when the
    # page asks for the prune (nothing undoable any more)
    client.post("/api/export", json={**old, "lesson_id": lesson["id"]})
    assert (folder / "images" / "picture-old-12345678.jpg").exists()
    assert client.post(f"{url}/pictures/prune").json() == {"removed": 1}
    assert not (folder / "images" / "picture-old-12345678.jpg").exists()


def test_regenerate_keeps_the_review_options(client):
    lesson = extract_lesson(client)
    url = f"/api/lessons/{lesson['id']}"
    client.put(url, json={"deck": lesson["deck"], "cards": lesson["cards"], "reverse": True, "typing": True})
    new = client.post(f"{url}/regenerate", data={"prompt": "FR → ES", "dictation": "true"}).json()
    assert (new["reverse"], new["typing"], new["dictation"]) == (True, True, True)  # the prompt's added


def test_complete_adds_the_next_pages_cards(client, monkeypatch):
    """A page more, days later: only it is read, the AI knowing the cards made already;
    its cards come after the lesson's, which keep their ids (their notes in Anki)."""
    from app import lessons
    from app.routes import generation

    lesson = extract_lesson(client)  # 2 photos
    url = f"/api/lessons/{lesson['id']}"
    asked = {}
    real = generation.extract_cards

    async def next_page(s, images, prompt, options, **kwargs):
        asked.update(photos=[i.data for i in images], prompt=prompt, existing=list(options.existing))
        found = await real(s, images, prompt, options, **kwargs)
        found.deck.cards = [llm.Card(front="le grand-père", back="el abuelo", subdeck="Vocabulaire")]
        found.deck.deck = "Autre chose"
        found.frames = [llm.Frame(page=1, box=[0.1, 0.1, 0.5, 0.5])]
        return found

    monkeypatch.setattr(generation, "extract_cards", next_page)
    files = [("images", ("p3.jpg", b"page 3", "image/jpeg"))]
    done = client.post(f"{url}/complete", files=files, data={"prompt": "FR → ES"}).json()

    assert asked["photos"] == [b"page 3"]  # the new page only
    assert "la mère [Vocabulaire]" in asked["existing"]
    assert done["cards"][: len(lesson["cards"])] == lesson["cards"]  # untouched, ids included
    added = done["cards"][-1]
    assert (added["front"], added["id"] != "") == ("le grand-père", True)
    assert done["deck"] == lesson["deck"]  # the lesson's, not the AI's
    assert done["photo_count"] == 3
    assert (lessons.folder(lesson["id"]) / "page-3.jpg").read_bytes() == b"page 3"
    assert done["frames"][-1]["page"] == 3  # its page among the lesson's
    assert len(done["ai_calls"]) == 2


def test_complete_counts_the_pages_and_needs_one(client):
    """A lesson holds 30 pages, read 10 at a time: 10, then 10 more twice, completing it,
    then one page more refused (the lesson's limit, told)."""
    lesson = extract_lesson(client, n_photos=10)
    url = f"/api/lessons/{lesson['id']}"
    assert client.post(f"{url}/complete", data={"prompt": "p"}).json()["detail"]["code"] == "extract.no_input"
    ten = [("images", (f"p{n}.jpg", f"page {n}".encode(), "image/jpeg")) for n in range(10)]
    for count in (20, 30):
        assert client.post(f"{url}/complete", files=ten, data={"prompt": "p"}).json()["photo_count"] == count
    files = [("images", ("p.jpg", b"one more", "image/jpeg"))]
    assert client.post(f"{url}/complete", files=files, data={"prompt": "p"}).json()["detail"] == {
        "code": "extract.too_many",
        "params": {"max": 30},
    }


def test_more_than_ten_photos_are_refused_before_any_ai_call(client, monkeypatch):
    """Eleven photos in one call: refused at once (none read by the AI, nothing saved),
    for a new lesson, one generated again, or the next pages of one (the page sends more in
    several calls); the next pages past the lesson's 30 too."""
    from app import lessons
    from app.routes import generation

    lesson = extract_lesson(client)
    nine = extract_lesson(client, n_photos=9)
    ten = [("images", (f"p{n}.jpg", b"photo", "image/jpeg")) for n in range(10)]
    for _ in range(2):  # 29 pages
        nine = client.post(f"/api/lessons/{nine['id']}/complete", files=ten, data={"prompt": "FR → ES"}).json()
    calls = []

    async def extract_cards(*args, **kwargs):
        calls.append(args)
        raise AssertionError("the AI must not be called")

    monkeypatch.setattr(generation, "extract_cards", extract_cards)
    eleven = [("images", (f"p{n}.jpg", b"photo", "image/jpeg")) for n in range(11)]
    before = client.get("/api/lessons").json()
    for url, files in (
        ("/api/extract", eleven),
        (f"/api/lessons/{lesson['id']}/regenerate", eleven),
        (f"/api/lessons/{lesson['id']}/complete", eleven),
        (f"/api/lessons/{nine['id']}/complete", eleven[:2]),  # 29 + 2
    ):
        for accept in ("application/json", "application/x-ndjson"):  # streamed: refused before it starts
            res = client.post(url, files=files, data={"prompt": "FR → ES"}, headers={"Accept": accept})
            assert (res.status_code, res.json()["detail"]) == (
                400,
                {"code": "extract.too_many", "params": {"max": 30 if files == eleven[:2] else 10}},
            ), url
    assert calls == []
    assert client.get("/api/lessons").json() == before  # no lesson made
    assert client.get(f"/api/lessons/{lesson['id']}").json() == lesson  # nor changed
    assert client.get(f"/api/lessons/{nine['id']}").json() == nine
    assert not (lessons.folder(lesson["id"]) / "page-3.jpg").exists()
    assert not (lessons.folder(nine["id"]) / "page-30.jpg").exists()


def _a_diagram_on_the_next_pages(monkeypatch):
    """The AI's answer for the next pages: a diagram label on their 2nd photo, the
    diagram's frame on their 1st (numbered from the first new photo)."""
    from app.routes import generation

    real = generation.extract_cards

    async def next_pages(s, images, prompt, *args, existing=(), **kwargs):
        found = await real(s, images, prompt, *args, **kwargs)
        found.deck.cards = [
            llm.Card(front="Label 1", back="le cœur", mask=Mask(page=2, n=1, box=[0.1, 0.2, 0.3, 0.25]))
        ]
        found.frames = [llm.Frame(page=1, box=[0.0, 0.0, 1.0, 0.8])]
        return found

    monkeypatch.setattr(generation, "extract_cards", next_pages)


def test_a_diagram_on_the_next_pages_keeps_its_page(client, monkeypatch):
    """Its mask and frame numbered from the lesson's own pages (photos 3 and 4 of 4): a
    wrong number shows the second session's diagram cards on another photo. One text
    per photo: the lesson's, "" for a photo, the new PDF page's in its place."""
    from app import lessons

    files = [("images", (f"p{n}.png", b"img", "image/png")) for n in (1, 2)]
    lesson = client.post(
        "/api/extract", files=files, data={"prompt": "FR → ES", "page_texts": json.dumps(["", "page 2"])}
    ).json()
    _a_diagram_on_the_next_pages(monkeypatch)
    new = [("images", (f"p{n}.png", f"page {n}".encode(), "image/png")) for n in (3, 4)]
    done = client.post(
        f"/api/lessons/{lesson['id']}/complete",
        files=new,
        data={"prompt": "FR → ES", "page_texts": json.dumps(["", "page 4"])},
    ).json()

    assert done["photo_count"] == 4
    assert done["cards"][-1]["mask"] == {"page": 4, "n": 1, "box": [0.1, 0.2, 0.3, 0.25]}
    assert done["frames"][-1]["page"] == 3
    assert done["page_texts"] == ["", "page 2", "", "page 4"]
    saved = client.get(f"/api/lessons/{lesson['id']}").json()
    assert (saved["cards"][-1]["mask"]["page"], saved["frames"][-1]["page"]) == (4, 3)
    assert (lessons.folder(lesson["id"]) / "page-4.jpg").read_bytes() == b"page 4"


def test_the_next_pages_texts_after_a_lesson_without_any(client, monkeypatch):
    """A lesson of photos (no text kept) completed with a PDF page: "" for each of its
    photos, then the new pages' texts; new pages without text: the lesson's left as they were."""
    lesson = extract_lesson(client)  # 2 photos, no page_texts
    assert lesson["page_texts"] == []
    _a_diagram_on_the_next_pages(monkeypatch)
    url = f"/api/lessons/{lesson['id']}/complete"
    new = [("images", (f"p{n}.png", b"img", "image/png")) for n in (3, 4)]
    done = client.post(url, files=new, data={"prompt": "p", "page_texts": json.dumps(["page 3", ""])}).json()
    assert done["page_texts"] == ["", "", "page 3", ""]
    assert (done["cards"][-1]["mask"]["page"], done["frames"][-1]["page"]) == (4, 3)

    # Two more photos without text (6 in all): the texts stay, the diagram on pages 5 and 6
    done = client.post(url, files=new, data={"prompt": "p", "page_texts": json.dumps(["", ""])}).json()
    assert done["page_texts"] == ["", "", "page 3", ""]
    assert (done["cards"][-1]["mask"]["page"], done["frames"][-1]["page"]) == (6, 5)
    done = client.post(url, files=new, data={"prompt": "p"}).json()  # none sent: the same
    assert done["page_texts"] == ["", "", "page 3", ""]
    assert [c["mask"]["page"] for c in done["cards"] if c.get("mask")] == [4, 6, 8]  # the earlier ones unchanged
    assert [f["page"] for f in done["frames"]] == [3, 5, 7]


def test_the_ai_is_told_the_cards_made_already():
    text = prompts._user_text("FR → ES", ExtractOptions(existing=["la mère [Vocabulaire]", "le père"]), 1)
    assert "next pages of a lesson that already has these cards: la mère [Vocabulaire]; le père" in text
    assert "never one of these again" in text
    assert "already has" not in prompts._user_text("FR → ES", ExtractOptions(), 1)


# --- The AI correction --------------------------------------------------------


def test_revision_by_instruction(client):
    lesson = extract_lesson(client)
    n = len(lesson["cards"])
    body = {
        "deck": lesson["deck"],
        "cards": lesson["cards"],
        "voice": "es-ES-ElviraNeural",
        "instruction": "supprime la dernière carte",
    }
    res = client.post(f"/api/lessons/{lesson['id']}/revise", json=body)
    assert res.status_code == 200
    assert res.json()["summary"]
    assert len(res.json()["lesson"]["cards"]) == n - 1

    # Saved on the server, with the voice sent by the page
    saved = client.get(f"/api/lessons/{lesson['id']}").json()
    assert len(saved["cards"]) == n - 1
    assert saved["voice"] == "es-ES-ElviraNeural"

    # Works on the cards sent (possibly unsaved edits), not the stored ones
    body = {"deck": "D", "cards": [{"front": "le chat", "back": "el gato"}], "instruction": "ajoute les couleurs"}
    cards = client.post(f"/api/lessons/{lesson['id']}/revise", json=body).json()["lesson"]["cards"]
    assert [c["front"] for c in cards] == ["le chat", "(demo addition)"]


def test_a_correction_changes_how_the_cards_are_asked(client, monkeypatch):
    """ "Dans un seul sens", "avec la réponse tapée": the lesson's options change as the AI
    says ("on", "off"), the others stay; the cards are the AI's as for any correction."""
    from app.routes import lessons as routes
    from notosaurus_core.models import Card, Revision

    async def revise(*_, **__):
        cards = [Card(front="le chat", back="el gato")]
        return Revision(deck="D", cards=cards, summary="ok", reverse="off", typing="on")

    monkeypatch.setattr(routes, "revise_cards", revise)
    lesson = extract_lesson(client)
    body = {"deck": "D", "cards": lesson["cards"], "reverse": True, "dictation": True, "instruction": "x"}
    saved = client.post(f"/api/lessons/{lesson['id']}/revise", json=body).json()["lesson"]
    assert (saved["reverse"], saved["typing"], saved["dictation"]) == (False, True, True)

    from notosaurus_core.models import switched

    assert switched(True, "") is True and switched(False, "on") is True and switched(True, "off") is False


def test_revision_errors(client, monkeypatch):
    body = {"deck": "D", "cards": [], "instruction": "x"}
    assert client.post("/api/lessons/unknown/revise", json=body).status_code == 404
    lesson = extract_lesson(client)
    assert client.post(f"/api/lessons/{lesson['id']}/revise", json={**body, "instruction": ""}).status_code == 422
    monkeypatch.setenv("NOTOSAURUS_LLM", "inconnu")
    assert client.post(f"/api/lessons/{lesson['id']}/revise", json=body).status_code == 502


def test_pdf_page_texts_go_to_the_ai_and_stay_with_the_lesson(client, monkeypatch):
    from app.routes import generation

    page = "La Révolution française commence en 1789 avec la prise de la Bastille."
    # Only the PDF pages with text: a photo ("") and a scan (a few stray characters) have none
    text = prompts._user_text("Q/R", ExtractOptions(page_texts=[page, "", " i . "]), 3)
    assert (
        f"Text of photo 1, from its PDF:\n<<<\n{page}\n>>>" in text and "photo 2" not in text and "photo 3" not in text
    )
    assert "Text of photo" not in prompts._user_text("Q/R", ExtractOptions(), 1)
    assert (
        len(prompts._user_text("Q/R", ExtractOptions(page_texts=["x" * 20_000]), 1)) < 9_000
    )  # a page at most PAGE_TEXT_MAX

    seen = []

    async def extract_cards(s, images, prompt, options, **kwargs):
        seen.append(list(options.page_texts))
        return await llm.extract_cards(s, images, prompt, options)

    monkeypatch.setattr(generation, "extract_cards", extract_cards)
    files = [("images", (f"p{n}.png", b"img", "image/png")) for n in (1, 2)]
    texts = json.dumps([page, ""])
    lesson = client.post("/api/extract", files=files, data={"prompt": "FR → ES", "page_texts": texts}).json()
    assert seen[-1] == [page, ""] and lesson["page_texts"] == [page, ""]
    assert "page_texts" not in client.get("/api/lessons").json()[0]  # not in the lists
    again = client.post(
        f"/api/lessons/{lesson['id']}/regenerate", files=files, data={"prompt": "FR → ES", "page_texts": texts}
    ).json()
    assert again["page_texts"] == [page, ""]
    # One text per photo, or none: the AI never gets a text on the wrong photo
    client.post("/api/extract", files=files, data={"prompt": "FR → ES", "page_texts": json.dumps([page])})
    assert seen[-1] == []


def test_a_figure_meant_but_left_undescribed_is_described(monkeypatch):
    """The model set a card's picture on the back but described no figure (now and then,
    thinking little): one light call, seeing the page, describes it. Other cards: no call."""
    from notosaurus_core.config import AIConfig
    from notosaurus_core.models import CardFigure, Figures

    calls = []

    async def generate(s, images, text, schema, system=None, **options):
        calls.append((schema.__name__, text, len(images)))
        if schema is Figures:
            described = "Deux ensembles A et B, leur partie commune hachurée"
            return Figures(figures=[CardFigure(card=0, figure=described, figure_kind="sets")])
        cards = [
            {"front": "L'intersection de A et B ?", "back": "Les éléments communs", "picture_on_back": True},
            {"front": "Notation ?", "back": "A ∩ B"},
            {"front": "Le produit cartésien ?", "back": "Les couples", "picture_on_back": True, "figure": "Un tableau"},
        ]
        return schema.model_validate({"deck": "Maths", "cards": cards})

    monkeypatch.setattr("notosaurus_core.ai._ask_provider", generate)
    s = AIConfig(llm="gemini", gemini_api_key="k")
    told = []

    async def extracted():
        with llm.telling(told.append):  # the user told the figures are being described
            return await llm.extract_cards(s, [], "Automatique")

    found = run(extracted())
    assert told == [{"step": "figures"}]
    assert found.deck.cards[0].figure_kind == "sets"  # its kind with it: not asked when drawn
    assert [c.figure for c in found.deck.cards] == [
        "Deux ensembles A et B, leur partie commune hachurée",
        "",
        "Un tableau",
    ]
    assert [name for name, _, _ in calls][1] == "Figures" and len(calls) == 2
    assert "0. L'intersection de A et B ? → Les éléments communs" in calls[1][1]  # only the card left undescribed


def test_a_revised_card_keeps_its_id_whatever_a_capital():
    """The AI's correction writes the cards again: a capital, a final full stop, a typographic
    apostrophe changed, still the same card (cards.same_text), its id, so its note in Anki;
    an accent changed, another card."""
    from notosaurus_core.models import Card

    revised = [Card(front="La mère.", back="La madre"), Card(front="Comment t’appelles-tu ?", back="¿Cómo?")]
    before = [Card(id="a", front="la mère", back="la madre"), Card(id="b", front="Comment t'appelles-tu", back="x")]
    correction._keep_ids(revised, before)
    assert [c.id for c in revised] == ["a", "b"]
    other = [Card(front="à", back="préposition")]
    correction._keep_ids(other, [Card(id="c", front="a", back="avoir")])
    assert other[0].id == ""


def test_a_true_false_card_rewritten_takes_no_others_note():
    """A revised card matched by its back alone only where that back tells one card: true or
    false cards all answer "Vrai" or "Faux" (and "vrai." is the same text now), a card of
    choices is never matched so; a question reworded, its back the lesson's only one, still is."""
    from notosaurus_core.models import Card

    before = [
        Card(id="a", front="La Bastille est prise en 1789.", back="Vrai", choices=["Faux"]),
        Card(id="b", front="Louis XVI est sacré en 1789.", back="Faux", choices=["Vrai"]),
        Card(id="c", front="Qui prend la Bastille ?", back="le peuple de Paris"),
    ]
    revised = [
        Card(front="Napoléon est sacré empereur en 1804.", back="vrai.", choices=["Faux"]),  # a new one
        Card(front="Par qui la Bastille est-elle prise ?", back="Le peuple de Paris"),  # reworded
    ]
    correction._keep_ids(revised, before)
    assert [c.id for c in revised] == ["", "c"]
    twice = [Card(id="d", front="Q1", back="oui"), Card(id="e", front="Q2", back="oui")]
    other = [Card(front="Q3", back="oui")]
    correction._keep_ids(other, twice)
    assert other[0].id == ""  # "oui" answers two cards: which one?


def test_a_diagram_label_reworded_keeps_its_place():
    """A diagram label the AI's correction writes again (a capital, a final full stop, its
    question reworded, its answer the lesson's only one) keeps its mask, as it keeps its id
    (cards.matching): it stays on the diagram, not a new label placed by the model."""
    from notosaurus_core.models import Card

    mask1, mask2 = Mask(page=1, n=1, box=[0.1, 0.1, 0.2, 0.2]), Mask(page=1, n=2, box=[0.3, 0.3, 0.4, 0.4])
    before = [
        Card(id="a", front="Que désigne le numéro (1) ?", back="Ville-centre", mask=mask1),
        Card(id="b", front="Que désigne le numéro (2) ?", back="Banlieue", mask=mask2),
    ]
    revised = [
        Card(front="que désigne le numéro (1) ?", back="Ville-centre."),
        Card(front="Quel nom porte la zone (2) ?", back="Banlieue"),
    ]
    correction._keep_masks(revised, before)
    assert [(c.id, c.mask) for c in revised] == [("a", mask1), ("b", mask2)]


def test_the_page_told_a_lessons_pages_and_those_of_one_call(client):
    """30 pages a lesson, 10 read in one call: the page sends more in several."""
    config = client.get("/api/config").json()
    assert (config["max_photos"], config["max_per_call"]) == (30, 10)


def test_an_ai_caught_in_a_loop_gives_each_card_once(monkeypatch):
    """Two lessons of 29 on the bench of real lessons: a diagram's label written 43 times over
    (61 cards for 24), and 1,866 tags on a lesson's only card. Each card kept once (the same
    front and back, whatever its case or final stop: never useful twice), its first tags only;
    a front asked again with another answer kept."""
    from notosaurus_core.config import AIConfig

    looped = [{"front": "Qu'est-ce que (1) ?", "back": "Lille", "tags": [f"tag-{i}" for i in range(1866)]}]
    looped += [{"front": "Que désigne le numéro (18) ?", "back": "le genou"}] * 43
    looped += [
        {"front": "Que désigne le numéro (18)", "back": "Le genou"},
        {"front": "Que désigne le numéro (18) ?", "back": "la cuisse"},
    ]

    async def answer(s, images, text, schema, *args, **options):
        return schema.model_validate({"deck": "Corps humain", "cards": looped})

    monkeypatch.setattr(ai, "_ask_provider", answer)
    cards = run(llm.extract_cards(AIConfig(llm="gemini"), [], "Les légendes, avec des tags")).deck.cards
    assert [c.back for c in cards] == ["Lille", "le genou", "la cuisse"]
    assert len(cards[0].tags) == 8


def test_a_label_on_another_place_is_no_repeat():
    """Two labels of a diagram named alike (both legs' knees): each its own card, its place."""
    from notosaurus_core.cards import without_repeats
    from notosaurus_core.models import Card

    knee = {"front": "Que désigne le numéro ?", "back": "le genou"}
    cards = [Card(**knee, mask=Mask(page=1, n=n, box=[n, 0, n + 1, 1])) for n in (18, 19, 18)]
    assert [c.mask.n for c in without_repeats(cards) if c.mask] == [18, 19]


def test_a_question_asked_of_another_figure_or_other_choices_is_no_repeat():
    """Three angles, each to say acute or not: the first alone was kept, without a word."""
    from notosaurus_core.cards import without_repeats
    from notosaurus_core.models import Card

    def figures(**more):
        asked = {"front": "Cet angle est-il aigu ou obtus ?", "back": "aigu", **more}
        cards = [Card(**asked, figure=f"un angle de {n}°") for n in (30, 50, 30)]
        return [c.figure for c in without_repeats(cards)]

    assert figures() == ["un angle de 30°", "un angle de 50°"]
    assert figures(picture_on_back=True) == ["un angle de 30°"]  # the same question, the same answer

    asked = {"front": "Quelle phrase est au passé composé ?", "back": "J'ai mangé."}
    choices = [["Je mange.", "Je mangeais."], ["Il finit.", "Il finira."], ["Je mangeais.", "Je mange."]]
    kept = without_repeats([Card(**asked, choices=c) for c in choices])
    assert [c.choices for c in kept] == choices[:2]  # the same ones in another order: a repeat


def test_the_ai_asked_for_tags_only_when_the_instructions_want_some(monkeypatch):
    """A card's tags were a list nothing asked to fill: the AI caught in a loop on it (1,866
    and 2,420 tags on a card, the lesson's other cards never written). Left out of the
    answer's schema, unless the instructions talk of tags (« ajoute un tag par chapitre »)."""
    from notosaurus_core.config import AIConfig

    asked = []

    async def answer(s, images, text, schema, *args, **options):
        card = schema.model_fields["cards"].annotation.__args__[0]
        asked.append("tags" in card.model_fields)
        return schema.model_validate({"deck": "Villes", "cards": [{"front": "Qu'est-ce que (1) ?", "back": "Lille"}]})

    monkeypatch.setattr(ai, "_ask_provider", answer)
    run(llm.extract_cards(AIConfig(llm="gemini"), [], "Une carte par ville"))
    run(llm.extract_cards(AIConfig(llm="gemini"), [], "Une carte par ville, ajoute un tag par région"))
    run(llm.extract_cards(AIConfig(llm="gemini"), [], "Une carte par ville, une étiquette par région"))
    assert asked == [False, True, True]


def test_a_quick_extraction_with_no_card_is_asked_again_with_thinking(monkeypatch):
    """With the quick thinking the phone asks for, Gemini answered a map's photo to hide its
    labels with no card at all, in 3 s, nearly every time ("Aucune carte trouvée" in the app);
    with its thinking, 23 to 30 cards. A quick answer with no card is asked again with
    thinking, once; a careful one, or a quick one with cards, is not."""
    from notosaurus_core.config import AIConfig
    from notosaurus_core.prompts import ExtractOptions

    asked = []

    def answering(cards_when_quick):
        async def answer(s, images, text, schema, *args, quick=False, **options):
            asked.append(quick)
            cards = [{"front": "Quel pays ?", "back": "Islande"}] if cards_when_quick or not quick else []
            return schema.model_validate({"deck": "Histoire", "cards": cards})

        return answer

    s = AIConfig(llm="gemini")
    monkeypatch.setattr(ai, "_ask_provider", answering(cards_when_quick=False))
    found = run(llm.extract_cards(s, [], "Carte à compléter", ExtractOptions(quick=True)))
    assert asked == [True, False] and [c.back for c in found.deck.cards] == ["Islande"]

    asked.clear()
    run(llm.extract_cards(s, [], "Carte à compléter", ExtractOptions(quick=False)))
    assert asked == [False]

    asked.clear()
    monkeypatch.setattr(ai, "_ask_provider", answering(cards_when_quick=True))
    run(llm.extract_cards(s, [], "Carte à compléter", ExtractOptions(quick=True)))
    assert asked == [True]


def _answers(monkeypatch, *answers):
    """The AI giving each of `answers` in turn (its cards' backs, or an error); what it was
    asked, the cards told on the way."""
    asked, told, left = [], [], list(answers)

    async def answer(s, images, text, schema, *args, quick=False, on_card=None, **options):
        asked.append(quick)
        backs = left.pop(0)
        if isinstance(backs, Exception):
            raise backs
        cards = [{"front": f"Ville {back} ?", "back": back} for back in backs]
        for card in cards if on_card else []:
            await on_card(card)
        return schema.model_validate({"deck": "Villes", "cards": cards})

    async def on_card(card):
        told.append(card and card["back"])

    monkeypatch.setattr(ai, "_ask_provider", answer)
    return asked, told, on_card


def _made(on_card=None, photos=1, provider="gemini", **options):
    from notosaurus_core.config import AIConfig
    from notosaurus_core.prompts import ExtractOptions

    images = [llm.Image(b"not a photo", "image/jpeg")] * photos
    found = run(llm.extract_cards(AIConfig(llm=provider), images, "Automatique", ExtractOptions(**options), on_card))
    return [c.back for c in found.deck.cards]


def test_a_page_giving_hardly_any_card_is_asked_once_more(monkeypatch):
    """Gemini, losing its thread on the first card, closed a valid answer there: a map's 25
    cities made one card, nothing said. Asked once more, the fuller answer kept, the cards
    told before dropped."""
    asked, told, on_card = _answers(monkeypatch, ["Lyon"], ["Lyon", "Lille", "Nice"])
    assert _made(on_card, quick=True) == ["Lyon", "Lille", "Nice"]
    assert asked == [True, True]
    assert told == ["Lyon", None, "Lyon", "Lille", "Nice"]


def test_a_page_with_little_to_learn_keeps_its_cards(monkeypatch):
    """Asked once more, never twice; no fuller, or failing: the first answer stands."""
    from notosaurus_core.calls import ExtractionError

    asked, *_ = _answers(monkeypatch, ["Lyon", "Lille"], ["Nice"])
    assert _made() == ["Lyon", "Lille"] and len(asked) == 2
    asked, *_ = _answers(monkeypatch, ["Lyon"], ExtractionError("llm.overloaded"))
    assert _made() == ["Lyon"] and len(asked) == 2


def test_few_cards_are_not_asked_again_when_they_are_expected(monkeypatch):
    """Enough cards, no photo (the prompt says what to make), or a lesson's next pages (the
    cards it has aren't made again), another AI (never seen to do it): one call, as before."""
    for backs, options in (
        (["Lyon", "Lille", "Nice"], {}),
        (["Lyon"], {"photos": 0}),
        (["Lyon"], {"existing": ("Ville Lille ?",)}),
        (["Lyon"], {"provider": "anthropic"}),
    ):
        asked, *_ = _answers(monkeypatch, backs)
        assert _made(**options) == backs and len(asked) == 1


@pytest.mark.parametrize(
    ("read_aloud", "said", "kept"),
    [
        (True, ["none", "none"], ["", ""]),  # to be heard, yet all silent
        (True, ["none", "back"], ["none", "back"]),  # some silent: the AI's choice
        (False, ["none", "none"], ["none", "none"]),
    ],
)
def test_a_text_to_be_heard_is_never_silent_altogether(monkeypatch, read_aloud, said, kept):
    """A French poem to recite, read aloud: the AI at times silenced each of its lines, as a
    back in the pupil's own language."""
    from notosaurus_core.config import AIConfig

    async def answer(s, images, text, schema, *args, **options):
        cards = [{"front": f"v. {n}", "back": f"Vers {n}", "sound": sound} for n, sound in enumerate(said, 1)]
        return schema.model_validate({"deck": "Poème", "cards": cards, "read_aloud": read_aloud})

    monkeypatch.setattr(ai, "_ask_provider", answer)
    found = run(llm.extract_cards(AIConfig(), [], "Récitation, lue à voix haute"))
    assert [c.sound for c in found.deck.cards] == kept


def test_the_ai_s_notes_never_name_a_part_of_the_deck():
    """Gemini wrote its notes, once 25,000 characters, in a card's "subdeck": Anki would have
    shown them as a deck's name. A real part's name stays, even a long one."""
    from notosaurus_core.cards import without_repeats

    name = "Méthode générale d'étude des variations d'une fonction : résumé de cours et méthodes"
    cards = [Card(front="a", back="b", subdeck=name), Card(front="c", back="d", subdeck="La masse volumique. " * 20)]
    assert [c.subdeck for c in without_repeats(cards)] == [name, ""]


def test_the_variety_of_the_apps_language_is_told(client, monkeypatch):
    """Brazil's Portuguese, not Portugal's: without its name, the AI mixed them (10 lessons of 16
    made with Brazilian instructions). Not known (an older app): nothing said."""
    from app.routes import generation

    asked = []

    async def extract_cards(s, images, prompt, options, **kwargs):
        asked.append(prompts._user_text(prompt, options, len(images)))
        return await llm.extract_cards(s, images, prompt, options)

    monkeypatch.setattr(generation, "extract_cards", extract_cards)
    for lang in ("pt-BR", None):
        headers = {"X-Notosaurus-Lang": lang} if lang else {}
        res = client.post("/api/extract", data={"prompt": "FR → ES"}, headers=headers)
        assert res.status_code == 201
    assert "app is in Brazilian Portuguese" in asked[0]
    assert "app is in" not in asked[1]
