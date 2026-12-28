# Notosaurus for Android

Photos of a lesson become cards in AnkiDroid, through the Notosaurus relay (`/v1`,
see `core/notosaurus_core/relay_api.py` and `core/relay-api-v1.json`). No computer,
no API key. Not on Google Play yet: its release is built and signed (see Build and try).

## The web page in the app

The app shows **Notosaurus's own page** (the repository's `static/`: the same
screens, prompts and languages as on the computer) in a WebView. What the computer's
server does for it (`/api/...`, app/main.py) is done on the phone by `LocalServer`:
the AI through the relay, the lessons on the phone, the cards into AnkiDroid.

```
Notosaurus page (static/) ──/api──▶ LocalServer (Ktor, 127.0.0.1) ──┬── relay /v1 (AI)
                                                                     ├── Lessons (phone storage)
                                                                     └── AnkiDroid (cards)
```

What the computer does, the app does too: every prompt and card type (diagrams,
figures, pictures found or drawn, voices), correcting and explaining, completing or
regenerating a lesson, photos turned by hand (↻), children, ⧉ Copy for…, tests to prepare,
cards updated in AnkiDroid when a lesson is sent again. Its own: the subscription and the
free trial (Google Play), 📷 scanning several pages in one go (Google's document scanner), 🎤 dictating an instruction or a correction, ⚑ reporting the AI's
content, what the service tells for now (a notice, features off, an update). Left out:
the `.apkg` download (the cards go to AnkiDroid) and Ko-fi (the subscription pays).

| File | |
|---|---|
| `MainActivity.kt` | the WebView: the page's file inputs (camera, gallery, PDF), back button, AnkiDroid's permission |
| `Scanner.kt` | the page's 📷: Google's document scanner (ML Kit, through Google Play services: no camera permission), several pages in one go, each found, flattened and cropped, as many as the lesson has room for; its module fetched in the background at the first launch; the phone's camera when it can't be used (no Google Play services, its module not there yet, a phone it doesn't run on). The device tests give a fake one |
| `LocalServer.kt` | the page's `/api` routes, and its files (assets/web/) |
| `assets/page/admin.html`, `settings.js` | the app's settings page (the page's ⚙️): licence and its credits, AnkiDroid, standing instructions, lessons on the phone, relay address (advanced); texts under `android` in the web page's i18n files |
| `assets/page/unreachable.html` | "With my computer", the computer not answering: try again, scan again, use without computer |
| `Shared.kt` | "Share" to Notosaurus from another app (photos, PDFs, a text): kept until the page takes them as a new lesson's pages (`/api/shared`) |
| `Shortcuts.kt` | the icon's shortcuts ("Without computer", "With my computer"), once a computer is connected |
| `Preferences.kt` | the settings, kept on the phone |
| `Lessons.kt` | lessons on the phone, as the computer keeps them (lesson.json, page-N.jpg) |
| `Relay.kt`, `Api.kt` | the relay's client (`/v1`), its errors |
| `Working.kt` | the app kept running while the AI works (a short foreground service): left in the background, Android 15+ would cut its network, its call to the relay with it |
| `PageDownloads.kt` | a file the page downloads (the computer's "⬇️ .apkg": a `blob:` link the WebView would drop), read by the page and saved in the phone's Downloads |
| `Anki.kt` | AnkiDroid's API: note type, decks and sub-decks, notes, duplicates. Asked for at the first "Add to Anki": its Play Store page when it's missing, its permission dialog when it isn't allowed yet |
| `Formulas.kt` | a card's formulas as they go to AnkiDroid: none of MathJax's `html` commands (`\href`, `\style`…), no CSS of their own (`\bbox`, `\mmlToken`…), as the computer's (`app/note_types/formulas.py`) |
| `*Routes.kt` | the `/api` routes by subject (lessons, generation, pictures, AnkiDroid, tests, settings, subscription…) |
| `Generation.kt`, `Pictures.kt`, `Speech.kt`, `Dictation.kt` | a lesson made by the relay; the cards' pictures; the backs read aloud (the relay's voices); 🎤 |
| `Subscription.kt` | Google Play Billing: subscribing, restoring, the free trial (Play Integrity) |
| `Switches.kt` | what the relay tells for now: a notice, features off, an update |
| `Children.kt`, `Exams.kt` | the children's cards, the tests to prepare |

The page is copied at build time from this revision's `static/` (another with
`-Pnotosaurus.web=<path>`), with the figures' credits (core's `figure_credits.json`, as
`web/figure-credits.json`: the licences page's when the relay can't give its own,
`Credits.kt`): a change to the page and the app goes in one pull request,
and a build always ships the page it was tested with. The app's own files
(`assets/page/`) are served first, then the web page's: its `admin.html` replaces the
computer's. The relay's address is the emulator's by default (`LocalServer.DEFAULT_RELAY`),
changed in the settings ("Advanced"); the licence key is entered there too.

The page tells the app's differences from `/api/config` (`apkg`, `donations`,
`profiles`, `report`, `dictation`…): no Anki profile badge, no `.apkg` button, no Ko-fi;
Alpine.js and MathJax come with the page (`static/vendor/`), so it works offline.

### The example lessons

`app/src/main/assets/examples/<language>/<name>/`: lessons already made (`lesson.json`,
`page-1.jpg`, `images/`, and `audio/` when it has a voice: its sounds, named as `Speech` names
them, so none is asked of the relay), among the lessons from the first launch on, in the page's language
(`Example.kt`: when each is added, takes another language's place, or is the user's). A lesson has
the same name in every language; `index.json` lists the names in their order, the first one opened
after the welcome. A language is added by its folders alone, and may lack some: the English ones are then shown. `ExampleTest`
checks that each is whole. Its photo is shrunk as the page shrinks a pupil's (`resize` in
`static/app-photos.js`: 1600 px), its JPEG
quality 65 instead of 85, since every phone downloads it.

A page written for each (never a pupil's, nor a book's), its facts checked, its cards made by
Notosaurus and their text left as the AI wrote it. The French history one: its page's "photo" is a
computer image (Blender; the wood: Poly Haven's `oak_veneer_01`, CC0); its maps drawn by
Notosaurus; its two photos, chosen by hand, are in the public domain (Ferdinand Schmutzer, about 1914;
Agence Rol, 1915; Wikimedia Commons, their pages in `lesson.json`'s `picture_source`). The French
vocabulary one (English words): its photo made the same way, six of its pictures cut
out of the page by the app, four drawn by the app's image model, its sounds read by the relay's default British voice. The
French maths one (volumes): its "photo" an exercise book made in Blender too (the cloth: Poly Haven's `rough_linen`,
CC0; the handwriting: Playwrite FR Moderne and Kalam, OFL), its solids drawn by Notosaurus. The
French science one (the states of water, a quiz): the same exercise book (the cloth: Poly Haven's
`fabric_pattern_07`, CC0), its diagram our own; one inexact fun fact taken out of its cards.
The French diagram one (a volcano in section: its labels hidden, sentences with gaps): a worksheet and a
drawing of our own, on a wooden table (Poly Haven's `dark_wooden_planks`, CC0).
The French dictation one: a passage of Victor Hugo's *Les Misérables* (public domain, its text as on
Wikisource), an exercise book and a drawing of our own (the cloth: Poly Haven's `fabric_pattern_05`,
CC0), its sounds the relay's voice; one unchecked fun fact taken out, one explanation reworded.
The French recitation one: Arthur Rimbaud's *Le Dormeur du val* (public domain, its text as in two editions
on Wikisource), an exercise book and a drawing of our own (the table: Poly Haven's `oak_veneer_01`, CC0), its
sounds the relay's voice; one inexact fun fact taken out.
The French routine one (the time and the daily routine in Spanish): no photo, made from its instructions alone,
its clocks drawn by the app, its sounds the relay's voice; one fun fact reworded (the age of the "instituto").

The English ones are the same eight for a British pupil, their pages written and photographed the same way
(the handwriting: Playwrite GB S, OFL): the vocabulary is French words (the French lesson's pictures), the dictation a passage of Charles
Dickens's *Oliver Twist* (Project Gutenberg's text), the poem William Blake's *The Tyger* (John Sampson's 1905 edition on
Wikisource, "&" and "sieze" written as today). Two fun facts taken out (inexact), one way to remember a
spelling reworded, one word given its British spelling. They are also what a language without its own shows.

The German, Spanish, Italian and Brazilian Portuguese ones are the same eight, for a pupil of each country, made the
same way (the handwriting: Playwrite DE Grund, ES, IT Moderna and BR, OFL): the vocabulary is English words (the French
lesson's pictures), the routine the time in Spanish, or in French for the Spanish one. Their dictations and poems are in
the public domain, their texts as on Wikisource (Espronceda's as in Project Gutenberg's *El Estudiante de Salamanca and
Other Selections*), spelled as today:

| | Dictation | Poem |
|---|---|---|
| `de` | the Brothers Grimm, *Die Bremer Stadtmusikanten* | Eduard Mörike, *Er ist's* |
| `es` | Miguel de Cervantes, *Don Quijote de la Mancha* | José de Espronceda, *Canción del pirata* (its beginning) |
| `it` | Carlo Collodi, *Le avventure di Pinocchio* | Giosuè Carducci, *San Martino* |
| `pt` | Machado de Assis, *Um Apólogo* | Gonçalves Dias, *Canção do Exílio* |

In their cards, inexact fun facts and explanations taken out or reworded, a label the AI misread put right (the Italian
"cratere"), and the Portuguese turned into Brazilian Portuguese where the AI wrote it as in Portugal.

## Two modes

- **Without computer** (the default): the app's own page, the AI through the relay
  (subscription), the cards into AnkiDroid.
- **On my computer** (free, for the Anki add-on's users): in the settings, "📍 Where
  does Notosaurus work?" → "💻 On my computer": scan the QR code of *Anki → Tools → Notosaurus → Open on the phone*
  (Google's code scanner: no camera permission; Google Play services download it at
  first use), or type the address. Checked (the computer's `/api/lang`), kept, and
  the app shows the computer's page instead of its own: lessons, AI and cards stay
  on the computer. The computer not answering: `unreachable.html`. Back to the phone:
  that page, or the icon's shortcuts. Each mode keeps its own lessons.

The settings point to it where it matters: the subscription section, without a
licence, says the app is free with the add-on. In the computer's mode the settings
show only that choice (with the computer's name, from its `/api/config`), the
language and "About": the AI's instructions and the rest are the computer's own.

## Build and try

Android SDK with platform 37 (`sdkmanager "platforms;android-37.0"`), JDK 17+.

The app's version is Notosaurus's, the root `pyproject.toml`'s (the only place to
change it): `versionName` "1.3.0", `versionCode` (major × 10000 + minor × 100 + patch)
× 10000 + the build (`-Pnotosaurus.build=N`, 0 without it; Draft release passes its run's
number), always growing and new for each upload as Google Play wants, and the version
the relay is told.

The Google Play listing's graphics are in `play/`: `icon-512.png`, the 512 px icon
Play Console asks for (a 32-bit PNG), made from the icon drawn large (`assets/notosaurus-icon-1024.jpg`) by
`tools/make_icons.py`.
`feature-en-1024x500.png` and `feature-fr-1024x500.png` are the listing's feature graphic
(English, the default listing; French, its fr-FR translation): the logo, "Snap a lesson.
Get flashcards.", and who it is for in plain words, "Your child's revision, ready in
AnkiDroid." (the target audience declared is 18 and over). `screenshots/en/` and
`screenshots/fr/`: the phone screenshots, 1080 × 1920 (9:16), of the app itself on an emulator
of its own, with the documentation's demo lessons (`tools/docs_screenshots.py`) and, made with
the real AI, a geography lesson (a map) and a physics one (forces in colour), exported from the
computer and imported by adb, the screen set to 1080 × 1920 at 420 dpi (411 dp wide), the
status bar in demo mode (9:30): a lesson's page and its prompt, its cards, a diagram's card open,
a map's card, a figure in colour, « My lessons ».
`screenshots-tablet/en/` and `screenshots-tablet/fr/`: the same screens for the 7- and 10-inch
tablets, 1440 × 2560 (9:16, within both sizes' limits), the screen set to 320 dpi (720 dp wide).
`listing/<locale>/`: the listing's texts in the app's six languages (`en-US` the default
listing, `fr-FR`, `de-DE`, `es-ES`, `it-IT`, `pt-BR` its translations), as Play Console takes
them and in fastlane's layout: `title.txt` (30 characters at most), `short_description.txt` (80),
`full_description.txt` (4,000), pasted into Grow users → Store presence → Store listings →
the default listing (its translations under "Manage translations"); `tests/test_play_listing.py`
checks the limits. The title names the app and what it makes, never Anki (another's
trademark); the descriptions name Anki and AnkiDroid as what the cards go to. A translation
without its own screenshots or feature graphic shows the default listing's.

```sh
./gradlew testDebugUnitTest   # the tests (JVM: no phone needed)
./gradlew assembleDebug       # app/build/outputs/apk/debug/app-debug.apk
```

The tests call LocalServer's routes as the page does, with a fake relay
(MockWebServer) and a fake AnkiDroid (`LocalServerTest`), and check the relay's
client (`RelayTest`) and the lessons' storage (`LessonsTest`). They run on every pull
request that touches `android/` or `static/`.

### Tests on a device

What only a device shows (`app/src/androidTest`): `AnkiDroidTest` (AnkiDroid's real
API: note type, decks and sub-decks, duplicates, a test's tags, sounds and pictures), `AppTest` (the activity, its
WebView and the page, a lesson made with a fake relay and sent to AnkiDroid),
`ModesTest` (a fake computer's page, the page when it stops answering, back to the
phone), `PermissionTest` (below). With an emulator (or a phone) connected and AnkiDroid installed (the
`dev-AnkiDroid-<version>-play-universal.apk` of its releases; never opened is fine):

```sh
./gradlew connectedDebugAndroidTest
./gradlew connectedDebugAndroidTest -Pnotosaurus.freshInstall
```

The first runs every test but `PermissionTest` (AnkiDroid's permission refused, asked again,
refused for good, granted: Android's own dialog), which needs the app never granted it: the
second runs it (and any test marked `@FreshInstall`) on its own, Gradle installing the app
again; revoking the permission instead would kill the tests' process.

```sh
./gradlew connectedMinifiedAndroidTest -Pnotosaurus.minified
```

runs them on the release's code as R8 makes it (shrunk and obfuscated, `proguard-rules.pro`;
the build type `minified`, signed with the debug key): what R8 removes or renames by mistake
only shows when the code runs. The tests' APK is minified too (`proguard-test-rules.pro`), and
shares its libraries with the app's: those, and the app's own code the tests reach into, are kept
in that build only (`proguard-minified-rules.pro`), so what it checks is R8 on the other
libraries (Ktor, Play Billing and Integrity, the QR code and document scanners). The release itself is all
minified (its mapping goes in the bundle, for Google Play's crash traces): the app's own code
minified is checked by hand, the build `minified` without that file of rules installed and used.

⚠️ Gradle installs the app for the tests and **uninstalls it afterwards**: its lessons
and settings on that device are gone. Use an emulator, not your own phone.

On GitHub: on every pull request changing `android/` or `static/` (an emulator, AnkiDroid
2.25.0, a few minutes), the minified run beside it, on an emulator of its own, only when
`android/` changes (R8 shrinks the app's code and libraries, not the page); on Mondays and on
demand (Actions → "Android on a device" → Run workflow), both, with AnkiDroid's latest release,
2.25.0, 2.24.1 and 2.23.3, side by side. Without AnkiDroid the tests are skipped.

### The lessons in a file, from adb

The app exports and imports the lessons from adb, as the settings' buttons do, in the app's
own folder adb reads (no document picker), on any build, Google Play's included: a phone's
lessons backed up or put back from the computer, a test phone's saved before Gradle's tests
uninstall the app, a computer's export tried. `AdbTransferReceiver`, which only the shell
can send to (the `DUMP` permission; adb itself needs USB debugging on and the computer
allowed); `-n` is needed (no implicit broadcast reaches it):

```sh
adb shell am broadcast -a app.notosaurus.adb.EXPORT -n app.notosaurus/.AdbTransferReceiver
adb pull /sdcard/Android/data/app.notosaurus/files/transfer/notosaurus-<date>.zip

adb push export.zip /sdcard/Android/data/app.notosaurus/files/transfer/
adb shell am broadcast -a app.notosaurus.adb.IMPORT -n app.notosaurus/.AdbTransferReceiver --es file export.zip
```

The broadcast's result says what was done (the file written; what was added, replaced, kept).

Without a computer, the app needs a relay implementing the `/v1` API. Notosaurus's own
isn't public; run on the computer for development (demo AI, a test licence), reachable
from the phone on the same Wi-Fi:

```sh
RELAY_STORE=memory RELAY_LLM=fake RELAY_DEV_KEY=nts_dev .venv/bin/uvicorn --factory relay.main:create_app --host 0.0.0.0 --port 8080
```

A fresh install calls, by its build (`app/build.gradle.kts`, `DEFAULT_RELAY`): a debug
build, Notosaurus's **test** relay (its own licences, Gemini through Vertex AI); a
release, the real one. To use the relay on the computer, set its address in the app's
settings ("Advanced"): `http://10.0.2.2:8080` from the emulator, the computer's
address on the Wi-Fi from a phone, with the key `nts_dev`.

A release for Google Play (`./gradlew bundleRelease`, `app/build/outputs/bundle/release/app-release.aab`)
is signed with the **upload key**, read from `~/.config/notosaurus/keystore.properties`
(or the file `NOTOSAURUS_KEYSTORE_PROPERTIES` names: `storeFile`, `storePassword`, `keyAlias`,
`keyPassword`), never in git; without it, the release is built unsigned. Google Play signs
the app itself with its own key (Play App Signing): a lost upload key is reset by Play's
support.

`./gradlew bundleStaging -Pnotosaurus.build=N` makes the same release calling the **test**
relay: put in Google Play's Internal testing, it tests the purchases (Google Play takes
them only from an app it signed) before the real relay has them.

## What we learnt

- **AnkiDroid's API** (`com.github.ankidroid:Anki-Android:api-v1.1.0`, JitPack; the
  only published version) does what the app needs: custom note types with their CSS,
  decks and sub-decks (`::`), notes in bulk with tags, duplicates by first field,
  updating fields, media (`addMediaFromUri`).
- The user grants **one permission** (AnkiDroid's own dialog: "access existing
  notes, cards, note types and decks, as well as create new ones"). AnkiDroid must
  have been opened once (its collection created).
- `<queries>` for `com.ichi2.anki` is needed (Android 11+).

## Still to do

- A "my own key" mode (the AI with the parent's own key, no subscription).
- **Android 17's local network permission**: targeting SDK 37, `ACCESS_LOCAL_NETWORK`
  (group "Nearby devices") will be needed for "With my computer" (LAN; WebView traffic
  too). Ask for it when a computer is connected, after a sentence of ours; check that
  LocalServer (127.0.0.1) doesn't need it.
