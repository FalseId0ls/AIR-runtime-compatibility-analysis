# arena-runtime-toolkit

The unified, standalone Python 3 patcher is [scripts/arena_patch_all_fixed.py](scripts/arena_patch_all_fixed.py). It needs only the Python standard library and an input SWF; no companion patcher scripts are required.

## Build from a supported original

```bash
python3 scripts/arena_patch_all_fixed.py original.swf combined.swf --report patch-report.json
```

This applies the wardrobe guards, smooth girder, fixed-step A/D, instant fire (0), O/Q arsenal, P v3 prediction, O/Q transition guard, and opponent-only Cloaked Guardian visibility.

## Upgrade an already combined O/Q-patched build

```bash
python3 scripts/arena_patch_all_fixed.py --upgrade-existing old-combined.swf combined.swf --report patch-report.json
```

This applies the repeat-safe wardrobe, Q, P, transition and Guardian upgrade stages without rebuilding the original control patches. Unknown bytecode layouts are rejected. Individual incremental flags remain available; use --help for the list. Optional captured login material is private and is never required for these incremental upgrades.

See [P v3 technical notes](docs/P_MENU_V3_EXACT_SCHEDULER.md). Static bytecode validation is not an AIR runtime or multiplayer test.
