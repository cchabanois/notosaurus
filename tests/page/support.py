"""What the page tests share: the prompts the demo AI answers, and the steps several of
them take (a lesson made, the settings' password)."""

import base64
import io
import re
import time
from pathlib import Path

from helpers import plain_image
from PIL import Image as PILImage
from playwright import sync_api

FRONT_PROMPT = "Une carte par mot de la famille"  # demo mode: Spanish family words


CLOZE_PROMPT = "Texte à trous sur la Révolution"  # demo mode: sentences with gaps


SAVED = re.compile(r"\bsaved\b")  # the save pill once the server has the lesson


def new_password(page) -> None:
    """The settings' password typed twice, once the page runs (its title written by it): a
    field filled before, on a slow machine, was emptied as the page started, the form never sent."""
    sync_api.expect(page.get_by_role("heading", name=re.compile("🔐"))).to_be_visible()
    fields = page.locator("input[autocomplete=new-password]")
    fields.first.fill("secret-pw")
    fields.nth(1).fill("secret-pw")


def lessons(page) -> list[dict]:
    return page.request.get("/api/lessons").json()


def lesson(page, id: str) -> dict:
    return page.request.get(f"/api/lessons/{id}").json()


def eventually(page, check, what: str, timeout: float = 5000) -> None:
    """`check()` (Python: the server asked, a file read) true within `timeout` ms, asked again
    every 100 ms. Not page.wait_for_function with a fetch: it takes the promise itself for
    true at once, never what it resolves to."""
    for _ in range(int(timeout / 100)):
        if check():
            return
        page.wait_for_timeout(100)
    assert check(), what


# A page → its requests not answered yet (track_requests): a route handler's answered once
# it fulfills
_unanswered: dict = {}


def track_requests(page) -> None:
    """The page's requests counted from now on, until answered (settled): the page fixture's."""
    unanswered = _unanswered[page] = set()
    page.on("request", lambda r: unanswered.add(r))
    page.on("requestfinished", lambda r: unanswered.discard(r))
    page.on("requestfailed", lambda r: unanswered.discard(r))


def forget_requests(page) -> None:
    _unanswered.pop(page, None)


def settled(page, timeout: float = 30) -> None:
    """Every request of the page answered and its answer read, so that what one would change
    has changed: the browser's side (every request, track_requests) and the page's (api(),
    from before it sends to its answer), twice in a row a moment apart (a request just sent,
    not yet told to Playwright; one sent once another's answer is read). A request held by a
    route never settles."""
    unanswered = _unanswered.get(page, set())
    deadline = time.monotonic() + timeout
    quiet = 0
    while quiet < 2:
        idle = page.evaluate(
            "() => new Promise((done) => setTimeout(() => done(typeof apiInFlight !== 'number' || !apiInFlight), 20))"
        )
        quiet = quiet + 1 if idle and not unanswered else 0
        assert time.monotonic() < deadline, f"the page's requests never ended: {[r.url for r in unanswered]}"


def frames(page, n: int = 2) -> None:
    """`n` frames drawn: what the page does at the next frame (requestAnimationFrame) done."""
    page.evaluate(
        "(n) => new Promise((done) => {"
        " const next = (k) => (k ? requestAnimationFrame(() => next(k - 1)) : done()); next(n); })",
        n,
    )


def still(locator) -> None:
    """The element's animations over (a card sliding in from a side): where it is, where the
    eye and the mouse find it."""
    locator.evaluate("el => Promise.all(el.getAnimations().map((a) => a.finished))")


def gone(page, url: str) -> bool:
    """`url` answered 404. A GET cut short (the file removed while it was being sent:
    "Response content shorter than Content-Length") is no answer yet: asked again."""
    try:
        return page.request.get(url).status == 404
    except sync_api.Error:
        return False


def started(page) -> None:
    """The page started: the lesson left in progress found again (app-draft.js), if any."""
    page.wait_for_function("window.Alpine && Alpine.$data(document.querySelector('[x-data]')).draftKept")


def draft_kept(page) -> None:
    """What the page changed, kept by the host (app-draft.js sends it a moment after the
    change, or as the page is left: a request the reload may cut short): before the page is
    loaded again, else the lesson it had open isn't found again. Its photos too: a photo
    changed (cropped, turned) changes them only, not its text."""
    page.wait_for_function(
        "(d => d.draftSent === d.draftText() && d.draftPhotosSent === d.draftPhotos().map((p) => p.url).join(' '))"
        "(Alpine.$data(document.querySelector('[x-data]')))"
    )


def lesson_made(page) -> None:
    """The lesson being made, saved: its id known (at the stream's end, after its first
    cards are shown), so the page's draft is now that lesson's."""
    page.wait_for_function("Alpine.$data(document.querySelector('[x-data]')).lessonId")


def generate_free(page, prompt: str) -> None:
    """A new lesson from a prompt written for this time (no photo): the last one, open again
    when the page opens (app-draft.js), set aside first; photos left in progress (kept by the
    page as soon as it saves its draft: before the page opens again, or not) removed."""
    page.goto("/")
    started(page)
    if page.evaluate("Alpine.$data(document.querySelector('[x-data]')).lessonId"):
        page.get_by_role("button", name="Nouvelle leçon").click()
    while page.locator(".thumb-remove").count():
        page.locator(".thumb-remove").first.click()
    page.get_by_role("radio", name="✏️ Libre").click()
    page.locator("textarea[x-ref=promptText]").fill(prompt)
    page.get_by_role("button", name="✨ Générer à partir de la consigne seule").click()
    page.locator(".flash").first.wait_for()


# Where a card's text, as Anki shows it, is touched to edit it
TOUCHED = {
    "front": ".front-row .math-preview.shown",
    "back": ".math-preview.back.shown",
    "info": ".meta .math-preview.shown",
    "fun_fact": ".fun-fact .math-preview.shown",
}


def open_card(card):
    """A card of the (compact) list touched: open full screen, as Anki shows it. The card."""
    if not re.search(r"\bediting\b", card.get_attribute("class") or ""):
        card.locator(".flash-body").click(position={"x": 4, "y": 4})
    sync_api.expect(card).to_have_class(re.compile(r"\bediting\b"))
    return card


def field(card, name: str):
    """One of a card's texts touched ("front", "back", "info", "fun_fact", "explanation",
    "mnemonic", "choice:<n>"), the card open first (a touch in the list): the card edited, this
    text as typed, focused. Its field."""
    open_card(card)
    if name.startswith("choice:"):
        n = int(name.split(":")[1])
        card.locator(".choice").nth(n).locator(".math-preview.shown").click()
        box = card.locator(".choice textarea").nth(n)
    elif name in ("explanation", "mnemonic"):
        card.locator(".card-help", has=card.page.locator(f"textarea.{name}")).locator(".math-preview.shown").click()
        box = card.locator(f"textarea.{name}")
    else:
        card.locator(TOUCHED[name]).click()
        box = card.locator(f"textarea.{name}")
    sync_api.expect(box).to_be_focused()
    return box


def edit(card):
    """A card edited (its front touched); the others as Anki shows them. The card."""
    field(card, "front")
    sync_api.expect(card).to_have_class(re.compile(r"\bediting\b"))
    return card


def open_prompt(page) -> None:
    """Step 2 opened, as a parent does once the lesson has cards (folded then)."""
    folded = page.locator(".prompt-folded")
    if folded.is_visible():
        folded.get_by_role("button", name="✏️ Modifier").click()
    sync_api.expect(page.locator("textarea[x-ref=promptText]")).to_be_visible()


def off_contrast(page) -> float:
    """A main button off: its text's contrast with its background (WCAG's ratio)."""
    return page.evaluate(
        """(() => {
          const b = document.createElement('button');
          b.className = 'btn primary'; b.disabled = true; b.textContent = 'x';
          document.body.append(b); const s = getComputedStyle(b);
          const linear = (v) => (v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
          const rgb = (c) => c.match(/\\d+/g).slice(0, 3).map((v) => linear(Number(v) / 255));
          const lum = (c) => { const [r, g, bl] = rgb(c); return .2126 * r + .7152 * g + .0722 * bl; };
          const [a, z] = [lum(s.color), lum(s.backgroundColor)].sort((x, y) => y - x);
          b.remove(); return (a + .05) / (z + .05);
        })()"""
    )


def png(color: str) -> bytes:
    return plain_image(600, 800, color, "PNG")


# What doesn't fit on a narrow phone: the page wider than the screen, a button or
# title cut, a placeholder longer than its field
CUT = """() => {
  const width = document.documentElement.clientWidth, found = [];
  if (document.documentElement.scrollWidth > width) found.push(`page: ${document.documentElement.scrollWidth}px`);
  // An icon's button: no text to cut, its touch layer (::after, 44 px) wider than it on purpose
  const icon = [".icon-btn", ".chip-btn.icon-only", ".thumb-remove",
    ".toast > button", ".flash .pick"].join(", ");
  for (const el of document.querySelectorAll("button, .chip, .badge, summary, h2, h3, label")) {
    if (el.matches(icon)) continue;
    if (el.getBoundingClientRect().width && el.scrollWidth > el.clientWidth + 2) found.push(el.innerText.trim());
  }
  const canvas = document.createElement("canvas").getContext("2d");
  for (const el of document.querySelectorAll("input[placeholder]")) {
    if (!el.getBoundingClientRect().width || el.value) continue;
    const style = getComputedStyle(el);
    canvas.font = style.font;
    const room = el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    if (canvas.measureText(el.placeholder).width > room + 1) found.push(el.placeholder);
  }
  return [...new Set(found)];
}"""


def pdf(pages: int) -> bytes:
    """A PDF of `pages` A4 pages, each of its own colour."""
    import io

    from PIL import Image

    images = [Image.new("RGB", (595, 842), (40 * n % 255, 90, 160)) for n in range(pages)]
    out = io.BytesIO()
    images[0].save(out, "PDF", save_all=True, append_images=images[1:])
    return out.getvalue()


def text_pdf(browser) -> bytes:
    """A real text PDF (a lesson printed by the browser), not a picture of one."""
    context = browser.new_context()
    try:
        page = context.new_page()
        page.set_content("<h1>La Révolution française</h1><p>En 1789, le peuple de Paris prend la Bastille.</p>")
        return page.pdf()
    finally:
        context.close()


def add_pdf_pages(page, count: int) -> None:
    """A PDF of several pages chosen: its pages seen in the picker, all ticked, added."""
    sheet = page.locator(".sheet", has=page.locator(".pdf-pages"))
    sheet.get_by_role("button", name=f"Ajouter {count} pages").click()
    sync_api.expect(sheet).to_be_hidden()


def add_photo(page, buffer: bytes) -> None:
    page.locator('input[type=file][accept="image/*"][multiple]:not([capture])').set_input_files(
        {"name": "page.png", "mimeType": "image/png", "buffer": buffer}
    )
    sync_api.expect(page.locator(".thumb img")).to_have_count(1)


def add_text_pdf(page, browser) -> None:
    page.locator("input[type=file][accept*=pdf]").set_input_files(
        {"name": "cours.pdf", "mimeType": "application/pdf", "buffer": text_pdf(browser)}
    )
    sync_api.expect(page.locator(".thumb img")).to_have_count(1)


CROP_BUTTON = "Recadrer la page"
HIDE_BUTTON = "Noircir une partie de la page (un nom…)"


def open_hide(page, crop: bool = False):
    """The first photo's editor, open: from the viewer (a tap on the page; the viewer left
    open under it, close_viewer then), by its 🖍️ (blacking out) or, `crop`, its crop button."""
    viewer = page.locator(".viewer")
    if not viewer.is_visible():
        page.locator(".strip .thumb img").first.click()
    viewer.get_by_role("button", name=CROP_BUTTON if crop else HIDE_BUTTON, exact=True).click()
    editor = page.locator(".hide-editor")
    sync_api.expect(editor).to_be_visible()
    return editor


def close_viewer(page):
    """The viewer (and the page shown in it) closed: the page under it reachable again."""
    page.locator(".viewer").get_by_role("button", name="Fermer").click()
    sync_api.expect(page.locator(".viewer")).to_be_hidden()


def stroke(page, y: float) -> None:
    """A stroke across the open editor's photo, at `y` of its height."""
    box = page.locator(".hide-editor canvas").bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.1, box["y"] + box["height"] * y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * 0.9, box["y"] + box["height"] * y, steps=8)
    page.mouse.up()


def crop_corner(page, corner: str, dx: float, dy: float) -> None:
    """The open editor in "Recadrer", its frame's `corner` ("nw", "ne", "sw", "se") dragged by
    (`dx`, `dy`), fractions of the photo."""
    editor = page.locator(".hide-editor")
    editor.get_by_role("button", name="Recadrer", exact=True).click()
    handle = page.locator(f".hide-stage .crop-handle.{corner}")
    sync_api.expect(handle).to_be_visible()
    stage = page.locator(".hide-stage").bounding_box()
    handle = handle.bounding_box()
    x, y = handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + stage["width"] * dx, y + stage["height"] * dy, steps=6)
    page.mouse.up()


def crop_box(page) -> list[float]:
    """The open editor's crop frame, fractions of the photo."""
    return page.evaluate("Alpine.$data(document.querySelector('[x-data]')).hiding.box")


def halves() -> bytes:
    """A 600 × 800 photo, its left half red, its right half blue (PNG)."""
    image = PILImage.new("RGB", (600, 800), "red")
    image.paste((0, 0, 255), (300, 0, 600, 800))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def photo_sent(page, lesson_id: str, n: int = 1):
    """A saved lesson's photo, as the server keeps it (RGB)."""
    return PILImage.open(io.BytesIO(page.request.get(f"/api/lessons/{lesson_id}/photos/{n}").body())).convert("RGB")


def generate_from_photos(page, prompt: str) -> dict:
    """A lesson from the photos added and a free prompt: the saved lesson."""
    page.locator(".chip").first.click()  # the free prompt
    page.locator("textarea[x-ref=promptText]").fill(prompt)
    page.get_by_role("button", name="✨ Générer les cartes").click()
    page.locator(".flash").first.wait_for()
    (summary,) = lessons(page)
    return lesson(page, summary["id"])


def photo_not_sent(page, i: int = 0, mode: str = "L"):
    """A photo not sent yet, as it would be sent (its blob in the page), in grey levels (or `mode`)."""
    data = page.evaluate(
        """async (i) => {
            const blob = Alpine.$data(document.querySelector('[x-data]')).photos[i].blob;
            const bytes = new Uint8Array(await blob.arrayBuffer());
            let s = "";
            for (const b of bytes) s += String.fromCharCode(b);
            return btoa(s);
        }""",
        i,
    )
    return PILImage.open(io.BytesIO(base64.b64decode(data))).convert(mode)


def editor_pixel(page, x: float, y: float) -> int:
    """The open editor's canvas at (`x`, `y`) of its size, in grey level."""
    return page.evaluate(
        """([x, y]) => {
            const c = document.querySelector('.hide-editor canvas');
            const at = [Math.floor(c.width * x), Math.floor(c.height * y)];
            const [r, g, b] = c.getContext('2d').getImageData(...at, 1, 1).data;
            return Math.round((r + g + b) / 3);
        }""",
        [x, y],
    )


PDF_NOTICE = re.compile("^Sur une page de PDF, son texte n'est alors pas envoyé")


def android_settings(page, account):
    """The Android app's settings page (its own files, then static/), its account as given."""
    roots = [Path("android/app/src/main/assets/page"), Path("static")]

    def files(route):
        name = route.request.url.split("/android/", 1)[1].split("?")[0]
        found = next((root / name for root in roots if (root / name).is_file()), None)
        if found:
            route.fulfill(path=found)
        else:
            route.fulfill(status=404)

    page.route("**/android/**", files)
    page.route("**/api/admin/**", lambda route: route.fulfill(json={}))
    settings = {
        "relay": "",
        "relays": {"real": ""},
        "key": "nts_…abcd",
        "has_key": True,
        "instructions": "",
        "fun_facts": True,
    }
    settings |= {"helps": True, "pictures": True, "tts_rate": "-10%", "voices": {}, "version": "1.1.0", "mode": "phone"}
    page.route("**/api/admin/settings", lambda route: route.fulfill(json=settings))
    page.route("**/api/admin/subscription", lambda route: route.fulfill(json={"offers": [], "trial": False}))
    page.route("**/api/admin/account", lambda route: route.fulfill(json=account))
    page.goto("/android/admin.html")


def reopen(page) -> None:
    """The page loaded again, its lesson opened from the list, once it is: the page reopens
    the lesson it had open as it loads (its draft), and the click opens it again; a test that
    went on as soon as the first had shown met the second over it (a lesson seen sent again,
    its "Add to Anki" gone: test_sent_but_its_notes_gone_from_anki_to_add_again, on CI)."""
    page.reload()
    page.get_by_role("button", name="Leçons", exact=True).click()
    page.locator(".lesson-list .lesson").first.click()
    settled(page)


def drop(page, target, files: list[tuple[str, str, bytes]]) -> None:
    """Files dragged from the computer and let go on `target` (a locator), as a browser does it."""
    payload = [{"name": n, "type": t, "data": base64.b64encode(b).decode()} for n, t, b in files]
    target.evaluate(
        """(el, files) => {
            const data = new DataTransfer();
            for (const f of files) {
                const bytes = Uint8Array.from(atob(f.data), (c) => c.charCodeAt(0));
                data.items.add(new File([bytes], f.name, { type: f.type }));
            }
            for (const type of ["dragenter", "dragover", "drop"]) {
                el.dispatchEvent(new DragEvent(type, { dataTransfer: data, bubbles: true, cancelable: true }));
            }
        }""",
        payload,
    )
