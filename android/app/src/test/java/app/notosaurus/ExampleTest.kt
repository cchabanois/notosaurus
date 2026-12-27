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

/** The example lesson (Example): there at the first launch, in the page's language, until the
 * user does something with it. An Italian one is made up here, the app's own being French. */
class ExampleTest : LocalServerTestBase() {
    @Before
    fun anItalianOne() {
        examples["it/lesson.json"] = """{"deck": "Storia::Prova", "cards": [{"id": "c1", "front": "D", "back": "R"}]}""".toByteArray()
        examples["it/page-1.jpg"] = "foto".toByteArray()
    }

    private suspend fun HttpClient.follow(lang: String): JsonObject =
        post("/api/example") { page(); setBody("""{"lang": "$lang"}""") }.json().jsonObject

    private suspend fun HttpClient.lessons(): List<JsonObject> = get("/api/lessons") { page() }.json().jsonArray.map { it.jsonObject }

    private suspend fun HttpClient.follows() = get("/api/config") { page() }.json().jsonObject["example"]!!.jsonPrimitive.boolean

    @Test
    fun thereAtTheFirstLaunchWithItsPhotoAndPictures() = app { client ->
        assertFalse(client.follows())
        assertEquals("", client.follow("fr").string("added")) // the welcome not accepted yet
        client.post("/api/welcome") { page() }
        assertTrue(client.follows())
        val id = client.follow("fr").string("added")
        assertEquals(listOf(id), client.lessons().map { it.string("id") })
        assertEquals("fr", client.lessons().single().string("example"))
        assertEquals(HttpStatusCode.OK, client.get("/api/lessons/$id/photos/1") { page() }.status)
        val lesson = client.get("/api/lessons/$id") { page() }.json().jsonObject
        assertEquals(12, lesson.cards().size)
        val pictures = lesson.cards().map { it.string("picture") }.filter { it.isNotEmpty() }
        assertEquals(4, pictures.size)
        for (name in pictures) assertEquals(name, HttpStatusCode.OK, client.get("/api/lessons/$id/pictures/$name") { page() }.status)
        // The page starting again: the same one, once
        assertEquals("", client.follow("fr").string("added"))
        assertEquals(1, client.lessons().size)
        assertEquals("nothing asked of the relay", 0, relay.requestCount)
    }

    @Test
    fun anotherLanguagesTakesItsPlace() = app { client ->
        client.post("/api/welcome") { page() }
        val french = client.follow("fr").string("added")
        val italian = client.follow("it")
        assertEquals(french, italian.string("removed"))
        assertEquals(listOf("Storia::Prova"), client.lessons().map { it.string("deck") })
        // None in German: gone, back with a language which has one
        assertEquals(italian.string("added"), client.follow("de").string("removed"))
        assertEquals(emptyList<JsonObject>(), client.lessons())
        assertTrue(client.follow("fr").string("added").isNotEmpty())
        assertEquals(listOf("fr"), client.lessons().map { it.string("example") })
        assertEquals("", client.follow("../fr").string("added")) // no path from the page
    }

    @Test
    fun deletedItNeverComesBack() = app { client ->
        client.post("/api/welcome") { page() }
        client.delete("/api/lessons/${client.follow("fr").string("added")}") { page() }
        assertEquals("", client.follow("it").string("added"))
        assertFalse(client.follows())
        assertEquals("", client.follow("fr").string("added"))
        client.post("/api/welcome") { page() } // shown again, what it says changed
        assertEquals("", client.follow("fr").string("added"))
        assertEquals(emptyList<JsonObject>(), client.lessons())
    }

    /** What makes it the user's: another language leaves it as it is, and adds none. */
    private fun theirs(change: suspend HttpClient.(String) -> Unit) = app { client ->
        client.post("/api/welcome") { page() }
        val id = client.follow("fr").string("added")
        client.change(id)
        assertEquals("", client.follow("it").string("added"))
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
        assertEquals("", client.follow("fr").string("added"))
        assertEquals(1, client.lessons().size)
        // An older version's welcome accepted, every lesson deleted since: not a first launch
        client.delete("/api/admin/lessons") { page() }
        client.post("/api/welcome") { page() }
        assertEquals("", client.follow("fr").string("added"))
    }

    @Test
    fun exportedOnceTheUsers() = app { client ->
        client.post("/api/welcome") { page() }
        val id = client.follow("fr").string("added")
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
        val folders = File("src/main/assets/examples").listFiles()!!.filter { it.isDirectory }
        assertTrue(folders.any { it.name == "fr" })
        for (folder in folders) {
            val lesson = json.parseToJsonElement(folder.resolve("lesson.json").readText()).jsonObject
            val cards = lesson.cards()
            assertEquals(folder.name, cards.size, cards.map { it.string("id") }.filter { it.isNotEmpty() }.distinct().size)
            val named = cards.flatMap { card ->
                val sources = ((card["picture_source"] as? JsonObject)?.get("sources") as? JsonArray).orEmpty().map { it.jsonObject.string("file") }
                (listOf(card.string("picture")) + sources).filter { it.isNotEmpty() }
            }
            assertEquals(folder.name, named.sorted(), folder.resolve("images").list().orEmpty().sorted())
            assertTrue(folder.name, named.all { Pictures.NAME.matches(it) || Pictures.SOURCE_NAME.matches(it) })
            assertFalse("${folder.name}: a picture still to make", cards.any { Pictures.needsPicture(it) })
        }
    }
}
