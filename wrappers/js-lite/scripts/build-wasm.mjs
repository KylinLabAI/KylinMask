// Build the KylinMask core as WebAssembly via wasm-bindgen and emit the JS glue
// into lib/wasm. Run via `npm run build:wasm` (or automatically by `npm test`).
//
//   cargo build -p kylinmask --target wasm32-unknown-unknown --release --features wasm
//   wasm-bindgen <target>/wasm32-unknown-unknown/release/kylinmask.wasm \
//       --out-dir wrappers/js-lite/lib/wasm --target web
//
// Requires: `rustup target add wasm32-unknown-unknown` and `wasm-bindgen-cli`
// (cargo install wasm-bindgen-cli --version 0.2.99).

import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(import.meta.url);
const root = resolve(here, '../../..'); // repo root (workspace)
const wasmOut = resolve(here, '../lib/wasm'); // wrappers/js-lite/lib/wasm

// The wasm artifact lands in the cargo target directory. Honour CARGO_TARGET_DIR
// (scripts/local.py sets it to a per-host `build/<platform>` dir and forwards it
// to npm) so we read the wasm from wherever cargo actually wrote it; otherwise
// fall back to the default workspace-root `target/`.
const cargoTargetDir = process.env.CARGO_TARGET_DIR
  ? resolve(root, process.env.CARGO_TARGET_DIR)
  : resolve(root, 'target');
const wasm = resolve(
  cargoTargetDir,
  'wasm32-unknown-unknown/release/kylinmask.wasm'
);

// Bare tool names: Windows' CreateProcess resolves `cargo` -> `cargo.exe` (the
// rustup symlink) automatically, and Linux/macOS use the unadorned binary — so
// this works unchanged on every CI runner and dev machine.
const cargo = 'cargo';
const wasmBindgen = 'wasm-bindgen';

// Run cargo from the workspace root so a relative CARGO_TARGET_DIR resolves the
// same way local.py's own cargo invocations do.
execFileSync(
  cargo,
  [
    'build',
    '-p', 'kylinmask',
    '--target', 'wasm32-unknown-unknown',
    '--release',
    '--features', 'wasm',
  ],
  { cwd: root, stdio: 'inherit' }
);

execFileSync(
  wasmBindgen,
  [wasm, '--out-dir', wasmOut, '--target', 'web'],
  { cwd: root, stdio: 'inherit' }
);

console.log(`==> wasm + glue written to ${wasmOut}`);
