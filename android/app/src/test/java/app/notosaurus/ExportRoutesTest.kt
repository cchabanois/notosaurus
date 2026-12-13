package app.notosaurus

import io.ktor.client.request.forms.formData
import io.ktor.client.request.forms.submitFormWithBinaryData
import io.ktor.client.request.get
import io.ktor.client.request.post
import io.ktor.client.request.put
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsBytes
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.TimeUnit

/** The local server: ExportRoutes.kt's routes, the cards as an .apkg made on the phone. */
class ExportRoutesTest : LocalServerTestBase() {
    private suspend fun io.ktor.client.HttpClient.lesson(deck: String, child: String = ""): JsonObject {
        val cards = """[{"front": "Q1", "back": "R1"}, {"front": "Q2", "back": "R2"}]"""
        relayAnswers("""{"deck": {"deck": "$deck", "cards": $cards}, "turns": [], "usage": {"credits": 1, "credits_left": 99}}""")
        val res = submitFormWithBinaryData("/api/extract", formData { append("prompt", "Questions"); if (child.isNotEmpty()) append("child", child) }) { page() }
        val made = res.json().jsonObject
        relay.takeRequest(5, TimeUnit.SECONDS)
        return made
    }

    private suspend fun io.ktor.client.HttpClient.shared(body: String) = post("/api/export/shared") {
        page(); contentType(ContentType.Application.Json); setBody(body)
    }

    @Test
    fun aTestsChosenCardsSharedWithoutTheChild() = app { client ->
        client.put("/api/children") {
            page(); contentType(ContentType.Application.Json)
            setBody("""[{"id": "jules", "name": "Jules", "grade": "5e", "decks": "Jules::{classe}"}]""")
        }
        val revolution = client.lesson("Histoire::Révolution", "jules")
        val napoleon = client.lesson("Histoire::Napoléon", "jules")
        assertTrue(revolution.string("deck").startsWith("Jules::5e::")) // the child's decks
        assertTrue("jules" in revolution.string("id")) // its id made from them
        val chosen = napoleon["cards"]!!.jsonArray.first().jsonObject.string("id")
        client.put("/api/exams/interro") {
            page(); contentType(ContentType.Application.Json)
            setBody("""{"name": "Interro d'histoire", "date": "", "lessons": [{"lesson": "${revolution.string("id")}"}, {"lesson": "${napoleon.string("id")}", "cards": ["$chosen"]}]}""")
        }

        val answer = client.shared("""{"exam": "interro"}""")
        assertEquals(HttpStatusCode.OK, answer.status)
        assertEquals("application/apkg", answer.headers[HttpHeaders.ContentType])
        assertTrue("Interro d'histoire.apkg" in answer.headers[HttpHeaders.ContentDisposition].orEmpty())
        val apkg = OpenedApkg(answer.bodyAsBytes(), folder.newFolder())
        assertEquals(setOf("Default", "Interro d'histoire::Révolution", "Interro d'histoire::Napoléon"), apkg.deckNames)
        assertEquals(3, apkg.query("SELECT count(*) FROM notes") { it.getInt(1) }.single()) // two, then the one chosen
        assertEquals(0, apkg.query("SELECT count(*) FROM revlog") { it.getInt(1) }.single())
        val everything = apkg.query("SELECT tags || flds FROM notes") { it.getString(1) }.joinToString("\n")
        assertFalse("notosaurus::" in everything || "Exam::" in everything) // this home's tags
        assertFalse("jules" in everything.lowercase()) // nor the child, by its lessons' ids
        assertTrue(anki.sent.isEmpty()) // AnkiDroid untouched

        // Lessons ticked: under the deck they share
        val ticked = OpenedApkg(client.shared("""{"lessons": ["${revolution.string("id")}", "${napoleon.string("id")}"]}""").bodyAsBytes(), folder.newFolder())
        assertEquals(setOf("Default", "Histoire::Révolution", "Histoire::Napoléon"), ticked.deckNames)
        // Nothing to share
        assertEquals("export.no_cards", client.shared("""{"lessons": []}""").json().jsonObject["detail"]!!.jsonObject.string("code"))
    }

    @Test
    fun turnedOffFromTheRelayRefused() = app { client ->
        val lesson = client.lesson("Histoire::Révolution")
        relayAnswers("""{"plan": "monthly", "credits_left": 10, "daily_left": 5, "disabled": ["anki.share"]}""")
        assertEquals(listOf("anki.share"), client.get("/api/switches") { page() }.json().jsonObject["disabled"]!!.jsonArray.map { it.jsonPrimitive.content })
        val refused = client.shared("""{"lessons": ["${lesson.string("id")}"]}""")
        assertEquals(HttpStatusCode.BadRequest, refused.status)
        assertEquals("app.feature_off", refused.json().jsonObject["detail"]!!.jsonObject.string("code"))
        val alone = client.post("/api/export") {
            page(); contentType(ContentType.Application.Json)
            setBody("""{"deck": "D", "cards": ${lesson["cards"]}, "voice": "", "lesson_id": "${lesson.string("id")}"}""")
        }
        assertEquals("app.feature_off", alone.json().jsonObject["detail"]!!.jsonObject.string("code"))
    }

    @Test
    fun theOpenLessonsCardsAsBefore() = app { client ->
        val lesson = client.lesson("Histoire::Révolution")
        val answer = client.post("/api/export") {
            page(); contentType(ContentType.Application.Json)
            setBody("""{"deck": "Histoire::Révolution", "cards": ${lesson["cards"]}, "voice": "", "lesson_id": "${lesson.string("id")}", "reverse": true}""")
        }
        assertEquals(HttpStatusCode.OK, answer.status)
        val apkg = OpenedApkg(answer.bodyAsBytes(), folder.newFolder())
        assertEquals(2, apkg.query("SELECT count(*) FROM notes") { it.getInt(1) }.single())
        assertEquals(4, apkg.query("SELECT count(*) FROM cards") { it.getInt(1) }.single()) // reversed: two each
        assertEquals(setOf("Default", "Histoire::Révolution"), apkg.deckNames)
    }

    @Test
    fun theOpenLessonsCardsWithTheirTestsTags() = app { client ->
        // As sent to AnkiDroid (and as the computer's package): its cards' notes carry the tags of
        // the tests the lesson is in, a test's chosen cards only
        val lesson = client.lesson("SVT::Chapitre 1")
        val chosen = lesson["cards"]!!.jsonArray.first().jsonObject.string("id")
        client.put("/api/exams/interro") {
            page(); contentType(ContentType.Application.Json)
            setBody("""{"name": "Interro SVT", "date": "", "lessons": [{"lesson": "${lesson.string("id")}", "cards": ["$chosen"]}]}""")
        }
        val answer = client.post("/api/export") {
            page(); contentType(ContentType.Application.Json)
            setBody("""{"deck": "SVT::Chapitre 1", "cards": ${lesson["cards"]}, "voice": "", "lesson_id": "${lesson.string("id")}"}""")
        }
        val apkg = OpenedApkg(answer.bodyAsBytes(), folder.newFolder())
        val tags = apkg.query("SELECT tags FROM notes ORDER BY id") { it.getString(1) }
        assertEquals(listOf(true, false), tags.map { "Exam::Interro_SVT" in it })
    }

    @Test
    fun onlyTheLessonsOwnPicturesExported() = app { client ->
        // A card's picture is a name the page sends: one leading elsewhere ("../", a full path) exports nothing from there
        val lesson = client.lesson("Histoire")
        val other = client.lesson("Géographie")
        val ours = folder.root.resolve("lessons/${lesson.string("id")}/images").apply { mkdirs() }.resolve("picture-q1-12345678.jpg")
        ours.writeBytes(byteArrayOf(1))
        val theirs = folder.root.resolve("lessons/${other.string("id")}/images").apply { mkdirs() }.resolve("picture-q2-12345678.jpg")
        theirs.writeBytes(byteArrayOf(2))
        val cards = listOf("picture-q1-12345678.jpg", "../../${other.string("id")}/images/picture-q2-12345678.jpg", theirs.absolutePath)
            .mapIndexed { i, picture -> """{"front": "Q$i", "back": "R$i", "picture": "$picture"}""" }
        val answer = client.post("/api/export") {
            page(); contentType(ContentType.Application.Json)
            setBody("""{"deck": "Histoire", "cards": $cards, "voice": "", "lesson_id": "${lesson.string("id")}"}""")
        }
        assertEquals(HttpStatusCode.OK, answer.status)
        val apkg = OpenedApkg(answer.bodyAsBytes(), folder.newFolder())
        assertEquals(listOf("picture-q1-12345678.jpg"), apkg.media.values.toList())
    }

    @Test
    fun aPictureWhoseLicenceAsksForACreditCreditedUnderIt() = app { client ->
        // CC BY: its author, its licence and where it was found under it, in its note's field (as the
        // computer's notes); a public domain one, the picture alone
        val lesson = client.lesson("SVT")
        folder.root.resolve("lessons/${lesson.string("id")}/images").apply { mkdirs() }.resolve("picture-q1-12345678.jpg").writeBytes(byteArrayOf(1))
        val fox = """{"source": "commons", "licence": "CC BY 4.0", "author": "Jo Martin",
            "licence_url": "https://creativecommons.org/licenses/by/4.0", "page": "https://commons.wikimedia.org/wiki/File:Fox.jpg"}"""
        val cards = """[{"front": "Le renard ?", "back": "the fox", "picture": "picture-q1-12345678.jpg", "picture_source": $fox},
            {"front": "Le chat ?", "back": "the cat", "picture": "picture-q1-12345678.jpg", "picture_source": {"source": "commons", "licence": "Public domain"}}]"""
        val answer = client.post("/api/export") {
            page(); contentType(ContentType.Application.Json)
            setBody("""{"deck": "SVT", "cards": $cards, "voice": "", "lesson_id": "${lesson.string("id")}"}""")
        }
        val fields = OpenedApkg(answer.bodyAsBytes(), folder.newFolder()).query("SELECT flds FROM notes ORDER BY id") { it.getString(1) }
        val credit = "<div class=\"notosaurus-credit\" style=\"font-size: 0.7em; opacity: 0.75; margin-top: 0.3em; line-height: 1.3\">" +
            "Jo Martin · <a href=\"https://creativecommons.org/licenses/by/4.0\">CC BY 4.0</a> · " +
            "<a href=\"https://commons.wikimedia.org/wiki/File:Fox.jpg\">Wikimedia Commons</a></div>"
        assertTrue(fields[0], "\">$credit" in fields[0] || ">$credit" in fields[0])
        assertFalse(fields[1], "notosaurus-credit" in fields[1])
    }
}
