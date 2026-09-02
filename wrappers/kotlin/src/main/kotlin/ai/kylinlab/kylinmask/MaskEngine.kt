package ai.kylinlab.kylinmask

/**
 * KylinMask — Kotlin SDK (thin facade over the Java/JNA binding).
 *
 * Adds Kotlin-idiomatic ergonomics on top of [KylinMask.Engine]: nullable
 * config default, [use] for deterministic cleanup, and direct access to
 * structured (key-based) JSON masking via [MaskEngine.maskJson].
 *
 * Quick start:
 *
 * ```kotlin
 * MaskEngine().use { eng ->
 *     eng.mask("电话 13812345678")   // -> "电话 138****5678"
 * }
 *
 * // Log-sink redaction with the logger-v1 profile
 * val cfg = File("configs/profiles/logger-v1.json").readText()
 * MaskEngine(cfg).use { eng ->
 *     eng.maskJson("""{"user":"alice","token":"abc"}""")
 *     // -> {"token":"***","user":"alice"}
 * }
 * ```
 *
 * Ensure `libkylinmask` is on `java.library.path` (or set
 * `-Djna.library.path=/path/to/libs`). For Android, ship per-ABI `.so` files
 * in `jniLibs/` — see README.md.
 */
class MaskEngine(jsonConfig: String? = null) : AutoCloseable {
    private val engine = KylinMask.Engine(jsonConfig)

    /** Content-based masking of free text (PII rules). */
    fun mask(text: String): String = engine.mask(text)

    /**
     * Structured (key-based) masking of a JSON string. Requires an engine
     * created with a structured config; throws [KylinMaskException] when the
     * engine has no structured config or the input is invalid JSON. Output is
     * byte-identical across all language SDKs for the same input.
     */
    fun maskJson(json: String): String = try {
        engine.maskJson(json)
    } catch (e: RuntimeException) {
        throw KylinMaskException("maskJson unsupported or invalid JSON", e)
    }

    /** Mask a batch of texts in one FFI round-trip. */
    fun maskBatch(texts: List<String>): List<String> = engine.maskBatch(texts)

    /** Create a streaming masker bound to this engine. */
    fun stream(): KylinMask.Stream = engine.stream()

    /** Per-rule hit counts. */
    fun stats(): Map<String, Long> = engine.stats()

    /** Total masked hits so far. */
    fun totalHits(): Long = engine.totalHits()

    /** Deterministically release the native engine (idempotent). */
    override fun close() = engine.destroy()
}

/** Error type for KylinMask Kotlin SDK failures. */
class KylinMaskException(message: String, cause: Throwable? = null) :
    RuntimeException(message, cause)
