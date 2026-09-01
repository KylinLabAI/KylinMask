//! Structured (key-based) masking — the log-sink redaction mode.
//!
//! Content rules ([`crate::Engine::mask_text`]) match the *value* text; this
//! module matches the *key*: any object field whose lowercased name appears in
//! the configured deny list has its entire value replaced by the configured
//! mask (default `"***"`), matching the workspace unified-logger contract §6.3
//! (sink-layer redaction, parity with the per-language logger implementations
//! being migrated onto this SDK).

use crate::config::StructuredConfig;
use crate::error::{MaskError, MaskErrorKind};
use serde_json::{Map, Value};

/// Recursively mask a JSON value according to `cfg`.
pub fn mask_value(value: &Value, cfg: &StructuredConfig) -> Value {
    mask_node(value, cfg, 0)
}

fn mask_node(value: &Value, cfg: &StructuredConfig, depth: usize) -> Value {
    if depth > cfg.max_depth {
        return value.clone();
    }
    match value {
        Value::Object(map) => {
            let mut out = Map::with_capacity(map.len());
            for (k, v) in map {
                if is_denied(k, &cfg.key_denylist) {
                    out.insert(k.clone(), Value::String(cfg.value_mask.clone()));
                } else {
                    out.insert(k.clone(), mask_node(v, cfg, depth + 1));
                }
            }
            Value::Object(out)
        }
        Value::Array(items) => {
            Value::Array(items.iter().map(|v| mask_node(v, cfg, depth + 1)).collect())
        }
        _ => value.clone(),
    }
}

fn is_denied(key: &str, denylist: &[String]) -> bool {
    let lower = key.to_lowercase();
    denylist.iter().any(|d| d == &lower)
}

/// Parse `input` as JSON, mask it, and serialize the result back to a string.
pub fn mask_json_str(input: &str, cfg: &StructuredConfig) -> Result<String, MaskError> {
    let parsed: Value = serde_json::from_str(input).map_err(|e| {
        MaskError::new(
            MaskErrorKind::InvalidArg,
            format!("input is not valid JSON: {e}"),
        )
    })?;
    Ok(serde_json::to_string(&mask_value(&parsed, cfg))
        .expect("serializing a serde_json::Value cannot fail"))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn deny_cfg(keys: &[&str]) -> StructuredConfig {
        StructuredConfig {
            key_denylist: keys.iter().map(|s| s.to_string()).collect(),
            ..Default::default()
        }
    }

    #[test]
    fn masks_denied_key_top_level() {
        let cfg = deny_cfg(&["token"]);
        let v: Value = serde_json::from_str(r#"{"token":"abc","ok":1}"#).unwrap();
        let out = mask_value(&v, &cfg);
        assert_eq!(out["token"], Value::String("***".into()));
        assert_eq!(out["ok"], Value::from(1));
    }

    #[test]
    fn key_match_is_case_insensitive() {
        let cfg = deny_cfg(&["api_key"]);
        let v: Value = serde_json::from_str(r#"{"API_KEY":"k","Api_Key":"k2"}"#).unwrap();
        let out = mask_value(&v, &cfg);
        assert_eq!(out["API_KEY"], Value::String("***".into()));
        assert_eq!(out["Api_Key"], Value::String("***".into()));
    }

    #[test]
    fn nested_objects_and_arrays_are_walked() {
        let cfg = deny_cfg(&["password"]);
        let v: Value = serde_json::from_str(
            r#"{"user":{"name":"a","password":"p"},"list":[{"password":"q"},"x"]}"#,
        )
        .unwrap();
        let out = mask_value(&v, &cfg);
        assert_eq!(out["user"]["name"], Value::String("a".into()));
        assert_eq!(out["user"]["password"], Value::String("***".into()));
        assert_eq!(out["list"][0]["password"], Value::String("***".into()));
        assert_eq!(out["list"][1], Value::String("x".into()));
    }

    #[test]
    fn denied_key_replaces_entire_value_including_containers() {
        let cfg = deny_cfg(&["secret"]);
        let v: Value = serde_json::from_str(r#"{"secret":{"inner":"data"}}"#).unwrap();
        let out = mask_value(&v, &cfg);
        assert_eq!(out["secret"], Value::String("***".into()));
    }

    #[test]
    fn depth_cap_passes_through_unchanged() {
        // max_depth = 1: root (depth 0) and its immediate children (depth 1)
        // are processed; a grandchild level (depth 2) exceeds the cap.
        let cfg = StructuredConfig {
            max_depth: 1,
            ..deny_cfg(&["token"])
        };
        let v: Value = serde_json::from_str(r#"{"token":"a"}"#).unwrap();
        let out = mask_value(&v, &cfg);
        assert_eq!(out["token"], Value::String("***".into()));
        let v2: Value = serde_json::from_str(r#"{"x":{"y":{"token":"a"}}}"#).unwrap();
        let out2 = mask_value(&v2, &cfg);
        assert_eq!(out2["x"]["y"]["token"], Value::String("a".into()));
    }

    #[test]
    fn scalars_pass_through() {
        let cfg = deny_cfg(&["token"]);
        assert_eq!(mask_value(&Value::from(42), &cfg), Value::from(42));
        assert_eq!(
            mask_value(&Value::String("token".into()), &cfg),
            Value::String("token".into())
        );
    }

    #[test]
    fn mask_json_str_roundtrip_and_error() {
        let cfg = deny_cfg(&["phone"]);
        let out = mask_json_str(r#"{"phone":"13812345678","n":3}"#, &cfg).unwrap();
        // serde_json's default map serializes keys in sorted order.
        let parsed: Value = serde_json::from_str(&out).unwrap();
        assert_eq!(parsed, serde_json::json!({"phone": "***", "n": 3}));
        let err = mask_json_str("not json", &cfg).unwrap_err();
        assert_eq!(err.kind, MaskErrorKind::InvalidArg);
    }
}
