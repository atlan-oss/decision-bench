"""Compact viewer index with on-demand, content-addressed row details.

The public data.json and corpus.json downloads remain complete. The viewer needs
scores to filter/rank models, but only needs record bodies and raw model outputs
when somebody opens a row. Row details stay losslessly reconstructable.

viewer.json is what the page downloads before it can show anything, so it carries only what the viewer reads:
- Results are packed per run as positional rows (RESULT_ROW below) instead of one keyed object each. A score's
  question_id, type and gold come from the row's question, and its label is an index into that question's options.
- Confidence is cut to 6 decimals (cutting, not rounding, so no answer changes calibration bin), the Brier score is
  rounded to 6 decimals and latency to 0.01 ms, fine enough that every number the viewer shows stays the same. Log loss, probabilities and raw outputs are left to data.json and the
  row details.
- Run metrics the viewer recomputes from results (risk-coverage, confusion, slices, reliability) and the run's
  list of selected rows are dropped.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
from collections import defaultdict

# [case index, status (0 for "ok"), error, duration_ms, cost_usd, input tokens, output tokens, attempt_count,
#  images_sent, [score, ...], {any other field}?]; a score is [label, correct (1/0/null), confidence, brier, {overrides}?]
RESULT_ROW = ('status', 'error', 'duration_ms', 'cost_usd', 'tokens', 'attempt_count', 'images_sent', 'scores')
SCORE_DERIVED = {'question_id': 'id', 'type': 'type', 'gold': 'gold'}
SCORE_PACKED = {'label', 'correct', 'confidence', 'brier'}
SCORE_DROPPED = {'log_loss', 'probabilities'}
RUN_METRICS_DROPPED = ('risk_coverage', 'confusion', 'slices', 'reliability')
RUN_CONFIG_DROPPED = ('selected_case_ids',)


def _rounded(value, places):
    return round(value, places) if isinstance(value, float) else value


def _cut(value, places):
    """Truncate toward zero: a confidence never crosses a tenth, so the viewer's calibration bins stay exact."""
    return math.floor(value * 10 ** places) / 10 ** places if isinstance(value, float) else value


def _pack_score(score, question):
    options = list(question.get('options') or {})
    label = score.get('label')
    ref = options.index(label) if isinstance(label, str) and label in options else None if label is None else {'v': label}
    correct = score.get('correct')
    row = [ref, None if correct is None else int(bool(correct)), _cut(score.get('confidence'), 6),
           _rounded(score.get('brier'), 6)]
    extra = {k: score[k] for k, q in SCORE_DERIVED.items() if k in score and score[k] != question.get(q)}
    extra.update({k: v for k, v in score.items() if k not in SCORE_DERIVED and k not in SCORE_PACKED | SCORE_DROPPED})
    return row + [extra] if extra else row


def _pack_result(record, index, case):
    tokens = record.get('tokens')
    questions = case.get('questions') or []
    row = [index, 0 if record.get('status') == 'ok' else record.get('status'), record.get('error'),
           _rounded(record.get('duration_ms'), 2),
           record.get('cost_usd'), *((tokens.get('input'), tokens.get('output')) if isinstance(tokens, dict) else (None, None)),
           record.get('attempt_count'), record.get('images_sent'),
           [_pack_score(s, questions[i] if i < len(questions) else {}) for i, s in enumerate(record.get('scores') or [])]]
    extra = {k: v for k, v in record.items() if k not in RESULT_ROW and k not in ('run_id', 'case_id', 'output_text', 'raw_response')}
    if tokens is not None and not isinstance(tokens, dict):
        extra['tokens'] = tokens
    return row + [extra] if extra else row


def _slim_run(run):
    metrics = {k: v for k, v in (run.get('metrics') or {}).items() if k not in RUN_METRICS_DROPPED}
    config = {k: v for k, v in (run.get('config') or {}).items() if k not in RUN_CONFIG_DROPPED}
    return {**run, **({'metrics': metrics} if 'metrics' in run else {}), **({'config': config} if 'config' in run else {})}


def write_viewer(output, site):
    by_case = defaultdict(list)
    for record in output['results']:
        by_case[record['case_id']].append(record)
    directory = site / 'details'
    shutil.rmtree(directory, ignore_errors=True)
    directory.mkdir(exist_ok=True)
    cases = []
    for case in output['cases']:
        detail = {'corpus_sha256': output['corpus_sha256'], 'case': case,
                  'results': by_case[case['id']]}
        body = json.dumps(detail, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        digest = hashlib.sha256(body.encode()).hexdigest()
        name = f'{digest}.json'
        (directory / name).write_text(body, encoding='utf-8', newline='\n')
        cases.append({**{k: v for k, v in case.items() if k not in ('state', 'provenance')},
                      'detail_url': f'details/{name}'})
    position = {case['id']: i for i, case in enumerate(output['cases'])}
    by_run, loose = defaultdict(list), []
    for record in output['results']:
        i = position.get(record['case_id'])
        if i is None:  # a result for a row outside the corpus keeps the keyed form
            loose.append({k: v for k, v in record.items() if k not in ('output_text', 'raw_response')})
        else:
            by_run[record['run_id']].append(_pack_result(record, i, output['cases'][i]))
    index = {**{k: v for k, v in output.items() if k != 'results'}, 'viewer_format': 2, 'cases': cases,
             'runs': [_slim_run(run) for run in output.get('runs', [])],
             'result_runs': [{'run_id': run_id, 'rows': rows} for run_id, rows in by_run.items()], 'results': loose}
    temporary = site / 'viewer.json.tmp'
    temporary.write_text(json.dumps(index, ensure_ascii=False, allow_nan=False, separators=(',', ':')),
                         encoding='utf-8', newline='\n')
    temporary.replace(site / 'viewer.json')
    return index
