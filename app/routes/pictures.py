import json
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Header, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import ValidationError

from notosaurus_core import llm, pictures, stock
from notosaurus_core.models import Card, PictureSource
from notosaurus_core.relay_api import STREAM_TYPE

from .. import access, i18n, lessons, settings, usage
from ..errors import AppError
from ..models import (
    DecidedPicture,
    DrawPictures,
    FigureCode,
    FoundPicture,
    Lesson,
    PictureRequest,
    PictureSearch,
    RedrawRequest,
)
from ..origins import PICTURE_POLICY
from .common import IMAGE_TYPES, Step, page_lang, read_photo, streamed, wants_stream

# The computer's page and its notes credit a free picture's author under it (picture_credit):
# pictures whose licence asks for a credit may be found
CREDIT = True

router = APIRouter()


@router.post("/api/lessons/{id}/pictures")
async def draw_pictures(id: str, req: DrawPictures | None = None, accept: str | None = Header(None)):
    """The pictures the cards ask for and don't have yet (after a generation or a
    correction): figures drawn, free pictures found; those no free one fits drawn by the
    image model only when asked (`draw`: the user said yes), else listed in to_draw. A
    picture that fails leaves its card without one: said, not fatal. Each is saved as soon as
    it is made (lessons.keep_picture). Asked as
    application/x-ndjson: each card's steps as they begin ({"card", "step", "problem",
    "first"}: what the page shows on it meanwhile), then the answer (common.streamed)."""
    await access.editable(id)
    allowed = bool(req and req.draw)
    not_from_lesson = req.not_from_lesson if req else []
    previous = {card: (was.source, was.kind) for card, was in req.previous.items()} if req else {}

    async def drawn(step: Step | None = None) -> dict:
        async def draw(draft: Lesson) -> pictures.Drawn:
            asked = {c.id: c.model_copy(deep=True) for c in draft.cards}

            def told(said: dict) -> None:
                if said["step"] == "ready":  # saved, then shown
                    card = next(c for c in draft.cards if c.id == said["card"])
                    lessons.keep_picture(id, asked[card.id], card)
                if step is not None:
                    step(said)

            async with usage.metered("picture", id, draft.deck):
                folder = lessons.existing_folder(id) / "images"
                # The lesson's own drawings first: its photos by their page number (pictures.lesson_drawings)
                photos = {n: llm.Image(photo.read_bytes(), "image/jpeg") for n, photo in lessons.photos(id).items()}
                return await pictures.draw_all(
                    settings.current(),
                    folder,
                    draft.cards,
                    draw=allowed,
                    step=told,
                    photos=photos,
                    not_from_lesson=not_from_lesson,
                    previous=previous,
                    saved=saved_card,
                    credit=CREDIT,
                )

        def saved_card(card_id: str) -> Card | None:
            """A card as the lesson is saved now: the page saves while pictures are drawn."""
            now = lessons.get(id)
            return next((c for c in now.cards if c.id == card_id), None) if now else None

        lesson, made = await lessons.edit(id, draw)
        return {"lesson": lesson, "failures": made.failures, "error": made.error, "to_draw": made.to_draw}

    if wants_stream(accept):
        return streamed(lambda step: _encoded(drawn(step)), "Drawing pictures")
    return await drawn()


def _nested(step: Step) -> Step:
    """A card's steps as lines of their own: {"step": {"step", "problem", "first"}}
    (relay_api.CardPictureLine's)."""
    return lambda said: step({"step": said})


async def _encoded(answer) -> dict:
    """An answer as JSON can write it (a lesson: its dates, its models)."""
    return jsonable_encoder(await answer)


async def _edit_card(id: str, card_id: str, change) -> dict:
    """Change one of the lesson's cards (`change` gets the lesson's working copy and the
    card in it): the card and the lesson. The picture it no longer has stays until
    prune_pictures: the page can undo the card's correction while the card is edited."""

    async def edit(draft: Lesson) -> Card:
        card = next((c for c in draft.cards if c.id == card_id), None)
        if card is None:
            raise AppError("card.not_found", 404)
        await change(draft, card)
        return card

    lesson, card = await lessons.edit(id, edit)
    return {"card": card, "lesson": lesson.model_dump()}


@router.post("/api/lessons/{id}/cards/{card_id}/picture/make")
async def make_picture(
    id: str, card_id: str, req: PictureRequest, lang: str = Depends(page_lang), accept: str | None = Header(None)
):
    """ "✨ Image", its first step (pictures.planned): from what was written for it (any
    language; none: the card), the AI decides a figure, then drawn (cheap), or a picture,
    its description and search words set: the page then looks for free ones (search) and
    asks the user before the image model draws one (draw). A card with a figure the AI turns
    into a picture keeps its figure until a picture replaces it: never a picture's description
    beside a figure's drawing, nor a figure's drawing left without its description (the user
    may give up the search). Its picture's fields then come as "decided" (DecidedPicture),
    sent back with the picture chosen (found, draw, the user's). `previous`: the figure a
    correction replaced, not drawn again since (as /pictures'): its figure drawn again from it,
    whatever the description asked (it always differs from what that figure was drawn from).
    Asked as application/x-ndjson: its steps as they begin (relay_api.PictureStep), then the answer."""
    await access.editable(id)

    async def made(step: Step | None = None) -> dict:
        found: dict = {}

        async def make(draft: Lesson, card: Card) -> None:
            async with usage.metered("picture", id, draft.deck):  # figures count as pictures in the costs
                s = settings.current()
                folder = lessons.existing_folder(id) / "images"
                # The figure a correction replaced (the description changed), else the card's own
                # when its description was written anew: read before it is decided anew
                replaced = (req.previous.source, req.previous.kind) if req.previous is not None else None
                redraw = pictures.redraw_from(folder, card, replaced, req.subject)
                decided = await pictures.planned(s, card, req.subject, i18n.language_name(lang), step)
                if card.figure.strip() and not decided.figure.strip():
                    found["decided"] = DecidedPicture(
                        picture_prompt=decided.picture_prompt,
                        picture_search=decided.picture_search,
                        picture_on_back=decided.picture_on_back,
                    ).model_dump()
                    found["search"] = decided.picture_search or decided.picture_prompt
                    return
                for field in pictures.PICTURE_FIELDS:
                    setattr(card, field, getattr(decided, field))
                if card.figure.strip():
                    card.picture = await pictures.figure_or_picture(
                        s,
                        folder,
                        card,
                        fresh=True,
                        step=step,
                        credit=CREDIT,
                        **pictures.redrawn(redraw),
                    )
                else:
                    found["search"] = card.picture_search or card.picture_prompt

        return {**await _edit_card(id, card_id, make), **found}

    if wants_stream(accept):
        return streamed(lambda step: _encoded(made(_nested(step))), "Making a picture")
    return await made()


@router.post("/api/lessons/{id}/cards/{card_id}/picture/draw")
async def draw_picture(id: str, card_id: str, req: RedrawRequest | None = None, accept: str | None = Header(None)):
    """The card's picture drawn by the image model, now: the user said yes (no free one
    fit). Its figure drawn again, for a figure: told what its check found (`problem`), when
    there is one, with the model's thinking when `careful`. Never from the cache: asked when it didn't
    suit. Asked as application/x-ndjson: its steps as they begin, then the answer."""
    await access.editable(id)
    problem, careful = (req.problem, req.careful) if req else ("", False)
    chosen = req.decided if req else None

    async def drawn(step: Step | None = None) -> dict:
        async def draw(draft: Lesson, card: Card) -> None:
            async with usage.metered("picture", id, draft.deck):
                folder = lessons.existing_folder(id) / "images"
                s = settings.current()
                if chosen:  # a picture decided for a figure: drawn now, the figure replaced
                    _decide(card, chosen)
                # A figure drawn again from what it was drawn from: what is asked changed, the rest kept
                redraw = pictures.redraw_from(folder, card, again=True)
                card.picture = await pictures.figure_or_picture(
                    s,
                    folder,
                    card,
                    fresh=True,
                    find=False,
                    credit=CREDIT,
                    step=step,
                    problem=problem,
                    careful=careful,
                    **pictures.redrawn(redraw),
                )

        return await _edit_card(id, card_id, draw)

    if wants_stream(accept):
        return streamed(lambda step: _encoded(drawn(_nested(step))), "Drawing a picture")
    return await drawn()


@router.post("/api/lessons/{id}/cards/{card_id}/picture/check")
async def check_picture(id: str, card_id: str) -> dict:
    """The card's picture looked at by the AI (the "🔍 Check" button): its figure as drawn
    against its description; any other picture (a photo found, drawn by the image model, the
    user's) against the card. {"ok", "problem"}, what is wrong in the cards' language. Nothing
    changed: the user then decides (a figure drawn again, with the problem; another picture)."""
    await access.editable(id)
    lesson, folder = lessons.get(id), lessons.folder(id)
    if lesson is None or folder is None:
        raise AppError("lesson.not_found", 404)
    card = next((c for c in lesson.cards if c.id == card_id), None)
    if card is None or not card.picture:
        raise AppError("card.not_found", 404)
    path = folder / "images" / card.picture
    if not pictures.NAME.match(card.picture) or not path.is_file():
        raise AppError("photo.not_found", 404)
    s = settings.current()
    async with usage.metered("picture", id, lesson.deck):
        if card.picture.endswith(".svg"):
            problem = await llm.check_figure(
                s,
                figure_description(card),
                path.read_text(encoding="utf-8"),
                edited=pictures.edited_by_hand(card),
            )
        else:
            media = PICTURE_TYPES.get(path.suffix.lower())
            if media is None:
                raise AppError("photo.not_found", 404)
            meant = card.picture_prompt or card.figure
            problem = await llm.check_picture(s, f"{card.front} → {card.back}", meant, path.read_bytes(), media)
    return {"ok": not problem, "problem": problem}


def _editable(card: Card, folder: Path) -> str:
    """The Typst of the card's figure; figure.no_code when it has none to correct."""
    typst = pictures.editable_source(folder, card)
    if not typst:
        raise AppError("figure.no_code", 404)
    return typst


async def _figure_with_code(id: str, card_id: str) -> tuple[Card, str]:
    """A card of the lesson whose figure's Typst may be corrected, and that Typst."""
    await access.editable(id)
    lesson, folder = lessons.get(id), lessons.folder(id)
    if lesson is None or folder is None:
        raise AppError("lesson.not_found", 404)
    card = next((c for c in lesson.cards if c.id == card_id), None)
    if card is None:
        raise AppError("card.not_found", 404)
    return card, _editable(card, folder / "images")


@router.get("/api/lessons/{id}/cards/{card_id}/picture/code")
async def figure_code(id: str, card_id: str) -> dict:
    """The Typst the card's figure was drawn from, to correct by hand ({"typst"})."""
    _, typst = await _figure_with_code(id, card_id)
    return {"typst": typst}


@router.post("/api/lessons/{id}/cards/{card_id}/picture/code")
async def try_figure_code(id: str, card_id: str, req: FigureCode) -> dict:
    """What that Typst, corrected, draws: {"svg", "notes"}, nothing saved, no AI asked (free);
    figure.refused, what Typst said, when it can't be drawn."""
    card, _ = await _figure_with_code(id, card_id)
    made = await llm.compile_figure(card.figure_kind, req.typst)
    return {"svg": made.svg, "notes": made.notes}


@router.put("/api/lessons/{id}/cards/{card_id}/picture/code")
async def keep_figure_code(id: str, card_id: str, req: FigureCode) -> dict:
    """The card's figure drawn from its Typst as corrected, saved with it: the card and the lesson."""
    await access.editable(id)

    async def keep(draft: Lesson, card: Card) -> None:
        folder = lessons.existing_folder(id) / "images"
        _editable(card, folder)
        pictures.keep_edited(folder, card, req.typst, await llm.compile_figure(card.figure_kind, req.typst))

    return await _edit_card(id, card_id, keep)


# A card's picture's type, by its file's extension (pictures.NAME: a figure's SVG, else a JPEG)
PICTURE_TYPES = {".jpg": "image/jpeg"}


def figure_description(card: Card) -> str:
    """What a card's SVG picture is checked against: its figure's description; none (a figure an
    older version turned into a picture without replacing its drawing): what the card's picture
    should show now, else the card itself, "front → back"."""
    return card.figure.strip() or card.picture_prompt.strip() or f"{card.front} → {card.back}"


def _decided_field(field: str | None) -> DecidedPicture | None:
    """A form's "decided" field (JSON): None when not sent; not one, the request refused as a
    body that isn't valid is (422)."""
    if not field:
        return None
    try:
        return DecidedPicture.model_validate_json(field)
    except ValidationError as e:
        raise RequestValidationError(e.errors()) from e


def _decide(card: Card, decided: DecidedPicture) -> None:
    """A picture decided for a card's figure (/picture/make's "decided") as the card's, now that
    a picture replaces the figure's drawing: its fields set, the figure's cleared."""
    card.figure = card.figure_kind = ""
    card.picture_prompt, card.picture_search = decided.picture_prompt, decided.picture_search
    card.picture_on_back = decided.picture_on_back


@router.post("/api/lessons/{id}/cards/{card_id}/picture", status_code=201)
async def upload_picture(id: str, card_id: str, photo: UploadFile, decided: str | None = Form(None)) -> dict:
    """The user's own photo as the card's picture; `decided` (JSON, DecidedPicture): a picture
    decided for its figure, the card's now."""
    await access.editable(id)
    if photo.content_type not in IMAGE_TYPES:
        raise AppError("extract.bad_format", format=photo.content_type)
    chosen = _decided_field(decided)
    data = await read_photo(photo)

    async def use(draft: Lesson, card: Card) -> None:
        if chosen:
            _decide(card, chosen)
        try:
            card.picture = pictures.save(lessons.existing_folder(id) / "images", card, data)
            card.picture_source = PictureSource(source="photo")
        except (OSError, ValueError) as e:
            raise AppError("extract.bad_format", format=photo.content_type) from e

    return await _edit_card(id, card_id, use)


@router.post("/api/pictures/search")
async def search_pictures(req: PictureSearch, accept: str | None = Header(None)):
    """Free pictures of what the user wrote (any language: turned into English search
    words by the cards' AI, a light call, unless the card's are given), to choose from
    (Commons, Openverse: no Pixabay on the computer, its key is the relay's), the AI
    keeping only those that show it (stock.sorted_as_found). Asked as
    application/x-ndjson: each source's as it answers, {"found": [...]} lines, then
    {"done": {"words"}} or {"error"}."""
    if not wants_stream(accept):
        results, words = [], ""
        async for item in _found(req):
            results += item.get("found", [])
            words = item.get("done", {}).get("words", words)
        return {"results": results, "words": words}

    async def lines():
        try:
            async for item in _found(req):
                yield json.dumps(item, ensure_ascii=False) + "\n"
        except AppError as e:
            yield json.dumps({"error": e.detail()}) + "\n"

    return StreamingResponse(lines(), media_type=STREAM_TYPE)


async def _found(req: PictureSearch) -> AsyncIterator[dict]:
    s = settings.current()
    async with usage.metered("picture"):
        words = req.words.strip()
        if not words:
            try:
                words = await llm.search_words(s, req.subject, req.context)
            except AppError:  # no AI to ask: the words as they are
                words = req.subject
        async for batch in stock.sorted_as_found(s, words, req.context, credit=CREDIT):
            yield {"found": jsonable_encoder(batch)}
        yield {"done": {"words": words}}


@router.post("/api/lessons/{id}/cards/{card_id}/picture/found", status_code=201)
async def found_picture(id: str, card_id: str, req: FoundPicture) -> dict:
    """One of the pictures found as the card's (fetched again by its source and id)."""
    await access.editable(id)

    async def use(draft: Lesson, card: Card) -> None:
        jpeg, card.picture_source = await stock.fetch(req.source, req.id, credit=CREDIT)
        if req.decided:
            _decide(card, req.decided)
        card.picture = pictures.save(lessons.existing_folder(id) / "images", card, jpeg)

    return await _edit_card(id, card_id, use)


@router.post("/api/lessons/{id}/pictures/prune")
async def prune_pictures(id: str) -> dict:
    """The pictures no card of the saved lesson uses any more removed (drawn again, replaced,
    removed: kept until then, so that the page can undo a card's correction while it is
    edited). Asked by the page once no card is edited, and when the lesson opens. None while
    the lesson is being changed (lessons.edit: a picture just drawn is in no saved card yet,
    another tab or a reload asking meanwhile): the next time. The lesson read again after that
    check, nothing awaited in between (access.editable awaits Anki: an edit ending meanwhile
    saved cards that one never had, its pictures removed)."""
    await access.editable(id)
    if lessons.being_edited(id):
        return {"removed": 0}
    folder, lesson = lessons.folder(id), lessons.get(id)
    return {"removed": pictures.prune(folder / "images", lesson.cards) if folder and lesson else 0}


@router.delete("/api/lessons/{id}/cards/{card_id}/picture")
async def remove_picture(id: str, card_id: str) -> dict:
    """No picture on the card any more: it becomes a text card."""
    await access.editable(id)

    async def remove(draft: Lesson, card: Card) -> None:
        for field in pictures.REMOVED:
            setattr(card, field, None if field == "picture_source" else "")

    return await _edit_card(id, card_id, remove)


@router.get("/api/lessons/{id}/pictures/{name}")
async def get_picture(id: str, name: str) -> FileResponse:
    await access.seen(id)
    folder = lessons.folder(id)
    path = folder / "images" / name if folder and pictures.NAME.match(name) else None
    if path is None or not path.is_file():
        raise AppError("photo.not_found", 404)
    if path.suffix == ".svg":
        headers = {"Content-Security-Policy": PICTURE_POLICY, "X-Content-Type-Options": "nosniff"}
        return FileResponse(path, media_type="image/svg+xml", headers=headers)
    return FileResponse(path, media_type="image/jpeg")
