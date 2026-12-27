"""The long rules many calls share (a figure family's: the maps', geometry's, the solids'), kept at Google for
a few minutes (Gemini's explicit context cache): each call then pays a tenth of their price, where
Gemini's automatic cache rarely takes them (measured: one map in five). The first call of the rules
makes the cache and uses it, as do the next ones, whatever the lesson or the user: the rules only,
nothing of a lesson, are kept there. Making it costs what sending them once does: a call that stays
alone pays a tenth more, a second one pays it back. Used, it is made to last again; unused, it goes
by itself.

What was made is remembered by this process alone (_KEPT): started again, or another instance of the
relay, it makes its own. A cache that can't be made or used never fails a call: the rules are sent
with it, as without this module."""

import asyncio
import hashlib
import json
import logging
import time
from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..config import AIConfig
from ..prompts import SYSTEM_PROMPT

if TYPE_CHECKING:
    from google import genai

log = logging.getLogger("notosaurus")

TTL_S = 300
MARGIN_S = 40  # not used so near its end: a light call takes up to 30 s
MAKING_S = 6  # how long a call waits for the cache (made in 2 to 3 s), then sent whole
# Google refuses fewer than 4,096 tokens: shorter rules (3,930 tokens in 13,530 characters) aren't tried
MIN_CHARS = 14_000
REFUSED_S = 3600  # refused (a free key, a model without it…): not asked again before this
FAILED_S = 120  # …but overloaded, without quota, not reached: soon

_NO_CONTENT = {"no_content": True}


@dataclass
class _Kept:
    """One rules' cache, for a client's account and a model (monotonic times)."""

    name: str = ""  # Google's, once made
    until: float = 0.0  # its end
    not_before: float = 0.0  # refused or failed: not made before this
    task: "asyncio.Task | None" = None  # being made, or made to last


_KEPT: dict[str, _Kept] = {}


def _key(s: AIConfig, model: str, system: str) -> str:
    """The rules changed, another account, place or model: another cache."""
    said = json.dumps([s.gemini_options(), model, system], sort_keys=True)
    return hashlib.sha256(said.encode()).hexdigest()


async def ready(client: "genai.Client", s: AIConfig, model: str, system: str) -> "tuple[str, asyncio.Task | None]":
    """The name of these rules' cache ("": send them whole), and its making when this call
    started it (else None): what it cost is asked once the call is answered (`written`)."""
    # The cards' rules (each lesson's) aren't kept: under the minimum, what follows them differs
    if len(system) < MIN_CHARS or system == SYSTEM_PROMPT:
        return "", None
    kept, now = _KEPT.setdefault(_key(s, model, system), _Kept()), time.monotonic()
    if kept.name and now < kept.until - MARGIN_S:
        if now > kept.until - TTL_S / 2 and not _busy(kept):
            kept.task = asyncio.create_task(_lengthened(client, kept))
        return kept.name, None
    if not _busy(kept):
        kept.name = ""
        if now < kept.not_before:
            return "", None
        kept.task = asyncio.create_task(_made(client, kept, model, system))
        mine = True
    else:
        mine = False
    task = kept.task
    if task is None or task.get_loop() is not asyncio.get_running_loop():
        return "", None  # made by another thread's loop: not waited for from this one
    await asyncio.wait({task}, timeout=MAKING_S)
    return kept.name, task if mine else None


def written(making: "asyncio.Task | None") -> int:
    """The tokens paid to make a cache, by the call that started it: asked once it is answered, a
    cache too long to wait for (MAKING_S) being made meanwhile, and paid all the same."""
    return making.result() if making and making.done() and not making.cancelled() else 0


def lost(name: str) -> None:
    """Google no longer has this cache (or refuses it): forgotten, made again when needed."""
    for kept in _KEPT.values():
        if kept.name == name:
            kept.name, kept.until = "", 0.0


def _busy(kept: _Kept) -> bool:
    return kept.task is not None and not kept.task.done() and not kept.task.get_loop().is_closed()


async def _made(client: "genai.Client", kept: _Kept, model: str, system: str) -> int:
    """Make the cache; the tokens written (paid once, whole), 0 when it wasn't made."""
    from google.genai import errors, types

    try:
        config = types.CreateCachedContentConfig(system_instruction=system, ttl=f"{TTL_S}s")
        started = time.monotonic()
        made: Any = await client.aio.caches.create(model=model, config=config)
        kept.until, kept.name = started + TTL_S, made.name or ""
        return (made.usage_metadata and made.usage_metadata.total_token_count) or 0
    except Exception as e:  # whatever it is, the drawing goes on without it
        code = getattr(e, "code", None)
        refused = isinstance(e, errors.ClientError) and code != 429
        kept.not_before = time.monotonic() + (REFUSED_S if refused else FAILED_S)
        log.warning("Gemini cache not made: %s %s", type(e).__name__, code or "", extra=_NO_CONTENT)
        return 0


async def _lengthened(client: "genai.Client", kept: _Kept) -> None:
    """Used: TTL_S more from now. Not done, it ends when it was to end."""
    from google.genai import types

    with suppress(Exception):
        started, name = time.monotonic(), kept.name
        await client.aio.caches.update(name=name, config=types.UpdateCachedContentConfig(ttl=f"{TTL_S}s"))
        if kept.name == name:
            kept.until = started + TTL_S
