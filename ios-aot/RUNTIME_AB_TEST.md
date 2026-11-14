# AIR iOS-on-Mac startup A/B test: 51.5.1 versus 51.3.4.3

## Observed evidence

1. Current AIR 51.5.1 iOS AOT build launches from the Xcode iOS-on-Mac deployment bridge but stays on the "Created using the AIR SDK" launch storyboard.
2. LLDB main thread is in the UIKit/AppKit event loop; AIR background threads wait. Xcode build-product verification confirms the SWF and all IPA files are present. This does not by itself establish which callback is missing.
3. Current AIR 51.5.1 has CTAIRSceneDelegate configured by UIApplicationSceneManifest (Main storyboard). The official App Store ArenaGuard iOS app running successfully on the Mac does not have a UIApplicationSceneManifest.
4. Experimentally removing the manifest from the 51.5.1 build results in EXC_BAD_ACCESS at 0x68 in AIR's native application/window code, with the exact instruction sequence ldr x8, [x19, #0x10]; ldr x8, [x8, #0x68].
5. AIR GitHub bug #3377 from 2024 has effectively the same native keyWindow/setFrame + pointer dereference sequence on Mac (Designed for iPad); HARMAN recommended retesting with AIR 51.1.1.
6. AIR 51.4.1.1 (September 23, 2026) introduced scene lifecycle and a new storyboard-based iOS runtime. GitHub issue #4356 reports a new launch-screen root VC crash on 51.4.1.1 but not 51.3.4. This makes the 51.3.4.3 runtime a useful comparison, not a guaranteed workaround.

## Controlled test of the older AIR runtime

Keep AIR 51.5.1 installed. If AIR SDK 51.3.4.3 is not installed, download it through official AIR SDK Manager and install it in a **separate directory** (for example $HOME/sdks/air/AIRSDK_51.3.4.3). Do not overwrite the newer version.

The existing build_ipa.py takes its ADT binary from AIR_HOME, so we can produce a second, independent IPA without repatching ArenaGuard.

    cd ~/Downloads/ArenaGuard_AIR_recovery
    curl -fL https://raw.githubusercontent.com/FalseId0ls/arena-runtime-toolkit/arena-ios-aot/ios-aot/build_ipa.py -o build_ipa.py
    export AIR_HOME="$HOME/sdks/air/AIRSDK_51.3.4.3"
    test -x "$AIR_HOME/bin/adt" || echo "Install AIR 51.3.4.3 at that path first"

Use the same Mac-authorized Apple development profile and existing signing identity, but a different output filename:

    PROFILE="$HOME/Library/MobileDevice/Provisioning Profiles/2b5dd9a8-4224-4910-bd40-906e59a6a6ff.mobileprovision"
    IDENTITY="$(security find-identity -v -p codesigning | sed -n 's/.*"\(Apple Development:[^"]*\)".*/\1/p' | head -n 1)"
    python3 build_ipa.py --project "$PWD" --build --target ipa-debug \
       --bundle-id com.bohdank.arenaaottest \
       --keychain-alias "$IDENTITY" \
       --provisioning-profile "$PROFILE" \
       --output "$PWD/.arena-ios-aot/ArenaGuard-AOT-51.3.4.3.ipa"

Keep in mind: free Personal Team profiles expire quickly; this specific one expires on November 21, 2026. Renew using Xcode if required. Signing with old AIR may fail for different reasons; do not treat this as evidence that AOT compilation is impossible.

After a successful build, compare the old/new iOS plists:

    python3 build_ipa.py --inspect .arena-ios-aot/ArenaGuard-AOT-51.3.4.3.ipa

    python3 - <<'PY'
    import plistlib,zipfile
    for p in (".arena-ios-aot/ArenaGuard-iOS-AOT.ipa",
              ".arena-ios-aot/ArenaGuard-AOT-51.3.4.3.ipa"):
        with zipfile.ZipFile(p) as z:
            f = next(f for f in z.namelist() if f.startswith("Payload/")
                     and f.endswith(".app/Info.plist"))
            d = plistlib.loads(z.read(f))
        print(p)
        print("  scenes:", d.get("UIApplicationSceneManifest"))
        print("  target:", d.get("CFBundleIdentifier"))
    PY

## Launch the older AOT IPA via the existing Xcode project

Download latest bridge script, which supports AIR_IPA_PATH:

    curl -fL https://raw.githubusercontent.com/FalseId0ls/arena-runtime-toolkit/arena-ios-aot/ios-aot/xcode_embed_air_ipa.sh -o xcode_embed_air_ipa.sh
    bash -n xcode_embed_air_ipa.sh

In your COPY of ArenaGuardAOTTest iOS Xcode target, set Run Script Shell to /bin/bash and put these lines in the BODY (never in the Shell interpreter field):

    export AIR_LEGACY_LIFECYCLE=0
    export AIR_IPA_PATH="$HOME/Downloads/ArenaGuard_AIR_recovery/.arena-ios-aot/ArenaGuard-AOT-51.3.4.3.ipa"
    /bin/bash "$HOME/Downloads/ArenaGuard_AIR_recovery/xcode_embed_air_ipa.sh"

Keep the My Mac (Designed for iPad) Run destination and the experiment-only target User Script Sandboxing setting. Choose Product > Clean Build Folder and Run.

This defaults to the **original lifecycle provided by the IPA**: if 51.3.4.3 did not include UIApplicationSceneManifest, the build will not insert one. Never force the 51.5.1 legacy setting as a permanent workaround; that experiment already crashed.

To switch back to the known 51.5.1 control, set AIR_IPA_PATH to .arena-ios-aot/ArenaGuard-iOS-AOT.ipa (or unset it), keep AIR_LEGACY_LIFECYCLE=0, then clean and run.

## Next if 51.3.4.3 also fails

Confirm whether AIR's launch scene storyboard exists in the actual built bundle and whether an AIR delegate gets UIKit callbacks. Prefer a minimal blank ActionScript AIR test with the same SDK to separate a runtime platform bug from recovered ArenaGuard startup logic. Do not change SWF login/authentication or publish personal IDs until the runtime itself launches normally.

References:
- https://github.com/airsdk/Adobe-Runtime-Support/issues/3377
- https://github.com/airsdk/Adobe-Runtime-Support/issues/4356
- https://airsdk.dev/news/2026/09/23/release-51.4.1.1
- https://airsdk.dev/news/2026/09/04/release-51.3.4.3
