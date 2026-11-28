import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from contextual_decision import contextual_decision
from pilot import digest


def observer(texts, sources):
    return {
        "overall_task": "Coordinate the next action.",
        "participants": [{"participant_id": p} for p in ("A", "B")],
        "dialogue_prefix": [
            {"utterance_id": f"t{i}", "speaker": p, "text": text}
            for i, (p, text) in enumerate(texts, 1)
        ],
        "context_sources": sources,
    }


def source(person, kind, **facts):
    return {"source_id": f"{person}-context", "text": "Reviewed participant context.",
            "accessible_to_participants": [person],
            "adapter": {"kind": kind, "review_status": "verified", **facts}}


class ContextualDecisionTests(unittest.TestCase):
    def test_named_substitute_uses_participant_inventories(self):
        def landmark(name, class_id):
            return {"id": name, "label": name, "class_id": class_id}

        sources = [
            source("A", "map_inventory", entities=[landmark("stone bridge", "stone")]),
            source("B", "map_inventory", entities=[landmark("wooden bridge", "wood")]),
        ]
        turns = [("A", "Walk to the stone bridge."),
                 ("B", "I don't have one."),
                 ("B", "It's called the wooden bridge.")]
        view = observer(turns, sources)
        baseline = {"observer_hash": digest(view), "prefix_status": "UNRESOLVED"}
        result = contextual_decision(view, baseline)
        self.assertEqual(result["strict_status"], "UNRESOLVED")
        self.assertEqual(result["prefix_status"], "POTENTIAL_MISMATCH")
        self.assertEqual(result["contextual_warnings"][0]["dialogue_ids"], ["t1", "t2", "t3"])
        turns[-1] = ("B", "Okay.")
        self.assertEqual(contextual_decision(observer(turns, sources))["prefix_status"], "UNRESOLVED")

    def test_q3_uses_local_interval_and_shared_available_dates(self):
        def calendar(person, interval):
            return source(person, "schedule", intervals={"Q3": interval},
                          rule="earliest_available_in_interval",
                          available_dates=["2026-09-15", "2026-11-15"])

        project = ["2026-07-01", "2026-09-30"]
        finance = ["2026-11-01", "2027-01-31"]
        turns = [("A", "We need to choose the review date. Let us use Q3."),
                 ("B", "For me that is Finance Q3, November through January. November 15 works."),
                 ("A", "I am using Project Q3, July through September. September 15 works.")]
        view = observer(turns, [calendar("A", project), calendar("B", finance)])
        result = contextual_decision(view)
        self.assertEqual(result["prefix_status"], "POTENTIAL_MISMATCH")
        self.assertEqual([p["consequence"][-1] for p in result["contextual_warnings"][0]["participants"]],
                         ["2026-09-15", "2026-11-15"])
        self.assertEqual(contextual_decision(observer(turns[:1], view["context_sources"]))["prefix_status"],
                         "UNRESOLVED")
        same = observer(turns, [calendar("A", project), calendar("B", project)])
        self.assertEqual(contextual_decision(same)["prefix_status"], "UNRESOLVED")

    def test_prediction_bound_to_observer_input(self):
        view = observer([("A", "Let's schedule Q3.")], [])
        with self.assertRaisesRegex(ValueError, "same observer input"):
            contextual_decision(view, {"observer_hash": "other", "prefix_status": "UNRESOLVED"})
