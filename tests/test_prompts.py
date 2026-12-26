"""The prompts: Notosaurus's (in the page's language, read-only) and the user's."""

import json
import re
from pathlib import Path

from app import prompts, settings


def test_notosaurus_prompts(client):
    """Notosaurus's prompts: in the page's language, read-only, before the user's."""
    fr = client.get("/api/prompts", headers={"X-Notosaurus-Lang": "fr-FR"}).json()
    assert [p["id"] for p in fr] == [f"notosaurus:{k}" for k in prompts.BUILTIN]
    names = {p["id"]: p["name"] for p in fr}
    assert all(p["builtin"] for p in fr) and names["notosaurus:diagram"] == "Schéma ou carte à compléter"
    # First, so picked when nothing was picked before: the AI chooses from the lesson
    assert fr[0]["name"] == "Automatique (d'après la leçon)" and fr[0]["voice"] == "auto"
    en = client.get("/api/prompts", headers={"X-Notosaurus-Lang": "en"}).json()
    assert en[1]["name"] == "Language: vocabulary"  # the same prompts, in English
    de = client.get("/api/prompts", headers={"X-Notosaurus-Lang": "de-AT"}).json()
    assert de[1]["name"] == "Sprache: Vokabeln"
    ja = client.get("/api/prompts", headers={"X-Notosaurus-Lang": "ja"}).json()
    assert ja[1]["name"] == "Language: vocabulary"  # no Japanese file: English

    for method in ("PUT", "DELETE"):
        r = client.request(method, "/api/prompts/notosaurus:questions", json={"name": "x", "text": "y"})
        assert (r.status_code, r.json()["detail"]["code"]) == (403, "prompt.builtin")


def test_duplicate_a_prompt_to_adapt_it(client):
    copy = client.post("/api/prompts/notosaurus:vocabulary/duplicate", headers={"X-Notosaurus-Lang": "fr"}).json()
    assert (copy["name"], copy["builtin"]) == ("Langue : vocabulaire (copie)", False)
    changed = client.put(f"/api/prompts/{copy['id']}", json={**copy, "text": "FR → ES", "voice": "es-ES-ElviraNeural"})
    assert changed.json()["voice"] == "es-ES-ElviraNeural"
    again = client.post(f"/api/prompts/{copy['id']}/duplicate", headers={"X-Notosaurus-Lang": "fr"}).json()
    assert (again["name"], again["text"]) == ("Langue : vocabulaire (copie) (copie)", "FR → ES")
    assert client.post("/api/prompts/notosaurus:nope/duplicate").status_code == 404
    names = [p["name"] for p in client.get("/api/prompts", headers={"X-Notosaurus-Lang": "fr"}).json()]
    assert names[-2:] == ["Langue : vocabulaire (copie)", "Langue : vocabulaire (copie) (copie)"]


def test_notosaurus_prompt_used(client):
    data = {"prompt": "words: le chat", "prompt_id": "notosaurus:dictation"}
    client.post("/api/extract", data=data)
    dictation = next(p for p in client.get("/api/prompts").json() if p["id"] == "notosaurus:dictation")
    assert dictation["used_at"] is not None


def test_old_prompts_file_converted(client, tmp_path):
    """Before, the file was a list seeded with the default prompts."""
    old = [
        {"id": 1, "name": "Vocabulaire FR → ES", "text": "Crée des cartes…", "voice": "es-ES-ElviraNeural"},
        {"id": 3, "name": "Questions / réponses", "text": next(iter(sorted(prompts.REPLACED)))},
        {"id": 6, "name": "Formules de maths", "text": "Les formules de 5e"},
    ]
    path = tmp_path / "data" / "prompts.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(old), encoding="utf-8")
    user = [p for p in client.get("/api/prompts").json() if not p["builtin"]]
    assert [(p["id"], p["name"]) for p in user] == [(1, "Vocabulaire FR → ES"), (6, "Formules de maths")]
    client.post("/api/prompts", json={"name": "Anglais", "text": "FR → EN"})  # written in the new format
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert [p["id"] for p in saved["user"]] == [1, 6, 7]


def test_prompt_crud(client):
    created = client.post("/api/prompts", json={"name": "Anglais", "text": "FR → EN"}).json()
    assert created["id"]

    updated = client.put(
        f"/api/prompts/{created['id']}",
        json={"name": "Anglais", "text": "FR → EN, vocabulaire", "voice": "en-GB-SoniaNeural"},
    ).json()
    assert updated["voice"] == "en-GB-SoniaNeural"

    assert client.delete(f"/api/prompts/{created['id']}").status_code == 204
    assert client.delete(f"/api/prompts/{created['id']}").status_code == 404
    assert client.put("/api/prompts/999", json={"name": "x", "text": "y"}).status_code == 404


def test_prompt_used(client):
    prompt = client.get("/api/prompts").json()[1]
    assert prompt["used_at"] is None

    files = [("images", ("p.jpg", b"x", "image/jpeg"))]
    data = {"prompt": prompt["text"], "prompt_id": str(prompt["id"])}
    assert client.post("/api/extract", files=files, data=data).status_code == 201

    used = {c["id"]: c["used_at"] for c in client.get("/api/prompts").json()}
    assert used[prompt["id"]] is not None
    assert sum(v is not None for v in used.values()) == 1


def test_prompts_in_a_file(client, tmp_path):
    client.post("/api/prompts", json={"name": "Anglais", "text": "FR → EN"})
    saved = json.loads((tmp_path / "data" / "prompts.json").read_text(encoding="utf-8"))
    assert [(p["id"], p["name"]) for p in saved["user"]] == [(1, "Anglais")]  # Notosaurus's aren't copied


def test_dictation_prompt_starts_lessons_with_its_options(client):
    prompts = {p["id"]: p for p in client.get("/api/prompts").json()}
    dictation = prompts["notosaurus:dictation"]
    assert (dictation["name"], dictation["voice"]) == ("Dictation", "auto")
    assert dictation["dictation"] is True and dictation["dictation_only"] is True  # its cards: dictations alone
    gaps = prompts["notosaurus:dictation_gaps"]  # the hardest words of a text, one a card
    assert (gaps["name"], gaps["dictation_only"], gaps["voice"]) == ("Gap dictation", True, "auto")
    dates = prompts["notosaurus:dates"]  # a timeline, both ways: the AI reads it in the text
    assert dates["name"] == "Dates and landmarks" and "reverse card" in dates["text"]
    examples = prompts["notosaurus:examples"]  # the lesson's examples → their notion, none made up
    assert examples["name"] == "Recognise from an example" and "never make one up" in examples["text"]
    recitation = prompts["notosaurus:recitation"]  # a text by heart, heard: the AI reads it in the text
    assert recitation["voice"] == "auto" and "read aloud" in recitation["text"]
    table = prompts["notosaurus:table"]  # a table by heart: its answers typed
    assert (table["name"], table["typing"], table["dictation"]) == ("Table to learn", True, False)
    blanks = prompts["notosaurus:blanks"]  # the sentences with a blank, typed: no dictation
    assert (blanks["name"], blanks["typing"], blanks["dictation"]) == ("Fill in the word", True, False)

    # The page sends the prompt's options with the generation: the lesson starts with them
    data = {
        "prompt": dictation["text"],
        "voice": "auto",
        "prompt_id": dictation["id"],
        "dictation": "true",
        "dictation_only": "true",
    }
    lesson = client.post("/api/extract", data=data).json()
    assert lesson["dictation"] is True and lesson["dictation_only"] is True
    plain = client.post("/api/extract", data={"prompt": "FR → ES"}).json()
    assert plain["typing"] is False and plain["dictation_only"] is False
    only = client.post("/api/extract", data={"prompt": "Dictée", "dictation_only": "true"}).json()
    assert only["dictation"] is True  # dictation alone is a dictation

    # A copy keeps them, to be changed
    copy = client.post("/api/prompts/notosaurus:dictation/duplicate").json()
    assert copy["dictation"] is True and copy["dictation_only"] is True and copy["builtin"] is False
    changed = client.put(f"/api/prompts/{copy['id']}", json={**copy, "dictation_only": False}).json()
    assert changed["dictation"] is True and changed["dictation_only"] is False


def test_auto_voice_follows_the_language_of_the_backs(client):
    lesson = client.post("/api/extract", data={"prompt": "FR → ES", "voice": "auto"}).json()
    assert lesson["voice"] == "es-ES-ElviraNeural"  # the fake AI says the backs are es-ES
    voices = {p["id"]: p["voice"] for p in client.get("/api/prompts").json()}
    assert voices["notosaurus:sentences"] == voices["notosaurus:vocabulary"] == "auto"
    assert voices["notosaurus:questions"] == ""
    settings.save({"voices": {"es-ES": "es-ES-AlvaroNeural"}})  # chosen in the settings
    assert (
        client.post("/api/extract", data={"prompt": "FR → ES", "voice": "auto"}).json()["voice"] == "es-ES-AlvaroNeural"
    )


def test_no_auto_voice_in_the_pupils_own_language(client):
    """A lesson in the pupil's own language ("Français" for a French pupil) is no language
    being learned: no voice, whatever the AI said, unless the cards are a dictation."""
    spanish_page = {"X-Notosaurus-Lang": "es"}  # the demo AI says the backs are es-ES
    lesson = client.post("/api/extract", data={"prompt": "Literatura", "voice": "auto"}, headers=spanish_page).json()
    assert lesson["voice"] == ""
    data = {"prompt": "Dictado", "voice": "auto", "typing": "true", "dictation": "true"}
    assert client.post("/api/extract", data=data, headers=spanish_page).json()["voice"] == "es-ES-ElviraNeural"
    url = f"/api/lessons/{lesson['id']}/regenerate"  # the same rule when generating again
    assert client.post(url, data={"prompt": "Literatura", "voice": "auto"}, headers=spanish_page).json()["voice"] == ""
    french_page = {"X-Notosaurus-Lang": "fr"}  # Spanish for a French pupil: a language being learned
    assert client.post("/api/extract", data={"prompt": "FR → ES", "voice": "auto"}, headers=french_page).json()[
        "voice"
    ] == ("es-ES-ElviraNeural")


def test_automatic_prompt_says_what_the_ai_chose(client):
    (auto,) = [p for p in client.get("/api/prompts").json() if p["id"] == "notosaurus:auto"]
    lesson = client.post("/api/extract", data={"prompt": auto["text"], "voice": "auto"}).json()
    assert lesson["choice"] == "Vocabulaire d'espagnol : français → espagnol"  # demo mode's choice
    assert client.get(f"/api/lessons/{lesson['id']}").json()["choice"] == lesson["choice"]  # kept
    saved = client.put(f"/api/lessons/{lesson['id']}", json={"deck": "Autre", "cards": lesson["cards"]}).json()
    assert saved["choice"] == lesson["choice"]  # not lost when the lesson is edited
    assert client.post("/api/extract", data={"prompt": "FR → ES"}).json()["choice"] == ""


def test_the_android_app_has_the_same_prompts():
    """The app lists Notosaurus's prompts too (Prompts.kt): the same, in the same order."""
    kotlin = Path("android/app/src/main/java/app/notosaurus/Prompts.kt").read_text(encoding="utf-8")
    listed = re.search(r"BUILTIN = listOf\(([^)]*)\)", kotlin).group(1)
    assert tuple(re.findall(r'"(\w+)"', listed)) == prompts.BUILTIN


def test_a_dictation_in_the_pupils_own_language_has_their_voice():
    """For their own language the AI gives none: a dictation still needs a voice, the page's
    language."""
    from app.routes.generation import _learned

    assert _learned("", "fr", spelling=True) == "fr"
    assert _learned("", "fr-FR", spelling=True) == "fr"
    assert _learned("es-ES", "fr", spelling=True) == "es-ES"  # a language learned: its own
    assert _learned("fr-FR", "fr", spelling=True) == "fr-FR"
    assert _learned("fr-FR", "fr", spelling=False) == ""  # not a dictation: no voice
    assert _learned("", "fr", spelling=False) == ""


def test_a_dictation_the_ai_recognised_makes_dictation_cards_alone(client, monkeypatch):
    """Automatic: the AI says the page is a dictation to prepare; the lesson's cards are
    then dictation cards alone, heard in the pupil's own language."""
    from app.routes import generation
    from notosaurus_core.llm import Extracted
    from notosaurus_core.models import Card, Deck

    async def extract(*_, **__):
        cards = [Card(front="Le chat boit du …", back="lait")]
        return Extracted(
            deck=Deck(deck="Français::Dictée", cards=cards), turns=[], frames=[], choice="Une dictée.", dictation=True
        )

    monkeypatch.setattr(generation, "extract_cards", extract)
    page = {"X-Notosaurus-Lang": "fr"}
    lesson = client.post("/api/extract", data={"prompt": "Automatique", "voice": "auto"}, headers=page).json()
    assert lesson["dictation"] is True and lesson["dictation_only"] is True
    assert lesson["voice"].startswith("fr-")  # the pupil's own language: its dictation's voice


def test_the_options_the_ai_read_in_the_instructions(client, monkeypatch):
    """One's own prompt: a typed answer, a dictation of each card, as its text asks (the AI
    says so); its voice "auto", the backs' language's."""
    from app.routes import generation
    from notosaurus_core.llm import Extracted
    from notosaurus_core.models import Card, Deck

    async def extract(*_, **__):
        cards = [Card(front="la mère", back="la madre")]
        deck = Deck(deck="Espagnol::Famille", cards=cards)
        return Extracted(
            deck=deck, turns=[], frames=[], back_language="es-ES", typing=True, dictation_card=True, reverse=True
        )

    monkeypatch.setattr(generation, "extract_cards", extract)
    data = {"prompt": "Vocabulaire espagnol dans les deux sens, réponse tapée, avec une dictée", "voice": "auto"}
    lesson = client.post("/api/extract", data=data).json()
    assert (lesson["typing"], lesson["dictation"], lesson["dictation_only"]) == (True, True, False)
    assert lesson["reverse"] is True  # "both ways"
    assert lesson["voice"] == "es-ES-ElviraNeural"


def test_a_text_read_aloud_is_heard_in_the_pupils_own_language(client, monkeypatch):
    """A text to recite (the AI read "read aloud" in the instructions): its voice, the
    pupil's own language's, as a dictation's."""
    from app.routes import generation
    from notosaurus_core.llm import Extracted
    from notosaurus_core.models import Card, Deck

    read_aloud = {"read_aloud": True}

    async def extract(*_, **__):
        cards = [Card(front="Le Dormeur du val, v. 2", back="Accrochant follement aux herbes des haillons")]
        return Extracted(deck=Deck(deck="Français::Poème", cards=cards), turns=[], frames=[], **read_aloud)

    monkeypatch.setattr(generation, "extract_cards", extract)
    page = {"X-Notosaurus-Lang": "fr"}
    lesson = client.post("/api/extract", data={"prompt": "Par cœur", "voice": "auto"}, headers=page).json()
    assert lesson["voice"].startswith("fr-") and lesson["rate"] == "+0%"  # heard, at normal speed
    read_aloud["read_aloud"] = False
    assert client.post("/api/extract", data={"prompt": "Q/R", "voice": "auto"}, headers=page).json()["voice"] == ""


def test_a_typed_answer_in_the_pupils_own_language_has_no_sound(client, monkeypatch):
    """A French conjugation table made of typed answers was read aloud to a French pupil: the
    sound comes with the answer, once written, and helps no one. A language learned is still
    heard, and so is a dictation."""
    from app.routes import generation
    from notosaurus_core.llm import Extracted
    from notosaurus_core.models import Card, Deck

    found = {}

    async def extract(*_, **__):
        cards = [Card(front="Prendre (imparfait, je)", back="je prenais")]
        return Extracted(deck=Deck(deck="Conjugaison", cards=cards), turns=[], frames=[], typing=True, **found)

    def made(**options):
        data = {"prompt": "Automatique", "voice": "auto", **options}
        return client.post("/api/extract", data=data, headers={"X-Notosaurus-Lang": "fr"}).json()

    monkeypatch.setattr(generation, "extract_cards", extract)
    lesson = made()
    assert lesson["typing"] is True and lesson["voice"] == ""
    assert made(typing="true")["voice"] == ""  # the prompt's own option
    found["dictation_card"] = True
    assert made()["voice"].startswith("fr-")
    found.update(dictation_card=False, back_language="es-ES")
    assert made()["voice"].startswith("es-ES")


def test_the_backs_speed():
    """Slowed (the settings' slowdown) for a language being learned or a dictation, normal
    for the pupil's own language; what the instructions say first."""
    from app.routes.generation import _rate

    assert _rate("-25%", "", foreign=True, dictation=False) == "-25%"
    assert _rate("-25%", "", foreign=False, dictation=True) == "-25%"  # time to write
    assert _rate("-25%", "", foreign=False, dictation=False) == "+0%"  # a history lesson
    assert _rate("-25%", "normal", foreign=True, dictation=False) == "+0%"
    assert _rate("-25%", "slow", foreign=False, dictation=False) == "-25%"
    assert _rate("+0%", "slow", foreign=False, dictation=False) == "-10%"  # asked: slowed all the same
    assert _rate("+0%", "", foreign=True, dictation=True) == "+0%"  # the settings don't slow


def test_a_lesson_keeps_its_speed(client, monkeypatch):
    from app.routes import generation
    from notosaurus_core.llm import Extracted
    from notosaurus_core.models import Card, Deck

    found = {"back_language": "", "speed": ""}

    async def extract(*_, **__):
        deck = Deck(deck="Histoire", cards=[Card(front="1789", back="La Révolution")])
        return Extracted(deck=deck, turns=[], frames=[], **found)

    monkeypatch.setattr(generation, "extract_cards", extract)
    page = {"X-Notosaurus-Lang": "fr"}
    assert client.post("/api/extract", data={"prompt": "p"}, headers=page).json()["rate"] == "+0%"
    found["back_language"] = "es-ES"
    lesson = client.post("/api/extract", data={"prompt": "p"}, headers=page).json()
    assert lesson["rate"] == "-10%"  # the settings' default
    assert client.get(f"/api/lessons/{lesson['id']}").json()["rate"] == "-10%"
    found["speed"] = "normal"
    assert client.post("/api/extract", data={"prompt": "p"}, headers=page).json()["rate"] == "+0%"


def test_the_automatic_prompt_has_the_same_cases_in_every_language():
    """A case added to one language only (a map for countries sorted into groups, say) would give
    the others' pupils other cards."""
    folder = Path(__file__).resolve().parent.parent / "static/prompts"
    texts = {f.parent.name: f.read_text(encoding="utf-8") for f in folder.glob("*/auto.md")}
    cases = {lang: text.count("\n- ") for lang, text in texts.items()}
    assert len(cases) == 6 and len(set(cases.values())) == 1, cases


def test_the_automatic_prompt_redraws_a_diagram_that_only_illustrates_a_definition():
    """A chromosome drawn beside "gene: a portion of a chromosome" was left out of the lesson, its
    only case a diagram to complete: it goes on the back of the definition's card."""
    folder = Path(__file__).resolve().parent.parent / "static/prompts"
    said = {
        "fr": "illustrer une définition",
        "en": "illustrates a definition",
        "de": "Definition oder einen Begriff veranschaulicht",
        "es": "ilustra una definición",
        "it": "illustra soltanto una definizione",
        "pt": "ilustra uma definição",
    }
    for lang, words in said.items():
        assert words in (folder / lang / "auto.md").read_text(encoding="utf-8"), lang


def test_the_automatic_prompt_completes_a_printed_map():
    """A printed map of 22 cities was taken for a lesson to question, by riddles on where each city
    is: its names are labels, one card each."""
    folder = Path(__file__).resolve().parent.parent / "static/prompts"
    said = {
        "fr": "carte de géographie imprimée et lisible",
        "en": "printed, readable map",
        "de": "gedruckte, gut lesbare Landkarte",
        "es": "mapa impreso y legible",
        "it": "carta geografica stampata e leggibile",
        "pt": "mapa impresso e legível",
    }
    for lang, words in said.items():
        assert words in (folder / lang / "auto.md").read_text(encoding="utf-8"), lang


def test_the_automatic_prompt_asks_a_conjugation_whole_in_the_pupils_own_language():
    """The imperfect of two French verbs made twelve cards, one per person: a pupil says a verb of
    their own language whole. In a language being learned, a card per form."""
    folder = Path(__file__).resolve().parent.parent / "static/prompts"
    said = {
        "fr": ("conjugaison d'un verbe dans ma langue", "conjugaison d'une langue étudiée"),
        "en": ("a verb's conjugation in my own language", "conjugation in a language being learned"),
        "de": ("Konjugation eines Verbs in meiner Sprache", "Konjugation in einer Fremdsprache"),
        "es": ("conjugación de un verbo en mi lengua", "conjugación de una lengua que se estudia"),
        "it": ("coniugazione di un verbo nella mia lingua", "coniugazione di una lingua studiata"),
        "pt": ("conjugação de um verbo na minha língua", "conjugação de uma língua estudada"),
    }
    for lang, (own, learned) in said.items():
        text = (folder / lang / "auto.md").read_text(encoding="utf-8")
        assert own in text and learned in text, lang


def test_the_automatic_prompt_completes_a_diagram_whose_names_are_in_a_list():
    """A skeleton numbered 1 to 18, the bones' names in a list beside it, was no diagram to
    complete: not one bone was asked. The cards keep the numbers the page gives."""
    root = Path(__file__).resolve().parent.parent
    said = {
        "fr": "une liste à côté dont les numéros sont sur le dessin",
        "en": "a list beside it whose numbers are on the drawing",
        "de": "einer Liste daneben, deren Nummern auf der Zeichnung stehen",
        "es": "una lista al lado cuyos números están en el dibujo",
        "it": "un elenco accanto i cui numeri sono sul disegno",
        "pt": "uma lista ao lado cujos números estão no desenho",
    }
    for lang, words in said.items():
        assert words in (root / "static/prompts" / lang / "auto.md").read_text(encoding="utf-8"), lang
    system = (root / "core/notosaurus_core/rules/system.md").read_text(encoding="utf-8")
    assert "its number is the one the page gives it" in system


def test_the_automatic_prompt_knows_a_dictation():
    from pathlib import Path

    for lang in Path(__file__).resolve().parent.parent.joinpath("static/prompts").iterdir():
        auto = (lang / "auto.md").read_text(encoding="utf-8")
        assert auto.count("\n- ") >= 7, lang.name  # its cases, a dictation to prepare among them


def test_a_dictation_s_long_sentence_is_cut_in_every_prompt():
    """Automatic made one card of a sentence of 37 words, to hear and write at once: cut into
    groups of words. "A long sentence" alone was cut two times in three, in halves of 20 words."""
    folder = Path(__file__).resolve().parent.parent / "static/prompts"
    said = {
        "fr": "une phrase de plus de douze mots, une carte par groupe de mots",
        "en": "a sentence of more than twelve words, one card per meaningful group of words",
        "de": "einem Satz mit mehr als zwölf Wörtern eine Karte pro sinnvoller Wortgruppe",
        "es": "una frase de más de doce palabras, una tarjeta por grupo de palabras",
        "it": "una frase di più di dodici parole, una carta per gruppo di parole",
        "pt": "uma frase de mais de doze palavras, um cartão por grupo de palavras",
    }
    for lang, words in said.items():
        for prompt in ("auto", "dictation"):
            assert words in (folder / lang / f"{prompt}.md").read_text(encoding="utf-8"), (lang, prompt)


def test_every_rule_file_read():
    """Each file of rules/ is a rule read by prompts.py (none left behind when one goes)."""
    import re

    from notosaurus_core import prompts as core_prompts

    source = (core_prompts.RULES.parent / "prompts.py").read_text(encoding="utf-8")
    read = set(re.findall(r'_rule\("(\w+)"\)', source))
    assert {p.stem for p in core_prompts.RULES.glob("*.md")} == read


def test_every_builtin_prompt_has_its_text_in_every_language():
    """static/prompts/<lang>/<key>.md: one per Notosaurus prompt and page language, no
    other (a prompt gone, its files gone too); the i18n files keep their names, no text."""
    import json
    from pathlib import Path

    static = Path(__file__).resolve().parent.parent / "static"
    for i18n_file in (static / "i18n").glob("*.json"):
        lang = i18n_file.stem
        names = json.loads(i18n_file.read_text(encoding="utf-8"))["builtinPrompts"]
        assert all("text" not in prompt for prompt in names.values()), lang
        assert {p.stem for p in (static / "prompts" / lang).glob("*.md")} == set(prompts.BUILTIN), lang
        assert all(
            (static / "prompts" / lang / f"{key}.md").read_text(encoding="utf-8").strip() for key in prompts.BUILTIN
        )


def test_every_builtin_prompts_deck_names_its_own_lesson():
    """Each lesson has a deck of its own (rules/system.md): a Notosaurus prompt's deck
    template has, after its subject or language, a part in braces (the lesson's title,
    its number), never a fixed name two lessons would share ("Spanish::Conjugation")."""
    import json
    from pathlib import Path

    for i18n_file in (Path(__file__).resolve().parent.parent / "static" / "i18n").glob("*.json"):
        for key, prompt in json.loads(i18n_file.read_text(encoding="utf-8"))["builtinPrompts"].items():
            lesson = "::".join(prompt["deck"].split("::")[1:])  # after the subject or the language
            assert re.search(r"\{[^}]+\}", lesson), (i18n_file.stem, key, prompt["deck"])


def test_the_diagram_prompt_counts_names_written_on_what_they_name():
    """« Schéma ou carte à compléter » said a label is a name joined to the drawing by an arrow or
    a line; a map names its countries, cities and seas on them, and the quick model found no
    label on a map's photo half the time (« Aucune carte trouvée »). In every language, a name
    written on what it names is a label too."""
    from pathlib import Path

    written_on = {
        "fr": "écrits sur ce qu'ils nomment",
        "en": "written on what they name",
        "de": "auf dem stehen, was sie benennen",
        "es": "escritos sobre lo que nombran",
        "it": "scritti su ciò che nominano",
        "pt": "escritos sobre o que nomeiam",
    }
    static = Path(__file__).resolve().parent.parent / "static" / "prompts"
    assert {p.name for p in static.iterdir()} == set(written_on)
    for lang, words in written_on.items():
        assert words in (static / lang / "diagram.md").read_text(encoding="utf-8"), lang
