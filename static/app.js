const MAX_SIDE = 1600;   // px: enough to read a page, light to upload
const JPEG_QUALITY = 0.85;
const LAST_PROMPT = "notosaurus.prompt";

// Case- and accent-insensitive form, for search.
const normalize = (text) => text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

// The page's requests in flight (api()): the page tests wait for none left before the next test
let apiInFlight = 0;

async function api(path, options = {}) {
  apiInFlight++;
  try {
    // The server uses the page's language for default prompts and AI summaries.
    const headers = { "X-Notosaurus-Lang": I18N.lang, ...options.headers };
    const res = await fetch(path, { ...options, headers });
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).detail ?? detail; } catch {}
      const error = new Error(errorMessage(detail));
      Object.assign(error, { status: res.status, detail });
      throw error;
    }
    return res;
  } finally {
    apiInFlight--;
  }
}

// The JSON items of an answer written as it comes (application/x-ndjson, one per line)
async function* ndjsonItems(res) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
    let end;
    while ((end = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, end).trim();
      buffer = buffer.slice(end + 1);
      if (line) yield JSON.parse(line);
    }
    if (done) return;
  }
}

function itemError(error) {
  return Object.assign(new Error(errorMessage(error)), { detail: error });
}

// A lesson made as the AI writes it (application/x-ndjson, one JSON per line): each
// card told to `onCard` as it comes (null: start again), then the lesson; null when
// it was cancelled. A server that answers all at once (the Android app's): its lesson.
async function lessonAsItComes(res, onCard, onStep = () => {}) {
  if (!(res.headers.get("Content-Type") ?? "").includes("ndjson")) return res.json();
  for await (const item of ndjsonItems(res)) {
    if (item.lesson) return item.lesson;
    if (item.cancelled) return null;
    if (item.error) throw itemError(item.error);
    if (item.step) onStep(item.step);  // what the AI is at: slow, the fallback model, the figures
    else onCard(item.card ?? null);
  }
  throw new Error(t("errors.unreachable"));
}

// An answer told as it comes (application/x-ndjson): each step to `onStep` (what the AI is
// at; a send's or a picture's, the whole line as second argument: its count, its card), then
// its {"result"}; null when it was cancelled. A server answering all at once (an older
// one): its answer
async function resultAsItComes(res, onStep = () => {}) {
  if (!(res.headers.get("Content-Type") ?? "").includes("ndjson")) return res.json();
  for await (const item of ndjsonItems(res)) {
    if (item.result) return item.result;
    if (item.cancelled) return null;
    if (item.error) throw itemError(item.error);
    if (item.step) onStep(item.step, item);
  }
  throw new Error(t("errors.unreachable"));
}

// The id of the AI's work the page may cancel ("Cancel": /api/generations/{job}/cancel); not
// crypto.randomUUID: a phone opens the page over plain http
function newJob() {
  return Math.random().toString(36).slice(2) + Date.now().toString(36);
}

async function cancelJob(job) {
  try {
    await api(`/api/generations/${encodeURIComponent(job)}/cancel`, { method: "POST" });
  } catch {}  // gone already: its answer comes anyway
}

// A card's text as it shows while it is being made: the gaps' words, not their syntax
function plainCardText(text) {
  return (text ?? "").replace(/\{\{c\d+::(.*?)(::[^}]*)?\}\}/g, "[$1]");
}

// The words every text begins with ("Quelle est la figure de style" when every card
// asks it): "" for a single text, or when one is nothing but those words; a quote or a
// bracket opening stays with what it opens
function sharedStart(texts) {
  if (texts.length < 2) return "";
  const [first, ...others] = texts.map((text) => text.split(/(\s+)/));
  let end = 0;  // in words and the spaces after them
  while (end + 1 < first.length && !/^[«“‘"'(\[¿¡]/.test(first[end])
    && others.every((words) => words[end] === first[end] && end + 1 < words.length)) end += 2;
  return first.slice(0, end).join("");
}

// Android's back button (MainActivity): what Escape closes, closed (an open sheet, a dialog,
// the viewer: those listening for it on the window, shown); false when none is open, the app
// then going back or closing
window.notosaurusBack = () => {
  const closable = [...document.querySelectorAll("*")].filter((e) =>
    [...e.attributes].some((a) => /^(@|x-on:)keydown\.escape\b.*\.window/.test(a.name)) && e.getClientRects().length > 0);
  if (closable.length) window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  return closable.length > 0;
};

// What the page keeps on this device (i18n.js's kept/keep: the Android app's, else localStorage)
function storage(action, value, key = LAST_PROMPT) {
  if (action === "get") return kept(key);
  keep(key, value);
}
// The licence lapsed: subscribing (again) is what to do (the toast's "Subscribe": errorKind)
const LAPSED = ["relay.trial_ended", "relay.trial_closed", "relay.trial_refused", "relay.subscription_ended", "relay.payment_pending"];
// The network down: the service, or the relay behind it, not reached (cleared back online)
const UNREACHABLE = ["unreachable", "relay.unreachable"];
const NOTICE_CLOSED = "notosaurus.noticeClosed";  // the id of the last notice closed on this device
const CAREFUL = "notosaurus.careful";  // "Careful" chosen over "Quick" (the default), kept on this device
const OPEN_SUBJECTS = "notosaurus.openSubjects";  // subjects opened or closed in the lessons, on this device
const MANY_LESSONS = 8;  // beyond: a search, the recent lessons first, the subjects folded
const RECENT_LESSONS = 3;
const EXAMPLES_HIDDEN = "notosaurus.examplesHidden";  // the example lessons hidden from the lessons (shown again: the app's settings.js)
// For a search: no case, no accents ("lecon" finds "Leçon")
const fold = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase();
const deckParts = (deck) => deck.split("::").map((part) => part.trim()).filter(Boolean);

const RECENT_PROMPTS = 4;  // chips shown before "All"
const SAVE_DELAY = 800;  // ms: save shortly after the last edit
const PROFILE_POLL = 3000;  // ms: follow Anki profile switches (local request, only while visible)

let sounding = null;  // the sound playing (play): stopped when another starts

const formatDate = (iso) =>
  new Date(iso).toLocaleString(I18N.locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

// Formulas: MathJax syntax, \( … \) within text, \[ … \] on their own (as in Anki)
const MATH = /\\\((.+?)\\\)|\\\[(.+?)\\\]/gs;
const HAS_MATH = /\\\(|\\\[/;  // as core/notosaurus_core/tts.py: no read-aloud for these
const CLOZE = /\{\{c\d+::/;  // a gap, as core/notosaurus_core/cards.py: {{c1::1789}}
// Outside formulas: a gap's start ({{c2::) and its end, with an optional hint (::lieu}})
const GAP_START = /\{\{c(\d+)::/g;
const GAP_END = /(?:::[^{}]*?)?\}\}/g;
const escapeHtml = (text) => text.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

let nextKey = 0;
// A card on the page: the lesson's fields (withKey's defaults), `key` (the page's own, stable
// while the card is shown) and fields starting with "_", the page's only: never sent nor saved
// (payload, a correction's `plain`), gone with the card when the lesson is shown again.
//   _state      "new" / "modified" by the last correction (its badge), until it is done with
//   _editing    the field focused ("front", "choice:1"…); _allFields: every field shown to edit
//   _menu       its ⋯ menu open; _subdecks: its subdeck picker ({ fresh }) open
//   _linked     just reached from a link (highlighted a moment)
//   _explain    "Explain" ({ open, blocks, more, loading, error, kept })
//   _fix        "✨ Correct this card"'s field ({ text, busy, blank, job, cancelling })
//   _fixed      what that correction changed ({ summary, before, instruction, quick }), to undo
//   _subject    what its picture page says to show (makePicture's subject)
//   _drawing    its own picture being made (pictureAction); _step, _problem, _first: the step
//               it is at, what a check found wrong, the figure's first try (pictureSteps)
//   _check      what a check found wrong in its picture ({ problem }); _checking: the card's check
//               under way; _right: what the card said when nothing was found (app-check.js);
//               _triedQuick: drawn again quickly once (redrawFigure: with care from then on)
//   _searching  free pictures being looked for; _found: those found to pick from
//   _decided    the picture makePicture decided for a figure, sent with the one chosen
//   _madeFor    what the card said then (madeStill); _ask: whether to have one drawn, asked
//   _replaced   a picture replaced, until the card has one again ({ url, notFromLesson,
//               previous }: replacedPicture)
// The server's settings read (or not): what waits for them (a PDF's pages counted against
// the lesson's room, maxPhotos) waits for this, not for the defaults
let configKnown;
const configRead = new Promise((resolve) => { configKnown = resolve; });
const withKey = (card) =>
  ({ info: "", fun_fact: "", explanation: "", mnemonic: "", choices: [], subdeck: "", tags: [], picture: "", picture_prompt: "", figure: "", picture_on_back: false, doubt: null, ...card, key: nextKey++ });

// A card's stable id (crypto.randomUUID needs HTTPS; getRandomValues doesn't)
const newId = () => [...crypto.getRandomValues(new Uint8Array(6))].map((b) => b.toString(16).padStart(2, "0")).join("");

document.addEventListener("alpine:init", () => {
  // Every sheet slides in and out from the bottom (<aside class="sheet" x-bind="sheet">,
  // css/sheets.css: .sheet-anim, .sheet-down)
  Alpine.bind("sheet", () => ({
    "x-transition:enter": "sheet-anim",
    "x-transition:enter-start": "sheet-down",
    "x-transition:leave": "sheet-anim",
    "x-transition:leave-end": "sheet-down",
  }));
  Alpine.data("notosaurus", () => ({
    photos: [],          // { blob, url, text, sent; when partly hidden: original, mask, pdfText }
    // What the service tells for now (the Android app, loadSwitches): a notice, features off, an update
    switches: { notice: null, disabled: [], update: false, store: "", trial: null },
    noticeClosed: storage("get", undefined, NOTICE_CLOSED),
    prompts: [],
    selectedId: null,
    promptChosen: false,         // a prompt picked (or "Free") by the user: the first load keeps it
    form: { name: "", text: "", deck: "", voice: "", typing: false, dictation: false, dictation_only: false },
    deck: "",
    cards: [],
    reverse: false,
    voice: "",                   // the open lesson's voice (the prompt's may be "auto": form.voice)
    voicesLoaded: 0,             // the voices' languages loaded (voiceLanguages redrawn)
    choosingVoice: false,        // a language picked: its voice asked for
    rate: "",                    // its voice's speed ("-10%"; "": the settings')
    decks: [],                   // existing deck names, for the deck field
    lessonChoice: "",            // what the AI chose to make (prompt "Automatic")
    lessonExported: false,       // already sent to Anki or exported
    sentKey: null,               // what Anki has of it (ankiKey()); null: not known to be up to date
    photosEdited: false,         // photos added or removed since the lesson was shown
    typing: false,               // the answer is typed in Anki
    dictation: false,            // a dictation card: hear the back, type it
    dictationOnly: false,        // with it, that card alone (no front → back card)
    // Quick by default: the AI thinks little, 2 to 4 times faster; "Careful" for a rich lesson
    quick: storage("get", undefined, CAREFUL) !== "1",
    madeQuick: false,  // the open lesson was just made quick: "Careful, again" offered
    coming: [],  // the cards being made, as the AI writes them: shown while waiting
    errorAction: { for: "", kind: "" },  // a button on that error's message ("installAnki", "subscribe")
    generating: "",  // the id of the lesson being made: what "Cancel" stops
    cancelling: false,
    loadingQuick: false,
    loadingPages: 0,      // the pages in the call being made: the waiting card's estimate
    loadingCards: 0,      // the cards a correction writes again: its estimate
    lessons: [],         // saved lesson summaries
    children: [],        // the children's cards (app-children.js): first name, class, decks, instructions
    childId: "",         // the child the next lesson is for (kept on this device)
    allChildren: false,  // the lessons sheet: every child's, not only the chosen one's
    childrenSheet: { open: false, list: [], editing: null, saving: false, error: "" },
    // A card, its explanation or its picture reported (app-report.js); `reportable`: the host relays it
    report: { open: false, card: null, kind: "card", reason: "", comment: "", sending: false, sent: false, error: "" },
    reportable: false,
    lessonId: null,       // open lesson (null = new lesson, not generated yet)
    editing: "",          // the key of the one card edited, "" none (app-cards.js)
    slide: 0,             // the card edited came from ‹ (-1) or › (1), or a swipe: it slides in from that side
    cardTouch: null,      // where a finger went down on the card edited: { x, y } (a swipe to the next one)
    cardWheel: null,      // a touchpad's sideways gesture over the card edited: { dx, done, timer } (to the next one)
    diagramOpen: "",      // the key of the card whose diagram is edited full screen, "" none
    pictureOpen: "",      // the key of the card whose picture is changed full screen, "" none (app-pictures.js)
    peek: "",             // the key of the card beside the edited one while a finger drags it, "" none
    saveState: "",       // "", "pending", "saving", "saved", "error"
    lastSaved: "",
    notSaved: "",        // the text whose save failed: not saved again until edited or left
    saving: null,        // the save under way (its promise)
    saveTimer: null,
    loading: false,
    exporting: false,
    lessonsOpen: false,
    // The server's limits, from /api/config: these only for one that doesn't say (its lessons held 10 pages)
    maxPhotos: 10,       // pages per lesson (MAX_PAGES, LocalServer.MAX_PHOTOS)
    perCall: 10,         // pages read in one call to the AI: more sent in several (extract)
    batch: null,         // the pages being read, when sent in several calls: { from, to, total }
    stripColumns: 3,     // the photos' grid's columns, the add buttons' one with them (watchStrip)
    allPages: false,     // the sheet of all the lesson's pages ("+N" on the strip)
    pagesChosen: null,   // in it, the pages chosen to be removed together (their urls); null: a tap shows a page
    configured: true,    // an AI service with its key: until then, the setup assistant is offered
    pdfBusy: false,      // a PDF's pages being drawn
    filesReading: 0,     // files being read into pages (addFiles, one call each): the 📷 off meanwhile
    dropTile: "",        // "gallery" or "pdf": a file dragged over it (the computer)
    pdf: { open: false, name: "", free: 0, pages: [] },  // its page picker
    lessonQuery: "",
    // "✨ Tidy up" the instructions: the text before kept for "↩", while the tidied one is unchanged
    tidy: { busy: false, before: null, after: "" },
    // The 🎤 of the instructions and the correction (the app): the field listening, or being written
    mic: { available: false, live: false, listening: "", busy: "", timer: null, heard: null, before: null },
    openSubjects: (() => { try { return JSON.parse(storage("get", undefined, OPEN_SUBJECTS)) ?? {}; } catch { return {}; } })(),
    picker: { open: false, query: "" },
    // Natural-language correction of the cards; `undo` holds the previous version.
    revision: { text: "", busy: false, summary: "", stats: "", undo: null },
    successNext: false,          // the success toast offers to start a new lesson
    viewer: { open: false, list: [], index: 0, scale: 1, x: 0, y: 0, touchX: 0, card: null, photos: false },  // a photo in full
    hiding: { open: false, index: -1, erase: false, crop: false, box: [0, 0, 1, 1], ratio: 1, pdf: false },  // part of a photo hidden or cropped before it is sent
    removal: { open: false, lesson: null, checking: false, available: false, count: 0, anki: false, busy: false },
    leftovers: { open: false, notes: [], lesson: null, busy: false },  // the lesson's notes in Anki no card has
    examplesHidden: storage("get", undefined, EXAMPLES_HIDDEN) === "1",
    exampleHere: false,  // the app has example lessons, or may have: told the page's language (followExample)
    welcome: { open: false, agreed: false, busy: false },  // the app's first launch: a parent's tool, Gemini
    asking: { open: false, message: "", ok: "", cancel: "", answer: null },  // a yes/no (ask-confirm.js)
    editor: { open: false, id: null, name: "", text: "", deck: "", voice: "", error: "" },
    error: "",
    success: "",
    anki: { available: false },  // Anki reachable → direct send; `profile`: open Anki profile
    profiles: true,              // Anki profiles shown (not in the Android app: AnkiDroid doesn't say them)
    settingsHere: true,          // false on a phone when Notosaurus runs in the Anki add-on
    inAndroidApp: /\bNotosaurusApp\//.test(navigator.userAgent),
    apkg: true,                  // a .apkg to download: not where the cards go straight to AnkiDroid (the app)
    reviewInAnki: false,         // a sent lesson reviewed in Anki from here (the app: AnkiDroid)
    ankiIcon: "",                // the app: AnkiDroid's own icon, from the phone (app-anki.js); "": 🎓
    ankiIconAsked: 0,
    donations: true,             // "Support Notosaurus": not where it's paid for (the app's subscription)  // the Notosaurus Android app (its WebView says so)
    profileToApply: null,        // Anki profile switch waiting for the current task to finish
    sharePending: false,         // something shared to the app, waiting for the page to be free (takeShared)
    shareTaking: false,          // a share being taken
    diagramWarning: false,       // the AI model places diagram masks loosely: say so
    lessonOwner: "",              // Anki profile that created the open lesson ("" = nobody: shared)
    lessonShared: false,         // visible from every profile (shared before copies: only the owner's profile can change it)
    lessonChild: "",             // the child the open lesson is for
    copySheet: { open: false, busy: false, error: "" },  // the open lesson copied for another child
    exams: [],  // the tests to prepare (app-exams.js): lessons under one tag in Anki
    examsOpen: false,     // the tests to prepare unfolded in the lessons' sheet (folded: the lessons have the room)
    examSheet: { open: false, view: "list", exam: null, draft: { name: "", date: "" }, busy: false, error: "", copied: false, reviewed: "", sendingLeft: 0, alone: false, adding: { query: "", chosen: [] } },
    examPick: null,  // choosing the open lesson's cards for a test: { id, name, lesson, selected: Set }
    lessonPick: null,  // 📚 Mes leçons: the lessons ticked to share their cards (app-anki.js); null: not ticking
    shareSheet: { open: false, exam: null, lessons: [], lesson: false, count: 0, name: "", busy: false, error: "" },
    lessonPrompt: "",            // prompt text the open lesson was generated with
    promptOpen: false,           // step 2 unfolded ("✏️ Change") though the lesson has cards
    frames: [],                  // diagram frames of the open lesson: what Anki shows of each photo
    photoRatios: {},             // a diagram photo's width / height, by its address, once loaded
    sending: false,
    sendStep: "",                // what the send is doing (its sounds, its cards), on its button
    soundLoading: "",            // the text whose sound is on its way (made by the voice), its 🔊 pulsing
    aiStep: "",                  // what the AI is at while making or correcting: slow, fallback, figures
    drawingLessons: [],          // the lessons whose cards' pictures are being drawn (another may be open)
    drawLater: {},               // asked while their drawing ran: lesson id → its `draw`, done once it ends
    pictureJobs: 0,              // a card's picture being redrawn, uploaded or removed
    toDraw: [],                  // the cards whose picture no free one fits: drawn if the user says yes
    drawingUsd: null,            // about what a picture drawn by the image model costs: the computer's (US $)
    drawingCredits: null,        // the app's (credits)
    credits: [],                 // what the figures are drawn with, their pages (/api/credits)
    mathReady: false,            // the formula previews can be drawn (MathJax started)
    unpaired: false,             // this device has no token yet: it must scan the QR code

    async init() {
      // Notosaurus's prompts come in the page's language: again when it changes
      document.addEventListener("i18n:changed", () => { this.reloadPrompts(); this.exampleInLanguage(); });
      // Any change to the open lesson is saved automatically.
      Alpine.effect(() => {
        const snapshot = this.snapshot();
        if (this.lessonId && !this.readOnly() && snapshot !== this.lastSaved && snapshot !== this.notSaved) this.scheduleSave();
      });
      // Phone locked or tab closed: don't wait for the delay.
      document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "hidden" && this.unsaved()) this.saveNow(true);
      });

      // Back online: "can't reach the service" is out of date (the Android app: its WebView
      // tells it with ACCESS_NETWORK_STATE)
      window.addEventListener("online", () => {
        if (UNREACHABLE.some((code) => errorMessage({ code }) === this.error)) this.error = "";
      });

      // MathJax loads after the page (deferred), then starts: the previews redraw once it has
      const mathLoaded = () => window.MathJax?.startup?.promise?.then(() => { this.mathReady = true; });
      if (document.readyState === "complete") mathLoaded();
      else window.addEventListener("load", mathLoaded);

      await i18nReady;  // the language is needed for the first default prompts
      try {
        await api("/api/config");
      } catch (e) {
        if (e.detail?.code === "device.not_paired") {
          this.unpaired = true;
          configKnown();
          return;
        }
      }
      try {
        this.settingsHere = (await (await fetch("/api/admin")).json()).allowed;
        const config = await (await api("/api/config")).json();
        this.diagramWarning = config.diagram_warning;
        this.profiles = config.profiles ?? true;
        this.maxPhotos = config.max_photos ?? this.maxPhotos;
        this.perCall = config.max_per_call ?? this.perCall;
        this.configured = config.configured ?? true;
        this.donations = config.donations ?? true;
        this.apkg = config.apkg ?? true;
        this.reviewInAnki = config.review_in_anki ?? false;
        this.reportable = config.report ?? false;
        this.mic.available = config.dictation ?? false;
        this.mic.live = config.dictation_live ?? false;
        this.drawingUsd = config.drawing_usd ?? null;
        this.drawingCredits = config.drawing_credits ?? null;
        // The app (its own service, Gemini): until its welcome is accepted, it shows first
        this.welcome.open = Boolean(config.welcome) && !config.welcome_accepted;
        this.exampleHere = config.example ?? false;
      } catch {}
      configKnown();
      this.loadSwitches();  // not waited for: the relay may be starting
      this.loadCredits();   // nor this: the figures' credits keep their default links until then
      this.$watch("quick", (on) => storage("set", on ? "0" : "1", CAREFUL));
      if (this.exampleHere) await this.followExample();  // the language changed in the settings; before the lessons are read
      await Promise.all([this.loadPrompts(storage("get"), true), this.loadLessons(), this.loadChildren(), this.loadExams()]);
      this.checkAnki();
      // "✎ Notosaurus" on a card in Anki: the page opened on that lesson and card; else the
      // lesson left in progress (app-draft.js), then kept as it changes
      const linked = new URLSearchParams(location.search);
      if (linked.get("lesson")) {
        sessionGoesOn();  // marked: back from the settings, that lesson found again
        await this.openLinkedCard(linked.get("lesson"), linked.get("key") || "");
      } else await this.restoreDraft();
      this.keepDraft();
      // Something shared to the app (Android's "Share"): taken once, then out of the address.
      // Shared again with the page open: the app says so (MainActivity), nothing reloaded
      window.notosaurusShared = () => {
        this.takeShared();
        return true;
      };
      // A share that waited for the page (takeShared): taken once nothing holds it back
      const shareFree = () => this.sharePending && !this.shareTaking && !this.shareWaits();
      Alpine.effect(() => {
        if (shareFree()) setTimeout(() => shareFree() && this.takeShared());  // (once, the effect run again meanwhile)
      });
      if (linked.has("shared")) {
        history.replaceState(null, "", location.pathname);
        await this.takeShared();
      }
      // Anki may be started later: check again when coming back to the app (and the open
      // lesson's notes: AnkiDroid emptied meanwhile)
      document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "visible") this.checkAnki().then(() => this.checkNotesThere());
      });
      // Follow profile switches in Anki while the page stays open.
      setInterval(() => { if (document.visibilityState === "visible") this.checkAnki(); }, PROFILE_POLL);
    },

    async loadSwitches() {
      try {
        this.switches = { ...this.switches, ...(await (await api("/api/switches")).json()) };
        // The free trial just started (the first lesson): said where the page is, not at its top
        if (this.switches.trial) this.notify(this.trialText());
      } catch {}  // the computer's own page: none
    },

    // A feature turned off for now (relay_api.FEATURES): its buttons hidden
    off(feature) {
      return this.switches.disabled.includes(feature);
    },

    // Dictation offered: the host listens, and the relay's AI isn't turned off when it is
    // what writes it (the phone's own recognition doesn't need it)
    micOn() {
      return this.mic.available && (this.mic.live || !this.off("speech.transcribe"));
    },

    // Content reported: the host relays it, and it isn't turned off
    canReport() {
      return this.reportable && !this.off("reports.send");
    },

    // The free trial just started (the first lesson): what it gives, until when
    trialText() {
      Alpine.store("i18n").version;
      const trial = this.switches.trial;
      if (!trial) return "";
      const date = trial.ends_at ? new Date(trial.ends_at).toLocaleDateString(I18N.locale, { day: "numeric", month: "long" }) : "";
      return t("android.subscription.trialStarted", { credits: trial.credits_left, date });
    },

    // The AI's error (its "Subscribe": errorKind)
    aiError(e) {
      this.error = e.message;
    },

    // The button on the error shown: its own (installAnki), or "Subscribe" (the Android app)
    // whatever call said the licence lapsed (the trial over, the subscription ended…): a
    // dictation, a picture, a correction as much as a lesson
    errorKind() {
      Alpine.store("i18n").version;
      if (this.errorAction.for === this.error) return this.errorAction.kind;
      if (!this.switches.store || !this.error) return "";
      return LAPSED.some((code) => errorMessage({ code }) === this.error) ? "subscribe" : "";
    },

    closeNotice() {
      this.noticeClosed = this.switches.notice.id;
      storage("set", this.noticeClosed, NOTICE_CLOSED);
    },

    // The methods, by topic: app-photos.js, app-prompts.js, app-lessons.js, app-cards.js,
    // app-revision.js, app-diagram.js, app-pictures.js, app-anki.js, app-dictation.js,
    // app-children.js, app-report.js, app-draft.js, ask-confirm.js (loaded before this file)
    ...photosPart,
    ...promptsPart,
    ...lessonsPart,
    ...cardsPart,
    ...revisionPart,
    ...checkPart,
    ...diagramPart,
    ...picturesPart,
    ...ankiPart,
    ...dictationPart,
    ...draftPart,
    ...childrenPart,
    ...examsPart,
    ...reportPart,
    ...askConfirmPart,
  }));
});
