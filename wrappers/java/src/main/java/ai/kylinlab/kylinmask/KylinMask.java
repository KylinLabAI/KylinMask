package ai.kylinlab.kylinmask;

import com.sun.jna.*;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * KylinMask — Java SDK (JNA binding over the C-FFI core).
 *
 * <p>Thin glue layer: loads libkylinmask via JNA and exposes a safe Java API.
 * Ensure libkylinmask is on {@code java.library.path} (or set
 * {@code -Djna.library.path=/path/to/libs}).
 *
 * <pre>{@code
 * Engine eng = new KylinMask.Engine(null);
 * String out = eng.mask("电话 13812345678");
 * }</pre>
 */
public class KylinMask {

    public interface Lib extends Library {
        Lib INSTANCE = Native.load("kylinmask", Lib.class);

        String kylinmask_version();

        Pointer kylinmask_default_config();

        Pointer kylinmask_create(String json);

        void kylinmask_destroy(Pointer e);

        Pointer kylinmask_mask_text(Pointer e, String text);

        Pointer kylinmask_mask_json(Pointer e, String json);

        void kylinmask_free_string(Pointer p);

        StringArray.ByValue kylinmask_mask_batch(Pointer e, Pointer texts, long count);

        void kylinmask_free_string_array(StringArray.ByValue a);

        Pointer kylinmask_stream_create(Pointer e);

        Pointer kylinmask_stream_push(Pointer s, byte[] chunk, long len);

        Pointer kylinmask_stream_finish(Pointer s);

        void kylinmask_stream_destroy(Pointer s);

        Stats.ByValue kylinmask_stats(Pointer e);

        void kylinmask_free_stats(Stats.ByValue s);
    }

    @Structure.FieldOrder({"data", "len"})
    public static class StringArray extends Structure {
        public Pointer data; // char**
        public long len;

        public static class ByValue extends StringArray implements Structure.ByValue {
        }
    }

    @Structure.FieldOrder({"total", "rule_count", "names", "counts"})
    public static class Stats extends Structure {
        public long total;
        public long rule_count;
        public Pointer names; // char**
        public Pointer counts; // uint64_t*

        public static class ByValue extends Stats implements Structure.ByValue {
        }
    }

    public static String version() {
        return Lib.INSTANCE.kylinmask_version();
    }

    public static String defaultConfig() {
        Pointer p = Lib.INSTANCE.kylinmask_default_config();
        try {
            return p == null ? "" : p.getString(0);
        } finally {
            if (p != null) Lib.INSTANCE.kylinmask_free_string(p);
        }
    }

    /** Streaming masker bound to an Engine. */
    public static class Stream {
        private final Pointer handle;

        Stream(Pointer h) {
            if (h == null) throw new RuntimeException("KylinMask: null stream");
            this.handle = h;
        }

        public String push(String chunk) {
            byte[] b = chunk.getBytes(java.nio.charset.StandardCharsets.UTF_8);
            Pointer p = Lib.INSTANCE.kylinmask_stream_push(handle, b, b.length);
            return take(p);
        }

        public String finish() {
            return take(Lib.INSTANCE.kylinmask_stream_finish(handle));
        }

        private static String take(Pointer p) {
            if (p == null) throw new RuntimeException("KylinMask: stream op failed");
            try {
                return p.getString(0);
            } finally {
                Lib.INSTANCE.kylinmask_free_string(p);
            }
        }

        @Override
        @SuppressWarnings("deprecation")
        protected void finalize() {
            Lib.INSTANCE.kylinmask_stream_destroy(handle);
        }
    }

    /** The masking engine. */
    public static class Engine {
        private Pointer handle;

        public Engine(String jsonConfig) {
            handle = Lib.INSTANCE.kylinmask_create(jsonConfig);
            if (handle == null) throw new IllegalArgumentException("invalid KylinMask config");
        }

        public String mask(String text) {
            Pointer p = Lib.INSTANCE.kylinmask_mask_text(handle, text);
            if (p == null) throw new RuntimeException("KylinMask: mask failed");
            try {
                return p.getString(0);
            } finally {
                Lib.INSTANCE.kylinmask_free_string(p);
            }
        }

        /**
         * Structured (key-based) masking of a JSON string. Requires an engine
         * created with a structured config (e.g. the logger-v1 profile);
         * throws when the engine has no structured config or the input is
         * invalid JSON. Output is byte-identical across all language SDKs.
         */
        public String maskJson(String json) {
            Pointer p = Lib.INSTANCE.kylinmask_mask_json(handle, json);
            if (p == null) throw new RuntimeException("KylinMask: mask_json unsupported or invalid JSON");
            try {
                return p.getString(0);
            } finally {
                Lib.INSTANCE.kylinmask_free_string(p);
            }
        }

        /** Deterministically release the native engine (idempotent). */
        public void destroy() {
            if (handle != null) {
                Lib.INSTANCE.kylinmask_destroy(handle);
                handle = null;
            }
        }

        public List<String> maskBatch(List<String> texts) {
            int n = texts.size();
            // `StringArray` in this scope is the LOCAL result struct declared
            // above — the input `const char**` comes from JNA's StringArray,
            // which is a Memory holding one pointer per element (hence the
            // fully-qualified name).
            com.sun.jna.StringArray inputs =
                    new com.sun.jna.StringArray(texts.toArray(new String[0]));
            StringArray.ByValue arr = Lib.INSTANCE.kylinmask_mask_batch(handle, inputs, n);
            List<String> out = new ArrayList<>();
            for (int i = 0; i < n; i++) {
                Pointer p = arr.data.getPointer((long) i * Native.POINTER_SIZE);
                out.add(p == null ? "" : p.getString(0));
            }
            Lib.INSTANCE.kylinmask_free_string_array(arr);
            return out;
        }

        public Stream stream() {
            return new Stream(Lib.INSTANCE.kylinmask_stream_create(handle));
        }

        public Map<String, Long> stats() {
            Stats.ByValue s = Lib.INSTANCE.kylinmask_stats(handle);
            Map<String, Long> rules = new LinkedHashMap<>();
            for (int i = 0; i < s.rule_count; i++) {
                Pointer name = s.names.getPointer((long) i * Native.POINTER_SIZE);
                long count = s.counts.getLong((long) i * 8);
                rules.put(name == null ? "" : name.getString(0), count);
            }
            Lib.INSTANCE.kylinmask_free_stats(s);
            return rules;
        }

        public long totalHits() {
            Stats.ByValue s = Lib.INSTANCE.kylinmask_stats(handle);
            long t = s.total;
            Lib.INSTANCE.kylinmask_free_stats(s);
            return t;
        }

        @Override
        @SuppressWarnings("deprecation")
        protected void finalize() {
            if (handle != null) {
                Lib.INSTANCE.kylinmask_destroy(handle);
                handle = null;
            }
        }
    }
}
