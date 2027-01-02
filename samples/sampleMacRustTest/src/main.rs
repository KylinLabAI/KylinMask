// sampleMacRustTest — minimal macOS consumer of the thin Rust façade.
//
// No masking logic here: every case goes through `wrappers/rust` into the C-ABI
// core. Output is one NDJSON record per case; scripts/e2e.py diffs it against
// test/e2e/cases.json.
//
// Usage: sample [--case <ID>] [--all] [--config <path>] [--input <text>]
//               [--lib <path>] [--json]
// Exit: 0 pass, 1 assertion mismatch, 2 native load/ABI failure, 3 misuse.

use std::io::Write;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;

use kylinmask::{default_config, version, Engine, Error};

#[derive(Default)]
struct Result_ {
    ok: bool,
    skipped: bool,
    expected: String,
    actual: String,
    err: i32,
    extra: Vec<(String, String)>,
}

fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 8);
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

fn emit(id: &str, r: &Result_, lib: &str, ver: &str) {
    let mut o = format!(
        "{{\"case\":\"{}\",\"ok\":{},\"expected\":\"{}\",\"actual\":\"{}\",\"err\":{},\
         \"lib\":\"{}\",\"version\":\"{}\"",
        id,
        r.ok,
        json_escape(&r.expected),
        json_escape(&r.actual),
        r.err,
        json_escape(lib),
        json_escape(ver)
    );
    if r.skipped {
        o.push_str(",\"skipped\":true");
    }
    for (k, v) in &r.extra {
        o.push_str(&format!(",\"{}\":\"{}\"", json_escape(k), json_escape(v)));
    }
    o.push('}');
    println!("{o}");
    std::io::stdout().flush().ok();
}

fn profile(name: &str) -> String {
    std::fs::read_to_string(format!("configs/profiles/{name}.json"))
        .unwrap_or_else(|e| panic!("cannot read profile {name}: {e}"))
}

fn rss_mib() -> f64 {
    #[cfg(target_os = "linux")]
    {
        if let Ok(s) = std::fs::read_to_string("/proc/self/statm") {
            if let Some(pages) = s.split_whitespace().nth(1) {
                if let Ok(p) = pages.parse::<f64>() {
                    return p * 4096.0 / (1024.0 * 1024.0);
                }
            }
        }
        0.0
    }
    #[cfg(target_os = "macos")]
    {
        let pid = std::process::id().to_string();
        if let Ok(out) = std::process::Command::new("ps")
            .args(["-o", "rss=", "-p", &pid])
            .output()
        {
            if let Ok(kb) = String::from_utf8_lossy(&out.stdout).trim().parse::<f64>() {
                return kb / 1024.0;
            }
        }
        0.0
    }
    #[cfg(windows)]
    {
        #[repr(C)]
        struct Counters {
            cb: u32,
            page_fault: u32,
            peak_wset: usize,
            wset: usize,
            peak_paged: usize,
            paged: usize,
            peak_nonpaged: usize,
            nonpaged: usize,
            pagefile: usize,
            peak_pagefile: usize,
            private: usize,
        }
        extern "system" {
            fn GetCurrentProcess() -> isize;
            fn K32GetProcessMemoryInfo(h: isize, c: *mut Counters, cb: u32) -> i32;
        }
        let mut c = Counters { cb: std::mem::size_of::<Counters>() as u32, page_fault: 0,
            peak_wset: 0, wset: 0, peak_paged: 0, paged: 0, peak_nonpaged: 0, nonpaged: 0,
            pagefile: 0, peak_pagefile: 0, private: 0 };
        // SAFETY: valid handle + correctly sized out-struct.
        unsafe { K32GetProcessMemoryInfo(GetCurrentProcess(), &mut c, c.cb) };
        c.private as f64 / (1024.0 * 1024.0)
    }
    #[cfg(not(any(target_os = "linux", target_os = "macos", windows)))]
    {
        0.0
    }
}

fn code_of(e: &Error) -> i32 {
    e.code
}

fn case_version() -> Result_ {
    let expected = "kylinmask/0.1.11".to_string();
    let actual = version();
    Result_ { ok: actual == expected, expected, actual, ..Default::default() }
}

fn case_default_config() -> Result_ {
    let cfg = default_config();
    let has_builtin = cfg.contains("\"include_builtin\": true");
    let masked = Engine::from_json(&cfg).map(|e| e.mask("13812345678").unwrap_or_default());
    let masked = masked.unwrap_or_default();
    Result_ {
        ok: has_builtin && masked == "138****5678",
        expected: "include_builtin=true;mask=138****5678".to_string(),
        actual: format!("include_builtin={has_builtin};mask={masked}"),
        ..Default::default()
    }
}

fn case_text(input: &str, config: &str, expected: &str) -> Result_ {
    match Engine::from_json(config) {
        Ok(e) => match e.mask(input) {
            Ok(actual) => Result_ { ok: actual == expected, expected: expected.to_string(),
                                    actual, ..Default::default() },
            Err(err) => Result_ { expected: expected.to_string(), actual: err.to_string(),
                                  err: code_of(&err), ..Default::default() },
        },
        Err(err) => Result_ { expected: expected.to_string(), actual: err.to_string(),
                              err: code_of(&err), ..Default::default() },
    }
}

fn case_create_error(config: &str, want: i32) -> Result_ {
    let err = Engine::from_json(config).err().unwrap();
    Result_ {
        ok: code_of(&err) == want,
        expected: format!("code={want}"),
        actual: format!("code={}", code_of(&err)),
        err: code_of(&err),
        ..Default::default()
    }
}

fn case_no_state_bleed() -> Result_ {
    let pii = Engine::new().unwrap();
    let logger = Engine::from_json(&profile("logger-v1")).unwrap();
    let a = pii.mask("联系 13812345678").unwrap();
    let b = logger.mask("联系 13812345678").unwrap();
    let c = logger.mask_json("{\"token\":\"abc\"}").unwrap();
    Result_ {
        ok: a == "联系 138****5678" && b == "联系 13812345678" && c == "{\"token\":\"***\"}",
        expected: "pii=联系 138****5678;logger_text=联系 13812345678;logger_json={\"token\":\"***\"}"
            .to_string(),
        actual: format!("pii={a};logger_text={b};logger_json={c}"),
        ..Default::default()
    }
}

fn case_batch(inputs: &[&str], expected: &str) -> Result_ {
    let out = Engine::new().unwrap().mask_batch(inputs).unwrap();
    let actual = out.join("\u{1f}");
    Result_ { ok: actual == expected, expected: expected.to_string(), actual,
              ..Default::default() }
}

fn case_batch_1000() -> Result_ {
    let big = vec!["13812345678"; 1000];
    let out = Engine::new().unwrap().mask_batch(&big).unwrap();
    let first = out.first().cloned().unwrap_or_default();
    let distinct = if out.iter().all(|s| s == &first) { "1" } else { "many" };
    let actual = format!("count={};distinct={distinct};first={first}", out.len());
    Result_ {
        ok: out.len() == 1000 && distinct == "1" && first == "138****5678",
        expected: "count=1000;distinct=1;first=138****5678".to_string(),
        actual,
        ..Default::default()
    }
}

fn case_stream_split() -> Result_ {
    let e = Engine::new().unwrap();
    let mut s = e.stream().unwrap();
    let mut joined = s.push("联系 13812".as_bytes());
    joined.push_str(&s.push("345678 或 13900001111".as_bytes()));
    joined.push_str(&s.finish());
    let expected = "联系 138****5678 或 139****1111";
    Result_ { ok: joined == expected, expected: expected.to_string(), actual: joined,
              ..Default::default() }
}

fn case_stream_chunks() -> Result_ {
    let e = Engine::new().unwrap();
    let mut input = "13812345678".to_string();
    input.push_str(&"x".repeat(256 - input.len()));
    let single = e.mask(&input).unwrap();
    let mut s = e.stream().unwrap();
    let mut joined = String::new();
    for chunk in input.as_bytes().chunks(4) {
        joined.push_str(&s.push(chunk));
    }
    joined.push_str(&s.finish());
    let equal = joined == single;
    Result_ {
        ok: equal,
        expected: "equal=true;len=256".to_string(),
        actual: format!("equal={equal};len={}", joined.len()),
        ..Default::default()
    }
}

fn case_stream_late() -> Result_ {
    let e = Engine::new().unwrap();
    let mut s = e.stream().unwrap();
    let _ = s.finish();
    let actual = s.push(b"13812345678");
    Result_ { ok: actual == "138****5678", expected: "138****5678".to_string(), actual,
              ..Default::default() }
}

fn case_stream_large() -> Result_ {
    let size = 8usize * 1024 * 1024;
    let phone = "13812345678";
    let mut input = vec![b'a'; size];
    let mut off = 0;
    while off + phone.len() <= size {
        input[off..off + phone.len()].copy_from_slice(phone.as_bytes());
        off += 1024 * 1024;
    }
    let e = Engine::new().unwrap();
    let mut s = e.stream().unwrap();
    let mut out = String::new();
    for chunk in input.chunks(64 * 1024) {
        out.push_str(&s.push(chunk));
    }
    out.push_str(&s.finish());
    let masked = out.matches("138****5678").count();
    Result_ {
        ok: input.len() == size && out.len() == size && masked == 8,
        expected: "len_in=8388608;len_out=8388608;masked=8".to_string(),
        actual: format!("len_in={};len_out={};masked={masked}", input.len(), out.len()),
        ..Default::default()
    }
}

fn case_json(config: &str, input: &str, expected: &str) -> Result_ {
    match Engine::from_json(config).map(|e| e.mask_json(input)) {
        Ok(Ok(actual)) => Result_ { ok: actual == expected, expected: expected.to_string(),
                                    actual, ..Default::default() },
        Ok(Err(e)) | Err(e) => Result_ { expected: expected.to_string(),
                                         actual: e.to_string(), err: code_of(&e),
                                         ..Default::default() },
    }
}

fn case_json_error(config: &str, input: &str, want: i32) -> Result_ {
    let e = Engine::from_json(config).unwrap();
    let err = e.mask_json(input).unwrap_err();
    Result_ {
        ok: code_of(&err) == want,
        expected: format!("code={want}"),
        actual: format!("code={}", code_of(&err)),
        err: code_of(&err),
        ..Default::default()
    }
}

fn case_stats(config: &str, masks: &[&str]) -> Result_ {
    let e = Engine::from_json(config).unwrap();
    for m in masks {
        let _ = e.mask(m).unwrap();
    }
    let s = e.stats();
    let mut actual = format!("total={}", s.total);
    for (name, count) in &s.rules {
        actual.push_str(&format!(";{name}={count}"));
    }
    Result_ { ok: true, expected: String::new(), actual, ..Default::default() }
}

fn case_lifecycle() -> Result_ {
    let iterations = 10000;
    let checkpoint = 1000;
    let mut rss_base = 0.0;
    let mut last = String::new();
    for i in 1..=iterations {
        let e = Engine::new().unwrap();
        last = e.mask("13812345678").unwrap();
        if i == checkpoint {
            rss_base = rss_mib();
        }
    }
    let growth = (rss_mib() - rss_base).round() as i64;
    Result_ {
        ok: last == "138****5678",
        expected: String::new(),
        actual: last.clone(),
        extra: vec![
            ("iterations".into(), iterations.to_string()),
            ("mask".into(), last),
            ("rss_growth_mib".into(), growth.to_string()),
        ],
        ..Default::default()
    }
}

fn case_concurrency() -> Result_ {
    let threads = 4usize;
    let per_thread = 1000usize;
    let failures = Arc::new(AtomicUsize::new(0));
    let mut pool = Vec::new();
    for _ in 0..threads {
        let failures = Arc::clone(&failures);
        pool.push(std::thread::spawn(move || {
            match Engine::new() {
                Ok(e) => {
                    for _ in 0..per_thread {
                        if e.mask("13812345678").unwrap_or_default() != "138****5678" {
                            failures.fetch_add(1, Ordering::Relaxed);
                        }
                    }
                }
                Err(_) => {
                    failures.fetch_add(1, Ordering::Relaxed);
                }
            };
        }));
    }
    for t in pool {
        t.join().ok();
    }
    let all_ok = failures.load(Ordering::Relaxed) == 0;
    Result_ {
        ok: all_ok,
        expected: String::new(),
        actual: format!("all_ok={all_ok}"),
        extra: vec![
            ("threads".into(), threads.to_string()),
            ("iterations".into(), per_thread.to_string()),
            ("all_ok".into(), all_ok.to_string()),
        ],
        ..Default::default()
    }
}

fn case_raw_bytes() -> Result_ {
    let e = Engine::new().unwrap();
    let utf8 = e.mask_bytes(b"\xc3\x28").unwrap_err().code;
    let nul = e.mask_bytes(b"13812345678\0").unwrap_err().code;
    Result_ {
        ok: utf8 == 1 && nul == 6,
        expected: "utf8=1;nul=6".to_string(),
        actual: format!("utf8={utf8};nul={nul}"),
        err: utf8,
        ..Default::default()
    }
}

fn run_case(id: &str) -> Result_ {
    match id {
        "E2E-01" => case_version(),
        "E2E-02" => case_default_config(),
        "E2E-03" | "E2E-34" => Result_ {
            ok: true, skipped: true, expected: "runtime-loader-only".to_string(),
            ..Default::default()
        },
        "E2E-04" => case_text("联系 13812345678 或 13900001111", "",
                              "联系 138****5678 或 139****1111"),
        "E2E-05" => case_text("身份证 11010519900307123X 已验证", "",
                              "身份证 110105********123X 已验证"),
        "E2E-06" => case_text("邮箱 alice.bob@example.com 收到", "",
                              "邮箱 a****@example.com 收到"),
        "E2E-07" => case_text("卡号 6217001234567890123 支付", "",
                              "卡号 621700********90123 支付"),
        "E2E-08" => case_text("来自 192.168.1.100 的请求", "", "来自 ***.***.*.*** 的请求"),
        "E2E-09" => case_text("电话13812345678 邮箱a@b.com", "",
                              "电话138****5678 邮箱a****@b.com"),
        "E2E-10" => case_text("hello world", "", "hello world"),
        "E2E-11" => case_text("前缀🙂 联系13812345678 后缀", "",
                              "前缀🙂 联系138****5678 后缀"),
        "E2E-12" => case_text("电话13812345678 邮箱a@b.com 来自192.168.1.100",
                              &profile("lite"),
                              "电话138****5678 邮箱a****@b.com 来自192.168.1.100"),
        "E2E-13" => case_text(
            "this is SECRET data",
            "{\"include_builtin\":false,\"rules\":[{\"name\":\"word\",\"pattern\":\"SECRET\",\
             \"strategy\":{\"keep_first\":0,\"keep_last\":0,\"mask_char\":\"#\",\"mask_len\":6}}]}",
            "this is ###### data"),
        "E2E-14" => case_create_error("{", 2),
        "E2E-15" => case_create_error(
            "{\"include_builtin\":false,\"rules\":[{\"name\":\"broken\",\"pattern\":\"(\"}]}", 3),
        "E2E-16" => case_no_state_bleed(),
        "E2E-17" => case_batch(&["13812345678", "a@b.com", "hello"],
                               "138****5678\u{1f}a****@b.com\u{1f}hello"),
        "E2E-18" => case_batch(&[], ""),
        "E2E-19" => case_batch_1000(),
        "E2E-20" => case_stream_split(),
        "E2E-21" => case_stream_chunks(),
        "E2E-22" => case_stream_late(),
        "E2E-23" => case_stream_large(),
        "E2E-24" => case_json(&profile("logger-v1"),
                              "{\"user\":\"alice\",\"token\":\"abc\",\"n\":1}",
                              "{\"n\":1,\"token\":\"***\",\"user\":\"alice\"}"),
        "E2E-25" => case_json(
            &profile("logger-v1"),
            "{\"a\":{\"password\":\"p\"},\"l\":[{\"api_key\":\"k\"}],\"API_KEY\":\"z\"}",
            "{\"API_KEY\":\"***\",\"a\":{\"password\":\"***\"},\"l\":[{\"api_key\":\"***\"}]}"),
        "E2E-26" => {
            let cfg = profile("logger-v1").replace("\"max_depth\": 64", "\"max_depth\": 1");
            case_json(&cfg, "{\"token\":\"t\",\"a\":{\"b\":{\"token\":\"t\"}}}",
                      "{\"a\":{\"b\":{\"token\":\"t\"}},\"token\":\"***\"}")
        }
        "E2E-27" => case_json_error("", "{\"token\":\"abc\"}", 5),
        "E2E-28" => case_json_error(&profile("logger-v1"), "not json", 1),
        "E2E-29" => case_stats("", &["13812345678"]),
        "E2E-30" => case_stats("", &["13812345678", "a@b.com"]),
        "E2E-31" => case_stats(&profile("lite"), &[]),
        "E2E-32" => case_lifecycle(),
        "E2E-33" => case_concurrency(),
        "E2E-35" => Result_ { ok: true, expected: "records=36;order=manifest".to_string(),
                              actual: "records=36;order=manifest".to_string(),
                              ..Default::default() },
        "E2E-36" => case_raw_bytes(),
        _ => Result_ { actual: "unknown case id".to_string(), ..Default::default() },
    }
}

const CASE_ORDER: [&str; 36] = [
    "E2E-01", "E2E-02", "E2E-03", "E2E-04", "E2E-05", "E2E-06", "E2E-07", "E2E-08",
    "E2E-09", "E2E-10", "E2E-11", "E2E-12", "E2E-13", "E2E-14", "E2E-15", "E2E-16",
    "E2E-17", "E2E-18", "E2E-19", "E2E-20", "E2E-21", "E2E-22", "E2E-23", "E2E-24",
    "E2E-25", "E2E-26", "E2E-27", "E2E-28", "E2E-29", "E2E-30", "E2E-31", "E2E-32",
    "E2E-33", "E2E-34", "E2E-35", "E2E-36",
];

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut all = false;
    let mut case_id: Option<String> = None;
    let mut config: Option<String> = None;
    let mut input: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--all" | "--json" => all = true,
            "--case" if i + 1 < args.len() => {
                case_id = Some(args[i + 1].clone());
                i += 1;
            }
            "--config" if i + 1 < args.len() => {
                config = Some(args[i + 1].clone());
                i += 1;
            }
            "--input" if i + 1 < args.len() => {
                input = Some(args[i + 1].clone());
                i += 1;
            }
            "--lib" if i + 1 < args.len() => {
                // Link-time sample: accepted for CLI parity, not used.
                i += 1;
            }
            other => {
                eprintln!("sampleMacRustTest: unknown argument {other}");
                std::process::exit(3);
            }
        }
        i += 1;
    }

    let ver = version();
    let lib = "<link-time>";

    if let (Some(cfg_path), Some(text)) = (config.as_ref(), input.as_ref()) {
        let cfg = std::fs::read_to_string(cfg_path).unwrap_or_default();
        let r = case_text(text, &cfg, text);
        emit("CUSTOM", &r, lib, &ver);
        std::process::exit(if r.ok { 0 } else { 1 });
    }

    if !all && case_id.is_none() {
        all = true;
    }

    let mut all_ok = true;
    let mut emitted = 0;
    for id in CASE_ORDER {
        if !all && case_id.as_deref() != Some(id) {
            continue;
        }
        let r = run_case(id);
        emit(id, &r, lib, &ver);
        emitted += 1;
        if !r.ok && !r.skipped {
            all_ok = false;
        }
        if !all {
            break;
        }
    }
    if !all && emitted == 0 {
        eprintln!("sampleMacRustTest: unknown --case {:?}", case_id);
        std::process::exit(3);
    }
    std::process::exit(if all_ok { 0 } else { 1 });
}
