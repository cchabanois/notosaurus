package app.notosaurus

import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * The example lessons: a few already made (their photo, their cards, their pictures
 * and sounds), shipped
 * with the app (assets/examples/), among the lessons from the first launch on, to see what
 * Notosaurus makes before making anything: no AI, no licence, no trial started.
 *
 * Each has a name, the same in every language (`<language>/<name>/`); index.json says the names,
 * in their order. They are in the page's language (`follow`, told by the page as it starts and
 * when its language changes): another language's takes the place of the one of its name while
 * nothing was done with it. Changed, sent to Anki or put in a test, it is the user's, left as it
 * is; deleted, it never comes back, in any language; the others go on. One a language doesn't
 * have: the English one (FALLBACK), or none without it, until another language is chosen.
 *
 * Kept in the preferences (KEY), by name: AWAY (to be added), its lesson's id, or OVER (deleted,
 * or the user's now). A name not there (an installation, or an example, from before or after the
 * first launch): never added.
 */
class Example(
    private val lessons: Lessons,
    private val exams: Exams,
    private val prefs: Preferences,
    private val shipped: (String) -> ByteArray?, // a file of assets/examples/, by its path ("fr/history/lesson.json")
) {
    /** The first launch (its welcome accepted): they are to be added. Not for who already has
     * lessons, nor once they were (the welcome shown again). */
    fun firstLaunch() {
        if (prefs[KEY] == null && lessons.list().isEmpty()) save(names().associateWith { AWAY })
    }

    /** Whether the page has to say its language (follow): there is one, or there may be. */
    fun follows(): Boolean = states().values.any { it != OVER }

    /** What `follow` did: the lessons added, in their order; those which went, each with the one
     * in its place ("" none). */
    data class Followed(val added: List<String>, val removed: Map<String, String>)

    fun follow(language: String): Followed = lessons.locked {
        val states = states().toMutableMap()
        val added = mutableListOf<String>()
        val removed = mutableMapOf<String, String>()
        for ((rank, name) in names().withIndex()) {
            val state = states[name] ?: continue
            if (state == OVER) continue
            val before = if (state == AWAY) null else lessons.get(state)
            if (state != AWAY && (before == null || !untouched(before))) {
                states[name] = OVER
                save(states)
                continue
            }
            val from = source(language, name)
            if (before != null && before.string(FIELD) == from) continue
            val id = from?.let { read(it, name) }?.let { (lesson, files) -> lessons.addExample(lesson, files, rank) }.orEmpty()
            states[name] = id.ifEmpty { AWAY }
            save(states) // before the other goes: never taken for deleted by the user
            if (id.isNotEmpty()) added += id
            before?.string("id")?.let {
                lessons.delete(it)
                removed[it] = id
            }
        }
        Followed(added, removed)
    }

    /** `lesson` an example, as it was shipped: left out of the exports. */
    fun untouched(lesson: JsonObject): Boolean =
        lesson.string(FIELD).isNotEmpty() && lesson.string("id") in states().values &&
            lesson.string("updated_at") == lesson.string("created_at") && lesson.string("exported_at").isEmpty() &&
            (lesson["anki_notes"] as? JsonObject).isNullOrEmpty() &&
            exams.list().none { exam -> exam.lessons.any { it.lesson == lesson.string("id") } }

    private fun names(): List<String> =
        shipped("index.json")?.let { json.parseToJsonElement(it.decodeToString()).jsonArray.map { name -> name.jsonPrimitive.content } }.orEmpty()

    private fun states(): Map<String, String> =
        prefs[KEY]?.let { json.parseToJsonElement(it).jsonObject.mapValues { (_, state) -> state.jsonPrimitive.content } }.orEmpty()

    private fun save(states: Map<String, String>) {
        prefs[KEY] = JsonObject(states.mapValues { JsonPrimitive(it.value) }).toString()
    }

    /** The language `name` is shipped in for `language`: its own, else English; null: neither, or
     * no language at all. */
    private fun source(language: String, name: String): String? =
        if (!LANGUAGE.matches(language)) null else listOf(language, FALLBACK).firstOrNull { shipped("$it/$name/lesson.json") != null }

    /** `name` in `language`: its lesson.json (saying its language) and its files: its photo if any, the pictures
     * its cards name, and the sounds of those read aloud, where Speech looks for them (none asked
     * of the relay). */
    private fun read(language: String, name: String): Pair<JsonObject, Map<String, ByteArray>>? {
        val lesson = shipped("$language/$name/lesson.json")?.let { json.parseToJsonElement(it.decodeToString()).jsonObject } ?: return null
        val pictures = lesson.cards().flatMap { card ->
            val origin = card["picture_source"] as? JsonObject
            listOf(card.string("picture")) + (origin?.get("sources") as? JsonArray).orEmpty().map { it.jsonObject.string("file") }
        }.filter { it.isNotEmpty() }.map { "images/$it" }
        val photo = shipped("$language/$name/$PHOTO")?.let { mapOf(PHOTO to it) }.orEmpty() // none: made from its instructions alone
        val files = photo + (pictures + sounds(lesson)).associateWith { shipped("$language/$name/$it") ?: error("example $language/$name: no $it") }
        return JsonObject(lesson + (FIELD to JsonPrimitive(language))) to files
    }

    companion object {
        const val KEY = "examples"
        const val FIELD = "example" // the lesson's: its language, "" for any other lesson
        const val FALLBACK = "en"
        const val PHOTO = "page-1.jpg"
        const val AWAY = "-"
        const val OVER = "over"
        private val LANGUAGE = Regex("^[a-z]{2}$")

        /** The files of the sounds of `lesson` (none without a voice), by their path in its folder. */
        internal fun sounds(lesson: JsonObject): List<String> {
            val voice = lesson.string("voice")
            if (!Speech.reads(voice)) return emptyList()
            return json.decodeFromJsonElement(ListSerializer(Card.serializer()), lesson["cards"]!!)
                .flatMap { Speech.spokenSides(it, lesson.dictation()).toList() }.filter { it.isNotEmpty() }.distinct()
                .map { "audio/${Speech.fileName(it, voice, lesson.string("rate"))}" }
        }
    }
}
