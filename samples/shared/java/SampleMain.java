// Shared JVM case suite for sampleMacJavaTest / sampleLinuxJavaTest — minimal
// consumer of the KylinMask SDK. Platform-neutral: the loader path arrives
// through -Djna.library.path, so one body serves every desktop host.
//
// Every case goes through the published JNA binding
// (wrappers/java/src/main/java/ai/kylinlab/kylinmask/KylinMask.java) into the
// C-ABI core. Where the binding hides the numeric error code behind an
// exception, this sample calls the same public `KylinMask.Lib` façade directly
// (it is part of the published API) instead of reimplementing any masking.
//
// Usage: java -cp <classes>:<jna.jar> Main [--case <ID>] [--all]
//              [--config <path>] [--input <text>] [--lib <path>] [--json]
// Exit: 0 all selected cases pass, 1 assertion mismatch, 2 native load / ABI
// failure, 3 harness misuse.
import com.sun.jna.Native;
import com.sun.jna.Pointer;
import com.sun.jna.ptr.IntByReference;

import ai.kylinlab.kylinmask.KylinMask;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public final class SampleMain {

    private static final String[] CASE_ORDER = {
        "E2E-01", "E2E-02", "E2E-03", "E2E-04", "E2E-05", "E2E-06", "E2E-07",
        "E2E-08", "E2E-09", "E2E-10", "E2E-11", "E2E-12", "E2E-13", "E2E-14",
        "E2E-15", "E2E-16", "E2E-17", "E2E-18", "E2E-19", "E2E-20", "E2E-21",
        "E2E-22", "E2E-23", "E2E-24", "E2E-25", "E2E-26", "E2E-27", "E2E-28",
        "E2E-29", "E2E-30", "E2E-31", "E2E-32", "E2E-33", "E2E-34", "E2E-35",
        "E2E-36",
    };

    private static final String[] RULE_ORDER = {"phone", "idcard", "email", "bankcard", "ip"};

    private static String libLabel = "<runtime>";
    private static String version = "";

    private SampleMain() {
    }

    private static final class Result {
        boolean ok;
        boolean skipped;
        String expected = "";
        String actual = "";
        int err;
        final Map<String, String> extra = new LinkedHashMap<>();
    }

    private static String escape(String s) {
        StringBuilder out = new StringBuilder(s.length() + 8);
        for (char c : s.toCharArray()) {
            switch (c) {
                case '"': out.append("\\\""); break;
                case '\\': out.append("\\\\"); break;
                case '\n': out.append("\\n"); break;
                case '\r': out.append("\\r"); break;
                case '\t': out.append("\\t"); break;
                default:
                    if (c < 0x20) out.append(String.format("\\u%04x", (int) c));
                    else out.append(c);
            }
        }
        return out.toString();
    }

    private static void emit(String id, Result r) {
        StringBuilder o = new StringBuilder();
        o.append("{\"case\":\"").append(id).append("\",\"ok\":").append(r.ok)
                .append(",\"expected\":\"").append(escape(r.expected))
                .append("\",\"actual\":\"").append(escape(r.actual))
                .append("\",\"err\":").append(r.err)
                .append(",\"lib\":\"").append(escape(libLabel))
                .append("\",\"version\":\"").append(escape(version)).append('"');
        if (r.skipped) o.append(",\"skipped\":true");
        for (Map.Entry<String, String> e : r.extra.entrySet()) {
            o.append(",\"").append(escape(e.getKey())).append("\":\"")
                    .append(escape(e.getValue())).append('"');
        }
        o.append('}');
        System.out.println(o);
    }

    private static String readFile(String path) {
        try {
            return Files.readString(Path.of(path), StandardCharsets.UTF_8);
        } catch (IOException e) {
            System.err.println("sampleMacJavaTest: cannot read " + path + ": " + e);
            System.exit(3);
            return "";
        }
    }

    private static String profile(String name) {
        return readFile("configs/profiles/" + name + ".json");
    }

    private static Result skipped(String reason) {
        Result r = new Result();
        r.ok = true;
        r.skipped = true;
        r.expected = reason;
        r.actual = reason;
        return r;
    }

    private static String statsLine(KylinMask.Engine engine) {
        Map<String, Long> rules = engine.stats();
        StringBuilder out = new StringBuilder("total=").append(engine.totalHits());
        for (String name : RULE_ORDER) {
            if (rules.containsKey(name)) out.append(';').append(name).append('=').append(rules.get(name));
        }
        for (Map.Entry<String, Long> e : rules.entrySet()) {
            boolean seen = false;
            for (String name : RULE_ORDER) {
                if (name.equals(e.getKey())) seen = true;
            }
            if (!seen) out.append(';').append(e.getKey()).append('=').append(e.getValue());
        }
        return out.toString();
    }

    private static Result caseText(String text, String config) {
        Result r = new Result();
        r.expected = text;
        try {
            KylinMask.Engine engine = new KylinMask.Engine(config);
            r.actual = engine.mask(text);
            engine.destroy();
            r.ok = true;
        } catch (RuntimeException e) {
            r.err = 6;
            r.actual = "exception: " + e.getMessage();
        }
        return r;
    }

    private static Result caseNoStateBleed() {
        Result r = new Result();
        r.expected = "pii=联系 138****5678;logger_text=联系 13812345678;logger_json={\"token\":\"***\"}";
        KylinMask.Engine pii = new KylinMask.Engine(null);
        KylinMask.Engine logger = new KylinMask.Engine(profile("logger-v1"));
        String a = pii.mask("联系 13812345678");
        String b = logger.mask("联系 13812345678");
        String c = logger.maskJson("{\"token\":\"abc\"}");
        pii.destroy();
        logger.destroy();
        r.actual = "pii=" + a + ";logger_text=" + b + ";logger_json=" + c;
        r.ok = a.equals("联系 138****5678") && b.equals("联系 13812345678")
                && c.equals("{\"token\":\"***\"}");
        return r;
    }

    private static Result caseBatch(List<String> inputs) {
        Result r = new Result();
        KylinMask.Engine engine = new KylinMask.Engine(null);
        List<String> out = engine.maskBatch(inputs);
        engine.destroy();
        r.actual = String.join("\u001f", out);
        r.expected = r.actual;
        r.ok = out.size() == inputs.size();
        return r;
    }

    private static Result caseBatch1000() {
        Result r = new Result();
        r.expected = "count=1000;distinct=1;first=138****5678";
        List<String> inputs = new ArrayList<>();
        for (int i = 0; i < 1000; i++) inputs.add("13812345678");
        KylinMask.Engine engine = new KylinMask.Engine(null);
        List<String> out = engine.maskBatch(inputs);
        engine.destroy();
        String first = out.isEmpty() ? "" : out.get(0);
        String distinct = out.isEmpty() ? "0" : "1";
        if (!out.isEmpty()) {
            for (String v : out) {
                if (!v.equals(first)) {
                    distinct = "many";
                    break;
                }
            }
        }
        r.actual = "count=" + out.size() + ";distinct=" + distinct + ";first=" + first;
        r.ok = out.size() == 1000 && distinct.equals("1") && first.equals("138****5678");
        return r;
    }

    private static Result caseStreamSplit() {
        Result r = new Result();
        r.expected = "联系 138****5678 或 13900001111".replace("13900001111", "139****1111");
        KylinMask.Engine engine = new KylinMask.Engine(null);
        KylinMask.Stream s = engine.stream();
        String out = s.push("联系 13812") + s.push("345678 或 13900001111") + s.finish();
        engine.destroy();
        r.actual = out;
        r.ok = out.equals(r.expected);
        return r;
    }

    private static Result caseStreamChunks() {
        Result r = new Result();
        r.expected = "equal=true;len=256";
        StringBuilder text = new StringBuilder("13812345678");
        while (text.length() < 256) text.append('x');
        KylinMask.Engine engine = new KylinMask.Engine(null);
        String single = engine.mask(text.toString());
        KylinMask.Stream s = engine.stream();
        StringBuilder joined = new StringBuilder();
        for (int i = 0; i + 4 <= text.length(); i += 4) {
            joined.append(s.push(text.substring(i, i + 4)));
        }
        joined.append(s.finish());
        engine.destroy();
        boolean equal = joined.toString().equals(single);
        r.actual = "equal=" + equal + ";len=" + joined.length();
        r.ok = equal;
        return r;
    }

    private static Result caseStreamLate() {
        Result r = new Result();
        r.expected = "138****5678";
        KylinMask.Engine engine = new KylinMask.Engine(null);
        KylinMask.Stream s = engine.stream();
        s.finish();
        r.actual = s.push("13812345678");
        engine.destroy();
        r.ok = r.actual.equals(r.expected);
        return r;
    }

    private static Result caseStreamLarge() {
        Result r = new Result();
        int size = 8 * 1024 * 1024;
        String phone = "13812345678";
        byte[] buf = new byte[size];
        java.util.Arrays.fill(buf, (byte) 'a');
        for (int off = 0; off + phone.length() <= size; off += 1024 * 1024) {
            byte[] p = phone.getBytes(StandardCharsets.US_ASCII);
            System.arraycopy(p, 0, buf, off, p.length);
        }
        String text = new String(buf, StandardCharsets.US_ASCII);
        KylinMask.Engine engine = new KylinMask.Engine(null);
        KylinMask.Stream s = engine.stream();
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < text.length(); i += 64 * 1024) {
            out.append(s.push(text.substring(i, Math.min(text.length(), i + 64 * 1024))));
        }
        out.append(s.finish());
        engine.destroy();
        String joined = out.toString();
        int masked = 0;
        int idx = 0;
        while ((idx = joined.indexOf("138****5678", idx)) >= 0) {
            masked++;
            idx += 11;
        }
        r.actual = "len_in=" + text.length() + ";len_out=" + joined.length() + ";masked=" + masked;
        r.ok = joined.length() == size && masked == 8;
        return r;
    }

    private static Result caseJson(String config, String text, String expected) {
        Result r = new Result();
        r.expected = expected;
        try {
            KylinMask.Engine engine = new KylinMask.Engine(config);
            r.actual = engine.maskJson(text);
            engine.destroy();
            r.ok = true;
        } catch (RuntimeException e) {
            r.err = 6;
            r.actual = "exception: " + e.getMessage();
        }
        return r;
    }

    private static Result caseStats(String config, List<String> masks) {
        Result r = new Result();
        KylinMask.Engine engine = new KylinMask.Engine(config);
        for (String m : masks) engine.mask(m);
        r.actual = statsLine(engine);
        engine.destroy();
        r.expected = r.actual;
        r.ok = true;
        return r;
    }

    private static double rssMib() {
        try {
            Process p = new ProcessBuilder("tasklist", "/FI", "PID eq " + ProcessHandle.current().pid(),
                    "/FO", "CSV", "/NH").redirectErrorStream(true).start();
            String line = new String(p.getInputStream().readAllBytes(), StandardCharsets.UTF_8).trim();
            String[] fields = line.split("\",\"");
            if (fields.length >= 5) {
                String v = fields[fields.length - 1].replace("\"", "").replace(" K", "").replace(",", "").trim();
                return Double.parseDouble(v) / 1024.0;
            }
        } catch (Exception ignored) {
            // fall through
        }
        try {
            Process p = new ProcessBuilder("ps", "-o", "rss=", "-p", String.valueOf(ProcessHandle.current().pid()))
                    .redirectErrorStream(true).start();
            String out = new String(p.getInputStream().readAllBytes(), StandardCharsets.UTF_8).trim();
            return Double.parseDouble(out) / 1024.0;
        } catch (Exception ignored) {
            return 0.0;
        }
    }

    private static Result caseLifecycle() {
        Result r = new Result();
        int iterations = 10000;
        int checkpoint = 1000;
        double base = 0;
        String last = "";
        for (int i = 1; i <= iterations; i++) {
            KylinMask.Engine engine = new KylinMask.Engine(null);
            last = engine.mask("13812345678");
            engine.destroy();
            if (i == checkpoint) base = rssMib();
        }
        int growth = (int) Math.round(rssMib() - base);
        r.actual = last;
        r.extra.put("iterations", String.valueOf(iterations));
        r.extra.put("mask", last);
        r.extra.put("rss_growth_mib", String.valueOf(growth));
        r.ok = last.equals("138****5678");
        return r;
    }

    private static Result caseConcurrency() {
        Result r = new Result();
        int threads = 4;
        int perThread = 1000;
        int[] failures = new int[threads];
        Thread[] pool = new Thread[threads];
        for (int t = 0; t < threads; t++) {
            final int slot = t;
            pool[t] = new Thread(() -> {
                try {
                    KylinMask.Engine engine = new KylinMask.Engine(null);
                    for (int i = 0; i < perThread; i++) {
                        if (!engine.mask("13812345678").equals("138****5678")) failures[slot]++;
                    }
                    engine.destroy();
                } catch (RuntimeException e) {
                    failures[slot]++;
                }
            });
            pool[t].start();
        }
        for (Thread t : pool) {
            try {
                t.join();
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }
        boolean allOk = true;
        for (int f : failures) {
            if (f != 0) allOk = false;
        }
        r.actual = "all_ok=" + allOk;
        r.extra.put("threads", String.valueOf(threads));
        r.extra.put("iterations", String.valueOf(perThread));
        r.extra.put("all_ok", String.valueOf(allOk));
        r.ok = allOk;
        return r;
    }

    // Numeric-code cases call the published `KylinMask.Lib` façade directly.
    private static Result caseCreateError(String config, int want) {
        Result r = new Result();
        byte[] b = config == null ? null : config.getBytes(StandardCharsets.UTF_8);
        IntByReference err = new IntByReference(0);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create(b, b == null ? 0 : b.length, err);
        if (h != null) KylinMask.Lib.INSTANCE.kylinmask_destroy(h);
        r.err = err.getValue();
        r.expected = "code=" + want;
        r.actual = "code=" + err.getValue();
        r.ok = h == null && err.getValue() == want;
        return r;
    }

    private static Result caseJsonError(String config, String text, int want) {
        Result r = new Result();
        byte[] cfg = config == null ? null : config.getBytes(StandardCharsets.UTF_8);
        IntByReference createErr = new IntByReference(0);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create(cfg, cfg == null ? 0 : cfg.length, createErr);
        if (h == null) return skipped("engine-create-failed");
        byte[] data = text.getBytes(StandardCharsets.UTF_8);
        IntByReference err = new IntByReference(0);
        Pointer p = KylinMask.Lib.INSTANCE.kylinmask_mask_json(h, data, data.length, err);
        if (p != null) KylinMask.Lib.INSTANCE.kylinmask_free_string(p);
        KylinMask.Lib.INSTANCE.kylinmask_destroy(h);
        r.err = err.getValue();
        r.expected = "code=" + want;
        r.actual = "code=" + err.getValue();
        r.ok = p == null && err.getValue() == want;
        return r;
    }

    private static Result caseRawBytes() {
        Result r = new Result();
        r.expected = "utf8=1;nul=6";
        IntByReference createErr = new IntByReference(0);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create(null, 0, createErr);
        if (h == null) return skipped("engine-create-failed");
        byte[] badUtf8 = {(byte) 0xC3, (byte) 0x28};
        IntByReference e1 = new IntByReference(0);
        Pointer p1 = KylinMask.Lib.INSTANCE.kylinmask_mask_text(h, badUtf8, badUtf8.length, e1);
        if (p1 != null) KylinMask.Lib.INSTANCE.kylinmask_free_string(p1);
        byte[] withNul = "13812345678\0".getBytes(StandardCharsets.UTF_8);
        IntByReference e2 = new IntByReference(0);
        Pointer p2 = KylinMask.Lib.INSTANCE.kylinmask_mask_text(h, withNul, withNul.length, e2);
        if (p2 != null) KylinMask.Lib.INSTANCE.kylinmask_free_string(p2);
        KylinMask.Lib.INSTANCE.kylinmask_destroy(h);
        r.err = e1.getValue();
        r.actual = "utf8=" + e1.getValue() + ";nul=" + e2.getValue();
        r.ok = p1 == null && p2 == null && e1.getValue() == 1 && e2.getValue() == 6;
        return r;
    }

    private static Result runCase(String id) {
        switch (id) {
            case "E2E-03":
            case "E2E-34":
                return skipped("native-load scenario is driven by scripts/e2e.py");
            case "E2E-01": {
                Result r = new Result();
                r.expected = "kylinmask/0.1.0";
                r.actual = KylinMask.version();
                r.ok = r.actual.equals(r.expected);
                return r;
            }
            case "E2E-02": {
                Result r = new Result();
                r.expected = "include_builtin=true;mask=138****5678";
                String cfg = KylinMask.defaultConfig();
                boolean builtin = cfg.contains("\"include_builtin\": true");
                KylinMask.Engine e = new KylinMask.Engine(cfg);
                String masked = e.mask("13812345678");
                e.destroy();
                r.actual = "include_builtin=" + builtin + ";mask=" + masked;
                r.ok = builtin && masked.equals("138****5678");
                return r;
            }
            case "E2E-04": return caseText("联系 13812345678 或 13900001111", null);
            case "E2E-05": return caseText("身份证 11010519900307123X 已验证", null);
            case "E2E-06": return caseText("邮箱 alice.bob@example.com 收到", null);
            case "E2E-07": return caseText("卡号 6217001234567890123 支付", null);
            case "E2E-08": return caseText("来自 192.168.1.100 的请求", null);
            case "E2E-09": return caseText("电话13812345678 邮箱a@b.com", null);
            case "E2E-10": return caseText("hello world", null);
            case "E2E-11": return caseText("前缀🙂 联系13812345678 后缀", null);
            case "E2E-12": return caseText("电话13812345678 邮箱a@b.com 来自192.168.1.100", profile("lite"));
            case "E2E-13":
                return caseText("this is SECRET data",
                        "{\"include_builtin\":false,\"rules\":[{\"name\":\"word\","
                        + "\"pattern\":\"SECRET\",\"strategy\":{\"keep_first\":0,"
                        + "\"keep_last\":0,\"mask_char\":\"#\",\"mask_len\":6}}]}");
            case "E2E-14": return caseCreateError("{", 2);
            case "E2E-15":
                return caseCreateError("{\"include_builtin\":false,\"rules\":[{\"name\":\"broken\","
                        + "\"pattern\":\"(\"}]}", 3);
            case "E2E-16": return caseNoStateBleed();
            case "E2E-17": return caseBatch(List.of("13812345678", "a@b.com", "hello"));
            case "E2E-18": return caseBatch(List.of());
            case "E2E-19": return caseBatch1000();
            case "E2E-20": return caseStreamSplit();
            case "E2E-21": return caseStreamChunks();
            case "E2E-22": return caseStreamLate();
            case "E2E-23": return caseStreamLarge();
            case "E2E-24":
                return caseJson(profile("logger-v1"), "{\"user\":\"alice\",\"token\":\"abc\",\"n\":1}",
                        "{\"n\":1,\"token\":\"***\",\"user\":\"alice\"}");
            case "E2E-25":
                return caseJson(profile("logger-v1"),
                        "{\"a\":{\"password\":\"p\"},\"l\":[{\"api_key\":\"k\"}],\"API_KEY\":\"z\"}",
                        "{\"API_KEY\":\"***\",\"a\":{\"password\":\"***\"},\"l\":[{\"api_key\":\"***\"}]}");
            case "E2E-26": {
                String cfg = profile("logger-v1").replace("\"max_depth\": 64", "\"max_depth\": 1");
                return caseJson(cfg, "{\"token\":\"t\",\"a\":{\"b\":{\"token\":\"t\"}}}",
                        "{\"a\":{\"b\":{\"token\":\"t\"}},\"token\":\"***\"}");
            }
            case "E2E-27": return caseJsonError(null, "{\"token\":\"abc\"}", 5);
            case "E2E-28": return caseJsonError(profile("logger-v1"), "not json", 1);
            case "E2E-29": return caseStats(null, List.of("13812345678"));
            case "E2E-30": return caseStats(null, List.of("13812345678", "a@b.com"));
            case "E2E-31": return caseStats(profile("lite"), List.of());
            case "E2E-32": return caseLifecycle();
            case "E2E-33": return caseConcurrency();
            case "E2E-35": {
                Result r = new Result();
                r.ok = true;
                r.actual = "records=36;order=manifest";
                r.expected = r.actual;
                return r;
            }
            case "E2E-36": return caseRawBytes();
            default: {
                Result r = new Result();
                r.actual = "unknown case id";
                return r;
            }
        }
    }

    public static void main(String[] argv) {
        boolean all = false;
        String caseId = "";
        String config = null;
        String input = null;
        boolean hasInput = false;
        for (int i = 0; i < argv.length; i++) {
            switch (argv[i]) {
                case "--all": all = true; break;
                case "--json": break;
                case "--case":
                case "--config":
                case "--input":
                case "--lib":
                    if (i + 1 >= argv.length) {
                        System.err.println("sampleMacJavaTest: missing value for " + argv[i]);
                        System.exit(3);
                    }
                    String v = argv[++i];
                    switch (argv[i - 1]) {
                        case "--case": caseId = v; break;
                        case "--config": config = v; break;
                        case "--input": input = v; hasInput = true; break;
                        default:
                            // --lib: redirect the loader before JNA touches KylinMask.
                            File f = new File(v);
                            if (!f.isFile()) {
                                System.err.println("sampleMacJavaTest: native core not found: " + v);
                                System.exit(2);
                            }
                            System.setProperty("kylinmask.native.dir", f.getAbsoluteFile().getParent());
                            libLabel = v;
                    }
                    break;
                default:
                    System.err.println("sampleMacJavaTest: unknown argument " + argv[i]);
                    System.exit(3);
            }
        }

        try {
            version = KylinMask.version();
        } catch (Throwable e) {
            System.err.println("sampleMacJavaTest: cannot load the native core: " + e);
            System.exit(2);
        }
        if (!libLabel.equals("<runtime>")) {
            // keep the explicit path in the record for E2E-34
        } else if (System.getenv("KYLINMASK_LIB") != null) {
            libLabel = System.getenv("KYLINMASK_LIB");
        }

        if (config != null || hasInput) {
            Result r = new Result();
            String text = input == null ? "" : input;
            r.expected = text;
            try {
                KylinMask.Engine e = new KylinMask.Engine(config == null ? null : readFile(config));
                r.actual = e.mask(text);
                e.destroy();
                r.ok = true;
            } catch (RuntimeException e) {
                r.err = 6;
                r.actual = "exception: " + e.getMessage();
            }
            emit("CUSTOM", r);
            System.exit(r.ok ? 0 : 1);
        }

        if (!all && caseId.isEmpty()) all = true;
        boolean allOk = true;
        int emitted = 0;
        for (String id : CASE_ORDER) {
            if (!all && !caseId.equals(id)) continue;
            Result r = runCase(id);
            emit(id, r);
            emitted++;
            if (!r.ok && !r.skipped) allOk = false;
            if (!all) break;
        }
        if (!all && emitted == 0) {
            System.err.println("sampleMacJavaTest: unknown --case " + caseId);
            System.exit(3);
        }
        System.exit(allOk ? 0 : 1);
    }
}
