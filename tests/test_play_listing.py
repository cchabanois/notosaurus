"""The Google Play listing's texts (android/play/listing/<locale>/, fastlane's layout): one
listing per language of the app, each text within Play Console's limits."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LISTING = ROOT / "android" / "play" / "listing"
# The app's languages as Play Console names its listings (Portuguese is Brazil's, as the
# app's and the documentation's)
LOCALES = {"en": "en-US", "fr": "fr-FR", "de": "de-DE", "es": "es-ES", "it": "it-IT", "pt": "pt-BR"}
LIMITS = {"title.txt": 30, "short_description.txt": 80, "full_description.txt": 4000}


def test_a_listing_for_every_language_of_the_app():
    languages = {p.stem for p in (ROOT / "static" / "i18n").glob("*.json")}
    assert set(LOCALES) == languages
    assert {p.name for p in LISTING.iterdir() if p.is_dir()} == set(LOCALES.values())


@pytest.mark.parametrize("locale", LOCALES.values())
@pytest.mark.parametrize(("name", "limit"), LIMITS.items())
def test_each_text_within_play_consoles_limit(locale, name, limit):
    text = (LISTING / locale / name).read_text(encoding="utf-8").strip()
    assert text
    assert len(text) <= limit, f"{locale}/{name}: {len(text)} characters, {limit} at most"


@pytest.mark.parametrize("locale", LOCALES.values())
def test_the_title_names_the_app_and_no_other_brand(locale):
    """Notosaurus first; never Anki in the title (a trademark of another: Play may refuse a
    title that looks endorsed by it), only in the descriptions."""
    title = (LISTING / locale / "title.txt").read_text(encoding="utf-8").strip()
    assert title.startswith("Notosaurus")
    assert "anki" not in title.casefold()


@pytest.mark.parametrize(("language", "locale"), LOCALES.items())
def test_the_help_link_in_the_listings_language(language, locale):
    """Its link to the documentation in its own language (static/i18n.js's DOCS_LANGS)."""
    folder = {"en": "", "pt": "pt-br/"}.get(language, f"{language}/")
    text = (LISTING / locale / "full_description.txt").read_text(encoding="utf-8")
    assert f"https://cchabanois.github.io/notosaurus/{folder}\n" in text


def test_the_languages_documented_exist():
    """Every locale's documentation folder is one the documentation has."""
    docs = ROOT / "docs" / "src" / "content" / "docs"
    assert all((docs / f).is_dir() for f in ("fr", "de", "es", "it", "pt-br"))
