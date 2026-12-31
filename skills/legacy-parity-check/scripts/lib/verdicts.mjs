import { judge, openGaps } from './diff.mjs';

export const GROUPS = {
    fresh: { label: 'NG mới', tone: 'broke', why: 'Khác hệ cũ và chưa ghi nguyên nhân. Cần xem trước.' },
    ng: { label: 'NG đã biết', tone: 'broke', why: 'Khác hệ cũ, đã biết nguyên nhân, chưa sửa.' },
    platform: { label: 'Lỗi nền', tone: 'open', why: 'Khác hệ cũ do phần dùng chung. Theo dõi ở danh sách lỗi nền, không tính cho màn.' },
    ask: { label: 'NG chờ chốt', tone: 'open', why: 'Khác hệ cũ. Cần quyết định giữ hay sửa.' },
    decided: { label: 'Khác, đã chốt giữ', tone: 'cr', why: 'Khác hệ cũ. Người dùng đã chốt giữ như hệ mới.' },
    cr: { label: 'Khác do CR', tone: 'cr', why: 'Khác hệ cũ vì có CR.' },
    unknown: { label: 'Chưa xác minh', tone: 'open', why: 'Chưa có kết quả chạy hợp lệ.' },
    control: { label: 'Khớp, đối chứng', tone: 'legacy', why: 'Case giống hệ cũ, gần nhất với từng nhóm nguyên nhân. Dùng để thấy thao tác bình thường vẫn đúng.' },
    same: { label: 'Khớp', tone: 'same' },
};

function groupOf({ r, open, excluded, cause, violated, unverified, exclusions }) {
    if (unverified || !r || r.old?.error || r.new?.error) return 'unknown';
    if (!open.length && violated) return 'ng';
    if (!open.length) return excluded.some((name) => exclusions[name].cr) ? 'cr' : 'same';
    if (!cause) return 'fresh';
    if (cause.decided) return 'decided';
    if (cause.cr) return 'cr';
    if (cause.platform) return 'platform';
    return cause.ask ? 'ask' : 'ng';
}

export function verdictsOf(config, results) {
    const causeOf = new Map(config.causes.flatMap((k) => k.cases.map((id) => [id, k])));
    const violatedOf = new Map(config.causes.flatMap((k) => (k.againstCr ?? []).map((id) => [id, k])));
    return config.cases.filter((c) => !(c.id in config.skip)).map((c) => {
        const r = results.get(c.id);
        const diff = r ? judge(config, c, r) : [];
        const open = openGaps(diff);
        const excluded = [...new Set(diff.filter((d) => d.excluded).map((d) => d.excluded))];
        const [cause, violated, unverified] = [causeOf.get(c.id), violatedOf.get(c.id), config.unverified[c.id]];
        const group = groupOf({ r, open, excluded, cause, violated, unverified, exclusions: config.exclusions });
        return { id: c.id, sid: c.sid, c, r, open, excluded, group, cause: open.length ? cause : violated, note: unverified ?? (r ? undefined : 'Chưa chạy') };
    });
}
