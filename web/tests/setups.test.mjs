import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
globalThis.document = {querySelector: () => null};
const B = await import('../src/lib/bench.js');

const published = JSON.parse(readFileSync(new URL('../../site/data.json', import.meta.url), 'utf8'));
const inGroup = new Set(published.models.filter(m => m.id === 'mobius-1' || m.setup_of === 'mobius-1').map(m => m.id));
const MOBIUS = published.runs.map(r => r.model_id || r.model?.id || r.config?.model_id).filter(k => inGroup.has(k)), keys = runs => runs.map(B.keyOf);

test('a model with several setups takes one place in the lists and ranks', () => {
  B.init(published, {});
  assert.deepEqual(keys(B.LISTED).filter(k => k.startsWith('mobius-1')), ['mobius-1']);
  assert.ok(MOBIUS.length > 1);
  assert.equal(B.RUNS.filter(r => inGroup.has(B.keyOf(r))).length, MOBIUS.length, 'every setup keeps its own run');
  assert.equal(B.defaultRankViews()[0].runs.length, B.LISTED.length);
});

test('every setup finds the others, the main one first', () => {
  B.init(published, {});
  for (const k of MOBIUS) {
    assert.equal(keys(B.setupsOf(k))[0], 'mobius-1');
    assert.deepEqual(keys(B.setupsOf(k)).sort(), MOBIUS.slice().sort());
    assert.equal(B.setupsLabel(k), `${MOBIUS.length} setups`);
  }
  assert.deepEqual(B.setupsOf('gemini-decision-2'), []);
  assert.equal(B.setupsLabel('gemini-decision-2'), '');
});

test('a setup stays listed when its main entry has no full run', () => {
  B.init({...published, runs: published.runs.filter(r => B.keyOf(r) !== 'mobius-1')}, {});
  assert.deepEqual(keys(B.LISTED).filter(k => inGroup.has(k)).sort(), MOBIUS.filter(k => k !== 'mobius-1').sort());
});

test('a link that picks a setup shows the row of its model', () => {
  B.init(published, {});
  assert.deepEqual(B.pickRuns(null), B.LISTED);
  assert.deepEqual(keys(B.pickRuns('mobius-1-fp8-modal')), ['mobius-1']);
  assert.deepEqual(keys(B.pickRuns('mobius-1,mobius-1-fp8-modal,gemini-decision-2')).sort(), ['gemini-decision-2', 'mobius-1']);
  assert.deepEqual(B.pickRuns(keys(B.RUNS).join()), B.LISTED);
  assert.deepEqual(B.pickRuns('none'), []);
});

test('only listed models have a place', () => {
  B.init(published, {});
  assert.equal(B.placeOf(B.LISTED[0]), 1);
  assert.equal(B.placeOf(B.RUNS.find(r => B.keyOf(r) === 'mobius-1-fp8-modal')), null);
});

test('Compare gives two listed models the verdict of the leaderboard, and a setup gets one too', () => {
  B.init(published, {});
  const run = k => B.RUNS.find(r => B.keyOf(r) === k), a = run('gpt-6-luna'), b = run('baseten-elephant-1');
  assert.deepEqual(B.pairGap(a, b, B.allCases), B.versus(B.LISTED, B.allCases, b.id).get(a.id));
  assert.equal(B.pairGap(run('mobius-1-fp8-modal'), run('mobius-1'), B.allCases).call, 'close');
});
