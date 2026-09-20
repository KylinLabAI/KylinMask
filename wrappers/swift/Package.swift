// swift-tools-version: 5.9
// KylinMask — Swift SDK (SPM package over the C-FFI core).
//
// The `CKylinMask` system library target exposes core/include/kylinmask.h
// (vendored copy — keep in sync) and links `libkylinmask`. Build the native
// library first (`python3 scripts/build.py build` at the repo root) and make it
// discoverable, e.g.:
//   export LIBRARY_PATH="$LIBRARY_PATH:/path/to/build/<platform>/release/stage/lib"
// or install libkylinmask into a standard library directory.
import PackageDescription

let package = Package(
    name: "KylinMask",
    products: [
        .library(name: "KylinMask", targets: ["KylinMask"]),
    ],
    targets: [
        .systemLibrary(
            name: "CKylinMask",
            path: "Sources/CKylinMask"
        ),
        .target(
            name: "KylinMask",
            dependencies: ["CKylinMask"],
            path: "Sources/KylinMask"
        ),
        .testTarget(
            name: "KylinMaskTests",
            dependencies: ["KylinMask"],
            path: "Tests/KylinMaskTests"
        ),
    ]
)
