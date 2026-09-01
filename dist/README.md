# dist/

Central distribution root (gitignored except these files).
Build outputs land under dist/packages/, dist/build/, dist/out/.

Run `./scripts/package.sh` (or `scripts/package.ps1` on Windows) to build the
Rust core and stage `libkylinmask` + `kylinmask.h` into `dist/packages/`.
