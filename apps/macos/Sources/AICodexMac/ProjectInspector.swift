import Foundation

enum ProjectInspector {
    static func inspect(_ url: URL) async -> ProjectSnapshot {
        async let branch = git(["branch", "--show-current"], in: url)
        async let status = git(["status", "--short"], in: url)
        let detected = detectProject(at: url)
        let branchValue = await branch
        let statusValue = await status
        let files = statusValue?
            .split(separator: "\n")
            .map(String.init) ?? []

        return ProjectSnapshot(
            url: url,
            branch: branchValue?.trimmingCharacters(in: .whitespacesAndNewlines),
            changedFiles: files,
            testCommand: detected.testCommand,
            languages: detected.languages
        )
    }

    private static func git(_ arguments: [String], in directory: URL) async -> String? {
        await Task.detached(priority: .utility) {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/git")
            process.arguments = arguments
            process.currentDirectoryURL = directory
            let output = Pipe()
            process.standardOutput = output
            process.standardError = Pipe()
            do {
                try process.run()
                process.waitUntilExit()
                guard process.terminationStatus == 0 else { return nil }
                let data = output.fileHandleForReading.readDataToEndOfFile()
                return String(data: data, encoding: .utf8)
            } catch {
                return nil
            }
        }.value
    }

    private static func detectProject(at url: URL) -> (languages: [String], testCommand: String?) {
        let manager = FileManager.default
        var languages: [String] = []
        var testCommand: String?

        func exists(_ name: String) -> Bool {
            manager.fileExists(atPath: url.appendingPathComponent(name).path)
        }

        if exists("Package.swift") {
            languages.append("Swift")
            testCommand = "swift test"
        }
        if exists("pyproject.toml") || exists("requirements.txt") {
            languages.append("Python")
            testCommand = testCommand ?? "python3 -m pytest"
        }
        if exists("package.json") {
            languages.append("JavaScript / TypeScript")
            if exists("pnpm-lock.yaml") {
                testCommand = "pnpm test"
            } else {
                testCommand = "npm test"
            }
        }
        if exists("go.mod") {
            languages.append("Go")
            testCommand = "go test ./..."
        }
        if exists("Cargo.toml") {
            languages.append("Rust")
            testCommand = "cargo test"
        }
        return (languages, testCommand)
    }
}

