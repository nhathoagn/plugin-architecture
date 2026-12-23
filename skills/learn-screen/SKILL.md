---
name: learn-screen
description: Dạy người mới hiểu một màn hoặc module của dự án bất kỳ rồi tập handoff lại — đếm mọi flow từ code theo hồ sơ dự án, viết tài liệu có kiểm tra độ phủ, bàn giao mẫu, giải thích cặn kẽ kèm câu hỏi có sẵn đáp án, hỏi đáp theo tình huống, viết kịch bản nói 2 phút. Dùng khi gọi /learn-screen {mã}, hoặc khi được yêu cầu "hướng dẫn tôi tìm hiểu màn/module", "giải thích màn này cho người mới", "tập handoff". Không dùng để lên plan viết lại, so sánh hai hệ thống, hay ghi HANDOFF.md của phiên làm việc.
argument-hint: "{mã màn hoặc module} [hồ sơ] [handoff|explain|quiz|script] [chủ đề]"
---

# Learn screen: hiểu một màn hoặc module và bàn giao lại được

Đầu vào: `$ARGUMENTS`

- `{mã}`: mã màn hoặc tên module, ví dụ `DA2010`, `orders`. Thiếu thì hỏi rồi dừng.
- Hồ sơ: tên file trong `~/Documents/learn-screen/profiles/`, không có đuôi. Không ghi thì script tự chọn theo dự án. `old`, `new` là hồ sơ có đuôi `-old`, `-new` khớp dự án.
- Phần cần làm. Không ghi thì làm bước 0–6, rồi mời sang `quiz`.
  - `handoff`: bước 0–5. `explain`: bước 0–4 và 6. `quiz`: bước 7. `script`: bước 8.
  - Tài liệu đã có: chạy cổng ở bước 4 trước. ĐẠT thì đọc lại tài liệu, bỏ qua bước 1–4. `NGUỒN ĐÃ ĐỔI` thì chỉ đọc lại phần code đã đổi (`git log -p` trên các file nguồn) và sửa các flow liên quan.
  - `quiz`, `script` mà chưa có tài liệu: làm bước 0–4 trước.
- Chủ đề, chỉ dùng với `explain`, ví dụ `explain tìm kiếm`: chỉ giải thích phần đó, không giới hạn độ sâu.

Người học thường không có tài liệu nào khác để đối chiếu, nên sẽ tin toàn bộ những gì viết ra. Vì vậy độ phủ phải được **đo**, không được tự nhận.

Dòng đầu của câu trả lời nói rõ đang mô tả hệ thống nào. Dự án có hai hệ (cũ và mới) thì không trộn. Hệ kia chỉ được nhắc khi giúp trả lời "đây là bug hay cố ý?".

## Luật

- Không sửa code, không ghi DB, không tạo file trong repo. File được ghi: tài liệu ở `~/Documents/learn-screen/{hồ sơ}/{mã}.md`, và hồ sơ dự án ở bước 0. Báo đường dẫn đầy đủ.
- Viết bằng ngôn ngữ của người dùng. Thuật ngữ, chữ trên màn hình ở ngôn ngữ khác: dịch ra, bản gốc để trong ngoặc ở lần đầu.
- Mỗi kết luận kèm `file:dòng` đã đọc. Chưa đọc hoặc chưa chạy thì ghi "chưa xác minh". Không suy từ tên hàm.
- Tài liệu khác code thì tin code, và báo chỗ khác.
- Luật của dự án vẫn áp dụng (CLAUDE.md, AGENTS.md…). Dữ liệu thật giúp kiểm chứng thì chỉ dùng câu lệnh đọc, trên DB mà luật dự án cho phép.

## 0. Hồ sơ dự án

Script không biết gì về dự án. Mọi thứ riêng (file nằm đâu, thế nào là một lối vào) nằm trong hồ sơ `~/Documents/learn-screen/profiles/*.toml`, ngoài skill để cập nhật plugin không xóa mất.

- Script chọn được hồ sơ: sang bước 1.
- Báo "Chưa có hồ sơ": đọc `references/profile.md`, tạo hồ sơ, qua hết phần hiệu chỉnh trong đó rồi mới sang bước 1. Báo cho người dùng là đã tạo hồ sơ mới.
- Báo nhiều hồ sơ khớp: hỏi người dùng muốn hệ nào.

## 1. Đếm flow trước khi viết

**Một flow = một lối vào.** Số flow do code quyết định, không do người viết chọn:

| Mã flow | Mỗi cái sau đây là một flow |
|---|---|
| Mã sự kiện, `API:…`, lệnh, message | Một yêu cầu mà hệ thống nhận: sự kiện màn hình, route, job, lệnh CLI, message queue |
| `UI:…` | Một thao tác chỉ chạy ở trình duyệt, một popup, phần chạy lúc tải trang |
| `IN:…` | Một nơi khác mở hoặc gọi module này |
| `OUT:…` | Một màn, batch, hệ thống mà module này chuyển tới |
| `SYS:…` | Kiểm tra dữ liệu nhập, quyền, lỗi hệ thống |
| `RUN` | Cả module, khi nó không có lối vào nào tách riêng được |

Hai nút gửi hai yêu cầu khác nhau là hai flow, dù code gần giống nhau. Các trường hợp thành công, lỗi, 0 dòng, hai người dùng là **nhánh** bên trong một flow, không phải flow riêng.

`{thư mục skill}` là thư mục chứa file này. Cần Python 3.11 trở lên.

```bash
python {thư mục skill}/scripts/flow_scan.py <repo> {mã} [--profile <hồ sơ>]
```

Đọc trọn output:

- `Riêng của dự án`: cách đọc file, lệnh phụ, tài liệu nào không được tin. Làm theo.
- `Dấu nguồn`: chép vào đầu tài liệu. Code đổi thì dấu đổi, và cổng báo tài liệu đã cũ.
- `FLOW BẮT BUỘC: N`: danh sách phải viết đủ. Các mục sau là điểm code phải gắn vào flow.
- "chưa thấy nơi kích hoạt" và "Cần đọc thêm" là việc phải làm: tìm nơi gửi, đọc file dùng chung.
- Đọc code thấy lối vào mà script không liệt kê: thêm flow `[+tên]`. Lối vào đó thuộc một kiểu lặp lại ở màn khác thì sửa cả hồ sơ. **Không** được bớt flow trong danh sách. Flow không bao giờ chạy tới thì vẫn viết, và chứng minh vì sao.
- `OUT:…` là nơi hoàn thành nốt công việc (xuất file, batch): quét nó luôn, có tài liệu và cổng riêng.

**In danh sách flow có đánh số cho người dùng trước khi đọc tiếp**, dạng `F1 [mã flow] Mở màn`, kèm tổng số N. Từ đây N là cố định.

## 2. Đọc trọn nguồn

Đọc từ dòng đầu đến dòng cuối mọi file ở mục "Nguồn", mọi truy vấn và mẫu in đi kèm. Không thay bằng `grep` hay `head`. Màn lớn thì đọc theo từng hàm, xong hàm nào ghi flow hàm đó.

- Khai báo ô nhập: tham số nào nghĩa là bắt buộc, chỉ đọc, độ dài? Không đọc được lớp khai báo thì ghi "chưa xác minh" và kiểm ở bước chạy thật.
- Hàm dùng chung mà module gọi: đọc hàm được gọi, nhất là trường hợp trả rỗng hoặc `null`.
- Câu thông báo, giới hạn số dòng, hằng số: đọc ở file cấu hình, không đoán từ mã.
- Truy vấn: đối chiếu thứ tự. Giá trị nào được tính **trước** khi một điều kiện khác lọc bớt dòng?
- Tìm ngược các cột mà màn ghi trong cả repo để biết nơi nào dùng kết quả. Mở chỗ đó đọc điều kiện, không kết luận từ việc có tên cột.

## 3. Viết flow vào tài liệu

Viết đủ N flow ở bước 1. Mỗi mã một tiêu đề riêng, không gộp nhiều mã vào một flow. Flow ngắn thì viết ngắn, nhưng vẫn đủ 9 mục. Mục không áp dụng thì ghi "không có" kèm lý do. Các bước, Nhánh, Bẫy phải có vị trí code.

Mỗi flow viết theo mẫu:

```markdown
### F3 [mã flow] Tiếp nhận đơn
**Kích hoạt:** ai, bấm gì, điều kiện để bấm được
**Đầu vào:** giá trị nào được gửi, lấy từ form hay từ ô ẩn
**Các bước:** đánh số theo đúng thứ tự code chạy, mỗi bước có file:dòng
**Nhánh:**
| Điều kiện | Kết quả | Thông báo | Dữ liệu đã ghi trước đó | Code |
**Ghi dữ liệu:** bảng, cột, giá trị, điều kiện WHERE; transaction bắt đầu, kết thúc, hủy ở đâu
**Sau khi xong:** người dùng thấy gì, phần nào của màn biến mất, khi thành công và khi lỗi
**Ảnh hưởng:** màn nào đọc dữ liệu này
**Bẫy:** kết quả của danh sách câu hỏi dưới đây, xếp theo hậu quả
**Kiểm chứng:** `đã chạy` / `chạy một phần` / `chỉ đọc code`, rồi ghi cụ thể đã chạy ca nào, chưa chạy ca nào
```

Bảng nhánh phải có mọi `if`, `else`, `return`, `catch` làm đổi kết quả, kể cả nhánh **không** có thông báo.

Nhánh cần xét theo loại flow:

- **Tìm kiếm:** từng điều kiện, tổ hợp điều kiện, 0 dòng, quá giới hạn, sắp xếp.
- **Ghi dữ liệu:** thành công, từng lỗi, nhiều dòng có một dòng lỗi, hai người cùng làm.
- **Tính toán:** ngày, số lượng, tiền, làm tròn, giá trị biên.
- **Mở màn, popup, chuyển màn:** từng bộ tham số gửi đi, giá trị nhận về, thiếu tham số.

Với từng flow, trả lời các câu sau bằng code. Câu nào không áp dụng thì bỏ:

- Vòng lặp tìm kiếm **không tìm thấy** thì sao?
- Hai người cùng thao tác: còn trong kết quả tìm lại, mất nhưng còn dòng khác, kết quả rỗng?
- Kiểm tra dựa trên dữ liệu lúc mở màn hay đọc lại DB? So ngày cập nhật chính xác đến đâu? Nút nào không kiểm tra?
- Chọn nhiều dòng, một dòng lỗi: hủy hết hay hủy một phần?
- Cả nhóm dùng giá trị của dòng đầu, hay từng dòng dùng giá trị của nó?
- Điều kiện tìm áp dụng cho cả nhóm hay từng dòng? Nhóm chỉ hiện một phần thì nút ghi xử lý phần nào?
- Lệnh ghi khớp 0 dòng thì có ai biết không?
- Số trong thông báo đếm đơn vị gì?
- Số đếm, tổng, thứ tự được tính trước hay sau khi lọc? Kết quả bị cắt giữa một nhóm thì sao?
- Giá trị rỗng, `null`, thiếu master, thiếu ngày trong lịch: lỗi nghiệp vụ hay trang lỗi hệ thống?
- Bấm hai lần, tải lại trang, bấm Back sau khi ghi thì sao?

Cuối tài liệu là bảng phủ, mỗi điểm ở bước 1 một dòng, chép đúng cột đầu của output:

```markdown
## Bảng phủ
| Điểm | Flow |
|---|---|
| `J:902` | F3 |
| `service()` | F1, F2, F3 |
| `old_query.sql` | không phải flow: không nơi nào nạp file này, đã tìm trong cả repo |
```

Chỉ gắn điểm vào flow khi phần viết của flow đó **đã giải thích** điểm này. Với thao tác, thông báo, lệnh ghi DB, gọi ngầm, chuyển màn: phần viết phải nhắc đúng vị trí, ví dụ `J:902`. Dải `J:900-905` không được tính. File ngoài danh sách nguồn thì trích bằng đường dẫn đầy đủ từ gốc repo, để cổng kiểm được.

## 4. Cổng độ phủ

```bash
python {thư mục skill}/scripts/flow_scan.py <repo> {mã} [--profile <hồ sơ>] --check <tài liệu>
```

1. Phải exit 0, và `Flow bắt buộc: N/N`. Script còn kiểm: trích dẫn trỏ tới dòng có thật, Các bước/Nhánh/Bẫy có bằng chứng, mọi flow có trong phần `## Giải thích`, nguồn chưa đổi. Báo lỗi nào thì quay lại đọc code và viết bổ sung. Không sửa bảng phủ hay dấu nguồn cho qua.
2. Cổng chỉ thấy điểm có dấu hiệu trong code. Nó không thấy nhánh `if` không có thông báo, điều kiện nằm trong SQL, luật của framework. Vì vậy, đọc lại từng hàm và từng truy vấn **một lượt nữa**, chỉ để tìm nhánh chưa có trong bảng nhánh.
3. Chọn 5 kết luận dễ sai nhất, thường ở mục Bẫy, và mở lại code để thử bác bỏ. Sai thì sửa tài liệu.
4. **Chạy thật, so với tài liệu.** Đọc code không thấy được luật nằm trong khung hay thư viện, ví dụ ô nào bắt buộc. Trước khi chạy: xác nhận ứng dụng nối DB local, xem có phiên khác đang chạy không, dùng bộ chạy có sẵn của dự án.
   - Mặc định chỉ chạy thao tác **đọc** và thao tác bị chặn trước khi gửi. Thao tác ghi thì hỏi người dùng.
   - Chạy tối thiểu: mỗi điều kiện tìm để trống hết, từng ô nhập sai, 0 dòng, và mỗi bẫy có dữ liệu thật khớp. Tìm dữ liệu khớp bằng câu lệnh đọc.
   - Khác tài liệu thì sửa tài liệu. Cập nhật mục `Kiểm chứng` của từng flow. Chỉ ghi `đã chạy` khi mọi nhánh trong bảng nhánh đã chạy.
   - Không chạy được thì nói rõ lý do, tài liệu ghi "chưa chạy" ở đầu.

Chưa qua cổng thì không bàn giao như thể đã đủ. Hết phiên giữa chừng: ghi "đã viết x/N flow" và liệt kê flow còn lại. Dán dòng tổng kết của script, không tự viết lại.

Câu trả lời luôn có dòng: `Flow: <đã viết>/<N> (tự thêm <k>) · điểm code: <n>, loại ra <x> · ĐẠT/CHƯA ĐẠT · đã chạy <a>, một phần <b>, chỉ đọc code <c> · nhánh bổ sung ở lượt đọc lại: <số> · chưa xác minh: <danh sách>`.

## 5. Bàn giao mẫu

Lấy từ tài liệu, viết như đồng nghiệp nói với đồng nghiệp:

1. **Tóm tắt:** ai dùng, để làm gì, mở từ đâu. 2–3 câu.
2. **Dữ liệu:** mỗi bảng, một dòng là gì, màn ghi gì. Các loại bản ghi làm xử lý rẽ nhánh.
3. **Danh sách flow:** đủ mọi `F<số>`, mỗi flow một dòng: thao tác → hàm → SQL → bảng bị ghi. Không lược bớt.
4. **Luồng chính:** một ví dụ có tên cụ thể (đơn X có mã X1, X2, X3), kèm sơ đồ chữ theo đúng thứ tự kiểm tra. Có tính ngày hoặc số thì cho ví dụ bằng giá trị thật.
5. **Các luồng còn lại:** nói chỗ khác so với luồng chính.
6. **Bẫy:** tối đa 5, xếp theo hậu quả: sai dữ liệu → chặn người dùng → khó hiểu. Còn nữa thì trỏ tới tài liệu.
7. **Chưa xác minh:** ghi rõ đã chạy thật hay chỉ đọc code.

## 6. Giải thích cặn kẽ, có sẵn câu hỏi và đáp án

Bàn giao cho biết màn làm **gì**. Phần này giải thích **vì sao** và **nếu… thì sao**, để người học hiểu trước khi bị hỏi. Không lặp lại nội dung bước 5.

Chia theo chủ đề: cơ chế chung của màn → tìm kiếm → luồng ghi chính → cách tính → các nút phụ → nhiều người cùng thao tác → ảnh hưởng tới màn khác. Mỗi chủ đề ghi nó gồm flow nào. **Mọi flow phải thuộc ít nhất một chủ đề.** Cuối phần này ghi bảng chủ đề → flow để đếm đủ N.

Mỗi chủ đề gồm:

1. **Giải thích từng bước**, bằng lời thường, theo đúng thứ tự code chạy. Mỗi thuật ngữ được giải nghĩa ở lần đầu.
2. **Một ví dụ chạy hết từ đầu đến cuối**, có dữ liệu trước và sau. Nhiều trường hợp thì dùng bảng so sánh.
3. **2–4 câu hỏi kèm đáp án**, theo mẫu:

   > **Hỏi:** một tình huống cụ thể, đúng kiểu người mới hay thắc mắc.
   > **Đáp:** kết luận ở câu đầu, rồi lý do theo từng bước.
   > **Dễ nhầm:** điều người mới hay đoán, và vì sao sai. Bỏ dòng này nếu không có.
   > **Code:** `file:dòng`

Mỗi chủ đề có ít nhất một câu "nếu… thì sao?". Ưu tiên câu lấy từ mục Bẫy. Không hỏi câu chỉ cần nhớ tên bảng hay mã lỗi.

Ghi cả phần này vào tài liệu, dưới tiêu đề `## Giải thích cặn kẽ`. Màn có trên 8 flow: câu trả lời chỉ gồm bàn giao và chủ đề đầu tiên, kèm danh sách chủ đề còn lại để người học chọn. Tài liệu vẫn phải đủ.

Kết bằng lời mời sang phần hỏi đáp.

## 7. Hỏi đáp

Đóng vai người nhận bàn giao. Mỗi lượt đưa **một** tình huống cụ thể với 2–3 câu hỏi ngắn, rồi dừng chờ trả lời. Không dùng lại nguyên câu đã có đáp án ở bước 6: đổi điều kiện để người học phải tự suy ra. Đi từ dễ đến khó: thành công → một dòng lỗi → hai người dùng → tìm kiếm và cách tính.

Khi chấm:

- Nói thẳng đúng, sai, hay đúng kết luận nhưng sai lý do. Không khen câu sai.
- Câu sai: chỉ ra chỗ suy luận lệch, dẫn code, chốt một câu dễ nhớ.
- "Không biết": giải thích trọn, dùng bảng so các trường hợp, rồi hỏi một câu dễ hơn.
- Dán lại tài liệu: nói rõ là chưa đánh giá được, rồi đưa tình huống buộc phải tự suy ra.
- Tự kiểm tra đáp án bằng code trước khi ra câu hỏi.

Sau khoảng 4 lượt, hoặc khi người học muốn dừng, đưa bảng theo flow: đã nắm, cần xem lại, chưa hỏi.

## 8. Kịch bản nói 2 phút

Văn nói, khoảng 300 từ, không có mã lỗi hay số dòng: màn để làm gì → các loại bản ghi → server làm gì khi bấm nút chính → nút phụ → hai cái bẫy → phần chưa chạy thử.

Kèm bảng 3–5 câu hỏi dễ gặp, có câu trả lời và `file:dòng`. Hành vi lạ: ghi rõ là cố ý (kèm bằng chứng) hay chưa biết.
