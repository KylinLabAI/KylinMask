# kylinmask in-repo build script

The **single build entry point** shared by local + CI. The command an engineer runs locally is exactly what the CI runner runs
(ScriptContract §0 / §2; Engine §4.1).

Recommended path: `scripts/build.py` (the ONLY accepted filename — Engine §2 forbids the legacy aliases `local.py` / `build.sh` / `ci.sh`).

## Subcommands (ScriptContract §2; missing any of the six required is non-compliant — only `deps` is optional)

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
| `--lang` | language subset; full value set: ScriptContract §3.1; the value → asset-token mapping in this section is the sole authority (copy: `app-release-build-script-creator/references/lang-token-map.md`). `package` accepts only languages that ship a **binding asset** (`python rust dart node js-lite java kotlin go swift arkts`); `cpp` is a build language whose deliverable ships inside the native tarball (never published as a `-c++-any` asset). `java` and `kotlin` are each a BUILD language with its **own Gradle module** (`wrappers/java`, `wrappers/kotlin`) | §3.1 |
| `--platform` | `any` or `<os>-<arch>`; `build` / `package` also accept a comma-separated list (one CI matrix row); **must be explicitly pinned**; anything outside the set errors directly, no silent downgrade. `any` is a platform-independent label, not a build target: it produces no native tarball, `build` rejects it, and `package` accepts it as **bindings only** — no platform is passed down, so the packagers auto-discover every native tarball already in `build/dist/` (the link-time bindings `go` / `swift` keep exactly that embedded coverage). A **CI slice** slug (`ios-sim-x64` / `ios-sim-arm64` / `android-x64`) is a real target packaged only through `--slices`, into `build/dist/slices/`; it never enters an asset name and is always refused without `--allow-cross`. `wasm32` is build-time-only (no native asset). An org-policy-disabled slug (`linux-arm64` / `windows-arm64`) is refused at argument time when asked for explicitly — except when that slug IS the host's own native one, which is always legal | §3.2 |
| `--slices` | `package` only, CI slice targets only: emit `kylinmask-<version>-<slug>.slices.tar.gz` (+ `.sha256`) into `build/dist/slices/`, never `build/dist/`. Any other slug — including a device target such as `android-arm64` — fails before packaging (Shape contract §4) | §2.4 |
| `--config` | **top-level** parameter: it must precede the subcommand (`build.py --config <c> build …`), not follow it. Only `release` is implemented — the engine (`scripts/local.py`) pins `CONFIG="release"`, so any other value fails loudly instead of emitting release artifacts under a differently named directory | §3.3 |
| `--version` | CI passes an exact v-prefixed version, strictly consistent with the source tag; when omitted, read the repo package manifest (a `dev` fallback is an anti-pattern) | §3.3 |
| `--strict` | **required for CI**: missing toolchain = fatal; local best-effort (prints `skip [lang]`). `package` forwards it to `scripts/package_bindings.py` | §3.4 |
| `--allow-cross` | `build` / `package` / `publish` share the same semantics: open non-host-native targets within the Engine §3 matrix | §3.2 |

#### `--version` manifest resolution (ScriptContract §3.3)

With `--version` omitted the script probes, in order and taking the first compliant,
`v`-normalized hit:

1. the repo's **own package manifests** — `kylinartifacts.json`, `package.json`, `Cargo.toml`,
   `pyproject.toml`, `pubspec.yaml`, `build.gradle(.kts)`, `pom.xml`, `*.csproj` (this repo:
   `Cargo.toml` → `0.1.0`);
2. the repo's **plain version files** — `VERSION`, `version.txt`, `kylinmask.version`,
   `kylinmask_*.version`;
3. the repo's **own newest bare `v*` source tag** (`git tag --list 'v*'
   --sort=-v:refname`) — a last resort for a language that ships no version manifest at all
   (a Go CLI has no version field). The source tag IS the version: bare `v<ver>`, annotated,
   with no product prefix (`build.py publish` refuses a product-prefixed source tag). The
   `<product>-v<version>` tag belongs to the KylinArtifacts store only, where `kyart publish`
   creates it automatically.

None available → **hard failure** (never a silent `dev`).

#### Lock files (reproducible installs)

`Cargo.lock`, both committed `package-lock.json` files and the two
`wrappers/{java,kotlin}/gradle.lockfile` files are **never gitignored**: the install path is
always the locked form (`cargo build --locked`, `npm ci`, Gradle `LockMode.STRICT`), so every
build resolves an identical dependency set. The single sanctioned exception is
`wrappers/dart/pubspec.lock` — `dart pub get` does write it into the tree, so it is ignored
deliberately by `wrappers/dart/.gitignore` (repo `AGENTS.md` → "toolchain metadata"; `clean`
removes it). The Dart lock is resolved through the `pub.flutter-io.cn` mirror, so a host
that runs `dart pub get` must export the same `PUB_HOSTED_URL` the lock was written with.

#### `publish` environment (ScriptContract §2.5)

`publish` is the ONLY network step and the ONLY publish endpoint; it attaches `--release-type`
itself (`-rcN` ⇒ `non-official`) so callers never pass it (Engine §4.4). It publishes every
`build/dist/<product>-<version>-*` asset, deriving `--platform` from the filename. The
KylinArtifacts CLI is resolved from env `KYLINARTIFACTS_DIR`, else `$KYLIN_OPC_DIR/KylinArtifacts`
— it is **not** a package-manager install. Missing CLI or missing assets ⇒ **hard failure**
(an unfilled publish must never report green).

`build.py publish` is the **single** publish entry point (ScriptContract §6.4: the
release-type derivation exists in exactly one place). The retired private previewer
`scripts/publish.py` and the `local.py publish` forwarder were removed for that reason;
their only unique capability is now an option **of this subcommand**:

```bash
python3 scripts/build.py publish --version v0.1.0-rc2 --strict            # real publish
python3 scripts/build.py publish --version v0.1.0-rc2 --strict --dry-run  # preview only: exit 0, no build/pack/upload
```

`--dry-run` is a pure preview: `publish` prints the would-be build + package + publish
flow and exits 0 before any store interaction — it executes nothing (no build, no
packaging, no upload, no network). The real run derives the per-asset
`kyart publish` command itself (`--release-type` attached); the release-note text is
elided from the log (see below).

**The store release body comes from the annotated tag message.** Each `kyart publish` call
carries `--notes <the annotated tag message of <version>>`, which is the note
`app-release-note-creator` authored (Stage ③) — the same text the reference release workflow
feeds to a release-creation step (`--notes "$(git tag -l --format='%(contents)' "$TAG")"`).
Attaching it here keeps **one** authoring path (nothing to drift) and fixes a real defect: with
no `--notes`, `kyart` sets `"<product> <version> for <platform>"` — the *first* published
asset's platform — when it has to create the release, and then never refreshes the body, so a
15-asset release page advertised `for android-arm64` and showed no changelog.

A lightweight tag (no message of its own) is rejected rather than smuggling the commit message
in. When nothing resolves, `publish` logs a loud `WARNING` and **continues** — the note is the
release *description*, and it must not be able to block the artifacts themselves. `--notes-file
<path>` overrides the derived source; it is an explicit operator input, so a wrong path or an
empty file hard-fails (same loud semantics as the rest of `publish`) **before** anything is
uploaded. The note is summarized — never dumped — in the log.

**Recorded decision — the `c++` token has no store slot.** The store's slot grammar is
`any` or `[a-z0-9]+(-[a-z0-9]+)*`, which cannot express `c++` (the `+`). The header-only C++
wrapper therefore ships **inside the native core tarballs** (`include/kylinmask.hpp`) and is
never published as a `-c++-any` asset; `publish` says so loudly at run time, and no synonym
slot (`cpp-any`) is ever invented. (`arkts` is likewise absent from `LANGS`: this repo ships no
ArkTS wrapper — ArkTS is not TS and needs its own NAPI core — so it is an explicit
out-of-scope decision, not a silent omission.)


### Lightweight switches (keep the single entry cheap enough to run daily)

The entry point stays single — heavy steps are switched off by flags, never bypassed
by hand-running the toolchain:

| Switch | Effect | Controls |
|--------|--------|----------|
| `--dry-run` | print every command, execute nothing (zero side effects: no install/write/delete/network) | `run()` / `rmtree()` / `copy2()` / `ensure_layout()` / packaging staging |

The per-language steps here have no separately addressable install/SDK/package phase
in this script, so only the universally applicable switch is generated (skill plan B5:
switches per B3 resolution; per-language switches can be added as those phases land).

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
> `wasm32` is a build-time-only slug (Engine §3): it names no native asset, and `resolve_platform` therefore skips the `--allow-cross` gate for it. The plain `clean` and `clean:all` tiers already sweep `build/wasm32/` (and every `build/<p>/<triple>/<c>` cross layer), so an explicit `--platform wasm32` is never needed. CI slice slugs are the opposite case: they are real outputs and therefore always require `--allow-cross`.

## Output layout (OutputFolder §0 / §2)

```
build/
├─ .cache/<tool>/                      # dependency cache: the only directory that should be cached by default
├─ 3rd/<platform>/<config>/            # third-party dependency materialization prefix
├─ host/<config>/{obj,bin}             # build-machine tools (used during cross-compilation)
├─ <platform>/<config>/{gen,obj,lib,bin,stage,test,pkg}
└─ dist/                               # delivery staging root: output of package, input of publish
   └─ slices/                          # CI slice packages: inputs to aggregation, NEVER published
```

## host → target matrix (Engine §3 · sole authority for *capability*)

The matrix below is the **capability envelope** — what each host *can* cross-compile.
The set actually built is a **policy subset** selected per environment (Engine §3.1):
github-ci / woodpecker-ci encode it in their workflow matrix; **local dev** narrows
scope via `configs/build.local.json` (see below). The script never bakes a selection in.

| Build host | Capable targets (Engine §3) |
|---|---|
| macOS | `darwin-arm64` `darwin-x64` `ios-arm64` `ios-sim-*` `android-arm64` `android-x64` `linux-x64` `linux-arm64` `ohos-arm64` `wasm32` |
| Windows | `windows-x64` `windows-arm64` `android-arm64` `android-x64` `linux-x64` `linux-arm64` `ohos-arm64` `wasm32` *(linux-* via WSL2)* |
| Linux | `linux-x64` `linux-arm64` `android-arm64` `android-x64` `ohos-arm64` `wasm32` |

> **Policy-disabled:** `linux-arm64` / `windows-arm64` are capable but disabled by org
> policy — they never appear in any environment policy (Engine §3.1) and must not be
> selected. They are listed in this capability table, but `scripts/build.py` carries them
> in `POLICY_DISABLED` and refuses them at **argument** time (a one-line error, not a
> mid-build failure) — unless the slug is the host's own native target, which is legal by
> definition (so an arm64 Linux box may still build `linux-arm64`).
> `android-x64` IS in the envelope: it is the x86_64 Android emulator **CI slice**
> (Engine §3.2 / D-ABI-007), packaged only via `--slices` and folded into the single
> published `android-arm64` AAR as `jni/x86_64/`. It is never a publish-time target.

`wasm32` is **build-time-only** and never enters asset names. `ios-sim-*` / `android-x64`
are **CI slice** slugs: real build outputs packaged by `package --slices` into
`build/dist/slices/`, also never entering an asset name (Engine §3.2).

### Local dev scope (`configs/build.local.json`)

Without an explicit `--platform`, `build` / `package` / `publish` default to the
**host-native** slug. During development you usually want a wider (or narrower) subset —
e.g. a macOS dev who also builds `android-arm64`, or a Windows dev who also builds
`linux-x64` via WSL2. Create `configs/build.local.json` (gitignored; copy
`configs/build.local.example.json`) and list the platforms for your host:

```json
{ "platforms": { "darwin": "darwin-x64 darwin-arm64 ios-arm64 android-arm64 wasm32", "windows": "windows-x64 ohos-arm64 linux-x64", "linux": "linux-x64" } }
```

`build.py` then uses that list whenever `--platform` is omitted — **`--allow-cross` is
implied** for the listed cross targets (and is forwarded to the engine by both `build` and
`package`, because `resolve_platform()` is the only gate). Every slug is still validated at
argument time against the capability envelope (`HOST_MATRIX`) **and** the org policy
(`POLICY_DISABLED`), so a policy-disabled slug (`linux-arm64` / `windows-arm64`) is
rejected before any toolchain is touched (unless it is the host's own native target).
`build` accepts the same list (an explicit comma-separated `--platform` too) and produces
**every** listed platform, so `build` + `package` always agree — a platform that produces
no build output (a cross target with no producible language) is skipped by both with a log
line, and `package` collects exactly what `build` produced.

> **`wasm32` in the local list:** `wasm32` is part of the local macOS policy
> (Engine §3.1 · local), so listing it on `darwin` is correct. It is a build-time-only
> slug (no native tarball): both `build` and `package` **skip** it (with a log line) and
> the js-lite deliverable (`wasm-any` — the `--lang js-lite` → `wasm` asset token)
> is produced separately by
> `scripts/package_bindings.py --lang js-lite` on your macOS. Asking for it **explicitly**
> (`build --platform wasm32` / `package --platform wasm32`) is a loud error instead — it
> names no native target. So the `darwin` list may include `wasm32`; the wasm deliverable
> is built on demand by `package_bindings`.

> **Cross targets build only `rust,cpp,python`.** Every other wrapper compiles against the
> build host's own toolchain, so `build --platform <cross>` drops them with a log line
> naming them. If the requested `--lang` set contains **nothing** producible for that
> cross target, the run fails instead of succeeding with zero work. Run
> `build --lang node,java,kotlin,…` without `--platform` on the host that owns that
> toolchain — that is what the CI builders do.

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
| `build [--lang l,…] [--platform p[,p…]] [--allow-cross]` | `build.py` → drives `local.py build --lang <l> --platform <p>` | core + wrappers for the selected platform(s) |
| `test [--lang l,…]` | `build.py` → drives `local.py test --lang <l>` | per-language smoke + conformance (host artifacts) |
| `package --platform <p> --version <v> [--allow-cross] [--lang l,…]` | `build.py` → drives `local.py package` (+ `package_bindings.py` when `--lang` is explicit) | `build/dist/kylinmask-<version>-[<language>-]<platform>.<ext>` |
| `publish` | `build.py` (KylinArtifacts CLI `kyart.py`) | `--release-type` derived from `-rcN` |

Notes:

- **`build` compiles, `package` only collects (ScriptContract §2.4).** `build --platform <p>`
  forwards the validated slug and `--allow-cross` to the engine, which cross-compiles the
  native core (plus the source-only `cpp` / `python` wrappers) into
  `build/<p>/<release>/{...}`. The native archive step of `package` then only tars that
  prefix into `build/dist/kylinmask-<version>-<platform>.tar.gz` and fails loudly when the
  platform's `build` output is missing — that step never recompiles. The one exception is a
  CROSS platform reached via the local dev policy (no explicit `--platform`): if its `build`
  produced nothing it is skipped with a log, mirroring `build`, so a policy run of
  host-bound-only languages cannot end in a spurious failure. The host-native platform and
  an explicit `--platform` are never skipped. (The separate binding
  step of `package`, reached only with an explicit `--lang`, *does* compile when the
  delivery form needs it: `--lang js-lite` builds the wasm, `--lang swift` runs
  `xcodebuild`/`lipo`, and `--lang node|java|kotlin` falls back to npm/Gradle when no
  pre-built transport input was staged.) For a cross target only `rust,cpp,python,arkts`
  can be produced, so any other requested language is dropped with a log line (it is
  host-bound); build it on its own host with `--lang node,java,kotlin,…` and no
  `--platform`, as the CI builders do. `arkts` is cross-producible because its only
  binary is the NAPI bridge, which the OHOS SDK's clang compiles for aarch64-ohos
  regardless of the build host (its `.ets` facade is source).
- `--lang` defaults to `all`, which means **native-only** for `package` — the
  language bindings are a per-host subset (a host can only build a wrapper whose
  toolchain it has), so CI passes them explicitly from its matrix. **In the private-network
  Woodpecker fleet both JVM wrappers (`java` and `kotlin`) are compiled on the macOS agent**
  — it is the only host with a Gradle launcher, and a JVM jar is platform-independent, so
  one host suffices. A JVM wrapper cannot be built on the Windows agent (a JDK but no
  `gradle` on PATH, and this repo ships no `gradlew`). The GitHub track builds both jars on
  its macOS `build-libs` row and ships them to the Linux packaging runner in the same
  artifact bundle. Either way each wrapper keeps its own Gradle module under `wrappers/`.
- **The Node tree and the JVM jars are transport for the compiler-free hub.**
  `build --lang node` stages `build/dist/<product>-node/`, and `build --lang java|kotlin`
  copies the compiled jar to `build/dist/<product>-<lang>.jar`; neither name is the asset
  contract, so `publish`'s `<product>-<version>-` glob and the native-tarball scan both
  ignore them. A builder host ships them over the bridge, and the hub assembles `ts-any` /
  `java-any` / `kotlin-any` **without npm or a JDK** (`package_bindings.py` prefers the
  pre-built tree / `wrappers/<lang>/build/libs/*.jar`, then the staged transport input, and
  only then compiles — so the hub never needs one). A caller must delete these transport
  inputs from `build/dist/` before publishing.
- `ios-arm64` / `android-arm64` are cross-built from a macOS host and require
  `--allow-cross` (plus `rustup target add …`); of the two Darwin slugs, whichever is not
  the host's own (`darwin-x64` on an Intel Mac, `darwin-arm64` on Apple Silicon) is the
  cross one and needs `--allow-cross` too. iOS also builds the `ios-sim-arm64` /
  `ios-sim-x64` CI slices; `package --platform <slice> --slices` emits their packages into
  `build/dist/slices/` (never `build/dist/`), and `package --platform ios-arm64`
  then wraps device + simulator static archives in `KylinMask.xcframework`.
- `android-x64` is the x86_64 emulator CI slice (`rustup target add x86_64-linux-android`),
  built on the same macOS host as `android-arm64`. Its slice package is folded into the
  published AAR at aggregation (`jni/x86_64/` alongside `jni/arm64-v8a/`); it has no
  asset name of its own.
- `ohos-arm64` + `--lang arkts` builds the ArkTS NAPI bridge (`libkylinmask_napi.so`,
  staged under the platform's own `pkg/arkts/arm64-v8a/` — deliberately NOT in `stage/`,
  which is the core install prefix that becomes the native tarball). It links the staged
  `libkylinmask.a` statically, because the core has no SONAME and a shared link would
  embed a build-time path in `DT_NEEDED`. The SDK is found by `scripts/package.py`
  (`OHOS_SDK_ROOT` → `~/dev-tools/ohos-sdk` → a DevEco Studio install); no SDK means the
  step SKIPS locally and fails under `--strict`. `package_bindings.py --lang arkts`
  then assembles `kylinmask-<version>-arkts-ohos-arm64.tgz` (a HAR) and must run on the
  host that built the bridge, since `build/dist/` is what travels between CI jobs.
- `publish` resolves the KylinArtifacts CLI from env `KYLINARTIFACTS_DIR`, else
  `$KYLIN_OPC_DIR/KylinArtifacts` (it is not a package-manager install), and derives
  `--platform` from the asset filename.

## CI wiring (Engine §4.1 / §6.1)

The workflow YAML only does thin orchestration: triggers, matrix→script-parameter mapping, secrets, publish glue.
Every build/test step is a single line `build <cmd>` and **must carry `--strict`**. No `run:` / `commands:`
line may contain an inline **build command** — `npm run` / `cargo build` / `gradle assemble` / `swift build`
— so the acceptance check is scoped to those command lines and yields **0 hits** (prose in the file
header comments may legitimately name a command it is forbidding). Toolchain **provisioning**
(`rustup target add`, `apt-get install g++`, `actions/setup-*`, `gradle/actions/setup-gradle`) is not a
build command and belongs in the workflow, not in the script — which is also why a bare `grep gradle`
matches those provisioning actions.

## Implementation status

`build.py`'s `run_step()` is **implemented**: it delegates every per-language
toolchain call to `scripts/local.py` (thin wrapper, zero business logic), which
writes into `build/<p>/<c>/{gen,obj,lib,bin,stage,test,pkg}`. To add a language,
register it in `local.py`'s `BUILD` / `TEST` tables — never inline a tool call in
YAML.

Note: `local.py` pins `CONFIG="release"`, so `build.py` accepts only `--config release` —
every subcommand calls `assert_engine_config()` and fails loudly otherwise. `--platform`
(and `--allow-cross`) is forwarded by `build` and `package`; `test` always runs the engine
against host artifacts. The workflow matrix puts the right host under each row.

`build` / `test` / `clean` / `package` / `publish` themselves are fully implemented by the scaffold —
`package` keeps compound extensions intact (`.tar.gz` never collapses to `.gz`) and `publish` already
drives the KylinArtifacts CLI.
