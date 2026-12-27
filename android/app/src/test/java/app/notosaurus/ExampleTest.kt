package app.notosaurus

import io.ktor.client.HttpClient
import io.ktor.client.request.delete
import io.ktor.client.request.get
import io.ktor.client.request.post
import io.ktor.client.request.put
import io.ktor.client.request.setBody
import io.ktor.http.HttpStatusCode
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.util.zip.ZipInputStream

/** The example lessons (Example): there at the first launch, in the page's language, until the
 * user does something with them. Made up here: an Italian and an
 * English history one, and a second one, maths. */
class ExampleTest : LocalServerTestBase() {
    @Before
    fun madeUp() {
        examples["index.json"] = """["history"]""".toByteArray()
        examples["it/history/lesson.json"] = """{"deck": "Storia::Prova", "cards": [{"id": "c1", "front": "D", "back": "R"}]}""".toByteArray()
        examples["it/history/page-1.jpg"] = "foto".toByteArray()
        examples["en/history/lesson.json"] = """{"deck": "History::Test", "cards": [{"id": "c1", "front": "Q", "back": "A"}]}""".toByteArray()
        examples["en/history/page-1.jpg"] = "photo".toByteArray()
    }

    private suspend fun HttpClient.follow(lang: String): JsonObject =
        post("/api/example") { page(); setBody("""{"lang": "$lang"}""") }.json().jsonObject

    /** A second example, maths (none of the app's own has its name), in these languages. */
    private fun maths(vararg languages: String) {
        examples["index.json"] = """["history", "made-up"]""".toByteArray()
        for (language in languages) {
            examples["$language/made-up/lesson.json"] = """{"deck": "Maths $language", "cards": [{"id": "c1", "front": "D", "back": "R"}]}""".toByteArray()
            examples["$language/made-up/page-1.jpg"] = "photo".toByteArray()
        }
    }

    private fun JsonObject.added() = this["added"]!!.jsonArray.map { it.jsonPrimitive.content }

    private fun JsonObject.removed() = this["removed"]!!.jsonObject.mapValues { it.value.jsonPrimitive.content }

    private suspend fun HttpClient.decks() = lessons().map { it.string("deck") }

    private suspend fun HttpClient.lessons(): List<JsonObject> = get("/api/lessons") { page() }.json().jsonArray.map { it.jsonObject }

    private suspend fun HttpClient.follows() = get("/api/config") { page() }.json().jsonObject["example"]!!.jsonPrimitive.boolean

    @Test
    fun thereAtTheFirstLaunchWithItsPhotoAndPictures() = app { client ->
        assertFalse(client.follows())
        assertEquals(emptyList<String>(), client.follow("fr").added()) // the welcome not accepted yet
        client.post("/api/welcome") { page() }
        assertTrue(client.follows())
        val id = client.follow("fr").added().single()
        assertEquals(listOf(id), client.lessons().map { it.string("id") })
        assertEquals("fr", client.lessons().single().string("example"))
        assertEquals("the settings' switch", 1, client.get("/api/admin/data") { page() }.json().jsonObject["examples"]!!.jsonPrimitive.int)
        assertEquals(HttpStatusCode.OK, client.get("/api/lessons/$id/photos/1") { page() }.status)
        val lesson = client.get("/api/lessons/$id") { page() }.json().jsonObject
        assertEquals(12, lesson.cards().size)
        val pictures = lesson.cards().map { it.string("picture") }.filter { it.isNotEmpty() }
        assertEquals(4, pictures.size)
        for (name in pictures) assertEquals(name, HttpStatusCode.OK, client.get("/api/lessons/$id/pictures/$name") { page() }.status)
        // The page starting again: the same one, once
        assertEquals(emptyList<String>(), client.follow("fr").added())
        assertEquals(1, client.lessons().size)
        assertEquals("nothing asked of the relay", 0, relay.requestCount)
    }

    @Test
    fun anotherLanguagesTakesItsPlace() = app { client ->
        client.post("/api/welcome") { page() }
        val french = client.follow("fr").added().single()
        val italian = client.follow("it")
        assertEquals(mapOf(french to italian.added().single()), italian.removed())
        assertEquals(listOf("Storia::Prova"), client.lessons().map { it.string("deck") })
        // None in Dutch: the English one, the same one for every language without its own
        val english = client.follow("nl")
        assertEquals(mapOf(italian.added().single() to english.added().single()), english.removed())
        assertEquals(listOf("History::Test"), client.decks())
        for (language in listOf("nl", "pl", "en")) assertEquals(language, emptyList<String>(), client.follow(language).added())
        assertEquals(english.added(), client.lessons().map { it.string("id") })
        assertEquals(english.added().toSet(), client.follow("fr").removed().keys)
        assertEquals(listOf("fr"), client.lessons().map { it.string("example") })
        assertEquals(emptyList<String>(), client.follow("../fr").added()) // no path from the page
    }

    @Test
    fun deletedItNeverComesBack() = app { client ->
        client.post("/api/welcome") { page() }
        client.delete("/api/lessons/${client.follow("fr").added().single()}") { page() }
        assertEquals(emptyList<String>(), client.follow("it").added())
        assertFalse(client.follows())
        assertEquals(emptyList<String>(), client.follow("fr").added())
        client.post("/api/welcome") { page() } // shown again, what it says changed
        assertEquals(emptyList<String>(), client.follow("fr").added())
        assertEquals(emptyList<JsonObject>(), client.lessons())
    }

    @Test
    fun severalInTheirOrderEachOnItsOwn() = app { client ->
        maths("fr", "it")
        client.post("/api/welcome") { page() }
        val (history, maths) = client.follow("fr").added()
        assertEquals("listed in their order", listOf(history, maths), client.lessons().map { it.string("id") })
        // One deleted: the other still follows the language, the deleted one comes back in none
        client.delete("/api/lessons/$history") { page() }
        val italian = client.follow("it")
        assertEquals(mapOf(maths to italian.added().single()), italian.removed())
        assertEquals(listOf("Maths it"), client.decks())
        // Changed: the user's, and nothing more to follow
        client.put("/api/lessons/${italian.added().single()}") { page(); setBody("""{"deck": "Matematica"}""") }
        assertEquals(emptyList<String>(), client.follow("fr").added())
        assertEquals(listOf("Matematica"), client.decks())
        assertFalse(client.follows())
    }

    @Test
    fun oneNeitherInALanguageNorInEnglishGoesAloneAndComesBack() = app { client ->
        maths("fr")
        client.post("/api/welcome") { page() }
        val (history, maths) = client.follow("fr").added()
        val italian = client.follow("it")
        assertEquals(mapOf(history to italian.added().single(), maths to ""), italian.removed())
        assertEquals(listOf("Storia::Prova"), client.decks())
        assertEquals(2, client.follow("fr").added().size)
        assertEquals("Maths fr", client.decks().last())
    }

    /** Each on its own: Italian for the one it has, English for the other. */
    @Test
    fun oneALanguageLacksIsTheEnglishOne() = app { client ->
        maths("fr", "en")
        client.post("/api/welcome") { page() }
        client.follow("it")
        assertEquals(listOf("Storia::Prova", "Maths en"), client.decks())
        assertEquals(listOf("it", "en"), client.lessons().map { it.string("example") })
    }

    @Test
    fun anExampleOfALaterVersionIsNotAdded() = app { client ->
        client.post("/api/welcome") { page() }
        client.follow("fr")
        maths("fr", "it") // the app updated
        assertEquals(emptyList<String>(), client.follow("fr").added())
        client.follow("it")
        assertEquals(listOf("Storia::Prova"), client.decks())
    }

    /** Its words read aloud with the sounds shipped: sent to Anki without the relay, whatever the
     * speed set in the settings. */
    @Test
    fun theVocabularysSoundsComeWithIt() = app { client ->
        examples["index.json"] = """["vocabulary"]""".toByteArray()
        client.post("/api/welcome") { page() }
        val id = client.follow("fr").added().single()
        prefs[Speech.TTS_RATE] = "-25%"
        val lesson = client.get("/api/lessons/$id") { page() }.json().jsonObject
        client.sendLesson(id, voice = lesson.string("voice"))
        assertEquals(10, anki.sent.single().cards.size)
        assertEquals(lesson.cards().map { it.string("back") }.toSet(), anki.sounds.keys)
        assertTrue(anki.sounds.values.all { it.length() > 1000 })
        assertEquals("nothing asked of the relay", 0, relay.requestCount)
    }

    /** Made from its instructions alone: no photo, its clocks and sounds there. */
    @Test
    fun theRoutineHasNoPhoto() = app { client ->
        examples["index.json"] = """["routine"]""".toByteArray()
        client.post("/api/welcome") { page() }
        val id = client.follow("fr").added().single()
        val lesson = client.get("/api/lessons/$id") { page() }.json().jsonObject
        assertEquals("0", lesson["photo_count"]!!.jsonPrimitive.content)
        assertEquals(HttpStatusCode.NotFound, client.get("/api/lessons/$id/photos/1") { page() }.status)
        assertEquals(13, lesson.cards().size)
        for (card in lesson.cards()) assertEquals(HttpStatusCode.OK, client.get("/api/lessons/$id/pictures/${card.string("picture")}") { page() }.status)
        client.sendLesson(id, voice = lesson.string("voice"))
        assertEquals(14, anki.sounds.size)
        assertEquals("nothing asked of the relay", 0, relay.requestCount)
    }

    /** A language without examples: the app's English ones, all of them, their sounds with them. */
    @Test
    fun theEnglishOnesInALanguageWithoutAny() = app { client ->
        examples.clear()
        client.post("/api/welcome") { page() }
        assertEquals(8, client.follow("nl").added().size)
        assertEquals(setOf("en"), client.lessons().map { it.string("example") }.toSet())
        val poem = client.get("/api/lessons/${client.lessons().single { it.string("deck") == "English::The Tyger" }.string("id")}") { page() }.json().jsonObject
        client.sendLesson(poem.string("id"), voice = poem.string("voice"))
        assertEquals("its lines, two of them said twice", 22, anki.sounds.size)
        assertEquals("nothing asked of the relay", 0, relay.requestCount)
    }

    /** What makes it the user's: another language leaves it as it is, and adds none. */
    private fun theirs(change: suspend HttpClient.(String) -> Unit) = app { client ->
        client.post("/api/welcome") { page() }
        val id = client.follow("fr").added().single()
        client.change(id)
        assertEquals(emptyList<String>(), client.follow("it").added())
        assertEquals(listOf(id), client.lessons().map { it.string("id") })
        assertFalse(client.follows())
    }

    @Test
    fun changedItIsTheUsers() = theirs { id -> put("/api/lessons/$id") { page(); setBody("""{"deck": "Histoire::14-18"}""") } }

    @Test
    fun sentToAnkiItIsTheUsers() = theirs { id ->
        sendLesson(id, voice = "") // (no sound to ask the relay)
        assertEquals(1, anki.sent.size)
    }

    @Test
    fun inATestItIsTheUsers() = theirs { id ->
        local.exams.save("e1", "Brevet", "", listOf(ExamLesson(id)))
    }

    @Test
    fun noneForWhoAlreadyHasLessonsOrUpdates() = app { client ->
        local.lessons.create(mapOf("deck" to JsonPrimitive("Maths"), "cards" to JsonArray(emptyList())), listOf("p".toByteArray()))
        client.post("/api/welcome") { page() }
        assertFalse(client.follows())
        assertEquals(emptyList<String>(), client.follow("fr").added())
        assertEquals(1, client.lessons().size)
        // An older version's welcome accepted, every lesson deleted since: not a first launch
        client.delete("/api/admin/lessons") { page() }
        client.post("/api/welcome") { page() }
        assertEquals(emptyList<String>(), client.follow("fr").added())
    }

    @Test
    fun exportedOnceTheUsers() = app { client ->
        client.post("/api/welcome") { page() }
        val id = client.follow("fr").added().single()
        fun exported(): Set<String> {
            val out = java.io.ByteArrayOutputStream()
            local.transfer.export(out)
            return ZipInputStream(out.toByteArray().inputStream()).use { z -> generateSequence { z.nextEntry }.map { it.name }.toSet() }
        }
        assertFalse("lessons/$id/lesson.json" in exported())
        client.put("/api/lessons/$id") { page(); setBody("""{"deck": "Histoire::14-18"}""") }
        assertTrue("lessons/$id/lesson.json" in exported())
    }

    /** Each language's example shipped is whole: its page's language, its files, each picture named
     * as the app names them, none left over. */
    @Test
    fun theExamplesShippedAreWhole() {
        val root = File("src/main/assets/examples")
        val names = json.parseToJsonElement(root.resolve("index.json").readText()).jsonArray.map { it.jsonPrimitive.content }
        val folders = root.listFiles()!!.filter { it.isDirectory }.flatMap { it.listFiles()!!.toList() }
        assertEquals("each in index.json", names.toSet(), folders.map { it.name }.toSet())
        for (language in listOf("fr", "en", "de", "es", "it", "pt")) assertEquals(language, names.toSet(), root.resolve(language).list()!!.toSet())
        for (folder in folders) {
            val lesson = json.parseToJsonElement(folder.resolve("lesson.json").readText()).jsonObject
            val cards = lesson.cards()
            assertEquals("${folder.name}: its photo", folder.name != "routine", folder.resolve(Example.PHOTO).isFile)
            assertEquals(folder.name, cards.size, cards.map { it.string("id") }.filter { it.isNotEmpty() }.distinct().size)
            val named = cards.flatMap { card ->
                val sources = ((card["picture_source"] as? JsonObject)?.get("sources") as? JsonArray).orEmpty().map { it.jsonObject.string("file") }
                (listOf(card.string("picture")) + sources).filter { it.isNotEmpty() }
            }
            assertEquals(folder.name, named.sorted(), folder.resolve("images").list().orEmpty().sorted())
            if (lesson.string("voice").isNotEmpty()) assertTrue("${folder.name}: its rate, whatever the settings'", lesson.string("rate") in Speech.RATES)
            assertEquals("${folder.name}: its sounds", Example.sounds(lesson).sorted(), folder.resolve("audio").list().orEmpty().map { "audio/$it" }.sorted())
            assertTrue(folder.name, named.all { Pictures.NAME.matches(it) || Pictures.SOURCE_NAME.matches(it) })
            assertFalse("${folder.name}: a picture still to make", cards.any { Pictures.needsPicture(it) })
        }
    }
}
