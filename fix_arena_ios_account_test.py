#!/usr/bin/env python3
"""Experimental iOS platform/account selection for ArenaGuard macOS AIR port.

Input: arena-mobile-room-fix.swf produced by fix_arena_room_atf.py.
Output: arena-mobile-ios-test.swf.

Patches only config.AppConfig.platformName: 'android' -> 'ios'.
Consequently AccountInitController selects IosAccountController instead of
AndroidAccountController and MobileLogin should use iOS servercode 14.
This DOES NOT provide iOS device services or Apple ID authentication on macOS.
"""
import hashlib
from pathlib import Path
import struct
import zlib

SOURCE = Path('arena-mobile-room-fix.swf')
DEST = Path('arena-mobile-ios-test.swf')
EXPECTED_INPUT_SHA256 = '5619e8c4b3b33f699db7dff7351e08193596fdb299539341d9d07cacf98f56d4'
EXPECTED_OUTPUT_SHA256 = 'ccc760aee7d559b405cf74824ae9d6a857cbe7c539d36a558405f3c460d9dadc'
OLD_METHOD = bytes.fromhex('d0305d022cccce0146020148')
NEW_METHOD = bytes.fromhex('d0305d022cd3a70246020148')
# AVM2: getlocal0; pushscope; findpropstrict String;
# pushstring <constant-pool-index>; callproperty String(1); returnvalue.
# The new string pool index resolves to 'ios', not 'android'.

def main():
    swf = SOURCE.read_bytes()
    if hashlib.sha256(swf).hexdigest() != EXPECTED_INPUT_SHA256:
        raise SystemExit('Unexpected SWF; first generate the room-fix SWF from your original APK')
    if swf[:3] != b'CWS':
        raise SystemExit('Expected zlib-compressed SWF')

    raw = bytearray(b'FWS' + swf[3:8] + zlib.decompress(swf[8:]))
    rect_length = (5 + (raw[8] >> 3) * 4 + 7) // 8
    pos = 8 + rect_length + 4
    patched = 0
    while pos < len(raw):
        tag_header = struct.unpack_from('<H', raw, pos)[0]
        pos += 2
        tag_id, tag_length = tag_header >> 6, tag_header & 63
        if tag_length == 63:
            tag_length = struct.unpack_from('<I', raw, pos)[0]
            pos += 4
        end = pos + tag_length
        if tag_id == 82:
            abc_start = raw.index(0, pos + 4, end) + 1
            abc = bytes(raw[abc_start:end])
            count = abc.count(OLD_METHOD)
            if count:
                if count != 1:
                    raise SystemExit('Nonunique platformName method; refusing to patch')
                raw[abc_start:end] = abc.replace(OLD_METHOD, NEW_METHOD, 1)
                patched += 1
        pos = end
    if patched != 1:
        raise SystemExit(f'Expected exactly one AppConfig.platformName method, found {patched}')

    assert len(raw) == struct.unpack_from('<I', raw, 4)[0]
    out = b'CWS' + raw[3:8] + zlib.compress(raw[8:], 9)
    assert 8 + len(zlib.decompress(out[8:])) == len(raw)
    assert hashlib.sha256(out).hexdigest() == EXPECTED_OUTPUT_SHA256
    DEST.write_bytes(out)
    print(f'Created {DEST.resolve()}')
    print('SHA-256:', hashlib.sha256(out).hexdigest())
    print('Experimental iOS account selection patch; AIR runtime/login not yet tested')

if __name__ == '__main__':
    main()
