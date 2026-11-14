#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "This SwiftUI app must be built on macOS with Xcode Command Line Tools." >&2
  exit 1
fi

swift build -c release --product ArenaGuardLauncher
BIN_DIR="$(swift build -c release --show-bin-path)"
# Never overwrite a signed executable in place. macOS caches signature data
# per file identity; in-place updates can produce CODESIGNING / Invalid Page.
DIST="$PWD/dist"
APP="$DIST/ArenaGuardLauncher.app"
mkdir -p "$DIST"
STAGING="$(mktemp -d "$DIST/.arena-stage.XXXXXX")"
trap 'rm -rf "$STAGING"' EXIT
STAGED_APP="$STAGING/ArenaGuardLauncher.app"
mkdir -p "$STAGED_APP/Contents/MacOS" "$STAGED_APP/Contents/Resources"
cp "$BIN_DIR/ArenaGuardLauncher" "$STAGED_APP/Contents/MacOS/ArenaGuardLauncher"
chmod +x "$STAGED_APP/Contents/MacOS/ArenaGuardLauncher"
cat > "$STAGED_APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleExecutable</key><string>ArenaGuardLauncher</string>
  <key>CFBundleIdentifier</key><string>local.arena.launcher</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>ArenaGuard Launcher</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST
# Sign only the staged copy. Never re-sign or truncate a previously
# launched app's executable in place.
# Ad-hoc signatures are appropriate for local builds, not distribution.
codesign --force --sign - "$STAGED_APP"
codesign --verify --deep --strict --verbose=2 "$STAGED_APP"

# Avoid removing the executable of an active launcher.
if pgrep -x ArenaGuardLauncher >/dev/null 2>&1; then
  echo "A ArenaGuardLauncher process is still running. Quit it, then rebuild." >&2
  exit 1
fi

# Move the old signed bundle out of the way and install a new, differently
# identified file. This avoids invalidating macOS' cached code signature.
BACKUP="$STAGING/ArenaGuardLauncher.previous.app"
if [[ -e "$APP" ]]; then
  mv "$APP" "$BACKUP"
fi
if ! mv "$STAGED_APP" "$APP"; then
  if [[ -d "$BACKUP" ]]; then mv "$BACKUP" "$APP"; fi
  echo "Could not install the newly signed app." >&2
  exit 1
fi
codesign --verify --deep --strict --verbose=2 "$APP"
echo "Built and verified: $APP"
echo "To launch: open '$APP'"