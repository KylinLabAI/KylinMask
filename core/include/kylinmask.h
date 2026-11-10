/*
 * kylinmask.h — C API for the KylinMask text-masking engine.
 *
 * Single, stable, cross-language ABI. Every binding (C++, Go, Java/JNA,
 * Python/ctypes, Node/NAPI, Swift, Dart) calls into these functions. All
 * returned strings / arrays are heap-allocated by the library and MUST be freed
 * with the matching kylinmask_free_* function from the same binary (the cdylib).
 *
 * ## Contract (v2)
 * - **Inputs are UTF-8 + explicit byte length** (`data, len`). NUL bytes are NOT
 *   treated as terminators; the whole `len`-byte span is read.
 * - **Errors** carry both a numeric code (via the nullable `err` out-parameter)
 *   and a human-readable message (`kylinmask_last_error`). Returned strings are
 *   still NUL-terminated UTF-8 — safe for masked text, which never contains NUL.
 */
#ifndef KYLINMASK_H
#define KYLINMASK_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Opaque handles. */
typedef struct KylinMaskEngine KylinMaskEngine;
typedef struct KylinMaskStream KylinMaskStream;

/* Error codes: returned via the `err` out-parameter of fallible functions and
 * described in detail by kylinmask_last_error(). The numbering is part of the
 * ABI contract: values are never renumbered or removed across releases. */
typedef enum KylinMaskErrorCode {
    KYLINMASK_OK = 0,
    KYLINMASK_ERR_INVALID_ARG = 1,
    KYLINMASK_ERR_CONFIG = 2,
    KYLINMASK_ERR_REGEX = 3,
    /* Reserved/unreachable today: declared for ABI stability but no current
     * core path emits it (invalid input JSON reports 1, malformed config 2,
     * mask_json without a structured config reports 5). Do not repurpose
     * casually — bump the ABI major version instead if the meaning changes. */
    KYLINMASK_ERR_JSON = 4,
    KYLINMASK_ERR_UNSUPPORTED = 5,
    KYLINMASK_ERR_INTERNAL = 6,
} KylinMaskErrorCode;

/* Heap array of C strings (free with kylinmask_free_string_array). Each element
 * is a NUL-terminated UTF-8 string (masked text never contains NUL). */
typedef struct KylinMaskStringArray {
    char **data;
    size_t len;
} KylinMaskStringArray;

/* Hit statistics snapshot (free with kylinmask_free_stats). */
typedef struct KylinMaskStats {
    uint64_t total;
    size_t rule_count;
    char **names;
    uint64_t *counts;
} KylinMaskStats;

/* Library version, e.g. "kylinmask/2.0.0". Do NOT free. */
const char *kylinmask_version(void);

/* Last error message (UTF-8, NUL-terminated) for the calling thread, set by the
 * most recent failing fallible call. Returns "" when no error is recorded.
 * Do NOT free. */
const char *kylinmask_last_error(void);

/* A default JSON config template (free with kylinmask_free_string). */
char *kylinmask_default_config(void);

/* Create an engine. `json` may be NULL (or `json_len == 0`) for the built-in
 * default. `err` may be NULL. Returns NULL on error — see kylinmask_last_error. */
KylinMaskEngine *kylinmask_create(const char *json, size_t json_len, int32_t *err);

/* Destroy an engine. */
void kylinmask_destroy(KylinMaskEngine *e);

/* Mask `len` UTF-8 bytes at `data`. `err` may be NULL. Returns a heap string
 * (NUL-terminated, free with kylinmask_free_string) or NULL on error. */
char *kylinmask_mask_text(KylinMaskEngine *e, const char *data, size_t len,
                          int32_t *err);

/* Structured (key-based) masking of `len` UTF-8 bytes at `data`. Requires an
 * engine created with a structured config; returns NULL when the engine has no
 * structured config (unsupported) or the input is invalid JSON. `err` may be
 * NULL. Free the result with kylinmask_free_string. */
char *kylinmask_mask_json(KylinMaskEngine *e, const char *data, size_t len,
                          int32_t *err);

/* Free a string returned by any kylinmask_* allocator. */
void kylinmask_free_string(char *p);

/* Mask a batch of `count` strings. `texts[i]` points to `lens[i]` UTF-8 bytes;
 * when `lens` is NULL each element is treated as a NUL-terminated C string.
 * `err` may be NULL. Free with kylinmask_free_string_array. */
KylinMaskStringArray kylinmask_mask_batch(KylinMaskEngine *e,
                                         const char *const *texts,
                                         const size_t *lens, size_t count,
                                         int32_t *err);

/* Free a batch result. */
void kylinmask_free_string_array(KylinMaskStringArray *a);

/* Create a streaming masker bound to an engine. `err` may be NULL.
 * Free with kylinmask_stream_destroy. */
KylinMaskStream *kylinmask_stream_create(KylinMaskEngine *e, int32_t *err);

/* Push a raw byte chunk (len bytes, may contain NUL). Returns the masked
 * prefix that is safe to emit now. Free with kylinmask_free_string. */
char *kylinmask_stream_push(KylinMaskStream *s, const char *chunk, size_t len);

/* Finish streaming; returns any remaining masked text. Free with
 * kylinmask_free_string. */
char *kylinmask_stream_finish(KylinMaskStream *s);

/* Destroy a streaming masker. */
void kylinmask_stream_destroy(KylinMaskStream *s);

/* Read hit statistics. Free with kylinmask_free_stats. */
KylinMaskStats kylinmask_stats(KylinMaskEngine *e);

/* Free a statistics snapshot. */
void kylinmask_free_stats(KylinMaskStats *s);

#ifdef __cplusplus
}
#endif

#endif /* KYLINMASK_H */
