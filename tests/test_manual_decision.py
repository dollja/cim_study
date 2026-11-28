import unittest

from manual_decision import decide
from tests.test_pilot import fixture


class ManualDecisionTests(unittest.TestCase):
    def setUp(self):
        self.view, *_ = fixture()
        self.role = {"type": "role", "player": "F", "phase": "after"}
        self.anchor = {"type": "anchor", "route_step": "next"}

    def claim(self, speaker, values, stance="asserted", polarity="allows", basis="grounded"):
        turn = next(t for t in self.view["dialogue_prefix"] if t["speaker"] == speaker)
        return {"speaker": speaker, "stance": stance, "polarity": polarity, "basis": basis,
                "values": values, "citations": [{"source_id": turn["utterance_id"], "quote": turn["text"]}]}

    def test_assertion_denial_and_non_overlapping_role_sets(self):
        yes = self.claim("G", ["Werewolf"])
        no = self.claim("F", ["Werewolf"], polarity="denies")
        self.assertEqual(decide(self.view, self.role, [yes, no])["status"], "POTENTIAL_MISMATCH")
        alternatives = self.claim("F", ["Seer", "Robber"])
        self.assertEqual(decide(self.view, self.role, [yes, alternatives])["status"], "POTENTIAL_MISMATCH")
        overlapping = self.claim("F", ["Werewolf", "Robber"])
        result = decide(self.view, self.role, [yes, overlapping])
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertEqual(result["findings"][0]["relation"], "certainty_difference")

    def test_conditional_and_superseded_claims_do_not_raise_live_warnings(self):
        yes = self.claim("G", ["Werewolf"])
        conditional = self.claim("F", ["Seer"], stance="conditional")
        self.assertEqual(decide(self.view, self.role, [yes, conditional])["findings"], [])
        historical = self.claim("F", ["Seer"], stance="superseded")
        result = decide(self.view, self.role, [yes, historical])
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertEqual(result["findings"][0]["level"], "HISTORICAL_DISAGREEMENT")

    def test_unverified_map_and_proposed_anchor_are_risk_only(self):
        a = self.claim("G", ["U"], basis="unverified_map")
        b = self.claim("F", ["L"], stance="question", basis="unverified_map")
        result = decide(self.view, self.anchor, [a, b])
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertEqual(result["findings"][0]["level"], "CONTEXTUAL_RISK")
        grounded = [self.claim("G", ["U"]), self.claim("F", ["L"])]
        self.assertEqual(decide(self.view, self.anchor, grounded)["status"], "POTENTIAL_MISMATCH")
        with self.assertRaisesRegex(ValueError, "correspondence"):
            decide(self.view, self.anchor, [self.claim("G", ["invented"]), grounded[1]])

    def test_exact_quote_must_belong_to_claim_speaker(self):
        claim = self.claim("G", ["Werewolf"])
        claim["speaker"] = "F"
        with self.assertRaisesRegex(ValueError, "owned"):
            decide(self.view, self.role, [claim])

    def test_acknowledgment_preserves_shared_anchor_and_surfaces_extra_candidate(self):
        giver = self.claim("G", ["U", "L"])
        follower = {**self.claim("F", ["L"], stance="acknowledged"), "reply_to": "t1"}
        result = decide(self.view, self.anchor, [giver, follower])
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertEqual(result["findings"][0]["relation"], "overlapping_anchor_alternatives")
        self.assertEqual(result["findings"][0]["shared_candidates"], ["L"])
        giver["values"] = ["L"]
        self.assertEqual(decide(self.view, self.anchor, [giver, follower])["findings"], [])
        with self.assertRaisesRegex(ValueError, "adjacent acknowledgment"):
            decide(self.view, self.anchor, [giver, dict(follower, reply_to="t2")])
