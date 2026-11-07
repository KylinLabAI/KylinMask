//! The masking engine — the single compute layer.

use crate::buffer::with_scratch;
use crate::config::{EngineConfig, StructuredConfig};
use crate::error::MaskError;
use crate::rules::CompiledRules;
use crate::stream::StreamMasker;
use crate::structured;
use serde_json::Value;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Arc;

/// Per-rule hit counters. Cheap, lock-free atomics.
#[derive(Debug)]
pub struct HitStats {
    pub names: Vec<String>,
    pub counts: Vec<AtomicU64>,
    pub total: AtomicU64,
}

impl HitStats {
    fn new(names: Vec<String>) -> Arc<Self> {
        let counts = (0..names.len()).map(|_| AtomicU64::new(0)).collect();
        Arc::new(Self {
            names,
            counts,
            total: AtomicU64::new(0),
        })
    }

    /// Snapshot current counts.
    pub fn snapshot(&self) -> Vec<u64> {
        self.counts
            .iter()
            .map(|c| c.load(Ordering::Relaxed))
            .collect()
    }

    pub fn total(&self) -> u64 {
        self.total.load(Ordering::Relaxed)
    }
}

/// The masking engine. Cheap to clone (shares compiled rules + stats).
#[derive(Clone)]
pub struct Engine {
    rules: Arc<CompiledRules>,
    stats: Arc<HitStats>,
    structured: Option<StructuredConfig>,
}

impl Engine {
    /// Build an engine from an [`EngineConfig`].
    pub fn from_config(cfg: &EngineConfig) -> Result<Self, MaskError> {
        let rules = Arc::new(CompiledRules::from_config(cfg)?);
        let stats = HitStats::new(rules.names.clone());
        Ok(Self {
            rules,
            stats,
            structured: cfg.structured.clone(),
        })
    }

    /// Build an engine from a JSON config string.
    pub fn from_json(json: &str) -> Result<Self, MaskError> {
        let cfg = EngineConfig::from_json(json)?;
        Self::from_config(&cfg)
    }

    /// Access live hit statistics.
    pub fn stats(&self) -> &HitStats {
        &self.stats
    }

    /// Reset hit counters.
    pub fn reset_stats(&self) {
        for c in &self.stats.counts {
            c.store(0, Ordering::Relaxed);
        }
        self.stats.total.store(0, Ordering::Relaxed);
    }

    /// Mask raw bytes, returning a String.
    pub fn mask_bytes(&self, input: &[u8]) -> String {
        with_scratch(|out| {
            let re = &self.rules.regex;
            let n_rules = self.rules.slot_strategies.len();
            let mut last = 0usize;
            for caps in re.captures_iter(input) {
                let m = match caps.get(0) {
                    Some(m) => m,
                    None => continue,
                };
                out.extend_from_slice(&input[last..m.start()]);
                // Determine which rule group matched.
                let mut gi = 0;
                for g in 1..=n_rules {
                    if let Some(gm) = caps.get(g) {
                        if gm.start() == m.start() && gm.end() == m.end() {
                            gi = g;
                            break;
                        }
                    }
                }
                if gi > 0 {
                    let strat = &self.rules.slot_strategies[gi - 1];
                    let masked = strat.apply(m.as_bytes());
                    out.extend_from_slice(&masked);
                    self.stats.counts[gi - 1].fetch_add(1, Ordering::Relaxed);
                    self.stats.total.fetch_add(1, Ordering::Relaxed);
                }
                last = m.end();
            }
            out.extend_from_slice(&input[last..]);
            String::from_utf8_lossy(out).into_owned()
        })
    }

    /// Mask a single text string.
    pub fn mask_text(&self, text: &str) -> String {
        self.mask_bytes(text.as_bytes())
    }

    /// Start offset of the earliest match that straddles `limit`, if any.
    ///
    /// The streaming masker flushes a prefix only up to a byte offset that no
    /// match crosses; masking a prefix that cut a patch in half would emit the
    /// first part unmasked and lose the rest for the next window.
    pub fn crossing_match_start(&self, input: &[u8], limit: usize) -> Option<usize> {
        self.rules
            .regex
            .find_iter(input)
            .find(|m| m.start() < limit && m.end() > limit)
            .map(|m| m.start())
    }

    /// Whether this engine carries a structured (key-based) masking config.
    /// The C-FFI `kylinmask_mask_json` uses this to report "unsupported" via
    /// NULL instead of silently echoing unmasked JSON.
    pub fn has_structured(&self) -> bool {
        self.structured.is_some()
    }

    /// Structured (key-based) masking of a JSON value. Returns the input
    /// unchanged when no structured config is present on the engine.
    pub fn mask_structured(&self, value: &Value) -> Value {
        match &self.structured {
            Some(cfg) => structured::mask_value(value, cfg),
            None => value.clone(),
        }
    }

    /// Structured (key-based) masking of a JSON string.
    ///
    /// When structured mode is active, errors with
    /// [`MaskErrorKind::InvalidArg`] if `json` is not valid JSON. Without a
    /// structured config the input is returned unchanged (no parse).
    pub fn mask_json_str(&self, json: &str) -> Result<String, MaskError> {
        match &self.structured {
            Some(cfg) => structured::mask_json_str(json, cfg),
            None => Ok(json.to_string()),
        }
    }

    /// Mask a batch of texts.
    pub fn mask_batch(&self, texts: &[&str]) -> Vec<String> {
        texts.iter().map(|t| self.mask_text(t)).collect()
    }

    /// Create a new streaming masker bound to this engine.
    pub fn stream(&self) -> StreamMasker {
        StreamMasker::new(self.clone())
    }

    /// Combined regex pattern (for introspection / debugging).
    pub fn pattern(&self) -> &str {
        self.rules.regex.as_str()
    }

    /// Names of all active rules (in match priority order).
    pub fn rule_names(&self) -> &[String] {
        &self.rules.names
    }
}

impl Default for Engine {
    /// Default engine with the built-in rule set.
    fn default() -> Self {
        Self::from_config(&EngineConfig::with_builtin()).expect("built-in rules must compile")
    }
}
