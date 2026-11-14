// swift-tools-version: 5.9
import PackageDescription

var products: [Product] = [
    .library(name: "ArenaGuardCore", targets: ["ArenaGuardCore"])
]
var targets: [Target] = [
    .target(name: "ArenaGuardCore"),
    .testTarget(name: "ArenaGuardCoreTests", dependencies: ["ArenaGuardCore"])
]

#if os(macOS)
products.append(.executable(name: "ArenaGuardLauncher", targets: ["ArenaGuardLauncher"]))
targets.append(.executableTarget(name: "ArenaGuardLauncher", dependencies: ["ArenaGuardCore"]))
#endif

let package = Package(
    name: "ArenaGuardLauncher",
    platforms: [.macOS(.v13)],
    products: products,
    targets: targets
)