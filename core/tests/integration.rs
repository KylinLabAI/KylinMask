//! Integration tests for the KylinMask engine (safe API + C-FFI).

use kylinmask::ffi::*;
use kylinmask::Engine;
use std::ffi::{CStr, CString};

#[test]
fn phone_masked_keep_head_tail() {
    let eng = Engine::default();
    let out = eng.mask_text("联系 13812345678 或 13900001111");
    assert_eq!(out, "联系 138****5678 或 139****1111");
}

#[test]
fn idcard_masked() {
    let eng = Engine::default();
    let out = eng.mask_text("身份证 11010519900307123X 已验证");
    assert!(out.contains("110105********123X"));
    assert!(!out.contains("19900307"));
}

#[test]
fn email_preserves_domain() {
    let eng = Engine::default();
    let out = eng.mask_text("邮箱 alice.bob@example.com 收到");
    // first char kept, '@domain' preserved
    assert!(out.starts_with("邮箱 a"));
    assert!(out.contains("@example.com"));
    assert!(!out.contains("alice"));
}

#[test]
fn bankcard_keeps_last4() {
    let eng = Engine::default();
    let out = eng.mask_text("卡号 6217001234567890123 支付");
    assert!(out.ends_with("0123 支付"));
    assert!(out.contains("****"));
}

#[test]
fn ip_masks_digits_only() {
    let eng = Engine::default();
    let out = eng.mask_text("来自 192.168.1.100 的请求");
    assert_eq!(out, "来自 ***.***.*.*** 的请求");
    assert!(out.contains('.'));
    assert!(!out.contains("192"));
}

#[test]
fn batch_and_stream_consistent() {
    let eng = Engine::default();
    let texts = ["电话13812345678", "邮箱a@b.com"];
    let batched = eng.mask_batch(&texts);
    let streamed: String = {
        let mut sm = eng.stream();
        let mut acc = String::new();
        for t in texts {
            acc.push_str(&sm.push(t.as_bytes()));
        }
        acc.push_str(&sm.finish());
        acc
    };
    assert_eq!(batched.join(""), streamed);
}

#[test]
fn stream_carries_split_match_across_short_chunks() {
    // Chunks shorter than the overlap window still hand their tail forward,
    // so a phone number split across a boundary is masked end to end.
    let eng = Engine::default();
    let mut sm = eng.stream();
    let mut acc = String::new();
    acc.push_str(&sm.push(b"call 13812"));
    acc.push_str(&sm.push(b"345678 end"));
    acc.push_str(&sm.finish());
    assert_eq!(acc, "call 138****5678 end");
}

#[test]
fn custom_config_overrides_builtins() {
    let json = r##"{
        "include_builtin": false,
        "rules": [
            { "name": "word", "pattern": "SECRET", "strategy": { "keep_first": 0, "keep_last": 0, "mask_char": "#", "mask_len": 6 } }
        ]
    }"##;
    let eng = Engine::from_json(json).expect("valid config");
    let out = eng.mask_text("this is SECRET data");
    assert_eq!(out, "this is ###### data");
}

#[test]
fn stats_count_hits() {
    let eng = Engine::default();
    eng.reset_stats();
    let _ = eng.mask_text("13812345678 呼 13900001111");
    let st = eng.stats();
    assert_eq!(st.total(), 2);
    let names = st.names.clone();
    let idx = names.iter().position(|n| n == "phone").unwrap();
    assert_eq!(st.snapshot()[idx], 2);
}

// ---- C-FFI tests ----

unsafe fn cstr(s: &str) -> *mut std::os::raw::c_char {
    CString::new(s).unwrap().into_raw()
}

#[test]
fn ffi_roundtrip() {
    unsafe {
        let e = kylinmask_create(std::ptr::null(), 0, std::ptr::null_mut());
        assert!(!e.is_null());
        let in_text = cstr("电话13812345678 邮箱a@b.com");
        let in_len = CStr::from_ptr(in_text).to_bytes().len();
        let out = kylinmask_mask_text(e, in_text, in_len, std::ptr::null_mut());
        assert!(!out.is_null());
        let s = CStr::from_ptr(out).to_str().unwrap().to_string();
        kylinmask_free_string(in_text);
        kylinmask_free_string(out);
        kylinmask_destroy(e);
        assert!(s.contains("138****5678"));
        assert!(s.contains("@b.com"));
    }
}

#[test]
fn ffi_last_error_is_populated_on_bad_config() {
    unsafe {
        let mut err: std::os::raw::c_int = 0;
        let bad = cstr("this is not json");
        let bad_len = CStr::from_ptr(bad).to_bytes().len();
        let e = kylinmask_create(bad, bad_len, &mut err);
        assert!(e.is_null());
        assert_ne!(err, 0);
        let msg = std::ffi::CStr::from_ptr(kylinmask_last_error())
            .to_str()
            .unwrap()
            .to_string();
        assert!(!msg.is_empty());
        kylinmask_free_string(bad);
        let _ = e;
    }
}

#[test]
fn ffi_batch_and_stats() {
    unsafe {
        let e = kylinmask_create(std::ptr::null(), 0, std::ptr::null_mut());
        let inputs: [*const std::os::raw::c_char; 2] = [
            cstr("13812345678") as *const _,
            cstr("13900001111") as *const _,
        ];
        // `lens` is REQUIRED (TODO-013 removed the NUL-terminated fallback):
        // byte lengths, count elements.
        let lens: [usize; 2] = [11, 11];
        let arr = kylinmask_mask_batch(
            e,
            inputs.as_ptr(),
            lens.as_ptr(),
            inputs.len(),
            std::ptr::null_mut(),
        );
        assert_eq!(arr.len, 2);
        let first = CStr::from_ptr(*arr.data).to_str().unwrap().to_string();
        assert_eq!(first, "138****5678");
        kylinmask_free_string_array(&arr as *const _ as *mut _);

        // A null `lens` with a non-zero count is now an INVALID_ARG error and
        // an empty result — never a silent NUL-terminated scan.
        let bad = kylinmask_mask_batch(e, inputs.as_ptr(), std::ptr::null(), 2,
                                       std::ptr::null_mut());
        assert_eq!(bad.len, 0);
        let msg = CStr::from_ptr(kylinmask_last_error()).to_str().unwrap();
        assert!(msg.contains("length"), "unexpected last_error: {msg}");

        let st = kylinmask_stats(e);
        assert!(st.total >= 2);
        kylinmask_free_stats(&st as *const _ as *mut _);
        kylinmask_destroy(e);
    }
}

#[test]
fn ffi_stream_across_boundary() {
    unsafe {
        let e = kylinmask_create(std::ptr::null(), 0, std::ptr::null_mut());
        let s = kylinmask_stream_create(e, std::ptr::null_mut());
        // Split a phone number across two chunks. Pad chunk1 beyond the 128-byte
        // overlap window so the engine carries the split "138"/"12345678" across.
        let p1 = cstr(&format!("{}{}", "A".repeat(200), "138"));
        let p2 = cstr("12345678后缀");
        let l1 = std::ffi::CStr::from_ptr(p1).to_bytes().len();
        let l2 = std::ffi::CStr::from_ptr(p2).to_bytes().len();
        let o1 = kylinmask_stream_push(s, p1, l1);
        let o2 = kylinmask_stream_push(s, p2, l2);
        let o3 = kylinmask_stream_finish(s);
        let acc = [
            CStr::from_ptr(o1).to_str().unwrap().to_string(),
            CStr::from_ptr(o2).to_str().unwrap().to_string(),
            CStr::from_ptr(o3).to_str().unwrap().to_string(),
        ]
        .concat();
        kylinmask_free_string(p1);
        kylinmask_free_string(p2);
        kylinmask_free_string(o1);
        kylinmask_free_string(o2);
        kylinmask_free_string(o3);
        kylinmask_stream_destroy(s);
        kylinmask_destroy(e);
        assert!(acc.contains("138****5678"), "got: {acc}");
        assert!(acc.contains("后缀"));
    }
}
