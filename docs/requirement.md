# Stage A — Product Requirement (requirement.md)

**Product**: KylinMask 高性能跨端文本脱敏 SDK 引擎
**Brand**: KylinMask (KylinLab)
**Project form**: `sdk` (flat SDK skeleton, `--repo-type sdk`)
**Owner**: Product & Program Manager

## 1. 业务目标

构建一套**超高性能、低资源消耗、支持海量数据吞吐**的通用文本脱敏引擎，对手机号、身份证、邮箱、姓名、地址、银行卡、IP 等敏感文本做智能掩码脱敏，统一各终端、各语言的脱敏规则与效果，解决多端逻辑不统一、性能差、资源占用高、无法海量并发的问题。

## 2. 硬性约束

| 维度 | 约束 |
|------|------|
| 性能 | 海量文本实时/批量/流式处理；单条毫秒级；单机十万级 QPS |
| 资源 | 低 CPU/内存；无 GC 抖动；无冗余拷贝；适配移动端/轻量服务器 |
| 大数据 | 分片流式处理，不需全量加载，避免 OOM（TB 级） |
| 多终端 | 服务端 / 桌面端 / 移动端（Android·iOS）逻辑与效果 100% 一致 |
| 跨语言 | Rust · Go · Java · C++ · Python · TypeScript/Node.js 统一接入 |
| 业务 | 单条/批量/流式三种模式；规则热配置；自定义规则；命中统计；线程安全 |

## 3. 现存痛点（本方案解决）

1. 多端逻辑割裂、掩码格式不一、维护成本高
2. Python/JS/Java 原生正则脱敏内存拷贝与 GC 开销大，无法海量并发
3. 高级语言运行时臃肿，移动端/轻量服务器部署资源高
4. 各业务线重复造轮子，无统一标准 SDK
5. 仅支持全量加载，无法适配超大文本/流式场景

## 4. 交付物

1. 核心脱敏引擎 SDK（跨平台动态/静态库）
2. 多语言官方封装 SDK（Rust/C++/Go/Java/Python/TS）
3. 默认脱敏规则配置文件（可扩展）
4. 接入文档 + 示例 Demo + 压测脚本

## 5. 验收口径（Gate）

- `cargo test` 全绿（单元 + 集成 + FFI + doctest）
- 单条/批量/流式三种模式均通过冒烟测试
- 至少 Rust/C++/Python/Node 四语言 SDK 冒烟通过
- 跨块流式能正确命中被分片切断的敏感串
- CI 在 3 个 OS 上通过；`v*` tag 触发 GitHub Release 产出跨平台库
