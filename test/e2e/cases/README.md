# Case set `v1` — case → public API mapping

The C ABI (`core/include/kylinmask.h`, "Contract (v2)", ABI major **2**) is the
stable cross-language surface; every wrapper is thin glue over it. This table
maps each abstract case in [`v1.json`](v1.json) to the concrete public API a
consumer app calls. The C++/Rust apps (which have no published wrapper slot)
call the C ABI directly — that *is* their public surface.

| ID | Steps | C ABI | Python (`kylinmask`) | Node (`@kylinlab/kylinmask`) | Go (`go/kylinmask`) | Java (JNA) | Kotlin (facade over Java) | Dart (`kylinmask`) | Swift (`KylinMask`) | js-lite (WASM) | ArkTS (NAPI) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| C01 | create default → version → last error empty → destroy | `kylinmask_create(NULL,0,…)` → `kylinmask_version()` → `kylinmask_last_error()` → `kylinmask_destroy` | `Engine()` → `kylinmask.version()` → `kylinmask.last_error()` | `new Engine()` → `version()` → `lastError()` | `New(nil)` → `Version()` → `LastError()` | `KylinMask.create(null)` → `version()` → `lastError()` | `MaskEngine()` → `version()` → `lastError()` | `MaskEngine()` → `version()` | `Engine()` → `version` → `lastError` | `createEngine()` → `version()` → `lastError()` | `createSync()` → `versionSync()` |
| C02 | happy-path mask | `kylinmask_mask_text` | `Engine.mask` | `engine.mask` | `Mask` | `mask` | `mask` | `mask` | `mask` | `mask` | `maskSync` |
| C03 | UTF-8 + explicit length | `kylinmask_mask_text(data, len)` | `Engine.mask` (len handled by glue) | `engine.mask` | `Mask` | `mask` | `mask` | `mask` | `mask` | `mask` | `maskSync` |
| C04 | batch, boundary lengths | `kylinmask_mask_batch` (+ `kylinmask_free_string_array`) | `Engine.mask_batch` | `engine.maskBatch` | `MaskBatch` | `maskBatch` | `maskBatch` | `maskBatch` | `maskBatch` | `maskBatch` | `maskBatchSync` |
| C05 | invalid arg → error code 5 + message + engine reusable | `kylinmask_mask_json` on a non-structured engine → `err=5`, `kylinmask_last_error()` non-empty | `Engine.mask_json` raises; then `kylinmask.last_error()` | `engine.maskJson` rejects; then `lastError()` | `MaskJSON` error; then `LastError()` | `maskJson` throws; then `lastError()` | `maskJson` throws | `maskJson` throws | `maskJSON` throws; `lastError` | `maskJSON` rejects | `maskJSONSync` throws |
| C06 | create → use → destroy ×100 | `kylinmask_create` / `kylinmask_mask_text` / `kylinmask_destroy` loop | loop over `Engine` | loop over `Engine` | loop over `New` | loop over handles | loop over `MaskEngine` | loop over `MaskEngine` | loop over `Engine` | loop over engines | loop |
| C08 | no-fallback negative (`--negative-missing-lib` mode) | library load itself fails | loader gets an explicitly nonexistent diagnostic path | require of a broken/absent native binding | cgo link/load failure | JNA `UnsatisfiedLinkError` | same as Java | `DynamicLibrary.open` failure | dlopen failure | `WebAssembly.instantiate` failure | `.so` load failure |

Canonical result value per case (fixed literal in `v1.json`):

- C01 `kylinmask/0.1.0`, C02/C03/C04 the golden masked text, C05 `5`
  (the documented error-code literal; the non-empty message is asserted but not
  part of the compared value), C06 `100`, C08 `load_failed`.

Golden literals were generated **once** from the published `kylinmask-v0.1.0-rc4`
core bytes and reviewed by a human; they are committed literals and are never
regenerated to make a failing run pass.
