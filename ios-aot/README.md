# ArenaGuard iOS AOT and PlayCover experiment

This project is an **experimental local packaging path**, not a working IPA or proven performance boost. It builds from your local ArenaGuard AIR recovery directory without modifying its existing macOS build.

## Confirmed APK limitations

- The recovery has an application-ios.xml descriptor.
- iOS code expects sprites/ios/, absent from the Android APK. The builder duplicates sprites/android/ in its own staging copy.
- IosMobileAssetsConfigs maps some ATF textures to PNG; some rooms in the APK have ATF only. These rooms are likely to fail after packaging until we patch that mapping.
- The Android APK contains Android-only native extension implementations, not matching iOS .ane archives. iOS extension functionality may fail to link or run.
- A prior UUID-patched SWF may still embed a personal ID. Never publish generated SWF or IPA output.

## 1. Download and prepare, no signing needed

Run these commands on your Mac:

    cd ~/Downloads/ArenaGuard_AIR_recovery
    curl -fL https://raw.githubusercontent.com/FalseId0ls/arena-runtime-toolkit/arena-ios-aot/ios-aot/build_ipa.py -o build_ipa.py
    python3 build_ipa.py --project "$PWD"

This creates a copy in the local .arena-ios-aot/stage/app directory plus a generated application-ios-aot.xml. It will report the SWF hash and copied asset count. It does NOT generate an IPA yet.

You can choose another SWF to test, without modifying the original:

    python3 build_ipa.py --project "$PWD" --swf "$PWD/arena-mobile-room-fix.swf"

The original game might still select the Android platform based on existing ActionScript configuration. Copying assets alone does not change the login controller.

## 2. What is required for compiling a native IPA

You need:
- HARMAN AIR SDK 51.5.1, installed at ~/sdks/air/AIRSDK_51.5.1
- Apple-issued certificate exported as PKCS#12 (.p12)
- Corresponding Apple provisioning profile (.mobileprovision)
- Bundle identifier matching the profile
- Optional: real iOS-compatible .ane archives for any extension dependencies

For the ipa-ad-hoc AOT target, use an Apple Distribution certificate and appropriate Ad Hoc provisioning profile. Alternatively, try ipa-debug with an Apple Development certificate and matching development provisioning profile; ipa-debug also runs AOT, though it is not a final benchmark build.

Do NOT use an arbitrary self-signed development certificate for a real iOS IPA. A general local AIR test certificate is not sufficient. Keep credentials outside the public repository. The builder lets ADT prompt for the private keystore password rather than placing it in shell history.

## Free Apple Personal Team: use existing Keychain identity

If the command security find-identity -v -p codesigning shows an Apple Development identity, you can try signing an AOT ipa-debug build **directly from Keychain**, without exporting a .p12.

First check for an existing **iOS development provisioning profile**:

    find "$HOME/Library/MobileDevice/Provisioning Profiles" \
      "$HOME/Library/Developer/Xcode/UserData/Provisioning Profiles" \
      -name '*.mobileprovision' -type f 2>/dev/null

If the list is empty, open Xcode, sign in under Settings -> Accounts, create a small iOS App project, select your Personal Team under Signing & Capabilities, choose an actual iPhone/iPad as a deployment target, and let Xcode sign/run the sample app. Xcode should generate a temporary development profile. Do not use a profile created for an unrelated App ID; the AIR --bundle-id must match the provisioning profile.

To inspect a candidate profile locally (do not upload it):

    security cms -D -i "/path/to/Xcode.mobileprovision" | plutil -p - | grep -E "Name|ExpirationDate|application-identifier|TeamIdentifier"

Find your actual Keychain identity name:

    security find-identity -v -p codesigning

Then run the AOT development build, replacing the profile path and bundle ID (the alias must match the name between quotes in the identity listing):

    export AIR_HOME="$HOME/sdks/air/AIRSDK_51.5.1"
    cd ~/Downloads/ArenaGuard_AIR_recovery
    python3 build_ipa.py --project "$PWD" --build --target ipa-debug \
      --bundle-id "com.yourteam.arena.aottest" \
      --keychain-alias "Apple Development: YOUR_ACCOUNT (YOUR_TEAM_ID)" \
      --provisioning-profile "/path/to/Xcode.mobileprovision"

Free Personal Team profiles expire quickly, may be tied to registered devices, and have capabilities restrictions. Their use for PlayCover and with AIR's ADT is **unverified**; receiving a valid identity from the security command alone does not mean that a suitable profile is available.

## 3. Package the AOT IPA

    export AIR_HOME="$HOME/sdks/air/AIRSDK_51.5.1"
    cd ~/Downloads/ArenaGuard_AIR_recovery

    python3 build_ipa.py --project "$PWD" --build \
      --bundle-id com.YOURTEAM.arena.aottest \
      --p12 "$HOME/private/AppleDistribution.p12" \
      --provisioning-profile "$HOME/private/ArenaGuardAdHoc.mobileprovision"

Replace the example bundle ID, certificate and profile paths with your own. For a first development-signed AOT package:

    python3 build_ipa.py --project "$PWD" --build --target ipa-debug \
      --bundle-id com.YOURTEAM.arena.aottest \
      --p12 "$HOME/private/AppleDevelopment.p12" \
      --provisioning-profile "$HOME/private/ArenaGuardDevelopment.mobileprovision"

If you have legitimate iOS ANEs, add:

    --extdir "/path/to/genuine-ios-anes"

The script reads extension IDs from the .ane packages and rejects unsupported platform declarations. Android APK extension directories are not enough.

After successful packaging the output is at:

    .arena-ios-aot/ArenaGuard-iOS-AOT.ipa

You can verify the IPA structure:

    python3 build_ipa.py --inspect .arena-ios-aot/ArenaGuard-iOS-AOT.ipa

## Match the official App Store iPhone + iPad build

Your official App Store-installed ArenaGuard (in /Applications/ArenaGuard.app/Wrapper/arena-mobile.app) has UIDeviceFamily=[1,2], while the first experimental AOT IPA had [1]. The builder now adds both iPhone and iPad support by default via the AIR application descriptor iPhone/InfoAdditions node. This requires rebuilding the IPA; manually editing the signed IPA invalidates the signature.

The official executable targets iOS 15.0 and was linked with SDK 26.2; our experimental executable targets iOS 13.0 and was linked with SDK 17.0. The different SDK version is not by itself proof of incompatibility.

To prepare a new universal iPhone/iPad descriptor:

    cd ~/Downloads/ArenaGuard_AIR_recovery
    curl -fL https://raw.githubusercontent.com/FalseId0ls/arena-runtime-toolkit/arena-ios-aot/ios-aot/build_ipa.py -o build_ipa.py
    python3 build_ipa.py --project "$PWD" --bundle-id "YOUR_PROFILE_BUNDLE_ID"

Use --iphone-only to retain the previous single-family behavior. Then build with --target ipa-debug and your genuine signing files or --keychain-alias.

After the IPA is built, check UIDeviceFamily using:

    unzip -p ".arena-ios-aot/ArenaGuard-iOS-AOT.ipa" "Payload/*.app/Info.plist" | plutil -p -

(Alternatively extract IPA with ditto and inspect the specific Info.plist.)

### Diagnose why macOS rejects an otherwise valid iOS development IPA

Apple's Xcode 12.2 release notes describe exporting development/ad-hoc iOS builds with a provisioning profile that includes your registered Apple Silicon Mac. The direct iOS-on-Mac Xcode testing path is supported, but we have NOT yet established that the free Personal Team profile produced for an iPhone includes your Mac. A good code signature alone does not prove device provisioning.

Check without displaying any device identifiers publicly:

    export PROFILE="$HOME/Library/MobileDevice/Provisioning Profiles/YOUR_PROFILE.mobileprovision"
    security cms -D -i "$PROFILE" | python3 -c '
    import plistlib, subprocess, re, sys
    p = plistlib.load(sys.stdin.buffer)
    text = subprocess.check_output(["system_profiler", "SPHardwareDataType"], text=True)
    m = re.search(r"Provisioning UDID:\s*(\S+)", text)
    mac_id = m.group(1) if m else None
    authorized = p.get("ProvisionedDevices") or []
    print("Mac provisioning UDID available:", bool(mac_id))
    print("Mac authorized by profile:", bool(mac_id and mac_id in authorized))
    print("Number of authorized devices:", len(authorized))
    print("Profile platform:", p.get("Platform"))
    print("Profile expiration:", p.get("ExpirationDate"))
    '

If Mac authorized is False, the existing development profile is not sufficient to establish installation authorization. You need a profile containing the **Mac's Provisioning UDID**, generated with an appropriate Xcode signing/testing/export flow or registered with Apple when your team permits it. Do not substitute the Hardware UUID or upload the Provisioning UDID publicly. Free Personal Teams have additional restrictions, so a working Xcode route is not guaranteed.

References:
- https://developer.apple.com/documentation/xcode-release-notes/xcode-12_2-release-notes
- https://developer.apple.com/documentation/apple-silicon/running-your-ios-apps-in-macos
- https://developer.apple.com/documentation/xcode/locating-device-identifiers
- https://developer.apple.com/help/account/devices/register-a-single-device

## After successfully running an empty Xcode iOS project on My Mac

Download the local profile diagnostic:

    cd ~/Downloads/ArenaGuard_AIR_recovery
    curl -fL https://raw.githubusercontent.com/FalseId0ls/arena-runtime-toolkit/arena-ios-aot/ios-aot/check_mac_profile.py -o check_mac_profile.py
    python3 check_mac_profile.py --bundle-id com.bohdank.arenaaottest

It searches Xcode's managed profile locations and derived app bundles, then prints only whether your Mac is included. It does not display the Mac's Provisioning UDID.

If a matching unexpired profile reports Mac authorized: YES, copy that profile path into the existing AOT build command:

    export AIR_HOME="$HOME/sdks/air/AIRSDK_51.5.1"
    IDENTITY="$(security find-identity -v -p codesigning | sed -n 's/.*"\(Apple Development:[^"]*\)".*/\1/p' | head -n 1)"
    python3 build_ipa.py --project "$PWD" --build --target ipa-debug \
      --bundle-id com.bohdank.arenaaottest \
      --keychain-alias "$IDENTITY" \
      --provisioning-profile "/ACTUAL/PROFILE/PATH/mobileprovision"

After ADT completes, extract and check the new IPA for UIDeviceFamily=[1,2] and a valid signature. Apple-documented native iOS-on-Mac installation still depends on authorization; a matching profile does not guarantee AIR runtime compatibility.

## 4. Install via PlayCover

Open PlayCover on your Apple Silicon Mac. Drag the locally generated IPA onto its main window or choose Add app. An IPA compiled using AIR should not contain App Store FairPlay encryption, but PlayCover does not guarantee it can run every AIR-generated IPA.

PlayCover installation instructions: https://docs.playcover.io/getting_started/download_ipa

## 5. Measure battle speed

Only after the game launches, logs in legitimately, and enters a battle: compare frame times, worst stutters and average FPS against the currently working desktop AIR build under the same battle conditions. We should not change the SwiftUI launcher to start the PlayCover version before this works.

## Known failure modes

- Signing file missing: requires your own Apple signing setup.
- Unresolved AOT symbols or missing native extension: Android APK lacks iOS libraries.
- Missing room PNG: the iOS asset type conversion needs a SWF patch.
- iCloud login fails: a PlayCover-installed app does not inherit the original iOS game's private iCloud/Keychain data.
- PlayCover fails to launch: AIR and PlayCover compatibility has not been established.
- Battle FPS unchanged: the battle may be limited by rendering or physics instead of JIT versus AOT.

References:
- https://airsdk.dev/docs/building/air-developer-tool/commands/package
- https://airsdk.dev/docs/building/using-native-extensions
- https://airsdk.dev/docs/building/air-developer-tool/option-sets/code-signing-options
- https://docs.playcover.io/getting_started/download_ipa

No game assets, executable IPA, personal ID or certificate is stored in this branch.
