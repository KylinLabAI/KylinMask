//! sampleMacRustTest — consumer E2E app (cell L2, darwin, Rust thin -sys).
//!
//! Strict EXTERNAL consumer of the published kylinmask bytes: build.rs resolves
//! the kyart-restored vendor slice via KYLINMASK_VENDOR + KYLINMASK_PLATFORM,
//! and the binding loads the published dylib with dlopen, dispatching through
//! the public C ABI of <vendor>/include/kylinmask.h (Contract v2). No core
//! sources, no wrapper glue. Expected values are read verbatim from the shared
//! case set (--cases); nothing is recomputed.
//!
//! Modes:
//! - default                — cases C01..C06 (mode "default" in the case set)
//! - --negative-missing-lib — case C08: the binding's library resolution pointed
//!   at a deliberately nonexistent path must hard-fail; any fallback is a
//!   functional failure.
//!
//! Exit codes: 0 all cases ok · 1 functional/conformance failure ·
//!             2 environment/setup failure (SDK unresolved, native lib not loaded).

use std::env;
use std::ffi::{CStr, CString};
use std::fs;
use std::os::raw::{c_char, c_int, c_void};
use std::path::{Path, PathBuf};
use std::process::exit;

const SDK_VERSION_PIN: &str = "v0.1.0-rc4";
const RTLD_NOW: c_int = 2;
/// Batch separator per cases/v1.json ("batch_separator": "US" = U+001F).
const BATCH_SEP: &str = "\u{001F}";

// ── libSystem (macOS) / libdl (Linux): the binding's dynamic loader ─────────
extern "C" {
    fn dlopen(filename: *const c_char, flags: c_int) -> *mut c_void;
    fn dlsym(handle: *mut c_void, symbol: *const c_char) -> *mut c_void;
    fn dlerror() -> *const c_char;
    fn dlclose(handle: *mut c_void) -> c_int;
}

// ── public C ABI surface (kylinmask.h, Contract v2) ─────────────────────────

#[repr(C)]
struct KylinMaskEngine {
    _opaque: [u8; 0],
}

#[repr(C)]
struct KylinMaskStringArray {
    data: *mut *mut c_char,
    len: usize,
}

type CreateFn = unsafe extern "C" fn(*const c_char, usize, *mut c_int) -> *mut KylinMaskEngine;
type MaskFn = unsafe extern "C" fn(*mut KylinMaskEngine, *const c_char, usize, *mut c_int) -> *mut c_char;
type BatchFn = unsafe extern "C" fn(
    *mut KylinMaskEngine,
    *const *const c_char,
    *const usize,
    usize,
    *mut c_int,
) -> KylinMaskStringArray;

/// Function pointers resolved from the published slice (dlopen + dlsym).
struct Api {
    version: unsafe extern "C" fn() -> *const c_char,
    last_error: unsafe extern "C" fn() -> *const c_char,
    create: CreateFn,
    destroy: unsafe extern "C" fn(*mut KylinMaskEngine),
    mask_text: MaskFn,
    mask_json: MaskFn,
    free_string: unsafe extern "C" fn(*mut c_char),
    mask_batch: BatchFn,
    free_string_array: unsafe extern "C" fn(*mut KylinMaskStringArray),
}

impl Api {
    /// The binding's library resolution: dlopen the published slice. The
    /// override path (KYLINMASK_LIB) wins, else the vendor slice — there is
    /// deliberately no fallback, which is what case C08 asserts.
    fn load(lib_path: &Path) -> Result<Api, String> {
        let cpath = CString::new(lib_path.as_os_str().to_string_lossy().into_owned())
            .map_err(|_| "library path contains NUL".to_string())?;
        let handle = unsafe { dlopen(cpath.as_ptr(), RTLD_NOW) };
        if handle.is_null() {
            let msg = unsafe { peek_c(dlerror()) };
            return Err(format!(
                "native load failed: {} (dlopen: {})",
                lib_path.display(),
                if msg.is_empty() { "unknown loader error".to_string() } else { msg }
            ));
        }
        // The handle is intentionally never dlclose'd: the slice lives for the
        // whole process.
        unsafe fn sym<T>(h: *mut c_void, name: &str) -> Result<T, String> {
            let c = CString::new(name).unwrap();
            let p = dlsym(h, c.as_ptr());
            if p.is_null() {
                return Err(format!("symbol {name} missing from the published slice"));
            }
            Ok(std::mem::transmute_copy::<*mut c_void, T>(&p))
        }
        unsafe {
            Ok(Api {
                version: sym(handle, "kylinmask_version")?,
                last_error: sym(handle, "kylinmask_last_error")?,
                create: sym(handle, "kylinmask_create")?,
                destroy: sym(handle, "kylinmask_destroy")?,
                mask_text: sym(handle, "kylinmask_mask_text")?,
                mask_json: sym(handle, "kylinmask_mask_json")?,
                free_string: sym(handle, "kylinmask_free_string")?,
                mask_batch: sym(handle, "kylinmask_mask_batch")?,
                free_string_array: sym(handle, "kylinmask_free_string_array")?,
            })
        }
    }
}

unsafe fn peek_c(p: *const c_char) -> String {
    if p.is_null() {
        String::new()
    } else {
        CStr::from_ptr(p).to_string_lossy().into_owned()
    }
}

unsafe fn take_c(p: *mut c_char, free: unsafe extern "C" fn(*mut c_char)) -> String {
    let s = peek_c(p);
    free(p);
    s
}

/// Engine handle with guaranteed destroy (C ABI: kylinmask_create/destroy).
struct Engine<'a> {
    h: *mut KylinMaskEngine,
    api: &'a Api,
}

impl<'a> Engine<'a> {
    fn create(api: &'a Api) -> Result<Engine<'a>, (i64, String)> {
        let mut err: c_int = 0;
        // json = NULL, json_len = 0 → built-in default rules.
        let h = unsafe { (api.create)(std::ptr::null(), 0, &mut err) };
        if h.is_null() {
            let le = unsafe { peek_c((api.last_error)()) };
            return Err((err as i64, format!("kylinmask_create failed: {le}")));
        }
        Ok(Engine { h, api })
    }

    fn mask_text(&self, s: &str) -> Result<(String, i64), (i64, String)> {
        let mut err: c_int = 0;
        let p = unsafe {
            (self.api.mask_text)(self.h, s.as_ptr() as *const c_char, s.len(), &mut err)
        };
        if p.is_null() {
            let le = unsafe { peek_c((self.api.last_error)()) };
            return Err((err as i64, format!("kylinmask_mask_text failed: {le}")));
        }
        Ok((unsafe { take_c(p, self.api.free_string) }, err as i64))
    }

    fn mask_json(&self, s: &str) -> Result<(String, i64), (i64, String)> {
        let mut err: c_int = 0;
        let p = unsafe {
            (self.api.mask_json)(self.h, s.as_ptr() as *const c_char, s.len(), &mut err)
        };
        if p.is_null() {
            let le = unsafe { peek_c((self.api.last_error)()) };
            return Err((err as i64, format!("kylinmask_mask_json failed: {le}")));
        }
        Ok((unsafe { take_c(p, self.api.free_string) }, err as i64))
    }

    fn mask_batch(&self, items: &[String]) -> Result<(String, i64), (i64, String)> {
        // Pointer array + explicit UTF-8 byte lengths (Contract v2).
        let ptrs: Vec<*const c_char> =
            items.iter().map(|s| s.as_ptr() as *const c_char).collect();
        let lens: Vec<usize> = items.iter().map(|s| s.len()).collect();
        let mut err: c_int = 0;
        let mut arr = unsafe {
            (self.api.mask_batch)(self.h, ptrs.as_ptr(), lens.as_ptr(), ptrs.len(), &mut err)
        };
        if arr.data.is_null() {
            let le = unsafe { peek_c((self.api.last_error)()) };
            return Err((err as i64, format!("kylinmask_mask_batch failed: {le}")));
        }
        let mut parts = Vec::with_capacity(arr.len);
        for i in 0..arr.len {
            let p = unsafe { *arr.data.add(i) };
            parts.push(if p.is_null() { String::new() } else { unsafe { peek_c(p) } });
        }
        unsafe { (self.api.free_string_array)(&mut arr) };
        Ok((parts.join(BATCH_SEP), err as i64))
    }
}

impl Drop for Engine<'_> {
    fn drop(&mut self) {
        unsafe { (self.api.destroy)(self.h) }
    }
}

// ── minimal JSON reader for the shared case set (std only) ──────────────────

#[derive(Clone, Debug)]
#[allow(dead_code)] // Bool/Null parsed for case-set completeness, not consumed
enum Json {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<Json>),
    Obj(Vec<(String, Json)>),
}

impl Json {
    fn get(&self, key: &str) -> Option<&Json> {
        if let Json::Obj(pairs) = self {
            pairs.iter().find(|(k, _)| k == key).map(|(_, v)| v)
        } else {
            None
        }
    }
    fn as_str(&self) -> Option<&str> {
        if let Json::Str(s) = self { Some(s) } else { None }
    }
    fn as_i64(&self) -> Option<i64> {
        if let Json::Num(n) = self { Some(*n as i64) } else { None }
    }
    fn as_arr(&self) -> Option<&[Json]> {
        if let Json::Arr(v) = self { Some(v) } else { None }
    }
}

struct P<'a> {
    b: &'a [u8],
    i: usize,
}

impl<'a> P<'a> {
    fn parse(text: &'a str) -> Result<Json, String> {
        let mut p = P { b: text.as_bytes(), i: 0 };
        p.ws();
        let v = p.value()?;
        p.ws();
        if p.i != p.b.len() {
            return Err(format!("trailing content at byte {}", p.i));
        }
        Ok(v)
    }

    fn ws(&mut self) {
        while self.i < self.b.len() && matches!(self.b[self.i], b' ' | b'\t' | b'\r' | b'\n') {
            self.i += 1;
        }
    }

    fn peek(&self) -> Result<u8, String> {
        self.b.get(self.i).copied().ok_or_else(|| "unexpected end of input".to_string())
    }

    fn eat(&mut self, c: u8) -> Result<(), String> {
        if self.peek()? == c {
            self.i += 1;
            Ok(())
        } else {
            Err(format!("expected '{}' at byte {}", c as char, self.i))
        }
    }

    fn lit(&mut self, s: &str, v: Json) -> Result<Json, String> {
        if self.b[self.i..].starts_with(s.as_bytes()) {
            self.i += s.len();
            Ok(v)
        } else {
            Err(format!("invalid literal at byte {}", self.i))
        }
    }

    fn value(&mut self) -> Result<Json, String> {
        self.ws();
        match self.peek()? {
            b'{' => self.object(),
            b'[' => self.array(),
            b'"' => Ok(Json::Str(self.string()?)),
            b't' => self.lit("true", Json::Bool(true)),
            b'f' => self.lit("false", Json::Bool(false)),
            b'n' => self.lit("null", Json::Null),
            _ => self.number(),
        }
    }

    fn object(&mut self) -> Result<Json, String> {
        self.eat(b'{')?;
        let mut pairs = Vec::new();
        self.ws();
        if self.peek()? == b'}' {
            self.i += 1;
            return Ok(Json::Obj(pairs));
        }
        loop {
            self.ws();
            let key = self.string()?;
            self.ws();
            self.eat(b':')?;
            let val = self.value()?;
            pairs.push((key, val));
            self.ws();
            match self.peek()? {
                b',' => self.i += 1,
                b'}' => {
                    self.i += 1;
                    return Ok(Json::Obj(pairs));
                }
                _ => return Err(format!("expected ',' or '}}' at byte {}", self.i)),
            }
        }
    }

    fn array(&mut self) -> Result<Json, String> {
        self.eat(b'[')?;
        let mut items = Vec::new();
        self.ws();
        if self.peek()? == b']' {
            self.i += 1;
            return Ok(Json::Arr(items));
        }
        loop {
            items.push(self.value()?);
            self.ws();
            match self.peek()? {
                b',' => self.i += 1,
                b']' => {
                    self.i += 1;
                    return Ok(Json::Arr(items));
                }
                _ => return Err(format!("expected ',' or ']' at byte {}", self.i)),
            }
        }
    }

    fn string(&mut self) -> Result<String, String> {
        self.eat(b'"')?;
        let mut out = String::new();
        loop {
            let c = self.peek()?;
            self.i += 1;
            match c {
                b'"' => return Ok(out),
                b'\\' => {
                    let e = self.peek()?;
                    self.i += 1;
                    match e {
                        b'"' => out.push('"'),
                        b'\\' => out.push('\\'),
                        b'/' => out.push('/'),
                        b'b' => out.push('\u{0008}'),
                        b'f' => out.push('\u{000C}'),
                        b'n' => out.push('\n'),
                        b'r' => out.push('\r'),
                        b't' => out.push('\t'),
                        b'u' => out.push(self.unicode_escape()?),
                        _ => return Err(format!("invalid escape at byte {}", self.i - 1)),
                    }
                }
                _ if c < 0x80 => out.push(c as char),
                _ => {
                    let start = self.i - 1;
                    let len = if c >= 0xF0 { 4 } else if c >= 0xE0 { 3 } else { 2 };
                    let end = start + len;
                    if end > self.b.len() {
                        return Err("truncated UTF-8 sequence".to_string());
                    }
                    let s = std::str::from_utf8(&self.b[start..end])
                        .map_err(|_| "invalid UTF-8".to_string())?;
                    out.push_str(s);
                    self.i = end;
                }
            }
        }
    }

    fn unicode_escape(&mut self) -> Result<char, String> {
        let hi = self.hex4()?;
        if (0xD800..=0xDBFF).contains(&hi) {
            if self.b.get(self.i) == Some(&b'\\') && self.b.get(self.i + 1) == Some(&b'u') {
                self.i += 2;
                let lo = self.hex4()?;
                if !(0xDC00..=0xDFFF).contains(&lo) {
                    return Err("invalid low surrogate".to_string());
                }
                let cp = 0x1_0000 + ((hi - 0xD800) << 10) + (lo - 0xDC00);
                return char::from_u32(cp).ok_or_else(|| "invalid surrogate pair".to_string());
            }
            return Err("lone high surrogate".to_string());
        }
        char::from_u32(hi).ok_or_else(|| "invalid \\u escape".to_string())
    }

    fn hex4(&mut self) -> Result<u32, String> {
        let mut v = 0u32;
        for _ in 0..4 {
            let c = self.peek()?;
            self.i += 1;
            let d = (c as char)
                .to_digit(16)
                .ok_or_else(|| format!("invalid hex digit at byte {}", self.i - 1))?;
            v = v * 16 + d;
        }
        Ok(v)
    }

    fn number(&mut self) -> Result<Json, String> {
        let start = self.i;
        while self.i < self.b.len()
            && matches!(self.b[self.i], b'-' | b'+' | b'.' | b'e' | b'E' | b'0'..=b'9')
        {
            self.i += 1;
        }
        let s = std::str::from_utf8(&self.b[start..self.i])
            .map_err(|_| "invalid number".to_string())?;
        s.parse::<f64>().map(Json::Num).map_err(|_| format!("invalid number at byte {start}"))
    }
}

// ── case set ────────────────────────────────────────────────────────────────

struct Case {
    id: String,
    mode: String,
    input_text: Option<String>,
    input_batch: Option<Vec<String>>,
    expected_value: String,
    expected_code: i64,
}

fn parse_cases(spec: &Json) -> Result<Vec<Case>, String> {
    let arr =
        spec.get("cases").and_then(|c| c.as_arr()).ok_or("case set has no \"cases\" array")?;
    let mut out = Vec::new();
    for c in arr {
        let id = c.get("id").and_then(|v| v.as_str()).ok_or("case missing id")?.to_string();
        let mode = c
            .get("mode")
            .and_then(|v| v.as_str())
            .ok_or_else(|| format!("{id}: missing mode"))?
            .to_string();
        let expected = c.get("expected").ok_or_else(|| format!("{id}: missing expected"))?;
        let expected_value = expected
            .get("value")
            .and_then(|v| v.as_str())
            .ok_or_else(|| format!("{id}: expected.value must be a string"))?
            .to_string();
        let expected_code = expected
            .get("error_code")
            .and_then(|v| v.as_i64())
            .ok_or_else(|| format!("{id}: expected.error_code must be a number"))?;
        let input_text = c.get("input").and_then(|v| v.as_str()).map(str::to_string);
        let input_batch = c.get("input").and_then(|v| v.as_arr()).map(|a| {
            a.iter().map(|v| v.as_str().unwrap_or_default().to_string()).collect::<Vec<_>>()
        });
        out.push(Case { id, mode, input_text, input_batch, expected_value, expected_code });
    }
    Ok(out)
}

// ── result payload / environment report ─────────────────────────────────────

struct Res {
    case_id: String,
    ok: bool,
    error_code: i64,
    value: String,
}

fn jescape(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\u{0008}' => out.push_str("\\b"),
            '\u{000C}' => out.push_str("\\f"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

fn payload_json(results: &[Res]) -> String {
    let mut s = String::from("{\"results\":[");
    for (i, r) in results.iter().enumerate() {
        if i > 0 {
            s.push(',');
        }
        s.push_str(&format!(
            "{{\"case_id\":\"{}\",\"ok\":{},\"error_code\":{},\"value\":\"{}\"}}",
            jescape(&r.case_id),
            r.ok,
            r.error_code,
            jescape(&r.value)
        ));
    }
    s.push_str("]}");
    s
}

fn report_json(resolved_version: &str, native_loaded: bool, platform: &str) -> String {
    format!(
        "{{\"product\":\"kylinmask\",\"sdk_version\":\"{SDK_VERSION_PIN}\",\
         \"resolved_version\":\"{}\",\"platform\":\"{}\",\"language\":\"rust\",\
         \"binding\":\"rust-sys\",\"native_loaded\":{},\"device\":null,\"runner\":\"cli\"}}",
        jescape(resolved_version),
        jescape(platform),
        native_loaded
    )
}

fn write_file(path: &Path, content: &str) {
    if let Some(dir) = path.parent() {
        let _ = fs::create_dir_all(dir);
    }
    fs::write(path, content).unwrap_or_else(|e| {
        eprintln!("error: cannot write {}: {e}", path.display());
        exit(2);
    });
}

// ── case execution ──────────────────────────────────────────────────────────

fn run_case(api: &Api, c: &Case) -> Res {
    match c.id.as_str() {
        "C01" => {
            // create default engine → version() → last_error must be empty
            // (_eng keeps the handle alive to end of scope → destroy on drop)
            let _eng = match Engine::create(api) {
                Ok(e) => e,
                Err((code, _)) => {
                    return Res { case_id: c.id.clone(), ok: false, error_code: code, value: String::new() }
                }
            };
            let value = unsafe { peek_c((api.version)()) };
            let le = unsafe { peek_c((api.last_error)()) };
            let ok = le.is_empty() && value == c.expected_value && c.expected_code == 0;
            Res { case_id: c.id.clone(), ok, error_code: 0, value }
        }
        "C02" | "C03" => {
            let input = c.input_text.clone().unwrap_or_default();
            let res = Engine::create(api).and_then(|e| e.mask_text(&input));
            match res {
                Ok((value, code)) => Res {
                    case_id: c.id.clone(),
                    ok: value == c.expected_value && code == c.expected_code,
                    error_code: code,
                    value,
                },
                Err((code, _)) => Res {
                    case_id: c.id.clone(),
                    ok: false,
                    error_code: code,
                    value: String::new(),
                },
            }
        }
        "C04" => {
            let items = c.input_batch.clone().unwrap_or_default();
            let res = Engine::create(api).and_then(|e| e.mask_batch(&items));
            match res {
                Ok((value, code)) => Res {
                    case_id: c.id.clone(),
                    ok: value == c.expected_value && code == c.expected_code,
                    error_code: code,
                    value,
                },
                Err((code, _)) => Res {
                    case_id: c.id.clone(),
                    ok: false,
                    error_code: code,
                    value: String::new(),
                },
            }
        }
        "C05" => {
            // mask_json on a DEFAULT engine must fail (KYLINMASK_ERR_UNSUPPORTED),
            // leave a non-empty last-error, and keep the engine usable.
            let input = c.input_text.clone().unwrap_or_default();
            let eng = match Engine::create(api) {
                Ok(e) => e,
                Err((code, _)) => {
                    return Res { case_id: c.id.clone(), ok: false, error_code: code, value: String::new() }
                }
            };
            let (code, failed) = match eng.mask_json(&input) {
                Err((code, _)) => (code, true),
                Ok(_) => (0, false),
            };
            let le = unsafe { peek_c((api.last_error)()) };
            let followup_ok = eng.mask_text(&input).is_ok();
            let value = if failed { code.to_string() } else { String::new() };
            let ok = failed && !le.is_empty() && followup_ok
                && code == c.expected_code && value == c.expected_value;
            Res { case_id: c.id.clone(), ok, error_code: code, value }
        }
        "C06" => {
            // 100×: create → mask → destroy; every iteration must succeed.
            let input = c.input_text.clone().unwrap_or_default();
            let mut successes: i64 = 0;
            for _ in 0..100 {
                if let Ok(eng) = Engine::create(api) {
                    if let Ok((_, 0)) = eng.mask_text(&input) {
                        successes += 1;
                    }
                } // Engine dropped here → kylinmask_destroy
            }
            let value = successes.to_string();
            let ok = successes == 100 && value == c.expected_value;
            Res { case_id: c.id.clone(), ok, error_code: if ok { 0 } else { 1 }, value }
        }
        other => Res {
            case_id: other.to_string(),
            ok: false,
            error_code: 1,
            value: "case not implemented by this app".to_string(),
        },
    }
}

fn run_negative_mode(vendor: &Path, platform: &str, out: &Path) -> i32 {
    // Point the binding's library resolution at a deliberately nonexistent
    // path; the binding has no fallback, so a hard load error is the expected
    // outcome. Any success would mean a fallback ran.
    let bogus = vendor.join("lib").join(platform).join("does-not-exist.dylib");
    let cpath = match CString::new(bogus.as_os_str().to_string_lossy().into_owned()) {
        Ok(c) => c,
        Err(_) => {
            eprintln!("error: bogus library path contains NUL");
            return 2;
        }
    };
    let handle = unsafe { dlopen(cpath.as_ptr(), RTLD_NOW) };
    if handle.is_null() {
        let msg = unsafe { peek_c(dlerror()) };
        eprintln!("C08: hard load error as expected (dlopen: {msg})");
        write_file(
            out,
            &payload_json(&[Res {
                case_id: "C08".to_string(),
                ok: true,
                error_code: 0,
                value: "load_failed".to_string(),
            }]),
        );
        0
    } else {
        unsafe { dlclose(handle) };
        eprintln!("C08: the nonexistent library loaded unexpectedly — fallback detected");
        write_file(
            out,
            &payload_json(&[Res {
                case_id: "C08".to_string(),
                ok: false,
                error_code: 0,
                value: "fallback_or_silent_success".to_string(),
            }]),
        );
        1
    }
}

// ── CLI ─────────────────────────────────────────────────────────────────────

struct Args {
    cases: PathBuf,
    out: PathBuf,
    report: PathBuf,
    negative: bool,
}

fn usage() {
    eprintln!(
        "usage: sample-mac-rust-test --cases <cases/v1.json> --out <result.json> \
         --report <env-report.json> [--negative-missing-lib]"
    );
}

impl Args {
    fn parse() -> Args {
        let mut a = Args {
            cases: PathBuf::new(),
            out: PathBuf::new(),
            report: PathBuf::new(),
            negative: false,
        };
        let mut it = env::args().skip(1);
        while let Some(arg) = it.next() {
            match arg.as_str() {
                "--negative-missing-lib" => a.negative = true,
                "--cases" | "--out" | "--report" => {
                    let v = it.next().unwrap_or_else(|| {
                        eprintln!("error: missing value for {arg}");
                        usage();
                        exit(2);
                    });
                    match arg.as_str() {
                        "--cases" => a.cases = v.into(),
                        "--out" => a.out = v.into(),
                        _ => a.report = v.into(),
                    }
                }
                other => {
                    eprintln!("error: unknown argument: {other}");
                    usage();
                    exit(2);
                }
            }
        }
        if a.cases.as_os_str().is_empty()
            || a.out.as_os_str().is_empty()
            || a.report.as_os_str().is_empty()
        {
            eprintln!("error: --cases, --out and --report are required");
            usage();
            exit(2);
        }
        a
    }
}

fn host_platform() -> String {
    let os = if cfg!(target_os = "macos") {
        "darwin"
    } else if cfg!(target_os = "windows") {
        "windows"
    } else {
        "linux"
    };
    let arch = if cfg!(target_arch = "aarch64") { "arm64" } else { "x64" };
    format!("{os}-{arch}")
}

fn lib_file_name(platform: &str) -> &'static str {
    if platform.starts_with("windows") {
        "kylinmask.dll"
    } else if platform.starts_with("darwin") || platform.starts_with("ios") {
        "libkylinmask.dylib"
    } else {
        "libkylinmask.so"
    }
}

fn main() {
    let args = Args::parse();

    // Vendor slice resolution: runner-provided env wins; fall back to the
    // suite layout relative to the working directory for manual runs.
    let vendor: PathBuf = env::var_os("KYLINMASK_VENDOR")
        .map(PathBuf::from)
        .unwrap_or_else(|| env::current_dir().unwrap_or_default().join("../../vendor/kylinmask"));
    let platform = env::var("KYLINMASK_PLATFORM").unwrap_or_else(|_| host_platform());
    let lib = env::var_os("KYLINMASK_LIB")
        .map(PathBuf::from)
        .unwrap_or_else(|| vendor.join("lib").join(&platform).join(lib_file_name(&platform)));

    // Bind the published slice; a hard load failure here is an environment
    // failure (exit 2), not a functional one.
    let api = match Api::load(&lib) {
        Ok(api) => api,
        Err(e) => {
            write_file(&args.report, &report_json("", false, &platform));
            eprintln!("environment failure: {e}");
            exit(2);
        }
    };

    // native_loaded is ASSERTED from the real binding state, never assumed.
    let resolved = unsafe { peek_c((api.version)()) };
    if !resolved.starts_with("kylinmask/") {
        write_file(&args.report, &report_json(&resolved, false, &platform));
        eprintln!("environment failure: native slice loaded but version() did not answer");
        exit(2);
    }
    write_file(&args.report, &report_json(&resolved, true, &platform));

    if args.negative {
        exit(run_negative_mode(&vendor, &platform, &args.out));
    }

    let text = match fs::read_to_string(&args.cases) {
        Ok(t) => t,
        Err(e) => {
            eprintln!("environment failure: cannot read case set {}: {e}", args.cases.display());
            exit(2);
        }
    };
    let spec = match P::parse(&text).and_then(|j| parse_cases(&j)) {
        Ok(cases) => cases,
        Err(e) => {
            eprintln!("environment failure: malformed case set: {e}");
            exit(2);
        }
    };

    let results: Vec<Res> = spec
        .iter()
        .filter(|c| c.mode == "default")
        .map(|c| run_case(&api, c))
        .collect();
    write_file(&args.out, &payload_json(&results));
    exit(if results.iter().all(|r| r.ok) { 0 } else { 1 });
}
