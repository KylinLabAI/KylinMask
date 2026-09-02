// kylinmask-lite — pure-JS fallback masking engine (K7).
//
// Zero-dependency ESM subset of the KylinMask core for environments where
// `libkylinmask` cannot be loaded: browsers, Electron renderers and WeChat
// miniprograms. Byte-identical to the Rust core on the canonical fixture set
// (test/fixtures/cases.json) for:
//
//   * content masking  — builtin PII rules (idcard, bankcard, phone, email,
//     IP) in core priority order + custom keep-first/keep-last rules;
//   * structured masking — recursive JSON walk with a case-insensitive key
//     deny-list, whole-value mask (`***`), depth cap, and re-serialization
//     with recursively sorted keys (matches serde_json's BTreeMap ordering).
//
// No lookbehind regexes are used (miniprogram JS engines lack them);
// left-boundary checks are expressed with capture groups instead.

const DEFAULT_VALUE_MASK = '***';
const DEFAULT_MAX_DEPTH = 64;

// One content rule: regex + masking strategy.
class Rule {
  constructor(name, pattern, strategy) {
    this.name = name;
    const source = typeof pattern === 'string' ? pattern : pattern.source;
    // Global flag: String.replace resets lastIndex, so instances are reusable.
    this.pattern = new RegExp(source, 'g');
    this.strategy = strategy;
  }

  static builtin(name, source, strategy) {
    const rule = new Rule(name, { source }, strategy);
    // Builtin digit rules carry a left-boundary prefix in capture group 1
    // and the payload in group 2 (see applyRule).
    rule.strategy = { ...strategy, _captures: true };
    return rule;
  }

  apply(match) {
    const s = this.strategy;
    const maskChar = s.maskChar ?? '*';
    if (s.maskDigitsOnly) {
      return match.replace(/[0-9]/g, '*');
    }
    if (s.preserveDomain) {
      const at = match.indexOf('@');
      if (at <= 0) return maskChar.repeat(s.maskLen);
      return match[0] + '****' + match.slice(at);
    }
    const head = s.keepFirst;
    const tail = s.keepLast;
    const middleLen = match.length - head - tail;
    if (middleLen <= 0) return match;
    const maskLen = s.maskLen > 0 ? s.maskLen : middleLen;
    return match.slice(0, head) + maskChar.repeat(maskLen) + match.slice(match.length - tail);
  }
}

// Builtin PII rules, in core priority order (longer digit runs first so an
// 18-digit id card is never partially eaten by the 11-digit phone rule).
// Left boundaries use a capture group instead of lookbehind for miniprogram
// compatibility; replacer re-emits the prefix untouched.
const BUILTIN_RULES = [
  Rule.builtin('id_card', '(^|[^0-9Xx])([0-9]{17}[0-9Xx])(?![0-9Xx])', { keepFirst: 6, keepLast: 4 }),
  Rule.builtin('bank_card', '(^|[^0-9])([0-9]{16,19})(?![0-9])', { keepFirst: 6, keepLast: 5 }),
  Rule.builtin('phone', '(^|[^0-9])(1[3-9][0-9]{9})(?![0-9])', { keepFirst: 3, keepLast: 4 }),
  // Email has no left-boundary capture group — the match itself is the payload.
  new Rule('email', { source: '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}' }, { preserveDomain: true }),
  Rule.builtin('ip', '(^|[^0-9.])([0-9]{1,3}\\.[0-9]{1,3}\\.[0-9]{1,3}\\.[0-9]{1,3})(?![0-9.])', { maskDigitsOnly: true }),
];

function applyRule(rule, ...args) {
  // String.replace passes (match, p1, p2, ..., offset, string) for capture
  // groups. Group-carrying builtin rules put the prefix in group 1 and the
  // payload in group 2; custom/user rules have no groups.
  const match = args[0];
  if (rule.strategy && rule.strategy._captures) {
    return args[1] + rule.apply(args[2]);
  }
  return rule.apply(match);
}

export class LiteEngine {
  constructor(configJson) {
    this._denylist = null;
    this._valueMask = DEFAULT_VALUE_MASK;
    this._maxDepth = DEFAULT_MAX_DEPTH;
    if (configJson == null || configJson === '') {
      this._contentRules = BUILTIN_RULES;
      return;
    }
    const cfg = JSON.parse(configJson);
    if (cfg === null || typeof cfg !== 'object' || Array.isArray(cfg)) {
      throw new TypeError('config must be a JSON object');
    }
    const structured = cfg.structured;
    if (structured && typeof structured === 'object') {
      this._denylist = (structured.key_denylist || []).map((k) => String(k).toLowerCase());
      this._valueMask = structured.value_mask ?? DEFAULT_VALUE_MASK;
      this._maxDepth = structured.max_depth ?? DEFAULT_MAX_DEPTH;
    }
    const includeBuiltin = cfg.include_builtin ?? true;
    const rules = [];
    if (includeBuiltin) rules.push(...BUILTIN_RULES);
    for (const r of cfg.rules || []) {
      rules.push(new Rule(r.name || 'custom', r.pattern, {
        keepFirst: r.strategy?.keep_first ?? 0,
        keepLast: r.strategy?.keep_last ?? 0,
        maskChar: r.strategy?.mask_char ?? '*',
        maskLen: r.strategy?.mask_len ?? 0,
      }));
    }
    this._contentRules = rules;
  }

  mask(text) {
    let out = text;
    for (const rule of this._contentRules) {
      out = out.replace(rule.pattern, (...args) => applyRule(rule, ...args));
    }
    return out;
  }

  maskBatch(texts) {
    return texts.map((t) => this.mask(t));
  }

  maskJson(json) {
    if (this._denylist == null) {
      throw new Error('engine has no structured config');
    }
    let parsed;
    try {
      parsed = JSON.parse(json);
    } catch (e) {
      throw new SyntaxError('invalid JSON input: ' + e.message);
    }
    return JSON.stringify(LiteEngine._sortKeys(this._maskNode(parsed, 0)));
  }

  _maskNode(value, depth) {
    if (depth > this._maxDepth) return value;
    if (Array.isArray(value)) {
      return value.map((v) => this._maskNode(v, depth + 1));
    }
    if (value !== null && typeof value === 'object') {
      const out = {};
      for (const [k, v] of Object.entries(value)) {
        if (this._denylist.includes(k.toLowerCase())) {
          out[k] = this._valueMask;
        } else {
          out[k] = this._maskNode(v, depth + 1);
        }
      }
      return out;
    }
    return value;
  }

  // Recursively sort object keys — serde_json's default map ordering.
  static _sortKeys(value) {
    if (Array.isArray(value)) {
      return value.map((v) => LiteEngine._sortKeys(v));
    }
    if (value !== null && typeof value === 'object') {
      const out = {};
      for (const k of Object.keys(value).sort()) {
        out[k] = LiteEngine._sortKeys(value[k]);
      }
      return out;
    }
    return value;
  }
}

export default LiteEngine;
