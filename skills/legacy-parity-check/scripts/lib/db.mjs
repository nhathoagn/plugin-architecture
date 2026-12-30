import { appendFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs';
import { setTimeout as pause } from 'node:timers/promises';
import { connect } from './db-drivers.mjs';

const HOLD_SECONDS = 5;
const HOLD_START_MS = 1500;
const quote = (v) => (v === null || v === 'NULL' ? 'NULL' : `'${String(v).replace(/'/g, "''")}'`);
const listOf = (values) => values.map(quote).join(',');
const updateSql = ({ table, set, where }) => {
    const cond = Object.entries(where).map(([c, v]) => `${c}=${quote(v)}`);
    if (!cond.length) throw new Error(`UPDATE ${table} không có WHERE`);
    return `UPDATE ${table} SET ${Object.entries(set).map(([c, v]) => `${c}=${quote(v)}`).join(', ')} WHERE ${cond.join(' AND ')}`;
};
export const plain = (v) => {
    const s = (v ?? '').trimEnd();
    if (s === 'NULL') return '<null>';
    return s.replace(/^(\d{4}-\d\d-\d\d) 00:00:00(\.0+)?$/, '$1').replace(/^(-?\d+)\.0+$/, '$1');
};
const trimmed = (v) => (v ?? '').replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '');

export const sameTarget = (spec) => ['container', 'database'].every((k) => spec.old[k] === spec.new[k]);

export function changedValues(spec, before, after) {
    const list = [];
    for (const [table, { key, appendOnly }] of Object.entries(spec.tables)) {
        if (!after[table]) continue;
        const id = (r) => key.map((k) => r[k]).join('/');
        const pool = new Map();
        for (const r of before[table]) pool.set(JSON.stringify(r), (pool.get(JSON.stringify(r)) ?? 0) + 1);
        for (const r of after[table]) {
            const n = pool.get(JSON.stringify(r)) ?? 0;
            if (n > 0) { pool.set(JSON.stringify(r), n - 1); continue; }
            const was = appendOnly ? undefined : before[table].find((x) => id(x) === id(r));
            for (const [c, v] of Object.entries(r)) {
                if (was ? was[c] === v : v === '' || v === '<null>') continue;
                list.push(`${table} ${id(r)} ${c}=${spec.volatile?.test(c) ? '<changed>' : v}`);
            }
        }
    }
    return list.sort();
}

export function openDb(spec, { log, baseline, peers = [] }) {
    const sides = { old: connect(spec.old), new: connect(spec.new) };
    const group = spec.groupColumn;
    const watched = Object.keys(spec.tables).filter((t) => spec.tables[t].watch !== false);
    const restored = Object.keys(spec.tables).filter((t) => spec.tables[t].restore !== false);
    const saved = existsSync(baseline) ? JSON.parse(readFileSync(baseline, 'utf8')) : {};
    const note = (side, kind, text) => appendFileSync(log, `${new Date().toISOString()} ${side} ${kind} ${text}\n`);
    const write = async (side, kind, sql) => { note(side, kind, sql); await sides[side].query(sql); };

    let columns;
    const loadColumns = async () => {
        const names = Object.keys(spec.tables);
        const [a, b] = await Promise.all(['old', 'new'].map((s) => sides[s].queryAll(names.map(sides[s].columns))));
        const upper = (rows) => rows.map((r) => r[0].toUpperCase());
        return Object.fromEntries(names.map((t, i) => {
            const [inOld, inNew] = [upper(a[i]), upper(b[i])];
            const both = inOld.filter((c) => inNew.includes(c));
            if (!both.length) throw new Error(`bảng ${t} không có cột chung ở hai DB`);
            return [t, { both, old: inOld, new: inNew }];
        }));
    };
    const columnsOf = () => (columns ??= loadColumns());
    const read = async (side, tables, pick, where) => {
        const { queryAll, text } = sides[side];
        const parts = await queryAll(tables.map((t) => `SELECT ${pick(t).map(text).join(',')} FROM ${t} WHERE ${where(t)}`));
        return parts.map((rows, i) => rows.map((r) => Object.fromEntries(pick(tables[i]).map((c, k) => [c, r[k]]))));
    };

    const rowsOf = async (side, orders) => {
        const cols = await columnsOf();
        const parts = await read(side, watched, (t) => cols[t].both, (t) => spec.tables[t].where?.(listOf(orders)) ?? `${group} IN (${listOf(orders)})`);
        return Object.fromEntries(watched.map((t, i) => [t, parts[i].map((r) => Object.fromEntries(Object.entries(r).map(([c, v]) => [c, plain(v)])))]));
    };

    const restore = async (side, orders) => {
        if (!orders?.length) return [];
        const cols = await columnsOf();
        const parts = await read(side, restored, (t) => cols[t][side], () => `${group} IN (${listOf(orders)})`);
        const left = [];
        let added = false;
        for (const [i, table] of restored.entries()) {
            const { key } = spec.tables[table];
            const same = (a) => (b) => key.every((k) => a[k] === b[k]);
            for (const order of orders) {
                const now = parts[i].filter((r) => r[group] === order);
                const at = `${side}/${table}/${order}`;
                if (!saved[at]) { saved[at] = now; added = true; continue; }
                for (const was of saved[at]) {
                    const row = now.find(same(was));
                    if (!row) { left.push(`${table} ${key.map((k) => was[k]).join('/')} mất dòng`); continue; }
                    const set = Object.fromEntries(Object.entries(was).filter(([c, v]) => trimmed(row[c]) !== trimmed(v)));
                    if (Object.keys(set).length) await write(side, 'RESTORE', updateSql({ table, set, where: Object.fromEntries(key.map((k) => [k, was[k]])) }));
                }
                for (const row of now) if (!saved[at].some(same(row))) left.push(`${table} ${key.map((k) => row[k]).join('/')} dòng mới`);
            }
        }
        if (added) writeFileSync(baseline, JSON.stringify(saved, null, 1));
        return left;
    };

    const prepare = async (side, sets) => {
        for (const s of sets) await write(side, 'PREPARE', updateSql(s));
        const masters = [...new Set(sets.map((s) => s.table).filter((t) => spec.master?.test(t)))];
        if (masters.length) await spec.reloadMasters?.[side]?.({ tables: masters, write: (sql) => write(side, 'RELOAD', sql), pause });
    };

    const hold = async (side, edit, seconds = HOLD_SECONDS) => {
        const done = write(side, 'HOLD', sides[side].hold(updateSql(edit), seconds));
        done.catch(() => {});
        await pause(HOLD_START_MS);
        return { done };
    };

    const strays = async (side, orders = []) => {
        if (!spec.strays) return [];
        const { tables, columns: shown, where } = spec.strays;
        const others = [...orders, ...peers];
        const parts = await sides[side].queryAll(tables.map((t) => `SELECT '${t}', ${[group, ...shown].join(', ')} FROM ${t} WHERE ${where}${others.length ? ` AND ${group} NOT IN (${listOf(others)})` : ''}`));
        return parts.flat().map((r) => r.join(' '));
    };

    const oldSignature = async () => {
        const all = (await sides.old.query(sides.old.tables)).map((r) => r[0]);
        const names = all.filter((t) => spec.signature.test(t));
        if (!names.length) throw new Error('db.signature không khớp bảng nào của hệ cũ');
        const parts = await sides.old.queryAll(names.map(sides.old.checksum));
        return JSON.stringify(parts.flat());
    };

    const logWrites = (id, side, list) => { for (const line of list) note(side, id, line); };
    return { rowsOf, restore, prepare, hold, strays, oldSignature, logWrites };
}
