// Smoke test for the KylinMask Node addon. Run after `npm run build`.
import assert from "assert";
import { readFileSync } from "fs";
import { Engine, version } from "../dist/index.js";

console.log("version:", version());

const eng = new Engine();
assert.strictEqual(eng.mask("电话 13812345678"), "电话 138****5678");
assert.ok(eng.mask("邮箱 a.b@c.com").endsWith("a****@c.com"));

const batch = eng.maskBatch(["13812345678", "13900001111"]);
assert.strictEqual(batch[0], "138****5678");

const st = eng.stream();
let acc = "";
acc += st.push("A".repeat(200) + "138");
acc += st.push("12345678尾");
acc += st.finish();
assert.ok(acc.includes("138****5678"));
assert.ok(acc.includes("尾"));

// Structured (key-based) JSON masking — needs an engine with a `structured`
// config. Output keys come back sorted, byte-identical to every other SDK.
const loggerV1 = readFileSync(
  new URL("../../../configs/profiles/logger-v1.json", import.meta.url),
  "utf8"
);
const log = new Engine(loggerV1);
assert.strictEqual(log.maskJson('{"token":"abc"}'), '{"token":"***"}');
assert.strictEqual(
  log.maskJson('{"user":"alice","session":{"token":"t2"},"note":"call 13812345678"}'),
  '{"note":"call 13812345678","session":{"token":"***"},"user":"alice"}'
);
assert.strictEqual(log.maskJson('{"secret":{"inner":"data"},"n":3}'), '{"n":3,"secret":"***"}');
assert.strictEqual(
  log.maskJson('{"user":{"name":"a","API_KEY":"k"},"list":[{"phone":"1"}],"plain":"x"}'),
  '{"list":[{"phone":"***"}],"plain":"x","user":{"API_KEY":"***","name":"a"}}'
);
// Without a structured config, or with invalid JSON, the FFI returns NULL.
assert.throws(() => new Engine().maskJson('{"token":"abc"}'), /mask_json failed/);
assert.throws(() => log.maskJson("{not-json}"), /mask_json failed/);

console.log("Node SDK smoke test PASSED");
