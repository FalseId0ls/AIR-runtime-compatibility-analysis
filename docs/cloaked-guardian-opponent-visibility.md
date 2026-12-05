# Enemy Cloaked Guardian visibility patch

## Intended behavior

The game implements the hideable Guardian through these ActionScript classes:

- `ru.pragmatix.wormix.weapons.ammo.InvisibleGuardingBot`
- `ru.pragmatix.wormix.weapons.ammo.HideableGuardingBot`

The base constructor records whether the Guardian belongs to the local player's team. The subclass's `onSOT` handler starts the hide/fade timer when the active squad is the Guardian's owner. The timer is what reduces the Guardian clip's alpha.

The incremental patch adds a local-team-versus-owner-team check at the start of `HideableGuardingBot.onSOT`:

- If the Guardian belongs to an opponent, the handler returns before setting its hidden state or starting the hide timer. Its existing clip alpha is left alone.
- If the Guardian belongs to the local player, execution continues into the original `onSOT` bytecode unchanged.

This is deliberately narrower than forcing `clip.alpha = 1`: it prevents the cloak timer from obscuring an enemy Guardian without overriding unrelated alpha effects.

## Apply

From the repository root:

```bash
python3 scripts/patch_cloaked_guardian.py input.swf output.swf --report guardian-visibility-report.json
```

The input and output paths must differ. CWS/FWS compression is preserved by default; use `--compression cws` or `--compression fws` to choose explicitly.

The patch is incremental and repeat-safe. It refuses unknown method layouts, methods with exception handlers, or partial/unknown prior patches rather than guessing.

## Scope and validation

Only `HideableGuardingBot.onSOT` is modified. The script reparses the resulting ABC, checks that every other method body is unchanged, checks that every other SWF tag is byte-identical, and validates the compression round trip.

The patch does not modify multiplayer packets, team ownership, weapon stats, turn selection, or the P/O overlay code.

Static binary validation is not an AIR runtime test. Verify both cases in-game before relying on the patch:
1. An opponent-owned Cloaked Guardian remains visible through the owner's turn.
2. A locally-owned Cloaked Guardian retains its normal fade/hide behavior.
