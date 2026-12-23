"""The documentation's Figures page (docs/src/content/docs/<lang>/figures.mdx): every family of
figures shown, with drawings the AI made (docs/src/assets/figures/<lang>/)."""

import re
from pathlib import Path

from notosaurus_core import typst_families

DOCS = Path(__file__).resolve().parent.parent / "docs" / "src"


def test_every_family_has_its_section_and_drawings_in_every_language():
    """A new family is shown on the page too, in every language, its drawings there: French
    ones for the French page, English ones for the others."""
    pages = sorted((DOCS / "content" / "docs").glob("**/figures.mdx"))
    assert len(pages) == 6
    for page in pages:
        text = page.read_text(encoding="utf-8")
        lang = "fr" if page.parent.name == "fr" else "en"
        shown = re.findall(rf'<Figures lang="{lang}" items=\{{\[\["([\w-]+)-\d"', text)
        assert sorted(shown) == sorted(typst_families.FAMILIES), page
        for name in re.findall(r'\["([\w-]+-\d)", "', text):
            assert (DOCS / "assets" / "figures" / lang / f"{name}.svg").is_file(), (page, name)
