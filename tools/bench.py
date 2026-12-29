"""A bench of real lessons: each made again by the AI (the test relay, as the Android app
does, or this checkout with --local), its Anki package then built as the app builds it, and checked: each card's note
type (its family, the lesson's options), the voice (its language, the side it is heard
on), the diagrams' masks, and the cards against the lesson's own.

The lessons are private (children's notebooks): a folder of lesson folders, each its
lesson.json and its page-N.jpg, never committed (notes/bench/lessons by default). A
lesson's expect.json, if any, says what the general rules can't:
  {"voice": "any" | "none" | "en", "cards": [3, 8], "contains": ["vendredi"], "excludes": ["witch"],
   "dictation": true, "silent": ["COD"], "why": "…"}
("excludes": what no card may say, a mistake of the page say, unless the card tells the parent of it)
("silent": what a back in the pupil's own language holds, a rule say: that card isn't read aloud)
("dictation": the page is one to prepare, which Automatic must see: --prompt auto)

  .venv/bin/python tools/bench.py [--only espagnol] [--jobs 6] [--bench notes/bench] [--figures]
      [--local [--app ~/git/notosaurus] [--vertex <project>] [--model <model>] [--budget 2] [--media]]
      [--quick] [--times 3] [--judge [--against <run>]]

--figures: the cards' figures drawn too (/v1/figure, as the app) and judged as
tools/bench_figures.py does, their sheet in the run's figures/ folder.

--local: made here, with this checkout's rules, by the AI of the app's settings (<app>/data,
its keys in <app>/.env; the checkout by default): a rule judged before it is deployed. What it
cost is said; past --budget (US dollars), the lessons not started yet aren't made, nor judged (their
figures aren't counted). --vertex: Gemini on Vertex AI in that Google Cloud project instead (your
`gcloud auth application-default login`, no key), which alone is charged: one with a spend cap.

--model (with --local): the cards made by that model of the same service rather than the settings'
(the judge stays theirs), no other model answering in its place: two models compared, a run each.
Each lesson's seconds (its first card's, as the app shows it, and the whole) and tokens are kept: runs
to compare are made at the same time, with few --jobs. With --media, the seconds of its pictures and
figures too ("pictures", once its cards are made), and what they cost ("pictures_cost"). --quick: the
AI thinking little, as the page's "Quick".

--media (with --local): the cards' real sounds, and their pictures and figures as the app makes them
unasked, in the report beside each card, taken from its Anki package (tools/bench_media.py). Kept
with the run (media/): not made again with --reuse, --figures judging them rather than others.
Under a free picture, those it was chosen among. With --judge, each picture is judged too, as the
app's "🔍 Check" does (a figure against its description, any other against its card): what is wrong
said under it and among the checks, never failing the lesson nor counted in its score.

--times: each lesson made that many times (the budget cutting the last tries first): the AI doesn't
make the same cards twice, so what a rule changes is told from chance by how often a card is
there, not by one try. The pictures and figures are the first try's.

A service that refuses the calls (its key, its spend cap reached) stops the run at once: it says
nothing of the lessons, gives no score, and no later run is compared with it.

--judge: the AI looks at the pages and the cards (tools/bench_judge.py): what is wrong in them,
and whether they are better or worse than those of an earlier run (the latest with that lesson
made with the same --prompt, --model and --quick, or --against). The AI: Gemini on Vertex AI (BENCH_JUDGE_PROJECT, as
bench_figures.py), else --local's. A lesson's reference.md, if any, says what its pages say.

An answer the AI never ends, given up on (then asked once more), is kept in the run's endless/ folder.

Every run writes its report.html: the pages beside their cards, the checks, the judge, the cards before.

The test relay's licence: RELAY_KEY, else ~/git/notosaurus-cloud/licences/test-licence-bench
(its own: 5,000 credits a day), else licences/test-licence-dev (before 2026-11-29: at the
repository's root, .test-licence-bench and .test-licence-dev, still read). Each run is kept in <bench>/runs/, the
AI's answers with it (--reuse <run>: checked again without asking the AI), and compared
with the one before.
"""

import argparse
import asyncio
import json
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
import unicodedata
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from app.settings import Settings
    from notosaurus_core.config import AIConfig
    from notosaurus_core.models import AiCall

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core"), str(ROOT / "tests"), str(ROOT / "tools")]

import bench_media  # noqa: E402
import bench_report  # noqa: E402
from bench_score import overall, scores  # noqa: E402

DIRECTORY = "https://cchabanois.github.io/notosaurus/relay.json"
CLIENT = "9.9.9"  # never refused as outdated
PAGE = "fr"  # the page's language: the pupil's own
VARIETY = {"en": "en-gb", "pt": "pt-pt"}  # a language's usual variety (Speech.VARIETY)
# The language a lesson's subject is learned in: its voice's (the others, the pupil's own: none, but for a dictation)
LEARNED = {"espagnol": "es", "anglais": "en", "allemand": "de", "italien": "it", "portugais": "pt"}


# --- Making a lesson again --------------------------------------------------------


def relay() -> tuple[str, str]:
    url = httpx.get(DIRECTORY, timeout=10).json()["test"]
    return url, os.environ.get("RELAY_KEY", "") or kept_key(Path.home() / "git/notosaurus-cloud")


# Where the private repository keeps the test relay's licences: its licences/ folder, else (before
# 2026-11-29) its root, each key in a file of its own
KEY_FILES = ("licences/test-licence-bench", "licences/test-licence-dev", ".test-licence-bench", ".test-licence-dev")


def kept_key(cloud: Path) -> str:
    """The first test licence's key found in the private repository (`cloud`), "" none."""
    for name in KEY_FILES:
        path = cloud / name
        found = re.search(r"nts_[A-Za-z0-9_-]+", path.read_text(encoding="utf-8")) if path.is_file() else None
        if found:
            return found.group()
    return ""


def options(lesson: dict, builtins: list, forced: str = "") -> dict:
    """How the lesson was asked for: its prompt's options when it is one of Notosaurus's (its
    voice "auto"), else the lesson's own. `forced`: a built-in prompt's key, for every lesson
    with only its options ("auto": does the AI make what each page calls for?)."""
    if forced:
        prompt = next(p for p in builtins if p.id == f"notosaurus:{forced}")
        lesson = {"prompt": prompt.text}
    elif not lesson.get("prompt", "").strip():
        # saved without its prompt: Automatic, the one the phone offers first (a made-up "make
        # cards" left the AI without its cases: a poem to learn by heart got 6 questions on it)
        lesson = {**lesson, "prompt": next(p for p in builtins if p.id == "notosaurus:auto").text}

    def same(text: str) -> str:
        return " ".join(text.split())  # a phone's line ends (\r\n) as the computer's

    prompt = next((p for p in builtins if same(p.text) == same(lesson.get("prompt", ""))), None)
    # saved with an older version of one of Notosaurus's prompts (Automatic before a case was
    # added: a timeline without its reverse card): today's, as the phone sends it now
    first = same(lesson.get("prompt", "").split("\n", 1)[0])
    older = None if prompt else next((p for p in builtins if first and same(p.text.split("\n", 1)[0]) == first), None)
    if older:
        prompt, lesson = older, {**lesson, "prompt": older.text}
    return {
        "prompt": lesson["prompt"],
        "builtin": prompt.id if prompt else "",
        "deck": prompt.deck if prompt else "",
        "voice": prompt.voice if prompt else ("auto" if lesson.get("voice") else ""),
        "reverse": bool(lesson.get("reverse")),
        "typing": bool(lesson.get("typing") or (prompt and prompt.typing)),
        "dictation": bool(lesson.get("dictation") or (prompt and prompt.dictation)),
        "dictation_only": bool(lesson.get("dictation_only") or (prompt and prompt.dictation_only)),
    }


class Limit(RuntimeError):
    """The licence's credits, today's limit or the budget reached: the other lessons not tried."""


def pages(folder: Path) -> list[Path]:
    return sorted(folder.glob("page-*.jpg"), key=lambda p: int(p.stem.split("-")[1]))


def made_as(asked: dict, lesson: dict, quick: bool = False) -> dict:
    """How the lesson is made (prompts.ExtractOptions): the fun facts, helps and pictures
    asked, as the app's settings do at first."""
    wanted = {"deck": asked["deck"], "fun_facts": True, "helps": True, "pictures": True}
    wanted |= {"quick": True} if quick else {}
    texts = lesson.get("page_texts") or []
    return {**wanted, "page_texts": texts} if any(texts) else wanted


def app_config(app: Path) -> "Settings":
    """The AI of the app's settings (--local): read before the bench gives the app data of its own."""
    from dotenv import load_dotenv

    load_dotenv(app / ".env")
    os.environ.setdefault("NOTOSAURUS_DATA", str(app / "data"))
    from app import settings

    return settings.current()


def on_vertex(s: "Settings", project: str) -> "Settings":
    """The same AI through Vertex AI in `project` (--vertex), never through the settings' key."""
    # gcloud's own login may name another project to charge the calls to (its quota project):
    # they would escape this one's spend cap
    os.environ["GOOGLE_CLOUD_QUOTA_PROJECT"] = project
    model = s.model if s.llm == "gemini" else ""
    return s.model_copy(
        update={"llm": "gemini", "model": model, "gemini_api_key": "", "gemini_vertex_project": project}
    )


def extract_local(
    s: "AIConfig",
    folder: Path,
    asked: dict,
    lesson: dict,
    calls: "list[AiCall]",
    took: dict,
    quick: bool = False,
    endless: list[str] | None = None,
) -> dict:
    """The lesson made here, with this checkout's rules, as the relay answers it; its AI calls
    added to `calls`, those of a lesson that failed too (paid for). `took`: filled with the seconds
    to its "first" card (streamed, as the app asks for it) and to its last ("total"). `endless`: the
    texts of its answers without end, given up on, added to it."""
    from notosaurus_core.calls import keeping_dropped
    from notosaurus_core.llm import ExtractOptions, Image, extract_cards, recording

    photos = [Image(p.read_bytes(), "image/jpeg") for p in pages(folder)]
    options = ExtractOptions(**made_as(asked, lesson, quick))
    started = time.monotonic()

    async def on_card(card: dict | None) -> None:
        if card is None:  # those told so far dropped, the lesson started again
            took.pop("first", None)
        else:
            took.setdefault("first", round(time.monotonic() - started, 1))

    with recording("extract") as made, keeping_dropped() as dropped:
        try:
            found = asyncio.run(extract_cards(s, photos, asked["prompt"], options, on_card))
            took["total"] = round(time.monotonic() - started, 1)
        finally:
            calls.extend(made)
            if endless is not None:
                endless.extend(dropped)
    return found.model_dump()


def cost(calls: "list[AiCall]") -> float:
    return sum(c.cost or 0 for c in calls)


def extract(url: str, key: str, folder: Path, asked: dict, lesson: dict, quick: bool = False) -> dict:
    photos = pages(folder)
    request = {"prompt": asked["prompt"], **made_as(asked, lesson, quick)}
    files = [("request", (None, json.dumps(request), "application/json"))]
    files += [("images", (p.name, p.read_bytes(), "image/jpeg")) for p in photos]
    headers = {"Authorization": f"Bearer {key}", "X-Notosaurus-Version": CLIENT}
    for wait in (5, 15, 30, None):  # the relay starting, or the licence's calls all running: again
        res = httpx.post(f"{url}/v1/extract", files=files, headers=headers, timeout=300)
        limit = res.status_code in (402, 429) and "busy" not in res.text  # credits or today's limit: no use again
        if res.status_code not in (429, 500, 502, 503) or limit or wait is None:
            break
        time.sleep(wait)
    if limit:
        raise Limit(res.text[:200])
    if res.status_code != 200:
        raise RuntimeError(f"{res.status_code} {res.text[:200]}")
    return res.json()


def voice_for(url: str, key: str, language: str) -> str:
    """The relay's voice for a language, as the app picks it (Speech.voiceFor): the variety
    asked for, else the language's own, its default voice."""
    if not language:
        return ""
    voices = httpx.get(
        f"{url}/v1/voices", headers={"Authorization": f"Bearer {key}", "X-Notosaurus-Version": CLIENT}, timeout=30
    ).json()
    tag = language.lower().replace("_", "-")
    base = tag.split("-")[0]
    ranked = sorted(
        (v for v in voices if v["locale"].lower().split("-")[0] == base),
        key=lambda v: (
            v["locale"].lower() != tag,
            v["locale"].lower() != VARIETY.get(base, f"{base}-{base}"),
            not v["voice"].endswith("-Aoede"),
        ),
    )
    return ranked[0]["voice"] if ranked else ""


# --- The Anki package, as the app builds it ------------------------------------------


def got(res) -> dict:
    if res.status_code != 200:
        raise RuntimeError(f"{res.request.url.path}: {res.status_code} {res.text[:300]}")
    return res.json()


def package(client, folder: Path, made: dict, asked: dict, voice: str, scratch: Path, media: Path | None = None):
    """The lesson saved as the app saves it (its photos, the new cards, their pictures: `media`,
    bench_media.illustrated's folder), then exported."""
    import apkg  # pyright: ignore[reportMissingImports] (tests/, on the path above)

    lesson = json.loads((folder / "lesson.json").read_text(encoding="utf-8"))
    lesson_id = lesson.get("id") or folder.name.split("-", 1)[1]  # the computer's: its folder's name
    target = Path(os.environ["NOTOSAURUS_DATA"]) / "lessons" / lesson_id
    target.mkdir(parents=True, exist_ok=True)
    for photo in folder.glob("page-*.jpg"):
        (target / photo.name).write_bytes(photo.read_bytes())
    cards = made["deck"]["cards"]
    if media is not None:
        cards = json.loads((media / "cards.json").read_text(encoding="utf-8"))["cards"]
        if (media / "images").is_dir():
            shutil.copytree(media / "images", target / "images", dirs_exist_ok=True)
    frames = made.get("frames") or []
    saved = {
        **{k: lesson.get(k) for k in ("created_at", "updated_at", "prompt", "page_texts") if k in lesson},
        "deck": made["deck"]["deck"],
        "cards": cards,
        "frames": frames,
        "voice": voice,
    }
    (target / "lesson.json").write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    body = {
        "deck": made["deck"]["deck"],
        "cards": got(client.get(f"/api/lessons/{lesson_id}"))["cards"],  # with the ids the app gives
        "voice": voice,
        "reverse": asked["reverse"] or bool(made.get("reverse")),  # the lesson's, or read by the AI
        "typing": asked["typing"] or bool(made.get("typing")),  # the prompt's, or read by the AI
        "dictation": asked["dictation"],
        "dictation_only": asked["dictation_only"],
        "frames": frames,
        "lesson_id": lesson_id,
    }
    out = scratch / lesson_id
    out.mkdir(parents=True, exist_ok=True)
    return body, apkg.export(client, body, out)


# --- The checks ----------------------------------------------------------------------


def own_language_heard(asked: dict, made: dict) -> bool:
    """Whether the backs are heard in the pupil's own language too, as the app tells it: the
    prompt's options, or what the AI read (a dictation, "read aloud"; not a typed answer)."""
    said = ("dictation_card", "read_aloud")
    return asked["dictation"] or asked["dictation_only"] or any(made.get(k) for k in said)


def plain(text: str) -> str:
    """The cards' text to look words up in: no markup, no accents, lower case; a part singled
    out in brackets read in its word (« t[i]ger » is « tiger »)."""
    text = re.sub(r"\[([^\[\]]*)\]", r"\1", text or "")
    text = unicodedata.normalize("NFKD", re.sub(r"<[^>]+>|\{\{c\d+::|\}\}|::[^}]*", " ", text))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).lower().split())


def family(name: str) -> str:
    from app import anki

    return anki.family(name)


def check(
    lesson: dict, asked: dict, made: dict, voice: str, body: dict, package, expect: dict
) -> list[tuple[bool | None, str]]:
    """(passed, what) for each check; None: told, not checked. `expect`: the lesson's own
    expectations (expect.json), over the general rules."""
    results: list[tuple[bool | None, str]] = []
    cards = body["cards"]
    # The subject: any level of the deck (a child's lesson's starts with its name, its class)
    parts = [part.strip().lower() for part in lesson.get("deck", "").split("::")]
    learned = next((LEARNED[part] for part in parts if part in LEARNED), "")
    spelling = own_language_heard(asked, made)

    # Automatic: a dictation recognised when the page is one (expect.json "dictation"), never otherwise
    if asked["builtin"] == "notosaurus:auto":
        dictated, page_is_one = bool(made.get("dictation")), bool(expect.get("dictation"))
        said = "recognised" if dictated else "not chosen"
        results.append((dictated == page_is_one, f"dictation {said} (expected: {page_is_one})"))

    # The reverse card when the page calls for one (expect.json "reverse")
    if "reverse" in expect:
        both = asked["reverse"] or bool(made.get("reverse"))
        results.append((both == expect["reverse"], f"reverse card: {both} (expected: {expect['reverse']})"))

    # A typed answer when the page calls for one (expect.json "typing"): the prompt's, or read by the AI
    if "typing" in expect:
        typed = asked["typing"] or bool(made.get("typing"))
        results.append((typed == expect["typing"], f"typed answer: {typed} (expected: {expect['typing']})"))

    # The voice: the language learned's, the pupil's own for a dictation, else none
    said = made.get("back_language") or "none"  # (the voice's language the AI said)
    if expect.get("voice") == "any":
        results.append((None, f"voice {voice or 'none'} (any; the AI said {said})"))
    elif asked["voice"] == "auto":
        expected = expect.get("voice", learned or (PAGE if spelling else ""))
        expected = "" if expected == "none" else expected
        language = voice.split("-")[0].lower() if voice else ""
        what = f"voice {voice or 'none'} (expected {expected or 'none'}; the AI said {said})"
        results.append((language == expected, what))

    # Each card's note type: its family by what it is
    def expected_family(c: dict) -> str:
        if re.search(r"\{\{c\d+::", c.get("front", "")):
            return "cloze"
        if c.get("choices"):
            return "choice"
        if c.get("mask"):
            return "diagram"
        return "text"

    wanted: dict[str, int] = {}
    for c in cards:
        if expected_family(c) != "cloze" and not (c.get("back") or "").strip():
            continue  # no back: not sent
        wanted[expected_family(c)] = wanted.get(expected_family(c), 0) + 1
    got: dict[str, int] = {}
    for note in package.notes:
        f = family(package.models[note[1]]["name"])
        got[f] = got.get(f, 0) + 1
    results.append((got == wanted, f"note families {got} (cards: {wanted})"))

    # The text note types: the lesson's options in their name
    from app.anki import typed

    texts: dict[str, list[str]] = {}  # each one's answers
    for n in package.notes:
        if family(name := package.models[n[1]]["name"]) == "text":
            texts.setdefault(name, []).append(package.fields_by_name(n).get("Back", ""))
    for model, backs in texts.items():
        heard = (asked["dictation"] or asked["dictation_only"]) and bool(voice)
        if asked["dictation_only"] and heard:
            ok = model.startswith("Notosaurus dictation")
        else:  # the note types' names in English since 1.1 (app/note_types: text.py, common.variant)
            ok = model.startswith("Notosaurus front/back")
            # typed as asked, but for an answer too long to type, or a formula
            ok &= all((" typed" in model) == (body["typing"] and typed(b) and "\\(" not in b) for b in backs)
            ok &= ("+ dictation" in model) == bool(heard)
            ok &= ("+ reverse" in model) == body["reverse"]
        results.append((ok, f"note type {model!r}"))

    # The voice heard on the right side: on the answer (front → back), on the question
    # (back → front, dictation); never on a question that would give the answer away
    for model in {package.models[n[1]]["name"]: package.models[n[1]] for n in package.notes}.values():
        if "Audio" not in [f["name"] for f in model["flds"]]:
            continue
        for t in model["tmpls"]:
            on_question, on_answer = "{{Audio}}" in t["qfmt"], "{{Audio}}" in t["afmt"]
            if t["name"] in ("Dictation", "Back → Front", "Dictée", "Verso → Recto"):  # English since 1.1
                ok = on_question
            else:
                ok = on_answer and not on_question
            side = "question" if on_question else "answer" if on_answer else "neither"
            results.append((ok, f"{model['name']} / {t['name']}: sound on {side}"))

    # Every card heard when there is a voice (but formulas, texts with gaps, choices, and the cards
    # the AI said aren't read: a grammar rule in the pupil's own language); none without
    silent = []
    said_silent = {plain(c.get("back", "")) for c in cards if c.get("sound") == "none"}
    for note in package.notes:
        fields = package.fields_by_name(note)
        if "Audio" not in fields:
            continue
        if voice and family(package.models[note[1]]["name"]) in ("cloze", "choice"):
            continue  # silent as usual, heard when the AI chose so (Card.sound)
        if voice and plain(fields.get("Back", "")) in said_silent:
            continue  # told below
        has = fields["Audio"].startswith("[sound:")
        if bool(voice) != has and not ("\\(" in fields.get("Back", "") or "\\[" in fields.get("Back", "")):
            silent.append(fields.get("Front", "")[:30] or fields.get("Back", "")[:30])
    results.append(
        (not silent, "sound on every card" if voice else "no sound" + (f" (wrong: {silent[:3]})" if silent else ""))
    )

    if voice:
        # expect.json "silent": what a back in the pupil's own language holds, never read by the voice
        # of the language learned; the others all are. Without it, the silent ones only told
        words = [plain(w) for w in expect.get("silent", [])]
        heard = [
            b for c in cards if c.get("sound") != "none" and any(w in (b := plain(c.get("back", ""))) for w in words)
        ]
        if words:
            results.append((not heard, "no rule read aloud" + (f" (read: {heard[:3]})" if heard else "")))
        if own_language_heard(asked, made) and cards and all(c.get("sound") == "none" for c in cards):
            results.append((False, "to be heard, but every card silent"))
        wrong = [b for b in sorted(said_silent) if not any(w in b for w in words)]
        if wrong:
            results.append((False if words else None, f"silent, as the AI said: {wrong[:3]}"))

    # A dictation's sound: the sentence, then the word (two parts), when its front has a blank
    if (asked["dictation"] or asked["dictation_only"]) and voice:
        blanks = [c for c in cards if re.search(r"…|\.{3}|_{3,}", c.get("front", ""))]
        if blanks:
            from notosaurus_core import tts
            from notosaurus_core.models import Card

            said = tts.spoken(Card(**{k: v for k, v in blanks[0].items() if k in Card.model_fields}), True)
            results.append(
                (said.count("\n") == 1 and said.endswith(blanks[0]["back"].strip()), f"dictation heard {said!r}")
            )

    # The diagrams' masks: in the photo, in their frame
    frames = {f["page"]: f["box"] for f in body.get("frames") or []}
    outside = []
    for c in cards:
        m = c.get("mask")
        if not m:
            continue
        x0, y0, x1, y1 = m["box"]
        inside = 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
        if m["page"] in frames:
            fx0, fy0, fx1, fy1 = frames[m["page"]]
            inside &= fx0 - 0.02 <= x0 and fy0 - 0.02 <= y0 and x1 <= fx1 + 0.02 and y1 <= fy1 + 0.02
        if not inside:
            outside.append(c.get("back", "")[:20])
    if any(c.get("mask") for c in cards):
        results.append((not outside, "masks in their frame" + (f" (not: {outside[:3]})" if outside else "")))

    # Against the lesson's own cards: about as many (the answers themselves told, not checked:
    # the AI words them anew each time)
    before = [c for c in lesson.get("cards", []) if (c.get("back") or c.get("front", "")).strip()]
    if "cards" in expect:
        low, high = expect["cards"]
        results.append((low <= len(cards) <= high, f"{len(cards)} cards (expected {low} to {high})"))
    elif before:
        ratio = len(cards) / len(before)
        results.append((0.5 <= ratio <= 2, f"{len(cards)} cards ({len(before)} before)"))

    def said_by(c: dict) -> str:
        return plain(" ".join(c.get(field) or "" for field in ("front", "back", "info")))

    text = " ".join(said_by(c) for c in cards)
    for word in expect.get("contains", []):
        results.append((plain(word) in text, f"contains {word!r}"))
    # A mistake of the page: on no card, or told to the parent, corrected, on each that repeats it
    for word in expect.get("excludes", []):
        repeating = [c for c in cards if plain(word) in said_by(c)]
        told = all((doubt := c.get("doubt")) and plain(word) not in said_by(doubt) for c in repeating)
        results.append((told, f"doesn't contain {word!r}" + (" (or tells it)" if repeating and told else "")))
    if before:
        new = [set(plain(c.get("back") or c.get("front", "")).split()) for c in cards]
        alike = sum(
            1
            for c in before
            if (old := set(plain(c.get("back") or c.get("front", "")).split()))
            and max((len(old & n) / len(old) for n in new), default=0) >= 0.6
        )
        results.append((None, f"{alike}/{len(before)} answers of before alike"))
    return results


# --- The judge ---------------------------------------------------------------------------


def as_got(made: dict, asked: dict) -> list[dict]:
    """The AI's cards with what the lesson's options make of each, for the judge: "both_ways" (Anki
    asks it the other way round too), "typed" (its answer is). The plain cards alone, as the app."""
    from app.anki import typed

    reverse, typing = (asked[option] or bool(made.get(option)) for option in ("reverse", "typing"))
    cards = []
    for c in made["deck"]["cards"]:
        back = c.get("back") or ""
        text = not (c.get("mask") or c.get("choices") or re.search(r"\{\{c\d+::", c.get("front", "")))
        cards.append(
            {**c, "both_ways": text and reverse, "typed": text and typing and "\\(" not in back and typed(back)}
        )
    return cards


def broken(run: dict) -> bool:
    """Whether the AI's service refused calls during a run: what it says of the lessons is worth
    nothing, no other is compared with it. (Not said by the runs before 2026-12-29: found in
    their lessons.)"""
    kept = run["lessons"].values()
    return "stopped" in run or any(
        bench_media.refused([one.get("error"), one.get("judged", {}).get("error"), one.get("checks")]) for one in kept
    )


def earlier(runs: Path, name: str, at: str, asked: dict, against: str = "") -> tuple[str, dict] | None:
    """The AI's answer for the lesson in an earlier run: `against`, else the latest that has it, not
    `broken`, its lessons made as `asked` ("prompt", "model", "quick": the options of those names; "prompt"
    not said by the runs before 2026-12-24, the others by those before 2026-12-25)."""
    tried = (
        [runs / Path(against).name] if against else sorted((r for r in runs.glob("*") if r.name != at), reverse=True)
    )
    for run in tried:
        kept, answer = run / "run.json", run / "answers" / f"{name}.json"
        if not (kept.is_file() and answer.is_file()):
            continue
        if not against:
            was = {
                "prompt": asked["prompt"],
                "model": "",
                "quick": False,
                **json.loads(kept.read_text(encoding="utf-8")),
            }
            if any(was[option] != wanted for option, wanted in asked.items()) or broken(was):
                continue
        return run.name, json.loads(answer.read_text(encoding="utf-8"))
    return None


def problems_before(runs: Path, name: str, at: str, last: int = 5) -> list[int]:
    """How many problems the judge found in the lesson in the last runs judged, oldest first."""
    counts = []
    for path in sorted(runs.glob("*/run.json")):
        if path.parent.name != at and not path.parent.name.endswith("-figures"):
            judged = json.loads(path.read_text(encoding="utf-8"))["lessons"].get(name, {}).get("judged", {})
            counts += [len(judged["problems"])] if "problems" in judged else []
    return counts[-last:]


def judged_lesson(
    s: "AIConfig", folder: Path, prompt: str, cards: list[dict], before: tuple[str, list[dict]] | None, calls: list
) -> dict:
    """What the judge says of a lesson's cards, as run.json keeps it; its calls added to `calls`."""
    from bench_judge import compare, judge, photos_of

    from notosaurus_core.llm import recording

    reference = folder / "reference.md"
    text = reference.read_text(encoding="utf-8") if reference.is_file() else ""
    photos = photos_of(pages(folder))

    async def both():
        asked = [judge(s, photos, prompt, text, cards)]
        return await asyncio.gather(*asked, *([compare(s, photos, prompt, text, cards, before[1])] if before else []))

    with recording("extract") as made:
        try:
            found, *compared = asyncio.run(both())
        except Exception as e:  # the judge failing: said, the cards not counted wrong
            return {"error": f"{type(e).__name__}: {str(e)[:200]}"}
        finally:
            calls.extend(made)
    said = {"problems": [p.model_dump() for p in found.problems], "reading": found.reading, "reference": bool(text)}
    if before and compared:
        said |= {"against": before[0], **compared[0].model_dump()}
    return said


def over_tries(tries: list[tuple[dict, dict | Exception]]) -> dict:
    """A lesson made several times (what run.json keeps of each try, the AI's answer): how many
    were made, how many pass, and in how many each answer is, the rarest last."""
    made = [(kept, answer) for kept, answer in tries if not isinstance(answer, Exception)]
    groups: list[dict] = []  # an answer, its words, the tries it is in
    for n, (_, answer) in enumerate(made):
        for card in answer["deck"]["cards"]:
            said = (card.get("back") or "").strip() or card.get("front", "")
            words = set(re.findall(r"\w+|-?\d+", plain(said))) or {said}
            # the same but for a word in four ("Mi nombre es…", "Mi nombre es Julie")
            same = (g for g in groups if len(words & g["words"]) / len(words | g["words"]) >= 0.7)
            group = next(same, None)
            if group is None:
                groups.append(group := {"said": said, "words": words, "in": set()})
            group["in"].add(n)
    passed = sum("checks" in kept and all(ok is not False for ok, _ in kept["checks"]) for kept, _ in made)
    answers = sorted(([g["said"], len(g["in"])] for g in groups), key=lambda a: -a[1])
    return {"made": len(made), "passed": passed, "answers": answers}


def judge_checks(judged: dict) -> list[tuple[bool | None, str]]:
    """The judge's word among the checks: a false card fails the lesson, the rest is told."""
    from bench_judge import SERIOUS

    if "error" in judged:
        return [(None, f"not judged: {judged['error']}")]
    said: list[tuple[bool | None, str]] = [
        (False if p["kind"] in SERIOUS else None, f"judge: {p['kind']}: {p['said']}") for p in judged["problems"]
    ]
    if not said:
        said.append((True, "judge: no problem found"))
    if "verdict" in judged:
        word = {"same": "same as", "undecided": "undecided against"}.get(judged["verdict"], f"{judged['verdict']} than")
        said.append((None, f"judge: {word} {judged['against']}"))
    return said


# --- Running it ------------------------------------------------------------------------


def figures_judged(
    drawn: Callable[[dict], dict], name: str, made: dict, out: Path, sheets: list
) -> tuple[bool | None, str]:
    """The lesson's figures drawn (`drawn`: a card's, as the app asks for it) and judged
    (tools/bench_figures.py): a check, its drawings on the run's sheet."""
    from bench_figures import judge_config, judged

    out.mkdir(parents=True, exist_ok=True)
    judge = judge_config()
    asked = [c for c in made["deck"]["cards"] if c.get("figure", "").strip()]
    if not asked:
        return None, "figures: none"
    wrong = []
    for n, card in enumerate(asked, 1):
        verdict = judged(judge, card["figure"], drawn(card))
        for unsaid in ("png", "drawing"):
            verdict.pop(unsaid, None)
        if "svg" in verdict:
            verdict["file"] = f"{name}-{n}.svg"
            (out / verdict["file"]).write_text(verdict.pop("svg"), encoding="utf-8")
        sheets.append((f"{name} · {card['front'][:60]}", card["figure"], [verdict]))
        if verdict.get("right") is False:
            wrong.append(verdict.get("problem", ""))
    said = f"figures: {len(asked) - len(wrong)}/{len(asked)} judged right"
    return not wrong, said + "".join(f"; ✗ {p}" for p in wrong)


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--bench", default=str(ROOT / "notes/bench"))
    parser.add_argument("--only", default="", help="lessons whose folder name holds this (or one of these: a,b)")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--times", type=int, default=1, help="how many times each lesson is made")
    parser.add_argument("--reuse", default="", help="a run's folder (runs/<at>): its AI answers, not asked again")
    parser.add_argument("--prompt", default="", help='a built-in prompt for every lesson ("auto": its choices checked)')
    parser.add_argument("--figures", action="store_true", help="the cards' figures drawn and judged too")
    parser.add_argument("--local", action="store_true", help="made here, by the app's AI, not by the relay")
    parser.add_argument("--app", default=str(ROOT), help="--local: the checkout whose data/ and .env give the AI")
    parser.add_argument("--vertex", default="", help="--local: Gemini on Vertex AI, in this Google Cloud project")
    parser.add_argument("--model", default="", help="--local: the model making the cards, not the settings'")
    parser.add_argument("--quick", action="store_true", help='the AI thinking little (the page\'s "Quick")')
    parser.add_argument("--budget", type=float, default=2.0, help="--local: US dollars, no lesson started past it")
    parser.add_argument("--media", action="store_true", help="--local: sounds, pictures and figures in the report")
    parser.add_argument("--judge", action="store_true", help="the cards judged by the AI, against an earlier run's")
    parser.add_argument("--against", default="", help="--judge: the run to compare with (the latest by default)")
    args = parser.parse_args()
    if args.vertex and not args.local:
        parser.error("--vertex: only with --local")
    if args.model and not args.local:
        parser.error("--model: only with --local")
    if args.media and not args.local:
        parser.error("--media: only with --local")
    bench = Path(args.bench)
    only = args.only.lower().split(",")
    folders = [
        f for f in sorted((bench / "lessons").iterdir()) if f.is_dir() and any(part in f.name.lower() for part in only)
    ]

    local = app_config(Path(args.app).expanduser()) if args.local else None
    if local is not None and args.vertex:
        local = on_vertex(local, args.vertex)
    if local is not None:
        from notosaurus_core import config

        if not config.configured(local) and not args.reuse:
            parser.error(f"--local: no AI set in {args.app} (its data/ and .env): see --app")
    judge = None
    if args.judge:
        from bench_figures import judge_config

        judge = judge_config() or local
        if judge is None:
            parser.error("--judge: needs --local's AI, or BENCH_JUDGE_PROJECT")
    if local is not None and args.model:  # its own answers only, never a fallback model's
        local = local.model_copy(update={"model": args.model, "fallback_models": ""})
    data = Path(tempfile.mkdtemp(prefix="notosaurus-bench-"))
    os.environ["NOTOSAURUS_DATA"] = str(data / "data")
    os.environ["NOTOSAURUS_LLM"] = "fake"  # the app's own AI never called: the cards are made by `make`, below
    from fastapi.testclient import TestClient

    from notosaurus_core import tts

    async def fake_sound(text, voice, path, rate):  # what matters is that it is there
        path.write_bytes(b"ID3bench " + text.encode())

    if not args.media:
        tts._synthesize = fake_sound
    from app.main import app
    from app.prompts import list_all

    client = TestClient(app, client=("127.0.0.1", 50000), base_url="http://127.0.0.1:8000")  # the computer itself
    builtins = list_all(PAGE)
    url, key = ("", "") if local else relay()
    where = url
    if local:
        how = (", quick" if args.quick else "") + (" on Vertex AI" if args.vertex else "")
        where = f"{local.llm} {local.model_for_provider()}{how}, this checkout's rules"
    calls: list[AiCall] = []  # every AI call made here (--local's, the judge's), for what the run cost
    # What each lesson's cards took, --local
    costs: dict[str, float] = {}
    pictures_costs: dict[str, float] = {}  # its pictures and figures, --media
    seconds: dict[str, dict] = {}
    tokens: dict[str, list[int]] = {}  # in, out

    at = datetime.now().isoformat(timespec="seconds").replace(":", "-")
    answers = bench / "runs" / at / "answers"
    answers.mkdir(parents=True, exist_ok=True)
    reused = Path(args.reuse) / "answers" if args.reuse else None
    stop = []
    refusals: list[str] = []  # the service's: nothing more asked, nothing concluded (`broken`)

    # Every lesson's first try, then the second ones…: the budget cuts the last
    work = [(f, f.name if n == 1 else f"{f.name}~{n}") for n in range(1, max(1, args.times) + 1) for f in folders]

    def make(one: tuple[Path, str]):
        folder, name = one  # the try's name: the lesson's, "~2" after it for the second
        lesson = json.loads((folder / "lesson.json").read_text(encoding="utf-8"))
        asked = options(lesson, builtins, args.prompt)
        kept = reused / f"{name}.json" if reused else None
        if kept and kept.is_file():
            made = json.loads(kept.read_text(encoding="utf-8"))
        elif stop or refusals:
            return folder, name, lesson, asked, Limit("not tried: " + (stop or refusals)[0])
        elif local and cost(calls) >= args.budget:
            return folder, name, lesson, asked, Limit(f"not tried: the budget ({args.budget:.2f} $) is reached")
        else:
            try:
                if local:
                    own: list[AiCall] = []
                    endless: list[str] = []
                    try:
                        made = extract_local(
                            local, folder, asked, lesson, own, seconds.setdefault(name, {}), args.quick, endless
                        )
                    finally:
                        calls.extend(own)
                        costs[name] = cost(own)
                        for n, text in enumerate(endless, 1):  # what was the AI writing?
                            path = answers.parent / "endless" / f"{name}-{n}.txt"
                            path.parent.mkdir(exist_ok=True)
                            path.write_text(text, encoding="utf-8")
                            print(f"{name}: an answer without end, given up on: {path}", flush=True)
                        tokens[name] = [sum(c.input_tokens or 0 for c in own), sum(c.output_tokens or 0 for c in own)]
                else:
                    made = extract(url, key, folder, asked, lesson, args.quick)
            except Limit as e:
                stop.append(str(e))
                return folder, name, lesson, asked, e
            except Exception as e:  # one lesson failing leaves the others
                if bench_media.refused(e):  # but for the service refusing them all
                    refusals.append(str(e))
                    e = Limit(str(e))
                return folder, name, lesson, asked, e
        (answers / f"{name}.json").write_text(
            json.dumps(made, ensure_ascii=False), encoding="utf-8"
        )  # never paid twice
        return folder, name, lesson, asked, made

    times = f", {args.times} times each" if args.times > 1 else ""
    print(f"{len(folders)} lessons{times}, the AI: {where}…", flush=True)
    with ThreadPoolExecutor(args.jobs) as pool:
        made = list(pool.map(make, work))

    as_asked = {"prompt": args.prompt, "model": args.model, "quick": args.quick}
    before_made = {f.name: earlier(bench / "runs", f.name, at, as_asked, args.against) for f in folders}
    before_cards = {name: was and (was[0], was[1]["deck"]["cards"]) for name, was in before_made.items()}

    def look(one) -> dict | None:
        folder, _, _, asked, result = one
        if judge is None or isinstance(result, Exception):
            return None
        if refusals:
            return {"error": refusals[0]}
        if cost(calls) >= args.budget:
            return {"error": f"the budget ({args.budget:.2f} $) is reached"}
        before = before_made[folder.name]
        got_before = (before[0], as_got(before[1], asked)) if before else None
        said = judged_lesson(judge, folder, asked["prompt"], as_got(result, asked), got_before, calls)
        if bench_media.refused(said.get("error")):
            refusals.append(said["error"])
        return said

    judged_from = len(calls)
    with ThreadPoolExecutor(args.jobs) as pool:
        verdicts = dict(zip((name for _, name in work), pool.map(look, made), strict=True))
    judge_cost = cost(calls[judged_from:])

    media_dir = bench / "runs" / at / "media"

    def illustrate(one) -> dict | None:
        folder, name, _, _, result = one
        if not args.media or local is None or name != folder.name or isinstance(result, Exception):
            return None
        kept, target = reused.parent / "media" / folder.name if reused else None, media_dir / folder.name
        if kept and (kept / "cards.json").is_file():
            shutil.copytree(kept, target)
            return looked_at(json.loads((target / "cards.json").read_text(encoding="utf-8")), target)
        if refusals:
            return {"not_made": refusals[0]}
        wanted = any((c.get("picture_prompt") or c.get("figure") or "").strip() for c in result["deck"]["cards"])
        if wanted and cost(calls) >= args.budget:
            return {"not_made": f"the budget ({args.budget:.2f} $) is reached"}
        started, own = time.monotonic(), []
        try:
            drawn = bench_media.illustrated(local, pages(folder), result["deck"]["cards"], target, own)
            if wanted:
                seconds.setdefault(name, {})["pictures"] = round(time.monotonic() - started, 1)
            if bench_media.refused(drawn["error"]):
                refusals.append(drawn["error"]["code"])
        except Exception as e:  # the cards still checked
            if bench_media.refused(e):
                refusals.append(str(e))
            return {"not_made": f"{type(e).__name__}: {str(e)[:200]}"}
        finally:  # paid for, those that failed too
            calls.extend(own)
            pictures_costs[name] = cost(own)
        return looked_at(drawn, target)

    looking: list[AiCall] = []  # the pictures' judge, told with the cards'

    def looked_at(kept: dict, target: Path) -> dict:
        """The lesson's pictures judged too (--judge), but for those already."""
        if judge is None or refusals or all(c["id"] in kept.get("looked", {}) for c in kept["cards"] if c["picture"]):
            return kept
        if cost(calls) >= args.budget:
            return {**kept, "looked": {}, "not_looked": f"the budget ({args.budget:.2f} $) is reached"}
        own: list[AiCall] = []
        bench_media.look_at(judge, kept, target, own)
        calls.extend(own)
        looking.extend(own)
        if bench_media.refused(kept["not_looked"]):
            refusals.append(kept["not_looked"])
        return kept

    with ThreadPoolExecutor(args.jobs) as pool:
        pictured = dict(zip((name for _, name in work), pool.map(illustrate, made), strict=True))
    judge_cost += cost(looking)
    shown: dict[str, list[dict]] = {}  # each lesson's cards as its package shows and says them

    from app.routes.generation import _learned

    def voice_of(language: str) -> str:
        return asyncio.run(tts.voice_for(language, local.voices)) if local else voice_for(url, key, language)

    def drawn(card: dict) -> dict:
        from bench_figures import draw, draw_local

        if local:
            return draw_local({"description": card["figure"], "kind": card.get("figure_kind", "")}, local)
        return draw(url, key, card["figure"])

    run = {"at": at, "ai": where, **as_asked, "lessons": {}}
    runs_dir, sheets = bench / "runs", []
    failed = 0
    for folder, name, lesson, asked, result in made:
        first = name == folder.name  # its first try
        if isinstance(result, Exception):
            print(f"\n✗ {name}: the AI failed: {result}")
            run["lessons"][name] = {"error": str(result)} | ({"fault": True} if isinstance(result, Limit) else {})
            if costs.get(name):  # paid for all the same
                run["lessons"][name]["cost"] = round(costs[name], 4)
            failed += 1
            continue
        if result.get("dictation"):  # a dictation the AI recognised (Automatic): as the app does
            asked = {**asked, "dictation": True, "dictation_only": True}
        voice = asked["voice"]
        if voice == "auto":
            voice = voice_of(_learned(result.get("back_language", ""), PAGE, own_language_heard(asked, result)))
        try:
            media = media_dir / name if "cards" in (pictured[name] or {}) else None
            body, pack = package(client, folder, result, asked, voice, data / "packages", media)
            if args.media and first:
                shown[name] = bench_media.in_package(pack, body["cards"], pictured[name] or {})
            expect_file = folder / "expect.json"
            expect = json.loads(expect_file.read_text(encoding="utf-8")) if expect_file.is_file() else {}
            results = check(lesson, asked, result, voice, body, pack, expect)
            if kept := pictured[name]:
                why = kept.get("not_made", "")
                no_pictures = (None if bench_media.refused(why) else False, f"no pictures: {why}")
                results.append(bench_media.told(kept) if media else no_pictures)
                results += bench_media.looked_at(kept)
            if args.figures and first:
                figures, draw_one = result, drawn
                if media:  # those the cards have, not others drawn and paid for
                    figures = {"deck": {"cards": body["cards"]}}

                    def draw_one(card: dict, media: Path = media) -> dict:
                        return bench_media.figure_of(card, media)

                results.append(figures_judged(draw_one, name, figures, runs_dir / at / "figures", sheets))
            if verdict := verdicts[name]:
                results += judge_checks(verdict)
        except Exception as e:  # the bench's own fault: the others still checked
            print(f"\n✗ {name}: not checked: {type(e).__name__}: {e}")
            run["lessons"][name] = {"error": f"{type(e).__name__}: {e}", "fault": True}
            failed += 1
            continue
        bad = [what for ok, what in results if ok is False]
        failed += bool(bad)
        print(f"\n{'✗' if bad else '✓'} {name}  [{asked['builtin'] or 'own prompt'}]")
        for ok, what in results:
            print(f"   {'·' if ok is None else '✓' if ok else '✗'} {what}")
        run["lessons"][name] = {
            "checks": [[ok, what] for ok, what in results],
            "cards": len(body["cards"]),
            "voice": voice,
            "options": {key: body[key] for key in ("typing", "reverse", "dictation")},
        }
        if name in costs:
            run["lessons"][name]["cost"] = round(costs[name], 4)
            run["lessons"][name]["tokens"] = tokens[name]
        if name in pictures_costs:
            run["lessons"][name]["pictures_cost"] = round(pictures_costs[name], 4)
        if seconds.get(name):
            run["lessons"][name]["seconds"] = seconds[name]
        if verdict:
            history = problems_before(bench / "runs", folder.name, at)
            run["lessons"][name]["judged"] = {**verdict, "history": history}

    tries = {f.name: over_tries([(run["lessons"][n], r) for g, n, _, _, r in made if g == f]) for f in folders}
    if args.times > 1:
        print("\nOver the tries:")
        for name, over in tries.items():
            run["lessons"][name]["tries"] = over
            missed = ", ".join(f"{said!r} {n}/{over['made']}" for said, n in over["answers"] if n < over["made"])
            print(f"  {name}: {over['passed']}/{over['made']} pass; not always there: {missed or 'nothing'}")
    if sheets:
        from bench_figures import sheet

        sheet(runs_dir / at / "figures" / "sheet.html", sheets)
        print(f"\nThe figures' sheet: {runs_dir / at / 'figures' / 'sheet.html'}")
    runs = bench / "runs"
    previous = sorted(  # the lessons' runs, not the figures' (tools/bench_figures.py)
        p
        for p in runs.glob("*/run.json")
        if p.parent.name != at
        and not p.parent.name.endswith("-figures")
        and not broken(json.loads(p.read_text(encoding="utf-8")))
    )
    if refusals:
        run["stopped"] = refusals[0]
    run["scores"] = marks = {} if refusals else scores(run["lessons"])
    if calls:
        run["cost"] = round(cost(calls), 4)
    looked = [problem for kept in pictured.values() for problem in (kept or {}).get("looked", {}).values()]
    if looked:
        run["pictures"] = {"judged": len(looked), "right": looked.count("")}
    (runs / at / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
    passed = f"{len(work) - failed}/{len(work)} {'tries' if args.times > 1 else 'lessons'} pass all their checks"
    print(f"\n{passed}.")
    if calls:
        unknown = sum(c.cost is None for c in calls)
        said = f" (and {unknown} calls of unknown cost)" if unknown else ""
        print(f"{len(calls)} AI calls, about {cost(calls):.3f} ${said}.")
    if refusals:
        print(f"STOPPED, the AI's service refusing: {refusals[0]}. This run says nothing of the lessons.")
    elif previous:
        was_run = json.loads(previous[-1].read_text(encoding="utf-8"))
        before = was_run["lessons"]
        print(f"Before: {previous[-1].parent.name} ({was_run.get('ai', 'the relay')})")
        for name, now in run["lessons"].items():
            was = before.get(name, {})
            ok_now = "checks" in now and all(ok is not False for ok, _ in now["checks"])
            ok_was = "checks" in was and all(ok is not False for ok, _ in was["checks"])
            if name in before and ok_now != ok_was:
                print(f"  {'now passes' if ok_now else 'NOW FAILS'}: {name}")
    facts = [where, passed]
    if refusals:
        facts.insert(0, f"STOPPED, the AI's service refusing ({refusals[0]}): this run says nothing of the lessons")
    facts += (
        [
            f"about {cost(calls):.3f} $"
            + ("" if args.media or not args.figures else " (the figures not counted)")
            + (f": the cards {sum(costs.values()):.3f} $" if costs else "")
            + (f", the pictures and figures {sum(pictures_costs.values()):.3f} $" if pictures_costs else "")
            + (f", the judge {judge_cost:.3f} $" if args.judge else "")
        ]
        if calls
        else []
    )
    if looked:
        facts.append(
            f"the pictures and figures: {looked.count('')} of {len(looked)} judged right (apart from the score)"
        )
        print(facts[-1][0].upper() + facts[-1][1:] + ".")
    timed = [took for took in seconds.values() if "first" in took and "total" in took]
    if timed:
        first, total = (statistics.median(took[of] for took in timed) for of in ("first", "total"))
        facts.append(f"the first card after {first:.0f} s, the lesson after {total:.0f} s (medians of {len(timed)})")
        print(facts[-1][0].upper() + facts[-1][1:] + ".")
    if args.judge:
        said = [v.get("verdict", "") for v in verdicts.values() if v]
        facts.append(
            "the judge, against the runs before: "
            + ", ".join(f"{said.count(w)} {w}" for w in ("better", "worse", "same", "undecided"))
        )
        print(facts[-1][0].upper() + facts[-1][1:])
    marks_before = {}  # each lesson's in the run its cards are compared with
    for name, was in before_cards.items():
        if was and name in (then := scores(json.loads((runs / was[0] / "run.json").read_text("utf-8"))["lessons"])):
            marks_before[name] = then[name]
    if marks:
        print("Score: {}/100, {}.".format(*overall(marks, marks_before)))
    answer_of = {name: None if isinstance(res, Exception) else res for _, name, _, _, res in made}
    cards_of = {name: res["deck"]["cards"] if res else [] for name, res in answer_of.items()}
    sections = [
        bench_report.lesson(
            folder.name,
            pages(folder),
            run["lessons"][folder.name],
            cards_of[folder.name],
            before_cards[folder.name],
            shown.get(folder.name),
            [(run["lessons"][n], cards_of[n]) for f, n in work if f == folder and n != f.name],
            answer_of[folder.name],
        )
        for folder in folders
    ]
    tries_of = {f.name: [run["lessons"][n] for g, n in work if g == f] for f in folders}
    table = bench_report.summary(tries_of, marks, marks_before)
    bench_report.write(runs / at / "report.html", f"Lessons bench, {at}", facts, [table, *sections])
    print(f"The report: {runs / at / 'report.html'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
