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

原生库只从 app-owned bundle 解析：包内 `native/`（`scripts/module_contract.py` 在构建/测试时暂存）
→ 组装版商店布局（包根上一级的 `../lib/<platform>/`）→ 移动端包内 `native/<platform>/` → 静态链接
进程符号。不读取模块定位环境变量，也不搜索系统库路径；仓库内**没有** `target/` 回退：
`build/` 是唯一的产物根（OutputFolder §9）。找不到核心库时是硬错误（`StateError`），没有回退实现。

## 测试

```bash
cd wrappers/dart
dart pub get
# 先运行 `python3 scripts/build.py build` 暂存原生库到 wrappers/dart/native/
dart test                                # 原生 FFI 引擎测试
# 跨语言一致性（需要先 python3 scripts/build.py build）：
dart run tool/conformance_runner.dart ../../test/fixtures/cases.json
```
