//! wasm-bindgen entry point — the browser / Electron / miniprogram path.
//!
//! Compiled only under the `wasm` feature for `wasm32-unknown-unknown`.
//! `wasm-bindgen` generates the JS/TS glue (`lib/wasm/kylinmask.js`) that
//! `wrappers/js-lite/lib/engine.js` imports. The *same* Rust [`Engine`] powers
//! every other SDK — byte-identical masking on the canonical fixture set.
//!
//! Memory is managed entirely by wasm-bindgen's runtime (`String`/`Vec`
//! arguments and returns), which sidesteps the hand-rolled linear-memory
//! allocator that previously corrupted the wasm heap under allocation churn.

use crate::engine::Engine;
use wasm_bindgen::prelude::*;

/// Masking engine backed by the Rust KylinMask core, exposed to JS.
#[wasm_bindgen]
pub struct LiteEngine {
    engine: Engine,
}

#[wasm_bindgen]
impl LiteEngine {
    /// Build an engine. `config_json` is an optional JSON profile; pass
    /// `undefined`, `null`, or `""` for the built-in default rule set. Throws on
    /// invalid JSON.
    #[wasm_bindgen(constructor)]
    pub fn new(config_json: Option<String>) -> Result<LiteEngine, JsError> {
        let engine = match config_json.as_deref() {
            None | Some("") => Engine::default(),
            Some(s) => Engine::from_json(s).map_err(|e| JsError::new(&e.to_string()))?,
        };
        Ok(LiteEngine { engine })
    }

    /// Mask free text.
    #[wasm_bindgen(js_name = maskText)]
    pub fn mask_text(&self, text: &str) -> String {
        self.engine.mask_text(text)
    }

    /// Mask a batch of texts (one engine pass each).
    #[wasm_bindgen(js_name = maskBatch)]
    pub fn mask_batch(&self, texts: Vec<String>) -> Vec<String> {
        let refs: Vec<&str> = texts.iter().map(String::as_str).collect();
        self.engine.mask_batch(&refs)
    }

    /// Structured (key-based) masking of a JSON string. Throws when this engine
    /// has no structured config, and on invalid JSON.
    #[wasm_bindgen(js_name = maskJson)]
    pub fn mask_json(&self, json: &str) -> Result<String, JsError> {
        if !self.engine.has_structured() {
            return Err(JsError::new("engine has no structured config"));
        }
        self.engine
            .mask_json_str(json)
            .map_err(|e| JsError::new(&e.to_string()))
    }
}
