/* The leaderboard's default rank ranges and gaps take about a second of bootstrap draws (several on a phone) and
   are the same for every visitor. Draw them here once, with the site's own code, and store them in viewer.json as
   rank_views; init() seeds its cache from them. `python3 -m decision_bench report` rewrites viewer.json without
   them, and the page then draws them itself. */
import {existsSync, readFileSync, renameSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';

const site = fileURLToPath(new URL('../../site/', import.meta.url)), file = join(site, 'viewer.json');
if (!existsSync(file)) { console.log('No viewer.json: rank views skipped'); process.exit(0); }
globalThis.document ??= {querySelector: () => null};
const B = await import('../src/lib/bench.js');
const read = name => existsSync(join(site, name)) ? JSON.parse(readFileSync(join(site, name), 'utf8')) : null;
const {rank_views: _, ...viewer} = read('viewer.json');
B.init(viewer, read('datasets.json'));
const rank_views = B.defaultRankViews();
writeFileSync(`${file}.tmp`, JSON.stringify({...viewer, rank_views}));
renameSync(`${file}.tmp`, file);
console.log(`Stored ${rank_views.length} rank view(s) for ${rank_views[0]?.runs.length ?? 0} models in viewer.json`);
