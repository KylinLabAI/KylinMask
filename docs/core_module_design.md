# Stage B — Core Module Design (core_module_design.md)

**Owner**: Engineering Architecture · Skill: `core-module-designer`

## 模块划分 (`core/src/`)

| 模块 | 职责 |
|------|------|
| `error.rs` | `MaskError` / `MaskErrorKind`，统一错误类型 |
| `config.rs` | JSON 配置模型 `EngineConfig` / `RuleConfig` / `MaskStrategyConfig` + 内置规则集 |
| `masker.rs` | `MaskStrategy::apply` — 单条匹配的掩码变换 |
| `rules.rs` | `CompiledRules` — 将全部规则编译为单一组合正则 + 策略表 |
| `buffer.rs` | 线程本地可复用缓冲（`with_scratch`），热路径零分配 |
| `engine.rs` | `Engine` — 唯一算力层；`mask_bytes/mask_text/mask_batch/stream/stats` |
| `stream.rs` | `StreamMasker` — 分块流式 + 过载窗口 carry |
| `ffi.rs` | C‑FFI 表面（14 个导出函数） |
| `lib.rs` | crate 根 + 安全 API 再导出 |

## 核心数据流

```
输入字节
  └─> 组合正则 captures_iter（SIMD 前缀预过滤，单次扫描）
        └─ 对每个匹配：定位命中的捕获组 -> 取对应 MaskStrategy
              └─ MaskStrategy::apply(匹配字节) -> 掩码字节
                    └─ 写入线程本地缓冲 -> 拼回 String
```

## 组合正则设计

- 每个启用规则编译为命名捕获组 `(?P<rN>pattern)`，`|` 连接成单一正则。
- 捕获组索引 `g` 与 `slot_strategies[g-1]` 一一对应。
- 命中时取 `caps.get(g).range() == 整体匹配 range` 的组，确定所用策略。
- 运行时仅一次 `captures_iter`，无逐规则重复扫描、无重复编译。

## MaskStrategy 能力矩阵

| 字段 | 作用 |
|------|------|
| `keep_first` / `keep_last` | 保留首尾位数 |
| `mask_char` | 占位符（默认 `*`） |
| `mask_len` | 掩码长度；`0` = 自动 = 长度 − 首尾保留 |
| `mask_digits_only` | 仅遮蔽 ASCII 数字串、保留分隔符（如 IP 的点） |
| `preserve_from` | 从该字节起原样保留（如邮箱 `@` 之后的域名） |

## 并发模型

- `Engine` 内部 `Arc<CompiledRules>`：规则只读共享，多线程安全。
- `HitStats` 使用 `AtomicU64` 数组：无锁累加命中计数。
- 掩码输出走线程本地缓冲：热路径无锁、无冗余分配。

## 流式（StreamMasker）

- `push(chunk)` 追加到 `pending`，处理除最后 `overlap=128` 字节外的部分并立刻吐出。
- 尾部 `overlap` 字节作为 carry 保留到下一 `push`，保证跨块敏感串被命中。
- `finish()` 处理剩余全部缓冲。

## C‑FFI 契约

14 个导出符号：`kylinmask_version`、`kylinmask_default_config`、`kylinmask_create` /
`_destroy`、`kylinmask_mask_text` / `_free_string`、`kylinmask_mask_batch` /
`_free_string_array`、`kylinmask_stream_create` / `_push` / `_finish` / `_destroy`、
`kylinmask_stats` / `_free_stats`。所有返回字符串/数组均为堆分配，须由对应
`kylinmask_free_*` 回收（由同一 cdylib 的分配器释放）。
