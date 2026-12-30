// node run-cases.mjs <module dir> <run dir> <attempt> <shard>: started by run-all.mjs
import { copyFileSync, existsSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { filesSignature, shortHash } from './lib/code-state.mjs';
import { changedValues, openDb, sameTarget } from './lib/db.mjs';
import { judge, openGaps } from './lib/diff.mjs';
import { alive } from './lib/lock.mjs';
import { loadModule, openerOf } from './lib/module-config.mjs';
import { readResults, readRun, runDirOf, stopFile, writeJson } from './lib/run-store.mjs';

const SNAP_AFTER = new Set(['open', 'click', 'enter', 'link', 'f5', 'back', 'forward', 'snap']);
const [moduleDir, runDir, attempt, shard] = process.argv.slice(2);
const config = await loadModule(moduleDir);
const run = readRun(runDir);
const plan = run.plan;
const shots = join(runDir, 'shots');
const openCase = join(runDir, `open-${shard}.json`);
const baseline = join(runDir, `original-${shard}.json`);
const db = config.db && openDb(config.db, { log: join(runDir, 'db-writes.log'), baseline, peers: plan.peers[shard] });
const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const oldCode = filesSignature([config.sides.old.file, here('./run-cases.mjs'), here('./lib/db.mjs'), here('./lib/db-drivers.mjs')]);
const reuseDir = run.reuse && runDirOf(config, run.reuse);
const saved = reuseDir ? readResults(reuseDir) : new Map();

process.on('SIGINT', () => {});
const browser = await config.launch();
const sides = {};
const sideOf = async (name) => (sides[name] ??= await (await openerOf(config, name))(browser));
const shotOf = (dir, id, side) => join(dir, `${id}-${side}-end.jpg`);
const shoot = (page, name) => page.screenshot({ path: join(shots, `${name}.jpg`), type: 'jpeg', quality: 55 });

const limited = (work) => {
    let timer;
    const late = new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`case quá ${config.caseLimitMs}ms`)), config.caseLimitMs); });
    return Promise.race([work, late]).finally(() => clearTimeout(timer));
};
const basisOf = (c) => [run.day, run.oldData, oldCode, shortHash(JSON.stringify([config.sides.old.url, c.sid, c.steps, c.fixture, c.cleanup, c.orders]))].join('/');

function keptOld(c, basis) {
    const r = saved.get(c.id);
    if (!r?.old || r.old.error || r.basis !== basis) return undefined;
    const from = shotOf(join(reuseDir, 'shots'), c.id, 'old');
    if (!existsSync(from)) return undefined;
    copyFileSync(from, shotOf(shots, c.id, 'old'));
    return r.old;
}

async function play(side, c) {
    const tabs = { a: side };
    let current = side;
    let boxes = 0;
    const holds = [];
    const snaps = [];
    if (side.hooks) side.hooks.dialog = (page) => shoot(page, `${c.id}-${side.name}-box${(boxes += 1)}`);
    for (const step of c.steps) {
        const [op, ...args] = step;
        if (op === 'tab') current = tabs[args[0]] ??= await side.second();
        else if (op === 'sql') await db.prepare(side.name, args[0]);
        else if (op === 'hold') holds.push((await db.hold(side.name, ...args)).done);
        else if (op === 'only') { if (args[0] === side.name) await current[args[1]](...args.slice(2)); }
        else {
            if (op !== 'snap') await current[op](...args);
            if (SNAP_AFTER.has(op)) snaps.push({ after: step, ...(await current.snap()) });
        }
    }
    const last = c.steps.at(-1);
    if (!SNAP_AFTER.has(last[0])) snaps.push({ after: last, ...(await current.snap()) });
    await shoot(current.page, `${c.id}-${side.name}-end`);
    await Promise.all(holds);
    for (const [name, tab] of Object.entries(tabs)) if (name !== 'a') await tab.close();
    return snaps;
}

async function playSafely(name, c) {
    let side;
    try {
        side = await sideOf(name);
        const before = c.orders && await db.rowsOf(name, c.orders);
        const snaps = await limited(play(side, c));
        const wrote = c.orders && changedValues(config.db, before, await db.rowsOf(name, c.orders));
        if (wrote?.length) db.logWrites(c.id, name, wrote);
        return { snaps, db: wrote };
    } catch (e) {
        const url = side?.page.url();
        if (side) await limited(side.page.context().close()).catch(() => {});
        delete sides[name];
        return { error: e.message.split('\n').slice(0, 3).join(' | '), url };
    }
}

async function runSide(name, c, entry) {
    if (!c.orders && !c.fixture) return playSafely(name, c);
    entry.left ??= {};
    await db.restore(name, c.orders);
    const outside = new Set(await db.strays(name, c.orders));
    try {
        if (c.fixture) await db.prepare(name, c.fixture);
        return await playSafely(name, c);
    } catch (e) {
        return { error: e.message.split('\n')[0].slice(-200) };
    } finally {
        if (c.cleanup) await db.prepare(name, c.cleanup);
        const left = await db.restore(name, c.orders);
        const foreign = (await db.strays(name, c.orders)).filter((r) => !outside.has(r)).map((r) => `STRAY ${r}`);
        if (left.length || foreign.length) entry.left[name] = [...left, ...foreign];
    }
}

const cases = new Map(config.cases.map((c) => [c.id, c]));
const results = [];
for (const c of plan.shards[shard].map((id) => cases.get(id))) {
    if (existsSync(stopFile(runDir)) || !alive(process.ppid)) break;
    const started = Date.now();
    const entry = { id: c.id, sid: c.sid, title: c.title, basis: basisOf(c) };
    const names = c.side ? [c.side] : run.only === 'new' ? ['new'] : ['old', 'new'];
    const kept = names.includes('old') || run.only === 'new' ? keptOld(c, entry.basis) : undefined;
    if (kept) { entry.old = kept; entry.oldFrom = run.reuse; }
    const todo = names.filter((n) => !(n === 'old' && kept));
    if (c.orders || c.fixture) writeJson(openCase, { pid: process.pid, id: c.id, orders: c.orders, cleanup: c.cleanup, sides: todo, baseline });
    if (config.db && (c.orders || c.fixture) && sameTarget(config.db)) for (const n of todo) entry[n] = await runSide(n, c, entry);
    else await Promise.all(todo.map(async (n) => { entry[n] = await runSide(n, c, entry); }));
    rmSync(openCase, { force: true });
    entry.diff = judge(config, c, entry);
    entry.ms = Date.now() - started;
    results.push(entry);
    const open = openGaps(entry.diff);
    console.log(`${c.id} ${open.length ? 'DIFF' : 'same'} ${entry.ms}ms${open.slice(0, 6).map((d) => `\n    [${d.step}:${d.facet}] ${JSON.stringify(d.old)?.slice(0, 160)} ≠ ${JSON.stringify(d.new)?.slice(0, 160)}`).join('')}`);
    writeJson(join(runDir, 'results', `${attempt}-${shard}.json`), results);
}
await browser.close();
