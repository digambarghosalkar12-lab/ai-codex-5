import AppKit
import Foundation
import UniformTypeIdentifiers

@MainActor
final class AppModel: ObservableObject {
    @Published var project: ProjectSnapshot?
    @Published var recentProjectURL: URL?
    @Published var selectedSection: WorkspaceSection = .task
    @Published var mode: AgentMode = .ask
    @Published var objective = ""
    @Published var imageAttachments: [ImageAttachment] = []
    @Published var attachmentStatus = ""
    @Published var isGeneratingImage = false
    @Published var tasks: [LocalTask] = []
    @Published var activeTask: LocalTask?
    @Published var setupMessage = "Local runtime ready"
    @Published var isInspecting = false
    @Published var isSubmitting = false
    @Published var projectFiles: [EditableProjectFile] = []
    @Published var selectedFile: EditableProjectFile?
    @Published var fileContent = ""
    @Published var fileStatus = ""
    @Published var fileHasUnsavedChanges = false
    @Published var fileQuery = ""
    @Published var showModelInstallConfirmation = false
    @Published var includeOptionalModels = false
    @Published var showRollbackConfirmation = false
    @Published var rollbackStatus = ""
    @Published var diffPresentation = "unified"
    @Published var selectedChangedFilePath: String?
    @Published var historyQuery = ""
    @Published var showOnboarding: Bool
    @Published var showUpdateConfirmation = false
    @Published var showUpdateRollbackConfirmation = false
    @Published var includeLiveModelEvaluation = false

    let service = ServiceManager()
    private var loadedFileContent = ""
    private var loadedFileModification: Int64?

    private let selectedProjectKey = "aicodex.selectedProject"
    private let selectedProjectBookmarkKey = "aicodex.selectedProjectBookmark"
    private let onboardingVersionKey = "aicodex.onboardingVersion"
    private let currentOnboardingVersion = 1
    private var securityScopedProjectURL: URL?

    init() {
        showOnboarding = UserDefaults.standard.integer(forKey: onboardingVersionKey)
            < currentOnboardingVersion
        loadTasks()
        activeTask = tasks.first
        service.startMonitoring()
        if let bookmark = UserDefaults.standard.data(
            forKey: selectedProjectBookmarkKey
        ) {
            var stale = false
            if let url = try? URL(
                resolvingBookmarkData: bookmark,
                options: [.withSecurityScope],
                relativeTo: nil,
                bookmarkDataIsStale: &stale
            ), FileManager.default.fileExists(atPath: url.path) {
                recentProjectURL = url
            }
        }
        if recentProjectURL == nil,
           let storedPath = UserDefaults.standard.string(forKey: selectedProjectKey) {
            let url = URL(fileURLWithPath: storedPath, isDirectory: true)
            if FileManager.default.fileExists(atPath: url.path) {
                recentProjectURL = url
            }
        }
    }

    func completeOnboarding() {
        UserDefaults.standard.set(currentOnboardingVersion, forKey: onboardingVersionKey)
        showOnboarding = false
    }

    func chooseProject() {
        let panel = NSOpenPanel()
        panel.title = "Choose a project"
        panel.prompt = "Open Project"
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = true
        guard panel.runModal() == .OK, let url = panel.url else { return }
        persistProjectAccess(url)
        Task { await selectProject(url) }
    }

    func reopenRecentProject() {
        guard let url = recentProjectURL,
              FileManager.default.fileExists(atPath: url.path) else {
            recentProjectURL = nil
            return
        }
        persistProjectAccess(url)
        Task { await selectProject(url) }
    }

    private func persistProjectAccess(_ url: URL) {
        if securityScopedProjectURL?.path != url.path {
            securityScopedProjectURL?.stopAccessingSecurityScopedResource()
            if url.startAccessingSecurityScopedResource() {
                securityScopedProjectURL = url
            }
        }
        if let bookmark = try? url.bookmarkData(
            options: [.withSecurityScope],
            includingResourceValuesForKeys: nil,
            relativeTo: nil
        ) {
            UserDefaults.standard.set(bookmark, forKey: selectedProjectBookmarkKey)
        }
        UserDefaults.standard.set(url.path, forKey: selectedProjectKey)
        recentProjectURL = url
    }

    func refreshProject() {
        guard let url = project?.url else { return }
        Task { await selectProject(url) }
    }

    func selectProject(_ url: URL) async {
        isInspecting = true
        project = await ProjectInspector.inspect(url)
        projectFiles = scanFiles(in: url)
        persistProjectAccess(url)
        await service.refreshConversation(project: url)
        isInspecting = false
    }

    func selectFile(_ file: EditableProjectFile) {
        guard let project, isInsideProject(file.url, root: project.url) else {
            fileStatus = "Blocked: file is outside the selected project"
            return
        }
        fileStatus = "Loading through the secure local service…"
        Task {
            await service.ensureRunning()
            guard let loaded = await service.readProjectFile(
                project: project.url,
                path: file.relativePath
            ) else {
                fileStatus = "Unable to securely load file"
                return
            }
            selectedFile = file
            fileContent = loaded.0
            loadedFileContent = loaded.0
            loadedFileModification = loaded.1
            fileHasUnsavedChanges = false
            fileStatus = "Loaded locally"
        }
    }

    func markFileEdited() {
        fileHasUnsavedChanges = fileContent != loadedFileContent
    }

    func saveSelectedFile() {
        guard let project, let selectedFile,
              isInsideProject(selectedFile.url, root: project.url) else {
            fileStatus = "Blocked: invalid project file"
            return
        }
        let content = fileContent
        fileStatus = "Saving through the secure local service…"
        Task {
            guard let modified = await service.writeProjectFile(
                project: project.url,
                path: selectedFile.relativePath,
                content: content,
                expectedModified: loadedFileModification ?? 0
            ) else {
                fileStatus = "Save blocked. Reload the file if it changed on disk."
                return
            }
            loadedFileContent = fileContent
            loadedFileModification = modified
            fileHasUnsavedChanges = false
            fileStatus = "Saved"
            refreshProject()
        }
    }

    func createTask() {
        guard !isGeneratingImage,
              let project,
              !objective.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return
        }
        let submittedObjective = objective.trimmingCharacters(in: .whitespacesAndNewlines)
        let submittedImages = imageAttachments.map {
            $0.data.base64EncodedString()
        }
        objective = ""
        imageAttachments = []
        attachmentStatus = ""
        isSubmitting = true
        Task {
            guard let resolvedMode = await service.startTask(
                project: project.url,
                objective: submittedObjective,
                images: submittedImages
            ) else {
                isSubmitting = false
                return
            }
            mode = resolvedMode
            let task = LocalTask(
                id: UUID(),
                projectPath: project.url.path,
                mode: resolvedMode,
                objective: submittedObjective,
                createdAt: Date(),
                status: "Starting local agent"
            )
            tasks.insert(task, at: 0)
            activeTask = task
            saveTasks()
            isSubmitting = false
        }
    }

    func chooseImages() {
        let panel = NSOpenPanel()
        panel.title = "Attach images"
        panel.prompt = "Attach"
        panel.allowedContentTypes = [.image]
        panel.canChooseDirectories = false
        panel.canChooseFiles = true
        panel.allowsMultipleSelection = true
        guard panel.runModal() == .OK else { return }
        let availableSlots = max(0, 4 - imageAttachments.count)
        for url in panel.urls.prefix(availableSlots) {
            guard let data = try? Data(contentsOf: url),
                  !data.isEmpty,
                  data.count <= 4_000_000,
                  NSImage(data: data) != nil else {
                attachmentStatus = "Images must be valid and no larger than 4 MB each."
                continue
            }
            imageAttachments.append(
                ImageAttachment(name: url.lastPathComponent, data: data)
            )
        }
        if panel.urls.count > availableSlots {
            attachmentStatus = "Up to four images can be attached to one request."
        }
    }

    func removeImage(_ image: ImageAttachment) {
        imageAttachments.removeAll { $0.id == image.id }
        if imageAttachments.isEmpty {
            attachmentStatus = ""
        }
    }

    func addGeneratedImage(data: Data) {
        guard imageAttachments.count < 4,
              !data.isEmpty,
              data.count <= 4_000_000,
              NSImage(data: data) != nil else {
            attachmentStatus = "The generated image could not be attached."
            return
        }
        imageAttachments.append(
            ImageAttachment(
                name: "generated-\(imageAttachments.count + 1).png",
                data: data
            )
        )
        attachmentStatus = "Generated locally. The image is attached and ready to save or send."
    }

    func generateImage() {
        guard !isGeneratingImage, imageAttachments.count < 4 else { return }
        let prompt = imageGenerationPrompt
        isGeneratingImage = true
        attachmentStatus = "Preparing local FLUX generation…"
        Task {
            if let data = await service.generateImage(prompt: prompt) {
                addGeneratedImage(data: data)
            } else {
                attachmentStatus = service.imageGenerationStatus.isEmpty
                    ? "Local image generation failed."
                    : service.imageGenerationStatus
            }
            isGeneratingImage = false
        }
    }

    func saveImage(_ image: ImageAttachment) {
        let panel = NSSavePanel()
        panel.title = "Save generated image"
        panel.nameFieldStringValue = image.name
        panel.allowedContentTypes = [.png, .jpeg]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            try image.data.write(to: url, options: .atomic)
            attachmentStatus = "Saved \(url.lastPathComponent)"
        } catch {
            attachmentStatus = "Unable to save the generated image."
        }
    }

    var imageGenerationPrompt: String {
        var sections: [String] = []
        let recentTurns = service.conversationHistory.suffix(4).map { turn in
            var text = "Developer: \(turn.objective)"
            if !turn.resultMessage.isEmpty {
                text += "\nAI Codex: \(turn.resultMessage)"
            }
            return text
        }
        if !recentTurns.isEmpty {
            sections.append(
                "Recent project discussion:\n" + recentTurns.joined(separator: "\n\n")
            )
        }
        let current = objective.trimmingCharacters(in: .whitespacesAndNewlines)
        if !current.isEmpty {
            sections.append("Current image request:\n\(current)")
        }
        let prompt = sections.joined(separator: "\n\n")
        if prompt.isEmpty {
            return "Create an image for the current software project"
        }
        return String(prompt.suffix(3_500))
    }

    func newTask() {
        selectedSection = .task
        activeTask = nil
        objective = ""
    }

    func rollbackActiveTask() {
        Task {
            rollbackStatus = await service.rollbackActiveTask()
            refreshProject()
        }
    }

    private var tasksFile: URL {
        let support = FileManager.default.urls(
            for: .applicationSupportDirectory,
            in: .userDomainMask
        ).first!
        return support
            .appendingPathComponent("AI Codex", isDirectory: true)
            .appendingPathComponent("tasks.json")
    }

    private func loadTasks() {
        guard let data = try? Data(contentsOf: tasksFile),
              let decoded = try? JSONDecoder().decode([LocalTask].self, from: data) else {
            return
        }
        tasks = decoded
    }

    private func saveTasks() {
        let directory = tasksFile.deletingLastPathComponent()
        try? FileManager.default.createDirectory(
            at: directory,
            withIntermediateDirectories: true
        )
        guard let data = try? JSONEncoder().encode(tasks) else { return }
        try? data.write(to: tasksFile, options: .atomic)
    }

    private func scanFiles(in root: URL) -> [EditableProjectFile] {
        let ignored = Set([".git", ".build", "node_modules", "vendor", "dist", ".venv", "__pycache__"])
        let keys: [URLResourceKey] = [.isRegularFileKey, .isDirectoryKey, .fileSizeKey]
        guard let enumerator = FileManager.default.enumerator(
            at: root,
            includingPropertiesForKeys: keys,
            options: [.skipsHiddenFiles, .skipsPackageDescendants]
        ) else { return [] }
        var files: [EditableProjectFile] = []
        for case let url as URL in enumerator {
            if ignored.contains(url.lastPathComponent) {
                enumerator.skipDescendants()
                continue
            }
            guard let values = try? url.resourceValues(forKeys: Set(keys)),
                  values.isRegularFile == true,
                  (values.fileSize ?? 0) <= 2_000_000,
                  isInsideProject(url, root: root) else { continue }
            let relative = String(url.path.dropFirst(root.path.count + 1))
            files.append(EditableProjectFile(relativePath: relative, url: url))
            if files.count >= 2_000 { break }
        }
        return files.sorted { $0.relativePath.localizedStandardCompare($1.relativePath) == .orderedAscending }
    }

    private func isInsideProject(_ candidate: URL, root: URL) -> Bool {
        let rootPath = root.standardizedFileURL.resolvingSymlinksInPath().path
        let candidatePath = candidate.standardizedFileURL.resolvingSymlinksInPath().path
        return candidatePath == rootPath || candidatePath.hasPrefix(rootPath + "/")
    }
}
