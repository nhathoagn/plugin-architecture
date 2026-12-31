# Case validate, message và lỗi hệ thống

Dùng cho cả hai chế độ ở §1.1 của `SKILL.md`. Chế độ **đủ** dùng §1 làm danh sách câu hỏi khi ghép cặp các bước kiểm tra và message (§5.2 của `SKILL.md`), không sinh case cho mọi dòng. §2–§4 dùng khi chạy case. Chế độ **chỉ validate** dùng cả file.

## 1. Ma trận case

Lấy rule từ code hệ cũ (parser, rule, validator), không từ tài liệu. Các ô cùng loại và cùng rule dùng chung case.

| Nhóm | Case cần có |
|---|---|
| Màn ban đầu | Item hiển thị khi mới vào màn, theo từng trạng thái: lần đầu, mặc định / hết hạn, quay lại từ redirect |
| Rỗng | Rỗng; chỉ space half-width; chỉ space full-width (U+3000); rỗng nhiều ô cùng lúc |
| Trim, chuẩn hoá | Space đầu / cuối kèm giá trị đúng; full-width → half-width (số, chữ, ký hiệu); katakana / hiragana tự đổi |
| Độ dài | min−1, min, max, max+1. Tách "gõ trên màn hình" và "POST thẳng" |
| Ký tự | Ký tự cho phép; space ở giữa; ký hiệu không cho phép; ký hiệu full-width; kanji; hiragana; ngoài charset (vd ngoài Windows-31J) |
| Policy nghiệp vụ | Từng điều kiện riêng (vd mật khẩu thiếu số, thiếu chữ, thiếu ký tự đặc biệt, chứa user ID, trùng giá trị cũ) |
| Liên ô | Không khớp ô xác nhận; khác hoa / thường; ô xác nhận dài hơn |
| Thứ tự check | Hai lỗi thuộc hai tầng: hệ nào báo lỗi nào trước |
| Trạng thái dữ liệu | Bản ghi hoặc user bị xoá mềm; NULL; mặc định / hết hạn dẫn tới chuyển màn |
| Sau khi báo lỗi | Giá trị các ô: giữ nguyên, xoá trắng, hay hiện giá trị đã chuẩn hoá; ô nào được focus |
| Thành công | Happy path và các biến thể vẫn thành công (trim, full → half): màn đích, thông báo, item, dữ liệu phiên |
| Lỗi hệ thống | Sai liên tiếp N lần (lockout, rate-limit); 401 / hết session; 500; mất mạng |

## 2. Bẫy: lỗi không với tới được từ UI

Trước khi ghi "người dùng thấy message này", kiểm tra HTML render thật: `maxlength`, `type`, `pattern`, JS chặn phía client. Framework hệ cũ có thể tự render `MAXLENGTH` từ rule. Khi đó lỗi "quá dài" phía server không hiện qua UI.

- Case UI: mô phỏng đúng trình duyệt (giá trị bị cắt về max) và ghi message thật sự hiện ra.
- Case API: tách dòng riêng, mã case có hậu tố `-API`, Ghi chú "Người dùng không gặp qua UI".
- Hệ mới thiếu `maxLength` tương ứng thì ghi `Khác — NG` kèm `path:line` của FE.

## 3. Cách đo

- **Message:** chép nguyên văn từng dòng, giữ thứ tự, gồm cả header chung. Số dòng khác nhau là khác.
- **Ô đánh dấu lỗi:** đo computed style trên trình duyệt, không suy từ code. Ghi dấu hiệu nhận biết của mỗi hệ (vd hệ cũ nền `rgb(255,204,204)` qua `class="error"`, hệ mới viền `rgb(229,57,53)` qua `aria-invalid`).
- **Item màn hình:** lấy phần tử visible trong DOM trước và sau submit, kèm screenshot. Gồm message / banner (vị trí), label, ghi chú, nút (text, bật / tắt), link, ô nhập (`type`, `maxlength`, readonly), icon, breadcrumb, tiêu đề.
- **Behavior:** ghi riêng cho success và error:
  - URL đích, có `returnTo` không.
  - Cách hiện thông báo: inline, toast (tự tắt sau bao lâu), dialog, không hiện gì.
  - Giá trị và focus của các ô.
  - Nút khi đang gửi, có chặn double-submit không.
  - Session / cookie, số lần sai được đếm, dữ liệu đổi.
  - HTTP status và request đã gửi.
- **Nguồn kiểm chứng** của mỗi hệ, ghi ở từng case: `Chạy thật :8080`, `Chạy thật UI :5173`, `Chạy thật API :8000`, `Chạy thật UI :5173 (giả lập 500)`. Chưa chạy thì kết luận là `Chưa xác minh`, kèm lý do và `path:line`. Mặt nào chưa đo thì ghi `chưa đo`, không để trống.

## 4. An toàn

- Không chạy case đổi dữ liệu khó hoàn tác: đổi mật khẩu thành công, khoá tài khoản vĩnh viễn, gửi mail, xoá. Ghi `Chưa xác minh` kèm lý do.
- Không làm sập DB hoặc service để tạo lỗi 500. Hệ mới: giả lập ở trình duyệt (chặn request, trả 500 / 401, offline). Hệ cũ: ghi `Chưa xác minh` kèm `path:line`.
- Case lockout / rate-limit chạy cuối, hoặc dùng tài khoản riêng.
- Tài khoản test có thể khác nhau giữa hai hệ và có thể bị người khác đổi. Kết quả lạ thì đăng nhập lại để kiểm tra tài khoản trước khi kết luận là lỗi code.
- Sau bộ case có thể đổi trạng thái: đăng nhập lại để xác nhận trạng thái không đổi, ghi kết quả vào báo cáo.

## 5. Báo cáo của chế độ chỉ validate

Ghi vào `{thư mục báo cáo}/validation.md`. Bảng chứa **tất cả** case, kể cả `Khớp`. Cột Kết luận dùng 5 giá trị ở §7 của `SKILL.md`.

```markdown
# So sánh validate và lỗi hệ thống — <Màn / luồng>

- Ngày: YYYY-MM-DD
- Hệ cũ: <URL, container, config quan trọng>
- Hệ mới: FE <URL> + API <URL>
- Tài khoản: hệ cũ <id>, hệ mới <id>
- Dấu hiệu ô lỗi: hệ cũ <…>, hệ mới <…>
- Không đọc: <file hoặc phần nằm ngoài phạm vi validate>
- Không chạy: <case và lý do>. Kiểm tra dữ liệu sau khi chạy: <cách làm, kết quả>

**Kết quả:** ĐẠT / CHƯA ĐẠT (chỉ validate). N case, X NG, Y chưa xác minh.
**Số case khác theo mặt:** message A, ô lỗi B, item C, behavior D.

## Tóm tắt điểm khác

- **<Mã>** <input>: hệ cũ <…>, hệ mới <…>. Khác ở <mặt>. Nguyên nhân: <path:line hai phía>

## Item màn hình ban đầu

| Phần tử | Hệ cũ | Hệ mới | Kết luận | Ghi chú |
|---|---|---|---|---|

## Validation / Submit / Thành công / Lỗi hệ thống (mỗi nhóm một bảng)

| Mã | Input | Hệ cũ: message | Hệ cũ: ô lỗi | Hệ cũ: item, behavior | Hệ cũ: nguồn | Hệ mới: message | Hệ mới: ô lỗi | Hệ mới: item, behavior | Hệ mới: nguồn | Mặt khác nhau | Kết luận | Ghi chú |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
```

Trước khi báo xong: đếm lại số case trong dòng tổng cho khớp với bảng.
