"""
KylinMask Python binding (ctypes over the C-ABI core).

The `python-any` package is THIN: it ships only this binding, never the core.
The core is published as its own `<os>-<arch>` slice and the store assembles the
version directory, so at import we pick the core lib for the current runtime
target from app-owned bundle locations only:

  1. the wrapper package bundle: `<package>/native/<native-file>` (staged by
     `scripts/module_contract.py` during build/test)
  2. the ASSEMBLED version root: `<version>/lib/<platform>/<native-file>` — the
     wrapper sits at `<version>/python/`, so that is ../lib/<platform>/ from here

where `<platform>` is `<os>-<arch>` (e.g. `linux-x64`, `darwin-arm64`,
`windows-x64`, `android-arm64`). All public entry points are documented in API.md.

No module-location environment variable and no system library path is consulted.
A missing core binary is a hard OSError naming the module and the expected
bundle path — never a silent stale load or a pure-language substitute.
"""

import ctypes
import os
import platform

__all__ = ["KylinMaskError", "Engine", "version", "last_error", "default_config",
           "set_native_library_path"]

_LIB: ctypes.CDLL | None = None


def _platform_slug() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    if system == "windows":
        return f"windows-{arch}"
    if system == "darwin":
        return f"darwin-{arch}"  # iOS consumers use the darwin slice
    if system == "linux":
        # Linux also spans the Android / OHOS kernels — disambiguate by the
        # uname release string (python-on-android / on-ohos still reports Linux).
        rel = ""
        if hasattr(os, "uname"):
            rel = (os.uname().release or "").lower()
        if "android" in rel:
            return f"android-{arch}"
        if "ohos" in rel or "harmony" in rel:
            return f"ohos-{arch}"
        return f"linux-{arch}"
    return f"{system}-{arch}"


def _native_file_name(system: str) -> str:
    return {"windows": "kylinmask.dll", "darwin": "libkylinmask.dylib"}.get(
        system, "libkylinmask.so")


def _resolve_lib() -> ctypes.CDLL:
    here = os.path.dirname(os.path.abspath(__file__))
    system = platform.system().lower()
    name = _native_file_name(system)
    pkg_root = os.path.dirname(here)
    candidates = [
        os.path.join(here, "native", name),
        os.path.normpath(os.path.join(pkg_root, "..", "lib", _platform_slug(), name)),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return ctypes.CDLL(candidate)
    raise OSError(
        "kylinmask_unavailable: %s not found under the app bundle at %s; "
        "run `python3 scripts/build.py build` and retry" % (name, candidates[0]))


_LIB: ctypes.CDLL | None = None
_L: ctypes.CDLL | None = None


class KylinMaskStringArray(ctypes.Structure):
    _fields_ = [("data", ctypes.POINTER(ctypes.c_char_p)),
               ("len", ctypes.c_size_t)]


class KylinMaskStats(ctypes.Structure):
    _fields_ = [("total", ctypes.c_uint64),
                ("rule_count", ctypes.c_size_t),
                ("names", ctypes.POINTER(ctypes.c_char_p)),
                ("counts", ctypes.POINTER(ctypes.c_uint64))]


def _bind(lib: ctypes.CDLL) -> ctypes.CDLL:
    """Bind one resolved library handle to all public entry points."""
    global _LIB, _L
    _LIB = _L = lib

    _L.kylinmask_version.restype = ctypes.c_char_p
    _L.kylinmask_version.argtypes = []

    _L.kylinmask_last_error.restype = ctypes.c_char_p
    _L.kylinmask_last_error.argtypes = []

    _L.kylinmask_default_config.restype = ctypes.c_void_p
    _L.kylinmask_default_config.argtypes = []

    _L.kylinmask_create.restype = ctypes.c_void_p
    _L.kylinmask_create.argtypes = [ctypes.c_char_p, ctypes.c_size_t,
                                    ctypes.POINTER(ctypes.c_int)]

    _L.kylinmask_destroy.restype = None
    _L.kylinmask_destroy.argtypes = [ctypes.c_void_p]

    _L.kylinmask_mask_text.restype = ctypes.c_void_p
    _L.kylinmask_mask_text.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                       ctypes.c_size_t, ctypes.POINTER(ctypes.c_int)]

    _L.kylinmask_mask_json.restype = ctypes.c_void_p
    _L.kylinmask_mask_json.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                       ctypes.c_size_t, ctypes.POINTER(ctypes.c_int)]

    _L.kylinmask_free_string.restype = None
    _L.kylinmask_free_string.argtypes = [ctypes.c_void_p]

    _L.kylinmask_mask_batch.restype = KylinMaskStringArray
    _L.kylinmask_mask_batch.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_int),
    ]

    _L.kylinmask_free_string_array.restype = None
    _L.kylinmask_free_string_array.argtypes = [ctypes.c_void_p]

    _L.kylinmask_stream_create.restype = ctypes.c_void_p
    _L.kylinmask_stream_create.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]

    _L.kylinmask_stream_push.restype = ctypes.c_void_p
    _L.kylinmask_stream_push.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]

    _L.kylinmask_stream_finish.restype = ctypes.c_void_p
    _L.kylinmask_stream_finish.argtypes = [ctypes.c_void_p]

    _L.kylinmask_stream_destroy.restype = None
    _L.kylinmask_stream_destroy.argtypes = [ctypes.c_void_p]

    _L.kylinmask_stats.restype = KylinMaskStats
    _L.kylinmask_stats.argtypes = [ctypes.c_void_p]

    _L.kylinmask_free_stats.restype = None
    _L.kylinmask_free_stats.argtypes = [ctypes.c_void_p]
    return lib


def set_native_library_path(path: str) -> ctypes.CDLL:
    """Diagnostic hook: bind an explicit library path for one-off tooling.

    Normal resolution never reads an environment variable. This hook exists so
    a harness can verify a specific binary (e.g. E2E-34) without changing the
    process environment or the installed bundle.
    """
    if not os.path.isfile(path):
        raise OSError("kylinmask_unavailable: %s not found" % path)
    return _bind(ctypes.CDLL(path))


_bind(_resolve_lib())


class KylinMaskError(RuntimeError):
    """Raised on any core-side failure (bad config, invalid JSON, etc)."""


def version() -> str:
    return _L.kylinmask_version().decode("utf-8")


def last_error() -> str:
    p = _L.kylinmask_last_error()
    return p.decode("utf-8") if p else ""


def default_config() -> str:
    p = _L.kylinmask_default_config()
    if not p:
        raise KylinMaskError("failed to read default config")
    try:
        return ctypes.cast(p, ctypes.c_char_p).value.decode("utf-8")
    finally:
        _L.kylinmask_free_string(p)


def _to_str(ptr: int, free: bool = True) -> str:
    if not ptr:
        return ""
    s = ctypes.cast(ptr, ctypes.c_char_p).value.decode("utf-8")
    if free:
        _L.kylinmask_free_string(ptr)
    return s


class Engine:
    def __init__(self, json_config: str | None = None):
        cfg = json_config.encode("utf-8") if json_config else None
        self._handle = _L.kylinmask_create(cfg, 0 if cfg is None else len(cfg), None)
        if not self._handle:
            raise KylinMaskError("invalid KylinMask config: " + last_error())

    def __del__(self):
        if getattr(self, "_handle", None):
            _L.kylinmask_destroy(self._handle)
            self._handle = None

    def mask(self, text: str) -> str:
        b = text.encode("utf-8")
        ptr = _L.kylinmask_mask_text(self._handle, b, len(b), None)
        if not ptr:
            raise KylinMaskError("mask failed: " + last_error())
        return _to_str(ptr)

    def mask_json(self, json_str: str) -> str:
        b = json_str.encode("utf-8")
        ptr = _L.kylinmask_mask_json(self._handle, b, len(b), None)
        if not ptr:
            raise KylinMaskError(
                "mask_json failed (no structured config or invalid JSON): " + last_error())
        return _to_str(ptr)

    def mask_batch(self, texts) -> list[str]:
        items = [t.encode("utf-8") for t in texts]
        arr = (ctypes.c_char_p * len(items))(*items)
        # `lens` is REQUIRED by the C-ABI (byte lengths; no NUL-terminated
        # fallback) — Python str may embed NUL after UTF-8 encoding.
        lens = (ctypes.c_size_t * len(items))(*(len(b) for b in items))
        res = _L.kylinmask_mask_batch(self._handle, arr, lens, len(items), None)
        out: list[str] = []
        if res.data:
            for i in range(res.len):
                p = res.data[i]
                out.append(p.decode("utf-8") if p else "")
            _L.kylinmask_free_string_array(ctypes.byref(res))
        return out

    def stream(self) -> "Stream":
        h = _L.kylinmask_stream_create(self._handle, None)
        if not h:
            raise KylinMaskError("failed to create stream: " + last_error())
        return Stream(h)

    def stats(self) -> dict:
        s = _L.kylinmask_stats(self._handle)
        rules = {}
        for i in range(s.rule_count):
            nm = s.names[i]
            nm_s = nm.decode("utf-8") if nm else ""
            rules[nm_s] = int(s.counts[i])
        _L.kylinmask_free_stats(ctypes.byref(s))
        return {"total": int(s.total), "rules": rules}

    def supports(self, feature: str) -> bool:
        if feature == "json":
            try:
                self.mask_json("{}")
                return True
            except Exception:
                return False
        return feature in ("text", "batch", "stream", "stats")


class Stream:
    def __init__(self, handle: int):
        self._h = handle

    def __del__(self):
        if getattr(self, "_h", None):
            _L.kylinmask_stream_destroy(self._h)
            self._h = None

    def push(self, chunk: str) -> str:
        b = chunk.encode("utf-8")
        ptr = _L.kylinmask_stream_push(self._h, b, len(b))
        return _to_str(ptr)

    def finish(self) -> str:
        ptr = _L.kylinmask_stream_finish(self._h)
        return _to_str(ptr)
