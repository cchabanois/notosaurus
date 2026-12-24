package app.notosaurus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayOutputStream
import java.io.File

/** The app's own .apkg (Apkg.kt): the collection Anki and AnkiDroid import, as the computer's
 * (genanki) writes it: its note types by their computer's ids, decks, notes and their cards,
 * no review history, the media numbered beside it. */
class ApkgTest {
    @get:Rule val folder = TemporaryFolder()
    private val noteTypes = NoteTypes.parse(File(System.getProperty("notosaurus.web") ?: "../../static").resolve("note-types.json").readText())

    private fun written(notes: List<Built>, files: Set<File>): OpenedApkg {
        val out = ByteArrayOutputStream()
        Apkg.write(notes, files, out, folder.newFile("work.anki2"), ::JdbcApkgDb, now = 1_700_000_000_000)
        return OpenedApkg(out.toByteArray(), folder.newFolder())
    }

    @Test
    fun aLessonsCardsAsTheComputersPackage() {
        val sound = folder.newFile("la-madre-3f2a1c9e.mp3").apply { writeText("mp3") }
        val deck = Deck(
            "Espagnol::Leçon 5",
            listOf(
                Card(id = "c1", front = "la mère", back = "la madre"),
                Card(id = "c2", front = "La {{c1::Révolution}} commence en {{c2::1789}}.", back = ""),
                Card(id = "c3", front = "Quel est le féminin ?", back = "la madre", choices = listOf("el padre")),
            ),
        )
        val files = mutableSetOf<File>()
        fun shown(f: File, kind: String) = Apkg.shown(f.also { files += it }, kind)
        val media = Media(audio = mapOf(Speech.spoken(deck.cards[0], false) to sound))
        val notes = Anki.buildNotes(noteTypes, deck, media, Options(reverse = true), ::shown, { f, k, _ -> shown(f, k) }) { _, f, _ -> f }
        val apkg = written(notes, files)

        assertEquals(3, apkg.query("SELECT count(*) FROM notes") { it.getInt(1) }.single())
        // Reversed: two cards; a gap text: one per gap; a choice: one
        assertEquals(listOf(0, 1, 0, 1, 0), apkg.query("SELECT ord FROM cards ORDER BY id") { it.getInt(1) })
        assertEquals(0, apkg.query("SELECT count(*) FROM revlog") { it.getInt(1) }.single()) // no review history
        assertEquals(setOf(0 to 0), apkg.query("SELECT type, queue FROM cards") { it.getInt(1) to it.getInt(2) }.toSet()) // new cards
        // The computer's note types, by their ids: an importer who has them gets no second copy
        val mids = apkg.query("SELECT DISTINCT mid FROM notes") { it.getLong(1) }.toSet()
        val known = noteTypes.all.values.map { it.model!!["id"]!!.toString().trim('"').toLong() }.toSet()
        assertTrue(mids.isNotEmpty() && known.containsAll(mids))
        // Its sound in the package, the field naming it
        assertEquals(mapOf("0" to "la-madre-3f2a1c9e.mp3"), apkg.media)
        assertEquals("mp3", apkg.entries.getValue("0").decodeToString())
        assertTrue(apkg.query("SELECT flds FROM notes") { it.getString(1) }.any { "[sound:la-madre-3f2a1c9e.mp3]" in it })
        assertEquals(setOf("Default", "Espagnol::Leçon 5"), apkg.deckNames)
    }

    /** A picture alone on the question is a card, as on the computer (app/anki.py's
     * _two_sided_note); not one with the picture on its answer, missing, or refused by AnkiDroid. */
    @Test
    fun aPictureAloneOnTheQuestionIsACard() {
        val dog = folder.newFile("picture-c1-ab12cd34.jpg").apply { writeText("jpg") }
        val deck = Deck(
            "Espagnol",
            listOf(
                Card(id = "c1", front = "", back = "el perro", picture = dog.name),
                Card(id = "c2", front = " ", back = "el gato", picture = dog.name, pictureOnBack = true),
                Card(id = "c3", front = "", back = "la casa", picture = "picture-c3-gone.jpg"),
                Card(id = "c4", front = "", back = "", picture = dog.name),
                Card(id = "c5", front = "", back = "el sol"),
            ),
        )
        fun built(options: Options, refused: Boolean = false) = Anki.buildNotes(
            noteTypes, deck, Media(pictures = mapOf(dog.name to dog)), options, Apkg::shown,
            { f, kind, _ -> if (refused) "" else Apkg.shown(f, kind) },
        ) { _, f, _ -> f }
        for (options in listOf(Options(), Options(reverse = true), Options(typing = true))) {
            val note = built(options).single()
            assertEquals(listOf("c1", "", "el perro"), listOf(note.card, note.values["Front"], note.values["Back"]))
            assertTrue(dog.name in note.values.getValue("Picture"))
        }
        assertEquals(emptyList<String>(), built(Options(), refused = true).map { it.card })
    }

    @Test
    fun formulasRunNothingInAnkiDroidNorInAPackage() {
        // MathJax's html commands, which AnkiDroid's MathJax runs at review, in every text field
        val link = """\(\href{javascript:alert(1)}{x}\)"""
        val styled = """\(\style{position:fixed;inset:0}{y} + \class{flash}{z} + \cssId{taken}{w} + \data{a=1}{v}\)"""
        val coloured = """\(\style{color: red}{u}\)"""
        val deck = Deck(
            "Maths",
            listOf(
                Card(
                    id = "c1", front = "Front $link", back = "Back $styled", info = "Info $coloured", funFact = "Fact $link",
                    explanation = "Why $styled", mnemonic = "Remember $link",
                ),
                Card(id = "c2", front = "Which? $link", back = "This $coloured", choices = listOf("That $styled", "Other $link")),
                Card(id = "c3", front = "Gap {{c1::$link}} and $styled", back = "Extra $link"),
            ),
        )
        val files = mutableSetOf<File>()
        fun shown(f: File, kind: String) = Apkg.shown(f.also { files += it }, kind)
        val notes = Anki.buildNotes(noteTypes, deck, Media(), Options(), ::shown, { f, k, _ -> shown(f, k) }) { _, f, _ -> f }
        val command = Regex("""\\(?:href|style|class|cssId|data)(?![a-zA-Z])""")
        fun checked(fields: List<String>) {
            val text = fields.joinToString("\n")
            assertTrue(text, "Front" in text && "Which?" in text && "Gap" in text) // every card's note
            assertFalse(text, command.containsMatchIn(text))
            assertTrue(text, """\color{red}""" in text) // the style of one colour, as Anki's colour
        }
        // What AnkiDroid is sent, and the package
        checked(notes.flatMap { it.values.values })
        checked(written(notes, files).query("SELECT flds FROM notes") { it.getString(1) }.flatMap { it.split('\u001f') })
    }

    @Test
    fun theComputersGuidsAndDeckIds() {
        // genanki.guid_for and note_types.common.stable_id, run on the computer for these values
        assertEquals("H:y>fXo5(e", Apkg.guidFor(listOf("Histoire::Révolution", "c1")))
        assertEquals("y3%F&}7l[3", Apkg.guidFor(listOf("Histoire::Révolution", "c1", "1")))
        assertEquals(1266251675L, Apkg.stableId("deck", "Histoire::Révolution"))
    }

    @Test
    fun aFailedPackageLeavesNoDatabaseBehind() {
        // A media file gone by the time it is zipped: the write fails, its scratch database (the
        // lesson's cards) deleted all the same
        val gone = File(folder.root, "gone-1a2b3c4d.mp3")
        val deck = Deck("Espagnol", listOf(Card(id = "c1", front = "la mère", back = "la madre")))
        val files = mutableSetOf<File>()
        fun shown(f: File, kind: String) = Apkg.shown(f.also { files += it }, kind)
        val media = Media(audio = mapOf(Speech.spoken(deck.cards[0], false) to gone))
        val notes = Anki.buildNotes(noteTypes, deck, media, Options(), ::shown, { f, k, _ -> shown(f, k) }) { _, f, _ -> f }
        val work = folder.newFile("work.anki2")
        assertThrows(java.io.IOException::class.java) { Apkg.write(notes, files, ByteArrayOutputStream(), work, ::JdbcApkgDb) }
        assertFalse(work.exists())
    }
}
