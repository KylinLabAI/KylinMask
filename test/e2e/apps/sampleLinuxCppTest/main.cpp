/*
 * main.cpp — sampleLinuxCppTest (cell P3, linux-x64): consumer E2E over the
 * published C ABI.
 *
 * Strict external consumer of the kyart-restored published SDK: the only SDK
 * surfaces used are the vendor header (test/e2e/vendor/kylinmask/include/
 * kylinmask.h, provided at compile time via -I) and the vendor shared library
 * (lib/linux-x64/libkylinmask.so, linked + resolved via rpath $ORIGIN).
 * The repo's core/, wrappers/ and build/ trees are never referenced.
 *
 * Expected values are the fixed literals in the shared case set
 * (test/e2e/cases/v1.json, passed via --cases); this app never recomputes
 * them — it dispatches each case id to the public C API and compares.
 *
 * CLI:
 *   ./sample --cases <cases/v1.json> --out <result.json> --report <env-report.json>
 *            [--negative-missing-lib]
 * Exit codes: 0 all pass, 1 functional/conformance failure, 2 environment/setup.
 */

#include "kylinmask.h"

#include <dlfcn.h>
#include <sys/utsname.h>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

namespace {

// ---------------------------------------------------------- minimal JSON read
// RFC 8259 subset sufficient for cases/v1.json: objects, arrays, strings
// (with \uXXXX escapes and surrogate pairs), numbers, booleans, null.

struct JVal {
    enum Kind { Str, Num, Bool, Null, Arr, Obj } kind = Null;
    std::string s;
    double num = 0.0;
    bool b = false;
    std::vector<JVal> arr;
    std::vector<std::pair<std::string, JVal>> obj;

    const JVal* find(const char* key) const {
        if (kind != Obj) return nullptr;
        for (const auto& kv : obj)
            if (kv.first == key) return &kv.second;
        return nullptr;
    }
};

class JsonParser {
public:
    explicit JsonParser(const std::string& text) : src_(text) {}

    bool parse(JVal& out) {
        i_ = 0;
        out = value();
        if (!ok_) return false;
        skipWs();
        return i_ == src_.size();
    }

    bool ok() const { return ok_; }
    const std::string& error() const { return err_; }

private:
    const std::string& src_;
    size_t i_ = 0;
    bool ok_ = true;
    std::string err_;

    void fail(const std::string& m) {
        if (ok_) {
            ok_ = false;
            err_ = m;
        }
    }
    void skipWs() {
        while (i_ < src_.size()) {
            char c = src_[i_];
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r') i_++;
            else break;
        }
    }
    char peek() {
        if (i_ >= src_.size()) {
            fail("unexpected end of input");
            return '\0';
        }
        return src_[i_];
    }
    void expect(char c) {
        if (!ok_) return;
        if (i_ >= src_.size() || src_[i_] != c) {
            fail(std::string("expected '") + c + "'");
            return;
        }
        i_++;
    }
    void literal(const char* w) {
        size_t n = std::strlen(w);
        if (src_.compare(i_, n, w) != 0) fail(std::string("expected ") + w);
        else i_ += n;
    }

    JVal value() {
        JVal v;
        if (!ok_) return v;
        skipWs();
        char c = peek();
        if (!ok_) return v;
        if (c == '{') return object();
        if (c == '[') return array();
        if (c == '"') {
            v.kind = JVal::Str;
            v.s = stringLit();
            return v;
        }
        if (c == 't') { literal("true"); v.kind = JVal::Bool; v.b = true; return v; }
        if (c == 'f') { literal("false"); v.kind = JVal::Bool; v.b = false; return v; }
        if (c == 'n') { literal("null"); v.kind = JVal::Null; return v; }
        return number();
    }

    JVal array() {
        JVal v;
        v.kind = JVal::Arr;
        expect('[');
        skipWs();
        if (ok_ && i_ < src_.size() && src_[i_] == ']') {
            i_++;
            return v;
        }
        while (ok_) {
            v.arr.push_back(value());
            if (!ok_) break;
            skipWs();
            char c = peek();
            if (!ok_) break;
            if (c == ',') { i_++; continue; }
            if (c == ']') { i_++; break; }
            fail("expected ',' or ']' in array");
        }
        return v;
    }

    JVal object() {
        JVal v;
        v.kind = JVal::Obj;
        expect('{');
        skipWs();
        if (ok_ && i_ < src_.size() && src_[i_] == '}') {
            i_++;
            return v;
        }
        while (ok_) {
            skipWs();
            if (peek() != '"') {
                if (ok_) fail("expected object key");
                break;
            }
            std::string key = stringLit();
            if (!ok_) break;
            skipWs();
            expect(':');
            if (!ok_) break;
            JVal val = value();
            if (!ok_) break;
            v.obj.emplace_back(std::move(key), std::move(val));
            skipWs();
            char c = peek();
            if (!ok_) break;
            if (c == ',') { i_++; continue; }
            if (c == '}') { i_++; break; }
            fail("expected ',' or '}' in object");
        }
        return v;
    }

    unsigned hex4() {
        if (i_ + 4 > src_.size()) {
            fail("bad \\u escape");
            return 0;
        }
        unsigned v = 0;
        for (int k = 0; k < 4; k++) {
            char h = src_[i_++];
            v <<= 4;
            if (h >= '0' && h <= '9') v |= static_cast<unsigned>(h - '0');
            else if (h >= 'a' && h <= 'f') v |= static_cast<unsigned>(h - 'a' + 10);
            else if (h >= 'A' && h <= 'F') v |= static_cast<unsigned>(h - 'A' + 10);
            else {
                fail("bad \\u escape");
                return 0;
            }
        }
        return v;
    }

    static void appendUtf8(std::string& out, unsigned cp) {
        if (cp < 0x80) {
            out += static_cast<char>(cp);
        } else if (cp < 0x800) {
            out += static_cast<char>(0xC0 | (cp >> 6));
            out += static_cast<char>(0x80 | (cp & 0x3F));
        } else if (cp < 0x10000) {
            out += static_cast<char>(0xE0 | (cp >> 12));
            out += static_cast<char>(0x80 | ((cp >> 6) & 0x3F));
            out += static_cast<char>(0x80 | (cp & 0x3F));
        } else {
            out += static_cast<char>(0xF0 | (cp >> 18));
            out += static_cast<char>(0x80 | ((cp >> 12) & 0x3F));
            out += static_cast<char>(0x80 | ((cp >> 6) & 0x3F));
            out += static_cast<char>(0x80 | (cp & 0x3F));
        }
    }

    std::string stringLit() {
        std::string out;
        expect('"');
        while (ok_) {
            if (i_ >= src_.size()) {
                fail("unterminated string");
                break;
            }
            char c = src_[i_++];
            if (c == '"') break;
            if (c != '\\') {
                out += c;
                continue;
            }
            if (i_ >= src_.size()) {
                fail("bad escape");
                break;
            }
            char e = src_[i_++];
            switch (e) {
                case '"': out += '"'; break;
                case '\\': out += '\\'; break;
                case '/': out += '/'; break;
                case 'b': out += '\b'; break;
                case 'f': out += '\f'; break;
                case 'n': out += '\n'; break;
                case 'r': out += '\r'; break;
                case 't': out += '\t'; break;
                case 'u': {
                    unsigned cp = hex4();
                    if (!ok_) break;
                    if (cp >= 0xD800 && cp <= 0xDBFF) {
                        if (i_ + 1 < src_.size() && src_[i_] == '\\' && src_[i_ + 1] == 'u') {
                            i_ += 2;
                            unsigned lo = hex4();
                            if (!ok_) break;
                            if (lo >= 0xDC00 && lo <= 0xDFFF)
                                cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                            else
                                fail("invalid low surrogate");
                        } else {
                            fail("lone high surrogate");
                        }
                    } else if (cp >= 0xDC00 && cp <= 0xDFFF) {
                        fail("lone low surrogate");
                    }
                    if (!ok_) break;
                    appendUtf8(out, cp);
                    break;
                }
                default: fail("bad escape"); break;
            }
        }
        return out;
    }

    JVal number() {
        JVal v;
        v.kind = JVal::Num;
        size_t start = i_;
        if (i_ < src_.size() && (src_[i_] == '-' || src_[i_] == '+')) i_++;
        while (i_ < src_.size()) {
            char c = src_[i_];
            if ((c >= '0' && c <= '9') || c == '.' || c == 'e' || c == 'E' ||
                c == '+' || c == '-')
                i_++;
            else
                break;
        }
        if (i_ == start) {
            fail("invalid number");
            return v;
        }
        v.num = std::strtod(src_.c_str() + start, nullptr);
        return v;
    }
};

// ----------------------------------------------------------- minimal JSON write
// Canonical payload: UTF-8, sorted keys, compact separators. Non-ASCII UTF-8
// passes through raw; control characters are escaped. The comparator
// re-serializes, so only the values must be right.

std::string jsonEscape(const std::string& s) {
    std::string out;
    out.reserve(s.size() + 8);
    for (unsigned char c : s) {
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b"; break;
            case '\f': out += "\\f"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20) {
                    char buf[8];
                    std::snprintf(buf, sizeof(buf), "\\u%04x", c);
                    out += buf;
                } else {
                    out += static_cast<char>(c);
                }
        }
    }
    return out;
}

bool writeFile(const std::string& path, const std::string& content) {
    std::ofstream f(path, std::ios::binary | std::ios::trunc);
    if (!f) return false;
    f << content;
    return f.good();
}

bool readFile(const std::string& path, std::string& out) {
    std::ifstream f(path, std::ios::binary);
    if (!f) return false;
    std::ostringstream ss;
    ss << f.rdbuf();
    out = ss.str();
    return true;
}

// ------------------------------------------------------------------ helpers

std::string hostPlatform() {
    utsname u;
    if (uname(&u) != 0) return "unknown";
    std::string os = std::string(u.sysname) == "Darwin" ? "darwin" : "linux";
    std::string m = u.machine;
    std::string arch = (m == "x86_64") ? "x64" : (m == "arm64" || m == "aarch64") ? "arm64" : m;
    return os + "-" + arch;
}

// The vendor root: $VENDOR_DIR when the harness provides it, else the suite
// layout relative to the app dir (run.py always executes ./sample with
// cwd = this app dir).
std::string vendorRoot() {
    if (const char* v = std::getenv("VENDOR_DIR")) return v;
    return "../../vendor/kylinmask";
}

struct Expected {
    std::string value;
    long code = 0;
};

bool expectedOf(const JVal& c, Expected& e) {
    const JVal* ex = c.find("expected");
    if (!ex || ex->kind != JVal::Obj) return false;
    const JVal* v = ex->find("value");
    const JVal* code = ex->find("error_code");
    if (!v || v->kind != JVal::Str || !code || code->kind != JVal::Num) return false;
    e.value = v->s;
    e.code = static_cast<long>(code->num);
    return true;
}

// RAII over the default (built-in rules) engine.
struct Engine {
    KylinMaskEngine* e;
    explicit Engine(int32_t* err) : e(kylinmask_create(nullptr, 0, err)) {}
    ~Engine() {
        if (e) kylinmask_destroy(e);
    }
    Engine(const Engine&) = delete;
    Engine& operator=(const Engine&) = delete;
};

struct Outcome {
    std::string id;
    bool ok = false;
    long error_code = 0;
    std::string value;
};

// -------------------------------------------------------------- case runners

Outcome c01(const Expected& exp) {
    Outcome o;
    o.id = "C01";
    int32_t err = 0;
    Engine eng(&err);
    if (!eng.e) {
        o.error_code = err;
        return o;  // ok=false, value=""
    }
    const char* ver = kylinmask_version();
    o.value = ver ? ver : "";
    const char* le = kylinmask_last_error();
    bool lastErrorEmpty = le != nullptr && std::string(le).empty();
    o.ok = err == exp.code && lastErrorEmpty && o.value == exp.value;
    o.error_code = err;
    return o;
}

Outcome maskTextCase(const char* id, const std::string& input, const Expected& exp) {
    Outcome o;
    o.id = id;
    int32_t err = 0;
    Engine eng(&err);
    if (!eng.e) {
        o.error_code = err;
        return o;
    }
    char* r = kylinmask_mask_text(eng.e, input.data(), input.size(), &err);
    if (r) {
        o.value = r;
        kylinmask_free_string(r);
    }
    o.error_code = err;
    o.ok = r != nullptr && err == exp.code && o.value == exp.value;
    return o;
}

Outcome c04(const JVal& c, char sep, const Expected& exp) {
    Outcome o;
    o.id = "C04";
    const JVal* in = c.find("input");
    if (!in || in->kind != JVal::Arr) return o;
    std::vector<const char*> texts;
    std::vector<size_t> lens;
    for (const JVal& el : in->arr) {
        if (el.kind != JVal::Str) return o;
        texts.push_back(el.s.c_str());
        lens.push_back(el.s.size());
    }
    int32_t err = 0;
    Engine eng(&err);
    if (!eng.e) {
        o.error_code = err;
        return o;
    }
    KylinMaskStringArray arr =
        kylinmask_mask_batch(eng.e, texts.data(), lens.data(), texts.size(), &err);
    bool joinOk = false;
    if (err == 0) {
        std::string joined;
        for (size_t i = 0; i < arr.len; i++) {
            if (i > 0) joined += sep;
            joined += arr.data && arr.data[i] ? std::string(arr.data[i]) : std::string();
        }
        o.value = joined;
        joinOk = true;
    }
    kylinmask_free_string_array(&arr);
    o.error_code = err;
    o.ok = joinOk && err == exp.code && o.value == exp.value;
    return o;
}

Outcome c05(const std::string& input, const Expected& exp) {
    Outcome o;
    o.id = "C05";
    int32_t err = 0;
    Engine eng(&err);
    if (!eng.e) {
        o.error_code = err;
        return o;
    }
    char* r = kylinmask_mask_json(eng.e, input.data(), input.size(), &err);
    const char* le = kylinmask_last_error();
    bool lastErrorNonEmpty = le != nullptr && !std::string(le).empty();
    if (r != nullptr) {
        // Unexpected success on a default (non-structured) engine — functional
        // failure (no fallback).
        o.value = r;
        kylinmask_free_string(r);
        o.error_code = err;
        return o;
    }
    // Guards: documented error code, non-empty last error, engine still usable.
    char* follow = kylinmask_mask_text(eng.e, "13812345678", 11, nullptr);
    bool usable = follow != nullptr;
    if (follow) kylinmask_free_string(follow);
    o.value = std::to_string(static_cast<long>(err));
    o.error_code = err;
    o.ok = err == exp.code && lastErrorNonEmpty && usable && o.value == exp.value;
    return o;
}

Outcome c06(const std::string& input, const Expected& exp) {
    Outcome o;
    o.id = "C06";
    int done = 0;
    for (int i = 0; i < 100; i++) {
        int32_t err = 0;
        Engine eng(&err);
        if (!eng.e) break;
        char* r = kylinmask_mask_text(eng.e, input.data(), input.size(), nullptr);
        if (!r) break;
        kylinmask_free_string(r);
        done++;
    }
    o.value = std::to_string(done);
    o.ok = done == 100 && o.value == exp.value && exp.code == 0;
    return o;
}

// ------------------------------------------------------------ report writing

void writeReport(const std::string& path, bool nativeLoaded, const std::string& resolvedVersion) {
    std::string j = "{\"binding\":\"c-abi\",\"device\":null,\"language\":\"c/c++\",\"native_loaded\":";
    j += nativeLoaded ? "true" : "false";
    j += ",\"platform\":\"" + jsonEscape(hostPlatform()) + "\"";
    j += ",\"product\":\"kylinmask\"";
    j += ",\"resolved_version\":\"" + jsonEscape(resolvedVersion) + "\"";
    j += ",\"runner\":\"cli\"";
    j += ",\"sdk_version\":\"v0.1.0-rc4\"}";
    writeFile(path, j);
}

std::string resultsPayload(const std::vector<Outcome>& results) {
    std::string j = "{\"results\":[";
    bool first = true;
    for (const Outcome& r : results) {
        if (!first) j += ",";
        first = false;
        j += "{\"case_id\":\"" + jsonEscape(r.id) + "\"";
        j += ",\"error_code\":" + std::to_string(r.error_code);
        j += ",\"ok\":";
        j += r.ok ? "true" : "false";
        j += ",\"value\":\"" + jsonEscape(r.value) + "\"}";
    }
    j += "]}";
    return j;
}

// ------------------------------------------------------------------- main

int run(int argc, char** argv) {
    std::string casesPath, outPath, reportPath;
    bool negative = false;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--cases" && i + 1 < argc) casesPath = argv[++i];
        else if (a == "--out" && i + 1 < argc) outPath = argv[++i];
        else if (a == "--report" && i + 1 < argc) reportPath = argv[++i];
        else if (a == "--negative-missing-lib") negative = true;
        else {
            std::fprintf(stderr,
                         "usage: %s --cases <v1.json> --out <result.json> "
                         "--report <env-report.json> [--negative-missing-lib]\n",
                         argv[0]);
            return 2;
        }
    }
    if (casesPath.empty() || outPath.empty() || reportPath.empty()) {
        std::fprintf(stderr, "missing --cases/--out/--report\n");
        return 2;
    }

    // C08 no-fallback negative: point library resolution at a nonexistent
    // path under the vendor lib dir for this host; a hard load error is the
    // expected outcome. Any success is a functional failure. The case ids in
    // this mode come from the case set (mode "negative-missing-lib").
    if (negative) {
        std::string text;
        if (!readFile(casesPath, text)) {
            std::fprintf(stderr, "cannot read cases file %s\n", casesPath.c_str());
            return 2;
        }
        JVal root;
        JsonParser parser(text);
        if (!parser.parse(root) || root.kind != JVal::Obj) {
            std::fprintf(stderr, "cases file %s is not valid JSON: %s\n", casesPath.c_str(),
                         parser.error().c_str());
            return 2;
        }
        const JVal* cases = root.find("cases");
        if (!cases || cases->kind != JVal::Arr) {
            std::fprintf(stderr, "cases file has no cases array\n");
            return 2;
        }
        std::vector<Outcome> results;
        for (const JVal& c : cases->arr) {
            const JVal* id = c.find("id");
            const JVal* mode = c.find("mode");
            if (!id || id->kind != JVal::Str || !mode || mode->kind != JVal::Str) continue;
            if (mode->s != "negative-missing-lib") continue;
            std::string missing = vendorRoot() + "/lib/" + hostPlatform() + "/does-not-exist.so";
            void* h = dlopen(missing.c_str(), RTLD_NOW);
            Outcome o;
            o.id = id->s;
            o.ok = h == nullptr;
            o.value = h == nullptr ? "load_failed" : "load_succeeded";
            if (h) dlclose(h);
            results.push_back(o);
            std::printf("%s: %s (lib %s)\n", o.id.c_str(), o.ok ? "ok" : "FAIL",
                        missing.c_str());
        }
        if (results.empty()) {
            std::fprintf(stderr, "cases file declares no negative-missing-lib case\n");
            return 2;
        }
        std::string resolved = kylinmask_version() ? kylinmask_version() : "";
        writeReport(reportPath, false, resolved);
        if (!writeFile(outPath, resultsPayload(results))) {
            std::fprintf(stderr, "cannot write %s\n", outPath.c_str());
            return 2;
        }
        return std::all_of(results.begin(), results.end(),
                           [](const Outcome& o) { return o.ok; })
                   ? 0
                   : 1;
    }

    std::string text;
    if (!readFile(casesPath, text)) {
        std::fprintf(stderr, "cannot read cases file %s\n", casesPath.c_str());
        return 2;
    }
    JVal root;
    JsonParser parser(text);
    if (!parser.parse(root) || root.kind != JVal::Obj) {
        std::fprintf(stderr, "cases file %s is not valid JSON: %s\n", casesPath.c_str(),
                     parser.error().c_str());
        return 2;
    }
    const JVal* sepField = root.find("batch_separator");
    if (!sepField || sepField->kind != JVal::Str || sepField->s != "US") {
        std::fprintf(stderr, "unsupported batch_separator (need \"US\")\n");
        return 2;
    }
    const char sep = '\x1f';
    const JVal* cases = root.find("cases");
    if (!cases || cases->kind != JVal::Arr) {
        std::fprintf(stderr, "cases file has no cases array\n");
        return 2;
    }

    // Native-load assertion from the SDK itself, never assumed.
    int32_t probeErr = 0;
    {
        Engine probe(&probeErr);
        if (!probe.e) {
            std::fprintf(stderr, "native lib not loaded: create failed (%d): %s\n", probeErr,
                         kylinmask_last_error());
            writeReport(reportPath, false, "");
            return 2;
        }
    }
    std::string resolved = kylinmask_version() ? kylinmask_version() : "";

    std::vector<Outcome> results;
    for (const JVal& c : cases->arr) {
        const JVal* id = c.find("id");
        if (!id || id->kind != JVal::Str) {
            std::fprintf(stderr, "case without id in cases file\n");
            return 2;
        }
        // Only the cases belonging to this run's mode are executed; the same
        // shared file carries C01..C06 (default) and C08 (negative).
        const JVal* mode = c.find("mode");
        if (mode && mode->kind == JVal::Str && mode->s != "default") continue;
        Expected exp;
        if (!expectedOf(c, exp)) {
            std::fprintf(stderr, "case %s: missing expected {value, error_code}\n", id->s.c_str());
            return 2;
        }
        if (id->s == "C01") {
            results.push_back(c01(exp));
        } else if (id->s == "C02" || id->s == "C03") {
            const JVal* in = c.find("input");
            if (!in || in->kind != JVal::Str) {
                std::fprintf(stderr, "case %s: missing string input\n", id->s.c_str());
                return 2;
            }
            results.push_back(maskTextCase(id->s.c_str(), in->s, exp));
        } else if (id->s == "C04") {
            results.push_back(c04(c, sep, exp));
        } else if (id->s == "C05") {
            const JVal* in = c.find("input");
            if (!in || in->kind != JVal::Str) {
                std::fprintf(stderr, "case C05: missing string input\n");
                return 2;
            }
            results.push_back(c05(in->s, exp));
        } else if (id->s == "C06") {
            const JVal* in = c.find("input");
            if (!in || in->kind != JVal::Str) {
                std::fprintf(stderr, "case C06: missing string input\n");
                return 2;
            }
            results.push_back(c06(in->s, exp));
        } else {
            std::fprintf(stderr, "case %s not implemented by this app\n", id->s.c_str());
            return 2;
        }
    }

    // Deterministic canonical order (golden arrays are ascending by case id).
    std::sort(results.begin(), results.end(),
              [](const Outcome& a, const Outcome& b) { return a.id < b.id; });

    if (!writeFile(outPath, resultsPayload(results))) {
        std::fprintf(stderr, "cannot write %s\n", outPath.c_str());
        return 2;
    }
    writeReport(reportPath, true, resolved);

    int failed = 0;
    for (const Outcome& r : results) {
        std::printf("%s: %s (error_code=%ld)\n", r.id.c_str(), r.ok ? "ok" : "FAIL",
                    r.error_code);
        if (!r.ok) failed++;
    }
    std::printf("%zu case(s): %zu ok, %d failed\n", results.size(),
                results.size() - static_cast<size_t>(failed), failed);
    return failed == 0 ? 0 : 1;
}

}  // namespace

int main(int argc, char** argv) {
    return run(argc, argv);
}
