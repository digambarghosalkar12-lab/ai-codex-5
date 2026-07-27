import SwiftUI

struct WorkspaceView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        Group {
            if model.project == nil {
                ProjectWelcomeView()
            } else {
                NavigationSplitView {
                    SidebarView()
                } content: {
                    content
                } detail: {
                    TaskContextView()
                }
                .navigationSplitViewStyle(.balanced)
                .toolbar {
                    ToolbarItem(placement: .navigation) {
                        ProjectIdentityView()
                    }
                    ToolbarItem(placement: .primaryAction) {
                        ServiceStatusView(service: model.service)
                    }
                }
            }
        }
        .background(Color(nsColor: .windowBackgroundColor))
        .task {
            if !model.showOnboarding {
                await model.service.ensureRunning()
            }
        }
        .sheet(isPresented: $model.showOnboarding) {
            OnboardingView()
                .environmentObject(model)
                .interactiveDismissDisabled()
        }
    }

    @ViewBuilder
    private var content: some View {
        switch model.selectedSection {
        case .task:
            TaskView()
        case .files:
            FilesView()
        case .changes:
            ChangesView()
        case .activity:
            ActivityView()
        case .terminal:
            TerminalView()
        case .history:
            HistoryView()
        }
    }
}

private struct ServiceStatusView: View {
    @ObservedObject var service: ServiceManager

    var body: some View {
        Menu {
            Button("Check service") { Task { await service.refresh() } }
            Button("Restart service") { Task { await service.restart() } }
            Button("Stop service") { Task { await service.stop() } }
        } label: {
            Label(
                service.status.label,
                systemImage: service.status.isRunning
                    ? "checkmark.circle.fill"
                    : "exclamationmark.circle"
            )
            .font(.caption)
            .foregroundStyle(service.status.isRunning ? Color.secondary : Color.orange)
        }
        .menuStyle(.borderlessButton)
    }
}

private struct ProjectWelcomeView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(spacing: 22) {
            ZStack {
                RoundedRectangle(cornerRadius: 20)
                    .fill(Color.primary)
                    .frame(width: 70, height: 70)
                Text("A")
                    .font(.system(size: 30, weight: .bold, design: .rounded))
                    .foregroundStyle(Color(nsColor: .windowBackgroundColor))
            }
            VStack(spacing: 8) {
                Text("AI Codex")
                    .font(.system(size: 34, weight: .bold, design: .rounded))
                Text("Local coding agent for your Mac")
                    .font(.title3)
                    .foregroundStyle(.secondary)
            }
            Text("Choose a project to ask questions, plan changes, and work through implementation with local models.")
                .multilineTextAlignment(.center)
                .foregroundStyle(.secondary)
                .frame(maxWidth: 490)
            VStack(spacing: 10) {
                if let recentProjectURL = model.recentProjectURL {
                    Button("Reopen \(recentProjectURL.lastPathComponent)") {
                        model.reopenRecentProject()
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                    .keyboardShortcut(.defaultAction)
                    Text(recentProjectURL.path)
                        .font(.caption)
                        .foregroundStyle(.tertiary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                        .frame(maxWidth: 460)
                }
                if model.recentProjectURL == nil {
                    Button("Open Project…") { model.chooseProject() }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.large)
                        .keyboardShortcut(.defaultAction)
                } else {
                    Button("Open Another Project…") { model.chooseProject() }
                        .buttonStyle(.bordered)
                        .controlSize(.large)
                }
            }
            HStack(spacing: 20) {
                Label("Runs locally", systemImage: "checkmark.shield")
                Label("Project scoped", systemImage: "folder.badge.gearshape")
                Label("Reviewable changes", systemImage: "arrow.left.arrow.right")
            }
            .font(.caption)
            .foregroundStyle(.secondary)
        }
        .padding(60)
    }
}

private struct SidebarView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Button {
                model.newTask()
            } label: {
                Label("New request", systemImage: "square.and.pencil")
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .buttonStyle(.borderedProminent)

            List(selection: $model.selectedSection) {
                Section {
                    ForEach(WorkspaceSection.allCases) { section in
                        Label(section.title, systemImage: section.systemImage)
                            .tag(section)
                    }
                }

                if let discussion = model.tasks.first(where: { $0.mode == .ask }) {
                    Section("Conversation") {
                        Button {
                            model.activeTask = discussion
                            model.selectedSection = .task
                        } label: {
                            VStack(alignment: .leading, spacing: 3) {
                                Text("Project discussion")
                                Text("Chat history")
                                    .font(.caption2)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        .buttonStyle(.plain)
                    }
                }

                let workTasks = model.tasks.filter { $0.mode != .ask }
                if !workTasks.isEmpty {
                    Section("Tasks") {
                        ForEach(workTasks.prefix(8)) { task in
                            Button {
                                model.activeTask = task
                                model.selectedSection = .task
                            } label: {
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(task.objective)
                                        .lineLimit(2)
                                    Text(task.mode.title)
                                        .font(.caption2)
                                        .foregroundStyle(.secondary)
                                }
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
            }
            .listStyle(.sidebar)

            if let project = model.project {
                VStack(alignment: .leading, spacing: 5) {
                    Text("PROJECT")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(.tertiary)
                    Text(project.name).font(.caption.weight(.semibold))
                    Text(project.languages.isEmpty ? "Project type not detected" : project.languages.joined(separator: " · "))
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                }
                .padding(.horizontal, 8)
                .padding(.bottom, 8)
            }
        }
        .padding(.top, 8)
        .navigationSplitViewColumnWidth(min: 190, ideal: 230, max: 290)
    }
}

private struct ProjectIdentityView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        if let project = model.project {
            HStack(spacing: 7) {
                Circle().fill(.green).frame(width: 7, height: 7)
                Text(project.name).font(.subheadline.weight(.semibold))
                if model.isInspecting {
                    ProgressView().controlSize(.small)
                }
            }
        }
    }
}

private struct TaskView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                HStack {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("Project conversation")
                            .font(.title.bold())
                        Text("Chat, plan, and run coding work without leaving this thread.")
                            .foregroundStyle(.secondary)
                    }
                    Spacer()
                    if ["queued", "running"].contains(model.service.agentStatus) {
                        Label("Working in background", systemImage: "gearshape.2")
                            .font(.caption.weight(.medium))
                            .foregroundStyle(.orange)
                    }
                }

                if model.service.conversationHistory.isEmpty,
                   model.activeTask == nil {
                    Text("Start with a question or describe what you want to build.")
                        .foregroundStyle(.secondary)
                        .padding(.vertical, 28)
                }

                ForEach(model.service.conversationHistory) { turn in
                    conversationTurn(turn)
                }

                ForEach(model.service.backgroundTasks) { task in
                    backgroundWork(task)
                }

                composer
            }
            .frame(maxWidth: 760)
            .padding(.horizontal, 36)
            .padding(.vertical, 36)
            .frame(maxWidth: .infinity)
        }
        .navigationTitle("Conversation")
    }

    private var composer: some View {
        VStack(alignment: .leading, spacing: 18) {
            VStack(spacing: 12) {
                TextEditor(text: $model.objective)
                    .font(.body)
                    .scrollContentBackground(.hidden)
                    .frame(minHeight: 90)
                    .padding(8)
                    .overlay(alignment: .topLeading) {
                        if model.objective.isEmpty {
                            Text("Message AI Codex…")
                                .foregroundStyle(.tertiary)
                                .padding(.horizontal, 14)
                                .padding(.vertical, 16)
                                .allowsHitTesting(false)
                        }
                    }

                if !model.imageAttachments.isEmpty {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 8) {
                            ForEach(model.imageAttachments) { image in
                                HStack(spacing: 6) {
                                    if let preview = NSImage(data: image.data) {
                                        Image(nsImage: preview)
                                            .resizable()
                                            .scaledToFill()
                                            .frame(width: 34, height: 34)
                                            .clipShape(RoundedRectangle(cornerRadius: 6))
                                    } else {
                                        Image(systemName: "photo")
                                    }
                                    Text(image.name)
                                        .lineLimit(1)
                                    Button {
                                        model.saveImage(image)
                                    } label: {
                                        Image(systemName: "square.and.arrow.down")
                                    }
                                    .buttonStyle(.plain)
                                    .accessibilityLabel("Save \(image.name)")
                                    Button {
                                        model.removeImage(image)
                                    } label: {
                                        Image(systemName: "xmark.circle.fill")
                                    }
                                    .buttonStyle(.plain)
                                    .accessibilityLabel("Remove \(image.name)")
                                }
                                .font(.caption)
                                .padding(.horizontal, 9)
                                .padding(.vertical, 6)
                                .background(.secondary.opacity(0.1), in: Capsule())
                            }
                        }
                        .padding(.horizontal, 10)
                    }
                }

                HStack {
                    Button {
                        model.chooseImages()
                    } label: {
                        Label("Attach image", systemImage: "paperclip")
                    }
                    .buttonStyle(.plain)
                    .disabled(model.imageAttachments.count >= 4 || model.isSubmitting)

                    Button {
                        model.generateImage()
                    } label: {
                        Label(
                            model.isGeneratingImage ? "Generating…" : "Generate image",
                            systemImage: "photo.badge.plus"
                        )
                    }
                    .buttonStyle(.plain)
                    .disabled(
                        model.imageAttachments.count >= 4
                        || model.isSubmitting
                        || model.isGeneratingImage
                    )
                    .help("Generate directly with local FLUX.1 Schnell")

                    Label(
                        "AI Codex decides whether to discuss, plan, or edit",
                        systemImage: "wand.and.sparkles"
                    )
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    Spacer()

                    if model.isSubmitting {
                        ProgressView()
                            .controlSize(.small)
                    }
                    Button(model.isSubmitting ? "Starting…" : "Send") {
                        model.createTask()
                    }
                        .buttonStyle(.borderedProminent)
                        .disabled(
                            model.isSubmitting
                            || model.isGeneratingImage
                            || model.objective.trimmingCharacters(
                                in: .whitespacesAndNewlines
                            ).isEmpty
                        )
                }
                .padding([.horizontal, .bottom], 10)
            }
            .background(.background)
            .clipShape(RoundedRectangle(cornerRadius: 14))
            .overlay {
                RoundedRectangle(cornerRadius: 14)
                    .stroke(Color(nsColor: .separatorColor))
            }
            .shadow(color: .black.opacity(0.05), radius: 18, y: 8)

            if !model.attachmentStatus.isEmpty {
                Text(model.attachmentStatus)
                    .font(.caption)
                    .foregroundStyle(.orange)
            }

            if model.isGeneratingImage {
                HStack(spacing: 8) {
                    ProgressView()
                        .controlSize(.small)
                    Text(model.service.imageGenerationStatus)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
        }
    }

    private func conversationTurn(_ turn: ServiceTaskHistory) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .top, spacing: 10) {
                Image(systemName: "person.crop.circle.fill")
                    .foregroundStyle(.secondary)
                Text(turn.objective)
                    .textSelection(.enabled)
                Spacer(minLength: 20)
                Text(turn.mode == "ask" ? "Chat" : turn.mode.capitalized)
                    .font(.caption2.weight(.semibold))
                    .padding(.horizontal, 7)
                    .padding(.vertical, 3)
                    .background(.secondary.opacity(0.1), in: Capsule())
            }

            HStack(alignment: .top, spacing: 10) {
                Image(systemName: "sparkles")
                    .foregroundStyle(.green)
                VStack(alignment: .leading, spacing: 8) {
                    if turn.resultMessage.isEmpty {
                        Text(turn.status.capitalized)
                            .foregroundStyle(.secondary)
                    } else {
                        Text(turn.resultMessage)
                            .textSelection(.enabled)
                    }
                    HStack(spacing: 10) {
                        Text(turn.status.capitalized)
                        Text("·")
                        Text("\(turn.eventCount) activity events")
                        Button("Inspect") {
                            Task { await model.service.selectHistoryTask(turn) }
                            model.selectedSection = .activity
                        }
                        .buttonStyle(.link)
                    }
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
            }
        }
        .padding(16)
        .background(.secondary.opacity(0.055), in: RoundedRectangle(cornerRadius: 14))
    }

    private func activeWork(_ task: LocalTask) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                ProgressView().controlSize(.small)
                Text(model.service.agentStatus == "paused" ? "Work paused" : "Working on this request")
                    .font(.headline)
                Spacer()
                Text(task.mode.title)
                    .font(.caption.weight(.semibold))
            }
            Text(task.objective)
                .foregroundStyle(.secondary)
            Text(latestActivityTitle)
                .font(.callout)
            HStack {
                Button("View activity") { model.selectedSection = .activity }
                if ["queued", "running"].contains(model.service.agentStatus) {
                    Button("Pause") {
                        Task { await model.service.pauseActiveTask() }
                    }
                    Button("Cancel", role: .destructive) {
                        Task { await model.service.cancelActiveTask() }
                    }
                } else {
                    Button("Resume") {
                        Task { await model.service.resumeActiveTask() }
                    }
                }
            }
        }
        .padding(16)
        .background(.orange.opacity(0.08), in: RoundedRectangle(cornerRadius: 14))
        .overlay {
            RoundedRectangle(cornerRadius: 14)
                .stroke(.orange.opacity(0.22))
        }
    }

    private func backgroundWork(_ task: ServiceTaskHistory) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                if task.status == "running" || task.status == "queued" {
                    ProgressView().controlSize(.small)
                } else {
                    Image(systemName: "pause.circle")
                }
                Text(task.status == "paused" ? "Work paused" : "Working in background")
                    .font(.headline)
                Spacer()
                Text(task.mode == "ask" ? "Chat" : task.mode.capitalized)
                    .font(.caption.weight(.semibold))
            }
            Text(task.objective)
                .foregroundStyle(.secondary)
            HStack {
                Text("\(task.eventCount) activity events")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                Button("Open activity") {
                    Task { await model.service.selectHistoryTask(task) }
                    model.selectedSection = .activity
                }
                .buttonStyle(.link)
            }
        }
        .padding(16)
        .background(.orange.opacity(0.08), in: RoundedRectangle(cornerRadius: 14))
        .overlay {
            RoundedRectangle(cornerRadius: 14)
                .stroke(.orange.opacity(0.22))
        }
    }

    private func taskSummary(_ task: LocalTask) -> some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack {
                Text(task.mode.title)
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, 9)
                    .padding(.vertical, 5)
                    .background(.green.opacity(0.12), in: Capsule())
                Spacer()
                Text(task.createdAt, style: .time)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Text(task.objective)
                .font(.title2.weight(.semibold))
            Divider()
            Label(model.service.agentStatus.capitalized, systemImage: statusIcon)
                .foregroundStyle(.secondary)
            if !model.service.agentResult.isEmpty {
                Text(model.service.agentResult)
                    .font(.body)
                    .textSelection(.enabled)
            } else {
                HStack(spacing: 10) {
                    ProgressView().controlSize(.small)
                    Text(latestActivityTitle)
                        .font(.callout)
                        .foregroundStyle(.secondary)
                }
            }
            HStack {
                Button("View full activity") {
                    model.selectedSection = .activity
                }
                Button("Review changes") {
                    model.refreshProject()
                    model.selectedSection = .changes
                }
                if ["queued", "running"].contains(model.service.agentStatus) {
                    Button("Pause task") {
                        Task { await model.service.pauseActiveTask() }
                    }
                    Button("Cancel task", role: .destructive) {
                        Task { await model.service.cancelActiveTask() }
                    }
                }
                if ["paused", "interrupted"].contains(model.service.agentStatus) {
                    Button("Resume task") {
                        Task { await model.service.resumeActiveTask() }
                    }
                    .buttonStyle(.borderedProminent)
                }
            }
            ForEach(model.service.pendingApprovals) { approval in
                ApprovalCard(approval: approval, service: model.service)
            }
            Button("Start another task") { model.newTask() }
        }
    }

    private var latestActivityTitle: String {
        model.service.activities.last?.title ?? "Waiting for the local agent…"
    }

    private var statusIcon: String {
        switch model.service.agentStatus {
        case "completed": return "checkmark.circle.fill"
        case "failed": return "xmark.circle.fill"
        default: return "clock"
        }
    }
}

private struct ApprovalCard: View {
    let approval: ManagedApproval
    @ObservedObject var service: ServiceManager

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("Approval required: \(approval.operation)", systemImage: "hand.raised.fill")
                .font(.headline)
            Text(approval.reason).foregroundStyle(.secondary)
            HStack {
                Button("Approve") {
                    Task { await service.decideApproval(approval, decision: "approved") }
                }
                .buttonStyle(.borderedProminent)
                Button("Deny", role: .destructive) {
                    Task { await service.decideApproval(approval, decision: "denied") }
                }
            }
        }
        .padding(14)
        .background(.orange.opacity(0.1), in: RoundedRectangle(cornerRadius: 10))
    }
}

private struct ChangesView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack {
                VStack(alignment: .leading) {
                    Text("Changes").font(.largeTitle.bold())
                    Text("Task-owned changes are separated from the developer's existing working tree.")
                        .foregroundStyle(.secondary)
                }
                Spacer()
                if !model.service.taskChangedFiles.isEmpty {
                    Button("Undo All Task Changes", role: .destructive) {
                        model.showRollbackConfirmation = true
                    }
                }
            }
            if !model.service.taskChangedFiles.isEmpty {
                Picker("Diff presentation", selection: $model.diffPresentation) {
                    Text("Unified").tag("unified")
                    Text("Side by side").tag("split")
                }
                .pickerStyle(.segmented)
                .frame(width: 240)
                List(model.service.taskChangedFiles) { file in
                    VStack(alignment: .leading, spacing: 7) {
                        HStack {
                            Text(file.path).font(.headline)
                            Spacer()
                            Text(file.status == "task_version" ? "Task version" : "Changed externally")
                                .font(.caption)
                                .foregroundStyle(file.status == "task_version" ? .green : .orange)
                            Button("Undo File", role: .destructive) {
                                Task {
                                    model.rollbackStatus = await model.service.reviewFile(
                                        file,
                                        decision: "rejected"
                                    )
                                    model.refreshProject()
                                }
                            }
                        }
                        DiffPresentationView(
                            diff: file.diff,
                            presentation: model.diffPresentation
                        )
                        ForEach(file.hunks) { hunk in
                            HStack {
                                Text(hunk.hunkID)
                                    .font(.caption2)
                                    .foregroundStyle(.secondary)
                                Spacer()
                                Button("Undo Hunk", role: .destructive) {
                                    Task {
                                        model.rollbackStatus = await model.service.reviewHunk(
                                            file: file,
                                            hunk: hunk,
                                            decision: "rejected"
                                        )
                                        model.refreshProject()
                                    }
                                }
                            }
                        }
                    }
                    .padding(.vertical, 5)
                }
            } else if let files = model.project?.changedFiles, !files.isEmpty {
                Text("No active task changes. Existing working-tree changes:")
                    .foregroundStyle(.secondary)
                List(files, id: \.self) { file in
                    Text(file).font(.system(.body, design: .monospaced))
                }
            } else {
                EmptyStateView(
                    title: "No changes",
                    systemImage: "checkmark.circle",
                    description: "The project working tree is clean."
                )
            }
        }
        .padding(30)
        .navigationTitle("Changes")
        .confirmationDialog(
            "Undo this task's changes?",
            isPresented: $model.showRollbackConfirmation
        ) {
            Button("Undo All Task Changes", role: .destructive) {
                model.rollbackActiveTask()
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("Files still matching the agent's version will return to their pre-task state. New files will be removed. Later developer edits are preserved as conflicts.")
        }
        .overlay(alignment: .bottom) {
            if !model.rollbackStatus.isEmpty {
                Text(model.rollbackStatus)
                    .font(.caption)
                    .padding(10)
                    .background(.regularMaterial, in: Capsule())
                    .padding()
            }
        }
    }
}

private struct DiffPresentationView: View {
    let diff: String
    let presentation: String

    var body: some View {
        if presentation == "split" {
            HStack(alignment: .top, spacing: 8) {
                diffColumn(lines: removedLines, color: .red)
                Divider()
                diffColumn(lines: addedLines, color: .green)
            }
        } else {
            Text(diff)
                .font(.system(.caption, design: .monospaced))
                .textSelection(.enabled)
                .lineLimit(30)
        }
    }

    private var contentLines: [String] {
        diff.split(separator: "\n", omittingEmptySubsequences: false)
            .map(String.init)
            .filter { !$0.hasPrefix("---") && !$0.hasPrefix("+++") }
    }

    private var removedLines: [String] {
        contentLines.compactMap { line in
            line.hasPrefix("-") ? String(line.dropFirst()) :
                line.hasPrefix("+") ? nil :
                line.hasPrefix("@@") ? line : String(line.dropFirst(line.hasPrefix(" ") ? 1 : 0))
        }
    }

    private var addedLines: [String] {
        contentLines.compactMap { line in
            line.hasPrefix("+") ? String(line.dropFirst()) :
                line.hasPrefix("-") ? nil :
                line.hasPrefix("@@") ? line : String(line.dropFirst(line.hasPrefix(" ") ? 1 : 0))
        }
    }

    private func diffColumn(lines: [String], color: Color) -> some View {
        Text(lines.joined(separator: "\n"))
            .font(.system(.caption, design: .monospaced))
            .textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .topLeading)
            .padding(6)
            .background(color.opacity(0.07), in: RoundedRectangle(cornerRadius: 5))
            .lineLimit(30)
    }
}

private struct FilesView: View {
    @EnvironmentObject private var model: AppModel

    private var filteredFiles: [EditableProjectFile] {
        model.fileQuery.isEmpty
            ? model.projectFiles
            : model.projectFiles.filter {
                $0.relativePath.localizedCaseInsensitiveContains(model.fileQuery)
            }
    }

    var body: some View {
        HSplitView {
            VStack(spacing: 0) {
                TextField("Filter files", text: $model.fileQuery)
                    .textFieldStyle(.roundedBorder)
                    .padding(10)
                List(
                    filteredFiles,
                    selection: Binding(
                        get: { model.selectedFile?.id },
                        set: { identifier in
                            guard let identifier,
                                  let file = model.projectFiles.first(where: { $0.id == identifier }) else {
                                return
                            }
                            model.selectFile(file)
                        }
                    )
                ) { file in
                    Label(file.relativePath, systemImage: "doc.text")
                        .tag(file.id)
                        .lineLimit(1)
                }
            }
            .frame(minWidth: 210, idealWidth: 280)

            if let file = model.selectedFile {
                VStack(spacing: 0) {
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(file.relativePath)
                                .font(.headline)
                                .lineLimit(1)
                            Text(model.fileStatus)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                        Button("Reload") { model.selectFile(file) }
                        Button("Save") { model.saveSelectedFile() }
                            .buttonStyle(.borderedProminent)
                            .disabled(!model.fileHasUnsavedChanges)
                            .keyboardShortcut("s")
                    }
                    .padding(12)
                    Divider()
                    TextEditor(text: $model.fileContent)
                        .font(.system(.body, design: .monospaced))
                        .onChange(of: model.fileContent) { _ in model.markFileEdited() }
                        .padding(8)
                }
                .frame(minWidth: 420)
            } else {
                EmptyStateView(
                    title: "Choose a file",
                    systemImage: "doc.text.magnifyingglass",
                    description: "Files are read and edited only inside the selected project."
                )
                .frame(minWidth: 420)
            }
        }
        .navigationTitle("Files")
    }
}

private struct ActivityView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                VStack(alignment: .leading) {
                    Text("Activity").font(.largeTitle.bold())
                    Text("Model requests, file operations, commands, results, retries, and errors.")
                        .foregroundStyle(.secondary)
                }
                Spacer()
                Button("Refresh") {
                    Task { await model.service.refreshAgent() }
                }
            }
            if !model.service.runningProcesses.isEmpty {
                HStack(spacing: 10) {
                    Text("RUNNING NOW")
                        .font(.caption2.weight(.bold))
                        .foregroundStyle(.secondary)
                    ForEach(model.service.runningProcesses, id: \.self) { process in
                        Label(process, systemImage: "circle.fill")
                            .font(.caption)
                            .foregroundStyle(.green)
                    }
                }
                .padding(10)
                .background(.green.opacity(0.08), in: RoundedRectangle(cornerRadius: 8))
            }
            if model.service.activities.isEmpty {
                EmptyStateView(
                    title: "No task activity",
                    systemImage: "waveform.path.ecg",
                    description: "Task events will appear here."
                )
            } else {
                List(model.service.activities) { event in
                    HStack(alignment: .top, spacing: 12) {
                        Image(systemName: activityIcon(event.eventType))
                            .foregroundStyle(activityColor(event.status))
                            .frame(width: 18)
                        VStack(alignment: .leading, spacing: 5) {
                            HStack {
                                Text(event.title).font(.headline)
                                Spacer()
                                Text("#\(event.sequence)")
                                    .font(.caption2)
                                    .foregroundStyle(.tertiary)
                            }
                            if !event.detail.isEmpty {
                                Text(event.detail)
                                    .font(.system(
                                        .caption,
                                        design: event.eventType == "command_result"
                                            ? .monospaced
                                            : .default
                                    ))
                                    .foregroundStyle(.secondary)
                                    .textSelection(.enabled)
                                    .lineLimit(12)
                            }
                            if let modelName = event.metadata["model"]?.stringValue {
                                HStack(spacing: 8) {
                                    Text(modelName)
                                    if let milliseconds = event.metadata["duration_ms"]?.integerValue {
                                        Text(
                                            String(
                                                format: "%.1f s",
                                                Double(milliseconds) / 1_000
                                            )
                                        )
                                    }
                                }
                                .font(.caption2.monospaced())
                                .foregroundStyle(.secondary)
                            }
                        }
                    }
                    .padding(.vertical, 5)
                }
            }
        }
        .padding(30)
        .navigationTitle("Activity")
    }

    private func activityIcon(_ type: String) -> String {
        switch type {
        case "model": return "brain"
        case "vision": return "eye"
        case "embedding": return "point.3.connected.trianglepath.dotted"
        case "file_read": return "doc.text.magnifyingglass"
        case "file_edit": return "pencil.and.outline"
        case "search": return "magnifyingglass"
        case "command", "command_result": return "terminal"
        case "error": return "exclamationmark.triangle"
        case "completion": return "checkmark.circle"
        default: return "circle.fill"
        }
    }

    private func activityColor(_ status: String) -> Color {
        switch status {
        case "failed": return .red
        case "running", "queued": return .orange
        default: return .green
        }
    }
}

private struct TerminalView: View {
    @EnvironmentObject private var model: AppModel

    private var terminalEvents: [AgentActivity] {
        model.service.activities.filter {
            ["command", "command_result"].contains($0.eventType)
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                VStack(alignment: .leading) {
                    Text("Terminal").font(.largeTitle.bold())
                    Text("Commands are selected by typed policy and executed inside the project.")
                        .foregroundStyle(.secondary)
                }
                Spacer()
                if let resources = model.service.resources {
                    Text(
                        String(
                            format: "Service %.1f%% CPU · %d MB",
                            resources.service.cpuPercent,
                            resources.service.memoryMB
                        )
                    )
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
            }
            if terminalEvents.isEmpty {
                EmptyStateView(
                    title: "No commands yet",
                    systemImage: "terminal",
                    description: "Validation and approved command output will stream here."
                )
            } else {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 14) {
                        ForEach(terminalEvents) { event in
                            VStack(alignment: .leading, spacing: 6) {
                                HStack {
                                    Image(systemName: event.status == "failed" ? "xmark.circle" : "chevron.right")
                                    Text(event.title).font(.headline)
                                    Spacer()
                                    Text("#\(event.sequence)")
                                        .font(.caption2)
                                        .foregroundStyle(.secondary)
                                }
                                if !event.detail.isEmpty {
                                    Text(event.detail)
                                        .font(.system(.caption, design: .monospaced))
                                        .textSelection(.enabled)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                }
                            }
                            .padding(12)
                            .background(Color.black.opacity(0.88), in: RoundedRectangle(cornerRadius: 8))
                            .foregroundStyle(Color.white)
                        }
                    }
                }
            }
        }
        .padding(30)
        .navigationTitle("Terminal")
        .task { await model.service.refreshResources() }
    }
}

private struct HistoryView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text("Task History").font(.largeTitle.bold())
            HStack {
                TextField("Search objectives", text: $model.historyQuery)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit {
                        Task { await model.service.refreshHistory(query: model.historyQuery) }
                    }
                Button("Search") {
                    Task { await model.service.refreshHistory(query: model.historyQuery) }
                }
                Button("Clear") {
                    model.historyQuery = ""
                    Task { await model.service.refreshHistory() }
                }
            }
            if model.service.taskHistory.isEmpty {
                EmptyStateView(
                    title: "No matching tasks",
                    systemImage: "clock.arrow.circlepath",
                    description: "Completed, failed, paused, and interrupted tasks remain searchable locally."
                )
            } else {
                List(model.service.taskHistory) { task in
                    Button {
                        Task {
                            await model.service.selectHistoryTask(task)
                            model.selectedSection = .activity
                        }
                    } label: {
                        HStack(alignment: .top) {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(task.objective)
                                    .font(.headline)
                                    .lineLimit(2)
                                Text("\(task.mode.capitalized) · \(task.project)")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            Spacer()
                            VStack(alignment: .trailing, spacing: 4) {
                                Text(task.status.capitalized)
                                Text("\(task.eventCount) events")
                                    .font(.caption2)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        .padding(.vertical, 5)
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(30)
        .navigationTitle("History")
        .task { await model.service.refreshHistory() }
    }
}

private struct TaskContextView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            Text("TASK CONTEXT")
                .font(.caption2.weight(.bold))
                .tracking(1.2)
                .foregroundStyle(.secondary)
            if let project = model.project {
                context("Mode", model.mode.title)
                context("Git status", project.gitSummary)
                context("Branch", project.branch?.isEmpty == false ? project.branch! : "—")
                context("Validation", project.testCommand ?? "Not detected")
                context(
                    "Model profile",
                    model.service.selectedProfile.capitalized
                )
                if !model.service.routingModel.isEmpty {
                    context(
                        "Task intelligence",
                        "\(model.service.routingComplexity.capitalized) · "
                        + model.service.routingModel
                    )
                    Text(model.service.routingReason)
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .lineLimit(4)
                }
                if let resources = model.service.resources {
                    context(
                        "Service resources",
                        String(
                            format: "%.1f%% CPU · %d MB",
                            resources.service.cpuPercent,
                            resources.service.memoryMB
                        )
                    )
                    context(
                        "Ollama resources",
                        String(
                            format: "%.1f%% CPU · %d MB",
                            resources.ollama.cpuPercent,
                            resources.ollama.memoryMB
                        )
                    )
                }
                ServiceContextView(service: model.service)
                Spacer()
                Button("Refresh Project") { model.refreshProject() }
                    .buttonStyle(.borderless)
            }
        }
        .padding(22)
        .navigationSplitViewColumnWidth(min: 210, ideal: 250, max: 310)
    }

    private func context(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label).font(.caption).foregroundStyle(.secondary)
            Text(value).font(.subheadline.weight(.medium))
        }
    }
}

private struct ServiceContextView: View {
    @ObservedObject var service: ServiceManager

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("Local service")
                .font(.caption)
                .foregroundStyle(.secondary)
            Text(service.status.label)
                .font(.subheadline.weight(.medium))
            if !service.detail.isEmpty {
                Text(service.detail)
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .lineLimit(3)
            }
        }
    }
}

struct SettingsView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        Form {
            Section("Local runtime") {
                ServiceSettingsView(service: model.service)
                LabeledContent("Data policy", value: "Local only")
                LabeledContent("This Mac", value: model.service.hardwareSummary)
            }
            LifecycleSettingsView(
                service: model.service,
                showModelInstallConfirmation: $model.showModelInstallConfirmation,
                includeOptionalModels: $model.includeOptionalModels,
                showUpdateConfirmation: $model.showUpdateConfirmation,
                showUpdateRollbackConfirmation: $model.showUpdateRollbackConfirmation
            )
            Section("Components") {
                if model.service.components.isEmpty {
                    Text("Run Check Components to inspect the installation.")
                        .foregroundStyle(.secondary)
                } else {
                    ForEach(model.service.components) { component in
                        HStack {
                            Image(
                                systemName: component.status == "ok"
                                    ? "checkmark.circle.fill"
                                    : component.status == "error"
                                        ? "xmark.circle.fill"
                                        : "exclamationmark.circle.fill"
                            )
                            .foregroundStyle(
                                component.status == "ok"
                                    ? Color.green
                                    : component.status == "error"
                                        ? Color.red
                                        : Color.orange
                            )
                            VStack(alignment: .leading) {
                                Text(component.name)
                                Text(component.detail)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            Spacer()
                            if let version = component.installedVersion {
                                Text(version)
                                    .font(.caption2)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(1)
                            }
                        }
                    }
                }
            }
            Section("Agent Quality") {
                if let report = model.service.qualityReport {
                    HStack {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("\(report.score)% quality gate")
                                .font(.headline)
                            Text(
                                "\(report.passed) of \(report.total) checks passed"
                                + (report.liveModelTested ? " · live model included" : "")
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                        }
                        Spacer()
                        Image(
                            systemName: report.gatePassed
                                ? "checkmark.seal.fill"
                                : "xmark.octagon.fill"
                        )
                        .foregroundStyle(report.gatePassed ? Color.green : Color.red)
                    }
                    ForEach(report.cases.filter { !$0.passed }) { qualityCase in
                        VStack(alignment: .leading, spacing: 2) {
                            Text(qualityCase.caseID).font(.subheadline.weight(.semibold))
                            Text(qualityCase.detail)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                } else {
                    Text("Run the quality gate to verify routing, context, protocol, and tool safety.")
                        .foregroundStyle(.secondary)
                }
                Toggle(
                    "Include a live local-model protocol check",
                    isOn: $model.includeLiveModelEvaluation
                )
                Button("Run Agent Quality Gate") {
                    Task {
                        await model.service.evaluateAgentQuality(
                            liveModel: model.includeLiveModelEvaluation
                        )
                    }
                }
                .disabled(model.service.maintenanceInProgress)
            }
            Section("Troubleshooting") {
                if model.service.maintenanceInProgress {
                    ProgressView(model.service.maintenanceProgress)
                }
                HStack {
                    Button("Run Diagnostics") {
                        Task {
                            await model.service.refreshLifecycle()
                            await model.service.refreshSetup()
                        }
                    }
                    Button("Repair Owned Components") {
                        Task { await model.service.applyOwnedSetup() }
                    }
                    Button("Reveal Service Log") {
                        model.service.revealServiceLogs()
                    }
                    Button("Support Bundle…") {
                        Task { await model.service.createSupportBundle() }
                    }
                }
                Button("Open Setup Guide") {
                    model.showOnboarding = true
                }
                if !model.service.maintenanceStatus.isEmpty {
                    Text(model.service.maintenanceStatus)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .textSelection(.enabled)
                }
            }
        }
        .formStyle(.grouped)
        .padding()
        .task {
            await model.service.refreshLifecycle()
            await model.service.refreshSetup()
            await model.service.checkForUpdates()
            await model.service.refreshQuality()
        }
    }
}

private struct LifecycleSettingsView: View {
    @ObservedObject var service: ServiceManager
    @Binding var showModelInstallConfirmation: Bool
    @Binding var includeOptionalModels: Bool
    @Binding var showUpdateConfirmation: Bool
    @Binding var showUpdateRollbackConfirmation: Bool

    var body: some View {
        Section("Setup & Maintenance") {
            Picker(
                "Model profile",
                selection: Binding(
                    get: { service.selectedProfile },
                    set: { profile in Task { await service.setModelProfile(profile) } }
                )
            ) {
                Text("Efficient").tag("efficient")
                Text("Balanced").tag("balanced")
                Text("Maximum Intelligence").tag("maximum")
            }

            Toggle("Include vision and embedding models", isOn: $includeOptionalModels)

            HStack {
                Button("Check Components") {
                    Task { await service.refreshLifecycle() }
                }
                Button("Repair") {
                    Task { await service.repair() }
                }
                Button("Check for Updates") {
                    Task { await service.checkForUpdates() }
                }
                Button("Install Models") {
                    showModelInstallConfirmation = true
                }
            }

            if let update = service.updateSnapshot {
                LabeledContent("Installed version", value: update.currentVersion)
                if update.configured, let release = update.release {
                    LabeledContent(
                        "Update channel",
                        value: "\(release.channel.capitalized) · \(release.architecture)"
                    )
                    if update.updateAvailable {
                        VStack(alignment: .leading, spacing: 5) {
                            Text("AI Codex \(release.version) is cryptographically verified.")
                                .font(.headline)
                            if !release.notes.isEmpty {
                                Text(release.notes)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            Button("Install Verified Update…") {
                                showUpdateConfirmation = true
                            }
                            .disabled(service.maintenanceInProgress)
                        }
                    }
                }
                if update.rollbackAvailable {
                    Button("Restore Previous Version…", role: .destructive) {
                        showUpdateRollbackConfirmation = true
                    }
                    .disabled(service.maintenanceInProgress)
                }
            }
            if service.desktopRestartRecommended {
                Button("Restart AI Codex") {
                    service.restartDesktopApplication()
                }
                .buttonStyle(.borderedProminent)
            }

            if !service.maintenanceStatus.isEmpty {
                Text(service.maintenanceStatus)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .textSelection(.enabled)
            }
        }
        .confirmationDialog(
            "Download local models?",
            isPresented: $showModelInstallConfirmation
        ) {
            Button("Download \(service.selectedProfile.capitalized) Models") {
                Task { await service.installModels(includeOptional: includeOptionalModels) }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("Model downloads can use significant disk space and network bandwidth.")
        }
        .confirmationDialog(
            "Install this verified update?",
            isPresented: $showUpdateConfirmation
        ) {
            Button("Install and Health-Check") {
                Task { await service.installVerifiedUpdate() }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("AI Codex will verify its signature and checksum, snapshot the current app and runtime, install transactionally, and roll back automatically if health checks fail.")
        }
        .confirmationDialog(
            "Restore the previous AI Codex version?",
            isPresented: $showUpdateRollbackConfirmation
        ) {
            Button("Restore Previous Version", role: .destructive) {
                Task { await service.rollbackVerifiedUpdate() }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("The current app and runtime will be replaced by the retained rollback snapshot.")
        }
    }
}

private struct ServiceSettingsView: View {
    @ObservedObject var service: ServiceManager

    var body: some View {
        LabeledContent("Status", value: service.status.label)
        LabeledContent("Lifecycle", value: service.lifecycleMode)
        LabeledContent("Credential", value: service.credentialBackend)
        if !service.serviceLimits.isEmpty {
            LabeledContent("Safety limits", value: service.serviceLimits)
        }
        HStack {
            Button("Start") { Task { await service.ensureRunning() } }
            Button("Restart") { Task { await service.restart() } }
            Button("Stop") { Task { await service.stop() } }
            Button("Create Support Bundle") {
                Task { await service.createSupportBundle() }
            }
        }
    }
}

private struct EmptyStateView: View {
    let title: String
    let systemImage: String
    let description: String

    var body: some View {
        VStack(spacing: 12) {
            Image(systemName: systemImage)
                .font(.system(size: 34))
                .foregroundStyle(.secondary)
            Text(title).font(.title3.weight(.semibold))
            Text(description)
                .font(.callout)
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .padding(40)
    }
}
