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

    std::cout << "C++ SDK smoke test PASSED\n";
    return 0;
}
