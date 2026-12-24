import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';

export const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const linesOf = (run) => [...new Set(run.snaps?.at(-1).lines ?? [])];

const images = {};
export const imageCount = () => Object.keys(images).length;
export const image = (file, label) => {
    if (!existsSync(file)) throw new Error(`thiếu ảnh ${file}`);
    const bytes = readFileSync(file);
    if (bytes[0] !== 0xff || bytes[1] !== 0xd8 || bytes.at(-2) !== 0xff || bytes.at(-1) !== 0xd9) throw new Error(`ảnh hỏng ${file}`);
    const key = createHash('sha1').update(bytes).digest('hex').slice(0, 12);
    images[key] ??= bytes.toString('base64');
    return `<button class="shot" type="button" aria-label="Phóng to ảnh: ${esc(label)}"><img data-k="${key}" width="1700" height="1000" alt="${esc(label)}"></button>`;
};
const FAILED = /できません|誤り|エラー|必須|選択されて|存在し(ない|ません)|超えて|されていません|指定してください/;
const DONE = /しました。/;
export const resultBox = (run, wrote, translate) => {
    if (run.error) return `<div class="res err"><b>Không chạy được</b><p>${esc(run.error)}</p></div>`;
    const lines = linesOf(run);
    const state = lines.some((l) => FAILED.test(l)) ? ['err', 'Báo lỗi'] : lines.some((l) => DONE.test(l)) ? ['done', 'Thành công'] : ['none', lines.length ? 'Không thực hiện lệnh' : 'Không có thông báo'];
    const text = lines.map((l) => `<p>${esc(translate(l))}<span lang="ja">${esc(l)}</span></p>`).join('');
    const db = wrote.length ? `<details><summary>Có ghi DB: ${wrote.length} giá trị đổi</summary><pre>${esc(wrote.join('\n'))}</pre></details>` : '<p class="db">Thao tác của A không ghi DB</p>';
    return `<div class="res ${state[0]}"><b>${state[1]}</b>${text}${db}</div>`;
};

export const page = ({ title, intro, filters, screens = [], rows, body }) => `<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${title}</title>
<style>
:root{--ink:#1d2733;--mute:#5b6775;--line:#d5dbe2;--ok:#1b6e3c;--okbg:#eaf5ee;--ng:#a8231c;--ngbg:#fcedeb;--wait:#8a5300;--waitbg:#fdf3e1;--plain:#eef1f4}
*{box-sizing:border-box}body{font:15px/1.55 "Segoe UI",sans-serif;color:var(--ink);background:#fff;margin:0 auto;padding:28px 24px 80px;max-width:1880px}
h1{font-size:26px;margin:0 0 6px}h2{font-size:20px;margin:52px 0 4px;padding-top:14px;border-top:3px solid var(--ink)}h3{font-size:16px;margin:32px 0 2px}h4{font-size:14px;margin:0 0 6px}
p{margin:4px 0;max-width:95ch}table{border-collapse:collapse;margin:12px 0;width:100%;max-width:1200px}th,td{border-bottom:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}
a{color:#174ea6}code{font-size:13px;color:var(--mute)}.meta{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:10px}
.v{font-weight:600;font-size:13px;padding:2px 8px;border-radius:4px;white-space:nowrap}.v.cr,.v.legacy{color:var(--ok);background:var(--okbg)}.v.open{color:var(--wait);background:var(--waitbg)}.v.broke{color:var(--ng);background:var(--ngbg)}.v.same{color:var(--mute);background:var(--plain)}
.bar{position:sticky;top:0;z-index:1;background:#fff;padding:10px 0;display:flex;gap:8px;flex-wrap:wrap;border-bottom:1px solid var(--line)}.bar button{font:inherit;font-size:14px;padding:5px 12px;border:1px solid var(--line);border-radius:4px;background:#fff;color:var(--ink);cursor:pointer}.bar button[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:#fff}
.why{margin-bottom:10px}article{scroll-margin-top:64px}.cols{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.cols>section{display:flex;flex-direction:column}
.res{padding:8px 12px;border-radius:4px;margin-bottom:8px;flex:1;background:var(--plain)}.res.err{background:var(--ngbg)}.res.err>b{color:var(--ng)}.res.done{background:var(--okbg)}.res.done>b{color:var(--ok)}
.res span{display:block;font-size:12px;color:var(--mute)}.db,summary{font-size:13px;font-weight:600}summary{cursor:pointer}pre{font-size:12px;overflow:auto;max-height:220px;margin:4px 0}
.shot{display:block;padding:0;border:1px solid var(--line);background:none;cursor:zoom-in;width:100%}.shot img{display:block;width:100%;height:auto}
dialog{border:0;padding:0;max-width:98vw;max-height:98vh}dialog img{display:block;max-width:98vw;max-height:98vh;width:auto;height:auto;cursor:zoom-out}dialog::backdrop{background:#000b}[hidden]{display:none}
.cols.two{grid-template-columns:repeat(2,minmax(0,1fr))}.bar select{font:inherit;font-size:14px}
@media(max-width:900px){table{display:block;overflow-x:auto}.cols,.cols.two{grid-template-columns:1fr}}
${screens.map((x) => `body[data-screen=${x}] [data-s]:not([data-s=${x}]){display:none}\n`).join('')}</style></head><body>
<h1>${title}</h1>
${intro}
<nav class="bar" aria-label="Lọc theo kết quả">${filters.map(([g, t]) => `<button type="button" data-f="${g}" aria-pressed="${g === ''}">${t}</button>`).join('')}${screens.length ? `<select aria-label="Lọc theo màn" onchange="document.body.dataset.screen=this.value"><option value="">Mọi màn</option>${screens.map((x) => `<option>${x}</option>`).join('')}</select>` : ''}</nav>
<table><thead><tr><th>Tình huống</th><th>Màn</th><th>Kết quả</th></tr></thead><tbody>${rows}</tbody></table>
${body}
<dialog aria-label="Ảnh phóng to"></dialog>
<script type="application/json" id="shots">${JSON.stringify(images)}</script>
<script>
const shots=JSON.parse(document.getElementById('shots').textContent),d=document.querySelector('dialog');
const show=(img)=>{img.src='data:image/jpeg;base64,'+shots[img.dataset.k]};
const seen=new IntersectionObserver((es)=>es.forEach((e)=>{if(e.isIntersecting){show(e.target);seen.unobserve(e.target)}}),{rootMargin:'1500px'});
document.querySelectorAll('img[data-k]').forEach((i)=>seen.observe(i));
document.addEventListener('click',(e)=>{const f=e.target.closest('[data-f]'),b=e.target.closest('.shot');
if(f){document.querySelectorAll('[data-f]').forEach((x)=>x.setAttribute('aria-pressed',x===f));document.querySelectorAll('tr[data-g],section[data-g]').forEach((x)=>{x.hidden=!!f.dataset.f&&x.dataset.g!==f.dataset.f})}
else if(b){show(b.firstChild);d.replaceChildren(b.firstChild.cloneNode());d.showModal()}else if(d.open)d.close()});
</script>
</body></html>`;
