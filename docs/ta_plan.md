# Stage E — E2E Test Plan (ta_plan.md)

**Owner**: QA & Release Manager · Skill: `ta-planner`

> 与 `plan.md` 的特性 slug 1:1 对齐；每个 E2E 用例 `Depends On` 对应 I 任务。
> 本 SDK 的"UI"即开发者接入面，故 E2E 以"真实语言 SDK 接入"为场景。

## 特性 ↔ I 任务 映射

| Feature slug | 能力 | Depends On (I 任务) | E2E 场景 |
|--------------|------|--------------------|----------|
| `mask-single` | 单条脱敏 | I-mask-single | 多语言 SDK 对同一样本输出一致 |
| `mask-batch` | 批量脱敏 | I-mask-batch | 数组入/出，结果有序且正确 |
| `mask-stream` | 流式脱敏 | I-mask-stream | 跨块切断的手机号仍被命中 |
| `config-custom` | 自定义规则 | I-config | JSON 自定义规则生效、内置可关 |
| `stats` | 命中统计 | I-stats | 各规则计数准确、总数正确 |
| `cross-lang` | 跨语言一致 | I-cross-lang | Rust/C++/Python/Node 同输入同输出 |

## E2E 用例（端到端视角）

1. **E2E-mask-single**：在 C++/Python/Node 各建 Engine，对
   `联系 13812345678 或 alice@a.com` 脱敏，断言均含 `138****5678` 与 `a****@a.com`。
2. **E2E-mask-batch**：批量 2 条手机号，断言输出数组 `[138****5678, 139****1111]`。
3. **E2E-mask-stream**：200×'A' + "138" 与 "12345678尾" 分两块喂入，断言结果含
   `138****5678` 且含 "尾"。
4. **E2E-config-custom**：仅自定义规则 `SECRET→######`，断言 `this is SECRET data`
   → `this is ###### data`。
5. **E2E-stats**：脱敏后 `stats().total >= 命中数`，phone 计数正确。
6. **E2E-cross-lang**：同输入四语言输出字节级相等。

## 执行与阻断

- J‑E2E 任务在对应 I 任务完成（真实实现就绪）后解锁执行。
- 任一 E2E 失败 → 回灌 bug‑fix 任务给 Full-Stack Software Engineer，修复后重跑。
- 全绿方可进入 Stage K 正式发布。
