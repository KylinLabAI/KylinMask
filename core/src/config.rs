//! Configuration model for the masking engine.
//!
//! The engine is fully JSON-configurable. A config can either rely on the
//! built-in rule set (`include_builtin = true`) or define a fully custom set
//! of rules. Each rule pairs a regex pattern with a masking strategy.

use crate::error::MaskError;
use crate::masker::MaskStrategy;
use serde::{Deserialize, Serialize};

fn default_true() -> bool { true }
fn default_keep_first() -> usize { 0 }
fn default_keep_last() -> usize { 0 }
fn default_mask_char() -> char { '*' }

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
        r("phone", true, r"1[3-9][0-9]{9}", MaskStrategyConfig {
            keep_first: 3, keep_last: 4, mask_char: '*', mask_len: 4, ..Default::default()
        }),
        r("idcard", true, r"(?:[0-9]{17}[0-9Xx]|[0-9]{15})", MaskStrategyConfig {
            keep_first: 6, keep_last: 4, mask_char: '*', mask_len: 8, ..Default::default()
        }),
        r("email", true, r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", MaskStrategyConfig {
            keep_first: 1, keep_last: 0, mask_char: '*', mask_len: 4,
            preserve_from: Some('@'), ..Default::default()
        }),
        r("bankcard", true, r"\b[0-9]{16,19}\b", MaskStrategyConfig {
            keep_first: 0, keep_last: 4, mask_char: '*', mask_len: 12, ..Default::default()
        }),
        r("ip", true, r"\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b", MaskStrategyConfig {
            keep_first: 0, keep_last: 0, mask_char: '*', mask_len: 0,
            mask_digits_only: true, ..Default::default()
        }),
        r("name", false, r"\p{Han}{2,4}", MaskStrategyConfig {
            keep_first: 1, keep_last: 0, mask_char: '*', mask_len: 1, ..Default::default()
        }),
        r("address", false, r"\p{Han}{1,7}(?:省|市|区|县|路|街|巷|号|栋|幢|单元|室|大厦|广场)", MaskStrategyConfig {
            keep_first: 0, keep_last: 0, mask_char: '*', mask_len: 6, ..Default::default()
        }),
    ]
}

impl EngineConfig {
    /// Default configuration: built-in rules only.
    pub fn with_builtin() -> Self {
        let mut c = EngineConfig::default();
        c.include_builtin = true;
        c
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
