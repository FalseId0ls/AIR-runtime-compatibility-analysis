#!/usr/bin/env python3
"""Recreate ArenaGuard atlas diagnostic SWF from your original ArenaGuard APK.
Usage: python3 build_arena_debug.py /path/to/ArenaGuard.apk
"""
import base64
import hashlib
from pathlib import Path
import struct
import sys
import zipfile
import zlib

EXPECTED_ORIGINAL_SHA256 = "01fd858d6157b7287809ab0bd2f1e09b38d199cb72e9a07384a9be3934d5c678"
EXPECTED_PATCHED_SHA256 = "de05974c8b737007ef9cfc3e615da5a85c78cb70a18c9465ee3c4b9b25661113"
PATCH_OFFSET = 2168986
DELETE_BYTES = 18
INSERT_BYTES = base64.b64decode("AwIAAR/QMF2TBdFPkwUBYJwa0WaVBWCxCIcqXZMFK0+TBQE=")

def main(apk_path):
    with zipfile.ZipFile(apk_path) as apk:
        original = apk.read("assets/wormix-mobile.swf")
    assert hashlib.sha256(original).hexdigest() == EXPECTED_ORIGINAL_SHA256, "Unexpected APK/SWF version: refusing patch"
    assert original[:3] == b"CWS", "Expected zlib-compressed SWF"
    swf_body = bytearray(zlib.decompress(original[8:]))

    rect_length = (5 + 4 * (swf_body[0] >> 3) + 7) // 8
    position = rect_length + 4
    tag_index = 0
    while position < len(swf_body):
        header = struct.unpack_from("<H", swf_body, position)[0]
        position += 2
        tag_type, tag_length = header >> 6, header & 63
        extended_length_position = None
        if tag_length == 63:
            extended_length_position = position
            tag_length = struct.unpack_from("<I", swf_body, position)[0]
            position += 4
        if tag_index == 11:
            assert tag_type == 82 and extended_length_position is not None, "Expected DoABC tag not found"
            absolute_position = position + PATCH_OFFSET
            swf_body[absolute_position:absolute_position + DELETE_BYTES] = INSERT_BYTES
            struct.pack_into("<I", swf_body, extended_length_position, tag_length + len(INSERT_BYTES) - DELETE_BYTES)
            break
        position += tag_length
        tag_index += 1
    else:
        raise RuntimeError("Could not find DoABC tag")

    out = original[:4] + struct.pack("<I", len(swf_body) + 8) + zlib.compress(swf_body, 9)
    assert hashlib.sha256(out).hexdigest() == EXPECTED_PATCHED_SHA256, "Patched SWF verification failed"
    target = Path("arena-mobile-atlas-debug.swf")
    target.write_bytes(out)
    print(f"Created {target.resolve()} ({len(out)} bytes); SHA-256 verified")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 build_arena_debug.py /path/to/ArenaGuard.apk")
    main(sys.argv[1])
