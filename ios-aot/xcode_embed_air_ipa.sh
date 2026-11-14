#!/bin/bash
# Experimental Run Script Build Phase for a COPY of the working Xcode iOS app.
# Embeds an existing AIR AOT IPA into Xcode's app build BEFORE Xcode signs it.
# This is NOT a standalone IPA installer; it never modifies the original IPA.
set -euo pipefail
error() { echo "error: ArenaGuard AOT/Xcode: $*" >&2; exit 1; }
note() { echo "note: ArenaGuard AOT/Xcode: $*"; }

# Controlled startup experiment: 0 = AIR's normal iOS scene lifecycle;
# 1 = legacy UIApplicationDelegate lifecycle (matches official ArenaGuard).
# This flag changes ONLY the generated Xcode app's Info.plist.
AIR_LEGACY_LIFECYCLE="${AIR_LEGACY_LIFECYCLE:-0}"
case "$AIR_LEGACY_LIFECYCLE" in
  0|1) ;;
  *) error "AIR_LEGACY_LIFECYCLE must be 0 or 1" ;;
esac
note "Legacy iOS application lifecycle test: $AIR_LEGACY_LIFECYCLE"

# This experimental phase deliberately writes into the Xcode app product.
# Fail with one actionable message instead of dozens of rsync sandbox denies.
if test "${ENABLE_USER_SCRIPT_SANDBOXING:-NO}" = "YES"; then
  error "Xcode User Script Sandboxing is YES. On this experimental app target, set Build Settings > User Script Sandboxing (ENABLE_USER_SCRIPT_SANDBOXING) to NO for Debug, then Clean Build Folder and Run."
fi

test "$PLATFORM_NAME" = "iphoneos" ||
  error "Expected iOS-on-Mac destination, not Mac Catalyst or an iOS simulator"
# Select a different AIR runtime's IPA without touching the current working build.
# The source IPA must already be signed/provisioned for the same bundle ID.
IPA="${AIR_IPA_PATH:-$HOME/Downloads/Wormix_AIR_recovery/.arena-ios-aot/ArenaGuard-iOS-AOT.ipa}"
test -f "$IPA" || error "IPA not found: $IPA"
note "Source IPA: $IPA"
DEST="$TARGET_BUILD_DIR/$WRAPPER_NAME"
test -d "$DEST" || error "Xcode app missing: $DEST"

# The modern Xcode build graph can run target scripts before the generated
# Info.plist is populated. The build settings are authoritative at this stage.
XCODE_ID="${PRODUCT_BUNDLE_IDENTIFIER:-}"
XCODE_EXEC="${EXECUTABLE_NAME:-}"
test -n "$XCODE_ID" ||
  error "Xcode PRODUCT_BUNDLE_IDENTIFIER is missing in the Run Script environment"
test -n "$XCODE_EXEC" ||
  error "Xcode EXECUTABLE_NAME is missing in the Run Script environment"
case "$XCODE_EXEC" in
  */*|.*|"") error "Unexpected Xcode executable name: $XCODE_EXEC" ;;
esac
note "Xcode bundle ID from build settings: $XCODE_ID"
note "Xcode executable from build settings: $XCODE_EXEC"
if test -f "$DEST/Info.plist"; then
  note "Xcode Info.plist exists; it may still be incomplete"
else
  note "Xcode Info.plist does not exist yet; preparing AIR-derived metadata"
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
ditto -x -k "$IPA" "$TMP"
SRC=""
for path in "$TMP"/Payload/*.app; do
  if test -d "$path"; then
    test -z "$SRC" || error "Multiple .app bundles found in IPA"
    SRC="$path"
  fi
done
test -n "$SRC" || error "No Payload/*.app in IPA"

IPA_ID=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$SRC/Info.plist") ||
  error "IPA's Info.plist is missing CFBundleIdentifier"
test "$IPA_ID" = "$XCODE_ID" ||
  error "Bundle IDs do not match. IPA: $IPA_ID; Xcode build setting: $XCODE_ID"

AIR_EXEC=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$SRC/Info.plist") ||
  error "IPA's Info.plist is missing CFBundleExecutable"
test -f "$SRC/$AIR_EXEC" || error "AIR Mach-O not found"
file "$SRC/$AIR_EXEC" | grep -q arm64 || error "AIR executable must contain arm64"
xcrun vtool -show-build "$SRC/$AIR_EXEC" | grep -q 'platform IOS' ||
  error "AIR executable is not iOS-targeted"

note "Injecting existing native AOT executable and AIR assets."
# Preserve directory structure and symbolic links, but not original timestamps.
/usr/bin/rsync -rl \
  --exclude '/Info.plist' \
  --exclude '/_CodeSignature/' \
  --exclude '/embedded.mobileprovision' \
  --exclude '/PkgInfo' \
  --exclude "/$AIR_EXEC" \
  "$SRC/" "$DEST/"
/bin/cp -f "$SRC/$AIR_EXEC" "$DEST/$XCODE_EXEC"
/bin/chmod 755 "$DEST/$XCODE_EXEC"

# This stage may precede Xcode's ProcessInfoPlistFile operation.
# Prepare correct IPA UIKit properties without assuming a complete generated plist.
# Preserve Xcode's bundle ID and selected executable name from build settings.
SOURCE_INFO="$SRC/Info.plist" DEST_INFO="$DEST/Info.plist" \
EXPECTED_BUNDLE_ID="$XCODE_ID" EXPECTED_EXECUTABLE="$XCODE_EXEC" \
AIR_LEGACY_LIFECYCLE="$AIR_LEGACY_LIFECYCLE" \
/usr/bin/python3 - <<'PY'
import os
import plistlib

source_path = os.environ["SOURCE_INFO"]
dest_path = os.environ["DEST_INFO"]
with open(source_path, "rb") as stream:
    source = plistlib.load(stream)
if os.path.isfile(dest_path):
    with open(dest_path, "rb") as stream:
        target = plistlib.load(stream)
else:
    target = {}

# In case the Xcode generated plist is not yet complete, take safe defaults
# from AIR's own Info.plist, then restore Xcode's identity and executable name.
for key, value in source.items():
    if key.startswith(("UI", "NS")) or key in (
        "CFBundlePackageType", "CFBundleSupportedPlatforms", "LSRequiresIPhoneOS",
        "CFBundleURLTypes", "ITSAppUsesNonExemptEncryption", "MinimumOSVersion",
    ):
        target[key] = value
for key in ("UIApplicationSceneManifest", "UIMainStoryboardFile", "NSMainNibFile"):
    if key not in source:
        target.pop(key, None)
if os.environ["AIR_LEGACY_LIFECYCLE"] == "1":
    # Official App Store ArenaGuard on macOS uses the pre-scene UIKit lifecycle.
    # Removing the manifest is a controlled experiment; current AIR could
    # require CTAIRSceneDelegate, so this might NOT fix splash-only startup.
    target.pop("UIApplicationSceneManifest", None)
    print("note: AIR legacy lifecycle enabled: UIApplicationSceneManifest removed")
else:
    print("note: AIR scene lifecycle unchanged: CTAIRSceneDelegate retained")
target["CFBundleIdentifier"] = os.environ["EXPECTED_BUNDLE_ID"]
target["CFBundleExecutable"] = os.environ["EXPECTED_EXECUTABLE"]
target.setdefault("CFBundleName", "ArenaGuardAOTTest")
target.setdefault("CFBundlePackageType", "APPL")
with open(dest_path, "wb") as stream:
    plistlib.dump(target, stream)
print("note: AIR UIKit metadata prepared; Xcode bundle ID retained")
PY

note "Native AIR executable copied into Xcode product: $XCODE_EXEC"
note "The build graph may subsequently overwrite this executable/Info.plist."
note "If Run launches the empty SwiftUI test app instead of ArenaGuard, inspect"
note "the final built product to identify whether Xcode linked over the AOT binary."
note "Xcode should sign the final product; installation remains experimental."
