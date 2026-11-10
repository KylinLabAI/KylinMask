// main.cpp — cpp_with_core example: link the prebuilt libkylinmask staged in
// build/<platform>/<config>/stage by scripts/package.py.
//
// Demonstrates the prebuilt-library path: include <kylinmask.h>, call
// kylinmask_create / kylinmask_mask_text / kylinmask_mask_batch, and free
// every returned allocation with the matching kylinmask_free_* function.
//
// Build against build/<platform>/<config>/stage (see README.md):
//   g++ main.cpp -o cpp_with_core \
//     -I../../build/<platform>/<config>/stage/include \
//     -L../../build/<platform>/<config>/stage/lib -lkylinmask
//
// Usage:
//   ./cpp_with_core
#include <cstdio>
#include <cstring>

#include <kylinmask.h>

namespace {
bool expect_eq(const char* got, const char* want) {
    if (std::strcmp(got, want) == 0) return true;
    std::fprintf(stderr, "error: expected \"%s\", got \"%s\"\n", want, got);
    return false;
}
}  // namespace

int main() {
    std::printf("version: %s\n", kylinmask_version());

    KylinMaskEngine* e = kylinmask_create(nullptr, 0, nullptr);
    if (!e) {
        std::fprintf(stderr, "error: kylinmask_create failed\n");
        return 1;
    }

    // Single-text mask.
    const char* sample = "联系 13812345678 或 13900001111";
    char* out = kylinmask_mask_text(e, sample, std::strlen(sample), nullptr);
    if (!out) {
        std::fprintf(stderr, "error: kylinmask_mask_text failed\n");
        kylinmask_destroy(e);
        return 1;
    }
    std::printf("%s\n", out);
    const bool ok = expect_eq(out, "联系 138****5678 或 139****1111");
    kylinmask_free_string(out);
    if (!ok) {
        kylinmask_destroy(e);
        return 1;
    }

    // Batch mask. `lens` is REQUIRED (no NUL-terminated fallback) — measure
    // each element in bytes.
    const char* texts[] = {"邮箱 a.b@c.com", "卡号 6217001234567890123"};
    const size_t lens[] = {std::strlen(texts[0]), std::strlen(texts[1])};
    KylinMaskStringArray arr = kylinmask_mask_batch(e, texts, lens, 2, nullptr);
    if (arr.len != 2) {
        std::fprintf(stderr, "error: mask_batch returned %zu results\n", arr.len);
        kylinmask_destroy(e);
        return 1;
    }
    for (size_t i = 0; i < arr.len; ++i) {
        std::printf("%s\n", arr.data[i]);
    }
    kylinmask_free_string_array(&arr);

    kylinmask_destroy(e);
    std::printf("cpp_with_core demo PASSED\n");
    return 0;
}
