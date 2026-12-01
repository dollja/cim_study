import argparse
import csv
import json
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from contextual_decision import contextual_decision
from pilot import advance, read

parser = argparse.ArgumentParser(description="Replay archived CIM responses with no model calls.")
parser.add_argument("--output", type=Path, default=Path("replay-results.json"))
args = parser.parse_args()

cases = {p.stem: p for p in Path('data/inputs').glob('*/prospective/observer_cases/*.json')}
positive = set()
for path in Path('data/reviews/labels').glob('setA_reviewer_*.csv'):
    with path.open() as stream:
        positive.update(r['case_id'].replace('-', '') for r in csv.DictReader(stream)
                        if r['formal_label'] == 'potential_consequential_mismatch')
rows = []
ARCHIVED = 'cim-current-pilot-0.5'  # the replay covers the runs made with these prompts, not later runs
for run in sorted(Path('runs').iterdir()):
    if read(Path('results') / run.name / 'condition_configuration.json').get('prompt_revision') != ARCHIVED:
        continue
    for path in sorted(run.glob('*/prediction.json')):
        original = read(path)
        case = cases[path.parent.name]
        with tempfile.TemporaryDirectory() as tmp:
            for raw in path.parent.glob('*.response.txt'):
                shutil.copy2(raw, tmp)
            repaired = advance(case, tmp, original['model_id'], 'manual_replay')
        combined = contextual_decision(read(case)['observer_input'], repaired)
        old_hypotheses = Counter(h['status'] for c in original['candidates'] for h in c['hypotheses'])
        new_hypotheses = Counter(h['status'] for c in repaired['candidates'] for h in c['hypotheses'])
        rows.append(dict(case=case.stem, set='A' if case.stem.startswith('A') else 'B',
                         reviewer_positive=case.stem.startswith('A') and case.stem[1:5] in positive,
                         baseline=original['prefix_status'], repaired=repaired['prefix_status'],
                         combined=combined['prefix_status'],
                         old_candidates=dict(Counter(c['status'] for c in original['candidates'])),
                         new_candidates=dict(Counter(c['status'] for c in repaired['candidates'])),
                         old_hypotheses=dict(old_hypotheses), new_hypotheses=dict(new_hypotheses),
                         skipped=sum(len(c['out_of_domain_hypotheses']) for c in repaired['candidates']),
                         changed_candidates=[(old['candidate_id'],old['status'],new['status'])
                          for old,new in zip(original['candidates'],repaired['candidates'])
                          if old['status'] != new['status']],
                         contextual_warnings=combined['contextual_warnings']))
for label, group in [('B',[r for r in rows if r['set']=='B']), ('A',[r for r in rows if r['set']=='A']),
                     ('A reviewer positive',[r for r in rows if r['reviewer_positive']])]:
    print(label,len(group),'skipped',sum(r['skipped'] for r in group))
    for col in ('baseline','repaired','combined'):
        print(col,dict(Counter(r[col] for r in group)))
    for col in ('old_candidates','new_candidates','old_hypotheses','new_hypotheses'):
        counts=Counter()
        for r in group: counts.update(r[col])
        print(col,dict(counts))
for r in rows:
    if r['changed_candidates'] or r['contextual_warnings']: print(r['case'],r['changed_candidates'],r['contextual_warnings'])
args.output.write_text(json.dumps(rows, indent=2)+'\n')
