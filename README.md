# KylinMask — 高性能跨端文本脱敏 SDK 引擎

> KylinMask‑SDK · 隶属于 KylinLab · 一款高性能原生文本脱敏内核组件

KylinMask 是一套**超高性能、低资源消耗、支持海量数据吞吐**的通用文本脱敏引擎，用于手机号、身份证、邮箱、银行卡、IP、姓名、地址等敏感字段的高速遮蔽处理。核心采用 **Rust** 开发，通过 SIMD 字节扫描、预编译规则池、缓冲区复用、分块流式解析等手段，在极低资源占用下承接超大体积文本任务。

- **单一算力层**：所有脱敏逻辑、性能优化、规则管理全部下沉至 Rust 内核。
- **统一 C‑FFI**：对外导出标准 C 接口（`libkylinmask`），全语言、全终端调用结果 100% 一致。
- **多语言轻量 SDK**：Rust / C++ / Go / Java / Python / Node‑TS 官方封装，薄胶水层、零算力开销。
- **三种处理模式**：单条文本、批量数组、流式分片（TB 级、不占满内存）。
- **JSON 可配置**：内置通用规则，支持自定义正则、自定义掩码、配置热更新。

---

## 架构

```
┌───────────────────────────────────────────────────────────┐
│ 多端业务接入层 (服务端 / 桌面端 / 移动端 Android·iOS)        │
├───────────────────────────────────────────────────────────┤
│ 多语言轻量 SDK 层  Rust · C++ · Go · Java · Python · Node   │  (纯胶水, 零算力)
├───────────────────────────────────────────────────────────┤
│ FFI 标准适配层  kylinmask.h (C ABI: 入参/出参/错误码/批量)    │
├───────────────────────────────────────────────────────────┤
│ 核心引擎层 (Rust)  SIMD扫描 · 预编译池 · 内存池 · 流式分片   │  (唯一算力层)
└──────────────────────────────────────────────────────────┘
```

**核心优化**
- **SIMD 字节级扫描**：组合正则的预过滤阶段由正则引擎的 SIMD 前缀加速器完成，远胜逐字符遍历。
- **预编译规则池**：启动时一次性编译全部规则为单一组合正则，运行时零编译开销。
- **内存池 + 零拷贝**：线程本地可复用缓冲区，避免频繁堆分配与冗余拷贝。
- **流式分片处理**：超大文本分块处理，过载窗口保留尾片以跨块命中敏感串，支持 TB 级数据。
- **无锁并发模型**：`Arc<CompiledRules>` 只读共享 + 线程本地缓冲，热路径零锁。

---

## 环境准备 (Prerequisites)

- **Rust** ≥ 1.74（`cargo` / `rustc`）— 核心以 Rust 编写，需本地工具链构建 `libkylinmask`。
- 多语言 SDK 按需：Python 3.10+ / Node.js 20+ / Go 1.22+ / JDK 17+ / C++17 编译器。
- 首次克隆后如需阅读工程文档，先按 `docs/references.md` 克隆中心文档仓 `kylin_app`。

## 仓库结构 (Project Structure)

| 路径 | 作用 |
|------|------|
| `core/` | Rust 脱敏内核 crate `kylinmask`：规则编译、引擎、流式、FFI、配置 |
| `wrappers/` | 多语言薄封装：`cpp/` `python/` `node/` `go/` `java/` `swift/` `kotlin/` `dart/` `js-lite/`（纯胶水，零算力） |
| `test/` | 集中式跨语言一致性测试：`fixtures/cases.json` 金标准 + `runners/` 各语言 runner |
| `examples/` | 最小可运行示例：`core_only_rust/`（Rust path 依赖）、`cpp_with_core/`（链接 `dist/packages/` 预编译库） |
| `configs/` | 默认规则配置 `default.json` 与示例 |
| `dist/` | 分发根目录：`scripts/package.sh` 将库与头文件暂存至 `dist/packages/{lib,include}`（不提交） |
| `scripts/` | 工程/打包脚本（`package.sh` / `package.ps1`） |
| `docs/` | `references.md` 指针 + `engineering` / `production` 符号链接（指向中心仓 `kylin_app`） |
| `.github/workflows/` | `ci.yml` / `release.yml` / `cleanup.yml`（GitHub Actions CI/CD） |

## 快速开始 (Rust)

```toml
[dependencies]
kylinmask = "1.1"
```

```rust
use kylinmask::Engine;

let eng = Engine::default();
let out = eng.mask_text("联系 13812345678 或 alice@a.com");
assert!(out.contains("138****5678"));
assert!(out.contains("a****@a.com"));
```

## 多语言 SDK

| 语言 | 目录 | 状态 | 接入方式 |
|------|------|------|----------|
| Rust | `core/` (crate `kylinmask`) | ✅ 已验证 | 原生零开销 API |
| C++ | `wrappers/cpp/` | ✅ 已验证 | 头文件 + 链接 `libkylinmask` |
| Python | `wrappers/python/` | ✅ 已验证 | `ctypes` 加载动态库 |
| Node‑TS | `wrappers/node/` | ✅ 已验证 | NAPI 原生插件 (`npm run build`) |
| Go | `wrappers/go/` | 📦 源码就绪 | `cgo` 链接 `libkylinmask` |
| Java | `wrappers/java/` | 📦 源码就绪 | JNA 加载 `libkylinmask` |
| Swift | `wrappers/swift/` | ✅ 已验证 | SPM 包，C-FFI (`CKylinMask`) |
| Kotlin | `wrappers/kotlin/` | ✅ 已验证 | Kotlin facade + JNA（Java SDK 复用） |
| Dart | `wrappers/dart/` | ✅ 已验证 | `dart:ffi` 加载 `libkylinmask`，无原生库时纯 Dart fallback |
| JS‑lite | `wrappers/js-lite/` | ✅ 已验证 | 纯 JS ESM 回退引擎（浏览器 / Electron / 小程序，零依赖） |

> ✅ 已验证 = 本仓库 CI 与本地冒烟测试通过；📦 源码就绪 = 源码完整、提供构建说明（运行需对应工具链）。

各语言示例见对应目录的 `README.md` / `test_*.{py,go,java,js}`；跨语言字节级一致的
金标准用例与 runner 见 `test/README.md`；最小集成示例见 `examples/`。

---

## 内置脱敏规则

| 规则 | 默认 | 示例输入 → 输出 |
|------|------|----------------|
| 手机号 phone | ✅ | `13812345678` → `138****5678` |
| 身份证 idcard | ✅ | `11010519900307123X` → `110105********123X` |
| 邮箱 email | ✅ | `alice@a.com` → `a****@a.com` |
| 银行卡 bankcard | ✅ | `6217001234567890123` → `**************0123` |
| IP ip | ✅ | `192.168.1.100` → `***.***.*.***` |
| 姓名 name | 可选 | 需在配置中启用 |
| 住址 address | 可选 | 需在配置中启用 |

---

## 配置 (JSON)

默认配置（`configs/default.json`）启用全部内置规则：

```json
{ "include_builtin": true, "rules": [] }
```

自定义规则示例（关闭内置、只屏蔽关键词）：

```json
{
  "include_builtin": false,
  "rules": [
    { "name": "word", "pattern": "SECRET",
      "strategy": { "keep_first": 0, "keep_last": 0, "mask_char": "#", "mask_len": 6 } }
  ]
}
```

`strategy` 字段：`keep_first` / `keep_last`（保留首尾位数）、`mask_char`（占位符）、
`mask_len`（`0`=自动按长度计算）、`mask_digits_only`（仅遮蔽数字串、保留分隔符）、
`preserve_from`（从某字符起原样保留，如邮箱 `@` 之后的域名）。

---

## 构建

```bash
# 核心 + C 动态库 (.so/.dylib/.dll) + 静态库 (.a)
cargo build --release
# 测试 (Rust 单元/集成 + FFI + doctest)
cargo test --release
# 压测
cargo run --release --example bench
```

产物位于 `target/release/`：`libkylinmask.{so,dylib,dll}`、`libkylinmask.a`、`kylinmask.rlib`。

---

## 贡献 (Contributing)

1. 从 `master` 切出功能分支；Gitee 为日常开发 `origin`，`git push origin master` 自动镜像到 GitHub（GitHub Actions 跑 CI）。
2. 改动须附带测试：`cargo test --release` 与对应语言冒烟测试全绿方可提交。
3. 架构 / 接口变更先读 `docs/references.md` 中的 `solution.md` / `core_module_design.md`，不要凭空改 C‑FFI 契约。
4. 提交信息说明"为什么"，保持 surgical change；PR 合入后由 `task-implementer` 打 `pr-reviewed` 标签。

## 许可

[Commercial License](./LICENSE) © 2026 KylinLab
