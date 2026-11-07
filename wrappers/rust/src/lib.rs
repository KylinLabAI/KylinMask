//! Thin, safe Rust façade over the KylinMask C-ABI core.
//!
//! This crate contains **no masking logic**: it declares the C-ABI symbols,
//! owns the handles with `Drop`, and converts errors to `Result`. All rules,
//! streaming state and statistics live in the core.
//!
//! Link it to the staged core through `KYLINMASK_LIB_DIR` (or `KYLINMASK_LIB`)
//! — see `build.rs`.

use std::ffi::CStr;
use std::fmt;
use std::os::raw::{c_char, c_int};
use std::ptr;

#[repr(C)]
struct KylinMaskEngine {
    _private: [u8; 0],
}

#[repr(C)]
struct KylinMaskStream {
    _private: [u8; 0],
}

#[repr(C)]
struct KylinMaskStringArray {
    data: *mut *mut c_char,
    len: usize,
}

#[repr(C)]
struct KylinMaskStats {
    total: u64,
    rule_count: usize,
    names: *mut *mut c_char,
    counts: *mut u64,
}

#[link(name = "kylinmask")]
extern "C" {
    fn kylinmask_version() -> *const c_char;
    fn kylinmask_last_error() -> *const c_char;
    fn kylinmask_default_config() -> *mut c_char;
    fn kylinmask_create(json: *const c_char, json_len: usize, err: *mut c_int)
        -> *mut KylinMaskEngine;
    fn kylinmask_destroy(e: *mut KylinMaskEngine);
    fn kylinmask_mask_text(
        e: *mut KylinMaskEngine,
        data: *const c_char,
        len: usize,
        err: *mut c_int,
    ) -> *mut c_char;
    fn kylinmask_mask_json(
        e: *mut KylinMaskEngine,
        data: *const c_char,
        len: usize,
        err: *mut c_int,
    ) -> *mut c_char;
    fn kylinmask_free_string(p: *mut c_char);
    fn kylinmask_mask_batch(
        e: *mut KylinMaskEngine,
        texts: *const *const c_char,
        lens: *const usize,
        count: usize,
        err: *mut c_int,
    ) -> KylinMaskStringArray;
    fn kylinmask_free_string_array(a: *mut KylinMaskStringArray);
    fn kylinmask_stream_create(e: *mut KylinMaskEngine, err: *mut c_int) -> *mut KylinMaskStream;
    fn kylinmask_stream_push(s: *mut KylinMaskStream, chunk: *const c_char, len: usize)
        -> *mut c_char;
    fn kylinmask_stream_finish(s: *mut KylinMaskStream) -> *mut c_char;
    fn kylinmask_stream_destroy(s: *mut KylinMaskStream);
    fn kylinmask_stats(e: *mut KylinMaskEngine) -> KylinMaskStats;
    fn kylinmask_free_stats(s: *mut KylinMaskStats);
}

/// A core error: numeric [`code`](Error::code) plus the core's message.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Error {
    pub code: i32,
    pub message: String,
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "kylinmask error {}: {}", self.code, self.message)
    }
}

impl std::error::Error for Error {}

fn last_error() -> String {
    // SAFETY: the core returns a thread-local static string we only read.
    let p = unsafe { kylinmask_last_error() };
    if p.is_null() {
        String::new()
    } else {
        unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned()
    }
}

fn take_string(p: *mut c_char) -> String {
    if p.is_null() {
        String::new()
    } else {
        let s = unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned();
        // SAFETY: `p` came from a kylinmask_* allocator and is no longer used.
        unsafe { kylinmask_free_string(p) };
        s
    }
}

/// The core library version, e.g. `kylinmask/0.1.0`.
pub fn version() -> String {
    // SAFETY: static string owned by the library, never freed.
    let p = unsafe { kylinmask_version() };
    if p.is_null() {
        String::new()
    } else {
        unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned()
    }
}

/// The default JSON config template.
pub fn default_config() -> String {
    take_string(unsafe { kylinmask_default_config() })
}

/// One stats snapshot: total hits plus per-rule counts in engine order.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Stats {
    pub total: u64,
    pub rules: Vec<(String, u64)>,
}

/// A masking engine. Destroyed on `Drop`.
#[derive(Debug)]
pub struct Engine {
    raw: *mut KylinMaskEngine,
}

impl Engine {
    /// Build the engine from the built-in default config.
    pub fn new() -> Result<Self, Error> {
        Self::from_json("")
    }

    /// Build the engine from a JSON config (`""` means the default config).
    pub fn from_json(config: &str) -> Result<Self, Error> {
        let mut err: c_int = 0;
        let raw = if config.is_empty() {
            // SAFETY: NULL + 0 selects the default config.
            unsafe { kylinmask_create(ptr::null(), 0, &mut err) }
        } else {
            // SAFETY: the config bytes outlive the call.
            unsafe {
                kylinmask_create(config.as_ptr() as *const c_char, config.len(), &mut err)
            }
        };
        if raw.is_null() {
            return Err(Error { code: err as i32, message: last_error() });
        }
        Ok(Self { raw })
    }

    /// Mask UTF-8 bytes; keeps raw input semantics (NUL / invalid UTF-8 are
    /// reported by the core, never silently fixed).
    pub fn mask_bytes(&self, data: &[u8]) -> Result<String, Error> {
        let mut err: c_int = 0;
        // SAFETY: `e` is a live handle; `data` outlives the call.
        let p = unsafe {
            kylinmask_mask_text(self.raw, data.as_ptr() as *const c_char, data.len(), &mut err)
        };
        if p.is_null() {
            return Err(Error { code: err as i32, message: last_error() });
        }
        Ok(take_string(p))
    }

    /// Mask one string.
    pub fn mask(&self, text: &str) -> Result<String, Error> {
        self.mask_bytes(text.as_bytes())
    }

    /// Structured (key-based) masking of a JSON document.
    pub fn mask_json(&self, json: &str) -> Result<String, Error> {
        let mut err: c_int = 0;
        // SAFETY: `e` is a live handle; `json` outlives the call.
        let p = unsafe {
            kylinmask_mask_json(self.raw, json.as_ptr() as *const c_char, json.len(), &mut err)
        };
        if p.is_null() {
            return Err(Error { code: err as i32, message: last_error() });
        }
        Ok(take_string(p))
    }

    /// Mask a batch, preserving order.
    pub fn mask_batch(&self, texts: &[&str]) -> Result<Vec<String>, Error> {
        let c_texts: Vec<*const c_char> =
            texts.iter().map(|t| t.as_ptr() as *const c_char).collect();
        let lens: Vec<usize> = texts.iter().map(|t| t.len()).collect();
        let mut err: c_int = 0;
        // SAFETY: the pointer/length arrays outlive the call and match `count`.
        let mut arr = unsafe {
            kylinmask_mask_batch(
                self.raw,
                c_texts.as_ptr(),
                lens.as_ptr(),
                c_texts.len(),
                &mut err,
            )
        };
        if arr.data.is_null() && err != 0 {
            return Err(Error { code: err as i32, message: last_error() });
        }
        let out = unsafe {
            (0..arr.len)
                .map(|i| {
                    let p = *arr.data.add(i);
                    CStr::from_ptr(p).to_string_lossy().into_owned()
                })
                .collect()
        };
        // SAFETY: the array came from the core and is no longer used.
        unsafe { kylinmask_free_string_array(&mut arr) };
        Ok(out)
    }

    /// Open a streaming masker bound to this engine.
    pub fn stream(&self) -> Result<Stream<'_>, Error> {
        let mut err: c_int = 0;
        // SAFETY: `e` is a live handle and outlives the stream (borrowed).
        let raw = unsafe { kylinmask_stream_create(self.raw, &mut err) };
        if raw.is_null() {
            return Err(Error { code: err as i32, message: last_error() });
        }
        Ok(Stream { raw, _engine: std::marker::PhantomData })
    }

    /// Hit statistics since the engine was created.
    pub fn stats(&self) -> Stats {
        // SAFETY: `e` is a live handle.
        let mut s = unsafe { kylinmask_stats(self.raw) };
        let rules = unsafe {
            (0..s.rule_count)
                .map(|i| {
                    let name = CStr::from_ptr(*s.names.add(i))
                        .to_string_lossy()
                        .into_owned();
                    (name, *s.counts.add(i))
                })
                .collect()
        };
        let total = s.total;
        // SAFETY: the snapshot came from the core and is no longer used.
        unsafe { kylinmask_free_stats(&mut s) };
        Stats { total, rules }
    }
}

impl Drop for Engine {
    fn drop(&mut self) {
        // SAFETY: `raw` is owned by this Engine and destroyed exactly once.
        unsafe { kylinmask_destroy(self.raw) };
        self.raw = ptr::null_mut();
    }
}

/// A streaming masker. Finished or dropped, never both.
#[derive(Debug)]
pub struct Stream<'a> {
    raw: *mut KylinMaskStream,
    _engine: std::marker::PhantomData<&'a Engine>,
}

impl Stream<'_> {
    /// Feed one chunk; returns the masked prefix safe to emit now.
    pub fn push(&mut self, chunk: &[u8]) -> String {
        // SAFETY: `raw` is live; the chunk outlives the call.
        let p = unsafe {
            kylinmask_stream_push(self.raw, chunk.as_ptr() as *const c_char, chunk.len())
        };
        take_string(p)
    }

    /// Flush the remaining buffered text.
    pub fn finish(&mut self) -> String {
        // SAFETY: `raw` is live.
        take_string(unsafe { kylinmask_stream_finish(self.raw) })
    }
}

impl Drop for Stream<'_> {
    fn drop(&mut self) {
        // SAFETY: `raw` is owned by this Stream and destroyed exactly once.
        unsafe { kylinmask_stream_destroy(self.raw) };
        self.raw = ptr::null_mut();
    }
}
