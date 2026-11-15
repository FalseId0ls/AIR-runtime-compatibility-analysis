#!/usr/bin/env python3
"""Package a previously patched SWF as FWS+CWS and verify the output ZIP.

Requires Python 3 standard library only; this script does not modify bytecode.
"""
import argparse
import hashlib
import json
import struct
import zlib
import zipfile
from pathlib import Path

NAMES = ("BUILD_VERIFICATION.json", "arena-mobile-patched-cws.swf",
         "arena-mobile-patched.swf")
ZIP_NAME = "arena-mobile-ci-build.zip"

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def unpack(raw):
    if len(raw) < 8 or raw[:3] not in (b"CWS", b"FWS"):
        raise ValueError("Unsupported or invalid SWF signature")
    payload = zlib.decompress(raw[8:]) if raw[:3] == b"CWS" else raw[8:]
    declared = struct.unpack_from("<I", raw, 4)[0]
    if len(payload) + 8 != declared:
        raise ValueError("SWF declared size mismatch")
    return raw[:3].decode(), raw[3], payload

def package(src, outdir):
    original = src.read_bytes()
    kind, version, payload = unpack(original)
    header = bytes([version]) + struct.pack("<I", len(payload) + 8)
    fws = b"FWS" + header + payload
    cws = original if kind == "CWS" else b"CWS" + header + zlib.compress(payload, 9)
    assert unpack(fws)[2] == unpack(cws)[2] == payload
    outdir.mkdir(parents=True, exist_ok=True)
    entries = {NAMES[1]: cws, NAMES[2]: fws}
    verification = {
        "status": "pass",
        "source": {"name": src.name, "sha256": sha256(original), "bytes": len(original)},
        "swf_version": version,
        "uncompressed_size": len(payload) + 8,
        "payload_sha256": sha256(payload),
        "outputs": {name: {"sha256": sha256(value), "bytes": len(value)}
                    for name, value in entries.items()},
        "checks": {
            "signatures_valid": True,
            "declared_lengths_match": True,
            "bytecode_identical_between_outputs": True
        },
        "macos_runtime_test": "not_run",
        "server_login_test": "not_run",
        "note": "May contain embedded account credentials; keep CI artifacts private."
    }
    entries[NAMES[0]] = (json.dumps(verification, indent=2) + "\n").encode()
    for name, value in entries.items():
        (outdir / name).write_bytes(value)
    with zipfile.ZipFile(outdir / ZIP_NAME, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in NAMES:
            archive.writestr(name, entries[name])
    with zipfile.ZipFile(outdir / ZIP_NAME) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(NAMES)
        for name in NAMES[1:]:
            assert sha256(archive.read(name)) == verification["outputs"][name]["sha256"]
    print("PASS", outdir / ZIP_NAME)

def self_test():
    header = bytes([51]) + struct.pack("<I", 8 + 16)
    fake_fws = b"FWS" + header + bytes(range(16))
    path = Path("/tmp/arena-ci-selftest.swf")
    path.write_bytes(fake_fws)
    package(path, Path("/tmp/arena-ci-selftest-output"))
    assert unpack(fake_fws)[2] == unpack(
        (Path("/tmp/arena-ci-selftest-output") / NAMES[1]).read_bytes())[2]
    print("PASS packaging self-test")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", nargs="?", type=Path)
    parser.add_argument("--outdir", type=Path, default=Path("dist"))
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.input is None:
        parser.error("Provide a SWF input or --self-test")
    else:
        package(args.input, args.outdir)
