package ai.kylinlab.e2e.sampleandroidkotlintest

import ai.kylinlab.kylinmask.KylinMask
import ai.kylinlab.kylinmask.MaskEngine
import android.content.Context
import com.sun.jna.Pointer
import com.sun.jna.ptr.IntByReference
import java.io.File
import org.json.JSONArray
import org.json.JSONObject

/**
 * Runs the shared consumer-E2E case set (`test/e2e/cases/v1.json`, bundled as
 * an asset — see app/build.gradle.kts `assets.srcDir("../../cases")`) against
 * the published Kotlin binding, and produces the two canonical payloads:
 *
 *  - results payload: {"results":[{"case_id","ok","error_code","value"}...]}
 *  - environment report: product / sdk_version / resolved_version / platform /
 *    language / binding / native_loaded (asserted from a real load call, never
 *    assumed) / device / runner
 *
 * Expected values are the fixed literals of the case file — this runner never
 * recomputes them; it dispatches each case id to the public API and compares.
 *
 * Mobile apps have no library-path override, so there is NO
 * --negative-missing-lib mode: the no-fallback contract is asserted by
 * native_loaded=true in the report instead.
 */
object E2eRunner {
    private const val SDK_VERSION = "v0.1.0-rc4"
    private const val PLATFORM = "android-arm64"
    private const val BATCH_SEPARATOR = "US"

    class Outcome(val id: String, val ok: Boolean, val errorCode: Int, val value: String)

    /** Runs the case set; returns (results payload, environment report). */
    fun run(casesJson: String): Pair<JSONObject, JSONObject> {
        val root = JSONObject(casesJson)
        check(root.optString("batch_separator", BATCH_SEPARATOR) == BATCH_SEPARATOR) {
            "unsupported batch_separator"
        }
        val cases = root.getJSONArray("cases")

        // Native-load assertion from the binding itself, never assumed.
        var nativeLoaded = false
        try {
            MaskEngine().use { eng ->
                eng.mask("13812345678")
                nativeLoaded = true
            }
        } catch (t: Throwable) {
            nativeLoaded = false
        }
        val resolvedVersion = KylinMask.version()

        val outcomes = ArrayList<Outcome>()
        if (nativeLoaded) {
            for (i in 0 until cases.length()) {
                val c = cases.getJSONObject(i)
                // The same shared file carries C01..C06 (default) and C08
                // (negative-missing-lib) — only the default-mode cases run here.
                if (c.optString("mode", "default") != "default") continue
                val id = c.getString("id")
                val expected = c.getJSONObject("expected")
                val expValue = expected.getString("value")
                val expCode = expected.getInt("error_code")
                outcomes.add(
                    when (id) {
                        "C01" -> c01(expValue, expCode)
                        "C02", "C03" -> maskCase(c, id, expValue, expCode)
                        "C04" -> c04(c, expValue, expCode)
                        "C05" -> c05(c, expValue, expCode)
                        "C06" -> c06(c, expValue, expCode)
                        else -> throw IllegalStateException("case $id not implemented by this app")
                    }
                )
            }
        }
        outcomes.sortBy { it.id }

        val results = JSONArray()
        for (o in outcomes) {
            results.put(
                JSONObject()
                    .put("case_id", o.id)
                    .put("error_code", o.errorCode)
                    .put("ok", o.ok)
                    .put("value", o.value)
            )
        }
        val resultsPayload = JSONObject().put("results", results)

        val report = JSONObject()
            .put("product", "kylinmask")
            .put("sdk_version", SDK_VERSION)
            .put("resolved_version", resolvedVersion)
            .put("platform", PLATFORM)
            .put("language", "kotlin")
            .put("binding", "jna (vendor kotlin slot)")
            .put("native_loaded", nativeLoaded)
            .put("device", JSONObject.NULL)
            .put("runner", "instrumented")
        return Pair(resultsPayload, report)
    }

    /** Runs the case set and writes both payloads next to the app's files. */
    fun runAndWrite(ctx: Context): String {
        val casesJson = ctx.assets.open("v1.json").bufferedReader().use { it.readText() }
        val (results, report) = run(casesJson)
        val dir = ctx.getExternalFilesDir(null) ?: ctx.filesDir
        File(dir, "result.json").writeText(results.toString())
        File(dir, "env-report.json").writeText(report.toString())
        val outcomes = results.getJSONArray("results")
        val failed = (0 until outcomes.length()).count { !outcomes.getJSONObject(it).getBoolean("ok") }
        return "${outcomes.length()} case(s): ${outcomes.length() - failed} ok, $failed failed\n" +
            "results: ${File(dir, "result.json")}\n" +
            "report: ${File(dir, "env-report.json")}"
    }

    // ------------------------------------------------------------ case runners

    private fun c01(expValue: String, expCode: Int): Outcome {
        val version = KylinMask.version()
        val err = IntByReference(0)
        val handle = KylinMask.Lib.INSTANCE.kylinmask_create(null, 0L, err)
            ?: return Outcome("C01", ok = false, errorCode = err.value, value = "")
        // Guard: the last-error message is empty after a clean create.
        val lastErr = KylinMask.Lib.INSTANCE.kylinmask_last_error() ?: ""
        KylinMask.Lib.INSTANCE.kylinmask_destroy(handle)
        return Outcome(
            "C01",
            ok = err.value == expCode && lastErr.isEmpty() && version == expValue,
            errorCode = err.value,
            value = version,
        )
    }

    private fun maskCase(c: JSONObject, id: String, expValue: String, expCode: Int): Outcome {
        val input = c.getString("input")
        val out = MaskEngine().use { it.mask(input) }
        return Outcome(id, ok = out == expValue && expCode == 0, errorCode = 0, value = out)
    }

    private fun c04(c: JSONObject, expValue: String, expCode: Int): Outcome {
        val inputs = c.getJSONArray("input")
        val texts = (0 until inputs.length()).map { inputs.getString(it) }
        val joined = MaskEngine().use { it.maskBatch(texts) }.joinToString("\u001F")
        return Outcome("C04", ok = joined == expValue && expCode == 0, errorCode = 0, value = joined)
    }

    private fun c05(c: JSONObject, expValue: String, expCode: Int): Outcome {
        val input = c.getString("input")
        val err = IntByReference(0)
        val handle = KylinMask.Lib.INSTANCE.kylinmask_create(null, 0L, err)
            ?: return Outcome("C05", ok = false, errorCode = err.value, value = "")
        val bytes = input.toByteArray(Charsets.UTF_8)
        val ptr = KylinMask.Lib.INSTANCE.kylinmask_mask_json(handle, bytes, bytes.size.toLong(), err)
        // The last-error message is read right after the failed call.
        val lastErr = KylinMask.Lib.INSTANCE.kylinmask_last_error() ?: ""
        var ok: Boolean
        val value: String
        if (ptr == null) {
            // Guards: documented error code (5), non-empty last error, engine
            // stays usable (one follow-up mask_text must still succeed).
            val followBytes = "13812345678".toByteArray(Charsets.UTF_8)
            val follow =
                KylinMask.Lib.INSTANCE.kylinmask_mask_text(handle, followBytes, followBytes.size.toLong(), null)
            if (follow != null) KylinMask.Lib.INSTANCE.kylinmask_free_string(follow)
            value = err.value.toString()
            ok = err.value == expCode && lastErr.isNotEmpty() && follow != null && value == expValue
        } else {
            // Unexpected success on a default (non-structured) engine — a
            // functional failure (no fallback).
            value = readAndFree(ptr)
            ok = false
        }
        KylinMask.Lib.INSTANCE.kylinmask_destroy(handle)
        return Outcome("C05", ok = ok, errorCode = err.value, value = value)
    }

    private fun c06(c: JSONObject, expValue: String, expCode: Int): Outcome {
        val input = c.getString("input")
        var done = 0
        repeat(100) {
            val out = try {
                MaskEngine().use { eng -> eng.mask(input) }
            } catch (t: Throwable) {
                null
            }
            if (out == null) return Outcome("C06", ok = false, errorCode = 0, value = done.toString())
            done++
        }
        val value = done.toString()
        return Outcome("C06", ok = value == expValue && expCode == 0, errorCode = 0, value = value)
    }

    private fun readAndFree(p: Pointer): String {
        val s = p.getString(0, "UTF-8")
        KylinMask.Lib.INSTANCE.kylinmask_free_string(p)
        return s
    }
}
