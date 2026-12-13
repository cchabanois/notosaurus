package app.notosaurus

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject

// The relay's API, version 1 (notosaurus_core.relay_api in core/,
// described by core/relay-api-v1.json): the part this app uses.

val json = Json {
    ignoreUnknownKeys = true // the relay may add fields
    explicitNulls = false
    encodeDefaults = true
}

@Serializable
data class Mask(val page: Int, val n: Int, val box: List<Double>)

@Serializable
data class Card(
    val front: String,
    val back: String,
    val choices: List<String> = emptyList(),
    // A multiple choice's options kept in one order (Anki.fixedOptions), read aloud on its front
    @SerialName("fixed_order") val fixedOrder: Boolean = false,
    val info: String = "",
    val subdeck: String = "",
    val tags: List<String> = emptyList(),
    val mask: Mask? = null,
    @SerialName("picture_prompt") val picturePrompt: String = "",
    val figure: String = "",
    val picture: String = "", // its picture's file, in the lesson's images/
    @SerialName("picture_on_back") val pictureOnBack: Boolean = false,
    // Where its picture comes from (the page's picture_source): what its credit says (Pictures.credit)
    @SerialName("picture_source") val pictureSource: PictureOrigin? = null,
    // Where it is read aloud: "back", "front", "both", "none"; "" as before its choice (Speech.soundSides)
    val sound: String = "",
    val id: String = "", // the lesson's id for it
    @SerialName("fun_fact") val funFact: String = "", // "did you know", with the info
    val explanation: String = "", // the helps on the back
    val mnemonic: String = "",
    val voice: String = "", // its sound's voice, when not the lesson's (Speech.cardVoice)
)

/** A card's picture_source, what its credit needs: a free picture's source, licence, author
 * and pages (the rest of it, the page's own). */
@Serializable
data class PictureOrigin(
    val source: String = "",
    val licence: String = "",
    val author: String = "",
    @SerialName("licence_url") val licenceUrl: String = "",
    val page: String = "",
)

@Serializable
data class Deck(val deck: String, val cards: List<Card>)

@Serializable
data class Account(
    val plan: String,
    @SerialName("credits_left") val creditsLeft: Int,
    @SerialName("daily_left") val dailyLeft: Int,
    @SerialName("renews_at") val renewsAt: String? = null,
    @SerialName("ends_at") val endsAt: String? = null, // a subscription's (Google Play): its paid period's end
    @SerialName("on_hold") val onHold: Boolean = false, // past its end because a renewal's payment failed
    val notice: Notice? = null, // a message for every user, set on the relay
    val disabled: List<String> = emptyList(), // relay_api.FEATURES turned off for now
    val latest: String = "", // the app's latest version ("" not said)
    @SerialName("drawing_credits") val drawingCredits: Int? = null, // about what a picture drawn by the AI costs
)

/** A message for every user of the app (relay_api.Notice): its text by language. */
@Serializable
data class Notice(val id: String, val level: String = "info", val texts: Map<String, String>)

/** Every error of the relay: a code (relay.*, llm.*) and its parameters. */
@Serializable
data class ApiError(val code: String, val params: JsonObject = JsonObject(emptyMap()))

class RelayException(val code: String, val params: JsonObject = JsonObject(emptyMap())) :
    Exception(if (params.isEmpty()) code else "$code $params")
