import org.gradle.api.file.FileSystemOperations
import java.util.Properties
import javax.inject.Inject

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.licensee)
}

/** The Notosaurus web page (the repository's static/), shipped in the app's
 * assets under web/: the app shows the same page as the computer. With it, the figures'
 * credits (core's figure_credits.json, as web/figure-credits.json): the licences page's
 * when the relay can't say (Credits). */
abstract class CopyWebPage : DefaultTask() {
    @get:InputDirectory abstract val source: DirectoryProperty
    @get:InputFile abstract val credits: RegularFileProperty
    @get:OutputDirectory abstract val outputDir: DirectoryProperty
    @get:Inject abstract val files: FileSystemOperations

    @TaskAction
    fun copy() {
        files.sync {
            from(source)
            from(credits) { rename { "figure-credits.json" } }
            into(outputDir.dir("web"))
        }
    }
}

// Notosaurus's version, the same everywhere: the root pyproject.toml's (the only place
// to change it), e.g. 1.1.0 → versionName "1.1.0", versionCode 101000000 + the build
// (Google Play's number, which must grow, and differ for each upload: (major × 10000 +
// minor × 100 + patch) × 10000 + -Pnotosaurus.build, 0 without it; Draft release
// passes its run's number)
val notosaurusVersion: String = Regex("""(?m)^version\s*=\s*"([^"]+)"""")
    // read through Gradle, so that a change is always seen (configuration cache included)
    .find(providers.fileContents(rootProject.layout.projectDirectory.file("../pyproject.toml")).asText.get())!!
    .groupValues[1]
val notosaurusVersionCode: Int = Regex("""^(\d+)\.(\d+)\.(\d+)""").find(notosaurusVersion)!!.destructured
    .let { (major, minor, patch) -> major.toInt() * 10000 + minor.toInt() * 100 + patch.toInt() }
    .let { it * 10000 + providers.gradleProperty("notosaurus.build").orElse("0").get().toInt() }

// The same revision's: android/app → ../../static (another with -Pnotosaurus.web=<path>)
// The upload key Google Play takes a release with (Play App Signing then signs it with the
// app's own key): never in git, on the computer making the release only. Without it (CI),
// the release is built unsigned.
val uploadKey: Properties? = providers.environmentVariable("NOTOSAURUS_KEYSTORE_PROPERTIES")
    .orElse(System.getProperty("user.home") + "/.config/notosaurus/keystore.properties")
    .map { file(it) }.get().takeIf { it.isFile }
    ?.let { found -> Properties().apply { found.inputStream().use(::load) } }

val webPage = providers.gradleProperty("notosaurus.web").orElse("../../static")
val figureCredits = rootProject.layout.projectDirectory.file("../core/notosaurus_core/figure_credits.json")
val copyWebPage = tasks.register<CopyWebPage>("copyWebPage") {
    source.set(layout.projectDirectory.dir(webPage))
    credits.set(figureCredits)
}

android {
    namespace = "app.notosaurus"
    compileSdk = 37

    defaultConfig {
        applicationId = "app.notosaurus"
        minSdk = 28 // ImageDecoder: photos upright and resized in one step
        targetSdk = 36
        versionCode = notosaurusVersionCode
        versionName = notosaurusVersion
        // On a device (androidTest): AnkiDroid's real API, the whole app (see README, "Tests on a device")
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        // The tests needing the app freshly installed (FreshInstall: PermissionTest) in a run of
        // their own, -Pnotosaurus.freshInstall; the others without it
        val freshInstall = providers.gradleProperty("notosaurus.freshInstall").isPresent
        testInstrumentationRunnerArguments[if (freshInstall) "annotation" else "notAnnotation"] = "app.notosaurus.FreshInstall"
    }
    testOptions {
        unitTests.all {
            // The page's files for LocalServer's tests (the same as in the app's assets)
            it.systemProperty("notosaurus.web", layout.projectDirectory.dir(webPage).get().asFile.absolutePath)
            // The cases the computer's code, the page's and the app's must agree on (SharedCasesTest)
            it.systemProperty("notosaurus.cases", rootProject.layout.projectDirectory.file("../core/shared-cases.json").asFile.absolutePath)
            // The figures' credits shipped with the page (web/figure-credits.json, as copyWebPage)
            it.systemProperty("notosaurus.credits", figureCredits.asFile.absolutePath)
            // Both read by the tests, so their inputs: changed, the tests run again (never
            // taken from the build cache as they were)
            it.inputs.dir(layout.projectDirectory.dir(webPage)).withPathSensitivity(PathSensitivity.RELATIVE).withPropertyName("webPage")
            it.inputs.file(rootProject.layout.projectDirectory.file("../core/shared-cases.json")).withPathSensitivity(PathSensitivity.NONE)
                .withPropertyName("sharedCases")
            it.inputs.file(figureCredits).withPathSensitivity(PathSensitivity.NONE).withPropertyName("figureCredits")
        }
    }
    packaging {
        resources.excludes += setOf("META-INF/INDEX.LIST", "META-INF/io.netty.versions.properties")
    }
    buildFeatures { buildConfig = true } // BuildConfig.VERSION_NAME, for the relay
    lint {
        // AnkiDroid's own rule (its API brings its lint checks): its code takes the time from
        // its collection, ours has none
        disable += "DirectSystemCurrentTimeMillisUsage"
    }
    // The relay a fresh install calls (changed in the settings, "Advanced"): the test
    // instance while developing (its own licences, notosaurus-cloud's README), the real
    // one in a release, so that no release ever calls the test instance. A debug build
    // switches between the two in one tap (the settings' licence); a release can't.
    val realRelay = "\"https://notosaurus-relay-773198805942.europe-west1.run.app\""
    val testRelay = "\"https://notosaurus-relay-dev-773198805942.europe-west1.run.app\""
    signingConfigs {
        if (uploadKey != null) {
            create("upload") {
                storeFile = file(uploadKey.getProperty("storeFile"))
                storePassword = uploadKey.getProperty("storePassword")
                keyAlias = uploadKey.getProperty("keyAlias")
                keyPassword = uploadKey.getProperty("keyPassword")
            }
        }
    }
    buildTypes {
        debug {
            // The unit tests' coverage (JaCoCo): createDebugUnitTestCoverageReport
            enableUnitTestCoverage = true
            buildConfigField("String", "DEFAULT_RELAY", testRelay)
            buildConfigField("String", "REAL_RELAY", realRelay)
            buildConfigField("String", "TEST_RELAY", testRelay)
        }
        release {
            signingConfig = signingConfigs.findByName("upload")
            // R8: the code shrunk and obfuscated, the resources unused removed (Google Play
            // wants the DEX optimised); its mapping goes in the bundle, for the crashes' traces
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            buildConfigField("String", "DEFAULT_RELAY", realRelay)
            buildConfigField("String", "REAL_RELAY", realRelay)
            buildConfigField("String", "TEST_RELAY", "\"\"")
        }
        // A release (signed with the upload key, not debuggable: what Google Play takes on its
        // tracks) calling the test relay: Google Play's purchases tested there, in Internal
        // testing, before the real relay has them (./gradlew bundleStaging -Pnotosaurus.build=N)
        create("staging") {
            initWith(getByName("release"))
            matchingFallbacks += "release"
            buildConfigField("String", "DEFAULT_RELAY", testRelay)
            buildConfigField("String", "TEST_RELAY", testRelay)
        }
        // The release's code as R8 makes it, signed with the debug key so that the device tests
        // can install it: -Pnotosaurus.minified runs them on it (what R8 removes or renames by
        // mistake only shows when the code runs)
        create("minified") {
            initWith(getByName("release"))
            signingConfig = signingConfigs.getByName("debug")
            proguardFile("proguard-minified-rules.pro")
            testProguardFiles("proguard-test-rules.pro")
            matchingFallbacks += "release"
            buildConfigField("String", "DEFAULT_RELAY", testRelay)
            buildConfigField("String", "TEST_RELAY", testRelay)
        }
    }
    if (providers.gradleProperty("notosaurus.minified").isPresent) testBuildType = "minified"
    // The device tests read the cases the computer, the page and the app must agree on
    // (core/shared-cases.json, RegexOnDeviceTest): in the test APK only
    sourceSets.getByName("androidTest").assets.directories += rootProject.layout.projectDirectory.dir("../core").asFile.path
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

androidComponents {
    onVariants { variant ->
        variant.sources.assets?.addGeneratedSourceDirectory(copyWebPage, CopyWebPage::outputDir)
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    // Not used directly: the version the ActivityResult APIs need (an older one comes with the libraries)
    implementation(libs.androidx.fragment)
    implementation(libs.androidx.activity)
    implementation(libs.androidx.webkit) // the page's download names kept from its start (PageDownloads)
    implementation(libs.okhttp)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.ankidroid.api)
    implementation(libs.ktor.server.core)
    implementation(libs.ktor.server.cio)
    implementation(libs.code.scanner)
    implementation(libs.document.scanner) // the camera's pages scanned (Scanner)
    implementation(libs.play.billing) // the subscription (Google Play Billing)
    implementation(libs.play.integrity) // the free trial: the app from Google Play on a real phone
    implementation(libs.play.review) // the review asked for in the app (Reviews)
    implementation(libs.kotlinx.coroutines.play.services)
    testImplementation(libs.junit)
    testImplementation(libs.ktor.server.test.host)
    testImplementation(libs.mockwebserver)
    testImplementation(libs.sqlite.jdbc)
    androidTestImplementation(libs.androidx.test.runner)
    androidTestImplementation(libs.androidx.test.rules)
    androidTestImplementation(libs.androidx.test.core)
    androidTestImplementation(libs.androidx.test.junit)
    androidTestImplementation(libs.androidx.test.uiautomator) // Android's own dialogs (a permission's)
    androidTestImplementation(libs.androidx.test.espresso.intents) // the photo picker answered (AppTest)
    androidTestImplementation(libs.mockwebserver)
}

// The libraries' licences: only those allowed here (a new one fails the build until it is
// read and added), their list shipped with the page (web/licences-android.json, "About")
licensee {
    allow("Apache-2.0")
    allow("MIT")
    allowUrl("https://opensource.org/license/mit") { because("MIT (slf4j)") }
    allowUrl("https://api.github.com/licenses/gpl-3.0") {
        because("AnkiDroid's API: GPL-3.0, which Notosaurus's AGPL-3.0 may be combined with (AGPL §13)")
    }
    allowUrl("https://developer.android.com/studio/terms.html") {
        because("Google Play services and Play Billing: not open source, theirs to ship in an app")
    }
    allowUrl("https://developer.android.com/google/play/integrity/overview#tos") {
        because("Play Integrity (the free trial): not open source, its terms let an app ship it")
    }
    allowUrl("https://developer.android.com/guide/playcore/license") {
        because("Play Core's common part, which Play Integrity brings: Google's terms, as Play Integrity's")
    }
    allowUrl("https://developers.google.com/ml-kit/terms") {
        because("ML Kit (the QR code scanner, the document scanner): not open source, its terms let an app ship it")
    }
    bundleAndroidAsset.set(true)
    androidAssetReportPath.set("web/licences-android.json")
}
