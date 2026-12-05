#!/usr/bin/env python3
"""Keep enemy HideableGuardingBot guardians visible without changing allied behavior.

This is an incremental, repeat-safe SWF patch. It reuses the ABC parser bundled
with arena_patch_all_fixed.py and edits only HideableGuardingBot.onSOT.

The stock onSOT handler starts the invisibility timer when the active squad is
the guardian's owner. The guard added here first compares the local player's
team with the guardian owner's team. Enemy-owned guardians return before the
stock hide/timer logic; locally-owned guardians run the original method
byte-for-byte after the guard.

No network messages, weapon stats, turn ownership, or other classes are edited.
AIR runtime behavior still needs an in-game test.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

try:
    import arena_patch_all_fixed as toolkit
except ImportError:
    from scripts import arena_patch_all_fixed as toolkit

ENGINE = toolkit._import_engine(toolkit._V5_SOURCE, "cloaked_guardian_patch_engine")

HIDEABLE = ("ru.pragmatix.wormix.weapons.ammo", "HideableGuardingBot")
INVISIBLE = ("ru.pragmatix.wormix.weapons.ammo", "InvisibleGuardingBot")


def _unpack_swf(data: bytes) -> tuple[bytes, bytes]:
    signature = data[:3]
    if signature == b"CWS":
        raw = b"FWS" + data[3:8] + zlib.decompress(data[8:])
    elif signature == b"FWS":
        raw = data
    else:
        raise ValueError("Only CWS and FWS SWFs are supported")
    if len(raw) < 8 or len(raw) != struct.unpack_from("<I", raw, 4)[0]:
        raise ValueError("Malformed SWF length")
    return raw, signature


def _make_tag(kind: int, payload: bytes) -> bytes:
    if len(payload) < 63:
        return struct.pack("<H", (kind << 6) | len(payload)) + payload
    return struct.pack("<HI", (kind << 6) | 63, len(payload)) + payload


def _qname(pool, namespace: str, name: str) -> int:
    return pool.mnidx(namespace, name)


def patch_swf(source: bytes, compression: str = "keep") -> tuple[bytes, dict]:
    """Patch enemy HideableGuardingBot visibility, preserving all other code."""
    raw, signature = _unpack_swf(source)
    entries = list(ENGINE.tag_entries(raw))
    candidates = []

    for tag_index, (start, data_start, end, kind) in enumerate(entries):
        if kind != 82:
            continue
        tag = raw[data_start:end]
        abc_start = tag.find(b"\x00", 4)
        if abc_start < 0:
            continue
        abc_start += 1
        prefix = tag[:abc_start]
        try:
            abc = ENGINE.ABC(tag[abc_start:])
        except Exception:
            continue
        if HIDEABLE in abc.instances and INVISIBLE in abc.instances:
            candidates.append((tag_index, start, data_start, end, prefix, abc))

    if len(candidates) != 1:
        raise ValueError(
            "Expected exactly one game DoABC containing HideableGuardingBot "
            f"and InvisibleGuardingBot; found {len(candidates)}"
        )

    tag_index, tag_start, data_start, tag_end, doabc_prefix, abc = candidates[0]
    pool = abc.pool
    q = {
        "singletons": _qname(pool, "ru.pragmatix.wormix.controller", "Singletons"),
        "services": _qname(pool, "", "_-t"),
        "game_master": _qname(pool, "", "gameMaster"),
        "get_player_team": _qname(
            pool, "ru.pragmatix.wormix.game:IGameMaster", "getPlayerTeam"
        ),
        "get_team_id": _qname(pool, "", "getTeamId"),
        "owner": _qname(pool, "", "owner"),
        "squad": _qname(pool, "ru.pragmatix.wormix.objects:IUnit", "squad"),
        "active_squad": _qname(
            pool, "ru.pragmatix.wormix.game:IGameMaster", "activeSquad"
        ),
    }

    body = abc.body(HIDEABLE, "onSOT")
    code = body["code"]

    guard = ENGINE.Asm()
    guard.op("getlocal0")
    guard.op("pushscope")
    guard.op("getlex", q["singletons"])
    guard.op("getproperty", q["services"])
    guard.op("getproperty", q["game_master"])
    guard.op("callproperty", q["get_player_team"], 0)
    guard.op("callproperty", q["get_team_id"], 0)
    guard.op("getlex", q["owner"])
    guard.op("getproperty", q["squad"])
    guard.op("callproperty", q["get_team_id"], 0)
    guard.b.append(0xAB)  # equals
    guard.op("iffalse", "enemy")

    branch_opcode_pos = len(guard.b) - 4
    branch_prefix = bytes(guard.b[: branch_opcode_pos + 1])

    # Idempotency: recognize our exact guard and verify its branch target.
    if code.startswith(branch_prefix):
        delta = int.from_bytes(
            code[branch_opcode_pos + 1 : branch_opcode_pos + 4],
            "little",
            signed=True,
        )
        branch_target = branch_opcode_pos + 4 + delta
        if branch_target == len(code) - 1 and code[-1] == 0x47:
            return source, {
                "status": "already-patched",
                "target_class": "HideableGuardingBot",
                "target_method": "onSOT",
                "runtime_tested": False,
            }
        raise ValueError(
            "A partial or unknown Cloaked Guardian guard is present; "
            "refusing to stack another patch"
        )

    # The original method starts by comparing the active squad with the
    # owner's squad. Fingerprint that exact semantic prefix before editing.
    original_prefix = (
        b"\xD0\x30"
        + bytes([0x60]) + ENGINE.u30(q["singletons"])
        + bytes([0x66]) + ENGINE.u30(q["services"])
        + bytes([0x66]) + ENGINE.u30(q["game_master"])
        + bytes([0x66]) + ENGINE.u30(q["active_squad"])
        + bytes([0x46]) + ENGINE.u30(q["get_team_id"]) + b"\x00"
        + bytes([0x60]) + ENGINE.u30(q["owner"])
        + bytes([0x66]) + ENGINE.u30(q["squad"])
        + bytes([0x46]) + ENGINE.u30(q["get_team_id"]) + b"\x00\xAB"
    )
    if not code.startswith(original_prefix) or not code.endswith(b"\x47"):
        raise ValueError(
            "HideableGuardingBot.onSOT does not match a recognized stock "
            "layout; refusing to patch"
        )

    # Exception-table offsets would need relocation. Fail closed if a future
    # build adds any.
    reader = ENGINE.Reader(abc.b, body["start"])
    for _ in range(5):
        reader.u30()
    reader.sl(reader.u30())
    if reader.u30() != 0:
        raise ValueError("onSOT has exception handlers; refusing unsafe patch")

    # Enemy owner: return before hidden/timer logic. Local owner: continue
    # through the original onSOT body unchanged.
    guard.b.extend(code[2:])
    guard.label("enemy")
    guard.op("returnvoid")
    new_code = guard.bytes()

    abc.setbody(
        HIDEABLE,
        "onSOT",
        new_code,
        body["locals"],
        body["maxstack"],
    )
    new_abc = abc.output()

    # Reparse and prove that exactly one method body changed.
    verified = ENGINE.ABC(new_abc)
    verified_body = verified.body(HIDEABLE, "onSOT")
    if verified_body["code"] != new_code:
        raise AssertionError("Patched onSOT did not survive ABC serialization")
    if len(verified.bodies) != len(abc.bodies):
        raise AssertionError("AVM2 method-body count changed")
    for method_id, old_body in abc.bodies.items():
        expected = new_code if method_id == body["method"] else old_body["code"]
        if verified.bodies[method_id]["code"] != expected:
            raise AssertionError(f"Unexpected method changed: {method_id}")

    new_payload = doabc_prefix + new_abc
    new_tag = _make_tag(82, new_payload)
    rewritten = bytearray(raw)
    rewritten[tag_start:tag_end] = new_tag
    rewritten[4:8] = struct.pack("<I", len(rewritten))

    # Prove tag count is stable and every tag except the target DoABC is
    # byte-identical.
    after_entries = list(ENGINE.tag_entries(bytes(rewritten)))
    if len(after_entries) != len(entries):
        raise AssertionError("SWF tag count changed")
    for index, (before, after) in enumerate(zip(entries, after_entries)):
        before_start, _, before_end, before_kind = before
        after_start, _, after_end, after_kind = after
        if index == tag_index:
            if before_kind != 82 or after_kind != 82:
                raise AssertionError("Target DoABC tag changed type")
        elif (
            before_kind != after_kind
            or raw[before_start:before_end] != rewritten[after_start:after_end]
        ):
            raise AssertionError(f"Unrelated SWF tag {index} changed")

    output_format = signature.decode("ascii").lower() if compression == "keep" else compression
    if output_format == "cws":
        result = b"CWS" + rewritten[3:8] + zlib.compress(rewritten[8:], 9)
    elif output_format == "fws":
        result = bytes(rewritten)
    else:
        raise ValueError("Unsupported compression: " + output_format)

    roundtrip, _ = _unpack_swf(result)
    if roundtrip != bytes(rewritten):
        raise AssertionError("SWF compression round-trip failed")

    return result, {
        "status": "static-pass",
        "target_class": "HideableGuardingBot",
        "target_method": "onSOT",
        "modified_method_count": 1,
        "modified_method_id": body["method"],
        "enemy_guardian": "skips hide/timer logic; original clip alpha is left unchanged",
        "local_guardian": "original onSOT logic executes unchanged",
        "network_or_gameplay_state_modified": False,
        "all_other_method_bodies_preserved": True,
        "all_other_swf_tags_preserved": True,
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "output_sha256": hashlib.sha256(result).hexdigest(),
        "source_bytes": len(source),
        "output_bytes": len(result),
        "runtime_tested": False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Source CWS/FWS SWF")
    parser.add_argument("output", type=Path, help="New patched SWF (source is never overwritten)")
    parser.add_argument("--compression", choices=("keep", "cws", "fws"), default="keep")
    parser.add_argument("--report", type=Path, help="Optional JSON patch report")
    args = parser.parse_args(argv)

    if args.input.resolve() == args.output.resolve():
        parser.error("Input and output must be different files")
    try:
        result, report = patch_swf(args.input.read_bytes(), args.compression)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(result)
        if args.report:
            args.report.write_text(
                json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        print("PASS: wrote", args.output, f"({len(result)} bytes)")
        print("SHA-256:", report["output_sha256"])
        print("AIR runtime behavior has not been tested.")
        return 0
    except (ValueError, LookupError, IndexError, AssertionError, KeyError, TypeError, OSError) as exc:
        print("ERROR:", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
