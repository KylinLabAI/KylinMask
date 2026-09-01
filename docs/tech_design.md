# Stage D — Detailed Technical Design (tech_design.md)

**Owner**: Full-Stack Software Engineer · Skill: `detailed-design`

## 1. 仓库结构（SDK 单仓 + 多语言子目录）

```
KylinMask/
├── Cargo.toml                 # workspace（含 core 成员）
├── core/                      # Rust 内核 crate `kylinmask`（lib + cdylib + staticlib）
│   ├── Cargo.toml
│   ├── include/kylinmask.h    # 权威 C 头文件
│   ├── src/{error,config,masker,rules,buffer,engine,stream,ffi,lib}.rs
│   ├── tests/integration.rs   # 安全 API + FFI + 流式跨块 测试
│   └── examples/bench.rs      # 吞吐压测
├── sdks/{rust,cpp,go,java,python,node}/   # 各语言薄包装
├── configs/default.json       # 默认配置模板
├── docs/                      # 生命周期文档
├── .github/workflows/         # ci / release / cleanup
├── README.md  LICENSE  CHANGELOG.md
```

> Rust SDK = `kylinmask` crate 本身（零开销原生 API），故 `sdks/rust` 仅为说明文档。

## 2. 编译产物

- `libkylinmask.so` (Linux) / `.dylib` (macOS) / `.dll` (Windows)
- `libkylinmask.a` (静态)、`kylinmask.rlib`
- 无运行时系统依赖（纯 Rust + libc）。

## 3. 关键实现要点

### 3.1 组合正则编译 (`rules.rs`)
`CompiledRules::compile` 将启用规则拼接为 `(?P<r0>p0)|(?P<r1>p1)|...`，组内索引映射策略表。

### 3.2 掩码执行 (`engine.rs`)
`mask_bytes` 用 `with_scratch` 复用线程本地 Vec；`captures_iter` 单次扫描；
对每个整体匹配定位命中组 → 取策略 → `MaskStrategy::apply` → 写入缓冲。

### 3.3 流式 (`stream.rs`)
`push` 追加后仅处理 `len - overlap` 前缀（overlap=128），尾片作为 carry；
`finish` 处理剩余全部。

### 3.4 FFI (`ffi.rs`)
所有返回指针用 Rust 分配器分配，由 `kylinmask_free_*` 回收；结构体（数组/统计）
以 `#[repr(C)]` 导出，调用方按字段读取后统一释放。

## 4. 跨语言 SDK 实现方式

| 语言 | 机制 | 验证 |
|------|------|------|
| Rust | 直接调用 crate | `cargo test` ✅ |
| C++ | 头文件 + 链接 cdylib（RAII 封装） | clang++ 编译+运行 ✅ |
| Python | `ctypes` 加载 dylib | pytest 冒烟 ✅ |
| Node‑TS | NAPI 原生插件（`node-addon-api`） | `npm run build` + 冒烟 ✅ |
| Go | `cgo` 链接 cdylib | 源码就绪（需 Go 工具链） |
| Java | JNA 加载 cdylib | 源码就绪（需 JNA 依赖） |

## 5. 非功能性设计

- **线程安全**：`Arc` + `AtomicU64` + 线程本地缓冲，无共享可变状态。
- **零拷贝/低分配**：线程本地缓冲复用；输出一次性写入。
- **可观测**：`kylinmask_stats` 提供按规则命中计数。
- **可扩展**：JSON 规则热更新 = 重建 `Engine` 并 `Arc` 替换，无需重启。
