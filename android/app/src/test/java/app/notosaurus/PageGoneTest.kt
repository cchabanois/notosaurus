package app.notosaurus

import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.RecordedRequest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.Socket
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/** The page leaving (the settings opened, a reload) while the server works for it: on a real
 * socket, closed. The work goes on and is saved, as on the computer. */
class PageGoneTest : LocalServerTestBase() {
    private val gone = CountDownLatch(1) // the page has left

    /** `path` asked as the page does, the connection closed once a line of the answer holds `until`
     * (and `then` is done). */
    private fun leaving(path: String, body: String, until: String, type: String = "application/json", then: () -> Unit = {}) {
        Socket("127.0.0.1", local.start()).use { socket ->
            socket.soTimeout = 5000
            val head = "POST $path HTTP/1.1\r\nHost: 127.0.0.1\r\nCookie: ${LocalServer.COOKIE}=${local.token}\r\n" +
                "Accept: ${Relay.STREAM_TYPE}\r\nContent-Type: $type\r\nContent-Length: ${body.toByteArray().size}\r\n\r\n"
            socket.getOutputStream().apply { write((head + body).toByteArray()); flush() }
            val answer = socket.getInputStream().bufferedReader()
            while (until !in (answer.readLine() ?: error("no $until"))) Unit
            then()
            socket.setSoLinger(true, 0) // gone at once
        }
        Thread.sleep(200) // the server's side sees it
        gone.countDown()
    }

    private fun eventually(what: String, condition: () -> Boolean) {
        repeat(100) { if (condition()) return; Thread.sleep(50) }
        assertTrue(what, condition())
    }

    private fun lesson(cards: Int): String {
        val id = "2026-12-23-figures"
        val list = (1..cards).joinToString { """{"id": "c$it", "front": "f$it", "back": "b", "figure": "un triangle $it", "picture": ""}""" }
        folder.root.resolve("lessons/$id").mkdirs()
        folder.root.resolve("lessons/$id/lesson.json").writeText(
            """{"id": "$id", "deck": "Maths", "prompt": "", "voice": "", "cards": [$list], "updated_at": "2026-12-23T10:00:00"}""",
        )
        return id
    }

    private fun drawn(id: String) = local.lessons.get(id)!!.cards().count { it.string("picture").isNotEmpty() }

    @Test
    fun aLessonBeingMadeIsMadeAndSaved() {
        val card = """{"front": "la mère", "back": "la madre"}"""
        relay.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (request.url.encodedPath != "/v1/extract") return MockResponse.Builder().code(404).build()
                val lines = (1..200).joinToString("") { """{"card": $card}""" + "\n" }
                val last = """{"result": {"deck": {"deck": "Espagnol", "cards": [$card]}, "usage": {"credits": 1, "credits_left": 9}}}""" + "\n"
                // The rest of the answer comes slowly: the page is gone meanwhile
                return MockResponse.Builder().addHeader("Content-Type", Relay.STREAM_TYPE)
                    .throttleBody(2000, 100, TimeUnit.MILLISECONDS).body(lines + last).build()
            }
        }
        val form = "--x\r\nContent-Disposition: form-data; name=\"prompt\"\r\n\r\nFR → ES\r\n--x--\r\n"
        leaving("/api/extract", form, until = "la madre", type = "multipart/form-data; boundary=x")
        eventually("the lesson saved") { local.lessons.list().size == 1 }
    }

    @Test
    fun thePicturesBeingDrawnAreAllDrawnAndSaved() {
        val id = lesson(cards = 8)
        val asked = AtomicInteger()
        relay.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (request.url.encodedPath != "/v1/card-picture") return MockResponse.Builder().code(404).build()
                if (asked.incrementAndGet() > 1) gone.await(5, TimeUnit.SECONDS)
                return cardPicture(request)
            }
        }
        leaving("/api/lessons/$id/pictures", "{}", until = "ready")
        eventually("every picture saved") { drawn(id) == 8 }
        assertEquals(8, asked.get()) // each drawn once
    }

    @Test
    fun aPictureIsSavedAsSoonAsItIsDrawn() {
        val id = lesson(cards = 3)
        val asked = AtomicInteger()
        relay.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (request.url.encodedPath != "/v1/card-picture") return MockResponse.Builder().code(404).build()
                if (asked.incrementAndGet() > 1) gone.await(5, TimeUnit.SECONDS)
                return cardPicture(request)
            }
        }
        var saved = 0
        leaving("/api/lessons/$id/pictures", "{}", until = "ready") { saved = drawn(id) }
        assertEquals(1, saved) // the others still being drawn
    }
}
