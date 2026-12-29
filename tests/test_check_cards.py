"""The cards checked when the user asks it (checking.check_cards): what is wrong told with its
correction, nothing changed; on the computer, /api/lessons/{id}/check-cards."""

import asyncio
import json

import pytest
from helpers import plain_image
from test_card_page import widths

from notosaurus_core import ai, checking, llm
from notosaurus_core.config import AIConfig
from notosaurus_core.models import Card, CheckedCard, Correction, Mask

S = AIConfig(llm="gemini", gemini_api_key="k")


def answering(monkeypatch, *cards: dict) -> list[dict]:
    """The AI answering these cards gone through; what it was asked."""
    asked = []

    async def ask(s, images, text, schema, system, **options):
        asked.append({"images": images, "text": text, "schema": schema, "system": system, **options})
        return schema.model_validate({"cards": [{"sentences": "", "wrong": True, "reason": "r", **c} for c in cards]})

    monkeypatch.setattr(ai, "_ask_provider", ask)
    return asked


def check(*cards: Card):
    return asyncio.run(llm.check_cards(S, [], cards, "French"))


GIVE = Card(front="donner", back="give, gaven, given", info="verbe irrégulier", explanation="On dit « gaven ».")


def test_a_card_found_wrong_gets_its_correction_whole(monkeypatch):
    """Every text that repeats the mistake; the sides not given back, and the texts the card
    doesn't have, as they are."""
    fixed = {"back": "give, gave, given", "explanation": "On dit « gave ».", "mnemonic": "Une astuce."}
    answering(monkeypatch, {"card": 2, **fixed})
    (found,) = check(Card(front="être", back="be"), GIVE)
    assert found.card == 1
    assert found.doubt.model_dump() == {
        "reason": "r",
        "front": "donner",
        "back": "give, gave, given",
        "explanation": "On dit « gave ».",
    }


@pytest.mark.parametrize(
    "answer",
    [
        {"card": 1, "wrong": False, "back": "give, gave, given"},
        {"card": 1},  # wrong, and nothing to change
        {"card": 1, "front": "donner", "back": "give, gaven, given", "info": "Verbe irrégulier"},
        {"card": 0, "back": "x"},
        {"card": 2, "back": "x"},  # no such card
    ],
)
def test_nothing_to_take_nothing_said(monkeypatch, answer):
    answering(monkeypatch, answer)
    assert check(GIVE) == []


def test_the_wrong_options_corrected_only_all_of_them(monkeypatch):
    card = Card(front="Roi en 1789 ?", back="Louis XVI", choices=["Louis XV", "Le mari de Marie-Antoinette"])
    answering(monkeypatch, {"card": 1, "choices": ["Louis XV", "Louis XIV"]})
    assert check(card)[0].doubt.choices == ["Louis XV", "Louis XIV"]
    answering(monkeypatch, {"card": 1, "choices": ["Louis XIV"]})  # one lost: the card would have fewer
    assert check(card) == []


def test_what_the_check_is_shown(monkeypatch):
    """Each card's texts, numbered; no doubt told before (it would repeat it), no figure's description; the
    sentences written right before the card is judged (asked after, the example was approved unread)."""
    asked = answering(monkeypatch)
    doubted = GIVE.model_copy(update={"doubt": Correction(reason="TOLD", front="f", back="b"), "figure": "DRAWN"})
    check(doubted, Card(front="?", back="le cœur", mask=Mask(page=1, n=1, box=[0, 0, 1, 1])))
    (call,) = asked
    shown = json.loads(call["text"][call["text"].index("[") : call["text"].rindex("]") + 1])
    assert [c["card"] for c in shown] == [1, 2] and shown[1]["diagram"] is True
    assert "TOLD" not in call["text"] and "DRAWN" not in call["text"] and "in French" in call["text"]
    assert call["quick"] is True
    fields = list(checking._Checked.model_fields)
    assert fields.index("sentences") < fields.index("wrong") < fields.index("reason")


def test_the_ai_making_the_cards_is_asked_the_doubts_it_was(monkeypatch):
    """A check's other corrected texts are never asked of the AI making the cards, and a doubt
    without them is saved as before."""
    doubt = ai.ai_schema(llm.Extraction).model_json_schema()["$defs"]["Doubt"]
    assert set(doubt["properties"]) == {"reason", "front", "back"}
    assert set(Correction(reason="r", front="f", back="b").model_dump()) == {"reason", "front", "back"}


def test_checked_on_the_computer(client, monkeypatch):
    """The cards as sent (edited, not saved), the lesson as it was; its photos: all of them for the
    lesson, the card's own page for one card. The cost kept."""
    files = [("images", (f"p{n}.jpg", plain_image(100 + n, 50), "image/jpeg")) for n in (1, 2)]
    lesson = client.post("/api/extract", files=files, data={"prompt": "p"}).json()
    seen = []

    async def check_cards(s, images, cards, language, instructions):
        seen.append(widths(images))
        return [CheckedCard(card=0, doubt=Correction(reason="r", front="a", back="c"))]

    monkeypatch.setattr(llm, "check_cards", check_cards)
    card = {"front": "a", "back": "edited", "page": 2}
    path = f"/api/lessons/{lesson['id']}/check-cards"
    res = client.post(path, json={"cards": [card]})
    assert res.json() == {"cards": [{"card": 0, "doubt": {"reason": "r", "front": "a", "back": "c"}}]}
    client.post(path, json={"cards": [card, card]})
    assert seen == [[102], [101, 102]]
    assert client.get(f"/api/lessons/{lesson['id']}").json()["cards"] == lesson["cards"]
    assert client.post(path, json={"cards": []}).status_code == 422
    assert client.post("/api/lessons/nope/check-cards", json={"cards": [card]}).status_code == 404


def test_a_correction_kept_with_its_lesson(client):
    """Put on the card by the page, saved with it: found again when the lesson is opened."""
    lesson = client.post("/api/extract", data={"prompt": "p"}).json()
    doubt = {"reason": "r", "front": "f", "back": "b", "info": "i"}
    lesson["cards"][0]["doubt"] = doubt
    assert client.put(f"/api/lessons/{lesson['id']}", json=lesson).status_code == 200
    assert client.get(f"/api/lessons/{lesson['id']}").json()["cards"][0]["doubt"] == doubt
