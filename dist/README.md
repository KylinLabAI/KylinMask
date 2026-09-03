# dist/

Central distribution root (gitignored except these files).
Build outputs land under dist/packages/, dist/build/, dist/out/.

Run `python3 scripts/package.py` (cross-platform) to build the
Rust core and stage `libkylinmask` + `kylinmask.h` into `dist/packages/`.
