#include "kylinmask.hpp"
#include <cassert>
#include <iostream>
#include <string>
#include <vector>

// Cross-language conformance (K8): the canonical fixture set lives in
// test/fixtures/cases.json (source of truth). The cases are embedded here
// because the C++ smoke test has no JSON dependency; keep them in sync.
static void run_conformance_fixtures() {
    struct Case {
        const char *name;
        const char *config; // nullptr = built-in default rules
        const char *input;
        const char *expected;
    };
    const std::vector<Case> cases = {
        {"phone_keep_head_tail", nullptr, "联系 13812345678 或 13900001111", "联系 138****5678 或 139****1111"},
        {"idcard_keep_first6_last4", nullptr, "身份证 11010519900307123X 已验证", "身份证 110105********123X 已验证"},
        {"email_preserve_domain", nullptr, "邮箱 alice.bob@example.com 收到", "邮箱 a****@example.com 收到"},
        {"bankcard_keep_last4", nullptr, "卡号 6217001234567890123 支付", "卡号 621700********90123 支付"},
        {"ip_mask_digits_only", nullptr, "来自 192.168.1.100 的请求", "来自 ***.***.*.*** 的请求"},
        {"combined_phone_email", nullptr, "电话13812345678 邮箱a@b.com", "电话138****5678 邮箱a****@b.com"},
        {"custom_word_rule",
         "{\"include_builtin\":false,\"rules\":[{\"name\":\"word\",\"pattern\":\"SECRET\","
         "\"strategy\":{\"keep_first\":0,\"keep_last\":0,\"mask_char\":\"#\",\"mask_len\":6}}]}",
         "this is SECRET data", "this is ###### data"},
    };
    for (const auto &c : cases) {
        kylinmask::Engine eng(c.config ? c.config : "");
        const std::string got = eng.mask(c.input);
        if (got != c.expected) {
            std::cerr << "conformance FAIL " << c.name << "\n  expected: " << c.expected
                      << "\n  got:      " << got << "\n";
            assert(false);
        }
        std::cout << "conformance PASS " << c.name << "\n";
    }
}

int main() {
    using namespace kylinmask;

    std::cout << "version: " << version() << "\n";

    Engine eng;
    assert(eng.mask("电话 13812345678") == "电话 138****5678");
    std::string em = eng.mask("邮箱 a.b@c.com");
    std::cout << "email -> [" << em << "]\n";
    assert(em == "邮箱 a****@c.com");

    auto batch = eng.mask_batch({"13812345678", "13900001111"});
    assert(batch.size() == 2);
    assert(batch[0] == "138****5678");

    run_conformance_fixtures();


    // streaming across a chunk boundary
    auto st = eng.stream();
    std::string acc;
    acc += st->push(std::string(200, 'A') + "138");
    acc += st->push("12345678尾");
    acc += st->finish();
    assert(acc.find("138****5678") != std::string::npos);
    assert(acc.find("尾") != std::string::npos);

    auto s = eng.stats();
    std::cout << "total hits: " << s.total << "\n";
    for (auto &[name, c] : s.rules) {
        std::cout << "  " << name << ": " << c << "\n";
    }

    // structured (key-based) masking via the logger-v1 deny-list profile
    const char *logger_v1_cfg =
        "{\"include_builtin\":false,"
        "\"structured\":{\"key_denylist\":[\"password\",\"token\","
        "\"authorization\",\"secret\",\"cookie\",\"ssn\",\"id_card\","
        "\"phone\",\"email\",\"api_key\"]}}";
    Engine log_eng(logger_v1_cfg);
    const std::string rec =
        "{\"user\":\"alice\",\"token\":\"ghp_secret99\",\"nested\":{\"phone\":\"13812345678\"}}";
    std::string masked = log_eng.mask_json(rec);
    std::cout << "structured -> " << masked << "\n";
    assert(masked.find("ghp_secret99") == std::string::npos);
    assert(masked.find("13812345678") == std::string::npos);
    assert(masked.find("\"user\":\"alice\"") != std::string::npos);
    assert(masked.find("\"token\":\"***\"") != std::string::npos);
    assert(masked.find("\"phone\":\"***\"") != std::string::npos);
    bool threw = false;
    try {
        log_eng.mask_json("{not json");
    } catch (const std::runtime_error &) {
        threw = true;
    }
    assert(threw);
    // engine WITHOUT structured config: mask_json reports unsupported via null
    // (wrapper throws) — content rules stay available through mask().
    threw = false;
    try {
        eng.mask_json("{\"token\":\"leak\"}");
    } catch (const std::runtime_error &) {
        threw = true;
    }
    assert(threw);
    assert(eng.mask("13812345678") == "138****5678");

    std::cout << "C++ SDK smoke test PASSED\n";
    return 0;
}
