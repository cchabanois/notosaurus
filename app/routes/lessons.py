import asyncio

from fastapi import APIRouter, Depends, Header, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse
from pydantic import BaseModel

from notosaurus_core import diagrams, llm, pictures
from notosaurus_core.llm import Image, revise_cards
from notosaurus_core.models import Card, CheckedCard, switched

from .. import access, ankiconnect, children, i18n, lesson_notes, lessons, settings, sounds, usage
from ..errors import AppError
from ..models import (
    CheckCardsRequest,
    Deck,
    ExplainRequest,
    Explanation,
    FixCardRequest,
    Lesson,
    LessonIn,
    LessonSummary,
    RevisionRequest,
)
from .common import Step, cancellable, finished, page_lang, streamed, wants_stream

router = APIRouter()


# --- Saved lessons ---------------------------------------------------------


@router.get("/api/lessons")
async def list_lessons() -> list[LessonSummary]:
    found = lessons.list_all()
    # Anki asked once for all (not once per lesson), and only if some lesson is private
    private = any(s.owner and not s.shared for s in found)
    profile = await ankiconnect.active_profile() if private else None
    return [s for s in found if access.sees(profile, s.owner, s.shared)]


@router.get("/api/lessons/{id}")
async def get_lesson(id: str) -> Lesson:
    return await access.seen(id)


@router.put("/api/lessons/{id}")
async def update_lesson(id: str, lesson: LessonIn) -> Lesson:
    current = await access.editable(id)
    # Sharing only changes when asked, and only for a lesson that has an owner.
    share = lesson.shared if lesson.shared is not None and current.owner else None
    updated = await asyncio.to_thread(lessons.update, id, lesson, share=share)
    if updated is None:  # deleted meanwhile
        raise AppError("lesson.not_found", 404)
    sounds.soon(updated.id, updated.voice)  # the backs as edited: their sounds made meanwhile
    return updated


class CopyFor(BaseModel):
    child: str  # children.Child.id


@router.post("/api/lessons/{id}/copy")
async def copy_lesson(id: str, req: CopyFor) -> Lesson:
    """The lesson copied for another child: its decks ("Jules::5e::Anglais" →
    "Mathilde::3e::Anglais"), its Anki profile (on the computer); also from a lesson only
    read here (another profile's). Free: nothing asked of the AI."""
    lesson = await access.seen(id)
    every = await asyncio.to_thread(children.list_all)
    child = next((c for c in every if c.id == req.child), None)
    if child is None:
        raise AppError("children.not_found", 404)
    deck = children.deck_for(child, children.split_deck(lesson.deck, every)[1]) or lesson.deck
    owner = child.anki_profile or await ankiconnect.active_profile() or ""
    copied = await asyncio.to_thread(lessons.copy, id, deck, child.id, owner)
    sounds.soon(copied.id, copied.voice)
    return copied


@router.get("/api/lessons/{id}/anki-notes")
async def lesson_anki_notes(id: str) -> dict:
    """How many of the lesson's notes are in Anki: asked before deleting it."""
    found = await lesson_notes.find(await access.editable(id))
    return {"available": found["available"], "count": found["count"]}


class NoteIds(BaseModel):
    ids: list[int]


@router.post("/api/lessons/{id}/anki-notes/delete")
async def delete_leftovers(id: str, req: NoteIds) -> dict:
    """The lesson's notes in Anki no card has any more, deleted (asked after a send, never
    by default; their review history is lost). Only notes of this lesson that none of its
    cards updated at its last send: never one a card has, nor another lesson's."""
    lesson = await access.editable(id)
    profile = await ankiconnect.active_profile() or ""
    kept = set(lesson.anki_notes.get(profile, {}).values())
    allowed = {n["id"]: n["deck"] for n in await ankiconnect.leftovers(lesson.id, kept)}
    ids = [i for i in dict.fromkeys(req.ids) if i in allowed]
    decks = sorted({allowed[i] for i in ids if allowed[i]} | set(lesson_notes.decks(lesson)))
    sent = await ankiconnect.delete_notes(ids, decks)  # and the decks they leave empty
    return {"deleted": len(ids), "synced": sent.synced, "sync_error": sent.sync_error}


@router.delete("/api/lessons/{id}")
async def delete_lesson(id: str, in_anki: bool = Query(False, alias="anki")) -> dict:
    """Delete the lesson; `?anki=true`: its notes in Anki too (their review history is lost)."""
    return await lesson_notes.delete_lesson(await access.editable(id), in_anki)


@router.post("/api/lessons/{id}/revise")
async def revise_lesson(
    id: str,
    req: RevisionRequest,
    lang: str = Depends(page_lang),
    accept: str | None = Header(None),
    job: str = Query(""),
):
    """Apply a natural-language correction to the cards, using the lesson photos (none above
    what a call takes: llm.revise_photos). Asked as
    application/x-ndjson: what the AI is at ({"step": relay_api.AiStep}), then the answer.
    `job`: "Cancel" stops it (/api/generations/{job}/cancel), the lesson as it was."""
    if wants_stream(accept):

        async def told(step: Step) -> dict:
            with llm.telling(lambda said: step({"step": said})):
                return jsonable_encoder(await _revised(id, req, lang))

        return streamed(told, "Correcting", job)
    return await cancellable(job, _revised(id, req, lang))


async def _revised(id: str, req: RevisionRequest, lang: str) -> dict:
    lesson = await access.editable(id)
    # As the page has it, its last edits too: what is saved while the AI corrects is told from it
    asked = await asyncio.to_thread(lessons.update, id, req)
    if asked is None:  # deleted meanwhile
        raise AppError("lesson.not_found", 404)
    # Every page when a call takes them all; else none, corrected from its cards (llm.revise_photos):
    # by their numbers, a page missing never replaced by another
    pages, sent = llm.revise_photos(lesson.pages)
    photos = [Image(lessons.photo(id, n), "image/jpeg") for n in pages]
    every = await asyncio.to_thread(children.list_all)
    child = children.chosen(every, lesson.child, lesson.owner)
    # The deck without the children's levels: no child's name to the AI (put back after)
    private, deck = children.split_deck(req.deck, every)
    async with usage.metered("revise", id, req.deck):  # an answer that couldn't be used is paid for too
        s = settings.current()
        revision = await revise_cards(
            s,
            photos,
            lesson.prompt,
            Deck(deck=deck, cards=asked.cards),
            req.instruction,
            i18n.language_name(lang),
            settings.standing_instructions(s, children.for_ai(child)),
            demo=i18n.get(lang, "demo"),
            quick=req.quick,
            photos_sent=sent,
            pages=pages,
        )
    revision.deck = "::".join(part for part in (private, revision.deck) if part)
    # Saved once begun, whatever "Cancel" says meanwhile: the page shown the lesson as saved
    updated = await finished(
        asyncio.to_thread(
            lessons.corrected,
            id,
            asked.cards,
            LessonIn(
                deck=revision.deck,
                cards=revision.cards,
                voice=req.voice,
                # How the cards are asked: as they were, unless the correction said otherwise
                reverse=switched(req.reverse, revision.reverse),
                typing=switched(req.typing, revision.typing),
                dictation=switched(req.dictation, revision.dictation),
                dictation_only=req.dictation_only and switched(req.dictation, revision.dictation),
            ),
        )
    )
    if updated:
        sounds.soon(updated.id, updated.voice)
    return {"lesson": updated, "summary": revision.summary}


@router.post("/api/lessons/{id}/fix-card")
async def fix_card(id: str, req: FixCardRequest, lang: str = Depends(page_lang), job: str = Query("")) -> llm.FixedCard:
    """One card corrected by the AI as asked ("the answer is 1789"), seeing the lesson's
    photos (the page it comes from alone, when known); the lesson isn't saved here: the page
    puts the card in place (and can undo it). `job`: "Cancel" stops it (409 extract.cancelled)."""
    return await cancellable(job, _fixed(id, req, lang))


@router.post("/api/lessons/{id}/check-cards")
async def check_cards(id: str, req: CheckCardsRequest, lang: str = Depends(page_lang)) -> dict[str, list[CheckedCard]]:
    """The cards sent gone through by the AI ("🔍 Check"), seeing the lesson's photos (one card
    alone: the page it comes from, when known): {"cards": those with something wrong, each with
    its correction}. Nothing changed: the page shows it on the card, the user takes it or not."""
    lesson = await access.editable(id)
    alone = req.cards[0].page if len(req.cards) == 1 else 0
    pages, _ = llm.fix_photos(alone, lesson.pages) if alone else llm.revise_photos(lesson.pages)
    photos = [Image(lessons.photo(id, n), "image/jpeg") for n in pages]
    child = children.chosen(await asyncio.to_thread(children.list_all), lesson.child, lesson.owner)
    async with usage.metered("check", id, lesson.deck):
        s = settings.current()
        instructions = settings.standing_instructions(s, children.for_ai(child))
        return {"cards": await llm.check_cards(s, photos, req.cards, i18n.language_name(lang), instructions)}


async def _fixed(id: str, req: FixCardRequest, lang: str) -> llm.FixedCard:
    lesson = await access.editable(id)
    # The page the card comes from alone, when known (llm.fix_photos): not the whole lesson
    pages, sent = llm.fix_photos(req.card.page, lesson.pages)  # its page missing: as unknown
    photos = [Image(lessons.photo(id, n), "image/jpeg") for n in pages]
    every = await asyncio.to_thread(children.list_all)
    child = children.chosen(every, lesson.child, lesson.owner)
    figure = await asyncio.to_thread(_drawn_figure, id, req.card)
    async with usage.metered("fix", id, lesson.deck):  # an answer that couldn't be used is paid for too
        s = settings.current()
        return await llm.fix_card(
            s,
            photos,
            lesson.prompt,
            children.for_ai_deck(lesson.deck, every),  # no child's name to the AI
            req.card,
            req.instruction,
            req.others,
            i18n.language_name(lang),
            settings.standing_instructions(s, children.for_ai(child)),
            demo=i18n.get(lang, "demo"),
            figure_svg=figure,
            quick=req.quick,
            photos_sent=sent,
        )


def _drawn_figure(id: str, card: Card) -> str:
    """The card's figure as drawn (its SVG in the lesson's images), shown to the AI that
    corrects it; "" when it has none."""
    folder = lessons.folder(id)
    if folder is None or not card.figure.strip() or not card.picture.endswith(".svg"):
        return ""
    path = folder / "images" / card.picture
    if not pictures.NAME.match(card.picture) or not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")


@router.post("/api/lessons/{id}/explain")
async def explain(id: str, req: ExplainRequest, lang: str = Depends(page_lang)) -> Explanation:
    """A card explained to the pupil (or an example, a way to remember it, why the answer
    is right), in the page's language. Also for a lesson only read here: nothing in it
    changes but its record of AI calls."""
    lesson = await access.seen(id)  # not found, or another profile's private one: 404
    every = await asyncio.to_thread(children.list_all)
    child = children.chosen(every, lesson.child, lesson.owner)
    async with usage.metered("explain", id, lesson.deck):  # paid for, kept with the lesson
        s = settings.current()
        return await llm.explain_card(
            s,
            req.card,
            req.kind,
            lesson.prompt,
            children.for_ai_deck(lesson.deck, every),  # no child's name to the AI
            i18n.language_name(lang),
            settings.standing_instructions(s, children.for_ai(child)),
            lesson.page_texts,
        )


@router.post("/api/lessons/{id}/photos/{n}/rotate")
async def rotate_photo(id: str, n: int) -> Lesson:
    """Turn a photo a quarter turn clockwise (the AI got its direction wrong), with the
    diagram masks on it."""
    await access.editable(id)
    path = lessons.photo_path(id, n)
    if path is None or not path.is_file():
        raise AppError("photo.not_found", 404)

    def turn(draft: Lesson) -> None:
        path.write_bytes(diagrams.turn(path.read_bytes(), diagrams.boxes_on(n, draft.cards, draft.frames), 90))

    return (await lessons.edit(id, turn))[0]


@router.get("/api/lessons/{id}/photos/{n}")
async def get_photo(id: str, n: int) -> FileResponse:
    await access.seen(id)
    path = lessons.photo_path(id, n)
    if path is None or not path.is_file():
        raise AppError("photo.not_found", 404)
    return FileResponse(path, media_type="image/jpeg")
