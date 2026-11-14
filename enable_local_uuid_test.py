#!/usr/bin/env python3
"""Verify ArenaGuard's built-in FlashVars user ID override with YOUR current local ID.

Usage (inside ArenaGuard_AIR_recovery folder):
    python3 enable_local_uuid_test.py arena-menu-errors.log

Reads the user ID from your own AIR log (never asks for or accepts an arbitrary
account UUID). Changes only FlashVars.defaultFlashVars, preserving the original
authentication and server code. Uses an exact known SWF build to avoid corrupting
unrelated versions. Does not send any data over the network itself.
"""
import hashlib
import re
import struct
import sys
from pathlib import Path
import zlib

VALID_SOURCES = {
    '5619e8c4b3b33f699db7dff7351e08193596fdb299539341d9d07cacf98f56d4': 'room-fix',
    'ccc760aee7d559b405cf74824ae9d6a857cbe7c539d36a558405f3c460d9dadc': 'iOS-test',
}
CINIT_HEX = ('d0305edab0012cdfe7012c012c95242c82552cd4672cad94022c90a60160e60366d59302'
             '2cd1fa0160e60366c18c022cd6a70160e60366b892022cb9e00160e60366b284022cd931'
             '60e60366e4fd012cf73760e60366e1f5012ca51360e6036686222ce1aa012c01550b68dab00147')
METHOD_ID = 1441


def u30(value):
    out = bytearray()
    while True:
        part = value & 0x7f
        value >>= 7
        out.append(part | (0x80 if value else 0))
        if not value:
            return bytes(out)


def read_u30(data, position):
    value = 0
    for i in range(5):
        b = data[position]
        position += 1
        value |= (b & 0x7f) << (i * 7)
        if not (b & 0x80):
            return value, position
    raise ValueError('Invalid U30')


def string_pool_info(abc):
    p = 4  # minor and major versions
    for field in ('int', 'uint', 'double'):
        count, p = read_u30(abc, p)
        for _ in range(1, count):
            if field == 'double':
                p += 8
            else:
                _, p = read_u30(abc, p)
    count_position = p
    count, p = read_u30(abc, p)
    count_end = p
    strings = ['']
    for _ in range(1, count):
        length, p = read_u30(abc, p)
        strings.append(abc[p:p+length].decode('utf8'))
        p += length
    return strings, count_position, count_end, p


def patch_abc(abc, user_id):
    strings, count_position, count_end, end_of_strings = string_pool_info(abc)
    ids = {k: strings.index(k, 1) for k in ('useFakeHardwareAddress', 'userId', 'true', '')}
    code = bytes.fromhex(CINIT_HEX)
    assert abc.count(code) == 1, 'FlashVars initializer not unique'
    old_pair = b'\x2c' + u30(ids['useFakeHardwareAddress']) + b'\x2c' + u30(ids[''])
    new_pair = b'\x2c' + u30(ids['useFakeHardwareAddress']) + b'\x2c' + u30(ids['true'])
    assert code.count(old_pair) == 1, 'Override switch not found'
    code2 = code.replace(old_pair, new_pair, 1)
    assert code2.count(b'\x55\x0b') == 1, 'Expected 11 FlashVars pairs'
    # Append the local user ID as a twelfth key/value pair before newobject.
    # It is added as a new entry at the end of the ABC string constant pool.
    newidx = len(strings)
    append_pair = b'\x2c' + u30(ids['userId']) + b'\x2c' + u30(newidx)
    code2 = code2.replace(b'\x55\x0b', append_pair + b'\x55\x0c', 1)
    old_body = u30(METHOD_ID) + u30(23) + u30(1) + u30(3) + u30(4) + u30(len(code)) + code + b'\0\0'
    new_body = u30(METHOD_ID) + u30(25) + u30(1) + u30(3) + u30(4) + u30(len(code2)) + code2 + b'\0\0'
    assert abc.count(old_body) == 1, 'FlashVars method body mismatch'
    uid = user_id.encode('ascii')
    abc = (abc[:count_position] + u30(len(strings) + 1) + abc[count_end:end_of_strings] +
           u30(len(uid)) + uid + abc[end_of_strings:])
    abc = abc.replace(old_body, new_body, 1)
    return abc


def patch_swf(src, user_id):
    assert src[:3] == b'CWS', 'Expected compressed SWF'
    raw = b'FWS' + src[3:8] + zlib.decompress(src[8:])
    assert len(raw) == struct.unpack_from('<I', raw, 4)[0], 'SWF size mismatch'
    pos = 8 + (5 + 4 * (raw[8] >> 3) + 7) // 8 + 4
    out = bytearray(raw[:pos])
    patched = 0
    while pos < len(raw):
        header = struct.unpack_from('<H', raw, pos)[0]
        pos += 2
        tag, length = header >> 6, header & 63
        if length == 63:
            length = struct.unpack_from('<I', raw, pos)[0]
            pos += 4
        data = raw[pos:pos+length]
        pos += length
        if tag == 82:
            name_end = data.index(b'\0', 4)
            abc = data[name_end + 1:]
            if bytes.fromhex(CINIT_HEX) in abc:
                data = data[:name_end + 1] + patch_abc(abc, user_id)
                patched += 1
        if len(data) < 63:
            out += struct.pack('<H', tag << 6 | len(data))
        else:
            out += struct.pack('<HI', tag << 6 | 63, len(data))
        out += data
    assert patched == 1, f'Expected to patch once; patched {patched} times'
    struct.pack_into('<I', out, 4, len(out))
    final = b'CWS' + out[3:8] + zlib.compress(out[8:], 9)
    assert 8 + len(zlib.decompress(final[8:])) == len(out)
    return final


def main():
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python3 enable_local_uuid_test.py arena-menu-errors.log')
    log = Path(sys.argv[1]).read_text(errors='replace')
    ids = re.findall(r'userId \((?:Android|iOS)\) >>\s*([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})\b', log)
    if not ids:
        raise SystemExit('No local ArenaGuard userId found in this log; use an earlier unmodified startup log')
    user_id = ids[-1].upper()
    app = Path('app/wormix-mobile.swf')
    src = app.read_bytes()
    digest = hashlib.sha256(src).hexdigest()
    if digest not in VALID_SOURCES:
        raise SystemExit(f'Unrecognized source SWF ({digest}); expected room-fix or iOS-test build')
    patched = patch_swf(src, user_id)
    destination = Path('arena-mobile-own-id-test.swf')
    destination.write_bytes(patched)
    print('Source:', VALID_SOURCES[digest])
    print('Using existing locally logged account ID ending:', user_id[-4:])
    print('Saved:', destination.resolve())
    print('SHA-256:', hashlib.sha256(patched).hexdigest())
    print('Replace app/wormix-mobile.swf only after making a backup')

if __name__ == '__main__':
    main()
