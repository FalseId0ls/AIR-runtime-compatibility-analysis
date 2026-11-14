import Foundation

public struct AccountProfile: Codable, Identifiable, Equatable {
    public var id: UUID
    public var name: String
    /// Optional, informational only until an authorized SWF bridge consumes it.
    public var accountUUID: String
    /// Local SWF for this profile; empty means project's app/arena-mobile.swf.
    public var swfPath: String
    public var platformHint: String

    public init(id: UUID = UUID(), name: String = "My ArenaGuard", accountUUID: String = "", swfPath: String = "", platformHint: String = "android") {
        self.id = id
        self.name = name
        self.accountUUID = accountUUID
        self.swfPath = swfPath
        self.platformHint = platformHint
    }

    // UUIDs are transient: they are intentionally omitted from saved profiles.
    private enum CodingKeys: String, CodingKey { case id, name, swfPath, platformHint }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        id = try values.decode(UUID.self, forKey: .id)
        name = try values.decode(String.self, forKey: .name)
        swfPath = try values.decode(String.self, forKey: .swfPath)
        platformHint = try values.decode(String.self, forKey: .platformHint)
        accountUUID = ""
    }

    public func encode(to encoder: Encoder) throws {
        var values = encoder.container(keyedBy: CodingKeys.self)
        try values.encode(id, forKey: .id)
        try values.encode(name, forKey: .name)
        try values.encode(swfPath, forKey: .swfPath)
        try values.encode(platformHint, forKey: .platformHint)
    }
}

public struct LauncherSettings: Codable {
    public var projectPath: String
    public var sdkPath: String
    public var profiles: [AccountProfile]
    public var selectedProfileID: UUID

    public init(projectPath: String, sdkPath: String, profiles: [AccountProfile], selectedProfileID: UUID) {
        self.projectPath = projectPath
        self.sdkPath = sdkPath
        self.profiles = profiles
        self.selectedProfileID = selectedProfileID
    }
}

public struct BridgeConfiguration: Codable {
    public let schemaVersion: Int
    public let profileName: String
    public let accountUUID: String
    public let platformHint: String
    public let swfPath: String

    public init(profile: AccountProfile, swfPath: String) {
        schemaVersion = 1
        profileName = profile.name
        accountUUID = profile.accountUUID.trimmingCharacters(in: .whitespacesAndNewlines)
        platformHint = profile.platformHint
        self.swfPath = swfPath
    }
}

public struct LaunchPlan {
    public let executableURL: URL
    public let currentDirectoryURL: URL
    public let arguments: [String]
    public let runtimeRootURL: URL
    public let bridgeFileURL: URL

    public init(executableURL: URL, currentDirectoryURL: URL, arguments: [String], runtimeRootURL: URL, bridgeFileURL: URL) {
        self.executableURL = executableURL
        self.currentDirectoryURL = currentDirectoryURL
        self.arguments = arguments
        self.runtimeRootURL = runtimeRootURL
        self.bridgeFileURL = bridgeFileURL
    }
}

public enum LauncherError: LocalizedError {
    case missing(String)
    case invalid(String)

    public var errorDescription: String? {
        switch self {
        case .missing(let message), .invalid(let message): return message
        }
    }
}

public enum LauncherRuntime {
    public static func expand(_ value: String) -> URL {
        URL(fileURLWithPath: (value as NSString).expandingTildeInPath).standardizedFileURL
    }

    /// Creates a disposable app directory made of symlinks to the game assets.
    /// Nothing is changed inside the original ArenaGuard recovery project.
    public static func prepare(
        projectURL: URL,
        sdkURL: URL,
        profile: AccountProfile,
        supportURL: URL,
        airProfile: String = "desktop"
    ) throws -> LaunchPlan {
        let fm = FileManager.default
        let project = projectURL.standardizedFileURL
        let sdk = sdkURL.standardizedFileURL
        let appFolder = project.appendingPathComponent("app", isDirectory: true)
        let descriptor = project.appendingPathComponent("application-macos.xml")
        let adl = sdk.appendingPathComponent("bin/adl")

        guard fm.fileExists(atPath: descriptor.path) else {
            throw LauncherError.missing("No application-macos.xml found in the selected ArenaGuard project.")
        }
        var isDirectory: ObjCBool = false
        guard fm.fileExists(atPath: appFolder.path, isDirectory: &isDirectory), isDirectory.boolValue else {
            throw LauncherError.missing("No app directory found inside the selected ArenaGuard project.")
        }
        guard fm.isExecutableFile(atPath: adl.path) else {
            throw LauncherError.missing("AIR Debug Launcher not found at: \(adl.path)")
        }
        guard ["desktop", "mobileDevice", "extendedDesktop"].contains(airProfile) else {
            throw LauncherError.invalid("Unsupported AIR profile: \(airProfile)")
        }

        let uuid = profile.accountUUID.trimmingCharacters(in: .whitespacesAndNewlines)
        if !uuid.isEmpty && UUID(uuidString: uuid) == nil {
            throw LauncherError.invalid("Account UUID must be a valid UUID, or left blank.")
        }
        guard ["android", "ios"].contains(profile.platformHint) else {
            throw LauncherError.invalid("Platform hint must be android or ios.")
        }

        let chosen = profile.swfPath.trimmingCharacters(in: .whitespacesAndNewlines)
        let swf = chosen.isEmpty ? appFolder.appendingPathComponent("wormix-mobile.swf") : expand(chosen)
        guard fm.fileExists(atPath: swf.path) else {
            throw LauncherError.missing("The SWF for this profile doesn't exist: \(swf.path)")
        }
        let handle = try FileHandle(forReadingFrom: swf)
        let header = handle.readData(ofLength: 3)
        handle.closeFile()
        guard ["FWS", "CWS", "ZWS"].contains(String(decoding: header, as: UTF8.self)) else {
            throw LauncherError.invalid("Selected file is not a Flash SWF: \(swf.lastPathComponent)")
        }

        let runtimeRoot = supportURL.appendingPathComponent("Runs", isDirectory: true)
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        let runtimeApp = runtimeRoot.appendingPathComponent("app", isDirectory: true)
        try fm.createDirectory(at: runtimeApp, withIntermediateDirectories: true)

        // Symlink each top-level asset. All nested paths continue to resolve as normal.
        for source in try fm.contentsOfDirectory(at: appFolder, includingPropertiesForKeys: nil) {
            if source.lastPathComponent == "wormix-mobile.swf" { continue }
            try fm.createSymbolicLink(at: runtimeApp.appendingPathComponent(source.lastPathComponent), withDestinationURL: source)
        }
        try fm.createSymbolicLink(at: runtimeApp.appendingPathComponent("wormix-mobile.swf"), withDestinationURL: swf)

        let bridge = runtimeRoot.appendingPathComponent("launcher-config.json")
        let payload = BridgeConfiguration(profile: profile, swfPath: swf.path)
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        try encoder.encode(payload).write(to: bridge, options: .atomic)
        try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: bridge.path)

        // ADL supports '-- arguments', passed through to AIR InvokeEvent.arguments.
        // Existing ArenaGuard SWFs ignore these until we add a corresponding ActionScript bridge.
        let arguments = ["-profile", airProfile, descriptor.path, runtimeApp.path, "--", "--wormix-config", bridge.path]
        return LaunchPlan(executableURL: adl, currentDirectoryURL: project,
                          arguments: arguments, runtimeRootURL: runtimeRoot, bridgeFileURL: bridge)
    }
}