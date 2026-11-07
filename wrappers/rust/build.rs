//! Link search paths for the KylinMask core.
//!
//! The crate is THIN: it declares the C-ABI symbols and links the published
//! shared library. Point it at the staged core with `KYLINMASK_LIB_DIR`
//! (a directory) or `KYLINMASK_LIB` (the library file itself).
//!
//! On Windows the staged import library is `kylinmask.dll.lib`; rustc looks for
//! `kylinmask.lib`, so we copy it into OUT_DIR under that name and search there
//! first (the repo's `kylinmask.lib` is the staticlib and must not be picked).

use std::path::PathBuf;

fn main() {
    // Declared before any early exit so a later change of the env is noticed
    // even if the first run found nothing to do.
    println!("cargo:rerun-if-env-changed=KYLINMASK_LIB_DIR");
    println!("cargo:rerun-if-env-changed=KYLINMASK_LIB");

    let lib = std::env::var("KYLINMASK_LIB").ok().map(PathBuf::from);
    let dir = std::env::var("KYLINMASK_LIB_DIR").ok().map(PathBuf::from)
        .or_else(|| lib.clone())
        .map(|p| if p.is_dir() { p } else { p.parent().map(PathBuf::from).unwrap_or(p) });

    let dir = match dir {
        Some(d) if d.is_dir() => d,
        _ => panic!(
            "kylinmask: set KYLINMASK_LIB_DIR (or KYLINMASK_LIB) to the staged core \
             library directory, e.g. build/<platform>/release/stage/lib"
        ),
    };

    if cfg!(windows) {
        let out = PathBuf::from(std::env::var("OUT_DIR").unwrap());
        let dll_lib = dir.join("kylinmask.dll.lib");
        if dll_lib.is_file() {
            std::fs::copy(&dll_lib, out.join("kylinmask.lib"))
                .unwrap_or_else(|e| panic!("kylinmask: copy {} failed: {e}", dll_lib.display()));
            println!("cargo:rustc-link-search=native={}", out.display());
        } else {
            panic!(
                "kylinmask: {} not found — the staged Windows import library is \
                 kylinmask.dll.lib",
                dll_lib.display()
            );
        }
        // The DLL must be next to the binary or on PATH at run time.
    }
    println!("cargo:rustc-link-search=native={}", dir.display());
}
