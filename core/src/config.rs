//! Configuration model for the masking engine.
//!
//! The engine is fully JSON-configurable. A config can either rely on the
//! built-in rule set (`include_builtin = true`) or define a fully custom set
//! of rules. Each rule pairs a regex pattern with a masking strategy.

use crate::error::MaskError;
use crate::masker::MaskStrategy;
use serde::{Deserialize, Serialize};

fn default_true() -> bool {
    true
}
fn default_keep_first() -> usize {
    0
}
fn default_keep_last() -> usize {
    0
}
fn default_mask_char() -> char {
    '*'
}

/// Per-rule masking strategy (mirrors [`MaskStrategy`]).
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct MaskStrategyConfig {
    #[serde(default = "default_keep_first")]
    pub keep_first: usize,
    #[serde(default = "default_keep_last")]
    pub keep_last: usize,
    #[serde(default = "default_mask_char")]
    pub mask_char: char,
    /// Number of mask chars to insert. `0` means auto (= matched_len - keep).
    #[serde(default)]
    pub mask_len: usize,
    /// If `true`, only runs of ASCII digits inside the match are masked,
    /// preserving separators (e.g. dots in an IP).
    #[serde(default)]
    pub mask_digits_only: bool,
    /// If set, everything from the first occurrence of this byte onward is
    /// preserved verbatim (e.g. keep the `@domain` part of an email).
    #[serde(default)]
    pub preserve_from: Option<char>,
}

impl Default for MaskStrategyConfig {
    fn default() -> Self {
        Self {
            keep_first: 0,
            keep_last: 0,
            mask_char: '*',
            mask_len: 0,
            mask_digits_only: false,
            preserve_from: None,
        }
    }
}

impl From<&MaskStrategyConfig> for MaskStrategy {
    fn from(c: &MaskStrategyConfig) -> Self {
        MaskStrategy {
            keep_first: c.keep_first,
            keep_last: c.keep_last,
            mask_char: c.mask_char as u8,
            mask_len: c.mask_len,
            mask_digits_only: c.mask_digits_only,
            preserve_from: c.preserve_from.map(|c| c as u8),
        }
    }
}

/// A single rule definition.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct RuleConfig {
    pub name: String,
    #[serde(default = "default_true")]
    pub enabled: bool,
    pub pattern: String,
    #[serde(default)]
    pub strategy: MaskStrategyConfig,
}

/// Structured (key-based) masking configuration — the log-sink redaction mode.
///
/// When present on an [`EngineConfig`], [`Engine::mask_structured`] walks a
/// JSON value and replaces the value of every object key whose lowercased name
/// appears in `key_denylist` with `value_mask` (default `"***"`), recursively.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct StructuredConfig {
    /// Lowercased key names whose values must be masked.
    #[serde(default)]
    pub key_denylist: Vec<String>,
    /// Replacement inserted for denied values.
    #[serde(default = "default_value_mask")]
    pub value_mask: String,
    /// Maximum recursion depth; beyond it values are passed through unchanged.
    #[serde(default = "default_max_depth")]
    pub max_depth: usize,
}

fn default_value_mask() -> String {
    "***".to_string()
}
fn default_max_depth() -> usize {
    64
}

impl Default for StructuredConfig {
    fn default() -> Self {
        Self {
            key_denylist: Vec::new(),
            value_mask: default_value_mask(),
            max_depth: default_max_depth(),
        }
    }
}

impl StructuredConfig {
    /// The workspace unified-logger deny list (contract §6.3).
    pub fn logger_denylist() -> Vec<String> {
        [
            "password",
            "token",
            "authorization",
            "secret",
            "cookie",
            "ssn",
            "id_card",
            "phone",
            "email",
            "api_key",
        ]
        .iter()
        .map(|s| s.to_string())
        .collect()
    }

    /// Structured config for the `logger-v1` profile.
    pub fn logger_v1() -> Self {
        Self {
            key_denylist: Self::logger_denylist(),
            ..Default::default()
        }
    }
}

/// Top-level engine configuration.
#[derive(Debug, Clone, Deserialize, Serialize, Default)]
pub struct EngineConfig {
    #[serde(default)]
    pub version: u32,
    #[serde(default)]
    pub rules: Vec<RuleConfig>,
    /// Whether to prepend the built-in rule set before user rules. Default true.
    #[serde(default = "default_true")]
    pub include_builtin: bool,
    /// Optional structured (key-based) masking mode. Absent = disabled.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub structured: Option<StructuredConfig>,
}

/// Built-in rule set covering common PII fields. Some broad/optional rules
/// (name, address) ship disabled by default to avoid false positives — enable
/// them in your config when appropriate.
pub fn builtin_rules() -> Vec<RuleConfig> {
    let r = |name: &str, enabled: bool, pattern: &str, s: MaskStrategyConfig| RuleConfig {
        name: name.to_string(),
        enabled,
        pattern: pattern.to_string(),
        strategy: s,
    };
    vec![
        r(
            "phone",
            true,
            r"1[3-9][0-9]{9}",
            MaskStrategyConfig {
                keep_first: 3,
                keep_last: 4,
                mask_char: '*',
                mask_len: 4,
                ..Default::default()
            },
        ),
        r(
            "idcard",
            true,
            r"(?:[0-9]{17}[0-9Xx]|[0-9]{15})",
            MaskStrategyConfig {
                keep_first: 6,
                keep_last: 4,
                mask_char: '*',
                mask_len: 8,
                ..Default::default()
            },
        ),
        r(
            "email",
            true,
            r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
            MaskStrategyConfig {
                keep_first: 1,
                keep_last: 0,
                mask_char: '*',
                mask_len: 4,
                preserve_from: Some('@'),
                ..Default::default()
            },
        ),
        r(
            "bankcard",
            true,
            r"\b[0-9]{16,19}\b",
            MaskStrategyConfig {
                keep_first: 0,
                keep_last: 4,
                mask_char: '*',
                mask_len: 12,
                ..Default::default()
            },
        ),
        r(
            "ip",
            true,
            r"\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b",
            MaskStrategyConfig {
                keep_first: 0,
                keep_last: 0,
                mask_char: '*',
                mask_len: 0,
                mask_digits_only: true,
                ..Default::default()
            },
        ),
        r(
            "name",
            false,
            r"\p{Han}{2,4}",
            MaskStrategyConfig {
                keep_first: 1,
                keep_last: 0,
                mask_char: '*',
                mask_len: 1,
                ..Default::default()
            },
        ),
        r(
            "address",
            false,
            r"\p{Han}{1,7}(?:省|市|区|县|路|街|巷|号|栋|幢|单元|室|大厦|广场)",
            MaskStrategyConfig {
                keep_first: 0,
                keep_last: 0,
                mask_char: '*',
                mask_len: 6,
                ..Default::default()
            },
        ),
        // Secret/token rules (opt-in; regexes adopted from the JinJinXia
        // desensitize crate so patterns stay single-sourced across the
        // workspace). Disabled by default to keep the default engine
        // byte-compatible for existing consumers.
        r(
            "github_token",
            false,
            r"\b(?:gh[pousr]|github_pat)_[A-Za-z0-9]{20,}\b",
            MaskStrategyConfig {
                keep_first: 4,
                keep_last: 4,
                mask_char: '*',
                mask_len: 0,
                ..Default::default()
            },
        ),
        r(
            "gitlab_token",
            false,
            r"\bglpat-[A-Za-z0-9_-]{20,}\b",
            MaskStrategyConfig {
                keep_first: 4,
                keep_last: 4,
                mask_char: '*',
                mask_len: 0,
                ..Default::default()
            },
        ),
        r(
            "openai_key",
            false,
            r"\bsk-[A-Za-z0-9]{20,}\b",
            MaskStrategyConfig {
                keep_first: 4,
                keep_last: 4,
                mask_char: '*',
                mask_len: 0,
                ..Default::default()
            },
        ),
        r(
            "anthropic_key",
            false,
            r"\bsk-ant-[A-Za-z0-9_-]{20,}\b",
            MaskStrategyConfig {
                keep_first: 4,
                keep_last: 4,
                mask_char: '*',
                mask_len: 0,
                ..Default::default()
            },
        ),
        r(
            "aws_access_key",
            false,
            r"\bAKIA[0-9A-Z]{16}\b",
            MaskStrategyConfig {
                keep_first: 4,
                keep_last: 4,
                mask_char: '*',
                mask_len: 0,
                ..Default::default()
            },
        ),
        r(
            "sha_hex",
            false,
            r"\b[0-9a-f]{40,64}\b",
            MaskStrategyConfig {
                keep_first: 6,
                keep_last: 0,
                mask_char: '*',
                mask_len: 0,
                ..Default::default()
            },
        ),
        // `scheme://user:pass@` — the combined regex keeps `://` (3 chars) and
        // the trailing `@` (1 char); everything between is masked, so both the
        // userinfo and password are hidden: `https://****@host`.
        r(
            "url_credentials",
            false,
            r"://[^:/@\s]+:[^@/\s]+@",
            MaskStrategyConfig {
                keep_first: 3,
                keep_last: 1,
                mask_char: '*',
                mask_len: 0,
                ..Default::default()
            },
        ),
        // `api_key: <value>` / `bearer <value>` assignments — the whole
        // assignment (keyword + separator + value) is masked because the
        // whole-match strategy model cannot keep a variable-length keyword.
        r(
            "api_key_assign",
            false,
            r#"(?i)\b(?:api[_-]?key|bearer)\b["']?\s*[:=]\s*["']?[A-Za-z0-9._\-]{8,}"#,
            MaskStrategyConfig {
                keep_first: 0,
                keep_last: 0,
                mask_char: '*',
                mask_len: 0,
                ..Default::default()
            },
        ),
    ]
}

impl EngineConfig {
    /// Default configuration: built-in rules only.
    pub fn with_builtin() -> Self {
        EngineConfig {
            include_builtin: true,
            ..EngineConfig::default()
        }
    }

    /// `logger-v1` profile: sink-level key-denylist redaction only (unified
    /// logger contract §6.3). No content rules — callers layer their own.
    pub fn logger_v1() -> Self {
        EngineConfig {
            include_builtin: false,
            structured: Some(StructuredConfig::logger_v1()),
            ..EngineConfig::default()
        }
    }

    /// `lite` profile: the three highest-value PII content rules only
    /// (phone, idcard, email) — for size/latency-constrained targets.
    pub fn lite() -> Self {
        let keep = |name: &str| {
            let mut r = builtin_rules()
                .into_iter()
                .find(|rule| rule.name == name)
                .unwrap_or_else(|| panic!("builtin rule {name} must exist"));
            r.enabled = true;
            r
        };
        EngineConfig {
            include_builtin: false,
            rules: vec![keep("phone"), keep("idcard"), keep("email")],
            ..EngineConfig::default()
        }
    }

    /// Parse a config from a JSON string.
    pub fn from_json(json: &str) -> Result<Self, MaskError> {
        let c: EngineConfig = serde_json::from_str(json)?;
        Ok(c)
    }

    /// Resolve the effective rule list (built-ins + user rules).
    pub fn resolve(&self) -> Vec<RuleConfig> {
        let mut out = Vec::new();
        if self.include_builtin {
            out.extend(builtin_rules());
        }
        out.extend(self.rules.iter().cloned());
        out.retain(|r| r.enabled);
        out
    }

    /// Serialize a default config template (built-ins enabled, no extras).
    pub fn default_config_json() -> String {
        let cfg = EngineConfig::with_builtin();
        serde_json::to_string_pretty(&cfg).unwrap_or_else(|_| "{}".to_string())
    }
}
