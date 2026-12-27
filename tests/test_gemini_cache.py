"""The long rules of the figures kept at Google (gemini_cache.py): made at the first drawing,
used by it and the next ones, made to last, and never failing a drawing."""

import asyncio
import types as py_types

import pytest
from google.genai import errors, types

from notosaurus_core import ai, prices, typst_families
from notosaurus_core.calls import recording
from notosaurus_core.config import AIConfig
from notosaurus_core.figures_typst import Figure
from notosaurus_core.prompts import SYSTEM_PROMPT
from notosaurus_core.providers import gemini, gemini_cache

S = AIConfig(llm="gemini", model="gemini-3.8-flash", gemini_api_key="k")
RULES = "a rule of the maps. " * 1000
TOKENS = 4800


def _refused(code: int) -> errors.ClientError:
    return errors.ClientError(code, {"error": {"code": code, "message": "no such cache", "status": "X"}})


class CachingGemini:
    """A Gemini and its caches. `asked`: for each call, the cache it named and the rules it sent."""

    def __init__(self, refuses: int = 0):
        self.refuses, self.asked, self.made, self.lengthened, self.gone = refuses, [], [], [], set()
        self.aio = py_types.SimpleNamespace(
            models=py_types.SimpleNamespace(generate_content=self.generate),
            caches=py_types.SimpleNamespace(create=self.create, update=self.update),
        )

    async def create(self, model, config):
        await asyncio.sleep(0.01)
        if self.refuses:
            self.made.append("refused")
            raise _refused(self.refuses)
        self.made.append(f"cachedContents/{len(self.made) + 1}")
        assert config.system_instruction.startswith(RULES)
        return types.CachedContent(
            name=self.made[-1], usage_metadata=types.CachedContentUsageMetadata(total_token_count=TOKENS)
        )

    async def update(self, name, config):
        self.lengthened.append(name)

    async def generate(self, model, contents, config):
        self.asked.append((config.cached_content, config.system_instruction))
        if config.cached_content in self.gone:
            raise _refused(403)
        usage = types.GenerateContentResponseUsageMetadata(
            prompt_token_count=TOKENS + 100,
            candidates_token_count=40,
            cached_content_token_count=TOKENS if config.cached_content else None,
        )
        candidate = py_types.SimpleNamespace(finish_reason=types.FinishReason.STOP)
        return py_types.SimpleNamespace(usage_metadata=usage, candidates=[candidate], text='{"typst": "x"}')


@pytest.fixture
def google(monkeypatch):
    fake = CachingGemini()
    monkeypatch.setattr(gemini, "_gemini_client", lambda s: fake)
    return fake


async def _draw(s: AIConfig = S, system: str = RULES):
    return await ai._ask_provider(s, [], "a map", Figure, system, light=True)


def _drawn(times: int, **kwargs):
    async def all_of_them():
        for _ in range(times):
            await _draw(**kwargs)

    with recording("picture") as made:
        asyncio.run(all_of_them())
    return made


def test_the_first_drawing_makes_the_cache_the_next_ones_use_it(google):
    """Twenty maps of a lesson sent the maps' rules twenty times, paid whole each time."""
    made = _drawn(3)
    assert google.made == ["cachedContents/1"]
    assert google.asked == [("cachedContents/1", None)] * 3
    # What was paid: the rules whole once, when kept (with the call that did), and a tenth at each call
    price = asyncio.run(prices.estimate("gemini", "gemini-3.8-flash", 1_000_000, 0)) / 1e6
    out = asyncio.run(prices.estimate("gemini", "gemini-3.8-flash", 0, 1_000_000)) / 1e6 * 40
    said = [TOKENS + 100 + TOKENS / 10, 100 + TOKENS / 10, 100 + TOKENS / 10]
    assert [c.cost for c in made] == pytest.approx([n * price + out for n in said], abs=2e-6)


def test_a_cache_too_long_to_wait_for_is_counted_all_the_same(google, monkeypatch):
    """Made while the drawing that asked for it is, its rules sent whole: Google has it paid."""
    monkeypatch.setattr(gemini_cache, "MAKING_S", 0.001)
    answered = google.generate

    async def slowly(**asked):
        await asyncio.sleep(0.05)
        return await answered(**asked)

    google.aio.models.generate_content = slowly
    made = _drawn(2)
    assert google.asked == [(None, RULES), ("cachedContents/1", None)]
    assert [c.input_tokens for c in made] == [TOKENS + 100 + TOKENS, TOKENS + 100]


def test_drawings_asked_at_once_make_one_cache(google):
    async def at_once():
        await asyncio.gather(*(_draw() for _ in range(5)))

    asyncio.run(at_once())
    assert google.made == ["cachedContents/1"] and google.asked == [("cachedContents/1", None)] * 5


def test_other_rules_another_model_or_account_another_cache(google):
    _drawn(2)
    others = [{"system": RULES + "more"}, {"s": S.model_copy(update={"gemini_api_key": "another"})}]
    others.append({"s": S.model_copy(update={"model": "gemini-3.5-flash"})})
    google.asked.clear()
    for other in others:
        _drawn(1, **other)
    assert [cache for cache, _ in google.asked] == [f"cachedContents/{n}" for n in (2, 3, 4)]


def test_a_cache_gone_the_drawing_is_made_all_the_same(google):
    _drawn(2)
    google.gone.add("cachedContents/1")
    google.asked.clear()
    _drawn(2)
    assert google.asked == [("cachedContents/1", None), (None, RULES), ("cachedContents/2", None)]


def test_a_cache_refused_is_not_asked_again_at_each_drawing(monkeypatch):
    """A free key, a model without caches: every drawing as before."""
    fake = CachingGemini(refuses=400)
    monkeypatch.setattr(gemini, "_gemini_client", lambda s: fake)
    _drawn(4)
    assert fake.made == ["refused"] and fake.asked == [(None, RULES)] * 4


def test_a_cache_used_is_made_to_last_one_at_its_end_is_not_used(google):
    _drawn(2)
    (kept,) = gemini_cache._KEPT.values()
    kept.until -= gemini_cache.TTL_S / 2 + 10  # its second half
    before = kept.until

    async def drawn_and_lengthened():
        await _draw()
        assert kept.task
        await kept.task

    asyncio.run(drawn_and_lengthened())
    assert google.lengthened == ["cachedContents/1"] and kept.until > before
    kept.until -= gemini_cache.TTL_S - 10  # nearly gone
    google.asked.clear()
    _drawn(1)
    assert google.asked == [("cachedContents/2", None)]


def test_short_rules_and_the_cards_rules_are_sent_as_before(google):
    _drawn(3, system="short rules")
    _drawn(3, system=SYSTEM_PROMPT)
    assert not google.made


# Characters per token of each kept rule, counted by Gemini 3.8 Flash (count_tokens, 2026-12-27: map
# 18,424 for 4,823, geometry 16,355 for 4,989, solid 14,290 for 4,160): a rule's formulas and words
# make it vary too much for one length in characters to tell for all
CHARS_PER_TOKEN = {"map": 3.820, "geometry": 3.278, "solid": 3.435}
GOOGLE_MIN_TOKENS = 4096


@pytest.mark.parametrize("family", CHARS_PER_TOKEN)
def test_the_long_rules_are_long_enough_to_be_kept(family):
    """Shortened under Google's 4,096 tokens, a rule would no longer be kept, each drawing paying it
    whole again, and nothing would say so. Failing here: count its tokens again (count_tokens), then
    correct its ratio, or give up its cache knowingly by taking it off the list."""
    rules = typst_families.FAMILIES[family].rules + typst_families.COMMON
    tokens = len(rules) / CHARS_PER_TOKEN[family]
    assert tokens >= GOOGLE_MIN_TOKENS + 20, f"{family}: about {tokens:.0f} tokens"
    assert len(rules) >= gemini_cache.MIN_CHARS, f"{family}: never tried, under MIN_CHARS"
