// sampleWinNodeTest — Windows consumer of the published N-API wrapper.
//
// The suite is shared with the macOS sample (one source of truth). The Windows
// specific part is the addon build that precedes it: `binding.gyp` links
// `kylinmask.dll.lib` from KYLINMASK_LIB_DIR, and the DLL resolves through PATH
// at run time (scripts/e2e.py prepends build/windows-x64/release/stage/lib).
//
// Usage: node main.mjs [--case <ID>] [--all] [--config <path>] [--input <text>]
//                      [--lib <path>] [--json]
import '../sampleMacNodeTest/main.mjs';
