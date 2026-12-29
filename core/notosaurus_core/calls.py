"""What every AI call shares: the photos sent (Image), the errors the page translates
(ExtractionError), each call recorded with its model, tokens and cost (recording,
record), and the cards read as the AI writes them (CardStream, OnCard)."""

import json
import re
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime

from . import prices
from .config import AIConfig
from .errors import AppError
from .models import AiCall, CallKind

# The photos one call to the AI takes at most (the relay's cap: relay_api): a lesson holds more
MAX_IMAGES = 10

# What the user is told while waiting (relay_api.AiStep), set by `telling`.
_telling: ContextVar[Callable[[dict], object] | None] = ContextVar("notosaurus_ai_steps", default=None)


@contextmanager
def telling(step: Callable[[dict], object]) -> Iterator[None]:
    """The AI's steps inside told to `step` as they happen (relay_api.AiStep: it is slow
    to answer, the fallback model asked, the figures described), for the page to say."""
    token = _telling.set(step)
    try:
        yield
    finally:
        _telling.reset(token)


def tell(step: dict) -> None:
    """A step of the AI, told if someone listens (`telling`)."""
    listener = _telling.get()
    if listener is not None:
        listener(step)


# The AI calls of the request being handled (kind, list), set by `recording`.
_recording: ContextVar[tuple[CallKind, list[AiCall]] | None] = ContextVar("notosaurus_ai_calls", default=None)


@contextmanager
def recording(kind: CallKind) -> Iterator[list[AiCall]]:
    """Collect the AI calls made inside, with their model, tokens and cost, to keep
    them with the lesson ("extract" or "revise"). Calls that failed after the model
    answered are kept too: they are paid for."""
    calls: list[AiCall] = []
    token = _recording.set((kind, calls))
    try:
        yield calls
    finally:
        _recording.reset(token)


async def record(
    s: AIConfig,
    provider: str,
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    cost: float | None = None,
    image_tokens: int = 0,
    cached_tokens: int = 0,
) -> None:
    """Note an answered call; without a cost from the service, estimate it (`image_tokens`:
    the output's that are a picture drawn, at the image's price; `cached_tokens`: the input's read
    from Gemini's cache, at a tenth of it)."""
    current = _recording.get()
    if current is None:  # e.g. the settings page's connection test
        return
    kind, calls = current
    exact = cost is not None
    if cost is None and input_tokens is not None:
        cost = await prices.estimate(s.llm, model, input_tokens, output_tokens or 0, image_tokens, cached_tokens)
    calls.append(
        AiCall(
            at=datetime.now().isoformat(timespec="seconds"),
            kind=kind,
            provider=provider,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=cost,
            exact=exact,
        )
    )


# The texts of the answers given up on, never logged (a lesson is in them), set by `keeping_dropped`
_dropped: ContextVar[list[str] | None] = ContextVar("notosaurus_dropped_answers", default=None)


@contextmanager
def keeping_dropped() -> Iterator[list[str]]:
    """Collect the text of each endless answer given up on inside (the bench: what was the AI
    writing?). Kept nowhere otherwise."""
    texts: list[str] = []
    token = _dropped.set(texts)
    try:
        yield texts
    finally:
        _dropped.reset(token)


def dropped(text: str) -> None:
    """An answer given up on, kept if someone asked for it (`keeping_dropped`)."""
    texts = _dropped.get()
    if texts is not None:
        texts.append(text)


@dataclass
class Image:
    data: bytes
    media_type: str  # image/jpeg, image/png, image/webp or image/gif; or a recording (transcribe)
    preview: bool = False  # a small picture to recognise, nothing to read on it: seen coarsely, for less


# Told each card as soon as the AI has written it ({"front", "back"…} as the AI fills
# them), or None: the cards told so far are dropped (another model starts again)
OnCard = Callable[[dict | None], Awaitable[None]]


class ExtractionError(AppError):
    """The AI provider failed; `code` is translated by the page (errors.* keys)."""

    status = 502


# An AI at times never ends its answer: the same cards again and again, or one text without
# end, up to the most its model may write (seen: 7 minutes, 30 times a lesson's price, no
# card kept). Told by as many cards written already, by so long a text without a card
# completed (a rich card, its helps and its figure described: 2,000 characters or so), or
# sooner by a few words' field gone on so long: the part's name, where it writes its notes, the tags.
REPEATS_MOST = 8
WITHOUT_CARD_MOST = 12_000
SHORT_FIELD_MOST = 300
_SHORT_FIELD = re.compile(r'"subdeck"\s*:\s*"((?:[^"\\]|\\.)*)$|"tags"\s*:\s*\[([^\]]*)$')  # still being written


class CardStream:
    """The cards of a JSON answer being written ({"cards": [{…}, {…}…], …}): fed the
    text as it comes, it gives each card once it is complete. `endless`: whether the answer
    looks like one that will never end."""

    def __init__(self) -> None:
        self.text = ""
        self.at: int | None = None  # where the next card may start, once "cards": [ is read
        self._seen: set[str] = set()
        self._repeats = 0

    @property
    def endless(self) -> bool:
        card = self.text[self.at or 0 :]  # the one being written
        short = _SHORT_FIELD.search(card)
        return (
            self._repeats >= REPEATS_MOST
            or len(card) > WITHOUT_CARD_MOST
            or (short is not None and len(short[1] or short[2] or "") > SHORT_FIELD_MOST)
        )

    def feed(self, more: str) -> list[dict]:
        cards = self._completed(more)
        for card in cards:
            # What it shows: a question asked of several figures, labels or choices is no repeat
            shown = ("front", "back", "choices", "mask", "figure", "picture_prompt")
            key = json.dumps([card.get(k) for k in shown])
            self._repeats += key in self._seen
            self._seen.add(key)
        return cards

    def _completed(self, more: str) -> list[dict]:
        self.text += more
        if self.at is None:
            found = re.search(r'"cards"\s*:\s*\[', self.text)
            if not found:
                return []
            self.at = found.end()
        cards = []
        while (end := self._object_end(self.at)) is not None:
            start = self.text.index("{", self.at)
            with suppress(ValueError):  # not a card after all: skipped
                cards.append(json.loads(self.text[start : end + 1]))
            self.at = end + 1
        return cards

    def _object_end(self, i: int) -> int | None:
        """Where the next card's object (from `i` on) closes; None when it isn't complete
        yet (or the list is over)."""
        while i < len(self.text) and self.text[i] in " \t\r\n,":
            i += 1
        if i >= len(self.text) or self.text[i] != "{":
            return None
        depth, quoted, escaped = 0, False, False
        for j in range(i, len(self.text)):
            c = self.text[j]
            if quoted:
                if escaped:
                    escaped = False
                elif c == "\\":
                    escaped = True
                elif c == '"':
                    quoted = False
            elif c == '"':
                quoted = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return j
        return None
