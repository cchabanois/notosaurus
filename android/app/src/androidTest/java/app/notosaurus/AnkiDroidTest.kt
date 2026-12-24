package app.notosaurus

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.ichi2.anki.FlashCardsContract
import com.ichi2.anki.api.AddContentApi
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** Anki.kt against AnkiDroid's real API (the JVM tests use a fake). */
@RunWith(AndroidJUnit4::class)
class AnkiDroidTest {
    private val run = System.currentTimeMillis() // AnkiDroid keeps the cards: each run its own
    private val types = NoteTypes.parse(Device.context.assets.open("web/note-types.json").use { it.readBytes().decodeToString() })

    @Before fun ready() = Device.ankiDroidReady()

    @Test
    fun cardsIntoTheirDecksAndNotTwice() {
        val anki = Anki(Device.context)
        val deck = Deck(
            "Notosaurus test $run",
            listOf(
                Card("chat $run", "gato", info = "nom masculin", subdeck = "Animaux", tags = listOf("famille proche")),
                Card("chien $run", "perro", subdeck = "Animaux"),
                Card("la Révolution commence en {{c1::1789}} $run", ""), // gaps: Anki's cloze
            ),
        )
        val first = anki.send(deck, Media(lesson = "a-$run"))
        assertEquals(3, first.added)
        assertEquals(0, first.skipped)
        assertTrue(anki.deckNames().contains("Notosaurus test $run::Animaux"))

        // Sent again, unchanged: the same notes, nothing added nor updated
        val again = anki.send(deck, Media(lesson = "a-$run"))
        assertEquals(listOf(0, 0, 0), listOf(again.added, again.updated, again.duplicates))

        // Another lesson with the same words: notes of its own, lesson A's left as they are (as
        // the computer: the same front in another lesson is fine)
        val other = anki.send(deck, Media(lesson = "b-$run"))
        assertEquals(listOf(3, 0, 0), listOf(other.added, other.updated, other.duplicates))
        assertEquals(3, anki.lessonNotes("a-$run")!!.size)
    }

    @Test
    fun aNoteTypeOfAnOlderAppBroughtUpToDate() {
        val anki = Anki(Device.context)
        anki.send(Deck("Notosaurus test $run", listOf(Card("soleil $run", "sol"))))
        val type = types["text"]
        val api = AddContentApi(Device.context)
        val model = Uri.withAppendedPath(FlashCardsContract.Model.CONTENT_URI, api.modelList!!.entries.first { it.value == type.name }.key.toString())
        val resolver = Device.context.contentResolver

        // As an older app made it: another template, another style (no signature)
        val old = android.content.ContentValues().apply {
            put(FlashCardsContract.CardTemplate.QUESTION_FORMAT, "{{Front}} (old)")
            put(FlashCardsContract.CardTemplate.ANSWER_FORMAT, "{{Back}} (old)")
        }
        resolver.update(Uri.withAppendedPath(Uri.withAppendedPath(model, "templates"), "0"), old, null, null)
        resolver.update(model, android.content.ContentValues().apply { put(FlashCardsContract.Model.CSS, ".card { color: red; }") }, null, null)

        // The next send (a new run of the app): brought up to date, the note kept
        assertEquals(1, Anki(Device.context).send(Deck("Notosaurus test $run", listOf(Card("lune $run", "luna")))).added)
        val template = resolver.query(Uri.withAppendedPath(Uri.withAppendedPath(model, "templates"), "0"), arrayOf(FlashCardsContract.CardTemplate.QUESTION_FORMAT, FlashCardsContract.CardTemplate.ANSWER_FORMAT), null, null, null)!!
            .use { c -> c.moveToFirst(); c.getString(0) to c.getString(1) }
        assertEquals(type.cards[0].front to type.cards[0].back, template)
        val css = resolver.query(model, arrayOf(FlashCardsContract.Model.CSS), null, null, null)!!.use { c -> c.moveToFirst(); c.getString(0) }
        assertTrue(css, "version ${type.signature}:" in css)
        assertEquals(1, api.findDuplicateNotes(api.modelList!!.entries.first { it.value == type.name }.key, "soleil $run").size)
    }

    /** A note type lacking fields under today's name (never made so since note types have
     * versions: kept for safety): AnkiDroid can't add them, and templates naming them would show
     * an error on every card. Kept as it is, its cards still sent. */
    @Test
    fun aNoteTypeLackingFieldsKeptAsItIs() {
        val type = types["text+reverse+typing+dictation"]
        val api = AddContentApi(Device.context)
        assumeTrue("made already on this device", api.modelList!!.values.none { it == type.name })
        val old = listOf("Front", "Back", "Info", "Audio", "Explanation", "Mnemonic") // the 1.0.0's
        api.addNewCustomModel(type.name, old.toTypedArray(), arrayOf("Front → Back"), arrayOf("{{Front}} (old)"), arrayOf("{{Back}} (old)"), ".card {}", null, 0)
        val sent = Anki(Device.context).send(
            Deck("Notosaurus test $run", listOf(Card("nuage $run", "nube", id = "n-$run"))), Media(), Options(reverse = true, typing = true, dictation = true),
        )
        assertEquals(1, sent.added)
        val model = api.modelList!!.entries.first { it.value == type.name }.key
        val front = Device.context.contentResolver.query(
            Uri.withAppendedPath(Uri.withAppendedPath(Uri.withAppendedPath(FlashCardsContract.Model.CONTENT_URI, model.toString()), "templates"), "0"),
            arrayOf(FlashCardsContract.CardTemplate.QUESTION_FORMAT), null, null, null,
        )!!.use { c -> c.moveToFirst(); c.getString(0) }
        assertEquals("{{Front}} (old)", front) // never a template naming a field it lacks
    }

    @Test
    fun aSearchOpensAnkiDroidsBrowserEachTime() {
        // Each call a browser of its own on top (the link processed again, not AnkiDroid only
        // brought back as it was left: what a phone did with the same link twice)
        val anki = Anki(Device.context)
        val seen = mutableSetOf<String>()
        repeat(2) { time ->
            assertTrue(anki.browse("tag:notosaurus"))
            seen += waitForTop("com.ichi2.anki/.CardBrowser", seen, "AnkiDroid's browser, time ${time + 1}")
        }
        Device.shell("input keyevent KEYCODE_HOME") // back from AnkiDroid: not on top of the next test's
    }

    /** The resumed activity once it is `activity`, a record not in `before`; its record. */
    private fun waitForTop(activity: String, before: Set<String>, what: String): String {
        val deadline = System.currentTimeMillis() + 15_000
        var top = ""
        while (System.currentTimeMillis() < deadline) {
            top = Device.shell("dumpsys activity activities").lines().firstOrNull { "ResumedActivity" in it }.orEmpty().trim()
            val record = Regex("""ActivityRecord\{(\w+)""").find(top)?.groupValues?.get(1).orEmpty()
            if (activity in top && record !in before) return record
            Thread.sleep(300)
        }
        error("$what not on top: $top")
    }

    @Test
    fun anotherLessonsNoteTypeBroughtUpToDateToo() {
        // A text with gaps sent once: its note type in AnkiDroid
        Anki(Device.context).send(Deck("Notosaurus test $run", listOf(Card("Le {{c1::soleil}} brille $run", ""))))
        val type = types["cloze"]
        val api = AddContentApi(Device.context)
        val model = Uri.withAppendedPath(FlashCardsContract.Model.CONTENT_URI, api.modelList!!.entries.first { it.value == type.name }.key.toString())
        val resolver = Device.context.contentResolver
        resolver.update(model, android.content.ContentValues().apply { put(FlashCardsContract.Model.CSS, ".card { color: red; }") }, null, null)

        // A lesson without any gap sent next (a new run of the app): the cloze type brought up to date all the same
        Anki(Device.context).send(Deck("Notosaurus test $run", listOf(Card("étoile $run", "estrella"))))
        val css = resolver.query(model, arrayOf(FlashCardsContract.Model.CSS), null, null, null)!!.use { c -> c.moveToFirst(); c.getString(0) }
        assertTrue(css, "version ${type.signature}:" in css)
    }

    @Test
    fun theLessonsDeckChangedItsCardsMove() {
        val anki = Anki(Device.context)
        val lesson = "move-$run"
        val cards = listOf(Card("rouge $run", "rojo", subdeck = "Couleurs"), Card("bleu $run", "azul"))
        assertEquals(2, anki.send(Deck("Notosaurus test $run", cards), Media(lesson = lesson)).added)
        val notes = anki.lessonNotes(lesson)!!

        // Sent again to another deck: the same notes, their cards moved there
        val moved = anki.send(Deck("Notosaurus test $run::5ème", cards), Media(lesson = lesson))
        assertEquals(listOf(0, 2), listOf(moved.added, moved.moved))
        assertEquals(notes.sorted(), anki.lessonNotes(lesson)!!.sorted())
        val decks = notes.flatMap { note ->
            val uri = Uri.withAppendedPath(Uri.withAppendedPath(FlashCardsContract.Note.CONTENT_URI, note.toString()), "cards")
            Device.context.contentResolver.query(uri, arrayOf(FlashCardsContract.Card.DECK_ID), null, null, null)!!.use { c ->
                buildList { while (c.moveToNext()) add(c.getLong(0)) }
            }
        }.map { AddContentApi(Device.context).deckList!![it] }
        assertEquals(setOf("Notosaurus test $run::5ème::Couleurs", "Notosaurus test $run::5ème"), decks.toSet())

        // Sent again as it is: nothing moves
        assertEquals(0, anki.send(Deck("Notosaurus test $run::5ème", cards), Media(lesson = lesson)).moved)
    }

    @Test
    fun aCorrectedFrontUpdatesItsOwnNote() {
        val anki = Anki(Device.context)
        val lesson = "front-$run"
        val card = Card("vert $run", "verde", id = "c1-$run")
        val first = anki.send(Deck("Notosaurus test $run", listOf(card)), Media(lesson = lesson))
        assertEquals(1, first.added)
        val note = first.notes.getValue("c1-$run")

        // Its front corrected, sent with the notes of the last send: the same note, updated
        val corrected = card.copy(front = "le vert $run")
        val again = anki.send(Deck("Notosaurus test $run", listOf(corrected)), Media(lesson = lesson, sentBefore = first.notes))
        assertEquals(listOf(0, 1), listOf(again.added, again.updated))
        assertEquals(mapOf("c1-$run" to note), again.notes)
        assertEquals("le vert $run", AddContentApi(Device.context).getNote(note)!!.fields[0])
        assertEquals(listOf(note), anki.lessonNotes(lesson))
    }

    @Test
    fun notesNoCardHasAnyMoreAreFound() {
        val anki = Anki(Device.context)
        val lesson = "left-$run"
        val cards = listOf(Card("jaune $run", "amarillo", id = "j-$run"), Card("noir $run", "negro", id = "n-$run"))
        val first = anki.send(Deck("Notosaurus test $run", cards), Media(lesson = lesson))
        assertEquals(emptyList<Leftover>(), anki.leftovers(lesson, first.notes.values.toSet()))

        // "noir" deleted from the lesson: its note is left, with its text and deck
        val again = anki.send(Deck("Notosaurus test $run", cards.take(1)), Media(lesson = lesson, sentBefore = first.notes))
        val left = anki.leftovers(lesson, again.notes.values.toSet())
        assertEquals(listOf(first.notes.getValue("n-$run")), left.map { it.id })
        assertEquals("noir $run", left.single().text)
        assertEquals("Notosaurus test $run", left.single().deck)
        assertEquals(1, anki.delete(left.map { it.id }))
    }

    @Test
    fun completeCardsUpdatedThenDeletedWithTheLesson() {
        val anki = Anki(Device.context)
        val lesson = "test-$run"
        val card = Card("la mère $run", "la madre", info = "nom", funFact = "Du latin mater.", explanation = "Mère se dit madre.", mnemonic = "maternelle")
        val options = Options(reverse = true, typing = true)
        assertEquals(1, anki.send(Deck("Notosaurus test $run", listOf(card)), Media(lesson = lesson), options).added)

        // Its note type: front → back and back → front, each typed; its helps and "did you know"
        val api = AddContentApi(Device.context)
        val name = types["text+reverse+typing"].name
        val model = api.modelList!!.entries.first { it.value == name }.key
        val note = api.findDuplicateNotes(model, card.front).single()
        assertEquals(listOf("Mère se dit madre.", "maternelle"), listOf("Explanation", "Mnemonic").map { field(model, note.fields, it) })
        assertTrue(note.fields[2], note.fields[2].contains("💡 Du latin mater."))
        assertTrue(Anki.lessonTag(lesson) in note.tags)
        assertEquals(2, api.previewNewNote(model, note.fields)!!.size) // two cards

        // Corrected, sent again: the same note, updated
        val corrected = anki.send(Deck("Notosaurus test $run", listOf(card.copy(back = "la mamá"))), Media(lesson = lesson), options)
        assertEquals(listOf(0, 1), listOf(corrected.added, corrected.updated))
        assertEquals("la mamá", api.findDuplicateNotes(model, card.front).single().fields[1])

        // Found by the lesson's tag, deleted with it
        val notes = anki.lessonNotes(lesson)!!
        assertEquals(listOf(note.id), notes)
        assertEquals(1, anki.delete(notes))
        assertEquals(emptyList<Long>(), anki.lessonNotes(lesson))
    }

    @Test
    fun aTestsTagPutOnItsNotesAndTakenOff() {
        val anki = Anki(Device.context)
        val lesson = "exam-$run"
        val cards = listOf(Card("gris $run", "gris", id = "g-$run", tags = listOf("couleurs")), Card("blanc $run", "blanco", id = "b-$run"))
        val sent = anki.send(Deck("Notosaurus test $run", cards), Media(lesson = lesson))
        val (grey, white) = listOf(sent.notes.getValue("g-$run"), sent.notes.getValue("b-$run"))
        val api = AddContentApi(Device.context)
        api.updateNoteTags(white, api.getNote(white)!!.tags + "mon_tag") // one the user put in AnkiDroid
        val exam = "Exam::Interro_$run"

        // Put on both: every other tag kept, AnkiDroid's search finds them
        assertTrue(anki.retag(mapOf(exam to setOf(grey, white)), emptyMap()))
        assertEquals(setOf("couleurs", "notosaurus", Anki.lessonTag(lesson), exam), api.getNote(grey)!!.tags)
        assertEquals(setOf("notosaurus", Anki.lessonTag(lesson), "mon_tag", exam), api.getNote(white)!!.tags)
        assertEquals(setOf(grey, white), search("tag:$exam"))

        // The lesson sent again: the test's tag stays
        anki.send(Deck("Notosaurus test $run", cards), Media(lesson = lesson, sentBefore = sent.notes))
        assertEquals(setOf(grey, white), search("tag:$exam"))

        // Taken off one (its card out of the test), another test's put on it: nothing else touched
        assertTrue(anki.retag(mapOf("Exam::Brevet_$run" to setOf(white)), mapOf(exam to setOf(white))))
        assertEquals(setOf("notosaurus", Anki.lessonTag(lesson), "mon_tag", "Exam::Brevet_$run"), api.getNote(white)!!.tags)
        assertEquals(setOf(grey), search("tag:$exam"))

        // A note deleted in AnkiDroid meanwhile: the others tagged all the same
        assertEquals(1, anki.delete(listOf(grey)))
        assertTrue(anki.retag(emptyMap(), mapOf("Exam::Brevet_$run" to setOf(grey, white))))
        assertEquals(setOf("notosaurus", Anki.lessonTag(lesson), "mon_tag"), api.getNote(white)!!.tags)
    }

    /** The notes AnkiDroid's search finds. */
    private fun search(query: String): Set<Long> = Device.context.contentResolver.query(
        FlashCardsContract.Note.CONTENT_URI, arrayOf(FlashCardsContract.Note._ID), query, null, null,
    )?.use { c -> buildSet { while (c.moveToNext()) add(c.getLong(0)) } }.orEmpty()

    @Test
    fun theBacksSoundIntoAnkiDroidsMedia() {
        val anki = Anki(Device.context)
        val lesson = "sound-$run"
        fun mp3(name: String) = File(Device.context.filesDir, "audio/$name-$run.mp3").apply {
            parentFile!!.mkdirs()
            writeBytes(ByteArray(64) { (it + name.length).toByte() }) // AnkiDroid doesn't read it: any bytes
        }
        val card = Card("le chat $run", "el gato", id = "s-$run")
        val first = anki.send(Deck("Notosaurus test $run", listOf(card)), Media(audio = mapOf("el gato" to mp3("gato")), lesson = lesson))
        assertEquals(1, first.added)
        val api = AddContentApi(Device.context)
        val note = first.notes.getValue("s-$run")
        val sound = soundOf(api.getNote(note)!!.fields)
        assertTrue(sound, sound.startsWith("gato-$run"))
        assertTrue("$sound not in AnkiDroid's media", sound in media())

        // Sent again as it is: the same note, its sound not copied again
        val again = anki.send(Deck("Notosaurus test $run", listOf(card)), Media(audio = mapOf("el gato" to mp3("gato")), lesson = lesson, sentBefore = first.notes))
        assertEquals(listOf(0, 0), listOf(again.added, again.updated))
        assertEquals(sound, soundOf(api.getNote(note)!!.fields))
        assertEquals(listOf(sound), media().filter { it.startsWith("gato-$run") })

        // Its back corrected, a new sound: the note's field says the new one
        val corrected = card.copy(back = "la gata")
        val fixed = anki.send(Deck("Notosaurus test $run", listOf(corrected)), Media(audio = mapOf("la gata" to mp3("gata")), lesson = lesson, sentBefore = first.notes))
        assertEquals(listOf(0, 1), listOf(fixed.added, fixed.updated))
        val now = soundOf(api.getNote(note)!!.fields)
        assertTrue(now, now.startsWith("gata-$run") && now in media())
    }

    /** A text with gaps heard on both sides (its sound) and with its picture, as any card (note
     * types v3): its question's sound and its answer's (the whole text: a dictation, then its answer), its picture, each
     * in its field of its cloze note type, the files in AnkiDroid's media. */
    @Test
    fun aTextWithGapsHeardOnBothSidesWithItsPicture() {
        val anki = Anki(Device.context)
        val lesson = "gaps-$run"
        fun mp3(name: String) = File(Device.context.filesDir, "audio/$name-$run.mp3").apply {
            parentFile!!.mkdirs()
            writeBytes(ByteArray(64) { (it + name.length).toByte() })
        }
        val picture = File(Device.context.filesDir, "lessons/$lesson/images/picture-g-$run.jpg").apply {
            parentFile!!.mkdirs()
            outputStream().use { Bitmap.createBitmap(20, 20, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.JPEG, 80, it) }
        }
        val card = Card("I {{c1::helped}} my mum $run.", "", id = "g-$run", picture = picture.name, sound = "both")
        val (front, back) = Speech.spokenSides(card, false)
        assertEquals("I helped my mum $run." to "I helped my mum $run.", front to back)
        val audio = mapOf(back to mp3("whole"))
        val sent = anki.send(Deck("Notosaurus test $run", listOf(card)), Media(audio = audio, pictures = mapOf(picture.name to picture), lesson = lesson))
        assertEquals(1, sent.added)
        val api = AddContentApi(Device.context)
        val note = api.getNote(sent.notes.getValue("g-$run"))!!
        val model = noteModel(note.id)
        assertEquals(types["cloze"].name, api.modelList!![model])
        assertTrue(field(model, note.fields, "FrontAudio").startsWith("[sound:whole-$run"))
        assertTrue(field(model, note.fields, "Audio").startsWith("[sound:whole-$run"))
        assertTrue(field(model, note.fields, "Picture").startsWith("<img"))
        assertTrue(media().any { it.startsWith("whole-$run") })
    }

    /** Release test (build 425): AnkiDroid holds the note types of an older Notosaurus (the
     * computer's 1.0.0, synced; a test build), the same names, without a picture's fields
     * (Picture, BackPicture, Id, Source). A lesson with a picture sent from the phone alone: its
     * cards in today's version of the note type (in English, "… v2", made here), the picture there, and its
     * notes just added never offered as leftovers (found by their key, an Id the old one lacks:
     * "delete the 5 from Anki" deleted the lesson just sent). */
    @Test
    fun aPictureSentWhereAnOlderNoteTypeLacksItsFields() {
        val anki = Anki(Device.context)
        val api = AddContentApi(Device.context)
        val type = types["text"]
        val older = "Notosaurus recto/verso (audio)" // as 1.0.0 named it
        assertTrue("today's another name", older != type.name)
        if (api.modelList!!.values.none { it == older }) {
            val fields = listOf("Front", "Back", "Info", "Audio", "Explanation", "Mnemonic") // the 1.0.0's
            api.addNewCustomModel(older, fields.toTypedArray(), arrayOf("Recto → Verso"), arrayOf("{{Front}}"), arrayOf("{{Back}}"), ".card {}", null, 0)
        }
        val lesson = "older-$run"
        val picture = File(Device.context.filesDir, "lessons/$lesson/images/picture-o-$run.jpg").apply {
            parentFile!!.mkdirs()
            outputStream().use { Bitmap.createBitmap(20, 20, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.JPEG, 80, it) }
        }
        val cards = listOf(Card("le hibou $run", "el búho", id = "o-$run", picture = picture.name), Card("la chouette $run", "la lechuza", id = "c-$run"))
        val sent = anki.send(Deck("Notosaurus test $run", cards), Media(pictures = mapOf(picture.name to picture), lesson = lesson))
        assertEquals(2, sent.added)
        val note = api.getNote(sent.notes.getValue("o-$run"))!!
        val model = noteModel(note.id)
        assertEquals(type.name, api.modelList!![model])
        assertTrue(field(model, note.fields, "Picture").startsWith("<img"))
        assertEquals(emptyList<Leftover>(), anki.leftovers(lesson, sent.notes.values.toSet() + sent.fresh))
    }

    @Test
    fun aPictureCardSentAgainKeepsItsPicture() {
        val anki = Anki(Device.context)
        val lesson = "pic-$run"
        val picture = File(Device.context.filesDir, "lessons/$lesson/images/picture-p-$run.jpg").apply {
            parentFile!!.mkdirs()
            outputStream().use { Bitmap.createBitmap(20, 20, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.JPEG, 80, it) }
        }
        val deck = Deck("Notosaurus test $run", listOf(Card("le renard $run", "el zorro", id = "p-$run", picture = picture.name)))
        val first = anki.send(deck, Media(pictures = mapOf(picture.name to picture), lesson = lesson))
        assertEquals(1, first.added)
        val note = AddContentApi(Device.context).getNote(first.notes.getValue("p-$run"))!!
        val model = noteModel(note.id)
        assertEquals(types["text"].name, AddContentApi(Device.context).modelList!![model]) // a picture is any card's
        assertTrue(field(model, note.fields, "Picture").startsWith("<img"))

        // Sent again with the last send's notes: nothing updated, the picture not copied again
        val again = anki.send(deck, Media(pictures = mapOf(picture.name to picture), lesson = lesson, sentBefore = first.notes))
        assertEquals(listOf(0, 0), listOf(again.added, again.updated))
        assertEquals(1, media().count { it.startsWith("picture-p-$run") })
    }

    /** Cards with only a picture on their question were left out: AnkiDroid takes them, each its own
     * note with a card to review, found again when the lesson is sent again. */
    @Test
    fun aPictureAloneOnTheQuestionIsSent() {
        val anki = Anki(Device.context)
        val lesson = "pic-only-$run"
        val pictures = listOf("x", "y").associate { n ->
            val file = File(Device.context.filesDir, "lessons/$lesson/images/picture-$n-$run.jpg").apply {
                parentFile!!.mkdirs()
                outputStream().use { Bitmap.createBitmap(20, 20, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.JPEG, 80, it) }
            }
            file.name to file
        }
        val (x, y) = pictures.keys.toList()
        val cards = listOf(Card("", "el zorro", id = "x-$run", picture = x), Card("", "el perro", id = "y-$run", picture = y), Card("", "el sol", id = "z-$run"))
        val first = anki.send(Deck("Notosaurus test $run", cards), Media(pictures = pictures, lesson = lesson))
        assertEquals(listOf(2, 1), listOf(first.added, first.skipped))
        assertEquals(setOf("x-$run", "y-$run"), first.notes.keys)
        val note = AddContentApi(Device.context).getNote(first.notes.getValue("x-$run"))!!
        val model = noteModel(note.id)
        assertEquals(listOf("", "el zorro"), listOf(field(model, note.fields, "Front"), field(model, note.fields, "Back")))
        assertTrue(field(model, note.fields, "Picture").startsWith("<img"))
        val toReview = Uri.withAppendedPath(Uri.withAppendedPath(FlashCardsContract.Note.CONTENT_URI, note.id.toString()), "cards")
        assertEquals(1, Device.context.contentResolver.query(toReview, null, null, null, null)!!.use { it.count })

        // Sent again, even without the last send's notes: found by their keys, none added
        for (before in listOf(first.notes, emptyMap())) {
            val again = anki.send(Deck("Notosaurus test $run", cards), Media(pictures = pictures, lesson = lesson, sentBefore = before))
            assertEquals(listOf(0, 0), listOf(again.added, again.updated))
            assertEquals(first.notes, again.notes)
        }
    }

    /** TYP-07: a dictation's card with its picture was sent as a picture card (the sound with the
     * answer, no dictation). Still the dictation now: heard then typed, its picture on the question. */
    @Test
    fun aDictationWithItsPictureStaysADictation() {
        val anki = Anki(Device.context)
        val api = AddContentApi(Device.context)
        val lesson = "dict-pic-$run"
        val picture = File(Device.context.filesDir, "lessons/$lesson/images/picture-m-$run.jpg").apply {
            parentFile!!.mkdirs()
            outputStream().use { Bitmap.createBitmap(20, 20, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.JPEG, 80, it) }
        }
        val sound = File(Device.context.filesDir, "audio/maison-$run.mp3").apply {
            parentFile!!.mkdirs()
            writeBytes(ByteArray(64) { it.toByte() }) // AnkiDroid doesn't read it: any bytes
        }
        val card = Card("Il habite une …", "maison", id = "m-$run", picture = picture.name)
        val sent = anki.send(
            Deck("Notosaurus test $run", listOf(card)),
            Media(audio = mapOf(Speech.spoken(card, true) to sound), pictures = mapOf(picture.name to picture), lesson = lesson),
            Options(dictation = true, dictationOnly = true),
        )
        assertEquals(1, sent.added)
        val note = api.getNote(sent.notes.getValue("m-$run"))!!
        val model = noteModel(note.id)
        assertEquals(types["text+dictation-only"].name, api.modelList!![model])
        assertTrue(field(model, note.fields, "Picture").startsWith("<img"))
        assertTrue(field(model, note.fields, "Audio").startsWith("[sound:"))
    }

    /** ANK-08: a dictation alone whose cards have no front (the AI wrote none) was never in
     * AnkiDroid ("✓ In Anki: nothing to change"). Sent with its blank, "…", heard with the sound
     * made for it; a card with nothing to write still left out, and counted. */
    @Test
    fun aDictationCardWithoutFrontStillSent() {
        val anki = Anki(Device.context)
        val api = AddContentApi(Device.context)
        val sound = File(Device.context.filesDir, "audio/chaton-$run.mp3").apply {
            parentFile!!.mkdirs()
            writeBytes(ByteArray(64) { it.toByte() }) // AnkiDroid doesn't read it: any bytes
        }
        val card = Card("", "chaton", id = "c-$run")
        val sent = anki.send(
            Deck("Notosaurus test $run", listOf(card, Card("", "", id = "e-$run"))),
            Media(audio = mapOf(Speech.spoken(card, true) to sound), lesson = "dict-empty-$run"),
            Options(dictation = true, dictationOnly = true),
        )
        assertEquals(1, sent.added)
        assertEquals(1, sent.skipped)
        val note = api.getNote(sent.notes.getValue("c-$run"))!!
        val model = noteModel(note.id)
        assertEquals(types["text+dictation-only"].name, api.modelList!![model])
        assertEquals("…", field(model, note.fields, "Front"))
        assertTrue(field(model, note.fields, "Audio").startsWith("[sound:"))
    }

    @Test
    fun aFileAnkiDroidRefusesMakesTheCardItWouldBeWithoutIt() {
        val anki = Anki(Device.context)
        val api = AddContentApi(Device.context)
        // Files AnkiDroid can't read (not there): a picture card's, a dictation's sound
        val missing = File(Device.context.filesDir, "lessons/refused-$run/images/picture-r-$run.jpg")
        val silent = File(Device.context.filesDir, "audio/refused-$run.mp3")
        val picture = anki.send(
            Deck("Notosaurus test $run", listOf(Card("la souris $run", "el ratón", id = "r-$run", picture = missing.name))),
            Media(pictures = mapOf(missing.name to missing), lesson = "refused-$run"),
        )
        assertEquals(1, picture.added)
        assertEquals(types["text"].name, api.modelList!![noteModel(picture.notes.getValue("r-$run"))])

        val dictation = anki.send(
            Deck("Notosaurus test $run", listOf(Card("le hibou $run", "el búho", id = "d-$run"))),
            Media(audio = mapOf("el búho" to silent), lesson = "refused-d-$run"),
            Options(dictation = true),
        )
        assertEquals(1, dictation.added)
        val note = api.getNote(dictation.notes.getValue("d-$run"))!!
        assertEquals(types["text"].name, api.modelList!![noteModel(note.id)])
        assertFalse(note.fields.toList().toString(), note.fields.any { "[sound:" in it || "\uE000" in it })
    }

    /** A note's note type. */
    /** A note's field, by its name in the note type (the computer's order). */
    private fun field(model: Long, fields: Array<String>, name: String): String =
        fields[AddContentApi(Device.context).getFieldList(model)!!.indexOf(name)]

    /** The lesson's note (its tag) of note type `model` whose field `name` says `value`. */
    private fun lessonNote(model: Long, lesson: String, name: String, value: String): com.ichi2.anki.api.NoteInfo {
        val api = AddContentApi(Device.context)
        return Anki(Device.context).lessonNotes(lesson)!!.mapNotNull { api.getNote(it) }
            .single { noteModel(it.id) == model && field(model, it.fields, name) == value }
    }

    /** Dictations without a sentence (their fronts all "…") sent from the computer, then the
     * lesson sent from the phone without its notes known: each card finds its own note, by its
     * id (keyOf). Keyed by their front, all were one note: each card updated that one. */
    @Test
    fun dictationsWithoutASentenceEachTheirOwnNote() {
        val anki = Anki(Device.context)
        val lesson = "dictation-$run"
        val api = AddContentApi(Device.context)
        val options = Options(dictation = true, dictationOnly = true)
        val cards = listOf(Card("", "chaton $run", id = "a-$run"), Card("", "bateau $run", id = "b-$run"))
        val first = anki.send(Deck("Notosaurus test $run", cards), Media(lesson = lesson), options)
        assertEquals(2, first.added)
        // Sent again without its notes known (another device's lesson): found by their keys
        val corrected = listOf(cards[0].copy(back = "chaton ! $run"), cards[1].copy(back = "bateau ! $run"))
        val again = anki.send(Deck("Notosaurus test $run", corrected), Media(lesson = lesson), options)
        assertEquals(listOf(0, 2), listOf(again.added, again.updated))
        assertEquals(first.notes, again.notes) // each card its own note
        val model = noteModel(first.notes.getValue("a-$run"))
        assertEquals("chaton ! $run", field(model, api.getNote(first.notes.getValue("a-$run"))!!.fields, "Back"))
        assertEquals("bateau ! $run", field(model, api.getNote(first.notes.getValue("b-$run"))!!.fields, "Back"))
    }

    @Test
    fun aLessonsNotesSentFromTheComputerUpdatedNotAddedAgain() {
        // The computer's notes, synced from Anki: its note types (the same names and fields),
        // the lesson's tag; their keys read by name
        val anki = Anki(Device.context)
        val lesson = "computer-$run"
        val photo = File(Device.context.filesDir, "lessons/$lesson/images/picture-c-$run.jpg").apply {
            parentFile!!.mkdirs()
            outputStream().use { Bitmap.createBitmap(20, 20, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.JPEG, 80, it) }
        }
        val made = Card("x $run", "y", id = "x-$run", picture = photo.name) // the note type there
        anki.send(Deck("Notosaurus test $run", listOf(made)), Media(pictures = mapOf(photo.name to photo), lesson = "made-$run"))
        val api = AddContentApi(Device.context)
        val text = types["text"] // a picture is any card's
        val model = api.modelList!!.entries.first { it.value == text.name }.key
        val did = api.deckList!!.entries.first { it.value == "Notosaurus test $run" }.key
        val names = api.getFieldList(model)!!.toList()
        assertEquals(text.fields, names) // the computer's order, Source included
        val shown = "<img src=\"picture-c-$run.jpg\">" // with a picture: found by its id (keyOf)
        val values = mapOf("Front" to "le chat $run", "Back" to "el gato", "Id" to "p-$run", "Picture" to shown, "Source" to "Wikimedia Commons")
        val fields = text.values(names, values)
        val computers = api.addNote(model, did, fields, setOf("notosaurus", Anki.lessonTag(lesson)))!!

        // Sent from the phone, the lesson without its notes (anki_notes: another device's): updated
        val card = Card("le chat $run", "el gato !", id = "p-$run", picture = photo.name)
        val sent = anki.send(Deck("Notosaurus test $run", listOf(card)), Media(pictures = mapOf(photo.name to photo), lesson = lesson))
        assertEquals(listOf(0, 1), listOf(sent.added, sent.updated))
        assertEquals(mapOf("p-$run" to computers), sent.notes)
        val note = api.getNote(computers)!!
        assertEquals("el gato !", field(model, note.fields, "Back"))
        assertEquals("Wikimedia Commons", field(model, note.fields, "Source")) // the computer's, kept
    }

    /** ANK-11: AnkiDroid can't change a note's type. A lesson's notes of an older Notosaurus type
     * (the computer's 1.0.0, without an Id: found by its front; one with an Id: by it, its front
     * corrected since) are updated in their own type: their history kept, none added beside
     * them, none offered as left over. */
    @Test
    fun notesOfAnOlderTypeUpdatedInTheirOwnType() {
        val anki = Anki(Device.context)
        val api = AddContentApi(Device.context)
        val lesson = "older-type-$run"
        val text = types["text"]
        anki.send(Deck("Notosaurus test $run", listOf(Card("y $run", "z"))), Media(lesson = "made-$run")) // its deck there
        val did = api.deckList!!.entries.first { it.value == "Notosaurus test $run" }.key
        fun older(name: String, fields: List<String>) = api.addNewCustomModel(
            name, fields.toTypedArray(), arrayOf("Recto → Verso"), arrayOf("{{Front}}"), arrayOf("{{Back}}"), text.css, null, 0,
        )!!
        val noId = older("Notosaurus recto/verso test $run (audio)", listOf("Front", "Back", "Info", "Audio", "Explanation", "Mnemonic"))
        val withId = older("Notosaurus recto/verso test $run + Id (audio)", listOf("Front", "Back", "Info", "Audio", "Explanation", "Mnemonic", "Id"))
        val tags = setOf("notosaurus", Anki.lessonTag(lesson))
        val mother = api.addNote(noId, did, arrayOf("la mère $run", "la madre", "", "", "", ""), tags)!!
        val father = api.addNote(withId, did, arrayOf("le père $run", "el padre", "", "", "", "", "p-$run"), tags)!!
        // As the computer's 1.0.0 wrote it: "'" as "&#x27;" (html.escape), a line break as <br>
        val school = api.addNote(noId, did, arrayOf("l&#x27;école $run<br>(le lieu)", "la escuela", "", "", "", ""), tags)!!

        val cards = listOf(
            Card("la mère $run", "la madre !", id = "m-$run"),
            Card("le papa $run", "el padre !", id = "p-$run"),
            Card("l'école $run\n(le lieu)", "la escuela !", id = "e-$run"),
        )
        val sent = anki.send(Deck("Notosaurus test $run", cards), Media(lesson = lesson))
        assertEquals(listOf(0, 3), listOf(sent.added, sent.updated))
        assertEquals(mapOf("m-$run" to mother, "p-$run" to father, "e-$run" to school), sent.notes)
        assertEquals("la madre !", field(noId, api.getNote(mother)!!.fields, "Back"))
        assertEquals("le papa $run", field(withId, api.getNote(father)!!.fields, "Front")) // its front corrected
        assertEquals(emptyList<Leftover>(), anki.leftovers(lesson, sent.notes.values.toSet()))
    }

    /** One older note without an Id, two cards of its front in two parts of the deck (each sent
     * in its own group): one takes it, the other gets a note of its own, never the same note twice
     * (the second overwrote the first). */
    @Test
    fun anOlderNoteGivenToOneCardOnly() {
        val anki = Anki(Device.context)
        val api = AddContentApi(Device.context)
        val lesson = "older-once-$run"
        anki.send(Deck("Notosaurus test $run", listOf(Card("y $run", "z"))), Media(lesson = "made-$run")) // its deck there
        val did = api.deckList!!.entries.first { it.value == "Notosaurus test $run" }.key
        val noId = api.addNewCustomModel(
            "Notosaurus recto/verso once $run (audio)", arrayOf("Front", "Back", "Info", "Audio", "Explanation", "Mnemonic"),
            arrayOf("Recto → Verso"), arrayOf("{{Front}}"), arrayOf("{{Back}}"), types["text"].css, null, 0,
        )!!
        val old = api.addNote(noId, did, arrayOf("le vol $run", "el vuelo", "", "", "", ""), setOf("notosaurus", Anki.lessonTag(lesson)))!!
        val cards = listOf(
            Card("le vol $run", "el vuelo", id = "a-$run", subdeck = "Avion"),
            Card("Le vol $run", "el robo", id = "b-$run", subdeck = "Police"), // the same front once normalised
        )
        val sent = anki.send(Deck("Notosaurus test $run", cards), Media(lesson = lesson))
        assertEquals(1, sent.added)
        assertEquals(2, sent.notes.values.toSet().size) // a note each
        assertEquals(old, sent.notes["a-$run"])
        assertEquals("el vuelo", field(noId, api.getNote(old)!!.fields, "Back")) // not overwritten by the other card
    }

    private fun noteModel(note: Long): Long = Device.context.contentResolver.query(
        Uri.withAppendedPath(FlashCardsContract.Note.CONTENT_URI, note.toString()), arrayOf(FlashCardsContract.Note.MID), null, null, null,
    )!!.use { c -> c.moveToFirst(); c.getLong(0) }

    /** The file a note's "[sound:…]" names (one field has it). */
    private fun soundOf(fields: Array<String>): String =
        fields.firstNotNullOfOrNull { Regex("""\[sound:([^\]]+)]""").find(it)?.groupValues?.get(1) } ?: error("no sound in ${fields.toList()}")

    /** The files in AnkiDroid's media folder. */
    private fun media(): List<String> =
        Device.shell("ls /sdcard/Android/data/com.ichi2.anki/files/AnkiDroid/collection.media").lines().map { it.trim() }.filter { it.isNotEmpty() }

    @Test
    fun theLessonReviewedInAnkiDroid() {
        val anki = Anki(Device.context)
        val deck = "Notosaurus test $run::Leçon"
        anki.send(Deck(deck, listOf(Card("le chat $run", "el gato"))))
        assertEquals(Review.REVIEWER, anki.review(deck))
        // The deck selected, AnkiDroid's reviewer on top
        assertEquals(deck, AddContentApi(Device.context).selectedDeckName)
        val deadline = System.currentTimeMillis() + 10_000
        var top = ""
        while (System.currentTimeMillis() < deadline) {
            top = Device.shell("dumpsys activity activities").lines().firstOrNull { "ResumedActivity" in it }.orEmpty()
            if ("com.ichi2.anki/.Reviewer" in top) break
            Thread.sleep(300)
        }
        assertTrue(top, "com.ichi2.anki/.Reviewer" in top)
        Device.shell("input keyevent KEYCODE_HOME") // back from AnkiDroid
        assertEquals(Review.NO_DECK, anki.review("No such deck $run"))
    }

    @Test
    fun nothingToReviewTodayOpensAnkiDroidsDecks() {
        // A deck whose counts are all 0 (here: no card in it; a lesson already reviewed today
        // alike): its reviewer would close at once, back to the app, saying nothing. AnkiDroid's
        // decks shown instead, from the start: even when it was left on another screen (a
        // reviewer left open by another test, as on CI), it would have come back there
        val anki = Anki(Device.context)

        val deck = "Notosaurus test $run::Rien à réviser"
        assertNotNull(AddContentApi(Device.context).addNewDeck(deck))
        assertEquals(Review.NOTHING_DUE, anki.review(deck))
        assertEquals(deck, AddContentApi(Device.context).selectedDeckName) // selected, its decks shown
        Thread.sleep(1500) // what stays on top, not a screen on its way
        // (an AnkiDroid never opened, as on CI where it was just installed, shows its welcome
        // before its decks: its own doing, the decks asked for all the same)
        val top = top()
        assertTrue(top, "com.ichi2.anki/.DeckPicker" in top || "com.ichi2.anki/.IntroductionActivity" in top)
        Device.shell("input keyevent KEYCODE_HOME")
    }

    /** The activity on top of the phone now. */
    private fun top(): String = Device.shell("dumpsys activity activities").lines().firstOrNull { "ResumedActivity" in it }.orEmpty()


    @Test
    fun multipleChoices() {
        val anki = Anki(Device.context)
        val question = "La Révolution commence en ? $run"
        val deck = Deck("Notosaurus test $run", listOf(Card(question, "1789", choices = listOf("1715", "1799"), id = "c$run")))
        assertEquals(1, anki.send(deck).added)
        val api = AddContentApi(Device.context)
        val model = api.modelList!!.entries.first { it.value == types["choice"].name }.key
        val note = api.findDuplicateNotes(model, question).single() // no lesson: its first field, the computer's
        assertEquals("c$run", field(model, note.fields, "Id"))
        // Shuffled at each review where the card runs scripts (Anki.choicesHtml): a multiple choice's
        assertTrue(field(model, note.fields, "Choices").startsWith("<ol class=\"notosaurus-choices\" data-order=\"shuffle\">"))
        assertTrue(field(model, note.fields, "AnswerChoices").contains("<li class=\"right\">1789</li>"))
        assertEquals(0, anki.send(deck).added) // not twice
    }

    @Test
    fun diagramLabelsAndGaps() {
        val anki = Anki(Device.context)
        // A photo where the lessons are kept (AnkiDroid reads it through our FileProvider)
        val photo = File(Device.context.filesDir, "lessons/test-$run/page-1.jpg").apply {
            parentFile!!.mkdirs()
            val bitmap = Bitmap.createBitmap(40, 30, Bitmap.Config.ARGB_8888)
            outputStream().use { bitmap.compress(Bitmap.CompressFormat.JPEG, 80, it) }
        }
        val gaps = "La Révolution commence en {{c1::1789}} avec la prise de {{c2::la Bastille}} $run."
        val deck = Deck(
            "Notosaurus test $run",
            listOf(
                Card("Qu'est-ce que (1) ?", "la bouche", mask = Mask(1, 1, listOf(0.1, 0.1, 0.3, 0.2))),
                Card("Qu'est-ce que (2) ?", "l'estomac", mask = Mask(1, 2, listOf(0.5, 0.5, 0.7, 0.6))),
                Card(gaps, ""),
            ),
        )
        val sent = anki.send(deck, Media(photos = mapOf(1 to photo), lesson = "test-$run", frames = mapOf(1 to listOf(0.0, 0.0, 0.5, 0.5))))
        assertEquals(3, sent.added)
        assertEquals(0, sent.skipped)

        // The gaps: Anki's own cloze, a card per gap number
        val api = AddContentApi(Device.context)
        val cloze = api.modelList!!.entries.first { it.value == types["cloze"].name }.key
        val note = lessonNote(cloze, "test-$run", "Id", "test-$run:2") // the lesson and the card's place
        val cards = Device.context.contentResolver.query(
            Uri.withAppendedPath(Uri.withAppendedPath(FlashCardsContract.Note.CONTENT_URI, note.id.toString()), "cards"),
            null, null, null, null,
        )!!.use { it.count }
        assertEquals(2, cards)

        // The diagram's questions repeat ("What is (1)?"): told apart by lesson, photo and label
        val diagram = api.modelList!!.entries.first { it.value == types["diagram"].name }.key
        val label = lessonNote(diagram, "test-$run", "Id", "test-$run:1:1")
        val image = field(diagram, label.fields, "Image")
        assertTrue(image, image.startsWith("<img"))
        assertTrue(field(diagram, label.fields, "Masks").contains("notosaurus-mask target"))
        // Cropped to the diagram's frame (stretched to hold the labels): smaller than the photo
        val cropped = File(photo.parentFile, "images").listFiles()!!.single { it.name.startsWith("diagram-page-1-") }
        val size = BitmapFactory.decodeFile(cropped.path)
        assertTrue("${size.width}×${size.height}", size.width < 40 && size.height < 30)
        // Sent again: not twice, the diagram's image not copied into AnkiDroid again
        val again = anki.send(deck, Media(photos = mapOf(1 to photo), lesson = "test-$run", frames = mapOf(1 to listOf(0.0, 0.0, 0.5, 0.5))))
        assertEquals(listOf(0, 0), listOf(again.added, again.updated))
        assertEquals(image, field(diagram, lessonNote(diagram, "test-$run", "Id", "test-$run:1:1").fields, "Image"))
    }
}
