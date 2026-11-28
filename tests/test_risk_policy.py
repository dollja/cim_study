import unittest

from risk_policy import score_risk
from tests.test_pilot import fixture


class RiskPolicyTests(unittest.TestCase):
    def test_threshold_distinguishes_possible_from_direct(self):
        view, *_ = fixture()
        feature = {"signal": "ambiguous_binding", "question": "Which van?",
                   "reason": "More than one supported anchor.",
                   "alternatives": ["upper van", "lower van"],
                   "citations": [{"source_id": "t1", "quote": "upper van"}]}
        self.assertTrue(score_risk(view, feature, 1)["alert"])
        self.assertFalse(score_risk(view, feature, 2)["alert"])
        with self.assertRaisesRegex(ValueError, "two speakers"):
            score_risk(view, dict(feature, signal="direct_conflict"), 3)
        self.assertFalse(score_risk(view, dict(feature, signal="equivalent"), 1)["alert"])

    def test_rejects_unavailable_evidence_and_empty_alternatives(self):
        view, *_ = fixture()
        feature = {"signal": "uncertain_inference", "question": "Which van?",
                   "reason": "One candidate is unverified.", "alternatives": ["upper", "lower"],
                   "citations": [{"source_id": "future", "quote": "upper van"}]}
        with self.assertRaisesRegex(ValueError, "admitted"):
            score_risk(view, feature, 1)
        with self.assertRaisesRegex(ValueError, "different"):
            score_risk(view, dict(feature, alternatives=["upper", "upper"],
                                  citations=[{"source_id": "t1", "quote": "upper van"}]), 1)

    def test_comparison_gates_keep_inference_but_filter_exploration_and_scope(self):
        view, *_ = fixture()
        feature = {"signal": "contextual_alternatives", "question": "Which van?",
                   "reason": "Potentially different anchors.", "alternatives": ["upper", "lower"],
                   "citations": [{"source_id": "t1", "quote": "upper van"},
                                 {"source_id": "t2", "quote": "lower van"}]}
        a = {"turn": "t1", "speaker": "G", "stance": "inferred", "scope": "current route"}
        b = {"turn": "t2", "speaker": "F", "stance": "asserted", "scope": "current route"}
        def result(other):
            return score_risk(view, dict(feature, comparison={"accounts": [a, other]}), 1)
        self.assertTrue(result(b)["alert"])
        self.assertTrue(result(dict(b, scope=None))["alert"])
        self.assertEqual(result(dict(b, stance="explored"))["suppressed_by"],
                         "no_two_participant_linked_accounts")
        self.assertEqual(result(dict(b, scope="prior route"))["suppressed_by"],
                         "accounts_address_different_scopes")
        with self.assertRaisesRegex(ValueError, "by its speaker"):
            result(dict(b, speaker="G"))

    def test_resolved_reference_and_shared_route(self):
        view, *_ = fixture()
        feature = {"signal": "ambiguous_binding", "question": "Where next?",
                   "reason": "A reference might be ambiguous.", "alternatives": ["north", "south"],
                   "citations": [{"source_id": "t1", "quote": "upper van"},
                                 {"source_id": "t2", "quote": "lower van"}]}
        def result(comparison):
            return score_risk(view, dict(feature, comparison=comparison), 1)
        resolution = {"ambiguous_turn": "t1", "resolution_turn": "t2", "referent": "upper van"}
        self.assertEqual(result({"reference_repair": resolution})["suppressed_by"],
                         "reference_resolved_before_cutoff")
        with self.assertRaisesRegex(ValueError, "ordered"):
            result({"reference_repair": dict(resolution, resolution_turn="t1")})
        route = {"anchor": "shared bridge", "instruction_turn": "t1", "determines_same_action": True}
        self.assertEqual(result({"shared_route": route})["suppressed_by"],
                         "shared_route_determines_same_action")
        self.assertTrue(result({"shared_route": dict(route, determines_same_action=False)})["alert"])
