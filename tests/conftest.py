"""Fixtures shared by the tests: no outside service reached (every test), a paired phone
on fresh data, the demo AI (fake provider), TTS and AnkiConnect faked, and an in-memory
AnkiConnect (FakeAnki)."""

import base64
import json
import re

import edge_tts
import httpx
import pytest
from fastapi.testclient import TestClient
from helpers import sounds_ahead_gone

from app import ankiconnect, lessons, settings, sounds
from app.attempts import Attempts
from app.main import app
from app.routes import admin as admin_routes
from app.routes.devices import DEVICE_COOKIE
from notosaurus_core import figures_typst, prices, stock, tts
from notosaurus_core.providers import gemini_cache

synthesized = []


async def fake_synthesize(text, voice, path, rate):
    if "ÉCHEC" in text:
        raise RuntimeError("network down")
    synthesized.append(text)
    path.write_bytes(b"ID3fake mp3 " + text.encode())


# Public model prices (OpenRouter's list), per token: no network in the tests
PRICES = {
    "openai/gpt-6.1-sol": ("0.000002", "0.00001"),
    "google/gemini-3.8-flash": ("0.00000075", "0.00000375"),
    "anthropic/claude-sonnet-4.6": ("0.000003", "0.000015"),
}
# An image model: its pictures' tokens at their own price
IMAGE_PRICES = {"google/gemini-3.1-flash-image": ("0.0000005", "0.000003", "0.00006")}


def model_list(request):
    data = [{"id": i, "pricing": {"prompt": p, "completion": c}} for i, (p, c) in PRICES.items()]
    data += [
        {"id": i, "pricing": {"prompt": p, "completion": c, "image_output": o}} for i, (p, c, o) in IMAGE_PRICES.items()
    ]
    return httpx.Response(200, json={"data": data})


def anki_unreachable(request):
    raise httpx.ConnectError("refused")


class Unreachable:
    """A service no test may reach unless it fakes it: refused loudly, and each request
    kept, since the code asking may well swallow the error (a picture source that fails
    leaves the others)."""

    def __init__(self, name: str):
        self.name, self.asked = name, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        raise AssertionError(f"a test reached {self.name} ({request.url}): fake it")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No outside service reached by any test, the page tests' server included (it runs
    in this process): the free pictures' sources refuse (and fail the test), AnkiConnect
    is closed, OpenRouter's prices are a fixed list, edge-tts's voices can't be listed (as
    without network: tts.voices fails, tts.voice_for falls back on its preferred voices). A
    test fakes any of them over this; the pictures' answers and the voices kept by another
    test are never seen."""
    pictures = Unreachable("the free pictures' sources (stock)")
    monkeypatch.setattr(stock, "_transport", httpx.MockTransport(pictures))
    monkeypatch.setattr(stock, "_cache", {})
    monkeypatch.setattr(ankiconnect, "_transport", httpx.MockTransport(anki_unreachable))
    monkeypatch.setattr(prices, "_transport", httpx.MockTransport(model_list))
    monkeypatch.setattr(edge_tts, "list_voices", no_voices)
    monkeypatch.setattr(tts, "_voices", None)
    monkeypatch.setattr(gemini_cache, "_KEPT", {})
    yield pictures
    assert not pictures.asked, f"a test reached {pictures.name}: {[str(r.url) for r in pictures.asked]}"


async def no_voices(*args, **kwargs):
    raise httpx.ConnectError("edge-tts unreachable in the tests: fake tts.voices")


@pytest.fixture(autouse=True)
def no_state_left():
    """Nothing a test leaves in the server's memory seen by the next: the lessons being
    edited (lessons.edit's count) start empty, and no sound made ahead is still waiting
    or running once a test is done (each stopped with its server: sounds.stop)."""
    lessons._editing.clear()
    yield
    # A page test's are cancelled from its thread (stop_sounds_ahead), and any started after (a
    # last save as the page closed): gone a moment later
    assert sounds_ahead_gone(), f"sounds made ahead still waiting: {list(sounds._jobs)}"


@pytest.fixture(autouse=True)
def typst_unhurried(monkeypatch):
    """Typst given a minute per figure, not production's COMPILE_S: well above a figure
    compiled on its own, a figure that compiles timed out all the same with every core's
    tests and a browser at once (a flaky test). The cut itself: tests/figures/test_typst.py."""
    monkeypatch.setattr(figures_typst, "COMPILE_S", 60)


# Notosaurus answers only to an IP address or localhost (app/hosts.py), as phones and
# the computer itself reach it: never to TestClient's default "testserver"
PHONE = "http://192.168.1.20:8000"  # a phone on the Wi-Fi, by the computer's address
COMPUTER = "http://127.0.0.1:8000"


def on_the_computer(**kwargs) -> TestClient:
    """A client on the computer itself (no token needed; the add-on's settings)."""
    return TestClient(app, client=("127.0.0.1", 50000), base_url=COMPUTER, **kwargs)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("NOTOSAURUS_DATA", str(tmp_path / "data"))
    # No real AI service, whatever the computer's .env holds: a test that would reach one
    # fails here as on the CI, instead of passing (and paying) on a developer's computer
    for var in settings.ENV.values():
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NOTOSAURUS_LLM", "fake")
    monkeypatch.setattr(tts, "_synthesize", fake_synthesize)
    # No sound made ahead while a test runs, unless it says so (tests/test_sounds_ahead.py):
    # what a test sees synthesized is its own doing
    monkeypatch.setattr(sounds, "DELAY", 3600)
    # Never a real Anki, OpenRouter or picture source: the `offline` fixture (every test)
    monkeypatch.setattr(admin_routes, "attempts", Attempts())  # no wrong password left by another test
    synthesized.clear()
    with TestClient(app, base_url=PHONE) as c:
        c.cookies.set(DEVICE_COOKIE, settings.device_token())  # a paired phone
        yield c


PASSWORD = "secret-pw"  # 8 characters at least
ADMIN = {"X-Admin-Password": PASSWORD}


@pytest.fixture
def admin(client):
    assert client.get("/api/admin").json()["password_set"] is False
    assert client.post("/api/admin/password", json={"new": PASSWORD}).status_code == 204
    return client


def extract_lesson(client, n_photos=2, prompt="FR → ES") -> dict:
    """A lesson generated from n photos with the demo AI."""
    files = [("images", (f"p{i}.jpg", f"photo {i}".encode(), "image/jpeg")) for i in range(1, n_photos + 1)]
    return client.post("/api/extract", files=files, data={"prompt": prompt}).json()


SEND = {
    "deck": "Espagnol::Leçon 5",
    "cards": [
        {"front": "la mère", "back": "la madre", "subdeck": "Vocabulaire", "tags": ["famille proche"]},
        {"front": "<b>", "back": "el padre"},
    ],
    "voice": "es-ES-ElviraNeural",
}


CLOZE = {
    "deck": "Histoire",
    "voice": "es-ES-ElviraNeural",
    "cards": [
        {
            "id": "rev1",
            "front": "La Révolution commence en {{c1::1789}} avec la prise de {{c2::la Bastille}}.",
            "back": "",
        },
        {"id": "rev2", "front": "{{c1::Louis XVI}} est guillotiné en 1793.", "back": "place de la Révolution"},
        {"front": "la madre", "back": "la madre"},
    ],
}


# Bringing a note type up to date: AnkiConnect's actions, missing from an old one
MODEL_ACTIONS = {"modelStyling", "modelFieldNames", "modelTemplates", "modelFieldAdd", "modelTemplateAdd",
                 "modelTemplateRename", "updateModelTemplates", "updateModelStyling"}  # fmt: skip


def own_deck(note: dict) -> str:
    """A note's deck, its own when it's out in a filtered one: Anki's searches find it by both."""
    return note.get("home", note["deckName"])


class FakeAnki:
    """In-memory AnkiConnect, enough for Notosaurus's calls."""

    def __init__(self, fail_sync=False, profile="Léa", note_model=True):
        self.models, self.decks, self.media, self.notes = {}, {}, {}, {}
        self.filtered, self.shown = {}, None  # filtered decks made (name → params), the deck Anki shows
        self.profile = profile
        self.calls, self.keys, self.fail_sync = [], [], fail_sync
        self.note_model = note_model  # AnkiConnect recent enough for updateNoteModel

    def handle(self, request):
        body = json.loads(request.content)
        action, p = body["action"], body["params"]
        self.calls.append(action)
        self.keys.append(body.get("key"))
        result, error = None, None
        if action == "version":
            result = 6
        elif action == "getActiveProfile":
            result = self.profile
        elif action == "getProfiles":
            result = ["Léa", "Paul"]
        elif action == "modelNames":
            result = list(self.models)
        elif action == "createModel":
            self.models[p["modelName"]] = p
        elif action in MODEL_ACTIONS and not self.note_model:
            error = "unsupported action"  # an old AnkiConnect
        elif action == "modelStyling":
            result = {"css": self.models[p["modelName"]]["css"]}
        elif action == "modelFieldNames":
            result = list(self.models[p["modelName"]]["inOrderFields"])
        elif action == "modelTemplates":
            result = {
                t["Name"]: {"Front": t["Front"], "Back": t["Back"]}
                for t in self.models[p["modelName"]]["cardTemplates"]
            }
        elif action == "modelFieldAdd":
            self.models[p["modelName"]]["inOrderFields"].append(p["fieldName"])
        elif action == "modelTemplateAdd":
            self.models[p["modelName"]]["cardTemplates"].append(p["template"])
        elif action == "modelTemplateRename":
            for t in self.models[p["modelName"]]["cardTemplates"]:
                if t["Name"] == p["oldTemplateName"]:
                    t["Name"] = p["newTemplateName"]
        elif action == "updateModelTemplates":
            for t in self.models[p["model"]["name"]]["cardTemplates"]:
                t.update(p["model"]["templates"].get(t["Name"], {}))
        elif action == "updateModelStyling":
            self.models[p["model"]["name"]]["css"] = p["model"]["css"]
        elif action == "deckNames":
            result = ["Default", *self.decks]
        elif action == "createDeck":
            result = self.decks.setdefault(p["deck"], 1000 + len(self.decks))
        elif action == "storeMediaFile":
            self.media[p["filename"]] = base64.b64decode(p["data"])
        elif action == "findNotes":
            q = p["query"]
            if tag := re.fullmatch(r'"tag:(.+)"', q):
                result = [i for i, n in self.notes.items() if tag[1] in n["tags"]]
            elif notosaurus := re.fullmatch(r'"deck:(.+)" -"deck:.+::\*" "note:Notosaurus\*"', q):
                result = [
                    i
                    for i, n in self.notes.items()
                    if own_deck(n) == notosaurus[1] and n["modelName"].startswith("Notosaurus")
                ]
            elif deck := re.fullmatch(r'"note:([^"]+)" "deck:([^"]+)" -"deck:[^"]+::\*" -"tag:notosaurus::\*"', q):
                result = [
                    i
                    for i, n in self.notes.items()
                    if (n["modelName"], n["deckName"]) == deck.groups()
                    and not any(t.startswith("notosaurus::") for t in n["tags"])
                ]
            elif re.fullmatch(r'"note:[^"]+" did:\d+', q):
                result = [
                    i for i, n in self.notes.items() if q == f'"note:{n["modelName"]}" did:{self.decks[own_deck(n)]}'
                ]
            else:
                raise AssertionError(f"query not understood by the fake: {q}")
        elif action == "findCards":
            q = p["query"]
            if q == "deck:filtered":
                result = [i for i, n in self.notes.items() if n["deckName"] in self.filtered]
            elif home := re.fullmatch(r'"deck:([^"]+)" -"deck:[^"]+::\*" deck:filtered', q):
                name = home[1].replace("\\", "")
                result = [i for i, n in self.notes.items() if n.get("home") == name]
            else:  # as Anki: a card out in a filtered deck is found by its own deck too
                name = re.fullmatch(r'"deck:(.+)"', q)[1]
                result = [
                    i
                    for i, n in self.notes.items()
                    if any(f"{d}::".startswith(f"{name}::") for d in (n["deckName"], n.get("home", "")))
                ]
        elif action == "addTags":
            for i in p["notes"]:
                if i in self.notes and p["tags"] not in self.notes[i]["tags"]:
                    self.notes[i]["tags"] = [*self.notes[i]["tags"], p["tags"]]
        elif action == "removeTags":
            for i in p["notes"]:
                if i in self.notes:
                    self.notes[i]["tags"] = [t for t in self.notes[i]["tags"] if t != p["tags"]]
        elif action == "deleteNotes":
            for i in p["notes"]:
                del self.notes[i]
        elif action == "deleteDecks":
            for name in p["decks"]:
                self.decks.pop(name, None)
                if self.filtered.pop(name, None):  # a filtered deck gone: its cards back home
                    for n in self.notes.values():
                        if n["deckName"] == name:
                            n["deckName"] = n.pop("home")
        elif action == "notesInfo":
            result = [
                {
                    "noteId": i,
                    "modelName": self.notes[i]["modelName"],
                    "fields": {k: {"value": v} for k, v in self.notes[i]["fields"].items()},
                    "tags": self.notes[i]["tags"],
                    "cards": [i],  # one card a note here: the card's id is the note's
                }
                for i in p["notes"]
                if i in self.notes
            ] + [{} for i in p["notes"] if i not in self.notes]  # as AnkiConnect: {} for a note gone
        elif action == "cardsInfo":
            result = [{"cardId": i, "note": i, "deckName": self.notes[i]["deckName"]} for i in p["cards"]]
        elif action == "changeDeck":
            self.decks.setdefault(p["deck"], 1000 + len(self.decks))
            for i in p["cards"]:
                self.notes[i]["deckName"] = p["deck"]
                self.notes[i].pop("home", None)
        elif action == "updateNoteModel":
            if not self.note_model:
                error = "unsupported action"
            else:
                note = self.notes[p["note"]["id"]]
                note.update(modelName=p["note"]["modelName"], fields=p["note"]["fields"], tags=p["note"]["tags"])
        elif action == "updateNoteFields":
            self.notes[p["note"]["id"]]["fields"] = p["note"]["fields"]
        elif action == "addNote":
            result = len(self.notes) + 1
            self.notes[result] = p["note"]
        elif action == "createFilteredDeck":
            # Every card whose note has the tag of the query, moved into the new deck
            tag = re.fullmatch(r'"tag:(.+)"', p["searchQuery"])[1].replace("\\", "")
            self.filtered[p["newDeckName"]] = p
            self.decks[p["newDeckName"]] = 2000 + len(self.decks)
            for n in self.notes.values():
                if tag in n["tags"] and n["deckName"] not in self.filtered:
                    n["home"], n["deckName"] = n["deckName"], p["newDeckName"]
            result = self.decks[p["newDeckName"]]
        elif action == "guiDeckOverview":
            self.shown = p["name"]
            result = True
        elif action == "sync":
            error = "AnkiWeb: login required" if self.fail_sync else None
        return httpx.Response(200, json={"result": result, "error": error})


@pytest.fixture
def anki(client, monkeypatch):
    fake = FakeAnki()
    monkeypatch.setattr(ankiconnect, "_transport", httpx.MockTransport(fake.handle))
    return fake


def pytest_configure(config):
    """The maps' atlas its lock pins, beside the other packages' archives, as the add-on ships
    it: downloaded once (CI: kept in its cache), each worker finding it there or writing it
    aside then renaming it (atlas_lock.fetch_locked)."""
    from notosaurus_core import atlas_lock

    atlas_lock.fetch_locked(atlas_lock.ARCHIVES)


def pytest_terminal_summary(terminalreporter):
    """The page tests skipped (no Playwright, no Chromium) say so at the end, where it is
    read: a skip is no pass (static/ changed, they had to run)."""
    skipped = terminalreporter.stats.get("skipped", [])
    if any("tests/page/" in str(getattr(r, "fspath", "") or r.nodeid) for r in skipped):
        terminalreporter.write_line(
            "⚠️  tests/page/ was skipped: no Playwright or Chromium (CONTRIBUTING.md). "
            "Install them before changing static/.",
            yellow=True,
            bold=True,
        )
