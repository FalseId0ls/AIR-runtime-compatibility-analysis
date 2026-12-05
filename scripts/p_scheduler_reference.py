"""Reference model of the Wormix SWF turn scheduler.

The production P overlay should invoke the game's own SquadManager._-m1v()
method on a reversible snapshot. This model documents and tests the scheduler.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Optional

TEAM_UNDEFINED = 42


class SchedulerFault(RuntimeError):
    pass


@dataclass(eq=False)
class Unit:
    unit_id: int
    hp: int = 100
    disposed: bool = False
    squad: Optional["Squad"] = None


@dataclass(eq=False)
class Squad:
    number: int
    units: list[Unit] = field(default_factory=list)
    unit_index: int = 0
    inactive: bool = False
    player_type: str = "enemy"
    owner_profile: Any = None
    controller_profile: Any = None

    def __post_init__(self):
        for unit in self.units:
            unit.squad = self

    @property
    def eliminated(self) -> bool:
        return len(self.units) == 0

    def eligible(self) -> bool:
        return not self.eliminated and not self.inactive

    def is_local(self) -> bool:
        return self.player_type == "local"

    def next_unit(self) -> Optional[Unit]:
        if self.eliminated:
            return None
        if self.unit_index < len(self.units) - 1:
            self.unit_index += 1
        else:
            self.unit_index = 0
        return self.units[self.unit_index]


@dataclass(eq=False)
class Team:
    squads: list[Squad] = field(default_factory=list)
    last_squad_index: int = 0
    last_squad_number: int = 0

    def is_active(self) -> bool:
        # Preserve the game's two independent tests; the squads need not match.
        any_non_inactive = False
        any_non_eliminated = False
        for squad in self.squads:
            if not squad.inactive:
                any_non_inactive = True
            if not squad.eliminated:
                any_non_eliminated = True
            if any_non_inactive and any_non_eliminated:
                return True
        return False

    def has_later_eligible_squad(self) -> bool:
        if self.last_squad_index == TEAM_UNDEFINED:
            return False
        return any(s.eligible() and s.number > self.last_squad_number for s in self.squads)

    def next_squad(self) -> Squad:
        first = None
        selected = None
        for index, squad in enumerate(self.squads):
            if squad.eligible():
                if squad.number > self.last_squad_number:
                    selected = index
                    break
                if first is None:
                    first = index
        if selected is None:
            selected = first
        if selected is None:
            # The SWF dereferences squads[-1] here; do not invent a fallback.
            raise SchedulerFault("Team._-q1V found no eligible squad")
        self.last_squad_index = selected
        self.last_squad_number = self.squads[selected].number
        return self.squads[selected]

    def prepare_next_turn(self, manager_cleanup_flag: bool) -> None:
        if not self.is_active() or manager_cleanup_flag:
            for squad in self.squads:
                if squad.inactive and not squad.eliminated:
                    squad.units = []
            return
        source = None
        for squad in self.squads:
            if not squad.inactive:
                source = squad  # SWF keeps the LAST non-inactive squad
        if source is not None:
            for squad in self.squads:
                if not squad.eliminated and squad.inactive:
                    squad.player_type = source.player_type
                    squad.controller_profile = source.owner_profile
                    squad.inactive = False


@dataclass(eq=False)
class Manager:
    teams: list[Team]
    team_index: Optional[int] = None
    same_team_until_exhausted: bool = False  # manager._-jy
    cleanup_inactive_squads: bool = False  # manager._-k1e

    def next_team_index(self) -> int:
        if (
            not self.same_team_until_exhausted
            and self.team_index is not None
            and 0 <= self.team_index < len(self.teams)
            and self.teams[self.team_index].has_later_eligible_squad()
        ):
            return self.team_index
        start = self.team_index + 1 if self.team_index is not None else len(self.teams) + 1
        for index in range(start, len(self.teams)):
            if self.teams[index].is_active():
                return index
        for index, team in enumerate(self.teams):
            if team.is_active():
                return index
        return 0

    def next_unit(self) -> Optional[Unit]:
        if not self.teams:
            raise SchedulerFault("SquadManager._-m1v has no teams")
        index = self.next_team_index()
        self.team_index = index
        return self.teams[index].next_squad().next_unit()

    def prepare_next_turn(self, hypothetical_faints=frozenset()) -> None:
        # _-84 -> removeDisposed: filter disposed units; do not reset _-FP.
        for team in self.teams:
            for squad in team.squads:
                squad.units = [u for u in squad.units
                               if not u.disposed and u not in hypothetical_faints]
                for unit in squad.units:
                    unit.squad = squad
        # onStartTurnReceived -> _-21i.
        for team in self.teams:
            team.prepare_next_turn(self.cleanup_inactive_squads)


def predict_next_opponent(manager: Manager, hypothetical_faints=frozenset(),
                          max_scan: int = 256) -> Optional[Unit]:
    """Reference prediction without mutating the caller's state."""
    import copy
    memo = {}
    snapshot = copy.deepcopy(manager, memo)
    cloned_faints = {memo[id(unit)] for unit in hypothetical_faints if id(unit) in memo}
    snapshot.prepare_next_turn(cloned_faints)
    for _ in range(max_scan):
        unit = snapshot.next_unit()
        if unit is None:
            return None
        if unit.squad is not None and not unit.squad.is_local():
            return unit
    return None
