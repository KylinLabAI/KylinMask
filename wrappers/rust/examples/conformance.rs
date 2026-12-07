//! conformance — fixture-driven conformance for the Rust entry point, driven
//! by test/tools/conformance.py (the single offline conformance gate).
//!
//! Reads test/fixtures/cases.json and prints ONE JSON array with one entry per
//! case, in fixture order: mask/batch/stream/stats/json produce the operation's
//! result; the `error` kind produces `code=<N>` from [`kylinmask::Error::code`]
//! (the thin façade surfaces the C-ABI `err` out-param in its error type). A
//! case whose kind the surface cannot perform prints null (the orchestrator
//! turns a null into an explicit, counted SKIP only for declared capability
//! gaps — never a silent pass).
//!
//! Run from wrappers/rust:
//!     # core staged under wrappers/rust/native by scripts/build.py \
//!     cargo run --release --example conformance -- <cases.json>

use std::collections::BTreeMap;

use kylinmask::Engine;
use serde_json::{json, Value};

fn config_json(c: &Value) -> Option<String> {
    match c.get("config") {
        Some(Value::Null) | None => None,
        Some(cfg) => Some(cfg.to_string()),
    }
}

fn engine_for(c: &Value) -> Option<Engine> {
    match config_json(c) {
        None => Engine::new().ok(),
        Some(cfg) => Engine::from_json(&cfg).ok(),
    }
}

fn run_case(c: &Value) -> Value {
    let kind = c.get("kind").and_then(Value::as_str).unwrap_or("mask");
    let s = |k: &str| c.get(k).and_then(Value::as_str).unwrap_or("");
    match kind {
        "mask" => engine_for(c)
            .and_then(|e| e.mask(s("input")).ok())
            .map(Value::String)
            .unwrap_or(Value::Null),
        "batch" => {
            let inputs: Vec<&str> = c["inputs"]
                .as_array()
                .map(|a| a.iter().filter_map(Value::as_str).collect())
                .unwrap_or_default();
            engine_for(c)
                .and_then(|e| e.mask_batch(&inputs).ok())
                .map(|outs| json!(outs))
                .unwrap_or(Value::Null)
        }
        "stream" => engine_for(c).and_then(|e| {
            let mut acc = String::new();
            let mut stream = e.stream().ok()?;
            for chunk in c["chunks"].as_array()?.iter().filter_map(Value::as_str) {
                acc.push_str(&stream.push(chunk.as_bytes()));
            }
            acc.push_str(&stream.finish());
            Some(Value::String(acc))
        }).unwrap_or(Value::Null),
        "stats" => engine_for(c).and_then(|e| {
            let inputs: Vec<&str> = c["inputs"]
                .as_array()
                .map(|a| a.iter().filter_map(Value::as_str).collect())
                .unwrap_or_default();
            for text in &inputs {
                e.mask(text).ok()?;
            }
            let st = e.stats();
            // The fixture's `rules` shape is a JSON object (name → count);
            // BTreeMap keeps the serialization deterministic.
            let rules: BTreeMap<&str, u64> =
                st.rules.iter().map(|(n, c)| (n.as_str(), *c)).collect();
            Some(json!({"total": st.total, "rules": rules}))
        }).unwrap_or(Value::Null),
        "json" => engine_for(c)
            .and_then(|e| e.mask_json(s("input")).ok())
            .map(Value::String)
            .unwrap_or(Value::Null),
        "error" => {
            let code_of = |res: Result<(), kylinmask::Error>| match res {
                // The op must fail; a success where a failure is expected is a
                // null → the orchestrator fails the case loudly.
                Err(e) => Value::String(format!("code={}", e.code)),
                Ok(()) => Value::Null,
            };
            if c.get("op").and_then(Value::as_str) == Some("create") {
                let payload = match c.get("config_raw").and_then(Value::as_str) {
                    Some(raw) => Some(raw.to_string()),
                    None => config_json(c),
                };
                match payload {
                    Some(cfg) => code_of(Engine::from_json(&cfg).map(|_| ())),
                    None => code_of(Engine::new().map(|_| ())),
                }
            } else {
                // mask_json: the engine must create fine; the op must fail.
                engine_for(c).map_or(Value::Null, |e| {
                    code_of(e.mask_json(s("input")).map(|_| ()))
                })
            }
        }
        _ => Value::Null,
    }
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: conformance <cases.json>");
    let data = std::fs::read_to_string(&path).expect("read fixtures");
    let fixture: Value = serde_json::from_str(&data).expect("parse fixtures");
    let cases = fixture["cases"].as_array().expect("fixture cases array");
    let out: Vec<Value> = cases.iter().map(run_case).collect();
    println!("{}", serde_json::to_string(&out).expect("encode outputs"));
}
