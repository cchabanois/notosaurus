"""The exported .apkg: note types and templates, GUIDs stable across corrections,
the audio read aloud, cloze gaps, typed answers, multiple choice — the real
package, unzipped, its SQLite collection read (tests/apkg.py)."""

import asyncio
import threading

import apkg
import pytest
from conftest import CLOZE, extract_lesson, synthesized

from app import anki, settings
from app.note_types.common import CONTEXT, PICTURE
from notosaurus_core import tts
from notosaurus_core.models import Card

EXPORT = {
    "deck": "Espagnol::Leçon 5",
    "cards": [
        {"front": "la mère", "back": "la madre", "info": "nom féminin", "subdeck": "Vocabulaire"},
        {"front": "<b>", "back": "¿Cómo te llamas?", "subdeck": "Phrases"},
        {"front": "", "back": "ignorée : recto vide"},
    ],
    "voice": "es_ES",
    "reverse": True,
}


def test_export_apkg(client, tmp_path):
    res = client.post("/api/export", json=EXPORT)
    assert res.status_code == 200
    assert "attachment" in res.headers["content-disposition"]

    package = apkg.Apkg(res.content, tmp_path)
    assert len(package.notes) == 2
    assert any("&lt;b&gt;" in note[2] for note in package.notes)  # text is HTML-escaped
    (model,) = package.models.values()
    assert [t["name"] for t in model["tmpls"]] == ["Front → Back", "Back → Front"]
    # An Anki voice: the back's text in its sound field, read by {{tts}} (only when the field says something)
    assert "{{#Audio}}{{tts es_ES:Audio}}{{/Audio}}" in model["tmpls"][0]["afmt"]
    deck_names = {d["name"] for d in package.decks.values()}
    assert {"Espagnol::Leçon 5::Vocabulaire", "Espagnol::Leçon 5::Phrases"} <= deck_names


def test_export_guid_stable(client, tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a = apkg.export(client, EXPORT, tmp_path / "a")
    # Corrected back, same front and deck → same GUID, so Anki updates the note.
    corrected = {**EXPORT, "cards": [{**EXPORT["cards"][0], "back": "la mamá"}]}
    b = apkg.export(client, corrected, tmp_path / "b")
    assert b.notes[0][0] in set(a.guids)


def test_export_has_the_apkg_type(client):
    res = client.post("/api/export", json=EXPORT)
    assert res.headers["content-type"] == "application/apkg"  # AnkiDroid opens it from the download


def test_export_empty(client):
    res = client.post("/api/export", json={"deck": "X", "cards": [{"front": "", "back": ""}]})
    assert res.status_code == 400


AUDIO_EXPORT = {
    "deck": "Espagnol::Leçon 5",
    "cards": [
        {"front": "la mère", "back": "la madre"},
        {"front": "maman", "back": "la madre"},  # same back → a single mp3
        {"front": "le père", "back": "ÉCHEC"},
    ],
    "voice": "es-ES-ElviraNeural",
}


def test_export_audio_edge_tts(client, tmp_path):
    res = client.post("/api/export", json=AUDIO_EXPORT)
    assert res.status_code == 200
    assert res.headers["X-Notosaurus-Audio-Failures"] == "1"
    assert synthesized == ["la madre"]

    package = apkg.Apkg(res.content, tmp_path)
    (model,) = package.models.values()
    assert [f["name"] for f in model["flds"]] == [
        "Front",
        "Back",
        "Info",
        "Audio",
        "FrontAudio",
        "Explanation",
        "Mnemonic",
        "Picture",
        "BackPicture",
        "Id",
        "Source",
    ]
    assert "{{Audio}}" in model["tmpls"][0]["afmt"]
    sounds = [note[2].split("\x1f")[3] for note in package.notes]
    assert sounds.count(f"[sound:{tts.filename('la madre', 'es-ES-ElviraNeural')}]") == 2
    assert "" in sounds  # the failed card goes out without sound
    assert package.media == [tts.filename("la madre", "es-ES-ElviraNeural")]


def test_audio_in_the_lesson(client):
    lesson = extract_lesson(client)
    export = {**AUDIO_EXPORT, "lesson_id": lesson["id"]}
    client.post("/api/export", json=export)
    client.post("/api/export", json=export)
    assert synthesized == ["la madre"]  # kept in the lesson folder, not synthesized again

    from app import lessons

    audio = lessons.audio_dir(lesson["id"])
    assert [p.name for p in audio.iterdir()] == [tts.filename("la madre", "es-ES-ElviraNeural")]
    assert tts.filename("la madre", "es-ES-ElviraNeural").startswith("la-madre-")

    # Back corrected: the new mp3 replaces the old one
    corrected = {**export, "cards": [{"front": "la mère", "back": "la mamá"}]}
    client.post("/api/export", json=corrected)
    assert [p.name for p in audio.iterdir()] == [tts.filename("la mamá", "es-ES-ElviraNeural")]


def test_preview_then_export_reuses_the_sound(client):
    lesson = extract_lesson(client)
    params = {"text": "la madre", "voice": "es-ES-ElviraNeural", "lesson": lesson["id"]}
    assert client.get("/api/tts", params=params).status_code == 200
    client.post("/api/export", json={**AUDIO_EXPORT, "lesson_id": lesson["id"]})
    assert synthesized == ["la madre"]


def test_a_sound_never_written_for_another_site(client):
    """/api/tts writes a file: another site's page (an <audio> of its own, Sec-Fetch-Site:
    cross-site) gets none written; the page's own (same-origin) does."""
    lesson = extract_lesson(client)
    params = {"text": "la madre", "voice": "es-ES-ElviraNeural", "lesson": lesson["id"]}
    for preview in (params, {"text": "hola", "voice": "es-ES-ElviraNeural"}):
        res = client.get("/api/tts", params=preview, headers={"Sec-Fetch-Site": "cross-site"})
        assert (res.status_code, res.json()["detail"]["code"]) == (403, "origin.not_allowed")
    assert synthesized == []
    assert client.get("/api/tts", params=params, headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200
    assert synthesized == ["la madre"]


def test_the_lesson_s_rate(client):
    """A lesson's sounds at its own speed, chosen at generation, the 🔊 as the export;
    a lesson made before (none): the settings'."""
    lesson = extract_lesson(client)
    params = {"text": "la madre", "voice": "es-ES-ElviraNeural", "lesson": lesson["id"], "rate": "+0%"}
    assert client.get("/api/tts", params=params).status_code == 200
    client.post("/api/export", json={**AUDIO_EXPORT, "lesson_id": lesson["id"], "rate": "+0%"})
    assert synthesized == ["la madre"]  # the same speed: the same sound
    client.post("/api/export", json={**AUDIO_EXPORT, "lesson_id": lesson["id"]})
    assert synthesized == ["la madre", "la madre"]  # the settings' (−10 %): another
    assert client.get("/api/tts", params={**params, "rate": "vite"}).status_code == 422


def test_voice_preview(client):
    res = client.get("/api/tts", params={"text": "hola", "voice": "es-ES-ElviraNeural"})
    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/mpeg"
    assert client.get("/api/tts", params={"text": "hola", "voice": "es_ES"}).status_code == 400


def test_voices_listed(client, monkeypatch):
    """The page's voice picker: the voices as edge-tts lists them; the service down, a
    502 with a code the page translates."""
    available = [{"voice": "es-ES-ElviraNeural", "locale": "es-ES", "gender": "Female"}]

    async def voices():
        return available

    monkeypatch.setattr(tts, "voices", voices)
    res = client.get("/api/voices")
    assert res.status_code == 200 and res.json() == available

    async def unreachable():
        raise RuntimeError("network down")

    monkeypatch.setattr(tts, "voices", unreachable)
    res = client.get("/api/voices")
    assert res.status_code == 502
    assert res.json()["detail"] == {"code": "tts.voices_unavailable", "params": {"detail": "network down"}}


def test_a_languages_voice_for_a_lesson(client, monkeypatch):
    """A voice chosen for a lesson already made (its language picked on the page): the one
    chosen in the settings for that language, else as "auto" picks it; none: ""."""
    available = [
        {"voice": "zh-CN-XiaoxiaoNeural", "locale": "zh-CN", "gender": "Female"},
        {"voice": "zh-CN-YunxiNeural", "locale": "zh-CN", "gender": "Male"},
    ]

    async def voices():
        return available

    monkeypatch.setattr(tts, "voices", voices)
    assert client.get("/api/voices/for", params={"language": "zh-CN"}).json() == {"voice": "zh-CN-XiaoxiaoNeural"}
    assert client.get("/api/voices/for", params={"language": "ja-JP"}).json() == {"voice": ""}
    settings.save({"voices": {"zh-CN": "zh-CN-YunxiNeural"}})  # chosen in the settings
    assert client.get("/api/voices/for", params={"language": "zh-CN"}).json() == {"voice": "zh-CN-YunxiNeural"}


def test_voice_preview_failed(client):
    """The sound can't be made (edge-tts down): a 502 with a code, not a server crash."""
    res = client.get("/api/tts", params={"text": "ÉCHEC", "voice": "es-ES-ElviraNeural"})
    assert res.status_code == 502
    assert res.json()["detail"] == {"code": "tts.failed", "params": {"detail": "network down"}}


def test_voice_for_a_language(monkeypatch):
    import asyncio

    from notosaurus_core import tts

    available = [
        {"voice": "es-MX-JorgeNeural", "locale": "es-MX", "gender": "Male"},
        {"voice": "de-AT-IngridNeural", "locale": "de-AT", "gender": "Female"},
        {"voice": "ja-JP-KeitaNeural", "locale": "ja-JP", "gender": "Male"},
        {"voice": "ja-JP-NanamiNeural", "locale": "ja-JP", "gender": "Female"},
    ]

    async def voices():
        return available

    monkeypatch.setattr(tts, "voices", voices)
    voice = lambda language: asyncio.run(tts.voice_for(language))  # noqa: E731
    assert voice("es-ES") == voice("es") == "es-ES-ElviraNeural"  # preferred
    assert voice("es-MX") == "es-MX-DaliaNeural"
    assert voice("de-AT") == "de-AT-IngridNeural"  # that variety, not the preferred German one
    assert voice("ja-JP") == voice("ja") == "ja-JP-NanamiNeural"  # a female voice first
    assert voice("xx") == voice("") == ""
    # The one chosen for a variety, in the settings: for it, and for its language alone
    chosen = {"es-ES": "es-ES-AlvaroNeural"}
    mine = lambda language: asyncio.run(tts.voice_for(language, chosen))  # noqa: E731
    assert mine("es-ES") == mine("es") == "es-ES-AlvaroNeural"
    assert mine("es-MX") == "es-MX-DaliaNeural"  # another variety: its own


def test_formulas_shown_by_anki_not_read_aloud(client, tmp_path):
    assert tts.has_math(r"aire : \(\pi r^2\)") and tts.has_math(r"\[\frac{a}{b}\]")
    assert not tts.has_math("a² + b² = c²") and not tts.has_math("(a + b) / 2")
    export = {
        "deck": "Maths",
        "voice": "es-ES-ElviraNeural",
        "cards": [
            {"front": "aire du disque", "back": r"\(\pi r^2\)"},  # a formula: no sound
            {"front": "la madre", "back": "la madre"},
        ],
    }
    synthesized.clear()
    package = apkg.export(client, export, tmp_path)
    assert synthesized == ["la madre"]
    (disc,) = [note[2] for note in package.notes if "pi r" in note[2]]
    assert r"\(\pi r^2\)" in disc  # kept as is: Anki draws it (MathJax)
    assert "[sound:" not in disc


def test_cloze_cards_one_anki_card_per_gap(client, tmp_path):
    assert anki.is_cloze("en {{c1::1789}}") and anki.is_cloze("{{c12::x::indice}}")
    assert not anki.is_cloze("{{Front}}") and not anki.is_cloze("une {accolade}")
    synthesized.clear()
    package = apkg.export(client, CLOZE, tmp_path)
    assert synthesized == ["la madre"]  # a text with gaps isn't read aloud, even with a back

    (cloze,) = [m for m in package.models.values() if m["type"] == 1]  # Anki's cloze note type
    assert cloze["name"] == "Notosaurus cloze (audio) v3"
    assert [f["name"] for f in cloze["flds"]] == [
        "Text",
        "Extra",
        "Info",
        "Audio",
        "FrontAudio",
        "Id",
        "Explanation",
        "Mnemonic",
        "Picture",
        "BackPicture",
        "Source",
    ]
    assert "{{cloze:Text}}" in cloze["tmpls"][0]["qfmt"]
    texts = {note[2].split("\x1f")[0]: note[2].split("\x1f") for note in package.notes}
    bastille = texts[CLOZE["cards"][0]["front"]]
    # no back needed; no sound (as before); the card's id tells the note; no helps, no picture
    assert bastille[1:] == ["", "", "", "", "rev1", "", "", "", "", ""]
    assert package.cards == 2 + 1 + 1  # one Anki card per gap number


def test_line_breaks_kept_in_anki(client, tmp_path):
    cards = [
        {"front": "Les 3 couleurs :\nbleu, blanc, rouge", "back": "le drapeau <français>"},
        {"id": "c1", "front": "Vers 1 : {{c1::Maître corbeau}}\nVers 2 : sur un arbre perché", "back": ""},
    ]
    package = apkg.export(client, {"deck": "Test", "cards": cards, "voice": ""}, tmp_path)
    fields = sorted(note[2].split("\x1f")[0] for note in package.notes)
    assert fields == [
        "Les 3 couleurs :<br>bleu, blanc, rouge",
        "Vers 1 : {{c1::Maître corbeau}}<br>Vers 2 : sur un arbre perché",
    ]


def test_a_dictation_says_the_sentence_then_the_word(client, tmp_path):
    from conftest import synthesized

    export = {
        "deck": "Dictée",
        "voice": "fr-FR-DeniseNeural",
        "dictation": True,
        "cards": [{"front": "Le chat boit du … (une boisson)", "back": "lait"}, {"front": "vert ?", "back": "green"}],
    }
    package = apkg.export(client, export, tmp_path)
    # Each line read on its own (a natural voice makes words up from a lone word then a sentence)
    assert sorted(synthesized) == ["Le chat boit du lait.", "green", "lait"]  # no blank: the back
    sounds = [flds.split("\x1f") for _, _, flds in package.notes]
    assert any("[sound:" in field for fields in sounds for field in fields)
    synthesized.clear()
    apkg.export(client, {**export, "dictation": False}, tmp_path)
    assert sorted(synthesized) == ["green", "lait"]  # not a dictation: the back


def test_what_the_sound_says():
    from notosaurus_core import tts
    from notosaurus_core.models import Card

    def said(front, back, dictation=True):
        return tts.spoken(Card(front=front, back=back), dictation)

    assert said("Le pré est ___", "vert") == "Le pré est vert.\nvert"  # its full stop added
    assert said("Il a ... ans !", "dix") == "Il a dix ans !\ndix"
    assert said("Ça coûte …", r"5 \1 $1") == "Ça coûte 5 \\1 $1.\n5 \\1 $1"  # as written
    assert said("la mère", "la madre") == "la madre"
    assert said("Deux … ici", "mots\nde plus") == "mots\nde plus"  # a back of lines: as it is
    assert tts.lines(" vers \n\nLes bras tendus.\n") == ["vers", "Les bras tendus."]

    # A transcription isn't read (a voice would say "slash"): the examples quoted on the front are
    assert said('Quel son de voyelle entend-on dans le mot anglais "bird" ?', "/ɜː/", False) == "bird"
    assert said("Le son de « bird » et de “girl” ?", "/ɜː/") == "bird\ngirl"  # each read on its own
    assert said("Le son de ‘bird’ ?", "[ɜːd]") == "bird"  # phonetic brackets too
    assert said("Comment prononce-t-on thought ?", "/θɔːt/") == ""  # no example: no sound
    assert said("x", "/ɜː/ (comme dans bird)") == "(comme dans bird)"  # what else the back says
    assert said("x", "a t[i]ger") == "a tiger"  # a part singled out: the word
    assert said("x", "12/10/2026, 90 km/h, et/ou") == "12/10/2026, 90 km/h, et/ou"  # not transcriptions
    assert said("x", "[le groupe entre crochets]") == "le groupe entre crochets"  # brackets without symbols
    assert tts.spoken_backs([Card(front='Dans "bird" ?', back="/ɜː/"), Card(front="x", back="/θ/")]) == ["bird"]


def test_each_line_read_on_its_own_then_joined(tmp_path, monkeypatch):
    """A natural voice given "vers. Les bras tendus vers lui…" in one text made words up:
    each line is read on its own, the mp3s joined into the one file."""
    from notosaurus_core import files

    monkeypatch.setattr(files, "_cache_root", lambda: tmp_path.parent / f"{tmp_path.name}-cache")  # restored after
    read = []

    async def synthesize(text, voice, path, rate):
        read.append(text)
        path.write_bytes(f"<{text}>".encode())

    monkeypatch.setattr(tts, "_synthesize", synthesize)
    path = asyncio.run(tts.tts("vers\nLes bras tendus vers lui.\nvers", "fr-FR-DeniseNeural", tmp_path))
    assert read == ["vers", "Les bras tendus vers lui.", "vers"]
    assert path.read_bytes() == b"<vers><Les bras tendus vers lui.><vers>"
    assert [p.name for p in tmp_path.iterdir()] == [path.name]  # no part left behind


def test_dictation_only(client, tmp_path):
    """The dictation card alone: its own note type (of the same family), heard then typed."""
    export = {
        "deck": "Dictée",
        "voice": "fr-FR-DeniseNeural",
        "dictation": True,
        "dictation_only": True,
        "cards": [{"front": "Le chat boit du …", "back": "lait"}, {"front": "Phrase 1", "back": "Il pleut."}],
    }
    package = apkg.export(client, export, tmp_path)
    (model,) = package.models.values()
    assert model["name"] == "Notosaurus dictation (audio) v3"
    (card,) = model["tmpls"]
    assert (
        card["qfmt"]
        == CONTEXT + f'<div class="dictation">🎧</div>{{{{Audio}}}}{PICTURE}<div>{{{{Front}}}}</div>{{{{type:Back}}}}'
    )  # the blank shown, a block of its own: the answer's comparison never glued to it (TYP-10)
    assert package.cards == 2  # one a note: no front → back card
    assert anki.family(model["name"]) == "text"  # a lesson's notes can switch to it and back
    nt = anki.note_type("fr-FR-DeniseNeural", True, True, dictation=False, dictation_only=True)
    assert [t["name"] for t in nt.templates] == ["Dictation"] and not nt.reverse  # alone, whatever else is on
    assert len(anki.note_type("", False, dictation_only=True).templates) == 1  # no voice: no dictation


def test_every_question_tells_its_deck():
    """Every note type's question shows the card's deck (Anki's {{Deck}}: the subject, a
    language's to answer in, and the lesson), the card alone saying neither; the answer
    too, by its question ({{FrontSide}}) or the line itself. Nothing added to the notes."""
    note_types = [
        anki.note_type("", False),
        anki.note_type("en-GB-x", True, typing=True, dictation=True),
        anki.note_type("en-GB-x", False, dictation_only=True),
        anki.cloze_note_type(),
        anki.choice_note_type(),
        anki.diagram_note_type("", typing=True),
    ]
    for nt in note_types:
        assert "Deck" not in nt.fields
        for t in nt.templates:
            assert t["qfmt"].startswith(CONTEXT), (nt.name, t["name"])
            assert t["afmt"].startswith(CONTEXT) or "{{FrontSide}}" in t["afmt"], (nt.name, t["name"])


def test_typed_answer_and_dictation(client, tmp_path):
    export = {
        "deck": "Espagnol",
        "voice": "es-ES-ElviraNeural",
        "typing": True,
        "dictation": True,
        "cards": [
            {"front": "la mère", "back": "la madre"},
            {"front": "aire du disque", "back": r"\(\pi r^2\)"},  # a formula: neither typed nor heard
        ],
    }
    package = apkg.export(client, export, tmp_path)
    by_name = {m["name"]: m for m in package.models.values()}
    typed = by_name["Notosaurus front/back typed + dictation (audio) v3"]
    recto, dictation = typed["tmpls"]
    assert recto["qfmt"].endswith("{{type:Back}}") and "{{type:Back}}" in recto["afmt"]
    assert "{{FrontSide}}" not in recto["afmt"]  # the box shown once
    assert dictation["qfmt"] == CONTEXT + f'<div class="dictation">🎧</div>{{{{Audio}}}}{PICTURE}{{{{type:Back}}}}'
    assert "Notosaurus front/back (audio) v3" in by_name  # the formula's note type, as before
    assert package.cards == 2 + 1

    # Without a voice, nothing to hear: no dictation card
    package = apkg.export(client, {**export, "voice": "", "cards": export["cards"][:1]}, tmp_path)
    assert [m["name"] for m in package.models.values()] == ["Notosaurus front/back typed (audio) v3"]


def test_plain_note_types_ids_from_their_options_and_version(client):
    """An id per note type, the same everywhere: from its options, and its version past the
    first (1.0.0's ids were the first's: test_note_types.test_a_new_version_a_new_id)."""
    assert anki._model(anki.note_type("es_ES", False)).model_id == anki._stable_id(
        "model", "TTS Anki es_ES", "False", "v3"
    )
    assert anki._model(anki.note_type("", True)).model_id == anki._stable_id("model", "audio", "True", "v3")
    typed = anki._model(anki.note_type("", False, typing=True)).model_id
    assert typed != anki._model(anki.note_type("", False)).model_id


def test_note_type_ids_are_unique():
    """A package carries note types by id: two different ones must never share it."""
    from itertools import product

    names: dict[int, set[str]] = {}
    for voice, reverse, typing, dictation in product(["", "es_ES", "es-ES-ElviraNeural"], *[[False, True]] * 3):
        nt = anki.note_type(voice, reverse, typing, dictation)
        names.setdefault(anki._model(nt).model_id, set()).add(nt.name)
    for nt in (anki.diagram_note_type("", t) for t in (False, True)):
        names.setdefault(anki._model(nt).model_id, set()).add(nt.name)
    assert all(len(n) == 1 for n in names.values())


def test_same_front_twice_one_note_each(anki, client, tmp_path):
    cards = [{"front": "le vol", "back": "el vuelo"}, {"front": "le vol", "back": "el robo"}]
    body = {"deck": "Espagnol", "cards": cards, "voice": ""}
    assert client.post("/api/anki/send", json=body).json()["added"] == 2
    corrected = {**body, "cards": [{**cards[0], "back": "el vuelo (avion)"}, cards[1]]}
    assert client.post("/api/anki/send", json=corrected).json()["updated"] == 2
    # In a package too: a GUID each
    package = apkg.export(client, body, tmp_path)
    assert len(set(package.guids)) == 2


def test_typed_answers_short_ones_only(client, tmp_path):
    """A lesson's answers typed: a conjugated form is, a definition (a sentence) isn't: it is
    said in one's own words, not typed again letter by letter."""
    cards = [
        {"front": "estar (présent du subjonctif, yo)", "back": "que yo esté"},
        {"front": "À quoi sert le subjonctif ?", "back": "À exprimer un souhait, une hypothèse"},
    ]
    package = apkg.export(client, {"deck": "D", "cards": cards, "typing": True}, tmp_path)
    names = {package.fields(n)[0]: package.models[n[1]]["name"] for n in package.notes}
    assert "typed" in names["estar (présent du subjonctif, yo)"]
    assert "typed" not in names["À quoi sert le subjonctif ?"]
    assert anki.typed("nous nous serions levés") and not anki.typed("À exprimer un souhait, une hypothèse")


def test_multiple_choice_and_true_false(client, tmp_path):
    lesson = client.post("/api/extract", data={"prompt": "QCM sur la Révolution"}).json()
    assert [len(c["choices"]) for c in lesson["cards"]] == [3, 3, 1, 1]
    synthesized.clear()
    body = {
        "deck": "D",
        "cards": lesson["cards"],
        "voice": "es-ES-ElviraNeural",
        "typing": True,
        "lesson_id": lesson["id"],
    }
    package = apkg.export(client, body, tmp_path)
    assert synthesized == []  # the options are read, not heard
    (model,) = package.models.values()  # neither typed nor with a sound: the same note type
    assert model["name"] == "Notosaurus multiple choice (audio) v3"
    fields = [f["name"] for f in model["flds"]]
    first = dict(zip(fields, package.fields(package.notes[0]), strict=True))
    assert first["Answer"] == "1789"
    assert first["Choices"].count("<li>") == 4 and "right" not in first["Choices"]
    assert (
        first["AnswerChoices"].count('class="wrong"') == 3 and '<li class="right">1789</li>' in first["AnswerChoices"]
    )

    # The order: fixed per card, the right one anywhere; true/false always alphabetical
    card = Card(front="En quelle année ?", back="1789", choices=["1715", "1799", "1804"])
    assert anki.choice_order(card) == anki.choice_order(card.model_copy())
    fronts = [f"Question {n}" for n in range(20)]
    firsts = {anki.choice_order(Card(front=f, back="right", choices=["a", "b", "c"]))[0] for f in fronts}
    assert "right" in firsts and len(firsts) > 1
    assert anki.choice_order(Card(front="x", back="Vrai", choices=["Faux"])) == ["Faux", "Vrai"]
    assert anki.choice_order(Card(front="y", back="Faux", choices=["Vrai"])) == ["Faux", "Vrai"]

    # Not a multiple choice: no wrong answer left, or a text with gaps
    assert not anki.is_choice(Card(front="q", back="r", choices=["  "]))
    assert not anki.is_choice(Card(front="en {{c1::1789}}", back="", choices=["x"]))


def test_fun_facts_in_anki(client, tmp_path):
    # In Anki: under the info, on the back; escaped like the other fields
    cards = [{"front": "la mère", "back": "la madre", "info": "f.", "fun_fact": "Vient du latin <mater>."}]
    package = apkg.export(client, {"deck": "D", "cards": cards}, tmp_path)
    info = package.notes[0][2].split("\x1f")[2]
    assert info == 'f.<div style="margin-top:8px;font-style:italic">💡 Vient du latin &lt;mater&gt;.</div>'


def test_where_a_picture_comes_from_kept_hidden(tmp_path):
    """A picture's source in its note's Source field: on no card template (never shown)."""
    from app.models import ExportRequest
    from notosaurus_core.models import PictureSource

    name = "picture-c1-0123abcd.jpg"
    picture = tmp_path / name
    picture.write_bytes(b"jpeg")
    found = PictureSource(
        source="commons",
        licence="Public domain",
        title="Prise de la Bastille",
        page="https://commons.wikimedia.org/wiki/File:Prise_de_la_Bastille.jpg",
    )
    cards = [
        Card(front="Qui est-ce ?", back="Louis XIV", picture=name, picture_source=found),
        Card(
            front="Le chat",
            back="el gato",
            picture=name,
            picture_source=PictureSource(source="photo"),
        ),
        Card(
            front="La Bastille ?",
            back="1789",
            choices=["1790"],
            picture=name,
            picture_source=PictureSource(source="drawn", model="gpt-image-2"),
        ),
        Card(
            front="Ce triangle ?",
            back="rectangle",
            choices=["isocèle"],
            picture=name,
            picture_source=PictureSource(
                source="drawn",
                model="gemini-x",
                engine="typst",
                made_with=["Typst 0.15.0", "ctz-euclide 0.3.0"],
                careful=True,
            ),
        ),
    ]
    req = ExportRequest(deck="Histoire", cards=cards, voice="")
    notes = anki.notes(req, pictures={0: picture, 1: picture, 2: picture, 3: picture})
    assert notes[0].fields["Source"] == (
        "Wikimedia Commons · Public domain · Prise de la Bastille · "
        '<a href="https://commons.wikimedia.org/wiki/File:Prise_de_la_Bastille.jpg">'
        "https://commons.wikimedia.org/wiki/File:Prise_de_la_Bastille.jpg</a>"
    )
    assert notes[1].fields["Source"] == "Own photo"
    assert notes[2].fields["Source"] == "Drawn by gpt-image-2"
    assert notes[3].fields["Source"] == "Drawn by gemini-x with Typst 0.15.0, ctz-euclide 0.3.0, carefully"
    for note in notes:
        assert all("Source" not in t["qfmt"] + t["afmt"] for t in note.nt.templates)  # never shown


def test_a_picture_whose_licence_asks_for_a_credit_credited_under_it(tmp_path):
    """CC BY, CC BY-SA: its author, its licence and where it was found under the picture, in its
    note's Picture (BackPicture) field, the note types unchanged; with the author in its Source
    field too. A public domain one as before: the picture alone."""
    from app.models import ExportRequest
    from notosaurus_core.models import PictureSource

    name = "picture-c1-0123abcd.jpg"
    picture = tmp_path / name
    picture.write_bytes(b"jpeg")
    fox = PictureSource(
        source="commons",
        licence="CC BY 4.0",
        author="Jo Martin",
        licence_url="https://creativecommons.org/licenses/by/4.0",
        page="https://commons.wikimedia.org/wiki/File:Fox.jpg",
    )
    cards = [
        Card(front="Le renard ?", back="the fox", picture=name, picture_source=fox),
        Card(
            front="Ce renard ?", back="roux", choices=["gris"], picture=name, picture_source=fox, picture_on_back=True
        ),
        Card(
            front="La Bastille ?",
            back="1789",
            picture=name,
            picture_source=PictureSource(source="commons", licence="Public domain"),
        ),
    ]
    notes = anki.notes(ExportRequest(deck="D", cards=cards, voice=""), pictures={0: picture, 1: picture, 2: picture})
    credit = (
        '<div class="notosaurus-credit" style="font-size: 0.7em; opacity: 0.75; margin-top: 0.3em; line-height: 1.3">'
        'Jo Martin · <a href="https://creativecommons.org/licenses/by/4.0">CC BY 4.0</a> · '
        '<a href="https://commons.wikimedia.org/wiki/File:Fox.jpg">Wikimedia Commons</a></div>'
    )
    assert notes[0].fields["Picture"] == f'<img src="{name}">{credit}'
    assert notes[1].fields["BackPicture"] == f'<img src="{name}">{credit}' and not notes[1].fields["Picture"]
    assert notes[2].fields["Picture"] == f'<img src="{name}">'
    assert notes[0].fields["Source"].startswith("Wikimedia Commons · CC BY 4.0 · by Jo Martin · ")


def test_a_source_page_is_a_web_link_or_none(tmp_path):
    """A picture's page is a link in the page and in the Anki note: an imported or shared
    lesson holding another kind of address (javascript:…) still loads, without it. An http:
    one kept (an Openverse picture's: its CC BY credit links to it)."""
    from app.models import ExportRequest, Lesson
    from notosaurus_core.models import PictureSource

    for page in (
        "javascript:alert(1)",
        " JavaScript:alert(1)",
        "data:text/html,x",
        "file:///etc/x",
        "ftp://x.org",
        "/x",
    ):
        assert PictureSource(source="commons", page=page).page == "", page
    for page in (
        "https://commons.wikimedia.org/wiki/File:A.jpg",
        "HTTPS://example.org",
        "http://www.flickr.com/photos/x/1",
    ):
        assert PictureSource(source="commons", page=page).page == page

    lesson = Lesson.model_validate(
        {
            "id": "L1",
            "deck": "Histoire",
            "prompt": "",
            "photo_count": 0,
            "created_at": "2026-01-01T00:00:00",
            "updated_at": "2026-01-01T00:00:00",
            "cards": [{"front": "f", "back": "b", "picture_source": {"source": "commons", "page": "javascript:x"}}],
        }
    )
    assert lesson.cards[0].picture_source == PictureSource(source="commons")

    name = "picture-c1-0123abcd.jpg"
    (tmp_path / name).write_bytes(b"jpeg")
    card = Card(front="f", back="b", picture=name, picture_source={"source": "commons", "page": "javascript:x"})
    (note,) = anki.notes(ExportRequest(deck="D", cards=[card], voice=""), pictures={0: tmp_path / name})
    assert "href" not in note.fields["Source"]


def test_an_http_source_page_kept_through_a_load_and_a_save(client, tmp_path):
    """A lesson saved with an Openverse picture whose page is an http: address (before #764
    blanked them): read, then saved again by the page, its link still there, and in its note."""
    import json

    from app import lessons
    from app.models import ExportRequest

    page = "http://www.flickr.com/photos/someone/123"
    lesson = client.post("/api/extract", data={"prompt": "10 mots courants, recto : image du mot"}).json()
    path = lessons.existing_folder(lesson["id"]) / "lesson.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["cards"][0]["picture_source"] = {"source": "openverse", "licence": "CC BY 2.0", "page": page}
    path.write_text(json.dumps(saved), encoding="utf-8")  # as an older version wrote it

    loaded = client.get(f"/api/lessons/{lesson['id']}").json()
    assert loaded["cards"][0]["picture_source"]["page"] == page
    saving = client.put(f"/api/lessons/{lesson['id']}", json={"deck": loaded["deck"], "cards": loaded["cards"]})
    assert saving.status_code == 200
    again = json.loads(path.read_text(encoding="utf-8"))
    assert again["cards"][0]["picture_source"]["page"] == page

    name = "picture-c1-0123abcd.jpg"
    (tmp_path / name).write_bytes(b"jpeg")
    card = Card.model_validate({**loaded["cards"][0], "picture": name})
    (note,) = anki.notes(ExportRequest(deck="D", cards=[card], voice=""), pictures={0: tmp_path / name})
    assert f'<a href="{page}">' in note.fields["Source"]


def test_a_picture_on_a_dictation_keeps_it_a_dictation():
    """TYP-07: a dictation's card with a picture was sent as a picture card (not heard on its
    question, the sound with the answer). A picture is any card's: still the dictation, heard
    then typed, its picture on the question (what the word is, never how it is written)."""
    from pathlib import Path

    from app.models import ExportRequest

    req = ExportRequest(
        deck="Dictée",
        voice="fr-FR-DeniseNeural",
        dictation=True,
        dictation_only=True,
        cards=[Card(id="c1", front="Il habite une …", back="maison", picture="maison.jpg")],
    )
    (note,) = anki.notes(req, audio={}, pictures={0: Path("maison.jpg")})
    assert note.nt.name == "Notosaurus dictation (audio) v3"
    (template,) = note.nt.templates
    assert (
        template["qfmt"].index("{{Audio}}")
        < template["qfmt"].index("{{Picture}}")
        < template["qfmt"].index("{{type:Back}}")
    )
    assert (note.fields["Picture"], note.fields["BackPicture"]) == ('<img src="maison.jpg">', "")
    assert note.key == "c1"  # with a picture: its id (their fronts are often all the same)


def test_a_note_is_its_cards_own_whatever_its_front():
    """A note's key, so its GUID, is its card's id, never its front: a corrected front stays
    the same note (a package imported again updates it), two cards of the same front ("le
    vol": vuelo, robo) and dictations whose fronts are all the blank are notes of their own.
    No lesson, no card id: the front (as the Android app's), never ":0" (every lesson's first)."""
    import genanki

    from app.models import ExportRequest

    def keyed(*cards, lesson="L1"):
        notes = anki.notes(ExportRequest(deck="Espagnol", lesson_id=lesson, cards=list(cards)))
        return [n.key for n in notes], anki.guids(notes)

    keys, guids = keyed(Card(id="c1", front="la mère", back="la madre"))
    assert keys == ["c1"] and guids == [genanki.guid_for("Espagnol", "c1")]
    assert keyed(Card(id="c1", front="la maman", back="la madre"))[1] == guids  # its front corrected
    vuelo, robo = Card(id="a", front="le vol", back="el vuelo"), Card(id="b", front="le vol", back="el robo")
    assert keyed(vuelo, robo)[0] == ["a", "b"]
    dictation = ExportRequest(
        deck="Dictée",
        lesson_id="L1",
        dictation_only=True,
        cards=[Card(front="", back="chaton"), Card(front="", back="bateau")],
    )
    assert [n.key for n in anki.notes(dictation)] == ["L1:0", "L1:1"]  # both "…": their places
    assert keyed(Card(front="la mère", back="la madre"), lesson="")[0] == ["la mère"]


def test_a_dictation_card_without_front_still_sent():
    """ANK-08: a dictation alone whose cards have no front (the AI wrote none; a lesson made
    before cards.blank_dictations gave one) was never in Anki, the page saying "nothing to
    change". Sent with its blank, "…", heard with the sound made for it (the word, once)."""
    from pathlib import Path

    from app.models import ExportRequest

    req = ExportRequest(
        deck="Dictée",
        voice="fr-FR-DeniseNeural",
        dictation=True,
        dictation_only=True,
        cards=[Card(id="c1", front="", back="chaton"), Card(id="c2", front="", back="")],
    )
    sound = Path("chaton.mp3")
    (note,) = anki.notes(req, audio={tts.spoken(req.cards[0], True): sound})
    assert note.nt.name == "Notosaurus dictation (audio) v3"
    assert note.fields["Front"] == "…" and note.fields["Audio"] == "[sound:chaton.mp3]"
    assert req.cards[0].front == ""  # the lesson's card as it is


def test_cards_not_sent_are_counted(client, anki):
    """A card with nothing to ask or to answer: no note, and the send says how many (the
    page warns of them: never "nothing to change" when cards were left out)."""
    cards = [{"front": "la mère", "back": "la madre"}, {"front": "le père", "back": ""}]
    res = client.post("/api/anki/send", json={"deck": "Espagnol", "cards": cards}).json()
    assert (res["added"], res["skipped"]) == (1, 1)


def test_a_sound_on_either_side_and_a_text_with_gaps_heard(client, tmp_path):
    """A sound a side (Card.sound), each reading its side: a plain card's front, a sentence
    with gaps whole on both sides (its front a dictation), a multiple choice's question; each in
    its field ("FrontAudio", "Audio") with an edge-tts voice; none where the card says none."""
    synthesized.clear()
    body = {
        "deck": "Anglais",
        "voice": "es-ES-ElviraNeural",
        "cards": [
            {"front": "the cat", "back": "le chat", "sound": "front"},
            {"front": "I {{c1::helped}} my mum.", "back": "", "sound": "both"},
            {"front": "Which year?", "back": "1789", "choices": ["1790"], "sound": "front"},
            {"front": "le chien", "back": "the dog", "sound": "none"},
        ],
    }
    package = apkg.export(client, body, tmp_path)
    assert sorted(synthesized) == sorted(["the cat", "I helped my mum.", "Which year?"])  # the gaps' once
    by_model = {}
    for note in package.notes:
        by_model.setdefault(package.models[note[1]]["name"], []).append(package.fields_by_name(note))
    sound = lambda text: f"[sound:{tts.filename(text, 'es-ES-ElviraNeural')}]"  # noqa: E731
    cat, dog = by_model["Notosaurus front/back (audio) v3"]
    assert (cat["FrontAudio"], cat["Audio"]) == (sound("the cat"), "")
    assert (dog["FrontAudio"], dog["Audio"]) == ("", "")
    (gaps,) = by_model["Notosaurus cloze (audio) v3"]
    assert (gaps["FrontAudio"], gaps["Audio"]) == (sound("I helped my mum."), sound("I helped my mum."))
    (year,) = by_model["Notosaurus multiple choice (audio) v3"]
    assert (year["FrontAudio"], year["Audio"]) == (sound("Which year?"), "")


def test_a_sound_read_by_anki_its_text_in_its_field():
    """An Anki voice (a locale): each side's field holds its text, {{tts}} reading it when it
    says something; no mp3."""
    req = anki.ExportRequest(
        deck="D", voice="en_US", cards=[Card(front="I {{c1::helped}} my mum.", back="", sound="both")]
    )
    (note,) = anki.notes(req)
    assert (note.fields["FrontAudio"], note.fields["Audio"]) == ("I helped my mum.", "I helped my mum.")
    assert note.media == []
    assert "{{#FrontAudio}}{{tts en_US:FrontAudio}}{{/FrontAudio}}" in note.nt.templates[0]["qfmt"]


def test_a_text_with_gaps_gets_its_picture(tmp_path):
    """A sentence with gaps' picture, as any card's: on its question, or with its answer."""
    picture = tmp_path / "picture-a-12345678.jpg"
    picture.write_bytes(b"jpg")
    for on_back in (False, True):
        card = Card(front="Thanksgiving is in {{c1::November}}.", back="", picture_on_back=on_back)
        (note,) = anki.notes(anki.ExportRequest(deck="D", voice="", cards=[card]), pictures={0: picture})
        shown = f'<img src="{picture.name}">'
        assert (note.fields["Picture"], note.fields["BackPicture"]) == (("", shown) if on_back else (shown, ""))
        assert note.media == [picture]


@pytest.mark.parametrize("route", ["/api/export", "/api/export/shared", "/api/anki/send"])
def test_a_package_built_off_the_servers_loop(client, tmp_path, monkeypatch, route):
    """A package being built (up to 50 lessons, their photos cropped), or notes gathered for
    Anki, leave the server answering: another request answered meanwhile, not once done."""
    from app.routes import anki as anki_routes
    from app.routes import generation

    entered, release, answered = threading.Event(), threading.Event(), []

    def build(*args, **kwargs):
        entered.set()
        answered.append(release.wait(10))  # False: the other request waited for it
        path = tmp_path / f"built-{len(answered)}.apkg"
        path.write_bytes(b"apkg")
        return [] if route == "/api/anki/send" else str(path)

    if route == "/api/anki/send":
        monkeypatch.setattr(anki_routes, "notes", build)
    else:
        monkeypatch.setattr(generation, "build_shared_apkg" if "shared" in route else "build_apkg", build)
    body = {"lessons": [extract_lesson(client)["id"]]} if "shared" in route else EXPORT
    done = []
    other = threading.Thread(target=lambda: done.append(client.post(route, json=body)))
    other.start()
    try:
        assert entered.wait(10)
        assert client.get("/api/children").status_code == 200
    finally:
        release.set()
        other.join(10)
    assert answered == [True] and done
    if route != "/api/anki/send":  # sent: to no Anki here
        assert done[0].status_code == 200 and done[0].content == b"apkg"


@pytest.mark.parametrize("route", ["/api/export", "/api/export/shared", "/api/anki/send"])
def test_a_lessons_images_gathered_one_export_at_a_time(client, monkeypatch, route):
    """Gathering a lesson's diagram images removes the ones it no longer uses: done in a
    thread, it holds media.exporting, so that two exports at once never remove an image the
    other's package or notes are being made from."""
    from app import media

    held = []
    gather = media.diagram_images

    def diagram_images(req, lesson):
        held.append(media.exporting.locked())
        return gather(req, lesson)

    monkeypatch.setattr(media, "diagram_images", diagram_images)
    lesson = extract_lesson(client)
    body = {"lessons": [lesson["id"]]} if "shared" in route else {**EXPORT, "lesson_id": lesson["id"]}
    client.post(route, json=body)
    assert held and all(held)
