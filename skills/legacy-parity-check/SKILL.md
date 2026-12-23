---
name: legacy-parity-check
description: Soát khác biệt hệ cũ ↔ hệ mới (legacy parity check) cho một hoặc nhiều mã màn hình `{SID}`, tìm hết lỗi trong một đợt — kiểm kê và đọc trọn file hai hệ, lập ma trận case cố định (thứ tự xử lý, hai lỗi cùng lúc, event × trạng thái, chuỗi thao tác, đồng thời, giá trị biên), chạy thật cả hai hệ bằng script tự diff, tìm chỗ sót một vòng rồi báo NG theo nguyên nhân gốc. Không sửa code. Dùng khi được yêu cầu "parity check", "check parity", "soát khác biệt hệ cũ hệ mới", "so hệ cũ với hệ mới", "đối chiếu legacy", "tìm hết lỗi parity", "chạy lại parity", hoặc truyền mã màn hình (vd `DA2010`, `CA3020`, `DA2010, DA2020, DA2030`) để soát parity.
---

# legacy-parity-check — soát khác biệt hệ cũ ↔ hệ mới theo mã màn hình

Áp dụng khi người dùng truyền **một hoặc nhiều mã màn hình `{SID}`** (vd `DA2010`, hoặc cụm `DA2010, DA2020, DA2030`) để đối chiếu hành vi giữa hệ cũ và hệ mới. Kết quả là **báo cáo đối chiếu** và **bộ case chạy lại được**, không sửa code sản phẩm.

Mục tiêu: tìm hết khác biệt trong **một đợt**. Gặp lỗi thì ghi lại và chạy tiếp, không dừng ở lỗi đầu tiên. Skill không hứa "không còn lỗi": nó báo con số độ phủ và nêu rõ phần chưa kiểm tra.

## 0. Trước khi làm

1. Đọc rule dự án (`AGENTS.md`, `CLAUDE.md`, `.fe-kit/config.yaml` nếu có). **Rule dự án thắng skill này.**
2. Xác định từ rule dự án và ghi lại trước khi kiểm kê:
   - Thư mục hệ cũ (`legacy.source`, vd `dev/`) và bảng mã file hệ cũ (vd Shift_JIS/CP932 cho `.java`, `.html`, `.sql`, JS cũ; UTF-8 cho `conf/message.xml`).
   - Thư mục BE mới (vd `tvmk_api/`) và thư mục FE mới (vd `tvmk_admin/`).
   - Nơi lưu spec, CR, thiết kế, hướng dẫn so SQL (vd `works/screens/{SID}.yaml`, `works/design/{SID}.md`, `docs/sql-parity.md`).
   - Host/môi trường staging/prod bị cấm gửi request và cổng chạy thử local của hệ cũ / hệ mới (vd `:8080` và `:5173`).
3. **Chốt CR trước khi lập ma trận.** Tra nguồn CR chuẩn theo rule dự án (vd tài liệu dự án qua MCP) rồi tới khối `cr:` trong yaml. Ghi mã CR, nội dung, nguồn vào `cr.json`. Hai nguồn lệch nhau thì gom lại hỏi người dùng một lần.
4. **Kiểm tra môi trường trước khi đọc code.** Hai hệ mở được và đăng nhập được, DB của cả hai là local, không phiên nào khác đang ghi cùng thư mục báo cáo hoặc cùng dữ liệu test. Không đạt thì báo người dùng ngay, không thay chạy thật bằng đọc code.

## 1. Đầu vào và chuẩn hoá biến

- **Bắt buộc:** Một hoặc nhiều mã màn hình `{SID}` (vd `DA2010` hoặc `DA2010, DA2020, DA2030`).
- **Chạy lại:** Màn đã có ma trận từ lần trước (sau khi sửa lỗi) → dùng lại ma trận và script cũ, chạy lại **toàn bộ** một lần. Chỉ đọc lại trọn các file có hash khác `inventory.json` (§5.1), thêm case cho nhánh mới. Không kiểm kê hay đọc lại từ đầu. Case từ `Khớp` thành `Khác — NG` ghi là **regression**.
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

Không sửa code sản phẩm. Script case và báo cáo đặt trong thư mục báo cáo của dự án (mặc định `works/parity/{SID}/`). Case cần ghi dữ liệu chỉ chạy khi rule dự án cho phép và đã xác nhận kết nối DB thật của **cả hai hệ** là local. Ghi lại mọi dòng DB đã thêm hoặc sửa. Không xoá, truncate, reset hay seed DB.

## 3. Luật bắt buộc

- Mỗi kết luận kèm `path:line` và đoạn code trích. Không suy từ tên hàm.
- Đọc **TRỌN** mỗi file trong danh sách kiểm kê §4 (`§A` và `§B`), từ dòng 1 tới dòng cuối. Không đọc lướt bằng grep.
- File hệ cũ mã hoá Shift_JIS / CP932 (`.java`, `.html`, `.sql`, JS cũ) → đọc bằng `iconv -f cp932 -t utf-8 <file>` (hoặc Python `encoding="cp932"`). File UTF-8 (vd `conf/message.xml`) đọc bằng UTF-8.
- `Khớp` cần **chạy thật trên cả hai hệ**. Ngoại lệ: giá trị tĩnh đọc code là đủ (SQL giống hệt, hằng số, danh sách cột ghi giống nhau) → ghi `Khớp`, Ghi chú `theo code` kèm `path:line` hai phía. Thứ tự lỗi, trạng thái màn và cách hiện message luôn phải chạy.
- Yaml, tài liệu, comment, unit test và báo cáo parity cũ không phải bằng chứng hành vi.
- Mọi khác biệt ngoài CR đã duyệt là `Khác — NG`, trừ UI thuần. Không hạ mức thành "quy ước dự án" hay "bug hệ cũ". Thấy bug hệ cũ thì vẫn ghi NG và nêu ở Ghi chú để người dùng quyết định mở CR.
- Nhóm NG người dùng đã quyết định thì ghi vào `decisions.json` (`sửa` / `giữ` / `chờ`, ngày, lý do). Lần chạy sau đọc file này và không hỏi lại. NG vẫn được đếm là NG, báo cáo tách `NG mới` và `NG đã biết`.
- Khác biệt có CR đã duyệt (khối `cr:` trong `works/screens/{SID}.yaml` hoặc nguồn CR dự án) → ghi `Khác — CR ({mã CR})`, không ghi `Khác — NG`.
- Logic theo hệ cũ (trừ khi có CR đã duyệt). Nhãn, bố cục, chữ trên nút theo thiết kế/Figma hoặc CR đổi nhãn đã duyệt (vd `CR-label-unify`, `CR-half-width-kana`) — không đánh `NG` oan cho khác biệt nhãn do Figma/CR.
- Hành vi do JS framework hệ cũ (`yh.yhFramework.ui.*`, lịch `FieldDate`, `SelectorOpener`, popup widget...) không có trong source hệ cũ hoặc phụ thuộc dữ liệu thật → phải chạy thật trên cả hai hệ (§5.3). Chỉ khi không chạy được mới ghi `Chưa xác minh` kèm lý do và bước chạy thử. Không đoán.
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

Trong thư mục framework hệ cũ (vd `dev/decompile/yh/yh/yhFramework/`), đọc để nắm validate tự sinh (bắt buộc, maxlength, định dạng ngày) và cách hiện message. Phần này giống nhau giữa các màn: đọc một lần, ghi tóm tắt kèm `path:line` vào `{thư mục báo cáo chung}/framework.md` (mặc định `works/parity/framework.md`). Màn sau dùng lại, chỉ đọc file chưa có trong đó:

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

### 5.1 Đọc và lập danh sách có ID

1. Lập danh sách §A1–A6 và §B1–B3, chạy §A7 để không sót file.
2. Đọc trọn §A (A1 → A5), rồi §B (B1 → B3). Chưa kết luận ở bước này.
3. Ghi các danh sách dưới đây. Mỗi dòng có ID (`E01`, `B01`…) và `path:line`:

| Danh sách | Nội dung |
|---|---|
| `E` | Mọi event, nút, link, phím, `onchange`, `onblur`, popup, cách mở màn |
| `B` | Mọi nhánh `if`/`else`/`switch`/`catch`/`return` sớm trong Java và JS, kể cả hàm chung được gọi |
| `V` | Mọi ô nhập: bắt buộc, maxlength, đơn vị byte hay ký tự, kiểu, chuẩn hoá, giá trị mặc định |
| `M` | Mọi message: header, nội dung, tham số tên ô, ô đỏ, kiểu hiện (alert / confirm / trong màn) |
| `Q` | Mọi SQL: điều kiện, JOIN, NULL, sắp xếp, làm tròn, cột ghi, transaction, khoá |
| `S` | Mọi trạng thái màn: ô khoá, nút hiện, bảng hiện, giá trị giữ hay xoá |
| `O` | Mọi đầu ra: CSV, in, batch, định dạng ngày và số, encoding, ký tự xuống dòng |
| `N` | Nhánh, validate, message có ở hệ **mới** mà hệ cũ không có |

4. Ghi `inventory.json`: mỗi file đã đọc một mục gồm đường dẫn, SHA-256, số dòng, các ID lấy từ file đó. Lần chạy lại dùng file này để biết phần nào cần đọc lại.
5. Agent con chỉ nhận file chưa có trong `inventory.json` hoặc đã đổi hash. Agent trả về ID kèm `path:line`, không trả nguyên code.

### 5.2 Lập ma trận case (ghi file trước khi chạy)

Mỗi ID có ít nhất một case. **Một case phủ được nhiều ID thì gộp**, không viết case trùng. Ngoài case đơn, xét đủ các nhóm sau:

| Nhóm | Case cần có |
|---|---|
| a. Thứ tự xử lý | Với mỗi event, ghi chuỗi bước của từng hệ (chuẩn hoá, đảo ngày, validate, confirm, khoá form, check nghiệp vụ, ghi, vẽ lại màn). Tạo case cho mỗi chỗ lệch thứ tự |
| b. Hai lỗi cùng lúc | Một case cho mỗi cặp **tầng** lỗi kề nhau, và cho các ô có validate liên quan nhau. Không ghép mọi cặp ô |
| c. Event × trạng thái | Mỗi event ở các trạng thái `S` có thể làm kết quả khác đi. Trạng thái cho cùng kết quả thì lấy một đại diện. Luôn có: sau tìm, sau lỗi nhập, sau lỗi nghiệp vụ, sau ghi thành công |
| d. Chuỗi thao tác | Đổi điều kiện sau khi tìm rồi ghi, bấm lần 2, lỗi → sửa → bấm lại, F5 / Back khi màn giữ trạng thái |
| e. Đồng thời | Chỉ cho event ghi DB: hai tab cùng ghi một bản ghi; dữ liệu đổi giữa lúc tìm và lúc ghi |
| f. Giá trị biên | Theo **loại** ô, không lặp cho từng ô cùng loại và cùng rule: rỗng, max / max+1, toàn góc, ngày sai / ngược, số lẻ cần làm tròn, NULL trong DB, 0 / 1 / nhiều dòng |
| g. Quyền | Mỗi mức quyền mà code có phân nhánh |

Nhóm không áp dụng cho màn thì ghi một dòng lý do cho cả nhóm.

### 5.3 Chạy thật cả hai hệ

1. Xác nhận dữ liệu test ở hai DB tương đương. Lệch dữ liệu không phải NG của code: sửa điều kiện case rồi chạy lại.
2. Viết case thành script chạy lại được (Playwright hoặc công cụ dự án đang dùng): một file case dùng chung, một adapter cho hệ cũ, một adapter cho hệ mới. Script tự thu, tự diff, xuất JSON. Kết luận lấy từ diff.
3. Mỗi case so đủ 7 mặt, ghi riêng từng mặt:
   1. header, nội dung, thứ tự và cách chia dòng của message
   2. ô bị đánh dấu đỏ
   3. ô khoá, nút, bảng: hiện hay ẩn, bật hay tắt
   4. giá trị các ô sau thao tác
   5. dữ liệu kết quả và thứ tự dòng
   6. các cột DB đã ghi
   7. điều hướng, popup, file xuất
4. Diff chỉ bỏ qua khác biệt có trong danh sách loại trừ. Mỗi mục loại trừ ghi mã CR hoặc "UI thuần" kèm lý do.
5. Case ghi DB chạy tuần tự. Chỉ việc đọc file mới giao cho nhiều agent song song.
6. Giữ thời gian chạy ngắn mà không bỏ case:
   - Chạy nền bằng một lệnh, log ghi ra file. Chỉ đọc dòng tổng, case khác nhau và case đổi kết quả so với lần trước.
   - Không chờ cache hết hạn bằng `sleep`. Chạy hệ mới trên instance test riêng, có cache riêng và TTL ngắn cho master (kể cả master của hệ ngoài). Giữ ít nhất một case với TTL thật.
   - Gộp các câu đọc DB của một bước thành một lệnh cho mỗi DB, không mở một tiến trình cho mỗi câu.
   - Case chỉ đọc chạy song song trong giới hạn RAM của máy.
   - Lượt chạy lại trong lúc sửa: vẫn chạy đủ case ở hệ mới, dùng lại kết quả và ảnh hệ cũ đã lưu. Script chỉ dùng lại khi trùng ngày, dữ liệu DB hệ cũ, bước case và code của bộ chạy. Khác một điểm, thiếu ảnh hoặc lần trước lỗi thì chạy lại hệ cũ cho case đó. Lượt chốt cuối cùng chạy cả hai hệ.
   - In 10 case chậm nhất. Case chạm giới hạn thời gian thì tìm nguyên nhân, không coi là chậm.
7. Hệ nào không chạy được thì nói với người dùng và ghi các case liên quan là `Chưa xác minh`. Không thay chạy thật bằng đọc code.

### 5.4 Tìm chỗ sót — một vòng

1. Một agent mới đọc source hai hệ và ma trận case, không xem kết luận. Yêu cầu: chỉ ra nhánh hoặc tổ hợp chưa có case. Công cụ không có sub-agent thì tự làm.
2. Đối chiếu ma trận với danh sách bug cũ của màn (nếu có).
3. Thêm case còn thiếu theo **nhóm** và chạy. Chỉ làm thêm một vòng khi vòng này ra NG mới. Tối đa 2 vòng, còn NG mới ở vòng 2 thì ghi vào phần chưa kiểm tra.

### 5.5 Gom nguyên nhân

Gom NG theo nguyên nhân gốc. Với mỗi nguyên nhân, tìm mọi chỗ khác trong màn có cùng mẫu lỗi và thêm case cho chỗ đó.

## 6. Điều kiện hoàn thành

1. Mọi case trong ma trận đã chạy trên cả hai hệ, hoặc đã có kết luận `theo code` (§3).
2. Mọi nhánh `B` và `N` có mã case, hoặc có lý do không tới được kèm `path:line`.
3. Đã xong §5.4.

Đủ thì ghi **`ĐẠT`**. Thiếu thì ghi **`CHƯA ĐẠT`** kèm danh sách còn thiếu. `ĐẠT` nói về độ đầy đủ của lần soát, không có nghĩa là NG = 0. Không viết "đã hết lỗi" hay "khớp 100%". Đủ điều kiện thì dừng, không tự thêm vòng kiểm tra.

Chỉ làm khi người dùng yêu cầu: đo coverage bằng công cụ, cài lỗi giả để thử bộ case, chạy chuỗi thao tác ngẫu nhiên.

## 7. Đầu ra

Ghi vào `{thư mục báo cáo}/report.md`, cạnh ma trận, script và JSON kết quả:

1. **Kết quả §6:** `ĐẠT` / `CHƯA ĐẠT`, số case, số NG.
2. **Tóm tắt kiểm kê & §A7:** File đọc bổ sung ngoài §A (nếu có) và sai lệch giữa `works/screens/{SID}.yaml` với code hệ cũ (nếu có).
3. **Bảng đối chiếu cho từng `{SID}`**, chia 4 mảng ở §2. Bảng này chỉ ghi case **không** `Khớp`. Case `Khớp` nằm trong file ma trận với mã case và kết quả, không chép lại:

| Mã case | Event / thao tác | Hệ cũ (`path:line` + kết quả chạy) | BE mới (`path:line`) | FE mới (`path:line` + kết quả chạy) | Mặt khác nhau (§5.3) | Kết luận | Ghi chú |
|---|---|---|---|---|---|---|---|

Giá trị cột **Kết luận** chỉ dùng đúng 1 trong 4 giá trị:
- `Khớp`
- `Khác — NG`
- `Khác — CR ({mã CR})`
- `Chưa xác minh`

4. **Danh sách NG theo nguyên nhân gốc:** mã case, bước tái hiện, `path:line` hai phía, file cần sửa, các case có thể bị ảnh hưởng khi sửa.
5. **`Chưa xác minh` và câu hỏi cần chốt:** gom hết vào một lần, kèm bước chạy thử.
6. **Dữ liệu DB đã ghi** ở từng hệ.
7. **Độ phủ đọc (bắt buộc ở cuối báo cáo):** Mỗi file ở §A và §B một dòng, ghi `số dòng đã đọc / tổng số dòng`. Thiếu một file trong danh sách kiểm kê thì báo cáo chưa xong.

### 7.1 Báo cáo HTML kèm ảnh

Script dựng một file HTML nhúng sẵn ảnh từ JSON kết quả, đặt ở thư mục báo cáo UT của dự án (vd `works/ut-report/{GROUP}-parity-{ngày}.html`). Agent không viết HTML bằng tay.

- **Ảnh lấy ngay trong lượt chạy case**, không chạy riêng một lượt để chụp. Bật chụp từ lượt điều tra đầu tiên: ảnh hệ cũ dùng lại sau khi sửa, ảnh hệ mới thành ảnh trước khi sửa. Chỉ giữ ảnh của: case NG, case CR, case vừa sửa, và một case `Khớp` đối chứng cho mỗi nhóm nguyên nhân. Case khác chỉ có dòng trong bảng.
- **Mỗi case:** thao tác bằng ngôn ngữ của người dùng, ảnh hệ cũ | hệ mới, message gốc kèm bản dịch, dữ liệu DB đã ghi, mặt khác nhau, kết luận, mã CR. Case vừa sửa có thêm ảnh trước khi sửa, lấy từ lần chạy trước.
- **Đầu trang:** kết quả §6, số case theo kết luận, bộ lọc theo màn và kết luận. `NG mới` tách khỏi `NG đã biết`. Bấm ảnh để phóng to.
- **`alert()` / `confirm()` gốc của trình duyệt** không có trong ảnh Playwright: chụp cửa sổ bằng công cụ của hệ điều hành cho riêng các case này. Không chụp được thì ghi "popup, chỉ có chữ".
- **Script báo lỗi** khi thiếu ảnh, ảnh hỏng, message chưa dịch, hoặc số case lệch với JSON. Agent chỉ mở xem ảnh của case NG và case vừa sửa.

## 8. Bước sau (khi người dùng yêu cầu sửa)

1. Chưa `ĐẠT` thì chưa sửa, trừ khi người dùng chấp nhận phần còn thiếu.
2. Lập một bảng cho cả đợt: nguyên nhân gốc → file sửa → mã case. Hỏi mọi điểm cần chốt trong một lần.
3. Sửa theo nguyên nhân gốc, sửa hết đợt rồi mới chạy.
4. **Chạy lại luôn là toàn bộ ma trận** (§1), không chạy riêng nhóm vừa sửa để kết luận. Hệ cũ được dùng lại kết quả đã lưu theo §5.3 mục 6. Có regression thì sửa rồi chạy lại toàn bộ.
5. Một nguyên nhân sửa 2 lần vẫn hỏng: dừng vá, viết bảng trạng thái của luồng đó ở hệ cũ rồi mới sửa tiếp.
6. Xong khi NG = 0 và đã liệt kê các case `Chưa xác minh`.

## 9. Nhiều màn, nhiều module

- Bộ chạy, so kết quả, chụp ảnh, dựng báo cáo dùng chung giữa các nhóm màn. Có sẵn ở nhóm khác thì dùng lại hoặc tách phần chung ra, không chép.
- Phần riêng của mỗi nhóm nằm trong cấu hình và file case: danh sách màn, URL, bảng và khoá để lưu / trả dữ liệu, nút, ô nhập, tài khoản test, bảng dịch message.
- Màn có batch, CSV, in: đọc luồng xuất của hệ cũ trước. Luồng đó có thể xoá dữ liệu, khi đó chỉ chạy trên DB mà rule dự án cho phép.
- Việc dài thì chia phiên: khảo sát, chạy, sửa, báo cáo. Cuối mỗi phần ghi `HANDOFF.md` trong thư mục báo cáo.
