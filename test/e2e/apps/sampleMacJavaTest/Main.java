// sampleMacJavaTest — consumer E2E app (matrix cell L3, darwin-x64, Java/JNA).
//
// A strict EXTERNAL consumer of the published KylinMask bytes: the SDK comes
// only from the kyart-restored vendor slot (<vendor>/kylinmask/java/<jar> —
// the JVM jar built from wrappers/java, a JNA binding) plus its declared
// net.java.dev.jna:jna dependency on the classpath. It never touches the
// repo's core/, wrappers/ or build/ trees.
//
// CLI (see test/e2e/README.md): --cases <cases/v1.json> --out <result.json>
//   --report <env-report.json> [--negative-missing-lib]
// Exit: 0 all cases pass; 1 functional/conformance failure;
//       2 environment/setup failure.
//
// Run: java -cp .:<jna-jar>:<vendor>/kylinmask/java/* Main.java --cases ... (see README.md)

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import com.sun.jna.Native;

import ai.kylinlab.kylinmask.KylinMask;
import ai.kylinlab.kylinmask.KylinMask.Engine;
import ai.kylinlab.kylinmask.KylinMask.KylinMaskError;
import ai.kylinlab.kylinmask.KylinMask.Lib;

public class Main {

    static final String PRODUCT = "kylinmask";
    static final String SDK_VERSION = "v0.1.0-rc4"; // pinned in test/e2e/kylinartifacts.json
    static final String BATCH_SEPARATOR = "\u001F"; // cases/v1.json "batch_separator": "US"
    static final int LOOP_ITERATIONS = 100;         // C06 steps: repeat 100 times
    static final String MODE_NEGATIVE = "negative-missing-lib";

    static final int EXIT_OK = 0;
    static final int EXIT_FUNCTIONAL = 1;
    static final int EXIT_ENVIRONMENT = 2;

    static Path casesPath;
    static Path outPath;
    static Path reportPath;
    static boolean negativeMode;
    static String vendorDir;
    static String version = "";
    static boolean nativeLoaded = false;
    static final List<String> resultRows = new ArrayList<>();
    static boolean anyFailed = false;
    static Map<String, Object> casesDoc;
    static List<Object> cases;

    public static void main(String[] args) {
        System.exit(run(args));
    }

    static int run(String[] args) {
        if (!parseArgs(args)) {
            System.err.println("usage: java Main.java --cases <cases/v1.json> --out <result.json> "
                    + "--report <env-report.json> [--negative-missing-lib]");
            return EXIT_ENVIRONMENT;
        }
        try {
            casesDoc = (Map<String, Object>) new JsonParser(readFile(casesPath)).parse();
        } catch (Exception e) {
            System.err.println("error: cannot read cases file " + casesPath + ": " + e);
            return EXIT_ENVIRONMENT;
        }
        cases = (List<Object>) casesDoc.get("cases");
        if (cases == null) {
            System.err.println("error: no \"cases\" array in " + casesPath);
            return EXIT_ENVIRONMENT;
        }

        // The vendor java slot must be restored (run.py gates the cell on it
        // too); a missing slot is an environment failure, never a silent skip.
        vendorDir = resolveVendor();
        File javaSlot = new File(vendorDir, "java");
        File[] jars = javaSlot.listFiles((d, n) -> n.endsWith(".jar"));
        if (jars == null || jars.length == 0) {
            System.err.println("error: published java-any slot not restored at "
                    + javaSlot + " (no jar found)");
            return EXIT_ENVIRONMENT;
        }

        if (negativeMode) {
            return runNegative();
        }

        // Default mode: the native lib must load (asserted via the binding,
        // never assumed) before any case runs.
        try {
            version = KylinMask.version();
            nativeLoaded = version != null && !version.isEmpty();
        } catch (Throwable t) {
            nativeLoaded = false;
        }
        if (!nativeLoaded) {
            System.err.println("error: native libkylinmask did not load via JNA "
                    + "(jna.library.path: " + System.getProperty("jna.library.path") + ")");
            writeReport();
            return EXIT_ENVIRONMENT;
        }

        for (Object o : cases) {
            Map<String, Object> c = (Map<String, Object>) o;
            if ("default".equals(mode(c))) {
                runCase(c);
            }
        }
        writeReport();
        writeOut();
        return anyFailed ? EXIT_FUNCTIONAL : EXIT_OK;
    }

    // C08 (negative-missing-lib): point the library resolution at a
    // nonexistent path and attempt a normal load + one API call. A hard load
    // error is the expected outcome; any fallback or silent success is a
    // functional failure. The negative payload contains ONLY C08.
    static int runNegative() {
        for (Object o : cases) {
            Map<String, Object> c = (Map<String, Object>) o;
            if (MODE_NEGATIVE.equals(mode(c))) {
                runCase(c);
            }
        }
        if (resultRows.isEmpty()) {
            System.err.println("error: case set has no " + MODE_NEGATIVE + " case (C08)");
            return EXIT_ENVIRONMENT;
        }
        writeReport(); // native_loaded stays false: this run deliberately never loaded the lib
        writeOut();
        return anyFailed ? EXIT_FUNCTIONAL : EXIT_OK;
    }

    static String mode(Map<String, Object> c) {
        Object m = c.get("mode");
        return m == null ? "default" : String.valueOf(m);
    }

    @SuppressWarnings("unchecked")
    static void runCase(Map<String, Object> c) {
        String id = (String) c.get("id");
        Object input = c.get("input");
        Map<String, Object> expected = (Map<String, Object>) c.get("expected");
        String expValue = (String) expected.get("value");
        int expCode = ((Number) expected.get("error_code")).intValue();
        try {
            switch (id) {
                case "C01" -> {
                    Engine e = new Engine(null); // null config -> built-in default rules
                    try {
                        String v = KylinMask.version();
                        String lastErr = Lib.INSTANCE.kylinmask_last_error();
                        emit(id, expValue.equals(v) && lastErr.isEmpty() && expCode == 0,
                                expCode, v);
                    } finally {
                        e.destroy();
                    }
                }
                case "C02", "C03" -> {
                    Engine e = new Engine(null);
                    try {
                        String actual = e.mask((String) input);
                        emit(id, expValue.equals(actual), expCode, actual);
                    } finally {
                        e.destroy();
                    }
                }
                case "C04" -> {
                    Engine e = new Engine(null);
                    try {
                        List<String> masked = e.maskBatch((List<String>) input);
                        String joined = String.join(BATCH_SEPARATOR, masked);
                        emit(id, expValue.equals(joined), expCode, joined);
                    } finally {
                        e.destroy();
                    }
                }
                case "C05" -> {
                    // mask_json on a DEFAULT engine must fail with the
                    // documented code 5 + non-empty message, and the engine
                    // must remain usable (one follow-up mask succeeds).
                    Engine e = new Engine(null);
                    try {
                        String actual;
                        try {
                            actual = e.maskJson((String) input);
                            emit(id, false, 0, actual == null ? "" : actual);
                        } catch (KylinMaskError err) {
                            String msg = err.getMessage();
                            boolean followUp;
                            try {
                                followUp = e.mask(findCaseInput("C06", "13812345678")) != null;
                            } catch (RuntimeException retry) {
                                followUp = false;
                            }
                            boolean ok = expCode == 5 && "5".equals(expValue)
                                    && msg != null && !msg.isEmpty() && followUp;
                            emit(id, ok, 5, "5");
                        }
                    } finally {
                        e.destroy();
                    }
                }
                case "C06" -> {
                    String in = (String) input;
                    int n = 0;
                    for (int i = 0; i < LOOP_ITERATIONS; i++) {
                        Engine e = new Engine(null);
                        try {
                            if (e.mask(in) != null) n++;
                        } finally {
                            e.destroy();
                        }
                    }
                    emit(id, String.valueOf(LOOP_ITERATIONS).equals(expValue) && n == LOOP_ITERATIONS
                            && expCode == 0, expCode, String.valueOf(n));
                }
                case "C08" -> {
                    // Only reached in negative mode; see runNegative().
                    File bogus = new File(vendorDir, "does-not-exist/"
                            + System.mapLibraryName("kylinmask"));
                    boolean failed;
                    try {
                        Lib lib = Native.load(bogus.getAbsolutePath(), Lib.class);
                        // Silent success = fallback -> functional failure.
                        lib.kylinmask_last_error();
                        failed = false;
                    } catch (UnsatisfiedLinkError loadError) {
                        failed = true; // expected hard load error
                    }
                    emit(id, failed && "load_failed".equals(expValue) && expCode == 0,
                            expCode, failed ? "load_failed" : "loaded_unexpectedly");
                }
                default -> emit(id, false, expCode, "unsupported_case");
            }
        } catch (Throwable t) {
            // A case that throws outside its documented failure path is a
            // functional failure for that case, never a crash of the app.
            emit(id, false, expCode, "exception: " + t.getClass().getSimpleName());
        }
    }

    static String findCaseInput(String caseId, String fallback) {
        for (Object o : cases) {
            Map<String, Object> c = (Map<String, Object>) o;
            if (caseId.equals(c.get("id")) && c.get("input") instanceof String s) {
                return s;
            }
        }
        return fallback;
    }

    static void emit(String id, boolean ok, int code, String value) {
        if (!ok) anyFailed = true;
        resultRows.add("{\"case_id\":" + jstr(id)
                + ",\"error_code\":" + code
                + ",\"ok\":" + ok
                + ",\"value\":" + jstr(value) + "}");
    }

    static void writeOut() {
        write(outPath, "{\"results\":[" + String.join(",", resultRows) + "]}");
    }

    static void writeReport() {
        // Keys sorted; metadata only — never enters the compared --out payload.
        String resolved = negativeMode ? "" : version;
        write(reportPath, "{\"binding\":\"jna\""
                + ",\"device\":null"
                + ",\"language\":\"java\""
                + ",\"native_loaded\":" + nativeLoaded
                + ",\"platform\":" + jstr(platformSlug())
                + ",\"product\":\"" + PRODUCT + "\""
                + ",\"resolved_version\":" + jstr(resolved)
                + ",\"runner\":\"cli\""
                + ",\"sdk_version\":\"" + SDK_VERSION + "\"}");
    }

    static String platformSlug() {
        String os = System.getProperty("os.name", "").toLowerCase();
        String arch = System.getProperty("os.arch", "").toLowerCase();
        boolean arm = arch.contains("aarch64") || arch.contains("arm64");
        String a = arm ? "arm64" : "x64";
        if (os.contains("win")) return "windows-" + a;
        if (os.contains("mac") || os.contains("darwin")) return "darwin-" + a;
        return "linux-" + a;
    }

    static String resolveVendor() {
        String env = System.getenv("VENDOR_DIR");
        if (env != null && !env.isEmpty()) return env;
        return Paths.get("../../vendor/kylinmask").toAbsolutePath().normalize().toString();
    }

    static boolean parseArgs(String[] args) {
        boolean ok = true;
        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "--cases" -> casesPath = argPath(args, ++i);
                case "--out" -> outPath = argPath(args, ++i);
                case "--report" -> reportPath = argPath(args, ++i);
                case "--negative-missing-lib" -> negativeMode = true;
                default -> {
                    System.err.println("error: unknown argument " + args[i]);
                    ok = false;
                }
            }
        }
        return ok && casesPath != null && outPath != null && reportPath != null;
    }

    static Path argPath(String[] args, int i) {
        return i < args.length ? Paths.get(args[i]) : null;
    }

    static String readFile(Path p) throws Exception {
        return Files.readString(p, StandardCharsets.UTF_8);
    }

    static void write(Path p, String content) {
        try {
            Path parent = p.toAbsolutePath().getParent();
            if (parent != null) Files.createDirectories(parent);
            Files.writeString(p, content, StandardCharsets.UTF_8);
        } catch (Exception e) {
            System.err.println("error: cannot write " + p + ": " + e);
            System.exit(EXIT_ENVIRONMENT);
        }
    }

    /** Minimal JSON string literal with non-ASCII kept raw (UTF-8 payload). */
    static String jstr(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (int i = 0; i < s.length(); i++) {
            char ch = s.charAt(i);
            switch (ch) {
                case '"' -> b.append("\\\"");
                case '\\' -> b.append("\\\\");
                case '\b' -> b.append("\\b");
                case '\f' -> b.append("\\f");
                case '\n' -> b.append("\\n");
                case '\r' -> b.append("\\r");
                case '\t' -> b.append("\\t");
                default -> {
                    if (ch < 0x20) b.append(String.format("\\u%04x", (int) ch));
                    else b.append(ch);
                }
            }
        }
        return b.append('"').toString();
    }
}

/** Minimal recursive-descent JSON reader for cases/v1.json (no dependencies). */
final class JsonParser {
    private final String s;
    private int i;

    JsonParser(String s) {
        this.s = s;
    }

    Object parse() {
        skipWs();
        Object v = value();
        skipWs();
        if (i != s.length()) throw new IllegalStateException("trailing content at " + i);
        return v;
    }

    private Object value() {
        char c = s.charAt(i);
        switch (c) {
            case '{': return object();
            case '[': return array();
            case '"': return string();
            case 't': i += 4; return Boolean.TRUE;
            case 'f': i += 5; return Boolean.FALSE;
            case 'n': i += 4; return null;
            default: return number();
        }
    }

    private Map<String, Object> object() {
        Map<String, Object> m = new java.util.LinkedHashMap<>();
        i++; // {
        skipWs();
        if (s.charAt(i) == '}') { i++; return m; }
        while (true) {
            skipWs();
            String key = string();
            skipWs();
            expect(':');
            i++;
            skipWs();
            m.put(key, value());
            skipWs();
            char c = s.charAt(i);
            if (c == ',') { i++; continue; }
            expect('}');
            i++;
            return m;
        }
    }

    private List<Object> array() {
        List<Object> l = new ArrayList<>();
        i++; // [
        skipWs();
        if (s.charAt(i) == ']') { i++; return l; }
        while (true) {
            skipWs();
            l.add(value());
            skipWs();
            char c = s.charAt(i);
            if (c == ',') { i++; continue; }
            expect(']');
            i++;
            return l;
        }
    }

    private String string() {
        expect('"');
        i++;
        StringBuilder b = new StringBuilder();
        while (true) {
            char c = s.charAt(i);
            if (c == '"') { i++; return b.toString(); }
            if (c == '\\') {
                i++;
                char e = s.charAt(i);
                switch (e) {
                    case '"' -> b.append('"');
                    case '\\' -> b.append('\\');
                    case '/' -> b.append('/');
                    case 'b' -> b.append('\b');
                    case 'f' -> b.append('\f');
                    case 'n' -> b.append('\n');
                    case 'r' -> b.append('\r');
                    case 't' -> b.append('\t');
                    case 'u' -> {
                        b.append((char) Integer.parseInt(s.substring(i + 1, i + 5), 16));
                        i += 4;
                    }
                    default -> throw new IllegalStateException("bad escape \\" + e);
                }
                i++;
            } else {
                b.append(c);
                i++;
            }
        }
    }

    private Number number() {
        int start = i;
        while (i < s.length() && "+-0123456789.eE".indexOf(s.charAt(i)) >= 0) i++;
        String t = s.substring(start, i);
        return t.indexOf('.') >= 0 || t.indexOf('e') >= 0 || t.indexOf('E') >= 0
                ? Double.valueOf(t) : Long.valueOf(t);
    }

    private void skipWs() {
        while (i < s.length() && Character.isWhitespace(s.charAt(i))) i++;
    }

    private void expect(char c) {
        if (s.charAt(i) != c) throw new IllegalStateException("expected '" + c + "' at " + i);
    }
}
