import unittest

from tests.test_pilot import fixture
from pilot import admissible_subtasks, evaluate_hypothesis, retain, task


class PilotRepairTests(unittest.TestCase):
    def test_old_and_new_swap_fields_require_an_actual_swap(self):
        view, *_ = fixture()
        view["context_sources"] = [{"accessible_to_participants": ["G"],
            "adapter": {"kind": "game_rules", "roles": ["Werewolf", "Robber"]}}]
        self.assertEqual(admissible_subtasks(view), {"holder", "role_claim", "target", "outside"})
        h = {"subtask": "holder", "event_id": "swap"}
        args = {"event_id": "swap", "mode": "swap", "role": "Werewolf", "phase": "after",
                "premise_branch": "p1", "initial_state": {"G": "Robber", "F": "Werewolf"},
                "order_resolved": True, "no_later_movement": True}
        moves = [{"operation": "swap", "a": "G", "b": "F"}]
        self.assertIsNone(task(view, "G", h, {"arguments": args}))
        for field in ("moves", "ordered_moves"):
            outcome = task(view, "G", h, {"arguments": dict(args, **{field: moves})})
            self.assertEqual(outcome[3], "G")
        self.assertIsNone(task(view, "G", h, {"arguments": dict(args, moves=moves,
                                                                order_resolved="false")}))
        self.assertIsNone(task(view, "G", h, {"arguments": dict(args, moves=moves,
                                                                ordered_moves=[])}))

    def test_only_complete_inventory_can_exclude_absent_alternative(self):
        view, candidate, h, readings, records, checks = fixture()
        self.assertEqual(admissible_subtasks(view), {"anchor", "route", "checkpoint", "outside"})
        follower = view["context_sources"][1]["adapter"]
        follower["entities"].pop(0)
        records["F"]["records"][0]["judgment"] = "undetermined"
        checks["F"]["reading_reviews"][0]["judgment"] = "undetermined"
        self.assertEqual(evaluate_hypothesis(view, candidate, h, readings, records, checks)["status"],
                         "UNRESOLVED")
        follower["inventory_complete"] = True
        outcome = evaluate_hypothesis(view, candidate, h, readings, records, checks)
        self.assertEqual(outcome["status"], "POTENTIAL_MISMATCH")
        self.assertIn("upper", outcome["participants"]["F"]["excluded"])

    def test_correction_of_invalid_root_blocks_without_crashing(self):
        view, _, h, readings, records, checks = fixture()
        records["F"]["records"][1]["paths"][0]["root"]["source_id"] = "missing"
        view["dialogue_prefix"].append({"utterance_id": "t3", "speaker": "F", "text": "I withdraw that."})
        records["F"]["updates"] = [{"id": "u1", "action": "WITHDRAWS", "target_path_id": "F_path",
                                   "scope_id": "next",
                                   "source": {"source_id": "t3", "quote": "I withdraw that."}}]
        checks["F"]["update_checks"] = [{"update_id": "u1", "verdict": "supported"}]
        self.assertTrue(retain(view, "F", h, readings["readings"], records["F"], checks["F"])["blocking_scope"])
