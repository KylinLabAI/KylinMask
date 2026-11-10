// swift-tools-version: 5.9
// KylinMask — Swift SDK (SPM package over the C-FFI core).
//
// The `CKylinMask` system library target exposes core/include/kylinmask.h
// (vendored copy — keep in sync). The module map carries NO `link` directive:
// the `KylinMask` target adds the library per platform instead — macOS links
// `libkylinmask` dynamically (as before); every other platform (iOS) gets no
// dynamic link, so the app supplies the C symbols from the STATIC
// KylinMask.xcframework published in the `ios-arm64` slice (Xcode *Link
// Binary With Libraries* or the app's own SPM binary target).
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
    // cannot be embedded/shipped); the macOS path keeps linking
    // libkylinmask.dylib dynamically (linker setting below).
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
            path: "Sources/KylinMask",
            // Dynamic link for the desktop path only; on iOS the static
            // XCFramework supplies the symbols (no `-lkylinmask` there).
            linkerSettings: [
                .linkedLibrary("kylinmask", .when(platforms: [.macOS])),
            ]
        ),
        .testTarget(
            name: "KylinMaskTests",
            dependencies: ["KylinMask"],
            path: "Tests/KylinMaskTests"
        ),
    ]
)
