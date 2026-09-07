"""
KylinMask — Python SDK (ctypes binding over the C-FFI core).

Pure glue layer: loads libkylinmask and exposes a safe, Pythonic API.
No masking logic lives here.

Quick start
-----------
    from kylinmask import Engine
    eng = Engine()
    eng.mask("call 13812345678 or me@a.com")
    # -> "call 138****5678 or m****@a.com"

    # structured (key-based) JSON masking needs a config with `structured`
    with open("configs/profiles/logger-v1.json", encoding="utf-8") as f:
        log = Engine(f.read())
    log.mask_json('{"token":"abc"}')
    # -> '{"token":"***"}'
    # NOTE: logger-v1 sets "include_builtin": false, so log.mask() does not
    # apply content rules — only key-based (structured) masking is active.
"""
from __future__ import annotations

import ctypes
import os
from ctypes import c_char_p, c_void_p, c_size_t, c_uint64, POINTER, Structure
from typing import Iterable, List, Optional

__version__ = "1.2.0"

_LIB_NAME = "libkylinmask"


def _find_library() -> str:
    env = os.environ.get("KYLINMASK_LIB")
    if env:
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    # Cargo emits `libkylinmask.*` on Unix but `kylinmask.*` on Windows
    # (no `lib` prefix) — accept both.
    names = (_LIB_NAME, "kylinmask")
    candidates = []
    for sub in ("../../../target/release", "../../../target/debug", "."):
        base = os.path.abspath(os.path.join(here, sub))
        for name in names:
            for ext in (".dylib", ".so", ".dll"):
                candidates.append(os.path.join(base, name + ext))
    candidates.append(_LIB_NAME)
    for c in candidates:
        if c and os.path.exists(c):
            return c
    raise RuntimeError(
        "libkylinmask shared library not found. Set KYLINMASK_LIB to its path, "
        "or build with `cargo build --release`."
    )


_lib = ctypes.CDLL(_find_library())


class _StringArray(Structure):
    _fields_ = [("data", POINTER(c_char_p)), ("len", c_size_t)]


class _Stats(Structure):
    _fields_ = [
        ("total", c_uint64),
        ("rule_count", c_size_t),
        ("names", POINTER(c_char_p)),
        ("counts", POINTER(c_uint64)),
    ]


# ---- FFI prototypes ----
# Allocator-returning functions use c_void_p so we own the raw pointer and
# free it explicitly; string-returning helpers are read via cast.
_lib.kylinmask_version.restype = c_char_p
_lib.kylinmask_default_config.restype = c_void_p
_lib.kylinmask_create.argtypes = [c_char_p]
_lib.kylinmask_create.restype = c_void_p
_lib.kylinmask_destroy.argtypes = [c_void_p]
_lib.kylinmask_mask_text.argtypes = [c_void_p, c_char_p]
_lib.kylinmask_mask_text.restype = c_void_p
_lib.kylinmask_mask_json.argtypes = [c_void_p, c_char_p]
_lib.kylinmask_mask_json.restype = c_void_p
_lib.kylinmask_free_string.argtypes = [c_void_p]
_lib.kylinmask_mask_batch.argtypes = [c_void_p, POINTER(c_char_p), c_size_t]
_lib.kylinmask_mask_batch.restype = _StringArray
_lib.kylinmask_free_string_array.argtypes = [POINTER(_StringArray)]
_lib.kylinmask_stream_create.argtypes = [c_void_p]
_lib.kylinmask_stream_create.restype = c_void_p
_lib.kylinmask_stream_push.argtypes = [c_void_p, c_char_p, c_size_t]
_lib.kylinmask_stream_push.restype = c_void_p
_lib.kylinmask_stream_finish.argtypes = [c_void_p]
_lib.kylinmask_stream_finish.restype = c_void_p
_lib.kylinmask_stream_destroy.argtypes = [c_void_p]
_lib.kylinmask_stats.argtypes = [c_void_p]
_lib.kylinmask_stats.restype = _Stats
_lib.kylinmask_free_stats.argtypes = [POINTER(_Stats)]


def _to_str(ptr) -> str:
    if not ptr:
        return ""
    raw = ctypes.cast(ptr, c_char_p)
    s = raw.value.decode("utf-8") if raw.value is not None else ""
    _lib.kylinmask_free_string(ptr)
    return s


def version() -> str:
    return _lib.kylinmask_version().decode("utf-8")


def default_config() -> str:
    return _to_str(_lib.kylinmask_default_config())


class Stream:
    """Chunked streaming masker."""

    def __init__(self, engine: "Engine"):
        self._h = _lib.kylinmask_stream_create(engine._handle)
        if not self._h:
            raise RuntimeError("failed to create stream")

    def push(self, chunk) -> str:
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        buf = ctypes.create_string_buffer(chunk, len(chunk) + 1)
        return _to_str(_lib.kylinmask_stream_push(self._h, buf, len(chunk)))

    def finish(self) -> str:
        return _to_str(_lib.kylinmask_stream_finish(self._h))

    def __del__(self):
        if getattr(self, "_h", None):
            _lib.kylinmask_stream_destroy(self._h)
            self._h = None


class Engine:
    """The masking engine."""

    def __init__(self, json_config: Optional[str] = None):
        cfg = json_config.encode("utf-8") if json_config else None
        self._handle = _lib.kylinmask_create(cfg)
        if not self._handle:
            raise ValueError("invalid KylinMask config")

    def mask(self, text: str) -> str:
        b = text.encode("utf-8")
        return _to_str(_lib.kylinmask_mask_text(self._handle, b))

    def mask_json(self, json_str: str) -> str:
        """Structured (key-based) masking of a JSON string.

        Requires an engine created with a structured config (e.g. the
        `logger-v1` profile). Raises RuntimeError when the engine has no
        structured config or the input is not valid JSON — the FFI reports
        both cases as NULL, so the input is never echoed back unmasked.
        The output is re-serialized with recursively sorted keys, making it
        byte-identical across every language SDK.
        """
        b = json_str.encode("utf-8")
        ptr = _lib.kylinmask_mask_json(self._handle, b)
        if not ptr:
            raise RuntimeError(
                "KylinMask: mask_json failed (no structured config or invalid JSON)"
            )
        return _to_str(ptr)

    def mask_batch(self, texts: Iterable[str]) -> List[str]:
        items = [t.encode("utf-8") for t in texts]
        arr = (c_char_p * len(items))(*items)
        res = _lib.kylinmask_mask_batch(self._handle, arr, len(items))
        out: List[str] = []
        for i in range(res.len):
            p = res.data[i]
            out.append(p.decode("utf-8") if p else "")
        _lib.kylinmask_free_string_array(ctypes.byref(res))
        return out

    def stream(self) -> Stream:
        return Stream(self)

    def stats(self) -> dict:
        s = _lib.kylinmask_stats(self._handle)
        rules = {}
        for i in range(s.rule_count):
            name = s.names[i].decode("utf-8") if s.names[i] else ""
            rules[name] = int(s.counts[i])
        _lib.kylinmask_free_stats(ctypes.byref(s))
        return {"total": int(s.total), "rules": rules}

    def __del__(self):
        if getattr(self, "_handle", None):
            _lib.kylinmask_destroy(self._handle)
            self._handle = None
