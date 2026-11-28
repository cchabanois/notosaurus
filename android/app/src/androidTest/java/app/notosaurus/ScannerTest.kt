package app.notosaurus

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertNotNull
import org.junit.Test
import org.junit.runner.RunWith

/** Google's document scanner (ML Kit) as the app makes it. On the build R8 shrinks as the
 * release (-Pnotosaurus.minified), its client threw: R8 had renamed, merged or emptied what ML
 * Kit finds at run time, a component came back null (NullPointerException in
 * GmsDocumentScanning.getClient), and every 📷 fell back to the camera (1.2.0, 2026-11-28).
 * Made before its module is fetched: no Google Play Store needed, Google Play services only. */
@RunWith(AndroidJUnit4::class)
class ScannerTest {
    @Test
    fun theDocumentScannersClientIsMade() {
        assertNotNull(DocumentScanner.client(Scanner.pageLimit(true, 3)))
    }
}
