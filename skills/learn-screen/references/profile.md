# Viết hồ sơ cho một dự án

Hồ sơ là `~/Documents/learn-screen/profiles/{tên}.toml`, nói cho `flow_scan.py` biết file nằm đâu và dòng code nào là lối vào. Dự án có hai hệ thống thì viết hai hồ sơ. Hồ sơ mô tả cấu trúc code nội bộ, nên không đưa vào repo công khai.

Mẫu nhỏ nhất: `examples/rest-python.toml` trong thư mục skill. Đã có hồ sơ của dự án khác cùng stack thì lấy nó làm mẫu.

## Cách làm

1. Chọn một màn hoặc module **nhỏ**. Đọc trọn code của nó, tự viết ra giấy: mọi lối vào, mọi lệnh ghi dữ liệu, mọi thông báo.
2. Viết hồ sơ. Regex để trong `'...'` hoặc `'''...'''` để khỏi phải nhân đôi dấu `\`.
3. Hiệu chỉnh, đủ cả bốn việc:
   - Chạy script trên module ở việc 1. **Danh sách phải khớp với danh sách viết tay.** Đây là bước duy nhất phát hiện được luật còn thiếu.
   - `flow_scan.py <repo> --calibrate <mã 1> <mã 2> <mã 3>`, chọn module khác kiểu nhau: tìm kiếm, nhập liệu, batch. Phải exit 0. Luật không khớp dòng nào là regex sai hoặc thừa.
   - Đếm độc lập bằng `grep` ít nhất hai loại (thông báo, lệnh ghi) và so số.
   - Hai hàm trùng tên ở hai file phải ra hai điểm. Nếu không, thêm `@{at}` vào `key`.

Calibrate chỉ thấy luật **thừa**, không thấy luật **thiếu**. Ví dụ đã gặp: một hồ sơ Laravel chỉ tìm `->update(`, trong khi code ghi bằng `->execute('x.sql')`. Calibrate vẫn đạt, chỉ đối chiếu tay mới lộ ra.

## Các khóa

| Khóa | Ý nghĩa |
|---|---|
| `name`, `title` | Tên trùng tên file. Mô tả ngắn |
| `default` | `true` cho hồ sơ được chọn khi nhiều hồ sơ cùng khớp một dự án |
| `detect` | Các đường dẫn phải có trong repo thì hồ sơ mới khớp |
| `guide` | Ghi chú cho người đọc: mã hoá, lệnh phụ, tài liệu không được tin |
| `encoding` | Mặc định `utf-8`. Ghi riêng cho từng `[[source]]` được |
| `[unit]` | `pattern`: dạng của mã. `upper`: viết hoa mã. `vars`: tách phần từ mã, ví dụ `group = '(.{4})'` |
| `[[source]]` | `name`, `glob`. `main` + `tag`: file chính và ký hiệu ngắn. `trace = true`: lần theo hàm. `line_comment`: mặc định `//` |
| `[[flow]]` | Dòng khớp `find` là lối vào mang mã `code` |
| `[[events]]` | Mã sự kiện, nhóm 1. Dùng khi nơi gửi và nơi xử lý nối nhau bằng một mã |
| `sends`, `functions`, `[[trigger]]`, `[[inline]]` | Lần từ thao tác qua các hàm tới sự kiện nó gửi. Không gửi sự kiện nào thì thành `UI:…` |
| `[[point]]` | Điểm phải giải thích: `kind`, `find`, `key`. `cite = true`: phần viết phải nhắc đúng vị trí. `loads = true`: nhóm bắt được là tên file được nạp |
| `assets` | File phải có nơi nạp. Không thấy nơi nạp thì thành một điểm |
| `[[note]]` | Dòng đưa vào "Cần đọc thêm" |
| `[callers]` | Tìm nơi khác gọi tới. `owner`: regex lấy mã của file gọi từ đường dẫn |

`{unit}`, `{unit_lower}` và các tên trong `vars` dùng được ở mọi đường dẫn và regex. Trong `code`, `key`, `name`, `text`: `{1}` là nhóm bắt được, `{3|1}` là nhóm 3 hoặc nhóm 1, `{at}` là vị trí. `in` giới hạn luật vào một số `[[source]]`.

## Nên có gì

| Loại dự án | Lối vào cần bắt |
|---|---|
| Server vẽ trang | Mã sự kiện, action của form, link có tham số |
| REST, GraphQL, RPC | Mỗi route, query, mutation, method |
| React, Vue, Angular | Callback ở component gốc của màn, xử lý lúc tải trang |
| Batch, CLI, queue | Lệnh, lịch chạy, tên message |

Với mọi loại: thông báo và lỗi theo **từng nơi phát ra**, lệnh ghi dữ liệu, transaction, truy vấn, kiểm tra nhập, quyền, nơi gọi ra ngoài.
