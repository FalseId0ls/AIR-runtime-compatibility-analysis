"""Static validation for the P v3 exact-scheduler overlay builders."""
from pathlib import Path
import sys

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import arena_patch_all_fixed as patcher
from p_menu_exact import build_predictor_abc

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
