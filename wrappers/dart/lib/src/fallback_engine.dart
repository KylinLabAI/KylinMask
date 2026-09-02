import 'dart:convert';

import 'engine.dart';

/// Pure-Dart fallback engine for platforms without `libkylinmask`.
///
/// Covers the two masking modes the workspace needs:
///
/// * **Structured (key-based) masking** — recursive JSON walk with a
///   case-insensitive key deny-list and a value mask (`***`), with depth
///   capping. Keys are re-serialized in sorted order, matching the Rust
///   core's `serde_json` BTreeMap ordering byte-for-byte.
/// * **Content masking (builtin PII subset)** — the same rules and strategies
///   as the core's builtin default (idcard, bankcard, phone, email, IP),
///   applied in priority order, byte-identical on the canonical fixture set.
///
/// Custom content rules (`include_builtin: false` + user rules with a
/// keep-first/keep-last/mask strategy) are also supported.
final class FallbackEngine implements MaskEngine {
  @override
  bool get isNative => false;

  FallbackEngine({String? configJson}) {
    if (configJson == null || configJson.isEmpty) {
      _contentRules = _builtinRules;
      return;
    }
    final cfg = jsonDecode(configJson);
    if (cfg is! Map<String, dynamic>) {
      throw ArgumentError('config must be a JSON object');
    }
    final structured = cfg['structured'];
    if (structured is Map<String, dynamic>) {
      _denylist = [
        for (final k in (structured['key_denylist'] as List<dynamic>? ?? []))
          (k as String).toLowerCase()
      ];
      _valueMask = structured['value_mask'] as String? ?? '***';
      _maxDepth = structured['max_depth'] as int? ?? 64;
    }
    final includeBuiltin = cfg['include_builtin'] as bool? ?? true;
    final rules = <_Rule>[];
    if (includeBuiltin) {
      rules.addAll(_builtinRules);
    }
    for (final r in (cfg['rules'] as List<dynamic>? ?? [])) {
      if (r is Map<String, dynamic>) {
        rules.add(_Rule.fromJson(r));
      }
    }
    _contentRules = rules;
  }

  List<String>? _denylist;
  String _valueMask = '***';
  int _maxDepth = 64;
  late final List<_Rule> _contentRules;

  // ---- Content masking ----------------------------------------------------

  static final List<_Rule> _builtinRules = [
    // Priority order matters: idcard/bankcard runs before phone so an 18-digit
    // id card is never partially eaten by the 11-digit phone rule.
    _Rule(
      name: 'id_card',
      pattern: RegExp(r'(?<![0-9Xx])[0-9]{17}[0-9Xx](?![0-9Xx])'),
      strategy: const _Strategy(keepFirst: 6, keepLast: 4),
    ),
    _Rule(
      name: 'bank_card',
      pattern: RegExp(r'(?<![0-9])[0-9]{16,19}(?![0-9])'),
      strategy: const _Strategy(keepFirst: 6, keepLast: 5),
    ),
    _Rule(
      name: 'phone',
      pattern: RegExp(r'(?<![0-9])1[3-9][0-9]{9}(?![0-9])'),
      strategy: const _Strategy(keepFirst: 3, keepLast: 4),
    ),
    _Rule(
      name: 'email',
      pattern: RegExp(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'),
      strategy: const _Strategy(preserveDomain: true),
    ),
    _Rule(
      name: 'ip',
      pattern: RegExp(
          r'(?<![0-9.])[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}(?![0-9.])'),
      strategy: const _Strategy(maskDigitsOnly: true),
    ),
  ];

  @override
  String mask(String text) {
    var out = text;
    for (final rule in _contentRules) {
      out = out.replaceAllMapped(rule.pattern, (m) {
        final match = m[0]!;
        return rule.apply(match);
      });
    }
    return out;
  }

  @override
  List<String> maskBatch(List<String> texts) => [for (final t in texts) mask(t)];

  @override
  String maskJson(String json) {
    if (_denylist == null) {
      throw UnsupportedError('engine has no structured config');
    }
    Object? parsed;
    try {
      parsed = jsonDecode(json);
    } on FormatException {
      rethrow;
    }
    final masked = _maskNode(parsed, 0);
    return jsonEncode(_sortKeys(masked));
  }

  Object? _maskNode(Object? value, int depth) {
    if (depth > _maxDepth) return value;
    if (value is Map<String, dynamic>) {
      final out = <String, Object?>{};
      value.forEach((k, v) {
        if (_denylist!.contains(k.toLowerCase())) {
          out[k] = _valueMask;
        } else {
          out[k] = _maskNode(v, depth + 1);
        }
      });
      return out;
    }
    if (value is List) {
      return [for (final v in value) _maskNode(v, depth + 1)];
    }
    return value;
  }

  /// Recursively sort map keys — serde_json's default map ordering.
  Object? _sortKeys(Object? value) {
    if (value is Map) {
      final keys = value.keys.map((k) => k.toString()).toList()..sort();
      final out = <String, Object?>{};
      for (final k in keys) {
        out[k] = _sortKeys(value[k]);
      }
      return out;
    }
    if (value is List) {
      return [for (final v in value) _sortKeys(v)];
    }
    return value;
  }
}

/// One content rule: a regex plus a masking strategy.
final class _Rule {
  const _Rule({required this.name, required this.pattern, required this.strategy});

  final String name;
  final RegExp pattern;
  final _Strategy strategy;

  factory _Rule.fromJson(Map<String, dynamic> json) {
    final s = json['strategy'] as Map<String, dynamic>? ?? {};
    return _Rule(
      name: json['name'] as String? ?? 'custom',
      pattern: RegExp(json['pattern'] as String),
      strategy: _Strategy(
        keepFirst: s['keep_first'] as int? ?? 0,
        keepLast: s['keep_last'] as int? ?? 0,
        maskChar: s['mask_char'] as String? ?? '*',
        maskLen: s['mask_len'] as int? ?? 0,
      ),
    );
  }

  String apply(String match) {
    final s = strategy;
    if (s.maskDigitsOnly) {
      return match.replaceAll(RegExp('[0-9]'), '*');
    }
    if (s.preserveDomain) {
      final at = match.indexOf('@');
      if (at <= 0) return s.maskChar * s.maskLen;
      return '${match[0]}****${match.substring(at)}';
    }
    final head = s.keepFirst;
    final tail = s.keepLast;
    final middleLen = match.length - head - tail;
    if (middleLen <= 0) return match;
    final maskLen = s.maskLen > 0 ? s.maskLen : middleLen;
    return '${match.substring(0, head)}'
        '${s.maskChar * maskLen}'
        '${match.substring(match.length - tail)}';
  }
}

final class _Strategy {
  const _Strategy({
    this.keepFirst = 0,
    this.keepLast = 0,
    this.maskChar = '*',
    this.maskLen = 0,
    this.preserveDomain = false,
    this.maskDigitsOnly = false,
  });

  final int keepFirst;
  final int keepLast;
  final String maskChar;
  final int maskLen; // 0 = mask the whole middle span
  final bool preserveDomain;
  final bool maskDigitsOnly;
}
