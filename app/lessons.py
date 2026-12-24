"""Saved lessons: one folder per lesson under data/lessons/.

<yyyy-mm-dd-deck-slug>/
  lesson.json     deck, cards, prompt text, voice, dates
  page-1.jpg …    the photos, by their page number (a page removed by hand leaves a gap)
  audio/          mp3 of the card backs, embedded in exported packages
"""

import asyncio
import hashlib
import logging
import re
import shutil
import uuid
from collections.abc import Awaitable, Callable, Iterable, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import cast

from notosaurus_core import pictures
from notosaurus_core.cards import kept_ids
from notosaurus_core.models import MAX_PAGE_NUMBER

from . import storage
from .errors import AppError
from .models import AiCall, Card, Frame, Generated, Lesson, LessonIn, LessonSummary

log = logging.getLogger("notosaurus")

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")  # folder names we create; blocks "../"


def _root() -> Path:
    return storage.data_dir() / "lessons"


def folder(id: str) -> Path | None:
    """Folder of an existing lesson, or None (unknown or malformed id)."""
    if not ID_PATTERN.match(id):
        return None
    path = _root() / id
    return path if (path / "lesson.json").is_file() else None


def photo_path(id: str, n: int) -> Path | None:
    path = folder(id)
    return path / f"page-{n}.jpg" if path else None


def existing_folder(id: str) -> Path:
    """Folder of a lesson that must exist: lesson.not_found (404) otherwise (deleted meanwhile)."""
    path = folder(id)
    if path is None:
        raise AppError("lesson.not_found", 404)
    return path


def photo(id: str, n: int) -> bytes:
    """The lesson's photo n (from 1): photo.not_found (404) when there's none."""
    path = photo_path(id, n)
    if path is None or not path.is_file():
        raise AppError("photo.not_found", 404)
    return path.read_bytes()


def audio_dir(id: str) -> Path | None:
    path = folder(id)
    return path / "audio" if path else None


PAGE_FILE = re.compile(r"^page-([1-9][0-9]*)\.jpg$")


def _page_numbers(path: Path) -> list[int]:
    """The numbers of the pages in a lesson's folder (page-N.jpg), in order."""
    found = (PAGE_FILE.match(photo.name) for photo in path.glob("page-*.jpg"))
    # a file numbered past any page (an imported lesson's) is none
    return sorted(n for m in found if m and (n := int(m[1])) <= MAX_PAGE_NUMBER)


def pages(id: str) -> list[int]:
    """The numbers of the lesson's pages there, in order (page 3 missing: [1, 2, 4…]); none: []."""
    path = folder(id)
    return _page_numbers(path) if path else []


def photos(id: str) -> dict[int, Path]:
    """The lesson's photos by their page number, in order; a page missing is not there (never
    another in its place: a card's page is its number); none: {}."""
    path = folder(id)
    return {n: path / f"page-{n}.jpg" for n in _page_numbers(path)} if path else {}


def next_page(files: Iterable[int], cards: Iterable[Card], frames: Iterable[Frame], page_texts: Sequence[str]) -> int:
    """The number of a page added to a lesson: after the highest one used anywhere in it, its
    pages' files (`files`, their numbers), its cards' pages, their masks', its frames' and its
    pages' texts (one per page): a page missing (its file removed) is never numbered again, so
    a card that came from it never points at another, and no page is written over. As the
    phone's Lessons.nextPage (core/shared-cases.json)."""
    cards = list(cards)
    used = [
        *files,
        *(c.page for c in cards),
        *(c.mask.page for c in cards if c.mask),
        *(f.page for f in frames),
        len(page_texts),
    ]
    return max(used, default=0) + 1


# lesson.json's format; storage.migrate brings older files up to it
FORMAT = 1


def _read(path: Path) -> Lesson:
    raw = storage.read_json(path / "lesson.json")
    if raw is None:  # deleted meanwhile (another request, between a look and this reading)
        raise FileNotFoundError(path / "lesson.json")
    data = storage.migrate(raw, "lesson", FORMAT, {0: dict})
    # Its id and photos' count are its folder's (the phone's lesson.json has them too: imported)
    data = {k: v for k, v in data.items() if k not in ("id", "photo_count", "pages")}
    numbers = _page_numbers(path)
    lesson = Lesson(id=path.name, photo_count=len(numbers), pages=numbers, **data)
    # Cards saved before cards had ids: the same id at every reading, until it's saved
    for n, card in enumerate(lesson.cards):
        if not card.id:
            card.id = hashlib.sha1(f"{path.name}|{n}|{card.front}".encode()).hexdigest()[:12]
    return lesson


def with_ids(cards: list[Card]) -> list[Card]:
    """New cards (from the AI, or added) get their stable id."""
    for card in cards:
        if not card.id:
            card.id = uuid.uuid4().hex[:12]
    return cards


def _write(path: Path, lesson: Lesson) -> None:
    with_ids(lesson.cards)
    kept = lesson.model_dump(exclude={"id", "photo_count", "pages"})  # those three its folder's
    storage.write_json(path / "lesson.json", {"format": FORMAT, **kept})
    _summaries.pop(path, None)  # read again at the next listing, even within the same clock tick


# The lessons' summaries, kept between listings: a lesson is read again only when its
# file changed (written here, or by hand). Listing is then a look at the files' dates,
# not a reading of every card of every lesson; the first listing after a start reads
# them all once. Keyed by path: each data folder (tests) has its own.
_summaries: dict[Path, tuple[tuple[int, int, int], LessonSummary]] = {}


def _summary(path: Path) -> LessonSummary | None:
    try:
        stat = (path / "lesson.json").stat()
    except FileNotFoundError:
        return None
    version = (stat.st_mtime_ns, stat.st_size, stat.st_ino)  # the file replaced: a new inode
    cached = _summaries.get(path)
    if cached and cached[0] == version:
        return cached[1]
    try:
        lesson = _read(path)
    except FileNotFoundError:  # deleted between the look at its date and this reading
        _summaries.pop(path, None)
        return None
    except storage.DataTooNew as e:  # saved by a newer Notosaurus: left alone
        log.warning("Lesson %s not listed: %s", path.name, e.detail_text)
        return None
    except ValueError as e:  # unreadable (left empty by a crash, written by hand): the others listed
        log.warning("Lesson %s not listed, its lesson.json unreadable: %s", path.name, e)
        return None
    summary = LessonSummary(card_count=len(lesson.cards), **lesson.model_dump(exclude={"cards"}))
    _summaries[path] = (version, summary)
    return summary


def _new_folder(deck: str) -> Path:
    base = f"{date.today().isoformat()}-{storage.slugify(deck) or 'lesson'}"
    path, n = _root() / base, 2
    while path.exists():
        path, n = _root() / f"{base}-{n}", n + 1
    return path


def create(g: Generated, ai_calls: Sequence[AiCall] = ()) -> Lesson:
    """A new lesson, saved: what the AI made (owned by its profile) and the calls it took."""
    with storage.lock:
        path = _new_folder(g.content.deck)
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.mkdir(parents=True)
        try:
            for n, data in enumerate(g.photos, start=1):
                (tmp / f"page-{n}.jpg").write_bytes(data)
            now = storage.now()
            _write(
                tmp,
                Lesson(
                    **{
                        **g.content.model_dump(exclude={"prompt", "choice"}),
                        "child": g.content.child or "",
                        "owner": g.profile,
                        "shared": False,
                        "frames": list(g.frames),
                    },
                    ai_calls=list(ai_calls),
                    choice=g.choice,
                    page_texts=list(g.page_texts),
                    id=path.name,
                    prompt=g.prompt,
                    photo_count=len(g.photos),
                    created_at=now,
                    updated_at=now,
                ),
            )
            tmp.rename(path)  # the lesson appears complete, or not at all
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    return _read(path)


def copy(id: str, deck: str, child: str, owner: str) -> Lesson:
    """A copy of lesson `id` for another child (its `deck`, its Anki profile `owner`): the
    photos, cards, pictures and sounds, the prompt and options. New card ids: in Anki, other
    notes with their own history, even in the same collection. Not sent yet; no AI calls
    (nothing asked of the AI: its costs stay the original's)."""
    with storage.lock:
        source = existing_folder(id)
        lesson = _read(source)
        path = _new_folder(deck)
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.mkdir(parents=True)
        try:
            for photo in source.glob("page-*.jpg"):
                shutil.copy2(photo, tmp / photo.name)
            if (source / "audio").is_dir():  # read aloud: by what it says, whatever the card
                shutil.copytree(source / "audio", tmp / "audio")
            cards = []
            for card in lesson.cards:
                new_id = uuid.uuid4().hex[:12]
                picture = card.picture
                if picture and pictures.NAME.match(picture) and (source / "images" / picture).is_file():
                    picture = re.sub(r"^picture-[a-z0-9]+-", f"picture-{new_id}-", picture)  # named after its card
                    (tmp / "images").mkdir(exist_ok=True)
                    shutil.copy2(source / "images" / card.picture, tmp / "images" / picture)
                    origin = card.picture_source
                    if origin is not None and origin.sources:  # a figure's sources, named after it too
                        kept = pictures.kept_sources(source / "images", origin)
                        sources = pictures.keep_sources(tmp / "images", picture, kept)
                        origin = origin.model_copy(update={"sources": sources})
                else:
                    picture, origin = "", card.picture_source
                cards.append(card.model_copy(update={"id": new_id, "picture": picture, "picture_source": origin}))
            now = storage.now()
            changes = {"id": path.name, "deck": deck, "child": child, "owner": owner, "shared": False, "cards": cards}
            reset = {"ai_calls": [], "anki_notes": {}, "created_at": now, "updated_at": now, "exported_at": None}
            _write(tmp, lesson.model_copy(update={**changes, **reset}))
            tmp.rename(path)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    return _read(path)


def get(id: str) -> Lesson | None:
    path = folder(id)
    try:
        return _read(path) if path else None
    except FileNotFoundError:  # deleted since folder() found it
        return None
    except ValueError as e:  # unreadable (left empty by a crash): as if there were none
        log.warning("Lesson %s unreadable: %s", id, e)
        return None


def list_all() -> list[LessonSummary]:
    root = _root()
    if not root.is_dir():
        return []
    paths = [p for p in root.iterdir() if not p.name.startswith(".")]  # .…tmp: being created
    summaries = [s for p in paths if (s := _summary(p))]
    present = set(paths)
    for gone in [p for p in _summaries if p.parent == root and p not in present]:
        del _summaries[gone]  # deleted lessons
    return sorted(summaries, key=lambda s: (s.updated_at, s.id), reverse=True)


# What a content update may change: the lesson's content, never its sharing
CONTENT = set(LessonIn.model_fields) - {"shared"}


def update(id: str, changes: LessonIn, share: bool | None = None) -> Lesson | None:
    """Save the lesson's content. Sharing only changes through `share`, after the
    caller checked it's the owner's profile (content updates never touch it)."""
    return _save(id, changes.model_dump(include=CONTENT, exclude_none=True), share)


def exported(id: str, sent: Lesson) -> Lesson | None:
    """Mark the lesson as sent to Anki (or exported) as it was in `sent`, saved before the send
    began. Its content is left as it is now: edited while it was being sent, the edit stays, and
    the lesson reads as changed since."""
    with storage.lock:
        path = folder(id)
        if not path:
            return None
        lesson = _read(path)
        same = all(getattr(lesson, f) == getattr(sent, f) for f in CONTENT)
        now = storage.now()
        lesson = lesson.model_copy(update={"exported_at": now})
        lesson = lesson.model_copy(update={"updated_at": now if same else _changed_at(lesson)})
        _write(path, lesson)
    return lesson


def corrected(id: str, before: list[Card], changes: LessonIn) -> Lesson | None:
    """Save a correction the AI made of the cards `before`: merged card by card into the lesson's
    as they are now (merged_cards), in the correction's order, the cards added meanwhile last. A
    card described anew by the correction takes its picture's fields from it: one drawn meanwhile
    shows what the card no longer says."""
    with storage.lock:
        path = folder(id)
        if not path:
            return None
        was = {c.id: c for c in before}
        made = {c.id: c for c in changes.cards}
        cards = []
        for card in merged_cards(before, changes.cards, _read(path).cards):
            old, new = was.get(card.id), made.get(card.id)
            if old and new and any(getattr(old, f) != getattr(new, f) for f in pictures.DESCRIBED):
                card = card.model_copy(update={f: getattr(new, f) for f in pictures.READY})
            cards.append(card)
        order = {c.id: n for n, c in enumerate(changes.cards)}
        cards.sort(key=lambda c: order.get(c.id, len(order)))
        return update(id, changes.model_copy(update={"cards": cards}))


def _save(
    id: str,
    content: dict,
    share: bool | None = None,
    cards: tuple[list[Card], list[Card]] | None = None,
) -> Lesson | None:
    """`cards`: an edit's cards, before and after it, merged into the lesson's as they are
    now (merged_cards), in place of a `cards` in `content`. Nothing changed: nothing saved, its
    date kept (a lesson saved anew reads as changed since its send)."""
    with storage.lock:
        path = folder(id)
        if not path:
            return None
        old = _read(path)
        if cards:
            content = {**content, "cards": [c.model_dump() for c in merged_cards(*cards, old.cards)]}
        # Validated again (not model_copy): the cards become Card objects, not dicts
        lesson = Lesson(
            **{
                **old.model_dump(),
                **content,
                **({"shared": share} if share is not None else {}),
            }
        )
        if lesson == old:
            return old
        lesson.updated_at = _changed_at(old)
        _write(path, lesson)
    return lesson


def merged_cards(before: list[Card], after: list[Card], now: list[Card]) -> list[Card]:
    """The cards an edit made of `before` (`after`), merged into the lesson's as saved now
    (`now`), card by card (by id): of each card the edit changed, only the fields it changed
    (a picture drawn: its picture's; the card's text the page saved meanwhile stays); a card
    added since kept (the next pages' cards, a /complete ending while pictures were drawn),
    one the edit removed gone, one it added at the end. A picture the edit drew for a card
    described anew meanwhile, or given another picture meanwhile (stale_picture): none of its
    picture's fields, the card left as it is now. Without ids to go by (or twice the same): `after`, as it is."""
    lists = (before, after, now)
    if any(not all(c.id for c in cards) or len({c.id for c in cards}) != len(cards) for cards in lists):
        return after
    was = {c.id: c for c in before}
    made = {c.id: c for c in after}
    merged = []
    for card in now:
        old, new = was.get(card.id), made.get(card.id)
        if old is None:  # added since
            merged.append(card)
        elif new is not None:  # else removed by the edit
            changed = {f: getattr(new, f) for f in type(card).model_fields if getattr(new, f) != getattr(old, f)}
            if stale_picture(old, new, card):
                changed = {f: v for f, v in changed.items() if f not in pictures.READY}
            merged.append(card.model_copy(update=changed, deep=True) if changed else card)
    return merged + [c for c in after if c.id not in was]


def stale_picture(before: Card, after: Card, now: Card) -> bool:
    """The picture an edit gave a card (`before` → `after`) no longer the card's to take: its
    picture changed meanwhile in the lesson as saved `now` (another edit gave it one: a photo
    the user chose while a batch drew it, written over then pruned), or it was drawn from what
    the card no longer says, its description (pictures.DESCRIBED) changed meanwhile (a
    correction saved while it was drawn), not to what the edit set itself. The user's own photo is not drawn
    from it (chosen as the card's, kept); nor is a picture removed."""
    if not after.picture or after.picture == before.picture:
        return False
    if after.picture_source is not None and after.picture_source.source == "photo":
        return False
    if now.picture not in (before.picture, after.picture):
        return True
    described = [tuple(getattr(c, f) for f in pictures.DESCRIBED) for c in (before, after, now)]
    return described[2] not in (described[0], described[1])


# The lessons an edit is changing (their id → how many edits): a picture it writes is in
# images/ before it is in the saved lesson (routes/pictures.prune_pictures waits)
_editing: dict[str, int] = {}


def being_edited(id: str) -> bool:
    """An edit is changing the lesson (lessons.edit): a picture may be drawn, not saved yet."""
    return _editing.get(id, 0) > 0


async def edit[T](id: str, change: Callable[[Lesson], T | Awaitable[T]]) -> tuple[Lesson, T]:
    """Change the lesson in place (a route's cards, pictures, frames…): `change` gets a
    working copy (cards and frames its own, deep copies) and may take its time (an AI
    call); what it changed in the content is then saved as `update` saves it (sharing
    never, the rest read again then: changed meanwhile elsewhere, it stays). If `change`
    fails, nothing is saved. The saved lesson and what `change` returned. Its cards merged
    card by card into the lesson's as they are then (merged_cards): a picture drawn for minutes
    drops no card added meanwhile.

    The lesson is read outside the lock on purpose: `change` may wait seconds for the AI,
    and holding storage.lock that long would stall every other write. Not a race but a
    choice: `_save` merges field by field, writing only the fields `change` modified over
    the lesson as it is then, so a concurrent change to other fields is kept. The save
    runs in a worker thread, off the event loop (storage.lock serializes the threads).
    `change` changing nothing: nothing saved, the lesson as it is then (its date kept)."""
    before = get(id)
    if before is None:
        raise AppError("lesson.not_found", 404)
    draft = before.model_copy(deep=True)
    _editing[id] = _editing.get(id, 0) + 1
    try:
        outcome = change(draft)
        # cast: an awaitable `change` gives its T once awaited (pyright can't tell)
        result = cast("T", await outcome) if isinstance(outcome, Awaitable) else outcome
        changed = {f for f in CONTENT if getattr(draft, f) != getattr(before, f)}
        content = draft.model_dump(include=changed - {"cards"})
        cards = (before.cards, draft.cards) if "cards" in changed else None
        # Nothing changed (a picture decided, not yet chosen): not saved, its date kept (a
        # lesson saved anew reads as changed since its send)
        saved = await asyncio.to_thread(_save, id, content, cards=cards) if changed else get(id)
    finally:
        if _editing[id] > 1:
            _editing[id] -= 1
        else:
            del _editing[id]
    if saved is None:  # deleted meanwhile
        raise AppError("lesson.not_found", 404)
    return saved, result


def keep_picture(id: str, before: Card, after: Card) -> None:
    """The picture an edit just gave a card (`before` → `after`), saved at once, not with the
    edit's end: the page shows it already (checked, drawn again, it must be the lesson's), and an
    edit stopped later (an error, the app closed) keeps those made. That card alone merged into
    the lesson as saved now (merged_cards). Cards without ids to go by: with the edit's end."""
    with storage.lock:
        lesson = get(id)
        ids = [c.id for c in lesson.cards] if lesson else []
        if after.id and after.id in ids and all(ids) and len(set(ids)) == len(ids):
            _save(id, {}, cards=([before], [after]))


def _changed_at(old: Lesson) -> str:
    """Now, as a change's date: after its last send, even in the same second (the dates are
    to the second): the page says "Update in Anki" for a lesson changed since it was sent."""
    now = storage.now()
    if old.exported_at and now <= old.exported_at:
        return (datetime.fromisoformat(old.exported_at) + timedelta(seconds=1)).isoformat(timespec="seconds")
    return now


def regenerated(id: str, g: Generated, calls: Sequence[AiCall] = ()) -> Lesson | None:
    """A new generation in place of the lesson's content: its cards, photos, frames and
    prompt replaced; its owner, sharing, dates and AI calls kept (the new ones added)."""
    with storage.lock:
        path = folder(id)
        if not path:
            return None
        old = _read(path)
        for photo in path.glob("page-*.jpg"):
            photo.unlink()
        for n, data in enumerate(g.photos, start=1):
            (path / f"page-{n}.jpg").write_bytes(data)
        # A card made again keeps its id, so its note in Anki and its history (cards.kept_ids)
        for card, kept in zip(g.content.cards, kept_ids(g.content.cards, old.cards), strict=True):
            card.id = card.id or kept
        # images/ is kept: "Undo" brings back the old cards with their pictures (pruned once it no
        # longer can: the page asks, routes/pictures.prune_pictures)
        lesson = Lesson(
            **{
                **old.model_dump(),
                **g.content.model_dump(include=CONTENT, exclude_none=True),
                "id": id,
                "prompt": g.prompt,
                "choice": g.choice,
                "page_texts": list(g.page_texts),
                "frames": list(g.frames),
                "photo_count": len(g.photos),
                "ai_calls": [*old.ai_calls, *calls],
                "updated_at": _changed_at(old),
            }
        )
        _write(path, lesson)
    return _read(path)


def completed(id: str, g: Generated, calls: Sequence[AiCall] = ()) -> Lesson | None:
    """The lesson's next pages added: their photos after its own, their cards after its
    cards (those untouched: their ids, so their notes in Anki, stay). `g`'s cards (their page,
    their mask) and frames count pages from the first new photo; numbered here from the
    lesson's next page (next_page: a number never used in it, so never a file written over).
    Only its cards, photos, frames and page texts are taken (the deck, voice… stay the
    lesson's)."""
    cards = g.content.cards
    with storage.lock:
        path = folder(id)
        if not path:
            return None
        old = _read(path)
        before = next_page(old.pages, old.cards, old.frames, old.page_texts) - 1
        for n, data in enumerate(g.photos, start=before + 1):
            (path / f"page-{n}.jpg").write_bytes(data)
        for card in cards:
            if card.mask:
                card.mask.page += before
            if card.page:  # 0: unknown, stays so
                card.page += before
        texts = old.page_texts
        if any(g.page_texts):  # one per page: the earlier pages' ("" without a PDF), then these
            texts = [*old.page_texts, *[""] * (before - len(old.page_texts)), *g.page_texts]
        lesson = old.model_copy(
            update={
                "cards": [*old.cards, *cards],
                "frames": [*old.frames, *(f.model_copy(update={"page": f.page + before}) for f in g.frames)],
                "page_texts": texts,
                "ai_calls": [*old.ai_calls, *calls],
                "updated_at": _changed_at(old),
            }
        )
        _write(path, lesson)
    return _read(path)


def set_anki_notes(id: str, profile: str, notes: dict[str, int]) -> None:
    """The lesson's notes in that Anki profile after a send, by card id (not a content
    change: its place in the list stays)."""
    with storage.lock:
        path = folder(id)
        if path:
            lesson = _read(path)
            _write(path, lesson.model_copy(update={"anki_notes": {**lesson.anki_notes, profile: notes}}))


def add_ai_calls(id: str, calls: list[AiCall]) -> None:
    """Keep the AI calls of a correction with the lesson (not a content change)."""
    if not calls:
        return
    with storage.lock:
        path = folder(id)
        if path:
            lesson = _read(path)
            _write(path, lesson.model_copy(update={"ai_calls": [*lesson.ai_calls, *calls]}))


def set_access(id: str, owner: str | None = None, shared: bool | None = None) -> Lesson | None:
    """Change who a lesson belongs to (settings page). Not a content change: the
    lesson keeps its place in the list."""
    changes = {k: v for k, v in {"owner": owner, "shared": shared}.items() if v is not None}
    with storage.lock:
        path = folder(id)
        if not path:
            return None
        lesson = _read(path).model_copy(update=changes)
        _write(path, lesson)
    return lesson


def delete(id: str) -> bool:
    with storage.lock:
        path = folder(id)
        if not path:
            return False
        shutil.rmtree(path)
    return True
