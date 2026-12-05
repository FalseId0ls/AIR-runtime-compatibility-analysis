# arena-runtime-toolkit

## Cloaked Guardian opponent visibility

An incremental SWF patch keeps enemy-owned HideableGuardingBot guardians from entering the hide/fade state while preserving the original behavior for locally-owned guardians.

See [the patch documentation](docs/cloaked-guardian-opponent-visibility.md) and [the patch script](scripts/patch_cloaked_guardian.py).

Run from the repository root:

```bash
python3 scripts/patch_cloaked_guardian.py input.swf output.swf --report guardian-visibility-report.json
```

The patch performs static bytecode and SWF-preservation checks. AIR runtime testing is still required.
