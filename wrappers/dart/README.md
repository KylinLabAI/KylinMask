# kylinmask — Dart SDK

Dart/Flutter 绑定：优先 `dart:ffi` 加载 Rust 核心 `libkylinmask`；原生库不可用时自动回退到纯 Dart 引擎（fallback），保证脱敏结果字节级一致。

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

final eng = MaskEngine.create();          // native 优先，失败回退 fallback
print(eng.isNative);                      // true = FFI，false = 纯 Dart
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
dart test                                # native + fallback 两组测试
# 跨语言一致性（需要先 cargo build --release）：
dart run tool/conformance_runner.dart ../../test/fixtures/cases.json
```

纯 Dart fallback 覆盖：结构化 key-denylist 脱敏（含递归、深度上限、排序后输出）+ 内置 PII 内容规则（idcard/bankcard/phone/email/IP）与自定义 keep-first/keep-last 规则。
