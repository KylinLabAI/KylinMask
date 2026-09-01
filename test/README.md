# test/ — Centralized Cross-Language Conformance

The KylinMask contract: **same input → byte-identical masked output in every
language wrapper** (the C-FFI in `core/` is the only compute layer).

## Layout

- `fixtures/cases.json` — the canonical fixture set. Golden outputs were seeded
  from the Rust core 1.0.0 (`Engine::default()` + the custom config embedded in
  the `custom_word_rule` case). Each case: `name`, optional `config` (engine
  JSON config; omit for built-in default rules), `input`, `expected`.
- `runners/conformance.py` — orchestrator; asserts exact string equality
  against `expected` for every requested language.
- `runners/node_runner.mjs` — Node runner (ESM); prints masked outputs as a
  JSON array.

## Running

```bash
# Python wrapper (needs libkylinmask built: cargo build --release;
# on Windows also set KYLINMASK_LIB=target\release\kylinmask.dll)
python3 test/runners/conformance.py --lang python

# Node wrapper (needs the addon built first)
cd wrappers/node && npm install && npm run build && cd ../..
python3 test/runners/conformance.py --lang node

# Both
python3 test/runners/conformance.py --lang python --lang node
```

CI runs both languages in the `bindings` job of `.github/workflows/ci.yml`.

## Adding a language

1. Create `test/runners/<lang>_runner.*` that reads `cases.json` and prints a
   JSON array of masked outputs (same order, one per case) on stdout.
2. Register it in `RUNNERS` in `conformance.py`.
3. Wire it into the CI `bindings` job after that wrapper's build step.
