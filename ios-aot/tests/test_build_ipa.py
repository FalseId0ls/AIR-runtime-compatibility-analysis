#!/usr/bin/env python3
"""Offline tests for the ArenaGuard iOS staging utility (no signing required)."""
import importlib.util
from pathlib import Path
import plistlib
import tempfile
import unittest
from zipfile import ZipFile
import xml.etree.ElementTree as ET

MODULE = Path(__file__).resolve().parents[1] / "build_ipa.py"
spec = importlib.util.spec_from_file_location("build_ipa", MODULE)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.project = self.base / "Wormix_AIR_recovery"
        self.app = self.project / "app"
        (self.app / "sprites" / "android").mkdir(parents=True)
        (self.app / "sprites" / "android" / "spriteSheet_base_0.png").write_bytes(b"PNG")
        (self.app / "wormix-mobile.swf").write_bytes(b"CWS" + b"\0" * 18)
        descriptor = ET.Element(builder.Q("application"))
        ET.SubElement(descriptor, builder.Q("id")).text = "example.original"
        ET.SubElement(descriptor, builder.Q("filename")).text = "ArenaGuard"
        ET.SubElement(descriptor, builder.Q("name")).text = "ArenaGuard"
        screen = ET.SubElement(descriptor, builder.Q("initialWindow"))
        ET.SubElement(screen, builder.Q("content")).text = "wormix-mobile.swf"
        ET.ElementTree(descriptor).write(self.project / "application-ios.xml",
                                         encoding="utf-8", xml_declaration=True)

    def test_preparation_copies_assets_only_to_staging(self):
        work = self.project / ".arena-ios-aot"
        desc, stage = builder.prepare(self.project, work, self.app / "wormix-mobile.swf",
                                      "com.test.arena", None)
        self.assertTrue((stage / "sprites" / "ios" / "spriteSheet_base_0.png").exists())
        self.assertFalse((self.app / "sprites" / "ios").exists())
        tree = ET.parse(desc)
        self.assertEqual(tree.getroot().find(builder.Q("id")).text, "com.test.arena")
        self.assertEqual(tree.getroot().find(builder.Q("supportedLanguages")).text, "en ru")
        self.assertEqual((stage / "wormix-mobile.swf").read_bytes(),
                         (self.app / "wormix-mobile.swf").read_bytes())

    def test_default_supports_ipad_and_iphone(self):
        work = self.project / ".arena-ios-aot"
        descriptor, _ = builder.prepare(
            self.project, work, self.app / "wormix-mobile.swf",
            "com.test.arena", None)
        root = ET.parse(descriptor).getroot()
        info = root.find(builder.Q("iPhone")).find(builder.Q("InfoAdditions"))
        wrapped = ('<plist version="1.0"><dict>' + info.text + '</dict></plist>')
        self.assertEqual(plistlib.loads(wrapped.encode())["UIDeviceFamily"],
                         ["1", "2"])

    def test_iphone_only_flag_and_existing_info_additions(self):
        source = self.project / "application-ios.xml"
        tree = ET.parse(source)
        iphone = ET.SubElement(tree.getroot(), builder.Q("iPhone"))
        additions = ET.SubElement(iphone, builder.Q("InfoAdditions"))
        additions.text = '<key>UIRequiresFullScreen</key><true/>'
        tree.write(source, encoding="utf-8", xml_declaration=True)
        descriptor, _ = builder.prepare(
            self.project, self.project / ".arena-ios-aot",
            self.app / "wormix-mobile.swf", "com.test.arena", None, True)
        root = ET.parse(descriptor).getroot()
        text = root.find(builder.Q("iPhone")).find(builder.Q("InfoAdditions")).text
        decoded = plistlib.loads(
            ('<plist version="1.0"><dict>' + text + '</dict></plist>').encode())
        self.assertEqual(decoded["UIDeviceFamily"], ["1"])
        self.assertTrue(decoded["UIRequiresFullScreen"])

    def test_alternate_swf_used_only_in_stage(self):
        custom = self.project / "custom.swf"
        custom.write_bytes(b"FWS" + b"\1" * 20)
        _, stage = builder.prepare(self.project, self.project / ".arena-ios-aot", custom,
                                   "com.test.arena", None)
        self.assertEqual((stage / "wormix-mobile.swf").read_bytes(), custom.read_bytes())
        self.assertNotEqual((self.app / "wormix-mobile.swf").read_bytes(), custom.read_bytes())

    def test_invalid_bundle_identifier_is_rejected(self):
        with self.assertRaises(SystemExit):
            builder.prepare(self.project, self.project / ".arena-ios-aot",
                            self.app / "wormix-mobile.swf", "not a bundle id", None)

    def test_inspects_ipa_without_executing(self):
        ipa = self.base / "test.ipa"
        info = plistlib.dumps({"CFBundleIdentifier": "com.test.arena",
                               "CFBundleExecutable": "ArenaGuardAOT"})
        with ZipFile(ipa, "w") as archive:
            archive.writestr("Payload/ArenaGuard.app/Info.plist", info)
            archive.writestr("Payload/ArenaGuard.app/ArenaGuardAOT",
                             bytes.fromhex("cffaedfe") + b"\0" * 40)
        builder.inspect_ipa(ipa)


if __name__ == "__main__":
    unittest.main()
