// What goes to Anki: the cards' audio, the direct send (AnkiConnect, AnkiDroid), a card explained, the .apkg.
// Methods of the page's Alpine component (app.js), as `this`.

// As tts.py: a phonetic transcription ("/ɜː/", "[ˈtaɪɡə]") isn't read (a voice would say "slash");
// a part singled out in brackets ("t[i]ger") is read as its word; the front's quoted examples
const PHONETIC = "ɐ-ʯʰ-˿̀-ͯæøœθð";
// Letters and digits of every script, as Python's \w (JavaScript's \w is ASCII only: "кошка",
// "猫" would be no letters, their sound nothing)
const TRANSCRIPTION = new RegExp(`(?<![\\p{L}\\p{N}_/])/[^/\\s\\p{Nd}]{1,24}/(?![\\p{L}\\p{N}_/])|\\[[^\\[\\]\\s\\p{Nd}]{0,24}[${PHONETIC}][^\\[\\]\\s\\p{Nd}]{0,24}\\]`, "gu");
const MARKED = /\[([^\[\]\n]{1,40})\]/g;
const QUOTED = /[“"«]\s*([^”"»\n]{1,60}?)\s*[”"»]|‘([^’\n]{1,60}?)’/g;
const LETTER = /[\p{L}\p{N}]/u;  // a letter or a digit, of any script: something a voice says

// The text as a voice can read it (tts.speakable)
function speakable(text) {
  return text.replace(TRANSCRIPTION, " ").replace(MARKED, "$1").replace(/[ \t]{2,}/g, " ").trim();
}

const ankiPart = {
  // --- Audio ----------------------------------------------------------
  // A voice ("es-ES-ElviraNeural" on the computer, "es-ES-Chirp3-HD-Aoede" in the
  // Android app) → mp3 in the cards; Anki locale ("es_ES") → the device reads it aloud.
  isVoice(voice) {
    return /^[a-z]{2,3}-[A-Z]{2}-[\w-]+$/.test(voice);
  },

  hasAudio() {
    return this.isVoice(this.voice) && !this.off("speech.speak");
  },

  // Some card the voice reads, a side of it (as tts.spoken_sides): else no voice is said to come
  // with the cards
  anyRead() {
    return this.cards.some((c) => this.spokenSides(c).some(Boolean));
  },

  // Which of a card's sides are read aloud (its sound; tts.sound_sides): [front, back]. "": as
  // before its choice, its back, not a text with gaps' nor a multiple choice's. Never a side
  // with a formula.
  soundSides(card) {
    const plain = !this.isCloze(card.front ?? "") && !card.choices?.some((c) => c.trim());
    const [front, back] = { back: [false, true], front: [true, false], both: [true, true], none: [false, false] }[card.sound]
      ?? [false, plain];
    const shown = this.readOptions(card) ? this.fixedOptions(card).join("\n") : card.front;
    return [front && !this.hasMath(shown), back && !this.hasMath(card.back)];
  },

  // A multiple choice's options in one order everywhere (cards.fixed_options): alphabetical,
  // each once
  fixedOptions(card) {
    const options = [...new Set([card.back ?? "", ...(card.choices ?? [])].map((o) => o.trim()).filter(Boolean))];
    const key = (o) => o.toLowerCase();
    return options.sort((a, b) => (key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0));
  },

  // A multiple choice whose options keep their order (tts.read_options): its front reads them,
  // not its question
  readOptions(card) {
    return Boolean(card.fixed_order && (card.front ?? "").trim() && (card.back ?? "").trim()
      && card.choices?.some((c) => c.trim()) && !card.mask && !this.isCloze(card.front ?? ""));
  },

  // What each side says read aloud (tts.spoken_sides), "" for a side not read: its front as it
  // shows (a text with gaps whole, as a dictation), its back (a text with gaps' the whole
  // text). With the lesson's dictation, a plain card's back always.
  spokenSides(card) {
    let [front, back] = this.soundSides(card);
    const cloze = this.isCloze(card.front ?? "");
    if (this.dictation && !cloze && !card.choices?.some((c) => c.trim())) back = !this.hasMath(card.back);
    const text = (card.front ?? "").trim();
    const gap = /\{\{c\d+::(.*?)(?:::(.*?))?\}\}/gs;
    let said = "";
    if (front && text && this.readOptions(card)) {  // its options, in their order, each on its line
      said = this.fixedOptions(card).map((o) => speakable(o.replace(/\s*\([^)]*\)/g, ""))).filter((o) => LETTER.test(o)).join("\n");
    } else if (front && text) {  // a text with gaps whole, as a dictation (the words heard, written in its gaps)
      said = speakable(cloze ? text.replace(gap, (_, answer) => answer) : text.replace(/\s*\([^)]*\)/g, ""));
      if (!LETTER.test(said)) said = "";
    }
    if (!back || !text) return [said, ""];
    if (cloze) {
      const whole = speakable(text.replace(gap, (_, answer) => answer));
      return [said, LETTER.test(whole) ? whole : ""];
    }
    return [said, (card.back ?? "").trim() ? this.spokenText(card) : ""];
  },

  // A side's sound turned on or off (the card's sound), heard when turned on
  toggleSound(card, side) {
    const [front, back] = this.soundSides(card);
    const on = side === "front" ? [!front, back] : [front, !back];
    card.sound = on[0] && on[1] ? "both" : on[0] ? "front" : on[1] ? "back" : "none";
    const said = this.spokenSides(card)[side === "front" ? 0 : 1];
    if (said) this.play(said, card.voice || this.voice);
  },

  // A side that could be read (it says something, no formula): its sound can be turned on. A
  // text with gaps' back reads the whole text
  canSound(card, side) {
    const text = (side === "front" || this.isCloze(card.front ?? "") ? card.front : card.back) ?? "";
    return Boolean(text.trim()) && !this.hasMath(text);
  },

  // What a card's sound says (as tts.spoken): its back; a dictation's sentence with a blank:
  // the sentence with the word, then the word, each on its line
  // (read on its own: tts.lines)
  spokenText(card) {
    const back = speakable((card.back ?? "").trim());
    // A back that is only a transcription ("/ɜː/"): the examples quoted on the front, each read on its own
    if (!LETTER.test(back)) {
      const examples = [...(card.front ?? "").matchAll(QUOTED)].map((m) => speakable(m[1] ?? m[2])).filter((e) => LETTER.test(e));
      return examples.join("\n");
    }
    const sentence = (card.front ?? "").replace(/\s*\([^)]*\)/g, "").trim();
    const blank = /…|\.{3}|_{3,}/;
    if (!this.dictation || back.includes("\n") || !blank.test(sentence)) return back;
    const said = sentence.replace(blank, () => back);
    return `${said}${/[.!?]$/.test(said) ? "" : "."}\n${back}`;
  },

  play(text, voice = this.voice) {
    if (!text.trim()) return;
    const params = new URLSearchParams({ text, voice });
    if (this.lessonId) params.set("lesson", this.lessonId);  // kept in the lesson, reused on export
    if (this.rate) params.set("rate", this.rate);
    const audio = new Audio(`/api/tts?${params}`);
    // One voice at a time: listening again, or to another card, stops the one playing
    sounding?.pause();
    sounding = audio;
    // Its 🔊 pulses until it is heard (the voice may make it first: a second or two), or fails
    this.soundLoading = text;
    const heard = () => { if (sounding === audio) this.soundLoading = ""; };
    audio.addEventListener("playing", heard);
    audio.addEventListener("error", heard);
    // Only a load failure means the sound is really missing. play() may also
    // reject when playback start is interrupted (e.g. AbortError) while the
    // sound still plays, so its rejection alone is not an error for the user.
    audio.addEventListener("error", () => this.soundFailed(audio.src));
    audio.play().catch((e) => {
      heard();  // not playing (or already: interrupted, it plays on), nothing left to wait for
      if (e.name === "NotAllowedError") this.error = t("app.audio.blocked");
      else console.warn("audio.play()", e);
    });
  },

  // A sound that didn't load: the audio element says nothing of why, so it is asked again and
  // the server's answer says it (a licence lapsed: its message and "Subscribe", as the AI's);
  // nothing better said (it loads now, or no code), the sound's own failure
  async soundFailed(url) {
    try {
      await api(url);
      this.error = t("app.audio.failed");
    } catch (e) {
      this.error = e.detail?.code ? e.message : t("app.audio.failed");
    }
  },

  // --- Direct send (AnkiConnect) -------------------------------------
  async checkAnki() {
    const before = this.anki.profile;
    try {
      this.anki = await (await api("/api/anki/status")).json();
    } catch {
      this.anki = { available: false };
    }
    const now = this.anki.profile;
    // Another Anki profile opened (not at page load, not on the profile screen)
    if (before && now && now !== before) this.profileToApply = now;
    if (this.profileToApply) await this.applyProfile();
    this.followProfile();
    if (this.reviewInAnki && !this.ankiIcon) this.loadAnkiIcon();
  },

  // A lesson sent, its notes no longer in Anki (AnkiDroid emptied or reinstalled, the notes
  // deleted there): to add again, not "up to date". Anki unable to tell (closed, another
  // profile, an older server): as sent
  async checkNotesThere() {
    const id = this.lessonId;
    if (!id || !this.lessonExported || this.readOnly()) return;
    try {
      const found = await (await api(`/api/lessons/${encodeURIComponent(id)}/anki-notes`)).json();
      if (found.available && found.count === 0 && this.lessonId === id) this.lessonExported = false;
    } catch {}
  },

  // The app: AnkiDroid's own icon, as installed on this phone, for "Open AnkiDroid" (🎓 until
  // it is installed; asked again at most once a minute, so it appears once it is)
  async loadAnkiIcon() {
    if (Date.now() - this.ankiIconAsked < 60_000) return;
    this.ankiIconAsked = Date.now();
    try {
      const res = await fetch("/api/anki/icon", { headers: { "X-Notosaurus-Lang": I18N.lang } });
      if (res.ok) this.ankiIcon = URL.createObjectURL(await res.blob());
    } catch {}
  },

  // Follow an Anki profile switch: a lesson of the previous profile is saved and
  // closed, so nothing gets sent to the wrong collection. Waits for a generation,
  // correction or send in progress to finish, so their result isn't lost.
  async applyProfile() {
    if (this.loading || this.revision.busy || this.sending || this.exporting) return;
    const profile = this.profileToApply;
    this.profileToApply = null;
    this.loadLessons();  // the new profile's lessons
    if (this.lessonId && this.lessonOwner && !this.lessonShared && this.lessonOwner !== profile) {
      await this.saveUnsaved();
      await this.newLesson();
    }
    const child = this.profileChild(profile);  // a profile per child: said with the child's name
    this.notify(child ? t("app.profile.switchedChild", { child: child.name }) : t("app.profile.switched", { profile }));
  },

  // Pictures being drawn or changed: the cards sent must have them. The wait said on the
  // button meanwhile, with how many are there ("2 / 5 ready"): a figure can take a minute.
  // False: another lesson opened (or a new one begun) meanwhile, this one no longer there to send
  async picturesDone() {
    const lesson = this.lessonId;
    const waited = () => this.cards.filter((c) => c._drawing || needsPicture(c));
    const total = waited().length;
    while (this.lessonId === lesson && (this.drawingHere() || this.pictureJobs)) {
      if (total) this.sendStep = t("app.actions.waitingPictures", { done: total - waited().length, total });
      await new Promise((resolve) => setTimeout(resolve, 300));
    }
    this.sendStep = "";
    return this.lessonId === lesson;
  },

  // The open lesson ready to be sent or exported: its pictures there, its edits saved. What
  // goes, for markSent; null when another lesson was opened meanwhile (said: nothing is sent)
  async readyToSend() {
    const deck = this.deck;
    const lesson = this.lessonId;
    if (await this.picturesDone()) await this.saveUnsaved();
    if (this.lessonId === lesson) return { lesson, payload: this.payload(), key: this.ankiKey() };
    this.error = t("app.send.lessonLeft", { deck });
    return null;
  },

  // What was sent (readyToSend's) is in Anki, not what the cards are now: edited since, they are
  // to send again, their save on its way as any edit's. Another lesson opened since: not marked
  markSent({ lesson, key }) {
    if (this.lessonId !== lesson) return;
    this.lessonExported = true;
    this.sentKey = key;
  },

  async sendToAnki() {
    this.error = this.success = "";
    // Sent as shown: the edited card done with (its correction no longer undoable: the
    // pictures the cards sent don't have are removed by the send)
    this.doneEditing();
    this.sending = true;
    try {
      const sent = await this.readyToSend();
      if (!sent) return;
      const r = await this.sendSteps(await api("/api/anki/send", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" },
        body: JSON.stringify({ ...sent.payload, lesson_id: sent.lesson }),
      }));
      if (!r) return;  // cancelled: nothing sent, nothing to say
      this.markSent(sent);
      this.loadLessons();
      const parts = [];
      if (r.added) parts.push(t("app.send.added", { count: r.added }));
      if (r.updated) parts.push(t("app.send.updated", { count: r.updated }));
      if (r.converted) parts.push(t("app.send.converted", { count: r.converted }));
      if (r.moved) parts.push(t("app.send.moved", { count: r.moved }));
      let message = t("app.send.done", { parts: parts.join(", ") || t("app.send.nothing") });
      if (r.synced) message += " " + t("app.send.synced");
      this.notify(message, true);
      const warnings = [];
      if (r.sync_error) warnings.push(t("app.send.noSync", { reason: errorMessage(r.sync_error) }));
      if (r.audio_failures) warnings.push(t("app.send.noSound", { count: r.audio_failures }));
      // Cards with nothing to ask or to answer: no note in Anki, said (never "nothing to change")
      if (r.skipped) warnings.push(t("app.send.skipped", { count: r.skipped }));
      if (r.conversion_unsupported) warnings.push(t("app.send.oldAnkiConnect"));
      // A note type gained a field or a card: Anki asks which side to keep at the next sync
      if (r.restructured?.length) warnings.push(t("app.send.restructured", { names: r.restructured.join(", ") }));
      if (warnings.length) this.error = t("app.send.butWarning", { warnings: warnings.join(" ; ") });
      // The lesson's notes no card has any more (deleted, or remade): delete them? (asked)
      if (r.leftovers?.length) this.leftovers = { open: true, notes: r.leftovers, lesson: sent.lesson, busy: false };
    } catch (e) {
      this.error = e.message;
      // The app without AnkiDroid: install it from the message (Google Play only when asked)
      if (e.detail?.code === "anki.android_missing") this.errorAction = { for: e.message, kind: "installAnki" };
      this.checkAnki();
    } finally {
      this.sending = false;
      this.sendStep = "";
    }
  },

  // The send's answer, its steps said on the button as they come (resultAsItComes): the
  // backs' sounds made (most of the wait), then the cards; null when it was cancelled
  sendSteps(res) {
    return resultAsItComes(res, (step, item) => {
      if (step === "sounds") this.sendStep = t("app.actions.sendingSounds", { done: item.done, total: item.total });
      else if (step === "cards") this.sendStep = t("app.actions.sendingCards");
    });
  },

  // AnkiDroid opened on its own screen (the app); missing: the message offers to install it
  async openAnkiDroid() {
    this.error = "";
    try {
      await api("/api/anki/open", { method: "POST" });
    } catch (e) {
      this.error = e.message;
      if (e.detail?.code === "anki.android_missing") this.errorAction = { for: e.message, kind: "installAnki" };
    }
  },

  // AnkiDroid's Google Play page; then "Add to Anki" again once it's installed and opened
  async installAnki() {
    this.error = "";
    try {
      await api("/api/anki/install", { method: "POST" });
    } catch (e) {
      this.error = e.message;
    }
  },

  // The lesson's deck opened in AnkiDroid, to review it now
  async reviewLesson() {
    this.success = "";
    try {
      const opened = await (await api("/api/anki/review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ deck: this.deck }),
      })).json();
      // Nothing to review today: AnkiDroid opened on its decks, not its reviewer (which closes
      // at once, back here, saying nothing)
      if (opened?.nothing_due) this.success = t("app.reviewNothingDue");
    } catch (e) {
      this.error = e.message;
    }
  },

  // Changed here: kept on this device, whatever the settings' default
  // --- Explaining a card (💬) ------------------------------------------
  // The explanation first; then the follow-ups (an example, a way to remember it, why
  // the answer is right) the AI said would help with this card, one after the other.
  // A second 💬 just hides or shows what was already explained.
  // The welcome accepted: a parent, the privacy policy (saved by the app, with its version)
  async acceptWelcome() {
    this.welcome.busy = true;
    try {
      await api("/api/welcome", { method: "POST" });
      this.welcome.open = false;
      await this.openExample();
    } catch (e) {
      this.error = e.message;
    } finally {
      this.welcome.busy = false;
    }
  },

  // "Delete from Anki" in the leftovers' dialog: their review history goes with them
  async deleteLeftovers() {
    const { lesson, notes } = this.leftovers;
    this.leftovers.busy = true;
    try {
      const r = await (await api(`/api/lessons/${lesson}/anki-notes/delete`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids: notes.map((n) => n.id) }),
      })).json();
      this.leftovers.open = false;
      this.notify(t("app.lessons.deletedInAnki", { count: r.deleted }) + (r.synced ? " " + t("app.send.synced") : ""));
      if (r.sync_error) this.error = t("app.lessons.deletedNoSync", { reason: errorMessage(r.sync_error) });
    } catch (e) {
      this.leftovers.busy = false;
      this.error = e.message;
    }
  },

  async explain(card, kind = "explain") {
    card._explain ??= { open: false, blocks: [], more: [], loading: "", error: "", kept: false };
    const ex = card._explain;
    if (kind === "explain" && ex.blocks.length) {
      ex.open = !ex.open;
      return;
    }
    Object.assign(ex, { open: true, loading: kind, error: "" });
    // Where it will come, under the card's texts: shown now, « 💬 Réflexion… » there meanwhile
    this.$nextTick(() => document.querySelector(`[data-card="${card.key}"] .explain`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
    const shown = Object.fromEntries(Object.entries(card).filter(([k]) => k !== "key" && !k.startsWith("_")));
    try {
      const r = await (await api(`/api/lessons/${this.lessonId}/explain`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ card: shown, kind }),
      })).json();
      ex.blocks.push({ kind, text: r.text });
      ex.kept = false;
      ex.more = kind === "explain" ? r.more : ex.more.filter((k) => k !== kind);
    } catch (e) {
      ex.error = e.message;
    } finally {
      ex.loading = "";
    }
  },

  // Kept in the card's info: on its back in Anki (saved as any edit)
  keepExplanation(card) {
    const text = card._explain.blocks.map((b) => b.text.trim()).join(" ");
    card.info = [card.info.trim(), text].filter(Boolean).join(" — ");
    card._explain.kept = true;
  },

  // --- Export ---------------------------------------------------------
  async exportApkg() {
    this.error = "";
    this.exporting = true;
    try {
      const sent = await this.readyToSend();
      if (!sent) return;
      const res = await api("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...sent.payload, lesson_id: sent.lesson }),
      });
      this.markSent(sent);
      this.loadLessons();
      // AnkiDroid opens the downloaded file by its type
      const url = URL.createObjectURL(new Blob([await res.blob()], { type: "application/apkg" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `${sent.payload.deck.replace(/[\\/:*?"<>|]+/g, " - ")}.apkg`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
      const failures = Number(res.headers.get("X-Notosaurus-Audio-Failures") || 0);
      if (failures) this.error = t("app.export.noSound", { count: failures });
      else this.notify(t("app.export.done"), true);
    } catch (e) {
      this.error = e.message;
    } finally {
      this.exporting = false;
      this.sendStep = "";
    }
  },

  // --- Sharing the cards with another family (a .apkg) -------------------
  // From 📚 Mes leçons (lessons ticked), the open lesson, or a test: a sheet says what goes
  // with the cards (the photos and diagrams) and how the other family imports them, then
  // the file is made. Not where the cards go straight to AnkiDroid, nor turned off.
  canShare() {
    return this.apkg && !this.off("anki.share");
  },

  // 📚 Mes leçons: lessons ticked, one by one or a subject at once
  startLessonPick() {
    this.lessonPick = [];
  },

  togglePickedLesson(lesson) {
    const picked = this.lessonPick;
    this.lessonPick = picked.includes(lesson.id) ? picked.filter((id) => id !== lesson.id) : [...picked, lesson.id];
  },

  groupPicked(group) {
    return group.lessons.length > 0 && group.lessons.every((l) => this.lessonPick?.includes(l.id));
  },

  togglePickedGroup(group) {
    const ids = group.lessons.map((l) => l.id);
    const others = (this.lessonPick ?? []).filter((id) => !ids.includes(id));
    this.lessonPick = this.groupPicked(group) ? others : [...others, ...ids];
  },

  // The deck the lessons share, the child's levels left out: the package's own name
  sharedDeck(ids) {
    const decks = this.lessons.filter((l) => ids.includes(l.id)).map((l) => this.withoutChildLevels(deckParts(l.deck)));
    const common = [];
    for (let n = 0; decks.length && decks.every((d) => d.length > n && fold(d[n]) === fold(decks[0][n])); n++) {
      common.push(decks[0][n]);
    }
    return common.join(" - ");  // one deck in the package (the server makes a hierarchy one level)
  },

  openShare(what) {
    const name = what.exam ? what.exam.name : what.lessons ? this.sharedDeck(what.lessons) : "";
    this.shareSheet = {
      open: true, exam: what.exam?.id ?? null, lessons: what.lessons ?? [], lesson: Boolean(what.lesson),
      count: what.exam ? what.exam.lessons.length : (what.lessons ?? []).length, name, busy: false, error: "",
    };
    this.lessonsOpen = false;
    this.examSheet.open = false;
  },

  shareLessons() {
    const ids = this.lessonPick ?? [];
    this.lessonPick = null;
    this.openShare({ lessons: ids });
  },

  async makeShared() {
    const sheet = this.shareSheet;
    if (sheet.lesson) {  // the open lesson: its own export, as it always was
      this.shareSheet.open = false;
      return this.exportApkg();
    }
    sheet.busy = true;
    sheet.error = "";
    try {
      const res = await api("/api/export/shared", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ exam: sheet.exam, lessons: sheet.lessons, name: sheet.name.trim() }),
      });
      const url = URL.createObjectURL(new Blob([await res.blob()], { type: "application/apkg" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `${(sheet.name.trim() || "notosaurus").replace(/[\\/:*?"<>|]+/g, " - ")}.apkg`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
      sheet.open = false;
      const failures = Number(res.headers.get("X-Notosaurus-Audio-Failures") || 0);
      if (failures) this.error = t("app.export.noSound", { count: failures });
      else this.notify(t("app.share.cards.done"), true);
    } catch (e) {
      sheet.error = e.message;
    } finally {
      sheet.busy = false;
    }
  },
};
