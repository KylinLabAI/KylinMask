# Stage E — Test Automation Strategy (ta_solution.md)

**Owner**: QA & Release Manager · Skill: `ta-solution-architect`

## 1. 测试职责切分

- **Full-Stack Software Engineer**：单元 + 集成测试（`core/tests/integration.rs`，
  覆盖安全 API 与 C‑FFI），以及辅助性本地 E2E（`examples/bench.rs` 冒烟）。
- **QA & Release Manager**：仅负责真正端到端视角（Stage J），基于真实实现编写，
  验证多语言接入一致性与跨终端结果一致。

## 2. 质量门（CI 质量闸）

| 闸门 | 工具 | 失败即阻断 |
|------|------|-----------|
| 格式 | `cargo fmt --check` | ✅ |
| Lint | `cargo clippy -D warnings` | ✅ |
| 单元/集成/FFI | `cargo test --release` | ✅ |
| 跨语言冒烟 | C++/Python/Node 冒烟脚本 | ✅ |
| 跨平台产物 | 3‑OS 构建共享库 | ✅ |

## 3. 测试分层

1. **单元**：`MaskStrategy::apply`（各策略分支）、组合正则编译、配置解析。
2. **集成（Rust）**：默认规则对 phone/idcard/email/bankcard/ip 的掩码正确性。
3. **FFI**：`kylinmask_create/mask_text/mask_batch/stream/stats` + 释放配对。
4. **流式跨块**：敏感串被分片切断时仍被命中。
5. **跨语言一致性**：同一输入在 C++/Python/Node 输出与 Rust 一致。
6. **性能**：`examples/bench.rs` 吞吐基线（CI 可选跑，本地回归用）。

## 4. 门禁释放契约（Stage I → J）

Stage I 收尾须通过 `code-reviewer` 集成面审查（跨任务接口、共享模块、配置/安全路径），
`BLOCK` 结论阻断进入 QA。全部 I 任务完成 + 审查 PASS 方可触发 Stage J E2E 与 Stage K 发布。

## 5. 发布质量门（`ta_solution.md` 输出）

- `v*` tag 触发 `release.yml`：跨平台构建 → GitHub Release（含 `.so/.dylib/.dll/.a` + 头文件）→ 可选 Gitee 镜像。
- `cleanup.yml` 在正式发布后清理 `test-*` 预发布包。
