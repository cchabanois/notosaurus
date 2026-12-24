"""tools/bench.py --local: the lessons made by this checkout, not by the relay (the demo AI
here: no key, no cost)."""

import json
import os
import sys

import pytest
from helpers import plain_image

from notosaurus_core import llm
from notosaurus_core.models import AiCall
from tools import bench, bench_judge


@pytest.fixture
def lessons(tmp_path, monkeypatch, client):
    """Two lessons and an app whose AI is the demo; the relay never asked. (`client`: the
    environment and the sounds main() changes, put back after the test.)"""
    saved = {"deck": "Espagnol", "prompt": "", "cards": [], "created_at": "2026-01-01", "updated_at": "2026-01-01"}
    for name in ("pc-1-espagnol-famille", "pc-2-espagnol-famille"):
        folder = tmp_path / "bench" / "lessons" / name
        folder.mkdir(parents=True)
        (folder / "lesson.json").write_text(json.dumps(saved))
        (folder / "expect.json").write_text(json.dumps({"contains": ["la madre"]}))
        (folder / "page-1.jpg").write_bytes(plain_image(60, 80))
    monkeypatch.setattr(bench, "relay", lambda: pytest.fail("the relay asked"))
    return tmp_path / "bench"


def run(monkeypatch, folder, *options) -> tuple[int, dict]:
    argv = ["bench.py", "--bench", str(folder), "--app", str(folder), "--jobs", "1", "--local", *options]
    monkeypatch.setattr(sys, "argv", argv)
    code = bench.main()
    kept = max((folder / "runs").glob("2*/run.json"))
    return code, json.loads(kept.read_text())


def test_the_lessons_made_here_and_checked(lessons, monkeypatch, capsys):
    code, kept = run(monkeypatch, lessons)
    assert code == 0, capsys.readouterr().out
    assert kept["ai"].startswith("fake") and len(kept["lessons"]) == 2
    for lesson in kept["lessons"].values():
        assert lesson["voice"].startswith("es-ES") and [True, "contains 'la madre'"] in lesson["checks"]


def test_no_lesson_started_past_the_budget(lessons, monkeypatch, capsys):
    """The first lesson's cost reaches the budget: the second isn't made; a failed one's counts too."""
    asked = []

    async def paid(s, images, prompt, options):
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

    async def made(s, images, prompt, options):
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
        (answers.parent / "run.json").write_text(json.dumps({"prompt": prompt, "lessons": {}}))
        cards = [{"front": front, "back": "antes"}]
        (answers / "pc-1-espagnol-famille.json").write_text(json.dumps({"deck": {"deck": "x", "cards": cards}}))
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
    report = max((lessons / "runs").glob("2*/report.html")).read_text()
    assert "data:image/jpeg" in report and "avant" in report and "la madre" in report
    assert "<b>non" not in report and "&lt;b&gt;non" in report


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
    (folder / "expect.json").write_text(json.dumps({"excludes": ["la madre", "witch"]}))
    code, kept = run(monkeypatch, lessons, "--only", "pc-1,nothing")
    (lesson,) = kept["lessons"].values()
    assert code == 1 and [False, "doesn't contain 'la madre'"] in lesson["checks"]
    assert [True, "doesn't contain 'witch'"] in lesson["checks"]


def test_texts_with_gaps_are_silent_as_usual(lessons, monkeypatch, capsys):
    """A lesson with a voice, its texts with gaps not read aloud: no failure for it."""
    folder = lessons / "lessons" / "pc-1-espagnol-famille"
    saved = json.loads((folder / "lesson.json").read_text())
    saved |= {"prompt": "Texte à trous sur la Révolution", "voice": "es-ES-ElviraNeural"}
    (folder / "lesson.json").write_text(json.dumps(saved))
    _, kept = run(monkeypatch, lessons, "--only", "pc-1")
    (lesson,) = kept["lessons"].values()
    assert any("cloze" in what for _, what in lesson["checks"]) and lesson["voice"]
    assert [True, "sound on every card"] in lesson["checks"]


def test_a_long_answer_is_not_typed_in_a_lesson_of_typed_ones(lessons, monkeypatch, capsys):
    """The app has short answers typed and long ones said: neither note type fails the check."""
    name = "pc-1-espagnol-famille"
    answers = lessons / "runs" / "1999-01-01" / "answers"
    answers.mkdir(parents=True)
    cards = [{"front": "je", "back": "je prenais"}, {"front": "règle", "back": "le radical de la première personne"}]
    made = {"deck": {"deck": "x", "cards": cards}, "typing": True}
    (answers / f"{name}.json").write_text(json.dumps(made))
    _, kept = run(monkeypatch, lessons, "--only", name, "--reuse", str(answers.parent), "--prompt", "auto")
    checks = [(ok, what) for ok, what in kept["lessons"][name]["checks"] if what.startswith("note type ")]
    assert len(checks) == 2 and all(ok for ok, _ in checks), checks
