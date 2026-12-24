"""The tests to prepare (app/exams.py): lessons, whole or some cards, gathered under a tag
on their notes in Anki, which follows the test's changes; what the page is told."""

import httpx
import pytest
from conftest import anki_unreachable, extract_lesson

from app import ankiconnect, exams, lessons, storage

INTERRO = {"name": "Interro SVT de lundi", "date": "2026-10-20"}


def _sent(client, lesson: dict) -> dict:
    """The lesson's own cards sent to Anki (its notes recorded)."""
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": "", "lesson_id": lesson["id"]}
    assert client.post("/api/anki/send", json=body).status_code == 200
    return client.get(f"/api/lessons/{lesson['id']}").json()


def _tags(anki) -> dict[int, set[str]]:
    return {i: {t for t in n["tags"] if t.startswith(exams.TAG_PREFIX)} for i, n in anki.notes.items()}


def test_a_test_tags_its_lessons_notes_whole_or_some_cards(anki, client):
    lesson = _sent(client, extract_lesson(client))
    ids = [c["id"] for c in lesson["cards"]]
    assert client.get("/api/exams").json() == []

    res = client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": [{"lesson": lesson["id"]}]})
    assert res.status_code == 200
    view = res.json()
    assert view["tag"] == "Exam::Interro_SVT_de_lundi" and view["search"] == "tag:Exam::Interro_SVT_de_lundi"
    assert view["anki"] is True and view["date"] == "2026-10-20"
    assert view["lessons"] == [
        {"lesson": lesson["id"], "cards": None, "deck": lesson["deck"], "total": len(ids), "in_anki": len(ids)}
    ]
    assert view["deck"] == lesson["deck"]
    assert all(tags == {"Exam::Interro_SVT_de_lundi"} for tags in _tags(anki).values())  # every note

    # Some of its cards only: the others lose the tag
    some = [{"lesson": lesson["id"], "cards": ids[:1]}]
    res = client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": some})
    assert res.json()["lessons"][0]["total"] == 1 and res.json()["lessons"][0]["in_anki"] == 1
    tagged = [i for i, tags in _tags(anki).items() if tags]
    assert len(tagged) == 1 and anki.notes[tagged[0]]["fields"]["Front"] == lesson["cards"][0]["front"]

    # Renamed: the tag follows
    renamed = {**INTERRO, "name": "Brevet blanc", "lessons": [{"lesson": lesson["id"]}]}
    res = client.put("/api/exams/interro-svt", json=renamed)
    assert res.json()["tag"] == "Exam::Brevet_blanc"
    assert all(tags == {"Exam::Brevet_blanc"} for tags in _tags(anki).values())
    assert [e["name"] for e in client.get("/api/exams").json()] == ["Brevet blanc"]

    # Deleted: the notes stay, without the tag
    assert client.delete("/api/exams/interro-svt").json() == {"deleted": True, "anki": True}
    assert len(anki.notes) == len(ids) and not any(_tags(anki).values())
    assert client.delete("/api/exams/interro-svt").status_code == 404


def test_cards_sent_after_the_test_was_made_carry_its_tag(anki, client):
    lesson = extract_lesson(client)
    res = client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": [{"lesson": lesson["id"]}]})
    assert res.json()["lessons"][0]["in_anki"] == 0  # nothing in Anki yet
    _sent(client, lesson)
    assert anki.notes and all(tags == {"Exam::Interro_SVT_de_lundi"} for tags in _tags(anki).values())
    assert client.get("/api/exams").json()[0]["lessons"][0]["in_anki"] == len(lesson["cards"])
    # Sent again (a correction): the tag kept, not doubled
    _sent(client, lesson)
    assert all(n["tags"].count("Exam::Interro_SVT_de_lundi") == 1 for n in anki.notes.values())


def test_a_lesson_deleted_leaves_the_test_and_a_missing_one_is_skipped(anki, client):
    lesson, other = extract_lesson(client), extract_lesson(client)
    parts = [{"lesson": lesson["id"]}, {"lesson": other["id"]}, {"lesson": "2026-01-01-gone"}]
    view = client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": parts}).json()
    assert [p["lesson"] for p in view["lessons"]] == [lesson["id"], other["id"]]  # the missing one dropped
    client.delete(f"/api/lessons/{other['id']}")
    assert [p["lesson"] for p in client.get("/api/exams").json()[0]["lessons"]] == [lesson["id"]]
    assert exams.get("interro-svt").lessons[0].lesson == lesson["id"]


def test_anki_closed_the_test_is_saved_all_the_same(anki, client, monkeypatch):
    lesson = _sent(client, extract_lesson(client))
    monkeypatch.setattr(ankiconnect, "_transport", httpx.MockTransport(anki_unreachable))
    res = client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": [{"lesson": lesson["id"]}]})
    assert res.status_code == 200 and res.json()["anki"] is False  # saved; the tags at the next send
    assert exams.get("interro-svt") is not None
    assert client.delete("/api/exams/interro-svt").json() == {"deleted": True, "anki": False}


def test_changes_made_while_anki_was_closed_followed_once_it_opens(anki, client, monkeypatch):
    """Renamed, a lesson taken out, then deleted, with Anki closed: nothing lost, the old
    tag taken off once Anki can be reached (a change, or the tests listed)."""
    lesson, other = _sent(client, extract_lesson(client)), _sent(client, extract_lesson(client))
    both = [{"lesson": lesson["id"]}, {"lesson": other["id"]}]
    client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": both})
    assert all(tags == {"Exam::Interro_SVT_de_lundi"} for tags in _tags(anki).values())
    opened = ankiconnect._transport

    monkeypatch.setattr(ankiconnect, "_transport", httpx.MockTransport(anki_unreachable))
    renamed = {**INTERRO, "name": "Brevet blanc", "lessons": [{"lesson": lesson["id"]}]}
    assert client.put("/api/exams/interro-svt", json=renamed).json()["anki"] is False
    monkeypatch.setattr(ankiconnect, "_transport", opened)
    client.get("/api/exams")  # Anki open again: caught up
    own = {note for notes in lesson["anki_notes"].values() for note in notes.values()}
    assert {i: tags for i, tags in _tags(anki).items() if tags} == {i: {"Exam::Brevet_blanc"} for i in own}

    monkeypatch.setattr(ankiconnect, "_transport", httpx.MockTransport(anki_unreachable))
    assert client.delete("/api/exams/interro-svt").json()["anki"] is False
    monkeypatch.setattr(ankiconnect, "_transport", opened)
    client.get("/api/exams")
    assert not any(_tags(anki).values()) and exams.pending() == {}


def test_made_with_anki_closed_then_its_lesson_sent_then_renamed_closed(anki, client, monkeypatch):
    """The state Anki's notes had when the test was made is "nothing": a send tags them
    since. Renamed with Anki closed again: the old tag still taken off once it opens."""
    lesson = extract_lesson(client)
    opened = ankiconnect._transport
    monkeypatch.setattr(ankiconnect, "_transport", httpx.MockTransport(anki_unreachable))
    client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": [{"lesson": lesson["id"]}]})
    monkeypatch.setattr(ankiconnect, "_transport", opened)
    _sent(client, lesson)  # its notes tagged as they are sent
    assert all(tags == {"Exam::Interro_SVT_de_lundi"} for tags in _tags(anki).values())

    monkeypatch.setattr(ankiconnect, "_transport", httpx.MockTransport(anki_unreachable))
    renamed = {**INTERRO, "name": "Brevet blanc", "lessons": [{"lesson": lesson["id"]}]}
    client.put("/api/exams/interro-svt", json=renamed)
    monkeypatch.setattr(ankiconnect, "_transport", opened)
    client.get("/api/exams")
    assert all(tags == {"Exam::Brevet_blanc"} for tags in _tags(anki).values())


def test_deleted_with_anki_closed_its_filtered_deck_goes_once_it_opens(anki, client, monkeypatch):
    lesson = _sent(client, extract_lesson(client))
    client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": [{"lesson": lesson["id"]}]})
    client.post("/api/exams/interro-svt/review", json={"deck": "Contrôle"})
    opened = ankiconnect._transport
    monkeypatch.setattr(ankiconnect, "_transport", httpx.MockTransport(anki_unreachable))
    assert client.delete("/api/exams/interro-svt").json() == {"deleted": True, "anki": False}
    monkeypatch.setattr(ankiconnect, "_transport", opened)
    client.get("/api/exams")
    assert "Contrôle" not in anki.decks and not any(_tags(anki).values())
    assert all(n["deckName"].startswith(lesson["deck"]) for n in anki.notes.values())  # back home
    assert exams.pending() == {}


def test_two_changes_with_anki_closed_the_first_state_kept(anki, client, monkeypatch):
    """Renamed twice with Anki closed: what Anki's notes have is the first name's tag, the one
    taken off once it opens (not the second's, never put on)."""
    lesson = _sent(client, extract_lesson(client))
    client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": [{"lesson": lesson["id"]}]})
    opened = ankiconnect._transport
    monkeypatch.setattr(ankiconnect, "_transport", httpx.MockTransport(anki_unreachable))
    for name in ("Brevet blanc", "Brevet blanc 2"):
        client.put("/api/exams/interro-svt", json={**INTERRO, "name": name, "lessons": [{"lesson": lesson["id"]}]})
    assert exams.pending()["interro-svt"]["Léa"].name == INTERRO["name"]  # the first state, kept
    monkeypatch.setattr(ankiconnect, "_transport", opened)
    client.get("/api/exams")
    assert all(tags == {"Exam::Brevet_blanc_2"} for tags in _tags(anki).values())


@pytest.mark.parametrize("closed", [True, False], ids=["Anki closed", "Paul's profile open"])
def test_a_change_waits_for_the_profile_that_has_the_notes(anki, client, monkeypatch, closed):
    """Léa's test made, renamed, then deleted while her profile isn't open; Paul's opened
    before hers: her notes still follow once hers is."""
    lesson = _sent(client, extract_lesson(client))
    opened = ankiconnect._transport

    def away():
        anki.profile = "Paul"
        if closed:
            monkeypatch.setattr(ankiconnect, "_transport", httpx.MockTransport(anki_unreachable))

    def back():
        """Paul's profile first, then Léa's."""
        monkeypatch.setattr(ankiconnect, "_transport", opened)
        client.get("/api/exams")
        assert exams.pending()  # still to follow, in Léa's
        anki.profile = "Léa"
        client.get("/api/exams")
        assert exams.pending() == {}

    whole = [{"lesson": lesson["id"]}]
    away()
    client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": whole})
    back()
    assert all(tags == {"Exam::Interro_SVT_de_lundi"} for tags in _tags(anki).values())
    away()
    client.put("/api/exams/interro-svt", json={**INTERRO, "name": "Brevet blanc", "lessons": whole})
    back()
    assert all(tags == {"Exam::Brevet_blanc"} for tags in _tags(anki).values())
    away()
    client.delete("/api/exams/interro-svt")
    back()
    assert not any(_tags(anki).values())


def test_changes_waiting_from_an_older_version_followed(anki, client):
    """exams.json as 1.2.1 wrote it: one state a test, whichever the profile."""
    lesson = _sent(client, extract_lesson(client))
    client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": [{"lesson": lesson["id"]}]})
    data = storage.read_json(exams._path())
    (was,) = data["exams"]
    now = {**was, "name": "Brevet blanc"}
    storage.write_json(exams._path(), {"format": 1, "exams": [now], "pending": {"interro-svt": was, "gone": None}})
    client.get("/api/exams")
    assert all(tags == {"Exam::Brevet_blanc"} for tags in _tags(anki).values())
    assert exams.pending() == {}


def test_a_lesson_imported_then_sent_again_gets_its_tests_tag(anki, client):
    """Its notes in Anki aren't known (imported from another installation): a test made then
    tags nothing; sending the lesson finds them, and tags them."""
    lesson = _sent(client, extract_lesson(client))
    lessons.set_anki_notes(lesson["id"], "Léa", {})
    client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": [{"lesson": lesson["id"]}]})
    assert not any(_tags(anki).values())
    count = len(anki.notes)
    _sent(client, lesson)
    assert len(anki.notes) == count  # its notes, not others
    assert all(tags == {"Exam::Interro_SVT_de_lundi"} for tags in _tags(anki).values())


@pytest.mark.parametrize("known", [True, False], ids=["sent from here", "imported"])
def test_sent_again_while_its_test_is_revised(anki, client, known):
    """Its cards stay in the test's filtered deck; the lesson's deck changed: they go to it."""
    lesson = _sent(client, extract_lesson(client))
    client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": [{"lesson": lesson["id"]}]})
    client.post("/api/exams/interro-svt/review", json={"deck": "Contrôle"})
    if not known:
        lessons.set_anki_notes(lesson["id"], "Léa", {})
    count = len(anki.notes)
    _sent(client, lesson)
    assert len(anki.notes) == count and "Contrôle" in anki.decks
    assert {n["deckName"] for n in anki.notes.values()} == {"Contrôle"}

    if not known:
        lessons.set_anki_notes(lesson["id"], "Léa", {})
    _sent(client, {**lesson, "deck": "Ailleurs"})
    assert len(anki.notes) == count and "Contrôle" in anki.decks  # the test's, made by the review: not ours to drop
    assert all(n["deckName"].startswith("Ailleurs") for n in anki.notes.values())


def test_two_tests_one_tag_refused(client):
    """Anki tells tags apart without their case: "Maths lundi" and "maths lundi" would be one."""
    assert client.put("/api/exams/a", json={**INTERRO, "name": "Maths lundi"}).status_code == 200
    refused = client.put("/api/exams/b", json={**INTERRO, "name": "maths  LUNDI"})
    assert refused.status_code == 400 and refused.json()["detail"]["code"] == "exams.same_name"
    assert client.put("/api/exams/a", json={**INTERRO, "name": "MATHS lundi"}).status_code == 200  # itself: fine


def test_refused(client):
    assert client.put("/api/exams/Interro SVT", json=INTERRO).status_code == 422  # not an id
    assert client.put("/api/exams/a", json={"name": ""}).status_code == 422
    assert client.put("/api/exams/a", json={**INTERRO, "date": "lundi"}).status_code == 422


def test_the_tag_and_the_deck_anki_studies_in():
    assert exams.tag_text("Interro SVT de lundi") == "Interro_SVT_de_lundi"
    assert exams.tag_text('Maths : "chapitre 3" *') == "Maths_chapitre_3"
    assert exams.tag_text("  ") == "exam"
    assert exams.common_deck(["SVT::Chapitre 1", "SVT::Chapitre 2::Trous"]) == "SVT"
    assert exams.common_deck(["Jules::5e::SVT", "jules::5e::Histoire"]) == "Jules::5e"
    assert exams.common_deck(["SVT", "Histoire"]) == ""  # no deck holds both: the search instead
    assert exams.common_deck([]) == ""


def test_revised_now_on_the_computer_in_a_filtered_deck(anki, client):
    lesson = _sent(client, extract_lesson(client))
    client.put("/api/exams/interro-svt", json={**INTERRO, "lessons": [{"lesson": lesson["id"]}]})
    res = client.post("/api/exams/interro-svt/review", json={"deck": "Contrôle : Interro SVT de lundi"})
    assert res.json() == {"deck": "Contrôle : Interro SVT de lundi", "count": len(lesson["cards"])}
    made = anki.filtered["Contrôle : Interro SVT de lundi"]
    assert made["searchQuery"] == '"tag:Exam::Interro\\_SVT\\_de\\_lundi"' and made["reschedule"] is True
    assert anki.shown == "Contrôle : Interro SVT de lundi"  # opened in Anki
    assert all(n["deckName"] == "Contrôle : Interro SVT de lundi" for n in anki.notes.values())
    assert exams.get("interro-svt").filtered_deck == "Contrôle : Interro SVT de lundi"

    # Asked again (more cards since): made anew, not twice; a hierarchy isn't made of the name
    res = client.post("/api/exams/interro-svt/review", json={"deck": " Contrôle::Interro  SVT "})
    assert res.json()["deck"] == "Contrôle Interro SVT" and "Contrôle : Interro SVT de lundi" not in anki.decks

    # The test deleted: its filtered deck too, the cards back in their decks
    assert client.delete("/api/exams/interro-svt").json() == {"deleted": True, "anki": True}
    assert "Contrôle Interro SVT" not in anki.decks
    assert all(n["deckName"].startswith(lesson["deck"]) for n in anki.notes.values())  # home (its subdecks)
    assert client.post("/api/exams/interro-svt/review", json={"deck": "x"}).status_code == 404
