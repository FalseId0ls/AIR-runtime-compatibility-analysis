# Try ArenaGuard AIR AOT via Xcode's native iOS-on-Mac deployment

The AIR AOT IPA is validly signed, but macOS says "Try again later". Apple Developer Forums document this specific error for free provisioning profiles installed from unsupported sources. Xcode's own Run deployment has already worked for the empty iOS project on this Mac.

This is an EXPERIMENTAL local test, not a verified fix. A Run Script phase copies the native AIR executable and its resources into a copy of the already-working iOS Xcode project output before Xcode signs and deploys it. The original IPA remains unchanged. No PlayCover, SIP changes, Apple App Store signature reuse, or ActionScript recompilation is involved.

## Before starting

1. Back up your working empty ArenaGuardAOTTest Xcode project, then open a separate copy.
2. Keep its iOS app target bundle ID set to com.bohdank.arenaaottest, using the existing Personal Team and Automatically manage signing.
3. Keep its run destination as My Mac (Designed for iPad).
4. Verify the input IPA exists at the local path:

    ~/Downloads/ArenaGuard_AIR_recovery/.arena-ios-aot/ArenaGuard-iOS-AOT.ipa

5. Download the shell script locally and check syntax:

    curl -fL https://raw.githubusercontent.com/FalseId0ls/arena-runtime-toolkit/arena-ios-aot/ios-aot/xcode_embed_air_ipa.sh -o "$HOME/Downloads/ArenaGuard_AIR_recovery/xcode_embed_air_ipa.sh"
    bash -n "$HOME/Downloads/ArenaGuard_AIR_recovery/xcode_embed_air_ipa.sh"

## Configure Xcode

1. Select the ArenaGuardAOTTest app target.
2. Open Build Phases. Click + and choose New Run Script Phase.
3. Drag the new Run Script phase to the bottom of Build Phases.
4. Set its Shell to /bin/bash and paste this into its script field:

    /bin/bash "$HOME/Downloads/ArenaGuard_AIR_recovery/xcode_embed_air_ipa.sh"

5. In Input Files, add:

    $(HOME)/Downloads/ArenaGuard_AIR_recovery/.arena-ios-aot/ArenaGuard-iOS-AOT.ipa

6. Make sure Run script only when installing is OFF. You want it to execute for Product > Run. If Xcode reports a sandbox denial, add the script path to Input Files too. Alternatively, set Build Settings > User Script Sandboxing to NO only on this separate experiment target. Do not change macOS system security settings.
7. Use Product > Clean Build Folder, then Product > Run with My Mac (Designed for iPad) selected.

## How the script works

- Verifies the Xcode app bundle exists and both bundle IDs match.
- Extracts Payload/ArenaGuardAOT.app from the IPA.
- Verifies the AOT binary targets iOS and contains arm64.
- Copies the AIR app resources into Xcode's app output.
- Replaces the Xcode test executable with AIR's precompiled native executable, retaining the Xcode executable file name.
- Keeps Xcode's bundle ID, signing and generated Info.plist while copying AIR-specific UIKit settings.
- Leaves Xcode to re-sign and install the final app as part of its normal development process.

This can still fail. Xcode may schedule the build phase before Info.plist processing, refuse the edited output, or AIR may crash on startup due to absent iOS native extensions or assets. Please inspect Xcode's detailed build/run failure if so.

This test may overwrite the *empty* Xcode app (same bundle identifier), but it does not modify the official ArenaGuard App Store app.

## If Xcode reports rsync.samba Sandbox deny

The injection script must write to DerivedData/Build/Products/Debug-iphoneos/ArenaGuardAOTTest.app. Xcode's User Script Sandboxing rejects these writes unless the target has declared its full inputs/outputs, which this experiment does not. In the COPY of the test project only:

1. Choose TARGETS > ArenaGuardAOTTest > Build Settings > All.
2. Find User Script Sandboxing (ENABLE_USER_SCRIPT_SANDBOXING).
3. Set Debug to No.
4. Product > Clean Build Folder, then Product > Run using My Mac (Designed for iPad).

This affects Xcode's custom script restrictions only, not SIP or Gatekeeper. Restore the setting when finished. The updated script now exits early with a clear instruction if this build setting remains YES, avoiding many rsync errors. The rsync copy also no longer attempts to preserve source timestamps.

## If the build says CFBundleIdentifier Does Not Exist

The first version of the build phase assumed Xcode's generated Info.plist already contained CFBundleIdentifier. With modern Xcode this can be false when a Run Script phase executes. The updated script uses PRODUCT_BUNDLE_IDENTIFIER and EXECUTABLE_NAME build settings instead, and creates/merges an incomplete Info.plist.

Re-download the script using curl and keep the Xcode Run Script phase pointing at the same file:

    cd ~/Downloads/ArenaGuard_AIR_recovery
    curl -fL https://raw.githubusercontent.com/FalseId0ls/arena-runtime-toolkit/arena-ios-aot/ios-aot/xcode_embed_air_ipa.sh -o xcode_embed_air_ipa.sh
    bash -n xcode_embed_air_ipa.sh

Then choose Product > Clean Build Folder and Product > Run again with My Mac (Designed for iPad) selected. Expect diagnostic lines beginning with "note: ArenaGuard AOT/Xcode". If the app is still the empty test application, inspect the final built product: Xcode may have linked over our injected native AIR executable. Don't assume that a successful Xcode build proves that the AIR payload survived the build.

## If the AIR splash logo appears but ArenaGuard never opens

This is progress: Xcode is now executing the native AIR application instead of the original empty SwiftUI app. The HARMAN free-tier iOS splash is a launch storyboard, not the gameplay UI. A persistent splash may indicate that AIR has not created its first view/Stage3D context, that the SWF failed early, or that Xcode overwrote a required resource. Do not assume it is the SWF without logs.

First compare the Xcode-signed bundle with the actual IPA:

    cd ~/Downloads/ArenaGuard_AIR_recovery
    curl -fL https://raw.githubusercontent.com/FalseId0ls/arena-runtime-toolkit/arena-ios-aot/ios-aot/verify_xcode_air.py -o verify_xcode_air.py
    python3 verify_xcode_air.py

The comparison searches both DerivedData/Build/Products/Debug-iphoneos/ArenaGuardAOTTest.app and its optional .XCInstall/.../Wrapper/ArenaGuardAOTTest.app, comparing critical resources with the already-built IPA. It does not print UUIDs or private SWF contents.

To capture native startup logs, keep the app open, then in Terminal:

    log show --last 5m --info --style compact \
      --predicate 'process == "ArenaGuardAOTTest" OR process == "ArenaGuardAOT" OR eventMessage CONTAINS[c] "com.bohdank.arenaaottest"' \
      2>/dev/null | tail -n 100

Review and redact any IDs or tokens before sharing. In Xcode you can also use View > Debug Area > Activate Console (Shift-Command-C) to see runtime diagnostics.

If no error appears and the app is still frozen, sample the process to see what its main thread is doing:

    PID="$(pgrep -n -x ArenaGuardAOTTest)"
    test -n "$PID" && sample "$PID" 5 -file "$HOME/Desktop/ArenaGuardAOT-sample.txt"

This may prompt for permissions. The resulting file can be large and may reveal personal paths; inspect before sharing.

The existing AIR SWF still has its Android-derived startup/account configuration and the APK lacks original iOS native extensions. We may need an ActionScript patch later, but first establish whether the SWF was loaded at all.

## AOT AIR splash stays visible: test the legacy UIKit lifecycle

The official App Store-installed ArenaGuard launches on the same Mac with no UIApplicationSceneManifest. Our AIR iOS AOT IPA has a scene configuration with CTAIRSceneDelegate and UISceneStoryboardFile=Main. When paused in LLDB the AOT app's main thread was idle in the UIKit/AppKit run loop, while its AIR background threads were waiting. This does not prove the scene manifest caused the stalled launch, but it is a useful controlled experiment.

The Xcode build-phase script now has an optional flag AIR_LEGACY_LIFECYCLE=1. This removes UIApplicationSceneManifest **only from the Xcode-built experimental app**; it does not modify or re-sign the source IPA or the official ArenaGuard app. It leaves UILaunchStoryboardName (the splash image) untouched.

Download the latest script from GitHub; leave the rest of the Xcode target configured as before. Change the Xcode TARGETS > ArenaGuardAOTTest > Build Phases > Run Script contents to:

    AIR_LEGACY_LIFECYCLE=1 /bin/bash "$HOME/Downloads/ArenaGuard_AIR_recovery/xcode_embed_air_ipa.sh"

Clean Build Folder, then Run with My Mac (Designed for iPad).

After the build, verify Xcode did not restore the scene manifest after the script ran:

    APP="$HOME/Library/Developer/Xcode/DerivedData/ArenaGuardAOTTest-cvosjzaddgktdjgjpdgjnswhpagc/Build/Products/Debug-iphoneos/ArenaGuardAOTTest.app"
    /usr/libexec/PlistBuddy -c "Print :UIApplicationSceneManifest" "$APP/Info.plist"

"Does Not Exist" is the expected outcome for this experiment; it is not a build error.

Restore the original AIR scene configuration by changing the Xcode Run Script to:

    AIR_LEGACY_LIFECYCLE=0 /bin/bash "$HOME/Downloads/ArenaGuard_AIR_recovery/xcode_embed_air_ipa.sh"

Clean and Run once more. Do not remove the scene declaration from the original AIR application descriptor until we see actual improvement. The current AIR runtime might need its own CTAIRSceneDelegate, in which case legacy mode may still stay at the splash or may fail.

## Installation diagnostics

After the original IPA installer fails, you can collect recent installation errors:

    log show --last 5m --info --style compact --predicate 'eventMessage CONTAINS[c] "com.bohdank.arenaaottest" OR eventMessage CONTAINS[c] "free provisioning" OR eventMessage CONTAINS[c] "not allowed to be installed" OR process == "appinstalld" OR process == "installd"' 2>/dev/null | tail -n 100

Review the output and redact private IDs before sharing.

Sources:
- https://developer.apple.com/documentation/xcode/running-custom-scripts-during-a-build
- https://developer.apple.com/documentation/apple-silicon/running-your-ios-apps-in-macos
- https://developer.apple.com/forums/topics/code-signing-topic/certificates-identifiers-and-profiles
