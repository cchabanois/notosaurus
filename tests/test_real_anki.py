"""Against Anki's real engine (the `anki` package from PyPI, no Anki window).

- The add-on's bridge (anki_addon/bridge.py) on a real collection, driven by the
  Notosaurus server itself: what runs for add-on users.
- Importing the exported .apkg, twice.

Skipped when `anki` isn't installed: `pip install -r requirements-anki.txt`.
"""

import importlib.util
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from conftest import PHONE, fake_synthesize
from helpers import plain_image

anki_collection = pytest.importorskip("anki.collection")
from anki.import_export_pb2 import ImportAnkiPackageUpdateCondition  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ankiconnect, lessons, settings  # noqa: E402
from app.main import app  # noqa: E402
from app.routes.devices import DEVICE_COOKIE  # noqa: E402
from notosaurus_core import tts  # noqa: E402

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c63f8cfc0f00f00050201fe5b1ad9e70000000049454e44ae426082"
)
VOICE = "es-ES-ElviraNeural"
# Anki's default when importing: update a note if the imported one is newer
IF_NEWER = ImportAnkiPackageUpdateCondition.IMPORT_ANKI_PACKAGE_UPDATE_CONDITION_IF_NEWER


class FakeMainWindow:
    """What bridge.py uses from aqt.mw, around a real collection. run_on_main runs
    tasks one at a time on a single thread, like Anki's main thread."""

    def __init__(self, col, profile: str, profiles: list[str]) -> None:
        self.col = col
        self.main = ThreadPoolExecutor(max_workers=1, thread_name_prefix="anki-main")
        self.taskman = types.SimpleNamespace(run_on_main=self.main.submit)
        self.pm = types.SimpleNamespace(name=profile, profiles=lambda: profiles, sync_auth=lambda: None)
        self.resets = 0
        self.state = "deckBrowser"

    def reset(self) -> None:
        self.resets += 1

    def moveToState(self, state: str) -> None:
        self.state = state

    def on_sync_button_clicked(self) -> None:
        raise AssertionError("no sync without an AnkiWeb login")


def load_bridge(mw):
    """Import anki_addon/bridge.py with aqt replaced by the fake main window."""
    aqt = types.ModuleType("aqt")
    aqt.mw = mw
    qt = types.ModuleType("aqt.qt")
    qt.QTimer = types.SimpleNamespace(singleShot=lambda ms, fn: threading.Timer(ms / 1000, fn).start())
    sys.modules.update({"aqt": aqt, "aqt.qt": qt})
    spec = importlib.util.spec_from_file_location("notosaurus_bridge", Path("anki_addon/bridge.py"))
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    return bridge


@pytest.fixture
def col(tmp_path):
    (tmp_path / "anki").mkdir()
    collection = anki_collection.Collection(str(tmp_path / "anki" / "collection.anki2"))
    yield collection
    collection.close()


@pytest.fixture
def notosaurus(tmp_path, monkeypatch):
    monkeypatch.setenv("NOTOSAURUS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("NOTOSAURUS_LLM", "fake")
    monkeypatch.setattr(tts, "_synthesize", fake_synthesize)
    with TestClient(app, base_url=PHONE) as client:
        client.cookies.set(DEVICE_COOKIE, settings.device_token())  # a paired phone
        yield client


@pytest.fixture
def bridged(col, notosaurus, monkeypatch):
    """Notosaurus → the add-on's bridge → the real collection, with "Léa" open."""
    mw = FakeMainWindow(col, "Léa", ["Léa", "Paul"])
    bridge = load_bridge(mw).Bridge()
    bridge.start()
    monkeypatch.setenv("NOTOSAURUS_ANKICONNECT_URL", bridge.url)
    monkeypatch.setenv("NOTOSAURUS_ANKICONNECT_KEY", bridge.key)
    # Reached for real, over the `offline` fixture's closed AnkiConnect: this bridge is the test's own
    monkeypatch.setattr(ankiconnect, "_transport", None)
    yield notosaurus, mw
    bridge.stop()
    mw.main.shutdown()
    for name in ("aqt", "aqt.qt"):
        sys.modules.pop(name, None)


def extract(client) -> dict:
    res = client.post(
        "/api/extract",
        files=[("images", ("page-1.png", PNG, "image/png"))],
        data={"prompt": "FR → ES", "voice": VOICE},
    )
    assert res.status_code == 201, res.text
    return res.json()


def fields(col, note_id) -> dict:
    return dict(col.get_note(note_id).items())


def test_bridge_on_a_real_collection(bridged, col):
    client, mw = bridged
    # The add-on knows the profile isn't logged in to AnkiWeb
    assert client.get("/api/anki/status").json() == {"available": True, "version": 6, "profile": "Léa", "sync": False}

    lesson = extract(client)
    assert lesson["owner"] == "Léa"  # the bridge reported the open profile
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    res = client.post("/api/anki/send", json=body).json()
    cards = [c for c in lesson["cards"] if c["front"].strip() and c["back"].strip()]
    assert (res["added"], res["updated"], res["audio_failures"]) == (len(cards), 0, 0)
    # Not logged in to AnkiWeb: no sync tried (no warning at each send, no login dialog)
    assert (res["synced"], res["sync_error"], res["sync_skipped"]) == (False, None, True)

    # What landed in the collection
    (note_type,) = [m for m in col.models.all_names_and_ids() if m.name.startswith("Notosaurus")]
    model = col.models.get(note_type.id)
    assert [f["name"] for f in model["flds"]] == [
        "Front",
        "Back",
        "Info",
        "Audio",
        "FrontAudio",
        "Explanation",
        "Mnemonic",
        "Picture",
        "BackPicture",
        "Id",
        "Source",
    ]
    note_ids = col.find_notes(f'"note:{note_type.name}"')
    assert len(note_ids) == len(cards)
    decks = {col.decks.name(col.get_note(n).cards()[0].did) for n in note_ids}
    assert decks == {f"{lesson['deck']}::{c['subdeck']}" if c["subdeck"] else lesson["deck"] for c in cards}
    mother = next(n for n in note_ids if fields(col, n)["Front"] == "la mère")
    audio = fields(col, mother)["Audio"]
    assert audio == f"[sound:{tts.filename('la madre', VOICE)}]"
    assert (Path(col.media.dir()) / tts.filename("la madre", VOICE)).read_bytes() == b"ID3fake mp3 la madre"

    # Sent again, corrected: the note is updated, not duplicated
    corrected = [{**c, "back": "la mamá"} if c["front"] == "la mère" else c for c in lesson["cards"]]
    res = client.post("/api/anki/send", json={**body, "cards": corrected}).json()
    assert (res["added"], res["updated"]) == (0, len(cards))
    assert len(col.find_notes(f'"note:{note_type.name}"')) == len(cards)
    assert fields(col, mother)["Back"] == "la mamá"

    # The decks it now holds, offered for the next lessons
    assert set(decks) <= set(client.get("/api/decks").json())

    # Anki's profiles, for the owner picker in the settings
    assert client.post("/api/admin/password", json={"new": "secret-pw"}).status_code == 204
    listing = client.get("/api/admin/lessons", headers={"X-Admin-Password": "secret-pw"}).json()
    assert listing["profiles"] == ["Léa", "Paul"]

    # Profile screen (no collection open): refused with a clear error
    mw.col = None
    assert client.get("/api/anki/status").json()["profile"] is None
    res = client.post("/api/anki/send", json=body)
    assert res.json()["detail"]["code"] == "anki.no_profile"


def test_apkg_import_then_reimport_updates(notosaurus, col, tmp_path):
    lesson = extract(notosaurus)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}

    def import_apkg(cards):
        res = notosaurus.post("/api/export", json={**body, "cards": cards})
        assert res.status_code == 200
        path = tmp_path / "lesson.apkg"
        path.write_bytes(res.content)
        request = anki_collection.ImportAnkiPackageRequest(
            package_path=str(path),
            options=anki_collection.ImportAnkiPackageOptions(
                with_scheduling=False,
                merge_notetypes=True,
                update_notes=IF_NEWER,
                update_notetypes=IF_NEWER,
            ),
        )
        return col.import_anki_package(request).log

    cards = [c for c in lesson["cards"] if c["front"].strip() and c["back"].strip()]
    assert len(import_apkg(lesson["cards"]).new) == len(cards)
    assert col.note_count() == len(cards)
    mother = col.find_notes('"Front:la mère"')
    assert len(mother) == 1
    assert (Path(col.media.dir()) / tts.filename("la madre", VOICE)).is_file()  # sounds imported

    # The corrected lesson, imported again: same notes (stable GUIDs), new back
    corrected = [{**c, "back": "la mamá"} if c["front"] == "la mère" else c for c in lesson["cards"]]
    time.sleep(1.1)  # notes are dated to the second: a later export is newer
    log = import_apkg(corrected)
    assert (len(log.new), len(log.updated)) == (0, len(cards))
    assert col.note_count() == len(cards)
    assert fields(col, mother[0])["Back"] == "la mamá"


def test_a_test_to_prepare_revised_in_a_filtered_deck(bridged, col):
    """The add-on's bridge makes the test's filtered deck of its tagged cards and shows it,
    as AnkiConnect does: "Revise now in Anki" from the computer."""
    import asyncio

    from app import ankiconnect

    client, mw = bridged
    lesson = extract(client)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    added = client.post("/api/anki/send", json=body).json()["added"]
    tag = f"notosaurus::{lesson['id']}"
    assert asyncio.run(ankiconnect.filtered_deck("Contrôle : Espagnol", tag)) == added
    deck = col.decks.by_name("Contrôle : Espagnol")
    assert deck["dyn"] and len(col.find_cards('"deck:Contrôle : Espagnol"')) == added
    assert mw.state == "overview" and col.decks.current()["name"] == "Contrôle : Espagnol"

    # Made again: the deck emptied first (its cards home), then filled
    assert asyncio.run(ankiconnect.filtered_deck("Contrôle : Espagnol", tag)) == added
    asyncio.run(ankiconnect.drop_deck("Contrôle : Espagnol"))
    assert col.decks.by_name("Contrôle : Espagnol") is None
    assert not col.find_cards("deck:filtered")


def test_diagram_lesson_on_a_real_collection(bridged, col):
    client, _ = bridged
    res = client.post(
        "/api/extract", files=[("images", ("p.jpg", plain_image(800, 600), "image/jpeg"))], data={"prompt": "Le schéma"}
    )
    lesson = res.json()
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "lesson_id": lesson["id"]}
    assert client.post("/api/anki/send", json=body).json()["added"] == 3

    (note_type,) = [m for m in col.models.all_names_and_ids() if m.name.startswith("Notosaurus labels")]
    note_ids = col.find_notes(f'"note:{note_type.name}"')
    first = fields(col, min(note_ids))
    image = first["Image"].split('"')[1]
    assert first["Id"] == f"{lesson['id']}:1:1"
    assert (Path(col.media.dir()) / image).stat().st_size > 1000  # the diagram, shared by its 3 cards
    assert {fields(col, n)["Image"] for n in note_ids} == {first["Image"]}

    # A mask moved in the review: the same notes, updated with new images
    lesson["cards"][0]["mask"]["box"] = [0.15, 0.1, 0.4, 0.2]
    res = client.post("/api/anki/send", json={**body, "cards": lesson["cards"]}).json()
    assert (res["added"], res["updated"]) == (0, 3)
    assert col.find_notes(f'"note:{note_type.name}"') == note_ids
    moved = fields(col, min(note_ids))
    assert moved["Image"] == first["Image"]  # one image per diagram
    assert moved["Masks"] != first["Masks"]


def test_picture_lesson_on_a_real_collection(bridged, col, monkeypatch):
    from notosaurus_core import pictures

    async def draw(s, subject):
        return plain_image(600, 600, "orange", "PNG")

    monkeypatch.setattr(pictures, "draw", draw)
    client, _ = bridged
    lesson = client.post("/api/extract", data={"prompt": "recto : image du mot"}).json()
    cards = client.post(f"/api/lessons/{lesson['id']}/pictures", json={"draw": True}).json()["lesson"]["cards"]
    body = {"deck": "Anglais", "cards": cards, "lesson_id": lesson["id"]}
    assert client.post("/api/anki/send", json=body).json()["added"] == 4

    # A picture is any card's: the four in the text note type, three with their picture
    (note_type,) = [m for m in col.models.all_names_and_ids() if m.name.startswith("Notosaurus front/back")]
    note_ids = sorted(col.find_notes(f'"note:{note_type.name}"'))
    pictured = [n for n in note_ids if fields(col, n)["Picture"]]
    assert (len(note_ids), len(pictured)) == (4, 3)  # the apple, the dog, the umbrella; "tomorrow" without
    first = fields(col, pictured[0])
    assert first["Id"] == cards[0]["id"] and first["Front"] == "Comment dit-on en anglais ?"
    assert (Path(col.media.dir()) / cards[0]["picture"]).is_file()

    # Same front on every picture card: sent again, updated through the card ids, not duplicated
    res = client.post("/api/anki/send", json=body).json()
    assert (res["added"], res["updated"]) == (0, 4)
    assert sorted(col.find_notes(f'"note:{note_type.name}"')) == note_ids


def test_cloze_lesson_on_a_real_collection(bridged, col, tmp_path):
    client, _ = bridged
    lesson = client.post("/api/extract", data={"prompt": "Texte à trous"}).json()
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "lesson_id": lesson["id"]}
    assert client.post("/api/anki/send", json=body).json()["added"] == 3

    (note_type,) = [m for m in col.models.all_names_and_ids() if m.name == "Notosaurus cloze (audio) v3"]
    assert col.models.get(note_type.id)["type"] == 1  # a real cloze note type
    note_ids = sorted(col.find_notes(f'"note:{note_type.name}"'))
    # Anki makes one card per gap number: c1 and c2, c1 and c2, c1 (twice)
    assert [len(col.get_note(n).cards()) for n in note_ids] == [2, 2, 1]
    question = col.get_note(note_ids[0]).cards()[0].question()
    assert ">[...]</span> avec la prise de" in question and ">la Bastille</span>" in question  # c1 hidden

    # Imported as a package too: the same note type, the same cards
    res = client.post("/api/export", json=body)
    path = tmp_path / "cloze.apkg"
    path.write_bytes(res.content)
    other = anki_collection.Collection(str(tmp_path / "anki" / "other.anki2"))
    try:
        other.import_anki_package(
            anki_collection.ImportAnkiPackageRequest(
                package_path=str(path),
                options=anki_collection.ImportAnkiPackageOptions(
                    with_scheduling=False, merge_notetypes=True, update_notes=IF_NEWER, update_notetypes=IF_NEWER
                ),
            )
        )
        assert other.card_count() == 5
    finally:
        other.close()


def test_typed_answer_and_dictation_on_a_real_collection(bridged, col):
    client, _ = bridged
    lesson = extract(client)
    body = {**lesson, "voice": VOICE, "typing": True, "dictation": True, "lesson_id": lesson["id"]}
    res = client.post("/api/anki/send", json=body).json()
    cards = [c for c in lesson["cards"] if c["front"].strip() and c["back"].strip()]
    assert res["added"] == len(cards)

    (note_type,) = [m for m in col.models.all_names_and_ids() if m.name.startswith("Notosaurus")]
    assert note_type.name == "Notosaurus front/back typed + dictation (audio) v3"
    mother = col.find_notes('"Front:la mère"')
    recto, dictation = col.get_note(mother[0]).cards()  # a dictation card on top of the usual one
    assert "[[type:Back]]" in recto.question() and "[[type:Back]]" in recto.answer()  # Anki's box, then its check
    assert "la mère" not in dictation.question()  # only heard
    assert "[anki:play:q:0]" in dictation.question() and "[[type:Back]]" in dictation.question()  # heard, typed
    assert dictation.question_av_tags()[0].filename == tts.filename("la madre", VOICE)
    assert "la mère" in dictation.answer()


def test_deleting_a_lesson_deletes_its_notes(bridged, col):
    client, _ = bridged
    lesson = extract(client)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    assert client.post("/api/anki/send", json=body).json()["added"] == 6
    tag = f"notosaurus::{lesson['id']}"
    assert len(col.find_notes(f'"tag:{tag}"')) == 6

    # A note sent before notes had the lesson's tag, and one of the user's own in the deck
    mother = col.find_notes('"Front:la mère"')[0]
    col.tags.bulk_remove([mother], tag)
    own = col.new_note(col.models.by_name("Basic"))
    own["Front"], own["Back"] = "mine", "mine"
    col.add_note(own, col.decks.id(lesson["deck"]))

    # Sent again: the older note gets the tag back
    client.post("/api/anki/send", json=body)
    assert mother in col.find_notes(f'"tag:{tag}"')
    col.tags.bulk_remove([mother], tag)

    url = f"/api/lessons/{lesson['id']}"
    assert client.get(f"{url}/anki-notes").json() == {"available": True, "count": 6}
    assert client.delete(f"{url}?anki=true").json()["anki_deleted"] == 6
    assert col.find_notes("") == [own.id]  # only the user's note is left
    decks = {d.name for d in col.decks.all_names_and_ids()}
    assert lesson["deck"] in decks  # it still holds the user's note
    assert not any(d.startswith(lesson["deck"] + "::") for d in decks)  # the emptied subdecks are gone

    # Another lesson, alone in its decks: they all go, the parent "Espagnol" too once empty
    col.remove_notes([own.id])
    lesson = extract(client)
    body = {"deck": "Espagnol::Leçon 6", "cards": lesson["cards"], "lesson_id": lesson["id"]}
    client.post("/api/anki/send", json=body)
    client.put(f"/api/lessons/{lesson['id']}", json=body)
    assert client.delete(f"/api/lessons/{lesson['id']}?anki=true").json()["anki_deleted"] == 6
    assert {d.name for d in col.decks.all_names_and_ids()} == {"Default"}


def test_options_changed_after_a_send_keep_the_review_history(bridged, col):
    client, _ = bridged
    lesson = extract(client)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    client.post("/api/anki/send", json=body)
    (mother,) = col.find_notes('"Front:la mère"')
    (card,) = col.get_note(mother).cards()
    card.type = card.queue = 2  # reviewed: due in 12 days, after 5 reviews
    card.ivl, card.reps, card.due = 12, 5, col.sched.today + 12
    col.update_card(card)
    notes_before = sorted(col.find_notes(""))

    def cards():
        note = col.get_note(mother)
        return note.note_type()["name"], {c.template()["name"]: c for c in note.cards()}

    # Reverse card and dictation switched on: same notes, new cards, the history kept
    res = client.post("/api/anki/send", json={**body, "reverse": True, "dictation": True}).json()
    assert (res["added"], res["converted"]) == (0, 6)
    assert sorted(col.find_notes("")) == notes_before
    name, by_template = cards()
    assert name == "Notosaurus front/back + reverse + dictation (audio) v3"
    assert set(by_template) == {"Front → Back", "Back → Front", "Dictation"}
    recto = by_template["Front → Back"]
    assert (recto.id, recto.ivl, recto.reps) == (card.id, 12, 5)
    dictation_id = by_template["Dictation"].id

    # Reverse card switched off again: only that card goes, the others stay as they were
    res = client.post("/api/anki/send", json={**body, "dictation": True}).json()
    assert res["converted"] == 6
    name, by_template = cards()
    assert name == "Notosaurus front/back + dictation (audio) v3"
    assert set(by_template) == {"Front → Back", "Dictation"}  # matched by name, not by position
    assert (by_template["Front → Back"].id, by_template["Front → Back"].ivl) == (card.id, 12)
    assert by_template["Dictation"].id == dictation_id


def test_notes_of_an_older_note_type_version_moved_with_their_history(bridged, col):
    """A lesson's notes in the note type as 1.0.0 named it (in French, its card "Recto →
    Verso"): sent again, the same notes move to today's version, their cards and review
    history kept (the phone, which can't add a field, makes today's version: both meet there)."""
    client, _ = bridged
    lesson = extract(client)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    client.post("/api/anki/send", json=body)
    (mother,) = col.find_notes('"Front:la mère"')
    (card,) = col.get_note(mother).cards()
    card.type = card.queue = 2  # reviewed: due in 12 days, after 5 reviews
    card.ivl, card.reps, card.due = 12, 5, col.sched.today + 12
    col.update_card(card)
    today = col.get_note(mother).note_type()
    name = today["name"]
    today["name"] = "Notosaurus recto/verso (audio)"  # as 1.0.0 made it
    (template,) = today["tmpls"]
    template["name"] = "Recto → Verso"
    col.models.update_dict(today)
    notes_before = sorted(col.find_notes(""))

    res = client.post("/api/anki/send", json=body).json()
    assert (res["added"], res["converted"]) == (0, 6)
    assert sorted(col.find_notes("")) == notes_before
    note = col.get_note(mother)
    assert note.note_type()["name"] == name == "Notosaurus front/back (audio) v3"
    (moved,) = note.cards()
    assert (moved.id, moved.ivl, moved.reps, moved.template()["name"]) == (card.id, 12, 5, "Front → Back")


def test_the_lessons_deck_changed_on_a_real_collection(bridged, col):
    """Sent again to another deck: the same notes and cards move, their history kept; the
    decks left empty go."""
    client, _ = bridged
    lesson = extract(client)
    body = {"deck": "Espagnol::Leçon 5", "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    client.post("/api/anki/send", json=body)
    (mother,) = col.find_notes('"Front:la mère"')
    (card,) = col.get_note(mother).cards()
    card.type = card.queue = 2  # reviewed: due in 12 days, after 5 reviews
    card.ivl, card.reps, card.due = 12, 5, col.sched.today + 12
    col.update_card(card)
    notes_before = sorted(col.find_notes(""))

    res = client.post("/api/anki/send", json={**body, "deck": "Espagnol::5ème::Leçon 5"}).json()
    assert (res["added"], res["moved"]) == (0, len(notes_before))
    assert sorted(col.find_notes("")) == notes_before
    moved = col.get_card(card.id)
    assert col.decks.name(moved.did).startswith("Espagnol::5ème::Leçon 5")
    assert (moved.ivl, moved.reps) == (12, 5)
    names = {d.name for d in col.decks.all_names_and_ids()}
    assert not [n for n in names if n.startswith("Espagnol::Leçon 5")]


def test_a_corrected_front_on_a_real_collection(bridged, col):
    """A card's front corrected after a send: the same note and card, updated, history kept."""
    client, _ = bridged
    lesson = extract(client)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    client.post("/api/anki/send", json=body)
    (mother,) = col.find_notes('"Front:la mère"')
    (card,) = col.get_note(mother).cards()
    card.type = card.queue = 2
    card.ivl, card.reps, card.due = 12, 5, col.sched.today + 12
    col.update_card(card)
    count = len(col.find_notes(""))

    cards = [{**c, "front": "la maman"} if c["front"] == "la mère" else c for c in lesson["cards"]]
    res = client.post("/api/anki/send", json={**body, "cards": cards}).json()
    assert res["added"] == 0 and len(col.find_notes("")) == count
    assert col.get_note(mother)["Front"] == "la maman"
    kept = col.get_card(card.id)
    assert (kept.ivl, kept.reps) == (12, 5)


def test_figure_lesson_on_a_real_collection(bridged, col):
    client, _ = bridged
    lesson = client.post("/api/extract", data={"prompt": "Le triangle rectangle (géométrie)"}).json()
    cards = client.post(f"/api/lessons/{lesson['id']}/pictures", json={"draw": True}).json()["lesson"]["cards"]
    body = {"deck": lesson["deck"], "cards": cards, "lesson_id": lesson["id"]}
    assert client.post("/api/anki/send", json=body).json()["added"] == 3
    svg = Path(col.media.dir()) / cards[0]["picture"]
    assert svg.suffix == ".svg" and svg.read_text(encoding="utf-8").startswith("<svg")  # in Anki's media, as sent
    (note_id,) = col.find_notes(f'"Id:{cards[0]["id"]}"')  # a text card, as any: its figure on the question
    assert col.models.get(col.get_note(note_id).mid)["name"].startswith("Notosaurus front/back")
    assert f'<img src="{cards[0]["picture"]}">' in col.get_note(note_id).cards()[0].question()

    # The tangent: its figure with the answer only
    tangent = next(c for c in cards if c["picture_on_back"])
    (note_id,) = col.find_notes(f'"Id:{tangent["id"]}"')
    card = col.get_note(note_id).cards()[0]
    image = f'<img src="{tangent["picture"]}">'
    assert image not in card.question() and image in card.answer()
    # Moved to the front in the review, sent again: the same note, its fields only (one note type)
    moved = [{**c, "picture_on_back": False} if c["id"] == tangent["id"] else c for c in cards]
    res = client.post("/api/anki/send", json={**body, "cards": moved}).json()
    assert (res["added"], res["converted"]) == (0, 0)
    assert image in col.get_note(note_id).cards()[0].question()


def test_multiple_choice_lesson_on_a_real_collection(bridged, col, tmp_path):
    client, _ = bridged
    lesson = client.post("/api/extract", data={"prompt": "QCM sur la Révolution"}).json()
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "lesson_id": lesson["id"]}
    assert client.post("/api/anki/send", json=body).json()["added"] == 4

    note_ids = sorted(col.find_notes('"note:Notosaurus multiple choice (audio) v3"'))
    card = col.get_note(note_ids[0]).cards()[0]
    assert "<li>1789</li>" in card.question() and 'class="right"' not in card.question()  # none marked
    assert '<li class="right">1789</li>' in card.answer()
    # Sent again after an edit: the same notes, updated
    lesson["cards"][0]["choices"] = ["1715", "1799"]
    body["cards"] = lesson["cards"]
    assert client.post("/api/anki/send", json=body).json()["updated"] == 4
    assert "1804" not in col.get_note(note_ids[0]).cards()[0].question()

    # Imported as a package too
    path = tmp_path / "quiz.apkg"
    path.write_bytes(client.post("/api/export", json=body).content)
    other = anki_collection.Collection(str(tmp_path / "anki" / "other.anki2"))
    try:
        other.import_anki_package(
            anki_collection.ImportAnkiPackageRequest(
                package_path=str(path),
                options=anki_collection.ImportAnkiPackageOptions(
                    with_scheduling=False, merge_notetypes=True, update_notes=IF_NEWER, update_notetypes=IF_NEWER
                ),
            )
        )
        assert other.card_count() == 4
    finally:
        other.close()


def test_note_types_brought_up_to_date_on_a_real_collection(bridged, col, tmp_path):
    """A note type an older Notosaurus made (the 1.0.0's: no picture's fields): its templates
    and CSS replaced, the fields it lacked added at the end, its notes kept, at the next send
    (the add-on's bridge)."""
    client, _ = bridged
    lesson = extract(client)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    client.post("/api/anki/send", json=body)
    (note_type,) = [m for m in col.models.all_names_and_ids() if m.name.startswith("Notosaurus")]
    # As an older Notosaurus left it: other CSS, another answer, no "Info" field, and none of a
    # picture's (the 1.0.0's)
    model = col.models.get(note_type.id)
    model["css"] = ".card { font-size: 20px; }"
    model["tmpls"][0]["afmt"] = "{{FrontSide}}<hr id=answer>{{Back}}"
    for name in ("Info", "Picture", "BackPicture", "Id", "Source"):
        col.models.remove_field(model, next(f for f in model["flds"] if f["name"] == name))
    col.models.update_dict(model)
    count = len(col.find_notes(f'"note:{note_type.name}"'))

    res = client.post("/api/anki/send", json=body).json()
    assert (res["note_types_updated"], res["restructured"]) == (1, [note_type.name])
    model = col.models.get(note_type.id)
    assert "Notosaurus note type, version" in model["css"] and "{{Info}}" in model["tmpls"][0]["afmt"]
    assert [f["name"] for f in model["flds"]] == [
        "Front",
        "Back",
        "Audio",
        "FrontAudio",
        "Explanation",
        "Mnemonic",
        "Info",
        "Picture",
        "BackPicture",
        "Id",
        "Source",
    ]  # added at the end, in the note type's order
    assert len(col.find_notes(f'"note:{note_type.name}"')) == count  # the notes kept, none added
    assert client.post("/api/anki/send", json=body).json()["note_types_updated"] == 0  # up to date now

    # With .apkg files alone, the next package brings an older note type up to date
    # (Anki's "update note types if newer"; the package's note type has a fixed id)
    path = tmp_path / "lesson.apkg"
    path.write_bytes(client.post("/api/export", json=body).content)
    other = anki_collection.Collection(str(tmp_path / "anki" / "apkg-only.anki2"))
    try:

        def import_package():
            options = anki_collection.ImportAnkiPackageOptions(
                with_scheduling=False, merge_notetypes=True, update_notes=IF_NEWER, update_notetypes=IF_NEWER
            )
            other.import_anki_package(anki_collection.ImportAnkiPackageRequest(package_path=str(path), options=options))

        import_package()
        (imported,) = [m for m in other.models.all_names_and_ids() if m.name.startswith("Notosaurus")]
        older = other.models.get(imported.id)
        older["css"] = ".card { font-size: 20px; }"  # as an older Notosaurus made it
        other.models.update_dict(older)
        time.sleep(1.1)  # the next package made later, to the second
        path.write_bytes(client.post("/api/export", json=body).content)
        import_package()
        assert "Notosaurus note type, version" in other.models.get(imported.id)["css"]
    finally:
        other.close()


@pytest.mark.parametrize("first", ["send", "apkg"])
def test_a_direct_send_and_a_package_make_the_same_notes(bridged, col, tmp_path, monkeypatch, first):
    """Sent directly, then imported as a .apkg (or the other way round): the same note
    type and the same notes, updated, never twice (the bridge takes the package's ids)."""
    monkeypatch.setenv("NOTOSAURUS_EMBEDDED", "1")  # as the add-on starts the server
    client, _ = bridged
    lesson = extract(client)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    corrected = {**body, "cards": [{**c, "back": c["back"] + " !"} for c in lesson["cards"]]}
    path = tmp_path / "lesson.apkg"

    def send(b):
        assert client.post("/api/anki/send", json=b).status_code == 200

    def import_package(b):
        time.sleep(1.1)  # the package newer than what's in the collection, to the second
        path.write_bytes(client.post("/api/export", json=b).content)
        options = anki_collection.ImportAnkiPackageOptions(
            with_scheduling=False, merge_notetypes=True, update_notes=IF_NEWER, update_notetypes=IF_NEWER
        )
        col.import_anki_package(anki_collection.ImportAnkiPackageRequest(package_path=str(path), options=options))

    (send if first == "send" else import_package)(body)
    count = col.note_count()
    (import_package if first == "send" else send)(corrected)
    assert col.note_count() == count  # nothing twice
    types = [m.name for m in col.models.all_names_and_ids() if m.name.startswith("Notosaurus")]
    assert len(types) == 1, types
    backs = {fields(col, n)["Back"] for n in col.find_notes("deck:*")}
    assert all(b.endswith(" !") for b in backs if b)  # the second one updated them


def test_a_tests_tag_put_on_then_taken_off_through_the_bridge(bridged, col):
    """The tests to prepare through the add-on (addTags, removeTags) on a real collection:
    the tag on the lesson's notes, then off when the lesson leaves the test, the parent's
    own tags kept."""
    client, _ = bridged
    lesson = extract(client)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    client.post("/api/anki/send", json=body)
    notes = list(col.find_notes(f'"tag:notosaurus::{lesson["id"]}"'))
    assert notes
    col.tags.bulk_add(notes[:1], "mine")  # the parent's own

    exam = {"name": "Interro de lundi", "lessons": [{"lesson": lesson["id"]}]}
    assert client.put("/api/exams/interro", json=exam).json()["anki"] is True
    assert all("Exam::Interro_de_lundi" in col.get_note(n).tags for n in notes)

    assert client.put("/api/exams/interro", json={**exam, "lessons": []}).json()["anki"] is True  # removeTags
    assert not any("Exam::Interro_de_lundi" in col.get_note(n).tags for n in notes)
    assert "mine" in col.get_note(notes[0]).tags


@pytest.mark.parametrize("known", [True, False], ids=["sent from here", "imported"])
def test_sent_again_while_its_test_is_revised(bridged, col, known):
    """The lesson's cards stay in the test's filtered deck, in their session."""
    client, _ = bridged
    lesson = extract(client)
    body = {"deck": lesson["deck"], "cards": lesson["cards"], "voice": VOICE, "lesson_id": lesson["id"]}
    added = client.post("/api/anki/send", json=body).json()["added"]
    client.put("/api/exams/e1", json={"name": "Interro", "lessons": [{"lesson": lesson["id"]}]})
    assert client.post("/api/exams/e1/review", json={"deck": "Revision"}).json()["count"] == added

    def session():
        return [(c.id, c.odid, c.queue, c.due) for c in map(col.get_card, sorted(col.find_cards("deck:filtered")))]

    if not known:  # its notes found by its tag
        lessons.set_anki_notes(lesson["id"], "Léa", {})
    before = session()
    res = client.post("/api/anki/send", json=body).json()
    assert (res["added"], res["updated"], res["moved"]) == (0, added, 0)
    assert len(before) == added and session() == before

    # The lesson's deck changed: its cards go there, not added again, their schedule their own
    res = client.post("/api/anki/send", json={**body, "deck": "Ailleurs"}).json()
    assert (res["added"], res["updated"], res["moved"]) == (0, added, added)
    assert session() == [] and len(col.find_cards('"deck:Ailleurs"')) == added
    assert all(c.odid == 0 and c.due > 0 for c in map(col.get_card, col.find_cards("")))
