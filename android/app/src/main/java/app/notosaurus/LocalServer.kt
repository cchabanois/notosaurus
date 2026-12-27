package app.notosaurus

import android.content.Context
import io.ktor.http.ContentType
import io.ktor.http.Headers
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.content.PartData
import io.ktor.http.content.forEachPart
import io.ktor.http.defaultForFilePath
import io.ktor.server.application.Application
import io.ktor.server.application.ApplicationCallPipeline
import io.ktor.server.application.call
import io.ktor.server.cio.CIO
import io.ktor.server.engine.EmbeddedServer
import io.ktor.server.engine.embeddedServer
import io.ktor.server.request.httpMethod
import io.ktor.server.request.receiveMultipart
import io.ktor.server.request.receiveText
import io.ktor.server.response.respondBytes
import io.ktor.server.response.respondText
import io.ktor.server.response.respondTextWriter
import io.ktor.server.routing.Route
import io.ktor.server.routing.RoutingContext
import io.ktor.server.routing.delete
import io.ktor.server.routing.get
import io.ktor.server.routing.post
import io.ktor.server.routing.put
import io.ktor.server.routing.routing
import io.ktor.utils.io.ByteReadChannel
import io.ktor.utils.io.readRemaining
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import kotlinx.io.readByteArray
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import java.io.File
import java.net.URI
import kotlin.concurrent.thread
import java.util.UUID

/** A step of a route told as it goes (LocalServer.stepping): a line to the page. */
typealias Step = suspend (JsonObject) -> Unit

/**
 * The computer's server, as the page sees it: the same /api routes (app/main.py),
 * answered on the phone. The page itself (assets/web/, the repository's
 * static/) is served from here too, so it runs unchanged.
 *
 * The routes only, by subject in *Routes.kt (SettingsRoutes, LessonRoutes…), with
 * what they share here (api, making…); the work in: Generation (a lesson made by the relay), Pictures,
 * Speech (the voices), Prompts, Computer ("With my computer"), Lessons (on the phone),
 * Anki (AnkiDroid), PageTexts (the page's languages).
 *
 * Listens on 127.0.0.1 only, and answers /api only with the cookie the app's WebView
 * has: another app on the phone can't use it.
 */
class LocalServer(
    dataDir: File,
    private val web: (String) -> ByteArray?, // a file of the page, by its path ("index.html", "i18n/fr.json")
    private val languages: () -> List<String>, // the page's languages ("en", "fr"…)
    internal val anki: AnkiTarget,
    internal val prefs: Preferences,
    examples: (String) -> ByteArray? = { null }, // a file of the example lessons, by its path ("fr/history/lesson.json": Example)
    internal val version: String = "",
    internal val requestAnkiPermission: suspend () -> Boolean = { false }, // AnkiDroid's permission dialog: granted?
    internal val apkgDb: (File) -> ApkgDb = ::AndroidApkgDb, // a package's database (the JVM tests: their own SQLite)
    internal val installAnki: () -> Unit = {}, // AnkiDroid's Play Store page
    // Google Play's review sheet (Reviews), shown over the app if it is in front: asked for?
    internal val askReview: () -> Boolean = { false },
    internal val scan: suspend () -> String? = { null }, // a QR code read by the camera (null: cancelled)
    // A file to write, where the user chooses it (Android's document picker: Drive, the SD
    // card…), suggested `name`; null: cancelled
    internal val createDocument: suspend (name: String, mime: String) -> Document? = { _, _ -> null },
    internal val modeChanged: () -> Unit = {}, // the app's shortcuts follow
    internal val turnPhoto: (ByteArray, Int) -> ByteArray = { data, _ -> data }, // a JPEG turned clockwise (Photos.turn)
    internal val cardSize: (ByteArray) -> ByteArray = { it }, // a picture as a card shows it (Photos.cardSize)
    recorder: Recorder? = null, // the microphone, for the page's 🎤 (none: no 🎤)
    listener: Listener? = null, // the phone's speech recognition: the 🎤's text as it comes (none: the relay's AI)
    internal val requestMicPermission: suspend () -> Boolean = { false }, // the microphone's permission dialog: granted?
    relayDirectory: String? = null, // where the relays are listed (RelayDirectory.URL); null: the built-in ones
    internal val subscriptions: SubscriptionStore? = null, // Google Play's subscription (none: a licence key only)
    // A debug or staging build: the relay chosen in the settings (the test one, one on the computer).
    // A release: the real one only, whatever was saved (a parent's typo, or someone's "tip",
    // would send the lessons elsewhere)
    internal val relayChoosable: Boolean = TEST_RELAY.isNotEmpty(),
    val token: String = UUID.randomUUID().toString(),
    private val busy: Relay.Busy = Relay.Busy.NONE, // told while a lesson waits for the relay or is sent (the app kept running: Working)
) {
    internal val relays = RelayDirectory(prefs, relayDirectory)
    internal val lessons = Lessons(File(dataDir, "lessons").apply { mkdirs() })
    internal val draft = Draft(File(dataDir, "draft")) // the lesson in progress, as the page left it
    internal val shared = Shared(File(dataDir, "shared")) // what was shared to the app, until the page takes it
    internal val reviews = Reviews(prefs)
    internal val children = Children(prefs) // the children the lessons are for (the page's "For: …")
    internal val exams = Exams(prefs, lessons) // the tests to prepare: lessons under one tag in AnkiDroid
    internal val example = Example(lessons, exams, prefs, examples) // the lessons there at the first launch
    internal val texts = PageTexts(web, languages)
    internal val prompts = Prompts(File(dataDir, "prompts.json"), texts)
    // The backs read aloud, kept in each lesson's folder (the previews' in audio/)
    internal val speech = Speech(File(dataDir, "audio").apply { mkdirs() }, prefs, ::relay, lessons::audio)
    // The lessons in one file, to keep them or move them (the computer's app/transfer.py's format)
    internal val transfer = LessonsTransfer(File(dataDir, "lessons"), lessons, prefs, children, exams, prompts, speech, version, leftOut = { example.untouched(it) })
    internal val cacheDir = File(dataDir, "cache") // a file being imported
    internal val pictures = Pictures(lessons, ::relay, cardSize) { switches.off(it) }
    internal val generation = Generation(lessons, prefs, ::relay, speech, children, anki::deckNames)
    internal val computer = Computer(prefs, modeChanged)
    internal val switches = Switches(prefs, version)
    internal val saved = Saved(prefs) // what the page keeps on this phone (the child chosen…)
    internal val credits = Credits(prefs, ::relay) { web("figure-credits.json") } // the figures' (licences page)
    internal val dictation = recorder?.let { Dictation(File(dataDir, "dictation").apply { mkdirs() }, it, ::relay, listener) }
    // The note types, the computer's (note-types.json, beside the page): the packages' (ExportRoutes)
    internal val noteTypes by lazy { NoteTypes.parse(web("note-types.json")!!.decodeToString()) }
    internal val soundsAhead = SoundsAhead(::makeSounds) // the backs' sounds read once a lesson is saved
    private val ongoing = CoroutineScope(SupervisorJob() + Dispatchers.IO) // what is told as it goes (told)
    private lateinit var server: EmbeddedServer<*, *>

    /** Starts it; returns its port. */
    fun start(): Int {
        server = embeddedServer(CIO, port = 0, host = "127.0.0.1") { module() }
        server.start(wait = false)
        return runBlocking { server.engine.resolvedConnectors().first().port }
    }

    fun stop() {
        soundsAhead.stop()
        ongoing.cancel()
        licensing.stop()
        if (::server.isInitialized) server.stop(gracePeriodMillis = 0, timeoutMillis = 1000)
    }

    /** The lesson's backs' sounds read in a moment (SoundsAhead), when the send would read
     * them: a relay voice, a licence for the relay, sending to AnkiDroid and reading aloud not
     * turned off. */
    internal fun soundsSoon(lesson: JsonObject) {
        if (readsAhead(lesson)) soundsAhead.soon(lesson.string("id"))
    }

    private fun readsAhead(lesson: JsonObject) =
        Speech.reads(lesson.string("voice")) && licence().isNotEmpty() && !switches.off("anki.send") && !switches.off("speech.speak")

    /** The lesson's missing sounds, as the send reads them (same texts, voice, rate: same files). */
    private suspend fun makeSounds(id: String) {
        val lesson = lessons.get(id)?.takeIf(::readsAhead) ?: return // as saved now: it may have changed, or gone
        val deck = Deck(lesson.string("deck"), json.decodeFromJsonElement(ListSerializer(Card.serializer()), lesson["cards"] ?: JsonArray(emptyList())))
        fun on(option: String) = lesson[option]?.jsonPrimitive?.content == "true"
        speech.sounds(deck, lesson.string("voice"), on("dictation") || on("dictation_only"), lesson.string("rate"), id)
    }

    init {
        // A key saved before keys were per relay: the relay in use then is its own
        prefs[KEY]?.takeIf { it.isNotEmpty() }?.let {
            prefs[keyOf(relayUrl())] = it
            prefs[KEY] = ""
        }
        // The sounds an older version kept together moved into their lessons, once, in the
        // background (a few seconds of copies at most: not at the app's start)
        thread(isDaemon = true, name = "sounds-into-lessons") {
            runCatching { speech.moveIntoLessons(lessons.list()) } // failed: each sound still found there when read (Speech.read)
        }
    }

    /** The relay, with its licence key. */
    /** `work` with the app kept running (Working), left in the background too: a lesson sent to AnkiDroid. */
    internal suspend fun <T> kept(work: suspend () -> T): T {
        busy.begin()
        try {
            return work()
        } finally {
            busy.end()
        }
    }

    internal fun relay() = Relay(relayUrl(), licence(), lost = relays::refreshSoon, lapsed = licensing::recheckSoon, rejected = licensing::forget, noKey = licensing::trialKey, busy = busy)

    /** The licence: its key, the free trial, Google Play's purchases (Licensing). */
    internal val licensing = Licensing(prefs, ::relayUrl, subscriptions)

    internal fun relayUrl() = when {
        !relayChoosable -> relays.real()
        else -> prefs[RELAY] ?: if (DEFAULT_RELAY == TEST_RELAY) relays.test() else relays.real()
    }

    /** The licence key of the relay in use: each relay keeps its own (the test one has its own licences). */
    internal fun licence() = licensing.key()

    /** A text of the page's languages (the app's shortcuts), English when missing. */
    fun text(lang: String, vararg keys: String): String? = texts.get(lang, *keys) ?: texts.get("en", *keys)

    fun Application.module() {
        // A change another site asks (a page the WebView was sent to) refused, as the computer
        // refuses it (app/origins.py): the page's own requests are same-origin
        intercept(ApplicationCallPipeline.Plugins) {
            val server = call.request.local
            if (!sameSite(call.request.httpMethod.value, call.request.headers, "${server.serverHost}:${server.serverPort}")) {
                call.respondText(error("origin.not_allowed", JsonObject(emptyMap())).toString(), ContentType.Application.Json, HttpStatusCode.Forbidden)
                finish()
            }
        }
        routes()
    }

    private fun Application.routes() = routing {
        settingsRoutes(this@LocalServer)
        languageRoutes(this@LocalServer)
        draftRoutes(this@LocalServer)
        sharedRoutes(this@LocalServer)
        savedRoutes(this@LocalServer)
        promptRoutes(this@LocalServer)
        lessonRoutes(this@LocalServer)
        generationRoutes(this@LocalServer)
        dictationRoutes(this@LocalServer)
        pictureRoutes(this@LocalServer)
        ankiRoutes(this@LocalServer)
        exportRoutes(this@LocalServer)
        examRoutes(this@LocalServer)
        subscriptionRoutes(this@LocalServer)

        // --- The page
        get("/{path...}") {
            val path = call.parameters.getAll("path").orEmpty().joinToString("/").ifEmpty { "index.html" }
            val bytes = path.takeUnless { ".." in it }?.let(web)
            if (bytes == null) call.respondText("", status = HttpStatusCode.NotFound)
            else {
                call.response.headers.append("Content-Security-Policy", PAGE_POLICY)
                call.respondBytes(bytes, ContentType.defaultForFilePath(path))
            }
        }
    }

    // --- Routes: the token checked, errors as the page expects them (Errors.kt)

    internal fun Route.api(method: String, path: String, handler: suspend RoutingContext.() -> JsonElement) {
        val body: suspend RoutingContext.() -> Unit = {
            if (allowed()) {
                val (status, answer) = try {
                    HttpStatusCode.OK to handler()
                } catch (e: Exception) {
                    failure(e) ?: throw e
                }
                call.respondText(answer.toString(), ContentType.Application.Json, status)
            }
        }
        when (method) {
            "GET" -> get(path, body)
            "POST" -> post(path, body)
            "PUT" -> put(path, body)
            "DELETE" -> delete(path, body)
        }
    }

    internal suspend fun RoutingContext.allowed(): Boolean {
        if (call.request.cookies[COOKIE] == token) return true
        call.respondText(error("device.not_paired", JsonObject(emptyMap())).toString(), ContentType.Application.Json, HttpStatusCode.Unauthorized)
        return false
    }

    /**
     * An answer told line by line (Relay.STREAM_TYPE) as `work` goes, then what it
     * answers, else {"cancelled"} ("Cancel": Generation.cancellable) or {"error"}. The work is
     * the server's, not the request's: the page gone meanwhile (the settings opened, reloaded), it
     * goes on, untold, and what it makes is saved, as on the computer (app/routes/common.py, streamed).
     */
    private suspend fun RoutingContext.told(work: suspend (Step) -> JsonObject) {
        val lines = Channel<JsonObject>(Channel.UNLIMITED) // never waits for the page
        ongoing.launch {
            try {
                lines.send(
                    try {
                        work { lines.send(it) }
                    } catch (e: Cancelled) {
                        buildJsonObject { put("cancelled", true) }
                    } catch (e: CancellationException) {
                        throw e // the server stopped
                    } catch (e: Exception) {
                        val detail = failure(e)?.second?.get("detail") ?: error("internal", JsonObject(emptyMap()))["detail"]!!
                        buildJsonObject { put("error", detail) }
                    },
                )
            } finally {
                lines.close()
            }
        }
        call.respondTextWriter(ContentType.parse(Relay.STREAM_TYPE)) {
            for (line in lines) withContext(Dispatchers.IO) {
                write("$line\n")
                flush()
            }
        }
    }

    /**
     * A lesson made (a new one, or again in its place): as JSON, or as the AI writes
     * it when the page asks Relay.STREAM_TYPE, as the computer answers (app/main.py,
     * _streamed): {"card"} (or {"restart"}; {"step"}: what the AI is at) lines, then {"lesson"}, {"error"} or
     * {"cancelled"}. The form is read first: the answer then outlives the request.
     */
    internal fun Route.making(path: String, make: suspend RoutingContext.(GenerationForm, OnCard) -> JsonObject) {
        post(path) {
            if (!allowed()) return@post
            val form = try {
                form()
            } catch (e: Exception) {
                val (status, answer) = failure(e) ?: throw e
                call.respondText(answer.toString(), ContentType.Application.Json, status)
                return@post
            }
            if (call.request.headers[HttpHeaders.Accept]?.contains(Relay.STREAM_TYPE) != true) {
                val (status, answer) = try {
                    HttpStatusCode.OK to make(form) {}
                } catch (e: Exception) {
                    failure(e) ?: throw e
                }
                call.respondText(answer.toString(), ContentType.Application.Json, status)
                return@post
            }
            val routing = this
            told { line ->
                // What the AI is at (slow, the fallback model, the figures): told as it comes too
                val lesson = withContext(Telling { step -> line(buildJsonObject { put("step", step) }) }) {
                    routing.make(form) { card ->
                        line(if (card != null) buildJsonObject { put("card", card) } else buildJsonObject { put("restart", true) })
                    }
                }
                buildJsonObject { put("lesson", lesson) }
            }
        }
    }

    /**
     * A JSON route told as it goes when the page asks Relay.STREAM_TYPE, as the computer's
     * (app/routes/anki.py, _steps): the `step` lines the work tells ({"step": "sounds",
     * "done", "total"}, {"step": "cards"}), then {"result"}, {"error"} or {"cancelled"} ("Cancel":
     * Generation.cancellable). Without it: its answer, as `api`. The body is read first (none:
     * {}): the answer then outlives the request.
     */
    internal fun Route.stepping(path: String, work: suspend RoutingContext.(JsonObject, Step) -> JsonObject) {
        post(path) {
            if (!allowed()) return@post
            val req = call.receiveText().let { if (it.isBlank()) JsonObject(emptyMap()) else json.parseToJsonElement(it).jsonObject }
            if (call.request.headers[HttpHeaders.Accept]?.contains(Relay.STREAM_TYPE) != true) {
                val (status, answer) = try {
                    HttpStatusCode.OK to work(req) {}
                } catch (e: Exception) {
                    failure(e) ?: throw e
                }
                call.respondText(answer.toString(), ContentType.Application.Json, status)
                return@post
            }
            val routing = this
            told { line -> buildJsonObject { put("result", routing.work(req, line)) } }
        }
    }

    internal fun RoutingContext.param(name: String) = call.parameters[name]!!
    internal suspend fun RoutingContext.body() = json.parseToJsonElement(call.receiveText()).jsonObject
    internal fun RoutingContext.lesson() = lessons.get(param("id")) ?: notFound()
    internal fun RoutingContext.lang() = call.request.headers["X-Notosaurus-Lang"]?.lowercase() ?: "en"
    internal fun RoutingContext.languageName() = texts.get(lang(), "meta", "englishName") ?: "English"

    internal fun RoutingContext.cardIndex(lesson: JsonObject): Int =
        lesson.cards().indexOfFirst { it.string("id") == param("card") }.takeIf { it >= 0 } ?: throw BadRequest("card.not_found")

    /** The request's parts, each given to `take` then disposed. One refused (BadRequest): the
     * rest passed over unread, never kept, then the refusal thrown (Ktor's multipart reader
     * waits for every part to be gone through: refused halfway, the answer never came). */
    internal suspend fun RoutingContext.eachPart(formFieldLimit: Long = 20L * 1024 * 1024, take: suspend (PartData) -> Unit) {
        var refused: BadRequest? = null
        call.receiveMultipart(formFieldLimit = formFieldLimit).forEachPart { part ->
            try {
                if (refused == null) take(part)
            } catch (e: BadRequest) {
                refused = e
            } finally {
                part.dispose()
            }
        }
        refused?.let { throw it }
    }

    /** The page's form for making a lesson, read whole first (the answer may outlive the request). */
    internal suspend fun RoutingContext.form(): GenerationForm {
        val fields = mutableMapOf<String, String>()
        val images = mutableListOf<ByteArray>()
        eachPart { part ->
            when (part) {
                is PartData.FormItem -> fields[part.name!!] = part.value
                is PartData.FileItem -> images += readImage(images.size, part.provider())
                else -> {}
            }
        }
        return GenerationForm(fields, images, lang(), languageName())
    }

    companion object {
        const val COOKIE = "notosaurus_app"

        private val READING = setOf("GET", "HEAD", "OPTIONS")

        /** Whether a request may change something, as the computer's app/origins.py says: reading
         * always; else not sent cross-site, its Origin (when a browser gives one) the server's own
         * (`host`: its name and port, as the request reached it). */
        internal fun sameSite(method: String, headers: Headers, host: String): Boolean {
            if (method in READING) return true
            if (headers["Sec-Fetch-Site"]?.lowercase() == "cross-site") return false
            val origin = headers[HttpHeaders.Origin] ?: return true
            val uri = runCatching { URI(origin) }.getOrNull() ?: return false
            if (uri.scheme != "http" || uri.host == null || uri.rawPath.orEmpty() !in setOf("", "/") || uri.rawQuery != null) return false
            val ours = runCatching { URI("http://$host") }.getOrNull() ?: return false
            fun port(u: URI) = if (u.port == -1) 80 else u.port
            return ours.host != null && uri.host.lowercase() == ours.host.lowercase() && port(uri) == port(ours)
        }

        // The page's files: its own scripts only, as the computer serves them (app/origins.py, PAGE_POLICY)
        const val PAGE_POLICY = "default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; " +
            "img-src 'self' data: blob:; media-src 'self' data: blob:; font-src 'self' data:; " +
            "connect-src 'self' data: blob:; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; " +
            "form-action 'self'; frame-ancestors 'none'"
        // As the computer's and the relay's (tests/test_android_mirrors.py checks they are the same)
        const val MAX_PHOTOS = 30 // a lesson's pages (app/routes/common.py, MAX_PAGES)
        const val MAX_PER_CALL = 10 // read in one call, the relay's cap (calls.MAX_IMAGES): the page sends more in several
        const val MAX_IMAGE_BYTES = 4 * 1024 * 1024 // a photo sent, as the relay caps it (relay_api.MAX_IMAGE_BYTES)

        /** One more photo for the AI, `kept` already read, as the computer reads them
         * (app/routes/common.py, read_photo): more than one call takes refused before it is
         * read, it read only up to the relay's cap. */
        internal suspend fun readImage(kept: Int, channel: ByteReadChannel): ByteArray {
            if (kept >= MAX_PER_CALL) throw BadRequest("extract.too_many", buildJsonObject { put("max", MAX_PER_CALL) })
            return readPhoto(channel)
        }

        /** A photo uploaded (for the AI, a card's own), read only up to the relay's cap:
         * anything far heavier refused before filling memory (extract.too_large). */
        internal suspend fun readPhoto(channel: ByteReadChannel): ByteArray =
            channel.readCapped(MAX_IMAGE_BYTES, "extract.too_large", buildJsonObject { put("max", MAX_IMAGE_BYTES / (1024 * 1024)) })

        /** The kinds of photo taken as a card's own picture, as the computer's (app/routes/common.py). */
        val IMAGE_TYPES = listOf("image/jpeg", "image/png", "image/webp", "image/gif")

        /** Whether `data` is an image of one of IMAGE_TYPES, by its first bytes (JPEG, PNG, WebP,
         * GIF): what isn't one is refused, as the computer's (its picture not read). */
        internal fun isImage(data: ByteArray): Boolean {
            fun starts(vararg bytes: Int, at: Int = 0) = data.size >= at + bytes.size && bytes.indices.all { data[at + it] == bytes[it].toByte() }
            fun text(value: String, at: Int = 0) = starts(*value.map { it.code }.toIntArray(), at = at)
            return starts(0xFF, 0xD8, 0xFF) || starts(0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A) ||
                text("GIF87a") || text("GIF89a") || (text("RIFF") && text("WEBP", at = 8))
        }

        // The welcome accepted (its version): raised when what it says changes a lot, so it shows again
        const val WELCOME = "welcome"
        const val WELCOME_VERSION = 1

        // The settings
        const val RELAY = "relay"
        const val KEY = "key" // the licence key: saved per relay (keyOf), this name only before

        fun keyOf(relay: String) = "$KEY@${relay.trimEnd('/')}"
        const val INSTRUCTIONS = "instructions"
        // Asked of the AI at every generation, on unless turned off ("false"), as the computer's
        const val FUN_FACTS = "fun_facts"
        const val HELPS = "helps"
        const val PICTURES = "pictures"

        const val TTS_RATE = Speech.TTS_RATE

        // The relay of a fresh install, by the build (app/build.gradle.kts): the test instance
        // while developing, the real one in a release (changed in the settings, "Advanced", but in a
    // debug or staging build only: relayChoosable).
        // Built in; where they are now: RelayDirectory
        val DEFAULT_RELAY: String = BuildConfig.DEFAULT_RELAY
        val REAL_RELAY: String = BuildConfig.REAL_RELAY
        val TEST_RELAY: String = BuildConfig.TEST_RELAY // "" in a release

        // Which Notosaurus the app shows: its own (phone) or the computer's (the add-on's)
        const val MODE = "mode"
        const val PHONE_MODE = "phone"
        const val COMPUTER_MODE = "computer"
        const val COMPUTER = "computer" // the computer's address, as its QR code gives it (with its token)
        const val COMPUTER_NAME = "computer_name" // its name, shown in the settings ("" when it didn't say)

        /** The app's: the page from its assets (its own files in page/ first, then the
         * repository's static/, in web/), data in its own files, AnkiDroid. */
        fun forApp(
            context: Context,
            version: String,
            requestAnkiPermission: suspend () -> Boolean,
            installAnki: () -> Unit,
            askReview: () -> Boolean,
            scan: suspend () -> String?,
            createDocument: suspend (String, String) -> Document?,
            modeChanged: () -> Unit,
            requestMicPermission: suspend () -> Boolean,
            activity: () -> android.app.Activity?, // Google Play's purchase screen shows over it
        ): LocalServer {
            lateinit var server: LocalServer
            val working = Working(context.applicationContext) { key ->
                server.text(java.util.Locale.getDefault().language, "android", "working", key) ?: "Notosaurus"
            }
            Working.current = working
            server = LocalServer(
                dataDir = context.filesDir,
                web = { path -> asset(context, "page/$path") ?: asset(context, "web/$path") },
                languages = {
                    context.assets.list("web/i18n").orEmpty().filter { it.endsWith(".json") }.map { it.removeSuffix(".json") }
                },
                anki = Anki(context),
                prefs = SharedPreferencesStore(context),
                examples = { path -> asset(context, "examples/$path") },
                version = version,
                requestAnkiPermission = requestAnkiPermission,
                installAnki = installAnki,
                askReview = askReview,
                scan = scan,
                createDocument = createDocument,
                modeChanged = modeChanged,
                turnPhoto = Photos::turn,
                cardSize = Photos::cardSize,
                recorder = MicRecorder(context),
                listener = PhoneListener(context),
                requestMicPermission = requestMicPermission,
                relayDirectory = RelayDirectory.URL,
                subscriptions = PlayStore(context, activity),
                busy = working,
            )
            return server
        }

        private fun asset(context: Context, path: String) =
            runCatching { context.assets.open(path).use { it.readBytes() } }.getOrNull()
    }
}

/** A file the user chose to write: its name as created (the suggested one, or Android's
 * "… (1).zip" when one of that name was there), and where to write it. */
class Document(val name: String, val out: java.io.OutputStream)

/** An uploaded part's bytes, read only up to `max`: heavier refused (`code`, `params`) as soon
 * as it passes it, before filling memory. */
internal suspend fun ByteReadChannel.readCapped(max: Int, code: String, params: JsonObject = JsonObject(emptyMap())): ByteArray {
    val data = readRemaining(max + 1L).readByteArray()
    if (data.size > max) throw BadRequest(code, params)
    return data
}
