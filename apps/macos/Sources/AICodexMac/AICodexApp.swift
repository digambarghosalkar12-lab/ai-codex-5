import SwiftUI

@main
struct AICodexApp: App {
    @StateObject private var model = AppModel()

    var body: some Scene {
        WindowGroup {
            WorkspaceView()
                .environmentObject(model)
                .frame(minWidth: 980, minHeight: 650)
        }
        .windowStyle(.hiddenTitleBar)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("New Task") { model.newTask() }
                    .keyboardShortcut("n")
                Button("Open Project…") { model.chooseProject() }
                    .keyboardShortcut("o")
            }
            CommandMenu("Project") {
                Button("Refresh Project") { model.refreshProject() }
                    .keyboardShortcut("r")
            }
        }

        Settings {
            SettingsView()
                .environmentObject(model)
                .frame(width: 720, height: 680)
        }
    }
}
