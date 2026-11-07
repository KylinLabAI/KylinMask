// sampleLinuxCppTest — minimal Linux (GNU g++) consumer of the KylinMask SDK.
//
// Links the staged `libkylinmask.so` (SONAME resolution happens through
// RPATH/LD_LIBRARY_PATH, which scripts/e2e.py sets for the run).
//
// The case suite is SHARED with the macOS reference sample — one source, two
// toolchains — so the platform gates can never drift apart.
#include "../sampleMacCppTest/main.cpp"
