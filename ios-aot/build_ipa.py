#!/usr/bin/env python3
"""Prepare an experimental ArenaGuard iOS AOT IPA from an existing AIR recovery.

No ArenaGuard binaries, account IDs, certificates, or provisioning profiles are
contained in this script. The original project is not modified.

Prepare (no Apple account needed):
    python3 build_ipa.py --project ~/Downloads/ArenaGuard_AIR_recovery

Build after obtaining your own legitimate signing materials:
    python3 build_ipa.py --project ~/Downloads/ArenaGuard_AIR_recovery \
      --build --p12 ~/private/ios-signing.p12 \
      --provisioning-profile ~/private/ArenaGuard.mobileprovision \
      --bundle-id com.example.arena-aot

The AOT target is ipa-ad-hoc, not an interpreter target.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

AIR_NS = "http://ns.adobe.com/air/application/51.3"
ET.register_namespace("", AIR_NS)
Q = lambda local: f"{{{AIR_NS}}}{local}"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while data := file.read(1048576):
            digest.update(data)
    return digest.hexdigest()


def fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def describe_ane_extensions(extdir: Path) -> list[str]:
    """List extension IDs from actual cross-platform ANE archives, not APK subfolders."""
    if not extdir.is_dir():
        fail(f"ANE folder not found: {extdir}")
    result: list[str] = []
    archives = sorted(extdir.glob("*.ane"))
    if not archives:
        fail(f"No .ane archives in {extdir}; Android APK's extracted extension folders are not ANEs")
    for archive in archives:
        try:
            with zipfile.ZipFile(archive) as z:
                meta = ET.fromstring(z.read("META-INF/ANE/extension.xml"))
                extension_id = next((el.text for el in meta.iter()
                                     if el.tag.rsplit("}", 1)[-1] == "id" and el.text), None)
                platforms = {p.split("/")[2] for p in z.namelist()
                             if p.startswith("META-INF/ANE/") and len(p.split("/")) > 3}
        except (zipfile.BadZipFile, KeyError, ET.ParseError) as error:
            fail(f"Invalid ANE {archive.name}: {error}")
        if not extension_id:
            fail(f"Could not read extension ID from {archive.name}")
        if not ({"iPhone-ARM", "iPhone-ARM64", "default"} & platforms):
            fail(f"{archive.name} does not provide iOS or default ANE implementation ({platforms})")
        if "iPhone-ARM" not in platforms and "iPhone-ARM64" not in platforms:
            print(f"WARNING: {archive.name} only has a default fallback; native iOS calls might fail")
        print(f"  ANE: {extension_id} ({archive.name})")
        if extension_id in result:
            fail(f"Duplicate ANE ID: {extension_id}")
        result.append(extension_id)
    return result


def prepare(project: Path, workspace: Path, swf: Path, bundle_id: str,
            extdir: Path | None, iphone_only: bool = False) -> tuple[Path, Path]:
    source_app = project / "app"
    descriptor_source = project / "application-ios.xml"
    if not source_app.is_dir() or not (source_app / "wormix-mobile.swf").is_file():
        fail(f"Not a recovered Wormix AIR project: {project}")
    if not descriptor_source.is_file():
        fail(f"Missing iOS descriptor: {descriptor_source}")
    if not swf.is_file():
        fail(f"SWF not found: {swf}")
    if not (swf.read_bytes()[:3] in (b"FWS", b"CWS", b"ZWS")):
        fail(f"File does not look like a SWF: {swf}")
    if workspace == project or workspace == source_app or source_app in workspace.parents:
        fail("Workspace must not be the game project or inside project/app")
    if not bundle_id or len(bundle_id.split(".")) < 2 or any(
            not component or not all(c.isalnum() or c in "-_" for c in component)
            for component in bundle_id.split(".")):
        fail("Invalid bundle ID; use something like com.yourteam.arena-aot")

    print(f"Source SWF: {swf}")
    print(f"SHA-256: {sha256(swf)}")
    if swf.name == "wormix-mobile.swf":
        print("NOTE: An earlier UUID patch may have embedded an account ID in this SWF.")
    workspace.mkdir(parents=True, exist_ok=True)
    destination = workspace / "stage" / "app"
    if destination.exists():
        shutil.rmtree(destination)
    print(f"Copying assets to isolated staging folder: {destination}")
    shutil.copytree(source_app, destination,
                    ignore=shutil.ignore_patterns(".DS_Store", "__MACOSX", ".git"))
    shutil.copy2(swf, destination / "wormix-mobile.swf")

    ios_assets = destination / "sprites" / "ios"
    android_assets = destination / "sprites" / "android"
    if not ios_assets.exists():
        if not android_assets.is_dir():
            fail("Missing Android sprites; cannot create an iOS test asset directory")
        print("Copying sprites/android -> sprites/ios (the SWF's iOS config expects this path)")
        shutil.copytree(android_assets, ios_assets)

    tree = ET.parse(descriptor_source)
    root = tree.getroot()
    if root.tag.rsplit("}", 1)[-1] != "application":
        fail("Input is not an AIR application descriptor")
    id_node = root.find(Q("id"))
    if id_node is None:
        fail("No application ID in descriptor")
    id_node.text = bundle_id
    filename = root.find(Q("filename"))
    if filename is not None:
        filename.text = "ArenaGuardAOT"
    name = root.find(Q("name"))
    if name is not None:
        name.text = "ArenaGuard AOT Test"
    language = root.find(Q("supportedLanguages"))
    if language is None:
        ET.SubElement(root, Q("supportedLanguages")).text = "en ru"
    for node in list(root):
        if node.tag.rsplit("}", 1)[-1] in ("android", "macOS", "windows"):
            root.remove(node)

    # Match the App Store version's iPhone + iPad support by default. In AIR,
    # this goes in the iPhone/InfoAdditions XML plist fragment. This does NOT
    # override Apple's macOS provisioning / installation restrictions.
    iphone = root.find(Q("iPhone"))
    if iphone is None:
        iphone = ET.SubElement(root, Q("iPhone"))
    info = iphone.find(Q("InfoAdditions"))
    if info is None:
        info = ET.SubElement(iphone, Q("InfoAdditions"))
    original_fragment = (info.text or "").strip()
    try:
        additions = plistlib.loads(
            ('<?xml version="1.0" encoding="UTF-8"?>'
             '<plist version="1.0"><dict>' + original_fragment
             + '</dict></plist>').encode("utf-8"))
    except (ValueError, TypeError, ET.ParseError) as error:
        fail(f"Cannot safely preserve existing iOS InfoAdditions: {error}")
    additions["UIDeviceFamily"] = ["1"] if iphone_only else ["1", "2"]
    plist_xml = plistlib.dumps(additions, fmt=plistlib.FMT_XML).decode("utf-8")
    info.text = plist_xml.split("<dict>", 1)[1].split("</dict>", 1)[0]

    # An Android APK is missing the iOS-native libraries for its extensions.
    # Do not advertise unsupported extensionIDs to ADT; genuine iOS ANEs may
    # be supplied separately through --extdir.
    old_ext = root.find(Q("extensions"))
    if old_ext is not None:
        root.remove(old_ext)
    ext_ids = describe_ane_extensions(extdir) if extdir else []
    if ext_ids:
        ext_element = ET.SubElement(root, Q("extensions"))
        for extension_id in ext_ids:
            ET.SubElement(ext_element, Q("extensionID")).text = extension_id

    descriptor = workspace / "application-ios-aot.xml"
    tree.write(descriptor, encoding="utf-8", xml_declaration=True)
    try:
        ET.parse(descriptor)
    except ET.ParseError as error:
        fail(f"Generated descriptor is invalid XML: {error}")

    print(f"Descriptor: {descriptor}")
    print(f"App ID: {bundle_id}")
    print(f"iOS device families: {'iPhone only' if iphone_only else 'iPhone + iPad'}")
    print(f"SWF in stage: {sha256(destination / 'wormix-mobile.swf')}")
    print(f"iOS assets: {sum(1 for p in ios_assets.rglob('*') if p.is_file())} files")
    print()
    print("KNOWN LIMITATIONS:")
    print("  - The APK did not include working iOS ANEs.")
    print("  - IosMobileAssetsConfigs changes some ATF room textures to PNG;")
    print("    the corresponding PNGs are absent from the Android APK.")
    print("  - Selecting iOS mode, native login and real iCloud access are not established.")
    print("  - The resulting IPA may fail AOT compilation or fail at runtime.")
    return descriptor, destination


def build(args: argparse.Namespace, descriptor: Path, staged_app: Path, workspace: Path) -> None:
    if sys.platform != "darwin":
        fail("ADT iOS AOT packaging must be run on macOS")
    if args.target not in ("ipa-ad-hoc", "ipa-debug"):
        fail("Only AOT targets are supported; interpreter and ipa-test are deliberately excluded")
    air_home = Path(os.environ.get("AIR_HOME", "~/sdks/air/AIRSDK_51.5.1")).expanduser().resolve()
    adt = air_home / "bin" / "adt"
    if not adt.is_file():
        fail(f"ADT not found: {adt}. Set AIR_HOME to your installed AIR SDK")
    if not args.provisioning_profile:
        fail("--build requires --provisioning-profile (even when using Keychain signing)")
    if bool(args.p12) == bool(args.keychain_alias):
        fail("Choose exactly one signing source: --p12 FILE or --keychain-alias NAME")
    profile = Path(args.provisioning_profile).expanduser().resolve()
    if not profile.is_file():
        fail(f"iOS provisioning profile does not exist: {profile}")
    if args.p12:
        p12 = Path(args.p12).expanduser().resolve()
        if not p12.is_file():
            fail(f"Signing .p12 does not exist: {p12}")
        signing_options = ["-storetype", "pkcs12", "-keystore", str(p12)]
    else:
        # KeychainStore uses the existing Apple-issued identity and private key
        # in this Mac's login Keychain. No PKCS12 export is needed.
        signing_options = ["-storetype", "KeychainStore", "-providerName", "Apple",
                           "-alias", args.keychain_alias]
    if args.target == "ipa-ad-hoc" and args.keychain_alias:
        print("WARNING: ipa-ad-hoc normally needs an Apple Distribution identity;")
        print("         use --target ipa-debug with an Apple Development identity.")
    ipa = (Path(args.output).expanduser().resolve() if args.output
           else workspace / "ArenaGuard-iOS-AOT.ipa")

    command = [str(adt), "-package", "-target", args.target,
               *signing_options, "-provisioning-profile", str(profile),
               str(ipa), str(descriptor)]
    if args.platformsdk:
        command += ["-platformsdk", str(Path(args.platformsdk).expanduser().resolve())]
    command += ["-C", str(staged_app), "."]
    if args.extdir:
        command += ["-extdir", str(Path(args.extdir).expanduser().resolve())]
    if ipa.exists():
        ipa.unlink()
    print("Packaging with HARMAN ADT using AOT target:", args.target)
    if args.p12:
        print("Certificate password is prompted by ADT; never enter it in the shell command.")
    else:
        print("Using existing macOS Keychain identity; macOS may prompt for key access.")
    print("Source and signing files stay on your Mac. Do not upload the IPA publicly.")
    try:
        subprocess.run(command, check=True, cwd=workspace)
    except subprocess.CalledProcessError as error:
        fail(f"ADT returned code {error.returncode}. See its error output above.")
    if not ipa.is_file():
        fail("ADT finished but did not produce the IPA")
    inspect_ipa(ipa)


def inspect_ipa(ipa: Path) -> None:
    with zipfile.ZipFile(ipa) as archive:
        names = archive.namelist()
        plist_path = next((n for n in names if n.startswith("Payload/") and
                           n.endswith(".app/Info.plist") and n.count("/") == 2), None)
        if not plist_path:
            fail("IPA missing Payload/<name>.app/Info.plist")
        info = plistlib.loads(archive.read(plist_path))
        exe = info.get("CFBundleExecutable", "")
        app_root = plist_path.rsplit("/", 1)[0]
        candidate = f"{app_root}/{exe}"
        if not exe or candidate not in names:
            fail("IPA does not contain the executable listed in Info.plist")
        binary_header = archive.read(candidate)[:4]
        if binary_header not in (bytes.fromhex("cffaedfe"), bytes.fromhex("cafebabe"),
                                 bytes.fromhex("cafebabf"), bytes.fromhex("feedfacf")):
            fail("IPA main executable does not look like a Mach-O binary")
        print(f"IPA ready: {ipa}")
        print(f"Bundle ID: {info.get('CFBundleIdentifier')}")
        print(f"Main executable: {candidate}")
        print(f"SHA-256: {sha256(ipa)}")
        print("The IPA has a native executable. PlayCover compatibility still needs testing.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default="~/Downloads/Wormix_AIR_recovery",
                        help="ArenaGuard AIR recovery folder, containing app/ and application-ios.xml")
    parser.add_argument("--workspace", help="local output folder; default: project/.arena-ios-aot")
    parser.add_argument("--swf", help="SWF build to package; default: project/app/wormix-mobile.swf")
    parser.add_argument("--bundle-id", default="ru.pragmatix.wormix.mobile.recovery",
                        help="Must match your Apple provisioning profile for --build")
    parser.add_argument("--build", action="store_true",
                        help="Run ADT AOT compilation and signing after staging")
    parser.add_argument("--target", choices=("ipa-ad-hoc", "ipa-debug"), default="ipa-ad-hoc")
    parser.add_argument("--iphone-only", action="store_true",
                        help="Disable iPad support (default is iPhone + iPad, like official ArenaGuard)")
    parser.add_argument("--p12", help="Apple-issued signing certificate exported as PKCS#12")
    parser.add_argument("--keychain-alias",
                        help="Existing Apple Development/Distribution identity name in macOS Keychain")
    parser.add_argument("--provisioning-profile", help="matching Apple .mobileprovision file")
    parser.add_argument("--extdir", help="optional folder containing real iOS-compatible .ane files")
    parser.add_argument("--platformsdk", help="optional external iPhoneOS SDK path")
    parser.add_argument("--output", help="optional destination .ipa path")
    parser.add_argument("--inspect", help="inspect an existing IPA file instead of building")
    args = parser.parse_args()
    if args.inspect:
        inspect_ipa(Path(args.inspect).expanduser().resolve())
        return
    project = Path(args.project).expanduser().resolve()
    workspace = (Path(args.workspace).expanduser().resolve() if args.workspace
                 else project / ".arena-ios-aot")
    swf = (Path(args.swf).expanduser().resolve() if args.swf
           else project / "app" / "wormix-mobile.swf")
    extdir = Path(args.extdir).expanduser().resolve() if args.extdir else None
    descriptor, staged_app = prepare(project, workspace, swf, args.bundle_id, extdir,
                                   args.iphone_only)
    if args.build:
        build(args, descriptor, staged_app, workspace)
    else:
        print()
        print("Preparation finished. No IPA compiled or signed.")
        print("Next: obtain an Apple signing identity and matching provisioning profile,")
        print("then rerun with --build --provisioning-profile FILE and either")
        print("--p12 FILE or --keychain-alias 'Apple Development: ...'.")
        print("See ios-aot/README.md for steps and PlayCover instructions.")


if __name__ == "__main__":
    main()
