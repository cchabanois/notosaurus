package app.notosaurus

import io.ktor.server.routing.Route
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** The subscription (Google Play), in the app's settings: what is offered, subscribing,
 * restoring it on a new phone, Google Play's page to manage it. Every purchase is checked
 * by the relay (/v1/subscribe), which answers its licence key, kept as a typed key is. */
internal fun Route.subscriptionRoutes(server: LocalServer) {
    with(server) {
        // What is offered; without a key, a subscription this Google account has is restored
        api("GET", "/api/admin/subscription") {
            val store = subscriptions
            val offers = store?.let { withContext(Dispatchers.IO) { runCatching { it.offers() }.getOrNull() } }.orEmpty()
            var restored = false
            // No key yet, or a purchase whose licence isn't had yet (paid later, or the relay not
            // reached once it was paid): the one this Google account has
            if (store != null && (licence().isEmpty() || licensing.purchasePending)) {
                val owned = withContext(Dispatchers.IO) { runCatching { store.owned() }.getOrDefault(emptyList()) }
                restored = owned.firstNotNullOfOrNull { token -> runCatching { licensing.licensed(token) }.getOrNull() } != null
            }
            buildJsonObject {
                put("offers", JsonArray(offers.map { buildJsonObject { put("plan", it.plan); put("price", it.price); put("trial_days", it.trialDays) } }))
                put("restored", restored)
                put("trial", store != null && !licensing.trialRefused) // the free trial (no card), offered without a key
            }
        }
        // Google Play's purchase screen for a base plan, then the relay's licence for the purchase
        api("POST", "/api/admin/subscription/subscribe") {
            val store = subscriptions ?: throw BadRequest("subscription.unavailable")
            val plan = body().string("plan").takeIf { it in PlayStore.PLANS } ?: throw BadRequest("subscription.none")
            // Looked for again as the settings open until its licence is had, from now on: paid, then
            // the relay out of reach or the app closed, a free trial's key hiding it
            val before = licensing.purchasePending
            if (!before) licensing.purchasePending = true
            when (val bought = store.subscribe(plan)) {
                is Bought.Paid -> licensing.licensed(bought.token)
                // Paid later (some ways to pay): restored as the settings open once Google Play has it
                Bought.Pending -> buildJsonObject { put("pending", true) }.also { licensing.purchasePending = true }
                Bought.Owned -> restored(store)
                Bought.GivenUp -> buildJsonObject { put("cancelled", true) }.also { if (!before) licensing.purchasePending = false }
            }
        }
        // A new phone, the app reinstalled: the subscription this Google account has
        api("POST", "/api/admin/subscription/restore") {
            val store = subscriptions ?: throw BadRequest("subscription.unavailable")
            restored(store)
        }
        api("POST", "/api/admin/subscription/manage") {
            subscriptions?.manage()
            buildJsonObject { put("opened", subscriptions != null) }
        }
    }
}

/** The licence of the subscription this Google account has; its account. */
private suspend fun LocalServer.restored(store: SubscriptionStore): JsonObject {
    val owned = withContext(Dispatchers.IO) { store.owned() }
    return licensing.licensed(owned.firstOrNull() ?: throw BadRequest("subscription.none"))
}
