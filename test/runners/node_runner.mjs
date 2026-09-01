// node_runner.mjs — conformance runner for the Node/TS wrapper (ESM).
//
// Usage: node test/runners/node_runner.mjs <path-to-cases.json>
// Prints a JSON array of masked outputs (one per case, same order) on stdout.
// The wrapper must be built first: cd wrappers/node && npm install && npm run build.
import fs from "node:fs";
import { Engine } from "../../wrappers/node/dist/index.js";

const casesPath = process.argv[2];
if (!casesPath) {
  console.error("usage: node node_runner.mjs <cases.json>");
  process.exit(2);
}
const fixture = JSON.parse(fs.readFileSync(casesPath, "utf8"));

const outputs = [];
for (const c of fixture.cases) {
  const engine = new Engine(c.config ? JSON.stringify(c.config) : undefined);
  outputs.push(engine.mask(c.input));
}
process.stdout.write(JSON.stringify(outputs));
