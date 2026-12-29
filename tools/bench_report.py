"""The lessons bench's report (tools/bench.py): one page, each lesson's photos beside its cards,
its checks, what the judge said, and an earlier run's cards; with --media, each card's picture,
figure and sounds (bench_media.in_package), the formulas drawn as Anki draws them. All is in it,
photos, sounds and MathJax (a single file to open or keep): as private as the lessons."""

import base64
import html
import io
import re
import statistics
from collections.abc import Callable
from pathlib import Path

from bench_score import FAILED_CHECK, mean, overall

STATIC = Path(__file__).resolve().parents[1] / "static"
WIDTH = 1100  # the photos made smaller: enough to read a page's handwriting

STYLE = """
body{font:15px/1.4 system-ui,sans-serif;margin:24px auto;max-width:1300px;padding:0 16px;color:#222;background:#fff}
h1{font-size:22px}h2{font-size:18px;margin:0}
section{border:1px solid #ccc;border-radius:8px;padding:14px;margin:18px 0}
.lesson{display:grid;grid-template-columns:minmax(240px,2fr) 3fr;gap:16px;margin-top:10px}
img{width:100%;border:1px solid #ddd}table{border-collapse:collapse;width:100%}
td,th{border-bottom:1px solid #ddd;padding:5px 8px;text-align:left;vertical-align:top}
.summary td,.summary th{text-align:right;white-space:nowrap}
.summary :is(td,th):first-child{text-align:left;white-space:normal}
.summary tfoot td{font-weight:bold;border-top:2px solid #999}.score{margin:0 0 10px}.score b{font-size:34px}
.info{color:#666;font-size:13px}.bad{color:#a40000}.good{color:#176117}tr.problem{background:#fff0ee}
ul{padding-left:18px}summary{cursor:pointer;margin-top:10px}
td img{width:auto;max-width:220px;max-height:220px;display:block;margin-top:6px}
.found{display:flex;flex-wrap:wrap;gap:4px}.found img{max-width:110px;max-height:110px;margin:0}
.found .chosen img{outline:3px solid #176117}
td audio{display:block;height:32px;width:220px;margin-top:6px}
td .notosaurus-diagram{max-width:320px}td .notosaurus-diagram img{width:100%;max-width:none;max-height:none;margin:0}
@media(max-width:800px){.lesson{grid-template-columns:1fr}}
"""


def summary(tries: dict[str, list[dict]], scores: dict[str, int], before: dict[str, int]) -> str:
    """The run's score, then the lessons in one table, each a link to its section: its score and the
    one before (bench_score), its cards, its seconds, its cost, and their total. `tries`: what
    run.json keeps of each; several: the first's cards and pictures, the medians of the others' figures."""

    def middle(tried: list[dict], of: Callable[[dict], float | None]) -> float | None:
        known = [value for kept in tried if (value := of(kept)) is not None]
        return statistics.median(known) if known else None

    def cell(value: float | None, form: str) -> str:
        return f"<td>{'' if value is None else form.format(value)}</td>"

    # the pictures' cost is known with --media alone: the cards' only, else
    pictured = any("pictures_cost" in tried[0] for tried in tries.values())
    rows, costs, pictures_costs = [], [], []
    for name, tried in tries.items():
        cost, pictures_cost = middle(tried, lambda kept: kept.get("cost")), tried[0].get("pictures_cost")
        costs.append(cost)
        pictures_costs.append(pictures_cost)
        whole = cost + pictures_cost if cost is not None and pictures_cost is not None else cost
        failed = any("error" in kept or any(ok is False for ok, _ in kept["checks"]) for kept in tried)
        took = {
            key: middle(tried, lambda kept, key=key: kept.get("seconds", {}).get(key))
            for key in ("first", "total", "pictures")
        }
        link = f'<a href="#{html.escape(name)}">{html.escape(name)}</a>'
        rows.append(
            f"<tr{' class=problem' if failed else ''}><td>{'✗' if failed else '✓'} {link}</td>"
            + cell(scores.get(name), "<b>{:.0f}</b>")
            + cell(before.get(name), "{:.0f}")
            + cell(tried[0].get("cards"), "{:.0f}")
            + "".join(cell(took[key], "{:.0f} s") for key in ("first", "total", "pictures"))
            + cell(cost, "{:.3f} $")
            + (cell(pictures_cost, "{:.3f} $") + cell(whole, "{:.3f} $") if pictured else "")
            + "</tr>"
        )
    heads = ("Lesson", "Score", "Before", "Cards", "First card", "All cards", "Then pictures", "Cards' cost")
    heads += ("Pictures' cost", "Lesson's cost") if pictured else ()

    def total(of: list[float | None]) -> float | None:
        known = [value for value in of if value is not None]
        return sum(known) if known else None

    foot = (
        "<td>Total (the score: the mean)</td>"
        + cell(mean(scores), "{:.0f}")
        + "<td></td>"
        + cell(total([tried[0].get("cards") for tried in tries.values()]), "{:.0f}")
        + "<td></td><td></td><td></td>"
        + cell(total(costs), "{:.3f} $")
        + (
            cell(total(pictures_costs), "{:.3f} $") + cell(total(costs + pictures_costs), "{:.3f} $")
            if pictured
            else ""
        )
    )
    head = "".join(f"<th>{h}</th>" for h in heads)
    how = (
        "Score, out of 100: the share of cards the judge finds right (an unclear one counts half, something "
        f"missing as one more bad card), less {FAILED_CHECK} for each check failed; 0 when the AI made no cards. "
        "A few points between two runs mean nothing."
    )
    told = f"<p class=info>{how}</p>" if scores else ""
    score = "<p class=score><b>{}/100</b> {}</p>".format(*overall(scores, before)) if scores else ""
    table = f"<table><tr>{head}</tr>{''.join(rows)}<tfoot><tr class=total>{foot}</tr></tfoot></table>"
    return f"<section class=summary>{score}{table}{told}</section>"


def _took(kept: dict) -> str:
    """Its seconds, said."""
    took = kept.get("seconds", {})
    said = f" · {took['total']:.0f} s" if "total" in took else ""
    said += f", the first card after {took['first']:.0f} s" if "total" in took and "first" in took else ""
    return said + (f" · then {took['pictures']:.0f} s for its pictures" if "pictures" in took else "")


def _photo(path: Path) -> str:
    from PIL import Image, ImageOps

    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    image.thumbnail((WIDTH, WIDTH * 2))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=75)
    source = f"data:image/jpeg;base64,{base64.b64encode(out.getvalue()).decode()}"
    return f'<img src="{source}" alt="{html.escape(path.stem)}">'


def _fields(card: dict) -> str:
    """The card's fields but its front and back, as its Anki note marks them; then what the AI
    said of the lesson (a doubt), of its figure and of its picture."""
    figure, picture = card.get("figure"), card.get("picture_prompt")
    kind, search = card.get("figure_kind"), card.get("picture_search")
    doubt = card.get("doubt") or {}
    said = [
        card.get("info"),
        card.get("fun_fact") and f"💡 {card['fun_fact']}",
        card.get("choices") and f"✗ {' · '.join(card['choices'])}",
        card.get("explanation") and f"💬 {card['explanation']}",
        card.get("mnemonic") and f"🧠 {card['mnemonic']}",
        doubt and f"⚠️ {doubt['reason']} Corrected: {doubt['front']} → {doubt['back']}",
        card.get("subdeck") and f"sub-deck: {card['subdeck']}",
        card.get("tags") and f"tags: {', '.join(card['tags'])}",
        figure and f"figure{f' ({kind})' if kind else ''}: {figure}",
        picture and f"picture: {picture}{f' (searched: {search})' if search else ''}",
    ]
    return "".join(f'<div class="info">{html.escape(s)}</div>' for s in said if s)


def _options(made: dict, kept: dict) -> str:
    """How the lesson was made: its deck, what the AI chose, the options kept, its voice."""
    options = kept.get("options", {})
    names = {"typing": "typed answers", "reverse": "both ways", "dictation": "dictation"}
    said = [name for key, name in names.items() if options.get(key)]
    said += ["read aloud"] if made.get("read_aloud") else []
    said.append(f"voice {kept['voice']}" if kept.get("voice") else "no sound")
    lines = [f"Deck: {made['deck']['deck']}", made.get("choice"), f"Options: {', '.join(said)}"]
    return "".join(f"<div class=info>{html.escape(line)}</div>" for line in lines if line)


def _cards(cards: list[dict], problems: list[dict], shown: list[dict] | None = None) -> str:
    """The cards' table. `shown`: each one's pictures and sounds, by side (HTML), when made."""
    wrong = {p["card"] for p in problems}
    rows = []
    for n, c in enumerate(cards, 1):
        front, back = html.escape(c.get("front", "")), html.escape(c.get("back", ""))
        if shown:
            front, back = front + shown[n - 1]["front"], back + shown[n - 1]["back"]
        rows.append(
            f"<tr{' class=problem' if n in wrong else ''}><td>{n}</td><td>{front}</td><td>{back}{_fields(c)}</td></tr>"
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
        told += f"<details><summary>{'✗' if bad else '✓'} Try {n}, {len(cards)} cards{_took(kept)}</summary>"
        told += f"<ul>{bad}</ul>"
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
    made: dict | None = None,
) -> str:
    """One lesson's section. `kept`: what run.json keeps of it; `shown`: as _cards takes it;
    `others`: its other tries (--times), what is kept of each and its cards; `made`: the AI's answer."""
    again = _tries(kept.get("tries"), others or [])
    if "error" in kept:
        error = f"<p class=bad>{html.escape(kept['error'])}</p>"
        return f"<section id='{html.escape(name)}'><h2>✗ {html.escape(name)}</h2>{error}{again}</section>"
    failed = any(ok is False for ok, _ in kept["checks"])
    judged = kept.get("judged", {})
    checks = "".join(
        f"<li class={'info' if ok is None else 'good' if ok else 'bad'}>"
        f"{'·' if ok is None else '✓' if ok else '✗'} {html.escape(what)}</li>"
        for ok, what in kept["checks"]
    )
    facts = f"{len(cards)} cards" + (f" · about {kept['cost']:.3f} $" if "cost" in kept else "")
    facts += f" + {kept['pictures_cost']:.3f} $ for its pictures" if kept.get("pictures_cost") else ""
    facts += _took(kept)
    earlier = ""
    if before:
        earlier = f"<details><summary>Before: {html.escape(before[0])}, {len(before[1])} cards</summary>"
        earlier += f"{_cards(before[1], [])}</details>"
    listed = f"<details{' open' if failed else ''}><summary>Checks</summary><ul>{checks}</ul></details>"
    return (
        f"<section id='{html.escape(name)}'><h2>{'✗' if failed else '✓'} {html.escape(name)}</h2>"
        f"<div class=info>{facts}</div>"
        f"{_options(made, kept) if made else ''}"
        f"<div class=lesson><div>{''.join(_photo(p) for p in photos)}</div>"
        f"<div>{_cards(cards, judged.get('problems', []), shown)}{earlier}{_judged(judged) if judged else ''}"
        f"{listed}{again}</div></div></section>"
    )


def _formulas() -> str:
    """The app's own MathJax (set up as Anki's), its fonts in it, and the page's formulas drawn:
    those Anki draws, between \\( … \\) or \\[ … \\]."""
    vendor = STATIC / "vendor" / "mathjax"

    def font(m: re.Match) -> str:
        data = (vendor / "output/chtml/fonts/woff-v2" / m[1]).read_bytes()
        return f"data:font/woff;base64,{base64.b64encode(data).decode()}"

    bundle = (vendor / "tex-chtml-full.js").read_text("utf-8")
    bundle = re.sub(r"%%URL%%/(MathJax_[\w-]+\.woff)", font, bundle)
    only_anki_s = (
        r'Object.assign(MathJax.tex, { displayMath: [["\\[", "\\]"]], '
        "processEscapes: false, processEnvironments: false, processRefs: false });"
    )
    drawn = "MathJax.startup.promise.then(() => MathJax.typesetPromise());"
    scripts = ((STATIC / "mathjax-config.js").read_text("utf-8"), only_anki_s, bundle, drawn)
    return "".join(f"<script>{script}</script>" for script in scripts)


def write(path: Path, title: str, facts: list[str], lessons: list[str]) -> None:
    from app.note_types.diagram import DIAGRAM_CSS  # a diagram's masks, placed as Anki places them

    said = "".join(f"<li>{html.escape(f)}</li>" for f in facts)
    body = "".join(lessons)
    formulas = _formulas() if "\\(" in body or "\\[" in body else ""  # 2 MB: only when there are some
    path.write_text(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f"<title>{html.escape(title)}</title><style>{DIAGRAM_CSS}{STYLE}</style><h1>{html.escape(title)}</h1><ul>{said}</ul>"
        f"{body}{formulas}</html>",
        encoding="utf-8",
    )
