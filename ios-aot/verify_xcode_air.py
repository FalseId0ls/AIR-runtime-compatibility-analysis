#!/usr/bin/env python3
"""Compare the AIR AOT IPA against the Xcode-built iOS-on-Mac app.

This only reads local build files. It does not upload files, alter signing, or
print UUIDs, account IDs, private keys, or SWF contents.

Run:
  python3 verify_xcode_air.py
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import plistlib
import subprocess
import sys
import zipfile

IGNORED = {"Info.plist", "PkgInfo", "embedded.mobileprovision"}
CRITICAL = ("wormix-mobile.swf", "META-INF/AIR/application.xml")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_ipa(path: Path):
    with zipfile.ZipFile(path) as z:
        plist_candidates = [
            n for n in z.namelist()
            if n.startswith("Payload/") and n.count("/") == 2
            and n.endswith(".app/Info.plist")
        ]
        if len(plist_candidates) != 1:
            raise ValueError("IPA does not have exactly one Payload/*.app/Info.plist")
        root = plist_candidates[0].rsplit("/", 1)[0] + "/"
        files = {name[len(root):]: z.read(name)
                 for name in z.namelist()
                 if name.startswith(root) and not name.endswith("/")}
    return plistlib.loads(files["Info.plist"]), files


def is_ignored(relative: str, binary: str) -> bool:
    return (relative in IGNORED or relative == binary
            or relative.startswith("_CodeSignature/")
            or relative.startswith("SC_Info/"))


def print_plist(label: str, info: dict):
    print(label)
    for key in ("CFBundleIdentifier", "CFBundleExecutable", "UIDeviceFamily",
                "UILaunchStoryboardName", "UIMainStoryboardFile",
                "UIApplicationSceneManifest", "MinimumOSVersion",
                "CFBundleSupportedPlatforms"):
        value = info.get(key, "<absent>")
        if key == "UIApplicationSceneManifest":
            value = "present" if key in info else "<absent>"
        print("   {}: {}".format(key, value))


def inspect_variant(source: dict, src_data: dict, app: Path):
    if not (app / "Info.plist").is_file():
        print("SKIPPED (no Info.plist):", app)
        return
    print("\n" + "=" * 70)
    print("Xcode app:", app)
    try:
        target = plistlib.loads((app / "Info.plist").read_bytes())
    except (ValueError, OSError) as error:
        print("ERROR reading Info.plist:", error)
        return
    print_plist("  Xcode app Info.plist:", target)
    exe = target.get("CFBundleExecutable", "")
    if exe and (app / exe).is_file():
        print("  Native executable: present, size", (app / exe).stat().st_size)
        p = subprocess.run(["xcrun", "vtool", "-show-build", str(app / exe)],
                           capture_output=True, text=True)
        print("  Native target:", " | ".join(
            line.strip() for line in p.stdout.splitlines()
            if "platform " in line or "minos " in line or "sdk " in line))
    else:
        print("  Native executable: MISSING (expected: {})".format(exe))
    for critical in CRITICAL:
        data = src_data.get(critical)
        file = app / critical
        if data is None:
            print("  {}: not included in original IPA".format(critical))
        elif file.is_file():
            same = sha256_bytes(data) == sha256_bytes(file.read_bytes())
            print("  {}: present, bytes={}, matches_IPA={}".format(
                critical, file.stat().st_size, same))
        else:
            print("  {}: MISSING".format(critical))
    # Avoid dumping file names if the user has embedded private account data.
    missing = [
        rel for rel in src_data
        if not is_ignored(rel, source.get("CFBundleExecutable", ""))
        and not (app / rel).is_file()
    ]
    print("  Files missing from original IPA (excluding signatures/metadata):",
          len(missing))
    for rel in missing[:20]:
        print("    MISSING:", rel)
    if len(missing) > 20:
        print("    ... and", len(missing) - 20, "more")
    if source.get("CFBundleIdentifier") != target.get("CFBundleIdentifier"):
        print("  WARNING: Xcode and IPA bundle IDs differ.")
    if missing:
        print("  WARNING: AIR resources did not all survive Xcode's build.")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ipa", default="~/Downloads/Wormix_AIR_recovery/.arena-ios-aot/ArenaGuard-iOS-AOT.ipa")
    p.add_argument("--derived-data", default="~/Library/Developer/Xcode/DerivedData")
    p.add_argument("--target", default="ArenaGuardAOTTest")
    args = p.parse_args()
    ipa = Path(args.ipa).expanduser().resolve()
    if not ipa.is_file():
        print("IPA not found:", ipa)
        return 2
    source, files = load_ipa(ipa)
    print("IPA:", ipa)
    print_plist("  Original AIR Info.plist:", source)
    dd = Path(args.derived_data).expanduser()
    found = []
    for root in dd.glob(args.target + "-*"):
        for app in (
            root / "Build/Products/Debug-iphoneos" / (args.target + ".app"),
            root / "Build/Products/Debug-iphoneos/.XCInstall"
            / (args.target + ".app") / "Wrapper" / (args.target + ".app"),
        ):
            if app.is_dir():
                found.append(app)
    if not found:
        print("\nNo matching Xcode app bundles found in DerivedData.")
        return 1
    for app in found:
        inspect_variant(source, files, app)
    print("\nIf AIR resources match but the launch storyboard remains indefinitely,")
    print("capture Xcode Debug Console output and a native process sample next.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
