"""The tests to prepare ("Contrôles"): a name, a date, and the lessons to revise for it,
each whole or some of its cards, from any decks.

Each test is a tag on its cards' notes in Anki, `Exam::<name>`: Anki's custom study
("study by card state or tag") then gathers them in one session, whatever their lessons,
and gives them back to their decks after. The tag is put on the notes the lessons have
in Anki already (Lesson.anki_notes) and on those sent later (anki.notes' extra tags).

data/exams.json: {"format": 2, "exams": [...], "pending": {id: {Anki profile: the test as
that profile's notes still have it, or null}}}: a change made while Anki was closed (or
failing, or open on another child's profile) waits there, its tags put on and taken off
once that profile is open (exams.pending).
"""

import re

from pydantic import BaseModel, Field

from . import lessons, storage
from .errors import AppError
from .models import Lesson

FORMAT = 2
ANY = ""  # exams.pending: whichever profile opens first (none known to have the notes)
TAG_PREFIX = "Exam::"
MAX_EXAMS = 50
ID = r"^[a-z0-9-]{1,40}$"


class ExamLesson(BaseModel):
    lesson: str = Field(pattern=lessons.ID_PATTERN.pattern)
    cards: list[str] | None = Field(default=None, max_length=500)  # card ids; None: every card


class ExamIn(BaseModel):
    """What the page sends: the name, the date, the lessons."""

    name: str = Field(min_length=1, max_length=60)
    date: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    lessons: list[ExamLesson] = Field(default_factory=list, max_length=50)


class Exam(ExamIn):
    id: str = Field(pattern=ID)
    created_at: str = ""
    filtered_deck: str = ""  # the deck "Revise now" made in Anki (the computer), deleted with the test

    @property
    def tag(self) -> str:
        return TAG_PREFIX + tag_text(self.name)


def tag_text(name: str) -> str:
    """The name as an Anki tag's last part: no space (they separate tags), none of the
    characters Anki's search or hierarchy use."""
    text = re.sub(r"\s+", "_", re.sub(r'[:"*\\]', " ", name).strip())
    return text or "exam"


def _path():
    return storage.data_dir() / "exams.json"


def _format_2(data: dict) -> dict:
    """Format 1 kept one state a test, whichever profile opened."""
    return {**data, "pending": {i: {ANY: e} for i, e in data.get("pending", {}).items()}}


def _read() -> dict:
    data = storage.read_json(_path())
    return storage.migrate(data, "exams", FORMAT, {1: _format_2}) if data else {}


def list_all() -> list[Exam]:
    with storage.lock:
        return [Exam(**e) for e in _read().get("exams", [])]


def _write(exams: list[Exam], pending: dict | None = None) -> None:
    if pending is None:  # kept as it is
        pending = _read().get("pending", {})
    storage.write_json(_path(), {"format": FORMAT, "exams": [e.model_dump() for e in exams], "pending": pending})


def pending() -> dict[str, dict[str, Exam | None]]:
    """The tests changed while Anki couldn't follow: {id: {profile: the test as its notes
    still have it (its tag, its notes); None: made since}}."""
    with storage.lock:
        waiting = _read().get("pending", {})
        return {i: {p: Exam(**e) if e else None for p, e in states.items()} for i, states in waiting.items()}


def set_pending(id: str, states: dict[str, Exam | None]) -> None:
    """The profiles whose notes haven't followed the test yet, each with the test as they
    still have it; none: every one has."""
    with storage.lock:
        waiting = pending()
        if waiting.get(id, {}) == states:  # nothing to change: no write
            return
        waiting = {i: s for i, s in {**waiting, id: states}.items() if s}
        dumped = {i: {p: e.model_dump() if e else None for p, e in s.items()} for i, s in waiting.items()}
        _write(list_all(), dumped)


def same_tag(id: str, name: str) -> bool:
    """Another test with this name's tag: Anki tells tags apart without their case, so
    "Maths lundi" and "maths lundi" would tag the same notes."""
    tag = tag_text(name).casefold()
    return any(e.id != id and tag_text(e.name).casefold() == tag for e in list_all())


def get(id: str) -> Exam | None:
    return next((e for e in list_all() if e.id == id), None)


def save(id: str, content: ExamIn) -> Exam:
    """The test saved under `id` (made, or changed: its name, date, lessons); refused when
    another test has its tag (same_tag), checked under the same lock: two at once can't both pass."""
    with storage.lock:
        if same_tag(id, content.name):
            raise AppError("exams.same_name", 400)
        exams = list_all()
        found = next((e for e in exams if e.id == id), None)
        kept = {"created_at": found.created_at, "filtered_deck": found.filtered_deck} if found else {}
        exam = Exam(id=id, **{"created_at": storage.now(), **kept}, **content.model_dump())
        exams = [exam if e.id == id else e for e in exams] if found else [*exams, exam]
        _write(exams)
    return exam


def set_filtered_deck(id: str, name: str) -> None:
    with storage.lock:
        exams = list_all()
        _write([e.model_copy(update={"filtered_deck": name}) if e.id == id else e for e in exams])


def delete(id: str) -> bool:
    with storage.lock:
        exams = list_all()
        kept = [e for e in exams if e.id != id]
        if len(kept) != len(exams):
            _write(kept)
    return len(kept) != len(exams)


def forget_lesson(lesson_id: str) -> None:
    """A lesson deleted: out of every test."""
    with storage.lock:
        exams = list_all()
        changed = [e.model_copy(update={"lessons": [x for x in e.lessons if x.lesson != lesson_id]}) for e in exams]
        if changed != exams:
            _write(changed)


# --- What a test tags -----------------------------------------------------------------


def card_tags(lesson_id: str, card_ids: list[str], exams: list[Exam] | None = None) -> dict[str, list[str]]:
    """The tests' tags of each of the lesson's cards (card id → tags; cards in no test
    left out): put on their notes when they are sent."""
    found: dict[str, list[str]] = {}
    for exam in list_all() if exams is None else exams:
        for part in exam.lessons:
            if part.lesson == lesson_id:
                for card in card_ids if part.cards is None else [c for c in part.cards if c in card_ids]:
                    found.setdefault(card, []).append(exam.tag)
    return found


def notes_of(exam: Exam | ExamIn, found: dict[str, Lesson], profile: str) -> set[int]:
    """The notes in Anki (`profile`'s) of the test's cards: those the lessons recorded
    when they were sent."""
    ids: set[int] = set()
    for part in exam.lessons:
        lesson = found.get(part.lesson)
        if lesson is None:
            continue
        notes = lesson.anki_notes.get(profile, {})
        cards = [c.id for c in lesson.cards] if part.cards is None else part.cards
        ids.update(notes[c] for c in cards if c in notes)
    return ids


def retagging(
    before: Exam | None, after: Exam | None, found: dict[str, Lesson], profile: str
) -> tuple[dict[str, set[int]], dict[str, set[int]]]:
    """The tags to add and to remove ({tag: notes}) so that Anki's notes follow a change
    of the test (`before` → `after`; None: made, or deleted)."""
    add: dict[str, set[int]] = {}
    remove: dict[str, set[int]] = {}
    old = notes_of(before, found, profile) if before else set()
    new = notes_of(after, found, profile) if after else set()
    if before and after and before.tag == after.tag:
        if new - old:
            add[after.tag] = new - old
        if old - new:
            remove[after.tag] = old - new
    else:
        if before and old:
            remove[before.tag] = old
        if after and new:
            add[after.tag] = new
    return add, remove


# --- What the page shows ---------------------------------------------------------------


def common_deck(decks: list[str]) -> str:
    """The deck holding every one of these (itself or a subdeck): where Anki's custom
    study finds all the test's cards; "" when they share none."""
    parts = [d.strip().split("::") for d in decks if d.strip()]
    if not parts:
        return ""
    common: list[str] = []
    for level in zip(*parts, strict=False):
        if len({p.casefold() for p in level}) != 1:
            break
        common.append(level[0])
    return "::".join(common)


def view(exam: Exam, found: dict[str, Lesson], profile: str) -> dict:
    """The test as the page shows it: its lessons that still exist, each with how many
    of its cards are in the test and how many of those are in Anki; the tag; where to
    find them in Anki."""
    parts = []
    for part in exam.lessons:
        lesson = found.get(part.lesson)
        if lesson is None:
            continue
        ids = [c.id for c in lesson.cards]
        chosen = ids if part.cards is None else [c for c in part.cards if c in ids]
        notes = lesson.anki_notes.get(profile, {})
        parts.append(
            {
                "lesson": part.lesson,
                "cards": part.cards,
                "deck": lesson.deck,
                "total": len(chosen),
                "in_anki": sum(c in notes for c in chosen),
            }
        )
    return {
        **exam.model_dump(exclude={"lessons"}),
        "lessons": parts,
        "tag": exam.tag,
        "deck": common_deck([p["deck"] for p in parts]),
        "search": f"tag:{exam.tag}",
    }
