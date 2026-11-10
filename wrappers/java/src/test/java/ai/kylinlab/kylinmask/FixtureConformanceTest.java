// FixtureConformanceTest — fixture-driven conformance for the Java entry
// point, folded into the offline gate by test/tools/conformance.py.
//
// The canonical fixture set lives in test/fixtures/cases.json (source of
// truth). The Java surface has no JSON dependency (JNA only), so the cases are
// EMBEDDED COPIES here — the same accepted pattern as the C++ suite. Every
// value below must equal the fixture case of the same name; regenerate this
// file whenever test/fixtures/cases.json changes (API, case-set and golden
// updates land together). Cross-language output is byte-identical per case.
package ai.kylinlab.kylinmask;

import com.sun.jna.Pointer;
import com.sun.jna.ptr.IntByReference;
import org.junit.jupiter.api.Test;

import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

class FixtureConformanceTest {

    private static final String JSON_STRUCTURED_DENY_TOKEN_CONFIG =
            "{\"version\":1,\"include_builtin\":false,\"rules\":[],"
            + "\"structured\":{\"key_denylist\":[\"token\"],\"value_mask\":\"***\","
            + "\"max_depth\":1}}";

    private static final String WORD_RULE_CONFIG =
            "{\"include_builtin\":false,\"rules\":[{\"name\":\"word\","
            + "\"pattern\":\"SECRET\",\"strategy\":{\"keep_first\":0,\"keep_last\":0,"
            + "\"mask_char\":\"#\",\"mask_len\":6}}]}";

    // ── mask ──────────────────────────────────────────────────────────────────

    @Test
    void phone_keep_head_tail() {
        assertMask(null, "联系 13812345678 或 13900001111", "联系 138****5678 或 139****1111");
    }

    @Test
    void idcard_keep_first6_last4() {
        assertMask(null, "身份证 11010519900307123X 已验证", "身份证 110105********123X 已验证");
    }

    @Test
    void email_preserve_domain() {
        assertMask(null, "邮箱 alice.bob@example.com 收到", "邮箱 a****@example.com 收到");
    }

    @Test
    void bankcard_keep_last4() {
        assertMask(null, "卡号 6217001234567890123 支付", "卡号 621700********90123 支付");
    }

    @Test
    void ip_mask_digits_only() {
        assertMask(null, "来自 192.168.1.100 的请求", "来自 ***.***.*.*** 的请求");
    }

    @Test
    void combined_phone_email() {
        assertMask(null, "电话13812345678 邮箱a@b.com", "电话138****5678 邮箱a****@b.com");
    }

    @Test
    void custom_word_rule() {
        assertMask(WORD_RULE_CONFIG, "this is SECRET data", "this is ###### data");
    }

    // ── batch ─────────────────────────────────────────────────────────────────

    @Test
    void batch_mixed_default() {
        KylinMask.Engine e = new KylinMask.Engine(null);
        List<String> out = e.maskBatch(Arrays.asList(
                "13812345678", "邮箱a@b.com", "no secrets here"));
        assertEquals(Arrays.asList("138****5678", "邮箱a****@b.com", "no secrets here"), out);
        e.destroy();
    }

    // ── stream ────────────────────────────────────────────────────────────────

    @Test
    void stream_split_mid_match() {
        KylinMask.Engine e = new KylinMask.Engine(null);
        KylinMask.Stream s = e.stream();
        StringBuilder acc = new StringBuilder();
        acc.append(s.push("联系 138"));
        acc.append(s.push("12345678 或 139"));
        acc.append(s.push("00001111"));
        acc.append(s.finish());
        assertEquals("联系 138****5678 或 139****1111", acc.toString());
        e.destroy();
    }

    // ── stats ─────────────────────────────────────────────────────────────────

    @Test
    void stats_mixed_hits() {
        KylinMask.Engine e = new KylinMask.Engine(null);
        e.mask("电话13812345678");
        e.mask("邮箱a@b.com");
        e.mask("13812345678");
        Map<String, Long> rules = new LinkedHashMap<>();
        rules.put("phone", 2L);
        rules.put("idcard", 0L);
        rules.put("email", 1L);
        rules.put("bankcard", 0L);
        rules.put("ip", 0L);
        assertEquals(3L, e.totalHits());
        for (Map.Entry<String, Long> rule : rules.entrySet()) {
            assertEquals(rule.getValue(), e.stats().get(rule.getKey()),
                    "rule " + rule.getKey());
        }
        e.destroy();
    }

    // ── json (structured) ─────────────────────────────────────────────────────

    @Test
    void json_structured_deny_token() {
        KylinMask.Engine e = new KylinMask.Engine(JSON_STRUCTURED_DENY_TOKEN_CONFIG);
        assertEquals("{\"a\":{\"b\":{\"token\":\"t\"}},\"token\":\"***\"}",
                e.maskJson("{\"token\":\"t\",\"a\":{\"b\":{\"token\":\"t\"}}}"));
        e.destroy();
    }

    // ── error (raw C-ABI err out-param, like the other full-surface runners) ──

    @Test
    void error_create_malformed() {
        byte[] cfg = "{".getBytes(StandardCharsets.UTF_8);
        IntByReference err = new IntByReference(-1);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create(cfg, cfg.length, err);
        assertTrue(h == null, "engine create must fail");
        assertTrue(err.getValue() >= 0, "the C-ABI must set the err out-param");
        assertEquals(2, err.getValue());
    }

    @Test
    void error_mask_json_no_structured() {
        Pointer h = createDefaultEngine();
        byte[] input = "{\"token\":\"abc\"}".getBytes(StandardCharsets.UTF_8);
        IntByReference err = new IntByReference(-1);
        Pointer out = KylinMask.Lib.INSTANCE.kylinmask_mask_json(h, input, input.length, err);
        assertTrue(out == null, "mask_json without a structured config must fail");
        assertEquals(5, err.getValue());
        KylinMask.Lib.INSTANCE.kylinmask_destroy(h);
    }

    @Test
    void error_mask_json_invalid() {
        byte[] cfg = JSON_STRUCTURED_DENY_TOKEN_CONFIG.getBytes(StandardCharsets.UTF_8);
        IntByReference createErr = new IntByReference(-1);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create(cfg, cfg.length, createErr);
        assertNotNull(h, "structured engine must create");
        byte[] input = "{not-json".getBytes(StandardCharsets.UTF_8);
        IntByReference err = new IntByReference(-1);
        Pointer out = KylinMask.Lib.INSTANCE.kylinmask_mask_json(h, input, input.length, err);
        assertTrue(out == null, "mask_json with invalid JSON must fail");
        assertEquals(1, err.getValue());
        KylinMask.Lib.INSTANCE.kylinmask_destroy(h);
    }

    // ── helpers ───────────────────────────────────────────────────────────────

    private static Pointer createDefaultEngine() {
        IntByReference err = new IntByReference(-1);
        Pointer h = KylinMask.Lib.INSTANCE.kylinmask_create(null, 0, err);
        assertNotNull(h, "default engine must create");
        return h;
    }

    private static void assertMask(String config, String input, String expected) {
        KylinMask.Engine e = new KylinMask.Engine(config);
        assertEquals(expected, e.mask(input));
        e.destroy();
    }
}
