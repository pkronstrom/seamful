// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "Shop",
    platforms: [.iOS("17.0"), .macOS(.v14)],
    // targets: [ are below; the products come first
    products: [.library(name: "Web", targets: ["Web"])],
    dependencies: [
        .package(path: "Packages/StoreKit"),
        .package(path: "Packages/Gone"),
        .package(url: "https://github.com/apple/swift-argument-parser", from: "1.3.0"),
        .package(url: "https://github.com/apple/swift-collections", from: "1.1.0"),
        .package(url: "https://github.com/pointfreeco/swift-snapshot-testing", from: "1.17.0"),
    ],
    targets: [
        .target(name: "Web", dependencies: [
            "Store", "Report",
            .product(name: "Collections", package: "swift-collections"),
        ]),
        .target(name: "Report", dependencies: [.product(name: "Store", package: "StoreKit")]),
        .executableTarget(name: "shop", dependencies: [
            "Web",
            .product(name: "ArgumentParser", package: "swift-argument-parser"),
        ]),
        .target(name: "Legacy", exclude: ["Old.swift"]),
        .systemLibrary(name: "CZlib"),
        .testTarget(name: "WebTests", dependencies: [.target(name: "Web")]),
        .testTarget(name: "ReportChecks", dependencies: [
            "Report",
            .product(name: "SnapshotTesting", package: "swift-snapshot-testing"),
        ]),
        .testTarget(name: "UseTests", dependencies: ["Web", "Report", "Store"]),
    ]
)
