package kylinmask

// rawabi.go — raw C-ABI helpers backing the `error` conformance cases
// (test/fixtures/cases.json): the numeric `err` out-param is deliberately not
// part of the public Go API (failures raise without a code), so the
// conformance test reads it directly here. cgo must live in a non-test file
// ("use of cgo in test ... not supported").

/*
#include <stdlib.h>
#include "kylinmask.h"
*/
import "C"
import "unsafe"

// rawCreate mirrors kylinmask_create: returns the raw engine handle (nil on
// failure) and the C-ABI err code.
func rawCreate(configJSON string) (*C.KylinMaskEngine, int) {
	var cp *C.char
	if configJSON != "" {
		cp = C.CString(configJSON)
		defer C.free(unsafe.Pointer(cp))
	}
	var errCode C.int = -1
	h := C.kylinmask_create(cp, C.size_t(len(configJSON)), &errCode)
	return h, int(errCode)
}

// rawDestroy releases a handle returned by rawCreate.
func rawDestroy(h *C.KylinMaskEngine) { C.kylinmask_destroy(h) }

// rawMaskJSONCode mirrors kylinmask_mask_json on a raw handle: returns the
// C-ABI err code (the core writes `err` only on failure, so a success leaves
// the caller's sentinel untouched — callers pre-set -1 and treat < 0 as
// "payload accepted").
func rawMaskJSONCode(h *C.KylinMaskEngine, input string) int {
	ci := C.CString(input)
	defer C.free(unsafe.Pointer(ci))
	var errCode C.int = -1
	if p := C.kylinmask_mask_json(h, ci, C.size_t(len(input)), &errCode); p != nil {
		C.kylinmask_free_string(p)
	}
	return int(errCode)
}
