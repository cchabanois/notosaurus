"""The credit a free picture's licence asks for (CC BY, CC BY-SA), under it on the card: its
author, its licence (linked to the licence's page) and where it was found (linked to the
picture's page). Written into the Anki note's Picture or BackPicture field with the picture,
styled there (no note type to change): the same in Python (here, the computer's notes), on
the phone (Pictures.credit, AnkiDroid's notes) and in the page (pictureCredit):
core/shared-cases.json's picture_credit."""

import html

from .models import PictureSource

SOURCE_NAMES = {"commons": "Wikimedia Commons", "openverse": "Openverse", "pixabay": "Pixabay"}
STYLE = "font-size: 0.7em; opacity: 0.75; margin-top: 0.3em; line-height: 1.3"


def needs_credit(origin: PictureSource | None) -> bool:
    """A free picture whose licence asks for its author to be credited, its author known."""
    return origin is not None and origin.licence.startswith("CC BY") and bool(origin.author.strip())


def credit_html(origin: PictureSource | None) -> str:
    """'<div …>Jean Dupont · <a href=…>CC BY-SA 4.0</a> · <a href=…>Wikimedia Commons</a></div>'
    for a picture whose licence asks for a credit; "" for any other."""
    if origin is None or not needs_credit(origin):
        return ""
    site = SOURCE_NAMES.get(origin.source, origin.source)
    parts = (html.escape(origin.author.strip()), _link(origin.licence, origin.licence_url), _link(site, origin.page))
    return f'<div class="notosaurus-credit" style="{STYLE}">{" · ".join(parts)}</div>'


def _link(text: str, url: str) -> str:
    return f'<a href="{html.escape(url, quote=True)}">{html.escape(text)}</a>' if url else html.escape(text)
