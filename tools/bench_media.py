"""The sounds, pictures and figures of the lessons bench (tools/bench.py --media): made as the
app makes them, then read back from the Anki package, so the report shows what Anki gets."""

import asyncio
import base64
import html
import io
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from notosaurus_core.config import AIConfig
    from notosaurus_core.models import AiCall

TYPES = {".jpg": "image/jpeg", ".png": "image/png", ".svg": "image/svg+xml", ".mp3": "audio/mpeg"}


SMALL = 110  # px: a free picture found for a card, in the report
AT_ONCE = 4  # a lesson's pictures judged at the same time


# The AI's service refusing every call (its key, its rights, its spend cap reached): nothing more
# to learn from asking it again, nor anything about the lessons
REFUSALS = ("llm.invalid_key", "llm.missing_key", "relay.invalid_key")


def refused(said: object) -> bool:
    """Whether an error, or what was kept of it, is such a refusal."""
    return any(code in str(said) for code in REFUSALS)


def illustrated(s: "AIConfig", photos: list[Path], cards: list[dict], folder: Path, calls: "list[AiCall]") -> dict:
    """The cards with their pictures, as the app makes them unasked: the lesson's own drawings,
    free ones found, figures drawn. One only the image model can draw is not (`to_draw`: the app
    asks first, it costs). Kept in `folder` (cards.json, images/): a --reuse pays nothing again."""
    from notosaurus_core import pictures, stock
    from notosaurus_core.llm import Image, recording
    from notosaurus_core.models import Card

    made = [Card.model_validate(c) for c in cards]
    for n, card in enumerate(made, 1):
        card.id = card.id or f"c{n}"  # a picture's file is named after its card
    pages = [Image(p.read_bytes(), "image/jpeg") for p in photos]
    chosen: list = []
    listening = stock.choices.set(chosen)
    with recording("picture") as paid:
        try:
            drawn = asyncio.run(pictures.draw_all(s, folder / "images", made, photos=pages, credit=True))
        finally:
            stock.choices.reset(listening)
            calls.extend(paid)
    of = {f"{c.front.strip()} → {c.back.strip()}": c.id for c in made}
    kept = {
        "cards": [c.model_dump(mode="json") for c in made],
        "failures": drawn.failures,
        "error": drawn.error,
        "to_draw": drawn.to_draw,
        # the free pictures its choice was among, by card
        "found": {of[card]: _found(found, choice) for card, found, choice in chosen if card in of},
    }
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "cards.json").write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
    return kept


def _found(found: list, choice: int | None) -> list[dict]:
    """The free pictures found for a card, small: {"title", "licence", "page", "preview", "chosen"}."""
    from PIL import Image

    said = []
    for n, one in enumerate(found):
        with Image.open(io.BytesIO(base64.b64decode(one.preview.split(",", 1)[1]))) as opened:
            small = opened.convert("RGB")
        small.thumbnail((SMALL, SMALL))
        out = io.BytesIO()
        small.save(out, "JPEG", quality=70)
        preview = f"data:image/jpeg;base64,{base64.b64encode(out.getvalue()).decode()}"
        told = {"title": one.title, "licence": one.licence, "page": one.page}
        said.append({**told, "preview": preview, "chosen": n == choice})
    return said


def look_at(s: "AIConfig", kept: dict, folder: Path, calls: "list[AiCall]") -> None:
    """Each card's picture looked at by the judge, as the app's "🔍 Check" does: a figure against
    its description, any other against its card. What is wrong in it ("": nothing) kept by card
    in kept["looked"], in `folder` too: a --reuse asks nothing again. One that couldn't be looked
    at is left out, why in kept["not_looked"]."""
    from app.routes.pictures import PICTURE_TYPES, figure_description
    from notosaurus_core import llm
    from notosaurus_core.llm import recording
    from notosaurus_core.models import Card

    looked = kept.setdefault("looked", {})
    kept["not_looked"] = ""

    async def one(card: Card, turn: asyncio.Semaphore) -> None:
        path = folder / "images" / card.picture
        async with turn:
            if refused(kept["not_looked"]):
                return
            try:
                if path.suffix == ".svg":
                    problem = await llm.check_figure(s, figure_description(card), path.read_text(encoding="utf-8"))
                else:
                    meant, media = card.picture_prompt or card.figure, PICTURE_TYPES[path.suffix]
                    problem = await llm.check_picture(s, f"{card.front} → {card.back}", meant, path.read_bytes(), media)
                looked[card.id] = problem
            except Exception as e:  # the others still looked at
                kept["not_looked"] = f"{type(e).__name__}: {str(e)[:200]}"

    async def every() -> None:
        turn = asyncio.Semaphore(AT_ONCE)
        cards = [Card.model_validate(c) for c in kept["cards"]]
        await asyncio.gather(*(one(c, turn) for c in cards if c.picture and c.id not in looked))

    with recording("picture") as paid:
        try:
            asyncio.run(every())
        finally:
            calls.extend(paid)
    (folder / "cards.json").write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")


def looked_at(kept: dict) -> list[tuple[bool | None, str]]:
    """What look_at found, among the lesson's checks: told, never failing it. The score is the
    cards' own, comparable with the runs before; the pictures have their count (bench.py)."""
    if "looked" not in kept:
        return []
    numbers = {c["id"]: n for n, c in enumerate(kept["cards"], 1)}
    wrong = {card: problem for card, problem in kept["looked"].items() if problem}
    said = []
    if kept["looked"]:
        right = len(kept["looked"]) - len(wrong)
        said.append(f"pictures and figures judged: {right}/{len(kept['looked'])} right")
        said += [f"judge: picture, card {numbers[card]}: {problem}" for card, problem in wrong.items()]
    if kept["not_looked"]:
        said.append(f"pictures not all judged: {kept['not_looked']}")
    return [(None, one) for one in said]


def told(kept: dict) -> tuple[bool | None, str]:
    """The lesson's pictures, as one of its checks."""
    made = sum(bool(c["picture"]) for c in kept["cards"])
    asked = made + kept["failures"] + len(kept["to_draw"])
    if not asked:
        return None, "pictures and figures: none"
    said = f"pictures and figures: {made}/{asked} made"
    if kept["to_draw"]:
        said += f", {len(kept['to_draw'])} only the image model can draw (not asked: it costs)"
    code = (kept["error"] or {}).get("code", "")
    if kept["failures"]:
        said += f", {kept['failures']} failed ({code})"
    if kept["failures"] and refused(code):
        return None, said  # the service's refusal, not the lesson's fault
    return not kept["failures"], said


def figure_of(card: dict, folder: Path) -> dict:
    """A card's figure already drawn (illustrated), as bench_figures.draw answers it."""
    if not card.get("picture", "").endswith(".svg"):
        return {"error": "not drawn"}
    return {"svg": (folder / "images" / card["picture"]).read_text(encoding="utf-8"), "seconds": 0}


def _embedded(package, name: str) -> str:
    kind = TYPES.get(Path(name).suffix, "application/octet-stream")
    return f"data:{kind};base64,{base64.b64encode(package.media_bytes(name)).decode()}"


def _origin(card: dict) -> str:
    """Where the card's picture comes from, as its Anki note says it (HTML): a figure's Typst and
    packages; "in SVG" when the AI drew it by hand (no family for it, or Typst refused it twice)."""
    from app.note_types.picture import source
    from notosaurus_core.models import Card

    made = Card.model_validate(card)
    by_hand = made.picture_source is not None and made.picture_source.engine == "svg"
    return source(made) + (", in SVG" if by_hand else "")


def _under(card: dict, kept: dict) -> str:
    """Under a card's picture: what the judge said of it, and the free ones it was chosen among."""
    said = ""
    if (problem := kept.get("looked", {}).get(card.get("id"))) is not None:
        said = (
            f'<div class="bad">✗ {html.escape(problem)}</div>' if problem else '<div class="good">✓ judged right</div>'
        )
    if found := kept.get("found", {}).get(card.get("id")):
        seen = "".join(
            f'<a href="{html.escape(f["page"])}" title="{html.escape(f"{f['title']} · {f['licence']}")}"'
            f'{" class=chosen" if f["chosen"] else ""}><img src="{f["preview"]}" alt="{html.escape(f["title"])}"></a>'
            for f in found
        )
        how = "the one chosen framed" if any(f["chosen"] for f in found) else "none chosen"
        said += f"<details><summary>{len(found)} free pictures found, {how}</summary>"
        said += f'<div class="found">{seen}</div></details>'
    return said


def in_package(package, cards: list[dict], kept: dict | None = None) -> list[dict]:
    """What each card shows and says on each side in the package: {"front", "back"}, HTML to put in
    the report. `kept`: its pictures', what the judge said of them (look_at) under each."""
    notes = {(fields := package.fields_by_name(note)).get("Id", ""): fields for note in package.notes}
    # heard before its answer is written (a dictation's note type, whose question holds the sound)
    dictated = {
        package.fields_by_name(note).get("Id", "")
        for note in package.notes
        if all("{{Audio}}" in template["qfmt"] for template in package.models[note[1]]["tmpls"])
    }
    # a diagram's label: its note's Id is its lesson, its photo, its number (diagram_fields)
    labels = {tuple(key.split(":")[-2:]): fields for key, fields in notes.items() if key.count(":") == 2}

    def images(value: str) -> str:
        return "".join(
            f'<img src="{_embedded(package, n)}" alt="">'
            for n in re.findall(r'<img src="([^"]+)"', value)
            if n in package.media
        )

    def sounds(value: str) -> str:
        return "".join(
            f'<audio controls preload="metadata" src="{_embedded(package, n)}"></audio>'
            for n in re.findall(r"\[sound:([^\]]+)\]", value)
            if n in package.media
        )

    sides = []
    for card in cards:
        mask = card.get("mask")
        fields = labels.get((str(mask["page"]), str(mask["n"]))) if mask else notes.get(card.get("id", ""))
        if fields is None:  # not sent (no answer)
            sides.append({"front": "", "back": ""})
            continue
        front, back = images(fields.get("Picture", "")), images(fields.get("BackPicture", ""))
        if mask:
            shown = images(fields["Image"])
            front = f'<div class="notosaurus-diagram">{shown}{fields["Masks"]}</div>'
            back = f'<div class="notosaurus-diagram">{shown}{fields["AnswerMasks"]}</div>'
        heard = sounds(fields.get("Audio", ""))
        asked = f'<div class="info">🎧 heard, to write:</div>{heard}' if heard and card.get("id") in dictated else ""
        said = _origin(card)
        under = _under(card, kept or {})
        credit = (f'<div class="info">{said}</div>' if said else "") + under
        sides.append(
            {
                "front": front + (credit if front else "") + sounds(fields.get("FrontAudio", "")) + asked,
                "back": back + (credit if back and not mask else "" if front else under) + ("" if asked else heard),
            }
        )
    return sides
