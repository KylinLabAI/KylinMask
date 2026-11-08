// swift-tools-version: 5.9
// KylinMask — Swift SDK (SPM package over the C-FFI core).
//
// The `CKylinMask` system library target exposes core/include/kylinmask.h
// (vendored copy — keep in sync) and links `libkylinmask`.
//
// This package is THIN: it carries no core library. The core is published as its
// own `<os>-<arch>` slice and `kyart` assembles it into the version directory, so
// a consumer points the linker at the assembled root, e.g.:
//   export LIBRARY_PATH="$LIBRARY_PATH:<version>/lib/darwin-arm64"
// (or install libkylinmask into a standard library directory). In-repo builds are
// driven by scripts/local.py, which sets this to
// build/<platform>/release/stage/lib.
import PackageDescription

let package = Package(
    name: "KylinMask",
    // iOS apps link the STATIC slices wrapped in KylinMask.xcframework (a dylib
    // cannot be embedded/shipped); the macOS path keeps using the same
    // systemLibrary target against libkylinmask.dylib.
    platforms: [
        .macOS(.v11),
        .iOS(.v13),
    ],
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
