// jslite_runner.mjs — conformance runner for the KylinMask WASM LiteEngine.
//
// Usage: node test/runners/jslite_runner.mjs <path-to-cases.json>
// Prints a JSON array of per-case results (one per case, same order) on
// stdout: string for mask/json, array for batch, or null when the wasm
// surface cannot perform the case (the orchestrator prints the
// justification). Streaming, stats, and the numeric `err` out-param are not
// in the wasm-bindgen export set, so those kinds yield null here.
// Requires the wasm artifact: run `npm run build:wasm` in wrappers/js-lite first.
import fs from "node:fs";
import { LiteEngine } from "../../wrappers/js-lite/lib/engine.js";

const casesPath = process.argv[2];
if (!casesPath) {
  console.error("usage: node jslite_runner.mjs <cases.json>");
  process.exit(2);
}
const fixture = JSON.parse(fs.readFileSync(casesPath, "utf8"));

const outputs = [];
for (const c of fixture.cases) {
  const kind = c.kind ?? "mask";
  if (kind === "mask") {
    const engine = new LiteEngine(c.config ? JSON.stringify(c.config) : undefined);
    outputs.push(engine.mask(c.input));
  } else if (kind === "batch") {
    const engine = new LiteEngine(c.config ? JSON.stringify(c.config) : undefined);
    outputs.push(engine.maskBatch(c.inputs));
  } else if (kind === "json") {
    const engine = new LiteEngine(c.config ? JSON.stringify(c.config) : undefined);
    outputs.push(engine.maskJson(c.input));
  } else {
    outputs.push(null); // stream / stats / error — capability skip
  }
}
process.stdout.write(JSON.stringify(outputs));
