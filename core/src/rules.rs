//! Compiled rule set — a single combined SIMD-accelerated regex with one
//! capture group per rule, plus a strategy lookup keyed by capture-group index.

use crate::config::{EngineConfig, RuleConfig};
use crate::error::MaskError;
use crate::masker::MaskStrategy;
use regex::bytes::Regex;

/// A compiled rule: name + regex group index + strategy.
pub struct CompiledRules {
    pub regex: Regex,
    /// Indexed by capture-group index minus 1.
    pub slot_strategies: Vec<MaskStrategy>,
    pub names: Vec<String>,
}

impl CompiledRules {
    /// Compile a resolved rule list into a single combined regex.
    pub fn compile(rules: &[RuleConfig]) -> Result<Self, MaskError> {
        let mut pattern = String::new();
        let mut slot_strategies: Vec<MaskStrategy> = Vec::new();
        let mut names: Vec<String> = Vec::new();

        for (i, rc) in rules.iter().enumerate() {
            if i > 0 {
                pattern.push('|');
            }
            // Each rule becomes one named capture group `(?P<rN>pattern)`.
            pattern.push_str(&format!("(?P<r{i}>{})", rc.pattern));
            slot_strategies.push((&rc.strategy).into());
            names.push(rc.name.clone());
        }

        if pattern.is_empty() {
            // Guarantee a compilable, never-matching pattern (the regex crate
            // rejects look-around, so `$!?` tricks are not usable here).
            pattern.push_str("[^\\s\\S]");
        }

        let regex = Regex::new(&pattern)?;
        Ok(Self {
            regex,
            slot_strategies,
            names,
        })
    }

    /// Build from an [`EngineConfig`].
    pub fn from_config(cfg: &EngineConfig) -> Result<Self, MaskError> {
        let rules = cfg.resolve();
        Self::compile(&rules)
    }
}
