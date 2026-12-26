"""The lessons bench's report opened as a file, alone: its formulas are drawn as on Anki's cards."""

import importlib
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")

TOOLS = Path(__file__).resolve().parents[2] / "tools"

DRAWN = """() => MathJax.startup.promise.then(() => MathJax.typesetPromise())
  .then(() => document.fonts.ready).then(() => ({
  formulas: document.querySelectorAll('td mjx-container').length,
  errors: document.querySelectorAll('mjx-merror, [data-mjx-error]').length,
  text: document.querySelector('table').innerText,
  font: [...document.fonts].some((f) => f.family.startsWith('MJX') && f.status === 'loaded'),
}))"""


@pytest.fixture
def report(monkeypatch):
    monkeypatch.syspath_prepend(str(TOOLS))
    return importlib.import_module("bench_report")


def _section(report, back: str) -> str:
    card = {"front": "Diazote", "back": back, "explanation": "Deux atomes : \\(\\ce{N2}\\)"}
    return report.lesson("chimie", [], {"checks": []}, [card], None)


def test_the_reports_formulas_are_drawn_from_the_file_alone(report, browser, tmp_path):
    file = tmp_path / "report.html"
    report.write(file, "Bench", [], [_section(report, "\\(\\ce{N2}\\), puis \\[\\frac{a}{b}\\] à 5 $$ ou 6 $$")])
    context = browser.new_context()
    try:
        page = context.new_page()
        asked, failed = [], []
        page.on("request", lambda r: asked.append(r.url) if not r.url.startswith("data:") else None)
        page.on("pageerror", lambda e: failed.append(str(e)))
        page.goto(file.as_uri())
        page.wait_for_function("() => window.MathJax?.startup?.promise", timeout=10_000)
        drawn = page.evaluate(DRAWN)
    finally:
        context.close()
    assert (drawn["formulas"], drawn["errors"], drawn["font"], failed) == (3, 0, True, []), drawn
    assert "\\ce" not in drawn["text"] and "5 $$ ou 6 $$" in drawn["text"]
    assert asked == [file.as_uri()]  # nothing fetched: MathJax and its fonts are in the file


def test_a_report_without_formulas_carries_no_mathjax(report, tmp_path):
    file = tmp_path / "report.html"
    report.write(file, "Bench", [], [report.lesson("x", [], {"checks": []}, [{"front": "a", "back": "b"}], None)])
    assert "<script" not in file.read_text("utf-8")
