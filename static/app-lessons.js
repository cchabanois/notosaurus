// A lesson made from the photos (extraction), and the saved lessons: opened, saved, deleted.
// Methods of the page's Alpine component (app.js), as `this`.

// The languages of the voices (/api/voices): loaded once for the page (loadVoiceLanguages)
let voiceLocales = null;

// The card a note's key names (the "✎ Notosaurus" link): its id, a diagram label's
// "lesson:page:n", or its front text as Anki's {{text:}} gives it (tags gone, spaces loose)
function findLinkedCard(cards, key) {
  const plain = (s) => (s || "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  const label = /^[^:]*:(\d+):(\d+)$/.exec(key || "");
  return (
    cards.find((c) => c.id && c.id === key) ||
    (label && cards.find((c) => c.mask && String(c.mask.page) === label[1] && String(c.mask.n) === label[2])) ||
    cards.find((c) => plain(c.front) === plain(key)) ||
    null
  );
}

// A prompt's text as written, whatever its line ends: a form sends them as \r\n (HTML's rule),
// kept so in the lesson, where the page's own text has \n
const samePrompt = (a, b) => (a ?? "").replace(/\r\n?/g, "\n").trim() === (b ?? "").replace(/\r\n?/g, "\n").trim();

const lessonsPart = {
  // --- Extraction -----------------------------------------------------
  // A lesson open and ours: generating again replaces its cards (no second lesson).
  // Someone else's: a new lesson of our own.
  regeneratesInPlace() {
    return Boolean(this.lessonId) && !this.readOnly();
  },

  // The lesson's pages added since it was made (a few days later): not read by the AI yet
  newPages() {
    return this.lessonId ? this.photos.filter((p) => !p.sent) : [];
  },

  // Step 2 once the lesson has cards: folded to one line (its prompt, its speed), the cards
  // first; "✏️ Change" opens it. Its buttons (made again, the new pages) stay in view
  promptFolded() {
    return this.cards.length > 0 && !this.promptOpen;
  },

  promptSummary() {
    const chosen = this.current();
    const name = chosen ? (chosen.builtin ? "⭐ " : "") + chosen.name : t("app.prompt.free");
    if (this.off("ai.careful")) return name;
    return `${name} · ${t(this.quick ? "app.prompt.quick" : "app.prompt.careful")}`;
  },

  // The prompt changed since the lesson's cards were made: not applied until made again
  promptNotApplied() {
    return Boolean(this.lessonId && this.lessonPrompt.trim()) && !samePrompt(this.form.text, this.lessonPrompt);
  },

  // "Add the new pages' cards": only they are read, the lesson's cards stay as they are
  canComplete() {
    return this.regeneratesInPlace() && this.cards.length > 0 && this.newPages().length > 0 && !this.off("lesson.complete");
  },

  // `careful`: made again carefully ("Careful, again"), whatever the choice above.
  // `complete`: the new pages only, their cards added after the lesson's (canComplete).
  // More pages than one call reads (perCall): the first ones make the lesson (or make it
  // again, or complete it), the next ones complete it, a call each; `batch`: the call this
  // one goes on from (what the user asked, the cards before it, its undo).
  async extract({ careful = false, complete = false, batch = null } = {}) {
    if (!(await this.endDictation("prompt"))) return;
    let shown = false;  // the lesson made: its pictures drawn at the end (the first call's)
    const quick = (this.quick && !careful) || this.off("ai.careful");
    this.error = "";
    this.loading = true;
    this.loadingQuick = quick;
    this.coming = [];
    this.aiStep = "";
    const job = newJob();
    this.generating = job;
    this.cancelling = false;
    await this.saveUnsaved();
    const inPlace = this.regeneratesInPlace();
    // What "Undo" brings back; not when the photos changed (the old ones are gone)
    const before = batch ? batch.before : inPlace && !this.photosEdited && !complete ? this.undoState() : null;
    const made = batch ? batch.made : new Set(this.cards.map((c) => c.id));  // completed: the cards there already
    const asked = batch ? batch.asked : complete ? "complete" : inPlace ? "regenerate" : "extract";
    const pages = complete ? this.newPages() : this.photos;
    const sent = pages.slice(0, this.perCall);
    this.loadingPages = sent.length;  // what the waiting card's estimate goes by
    const rest = pages.slice(this.perCall);  // sent next, completing the lesson
    const first = complete ? this.photos.length - pages.length + 1 : 1;
    this.batch = batch || rest.length ? { from: first, to: first + sent.length - 1, total: this.photos.length } : null;
    const body = new FormData();
    sent.forEach((p, i) => body.append("images", p.blob, `page-${i + 1}.jpg`));
    body.append("prompt", this.form.text);
    body.append("deck", this.form.deck);
    body.append("voice", this.form.voice);
    // The PDF pages' text, one per photo ("" for a photo): the exact words for the AI
    if (sent.some((p) => p.text)) body.append("page_texts", JSON.stringify(sent.map((p) => p.text ?? "")));
    // Generated again: the options set in the review stay, the prompt's are added
    if (this.childId) body.append("child", this.childId);  // its class, instructions, decks
    body.append("typing", Boolean(this.form.typing || (inPlace && this.typing)));
    body.append("dictation", Boolean(this.form.dictation || (inPlace && this.dictation)));
    body.append("dictation_only", Boolean(this.form.dictation_only || (inPlace && this.dictationOnly)));
    if (quick) body.append("quick", "true");
    body.append("job", job);
    if (this.selectedId) body.append("prompt_id", this.selectedId);
    try {
      const url = complete ? `/api/lessons/${this.lessonId}/complete`
        : inPlace ? `/api/lessons/${this.lessonId}/regenerate` : "/api/extract";
      const res = await api(url, { method: "POST", body, headers: { Accept: "application/x-ndjson" } });
      const lesson = await lessonAsItComes(res, (card) => {
        if (card) this.coming.push({ front: plainCardText(card.front), back: plainCardText(card.back) });
        else this.coming = [];
      }, (step) => { this.aiStep = step.step; });
      if (!lesson) return;  // cancelled: the page as it was (the photos, the prompt)
      const used = this.current();
      if (used) used.used_at = new Date().toISOString();  // moves it to the front of the chips
      await this.loadPhotos(lesson);  // as saved: the server turns sideways photos upright
      // the pages still to send, after the lesson's (their URLs revoked with the old photos)
      this.photos.push(...rest.map((p) => ({ ...p, url: URL.createObjectURL(p.blob), sent: false })));
      this.show(lesson);
      this.madeQuick = quick;
      if (asked === "complete") {  // the new cards marked, to be checked
        const added = this.cards.filter((c) => !made.has(c.id));
        added.forEach((c) => { c._state = "new"; });
        const summary = added.length ? t("app.prompt.completed", { count: added.length }) : t("app.prompt.completedNone");
        this.revision = { text: "", busy: false, summary, stats: "", undo: null };
      } else if (asked === "regenerate") {
        this.revision = { text: "", busy: false, summary: t("app.prompt.regenerated"), stats: "", undo: before };
      }
      this.loadLessons();
      if (this.switches.store) this.loadSwitches();  // the Android app: the free trial maybe just started
      // No card: without a photo, the prompt said nothing to learn (no words, no topic)
      if (!this.cards.length) this.error = t(this.photos.length ? "app.review.noCards" : "app.review.noCardsWithoutPhoto");
      shown = true;
      // the next pages: the lesson completed with them (its loading kept on); unless the relay
      // turned completing off: they stay, new pages to add later. Its pictures drawn after the
      // last call, not after each (a drawing begun with the first pages' cards wrote them back
      // without the next ones', and each drew the first ones again)
      if (rest.length && !this.off("lesson.complete")) {
        this.error = "";
        await this.extract({ careful, complete: true, batch: { asked, made, before } });
      }
    } catch (e) {
      if (!this.cancelling) this.aiError(e);  // cancelled: no error to show
    } finally {
      this.loading = false;
      this.generating = "";
      this.cancelling = false;
      this.aiStep = "";
      this.batch = null;
      // the cards show now, their pictures when drawn: once the lesson is made, all its calls
      // (one cancelled or failed: what the others made)
      if (shown && !batch) this.drawPictures();
    }
  },

  // A card being made, as it shows while waiting: without the words every card begins
  // with (all "Quelle est la figure de style…": only what tells them apart is seen)
  comingFront(card) {
    const start = sharedStart(this.coming.map((c) => c.front));
    return start ? `…${card.front.slice(start.length)}` : card.front;
  },

  // "Cancel" while waiting: the AI stops, nothing is saved (generated again or corrected:
  // the lesson stays as it was)
  async cancelGeneration() {
    if (!this.generating || this.cancelling) return;
    this.cancelling = true;
    await cancelJob(this.generating);
  },

  // Decks that already exist (Anki's, the lessons'), offered when the deck is edited
  // --- The lesson's voice, chosen by its language -----------------------
  // The languages of the voices (/api/voices), loaded once
  async loadVoiceLanguages() {
    if (voiceLocales) return;
    voiceLocales = [];
    try {
      const voices = await (await api("/api/voices")).json();
      voiceLocales = [...new Set(voices.map((v) => v.locale))];
    } catch {
      voiceLocales = null;  // asked again next time
    }
    this.voicesLoaded++;
  },

  // The voice's language: "cmn-CN" of "cmn-CN-Chirp3-HD-Aoede", "es-ES" of Anki's "es_ES"
  voiceLocale() {
    return (this.voice.match(/^([a-z]{2,3})[-_]([A-Z]{2})/) ?? []).slice(1, 3).join("-");
  },

  // The languages offered, named in the page's language, the lesson's own among them
  voiceLanguages() {
    this.voicesLoaded;  // (redrawn once loaded)
    Alpine.store("i18n").version;
    const locales = new Set(voiceLocales ?? []);
    if (this.voiceLocale()) locales.add(this.voiceLocale());
    let names = null;
    try {
      names = new Intl.DisplayNames([I18N.locale], { type: "language" });
    } catch {}
    const name = (locale) => {
      try {
        return names?.of(locale) || locale;
      } catch {
        return locale;
      }
    };
    return [...locales].map((locale) => ({ locale, name: name(locale) })).sort((a, b) => a.name.localeCompare(b.name));
  },

  // A language picked: the voice a lesson made with the "auto" voice gets (the settings' first);
  // none: the cards aren't read. Saved with the lesson, its sounds made as for any lesson.
  // `select`: the list it was picked in, showing the lesson's voice once answered (none for
  // it: the one it had); an answer coming after another lesson was opened, dropped
  async chooseVoiceLanguage(locale, select = null) {
    if (!locale) {
      this.voice = "";
      return;
    }
    if (locale === this.voiceLocale()) return;
    const lessonId = this.lessonId;
    this.choosingVoice = true;
    try {
      const { voice } = await (await api(`/api/voices/for?language=${encodeURIComponent(locale)}`)).json();
      if (this.lessonId !== lessonId) return;
      if (voice) this.voice = voice;
      else this.error = t("app.review.voiceUnavailable");
    } catch (e) {
      if (this.lessonId === lessonId) this.error = e.message;
    } finally {
      this.choosingVoice = false;
      if (select) this.$nextTick(() => { select.value = this.voiceLocale(); });
    }
  },

  // Some card asks to be read aloud and the lesson has no voice: nothing will be heard
  voiceMissing() {
    return !this.voice && !this.off("speech.speak") && this.cards.some((c) => ["front", "back", "both"].includes(c.sound));
  },

  async loadDecks() {
    try {
      this.decks = await (await api("/api/decks")).json();
    } catch {}  // only suggestions
  },

  // --- Saved lessons ---------------------------------------------------
  async loadLessons() {
    try {
      this.lessons = await (await api("/api/lessons")).json();
    } catch {}  // history is optional for creating a lesson
  },

  // --- The example lessons (the Android app: Example.kt) -----------------
  // A few already made, there from the first launch, in the page's language: the app is told that
  // language, and puts that language's in the place of those nothing was done with. What it did:
  // { added: [ids], removed: { id: the one in its place, "" none } }. One call at a time, each
  // with the language then: the last one chosen wins.
  followExample() {
    const told = async () => {
      try {
        return await (await api("/api/example", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lang: I18N.lang }),
        })).json();
      } catch {
        return { added: [], removed: {} };  // told again at the next start
      }
    };
    this.exampleTold = (this.exampleTold ?? Promise.resolve()).then(told);
    return this.exampleTold;
  },

  // The welcome just accepted: the first example opened, unless something is there already (a page
  // shared to the app, which opened it)
  async openExample() {
    this.exampleHere = true;
    const { added } = await this.followExample();
    if (!added.length) return;
    await this.loadLessons();
    if (this.lessonId || this.photos.length || this.sharePending || this.shareTaking) return;
    await this.openLesson(added[0]);
    this.$nextTick(() => window.scrollTo({ top: 0, behavior: "instant" }));  // from its photo on
  },

  // The language changed: the examples' too; the open one's counterpart open in its place
  async exampleInLanguage() {
    if (!this.exampleHere) return;
    await this.saveUnsaved();  // an edit on its way makes the example the user's
    const { added, removed } = await this.followExample();
    if (!added.length && !Object.keys(removed).length) return;
    if (this.lessonId in removed) {
      const inPlace = removed[this.lessonId];
      this.lessonId = null;  // gone: nothing to save
      if (inPlace) await this.openLesson(inPlace);
      else await this.newLesson();
    }
    await this.loadLessons();
  },

  // The open lesson is an example: said above its photos, with the way to one's own
  isExample() {
    return this.lessons.some((l) => l.id === this.lessonId && l.example);
  },

  // Others are in 📚: said too
  otherExamples() {
    return this.visibleLessons().some((l) => l.id !== this.lessonId && l.example);
  },

  // An example nothing was done with (as Example.kt's untouched): the one hiding them hides. One
  // changed, sent to Anki or in a test is worked on: it stays
  unusedExample(l) {
    return Boolean(l.example) && l.updated_at === l.created_at && !l.exported_at &&
      !this.exams.some((e) => e.lessons.some((p) => p.lesson === l.id));
  },

  // Out of 📚, not deleted: the app's settings show them again
  hideExamples() {
    this.examplesHidden = true;
    storage("set", "1", EXAMPLES_HIDDEN);
    this.notify(t("app.example.hidden"));
  },

  formatDate(iso) {
    Alpine.store("i18n").version;  // re-render dates when the language changes
    return formatDate(iso);
  },

  // Lessons of the open Anki profile, shared lessons, lessons without owner (the server
  // sends no others; filtered here too, so a profile switch shows at once).
  // And the chosen child's (forChild). Without the examples, once hidden.
  visibleLessons() {
    const profile = this.anki.profile;
    const mine = profile ? this.lessons.filter((l) => l.shared || !l.owner || l.owner === profile) : this.lessons;
    return this.forChild(this.examplesHidden ? mine.filter((l) => !this.unusedExample(l)) : mine);
  },

  // The examples not counted: with them alone, a first lesson of one's own would be one of many
  manyLessons() {
    return this.visibleLessons().filter((l) => !l.example).length > MANY_LESSONS;
  },

  // The lessons sheet, in sections. By subject, the deck's first level ("Anglais" for
  // "Anglais::Leçon 1"), each lesson shown by the rest of its name; in the list's order
  // (the most recent first): the subject worked on last comes first. Anki doesn't tell
  // decks apart by case: neither does this. With many lessons: the recent ones first,
  // the subjects folded but the open lesson's (opened or closed by hand, kept on this
  // device); a search shows the lessons found instead. The example lessons in a section of
  // their own, the last: folded once there is a lesson of one's own.
  lessonSections() {
    const all = this.visibleLessons();
    const many = this.manyLessons();
    const own = all.filter((l) => !l.example);
    const examples = all.filter((l) => l.example);
    const parts = (l) => this.withoutChildLevels(deckParts(l.deck));  // "Jules::5e::" not shown again
    const named = (l) => ({ ...l, title: parts(l).join(" › ") || t("app.lessons.noDeck") });
    const query = fold(this.lessonQuery.trim());
    if (many && query) {
      const found = all.filter((l) => fold(parts(l).join(" ")).includes(query)).map(named);
      return [{ key: "found", name: t("app.lessons.found"), count: found.length, open: true, lessons: found }];
    }
    const subjects = new Map();
    for (const l of own) {
      const [head, ...rest] = parts(l);
      const name = head ?? t("app.lessons.noDeck");
      const subject = name.toLocaleLowerCase();
      if (!subjects.has(subject)) subjects.set(subject, { key: `subject:${subject}`, subject, name, lessons: [] });
      subjects.get(subject).lessons.push({ ...l, title: rest.length ? rest.join(" › ") : name });
    }
    const sections = [...subjects.values()].map((g) => ({
      ...g,
      count: g.lessons.length,
      foldable: many,
      open: !many || (this.openSubjects[g.subject] ?? g.lessons.some((l) => l.id === this.lessonId)),
    }));
    if (many) {
      const recent = own.slice(0, RECENT_LESSONS).map(named);
      sections.unshift({ key: "recent", name: t("app.lessons.recent"), open: true, lessons: recent });
    }
    if (examples.length) {
      const subject = "";  // no deck's name: kept among the subjects opened or closed by hand
      sections.push({
        key: "examples", subject, name: t("app.example.section"), count: examples.length, foldable: true,
        open: this.openSubjects[subject] ?? (!own.length || examples.some((l) => l.id === this.lessonId)),
        hideable: examples.some((l) => this.unusedExample(l)), lessons: examples.map(named),
      });
    }
    return sections;
  },

  toggleSubject(section) {
    this.openSubjects = { ...this.openSubjects, [section.subject]: !section.open };
    storage("set", JSON.stringify(this.openSubjects), OPEN_SUBJECTS);
  },

  // Someone else's lesson (shared, or seen with "All profiles"): it can be read,
  // sent to Anki and exported, not changed. Lessons without owner are everyone's.
  readOnly() {
    return this.profiles && Boolean(this.lessonOwner) && this.anki.profile !== this.lessonOwner;
  },

  // Where there are no Anki profiles (the Android app), no lesson is another profile's: one the
  // computer's export brought keeps its owner (back there, that profile's again), the phone's own here
  canDelete(l) {
    return !this.profiles || !l.owner || l.owner === this.anki.profile;
  },

  // Shows a lesson coming from the server (fresh generation or reopened).
  show(lesson) {
    this.madeQuick = false;
    clearTimeout(this.saveTimer);
    this.saveTimer = null;
    this.lessonId = lesson.id;
    this.lessonOwner = lesson.owner ?? "";
    this.lessonShared = lesson.shared ?? false;
    this.lessonChild = lesson.child ?? "";
    this.lessonPrompt = lesson.prompt ?? "";
    this.promptOpen = false;  // made or reopened: the cards first, its prompt in one line
    this.lessonChoice = lesson.choice ?? "";
    this.lessonExported = Boolean(lesson.exported_at);
    this.photosEdited = false;
    this.frames = lesson.frames ?? [];
    this.deck = lesson.deck;
    this.cards = lesson.cards.map(withKey);
    this.reverse = lesson.reverse;
    this.typing = lesson.typing ?? false;
    this.dictation = lesson.dictation ?? false;
    this.dictationOnly = lesson.dictation_only ?? false;
    this.voice = lesson.voice;
    this.rate = lesson.rate ?? "";
    this.lastSaved = this.snapshot();
    this.notSaved = "";
    // Not changed since it was sent (sending saves it: both dates the same), else to send again;
    // dates, not texts: the app writes "10:15" for 10:15:00
    const sent = Date.parse(lesson.exported_at ?? "");
    this.sentKey = sent >= Date.parse(lesson.updated_at ?? "") ? this.ankiKey() : null;
    this.checkNotesThere();
    this.saveState = "saved";
    this.revision = { text: "", busy: false, summary: "", stats: "", undo: null };
    this.cardsChecked = null;
    this.leaveCards();
    this.toDraw = [];  // the lesson before's: its "Draw them" would pay for this one's pictures
    this.$nextTick(() => this.$refs.review?.scrollIntoView({ behavior: "smooth" }));
  },

  async openLesson(id) {
    this.error = "";
    if (!(await this.savedToLeave())) return;
    try {
      const lesson = await (await api(`/api/lessons/${id}`)).json();
      await this.loadPhotos(lesson);
      this.show(lesson);
      this.usePromptOf(lesson);
      this.prunePictures();  // left by an edit the app closed before it was done
    } catch (e) {
      this.error = t("app.lessons.openFailed", { message: e.message });
    }
  },

  // "✎ Notosaurus" on a card in Anki (the note types' link): the page opened on the lesson
  // (?lesson=…) and that card (&key=: the note's key, its id or its front text)
  async openLinkedCard(id, key) {
    history.replaceState(null, "", location.pathname); // once: a reload keeps the lesson, not the jump
    await this.openLesson(id);
    if (this.lessonId !== id) return; // not found, said already
    const card = findLinkedCard(this.cards, key);
    if (!card) {
      this.error = t("app.lessons.cardNotFound");
      return;
    }
    card._linked = true;
    await this.$nextTick();
    document.querySelector(`.flash[data-card="${card.key}"]`)?.scrollIntoView({ block: "center" });
    setTimeout(() => { card._linked = false; }, 3000);
  },

  // A reopened lesson brings back the prompt it was generated with, so "Generate
  // again" starts from it; the saved prompt with that exact text is selected, if any.
  usePromptOf(lesson) {
    if (!lesson.prompt) return;
    const saved = this.prompts.find((c) => samePrompt(c.text, lesson.prompt));
    this.selectedId = saved?.id ?? null;
    this.form = saved
      ? { name: saved.name, text: saved.text, deck: saved.deck, voice: saved.voice, typing: saved.typing, dictation: saved.dictation,
          dictation_only: saved.dictation_only ?? false }
      : { name: "", text: lesson.prompt, deck: "", voice: lesson.voice, typing: lesson.typing, dictation: lesson.dictation,
          dictation_only: lesson.dictation_only ?? false };
  },

  // The lesson's photos from the server, as blobs, so a generation can be run again. By their
  // page number (`pages`; a server without it: 1 to photo_count): a page missing is not shown,
  // the others keep their number.
  async loadPhotos(lesson) {
    const photos = [];
    const pages = lesson.pages ?? Array.from({ length: lesson.photo_count ?? 0 }, (_, i) => i + 1);
    for (const n of pages) {
      const blob = await (await api(`/api/lessons/${lesson.id}/photos/${n}`)).blob();
      // `n`: its number in the lesson, a card's page (removed from the strip, the others keep theirs)
      photos.push({ blob, url: URL.createObjectURL(blob), text: lesson.page_texts?.[n - 1] ?? "", sent: true, n });
    }
    this.clearPhotos();
    this.photos = photos;
  },

  async newLesson() {
    if (!(await this.savedToLeave())) return;
    const left = this.lessonId && this.cards.length ? this.deck : "";
    this.leaveCards();  // nothing of the lesson left full screen over the new one
    this.clearPhotos();
    this.lessonId = null;
    this.lessonOwner = "";
    this.lessonShared = false;
    this.lessonChild = "";
    this.deck = "";
    this.cards = [];
    this.reverse = false;
    this.voice = "";
    this.rate = "";
    this.typing = false;
    this.dictation = false;
    this.dictationOnly = false;
    this.toDraw = [];
    this.saveState = "";
    this.notSaved = "";
    this.lessonPrompt = "";
    this.lessonChoice = "";
    this.lessonExported = false;
    this.sentKey = null;
    this.photosEdited = false;
    this.frames = [];
    // Back to the saved prompt picked last (a reopened lesson may have left its own text)
    if (!this.current()) {
      this.selectedId = (this.prompts.find((c) => String(c.id) === storage("get")) ?? this.prompts[0])?.id ?? null;
    }
    this.selectPrompt();  // restores the selected prompt's text and voice
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (left) this.notify(t("app.lessonKept", { deck: left }));
  },

  // A success message, gone after a while; `next`: it offers to start a new lesson
  notify(message, next = false) {
    this.success = message;
    this.successNext = next;
    setTimeout(() => { if (this.success === message) this.success = ""; }, next ? 12000 : 6000);
  },

  // Asks first; its cards in Anki only go when ticked (their review history goes with them)
  async deleteLesson(l) {
    this.removal = { open: true, lesson: l, checking: true, available: false, count: 0, anki: false, busy: false };
    try {
      const found = await (await api(`/api/lessons/${l.id}/anki-notes`)).json();
      if (this.removal.lesson?.id === l.id) Object.assign(this.removal, found);  // still this lesson's dialog
    } catch {}  // Anki unknown: the lesson alone
    if (this.removal.lesson?.id === l.id) this.removal.checking = false;
  },

  async confirmDeleteLesson() {
    const { lesson: l, anki } = this.removal;
    this.removal.busy = true;
    try {
      const r = await (await api(`/api/lessons/${l.id}?anki=${anki}`, { method: "DELETE" })).json();
      this.removal.open = false;
      if (r.anki_deleted) {
        this.notify(t("app.lessons.deletedInAnki", { count: r.anki_deleted }) + (r.synced ? " " + t("app.send.synced") : ""));
      }
      if (r.sync_error) this.error = t("app.lessons.deletedNoSync", { reason: errorMessage(r.sync_error) });
      if (l.id === this.lessonId) {
        clearTimeout(this.saveTimer);
        this.saveTimer = null;
        this.lessonId = null;
        await this.newLesson();
      }
      await this.loadLessons();
    } catch (e) {
      this.error = e.message;
    }
  },

  clearPhotos() {
    this.photos.forEach((p) => URL.revokeObjectURL(p.url));
    this.photos = [];
  },

  payload() {
    return {
      deck: this.deck,
      // Without the page's own fields: key, and _state, _panel, _subject, _drawing…
      cards: this.cards.map((card) =>
        Object.fromEntries(Object.entries(card).filter(([k]) => k !== "key" && !k.startsWith("_")))),
      voice: this.voice,
      rate: this.rate,
      reverse: this.reverse,
      typing: this.typing,
      dictation: this.dictation,
      dictation_only: this.dictation && this.dictationOnly,
      shared: this.lessonShared,
      frames: this.frames,
      prompt: this.lessonPrompt,
      choice: this.lessonChoice,
    };
  },

  snapshot() {
    return JSON.stringify(this.payload());
  },

  // What Anki gets of the lesson: its cards (their pictures and figures), deck and options;
  // not who it is shared with, its prompt (sent or not, the same in Anki)
  ankiKey() {
    const { shared, prompt, choice, ...sent } = this.payload();
    return JSON.stringify(sent);
  },

  // Sent and not changed since: Anki has it all (sending again stays possible: a sound that
  // couldn't be made, a card deleted in Anki)
  ankiUpToDate() {
    return this.lessonExported && this.sentKey === this.ankiKey();
  },

  scheduleSave() {
    this.saveState = "pending";
    clearTimeout(this.saveTimer);
    this.saveTimer = setTimeout(() => this.saveNow(), SAVE_DELAY);
  },

  // The open lesson has edits the server doesn't: not saved yet, or their save failed
  unsaved() {
    return Boolean(this.lessonId && !this.readOnly() && (this.saveTimer || this.notSaved));
  },

  // Everything edited saved (tried again when its save failed), the save under way awaited
  async saveUnsaved() {
    if (this.saving) await this.saving;
    if (this.unsaved()) await this.saveNow();
  },

  // Before another lesson takes its place: its edits saved. They can't be: the user says whether
  // to leave them. False: the lesson stays open, with them
  async savedToLeave() {
    await this.saveUnsaved();
    if (!this.unsaved()) return true;
    return this.askConfirm(t("app.review.leaveUnsaved", { deck: this.deck }), { ok: t("app.review.leaveAnyway") });
  },

  async saveNow(keepalive = false) {
    this.saving = this.putLesson(keepalive);
    await this.saving;
  },

  async putLesson(keepalive) {
    clearTimeout(this.saveTimer);
    this.saveTimer = null;
    // Also while the server draws pictures: a drawing saves only what it changed, onto the
    // lesson as saved when it ends (lessons.edit), and a picture drawn next must be drawn from
    // the cards as shown (a description just corrected)
    if (!this.lessonId || this.readOnly()) return;
    const id = this.lessonId;
    const body = this.snapshot();
    // Before the request: otherwise clearing saveTimer re-runs the autosave effect,
    // which would see an unsaved snapshot and schedule the same save again.
    this.lastSaved = body;
    this.saveState = "saving";
    try {
      await api(`/api/lessons/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body,
        keepalive,  // lets the request complete even if the page closes
      });
      this.loadLessons();
      if (this.lessonId !== id) return;  // another lesson opened meanwhile: its own state
      this.notSaved = "";
      this.saveState = this.snapshot() === body ? "saved" : "pending";
    } catch (e) {
      if (this.lessonId !== id) return;
      if (e.detail?.code === "lesson.read_only") {
        // Another Anki profile was opened just before this save: show the saved lesson.
        // (its edits can't be saved: given up, nothing left to save before it is shown)
        this.lastSaved = this.snapshot();
        this.notSaved = "";
        this.saving = null;
        await this.openLesson(id);
        return;
      }
      // Not retried in a loop (the autosave leaves `notSaved` alone): the next edit saves again,
      // or leaving the lesson (savedToLeave), which still knows it isn't saved
      this.notSaved = body;
      this.lastSaved = "";
      this.saveState = "error";
    }
  },
};
