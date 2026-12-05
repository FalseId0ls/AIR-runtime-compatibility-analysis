# P menu: exact next-opponent prediction

## SWF control flow recovered from the v31 compatibility input

1. \`GameMaster.nextTurn()\` ends and finalizes the current turn.
2. \`GameMaster.finalizeTurn()\` calls disposed-unit cleanup through \`SquadManager._-84()\`.
3. \`GameMaster.onStartTurnReceived()\` calls \`SquadManager._-21i()\` before the next actor is selected.
4. \`GameMaster._-Yu()\` calls \`GameMaster._-C1b()\` after the start-turn transition.
5. \`GameMaster._-C1b()\` asks \`SquadManager._-m1v()\` for the next unit and assigns it as \`activeUnit\`.

The selector chain:

- \`SquadManager._-m1v()\` calls \`_-d1F()\` to choose a team, then \`Team._-q1V()\` to choose a squad, then \`Squad._-kK()\` to choose a unit.
- \`SquadManager._-d1F()\` keeps the current team when \`_-jy\` is false and that team has a later-numbered eligible squad; otherwise it scans forward through active teams and wraps.
- \`Team._-q1V()\` scans the squad array and selects the first eligible squad whose \`number\` is greater than \`_-FA\`; if none qualifies, it wraps to the first eligible squad. It updates \`_-Ec\` and \`_-FA\`.
- Static \`Team._-m5(squad)\` is \`!squad.eliminated && !squad._-VV()\`.
- \`Squad._-kK()\` returns null for an eliminated squad; otherwise it increments \`_-FP\` first, wraps at the end of \`units\`, and returns the indexed unit.

## Quirks that must be preserved

- \`Team.isActive()\` checks whether *some* squad is non-inactive and *some* squad is non-eliminated. They can be different squads. This can report an active team even when it has no eligible squad; \`Team._-q1V()\` can then fail. P must not replace this with a conventional \`any(squad.eligible())\` test.
- Eligibility uses \`eliminated\` and \`inactive\`, not HP. \`eliminated\` is based on \`units.length == 0\`; an HP-zero unit that has not been disposed can still be returned by \`_-kK()\`.
- Disposed-unit cleanup filters the \`units\` array but does not reset \`_-FP\`.
- \`SquadManager._-21i()\` is selection-relevant. If a team is inactive or manager flag \`_-k1e\` is true, inactive non-eliminated squads are emptied. Otherwise, inactive non-eliminated squads are reactivated and inherit player type/controller profile from the last non-inactive squad.

## P implementation contract

P should call the game's own \`SquadManager._-m1v()\` on a reversible snapshot of the selection-relevant state. The preview supplies filtered unit arrays and next-turn squad activation state, snapshots manager/team/squad indices, invokes the native selector, then restores every changed field. It must never set a live unit's \`disposed\` property: that setter can trigger the disposal-hacked path.

The golden arrow should be positioned from the selected unit's Starling clip bounds in battle-screen coordinates. The same unit is highlighted in P. Clicking a roster entry toggles that unit in a preview-only fainted set and recalculates the native selector result. No HP, disposed flags, active unit, turn counter, or multiplayer packet is changed.

A live AIR/gameplay comparison is still required before claiming runtime-perfect behavior. Static bytecode equivalence is not a substitute for testing real battle transitions.
