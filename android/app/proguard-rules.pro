# R8's rules for the release (build.gradle.kts). The libraries bring their own (OkHttp,
# kotlinx.serialization, coroutines, Play Billing and Integrity); Android's default keeps
# the manifest's components and the WebView's @JavascriptInterface methods (PageDownloads).

# Ktor's debugger detection (IntellijIdeaDebugDetector) reads the JVM's management API,
# which Android doesn't have: never called there
-dontwarn java.lang.management.ManagementFactory
-dontwarn java.lang.management.RuntimeMXBean

# ML Kit's document scanner (Scanner.kt): its components are found at run time, through
# its registry (LazyInstanceMap), by classes R8 renamed, merged or emptied otherwise; one
# came back null and GmsDocumentScanning.getClient threw (NullPointerException in
# zztp.<init>), the app falling back to the camera on every phone (1.2.0, the first
# release R8 shrinks: 2026-11-28). Kept as they ship.
-keep class com.google.mlkit.** { *; }
-keep class com.google.android.gms.internal.mlkit_vision_document_scanner.** { *; }
-keep class com.google.android.gms.internal.mlkit_vision_common.** { *; }
-keep class com.google.android.gms.internal.mlkit_common.** { *; }
