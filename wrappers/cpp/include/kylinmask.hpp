/*
 * KylinMask C++ wrapper. Thin RAII glue over the C-ABI core. Do NOT put any
 * masking logic here — all computation lives in core (see kylinmask.h).
 */
#pragma once

#include <cstring>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "kylinmask.h"

namespace kylinmask {

class StringArray;

// Returns the thread-local last error message from the core, or "".
inline std::string last_error() {
  const char* m = kylinmask_last_error();
  return m ? std::string(m) : std::string();
}

class Engine {
 public:
  explicit Engine(const std::string& json = "")
      : e_(kylinmask_create(json.empty() ? nullptr : json.c_str(), json.size(),
                            nullptr)) {
    if (!e_) {
      throw std::runtime_error("KylinMask: failed to create engine: " + last_error());
    }
  }

  ~Engine() {
    if (e_) kylinmask_destroy(e_);
  }

  Engine(const Engine&) = delete;
  Engine& operator=(const Engine&) = delete;
  Engine(Engine&& o) noexcept : e_(o.e_) { o.e_ = nullptr; }
  Engine& operator=(Engine&& o) noexcept {
    if (this != &o) {
      if (e_) kylinmask_destroy(e_);
      e_ = o.e_;
      o.e_ = nullptr;
    }
    return *this;
  }

  std::string mask(const std::string& text) const {
    char* p = kylinmask_mask_text(e_, text.c_str(), text.size(), nullptr);
    if (!p) {
      throw std::runtime_error("KylinMask: mask failed: " + last_error());
    }
    std::string out(p);
    kylinmask_free_string(p);
    return out;
  }

  // Structured (key-based) masking. A null return means no structured config
  // (unsupported) or invalid JSON — surfaced as an error, never echoed input.
  std::string mask_json(const std::string& json) const {
    char* p = kylinmask_mask_json(e_, json.c_str(), json.size(), nullptr);
    if (!p) {
      throw std::runtime_error(
          "KylinMask: mask_json failed (no structured config or invalid JSON): " +
          last_error());
    }
    std::string out(p);
    kylinmask_free_string(p);
    return out;
  }

  std::vector<std::string> mask_batch(const std::vector<std::string>& texts) const {
    std::vector<const char*> ptrs;
    ptrs.reserve(texts.size());
    for (const auto& t : texts) ptrs.push_back(t.c_str());
    // `lens` is REQUIRED by the C-ABI (byte lengths; the NUL-terminated
    // fallback was removed with TODO-013).
    std::vector<size_t> lens;
    lens.reserve(texts.size());
    for (const auto& t : texts) lens.push_back(t.size());
    KylinMaskStringArray arr =
        kylinmask_mask_batch(e_, ptrs.data(), lens.data(), ptrs.size(), nullptr);
    std::vector<std::string> out;
    out.reserve(arr.len);
    for (size_t i = 0; i < arr.len; ++i) {
      out.emplace_back(arr.data[i] ? std::string(arr.data[i])
                                   : std::string());
    }
    kylinmask_free_string_array(&arr);
    return out;
  }

  struct Stats {
    uint64_t total = 0;
    std::vector<std::pair<std::string, uint64_t>> rules;
  };

  Stats stats() const {
    KylinMaskStats s = kylinmask_stats(e_);
    Stats out;
    out.total = s.total;
    for (size_t i = 0; i < s.rule_count; ++i) {
      std::string name = s.names[i] ? s.names[i] : "";
      out.rules.emplace_back(std::move(name), s.counts[i]);
    }
    kylinmask_free_stats(&s);
    return out;
  }

  // Streaming masker (lightweight, bound to this engine).
  class Stream {
   public:
    explicit Stream(const Engine* eng)
        : s_(kylinmask_stream_create(eng->e_, nullptr)) {
      if (!s_) {
        throw std::runtime_error("KylinMask: failed to create stream: " + last_error());
      }
    }
    ~Stream() {
      if (s_) kylinmask_stream_destroy(s_);
    }
    Stream(const Stream&) = delete;
    Stream& operator=(const Stream&) = delete;
    Stream(Stream&& o) noexcept : s_(o.s_) { o.s_ = nullptr; }
    Stream& operator=(Stream&& o) noexcept {
      if (this != &o) {
        if (s_) kylinmask_stream_destroy(s_);
        s_ = o.s_;
        o.s_ = nullptr;
      }
      return *this;
    }
    std::string push(const std::string& chunk) {
      char* p = kylinmask_stream_push(s_, chunk.c_str(), chunk.size());
      if (!p) return std::string();
      std::string out(p);
      kylinmask_free_string(p);
      return out;
    }
    std::string finish() {
      char* p = kylinmask_stream_finish(s_);
      if (!p) return std::string();
      std::string out(p);
      kylinmask_free_string(p);
      return out;
    }

   private:
    KylinMaskStream* s_;
  };

  std::unique_ptr<Stream> stream() const {
    return std::make_unique<Stream>(this);
  }

 private:
  friend class StringArray;
  KylinMaskEngine* e_;
};

inline std::string version() { return kylinmask_version(); }

}  // namespace kylinmask
