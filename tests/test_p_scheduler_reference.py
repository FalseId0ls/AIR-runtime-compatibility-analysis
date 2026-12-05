import unittest
from p_scheduler_reference import Manager, Squad, Team, Unit, SchedulerFault, predict_next_opponent


class SchedulerReferenceTests(unittest.TestCase):
    def squad(self, number, ids, *, local=False, inactive=False, index=0):
        return Squad(number, [Unit(i) for i in ids], unit_index=index,
                     inactive=inactive, player_type="local" if local else "enemy")

    def test_squad_increments_before_returning_and_wraps(self):
        s = self.squad(1, [1, 2, 3])
        self.assertEqual([s.next_unit().unit_id for _ in range(3)], [2, 3, 1])

    def test_hp_zero_without_disposal_is_still_eligible(self):
        s = self.squad(1, [1])
        s.units[0].hp = 0
        self.assertIs(s.next_unit(), s.units[0])

    def test_disposed_cleanup_does_not_adjust_unit_index(self):
        s = self.squad(1, [1, 2, 3], index=1)
        s.units[0].disposed = True
        m = Manager([Team([s])], team_index=0)
        m.prepare_next_turn()
        self.assertEqual(s.unit_index, 1)
        self.assertEqual([u.unit_id for u in s.units], [2, 3])
        self.assertEqual(s.next_unit().unit_id, 2)

    def test_same_team_continues_when_later_numbered_squad_exists(self):
        a, b, other = self.squad(1, [1]), self.squad(2, [2]), self.squad(1, [3])
        m = Manager([Team([a, b]), Team([other])], team_index=0)
        m.teams[0].last_squad_number = 1
        self.assertIs(m.next_unit(), b.units[0])

    def test_round_robin_flag_advances_team(self):
        a, b, other = self.squad(1, [1]), self.squad(2, [2]), self.squad(1, [3])
        m = Manager([Team([a, b]), Team([other])], team_index=0,
                    same_team_until_exhausted=True)
        m.teams[0].last_squad_number = 1
        self.assertIs(m.next_unit(), other.units[0])

    def test_team_scans_array_order_for_first_number_greater_than_last(self):
        a, b, c = self.squad(8, [8]), self.squad(3, [3]), self.squad(5, [5])
        self.assertIs(Team([a, b, c], last_squad_number=3).next_squad(), a)

    def test_team_wraps_to_first_eligible_squad(self):
        a, b = self.squad(8, [8]), self.squad(3, [3])
        self.assertIs(Team([a, b], last_squad_number=99).next_squad(), a)

    def test_inactive_squad_reactivated_and_inherits_player_type(self):
        source = self.squad(1, [1])
        dormant = self.squad(2, [2], inactive=True, local=True)
        source.owner_profile = "enemy-profile"
        Team([source, dormant]).prepare_next_turn(False)
        self.assertFalse(dormant.inactive)
        self.assertEqual(dormant.player_type, "enemy")
        self.assertEqual(dormant.controller_profile, "enemy-profile")

    def test_inactive_squad_emptied_when_cleanup_flag_true(self):
        active, dormant = self.squad(1, [1]), self.squad(2, [2], inactive=True)
        Team([active, dormant]).prepare_next_turn(True)
        self.assertEqual(dormant.units, [])
        self.assertTrue(dormant.inactive)

    def test_team_is_active_preserves_cross_squad_quirk(self):
        dead_active = self.squad(1, [])
        alive_inactive = self.squad(2, [2], inactive=True)
        team = Team([dead_active, alive_inactive])
        self.assertTrue(team.is_active())
        with self.assertRaises(SchedulerFault):
            team.next_squad()

    def test_hypothetical_faint_changes_prediction_without_mutating_live_state(self):
        local, enemy = self.squad(1, [1], local=True), self.squad(1, [2, 3])
        manager = Manager([Team([local]), Team([enemy])], team_index=0)
        before = (manager.team_index, enemy.unit_index, tuple(enemy.units))
        predicted = predict_next_opponent(manager)
        fainted = enemy.units[1]
        self.assertEqual(predicted.unit_id, fainted.unit_id)
        after = predict_next_opponent(manager, {fainted})
        self.assertEqual(after.unit_id, enemy.units[0].unit_id)
        self.assertEqual((manager.team_index, enemy.unit_index, tuple(enemy.units)), before)


if __name__ == "__main__":
    unittest.main()
