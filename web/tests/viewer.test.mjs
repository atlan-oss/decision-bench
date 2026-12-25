import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
globalThis.document = {querySelector: () => null};
const B = await import('../src/lib/bench.js');

const read = name => JSON.parse(readFileSync(new URL(`../../site/${name}`, import.meta.url), 'utf8'));

test('the packed viewer results expand to the published results', () => {
  const viewer = read('viewer.json'), full = read('data.json');
  assert.equal(viewer.viewer_format, 2);
  const got = B.expandResults(viewer), want = new Map(full.results.map(r => [`${r.run_id}:${r.case_id}`, r]));
  assert.equal(got.length, full.results.length);
  for (const g of got) {
    const w = want.get(`${g.run_id}:${g.case_id}`);
    assert.ok(w, `${g.run_id}:${g.case_id}`);
    for (const f of ['status', 'error', 'cost_usd', 'attempt_count', 'images_sent']) assert.deepEqual(g[f] ?? null, w[f] ?? null, `${g.case_id} ${f}`);
    assert.deepEqual(g.tokens, {input: w.tokens?.input ?? null, output: w.tokens?.output ?? null});
    assert.ok(Math.abs((g.duration_ms ?? 0) - (w.duration_ms ?? 0)) <= .005 + 1e-9);
    g.scores.forEach((s, i) => {
      const v = w.scores[i];
      for (const f of ['question_id', 'type', 'gold', 'label', 'correct']) assert.deepEqual(s[f] ?? null, v[f] ?? null, `${g.case_id} ${f}`);
      // Confidence is cut to 6 decimals and keeps its calibration bin; the Brier score is rounded to 6 decimals.
      assert.ok(Math.abs((s.confidence ?? 0) - (v.confidence ?? 0)) < 1e-6, `${g.case_id} confidence`);
      if (s.confidence != null) assert.equal(Math.min(9, Math.floor(s.confidence * 10)), Math.min(9, Math.floor(v.confidence * 10)), `${g.case_id} bin`);
      assert.ok(Math.abs((s.brier ?? 0) - (v.brier ?? 0)) <= 5e-7 + 1e-12, `${g.case_id} brier`);
    });
  }
});

test('the stored default rank views equal drawing them in the browser', {skip: !read('viewer.json').rank_views && 'build first'}, () => {
  const viewer = read('viewer.json'), {rank_views, ...bare} = viewer, view = () => {
    const cases = B.rowsInOrder(), runs = B.evaluated(B.LISTED, cases);
    return {ranks: B.ranks(runs, cases), gaps: new Map(runs.map(r => [r.id, B.versus(runs, cases, r.id)]))};
  };
  B.init(viewer, null);
  const seeded = view();
  // Seeding used the stored view: asking for it again drew nothing new.
  assert.deepEqual(B.defaultRankViews(), rank_views);
  B.init(bare, null);
  assert.deepEqual(seeded, view());
});
