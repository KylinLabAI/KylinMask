//go:build kylinmask_conformance

// conformance_runner — fixture-driven conformance for the Go entry point,
// driven by test/tools/conformance.py (the single offline conformance gate).
//
// Gated behind the `kylinmask_conformance` build tag so the published Go
// source package (which ships this tree) stays `go build ./...`-clean: the
// raw C-ABI includes resolve only against the core's staged headers, which
// consumers of the package alone do not have. The orchestrator runs it with
// `go run -tags kylinmask_conformance ./tool/conformance_runner`.
//
// Reads test/fixtures/cases.json and prints ONE JSON array with one entry per
// case, in fixture order: mask/batch/stream/stats/json produce the operation's
// result; the `error` kind produces "code=<N>" read from the raw C-ABI `err`
// out-param (deliberately not part of the public Go API — see rawabi.go, and
// package kylinmask's unexported helpers cannot be reached from this package).
// A case whose kind the surface cannot perform prints null (the orchestrator
// turns a null into an explicit, counted SKIP only for declared capability
// gaps — never a silent pass).
//
// Run from wrappers/go:
//
//	go run -tags kylinmask_conformance ./tool/conformance_runner <cases.json>
//
// The cgo env (CGO_CFLAGS/CGO_LDFLAGS + DYLD/LD path) is wired by
// scripts/local.py lib_env() so this links and loads the staged core.
package main

import (
	"encoding/json"
	"fmt"
	"os"

	kylinmask "ai.kylinlab/kylinmask/kylinmask"
)

/*
#include <stdlib.h>
#include "kylinmask.h"
*/
import "C"

import "unsafe"

// rawCreate mirrors kylinmask_create and returns the numeric err out-param.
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

// rawMaskJSONError runs kylinmask_mask_json on an existing engine and returns
// the numeric err code (the op is expected to fail for `error` cases).
func rawMaskJSONError(h *C.KylinMaskEngine, input string) int {
	cp := C.CString(input)
	defer C.free(unsafe.Pointer(cp))
	var errCode C.int = -1
	out := C.kylinmask_mask_json(h, cp, C.size_t(len(input)), &errCode)
	if out != nil {
		C.kylinmask_free_string(out)
	}
	return int(errCode)
}

func rawDestroy(h *C.KylinMaskEngine) {
	if h != nil {
		C.kylinmask_destroy(h)
	}
}

// newEngine builds a public-API Engine for one case (nil config = default).
func newEngine(config interface{}) (*kylinmask.Engine, error) {
	if config == nil {
		return kylinmask.New("")
	}
	b, err := json.Marshal(config)
	if err != nil {
		return nil, err
	}
	return kylinmask.New(string(b))
}

func maskJSONConfig(config interface{}) (string, error) {
	if config == nil {
		return "", nil
	}
	b, err := json.Marshal(config)
	if err != nil {
		return "", err
	}
	return string(b), nil
}

func runCase(c map[string]interface{}) interface{} {
	kind := "mask"
	if k, ok := c["kind"].(string); ok {
		kind = k
	}
	str := func(v interface{}) string {
		s, _ := v.(string)
		return s
	}

	switch kind {
	case "mask":
		eng, err := newEngine(c["config"])
		if err != nil {
			return nil
		}
		defer eng.Close()
		out, err := eng.Mask(str(c["input"]))
		if err != nil {
			return nil
		}
		return out

	case "batch":
		eng, err := newEngine(c["config"])
		if err != nil {
			return nil
		}
		defer eng.Close()
		raw, _ := c["inputs"].([]interface{})
		texts := make([]string, 0, len(raw))
		for _, t := range raw {
			texts = append(texts, str(t))
		}
		out, err := eng.MaskBatch(texts)
		if err != nil {
			return nil
		}
		return out

	case "stream":
		eng, err := newEngine(c["config"])
		if err != nil {
			return nil
		}
		defer eng.Close()
		s, err := eng.Stream()
		if err != nil {
			return nil
		}
		defer s.Close()
		acc := ""
		raw, _ := c["chunks"].([]interface{})
		for _, ch := range raw {
			out, err := s.Push(str(ch))
			if err != nil {
				return nil
			}
			acc += out
		}
		fin, err := s.Finish()
		if err != nil {
			return nil
		}
		return acc + fin

	case "stats":
		eng, err := newEngine(c["config"])
		if err != nil {
			return nil
		}
		defer eng.Close()
		raw, _ := c["inputs"].([]interface{})
		for _, t := range raw {
			if _, err := eng.Mask(str(t)); err != nil {
				return nil
			}
		}
		st, err := eng.Stats()
		if err != nil {
			return nil
		}
		// encoding/json sorts map keys, so the object is deterministic.
		return map[string]interface{}{"total": st.Total, "rules": st.Rules}

	case "json":
		eng, err := newEngine(c["config"])
		if err != nil {
			return nil
		}
		defer eng.Close()
		out, err := eng.MaskJSON(str(c["input"]))
		if err != nil {
			return nil
		}
		return out

	case "error":
		// Raw C-ABI view: the op must fail with the fixture's numeric code.
		if op, _ := c["op"].(string); op == "create" {
			payload := str(c["config_raw"])
			if payload == "" {
				payload, _ = maskJSONConfig(c["config"])
			}
			h, code := rawCreate(payload)
			if h != nil {
				// An engine was created where the case expects a failure.
				rawDestroy(h)
				return nil
			}
			return fmt.Sprintf("code=%d", code)
		}
		// mask_json: the engine must create fine; the mask_json op must fail.
		cfg, _ := maskJSONConfig(c["config"])
		engHandle, _ := rawCreate(cfg)
		if engHandle == nil {
			return nil // create failed unexpectedly — nothing to compare
		}
		defer rawDestroy(engHandle)
		return fmt.Sprintf("code=%d", rawMaskJSONError(engHandle, str(c["input"])))
	}
	return nil
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: conformance_runner <cases.json>")
		os.Exit(2)
	}
	data, err := os.ReadFile(os.Args[1])
	if err != nil {
		fmt.Fprintln(os.Stderr, "read fixtures:", err)
		os.Exit(2)
	}
	var fixture struct {
		Cases []map[string]interface{} `json:"cases"`
	}
	if err := json.Unmarshal(data, &fixture); err != nil {
		fmt.Fprintln(os.Stderr, "parse fixtures:", err)
		os.Exit(2)
	}
	out := make([]interface{}, 0, len(fixture.Cases))
	for _, c := range fixture.Cases {
		out = append(out, runCase(c))
	}
	enc, err := json.Marshal(out)
	if err != nil {
		fmt.Fprintln(os.Stderr, "encode outputs:", err)
		os.Exit(2)
	}
	fmt.Println(string(enc))
}
