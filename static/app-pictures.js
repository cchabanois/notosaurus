// The pictures of the open lesson's cards ("front: the picture of the word"): drawn, found
// among free pictures, the user's own photo; where each comes from.
// Methods of the page's Alpine component (app.js), as `this`.

// A card's picture fields, as the server tells them (core's pictures.READY): its answer to a
// card's picture, a "ready" step, a lesson's cards (takePicture)
const READY = ["picture", "picture_source", "figure", "figure_kind", "picture_prompt", "picture_search", "picture_on_back"];
// What a card's picture is drawn from: its description and its family (core's pictures.DESCRIBED)
const DESCRIBED = ["figure", "figure_kind", "picture_prompt"];
// The free pictures' sources, as their credit line says them
const SOURCE_NAMES = { commons: "Wikimedia Commons", openverse: "Openverse", pixabay: "Pixabay" };
// A whole card's text the server takes as a search's context (relay_api.MAX_CARD): a card has
// no length limit of its own, so a longer one is cut to it, "…" last, never refused
const MAX_CARD = 4000;
// A figure's code drawn once nothing was typed for this long
const CODE_PAUSE_MS = 1000;

// What a card's picture is drawn from, to compare: a card described anew (corrected) while its
// picture was drawn doesn't take the drawing of what it said before
function describedAs(card) {
  return JSON.stringify(DESCRIBED.map((field) => card[field] ?? ""));
}

// The credit under a free picture whose licence asks for one (CC BY, CC BY-SA), as its Anki
// note shows it (picture_credit.credit_html): its author, its licence and where it was found,
// each with its page (an http: or https: one); null when none is due
function pictureCredit(card) {
  const origin = card?.picture_source;
  const author = (origin?.author ?? "").trim();
  if (!origin || !author || !(origin.licence ?? "").startsWith("CC BY")) return null;
  const web = (url) => (/^https?:\/\//i.test(url ?? "") ? url : "");
  return {
    author,
    licence: origin.licence,
    licenceUrl: web(origin.licence_url),
    site: SOURCE_NAMES[origin.source] ?? origin.source,
    page: web(origin.page),
  };
}

// A card whose picture is still to be made: it says what to show (a picture_prompt or a
// figure) and has none; a sentence with gaps' too (the computer's pictures.needs_picture, the
// phone's Pictures.needsPicture: core/shared-cases.json's needs_picture)
function needsPicture(card) {
  return Boolean((card.picture_prompt?.trim() || card.figure?.trim()) && !card.picture);
}

// A card's picture fields as they are, each as JSON (to tell those changed since: takeDrawn)
function pictureFieldsOf(card) {
  return Object.fromEntries(READY.map((field) => [field, JSON.stringify(card[field] ?? null)]));
}

// `text` cut to `max` characters, "…" last when it was longer, never half a character (as the
// phone's Pictures.cut and the computer's PictureSearch)
function cutText(text, max = MAX_CARD) {
  if (text.length <= max) return text;
  const kept = text.slice(0, max - 1);
  const last = kept.charCodeAt(kept.length - 1);
  return (last >= 0xd800 && last <= 0xdbff ? kept.slice(0, -1) : kept) + "…";
}

const picturesPart = {
  pictureUrl(card) {
    return `/api/lessons/${this.lessonId}/pictures/${card.picture}`;
  },

  // A card's picture panel: what it should show (its own description; empty when it has
  // none: the AI then decides from the card), draw, find, the user's own photo, or none.
  // The card's picture touched: in the card edited, its page full screen (what it shows, where it
  // comes from, changed, a photo of one's own, none), as a diagram's is, until « Terminé »;
  // elsewhere (a lesson read only), only shown large. A card without one: ⋯ → its page.
  // Each visit begins afresh: nothing an earlier one left to choose (forgetMade)
  openPicture(card) {
    if (!this.isEditing(card) || !this.lessonId) return this.openViewer([this.pictureUrl(card)], 0, card);
    card._menu = false;
    this.forgetMade(card);
    card._subject = card.figure || card.picture_prompt || "";
    // Its figure's code left being edited: still there, but for another drawing than it corrects
    if (card._code && card._code.picture !== card.picture) card._code = null;
    this.pictureOpen = card.key;
  },

  // --- A figure's Typst corrected by hand: drawn as it is, no AI asked, free ------------

  // The card's figure has a Typst to correct (the core's pictures.editable_source): not one
  // drawn as SVG or in panels, nor before what it was drawn from was kept
  editableCode(card) {
    const origin = card.picture_source;
    return this.drawnFigure(card) && origin?.engine === "typst" && origin.sources?.length === 1
      && Boolean(card.figure_kind) && !this.off("figures.edit");
  },

  codeUrl(card) {
    return `/api/lessons/${this.lessonId}/cards/${card.id}/picture/code`;
  },

  // "✏️ Edit the code": its Typst, shown in place of the description and the buttons until
  // saved or cancelled. `was`: as kept; `svg`: the last drawing it gave (the card's own until
  // then); `error`: what Typst said of it as written now
  async editCode(card) {
    this.error = "";
    try {
      await this.saveUnsaved();  // the server must know the card
      const { typst } = await (await api(this.codeUrl(card))).json();
      card._code = { typst, was: typst, picture: card.picture, svg: "", notes: [], error: "", drawn: typst, busy: false, saving: false };
    } catch (e) {
      this.error = e.message;
    }
  },

  codeChanged(card) {
    return Boolean(card._code) && card._code.typst.trim() !== card._code.was.trim();
  },

  // Typed: drawn after a pause
  codeTyped(card) {
    const code = card._code;
    clearTimeout(code.timer);
    code.timer = setTimeout(() => this.drawCode(card), CODE_PAUSE_MS);
  },

  // The code as written now, drawn: one at a time, again at once when it changed meanwhile. It
  // can't be: the last drawing stays, what Typst said under it
  async drawCode(card) {
    const code = card._code;
    if (!code || code.busy || code.saving) return;
    code.busy = true;
    try {
      while (card._code === code && !code.saving && code.drawn !== code.typst) {
        const typst = code.typst;
        try {
          const res = await api(this.codeUrl(card), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ typst }),
          });
          Object.assign(code, await res.json(), { error: "" });
        } catch (e) {
          code.error = e.message;
        }
        code.drawn = typst;
      }
    } finally {
      code.busy = false;
    }
  },

  // The panel's picture: the code's last drawing while it is edited, else the card's own
  shownPicture(card) {
    if (card._code?.svg) return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(card._code.svg)}`;
    return card.picture ? this.pictureUrl(card) : "";
  },

  async saveCode(card) {
    const code = card._code;
    if (code.saving) return;
    clearTimeout(code.timer);
    if (!this.codeChanged(card)) return this.cancelCode(card);
    code.saving = true;
    const res = await this.pictureAction(card, {
      path: "/code",
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ typst: code.typst }),
    });
    if (res) {
      card._code = null;
      return;
    }
    // Refused: still edited, said there (the page's own message is under the panel)
    Object.assign(code, { saving: false, error: this.error, drawn: code.typst });
    this.error = "";
  },

  cancelCode(card) {
    clearTimeout(card._code?.timer);
    card._code = null;
  },

  // Escape: the code's edit given up when nothing was changed (else kept: no change lost by a
  // key), then the panel closed
  escapePicture(card) {
    if (!card._code) this.pictureOpen = "";
    else if (!this.codeChanged(card)) this.cancelCode(card);
  },

  async pictureAction(card, request) {
    await this.saveUnsaved();  // the server must know the card
    card._drawing = true;
    card._check = null;  // about the picture it had
    card._triedQuick = false;  // (redrawFigure sets it again after a quick redraw)
    this.pictureJobs++;
    this.error = "";
    try {
      // Its steps shown on it as they begin (drawing, checked, drawn again…), as the batch's
      const asked = { ...request, headers: { ...(request.headers ?? {}), Accept: "application/x-ndjson" } };
      const res = await resultAsItComes(
        await api(`/api/lessons/${this.lessonId}/cards/${card.id}/picture${request.path ?? ""}`, asked),
        (step) => Object.assign(card, { _step: step.step, _problem: step.problem ?? "", _first: step.first ?? "" }),
      );
      if (!res) return null;  // cancelled: the card as it was
      this.takePicture(card, res.card);
      return res;
    } catch (e) {
      this.error = e.message;
      return null;
    } finally {
      Object.assign(card, { _drawing: false, _step: "", _problem: "", _first: "" });
      this.pictureJobs--;
    }
  },

  // A card's picture fields taken from the server's (`from`): one an older server leaves out
  // kept as the card has it; no picture_source said, where it comes from isn't known. A
  // picture again: what a correction replaced done with (replacedPicture)
  takePicture(card, from) {
    for (const field of READY) card[field] = from[field] ?? (field === "picture_source" ? null : card[field]);
    card.figure_kind ??= "";
    card.picture_search ??= "";
    if (card.picture) card._replaced = null;
  },

  // "✨ Image", the cheapest first: the AI decides from what was written (any language; none:
  // the card); a figure is drawn (cheap). A picture: free ones looked for, sorted by the AI;
  // one fits, it is the card's; several, the user picks (the AI's choice first); none, the
  // user is asked before the image model draws one (it costs). A figure the AI turns into a
  // picture: the card keeps its figure until a picture replaces it (the search given up, it
  // is still the figure), the picture's fields kept in `_decided`, sent with the one chosen.
  // A figure a correction replaced, not drawn again since (its automatic drawing failed, or
  // not done yet): drawn again from it (`previous`, as drawPictures'), until one is drawn
  async makePicture(card) {
    this.forgetMade(card);
    const had = card.picture_source?.page ?? "";  // "Change": not the one it has
    const replaced = this.pictureReplaced(card);
    const previous = replaced?.previous ? { previous: replaced.previous } : {};
    const res = await this.pictureAction(card, {
      path: "/make",
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject: card._subject ?? null, ...previous }),
    });
    if (!res) return;
    card._decided = res.decided ?? null;
    card._madeFor = describedAs(card);  // what it was decided for (madeStill)
    // Decided for a figure, from nothing written (a figure stays one when it is): left as it
    // was, the card still the figure (written, the picture's description would be drawn as one)
    if (!card._decided) card._subject = card.figure || card.picture_prompt;
    if (!res.search) return;  // a figure: drawn
    if (!this.off("pictures.search")) await this.searchPictures(card, res.search);
    const found = (card._found ?? []).filter((f) => !had || f.page !== had);
    if (found.length === 1) return this.chooseFound(card, found[0]);
    card._found = found.length ? found : null;
    if (!found.length) {
      if (this.off("pictures.draw")) this.error = t("app.pictures.none");
      else card._ask = true;
    }
  },

  // The user said yes: drawn by the image model (a figure: drawn again)
  // (asked about what the card no longer says: nothing drawn, the question gone)
  async drawPicture(card) {
    card._ask = false;
    if (!this.madeStill(card)) return;
    const decided = this.pendingPicture(card);
    const res = await this.pictureAction(card, card._decided
      ? { path: "/draw", method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(decided) }
      : { path: "/draw", method: "POST" });
    if (res) this.chosenMade(card);
  },

  // The picture makePicture decided for a figure, still to be chosen: sent with the one chosen
  // (found, drawn, one's own), the figure then replaced; {} when there is none (or it was
  // decided for what the card no longer says: madeStill)
  pendingPicture(card) {
    return this.madeStill(card) && card._decided ? { decided: card._decided } : {};
  },

  // What makePicture left to choose from (the picture decided for a figure, the free pictures
  // found, the question whether to draw one): forgotten, offered again by "✨ Image" only
  forgetMade(card) {
    Object.assign(card, { _decided: null, _found: null, _ask: false, _madeFor: "" });
  },

  // What makePicture left is still for the card as it says now (or it left nothing): described
  // anew since (by hand, by a correction), forgotten, false (never a decision sent for what it
  // no longer says)
  madeStill(card) {
    if (!card._madeFor || card._madeFor === describedAs(card)) return true;
    this.forgetMade(card);
    return false;
  },

  // A picture chosen with what makePicture decided: the decision done with, the pictures
  // found still to pick from, for the card as it now says
  chosenMade(card) {
    Object.assign(card, { _decided: null, _madeFor: card._madeFor && describedAs(card) });
  },

  // "🔍 Check": the figure looked at by the AI against its description, on demand (never on
  // its own: a figure is drawn at once); something wrong, the user decides to draw it again
  async checkFigure(card) {
    Object.assign(card, { _check: null, _checking: true });
    this.error = "";
    try {
      const res = await api(`/api/lessons/${this.lessonId}/cards/${card.id}/picture/check`, { method: "POST" });
      card._check = await res.json();
    } catch (e) {
      this.error = e.message;
    } finally {
      card._checking = false;
    }
  },

  // Drawn again, told what the check found: quickly first (told the problem, it mostly gets
  // it right, four times faster), with the model's thinking from then on when found wrong
  // again; the figure it replaces shown faded meanwhile
  async redrawFigure(card) {
    const problem = card._check?.problem ?? "";
    const careful = Boolean(card._triedQuick) && !this.off("ai.careful");
    this.forgetMade(card);  // the figure kept: no picture decided in its place
    Object.assign(card, { _check: null, _replaced: { notFromLesson: false, previous: null, ...card._replaced, url: this.pictureUrl(card) } });
    try {
      const res = await this.pictureAction(card, {
        path: "/draw",
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ problem, careful }),
      });
      if (res) card._triedQuick = true;  // a careful one too: once thinking was paid for, never less
    } finally {
      this.replacedShown(card);
    }
  },

  // What a picture drawn by the image model costs, about (for `count` of them): "" when unknown
  drawingCost(count = 1) {
    if (this.drawingCredits) return t("app.pictures.costCredits", { count: this.drawingCredits * count });
    if (this.drawingUsd) return t("app.pictures.costUsd", { amount: (this.drawingUsd * count).toFixed(2) });
    return "";
  },

  async uploadPicture(card, event) {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    const body = new FormData();
    body.append("photo", await resize(file), "photo.jpg");
    const { decided } = this.pendingPicture(card);
    if (decided) body.append("decided", JSON.stringify(decided));
    const res = await this.pictureAction(card, { method: "POST", body });
    if (res) this.chosenMade(card);
    return res;
  },

  // Free pictures of the card's picture (its description, its search words: makePicture),
  // sorted by the AI, each source's as it answers (previews come as data)
  async searchPictures(card, words = "") {
    if (card._searching) return;
    const whole = `${(card.front ?? "").trim()} → ${(card.back ?? "").trim()}`;
    const context = cutText(whole);  // a long card's still searched
    const subject = (card.picture_prompt?.trim() || card._subject?.trim() || whole).slice(0, 200);
    card._searching = true;
    card._found = [];  // each source's, as it answers
    this.error = "";
    try {
      const res = await api("/api/pictures/search", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" },
        body: JSON.stringify({ subject, context, words }),
      });
      if (!(res.headers.get("Content-Type") ?? "").includes("ndjson")) {
        card._found = (await res.json()).results;
        return;
      }
      for await (const item of ndjsonItems(res)) {
        if (item.error) throw itemError(item.error);
        if (item.found) card._found = [...card._found, ...item.found];
      }
    } catch (e) {
      this.error = e.message;
    } finally {
      card._searching = false;
    }
  },

  // Where the card's picture comes from, said in its panel ("" when it isn't known)
  pictureSourceText(card) {
    const origin = card.picture_source;
    if (!origin) return "";
    if (origin.source === "photo") return t("app.pictures.sourcePhoto");
    if (origin.source === "lesson") return t("app.pictures.sourceLesson");
    if (origin.source === "drawn") return origin.model ? t("app.pictures.sourceDrawnBy", { model: origin.model }) : t("app.pictures.sourceDrawn");
    const source = SOURCE_NAMES[origin.source] ?? origin.source;
    if (origin.author) return t("app.pictures.sourceFoundBy", { source, licence: origin.licence, author: origin.author });
    return t("app.pictures.sourceFound", { source, licence: origin.licence });
  },

  pictureCredit(card) {
    return pictureCredit(card);
  },

  // The picture's page at its source, as a link: an http: or https: address only (a lesson
  // imported or shared could hold anything there: javascript:, data:…); a free picture's page
  // may be an http: one, its licence's credit links to it
  pictureSourcePage(card) {
    const page = card?.picture_source?.page ?? "";
    return /^https?:\/\//i.test(page) ? page : "";
  },

  // What the figures are drawn with, each with its licence and its page: the relay's on the
  // phone, the computer's own there (/api/credits); a package added is credited without a
  // new app
  async loadCredits() {
    try {
      this.credits = await (await api("/api/credits")).json();
    } catch {}  // the default links below
  },

  // What a figure was drawn with, credited with a link to each project's page: Typst and
  // its packages (picture_source.made_with: "ctz-euclide 0.3.0"), their pages as the credits
  // give them (the maps' data is no Typst package); [] for an SVG one
  figureCredits(card) {
    return (card?.picture_source?.made_with ?? []).map((item) => {
      const [name, version = ""] = item.split(" ");
      const known = this.credits.find((c) => c.name === name && c.version === version)
        ?? this.credits.find((c) => c.name === name);
      const url = known?.url ?? (name === "Typst" ? "https://typst.app" : `https://typst.app/universe/package/${name}`);
      return { name, version, url };
    });
  },

  // What a figure couldn't draw as asked (picture_source.notes), said: the places a map left
  // out (not in the atlas), a color it couldn't take; "" when nothing (a key or an icon the AI
  // got wrong: nothing the user can do about it)
  figureNotes(card) {
    const left = ((card?._code?.svg ? card._code.notes : card?.picture_source?.notes) ?? []).filter((n) => n.code === "left_out");
    const names = (kinds) => [...new Set(left.filter((n) => kinds(n.kind)).map((n) => n.name))].join(", ");
    const places = names((kind) => !["color", "key", "icon"].includes(kind));
    const colors = names((kind) => kind === "color");
    return [
      places && t("app.pictures.notePlaces", { names: places }),
      colors && t("app.pictures.noteColor", { names: colors }),
    ].filter(Boolean).join(" ");
  },

  // A figure's credit line, before its projects' links: who drew it
  figureCreditText(card) {
    return t("app.pictures.madeWith", { model: card?.picture_source?.model || "AI" });
  },

  // The sources of the pictures found, as their credit line says them
  foundSources(card) {
    return [...new Set((card._found ?? []).map((f) => SOURCE_NAMES[f.source]))].join(", ");
  },

  // (found for what the card no longer says: none chosen, the pictures gone)
  async chooseFound(card, found) {
    if (!this.madeStill(card)) return;
    const res = await this.pictureAction(card, {
      path: "/found",
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: found.source, id: found.id, ...this.pendingPicture(card) }),
    });
    if (res) this.chosenMade(card);
    if (card.picture) card._found = null;
  },

  // Removed by the user: none to replace any more, the next one drawn as any (the lesson's too)
  async removePicture(card) {
    const res = await this.pictureAction(card, { method: "DELETE" });
    if (res) card._replaced = null;
    return res;
  },

  // The open lesson's pictures are being drawn (not another's, left while they were)
  drawingHere() {
    return this.drawingLessons.includes(this.lessonId);
  },

  // A card's picture shown on this side (`onBack`: with its answer), as it says: there, or
  // being made (asked for, and this lesson's being drawn)
  pictureShown(card, onBack) {
    return Boolean(card.picture_on_back) === onBack
      && Boolean(card.picture || card._drawing || ((card.picture_prompt || card.figure) && this.drawingHere()));
  },

  // The pictures the cards ask for: figures drawn, free pictures found; those none fits are
  // drawn by the image model only when the user says yes (`draw`: the banner's "Draw them")
  // One drawing at a time for a lesson (two drew the same cards, each paid): asked while one
  // runs, done again once it ends (a card a correction added meanwhile)
  async drawPictures(draw = false) {
    if (this.readOnly() || !this.cards.some(needsPicture)) return;
    const lessonId = this.lessonId;
    if (this.drawingLessons.includes(lessonId)) {
      this.drawLater[lessonId] = Boolean(this.drawLater[lessonId] || draw);
      return;
    }
    // Drawing from now on, before the save: a send waiting for the pictures (picturesDone)
    // never sees none drawn meanwhile (a drawing asked again once one ends: drawLater)
    this.drawingLessons.push(lessonId);
    this.toDraw = [];
    try {
      await this.saveUnsaved();
      // What each card is drawn from: one corrected meanwhile left to be drawn again as it says
      // now (drawLater: its correction asked for it), not given the drawing of what it said before
      const drawnFrom = new Map(this.cards.map((c) => [c.id, describedAs(c)]));
      const began = new Map(this.cards.map((c) => [c.id, pictureFieldsOf(c)]));
      const res = await this.pictureSteps(lessonId, drawnFrom, began, await api(`/api/lessons/${lessonId}/pictures`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" },
        // A card whose picture a correction replaced: not the lesson's drawing again; its figure
        // drawn again from the one it had (previousFigure)
        body: JSON.stringify({
          draw,
          not_from_lesson: this.cards.filter((c) => this.pictureReplaced(c)?.notFromLesson).map((c) => c.id),
          previous: Object.fromEntries(this.cards.filter((c) => this.pictureReplaced(c)?.previous)
            .map((c) => [c.id, c._replaced.previous])),
        }),
      }));
      // Cancelled (nothing drawn: the cards as they were), or another lesson opened meanwhile
      if (!res || this.lessonId !== lessonId) return;
      // With where each comes from: the next save would drop it otherwise
      const drawn = new Map(res.lesson.cards.map((c) => [c.id, c]));
      this.cards.forEach((c) => {
        const made = drawn.get(c.id);
        if (!c.picture && made?.picture && drawnFrom.get(c.id) === describedAs(c)) this.takeDrawn(c, made, began.get(c.id));
      });
      this.toDraw = res.to_draw ?? [];
      if (res.failures) {
        this.error = t("app.pictures.failed", { count: res.failures }) + (res.error ? ` ${errorMessage(res.error)}` : "");
      }
    } catch (e) {
      this.error = e.message;
    } finally {
      this.drawingLessons.splice(this.drawingLessons.indexOf(lessonId), 1);
      const later = this.drawLater[lessonId];
      delete this.drawLater[lessonId];
      if (this.lessonId === lessonId) {
        // (the one replaced shown until then; one drawn again on its own, by redrawFigure, its own)
        this.cards.forEach((c) => {
          Object.assign(c, { _step: "", _problem: "", _first: "" });
          if (!c._drawing) this.replacedShown(c);
        });
        if (later !== undefined) this.drawPictures(later);
      }
    }
  },

  // A picture drawn with the lesson's (`from`) taken into its card, but for the fields the user
  // changed since the drawing began (`began`: as they were then; where it shows, switched on
  // its page meanwhile), kept as they are now: the drawing's are the card's as it began
  takeDrawn(card, from, began) {
    const changed = READY.filter((field) => began && JSON.stringify(card[field] ?? null) !== began[field]);
    const own = Object.fromEntries(changed.map((field) => [field, card[field]]));
    this.takePicture(card, from);
    Object.assign(card, own);
  },

  // What a correction leaves of a card's picture it replaced (`old`, the card as it was; `card`,
  // as corrected), its card._replaced until it has a picture again (or the user removes it):
  // its old one shown faded while it is drawn (`url`), not the lesson's drawing again
  // (`notFromLesson`), a figure drawn again from the one it had (`previous`: previousFigure).
  // Corrected again before then (`old` still waiting for it): still not the lesson's, its figure
  // still drawn from the one it had. Null when it replaced none (a picture removed, nothing to
  // draw in its place, is no picture replaced)
  replacedPicture(old, card) {
    if (card.picture) return null;
    if (old.picture) {
      if (!card.figure && !card.picture_prompt) return null;
      return { url: this.pictureUrl(old), notFromLesson: true, previous: this.previousFigure(old, card) };
    }
    const still = this.pictureReplaced(old);
    if (!still?.notFromLesson && !still?.previous) return null;
    return { url: still.url, notFromLesson: still.notFromLesson, previous: card.figure ? still.previous : null };
  },

  // What a correction replaced of a card still waiting for its picture (replacedPicture), or
  // null: none once it has one
  pictureReplaced(card) {
    return (!card.picture && card._replaced) || null;
  },

  // The picture a card's new one replaces no longer shown (its drawing over): what else it says
  // kept while the card still waits for one
  replacedShown(card) {
    const replaced = this.pictureReplaced(card);
    card._replaced = replaced && (replaced.notFromLesson || replaced.previous) ? { ...replaced, url: "" } : null;
  },

  // The figure a correction replaced on a card (`old`, the card as it was), to draw the new one
  // from: where it came from (its sources, kept beside it until pruned) and its family; what the
  // correction asks changed, the rest kept. None when it had no sources (drawn anew)
  previousFigure(old, card) {
    if (!old?.figure || !card.figure || !old.picture_source?.sources?.length) return null;
    return { source: old.picture_source, kind: old.figure_kind ?? "" };
  },

  // The pictures' answer, each card's steps shown on it as they begin (resultAsItComes): a
  // figure drawn, checked, redrawn when wrong (its first one shown meanwhile, faded); a
  // picture looked for, drawn. Null when it was cancelled. `drawnFrom`: what each card was
  // drawn from (describedAs); a card described anew since doesn't take its drawing. `began`:
  // each card's picture fields as the drawing began (takeDrawn)
  pictureSteps(lessonId, drawnFrom, began, res) {
    return resultAsItComes(res, (step, item) => {
      const card = this.lessonId === lessonId && this.cards.find((c) => c.id === item.card);
      if (!card) return;
      if (step === "ready") {  // its picture, shown at once: not when the others are done
        if (!card.picture && drawnFrom.get(card.id) === describedAs(card)) {
          this.takeDrawn(card, item, began.get(card.id));
        }
        Object.assign(card, { _step: "", _problem: "", _first: "" });
      } else Object.assign(card, { _step: step, _problem: item.problem ?? "", _first: item.first ?? "" });
    });
  },

  // What a card's picture is being made by, on it ("drawing…", "checked…", "drawn again…")
  pictureStepText(card) {
    const figure = Boolean(card.figure);
    const key = {
      deciding: "deciding", searching: "searching", checking: "checking", redrawing: "redrawing", lesson: "lesson",
      drawing: figure ? "drawingFigure" : "drawing",
    }[card._step];
    if (key) return t(`app.pictures.steps.${key}`);
    // Others already under way, not this one: its turn to come (a few at a time)
    if (!card._drawing && this.drawingHere() && this.cards.some((c) => c._step)) return t("app.pictures.steps.waiting");
    return t(figure ? "app.pictures.drawingFigure" : "app.pictures.drawing");
  },

  // Roughly how long, in seconds: a figure quick then checked; drawn again with thinking, longer
  pictureExpected(card) {
    if (card._step === "redrawing") return 40;
    return card.figure ? 10 : 15;
  },

  // The card's picture is its figure as drawn (an SVG): checked against its description, drawn
  // again when wrong. Any other (a photo found, drawn by the image model, the user's, even in a
  // figure's place): checked against its card, another one picked when wrong
  drawnFigure(card) {
    return Boolean(card.figure && card.picture?.endsWith(".svg"));
  },

  // The figure found wrong, shown faded while it's drawn again (never kept): the one being
  // replaced (redrawFigure), or a first one the server sent
  firstFigureUrl(card) {
    if (card._replaced?.url) return card._replaced.url;
    return card._first ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(card._first)}` : "";
  },
};
