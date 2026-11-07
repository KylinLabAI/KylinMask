// KylinMask Java SDK assertion suite (JUnit 5).
//
// Exercises the published JNA facade plus the public `KylinMask.Lib` C-ABI
// surface for numeric error codes. Requires the native core; Gradle sets
// jna.library.path from -PkylinmaskLibDir / KYLINMASK_LIB_DIR (see build.gradle.kts).
package ai.kylinlab.kylinmask;

import com.sun.jna.Pointer;
import com.sun.jna.ptr.IntByReference;
import org.junit.jupiter.api.Test;

import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class KylinMaskTest {

    private static final String LITE = "{\"version\":1,\"include_builtin\":false,\"rules\":["
            + "{\"name\":\"phone\",\"enabled\":true,\"pattern\":\"1[3-9][0-9]{9}\","
            + "\"strategy\":{\"keep_first\":3,\"keep_last\":4,\"mask_char\":\"*\",\"mask_len\":4}},"
            + "{\"name\":\"email\",\"enabled\":true,"
            + "\"pattern\":\"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\\\.[A-Za-z]{2,}\","
            + "\"strategy\":{\"keep_first\":1,\"keep_last\":0,\"mask_char\":\"*\","
            + "\"mask_len\":4,\"preserve_from\":\"@\"}}]}";

    private static final String LOGGER = "{\"version\":1,\"include_builtin\":false,\"rules\":[],"
            + "\"structured\":{\"key_denylist\":[\"password\",\"token\",\"authorization\","
            + "\"secret\",\"cookie\",\"ssn\",\"id_card\",\"phone\",\"email\",\"api_key\"],"
            + "\"value_mask\":\"***\",\"max_depth\":64}}";

    private static KylinMask.Engine engine(String config) {
        return new KylinMask.Engine(config);
    }

    @Test
    void versionIsSemver() {
        assertEquals("kylinmask/0.1.0", KylinMask.version());
    }

    @Test
    void defaultConfigRoundTrips() {
        String cfg = KylinMask.defaultConfig();
        assertTrue(cfg.contains("\"include_builtin\": true"));
        KylinMask.Engine e = engine(cfg);
        assertEquals("138****5678", e.mask("13812345678"));
        e.destroy();
    }

    @Test
    void builtinRulesMaskPii() {
        KylinMask.Engine e = engine(null);
        assertEquals("联系 138****5678 或 139****1111", e.mask("联系 13812345678 或 13900001111"));
        assertEquals("身份证 110105********123X 已验证", e.mask("身份证 11010519900307123X 已验证"));
        assertEquals("邮箱 a****@example.com 收到", e.mask("邮箱 alice.bob@example.com 收到"));
        assertEquals("卡号 621700********90123 支付", e.mask("卡号 6217001234567890123 支付"));
        assertEquals("来自 ***.***.*.*** 的请求", e.mask("来自 192.168.1.100 的请求"));
        assertEquals("hello world", e.mask("hello world"));
        e.destroy();
    }

    @Test
    void utf8ByteSemanticsPreserveEmoji() {
        KylinMask.Engine e = engine(null);
        assertEquals("前缀🙂 联系138****5678 后缀", e.mask("前缀🙂 联系13812345678 后缀"));
        e.destroy();
    }

    @Test
    void liteProfileHasNoIpRule() {
        KylinMask.Engine e = engine(LITE);
        assertEquals("电话138****5678 邮箱a****@b.com 来自192.168.1.100",
                e.mask("电话13812345678 邮箱a@b.com 来自192.168.1.100"));
        e.destroy();
    }

    @Test
    void customWordRule() {
        String cfg = "{\"include_builtin\":false,\"rules\":[{\"name\":\"word\","
                + "\"pattern\":\"SECRET\",\"strategy\":{\"keep_first\":0,\"keep_last\":0,"
                + "\"mask_char\":\"#\",\"mask_len\":6}}]}";
        KylinMask.Engine e = engine(cfg);
        assertEquals("this is ###### data", e.mask("this is SECRET data"));
        e.destroy();
    }

    @Test
    void malformedConfigReturnsCodeTwo() {
        IntByReference err = new IntByReference(0);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create("{".getBytes(StandardCharsets.UTF_8), 1, err);
        assertNull(h);
        assertEquals(2, err.getValue());
    }

    @Test
    void invalidRegexReturnsCodeThree() {
        String cfg = "{\"include_builtin\":false,\"rules\":[{\"name\":\"broken\",\"pattern\":\"(\"}]}";
        byte[] bytes = cfg.getBytes(StandardCharsets.UTF_8);
        IntByReference err = new IntByReference(0);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create(bytes, bytes.length, err);
        assertNull(h);
        assertEquals(3, err.getValue());
    }

    @Test
    void structuredJsonMasksDeniedKeysAndSorts() {
        KylinMask.Engine e = engine(LOGGER);
        assertEquals("{\"n\":1,\"token\":\"***\",\"user\":\"alice\"}",
                e.maskJson("{\"user\":\"alice\",\"token\":\"abc\",\"n\":1}"));
        assertEquals("{\"API_KEY\":\"***\",\"a\":{\"password\":\"***\"},\"l\":[{\"api_key\":\"***\"}]}",
                e.maskJson("{\"a\":{\"password\":\"p\"},\"l\":[{\"api_key\":\"k\"}],\"API_KEY\":\"z\"}"));
        e.destroy();
    }

    @Test
    void structuredMaxDepthOneMasksTopLevelOnly() {
        String cfg = LOGGER.replace("\"max_depth\":64", "\"max_depth\":1");
        KylinMask.Engine e = engine(cfg);
        assertEquals("{\"a\":{\"b\":{\"token\":\"t\"}},\"token\":\"***\"}",
                e.maskJson("{\"token\":\"t\",\"a\":{\"b\":{\"token\":\"t\"}}}"));
        e.destroy();
    }

    @Test
    void maskJsonWithoutStructuredConfigReturnsCodeFive() {
        IntByReference createErr = new IntByReference(0);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create(null, 0, createErr);
        assertNotNull(h);
        byte[] data = "{\"token\":\"abc\"}".getBytes(StandardCharsets.UTF_8);
        IntByReference err = new IntByReference(0);
        Pointer out = KylinMask.Lib.INSTANCE.kylinmask_mask_json(h, data, data.length, err);
        assertNull(out);
        assertEquals(5, err.getValue());
        KylinMask.Lib.INSTANCE.kylinmask_destroy(h);
    }

    @Test
    void maskJsonInvalidInputReturnsCodeOne() {
        byte[] cfg = LOGGER.getBytes(StandardCharsets.UTF_8);
        IntByReference createErr = new IntByReference(0);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create(cfg, cfg.length, createErr);
        assertNotNull(h);
        byte[] data = "not json".getBytes(StandardCharsets.UTF_8);
        IntByReference err = new IntByReference(0);
        Pointer out = KylinMask.Lib.INSTANCE.kylinmask_mask_json(h, data, data.length, err);
        assertNull(out);
        assertEquals(1, err.getValue());
        KylinMask.Lib.INSTANCE.kylinmask_destroy(h);
    }

    @Test
    void structuredMaskWithoutConfigThrowsFromFacade() {
        KylinMask.Engine e = engine(null);
        assertThrows(KylinMask.KylinMaskError.class, () -> e.maskJson("{\"token\":\"abc\"}"));
        e.destroy();
    }

    @Test
    void batchPreservesOrderAndHandlesEmpty() {
        KylinMask.Engine e = engine(null);
        assertEquals("138****5678\u001fa****@b.com\u001fhello",
                String.join("\u001f", e.maskBatch(Arrays.asList("13812345678", "a@b.com", "hello"))));
        assertTrue(e.maskBatch(List.of()).isEmpty());
        e.destroy();
    }

    @Test
    void streamHandlesOverlapAndLatePush() {
        KylinMask.Engine e = engine(null);
        KylinMask.Stream s = e.stream();
        String out = s.push("联系 13812") + s.push("345678 或 13900001111") + s.finish();
        assertEquals("联系 138****5678 或 139****1111", out);
        KylinMask.Stream late = e.stream();
        late.finish();
        assertEquals("138****5678", late.push("13812345678"));
        e.destroy();
    }

    @Test
    void statsAreFreshThenCumulative() {
        KylinMask.Engine e = engine(null);
        assertEquals(0, e.totalHits());
        e.mask("13812345678");
        assertEquals(1, e.totalHits());
        e.mask("a@b.com");
        assertEquals(2, e.totalHits());
        e.destroy();
    }

    @Test
    void enginesShareNoState() {
        KylinMask.Engine pii = engine(null);
        KylinMask.Engine logger = engine(LOGGER);
        assertEquals("联系 138****5678", pii.mask("联系 13812345678"));
        assertEquals("联系 13812345678", logger.mask("联系 13812345678"));
        assertEquals(1, pii.totalHits());
        assertEquals(0, logger.totalHits());
        pii.destroy();
        logger.destroy();
    }

    @Test
    void rawInvalidUtf8AndNulAreRejected() {
        IntByReference createErr = new IntByReference(0);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create(null, 0, createErr);
        assertNotNull(h);
        byte[] badUtf8 = {(byte) 0xC3, (byte) 0x28};
        IntByReference e1 = new IntByReference(0);
        assertNull(KylinMask.Lib.INSTANCE.kylinmask_mask_text(h, badUtf8, badUtf8.length, e1));
        assertEquals(1, e1.getValue());
        byte[] withNul = "13812345678\u0000".getBytes(StandardCharsets.UTF_8);
        IntByReference e2 = new IntByReference(0);
        assertNull(KylinMask.Lib.INSTANCE.kylinmask_mask_text(h, withNul, withNul.length, e2));
        assertEquals(6, e2.getValue());
        KylinMask.Lib.INSTANCE.kylinmask_destroy(h);
    }

    @Test
    void concurrentEnginesAreIndependent() throws InterruptedException {
        int threads = 4;
        int perThread = 500;
        AtomicInteger failures = new AtomicInteger();
        Thread[] pool = new Thread[threads];
        for (int t = 0; t < threads; t++) {
            pool[t] = new Thread(() -> {
                KylinMask.Engine e = engine(null);
                for (int i = 0; i < perThread; i++) {
                    if (!"138****5678".equals(e.mask("13812345678"))) failures.incrementAndGet();
                }
                e.destroy();
            });
            pool[t].start();
        }
        for (Thread thread : pool) thread.join();
        assertEquals(0, failures.get());
    }

    @Test
    void destroyIsIdempotent() {
        KylinMask.Engine e = engine(null);
        e.destroy();
        e.destroy();
        assertFalse(e.toString().isEmpty());
    }
}
