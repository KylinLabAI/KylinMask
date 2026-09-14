//! Simple std-only throughput benchmark (no external deps).
//!
//! Run with: `cargo run --release --example bench`

use std::time::Instant;

use kylinmask::Engine;

fn sample() -> String {
    let line = "用户13812345678于2024年使用身份证11010519900307123X在a.b@example.com \
                消费银行卡6217001234567890123，IP 192.168.1.100访问了服务。";
    let mut s = String::with_capacity(line.len() * 2000);
    for _ in 0..2000 {
        s.push_str(line);
        s.push('\n');
    }
    s
}

fn main() {
    let eng = Engine::default();
    let text = sample();
    let bytes = text.len() as f64;

    // warmup
    for _ in 0..20 {
        let _ = eng.mask_text(&text);
    }

    let iters = 200;
    let start = Instant::now();
    for _ in 0..iters {
        let _ = eng.mask_text(&text);
    }
    let elapsed = start.elapsed();

    let total_bytes = bytes * iters as f64;
    let mb_per_s = total_bytes / (1024.0 * 1024.0) / elapsed.as_secs_f64();
    println!("masked {} iterations in {:?}", iters, elapsed);
    println!("throughput ≈ {:.2} MB/s", mb_per_s);
    println!(
        "sample masked:\n{}",
        eng.mask_text(&sample().lines().take(2).collect::<Vec<_>>().join("\n"))
    );
}
