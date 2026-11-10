package ai.kylinlab.kylinmask

import com.google.gson.GsonBuilder
import com.google.gson.ToNumberPolicy
import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

/**
 * KylinMask Kotlin SDK tests.
 *
 * Requires libkylinmask (pass -PkylinmaskLibDir or set KYLINMASK_LIB_DIR).
 *
 * 1. Conformance: every case in test/fixtures/cases.json must produce
 *    byte-identical output (exact String equality) — the cross-language
 *    contract shared by all SDKs.
 * 2. Structured masking: logger-v1 profile masks deny-listed keys.
 * 3. Batch / stream smoke tests.
 */
class MaskEngineTest {

    private fun repoRoot(): File {
        var dir = File(".").absoluteFile
        repeat(4) {
            if (File(dir, "test/fixtures/cases.json").exists()) return dir
            dir = dir.parentFile ?: return@repeat
        }
        error("repo root not found (run from wrappers/kotlin)")
    }

    // Default Gson reads every JSON number as Double, so an integer config
    // field round-trips as `4.0` and the core rejects it (usize). Keep integral
    // values integral so the fixture config survives the round trip.
    private val gson = GsonBuilder()
        .setObjectToNumberStrategy(ToNumberPolicy.LONG_OR_DOUBLE)
        .create()

    private fun fixtures(): List<Map<String, Any>> {
        val json = gson.fromJson(
            File(repoRoot(), "test/fixtures/cases.json").readText(),
            Map::class.java
        ) as Map<*, *>
        @Suppress("UNCHECKED_CAST")
        return json["cases"] as List<Map<String, Any>>
    }

    @Test
    fun versionIsReported() {
        assertTrue(KylinMask.version().startsWith("kylinmask/"), KylinMask.version())
    }

    @Test
    fun fixtureCasesAreByteIdentical() {
        val cases = fixtures()
        assertTrue(cases.isNotEmpty())
        var skipped = 0
        for (c in cases) {
            val name = c["name"].toString()
            val kind = (c["kind"] as String?) ?: "mask"
            val configJson = (c["config"] as Map<*, *>?)?.let { gson.toJson(it) }
            MaskEngine(configJson).use { eng ->
                when (kind) {
                    "mask" -> assertEquals(
                        c["expected"].toString(), eng.mask(c["input"].toString()),
                        "case $name diverged"
                    )
                    "batch" -> {
                        val inputs = c["inputs"] as List<*>
                        val got = eng.maskBatch(inputs.map { it.toString() })
                        @Suppress("UNCHECKED_CAST")
                        val expected = c["expected"] as List<*>
                        assertEquals(expected, got, "case $name diverged")
                    }
                    "stream" -> {
                        val s = eng.stream()
                        var acc = ""
                        for (chunk in c["chunks"] as List<*>) acc += s.push(chunk.toString())
                        acc += s.finish()
                        assertEquals(c["expected"].toString(), acc, "case $name diverged")
                    }
                    "stats" -> {
                        for (text in c["inputs"] as List<*>) eng.mask(text.toString())
                        @Suppress("UNCHECKED_CAST")
                        val expected = c["expected"] as Map<String, Any>
                        val got = eng.stats() // Map<String, Long> rules + totalHits()
                        assertEquals(
                            (expected["total"] as Number).toLong(), eng.totalHits(),
                            "case $name diverged (total)"
                        )
                        @Suppress("UNCHECKED_CAST")
                        val expectedRules = expected["rules"] as Map<String, Number>
                        assertEquals(
                            expectedRules.mapValues { it.value.toLong() }, got,
                            "case $name diverged (rules)"
                        )
                    }
                    "json" -> assertEquals(
                        c["expected"].toString(), eng.maskJson(c["input"].toString()),
                        "case $name diverged"
                    )
                    // The JNI boundary does not expose the C-ABI `err` out-param,
                    // so the numeric-code assertion is not reachable here. The
                    // failure behavior of the same ops is covered by
                    // structuredRejectsInvalidJson and the raw-FFI runners
                    // (python/dart/C++/Go), which assert the exact code.
                    "error" -> {
                        skipped++
                        println("skip $name (error codes not exposed through the JNI boundary)")
                    }
                    else -> error("unknown case kind: $kind")
                }
            }
        }
        if (skipped > 0) println("conformance: $skipped fixture case(s) skipped")
    }

    @Test
    fun masksPhoneAndEmail() {
        MaskEngine().use { eng ->
            assertEquals("联系 138****5678 或 139****1111", eng.mask("联系 13812345678 或 13900001111"))
            assertEquals("邮箱 a****@example.com 收到", eng.mask("邮箱 alice.bob@example.com 收到"))
        }
    }

    @Test
    fun structuredMasksDenyListedKeys() {
        val cfg = File(repoRoot(), "configs/profiles/logger-v1.json").readText()
        MaskEngine(cfg).use { eng ->
            assertEquals("""{"token":"***"}""", eng.maskJson("""{"token":"abc"}"""))
            // Structured mode replaces deny-listed key values only (no content
            // rules) and re-serializes keys in sorted order — the byte-identical
            // contract every SDK shares.
            assertEquals(
                """{"note":"call 13812345678","session":{"token":"***"},"user":"alice"}""",
                eng.maskJson("""{"user":"alice","session":{"token":"t2"},"note":"call 13812345678"}""")
            )
        }
    }

    @Test
    fun structuredRejectsInvalidJson() {
        val cfg = File(repoRoot(), "configs/profiles/logger-v1.json").readText()
        MaskEngine(cfg).use { eng ->
            assertFailsWith<KylinMaskException> { eng.maskJson("{not-json") }
        }
    }

    @Test
    fun batchMatchesSingleCalls() {
        MaskEngine().use { eng ->
            val inputs = listOf("a@b.com", "13812345678", "no secrets here")
            val batch = eng.maskBatch(inputs)
            assertEquals(inputs.size, batch.size)
            inputs.zip(batch).forEach { (input, masked) ->
                assertEquals(eng.mask(input), masked)
            }
        }
    }

    @Test
    fun streamAcrossSplitMatch() {
        MaskEngine().use { eng ->
            val s = eng.stream()
            var acc = s.push("call 13812")
            acc += s.push("345678 end")
            acc += s.finish()
            assertEquals("call 138****5678 end", acc)
        }
    }

    @Test
    fun statsCountHits() {
        MaskEngine().use { eng ->
            eng.mask("13812345678")
            eng.mask("13812345678")
            assertEquals(2L, eng.totalHits())
        }
    }
}
