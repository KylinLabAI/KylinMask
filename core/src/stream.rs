//! Chunked streaming masker.
//!
//! Large texts are processed in chunks without loading the whole payload into
//! memory. An overlap window carries the tail of each chunk forward so that a
//! sensitive span split across a chunk boundary is still detected.

use crate::engine::Engine;

const DEFAULT_OVERLAP: usize = 128;

/// Stateful streaming masker.
pub struct StreamMasker {
    engine: Engine,
    pending: Vec<u8>,
    overlap: usize,
    finished: bool,
}

impl StreamMasker {
    pub(crate) fn new(engine: Engine) -> Self {
        Self {
            engine,
            pending: Vec::with_capacity(DEFAULT_OVERLAP * 2),
            overlap: DEFAULT_OVERLAP,
            finished: false,
        }
    }

    /// Feed a chunk; returns the masked prefix that is safe to emit now.
    pub fn push(&mut self, chunk: &[u8]) -> String {
        if self.finished {
            // Late push after finish: mask the tail and emit immediately.
            self.pending.extend_from_slice(chunk);
            let out = self.engine.mask_bytes(&self.pending);
            self.pending.clear();
            return out;
        }
        self.pending.extend_from_slice(chunk);
        self.drain(false)
    }

    /// Signal end-of-stream; returns any remaining buffered (masked) text.
    pub fn finish(&mut self) -> String {
        self.finished = true;
        self.drain(true)
    }

    fn drain(&mut self, is_end: bool) -> String {
        let n = self.pending.len();
        // Leave an overlap window that could still contain a match start.
        // This must hold for SHORT chunks too (n <= overlap): emitting them
        // whole is what loses a span split across a chunk boundary, and short
        // chunks are the common case (log lines). Only end-of-stream flushes.
        let cut = if is_end {
            n
        } else {
            n.saturating_sub(self.overlap)
        };
        let seg = self.pending[..cut].to_vec();
        let masked = self.engine.mask_bytes(&seg);
        if cut < n {
            self.pending.drain(..cut);
        } else {
            self.pending.clear();
        }
        masked
    }
}
