---
name: feature-spec
description: "Tự động tổng hợp hoặc tạo tài liệu Feature Spec `[FEAT]` 8 mục bằng tiếng Việt từ code và ngữ cảnh thật sau khi hoàn thành và verify một feature/màn/luồng mới (`new-ui`, `legacy-screen-flow`). Cũng dùng khi được yêu cầu trực tiếp như \"viết spec feature\", \"gen feature spec\", \"tổng hợp tài liệu feature\", \"tạo file [FEAT]\", \"write feature spec\", or \"generate feature doc\"."
---

# feature-spec — tài liệu Feature Spec `[FEAT]` sau khi hoàn thành

Tài liệu này giúp cả dev lẫn người ngoài team (PM, BA, QA) đọc xong hiểu ngay feature làm gì, luồng chạy thực tế ra sao, chạm tới file/API/bảng nào, và còn câu hỏi mở nào không — dựa hoàn toàn trên code và kết quả kiểm chứng thật sau khi làm xong.

## 0. Trước khi viết

1. Đọc rule của dự án (`AGENTS.md` / `CLAUDE.md` ở gốc repo và `.fe-kit/config.{yaml,yml,json}`). **Rule dự án thắng skill này** nếu dự án có template riêng, thư mục lưu riêng, hoặc quy định bỏ qua bước này.
2. Nếu `.fe-kit/config.{yaml,yml,json}` đặt `feature_spec: "off"`, bỏ qua bước tự động sinh file trừ khi người dùng yêu cầu trực tiếp trong chat.
3. **Phạm vi tự động kích hoạt:** Chỉ tự động chạy ngay sau khi hoàn thành code và verify chẩn đoán cho một **feature mới, màn hình mới, hoặc năng lực mới cho người dùng** (ví dụ cuối `new-ui` hoặc `legacy-screen-flow`). File spec được viết **trước** verification cuối cùng chặn commit; khi có `evidence-guard`, phải verify lại sau khi hoàn tất spec. **Không** tự động chạy cho bug fix, sửa wording/style không đổi hành vi, hay refactor/cleanup thuần túy trừ khi người dùng yêu cầu rõ.
## 1. Nơi lưu file

1. Nếu người dùng chỉ định đường dẫn hoặc rule dự án quy định nơi lưu riêng → ghi đúng nơi đó.
2. Ngược lại, kiểm tra `spec_dirs` trong `.fe-kit/config.{yaml,yml,json}` (hoặc chạy `python3 ../../scripts/project_config.py --root <repo> --mode author`). Lấy phần tử đầu tiên `<spec_dir_0>` (mặc định là `docs` khi chưa cấu hình):
   - Nếu `<spec_dir_0>` là `features` hoặc kết thúc bằng `/features` → ghi tại `<spec_dir_0>/<slug>.md`.
   - Ngược lại → ghi tại `<spec_dir_0>/features/<slug>.md` (mặc định là `docs/features/<slug>.md`).
3. Quy tắc đặt `<slug>`:
   - Dùng `kebab-case` ASCII không dấu (ví dụ `order-delivery-schedule.md`).
   - Nếu feature gắn với mã màn `{SID}` (ví dụ `CA3020`), đặt tiền tố `<sid>-<slug>.md` (ví dụ `ca3020-order-delivery.md`).
   - Nếu file spec của feature này đã tồn tại sẵn, **cập nhật trực tiếp** vào file đó thay vì tạo thêm file trùng.

## 2. Khung mẫu bắt buộc

Đọc `templates/feature-spec.md` trong thư mục skill này. Giữ nguyên tiêu đề `# [FEAT] <Tên Feature>` và đủ 8 mục đánh số (`TL;DR`, `1` đến `8`) đúng thứ tự và tên gọi. Không lược bỏ hoặc gộp mục.

## 3. Luật điền từng mục từ code & ngữ cảnh thật

Mọi chi tiết kỹ thuật (tên component, hook, endpoint, bảng DB, điều kiện rẽ nhánh, trạng thái UI) phải đối chiếu từ code vừa viết và output kiểm chứng thật — không bịa hoặc suy đoán.

- **TL;DR:** Tối đa 2 dòng ngôn ngữ tự nhiên để người ngoài team kỹ thuật cũng hiểu feature giải quyết việc gì và giá trị chính là gì.
- **1. Bối cảnh & Mục tiêu:** Lấy từ yêu cầu người dùng, ticket, hoặc CR. Tuyệt đối **không tự bịa** số KPI kinh doanh (ví dụ "% tăng conversion"); nếu người dùng chưa chốt KPI, ghi rõ tiêu chí nghiệm thu hành vi kiểm chứng được và đưa câu hỏi chốt metric vào mục **8. Câu hỏi mở**.
- **2. Phạm vi:**
  - `In Scope (Làm)`: Liệt kê những gì đã thực sự implement và bàn giao.
  - `Out of Scope (Không làm)`: Liệt kê phần đã hoãn/không làm, kèm các mục từ `Departures / Notes` (nếu có).
- **3. User Story & Flow:** Nêu đúng vai trò người dùng thật (`Ai / Muốn / Để`) và đánh số các bước `Flow chính` theo đúng thứ tự thực thi trong runtime.
- **4. Specs Chi Tiết:**
  - `UI/UX`: Tên màn/route/dialog và toàn bộ trạng thái đã xử lý (`loading`, `empty`, `error`, cùng trạng thái `shown`/`hidden`/`collapsed`/`disabled` của các vùng giao diện).
  - `Logic`: Quy tắc validation, công thức tính, rẽ nhánh nghiệp vụ, và hành vi feature flag (nếu dùng `Feature Isolation`).
  - `Data`: Concrete `Input -> Output` (params/payload/form values -> UI state/API response/tác động DB).
  - `Phân quyền`: Quyền truy cập ở route, nút bấm, hoặc API (nêu rõ kế thừa auth chung hay không có giới hạn riêng nếu không thêm check mới).
- **5. Cách Triển Khai:**
  - `Kiến trúc`: Mô tả luồng chạy bằng lời kèm symbol/endpoint/bảng thật (`FE component/hook -> API -> BE service/table`), ghi rõ `Runtime owner` và `Decision` (`reuse` / `extend` / `feature-local` / `shared`).
  - `Component ảnh hưởng`: Đường dẫn tương đối từ gốc repo của các file mới tạo hoặc đã sửa, nhóm theo vai trò.
  - `Phụ thuộc / Cần hỏi ai`: Biến môi trường, feature flag, migration, API bên ngoài, hoặc đầu mối team liên quan.
- **6. Trường hợp đặc biệt & Rủi ro:** Các edge case đã xử lý (`empty`/`null`, stale lookup, race/double-submit, boundary input) và hành vi fallback khi lỗi (`Nếu fail thì sao`).
- **7. Checklist Done:** Chỉ đánh dấu `[x]` cho mục thực sự đã kiểm chứng bằng test hoặc chạy thử; mục chưa chạy/chưa kiểm chứng phải giữ nguyên `[ ]`, không tick giả.
- **8. Câu hỏi mở:** Liệt kê các điểm chưa chốt với PM/BE/QA dạng `- [ ] ...`, hoặc ghi `- [x] Không còn câu hỏi mở` nếu mọi điểm đã rõ.
