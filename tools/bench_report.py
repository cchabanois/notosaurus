"""The lessons bench's report (tools/bench.py): one page, each lesson's photos beside its cards,
its checks, what the judge said, and an earlier run's cards; with --media, each card's picture,
figure and sounds (bench_media.in_package). All is in it, photos and sounds (a single file to
open or keep): as private as the lessons."""

import base64
import html
import io
from pathlib import Path

WIDTH = 1100  # the photos made smaller: enough to read a page's handwriting

STYLE = """
body{font:15px/1.4 system-ui,sans-serif;margin:24px auto;max-width:1300px;padding:0 16px;color:#222;background:#fff}
h1{font-size:22px}h2{font-size:18px;margin:0}
section{border:1px solid #ccc;border-radius:8px;padding:14px;margin:18px 0}
.lesson{display:grid;grid-template-columns:minmax(240px,2fr) 3fr;gap:16px;margin-top:10px}
img{width:100%;border:1px solid #ddd}table{border-collapse:collapse;width:100%}
td,th{border-bottom:1px solid #ddd;padding:5px 8px;text-align:left;vertical-align:top}
.info{color:#666;font-size:13px}.bad{color:#a40000}.good{color:#176117}tr.problem{background:#fff0ee}
ul{padding-left:18px}summary{cursor:pointer;margin-top:10px}
td img{width:auto;max-width:220px;max-height:220px;display:block;margin-top:6px}
td audio{display:block;height:32px;width:220px;margin-top:6px}
td .notosaurus-diagram{max-width:320px}td .notosaurus-diagram img{width:100%;max-width:none;max-height:none;margin:0}
@media(max-width:800px){.lesson{grid-template-columns:1fr}}
"""


def _photo(path: Path) -> str:
    from PIL import Image, ImageOps

    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    image.thumbnail((WIDTH, WIDTH * 2))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=75)
    source = f"data:image/jpeg;base64,{base64.b64encode(out.getvalue()).decode()}"
    return f'<img src="{source}" alt="{html.escape(path.stem)}">'


def _cards(cards: list[dict], problems: list[dict], shown: list[dict] | None = None) -> str:
    """The cards' table. `shown`: each one's pictures and sounds, by side (HTML), when made."""
    wrong = {p["card"] for p in problems}
    rows = []
    for n, c in enumerate(cards, 1):
        info = f'<div class="info">{html.escape(c["info"])}</div>' if c.get("info") else ""
        info += f'<div class="info">✗ {html.escape(" · ".join(c["choices"]))}</div>' if c.get("choices") else ""
        info += f'<div class="info">figure: {html.escape(c["figure"])}</div>' if c.get("figure") else ""
        front, back = html.escape(c.get("front", "")), html.escape(c.get("back", ""))
        if shown:
            front, back = front + shown[n - 1]["front"], back + shown[n - 1]["back"]
        rows.append(
            f"<tr{' class=problem' if n in wrong else ''}><td>{n}</td><td>{front}</td><td>{back}{info}</td></tr>"
        )
    return f"<table><tr><th></th><th>Front</th><th>Back</th></tr>{''.join(rows)}</table>"


def _judged(judged: dict) -> str:
    if "error" in judged:
        return f"<p>Not judged: {html.escape(judged['error'])}</p>"
    problems = "".join(
        f'<li class="bad">{p["kind"]}{f", card {p['card']}" if p["card"] else ""}: {html.escape(p["said"])}</li>'
        for p in judged["problems"]
    )
    said = f"<h3>The judge</h3><ul>{problems or '<li class=good>no problem found</li>'}</ul>"
    if history := judged.get("history"):
        said += f"<p>Problems in the runs before: {', '.join(str(n) for n in history)} (the latest last)</p>"
    if verdict := judged.get("verdict"):
        reasons = "".join(f"<li>{html.escape(r)}</li>" for r in judged["reasons"])
        said += f"<p>Against {html.escape(judged['against'])}: <b>{verdict}</b></p><ul>{reasons}</ul>"
    return said


def _tries(over: dict | None, others: list[tuple[dict, list[dict]]]) -> str:
    """A lesson made several times: the answers not in every try, then each other try."""
    if not over:
        return ""
    missed = "".join(
        f"<li>{html.escape(said)}: {n} of {over['made']}</li>" for said, n in over["answers"] if n < over["made"]
    )
    told = f"<h3>Over {over['made']} tries: {over['passed']} pass</h3>"
    told += f"<p>Answers not always there:</p><ul>{missed}</ul>" if missed else "<p>The same answers every time.</p>"
    for n, (kept, cards) in enumerate(others, 2):
        if "error" in kept:
            told += f"<p class=bad>Try {n}: {html.escape(kept['error'])}</p>"
            continue
        bad = "".join(f"<li class=bad>✗ {html.escape(what)}</li>" for ok, what in kept["checks"] if ok is False)
        judged = kept.get("judged", {})
        told += f"<details><summary>{'✗' if bad else '✓'} Try {n}, {len(cards)} cards</summary><ul>{bad}</ul>"
        told += f"{_cards(cards, judged.get('problems', []))}{_judged(judged) if judged else ''}</details>"
    return told


def lesson(
    name: str,
    photos: list[Path],
    kept: dict,
    cards: list[dict],
    before: tuple[str, list[dict]] | None,
    shown: list[dict] | None = None,
    others: list[tuple[dict, list[dict]]] | None = None,
) -> str:
    """One lesson's section. `kept`: what run.json keeps of it; `shown`: as _cards takes it;
    `others`: its other tries (--times), what is kept of each and its cards."""
    again = _tries(kept.get("tries"), others or [])
    if "error" in kept:
        error = f"<p class=bad>{html.escape(kept['error'])}</p>"
        return f"<section><h2>✗ {html.escape(name)}</h2>{error}{again}</section>"
    failed = any(ok is False for ok, _ in kept["checks"])
    judged = kept.get("judged", {})
    checks = "".join(
        f"<li class={'info' if ok is None else 'good' if ok else 'bad'}>"
        f"{'·' if ok is None else '✓' if ok else '✗'} {html.escape(what)}</li>"
        for ok, what in kept["checks"]
    )
    facts = f"{len(cards)} cards" + (f" · about {kept['cost']:.3f} $" if "cost" in kept else "")
    if "total" in (took := kept.get("seconds", {})):
        facts += f" · {took['total']:.0f} s" + (
            f", the first card after {took['first']:.0f} s" if "first" in took else ""
        )
    earlier = ""
    if before:
        earlier = f"<details><summary>Before: {html.escape(before[0])}, {len(before[1])} cards</summary>"
        earlier += f"{_cards(before[1], [])}</details>"
    listed = f"<details{' open' if failed else ''}><summary>Checks</summary><ul>{checks}</ul></details>"
    return (
        f"<section><h2>{'✗' if failed else '✓'} {html.escape(name)}</h2><div class=info>{facts}</div>"
        f"<div class=lesson><div>{''.join(_photo(p) for p in photos)}</div>"
        f"<div>{_cards(cards, judged.get('problems', []), shown)}{earlier}{_judged(judged) if judged else ''}"
        f"{listed}{again}</div></div></section>"
    )


def write(path: Path, title: str, facts: list[str], lessons: list[str]) -> None:
    from app.note_types.diagram import DIAGRAM_CSS  # a diagram's masks, placed as Anki places them

    said = "".join(f"<li>{html.escape(f)}</li>" for f in facts)
    path.write_text(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f"<title>{html.escape(title)}</title><style>{DIAGRAM_CSS}{STYLE}</style><h1>{html.escape(title)}</h1><ul>{said}</ul>"
        f"{''.join(lessons)}</html>",
        encoding="utf-8",
    )
