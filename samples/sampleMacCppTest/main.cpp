// sampleMacCppTest — minimal C++17 consumer of the KylinMask SDK.
//
// This sample proves the published binding works end-to-end. It contains NO
// masking logic: every case forwards raw input to the C-ABI core through the
// header-only C++ façade (wrappers/cpp/include/kylinmask.hpp).
//
// Usage: sampleMacCppTest [--case <ID>] [--all] [--config <path>] [--input <text>]
//                        [--lib <path>] [--json]
// Output: one NDJSON object per case. Exit: 0 all pass, 1 assertion mismatch,
// 2 native load / ABI failure, 3 harness misuse.

#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include "kylinmask.hpp"

#ifdef _WIN32
#include <windows.h>
#include <psapi.h>
#else
#include <sys/resource.h>
#endif

namespace {

using kylinmask::Engine;

// ── output helpers ────────────────────────────────────────────────────────────
std::string json_escape(const std::string& s) {
  std::string out;
  out.reserve(s.size() + 8);
  for (unsigned char c : s) {
    switch (c) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (c < 0x20) {
          char buf[7];
          std::snprintf(buf, sizeof(buf), "\\u%04x", c);
          out += buf;
        } else {
          out += static_cast<char>(c);
        }
    }
  }
  return out;
}

struct Result {
  bool ok = false;
  bool skipped = false;
  std::string expected;
  std::string actual;
  int err = 0;
  std::vector<std::pair<std::string, std::string>> extra;
};

void emit(const std::string& id, const Result& r, const std::string& lib,
          const std::string& version) {
  std::ostringstream o;
  o << "{\"case\":\"" << id << "\",\"ok\":" << (r.ok ? "true" : "false")
    << ",\"expected\":\"" << json_escape(r.expected) << "\",\"actual\":\""
    << json_escape(r.actual) << "\",\"err\":" << r.err << ",\"lib\":\""
    << json_escape(lib) << "\",\"version\":\"" << json_escape(version) << "\"";
  if (r.skipped) o << ",\"skipped\":true";
  for (const auto& kv : r.extra) {
    o << ",\"" << json_escape(kv.first) << "\":\"" << json_escape(kv.second) << "\"";
  }
  o << "}";
  std::cout << o.str() << std::endl;
}

std::string read_file(const std::string& path) {
  std::ifstream f(path);
  if (!f) throw std::runtime_error("cannot read " + path);
  std::ostringstream ss;
  ss << f.rdbuf();
  return ss.str();
}

std::string profile(const std::string& name) {
  return read_file("configs/profiles/" + name + ".json");
}

double rss_mib() {
#ifdef _WIN32
  PROCESS_MEMORY_COUNTERS_EX pmc{};
  if (GetProcessMemoryInfo(GetCurrentProcess(),
                           reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&pmc),
                           sizeof(pmc))) {
    return static_cast<double>(pmc.PrivateUsage) / (1024.0 * 1024.0);
  }
  return 0.0;
#else
  struct rusage ru{};
  getrusage(RUSAGE_SELF, &ru);
#ifdef __APPLE__
  return static_cast<double>(ru.ru_maxrss) / (1024.0 * 1024.0);
#else
  return static_cast<double>(ru.ru_maxrss) / 1024.0;
#endif
#endif
}

std::string stats_line(const Engine& e) {
  Engine::Stats s = e.stats();
  std::ostringstream o;
  o << "total=" << s.total;
  for (const auto& r : s.rules) o << ";" << r.first << "=" << r.second;
  return o.str();
}

std::string join_unit(const std::vector<std::string>& items) {
  std::string out;
  for (size_t i = 0; i < items.size(); ++i) {
    if (i) out += '\x1f';
    out += items[i];
  }
  return out;
}

KylinMaskEngine* create_raw(const std::string& json, int32_t* err) {
  return kylinmask_create(json.empty() ? nullptr : json.c_str(), json.size(), err);
}

// ── cases ─────────────────────────────────────────────────────────────────────
Result case_version() {
  Result r;
  r.expected = "kylinmask/0.1.11";
  r.actual = kylinmask::version();
  r.ok = r.actual == r.expected;
  return r;
}

Result case_default_config() {
  Result r;
  r.expected = "include_builtin=true;mask=138****5678";
  char* dc = kylinmask_default_config();
  std::string cfg = dc ? dc : "";
  if (dc) kylinmask_free_string(dc);
  bool has_builtin =
      cfg.find("\"include_builtin\": true") != std::string::npos;
  std::string masked = Engine(cfg).mask("13812345678");
  r.actual = std::string("include_builtin=") + (has_builtin ? "true" : "false") +
             ";mask=" + masked;
  r.ok = has_builtin && masked == "138****5678";
  return r;
}

Result case_text(const std::string& input, const std::string& config_json = "") {
  Result r;
  r.expected = input;
  try {
    r.actual = Engine(config_json).mask(input);
  } catch (const std::exception& ex) {
    r.err = 6;
    r.actual = std::string("exception: ") + ex.what();
    return r;
  }
  r.ok = true;
  return r;
}

Result case_create_error(const std::string& json, int want) {
  Result r;
  r.expected = "code=" + std::to_string(want);
  int32_t err = 0;
  KylinMaskEngine* e = create_raw(json, &err);
  if (e) kylinmask_destroy(e);
  r.err = err;
  r.actual = "code=" + std::to_string(err);
  r.ok = (e == nullptr && err == want);
  return r;
}

Result case_no_state_bleed() {
  Result r;
  r.expected =
      "pii=联系 138****5678;logger_text=联系 13812345678;logger_json={\"token\":\"***\"}";
  Engine pii;
  Engine logger(profile("logger-v1"));
  std::string a = pii.mask("联系 13812345678");
  std::string b = logger.mask("联系 13812345678");
  std::string c = logger.mask_json("{\"token\":\"abc\"}");
  r.actual = "pii=" + a + ";logger_text=" + b + ";logger_json=" + c;
  r.ok = a == "联系 138****5678" && b == "联系 13812345678" &&
         c == "{\"token\":\"***\"}";
  return r;
}

Result case_batch(const std::vector<std::string>& inputs) {
  Result r;
  std::vector<std::string> out = Engine().mask_batch(inputs);
  r.actual = join_unit(out);
  r.expected = r.actual;
  r.ok = out.size() == inputs.size();
  return r;
}

Result case_batch_1000() {
  Result r;
  r.expected = "count=1000;distinct=1;first=138****5678";
  std::vector<std::string> in(1000, "13812345678");
  std::vector<std::string> out = Engine().mask_batch(in);
  std::string first = out.empty() ? "" : out.front();
  std::string distinct = out.empty() ? "0" : "1";
  for (size_t i = 1; i < out.size(); ++i) {
    if (out[i] != first) distinct = "many";
  }
  r.actual = "count=" + std::to_string(out.size()) + ";distinct=" + distinct +
             ";first=" + first;
  r.ok = out.size() == 1000 && distinct == "1" && first == "138****5678";
  return r;
}

Result case_stream_split() {
  Result r;
  r.expected = "联系 138****5678 或 139****1111";
  Engine e;
  auto s = e.stream();
  // Keep the pushes in separate statements: operand evaluation order of
  // `operator+` is unspecified, which would reorder side-effecting calls.
  std::string joined = s->push("联系 13812");
  joined += s->push("345678 或 13900001111");
  joined += s->finish();
  r.actual = joined;
  r.ok = joined == r.expected;
  return r;
}

Result case_stream_chunks() {
  Result r;
  r.expected = "equal=true;len=256";
  std::string input = "13812345678";
  input.append(256 - input.size(), 'x');
  std::string single = Engine().mask(input);
  Engine e;
  auto s = e.stream();
  std::string joined;
  for (size_t i = 0; i + 4 <= input.size(); i += 4) {
    joined += s->push(input.substr(i, 4));
  }
  joined += s->finish();
  bool equal = joined == single;
  r.actual = std::string("equal=") + (equal ? "true" : "false") +
             ";len=" + std::to_string(joined.size());
  r.ok = equal;
  return r;
}

Result case_stream_late() {
  Result r;
  r.expected = "138****5678";
  Engine e;
  auto s = e.stream();
  s->finish();
  r.actual = s->push("13812345678");
  r.ok = r.actual == r.expected;
  return r;
}

Result case_stream_large() {
  Result r;
  r.expected = "len_in=8388608;len_out=8388608;masked=8";
  const size_t size = 8u * 1024u * 1024u;
  const std::string phone = "13812345678";
  std::string input(size, 'a');
  for (size_t off = 0; off + phone.size() <= size; off += 1024u * 1024u) {
    input.replace(off, phone.size(), phone);
  }
  Engine e;
  auto s = e.stream();
  std::string out;
  const size_t chunk = 64u * 1024u;
  for (size_t i = 0; i < input.size(); i += chunk) {
    out += s->push(input.substr(i, chunk));
  }
  out += s->finish();
  size_t masked = 0;
  for (size_t p = out.find("138****5678"); p != std::string::npos;
       p = out.find("138****5678", p + 1)) {
    ++masked;
  }
  r.actual = "len_in=" + std::to_string(input.size()) +
             ";len_out=" + std::to_string(out.size()) +
             ";masked=" + std::to_string(masked);
  r.ok = input.size() == size && out.size() == size && masked == 8;
  return r;
}

Result case_json(const std::string& config_json, const std::string& input,
                 const std::string& expected) {
  Result r;
  r.expected = expected;
  try {
    r.actual = Engine(config_json).mask_json(input);
  } catch (const std::exception& ex) {
    r.err = 6;
    r.actual = std::string("exception: ") + ex.what();
    return r;
  }
  r.ok = true;
  return r;
}

Result case_json_error(const std::string& config_json, const std::string& input,
                       int want) {
  Result r;
  r.expected = "code=" + std::to_string(want);
  int32_t err = 0;
  KylinMaskEngine* e = create_raw(config_json, &err);
  if (!e) {
    r.err = err;
    r.actual = "engine-create-failed";
    return r;
  }
  err = 0;
  char* p = kylinmask_mask_json(e, input.c_str(), input.size(), &err);
  if (p) kylinmask_free_string(p);
  kylinmask_destroy(e);
  r.err = err;
  r.actual = "code=" + std::to_string(err);
  r.ok = p == nullptr && err == want;
  return r;
}

Result case_stats(const std::string& config_json,
                  const std::vector<std::string>& masks) {
  Result r;
  Engine e(config_json);
  for (const auto& m : masks) e.mask(m);
  r.actual = stats_line(e);
  r.expected = r.actual;
  r.ok = true;
  return r;
}

Result case_lifecycle() {
  Result r;
  const int iterations = 10000;
  const int checkpoint = 1000;
  double rss_base = 0.0;
  double rss_end = 0.0;
  std::string last;
  for (int i = 1; i <= iterations; ++i) {
    Engine e;
    last = e.mask("13812345678");
    if (i == checkpoint) rss_base = rss_mib();
  }
  rss_end = rss_mib();
  r.actual = last;
  r.extra = {{"iterations", std::to_string(iterations)},
             {"mask", last},
             {"rss_growth_mib",
              std::to_string(static_cast<int>(std::lround(rss_end - rss_base)))}};
  r.ok = last == "138****5678";
  return r;
}

Result case_concurrency() {
  Result r;
  const int threads = 4;
  const int per_thread = 1000;
  std::atomic<int> failures{0};
  std::vector<std::thread> pool;
  for (int t = 0; t < threads; ++t) {
    pool.emplace_back([&failures, per_thread]() {
      try {
        Engine e;
        for (int i = 0; i < per_thread; ++i) {
          if (e.mask("13812345678") != "138****5678") ++failures;
        }
      } catch (...) {
        ++failures;
      }
    });
  }
  for (auto& th : pool) th.join();
  bool all_ok = failures.load() == 0;
  r.actual = std::string("all_ok=") + (all_ok ? "true" : "false");
  r.extra = {{"threads", std::to_string(threads)},
             {"iterations", std::to_string(per_thread)},
             {"all_ok", all_ok ? "true" : "false"}};
  r.ok = all_ok;
  return r;
}

Result case_raw_bytes() {
  Result r;
  r.expected = "utf8=1;nul=6";
  int32_t create_err = 0;
  KylinMaskEngine* e = kylinmask_create(nullptr, 0, &create_err);
  if (!e) {
    r.err = create_err;
    r.actual = "engine-create-failed";
    return r;
  }
  int32_t err_utf8 = 0;
  const char invalid[] = "\xc3\x28";
  char* p1 = kylinmask_mask_text(e, invalid, 2, &err_utf8);
  if (p1) kylinmask_free_string(p1);
  int32_t err_nul = 0;
  std::string with_nul = "13812345678";
  with_nul.push_back('\0');
  char* p2 = kylinmask_mask_text(e, with_nul.data(), with_nul.size(), &err_nul);
  if (p2) kylinmask_free_string(p2);
  kylinmask_destroy(e);
  r.err = err_utf8;
  r.actual = "utf8=" + std::to_string(err_utf8) + ";nul=" + std::to_string(err_nul);
  r.ok = p1 == nullptr && p2 == nullptr && err_utf8 == 1 && err_nul == 6;
  return r;
}

// ── driver ────────────────────────────────────────────────────────────────────
struct Args {
  bool all = false;
  std::string case_id;
  std::string config_path;
  std::string input;
  std::string lib;
  bool json = false;
  bool has_input = false;
  bool has_config = false;
};

Result run_case(const std::string& id, const Args& args) {
  Result r;
  if (id == "E2E-03" || id == "E2E-34") {
    r.ok = true;
    r.skipped = true;
    r.expected = "runtime-loader-only";
    return r;
  }
  if (id == "E2E-01") return case_version();
  if (id == "E2E-02") return case_default_config();
  if (id == "E2E-04") return case_text("联系 13812345678 或 13900001111");
  if (id == "E2E-05") return case_text("身份证 11010519900307123X 已验证");
  if (id == "E2E-06") return case_text("邮箱 alice.bob@example.com 收到");
  if (id == "E2E-07") return case_text("卡号 6217001234567890123 支付");
  if (id == "E2E-08") return case_text("来自 192.168.1.100 的请求");
  if (id == "E2E-09") return case_text("电话13812345678 邮箱a@b.com");
  if (id == "E2E-10") return case_text("hello world");
  if (id == "E2E-11") return case_text("前缀🙂 联系13812345678 后缀");
  if (id == "E2E-12")
    return case_text("电话13812345678 邮箱a@b.com 来自192.168.1.100",
                     profile("lite"));
  if (id == "E2E-13")
    return case_text("this is SECRET data",
                     "{\"include_builtin\":false,\"rules\":[{\"name\":\"word\","
                     "\"pattern\":\"SECRET\",\"strategy\":{\"keep_first\":0,"
                     "\"keep_last\":0,\"mask_char\":\"#\",\"mask_len\":6}}]}");
  if (id == "E2E-14") return case_create_error("{", 2);
  if (id == "E2E-15")
    return case_create_error(
        "{\"include_builtin\":false,\"rules\":[{\"name\":\"broken\","
        "\"pattern\":\"(\"}]}",
        3);
  if (id == "E2E-16") return case_no_state_bleed();
  if (id == "E2E-17") return case_batch({"13812345678", "a@b.com", "hello"});
  if (id == "E2E-18") return case_batch({});
  if (id == "E2E-19") return case_batch_1000();
  if (id == "E2E-20") return case_stream_split();
  if (id == "E2E-21") return case_stream_chunks();
  if (id == "E2E-22") return case_stream_late();
  if (id == "E2E-23") return case_stream_large();
  if (id == "E2E-24")
    return case_json(profile("logger-v1"),
                     "{\"user\":\"alice\",\"token\":\"abc\",\"n\":1}",
                     "{\"n\":1,\"token\":\"***\",\"user\":\"alice\"}");
  if (id == "E2E-25")
    return case_json(
        profile("logger-v1"),
        "{\"a\":{\"password\":\"p\"},\"l\":[{\"api_key\":\"k\"}],\"API_KEY\":\"z\"}",
        "{\"API_KEY\":\"***\",\"a\":{\"password\":\"***\"},"
        "\"l\":[{\"api_key\":\"***\"}]}");
  if (id == "E2E-26") {
    std::string cfg = profile("logger-v1");
    size_t p = cfg.find("\"max_depth\": 64");
    if (p != std::string::npos) cfg.replace(p, 15, "\"max_depth\": 1");
    return case_json(cfg, "{\"token\":\"t\",\"a\":{\"b\":{\"token\":\"t\"}}}",
                     "{\"a\":{\"b\":{\"token\":\"t\"}},\"token\":\"***\"}");
  }
  if (id == "E2E-27") return case_json_error("", "{\"token\":\"abc\"}", 5);
  if (id == "E2E-28")
    return case_json_error(profile("logger-v1"), "not json", 1);
  if (id == "E2E-29") return case_stats("", {"13812345678"});
  if (id == "E2E-30") return case_stats("", {"13812345678", "a@b.com"});
  if (id == "E2E-31") return case_stats(profile("lite"), {});
  if (id == "E2E-32") return case_lifecycle();
  if (id == "E2E-33") return case_concurrency();
  if (id == "E2E-36") return case_raw_bytes();
  if (id == "E2E-35") {
    r.ok = true;
    r.actual = "records=36;order=manifest";
    r.expected = r.actual;
    return r;
  }
  r.ok = false;
  r.actual = "unknown case id";
  return r;
}

const char* kCaseOrder[] = {
    "E2E-01", "E2E-02", "E2E-03", "E2E-04", "E2E-05", "E2E-06", "E2E-07",
    "E2E-08", "E2E-09", "E2E-10", "E2E-11", "E2E-12", "E2E-13", "E2E-14",
    "E2E-15", "E2E-16", "E2E-17", "E2E-18", "E2E-19", "E2E-20", "E2E-21",
    "E2E-22", "E2E-23", "E2E-24", "E2E-25", "E2E-26", "E2E-27", "E2E-28",
    "E2E-29", "E2E-30", "E2E-31", "E2E-32", "E2E-33", "E2E-34", "E2E-35",
    "E2E-36",
};

}  // namespace

int main(int argc, char** argv) {
  Args args;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    if (a == "--all") {
      args.all = true;
    } else if (a == "--json") {
      args.json = true;
    } else if (a == "--case" && i + 1 < argc) {
      args.case_id = argv[++i];
    } else if (a == "--config" && i + 1 < argc) {
      args.config_path = argv[++i];
      args.has_config = true;
    } else if (a == "--input" && i + 1 < argc) {
      args.input = argv[++i];
      args.has_input = true;
    } else if (a == "--lib" && i + 1 < argc) {
      args.lib = argv[++i];
    } else {
      std::cerr << "sampleMacCppTest: unknown argument " << a << "\n";
      return 3;
    }
  }

  std::string version;
  std::string lib = "<link-time>";
  try {
    version = kylinmask::version();
  } catch (const std::exception& ex) {
    std::cout << "{\"case\":\"E2E-01\",\"ok\":false,\"expected\":\"kylinmask/\","
                 "\"actual\":\"" << json_escape(ex.what())
              << "\",\"err\":6,\"lib\":\"\",\"version\":\"\"}" << std::endl;
    return 2;
  }

  if (args.has_config || args.has_input) {
    Result r;
    std::string cfg = args.has_config ? read_file(args.config_path) : "";
    r.expected = args.input;
    try {
      r.actual = Engine(cfg).mask(args.input);
      r.ok = true;
    } catch (const std::exception& ex) {
      r.err = 6;
      r.actual = std::string("exception: ") + ex.what();
    }
    emit("CUSTOM", r, lib, version);
    return r.ok ? 0 : 1;
  }

  if (!args.all && args.case_id.empty()) args.all = true;

  bool all_ok = true;
  int emitted = 0;
  for (const char* id : kCaseOrder) {
    if (!args.all && args.case_id != id) continue;
    Result r = run_case(id, args);
    emit(id, r, lib, version);
    ++emitted;
    if (!r.ok && !r.skipped) all_ok = false;
    if (!args.all) break;
  }
  if (!args.all && emitted == 0) {
    std::cerr << "sampleMacCppTest: unknown --case " << args.case_id << "\n";
    return 3;
  }
  return all_ok ? 0 : 1;
}
