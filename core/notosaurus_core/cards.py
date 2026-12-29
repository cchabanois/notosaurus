"""What kind of card a card is, from its content; its texts as plain text."""

import html
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence

from .models import Card, Doubt

# A gap in a text: {{c1::1789}}, {{c2::la Bastille::lieu}} (Anki's cloze syntax)
CLOZE = re.compile(r"\{\{c\d+::")
# A text with gaps' gap ("{{c1::1789::a year}}"): its answer, or its blank with its hint
GAP = re.compile(r"\{\{c\d+::(.*?)(?:::(.*?))?\}\}", re.S)

# Markup the AI writes now and then despite its rules (a letter underlined, a word in bold):
# the fields are plain text (escaped, as any text, before Anki shows them), so a tag would
# show as it is. Emphasis becomes square brackets, the lesson's own way of singling out a
# part ("the group in brackets"); the rest of the tags goes; a line break stays one.
EMPHASIS = re.compile(r"<(u|b|i|em|strong|mark)(?:\s[^<>]*)?>(.*?)</\1>", re.IGNORECASE | re.DOTALL)
BOLD_MARKDOWN = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")  # not "__": underscores belong to words (__init__)
LINE_BREAK = re.compile(r"<br\s*/?>|</p>\s*<p>", re.IGNORECASE)
TAG = re.compile(r"</?[a-zA-Z][^<>]*>")
# A LaTeX command the AI wrote with one backslash where JSON wants two ("\text" for
# "\\text"): JSON read its first letter as an escape, so "\text{m}" came as a tab and
# "ext{m}", "\frac" as a form feed and "rac". A tab, form feed, backspace or carriage return
# right before a letter is never meant in a card: it is put back as the command. A line
# break is meant, outside a formula: within one (\( … \), \[ … \]) it is put back too.
LOST_ESCAPE = re.compile(r"[\t\f\b\r](?=[a-zA-Z])")
FORMULA = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]", re.DOTALL)
LOST_NEWLINE = re.compile(r"\n(?=[a-zA-Z])")
ESCAPES = {"\t": "\\t", "\f": "\\f", "\b": "\\b", "\r": "\\r", "\n": "\\n"}
# A line break the AI wrote as the two characters "\n" (its JSON escaped twice: TXT-01,
# "Complète l'équivalence :\n\(e^a…"), outside a formula: a break. Never before a small
# letter: LaTeX's commands (\neq, \nu, \nabla, \not…) start so
LITERAL_NEWLINE = re.compile(r"\\n(?![a-z])")
# The formula's own delimiters lost the same way ("\(" isn't a JSON escape: the AI drops
# its backslash): a group in plain parentheses opening on a command, in a text without
# any formula, is the formula it meant, "(\text{m})" for "\(\text{m}\)".
BARE_FORMULA = re.compile(r"\((\\[a-zA-Z][^()]*)\)")
# A bracket the AI "escaped" (a French interval, "]-\infty ; +\infty[" written
# "\]-\infty ; +\infty\["): "\[" and "\]" open and close a formula on its own, so one
# out of that order is a bracket. Put back as one, the part it bounds a formula when it
# holds a command and no formula already: "\(]-\infty ; +\infty[\)".
DISPLAY = re.compile(r"\\[\[\]]")
INLINE = re.compile(r"\\\(.*?\\\)", re.DOTALL)
TEXT_FIELDS = ("front", "back", "info", "fun_fact", "explanation", "mnemonic")


def plain(text: str) -> str:
    """The text without markup: HTML entities decoded (the AI writes "&eacute;" now and then:
    a card never means one), emphasis in square brackets, tags gone, breaks kept; LaTeX
    commands whose backslash JSON read as an escape put back."""
    if "&" in text:
        text = html.unescape(text)
    text = breaks(formulas(text))
    if "<" not in text and "**" not in text:
        return text
    for _ in range(3):  # nested emphasis, inside out
        text = EMPHASIS.sub(lambda m: f"[{m.group(2)}]", text)
    text = BOLD_MARKDOWN.sub(lambda m: f"[{m.group(1)}]", text)
    text = LINE_BREAK.sub("\n", text)
    return TAG.sub("", text)


def breaks(text: str) -> str:
    """The text with its line breaks written "\\n" made breaks, outside its formulas."""
    if "\\n" not in text:
        return text
    kept, end = [], 0
    for formula in FORMULA.finditer(text):
        kept += [LITERAL_NEWLINE.sub("\n", text[end : formula.start()]), formula.group()]
        end = formula.end()
    return "".join([*kept, LITERAL_NEWLINE.sub("\n", text[end:])])


def formulas(text: str) -> str:
    """The text with the LaTeX the AI meant: commands whose backslash JSON read as an
    escape put back, a formula whose delimiters lost theirs delimited again."""
    text = LOST_ESCAPE.sub(lambda m: ESCAPES[m.group()], text)
    if "\\" not in text:
        return text
    text = brackets(text)
    if not FORMULA.search(text):
        return BARE_FORMULA.sub(r"\\(\1\\)", text)
    return FORMULA.sub(lambda m: LOST_NEWLINE.sub("\\\\n", m.group()), text)


def brackets(text: str) -> str:
    """The text with its brackets the AI wrote as display delimiters put back (DISPLAY): a
    "\\[" closed by the next "\\]" is a formula; any other is a bracket."""
    marks = list(DISPLAY.finditer(text))
    stray, i = [], 0
    while i < len(marks):
        if marks[i].group() == "\\[" and i + 1 < len(marks) and marks[i + 1].group() == "\\]":
            i += 2  # a formula on its own
            continue
        stray.append(marks[i])
        i += 1
    if not stray:
        return text
    inline = [m.span() for m in INLINE.finditer(text)]
    parts, at = [], 0
    for first, last in zip(stray[0::2], stray[1::2], strict=False):
        start, end = first.start(), last.end()
        bounded = text[first.end() : last.start()]
        inside = any(a <= start and end <= b for a, b in inline)
        piece = first.group()[1] + bounded + last.group()[1]
        parts += [text[at:start], piece if inside or "\\" not in bounded else f"\\({piece}\\)"]
        at = end
    if len(stray) % 2:  # one alone: a bracket, as it is
        last = stray[-1]
        parts += [text[at : last.start()], last.group()[1]]
        at = last.end()
    return "".join(parts) + text[at:]


def plain_cards(cards: list[Card]) -> None:
    """Every text of the cards as plain text, in place (the AI's answer, before anything
    else reads it)."""
    for card in cards:
        for name in TEXT_FIELDS:
            setattr(card, name, plain(getattr(card, name)))
        card.choices = [plain(c) for c in card.choices]
        if card.doubt:
            plain_doubt(card.doubt)


def plain_doubt(doubt: Doubt) -> None:
    """A doubt's texts as plain text, in place."""
    for name in type(doubt).model_fields:
        value = getattr(doubt, name)
        if isinstance(value, str):
            setattr(doubt, name, plain(value))
        elif value:
            setattr(doubt, name, [plain(v) for v in value])


def page_numbers(photos: int | Iterable[int]) -> list[int]:
    """A lesson's pages present, by their numbers (from 1), in order: `photos` as they are, or
    a count of them, its pages 1 to n (none missing). A page is a file of its own (page-N.jpg),
    its number the card's `page`: one missing leaves a gap, never renumbers the others."""
    return list(range(1, photos + 1)) if isinstance(photos, int) else sorted(set(photos))


def as_pages(cards: list[Card], pages: Sequence[int]) -> None:
    """The cards' pages as the AI gave them, numbered among the photos it was given (from 1),
    turned into the lesson's page numbers: `pages`, those photos' (in their order), in place.
    Unknown (0) stays so."""
    for card in cards:
        if 1 <= card.page <= len(pages):
            card.page = pages[card.page - 1]


def pages_within(cards: list[Card], photos: int) -> None:
    """Each card's page (the photo it was made from, counted from 1) as the AI gave it, kept
    only when it is one of the `photos` it was given: 0 (unknown) otherwise, in place."""
    for card in cards:
        if not 1 <= card.page <= photos:
            card.page = 0


# An AI caught in a loop: one card written over and over (a diagram's label 43 times), or
# tags without end (1,866 on one card, the lesson's other cards never written)
TAGS_MOST = 8
# A part's name longer than this isn't one: the AI's notes, written there by mistake (up to
# 25,000 characters seen), that Anki would show as a deck's name
SUBDECK_MOST = 100


def without_repeats(cards: list[Card]) -> list[Card]:
    """The cards once each (the same front, back, label's place, choices and figure asked about:
    never useful twice), and each card's first TAGS_MOST tags, no part of the deck named by a
    text (SUBDECK_MOST)."""
    seen: set[tuple] = set()
    kept: list[Card] = []
    for card in cards:
        key = (
            text_key(card.front),
            text_key(card.back),
            card.mask.model_dump_json() if card.mask else "",
            frozenset(text_key(choice) for choice in card.choices),
            # On the question, it is what is asked about (three angles, each to say acute or not);
            # with the answer, it only illustrates it
            "" if card.picture_on_back else text_key(card.figure),
        )
        if key in seen:
            continue
        seen.add(key)
        card.tags = card.tags[:TAGS_MOST]
        if len(card.subdeck) > SUBDECK_MOST:
            card.subdeck = ""
        kept.append(card)
    return kept


# A dictation's blank, where the word to write goes ("…", "...", "___"): its sound reads the
# sentence with the word put back (tts.spoken)
BLANK = re.compile(r"…|\.{3}|_{3,}")
# The front of a dictation's card that has none: its blank alone, the word heard to write
DICTATION_FRONT = "…"


def blank_dictations(cards: list[Card]) -> None:
    """A dictation's cards never show their answer, whatever the AI wrote (its rule said a
    blank, it wrote "Write the word: maison"): in place, a front without a blank that holds
    its back exactly once, as a whole word (emphasised: "[maison]" too), gets "…" there. A
    front with its blank already ("la maison de … poupée" → "la": the other "la" isn't it),
    or holding its back more than once (which one?), stays as it is. An empty front (ANK-08:
    the AI wrote none) gets the blank alone, "…": the word heard, to write; without it, no
    note in Anki (its first field)."""
    for card in cards:
        back = card.back.strip()
        if back and not card.front.strip():
            card.front = DICTATION_FRONT
            continue
        if not back or "\n" in back or BLANK.search(card.front):
            continue
        word = re.escape(back)
        found = list(re.finditer(rf"\[{word}\]|(?<!\w){word}(?!\w)", card.front, re.IGNORECASE))
        if len(found) == 1:
            card.front = card.front[: found[0].start()] + "…" + card.front[found[0].end() :]


def is_cloze(text: str) -> bool:
    """A text with gaps: a cloze card, one Anki card per gap number."""
    return bool(CLOZE.search(text))


def cloze_question(text: str) -> str:
    """A text with gaps as its question shows it: each gap hidden, "[…]", or its hint,
    "[a year]"; its answers nowhere."""
    return GAP.sub(lambda m: f"[{(m[2] or '').strip() or '…'}]", text)


def is_choice(card: Card) -> bool:
    """A multiple-choice or true/false card: a right answer (its back) and wrong ones.
    A text with gaps or a diagram label stays what it is."""
    return bool(
        card.front.strip()
        and card.back.strip()
        and any(c.strip() for c in card.choices)
        and not card.mask
        and not is_cloze(card.front)
    )


def fixed_options(card: Card) -> list[str]:
    """A multiple choice's options in one order everywhere (the computer, the phone, the page;
    a true/false's, or fixed_order's): alphabetical, each once."""
    return sorted(dict.fromkeys(o.strip() for o in [card.back, *card.choices] if o.strip()), key=str.casefold)


# What two texts of a card may differ by and still be the same text (same_text): the AI writes
# a lesson again as it likes. Never the accents ("a"/"à"), nor the punctuation inside, nor
# digits ("1789"/"1798"): nothing fuzzy (a wrong match gives a card another's history)
_SPACES = re.compile("[ \t\n\r\x0b\x0c\u00a0\u2007\u202f]+")
_QUOTES = str.maketrans(
    {
        "\u2019": "'",
        "\u2018": "'",
        "\u201b": "'",
        "\u02bc": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u00ab": '"',
        "\u00bb": '"',
    }
)
_GUILLEMETS = re.compile("(?<=\u00ab)[ \u00a0\u202f]+|[ \u00a0\u202f]+(?=\u00bb)")  # « oui » as "oui"
_FINAL = ".!?\u2026:;"


def text_key(text: str) -> str:
    """A card's text as same_text compares it (Lessons.textKey on the phone): NFC, lower case,
    typographic quotes made straight (« oui » as "oui"), spaces (non-breaking too) as one, one
    final . ! ? … : ; taken off. The blank alone ("…") gives "": no text."""
    text = _GUILLEMETS.sub("", unicodedata.normalize("NFC", text).lower())
    text = _SPACES.sub(" ", text.translate(_QUOTES)).strip()
    return text[:-1].rstrip() if text and text[-1] in _FINAL else text


def same_text(a: str, b: str) -> bool:
    return text_key(a) == text_key(b)


def matching(made: list[Card], before: list[Card], *, any_part: bool = False) -> list[Card | None]:
    """Each new card's card of `before`, the one it is (its id, its note in Anki, its picture,
    its place on a diagram), else None (a new card): the one rule for a lesson made again
    (kept_ids) and the AI's correction (llm). The same front and back, else the same front
    (same_text: a capital, a final full stop…), each old card given once; never by a front
    empty or the blank alone ("…": the same for every dictation without a sentence). Else its
    front written otherwise (the AI's own words, a picture now: ID-02), the same back where
    that back tells one card: not empty, the lesson's only one, no choices on either side
    ("Vrai", "Faux", an option: any card's). In the same part of the deck (subdeck), unless
    `any_part` (a correction may move a card). A new card with an id is the card of that id,
    if any; an old card whose id a new card has is given to no other (an id never twice)."""
    taken = {c.id for c in made if c.id}
    by_id = {c.id: c for c in before if c.id}
    left = [c for c in before if not (c.id and c.id in taken)]
    backs = Counter(text_key(c.back) for c in before)

    def part(a: Card, b: Card) -> bool:
        return any_part or same_text(a.subdeck, b.subdeck)

    def by_back(a: Card, b: Card) -> bool:
        key = text_key(a.back)
        unique = bool(key) and key == text_key(b.back) and backs[key] == 1
        choices = any(c.strip() for c in a.choices) or any(c.strip() for c in b.choices)
        return unique and not choices and part(a, b)

    def same(a: Card, b: Card, back: bool) -> bool:
        return (
            part(a, b)
            and same_text(a.front, b.front)
            and (same_text(a.back, b.back) if back else text_key(a.front) != "")  # "…" too: ""
        )

    found: list[Card | None] = []
    for card in made:
        if card.id:
            found.append(by_id.get(card.id))
            continue
        match = (
            next((c for c in left if same(card, c, back=True)), None)
            or next((c for c in left if same(card, c, back=False)), None)
            or next((c for c in left if by_back(card, c)), None)
        )
        if match:
            left.remove(match)
        found.append(match)
    return found


def kept_ids(made: list[Card], before: list[Card]) -> list[str]:
    """A lesson made again in its place: each new card's id, the lesson's card it is (its id
    is its note's key in Anki: its note updated, its history kept), else "" (a new card); see
    matching. A new card with an id keeps it."""
    old = matching(made, [c for c in before if c.id])
    return [card.id or (match.id if match else "") for card, match in zip(made, old, strict=True)]
