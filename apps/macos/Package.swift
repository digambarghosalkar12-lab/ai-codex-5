// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "AICodexMac",
    platforms: [.macOS(.v13)],
    products: [
        .executable(name: "AI Codex", targets: ["AICodexMac"])
    ],
    targets: [
        .executableTarget(
            name: "AICodexMac",
            path: "Sources/AICodexMac"
        )
    ]
)
