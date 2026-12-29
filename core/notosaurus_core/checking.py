"""The cards checked by the AI when the user asks it ("🔍 Check"): what a pupil would learn wrong
from them, the lesson's own mistakes included. Nothing changed: each card found wrong gets a
Correction (its doubt), that the user takes or not."""

from collections.abc import Sequence

from pydantic import BaseModel, Field

from . import ai
from .calls import Image
from .cards import plain_doubt, text_key
from .config import AIConfig
from .models import Card, CheckedCard, Correction
from .prompts import CHECK_CARDS_RULES, _check_cards_text
from .providers import demo as demo_ai

# A card's texts besides its front and back: shown to the check, corrected with them
OTHER_TEXTS = ("info", "explanation", "mnemonic", "fun_fact")


class _Checked(BaseModel):
    """A card gone through. In this order: what is right is written before it is judged. Asked
    only for the cards found wrong, the AI approved an answer without reading the example beside
    it (a German sentence's word order: 0 of 5, 10 of 10 so)."""

    card: int = Field(description="Number of the card.")
    sentences: str = Field(
        description="Each sentence, phrase or form in a language being learned that is on the card (front, back, or "
        "example quoted), written again as a careful native speaker would write it to say what is meant; empty when "
        "the card has none."
    )
    wrong: bool = Field(
        description="Whether the card, its example included, has something wrong: compare it with the field above."
    )
    reason: str = Field(
        default="", description="Only when wrong: one short sentence, what is wrong and what is right. Empty otherwise."
    )
    front: str = Field(default="", description="Only when wrong: the card's front, corrected. Empty otherwise.")
    back: str = Field(default="", description="Only when wrong: the card's back, corrected. Empty otherwise.")
    info: str = Field(default="", description='Its "info" corrected, only when it repeats the mistake.')
    explanation: str = Field(default="", description='Its "explanation" corrected, only when it repeats the mistake.')
    mnemonic: str = Field(default="", description='Its "mnemonic" corrected, only when it repeats the mistake.')
    fun_fact: str = Field(default="", description='Its "fun_fact" corrected, only when it repeats the mistake.')
    choices: list[str] = Field(
        default_factory=list, description='Its "choices", all of them, only when one of them must change.'
    )


class _CardsChecked(BaseModel):
    cards: list[_Checked] = Field(description="Every card, in order, none skipped.")


async def check_cards(
    s: AIConfig, images: list[Image], cards: Sequence[Card], language: str = "English", instructions: str = ""
) -> list[CheckedCard]:
    """The cards of `cards` with something wrong, each with its correction. `images`: the
    lesson's photos (revise_photos; for one card alone, fix_photos), possibly none. `language`:
    English name of the page's language, what is wrong is said in; `instructions`: see
    prompts.ExtractOptions. The model thinks little ("quick"): as right, in a few seconds."""
    prepared, _ = ai._prepare(images)
    answer = await ai._ask_provider(
        s,
        prepared,
        instructions + _check_cards_text(cards, language, len(prepared)),
        _CardsChecked,
        CHECK_CARDS_RULES,
        quick=True,
        demo=lambda: _CardsChecked.model_validate({"cards": demo_ai.checked(cards)}),
    )
    found: dict[int, CheckedCard] = {}
    for checked in answer.cards:
        i = checked.card - 1
        if checked.wrong and 0 <= i < len(cards) and i not in found:
            doubt = _correction(checked, cards[i])
            if doubt:
                found[i] = CheckedCard(card=i, doubt=doubt)
    return [found[i] for i in sorted(found)]


def _correction(checked: _Checked, card: Card) -> Correction | None:
    """What the check proposes for this card; None when it changes nothing of it (found wrong,
    then written the same: nothing the user could take)."""
    doubt = Correction(
        reason=checked.reason, front=checked.front.strip() or card.front, back=checked.back.strip() or card.back
    )
    for name in OTHER_TEXTS:  # one the card doesn't have is never added
        text = getattr(checked, name).strip()
        if text and getattr(card, name).strip() and text_key(text) != text_key(getattr(card, name)):
            setattr(doubt, name, text)
    if card.choices and len(checked.choices) == len(card.choices) and checked.choices != card.choices:
        doubt.choices = checked.choices
    plain_doubt(doubt)
    same = doubt.front.strip() == card.front.strip() and doubt.back.strip() == card.back.strip()
    return None if same and not doubt.model_dump(exclude={"reason", "front", "back"}) else doubt
