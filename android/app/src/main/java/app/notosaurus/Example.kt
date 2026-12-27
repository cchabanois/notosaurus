package app.notosaurus

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject

/**
 * The example lesson: one already made (its photo, its cards, their pictures), shipped with the
 * app (assets/examples/<language>/), among the lessons from the first launch on, to see what
 * Notosaurus makes before making anything: no AI, no licence, no trial started.
 *
 * One at most, in the page's language (`follow`, told by the page as it starts and when its
 * language changes): another language's takes its place while nothing was done with it. Changed,
 * sent to Anki or put in a test, it is the user's, left as it is; deleted, it never comes back. A
 * language without one: none, until another language is chosen.
 *
 * Kept in the preferences (KEY): nothing (an installation from before it: never any), AWAY (to
 * be added), its lesson's id, or OVER (deleted, or the user's now).
 */
class Example(
    private val lessons: Lessons,
    private val exams: Exams,
    private val prefs: Preferences,
    private val shipped: (String) -> ByteArray?, // a file of assets/examples/, by its path ("fr/lesson.json")
) {
    /** The first launch (its welcome accepted): one is to be added. Not for who already has
     * lessons, nor once it was (the welcome shown again). */
    fun firstLaunch() {
        if (prefs[KEY] == null && lessons.list().isEmpty()) prefs[KEY] = AWAY
    }

    /** Whether the page has to say its language (follow): there is one, or there may be. */
    fun follows(): Boolean = prefs[KEY].let { it != null && it != OVER }

    /** What `follow` did: the lesson added, the one it took the place of ("" none). */
    data class Followed(val added: String = "", val removed: String = "")

    fun follow(language: String): Followed = lessons.locked {
        val state = prefs[KEY]
        if (state == null || state == OVER) return@locked Followed()
        val before = if (state == AWAY) null else lessons.get(state)
        if (state != AWAY && (before == null || !untouched(before))) {
            prefs[KEY] = OVER
            return@locked Followed()
        }
        if (before?.string(FIELD) == language) return@locked Followed()
        val added = read(language)?.let { (lesson, files) -> lessons.addExample(lesson, files) }.orEmpty()
        prefs[KEY] = added.ifEmpty { AWAY } // before the other goes: never taken for deleted by the user
        before?.let { lessons.delete(it.string("id")) }
        Followed(added, before?.string("id").orEmpty())
    }

    /** `lesson` the example, as it was shipped: left out of the exports. */
    fun untouched(lesson: JsonObject): Boolean =
        lesson.string(FIELD).isNotEmpty() && lesson.string("id") == prefs[KEY] &&
            lesson.string("updated_at") == lesson.string("created_at") && lesson.string("exported_at").isEmpty() &&
            (lesson["anki_notes"] as? JsonObject).isNullOrEmpty() &&
            exams.list().none { exam -> exam.lessons.any { it.lesson == lesson.string("id") } }

    /** `language`'s: its lesson.json (saying its language) and its files, its photo and those
     * its cards name. */
    private fun read(language: String): Pair<JsonObject, Map<String, ByteArray>>? {
        if (!LANGUAGE.matches(language)) return null
        val lesson = shipped("$language/lesson.json")?.let { json.parseToJsonElement(it.decodeToString()).jsonObject } ?: return null
        val pictures = lesson.cards().flatMap { card ->
            val origin = card["picture_source"] as? JsonObject
            listOf(card.string("picture")) + (origin?.get("sources") as? JsonArray).orEmpty().map { it.jsonObject.string("file") }
        }.filter { it.isNotEmpty() }.map { "images/$it" }
        val files = (listOf("page-1.jpg") + pictures).associateWith { shipped("$language/$it") ?: error("example $language: no $it") }
        return JsonObject(lesson + (FIELD to JsonPrimitive(language))) to files
    }

    companion object {
        const val KEY = "example"
        const val FIELD = "example" // the lesson's: its language, "" for any other lesson
        const val AWAY = "-"
        const val OVER = "over"
        private val LANGUAGE = Regex("^[a-z]{2}$")
    }
}
