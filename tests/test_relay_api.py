"""The relay's API (notosaurus_core.relay_api): in step with core's functions, its
OpenAPI description up to date, and workable as described."""

import dataclasses
import importlib.util
import inspect
import json
import re
from pathlib import Path

import pytest
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.testclient import TestClient
from pydantic import ValidationError

from notosaurus_core import llm, pictures
from notosaurus_core import relay_api as api
from notosaurus_core.config import AIConfig
from notosaurus_core.models import Card, Deck

ROOT = Path(__file__).parent.parent


def openapi_tool():
    spec = importlib.util.spec_from_file_location("relay_openapi", ROOT / "tools" / "relay_openapi.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_openapi_description_up_to_date():
    """core/relay-api-v1.json is what tools/relay_openapi.py writes: run it after
    changing relay_api.py."""
    assert (ROOT / "core" / "relay-api-v1.json").read_text(encoding="utf-8") == openapi_tool().text()


def parameters(function, *but: str) -> set[str]:
    return set(inspect.signature(function).parameters) - {"s", *but}


@pytest.mark.parametrize(
    ("request_model", "function", "not_sent"),
    [
        (api.ReviseRequest, llm.revise_cards, ("images", "demo")),  # demo: the relay never runs the demo AI
        (api.FixCardRequest, llm.fix_card, ("images", "demo")),
        (api.CheckCardsRequest, llm.check_cards, ("images",)),
        (api.ExplainRequest, llm.explain_card, ()),
        # told as it goes; its kind asked by the AI; drawn again from a card (card-picture's problem)
        (api.FigureRequest, llm.draw_figure, ("step", "kind", "problem", "careful")),
        (api.CheckFigureRequest, llm.check_figure, ()),
        (api.LessonDrawingsRequest, pictures.lesson_drawings, ("photos",)),  # the multipart's "images"
        (api.PictureRequest, pictures.picture, ("pixabay_key",)),  # the relay's own
        (api.TranscribeRequest, llm.transcribe, ("audio",)),  # the multipart's "audio"
        (api.RephraseRequest, llm.rephrase, ()),
        (api.PlanPictureRequest, llm.plan_picture, ()),
        # the relay's own; told as it goes; `credit` by the app's version (X-Notosaurus-Version), not asked
        (api.CardPictureRequest, pictures.card_picture, ("pixabay_key", "step", "credit")),
    ],
)
def test_each_request_is_its_core_function(request_model, function, not_sent):
    """A parameter added to a core function is added to its route too (or said not sent)."""
    assert set(request_model.model_fields) == parameters(function, *not_sent)


def test_the_extract_request_is_extract_cards_options():
    """An option added to llm.ExtractOptions is added to /v1/extract too; the request
    gives them to extract_cards as they are."""
    assert parameters(llm.extract_cards, "images", "on_card") == {"prompt", "options"}
    options = {f.name for f in dataclasses.fields(llm.ExtractOptions)}
    assert set(api.ExtractRequest.model_fields) == {"prompt", *options}
    request = api.ExtractRequest(prompt="p", deck="D", decks=["A"], helps=True, quick=True, existing=["x"])
    expected = llm.ExtractOptions(
        deck="D", decks=["A"], helps=True, page_texts=[], quick=True, existing=["x"], card_pages=False
    )
    assert request.options() == expected
    # The cards' pages kept for the core's callers (the computer), asked for by a client
    assert llm.ExtractOptions().card_pages and not api.ExtractRequest(prompt="p").card_pages


def test_answers_carry_core_results():
    for answer, result in [
        (api.ExtractResponse, llm.Extracted),
        (api.ReviseResponse, llm.Revision),
        (api.FixCardResponse, llm.FixedCard),
        (api.ExplainResponse, llm.Explanation),
    ]:
        assert set(answer.model_fields) == {*result.model_fields, "usage"}


def test_limits():
    assert api.ExtractRequest(prompt="Vocabulary").deck == ""
    for wrong in [
        {"prompt": ""},
        {"prompt": "x" * (api.MAX_PROMPT + 1)},
        {"prompt": "p", "page_texts": [""] * (api.MAX_IMAGES + 1)},
        {"prompt": "p", "instructions": "x" * (api.MAX_INSTRUCTIONS + 1)},
    ]:
        with pytest.raises(ValidationError):
            api.ExtractRequest(**wrong)
    with pytest.raises(ValidationError):
        api.ReviseRequest(prompt="p", deck=Deck(deck="D", cards=[]), instruction="")
    with pytest.raises(ValidationError):
        api.ExplainRequest(card=Card(front="a", back="b"), kind="joke", prompt="p", deck="D")


def test_a_long_cards_picture_checked():
    """A card has no length limit: its picture checked with the whole card's text, "front →
    back", well past a picture's subject (MAX_SUBJECT), up to MAX_CARD; so a figure without its
    description (an SVG an older version left), checked against the card."""
    card = "q → " + "b" * 3000
    assert api.CheckPictureRequest(card=card, image="aGk=", media_type="image/jpeg").card == card
    assert api.CheckFigureRequest(description=card, svg="<svg/>").description == card
    with pytest.raises(ValidationError):
        api.CheckPictureRequest(card="x" * (api.MAX_CARD + 1), image="aGk=", media_type="image/jpeg")
    with pytest.raises(ValidationError):
        api.CheckFigureRequest(description="x" * (api.MAX_CARD + 1), svg="<svg/>")


def test_openapi_description():
    spec = json.loads((ROOT / "core" / "relay-api-v1.json").read_text(encoding="utf-8"))
    routes = (
        "extract",
        "revise",
        "fix-card",
        "check-cards",
        "explain",
        "rephrase",
        "figure",
        "check-figure",
        "check-picture",
        "lesson-drawings",
        "picture",
        "speak",
        "transcribe",
        "plan-picture",
        "card-picture",
        "pictures/search",
        "pictures/found",
        "report",
        "voices",
        "credits",
        "account",
        "subscribe",
        "trial",
    )
    assert set(spec["paths"]) == {f"/v1/{route}" for route in routes}
    # the figures' credits: public, the licences page shows them before any licence
    assert spec["paths"]["/v1/credits"]["get"]["security"] == []
    multipart = {
        "extract": "ExtractRequest",
        "revise": "ReviseRequest",
        "fix-card": "FixCardRequest",
        "check-cards": "CheckCardsRequest",
        "transcribe": "TranscribeRequest",
    }
    for route, request in multipart.items():
        body = spec["paths"][f"/v1/{route}"]["post"]["requestBody"]["content"]["multipart/form-data"]
        assert body["schema"]["properties"]["request"]["$ref"] == f"#/components/schemas/{request}"
        assert body["encoding"]["request"]["contentType"] == "application/json"
        assert request in spec["components"]["schemas"]
    picture = spec["paths"]["/v1/picture"]["post"]["responses"]["200"]
    assert set(picture["content"]) == {"image/jpeg"} and api.CREDITS_LEFT_HEADER in picture["headers"]
    described = json.dumps(spec["paths"])
    assert all(f"`{code}`" in described for code in api.ERRORS)  # every error code, with its status
    assert "HTTPValidationError" not in described  # FastAPI's own 422 replaced by relay.invalid_request


def test_busy_is_not_the_daily_limit():
    """Too many calls at once (a burst of pictures) is its own code, wherever the daily limit is: the
    app says to retry in a moment, not to come back tomorrow."""
    assert api.ERRORS["relay.busy"] == api.ERRORS["relay.daily_limit"] == 429
    assert "relay.busy" in openapi_tool().COMMON
    spec = json.loads((ROOT / "core" / "relay-api-v1.json").read_text(encoding="utf-8"))
    limited = [
        op["responses"]["429"]["description"]
        for m in spec["paths"].values()
        for op in m.values()
        if "429" in op["responses"]
    ]
    assert limited and all("`relay.busy`" in d for d in limited if "`relay.daily_limit`" in d)


def test_photos_and_request_in_one_multipart():
    """The routes with photos work as described: the JSON request in a part of its own,
    the photos as files. A minimal relay with the demo AI, called as a client would."""
    relay = FastAPI()

    @relay.post("/v1/extract")
    async def extract(request: str = Form(), images: list[UploadFile] = File([])) -> api.ExtractResponse:
        req = api.ExtractRequest.model_validate_json(request)
        photos = [llm.Image(await i.read(), i.content_type) for i in images]
        found = await llm.extract_cards(AIConfig(llm="fake"), photos, req.prompt, req.options())
        return api.ExtractResponse(**found.model_dump(), usage=api.Usage(credits=1, credits_left=99))

    request = api.ExtractRequest(prompt="FR → ES", decks=["Espagnol"], page_texts=["", ""])
    files = [
        ("request", (None, request.model_dump_json(), "application/json")),
        ("images", ("page-1.jpg", b"photo 1", "image/jpeg")),
        ("images", ("page-2.jpg", b"photo 2", "image/jpeg")),
    ]
    response = TestClient(relay).post("/v1/extract", files=files, headers={api.CLIENT_HEADER: "1.1.0"})
    assert response.status_code == 200
    answer = api.ExtractResponse.model_validate_json(response.content)
    assert answer.deck.cards and answer.turns == [0, 0] and answer.usage.credits_left == 99


def test_each_feature_says_what_the_app_does_without_it():
    """The relay's config and command line show it next to the switch."""
    assert api.FEATURES
    for name, without in api.FEATURES.items():
        assert name and without.strip(), name


def test_each_switch_the_apps_read_is_a_feature():
    """The relay's config takes only FEATURES' names (an unknown one makes it invalid): every
    switch the page (off("…")) and the Android app (switches.off/check("…")) read is one of
    them, the photos' too (the document scanner, the crop)."""
    read = set()
    for path in [*(ROOT / "static").glob("*.js"), ROOT / "static" / "index.html"]:
        read |= set(re.findall(r"""\boff\(\s*["']([a-z]+\.[a-z]+)["']""", path.read_text(encoding="utf-8")))
    for path in (ROOT / "android" / "app" / "src" / "main").rglob("*.kt"):
        read |= set(re.findall(r'switches\.(?:off|check)\("([a-z]+\.[a-z]+)"\)', path.read_text(encoding="utf-8")))
    assert {"lesson.pdf", "lesson.scan", "lesson.crop"} <= read
    assert read <= set(api.FEATURES), read - set(api.FEATURES)


def test_a_switch_stops_reading_what_figures_were_drawn_from():
    """What an app sends back to draw a figure again from is compiled as it comes: the relay
    can stop reading it (figures.previous) without stopping Typst's figures (figures.typst)."""
    assert {"figures.previous", "figures.typst"} <= set(api.FEATURES)
    assert "never read" in api.FEATURES["figures.previous"]
