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

test('position is the order by accuracy, and equal accuracy shares a position', () => {
  const ms = [{questions: 10, accuracy: .9}, {questions: 10, accuracy: .8}, {questions: 10, accuracy: .9}, {questions: 0, accuracy: null}];
  assert.deepEqual(ms.map(m => B.positionOf(m, ms)), [1, 3, 1, null]);
});

/* Index rows are [decision score, 1]: a fraction, not a count. */
const scored = (tasks, right, confidence) => tasks.map((_, r) => [B.decisionScore({correct: right(r), confidence: confidence(r)}), 1]);

test('a confident mistake scores less than an unsure one, and a right answer never less than a wrong one', () => {
  const s = (correct, confidence) => B.decisionScore({correct, confidence});
  assert.deepEqual([s(true, 1), s(false, 1)], [1, 0]);
  assert.ok(s(false, .99) < s(false, .5) && s(false, .5) < .5);
  assert.ok(s(true, .5) > .5 && s(true, .5) < s(true, .99));
  assert.equal(s(false, null), 0, 'an answer with no probability counts as fully confident');
});

test('a tier is the best model left and every model not reliably behind it', () => {
  const tasks = tasksOf(10, 30), sure = () => .99;
  const best = scored(tasks, r => r % 30 !== 0, sure), mid = scored(tasks, r => r % 2 === 0, sure), low = scored(tasks, r => r % 30 === 0, sure);
  assert.deepEqual(B.rankTiers([best, best, best], tasks), [1, 1, 1]);
  assert.deepEqual(B.rankTiers([low, best, mid, mid], tasks), [3, 1, 2, 2]);
});

test('the same answers with better probabilities take a higher tier', () => {
  const tasks = tasksOf(10, 30), right = r => r % 5 !== 0;
  const calibrated = scored(tasks, right, r => right(r) ? .95 : .55), overconfident = scored(tasks, right, () => .99);
  assert.deepEqual(B.rankTiers([overconfident, calibrated], tasks), [2, 1]);
});

const publishedStandings = () => { const standings = B.standings(B.RUNS, B.allCases); return B.RUNS.map(r => ({...standings.get(r.id), m: B.subsetMetrics(r, B.allCases)})).sort((a, b) => a.place - b.place); };

test('the published leaderboard orders tiers first, then cost × latency inside a tier', () => {
  const rows = publishedStandings(), ranked = rows.filter(r => r.tier != null);
  assert.deepEqual(rows.map(r => r.place), rows.map((_, i) => i + 1));
  assert.equal(ranked[0].tier, 1);
  ranked.slice(1).forEach((row, i) => {
    const prev = ranked[i];
    assert.ok(row.tier >= prev.tier, 'a lower tier never comes first');
    if (row.tier === prev.tier) assert.ok((B.efficiency(prev.m) ?? Infinity) <= (B.efficiency(row.m) ?? Infinity), 'cheaper and faster first; unknown cost last');
  });
  for (const {m} of rows) assert.ok(m.index >= 0 && m.index <= 100);
});

test('a model not scored on every row of the view gets no tier and comes after every ranked model', () => {
  const rows = publishedStandings(), ranked = rows.filter(r => r.tier != null), unranked = rows.filter(r => r.tier == null);
  assert.ok(unranked.length > 0, 'the published board has text-only models');
  assert.ok(ranked.every(r => r.m.excluded === 0) && unranked.every(r => r.m.excluded > 0));
  assert.ok(unranked.every(r => r.place > ranked.length));
});

test('a pair too close for the rank ranges can still be in two tiers', () => {
  const tasks = tasksOf(10, 30), strong = model(tasks, r => r % 20 !== 0), weak = model(tasks, r => r % 20 !== 0 && r % 60 !== 1);
  const others = Array.from({length: 8}, (_, k) => model(tasks, r => (r * 7 + k * 13) % 3 !== 0));
  const models = [strong, weak, ...others], weakVsStrong = B.rankGaps(models, tasks)[0].get(1);
  assert.equal(weakVsStrong.call, 'close', 'the margin for all of a model\'s comparisons does not separate them');
  assert.ok(weakVsStrong.gap + 1.96 * weakVsStrong.se < 0, 'the pair\'s own 95% interval does');
  assert.deepEqual(B.rankTiers(models, tasks).slice(0, 2), [1, 2]);
});

test('the verdict against the best model of tier 1 agrees with the tiers', () => {
  const standings = B.standings(B.RUNS, B.allCases), ranked = B.RUNS.filter(r => standings.get(r.id).tier);
  const index = r => B.subsetMetrics(r, B.allCases).index, lead = ranked.reduce((a, b) => index(b) > index(a) ? b : a);
  const gaps = B.versus(B.RUNS, B.allCases, lead.id, 'index');
  for (const r of ranked) if (r !== lead) assert.equal(B.pairCall(gaps.get(r.id)) === 'behind', standings.get(r.id).tier > 1, B.runName(r));
});
