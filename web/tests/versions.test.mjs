import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
globalThis.document = {querySelector: () => null};
const B = await import('../src/lib/bench.js');

const published = JSON.parse(readFileSync(new URL('../../site/data.json', import.meta.url), 'utf8'));
const MOBIUS = ['mobius-1', 'mobius-1-fp8-modal', 'mobius-1-int4-modal'], keys = runs => runs.map(B.keyOf);

test('a model with several versions takes one place in the lists and ranks', () => {
  B.init(published, {});
  assert.deepEqual(keys(B.LISTED).filter(k => k.startsWith('mobius-1')), ['mobius-1']);
  assert.equal(B.RUNS.filter(r => MOBIUS.includes(B.keyOf(r))).length, 3, 'every version keeps its own run');
  assert.equal(B.defaultRankViews()[0].runs.length, B.LISTED.length);
});

test('every version finds the others, the main one first', () => {
  B.init(published, {});
  for (const k of MOBIUS) assert.deepEqual(keys(B.versionsOf(k)), MOBIUS);
  assert.deepEqual(B.versionsOf('gemini-decision-2'), []);
});

test('a version stays listed when its main entry has no full run', () => {
  B.init({...published, runs: published.runs.filter(r => B.keyOf(r) !== 'mobius-1')}, {});
  assert.deepEqual(keys(B.LISTED).filter(k => k.startsWith('mobius-1')), MOBIUS.slice(1));
});
