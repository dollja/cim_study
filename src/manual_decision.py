"""Compare participant claims supplied by an analyst for one scoped task question."""
import argparse
import json
from itertools import combinations
from pathlib import Path

from pilot import check_view, sources, valid_quote

COMMITTED = {"asserted", "endorsed"}
OTHER_STANCES = {"acknowledged", "tentative", "conditional", "question", "superseded", "mentioned"}
BASES = {"grounded", "unverified_map"}
QUESTION_FIELDS = {
    "role": ("player", "phase"),
    "anchor": ("route_step",),
    "route_relation": ("route_step", "reference"),
}


def _compare(a, b, question_type):
    left, right = set(a["values"]), set(b["values"])
    if a["polarity"] == b["polarity"] == "denies" and left == right:
        return "same"
    if a["polarity"] == b["polarity"] == "allows":
        if left.isdisjoint(right):
            return "disjoint"
        if left == right and len(left) == 1:
            return "same"
        if question_type == "role" and (left < right or right < left):
            return "certainty_difference"
        if (question_type == "anchor" and left != right
                and "acknowledged" in {a["stance"], b["stance"]}
                and a["basis"] == b["basis"] == "grounded"):
            return "overlapping_anchor_alternatives"
    elif a["polarity"] != b["polarity"]:
        allowed, forbidden = (left, right) if a["polarity"] == "allows" else (right, left)
        if allowed <= forbidden:
            return "disjoint"
    return "compatible_or_unknown"


def decide(view, question, claims):
    """Return a strict verdict plus explicitly qualified contextual findings."""
    check_view(view)
    kind = question.get("type")
    if kind not in QUESTION_FIELDS or any(not question.get(k) for k in QUESTION_FIELDS[kind]):
        raise ValueError("A known question type and all its scope fields are required.")
    if kind == "role" and (question["phase"] not in {"before", "after"}
                           or question["player"] not in {p["participant_id"] for p in view["participants"]}):
        raise ValueError("A role question needs a known player and phase.")
    source_table = sources(view)
    seen = set()
    for claim in claims:
        speaker = claim["speaker"]
        if speaker in seen:
            raise ValueError("Supply one consolidated claim per speaker for this question.")
        seen.add(speaker)
        if (claim["stance"] not in COMMITTED | OTHER_STANCES
                or claim.get("basis") not in BASES
                or claim["polarity"] not in {"allows", "denies"}
                or not isinstance(claim["values"], list)
                or not all(isinstance(value, str) and value for value in claim["values"])
                or not claim["values"]):
            raise ValueError("Invalid claim stance, polarity, or values.")
        if kind == "route_relation" and claim["basis"] == "grounded":
            raise ValueError("Grounded route relations require a geometry adapter.")
        if kind == "anchor" and claim["basis"] == "grounded":
            maps = [s["adapter"] for s in view["context_sources"]
                    if speaker in s["accessible_to_participants"]
                    and s.get("adapter", {}).get("kind") == "map_inventory"]
            if not maps:
                raise ValueError("Grounded map claims need a verified inventory accessible to the speaker.")
            if not set(claim["values"]) <= {
                entity.get("class_id") for inventory in maps for entity in inventory["entities"]
            }:
                raise ValueError("Grounded anchors must use verified map correspondence IDs.")
        citations = claim["citations"]
        if not citations or not all(valid_quote(q, source_table)
                                    and source_table[q["source_id"]].get("speaker") == speaker
                                    for q in citations):
            raise ValueError("Claims require exact, prefix-only citations owned by the speaker.")
        if claim["stance"] == "acknowledged":
            antecedent = source_table.get(claim.get("reply_to"), {})
            first_reply_index = min(source_table[q["source_id"]]["index"] for q in citations)
            if (kind != "anchor" or claim["polarity"] != "allows" or claim["basis"] != "grounded"
                    or not antecedent.get("public") or antecedent.get("speaker") == speaker
                    or antecedent["index"] != first_reply_index - 1
                    or not any(other["speaker"] == antecedent["speaker"]
                               and other["stance"] in COMMITTED
                               and other["basis"] == "grounded"
                               and any(q["source_id"] == claim["reply_to"]
                                       for q in other["citations"]) for other in claims)):
                raise ValueError("An inferred anchor needs an adjacent acknowledgment linked to a grounded anchor claim.")
    findings = []
    aligned = False
    for a, b in combinations(claims, 2):
        relation = _compare(a, b, kind)
        stances = {a["stance"], b["stance"]}
        if (relation == "disjoint" and kind == "role" and "superseded" in stances
                and stances & COMMITTED and all(c["basis"] == "grounded" for c in (a, b))):
            findings.append({"speakers": [a["speaker"], b["speaker"]], "relation": relation,
                             "level": "HISTORICAL_DISAGREEMENT"})
            continue
        excluded_stances = {"conditional", "superseded", "mentioned"}
        if kind != "anchor":
            excluded_stances.add("question")
        if stances & excluded_stances or stances == {"question"}:
            continue
        grounded = all(c["basis"] == "grounded" and c["stance"] in COMMITTED for c in (a, b))
        if relation in {"disjoint", "certainty_difference", "overlapping_anchor_alternatives"}:
            severity = "POTENTIAL_MISMATCH" if grounded and relation == "disjoint" else "CONTEXTUAL_RISK"
            finding = {"speakers": [a["speaker"], b["speaker"]], "relation": relation, "level": severity}
            if relation == "overlapping_anchor_alternatives":
                finding["shared_candidates"] = sorted(set(a["values"]) & set(b["values"]))
            findings.append(finding)
        elif relation == "same" and grounded:
            aligned = True
    if any(f["level"] == "POTENTIAL_MISMATCH" for f in findings):
        status = "POTENTIAL_MISMATCH"
    elif aligned and not findings and len(claims) == 2:
        status = "ALIGNED"
    else:
        status = "UNRESOLVED"
    return {"status": status, "findings": findings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observer_input", type=Path)
    parser.add_argument("features", type=Path)
    args = parser.parse_args()
    view = json.loads(args.observer_input.read_text())
    features = json.loads(args.features.read_text())
    print(json.dumps(decide(view, features["question"], features["claims"]), indent=2))


if __name__ == "__main__":
    main()
