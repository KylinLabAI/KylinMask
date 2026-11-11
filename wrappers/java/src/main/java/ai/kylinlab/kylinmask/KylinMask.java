package ai.kylinlab.kylinmask;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import com.sun.jna.Callback;
import com.sun.jna.Library;
import com.sun.jna.Native;
import com.sun.jna.Pointer;
import com.sun.jna.Structure;
import com.sun.jna.ptr.IntByReference;

/**
 * KylinMask Java binding (JNA over the C-ABI core).
 *
 * <p>All computation lives in core; this class is pure glue. See {@code API.md}
 * for the public contract.
 */
public class KylinMask {

    static {
        // The published `java-any` package bundles the core lib for every
        // platform under lib/<platform>/ next to the jar. Auto-discover the one
        // for this runtime target and add it to JNA's search path, so the SDK
        // works from a single package. Override via -Dkylinmask.native.dir or
        // -Djna.library.path (the latter takes precedence when already set).
        String dir = System.getProperty("kylinmask.native.dir");
        if (dir == null) {
            try {
                var code = KylinMask.class.getProtectionDomain().getCodeSource();
                if (code != null) {
                    File jar = new File(code.getLocation().toURI());
                    File base = jar.getParentFile(); // <version>/java/
                    // ASSEMBLED version root (layered model / A′): the jar is
                    // published at <version>/java/ and the store assembles the
                    // core slice for THIS host at <version>/lib/<slug>/ — one
                    // level up from the jar. Try it before the legacy bundled
                    // lib/<platform>/ that used to ship inside the package.
                    File parent = base.getParentFile();
                    File assembled = parent == null ? null
                            : new File(parent, "lib/" + platformSlug());
                    if (assembled != null && assembled.isDirectory()) {
                        dir = assembled.getAbsolutePath();
                    } else {
                        File plat = new File(base, "lib/" + platformSlug());
                        if (plat.isDirectory()) dir = plat.getAbsolutePath();
                    }
                }
            } catch (Exception ignored) {
            }
        }
        if (dir != null) {
            String cur = System.getProperty("jna.library.path");
            System.setProperty("jna.library.path",
                    cur == null ? dir : dir + File.pathSeparator + cur);
        }
    }

    /** The `<os>-<arch>` slug for this runtime target (e.g. `linux-x64`). */
    private static String platformSlug() {
        String os = System.getProperty("os.name", "").toLowerCase();
        String arch = System.getProperty("os.arch", "").toLowerCase();
        boolean arm = arch.contains("aarch64") || arch.contains("arm64");
        String a = arm ? "arm64" : "x64";
        if (os.contains("win")) return "windows-" + a;
        if (os.contains("mac") || os.contains("darwin")) return "darwin-" + a;
        if (os.contains("android")) return "android-" + a;
        if (os.contains("ohos") || os.contains("harmony")) return "ohos-" + a;
        return "linux-" + a;
    }

    /** Thrown on any core-side failure (bad config, invalid JSON, etc.). */
    public static class KylinMaskError extends RuntimeException {
        public KylinMaskError(String message) {
            super(message);
        }
    }

    public interface Lib extends Library {
        Lib INSTANCE = Native.load("kylinmask", Lib.class);

        String kylinmask_version();

        /** Thread-local last error message (UTF-8, or "" if none). */
        String kylinmask_last_error();

        Pointer kylinmask_default_config();

        Pointer kylinmask_create(byte[] json, long jsonLen, IntByReference err);

        void kylinmask_destroy(Pointer e);

        Pointer kylinmask_mask_text(Pointer e, byte[] data, long len, IntByReference err);

        Pointer kylinmask_mask_json(Pointer e, byte[] data, long len, IntByReference err);

        void kylinmask_free_string(Pointer p);

        // `lens` is a `const size_t*` (REQUIRED since TODO-013). JNA maps a
        // primitive `long[]` to contiguous 64-bit memory, so it can be passed
        // directly — declaring it `Pointer` here made the Java source fail to
        // compile at the call site (`long[] cannot be converted to Pointer`).
        StringArray.ByValue kylinmask_mask_batch(Pointer e, Pointer texts, long[] lens,
                                                long count, IntByReference err);

        void kylinmask_free_string_array(StringArray a);

        Pointer kylinmask_stream_create(Pointer e, IntByReference err);

        Pointer kylinmask_stream_push(Pointer s, byte[] chunk, long len);

        Pointer kylinmask_stream_finish(Pointer s);

        void kylinmask_stream_destroy(Pointer s);

        Stats.ByValue kylinmask_stats(Pointer e);

        void kylinmask_free_stats(Stats s);
    }

    /** C-ABI {@code KylinMaskStringArray}: { data: char**, len: size_t }. */
    @Structure.FieldOrder({"data", "len"})
    public static class StringArray extends Structure {
        public Pointer data;
        public long len;

        public static class ByValue extends StringArray implements Structure.ByValue {}
    }

    /** C-ABI {@code KylinMaskStats}: { total: u64, rule_count: size_t, names: char**, counts: u64* }. */
    @Structure.FieldOrder({"total", "rule_count", "names", "counts"})
    public static class Stats extends Structure {
        public long total;
        public long rule_count;
        public Pointer names;
        public Pointer counts;

        public static class ByValue extends Stats implements Structure.ByValue {}
    }

    private static String lastError() {
        String m = Lib.INSTANCE.kylinmask_last_error();
        return m == null ? "" : m;
    }

    /** Returns the core library version string. */
    public static String version() {
        return Lib.INSTANCE.kylinmask_version();
    }

    /** Returns the default JSON config template. */
    public static String defaultConfig() {
        Pointer p = Lib.INSTANCE.kylinmask_default_config();
        if (p == null) throw new KylinMaskError("failed to read default config");
        try {
            return p.getString(0, StandardCharsets.UTF_8.name());
        } finally {
            Lib.INSTANCE.kylinmask_free_string(p);
        }
    }

    /** A configured masking engine. */
    public static class Engine {
        private final Pointer handle;
        private boolean destroyed = false;

        public Engine(String jsonConfig) {
            byte[] b = jsonConfig == null ? null : jsonConfig.getBytes(StandardCharsets.UTF_8);
            IntByReference err = new IntByReference(0);
            handle = Lib.INSTANCE.kylinmask_create(b, b == null ? 0 : b.length, err);
            if (handle == null) {
                throw new KylinMaskError("invalid KylinMask config: " + lastError());
            }
        }

        /** Deterministically release the native engine (idempotent). */
        public void destroy() {
            if (!destroyed) {
                destroyed = true;
                Lib.INSTANCE.kylinmask_destroy(handle);
            }
        }

        /** Total masked hits so far. */
        public long totalHits() {
            Stats.ByValue s = Lib.INSTANCE.kylinmask_stats(handle);
            return s.total;
        }

        @Override
        protected void finalize() {
            destroy();
        }

        public String mask(String text) {
            byte[] b = text.getBytes(StandardCharsets.UTF_8);
            IntByReference err = new IntByReference(0);
            Pointer p = Lib.INSTANCE.kylinmask_mask_text(handle, b, b.length, err);
            if (p == null) throw new KylinMaskError("mask failed: " + lastError());
            try {
                return p.getString(0, StandardCharsets.UTF_8.name());
            } finally {
                Lib.INSTANCE.kylinmask_free_string(p);
            }
        }

        /** Structured (key-based) masking. A null/empty result with an error means
         *  no structured config (unsupported) or invalid JSON. */
        public String maskJson(String jsonStr) {
            byte[] b = jsonStr.getBytes(StandardCharsets.UTF_8);
            IntByReference err = new IntByReference(0);
            Pointer p = Lib.INSTANCE.kylinmask_mask_json(handle, b, b.length, err);
            if (p == null) {
                throw new KylinMaskError(
                        "mask_json failed (no structured config or invalid JSON): " + lastError());
            }
            try {
                return p.getString(0, StandardCharsets.UTF_8.name());
            } finally {
                Lib.INSTANCE.kylinmask_free_string(p);
            }
        }

        public List<String> maskBatch(List<String> texts) {
            com.sun.jna.StringArray inputs =
                    new com.sun.jna.StringArray(texts.toArray(new String[0]), StandardCharsets.UTF_8.name());
            // `lens` is REQUIRED by the C-ABI (byte lengths; the NUL-terminated
            // fallback was removed with TODO-013). JNA maps Java long[] to a
            // contiguous 64-bit array, matching size_t on all supported JVM
            // targets (server / android-arm64 are 64-bit).
            long[] lens = new long[texts.size()];
            for (int i = 0; i < lens.length; i++) {
                lens[i] = texts.get(i).getBytes(StandardCharsets.UTF_8).length;
            }
            IntByReference err = new IntByReference(0);
            StringArray.ByValue arr =
                    Lib.INSTANCE.kylinmask_mask_batch(handle, inputs, lens, texts.size(), err);
            List<String> out = new ArrayList<>(texts.size());
            Pointer data = arr.data;
            long n = arr.len;
            for (long i = 0; i < n; i++) {
                Pointer p = data.getPointer(i * Native.POINTER_SIZE);
                out.add(p == null ? "" : p.getString(0, StandardCharsets.UTF_8.name()));
            }
            Lib.INSTANCE.kylinmask_free_string_array(arr);
            return out;
        }

        public Stream stream() {
            IntByReference err = new IntByReference(0);
            Pointer s = Lib.INSTANCE.kylinmask_stream_create(handle, err);
            if (s == null) throw new KylinMaskError("failed to create stream: " + lastError());
            return new Stream(s);
        }

        public Map<String, Long> stats() {
            Stats.ByValue s = Lib.INSTANCE.kylinmask_stats(handle);
            Map<String, Long> rules = new HashMap<>();
            long n = s.rule_count;
            for (long i = 0; i < n; i++) {
                Pointer nm = s.names.getPointer(i * Native.POINTER_SIZE);
                String name = nm == null ? "" : nm.getString(0, StandardCharsets.UTF_8.name());
                long count = s.counts.getLong(i * 8);
                rules.put(name, count);
            }
            Lib.INSTANCE.kylinmask_free_stats(s);
            return rules;
        }
    }

    /** A streaming masker bound to an engine. */
    public static class Stream {
        private final Pointer handle;

        Stream(Pointer handle) {
            this.handle = handle;
        }

        @Override
        protected void finalize() {
            Lib.INSTANCE.kylinmask_stream_destroy(handle);
        }

        public String push(String chunk) {
            byte[] b = chunk.getBytes(StandardCharsets.UTF_8);
            Pointer p = Lib.INSTANCE.kylinmask_stream_push(handle, b, b.length);
            if (p == null) return "";
            try {
                return p.getString(0, StandardCharsets.UTF_8.name());
            } finally {
                Lib.INSTANCE.kylinmask_free_string(p);
            }
        }

        public String finish() {
            Pointer p = Lib.INSTANCE.kylinmask_stream_finish(handle);
            if (p == null) return "";
            try {
                return p.getString(0, StandardCharsets.UTF_8.name());
            } finally {
                Lib.INSTANCE.kylinmask_free_string(p);
            }
        }
    }
}
