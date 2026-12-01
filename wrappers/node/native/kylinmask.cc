// KylinMask Node.js native addon (N-API / node-addon-api).
// Bridges the C-FFI core into JS objects. Build via `npm run build`.

#include <napi.h>

#include <string>
#include <vector>

#include "kylinmask.h"

// Read the thread-local last-error message from the core for richer exceptions.
static std::string kylinmask_last_err() {
  const char *m = kylinmask_last_error();
  return m ? std::string(m) : std::string();
}

class StreamWrap : public Napi::ObjectWrap<StreamWrap> {
 public:
  static Napi::FunctionReference constructor;
  static Napi::FunctionReference ctor;
  static Napi::Object Init(Napi::Env env, Napi::Object exports) {
    Napi::Function func = DefineClass(
        env, "Stream",
        {InstanceMethod("push", &StreamWrap::Push),
         InstanceMethod("finish", &StreamWrap::Finish)});
    constructor = Napi::Persistent(func);
    constructor.SuppressDestruct();
    ctor = Napi::Persistent(func);
    exports.Set("Stream", func);
    return exports;
  }

  StreamWrap(const Napi::CallbackInfo &info) : Napi::ObjectWrap<StreamWrap>(info) {
    Napi::Env env = info.Env();
    auto ext = info[0].As<Napi::External<KylinMaskEngine>>();
    stream_ = kylinmask_stream_create(ext.Data(), nullptr);
    if (!stream_) {
      Napi::Error::New(env, "KylinMask: failed to create stream: " + kylinmask_last_err())
          .ThrowAsJavaScriptException();
      return;
    }
    // A stream is derived from an engine but does not own it. Keep the engine
    // JS wrapper alive so finalization can never destroy the engine first.
    if (info.Length() > 1 && info[1].IsObject()) {
      engine_ = Napi::Persistent(info[1].As<Napi::Object>());
    }
  }

  ~StreamWrap() {
    if (stream_) kylinmask_stream_destroy(stream_);
    if (!engine_.IsEmpty()) engine_.Reset();
  }

 private:
  KylinMaskStream *stream_ = nullptr;
  Napi::ObjectReference engine_;

  Napi::Value Push(const Napi::CallbackInfo &info) {
    std::string chunk = info[0].As<Napi::String>().Utf8Value();
    char *out = kylinmask_stream_push(stream_, chunk.c_str(), chunk.size());
    if (!out) return info.Env().Undefined();
    Napi::String r = Napi::String::New(info.Env(), out);
    kylinmask_free_string(out);
    return r;
  }

  Napi::Value Finish(const Napi::CallbackInfo &info) {
    char *out = kylinmask_stream_finish(stream_);
    if (!out) return info.Env().Undefined();
    Napi::String r = Napi::String::New(info.Env(), out);
    kylinmask_free_string(out);
    return r;
  }
};

Napi::FunctionReference StreamWrap::constructor;
Napi::FunctionReference StreamWrap::ctor;

class EngineWrap : public Napi::ObjectWrap<EngineWrap> {
 public:
  static Napi::FunctionReference constructor;
  static Napi::Object Init(Napi::Env env, Napi::Object exports) {
    Napi::Function func = DefineClass(
        env, "Engine",
        {InstanceMethod("mask", &EngineWrap::Mask),
         InstanceMethod("maskJson", &EngineWrap::MaskJson),
         InstanceMethod("maskBatch", &EngineWrap::MaskBatch),
         InstanceMethod("stream", &EngineWrap::Stream),
         InstanceMethod("stats", &EngineWrap::Stats),
         InstanceMethod("destroy", &EngineWrap::Destroy)});
    constructor = Napi::Persistent(func);
    constructor.SuppressDestruct();
    exports.Set("Engine", func);
    return exports;
  }

  EngineWrap(const Napi::CallbackInfo &info) : Napi::ObjectWrap<EngineWrap>(info) {
    Napi::Env env = info.Env();
    std::string json = info.Length() > 0 && info[0].IsString()
                           ? info[0].As<Napi::String>().Utf8Value()
                           : "";
    engine_ = kylinmask_create(json.c_str(), json.size(), nullptr);
    if (!engine_) {
      Napi::Error::New(env, "KylinMask: invalid config: " + kylinmask_last_err())
          .ThrowAsJavaScriptException();
    }
  }

  ~EngineWrap() {
    if (engine_) kylinmask_destroy(engine_);
  }

  KylinMaskEngine *engine() const { return engine_; }

 private:
  KylinMaskEngine *engine_ = nullptr;

  Napi::Value Destroy(const Napi::CallbackInfo &info) {
    if (engine_) {
      kylinmask_destroy(engine_);
      engine_ = nullptr;
    }
    return info.Env().Undefined();
  }

  Napi::Value Mask(const Napi::CallbackInfo &info) {
    std::string t = info[0].As<Napi::String>().Utf8Value();
    char *out = kylinmask_mask_text(engine_, t.c_str(), t.size(), nullptr);
    if (!out) {
      Napi::Error::New(info.Env(), "KylinMask: mask failed: " + kylinmask_last_err())
          .ThrowAsJavaScriptException();
      return info.Env().Undefined();
    }
    Napi::String r = Napi::String::New(info.Env(), out);
    kylinmask_free_string(out);
    return r;
  }

  // Structured (key-based) masking. NULL from the FFI means either no
  // structured config (unsupported) or invalid JSON — surfaced as an error.
  Napi::Value MaskJson(const Napi::CallbackInfo &info) {
    std::string j = info[0].As<Napi::String>().Utf8Value();
    char *out = kylinmask_mask_json(engine_, j.c_str(), j.size(), nullptr);
    if (!out) {
      Napi::Error::New(info.Env(),
                       "KylinMask: mask_json failed (no structured config or "
                       "invalid JSON): " + kylinmask_last_err())
          .ThrowAsJavaScriptException();
      return info.Env().Undefined();
    }
    Napi::String r = Napi::String::New(info.Env(), out);
    kylinmask_free_string(out);
    return r;
  }

  Napi::Value MaskBatch(const Napi::CallbackInfo &info) {
    Napi::Array arr = info[0].As<Napi::Array>();
    uint32_t n = arr.Length();
    std::vector<const char *> ptrs(n);
    std::vector<size_t> lens(n);
    std::vector<std::string> owned(n);
    for (uint32_t i = 0; i < n; ++i) {
      owned[i] = arr.Get(i).As<Napi::String>().Utf8Value();
      ptrs[i] = owned[i].c_str();
      // `lens` is REQUIRED by the C-ABI (byte lengths; the NUL-terminated
      // fallback was removed with TODO-013).
      lens[i] = owned[i].size();
    }
    KylinMaskStringArray res = kylinmask_mask_batch(
        engine_, ptrs.data(), lens.data(), ptrs.size(), nullptr);
    Napi::Array out = Napi::Array::New(info.Env(), res.len);
    for (size_t i = 0; i < res.len; ++i) {
      out.Set(i, res.data[i] ? Napi::String::New(info.Env(), res.data[i])
                             : info.Env().Null());
    }
    kylinmask_free_string_array(&res);
    return out;
  }

  Napi::Value Stream(const Napi::CallbackInfo &info) {
    return StreamWrap::ctor.New(
        {Napi::External<KylinMaskEngine>::New(info.Env(), engine_),
         info.This().As<Napi::Object>()});
  }

  Napi::Value Stats(const Napi::CallbackInfo &info) {
    KylinMaskStats s = kylinmask_stats(engine_);
    Napi::Object out = Napi::Object::New(info.Env());
    out.Set("total", Napi::Number::New(info.Env(), static_cast<double>(s.total)));
    Napi::Object rules = Napi::Object::New(info.Env());
    for (size_t i = 0; i < s.rule_count; ++i) {
      std::string name = s.names[i] ? s.names[i] : "";
      rules.Set(name, Napi::Number::New(info.Env(), static_cast<double>(s.counts[i])));
    }
    out.Set("rules", rules);
    kylinmask_free_stats(&s);
    return out;
  }
};

Napi::FunctionReference EngineWrap::constructor;

Napi::Object InitAll(Napi::Env env, Napi::Object exports) {
  EngineWrap::Init(env, exports);
  StreamWrap::Init(env, exports);
  exports.Set("version", Napi::Function::New(env, [](const Napi::CallbackInfo &info) {
                return Napi::String::New(info.Env(), kylinmask_version());
              }));
  exports.Set("lastError", Napi::Function::New(env, [](const Napi::CallbackInfo &info) {
                return Napi::String::New(info.Env(), kylinmask_last_error());
              }));
  return exports;
}

NODE_API_MODULE(kylinmask, InitAll)
