import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const json = (file) => JSON.parse(readFileSync(file, 'utf8'));
const outOf = (config) => join(config.dir, 'out');

export const runDirOf = (config, name) => {
    if (!/^[\w.-]+$/.test(name)) throw new Error(`tên lượt không hợp lệ: ${name}`);
    return join(outOf(config), name);
};
export const writeJson = (file, value) => writeFileSync(file, JSON.stringify(value, null, 1));
export const readRun = (dir) => json(join(dir, 'run.json'));
export const stopFile = (dir) => join(dir, 'stop.txt');

export function createRun(config, name, info) {
    const dir = runDirOf(config, name);
    if (existsSync(dir)) throw new Error(`lượt ${name} đã có. Dùng tên khác, hoặc --resume ${name}`);
    mkdirSync(join(dir, 'results'), { recursive: true });
    mkdirSync(join(dir, 'shots'));
    writeJson(join(dir, 'run.json'), info);
    return dir;
}

const byAttempt = (a, b) => Number(/^\d+/.exec(a)?.[0] ?? 0) - Number(/^\d+/.exec(b)?.[0] ?? 0);

export function readResults(dir) {
    const folder = join(dir, 'results');
    if (!existsSync(folder)) throw new Error(`không có kết quả trong ${dir}`);
    const files = readdirSync(folder).filter((f) => f.endsWith('.json')).sort(byAttempt);
    return new Map(files.flatMap((f) => json(join(folder, f))).map((r) => [r.id, r]));
}

export function earlierTimes(config) {
    const out = outOf(config);
    if (!existsSync(out)) return new Map();
    const runs = readdirSync(out).map((n) => join(out, n)).filter((d) => existsSync(join(d, 'results'))).sort((a, b) => statSync(a).mtimeMs - statSync(b).mtimeMs);
    return new Map(runs.flatMap((d) => [...readResults(d).values()]).map((r) => [r.id, r.ms]));
}
