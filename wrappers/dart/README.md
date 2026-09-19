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

原生库查找顺序：`KYLINMASK_LIB` 环境变量 → `../../target/release`（仓库内开发） → 系统库名（`libkylinmask.dll|so|dylib` / `kylinmask.dll`）→ 静态链接进程符号。

## 测试

```bash
cd wrappers/dart
dart pub get
dart test                                # 原生 FFI 引擎测试
# 跨语言一致性（需要先 cargo build --release）：
dart run tool/conformance_runner.dart ../../test/fixtures/cases.json
```
