---
name: legacy-parity-check
description: Soát khác biệt hệ cũ ↔ hệ mới (legacy parity check) cho một hoặc nhiều mã màn hình `{SID}`, tìm hết lỗi trong một đợt — kiểm kê và đọc trọn file hai hệ, lập ma trận case cố định (thứ tự xử lý, hai lỗi cùng lúc, event × trạng thái, chuỗi thao tác, đồng thời, giá trị biên), chạy thật cả hai hệ bằng script tự diff, rồi qua cổng hoàn thành đo được (coverage nhánh, lỗi giả, chuỗi ngẫu nhiên). Không sửa code. Dùng khi được yêu cầu "parity check", "check parity", "soát khác biệt hệ cũ hệ mới", "so hệ cũ với hệ mới", "đối chiếu legacy", "tìm hết lỗi parity", "chạy lại parity", hoặc truyền mã màn hình (vd `DA2010`, `CA3020`, `DA2010, DA2020, DA2030`) để soát parity.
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

## 1. Đầu vào và chuẩn hoá biến

- **Bắt buộc:** Một hoặc nhiều mã màn hình `{SID}` (vd `DA2010` hoặc `DA2010, DA2020, DA2030`).
- **Chạy lại:** Màn đã có ma trận từ lần trước (sau khi sửa lỗi) → chạy lại **toàn bộ** ma trận, không chỉ các case NG, cùng chuỗi ngẫu nhiên với seed mới (§6.4). Đọc lại phần code đã đổi và thêm case cho nhánh mới. Case từ `Khớp` thành `Khác — NG` ghi là **regression**.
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
- `Khớp` chỉ dùng khi case đã **chạy thật trên cả hai hệ**. Mới đọc code thì ghi `Chưa xác minh`.
- Yaml, tài liệu, comment, unit test và báo cáo parity cũ không phải bằng chứng hành vi.
- Mọi khác biệt ngoài CR đã duyệt là `Khác — NG`, trừ UI thuần. Không hạ mức thành "quy ước dự án" hay "bug hệ cũ". Thấy bug hệ cũ thì vẫn ghi NG và nêu ở Ghi chú để người dùng quyết định mở CR.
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

### 5.2 Lập ma trận case (ghi file trước khi chạy)

Mỗi ID có ít nhất một case với mã cố định. Ngoài case đơn, bắt buộc có đủ các nhóm sau:

| Nhóm | Case cần có |
|---|---|
| a. Thứ tự xử lý | Với mỗi event, ghi chuỗi bước của từng hệ (chuẩn hoá, đảo ngày, validate, confirm, khoá form, check nghiệp vụ, ghi, vẽ lại màn). So thứ tự và tạo case làm lộ mỗi chỗ lệch |
| b. Hai lỗi cùng lúc | Mỗi cặp tầng lỗi và mỗi cặp ô liên quan: lỗi nào hiện, theo thứ tự nào |
| c. Event × trạng thái | Mỗi event từ mọi trạng thái `S` bấm được: mới mở, sau tìm, 0 dòng, sau lỗi nhập, sau lỗi nghiệp vụ, sau ghi thành công, sau Cancel confirm |
| d. Chuỗi thao tác | Đổi điều kiện sau khi tìm rồi ghi, bấm lần 2, lỗi → sửa → bấm lại, F5, Back, quay lại từ màn khác |
| e. Đồng thời | Hai tab cùng ghi một bản ghi; dữ liệu bị đổi hoặc mất giữa lúc tìm và lúc ghi |
| f. Giá trị biên | Rỗng, space nửa/toàn góc, max, max+1, ký tự toàn góc, ngày sai, ngày ngược, ngày ngoài lịch, 0, số âm, số lẻ cần làm tròn, NULL trong DB, 0/1/nhiều dòng, nhiều trang |
| g. Quyền | Mỗi mức quyền mà code có phân nhánh |

Bỏ tổ hợp nào thì ghi lý do. Không bỏ âm thầm.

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
6. Hệ nào không chạy được thì nói với người dùng và ghi các case liên quan là `Chưa xác minh`. Không thay chạy thật bằng đọc code.

### 5.4 Tìm chỗ sót

1. Giao một agent mới. Chỉ đưa source hai hệ và ma trận case, không đưa kết luận. Yêu cầu: tìm nhánh hoặc tổ hợp chưa có case. Công cụ không có sub-agent thì tự đọc lại từ source, không xem kết luận cũ.
2. Thêm case, chạy, lặp lại. Dừng khi một vòng không thêm NG nào. Sau 4 vòng vẫn còn NG mới thì dừng và báo phần còn mở.
3. Chỉ sau đó mới mở danh sách bug cũ của màn (nếu có). Bug nào ma trận không bắt được → bổ sung cả **nhóm** case còn thiếu, không chỉ một case.

### 5.5 Gom nguyên nhân

Gom NG theo nguyên nhân gốc. Với mỗi nguyên nhân, tìm mọi chỗ khác trong màn có cùng mẫu lỗi và thêm case cho chỗ đó.

## 6. Cổng hoàn thành (đo bằng công cụ, không tự khai)

1. **Case:** 100% case trong ma trận đã chạy trên cả hai hệ.
2. **Coverage nhánh:** đo khi chạy bộ case cho Java và JS hệ cũ, BE và FE hệ mới, bằng công cụ phù hợp (vd JaCoCo, coverage của Chromium, Xdebug/PCOV). Phía nào không đo được thì nói rõ và thay bằng bảng nhánh `B` ↔ mã case. Nhánh chưa chạy: thêm case, hoặc chứng minh không tới được bằng `path:line`.
3. **Độ nhạy:** trong git worktree riêng, chạy trên cổng riêng, cài lần lượt ít nhất 20 lỗi giả vào hệ mới. Gồm: đổi thứ tự check, đổi maxlength, bỏ khoá ô, đổi header message, đổi làm tròn, bỏ điều kiện SQL, không ẩn bảng sau lỗi. Bộ case phải bắt đủ. Lỗi nào lọt thì bổ sung cả nhóm case. Chỉ xoá worktree do chính lần chạy này tạo.
4. **Chuỗi ngẫu nhiên:** sinh chuỗi 3–8 thao tác có ghi seed, chạy trên hai hệ rồi diff. Mỗi khác biệt mới thành một case cố định. Đạt khi 200 chuỗi liên tiếp không ra khác biệt mới.

Đủ cả 4 mục thì ghi **`ĐẠT`**. Thiếu mục nào thì ghi **`CHƯA ĐẠT`** kèm con số còn thiếu. `ĐẠT` nói về độ đầy đủ của lần soát, không có nghĩa là NG = 0. Không viết "đã hết lỗi" hay "khớp 100%".

## 7. Đầu ra

Ghi vào `{thư mục báo cáo}/report.md`, cạnh ma trận, script và JSON kết quả:

1. **Kết quả cổng §6:** `ĐẠT` / `CHƯA ĐẠT`, con số của từng mục, số NG.
2. **Tóm tắt kiểm kê & §A7:** Danh sách file đã chốt theo §A và §B, kết quả chạy §A7 (khớp / file đọc bổ sung), và các sai lệch giữa `works/screens/{SID}.yaml` với code hệ cũ (nếu phát hiện).
3. **Độ phủ ID:** Mỗi danh sách `E, B, V, M, Q, S, O, N` có bao nhiêu ID, bao nhiêu đã chạy, ID nào chưa.
4. **Bảng đối chiếu cho từng `{SID}`**, gồm **mọi** case kể cả `Khớp`, chia rõ 4 mảng ở §2 (`1. Validate BE`, `2. Logic nghiệp vụ BE`, `3. Trạng thái màn hình FE`, `4. Logic nghiệp vụ & validate FE`):

| Mã case | Event / thao tác | Hệ cũ (`path:line` + kết quả chạy) | BE mới (`path:line`) | FE mới (`path:line` + kết quả chạy) | Mặt khác nhau (§5.3) | Kết luận | Ghi chú |
|---|---|---|---|---|---|---|---|

Giá trị cột **Kết luận** chỉ dùng đúng 1 trong 4 giá trị:
- `Khớp`
- `Khác — NG`
- `Khác — CR ({mã CR})`
- `Chưa xác minh`

5. **Danh sách NG theo nguyên nhân gốc:** mã case, bước tái hiện, `path:line` hai phía, file cần sửa, các case có thể bị ảnh hưởng khi sửa.
6. **`Chưa xác minh` và câu hỏi cần chốt:** gom hết vào một lần, kèm bước chạy thử.
7. **Dữ liệu DB đã ghi** ở từng hệ.
8. **Độ phủ đọc (bắt buộc ở cuối báo cáo):** Mỗi file ở §A và §B một dòng, ghi `số dòng đã đọc / tổng số dòng`. Thiếu một file trong danh sách kiểm kê thì báo cáo chưa xong.

## 8. Bước sau (khi người dùng yêu cầu sửa)

Sửa theo nguyên nhân gốc, không theo từng triệu chứng. Sửa hết đợt rồi gọi lại skill này ở chế độ **chạy lại** (§1). Chỉ báo sửa xong khi NG = 0 trên toàn bộ ma trận và đã liệt kê các case `Chưa xác minh`.
