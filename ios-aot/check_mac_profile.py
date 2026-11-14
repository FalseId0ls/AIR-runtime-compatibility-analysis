#!/usr/bin/env python3
"""Find an Xcode iOS development provisioning profile for this Apple Silicon Mac.

Runs locally; never sends or prints a machine identifier or signing secrets.
Compatible with the system Python and modern Conda Python (uses plistlib.loads).
"""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import plistlib
import re
import subprocess


def mac_provisioning_id():
    proc = subprocess.run(
        ["system_profiler", "SPHardwareDataType"],
        text=True, capture_output=True, check=True
    )
    match = re.search(r"Provisioning UDID:\s*(\S+)", proc.stdout)
    return match.group(1) if match else None


def normalize(s):
    return re.sub(r"[^0-9A-F]", "", s.upper())


def profile_files():
    root = Path.home() / "Library"
    search_roots = (
        root / "MobileDevice" / "Provisioning Profiles",
        root / "Developer" / "Xcode" / "UserData" / "Provisioning Profiles",
        root / "Developer" / "Xcode" / "DerivedData",
    )
    seen = set()
    for directory in search_roots:
        if not directory.is_dir():
            continue
        for path in directory.rglob("*.mobileprovision"):
            if path not in seen:
                seen.add(path)
                yield path


def decode_profile(path):
    proc = subprocess.run(
        ["security", "cms", "-D", "-i", str(path)],
        capture_output=True
    )
    if proc.returncode:
        raise ValueError(proc.stderr.decode("utf-8", "replace").strip())
    return plistlib.loads(proc.stdout)


def bundle_matches(bundle_id, entitlement):
    app_id = entitlement.split(".", 1)[1] if "." in entitlement else entitlement
    if app_id == bundle_id:
        return True
    if app_id.endswith("*"):
        return bundle_id.startswith(app_id[:-1])
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-id", default="com.bohdank.wormixaottest",
                        help="expected AIR package bundle ID")
    args = parser.parse_args()
    mac = mac_provisioning_id()
    if not mac:
        print("Provisioning UDID not found in system_profiler output.")
        print("Run: system_profiler SPHardwareDataType")
        return 2
    print("Mac provisioning UDID detected (value hidden).")
    print("Looking for profiles matching:", args.bundle_id)
    found = False
    authorized = False
    for path in profile_files():
        try:
            profile = decode_profile(path)
        except (ValueError, plistlib.InvalidFileException) as exc:
            print("Skipping unreadable provisioning file:", path, exc)
            continue
        entitlements = profile.get("Entitlements", {})
        app_id = entitlements.get("application-identifier", "")
        if not bundle_matches(args.bundle_id, app_id):
            continue
        found = True
        included = normalize(mac) in {
            normalize(item) for item in profile.get("ProvisionedDevices", [])
        }
        expiry = profile.get("ExpirationDate")
        valid = bool(expiry and expiry.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc))
        authorized = authorized or (included and valid)
        print()
        print("Profile path:", path)
        print("Profile name:", profile.get("Name", "(unnamed)"))
        print("Mac authorized:", "YES" if included else "NO")
        print("Profile unexpired:", "YES" if valid else "NO")
        print("Development entitlement:", bool(entitlements.get("get-task-allow")))
        print("Platform:", profile.get("Platform"))
        print("Authorized devices:", len(profile.get("ProvisionedDevices", [])))
        print("Expires:", expiry)
    print()
    if not found:
        print("No matching profile found. Make sure Xcode ran this exact app ID")
        print("on My Mac (Designed for iPad), not a connected iPhone.")
        return 1
    if authorized:
        print("SUCCESS: Found an unexpired profile matching this Mac and bundle ID.")
        print("Use its Profile path in build_ipa.py with --target ipa-debug.")
        return 0
    print("No matching unexpired profile includes this Mac.")
    print("Check that Xcode's destination was My Mac (Designed for iPad).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
