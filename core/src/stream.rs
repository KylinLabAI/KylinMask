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
        let limit = n.saturating_sub(self.overlap);
        // Never cut through a match: masking a prefix that splits a span
        // emits its head unmasked (the tail is then no longer matchable).
        let tail = if is_end {
            n
        } else {
            self.engine
                .crossing_match_start(&self.pending, limit)
                .unwrap_or(limit)
        };
        // Never cut inside a UTF-8 character: mask_bytes() decodes with
        // from_utf8_lossy, so a split character would be emitted as U+FFFD.
        let mut cut = tail;
        while cut > 0 && cut < n && (self.pending[cut] & 0xC0) == 0x80 {
            cut -= 1;
        }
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

#[cfg(test)]
mod tests {
    use super::*;

    fn stream_all(engine: &Engine, text: &[u8], chunk: usize) -> String {
        let mut s = engine.stream();
        let mut out = String::new();
        for part in text.chunks(chunk) {
            out.push_str(&s.push(part));
        }
        out.push_str(&s.finish());
        out
    }

    #[test]
    fn short_chunks_match_single_shot() {
        let e = Engine::default();
        let text = b"contact 13812345678 or 13900001111 now";
        for chunk in [1usize, 2, 4, 8, 16] {
            assert_eq!(stream_all(&e, text, chunk), e.mask_bytes(text),
                       "chunk size {chunk}");
        }
    }

    #[test]
    fn span_straddling_the_flush_boundary_survives() {
        let e = Engine::default();
        let mut text = vec![b'x'; 120];
        text.extend_from_slice(b"13812345678");
        text.extend_from_slice(&vec![b'y'; 125]);
        assert_eq!(stream_all(&e, &text, text.len()), e.mask_bytes(&text));
        assert_eq!(stream_all(&e, &text, 17), e.mask_bytes(&text));
    }

    #[test]
    fn late_push_after_finish_is_masked() {
        let e = Engine::default();
        let mut s = e.stream();
        assert_eq!(s.finish(), "");
        assert_eq!(s.push(b"13812345678"), "138****5678");
    }

    #[test]
    fn flush_cut_never_splits_a_utf8_character() {
        let e = Engine::default();
        // 127 'x' then a 3-byte CJK char: the 128-byte flush boundary lands
        // inside the character, which must not become U+FFFD.
        let mut text = vec![b'x'; 127];
        text.extend_from_slice("中".as_bytes());
        text.extend_from_slice(b"13812345678");
        text.extend_from_slice(&vec![b'y'; 200]);
        let once = e.mask_bytes(&text);
        assert_eq!(stream_all(&e, &text, text.len()), once);
        assert_eq!(stream_all(&e, &text, 71), once);
        assert!(!stream_all(&e, &text, 71).contains('\u{FFFD}'));
    }
}
