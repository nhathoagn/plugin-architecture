// node report-html.mjs <module dir> <run> <output.html> [--before <run>]
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { parseArgs } from 'node:util';
import { esc, image, imageCount, page, resultBox } from './lib/case-page.mjs';
import { judge, openGaps } from './lib/diff.mjs';
import { loadModule } from './lib/module-config.mjs';
import { readResults, runDirOf } from './lib/run-store.mjs';
import { GROUPS, verdictsOf } from './lib/verdicts.mjs';

const FACETS = { 1: 'Thông báo', 2: 'Ô đỏ', 3: 'Trạng thái ô, nút, bảng', 4: 'Giá trị ô', 5: 'Dữ liệu', 6: 'Dữ liệu ghi DB', 7: 'Điều hướng, cửa sổ, file', r: 'Chạy' };
const { positionals: [moduleDir, name, output], values: { before } } = parseArgs({ allowPositionals: true, options: { before: { type: 'string' } } });
if (!output) throw new Error('cần: node report-html.mjs <thư mục module> <lượt> <file.html> [--before <lượt>]');
const config = await loadModule(moduleDir);
const dir = runDirOf(config, name);
const summary = JSON.parse(readFileSync(join(dir, 'summary.json'), 'utf8'));
const earlier = before ? readResults(runDirOf(config, before)) : new Map();
const items = verdictsOf(config, readResults(dir));

const sharedStart = (a, b) => { let i = 0; while (i < a.length && a[i] === b[i]) i += 1; return i; };
for (const cause of new Set(items.map((i) => i.cause).filter(Boolean))) {
    const sample = items.find((i) => i.cause === cause);
    const near = items.filter((i) => i.sid === sample.sid && !i.c.side && ['same', 'control'].includes(i.group)).sort((a, b) => sharedStart(b.id, sample.id) - sharedStart(a.id, sample.id))[0];
    if (near) near.group = 'control';
}
for (const i of items) {
    const was = earlier.get(i.id);
    i.was = was?.new && !i.open.length && i.r?.new && openGaps(judge(config, i.c, was)).length ? was.new : undefined;
}

const untranslated = new Set();
const translate = (line) => config.translate?.(line) ?? (untranslated.add(line), '');
const story = (c) => config.storyOf?.(c) ?? c.title;
const clean = (s) => esc(s.replaceAll('`', ''));
const reason = ({ cause, excluded, note }) => {
    const parts = excluded.map((n) => `<b>${clean(n)}.</b> ${clean(config.exclusions[n].why)}`);
    if (cause) parts.unshift(`<b>${clean(cause.title)}.</b> ${clean(cause.effect)}${cause.ask ? ` <b>Cần chốt:</b> ${clean(cause.ask)}` : ''}${cause.cr ? ` <b>CR:</b> ${clean(cause.cr)}` : ''}${cause.decided ? ` <b>Đã chốt:</b> ${clean(cause.decided)}` : ''}`);
    if (note) parts.push(clean(note));
    return parts.map((p) => `<p class="why">${p}</p>`).join('');
};
const short = (v) => { const s = typeof v === 'string' ? v : JSON.stringify(v ?? ''); return s.length > 200 ? `${s.slice(0, 200)}…` : s; };
const gaps = ({ open, c }) => (open.length ? `<details><summary>Chỗ khác nhau: ${open.length}</summary><table><thead><tr><th>Mặt</th><th>${c.expect ? 'Mong đợi' : 'Hệ cũ'}</th><th>${c.side === 'old' ? 'Hệ cũ' : 'Hệ mới'}</th></tr></thead><tbody>${open.map((d) => `<tr><td>${FACETS[String(d.facet)[0]] ?? esc(d.facet)}</td><td>${esc(short(d.old))}</td><td>${esc(short(d.new))}</td></tr>`).join('')}</tbody></table></details>` : '');
const asked = (run) => {
    const texts = (run.snaps ?? []).flatMap((s) => s.dialogs).filter((t) => /^(alert|confirm): /.test(t));
    return texts.length ? `<p class="db">Hộp thoại (chỉ có chữ):</p>${texts.map((t) => `<p><span lang="ja">${esc(t)}</span></p>`).join('')}` : '';
};
const writtenByB = (c) => new Set(c.steps.filter(([op]) => op === 'sql' || op === 'hold').flatMap(([, e]) => [e].flat()).flatMap((e) => Object.keys(e.set).map((column) => `${e.table} ${column}`)));
const wroteByA = (c, { db = [] }) => {
    const byB = writtenByB(c);
    return db.some((l) => !byB.has(`${l.split(' ')[0]} ${l.split(' ').at(-1).split('=')[0]}`)) ? db : [];
};
const column = (i, [label, runDir, side, run]) => `<section><h4>${label}</h4>${resultBox(run, wroteByA(i.c, run), translate)}${asked(run)}${run.error ? '' : image(join(runDir, 'shots', `${i.id}-${side}-end.jpg`), `${label}, ${i.id}`)}</section>`;
const article = (i) => {
    const columns = [['Hệ cũ', dir, 'old', i.r?.old], ['Hệ mới, trước khi sửa', before && runDirOf(config, before), 'new', i.was], ['Hệ mới', dir, 'new', i.r?.new]].filter(([, , , run]) => run);
    return `<article id="${i.id}" data-s="${i.sid}" data-g="${i.group}"><h3>${esc(story(i.c))}</h3><p class="meta"><code>${i.id}</code><span class="v ${GROUPS[i.group].tone}">${GROUPS[i.group].label}</span>${i.was ? '<span class="v legacy">Vừa sửa</span>' : ''}</p>${reason(i)}${gaps(i)}<div class="cols${columns.length < 3 ? ' two' : ''}">${columns.map((x) => column(i, x)).join('')}</div></article>`;
};

const inGroup = (g) => items.filter((i) => i.group === g);
const used = Object.keys(GROUPS).filter((g) => inGroup(g).length);
const fixed = inGroup('same').filter((i) => i.was);
const section = (g, title, why, list) => `<section class="group" data-g="${g}"><h2>${title} (${list.length})</h2>${why ? `<p>${why}</p>` : ''}${list.map(article).join('')}</section>`;
const body = used.filter((g) => g !== 'same').map((g) => section(g, GROUPS[g].label, GROUPS[g].why, inGroup(g))).join('') + (fixed.length ? section('same', 'Vừa sửa, nay khớp hệ cũ', '', fixed) : '');
if (untranslated.size) throw new Error(`chưa dịch:\n${[...untranslated].join('\n')}`);
const linked = (i) => i.group !== 'same' || i.was;
const rows = used.flatMap(inGroup).map((i) => `<tr data-g="${i.group}" data-s="${i.sid}"><td>${linked(i) ? `<a href="#${i.id}">${esc(story(i.c))}</a>` : esc(story(i.c))}</td><td>${i.sid}</td><td><span class="v ${GROUPS[i.group].tone}">${GROUPS[i.group].label}</span></td></tr>`).join('');
const skipped = Object.entries(config.skip);
const html = page({
    title: `${config.name}: so hệ cũ và hệ mới, ${name}`,
    intro: `<p><b>${items.length} case:</b> ${used.map((g) => `${inGroup(g).length} ${GROUPS[g].label}`).join(', ')}.</p>
<p>${summary.conclusive ? 'Lượt đủ, chạy cả hai hệ.' : '<b>Lượt một phần. Không dùng để kết luận.</b>'}${skipped.length ? ` Không chạy ${skipped.length} case: ${skipped.map(([id, why]) => `<code>${id}</code> ${clean(why)}`).join(', ')}.` : ''}</p>
<p>Có ảnh: case khác hệ cũ, vừa sửa và đối chứng. Ảnh chụp ở cuối thao tác. Bấm vào ảnh để phóng to.</p>`,
    filters: [['', `Tất cả ${items.length}`], ...used.map((g) => [g, `${GROUPS[g].label} ${inGroup(g).length}`])],
    screens: [...new Set(items.map((i) => i.sid))],
    rows,
    body,
});
const count = (html.match(/<tr data-g=/g) ?? []).length;
if (count !== items.length) throw new Error(`bảng có ${count} dòng, kết quả có ${items.length} case`);
writeFileSync(output, html);
console.log(JSON.stringify(Object.fromEntries(used.map((g) => [g, inGroup(g).length]))), `case ${items.length}, ảnh ${imageCount()}, ${(html.length / 1048576).toFixed(1)} MB`);
