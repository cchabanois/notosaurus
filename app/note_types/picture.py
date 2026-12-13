"""A card's picture (any card's: note_types/common.PICTURE): its fields, where it comes from."""

import html
from pathlib import Path

from notosaurus_core.picture_credit import SOURCE_NAMES, credit_html

from .common import SOURCE_FIELD, field_html


def picture_fields(card, picture: Path, card_id: str) -> dict[str, str]:
    """A card's picture, on its question ("Picture") or with its answer ("BackPicture":
    picture_on_back) with its credit when its licence asks for one (picture_credit), where it
    comes from, its id (its note's key then: key_of)."""
    shown = f'<img src="{picture.name}">' + credit_html(card.picture_source)
    on_back = card.picture_on_back
    return {
        "Picture": "" if on_back else shown,
        "BackPicture": shown if on_back else "",
        SOURCE_FIELD: source(card),
        "Id": card_id,
    }


def source(card) -> str:
    """Where the card's picture comes from, as its note's hidden Source field: "Wikimedia
    Commons · Public domain · Prise de la Bastille · <its page>", "Drawn by <model>" (a figure:
    "… with Typst 0.15.0, ctz-euclide 0.3.0"), "Own photo"."""
    origin = card.picture_source
    if origin is None:
        return ""
    if origin.source == "drawn":
        drawn = f"Drawn by {origin.model}" if origin.model else "Drawn"
        if origin.made_with:  # a figure: credited to what drew it (Typst, its packages)
            drawn += f" with {', '.join(origin.made_with)}"
        return field_html(drawn + (", carefully" if origin.careful else ""))
    if origin.source == "photo":
        return "Own photo"
    if origin.source == "lesson":
        return "Drawing from the lesson's pages"
    site, licence = SOURCE_NAMES.get(origin.source, origin.source), origin.licence
    parts = [field_html(p) for p in (site, licence, origin.author and f"by {origin.author}", origin.title) if p]
    if origin.page:
        page = html.escape(origin.page, quote=True)
        parts.append(f'<a href="{page}">{page}</a>')
    return " · ".join(parts)
