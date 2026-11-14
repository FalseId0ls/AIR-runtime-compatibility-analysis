# ArenaGuard Launcher for macOS

A native **SwiftUI macOS launcher** for your existing ArenaGuard Adobe AIR recovery project. No game binaries, UUIDs, account keys, or private logs are stored in this repository.

## Build on Apple Silicon Mac

Requires macOS 13+, Xcode Command Line Tools (`xcode-select --install`), and the HARMAN AIR SDK you already installed.

```bash
cd macos-launcher
bash scripts/build-macos.sh
open dist/ArenaGuardLauncher.app
```

The build script uses Swift Package Manager, then wraps the executable into a locally ad-hoc-signed `.app` bundle. No third-party package dependencies.

## First launch

1. Choose your `~/Downloads/ArenaGuard_AIR_recovery` folder (it must contain `application-macos.xml` and `app/`).
2. Choose the AIR SDK folder, for example `~/sdks/air/AIRSDK_51.5.1`.
3. Select an existing SWF build; leave blank to launch `app/arena-mobile.swf` from your recovered project.
4. Click **Launch ArenaGuard**. The running game and logs appear in the launcher.

**Important:** You must already have your working `app/sprites/mobile-emulator/` asset folder. This launcher does not alter game assets or apply SWF fixes.

## Profiles and bridge behavior

- You can make multiple local profiles (name, platform hint and SWF path). Account UUIDs are **not saved in profiles**.
- Selecting a profile changes **which existing SWF** is launched. This is useful for testing new patched SWF versions without overwriting files.
- `Account UUID (this launch)` is **not saved** in settings.json. It is cleared after every successful launch and after restarting the launcher. Merely entering a UUID does not log you into that account.
- Every launch generates a temporary private JSON file containing the entered session UUID and passes its path to the SWF using AIR's `InvokeEvent.arguments` as `--arena-config <path>`. It exists on disk while the game runs and is removed after a normal game exit. A force-quit or launcher crash may leave it behind; check the `Runs/` directory if necessary.
- Your existing ArenaGuard SWF does **not** parse that argument. A later authorized ActionScript bridge would be required to use values from the configuration. It should retain the game's normal authentication and account-ownership checks.
- The platform hint similarly does not alter the current game's server-side identity.

Example bridge file (for illustration; not uploaded):

```json
{
  "schemaVersion": 1,
  "profileName": "My ArenaGuard",
  "accountUUID": "",
  "platformHint": "android",
  "swfPath": "/your/path/arena-mobile.swf"
}
```

## How it works

The app prepares a per-launch directory at `~/Library/Application Support/ArenaGuardLauncher/Runs/<run-id>/app`, using **symlinks** to your recovery project's assets and to the selected SWF. It then runs:

```bash
"$AIR_HOME/bin/adl" -profile desktop application-macos.xml <temporary-app-root> -- --arena-config <private-config-file>
```

The original `app/arena-mobile.swf` is not overwritten. AIR output is shown in-app and saved as a log at:

`~/Library/Application Support/ArenaGuardLauncher/Logs/`

Non-sensitive local launcher preferences are saved at (the new launcher scrubs old saved UUIDs on startup):

`~/Library/Application Support/ArenaGuardLauncher/settings.json`

All settings and generated files remain on your Mac. No secrets or logs are posted to GitHub by the app. Temporary runs are removed after the game exits normally. Old run directories, historical debug logs, and older personalized SWFs may still contain an account UUID; this change does not erase those copies. The launcher does not claim iCloud provenance or bypass the original authentication flow.

## Notes / limitations

- The `.app` package has **not been compiled on a Mac** in this development environment. The platform-neutral launch/core code was validated with Swift; the native SwiftUI layer needs an actual macOS build to verify.
- This app is a development launcher using **ADL**, not a standalone redistribution of ArenaGuard.
- If AIR reports `invocation forwarded to primary instance`, close the existing game before switching builds; AIR only allows one instance of the same app ID.
- For macOS app distribution outside your machine, Apple Developer ID signing and notarization are additional steps.
- Game assets and account access rights remain the responsibility of their owners. Only use profiles belonging to you.