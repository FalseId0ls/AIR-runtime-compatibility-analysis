#!/bin/bash
# Experimental Run Script Build Phase for a COPY of the working Xcode iOS app.
# Embeds an existing AIR AOT IPA into Xcode's app build BEFORE Xcode signs it.
# This is NOT a standalone IPA installer; it never modifies the original IPA.
set -euo pipefail
error() { echo "error: ArenaGuard AOT/Xcode: $*" >&2; exit 1; }
note() { echo "note: ArenaGuard AOT/Xcode: $*"; }

test "$PLATFORM_NAME" = "iphoneos" ||
  error "Expected iOS-on-Mac destination, not Mac Catalyst or an iOS simulator"
IPA="$HOME/Downloads/Wormix_AIR_recovery/.arena-ios-aot/ArenaGuard-iOS-AOT.ipa"
test -f "$IPA" || error "IPA not found: $IPA"
DEST="$TARGET_BUILD_DIR/$WRAPPER_NAME"
test -d "$DEST" || error "Xcode app missing: $DEST"
test -f "$DEST/Info.plist" || error "Xcode Info.plist not generated. Add this as the last Run Script phase."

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

IPA_ID=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$SRC/Info.plist")
XCODE_ID=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$DEST/Info.plist")
test "$IPA_ID" = "$XCODE_ID" ||
  error "Bundle IDs do not match. IPA: $IPA_ID; Xcode: $XCODE_ID"

AIR_EXEC=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$SRC/Info.plist")
XCODE_EXEC=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$DEST/Info.plist")
test -f "$SRC/$AIR_EXEC" || error "AIR Mach-O not found"
file "$SRC/$AIR_EXEC" | grep -q arm64 || error "AIR executable must contain arm64"
xcrun vtool -show-build "$SRC/$AIR_EXEC" | grep -q 'platform IOS' ||
  error "AIR executable is not iOS-targeted"

note "Injecting existing native AOT executable and AIR assets."
/usr/bin/rsync -a \
  --exclude '/Info.plist' \
  --exclude '/_CodeSignature/' \
  --exclude '/embedded.mobileprovision' \
  --exclude '/PkgInfo' \
  --exclude "/$AIR_EXEC" \
  "$SRC/" "$DEST/"
/bin/cp -f "$SRC/$AIR_EXEC" "$DEST/$XCODE_EXEC"
/bin/chmod 755 "$DEST/$XCODE_EXEC"

# Retain Xcode identity, profile, executable name and generated platform info.
# Replace UIKit setup keys with the original AIR app settings.
SOURCE_INFO="$SRC/Info.plist" DEST_INFO="$DEST/Info.plist" /usr/bin/python3 - <<'PY'
import os, plistlib
with open(os.environ["SOURCE_INFO"], "rb") as f:
    source = plistlib.load(f)
with open(os.environ["DEST_INFO"], "rb") as f:
    target = plistlib.load(f)
for k in ("UIApplicationSceneManifest", "UIMainStoryboardFile", "NSMainNibFile"):
    if k not in source:
        target.pop(k, None)
for k, v in source.items():
    if k.startswith(("UI", "NS")) or k in (
        "LSRequiresIPhoneOS", "CFBundleURLTypes", "ITSAppUsesNonExemptEncryption"
    ):
        target[k] = v
with open(os.environ["DEST_INFO"], "wb") as f:
    plistlib.dump(target, f)
PY
note "Native AIR executable copied into Xcode product: $XCODE_EXEC"
note "Xcode should now sign the modified app and attempt native iOS-on-Mac launch."
