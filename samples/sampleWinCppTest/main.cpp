// sampleWinCppTest — minimal Windows (MSVC) consumer of the KylinMask SDK.
//
// Builds against the staged import library `kylinmask.dll.lib` (the repo's
// `kylinmask.lib` is the staticlib and must not be linked into a DLL consumer);
// `kylinmask.dll` resolves through PATH at run time, which scripts/e2e.py
// prepends with build/windows-x64/release/stage/lib.
//
// The case suite is SHARED with the macOS reference sample — one source, two
// toolchains — so the platform gates can never drift apart. Nothing here is
// specific to Windows except the link mode above.
#include "../sampleMacCppTest/main.cpp"
