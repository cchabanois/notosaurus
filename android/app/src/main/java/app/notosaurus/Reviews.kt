package app.notosaurus

/** Google Play's review asked for in the app (In-App Review), after cards sent into AnkiDroid:
 * once the parent has sent a second lesson, then at most once a month. Google Play decides
 * whether its sheet shows (its own quota), and never says whether a review was left. */
internal class Reviews(private val prefs: Preferences, private val now: () -> Long = System::currentTimeMillis) {
    /** Asked for now, `lessonsSent` lessons having been sent into AnkiDroid? */
    fun due(lessonsSent: Int): Boolean {
        if (lessonsSent < LESSONS) return false
        val last = prefs[ASKED_AT]?.toLongOrNull() ?: return true
        return now() - last >= DAYS * 86_400_000L
    }

    /** Asked for: not again before a month. */
    fun asked() {
        prefs[ASKED_AT] = now().toString()
    }

    companion object {
        const val ASKED_AT = "review_asked_at" // when it was last asked for (ms since 1970)
        const val LESSONS = 2
        const val DAYS = 30
    }
}
