#!/usr/bin/env python3
"""Create a diagnostic SWF using your original ArenaGuard.apk (does not alter gameplay).
Usage: python3 build_arena_assets_debug.py ArenaGuard.apk
"""
import base64
import hashlib
from pathlib import Path
import struct
import sys
import zipfile
import zlib

ORIGINAL_SHA256 = "01fd858d6157b7287809ab0bd2f1e09b38d199cb72e9a07384a9be3934d5c678"
PATCHED_SHA256 = "7382315ea89f678d0aee0418efea648eb559bffc142598ef08dd0bd3cfe93eb4"

# Replaced AVM2 method bodies (offsets within original DoABC section).
# The original bytes are verified before each replacement.
PATCHES = [
    (2168973, 2168996, "796a02d94c456d6566aad7a04471a8517f64e1da18e283472139c7d82fd44238", "qQsDAgABH9AwXZMF0U+TBQFgnBrRZpUFYLEIhypdkwUrT5MFAUgAAA=="),
    (2169363, 2169447, "98a6950ba0e04d44794452a7a12c90ac5323097eb352d13e7355c79b6f178dca", "twsEAwABWNAwXZMFLJ6jAdHST5MFA12+BSyfvwLRoCylGqBPvgUB0WCcGrQqEgsAACnSYJwa0WaVBauWEhYAAF2+BSytogJPvgUBYJwa0WaVBU/2TABgnBrR0mGVBUcAAA=="),
    (2170910, 2171039, "38fdcd9fd0cebdd2e4c05e2cc2fa183b466eaf43088303963cecfff7b57a9401", "xwsHBAABhAHQMF2TBSzBSdHST5MFA9IgFAoAAF2jVtFGo1YBhdbTIKsSDwAAYMUqRtUCAIDZE9cQCQAA00bVAgCA2RPXXb4FLNK5AtKgLKUaoE++BQFgtQJk0UEBLOXpAasSEQAAYLenAmTRLLcQZpUFQQGAA9VgkC8sKdIsuBzRLLol01UDTycB0kgAAA=="),
    (2171999, 2172466, "0bc727392eb85abf7a089bc97667e5ffafa80174715d64db7f858e89ae0fbce5", "yAsDAwAC4gLQMF2TBSyHhgFPkwUBVyrWMF2TGtFhkxpernJAyQthrnJemZ4BQMoLYZmeAV7kbUDNC2HkbV7EqgFAzgthxKoBXomEAUDQC2GJhAFe7zBA0Qth7zBes5ABQNILYbOQAWCTGiCrEgoAAF17LPKFAkp7AQNgkC9mCiQAqxIKAABgkxpkJAFBASlHYDlmjgFe71MrYe9TYO9TIKsqEQkAAClg71Nm7AYgqxIKAABdRyzjtAJKRwEDJ9IrbQVgD2BKUwEkAEIBgMWSAdIrbQZgkC9GywIAgBHSK20HYJAvZgpz0ittCFYAgBHSK20JJADSK20KJADSK20EEBcAAAlg5XhgzRokAGGVBWDNGpFdzRorYc0aYM0aYNtZFd///yQA0ittBBATAAAJYK5yZEEAKWDNGpFdzRorYc0aYM0aYKhWFeP//2CQLyQAYQpgm0V1kV2bRSthm0VdHSykF2DvME8dAkcAEZMaAAEXAOqBAwYCBQwGv68DBgMFugIGzRoABAQAhTAABQYA5DMABsWSAQD02AEABxEA21kACAQA5XgACREAuG8ACgQArnIACwAAmZ4BAAwAAORtAA0AAMSqAQAOAACJhAEADwAA7zAAEAAAs5ABABEAAA=="),
    (2173710, 2173899, "a870c96f5c62f7ce7fe7ec48922cbebb62b339f0720bb632d3283be54a1d5a17", "1AsECAACgQHQMF2TBSyptAHR0k+TBQNXKmMHMF24ItFhuCJdsRzSYbEcXc8802HPPF3kM2IEYeQzXZMaYgVhkxpd3xxiBmHfHF7RZkDVC2HRZl7ajwFA3Ath2o8BXu8wQN0LYe8wJ2IHK20HXR0spBdg7zBPHQJdw1ZgsRxg2o8BYNFmT8NWA0cACrgiAAECALEcAAIDAM88AAPZEwDkMwAExZIBAJMaAAUXAN8cAAYXAIUwAAcGANFmAAgAANqPAQAJAADvMAAKAAA="),

]

def main(filename):
    with zipfile.ZipFile(filename) as archive:
        swf = archive.read("assets/wormix-mobile.swf")
    if hashlib.sha256(swf).hexdigest() != ORIGINAL_SHA256:
        raise SystemExit("This patch requires the specific ArenaGuard 2.80.26 APK used for testing")
    if swf[:3] != b"CWS":
        raise SystemExit("Not a zlib-compressed SWF")
    raw = b"FWS" + swf[3:8] + zlib.decompress(swf[8:])
    pos = 8 + (5 + 4 * (raw[8] >> 3) + 7) // 8 + 4
    while pos < len(raw):
        tag_start = pos
        tag_header = struct.unpack_from("<H", raw, pos)[0]
        pos += 2
        tag_code = tag_header >> 6
        tag_length = tag_header & 63
        if tag_length == 63:
            tag_length = struct.unpack_from("<I", raw, pos)[0]
            pos += 4
        data = raw[pos:pos + tag_length]
        tag_end = pos + tag_length
        if tag_code == 82:  # DoABC
            name_end = data.index(b"\0", 4)
            prefix, abc = data[:name_end + 1], data[name_end + 1:]
            for start, end, expected_hash, replacement_b64 in sorted(PATCHES, reverse=True):
                if hashlib.sha256(abc[start:end]).hexdigest() != expected_hash:
                    raise SystemExit(f"Unexpected code at offset {start}; refusing to patch")
                abc = abc[:start] + base64.b64decode(replacement_b64) + abc[end:]
            patched_data = prefix + abc
            new_tag = struct.pack("<HI", (82 << 6) | 63, len(patched_data)) + patched_data
            raw = raw[:tag_start] + new_tag + raw[tag_end:]
            break
        pos = tag_end
    else:
        raise SystemExit("DoABC tag not found")
    raw = raw[:4] + struct.pack("<I", len(raw)) + raw[8:]
    output = b"CWS" + raw[3:8] + zlib.compress(raw[8:], 9)
    if hashlib.sha256(output).hexdigest() != PATCHED_SHA256:
        raise SystemExit("Output checksum mismatch; refusing to write")
    path = Path("arena-mobile-assets-debug.swf")
    path.write_bytes(output)
    print(f"Created {path.resolve()} ({len(output):,} bytes, checksum verified)")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 build_arena_assets_debug.py ArenaGuard.apk")
    main(sys.argv[1])
