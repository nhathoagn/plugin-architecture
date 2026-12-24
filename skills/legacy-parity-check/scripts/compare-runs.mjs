// node compare-runs.mjs <module dir> <earlier run> <later run>: cases whose open differences changed
import { openGaps, judge } from './lib/diff.mjs';
import { loadModule } from './lib/module-config.mjs';
import { readResults, runDirOf } from './lib/run-store.mjs';

const [moduleDir, earlier, later] = process.argv.slice(2);
if (!later) throw new Error('cần: node compare-runs.mjs <thư mục module> <lượt trước> <lượt sau>');
const config = await loadModule(moduleDir);
const [was, now] = [earlier, later].map((n) => readResults(runDirOf(config, n)));
const cases = new Map(config.cases.map((c) => [c.id, c]));
const gaps = (r) => JSON.stringify(openGaps(judge(config, cases.get(r.id), r)));
const [changed, fresh] = [[], []];
for (const r of now.values()) {
    const old = was.get(r.id);
    if (!old) { fresh.push(r.id); continue; }
    const [a, b] = [gaps(old), gaps(r)];
    if (a === b) continue;
    changed.push(r.id);
    console.log(`${b === '[]' ? 'HẾT LỆCH' : a === '[]' ? 'REGRESSION' : 'ĐỔI'} ${r.id}\n  trước ${a.slice(0, 300)}\n  sau   ${b.slice(0, 300)}`);
}
console.log(`giống ${now.size - changed.length - fresh.length}, đổi ${changed.length}, không có lần trước ${fresh.length}${fresh.length ? `: ${fresh.slice(0, 10)}` : ''}`);
process.exitCode = changed.length ? 1 : 0;
