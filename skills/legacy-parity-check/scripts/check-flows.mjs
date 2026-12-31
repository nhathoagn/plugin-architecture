// node check-flows.mjs <module dir> [--stage cr|read|compare|cases] [--freeze] [--run N]: gates in order, stops at the first open one
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { parseArgs } from 'node:util';
import { caseGaps, compareGaps, coverageOf, crGaps, frozenGaps, readGaps, resultGaps } from './lib/gates.mjs';
import { loadModule } from './lib/module-config.mjs';
import { readResults, runDirOf, writeJson } from './lib/run-store.mjs';

const STAGES = ['cr', 'read', 'compare', 'cases'];
const { positionals: [moduleDir], values: opt } = parseArgs({ allowPositionals: true, options: { stage: { type: 'string', default: 'cases' }, freeze: { type: 'boolean' }, run: { type: 'string' } } });
if (!moduleDir) throw new Error('cần: node check-flows.mjs <thư mục module> [--stage cr|read|compare|cases] [--freeze] [--run <lượt>]');
if (!STAGES.includes(opt.stage)) throw new Error(`--stage chỉ nhận ${STAGES.join(', ')}`);
if ((opt.freeze || opt.run) && opt.stage !== 'cases') throw new Error('--freeze và --run không đi cùng --stage');
const config = await loadModule(moduleDir, { planning: true });
const read = (name) => JSON.parse(readFileSync(join(config.dir, name), 'utf8'));
const lockFile = join(config.dir, 'cases.lock.json');
const lock = existsSync(lockFile) ? read('cases.lock.json') : undefined;
if (opt.freeze && lock) throw new Error('bộ case đã đóng băng. Case mới cần trường added');

const loaded = {};
const facts = () => Object.assign(loaded, {
    inventory: read('inventory.json'), map: { states: [], ...read('flows.json') }, rows: read('cr.json').rows,
    platform: config.platform ? JSON.parse(readFileSync(config.platform, 'utf8')) : [],
});
const early = () => ({ 'có case trước khi so xong hai hệ': lock ? [] : config.cases.map((c) => c.id) });
const gates = {
    cr: () => crGaps(config.dir, read('cr.json')),
    read: () => readGaps(config, read('inventory.json')),
    compare: () => compareGaps(config, facts()),
    cases: () => ({ ...caseGaps(config, loaded), ...(lock ? frozenGaps(config, lock) : {}), 'chưa đóng băng': lock || opt.freeze ? [] : ['chạy lại với --freeze'] }),
    result: () => resultGaps(config, loaded.rows, readResults(runDirOf(config, opt.run))),
};

function pass(stage) {
    const open = Object.entries(gates[stage]()).filter(([, ids]) => ids.length);
    const found = open.length && stage !== 'cases' && stage !== 'result' ? [...open, ...Object.entries(early()).filter(([, ids]) => ids.length)] : open;
    for (const [kind, ids] of found) console.log(`${kind}: ${ids.join(', ')}`);
    console.log(`cổng ${stage}: ${found.length ? 'CÒN THIẾU' : 'đủ'}`);
    return !found.length;
}

const wanted = [...STAGES.slice(0, STAGES.indexOf(opt.stage) + 1), ...(opt.run ? ['result'] : [])];
const passed = wanted.every(pass);
if (loaded.map) {
    const { total, filled, still } = coverageOf(loaded.map);
    console.log(`${loaded.map.flows.length} flow × ${loaded.map.states.length} trạng thái: đã trả lời ${filled + still}/${total} ô (${still} ô ghi không đổi), ${config.cases.length} case`);
}
if (passed && opt.freeze) {
    writeJson(lockFile, { cases: config.cases.map((c) => c.id), severity: config.severity });
    console.log(`đã đóng băng ${config.cases.length} case`);
}
process.exitCode = passed ? 0 : 1;
