//! Thread-local scratch buffer pool.
//!
//! The masking hot path is allocation-light: each thread reuses a single
//! growable buffer, so repeated calls do not churn the allocator. Combined
//! with `Arc<CompiledRules>` this yields a lock-free concurrent model — no
//! locks are taken on the read path.

thread_local! {
    static SCRATCH: std::cell::RefCell<Vec<u8>> =
        std::cell::RefCell::new(Vec::with_capacity(8192));
}

/// Run `f` with a reusable scratch buffer (cleared before and after).
pub fn with_scratch<R>(f: impl FnOnce(&mut Vec<u8>) -> R) -> R {
    SCRATCH.with(|cell| {
        let mut buf = cell.borrow_mut();
        buf.clear();
        let r = f(&mut *buf);
        buf.clear();
        r
    })
}
