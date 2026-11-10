//go:build !windows

// C08 needs a Windows host (DLL load path); the cell only runs on
// windows-x64. On other platforms the stub exists solely so the package
// compiles — run() refuses negative mode with an environment failure before
// ever calling this.
package main

func negativeMissingLib() (string, bool) {
	return "load_failed", false
}
