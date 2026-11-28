import unittest

from contextual_decision import contextual_decision, warning_timeline
from tests.test_contextual_decision import observer, source


def calendars(days=None):
    days = days or ["2026-08-15", "2026-09-15", "2026-10-15"]
    return [source(person, "schedule", intervals={"Q3": interval},
                   available_dates=days, rule="earliest_available_in_interval")
            for person, interval in [
                ("A", ["2026-09-01", "2026-11-30"]),
                ("B", ["2026-07-01", "2026-09-30"]),
            ]]


class EarlyContextualWarningTests(unittest.TestCase):
    def test_first_risk_precedes_explicit_disagreement(self):
        turns = [("A", "咱们Q3开个meeting。"), ("B", "好。"),
                 ("A", "我来邀请团队。"), ("A", "我打算按财年排在9月15日。"),
                 ("B", "等等，我以为按自然年排在8月15日。")]
        view = observer(turns, calendars())
        timeline = warning_timeline(view, "t5", "t1")
        self.assertEqual(timeline["first_warning_turn"], "t2")
        self.assertEqual(timeline["lead_turns"], 3)
        warning = timeline["prefixes"][1]["new_warnings"][0]
        self.assertEqual(warning["level"], "CONTEXTUAL_RISK")
        self.assertEqual(warning["uptake"], "implicit_acknowledgment")
        self.assertEqual([p["consequence"][-1] for p in warning["participants"]],
                         ["2026-09-15", "2026-08-15"])
        for i, prefix in enumerate(timeline["prefixes"], 1):
            available = contextual_decision(observer(turns[:i], view["context_sources"]))
            self.assertEqual(prefix["new_warnings"],
                             [w for w in available["contextual_warnings"]
                              if w["observable_at"] == prefix["through_turn"]])

    def test_no_warning_for_ambiguous_proposal_or_same_consequence(self):
        for turns, context in [
            ([("A", "Let's schedule the meeting in Q3 or Q4."), ("B", "Okay.")], calendars()),
            ([("A", "Don't schedule a meeting in Q3."), ("B", "Okay.")], calendars()),
            ([("A", "Let's schedule the meeting in Q3."), ("B", "Okay?")], calendars()),
            ([("A", "Let's schedule the meeting in Q3.")], calendars()),
            ([("A", "Let's schedule the meeting in Q3."), ("B", "Okay.")], calendars(["2026-09-15"])),
        ]:
            with self.subTest(turns=turns):
                self.assertEqual(contextual_decision(observer(turns, context))["contextual_warnings"], [])

    def test_unrelated_warning_cannot_earn_lead_time(self):
        turns = [("A", "Let's schedule the meeting in Q3."), ("B", "Okay."),
                 ("A", "Let's book the other meeting in Q4."), ("B", "We disagree on Q4.")]
        timeline = warning_timeline(observer(turns, calendars()), "t4", "t3")
        self.assertIsNone(timeline["first_warning_turn"])
        self.assertIsNone(timeline["lead_turns"])
