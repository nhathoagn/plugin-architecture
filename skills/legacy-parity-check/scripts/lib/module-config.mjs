import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { rootOf } from './code-state.mjs';

const LOCAL = new Set(['localhost', '127.0.0.1', '[::1]']);
const SEVERITY = {
    data: { blocks: true, text: 'Ghi sai, ghi thiếu hoặc mất dữ liệu' },
    result: { blocks: true, text: 'Hiện sai dữ liệu, message hoặc ô lỗi' },
    access: { blocks: true, text: 'Sai quyền hoặc sai xử lý phiên' },
    stuck: { blocks: true, text: 'Người dùng phải chờ hoặc không làm tiếp được thao tác' },
    minor: { blocks: false, text: 'Khác hệ cũ nhưng không thuộc bốn loại trên' },
};
const need = (ok, text) => { if (!ok) throw new Error(`parity.config.mjs: ${text}`); };

export async function loadModule(dir, { planning = false } = {}) {
    const root = resolve(dir);
    const { default: given } = await import(pathToFileURL(resolve(root, 'parity.config.mjs')));
    const config = { parallel: 2, processMb: 1200, caseLimitMs: 150000, watchMs: 20000, code: [], causes: [], unverified: {}, skip: {}, exclusions: {}, stages: [['master'], ['write']], cases: [], own: [], startup: [], severity: SEVERITY, ...given, dir: root };
    need(config.name, 'thiếu name');
    need(Array.isArray(config.cases) && (planning || config.cases.length > 0), 'thiếu cases');
    const ids = new Set(config.cases.map((c) => c.id));
    need(ids.size === config.cases.length, 'có mã case trùng');
    for (const c of config.cases) need(c.sid && Array.isArray(c.steps) && Boolean(c.side) === Boolean(c.expect), `case ${c.id}: cần sid, steps, và side đi cùng expect`);
    for (const c of config.cases) for (const why of Object.values(c.allow ?? {})) need(config.exclusions[why], `case ${c.id}: exclusions chưa mô tả ${why}`);
    for (const id of Object.keys(config.skip)) need(ids.has(id), `skip: không có case ${id}`);
    for (const name of ['old', 'new']) {
        const side = config.sides?.[name];
        need(side?.url && side.file && side.open, `sides.${name} cần url, file, open`);
        need(LOCAL.has(new URL(side.url).hostname), `sides.${name}.url không phải local: ${side.url}`);
        side.file = resolve(root, side.file);
    }
    config.root = config.root ? resolve(root, config.root) : rootOf(root);
    if (config.platform) config.platform = resolve(root, config.platform);
    config.code = config.code.map((p) => resolve(root, p));
    return config;
}

export async function openerOf(config, name) {
    const { file, open } = config.sides[name];
    const opener = (await import(pathToFileURL(file)))[open];
    if (typeof opener !== 'function') throw new Error(`${file} không export ${open}`);
    return opener;
}
