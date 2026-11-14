#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "This SwiftUI app must be built on macOS with Xcode Command Line Tools." >&2
  exit 1
fi

swift build -c release --product ArenaGuardLauncher
BIN_DIR="$(swift build -c release --show-bin-path)"
APP="$PWD/dist/ArenaGuardLauncher.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN_DIR/ArenaGuardLauncher" "$APP/Contents/MacOS/ArenaGuardLauncher"
chmod +x "$APP/Contents/MacOS/ArenaGuardLauncher"
cat > "$APP/Contents/Info.plist" <<'PLIST'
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
# Sign for local use. Distributing the app requires proper Developer ID signing/notarization.
codesign --force --sign - "$APP"
echo "Built: $APP"
echo "To launch: open '$APP'"