"""Optional context-based warning policy for a frozen dialogue prefix.

A contextual warning records the assumed interpretation and its sources.
The strict F1–F7 result is kept alongside the combined decision.
"""
import argparse
import json
import re
from collections import defaultdict

from pilot import check_view, digest, read, task

ROUTE_INSTRUCTION = re.compile(r"\b(?:go|head|walk|pass|draw|move|continue|turn|follow|(?:and )?then (?:up|down|left|right))\b", re.I)
REFERENCE_CUE = re.compile(r"\b(?:it's called|it is called|i(?:'ll| will) use|i(?:'ll| will) go (?:to|by)|i mean)\b", re.I)
MAP_REJECTION = re.compile(r"\b(?:i (?:don't|do not) have|there (?:isn't|is not))\b", re.I)
SCHEDULE_ACTION = re.compile(r"\b(?:schedule|book|plan|set|hold|confirm|choose the review date)\b", re.I)
SCHEDULE_UPTAKE = re.compile(r"^\s*(?:yes|okay|ok|agreed|confirmed|sounds good|i agree|for me that is)\b", re.I)
BARE_UPTAKE = re.compile(r"\s*(?:yes|okay|ok|sure|sounds good|好(?:的|啊)?|可以)[.!。！\s]*", re.I)
RESPONSE_QUALIFIER = re.compile(r"\b(?:not|but|instead|unless)\b|[?？]|但是|不过|除非", re.I)
BLOCKED_PROPOSAL = re.compile(r"\b(?:if|not|never|unless|cancel)\b|n['’]t\b|不要|不能|取消|如果", re.I)
QUARTER_TERM = re.compile(r"(?<![A-Za-z0-9])Q[1-4](?![A-Za-z0-9])", re.I)
CHINESE_SCHEDULE = re.compile(r"开会|(?:开|安排|定).*?(?:会议|meeting)", re.I)
MAX_RESPONSE_DISTANCE = 5


def mentions(text, names):
    return {name for name in names if re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])", text, re.I)}


def accessible_adapters(view, kind):
    admitted = defaultdict(list)
    for source in view["context_sources"]:
        if source.get("adapter", {}).get("kind") == kind:
            for person in source["accessible_to_participants"]:
                admitted[person].append(source)
    return admitted


def map_warning(view, earlier, between, response, inventories):
    giver, follower = earlier["speaker"], response["speaker"]
    if len(inventories[giver]) != 1 or len(inventories[follower]) != 1:
        return None
    if not ROUTE_INSTRUCTION.search(earlier["text"]) or not REFERENCE_CUE.search(response["text"]):
        return None
    sources = [inventories[p][0] for p in (giver, follower)]
    entities = [s["adapter"]["entities"] for s in sources]
    names = [{str(e.get("label", "")).casefold() for e in side} - {""} for side in entities]
    selected = [mentions(turn["text"], labels) for turn, labels in zip((earlier, response), names)]
    if any(len(items) != 1 for items in selected):
        return None
    given, received = (next(iter(items)) for items in selected)
    # A naming correction can suggest a substitute only within an exchange
    # explicitly establishing that the original object is unavailable.
    rejections = [t for t in between if t["speaker"] == follower and MAP_REJECTION.search(t["text"])]
    if not rejections or given in names[1]:
        return None
    if any(t["speaker"] not in (giver, follower)
           or (t["speaker"] == giver and ROUTE_INSTRUCTION.search(t["text"]))
           or mentions(t["text"], names[0] | names[1]) - {given, received}
           for t in between):
        return None
    chosen = [[e for e in side if str(e.get("label", "")).casefold() == name]
              for side, name in zip(entities, (given, received))]
    if any(len(side) != 1 for side in chosen):
        return None
    hypothesis = {"subtask": "anchor", "event_id": earlier["utterance_id"]}
    outcomes = [task(view, p, hypothesis, {"arguments": {"event_id": hypothesis["event_id"],
                                                        "anchor_id": item[0]["id"]}})
                for p, item in zip((giver, follower), chosen)]
    if None in outcomes or outcomes[0] == outcomes[1]:
        return None
    return evidence("map_reference_substitution", earlier, response, sources, outcomes,
                    [t["utterance_id"] for t in rejections],
                    "The follower's naming response may propose a substitute anchor.")


def schedule_warning(view, earlier, between, response, calendars):
    proposal_text, reply = earlier["text"], response["text"]
    implicit = BARE_UPTAKE.fullmatch(reply) is not None
    if (between or not (SCHEDULE_ACTION.search(proposal_text) or CHINESE_SCHEDULE.search(proposal_text))
            or RESPONSE_QUALIFIER.search(reply)
            or (not implicit and not SCHEDULE_UPTAKE.search(reply))):
        return None
    if implicit and BLOCKED_PROPOSAL.search(proposal_text):
        return None
    people = [earlier["speaker"], response["speaker"]]
    if any(len(calendars[p]) != 1 for p in people):
        return None
    sources = [calendars[p][0] for p in people]
    keys = [{key.casefold(): key for key in source["adapter"]["intervals"]} for source in sources]
    known_terms = keys[0].keys() | keys[1].keys()
    proposal = mentions(proposal_text, known_terms)
    quarter_terms = {match.casefold() for match in QUARTER_TERM.findall(proposal_text)}
    if len(proposal | quarter_terms) != 1 or not proposal:
        return None
    term = next(iter(proposal))
    if any(term not in local for local in keys):
        return None
    if not implicit and mentions(reply, known_terms) != proposal:
        return None
    hypothesis = {"subtask": "review_date", "event_id": earlier["utterance_id"]}
    outcomes = [task(view, p, hypothesis, {"arguments": {"event_id": hypothesis["event_id"],
                                                        "interval_id": local[term]}})
                for p, local in zip(people, keys)]
    if None in outcomes or outcomes[0] == outcomes[1]:
        return None
    assumption = ("The adjacent reply acknowledges the scheduling proposal; each participant "
                  "may apply their own calendar without specifying a date."
                  if implicit else "The participants may be applying their own definitions to the shared term.")
    warning = evidence("participant_calendar", earlier, response, sources, outcomes, [], assumption)
    warning["term"] = term
    warning["uptake"] = "implicit_acknowledgment" if implicit else "term_repeated"
    return warning


def evidence(rule, earlier, response, sources, outcomes, additional, assumption):
    return {"rule": rule, "level": "CONTEXTUAL_RISK", "assumption": assumption,
            "observable_at": response["utterance_id"], "dialogue_ids": [
        earlier["utterance_id"], *additional, response["utterance_id"]],
        "participants": [{"participant": turn["speaker"], "context_source_id": source["source_id"],
                          "consequence": outcome}
                         for turn, source, outcome in zip((earlier, response), sources, outcomes)]}


def contextual_decision(view, strict_prediction=None):
    check_view(view)
    if strict_prediction is not None and strict_prediction.get("observer_hash") != digest(view):
        raise ValueError("Strict prediction must come from the same observer input.")
    strict = strict_prediction["prefix_status"] if strict_prediction is not None else None
    inventories = accessible_adapters(view, "map_inventory")
    calendars = accessible_adapters(view, "schedule")
    turns = view["dialogue_prefix"]
    warnings = []
    for j, response in enumerate(turns):
        for i in range(max(0, j - MAX_RESPONSE_DISTANCE), j):
            earlier = turns[i]
            if earlier["speaker"] == response["speaker"]:
                continue
            between = turns[i + 1:j]
            warning = (map_warning(view, earlier, between, response, inventories)
                       or schedule_warning(view, earlier, between, response, calendars))
            if warning is not None:
                warnings.append(warning)
    return {"strict_status": strict,
            "prefix_status": "POTENTIAL_MISMATCH" if warnings else strict or "UNRESOLVED",
            "contextual_warnings": warnings}


def warning_timeline(view, explicit_signal_id=None, proposal_id=None):
    """Score contextual warning onset against an independently labeled turn."""
    result = contextual_decision(view)
    turns = view["dialogue_prefix"]
    positions = {turn["utterance_id"]: index for index, turn in enumerate(turns, 1)}
    if proposal_id is not None and proposal_id not in positions:
        raise ValueError("The scored proposal must be an observed turn ID.")
    if explicit_signal_id is not None:
        if proposal_id is None or explicit_signal_id not in positions:
            raise ValueError("Lead-time scoring needs observed proposal and explicit-signal turns.")
        if positions[explicit_signal_id] < positions[proposal_id]:
            raise ValueError("The explicit signal must occur at or after the proposal.")
    warning_ids = defaultdict(list)
    for warning in result["contextual_warnings"]:
        if proposal_id is None or warning["dialogue_ids"][0] == proposal_id:
            warning_ids[warning["observable_at"]].append(warning)
    first = min((positions[key] for key in warning_ids), default=None)
    signal = positions.get(explicit_signal_id)
    return {
        "prefixes": [
            {"through_turn": turn["utterance_id"], "turn_count": index,
             "new_warnings": warning_ids.get(turn["utterance_id"], [])}
            for index, turn in enumerate(turns, 1)
        ],
        "first_warning_turn": turns[first - 1]["utterance_id"] if first is not None else None,
        "scored_proposal_turn": proposal_id,
        "explicit_signal_turn": explicit_signal_id,
        "lead_turns": signal - first if signal is not None and first is not None else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observer_input")
    parser.add_argument("--strict-prediction")
    parser.add_argument("--timeline", action="store_true")
    parser.add_argument("--explicit-signal-turn")
    parser.add_argument("--proposal-turn")
    args = parser.parse_args()
    if args.timeline:
        if args.strict_prediction:
            parser.error("Timeline scoring uses contextual warnings only.")
        print(json.dumps(warning_timeline(read(args.observer_input), args.explicit_signal_turn, args.proposal_turn), indent=2))
        return
    if args.explicit_signal_turn or args.proposal_turn:
        parser.error("Scoring turn IDs require --timeline.")
    strict = read(args.strict_prediction) if args.strict_prediction else None
    print(json.dumps(contextual_decision(read(args.observer_input), strict), indent=2))


if __name__ == "__main__":
    main()
