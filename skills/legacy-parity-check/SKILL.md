---
name: legacy-parity-check
description: Soát khác biệt hệ cũ ↔ hệ mới (legacy parity check) cho một hoặc nhiều mã màn hình `{SID}`, tìm hết lỗi trong một đợt — kiểm kê và đọc trọn file hai hệ, viết expected theo từng flow, lập ma trận case cố định (thứ tự xử lý, hai lỗi cùng lúc, event × trạng thái, chuỗi thao tác, đồng thời, giá trị biên), chạy thật cả hai hệ bằng script tự diff, tìm chỗ sót một vòng rồi báo NG theo nguyên nhân gốc. Có chế độ chỉ validate: so message, ô lỗi, item màn hình và behavior sau submit của một màn hoặc luồng. Không sửa code. Dùng khi được yêu cầu "parity check", "check parity", "soát khác biệt hệ cũ hệ mới", "so hệ cũ với hệ mới", "đối chiếu legacy", "tìm hết lỗi parity", "chạy lại parity", "kiểm tra parity", "so sánh validate hệ cũ/hệ mới", "đối chiếu message lỗi", "validation parity report", hoặc truyền mã màn hình (vd `DA2010`, `CA3020`, `DA2010, DA2020, DA2030`) để soát parity.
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
   **Mặc định là như hệ cũ, không hỏi.** Chỉ hỏi khi CR mâu thuẫn với nhau hoặc với quyết định trước, khi hệ cũ rõ ràng lỗi, hoặc khi hệ mới không thể làm giống. Mỗi câu hỏi nêu hành vi hệ cũ đã đo và đề xuất.
4. **Kiểm tra môi trường trước khi đọc code.** Hai hệ mở được và đăng nhập được, DB của cả hai là local, không lượt nào khác đang dùng cùng DB, đủ RAM. Có bộ chạy (§5.3) thì dùng `run-all.mjs <module> --check`: script giữ file khóa theo DB và tự trả lại dữ liệu của lượt bị ngắt. Chạy hệ mới từ một worktree hoặc bản build riêng, để phiên khác sửa code không làm hỏng lượt chạy. Không đạt thì báo người dùng ngay, không thay chạy thật bằng đọc code.
5. **Đề nghị người dùng commit code hệ mới, adapter, case và `flows.json` trước lượt chốt.** Bộ chạy in commit đã đo và số file chưa commit. Ghi dòng đó vào báo cáo. Code chưa commit có thể mất hoặc đổi giữa hai lần đo, khi đó kết quả không còn giá trị.

## 1. Đầu vào và chuẩn hoá biến

- **Bắt buộc:** Một hoặc nhiều mã màn hình `{SID}` (vd `DA2010` hoặc `DA2010, DA2020, DA2030`). Chế độ chỉ validate nhận thêm tên luồng không có mã (vd đăng nhập, đổi mật khẩu).
- **Chạy lại:** Màn đã có ma trận từ lần trước (sau khi sửa lỗi) → dùng lại `flows.json`, ma trận và script cũ, chạy lại theo 3 tầng (§8). Đọc lại trọn các file có hash khác `inventory.json` (§5.1), thêm case cho nhánh mới. Không kiểm kê hay đọc lại từ đầu. Case từ `Khớp` thành `Khác — NG` ghi là **regression**.
- **Tuỳ chọn:** Figma / ảnh thiết kế màn, phạm vi ưu tiên, tài liệu thiết kế màn.
- Từ mỗi `{SID}`, tự suy các biến dùng xuyên suốt báo cáo:
  - `{GROUP}`: 4 ký tự đầu viết hoa (vd `DA2010` → `DA20`).
  - `{group}`: `{GROUP}` viết thường (vd `da20`).
  - `{sid}`: `{SID}` viết thường (vd `da2010`).
- **Điều kiện dừng:** Nếu thiếu cả nguồn hệ cũ lẫn spec màn (`works/screens/{SID}.yaml`) cho màn được hỏi → dừng, hỏi người dùng; không đoán nghiệp vụ.

### 1.1 Chọn chế độ

| Chế độ | Khi nào | Phạm vi |
|---|---|---|
| **Đủ** (mặc định) | Truyền `{SID}`, "check parity", "tìm hết lỗi" | Toàn bộ skill này |
| **Chỉ validate** | Người dùng nói rõ chỉ so validate, message, ô lỗi; hoặc luồng không có `{SID}` | Validate, message, item, kết quả submit, lỗi hệ thống |

Ghi chế độ đã chọn ở đầu báo cáo. Chế độ chỉ validate theo §0, §3 và [`references/validation.md`](references/validation.md), với các điểm khác sau:

- Chỉ kiểm kê và đọc trọn các file có validate, message và xử lý submit ở hai hệ, gồm cả framework (§A3). Ghi rõ phần không đọc.
- Chỉ lập danh sách `V`, `M` và các nhánh `B`, `N` thuộc validate hoặc submit. Bỏ `flows.json` và §5.4.
- Được chạy tay trên trình duyệt. Dùng bộ chạy ở §5.3 khi module đã có sẵn cấu hình.
- Báo cáo theo §5 của `references/validation.md`, thay cho §7. HTML kèm ảnh chỉ làm khi được yêu cầu.
- Kết quả ghi `ĐẠT (chỉ validate)` hoặc `CHƯA ĐẠT (chỉ validate)`. Không dùng nó để kết luận cả màn đã soát xong.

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
- Nhóm NG người dùng đã quyết định thì ghi vào `decisions.json` (`sửa` / `giữ` / `chờ`, ngày, lý do). Lần chạy sau đọc file này và không hỏi lại. Báo cáo tách `NG mới`, `NG đã biết` và `Khác — đã chốt giữ`. Nhóm `sửa` và `chờ` vẫn đếm là NG.
- Khác biệt có CR đã duyệt (khối `cr:` trong `works/screens/{SID}.yaml` hoặc nguồn CR dự án) → ghi `Khác — CR ({mã CR})`, không ghi `Khác — NG`.
- Logic theo hệ cũ (trừ khi có CR đã duyệt). Nhãn, bố cục, chữ trên nút theo thiết kế/Figma hoặc CR đổi nhãn đã duyệt (vd `CR-label-unify`, `CR-half-width-kana`) — không đánh `NG` oan cho khác biệt nhãn do Figma/CR.
- Hành vi do JS framework hệ cũ (`yh.yhFramework.ui.*`, lịch `FieldDate`, `SelectorOpener`, popup widget...) không có trong source hệ cũ hoặc phụ thuộc dữ liệu thật → phải chạy thật trên cả hai hệ (§5.3). Chỉ khi không chạy được mới ghi `Chưa xác minh` kèm lý do và bước chạy thử. Không đoán.
- Không gửi request tới host staging/prod bị cấm theo rule dự án.
- `works/screens/{SID}.yaml` và tài liệu thiết kế chỉ là bản tóm tắt. Khi yaml khác code hệ cũ, tin code hệ cũ và ghi sai lệch đó vào báo cáo.

## 4. Tự kiểm kê file trước khi đọc (§A & §B)

Trước khi đọc chi tiết, lập danh sách file đầy đủ theo khung ở [`references/inventory.md`](references/inventory.md), kèm tổng số dòng của từng file.

- **§A. Hệ cũ:** A1 file riêng của màn, A2 code dùng chung mà màn gọi, A3 framework (đọc một lần, ghi `framework.md` dùng lại), A4 cấu hình và message, A5 phần giao tiếp với màn liên quan, A6 phần ngoài phạm vi kèm bằng chứng.
- **§A7. Cổng chống sót file:** chạy các lệnh trong file đó. Kết quả lạ thì đọc thêm và ghi vào báo cáo.
- **§B. Hệ mới:** B1 BE, B2 FE, B3 spec và CR.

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

### 5.2 Viết expected theo flow, rồi lập ma trận case (ghi file trước khi chạy)

**Flow** là một hành động của người dùng trên màn, một cách mở màn, hoặc một batch. Ghi `flows.json` cạnh ma trận, định dạng ở [`references/parity-config.md`](references/parity-config.md):

1. Mỗi flow liệt kê các ID ở §5.1 thuộc về nó (`from`), và các dòng expected theo thứ tự xử lý: kiểm tra, message, dữ liệu ghi, trạng thái màn sau đó.
2. Mỗi dòng expected ngắn, có ID (`F06.1`) và nguồn: `path:line`, lượt chạy hệ cũ, hoặc mã CR. CR đã duyệt thay dòng của hệ cũ, và nguồn ghi mã CR.
3. ID không thuộc flow nào thì ghi vào `skipped` kèm lý do.
4. Chạy `check-flows.mjs <module>`. Script báo ID chưa gắn flow, dòng thiếu nguồn, và dòng chưa có case. Sửa tới khi exit 0.

Expected đọc từ code là **giả thuyết**. Kết quả chạy hệ cũ khác dòng expected thì sửa dòng đó theo kết quả chạy. Không viết chương trình mô phỏng màn hình từ expected: kết luận vẫn lấy từ diff giữa hai hệ. Script không thấy được nhánh mà người đọc bỏ sót khỏi `inventory.json`, nên §5.4 vẫn bắt buộc.

Mỗi dòng expected có ít nhất một case (`ids` của case trỏ tới dòng đó). **Một case phủ được nhiều ID thì gộp**, không viết case trùng. Ngoài case đơn, xét đủ các nhóm sau:

| Nhóm | Case cần có |
|---|---|
| a. Thứ tự xử lý | Với mỗi event, ghi chuỗi bước của từng hệ (chuẩn hoá, đảo ngày, validate, confirm, khoá form, check nghiệp vụ, ghi, vẽ lại màn). Tạo case cho mỗi chỗ lệch thứ tự |
| b. Hai lỗi cùng lúc | Một case cho mỗi cặp **tầng** lỗi kề nhau, và cho các ô có validate liên quan nhau. Không ghép mọi cặp ô |
| c. Event × trạng thái | Mỗi event ở các trạng thái `S` có thể làm kết quả khác đi. Trạng thái cho cùng kết quả thì lấy một đại diện. Luôn có: sau tìm, sau lỗi nhập, sau lỗi nghiệp vụ, sau ghi thành công |
| d. Chuỗi thao tác | Đổi điều kiện sau khi tìm rồi ghi, bấm lần 2, lỗi → sửa → bấm lại, F5 / Back / Forward khi màn giữ trạng thái, mở thẳng URL có event |
| e. Đồng thời | Chỉ cho event ghi DB: hai tab cùng ghi một bản ghi; dữ liệu đổi giữa lúc tìm và lúc ghi |
| f. Giá trị biên | Theo **loại** ô, không lặp cho từng ô cùng loại và cùng rule: rỗng, max / max+1, toàn góc, ngày sai / ngược, số lẻ cần làm tròn, NULL trong DB, 0 / 1 / nhiều dòng |
| g. Quyền | Mỗi mức quyền mà code có phân nhánh |

Case cho ô nhập, message và lỗi hệ thống lấy theo [`references/validation.md`](references/validation.md) §1–§4.

Nhóm không áp dụng cho màn thì ghi một dòng lý do cho cả nhóm.

### 5.3 Chạy thật cả hai hệ

1. Xác nhận dữ liệu test ở hai DB tương đương. Lệch dữ liệu không phải NG của code: sửa điều kiện case rồi chạy lại.
2. Dùng bộ chạy có sẵn ở `scripts/` của skill. Mỗi module chỉ viết `parity.config.mjs`, file case và một adapter cho mỗi hệ, theo [`references/parity-config.md`](references/parity-config.md). Không chép bộ chạy vào dự án. Script tự thu, tự diff, xuất JSON. Kết luận lấy từ diff.
3. Mỗi case so đủ 7 mặt, ghi riêng từng mặt:
   1. header, nội dung, thứ tự và cách chia dòng của message
   2. ô bị đánh dấu đỏ
   3. ô khoá, nút, bảng: hiện hay ẩn, bật hay tắt
   4. giá trị các ô sau thao tác
   5. dữ liệu kết quả và thứ tự dòng
   6. các cột DB đã ghi
   7. điều hướng, popup, file xuất (gồm cả tham số batch và nội dung file)
4. Diff so **nguyên văn**. Chỗ chỉ khác toàn góc / nửa góc hoặc khoảng trắng có hậu tố `width` ở tên mặt, và vẫn là khác biệt. Adapter trả chữ gốc, không trim, không chuẩn hoá. Diff chỉ bỏ qua khác biệt có trong danh sách loại trừ. Mỗi mục loại trừ ghi mã CR hoặc "UI thuần" kèm lý do.
5. Case ghi DB chạy tuần tự. Chỉ việc đọc file mới giao cho nhiều agent song song.
6. Giữ thời gian chạy ngắn mà không bỏ case. Bộ chạy đã lo chia nhóm, dùng lại hệ cũ, chạy tiếp (`--resume`), dừng khi code đổi và in 10 case chậm nhất. Phần còn lại:
   - Chạy nền bằng một lệnh. Chỉ đọc dòng tổng, case lệch, và `compare-runs.mjs` để thấy case đổi kết quả.
   - Không chờ cache hết hạn. Chạy hệ mới trên instance test riêng, cache riêng, TTL ngắn cho master (kể cả master của hệ ngoài). Giữ ít nhất một case với TTL thật.
   - Lượt trong lúc sửa dùng lại kết quả và ảnh hệ cũ (`--reuse`). Lượt chốt chạy cả hai hệ.
   - Case chạm giới hạn thời gian thì tìm nguyên nhân, không coi là chậm.
7. Hệ nào không chạy được thì nói với người dùng và ghi các case liên quan là `Chưa xác minh`. Không thay chạy thật bằng đọc code.

### 5.4 Tìm chỗ sót — một vòng

1. Một agent mới đọc source hai hệ và ma trận case, không xem kết luận. Yêu cầu: chỉ ra nhánh hoặc tổ hợp chưa có case. Công cụ không có sub-agent thì tự làm.
2. Đối chiếu ma trận với danh sách bug cũ của màn (nếu có).
3. Thêm case còn thiếu theo **nhóm** và chạy. Chỉ làm thêm một vòng khi vòng này ra NG mới. Tối đa 2 vòng, còn NG mới ở vòng 2 thì ghi vào phần chưa kiểm tra.

### 5.5 Gom nguyên nhân

Gom NG theo nguyên nhân gốc. Với mỗi nguyên nhân, tìm mọi chỗ khác trong màn có cùng mẫu lỗi và thêm case cho chỗ đó.

## 6. Điều kiện hoàn thành

1. Mọi case trong ma trận đã chạy trên cả hai hệ, hoặc đã có kết luận `theo code` (§3).
2. `check-flows.mjs` exit 0: mọi ID thuộc một flow hoặc có lý do bỏ qua kèm `path:line`, và mọi dòng expected có nguồn và có case.
3. Đã xong §5.4.

Đủ thì ghi **`ĐẠT`**. Thiếu thì ghi **`CHƯA ĐẠT`** kèm danh sách còn thiếu. `ĐẠT` nói về độ đầy đủ của lần soát, không có nghĩa là NG = 0. Không viết "đã hết lỗi" hay "khớp 100%". Đủ điều kiện thì dừng, không tự thêm vòng kiểm tra.

Chỉ làm khi người dùng yêu cầu: đo coverage bằng công cụ, cài lỗi giả để thử bộ case, chạy chuỗi thao tác ngẫu nhiên.

## 7. Đầu ra

Ghi vào `{thư mục báo cáo}/report.md`, cạnh ma trận, script và JSON kết quả:

1. **Kết quả §6:** `ĐẠT` / `CHƯA ĐẠT`, số case, số NG, commit đã đo, số file chưa commit.
2. **Tóm tắt kiểm kê & §A7:** File đọc bổ sung ngoài §A (nếu có) và sai lệch giữa `works/screens/{SID}.yaml` với code hệ cũ (nếu có).
3. **Bảng đối chiếu cho từng `{SID}`**, chia 4 mảng ở §2. Bảng này chỉ ghi case **không** `Khớp`. Case `Khớp` nằm trong file ma trận với mã case và kết quả, không chép lại:

| Mã case | Event / thao tác | Hệ cũ (`path:line` + kết quả chạy) | BE mới (`path:line`) | FE mới (`path:line` + kết quả chạy) | Mặt khác nhau (§5.3) | Kết luận | Ghi chú |
|---|---|---|---|---|---|---|---|

Giá trị cột **Kết luận** chỉ dùng đúng 1 trong 5 giá trị:
- `Khớp`
- `Khác — NG`
- `Khác — CR ({mã CR})`
- `Khác — đã chốt giữ ({ngày})`: chỉ khi người dùng quyết định giữ, có trong `decisions.json`
- `Chưa xác minh`

4. **Danh sách NG theo nguyên nhân gốc:** mã case, bước tái hiện, `path:line` hai phía, file cần sửa, các case có thể bị ảnh hưởng khi sửa.
5. **`Chưa xác minh` và câu hỏi cần chốt:** gom hết vào một lần, kèm bước chạy thử.
6. **Dữ liệu DB đã ghi** ở từng hệ.
7. **Độ phủ đọc (bắt buộc ở cuối báo cáo):** Mỗi file ở §A và §B một dòng, ghi `số dòng đã đọc / tổng số dòng`. Thiếu một file trong danh sách kiểm kê thì báo cáo chưa xong.

### 7.1 Báo cáo HTML kèm ảnh

`report-html.mjs` dựng một file HTML nhúng sẵn ảnh từ JSON kết quả, đặt ở thư mục báo cáo UT của dự án (vd `works/ut-report/{GROUP}-parity-{ngày}.html`). Agent không viết HTML bằng tay.

- **Ảnh lấy ngay trong lượt chạy case**, không chạy riêng một lượt để chụp. Bật chụp từ lượt điều tra đầu tiên: ảnh hệ cũ dùng lại sau khi sửa, ảnh hệ mới thành ảnh trước khi sửa. Chỉ giữ ảnh của: case NG, case CR, case vừa sửa, và một case `Khớp` đối chứng cho mỗi nhóm nguyên nhân. Case khác chỉ có dòng trong bảng.
- **Mỗi case:** thao tác bằng ngôn ngữ của người dùng, ảnh hệ cũ | hệ mới, message gốc kèm bản dịch, dữ liệu DB đã ghi, mặt khác nhau, kết luận, mã CR. Case vừa sửa có thêm ảnh trước khi sửa, lấy từ lần chạy trước.
- **Đầu trang:** kết quả §6, số case theo kết luận, bộ lọc theo màn và kết luận. `NG mới` tách khỏi `NG đã biết`. Bấm ảnh để phóng to.
- **`alert()` / `confirm()` gốc của trình duyệt** không có trong ảnh Playwright: chụp cửa sổ bằng công cụ của hệ điều hành cho riêng các case này. Không chụp được thì ghi "popup, chỉ có chữ".
- **Script báo lỗi** khi thiếu ảnh, ảnh hỏng, message chưa dịch, hoặc số case lệch với JSON. Agent chỉ mở xem ảnh của case NG và case vừa sửa.

## 8. Bước sau (khi người dùng yêu cầu sửa)

1. Chưa `ĐẠT` thì chưa sửa, trừ khi người dùng chấp nhận phần còn thiếu.
2. Lập một bảng cho cả đợt: nguyên nhân gốc → **mọi file sẽ đổi** → mã case. Hỏi mọi điểm cần chốt và xin duyệt danh sách file trong **một lần**.
   - F5, Back, gửi lại form: hỏi người dùng muốn giữ hay bỏ. Không tự giả lập.
   - Dự án có hook fe-kit và đợt sửa đụng hơn 2 file: đề nghị người dùng khai `bug_file_budget` trong `.fe-kit/config.yaml` đã commit, chỉ trên nhánh sửa parity. Không tự tạo file này.
3. Sửa theo nguyên nhân gốc. Chạy lại theo 3 tầng, tầng trước sạch mới lên tầng sau:

   | Tầng | Khi nào | Lệnh | Dùng để kết luận |
   |---|---|---|---|
   | 1. Case của nguyên nhân | Sau mỗi nguyên nhân | `--cause K --reuse {lượt trước}` | Không |
   | 2. Case của màn | Xong các nguyên nhân của màn | `--screen S --reuse {lượt trước}` | Không |
   | 3. Đủ ma trận, cả hai hệ | Một lần, ở cuối đợt | không tùy chọn | **Có** |

4. **Rút gọn code và đưa diff cho người dùng duyệt trước tầng 3.** Code đổi sau tầng 3 thì chạy lại nhóm liên quan và ghi rõ trong báo cáo.
5. Một nguyên nhân sửa 2 lần vẫn hỏng: dừng vá, viết bảng trạng thái của luồng đó ở hệ cũ rồi mới sửa tiếp.
6. Xong khi tầng 3 có NG = 0 và đã liệt kê các case `Chưa xác minh`.

## 9. Nhiều màn, nhiều phiên

- Phần riêng của mỗi nhóm màn nằm trong `parity.config.mjs` và file case. Thiếu chức năng ở bộ chạy thì thêm vào bộ chạy chung, không vá riêng trong module.
- Màn có batch, CSV, in: đọc luồng xuất của hệ cũ trước. Luồng đó có thể xoá dữ liệu, khi đó chỉ chạy trên DB mà rule dự án cho phép.
- Module trên 100 case thì chia phiên: (1) chốt CR và lập case, (2) chạy và gom nguyên nhân, (3) sửa, (4) chốt. Mỗi phiên một việc.
- Context tới khoảng 200 nghìn token thì ghi `HANDOFF.md` trong thư mục báo cáo rồi dừng, mời người dùng mở phiên mới. File này **tối đa một trang**, chỉ có trạng thái hiện tại: lượt chạy cuối, việc kế tiếp, điều người dùng đã chốt, cách bật môi trường. Ghi đè nội dung cũ, không nối thêm lịch sử.
- Lệnh bị chặn vì hook khác viết lại lệnh (vd `rtk`): dùng công cụ đọc file có sẵn. Không sửa cấu hình của người dùng.
