# kylinmask — Dart SDK

Dart/Flutter 绑定：[dart:ffi](https://dart.dev/server/c-interop) 加载 Rust 核心 `libkylinmask`，无纯 Dart fallback。脱敏结果与其它语言 SDK 字节级一致。

> ⚠️ 不再提供纯 Dart 回退引擎。如果 `libkylinmask` 无法加载，`MaskEngine.create()` 会直接抛 `StateError`（硬性失败），而不是静默回退到 JS/Dart 实现。所有平台都直接使用 Rust core。

## 安装

```yaml
dependencies:
  kylinmask:
    git:
      url: https://gitee.com/KylinLab/KylinMask.git
      path: wrappers/dart
```

## 使用

```dart
import 'package:kylinmask/kylinmask.dart';

final eng = MaskEngine.create();          // 直接创建原生 FFI 引擎
print(eng.isNative);                      // true
print(eng.mask('联系 13812345678'));       // 联系 138****5678
print(eng.maskJson('{"token":"abc"}'));   // 结构化脱敏（需 config 含 structured）
```

自定义配置（与核心 JSON 配置同构）：

```dart
final eng = MaskEngine.create(configJson: '{"include_builtin":true}');
```

原生库查找顺序：`KYLINMASK_LIB` 环境变量（`scripts/local.py` 构建/测试时自动注入，指向
`build/<platform>/release`）→ 组装版商店布局（包根上一级的 `../lib/<platform>/`）→ 遗留包内
`native/<platform>/` → 系统库名（`libkylinmask.dll|so|dylib` / `kylinmask.dll`）→ 静态链接进程符号。
仓库内**没有** `target/` 回退：`build/` 是唯一的产物根（OutputFolder §9）。找不到核心库时是硬错误
（`StateError`），没有回退实现。

## 测试

```bash
cd wrappers/dart
dart pub get
# 裸 shell 下没有 KYLINMASK_LIB 时测试会静默跳过，必须先导出（scripts/local.py 会自动注入）
export KYLINMASK_LIB=../../build/<platform>/release/libkylinmask.so   # macOS .dylib / Windows kylinmask.dll
dart test                                # 原生 FFI 引擎测试
# 跨语言一致性（需要先 python3 scripts/build.py build）：
dart run tool/conformance_runner.dart ../../test/fixtures/cases.json
```
