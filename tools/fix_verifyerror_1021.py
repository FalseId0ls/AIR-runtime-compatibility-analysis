#!/usr/bin/env python3
"""Correct the AVM2 backwards-branch verifier failure in the existing v2 SWF.

Applies a precisely validated delta to the CWS already committed in this branch.
The input and output hashes protect against patching the wrong SWF. Rebuild is
bit-for-bit identical to the locally verified v3 SWF.
"""
import argparse
import hashlib
import struct
import zlib
from pathlib import Path

SOURCE_SHA256 = "f7101531124a24063e003e6885143a6d4a105edde3c0aaffee5b76ad93ea48ec"
OUTPUT_SHA256 = "6ef1032d58f98112b4bbe615c66bdbd52e0d7055a8856463c8a3b1e1bd072130"
BYTE_EDITS = (
    (51642, 0x22, 0x23),       # AVM2 enclosing tag length
    (3154742, 0x37, 0x38),     # serializer method body size
    (3154764, 0x0F, 0x10),     # forward branch displacement
    (3154788, 0xE8, 0xE7),     # backward branch displacement
)
LABEL_OFFSET = 3154767       # insert AVM2 label opcode 0x09

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def fix(source: Path, output: Path):
    swf = source.read_bytes()
    if sha256(swf) != SOURCE_SHA256:
        raise ValueError(f"Unexpected input SWF SHA-256: {sha256(swf)}")
    if swf[:3] != b"CWS":
        raise ValueError("Expected compressed CWS input")
    version = swf[3]
    declared = struct.unpack_from("<I", swf, 4)[0]
    body = bytearray(zlib.decompress(swf[8:]))
    if declared != len(body) + 8:
        raise ValueError("SWF declared-size mismatch")
    for pos, expected, replacement in BYTE_EDITS:
        if body[pos] != expected:
            raise ValueError(f"Unexpected opcode at offset {pos}")
        body[pos] = replacement
    body[LABEL_OFFSET:LABEL_OFFSET] = b"\x09"
    result = b"CWS" + bytes([version]) + struct.pack("<I", len(body) + 8) + zlib.compress(body, 9)
    if sha256(result) != OUTPUT_SHA256:
        raise ValueError(f"Unexpected output SWF SHA-256: {sha256(result)}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(result)
    print(f"PASS: rebuilt v3 SWF at {output} ({sha256(result)})")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    fix(args.source, args.output)
