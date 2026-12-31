# Cấu hình một module cho bộ chạy

Mỗi module có một thư mục (mặc định `works/parity/{GROUP}/`) gồm `parity.config.mjs`, file case và hai adapter. Bộ chạy nằm ở `skills/legacy-parity-check/scripts/`. Cần Node 20 trở lên, Playwright, và Docker nếu có case ghi DB.

## Lệnh

| Việc | Lệnh |
|---|---|
| Kiểm môi trường | `node run-all.mjs <module> --check` |
| Lượt đủ | `node run-all.mjs <module> --name r1` |
| Một phần | thêm `--cause K`, `--screen S1,S2`, `--cases id1,id2` hoặc `--filter regex` |
| Dùng lại hệ cũ | thêm `--reuse r1` |
| Chỉ hệ mới | thêm `--only new` |
| Chạy tiếp lượt bị ngắt | `node run-all.mjs <module> --resume r1` |
| Kiểm các cổng theo thứ tự | `node check-flows.mjs <module> [--stage cr\|read\|compare\|cases]` (exit 1 khi còn thiếu, dừng ở cổng đầu tiên còn thiếu) |
| Đóng băng bộ case | `node check-flows.mjs <module> --freeze` (chỉ khi mọi cổng đủ, ghi `cases.lock.json`) |
| Đối chiếu ngược một lượt | `node check-flows.mjs <module> --run r1` |
| So hai lượt | `node compare-runs.mjs <module> r1 r2` (exit 1 khi có case đổi) |
| Báo cáo | `node report-html.mjs <module> r2 <file.html> [--before r1]` |

`run-all.mjs` exit 0 khi mọi case đã chạy xong, kể cả có case lệch. Đọc số `lệch` để biết NG. Kết quả ở `<module>/out/<tên lượt>/`: `summary.json`, `results/`, `shots/`, `db-writes.log`.

- **Kết luận:** chỉ lượt đủ, không lỗi, không dùng lại hệ cũ, và hệ mới không phải dev server mới in "dùng được để kết luận".
- **Khóa:** file ở `~/.fe-kit/parity-locks/`, một file cho mỗi DB. Lượt sau thấy khóa của tiến trình đã chết thì trả lại dữ liệu của case đang dở rồi mới chạy.
- **Code đổi giữa lượt:** dừng sau case hiện tại. Không chạy tiếp được, phải chạy lượt mới.
- **`--reuse` bỏ qua hệ cũ** khi trùng ngày, dữ liệu DB hệ cũ (`db.signature`), bước case và code của bộ chạy, và có đủ ảnh.

## `parity.config.mjs`

```js
export default {
    name: 'XX10',
    launch: () => chromium.launch(),
    sides: {
        old: { url: 'http://localhost:8080/app', file: './legacy.mjs', open: 'legacyPage' },
        new: { url: 'http://localhost:5173', file: './renew.mjs', open: 'renewPage' },
    },
    code: ['../../../api/app', '../../../web/src'],
    own: ['legacy/XX10/XX1010.java', 'web/src/pages/xx10/xx1010'],
    startup: ['web/src/main.tsx', 'web/src/shared/query-config.ts'],
    platform: '../platform.json',
    cases: CASES,
    skip: { 'XX1010-EXPORT': 'luồng xuất xoá dữ liệu, cần DB backup' },
    db: {
        old: { kind: 'sqlserver', container: 'legacy-sql', database: 'app' },
        new: { kind: 'postgres', container: 'new-db', database: 'app' },
        groupColumn: 'ORDER_NO',
        tables: {
            ORDERS: { key: ['ORDER_NO', 'LINE_NO'] },
            HISTORY: { key: ['LINE_NO'], where: (orders) => `LINE_NO IN (SELECT LINE_NO FROM ORDERS WHERE ORDER_NO IN (${orders}))`, appendOnly: true, restore: false },
        },
        signature: /^(M_.*|ORDERS)$/,
    },
    causes: [{ key: 'A', title: '…', effect: '…', cases: ['XX1010-DEL-1'] }],
    exclusions: { 'CR-12': { cr: true, why: '…' } },
    translate: (line) => TEXT[line],
};
```

| Khoá | Ý nghĩa |
|---|---|
| `sides.*.url` | Phải là `localhost`. `file` là adapter, phải tự đủ trong một file vì `--reuse` băm file này |
| `code` | Thư mục git của hệ mới cần theo dõi |
| `own` | File và thư mục riêng của màn ở cả hai hệ, tính từ gốc repo. Mọi file trong đó phải có trong `inventory.json` |
| `startup` | File cấu hình tự chạy của hệ mới, tính từ gốc repo |
| `platform` | File luật nền dùng chung cho mọi module |
| `root` | Gốc repo. Mặc định là gốc git của thư mục module |
| `severity` | Tiêu chí chặn MR: `{ mã: { blocks, text } }`. Mặc định: `data`, `result`, `access`, `stuck` chặn, `minor` không chặn (`lib/module-config.mjs`). Khoá khi đóng băng case |
| `skip` | Case không chạy được, kèm lý do. Báo cáo luôn in ra |
| `parallel`, `processMb` | Số tiến trình tối đa (2) và RAM cho mỗi tiến trình (1200 MB). Thiếu RAM thì tự giảm |
| `stages`, `shardOf(case, base)` | Chia nhóm. `base` là `master`, `write` hoặc `read`. Mỗi phần tử của `stages` là các nhóm chạy song song. Hai nhóm song song không được ghi cùng một đơn |
| `db.tables` | `key`; `where` khi bảng không có `groupColumn`; `appendOnly` cho bảng chỉ thêm dòng; `watch: false` để không so; `restore: false` để không trả lại |
| `db.volatile` | Regex tên cột có giá trị khác nhau mỗi lần chạy |
| `db.master`, `db.reloadMasters` | Regex bảng master, và cách làm mỗi hệ nạp lại master: `{ old: async ({ tables, write, pause }) => …, new: … }` |
| `db.strays` | `{ tables, columns, where }`: tìm dòng bị ghi ngoài phạm vi case |
| `db.signature` | Regex bảng hệ cũ quyết định `--reuse`. Bỏ bảng chỉ thêm dòng ra, nếu không lần nào cũng phải chạy lại hệ cũ |
| `align(c, a, b)` | Sửa hai ảnh chụp trạng thái trước khi so, vd bỏ dòng có dữ liệu lệch ở hai DB |
| `extraFacets(c, snap)` | Mặt so thêm. Tên bắt đầu bằng số của mặt ở §5.3 |
| `excuse({ c, facet, old, new, a, b })` | Trả tên trong `exclusions` khi khác biệt được phép |
| `exclusions` | Khoá của loại trừ do CR phải trùng `code` trong `cr.json`, để đối chiếu ngược được |
| `causes[]` | `key, title, effect, cases, severity, proof`, thêm `platform` (mã luật nền, không tính cho màn), `cr`, `decided` (ngày người dùng chốt giữ), `ask` (câu cần chốt), `againstCr` (case giống hệ cũ nhưng trái CR) |
| `storyOf(c)`, `translate(line)` | Chữ cho báo cáo. `translate` trả `undefined` khi chưa có bản dịch, báo cáo sẽ dừng và liệt kê |

## Các file so sánh

Đặt cạnh `parity.config.mjs`. `cases` để rỗng (`[]`) cho tới khi cổng `compare` đủ.

`cr.json`: `sources` là bản lưu nguyên văn của nguồn CR, `item` là regex bắt mã từng mục (nhóm 1), `prefix` thêm vào trước mã. Mỗi mục có đúng một dòng.

```json
{
  "sources": [{ "file": "cr/common.md", "item": "^## (\\d+)\\.", "prefix": "COMMON-" }],
  "rows": [
    { "code": "COMMON-1", "applies": true, "source": "cr/common.md:3", "text": "đổi nhãn 室コード" },
    { "code": "COMMON-2", "applies": false, "source": "cr/common.md:9", "why": "màn không có ô ngày" }
  ]
}
```

Thêm `noDiff` (lý do kèm `path:line`) vào dòng có áp mà hệ cũ vốn đã như vậy.

`inventory.json`: `side` là `old` / `new`. `role` là `own`, `shared` hoặc `startup`. File `shared` cần `parts`.

```json
[{ "file": "legacy/XX10/XX1010.java", "side": "old", "role": "own", "sha256": "…", "lines": 420, "ids": ["E05", "B12", "B13"] },
 { "file": "web/src/hooks/use-export.ts", "side": "new", "role": "shared", "parts": ["useExport.start"], "sha256": "…", "lines": 131, "ids": ["N07"] }]
```

`flows.json`: ô của bảng nằm trong flow, ID của ô là `{flow}.{trạng thái}`.

```json
{
  "states": [{ "id": "S01", "name": "popup đang mở", "at": ["web/src/pages/xx10/xx1010/form.tsx:31"] }],
  "notState": { "web/src/hooks/use-export.ts:12": "hàm màn không gọi" },
  "flows": [{
    "id": "F06", "action": "Bấm 削除", "from": ["E05", "B12", "N07"],
    "steps": [{ "id": "F06.1", "kind": "check", "verdict": "differ",
      "old": { "text": "đơn đã khoá: M0012, không ghi", "at": "legacy/XX10/XX1010.java:210" },
      "new": { "text": "không kiểm tra khoá", "at": "api/app/XX1010Service.php:88" } }],
    "cells": {
      "S01": { "old": "đóng", "new": "mở", "at": "web/src/pages/xx10/xx1010/form.tsx:31", "verdict": "differ" },
      "S02": { "platform": "PL5" }
    },
    "still": { "ids": ["S03", "S04"], "why": "hai hệ không đọc hay ghi trong event này, …:40-60" }
  }],
  "skipped": { "B13": "không tới được, legacy/XX10/XX1010.java:230" }
}
```

- `verdict`: `same`, `differ`, `unknown`. Hệ không có bước đó thì ghi `null`, và verdict không được là `same`.
- `cr`: mã CR quyết định bước hoặc ô đó.
- `platform.json`: `[{ "id": "PL5", "rule": "Back đổi cả trang", "verdict": "differ", "source": "module XX10, lượt r1, case …" }]`. Luật `unknown` làm cổng `compare` còn thiếu.
- `cases.lock.json` do `--freeze` ghi, không sửa tay.

Case trong `skip` không được tính là đã phủ.

## Case

```js
{ id: 'XX1010-DEL-1', sid: 'XX1010', title: 'Xoá đơn đã khoá', ids: ['F06.1', 'F06.S01'],
  orders: ['1001'],
  fixture: [{ table: 'ORDERS', set: { LOCKED: '1' }, where: { ORDER_NO: '1001' } }],
  steps: [['open', 'XX1010'], ['set', 'orderNo', '1001'], ['click', 'delete', ['ok']]] }
```

- `orders`: mọi giá trị `groupColumn` mà case có thể ghi. Bộ chạy lưu giá trị gốc, so cột đã ghi, rồi trả lại bằng `UPDATE`. Dòng mới và dòng mất không trả lại được: chúng nằm ở `left` trong `summary.json`.
- `fixture`, `cleanup`: `UPDATE` trước và sau case. Case đổi master bắt buộc có `cleanup`.
- `ids`: bắt buộc. Là bước (`F06.1`), ô (`F06.S01`), hoặc ID trong `inventory.json`. Case phủ một flow khi trỏ tới bước hoặc ô của flow đó.
- `added`: bắt buộc cho case thêm sau khi đóng băng: `{ kind: 'bug' | 'cr' | 'branch', source: '…' }`.
- `allow`: `{ '5 rows': 'CR-12' }` hoặc `{ '2:5 rows': 'CR-12' }` (có số bước). Khác biệt chỉ về toàn góc hoặc khoảng trắng có tên riêng, vd `'5 rows width'`, và cần mục riêng.
- Case một phía: thêm `side: 'new'` và `expect({ snaps, db, at, want, says })`.
- Bước có sẵn: `sql`, `hold` (giữ khoá 5 giây), `tab`, `only`, `snap`. Bước khác gọi hàm cùng tên của adapter. Trạng thái được chụp sau `open`, `click`, `enter`, `link`, `f5`, `back`, `forward`, `snap`, và sau bước cuối của case. Bước khác ở giữa case thì thêm `snap` ngay sau nó.

## Adapter

Hàm `open` nhận `browser`, đăng nhập, trả về object có `page`, `name` (`old` / `new`), `second()` (mở tab), `close()`, `snap()` và các bước của case. `hooks: {}` là tuỳ chọn: bộ chạy gán `hooks.dialog(page)` để chụp hộp thoại vẽ trong trang.

`snap()` trả: `dialogs`, `lines`, `red`, `dis`, `shown` (mảng), `table`, `errorPage` (boolean), `vals`, `max` (object theo tên ô), `rows` (mảng dòng), `popups`, và `exports` khi màn có xuất file. Gọi `snap()` xong thì `dialogs`, `popups` và `exports` về rỗng.

- Trả chữ gốc của màn. Không trim, không đổi toàn góc, không gộp khoảng trắng.
- `exports`: mảng `{ params, lines }` của mỗi batch hoặc file mới kể từ lần `snap()` trước. `snap()` tự tìm batch mới, không chờ case gọi. Nhờ vậy CSV tạo từ URL, F5 hay Back cũng được so. Bỏ mã batch và giờ chạy khỏi giá trị trả về.
