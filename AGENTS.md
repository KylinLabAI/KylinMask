# AGENTS.md — KylinMask SDK

Behavioral guidelines and repo instructions for AI agents working in this repo.


<!-- ════════════════════════════════════════════════════════════════════════
     PART 1 — STANDARD (generated & maintained by repo-instruction-files skill)
     Do not hand-edit. Regenerate via the skill instead.
     ════════════════════════════════════════════════════════════════════════ -->

## BLOCKING REQUIREMENT — READ THIS FIRST

Before doing any work, your FIRST action MUST be to read [README.md](README.md)
and [docs/references.md](docs/references.md). The engineering & production docs
are symlinked from the centralized `kylin_app` doc repo
(`kylin_app/draft/KylinMask/docs/{engineering,production}`); edit those
canonical files, not copies. Do not skip this step.


## Behavioral Guidelines

> Adapted from Karpathy's CLAUDE.md template (Think / Simplicity / Surgical / Goal-Driven).

### 1. Think Before Coding
- State assumptions explicitly; if uncertain, ask. Surface tradeoffs — don't pick silently.
- If a simpler approach exists, say so. Stop and name what's confusing when unclear.

### 2. Simplicity First
- Minimum code that solves the problem. No speculative features or abstractions.
- If 200 lines could be 50, rewrite it.

### 3. Surgical Changes
- Touch only what the request requires. Match existing Rust style.
- Remove only imports/code your change made unused.

### 4. Goal-Driven Execution
- Define verifiable success criteria; loop until tests are green.


## Editing Rules

- Match existing Rust style; surgical changes only.
- Update canonical docs in `kylin_app/draft/KylinMask/docs/` when behavior changes.
- Do not modify generated `wrappers/node/build/` artifacts by hand.


## Quality Bar

- `python3 scripts/build.py test` green (unit + integration + FFI + doctest).
- Per-SDK smoke tests green: `python3 test/integration/python/test_kylinmask.py`, `go test ./wrappers/go/kylinmask`, `node wrappers/node/test/kylinmask.test.js` (after `npm run build`).
- Cross-language conformance green: `python3 test/tools/conformance.py --lang python --lang node` (see `test/README.md`).
- `CARGO_TARGET_DIR=$PWD/build/<platform> cargo clippy` clean; `cargo fmt --check` passes.
- No compute leaks into a wrapper; FFI output byte-identical across languages.


## Test Automation Layout (MANDATORY)

All committed test cases, fixtures, and test helpers MUST live under the
top-level `test/` tree. Keep the peer suites `unit/`, `integration/`, `e2e/`,
`performance/`, `fixtures/`, and `tools/` under `test/`, with `test/README.md`
as the suite map and one runner entry per suite. A missing suite is valid only
with a written reason in `test/README.md`. Do NOT create or keep a second
top-level `tests/` tree beside `test/`, even when a language's native tooling
discovers cases there — route discovery through the repo's single build/test
entrypoint documented in PART 2. If PART 2 declares no entry yet, flag the gap
and do not invent a second `tests/` tree.
Passing `check_test_layout.py` is not sufficient proof when a top-level `tests/`
exists; the canonical tree and its suite map are the contract.

This rule supersedes any `native-convention exception` in the referenced
guideline for source repos; aligning the checker and guideline is a separate
follow-up.

Reference: `repo-skeleton-creator` Test Automation Layout;
`KylinLab.OPC.Engineering/guidelines/test-folder-compliance.md`.


## Runtime & Temp Files (MANDATORY)

All runtime-generated artifacts (debug logs, screenshots, Playwright profiles,
cloned working copies, build scratch) MUST go to the system temp folder, never
into the repo tree:

- macOS/Linux: `$TMPDIR` (fallback `/tmp`); Windows: `$TEMP`.
- Prefer a repo-scoped subdir, e.g. `$TMPDIR/KylinMask/<purpose>/`.
- Never `git add` these. (A prior incident left debug `.png` files committed under `scripts/` because this convention was absent.)


## Secrets In Config / Env Files (MANDATORY)

When the user supplies a config or env file containing secrets, never expose those
values in the chat session or as command-line arguments. Load them into the process
environment at runtime and use them silently; keep `.env` / credential files
gitignored and never commit them.

<!-- ────────────────────────────────────────────────────────────────────────
     END OF PART 1 — STANDARD
     ──────────────────────────────────────────────────────────────────────── -->

<!-- ════════════════════════════════════════════════════════════════════════
     PART 2 — REPO-SPECIFIC GUIDELINES
     Owned by the repo maintainer. Add repo-specific rules below this line.
     You may freely edit here; try to keep PART 1 untouched.
     ════════════════════════════════════════════════════════════════════════ -->

## Core Modules

The SDK is a single Rust core (`kylinmask` crate) + a flat set of language
wrappers. Module ownership (see `core_module_design.md` for contracts):

- `core/src/rules.rs` — rule model + combined-regex compilation (`CompiledRules`).
- `core/src/engine.rs` — `Engine` / `Masker`: single + batch masking.
- `core/src/stream.rs` — `StreamMasker`: chunked streaming with overlap window.
- `core/src/mask.rs` — `MaskStrategy` execution (keep_first/last, mask_char, …).
- `core/src/ffi.rs` — C-ABI surface (`libkylinmask`): `kylinmask_*` functions, error codes.
- `core/src/config.rs` — JSON `Config` load + hot-reload.
- `wrappers/<lang>/` — thin glue only; **no compute** in any wrapper.


## Skeleton Rules

- **One compute layer.** All masking logic lives in `core/`. Wrappers are glue.
- **Stable C-FFI.** The C ABI in `core/src/ffi.rs` is the contract; wrapper output must be byte-identical across languages for the same input — enforced by the centralized conformance suite in `test/` (`fixtures/cases.json` + `tools/`).
- **No network, no telemetry.** The core never calls out; no PII leaves the process.
- **No hardcoded secrets.** Config/keys are never embedded.
- **Tests are a gate.** Every acceptance criterion has a test. `python3 scripts/build.py test` (unit + integration + FFI + doctest) and per-SDK smoke tests must be green.
- **Docs are canonical in `kylin_app`.** `docs/engineering` and `docs/production` are symlinks — do not commit resolved copies.
- **Keep the brief's scope.** SDK only; no GUI, no productized compliance reporting in this repo.


## Distribution Policy (MANDATORY)

KylinMask 是商业闭源 SDK，分发目的地**只有两个**，且**不发布到任何语言注册中心**：

1. **KylinArtifacts**（产品名 `kylinmask`，原生 `libkylinmask` + `kylinmask.h`，按 `os-arch` 分平台）
   —— Kylin **内部**应用从这里拉。**发布入口（唯一）：`python3 scripts/build.py publish`**
   （`build.py` 是公开契约：build/test 委托给 `scripts/local.py`，打包走 `scripts/local.py package` /
   `scripts/package_bindings.py`，推送直接调 `kyart.py`，详见 `scripts/README.md`。预览用
   `publish --dry-run`——它是 **publish 子命令的选项**；私有的 `scripts/publish.py` 预览脚本已删除，
   release-type 的推导只允许存在一处，`local.py publish` 转发也已移除）。
2. **`KylinMask-SDK` 仓库 Releases**（GitHub `KylinLabAI/KylinMask-SDK`，Gitee `KylinLab/KylinMask-SDK` 为镜像）
   —— 面向**外部 / 授权方**的二进制资产。

CI 有两条轨，产物一致：**内网 Woodpecker 集群**（`.woodpecker/*.yaml`，7 个 workflow = 预发布 `ci-*` 3 个 +
正式发布 `release-*` 4 个；私网/内网侧的权威路径，制品经 LAN Samba 桥汇总）与 **GitHub Actions**
（`.github/workflows/release.yml`，GitHub 镜像侧）。两者都按平台构建 `kylinmask-<version>-<platform>.tar.gz`，
再分别发出**内部**（KylinArtifacts）与**外部**（`KylinMask-SDK` Release + Gitee 镜像）两个分支：GitHub 轨为
`publish-kylinartifacts` / `publish-sdk-repo` / `mirror-gitee` 三个 job，Woodpecker 轨由 `release-hub` 的
`publish-hub` 完成同样三步。
触发方式不同：GitHub 侧推 `v*` tag 即可；内网 Woodpecker **无 forge webhook**，只能**手动触发**并携带版本号
（push tag 不会自动构建）。
**源码仓不建 Release**（release 仓库只放资产与文档，不放源码）；本地发版与 CI 都走
`scripts/build.py publish`（推送经 `kyart.py`），因为矩阵已预先产出制品。

红线（违反即视为破坏发布契约）：

- **禁止**新增或建议任何注册中心发布步骤：`cargo publish`、`twine upload`、`npm publish`、`dart pub publish`、`mvn deploy`、Go proxy —— 一个都不能有。
- **禁止**在 README / `wrappers/*/README.md` / 文档中写注册中心安装命令（`pip install kylinmask`、`npm i @kylinlab/kylinmask`、`dependencies { kylinmask = "x" }` 等）。**所有消费方（含 Rust）一律消费 KylinArtifacts 二进制 + C-ABI**：经 KylinArtifacts 工具（`kyart pull` / `kyart add` + `kyart install`，清单 `kylinartifacts.json` 由 `kyart add` 写入）拉取核心切片与 thin wrapper，运行时 `dlopen` / FFI 链接，**禁止** `git` 源码依赖本仓库（KuXia 已按此迁移，作为样板）。
- 各语言 wrapper **只发二进制**（wheel / tarball / jar / 嵌原生库的包 / XCFramework / `.so` per ABI）。Rust 例外同形：thin FFI crate 源码资产 `rust-any`，核心二进制从 app-owned bundle（`native/` 或 `<version>/lib/<platform>/`）经 KylinArtifacts 解析（禁止 git 源码依赖）；Go 为 cgo 源码 `go-any`，同为注册中心强制的例外而非常态。
- 二进制**永不进 git**，只作为 Release Assets；release 仓库只放资产与文档，不放源码。
- 版本号唯一真源：`Cargo.toml` 的 `[workspace.package] version`；**源仓库**的 release tag 就是版本号本身——裸 `v<ver>`（注释 tag，无产品前缀，须用 `git tag -a v<ver>` 创建并推送）；`kylinmask-v<ver>` 是 **KylinArtifacts 商店 tag**（由 `kyart publish` 自动创建），不得作为源仓库 tag 新建；各 wrapper 版本号与之对齐。


## Common Commands

```bash
python3 scripts/build.py build  # core + libkylinmask (.so/.dylib/.dll/.a/.rlib)
python3 scripts/build.py test   # unit + integration + FFI + doctest
CARGO_TARGET_DIR=$PWD/build/<platform> cargo run --release --example bench
# Per-SDK smoke (see each wrappers/<lang>/README.md)
python3 test/integration/python/test_kylinmask.py
go test ./wrappers/go/kylinmask
node wrappers/node/test/kylinmask.test.js   # after npm run build
# Cross-language conformance (byte-identical golden fixtures)
python3 test/tools/conformance.py --lang python --lang node
# Build a target, then archive its stage/ into build/dist/kylinmask-<ver>-<os-arch>.tar.gz
# (`package` only collects — build must run first, ScriptContract §2.4)
python3 scripts/build.py build --platform <os-arch> --lang rust,cpp,python --allow-cross --strict
python3 scripts/build.py package --platform <os-arch> --allow-cross --strict   # thin contract over local.py package (→ package.py)
# Publish native artifacts to KylinArtifacts (see "Distribution Policy").
# The release body of the KylinArtifacts release IS the annotated tag message of the
# version (overridable with --notes-file <path>) — attached by publish itself.
python3 scripts/build.py publish                        # thin contract over local.py / kyart.py
# preview without uploading (build + pack, print the derived publish command):
python3 scripts/build.py publish --dry-run
```

> **One artifact root.** Every output of `build` / `test` / `package` lands in
> `build/` (OutputFolder §0). A repo-root `target/` is a forbidden second artifact
> root, so any direct `cargo` invocation must redirect it as well, e.g.
> `CARGO_TARGET_DIR=$PWD/build/<platform> cargo clippy`.
>
> Three kinds of output legitimately sit outside `build/` — all gitignored and
> all cleared by `clean`. (1) in-package artifacts shipped inside an npm
> tarball: `wrappers/node/build/` (node-gyp), `wrappers/node/dist/` (tsc),
> `wrappers/node/lib/` + `wrappers/node/include/` (the per-platform core libs
> bundled at pack time), `wrappers/js-lite/lib/wasm/` (wasm-bindgen glue).
> (2) toolchain metadata its own tool insists on: `wrappers/java/{build,.gradle}`,
> `wrappers/kotlin/{build,.gradle,.kotlin,bin}`,
> `wrappers/swift/.build`, `wrappers/dart/{.dart_tool,pubspec.lock}`.
> (3) the app-owned `native/` copy staged into a source-only sample by
> `scripts/e2e.py` (`samples/*/native/`, plus the E2E-03 parked
> `native.e2e-hidden/`): a `dart run` sample has no compiled binary to co-locate
> the core with, and its wrapper resolves that directory only.


## Build script dev subcommand (`sdk` form)

KylinMask is a multi-language binding/SDK repo, so `dev` (ScriptContract §2.6)
builds the Rust core (debug) and ends at the staged-artifact banner. There is no app
or service to launch, so `DEV_PLAN.launch` is `None` by declaration. `dev --dry-run`
prints the plan with zero side effects. Routine verification also runs through
`python3 scripts/build.py test`.

## Unified Build

- Single entrypoint: `python3 scripts/build.py build` — run it from the repo root; do
  not hand-run the language toolchain per sub-project.

- CI parity: use the same script entrypoint CI calls in `.github/workflows/ci.yml` (and
  `release.yml` for release-shaped builds). CI adds its own selectors/flags (`--lang`,
  `--platform`, `--version`, `--strict`) — the shared part is the script and the build
  steps inside it, so changing those means changing both.

- Release-shaped build: `python3 scripts/build.py build` followed by
  `python3 scripts/build.py package`, as `release.yml` invokes them.

- Output lands in `build/` (the single artifact root, gitignored). Never `git add`
  build artifacts.

## SDK / Tool Detection & Install

- Required: the toolchains of the languages declared in `LANGS` (`scripts/build.py`): `rust`,
  `cpp`, `python`, `go`, `swift`, `dart`, `node`, `js-lite`, `java`, `kotlin`. A bare
  `build` builds all of them — narrow it with `--lang <language>`.

  External CLIs must resolve on `$PATH` (Windows `%PATH%`) at runtime, never via a
  hardcoded absolute path.

- Detect before build: `scripts/build.py` probes the toolchain of every language it is
  about to build and reports what is missing; without `--strict` it skips the affected
  language, so treat a `skip [lang]` line as a failure. There is no `doctor` subcommand.

- Install: language toolchains via the platform package manager / version manager;
  anything installed by hand goes to `~/dev-tools/<tool>-<version>` (one canonical
  version per tool — see the `dev-tools-policy` skill).
