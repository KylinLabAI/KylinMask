// swift-tools-version:5.9
// KylinMask Swift SDK end-to-end sample used by scripts/e2e.py.
import PackageDescription

let package = Package(
    name: "sampleMacSwiftTest",
    dependencies: [
        .package(path: "../../wrappers/swift"),
    ],
    targets: [
        .executableTarget(
            name: "sampleMacSwiftTest",
            dependencies: [.product(name: "KylinMask", package: "KylinMask")],
            path: "Sources"
        ),
    ]
)
