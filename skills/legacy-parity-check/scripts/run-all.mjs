// node run-all.mjs <module dir> [--check] [--name N] [--cases a,b | --filter re | --screen S | --cause K] [--only new] [--reuse N] [--resume N]
import { spawn } from 'node:child_process';
import { existsSync, openSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { freemem } from 'node:os';
import { join, relative } from 'node:path';
import { parseArgs } from 'node:util';
import { fileURLToPath } from 'node:url';
import { codeSignature, commitOf, shortHash } from './lib/code-state.mjs';
import { assertLocalDocker } from './lib/db-drivers.mjs';
import { openDb } from './lib/db.mjs';
import { openGaps } from './lib/diff.mjs';
import { acquire, alive, lockNames } from './lib/lock.mjs';
import { loadModule } from './lib/module-config.mjs';
import { chooseCases, planShards } from './lib/plan.mjs';
import { createRun, earlierTimes, readResults, readRun, runDirOf, stopFile, writeJson } from './lib/run-store.mjs';

const RUNNER = fileURLToPath(new URL('./run-cases.mjs', import.meta.url));
const text = { type: 'string' };
const { positionals: [moduleDir], values: opt } = parseArgs({ allowPositionals: true, options: { check: { type: 'boolean' }, name: text, cases: text, filter: text, screen: text, cause: text, only: text, reuse: text, resume: text } });
if (!moduleDir) throw new Error('cần: node run-all.mjs <thư mục module> [tùy chọn]');
if (opt.only && opt.only !== 'new') throw new Error('--only chỉ nhận new');
const config = await loadModule(moduleDir);
const freeMb = () => Math.round(freemem() / 1048576);
const today = new Date().toLocaleDateString('sv');

async function checkEnvironment() {
    await Promise.all(Object.entries(config.sides).map(async ([name, { url }]) => {
        const res = await fetch(url, { signal: AbortSignal.timeout(15000) }).catch((e) => ({ status: e.cause?.code ?? e.message }));
        if (!(res.status < 500)) throw new Error(`hệ ${name} không mở được: ${url} (${res.status})`);
    }));
    if (freeMb() < config.processMb) throw new Error(`RAM trống ${freeMb()} MB, cần ít nhất ${config.processMb} MB`);
}

async function isDevServer({ url }) {
    const html = await fetch(url, { signal: AbortSignal.timeout(15000) }).then((r) => r.text());
    return html.includes('/@vite/client');
}

async function recover(holder) {
    if (!existsSync(holder.runDir)) return;
    const from = await loadModule(holder.moduleDir);
    for (const f of readdirSync(holder.runDir).filter((n) => /^open-.*\.json$/.test(n))) {
        const file = join(holder.runDir, f);
        const { pid, id, orders, cleanup, sides, baseline } = JSON.parse(readFileSync(file, 'utf8'));
        if (alive(pid)) throw new Error(`lượt bị ngắt còn tiến trình ${pid} đang trả dữ liệu của ${id}. Chờ vài phút rồi chạy lại`);
        const db = openDb(from.db, { log: join(holder.runDir, 'db-writes.log'), baseline });
        for (const side of sides) {
            if (cleanup) await db.prepare(side, cleanup);
            await db.restore(side, orders);
        }
        rmSync(file);
        console.log(`đã trả lại dữ liệu của case bị ngắt: ${id}`);
    }
}

const commits = () => config.code.map((p) => `${relative(config.dir, p).replaceAll('\\', '/')} ${commitOf(p)}`);
const oldDataOf = async (log) => (config.db ? shortHash(await openDb(config.db, { log, baseline: '' }).oldSignature()) : 'no-db');

async function startRun(name) {
    const { chosen, full } = chooseCases(config, opt);
    const dir = createRun(config, name, {});
    const info = { module: config.name, day: today, started: new Date().toISOString(), full: full && !opt.only, only: opt.only, reuse: opt.reuse, code: codeSignature(config.code), commits: commits(), devServer: await isDevServer(config.sides.new), oldData: await oldDataOf(join(dir, 'db-writes.log')), cases: chosen.map((c) => c.id), attempt: 1 };
    return { dir, info, todo: chosen };
}

async function resumeRun(name) {
    const dir = runDirOf(config, name);
    const info = readRun(dir);
    const now = { day: today, code: codeSignature(config.code), oldData: await oldDataOf(join(dir, 'db-writes.log')) };
    const moved = Object.keys(now).filter((k) => now[k] !== info[k]);
    if (moved.length) throw new Error(`không chạy tiếp được, đã đổi: ${moved.join(', ')}. Chạy lượt mới với --reuse ${name}`);
    const done = readResults(dir);
    const todo = config.cases.filter((c) => info.cases.includes(c.id) && !(done.has(c.id) && !done.get(c.id).old?.error && !done.get(c.id).new?.error));
    rmSync(stopFile(dir), { force: true });
    return { dir, info: { ...info, attempt: info.attempt + 1 }, todo };
}

const startShard = (dir, attempt, shard) => new Promise((resolve) => {
    const out = openSync(join(dir, `${attempt}-${shard}.log`), 'w');
    spawn(process.execPath, [RUNNER, config.dir, dir, String(attempt), shard], { stdio: ['ignore', out, out], windowsHide: true }).on('close', (code) => resolve({ shard, code }));
});

async function runStages(dir, info) {
    const times = [];
    const failed = [];
    for (const names of info.plan.stages) {
        const width = Math.max(1, Math.min(config.parallel, Math.floor(freeMb() / config.processMb)));
        if (freeMb() < config.processMb) writeFileSync(stopFile(dir), `RAM trống ${freeMb()} MB`);
        if (existsSync(stopFile(dir))) break;
        const started = Date.now();
        const queue = [...names];
        await Promise.all(Array.from({ length: width }, async () => {
            while (queue.length) { const r = await startShard(dir, info.attempt, queue.shift()); if (r.code !== 0) failed.push(`${r.shard} exit ${r.code}`); }
        }));
        times.push({ stage: names.join('+'), seconds: Math.round((Date.now() - started) / 1000) });
        console.log(`${times.at(-1).stage}: ${times.at(-1).seconds}s`);
    }
    return { times, failed };
}

function summarize(dir, info, { times, failed }) {
    const results = [...readResults(dir).values()];
    const missing = info.cases.filter((id) => !results.some((r) => r.id === id));
    const errors = results.filter((r) => r.old?.error || r.new?.error).map((r) => r.id);
    const stopped = existsSync(stopFile(dir)) ? readFileSync(stopFile(dir), 'utf8') : undefined;
    const complete = !missing.length && !errors.length && !failed.length && !stopped;
    const seconds = (info.seconds ?? 0) + times.reduce((n, t) => n + t.seconds, 0);
    const summary = {
        name: dir, commits: info.commits, complete, devServer: info.devServer, conclusive: complete && info.full && !info.devServer && !results.some((r) => r.oldFrom), stopped, failed, seconds, times,
        cases: results.length, missing: missing.length, errors,
        differ: results.filter((r) => openGaps(r.diff).length).map((r) => r.id),
        reusedOld: results.filter((r) => r.oldFrom).length,
        left: Object.fromEntries(results.filter((r) => r.left && Object.keys(r.left).length).map((r) => [r.id, r.left])),
        slowest: results.sort((a, b) => b.ms - a.ms).slice(0, 10).map((r) => `${r.id} ${Math.round(r.ms / 1000)}s`),
    };
    writeJson(join(dir, 'summary.json'), summary);
    writeJson(join(dir, 'run.json'), { ...info, seconds });
    return summary;
}

function print(s) {
    const strays = Object.entries(s.left).filter(([, v]) => JSON.stringify(v).includes('STRAY')).map(([id]) => id);
    console.log(`case ${s.cases}, thiếu ${s.missing}, lỗi chạy ${s.errors.length}, lệch ${s.differ.length}, dùng lại hệ cũ ${s.reusedOld}, ${s.seconds}s`);
    for (const c of s.commits ?? []) console.log(`code đã đo: ${c}`);
    if (s.devServer) console.log('hệ mới đang chạy bằng dev server. Lượt chốt cần bản build production');
    if (s.stopped) console.log(`DỪNG GIỮA CHỪNG: ${s.stopped}`);
    if (s.failed.length) console.log(`nhóm hỏng: ${s.failed.join(', ')}`);
    if (s.errors.length) console.log(`lỗi chạy: ${s.errors.join(', ')}`);
    if (strays.length) console.log(`có dữ liệu ngoài phạm vi case bị ghi: ${strays.join(', ')}`);
    console.log(`10 case chậm nhất: ${s.slowest.join(', ')}`);
    console.log(s.conclusive ? 'Lượt đủ: dùng được để kết luận.' : 'Lượt một phần: KHÔNG dùng để kết luận.');
    console.log(`kết quả: ${s.name}`);
}

const name = opt.resume ?? opt.name ?? new Date().toISOString().slice(0, 16).replace(/[-:]/g, '');
const lock = acquire(lockNames(config), { runDir: runDirOf(config, name), moduleDir: config.dir });
let recovered = false;
try {
    if (config.db) await assertLocalDocker();
    for (const holder of lock.interrupted) await recover(holder);
    recovered = true;
    await checkEnvironment();
    if (opt.check) console.log(`môi trường đạt: hai hệ mở được, DB local, không lượt nào khác, RAM trống ${freeMb()} MB, ${config.cases.length} case`);
    else {
        const { dir, info, todo } = opt.resume ? await resumeRun(name) : await startRun(name);
        info.plan = planShards(config, todo, earlierTimes(config));
        writeJson(join(dir, 'run.json'), info);
        console.log(`lượt ${name}, ${todo.length} case: ${Object.entries(info.plan.shards).map(([n, l]) => `${n} ${l.length}`).join(', ')}`);
        const watch = setInterval(() => { if (config.code.length && codeSignature(config.code) !== info.code) writeFileSync(stopFile(dir), 'code của hệ mới đã đổi trong lúc chạy'); }, config.watchMs);
        process.on('SIGINT', () => writeFileSync(stopFile(dir), 'người dùng dừng'));
        const outcome = await runStages(dir, info).finally(() => clearInterval(watch));
        const summary = summarize(dir, info, outcome);
        print(summary);
        process.exitCode = summary.complete ? 0 : 1;
    }
} finally {
    if (recovered) lock.release();
}
