---
name: legacy-parity-check
description: Soát khác biệt hệ cũ ↔ hệ mới (legacy parity check) cho một hoặc nhiều mã màn hình `{SID}` — tự kiểm kê toàn bộ file hệ cũ và hệ mới, đọc trọn từng file, đối chiếu 4 mảng (validate BE, nghiệp vụ BE, trạng thái màn hình FE, validate & nghiệp vụ FE), kèm cổng chống sót file và bảng độ phủ đọc. Dùng khi được yêu cầu "parity check", "check parity", "soát khác biệt hệ cũ hệ mới", "so hệ cũ với hệ mới", "đối chiếu legacy", hoặc truyền mã màn hình (vd `DA2010`, `CA3020`, `DA2010, DA2020, DA2030`) để soát parity.
---

# legacy-parity-check — soát khác biệt hệ cũ ↔ hệ mới theo mã màn hình

Áp dụng khi người dùng truyền **một hoặc nhiều mã màn hình `{SID}`** (vd `DA2010`, hoặc cụm `DA2010, DA2020, DA2030`) để đối chiếu hành vi giữa hệ cũ và hệ mới. Kết quả là **báo cáo đối chiếu**, không sửa code.

## 0. Trước khi làm

1. Đọc rule dự án (`AGENTS.md`, `CLAUDE.md`, `.fe-kit/config.yaml` nếu có). **Rule dự án thắng skill này.**
2. Xác định từ rule dự án và ghi lại trước khi kiểm kê:
   - Thư mục hệ cũ (`legacy.source`, vd `dev/`) và bảng mã file hệ cũ (vd Shift_JIS/CP932 cho `.java`, `.html`, `.sql`, JS cũ; UTF-8 cho `conf/message.xml`).
   - Thư mục BE mới (vd `tvmk_api/`) và thư mục FE mới (vd `tvmk_admin/`).
   - Nơi lưu spec, CR, thiết kế, hướng dẫn so SQL (vd `works/screens/{SID}.yaml`, `works/design/{SID}.md`, `docs/sql-parity.md`).
   - Host/môi trường staging/prod bị cấm gửi request và cổng chạy thử local của hệ cũ / hệ mới (vd `:8080` và `:5173`).

## 1. Đầu vào và chuẩn hoá biến

- **Bắt buộc:** Một hoặc nhiều mã màn hình `{SID}` (vd `DA2010` hoặc `DA2010, DA2020, DA2030`).
- **Tuỳ chọn:** Figma / ảnh thiết kế màn, phạm vi ưu tiên, tài liệu thiết kế màn.
- Từ mỗi `{SID}`, tự suy các biến dùng xuyên suốt báo cáo:
  - `{GROUP}`: 4 ký tự đầu viết hoa (vd `DA2010` → `DA20`).
  - `{group}`: `{GROUP}` viết thường (vd `da20`).
  - `{sid}`: `{SID}` viết thường (vd `da2010`).
- **Điều kiện dừng:** Nếu thiếu cả nguồn hệ cũ lẫn spec màn (`works/screens/{SID}.yaml`) cho màn được hỏi → dừng, hỏi người dùng; không đoán nghiệp vụ.

## 2. Nhiệm vụ — 4 mảng đối chiếu

So hệ cũ (`dev/`) với hệ mới (`tvmk_api/`, `tvmk_admin/`) cho danh sách `{SID}` được giao, đủ 4 mảng:

1. **Validate ở BE.**
2. **Logic nghiệp vụ ở BE** (đọc, ghi DB, khoá, quyền, kiểm tra cập nhật đồng thời).
3. **Trạng thái màn hình ở FE** (ô nào bật/tắt/ẩn, nút nào hiện theo chế độ và theo trạng thái bản ghi).
4. **Logic nghiệp vụ và validate ở FE** (maxlength, bắt buộc, kiểm tra trước khi gửi, confirm, message).

Chỉ đọc. Không sửa code. Không chạy lệnh ghi DB.

## 3. Luật bắt buộc

- Mỗi kết luận kèm `path:line` và đoạn code trích. Không suy từ tên hàm.
- Đọc **TRỌN** mỗi file trong danh sách kiểm kê §4 (`§A` và `§B`), từ dòng 1 tới dòng cuối. Không đọc lướt bằng grep.
- File hệ cũ mã hoá Shift_JIS / CP932 (`.java`, `.html`, `.sql`, JS cũ) → đọc bằng `iconv -f cp932 -t utf-8 <file>` (hoặc Python `encoding="cp932"`). File UTF-8 (vd `conf/message.xml`) đọc bằng UTF-8.
- Khác biệt có CR đã duyệt (khối `cr:` trong `works/screens/{SID}.yaml` hoặc nguồn CR dự án) → ghi `Khác — CR ({mã CR})`, không ghi `Khác — NG`.
- Logic theo hệ cũ (trừ khi có CR đã duyệt). Nhãn, bố cục, chữ trên nút theo thiết kế/Figma hoặc CR đổi nhãn đã duyệt (vd `CR-label-unify`, `CR-half-width-kana`) — không đánh `NG` oan cho khác biệt nhãn do Figma/CR.
- Hành vi do JS framework hệ cũ (`yh.yhFramework.ui.*`, lịch `FieldDate`, `SelectorOpener`, popup widget...) không có trong source hệ cũ hoặc phụ thuộc dữ liệu thật → ghi `Chưa xác minh` kèm bước chạy thử trên môi trường cũ và mới. Không đoán.
- Không gửi request tới host staging/prod bị cấm theo rule dự án.
- `works/screens/{SID}.yaml` và tài liệu thiết kế chỉ là bản tóm tắt. Khi yaml khác code hệ cũ, tin code hệ cũ và ghi sai lệch đó vào báo cáo.

## 4. Tự kiểm kê file trước khi đọc (§A & §B)

Trước khi bắt đầu đọc chi tiết, tự lập danh sách file đầy đủ cho các `{SID}` đầu vào theo khung dưới đây.

### §A. Hệ cũ

#### A1. File riêng của từng màn `{SID}`

Liệt kê đủ và ghi tổng số dòng của từng file:

- Servlet / controller Java: `dev/java/src/tvmk/tscrum/{GROUP}/{SID}.java`
- Template HTML và partial kèm theo (vd `listRecord.html`, template phụ): `dev/template/tvmk/tscrum/{GROUP}/{SID}/*.html` (ghi rõ các dòng chứa JS nội tuyến)
- Toàn bộ file SQL riêng của màn: `dev/template/tvmk/tscrum/{GROUP}/{SID}/*.sql`
- Danh sách toàn bộ `event` của từng `{SID}` (xem chỗ đọc `event` và giá trị mặc định trong `{SID}.java`) và các chế độ / tham số mở màn (`schActKb`, `qs*`... từ menu hoặc từ màn khác).

#### A2. Code dùng chung mà các `{SID}` gọi tới

Đọc trọn file, hoặc trọn hàm khi chỉ dùng một phần cụ thể:

- Toàn bộ class dùng chung được `import` hoặc gọi trực tiếp: `*SB.java`, `subcoms*.java`, `util/*.java` cùng các file `.sql` mà chúng gọi.
- File JS dùng chung mà HTML nạp qua `<SCRIPT SRC="...">` (vd `usrComs.js`): ghi rõ từng hàm được gọi.
- Toàn bộ `Mst*.java` mà các `{SID}` sử dụng cùng `select.sql` tương ứng (`dev/template/tvmk/tscrum/master/Mst*/select.sql`). Ghi lại mã tham số từng lần gọi (vd `selectParentKey(...)`, mã nhóm của `MstTMS00050LAB` / `MstTMS00060LAB`...).

#### A3. Framework (validate ngầm và luồng event)

Trong thư mục framework hệ cũ (vd `dev/decompile/yh/yh/yhFramework/`), đọc để nắm validate tự sinh (bắt buộc, maxlength, định dạng ngày) và cách hiện message:

- `field/`: `Field.java`, `FieldText.java`, `FieldDate.java`, `FieldSelect.java`, `FieldSet.java`, `FieldSetHTML.java`, `FieldHidden.java`, `FieldButton.java` (và các `Field*.java` khác mà `{SID}` khởi tạo).
- `servlet/AppServlet.java`: dispatch, `ErrorPage`.
- `util/AppMessage.java`, `util/AppMessageSet.java`: header, cách gộp message.
- `master/MstUser.java` (nếu `{SID}` dùng).
- `batch/onlineBatch/OnlineBatchManager.java` (nếu `{SID}` có khởi tạo → xác nhận có dùng thật hay không).

#### A4. Cấu hình và message

- `dev/conf/message.xml`: các key riêng của `{GROUP}.{SID}.*`, key chung (`H*`, `M000*`), và kiểm tra xem `{SID}` có dùng ké key của màn anh em cùng `{GROUP}` không.
- `dev/master/yh/yhFramework/master/MstServlet.xml`: quyền `PERMISSION`, `AUTHENTICATION`, mapping class của `{SID}`.
- `dev/master/yh/yhFramework/master/MstWebFlow.xml`: luồng chuyển màn trước/sau liên quan tới `{SID}`.
- `dev/master/yh/yhFramework/master/MstMenu.xml` và `dev/master/tvmk/tscrum/menu/MstMenuItem.xml`: mục menu và tham số mở màn.
- `dev/web/WEB-INF/web.xml`: mapping servlet của `{SID}` (nếu có).

#### A5. Màn liên quan — chỉ đọc phần giao tiếp

- Popup mở từ `{SID}` (vd `SA10/SA1030` qua `refSeiban`): chỉ đọc tham số nhận/trả.
- Màn trước hoặc màn đích gọi qua lại với `{SID}` (theo `MstWebFlow.xml` hoặc link trong `.html`): chỉ ghi cách mở và tham số truyền.

#### A6. Ngoài phạm vi (có bằng chứng)

- Liệt kê các màn anh em hoặc file khác trong `/{GROUP}/` không thuộc danh sách `{SID}` đầu vào, kèm bằng chứng chỉ nơi khác dùng để tránh đọc nhầm hoặc sót nhầm.

#### A7. Cổng chống sót file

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

### §B. Hệ mới

#### B1. BE (`tvmk_api/`)

- `routes/api/**/{GROUP}.php` (hoặc route chứa `{SID}`).
- `app/Http/Controllers/**/{GROUP}/{SID}Controller.php`.
- `app/Http/Requests/**/{GROUP}/*{SID}*Request.php` — đi theo mọi class `Rule` mà `Request` gọi.
- `app/Services/**/{GROUP}/{SID}Service.php` (bao gồm cả nguồn Core và nguồn phụ như Plasurm/P+ nếu màn có dùng).
- Shared service thay helper cũ (vd `app/Services/AccessRight/AccessRightService.php` thay `subcomsAccChk`...).
- Toàn bộ file SQL của màn (`resources/sql/**/{GROUP}/{SID}/*.sql`). So SQL theo `docs/sql-parity.md`; file SQL mới không có bản cũ cùng tên thì truy tới đoạn Java cũ mà nó thay.
- `config/screens.php`: phần đăng ký `{SID}` và quyền/nhãn menu.
- `tests/Unit/**/{GROUP}/*{SID}*Test.php` (chỉ để biết case đã phủ, không làm bằng chứng hành vi).

#### B2. FE (`tvmk_admin/src/`)

- `pages/{group}/{sid}/`: `index.tsx`, dialog, `components/*`, `helpers/*`, `hooks/*`.
- `schemas/{group}/*`, `services/{group}/*`, `hooks/queries/{group}/*`.
- `routes/_authenticated/{group}/{sid}/`: `index.tsx` và `index.lazy.tsx` (hoặc file route tương ứng).
- Phần nhắc `{GROUP}`/`{SID}` trong `components/layout/screen-title.tsx`, `hooks/query-keys.ts`, `shared/constants/static-masters.ts` (và các file cấu hình chung tương tự nếu tìm thấy khi grep `{SID}`).
- Đi theo mỗi import của component dùng chung (form field, lookup, dialog, popup...) **một cấp**: đọc phần prop mà màn `{SID}` truyền vào và phần xử lý prop đó.

#### B3. Spec và CR

- `works/screens/{SID}.yaml` (đặc biệt khối `rules:` và `cr:`).
- `works/design/{SID}.md`.
- Tài liệu thiết kế màn (nếu có trong `docs/designs/`).

## 5. Cách làm

1. **Kiểm kê & chạy cổng sơ bộ:** Lập danh sách §A1–A6 và §B1–B3 cho các `{SID}` đầu vào; chạy §A7 để đảm bảo danh sách §A không sót file.
2. **Đọc trọn §A theo thứ tự A1 → A4 (và phần giao tiếp ở A5):** Với mỗi `event` và thao tác trên màn, ghi rõ: điều kiện chặn, message key (cùng tham số), ô bị đánh dấu lỗi, bảng/cột DB đọc ghi, trạng thái màn sau đó.
3. **Đọc trọn §B (B1 → B3):** Với mỗi dòng ở bước 2, tìm chỗ tương ứng ở BE và FE mới; kiểm tra cả case có ở hệ mới mà hệ cũ không có (hoặc ngược lại).
4. **Đối chiếu lại §A7:** Xác nhận mọi file/import/master/message lộ ra đều đã nằm trong danh sách đọc; đọc bổ sung file lạ nếu có.
5. **Ghi nhận phần phụ thuộc runtime:** Các case chỉ chạy thật mới biết (hành vi JS framework cũ, dữ liệu thật, popup/lịch/focus/scrollbar) ghi `Chưa xác minh` kèm bước tái hiện cụ thể trên môi trường cũ (vd `:8080`) và mới (vd `:5173`).

## 6. Đầu ra

Trình bày báo cáo theo cấu trúc sau:

1. **Tóm tắt kiểm kê & §A7:** Danh sách file đã chốt theo §A và §B, kết quả chạy §A7 (khớp / file đọc bổ sung), và các sai lệch giữa `works/screens/{SID}.yaml` với code hệ cũ (nếu phát hiện).
2. **Bảng đối chiếu cho từng `{SID}`**, chia rõ 4 mảng ở §2 (`1. Validate BE`, `2. Logic nghiệp vụ BE`, `3. Trạng thái màn hình FE`, `4. Logic nghiệp vụ & validate FE`):

| # | Event / thao tác | Hệ cũ (`path:line` + trích) | BE mới (`path:line`) | FE mới (`path:line`) | Kết luận | Ghi chú |
|---|---|---|---|---|---|---|

Giá trị cột **Kết luận** chỉ dùng đúng 1 trong 4 giá trị:
- `Khớp`
- `Khác — NG`
- `Khác — CR ({mã CR})`
- `Chưa xác minh`

3. **Tổng hợp nhanh:** Số lượng từng loại kết luận cho mỗi màn; liệt kê riêng danh sách `Khác — NG` và `Chưa xác minh` (kèm bước chạy thử).
4. **Độ phủ đọc (bắt buộc ở cuối báo cáo):** Mỗi file ở §A và §B một dòng, ghi `số dòng đã đọc / tổng số dòng`. Thiếu một file trong danh sách kiểm kê thì báo cáo chưa xong.
