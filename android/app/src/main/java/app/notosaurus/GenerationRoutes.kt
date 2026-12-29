package app.notosaurus

import app.notosaurus.LocalServer.Companion.MAX_PHOTOS
import io.ktor.server.routing.Route
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

/** The AI, through the relay: a lesson made (again), revised, a card explained. */
internal fun Route.generationRoutes(server: LocalServer) {
    with(server) {
        // --- The AI, through the relay
        making("/api/extract") { form, onCard ->
            val made = generation.make(form, onCard)
            lessons.create(made.content, made.photos).also(::soundsSoon) // its backs' sounds read meanwhile
        }
        // "Cancel" while waiting: the relay call stops, no lesson is saved
        api("POST", "/api/generations/{job}/cancel") {
            buildJsonObject { put("cancelled", generation.cancel(param("job"))) }
        }
        // Generated again in its place (another prompt, photos, or carefully this time)
        making("/api/lessons/{id}/regenerate") { form, onCard ->
            switches.check("lesson.regenerate")
            val old = lesson()
            val made = generation.make(form, onCard, but = old.string("id"))
            (lessons.regenerated(old.string("id"), made.content, made.photos) ?: notFound()).also(::soundsSoon)
        }
        // Its next pages, days later: only they are read, the AI knowing the cards made already;
        // their cards come after the lesson's, which stay (so do their notes in AnkiDroid)
        making("/api/lessons/{id}/complete") { form, onCard ->
            switches.check("lesson.complete")
            val old = lesson()
            if (form.images.isEmpty()) throw BadRequest("extract.no_input")
            val count = old["photo_count"]?.jsonPrimitive?.intOrNull ?: 0
            if (count + form.images.size > MAX_PHOTOS) throw BadRequest("extract.too_many", buildJsonObject { put("max", MAX_PHOTOS) })
            val existing = old.cards().map { c ->
                c.string("front").trim() + c.string("subdeck").trim().let { if (it.isEmpty()) "" else " [$it]" }
            }
            // Its deck and voice are the lesson's: only the cards, photos and frames are taken
            val asked = GenerationForm(form.fields + mapOf("deck" to old.string("deck"), "voice" to ""), form.images, form.lang, form.language)
            val made = generation.make(asked, onCard, existing, but = old.string("id"))
            (lessons.completed(old.string("id"), made.content, made.photos) ?: notFound()).also(::soundsSoon)
        }
        // Asked as Relay.STREAM_TYPE: what the AI is at ({"step"}), then the answer; "Cancel"
        // (?job=) stops it, the lesson as it was ({"cancelled": true}, 409 asked at once)
        stepping("/api/lessons/{id}/revise") { req, step ->
            // As the page has it, its last edits too: what is saved while the AI corrects is told from it
            val lesson = lessons.update(lesson().string("id"), req) ?: notFound()
            val every = children.list()
            // The deck without the children's levels: no child's name to the AI (put back after)
            val (private, deck) = Children.splitDeck(req.string("deck"), every)
            // Every page when one call takes them all; else none, corrected from its cards (Generation.revisePhotos):
            // by their numbers, a page missing never replaced by another
            val (pages, sent) = Generation.revisePhotos(lessons.pages(lesson.string("id")))
            val request = buildJsonObject {
                put("prompt", lesson.string("prompt"))
                put("deck", buildJsonObject { put("deck", deck); put("cards", lesson["cards"]!!) })
                put("instruction", req["instruction"]!!)
                put("language", languageName())
                put("instructions", generation.instructions(children.get(lesson.string("child"))))
                if (req["quick"]?.jsonPrimitive?.booleanOrNull == true) put("quick", true) // the page's "Quick": the AI thinking little
                put("photos_sent", sent)
                // The photos' page numbers: the AI's pages (counted among the photos) turned back into them
                put("pages", JsonArray(pages.map(::JsonPrimitive)))
            }
            val photos = pages.mapNotNull { lessons.photo(lesson.string("id"), it)?.readBytes() }
            val revised = withContext(Telling { said -> step(buildJsonObject { put("step", said) }) }) {
                generation.cancellable(call.request.queryParameters["job"]) { relay().revise(request, photos) }
            }
            val revisedDeck = listOf(private, revised.string("deck")).filter { it.isNotEmpty() }.joinToString("::")
            // How the cards are asked: as they were, unless the correction said otherwise ("on",
            // "off"), as the computer's (models.switched)
            fun switched(option: String) = when (revised.string(option)) {
                "on" -> true
                "off" -> false
                else -> req[option]?.jsonPrimitive?.booleanOrNull == true
            }
            val options = mapOf(
                "reverse" to JsonPrimitive(switched("reverse")),
                "typing" to JsonPrimitive(switched("typing")),
                "dictation" to JsonPrimitive(switched("dictation")),
                "dictation_only" to JsonPrimitive(switched("dictation") && req["dictation_only"]?.jsonPrimitive?.booleanOrNull == true),
            )
            val changes = JsonObject(req + options + mapOf("deck" to JsonPrimitive(revisedDeck), "cards" to revised["cards"]!!))
            buildJsonObject {
                put("lesson", (lessons.corrected(lesson.string("id"), lesson.cards(), changes) ?: notFound()).also(::soundsSoon))
                put("summary", revised["summary"]!!)
            }
        }
        // One card corrected as asked, seeing the lesson's photos (its own page alone, when known:
        // relay_api.FixCardRequest), and its figure as drawn when it has one (a request about the
        // drawing understood: told back in figure_problem, for the page to draw it again): the card answered, not saved here
        // (the page puts it in place, and can undo it); "Cancel" (?job=) stops it: 409 extract.cancelled
        api("POST", "/api/lessons/{id}/fix-card") {
            val lesson = lesson()
            val req = body()
            val card = req["card"] as? JsonObject
            // The page the card comes from alone, when known (Generation.fixPhotos): not the whole lesson
            val page = (card?.get("page") as? JsonPrimitive)?.intOrNull ?: 0
            val (pages, sent) = Generation.fixPhotos(page, lessons.pages(lesson.string("id"))) // its page missing: as unknown
            val figure = card?.takeIf { it.string("figure").isNotBlank() }
                ?.let { pictures.file(lesson.string("id"), it.string("picture")) }?.takeIf { it.extension == "svg" }
            val request = buildJsonObject {
                put("prompt", lesson.string("prompt"))
                put("deck", Children.splitDeck(lesson.string("deck"), children.list()).second) // no child's name to the AI
                put("card", req["card"]!!)
                put("instruction", req["instruction"]!!)
                put("others", req["others"] ?: JsonArray(emptyList()))
                put("language", languageName())
                put("instructions", generation.instructions(children.get(lesson.string("child"))))
                if (figure != null) put("figure_svg", figure.readText())
                if (req["quick"]?.jsonPrimitive?.booleanOrNull == true) put("quick", true)
                put("photos_sent", sent)
            }
            val photos = pages.mapNotNull { lessons.photo(lesson.string("id"), it)?.readBytes() }
            val fixed = generation.cancellable(call.request.queryParameters["job"]) {
                relay().withPhotos("fix-card", request, photos)
            }
            JsonObject(fixed - "usage")
        }
        // "🔍 Check": the cards sent (the lesson's, or one alone: its own page then, when known) gone
        // through for what is wrong in them (relay_api.CheckCardsRequest); nothing changed here:
        // the page shows each correction on its card, to take or not
        api("POST", "/api/lessons/{id}/check-cards") {
            switches.check("cards.check")
            val lesson = lesson()
            val cards = body()["cards"] as JsonArray
            val present = lessons.pages(lesson.string("id"))
            val alone = ((cards.singleOrNull() as? JsonObject)?.get("page") as? JsonPrimitive)?.intOrNull ?: 0
            val (pages, _) = if (alone != 0) Generation.fixPhotos(alone, present) else Generation.revisePhotos(present)
            val request = buildJsonObject {
                put("cards", cards)
                put("language", languageName())
                put("instructions", generation.instructions(children.get(lesson.string("child"))))
            }
            val photos = pages.mapNotNull { lessons.photo(lesson.string("id"), it)?.readBytes() }
            JsonObject(relay().withPhotos("check-cards", request, photos) - "usage")
        }
        api("POST", "/api/lessons/{id}/explain") {
            val lesson = lesson()
            val req = body()
            val request = buildJsonObject {
                put("card", req["card"]!!)
                put("kind", req["kind"] ?: JsonPrimitive("explain"))
                put("prompt", lesson.string("prompt"))
                put("deck", Children.splitDeck(lesson.string("deck"), children.list()).second) // no child's name to the AI
                put("language", languageName())
                put("page_texts", lesson["page_texts"] ?: JsonArray(emptyList()))
                put("instructions", generation.instructions(children.get(lesson.string("child"))))
            }
            JsonObject(relay().post("explain", request) - "usage")
        }
        // Content the AI made, reported (Google Play's policy on generated content): what the
        // page showed the user and they sent, the lesson's instructions; no photo, no child's name
        api("POST", "/api/lessons/{id}/report") {
            switches.check("reports.send")
            val lesson = lesson()
            val req = body()
            val request = buildJsonObject {
                for (field in listOf("kind", "reason", "comment", "content", "picture")) req[field]?.let { put(field, it) }
                put("prompt", lesson.string("prompt"))
                put("language", languageName())
            }
            relay().post("report", request)
        }
    }
}
