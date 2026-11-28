# Changes to the CIM Pilot

This revision builds on commit `8ddf021d4a3ce42df363af0ea4963e9ac9a9b7b8` of `dollja/cim_study`. It revises the strict pilot and adds separate entry points for contextual and manual evaluation.

| Component | Change | Testable effect |
|---|---|---|
| Strict discovery and extraction | Pass an adapter-specific subtask list and show arguments for the selected task. Accept exact quotations or verified character offsets. | Reduce cross-domain hypotheses and avoid copying map fields into game outputs. Invalid citations remain processing errors. |
| Strict evidence validation | Flag unresolved corrections whose targets are inadmissible. Exclude an absent landmark alternative only when its inventory explicitly declares completeness. | Retain uncertainty for incomplete inputs. Corrections no longer fail when looking up the rejected target. |
| Werewolf task computation | Accept archived `ordered_moves` and new `moves`, require a nonempty array and explicit Boolean premises, and compare role claims about the same player and phase. | Compare different positive roles or a role assertion and denial. Preserve uncertainty for conditional and cross-phase claims. |
| Contextual decisions | Add separate map-substitution and calendar-uptake checks. | Compare outcomes grounded in each person's context. The Q3 example emits a risk after a short acknowledgment. |
| Manual decisions | Compare cited, analyst-supplied claims, alternatives, and revisions. Record historical differences and preserve shared candidate anchors. | Isolate consequence logic from automatic extraction. |
| High-sensitivity screening | Score direct, contextual, and weak signals at thresholds 3, 2, and 1. Optionally use cited participant accounts, scope, reference resolution, and shared-route constraints to suppress alerts. | Joint exploration, different scopes, completed repairs, and equivalent route actions can suppress specific warnings at the same threshold. |
| Model-run provenance | Use revision-specific run pointers and update the prompt revision to 0.7. | Keep prior settings and replies traceable. |

The strict pilot uses `src/pilot.py` and `src/run_pilot_sync.py`. The contextual, manual, and high-sensitivity entry points are `src/contextual_decision.py`, `src/manual_decision.py`, and `src/risk_policy.py`. Comparison fields are currently supplied by an analyst. They are optional for archived features.

