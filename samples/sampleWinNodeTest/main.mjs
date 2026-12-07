// sampleWinNodeTest — Windows consumer of the published N-API wrapper.
//
// The suite is shared with the macOS sample (one source of truth). The Windows
// specific part is the addon build that precedes it: `binding.gyp` links
// `kylinmask.dll.lib` from the package-relative native bundle, and the DLL is
// copied beside the addon at build time for app-local Windows resolution.
//
// Usage: node main.mjs [--case <ID>] [--all] [--config <path>] [--input <text>]
//                      [--lib <path>] [--json]
import '../sampleMacNodeTest/main.mjs';
