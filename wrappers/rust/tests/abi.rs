//! ABI conformance for the thin Rust façade. Requires `KYLINMASK_LIB_DIR`
//! (or `KYLINMASK_LIB`) to point at the staged core — see `build.rs`.

use kylinmask::{default_config, version, Engine};

fn profile(name: &str) -> String {
    let p = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../configs/profiles")
        .join(format!("{name}.json"));
    std::fs::read_to_string(p).expect("profile config")
}

#[test]
fn version_and_default_config() {
    assert!(version().starts_with("kylinmask/"), "{}", version());
    let cfg = default_config();
    assert!(cfg.contains("\"include_builtin\": true"), "{cfg}");
    let e = Engine::from_json(&cfg).unwrap();
    assert_eq!(e.mask("13812345678").unwrap(), "138****5678");
}

#[test]
fn builtin_rules() {
    let e = Engine::new().unwrap();
    assert_eq!(e.mask("联系 13812345678 或 13900001111").unwrap(),
               "联系 138****5678 或 139****1111");
    assert_eq!(e.mask("身份证 11010519900307123X 已验证").unwrap(),
               "身份证 110105********123X 已验证");
    assert_eq!(e.mask("邮箱 alice.bob@example.com 收到").unwrap(),
               "邮箱 a****@example.com 收到");
    assert_eq!(e.mask("卡号 6217001234567890123 支付").unwrap(),
               "卡号 621700********90123 支付");
    assert_eq!(e.mask("来自 192.168.1.100 的请求").unwrap(),
               "来自 ***.***.*.*** 的请求");
    assert_eq!(e.mask("hello world").unwrap(), "hello world");
    assert_eq!(e.mask("前缀🙂 联系13812345678 后缀").unwrap(),
               "前缀🙂 联系138****5678 后缀");
}

#[test]
fn config_profiles_and_no_state_bleed() {
    let pii = Engine::new().unwrap();
    let logger = Engine::from_json(&profile("logger-v1")).unwrap();
    assert_eq!(pii.mask("联系 13812345678").unwrap(), "联系 138****5678");
    assert_eq!(logger.mask("联系 13812345678").unwrap(), "联系 13812345678");
    assert_eq!(logger.mask_json("{\"token\":\"abc\"}").unwrap(),
               "{\"token\":\"***\"}");
    let lite = Engine::from_json(&profile("lite")).unwrap();
    assert_eq!(lite.mask("电话13812345678 邮箱a@b.com 来自192.168.1.100").unwrap(),
               "电话138****5678 邮箱a****@b.com 来自192.168.1.100");
}

#[test]
fn structured_masking() {
    let logger = Engine::from_json(&profile("logger-v1")).unwrap();
    assert_eq!(logger.mask_json("{\"user\":\"alice\",\"token\":\"abc\",\"n\":1}").unwrap(),
               "{\"n\":1,\"token\":\"***\",\"user\":\"alice\"}");
    assert_eq!(logger.mask_json(
        "{\"a\":{\"password\":\"p\"},\"l\":[{\"api_key\":\"k\"}],\"API_KEY\":\"z\"}").unwrap(),
        "{\"API_KEY\":\"***\",\"a\":{\"password\":\"***\"},\"l\":[{\"api_key\":\"***\"}]}");
}

#[test]
fn error_codes_are_reported() {
    let bad_cfg = Engine::from_json("{").unwrap_err();
    assert_eq!(bad_cfg.code, 2, "{bad_cfg}");
    let bad_re = Engine::from_json(
        "{\"include_builtin\":false,\"rules\":[{\"name\":\"broken\",\"pattern\":\"(\"}]}")
        .unwrap_err();
    assert_eq!(bad_re.code, 3, "{bad_re}");
    let plain = Engine::new().unwrap();
    assert_eq!(plain.mask_json("{\"token\":\"abc\"}").unwrap_err().code, 5);
    let logger = Engine::from_json(&profile("logger-v1")).unwrap();
    assert_eq!(logger.mask_json("not json").unwrap_err().code, 1);
    assert_eq!(plain.mask_bytes(b"\xc3\x28").unwrap_err().code, 1);
    assert_eq!(plain.mask_bytes(b"13812345678\0").unwrap_err().code, 6);
}

#[test]
fn batch_preserves_order() {
    let e = Engine::new().unwrap();
    assert_eq!(e.mask_batch(&["13812345678", "a@b.com", "hello"]).unwrap(),
               vec!["138****5678", "a****@b.com", "hello"]);
    assert!(e.mask_batch(&[]).unwrap().is_empty());
    let big = vec!["13812345678"; 1000];
    let out = e.mask_batch(&big).unwrap();
    assert_eq!(out.len(), 1000);
    assert!(out.iter().all(|s| s == "138****5678"));
}

#[test]
fn stream_equals_single_shot() {
    let e = Engine::new().unwrap();
    let text = "联系 13812345678 或 13900001111";
    let single = e.mask(text).unwrap();
    let mut s = e.stream().unwrap();
    let joined = format!("{}{}{}", s.push("联系 13812".as_bytes()),
                         s.push("345678 或 13900001111".as_bytes()), s.finish());
    assert_eq!(joined, single);

    let mut s = e.stream().unwrap();
    let mut out = String::new();
    for chunk in text.as_bytes().chunks(4) {
        out.push_str(&s.push(chunk));
    }
    out.push_str(&s.finish());
    assert_eq!(out, single);

    let mut s = e.stream().unwrap();
    let _ = s.finish();
    assert_eq!(s.push(b"13812345678"), "138****5678");
}

#[test]
fn stats_report_rules_in_order() {
    let e = Engine::new().unwrap();
    let _ = e.mask("13812345678").unwrap();
    let _ = e.mask("a@b.com").unwrap();
    let s = e.stats();
    assert_eq!(s.total, 2);
    assert_eq!(s.rules, vec![
        ("phone".to_string(), 1),
        ("idcard".to_string(), 0),
        ("email".to_string(), 1),
        ("bankcard".to_string(), 0),
        ("ip".to_string(), 0),
    ]);
}
