# sampleWinGoTest — matrix cell P1 (windows-x64, Go / cgo)

Consumer E2E app: a plain `go run .` module that acts as a strict **external**
consumer of the published KylinMask bytes. It proves `.dll`/`.lib` resolution
on Windows through cgo: the published go binding module + the published
`windows-x64` core slice, loaded as `kylinmask.dll` at process start.

## Vendor slots (must be restored before the cell runs)

```
test/e2e/vendor/kylinmask/
├── go/go/                       ← go-any slot: module ai.kylinlab/kylinmask
│    └── kylinmask/kylinmask.go    (cgo binding over the C-ABI core)
├── include/kylinmask.h          ← public C header (this app includes it too)
└── lib/windows-x64/             ← REQUIRED for this cell (not in the current
                                   offline machine store): kylinmask.dll + a
                                   mingw linkable import library / .a
```

Restore with `kyart install --frozen` from `test/e2e/`; a host whose machine
store lacks the `windows-x64` core slice reports the cell as an explicit skip.

## How to run (on a windows-x64 host with mingw-w64 + Go)

```powershell
cd test\e2e\apps\sampleWinGoTest

# DLL resolution at process start: the vendor lib dir must be on PATH
# (direct cgo imports load kylinmask.dll before main() runs).
set PATH=%PATH%;<abs>\test\e2e\vendor\kylinmask\lib\windows-x64

go run . --cases ..\..\cases\v1.json --out out.json --report report.json
go run . --cases ..\..\cases\v1.json --out out.negative.json --report report.negative.json --negative-missing-lib

# via the suite harness (run.py invokes `go run .` with VENDOR_DIR set):
python3 test/e2e/scripts/run.py --app sampleWinGoTest
```

`go.mod` consumes the published binding with a `replace` directive to
`../../vendor/kylinmask/go/go` (resolved relative to this directory — no
network, no proxy, no git dependency on the SDK repo). `main.go`'s cgo
preamble links the published DLL directly
(`-L${SRCDIR}/../../vendor/kylinmask/lib/windows-x64 -lkylinmask`, mirroring
the binding's own `windows,amd64` directive; relative paths are rejected by
the go tool, hence `${SRCDIR}`), and includes the public header
`vendor/kylinmask/include/kylinmask.h`.

### Known vendor-consumption findings (verified on this suite)

- **The binding's `${SRCDIR}` paths are one level short.** The published slot
  nests the module at `go/go/` (module root + `kylinmask/` package), so the
  binding's `#cgo CFLAGS: -I${SRCDIR}/../../include` resolves to
  `<slot>/go/include`, not `<slot>/include` (same for `lib/`). Linkers warn
  `search path '…/go/go/kylinmask/../../lib/…' not found`. Consumers therefore
  supply the paths via the documented `CGO_*` overrides (what
  `scripts/local.py` does for in-repo builds):
  ```bash
  export CGO_CFLAGS="-I<abs>/test/e2e/vendor/kylinmask/include"
  export CGO_LDFLAGS="-L<abs>/test/e2e/vendor/kylinmask/lib/windows-x64 -lkylinmask"
  ```
- **The published darwin dylib carries a stale absolute `install_name`** (a
  CI build-tree path baked into `LC_ID_DYLIB`), so plain `-lkylinmask`
  linking fails at dyld load time. Darwin plumbing verification therefore
  needs the executable-relative bundle path baked at link time. Windows `.dll` loading
  has no install_name equivalent — this does not affect the windows cell.

## CLI & exit codes

```
--cases <path-to-test/e2e/cases/v1.json>   required
--out   <result.json>                      required — canonical payload (compared)
--report <env-report.json>                 required — environment report (never compared)
--negative-missing-lib                     C08 no-fallback run (Windows only)
```

Exit `0` all pass · `1` functional/conformance failure (a case `ok:false`) ·
`2` environment/setup failure (bad CLI, unreadable cases, native lib not
asserted in default mode, or negative mode attempted off-Windows).

Default mode runs the `default` cases (C01–C06); `--negative-missing-lib`
runs only C08: the app loads a nonexistent DLL
(`syscall.NewLazyDLL("does-not-exist.dll").Load()`) and expects a hard load
error (`ok:true`, value `load_failed`); any fallback or silent success is
`ok:false` / exit `1`. The negative payload contains only C08 and the report
records `native_loaded:false` (the `native_loaded:false → exit 2` rule
applies to default mode only). Note: `run.py` currently marks this cell
`supports_negative = false` (Windows-only override), so the harness runs the
default mode; the app still implements the flag per the suite contract.

## Public API surface used

From the published module `ai.kylinlab/kylinmask` (package
`ai.kylinlab/kylinmask/kylinmask`):

- `kylinmask.New("")` — default (built-in rules) engine; `Close()` to destroy.
- `kylinmask.Version()` — C01 resolved version (also the `native_loaded`
  assertion: an empty string means the native lib did not load).
- `Engine.Mask`, `Engine.MaskBatch` — C02/C03/C04 (batch joined with U+001F).
- `Engine.MaskJSON` — C05: an error on a default engine is the documented
  failure (code `5`, message asserted non-empty, one follow-up `Mask` proves
  the engine stays usable).
- `C.kylinmask_last_error()` — C01's empty-last-error guard, asserted
  directly over the published C ABI (the go binding keeps `lastError`
  unexported).

## Cross-compilation note

The cell is Windows-only (cgo DLL link). On a non-Windows host
`GOOS=windows go build` needs mingw-w64; without it the cell cannot be
verified locally and is skipped — do not force it. On a macOS host with CGO
enabled, `go vet ./...` and a real `go run .` against the `darwin-x64` core
slice (plumbing verification only — the cell stays windows-x64) both work
with the `CGO_*`/`DYLD_*` overrides above.
