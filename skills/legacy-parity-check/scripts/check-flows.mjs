// node check-flows.mjs <module dir>: inventory IDs without a flow, expected lines without a source or a case
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { loadModule } from './lib/module-config.mjs';

const [moduleDir] = process.argv.slice(2);
if (!moduleDir) throw new Error('cần: node check-flows.mjs <thư mục module>');
const config = await loadModule(moduleDir);
const read = (name) => JSON.parse(readFileSync(join(config.dir, name), 'utf8'));
const known = new Set(read('inventory.json').flatMap((f) => f.ids));
const { flows, skipped = {} } = read('flows.json');
const expects = flows.flatMap((f) => f.expects);
const placed = new Set([...flows.flatMap((f) => f.from), ...Object.keys(skipped)]);
const targets = new Set([...known, ...expects.map((e) => e.id)]);
const covered = new Set(config.cases.filter((c) => !(c.id in config.skip)).flatMap((c) => c.ids ?? []));
const gaps = {
    'chưa gắn flow': [...known].filter((id) => !placed.has(id)),
    'không có trong inventory.json': [...placed].filter((id) => !known.has(id)),
    'bỏ qua mà thiếu lý do': Object.keys(skipped).filter((id) => !skipped[id]),
    'flow không có dòng expected': flows.filter((f) => !f.expects.length).map((f) => f.id),
    'thiếu nguồn': expects.filter((e) => !e.source).map((e) => e.id),
    'chưa có case': expects.filter((e) => !covered.has(e.id)).map((e) => e.id),
    'case trỏ tới ID không tồn tại': [...covered].filter((id) => !targets.has(id)),
};
const found = Object.entries(gaps).filter(([, ids]) => ids.length);
for (const [kind, ids] of found) console.log(`${kind}: ${ids.join(', ')}`);
console.log(`${flows.length} flow, ${expects.length} dòng expected, ${known.size} ID, ${config.cases.length} case: ${found.length ? 'CÒN THIẾU' : 'đủ'}`);
process.exitCode = found.length ? 1 : 0;
