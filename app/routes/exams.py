"""The tests to prepare (app/exams.py): listed as the page shows them, saved, deleted;
the notes in Anki tagged to follow."""

import asyncio

from fastapi import APIRouter, Path
from pydantic import BaseModel, Field

from .. import ankiconnect, exams, lessons
from ..errors import AppError
from ..exams import Exam, ExamIn
from ..models import Lesson

router = APIRouter()


class ReviewIn(BaseModel):
    """What "Revise now" sends: the name of the filtered deck to make, in the page's language."""

    deck: str = Field(min_length=1, max_length=100)


async def _lessons(ids: set[str]) -> dict[str, Lesson]:
    """The lessons that still exist, by id."""
    found = await asyncio.gather(*(asyncio.to_thread(lessons.get, i) for i in sorted(ids)))
    return {lesson.id: lesson for lesson in found if lesson}


async def _retag(id: str, before: Exam | None, after: Exam | None, profile: str | None) -> bool:
    """Anki's notes made to follow the test's change, in the profile open now; False when it
    couldn't be (`profile` None: Anki closed). The other profiles that have its notes, and
    this one when it failed, wait (exams.pending), each from the state its notes still have
    (a test renamed or deleted meanwhile: its old tag taken off then)."""
    waiting = (await asyncio.to_thread(exams.pending)).get(id, {})
    states = [exam for exam in (before, after, *waiting.values()) if exam]
    found = await _lessons({part.lesson for exam in states for part in exam.lessons})
    known = {p for lesson in found.values() for p, notes in lesson.anki_notes.items() if notes}

    def had(p: str) -> Exam | None:
        # None: made while Anki couldn't follow; sends may have tagged its notes since, as it
        # was before this change: from there (a tag not there: no harm)
        return waiting.get(p, waiting.get(exams.ANY)) or before

    left: dict[str, Exam | None] = {}
    for p in {*known, *waiting} - {profile, exams.ANY}:
        # Its notes to retag, or a filtered deck to drop that may be this profile's
        if any(exams.retagging(had(p), after, found, p)) or _deck_to_drop(had(p), after):
            left[p] = had(p)
    done = profile is not None and await _follow(had(profile), after, found, profile)
    if not done:
        left[profile or exams.ANY] = had(profile or exams.ANY)
    await asyncio.to_thread(exams.set_pending, id, left)
    return done


def _deck_to_drop(before: Exam | None, after: Exam | None) -> str:
    """The filtered deck of a test deleted."""
    return before.filtered_deck if before and after is None else ""


async def _follow(before: Exam | None, after: Exam | None, found: dict[str, Lesson], profile: str) -> bool:
    """The open profile's notes tagged as the test is now; whether it could be done."""
    add, remove = exams.retagging(before, after, found, profile)
    try:
        if add or remove:
            await ankiconnect.tag_notes(add, remove)
        if deck := _deck_to_drop(before, after):
            await ankiconnect.drop_deck(deck)  # its cards back to their decks
    except ankiconnect.AnkiConnectError:
        return False
    return True


async def _catch_up(profile: str | None) -> None:
    """A profile open: the changes made while it wasn't, followed now."""
    if profile is None:
        return
    for id, states in (await asyncio.to_thread(exams.pending)).items():
        if profile in states or exams.ANY in states:
            await _retag(id, None, await asyncio.to_thread(exams.get, id), profile)


@router.get("/api/exams")
async def list_exams() -> list[dict]:
    profile = await ankiconnect.active_profile()
    await _catch_up(profile)
    every = await asyncio.to_thread(exams.list_all)
    profile = profile or ""
    found = await _lessons({part.lesson for exam in every for part in exam.lessons})
    return [exams.view(exam, found, profile) for exam in every]


@router.put("/api/exams/{id}")
async def save_exam(content: ExamIn, id: str = Path(pattern=exams.ID)) -> dict:
    """A test made or changed (its name, date, lessons): saved, its tag put on its cards'
    notes in Anki and taken off those that left it."""
    before = await asyncio.to_thread(exams.get, id)
    if before is None and len(await asyncio.to_thread(exams.list_all)) >= exams.MAX_EXAMS:
        raise AppError("exams.too_many", 400, max=exams.MAX_EXAMS)
    wanted = {part.lesson for part in content.lessons} | ({part.lesson for part in before.lessons} if before else set())
    found = await _lessons(wanted)
    content = content.model_copy(update={"lessons": [p for p in content.lessons if p.lesson in found]})
    after = await asyncio.to_thread(exams.save, id, content)
    profile = await ankiconnect.active_profile()
    anki = await _retag(id, before, after, profile)
    return {**exams.view(after, found, profile or ""), "anki": anki}


@router.delete("/api/exams/{id}")
async def delete_exam(id: str = Path(pattern=exams.ID)) -> dict:
    """The test deleted, its tag taken off its notes in Anki (the notes themselves stay)."""
    before = await asyncio.to_thread(exams.get, id)
    if before is None:
        raise AppError("exams.not_found", 404)
    anki = await _retag(id, before, None, await ankiconnect.active_profile())  # its filtered deck too
    await asyncio.to_thread(exams.delete, id)
    return {"deleted": True, "anki": anki}


@router.post("/api/exams/{id}/review")
async def review_exam(req: ReviewIn, id: str = Path(pattern=exams.ID)) -> dict:
    """The test revised now, on the computer: a filtered deck of its tagged cards, made
    (again) and shown in Anki; how many cards it holds."""
    exam = await asyncio.to_thread(exams.get, id)
    if exam is None:
        raise AppError("exams.not_found", 404)
    name = " ".join(req.deck.split()).replace("::", " ")  # one deck, not a hierarchy
    if exam.filtered_deck and exam.filtered_deck != name:  # named otherwise before (another language): one deck
        await ankiconnect.drop_deck(exam.filtered_deck)
    count = await ankiconnect.filtered_deck(name, exam.tag)
    await asyncio.to_thread(exams.set_filtered_deck, id, name)
    return {"deck": name, "count": count}
