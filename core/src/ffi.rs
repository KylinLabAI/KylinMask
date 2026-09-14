//! C-FFI surface — the universal cross-language entry point.
//!
//! All returned strings/arrays are heap-allocated and MUST be freed with the
//! matching `kylinmask_free_*` function. The underlying allocator is the Rust
//! global allocator, so free functions must be called from the same binary
//! that produced the pointer (i.e. the cdylib). Language wrappers always route
//! frees back through these functions.

use crate::config::EngineConfig;
use crate::engine::Engine;
use crate::stream::StreamMasker;
use once_cell::sync::Lazy;
use std::cell::RefCell;
use std::ffi::{CStr, CString};
use std::os::raw::{c_char, c_void};

struct EngineHandle(Engine);
struct StreamHandle(RefCell<StreamMasker>);

static VERSION_CSTR: Lazy<CString> =
    Lazy::new(|| CString::new(format!("kylinmask/{}", env!("CARGO_PKG_VERSION"))).unwrap());

/// Library version string, e.g. `kylinmask/1.0.0`.
///
/// # Safety
/// The returned pointer is statically allocated and must NOT be freed.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_version() -> *const c_char {
    VERSION_CSTR.as_ptr()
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

/// Create an engine. `json` may be null/empty for the built-in default.
/// Returns null on config error. Free with [`kylinmask_destroy`].
///
/// # Safety
/// `json` must be a valid NUL-terminated UTF-8 string or null.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_create(json: *const c_char) -> *mut c_void {
    let engine = if json.is_null() {
        Engine::default()
    } else {
        let s = CStr::from_ptr(json).to_str().unwrap_or("");
        if s.is_empty() {
            Engine::default()
        } else {
            match Engine::from_json(s) {
                Ok(e) => e,
                Err(_) => return std::ptr::null_mut(),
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

/// Mask a single NUL-terminated string. Returns a heap string (free with
/// [`kylinmask_free_string`]). Returns null on bad arguments.
///
/// # Safety
/// `e` must be a valid engine; `text` must be a valid NUL-terminated UTF-8.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_mask_text(e: *mut c_void, text: *const c_char) -> *mut c_char {
    if e.is_null() || text.is_null() {
        return std::ptr::null_mut();
    }
    let eng = &*(e as *const EngineHandle);
    let s = CStr::from_ptr(text).to_str().unwrap_or("");
    let out = eng.0.mask_text(s);
    CString::new(out)
        .map(|c| c.into_raw())
        .unwrap_or(std::ptr::null_mut())
}

/// Structured (key-based) masking of a NUL-terminated JSON string. Returns a
/// heap string (free with [`kylinmask_free_string`]). Returns null when the
/// engine has no structured config (nothing to do) — callers should treat
/// null as "unsupported", not "error" — or on bad arguments / invalid JSON
/// while structured mode is active.
///
/// # Safety
/// `e` must be a valid engine; `json` must be a valid NUL-terminated UTF-8.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_mask_json(e: *mut c_void, json: *const c_char) -> *mut c_char {
    if e.is_null() || json.is_null() {
        return std::ptr::null_mut();
    }
    let eng = &*(e as *const EngineHandle);
    if eng.0.has_structured() {
        let s = CStr::from_ptr(json).to_str().unwrap_or("");
        match eng.0.mask_json_str(s) {
            Ok(out) => CString::new(out)
                .map(|c| c.into_raw())
                .unwrap_or(std::ptr::null_mut()),
            Err(_) => std::ptr::null_mut(),
        }
    } else {
        // No structured config on this engine: unsupported, per the header
        // contract — never echo the input back unmasked (silent failure).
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

/// Mask a batch of `count` NUL-terminated strings. Returns an array (free with
/// [`kylinmask_free_string_array`]).
///
/// # Safety
/// `e` valid engine; `texts` must point to `count` valid C strings.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_mask_batch(
    e: *mut c_void,
    texts: *const *const c_char,
    count: usize,
) -> KylinMaskStringArray {
    if e.is_null() || (count > 0 && texts.is_null()) {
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
    for &tp in slice {
        let s = if tp.is_null() {
            ""
        } else {
            CStr::from_ptr(tp).to_str().unwrap_or("")
        };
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
/// [`kylinmask_stream_destroy`].
///
/// # Safety
/// `e` must be a valid engine.
#[no_mangle]
pub unsafe extern "C" fn kylinmask_stream_create(e: *mut c_void) -> *mut c_void {
    if e.is_null() {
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

/// Hit statistics snapshot.
#[repr(C)]
pub struct KylinMaskStats {
    pub total: u64,
    pub rule_count: usize,
    pub names: *mut *mut c_char,
    pub counts: *mut u64,
}

/// Read hit statistics. Free with [`kylinmask_free_stats`].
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
