"""Write core/relay-api-v1.json: the OpenAPI description of the relay's API, from
notosaurus_core.relay_api (a test checks it is up to date).

Usage: .venv/bin/python tools/relay_openapi.py

The routes below only describe the API (they answer nothing): the relay implements
them, with the same paths and models.
"""

import json
import sys
from pathlib import Path

from fastapi import FastAPI, Header
from fastapi.responses import Response
from pydantic.json_schema import models_json_schema

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

from notosaurus_core import relay_api as api  # noqa: E402

OUT = ROOT / "core" / "relay-api-v1.json"
REF = "#/components/schemas/{model}"


def errors(*codes: str) -> dict:
    """The error answers of a route, grouped by HTTP status."""
    by_status: dict[int, list[str]] = {}
    for code in codes:
        by_status.setdefault(api.ERRORS[code], []).append(code)
    return {
        status: {"model": api.Error, "description": "Codes: " + ", ".join(f"`{c}`" for c in found)}
        for status, found in sorted(by_status.items())
    }


COMMON = (
    "relay.invalid_request",
    "relay.invalid_key",
    "relay.no_credits",
    "relay.subscription_ended",
    "relay.payment_pending",
    "relay.trial_ended",
    "relay.daily_limit",
    "relay.busy",
    "relay.client_outdated",
    "relay.unavailable",
)
PHOTOS = (*COMMON, "relay.too_large", "relay.bad_image")
AUDIO = (*COMMON, "relay.too_large", "relay.bad_audio")
OFF = "relay.feature_off"  # a route a switch turns off (relay_api.FEATURES)


def multipart(request: type) -> dict:
    """The body of a route with photos: the JSON request, then the photos."""
    return {
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["request"],
                        "properties": {
                            "request": {"$ref": REF.format(model=request.__name__)},
                            "images": {
                                "type": "array",
                                "maxItems": api.MAX_IMAGES,
                                "items": {"type": "string", "format": "binary"},
                                "description": f"The photos, in order: {', '.join(api.IMAGE_TYPES)}, "
                                f"at most {api.MAX_IMAGE_BYTES // (1024 * 1024)} MB each.",
                            },
                        },
                    },
                    "encoding": {
                        "request": {"contentType": "application/json"},
                        "images": {"contentType": ", ".join(api.IMAGE_TYPES)},
                    },
                }
            },
        }
    }


def audio(request: type) -> dict:
    """The body of /v1/transcribe: the JSON request, then the recording."""
    return {
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["request", "audio"],
                        "properties": {
                            "request": {"$ref": REF.format(model=request.__name__)},
                            "audio": {
                                "type": "string",
                                "format": "binary",
                                "description": f"The recording: {', '.join(api.AUDIO_TYPES)}, "
                                f"at most {api.MAX_AUDIO_BYTES // (1024 * 1024)} MB.",
                            },
                        },
                    },
                    "encoding": {
                        "request": {"contentType": "application/json"},
                        "audio": {"contentType": ", ".join(api.AUDIO_TYPES)},
                    },
                }
            },
        }
    }


def build() -> dict:
    app = FastAPI(
        title="Notosaurus relay",
        version="1",
        summary="notosaurus_core behind a licence key",
        description=api.__doc__,
        separate_input_output_schemas=False,
    )
    client = Header(alias=api.CLIENT_HEADER, description='The client\'s version ("1.1.0").')

    @app.post(
        f"{api.PREFIX}/extract",
        response_model=api.ExtractResponse,
        responses={
            200: {
                "description": f'The cards; asked with "Accept: {api.STREAM_TYPE}": as the AI writes them, '
                "one ExtractLine per line.",
                "content": {api.STREAM_TYPE: {"schema": {"$ref": REF.format(model="ExtractLine")}}},
            },
            **errors(*PHOTOS),
        },
        openapi_extra=multipart(api.ExtractRequest),
    )
    def extract(x_notosaurus_version: str = client):
        """Cards from the photos of a lesson (llm.extract_cards)."""

    @app.post(
        f"{api.PREFIX}/revise",
        response_model=api.ReviseResponse,
        responses={
            200: {
                "description": f'The cards corrected; asked with "Accept: {api.STREAM_TYPE}": what the AI is '
                "at, then the answer, one ReviseLine per line.",
                "content": {api.STREAM_TYPE: {"schema": {"$ref": REF.format(model="ReviseLine")}}},
            },
            **errors(*PHOTOS),
        },
        openapi_extra=multipart(api.ReviseRequest),
    )
    def revise(x_notosaurus_version: str = client):
        """A natural-language correction of the cards (llm.revise_cards)."""

    @app.post(
        f"{api.PREFIX}/fix-card",
        response_model=api.FixCardResponse,
        responses=errors(*PHOTOS),
        openapi_extra=multipart(api.FixCardRequest),
    )
    def fix_card(x_notosaurus_version: str = client):
        """One card corrected by the user's request (llm.fix_card)."""

    @app.post(
        f"{api.PREFIX}/lesson-drawings",
        response_model=api.LessonDrawingsResponse,
        responses=errors(*PHOTOS, OFF),
        openapi_extra=multipart(api.LessonDrawingsRequest),
    )
    def lesson_drawings(x_notosaurus_version: str = client):
        """The lesson's own drawings for its cards, cut out of its photos (pictures.lesson_drawings)."""

    @app.post(f"{api.PREFIX}/explain", response_model=api.ExplainResponse, responses=errors(*COMMON))
    def explain(request: api.ExplainRequest, x_notosaurus_version: str = client):
        """A card explained to the pupil (llm.explain_card)."""

    @app.post(f"{api.PREFIX}/rephrase", response_model=api.RephraseResponse, responses=errors(*COMMON))
    def rephrase(request: api.RephraseRequest, x_notosaurus_version: str = client):
        """A lesson's instructions tidied up (llm.rephrase)."""

    @app.post(f"{api.PREFIX}/figure", response_model=api.FigureResponse, responses=errors(*COMMON, OFF))
    def figure(request: api.FigureRequest, x_notosaurus_version: str = client):
        """An exact figure as SVG (llm.draw_figure)."""

    @app.post(f"{api.PREFIX}/check-figure", response_model=api.CheckFigureResponse, responses=errors(*COMMON, OFF))
    def check_figure(request: api.CheckFigureRequest, x_notosaurus_version: str = client):
        """A figure looked at against its description, what is wrong said (llm.check_figure)."""

    @app.post(
        f"{api.PREFIX}/compile-figure",
        response_model=api.CompileFigureResponse,
        responses=errors(*COMMON, OFF, "figure.refused"),
    )
    def compile_figure(request: api.CompileFigureRequest, x_notosaurus_version: str = client):
        """A figure's Typst corrected by hand, drawn as it is, no AI asked (llm.compile_figure)."""

    @app.post(f"{api.PREFIX}/check-picture", response_model=api.CheckFigureResponse, responses=errors(*COMMON, OFF))
    def check_picture(request: api.CheckPictureRequest, x_notosaurus_version: str = client):
        """A card's picture looked at against the card, what is wrong said (llm.check_picture)."""

    @app.post(
        f"{api.PREFIX}/transcribe",
        response_model=api.TranscribeResponse,
        responses=errors(*AUDIO, OFF),
        openapi_extra=audio(api.TranscribeRequest),
    )
    def transcribe(x_notosaurus_version: str = client):
        """A dictation as the text its speaker meant to type (llm.transcribe)."""

    source_header = {
        api.PICTURE_SOURCE_HEADER: {
            "description": "Where the picture comes from: a PictureSource, as JSON.",
            "schema": {"type": "string"},
        }
    }
    credit_headers = {
        api.CREDITS_HEADER: {"description": "Credits this call used.", "schema": {"type": "integer"}},
        api.CREDITS_LEFT_HEADER: {"description": "Credits left in this period.", "schema": {"type": "integer"}},
    }

    @app.post(
        f"{api.PREFIX}/picture",
        response_class=Response,
        responses={
            200: {
                "description": "The picture, card size.",
                "content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}},
                "headers": {**credit_headers, **source_header},
            },
            **errors(*COMMON),
        },
    )
    def picture(request: api.PictureRequest, x_notosaurus_version: str = client):
        """A picture for a card (pictures.picture)."""

    @app.post(
        f"{api.PREFIX}/card-picture",
        response_model=api.CardPictureResponse,
        responses={
            200: {
                "description": f'The card\'s picture; asked with "Accept: {api.STREAM_TYPE}": each step as it '
                "begins, then the answer, one CardPictureLine per line.",
                "content": {api.STREAM_TYPE: {"schema": {"$ref": REF.format(model="CardPictureLine")}}},
            },
            **errors(*COMMON, OFF),
        },
    )
    def card_picture(request: api.CardPictureRequest, x_notosaurus_version: str = client):
        """A card's figure or picture, the AI deciding which when needed (pictures.card_picture)."""

    @app.post(f"{api.PREFIX}/plan-picture", response_model=api.PlanPictureResponse, responses=errors(*COMMON))
    def plan_picture(request: api.PlanPictureRequest, x_notosaurus_version: str = client):
        """What a card's picture should be: a figure or a picture, described (llm.plan_picture)."""

    @app.post(
        f"{api.PREFIX}/pictures/search",
        response_model=api.PictureSearchResponse,
        responses={
            200: {
                "description": f'The pictures found; `sort`ed and asked with "Accept: {api.STREAM_TYPE}": each '
                "source's as it answers, one PictureSearchLine per line.",
                "content": {api.STREAM_TYPE: {"schema": {"$ref": REF.format(model="PictureSearchLine")}}},
            },
            **errors(*COMMON, OFF),
        },
    )
    def search_pictures(request: api.PictureSearchRequest, x_notosaurus_version: str = client):
        """Free pictures of a subject to choose from (stock.search). Free, unless `sort`ed by the AI
        (stock.sorted_as_found): 1 credit."""

    @app.post(
        f"{api.PREFIX}/pictures/found",
        response_class=Response,
        responses={
            200: {
                "description": "The picture chosen, card size.",
                "content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}},
                "headers": source_header,
            },
            **errors(*COMMON, OFF),
        },
    )
    def found_picture(request: api.FoundPictureRequest, x_notosaurus_version: str = client):
        """One of the pictures found (stock.fetch). Free."""

    @app.post(
        f"{api.PREFIX}/speak",
        response_class=Response,
        responses={
            200: {
                "description": "The text read aloud.",
                "content": {"audio/mpeg": {"schema": {"type": "string", "format": "binary"}}},
                "headers": credit_headers,
            },
            **errors(*COMMON, OFF),
        },
    )
    def speak(request: api.SpeakRequest, x_notosaurus_version: str = client):
        """A card's back read aloud with one of /v1/voices."""

    @app.post(
        f"{api.PREFIX}/report",
        response_model=api.ReportResponse,
        responses=errors(
            "relay.invalid_request",
            "relay.invalid_key",
            "relay.daily_limit",
            "relay.busy",
            "relay.client_outdated",
            "relay.unavailable",
            OFF,
        ),
    )
    def report(request: api.ReportRequest, x_notosaurus_version: str = client):
        """Content the AI made, reported by the user: kept REPORT_DAYS days, read by Notosaurus."""

    @app.get(
        f"{api.PREFIX}/voices",
        response_model=list[api.Voice],
        responses=errors("relay.invalid_key", "relay.client_outdated", "relay.unavailable"),
    )
    def voices(x_notosaurus_version: str = client):
        """The voices /v1/speak reads with."""

    @app.get(
        f"{api.PREFIX}/credits",
        response_model=list[api.Credit],
        responses=errors("relay.client_outdated", "relay.unavailable"),
        openapi_extra={"security": []},  # public: the licences page, before any licence
    )
    def credits(x_notosaurus_version: str = client):
        """What the figures are drawn with, each with its licence and its page (no licence key needed)."""

    @app.get(
        f"{api.PREFIX}/account",
        response_model=api.Account,
        responses=errors("relay.invalid_key", "relay.client_outdated", "relay.unavailable"),
    )
    def account(x_notosaurus_version: str = client):
        """What the licence gives; also the connection test."""

    @app.post(
        f"{api.PREFIX}/subscribe",
        response_model=api.SubscribeResponse,
        responses=errors(
            "relay.invalid_request",
            "relay.invalid_purchase",
            "relay.subscription_ended",
            "relay.payment_pending",
            "relay.client_outdated",
            "relay.unavailable",
        ),
    )
    def subscribe(req: api.SubscribeRequest, x_notosaurus_version: str = client):
        """A Google Play subscription's licence: checked with Google Play; no key needed."""

    @app.post(
        f"{api.PREFIX}/trial",
        response_model=api.SubscribeResponse,
        responses=errors(
            "relay.invalid_request",
            "relay.trial_refused",
            "relay.trial_closed",
            "relay.client_outdated",
            "relay.unavailable",
        ),
    )
    def trial(req: api.TrialRequest, x_notosaurus_version: str = client):
        """The free trial's licence (no card), once per phone: checked with Play Integrity; no key needed."""

    schema = app.openapi()
    # Requests that aren't the API's are answered like any error (relay.invalid_request)
    for path in schema["paths"].values():
        for operation in path.values():
            told = operation["responses"].get("422", {}).get("description", "")
            own = "`relay.invalid_request`" in told  # (this route's codes said: they are all kept)
            operation["responses"]["422"] = {
                "description": told if own else "Codes: `relay.invalid_request`",
                "content": {"application/json": {"schema": {"$ref": REF.format(model="Error")}}},
            }
    for name in ("HTTPValidationError", "ValidationError"):
        schema["components"]["schemas"].pop(name, None)
    # The multipart requests, which FastAPI doesn't see (they are in openapi_extra)
    _, found = models_json_schema(
        [
            (api.ExtractRequest, "validation"),
            (api.ReviseRequest, "validation"),
            (api.FixCardRequest, "validation"),
            (api.LessonDrawingsRequest, "validation"),
            (api.TranscribeRequest, "validation"),
            (api.ExtractLine, "serialization"),
            (api.PictureSearchLine, "serialization"),
            (api.CardPictureLine, "serialization"),
            (api.ReviseLine, "serialization"),
        ],
        ref_template=REF,
    )
    for name, model in found["$defs"].items():
        schema["components"]["schemas"].setdefault(name, model)
    schema["components"]["schemas"] = dict(sorted(schema["components"]["schemas"].items()))
    schema["components"]["securitySchemes"] = {"licence": {"type": "http", "scheme": "bearer"}}
    schema["security"] = [{"licence": []}]
    return schema


def text() -> str:
    return json.dumps(build(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    OUT.write_text(text(), encoding="utf-8")
    print(OUT)
