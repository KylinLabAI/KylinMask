//! Masking strategies — convert a matched byte slice into its masked form.

/// How a matched sensitive substring is masked.
#[derive(Debug, Clone)]
pub struct MaskStrategy {
    pub keep_first: usize,
    pub keep_last: usize,
    pub mask_char: u8,
    pub mask_len: usize,
    /// Only mask ASCII digit runs, preserving other characters.
    pub mask_digits_only: bool,
    /// Preserve everything from the first occurrence of this byte onward.
    pub preserve_from: Option<u8>,
}

impl MaskStrategy {
    /// Apply the strategy to a matched slice, returning the masked bytes.
    pub fn apply(&self, input: &[u8]) -> Vec<u8> {
        // Preserve a trailing marker (e.g. email "@domain").
        if let Some(marker) = self.preserve_from {
            if let Some(pos) = input.iter().position(|&b| b == marker) {
                let (head, tail) = input.split_at(pos);
                let mut out = self.apply_core(head);
                out.extend_from_slice(tail);
                return out;
            }
        }
        self.apply_core(input)
    }

    fn apply_core(&self, input: &[u8]) -> Vec<u8> {
        if self.mask_digits_only {
            let mut out = Vec::with_capacity(input.len());
            for &b in input {
                if b.is_ascii_digit() {
                    out.push(self.mask_char);
                } else {
                    out.push(b);
                }
            }
            return out;
        }

        let n = input.len();
        let keep = self.keep_first + self.keep_last;
        let mask = if self.mask_len > 0 {
            self.mask_len
        } else {
            n.saturating_sub(keep)
        };

        let mut out = Vec::with_capacity(n + mask);
        let head = self.keep_first.min(n);
        out.extend_from_slice(&input[..head]);
        for _ in 0..mask {
            out.push(self.mask_char);
        }
        let tail_start = n.saturating_sub(self.keep_last);
        if tail_start > head {
            out.extend_from_slice(&input[tail_start..]);
        }
        out
    }
}
