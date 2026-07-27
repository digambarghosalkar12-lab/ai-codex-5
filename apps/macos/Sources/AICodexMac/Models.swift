import Foundation

struct ImageAttachment: Identifiable {
    let id = UUID()
    let name: String
    let data: Data
}

enum AgentMode: String, CaseIterable, Identifiable, Codable {
    case ask
    case plan
    case code

    var id: String { rawValue }
    var title: String { self == .ask ? "Chat" : rawValue.capitalized }

    var explanation: String {
        switch self {
        case .ask: return "Chat naturally, inspect the project when needed, and never change files"
        case .plan: return "Investigate and prepare an implementation plan"
        case .code: return "Implement, validate, and review changes"
        }
    }

}

enum WorkspaceSection: String, CaseIterable, Identifiable {
    case task
    case files
    case changes
    case activity
    case terminal
    case history

    var id: String { rawValue }
    var title: String { rawValue.capitalized }

    var systemImage: String {
        switch self {
        case .task: return "bubble.left.and.text.bubble.right"
        case .files: return "doc.text.magnifyingglass"
        case .changes: return "arrow.left.arrow.right"
        case .activity: return "waveform.path.ecg"
        case .terminal: return "terminal"
        case .history: return "clock.arrow.circlepath"
        }
    }
}

struct EditableProjectFile: Identifiable, Equatable {
    var id: String { relativePath }
    let relativePath: String
    let url: URL
}

struct ManagedComponent: Codable, Identifiable {
    let componentID: String
    let name: String
    let status: String
    let installedVersion: String?
    let expectedVersion: String?
    let detail: String
    let repairAction: String?

    var id: String { componentID }

    enum CodingKeys: String, CodingKey {
        case componentID = "component_id"
        case name, status
        case installedVersion = "installed_version"
        case expectedVersion = "expected_version"
        case detail
        case repairAction = "repair_action"
    }
}

struct LifecycleSnapshot: Codable {
    struct Hardware: Codable {
        let model: String
        let architecture: String
        let memoryGB: Int
        let freeDiskGB: Int
        let recommendedProfile: String

        enum CodingKeys: String, CodingKey {
            case model, architecture
            case memoryGB = "memory_gb"
            case freeDiskGB = "free_disk_gb"
            case recommendedProfile = "recommended_profile"
        }
    }

    let hardware: Hardware
    let components: [ManagedComponent]
}

struct SetupSnapshot: Codable {
    struct Step: Codable, Identifiable {
        let stepID: String
        let title: String
        let status: String
        let detail: String
        let action: String?
        let requiresConfirmation: Bool

        var id: String { stepID }

        enum CodingKeys: String, CodingKey {
            case stepID = "step_id"
            case title, status, detail, action
            case requiresConfirmation = "requires_confirmation"
        }
    }

    let ready: Bool
    let canOpenWorkspace: Bool
    let recommendedProfile: String
    let memoryGB: Int
    let freeDiskGB: Int
    let steps: [Step]
    let nextAction: String?

    enum CodingKeys: String, CodingKey {
        case ready
        case canOpenWorkspace = "can_open_workspace"
        case recommendedProfile = "recommended_profile"
        case memoryGB = "memory_gb"
        case freeDiskGB = "free_disk_gb"
        case steps
        case nextAction = "next_action"
    }
}

struct UpdateSnapshot: Codable {
    struct Release: Codable {
        let version: String
        let channel: String
        let notes: String
        let architecture: String
        let minimumMacOS: String

        enum CodingKeys: String, CodingKey {
            case version, channel, notes, architecture
            case minimumMacOS = "minimum_macos"
        }
    }

    let configured: Bool
    let currentVersion: String
    let updateAvailable: Bool
    let rollbackAvailable: Bool
    let reason: String?
    let release: Release?

    enum CodingKeys: String, CodingKey {
        case configured
        case currentVersion = "current_version"
        case updateAvailable = "update_available"
        case rollbackAvailable = "rollback_available"
        case reason, release
    }
}

struct AgentQualityReport: Codable {
    struct QualityCase: Codable, Identifiable {
        let caseID: String
        let category: String
        let passed: Bool
        let detail: String
        let durationMS: Int
        let required: Bool

        var id: String { caseID }

        enum CodingKeys: String, CodingKey {
            case caseID = "case_id"
            case category, passed, detail, required
            case durationMS = "duration_ms"
        }
    }

    let version: String
    let createdAt: String
    let score: Int
    let passed: Int
    let total: Int
    let gatePassed: Bool
    let liveModelTested: Bool
    let cases: [QualityCase]

    enum CodingKeys: String, CodingKey {
        case version, score, passed, total, cases
        case createdAt = "created_at"
        case gatePassed = "gate_passed"
        case liveModelTested = "live_model_tested"
    }
}

struct AgentActivity: Codable, Identifiable {
    let sequence: Int
    let timestamp: String
    let eventType: String
    let title: String
    let detail: String
    let status: String
    let metadata: [String: JSONValue]

    var id: Int { sequence }

    enum CodingKeys: String, CodingKey {
        case sequence, timestamp, title, detail, status, metadata
        case eventType = "event_type"
    }
}

enum JSONValue: Codable {
    case string(String)
    case integer(Int)
    case boolean(Bool)
    case null

    var stringValue: String? {
        if case .string(let value) = self { return value }
        return nil
    }

    var integerValue: Int? {
        if case .integer(let value) = self { return value }
        return nil
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() { self = .null }
        else if let value = try? container.decode(Int.self) { self = .integer(value) }
        else if let value = try? container.decode(Bool.self) { self = .boolean(value) }
        else { self = .string(try container.decode(String.self)) }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .string(let value): try container.encode(value)
        case .integer(let value): try container.encode(value)
        case .boolean(let value): try container.encode(value)
        case .null: try container.encodeNil()
        }
    }
}

struct TaskChangedFile: Identifiable {
    let path: String
    let status: String
    let diff: String
    let hunks: [TaskDiffHunk]
    var id: String { path }
}

struct TaskDiffHunk: Identifiable {
    let hunkID: String
    let diff: String
    var id: String { hunkID }
}

struct ManagedApproval: Codable, Identifiable {
    let approvalID: String
    let taskID: String
    let operation: String
    let reason: String
    let status: String
    let createdAt: String
    let decidedAt: String?

    var id: String { approvalID }

    enum CodingKeys: String, CodingKey {
        case approvalID = "approval_id"
        case taskID = "task_id"
        case operation, reason, status
        case createdAt = "created_at"
        case decidedAt = "decided_at"
    }
}

struct ServiceTaskHistory: Codable, Identifiable {
    let taskID: String
    let project: String
    let mode: String
    let objective: String
    let status: String
    let createdAt: String
    let resultMessage: String
    let eventCount: Int
    let conversationID: String?

    var id: String { taskID }

    enum CodingKeys: String, CodingKey {
        case taskID = "task_id"
        case project, mode, objective, status
        case createdAt = "created_at"
        case resultMessage = "result_message"
        case eventCount = "event_count"
        case conversationID = "conversation_id"
    }
}

struct ProcessResources: Codable {
    struct Metrics: Codable {
        let pid: Int?
        let cpuPercent: Double
        let memoryMB: Int

        enum CodingKeys: String, CodingKey {
            case pid
            case cpuPercent = "cpu_percent"
            case memoryMB = "memory_mb"
        }
    }

    let service: Metrics
    let ollama: Metrics
}

struct ProjectSnapshot: Equatable {
    let url: URL
    let branch: String?
    let changedFiles: [String]
    let testCommand: String?
    let languages: [String]

    var name: String { url.lastPathComponent }
    var gitSummary: String {
        guard branch != nil else { return "Not a Git repository" }
        return changedFiles.isEmpty ? "Clean" : "\(changedFiles.count) local change\(changedFiles.count == 1 ? "" : "s")"
    }
}

struct LocalTask: Codable, Identifiable {
    let id: UUID
    let projectPath: String
    let mode: AgentMode
    let objective: String
    let createdAt: Date
    var status: String
}
