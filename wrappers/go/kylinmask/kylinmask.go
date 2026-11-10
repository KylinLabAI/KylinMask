// Package kylinmask provides a Go wrapper over the KylinMask C-ABI core.
//
// All computation lives in core; this package is pure glue. Build tags select
// the platform library under cgo.
package kylinmask

/*
// Paths match the ASSEMBLED version directory (layered model / A′): this binding
// is published at <version>/go/, the core slice for THIS host is assembled at
// <version>/lib/<slug>/ and the headers at <version>/include — both ../.. from
// ${SRCDIR}. The per-GOOS/GOARCH directives pick that host's slice; the flat
// -L${SRCDIR}/../../lib line remains as a fallback for a legacy bundled layout.
// In-repo builds are driven by scripts/local.py, which overrides both via
// CGO_CFLAGS/CGO_LDFLAGS pointing into build/<platform>/release/stage: build/ is
// the only artifact root (OutputFolder §9), there is no target/.
#cgo CFLAGS: -I${SRCDIR}/../../include
#cgo darwin,arm64 LDFLAGS: -L${SRCDIR}/../../lib/darwin-arm64 -lkylinmask
#cgo darwin,amd64 LDFLAGS: -L${SRCDIR}/../../lib/darwin-x64 -lkylinmask
#cgo linux,amd64 LDFLAGS: -L${SRCDIR}/../../lib/linux-x64 -lkylinmask
#cgo linux,arm64 LDFLAGS: -L${SRCDIR}/../../lib/linux-arm64 -lkylinmask
#cgo windows,amd64 LDFLAGS: -L${SRCDIR}/../../lib/windows-x64 -lkylinmask.dll
#cgo android,arm64 LDFLAGS: -L${SRCDIR}/../../lib/android-arm64 -lkylinmask
// Windows links the DLL import library (`kylinmask.dll.lib`): pulling the
// staticlib into a mingw consumer would drag in MSVC's CRT/SDK symbols.
#cgo !windows LDFLAGS: -L${SRCDIR}/../../lib -lkylinmask
// POSIX-only system libs; mingw-w64 has no libdl (dlopen lives in the CRT).
#cgo !windows LDFLAGS: -lpthread -ldl -lm
#cgo windows LDFLAGS: -lpthread -lm
#include <stdlib.h>
#include "kylinmask.h"
*/
import "C"
import (
	"errors"
	"unsafe"
)

// KylinMaskError wraps a core-side failure and its (optional) detail message.
type KylinMaskError struct {
	Msg string
}

func (e *KylinMaskError) Error() string { return e.Msg }

// lastError fetches the thread-local detail from the core for richer messages.
func lastError() string {
	return C.GoString(C.kylinmask_last_error())
}

// Engine is a handle to a configured masking engine.
type Engine struct {
	ptr *C.KylinMaskEngine
}

// New creates an engine. An empty config selects the built-in default.
func New(jsonConfig string) (*Engine, error) {
	var cj *C.char
	var cjLen C.size_t
	if jsonConfig != "" {
		cj = C.CString(jsonConfig)
		defer C.free(unsafe.Pointer(cj))
		cjLen = C.size_t(len(jsonConfig))
	}
	e := C.kylinmask_create(cj, cjLen, nil)
	if e == nil {
		return nil, &KylinMaskError{"invalid KylinMask config: " + lastError()}
	}
	return &Engine{ptr: e}, nil
}

// Close releases the engine. Call when done.
func (e *Engine) Close() {
	if e.ptr != nil {
		C.kylinmask_destroy(e.ptr)
		e.ptr = nil
	}
}

// Mask masks a single text string.
func (e *Engine) Mask(text string) (string, error) {
	ct := C.CString(text)
	defer C.free(unsafe.Pointer(ct))
	out := C.kylinmask_mask_text(e.ptr, ct, C.size_t(len(text)), nil)
	if out == nil {
		return "", &KylinMaskError{"mask failed: " + lastError()}
	}
	defer C.kylinmask_free_string(out)
	return C.GoString(out), nil
}

// MaskJSON performs structured (key-based) masking. A nil/empty result with an
// error means no structured config (unsupported) or invalid JSON.
func (e *Engine) MaskJSON(json string) (string, error) {
	cj := C.CString(json)
	defer C.free(unsafe.Pointer(cj))
	out := C.kylinmask_mask_json(e.ptr, cj, C.size_t(len(json)), nil)
	if out == nil {
		return "", &KylinMaskError{"mask_json failed (no structured config or invalid JSON): " + lastError()}
	}
	defer C.kylinmask_free_string(out)
	return C.GoString(out), nil
}

// MaskBatch masks many strings in one call.
func (e *Engine) MaskBatch(texts []string) ([]string, error) {
	n := len(texts)
	if n == 0 {
		// Nothing to mask; `&cstrs[0]` would index an empty slice.
		return []string{}, nil
	}
	cstrs := make([]*C.char, n)
	lens := make([]C.size_t, n)
	for i, t := range texts {
		cstrs[i] = C.CString(t)
		// The C-ABI takes explicit BYTE lengths (lens is required; the former
		// NUL-terminated fallback was removed with TODO-013) — Go strings may
		// embed NUL, so strlen semantics would silently truncate.
		lens[i] = C.size_t(len(t))
	}
	defer func() {
		for _, c := range cstrs {
			C.free(unsafe.Pointer(c))
		}
	}()
	res := C.kylinmask_mask_batch(e.ptr, (**C.char)(unsafe.Pointer(&cstrs[0])), &lens[0], C.size_t(n), nil)
	if res.data == nil {
		return nil, errors.New("mask_batch failed: " + lastError())
	}
	defer C.kylinmask_free_string_array(&res)
	out := make([]string, res.len)
	for i := 0; i < int(res.len); i++ {
		p := (*(*[1 << 28]*C.char)(unsafe.Pointer(res.data)))[i]
		if p != nil {
			out[i] = C.GoString(p)
		}
	}
	return out, nil
}

// Stream is a streaming masker bound to an engine.
type Stream struct {
	ptr *C.KylinMaskStream
}

// Stream creates a streaming masker.
func (e *Engine) Stream() (*Stream, error) {
	s := C.kylinmask_stream_create(e.ptr, nil)
	if s == nil {
		return nil, &KylinMaskError{"failed to create stream: " + lastError()}
	}
	return &Stream{ptr: s}, nil
}

// Push feeds a chunk and returns the masked prefix safe to emit now.
func (s *Stream) Push(chunk string) (string, error) {
	cc := C.CString(chunk)
	defer C.free(unsafe.Pointer(cc))
	out := C.kylinmask_stream_push(s.ptr, cc, C.size_t(len(chunk)))
	if out == nil {
		return "", &KylinMaskError{"stream push failed: " + lastError()}
	}
	defer C.kylinmask_free_string(out)
	return C.GoString(out), nil
}

// Finish returns any remaining buffered masked text.
func (s *Stream) Finish() (string, error) {
	out := C.kylinmask_stream_finish(s.ptr)
	if out == nil {
		return "", &KylinMaskError{"stream finish failed: " + lastError()}
	}
	defer C.kylinmask_free_string(out)
	return C.GoString(out), nil
}

// Close releases the stream.
func (s *Stream) Close() {
	if s.ptr != nil {
		C.kylinmask_stream_destroy(s.ptr)
		s.ptr = nil
	}
}

// Stats holds hit counts per rule.
type Stats struct {
	Total uint64
	Rules map[string]uint64
}

// Stats reads the current hit statistics snapshot.
func (e *Engine) Stats() (*Stats, error) {
	st := C.kylinmask_stats(e.ptr)
	defer C.kylinmask_free_stats(&st)
	if st.rule_count == 0 {
		return &Stats{Rules: map[string]uint64{}}, nil
	}
	rules := make(map[string]uint64, st.rule_count)
	for i := 0; i < int(st.rule_count); i++ {
		name := C.GoString((*(*[1 << 20]*C.char)(unsafe.Pointer(st.names)))[i])
		count := (*(*[1 << 20]C.uint64_t)(unsafe.Pointer(st.counts)))[i]
		rules[name] = uint64(count)
	}
	return &Stats{Total: uint64(st.total), Rules: rules}, nil
}

// Version returns the core library version string.
func Version() string {
	return C.GoString(C.kylinmask_version())
}
