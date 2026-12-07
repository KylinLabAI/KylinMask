//! Link search paths for the KylinMask core.
//!
//! This crate is THIN: it declares the C-ABI symbols and links the published
//! shared library from an app-owned bundle. No module-location environment
//! variable is read. Candidate locations are the package's own `native/`
//! directory (staged by scripts/module_contract.py), the assembled SDK's
//! `../lib/<platform>/`, and the repo build bundle.
//!
//! On Windows the staged import library is `kylinmask.dll.lib`; rustc looks for
//! `kylinmask.lib`, so we copy it into OUT_DIR under that name and search there
//! first (the repo's `kylinmask.lib` is the staticlib and must not be picked).

use std::path::{Path, PathBuf};

fn host_slug() -> String {
    let os = if cfg!(target_os = "windows") {
        "windows"
    } else if cfg!(target_os = "macos") {
        "darwin"
    } else {
        "linux"
    };
    let arch = if cfg!(target_arch = "aarch64") {
        "arm64"
    } else {
        "x64"
    };
    format!("{os}-{arch}")
}

fn native_file_name() -> &'static str {
    if cfg!(windows) {
        "kylinmask.dll"
    } else if cfg!(target_os = "macos") {
        "libkylinmask.dylib"
    } else {
        "libkylinmask.so"
    }
}

fn candidate_dirs(crate_dir: &Path) -> Vec<PathBuf> {
    let slug = host_slug();
    vec![
        crate_dir.join("native"),
        crate_dir.join("..").join("lib").join(&slug),
        crate_dir
            .join("..")
            .join("..")
            .join("build")
            .join(slug)
            .join("release")
            .join("stage")
            .join("lib"),
    ]
}

fn main() {
    let crate_dir = PathBuf::from(std::env::var("CARGO_MANIFEST_DIR").unwrap());
    let candidates = candidate_dirs(&crate_dir);
    let name = native_file_name();
    let dir = candidates
        .iter()
        .find(|d| d.join(name).is_file())
        .cloned()
        .unwrap_or_else(|| {
            panic!(
                "kylinmask_unavailable: {} not found under the app bundle at {}",
                name,
                candidates[0].display()
            )
        });

    println!("cargo:rerun-if-changed={}", dir.join(name).display());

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
        // The DLL is co-located with the consumer executable by the E2E harness.
    }
    println!("cargo:rustc-link-search=native={}", dir.display());
}
