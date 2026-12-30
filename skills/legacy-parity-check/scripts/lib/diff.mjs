const half = (s) => (typeof s === 'string' ? s.normalize('NFKC').replace(/\s+/g, ' ').trim() : s);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const soften = (v) => {
    if (Array.isArray(v)) return v.map(soften);
    if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, soften(x)]));
    return half(v);
};
const softSame = (a, b) => same(soften(a), soften(b));
const named = (facet, x, y) => (softSame(x, y) ? `${facet} width` : facet);

const facetsOf = (s) => ({
    '1 message': [...s.dialogs, ...s.lines],
    '2 red': s.red,
    '3 locked': s.dis,
    '3 buttons': s.shown,
    '3 table': s.table,
    '4 values': s.vals,
    '5 rows': s.rows,
    '7 navigation': { popups: s.popups, errorPage: s.errorPage },
    '7 export': s.exports ?? [],
});

function valueGaps(x, y) {
    return [...new Set([...Object.keys(x), ...Object.keys(y)])]
        .filter((name) => (x[name] ?? '') !== (y[name] ?? ''))
        .map((name) => [named(`4 value ${name}`, x[name] ?? '', y[name] ?? ''), name in x ? x[name] : '(ẩn)', name in y ? y[name] : '(ẩn)']);
}

function rowGap(facet, x, y) {
    if (same(x, y)) return [];
    const alike = softSame(x, y) ? same : softSame;
    const at = x.findIndex((r, k) => !alike(r, y[k]));
    const k = at < 0 ? x.length : at;
    return [[named(facet, x, y), { count: x.length, at: k, row: x[k] }, { count: y.length, at: k, row: y[k] }]];
}

function gapsOf(facet, x, y) {
    if (facet === '4 values') return valueGaps(x, y);
    if (facet.startsWith('5')) return rowGap(facet, x, y);
    return same(x, y) ? [] : [[named(facet, x, y), x, y]];
}

function lengthGaps(x, y) {
    return [...new Set([...Object.keys(x), ...Object.keys(y)])].filter((name) => x[name] !== y[name]).map((name) => [`3 maxlength ${name}`, x[name], y[name]]);
}

export function diffCase(c, a, b, { align = (_, x, y) => [x, y], extraFacets = () => ({}), excuse = () => undefined, exclusions = {} } = {}) {
    if (a.error || b.error) return [{ step: 0, facet: 'run', old: a.error ?? 'ok', new: b.error ?? 'ok' }];
    const out = [];
    const push = (step, [facet, x, y]) => {
        const why = c.allow?.[`${step}:${facet}`] ?? c.allow?.[facet] ?? excuse({ c, step, facet, old: x, new: y, a: a.snaps[step], b: b.snaps[step] });
        if (why && !(why in exclusions)) throw new Error(`${c.id}: exclusions chưa mô tả ${why}`);
        out.push({ step, facet, old: x, new: y, ...(why ? { excluded: why } : {}) });
    };
    if (a.snaps.length !== b.snaps.length) push(0, ['run', `${a.snaps.length} bước`, `${b.snaps.length} bước`]);
    a.snaps.slice(0, b.snaps.length).forEach((rawA, step) => {
        const [sa, sb] = align(c, rawA, b.snaps[step]);
        const [fa, fb] = [sa, sb].map((s) => ({ ...facetsOf(s), ...extraFacets(c, s) }));
        for (const facet of Object.keys(fa)) for (const gap of gapsOf(facet, fa[facet], fb[facet])) push(step, gap);
        if (step === 0) for (const gap of lengthGaps(sa.max, sb.max)) push(step, gap);
    });
    if (a.db && !same(a.db, b.db)) push('db', ['6 db', a.db.filter((l) => !b.db.includes(l)), b.db.filter((l) => !a.db.includes(l))]);
    return out;
}

export function expectCase(c, got) {
    if (!got || got.error) return [{ step: 0, facet: 'run', old: 'ok', new: got?.error ?? 'chưa chạy' }];
    const out = [];
    const at = (i) => got.snaps.at(i);
    const want = (step, facet, expected, actual) => { if (!same(expected, actual)) out.push({ step, facet, old: expected, new: actual }); };
    const says = (step, ...texts) => {
        const shown = [...at(step).dialogs, ...at(step).lines];
        for (const t of texts) if (!shown.some((l) => l.includes(t))) out.push({ step, facet: '1 message', old: t, new: shown });
    };
    c.expect({ snaps: got.snaps, db: got.db ?? [], at, want, says });
    return out;
}

export const judge = (config, c, entry) => {
    if (c.expect) return expectCase(c, entry[c.side]);
    return entry.old && entry.new ? diffCase(c, entry.old, entry.new, config) : [];
};
export const openGaps = (diff) => diff.filter((d) => !d.excluded);
