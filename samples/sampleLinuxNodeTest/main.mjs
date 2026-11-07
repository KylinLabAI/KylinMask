// sampleLinuxNodeTest — Linux consumer of the published N-API wrapper.
//
// The suite is shared with the macOS sample (one source of truth). The Linux
// specifics are the addon build (`binding.gyp` links the staged libkylinmask) and
// the run-time lookup through LD_LIBRARY_PATH, both handled by scripts/e2e.py.
//
// Usage: node main.mjs [--case <ID>] [--all] [--config <path>] [--input <text>]
//                      [--lib <path>] [--json]
import '../sampleMacNodeTest/main.mjs';
