"""A multiple-choice card as Anki shows it (its options' script, CHOICE_SCRIPT): clicked where
the card runs scripts, shuffled at each review when the card says so (a card made from now on,
unless its options keep their order; never a note sent before), the card as it was where it
can't keep what was clicked."""

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from app.note_types.choice import CHOICE_CSS, CHOICE_SCRIPT, _choices_html, choice_order  # noqa: E402
from notosaurus_core.models import Card  # noqa: E402

CAPITAL = Card(front="Capitale de l'Australie ?", back="Canberra", choices=["Sydney", "Melbourne", "Perth"])
IN_ORDER = Card(
    front="Comment dit-on « livre » ?", back="book", choices=["notebook", "bookshop", "bookcase"], fixed_order=True
)
TRUE_FALSE = Card(front="Paris est la capitale de la France.", back="Vrai", choices=["Faux"])
REFUSED = "<script>Object.defineProperty(window,'sessionStorage',{get:function(){throw 1}})</script>"  # (a WebView's)


@pytest.fixture
def card(browser):
    """A page showing a card's question or answer, both on one origin (Anki's reviewer
    keeps one page from the question to the answer); `turned`: what the card asked Anki."""
    context = browser.new_context()
    page = context.new_page()
    sides = {}
    context.route("http://card.test/**", lambda r: r.fulfill(content_type="text/html", body=sides[r.request.url]))

    def show(c, answer: bool, script: bool = True, storage: bool = True, before: bool = False):
        """`before`: a note sent before the options were shuffled (its list without the mark)."""
        options = _choices_html(c, reveal=answer)
        if before:
            options = options.replace(' data-order="shuffle"', "")
        body = options + (CHOICE_SCRIPT if script else "")
        refuse = "" if storage else REFUSED
        url = f"http://card.test/{'answer' if answer else 'question'}"
        sides[url] = f"<html><style>{CHOICE_CSS}</style>{refuse}<body><div>{c.front}</div>{body}</body></html>"
        page.goto(url)
        page.evaluate("window.pycmd = function(c){ window.turned = c; }")
        return page

    yield show
    context.close()


def options(page) -> list[str]:
    return page.locator("li").all_inner_texts()


def test_the_options_shuffled_at_each_review_the_one_clicked_on_the_answer(card):
    seen = {tuple(options(card(CAPITAL, answer=False))) for _ in range(20)}
    assert len(seen) > 1  # (twenty times the same order: one chance in 24^19)
    page = card(CAPITAL, answer=False)
    shown = options(page)
    page.locator("li", has_text="Melbourne").click()
    assert page.evaluate("window.turned") == "ans"  # the card turned over, as by "Show answer"
    page = card(CAPITAL, answer=True)
    assert options(page) == shown
    assert page.locator("li.chosen").all_inner_texts() == ["Melbourne"]
    assert page.locator("li.right").all_inner_texts() == ["Canberra"]


@pytest.mark.parametrize("which", ["kept in order", "sent before"])
def test_options_never_shuffled_clicked_all_the_same(card, which):
    """A card whose options keep their order (fixed_order: read aloud in it), and a note
    sent before (no mark: its order the child knows): the same order at every review, still
    clicked."""
    c, before = (IN_ORDER, False) if which == "kept in order" else (CAPITAL, True)
    fixed = choice_order(c)
    assert {tuple(options(card(c, answer=False, before=before))) for _ in range(10)} == {tuple(fixed)}
    page = card(c, answer=False, before=before)
    page.locator("li").nth(1).click()
    assert page.evaluate("window.turned") == "ans"
    page = card(c, answer=True, before=before)
    assert options(page) == fixed
    assert page.locator("li.chosen").all_inner_texts() == [fixed[1]]


def test_true_or_false_in_its_order_clicked(card):
    page = card(TRUE_FALSE, answer=False)
    assert options(page) == ["Faux", "Vrai"]
    page.locator("li", has_text="Vrai").click()
    page = card(TRUE_FALSE, answer=True)
    assert page.locator("li.chosen.right").all_inner_texts() == ["Vrai"]


@pytest.mark.parametrize("script, storage", [(False, True), (True, False)], ids=["no script", "no storage"])
def test_the_card_as_it_was_where_nothing_can_be_kept(card, script, storage):
    """No script (AnkiWeb), or the storage refused: the options in their fixed order, read,
    not clicked; the answer in that order, nothing marked as chosen."""
    fixed = choice_order(CAPITAL)
    page = card(CAPITAL, answer=False, script=script, storage=storage)
    assert options(page) == fixed
    assert page.locator("ol.notosaurus-clickable").count() == 0
    page = card(CAPITAL, answer=True, script=script, storage=storage)
    assert options(page) == fixed
    assert page.locator("li.chosen").count() == 0
