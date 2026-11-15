#!/usr/bin/env python3
"""Change ONLY AppConfig.mainServer from the Android route to the iOS route.

This is a fixed, SHA256-guarded change from the previously verified v3 SWF.
No ActionScript method bodies, login credentials, or other platform settings
are changed. Recompression produces the locally validated v4 artifact.
"""
import argparse
import hashlib
import struct
import zlib
from pathlib import Path

EXPECTED_INPUT_SHA256 = "6ef1032d58f98112b4bbe615c66bdbd52e0d7055a8856463c8a3b1e1bd072130"
EXPECTED_OUTPUT_SHA256 = "46856d473193e71c4bcfda939a9dc1f3498fb4e6022c2dc6713149555af25709"
OLD_POOL_ENTRY = b"\x15wormix_android_2.80.1"
NEW_POOL_ENTRY = b"\x11wormix_ios_2.80.1"
# Byte 51642 in decompressed SWF is the DoABC tag's 32-bit length.
TAG_LENGTH_OFFSET = 51642
EXPECTED_LENGTH_LOW_BYTE = 0x23
NEW_LENGTH_LOW_BYTE = 0x1f

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def patch(src: Path, dst: Path):
    original = src.read_bytes()
    if sha256(original) != EXPECTED_INPUT_SHA256:
        raise ValueError("The input SWF does not match the verified v3 binary")
    if original[:3] != b"CWS":
        raise ValueError("Expected compressed CWS source")
    raw = bytearray(zlib.decompress(original[8:]))
    if len(raw) + 8 != struct.unpack_from("<I", original, 4)[0]:
        raise ValueError("Inconsistent source SWF declared length")
    if raw[TAG_LENGTH_OFFSET] != EXPECTED_LENGTH_LOW_BYTE:
        raise ValueError("Unexpected DoABC tag length")
    raw[TAG_LENGTH_OFFSET] = NEW_LENGTH_LOW_BYTE
    if raw.count(OLD_POOL_ENTRY) != 1:
        raise ValueError("Cannot uniquely identify Android path in ABC string pool")
    raw = bytes(raw).replace(OLD_POOL_ENTRY, NEW_POOL_ENTRY)
    header = b"CWS" + original[3:4] + struct.pack("<I", len(raw) + 8)
    result = header + zlib.compress(raw, 9)
    if sha256(result) != EXPECTED_OUTPUT_SHA256:
        raise ValueError(f"Patched SWF hash mismatch: {sha256(result)}")
    dst.parent.mkdir(exist_ok=True, parents=True)
    dst.write_bytes(result)
    print("PASS: iOS WebSocket endpoint and exact expected v4 SHA256", sha256(result))

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    if args.source.resolve() == args.output.resolve():
        p.error("Output must not overwrite source")
    patch(args.source, args.output)
