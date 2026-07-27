import Foundation
import UserNotifications

final class NotificationManager {
    func requestAuthorization() {
        UNUserNotificationCenter.current().requestAuthorization(
            options: [.alert, .sound]
        ) { _, _ in }
    }

    func notifyTask(taskID: String, status: String, message: String) {
        let key = "aicodex.notification.\(taskID)"
        guard UserDefaults.standard.string(forKey: key) != status else { return }
        UserDefaults.standard.set(status, forKey: key)

        let content = UNMutableNotificationContent()
        content.title = status == "completed"
            ? "AI Codex task completed"
            : "AI Codex task \(status)"
        content.body = message.isEmpty
            ? "Open AI Codex to review the task."
            : String(message.prefix(220))
        content.sound = .default
        let request = UNNotificationRequest(
            identifier: "\(taskID)-\(status)",
            content: content,
            trigger: nil
        )
        UNUserNotificationCenter.current().add(request)
    }
}

