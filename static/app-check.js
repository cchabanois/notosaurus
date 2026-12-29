// "🔍 Check": the cards looked at by the AI, only when asked. Their texts (the whole lesson's, or
// one card's: /check-cards), and for one card its picture too, at once. Nothing is changed:
// what is wrong shows on the card (its doubt), its correction to take or not.
// Methods of the page's Alpine component (app.js), as `this`.

const CHECKED_TEXTS = ["front", "back", "info", "explanation", "mnemonic", "fun_fact", "choices"];
// A doubt's texts besides the two sides → what names them
const DOUBT_LABELS = {
  info: "app.review.infoLabel", explanation: "app.review.explanation", mnemonic: "app.review.mnemonic",
  fun_fact: "app.review.funFact", choices: "app.check.choices",
};
const textsOf = (card) => JSON.stringify(CHECKED_TEXTS.map((name) => card[name]));
const cardSent = (card) => Object.fromEntries(Object.entries(card).filter(([k]) => k !== "key" && !k.startsWith("_")));

const checkPart = {
  checkingCards: false,  // the whole lesson's check under way
  cardsChecked: null,    // what it found: { found }, until closed or another lesson

  canCheckTexts() {
    return Boolean(this.lessonId) && !this.readOnly() && !this.off("cards.check");
  },

  canCheck(card) {
    return (this.canCheckTexts() && !this.blankCard(card)) || this.canCheckPicture(card);
  },

  canCheckPicture(card) {
    return Boolean(this.lessonId && card.picture) && !card._drawing && !this.readOnly() && !this.off("figures.check");
  },

  // Nothing was found, and the card still says what was checked
  checkedRight(card) {
    return !card._checking && !card.doubt && !card._check && card._right === textsOf(card) + card.picture;
  },

  // What is wrong in these cards' texts, put on them: a card edited meanwhile left as it is (what
  // was found is of what it said). The number found.
  async checkTexts(cards) {
    const lessonId = this.lessonId, before = cards.map(textsOf);
    const res = await (await api(`/api/lessons/${lessonId}/check-cards`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cards: cards.map(cardSent) }),
    })).json();
    if (this.lessonId !== lessonId) return 0;
    const found = res.cards.filter(({ card }) => this.cards.includes(cards[card]) && textsOf(cards[card]) === before[card]);
    for (const { card, doubt } of found) cards[card].doubt = doubt;
    return found.length;
  },

  async checkCards() {
    if (this.checkingCards || !this.canCheckTexts()) return;
    const cards = this.cards.filter((c) => !this.blankCard(c)), lessonId = this.lessonId;
    if (!cards.length) return;
    Object.assign(this, { error: "", checkingCards: true, cardsChecked: null });
    try {
      const found = await this.checkTexts(cards);
      if (this.lessonId === lessonId) this.cardsChecked = { found };
    } catch (e) {
      if (this.lessonId === lessonId) this.error = e.message;
    } finally {
      this.checkingCards = false;
    }
  },

  // One card: its texts and its picture (a figure against its description, any other picture
  // against the card) at once; one of them failing, what the other found is shown all the same
  async checkCard(card) {
    if (card._checking) return;
    Object.assign(card, { _check: null, _checking: true, _right: "" });
    this.error = "";
    const asked = textsOf(card) + card.picture, picture = card.picture, lessonId = this.lessonId;
    const texts = this.canCheckTexts() && !this.blankCard(card) ? this.checkTexts([card]) : null;
    const seen = this.canCheckPicture(card)
      ? api(`/api/lessons/${lessonId}/cards/${card.id}/picture/check`, { method: "POST" }).then((res) => res.json()) : null;
    const done = await Promise.allSettled([texts, seen]);
    card._checking = false;
    if (this.lessonId !== lessonId) return;
    const failed = done.find((d) => d.status === "rejected");
    if (failed) this.error = failed.reason.message;
    const looked = done[1].value;
    if (looked && !looked.ok && card.picture === picture) card._check = { problem: looked.problem };
    if (!failed && !card.doubt && !card._check) card._right = asked;
    // Above the button, out of sight on a long card
    this.$nextTick(() => document.querySelector(`[data-card="${card.key}"] :is(.card-doubt, .figure-check):not([style*="none"])`)
      ?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
  },

  // A doubt changes the card's front or back (else its other texts alone: doubtTexts)
  doubtsSides(card) {
    return Boolean(card.doubt) && (card.doubt.front !== card.front || card.doubt.back !== card.back);
  },

  // The card's other texts its doubt changes: [what names it, the text it would be]
  doubtTexts(card) {
    return Object.entries(DOUBT_LABELS).filter(([name]) => card.doubt?.[name]?.length)
      .map(([name, label]) => [label, name === "choices" ? card.doubt.choices.join(" · ") : card.doubt[name]]);
  },
};
