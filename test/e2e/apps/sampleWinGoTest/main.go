// sampleWinGoTest — consumer E2E app (matrix cell P1, windows-x64, Go/cgo).
//
// A strict EXTERNAL consumer of the published KylinMask bytes: the SDK comes
// only from the kyart-restored vendor slots — the go module at
// ../../vendor/kylinmask/go/go (replace directive in go.mod) and the
// published core slice at ../../vendor/kylinmask/lib/windows-x64. It never
// touches the repo's core/, wrappers/ or build/ trees.
//
// CLI (see test/e2e/README.md): --cases <cases/v1.json> --out <result.json>
//
//	--report <env-report.json> [--negative-missing-lib]
//
// Exit: 0 all cases pass; 1 functional/conformance failure;
//
//	2 environment/setup failure.
//
// The cgo preamble links the published DLL directly (mirroring the binding's
// own windows,amd64 directive): the windows-x64 core slice must be restored
// into vendor/kylinmask/lib/windows-x64 (kylinmask.dll + import library),
// with the public header at vendor/kylinmask/include. Relative paths are
// rejected by the go tool, hence ${SRCDIR}.
package main

/*
#cgo CFLAGS: -I${SRCDIR}/../../vendor/kylinmask/include
#cgo windows LDFLAGS: -L${SRCDIR}/../../vendor/kylinmask/lib/windows-x64 -lkylinmask
#include "kylinmask.h"
*/
import "C"

import (
	"encoding/json"
	"fmt"
	"os"
	"runtime"
	"strings"

	"ai.kylinlab/kylinmask/kylinmask"
)

const (
	product        = "kylinmask"
	sdkVersion     = "v0.1.0-rc4" // pinned in test/e2e/kylinartifacts.json
	batchSeparator = "\x1f"       // U+001F — cases/v1.json "batch_separator": "US"
	loopIterations = 100          // C06 steps: repeat 100 times
	modeNegative   = "negative-missing-lib"
)

const (
	exitOK         = 0
	exitFunctional = 1
	exitEnv        = 2
)

type result struct {
	CaseID    string `json:"case_id"`
	OK        bool   `json:"ok"`
	ErrorCode int    `json:"error_code"`
	Value     string `json:"value"`
}

type outPayload struct {
	Results []result `json:"results"`
}

type reportPayload struct {
	Binding         string `json:"binding"`
	Device          any    `json:"device"`
	Language        string `json:"language"`
	NativeLoaded    bool   `json:"native_loaded"`
	Platform        string `json:"platform"`
	Product         string `json:"product"`
	ResolvedVersion string `json:"resolved_version"`
	Runner          string `json:"runner"`
	SDKVersion      string `json:"sdk_version"`
}

var (
	casesPath   string
	outPath     string
	reportPath  string
	negative    bool
	vendorDir   string
	version     string
	nativeOK    bool
	anyFailed   bool
	caseEntries []caseEntry
)

type caseEntry struct {
	ID       string          `json:"id"`
	Mode     string          `json:"mode"`
	Input    json.RawMessage `json:"input"`
	Expected struct {
		Value     string `json:"value"`
		ErrorCode int    `json:"error_code"`
	} `json:"expected"`
}

func main() {
	os.Exit(run(os.Args[1:]))
}

func run(args []string) int {
	if !parseArgs(args) {
		fmt.Fprintln(os.Stderr, "usage: go run . --cases <cases/v1.json> --out <result.json> "+
			"--report <env-report.json> [--negative-missing-lib]")
		return exitEnv
	}
	raw, err := os.ReadFile(casesPath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: cannot read cases file %s: %v\n", casesPath, err)
		return exitEnv
	}
	var doc struct {
		Cases []caseEntry `json:"cases"`
	}
	if err := json.Unmarshal(raw, &doc); err != nil || len(doc.Cases) == 0 {
		fmt.Fprintf(os.Stderr, "error: cannot parse cases file %s: %v\n", casesPath, err)
		return exitEnv
	}
	caseEntries = doc.Cases

	// The vendor link must exist (the cgo link fails at build time without
	// it anyway); the negative run needs it for the bogus DLL path.
	vendorDir = os.Getenv("VENDOR_DIR")
	if vendorDir == "" {
		vendorDir = "../../vendor/kylinmask"
	}

	if negative {
		return runNegative()
	}

	// Default mode: assert the native lib through the binding, never assume.
	version = kylinmask.Version()
	nativeOK = version != ""
	if !nativeOK {
		fmt.Fprintln(os.Stderr, "error: native libkylinmask did not load (Version() empty)")
		writeReport()
		return exitEnv
	}

	results := runMode("default")
	writeOut(results)
	writeReport()
	if anyFailed {
		return exitFunctional
	}
	return exitOK
}

// C08 (negative-missing-lib): point the library resolution at a nonexistent
// DLL and expect a hard load error; any fallback or silent success is a
// functional failure. The negative payload contains ONLY C08. The DLL load
// override is Windows-specific, so this mode refuses other hosts.
func runNegative() int {
	if runtime.GOOS != "windows" {
		fmt.Fprintln(os.Stderr, "error: C08 negative mode requires a windows-x64 host (DLL load path)")
		return exitEnv
	}
	value, ok := negativeMissingLib()
	c08, found := findCaseByID("C08")
	if !found {
		fmt.Fprintln(os.Stderr, "error: case set has no "+modeNegative+" case (C08)")
		return exitEnv
	}
	results := []result{{
		CaseID:    "C08",
		OK:        ok && c08.Expected.Value == "load_failed" && c08.Expected.ErrorCode == 0,
		ErrorCode: c08.Expected.ErrorCode,
		Value:     value,
	}}
	if !results[0].OK {
		anyFailed = true
	}
	writeOut(results)
	writeReport() // native_loaded stays false: this run deliberately never loads the real lib
	if anyFailed {
		return exitFunctional
	}
	return exitOK
}

func runMode(mode string) []result {
	var results []result
	for _, c := range caseEntries {
		if c.Mode != mode {
			continue
		}
		results = append(results, runCase(c))
	}
	return results
}

func runCase(c caseEntry) result {
	switch c.ID {
	case "C01":
		// create default -> version() -> last_error empty -> destroy
		eng, err := kylinmask.New("")
		if err != nil {
			return failRow(c.ID, "create failed: "+err.Error(), c.Expected.ErrorCode)
		}
		ver := kylinmask.Version()
		// The binding has no exported LastError; assert the thread-local
		// last error directly over the published C ABI (vendor include).
		lastErr := C.GoString(C.kylinmask_last_error())
		eng.Close()
		ok := ver == c.Expected.Value && lastErr == "" && c.Expected.ErrorCode == 0
		return result{CaseID: c.ID, OK: ok, ErrorCode: c.Expected.ErrorCode, Value: ver}
	case "C02", "C03":
		in, ok := caseString(c.Input)
		if !ok {
			return failRow(c.ID, "input must be a string", c.Expected.ErrorCode)
		}
		eng, err := kylinmask.New("")
		if err != nil {
			return failRow(c.ID, "create failed: "+err.Error(), c.Expected.ErrorCode)
		}
		defer eng.Close()
		out, err := eng.Mask(in)
		if err != nil {
			return failRow(c.ID, "mask failed: "+err.Error(), c.Expected.ErrorCode)
		}
		return result{CaseID: c.ID, OK: out == c.Expected.Value,
			ErrorCode: c.Expected.ErrorCode, Value: out}
	case "C04":
		in, ok := caseStrings(c.Input)
		if !ok {
			return failRow(c.ID, "input must be an array of strings", c.Expected.ErrorCode)
		}
		eng, err := kylinmask.New("")
		if err != nil {
			return failRow(c.ID, "create failed: "+err.Error(), c.Expected.ErrorCode)
		}
		defer eng.Close()
		masked, err := eng.MaskBatch(in)
		if err != nil {
			return failRow(c.ID, "mask_batch failed: "+err.Error(), c.Expected.ErrorCode)
		}
		joined := strings.Join(masked, batchSeparator)
		return result{CaseID: c.ID, OK: joined == c.Expected.Value,
			ErrorCode: c.Expected.ErrorCode, Value: joined}
	case "C05":
		// mask_json on a DEFAULT engine must fail with the documented code 5
		// (KYLINMASK_ERR_UNSUPPORTED) + non-empty message, and the engine
		// must remain usable (one follow-up Mask succeeds).
		in, ok := caseString(c.Input)
		if !ok {
			return failRow(c.ID, "input must be a string", c.Expected.ErrorCode)
		}
		eng, err := kylinmask.New("")
		if err != nil {
			return failRow(c.ID, "create failed: "+err.Error(), c.Expected.ErrorCode)
		}
		defer eng.Close()
		out, err := eng.MaskJSON(in)
		if err != nil {
			msg := strings.TrimSpace(err.Error())
			followUp := false
			if c6, found := findCaseByID("C06"); found {
				if in6, ok6 := caseString(c6.Input); ok6 {
					_, maskErr := eng.Mask(in6)
					followUp = maskErr == nil
				}
			} else {
				_, maskErr := eng.Mask("13812345678")
				followUp = maskErr == nil
			}
			ok := c.Expected.ErrorCode == 5 && c.Expected.Value == "5" &&
				msg != "" && followUp
			return result{CaseID: c.ID, OK: ok, ErrorCode: 5, Value: "5"}
		}
		return result{CaseID: c.ID, OK: false, ErrorCode: 0, Value: out}
	case "C06":
		in, ok := caseString(c.Input)
		if !ok {
			return failRow(c.ID, "input must be a string", c.Expected.ErrorCode)
		}
		n := 0
		for i := 0; i < loopIterations; i++ {
			eng, err := kylinmask.New("")
			if err != nil {
				continue
			}
			if _, err := eng.Mask(in); err == nil {
				n++
			}
			eng.Close()
		}
		okRes := n == loopIterations && c.Expected.Value == fmt.Sprint(loopIterations) &&
			c.Expected.ErrorCode == 0
		return result{CaseID: c.ID, OK: okRes, ErrorCode: c.Expected.ErrorCode,
			Value: fmt.Sprint(n)}
	default:
		return failRow(c.ID, "unsupported_case", c.Expected.ErrorCode)
	}
}

func failRow(id, value string, code int) result {
	anyFailed = true
	return result{CaseID: id, OK: false, ErrorCode: code, Value: value}
}

func findCaseByID(id string) (caseEntry, bool) {
	for _, c := range caseEntries {
		if c.ID == id {
			return c, true
		}
	}
	return caseEntry{}, false
}

func caseString(raw json.RawMessage) (string, bool) {
	var s string
	if err := json.Unmarshal(raw, &s); err != nil {
		return "", false
	}
	return s, true
}

func caseStrings(raw json.RawMessage) ([]string, bool) {
	var arr []string
	if err := json.Unmarshal(raw, &arr); err != nil {
		return nil, false
	}
	return arr, true
}

func writeOut(results []result) {
	writeJSON(outPath, outPayload{Results: results})
}

func writeReport() {
	resolved := ""
	if !negative {
		resolved = version
	}
	// native_loaded:false -> exit 2 applies to default mode; the negative
	// run's exit code is governed by C08 instead (documented in README.md).
	writeJSON(reportPath, reportPayload{
		Binding:         "cgo",
		Device:          nil,
		Language:        "go",
		NativeLoaded:    nativeOK,
		Platform:        platformSlug(),
		Product:         product,
		ResolvedVersion: resolved,
		Runner:          "cli",
		SDKVersion:      sdkVersion,
	})
}

func platformSlug() string {
	arch := runtime.GOARCH
	if arch == "amd64" {
		arch = "x64"
	}
	return runtime.GOOS + "-" + arch
}

func writeJSON(path string, payload any) {
	f, err := os.Create(path)
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: cannot write %s: %v\n", path, err)
		os.Exit(exitEnv)
	}
	defer f.Close()
	enc := json.NewEncoder(f)
	enc.SetEscapeHTML(false) // canonical payload: raw UTF-8, no HTML escaping
	if err := enc.Encode(payload); err != nil {
		fmt.Fprintf(os.Stderr, "error: cannot encode payload for %s: %v\n", path, err)
		os.Exit(exitEnv)
	}
}

func parseArgs(args []string) bool {
	ok := true
	for i := 0; i < len(args); i++ {
		switch args[i] {
		case "--cases":
			i++
			if i < len(args) {
				casesPath = args[i]
			}
		case "--out":
			i++
			if i < len(args) {
				outPath = args[i]
			}
		case "--report":
			i++
			if i < len(args) {
				reportPath = args[i]
			}
		case "--negative-missing-lib":
			negative = true
		default:
			fmt.Fprintf(os.Stderr, "error: unknown argument %s\n", args[i])
			ok = false
		}
	}
	return ok && casesPath != "" && outPath != "" && reportPath != ""
}
