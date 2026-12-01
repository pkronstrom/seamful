// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "StoreKit",
    products: [.library(name: "Store", targets: ["Store"])],
    targets: [
        .target(name: "Store"),
        .testTarget(name: "StoreTests", dependencies: ["Store"]),
    ]
)
