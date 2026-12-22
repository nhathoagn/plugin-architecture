---
name: legacy-code-guard
description: Chặn trước các lỗi lệch hệ cũ hay gặp khi viết code mới cho một màn viết lại (BE, SQL, FE) — lập bảng hành vi từng event trước khi code, tra bảng bẫy theo đúng loại code đang viết, rồi tự soát bằng grep và một bộ case ngắn trước khi giao. Dùng khi bắt đầu code màn mới, thêm event/nút/ô nhập cho màn cũ, hoặc được yêu cầu "code màn {SID}", "code mới theo hệ cũ", "tránh lỗi parity", "guard trước khi code". Không dùng để soát parity cả màn đã xong (dùng `legacy-parity-check`) và không dùng cho thay đổi chỉ về style hay chữ.
---

# legacy-code-guard — tránh lỗi lệch hệ cũ ngay khi code

Đầu vào: mã màn `{SID}` và phần sắp code. Làm cùng quy trình của dự án, không thay quy trình đó. Rule dự án và CR đã duyệt thắng skill này.

Phần lớn lỗi parity không nằm ở happy path. Chúng nằm ở **thứ tự xử lý, trạng thái màn sau lỗi, dữ liệu rỗng hoặc theo nhóm, và khác biệt giữa hai công nghệ**.

**Làm vừa đủ theo cỡ việc:**

| Việc | §1 Bảng hành vi | §2 Bẫy | §3 Tự soát |
|---|---|---|---|
| Một ô nhập hoặc một cột | Chỉ cột Validate, Message, Cột ghi | Phần của file đang sửa | Grep + case chạm tới ô đó |
| Một event hoặc nút | Một dòng, đủ cột | Phần của file đang sửa | Grep + 8 case |
| Cả màn | Mỗi event một dòng | Cả ba phần | Grep + 8 case cho mỗi event **ghi**; event đọc chỉ case 1, 2, 4, 6 |

## 1. Trước khi code: bảng hành vi

Đọc HTML, JS, Java và SQL hệ cũ của event sắp code. Mỗi ô kèm `path:line`. Ghi vào tài liệu thiết kế của màn (vd `works/design/{SID}.md`). Spec đã có ô nào thì dẫn lại, không chép.

| Cột | Phải trả lời |
|---|---|
| Thứ tự | Chuỗi bước thật: chuẩn hoá, đảo ngày, confirm, validate, khoá form, check nghiệp vụ, ghi, vẽ lại. Hệ cũ có thể hỏi confirm **trước** khi validate |
| Validate | Event này kiểm ô nào, **và không kiểm ô nào**. Lệnh ghi có parse lại điều kiện tìm không |
| Message | Hiện ở đâu (`alert` / `confirm` / trong màn), header nào hay không header, tên ô đúng chữ, mấy dòng, ô nào đỏ |
| Màn sau đó | Với từng kết quả — thành công, lỗi nhập, lỗi nghiệp vụ, 0 dòng, Cancel: bảng, panel, nút hiện hay ẩn; ô và combo giữ, xoá hay về mặc định |
| Nguồn giá trị | Lấy từ màn lúc tìm, hay đọc lại DB. Khoá đồng thời so với giá trị nào |
| Nhóm / nhiều dòng | Dùng giá trị dòng đầu hay từng dòng. Lặp mấy vòng, sắp theo gì. Dòng đã biến mất: bỏ qua, vẫn đếm hay báo lỗi |
| Cột ghi | Mọi cột ghi, lấy từ đâu, điều kiện bật từng khối, giá trị khi rỗng (`''` hay NULL) |

Mẫu cho một nút ghi (bỏ `path:line` cho gọn):

| Event | Thứ tự | Validate | Message | Màn sau đó | Nguồn giá trị | Nhóm | Cột ghi |
|---|---|---|---|---|---|---|---|
| Nút 実行 | check chưa chọn dòng → confirm → parse điều kiện tìm → check nhóm → ghi | Có parse lại ngày tìm. Không kiểm 種類 | Chưa chọn: `alert`. Bị người khác sửa: trong màn, **không** header | OK: ẩn bảng, combo về mục đầu. Lỗi nhập: ẩn bảng. Cancel: giữ nguyên | Ngày lấy từ checkbox (lúc tìm) | Ngày của dòng đầu áp cho cả nhóm. Vòng 1 mọi header, vòng 2 từng dòng con theo mã | `DATE_A` = hôm nay, `REMARK` = `''` khi rỗng |

**Hỏi một lần trước khi code:** gom mọi chỗ hệ cũ có vẻ là bug và mọi mâu thuẫn giữa hệ cũ, CR, rule dự án và design. Chưa có quyết định thì làm như hệ cũ, không tự sửa cho "tốt hơn". Ghi quyết định vào tài liệu thiết kế để lần soát sau không báo lại.

## 2. Trong khi code: bảng bẫy

Chỉ đọc phần đúng với file đang viết. Mỗi dòng là khác biệt đã gặp thật. **★** = đã gặp ở từ hai cụm màn trở lên, kiểm trước.

### BE — Request, Service

| Bẫy | Làm đúng |
|---|---|
| ★ Combo chỉ kiểm `string` / `max` | Kiểm giá trị có trong master, như field combo hệ cũ |
| ★ Dùng header lỗi mặc định, hoặc lỗi FE và lỗi BE ra hai header khác nhau | Lấy header đúng từng message, kể cả khi hệ cũ **xoá** header |
| ★ Thêm kiểm tra mà hệ cũ không có (quyền, trạng thái, `required`) | Chỉ kiểm cái hệ cũ kiểm ở **event đó**. Muốn chặt hơn thì cần CR |
| ★ Giới hạn số dòng khác hệ cũ: trần của danh sách, `max` của mảng chọn | Lấy trần đúng của màn. `max` của mảng không nhỏ hơn số dòng bảng hiện được |
| Truyền `false` cho khối SQL bật/tắt. Nếu template engine chỉ bỏ khối khi null hoặc `''` thì `false` vẫn **bật** khối và ghi nhầm cột | Truyền `'1'` hoặc `null` |
| `new DateTimeImmutable('')` thành **hôm nay** | Kiểm rỗng trước khi tạo ngày |
| Cộng tháng bị tràn: 31/01 + 1 tháng ra tháng 3, Java `Calendar.add` ra cuối tháng 2 | Dùng hàm không tràn (`addMonthNoOverflow`) |
| So chuỗi ngày khác định dạng (`2026/01/02` với `2026-01-02`), hoặc nhầm `>` với `>=` | So bằng kiểu ngày. Thử đúng giá trị bằng nhau |
| Request tự điền mặc định khi thiếu key: xoá trắng ô không có tác dụng, lệnh ghi lọt qua kiểm bắt buộc | Mặc định chỉ đặt lúc **mở màn**. Request của lệnh ghi không kế thừa mặc định của tìm kiếm |
| Đọc timestamp mới từ DB rồi so với chính nó, khoá đồng thời không bao giờ bắt xung đột | FE gửi timestamp lúc tìm. BE so **từng dòng con** của nhóm |
| Gộp nhóm bằng `$groups[$key] = $row`, chỉ còn dòng cuối | Giữ đủ mọi dòng của nhóm |
| Check và ghi trong một vòng, trong khi hệ cũ kiểm hết header rồi mới tới dòng con | Giữ đúng số vòng và thứ tự sắp xếp. Nó quyết định lỗi nào hiện trước |
| Framework cũ đảo thứ tự các dòng đã tick | Chạy hệ cũ với hai dòng lỗi khác nhau để biết dòng nào báo trước |
| Lấy nhầm nguồn cho cột ghi (địa chỉ nơi giao thay cho khách hàng), hoặc đổi chữ cố định được ghi vào DB | Đối chiếu từng cột INSERT / UPDATE với SQL cũ. Chữ ghi DB không đổi theo CR về nhãn |
| Middleware đổi `''` thành NULL trước khi ghi | Cột hệ cũ ghi `''` thì dùng `?? ''` |
| Số NULL hiện thành `0`, số thiếu dấu phẩy | NULL hiện ô trống. Định dạng số theo SQL cũ |
| Mã không có trong master: hiện mã thô, hoặc thừa dấu cách sau mã | Theo hệ cũ từng cột: ô trống, chỉ mã, hay mã + tên |

### SQL — SQL Server sang PostgreSQL

| Bẫy | Làm đúng |
|---|---|
| ★ Lọc `FLG_DELETE` khác hệ cũ: thêm ở chỗ cũ không lọc, quên ở chỗ cũ có lọc | Theo từng câu và từng lần tra master. Tra tên của dữ liệu cũ thường **không** lọc |
| ★ Dùng lại câu SQL gần giống, hoặc câu viết thêm cho CR, mà thiếu điều kiện của câu gốc | So đủ điều kiện WHERE với câu mà hệ cũ dùng ở đúng event đó |
| `CONVERT(INT, x)` cắt phần lẻ, `CAST(x AS INTEGER)` làm tròn | `TRUNC(x)` |
| Bọc `COALESCE` / `NULLIF` vào điều kiện JOIN, WHERE | Giữ nguyên so sánh với NULL. Hệ cũ loại dòng thì hệ mới cũng loại |
| Gộp UNION hoặc CTE làm rơi dòng có cờ NULL | So số dòng từng nhánh với dữ liệu có NULL |
| SQL Server bỏ khoảng trắng cuối khi so sánh `=` | `RTRIM` ở cả hai phía, và cả key khi tra bằng PHP |
| `[ ]` và `\` trong `LIKE` có nghĩa khác nhau ở hai DB | Escape `\`. Ô chỉ nhận chữ số thì bỏ qua |

### FE — form, bảng, trạng thái

| Bẫy | Làm đúng |
|---|---|
| ★ Sau lỗi, bảng hoặc nút cũ vẫn hiện và vẫn bấm được | Theo cột "Màn sau đó", cho cả lỗi nhập, lỗi nghiệp vụ và popup |
| Combo, ô nhập nằm trong `useState`, giữ giá trị cũ sau lỗi, 0 dòng hoặc sau lệnh. Lần sau ghi **ngược cờ** | Với mỗi `useState`, ghi rõ lúc nào về mặc định |
| Sau khi ghi thành công thì tìm lại và hiện bảng, trong khi hệ cũ ẩn (hoặc ngược lại) | Theo cột "Màn sau đó" |
| Validate trước confirm | Theo cột "Thứ tự" |
| `alert` của hệ cũ thành message trong màn | Giữ đúng kiểu hiện. Chưa chọn dòng thường là `alert` |
| Đảo ngày From / To sau validate, hoặc đảo cặp mà hệ cũ không đảo | Đúng thời điểm và đúng cặp |
| Một ô ngày sai làm đỏ cả hai ô, hai lỗi gộp một dòng, tên ô thiếu phần From / To | Mỗi lỗi một dòng, đỏ đúng ô |
| Schema response không cho NULL ở cột nullable: **một dòng NULL làm hỏng cả danh sách** | Cột nullable trong DB thì schema cũng nullable |
| Panel lệnh là `<form>` nên phím Enter bấm luôn nút ghi | Kiểm nút mặc định của hệ cũ. Không có thì Enter không làm gì |
| `maxLength` tự đặt, hoặc đếm ký tự khi hệ cũ đếm byte | Theo hệ cũ. Không có maxlength thì không thêm |
| Ô sau submit giữ chữ đã gõ | Hiện giá trị đã chuẩn hoá nếu hệ cũ hoặc rule dự án làm vậy |
| Ô chỉ có khoảng trắng qua được check rỗng | Trim trước khi kiểm |

## 3. Trước khi giao: tự soát

**Grep trên các file vừa viết.** Mỗi kết quả là chỗ cần nhìn lại, chưa chắc là lỗi. Thay `$SVC`, `$REQ`, `$SQL`, `$PAGE` bằng đường dẫn của màn, không quét cả nhóm:

```bash
grep -rnE "=> (true|false)\b|=> .*(===|!==) [^?]*,\s*$" $SVC            # cờ bool đưa vào khối SQL
grep -rnE "new DateTimeImmutable\((\(string\) )?\\$" $SVC               # ngày rỗng thành hôm nay
grep -rnE "has\(|merge\(" $REQ                                          # mặc định tự điền
grep -rnE "::INTEGER|AS INTEGER" $SQL                                   # làm tròn thay vì cắt
grep -rnE "(<=|>=|=|<|>) *COALESCE" $SQL                                # đổi nghĩa so sánh NULL
grep -rnE "setFieldErrors|useState" $PAGE                               # trạng thái sau lỗi
grep -rnE "today\(\)" $PAGE                                             # xoá trắng bị điền lại hôm nay
```

**Chạy case trên cả hai hệ**, chỉ cho event vừa code. Case không áp dụng thì bỏ, ghi một dòng lý do. Ghi dữ liệu chỉ trên DB local và theo rule dự án.

1. Thành công. Lệnh ghi thì so các **cột DB** đã ghi, không chỉ message.
2. Ô bắt buộc rỗng, và hai ô sai cùng lúc.
3. Chưa chọn dòng rồi bấm lệnh.
4. Tìm ra dữ liệu → sửa điều kiện thành sai → bấm tìm, rồi bấm lệnh ghi.
5. Đổi combo của lệnh → gây lỗi → bấm lại lệnh.
6. Dữ liệu có cột NULL và mã không có trong master; nhóm có các dòng con khác giá trị nhau.
7. Tab thứ hai đã ghi bản ghi trước.
8. Cancel ở confirm, và phím Enter trong ô nhập.

Không chạy được hệ nào thì ghi `Chưa xác minh`, không ghi là khớp. Xong các case thì dừng. Soát cả màn là việc của `legacy-parity-check`.

### Thấy khác hệ cũ: kiểm 4 điều trước khi sửa

Nhiều lần sửa phải revert vì bỏ qua bước này. Trả lời theo thứ tự, gặp "có" thì không sửa và ghi lý do:

1. Có CR hoặc quyết định đã ghi cho điểm này không?
2. Có rule chung của dự án đã duyệt cho mọi màn không?
3. Có MR hoặc nhánh khác đang sửa đúng chỗ này không?
4. Nếu chỉ dựa vào ảnh design: design đó có cũ hơn quyết định hiện tại không?

Cả bốn là "không" thì sửa ngay **trong phạm vi màn**, rồi chạy lại case đó. Nguyên nhân nằm ở code dùng chung thì báo người dùng kèm danh sách màn đang gọi, không tự sửa.

## 4. Báo khi xong

- Bảng hành vi nằm ở đâu.
- Kết quả từng case: khớp, đã sửa, CR (mã), hoặc `Chưa xác minh` kèm lý do.
- Các quyết định của người dùng về chỗ hệ cũ có vẻ là bug.
- Dữ liệu đã ghi ở từng hệ.

Khi parity check hoặc QA vẫn tìm ra lỗi mới: loại lỗi có thể lặp lại ở màn khác thì đề xuất **một dòng** cho bảng bẫy §2, hoặc thêm ★ nếu dòng đó đã có. Lỗi riêng một màn thì không thêm.
