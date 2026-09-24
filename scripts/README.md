# kylinmask in-repo build script

The **single build entry point** shared by local + CI. The command an engineer runs locally is exactly what the CI runner runs
(ScriptContract §0 / §2; Engine §4.1).

Recommended path: `scripts/build.py` (the ONLY accepted filename — Engine §2 forbids the legacy aliases `local.py` / `build.sh` / `ci.sh`).

## Subcommands (ScriptContract §2; missing any one is non-compliant)

| Call | Purpose | Network |
|------|---------|:---:|
| `build build --platform <p> --version <v> [--lang …] [--strict]` | build; artifacts land in `build/<p>/<c>/` | No |
| `build test [--lang …] [--strict]` | per-language smoke + cross-language conformance | No |
| `build clean[:artifact\|:obj\|:cache\|:all]` | graded cleanup | No |
| `build package --platform <p> --version <v> [--allow-cross]` | collect + rename by asset name, land in `build/dist/` | No |
| `build publish …` | build + publish to KylinArtifacts (the only step that necessarily touches the network) | Yes |

## Parameters (ScriptContract §3)

| Parameter | Rule | Anchor |
|-----------|------|--------|
| `--lang` | language subset; full value set: ScriptContract §3.1; the value → asset-token mapping in this section is the sole authority (copy: `app-release-build-script-creator/references/lang-token-map.md`). `package` accepts only languages that ship a **binding asset** (`python dart node js-lite java go swift kotlin`) — `rust` / `cpp` are build languages whose deliverables ship inside the native tarball. `java` and `kotlin` are each a BUILD language with its **own Gradle module** (`wrappers/java`, `wrappers/kotlin`) | §3.1 |
| `--platform` | `any` or `<os>-<arch>`; `package` also accepts a comma-separated list (one CI matrix row); **must be explicitly pinned**; anything outside the set errors directly, no silent downgrade. `any` is a platform-independent label, not a build target: it produces no native tarball, and the link-time bindings (`go`, `swift`) reject it | §3.2 |
| `--config` | **top-level** parameter: it must precede the subcommand (`build.py --config <c> build …`), not follow it. Only `release` is implemented — the engine (`scripts/local.py`) pins `CONFIG="release"`, so any other value fails loudly instead of emitting release artifacts under a differently named directory | §3.3 |
| `--version` | CI passes an exact v-prefixed version, strictly consistent with the source tag; when omitted, read the repo package manifest (a `dev` fallback is an anti-pattern) | §3.3 |
| `--strict` | **required for CI**: missing toolchain = fatal; local best-effort (prints `skip [lang]`). `package` forwards it to `scripts/package_bindings.py` | §3.4 |
| `--allow-cross` | `build` / `package` / `publish` share the same semantics: open non-host-native targets within the Engine §3 matrix | §3.2 |

#### `--version` manifest resolution (ScriptContract §3.3)

With `--version` omitted the script probes the repo's **own** package manifests in this order and
takes the first compliant, `v`-normalized hit — `kylinartifacts.json`, `package.json`, `Cargo.toml`,
`pyproject.toml`, `pubspec.yaml`, `build.gradle(.kts)`, `pom.xml`, `*.csproj`. None available →
**hard failure** (never a silent `dev`).

#### `publish` environment (ScriptContract §2.5)

`publish` is the ONLY network step and the ONLY publish endpoint; it attaches `--release-type`
itself (`-rcN` ⇒ `non-official`) so callers never pass it (Engine §4.4). It publishes every
`build/dist/<product>-<version>-*` asset, deriving `--platform` from the filename. The
KylinArtifacts CLI is resolved from env `KYLINARTIFACTS_DIR`, else `$KYLIN_OPC_DIR/KylinArtifacts`
— it is **not** a package-manager install. Missing CLI or missing assets ⇒ **hard failure**
(an unfilled publish must never report green).

### `--strict` two-tier semantics (ScriptContract §3.4)

| Mode | When toolchain missing | Usage |
|------|------------------------|-------|
| default (local) | prints `skip [lang]`, continues with other languages | runs on any machine |
| `--strict` (CI) | **fatal error**, fails immediately | ensures CI is not "green but missing pieces" |

### `clean` gradient (OutputFolder §6.2)

| Form | Action | Clears `build/.cache` |
|------|--------|:---:|
| `clean` (default) | `rm -rf build/<p>/<c>` + `build/<p>/<triple>/<c>` (cross/wasm triple layer) | **No** |
| `clean:artifact` | clears only `bin` / `lib` / `pkg` / `stage` | **No** |
| `clean:obj` | clears `obj` / `gen` | **No** |
| `clean:cache` | `rm -rf build/.cache` | Yes (only this tier, and explicit) |
| `clean:all` | `rm -rf build` | Yes (full restart) |

> Red line: the default `clean` **must not** delete `build/.cache`, otherwise every clean triggers a full re-download of dependencies.
>
> `wasm32` is a build-time-only slug (Engine §3): it names no native asset, and `resolve_platform` therefore skips the `--allow-cross` gate for it. The plain `clean` and `clean:all` tiers already sweep `build/wasm32/` (and every `build/<p>/<triple>/<c>` cross layer), so an explicit `--platform wasm32` is never needed.

## Output layout (OutputFolder §0 / §2)

```
build/
├─ .cache/<tool>/                      # dependency cache: the only directory that should be cached by default
├─ 3rd/<platform>/<config>/            # third-party dependency materialization prefix
├─ host/<config>/{obj,bin}             # build-machine tools (used during cross-compilation)
├─ <platform>/<config>/{gen,obj,lib,bin,stage,test,pkg}
└─ dist/                               # delivery staging root: output of package, input of publish
```

## host → target matrix (Engine §3 · sole authority for *capability*)

The matrix below is the **capability envelope** — what each host *can* cross-compile.
The set actually built is a **policy subset** selected per environment (Engine §3.1):
github-ci / woodpecker-ci encode it in their workflow matrix; **local dev** narrows
scope via `configs/build.local.json` (see below). The script never bakes a selection in.

| Build host | Capable targets (Engine §3) |
|---|---|
| macOS | `darwin-arm64` `darwin-x64` `ios-arm64` `ios-sim-*` `android-arm64` `linux-x64` `linux-arm64` `ohos-arm64` `wasm32` |
| Windows | `windows-x64` `windows-arm64` `android-arm64` `linux-x64` `linux-arm64` `ohos-arm64` `wasm32` *(linux-* via WSL2)* |
| Linux | `linux-x64` `linux-arm64` `android-arm64` `ohos-arm64` `wasm32` |

> **Policy-disabled:** `linux-arm64` / `windows-arm64` are capable but disabled by org
> policy — they never appear in any environment policy (Engine §3.1) and must not be
> selected. `android-x64` is removed from the envelope entirely.

`wasm32` / `ios-sim-*` are **build-time** slugs only, and **never enter asset names** (Engine §3 "build-time vs publish-time").

### Local dev scope (`configs/build.local.json`)

Without an explicit `--platform`, `package` / `publish` default to the **host-native**
slug. During development you usually want a wider (or narrower) subset — e.g. a macOS dev
who also builds `android-arm64`, or a Windows dev who also builds `linux-x64` via WSL2.
Create `configs/build.local.json` (gitignored; copy
`configs/build.local.example.json`) and list the platforms for your host:

```json
{ "platforms": { "darwin": "darwin-x64 darwin-arm64 ios-arm64 android-arm64 wasm32", "windows": "windows-x64 ohos-arm64 linux-x64", "linux": "linux-x64" } }
```

`build.py` then uses that list whenever `--platform` is omitted — **`--allow-cross` is
implied** for the listed cross targets. Every slug is still validated against the
capability envelope, so a policy-disabled slug (`linux-arm64`) is rejected.

> **`wasm32` in the local list:** `wasm32` is part of the local macOS policy
> (Engine §3.1 · local), so listing it on `darwin` is correct. It is a build-time-only
> slug (no native tarball): the native `package` loop **skips** it (with a log line) and
> the js-lite deliverable (`js-lite-any`) is produced separately by
> `scripts/package_bindings.py --lang js-lite` on your macOS. So the `darwin` list may
> include `wasm32`; the wasm deliverable is built on demand by `package_bindings`.

## KylinMask specifics

KylinMask is a **binary SDK** (B.4b): commercial closed-source, NEVER published to a
language registry. Destinations are KylinArtifacts (internal) and `KylinMask-SDK`
(external). The source repo gets no release.

`scripts/build.py` is the **single, supported build entry point** for both local
development and CI (Engine §2: `scripts/build.py` is the only accepted filename;
`local.py` / `build.sh` / `ci.sh` are forbidden aliases and must never be used as
entry points). `build.py` drives the repo's internal shared engine
`scripts/local.py` — a private implementation module (not a public entry) — to perform
the per-language toolchain calls; `build.py` is a thin contract wrapper with zero
business logic of its own.

| Subcommand | Implemented by | Result |
|---|---|---|
| `build [--lang l,…]` | `build.py` → drives `local.py build --lang <l>` | core + wrappers for the host |
| `test [--lang l,…]` | `build.py` → drives `local.py test --lang <l>` | per-language smoke + conformance |
| `package --platform <p> --version <v> [--allow-cross] [--lang l,…]` | `build.py` → drives `local.py package` (+ `package_bindings.py` when `--lang` is explicit) | `build/dist/kylinmask-<version>-[<language>-]<platform>.<ext>` |
| `publish` | `build.py` (KylinArtifacts CLI `kyart.py`) | `--release-type` derived from `-rcN` |

Notes:

- `--lang` defaults to `all`, which means **native-only** for `package` — the
  language bindings are a per-host subset (a host can only build a wrapper whose
  toolchain it has), so CI passes them explicitly from its matrix. **In the private-network
  Woodpecker fleet both JVM wrappers (`java` and `kotlin`) are compiled on the macOS agent**
  — it is the only host with a Gradle launcher, and a JVM jar is platform-independent, so
  one host suffices. A JVM wrapper cannot be built on the Windows agent (a JDK but no
  `gradle` on PATH, and this repo ships no `gradlew`). The GitHub track has no macOS JVM
  step: it installs a JDK on one packaging runner and produces the `java` / `kotlin`
  bindings there with `package_bindings.py`. Either way each wrapper keeps its own Gradle
  module under `wrappers/`.
- **The JVM jars are transport for the compiler-free hub.** `build --lang java|kotlin`
  copies the compiled jar to `build/dist/<product>-<lang>.jar`; that name is deliberately
  *not* the asset contract, so neither `publish`'s `<product>-<version>-` glob nor the
  native-tarball scan picks it up. A builder host ships it over the bridge, and the hub
  assembles `java-any` / `kotlin-any` from it **without a JDK** (`package_bindings.py`
  prefers `wrappers/<lang>/build/libs/*.jar`, then that staged jar, and only then runs
  Gradle — so the hub never needs one).
- `ios-arm64` / `darwin-x64` / `darwin-arm64` are cross-built from a macOS host and
  require `--allow-cross` (plus `rustup target add …`).
- `publish` resolves the KylinArtifacts CLI from env `KYLINARTIFACTS_DIR`, else
  `$KYLIN_OPC_DIR/KylinArtifacts` (it is not a package-manager install), and derives
  `--platform` from the asset filename.

## CI wiring (Engine §4.1 / §6.1)

The workflow YAML only does thin orchestration: triggers, matrix→script-parameter mapping, secrets, publish glue.
Every build/test step is a single line `build <cmd>` and **must carry `--strict`**; the full YAML text
should yield **0 hits** when searching for `g++` / `npm run` / `cargo build` / `gradle` / `swift build`.

## Implementation status

`build.py`'s `run_step()` is **implemented**: it delegates every per-language
toolchain call to `scripts/local.py` (thin wrapper, zero business logic), which
writes into `build/<p>/<c>/{gen,obj,lib,bin,stage,test,pkg}`. To add a language,
register it in `local.py`'s `BUILD` / `TEST` tables — never inline a tool call in
YAML.

Note: `local.py` pins `CONFIG="release"` and builds the host it runs on, so
`build.py` accepts only `--config release` (fails loudly otherwise) and does not
forward `--platform` to the engine.

`build` / `test` / `clean` / `package` / `publish` themselves are fully implemented by the scaffold —
`package` keeps compound extensions intact (`.tar.gz` never collapses to `.gz`) and `publish` already
drives the KylinArtifacts CLI.
