"""tools/bench.py --local: the lessons made by this checkout, not by the relay (the demo AI
here: no key, no cost)."""

import base64
import json
import os
import sys
from datetime import datetime

import pytest
from helpers import plain_image

from notosaurus_core import llm
from notosaurus_core.models import AiCall
from tools import bench, bench_judge, bench_score


@pytest.fixture
def lessons(tmp_path, monkeypatch, client):
    """Two lessons and an app whose AI is the demo; the relay never asked. (`client`: the
    environment and the sounds main() changes, put back after the test.)"""
    saved = {"deck": "Espagnol", "prompt": "", "cards": [], "created_at": "2026-01-01", "updated_at": "2026-01-01"}
    for name in ("pc-1-espagnol-famille", "pc-2-espagnol-famille"):
        folder = tmp_path / "bench" / "lessons" / name
        folder.mkdir(parents=True)
        (folder / "lesson.json").write_text(json.dumps(saved), encoding="utf-8")
        (folder / "expect.json").write_text(json.dumps({"contains": ["la madre"]}), encoding="utf-8")
        (folder / "page-1.jpg").write_bytes(plain_image(60, 80))
    monkeypatch.setattr(bench, "relay", lambda: pytest.fail("the relay asked"))
    return tmp_path / "bench"


def run(monkeypatch, folder, *options) -> tuple[int, dict]:
    argv = ["bench.py", "--bench", str(folder), "--app", str(folder), "--jobs", "1", "--local", *options]
    monkeypatch.setattr(sys, "argv", argv)
    code = bench.main()
    kept = max((folder / "runs").glob("2*/run.json"))
    return code, json.loads(kept.read_text(encoding="utf-8"))


def making(cards: list[dict]):
    """The AI answering these cards for every lesson."""

    async def made(s, images, prompt, options, on_card):
        return llm.Extracted.model_validate({"deck": {"deck": "x", "cards": cards}, "turns": [], "frames": []})

    return made


def test_the_lessons_made_here_and_checked(lessons, monkeypatch, capsys):
    code, kept = run(monkeypatch, lessons)
    assert code == 0, capsys.readouterr().out
    assert kept["ai"].startswith("fake") and len(kept["lessons"]) == 2
    for lesson in kept["lessons"].values():
        assert lesson["voice"].startswith("es-ES") and [True, "contains 'la madre'"] in lesson["checks"]


def test_no_lesson_started_past_the_budget(lessons, monkeypatch, capsys):
    """The first lesson's cost reaches the budget: the second isn't made; a failed one's counts too."""
    asked = []

    async def paid(s, images, prompt, options, on_card):
        asked.append(prompt)
        await llm.record(s, "fake", "demo", 1000, 1000, cost=0.5)
        raise llm.ExtractionError("llm.empty")

    monkeypatch.setattr(llm, "extract_cards", paid)
    code, kept = run(monkeypatch, lessons, "--budget", "0.5")
    assert code == 1 and len(asked) == 1 and kept["cost"] == 0.5
    assert "budget" in kept["lessons"]["pc-2-espagnol-famille"]["error"]


def test_vertex_charges_the_project_named_and_never_the_key(lessons, monkeypatch):
    """gcloud's login may charge another project (its quota project): the one named is charged."""
    from google.auth import environment_vars

    asked = []

    async def made(s, images, prompt, options, on_card):
        asked.append((s.gemini_options(), s.gemini_api_key, os.environ[environment_vars.GOOGLE_CLOUD_QUOTA_PROJECT]))
        raise llm.ExtractionError("llm.empty")

    monkeypatch.setenv("GOOGLE_CLOUD_QUOTA_PROJECT", "another")
    monkeypatch.setenv("GEMINI_API_KEY", "a-key")
    monkeypatch.setattr(llm, "extract_cards", made)
    _, kept = run(monkeypatch, lessons, "--vertex", "capped")
    assert asked[0] == ({"vertexai": True, "project": "capped", "location": "global"}, "", "capped")
    assert "on Vertex AI" in kept["ai"]


def test_a_cost_the_service_does_not_say():
    call = {"at": "", "kind": "extract", "provider": "x", "model": "y", "input_tokens": 1, "output_tokens": 1}
    assert bench.cost([AiCall(**call, cost=0.2, exact=True), AiCall(**call, cost=None, exact=False)]) == 0.2


def test_the_judge_fails_a_card_misread_and_compares_with_the_run_before(lessons, monkeypatch, capsys):
    """A misread card fails its lesson, something missing is only told; the cards compared with
    the latest run made with the same prompt."""
    for at, prompt, front in (("1999-01-01", "", "avant"), ("1999-01-02", "auto", "autre")):
        answers = lessons / "runs" / at / "answers"
        answers.mkdir(parents=True)
        (answers.parent / "run.json").write_text(json.dumps({"prompt": prompt, "lessons": {}}), encoding="utf-8")
        cards = [{"front": front, "back": "antes"}]
        (answers / "pc-1-espagnol-famille.json").write_text(
            json.dumps({"deck": {"deck": "x", "cards": cards}}), encoding="utf-8"
        )
    seen = []

    async def judged(s, photos, prompt, reference, cards):
        kind = "misread" if not seen else "missing"
        return bench_judge.Judgement(reading="", problems=[bench_judge.Problem(kind=kind, card=1, said="<b>non</b>")])

    async def compared(s, photos, prompt, reference, now, before):
        seen.append(before)
        return bench_judge.Compared(verdict="worse", reasons=["why"])

    monkeypatch.setitem(sys.modules, "bench_judge", bench_judge)
    monkeypatch.setattr(bench_judge, "judge", judged)
    monkeypatch.setattr(bench_judge, "compare", compared)
    code, kept = run(monkeypatch, lessons, "--judge")
    out = capsys.readouterr().out
    first, second = kept["lessons"].values()
    assert code == 1 and "1/2 lessons pass" in out and "1 worse" in out
    assert [False, "judge: misread: <b>non</b>"] in first["checks"]
    assert [None, "judge: missing: <b>non</b>"] in second["checks"]
    assert [c["front"] for c in seen[0]] == ["avant"] and first["judged"]["against"] == "1999-01-01"
    assert "verdict" not in second["judged"]  # no earlier run has it
    report = max((lessons / "runs").glob("2*/report.html")).read_text(encoding="utf-8")
    assert "data:image/jpeg" in report and "avant" in report and "la madre" in report
    assert "<b>non" not in report and "&lt;b&gt;non" in report
    # The table at the top: each lesson's score and a link to it, the run's mean
    cards = first["cards"]
    marks = [round(100 * (cards - 1) / cards), round(100 * cards / (cards + 1))]
    assert list(kept["scores"].values()) == marks and f"<b>{round(sum(marks) / 2)}/100</b>" in report
    assert 'href="#pc-1-espagnol-famille"' in report and "id='pc-1-espagnol-famille'" in report
    assert all(f"<b>{mark}</b>" in report for mark in marks)


def test_the_score_is_counted_not_asked():
    """The share of good cards, less the checks failed; a refused lesson counts 0, one not tried or
    not judged isn't counted, a lesson's tries give their mean."""

    def kept(cards: int, *problems: tuple[str, int], failed: int = 0) -> dict:
        checks = [[False, "judge: misread: x"], *[[False, "voice none"]] * failed, [None, "told"]]
        return {"cards": cards, "checks": checks, "judged": {"problems": [{"kind": k, "card": n} for k, n in problems]}}

    run = {
        "right": kept(10),
        "wrong": kept(10, ("misread", 2), ("wrong", 2), ("unclear", 3)),  # card 2 lost once
        "missing": kept(4, ("missing", 0)),
        "checks": kept(10, failed=2),
        "none left": kept(2, ("wrong", 1), ("invented", 2), failed=3),
        "refused": {"error": "llm.refused"},
        "tries": kept(10),
        "tries~2": {"error": "llm.truncated"},
        "late": {"error": "not tried: the budget (1.00 $) is reached"},
        "limit": {"error": "slow down", "fault": True},
        "unjudged": {"cards": 3, "checks": []},
    }
    expected = {"right": 100, "wrong": 85, "missing": 80, "checks": 80, "none left": 0, "refused": 0, "tries": 50}
    assert bench_score.scores(run) == expected and bench_score.mean(expected) == 56
    assert bench_score.scores({"refused": run["refused"], "unjudged": run["unjudged"]}) == {}  # a run not judged


@pytest.mark.parametrize(
    ("first", "second", "verdict"),
    [("A", "B", "better"), ("B", "A", "worse"), ("same", "same", "same"), ("A", "A", "undecided")],
)
def test_better_only_when_both_orders_agree(first, second, verdict):
    """Asked twice, the sets swapped: always "A" is a preference for the first, not for the cards."""
    said = [bench_judge.Preference(reason="", better=b) for b in (first, second)]
    assert bench_judge.agreed(*said).verdict == verdict


def test_what_no_card_may_say(lessons, monkeypatch, capsys):
    """expect.json "excludes": a mistake the page corrects, copied onto a card."""
    folder = lessons / "lessons" / "pc-1-espagnol-famille"
    (folder / "expect.json").write_text(json.dumps({"excludes": ["la madre", "witch"]}), encoding="utf-8")
    code, kept = run(monkeypatch, lessons, "--only", "pc-1,nothing")
    (lesson,) = kept["lessons"].values()
    assert code == 1 and [False, "doesn't contain 'la madre'"] in lesson["checks"]
    assert [True, "doesn't contain 'witch'"] in lesson["checks"]


@pytest.mark.parametrize(("corrected", "right"), [("Ich nehme den roten Pulli.", True), ("den Pulli rot", False)])
def test_a_mistake_of_the_page_told_to_the_parent_is_not_taught(lessons, monkeypatch, capsys, corrected, right):
    """The card keeps the page's words, the correction beside it: right, when it does correct it."""
    doubt = {"reason": "The adjective.", "front": corrected, "back": "la madre"}
    cards = [{"front": "Ich nehme den Pulli rot.", "back": "la madre", "doubt": doubt}]
    monkeypatch.setattr(llm, "extract_cards", making(cards))
    folder = lessons / "lessons" / "pc-1-espagnol-famille"
    (folder / "expect.json").write_text(json.dumps({"excludes": ["den Pulli rot"]}), encoding="utf-8")
    _, kept = run(monkeypatch, lessons, "--only", "pc-1")
    (lesson,) = kept["lessons"].values()
    said = {what: ok for ok, what in lesson["checks"] if "den Pulli rot" in what}
    assert list(said.values()) == [right]


def test_the_judge_is_shown_what_the_parent_and_the_pupil_get(lessons, monkeypatch):
    """The lesson's options (Anki makes the cards the other way round itself: the judge asked for
    them), the mistakes told; a reference nobody checked said so."""
    from app.anki import typed

    doubt = {"reason": "It is 1789.", "front": "Bastille", "back": "1789"}
    cards = [
        {"front": "Bastille", "back": "1788", "doubt": doubt},
        {"front": "In {{c1::1789}}", "back": ""},
        {"front": "Which?", "back": "a", "choices": ["b", "c"]},
    ]
    made = {"deck": {"cards": cards}, "reverse": True, "typing": True}
    plain, gap, choice = bench_judge.shown(bench.as_got(made, {"reverse": False, "typing": False})).splitlines()
    assert typed("1788") and "asked the other way round too" in plain and "its answer typed" in plain
    assert "the parent is told: It is 1789. Corrected: Bastille → 1789" in plain
    assert "other way" not in gap + choice and "typed" not in gap + choice
    made |= {"reverse": False, "typing": False}
    assert "other way" not in bench_judge.shown(bench.as_got(made, {"reverse": False, "typing": False}))
    unchecked = bench_judge._asked("", "(Transcribed from the photo; not checked by a person yet.)")
    assert 'checked_by_a_person="no"' in unchecked
    assert 'checked_by_a_person="yes"' in bench_judge._asked("", "Le chien : el perro")


REFUSED = llm.ExtractionError("llm.invalid_key", provider="Gemini")


def test_a_service_refusing_stops_the_run_which_says_nothing(lessons, monkeypatch, capsys):
    """A spend cap reached in the middle of a run: nothing more asked, no lesson blamed, no score."""
    asked = []

    async def refusing(s, images, prompt, options, on_card):
        asked.append(prompt)
        raise REFUSED

    monkeypatch.setattr(llm, "extract_cards", refusing)
    code, kept = run(monkeypatch, lessons, "--times", "2")
    assert code == 1 and len(asked) == 1 and kept["scores"] == {} and "llm.invalid_key" in kept["stopped"]
    assert all(one["fault"] for one in kept["lessons"].values())
    assert "STOPPED" in capsys.readouterr().out
    assert "STOPPED" in next((lessons / "runs").glob("2*/report.html")).read_text(encoding="utf-8")


@pytest.mark.parametrize("said_as", ["raised", "kept"])
def test_pictures_refused_are_not_the_lesson_s_fault(lessons, monkeypatch, capsys, said_as):
    """The refusal raised, or kept among the pictures' failures: the next lesson's aren't asked."""
    from notosaurus_core import pictures

    asked = []

    async def draw_all(s, folder, cards, **options):
        asked.append(folder)
        if said_as == "raised":
            raise REFUSED
        return pictures.Drawn(2, {"code": "llm.invalid_key", "params": {}}, [])

    monkeypatch.setattr(llm, "extract_cards", making([{"front": "x", "back": "la madre", "picture_prompt": "a dog"}]))
    monkeypatch.setattr(pictures, "draw_all", draw_all)
    _, kept = run(monkeypatch, lessons, "--media")
    assert len(asked) == 1 and "stopped" in kept
    for lesson in kept["lessons"].values():
        assert [ok for ok, what in lesson["checks"] if "pictures" in what] == [None]


def test_the_judge_refused_stops_too(lessons, monkeypatch, capsys):
    asked = []

    async def refusing(*args):
        asked.append(args)
        raise REFUSED

    monkeypatch.setitem(sys.modules, "bench_judge", bench_judge)
    monkeypatch.setattr(bench_judge, "judge", refusing)
    _, kept = run(monkeypatch, lessons, "--judge")
    assert len(asked) == 1 and "stopped" in kept and kept["scores"] == {}


@pytest.mark.parametrize(
    "refused",
    [
        {"stopped": "llm.invalid_key"},
        # before runs said so: seen in their lessons
        {"lessons": {"x": {"checks": [], "judged": {"error": "ExtractionError: llm.invalid_key {}"}}}},
        {"lessons": {"x": {"checks": [[False, "pictures and figures: 0/2 made, 2 failed (llm.invalid_key)"]]}}},
    ],
)
def test_no_run_is_compared_with_one_the_service_refused(lessons, monkeypatch, capsys, refused):
    for at, said in (("1999-01-01", {}), ("1999-01-02", refused)):
        answers = lessons / "runs" / at / "answers"
        answers.mkdir(parents=True)
        (answers.parent / "run.json").write_text(json.dumps({"lessons": {}, **said}), encoding="utf-8")
        (answers / "pc-1-espagnol-famille.json").write_text(
            json.dumps({"deck": {"deck": "x", "cards": []}}), encoding="utf-8"
        )
    _, kept = run(monkeypatch, lessons)
    assert "Before: 1999-01-01" in capsys.readouterr().out
    asked = {"prompt": "", "model": "", "quick": False}
    name = "pc-1-espagnol-famille"
    assert (bench.earlier(lessons / "runs", name, kept["at"], asked) or [""])[0] == "1999-01-01"
    assert (bench.earlier(lessons / "runs", name, kept["at"], asked, "1999-01-02") or [""])[
        0
    ] == "1999-01-02"  # asked for


def test_texts_with_gaps_are_silent_as_usual(lessons, monkeypatch, capsys):
    """A lesson with a voice, its texts with gaps not read aloud: no failure for it."""
    folder = lessons / "lessons" / "pc-1-espagnol-famille"
    saved = json.loads((folder / "lesson.json").read_text(encoding="utf-8"))
    saved |= {"prompt": "Texte à trous sur la Révolution", "voice": "es-ES-ElviraNeural"}
    (folder / "lesson.json").write_text(json.dumps(saved), encoding="utf-8")
    _, kept = run(monkeypatch, lessons, "--only", "pc-1")
    (lesson,) = kept["lessons"].values()
    assert any("cloze" in what for _, what in lesson["checks"]) and lesson["voice"]
    assert [True, "sound on every card"] in lesson["checks"]


@pytest.mark.parametrize(
    ("sound", "expect", "checks"),
    [
        ("", {"silent": ["COD"]}, [[False, "no rule read aloud (read: ['accusatif (cod)'])"]]),
        ("none", {"silent": ["COD"]}, [[True, "no rule read aloud"], [True, "sound on every card"]]),
        ("none", {"silent": ["COI"]}, [[False, "silent, as the AI said: ['accusatif (cod)']"]]),
        ("none", {}, [[None, "silent, as the AI said: ['accusatif (cod)']"], [True, "sound on every card"]]),
    ],
)
def test_a_rule_in_the_pupils_language_is_not_read_by_the_voice_learned(
    lessons, monkeypatch, capsys, sound, expect, checks
):
    """expect.json "silent": a German lesson's « Accusatif (COD) » read by the German voice fails;
    a card the AI said isn't read is no failure, unless the lesson's own words say it should be."""
    name = "pc-1-espagnol-famille"
    (lessons / "lessons" / name / "expect.json").write_text(json.dumps(expect), encoding="utf-8")
    answers = lessons / "runs" / "1999-01-01" / "answers"
    answers.mkdir(parents=True)
    cards = [
        {"front": "le chien", "back": "el perro"},
        {"front": "Quel cas ?", "back": "Accusatif (COD)", "sound": sound},
    ]
    made = {"deck": {"deck": "x", "cards": cards}, "back_language": "es-ES"}
    (answers / f"{name}.json").write_text(json.dumps(made), encoding="utf-8")
    _, kept = run(monkeypatch, lessons, "--only", name, "--reuse", str(answers.parent), "--prompt", "auto")
    assert all(check in kept["lessons"][name]["checks"] for check in checks), kept["lessons"][name]["checks"]


def test_a_lesson_to_be_heard_silent_altogether_fails(lessons, monkeypatch, capsys):
    """A poem read aloud, each of its cards silenced by the AI: only told, it passed."""
    name = "pc-1-espagnol-famille"
    answers = lessons / "runs" / "1999-01-01" / "answers"
    answers.mkdir(parents=True)
    cards = [{"front": f"v. {n}", "back": f"Vers {n}", "sound": "none"} for n in (1, 2)]
    made = {"deck": {"deck": "x", "cards": cards}, "read_aloud": True}
    (answers / f"{name}.json").write_text(json.dumps(made), encoding="utf-8")
    code, kept = run(monkeypatch, lessons, "--only", name, "--reuse", str(answers.parent), "--prompt", "recitation")
    assert code == 1 and [False, "to be heard, but every card silent"] in kept["lessons"][name]["checks"]


def test_a_long_answer_is_not_typed_in_a_lesson_of_typed_ones(lessons, monkeypatch, capsys):
    """The app has short answers typed and long ones said: neither note type fails the check."""
    name = "pc-1-espagnol-famille"
    answers = lessons / "runs" / "1999-01-01" / "answers"
    answers.mkdir(parents=True)
    cards = [{"front": "je", "back": "je prenais"}, {"front": "règle", "back": "le radical de la première personne"}]
    made = {"deck": {"deck": "x", "cards": cards}, "typing": True}
    (answers / f"{name}.json").write_text(json.dumps(made), encoding="utf-8")
    _, kept = run(monkeypatch, lessons, "--only", name, "--reuse", str(answers.parent), "--prompt", "auto")
    checks = [(ok, what) for ok, what in kept["lessons"][name]["checks"] if what.startswith("note type ")]
    assert len(checks) == 2 and all(ok for ok, _ in checks), checks
    assert kept["lessons"][name]["voice"] == ""  # typed in the pupil's own language: not heard, as in the app


def test_media_shows_what_the_package_holds_and_never_pays_it_twice(lessons, monkeypatch, capsys):
    """--media: each card's sound, picture and figure in the report, on its side; a --reuse
    takes them from the run it reuses."""
    from notosaurus_core import pictures
    from notosaurus_core.models import PictureSource

    name = "pc-1-espagnol-famille"
    answers = lessons / "runs" / "1999-01-01" / "answers"
    answers.mkdir(parents=True)
    cards = [
        {"front": "la girafe", "back": "la jirafa", "picture_prompt": "a giraffe"},
        {"front": "le triangle", "back": "el triángulo", "figure": "a triangle", "picture_on_back": True},
        {"front": "(1) ?", "back": "la cabeza", "mask": {"page": 1, "n": 1, "box": [0.1, 0.1, 0.3, 0.2]}},
        {"front": "l'univers", "back": "el universo", "picture_prompt": "the universe"},
        {"front": "la feuille", "back": "la hoja", "figure": "a leaf"},
    ]
    made = {"deck": {"deck": "x", "cards": cards}, "back_language": "es-ES"}
    (answers / f"{name}.json").write_text(json.dumps(made), encoding="utf-8")
    drawn = []

    async def draw_all(s, folder, cards, **options):
        folder.mkdir(parents=True)
        for card in cards:
            if card.figure:
                drawn.append(card.front)
                card.picture = f"picture-{card.id}-00000000.svg"
                (folder / card.picture).write_text(SVG, encoding="utf-8")
                typst = card.front == "le triangle"
                card.picture_source = PictureSource(
                    source="drawn",
                    model="gemini-x",
                    engine="typst" if typst else "svg",
                    made_with=["Typst 0.15.0", "ctz-euclide 0.3.0"] if typst else [],
                )
            elif card.front == "la girafe":
                drawn.append(card.front)
                card.picture = pictures.save(folder, card, plain_image(60, 80))
        return pictures.Drawn(0, None, [cards[3].id])

    monkeypatch.setattr(pictures, "draw_all", draw_all)
    options = ("--only", name, "--prompt", "auto", "--media", "--figures")
    _, kept = run(monkeypatch, lessons, *options, "--reuse", str(answers.parent))
    said = "pictures and figures: 3/4 made, 1 only the image model can draw (not asked: it costs)"
    assert [True, said] in kept["lessons"][name]["checks"], kept
    first = max((lessons / "runs").glob("2*"))
    report = (first / "report.html").read_text(encoding="utf-8")
    rows = [row.split("</td><td>") for row in report.split("<tr><td>")[1:]]  # each: number, front, back
    assert "pictures" in kept["lessons"][name]["seconds"] and "s for its pictures" in report
    assert "image/jpeg" in rows[0][1] and "image/jpeg" not in rows[0][2]
    assert "svg+xml" in rows[1][2] and "svg+xml" not in rows[1][1]  # with its answer
    assert "Drawn by gemini-x with Typst 0.15.0, ctz-euclide 0.3.0<" in rows[1][2]  # as in Anki
    assert "Drawn by gemini-x, in SVG<" in rows[4][1]
    assert "notosaurus-mask target" in rows[2][1] and "notosaurus-mask revealed" in rows[2][2]
    assert "<img" not in rows[3][1] + rows[3][2]
    assert all("audio/mpeg" in row[2] and "audio/mpeg" not in row[1] for row in rows)
    assert drawn == ["la girafe", "le triangle", "la feuille"]  # --figures judged them, none drawn again

    monkeypatch.setattr(bench, "datetime", Later)
    run(monkeypatch, lessons, *options, "--reuse", str(first))
    assert len(drawn) == 3
    assert "svg+xml" in (max((lessons / "runs").glob("2*")) / "report.html").read_text(encoding="utf-8")


def test_each_picture_is_judged_with_those_it_was_chosen_among(lessons, monkeypatch, capsys):
    """--media --judge: what is wrong said under the picture, apart from the score; the free pictures
    found shown, the one chosen framed, those of a card none fitted too. A --reuse asks nothing again."""
    from notosaurus_core import stock
    from notosaurus_core.models import PictureSource

    name = "pc-1-espagnol-famille"
    cards = [
        {"front": "la girafe", "back": "la jirafa", "picture_prompt": "a giraffe", "picture_search": "giraffe"},
        {"front": "la mère", "back": "la madre", "picture_prompt": "a mother", "picture_search": "mother"},
        {"front": "le triangle", "back": "el triángulo", "figure": "a triangle"},
    ]
    looked = []

    async def made(*args):
        answer = {"deck": {"deck": "x", "cards": cards}, "turns": [], "frames": [], "back_language": "es-ES"}
        return llm.Extracted.model_validate(answer)

    async def judged(*args):
        return bench_judge.Judgement(reading="x", problems=[])

    async def search(query, *args, **options):
        preview = "data:image/jpeg;base64," + base64.b64encode(plain_image(200, 150)).decode()
        said = {"source": "commons", "preview": preview, "licence": "CC0"}
        return [
            stock.Found(id=f"{query}{n}", title=f"{query} <{n}>", page=f"https://x/{query}{n}", **said) for n in (1, 2)
        ]

    async def pick(s, candidates, query, context):
        return 1 if query == "giraffe" else None

    async def fetch(*args, **options):
        return plain_image(300, 200), PictureSource(source="commons", licence="CC0")

    async def check_picture(s, card, meant, data, media_type):
        looked.append((card, meant, media_type))
        await llm.record(s, "fake", "demo", 1000, 10, cost=0.01)
        return "A <zebra>, no giraffe."

    async def check_figure(s, description, svg):
        looked.append((description, "<svg" in svg))
        return ""

    monkeypatch.setattr(llm, "extract_cards", made)
    monkeypatch.setattr(bench_judge, "judge", judged)
    monkeypatch.setattr(stock, "search", search)
    monkeypatch.setattr(stock, "fetch", fetch)
    monkeypatch.setattr(llm, "pick_picture", pick)
    monkeypatch.setattr(llm, "check_picture", check_picture)
    monkeypatch.setattr(llm, "check_figure", check_figure)
    options = ("--only", name, "--media", "--judge")
    _, kept = run(monkeypatch, lessons, *options)
    checks = kept["lessons"][name]["checks"]
    assert [None, "pictures and figures judged: 1/2 right"] in checks, checks
    assert [None, "judge: picture, card 1: A <zebra>, no giraffe."] in checks
    assert kept["scores"] == {name: 100} and kept["pictures"] == {"judged": 2, "right": 1}
    assert kept["cost"] == 0.01 and kept["lessons"][name]["pictures_cost"] == 0  # the judge's, not the lesson's
    assert sorted(looked, key=len) == sorted(
        [("la girafe → la jirafa", "a giraffe", "image/jpeg"), ("a triangle", True)], key=len
    )
    first = max((lessons / "runs").glob("2*"))
    report = (first / "report.html").read_text(encoding="utf-8")
    giraffe, mother, triangle = (row for row in report.split("<tr><td>")[-3:])
    assert "✗ A &lt;zebra&gt;, no giraffe." in giraffe and "2 free pictures found, the one chosen framed" in giraffe
    assert 'title="giraffe &lt;2&gt; · CC0" class=chosen' in giraffe and giraffe.count("class=chosen") == 1
    assert "2 free pictures found, none chosen" in mother and "judged right" not in mother
    assert "✓ judged right" in triangle and "free pictures" not in triangle

    looked.clear()
    monkeypatch.setattr(bench, "datetime", Later)
    _, again = run(monkeypatch, lessons, *options, "--reuse", str(first))
    assert not looked and again["pictures"] == kept["pictures"]


def test_pictures_the_judge_cannot_see_are_said_not_judged(lessons, monkeypatch, capsys):
    async def failing(*args):
        raise RuntimeError("no answer")

    async def judged(*args):
        return bench_judge.Judgement(reading="x", problems=[])

    async def drawn(s, folder, cards, **options):
        cards[0].picture = pictures.save(folder, cards[0], plain_image(60, 80))
        return pictures.Drawn(0, None, [])

    from notosaurus_core import pictures

    monkeypatch.setattr(llm, "extract_cards", making([{"front": "a", "back": "la madre", "picture_prompt": "x"}]))
    monkeypatch.setattr(pictures, "draw_all", drawn)
    monkeypatch.setattr(bench_judge, "judge", judged)
    monkeypatch.setattr(llm, "check_picture", failing)
    _, kept = run(monkeypatch, lessons, "--media", "--judge")
    checks = kept["lessons"]["pc-1-espagnol-famille"]["checks"]
    assert [None, "pictures not all judged: RuntimeError: no answer"] in checks and "pictures" not in kept


def test_each_lesson_s_cost_counts_its_pictures(lessons, monkeypatch, capsys):
    """Its cards' and its pictures' costs apart, those of one that failed too, and their total."""
    from notosaurus_core import pictures

    async def made(s, images, prompt, options, on_card):
        await llm.record(s, "fake", "demo", 1000, 1000, cost=0.1)
        cards = [{"front": "la girafe", "back": "la madre", "picture_prompt": "a giraffe"}]
        return llm.Extracted.model_validate({"deck": {"deck": "x", "cards": cards}, "turns": [], "frames": []})

    async def draw_all(s, folder, cards, **options):
        await llm.record(s, "fake", "demo", 1000, 1000, cost=0.25)
        if len(paid := [*drawn, 1]) == 2:
            raise RuntimeError("no picture")
        drawn[:] = paid
        return pictures.Drawn(1, None, [])

    drawn = []
    monkeypatch.setattr(llm, "extract_cards", made)
    monkeypatch.setattr(pictures, "draw_all", draw_all)
    _, kept = run(monkeypatch, lessons, "--media")
    assert [(one["cost"], one["pictures_cost"]) for one in kept["lessons"].values()] == [(0.1, 0.25)] * 2
    report = max((lessons / "runs").glob("2*/report.html")).read_text(encoding="utf-8")
    assert "about 0.700 $: the cards 0.200 $, the pictures and figures 0.500 $" in report
    assert report.count("<td>0.100 $</td><td>0.250 $</td><td>0.350 $</td>") == 2
    assert (
        "<td>2</td><td></td><td></td><td></td><td>0.200 $</td><td>0.500 $</td><td>0.700 $</td></tr></tfoot>" in report
    )


def test_an_answer_without_end_is_kept_to_be_read(lessons, monkeypatch, capsys):
    """Its text was lost with it: what the AI was writing couldn't be known."""
    from notosaurus_core import calls

    async def made(s, images, prompt, options, on_card):
        calls.dropped('{"cards": [{"front": "la mère la mère')
        raise llm.ExtractionError("llm.truncated")

    monkeypatch.setattr(llm, "extract_cards", made)
    run(monkeypatch, lessons)
    kept = sorted((lessons / "runs").glob("*/endless/*.txt"))
    assert len(kept) == 2 and kept[0].read_text(encoding="utf-8").endswith("la mère la mère")
    assert "without end" in capsys.readouterr().out


def test_a_dictation_is_heard_on_its_question_in_the_report(lessons, monkeypatch, capsys):
    """Shown with its answer, "Sentence 1" asked nothing."""
    name = "pc-1-espagnol-famille"
    answers = lessons / "runs" / "1999-01-01" / "answers"
    answers.mkdir(parents=True)
    made = {"deck": {"deck": "x", "cards": [{"front": "Phrase 1", "back": "Il pleut."}]}, "dictation": True}
    (answers / f"{name}.json").write_text(json.dumps(made), encoding="utf-8")
    run(monkeypatch, lessons, "--only", name, "--prompt", "auto", "--media", "--reuse", str(answers.parent))
    report = (max((lessons / "runs").glob("2*")) / "report.html").read_text(encoding="utf-8")
    (_, front, back) = report.split("<tr><td>1</td>")[1].split("</tr>")[0].replace("</td>", "").split("<td>", 2)
    assert "🎧 heard, to write:" in front and "audio/mpeg" in front
    assert back.startswith("Il pleut.") and "audio/mpeg" not in back


def test_the_report_shows_every_field_of_the_cards_and_how_the_lesson_was_made(lessons, monkeypatch, capsys):
    """What the pupil reads under the back, and why a lesson has a sound or typed answers, was in
    the AI's answer but not in the report."""
    name = "pc-1-espagnol-famille"
    answers = lessons / "runs" / "1999-01-01" / "answers"
    answers.mkdir(parents=True)
    full = {
        "front": "la mère",
        "back": "la madre",
        "info": "féminin",
        "explanation": "from <mater>",
        "mnemonic": "like maternal",
        "fun_fact": "said by all",
        "subdeck": "Famille",
        "tags": ["parents"],
        "doubt": {"reason": "It says el madre.", "front": "la mère", "back": "la madre"},
        "picture_prompt": "a mother",
        "picture_search": "mother",
    }
    figure = {"front": "le triangle", "back": "el triángulo", "figure": "a triangle", "figure_kind": "geometry"}
    made = {
        "deck": {"deck": "Espagnol::Famille", "cards": [full, figure]},
        "back_language": "es-ES",
        "typing": True,
        "choice": "One card a word.",
    }
    (answers / f"{name}.json").write_text(json.dumps(made), encoding="utf-8")
    run(monkeypatch, lessons, "--only", name, "--reuse", str(answers.parent), "--prompt", "auto")
    report = (max((lessons / "runs").glob("2*")) / "report.html").read_text(encoding="utf-8")
    shown = ["féminin", "💬 from &lt;mater&gt;", "🧠 like maternal", "💡 said by all", "sub-deck: Famille"]
    shown += ["tags: parents", "⚠️ It says el madre. Corrected: la mère → la madre"]
    shown += ["picture: a mother (searched: mother)", "figure (geometry): a triangle"]
    shown += ["Deck: Espagnol::Famille", "One card a word.", "Options: typed answers, voice es-ES"]
    assert [s for s in shown if s not in report] == []


def test_a_picture_that_fails_is_told(lessons, monkeypatch, capsys):
    """The pictures failing leave the cards checked, the lesson failed; past the budget, none is made."""
    from notosaurus_core import pictures

    async def draw_all(*args, **options):
        raise RuntimeError("down")

    monkeypatch.setattr(pictures, "draw_all", draw_all)
    code, kept = run(monkeypatch, lessons, "--media")
    assert code == 1
    for lesson in kept["lessons"].values():
        assert [False, "no pictures: RuntimeError: down"] in lesson["checks"] and lesson["cards"]


SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M1 9L9 9L5 1Z"/></svg>'


class Later(datetime):
    """A second run in the same test: another folder, whatever the clock."""

    @classmethod
    def now(cls, tz=None):
        return cls(2999, 1, 1)


def test_a_lesson_made_several_times_tells_what_is_not_always_there(lessons, monkeypatch, capsys):
    """--times: each try kept and checked, the answers some tries lack counted; past the budget,
    the last tries are the ones not made."""
    answers = iter([["Mi nombre es…", "se escribe"], ["Mi nombre es Julie", "¿Cómo se escribe?"], []])

    async def made(s, images, prompt, options, on_card):
        await llm.record(s, "fake", "demo", 1000, 1000, cost=0.5)
        cards = [{"front": f"q{n}", "back": back} for n, back in enumerate(next(answers), 1)]
        made = {"deck": {"deck": "x", "cards": cards}, "turns": [], "frames": []}
        return llm.Extracted.model_validate(made)

    monkeypatch.setattr(llm, "extract_cards", made)
    _, kept = run(monkeypatch, lessons, "--only", "pc-1", "--times", "3", "--budget", "1")
    first, second, third = kept["lessons"].values()
    assert "checks" in first and "checks" in second and "budget" in third["error"]
    assert first["tries"]["made"] == 2
    assert first["tries"]["answers"] == [["Mi nombre es…", 2], ["se escribe", 1], ["¿Cómo se escribe?", 1]]
    report = next((lessons / "runs").glob("2*/report.html")).read_text(encoding="utf-8")
    assert "se escribe: 1 of 2" in report and "Try 2, 2 cards" in report and "Try 3: Limit" not in report


def test_a_model_compared_answers_alone_and_is_timed(lessons, monkeypatch, capsys):
    """--model: no fallback model answers for it, the judge stays the settings'; the first card's
    seconds and the whole's kept, those of cards dropped forgotten; compared with its own runs."""
    for at, options in (("1999-01-01", {"model": "new", "quick": True}), ("1999-01-02", {})):
        answers = lessons / "runs" / at / "answers"
        answers.mkdir(parents=True)
        was = {"cards": 2, "checks": [], "judged": {"problems": [{"kind": "wrong", "card": 1}]}}
        then = {"prompt": "", "lessons": {"pc-1-espagnol-famille": was}, **options}
        (answers.parent / "run.json").write_text(json.dumps(then), encoding="utf-8")
        (answers / "pc-1-espagnol-famille.json").write_text(
            json.dumps({"deck": {"deck": "x", "cards": []}}), encoding="utf-8"
        )
    clock, asked, judges = [100.0], [], []
    monkeypatch.setattr(bench.time, "monotonic", lambda: clock[0])

    async def made(s, images, prompt, options, on_card):
        asked.append((s.model, s.fallback_models, options.quick))
        for wait, card in ((2, {"front": "dropped"}), (1, None), (4, {"front": "a"}), (5, {"front": "b"})):
            clock[0] += wait
            await on_card(card)
        await llm.record(s, "fake", "new", 1000, 200, cost=0.1)
        cards = [{"front": "a", "back": "la madre"}]
        return llm.Extracted.model_validate({"deck": {"deck": "x", "cards": cards}, "turns": [], "frames": []})

    async def judged(s, photos, prompt, reference, cards):
        judges.append(s.model)
        return bench_judge.Judgement(reading="", problems=[])

    async def compared(s, photos, prompt, reference, now, before):
        return bench_judge.Compared(verdict="same", reasons=[])

    monkeypatch.setitem(sys.modules, "bench_judge", bench_judge)
    monkeypatch.setattr(bench_judge, "judge", judged)
    monkeypatch.setattr(bench_judge, "compare", compared)
    monkeypatch.setattr(llm, "extract_cards", made)
    _, kept = run(monkeypatch, lessons, "--only", "pc-1", "--model", "new", "--quick", "--judge")
    (lesson,) = kept["lessons"].values()
    assert asked == [("new", "", True)] and judges == [""]
    assert lesson["seconds"] == {"first": 7.0, "total": 12.0} and lesson["tokens"] == [1000, 200]
    assert lesson["judged"]["against"] == "1999-01-01"  # not the latest, made by another model
    out = capsys.readouterr().out
    assert "first card after 7 s, the lesson after 12 s" in out
    assert "against 50 before for the 1 judged then too" in out
    assert "about 0.100 $: the cards 0.100 $, the judge 0.000 $" in max(
        (lessons / "runs").glob("2*/report.html")
    ).read_text(encoding="utf-8")
    report = max((lessons / "runs").glob("2*/report.html")).read_text(encoding="utf-8")
    assert "<td>50</td><td>1</td><td>7 s</td><td>12 s</td><td></td><td>0.100 $</td>" in report


def test_the_judge_accepts_a_notions_examples_on_one_card():
    """Three hyperboles on one card aren't a mistake: told for the problems and the comparison alike."""
    for rules in (bench_judge.JUDGE_RULES, bench_judge.COMPARE_RULES):
        assert "Several examples of one same notion asked together" in rules
