# P v3: exact game turn selection, hypothetical fainting, and next-unit arrow

## What changed

P no longer predicts the next opponent by incrementing through a remembered roster. It now calls the game's own turn-selection routine and temporarily presents that routine with the roster that would remain after end-of-turn cleanup.

The overlay remains read-only with respect to the live match: it does not send packets, change the active unit, or commit simulated deaths.

## Reverse-engineered selection path

The relevant client-side selection path is:

1. GameMaster._-C1b handles the next-turn transition and asks the team manager for the next active unit.
2. TeamManager._-m1v() is the actual unit-selection entry point.
3. TeamManager._-d1F() chooses the team, using the current team cursor and the _-jy skip flag.
4. Team._-q1V() chooses the eligible squad within that team.
5. Squad._-kK() advances the squad's unit cursor and returns the next unit.

P v3 calls TeamManager._-m1v() directly. It therefore uses the same team, squad, and unit selection code as the game, including its ordering quirks and implementation bugs. It does not substitute a conventional round-robin algorithm.

One observed edge case is in Team.isActive(): it tracks whether any squad is non-inactive separately from whether any squad is non-eliminated. Those two conditions can be satisfied by different squads, so a team can be reported active even when no single squad is selectable. The later squad selector checks individual squads. P v3 preserves this behavior by invoking the original methods; it does not replace the result with a cleaner interpretation.

## Matching end-of-turn cleanup

Before calling the scheduler, P v3 constructs temporary unit vectors for every squad:

- Squad.getUnits(false) supplies the units that survive the game's disposed-unit filtering.
- Units selected by the user as hypothetical faints are removed from those temporary vectors as well.
- The original squad unit vectors are saved.

It also snapshots the selection cursors:

- TeamManager._-iV.value
- each team's _-Ec and _-FA
- each squad's _-FP

P v3 temporarily installs the filtered vectors, invokes the original manager selection routine repeatedly, and skips returned local-player units until it finds the next non-local actor. It then restores all original vectors and cursors before returning the prediction.

This is the selection-relevant part of end-of-turn finalization. The overlay does not run animations, network transitions, AI actions, or other unrelated turn-start side effects.

## Tap-to-simulate faint

The menu maintains a separate list of hypothetical fainted unit references.

- Tap a displayed opponent row: that unit is removed from the temporary prediction roster.
- Tap the same row again: the unit is restored.
- Multiple rows can be marked at once.
- Marked rows display x and [SIM OUT].
- The next predicted opponent is marked > ... < NEXT.

The simulation never sets the live unit's disposed flag or changes its HP.

## Golden arrow

While P is open, a gold downward arrow is drawn above the predicted next opponent in SortingLayer.POINTERS_LAYER. The arrow is removed when P closes, when there is no predicted opponent, or when the battle screen changes.

## Handling game edge cases

The original scheduler can encounter inconsistent team/squad states. P v3 checks for known unsafe cases before simulation and catches scheduler exceptions. If the original selection routine cannot safely produce a result, the panel displays ENGINE EDGE and suppresses the arrow rather than presenting a guessed opponent.

This guard protects the overlay; it does not rewrite or repair the game's scheduler.

## Files

- scripts/p_menu_exact.py — predictor helper, touch handling, hypothetical-faint state, and gold arrow.
- scripts/arena_patch_all_fixed.py — P v3 DoABC integration and fingerprinted upgrades from the known P v1/v2 implementations.
- scripts/test_p_menu_exact.py — static DoABC construction and parser test.
- .github/workflows/p-menu-static-validation.yml — CI static validation.

## Verification status

The builder and generated DoABC structures are statically validated in CI. runtime_tested remains false until the patched SWF is exercised in the actual game. In particular, test turn transitions involving multiple teams, multiple squads per team, disposed units, eliminated/inactive squads, and the game's unusual skip/continuation cases.
