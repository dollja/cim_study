# Consequential interpretation mismatch pilot study

Code, input data, human reviews and model outputs for a computational pilot study of
*consequential interpretation mismatch* (CIM) in task-oriented dialogue. A CIM is a point in a
dialogue where two participants hold different readings of what was said, and the difference would
change what they do next.

The study applies a staged procedure to short dialogue prefixes from two corpora, the HCRC Map
Task corpus and One Night Ultimate Werewolf games, and assigns each prefix one of three labels:
potential mismatch, aligned, or unresolved.

## Repository layout

| Path | Contents |
|---|---|
| `src/pilot.py` | The method: prompts, validation of model output, and the rule-based stages |
| `src/run_pilot_sync.py` | Runs the cases against the model and records every request and response |
| `src/verify_frozen_inputs.py` | Checks an input set against its recorded SHA-256 hashes |
| `src/report_results.py` | Summarises a run and scores it against a reference register |
| `src/review_agreement.py` | Agreement between two reviewers' label files |
| `src/build_set_a.py` | Builds the Set A input sets from the selector's case package |
| `src/contextual_decision.py`, `src/risk_policy.py`, `src/manual_decision.py` | Added with revision 0.7, beside the strict procedure: a context check, a decision rule on supplied features, and a comparison of supplied claims |
| `src/run_contrast.py` | Contrast cases: one model call that writes the feature record for `risk_policy.py`, one that gives a direct judgment, and scoring against a key. Written, not yet run |
| `config/RUN_CONFIG.json` | Model, decoding settings and prompt revision |
| `data/inputs/` | Frozen input sets (cases exactly as given to the model, with manifests) |
| `data/reviews/` | Reviewer forms and the labels collected with them |
| `data/provenance/` | Records of context verification and case selection for the first input set |
| `data/context/` | Landmark lists confirmed after the first input set (map pair m2) |
| `data/demonstration/` | Constructed pair of dialogues used by the offline demonstration |
| `runs/<run>/<case>/` | Model outputs: one request, response and transport record per stage, and `prediction.json` |
| `results/` | Run configuration, case order, call ledger, cost record and reviewer agreement; the offline replay and demonstration records |
| `tests/` | Unit tests (constructed data only; no model calls) |
| `docs/` | Method description |
| `scripts/` | Helper for storing the API key on Windows; offline replay of the saved replies; offline demonstration |

## Case sets

| Set | Cases | Input set | Reviewer form | Status |
|---|---|---|---|---|
| B | 20 (10 Map Task, 10 Werewolf), each cut at the first response to a focal utterance | `data/inputs/CIM_INPUTS_20261113_V1` | `data/reviews/forms/reviewer_interface_setB.html` | Model run complete; one initial review |
| A | 20 (10 Map Task, 10 Werewolf), balanced across the three labels by the selector, with 8 paired controls | `data/inputs/CIM_INPUTS_20261121_SETA_V1` (20 cases) and `..._SETA_CONTROLS_V1` (8 controls) | `data/reviews/forms/reviewer_interface.html` | Two independent reviews collected; model run complete; differences reconciled by the first reviewer; independent adjudication pending |

`data/README.md` describes the files in each set and where the source data come from.

## Method

Each case is a dialogue prefix cut at a fixed utterance, together with the context each
participant can see (the landmark list of their own map, or the public game instructions). The
model receives four fields per case: task, participants, context sources and dialogue prefix. It
never receives reviewer labels, later dialogue or the point of interest.

| Stage | Performed by | Purpose |
|---|---|---|
| F1–F2 discovery | model | propose up to three candidate points and the two participants involved |
| F3 readings | model | list the plausible readings at each point |
| F4 attribution and check | model, two separate calls | decide which readings each participant's own words support, then recheck the cited evidence |
| F5 retention | code | keep only readings with verified support |
| F6 task consequence | code | derive what each retained reading implies for the task |
| F7 comparison | code | assign the label |

Stages F5–F7 are deterministic. Details are in `docs/METHOD.md`.

## Requirements

- Python 3 (developed and tested with 3.14). The code uses the standard library only.
- An OpenAI API key with access to `gpt-5.4-2026-03-05`, needed only for the model stages.

## Reproducing the study

```
python src/verify_frozen_inputs.py                 # confirm the Set B inputs are intact
python -m unittest discover -s tests -t .          # run the software tests
python src/run_pilot_sync.py --prepare --all-cases # fix configuration and case order; no model calls
python src/run_pilot_sync.py                       # run, or resume, the model stages
python src/run_pilot_sync.py --workers 4           # the same, four cases at a time
python src/run_pilot_sync.py --status              # progress and cost
python src/review_agreement.py data/reviews/labels/setA_reviewer_1.csv data/reviews/labels/setA_reviewer_2.csv
```

Add `--input-set CIM_INPUTS_20261121_SETA_V1` (or `CIM_INPUTS_20261121_SETA_CONTROLS_V1`) to the
runner and `--freeze data/inputs/<set>` to the verifier to work on Set A or its controls.

The API key is read from the `OPENAI_API_KEY` environment variable; on Windows,
`scripts/set_api_key.ps1` stores it through a hidden prompt. A run can be interrupted and
restarted: completed stages are never sent again, and a call that returns no answer is repeated
and logged. Spending across all runs is limited by a ceiling that the operator sets in
`config/LOCAL_BUDGET.json`, as `{"total_authorized_ceiling_usd": <amount>}`. That file stays on
the operator's machine and is not part of the repository; without it the runner prepares and
sends nothing. The saved pilot runs record the ceiling they ran under in their own configuration.

Model outputs are not deterministic, so a new run reproduces the procedure, not necessarily the
same labels.

**Before starting a model run on revision 0.7.** The runner keeps a separate run pointer for each
prompt revision. On this revision `--status` therefore reports that no run is prepared, and the
runner without `--status` or `--prepare` prepares and starts a new run of the default input set.
Run it with `--prepare` first and check the scheduled cases.

### Offline replay and demonstration

```
python scripts/replay_archived.py --output results/replay_v07.json   # re-evaluate the saved replies
python scripts/demonstration.py                                      # print four exhibits
```

Neither command calls a model or needs an API key. The first passes the saved replies of both
runs through the current code. The second re-evaluates two real cases from their saved replies
(a strict abstention and a qualified warning) and runs two constructed cases (a repaired
reference and an acknowledgement under two calendars). `results/demonstration_v07.txt` is its
saved output, and running it again reproduces that file. In the constructed repair pair the input
of the decision rule was written by hand; the exhibits show behaviour and are not a measure of
accuracy.

### Contrast cases: automatic feature record and direct judgment

A contrast case is a dialogue prefix cut at a fixed turn, with the context of each participant.
Cases come in pairs: a risk case and a control that differs in one detail. A key file gives each
case its pair and its reference label (`current_risk`, `equivalent` or `repaired`).

```
python src/run_contrast.py NAME --cases FILE [FILE ...] --prepare   # fix cases and prompts; no model call
python src/run_contrast.py NAME --workers 4                         # run, or resume
python src/run_contrast.py NAME --status                            # progress and cost
python src/run_contrast.py NAME --score KEY [KEY ...]               # compare with the keys
```

Each case gets two calls on the same input. The first writes the feature record that
`src/risk_policy.py` reads, and that rule, unchanged and at threshold 1, decides the warning. The
second gives a direct yes or no. Neither call sees the other, the case identifier or the key. A
reply that cannot be used is recorded as invalid and counted apart; nothing is repaired. The
calls use the runner of the strict procedure, so they are logged in the same way and count
against the same spending ceiling. `--score` reads the keys only when every scheduled case has
a saved prediction, and writes `results/<run>/scored_results.json`.

A case whose participant context is a map image is not scheduled, because the calls are text
only; the preparation record lists every case left out and why. This step has not been run. The
contrast collections used so far in this study also served to develop the decision rule, so
results on them are development results.

## Configuration

| Setting | Value |
|---|---|
| Model | `gpt-5.4-2026-03-05` |
| Reasoning effort | medium |
| Maximum output tokens | 8192 |
| Prompt revision | `cim-current-pilot-0.7` (saved pilot runs used 0.5) |
| Interface | OpenAI Responses API, one streamed call per stage |

## Results to date

**Set B, model run** (`runs/20261117T032351897500Z_strictS_gpt54_sync_v1`). The procedure returned
*unresolved* for all 20 cases. The initial review labelled 17 unresolved and 3 aligned, so the two
agree on 17 of 20. Across the cases the model tested 136 hypotheses: 134 unresolved, 2 aligned,
none a mismatch. The set contains no case reviewed as a mismatch, so recall cannot be computed.

**Set A, human review** (`results/review_agreement_setA.json`). Two reviewers labelled the 20
cases independently with the same form. They agree on 8 of 20 (Cohen's kappa −0.02) and on no
mismatch case. The first reviewer, who is the study author, then read the 12 disputed cases again
with both earlier answers in view (`data/reviews/labels/adjudication_labels_setA.csv`), keeping
the first label in 6 and taking the second reviewer's in 6. With that pass the 20 cases carry 6
mismatch, 2 aligned and 12 unresolved labels. This reconciles the two reviews; it is not an
independent adjudication, which is still to be done.

**Set A, model run** (`runs/20261123T054612481481Z_strictS_gpt54_sync_v1`). The procedure returned
*unresolved* for all 20 cases. Across the cases the model tested 149 hypotheses: 147 unresolved,
2 aligned, none a mismatch. The eight paired controls were scheduled and have no saved
predictions.

**Both sets, replayed with revision 0.7** (`results/replay_v07.json`). The saved replies were
re-evaluated offline with the revised code; no model was called. All 40 cases remain
*unresolved*, and no candidate or hypothesis changes status. 71 of the 285 hypotheses are set
aside because their subtask does not belong to the task of the case (32 in Set B, 39 in Set A).
The context check raises one warning, on Set A MT-02. This applies the new code to the old
replies; the revised prompts have not been run.

## Outputs

`runs/<run>/<case>/prediction.json` holds the case label (`prefix_status`), the candidates found,
the readings retained and the outcome of each hypothesis. For each stage, `<stage>.request.json`
is the exact request and `<stage>.response.txt` the exact model output; the accompanying
`.provider.json`, `.transport.json` and `.response_hash.json` files record the provider's reply,
call metadata and content hash, so that every prediction can be traced to the bytes it was derived
from. Where a case was evaluated again after a software repair, the earlier record is kept in the
case's `superseded/` folder.

## Scope and limitations

- This is a feasibility pilot. No adjudicated reference labels exist yet, so accuracy, recall and
  false-alarm rates are not reported.
- The Set B points were chosen by judgement with the help of an AI assistant and reviewed by one
  reader who had seen the assistant's drafts. The Set A cases were also selected by judgement, and
  their labels are under review.
- Cases within a set share source recordings and are not independent samples.
- *Unresolved* is a valid outcome of the procedure, not a failure and not a negative finding.
- Each case was run once; variability across repeated runs was not measured.
- Four Set B cases first ended in a processing failure and were evaluated again after a repair to
  the rule-based stage and the runner. Prompts, cases and comparison rules were not changed, and
  the 16 cases completed earlier give identical results under the repaired code.

## Context-based warning replay

Use the optional context decision pass with an observer input and its saved strict prediction.

```text
python src/contextual_decision.py observer_input.json --strict-prediction prediction.json
```

The pass checks the input hash, preserves the strict label, and adds a separately traced
`POTENTIAL_MISMATCH` when participant-specific context supports different task consequences.
The map rule looks for an instruction with a uniquely named local landmark, an explicit report
that it is unavailable, and a nearby naming response whose landmark resolves uniquely on the
follower's map. The calendar rule resolves a shared term such as Q3 against each participant's
verified schedule when they both use that term in a local scheduling exchange. Each finding
includes the turn IDs, context source IDs, consequences, and the inference it depends on.
The included rules cover these exchange patterns. They provide hypotheses about interpretation
and leave the strict evidence policy in place.

### Strict pilot revision 0.6

Discovery receives readable subtask descriptions and an allowlist derived from the
verified adapter kinds. Out-of-domain hypotheses are recorded in the prediction
trace and omitted from candidate comparison. Supported alternatives and the
`outside` hypothesis still participate in the existing unanimity rule.

The swap adapter uses `moves` and accepts `ordered_moves` from archived replies.
It requires a nonempty operation list and explicit Boolean premises. The prompt
requests a shared stable branch ID when readings refer to the same reported
events. Archived branch IDs remain unchanged. Corrections targeting inadmissible
paths now produce an uncertainty finding.

A known landmark that is absent from a participant's map can be removed from that
participant's unresolved alternatives when the map explicitly declares
`inventory_complete: true`. Frozen inventories were left untouched. An absent
landmark never supplies positive evidence that a participant chose a substitute.

New synchronous runs have revision-specific pointers. Previously recorded model
responses can also be copied into a fresh run directory and passed through
`src/pilot.py --origin manual_replay` for deterministic replay. This evaluates
the new code on the old model responses. It does not evaluate the revised
prompts with the provider.

### Role claims in strict pilot revision 0.7

The `role_claim` subtask compares public claims about the same player and
game phase. It distinguishes two different asserted roles from an assertion
and explicit denial of the same role. A question, conditional premise,
tentative reading, superseded claim, different subject or different phase
cannot by itself establish a mismatch. The speaker supplying a claim and
the player whose role is discussed are separate fields.

F3 receives an argument example specific to the discovered subtask. Discovery
can also cite source text by zero-based character offsets (exclusive end);
the validator materializes the quoted substring from the admitted source.
Literal exact quotes remain supported. Semantic attribution is still checked
by F4 and its separate verification call.

### Decision-only evaluation with analyst-supplied evidence

```text
python src/manual_decision.py observer_input.json features.json
```

Supply a single scoped `question` and a list of `claims`. Each claim contains
a speaker, stance, polarity, candidate values, grounding basis, and exact
speaker-owned prefix citations. Use the same question only when its subject,
game phase or route step is shared. Consolidate a speaker's revisions before
comparison.

The strict verdict requires incompatible, grounded commitments. Contextual risks
and historical disagreements appear in the separate findings list. Overlapping
role alternatives can indicate a certainty difference. Verified anchor claims
use map correspondence IDs from each speaker's admitted inventory.
Comparison of verified route geometry awaits a geometry adapter.

### Early contextual warnings by dialogue prefix

A short response such as “okay” or “好” can link a speaker to the immediately
preceding scheduling proposal. For an unqualified proposal with one shared
term, resolve that term separately against each participant’s admitted calendar
and compare the resulting dates. A difference is a contextual risk. Explicit
acceptance of a date is unnecessary. The trace records implicit uptake, the
assumption about local calendar use, both source IDs, and the response at which
the warning became observable.

Record these features for future evidence extraction:

- The shared question, event or route step and the expression that carries the ambiguity.
- The speaker, addressee and reply link, with exact source spans and turn IDs.
- Each participant’s relevant context, its source, and when it was available.
  Map context needs local instance IDs, cross-map correspondence and geometry.
  Game context needs public operations, ordering and role phase.
- Possible per-participant interpretations and the consequence of each under the
  task rules. Keep stance and ambiguity as evidence attributes.
- Separately for scoring, record the proposal turn and the first explicit
  divergence signal, plus a repair or action if observed. These labels are
  withheld from warning generation.

Replay detection on the prefix immediately preceding the explicit signal first,
then examine shorter prefixes of that same exchange to find the first warning.
Score lead time only against the explicit signal for the same proposal.
Only supply context that would have been available before the evaluated turns.
The current input represents fixed context for the entire prefix; time-varying
context requires separate prefix inputs until source availability is modeled.

```text
python src/contextual_decision.py observer_input.json --timeline --proposal-turn t1 --explicit-signal-turn t5
```

### Focused risk-policy revision

The high-sensitivity threshold remains 1. Supply optional `comparison`
features to `risk_policy.py` when evidence supports a scope or repair check.
`accounts` records a cited turn, its speaker, an optional normalized focal
scope, and whether the account is asserted, inferred, or merely explored.
Two participant-linked active accounts with a potentially shared scope can
retain an alert. A known scope difference or joint exploration can suppress it.
`reference_repair` links a cited ambiguous turn to a later resolution turn and
referent. `shared_route` records a cited instruction and whether the shared
anchor determines the same action. Legacy features remain replayable.
The gates check supplied structured evidence. Language interpretation and
route geometry still require reviewed extraction or a separate adapter.
