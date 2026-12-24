const UNKNOWN_CASE_MS = 5000;

export function chooseCases(config, { cases, filter, screen, cause }) {
    const wanted = cases && new Set(cases.split(','));
    const known = new Set(config.cases.map((c) => c.id));
    const missing = [...(wanted ?? [])].filter((id) => !known.has(id));
    if (missing.length) throw new Error(`không có case: ${missing}`);
    const group = cause && config.causes.find((c) => c.key === cause);
    if (cause && !group) throw new Error(`không có nguyên nhân ${cause}`);
    const affected = group && new Set([...group.cases, ...(group.againstCr ?? [])]);
    const pattern = filter && new RegExp(filter);
    const chosen = config.cases.filter((c) => !(c.id in config.skip) && (!wanted || wanted.has(c.id)) && (!affected || affected.has(c.id)) && (!pattern || pattern.test(c.id)) && (!screen || screen.split(',').includes(c.sid)));
    if (!chosen.length) throw new Error('không case nào khớp phạm vi đã chọn');
    return { chosen, full: !wanted && !affected && !pattern && !screen };
}

const defaultShard = (config) => (c) => {
    const edits = [c.fixture, c.cleanup, ...c.steps.filter(([op]) => op === 'sql' || op === 'hold').map(([, e]) => e)].flat().filter(Boolean);
    if (edits.some((e) => config.db?.master?.test(e.table))) return 'master';
    return c.orders || edits.length ? 'write' : 'read';
};

export function planShards(config, cases, times) {
    const base = defaultShard(config);
    const shards = {};
    const reads = [];
    for (const c of cases) {
        const name = config.shardOf?.(c, base(c)) ?? base(c);
        if (name === 'read') { reads.push(c); continue; }
        if (!config.stages.flat().includes(name)) throw new Error(`${c.id}: nhóm ${name} không có trong stages`);
        (shards[name] ??= []).push(c);
    }
    const parts = Array.from({ length: config.parallel }, (_, i) => ({ name: `read${i}`, load: 0, cases: [] }));
    const cost = (c) => times.get(c.id) ?? UNKNOWN_CASE_MS;
    for (const c of reads.sort((a, b) => cost(b) - cost(a))) {
        const lightest = parts.reduce((a, b) => (b.load < a.load ? b : a));
        lightest.cases.push(c);
        lightest.load += cost(c);
    }
    for (const p of parts) if (p.cases.length) shards[p.name] = p.cases;
    const stages = [...config.stages, parts.map((p) => p.name)].map((names) => names.filter((n) => shards[n])).filter((names) => names.length);
    const ordersOf = (name) => shards[name].flatMap((c) => c.orders ?? []);
    const peers = Object.fromEntries(stages.flatMap((names) => names.map((n) => [n, [...new Set(names.filter((o) => o !== n).flatMap(ordersOf))]])));
    for (const names of stages) for (const n of names) {
        const shared = ordersOf(n).find((o) => peers[n].includes(o));
        if (shared) throw new Error(`hai nhóm chạy song song cùng ghi ${shared}: ${names}`);
    }
    return { stages, peers, shards: Object.fromEntries(Object.entries(shards).map(([n, list]) => [n, list.map((c) => c.id)])) };
}
