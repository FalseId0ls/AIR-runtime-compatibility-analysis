import SwiftUI
import AppKit
import Foundation
import UniformTypeIdentifiers
import ArenaGuardCore

@MainActor
final class LauncherModel: ObservableObject {
    @Published var projectPath: String { didSet { persist() } }
    @Published var sdkPath: String { didSet { persist() } }
    @Published var profiles: [AccountProfile] { didSet { persist() } }
    @Published var selectedProfileID: UUID { didSet { persist(); sessionAccountUUID = "" } }
    // Input only for this launch; never written to settings.json.
    @Published var sessionAccountUUID: String = ""
    @Published var airProfile: String = "desktop"
    @Published var isRunning: Bool = false
    @Published var status: String = "Ready"
    @Published var output: String = "Run ArenaGuard to see its debug output here."
    @Published var errorMessage: String? = nil

    let supportURL: URL
    private var gameProcess: Process?
    private var outputHandle: FileHandle?
    private var logHandle: FileHandle?
    private var lastLogURL: URL?

    init() {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        supportURL = base.appendingPathComponent("ArenaGuardLauncher", isDirectory: true)
        let settingsURL = supportURL.appendingPathComponent("settings.json")
        let recovered = try? JSONDecoder().decode(LauncherSettings.self, from: Data(contentsOf: settingsURL))
        let fallback = AccountProfile()
        projectPath = recovered?.projectPath ?? "~/Downloads/Wormix_AIR_recovery"
        sdkPath = recovered?.sdkPath ?? "~/sdks/air/AIRSDK_51.5.1"
        let restoredProfiles = recovered?.profiles.isEmpty == false ? recovered!.profiles : [fallback]
        profiles = restoredProfiles
        let recoveredSelected = recovered?.selectedProfileID
        selectedProfileID = restoredProfiles.first(where: { $0.id == recoveredSelected })?.id ?? restoredProfiles[0].id
        // Rewrite older settings.json without UUIDs.
        persist()
    }

    var selectedProfile: AccountProfile? { profiles.first(where: { $0.id == selectedProfileID }) }

    func updateSelected(_ keyPath: WritableKeyPath<AccountProfile, String>, value: String) {
        guard let index = profiles.firstIndex(where: { $0.id == selectedProfileID }) else { return }
        profiles[index][keyPath: keyPath] = value
    }

    func addProfile() {
        let new = AccountProfile(name: "New profile")
        profiles.append(new)
        selectedProfileID = new.id
        sessionAccountUUID = ""
    }

    func removeProfile() {
        guard profiles.count > 1 else { return }
        profiles.removeAll(where: { $0.id == selectedProfileID })
        selectedProfileID = profiles[0].id
        sessionAccountUUID = ""
    }

    func pickProject() {
        let dialog = NSOpenPanel()
        dialog.message = "Choose the Wormix_AIR_recovery folder"
        dialog.canChooseDirectories = true
        dialog.canChooseFiles = false
        dialog.allowsMultipleSelection = false
        if dialog.runModal() == .OK, let url = dialog.url { projectPath = url.path }
    }

    func pickSDK() {
        let dialog = NSOpenPanel()
        dialog.message = "Choose your AIRSDK_51.5.1 folder"
        dialog.canChooseDirectories = true
        dialog.canChooseFiles = false
        dialog.allowsMultipleSelection = false
        if dialog.runModal() == .OK, let url = dialog.url { sdkPath = url.path }
    }

    func pickSWF() {
        let dialog = NSOpenPanel()
        dialog.message = "Choose a SWF build for this profile"
        dialog.allowedContentTypes = [UTType(filenameExtension: "swf") ?? .data]
        dialog.allowsMultipleSelection = false
        if dialog.runModal() == .OK, let url = dialog.url {
            updateSelected(\.swfPath, value: url.path)
        }
    }

    func launch() {
        guard !isRunning, let profile = selectedProfile else { return }
        errorMessage = nil
        var runDirectory: URL?
        do {
            var launchProfile = profile
            launchProfile.accountUUID = sessionAccountUUID
            let plan = try LauncherRuntime.prepare(
                projectURL: LauncherRuntime.expand(projectPath),
                sdkURL: LauncherRuntime.expand(sdkPath),
                profile: launchProfile,
                supportURL: supportURL,
                airProfile: airProfile
            )
            runDirectory = plan.runtimeRootURL
            let logsFolder = supportURL.appendingPathComponent("Logs", isDirectory: true)
            try FileManager.default.createDirectory(at: logsFolder, withIntermediateDirectories: true)
            let formatter = DateFormatter()
            formatter.dateFormat = "yyyy-MM-dd_HH-mm-ss"
            let logURL = logsFolder.appendingPathComponent("arena-\(formatter.string(from: Date()))-\(UUID().uuidString.prefix(6)).log")
            FileManager.default.createFile(atPath: logURL.path, contents: nil)
            let log = try FileHandle(forWritingTo: logURL)

            let pipe = Pipe()
            let process = Process()
            process.executableURL = plan.executableURL
            process.arguments = plan.arguments
            process.currentDirectoryURL = plan.currentDirectoryURL
            process.standardOutput = pipe
            process.standardError = pipe

            output = "Launching \(profile.name) using \(plan.executableURL.path)\nRuntime: \(plan.runtimeRootURL.path)\nConfiguration: \(plan.bridgeFileURL.path)\n\n"
            status = "Launching…"
            lastLogURL = logURL
            logHandle = log
            let readHandle = pipe.fileHandleForReading
            outputHandle = readHandle
            readHandle.readabilityHandler = { [weak self] file in
                let chunk = file.availableData
                if chunk.isEmpty { return }
                DispatchQueue.main.async { [weak self] in
                    guard let self = self else { return }
                    self.appendOutput(String(decoding: chunk, as: UTF8.self))
                    try? self.logHandle?.write(contentsOf: chunk)
                }
            }
            process.terminationHandler = { [weak self] process in
                DispatchQueue.main.async { [weak self] in
                    guard let self = self else { return }
                    self.isRunning = false
                    self.status = "Exited (code \(process.terminationStatus))"
                    self.appendOutput("\n[Launcher] ArenaGuard exited with code \(process.terminationStatus).\n")
                    self.outputHandle?.readabilityHandler = nil
                    self.outputHandle = nil
                    try? self.logHandle?.close()
                    self.logHandle = nil
                    self.gameProcess = nil
                    // Remove the temporary UUID-bearing config after game exits.
                    try? FileManager.default.removeItem(at: plan.runtimeRootURL)
                }
            }
            try process.run()
            gameProcess = process
            isRunning = true
            status = "Running"
            sessionAccountUUID = ""
        } catch {
            if let runDirectory { try? FileManager.default.removeItem(at: runDirectory) }
            errorMessage = error.localizedDescription
            status = "Launch failed"
            isRunning = false
            outputHandle?.readabilityHandler = nil
            outputHandle = nil
            try? logHandle?.close()
            logHandle = nil
        }
    }

    func stop() {
        if let process = gameProcess, process.isRunning {
            status = "Stopping…"
            process.terminate()
        }
    }

    func openLogFolder() {
        let location = supportURL.appendingPathComponent("Logs", isDirectory: true)
        try? FileManager.default.createDirectory(at: location, withIntermediateDirectories: true)
        NSWorkspace.shared.open(location)
    }

    func copyLogs() {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(output, forType: .string)
    }

    private func appendOutput(_ text: String) {
        output += text
        // Keep the UI responsive, while full logs are saved to disk.
        if output.count > 120_000 { output = String(output.suffix(100_000)) }
    }

    private func persist() {
        guard !profiles.isEmpty else { return }
        do {
            try FileManager.default.createDirectory(at: supportURL, withIntermediateDirectories: true)
            let values = LauncherSettings(projectPath: projectPath, sdkPath: sdkPath,
                                          profiles: profiles, selectedProfileID: selectedProfileID)
            let encoder = JSONEncoder()
            encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
            let url = supportURL.appendingPathComponent("settings.json")
            try encoder.encode(values).write(to: url, options: .atomic)
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
        } catch {
            // A filesystem error is reported when a launch is attempted.
        }
    }
}

struct LauncherView: View {
    @EnvironmentObject private var model: LauncherModel

    private func profileField(_ keyPath: WritableKeyPath<AccountProfile, String>) -> Binding<String> {
        Binding(get: { model.selectedProfile?[keyPath: keyPath] ?? "" },
                set: { model.updateSelected(keyPath, value: $0) })
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 12) {
                Image(systemName: "gamecontroller.fill")
                    .font(.system(size: 29))
                    .foregroundStyle(.indigo)
                VStack(alignment: .leading, spacing: 2) {
                    Text("ArenaGuard Launcher").font(.title2).fontWeight(.bold)
                    Text("Local AIR builds · macOS · SwiftUI").font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Label(model.status, systemImage: model.isRunning ? "circle.fill" : "circle.dotted")
                    .font(.caption).foregroundStyle(model.isRunning ? Color.green : Color.secondary)
            }

            GroupBox("Install locations") {
                VStack(spacing: 10) {
                    pathRow("ArenaGuard project", path: $model.projectPath, action: { model.pickProject() })
                    pathRow("Adobe AIR SDK", path: $model.sdkPath, action: { model.pickSDK() })
                }
                .padding(.top, 4)
            }

            GroupBox("Game build and local account profile") {
                VStack(alignment: .leading, spacing: 11) {
                    HStack {
                        Picker("Saved profile", selection: $model.selectedProfileID) {
                            ForEach(model.profiles) { profile in
                                Text(profile.name).tag(profile.id)
                            }
                        }
                        .frame(maxWidth: .infinity)
                        Button(action: { model.addProfile() }) { Image(systemName: "plus") }
                            .help("Add a local profile")
                        Button(action: { model.removeProfile() }) { Image(systemName: "minus") }
                            .disabled(model.profiles.count <= 1)
                            .help("Delete the selected profile")
                    }
                    LabeledContent("Profile name") {
                        TextField("My ArenaGuard", text: profileField(\.name))
                    }
                    LabeledContent("Account UUID (this launch)") {
                        TextField("Optional own-account UUID; not saved", text: $model.sessionAccountUUID)
                    }
                    pathRow("SWF build", path: profileField(\.swfPath), action: { model.pickSWF() })
                    Text("Leave SWF build blank to use app/wormix-mobile.swf from the project. Each profile can use a different existing SWF. The UUID is held only for this launch and cleared after launching. The current game SWF does not read it dynamically yet.")
                        .font(.caption).foregroundStyle(.secondary)
                    HStack {
                        Picker("Platform hint", selection: profileField(\.platformHint)) {
                            Text("Android").tag("android")
                            Text("iOS").tag("ios")
                        }
                        .frame(width: 210)
                        Picker("AIR profile", selection: $model.airProfile) {
                            Text("Desktop").tag("desktop")
                            Text("Mobile emulator").tag("mobileDevice")
                        }
                        .frame(width: 235)
                        Spacer()
                    }
                    Text("Platform hint is for future ActionScript bridge support; it does not change server identity or login in the current SWF.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                .padding(.top, 4)
            }

            HStack {
                if let error = model.errorMessage {
                    Label(error, systemImage: "exclamationmark.triangle.fill")
                        .font(.caption)
                        .foregroundStyle(.red)
                        .lineLimit(3)
                }
                Spacer()
                Button("Open logs") { model.openLogFolder() }
                if model.isRunning {
                    Button("Stop ArenaGuard") { model.stop() }
                        .buttonStyle(.borderedProminent)
                        .tint(.red)
                } else {
                    Button("Launch ArenaGuard") { model.launch() }
                        .buttonStyle(.borderedProminent)
                        .keyboardShortcut(.return, modifiers: [.command])
                }
            }

            GroupBox {
                VStack(alignment: .leading, spacing: 8) {
                    HStack {
                        Text("AIR output").font(.headline)
                        Spacer()
                        Button("Copy") { model.copyLogs() }
                            .controlSize(.small)
                    }
                    ScrollView {
                        Text(model.output)
                            .font(.system(size: 11, design: .monospaced))
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(minHeight: 135)
                }
                .padding(4)
            }
        }
        .padding(20)
        .frame(minWidth: 730, minHeight: 700)
    }

    private func pathRow(_ title: String, path: Binding<String>, action: @escaping () -> Void) -> some View {
        HStack(spacing: 9) {
            Text(title).frame(width: 110, alignment: .leading)
            TextField("Path", text: path)
                .textFieldStyle(.roundedBorder)
            Button("Browse…", action: action)
        }
    }
}

@main
struct ArenaGuardLauncherApp: App {
    @StateObject private var model = LauncherModel()

    var body: some Scene {
        WindowGroup {
            LauncherView()
                .environmentObject(model)
        }
        .windowStyle(.titleBar)
    }
}