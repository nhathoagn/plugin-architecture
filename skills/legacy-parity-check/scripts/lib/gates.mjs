import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { verdictsOf } from './verdicts.mjs';

const VERDICTS = ['same', 'differ', 'unknown'];
const ADDED = ['bug', 'cr', 'branch'];
const ROLES = ['own', 'shared', 'startup'];
const HOLDERS = {
    old: /getSession\(|new Cookie\(|document\.cookie|type=["']?hidden/i,
    new: /\buse(State|Ref|Reducer|Form|Search|SearchParams|Query|InfiniteQuery|Mutation)\s*[<(]|\bcreateContext\s*[<(]|\bnew (Map|Set|WeakMap)\b|localStorage|sessionStorage|document\.cookie/,
};
const posix = (path) => path.replaceAll('\\', '/');
const filesIn = (path) => (statSync(path).isDirectory() ? readdirSync(path).flatMap((n) => filesIn(join(path, n))) : [path]);
const repeated = (ids) => [...new Set(ids.filter((id, i) => ids.indexOf(id) !== i))];

export function crGaps(root, { sources = [], rows = [] }) {
    const listed = sources.map(({ file, item, prefix = '' }) => ({
        file, codes: [...readFileSync(join(root, file), 'utf8').matchAll(new RegExp(item, 'gm'))].map((m) => prefix + (m[1] ?? m[0])),
    }));
    const wanted = new Set(listed.flatMap((s) => s.codes));
    const codes = rows.map((r) => r.code);
    return {
        'thiếu nguồn CR': sources.length ? [] : ['cr.json cần sources và rows'],
        'nguồn CR không tìm thấy mục nào': listed.filter((s) => !s.codes.length).map((s) => s.file),
        'mục CR chưa có dòng': [...wanted].filter((code) => !codes.includes(code)),
        'dòng CR không có trong nguồn': codes.filter((code) => !wanted.has(code)),
        'mục CR có hai dòng': repeated(codes),
        'dòng CR thiếu applies hoặc trích dẫn (source)': rows.filter((r) => typeof r.applies !== 'boolean' || !r.source).map((r) => r.code),
        'CR không áp mà thiếu lý do (why)': rows.filter((r) => r.applies === false && !r.why).map((r) => r.code),
    };
}

export function readGaps(config, inventory) {
    const read = new Map(inventory.map((f) => [f.file, f]));
    const own = config.own.flatMap((p) => filesIn(join(config.root, p))).map((p) => posix(relative(config.root, p)));
    const onDisk = inventory.filter((f) => existsSync(join(config.root, f.file)));
    return {
        'parity.config.mjs thiếu': ['own', 'startup'].filter((key) => !config[key].length),
        'thiếu side hoặc role': inventory.filter((f) => !HOLDERS[f.side] || !ROLES.includes(f.role)).map((f) => f.file),
        'file riêng chưa đọc': own.filter((f) => read.get(f)?.role !== 'own'),
        'cấu hình tự chạy chưa đọc': config.startup.filter((f) => read.get(f)?.role !== 'startup'),
        'cấu hình tự chạy chưa có ID': config.startup.filter((f) => read.get(f)?.ids.length === 0),
        'file chung chưa ghi hàm đã đọc (parts)': inventory.filter((f) => f.role === 'shared' && !f.parts?.length).map((f) => f.file),
        'không tìm thấy file': inventory.filter((f) => !onDisk.includes(f)).map((f) => f.file),
        'file đã đổi sau khi đọc': onDisk.filter((f) => createHash('sha256').update(readFileSync(join(config.root, f.file))).digest('hex') !== f.sha256).map((f) => f.file),
    };
}

export const holdersIn = (config, inventory) => inventory.filter((f) => HOLDERS[f.side] && existsSync(join(config.root, f.file))).flatMap((f) =>
    readFileSync(join(config.root, f.file), 'latin1').split('\n').flatMap((line, i) => (HOLDERS[f.side].test(line) ? [`${f.file}:${i + 1}`] : [])));

export const cellsOf = ({ flows, states }, platform) => flows.flatMap((flow) => states.flatMap((state) => {
    const cell = flow.cells?.[state.id];
    if (!cell) return [];
    const id = `${flow.id}.${state.id}`;
    return [cell.platform ? { id, platform: cell.platform, known: platform.some((p) => p.id === cell.platform) } : { id, ...cell }];
}));

export function coverageOf({ flows, states }) {
    const still = flows.reduce((n, f) => n + states.filter((s) => f.still?.ids.includes(s.id) && !f.cells?.[s.id]).length, 0);
    const filled = flows.reduce((n, f) => n + states.filter((s) => f.cells?.[s.id]).length, 0);
    return { total: flows.length * states.length, still, filled };
}

export function compareGaps(config, { inventory, map, rows, platform }) {
    const { flows, states, notState = {}, skipped = {} } = map;
    const ids = inventory.flatMap((f) => f.ids);
    const renewed = new Set(inventory.filter((f) => f.side === 'new').flatMap((f) => f.ids));
    const placed = new Set([...flows.flatMap((f) => f.from), ...Object.keys(skipped)]);
    const steps = flows.flatMap((f) => f.steps ?? []);
    const cells = cellsOf(map, platform);
    const compared = [...steps, ...cells.filter((c) => !c.platform)];
    const applied = new Set(rows.filter((r) => r.applies).map((r) => r.code));
    const claimed = new Set([...states.flatMap((s) => s.at), ...Object.keys(notState)]);
    const stateIds = new Set(states.map((s) => s.id));
    return {
        'chưa gắn flow': ids.filter((id) => !placed.has(id)),
        'không có trong inventory.json': [...placed].filter((id) => !ids.includes(id)),
        'bỏ qua mà thiếu lý do': Object.keys(skipped).filter((id) => !skipped[id]),
        'nhánh của hệ mới không được bỏ qua': Object.keys(skipped).filter((id) => renewed.has(id)),
        'flow không có bước': flows.filter((f) => !f.steps?.length).map((f) => f.id),
        'trùng ID': repeated([...flows, ...states, ...steps].map((x) => x.id)),
        'bước thiếu kind': steps.filter((s) => !s.kind).map((s) => s.id),
        'verdict phải là same, differ hoặc unknown': compared.filter((c) => !VERDICTS.includes(c.verdict)).map((c) => c.id),
        'bước chưa ghép cặp mà ghi same': steps.filter((s) => s.verdict === 'same' && !(s.old && s.new)).map((s) => s.id),
        'bước thiếu text hoặc at': steps.filter((s) => !(s.old || s.new) || [s.old, s.new].some((x) => x && !(x.text && x.at))).map((s) => s.id),
        'chỗ giữ dữ liệu chưa khai': holdersIn(config, inventory).filter((at) => !claimed.has(at)),
        'không phải trạng thái mà thiếu lý do': Object.keys(notState).filter((at) => !notState[at]),
        'ô chưa trả lời': flows.flatMap((f) => states.filter((s) => !f.cells?.[s.id] && !f.still?.ids.includes(s.id)).map((s) => `${f.id}.${s.id}`)),
        'ô không đổi mà thiếu lý do (still.why)': flows.filter((f) => f.still?.ids.length && !f.still.why).map((f) => f.id),
        'ô trỏ tới trạng thái không tồn tại': flows.flatMap((f) => [...Object.keys(f.cells ?? {}), ...(f.still?.ids ?? [])].filter((id) => !stateIds.has(id)).map((id) => `${f.id}.${id}`)),
        'ô thiếu old, new hoặc at': cells.filter((c) => !c.platform && !(c.old && c.new && c.at)).map((c) => c.id),
        'ô ghi same mà hai giá trị khác nhau': cells.filter((c) => c.verdict === 'same' && c.old !== c.new).map((c) => c.id),
        'luật nền không có trong platform.json': cells.filter((c) => c.platform && !c.known).map((c) => c.id),
        'luật nền chưa có kết quả': platform.filter((p) => !['same', 'differ'].includes(p.verdict) || !p.source).map((p) => p.id),
        'CR không áp cho màn': compared.filter((c) => c.cr && !applied.has(c.cr)).map((c) => `${c.id} ${c.cr}`),
    };
}

export function caseGaps(config, { inventory, map, platform }) {
    const cells = cellsOf(map, platform).filter((c) => !c.platform);
    const steps = map.flows.flatMap((f) => f.steps);
    const compared = [...steps, ...cells];
    const targets = new Set([...inventory.flatMap((f) => f.ids), ...compared.map((c) => c.id)]);
    const running = config.cases.filter((c) => !(c.id in config.skip));
    const covered = new Set(running.flatMap((c) => c.ids ?? []));
    const idsOf = (flow) => [...flow.steps, ...cells.filter((c) => c.id.startsWith(`${flow.id}.`))].map((x) => x.id);
    return {
        'khác hoặc chưa rõ mà chưa có case': compared.filter((c) => c.verdict !== 'same' && !covered.has(c.id)).map((c) => c.id),
        'flow chưa có case chạy thật': map.flows.filter((f) => !idsOf(f).some((id) => covered.has(id))).map((f) => f.id),
        'case không gắn ID': config.cases.filter((c) => !c.ids?.length).map((c) => c.id),
        'case trỏ tới ID không tồn tại': [...new Set(config.cases.flatMap((c) => c.ids ?? []))].filter((id) => !targets.has(id)),
    };
}

export function frozenGaps(config, lock) {
    const now = config.cases.map((c) => c.id);
    return {
        'case mới thiếu added { kind: bug | cr | branch, source }': config.cases.filter((c) => !lock.cases.includes(c.id) && !(ADDED.includes(c.added?.kind) && c.added.source)).map((c) => c.id),
        'case đã đóng băng bị bỏ': lock.cases.filter((id) => !now.includes(id)),
        'tiêu chí chặn MR đổi sau khi đóng băng': JSON.stringify(lock.severity) === JSON.stringify(config.severity) ? [] : ['severity'],
    };
}

export function resultGaps(config, rows, results) {
    const verdicts = verdictsOf(config, results);
    const seen = new Set(verdicts.flatMap((v) => [...v.excluded, v.cause?.cr]));
    return {
        'CR có áp mà không thấy khác, nghi chưa làm': rows.filter((r) => r.applies && !seen.has(r.code) && !r.noDiff).map((r) => r.code),
        'lệch chưa có nguyên nhân': verdicts.filter((v) => v.group === 'fresh').map((v) => v.id),
        'nguyên nhân thiếu severity hoặc proof': config.causes.filter((k) => !k.cr && !k.decided && !(config.severity[k.severity] && k.proof)).map((k) => k.key),
    };
}
