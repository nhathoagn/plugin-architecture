---
name: bug-report
description: Viết ticket bug Redmine cho một màn theo mẫu của team — Subject [{Phase}][{SID}][R{n}], Description gồm Pre-condition / Step / Actual / Tham khảo hệ thống cũ / Expected, kèm Cause Analytics, Corrective Action và các case Verify. Dùng khi được yêu cầu "viết bug", "log bug", "tạo ticket bug", "viết Description bug", "viết lại bug cho chuẩn", hoặc mô tả một lỗi để đưa lên Redmine.
---

# bug-report — viết ticket bug Redmine

Mẫu lấy từ một ticket thật của dự án viết lại hệ cũ (Bug #19575, màn CA3020, Integration Test vòng 1).
Người đọc là dev sửa lỗi và tester verify. Họ phải tái hiện được lỗi chỉ từ ticket.

## 0. Trước khi viết

1. Đọc rule của dự án (`AGENTS.md` / `CLAUDE.md` ở gốc repo). **Rule dự án thắng skill này.**
   Dự án đã có skill hoặc mẫu bug riêng: dùng cái đó.
2. Từ rule dự án, ghi lại:
   - File spec của màn (yaml, markdown theo mã màn) và nơi ghi CR.
   - Nguồn hệ cũ, nếu dự án là bản viết lại.
   - Luật đổi tên nhãn đang áp dụng. Ticket ghi nhãn hệ mới đang hiển thị.

## 1. Đầu vào

- `{SID}`: mã màn, ví dụ `CA3020`. `{GROUP}`: mã nhóm menu, ví dụ `CA30`.
- Hiện tượng người dùng thấy, thao tác đã làm, dữ liệu đã nhập.
- Thiếu thao tác hoặc giá trị nhập: hỏi lại. Không tự bịa bước.

## 2. Kiểm hệ cũ trước khi viết

Mục `Tham khảo hệ thống cũ` là căn cứ để gọi đây là bug. Không viết theo trí nhớ.

1. Đọc spec của màn ở đúng event liên quan.
2. Spec thiếu chi tiết: đọc source hệ cũ ở đúng event đó. Ghi `file:dòng`.
3. Hành vi đúng là CR, không phải hệ cũ: lấy từ CR đã duyệt. Ghi mã CR trong mục này.
4. Không có spec và không có source hệ cũ: dừng, hỏi người phụ trách. Không đoán.
5. Dự án không phải bản viết lại: đổi tên mục thành `Tham khảo spec` và trích spec.

## 3. Subject

```text
[{Phase}][{SID}][R{round}] {hiện tượng}
```

- `{Phase}`: giai đoạn test. `ITE` = Integration Test.
- `{round}`: vòng test, ví dụ `R1`.
- `{hiện tượng}`: một câu ngắn. Nêu thao tác và kết quả sai. Không nêu nguyên nhân, không nêu cách sửa.
- Giữ nhãn đúng như trên màn, không dịch: `受注納期`.
- Bỏ chi tiết mà Step đã nêu. Ví dụ: Subject dưới đây không ghi thêm đuôi "theo từng ký tự".

Ví dụ: `[ITE][CA3020][R1] Đang nhập 受注納期 (chưa rời ô) thì 希望出荷日 / 製造納期 đã tự fill`

## 4. Description

Đủ 5 mục, đúng thứ tự, đúng tên mục. Mỗi mục là một tiêu đề in đậm, kết thúc bằng dấu `:`.

```markdown
**Pre-condition:**

- {URL môi trường test}
- Account: {user}/{password}
- {dữ liệu cần có trước, nếu có}

**Step:**

1. Select menu {GROUP} {tên menu} > Submenu: {SID} {tên màn}
2. {trạng thái các ô trước khi thao tác}
3. {thao tác}, gõ 「{giá trị}」 ({trạng thái focus})

**Actual:**

- {kết quả thấy được}, {vì sao sai}
- {ảnh chụp, khoanh đỏ chỗ sai}

**Tham khảo hệ thống cũ:**

- {hệ cũ làm gì, ở thời điểm nào}. {nhánh còn lại của hệ cũ}

**Expected:**

- {trong lúc thao tác: cái gì không được đổi}
- {sau thao tác: cái gì phải xảy ra}
```

Luật viết từng mục:

- **Pre-condition:** URL, account và dữ liệu cần có trước. Không ghi bước thao tác ở đây.
- **Step:**
    - Bước 1 luôn là mở màn qua menu: `Select menu {GROUP} {tên} > Submenu: {SID} {tên}`.
    - Ghi trạng thái ban đầu của mọi ô liên quan: để trống, có giá trị.
    - Ghi giá trị nhập trong 「」.
    - Ghi trạng thái focus khi lỗi liên quan sự kiện: `(chưa rời khỏi ô)`, `> Out focus`, `Select date`, `Paste`.
- **Actual:**
    - Ghi cái thấy được, không ghi nguyên nhân trong code.
    - Thêm vế "dù …" để nói vì sao kết quả sai.
    - Ảnh chụp có khung đỏ quanh ô sai.
- **Tham khảo hệ thống cũ:**
    - Ghi thời điểm hệ cũ xử lý: khi rời ô, khi bấm nút.
    - Ghi đủ các nhánh: ô trống thì copy, ô đã có giá trị thì giữ nguyên.
- **Expected:**
    - Tách hai thời điểm: trong lúc thao tác, sau khi thao tác xong.
    - Expected phải khớp mục `Tham khảo hệ thống cũ`, hoặc khớp CR đã ghi ở đó.

Văn phong: tiếng Việt, một ý một câu, câu ngắn. Nhãn màn hình, tên màn, tên menu giữ nguyên ngôn ngữ trên màn.

## 5. Trường dev điền khi Resolved

| Trường | Ghi gì | Ví dụ từ ticket mẫu |
|---|---|---|
| Cause category | `Design Issue (Lỗi thiết kế)` hoặc `Implementation Issue (Lỗi triển khai/coding)` | Design Issue (Lỗi thiết kế) |
| Cause Analytics | Hệ mới đang làm gì khác hệ cũ. Một câu | đang sử dụng onChange thay vì onBlur như hệ cũ |
| Corrective Action | Đã sửa thế nào. Một câu | sử dụng onBlur như hệ cũ |

- Cause Analytics phải có bằng chứng `file:dòng` trong code trước khi ghi. Không ghi theo phỏng đoán.

## 6. Verify

Tester ghi khi verify, kèm ảnh cho mỗi case.

```text
Verify
Case {n}: {ô A}, {ô B}, {ô C}: null | not null
Tại {ô}, {thao tác}: {giá trị}
```

- Mỗi case nêu trạng thái ban đầu của các ô, rồi một thao tác.
- Phủ mọi cách nhập ra cùng sự kiện: gõ rồi Out focus · Select date · Paste · Input date.
- Phủ nhánh hệ cũ: ô đích trống, ô đích đã có giá trị.
- Case con dùng `{n}.{m}` khi nối tiếp trạng thái của case trước (ví dụ `5.1`, `5.2`).

## 7. Đầu ra

- Trả text Subject và Description trong câu trả lời, sẵn để dán vào Redmine.
- Ghi file chỉ khi được yêu cầu, ở nơi rule dự án quy định. Không có quy định thì hỏi.
- Báo nguồn hệ cũ đã đọc ở §2 (`file:dòng`). Không đọc được: ghi "chưa kiểm hệ cũ" và nêu file thiếu.
- Không tự tạo ticket trên Redmine. Đó là gọi hệ ngoài: hỏi trước.
- Không ghi URL nội bộ, mật khẩu thật vào file commit. Dùng placeholder.
