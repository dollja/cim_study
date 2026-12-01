"""Contrast-case step: input building, record reading, scoring and the mocked run. No network call."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pilot
import run_contrast as contrast
import run_pilot_sync as sync
from tests.test_run_pilot_sync import CFG, Provider, Stream, response, sse

TURNS = [('Ana', 'Book the room for the first day of next week.'), ('Ben', 'Okay, done.')]
QUOTES = [{'source_id': '0', 'quote': 'the first day of next week'}, {'source_id': '1', 'quote': 'Okay, done.'}]
FEATURE = {'question': 'Which day is the room booked for?', 'signal': 'contextual_alternatives',
           'reason': 'The two calendars start the week on different days.',
           'alternatives': ['book Sunday', 'book Monday'], 'citations': QUOTES, 'comparison': None}
DIRECT = {'warning': True, 'question': 'Which day is the room booked for?',
          'reason': 'The calendars differ.', 'citations': QUOTES[:1]}


def case(cid, after=(), context=None):
    """A constructed case in the format of an observer file."""
    turns = [{'turn': i, 'speaker': s, 'utterance': u} for i, (s, u) in enumerate(list(TURNS) + list(after))]
    return {'case_id': cid, 'domain': 'everyday_coordination', 'source_id': 'constructed_room_pos',
            'dialogue_prefix': turns, 'cutoff': {'unit': 'turn_index', 'value': len(TURNS) - 1},
            'participant_context': context or {
                'shared_task_instructions': 'Book the room for the team meeting.',
                'Ana': {'calendar': 'week starts on Sunday'}, 'Ben': {'calendar': 'week starts on Monday'},
                'rooms': ['R1', 'R2']},
            'context_sources': ['constructed']}


def stream(text, rid):
    return Stream(sse(('response.created', response(rid, 'in_progress')),
                      ('response.completed', response(rid, 'completed', text))))


class Folder(unittest.TestCase):
    def setUp(self):
        self.origin = Path.cwd()
        self.root = Path(tempfile.mkdtemp(prefix='CIM_MOCK_ONLY_CONTRAST_'))
        os.chdir(self.root)
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(os.chdir, self.origin)


class InputTests(unittest.TestCase):
    def test_only_the_prefix_up_to_the_cutoff_reaches_the_model_and_no_identifier_does(self):
        view, left_out = contrast.observer_input(case('X1', after=[('Ana', 'I meant Sunday.')]))
        self.assertEqual(left_out, 1)
        self.assertEqual([t['utterance_id'] for t in view['dialogue_prefix']], ['0', '1'])
        sent = json.dumps(view)
        for hidden in ('I meant Sunday', 'constructed_room_pos', 'X1'):
            self.assertNotIn(hidden, sent)

    def test_context_of_a_participant_is_marked_as_accessible_to_that_participant_only(self):
        view, _ = contrast.observer_input(case('X1'))
        access = {s['source_id']: s['accessible_to_participants'] for s in view['context_sources']}
        self.assertEqual(access, {'context_of_Ana': ['Ana'], 'context_of_Ben': ['Ben'],
                                  'shared_context': ['Ana', 'Ben']})
        self.assertIn('Sunday', view['context_sources'][0]['text'])

    def test_a_case_whose_context_is_a_map_image_is_not_given_as_text(self):
        maps = {'shared_task_instructions': 'Follow the route.', 'giver_sees': {'map_image': 'g.png'},
                'follower_sees': {'map_image': 'f.png'}}
        self.assertIsNotNone(contrast.unsupported(case('M1', context=maps)))
        self.assertIsNone(contrast.unsupported(case('X1')))

    def test_a_cutoff_that_is_not_among_the_turns_is_refused(self):
        broken = case('X1')
        broken['cutoff']['value'] = 9
        with self.assertRaises(ValueError):
            contrast.observer_input(broken)


class RecordTests(Folder):
    def setUp(self):
        super().setUp()
        self.view, _ = contrast.observer_input(case('X1'))
        self.case = self.root / 'X1.json'
        pilot.write_new(self.case, {'sample_id': 'X1', 'observer_input': self.view})
        self.run = self.root / 'run'

    def result(self, extraction, direct):
        """Feed two saved replies, one after the other, as the runner does."""
        first = contrast.advance(self.case, self.run, 'mock', 'manual_replay')
        self.assertEqual(first['status'], 'AWAITING_MODEL_RESPONSE')
        self.assertEqual([p.name for p in self.run.glob('*.request.json')], ['01_extraction.request.json'])
        (self.run / '01_extraction.response.txt').write_text(extraction, encoding='utf-8')
        self.assertEqual(contrast.advance(self.case, self.run, 'mock', 'manual_replay')['status'],
                         'AWAITING_MODEL_RESPONSE')
        (self.run / '02_direct.response.txt').write_text(direct, encoding='utf-8')
        return contrast.advance(self.case, self.run, 'mock', 'manual_replay')

    def test_both_calls_get_the_same_input_and_neither_sees_the_other(self):
        self.result(json.dumps(FEATURE), json.dumps(DIRECT))
        first, second = (json.loads(pilot.read(self.run / (step + '.request.json'))['messages'][1]['content'])
                         for step, _ in contrast.STEPS)
        self.assertEqual(first['input'], second['input'])
        self.assertEqual(first['input'], {'observer_input': self.view})
        self.assertNotIn('contextual_alternatives', json.dumps(second))

    def test_a_valid_record_is_scored_by_the_unchanged_rule(self):
        out = self.result(json.dumps(FEATURE), json.dumps(DIRECT))
        self.assertEqual(out['prefix_status'], 'COMPLETE')
        self.assertEqual((out['extraction']['valid'], out['extraction']['alert']), (True, True))
        self.assertEqual(out['extraction']['risk']['score'], 2)
        self.assertNotIn('comparison', out['extraction']['record'])
        self.assertEqual((out['direct']['valid'], out['direct']['alert']), (True, True))

    def test_a_no_risk_signal_gives_no_alert(self):
        quiet = dict(FEATURE, signal='equivalent', alternatives=[])
        out = self.result(json.dumps(quiet), json.dumps(dict(DIRECT, warning=False)))
        self.assertEqual((out['extraction']['alert'], out['direct']['alert']), (False, False))

    def test_an_extracted_comparison_can_silence_the_alert(self):
        explored = dict(FEATURE, comparison={'accounts': [
            {'speaker': 'Ana', 'turn': '0', 'stance': 'explored', 'scope': None},
            {'speaker': 'Ben', 'turn': '1', 'stance': 'explored', 'scope': None}]})
        out = self.result(json.dumps(explored), json.dumps(DIRECT))
        self.assertEqual(out['extraction']['alert'], False)
        self.assertEqual(out['extraction']['risk']['suppressed_by'], 'no_two_participant_linked_accounts')

    def test_an_unusable_reply_is_invalid_and_the_other_call_still_counts(self):
        out = self.result('The answer is yes.', json.dumps(DIRECT))
        self.assertEqual((out['extraction']['valid'], out['extraction']['alert']), (False, None))
        self.assertEqual((out['direct']['valid'], out['direct']['alert']), (True, True))

    def test_an_inexact_quote_or_a_number_as_turn_id_is_not_repaired(self):
        for number, citations in enumerate(([{'source_id': '0', 'quote': 'the first day of the week'}],
                                            [{'source_id': 0, 'quote': 'the first day of next week'}])):
            self.run = self.root / f'run_{number}'
            out = self.result(json.dumps(dict(FEATURE, citations=citations)),
                              json.dumps(dict(DIRECT, citations=citations)))
            self.assertEqual((out['extraction']['valid'], out['direct']['valid']), (False, False))

    def test_a_direct_judgment_needs_a_boolean(self):
        out = self.result(json.dumps(FEATURE), json.dumps(dict(DIRECT, warning='true')))
        self.assertEqual((out['direct']['valid'], out['direct']['alert']), (False, None))


class RunTests(Folder):
    def setUp(self):
        super().setUp()
        Path('config').mkdir()
        Path('config/RUN_CONFIG.json').write_text(json.dumps(dict(CFG, total_authorized_ceiling_usd=None)))
        Path('config/LOCAL_BUDGET.json').write_text(json.dumps({'total_authorized_ceiling_usd': 100.0}))
        maps = {'shared_task_instructions': 'Follow the route.', 'giver_sees': {'map_image': 'g.png'},
                'follower_sees': {'map_image': 'f.png'}}
        Path('cases.jsonl').write_text('\n'.join(json.dumps(c) for c in (
            case('X1'), case('X2'), case('M1', context=maps))) + '\n')
        Path('key.jsonl').write_text('\n'.join(json.dumps(k) for k in (
            {'case_id': 'X1', 'pair_id': 'P1', 'reference_label': 'current_risk', 'evidence_turn_ids': ['t0', 't1']},
            {'case_id': 'X2', 'pair_id': 'P1', 'reference_label': 'equivalent', 'evidence_turn_ids': [0]},
            {'case_id': 'M1', 'pair_id': 'P2', 'reference_label': 'current_risk'})) + '\n')
        for item in (patch.dict(sync.os.environ, {'OPENAI_API_KEY': 'MOCK_ONLY'}), patch.object(sync.time, 'sleep')):
            item.start()
            self.addCleanup(item.stop)

    def run_all(self, texts):
        run_id, cfg = contrast.prepare('TEST', ['cases.jsonl'])
        mock = Provider([stream(text, f'resp_{i}') for i, text in enumerate(texts)])
        with patch.object(sync.urllib.request, 'urlopen', side_effect=mock.urlopen):
            code = sync.execute(run_id, cfg, advance=contrast.advance,
                                cases=Path('results') / run_id / 'observer_cases')
        return run_id, mock, code

    def test_prepare_fixes_the_cases_and_records_what_is_left_out(self):
        run_id, cfg = contrast.prepare('TEST', ['cases.jsonl'])
        identity = pilot.read(Path('results') / run_id / 'input_identity.json')
        self.assertEqual(list(identity['observer_hashes']), ['X1', 'X2'])
        self.assertEqual(list(identity['not_scheduled']), ['M1'])
        self.assertEqual(list(identity['case_files_sha256']), ['cases.jsonl'])
        with self.assertRaises(ValueError):  # the file name labels the collection
            contrast.prepare('OTHER', ['cases.jsonl', 'copy/cases.jsonl'])
        self.assertEqual(cfg['prompt_revision'], contrast.VERSION)
        self.assertIsNone(cfg['total_authorized_ceiling_usd'])
        self.assertEqual(contrast.prepare('TEST', ['cases.jsonl'])[0], run_id)  # prepared once
        self.assertTrue(contrast.inputs_intact(run_id))

    def test_run_saves_two_replies_per_case_in_the_shared_ledger_and_scores_them(self):
        quiet = json.dumps(dict(FEATURE, signal='equivalent', alternatives=[]))
        run_id, mock, code = self.run_all([json.dumps(FEATURE), json.dumps(DIRECT),
                                           quiet, json.dumps(dict(DIRECT, warning=True))])
        self.assertEqual(code, 0)
        self.assertEqual(len(mock.post_bodies), 4)
        self.assertNotIn('constructed_room_pos', json.dumps(mock.post_bodies))
        ledger = sync.records(Path('results') / run_id / 'attempt_ledger.jsonl')
        self.assertEqual(sum(e['event'] == 'completion_saved' for e in ledger), 4)
        self.assertAlmostEqual(sync.spend()[0], 4 * (1000 * 2.5 + 1000 * 15) / 1e6)
        Path('short_key.jsonl').write_text(
            json.dumps({'case_id': 'X1', 'pair_id': 'P1', 'reference_label': 'current_risk'}) + '\n')
        with self.assertRaises(ValueError):  # every scheduled case needs a key entry
            contrast.score(run_id, ['short_key.jsonl'])
        result = contrast.score(run_id, ['key.jsonl'])
        self.assertEqual(result['conditions']['extraction']['all'],
                         {'TP': 1, 'FP': 0, 'FN': 0, 'TN': 1, 'invalid_on_risk': 0, 'invalid_on_control': 0,
                          'complete_pairs': 1, 'pair_count': 1})
        self.assertEqual(result['conditions']['direct']['all'],
                         {'TP': 1, 'FP': 1, 'FN': 0, 'TN': 0, 'invalid_on_risk': 0, 'invalid_on_control': 0,
                          'complete_pairs': 0, 'pair_count': 1})
        self.assertEqual(result['conditions']['extraction']['cites_key_evidence'], 2)
        self.assertEqual(result['conditions_agree'], 1)
        self.assertEqual(list(result['conditions']['direct']['by_collection']), ['cases.jsonl'])
        self.assertEqual(list(result['not_scheduled']), ['M1'])

    def test_an_invalid_record_is_counted_apart(self):
        run_id, _, _ = self.run_all(['no json here', json.dumps(DIRECT),
                                     json.dumps(dict(FEATURE, signal='repaired', alternatives=[])),
                                     json.dumps(dict(DIRECT, warning=False))])
        counts = contrast.score(run_id, ['key.jsonl'])['conditions']['extraction']['all']
        self.assertEqual((counts['TP'], counts['FN'], counts['TN'], counts['invalid_on_risk']), (0, 0, 1, 1))
        self.assertEqual(counts['complete_pairs'], 0)

    def test_calls_stop_at_the_shared_ceiling(self):
        Path('config/LOCAL_BUDGET.json').write_text(json.dumps({'total_authorized_ceiling_usd': 0.01}))
        run_id, mock, code = self.run_all([json.dumps(FEATURE)])
        self.assertEqual(code, 2)
        self.assertEqual(mock.post_bodies, [])
        with self.assertRaises(ValueError):  # the key is not read before the run is complete
            contrast.score(run_id, ['key.jsonl'])

    def test_a_changed_case_file_is_detected(self):
        run_id, _ = contrast.prepare('TEST', ['cases.jsonl'])
        path = Path('results') / run_id / 'observer_cases' / 'X1.json'
        changed = pilot.read(path)
        changed['observer_input']['overall_task'] = 'Something else.'
        path.write_text(json.dumps(changed))
        self.assertFalse(contrast.inputs_intact(run_id))


if __name__ == '__main__':
    unittest.main()
