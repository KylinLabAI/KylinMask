//go:build windows

// C08 negative implementation for sampleWinGoTest (windows only): point the
// library resolution at a nonexistent DLL and expect a hard load error. Any
// fallback or silent success is a functional failure (ok=false).
package main

import "syscall"

func negativeMissingLib() (string, bool) {
	dll := syscall.NewLazyDLL("does-not-exist.dll")
	if err := dll.Load(); err != nil {
		// The expected outcome: a hard load error, no fallback.
		return "load_failed", true
	}
	// The nonexistent DLL must never load; a silent success (stub/fallback
	// resolution) is exactly what C08 exists to catch.
	dll.NewProc("kylinmask_version").Call()
	return "loaded_unexpectedly", false
}
