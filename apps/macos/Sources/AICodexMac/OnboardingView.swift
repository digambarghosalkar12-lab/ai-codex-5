import SwiftUI

private final class OnboardingState: ObservableObject {
    @Published var page = 0
    @Published var showModelConfirmation = false
}

struct OnboardingView: View {
    @EnvironmentObject private var model: AppModel
    @StateObject private var state = OnboardingState()

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Label("AI Codex Setup", systemImage: "checkmark.shield")
                    .font(.headline)
                Spacer()
                Text("\(state.page + 1) of 3")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            .padding(22)

            Divider()

            Group {
                switch state.page {
                case 0: welcome
                case 1: readiness
                default: completion
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)

            Divider()
            footer
                .padding(20)
        }
        .frame(width: 720, height: 590)
        .task {
            await model.service.ensureRunning()
            await model.service.refreshSetup()
        }
        .confirmationDialog(
            "Download the recommended coding model?",
            isPresented: $state.showModelConfirmation
        ) {
            Button("Download \(model.service.selectedProfile.capitalized) Model") {
                Task {
                    await model.service.installModels(includeOptional: false)
                    if model.service.setupSnapshot?.ready == true {
                        state.page = 2
                    }
                }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("This uses the network and can consume significant disk space. The model remains on this Mac.")
        }
    }

    private var welcome: some View {
        VStack(alignment: .leading, spacing: 24) {
            VStack(alignment: .leading, spacing: 8) {
                Text("Your local coding workspace")
                    .font(.system(size: 30, weight: .bold, design: .rounded))
                Text("This guide verifies the service, developer tools, local model runtime, and coding model before your first task.")
                    .font(.title3)
                    .foregroundStyle(.secondary)
            }

            VStack(alignment: .leading, spacing: 16) {
                assurance(
                    "Local by default",
                    "Project content and model requests stay on this Mac.",
                    "lock.shield"
                )
                assurance(
                    "Project-scoped access",
                    "AI Codex can observe and edit only the project you select.",
                    "folder.badge.gearshape"
                )
                assurance(
                    "Visible and reviewable",
                    "Commands, file operations, model work, and failures appear in Activity.",
                    "waveform.path.ecg"
                )
                assurance(
                    "You remain in control",
                    "Network downloads and sensitive operations require confirmation.",
                    "hand.raised"
                )
            }
        }
        .padding(42)
    }

    private var readiness: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: 4) {
                Text("Readiness check").font(.title.bold())
                if let snapshot = model.service.setupSnapshot {
                    Text(
                        "\(snapshot.memoryGB) GB memory · \(snapshot.freeDiskGB) GB free · "
                        + "\(snapshot.recommendedProfile.capitalized) profile"
                    )
                    .foregroundStyle(.secondary)
                } else {
                    Text("Inspecting this Mac…").foregroundStyle(.secondary)
                }
            }

            if model.service.maintenanceInProgress {
                VStack(alignment: .leading, spacing: 8) {
                    ProgressView()
                    Text(model.service.maintenanceProgress)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                .padding(.vertical, 8)
            }

            ScrollView {
                LazyVStack(spacing: 10) {
                    ForEach(model.service.setupSnapshot?.steps ?? []) { step in
                        setupStep(step)
                    }
                }
            }

            if let next = model.service.setupSnapshot?.nextAction {
                Text(nextActionText(next))
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .padding(32)
    }

    private var completion: some View {
        VStack(spacing: 22) {
            Image(systemName: "checkmark.circle.fill")
                .font(.system(size: 62))
                .foregroundStyle(.green)
            Text("Ready for local development")
                .font(.system(size: 30, weight: .bold, design: .rounded))
            Text("Choose a project, describe the outcome you want, and use Activity whenever you want the full operational detail.")
                .font(.title3)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .frame(maxWidth: 510)
            HStack(spacing: 18) {
                Label("Ask", systemImage: "text.bubble")
                Label("Plan", systemImage: "list.bullet.clipboard")
                Label("Code", systemImage: "hammer")
            }
            .foregroundStyle(.secondary)
        }
        .padding(48)
    }

    private var footer: some View {
        HStack {
            if state.page == 1 {
                Button("Run Safe Repair") {
                    Task { await model.service.applyOwnedSetup() }
                }
                .disabled(model.service.maintenanceInProgress)
                Button("Refresh") {
                    Task { await model.service.refreshSetup() }
                }
                .disabled(model.service.maintenanceInProgress)
                if needsModel {
                    Button("Install Coding Model…") {
                        state.showModelConfirmation = true
                    }
                    .disabled(model.service.maintenanceInProgress)
                }
            }
            Spacer()
            if state.page > 0 {
                Button("Back") { state.page -= 1 }
                    .disabled(model.service.maintenanceInProgress)
            }
            if state.page == 0 {
                Button("Continue") { state.page = 1 }
                    .buttonStyle(.borderedProminent)
                    .keyboardShortcut(.defaultAction)
            } else if state.page == 1 {
                Button("Set Up Later") { model.completeOnboarding() }
                Button("Continue") { state.page = 2 }
                    .buttonStyle(.borderedProminent)
                    .disabled(model.service.setupSnapshot?.ready != true)
                    .keyboardShortcut(.defaultAction)
            } else {
                Button("Open Workspace") { model.completeOnboarding() }
                    .buttonStyle(.borderedProminent)
                    .keyboardShortcut(.defaultAction)
            }
        }
    }

    private var needsModel: Bool {
        model.service.setupSnapshot?.steps.contains {
            $0.stepID == "coding_model" && $0.status != "ok"
        } == true
    }

    private func assurance(_ title: String, _ detail: String, _ icon: String) -> some View {
        HStack(alignment: .top, spacing: 14) {
            Image(systemName: icon)
                .frame(width: 24)
                .foregroundStyle(Color.accentColor)
            VStack(alignment: .leading, spacing: 3) {
                Text(title).font(.headline)
                Text(detail).foregroundStyle(.secondary)
            }
        }
    }

    private func setupStep(_ step: SetupSnapshot.Step) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: step.status == "ok"
                ? "checkmark.circle.fill"
                : step.status == "error"
                    ? "xmark.circle.fill"
                    : "exclamationmark.circle.fill")
                .foregroundStyle(step.status == "ok"
                    ? Color.green
                    : step.status == "error" ? Color.red : Color.orange)
            VStack(alignment: .leading, spacing: 3) {
                Text(step.title).font(.headline)
                Text(step.detail)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                if step.requiresConfirmation {
                    Text("Requires your confirmation")
                        .font(.caption2.weight(.medium))
                        .foregroundStyle(.orange)
                }
            }
            Spacer()
            Text(step.status == "ok" ? "Ready" : "Attention")
                .font(.caption.weight(.semibold))
        }
        .padding(12)
        .background(.secondary.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    private func nextActionText(_ action: String) -> String {
        switch action {
        case "install_git":
            return "Install Apple Command Line Tools, then refresh this check."
        case "install_ollama":
            return "Install and open the signed Ollama application, then refresh."
        case "pull_coding_model":
            return "Confirm the coding-model download to enable local tasks."
        case "start_service":
            return "Run Safe Repair to restore the owned background service."
        default:
            return "Review the item requiring attention, then refresh."
        }
    }
}
