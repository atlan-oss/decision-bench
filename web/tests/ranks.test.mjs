import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
globalThis.document = {querySelector: () => null};
const B = await import('../src/lib/bench.js');

/* Rows as [correct, questions]; null = the row was not scored (not run, or image excluded). */
const tasksOf = (count, size) => Array.from({length: count * size}, (_, r) => `T${Math.floor(r / size)}`);
const model = (tasks, right) => tasks.map((_, r) => [right(r) ? 1 : 0, 1]);

test('identical models are not separated', () => {
  const tasks = tasksOf(5, 30), m = model(tasks, r => r % 4 !== 0);
  assert.deepEqual(B.rankSpreads([m, m, m], tasks), [[1, 3], [1, 3], [1, 3]]);
});

test('clearly different models get their own rank', () => {
  const tasks = tasksOf(5, 30);
  const spreads = B.rankSpreads([model(tasks, r => r % 30 !== 0), model(tasks, r => r % 2 === 0), model(tasks, r => r % 30 === 0)], tasks);
  assert.deepEqual(spreads, [[1, 1], [2, 2], [3, 3]]);
});

test('a consistent paired gap separates models whose Wilson intervals overlap', () => {
  const tasks = tasksOf(10, 30);
  const weak = model(tasks, r => r % 20 >= 3);
  const strong = model(tasks, r => r % 20 >= 3 || r % 20 === 1);
  const [k1, k2] = [strong, weak].map(m => m.filter(([c]) => c).length);
  const [w1, w2] = [B.wilson(k1, tasks.length), B.wilson(k2, tasks.length)];
  assert.ok(w1[0] < w2[1], 'the old non-overlap rule would give both models rank 1');
  assert.deepEqual(B.rankSpreads([strong, weak], tasks), [[1, 1], [2, 2]]);
  const gaps = B.rankGaps([strong, weak], tasks), weakVsStrong = gaps[0].get(1), strongVsWeak = gaps[1].get(0);
  assert.equal(weakVsStrong.call, 'behind');
  assert.ok(weakVsStrong.gap < 0 && weakVsStrong.hi < 0);
  assert.deepEqual([weakVsStrong.wins, weakVsStrong.losses, weakVsStrong.rows], [0, 15, 300]);
  assert.equal(strongVsWeak.call, 'ahead');
  assert.deepEqual([strongVsWeak.gap, strongVsWeak.lo, strongVsWeak.hi], [-weakVsStrong.gap, -weakVsStrong.hi, -weakVsStrong.lo]);
});

test('a model with few rows shows its uncertainty instead of taking rank 1', () => {
  const tasks = tasksOf(10, 30), strong = model(tasks, r => r % 20 !== 0);
  const sparse = tasks.map((_, r) => r < 10 ? [r % 5 !== 0 ? 1 : 0, 1] : null);
  assert.deepEqual(B.rankSpreads([strong, sparse], tasks), [[1, 2], [1, 2]]);
});

test('pairs compare only the rows both models were scored on', () => {
  const tasks = tasksOf(6, 30), full = model(tasks, r => r < 150 && r % 5 !== 0);
  const skipsLastTask = full.map((v, r) => r < 150 ? v : null);
  assert.deepEqual(B.rankSpreads([full, skipsLastTask], tasks), [[1, 2], [1, 2]]);
});

test('a pair that shares one row is not separated', () => {
  const tasks = tasksOf(5, 30), strong = model(tasks, () => true);
  const oneRow = tasks.map((_, r) => r === 0 ? [0, 1] : null);
  assert.deepEqual(B.rankSpreads([strong, oneRow], tasks), [[1, 2], [1, 2]]);
  const g = B.rankGaps([strong, oneRow], tasks)[0].get(1);
  assert.deepEqual({call: g.call, gap: g.gap, lo: g.lo, hi: g.hi, rows: g.rows}, {call: 'close', gap: -1, lo: null, hi: null, rows: 1});
});

test('the published leaderboard gives every full run a range', () => {
  B.init(JSON.parse(readFileSync(new URL('../../site/data.json', import.meta.url), 'utf8')), {});
  const ranks = B.ranks(B.RUNS, B.allCases);
  assert.equal(ranks.size, B.RUNS.length);
  for (const [best, worst] of ranks.values()) assert.ok(best >= 1 && best <= worst && worst <= B.RUNS.length);
});

test('a range shows its best and worst place', () => {
  assert.equal(B.rankText([1, 1]), '1st');
  assert.equal(B.rankText([1, 11]), '1st–11th');
  assert.equal(B.rankText([2, 5]), '2nd–5th');
  assert.equal(B.rankText([3, 13]), '3rd–13th');
  assert.equal(B.rankText([11, 22]), '11th–22nd');
  assert.equal(B.rankText(undefined), '—');
});

test('a gap reads the same from both models and never goes past either rank range', () => {
  const ranks = B.ranks(B.RUNS, B.allCases), flip = {ahead: 'behind', behind: 'ahead', close: 'close'};
  for (const r of B.RUNS) {
    const gaps = B.versus(B.RUNS, B.allCases, r.id), [best, worst] = ranks.get(r.id);
    assert.equal(gaps.size, B.RUNS.length - 1);
    for (const [id, g] of gaps) {
      const back = B.versus(B.RUNS, B.allCases, id).get(r.id);
      assert.equal(back.call, flip[g.call]);
      assert.deepEqual([back.wins, back.losses], [g.losses, g.wins]);
      assert.ok(g.wins + g.losses <= g.rows);
      assert.ok(Math.abs(back.gap + g.gap) < 1e-12 && g.lo <= g.gap && g.gap <= g.hi && g.rows > 0);
    }
    assert.ok(1 + [...gaps.values()].filter(g => g.call === 'ahead').length <= best);
    assert.ok(B.RUNS.length - [...gaps.values()].filter(g => g.call === 'behind').length >= worst);
  }
});

test('Compare draws only its pair and gets the same answer as the leaderboard', () => {
  const [a, b, c] = B.RUNS;
  for (const [x, y] of [[a, b], [b, a], [a, c]]) assert.deepEqual(B.pairGap(B.RUNS, B.allCases, x.id, y.id), B.versus(B.RUNS, B.allCases, y.id).get(x.id));
});

/* Index rows are [correct, questions, confidence]. */
const sure = (right, confidence) => [right ? 1 : 0, 1, confidence];

test('with one confidence for every answer the index is the accuracy', () => {
  assert.equal(B.decisionIndex([sure(true, .8), sure(false, .8), sure(true, .8), sure(true, .8)]), .75);
  assert.equal(B.decisionIndex([[1, 1], [0, 1]]), .5);
  assert.equal(B.decisionIndex([null, null]), null);
});

test('a wrong answer costs more when the model was sure of it', () => {
  const wrongWhenUnsure = [sure(true, .9), sure(true, .8), sure(true, .7), sure(false, .2)];
  const wrongWhenSure = [sure(false, .9), sure(true, .8), sure(true, .7), sure(true, .2)];
  assert.equal(B.decisionIndex(wrongWhenUnsure), (1 + 1 + 1 + .75) / 4);
  assert.equal(B.decisionIndex(wrongWhenSure), (0 + 1 / 2 + 2 / 3 + .75) / 4);
});

test('answers with the same confidence share the accuracy of their block', () => {
  const rows = [sure(true, 1), sure(false, 1), sure(true, .5)];
  assert.equal(B.decisionIndex(rows), B.decisionIndex([rows[1], rows[0], rows[2]]));
  assert.equal(B.decisionIndex(rows), (1 / 2 + 1 / 2 + 2 / 3) / 3);
});

test('no answer counts as the least sure', () => {
  assert.equal(B.decisionIndex([sure(true, .9), sure(false, undefined)]), B.decisionIndex([sure(true, .9), sure(false, 0)]));
});

test('the rank separates two models of equal accuracy when only one is wrong where it is sure', () => {
  const tasks = tasksOf(10, 30);
  const careful = tasks.map((_, r) => sure(r % 10 !== 0, r % 10 === 0 ? .3 : .9));
  const rash = tasks.map((_, r) => sure(r % 10 !== 0, r % 10 === 0 ? .99 : .9));
  assert.deepEqual(B.rankSpreads([rash, careful], tasks), [[2, 2], [1, 1]]);
  assert.equal(B.rankGaps([rash, careful], tasks)[0].get(1).call, 'ahead');
});

test('position is the order by index, and an equal index shares a position', () => {
  const ms = [{questions: 10, index: .9}, {questions: 10, index: .8}, {questions: 10, index: .9}, {questions: 0, index: null}];
  assert.deepEqual(ms.map(m => B.positionOf(m, ms)), [1, 3, 1, null]);
});

test('the published board is in index order and its first model has a range from 1st', () => {
  const first = B.RUNS[0], index = r => B.subsetMetrics(r, B.allCases).index;
  for (const r of B.RUNS) assert.ok(index(r) > 0 && index(r) <= index(first));
  assert.ok(index(first) >= B.subsetMetrics(first, B.allCases).accuracy, 'the best model is more often right where it is sure');
  assert.equal(B.ranks(B.RUNS, B.allCases).get(first.id)[0], 1);
});

test('the rows in dispute are the list in the site data', () => {
  const data = JSON.parse(readFileSync(new URL('../../site/data.json', import.meta.url), 'utf8'));
  assert.ok(data.disputed_rows.length > 0);
  assert.deepEqual(B.allCases.filter(B.disputed).map(c => c.id).sort(), [...data.disputed_rows].sort());
  B.init({...data, disputed_rows: undefined}, {});
  assert.equal(B.allCases.some(B.disputed), false);
  B.init(data, {});
});

test('rows in dispute count for accuracy and not for the index or the rank', () => {
  const out = B.allCases.filter(B.disputed), kept = B.allCases.filter(c => !B.disputed(c)), [a, b] = B.RUNS;
  assert.equal(B.subsetMetrics(a, out).index, null);
  assert.equal(B.subsetMetrics(a, out).questions, out.length);
  assert.equal(B.subsetMetrics(a, B.allCases).index, B.subsetMetrics(a, kept).index);
  assert.equal(B.versus(B.RUNS, B.allCases, a.id).get(b.id).rows, kept.filter(c => B.result(a.id, c.id) && B.result(b.id, c.id)).length);
});

test('the index in the generated leaderboard files is the index on the site', () => {
  const data = JSON.parse(readFileSync(new URL('../../site/data.json', import.meta.url), 'utf8'));
  B.init(data, {});
  const runs = [...B.RUNS, ...B.PARTIAL];
  assert.equal(data.leaderboard.length, runs.length);
  for (const entry of data.leaderboard) {
    const site = B.subsetMetrics(runs.find(r => B.keyOf(r) === entry.model_id), B.allCases).index;
    assert.ok(Math.abs(entry.index - site) < 1e-9, `${entry.model_id}: ${entry.index} in the file, ${site} on the site`);
  }
});
