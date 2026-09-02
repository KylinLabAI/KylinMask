#include "kylinmask.hpp"
#include <cassert>
#include <iostream>

int main() {
    using namespace kylinmask;

    std::cout << "version: " << Engine::version() << "\n";

    Engine eng;
    assert(eng.mask("电话 13812345678") == "电话 138****5678");
    std::string em = eng.mask("邮箱 a.b@c.com");
    std::cout << "email -> [" << em << "]\n";
    assert(em == "邮箱 a****@c.com");

    auto batch = eng.mask_batch({"13812345678", "13900001111"});
    assert(batch.size() == 2);
    assert(batch[0] == "138****5678");

    // streaming across a chunk boundary
    auto st = eng.stream();
    std::string acc;
    acc += st.push(std::string(200, 'A') + "138");
    acc += st.push("12345678尾");
    acc += st.finish();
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
