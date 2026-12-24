"""tools/bench.py --local: the lessons made by this checkout, not by the relay (the demo AI
here: no key, no cost)."""

import json
import sys

import pytest
from helpers import plain_image

from notosaurus_core import llm
from notosaurus_core.models import AiCall
from tools import bench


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
    (kept,) = (folder / "runs").glob("*/run.json")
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


def test_a_cost_the_service_does_not_say():
    call = {"at": "", "kind": "extract", "provider": "x", "model": "y", "input_tokens": 1, "output_tokens": 1}
    assert bench.cost([AiCall(**call, cost=0.2, exact=True), AiCall(**call, cost=None, exact=False)]) == 0.2
