// Smoke test for the KylinMask Node addon. Run after `npm run build`.
import assert from "assert";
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

console.log("Node SDK smoke test PASSED");
