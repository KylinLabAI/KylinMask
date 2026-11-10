//! Build glue for the thin -sys consumer of the published kylinmask slice.
//!
//! Environment:
//! - `KYLINMASK_VENDOR`   — kyart-restored vendor root (test/e2e/vendor/kylinmask)
//! - `KYLINMASK_PLATFORM` — platform slug, e.g. `darwin-x64`
//!
//! Emits the native link-search path for the published slice and fails the
//! build when the pinned bytes are missing.
//!
//! NOTE (linking): the published darwin dylib carries the CI build host's
//! absolute path as its install name (upstream packaging defect), so a
//! load-time `cargo:rustc-link-lib=dylib=kylinmask` produces a binary dyld
//! cannot start on any other host ("Library not loaded"; verified on the
//! consumer host). The binding in src/main.rs therefore resolves the published
//! dylib at runtime via dlopen from the vendor slice — see the app README.

use std::env;
use std::path::PathBuf;

fn main() {
    let vendor = env::var("KYLINMASK_VENDOR").unwrap_or_else(|_| {
        panic!(
            "KYLINMASK_VENDOR is not set — point it at the kyart-restored \
             vendor root (test/e2e/vendor/kylinmask)"
        )
    });
    let platform = env::var("KYLINMASK_PLATFORM").unwrap_or_else(|_| {
        panic!("KYLINMASK_PLATFORM is not set — set it to the platform slug, e.g. darwin-x64")
    });

    let libdir = PathBuf::from(&vendor).join("lib").join(&platform);
    let name = if platform.starts_with("windows") {
        "kylinmask.dll"
    } else if platform.starts_with("darwin") || platform.starts_with("ios") {
        "libkylinmask.dylib"
    } else {
        "libkylinmask.so"
    };
    let lib = libdir.join(name);
    if !lib.is_file() {
        panic!(
            "published kylinmask native slice not found: {} (check KYLINMASK_VENDOR / KYLINMASK_PLATFORM)",
            lib.display()
        );
    }

    // Link-search only: the binding dlopens the slice (see the crate docs);
    // keeping the search path makes the -sys dependency explicit to the build.
    println!("cargo:rustc-link-search=native={}", libdir.display());
    if cfg!(target_os = "linux") {
        // dlopen/dlsym live in libSystem on macOS (linked by default).
        println!("cargo:rustc-link-lib=dylib=dl");
    }
    println!("cargo:rerun-if-env-changed=KYLINMASK_VENDOR");
    println!("cargo:rerun-if-env-changed=KYLINMASK_PLATFORM");
}
