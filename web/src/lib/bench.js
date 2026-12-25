/* The benchmark as the site sees it: data.json (schema 2, from `python3 -m decision_bench report`) and datasets.json,
   indexed once at load. Everything here is read-only after init(), so pages call these helpers directly. */
import {slug, human, clip} from './format.js';
import {TASK_COPY} from './names.js';
import {imageInputExclusion} from './eligibility.js';

export let data = null;
export let allCases = [];
export let caseMap = new Map();
export let RUNS = [], PARTIAL = [], DATASETS = [];
export let MODELS = {}, ORDER = [];
let recordMap = new Map(), rowsByTask = new Map(), dsByRow = new Map(), CAT_ORDER = [], TASK_ORDER = [];
const statCache = new Map(), metricCache = new Map(), rankCache = new Map();

export const man = () => data?.manifest || {};
export const REPO = (document.querySelector('meta[name="repo"]')?.content || '').replace(/\/+$/, '');
export const repoOk = () => REPO && !REPO.includes('OWNER');
export const HUGGING_FACE_DATASET = document.querySelector('meta[name="huggingface-dataset"]')?.content || '';
export const gh = path => `${REPO}/blob/main/${path}`;
export const ghIssue = (template, params = {}) => `${REPO}/issues/new?template=${template}${Object.entries(params).map(([k, v]) => `&${k}=${encodeURIComponent(v)}`).join('')}`;

/* ---------- Models: label, colour, vendor logo and interface come from data.json models[] ---------- */
const IFACE = {'openai-compatible': 'API', 'openrouter-decisions': 'API', typesafe: 'API', djev: 'API', sarvam: 'API', sage: 'API', tev1: 'API', laya: 'API', 'claude-cli': 'Claude Code CLI', 'codex-cli': 'Codex CLI'};
const PALETTE = ['#2563eb', '#7c3aed', '#0f766e', '#d97706', '#db2777', '#0891b2', '#65a30d', '#c2410c', '#6d28d9', '#475569'];
function registerModel(m, configured) {
  if (!m?.id || MODELS[m.id]) return;
  const hash = [...m.id].reduce((n, c) => (n * 31 + c.charCodeAt(0)) >>> 0, 0), vendor = m.vendor || '', logo = data?.logos?.[vendor];
  MODELS[m.id] = {id: m.id, name: m.label || m.id, short: m.short_label || m.label || m.id, vendor, iface: IFACE[m.provider] || m.provider || '', provider: m.provider, color: m.color || PALETTE[hash % PALETTE.length], logo: logo ? `assets/logos/${logo}.png` : null, vision: !!m.vision, configured, api_model: m.api_model, request: m.request, pricing: m.pricing, vendorRun: m.vendor_run || null};
  ORDER.push(m.id);
}
export const keyOf = r => r.model_id || r.model?.id || r.config?.model_id;
export const M = k => MODELS[k] || {id: k, name: k, short: k, iface: '', vendor: '', color: 'var(--muted-foreground)', logo: null};
export const ident = r => M(keyOf(r));
export const fullName = k => M(k).iface && M(k).iface !== 'API' ? `${M(k).name} · ${M(k).iface}` : M(k).name;
export const runName = r => fullName(keyOf(r));
export const runColor = r => ident(r).color;
export const byOrder = (a, b) => ORDER.indexOf(keyOf(a)) - ORDER.indexOf(keyOf(b));
export const unevaluated = () => ORDER.filter(k => MODELS[k].configured && !RUNS.some(r => keyOf(r) === k) && !PARTIAL.some(r => keyOf(r) === k));

/* ---------- Runs: completed runs on the current corpus, one per model ---------- */
function collectRuns() {
  const by = new Map();
  for (const r of data.runs || []) {
    if (r.config?.corpus_sha256 !== data.corpus_sha256 || r.current_corpus === false) continue;
    if (!String(r.status || '').startsWith('completed')) continue;
    const k = keyOf(r), o = by.get(k);
    if (!o || r.metrics.cases > o.metrics.cases || (r.metrics.cases === o.metrics.cases && String(r.completed_at || '') > String(o.completed_at || ''))) by.set(k, r);
  }
  const all = [...by.values()].sort(byOrder);
  RUNS = all.filter(r => r.coverage?.full !== false);
  PARTIAL = all.filter(r => r.coverage?.full === false);
}
export const hasResults = () => RUNS.length > 0;
export const rawResult = (runId, caseId) => recordMap.get(`${runId}:${caseId}`);
export const exclusionReason = (runId, caseId) => imageInputExclusion(caseMap.get(caseId), rawResult(runId, caseId));
export const result = (runId, caseId) => exclusionReason(runId, caseId) ? undefined : rawResult(runId, caseId);
export const okOf = v => !!v && v.scores.length > 0 && v.scores.every(s => s.correct);
export const answered = v => !!v && v.scores.some(s => s.label != null);
export const answerOf = v => !v ? 'Not run' : !answered(v) ? (v.status === 'ok' ? 'Abstained' : 'No valid answer') : v.scores.map(s => human(s.label)).join(', ');

/* ---------- Corpus vocabulary: use case › task › row ---------- */
export const catKey = c => c.category;
export const taskInfo = t => man().tasks?.[t] || {};
export const taskRows = t => rowsByTask.get(t) || [];
export const taskName = t => TASK_COPY[t]?.[0] || taskInfo(t).name || taskRows(t)[0]?.task_name || t;
/* The exact question the model is asked; taskBlurb says in plain words what the task is, taskPicks what it chooses between. */
export const taskAsk = t => taskInfo(t).ask || taskRows(t)[0]?.questions[0].ask || '';
export const taskBlurb = t => TASK_COPY[t]?.[1] || taskAsk(t);
export const taskPicks = t => TASK_COPY[t]?.[2] || '';
export const taskCat = t => taskInfo(t).category || taskRows(t)[0]?.category;
export const isImageTask = t => (taskInfo(t).modality || (taskRows(t).some(c => c.assets?.length) ? 'image' : 'text')) !== 'text';
export const caseTitle = c => c.title || c.id;
export const optionOrder = q => q.option_order?.length ? q.option_order : Object.keys(q.options);
/* Option keys that come from the record (tool names, file paths, hashes) are shown verbatim; fixed labels are humanised. */
export const optLabel = (t, k) => k == null ? 'no answer' : taskInfo(t).per_row_options ? String(k) : human(k);
export const taskOptions = t => { const q = taskRows(t)[0]?.questions[0]; return q ? optionOrder(q) : []; };
export const origLabel = v => v == null ? 'none' : Array.isArray(v) ? (v.length ? v.map(x => typeof x === 'object' ? JSON.stringify(x) : String(x)).join(', ') : 'none') : typeof v === 'object' ? JSON.stringify(v) : String(v);
export const categoryOrder = () => CAT_ORDER;
export const taskOrder = () => TASK_ORDER;
export function catInfo(k) { const m = man().categories?.[k], c = allCases.find(x => catKey(x) === k); return {name: m?.name || c?.category_name || k, description: m?.description || ''}; }
export function rowsInOrder() { const co = CAT_ORDER, to = TASK_ORDER; return allCases.map((c, i) => [c, i]).sort(([a, i], [b, j]) => co.indexOf(catKey(a)) - co.indexOf(catKey(b)) || to.indexOf(a.task) - to.indexOf(b.task) || i - j).map(([c]) => c); }
/* An option as the reader sees it: a letter key with its text, anything else humanised. */
export const optText = (c, k) => { const q = c.questions[0]; return String(k).length <= 2 && q.options?.[k] ? `${k}: ${clip(String(q.options[k]), 42)}` : human(k); };
export const goldText = c => optText(c, c.questions[0].gold);
export const assetUrl = a => String(a.path || '').replace(/^data\/assets\//, 'assets/rows/');

/* ---------- Datasets: datasets.json when present, else derived from the rows' source fields ---------- */
const normName = s => String(s || '').toLowerCase().replace(/\s+/g, ' ').trim();
const normUrl = u => String(u || '').toLowerCase().replace(/^https?:\/\/(www\.)?/, '').replace(/\/+$/, '');
function indexDatasets(doc) {
  DATASETS = (doc?.datasets || []).map(d => ({...d, id: d.id || slug(d.name), tasks: [...(d.tasks || [])], rows: [], derived: false}));
  const byId = new Map(DATASETS.map(d => [d.id, d])), byName = new Map(DATASETS.map(d => [normName(d.name), d])), byHome = new Map(DATASETS.filter(d => d.homepage).map(d => [normUrl(d.homepage), d]));
  dsByRow = new Map();
  for (const c of allCases) {
    const s = c.source; if (!s) continue;
    let d = byId.get(s.dataset_id) || byName.get(normName(s.dataset)) || byHome.get(normUrl(s.url));
    if (!d) { const id = s.dataset_id || slug(s.dataset) || 'unknown'; d = {id, name: s.dataset || id, homepage: s.url, license: s.license, labelled_by: s.labelled_by, citation: s.citation, tasks: [], rows: [], derived: true}; DATASETS.push(d); byId.set(id, d); byName.set(normName(d.name), d); }
    d.rows.push(c); dsByRow.set(c.id, d);
  }
  for (const d of DATASETS) for (const c of d.rows) if (!d.tasks.includes(c.task)) d.tasks.push(c.task);
  for (const d of DATASETS) d.tasks.sort((a, b) => TASK_ORDER.indexOf(a) - TASK_ORDER.indexOf(b));
  DATASETS.sort((a, b) => TASK_ORDER.indexOf(a.tasks[0]) - TASK_ORDER.indexOf(b.tasks[0]));
}
export const dsOf = c => dsByRow.get(c.id) || null;
export const datasetsOfTask = t => [...new Set(taskRows(t).map(dsOf).filter(Boolean))];

/* ---------- Metrics recomputed in the browser for any subset of rows (a use case, a task, a modality) ---------- */
export function wilson(k, n, z = 1.96) { if (!n) return null; const p = k / n, d = 1 + z * z / n, c = (p + z * z / (2 * n)) / d, h = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d; return [Math.max(0, c - h), Math.min(1, c + h)]; }
function quantile(vals, q) { const a = vals.filter(v => v != null).sort((x, y) => x - y); if (!a.length) return null; const i = (a.length - 1) * q, lo = Math.floor(i), hi = Math.ceil(i); return a[lo] + (a[hi] - a[lo]) * (i - lo); }
export const meanOf = a => { const b = a.filter(v => v != null); return b.length ? b.reduce((x, y) => x + y, 0) / b.length : null; };
export function subsetMetrics(run, cases) {
  const key = `${run.id}|${cases.length}|${cases[0]?.id}|${cases.at(-1)?.id}`;
  if (metricCache.has(key)) return metricCache.get(key);
  const recs = cases.map(c => result(run.id, c.id)).filter(Boolean);
  const scores = recs.flatMap(r => r.scores), n = scores.length, correct = scores.filter(s => s.correct).length;
  const index = decisionIndex(cases.filter(c => !disputed(c)).map(c => rowScore(result(run.id, c.id))));
  const known = recs.map(r => r.cost_usd).filter(v => v != null);
  const bins = []; for (let i = 0; i < 10; i++) bins.push({lo: i / 10, hi: (i + 1) / 10, count: 0, conf: 0, acc: 0});
  for (const s of scores) { if (s.confidence == null) continue; const b = bins[Math.min(9, Math.floor(s.confidence * 10))]; b.count++; b.conf += s.confidence; b.acc += s.correct ? 1 : 0; }
  const withConf = scores.filter(s => s.confidence != null).length;
  const ece = withConf ? bins.reduce((e, b) => b.count ? e + b.count / withConf * Math.abs(b.acc / b.count - b.conf / b.count) : e, 0) : null;
  const m = {excluded: cases.filter(c => exclusionReason(run.id, c.id)).length, cases: recs.length, questions: n, correct, accuracy: n ? correct / n : null, index, wilson: wilson(correct, n),
    errors: recs.filter(r => r.status !== 'ok').length, highConfErrors: scores.filter(s => !s.correct && (s.confidence || 0) >= .9).length,
    latency: {p50: quantile(recs.map(r => r.duration_ms), .5), p95: quantile(recs.map(r => r.duration_ms), .95)},
    costPer1k: known.length ? known.reduce((x, y) => x + y, 0) / known.length * 1000 : null, costCoverage: recs.length ? known.length / recs.length : null,
    tokensIn: meanOf(recs.map(r => r.tokens?.input)), tokensOut: meanOf(recs.map(r => r.tokens?.output)),
    brier: meanOf(scores.map(s => s.brier)), ece,
    bins: bins.map(b => ({...b, confidence: b.count ? b.conf / b.count : null, accuracy: b.count ? b.acc / b.count : null}))};
  metricCache.set(key, m); return m;
}
export const macroF1 = (run, tasks) => meanOf(tasks.map(t => {
  const rows = taskRows(t).map(c => result(run.id, c.id)).filter(Boolean).flatMap(r => r.scores); if (!rows.length) return null;
  const labels = new Set(rows.flatMap(s => [s.gold, s.label].filter(x => x != null)));
  return meanOf([...labels].map(l => { const tp = rows.filter(s => s.gold === l && s.label === l).length, fp = rows.filter(s => s.gold !== l && s.label === l).length, fn = rows.filter(s => s.gold === l && s.label !== l).length; return 2 * tp + fp + fn ? 2 * tp / (2 * tp + fp + fn) : 0; }));
}));
/* Fit verdict: the plain answer to "can I use this model for this task?" */
export function verdict(m) { if (!m || m.accuracy == null || !m.questions) return {k: 'na', t: m?.excluded ? 'Not evaluated' : 'Not run'}; const [lo] = m.wilson; if (m.accuracy >= .9 && lo >= .85) return {k: 'ok', t: 'Fits'}; if (m.accuracy >= .8) return {k: 'risk', t: 'Risky'}; return {k: 'no', t: 'Not fit'}; }
/* The decision index. The model answers only the share of rows it is most sure of, and the index is its accuracy
   averaged over every share, from its one surest answer to all of them: a wrong answer costs most when the model was
   sure of it. Only the order of the confidences counts, not their size. A row is [correct, questions, confidence], no
   confidence being the least sure; rows with the same confidence share their block's accuracy, so with one confidence
   for every row the index is the accuracy. Null when no row is scored. */
export function decisionIndex(rows) {
  const scored = rows.filter(Boolean), area = areaOf(blocksOf(scored), scored.map(r => r[0]), scored.map(r => r[1]));
  return Number.isNaN(area) ? null : area;
}
const rowScore = v => v?.scores.length ? [v.scores.filter(s => s.correct).length, v.scores.length, meanOf(v.scores.map(s => s.label == null ? 0 : s.confidence ?? 0))] : null;
/* The positions of the rows, surest first, grouped where the confidence is the same. */
function blocksOf(rows) {
  const sureness = i => rows[i][2] ?? 0, blocks = [];
  for (const i of rows.map((_, i) => i).sort((a, b) => sureness(b) - sureness(a))) {
    if (blocks.length && sureness(blocks.at(-1)[0]) === sureness(i)) blocks.at(-1).push(i);
    else blocks.push([i]);
  }
  return blocks;
}
/* The index of one model's rows, each counted weights[position] times (once with no weights). NaN with no rows. */
function areaOf(blocks, correct, questions, weights) {
  let seen = 0, right = 0, area = 0;
  for (const block of blocks) {
    let asked = 0, hit = 0;
    for (const i of block) { const times = weights ? weights[i] : 1; asked += times * questions[i]; hit += times * correct[i]; }
    for (let j = 1; j <= asked; j++) area += (right + j * hit / asked) / (seen + j);
    seen += asked;
    right += hit;
  }
  return area / seen;
}
const RANK_DRAWS = 1000, RANK_SEED = 1;
/* 95% rank range per model after Mogstad et al., "Inference for Ranks", on the decision index; method in
   docs/protocol.md. models[i][row] is [correct, questions, confidence] or null. */
export const rankSpreads = (models, tasks) => rankStats(models, tasks).spreads;
export const rankGaps = (models, tasks) => rankStats(models, tasks).gaps;
/* The rank ranges, and for each model i its gap to every other model j on the rows both were scored on: gaps[i].get(j)
   is {gap: index of j minus i, lo, hi, rows, wins, losses, call}: wins and losses count the rows j did better or
   worse on than i, and call is 'ahead', 'behind' or 'close' for j against i. With focus (a set of model indices), only
   the pairs that involve a focus model are drawn, so only those models' ranges and their gaps to each other are
   complete. The draws do not depend on the pairs, so those numbers equal the full run's. */
function rankStats(models, tasks, focus = null) {
  const modelCount = models.length, byTask = new Map(), sets = new Map(), pairs = [];
  for (const [r, t] of tasks.entries()) {
    if (!byTask.has(t)) byTask.set(t, []);
    byTask.get(t).push(r);
  }
  const sumsOn = (rows, i) => {
    const key = rows.join();
    if (!sets.has(key)) sets.set(key, {rows: Int32Array.from(rows), sums: new Map()});
    const set = sets.get(key);
    if (!set.sums.has(i)) set.sums.set(i, {correct: rows.map(r => models[i][r][0]), questions: rows.map(r => models[i][r][1]), blocks: blocksOf(rows.map(r => models[i][r])), index: NaN});
    return set.sums.get(i);
  };
  for (let i = 0; i < modelCount; i++) for (let j = i + 1; j < modelCount; j++) {
    if (focus && !focus.has(i) && !focus.has(j)) continue;
    const rows = [...tasks.keys()].filter(r => models[i][r] && models[j][r]);
    if (!rows.length) continue;
    let iWins = 0, jWins = 0;  /* rows one model scored better on than the other */
    for (const r of rows) { const s = models[i][r][0] / models[i][r][1] - models[j][r][0] / models[j][r][1]; if (s > 0) iWins++; else if (s < 0) jWins++; }
    pairs.push({a: sumsOn(rows, i), b: sumsOn(rows, j), i, j, rows: rows.length, iWins, jWins, boot: new Float64Array(RANK_DRAWS)});
  }
  const resum = weights => {
    for (const {rows, sums} of sets.values()) {
      const drawn = rows.map(r => weights[r]);
      for (const m of sums.values()) m.index = areaOf(m.blocks, m.correct, m.questions, drawn);
    }
  };
  /* A draw that leaves out every shared row has no index: it keeps the gap of the full rows. */
  const diff = p => Number.isNaN(p.a.index) ? p.d : p.a.index - p.b.index;
  const random = mulberry32(RANK_SEED), weights = new Int32Array(tasks.length);
  weights.fill(1);
  resum(weights);
  for (const p of pairs) p.d = diff(p);
  for (let b = 0; b < RANK_DRAWS; b++) {
    weights.fill(0);
    for (const g of byTask.values()) for (let k = 0; k < g.length; k++) weights[g[Math.floor(random() * g.length)]]++;
    resum(weights);
    for (const p of pairs) p.boot[b] = diff(p);
  }
  for (const p of pairs) p.se = sd(p.boot);
  const crit = models.map((_, i) => {
    const maxT = new Float64Array(RANK_DRAWS);
    for (const p of pairs) if ((p.i === i || p.j === i) && p.se > 0) for (let b = 0; b < RANK_DRAWS; b++) maxT[b] = Math.max(maxT[b], Math.abs(p.boot[b] - p.d) / p.se);
    return quantile([...maxT], .95);
  });
  /* +1: model i is reliably ahead of the other, -1: reliably behind, 0: too close to call, at margin c. */
  const side = (p, i, c) => { const ahead = p.i === i ? p.d : -p.d; return !(p.se > 0) ? 0 : ahead - c * p.se > 0 ? 1 : ahead + c * p.se < 0 ? -1 : 0; };
  const spreads = models.map((_, i) => {
    let best = 1, worst = modelCount;
    for (const p of pairs) if (p.i === i || p.j === i) { const s = side(p, i, crit[i]); if (s > 0) worst--; else if (s < 0) best++; }
    return [best, worst];
  });
  /* A pair's gap takes the larger of its two models' margins, so it never calls a gap that either model's rank range
     does not; B against A is A against B flipped. With no spread across the draws (one shared row, say) the interval
     cannot be estimated: lo and hi are null and the pair stays too close, as in the ranges. */
  const gaps = models.map(() => new Map());
  for (const p of pairs) {
    const c = Math.max(crit[p.i], crit[p.j]), s = side(p, p.i, c), spread = p.se > 0;
    const g = {gap: nz(-p.d), lo: spread ? nz(-p.d - c * p.se) : null, hi: spread ? nz(-p.d + c * p.se) : null, rows: p.rows, wins: p.jWins, losses: p.iWins, call: s > 0 ? 'behind' : s < 0 ? 'ahead' : 'close'};
    gaps[p.i].set(p.j, g);
    gaps[p.j].set(p.i, flipGap(g));
  }
  return {spreads, gaps};
}
const FLIP = {ahead: 'behind', behind: 'ahead', close: 'close'};
/* x + 0 turns -0 into 0: JSON cannot hold -0, so the gaps stored in viewer.json (see defaultRankViews) would
   otherwise come back with a tie's sign flipped. pp() shows both as +0.0. */
const nz = x => x + 0;
const flipGap = g => ({...g, gap: nz(-g.gap), lo: g.hi == null ? null : nz(-g.hi), hi: g.lo == null ? null : nz(-g.lo), wins: g.losses, losses: g.wins, call: FLIP[g.call]});
/* How a gap reads on the site: the cell word, the full verdict, and its colour. */
export const CALLS = {ahead: {word: 'Ahead', long: 'Reliably ahead', tone: 'text-good'}, behind: {word: 'Behind', long: 'Reliably behind', tone: 'text-bad'}, close: {word: 'Too close', long: 'Too close to call', tone: 'text-foreground'}};
function sd(values) {
  const mean = values.reduce((x, y) => x + y, 0) / values.length;
  return Math.sqrt(values.reduce((x, y) => x + (y - mean) ** 2, 0) / (values.length - 1));
}
function mulberry32(seed) {
  return () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const scoreOn = (run, c) => disputed(c) ? null : rowScore(result(run.id, c.id));
/* Rank spreads and pairwise gaps for the runs with scored rows in this view, keyed by run id. */
function rankView(runs, cases) {
  const scored = evaluated(runs, cases);
  const key = `${scored.map(r => r.id).join()}|${cases.length}|${cases[0]?.id}|${cases.at(-1)?.id}`;
  if (rankCache.has(key)) return rankCache.get(key);
  const {spreads, gaps} = rankStats(scored.map(r => cases.map(c => scoreOn(r, c))), cases.map(c => c.task));
  const out = {ranks: new Map(scored.map((r, i) => [r.id, spreads[i]])),
    gaps: new Map(scored.map((r, i) => [r.id, new Map([...gaps[i]].map(([j, g]) => [scored[j].id, g]))]))};
  rankCache.set(key, out);
  return out;
}
export const ranks = (runs, cases) => rankView(runs, cases).ranks;
/* The default leaderboard's ranks and gaps are the same for every visitor, so the build draws them once
   (scripts/build-ranks.mjs) and viewer.json carries them as rank_views. A view is its cache key, its run ids, each
   run's [best, worst] and, for each pair i < j, [i, j, gap, lo, hi, rows, wins, losses, call] as gaps[i].get(j) holds
   it; gaps[j].get(i) is that flipped. Any other view, or a viewer.json without them, is drawn in the browser. */
const CALL_CODES = ['ahead', 'behind', 'close'];
export function defaultRankViews() {
  const cases = rowsInOrder();
  rankView(evaluated(RUNS, cases), cases);
  return [...rankCache].map(([key, {ranks, gaps}]) => {
    const ids = [...ranks.keys()], at = new Map(ids.map((id, i) => [id, i])), pairs = [];
    ids.forEach((a, i) => { for (const [b, g] of gaps.get(a)) if (at.get(b) > i) pairs.push([i, at.get(b), g.gap, g.lo, g.hi, g.rows, g.wins, g.losses, CALL_CODES.indexOf(g.call)]); });
    return {key, runs: ids, spreads: [...ranks.values()], pairs};
  });
}
function seedRankViews(views) {
  for (const {key, runs, spreads, pairs} of views || []) {
    const gaps = runs.map(() => new Map());
    for (const [i, j, gap, lo, hi, rows, wins, losses, call] of pairs) {
      const g = {gap, lo, hi, rows, wins, losses, call: CALL_CODES[call]};
      gaps[i].set(j, g);
      gaps[j].set(i, flipGap(g));
    }
    rankCache.set(key, {ranks: new Map(runs.map((id, i) => [id, spreads[i]])),
      gaps: new Map(runs.map((id, i) => [id, new Map([...gaps[i]].map(([j, g]) => [runs[j], g]))]))});
  }
}
/* Every other run's gap to the reference run, keyed by run id; empty when the reference has no scored rows here. */
export const versus = (runs, cases, refId) => rankView(runs, cases).gaps.get(refId) || new Map();
/* Run a against run b, the same as versus(runs, cases, b).get(a), drawing only the pairs that involve a or b. */
export function pairGap(runs, cases, a, b) {
  const scored = evaluated(runs, cases), ia = scored.findIndex(r => r.id === a), ib = scored.findIndex(r => r.id === b);
  if (ia < 0 || ib < 0) return null;
  return rankStats(scored.map(r => cases.map(c => scoreOn(r, c))), cases.map(c => c.task), new Set([ia, ib])).gaps[ib].get(ia) || null;
}
export const positionOf = (m, ms) => m.questions ? 1 + ms.filter(o => o.index > m.index).length : null;
const ordinal = n => `${n}${n % 100 >= 11 && n % 100 <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th'}`;
export const rankText = s => !s ? '—' : s[0] === s[1] ? ordinal(s[0]) : `${ordinal(s[0])}–${ordinal(s[1])}`;
export function bestOn(t) { const rows = taskRows(t); return RUNS.map(r => [r, subsetMetrics(r, rows)]).filter(([, m]) => m.questions).sort(([, a], [, b]) => b.accuracy - a.accuracy)[0] || null; }
export const evaluated = (rs, cases) => rs.filter(r => subsetMetrics(r, cases).questions > 0);

/* ---------- Compare: a few models side by side, row by row ---------- */
export const MAX_PICKS = 4;
/* The models Compare shows, from ?m=a,b,c, or ?a= and ?b= in older links; the top models fill it up to two. */
export function pickKeys(q, ids) {
  const asked = q.has('m') ? q.get('m').split(',') : [q.get('a'), q.get('b')];
  const keys = [...new Set(asked.filter(k => ids.includes(k)))].slice(0, MAX_PICKS);
  for (const k of ids) { if (keys.length >= 2) break; if (!keys.includes(k)) keys.push(k); }
  return keys;
}
/* Every row all the runs were scored on, with each run's result, whether it was right, and the outcome: every run
   right, every run wrong, or a split. */
export function splits(runs, cases) {
  const out = [];
  for (const c of cases) {
    const vs = runs.map(r => result(r.id, c.id));
    if (vs.some(v => !v)) continue;
    const oks = vs.map(okOf), right = oks.filter(Boolean).length;
    out.push({c, vs, oks, kind: right === oks.length ? 'right' : right ? 'split' : 'wrong'});
  }
  return out;
}

/* ---------- Per-row statistics across evaluated models ---------- */
export function caseStats(c) {
  if (statCache.has(c.id)) return statCache.get(c.id);
  let n = 0, ok = 0; const wrong = {}, picks = {}, dots = [];
  for (const r of RUNS) {
    const v = result(r.id, c.id); if (!v) continue; n++;
    const good = okOf(v), l = v.scores[0]?.label ?? null; picks[l] = (picks[l] || 0) + 1;
    if (good) ok++; else wrong[l] = (wrong[l] || 0) + 1;
    dots.push({k: keyOf(r), ok: good});
  }
  const st = {n, ok, wrong, picks, dots}; statCache.set(c.id, st); return st;
}
/* A row whose key is in dispute: at least nine in ten of the models scored on it give one same answer that is not the
   key. The index and the rank leave these rows out, because a model sure of that answer would lose the most on them;
   accuracy still counts them. With fewer than ten models an agreement says too little, and no row is in dispute. */
const DISPUTE_SHARE = .9, DISPUTE_MODELS = 10;
export function disputed(c) {
  const st = caseStats(c);
  return st.n >= DISPUTE_MODELS && Object.entries(st.wrong).some(([label, n]) => label !== 'null' && n >= DISPUTE_SHARE * st.n);
}

/* viewer.json (viewer_format 2) packs each run's results as positional rows; see decision_bench/viewer.py. Expand
   them to the published result shape, taking question_id, type, gold and the label's text from the row's question. */
export function expandResults(json) {
  const out = [...(json.results || [])];
  for (const {run_id, rows} of json.result_runs || []) for (const [ci, status, error, duration_ms, cost_usd, input, output, attempt_count, images_sent, scores, extra] of rows) {
    const c = json.cases[ci], questions = c.questions || [];
    out.push({run_id, case_id: c.id, status: status === 0 ? 'ok' : status, error, duration_ms, cost_usd, tokens: {input, output}, attempt_count, images_sent,
      scores: scores.map(([ref, correct, confidence, brier, more], i) => {
        const q = questions[i] || {}, options = Object.keys(q.options || {});
        return {question_id: q.id, type: q.type, gold: q.gold, label: typeof ref === 'number' ? options[ref] : ref === null ? null : ref.v,
          correct: correct === null ? null : correct === 1, confidence, brier, ...more};
      }), ...extra});
  }
  return out;
}

export function init(json, datasetsDoc) {
  if (json.result_runs) json = {...json, results: expandResults(json)};
  data = json; MODELS = {}; ORDER = [];
  for (const m of data.models || []) registerModel(m, true);
  for (const r of data.runs || []) registerModel({...(r.model || {}), id: keyOf(r)}, false);
  /* Two evaluated models sharing a short label (e.g. two OpenAI releases both 'Luna API') fall back to their full names. */
  const seen = {}; for (const k of new Set((data.runs || []).map(keyOf))) { const m = MODELS[k]; if (m) (seen[m.short] ||= []).push(m); }
  for (const g of Object.values(seen)) if (g.length > 1) for (const m of g) m.short = m.name;
  allCases = data.cases || []; caseMap = new Map(allCases.map(c => [c.id, c]));
  rowsByTask = new Map(); for (const c of allCases) { if (!rowsByTask.has(c.task)) rowsByTask.set(c.task, []); rowsByTask.get(c.task).push(c); }
  recordMap = new Map((data.results || []).map(r => [`${r.run_id}:${r.case_id}`, r]));
  statCache.clear(); metricCache.clear(); rankCache.clear();
  const cats = man().categories ? Object.keys(man().categories) : [];
  for (const c of allCases) if (!cats.includes(catKey(c))) cats.push(catKey(c));
  CAT_ORDER = cats.filter(k => allCases.some(c => catKey(c) === k));
  const tk = man().tasks ? Object.keys(man().tasks) : [];
  for (const c of allCases) if (!tk.includes(c.task)) tk.push(c.task);
  TASK_ORDER = tk.filter(t => rowsByTask.has(t)).sort((a, b) => CAT_ORDER.indexOf(taskCat(a)) - CAT_ORDER.indexOf(taskCat(b)) || tk.indexOf(a) - tk.indexOf(b));
  collectRuns(); indexDatasets(datasetsDoc);
  /* Stable model order everywhere: the decision index on all rows, then configured-only models. */
  const index = new Map(RUNS.map(r => [keyOf(r), subsetMetrics(r, allCases).index]));
  ORDER.sort((a, b) => (index.get(b) ?? -1) - (index.get(a) ?? -1));
  RUNS.sort(byOrder);
  statCache.clear();  /* the order above read the row statistics; they list the models in the final order */
  /* The dev server always draws, so a stale viewer.json never hides a change to the rank method. */
  if (!import.meta.env?.DEV) seedRankViews(data.rank_views);
}

/* Load a row once, sharing concurrent requests. Mutate indexed objects so existing
   references (task lists, datasets, and review navigation) retain their identity. */
const detailRequests = new Map();
export function loadCaseDetail(c) {
  if (!c?.detail_url || Object.hasOwn(c, 'state')) return Promise.resolve();
  if (detailRequests.has(c.id)) return detailRequests.get(c.id);
  const request = (async () => {
    if (!/^details\/[a-f0-9]{64}\.json$/.test(c.detail_url)) throw Error('Invalid detail reference');
    const res = await fetch(c.detail_url, {signal: AbortSignal.timeout(30000)});
    if (!res.ok) throw Error('Row unavailable');
    const detail = await res.json();
    if (detail.corpus_sha256 !== data.corpus_sha256 || detail.case?.id !== c.id || !Array.isArray(detail.results)) throw Error('Row version mismatch');
    if (detail.results.some(r => r.case_id !== c.id || !rawResult(r.run_id, c.id))) throw Error('Row results mismatch');
    for (const r of detail.results) Object.assign(rawResult(r.run_id, c.id), r);
    Object.assign(c, detail.case);
  })().finally(() => detailRequests.delete(c.id));
  detailRequests.set(c.id, request);
  return request;
}
