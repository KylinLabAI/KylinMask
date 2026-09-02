// jslite_runner.mjs — conformance runner for the pure-JS LiteEngine (K7).
//
// Usage: node test/runners/jslite_runner.mjs <path-to-cases.json>
// Prints a JSON array of masked outputs (one per case, same order) on stdout.
// No build step required — the engine is zero-dependency plain ESM.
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
  const engine = new LiteEngine(c.config ? JSON.stringify(c.config) : undefined);
  outputs.push(engine.mask(c.input));
}
process.stdout.write(JSON.stringify(outputs));
