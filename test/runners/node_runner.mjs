// node_runner.mjs — conformance runner for the Node/TS wrapper (ESM).
//
// Usage: node test/runners/node_runner.mjs <path-to-cases.json>
// Prints a JSON array of per-case results (one per case, same order) on
// stdout: string for mask/stream/json, array for batch, {total, rules} for
// stats, "code=<N>" for error, or null when the wrapper surface cannot
// perform the case (the orchestrator prints the justification).
// The `error` kind yields null: the NAPI addon does not expose the C-ABI
// `err` out-param, so numeric codes are unreachable from JavaScript.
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
  const kind = c.kind ?? "mask";
  if (kind === "error") {
    outputs.push(null); // capability skip — see the header comment
    continue;
  }
  const engine = new Engine(c.config ? JSON.stringify(c.config) : undefined);
  if (kind === "mask") {
    outputs.push(engine.mask(c.input));
  } else if (kind === "batch") {
    outputs.push(engine.maskBatch(c.inputs));
  } else if (kind === "stream") {
    const s = engine.stream();
    let acc = "";
    for (const chunk of c.chunks) acc += s.push(chunk);
    outputs.push(acc + s.finish());
  } else if (kind === "stats") {
    for (const text of c.inputs) engine.mask(text);
    const st = engine.stats();
    outputs.push({ total: st.total, rules: st.rules });
  } else if (kind === "json") {
    outputs.push(engine.maskJson(c.input));
  } else {
    console.error(`unknown case kind: ${kind}`);
    process.exit(2);
  }
}
process.stdout.write(JSON.stringify(outputs));
