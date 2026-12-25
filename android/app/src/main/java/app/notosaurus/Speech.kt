package app.notosaurus

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import java.io.File
import java.security.MessageDigest
import java.text.Normalizer

/**
 * The backs read aloud by the relay's voices (Google Chirp 3 HD). A lesson's sounds are in
 * its own folder, as the computer keeps them (core tts.py): audio/, each mp3 named after its
 * text and a hash of (voice, rate, text), the same names on both. A card may have a voice of
 * its own (Card.voice), else it is the lesson's: a lesson moved from the computer keeps its
 * sounds, made with edge-tts's voices (cardVoice). `folder`: the 🔊 previews outside a lesson;
 * it held every sound before (moveIntoLessons).
 */
class Speech(
    private val folder: File,
    private val prefs: Preferences,
    private val relay: () -> Relay,
    private val lessonAudio: (String) -> File? = { null }, // a lesson's audio/ folder (Lessons.audio)
) {
    private var voiceList: JsonArray? = null

    /** The relay's voices ({"voice", "locale", "gender"}, as the page lists them), asked once. */
    suspend fun voices(): JsonArray = voiceList ?: relay().voices().also { voiceList = it }

    /** A text read aloud: its mp3, at the lesson's `rate` ("-10%"; "": the settings'), in
     * the `lesson`'s folder (none: a preview, in `folder`). */
    suspend fun read(text: String, voice: String, rate: String = "", lesson: String = ""): File {
        val r = rateOf(rate)
        val dir = lesson.takeIf { it.isNotEmpty() }?.let(lessonAudio)
        val mp3 = File(dir ?: folder, fileName(text, voice, r))
        if (made(mp3)) return mp3
        if (dir != null) {
            // Made before: the same sound previewed, or kept by an older version in `folder`
            val before = listOf(File(folder, mp3.name), File(folder, legacyName(text, voice, r))).firstOrNull(::made)
            if (before != null) {
                withContext(Dispatchers.IO) { dir.mkdirs(); mp3.writeBytesSafely(before.readBytes()) }
                return mp3
            }
        } else {
            File(folder, legacyName(text, voice, r)).takeIf(::made)?.let { return it }
        }
        // Each line on its own, the mp3s joined (as the computer's tts.lines): a natural voice
        // given a lone word then a sentence in one text makes up words. 200 characters a line.
        val speed = RATES[r] ?: Relay.SPEECH_RATE
        val bytes = lines(text).map { relay().speak(it, voice, speed) }.reduce { all, part -> all + part }
        withContext(Dispatchers.IO) {
            mp3.parentFile?.mkdirs()
            mp3.writeBytesSafely(bytes)
        }
        return mp3
    }

    /** A sound made: there, not left empty (a crash while it was saved: made again). */
    private fun made(mp3: File): Boolean = mp3.isFile && mp3.length() > 0

    /** The rate a sound is read at: the lesson's, else the settings', else SLOWED. */
    private fun rateOf(rate: String): String = rate.ifEmpty { prefs[TTS_RATE].orEmpty() }.takeIf { it in RATES } ?: SLOWED

    /** A lesson's voice the relay reads with: the computer's (edge-tts's, a lesson imported
     * while the relay couldn't be asked) gives way to the relay's for that language. */
    suspend fun relayVoice(voice: String): String =
        if (voice.endsWith("Neural")) voiceFor(voice.split('-').take(2).joinToString("-")).ifEmpty { voice } else voice

    /** The voice of the card's sound: its own (Card.voice) when the relay reads with it or
     * its sound is in the lesson already (made on the computer), else the lesson's. */
    suspend fun cardVoice(card: Card, lessonVoice: String, text: String, rate: String = "", lesson: String = ""): String {
        val own = card.voice
        if (own.isEmpty() || own == lessonVoice) return lessonVoice
        val dir = lesson.takeIf { it.isNotEmpty() }?.let(lessonAudio)
        if (dir != null && File(dir, fileName(text, own, rateOf(rate))).isFile) return own
        val ours = runCatching { voices() }.getOrNull()?.map { it.jsonObject.string("voice") }.orEmpty()
        return if (own in ours) own else lessonVoice
    }

    /** The lesson's mp3s no card says any more (backs corrected, voice changed) deleted. */
    suspend fun prune(lesson: String, keep: Set<File>) {
        val dir = lesson.takeIf { it.isNotEmpty() }?.let(lessonAudio) ?: return
        withContext(Dispatchers.IO) {
            dir.listFiles { f -> f.name.endsWith(".mp3") && f !in keep }?.forEach { it.delete() }
        }
    }

    /** Every lesson's sounds, kept by an older version in `folder`, moved into its own folder
     * (no credit paid again); then `folder` holds only previews. Once (MOVED). */
    fun moveIntoLessons(lessons: List<JsonObject>) {
        if (prefs[MOVED] == "true") return
        for (lesson in lessons) {
            val dir = lessonAudio(lesson.string("id")) ?: continue
            val voice = lesson.string("voice")
            val r = rateOf(lesson.string("rate"))
            fun on(option: String) = (lesson[option] as? JsonPrimitive)?.content == "true"
            val cards = runCatching { json.decodeFromJsonElement(ListSerializer(Card.serializer()), lesson["cards"]!!) }.getOrDefault(emptyList())
            for (text in cards.flatMap { spokenSides(it, on("dictation") || on("dictation_only")).toList() }.filter { it.isNotEmpty() }.distinct()) {
                val old = File(folder, legacyName(text, voice, r)).takeIf { it.isFile } ?: continue
                dir.mkdirs()
                File(dir, fileName(text, voice, r)).writeBytesSafely(old.readBytes())
            }
        }
        folder.listFiles { f -> LEGACY.matches(f.name) }?.forEach { it.delete() }
        prefs[MOVED] = "true"
    }

    /** The backs' sound for AnkiDroid, with `voice` (none: no sound), and how many
     * couldn't be made. */
    suspend fun sounds(
        deck: Deck,
        voice: String,
        dictation: Boolean = false,
        rate: String = "",
        lesson: String = "", // its folder keeps them (none: previews')
        onSound: suspend (done: Int, total: Int) -> Unit = { _, _ -> }, // first (0, total), then as each is done
    ): Pair<Map<String, File>, Int> {
        if (!reads(voice)) return emptyMap<String, File>() to 0
        val voice = relayVoice(voice)
        // Each back in its card's voice (its own, else the lesson's: cardVoice)
        // Each side read (spokenSides): its front's and its back's, each in its card's voice
        val voices = deck.cards.flatMap { card -> spokenSides(card, dictation).toList().map { card to it } }.filter { it.second.isNotEmpty() }
            .associate { (card, said) -> said to cardVoice(card, voice, said, rate, lesson) }
        val backs = voices.keys.toList()
        if (backs.isNotEmpty()) onSound(0, backs.size)
        // PARALLEL at a time, as the computer's (tts.MAX_PARALLEL): one by one, a lesson's took minutes
        val gate = Semaphore(PARALLEL)
        val counting = Mutex() // told in order: the page shows the last one
        var done = 0
        val made = coroutineScope {
            backs.map { back ->
                async {
                    gate.withPermit {
                        val mp3 = try {
                            read(back, voices.getValue(back), rate, lesson)
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) { // the card goes without sound, counted
                            null
                        }
                        counting.withLock { onSound(++done, backs.size) }
                        back to mp3
                    }
                }
            }.awaitAll()
        }
        return made.mapNotNull { (back, mp3) -> mp3?.let { back to it } }.toMap() to made.count { it.second == null }
    }

    /** The voice for the backs' language ("es-ES", "en"…), among the relay's (pick): the one
     * chosen in the settings even when the relay can't list them, as the computer's. */
    suspend fun voiceFor(language: String): String {
        if (language.isBlank()) return ""
        val all = runCatching { voices() }.getOrNull()?.map { it.jsonObject }.orEmpty()
        return pick(language, all, chosen())
    }

    /** The voice chosen per language variety ("es-ES" → "es-ES-Chirp3-HD-Puck"), in the settings. */
    fun chosen(): Map<String, String> =
        runCatching { json.decodeFromString<Map<String, String>>(prefs[VOICES].orEmpty()) }.getOrDefault(emptyMap())

    fun choose(voices: Map<String, String>) {
        prefs[VOICES] = json.encodeToString(voices.filter { (locale, voice) -> locale.isNotBlank() && voice.isNotBlank() })
    }

    /** What the previews take on the phone (a lesson's sounds are in its folder: Lessons.bytes). */
    fun bytes(): Long = folder.walkTopDown().filter { it.isFile }.sumOf { it.length() }

    fun deleteAll() = folder.listFiles()?.forEach { it.delete() }

    companion object {
        // A language's usual variety, as the computer's (tts.USUAL): "en" alone isn't en-AU, the
        // first English voice by name; else "es-es", "de-de"…
        private val VARIETY = mapOf("en" to "en-gb", "pt" to "pt-pt", "cmn" to "cmn-cn")
        // edge-tts's preferred voices (the computer's tts.PREFERRED): the same rule as the computer's
        private val PREFERRED = setOf(
            "es-ES-ElviraNeural", "es-MX-DaliaNeural", "en-GB-SoniaNeural", "en-US-JennyNeural", "de-DE-KatjaNeural",
            "it-IT-ElsaNeural", "fr-FR-DeniseNeural", "pt-PT-RaquelNeural", "pt-BR-FranciscaNeural", "nl-NL-ColetteNeural",
        )

        /** The voice for a language among `all` (the relay's voices: {"voice", "locale", "gender"})
         * and those `mine` (chosen per variety): voiceFor without the relay, as the computer's
         * tts.pick_voice (core/shared-cases.json voice_for). The one chosen for that variety (for a
         * language alone: for one of its varieties, the first by locale), else one of that
         * language's voices: of that variety first, else of its usual one (VARIETY), its preferred
         * voice first (DEFAULT_VOICE), else a female one, else the first by name; "" when none.
         * Chinese found under the relay's names (voiceTag) when the voices don't say "zh". */
        internal fun pick(language: String, all: List<JsonObject>, mine: Map<String, String>): String {
            val asked = language.trim().replace('_', '-').lowercase()
            if (asked.isEmpty()) return ""
            val chosen = mine.mapKeys { it.key.lowercase() }.filterValues { it.isNotBlank() }
            for (each in listOf(asked, voiceTag(asked)).distinct()) {
                chosen[each]?.let { return it }
                val base = each.substringBefore('-')
                if (each == base) chosen.toSortedMap().entries.firstOrNull { it.key.substringBefore('-') == base }?.let { return it.value }
            }
            fun languageOf(voice: JsonObject) = voice.string("locale").lowercase().substringBefore('-')
            val tag = if (all.any { languageOf(it) == asked.substringBefore('-') }) asked else voiceTag(asked)
            val base = tag.substringBefore('-')
            val usual = VARIETY[base] ?: "$base-$base"
            val best = all.filter { languageOf(it) == base }.minWithOrNull(
                compareBy<JsonObject>(
                    { it.string("locale").lowercase() != tag }, // the variety asked for
                    { it.string("locale").lowercase() != usual }, // else its usual one (en-GB, es-ES)
                    { it.string("voice").let { name -> name !in PREFERRED && !name.endsWith("-$DEFAULT_VOICE") } },
                    { it.string("gender") != "Female" },
                ).thenBy(naturalOrder()) { it.string("voice") },
            )
            return best?.string("voice") ?: ""
        }

        /** A language as the voices name it ("es-ES", "en"…, lowercase). Chinese: the AI says "zh"
         * (zh-CN, zh-Hant, zh-HK…), the voices name the spoken language: Mandarin "cmn-CN" or
         * "cmn-TW", Cantonese "yue-HK" (Hong Kong's, Macao's). */
        internal fun voiceTag(language: String): String {
            val tag = language.trim().replace('_', '-').lowercase()
            val parts = tag.split('-')
            if (parts.first() != "zh") return tag
            val region = parts.drop(1).firstOrNull { it.length == 2 }
            return when {
                "yue" in parts || region == "hk" || region == "mo" -> "yue-hk"
                region == "tw" || "hant" in parts -> "cmn-tw"
                region != null -> "cmn-$region"
                else -> "cmn"
            }
        }

        private val BLANK = Regex("""…|\.{3}|_{3,}""") // a sentence's blank for the word to write
        private val BRACKETS = Regex("""\s*\([^)]*\)""")
        // As the computer's tts.py: a phonetic transcription ("/ɜː/", "[ˈtaɪɡə]") isn't read; a part
        // singled out in brackets ("t[i]ger") is read as its word; the front's quoted examples
        private const val PHONETIC = "ɐ-ʯʰ-˿̀-ͯæøœθð"
        // Letters, digits and spaces of every script spelled out (\p{L}, \p{N}, \p{Z}), as Python's
        // \w, \d, \s: the JVM's are ASCII only ("кошка" no letters), Android's (ICU) aren't, and
        // Android knows no (?U): the same answer on both
        private val TRANSCRIPTION = Regex("""(?<![\p{L}\p{N}_/])/[^/\s\p{Z}\p{Nd}]{1,24}/(?![\p{L}\p{N}_/])|\[[^\[\]\s\p{Z}\p{Nd}]{0,24}[$PHONETIC][^\[\]\s\p{Z}\p{Nd}]{0,24}\]""")
        private val MARKED = Regex("""\[([^\[\]\n]{1,40})\]""")
        private val QUOTED = Regex("""[“"«]\s*([^”"»\n]{1,60}?)\s*[”"»]|‘([^’\n]{1,60}?)’""")
        private val LETTER = Regex("""[\p{L}\p{N}]""") // a letter or a digit, of any script: something a voice says

        /** The text as a voice can read it (the computer's tts.speakable). */
        fun speakable(text: String): String =
            text.replace(TRANSCRIPTION, " ").replace(MARKED) { it.groupValues[1] }.replace(Regex("[ \t]{2,}"), " ").trim()

        /** What a card's sound says (as the core's tts.spoken): its back. A dictation's card
         * whose front is a sentence with a blank: the sentence with the word, then the word
         * (alone, "vers" could be "verre" or "vert"); each on its line, read on its own (read). */
        fun spoken(card: Card, dictation: Boolean): String {
            val back = speakable(card.back.trim())
            if (!LETTER.containsMatchIn(back)) { // only a transcription: the front's quoted examples, each on its own
                return QUOTED.findAll(card.front).map { speakable(it.groupValues[1].ifEmpty { it.groupValues[2] }) }
                    .filter { LETTER.containsMatchIn(it) }.joinToString("\n")
            }
            val sentence = card.front.replace(BRACKETS, "").trim()
            if (!dictation || '\n' in back || !BLANK.containsMatchIn(sentence)) return back
            val said = BLANK.replaceFirst(sentence, Regex.escapeReplacement(back))
            if (said == back) return back // the blank alone ("…"): the word, once
            return "$said${if (said.last() in ".!?") "" else "."}\n$back"
        }

        private val GAP = Regex("""\{\{c\d+::(.*?)(?:::(.*?))?\}\}""", RegexOption.DOT_MATCHES_ALL) // a text with gaps' gap
        private val MATH = Regex("""\\\(|\\\[""") // a formula (MathJax): never read, its code would be

        /** Which of the card's sides are read aloud (its sound; the core's tts.sound_sides): (front, back).
         * "": as before its choice, its back, not a text with gaps' nor a multiple choice's. Never a
         * side with a formula. */
        fun soundSides(card: Card): Pair<Boolean, Boolean> {
            val cloze = GAP.containsMatchIn(card.front)
            val choice = card.choices.any { it.isNotBlank() }
            val (front, back) = when (card.sound) {
                "back" -> false to true
                "front" -> true to false
                "both" -> true to true
                "none" -> false to false
                else -> false to (!cloze && !choice)
            }
            val shown = if (readOptions(card)) Anki.fixedOptions(card).joinToString("\n") else card.front
            return (front && !MATH.containsMatchIn(shown)) to (back && !MATH.containsMatchIn(card.back))
        }

        /** A multiple choice whose options keep their order (tts.read_options): its front reads
         * them, not its question. */
        private fun readOptions(card: Card) = card.fixedOrder && with(Anki) { card.isChoice() }

        /** What a card's front says (tts.spoken_front): its question as it shows; a text with gaps
         * whole, as a dictation (the words heard, written in the gaps). */
        fun spokenFront(card: Card): String {
            if (readOptions(card)) { // its options, in their order, each on its line
                return Anki.fixedOptions(card).map { speakable(it.replace(BRACKETS, "")) }.filter { LETTER.containsMatchIn(it) }.joinToString("\n")
            }
            if (GAP.containsMatchIn(card.front)) return spokenClozeBack(card) // whole, as a dictation
            val front = speakable(card.front.trim().replace(BRACKETS, ""))
            return if (LETTER.containsMatchIn(front)) front else ""
        }

        /** What a text with gaps says on its answer (tts.spoken_cloze_back): the whole text. */
        fun spokenClozeBack(card: Card): String {
            val said = speakable(GAP.replace(card.front.trim()) { it.groupValues[1] })
            return if (LETTER.containsMatchIn(said)) said else ""
        }

        /** What each side says read aloud (tts.spoken_sides), "" for a side not read. With the
         * lesson's dictation, a plain card's back always: its dictation card is heard. */
        fun spokenSides(card: Card, dictation: Boolean): Pair<String, String> {
            var (front, back) = soundSides(card)
            val cloze = GAP.containsMatchIn(card.front)
            if (dictation && !cloze && card.choices.none { it.isNotBlank() }) back = !MATH.containsMatchIn(card.back)
            val saidFront = if (front && card.front.isNotBlank()) spokenFront(card) else ""
            if (!back || card.front.isBlank()) return saidFront to ""
            if (cloze) return saidFront to spokenClozeBack(card)
            return saidFront to (if (card.back.isNotBlank()) spoken(card, dictation) else "")
        }

        // The voice chosen for a lesson whose voice is "auto" (Chirp 3 HD: the same name in
        // every language); a voice's name, as the page tells them from Anki locales
        const val DEFAULT_VOICE = "Aoede"
        const val TTS_RATE = "tts_rate" // the setting: the voice's speed, as the computer's
        const val VOICES = "voices" // the setting: the voice chosen per language variety, as the computer's
        val RATES = mapOf("-25%" to 0.75, "-10%" to Relay.SPEECH_RATE, "+0%" to 1.0)
        private const val MOVED = "sounds_in_lessons" // the older shared sounds moved into their lessons
        private val LEGACY = Regex("^[0-9a-f]{16}\\.mp3$") // an older version's name: a hash of (voice, speed, text)

        /** A sound's file, as the computer names them (core tts.filename): "la-madre-3f2a1c9e.mp3",
         * the same name for the same sound (core/shared-cases.json, sound_file). */
        fun fileName(text: String, voice: String, rate: String): String =
            "${slug(text).ifEmpty { "audio" }}-${sha1("$voice|$rate|$text").take(8)}.mp3"

        /** As the core's files.slugify(text, 30): only what is ASCII once decomposed ("cœur" → "cur"). */
        private fun slug(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFKD)
            .filter { it.code < 128 }.lowercase().replace(Regex("[^a-z0-9]+"), "-").trim('-').take(30).trimEnd('-')

        /** An older version's name for it (in `folder`): a hash of (voice, speed, the lines said). */
        private fun legacyName(text: String, voice: String, rate: String): String =
            sha1("$voice|${RATES[rate] ?: Relay.SPEECH_RATE}|${lines(text).joinToString("\n")}").take(16) + ".mp3"

        /** The lines read, each on its own (the computer's tts.lines): 200 characters a line. */
        private fun lines(text: String): List<String> =
            text.lines().map { it.trim().take(200) }.filter { it.isNotEmpty() }.ifEmpty { listOf(text.trim().take(200)) }

        private fun sha1(text: String): String =
            MessageDigest.getInstance("SHA-1").digest(text.toByteArray()).joinToString("") { "%02x".format(it) }
        const val SLOWED = "-10%" // the setting's default
        private const val NORMAL = "+0%"

        /** The backs' speed, kept with the lesson: the settings' slowdown (`slowed`) for a
         * language being learned or a dictation (time to write), normal otherwise. What the
         * instructions say ("slow", "normal") comes first: "slow" slows even when the settings
         * don't. As the computer's (generation._rate). */
        fun rate(slowed: String, speed: String, foreign: Boolean, dictation: Boolean): String = when {
            speed == "slow" -> if (slowed != NORMAL) slowed else SLOWED
            speed != "normal" && (foreign || dictation) -> slowed
            else -> NORMAL
        }
        private val VOICE = Regex("""^[a-z]{2,3}-[A-Z]{2}-[\w-]+$""")

        /** A voice the relay reads with (not an Anki locale, not none). */
        fun reads(voice: String) = VOICE.matches(voice)

        const val PARALLEL = 4 // sounds read at once

        /** The backs' language when it is one being learned: not the pupil's own (the page's,
         * its case and region aside), unless they are to be heard all the same (a
         * dictation, a text read aloud): then theirs when the AI gave none (it doesn't for their own language). As
         * the computer's (generation._learned, core/shared-cases.json). */
        fun learned(language: String, pupil: String, spelling: Boolean): String {
            val own = pupil.substringBefore('-').lowercase()
            return when {
                spelling -> language.trim().ifEmpty { own }
                own.isNotEmpty() && language.trim().lowercase().substringBefore('-') == own -> ""
                else -> language
            }
        }
    }
}
