import AppKit
import Foundation

@MainActor
final class ServiceManager: ObservableObject {
    enum Status: Equatable {
        case checking
        case running(pid: Int?)
        case stopped
        case unavailable(String)

        var label: String {
            switch self {
            case .checking: return "Checking local service…"
            case .running: return "Local service running"
            case .stopped: return "Local service stopped"
            case .unavailable: return "Local service unavailable"
            }
        }

        var isRunning: Bool {
            if case .running = self { return true }
            return false
        }
    }

    @Published private(set) var status: Status = .checking
    @Published private(set) var detail = ""
    @Published private(set) var components: [ManagedComponent] = []
    @Published private(set) var hardwareSummary = "Checking this Mac…"
    @Published private(set) var maintenanceStatus = ""
    @Published private(set) var imageGenerationStatus = ""
    @Published private(set) var selectedProfile = "balanced"
    @Published private(set) var activities: [AgentActivity] = []
    @Published private(set) var activeTaskID: String?
    @Published private(set) var agentResult = ""
    @Published private(set) var agentStatus = "idle"
    @Published private(set) var runningProcesses: [String] = []
    @Published private(set) var taskChangedFiles: [TaskChangedFile] = []
    @Published private(set) var taskDiff = ""
    @Published private(set) var pendingApprovals: [ManagedApproval] = []
    @Published private(set) var taskHistory: [ServiceTaskHistory] = []
    @Published private(set) var conversationHistory: [ServiceTaskHistory] = []
    @Published private(set) var backgroundTasks: [ServiceTaskHistory] = []
    @Published private(set) var resources: ProcessResources?
    @Published private(set) var lifecycleMode = "Checking…"
    @Published private(set) var credentialBackend = "Checking…"
    @Published private(set) var serviceLimits = ""
    @Published private(set) var setupSnapshot: SetupSnapshot?
    @Published private(set) var maintenanceInProgress = false
    @Published private(set) var maintenanceProgress = ""
    @Published private(set) var updateSnapshot: UpdateSnapshot?
    @Published private(set) var desktopRestartRecommended = false
    @Published private(set) var qualityReport: AgentQualityReport?
    @Published private(set) var routingModel = ""
    @Published private(set) var routingReason = ""
    @Published private(set) var routingComplexity = ""

    private var monitor: Timer?
    private var eventStreamTask: Task<Void, Never>?
    private let activeTaskKey = "aicodex.activeServiceTask"
    private let notifications = NotificationManager()
    private var cachedServiceToken: String?
    private var serviceStartInProgress = false
    private var activeProjectPath: String?

    init() {
        activeTaskID = UserDefaults.standard.string(forKey: activeTaskKey)
        notifications.requestAuthorization()
    }

    func startMonitoring() {
        guard monitor == nil else { return }
        Task { await ensureRunning() }
        monitor = Timer.scheduledTimer(withTimeInterval: 4, repeats: true) { [weak self] _ in
            Task { @MainActor in
                await self?.refresh()
                await self?.refreshAgent()
                await self?.refreshResources()
                if let path = self?.activeProjectPath {
                    await self?.refreshConversation(
                        project: URL(fileURLWithPath: path, isDirectory: true)
                    )
                }
            }
        }
        if activeTaskID != nil {
            startEventStream()
        }
    }

    func startTask(
        project: URL,
        objective: String,
        images: [String] = []
    ) async -> AgentMode? {
        await ensureRunning()
        guard status.isRunning else {
            agentResult = "The local service is unavailable."
            return nil
        }
        activities = []
        agentResult = ""
        agentStatus = "queued"
        activeProjectPath = project.path
        let payload: [String: Any] = [
            "project": project.path,
            "mode": "auto",
            "objective": objective,
            "images": images,
        ]
        guard let response = await serviceRequest(
            path: "/api/tasks",
            method: "POST",
            body: payload
        ), let taskID = response["task_id"] as? String else {
            agentStatus = "failed"
            agentResult = "The service could not create the task."
            return nil
        }
        guard let resolvedModeValue = response["mode"] as? String,
              let resolvedMode = AgentMode(rawValue: resolvedModeValue) else {
            agentStatus = "failed"
            agentResult = "The service returned an invalid task intent."
            return nil
        }
        activeTaskID = taskID
        UserDefaults.standard.set(taskID, forKey: activeTaskKey)
        agentStatus = "running"
        startEventStream()
        await refreshAgent()
        await refreshConversation(project: project)
        return resolvedMode
    }

    func generateImage(prompt: String) async -> Data? {
        await ensureRunning()
        imageGenerationStatus = "Starting local FLUX generation…"
        guard let started = await serviceRequest(
            path: "/api/images",
            method: "POST",
            body: ["prompt": prompt]
        ), let jobID = started["job_id"] as? String else {
            imageGenerationStatus = "The local image engine could not start."
            return nil
        }
        for _ in 0..<900 {
            guard let state = await serviceRequest(
                path: "/api/images/\(jobID)"
            ) else {
                imageGenerationStatus = "Lost connection to the local image engine."
                return nil
            }
            imageGenerationStatus = state["progress"] as? String
                ?? "Generating locally…"
            switch state["status"] as? String {
            case "completed":
                guard let encoded = state["image"] as? String,
                      let data = Data(base64Encoded: encoded) else {
                    imageGenerationStatus = "The generated image result was invalid."
                    return nil
                }
                imageGenerationStatus = "Image ready"
                return data
            case "failed":
                imageGenerationStatus = state["error"] as? String
                    ?? "Local image generation failed."
                return nil
            default:
                try? await Task.sleep(nanoseconds: 1_000_000_000)
            }
        }
        imageGenerationStatus = "Local image generation timed out."
        return nil
    }

    func refreshAgent() async {
        await refreshProcesses()
        guard let taskID = activeTaskID else { return }
        let after = activities.last?.sequence ?? 0
        if let data = await serviceData(path: "/api/tasks/\(taskID)/events?after=\(after)"),
           let newEvents = try? JSONDecoder().decode([AgentActivity].self, from: data) {
            appendActivities(newEvents)
        }
        guard let value = await serviceRequest(path: "/api/tasks/\(taskID)") else { return }
        if let task = value["task"] as? [String: Any],
           let current = task["status"] as? String {
            agentStatus = current
        }
        if let result = value["result"] as? [String: Any],
           let message = result["message"] as? String {
            agentResult = message
        }
        if let routing = value["routing"] as? [String: Any] {
            routingModel = routing["selected_model"] as? String ?? ""
            routingReason = routing["reason"] as? String ?? ""
            routingComplexity = routing["complexity"] as? String ?? ""
        }
        if ["completed", "failed", "cancelled"].contains(agentStatus),
           let taskID = activeTaskID {
            notifications.notifyTask(
                taskID: taskID,
                status: agentStatus,
                message: agentResult
            )
            if let activeProjectPath {
                await refreshConversation(
                    project: URL(fileURLWithPath: activeProjectPath, isDirectory: true)
                )
            }
        }
        if let changes = value["changes"] as? [String: Any] {
            taskDiff = changes["diff"] as? String ?? ""
            if let files = changes["files"] as? [[String: Any]] {
                taskChangedFiles = files.compactMap { item in
                    guard let path = item["path"] as? String else { return nil }
                    return TaskChangedFile(
                        path: path,
                        status: item["status"] as? String ?? "unknown",
                        diff: item["diff"] as? String ?? "",
                        hunks: (item["hunks"] as? [[String: Any]] ?? []).compactMap { hunk in
                            guard let hunkID = hunk["hunk_id"] as? String else { return nil }
                            return TaskDiffHunk(
                                hunkID: hunkID,
                                diff: hunk["diff"] as? String ?? ""
                            )
                        }
                    )
                }
            }
        }
        await refreshApprovals()
    }

    func refreshHistory(query: String = "") async {
        let encoded = query.addingPercentEncoding(
            withAllowedCharacters: .urlQueryAllowed
        ) ?? ""
        guard let data = await serviceData(path: "/api/tasks?query=\(encoded)&limit=200"),
              let history = try? JSONDecoder().decode([ServiceTaskHistory].self, from: data) else {
            return
        }
        taskHistory = history
    }

    func refreshConversation(project: URL) async {
        activeProjectPath = project.path
        let encoded = project.path.addingPercentEncoding(
            withAllowedCharacters: .urlQueryAllowed
        ) ?? ""
        guard let data = await serviceData(
            path: "/api/tasks?project=\(encoded)&limit=100"
        ), let history = try? JSONDecoder().decode(
            [ServiceTaskHistory].self,
            from: data
        ) else {
            return
        }
        conversationHistory = Array(
            history
                .filter { ["completed", "failed", "cancelled"].contains($0.status) }
                .reversed()
        )
        backgroundTasks = history.filter {
            ["queued", "running", "paused", "interrupted"].contains($0.status)
        }
    }

    func selectHistoryTask(_ task: ServiceTaskHistory) async {
        activeProjectPath = task.project
        activeTaskID = task.taskID
        UserDefaults.standard.set(task.taskID, forKey: activeTaskKey)
        activities = []
        agentResult = task.resultMessage
        agentStatus = task.status
        startEventStream()
        await refreshAgent()
    }

    func refreshResources() async {
        guard let data = await serviceData(path: "/api/resources"),
              let snapshot = try? JSONDecoder().decode(ProcessResources.self, from: data) else {
            return
        }
        resources = snapshot
    }

    private func appendActivities(_ incoming: [AgentActivity]) {
        let existing = Set(activities.map(\.sequence))
        activities.append(contentsOf: incoming.filter { !existing.contains($0.sequence) })
        activities.sort { $0.sequence < $1.sequence }
    }

    private func startEventStream() {
        eventStreamTask?.cancel()
        guard let taskID = activeTaskID, let token = serviceToken(),
              let url = URL(
                string: "http://127.0.0.1:5055/api/tasks/\(taskID)/stream?after=\(activities.last?.sequence ?? 0)"
              ) else { return }
        eventStreamTask = Task { [weak self] in
            var request = URLRequest(url: url)
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
            do {
                let (bytes, response) = try await URLSession.shared.bytes(for: request)
                guard let http = response as? HTTPURLResponse, http.statusCode == 200 else {
                    return
                }
                for try await line in bytes.lines {
                    if Task.isCancelled { return }
                    guard line.hasPrefix("data: ") else { continue }
                    let payload = String(line.dropFirst(6))
                    if payload == "{}" { break }
                    guard let data = payload.data(using: .utf8),
                          let event = try? JSONDecoder().decode(AgentActivity.self, from: data) else {
                        continue
                    }
                    self?.appendActivities([event])
                }
                await self?.refreshAgent()
            } catch {
                if !Task.isCancelled {
                    try? await Task.sleep(nanoseconds: 1_000_000_000)
                    self?.startEventStream()
                }
            }
        }
    }

    func reviewFile(_ file: TaskChangedFile, decision: String) async -> String {
        guard let taskID = activeTaskID,
              let result = await serviceRequest(
                path: "/api/tasks/\(taskID)/review/file",
                method: "POST",
                body: ["path": file.path, "decision": decision]
              ) else { return "File review failed" }
        await refreshAgent()
        if let conflicts = result["conflicts"] as? [String], !conflicts.isEmpty {
            return "Developer changes preserved as conflicts: \(conflicts.joined(separator: ", "))"
        }
        return "\(file.path): \(decision)"
    }

    func reviewHunk(
        file: TaskChangedFile,
        hunk: TaskDiffHunk,
        decision: String
    ) async -> String {
        guard let taskID = activeTaskID,
              await serviceRequest(
                path: "/api/tasks/\(taskID)/review/hunk",
                method: "POST",
                body: [
                    "path": file.path,
                    "hunk_id": hunk.hunkID,
                    "decision": decision,
                ]
              ) != nil else { return "Hunk review failed" }
        await refreshAgent()
        return "\(hunk.hunkID): \(decision)"
    }

    func cancelActiveTask() async {
        guard let taskID = activeTaskID else { return }
        _ = await serviceRequest(
            path: "/api/tasks/\(taskID)/cancel",
            method: "POST",
            body: [:]
        )
        await refreshAgent()
    }

    func pauseActiveTask() async {
        guard let taskID = activeTaskID else { return }
        _ = await serviceRequest(
            path: "/api/tasks/\(taskID)/pause",
            method: "POST",
            body: [:]
        )
        await refreshAgent()
    }

    func resumeActiveTask() async {
        guard let taskID = activeTaskID else { return }
        guard await serviceRequest(
            path: "/api/tasks/\(taskID)/resume",
            method: "POST",
            body: [:]
        ) != nil else {
            agentResult = "The task could not be resumed."
            return
        }
        agentStatus = "running"
        agentResult = ""
        startEventStream()
        await refreshAgent()
    }

    func rollbackActiveTask() async -> String {
        guard let taskID = activeTaskID else { return "No active task" }
        guard let result = await serviceRequest(
            path: "/api/tasks/\(taskID)/rollback",
            method: "POST",
            body: [:]
        ) else { return "Rollback failed" }
        let restored = result["restored"] as? [String] ?? []
        let conflicts = result["conflicts"] as? [String] ?? []
        await refreshAgent()
        if !conflicts.isEmpty {
            return "Restored \(restored.count) file(s). Conflicts preserved: \(conflicts.joined(separator: ", "))"
        }
        return "Restored \(restored.count) task file(s)."
    }

    func refreshApprovals() async {
        guard let taskID = activeTaskID,
              let data = await serviceData(path: "/api/tasks/\(taskID)/approvals"),
              let approvals = try? JSONDecoder().decode([ManagedApproval].self, from: data) else {
            return
        }
        pendingApprovals = approvals.filter { $0.status == "pending" }
    }

    func decideApproval(_ approval: ManagedApproval, decision: String) async {
        _ = await serviceRequest(
            path: "/api/tasks/\(approval.taskID)/approvals/\(approval.approvalID)",
            method: "POST",
            body: ["decision": decision]
        )
        await refreshApprovals()
    }

    func refreshProcesses() async {
        guard let value = await serviceRequest(path: "/api/processes") else { return }
        var processes: [String] = []
        if let service = value["service"] as? [String: Any],
           service["status"] as? String == "running" {
            let pid = service["pid"] as? Int
            processes.append("AI Codex service\(pid.map { " · PID \($0)" } ?? "")")
        }
        if let models = value["models"] as? [[String: Any]] {
            processes.append(contentsOf: models.compactMap { model in
                guard let name = model["name"] as? String else { return nil }
                return "Ollama · \(name)"
            })
        }
        runningProcesses = processes
    }

    func ensureRunning() async {
        guard !serviceStartInProgress else { return }
        serviceStartInProgress = true
        defer { serviceStartInProgress = false }
        log("ensureRunning requested")
        guard let executable = cliExecutable() else {
            status = .unavailable("Install the local runtime with install-dev.sh")
            detail = "AI Codex CLI was not found"
            log(detail)
            return
        }
        log("using CLI at \(executable.path)")
        let result = await run(executable, ["service", "desktop-start"])
        log("desktop service start exited \(result.code): \(result.output)")
        if result.code == 0 {
            await refresh()
            await refreshLifecycle()
        } else {
            status = .unavailable(result.output)
            detail = result.output
        }
    }

    func refreshLifecycle() async {
        guard let executable = cliExecutable() else { return }
        let result = await run(executable, ["lifecycle", "--json"])
        guard let data = result.output.data(using: .utf8),
              let snapshot = try? JSONDecoder().decode(LifecycleSnapshot.self, from: data) else {
            maintenanceStatus = result.output.isEmpty ? "Component check failed" : result.output
            return
        }
        components = snapshot.components
        selectedProfile = snapshot.hardware.recommendedProfile
        hardwareSummary = "\(snapshot.hardware.model) · \(snapshot.hardware.memoryGB) GB · \(snapshot.hardware.freeDiskGB) GB free"
        maintenanceStatus = "Component check complete"
    }

    func refreshSetup() async {
        guard let executable = cliExecutable() else {
            maintenanceStatus = "The AI Codex runtime is not installed."
            return
        }
        let result = await run(executable, ["setup", "status", "--json"])
        guard result.code == 0 || !result.output.isEmpty,
              let data = result.output.data(using: .utf8),
              let snapshot = try? JSONDecoder().decode(SetupSnapshot.self, from: data) else {
            maintenanceStatus = result.output.isEmpty
                ? "Readiness check failed. Create a support bundle for details."
                : result.output
            return
        }
        setupSnapshot = snapshot
        selectedProfile = snapshot.recommendedProfile
    }

    func refreshQuality() async {
        guard let data = await serviceData(path: "/api/quality"),
              !data.isEmpty,
              let report = try? JSONDecoder().decode(
                AgentQualityReport.self,
                from: data
              ) else { return }
        qualityReport = report
    }

    func evaluateAgentQuality(liveModel: Bool) async {
        guard let executable = cliExecutable() else { return }
        maintenanceInProgress = true
        maintenanceProgress = liveModel
            ? "Running deterministic checks and a live local-model protocol test…"
            : "Running deterministic agent quality and safety checks…"
        defer {
            maintenanceInProgress = false
            maintenanceProgress = ""
        }
        var arguments = ["evaluate", "--json"]
        if liveModel { arguments.append("--live-model") }
        let result = await run(executable, arguments)
        if let data = result.output.data(using: .utf8),
           let report = try? JSONDecoder().decode(
                AgentQualityReport.self,
                from: data
           ) {
            qualityReport = report
            maintenanceStatus = report.gatePassed
                ? "Agent quality gate passed: \(report.score)%."
                : "Agent quality gate failed. Review the failed checks below."
        } else {
            maintenanceStatus = result.output.isEmpty
                ? "Agent evaluation could not run."
                : result.output
        }
    }

    func applyOwnedSetup() async {
        guard let executable = cliExecutable() else { return }
        maintenanceInProgress = true
        maintenanceProgress = "Starting and verifying owned local services…"
        defer {
            maintenanceInProgress = false
            maintenanceProgress = ""
        }
        let result = await run(executable, ["setup", "apply-owned", "--json"])
        maintenanceStatus = result.code == 0
            ? "Owned components are ready."
            : (result.output.isEmpty ? "Automatic setup needs attention." : result.output)
        await refresh()
        await refreshLifecycle()
        await refreshSetup()
    }

    func repair() async {
        guard let executable = cliExecutable() else { return }
        maintenanceInProgress = true
        maintenanceProgress = "Checking owned components and applying safe repairs…"
        defer {
            maintenanceInProgress = false
            maintenanceProgress = ""
        }
        maintenanceStatus = "Repairing local components…"
        let result = await run(executable, ["repair", "--apply"])
        maintenanceStatus = result.code == 0 ? result.output : "Repair failed: \(result.output)"
        await refresh()
        await refreshLifecycle()
        await refreshSetup()
    }

    func checkForUpdates() async {
        guard let executable = cliExecutable() else { return }
        maintenanceInProgress = true
        maintenanceProgress = "Verifying the signed update manifest…"
        defer {
            maintenanceInProgress = false
            maintenanceProgress = ""
        }
        let result = await run(executable, ["update", "--json"])
        guard let data = result.output.data(using: .utf8),
              let snapshot = try? JSONDecoder().decode(UpdateSnapshot.self, from: data) else {
            maintenanceStatus = result.output.isEmpty
                ? "Update verification failed."
                : result.output
            return
        }
        updateSnapshot = snapshot
        if !snapshot.configured {
            maintenanceStatus = snapshot.reason ?? "No signed update channel is configured."
        } else if snapshot.updateAvailable {
            maintenanceStatus = "Signed update \(snapshot.release?.version ?? "") is available."
        } else {
            maintenanceStatus = "AI Codex is up to date."
        }
    }

    func installVerifiedUpdate() async {
        guard let executable = cliExecutable() else { return }
        maintenanceInProgress = true
        maintenanceProgress = "Downloading, verifying, staging, and health-checking the update…"
        defer {
            maintenanceInProgress = false
            maintenanceProgress = ""
        }
        let result = await run(executable, ["update", "--apply", "--yes", "--json"])
        let value = result.output.data(using: .utf8).flatMap {
            try? JSONSerialization.jsonObject(with: $0) as? [String: Any]
        }
        if result.code == 0,
           let installation = value?["installation"] as? [String: Any],
           installation["status"] as? String == "installed" {
            maintenanceStatus = "Update installed. Restart AI Codex to use the new version."
            desktopRestartRecommended = true
            await checkForUpdates()
        } else {
            maintenanceStatus = (value?["reason"] as? String)
                ?? (result.output.isEmpty
                    ? "The update was blocked or rolled back."
                    : result.output)
        }
    }

    func rollbackVerifiedUpdate() async {
        guard let executable = cliExecutable() else { return }
        maintenanceInProgress = true
        maintenanceProgress = "Restoring the previous verified installation…"
        defer {
            maintenanceInProgress = false
            maintenanceProgress = ""
        }
        let result = await run(
            executable,
            ["update", "--rollback", "--yes", "--json"]
        )
        maintenanceStatus = result.code == 0
            ? "Previous installation restored. Restart AI Codex."
            : (result.output.isEmpty ? "Rollback was unavailable." : result.output)
        desktopRestartRecommended = result.code == 0
    }

    func restartDesktopApplication() {
        let installed = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Applications/AI Codex.app")
        guard FileManager.default.fileExists(atPath: installed.path) else {
            maintenanceStatus = "Open the newly installed AI Codex app from Applications."
            return
        }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/open")
        process.arguments = ["-n", installed.path]
        try? process.run()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
            NSApplication.shared.terminate(nil)
        }
    }

    func createSupportBundle() async {
        guard let executable = cliExecutable() else { return }
        let downloads = FileManager.default.urls(
            for: .downloadsDirectory,
            in: .userDomainMask
        ).first?.path ?? FileManager.default.homeDirectoryForCurrentUser.path
        maintenanceStatus = "Creating redacted diagnostic bundle…"
        let result = await run(executable, ["support-bundle", "--output", downloads])
        maintenanceStatus = result.code == 0
            ? result.output.trimmingCharacters(in: .whitespacesAndNewlines)
            : "Support bundle failed: \(result.output)"
        if result.code == 0,
           let path = result.output.components(separatedBy: ": ").last?
                .trimmingCharacters(in: .whitespacesAndNewlines),
           FileManager.default.fileExists(atPath: path) {
            NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
        }
    }

    func revealServiceLogs() {
        guard let executable = cliExecutable() else { return }
        let home = executable
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
        let preferred = home.appendingPathComponent("logs/service.log")
        let fallback = home.appendingPathComponent("run/service.log")
        let file = FileManager.default.fileExists(atPath: preferred.path)
            ? preferred
            : fallback
        if FileManager.default.fileExists(atPath: file.path) {
            NSWorkspace.shared.activateFileViewerSelecting([file])
        } else {
            maintenanceStatus = "No service log exists yet."
        }
    }

    func setModelProfile(_ profile: String) async {
        guard let executable = cliExecutable() else { return }
        let result = await run(executable, ["models", "profile", profile])
        if result.code == 0 {
            selectedProfile = profile
            maintenanceStatus = result.output
            await refreshLifecycle()
        } else {
            maintenanceStatus = result.output
        }
    }

    func installModels(includeOptional: Bool) async {
        guard let executable = cliExecutable() else { return }
        maintenanceInProgress = true
        maintenanceProgress = "Downloading and verifying local model files…"
        defer {
            maintenanceInProgress = false
            maintenanceProgress = ""
        }
        maintenanceStatus = "Downloading \(selectedProfile) models…"
        var arguments = ["models", "install", selectedProfile]
        if includeOptional { arguments.append("--include-optional") }
        let result = await run(executable, arguments)
        maintenanceStatus = result.code == 0 ? result.output : "Model installation failed: \(result.output)"
        await refreshLifecycle()
        await refreshSetup()
    }

    func restart() async {
        status = .checking
        guard let executable = cliExecutable() else {
            status = .unavailable("AI Codex CLI was not found")
            return
        }
        let result = await run(executable, ["service", "desktop-restart"])
        detail = result.output
        await refresh()
    }

    func stop() async {
        guard let executable = cliExecutable() else { return }
        let result = await run(executable, ["service", "stop"])
        detail = result.output
        await refresh()
    }

    func refresh() async {
        guard let executable = cliExecutable() else {
            status = .unavailable("AI Codex CLI was not found")
            return
        }
        let result = await run(executable, ["service", "status"])
        detail = result.output
        if result.code == 0 {
            let pid = result.output
                .split(separator: "\n")
                .first(where: { $0.hasPrefix("PID:") })
                .flatMap { Int($0.replacingOccurrences(of: "PID:", with: "").trimmingCharacters(in: .whitespaces)) }
            status = .running(pid: pid)
            if let health = await serviceRequest(path: "/health") {
                lifecycleMode = (health["managed"] as? Bool) == true
                    ? "Managed by launchd · automatic crash recovery"
                    : "Manual process"
                let backend = health["credential_backend"] as? String ?? "unknown"
                credentialBackend = backend == "keychain"
                    ? "macOS Keychain"
                    : "Restricted local credential file"
                if let limits = health["limits"] as? [String: Any] {
                    let requests = limits["requests"] as? Int ?? 0
                    let tasks = limits["active_tasks"] as? Int ?? 0
                    serviceLimits = "\(tasks) active tasks · \(requests) simultaneous requests"
                }
            }
        } else {
            status = .stopped
            lifecycleMode = "Stopped"
        }
    }

    private func cliExecutable() -> URL? {
        let home = FileManager.default.homeDirectoryForCurrentUser
        let candidates = [
            home.appendingPathComponent(".aicodex/runtime/bin/aicodex"),
            home.appendingPathComponent(".local/bin/aicodex"),
            URL(fileURLWithPath: "/opt/homebrew/bin/aicodex"),
            URL(fileURLWithPath: "/usr/local/bin/aicodex"),
        ]
        return candidates
            .first { FileManager.default.isExecutableFile(atPath: $0.path) }?
            .resolvingSymlinksInPath()
    }

    private func serviceToken() -> String? {
        if let cachedServiceToken {
            return cachedServiceToken
        }
        if let executable = cliExecutable() {
            let process = Process()
            process.executableURL = executable
            process.arguments = ["service", "credential"]
            var environment = ProcessInfo.processInfo.environment
            let inferredHome = executable
                .deletingLastPathComponent()
                .deletingLastPathComponent()
                .deletingLastPathComponent()
            if executable.path.contains("/runtime/bin/") {
                environment["AICODEX_HOME"] = inferredHome.path
            }
            process.environment = environment
            let output = Pipe()
            process.standardOutput = output
            process.standardError = FileHandle.nullDevice
            if (try? process.run()) != nil {
                let data = output.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit()
                if process.terminationStatus == 0,
                   let value = String(data: data, encoding: .utf8)?
                        .trimmingCharacters(in: .whitespacesAndNewlines),
                   !value.isEmpty {
                    cachedServiceToken = value
                    return value
                }
            }
        }
        // Restricted-file fallback supports non-Keychain development environments.
        let token = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".aicodex/run/service.token")
        let value = try? String(contentsOf: token, encoding: .utf8)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        cachedServiceToken = value
        return value
    }

    func readProjectFile(project: URL, path: String) async -> (String, Int64)? {
        guard let response = await serviceRequest(
            path: "/api/file/read",
            method: "POST",
            body: ["project": project.path, "path": path]
        ), let content = response["content"] as? String else { return nil }
        let modified = (response["modified"] as? NSNumber)?.int64Value ?? 0
        return (content, modified)
    }

    func writeProjectFile(
        project: URL,
        path: String,
        content: String,
        expectedModified: Int64
    ) async -> Int64? {
        guard let response = await serviceRequest(
            path: "/api/file/write",
            method: "POST",
            body: [
                "project": project.path,
                "path": path,
                "content": content,
                "expected_modified": expectedModified,
            ]
        ) else { return nil }
        return (response["modified"] as? NSNumber)?.int64Value
    }

    private func serviceData(
        path: String,
        method: String = "GET",
        body: [String: Any]? = nil,
        retryAuthentication: Bool = true
    ) async -> Data? {
        guard let token = serviceToken(),
              let url = URL(string: "http://127.0.0.1:5055\(path)") else { return nil }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        if let body {
            request.httpBody = try? JSONSerialization.data(withJSONObject: body)
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        do {
            let (data, response) = try await URLSession.shared.data(for: request)
            guard let http = response as? HTTPURLResponse else { return nil }
            if http.statusCode == 401 && retryAuthentication {
                cachedServiceToken = nil
                return await serviceData(
                    path: path,
                    method: method,
                    body: body,
                    retryAuthentication: false
                )
            }
            guard (200..<300).contains(http.statusCode) else { return nil }
            return data
        } catch {
            return nil
        }
    }

    private func serviceRequest(
        path: String,
        method: String = "GET",
        body: [String: Any]? = nil
    ) async -> [String: Any]? {
        guard let data = await serviceData(path: path, method: method, body: body),
              let value = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return nil
        }
        return value
    }

    private func log(_ message: String) {
        let logs = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Logs", isDirectory: true)
        try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)
        let file = logs.appendingPathComponent("AICodexDesktop.log")
        let line = "\(ISO8601DateFormatter().string(from: Date())) \(message)\n"
        guard let data = line.data(using: .utf8) else { return }
        if FileManager.default.fileExists(atPath: file.path),
           let handle = try? FileHandle(forWritingTo: file) {
            _ = try? handle.seekToEnd()
            try? handle.write(contentsOf: data)
            try? handle.close()
        } else {
            try? data.write(to: file, options: .atomic)
        }
    }

    private func run(_ executable: URL, _ arguments: [String]) async -> (code: Int32, output: String) {
        await Task.detached(priority: .utility) {
            let process = Process()
            process.executableURL = executable
            process.arguments = arguments
            var environment = ProcessInfo.processInfo.environment
            let inferredHome = executable
                .deletingLastPathComponent() // bin
                .deletingLastPathComponent() // runtime
                .deletingLastPathComponent() // AI Codex home
            if executable.path.contains("/runtime/bin/") {
                environment["AICODEX_HOME"] = inferredHome.path
            }
            process.environment = environment
            let output = Pipe()
            process.standardOutput = output
            process.standardError = output
            do {
                try process.run()
                let data = output.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit()
                return (process.terminationStatus, String(data: data, encoding: .utf8) ?? "")
            } catch {
                return (1, error.localizedDescription)
            }
        }.value
    }
}
