package ai.kylinlab.kylinmask.sampleandroid

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Instrumented driver over the same case engine the Compose screen uses.
 * One failing manifest case yields one assertion message prefixed with its id,
 * so scripts/e2e.py can map the XML report back to test/e2e/cases.json.
 */
@RunWith(AndroidJUnit4::class)
class E2ECasesInstrumentedTest {
    private val nightly: Boolean =
        InstrumentationRegistry.getArguments().getString("nightly") == "1"

    @Test
    fun fastProfileCoversEveryFastManifestCase() {
        val assets = InstrumentationRegistry.getInstrumentation().targetContext.assets
        val outcomes = E2ECases(assets).runAll(nightly = false)
        assertEquals(E2ECases.allIds, outcomes.map { it.id })
        outcomes.filterNot { it.skipped }.forEach {
            assertTrue("${it.id} ${it.detail}", it.ok)
        }
    }

    @Test
    fun nightlyProfileWhenRequested() {
        if (!nightly) return
        val assets = InstrumentationRegistry.getInstrumentation().targetContext.assets
        val cases = E2ECases(assets)
        E2ECases.nightlyIds.sorted().forEach { id ->
            val outcome = cases.run(id, nightly = true)
            assertFalse("$id must not be skipped in nightly mode", outcome.skipped)
            assertTrue("${outcome.id} ${outcome.detail}", outcome.ok)
        }
    }
}
