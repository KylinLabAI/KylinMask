# Stage C — Interface & Configuration Design (ui_design.md)

**Owner**: UI/UX & App Writer · Skill: `ui-designer`

> KylinMask 是 SDK（无图形界面），其"用户体验"即**开发者接入体验**：配置 schema 与 API 契约。
> 设计目标是：零认知负担、三行代码上手、跨语言一致。

## 1. 配置 Schema（单一 JSON 契约）

```jsonc
{
  "include_builtin": true,          // 是否启用内置规则集
  "rules": [                        // 追加/覆盖的自定义规则
    {
      "name": "phone",
      "enabled": true,
      "pattern": "1[3-9][0-9]{9}",
      "strategy": {
        "keep_first": 3, "keep_last": 4,
        "mask_char": "*", "mask_len": 4,
        "mask_digits_only": false, "preserve_from": null
      }
    }
  ]
}
```

规则字段语义见 `core_module_design.md` §MaskStrategy 能力矩阵。

## 2. API 契约（跨语言同形）

| 能力 | 函数 | 说明 |
|------|------|------|
| 版本 | `version()` | 库版本 |
| 创建 | `Engine(json?)` | 空参=内置默认；非法配置抛错/返回 NULL |
| 单条 | `engine.mask(text)` | 返回脱敏后字符串 |
| 批量 | `engine.mask_batch([...])` | 数组入、数组出 |
| 流式 | `engine.stream()` → `push/finish` | 分块喂入、增量吐出 |
| 统计 | `engine.stats()` | 各规则命中数 + 总数 |
| 释放 | 析构 / `destroy` / `free_*` | 资源回收（语言侧自动或显式） |

## 3. 开发者体验原则

1. **一致的方法名**：各语言 SDK 均暴露 `mask / maskBatch / stream / stats`。
2. **零配置上手**：默认构造即覆盖常见 PII。
3. **失败可诊断**：配置错误返回明确错误（Rust `Result` / C `NULL` / 各语言异常）。
4. **内存自洽**：返回的字符串/数组由 SDK 负责释放，调用方无手动 `free` 负担（C/C++ 由 `kylinmask_free_*` 封装）。

## 4. 示例一致性（同一输入各语言输出相同）

输入：`联系 13812345678 或 alice@a.com`
输出：`联系 138****5678 或 a****@a.com`（全部语言一致）
