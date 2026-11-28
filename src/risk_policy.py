"""Score analyst-supplied mismatch hypotheses at a fixed observation cutoff."""
import argparse
import json
from pathlib import Path

from pilot import check_view, sources, valid_quote

SIGNAL_SCORES = {
    "direct_conflict": 3,
    "contextual_alternatives": 2,
    "ambiguous_binding": 1,
    "asymmetric_reference": 1,
    "uncertain_inference": 1,
    "conditional_disagreement": 1,
    "historical_disagreement": 1,
    "equivalent": 0,
    "repaired": 0,
    "no_competing_hypothesis": 0,
}
NO_RISK_SIGNALS = {"equivalent", "repaired", "no_competing_hypothesis"}



def comparison_gate(comparison, cited):
    """Use structured evidence to qualify a risk signal for the focal question."""
    repair = comparison.get("reference_repair")
    if repair is not None:
        before = repair["ambiguous_turn"]
        after = repair["resolution_turn"]
        if (before not in cited or after not in cited or cited[before]["index"] >= cited[after]["index"]
                or not isinstance(repair.get("referent"), str) or not repair["referent"].strip()):
            raise ValueError("A reference repair requires cited, ordered turns and a resolved referent.")
        return "reference_resolved_before_cutoff"

    route = comparison.get("shared_route")
    if route is not None:
        anchor = route.get("anchor")
        instruction_turn = route.get("instruction_turn")
        if not isinstance(anchor, str) or not anchor.strip() or instruction_turn not in cited:
            raise ValueError("A shared route needs an anchor and cited instruction.")
        if route.get("determines_same_action") is True:
            return "shared_route_determines_same_action"

    accounts = comparison.get("accounts")
    if accounts is None:
        return None
    active = []
    for account in accounts:
        turn = account.get("turn")
        if turn not in cited or cited[turn]["speaker"] != account.get("speaker"):
            raise ValueError("Each account must cite an admitted turn by its speaker.")
        stance = account.get("stance")
        if stance not in {"asserted", "inferred", "explored"}:
            raise ValueError("Unknown account stance.")
        scope = account.get("scope")
        if scope is not None and (not isinstance(scope, str) or not scope.strip()):
            raise ValueError("An account scope must identify a nonempty subject and phase.")
        if stance != "explored":
            active.append(account)
    pairs = [(a, b) for i, a in enumerate(active) for b in active[i + 1:]
             if a["speaker"] != b["speaker"]]
    if not pairs:
        return "no_two_participant_linked_accounts"
    if not any(a.get("scope") is None or b.get("scope") is None or a["scope"] == b["scope"]
               for a, b in pairs):
        return "accounts_address_different_scopes"
    return None


def score_risk(view, feature, threshold):
    """Return a warning and trace for one independently scoped task question."""
    check_view(view)
    if threshold not in {1, 2, 3}:
        raise ValueError("The warning threshold must be 1, 2, or 3.")
    signal = feature.get("signal")
    if signal not in SIGNAL_SCORES or not feature.get("question") or not feature.get("reason"):
        raise ValueError("A risk feature needs a supported signal, scoped question, and reason.")
    source_table = sources(view)
    if not feature.get("citations") or not all(
        valid_quote(citation, source_table) and source_table[citation["source_id"]]["public"]
        for citation in feature["citations"]
    ):
        raise ValueError("A risk feature needs exact admitted dialogue citations.")
    alternatives = feature.get("alternatives", [])
    if signal not in NO_RISK_SIGNALS and (
            not isinstance(alternatives, list)
            or not all(isinstance(value, str) and value.strip() for value in alternatives)
            or len(set(alternatives)) < 2):
        raise ValueError("A risk signal needs at least two different possible consequences.")
    if signal in {"direct_conflict", "contextual_alternatives"} and len({
        source_table[q["source_id"]]["speaker"] for q in feature["citations"]
    }) < 2:
        raise ValueError("A strong comparison requires citations from two speakers.")
    score = SIGNAL_SCORES[signal]
    result = {"score": score, "threshold": threshold, "alert": score >= threshold,
              "signal": signal, "historical": signal == "historical_disagreement"}
    comparison = feature.get("comparison")
    if comparison is not None and score and signal != "historical_disagreement":
        cited = {q["source_id"]: source_table[q["source_id"]] for q in feature["citations"]}
        suppressed = comparison_gate(comparison, cited)
        if suppressed:
            result.update(score=0, alert=False, suppressed_by=suppressed)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observer_input", type=Path)
    parser.add_argument("feature", type=Path)
    parser.add_argument("--threshold", type=int, default=1)
    args = parser.parse_args()
    view = json.loads(args.observer_input.read_text())
    feature = json.loads(args.feature.read_text())
    print(json.dumps(score_risk(view, feature, args.threshold), indent=2))


if __name__ == "__main__":
    main()
