//! Integration tests for structured (key-based) masking and profiles (K1/K3).

use kylinmask::{Engine, EngineConfig};
use serde_json::{json, Value};

fn logger_engine() -> Engine {
    Engine::from_config(&EngineConfig::logger_v1()).expect("logger_v1 config must build")
}

#[test]
fn default_engine_has_no_structured_mode() {
    let eng = Engine::default();
    let v = json!({"token": "abc"});
    assert_eq!(eng.mask_structured(&v), v);
}

#[test]
fn default_engine_output_unchanged_by_new_builtin_rules() {
    // New token rules are opt-in: the default engine must not mask them.
    let eng = Engine::default();
    let leak = format!("ghp_{}", "FlyAbCdefGHIjklMnOpQRstuvw1l");
    assert!(eng.mask_text(&leak).contains(&leak));
}

#[test]
fn logger_v1_masks_denylisted_keys_recursively() {
    let eng = logger_engine();
    let v = json!({
        "event": "login",
        "user": { "name": "alice", "password": "hunter2", "API_KEY": "k-123" },
        "session": { "token": "t-abc" },
        "list": [ { "phone": "13812345678" }, "plain" ]
    });
    let out = eng.mask_structured(&v);
    assert_eq!(out["event"], json!("login"));
    assert_eq!(out["user"]["name"], json!("alice"));
    assert_eq!(out["user"]["password"], json!("***"));
    assert_eq!(out["user"]["API_KEY"], json!("***"));
    assert_eq!(out["session"]["token"], json!("***"));
    assert_eq!(out["list"][0]["phone"], json!("***"));
    assert_eq!(out["list"][1], json!("plain"));
}

#[test]
fn logger_v1_does_not_apply_content_rules() {
    // include_builtin=false: a phone number inside a non-listed string stays.
    let eng = logger_engine();
    let v = json!({"msg": "call 13812345678"});
    assert_eq!(eng.mask_structured(&v), v);
}

#[test]
fn logger_v1_json_str_roundtrip() {
    let eng = logger_engine();
    let out = eng
        .mask_json_str(r#"{"user":"u","token":"t1"}"#)
        .expect("valid json");
    // serde_json's default map serializes keys in sorted order.
    let parsed: Value = serde_json::from_str(&out).expect("output is valid json");
    assert_eq!(parsed, json!({"user": "u", "token": "***"}));
    let err = eng.mask_json_str("{oops").unwrap_err();
    assert!(err.message.contains("not valid JSON"));
}

#[test]
fn engine_without_structured_config_returns_input() {
    let eng = Engine::default();
    let out = eng.mask_json_str(r#"{"token":"t"}"#).expect("passthrough");
    assert_eq!(out, r#"{"token":"t"}"#);
}

#[test]
fn lite_profile_masks_phone_idcard_email_only() {
    let eng = Engine::from_config(&EngineConfig::lite()).expect("lite config must build");
    assert_eq!(eng.mask_text("call 13812345678"), "call 138****5678");
    let out = eng.mask_text("a@b.com");
    assert!(!out.contains("a@b.com"));
    // github tokens are NOT in the lite profile
    let leak = format!("ghp_{}", "FlyAbCdefGHIjklMnOpQRstuvw1l");
    assert!(eng.mask_text(&leak).contains(&leak));
}

#[test]
fn profile_json_files_load_and_match_constructors() {
    let root = env!("CARGO_MANIFEST_DIR");
    let logger_json = std::fs::read_to_string(format!("{root}/../configs/profiles/logger-v1.json"))
        .expect("logger-v1.json exists");
    let eng = Engine::from_json(&logger_json).expect("logger-v1.json parses");
    let v = json!({"token": "t"});
    assert_eq!(eng.mask_structured(&v)["token"], json!("***"));

    let lite_json = std::fs::read_to_string(format!("{root}/../configs/profiles/lite.json"))
        .expect("lite.json exists");
    let eng2 = Engine::from_json(&lite_json).expect("lite.json parses");
    assert_eq!(eng2.mask_text("call 13812345678"), "call 138****5678");
}

#[test]
fn optin_token_rules_mask_when_enabled() {
    let json = r#"{
        "include_builtin": false,
        "rules": [
            { "name": "github_token", "enabled": true, "pattern": "\\b(?:gh[pousr]|github_pat)_[A-Za-z0-9]{20,}\\b",
              "strategy": { "keep_first": 4, "keep_last": 4 } }
        ]
    }"#;
    let eng = Engine::from_json(json).expect("config compiles");
    let leak = format!("ghp_{}", "FlyAbCdefGHIjklMnOpQRstuvw1l");
    let out = eng.mask_text(&format!("token {leak} leaked"));
    assert!(out.starts_with("token ghp_"));
    assert!(out.ends_with("w1l leaked"));
    assert!(!out.contains("FlyAbC"));
    assert!(out.contains('*'));
}

#[test]
fn optin_secret_rules_all_mask_when_enabled() {
    // Covers the remaining opt-in rules (review finding: a mis-typed regex in
    // any of them must not ship undetected).
    let cases: &[(&str, String, &str)] = &[
        (
            "gitlab_token",
            "glpat-abcdefghij1234567890".to_string(),
            "glpa",
        ),
        (
            "openai_key",
            format!("sk-{}", "abcdefghijklmnopqrst"),
            "sk-a",
        ),
        (
            "anthropic_key",
            "sk-ant-api03-abcdefghij1234567890".to_string(),
            "sk-a",
        ),
        ("aws_access_key", "AKIAIOSFODNN7EXAMPLE".to_string(), "AKIA"),
    ];
    for (rule, secret, prefix) in cases {
        let json = format!(
            r#"{{ "include_builtin": false, "rules": [
                {{ "name": "{rule}", "enabled": true, "pattern": "{}",
                   "strategy": {{ "keep_first": 4, "keep_last": 4 }} }}
            ] }}"#,
            // JSON string escaping: backslashes must be doubled.
            builtin_pattern(rule).replace('\\', "\\\\"),
        );
        let eng =
            Engine::from_json(&json).unwrap_or_else(|e| panic!("{rule} config must compile: {e}"));
        let out = eng.mask_text(&format!("id {secret} end"));
        assert!(
            !out.contains(secret.as_str()),
            "{rule} must mask its secret, got: {out}"
        );
        assert!(
            out.contains(*prefix),
            "{rule} must keep the recognizable prefix {prefix}, got: {out}"
        );
        assert!(out.contains('*'), "{rule} must contain mask chars");
    }
}

/// Pattern source of truth for the test above: read from the crate's own
/// `builtin_rules()` so the test tracks the real definitions.
fn builtin_pattern(name: &str) -> String {
    kylinmask::builtin_rules()
        .into_iter()
        .find(|r| r.name == name)
        .unwrap_or_else(|| panic!("builtin rule {name} must exist"))
        .pattern
}

#[test]
fn optin_sha_hex_rule_masks_when_enabled() {
    let json = r#"{
        "include_builtin": false,
        "rules": [
            { "name": "sha_hex", "enabled": true, "pattern": "\\b[0-9a-f]{40,64}\\b",
              "strategy": { "keep_first": 6, "keep_last": 0 } }
        ]
    }"#;
    let eng = Engine::from_json(json).expect("config compiles");
    let sha = "a1b2c3d4e5f6a7b8c9d0a1b2c3d4e5f6a7b8c9d0";
    let out = eng.mask_text(&format!("sha {sha} end"));
    assert!(out.starts_with("sha a1b2c3"));
    assert!(!out.contains("d4e5f6"));
    assert!(out.ends_with(" end"));
}

#[test]
fn optin_url_credentials_rule_masks_when_enabled() {
    let json = r#"{
        "include_builtin": false,
        "rules": [
            { "name": "url_credentials", "enabled": true, "pattern": "://[^:/@\\s]+:[^@/\\s]+@",
              "strategy": { "keep_first": 3, "keep_last": 1 } }
        ]
    }"#;
    let eng = Engine::from_json(json).expect("config compiles");
    let out = eng.mask_text("clone https://user:secret123@host/path now");
    assert!(out.contains("https://"), "scheme must survive: {out}");
    assert!(out.ends_with("@host/path now"), "host must survive: {out}");
    assert!(!out.contains("user"), "userinfo must be masked: {out}");
    assert!(!out.contains("secret123"), "password must be masked: {out}");
}

#[test]
fn optin_api_key_assign_rule_masks_when_enabled() {
    let json = r#"{
        "include_builtin": false,
        "rules": [
            { "name": "api_key_assign", "enabled": true,
              "pattern": "(?i)\\b(?:api[_-]?key|bearer)\\b[\"']?\\s*[:=]\\s*[\"']?[A-Za-z0-9._\\-]{8,}",
              "strategy": { "keep_first": 0, "keep_last": 0 } }
        ]
    }"#;
    let eng = Engine::from_json(json).expect("config compiles");
    // Masking fixture values, not credentials.
    const ASSIGN_INPUT: &str = "cfg api_key = sk-abcdefghijklmnop1234 end"; // fake
    const ASSIGN_SECRET: &str = "sk-abcdefghijklmnop1234"; // fake
    let out = eng.mask_text(ASSIGN_INPUT);
    assert!(!out.contains(ASSIGN_SECRET), "value must be masked: {out}");
    assert!(
        out.contains("cfg") && out.contains("end"),
        "context must survive: {out}"
    );
    let out2 = eng.mask_text("auth bearer=abcdefghijklmn1234 done");
    assert!(
        !out2.contains("abcdefghijklmn1234"),
        "bearer value must be masked: {out2}"
    );
    let out3 = eng.mask_text("jlog API_KEY: 'AAAAAAAAbbbb1234' end");
    assert!(
        !out3.contains("AAAAAAAAbbbb1234"),
        "uppercase key must match (?i): {out3}"
    );
}

#[test]
fn structured_and_content_modes_compose() {
    // The two modes are orthogonal: structured masking walks keys, content
    // rules mask text. Compose them by content-masking string leaves first,
    // then applying the structured pass.
    let mut cfg = EngineConfig::logger_v1();
    cfg.rules = EngineConfig::lite().rules;
    let eng = Engine::from_config(&cfg).expect("combined config");

    fn compose(eng: &Engine, v: &Value) -> Value {
        match v {
            Value::String(s) => Value::String(eng.mask_text(s)),
            Value::Array(a) => Value::Array(a.iter().map(|x| compose(eng, x)).collect()),
            Value::Object(o) => Value::Object(
                o.iter()
                    .map(|(k, x)| (k.clone(), compose(eng, x)))
                    .collect(),
            ),
            other => other.clone(),
        }
    }
    let v = json!({"msg": "call 13812345678", "token": "t"});
    let out = eng.mask_structured(&compose(&eng, &v));
    assert_eq!(out["msg"], json!("call 138****5678"));
    assert_eq!(out["token"], json!("***"));
}

#[test]
fn deeply_nested_json_is_depth_capped_not_panicked() {
    let eng = logger_engine();
    // Innermost denied key sits at depth 100 > max_depth(64): the cap passes
    // it through unchanged (and the walker must not panic / overflow).
    let mut v = json!({ "token": "secret" });
    for _ in 0..100 {
        v = json!({ "wrap": Value::Object(v.as_object().unwrap().clone()) });
    }
    // Equality proves the deep "secret" was NOT masked (else out != v) and
    // nothing panicked building the 100-level walk.
    let out = eng.mask_structured(&v);
    assert_eq!(out, v);
}
