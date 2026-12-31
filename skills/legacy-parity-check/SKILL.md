---
name: legacy-parity-check
description: Soát khác biệt hệ cũ ↔ hệ mới (legacy parity check) cho một hoặc nhiều mã màn hình `{SID}`, tìm hết lỗi trong một đợt — đọc code theo lời gọi của màn, so hai hệ trên code trước (ghép cặp từng bước, bảng trạng thái × sự kiện), chỉ sinh case từ chỗ khác hoặc chưa rõ rồi đóng băng bộ case, chạy thật cả hai hệ bằng script tự diff, báo NG theo nguyên nhân gốc và tách lỗi nền dùng chung. Có chế độ chỉ validate: so message, ô lỗi, item màn hình và behavior sau submit của một màn hoặc luồng. Không sửa code. Dùng khi được yêu cầu "parity check", "check parity", "soát khác biệt hệ cũ hệ mới", "so hệ cũ với hệ mới", "đối chiếu legacy", "tìm hết lỗi parity", "chạy lại parity", "kiểm tra parity", "so sánh validate hệ cũ/hệ mới", "đối chiếu message lỗi", "validation parity report", hoặc truyền mã màn hình (vd `DA2010`, `CA3020`, `DA2010, DA2020, DA2030`) để soát parity.
---

# legacy-parity-check — soát khác biệt hệ cũ ↔ hệ mới theo mã màn hình

Áp dụng khi người dùng truyền **một hoặc nhiều mã màn hình `{SID}`** (vd `DA2010`, hoặc cụm `DA2010, DA2020, DA2030`) để đối chiếu hành vi giữa hệ cũ và hệ mới. Kết quả là **báo cáo đối chiếu** và **bộ case chạy lại được**, không sửa code sản phẩm.

Mục tiêu: tìm hết khác biệt trong **một đợt**. Gặp lỗi thì ghi lại và chạy tiếp, không dừng ở lỗi đầu tiên. Skill không hứa "không còn lỗi": nó báo con số độ phủ và nêu rõ phần chưa kiểm tra.

## Thứ tự và cổng

So hai hệ trên code trước, viết case sau. `check-flows.mjs` chạy các cổng theo thứ tự và dừng ở cổng đầu tiên còn thiếu:

| Bước | Làm | Cổng |
|---|---|---|
| 1. Chốt CR và tiêu chí chặn MR (§0) | Mỗi mục trong nguồn CR có một dòng: áp hoặc không áp | `--stage cr` |
| 2. Đọc theo lời gọi (§4, §5.1) | File riêng đọc trọn, file chung chỉ hàm được gọi, cấu hình tự chạy luôn đọc | `--stage read` |
| 3. So trên code (§5.2) | Ghép cặp từng bước, và bảng trạng thái × sự kiện | `--stage compare` |
| 4. Sinh case rồi đóng băng (§5.2) | Case chỉ từ chỗ khác hoặc chưa rõ, cộng một case cho mỗi flow | `--freeze` |
| 5. Chạy thật, đối chiếu ngược (§5.3, §5.4) | Lượt đủ thứ nhất, tách lỗi nền | `--run {lượt}` |
| 6. Sửa khi được duyệt, lượt chốt (§8) | Bản build production | bộ chạy in "dùng được để kết luận" |

Một đợt có tối đa **hai** lượt đủ. Hết lượt thứ hai thì báo cáo rồi dừng, kể cả khi còn NG.

## 0. Trước khi làm

1. Đọc rule dự án (`AGENTS.md`, `CLAUDE.md`, `.fe-kit/config.yaml` nếu có). **Rule dự án thắng skill này.**
2. Xác định từ rule dự án và ghi lại trước khi kiểm kê:
   - Thư mục hệ cũ (`legacy.source`, vd `dev/`) và bảng mã file hệ cũ (vd Shift_JIS/CP932 cho `.java`, `.html`, `.sql`, JS cũ; UTF-8 cho `conf/message.xml`).
   - Thư mục BE mới (vd `tvmk_api/`) và thư mục FE mới (vd `tvmk_admin/`).
   - Nơi lưu spec, CR, thiết kế, hướng dẫn so SQL (vd `works/screens/{SID}.yaml`, `works/design/{SID}.md`, `docs/sql-parity.md`).
   - Host/môi trường staging/prod bị cấm gửi request và cổng chạy thử local của hệ cũ / hệ mới (vd `:8080` và `:5173`).
3. **Chốt CR.** Tra nguồn CR chuẩn theo rule dự án (vd tài liệu dự án qua MCP) và khối `cr:` trong yaml, gồm cả **luật chung** của dự án. Lưu nguyên văn từng nguồn thành file trong thư mục module. `cr.json` có một dòng cho **mỗi** mục trong nguồn: áp hay không áp cho màn, kèm trích dẫn và lý do. Script đếm mục từ file nguồn, nên không được tự rút gọn file đó. Mục đã huỷ (chữ gạch ngang) vẫn có dòng, ghi không áp. Hai nguồn lệch nhau thì gom lại hỏi người dùng một lần.
   **Mặc định là như hệ cũ, không hỏi.** Chỉ hỏi khi CR mâu thuẫn với nhau hoặc với quyết định trước, khi hệ cũ rõ ràng lỗi, hoặc khi hệ mới không thể làm giống. Mỗi câu hỏi nêu hành vi hệ cũ đã đo và đề xuất.
   **Chốt tiêu chí chặn MR trước lượt chạy.** Mặc định ở `severity` trong [`references/parity-config.md`](references/parity-config.md). Rule dự án có tiêu chí riêng thì dùng của dự án. Không đổi tiêu chí sau khi đã thấy kết quả.
4. **Kiểm tra môi trường trước khi đọc code.** Hai hệ mở được và đăng nhập được, DB của cả hai là local, không lượt nào khác đang dùng cùng DB, đủ RAM. Có bộ chạy (§5.3) thì dùng `run-all.mjs <module> --check`: script giữ file khóa theo DB và tự trả lại dữ liệu của lượt bị ngắt. Chạy hệ mới từ một worktree hoặc bản build riêng, để phiên khác sửa code không làm hỏng lượt chạy. Không đạt thì báo người dùng ngay, không thay chạy thật bằng đọc code.
5. **Đề nghị người dùng commit code hệ mới, adapter, case và `flows.json` trước lượt chốt.** Bộ chạy in commit đã đo và số file chưa commit. Ghi dòng đó vào báo cáo. Code chưa commit có thể mất hoặc đổi giữa hai lần đo, khi đó kết quả không còn giá trị.

## 1. Đầu vào và chuẩn hoá biến

- **Bắt buộc:** Một hoặc nhiều mã màn hình `{SID}` (vd `DA2010` hoặc `DA2010, DA2020, DA2030`). Chế độ chỉ validate nhận thêm tên luồng không có mã (vd đăng nhập, đổi mật khẩu).
- **Chạy lại:** Màn đã có bộ case từ lần trước (sau khi sửa lỗi) → dùng lại `flows.json`, bộ case và script cũ, chạy lại theo 3 tầng (§8). Đọc lại các file có hash khác `inventory.json` theo vai của file (§5.1), thêm case theo luật bộ case đóng băng (§5.2). Không kiểm kê hay đọc lại từ đầu. Case từ `Khớp` thành `Khác — NG` ghi là **regression**.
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
- Chỉ lập danh sách `V`, `M` và các nhánh `B`, `N` thuộc validate hoặc submit. Bỏ `flows.json`, các cổng của `check-flows.mjs` và §5.4.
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
- Đọc theo vai của file (§4), không đọc lướt bằng grep:
  - **File riêng của màn** (`own`): đọc trọn, từ dòng 1 tới dòng cuối.
  - **File dùng chung** (`shared`): đi từ lời gọi của màn, đọc trọn từng hàm được gọi và hàm mà nó gọi tiếp. Ghi tên hàm hoặc mục đã đọc. Không đọc phần màn không gọi.
  - **Cấu hình tự chạy** (`startup`): đọc trọn, dù màn không gọi. Gồm điểm khởi động app, cấu hình cache và gửi lại request, xử lý phiên, router.
- File hệ cũ mã hoá Shift_JIS / CP932 (`.java`, `.html`, `.sql`, JS cũ) → đọc bằng `iconv -f cp932 -t utf-8 <file>` (hoặc Python `encoding="cp932"`). File UTF-8 (vd `conf/message.xml`) đọc bằng UTF-8.
- `Khớp` cần **chạy thật trên cả hai hệ**. Ngoại lệ: giá trị tĩnh đọc code là đủ (SQL giống hệt, hằng số, danh sách cột ghi giống nhau) → ghi `Khớp`, Ghi chú `theo code` kèm `path:line` hai phía. Bước hoặc ô ghi `same` ở §5.2 mà không có case cũng ghi `theo code`, không ghi `Khớp`. Mỗi flow phải có ít nhất một case chạy thật.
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

- **§A. Hệ cũ:** A1 file riêng của màn, A2 code dùng chung mà màn gọi, A3 framework (đọc phần màn gọi, ghi `framework.md` dùng lại), A4 cấu hình và message, A5 phần giao tiếp với màn liên quan, A6 phần ngoài phạm vi kèm bằng chứng.
- **§A7. Cổng chống sót file:** chạy các lệnh trong file đó. Kết quả lạ thì đọc thêm và ghi vào báo cáo.
- **§B. Hệ mới:** B1 BE, B2 FE, B3 spec và CR, B4 cấu hình tự chạy.

## 5. Cách làm

### 5.1 Đọc và lập danh sách có ID

1. Lập danh sách §A1–A6 và §B1–B4, chạy §A7 để không sót file.
2. Đọc §A (A1 → A5), rồi §B (B1 → B4) theo vai của file (§3). Chưa kết luận ở bước này.
3. Ghi các danh sách dưới đây. Mỗi dòng có ID (`E01`, `B01`…) và `path:line`:

| Danh sách | Nội dung |
|---|---|
| `E` | Mọi event, nút, link, phím, `onchange`, `onblur`, popup, cách mở màn |
| `B` | Mọi nhánh `if`/`else`/`switch`/`catch`/`return` sớm trong Java và JS, kể cả hàm chung được gọi |
| `V` | Mọi ô nhập: bắt buộc, maxlength, đơn vị byte hay ký tự, kiểu, chuẩn hoá, giá trị mặc định |
| `M` | Mọi message: header, nội dung, tham số tên ô, ô đỏ, kiểu hiện (alert / confirm / trong màn) |
| `Q` | Mọi SQL: điều kiện, JOIN, NULL, sắp xếp, làm tròn, cột ghi, transaction, khoá |
| `S` | Mọi chỗ giữ dữ liệu của màn: biến trạng thái, form, URL, cache, cookie, session, ô ẩn, trạng thái batch, popup đang mở |
| `O` | Mọi đầu ra: CSV, in, batch, định dạng ngày và số, encoding, ký tự xuống dòng |
| `N` | Nhánh, validate, message có ở hệ **mới** mà hệ cũ không có |

4. Ghi `inventory.json`: mỗi file đã đọc một mục gồm đường dẫn, hệ (`side`), vai (`role`), hàm đã đọc (`parts`, cho file chung), SHA-256, số dòng, các ID lấy từ file đó. Chạy `check-flows.mjs <module> --stage read` tới khi đủ. Lần chạy lại dùng file này để biết phần nào cần đọc lại.
5. Agent con chỉ nhận file chưa có trong `inventory.json` hoặc đã đổi hash. Agent trả về ID kèm `path:line`, không trả nguyên code.

### 5.2 So trên code, rồi sinh case

**Flow** là một sự kiện: hành động của người dùng, một cách mở màn, một batch, hoặc **việc tự chạy** đọc từ cấu hình tự chạy (gửi lại request, đọc lại khi focus cửa sổ, trả lời về muộn, hết phiên). Back, Forward và F5 luôn là flow. Ghi `flows.json`, định dạng ở [`references/parity-config.md`](references/parity-config.md).

**a. Ghép cặp từng bước.** Tách mỗi flow thành các bước theo thứ tự xử lý: đổi giá trị, kiểm tra, đọc, ghi, message, trạng thái màn. Mỗi bước ghi hành vi và `path:line` của **cả hai hệ**, rồi ghi `verdict`:

- `same`: hai phía cho cùng kết quả với mọi đầu vào, kể cả rỗng, khoảng trắng, toàn góc và giá trị biên.
- `differ`: khác nhau, hoặc chỉ một hệ có bước này, hoặc khác thứ tự.
- `unknown`: đọc code chưa đủ để biết. Phần JS framework không có source luôn là `unknown`.

ID của hệ cũ không thuộc flow nào thì ghi vào `skipped` kèm lý do. **ID của hệ mới không được bỏ qua**: nhánh chỉ có ở hệ mới phải ghi hệ cũ làm gì ở chỗ đó.

**b. Bảng trạng thái × sự kiện.** Hàng là flow, cột là trạng thái `S`. Script quét code để tìm chỗ giữ dữ liệu; mỗi chỗ phải thuộc một trạng thái hoặc có lý do ở `notState`. Script chỉ biết các mẫu phổ biến, nên tự khai thêm phần nó không thấy (ô ẩn của framework, dữ liệu phiên, trạng thái batch trong DB). Mỗi ô ghi giá trị sau sự kiện ở hai hệ:

- Sự kiện không đụng tới trạng thái ở **cả hai hệ**: gom vào `still` kèm lý do. Trang hệ cũ tải lại toàn bộ thì trạng thái có thể đổi, không mặc định là `still`.
- Ô do một luật nền quyết định: trỏ tới luật đó (§5.4), không tạo case. Màn làm khác luật nền thì ghi ô bình thường.

Chạy `--stage compare` tới khi đủ. Verdict là **giả thuyết** đọc từ code: kết quả chạy khác thì sửa theo kết quả chạy. CR đã duyệt thì ghi mã ở `cr` của bước hoặc ô.

**c. Sinh case.** Chưa xong a và b thì chưa viết case. Case chỉ đến từ:

- Mỗi bước hoặc ô `differ` / `unknown`: ít nhất một case.
- Mỗi flow: ít nhất một case, kể cả khi mọi thứ là `same`.
- Một case phủ được nhiều ID thì gộp. Case nào cũng có `ids`.

Biến thể chữ gõ (toàn góc, max, ký tự lạ) so ở tầng validate theo **loại** ô. Trên trình duyệt chỉ giữ vài case cho mỗi loại. Khi viết case cho ô nhập, message và lỗi hệ thống, lấy cách đo ở [`references/validation.md`](references/validation.md) §2–§4. Ghi DB thì xét thêm hai tab cùng ghi, và dữ liệu đổi giữa lúc tìm và lúc ghi.

**d. Đóng băng.** Chạy `check-flows.mjs <module> --freeze`. Từ đó chỉ thêm case khi có một trong ba lý do, ghi ở `added` của case: lỗi thật được báo (`bug`), CR mới (`cr`), nhánh code mới (`branch`). Không thêm case vì nghĩ ra tổ hợp mới. Không bỏ case; case không chạy được thì đưa vào `skip` kèm lý do.

Script không thấy được trạng thái hoặc nhánh mà cả người đọc và bộ quét đều sót. Ghi rõ giới hạn này trong báo cáo.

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

### 5.4 Đối chiếu ngược và lỗi nền

1. Gom nguyên nhân (§5.5), rồi chạy `check-flows.mjs <module> --run {lượt}`. Script báo:
   - CR có áp mà lượt chạy không thấy khác biệt: **nghi chưa làm CR**. Kiểm tra lại. Hệ cũ vốn đã như CR thì ghi `noDiff` kèm `path:line`.
   - Case lệch chưa có nguyên nhân.
   - Nguyên nhân thiếu mức (`severity`) hoặc bằng chứng (`proof`).
2. **Luật nền** là điều phần dùng chung quyết định cho mọi màn. Soát một lần cho cả dự án, ghi `platform.json` dùng chung. Sáu luật gốc, vì trang hệ cũ tải lại toàn bộ còn hệ mới thì không:
   - Lỗi nhập hiện ngay sau một request.
   - Trả lời cũ không đè lên màn mới hơn.
   - Hết phiên thì về đăng nhập và không mất chữ đã gõ.
   - Dữ liệu chỉ đọc lại khi người dùng thao tác.
   - Back đổi cả trang, gồm cả popup.
   - F5 rồi Back vẫn giữ chữ đã gõ.
3. Chưa có `platform.json` thì đo các luật này **trước cổng `compare`**, trong một module riêng (vd `works/parity/PLATFORM/`) dùng màn đang soát làm mẫu, trên bản build production, rồi ghi file. Lượt này không tính vào hai lượt đủ của màn. Màn sau dùng lại kết quả. Đo lại luật khi cấu hình tự chạy hoặc hook chung đổi.
4. Lỗi nền ghi vào nguyên nhân với `platform: '{mã luật}'`. Báo cáo để riêng và **không tính vào NG của màn**. Vẫn phải nêu cho người dùng, vì nó ảnh hưởng mọi màn.

### 5.5 Gom nguyên nhân

Gom NG theo nguyên nhân gốc. Với mỗi nguyên nhân, tìm mọi chỗ khác trong màn có cùng mẫu lỗi. Chỗ đó có lỗi thật thì thêm case với `added.kind` là `bug`. Mỗi nguyên nhân có `severity` theo tiêu chí đã chốt và `proof` (lượt, mã case, `path:line`).

## 6. Điều kiện hoàn thành

1. Mọi case đã đóng băng đã chạy trên cả hai hệ, trừ case trong `skip`.
2. `check-flows.mjs <module> --run {lượt}` exit 0: đủ mọi cổng, và mọi lệch có nguyên nhân, mức và bằng chứng.

Đủ thì ghi **`ĐẠT`**. Thiếu thì ghi **`CHƯA ĐẠT`** kèm danh sách còn thiếu. `ĐẠT` nói về độ đầy đủ của lần soát, không có nghĩa là NG = 0. Không viết "đã hết lỗi" hay "khớp 100%". Đủ điều kiện thì dừng, không tự thêm vòng kiểm tra.

Chỉ làm khi người dùng yêu cầu: đo coverage bằng công cụ, cài lỗi giả để thử bộ case, chạy chuỗi thao tác ngẫu nhiên.

## 7. Đầu ra

Ghi vào `{thư mục báo cáo}/report.md`, cạnh bộ case, script và JSON kết quả:

1. **Kết quả §6:** `ĐẠT` / `CHƯA ĐẠT`, số case, số NG của màn (chặn MR / không chặn), số lỗi nền, độ phủ bảng (dòng `đã trả lời X/Y ô` của script, kèm số ô ghi không đổi), commit đã đo, số file chưa commit.
2. **Tóm tắt kiểm kê & §A7:** File đọc bổ sung ngoài §A (nếu có) và sai lệch giữa `works/screens/{SID}.yaml` với code hệ cũ (nếu có).
3. **Bảng đối chiếu cho từng `{SID}`**, chia 4 mảng ở §2. Bảng này chỉ ghi case **không** `Khớp`. Case `Khớp` nằm trong file case với mã case và kết quả, không chép lại:

| Mã case | Event / thao tác | Hệ cũ (`path:line` + kết quả chạy) | BE mới (`path:line`) | FE mới (`path:line` + kết quả chạy) | Mặt khác nhau (§5.3) | Kết luận | Ghi chú |
|---|---|---|---|---|---|---|---|

Giá trị cột **Kết luận** chỉ dùng đúng 1 trong 5 giá trị:
- `Khớp`
- `Khác — NG`
- `Khác — CR ({mã CR})`
- `Khác — đã chốt giữ ({ngày})`: chỉ khi người dùng quyết định giữ, có trong `decisions.json`
- `Chưa xác minh`

4. **Danh sách NG theo nguyên nhân gốc**, lỗi nền ở bảng riêng: mức và tiêu chí chặn MR, bằng chứng, mã case, bước tái hiện, `path:line` hai phía, file cần sửa, các case có thể bị ảnh hưởng khi sửa.
5. **`Chưa xác minh` và câu hỏi cần chốt:** gom hết vào một lần, kèm bước chạy thử.
6. **Dữ liệu DB đã ghi** ở từng hệ.
7. **Độ phủ đọc (bắt buộc ở cuối báo cáo):** Mỗi file ở §A và §B một dòng. File riêng và cấu hình tự chạy ghi `số dòng đã đọc / tổng số dòng`. File chung ghi các hàm đã đọc. Thiếu một file trong danh sách kiểm kê thì báo cáo chưa xong.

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
   | 3. Lượt chốt: đủ case, cả hai hệ, hệ mới là bản build production | Một lần, ở cuối đợt | không tùy chọn | **Có** |

4. **Rút gọn code và đưa diff cho người dùng duyệt trước tầng 3.** Code đổi sau tầng 3 thì chạy lại nhóm liên quan và ghi rõ trong báo cáo.
5. Một nguyên nhân sửa 2 lần vẫn hỏng: dừng vá, viết bảng trạng thái của luồng đó ở hệ cũ rồi mới sửa tiếp.
6. Tầng 3 là lượt đủ thứ hai và cũng là lượt cuối. Còn NG thì báo cáo và để người dùng quyết định, không tự mở lượt thứ ba. Bộ chạy không kết luận khi hệ mới chạy bằng dev server, vì dev server có thể giấu lỗi (vd không gửi lại request).

## 9. Nhiều màn, nhiều phiên

- Phần riêng của mỗi nhóm màn nằm trong `parity.config.mjs` và file case. Thiếu chức năng ở bộ chạy thì thêm vào bộ chạy chung, không vá riêng trong module.
- Màn có batch, CSV, in: đọc luồng xuất của hệ cũ trước. Luồng đó có thể xoá dữ liệu, khi đó chỉ chạy trên DB mà rule dự án cho phép.
- Bộ case đóng băng, `cases.lock.json`, `flows.json`, `inventory.json`, `cr.json`, `decisions.json` và `platform.json` phải sống qua các đợt. Dự án dọn thư mục báo cáo sau mỗi lượt thì hỏi người dùng nơi lưu trước khi dọn.
- Module trên 100 case thì chia phiên: (1) chốt CR, so trên code và đóng băng case, (2) chạy và gom nguyên nhân, (3) sửa, (4) chốt. Mỗi phiên một việc.
- Context tới khoảng 200 nghìn token thì ghi `HANDOFF.md` trong thư mục báo cáo rồi dừng, mời người dùng mở phiên mới. File này **tối đa một trang**, chỉ có trạng thái hiện tại: lượt chạy cuối, việc kế tiếp, điều người dùng đã chốt, cách bật môi trường. Ghi đè nội dung cũ, không nối thêm lịch sử.
- Lệnh bị chặn vì hook khác viết lại lệnh (vd `rtk`): dùng công cụ đọc file có sẵn. Không sửa cấu hình của người dùng.
