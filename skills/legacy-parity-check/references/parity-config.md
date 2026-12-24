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
| So hai lượt | `node compare-runs.mjs <module> r1 r2` (exit 1 khi có case đổi) |
| Báo cáo | `node report-html.mjs <module> r2 <file.html> [--before r1]` |

`run-all.mjs` exit 0 khi mọi case đã chạy xong, kể cả có case lệch. Đọc số `lệch` để biết NG. Kết quả ở `<module>/out/<tên lượt>/`: `summary.json`, `results/`, `shots/`, `db-writes.log`.

- **Kết luận:** chỉ lượt đủ, không lỗi, không dùng lại hệ cũ mới in "dùng được để kết luận".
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
| `causes[]` | `key, title, effect, cases`, thêm `cr`, `decided` (ngày người dùng chốt giữ), `ask` (câu cần chốt), `againstCr` (case giống hệ cũ nhưng trái CR) |
| `storyOf(c)`, `translate(line)` | Chữ cho báo cáo. `translate` trả `undefined` khi chưa có bản dịch, báo cáo sẽ dừng và liệt kê |

## Case

```js
{ id: 'XX1010-DEL-1', sid: 'XX1010', title: 'Xoá đơn đã khoá', ids: ['E05', 'B12'],
  orders: ['1001'],
  fixture: [{ table: 'ORDERS', set: { LOCKED: '1' }, where: { ORDER_NO: '1001' } }],
  steps: [['open', 'XX1010'], ['set', 'orderNo', '1001'], ['click', 'delete', ['ok']]] }
```

- `orders`: mọi giá trị `groupColumn` mà case có thể ghi. Bộ chạy lưu giá trị gốc, so cột đã ghi, rồi trả lại bằng `UPDATE`. Dòng mới và dòng mất không trả lại được: chúng nằm ở `left` trong `summary.json`.
- `fixture`, `cleanup`: `UPDATE` trước và sau case. Case đổi master bắt buộc có `cleanup`.
- `allow`: `{ '5 rows': 'CR-12' }` hoặc `{ '2:5 rows': 'CR-12' }` (có số bước).
- Case một phía: thêm `side: 'new'` và `expect({ snaps, db, at, want, says })`.
- Bước có sẵn: `sql`, `hold` (giữ khoá 5 giây), `tab`, `only`, `snap`. Bước khác gọi hàm cùng tên của adapter. Trạng thái được chụp sau `open`, `click`, `enter`, `link`, `f5`, `back`, `snap`.

## Adapter

Hàm `open` nhận `browser`, đăng nhập, trả về object có `page`, `name` (`old` / `new`), `second()` (mở tab), `close()`, `snap()` và các bước của case. `hooks: {}` là tuỳ chọn: bộ chạy gán `hooks.dialog(page)` để chụp hộp thoại vẽ trong trang.

`snap()` trả: `dialogs`, `lines`, `red`, `dis`, `shown` (mảng), `table`, `errorPage` (boolean), `vals`, `max` (object theo tên ô), `rows` (mảng dòng), `popups`. Gọi `snap()` xong thì `dialogs` và `popups` về rỗng.
