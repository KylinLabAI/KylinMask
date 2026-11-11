// swift-tools-version:5.9
// KylinMask Swift SDK end-to-end sample used by scripts/e2e.py.
import PackageDescription

let package = Package(
    name: "sampleMacSwiftTest",
    platforms: [.macOS(.v11)],
    dependencies: [
        .package(path: "../../wrappers/swift"),
    ],
    targets: [
        .executableTarget(
            name: "sampleMacSwiftTest",
            // SwiftPM identifies a path dependency by its directory name
            // (`wrappers/swift`), not by the manifest's package name.
            dependencies: [.product(name: "KylinMask", package: "swift")],
            path: "Sources"
        ),
    ]
)
