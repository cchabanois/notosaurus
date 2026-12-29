"""Step 3, the cards: made, edited and saved, formulas, made again, corrected and explained by
the AI, reported."""

import asyncio
import json
import os
import re
import threading

import pytest
from helpers import plain_image

sync_api = pytest.importorskip("playwright.sync_api")

from page.support import (  # noqa: E402
    CLOZE_PROMPT,
    FRONT_PROMPT,
    SAVED,
    eventually,
    field,
    frames,
    generate_free,
    gone,
    lesson,
    lessons,
    open_card,
    open_prompt,
    settled,
    still,
)


def test_generate_then_edit_saves_by_itself(page):
    generate_free(page, FRONT_PROMPT)
    assert page.locator(".flash").count() == 6
    (summary,) = lessons(page)
    assert lesson(page, summary["id"])["prompt"] == FRONT_PROMPT  # kept with the lesson…
    assert not [p for p in page.request.get("/api/prompts").json() if not p["builtin"]]  # …not saved as a prompt

    field(page.locator(".flash").first, "back").fill("la mamá")
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)
    assert lesson(page, summary["id"])["cards"][0]["back"] == "la mamá"


def test_one_empty_card_at_a_time(page):
    """ "＋ Add a card": a new card, full screen, « Que doit demander cette carte ? » (the AI
    writes it) ready to type, with a mouse; again while it is still empty (closed): no second
    one, back to it; once it says something, another one."""
    generate_free(page, FRONT_PROMPT)
    cards = page.locator(".flash")
    n = cards.count()
    add = page.get_by_role("button", name="＋ Ajouter une carte")
    add.click()
    sync_api.expect(cards).to_have_count(n + 1)
    asked = cards.last.get_by_role("textbox", name="Que doit demander cette carte ?")
    sync_api.expect(asked).to_be_focused()
    page.keyboard.press("Escape")  # closed, still empty
    sync_api.expect(page.locator(".flash.editing")).to_have_count(0)
    add.click()
    sync_api.expect(cards).to_have_count(n + 1)  # still the empty one
    sync_api.expect(asked).to_be_focused()
    cards.last.locator("textarea.front").fill("el tío")
    page.keyboard.press("Escape")
    add.click()
    sync_api.expect(cards).to_have_count(n + 2)
    sync_api.expect(cards.last.get_by_role("textbox", name="Que doit demander cette carte ?")).to_be_focused()


@pytest.mark.parametrize("page", [{"has_touch": True}], indirect=True, ids=["touch"])
def test_a_card_added_on_a_touch_screen_opens_no_keyboard(page):
    """On a touch screen, a card added (＋, at the end or in the card open) opens with nothing
    focused: no keyboard over it, « Que doit demander cette carte ? » and its 🎙️ often simpler.
    Touched, a field is typed in."""
    generate_free(page, FRONT_PROMPT)
    cards = page.locator(".flash")
    page.get_by_role("button", name="＋ Ajouter une carte").tap()
    added = cards.last
    sync_api.expect(added).to_have_class(re.compile(r"\bediting\b"))
    asked = added.get_by_role("textbox", name="Que doit demander cette carte ?")
    sync_api.expect(asked).to_be_visible()
    frames(page)  # its focus would come a frame later (editCard)
    assert page.evaluate("document.activeElement.matches('textarea, input')") is False
    asked.tap()
    sync_api.expect(asked).to_be_focused()

    added.get_by_role("button", name="Ajouter une carte après celle-ci").tap()
    sync_api.expect(page.locator(".flash.editing")).to_have_count(1)
    frames(page)
    assert page.evaluate("document.activeElement.matches('textarea, input')") is False


def test_a_touched_text_is_focused_however_late_its_field_shows(page):
    """A text touched: its field shown (Alpine, at the next frame), then focused. The frames
    late (a busy phone): the field focused all the same, not before it is shown."""
    generate_free(page, FRONT_PROMPT)
    card = page.locator(".flash").first
    page.evaluate(
        """() => { const frame = window.requestAnimationFrame.bind(window);
          window.requestAnimationFrame = (f) => setTimeout(() => frame(f), 150); }"""
    )
    for name in ("back", "info"):
        field(card, name)


def test_long_back_and_info_seen_whole(page):
    """A long answer or note grows its field, as the front: nothing cut on a phone."""
    page.set_viewport_size({"width": 360, "height": 780})
    generate_free(page, FRONT_PROMPT)
    card = page.locator(".flash").first
    long = "une réponse longue, avec une précision qui ne tient pas sur une seule ligne d'un téléphone"
    for name in ("back", "info"):  # the info empty: touched by its placeholder
        box = field(card, name)
        one_line = box.bounding_box()["height"]
        box.fill(long)
        assert box.bounding_box()["height"] > 1.5 * one_line, name  # several lines
        assert box.evaluate("el => el.scrollHeight <= el.clientHeight + 1"), name  # all of it shown
        box.press("Enter")  # one line of text in Anki: Enter adds no line break
        assert box.input_value() == long


def test_no_voice_said_when_no_card_is_read(page):
    """The voice comes with the cards only when one is read: a text with gaps has no sound
    (its back is only an extra), so no voice is said for it."""
    voice = page.locator(".export-options p", has_text="Voix")
    generate_free(page, FRONT_PROMPT)
    sync_api.expect(voice).to_be_visible()
    generate_free(page, CLOZE_PROMPT)
    sync_api.expect(voice).to_be_hidden()


def test_a_card_shown_as_anki_shows_it_until_edited(page):
    """Not edited, a card is as Anki shows it: its formulas drawn, no fields. A touch on one of
    its texts edits it, full screen ("Carte 1 sur …"), the cursor there, the preview under it
    as it's typed; done (its ✕, Escape or Android's back), as Anki shows it again in the list,
    saved."""
    generate_free(page, FRONT_PROMPT)
    cards = page.locator(".flash")
    card, other = cards.nth(0), cards.nth(1)
    back = card.locator("textarea.back")
    sync_api.expect(back).to_be_hidden()
    sync_api.expect(card.locator("textarea")).to_have_count(card.locator("textarea").count())
    assert not [t for t in card.locator("textarea").all() if t.is_visible()]  # no field
    field(card, "back").fill(r"\(x^2\)")
    sync_api.expect(card.locator(".card-sheet-head")).to_contain_text("Carte 1 / ")
    box, view = card.bounding_box(), page.viewport_size
    assert box and view and (box["x"], box["y"], box["width"], box["height"]) == (0, 0, view["width"], view["height"])
    sync_api.expect(card.locator("textarea.front")).to_be_hidden()  # only the one touched
    sync_api.expect(card.locator(".math-preview.back:not(.shown) mjx-container")).to_be_visible()  # under it
    card.get_by_role("button", name="Terminé").click()  # its ✕
    shown = card.locator(".math-preview.back.shown")
    sync_api.expect(back).to_be_hidden()
    sync_api.expect(shown.locator("mjx-container")).to_be_visible()
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)

    shown.click()  # touched in the list: the card open, as Anki shows it (no keyboard)
    sync_api.expect(card).to_have_class(re.compile(r"\bediting\b"))
    sync_api.expect(back).to_be_hidden()
    shown.click()  # the formula touched there: edited
    sync_api.expect(back).to_be_focused()
    sync_api.expect(back).to_have_value(r"\(x^2\)")
    page.keyboard.press("Escape")
    sync_api.expect(page.locator(".flash.editing")).to_have_count(0)
    field(other, "front")  # the list back: another card edited
    assert page.evaluate("window.notosaurusBack()")  # Android's back: done with it
    sync_api.expect(page.locator(".flash.editing")).to_have_count(0)

    # ‹ ›: the previous or the next card, this one done with
    field(card, "back")
    sync_api.expect(card.get_by_role("button", name="Carte précédente")).to_be_disabled()  # the first
    card.get_by_role("button", name="Carte suivante").click()
    sync_api.expect(other).to_have_class(re.compile(r"\bediting\b"))
    sync_api.expect(other.locator(".card-sheet-head")).to_contain_text("Carte 2 / ")
    sync_api.expect(card).not_to_have_class(re.compile(r"\bediting\b"))
    other.get_by_role("button", name="Carte précédente").click()
    sync_api.expect(card).to_have_class(re.compile(r"\bediting\b"))
    page.keyboard.press("Escape")
    sync_api.expect(page.locator(".flash.editing")).to_have_count(0)

    # ✨ asks the AI: the card edited (its correction undoable meanwhile), its texts still drawn;
    # one touched shows its LaTeX, the others drawn
    open_card(card)
    sync_api.expect(card).to_have_class(re.compile(r"\bediting\b"))
    sync_api.expect(shown.locator("mjx-container")).to_be_visible()
    sync_api.expect(back).to_be_hidden()
    shown.click()
    sync_api.expect(back).to_be_focused()
    sync_api.expect(card.locator("textarea.front")).to_be_hidden()


# Whether a drawn formula holds a command MathJax doesn't know: written in red, as in Anki
UNKNOWN_IN_RED = "e => [...e.querySelectorAll('*')].some((n) => getComputedStyle(n).color === 'rgb(255, 0, 0)')"


def test_a_formula_previewed_as_anki_shows_it(page):
    """The preview draws as Anki's MathJax does: what Anki draws (chemistry, its units, an
    arc), drawn; what it doesn't know (\\R, Anki has only \\mathbb{R}), in red as there."""
    generate_free(page, FRONT_PROMPT)
    card = page.locator(".flash").first
    back = field(card, "back")
    preview = card.locator(".math-preview.back:not(.shown)")  # under the field, as it's typed
    for formula, unknown in [
        (r"\(\ce{2H2 + O2 -> 2H2O}\)", False),
        (r"\(R = 220\,\ohm\) et l'arc \(\overparen{AB}\)", False),
        (r"\(x \in \R\)", True),
    ]:
        back.fill(formula)
        sync_api.expect(preview.locator("mjx-container").first).to_be_visible()
        assert preview.evaluate(UNKNOWN_IN_RED) is unknown, formula


def test_a_formula_adds_no_link_nor_style_to_the_page(page):
    """A card's formula (from the AI, an imported lesson) draws no link of its choosing,
    no style of its own: MathJax's html extension (\\href, \\style, \\class, \\cssId) is out."""
    generate_free(page, FRONT_PROMPT)
    card = page.locator(".flash").first
    field(card, "back").fill(
        r"\(\href{javascript:alert(1)}{x} + \style{position:fixed;inset:0}{y} + \class{flash}{z} + \cssId{taken}{w}\)"
    )
    sync_api.expect(card.locator(".math-preview.back:not(.shown) mjx-container").first).to_be_visible()
    assert page.locator('a[href^="javascript:"]').count() == 0
    assert page.locator("mjx-container .flash, #taken").count() == 0
    fixed = "() => [...document.querySelectorAll('mjx-container *')].some((n) => n.style.position === 'fixed')"
    assert page.evaluate(fixed) is False


def test_a_formula_loads_no_link_nor_writes_css_of_its_own(page):
    """A formula can't load the html extension back (\\require{html}: a link then, for the
    whole page), nor write CSS of its own through the commands that copy it into the page
    (\\bbox, \\fcolorbox, \\mmlToken, \\unicode): nothing drawn outside its preview, a box's
    border still drawn."""
    generate_free(page, FRONT_PROMPT)
    card = page.locator(".flash").first
    preview = card.locator(".math-preview.back:not(.shown)")
    field(card, "back").fill(
        r"\(\require{html}\href{https://example.com}{x}\) \(\bbox[border:2px solid blue;position:fixed;inset:0]{a}"
        r" + \fcolorbox{red;position:fixed;inset:0}{blue}{b} + \unicode[x;position:fixed;inset:0]{66}"
        r" + \mmlToken{mi}[style='position:fixed;inset:0' href='https://example.com' class='flash' id='taken']{c}\)"
    )
    sync_api.expect(preview.locator("mjx-container").nth(1)).to_be_visible()
    assert page.locator("mjx-container [href], mjx-container .flash, #taken").count() == 0
    # every element a formula drew within its preview, none placed against the page
    outside = """(p) => {
      const box = p.getBoundingClientRect();
      return [...p.querySelectorAll('mjx-container *')].filter((n) => {
        const r = n.getBoundingClientRect();
        return getComputedStyle(n).position === 'fixed' || r.width > box.width + 1 || r.height > box.height + 1;
      }).length;
    }"""
    assert preview.evaluate(outside) == 0
    bordered = "(p) => [...p.querySelectorAll('mjx-container *')].some((n) => n.style.borderStyle === 'solid')"
    assert preview.evaluate(bordered)  # the box's border kept


def test_formulas_drawn_in_the_helps_and_the_doubt(page):
    """A help's formulas drawn as the back's (its text a click away), the doubt's too."""
    generate_free(page, FRONT_PROMPT)
    page.evaluate(
        r"""Object.assign(document.querySelector('[x-data]')._x_dataStack[0].cards[0], {
            explanation: String.raw`Pour tout \(x\) de \(\mathbb{R}\)`,
            doubt: { reason: String.raw`La limite est \(+\infty\)`, front: "f", back: String.raw`\(-\infty\)` },
        })"""
    )
    card = open_card(page.locator(".flash").first)  # the helps in the card open
    help_shown = card.locator(".card-help .math-preview.shown:visible")
    sync_api.expect(help_shown.locator("mjx-container")).to_have_count(2)
    sync_api.expect(card.locator("textarea.explanation")).to_be_hidden()
    help_shown.click()
    sync_api.expect(card.locator("textarea.explanation")).to_be_focused()
    sync_api.expect(card.locator(".card-doubt mjx-container")).to_have_count(2)  # the reason's, the corrected back's


def test_formulas_drawn_in_the_info_and_the_fun_fact(page):
    """TYP-02: the info's formulas, the "did you know"'s too, drawn as the helps' (their text a
    click away), never their LaTeX shown as it is."""
    generate_free(page, FRONT_PROMPT)
    page.evaluate(
        r"""Object.assign(document.querySelector('[x-data]')._x_dataStack[0].cards[0], {
            info: String.raw`Exemple : si \(\frac{BC}{BD} = \frac{BE}{BA}\)`,
            fun_fact: String.raw`Il vaut \(\pi\) environ`,
        })"""
    )
    card = open_card(page.locator(".flash").first)  # the info in the card open
    info = card.locator(".meta .math-preview.shown:visible")
    sync_api.expect(info.locator("mjx-container")).to_have_count(1)
    sync_api.expect(card.locator("textarea.info")).to_be_hidden()
    sync_api.expect(card.locator(".fun-fact .math-preview.shown:visible mjx-container")).to_have_count(1)
    if shots := os.environ.get("NOTOSAURUS_SHOTS"):  # to look at it: a folder for the screenshot
        card.screenshot(path=f"{shots}/info-formula.png")
    info.click()
    sync_api.expect(card.locator("textarea.info")).to_be_focused()
    sync_api.expect(card.locator("textarea.info")).to_have_value(r"Exemple : si \(\frac{BC}{BD} = \frac{BE}{BA}\)")


def test_generate_again_in_place_then_undo(page):
    generate_free(page, FRONT_PROMPT)
    (first,) = lessons(page)
    open_prompt(page)
    page.locator("textarea[x-ref=promptText]").fill(CLOZE_PROMPT)
    page.get_by_role("button", name="✨ Régénérer").click()
    sync_api.expect(page.locator(".math-preview .gap").first).to_be_visible()  # the gaps, numbered

    (again,) = lessons(page)  # the same lesson, its cards replaced
    assert again["id"] == first["id"]
    assert all("{{c" in c["front"] for c in lesson(page, first["id"])["cards"])
    assert page.locator(".math-preview .gap sup").first.inner_text() == "1"

    page.get_by_role("button", name="↩ Annuler").click()
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)
    undone = lesson(page, first["id"])
    assert undone["cards"][0]["front"] == "la mère" and undone["prompt"] == FRONT_PROMPT


def test_while_waiting_what_the_ai_is_at(page, monkeypatch):
    """The waiting card says what the AI is at: slow to answer, asked again elsewhere
    (another route or model); then the cards counted as they come."""
    import asyncio

    from notosaurus_core import llm
    from notosaurus_core.providers import demo

    real, go_on = demo._demo, threading.Event()

    async def busy(s, answer, on_card):
        llm.tell({"step": "slow"})
        await asyncio.sleep(0.5)
        llm.tell({"step": "fallback"})
        await asyncio.to_thread(go_on.wait, 30)
        return await real(s, answer, on_card)

    monkeypatch.setattr(demo, "_demo", busy)
    page.goto("/")
    page.get_by_role("radio", name="✏️ Libre").click()
    page.locator("textarea[x-ref=promptText]").fill("Vocabulaire")
    page.get_by_role("button", name="✨ Générer à partir de la consigne seule").click()
    waiting = page.locator(".loading-card")
    sync_api.expect(waiting).to_contain_text("L'IA met plus de temps que d'habitude à répondre")
    sync_api.expect(waiting).to_contain_text("L'IA ne répond pas : nouvel essai par un autre chemin")
    go_on.set()
    page.locator(".flash").first.wait_for()


def test_fun_facts_as_the_settings_say(page):
    """No switch under the prompt: the fun facts come as the settings say (on at first)."""
    page.goto("/")
    sync_api.expect(page.locator(".switch.fun-facts")).to_have_count(0)
    generate_free(page, FRONT_PROMPT)
    fact = field(page.locator(".flash", has=page.locator(".fun-fact:not([style*='display: none'])")).first, "fun_fact")
    assert fact.input_value().startswith("Le savais-tu")
    assert (
        page.evaluate("Alpine.$data(document.querySelector('[x-data]')).cards.filter((c) => c.fun_fact).length") == 1
    )  # the others have none
    # A long one is seen whole, on several lines
    one_line = fact.bounding_box()["height"]
    fact.fill("Le savais-tu ? " + "Ce mot vient du latin et se retrouve dans beaucoup de langues. " * 3)
    assert fact.bounding_box()["height"] > 1.5 * one_line
    assert fact.evaluate("el => el.scrollHeight <= el.clientHeight + 1")


def test_cancel_while_the_cards_are_being_made(page):
    """ "Cancel" in the waiting card: the server is asked to stop this generation, the
    page comes back as it was, no error, no lesson."""
    held, cancelled = [], []

    def cancel_asked(route):
        cancelled.append(route.request.url)
        route.fulfill(json={"cancelled": True})

    page.route("**/api/extract", lambda route: held.append(route))  # the AI still writing
    page.route("**/api/generations/*/cancel", cancel_asked)
    page.goto("/")
    page.get_by_role("radio", name="✏️ Libre").click()
    page.locator("textarea[x-ref=promptText]").fill(FRONT_PROMPT)
    page.get_by_role("button", name="✨ Générer à partir de la consigne seule").click()
    cancel = page.locator(".loading-card .btn")
    sync_api.expect(cancel).to_have_text("Annuler")
    cancel.click()
    sync_api.expect(cancel).to_have_text("Annulation…")
    (route,) = held
    job = re.search(r'name="job"\r\n\r\n(\w+)', route.request.post_data).group(1)
    eventually(page, lambda: cancelled, "the server asked to stop")  # after the button says so
    assert cancelled == [f"{page.url.rstrip('/')}/api/generations/{job}/cancel"]
    lines = '{"card": {"front": "a", "back": "b"}}\n{"cancelled": true}\n'
    route.fulfill(content_type="application/x-ndjson", body=lines)
    sync_api.expect(page.locator(".loading-card")).to_be_hidden()
    sync_api.expect(page.locator(".flash")).to_have_count(0)
    sync_api.expect(page.locator(".error")).to_be_hidden()
    assert page.locator("textarea[x-ref=promptText]").input_value() == FRONT_PROMPT


def test_cancel_while_the_lesson_is_corrected(page):
    """ "Cancel" in the waiting card while the AI corrects the lesson: the server asked to
    stop this correction (its job), the cards as they were, the instruction kept, no error."""
    generate_free(page, FRONT_PROMPT)
    before = [c.input_value() for c in page.locator(".flash textarea").all()]
    held, cancelled = [], []

    def cancel_asked(route):
        cancelled.append(route.request.url)
        route.fulfill(json={"cancelled": True})

    page.route("**/api/lessons/*/revise*", lambda route: held.append(route))  # the AI still correcting
    page.route("**/api/generations/*/cancel", cancel_asked)
    field = page.locator(".revise textarea")
    field.fill("supprime la dernière carte")
    page.locator(".revise .btn.primary").click()
    cancel = page.locator(".loading-card .btn")
    sync_api.expect(cancel).to_have_text("Annuler")
    cancel.click()
    sync_api.expect(cancel).to_have_text("Annulation…")
    (route,) = held
    job = re.search(r"[?&]job=(\w+)", route.request.url).group(1)
    eventually(page, lambda: cancelled, "the server asked to stop")  # after the button says so
    assert cancelled == [f"{page.url.split('#')[0].rstrip('/')}/api/generations/{job}/cancel"]
    route.fulfill(content_type="application/x-ndjson", body='{"cancelled": true}\n')
    sync_api.expect(page.locator(".loading-card")).to_be_hidden()
    sync_api.expect(page.locator(".error")).to_be_hidden()
    assert [c.input_value() for c in page.locator(".flash textarea").all()] == before
    assert field.input_value() == "supprime la dernière carte"


def test_cancel_while_a_card_is_corrected(page):
    """The card's "Cancel" while the AI corrects it: this correction dropped at once, its
    field closed, the server asked to stop it (its job); an answer coming anyway changes
    nothing: the card as it was, no error."""
    generate_free(page, FRONT_PROMPT)
    first = page.locator(".flash").first
    back = first.locator("textarea").nth(1)
    before = back.input_value()
    held, cancelled = [], []

    def cancel_asked(route):
        cancelled.append(route.request.url)
        route.fulfill(json={"cancelled": True})

    page.route("**/api/lessons/*/fix-card*", lambda route: held.append(route))
    page.route("**/api/generations/*/cancel", cancel_asked)
    open_card(first)
    field = first.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")
    field.fill("la mamá")
    field.press("Enter")
    cancel = first.locator(".card-fix .btn.soft")
    sync_api.expect(cancel).to_be_enabled()  # while the AI writes too
    cancel.click()
    sync_api.expect(field).to_have_value("")  # dropped at once, the field empty again
    sync_api.expect(cancel).to_be_hidden()
    (route,) = held
    job = re.search(r"[?&]job=(\w+)", route.request.url).group(1)
    eventually(page, lambda: cancelled, "the server asked to stop")  # after the button says so
    assert cancelled == [f"{page.url.split('#')[0].rstrip('/')}/api/generations/{job}/cancel"]
    card = {"front": "la mère", "back": "la mamá"}
    route.fulfill(json={"card": card, "summary": "Corrigée."})  # done just before it was stopped
    settled(page)  # its answer read
    assert back.input_value() == before
    sync_api.expect(first.locator(".card-fixed")).to_be_hidden()
    sync_api.expect(page.locator(".error")).to_be_hidden()


def test_cancel_while_a_card_correction_is_dictated(page):
    """The card's ✕ while its correction is being dictated: not taken for a tap elsewhere
    (which would only stop listening and write it): the microphone stopped, what it heard
    dropped, the card closed, no error."""
    page.route("**/api/config", lambda route: route.fulfill(json={**route.fetch().json(), "dictation": True}))
    page.route("**/api/dictation/start", lambda route: route.fulfill(json={"listening": True, "live": True}))
    page.route("**/api/dictation/heard", lambda route: route.fulfill(json={"text": "la réponse est"}))
    stopped = []
    page.route(
        "**/api/dictation/stop", lambda route: (stopped.append(1), route.fulfill(json={"text": "la réponse est"}))
    )
    generate_free(page, FRONT_PROMPT)
    first = page.locator(".flash").first
    back = first.locator("textarea").nth(1)
    before = back.input_value()
    open_card(first)
    field = first.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")
    first.locator(".card-fix button.mic").click()
    sync_api.expect(field).to_have_value("la réponse est")  # heard as it comes
    first.get_by_role("button", name="Terminé").click()
    sync_api.expect(field).to_be_hidden()
    sync_api.expect(page.locator(".card-fix")).to_have_count(0)
    settled(page)  # the stop answered, its answer read
    assert stopped == [1] and back.input_value() == before
    sync_api.expect(page.locator(".error")).to_be_hidden()


def test_multiple_choice_wrong_answers_shown_in_the_list(page):
    """In the list, under the right answer, smaller than it; nothing to add or remove one there."""
    generate_free(page, "QCM sur la Révolution")
    first = page.locator(".flash").first
    wrong = first.locator(".choice .math-preview.shown")
    sync_api.expect(wrong).to_have_text(["1715", "1799", "1804"])
    back = first.locator(".math-preview.back.shown")
    for n in range(3):
        sync_api.expect(wrong.nth(n)).to_be_visible()
        assert wrong.nth(n).bounding_box()["y"] > back.bounding_box()["y"]
    size = "e => parseFloat(getComputedStyle(e).fontSize)"
    assert wrong.first.evaluate(size) < back.evaluate(size)
    sync_api.expect(first.get_by_role("button", name="+ mauvaise réponse")).to_be_hidden()
    sync_api.expect(first.get_by_role("button", name="Retirer cette réponse").first).to_be_hidden()
    open_card(first)
    sync_api.expect(first.get_by_role("button", name="+ mauvaise réponse")).to_be_visible()


def test_multiple_choice_wrong_answers_edited(page):
    generate_free(page, "QCM sur la Révolution")
    first = page.locator(".flash").first
    field(first, "back")  # edited: its wrong answers can be added and removed
    sync_api.expect(first.locator(".choice textarea")).to_have_count(3)
    assert first.locator("textarea.back").get_attribute("placeholder") == "Bonne réponse"
    first.get_by_role("button", name="+ mauvaise réponse").click()
    first.locator(".choice textarea").nth(3).fill("1830")
    first.get_by_role("button", name="Retirer cette réponse").first.click()  # 1715 goes
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)
    (summary,) = lessons(page)
    assert lesson(page, summary["id"])["cards"][0]["choices"] == ["1799", "1804", "1830"]


def test_a_card_explained_then_its_follow_ups(page):
    generate_free(page, "QCM sur la Révolution")
    card = open_card(page.locator(".flash").first)
    card.get_by_role("button", name="Expliquer cette carte").click()
    bubble = card.locator(".explain")
    sync_api.expect(bubble).to_contain_text("(démo, explain) En quelle année")
    assert bubble.bounding_box()["width"] > 0.8 * card.bounding_box()["width"]  # under the card, not beside it
    # Only the follow-ups the AI offered (the demo: an example, a way to remember, and why: a QCM)
    sync_api.expect(bubble.locator(".chip")).to_have_text(
        ["Un exemple", "Une astuce pour retenir", "Pourquoi c'est juste ?"]
    )
    bubble.get_by_role("button", name="Pourquoi c'est juste ?").click()
    sync_api.expect(bubble.locator(".explain-block").nth(1)).to_contain_text("Pourquoi : (démo, why)")
    sync_api.expect(bubble.locator(".chip")).to_have_text(["Un exemple", "Une astuce pour retenir"])  # asked: gone

    bubble.get_by_role("button", name="Garder dans « Info »").click()  # on the back in Anki
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)
    (summary,) = lessons(page)
    info = lesson(page, summary["id"])["cards"][0]["info"]
    assert "(démo, explain)" in info and "(démo, why)" in info
    card.get_by_role("button", name="Expliquer cette carte").click()  # again: folded, nothing asked
    sync_api.expect(bubble).to_be_hidden()
    assert [c["kind"] for c in lesson(page, summary["id"])["ai_calls"]].count("explain") == 2


def test_a_card_and_its_explanation_reported_in_the_app(page):
    """The app's page (config "report") reports the AI's content to Notosaurus: exactly what
    the sheet shows; the computer, its own AI, has nothing to report to."""
    generate_free(page, "QCM sur la Révolution")
    sync_api.expect(page.get_by_role("button", name="Signaler").first).to_be_hidden()

    sent = []
    page.route("**/api/config", lambda route: route.fulfill(json={**route.fetch().json(), "report": True}))

    def report(route):
        sent.append(route.request.post_data_json)
        route.fulfill(json={"received": True})

    page.route("**/api/lessons/*/report", report)
    generate_free(page, "QCM sur la Révolution")
    card = open_card(page.locator(".flash").first)
    card.get_by_role("button", name="Plus d'actions").click()
    card.get_by_role("button", name="Signaler").click()
    sheet = page.get_by_role("dialog", name="Signaler un contenu")
    send = sheet.get_by_role("button", name="Envoyer")
    sync_api.expect(send).to_be_disabled()  # a reason first
    sheet.get_by_label("Faux").check()
    sheet.locator("textarea").fill("La date est fausse")
    preview = sheet.locator(".report-preview").inner_text()
    send.click()
    sync_api.expect(sheet).to_contain_text("Merci")
    assert sent == [
        {"kind": "card", "reason": "wrong", "comment": "La date est fausse", "content": preview, "picture": ""}
    ]
    assert preview.startswith("Front: ") and "En quelle année" in preview

    sheet.get_by_role("button", name="Fermer").last.click()
    card.get_by_role("button", name="Expliquer cette carte").click()
    sync_api.expect(card.locator(".explain")).to_contain_text("(démo, explain)")
    card.get_by_role("button", name="Plus d'actions").click()
    card.get_by_role("button", name="Signaler").click()
    sheet.get_by_label("Choquant ou inapproprié").check()
    # The whole card as seen: its texts and its explanation, shown
    sync_api.expect(sheet.locator(".report-preview")).to_contain_text("explain: (démo, explain)")
    sync_api.expect(sheet.locator(".report-preview")).to_contain_text("En quelle année")
    send.click()
    sync_api.expect(sheet).to_contain_text("Merci")
    assert sent[1]["kind"] == "card" and sent[1]["reason"] == "offensive" and "Front: " in sent[1]["content"]


def test_a_card_reported_with_its_picture_and_dropped(page):
    """A card with a figure reported: the whole card and its figure sent; then the figure
    alone removed, the card kept."""
    sent = []
    page.route("**/api/config", lambda route: route.fulfill(json={**route.fetch().json(), "report": True}))
    page.route(
        "**/api/lessons/*/report",
        lambda route: (sent.append(route.request.post_data_json), route.fulfill(json={"received": True})),
    )
    generate_free(page, "Le triangle rectangle (géométrie)")
    card = open_card(page.locator(".flash").first)
    sync_api.expect(card.locator(".card-picture img:not(.first):visible")).to_be_visible()
    card.get_by_role("button", name="Plus d'actions").click()
    card.get_by_role("button", name="Signaler").click()
    sheet = page.get_by_role("dialog", name="Signaler un contenu")
    sheet.get_by_label("Faux").check()
    sync_api.expect(sheet).to_contain_text("L'image est envoyée aussi")
    sync_api.expect(sheet.locator(".report-preview")).to_contain_text("Picture: ")
    sheet.get_by_role("button", name="Envoyer").click()
    sync_api.expect(sheet).to_contain_text("Merci")
    (report,) = sent
    assert report["picture"].startswith("data:image/svg+xml;base64,") and report["content"].startswith("Front: ")
    sheet.get_by_role("button", name="Retirer l'image").click()
    sync_api.expect(card.locator(".card-picture img:visible")).to_have_count(0)
    sync_api.expect(page.locator(".flash")).to_have_count(3)  # the card kept


def test_an_option_card_is_its_radio_all_over(page):
    """A finger anywhere on a choice's card (TalkBack's explore by touch) is on its radio,
    said with its state, not on its text alone."""
    page.goto("/")
    card = (
        '<label class="option" id="zz"><input type="radio" name="zz" checked>'
        "<strong>Ici</strong><small>Le détail</small></label>"
    )
    page.evaluate("(html) => document.body.insertAdjacentHTML('afterbegin', html)", card)
    for part in ("#zz strong", "#zz small", "#zz"):
        box = page.locator(part).bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        assert page.evaluate("([x, y]) => document.elementFromPoint(x, y).tagName", [x, y]) == "INPUT", part
    sync_api.expect(page.get_by_role("radio", name="Ici Le détail")).to_be_checked()


def test_helps_as_tall_as_their_text_never_dragged(page):
    """The explanation and the mnemonic as tall as their text, its lines kept (Enter a new line,
    a <br> in Anki), with no handle to drag: a scroll on a phone caught it, the field grew."""
    page.set_viewport_size({"width": 360, "height": 780})
    generate_free(page, FRONT_PROMPT)
    for name in ("explanation", "mnemonic"):
        with_it = page.locator(".card-help:not([style*='display: none'])", has=page.locator(f"textarea.{name}"))
        box = field(page.locator(".flash", has=with_it).first, name)
        assert box.evaluate("el => getComputedStyle(el).resize") == "none", name
        one_line = box.bounding_box()["height"]
        box.fill("Une première ligne")
        box.press("End")
        box.press("Enter")
        box.type(
            "puis une seconde, assez longue pour ne pas tenir sur une ligne d'un téléphone, même la carte en grand"
        )
        assert "\n" in box.input_value(), name  # its line break kept
        assert box.bounding_box()["height"] > 2.5 * one_line, name  # several lines
        assert box.evaluate("el => el.scrollHeight <= el.clientHeight + 1"), name  # all of it shown
        page.keyboard.press("Escape")  # the list back, for the next one


def test_helps_as_the_settings_say(page):
    """No switch under the prompt: the helps come as the settings say (on at first)."""
    page.goto("/")
    sync_api.expect(page.locator(".switch.helps")).to_have_count(0)
    generate_free(page, FRONT_PROMPT)
    sync_api.expect(page.locator(".card-help textarea").first).to_have_value("(démo) Pourquoi c'est la réponse.")
    helps = page.evaluate(
        "Alpine.$data(document.querySelector('[x-data]')).cards"
        ".map((c) => [c.explanation, c.mnemonic].filter(Boolean).length)"
    )
    assert sum(helps) == 2  # an explanation, a mnemonic: the others none


def test_a_cards_sub_deck_under_its_info_or_offered(page):
    """A card's info written: its whole line, the sub-deck under it (beside it, the info was
    squeezed into a narrow column, seen 2026-11-22). No sub-deck: "+ sous-paquet", as
    "+ info", not a pill that reads as a sub-deck named so."""
    page.set_viewport_size({"width": 390, "height": 844})
    generate_free(page, FRONT_PROMPT)
    page.evaluate(
        """() => Object.assign(Alpine.$data(document.querySelector('[x-data]')).cards[0], {
            info: 'Une précision assez longue pour tenir sur plusieurs lignes d\\'un téléphone, sans être écrasée.',
            subdeck: 'Fonctions de référence de Seconde et Première' })"""
    )
    card = open_card(page.locator(".flash").first)
    info, tag = card.locator(".meta .math-preview.info"), card.locator(".subdeck-tag")
    sync_api.expect(tag).to_have_text("🗂 Fonctions de référence de Seconde et Première")
    meta = card.locator(".meta").bounding_box()
    assert info.bounding_box()["width"] > 0.9 * meta["width"]  # its whole line
    assert tag.bounding_box()["y"] >= info.bounding_box()["y"] + info.bounding_box()["height"] - 1  # under it

    page.evaluate("() => { Alpine.$data(document.querySelector('[x-data]')).cards[0].subdeck = ''; }")
    sync_api.expect(tag).to_have_text("+ sous-paquet")
    sync_api.expect(tag).to_have_class(re.compile(r"\bempty\b"))


def test_one_card_corrected_by_the_ai(page):
    """The card open, its "✨ Correct with AI" field at the bottom; the demo AI makes its back
    what was asked; the card marked changed, saved, "↩ Undo" puts it back. The others
    untouched. Escape closes the card."""
    generate_free(page, FRONT_PROMPT)
    cards = page.locator(".flash")
    first, second = cards.nth(0), cards.nth(1)
    back = first.locator("textarea").nth(1)
    before, other = back.input_value(), second.locator("textarea").nth(1).input_value()
    open_card(first)
    field = first.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")
    field.focus()
    page.keyboard.press("Escape")
    sync_api.expect(field).to_be_hidden()

    open_card(first)
    field.fill("la mamá")
    field.press("Enter")
    sync_api.expect(back).to_have_value("la mamá")
    sync_api.expect(field).to_have_value("")  # still there, for another one
    sync_api.expect(first.locator(".card-fixed")).to_contain_text("Carte corrigée (démo).")
    sync_api.expect(first.locator(".flash-badge")).to_be_visible()  # marked changed
    assert second.locator("textarea").nth(1).input_value() == other
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)
    (summary,) = lessons(page)
    assert lesson(page, summary["id"])["cards"][0]["back"] == "la mamá"

    first.get_by_role("button", name="↩ Annuler").click()
    sync_api.expect(back).to_have_value(before)
    sync_api.expect(first.locator(".card-fixed")).to_be_hidden()
    eventually(
        page, lambda: lesson(page, summary["id"])["cards"][0]["back"] == before, "the card as it was, saved again"
    )


def _said_with_a_formula(
    page, url, field, said=r"Ajout de l'intégrale \(\int_{1}^{4} f(x)\,\mathrm{d}x\) sur la figure."
):
    """The AI's answer at `url` as it came, its `field` (what it says it did) written `said`:
    by default with a formula, as it writes them: \\( … \\)."""

    def answer(route):
        response = route.fetch()
        kind = response.headers.get("content-type", "")
        if "ndjson" not in kind:
            route.fulfill(json={**response.json(), field: said})
            return
        items = [json.loads(line) for line in response.text().splitlines() if line.strip()]
        for item in items:
            if "result" in item:
                item["result"][field] = said
        route.fulfill(body="".join(json.dumps(item) + "\n" for item in items), content_type=kind)

    page.route(url, answer)


def _drawn(where):
    sync_api.expect(where.locator("mjx-container")).to_be_visible()
    sync_api.expect(where).not_to_contain_text("\\int")  # not its text


def test_what_the_ai_says_it_did_shows_its_formulas(page):
    """What a correction says it did, and an explanation, show their formulas drawn as the
    cards do, not their LaTeX (seen 2026-11-20: "l'intégrale \\(\\int_{1}^{4} …\\)")."""
    generate_free(page, FRONT_PROMPT)
    first = page.locator(".flash").first

    _said_with_a_formula(page, "**/api/lessons/*/fix-card*", "summary")
    open_card(first)
    field = first.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")
    field.fill("la mamá")
    field.press("Enter")
    _drawn(first.locator(".card-fixed"))

    _said_with_a_formula(page, "**/api/lessons/*/explain", "text")
    first.get_by_role("button", name="Expliquer cette carte").click()
    _drawn(first.locator(".explain-block").first)
    first.get_by_role("button", name="Terminé").click()  # the list back

    _said_with_a_formula(page, "**/api/lessons/*/revise*", "summary")
    page.locator(".revise textarea").fill("plus court")
    page.locator(".revise .btn.primary").click()
    _drawn(page.locator(".revision-result"))


def test_a_card_corrected_then_undone_shows_its_figure_again(page):
    """A card's correction that draws its figure again, undone while the card is edited: its
    figure as it was, shown (it was removed as soon as the new one was drawn: the undone card
    showed a broken picture, its description instead, 2026-11-20). Done with the card, the
    one the undone correction drew is removed, the card's kept."""
    generate_free(page, "Le triangle rectangle (géométrie)")
    card = page.locator(".flash").first
    img = card.locator(".card-picture img:not(.first):visible")
    sync_api.expect(img).to_be_visible()
    before = img.get_attribute("src")

    def figure_wrong(route):  # the AI says what is wrong in the figure: drawn again, with another label
        answer = route.fetch().json()
        answer["card"]["figure"] = "Un triangle rectangle, son côté « côté opposé » marqué"
        route.fulfill(json={**answer, "figure_problem": "Le côté opposé n'est pas marqué"})

    page.route("**/api/lessons/*/fix-card*", figure_wrong)
    open_card(card)
    field = card.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")
    field.fill("marque le côté opposé")
    field.press("Enter")
    sync_api.expect(img).not_to_have_attribute("src", before)  # drawn again
    drawn = img.get_attribute("src")
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)

    card.get_by_role("button", name="↩ Annuler").click()
    sync_api.expect(img).to_have_attribute("src", before)
    assert page.request.get(before).ok  # still there (the browser's cache would show it anyway: a reload wouldn't)
    page.wait_for_function("img => img.complete && img.naturalWidth > 0", arg=img.element_handle())  # not broken
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)

    assert page.request.get(drawn).ok  # kept until the card is done with
    card.get_by_role("button", name="Terminé").click()  # its ✕
    eventually(page, lambda: gone(page, drawn), f"{drawn} kept")  # the undone one's: gone
    assert page.request.get(before).ok  # the card's: kept


@pytest.mark.parametrize("page", [{"has_touch": True}], indirect=True, ids=["touch"])
def test_a_card_corrected_on_a_touch_screen_opens_no_keyboard(page):
    """On a touch screen, a card touched in the list opens with its correction's field
    unfocused: no keyboard over the card, the 🎙️ beside it often simpler. Touched, the field is
    typed in."""
    generate_free(page, FRONT_PROMPT)
    first = page.locator(".flash").first
    first.locator(".flash-body").tap(position={"x": 4, "y": 4})
    field = first.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")
    sync_api.expect(field).to_be_visible()
    sync_api.expect(field).not_to_be_focused()
    field.tap()
    sync_api.expect(field).to_be_focused()


def _swipe(target, dx: float, dy: float = 0, *, let_go: bool = True) -> None:
    """One finger drawn across `target` from its middle, by (dx, dy), in a few moves; let go
    (or still down: `let_go` False, then _let_go)."""
    target.evaluate(
        """(el, [dx, dy, letGo]) => {
          const r = el.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
          const at = (f) => new Touch({ identifier: 1, target: el, clientX: x + f * dx, clientY: y + f * dy });
          const send = (type, touch, down) => el.dispatchEvent(new TouchEvent(type,
            { bubbles: true, cancelable: true, touches: down ? [touch] : [], changedTouches: [touch] }));
          send("touchstart", at(0), true);
          for (const f of [0.25, 0.5, 1]) send("touchmove", at(f), true);
          window._swipeEnd = () => send("touchend", at(1), false);
          if (letGo) window._swipeEnd();
        }""",
        [dx, dy, let_go],
    )


def _let_go(page) -> None:
    page.evaluate("window._swipeEnd()")


@pytest.mark.parametrize("page", [{"has_touch": True}], indirect=True, ids=["touch"])
def test_a_card_open_swiped_to_the_next(page):
    """The card open full screen follows a finger swiped sideways, the next one beside it (to
    the left: no background seen between them); let go far enough: the next card, this one done
    with; to the right, the previous one. Not far enough, they come back. From a field too (its
    correction's): a quick stroke selects nothing there. A stroke up or down (a scroll) moves
    nothing."""
    generate_free(page, FRONT_PROMPT)
    cards = page.locator(".flash")
    first, second = cards.nth(0), cards.nth(1)
    first.locator(".flash-body").tap(position={"x": 4, "y": 4})  # opened from the list
    sync_api.expect(first).to_have_class(re.compile(r"\bediting\b"))
    front = first.locator(".front-row")
    moved = "el => el.style.transform"
    _swipe(front, -30, -120, let_go=False)  # a scroll
    assert first.evaluate(moved) == ""
    _let_go(page)
    _swipe(first.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?"), -150)  # from a field
    sync_api.expect(second).to_have_class(re.compile(r"\bediting\b"))
    _swipe(second.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?"), 150)
    sync_api.expect(first).to_have_class(re.compile(r"\bediting\b"))
    _swipe(front, -40, let_go=False)  # followed, the next one beside it…
    assert first.evaluate(moved) == "translateX(-40px)"
    sync_api.expect(second).to_have_class(re.compile(r"\bpeek\b"))
    # …shown as it will be once edited: its correction's field, its empty texts offered
    sync_api.expect(second.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")).to_be_visible()
    sync_api.expect(second.locator(".card-sheet-head")).to_contain_text("Carte 2 / ")
    sync_api.expect(second.locator(".card-deck")).to_be_visible()  # its deck too, not once arrived
    a, b = first.bounding_box(), second.bounding_box()
    assert a and b and b["x"] == pytest.approx(a["x"] + a["width"], abs=1) and b["y"] == a["y"]
    _let_go(page)  # …not far enough: back
    sync_api.expect(first).to_have_attribute("style", re.compile(r"^(?!.*translateX)"))
    sync_api.expect(second).not_to_have_class(re.compile(r"\bpeek\b"))
    sync_api.expect(second.locator(".card-fix")).to_have_count(0)  # not edited: without it again
    sync_api.expect(first).to_have_class(re.compile(r"\bediting\b"))
    _swipe(front, -150)
    sync_api.expect(second).to_have_class(re.compile(r"\bediting\b"))
    sync_api.expect(second).not_to_have_class(re.compile(r"\bpeek\b"))
    sync_api.expect(first).not_to_have_class(re.compile(r"\bediting\b"))
    _swipe(second.locator(".front-row"), 150)
    sync_api.expect(first).to_have_class(re.compile(r"\bediting\b"))
    _swipe(front, 150)  # the first: none before it
    # Let go: the card back in its place, or on to another, once its slide is over (touchCard)
    page.wait_for_function("(card) => !card.style.transition", arg=first.element_handle())
    sync_api.expect(first).to_have_class(re.compile(r"\bediting\b"))


@pytest.mark.parametrize("size", [(390, 844), (844, 390)], ids=["upright", "on-its-side"])
def test_a_card_open_on_a_phone_is_full_screen(page, size):
    """On a phone, upright or on its side (wide, but low), the card open takes the whole screen,
    no ‹ › on either side: the dialog is a computer's, a tablet's."""
    page.set_viewport_size({"width": size[0], "height": size[1]})
    generate_free(page, FRONT_PROMPT)
    card = open_card(page.locator(".flash").first)
    box = card.bounding_box()
    assert box and (box["x"], box["y"], box["width"], box["height"]) == (0, 0, *size)
    sync_api.expect(page.locator(".card-arrows button:visible")).to_have_count(0)


def test_a_card_open_on_a_computer_moved_by_its_arrows_keys_and_touchpad(page):
    """On a computer, the card open a dialog: ‹ › large on either side of it, ← → the previous
    or the next card (not while a field is typed in: its cursor moves), and two fingers sideways
    on a touchpad, one card a gesture (its burst of events, its momentum)."""
    page.set_viewport_size({"width": 1400, "height": 900})
    generate_free(page, FRONT_PROMPT)
    cards = page.locator(".flash")
    first, second, third = cards.nth(0), cards.nth(1), cards.nth(2)
    editing = re.compile(r"\bediting\b")
    open_card(first)
    prev, next_ = page.locator(".card-arrows .prev"), page.locator(".card-arrows .next")
    sync_api.expect(prev).to_be_disabled()  # the first: none before it
    sync_api.expect(prev).to_be_visible()
    sync_api.expect(next_).to_be_visible()  # (shown once the card is: measured after)
    dialog, left, right = first.bounding_box(), prev.bounding_box(), next_.bounding_box()
    assert dialog and left and right
    assert left["x"] + left["width"] <= dialog["x"] and right["x"] >= dialog["x"] + dialog["width"]
    middle = dialog["y"] + dialog["height"] / 2  # at its middle, however short the card
    assert left["y"] + left["height"] / 2 == pytest.approx(middle, abs=2)
    next_.click()
    sync_api.expect(second).to_have_class(editing)
    sync_api.expect(prev).to_be_enabled()
    prev.click()
    sync_api.expect(first).to_have_class(editing)

    page.keyboard.press("ArrowRight")
    sync_api.expect(second).to_have_class(editing)
    page.keyboard.press("ArrowLeft")
    sync_api.expect(first).to_have_class(editing)
    fix = first.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")
    fix.fill("plus court")
    fix.press("ArrowLeft")  # the cursor, in the field
    frames(page)
    sync_api.expect(first).to_have_class(editing)
    assert fix.evaluate("el => el.selectionStart") == len("plus court") - 1

    still(first)  # back from the left (←): the gesture over it, not where it slides from
    over = (dialog["x"] + dialog["width"] / 2, dialog["y"] + 60)
    page.mouse.move(*over)
    # A gesture: a burst, past the threshold at once; sent by the page in one go, as a touchpad
    # does (one by one from the test, a busy machine spaced them past the gesture's end)
    page.evaluate(
        "([x, y]) => { const el = document.elementFromPoint(x, y); for (let i = 0; i < 6; i++)"
        " el.dispatchEvent(new WheelEvent('wheel', { deltaX: 40, deltaY: 2, bubbles: true, cancelable: true })); }",
        over,
    )
    sync_api.expect(second).to_have_class(editing)
    frames(page)
    sync_api.expect(second).to_have_class(editing)  # one card, not three
    page.wait_for_timeout(400)  # the gesture over
    page.mouse.wheel(120, 0)
    sync_api.expect(third).to_have_class(editing)
    page.wait_for_timeout(400)
    page.mouse.wheel(-120, 0)
    sync_api.expect(second).to_have_class(editing)
    page.wait_for_timeout(400)
    page.mouse.wheel(0, 120)  # up and down: the card's own scroll
    frames(page)
    sync_api.expect(second).to_have_class(editing)


def test_the_cards_side_by_side_on_a_wide_screen(page):
    """A computer's wide screen: the lesson's page wider than a phone's strip, its cards side by
    side, three a row, their pictures as wide as they are (not a phone's 120 px). A phone: one
    under the other, the whole width."""
    page.set_viewport_size({"width": 1600, "height": 1000})
    generate_free(page, FRONT_PROMPT)
    sync_api.expect(page.locator(".flash").nth(3)).to_be_visible()
    # All measured at once: the page may still be scrolling smoothly to the cards
    boxes = page.evaluate(
        "() => [...document.querySelectorAll('.flash')].slice(0, 4).map((c) => c.getBoundingClientRect().toJSON())"
    )
    assert [b["y"] for b in boxes[:3]] == [boxes[0]["y"]] * 3 and boxes[3]["y"] > boxes[0]["y"]
    assert boxes[1]["x"] > boxes[0]["x"] + boxes[0]["width"]
    review = page.locator(".panel.review").bounding_box()
    assert review and review["width"] > 1000
    generate_free(page, "Le triangle rectangle (géométrie)")
    first = page.locator(".flash").first
    figure = first.locator(".card-picture img:not(.first):visible")
    page.wait_for_function("img => img.complete && img.naturalWidth > 0", arg=figure.element_handle())
    picture, card = figure.bounding_box(), first.bounding_box()
    assert picture and card and picture["width"] > card["width"] - 40

    page.set_viewport_size({"width": 390, "height": 844})
    # Both measured at once, here too
    first, second = page.evaluate(
        "() => [...document.querySelectorAll('.flash')].slice(0, 2).map((c) => c.getBoundingClientRect().toJSON())"
    )
    assert second["y"] > first["y"] and second["x"] == first["x"]


def test_a_card_with_a_figure_open_on_a_computer_shows_it_large_beside_its_texts(page):
    """On a computer's wide screen, a card with a picture on its front opens in two columns:
    the picture large at the left (not the phone's 400 px), its texts and its correction at the
    right. A card without one keeps a narrow dialog, its text a readable width."""
    page.set_viewport_size({"width": 1600, "height": 1000})
    generate_free(page, "Le triangle rectangle (géométrie)")
    card = open_card(page.locator(".flash").first)
    figure = card.locator(".card-picture.figure img:not(.first):visible")
    sync_api.expect(figure).to_be_visible()
    page.wait_for_function("img => img.complete && img.naturalWidth > 0", arg=figure.element_handle())
    picture, body = figure.bounding_box(), card.locator(".flash-body").bounding_box()
    fix = card.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?").bounding_box()
    assert picture and body and fix
    assert picture["width"] > 500
    assert body["x"] >= picture["x"] + picture["width"] and fix["x"] >= picture["x"] + picture["width"]
    assert body["y"] < picture["y"] + picture["height"]  # beside it, not under it

    generate_free(page, FRONT_PROMPT)
    plain = open_card(page.locator(".flash").first)
    box = plain.bounding_box()
    assert box and box["width"] <= 640


def test_a_card_just_added_written_by_the_ai(page):
    """A card just added (empty): its field asks what it should ask, the demo AI writes its
    back from that. Filled, it is corrected again, no more written."""
    generate_free(page, FRONT_PROMPT)
    page.get_by_role("button", name="＋ Ajouter une carte").click()
    added = page.locator(".flash").last
    field = added.get_by_role("textbox", name="Que doit demander cette carte ?")
    field.fill("le grand-père en espagnol")
    added.get_by_role("button", name="Écrire", exact=True).click()
    sync_api.expect(added.locator("textarea").nth(1)).to_have_value("le grand-père en espagnol")
    sync_api.expect(added.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")).to_be_visible()


def test_a_card_correction_dictated(page):
    """The Android app's page: the card's field has its 🎤, heard as a correction."""
    stopped = []
    page.route("**/api/config", lambda route: route.fulfill(json={**route.fetch().json(), "dictation": True}))
    page.route("**/api/dictation/start", lambda route: route.fulfill(json={"listening": True}))
    page.route(
        "**/api/dictation/stop",
        lambda route: (stopped.append(route.request.post_data_json), route.fulfill(json={"text": "plutôt la mamá"})),
    )
    generate_free(page, FRONT_PROMPT)
    first = page.locator(".flash").first
    open_card(first)
    fix = first.locator(".card-fix")
    fix.get_by_role("button", name="Dicter").click()
    fix.get_by_role("button", name="Arrêter et écrire le texte").click()
    sync_api.expect(fix.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")).to_have_value("plutôt la mamá")
    assert stopped == [{"kind": "correction"}]


def test_a_lesson_that_looks_wrong_corrected_or_kept(page):
    """A pupil's notes with a wrong date: the card says what the lesson says, with why it
    looks wrong; "Correct" takes the AI's correction, "Keep" keeps the lesson."""
    generate_free(page, "Les dates d'histoire")
    wrong = page.locator(".flash").nth(1)
    sync_api.expect(wrong.locator(".card-doubt")).to_contain_text("1915 est l'année du génocide arménien")
    sync_api.expect(page.locator(".flash").first.locator(".card-doubt")).to_be_hidden()
    wrong.get_by_role("button", name="Corriger", exact=True).click()
    sync_api.expect(wrong.locator(".card-doubt")).to_be_hidden()
    sync_api.expect(wrong.locator("textarea.back")).to_have_value("1941 – 1945")
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)
    (summary,) = lessons(page)
    card = lesson(page, summary["id"])["cards"][1]
    assert (card["front"], card["back"], card["doubt"]) == ("Génocide des Juifs (Shoah)", "1941 – 1945", None)

    generate_free(page, "Les dates d'histoire")
    wrong = page.locator(".flash").nth(1)
    wrong.get_by_role("button", name="Garder la carte").click()
    sync_api.expect(wrong.locator(".card-doubt")).to_be_hidden()
    sync_api.expect(wrong.locator("textarea.back")).to_have_value("1915")


def _checking(monkeypatch, *found: dict, hold=None) -> list[list[str]]:
    """The AI finding this wrong in the cards checked ({"card", "doubt"}), once `hold` is set;
    the backs of the cards sent, each time."""
    from notosaurus_core import llm
    from notosaurus_core.models import CheckedCard

    sent = []

    async def check(s, images, cards, *args):
        sent.append([c.back for c in cards])
        if hold:
            await asyncio.to_thread(hold.wait, 30)
        return [CheckedCard.model_validate(f) for f in found]

    monkeypatch.setattr(llm, "check_cards", check)
    return sent


def test_the_whole_lesson_checked_changes_nothing_until_taken(page, monkeypatch):
    """ "🔍 Vérifier les cartes": the cards found wrong get the correction proposed, all that would
    change shown; the card changes only once it is taken. Kept: as it was."""
    wrong = {"reason": "C'est la mamá.", "front": "la mère", "back": "la mamá", "info": "nom affectueux"}
    other = {"reason": "Une faute.", "front": "le père", "back": "el papá"}
    sent = _checking(monkeypatch, {"card": 0, "doubt": wrong}, {"card": 1, "doubt": other})
    generate_free(page, "Vocabulaire")
    page.get_by_role("button", name="🔍 Vérifier les cartes").click()
    sync_api.expect(page.locator(".cards-checked")).to_contain_text("⚠️ 2 cartes à regarder")
    assert len(sent) == 1 and len(sent[0]) == page.locator(".flash").count()
    first, second = page.locator(".flash").nth(0), page.locator(".flash").nth(1)
    sync_api.expect(first.locator(".card-doubt")).to_contain_text("« la mère » → « la mamá »")
    sync_api.expect(first.locator(".doubt-text")).to_contain_text("nom affectueux")
    sync_api.expect(first.locator("textarea.back")).to_have_value("la madre")
    first.get_by_role("button", name="Corriger", exact=True).click()
    second.get_by_role("button", name="Garder la carte").click()
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)
    (summary,) = lessons(page)
    cards = lesson(page, summary["id"])["cards"]
    assert [(c["back"], c["info"], c["doubt"]) for c in cards[:2]] == [
        ("la mamá", "nom affectueux", None),
        ("el padre", "nom masculin", None),
    ]


def test_one_card_checked_nothing_found_until_it_changes(page, monkeypatch):
    """ "🔍 Vérifier la carte" on the card open: that card alone sent; nothing found, said, until the
    card says something else."""
    sent = _checking(monkeypatch)
    generate_free(page, "Vocabulaire")
    card = page.locator(".flash").nth(1)
    sync_api.expect(card.get_by_role("button", name="🔍 Vérifier la carte")).to_be_hidden()  # in the list
    open_card(card).get_by_role("button", name="🔍 Vérifier la carte").click()
    right = card.get_by_text("✓ Aucune erreur repérée")
    sync_api.expect(right).to_be_visible()
    assert sent == [["el padre"]]
    field(card, "back").fill("el papá")
    sync_api.expect(right).to_be_hidden()


def test_a_card_changed_while_it_is_checked_is_left_as_it_is(page, monkeypatch):
    """What was found is of what the card said: never put on what it says now."""
    hold = threading.Event()
    _checking(monkeypatch, {"card": 0, "doubt": {"reason": "r", "front": "la mère", "back": "x"}}, hold=hold)
    generate_free(page, "Vocabulaire")
    card = open_card(page.locator(".flash").first)
    button = card.locator(".card-check button")
    button.click()
    sync_api.expect(button).to_be_disabled()
    field(card, "back").fill("la mamá")
    hold.set()
    sync_api.expect(button).to_be_enabled()
    sync_api.expect(card.locator(".card-doubt")).to_be_hidden()
    sync_api.expect(card.get_by_text("✓ Aucune erreur repérée")).to_be_hidden()


def _beside_the_back(card, listen) -> None:
    """🔊 on its card's back's line, at its right: what the sound reads (its back), seen. Both
    measured in one frame: the page may still be scrolling (to the cards just made)."""
    back, box = listen.evaluate(
        """(b) => [b.closest('.flash').querySelector('.math-preview.back.shown'), b]
          .map((e) => e.getBoundingClientRect())
          .map((r) => ({ x: r.x, y: r.y, width: r.width, height: r.height }))"""
    )
    assert box["x"] >= back["x"] + back["width"] - 1
    assert box["y"] < back["y"] + back["height"] and box["y"] + box["height"] > back["y"]


def test_the_list_compact_a_card_touched_opens(page):
    """The list compact: a card's front and back, none of its buttons nor its helps; touched
    anywhere, it opens full screen with them (nothing focused: no keyboard), its « ✨ Corriger
    avec l'IA » field at the bottom. « ▶ Relire carte par carte » opens the first."""
    generate_free(page, FRONT_PROMPT)
    first = page.locator(".flash").first
    sync_api.expect(first.get_by_role("button", name="Plus d'actions")).to_be_hidden()
    sync_api.expect(first.locator(".flash-actions button:visible")).to_have_count(0)
    listen = first.get_by_role("button", name="Écouter le verso")  # 🔊 alone, beside its back…
    _beside_the_back(first, listen)
    listen.click()  # …heard there, the card not opened
    sync_api.expect(first).not_to_have_class(re.compile(r"\bediting\b"))
    sync_api.expect(first.locator(".card-help:visible")).to_have_count(0)
    sync_api.expect(first.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")).to_have_count(0)
    first.locator(".math-preview.back.shown").click()  # its back: the card open, not its back edited
    sync_api.expect(first).to_have_class(re.compile(r"\bediting\b"))
    sync_api.expect(first.locator("textarea.back")).to_be_hidden()
    _beside_the_back(first, listen)  # open too: what it reads is the back
    more = first.get_by_role("button", name="Plus d'actions")
    sync_api.expect(more).to_be_visible()
    # Its actions at its top right, its front below them the whole width
    m, front, card = more.bounding_box(), first.locator(".front-row").bounding_box(), first.bounding_box()
    assert m and front and card and m["y"] + m["height"] <= front["y"] and m["x"] + m["width"] > card["width"] - 30
    sync_api.expect(first.locator(".card-help:visible").first).to_be_visible()
    sync_api.expect(first.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")).to_be_visible()
    page.keyboard.press("Escape")
    sync_api.expect(page.locator(".flash.editing")).to_have_count(0)
    page.get_by_role("button", name="▶ Relire carte par carte").click()
    sync_api.expect(first).to_have_class(re.compile(r"\bediting\b"))


def test_a_card_added_keeps_a_field_already_typed_in(page):
    """A card added, with a mouse: « Que doit demander cette carte ? » focused a frame later,
    unless a field of the card was clicked meanwhile (a busy machine, a quick hand): what is
    typed there stays there, the card kept."""
    generate_free(page, FRONT_PROMPT)
    cards = page.locator(".flash")
    n = cards.count()
    page.evaluate(
        """() => { const frame = window.requestAnimationFrame.bind(window);
          window.framesAsked = window.framesCome = 0;
          window.requestAnimationFrame = (f) => {
            window.framesAsked++;
            return setTimeout(() => frame((t) => { try { f(t); } finally { window.framesCome++; } }), 400);
          }; }"""
    )
    page.get_by_role("button", name="＋ Ajouter une carte").click()
    added = cards.nth(n)
    front = added.locator("textarea.front")
    front.fill("el tío")  # before the late frame
    asked = page.evaluate("window.framesAsked")
    assert asked  # the focus, asked for a frame later
    page.wait_for_function(f"window.framesCome >= {asked}")  # the frame come
    sync_api.expect(front).to_be_focused()
    sync_api.expect(added.get_by_role("textbox", name="Que doit demander cette carte ?")).to_have_value("")
    page.keyboard.press("Escape")
    sync_api.expect(cards).to_have_count(n + 1)  # written: kept
    sync_api.expect(cards.last).to_contain_text("el tío")


def test_cards_added_from_the_card_open_and_the_lessons_end(page):
    """＋ in the card open: an empty card just after it, open, ready to write; left
    empty, it goes. › after the last card: the lesson's end, how many cards were looked over,
    a card to add there (kept once written)."""
    generate_free(page, FRONT_PROMPT)
    cards = page.locator(".flash")
    n = cards.count()
    open_card(cards.first).get_by_role("button", name="Ajouter une carte après celle-ci").click()
    sync_api.expect(cards).to_have_count(n + 1)
    added = cards.nth(1)
    sync_api.expect(added).to_have_class(re.compile(r"\bediting\b"))
    sync_api.expect(added.locator(".card-sheet-head")).to_contain_text("Carte 2 / ")
    sync_api.expect(added.get_by_role("textbox", name="Que doit demander cette carte ?")).to_be_focused()
    page.keyboard.press("Escape")  # left empty: gone
    sync_api.expect(cards).to_have_count(n)

    open_card(cards.last).get_by_role("button", name="Carte suivante").click()
    end = page.locator(".lesson-end")
    sync_api.expect(end).to_contain_text(f"✓ {n} cartes relues")
    sync_api.expect(page.locator(".flash.editing")).to_have_count(1)  # the end, alone
    end.get_by_role("button", name="＋ Ajouter une carte").click()
    sync_api.expect(end).to_have_count(0)
    added = cards.nth(n)
    sync_api.expect(added).to_have_class(re.compile(r"\bediting\b"))
    added.locator("textarea.front").fill("el tío")
    page.keyboard.press("Escape")
    sync_api.expect(cards).to_have_count(n + 1)  # written: kept, last
    sync_api.expect(cards.last).to_contain_text("el tío")


def test_the_correction_field_at_the_bottom_out_of_the_way_while_typing(page):
    """The card open: its « ✨ Corriger avec l'IA » field at the very bottom of the screen (nothing
    seen below it), a short card's too (always in the same place), « Corriger » at its right as a
    message is sent; hidden while one of its texts is typed (the keyboard up), back once left."""
    page.set_viewport_size({"width": 360, "height": 780})
    generate_free(page, FRONT_PROMPT)
    card = open_card(page.locator(".flash").first)
    fix = card.locator(".card-fix")
    box = fix.bounding_box()
    assert box and box["y"] + box["height"] == pytest.approx(780, abs=1)  # at the very bottom
    text = card.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?").bounding_box()
    send = card.get_by_role("button", name="Corriger", exact=True).bounding_box()
    assert text and send and send["x"] >= text["x"] + text["width"]  # at its right…
    assert send["y"] < text["y"] + text["height"] and send["y"] + send["height"] > text["y"]  # …on its line
    field(card, "back")
    sync_api.expect(fix).to_be_hidden()
    card.locator(".card-sheet-head span").click()  # the text left
    sync_api.expect(fix).to_be_visible()


def test_the_list_shows_a_picture_where_anki_does(page):
    """In the compact list, a card's picture where Anki shows it: above its front (not beside
    its texts), or after its back."""
    page.set_viewport_size({"width": 360, "height": 780})
    generate_free(page, "Le triangle rectangle (géométrie)")
    sync_api.expect(page.locator(".flash .drawing:visible")).to_have_count(0)  # every one drawn
    page.wait_for_function("[...document.querySelectorAll('.flash .card-picture img')].every((i) => i.complete)")
    first = page.locator(".flash").first
    pic = first.locator(".card-picture img:visible").bounding_box()
    front = first.locator(".front-row").bounding_box()
    assert pic and front and pic["y"] + pic["height"] / 2 < front["y"]  # above it (not beside)
    tangent = page.locator(".flash", has_text="tangente")
    pic = tangent.locator(".card-picture.on-back img:visible").bounding_box()
    back = tangent.locator(".math-preview.back.shown").bounding_box()
    assert back and pic and pic["y"] + pic["height"] / 2 > back["y"] + back["height"]  # after it


def test_what_a_lesson_correction_did_reads_beside_or_above_its_buttons(page):
    """What a quick correction of the lesson did, on a phone, beside ↩ Undo and 🎯 Again
    carefully: read in lines of several words, under no button (seen 2026-11-21: a word a line,
    the buttons over it)."""
    page.set_viewport_size({"width": 412, "height": 915})
    generate_free(page, FRONT_PROMPT)

    said = (
        "Ajout de 8 cartes de questions-réponses sur les notions clés de la leçon (caryotype, "
        "chromosomes homologues, gènes et allèles)"
    )
    _said_with_a_formula(page, "**/api/lessons/*/revise*", "summary", said)
    page.locator(".revise textarea").fill("plus court")
    page.locator(".revise .btn.primary").click()
    result = page.locator(".revision-result")
    sync_api.expect(result.get_by_role("button", name="🎯 Refaire avec soin")).to_be_visible()
    layout = result.evaluate(
        """(r) => {
          const text = r.querySelector('strong');
          const box = (e) => e.getBoundingClientRect();
          const t = box(text);
          const over = [...r.querySelectorAll('button')].filter((b) => b.offsetParent).some((b) => {
            const o = box(b);
            return o.left < t.right && o.right > t.left && o.top < t.bottom && o.bottom > t.top;
          });
          const lines = t.height / parseFloat(getComputedStyle(text).lineHeight);
          return { over, lines, cut: text.scrollWidth > text.clientWidth + 1, width: t.width };
        }"""
    )
    assert not layout["over"], layout  # no button over the text
    assert not layout["cut"], layout
    # Several words a line (not one): counted in words, as the lines' number depends on the fonts
    # (5 lines on CI's Chrome where 4 here, the same width)
    assert len(said.split()) / layout["lines"] >= 3, layout


# An element's text against its background: WCAG's contrast ratio
CONTRAST = """(e) => {
  const s = getComputedStyle(e);
  const linear = (v) => (v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
  const lum = (c) => { const [r, g, b] = c.match(/[\\d.]+/g).slice(0, 3).map((v) => linear(Number(v) / 255));
    return .2126 * r + .7152 * g + .0722 * b; };
  const [a, z] = [lum(s.color), lum(s.backgroundColor)].sort((x, y) => y - x);
  return (a + .05) / (z + .05);
}"""


def test_a_correction_kept(page):
    """« ✓ Garder » beside « ↩ Annuler » and « 🎯 Refaire avec soin »: a card's correction kept, its
    line gone, no longer undoable, the card still open for another; the lesson's the same, its
    line gone."""
    generate_free(page, FRONT_PROMPT)
    first = open_card(page.locator(".flash").first)
    back = first.locator("textarea.back")
    field = first.get_by_role("textbox", name="Qu'est-ce qui ne va pas ?")
    field.fill("la mamá")
    field.press("Enter")
    fixed = first.locator(".card-fixed")
    sync_api.expect(fixed).to_contain_text("Carte corrigée (démo).")
    fixed.get_by_role("button", name="✓ Garder").click()
    sync_api.expect(fixed).to_be_hidden()
    sync_api.expect(first.get_by_role("button", name="↩ Annuler")).to_have_count(0)
    sync_api.expect(first).to_have_class(re.compile(r"\bediting\b"))  # still open, for another
    sync_api.expect(field).to_be_visible()
    sync_api.expect(back).to_have_value("la mamá")
    page.keyboard.press("Escape")

    page.locator(".revise textarea").fill("plus court")
    page.locator(".revise .btn.primary").click()
    result = page.locator(".revision-result")
    sync_api.expect(result.get_by_role("button", name="↩ Annuler")).to_be_visible()
    sync_api.expect(result.get_by_role("button", name="Fermer")).to_be_hidden()  # ✓ Garder in its place
    keep = result.get_by_role("button", name="✓ Garder")
    assert keep.evaluate(CONTRAST) >= 4.5  # readable (was white on white)
    keep.click()
    sync_api.expect(result).to_be_hidden()


def test_a_card_open_says_its_front_and_its_back(page):
    """The card open names its sides as Anki asks them: « Recto », its picture and its question;
    a line, « Verso », its answer (its 🔊 beside it), its picture when on the back. The list:
    the line alone between them."""
    photo = plain_image(400, 300, "teal", "JPEG")
    page.route("**/picture-x.jpg", lambda route: route.fulfill(body=photo, content_type="image/jpeg"))
    page.set_viewport_size({"width": 360, "height": 780})
    generate_free(page, FRONT_PROMPT)
    page.evaluate("Alpine.$data(document.querySelector('[x-data]')).cards[0].picture = 'picture-x.jpg'")
    card = page.locator(".flash").first
    sync_api.expect(card.locator(".side-label:visible")).to_have_count(0)  # the list: no names…
    line = card.locator(".back-row").evaluate("e => getComputedStyle(e).borderTopStyle")
    assert line == "dashed"  # …the line alone

    open_card(card)
    labels = card.locator(".side-label:visible")
    sync_api.expect(labels).to_have_text(["Recto", "Verso"])
    y = lambda loc: loc.bounding_box()["y"]  # noqa: E731
    recto, verso = y(labels.nth(0)), y(labels.nth(1))
    picture, front, back = (
        card.locator(".card-picture img:visible"),
        card.locator(".front-row"),
        card.locator(".back-row"),
    )
    assert recto < y(picture) < y(front) < verso < y(back)  # the question's picture on the front

    generate_free(page, "Le triangle rectangle (géométrie)")
    tangent = open_card(page.locator(".flash", has_text="tangente"))  # its figure with the answer
    labels = tangent.locator(".side-label:visible")
    sync_api.expect(tangent.locator(".card-picture.on-back img:visible")).to_be_visible()
    assert y(labels.nth(1)) < y(tangent.locator(".back-row")) < y(tangent.locator(".card-picture.on-back img:visible"))


def test_each_side_read_aloud_as_the_card_says(page):
    """A card's sound a side: its back read as before; ⋯ turns its front's on (heard at once, its
    🔊 beside it) and its back's off (its 🔊 gone), kept with the card (its sound). A sentence with
    gaps can be read too, whole on both sides (its front a dictation); and it can get a picture."""
    generate_free(page, FRONT_PROMPT)
    # What the voice is asked, not its sound (none made here): the page's player a quiet one
    page.evaluate(
        """() => { window.Audio = class { constructor(src) { window._said = [...(window._said || []), src]; }
            play() { return Promise.resolve(); } addEventListener() {} pause() {} }; }"""
    )
    card = open_card(page.locator(".flash").first)
    sync_api.expect(card.get_by_role("button", name="Écouter le verso")).to_be_visible()
    sync_api.expect(card.get_by_role("button", name="Écouter le recto")).to_be_hidden()

    card.get_by_role("button", name="Plus d'actions").click()
    card.get_by_role("button", name="🔊 Lire le recto à voix haute").click()
    sync_api.expect(card.get_by_role("button", name="Écouter le recto")).to_be_visible()
    said = page.evaluate("window._said || []")
    assert any("text=la+m%C3%A8re" in u for u in said), said  # heard at once
    card.get_by_role("button", name="Plus d'actions").click()
    card.get_by_role("button", name="🔇 Ne plus lire le verso").click()
    sync_api.expect(card.get_by_role("button", name="Écouter le verso")).to_be_hidden()
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)
    (summary,) = lessons(page)
    assert lesson(page, summary["id"])["cards"][0]["sound"] == "front"

    # A sentence with gaps: read whole, its front as a dictation; a picture offered
    page.evaluate(
        """() => Object.assign(Alpine.$data(document.querySelector('[x-data]')).cards[0],
            { front: 'I {{c1::helped}} my mum.', back: '', sound: 'both' })"""
    )
    sides = card.evaluate("e => Alpine.$data(e).spokenSides(Alpine.$data(e).cards[0])")
    assert sides == ["I helped my mum.", "I helped my mum."]
    card.get_by_role("button", name="Plus d'actions").click()
    sync_api.expect(card.get_by_role("button", name="🖼️ Ajouter une image")).to_be_visible()


def test_a_sound_that_cant_be_heard_says_why(page):
    """The Android app, 🔊 on a card whose sound the relay refuses (the subscription ended): its
    reason said, with « S'abonner », not « unknown voice or speech unavailable »."""
    switches = {"notice": None, "disabled": [], "update": False, "store": "https://play.google.com/x", "trial": None}
    page.route("**/api/switches", lambda route: route.fulfill(json=switches))
    generate_free(page, FRONT_PROMPT)
    ended = {"detail": {"code": "relay.subscription_ended", "params": {}}}
    page.route("**/api/tts?*", lambda route: route.fulfill(status=502, json=ended))
    card = open_card(page.locator(".flash").first)
    card.get_by_role("button", name="Écouter le verso").click()
    alert = page.get_by_role("alert")
    sync_api.expect(alert).to_contain_text("Votre abonnement est terminé")
    sync_api.expect(alert.get_by_role("link", name="S'abonner")).to_be_visible()


def test_a_sub_decks_radio_beside_its_name(page):
    """The sub-decks' list on a phone: each radio its own small size, its name just after
    it and whole (the text fields' full width once pushed the names to a narrow column)."""
    generate_free(page, FRONT_PROMPT)
    page.evaluate(
        """() => Alpine.$data(document.querySelector('[x-data]')).cards.forEach((c, i) => {
            c.subdeck = i < 3 ? 'Variables' : 'Invariables'; })"""
    )
    card = open_card(page.locator(".flash").first)
    card.locator(".subdeck-tag").click()
    picker = card.get_by_role("radiogroup", name="Sous-paquet de cette carte")
    options = picker.locator(".subdeck-option")
    sync_api.expect(options).to_have_count(3)
    right = picker.bounding_box()["x"] + picker.bounding_box()["width"]
    for option in options.all():
        radio, name = option.locator("input[type=radio]").bounding_box(), option.locator("span").bounding_box()
        assert radio["width"] < 32, radio
        assert 0 <= name["x"] - (radio["x"] + radio["width"]) <= 16, (radio, name)
        assert option.locator("span").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        assert name["x"] + name["width"] <= right


def test_a_cards_sub_deck_chosen_in_a_list(page):
    """The sub-deck touched: a list the page draws (a field's suggestions showed little or
    nothing in Android's WebView, its ▼ promising a list, 2026-11-22): none, the lesson's
    sub-decks with their cards counted, or a new one; chosen, saved."""
    generate_free(page, FRONT_PROMPT)
    page.evaluate(
        """() => Alpine.$data(document.querySelector('[x-data]')).cards.forEach((c, i) => {
            c.subdeck = i === 0 ? '' : i < 4 ? 'Variables' : 'Invariables'; })"""
    )
    card = open_card(page.locator(".flash").first)
    card.locator(".subdeck-tag").click()
    picker = card.get_by_role("radiogroup", name="Sous-paquet de cette carte")
    sync_api.expect(picker.locator(".subdeck-option")).to_have_text(
        [re.compile(r"Aucun"), re.compile(r"Variables\s*3 cartes"), re.compile(r"Invariables\s*2 cartes")]
    )
    sync_api.expect(picker.get_by_role("radio", name=re.compile("Aucun"))).to_be_checked()
    picker.get_by_role("radio", name=re.compile("^Variables")).click()  # chosen: the list closes
    sync_api.expect(picker).to_be_hidden()
    sync_api.expect(card.locator(".subdeck-tag")).to_have_text("🗂 Variables")

    card.locator(".subdeck-tag").click()  # a new one
    picker.get_by_role("textbox", name="Nouveau sous-paquet…").fill("Grammaire")
    picker.get_by_role("textbox", name="Nouveau sous-paquet…").press("Enter")
    sync_api.expect(card.locator(".subdeck-tag")).to_have_text("🗂 Grammaire")
    sync_api.expect(page.locator(".save-pill")).to_have_class(SAVED)
    (summary,) = lessons(page)
    eventually(page, lambda: lesson(page, summary["id"])["cards"][0]["subdeck"] == "Grammaire", "saved")

    card.locator(".subdeck-tag").click()  # none again
    picker.get_by_role("radio", name=re.compile("Aucun")).click()
    sync_api.expect(card.locator(".subdeck-tag")).to_have_text("+ sous-paquet")
    card.locator(".subdeck-tag").click()
    page.keyboard.press("Escape")  # closes the list alone: the card stays open
    sync_api.expect(picker).to_be_hidden()
    sync_api.expect(card).to_have_class(re.compile(r"\bediting\b"))
    card.locator(".subdeck-tag").click()
    sync_api.expect(picker).to_be_visible()
    page.evaluate("document.activeElement.blur()")  # the focus elsewhere (not yet on the list…)
    page.keyboard.press("Escape")  # …the list closed all the same, the card still open
    sync_api.expect(picker).to_be_hidden()
    sync_api.expect(card).to_have_class(re.compile(r"\bediting\b"))


def test_the_open_card_shows_its_deck(page):
    """The open card says, small at its top, the deck it goes to in Anki: the lesson's, then its
    part (« Jules › 5e › Espagnol › Familia »), as Anki shows it; not in the list."""
    generate_free(page, FRONT_PROMPT)
    page.locator("label.field.deck input").fill("Jules::5e::Espagnol")
    flash = page.locator(".flash").first
    deck = flash.locator(".card-deck")
    sync_api.expect(deck).to_be_hidden()
    card = open_card(flash)
    card.locator(".subdeck-tag").click()
    card.get_by_role("textbox", name="Nouveau sous-paquet…").fill("Familia")
    card.get_by_role("button", name="Créer").click()
    sync_api.expect(card.locator(".card-deck")).to_have_text("Jules › 5e › Espagnol › Familia")


def test_waiting_for_the_ai_shown_on_its_button(page, monkeypatch):
    """🔊 and 💬 pulse while their answer is on its way (the voice made first, the AI
    thinking), then stop; « 💬 Réflexion… » brought into view, under the card's texts."""
    import asyncio

    from notosaurus_core import llm, tts

    generate_free(page, FRONT_PROMPT)
    voice_go, explain_go = threading.Event(), threading.Event()
    made, explained = tts._synthesize, llm.explain_card

    async def held_voice(*args):
        await asyncio.to_thread(voice_go.wait, 30)
        await made(*args)

    async def held_explanation(*args, **kwargs):
        await asyncio.to_thread(explain_go.wait, 30)
        return await explained(*args, **kwargs)

    monkeypatch.setattr(tts, "_synthesize", held_voice)
    monkeypatch.setattr(llm, "explain_card", held_explanation)
    waiting = re.compile(r"\bwaiting\b")
    first = page.locator(".flash").first

    listen = first.get_by_role("button", name="Écouter le verso")
    listen.click()
    sync_api.expect(listen).to_have_class(waiting)
    voice_go.set()
    sync_api.expect(listen).not_to_have_class(waiting)  # heard (here: the fake sound refused, said)
    page.get_by_role("alert").get_by_role("button", name="Fermer").click()

    open_card(first)
    explain = first.get_by_role("button", name="Expliquer cette carte")
    explain.click()
    sync_api.expect(explain).to_have_class(waiting)
    sync_api.expect(first.get_by_text("💬 Réflexion…")).to_be_in_viewport()
    explain_go.set()
    sync_api.expect(explain).not_to_have_class(waiting)
    sync_api.expect(first.locator(".explain-block").first).to_be_visible()


def test_a_read_only_lessons_cards_show_their_texts(page):
    """A lesson read only (another Anki profile's): every card whole, as it can't be opened, its
    texts the card's width (seen 2026-11-22: its actions' row took the whole width, the texts a
    sliver beside it, nothing seen)."""
    generate_free(page, FRONT_PROMPT)
    data = "Alpine.$data(document.querySelector('[x-data]'))"
    page.evaluate(f"{data}.lessonOwner = 'Léa'")  # Anki closed: another profile's lesson
    page.wait_for_function(f"{data}.readOnly()")
    card = page.locator(".flash").first
    sync_api.expect(card.locator(".math-preview.back.shown")).to_be_visible()
    whole, body = card.evaluate(
        """(c) => [c, c.querySelector('.flash-body')].map((e) => e.getBoundingClientRect().width)"""
    )
    assert body >= 0.8 * whole, (body, whole)


@pytest.mark.parametrize("where", ["card", "end"])
def test_a_new_lesson_from_elsewhere_leaves_nothing_full_screen(page, where):
    """A new lesson started from elsewhere than its button (an Anki profile switched, the open
    lesson deleted) while a card, or the lesson's end, is open full screen: the new lesson
    shown, not the card (or the end) over it, nor its pictures kept from being pruned."""
    generate_free(page, FRONT_PROMPT)
    card = open_card(page.locator(".flash").first)
    data = "Alpine.$data(document.querySelector('[x-data]'))"
    if where == "end":
        page.evaluate(f"{data}.moveEditing({data}.cards.length)")
        sync_api.expect(page.get_by_text("Fin de la leçon")).to_be_visible()
    page.evaluate(f"{data}.newLesson()")
    page.wait_for_function(f"!{data}.lessonId")
    assert page.evaluate(f"[{data}.editing, {data}.diagramOpen, {data}.pictureOpen, {data}.peek]") == ["", "", "", ""]
    sync_api.expect(card).to_be_hidden()
    sync_api.expect(page.get_by_text("Fin de la leçon")).to_be_hidden()


def test_a_correction_coming_back_after_another_lesson_opened_stays_its_own(page):
    """The lesson's correction answered after a new lesson was started (an Anki profile
    switched): saved in its own lesson by the server, never written into the new one."""
    generate_free(page, FRONT_PROMPT)
    held = []
    page.route("**/api/lessons/*/revise*", lambda route: held.append(route))
    page.locator(".revise textarea").fill("Supprime la dernière carte")
    page.locator(".revise .btn.primary").click()
    eventually(page, lambda: held, "the correction asked")
    data = "Alpine.$data(document.querySelector('[x-data]'))"
    page.evaluate(f"{data}.newLesson()")
    page.wait_for_function(f"!{data}.lessonId")
    held[0].continue_()
    page.wait_for_function(f"!{data}.revision.busy")
    page.wait_for_load_state("networkidle")
    assert page.evaluate(f"[{data}.lessonId, {data}.cards.length]") == [None, 0]


def test_a_lessons_voice_chosen_once_it_is_made(page):
    """A lesson made without a voice (none for its language then), its cards asked to be read:
    said, here and under a correction; its language picked in « Voix », the voice a lesson made
    with the "auto" voice gets, saved with it; « Aucune voix », none again."""
    voices = [
        {"voice": "es-ES-ElviraNeural", "locale": "es-ES", "gender": "Female"},
        {"voice": "zh-CN-XiaoxiaoNeural", "locale": "zh-CN", "gender": "Female"},
    ]
    page.route("**/api/voices", lambda route: route.fulfill(json=voices))
    asked = []

    def voice_for(route):
        asked.append(route.request.url.split("language=")[1])
        route.fulfill(json={"voice": "zh-CN-XiaoxiaoNeural"})

    page.route("**/api/voices/for?*", voice_for)
    generate_free(page, FRONT_PROMPT)
    (summary,) = lessons(page)
    data = "Alpine.$data(document.querySelector('[x-data]'))"
    page.evaluate(f"{data}.voice = ''; {data}.cards.forEach((c) => {{ c.sound = 'back'; }})")
    warning = page.locator(
        "p.warn", has_text="Ces cartes doivent être lues à voix haute, mais la leçon n'a pas de voix"
    )
    sync_api.expect(warning).to_be_visible()
    picker = page.get_by_role("combobox", name="Voix")
    sync_api.expect(picker).to_have_value("")
    # Each language named in the page's (the browser's words: « chinois (Chine) », « espagnol d'Espagne »)
    names = ["Aucune voix", re.compile(r"^chinois"), re.compile(r"^espagnol")]
    sync_api.expect(picker.locator("option")).to_have_text(names)

    picker.select_option(value="zh-CN")
    eventually(page, lambda: lesson(page, summary["id"])["voice"] == "zh-CN-XiaoxiaoNeural", "the voice saved")
    assert asked == ["zh-CN"]
    sync_api.expect(warning).to_be_hidden()
    sync_api.expect(picker).to_have_value("zh-CN")

    picker.select_option(value="")
    eventually(page, lambda: lesson(page, summary["id"])["voice"] == "", "no voice saved")
    sync_api.expect(warning).to_be_visible()
