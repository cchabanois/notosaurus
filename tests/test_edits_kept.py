"""An edit the page saves while something slow runs on the server (a send, an export, an AI
correction) is never written over by what that work began with."""

from conftest import SEND, extract_lesson

from app import lessons, media
from notosaurus_core.models import Revision


def _saved(id: str) -> lessons.Lesson:
    found = lessons.get(id)
    assert found
    return found


def _saved_meanwhile(id: str, back: str) -> None:
    """The page's autosave of its first card's back."""
    there = _saved(id)
    cards = [c.model_copy() for c in there.cards]
    cards[0].back = back
    lessons.update(id, lessons.LessonIn(deck=there.deck, cards=cards, voice=there.voice))


def _edited_during_the_sounds(monkeypatch, id: str) -> None:
    real = media.card_audio

    async def slow(*args, **kwargs):
        _saved_meanwhile(id, "edited meanwhile")
        return await real(*args, **kwargs)

    monkeypatch.setattr(media, "card_audio", slow)


def _check_edit_kept(id: str) -> None:
    after = _saved(id)
    assert after.cards[0].back == "edited meanwhile"
    assert after.exported_at and after.updated_at > after.exported_at  # to send again


def test_an_edit_saved_during_a_send_stays(anki, client, monkeypatch):
    lesson = extract_lesson(client)
    _edited_during_the_sounds(monkeypatch, lesson["id"])
    body = {**SEND, "cards": lesson["cards"], "lesson_id": lesson["id"]}
    assert client.post("/api/anki/send", json=body).status_code == 200
    _check_edit_kept(lesson["id"])


def test_an_edit_saved_during_an_export_stays(client, monkeypatch):
    lesson = extract_lesson(client)
    _edited_during_the_sounds(monkeypatch, lesson["id"])
    body = {**SEND, "cards": lesson["cards"], "lesson_id": lesson["id"]}
    assert client.post("/api/export", json=body).status_code == 200
    _check_edit_kept(lesson["id"])


def test_a_lesson_sent_as_shown_is_up_to_date(anki, client):
    lesson = extract_lesson(client)
    cards = [{**lesson["cards"][0], "back": "not saved yet"}, *lesson["cards"][1:]]
    body = {**SEND, "cards": cards, "lesson_id": lesson["id"]}
    assert client.post("/api/anki/send", json=body).status_code == 200
    after = _saved(lesson["id"])
    assert after.cards[0].back == "not saved yet"  # the send saves what it sends
    assert after.updated_at == after.exported_at
    # Saved again just as it is: still up to date
    client.put(f"/api/lessons/{lesson['id']}", json={"deck": after.deck, "cards": cards, "voice": after.voice})
    assert _saved(lesson["id"]).updated_at == after.updated_at


def _correct(client, monkeypatch, lesson, revised, meanwhile) -> list:
    """The lesson corrected into `revised(cards)`, `meanwhile(cards)` saved while the AI works."""
    from app.routes import lessons as routes

    async def slow(s, photos, prompt, deck, *args, **kwargs):
        cards = meanwhile([c.model_copy() for c in _saved(lesson["id"]).cards])
        lessons._save(lesson["id"], {"cards": [c.model_dump() for c in cards]})
        return Revision(deck=deck.deck, cards=revised([c.model_copy() for c in deck.cards]), summary="ok")

    monkeypatch.setattr(routes, "revise_cards", slow)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "instruction": "x"}
    res = client.post(f"/api/lessons/{lesson['id']}/revise", json=body)
    assert res.status_code == 200, res.text
    after = _saved(lesson["id"]).cards
    assert [c["id"] for c in res.json()["lesson"]["cards"]] == [c.id for c in after]  # the page shown what is saved
    return after


def test_a_correction_keeps_what_was_saved_meanwhile(client, monkeypatch):
    lesson = extract_lesson(client)

    def meanwhile(cards):
        cards[0].picture = "picture-abc-01234567.jpg"
        return [*cards, cards[0].model_copy(update={"id": "added0000001", "front": "NEW", "picture": ""})]

    def revised(cards):
        cards[0].back = "corrected"
        return cards[::-1]  # put in another order too

    after = _correct(client, monkeypatch, lesson, revised, meanwhile)
    first, *_ = [c for c in after if c.id == lesson["cards"][0]["id"]]
    assert (first.back, first.picture) == ("corrected", "picture-abc-01234567.jpg")
    assert [c.id for c in after] == [*(c["id"] for c in lesson["cards"][::-1]), "added0000001"]


def test_a_picture_drawn_of_what_a_correction_changed_is_not_kept(client, monkeypatch):
    lesson = extract_lesson(client)

    def meanwhile(cards):
        cards[0].picture = "picture-abc-01234567.svg"
        return cards

    def revised(cards):
        cards[0].figure = "a square"
        return cards

    after = _correct(client, monkeypatch, lesson, revised, meanwhile)
    assert (after[0].figure, after[0].picture) == ("a square", "")  # to draw again
