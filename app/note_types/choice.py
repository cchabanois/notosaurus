"""Multiple-choice and true/false cards: the options in plain HTML, made clickable and
shuffled by a script where the card runs one (CHOICE_SCRIPT)."""

import random
from pathlib import Path

from notosaurus_core import tts
from notosaurus_core.cards import fixed_options
from notosaurus_core.picture_credit import credit_html

from .common import (
    BACK_INFO,
    BACK_PICTURE,
    CSS,
    HELP_FIELDS,
    PICTURE,
    PICTURE_CSS,
    SOUND_FIELDS,
    SOURCE_FIELD,
    NoteType,
    field_html,
    fix_link,
    helps,
    info,
    sound_kind,
    sounds,
    stable_id,
    versioned,
    with_context,
)
from .picture import source

# The options in a list (A, B, C…), the right one marked on the answer
CHOICE_CSS = (Path(__file__).parent / "css" / "choice.css").read_text(encoding="utf-8")


def choice_order(card) -> list[str]:
    """The options as the fields hold them: always the same order for a card (on its
    question and its answer), the right one anywhere. Two options (true/false), or options
    that keep their order (fixed_order): alphabetical (fixed_options), the order read aloud."""
    if card.fixed_order or len(fixed_options(card)) == 2:
        return fixed_options(card)
    options = list(dict.fromkeys(o.strip() for o in [card.back, *card.choices] if o.strip()))
    random.Random(stable_id("choices", card.front.strip())).shuffle(options)
    return options


def shuffled(card) -> bool:
    """Its options shuffled at each review where the card runs scripts (CHOICE_SCRIPT): a
    multiple choice's made from now on, unless they keep their order (fixed_order); a
    true/false's never. A note sent before has no mark: its options stay in its order."""
    return not card.fixed_order and len(fixed_options(card)) > 2


# Where the card runs scripts (Anki on the computer, AnkiDroid): on the question, the options
# clickable, a click turning the card over (Anki's pycmd, AnkiDroid's showAnswer; elsewhere
# the card turned over as usual), and shuffled anew at each review when the list says so
# (data-order="shuffle": shuffled); on the answer, the same order, the one clicked marked.
# Told from the question to the answer in sessionStorage, under the options themselves (no
# field needed: a note sent before has them). Without scripts, or the storage refused: the
# card as it was, the options in the fields' order (choice_order), read and not clicked.
CHOICE_SCRIPT = """<script>(function(){\
var text=function(li){return li.textContent.replace(/\\s+/g," ").trim();};\
var store=null;try{store=window.sessionStorage;store.getItem("");}catch(e){store=null;}\
[].forEach.call(document.querySelectorAll("ol.notosaurus-choices:not([data-done])"),function(l){\
l.dataset.done="1";var I=[].slice.call(l.children);\
var key="notosaurus-choice:"+I.map(text).sort().join("\\u001f");\
if(l.querySelector("li.right")){\
var told=null;try{told=JSON.parse(store.getItem(key));}catch(e){}\
if(!told||!told.order)return;var by={};I.forEach(function(li){by[text(li)]=li;});\
told.order.forEach(function(o){if(by[o])l.appendChild(by[o]);});\
I.forEach(function(li){if(text(li)===told.chosen)li.className+=" chosen";});return;}\
if(!store)return;\
if(l.dataset.order==="shuffle")for(var i=I.length-1;i>0;i--){\
var j=Math.floor(Math.random()*(i+1)),t=I[i];I[i]=I[j];I[j]=t;}\
I.forEach(function(li){l.appendChild(li);});\
var save=function(chosen){try{store.setItem(key,JSON.stringify({order:I.map(text),chosen:chosen}));}catch(e){}};\
save(null);l.className+=" notosaurus-clickable";\
I.forEach(function(li){li.addEventListener("click",function(){\
if(l.dataset.chosen)return;l.dataset.chosen="1";li.className+=" chosen";save(text(li));\
if(typeof pycmd==="function")pycmd("ans");else if(typeof showAnswer==="function")showAnswer();});});\
});})();</script>"""


def _choices_html(card, reveal: bool) -> str:
    right = card.back.strip()
    items = []
    for option in choice_order(card):
        mark = (' class="right"' if option == right else ' class="wrong"') if reveal else ""
        items.append(f"<li{mark}>{field_html(option)}</li>")
    order = ' data-order="shuffle"' if shuffled(card) else ""
    return f'<ol class="notosaurus-choices"{order}>{"".join(items)}</ol>'


def choice_note_type(voice: str = "") -> NoteType:
    """A multiple-choice or true/false card: the question and its options, then the
    options again with the right one marked. In plain HTML, the options' order fixed per
    card ("Choices", "AnswerChoices"): the same on every Anki; where the card runs scripts,
    clicked, and shuffled at each review when the card says so (shuffled, CHOICE_SCRIPT). Its picture
    or figure, if any, goes on the question ("Picture") or with the answer
    ("BackPicture"); its sounds in `voice` (common.sounds), its question's ("FrontAudio")
    and its right answer's ("Audio"), each when the card says (Card.sound). "Id" (the card's
    own id) tells which note an update is for."""
    anki_tts = tts.is_anki_locale(voice)
    front_sound, sound = sounds(anki_tts, voice)
    info = BACK_INFO + fix_link("Id")
    question = f"{PICTURE}<div>{{{{Question}}}}</div>"
    templates = (
        {
            "name": "Multiple choice",
            # Its sound right after the question, not beside the options' last line
            "qfmt": f"{PICTURE}<div>{{{{Question}}}}{front_sound}</div>{{{{Choices}}}}{CHOICE_SCRIPT}",
            # Its sound on a line of its own, under the options, not beside their last one
            "afmt": f'{question}<hr id="answer">{{{{AnswerChoices}}}}{CHOICE_SCRIPT}'
            f"<div>{sound}</div>{BACK_PICTURE}{info}",
        },
    )
    fields = (
        "Question",
        "Answer",
        "Choices",
        "AnswerChoices",
        "Picture",
        "BackPicture",
        "Info",
        *SOUND_FIELDS,
        "Id",
        *HELP_FIELDS,
        SOURCE_FIELD,
    )
    css = CSS + PICTURE_CSS + CHOICE_CSS
    name = versioned(f"Notosaurus multiple choice ({sound_kind(anki_tts, voice)})")
    kind = f"choice {sound_kind(anki_tts, voice)}"  # its id's: a voice's note type never another's
    return NoteType(name, kind, fields, with_context(templates), css=css, key="Id")


def choice_fields(card, card_id: str, picture_file: Path | None) -> dict[str, str]:
    """Not typed nor heard: the options are read. Its picture (`picture_file`), if any,
    on the question or with the answer."""
    picture = f'<img src="{picture_file.name}">' + credit_html(card.picture_source) if picture_file else ""
    return {
        "Question": field_html(card.front.strip()),
        "Answer": field_html(card.back.strip()),
        "Choices": _choices_html(card, reveal=False),
        "AnswerChoices": _choices_html(card, reveal=True),
        "Picture": "" if card.picture_on_back else picture,
        SOURCE_FIELD: source(card) if picture_file else "",
        "BackPicture": picture if card.picture_on_back else "",
        "Info": info(card),
        **dict.fromkeys(SOUND_FIELDS, ""),  # the export's to fill (anki.notes)
        "Id": card_id,
        **helps(card),
    }
