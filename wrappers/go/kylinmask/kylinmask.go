// Package kylinmask provides a Go SDK for the KylinMask text-masking engine.
//
// It is a thin cgo wrapper over libkylinmask (C-FFI). No masking logic lives
// here. Build the core first (`cargo build --release`) so target/release holds
// libkylinmask.{so,dylib,dll}, then `go build` / `go test`.
package kylinmask

/*
#cgo CFLAGS: -I${SRCDIR}/../../core/include
#cgo LDFLAGS: -L${SRCDIR}/../../target/release -lkylinmask
#include <stdlib.h>
#include "kylinmask.h"
*/
import "C"

import (
	"errors"
	"unsafe"
)

// Version returns the engine library version.
func Version() string {
	return C.GoString(C.kylinmask_version())
}

// Engine is a handle to a masking engine.
type Engine struct {
	ptr *C.KylinMaskEngine
}

// New creates an engine. Pass an empty string for the built-in default rules.
func New(jsonConfig string) (*Engine, error) {
	var cj *C.char
	if jsonConfig != "" {
		cj = C.CString(jsonConfig)
		defer C.free(unsafe.Pointer(cj))
	}
	e := C.kylinmask_create(cj)
	if e == nil {
		return nil, errors.New("kylinmask: invalid config")
	}
	return &Engine{ptr: e}, nil
}

// Destroy releases the engine. Call when done.
func (e *Engine) Destroy() {
	if e.ptr != nil {
		C.kylinmask_destroy(e.ptr)
		e.ptr = nil
	}
}

// Mask masks a single string.
func (e *Engine) Mask(text string) (string, error) {
	ct := C.CString(text)
	defer C.free(unsafe.Pointer(ct))
	out := C.kylinmask_mask_text(e.ptr, ct)
	if out == nil {
		return "", errors.New("kylinmask: mask failed")
	}
	s := C.GoString(out)
	C.kylinmask_free_string(out)
	return s, nil
}

// MaskJson performs structured (key-based) masking of a JSON string.
// Requires an engine created with a structured config (e.g. the `logger-v1`
// deny-list profile); returns an error when the engine has no structured
// config or the input is not valid JSON. The result is a new heap string
// freed through the library (never C.free).
func (e *Engine) MaskJson(json string) (string, error) {
	cj := C.CString(json)
	defer C.free(unsafe.Pointer(cj))
	out := C.kylinmask_mask_json(e.ptr, cj)
	if out == nil {
		return "", errors.New("kylinmask: mask_json failed (no structured config or invalid JSON)")
	}
	s := C.GoString(out)
	C.kylinmask_free_string(out)
	return s, nil
}

// MaskBatch masks a batch of strings.
func (e *Engine) MaskBatch(texts []string) ([]string, error) {
	n := len(texts)
	cptr := make([]*C.char, n)
	defer func() {
		for _, p := range cptr {
			C.free(unsafe.Pointer(p))
		}
	}()
	for i, t := range texts {
		cptr[i] = C.CString(t)
	}
	var carr *C.char
	if n > 0 {
		carr = &cptr[0]
	}
	arr := C.kylinmask_mask_batch(e.ptr, (**C.char)(unsafe.Pointer(carr)), C.size_t(n))
	out := make([]string, 0, n)
	for i := 0; i < int(arr.len); i++ {
		p := *(**C.char)(unsafe.Pointer(uintptr(unsafe.Pointer(arr.data)) + uintptr(i)*unsafe.Sizeof(arr.data)))
		if p != nil {
			out = append(out, C.GoString(p))
		} else {
			out = append(out, "")
		}
	}
	C.kylinmask_free_string_array(&arr)
	return out, nil
}

// Stream is a chunked streaming masker.
type Stream struct {
	ptr *C.KylinMaskStream
}

// Stream starts a streaming session.
func (e *Engine) Stream() (*Stream, error) {
	s := C.kylinmask_stream_create(e.ptr)
	if s == nil {
		return nil, errors.New("kylinmask: failed to create stream")
	}
	return &Stream{ptr: s}, nil
}

// Push feeds a chunk; returns the masked prefix safe to emit now.
func (s *Stream) Push(chunk string) (string, error) {
	b := []byte(chunk)
	var out *C.char
	if len(b) > 0 {
		out = C.kylinmask_stream_push(s.ptr, (*C.char)(unsafe.Pointer(&b[0])), C.size_t(len(b)))
	} else {
		out = C.kylinmask_stream_push(s.ptr, nil, 0)
	}
	if out == nil {
		return "", errors.New("kylinmask: stream push failed")
	}
	r := C.GoString(out)
	C.kylinmask_free_string(out)
	return r, nil
}

// Finish flushes remaining buffered text.
func (s *Stream) Finish() (string, error) {
	out := C.kylinmask_stream_finish(s.ptr)
	if out == nil {
		return "", errors.New("kylinmask: stream finish failed")
	}
	r := C.GoString(out)
	C.kylinmask_free_string(out)
	return r, nil
}

// Destroy releases the stream.
func (s *Stream) Destroy() {
	if s.ptr != nil {
		C.kylinmask_stream_destroy(s.ptr)
		s.ptr = nil
	}
}

// Stats returns hit counts per rule.
func (e *Engine) Stats() (map[string]uint64, uint64, error) {
	st := C.kylinmask_stats(e.ptr)
	defer C.kylinmask_free_stats(&st)
	rules := make(map[string]uint64)
	for i := 0; i < int(st.rule_count); i++ {
		name := C.GoString((*[1 << 30]*C.char)(unsafe.Pointer(st.names))[i])
		count := (**[1 << 30]C.uint64_t)(unsafe.Pointer(st.counts))[i]
		rules[name] = uint64(count)
	}
	return rules, uint64(st.total), nil
}
