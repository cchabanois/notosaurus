package app.notosaurus

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import java.io.File
import java.util.logging.Logger

/** The prompts, as the computer's (app/prompts.py): Notosaurus's (from the page's
 * languages), then the user's (kept in `file`). */
class Prompts(private val file: File, private val texts: PageTexts) {
    fun all(lang: String): List<JsonElement> = builtin(lang) + mine()

    /** A prompt of the user's, new (`id` null) or changed. */
    fun save(id: Int?, prompt: JsonObject): JsonObject {
        val list = mine().toMutableList()
        val newId = id ?: ((list.maxOfOrNull { it.jsonObject["id"]!!.plain().toIntOrNull() ?: 0 } ?: 0) + 1)
        val saved = JsonObject(
            DEFAULTS + prompt.filterKeys { it in FIELDS } + mapOf("id" to JsonPrimitive(newId), "builtin" to JsonPrimitive(false)),
        )
        val at = list.indexOfFirst { it.jsonObject["id"]!!.plain() == newId.toString() }
        if (at >= 0) list[at] = saved else list += saved
        write(list)
        return saved
    }

    fun delete(id: String) = write(mine().filter { it.jsonObject["id"]!!.plain() != id })

    /** A copy of a prompt (Notosaurus's or the user's) of the user's own. */
    fun duplicate(lang: String, id: String): JsonObject = save(null, all(lang).first { it.jsonObject["id"]!!.plain() == id }.jsonObject)

    private fun builtin(lang: String): List<JsonElement> {
        val local = texts.file(lang)["builtinPrompts"] as? JsonObject ?: JsonObject(emptyMap())
        val english = texts.file("en")["builtinPrompts"] as? JsonObject ?: JsonObject(emptyMap())
        return BUILTIN.mapNotNull { key ->
            val prompt = (local[key] ?: english[key])?.jsonObject ?: return@mapNotNull null
            // Its text in a file of its own (its name and options in the language's file)
            val text = texts.prompt(lang, key) ?: texts.prompt("en", key).orEmpty()
            JsonObject(
                DEFAULTS + prompt + mapOf("text" to JsonPrimitive(text), "id" to JsonPrimitive("notosaurus:$key"), "builtin" to JsonPrimitive(true)),
            )
        }
    }

    /** The user's own prompts, as they are kept. Their file unreadable (left empty by a power cut):
     * none, so Notosaurus's are still listed and new ones can be saved. */
    fun mine(): List<JsonElement> = kept() ?: emptyList()

    /** The list in `file`: empty without a file, null when it is unreadable. */
    private fun kept(): List<JsonElement>? {
        if (!file.isFile) return emptyList()
        val text = file.readText()  // (a disk's error isn't a damaged file: thrown)
        return try {
            json.parseToJsonElement(text).jsonArray
        } catch (e: IllegalArgumentException) {  // not JSON (SerializationException), or no list
            Logger.getLogger("Notosaurus").warning("${file.name} unreadable (${text.length} characters): ${e.javaClass.simpleName}")
            null
        }
    }

    // Written whole or not at all, as the lessons. An unreadable file with something in it is set
    // aside first, never written over: what the user wrote may still be read in it
    private fun write(list: List<JsonElement>) {
        if (file.length() > 0 && kept() == null) moved(file, file.resolveSibling("${file.name}.unreadable"))
        file.writeTextSafely(JsonArray(list).toString())
    }

    companion object {
        // Notosaurus's prompts, in order (app/prompts.py, BUILTIN)
        private val BUILTIN = listOf(
            "auto", "vocabulary", "sentences", "conjugation", "table", "questions", "dates", "definitions", "examples", "cloze", "quiz",
            "true_false", "methods", "formulas", "geometry", "diagram", "pictures", "blanks", "dictation", "dictation_gaps", "recitation",
        )
        private val FIELDS = setOf("name", "text", "deck", "voice", "typing", "dictation", "dictation_only")
        private val DEFAULTS = mapOf(
            "deck" to JsonPrimitive(""), "voice" to JsonPrimitive(""), "typing" to JsonPrimitive(false),
            "dictation" to JsonPrimitive(false), "dictation_only" to JsonPrimitive(false), "used_at" to JsonNull,
        )
    }
}
