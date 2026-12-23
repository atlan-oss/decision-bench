"""Viewer optimisation must preserve every row and its published answers."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from decision_bench.viewer import write_viewer


class ViewerTests(unittest.TestCase):
    def test_details_reconstruct_source_without_mutation(self):
        source = {'corpus_sha256': 'corpus-v1', 'runs': [], 'cases': [
            {'id': 'row/../unsafe', 'state': {'text': '<record>'}, 'provenance': {'id': 'original'},
             'questions': [{'gold': 'A', 'options': {'A': 'Yes'}}]},
            {'id': 'unanswered', 'state': {}, 'questions': []}],
            'results': [{'run_id': 'run-1', 'case_id': 'row/../unsafe', 'output_text': 'raw answer',
                         'tokens': {'input': 5, 'output': 2, 'provider_detail': {'cached': 0}},
                         'scores': [{'label': 'A', 'correct': True, 'probabilities': {'A': 1}}]}]}
        original = copy.deepcopy(source)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = write_viewer(source, root)
            self.assertEqual(source, original)
            self.assertEqual(json.loads((root / 'viewer.json').read_text()), index)
            for summary, full in zip(index['cases'], source['cases']):
                self.assertNotIn('state', summary)
                self.assertRegex(summary['detail_url'], r'^details/[a-f0-9]{64}\.json$')
                detail = json.loads((root / summary['detail_url']).read_text())
                self.assertEqual(detail['case'], full)
                self.assertEqual(detail['corpus_sha256'], source['corpus_sha256'])
                self.assertEqual(detail['results'], [r for r in source['results'] if r['case_id'] == full['id']])
            self.assertEqual(index['results'], [])
            [run] = index['result_runs']
            self.assertEqual(run['run_id'], 'run-1')
            # [case, status, error, duration, cost, input, output, attempts, images, scores]: no raw output, no
            # probabilities, only the input and output token counts, and the label as an index into the options.
            self.assertEqual(run['rows'], [[0, None, None, None, None, 5, 2, None, None, [[0, 1, None, None]]]])
            repeat = write_viewer(source, root)
            self.assertEqual(repeat, index)
            source['results'][0]['output_text'] = 'corrected raw answer'
            updated = write_viewer(source, root)
            self.assertNotEqual(updated['cases'][0]['detail_url'], index['cases'][0]['detail_url'])
            self.assertEqual(updated['cases'][1]['detail_url'], index['cases'][1]['detail_url'])
            self.assertFalse((root / index['cases'][0]['detail_url']).exists())

    def test_packed_results_keep_what_the_viewer_reads(self):
        question = {'id': 'decision', 'type': 'choice', 'gold': 'b', 'options': {'a': 'A', 'b': 'B'}}
        score = {'question_id': 'decision', 'type': 'choice', 'gold': 'b', 'label': 'b', 'correct': True,
                 'confidence': 0.8765999999, 'brier': 0.0153087, 'log_loss': 0.13, 'probabilities': {'a': .1, 'b': .9}}
        source = {'corpus_sha256': 'c', 'cases': [{'id': 'r1', 'questions': [question]}],
                  'runs': [{'id': 'run-1', 'config': {'model_id': 'm', 'selected_case_ids': ['r1']},
                            'metrics': {'cases': 1, 'accuracy': 1.0, 'risk_coverage': [[1, 0]], 'confusion': {},
                                        'slices': {}, 'reliability': []}}],
                  'results': [
                      {'run_id': 'run-1', 'case_id': 'r1', 'status': 'ok', 'error': None, 'duration_ms': 1126.52,
                       'cost_usd': 0.00012, 'tokens': {'input': 681, 'output': 0}, 'attempt_count': 1,
                       'images_sent': 0, 'scores': [score]},
                      {'run_id': 'run-2', 'case_id': 'r1', 'status': 'invalid_output', 'error': 'bad json',
                       'duration_ms': 7, 'cost_usd': None, 'tokens': {'input': 3, 'output': 1}, 'attempt_count': 2,
                       'images_sent': 1, 'scores': [{**score, 'gold': 'a', 'label': 'zzz', 'correct': False,
                                                     'confidence': None, 'brier': None}]},
                      {'run_id': 'run-1', 'case_id': 'not-in-corpus', 'scores': [], 'output_text': 'x'}]}
        with tempfile.TemporaryDirectory() as tmp:
            index = write_viewer(source, Path(tmp))
        rows = {r['run_id']: r['rows'] for r in index['result_runs']}
        # question_id, type and gold match the question, so they are left out. Confidence is cut, not rounded (0.8765999...
        # stays 0.876599), the Brier score and latency are rounded and log loss is dropped.
        self.assertEqual(rows['run-1'], [[0, 0, None, 1126.52, 0.00012, 681, 0, 1, 0, [[1, 1, 0.876599, 0.015309]]]])
        # A label outside the options keeps its text, a gold that differs from the question is kept as an override.
        self.assertEqual(rows['run-2'], [[0, 'invalid_output', 'bad json', 7, None, 3, 1, 2, 1,
                                          [[{'v': 'zzz'}, 0, None, None, {'gold': 'a'}]]]])
        self.assertEqual(index['results'], [{'run_id': 'run-1', 'case_id': 'not-in-corpus', 'scores': []}])
        [run] = index['runs']
        self.assertEqual(run['metrics'], {'cases': 1, 'accuracy': 1.0})
        self.assertEqual(run['config'], {'model_id': 'm'})
        self.assertEqual(index['viewer_format'], 2)
