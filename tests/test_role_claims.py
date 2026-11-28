import json
import tempfile
import unittest
from pathlib import Path

from pilot import (AwaitResponse, compare_role_claims, evaluate_hypothesis,
                   request, validate_discovery)
from tests.test_pilot import fixture


class RoleClaimTests(unittest.TestCase):
    def run_claims(self, second_role, second_affirmed, second_stance="asserted",
                   second_phase="after", second_player="Erin"):
        view = {
            "participants": [{"participant_id": p} for p in ("Clint", "Tyler", "Erin")],
            "dialogue_prefix": [
                {"utterance_id": "u1", "speaker": "Clint", "text": "Erin is a Werewolf."},
                {"utterance_id": "u2", "speaker": "Tyler", "text": "My response."},
            ],
            "context_sources": [{"source_id": "rules", "accessible_to_participants": ["Clint", "Tyler"],
                                 "adapter": {"kind": "game_rules", "roles": ["Werewolf", "Seer"]}}],
        }
        candidate = {"participant_pair": ["Clint", "Tyler"]}
        hypothesis = {"event_id": "e1", "subtask": "role_claim"}
        readings, records, checks = [], {}, {}
        claims = [
            ("Erin", "Werewolf", True, "asserted", "after"),
            (second_player, second_role, second_affirmed, second_stance, second_phase),
        ]
        for i, (player, role, affirmed, stance, phase) in enumerate(claims, 1):
            readings.append({"id": f"x{i}", "paraphrase": f"{player}: {role}",
                             "arguments": {"event_id": "e1", "player": player, "role": role,
                                           "phase": phase, "affirmed": affirmed, "stance": stance}})
        for i, person in enumerate(candidate["participant_pair"], 1):
            turn = view["dialogue_prefix"][i - 1]
            path = {"id": f"p{i}", "scope_id": "e1", "root_type": "SAYS", "links": [],
                    "root": {"source_id": turn["utterance_id"], "quote": turn["text"]}}
            judgments = {r["id"]: "supported" if r["id"] == f"x{i}" else "contradicted" for r in readings}
            records[person] = {"unresolved_scope": False, "updates": [], "records": [
                {"reading_id": rid, "judgment": judgment, "paths": [path] if judgment == "supported" else []}
                for rid, judgment in judgments.items()]}
            checks[person] = {"unresolved_scope": False, "update_checks": [],
                              "path_checks": [{"path_id": path["id"], "verdict": "supported"}],
                              "reading_reviews": [{"reading_id": rid, "judgment": judgment}
                                                   for rid, judgment in judgments.items()]}
        return evaluate_hypothesis(view, candidate, hypothesis, {"readings": readings, "incomplete": False},
                                   records, checks)["status"]

    def test_conflicting_roles_and_explicit_denials(self):
        self.assertEqual(self.run_claims("Seer", True), "POTENTIAL_MISMATCH")
        self.assertEqual(self.run_claims("Werewolf", False), "POTENTIAL_MISMATCH")
        self.assertEqual(self.run_claims("Werewolf", True), "ALIGNED")
        self.assertEqual(self.run_claims("Seer", False), "UNRESOLVED")

    def test_conditional_phase_and_subject_do_not_create_conflicts(self):
        self.assertEqual(self.run_claims("Seer", True, "conditional"), "UNRESOLVED")
        self.assertEqual(self.run_claims("Seer", True, second_phase="before"), "UNRESOLVED")
        self.assertEqual(self.run_claims("Seer", True, second_player="Clint"), "UNRESOLVED")
        left = {("RoleClaim", "e", "Erin", "after", "Werewolf", False)}
        right = {("RoleClaim", "e", "Erin", "after", "Seer", False)}
        self.assertEqual(compare_role_claims(left, right, False), "UNRESOLVED")

    def test_game_reading_request_uses_game_example(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            with self.assertRaises(AwaitResponse):
                request(run, "reading", "F3", {"hypothesis": {"subtask": "role_claim", "event_id": "focal"}})
            payload = json.loads((run / "reading.request.json").read_text())["messages"][1]["content"]
            args = json.loads(payload)["required_shape_example"]["readings"][0]["arguments"]
            self.assertEqual(set(args), {"event_id", "player", "role", "phase", "affirmed", "stance"})
            self.assertEqual(args["event_id"], "focal")

    def test_offsets_resolve_to_exact_quote(self):
        view, candidate, hypothesis, *_ = fixture()
        citation = {"source_id": "t1", "start": 0, "end": 3}
        hypothesis["scope_evidence"] = [dict(citation)]
        candidate.update(id="c1", focus_spans=[citation], hypotheses=[hypothesis])
        response = {"candidates": [candidate], "overflow": False}
        validate_discovery(response, view)
        self.assertEqual(citation["quote"], view["dialogue_prefix"][0]["text"][:3])
        candidate["focus_spans"] = [{"source_id": "t1", "start": -1, "end": 3}]
        with self.assertRaises(ValueError):
            validate_discovery(response, view)
