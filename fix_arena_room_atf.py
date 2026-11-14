#!/usr/bin/env python3
"""Use the original ATF room textures in ArenaGuard's mobile emulator.
Input: arena-mobile-assets-debug.swf (from build_arena_assets_debug.py)
Output: arena-mobile-room-fix.swf
"""
from pathlib import Path
import hashlib, struct, zlib

src = Path('arena-mobile-assets-debug.swf').read_bytes()
assert hashlib.sha256(src).hexdigest() == '7382315ea89f678d0aee0418efea648eb559bffc142598ef08dd0bd3cfe93eb4', 'Unexpected debug SWF version'
raw = b'FWS' + src[3:8] + zlib.decompress(src[8:])
pos = 8 + (5 + 4 * (raw[8] >> 3) + 7) // 8 + 4
out = bytearray(raw[:pos])

# AVM2 method body for MobileEmulatorAssetsConfigs.getAssetType.
# Original converts ATF to PNG; replacement simply returns the requested type.
old_code = bytes.fromhex('d030d140f0b802291006000028c029b097a960b50666d9361407000060b50666e61d48d148')
new_code = bytes.fromhex('d030d148')  # getlocal0; pushscope; getlocal1; returnvalue
old = bytes.fromhex('d6500302060725') + old_code + b'\x00\x00'
new = bytes.fromhex('d6500202060704') + new_code + b'\x00\x00'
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
    if tag == 82 and old in data:
        assert data.count(old) == 1, 'Patch target not unique'
        data = data.replace(old, new, 1)
        patched += 1
    if len(data) >= 63:
        out += struct.pack('<HI', tag << 6 | 63, len(data))
    else:
        out += struct.pack('<H', tag << 6 | len(data))
    out += data
assert patched == 1, 'Could not find emulator asset-type conversion'
struct.pack_into('<I', out, 4, len(out))
result = b'CWS' + out[3:8] + zlib.compress(out[8:], 9)
assert hashlib.sha256(result).hexdigest() == '5619e8c4b3b33f699db7dff7351e08193596fdb299539341d9d07cacf98f56d4', 'Result checksum mismatch'
Path('arena-mobile-room-fix.swf').write_bytes(result)
print('Created arena-mobile-room-fix.swf; checksum verified')
