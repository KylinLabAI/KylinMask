/*
 * kylinmask.hpp — RAII C++ wrapper over the KylinMask C API.
 *
 * Pure glue layer: no masking logic, just type-safe, exception-safe C++.
 * Link against libkylinmask (static or shared). Include "kylinmask.h" too.
 */
#pragma once

#include "kylinmask.h"

#include <cstddef>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace kylinmask {

class Engine;

/// Streaming masker bound to an Engine.
class Stream {
public:
    explicit Stream(KylinMaskStream *s) : s_(s) {
        if (!s_) throw std::runtime_error("KylinMask: null stream");
    }
    ~Stream() { kylinmask_stream_destroy(s_); }

    Stream(const Stream &) = delete;
    Stream &operator=(const Stream &) = delete;

    /// Feed a byte chunk; returns the masked prefix safe to emit now.
    std::string push(const std::string &chunk) {
        char *out = kylinmask_stream_push(s_, chunk.data(), chunk.size());
        return take(out);
    }

    /// Finish; returns any remaining masked text.
    std::string finish() {
        char *out = kylinmask_stream_finish(s_);
        return take(out);
    }

private:
    static std::string take(char *p) {
        if (!p) throw std::runtime_error("KylinMask: stream op failed");
        std::string r(p);
        kylinmask_free_string(p);
        return r;
    }
    KylinMaskStream *s_;
};

/// The masking engine.
class Engine {
public:
    /// @param json JSON config; empty => built-in default rules.
    explicit Engine(const std::string &json = "") {
        e_ = kylinmask_create(json.empty() ? nullptr : json.c_str());
        if (!e_) throw std::runtime_error("KylinMask: failed to create engine");
    }

    ~Engine() { kylinmask_destroy(e_); }

    Engine(const Engine &) = delete;
    Engine &operator=(const Engine &) = delete;

    Engine(Engine &&o) noexcept : e_(o.e_) { o.e_ = nullptr; }
    Engine &operator=(Engine &&o) noexcept {
        if (this != &o) {
            if (e_) kylinmask_destroy(e_);
            e_ = o.e_;
            o.e_ = nullptr;
        }
        return *this;
    }

    /// Mask a single string.
    std::string mask(const std::string &text) const {
        char *out = kylinmask_mask_text(e_, text.c_str());
        if (!out) throw std::runtime_error("KylinMask: mask failed");
        std::string r(out);
        kylinmask_free_string(out);
        return r;
    }

    /// Structured (key-based) masking of a JSON string. Requires an engine
    /// created with a structured config (e.g. the `logger-v1` deny-list
    /// profile); throws when the engine has no structured config or the input
    /// is not valid JSON.
    std::string mask_json(const std::string &json) const {
        char *out = kylinmask_mask_json(e_, json.c_str());
        if (!out) throw std::runtime_error("KylinMask: mask_json failed (no structured config or invalid JSON)");
        std::string r(out);
        kylinmask_free_string(out);
        return r;
    }

    /// Mask a batch of strings.
    std::vector<std::string> mask_batch(const std::vector<std::string> &texts) const {
        std::vector<const char *> ptrs;
        ptrs.reserve(texts.size());
        for (auto &t : texts) ptrs.push_back(t.c_str());
        KylinMaskStringArray arr =
            kylinmask_mask_batch(e_, ptrs.data(), ptrs.size());
        std::vector<std::string> res;
        res.reserve(arr.len);
        for (size_t i = 0; i < arr.len; ++i) {
            res.emplace_back(arr.data[i] ? arr.data[i] : "");
        }
        kylinmask_free_string_array(&arr);
        return res;
    }

    /// Begin a streaming session.
    Stream stream() const { return Stream(kylinmask_stream_create(e_)); }

    /// Read hit statistics.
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
            uint64_t c = s.counts[i];
            out.rules.emplace_back(std::move(name), c);
        }
        kylinmask_free_stats(&s);
        return out;
    }

    /// Library version string.
    static std::string version() { return kylinmask_version(); }

private:
    KylinMaskEngine *e_ = nullptr;
};

} // namespace kylinmask
