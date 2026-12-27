"""The cards as the AI writes them: read from the streamed answer, sent to the page one
JSON per line, then the lesson (or the error)."""

import asyncio
import json
import threading
import types as py_types

import pytest
from conftest import extract_lesson
from google.genai import errors, types
from helpers import run

from notosaurus_core import calls, llm
from notosaurus_core.config import AIConfig
from notosaurus_core.llm import CardStream
from notosaurus_core.providers import gemini

NDJSON = {"Accept": "application/x-ndjson"}


def test_cards_read_as_they_come():
    answer = '{\n "cards": [\n  {"front": "a \\"b\\" {x}", "back": "c"},\n  {"front": "d", "choices": ["}", "{"]},\n'
    answer += '  {"front": "e", "back": "f"}\n ],\n "deck": "D"\n}'
    stream, cards, seen = CardStream(), [], []
    for i in range(0, len(answer), 5):  # in small pieces, cut anywhere
        new = stream.feed(answer[i : i + 5])
        cards += new
        seen.append(len(cards))
    assert cards == [
        {"front": 'a "b" {x}', "back": "c"},
        {"front": "d", "choices": ["}", "{"]},
        {"front": "e", "back": "f"},
    ]
    assert seen[0] == 0 and seen.index(1) < seen.index(2) < seen.index(3)  # one by one, before the end


class StreamingGemini:
    """A Gemini writing its answer in pieces; `fail_first`: the first model overloaded halfway."""

    def __init__(self, answer, fail_first=False):
        self.answer, self.fail_first, self.models = answer, fail_first, []
        self.aio = py_types.SimpleNamespace(models=py_types.SimpleNamespace(generate_content_stream=self.stream))

    async def stream(self, model, contents, config):
        self.models.append(model)
        failing = self.fail_first and len(self.models) == 1

        async def chunks():
            pieces = [self.answer[i : i + 20] for i in range(0, len(self.answer), 20)]
            for n, text in enumerate(pieces):
                if failing and n == len(pieces) // 2:
                    raise errors.ServerError(
                        503, {"error": {"code": 503, "message": "overloaded", "status": "UNAVAILABLE"}}
                    )
                last = n == len(pieces) - 1
                candidate = py_types.SimpleNamespace(finish_reason=types.FinishReason.STOP if last else None)
                usage = py_types.SimpleNamespace(
                    prompt_token_count=100, candidates_token_count=50, thoughts_token_count=0
                )
                yield py_types.SimpleNamespace(
                    text=text, candidates=[candidate], usage_metadata=usage if last else None, prompt_feedback=None
                )

        return chunks()


def test_gemini_tells_each_card_and_starts_again_with_the_next_model(monkeypatch):
    answer = json.dumps(
        {"cards": [{"front": "la mère", "back": "la madre"}, {"front": "le père", "back": "el padre"}], "deck": "D"}
    )
    fake = StreamingGemini(answer, fail_first=True)
    monkeypatch.setattr(gemini, "_gemini_client", lambda s: fake)
    told = []

    async def on_card(card):
        told.append(card)

    s = AIConfig(gemini_api_key="k", model="gemini-x", fallback_models="gemini-y")
    found = run(llm.extract_cards(s, [], "FR → ES", on_card=on_card))
    assert fake.models == ["gemini-x", "gemini-y"]
    assert told == [told[0], None, {"front": "la mère", "back": "la madre"}, {"front": "le père", "back": "el padre"}]
    assert [c.back for c in found.deck.cards] == ["la madre", "el padre"]


class StallingGemini(StreamingGemini):
    """A Gemini whose first models stop answering halfway (`stalls`: how many)."""

    def __init__(self, answer, stalls=1):
        super().__init__(answer)
        self.stalls, self.closed = stalls, 0

    async def stream(self, model, contents, config):
        self.models.append(model)
        stalling = len(self.models) <= self.stalls
        pieces = [self.answer[i : i + 20] for i in range(0, len(self.answer), 20)]

        async def chunks():
            try:
                for n, text in enumerate(pieces):
                    if stalling and n == 3:
                        await asyncio.sleep(3600)  # nothing more, ever
                    last = n == len(pieces) - 1
                    candidate = py_types.SimpleNamespace(finish_reason=types.FinishReason.STOP if last else None)
                    yield py_types.SimpleNamespace(
                        text=text, candidates=[candidate], usage_metadata=None, prompt_feedback=None
                    )
            finally:
                self.closed += 1

        return chunks()


def test_an_answer_that_stops_coming_is_given_up_on(monkeypatch):
    """Seen on the relay: a stream with nothing more for minutes. The next model is tried;
    none answering: said, rather than waited for forever."""
    answer = json.dumps({"cards": [{"front": "la mère", "back": "la madre"}], "deck": "D"})
    monkeypatch.setattr(gemini, "NEXT_PART_S", 0.05)
    fake = StallingGemini(answer)
    monkeypatch.setattr(gemini, "_gemini_client", lambda s: fake)
    told = []

    async def on_card(card):
        told.append(card)

    s = AIConfig(gemini_api_key="k", model="gemini-x", fallback_models="gemini-y")
    found = run(llm.extract_cards(s, [], "FR → ES", on_card=on_card))
    assert fake.models == ["gemini-x", "gemini-y"] and fake.closed == 2  # the stalled stream closed too
    assert [c.back for c in found.deck.cards] == ["la madre"]

    stalling = StallingGemini(answer, stalls=2)
    monkeypatch.setattr(gemini, "_gemini_client", lambda s: stalling)
    with pytest.raises(llm.ExtractionError) as e:
        run(llm.extract_cards(s, [], "FR → ES", on_card=on_card))
    assert (e.value.code, e.value.params) == ("llm.timeout", {"provider": "Gemini"})


class EndlessGemini(StreamingGemini):
    """A Gemini whose first answers never end (`endless`: how many): `start`, then `again` for ever."""

    def __init__(self, answer, start, again, endless=1):
        super().__init__(answer)
        self.start, self.again, self.endless, self.parts, self.most = start, again, endless, 0, []

    async def stream(self, model, contents, config):
        self.most.append(config.max_output_tokens)
        if len(self.models) >= self.endless:
            return await super().stream(model, contents, config)
        self.models.append(model)

        async def chunks():
            # Its counts, told by Gemini with an answer's last part only
            usage = py_types.SimpleNamespace(
                prompt_token_count=None, candidates_token_count=None, thoughts_token_count=None
            )
            for n in range(400):  # far past what is waited for: the test ends all the same
                self.parts += 1
                text = self.again if n else self.start
                candidate = py_types.SimpleNamespace(finish_reason=None)
                yield py_types.SimpleNamespace(
                    text=text, candidates=[candidate], usage_metadata=usage, prompt_feedback=None
                )

        return chunks()


CARD = '{"front": "la mère", "back": "la madre"},'
WHOLE = json.dumps({"cards": [{"front": "le père", "back": "el padre"}], "deck": "D"})


@pytest.mark.parametrize(
    "start, again",
    [
        ('{"cards": [', CARD),  # the same card for ever
        ('{"cards": [' + CARD + '{"front": "le père", "back": "', "el padre " * 20),  # one text without end
        ('{"cards": [' + CARD + "],", " " * 100),  # nothing more, the cards written
        ('{"cards": [{"front": "la mère", "subdeck": "', "La famille, "),  # its notes, for a part's name
        ('{"cards": [{"front": "la mère", "tags": [', '"famille", '),
    ],
)
def test_an_answer_without_end_is_given_up_on_and_asked_again(monkeypatch, start, again):
    """Seen once: 7 minutes of writing up to the model's limit, 0.28 $, and no card. Stopped early,
    what it wrote counted, and the same model asked once more."""
    fake = EndlessGemini(WHOLE, start, again)
    monkeypatch.setattr(gemini, "_gemini_client", lambda s: fake)
    told = []

    async def on_card(card):
        told.append(card)

    s = AIConfig(gemini_api_key="k", model="gemini-3.8-flash", fallback_models="gemini-y")
    paid, dropped = [], []

    async def lesson():
        with calls.keeping_dropped() as texts, llm.recording("extract") as made:
            try:
                return await llm.extract_cards(s, [], "FR → ES", on_card=on_card)
            finally:
                paid.extend(made)
                dropped.extend(texts)

    found = run(lesson())
    assert fake.models == ["gemini-3.8-flash"] * 2 and fake.parts < 200
    assert fake.most == [gemini.OUTPUT_MOST] * 2
    assert [c.back for c in found.deck.cards] == ["el padre"] and found.deck.deck == "D"
    assert told[-1] == {"front": "le père", "back": "el padre"}
    assert len(told) == 1 or told[-2] is None  # the first answer's cards, if any, dropped
    written = len(dropped[0]) // 4  # estimated
    assert [c.output_tokens for c in paid] == [written, 50] and (paid[0].input_tokens or 0) > 1000
    assert len(dropped) == 1 and dropped[0].startswith(start)


def test_two_answers_without_end_are_said(monkeypatch):
    fake = EndlessGemini(WHOLE, '{"cards": [', CARD, endless=9)
    monkeypatch.setattr(gemini, "_gemini_client", lambda s: fake)

    async def on_card(card):
        pass

    with pytest.raises(llm.ExtractionError) as e:
        run(llm.extract_cards(AIConfig(gemini_api_key="k", model="gemini-x"), [], "FR → ES", on_card=on_card))
    assert e.value.code == "llm.truncated" and len(fake.models) == 2
    assert fake.most == [None, None]  # an older model may refuse as much


def test_a_long_lesson_is_not_one_without_end():
    """Cards alike but for their picture or their choices, a few written twice, a long
    explanation: all read."""
    stream = CardStream()
    for n in range(300):
        card = {
            "subdeck": "L'heure",
            "tags": ["heure"],
            "front": "Quelle heure est-il ?",
            "back": "",
            "figure": f"une horloge : {n}",
            "explanation": "x" * 3000,
        }
        assert stream.feed(('{"cards": [' if not n else ",") + json.dumps(card)) == [card]
        assert not stream.endless
    for n in range(calls.REPEATS_MOST * 2):
        asked = {"front": "Quelle phrase est au passé composé ?", "back": "J'ai mangé.", "choices": [f"Phrase {n}"]}
        stream.feed("," + json.dumps(asked))
    assert not stream.endless
    for _ in range(calls.REPEATS_MOST - 1):
        stream.feed("," + json.dumps(card))
    assert not stream.endless


def lines(res) -> list[dict]:
    assert res.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in res.text.splitlines() if line.strip()]


def test_the_page_gets_the_cards_then_the_lesson(client):
    res = client.post("/api/extract", data={"prompt": "FR → ES"}, headers=NDJSON)
    items = lines(res)
    cards, last = items[:-1], items[-1]
    assert cards and all("card" in i for i in cards)
    assert [i["card"]["front"] for i in cards] == [c["front"] for c in last["lesson"]["cards"]]
    assert client.get(f"/api/lessons/{last['lesson']['id']}").status_code == 200  # saved

    # Generated again in its place, streamed too
    again = lines(
        client.post(f"/api/lessons/{last['lesson']['id']}/regenerate", data={"prompt": "FR → ES"}, headers=NDJSON)
    )
    assert again[-1]["lesson"]["id"] == last["lesson"]["id"] and len(client.get("/api/lessons").json()) == 1

    # Without asking for it: the lesson at once, as before
    plain = client.post("/api/extract", data={"prompt": "FR → ES"})
    assert plain.status_code == 201 and plain.json()["cards"]


def test_an_error_is_the_last_line(client):
    (item,) = lines(client.post("/api/extract", data={"prompt": " "}, headers=NDJSON))
    assert item == {"error": {"code": "extract.no_input", "params": {}}}


def test_cancelled_while_the_ai_writes(client):
    """ "Cancel": the generation stops where it is (the AI's call cancelled), the page
    told so; nothing is saved (saving comes last)."""
    from app.routes import generation

    stopped, saved = [], []

    async def work(on_card):
        await on_card({"front": "la mère", "back": "la madre"})
        try:
            await asyncio.sleep(30)  # the AI writing the rest
        except asyncio.CancelledError:
            stopped.append(True)
            raise
        saved.append(True)

    async def cancelled() -> list[dict]:
        lines = generation._streamed(work, "j1").body_iterator
        first = json.loads(await anext(lines))
        assert await generation.cancel_generation("j1") == {"cancelled": True}
        return [first, *[json.loads(line) async for line in lines]]

    assert run(cancelled()) == [{"card": {"front": "la mère", "back": "la madre"}}, {"cancelled": True}]
    assert stopped == [True] and saved == []
    # Gone (or never there): nothing to cancel
    assert client.post("/api/generations/j1/cancel").json() == {"cancelled": False}


@pytest.mark.parametrize("save", ["create", "completed", "regenerated"])
def test_cancelled_while_the_lesson_is_saved_answers_what_is_saved(client, monkeypatch, save):
    """ "Cancel" landing while the lesson made (again, or its next pages) is being saved: the
    save goes on (a thread), so the page is given the lesson as saved, not "cancelled" over
    the cards it had (made again: its next save would write the old cards back over the new
    photos)."""
    from app import lessons

    lesson = extract_lesson(client)  # 2 photos
    id = lesson["id"]
    path = {
        "create": "/api/extract",
        "completed": f"/api/lessons/{id}/complete",
        "regenerated": f"/api/lessons/{id}/regenerate",
    }
    saving, go = threading.Event(), threading.Event()
    real = getattr(lessons, save)

    def slow(*args, **kwargs):
        saving.set()
        assert go.wait(5)
        return real(*args, **kwargs)

    monkeypatch.setattr(lessons, save, slow)
    files = [("images", ("p3.jpg", b"page 3", "image/jpeg"))]
    answer = {}
    asked = {"files": files, "data": {"prompt": "FR → ES", "job": "s1"}, "headers": NDJSON}
    thread = threading.Thread(target=lambda: answer.update(res=client.post(path[save], **asked)))
    thread.start()
    assert saving.wait(5)
    assert client.post("/api/generations/s1/cancel").json() == {"cancelled": True}
    go.set()
    thread.join(5)
    saved = lines(answer["res"])[-1]["lesson"]
    shown = client.get(f"/api/lessons/{saved['id']}").json()
    assert (saved["cards"], saved["photo_count"]) == (shown["cards"], shown["photo_count"])
    assert shown["photo_count"] == {"create": 1, "completed": 3, "regenerated": 1}[save]


def test_an_unexpected_error_mid_stream(client, monkeypatch, caplog):
    """A plain bug after the first card: the page's last line is an "internal" error,
    no lesson is saved, and the log says where it failed, never what the error said
    (its message may quote the lesson)."""
    from app.routes import generation

    async def failing(s, images, prompt, *args, on_card=None, **kwargs):
        await on_card({"front": "la mère", "back": "la madre"})
        raise RuntimeError("could not parse 'la madre de Pedro'")

    monkeypatch.setattr(generation, "extract_cards", failing)
    with caplog.at_level("ERROR", logger="notosaurus"):
        items = lines(client.post("/api/extract", data={"prompt": "FR → ES"}, headers=NDJSON))
    assert items == [
        {"card": {"front": "la mère", "back": "la madre"}},
        {"error": {"code": "internal", "params": {}}},
    ]
    assert client.get("/api/lessons").json() == []
    assert [r.levelname for r in caplog.records] == ["ERROR"]
    assert "RuntimeError" in caplog.text and "failing" in caplog.text  # its type, and where
    assert "madre" not in caplog.text and "Pedro" not in caplog.text


def test_what_the_ai_is_at_told_with_the_cards_and_the_correction(client, monkeypatch):
    """The AI's steps (slow, another model, the figures: llm.tell) come in the lesson's stream
    and in the correction's, asked as a stream; the correction without it: as before."""
    from notosaurus_core.providers import demo

    real = demo._demo

    async def busy(s, answer, on_card):  # the AI slow, then another model asked
        llm.tell({"step": "slow"})
        llm.tell({"step": "fallback"})
        return await real(s, answer, on_card)

    monkeypatch.setattr(demo, "_demo", busy)
    res = client.post("/api/extract", data={"prompt": "Vocabulaire"}, headers=NDJSON)
    lines = [json.loads(line) for line in res.text.splitlines()]
    assert {"step": {"step": "slow"}} in lines and {"step": {"step": "fallback"}} in lines
    assert lines.index({"step": {"step": "slow"}}) < next(i for i, x in enumerate(lines) if "card" in x)
    lesson = lines[-1]["lesson"]

    body = {"deck": lesson["deck"], "cards": lesson["cards"], "instruction": "supprime la première carte"}
    res = client.post(f"/api/lessons/{lesson['id']}/revise", json=body, headers=NDJSON)
    lines = [json.loads(line) for line in res.text.splitlines()]
    assert lines[:2] == [{"step": {"step": "slow"}}, {"step": {"step": "fallback"}}]
    assert len(lines[-1]["result"]["lesson"]["cards"]) == len(lesson["cards"]) - 1
    plain = client.post(f"/api/lessons/{lesson['id']}/revise", json=body).json()
    assert "lesson" in plain and "summary" in plain


def test_picture_routes_told_as_they_go(client, monkeypatch):
    """The pictures' routes asked as a stream: each step as a line as it begins (the
    batch's flat, a card's own nested under "step"), then {"result": …}, the answer
    asked without the stream."""
    from notosaurus_core import pictures

    async def draw_all(s, folder, cards, *, step=None, **kwargs):
        if step:
            step({"card": cards[0].id, "step": "drawing"})
        return pictures.Drawn(0, None, [])

    async def figure_or_picture(s, folder, card, *args, step=None, **kwargs):
        if step:
            step({"step": "drawing"})
        return ""

    monkeypatch.setattr(pictures, "draw_all", draw_all)
    monkeypatch.setattr(pictures, "figure_or_picture", figure_or_picture)
    lesson = client.post("/api/extract", data={"prompt": "FR → ES"}).json()
    card = lesson["cards"][0]["id"]
    asked = [
        (f"/api/lessons/{lesson['id']}/pictures", {"draw": True}, {"card": card, "step": "drawing"}),
        (f"/api/lessons/{lesson['id']}/cards/{card}/picture/draw", {}, {"step": {"step": "drawing"}}),
    ]
    for url, body, step in asked:
        plain = client.post(url, json=body).json()
        step_line, last = lines(client.post(url, json=body, headers=NDJSON))
        assert step_line == step
        assert set(last) == {"result"} and set(last["result"]) == set(plain)
        assert last["result"]["lesson"]["id"] == lesson["id"]


def test_a_send_that_fails_unexpectedly_mid_stream(client, monkeypatch, caplog):
    """A plain bug while sending, told as it goes: the last line an "internal" error, the
    log saying where it failed, never what it said (as a lesson made: one stream for both)."""
    from app import media

    async def failing(*args, **kwargs):
        raise RuntimeError("could not send 'la madre de Pedro'")

    monkeypatch.setattr(media, "card_audio", failing)
    lesson = client.post("/api/extract", data={"prompt": "FR → ES"}).json()
    body = {"lesson_id": lesson["id"], "deck": lesson["deck"], "cards": lesson["cards"]}
    with caplog.at_level("ERROR", logger="notosaurus"):
        items = lines(client.post("/api/anki/send", json=body, headers=NDJSON))
    assert items == [{"error": {"code": "internal", "params": {}}}]
    assert "RuntimeError" in caplog.text and "failing" in caplog.text  # its type, and where
    assert "madre" not in caplog.text and "Pedro" not in caplog.text
