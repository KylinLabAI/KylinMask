/*
 * kylinmask_napi.c — ArkTS (OHOS) NAPI bridge over the KylinMask C ABI.
 *
 * Thin glue only: every masking rule lives in the Rust core (`libkylinmask.so`),
 * reached through `core/include/kylinmask.h`. No TL;DR logic is duplicated here —
 * the file marshals strings/arrays between the ArkTS VM and the C ABI, and
 * nothing else (Architecture §4: wrappers are zero-logic).
 *
 * ## Handle model
 * `kylinmask_create` returns an opaque pointer. ArkTS has no `void*`, so the
 * address is handed out as a `bigint` (unsigned 64-bit; every OHOS target is
 * LP64, and addresses are canonical below 2^63). This keeps the shim stateless
 * — no global registry, no leak on an unreferenced engine.
 *
 * ## Surface (mirrored by src/main/ets/KylinMask.ets)
 *   version()                  -> string
 *   defaultConfig()            -> string
 *   create(configJson)         -> bigint            (throws on invalid config)
 *   mask(handle, text)         -> string
 *   maskJson(handle, json)     -> string            (throws when unsupported)
 *   maskBatch(handle, texts)   -> string[]
 *   stats(handle)              -> { total: bigint, rules: {name, count}[] }
 *   destroy(handle)            -> void              (idempotent)
 *   createStream(handle)       -> bigint
 *   streamPush(stream, chunk)  -> string            (masked prefix safe to emit)
 *   streamFinish(stream)       -> string            (masked remainder)
 *   destroyStream(stream)      -> void              (idempotent)
 */
#include <node_api.h>

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "kylinmask.h"

#define KM_MAX_INLINE 4096

/* ── helpers ─────────────────────────────────────────────────────────────── */

/* Throw a JS error carrying kylinmask_last_error() (or a fallback). */
static napi_value throw_last(napi_env env, const char *fallback) {
  const char *msg = kylinmask_last_error();
  if (msg == NULL || msg[0] == '\0') {
    msg = fallback;
  }
  napi_value text = NULL;
  napi_value err = NULL;
  napi_create_string_utf8(env, msg, NAPI_AUTO_LENGTH, &text);
  napi_create_error(env, NULL, text, &err);
  napi_throw(env, err);
  return NULL;
}

/* Copy a NAPI string into a C buffer. Returns a malloc'd NUL-terminated copy
 * and its byte length; the caller frees it. */
static char *copy_string(napi_env env, napi_value value, size_t *len_out) {
  size_t len = 0;
  if (napi_get_value_string_utf8(env, value, NULL, 0, &len) != napi_ok) {
    *len_out = 0;
    return NULL;
  }
  char *buf = (char *)malloc(len + 1);
  if (buf == NULL) {
    *len_out = 0;
    return NULL;
  }
  size_t written = 0;
  if (napi_get_value_string_utf8(env, value, buf, len + 1, &written) != napi_ok) {
    free(buf);
    *len_out = 0;
    return NULL;
  }
  buf[len] = '\0';
  *len_out = len;
  return buf;
}

static KylinMaskEngine *engine_of(napi_env env, napi_value value) {
  uint64_t raw = 0;
  if (napi_get_value_bigint_uint64(env, value, &raw, NULL) != napi_ok) {
    return NULL;
  }
  return (KylinMaskEngine *)(uintptr_t)raw;
}

static napi_value make_string(napi_env env, const char *s) {
  napi_value out = NULL;
  napi_create_string_utf8(env, s == NULL ? "" : s, NAPI_AUTO_LENGTH, &out);
  return out;
}

/* ── functions ──────────────────────────────────────────────────────────── */

static napi_value js_version(napi_env env, napi_callback_info info) {
  (void)info;
  return make_string(env, kylinmask_version());
}

static napi_value js_default_config(napi_env env, napi_callback_info info) {
  (void)info;
  char *cfg = kylinmask_default_config();
  if (cfg == NULL) {
    return throw_last(env, "kylinmask: default config unavailable");
  }
  napi_value out = make_string(env, cfg);
  kylinmask_free_string(cfg);
  return out;
}

static napi_value js_create(napi_env env, napi_callback_info info) {
  size_t argc = 1;
  napi_value argv[1];
  napi_get_cb_info(env, info, &argc, argv, NULL, NULL);

  char *json = NULL;
  size_t json_len = 0;
  if (argc >= 1) {
    json = copy_string(env, argv[0], &json_len);
    if (json == NULL && json_len != 0) {
      return throw_last(env, "kylinmask: config must be a string");
    }
  }

  int32_t err = KYLINMASK_OK;
  KylinMaskEngine *engine = kylinmask_create(json, json_len, &err);
  free(json);
  if (engine == NULL) {
    return throw_last(env, "kylinmask: invalid config");
  }

  napi_value out = NULL;
  napi_create_bigint_uint64(env, (uint64_t)(uintptr_t)engine, &out);
  return out;
}

static napi_value js_mask(napi_env env, napi_callback_info info) {
  size_t argc = 2;
  napi_value argv[2];
  napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
  if (argc < 2) {
    return throw_last(env, "kylinmask: mask(handle, text) needs 2 arguments");
  }
  KylinMaskEngine *engine = engine_of(env, argv[0]);
  if (engine == NULL) {
    return throw_last(env, "kylinmask: engine handle is not a bigint");
  }
  size_t len = 0;
  char *text = copy_string(env, argv[1], &len);
  if (text == NULL) {
    return throw_last(env, "kylinmask: text must be a string");
  }
  int32_t err = KYLINMASK_OK;
  char *masked = kylinmask_mask_text(engine, text, len, &err);
  free(text);
  if (masked == NULL) {
    return throw_last(env, "kylinmask: mask failed");
  }
  napi_value out = make_string(env, masked);
  kylinmask_free_string(masked);
  return out;
}

static napi_value js_mask_json(napi_env env, napi_callback_info info) {
  size_t argc = 2;
  napi_value argv[2];
  napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
  if (argc < 2) {
    return throw_last(env, "kylinmask: maskJson(handle, json) needs 2 arguments");
  }
  KylinMaskEngine *engine = engine_of(env, argv[0]);
  if (engine == NULL) {
    return throw_last(env, "kylinmask: engine handle is not a bigint");
  }
  size_t len = 0;
  char *json = copy_string(env, argv[1], &len);
  if (json == NULL) {
    return throw_last(env, "kylinmask: json must be a string");
  }
  int32_t err = KYLINMASK_OK;
  char *masked = kylinmask_mask_json(engine, json, len, &err);
  free(json);
  if (masked == NULL) {
    /* err==KYLINMASK_ERR_UNSUPPORTED means "no structured config" — still an
     * error for the caller, so surface the library's own message unchanged. */
    return throw_last(env, "kylinmask: structured masking unsupported");
  }
  napi_value out = make_string(env, masked);
  kylinmask_free_string(masked);
  return out;
}

static napi_value js_mask_batch(napi_env env, napi_callback_info info) {
  size_t argc = 2;
  napi_value argv[2];
  napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
  if (argc < 2) {
    return throw_last(env, "kylinmask: maskBatch(handle, texts) needs 2 arguments");
  }
  KylinMaskEngine *engine = engine_of(env, argv[0]);
  if (engine == NULL) {
    return throw_last(env, "kylinmask: engine handle is not a bigint");
  }

  uint32_t count = 0;
  if (napi_get_array_length(env, argv[1], &count) != napi_ok) {
    return throw_last(env, "kylinmask: texts must be an array");
  }

  napi_value out = NULL;
  napi_create_array_with_length(env, count, &out);
  if (count == 0) {
    return out;
  }

  char **texts = (char **)calloc(count, sizeof(char *));
  size_t *lens = (size_t *)calloc(count, sizeof(size_t));
  if (texts == NULL || lens == NULL) {
    free(texts);
    free(lens);
    return throw_last(env, "kylinmask: out of memory");
  }

  for (uint32_t i = 0; i < count; i++) {
    napi_value item = NULL;
    napi_get_element(env, argv[1], i, &item);
    texts[i] = copy_string(env, item, &lens[i]);
  }

  int32_t err = KYLINMASK_OK;
  KylinMaskStringArray arr =
      kylinmask_mask_batch(engine, (const char *const *)texts, lens, count, &err);

  for (uint32_t i = 0; i < count; i++) {
    free(texts[i]);
  }
  free(texts);
  free(lens);

  if (arr.data == NULL && count > 0) {
    return throw_last(env, "kylinmask: maskBatch failed");
  }
  for (size_t i = 0; i < arr.len && i < count; i++) {
    napi_value s = make_string(env, arr.data[i]);
    napi_set_element(env, out, (uint32_t)i, s);
  }
  kylinmask_free_string_array(&arr);
  return out;
}

static napi_value js_stats(napi_env env, napi_callback_info info) {
  size_t argc = 1;
  napi_value argv[1];
  napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
  if (argc < 1) {
    return throw_last(env, "kylinmask: stats(handle) needs 1 argument");
  }
  KylinMaskEngine *engine = engine_of(env, argv[0]);
  if (engine == NULL) {
    return throw_last(env, "kylinmask: engine handle is not a bigint");
  }
  KylinMaskStats st = kylinmask_stats(engine);

  napi_value out = NULL;
  napi_create_object(env, &out);
  napi_value total = NULL;
  napi_create_bigint_uint64(env, st.total, &total);
  napi_set_named_property(env, out, "total", total);

  napi_value rules = NULL;
  napi_create_array_with_length(env, st.rule_count, &rules);
  for (size_t i = 0; i < st.rule_count; i++) {
    napi_value rule = NULL;
    napi_create_object(env, &rule);
    napi_set_named_property(env, rule, "name", make_string(env, st.names[i]));
    napi_value hits = NULL;
    napi_create_bigint_uint64(env, st.counts[i], &hits);
    napi_set_named_property(env, rule, "count", hits);
    napi_set_element(env, rules, (uint32_t)i, rule);
  }
  napi_set_named_property(env, out, "rules", rules);
  kylinmask_free_stats(&st);
  return out;
}

/* ── streaming ──────────────────────────────────────────────────────────── */

static KylinMaskStream *stream_of(napi_env env, napi_value value) {
  uint64_t raw = 0;
  if (napi_get_value_bigint_uint64(env, value, &raw, NULL) != napi_ok) {
    return NULL;
  }
  return (KylinMaskStream *)(uintptr_t)raw;
}

static napi_value js_create_stream(napi_env env, napi_callback_info info) {
  size_t argc = 1;
  napi_value argv[1];
  napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
  if (argc < 1) {
    return throw_last(env, "kylinmask: createStream(handle) needs 1 argument");
  }
  KylinMaskEngine *engine = engine_of(env, argv[0]);
  if (engine == NULL) {
    return throw_last(env, "kylinmask: engine handle is not a bigint");
  }
  int32_t err = KYLINMASK_OK;
  KylinMaskStream *stream = kylinmask_stream_create(engine, &err);
  if (stream == NULL) {
    return throw_last(env, "kylinmask: cannot create a stream");
  }
  napi_value out = NULL;
  napi_create_bigint_uint64(env, (uint64_t)(uintptr_t)stream, &out);
  return out;
}

static napi_value js_stream_push(napi_env env, napi_callback_info info) {
  size_t argc = 2;
  napi_value argv[2];
  napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
  if (argc < 2) {
    return throw_last(env, "kylinmask: streamPush(stream, chunk) needs 2 arguments");
  }
  KylinMaskStream *stream = stream_of(env, argv[0]);
  if (stream == NULL) {
    return throw_last(env, "kylinmask: stream handle is not a bigint");
  }
  size_t len = 0;
  char *chunk = copy_string(env, argv[1], &len);
  if (chunk == NULL) {
    return throw_last(env, "kylinmask: chunk must be a string");
  }
  char *masked = kylinmask_stream_push(stream, chunk, len);
  free(chunk);
  /* The C ABI returns NULL for "nothing safe to emit yet"; that is an empty
   * string here, never an error. */
  napi_value out = masked == NULL ? make_string(env, "")
                                  : make_string(env, masked);
  if (masked != NULL) {
    kylinmask_free_string(masked);
  }
  return out;
}

static napi_value js_stream_finish(napi_env env, napi_callback_info info) {
  size_t argc = 1;
  napi_value argv[1];
  napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
  if (argc < 1) {
    return throw_last(env, "kylinmask: streamFinish(stream) needs 1 argument");
  }
  KylinMaskStream *stream = stream_of(env, argv[0]);
  if (stream == NULL) {
    return throw_last(env, "kylinmask: stream handle is not a bigint");
  }
  char *masked = kylinmask_stream_finish(stream);
  napi_value out = masked == NULL ? make_string(env, "")
                                  : make_string(env, masked);
  if (masked != NULL) {
    kylinmask_free_string(masked);
  }
  return out;
}

static napi_value js_destroy_stream(napi_env env, napi_callback_info info) {
  size_t argc = 1;
  napi_value argv[1];
  napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
  if (argc >= 1) {
    KylinMaskStream *stream = stream_of(env, argv[0]);
    if (stream != NULL) {
      kylinmask_stream_destroy(stream);
    }
  }
  napi_value undef = NULL;
  napi_get_undefined(env, &undef);
  return undef;
}

static napi_value js_destroy(napi_env env, napi_callback_info info) {
  size_t argc = 1;
  napi_value argv[1];
  napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
  if (argc >= 1) {
    KylinMaskEngine *engine = engine_of(env, argv[0]);
    if (engine != NULL) {
      kylinmask_destroy(engine);
    }
  }
  napi_value undef = NULL;
  napi_get_undefined(env, &undef);
  return undef;
}

/* ── module registration ────────────────────────────────────────────────── */

NAPI_MODULE_INIT() {
  struct {
    const char *name;
    napi_callback fn;
  } fns[] = {
      {"version", js_version},
      {"defaultConfig", js_default_config},
      {"create", js_create},
      {"mask", js_mask},
      {"maskJson", js_mask_json},
      {"maskBatch", js_mask_batch},
      {"stats", js_stats},
      {"destroy", js_destroy},
      {"createStream", js_create_stream},
      {"streamPush", js_stream_push},
      {"streamFinish", js_stream_finish},
      {"destroyStream", js_destroy_stream},
  };

  for (size_t i = 0; i < sizeof(fns) / sizeof(fns[0]); i++) {
    napi_value fn = NULL;
    if (napi_create_function(env, fns[i].name, NAPI_AUTO_LENGTH, fns[i].fn, NULL,
                             &fn) != napi_ok) {
      return throw_last(env, "kylinmask: cannot export a NAPI function");
    }
    napi_set_named_property(env, exports, fns[i].name, fn);
  }
  return exports;
}
