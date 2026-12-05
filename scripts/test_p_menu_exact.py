"""Static validation for the P v3 exact-scheduler overlay builders."""
from pathlib import Path
import sys

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import arena_patch_all_fixed as patcher
from arena_patch_all_fixed import build_predictor_abc

engine = patcher._import_engine(patcher._OPPONENT_SOURCE, "p_menu_v3_static_test")

p_v3_bytes, p_details = patcher._build_opponent_turn_order_abc(
    engine, use_predictor=True
)
predictor_bytes, predictor_details = build_predictor_abc(engine)

p_abc = engine.ABC(p_v3_bytes)
predictor_abc = engine.ABC(predictor_bytes)

assert p_abc.mname(p_abc.instances[0]["name"]) == "wormixmod::OpponentTurnOrder"
assert predictor_abc.mname(predictor_abc.instances[0]["name"]) == (
    "wormixmod::OpponentTurnOrderPredictor"
)
assert len(p_abc.methods) == 8 and len(p_abc.bodies) == 8
assert len(predictor_abc.methods) == 12 and len(predictor_abc.bodies) == 12
assert p_details["version"] == "P-v3-exact-scheduler"
assert predictor_details["runtime_tested"] is False

# The two legacy generators must remain available for fingerprinted upgrades.
p_v2_bytes, _ = patcher._build_opponent_turn_order_abc(engine)
p_v1_bytes, _ = patcher._build_opponent_turn_order_abc(
    engine, legacy_cached_text=True
)
assert p_v1_bytes != p_v2_bytes
assert p_v3_bytes != p_v2_bytes
assert p_v3_bytes != p_v1_bytes

print("P v3 and predictor DoABC static validation passed.")


# Exercise the complete incremental SWF insertion/verification path against a
# tiny synthetic SWF containing the expected KeyboardControlSystem + O/Q anchor.
def build_synthetic_game_abc(engine):
    b = engine.Builder()
    ns, class_name = engine.KEY_CLASS.split("::", 1)
    q = {
        "Object": b.q("", "Object"),
        "void": b.q("", "void"),
        "Boolean": b.q("", "Boolean"),
        "class": b.q(ns, class_name),
        "keyDownHandler": b.q("", "keyDownHandler"),
        "keyUpHandler": b.q("", "keyUpHandler"),
        "onKeyDown": b.q("", "onKeyDown"),
        "onKeyUp": b.q("", "onKeyUp"),
        "OpponentArsenal": b.q("wormixmod", "OpponentArsenal"),
    }
    down_hook = (
        b"\x60" + engine.vu(q["OpponentArsenal"]) +
        b"\xd1\x46" + engine.vu(q["onKeyDown"]) +
        b"\x01\x12\x01\x00\x00\x47"
    )
    up_hook = (
        b"\x60" + engine.vu(q["OpponentArsenal"]) +
        b"\xd1\x46" + engine.vu(q["onKeyUp"]) +
        b"\x01\x12\x01\x00\x00\x47"
    )
    iinit = b"\xd0\x30\xd0\x49\x00\x47"
    cinit = b"\xd0\x30\x47"
    scriptinit = (
        b"\xd0\x30\x5d" + engine.vu(q["class"]) +
        b"\x60" + engine.vu(q["Object"]) + b"\x30" +
        b"\x60" + engine.vu(q["Object"]) + b"\x58\x00\x1d\x68" +
        engine.vu(q["class"]) + b"\x47"
    )
    methods = [
        (0, q["void"], []),
        (0, q["void"], []),
        (0, q["void"], []),
        (1, q["Boolean"], [q["Object"]]),
        (1, q["Boolean"], [q["Object"]]),
    ]
    bodies = [
        (iinit, 2, 1, 4, 5),
        (cinit, 1, 1, 3, 4),
        (scriptinit, 3, 1, 1, 3),
        (down_hook + b"\x26\x48", 4, 2, 3, 4),
        (up_hook + b"\x26\x48", 4, 2, 3, 4),
    ]
    out = bytearray(b.constants())
    out += engine.vu(len(methods))
    for argc, ret, args in methods:
        out += engine.vu(argc) + engine.vu(ret)
        for arg in args:
            out += engine.vu(arg)
        out += engine.vu(0) + b"\x00"
    out += engine.vu(0)  # metadata
    out += (
        engine.vu(1) + engine.vu(q["class"]) + engine.vu(q["Object"]) +
        b"\x00" + engine.vu(0) + engine.vu(0) + engine.vu(2)
    )
    out += engine.vu(q["keyDownHandler"]) + b"\x01" + engine.vu(0) + engine.vu(3)
    out += engine.vu(q["keyUpHandler"]) + b"\x01" + engine.vu(0) + engine.vu(4)
    out += engine.vu(1) + engine.vu(0)  # class_info: cinit, no traits
    out += (
        engine.vu(1) + engine.vu(2) + engine.vu(1) +
        engine.vu(q["class"]) + b"\x04" + engine.vu(1) + engine.vu(0)
    )
    out += engine.vu(len(bodies))
    for i, (code, stack, locals_, init_scope, max_scope) in enumerate(bodies):
        out += (
            engine.vu(i) + engine.vu(stack) + engine.vu(locals_) +
            engine.vu(init_scope) + engine.vu(max_scope) +
            engine.vu(len(code)) + code + engine.vu(0) + engine.vu(0)
        )
    return bytes(out)


game_abc = build_synthetic_game_abc(engine)
game_tag = engine.swf_tag(82, b"\x00\x00\x00\x00GameABC\x00" + game_abc)
oq_abc, _ = patcher._build_dual_arsenal_abc(engine)
oq_tag = engine.swf_tag(
    82, b"\x00\x00\x00\x00" + engine.MOD_TAG_NAME + oq_abc
)
swf_body = b"\x08\x00\x00\x0c\x01\x00" + game_tag + oq_tag + b"\x00\x00"
synthetic_swf = b"FWS\x0a" + (len(swf_body) + 8).to_bytes(4, "little") + swf_body
patched_swf, patch_report = patcher.patch_opponent_turn_order_p(
    synthetic_swf, compression="keep", engine=engine
)
assert patch_report["upgrade"] == "new-v3"
assert patch_report["new_predictor_DoABC"] is True
assert patch_report["runtime_tested"] is False
raw, _ = engine.unpack_swf(patched_swf)
p_count = predictor_count = 0
for kind, start, data_start, end in engine.swf_tag_records(raw):
    if kind != 82:
        continue
    prefix, body = engine.doabc_parts(raw[data_start:end])
    if prefix.endswith(b"OpponentTurnOrderMod\x00"):
        p_count += 1
    elif prefix.endswith(b"OpponentTurnOrderPredictorMod\x00"):
        predictor_count += 1
assert p_count == 1 and predictor_count == 1

print("P v3 DoABC construction and synthetic SWF patch integration passed.")

# Verify repeat application does not stack a second P overlay.
again, again_report = patcher.patch_opponent_turn_order_p(patched_swf, engine=engine)
assert again == patched_swf
assert again_report["upgrade"] == "already-v3"
assert callable(patcher.patch_cloaked_guardian)
print("Unified patcher exports P and Guardian and P reapplication is byte-identical.")
