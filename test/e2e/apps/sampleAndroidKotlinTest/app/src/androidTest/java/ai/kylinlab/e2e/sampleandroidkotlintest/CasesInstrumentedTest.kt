package ai.kylinlab.e2e.sampleandroidkotlintest

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Instrumented runner cell: executes the shared consumer-E2E case set on an
 * arm64 device/emulator against the published Kotlin binding, writes the
 * canonical result payload + environment report to the app's external files
 * dir, and asserts the suite outcome (failures surface as JUnit failures; a
 * native-load failure surfaces as an environment failure via the report).
 *
 * Result collection (harness cell):
 *   adb pull /sdcard/Android/data/ai.kylinlab.e2e.sampleandroidkotlintest/files/.
 */
@RunWith(AndroidJUnit4::class)
class CasesInstrumentedTest {
    @Test
    fun sharedCaseSetPasses() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val casesJson = ctx.assets.open("v1.json").bufferedReader().use { it.readText() }
        val (results, report) = E2eRunner.run(casesJson)

        val dir = ctx.getExternalFilesDir(null) ?: ctx.filesDir
        File(dir, "result.json").writeText(results.toString())
        File(dir, "env-report.json").writeText(report.toString())

        assertTrue(
            "native library not loaded (see env-report.json)",
            report.getBoolean("native_loaded"),
        )
        val outcomes = results.getJSONArray("results")
        assertEquals(6, outcomes.length())
        for (i in 0 until outcomes.length()) {
            val o = outcomes.getJSONObject(i)
            assertTrue("${o.getString("case_id")} failed", o.getBoolean("ok"))
        }
    }
}
