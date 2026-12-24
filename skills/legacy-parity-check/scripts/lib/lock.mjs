import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

const FOLDER = process.env.PARITY_LOCK_DIR ?? join(homedir(), '.fe-kit', 'parity-locks');

export const alive = (pid) => {
    try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
};

export const lockNames = (config) => (config.db
    ? [config.db.old, config.db.new].map(({ container, database }) => `${container}/${database}`)
    : [config.sides.old.url, config.sides.new.url]);

const fileOf = (name) => join(FOLDER, `${createHash('sha1').update(name).digest('hex').slice(0, 16)}.json`);

function take(name, info) {
    const file = fileOf(name);
    const mine = { name, pid: process.pid, since: new Date().toISOString(), ...info };
    try {
        writeFileSync(file, JSON.stringify({ ...mine, pending: [] }), { flag: 'wx' });
        return [];
    } catch (e) {
        if (e.code !== 'EEXIST') throw e;
    }
    const { pending, ...holder } = JSON.parse(readFileSync(file, 'utf8'));
    if (alive(holder.pid)) throw new Error(`${name} đang được lượt khác dùng: pid ${holder.pid}, từ ${holder.since}, ${holder.runDir}. File khóa: ${file}`);
    const interrupted = [...pending, holder];
    writeFileSync(file, JSON.stringify({ ...mine, pending: interrupted }));
    return interrupted;
}

export function acquire(names, info) {
    mkdirSync(FOLDER, { recursive: true });
    const taken = new Map();
    const drop = (wanted) => { for (const [n, found] of taken) if (wanted(found)) rmSync(fileOf(n), { force: true }); };
    try {
        for (const n of new Set(names)) taken.set(n, take(n, info));
    } catch (e) {
        drop((found) => !found.length);
        throw e;
    }
    const interrupted = [...new Map([...taken.values()].flat().map((h) => [h.runDir, h])).values()];
    return { interrupted, release: () => drop(() => true) };
}
