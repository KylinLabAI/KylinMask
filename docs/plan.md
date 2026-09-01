# Stage F — Implementation Plan (plan.md)

**Owner**: Full-Stack Software Engineer · Skill: `implementation-planner`

> 基于 `tech_design.md` 与已搭好的仓库骨架（Stage H）。每个特性拆为 I 任务 + 单测/集成测。

## 任务清单（I 任务）

| Task ID | 特性 | 内容 | 测试 |
|---------|------|------|------|
| I-mask-single | 单条脱敏 | `Engine::mask_text` + 内置规则 | phone/idcard/email/bankcard/ip 正确性 |
| I-mask-batch | 批量脱敏 | `Engine::mask_batch` | 数组有序、正确 |
| I-mask-stream | 流式脱敏 | `StreamMasker` 分块 + carry | 跨块命中手机号 |
| I-config | 自定义规则 | JSON 解析 + 热更新（Arc 替换） | 关内置/自定义生效 |
| I-stats | 命中统计 | `HitStats` 原子计数 | 计数准确、可重置 |
| I-ffi | C‑FFI 表面 | 14 个导出函数 + 释放配对 | FFI roundtrip / batch / stream / stats |
| I-bindings | 多语言 SDK | Rust/C++/Python/Node/Go/Java 封装 | 各语言冒烟 |
| I-perf | 性能基线 | `examples/bench.rs` | 吞吐基线、无回归 |

## 执行顺序

1. 内核：`I-mask-single → I-mask-batch → I-mask-stream → I-config → I-stats`
2. 接口：`I-ffi`（依赖内核全部 I 任务）
3. 封装：`I-bindings`（依赖 `I-ffi`）
4. 非功能：`I-perf`（贯穿）

## 释放门（Stage I → J）

全部 I 任务完成 → 运行 `code-reviewer` 集成面审查 → PASS 后放行 Stage J E2E。

## 交付

- `cargo test --release` 全绿（11 集成用例 + doctest）。
- 四语言（Rust/C++/Python/Node）冒烟脚本通过；Go/Java 源码 + 构建说明。
- `cargo build --release` 产出跨平台库；CI 3‑OS 通过。
