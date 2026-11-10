//! C-FFI surface — the universal cross-language entry point.
//!
//! All returned strings/arrays are heap-allocated and MUST be freed with the
//! matching `kylinmask_free_*` function. The underlying allocator is the Rust
//! global allocator, so free functions must be called from the same binary
//! that produced the pointer (i.e. the cdylib). Language wrappers always route
//! frees back through these functions.
//!
//! ## C-ABI contract (v2)
//! - **Inputs are UTF-8 + explicit byte length** (`data, len`). NUL bytes are
//!   not treated as terminators; the whole `len`-byte span is read.
//! - **Errors**: every fallible function takes a nullable `int32_t* err`
//!   out-parameter and additionally records a thread-local last-error message
//!   retrievable via [`kylinmask_last_error`]. Returned strings remain
//!   NUL-terminated UTF-8 (safe for masked text, which never contains NUL).

use crate::config::EngineConfig;
use crate::engine::Engine;
use crate::error::MaskErrorKind;
use crate::stream::StreamMasker;
use once_cell::sync::Lazy;
use std::cell::RefCell;
use std::ffi::CString;
use std::os::raw::{c_char, c_int, c_void};
use std::thread_local;

/// C-ABI error codes (mirrors `KylinMaskErrorCode` in `kylinmask.h`).
#[repr(i32)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum KylinMaskErrorCode {
    Ok = 0,
    InvalidArg = 1,
    Config = 2,
    Regex = 3,
    Json = 4,
    Unsupported = 5,
    Internal = 6,
}

// Thread-local last-error message (NUL-terminated C string).
thread_local! {
    static LAST_ERROR: RefCell<Option<CString>> = const { RefCell::new(None) };
}

/// Static empty string for [`kylinmask_last_error`] when no error is recorded.
static EMPTY_ERROR: &[u8] = b"\0";

/// Record a last-error message for the calling thread.
fn record_error(msg: &str, err: *mut c_int, code: KylinMaskErrorCode) {
    let c = CString::new(msg).unwrap_or_default();
    LAST_ERROR.with(|cell| *cell.borrow_mut() = Some(c));
    if !err.is_null() {
        unsafe { *err = code as c_int };
    }
}

/// Map a [`MaskErrorKind`] to a C-ABI [`KylinMaskErrorCode`].
fn code_of(kind: MaskErrorKind) -> KylinMaskErrorCode {
    match kind {
        MaskErrorKind::InvalidArg => KylinMaskErrorCode::InvalidArg,
        MaskErrorKind::Config => KylinMaskErrorCode::Config,
        MaskErrorKind::Regex => KylinMaskErrorCode::Regex,
        MaskErrorKind::Io => KylinMaskErrorCode::Internal,
        MaskErrorKind::Other => KylinMaskErrorCode::Internal,
    }
}

struct EngineHandle(Engine);
struct StreamHandle(RefCell<StreamMasker>);

static VERSION_CSTR: Lazy<CString> =
    Lazy::new(|| CString::new(format!("kylinmask/{}", env!("CARGO_PKG_VERSION"))).unwrap());

/// Library version string, e.g. `kylinmask/2.0.0`.
///
/// # Safety
/// The returned pointer is statically allocated and must NOT be freed.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_version() -> *const c_char {
    VERSION_CSTR.as_ptr()
}

/// Last error message for the calling thread (UTF-8, NUL-terminated), or `""`
/// if no error has been recorded. Do NOT free.
///
/// # Safety
/// Always safe to call; returns a pointer to a thread-local/static buffer.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_last_error() -> *const c_char {
    LAST_ERROR.with(|cell| match cell.borrow().as_ref() {
        Some(c) => c.as_ptr(),
        None => EMPTY_ERROR.as_ptr() as *const c_char,
    })
}

/// Emit a default config template as a JSON string (free with
/// [`kylinmask_free_string`]).
///
/// # Safety
/// `out` is a heap pointer; free it with `kylinmask_free_string`.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_default_config() -> *mut c_char {
    let json = EngineConfig::default_config_json();
    CString::new(json)
        .map(|c| c.into_raw())
        .unwrap_or(std::ptr::null_mut())
}

/// Create an engine. `json` may be null (or `json_len == 0`) for the built-in
/// default. `err` may be null. Returns null on error. Free with
/// [`kylinmask_destroy`].
///
/// # Safety
/// `json` must be a valid UTF-8 byte slice of `json_len` bytes or null.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_create(
    json: *const c_char,
    json_len: usize,
    err: *mut c_int,
) -> *mut c_void {
    let engine = if json.is_null() || json_len == 0 {
        Engine::default()
    } else {
        let bytes = std::slice::from_raw_parts(json as *const u8, json_len);
        let s = match std::str::from_utf8(bytes) {
            Ok(s) => s,
            Err(_) => {
                record_error("config is not valid UTF-8", err, KylinMaskErrorCode::InvalidArg);
                return std::ptr::null_mut();
            }
        };
        match Engine::from_json(s) {
            Ok(e) => e,
            Err(e) => {
                record_error(&e.to_string(), err, code_of(e.kind));
                return std::ptr::null_mut();
            }
        }
    };
    Box::into_raw(Box::new(EngineHandle(engine))) as *mut c_void
}

/// Destroy an engine created by [`kylinmask_create`].
///
/// # Safety
/// `e` must be a pointer returned by `kylinmask_create` or null.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_destroy(e: *mut c_void) {
    if !e.is_null() {
        drop(Box::from_raw(e as *mut EngineHandle));
    }
}

/// Mask `len` UTF-8 bytes at `data`. Returns a heap string (free with
/// [`kylinmask_free_string`]) or null on error. `err` may be null.
///
/// # Safety
/// `e` must be a valid engine; `data` must point to `len` UTF-8 bytes (or be
/// null with `len == 0`).
#[no_mangle]
pub unsafe extern "C" fn kylinmask_mask_text(
    e: *mut c_void,
    data: *const c_char,
    len: usize,
    err: *mut c_int,
) -> *mut c_char {
    if e.is_null() || (data.is_null() && len != 0) {
        record_error("null engine or input", err, KylinMaskErrorCode::InvalidArg);
        return std::ptr::null_mut();
    }
    let bytes: &[u8] = if data.is_null() {
        &[]
    } else {
        std::slice::from_raw_parts(data as *const u8, len)
    };
    let s = match std::str::from_utf8(bytes) {
        Ok(s) => s,
        Err(_) => {
            record_error("input is not valid UTF-8", err, KylinMaskErrorCode::InvalidArg);
            return std::ptr::null_mut();
        }
    };
    let eng = &*(e as *const EngineHandle);
    let out = eng.0.mask_text(s);
    CString::new(out)
        .map(|c| c.into_raw())
        .unwrap_or_else(|_| {
            record_error("masked output contained a NUL byte", err, KylinMaskErrorCode::Internal);
            std::ptr::null_mut()
        })
}

/// Structured (key-based) masking of `len` UTF-8 bytes at `data`. Returns null
/// when the engine has no structured config (unsupported) or the input is
/// invalid JSON — callers should treat null as an error, never as the input
/// echoed back unmasked. `err` may be null. Free with [`kylinmask_free_string`].
///
/// # Safety
/// `e` must be a valid engine; `data` must point to `len` UTF-8 bytes (or be
/// null with `len == 0`).
#[no_mangle]
pub unsafe extern "C" fn kylinmask_mask_json(
    e: *mut c_void,
    data: *const c_char,
    len: usize,
    err: *mut c_int,
) -> *mut c_char {
    if e.is_null() || (data.is_null() && len != 0) {
        record_error("null engine or input", err, KylinMaskErrorCode::InvalidArg);
        return std::ptr::null_mut();
    }
    let bytes: &[u8] = if data.is_null() {
        &[]
    } else {
        std::slice::from_raw_parts(data as *const u8, len)
    };
    let s = match std::str::from_utf8(bytes) {
        Ok(s) => s,
        Err(_) => {
            record_error("input is not valid UTF-8", err, KylinMaskErrorCode::InvalidArg);
            return std::ptr::null_mut();
        }
    };
    let eng = &*(e as *const EngineHandle);
    if eng.0.has_structured() {
        match eng.0.mask_json_str(s) {
            Ok(out) => CString::new(out)
                .map(|c| c.into_raw())
                .unwrap_or_else(|_| {
                    record_error(
                        "masked output contained a NUL byte",
                        err,
                        KylinMaskErrorCode::Internal,
                    );
                    std::ptr::null_mut()
                }),
            Err(e) => {
                record_error(&e.to_string(), err, code_of(e.kind));
                std::ptr::null_mut()
            }
        }
    } else {
        // No structured config on this engine: unsupported, per the header
        // contract — never echo the input back unmasked (silent failure).
        record_error(
            "engine has no structured config",
            err,
            KylinMaskErrorCode::Unsupported,
        );
        std::ptr::null_mut()
    }
}

/// Free a string returned by any `kylinmask_*` function.
///
/// # Safety
/// `p` must be a pointer returned by a `kylinmask_*` allocator or null.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_free_string(p: *mut c_char) {
    if !p.is_null() {
        drop(CString::from_raw(p));
    }
}

/// Opaque array of heap strings.
#[repr(C)]
pub struct KylinMaskStringArray {
    pub data: *mut *mut c_char,
    pub len: usize,
}

/// Hit statistics snapshot (free with `kylinmask_free_stats`).
#[repr(C)]
pub struct KylinMaskStats {
    pub total: u64,
    pub rule_count: usize,
    pub names: *mut *mut c_char,
    pub counts: *mut u64,
}

/// Mask a batch of `count` strings. `texts[i]` points to `lens[i]` UTF-8 bytes.
/// `lens` MUST be non-null when `count > 0` — the former NUL-terminated fallback
/// (taking each element's length via the NUL terminator when `lens` was null)
/// was removed with the contract/ABI documentation pass (TODO-013): the shared
/// case set exercises byte-exact lengths, and a silent length source cannot
/// round-trip embedded NULs. `err` may be null. Free with
/// [`kylinmask_free_string_array`].
///
/// # Safety
/// `e` valid engine; `texts` must point to `count` valid pointers (or be null
/// when `count == 0`); `lens` must be non-null and point to `count` lengths
/// when `count > 0`. A null ELEMENT pointer inside `texts` is masked as the
/// empty string (documented behaviour, exercised by the case set).
#[no_mangle]
pub unsafe extern "C" fn kylinmask_mask_batch(
    e: *mut c_void,
    texts: *const *const c_char,
    lens: *const usize,
    count: usize,
    err: *mut c_int,
) -> KylinMaskStringArray {
    if e.is_null() || (count > 0 && (texts.is_null() || lens.is_null())) {
        record_error("null engine, inputs or lengths", err, KylinMaskErrorCode::InvalidArg);
        return KylinMaskStringArray {
            data: std::ptr::null_mut(),
            len: 0,
        };
    }
    let eng = &*(e as *const EngineHandle);
    let slice = if count == 0 {
        &[]
    } else {
        std::slice::from_raw_parts(texts, count)
    };
    let mut out: Vec<*mut c_char> = Vec::with_capacity(count);
    for i in 0..count {
        let tp = slice[i];
        let bytes: &[u8] = if tp.is_null() {
            &[]
        } else {
            std::slice::from_raw_parts(tp as *const u8, *lens.add(i))
        };
        // Batch is lenient on invalid UTF-8: a bad element masks as empty
        // rather than failing the whole batch.
        let s = std::str::from_utf8(bytes).unwrap_or("");
        let masked = eng.0.mask_text(s);
        out.push(
            CString::new(masked)
                .map(|c| c.into_raw())
                .unwrap_or(std::ptr::null_mut()),
        );
    }
    let data = out.as_mut_ptr();
    let len = out.len();
    std::mem::forget(out);
    KylinMaskStringArray { data, len }
}

/// Free a batch result.
///
/// # Safety
/// `a` must be from `kylinmask_mask_batch` or null.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_free_string_array(a: *mut KylinMaskStringArray) {
    if a.is_null() {
        return;
    }
    let arr = &mut *a;
    if !arr.data.is_null() {
        let slice = std::slice::from_raw_parts_mut(arr.data, arr.len);
        for p in slice.iter() {
            if !p.is_null() {
                drop(CString::from_raw(*p));
            }
        }
        drop(Vec::from_raw_parts(arr.data, arr.len, arr.len));
    }
}

/// Create a streaming masker bound to an engine. Free with
/// [`kylinmask_stream_destroy`]. `err` may be null.
///
/// # Safety
/// `e` must be a valid engine.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_stream_create(
    e: *mut c_void,
    err: *mut c_int,
) -> *mut c_void {
    if e.is_null() {
        record_error("null engine", err, KylinMaskErrorCode::InvalidArg);
        return std::ptr::null_mut();
    }
    let eng = &*(e as *const EngineHandle);
    let sm = eng.0.stream();
    Box::into_raw(Box::new(StreamHandle(RefCell::new(sm)))) as *mut c_void
}

/// Push a raw byte chunk (`len` bytes, may contain NUL). Returns the masked
/// prefix that is safe to emit (free with [`kylinmask_free_string`]).
///
/// # Safety
/// `s` valid stream; `chunk` must point to `len` bytes (or be null with len 0).
#[no_mangle]
pub unsafe extern "C" fn kylinmask_stream_push(
    s: *mut c_void,
    chunk: *const c_char,
    len: usize,
) -> *mut c_char {
    if s.is_null() {
        return std::ptr::null_mut();
    }
    let h = &*(s as *const StreamHandle);
    let bytes = if chunk.is_null() || len == 0 {
        &[]
    } else {
        std::slice::from_raw_parts(chunk as *const u8, len)
    };
    let out = h.0.borrow_mut().push(bytes);
    CString::new(out)
        .map(|c| c.into_raw())
        .unwrap_or(std::ptr::null_mut())
}

/// Finish streaming; returns any remaining masked text (free with
/// [`kylinmask_free_string`]).
///
/// # Safety
/// `s` must be a valid stream.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_stream_finish(s: *mut c_void) -> *mut c_char {
    if s.is_null() {
        return std::ptr::null_mut();
    }
    let h = &*(s as *const StreamHandle);
    let out = h.0.borrow_mut().finish();
    CString::new(out)
        .map(|c| c.into_raw())
        .unwrap_or(std::ptr::null_mut())
}

/// Destroy a streaming masker.
///
/// # Safety
/// `s` must be from `kylinmask_stream_create` or null.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_stream_destroy(s: *mut c_void) {
    if !s.is_null() {
        drop(Box::from_raw(s as *mut StreamHandle));
    }
}

/// Hit statistics snapshot. Free with [`kylinmask_free_stats`].
///
/// # Safety
/// `e` must be a valid engine.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_stats(e: *mut c_void) -> KylinMaskStats {
    if e.is_null() {
        return KylinMaskStats {
            total: 0,
            rule_count: 0,
            names: std::ptr::null_mut(),
            counts: std::ptr::null_mut(),
        };
    }
    let eng = &*(e as *const EngineHandle);
    let st = eng.0.stats();
    let counts: Vec<u64> = st.snapshot();
    let names: Vec<*mut c_char> = st
        .names
        .iter()
        .map(|n| CString::new(n.as_str()).unwrap_or_default().into_raw())
        .collect();
    let counts_ptr = counts.as_ptr() as *mut u64;
    let names_ptr = names.as_ptr() as *mut *mut c_char;
    std::mem::forget(counts);
    std::mem::forget(names);
    KylinMaskStats {
        total: st.total(),
        rule_count: st.names.len(),
        names: names_ptr,
        counts: counts_ptr,
    }
}

/// Free a statistics snapshot.
///
/// # Safety
/// `s` must be from `kylinmask_stats` or null.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_free_stats(s: *mut KylinMaskStats) {
    if s.is_null() {
        return;
    }
    let st = &mut *s;
    if !st.names.is_null() {
        let slice = std::slice::from_raw_parts_mut(st.names, st.rule_count);
        for p in slice.iter() {
            if !p.is_null() {
                drop(CString::from_raw(*p));
            }
        }
        drop(Vec::from_raw_parts(st.names, st.rule_count, st.rule_count));
    }
    if !st.counts.is_null() {
        drop(Vec::from_raw_parts(st.counts, st.rule_count, st.rule_count));
    }
}

