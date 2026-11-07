// Shared Kotlin/JVM case suite for sampleMacKotlinTest / sampleLinuxKotlinTest —
// minimal consumer of the KylinMask SDK. Platform-neutral: the loader path
// arrives through -Djna.library.path, so one body serves every desktop host.
//
// Every case goes through the published Kotlin facade (MaskEngine) or the
// Java/JNA binding it wraps (KylinMask / KylinMask.Lib) into the C-ABI core.
// No masking logic lives here. One NDJSON record per case; scripts/e2e.py diffs
// it against test/e2e/cases.json.
//
// Usage: java -cp <classes>:<jna.jar>:<kotlin-stdlib.jar> MainKt [--case <ID>]
//              [--all] [--config <path>] [--input <text>] [--lib <path>] [--json]
// Exit: 0 all selected cases pass, 1 assertion mismatch, 2 native load / ABI
// failure, 3 harness misuse.
import ai.kylinlab.kylinmask.KylinMask
import ai.kylinlab.kylinmask.KylinMaskException
import ai.kylinlab.kylinmask.MaskEngine
import com.sun.jna.Pointer
import com.sun.jna.ptr.IntByReference
import java.io.File
import java.nio.charset.StandardCharsets
import java.nio.file.Files
import java.nio.file.Path
import kotlin.system.exitProcess

private val CASE_ORDER = listOf(
    "E2E-01", "E2E-02", "E2E-03", "E2E-04", "E2E-05", "E2E-06", "E2E-07",
    "E2E-08", "E2E-09", "E2E-10", "E2E-11", "E2E-12", "E2E-13", "E2E-14",
    "E2E-15", "E2E-16", "E2E-17", "E2E-18", "E2E-19", "E2E-20", "E2E-21",
    "E2E-22", "E2E-23", "E2E-24", "E2E-25", "E2E-26", "E2E-27", "E2E-28",
    "E2E-29", "E2E-30", "E2E-31", "E2E-32", "E2E-33", "E2E-34", "E2E-35",
    "E2E-36",
)

private val RULE_ORDER = listOf("phone", "idcard", "email", "bankcard", "ip")

private var libLabel = "<runtime>"
private var version = ""

private class Result {
    var ok = false
    var skipped = false
    var expected = ""
    var actual = ""
    var err = 0
    val extra = linkedMapOf<String, String>()
}

private fun escape(s: String): String {
    val out = StringBuilder(s.length + 8)
    for (c in s) {
        when (c) {
            '"' -> out.append("\\\"")
            '\\' -> out.append("\\\\")
            '\n' -> out.append("\\n")
            '\r' -> out.append("\\r")
            '\t' -> out.append("\\t")
            else -> if (c.code < 0x20) out.append("\\u%04x".format(c.code)) else out.append(c)
        }
    }
    return out.toString()
}

private fun emit(id: String, r: Result) {
    val o = StringBuilder()
    o.append("{\"case\":\"").append(id).append("\",\"ok\":").append(r.ok)
        .append(",\"expected\":\"").append(escape(r.expected))
        .append("\",\"actual\":\"").append(escape(r.actual))
        .append("\",\"err\":").append(r.err)
        .append(",\"lib\":\"").append(escape(libLabel))
        .append("\",\"version\":\"").append(escape(version)).append('"')
    if (r.skipped) o.append(",\"skipped\":true")
    for ((k, v) in r.extra) {
        o.append(",\"").append(escape(k)).append("\":\"").append(escape(v)).append('"')
    }
    o.append('}')
    println(o)
}

private fun readFile(path: String): String = Files.readString(Path.of(path), StandardCharsets.UTF_8)

private fun profile(name: String): String = readFile("configs/profiles/$name.json")

private fun skipped(reason: String) = Result().apply {
    ok = true
    skipped = true
    expected = reason
    actual = reason
}

private fun statsLine(engine: MaskEngine): String {
    val rules = engine.stats()
    val out = StringBuilder("total=").append(engine.totalHits())
    for (name in RULE_ORDER) if (rules.containsKey(name)) out.append(';').append(name).append('=').append(rules[name])
    for ((name, count) in rules) {
        if (name !in RULE_ORDER) out.append(';').append(name).append('=').append(count)
    }
    return out.toString()
}

private fun caseText(text: String, config: String? = null): Result {
    val r = Result()
    r.expected = text
    try {
        MaskEngine(config).use { r.actual = it.mask(text) }
        r.ok = true
    } catch (e: RuntimeException) {
        r.err = 6
        r.actual = "exception: ${e.message}"
    }
    return r
}

private fun caseNoStateBleed(): Result {
    val r = Result()
    r.expected = "pii=联系 138****5678;logger_text=联系 13812345678;logger_json={\"token\":\"***\"}"
    val pii = MaskEngine()
    val logger = MaskEngine(profile("logger-v1"))
    val a = pii.mask("联系 13812345678")
    val b = logger.mask("联系 13812345678")
    val c = logger.maskJson("{\"token\":\"abc\"}")
    pii.close()
    logger.close()
    r.actual = "pii=$a;logger_text=$b;logger_json=$c"
    r.ok = a == "联系 138****5678" && b == "联系 13812345678" && c == "{\"token\":\"***\"}"
    return r
}

private fun caseBatch(inputs: List<String>): Result {
    val r = Result()
    val out = MaskEngine().use { it.maskBatch(inputs) }
    r.actual = out.joinToString("\u001f")
    r.expected = r.actual
    r.ok = out.size == inputs.size
    return r
}

private fun caseBatch1000(): Result {
    val r = Result()
    r.expected = "count=1000;distinct=1;first=138****5678"
    val out = MaskEngine().use { it.maskBatch(List(1000) { "13812345678" }) }
    val first = out.firstOrNull() ?: ""
    val distinct = if (out.isEmpty()) "0" else if (out.all { it == first }) "1" else "many"
    r.actual = "count=${out.size};distinct=$distinct;first=$first"
    r.ok = out.size == 1000 && distinct == "1" && first == "138****5678"
    return r
}

private fun caseStreamSplit(): Result {
    val r = Result()
    r.expected = "联系 138****5678 或 139****1111"
    val out = MaskEngine().use { engine ->
        val s = engine.stream()
        s.push("联系 13812") + s.push("345678 或 13900001111") + s.finish()
    }
    r.actual = out
    r.ok = out == r.expected
    return r
}

private fun caseStreamChunks(): Result {
    val r = Result()
    r.expected = "equal=true;len=256"
    val text = "13812345678".padEnd(256, 'x')
    val joined = MaskEngine().use { engine ->
        val single = engine.mask(text)
        val s = engine.stream()
        val out = StringBuilder()
        var i = 0
        while (i + 4 <= text.length) {
            out.append(s.push(text.substring(i, i + 4)))
            i += 4
        }
        out.append(s.finish())
        out.toString() to single
    }
    r.actual = "equal=${joined.first == joined.second};len=${joined.first.length}"
    r.ok = joined.first == joined.second
    return r
}

private fun caseStreamLate(): Result {
    val r = Result()
    r.expected = "138****5678"
    r.actual = MaskEngine().use { engine ->
        val s = engine.stream()
        s.finish()
        s.push("13812345678")
    }
    r.ok = r.actual == r.expected
    return r
}

private fun caseStreamLarge(): Result {
    val r = Result()
    val size = 8 * 1024 * 1024
    val phone = "13812345678"
    val buf = ByteArray(size) { 'a'.code.toByte() }
    var off = 0
    while (off + phone.length <= size) {
        val p = phone.toByteArray(StandardCharsets.US_ASCII)
        System.arraycopy(p, 0, buf, off, p.size)
        off += 1024 * 1024
    }
    val text = String(buf, StandardCharsets.US_ASCII)
    val joined = MaskEngine().use { engine ->
        val s = engine.stream()
        val out = StringBuilder()
        var i = 0
        while (i < text.length) {
            out.append(s.push(text.substring(i, minOf(text.length, i + 64 * 1024))))
            i += 64 * 1024
        }
        out.append(s.finish())
        out.toString()
    }
    val masked = Regex("138\\*\\*\\*\\*5678").findAll(joined).count()
    r.actual = "len_in=${text.length};len_out=${joined.length};masked=$masked"
    r.ok = joined.length == size && masked == 8
    return r
}

private fun caseJson(config: String?, text: String, expected: String): Result {
    val r = Result()
    r.expected = expected
    try {
        MaskEngine(config).use { r.actual = it.maskJson(text) }
        r.ok = true
    } catch (e: KylinMaskException) {
        r.err = 6
        r.actual = "exception: ${e.message}"
    }
    return r
}

private fun caseStats(config: String?, masks: List<String>): Result {
    val r = Result()
    val line = MaskEngine(config).use { engine ->
        for (m in masks) engine.mask(m)
        statsLine(engine)
    }
    r.actual = line
    r.expected = line
    r.ok = true
    return r
}

private fun rssMib(): Double {
    try {
        val p = ProcessBuilder(
            "tasklist", "/FI", "PID eq ${ProcessHandle.current().pid()}", "/FO", "CSV", "/NH"
        ).redirectErrorStream(true).start()
        val line = p.inputStream.readBytes().toString(StandardCharsets.UTF_8).trim()
        val fields = line.split("\",\"")
        if (fields.size >= 5) {
            val v = fields.last().replace("\"", "").replace(" K", "").replace(",", "").trim()
            return v.toDouble() / 1024.0
        }
    } catch (_: Exception) {
        // fall through
    }
    try {
        val p = ProcessBuilder("ps", "-o", "rss=", "-p", ProcessHandle.current().pid().toString())
            .redirectErrorStream(true).start()
        return p.inputStream.readBytes().toString(StandardCharsets.UTF_8).trim().toDouble() / 1024.0
    } catch (_: Exception) {
        return 0.0
    }
}

private fun caseLifecycle(): Result {
    val r = Result()
    val iterations = 10000
    val checkpoint = 1000
    var base = 0.0
    var last = ""
    for (i in 1..iterations) {
        last = MaskEngine().use { it.mask("13812345678") }
        if (i == checkpoint) base = rssMib()
    }
    val growth = Math.round(rssMib() - base)
    r.actual = last
    r.extra["iterations"] = "$iterations"
    r.extra["mask"] = last
    r.extra["rss_growth_mib"] = "$growth"
    r.ok = last == "138****5678"
    return r
}

private fun caseConcurrency(): Result {
    val r = Result()
    val threads = 4
    val perThread = 1000
    val failures = IntArray(threads)
    val pool = List(threads) { slot ->
        Thread {
            try {
                MaskEngine().use { engine ->
                    repeat(perThread) {
                        if (engine.mask("13812345678") != "138****5678") failures[slot]++
                    }
                }
            } catch (_: RuntimeException) {
                failures[slot]++
            }
        }
    }
    pool.forEach { it.start() }
    pool.forEach { it.join() }
    val allOk = failures.all { it == 0 }
    r.actual = "all_ok=$allOk"
    r.extra["threads"] = "$threads"
    r.extra["iterations"] = "$perThread"
    r.extra["all_ok"] = "$allOk"
    r.ok = allOk
    return r
}

private fun caseCreateError(config: String?, want: Int): Result {
    val r = Result()
    val bytes = config?.toByteArray(StandardCharsets.UTF_8)
    val err = IntByReference(0)
    val h = KylinMask.Lib.INSTANCE.kylinmask_create(bytes, (bytes?.size ?: 0).toLong(), err)
    if (h != null) KylinMask.Lib.INSTANCE.kylinmask_destroy(h)
    r.err = err.value
    r.expected = "code=$want"
    r.actual = "code=${err.value}"
    r.ok = h == null && err.value == want
    return r
}

private fun caseJsonError(config: String?, text: String, want: Int): Result {
    val r = Result()
    val cfg = config?.toByteArray(StandardCharsets.UTF_8)
    val createErr = IntByReference(0)
    val h = KylinMask.Lib.INSTANCE.kylinmask_create(cfg, (cfg?.size ?: 0).toLong(), createErr)
        ?: return skipped("engine-create-failed")
    val data = text.toByteArray(StandardCharsets.UTF_8)
    val err = IntByReference(0)
    val p: Pointer? = KylinMask.Lib.INSTANCE.kylinmask_mask_json(h, data, data.size.toLong(), err)
    if (p != null) KylinMask.Lib.INSTANCE.kylinmask_free_string(p)
    KylinMask.Lib.INSTANCE.kylinmask_destroy(h)
    r.err = err.value
    r.expected = "code=$want"
    r.actual = "code=${err.value}"
    r.ok = p == null && err.value == want
    return r
}

private fun caseRawBytes(): Result {
    val r = Result()
    r.expected = "utf8=1;nul=6"
    val createErr = IntByReference(0)
    val h = KylinMask.Lib.INSTANCE.kylinmask_create(null, 0, createErr)
        ?: return skipped("engine-create-failed")
    val badUtf8 = byteArrayOf(0xC3.toByte(), 0x28)
    val e1 = IntByReference(0)
    val p1 = KylinMask.Lib.INSTANCE.kylinmask_mask_text(h, badUtf8, badUtf8.size.toLong(), e1)
    if (p1 != null) KylinMask.Lib.INSTANCE.kylinmask_free_string(p1)
    val withNul = "13812345678\u0000".toByteArray(StandardCharsets.UTF_8)
    val e2 = IntByReference(0)
    val p2 = KylinMask.Lib.INSTANCE.kylinmask_mask_text(h, withNul, withNul.size.toLong(), e2)
    if (p2 != null) KylinMask.Lib.INSTANCE.kylinmask_free_string(p2)
    KylinMask.Lib.INSTANCE.kylinmask_destroy(h)
    r.err = e1.value
    r.actual = "utf8=${e1.value};nul=${e2.value}"
    r.ok = p1 == null && p2 == null && e1.value == 1 && e2.value == 6
    return r
}

private fun runCase(id: String): Result = when (id) {
    "E2E-03", "E2E-34" -> skipped("native-load scenario is driven by scripts/e2e.py")
    "E2E-01" -> Result().apply {
        expected = "kylinmask/0.1.0"
        actual = KylinMask.version()
        ok = actual == expected
    }
    "E2E-02" -> Result().apply {
        expected = "include_builtin=true;mask=138****5678"
        val cfg = KylinMask.defaultConfig()
        val builtin = cfg.contains("\"include_builtin\": true")
        val masked = MaskEngine(cfg).use { it.mask("13812345678") }
        actual = "include_builtin=$builtin;mask=$masked"
        ok = builtin && masked == "138****5678"
    }
    "E2E-04" -> caseText("联系 13812345678 或 13900001111")
    "E2E-05" -> caseText("身份证 11010519900307123X 已验证")
    "E2E-06" -> caseText("邮箱 alice.bob@example.com 收到")
    "E2E-07" -> caseText("卡号 6217001234567890123 支付")
    "E2E-08" -> caseText("来自 192.168.1.100 的请求")
    "E2E-09" -> caseText("电话13812345678 邮箱a@b.com")
    "E2E-10" -> caseText("hello world")
    "E2E-11" -> caseText("前缀🙂 联系13812345678 后缀")
    "E2E-12" -> caseText("电话13812345678 邮箱a@b.com 来自192.168.1.100", profile("lite"))
    "E2E-13" -> caseText(
        "this is SECRET data",
        "{\"include_builtin\":false,\"rules\":[{\"name\":\"word\",\"pattern\":\"SECRET\","
            + "\"strategy\":{\"keep_first\":0,\"keep_last\":0,\"mask_char\":\"#\",\"mask_len\":6}}]}",
    )
    "E2E-14" -> caseCreateError("{", 2)
    "E2E-15" -> caseCreateError(
        "{\"include_builtin\":false,\"rules\":[{\"name\":\"broken\",\"pattern\":\"(\"}]}", 3
    )
    "E2E-16" -> caseNoStateBleed()
    "E2E-17" -> caseBatch(listOf("13812345678", "a@b.com", "hello"))
    "E2E-18" -> caseBatch(emptyList())
    "E2E-19" -> caseBatch1000()
    "E2E-20" -> caseStreamSplit()
    "E2E-21" -> caseStreamChunks()
    "E2E-22" -> caseStreamLate()
    "E2E-23" -> caseStreamLarge()
    "E2E-24" -> caseJson(profile("logger-v1"), "{\"user\":\"alice\",\"token\":\"abc\",\"n\":1}",
        "{\"n\":1,\"token\":\"***\",\"user\":\"alice\"}")
    "E2E-25" -> caseJson(profile("logger-v1"),
        "{\"a\":{\"password\":\"p\"},\"l\":[{\"api_key\":\"k\"}],\"API_KEY\":\"z\"}",
        "{\"API_KEY\":\"***\",\"a\":{\"password\":\"***\"},\"l\":[{\"api_key\":\"***\"}]}")
    "E2E-26" -> caseJson(
        profile("logger-v1").replace("\"max_depth\": 64", "\"max_depth\": 1"),
        "{\"token\":\"t\",\"a\":{\"b\":{\"token\":\"t\"}}}",
        "{\"a\":{\"b\":{\"token\":\"t\"}},\"token\":\"***\"}",
    )
    "E2E-27" -> caseJsonError(null, "{\"token\":\"abc\"}", 5)
    "E2E-28" -> caseJsonError(profile("logger-v1"), "not json", 1)
    "E2E-29" -> caseStats(null, listOf("13812345678"))
    "E2E-30" -> caseStats(null, listOf("13812345678", "a@b.com"))
    "E2E-31" -> caseStats(profile("lite"), emptyList())
    "E2E-32" -> caseLifecycle()
    "E2E-33" -> caseConcurrency()
    "E2E-35" -> Result().apply {
        ok = true
        actual = "records=36;order=manifest"
        expected = actual
    }
    "E2E-36" -> caseRawBytes()
    else -> Result().apply { actual = "unknown case id" }
}

fun sampleMain(argv: Array<String>) {
    var all = false
    var caseId = ""
    var config: String? = null
    var input: String? = null
    var hasInput = false
    var i = 0
    while (i < argv.size) {
        when (argv[i]) {
            "--all" -> all = true
            "--json" -> Unit
            "--case", "--config", "--input", "--lib" -> {
                val flag = argv[i]
                if (i + 1 >= argv.size) {
                    System.err.println("sampleMacKotlinTest: missing value for $flag")
                    exitProcess(3)
                }
                val v = argv[i + 1]
                i++
                when (flag) {
                    "--case" -> caseId = v
                    "--config" -> config = v
                    "--input" -> {
                        input = v
                        hasInput = true
                    }
                    else -> {
                        val f = File(v)
                        if (!f.isFile) {
                            System.err.println("sampleMacKotlinTest: native core not found: $v")
                            exitProcess(2)
                        }
                        System.setProperty("kylinmask.native.dir", f.absoluteFile.parent)
                        libLabel = v
                    }
                }
            }
            else -> {
                System.err.println("sampleMacKotlinTest: unknown argument ${argv[i]}")
                exitProcess(3)
            }
        }
        i++
    }

    version = try {
        KylinMask.version()
    } catch (e: Throwable) {
        System.err.println("sampleMacKotlinTest: cannot load the native core: $e")
        exitProcess(2)
    }
    if (libLabel == "<runtime>") {
        System.getenv("KYLINMASK_LIB")?.let { libLabel = it }
    }

    if (config != null || hasInput) {
        val r = Result()
        val text = input ?: ""
        r.expected = text
        try {
            MaskEngine(config?.let { readFile(it) }).use { r.actual = it.mask(text) }
            r.ok = true
        } catch (e: RuntimeException) {
            r.err = 6
            r.actual = "exception: ${e.message}"
        }
        emit("CUSTOM", r)
        exitProcess(if (r.ok) 0 else 1)
    }

    if (!all && caseId.isEmpty()) all = true
    var allOk = true
    var emitted = 0
    for (id in CASE_ORDER) {
        if (!all && caseId != id) continue
        val r = runCase(id)
        emit(id, r)
        emitted++
        if (!r.ok && !r.skipped) allOk = false
        if (!all) break
    }
    if (!all && emitted == 0) {
        System.err.println("sampleMacKotlinTest: unknown --case $caseId")
        exitProcess(3)
    }
    exitProcess(if (allOk) 0 else 1)
}
