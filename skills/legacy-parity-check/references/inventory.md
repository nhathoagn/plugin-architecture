# Khung kiểm kê file (§A và §B)

Dùng ở §4 của `SKILL.md`. Đường dẫn dưới đây là ví dụ. Rule dự án thắng.

Vai của file trong `inventory.json`: A1, B1, B2 (phần có tên màn) là `own`. A2, A3, A4, A5 và component, hook, service dùng chung là `shared`. B4 là `startup`.

## §A. Hệ cũ

### A1. File riêng của từng màn `{SID}`

Liệt kê đủ và ghi tổng số dòng của từng file:

- Servlet / controller Java: `dev/java/src/tvmk/tscrum/{GROUP}/{SID}.java`
- Template HTML và partial kèm theo (vd `listRecord.html`, template phụ): `dev/template/tvmk/tscrum/{GROUP}/{SID}/*.html` (ghi rõ các dòng chứa JS nội tuyến)
- Toàn bộ file SQL riêng của màn: `dev/template/tvmk/tscrum/{GROUP}/{SID}/*.sql`
- Danh sách toàn bộ `event` của từng `{SID}` (xem chỗ đọc `event` và giá trị mặc định trong `{SID}.java`) và các chế độ / tham số mở màn (`schActKb`, `qs*`... từ menu hoặc từ màn khác).

### A2. Code dùng chung mà các `{SID}` gọi tới

Đi từ lời gọi trong file riêng. Đọc trọn từng hàm được gọi và hàm mà nó gọi tiếp, không đọc phần còn lại của file. Ghi tên hàm vào `parts`:

- Toàn bộ class dùng chung được `import` hoặc gọi trực tiếp: `*SB.java`, `subcoms*.java`, `util/*.java` cùng các file `.sql` mà chúng gọi.
- File JS dùng chung mà HTML nạp qua `<SCRIPT SRC="...">` (vd `usrComs.js`): ghi rõ từng hàm được gọi.
- Toàn bộ `Mst*.java` mà các `{SID}` sử dụng cùng `select.sql` tương ứng (`dev/template/tvmk/tscrum/master/Mst*/select.sql`). Ghi lại mã tham số từng lần gọi (vd `selectParentKey(...)`, mã nhóm của `MstTMS00050LAB` / `MstTMS00060LAB`...).

### A3. Framework (validate ngầm và luồng event)

Trong thư mục framework hệ cũ (vd `dev/decompile/yh/yh/yhFramework/`), đọc để nắm validate tự sinh (bắt buộc, maxlength, định dạng ngày) và cách hiện message. Phần này giống nhau giữa các màn: đọc phần màn gọi tới một lần, ghi tóm tắt kèm `path:line` vào `{thư mục báo cáo chung}/framework.md` (mặc định `works/parity/framework.md`). Màn sau dùng lại, chỉ đọc file chưa có trong đó:

- `field/`: `Field.java`, `FieldText.java`, `FieldDate.java`, `FieldSelect.java`, `FieldSet.java`, `FieldSetHTML.java`, `FieldHidden.java`, `FieldButton.java` (và các `Field*.java` khác mà `{SID}` khởi tạo).
- `servlet/AppServlet.java`: dispatch, `ErrorPage`.
- `util/AppMessage.java`, `util/AppMessageSet.java`: header, cách gộp message.
- `master/MstUser.java` (nếu `{SID}` dùng).
- `batch/onlineBatch/OnlineBatchManager.java` (nếu `{SID}` có khởi tạo → xác nhận có dùng thật hay không).

### A4. Cấu hình và message

- `dev/conf/message.xml`: các key riêng của `{GROUP}.{SID}.*`, key chung (`H*`, `M000*`), và kiểm tra xem `{SID}` có dùng ké key của màn anh em cùng `{GROUP}` không.
- `dev/master/yh/yhFramework/master/MstServlet.xml`: quyền `PERMISSION`, `AUTHENTICATION`, mapping class của `{SID}`.
- `dev/master/yh/yhFramework/master/MstWebFlow.xml`: luồng chuyển màn trước/sau liên quan tới `{SID}`.
- `dev/master/yh/yhFramework/master/MstMenu.xml` và `dev/master/tvmk/tscrum/menu/MstMenuItem.xml`: mục menu và tham số mở màn.
- `dev/web/WEB-INF/web.xml`: mapping servlet của `{SID}` (nếu có).

### A5. Màn liên quan — chỉ đọc phần giao tiếp

- Popup mở từ `{SID}` (vd `SA10/SA1030` qua `refSeiban`): chỉ đọc tham số nhận/trả.
- Màn trước hoặc màn đích gọi qua lại với `{SID}` (theo `MstWebFlow.xml` hoặc link trong `.html`): chỉ ghi cách mở và tham số truyền.

### A6. Ngoài phạm vi (có bằng chứng)

- Liệt kê các màn anh em hoặc file khác trong `/{GROUP}/` không thuộc danh sách `{SID}` đầu vào, kèm bằng chứng chỉ nơi khác dùng để tránh đọc nhầm hoặc sót nhầm.

### A7. Cổng chống sót file

Chạy các lệnh kiểm kê sau trên thư mục hệ cũ (thay `{GROUP}` và `{SID}` bằng danh sách màn đang soát; với nhiều màn dùng dạng `{SID1,SID2}` / `(SID1|SID2)`). Mỗi kết quả phải khớp một dòng của §A; kết quả lạ thì đọc thêm và ghi vào báo cáo:

```bash
cd dev
grep -nE 'getLocalTemplate|getTemplate\(' java/src/tvmk/tscrum/{GROUP}/{SID}.java
grep -ohE '\bMst[A-Za-z0-9_]+\b' java/src/tvmk/tscrum/{GROUP}/{SID}.java | sort -u
grep -nE '^import' java/src/tvmk/tscrum/{GROUP}/{SID}.java
grep -nE 'new [A-Z][A-Za-z0-9_]+\(' java/src/tvmk/tscrum/{GROUP}/{SID}.java | grep -vE 'new (String|Html|HTML|Field|App|Text|Hash|Array|Date|Simple|Decimal|URL)'
grep -noE 'SRC="[^"]+"|selectUrl\([^)]*\)' template/tvmk/tscrum/{GROUP}/{SID}/*.html
grep -noE 'AppMessage\(logic, "[^"]+"' java/src/tvmk/tscrum/{GROUP}/{SID}.java
grep -rlE '{SID_REGEX}' java/src template web conf master | grep -v '/{GROUP}/'
```

*(Trên Windows PowerShell không hỗ trợ brace `{A,B}` hoặc thiếu `grep`: truyền từng đường dẫn trực tiếp hoặc dùng `rg` / Python tương đương.)*

## §B. Hệ mới

### B1. BE (`tvmk_api/`)

- `routes/api/**/{GROUP}.php` (hoặc route chứa `{SID}`).
- `app/Http/Controllers/**/{GROUP}/{SID}Controller.php`.
- `app/Http/Requests/**/{GROUP}/*{SID}*Request.php` — đi theo mọi class `Rule` mà `Request` gọi.
- `app/Services/**/{GROUP}/{SID}Service.php` (bao gồm cả nguồn Core và nguồn phụ như Plasurm/P+ nếu màn có dùng).
- Shared service thay helper cũ (vd `app/Services/AccessRight/AccessRightService.php` thay `subcomsAccChk`...).
- Toàn bộ file SQL của màn (`resources/sql/**/{GROUP}/{SID}/*.sql`). So SQL theo `docs/sql-parity.md`; file SQL mới không có bản cũ cùng tên thì truy tới đoạn Java cũ mà nó thay.
- `config/screens.php`: phần đăng ký `{SID}` và quyền/nhãn menu.
- `tests/Unit/**/{GROUP}/*{SID}*Test.php` (chỉ để biết case đã phủ, không làm bằng chứng hành vi).

### B2. FE (`tvmk_admin/src/`)

- `pages/{group}/{sid}/`: `index.tsx`, dialog, `components/*`, `helpers/*`, `hooks/*`.
- `schemas/{group}/*`, `services/{group}/*`, `hooks/queries/{group}/*`.
- `routes/_authenticated/{group}/{sid}/`: `index.tsx` và `index.lazy.tsx` (hoặc file route tương ứng).
- Phần nhắc `{GROUP}`/`{SID}` trong `components/layout/screen-title.tsx`, `hooks/query-keys.ts`, `shared/constants/static-masters.ts` (và các file cấu hình chung tương tự nếu tìm thấy khi grep `{SID}`).
- Đi theo mỗi import của component dùng chung (form field, lookup, dialog, popup...) tới chỗ giữ dữ liệu hoặc gọi API: đọc phần prop mà màn `{SID}` truyền vào, phần xử lý prop đó, và nhánh lỗi của hook được gọi.

### B3. Spec và CR

- `works/screens/{SID}.yaml` (đặc biệt khối `rules:` và `cr:`).
- `works/design/{SID}.md`.
- Tài liệu thiết kế màn (nếu có trong `docs/designs/`).

### B4. Cấu hình tự chạy

Màn không gọi trực tiếp các file này, nên đi theo lời gọi sẽ bỏ sót. Luôn đọc trọn và khai ở `startup`:

- Điểm khởi động app (vd `src/main.tsx`): luật gửi lại request, xử lý lỗi chung, khác nhau giữa bản dev và bản build.
- Cấu hình cache (vd `src/shared/api/query-config.ts`): thời gian giữ, đọc lại khi focus cửa sổ hoặc có mạng lại.
- Xử lý phiên hết hạn, API client và interceptor.
- Router gốc: giữ hay xoá trạng thái khi Back, Forward, F5.
- BE: middleware và xử lý exception chung áp cho route của màn.
