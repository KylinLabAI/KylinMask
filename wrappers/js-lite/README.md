# kylinmask-lite — 纯 JS 回退引擎（K7）

零依赖 ESM 脱敏引擎，用于无法加载 `libkylinmask` 原生库的环境：**浏览器、Electron 渲染进程、微信小程序**。与 Rust 核心在金标准用例（`test/fixtures/cases.json`）上字节级一致。

## 覆盖范围（lite 子集）

- **内容脱敏**：内置 PII 规则（idcard / bankcard / phone / email / IP，与核心相同优先级）+ 自定义 keep-first/keep-last 规则。
- **结构化脱敏**：递归 JSON 遍历 + 大小写不敏感 key deny-list + 整值掩码（`***`）+ 深度上限；输出 key 递归排序（对齐 serde_json BTreeMap 序列化）。
- **兼容性**：不使用 lookbehind 正则（小程序 JS 引擎不支持），左边界用捕获组表达；Node ≥ 16 / 现代浏览器。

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
node --test                    # 单元 + 金标准一致性
# 跨语言一致性（仓库根目录）：
python test/runners/conformance.py --lang js-lite
```

> 注：WASM 构建（浏览器/Electron 高性能路径）为后续任务；本包是计划中小程序场景的"lite 规则子集"交付物。
