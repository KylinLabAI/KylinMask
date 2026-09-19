# kylinmask-lite — WASM binding over the Rust core

WebAssembly binding for **browser / Electron / WeChat miniprogram** targets. It loads the KylinMask Rust core compiled to wasm (`lib/wasm/kylinmask_bg.wasm`) and calls into it directly — **there is no pure-JS fallback and no reimplementation**. Masking output is byte-identical to every other language SDK on the canonical fixture set (`test/fixtures/cases.json`).

## 覆盖范围

- **内容脱敏**：内置 PII 规则（idcard / bankcard / phone / email / IP，与核心相同优先级）+ 自定义 keep-first/keep-last 规则。
- **结构化脱敏**：递归 JSON 遍历 + 大小写不敏感 key deny-list + 整值掩码（`***`）+ 深度上限；输出 key 递归排序（对齐 serde_json BTreeMap 序列化）。
- **核心即唯一事实来源**：浏览器/小程序路径跑的就是和原生 SDK 完全相同的 Rust 引擎。

## 构建 WASM

```bash
npm run build:wasm     # cargo + wasm-bindgen -> lib/wasm/
```

需要 `rustup target add wasm32-unknown-unknown` 与 `wasm-bindgen-cli`（版本须与 `core/Cargo.toml` 中的 `wasm-bindgen` 一致）。

## 使用

```js
import { LiteEngine } from '@kylinlab/kylinmask-lite';

const eng = new LiteEngine();                        // 内置 PII 规则
eng.mask('联系 13812345678');                         // '联系 138****5678'

const loggerEng = new LiteEngine(loggerV1Json);      // 与核心同构的 JSON 配置
loggerEng.maskJson('{"token":"abc"}');               // '{"token":"***"}'
```

## 测试

```bash
cd wrappers/js-lite
npm test                          # 先构建 wasm，再跑金标准一致性
# 跨语言一致性（仓库根目录）：
python test/runners/conformance.py --lang js-lite
```
