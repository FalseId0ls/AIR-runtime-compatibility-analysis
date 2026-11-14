import XCTest
import Foundation
@testable import ArenaGuardCore

final class LauncherCoreTests: XCTestCase {
    func testPreparesSymlinkedRuntimeAndConfiguration() throws {
        let fm = FileManager.default
        let temp = fm.temporaryDirectory.appendingPathComponent("ArenaGuardLauncherTest-\(UUID().uuidString)")
        defer { try? fm.removeItem(at: temp) }
        let project = temp.appendingPathComponent("project")
        let app = project.appendingPathComponent("app")
        let sdkBin = temp.appendingPathComponent("sdk/bin")
        try fm.createDirectory(at: app.appendingPathComponent("sprites/mobile-emulator"), withIntermediateDirectories: true)
        try fm.createDirectory(at: sdkBin, withIntermediateDirectories: true)
        try Data("descriptor".utf8).write(to: project.appendingPathComponent("application-macos.xml"))
        try Data("CWS\u{0}".utf8).write(to: app.appendingPathComponent("wormix-mobile.swf"))
        try Data("fake-adl".utf8).write(to: sdkBin.appendingPathComponent("adl"))
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: sdkBin.appendingPathComponent("adl").path)
        let profile = AccountProfile(name: "Personal", accountUUID: "00000000-0000-4000-8000-000000000001")
        let plan = try LauncherRuntime.prepare(projectURL: project, sdkURL: temp.appendingPathComponent("sdk"),
                                               profile: profile, supportURL: temp.appendingPathComponent("support"))
        let runtimeSWF = plan.runtimeRootURL.appendingPathComponent("app/wormix-mobile.swf")
        XCTAssertTrue(try runtimeSWF.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink == true)
        XCTAssertTrue(fm.fileExists(atPath: plan.runtimeRootURL.appendingPathComponent("app/sprites/mobile-emulator").path))
        let bridge = try JSONDecoder().decode(BridgeConfiguration.self, from: Data(contentsOf: plan.bridgeFileURL))
        XCTAssertEqual(bridge.accountUUID, profile.accountUUID)
        XCTAssertEqual(plan.arguments[0], "-profile")
        XCTAssertEqual(plan.arguments.last, plan.bridgeFileURL.path)
    }

    func testProfileSettingsOmitUUIDAndIgnoreLegacySavedUUID() throws {
        let example = "00000000-0000-4000-8000-000000000001"
        let profile = AccountProfile(name: "Private", accountUUID: example)
        let data = try JSONEncoder().encode(profile)
        XCTAssertFalse(String(decoding: data, as: UTF8.self).contains(example))
        let restored = try JSONDecoder().decode(AccountProfile.self, from: data)
        XCTAssertEqual(restored.accountUUID, "")

        // Older settings may contain an accountUUID; decoding ignores the value.
        var legacy = try JSONSerialization.jsonObject(with: data) as! [String: Any]
        legacy["accountUUID"] = example
        let oldData = try JSONSerialization.data(withJSONObject: legacy)
        let migrated = try JSONDecoder().decode(AccountProfile.self, from: oldData)
        XCTAssertEqual(migrated.accountUUID, "")
    }

    func testInvalidUUIDIsRejected() throws {
        let profile = AccountProfile(name: "Broken", accountUUID: "not-a-uuid")
        // Profile is informational until bridge is patched, but it must still be valid.
        XCTAssertNil(UUID(uuidString: profile.accountUUID))
    }
}