"""Offline demonstration of the CIM pilot. No model is called and no API key is needed.

Exhibits 1 and 2 re-evaluate saved model replies from the pilot runs with the
current code. Exhibits 3 and 4 use constructed dialogue. The output contains no
timestamps or local paths, so a saved copy can be reproduced exactly.

    python scripts/demonstration.py
    python scripts/demonstration.py --save results/demonstration_v07.txt
"""
import argparse
import csv
import hashlib
import json
import shutil
import sys
import tempfile
import textwrap
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import contextual_decision as context_check  # noqa: E402
import pilot  # noqa: E402
from risk_policy import score_risk  # noqa: E402

WIDTH = 100
SETS = {"CIM_INPUTS_20261113_V1": "B", "CIM_INPUTS_20261121_SETA_V1": "A"}
STATUS_WORDS = {"POTENTIAL_MISMATCH": "potential mismatch", "ALIGNED": "aligned",
                "UNRESOLVED": "unresolved", "PROCESSING_FAILURE": "processing failure",
                "NO_SUPPORTED_CANDIDATE": "no supported candidate"}
REVIEW_WORDS = {"potential_consequential_mismatch": "mismatch",
                "aligned_or_consequence_equivalent": "aligned", "unresolved": "unresolved"}
PILOT_PROMPTS = "cim-current-pilot-0.5"  # prompt revision of the two saved pilot runs
STRICT_ABSTENTION_CASE = "AMT07_q6ec4_l053"
QUALIFIED_WARNING_CASE = "AMT02_q5ec2_l083"
REPAIR_PAIR = ROOT / "data" / "demonstration" / "constructed_repair_pair.json"
LINES = []


def say(text="", indent=0, hang=0):
    """Add one wrapped paragraph to the output."""
    if not text:
        LINES.append("")
        return
    LINES.extend(textwrap.wrap(text, WIDTH, initial_indent=" " * indent,
                               subsequent_indent=" " * (indent + hang)))


def heading(text):
    say()
    say("=" * WIDTH)
    say(text)
    say("=" * WIDTH)


def revision(software):
    return software.rsplit("-", 1)[-1]


def counts(counter, always=()):
    """'134 unresolved, 2 aligned', in a fixed order; statuses in `always` are shown even at zero."""
    parts = [f"{counter.get(status, 0)} {word}" for status, word in STATUS_WORDS.items()
             if counter.get(status) or status in always]
    return ", ".join(parts)


# ---------------------------------------------------------------- saved evidence

def case_files():
    """Case ID -> (input set folder, observer case file)."""
    return {path.stem: (path.parents[2].name, path)
            for path in (ROOT / "data" / "inputs").glob("*/prospective/observer_cases/*.json")}


def saved_episodes():
    """(case ID, folder of saved replies) for every pilot episode with a saved prediction.

    Only the two pilot runs are covered: runs made later, with other prompts or under another
    condition, are left out, so the saved output of this script stays reproducible.
    """
    def is_pilot_run(run):
        configuration = pilot.read(ROOT / "results" / run.name / "condition_configuration.json")
        return configuration.get("prompt_revision") == PILOT_PROMPTS

    return [(prediction.parent.name, prediction.parent)
            for run in sorted((ROOT / "runs").iterdir()) if is_pilot_run(run)
            for prediction in sorted(run.glob("*/prediction.json"))]


def verify_replies(folder):
    """Check every saved reply against the hash recorded when it was received."""
    replies = sorted(folder.glob("*.response.txt"))
    for reply in replies:
        recorded = pilot.read(reply.with_name(reply.name.replace(".response.txt", ".response_hash.json")))
        if hashlib.sha256(reply.read_bytes()).hexdigest() != recorded["sha256"]:
            raise SystemExit(f"A saved reply does not match its recorded hash: {reply.name} in {folder.name}")
    return len(replies)


def replay(case_path, folder):
    """Return the saved prediction and the same replies re-evaluated with the current code."""
    saved = pilot.read(folder / "prediction.json")
    with tempfile.TemporaryDirectory() as scratch:
        for reply in folder.glob("*.response.txt"):
            shutil.copy2(reply, scratch)
        current = pilot.advance(case_path, scratch, saved["model_id"], "manual_replay")
    if "prefix_status" not in current:
        raise SystemExit(f"A saved reply is missing for {folder.name}: {current}")
    if current["observer_hash"] != saved["observer_hash"]:
        raise SystemExit(f"The input of {folder.name} differs from the input the saved run used.")
    return saved, current


def reviews(case_id):
    """One sentence on what the two Set A reviewers were asked and how they answered."""
    question, answers = None, []
    for path in sorted((ROOT / "data" / "reviews" / "labels").glob("setA_reviewer_*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["case_id"].replace("-", "") == case_id[1:5]:
                    question = row["task_question"]
                    answers.append(REVIEW_WORDS[row["formal_label"]])
    if len(answers) != 2:
        raise SystemExit(f"Expected two reviews of {case_id}, found {len(answers)}.")
    if answers[0] == answers[1]:
        outcome = f"Both answered: {answers[0]}."
    else:
        outcome = (f"One answered {answers[0]}, the other {answers[1]}; the two reviews differ, so the "
                   "case goes to adjudication.")
    return f"Two independent reviewers were asked: \"{question}\" {outcome}"


# ---------------------------------------------------------------- wording helpers

def turn_number(utterance_id):
    return utterance_id.rsplit(".", 1)[-1]


def show_turns(view, first, last, indent=2):
    turns = view["dialogue_prefix"]
    position = {turn["utterance_id"]: index for index, turn in enumerate(turns)}
    width = max(len(turn["speaker"]) for turn in turns)
    for turn in turns[position[first]:position[last] + 1]:
        label = f"{turn_number(turn['utterance_id']):>3}  {turn['speaker']:<{width}}  "
        say(label + turn["text"], indent, len(label))


def landmark_name(view, participant, class_id):
    for source in view["context_sources"]:
        adapter = source.get("adapter", {})
        if adapter.get("kind") == "map_inventory" and participant in source["accessible_to_participants"]:
            for entity in adapter["entities"]:
                if entity.get("class_id") == class_id:
                    return entity.get("label")
    return None


def describe(view, participant, outcome, named=True):
    """A task consequence in words; `named` adds the landmark's name on the participant's map."""
    if outcome is None:
        return "no computable task consequence"
    kind, detail = outcome[0], outcome[2:]
    if kind in {"Checkpoint", "Anchor", "Route"}:
        relation = f"{detail[0]} " if kind == "Route" else ""
        text = f"{kind.lower()} {relation}{detail[-1]}"
        if not named:
            return text
        name = landmark_name(view, participant, detail[-1])
        where = f'"{name}" on the {participant}\'s map' if name else f"not on the {participant}'s map"
        return f"{text} ({where})"
    if kind == "ReviewDate":
        return f"review date {detail[0]}"
    return f"{kind} " + " / ".join(str(item) for item in detail)


def side_summary(view, participant, record):
    if not record["X"]:
        return f"{participant}: no reading retained"
    outcomes = "; ".join(describe(view, participant, outcome, named=False) for outcome in record["G"])
    plural = "reading" if len(record["X"]) == 1 else "readings"
    return f"{participant}: {len(record['X'])} {plural} retained, {outcomes}"


def plural(count, word, many=None):
    return f"{count} {word}" if count == 1 else f"{count} {many or word + 's'}"


def quote(source_id, text, view):
    turn_ids = {turn["utterance_id"] for turn in view["dialogue_prefix"]}
    where = f"turn {turn_number(source_id)}" if source_id in turn_ids else f"context source {source_id}"
    return f'{where}: "{text}"'


# ---------------------------------------------------------------- overview

def overview(cases):
    heading("THE SAVED PILOT RUN, RE-EVALUATED OFFLINE")
    rows, replies, warned = {}, 0, []
    for case_id, folder in saved_episodes():
        set_folder, case_path = cases[case_id]
        replies += verify_replies(folder)
        saved, current = replay(case_path, folder)
        row = rows.setdefault(SETS.get(set_folder, set_folder), {
            "episodes": 0, "revisions": set(), "saved_labels": Counter(), "saved_hypotheses": Counter(),
            "labels": Counter(), "hypotheses": Counter(), "set_aside": 0})
        row["episodes"] += 1
        row["revisions"].add(revision(saved["software"]))
        row["saved_labels"][saved["prefix_status"]] += 1
        row["labels"][current["prefix_status"]] += 1
        row["saved_hypotheses"].update(h["status"] for c in saved["candidates"] for h in c["hypotheses"])
        row["hypotheses"].update(h["status"] for c in current["candidates"] for h in c["hypotheses"])
        row["set_aside"] += sum(len(c["out_of_domain_hypotheses"]) for c in current["candidates"])
        view = pilot.read(case_path)["observer_input"]
        if context_check.contextual_decision(view, current)["contextual_warnings"]:
            warned.append(case_id)
    episodes = sum(row["episodes"] for row in rows.values())
    say(f"{episodes} episodes and {replies:,} saved model replies were read. Every reply matches the hash "
        "recorded when it was received, and every input matches the input of the saved run.")
    say()
    now = revision(pilot.VERSION)
    for name, row in rows.items():
        say(f"Set {name}, {row['episodes']} episodes")
        say(f"as recorded (revision {', '.join(sorted(row['revisions']))}):  episode labels: "
            f"{counts(row['saved_labels'])}.  Hypotheses: "
            f"{counts(row['saved_hypotheses'], always=('POTENTIAL_MISMATCH',))}.", 2, 2)
        say(f"re-evaluated (revision {now}):  episode labels: {counts(row['labels'])}.  Hypotheses: "
            f"{counts(row['hypotheses'], always=('POTENTIAL_MISMATCH',))}; {row['set_aside']} set aside "
            "because their sub-task does not belong to the episode's task.", 2, 2)
    say()
    say(f"Context check (a keyword rule, applied to all {episodes} episodes): "
        f"{plural(len(warned), 'warning')}" + (f", on {', '.join(warned)}." if warned else "."))
    return len(warned), episodes


# ---------------------------------------------------------------- exhibit 1

def exhibit_strict_abstention(cases, case_id):
    heading("EXHIBIT 1   The strict procedure abstains on real dialogue")
    set_folder, case_path = cases[case_id]
    folder = dict(saved_episodes())[case_id]
    replies = verify_replies(folder)
    saved, current = replay(case_path, folder)
    view = pilot.read(case_path)["observer_input"]
    discovery = pilot.read(folder / "01_discovery.response.txt")
    say(f"Episode {case_id} (Set {SETS[set_folder]}, Map Task): a prefix of {len(view['dialogue_prefix'])} "
        f"turns. {replies} saved replies verified.")
    say(f"Episode label: {STATUS_WORDS[saved['prefix_status']]} as recorded (revision "
        f"{revision(saved['software'])}), {STATUS_WORDS[current['prefix_status']]} when re-evaluated "
        f"(revision {revision(current['software'])}).")

    # The hypothesis in which each participant keeps a reading and both lead to the same outcome.
    chosen = None
    for number, candidate in enumerate(current["candidates"], 1):
        for trace in candidate["hypotheses"]:
            kept = [record["G"] for record in trace["participants"].values()]
            if (trace["status"] == "UNRESOLVED" and kept[0] == kept[1]
                    and len(kept[0]) == 1 and kept[0][0] is not None):
                chosen = chosen or (number, candidate, trace)
    if chosen is None:
        raise SystemExit("No hypothesis with one shared retained outcome was found in " + case_id)
    number, candidate, trace = chosen
    hypothesis = trace["hypothesis"]
    found = discovery["candidates"][number - 1]
    position = [h["id"] for h in found["hypotheses"]].index(hypothesis["id"]) + 1
    stem = f"c{number:02}_h{position:02}"
    readings = {r["id"]: r for r in pilot.read(folder / f"{stem}_F3.response.txt")["readings"]}

    turn_ids = [turn["utterance_id"] for turn in view["dialogue_prefix"]]
    cited = [span["source_id"] for span in candidate["focus_spans"] + hypothesis["scope_evidence"]
             if span["source_id"] in turn_ids]
    say()
    say(f"The exchange (candidate {number} of {len(current['candidates'])} found by the model)")
    show_turns(view, min(cited, key=turn_ids.index), turn_ids[-1])
    say()
    say(f"Hypothesis {hypothesis['id']}, sub-task \"{hypothesis['subtask']}\"")
    say("Readings proposed by the model:", 2)
    for reading in readings.values():
        say(f"{reading['id']}  {reading['paraphrase']}", 4, len(reading["id"]) + 2)
    unsettled, open_side = [], []
    for index, participant in enumerate(found["participant_pair"], 1):
        record = trace["participants"][participant]
        attribution = pilot.read(folder / f"{stem}_p{index}_F4.response.txt")
        check = pilot.read(folder / f"{stem}_p{index}_check.response.txt")
        paths = {path["id"]: (item["reading_id"], path)
                 for item in attribution["records"] for path in item["paths"]}
        say()
        say(f"{participant}", 2)
        for path_id in record["active_paths"]:
            reading_id, path = paths[path_id]
            say(f"retained  {reading_id}, supported by the {participant}'s own words ({path['root_type']}):", 4, 10)
            say(quote(path["root"]["source_id"], path["root"]["quote"], view), 14, 2)
            for link in path["links"]:
                say(f"linked ({link['relation']}) to " + quote(link["source_id"], link["quote"], view), 14, 2)
        for reading_id in record["X"]:
            outcome = pilot.task(view, participant, hypothesis, readings[reading_id])
            say(f"outcome   {describe(view, participant, outcome)}", 4, 10)
        if not record["X"]:
            say("retained  no reading", 4)
        still_open = [rid + ": " + describe(view, participant,
                                            pilot.task(view, participant, hypothesis, readings[rid]), named=False)
                      for rid in record["Q"]]
        say("open      " + ("; ".join(still_open) if still_open else "none"), 4, 10)
        marked = [stage for stage, reply in (("attribution", attribution), ("separate check", check))
                  if reply["unresolved_scope"]]
        if record["blocking_scope"]:
            unsettled.append(participant)
            if marked:
                say(f"scope     marked as not settled by the {' and the '.join(marked)}", 4, 10)
            else:
                say("scope     blocked by a correction that could not be placed", 4, 10)
        else:
            say("scope     settled", 4)
        if record["blocking_alternatives"]:
            open_side.append(participant)
    say()
    say("Rule-based comparison", 2)
    say("The readings retained for the two participants lead to the same single outcome. The label is "
        f"still {STATUS_WORDS[trace['status']]}, because", 4)
    if unsettled:
        say(f"- the scope of the point is not settled for the {' and the '.join(unsettled)};", 4, 2)
    if open_side:
        say("- an open alternative could still lead elsewhere, or has no computable consequence, for the "
            f"{' and the '.join(open_side)}.", 4, 2)
    evaluated = Counter(h["status"] for c in current["candidates"] for h in c["hypotheses"])
    aside = sum(len(c["out_of_domain_hypotheses"]) for c in current["candidates"])
    say()
    say(f"Whole episode: {sum(evaluated.values())} hypotheses evaluated ({counts(evaluated)}), {aside} set aside.")
    say(reviews(case_id))


# ---------------------------------------------------------------- exhibit 2

def exhibit_qualified_warning(cases, case_id):
    heading("EXHIBIT 2   A qualified warning beside the strict label, on real dialogue")
    set_folder, case_path = cases[case_id]
    folder = dict(saved_episodes())[case_id]
    replies = verify_replies(folder)
    saved, current = replay(case_path, folder)
    view = pilot.read(case_path)["observer_input"]
    say(f"Episode {case_id} (Set {SETS[set_folder]}, Map Task): a prefix of {len(view['dialogue_prefix'])} "
        f"turns. {replies} saved replies verified.")
    warnings = context_check.contextual_decision(view, current)["contextual_warnings"]
    if len(warnings) != 1:
        raise SystemExit(f"Expected one contextual warning on {case_id}, found {len(warnings)}.")
    warning = warnings[0]
    say()
    say("The exchange")
    show_turns(view, warning["dialogue_ids"][0], warning["dialogue_ids"][-1])
    say()
    say(f"Strict procedure: {STATUS_WORDS[saved['prefix_status']]} as recorded (revision "
        f"{revision(saved['software'])}), {STATUS_WORDS[current['prefix_status']]} when re-evaluated "
        f"(revision {revision(current['software'])}).")
    for candidate in current["candidates"]:
        spans = candidate["focus_spans"] + [s for t in candidate["hypotheses"]
                                            for s in t["hypothesis"]["scope_evidence"]]
        if not {span["source_id"] for span in spans} & set(warning["dialogue_ids"]):
            continue
        say(f"The candidate that covers this exchange ({candidate['candidate_id']}) has "
            f"{plural(len(candidate['hypotheses']), 'hypothesis', 'hypotheses')}:", 2)
        for trace in candidate["hypotheses"]:
            sides = "; ".join(side_summary(view, participant, record)
                              for participant, record in trace["participants"].items())
            say(f"{trace['hypothesis']['id']} {trace['hypothesis']['subtask']}: "
                f"{STATUS_WORDS[trace['status']]}. {sides}.", 4, 3)
    say()
    say(f"Context check (a keyword rule; no model call): {warning['level'].replace('_', ' ').lower()}, "
        f"observable at turn {turn_number(warning['observable_at'])}.")
    say(f"rule         {warning['rule']}", 2)
    classes = []
    for side in warning["participants"]:
        outcome = tuple(side["consequence"])
        classes.append(outcome[-1])
        say(f"{side['participant']:<12} {describe(view, side['participant'], outcome)}", 2, 13)
    say(f"assumption   {warning['assumption']}", 2, 13)
    say("turns cited  " + ", ".join(turn_number(item) for item in warning["dialogue_ids"]), 2)
    people = [p["participant_id"] for p in view["participants"]]
    listed = []
    for class_id in classes:
        holders = [p for p in people if landmark_name(view, p, class_id)]
        name = landmark_name(view, holders[0], class_id)
        where = "both lists" if len(holders) == len(people) else f"the {holders[0]}'s list only"
        listed.append(f'"{name}" is on {where}')
    say("map lists    " + "; ".join(listed), 2, 13)
    say()
    say(reviews(case_id))
    say(f"The strict label stays {STATUS_WORDS[current['prefix_status']]}. The contextual risk is a second, "
        "qualified result with its assumption stated; it is not a strict finding.")


# ---------------------------------------------------------------- exhibit 3

def exhibit_repair():
    heading("EXHIBIT 3   A warning that is withdrawn after a repair (constructed pair)")
    record = json.loads(REPAIR_PAIR.read_text(encoding="utf-8"))
    risk, control = record["cases"]
    turns = [case["observer_input"]["dialogue_prefix"] for case in (risk, control)]
    shared = 0
    while shared < min(map(len, turns)) and turns[0][shared] == turns[1][shared]:
        shared += 1
    say(f"Two constructed Werewolf dialogues with the same first {shared} turns. The features given to the "
        "decision rule were written by hand. No model has been run on this pair.")
    say()
    say(f"{risk['case_id']}, the {risk['role']}")
    show_turns(risk["observer_input"], turns[0][0]["utterance_id"], turns[0][-1]["utterance_id"])
    say()
    say(f"{control['case_id']}, the {control['role']}: turns 0 to {shared - 1} as above, then")
    show_turns(control["observer_input"], turns[1][shared]["utterance_id"], turns[1][-1]["utterance_id"])
    say()
    say("Decision rule (src/risk_policy.py, threshold 1)")
    for case in (risk, control):
        feature = case["feature"]
        result = score_risk(case["observer_input"], feature, 1)
        comparison = feature["comparison"]
        if "reference_repair" in comparison:
            repair = comparison["reference_repair"]
            evidence = (f"a reference repair (unclear at turn {repair['ambiguous_turn']}, settled at turn "
                        f"{repair['resolution_turn']})")
        else:
            evidence = "accounts: " + ", ".join(f"{a['speaker']} at turn {a['turn']} ({a['stance']})"
                                                for a in comparison["accounts"])
        verdict = "WARNING" if result["alert"] else f"no warning ({result['suppressed_by']})"
        say(f"{case['case_id']}  signal \"{feature['signal']}\"; {evidence}  ->  {verdict}", 2, 6)
        if not result["alert"]:
            plain = {key: value for key, value in feature.items() if key != "comparison"}
            without = "WARNING" if score_risk(case["observer_input"], plain, 1)["alert"] else "no warning"
            say(f"the same feature without the repair record  ->  {without}", 8)
    say()
    say("What the rule checked: that every quotation is exact, that the cited turns belong to the named "
        "speakers and that the repair follows the unclear turn. It did not read the dialogue: the "
        "signal, the accounts and the repair record are supplied, so this exhibit shows the rule, not "
        "the extraction of its input.")


# ---------------------------------------------------------------- exhibit 4

def schedule_view(texts, calendars):
    names = {"A": "project", "B": "finance"}
    return {
        "overall_task": "Choose the date of the review. The review is held on the earliest available "
                        "date inside the chosen quarter.",
        "participants": [{"participant_id": person} for person in ("A", "B")],
        "context_sources": [{
            "source_id": f"{person}_calendar",
            "text": f"{person} plans with a {names[person]} calendar.",
            "accessible_to_participants": [person],
            "adapter": {"kind": "schedule", "review_status": "verified",
                        "rule": "earliest_available_in_interval", "intervals": {"Q3": list(interval)},
                        "available_dates": ["2026-09-15", "2026-11-15"]}}
            for person, interval in zip(("A", "B"), calendars)],
        "dialogue_prefix": [{"utterance_id": f"t{index}", "speaker": speaker, "text": text}
                            for index, (speaker, text) in enumerate(texts, 1)],
    }


def exhibit_acknowledgement():
    heading("EXHIBIT 4   An acknowledgement under two calendars (constructed)")
    project, finance = ("2026-07-01", "2026-09-30"), ("2026-11-01", "2027-01-31")
    say(f"A plans with the project calendar (Q3 = {project[0]} to {project[1]}); B plans with the finance "
        f"calendar (Q3 = {finance[0]} to {finance[1]}). Available dates: 2026-09-15 and 2026-11-15. "
        "Rule: the earliest available date inside the chosen quarter.")
    proposal = ("A", "Let's schedule the review in Q3.")
    variants = [
        ("risk case", [proposal, ("B", "Okay.")], (project, finance)),
        ("control: both on the project calendar", [proposal, ("B", "Okay.")], (project, project)),
        ("control: the reply is a question", [proposal, ("B", "Okay?")], (project, finance)),
        ("the participants state their calendars",
         [proposal, ("B", "For me that is finance Q3, November through January."),
          ("A", "I am using project Q3, July through September.")], (project, finance)),
        ("other wording of the proposal", [("A", "Let us use Q3 for the review."), ("B", "Okay.")],
         (project, finance)),
        ("wording used in the unit test",
         [("A", "We need to choose the review date. Let us use Q3."), ("B", "Okay.")], (project, finance)),
    ]
    for letter, (name, texts, calendars) in zip("abcdef", variants):
        view = schedule_view(texts, calendars)
        warnings = context_check.contextual_decision(view)["contextual_warnings"]
        say()
        say(f"{letter}  {name}")
        for speaker, text in texts:
            say(f'{speaker}: "{text}"', 5, 3)
        if warnings:
            warning = warnings[0]
            dates = ", ".join(f"{side['participant']} {side['consequence'][-1]}" for side in warning["participants"])
            say(f"->  {warning['level'].replace('_', ' ').lower()} at turn "
                f"{warning['observable_at'][1:]} ({warning['uptake'].replace('_', ' ')}): {dates}", 5, 4)
        else:
            say("->  no warning", 5)
    timeline_texts = [proposal, ("B", "Okay."), ("A", "I will send the invitation."),
                      ("B", "For me that is finance Q3, so November 15."),
                      ("A", "I am using project Q3, so September 15.")]
    timeline = context_check.warning_timeline(schedule_view(timeline_texts, (project, finance)), "t4", "t1")
    say()
    say("Timing, with the risk case continued for three more turns (A: \"I will send the invitation.\"; "
        "then both state their calendars, B first at turn 4): the first warning is at turn "
        f"{timeline['first_warning_turn'][1:]}, {timeline['lead_turns']} turns before the first explicit "
        "statement.")
    verbs = context_check.SCHEDULE_ACTION.pattern.split("(?:", 1)[1].rsplit(")", 1)[0].split("|")
    say()
    say("What decides the outcome: the check is a keyword rule. It fires only when the proposal contains "
        "one of these expressions: " + ", ".join(verbs) + ". Variant e contains none of them; variant f "
        "contains the last.")
    say("The strict procedure is not run here, because it needs model calls. Its instructions to the "
        "model stages state that a bare acknowledgement is not support in a participant's own words, "
        "and the code keeps a reading only when the separate check confirms its support.")


# ---------------------------------------------------------------- main

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--save", type=Path, help="also write the output to this file")
    args = parser.parse_args()
    script_hash = hashlib.sha256((ROOT / "src" / "pilot.py").read_bytes()).hexdigest()
    say("CIM pilot: offline demonstration")
    say(f"Code: prompt revision {revision(pilot.VERSION)}, src/pilot.py SHA-256 {script_hash[:16]}. "
        "No model is called.")
    cases = case_files()
    warned, episodes = overview(cases)
    exhibit_strict_abstention(cases, STRICT_ABSTENTION_CASE)
    exhibit_qualified_warning(cases, QUALIFIED_WARNING_CASE)
    exhibit_repair()
    exhibit_acknowledgement()
    heading("READING THE EXHIBITS")
    for line in (
        "The exhibits are single cases chosen to show behaviour. They are not a measure of accuracy: "
        "no adjudicated reference labels exist yet.",
        "Exhibits 1 and 2 use real dialogue and saved model replies. Exhibits 3 and 4 use constructed "
        "dialogue, and in exhibit 3 the input of the rule is supplied by hand.",
        f"The context check is a keyword rule. It raised {plural(warned, 'warning')} over the {episodes} "
        "saved episodes.",
        "The strict label and the contextual risk are reported separately here. src/contextual_decision.py "
        "itself writes POTENTIAL_MISMATCH into its combined status field whenever a warning fires.",
    ):
        say("- " + line, 0, 2)
    text = "\n".join(LINES) + "\n"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.write(text)
    if args.save:
        args.save.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
