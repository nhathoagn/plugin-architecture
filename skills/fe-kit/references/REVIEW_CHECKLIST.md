# REVIEW_CHECKLIST.md

Checklist review cho AI subagent. Language-agnostic. Mỗi mục chỉ trả lời **PASS** / **FAIL** / **N/A**.

File này nằm trong skill. Reviewer đi từng mục ở đây. Không thay file này bằng link ra repo ngoài.

Nguồn đã tổng hợp vào các mục bên dưới: Google eng-practices, Anthropic code-review + pr-review-toolkit, obra/superpowers requesting-code-review, awesome-skills/code-review-skill, VoltAgent code-reviewer, OWASP Top 10 / Code Review Guide.

---

## Hướng dẫn cho reviewer

1. Chạy trong **context mới**. Không dùng lịch sử phiên vừa viết code.
2. Chỉ đọc **`git diff`** và file cần để hiểu hunk. Không sửa code.
3. Đi từng mục trong đầu. Báo cáo người đọc không ghi mã, không ghi PASS, FAIL, hay N/A. Chỉ viết câu cho chỗ sai, kèm `file:dòng`.
4. Mỗi `FAIL` bắt buộc có **bằng chứng** `path:line` (hoặc hunk diff), mô tả sai gì, vì sao quan trọng, cách sửa gợi ý 1 dòng.
5. **Không khen.** Không tóm tắt thay đổi thay cho findings. Không nói "looks good" khi chưa check hết.
6. Severity:
   - **blocker** — bug, mất data, lỗ hổng bảo mật, phá API/contract, test đỏ / flaky mới
   - **major** — thiếu error handling, thiếu test cho logic mới, lệch kiến trúc repo, race/perf rõ
   - **minor** — naming, comment, docs nhỏ, nit không chặn merge
7. Kết luận dùng chữ trong `playbooks/review-diff.md`, không dùng `SHIP`, `SHIP_WITH_FIXES`, hay `NO_SHIP`. Có **blocker** → "Không đưa lên". Chỉ **major** → "Sửa rồi hãy đưa". Chỉ **minor** → "Đưa được".

---

## Output

Bản người đọc là `references/review-output.md`. Không đưa mã checklist vào báo cáo đó.

---

## 1. Scope & diff hygiene

- [ ] **S1** Test diff có khớp file yêu cầu mà playbook đã tìm không. Không có file thì khớp goal đã nêu. FAIL nếu thêm việc nguồn đó không yêu cầu. Không có cả hai thì N/A.
- [ ] **S2** Test diff có trộn format hoặc rename lớn với logic không. FAIL nếu trộn mà chưa tách. Không có diff thì N/A.
- [ ] **S3** Test file generated, lockfile, artifact vô tình. FAIL nếu có mà không cần. Không có diff thì N/A.
- [ ] **S4** Test debug leftover trong diff. FAIL nếu có commented-out code, `console.log`, hoặc `debugger`. Không có diff thì N/A.
- [ ] **S5** Test secret trong diff. FAIL nếu có token, private key, hoặc `.env` thật. Không có diff thì N/A.
- [ ] **S6** Test diff lớn đã được chia chưa. FAIL nếu logic mới hơn khoảng 400 dòng mà chưa chia và chưa ghi đã review từng phần. Nhỏ hơn thì PASS.
- [ ] **C1** Test hành vi có đúng file yêu cầu đó, hoặc goal đã nêu, không. FAIL nếu kết quả chạy sai nguồn đó, hoặc một yêu cầu trong nguồn đó bị thiếu hay làm dở. Không có cả hai thì N/A. Không lấy goal của fixture đem chấm như UI sản phẩm.
- [ ] **C2** Test null, rỗng, field thiếu ở biên. FAIL nếu biên đó có trong diff mà bị bỏ. Không có field đó thì N/A.
- [ ] **C3** Test biên 0, 1, max, off-by-one, overflow. FAIL nếu diff có số hoặc thời gian mà sai biên. Không có biên số thì N/A.
- [ ] **C4** Test nhánh lỗi và happy path. FAIL nếu lỗi bị nuốt hoặc ra kết quả sai im lặng. Không có đường lỗi thì N/A.
- [ ] **C5** Test await và promise. FAIL nếu fire-and-forget không xử lý. Không có async thì N/A.
- [ ] **C6** Test race, double-submit, TOCTOU. FAIL nếu có shared state mà không xử lý. Response của một mutation không được overwrite edit user gõ sau khi mutation bắt đầu — field còn edit được trong lúc write đang chạy, rồi response reset form hay state, là FAIL. Đúng là disable input trong lúc write, hoặc merge response vào state hiện tại. Không có shared state thì N/A.
- [ ] **C7** Test retry có ghi trùng không. FAIL nếu retry không idempotent. Không có retry, job, webhook thì N/A.
- [ ] **C8** Test invariant của module. FAIL nếu một caller bị gãy, kể cả caller ngoài diff. Diff đổi chữ ký, giá trị trả về, hoặc hành vi của thứ được export thì tìm mọi nơi gọi trong repo. Không có caller thì N/A.
- [ ] **C9** Test fix theo giá trị cụ thể thay vì tận gốc. FAIL nếu diff sửa bug bằng nhánh so khớp với giá trị cụ thể của input — một literal, một shape cụ thể — không phải một nhóm của domain (enum, union, type, range), trong khi nguyên nhân gốc còn nguyên: input chưa normalize ở biên, invariant bị phá ở thượng nguồn, hoặc thiếu validation. Dấu hiệu: giá trị thứ hai cùng hình dạng sẽ tái phát và phải vá tiếp. Fix đúng là normalize hoặc validate tại biên nhận input, hoặc sửa nơi phá invariant. Branch trên enum hoặc domain hợp lệ, kể cả so với literal, không tính. Không có fix bug trong diff thì N/A.
- [ ] **C10** Test state sống sót qua context đổi. FAIL nếu selection, expansion, hoặc edit state vẫn apply sau khi filter, page, sort, hoặc record key đổi — một action (bulk cancel, bulk delete, apply) chạy lên item không còn visible là FAIL. Đúng là derive lại hoặc clear state đó theo context key. Không có state gắn context thì N/A.
- [ ] **D1** Test file mới có đúng layer không. FAIL nếu đặt sai thư mục theo convention repo. Repo không có convention thì N/A.
- [ ] **D2** Test có dùng helper sẵn không. FAIL nếu viết song song thứ đã có. Không có helper cho việc đó thì N/A.
- [ ] **D3** Test abstraction chưa cần. FAIL nếu thêm lớp cho tương lai. Không thêm thì PASS.
- [ ] **D4** Test coupling và vòng phụ thuộc. FAIL nếu tạo cycle hoặc god-module. Không có quan hệ mới thì PASS.
- [ ] **D5** Test export thừa. FAIL nếu export thứ chỉ dùng nội bộ khi repo vốn kín. Repo không cấm thì N/A.
- [ ] **D6** Test flag có theo pattern repo không. FAIL nếu repo đang dùng flag mà diff bỏ pattern. Repo không dùng flag thì N/A.
- [ ] **D7** Test caller cũ còn chạy không. FAIL nếu đổi UI hoặc API mà caller gãy, không có migration. Không có caller thì N/A.
- [ ] **D8** Test chỗ giữ thứ hai. FAIL nếu thêm state, prop, hoặc biến cho giá trị đã có chỗ giữ, hoặc không nêu chỗ đã kiểm và literal hay behavior đã search. Rule là `rules/reuse-duplication.md`. Không thêm thì PASS. Không phải diff thì N/A.
- [ ] **D9** Test việc thứ hai trong một file. FAIL nếu diff thêm logic có trách nhiệm riêng vào file đã có việc khác, hoặc file ngoài thư mục import file bên trong không phải file entry, hoặc tách file chỉ vì dài, hoặc tách file trong lúc sửa bug. Rule là `rules/modules.md`. Không có file mới và không thêm việc thì PASS. Không phải diff thì N/A.
- [ ] **O1** Test độ sâu module mới. FAIL nếu diff thêm module, hook, hoặc class mà interface (signature cộng thứ caller phải biết) phức tạp gần bằng implementation nó giấu — getter/setter trần, wrapper bọc một call, class chỉ để đặt tên một hàm. Trùng D3; đếm 1 lần. Không có module mới thì N/A.
- [ ] **O2** Test interface lộ thứ hiếm dùng. FAIL nếu signature mới hoặc đổi buộc caller học feature ít khi cần — param chỉ phục vụ edge case, config bắt buộc cho trường hợp thường. Đúng là default cho trường hợp thường, API riêng cho trường hợp hiếm. Không có interface mới hoặc đổi thì N/A.
- [ ] **O3** Test một quyết định thiết kế nằm ở 2+ module. FAIL nếu diff thêm kiến thức (format data, policy, thứ tự bước) mà hiểu hoặc sửa nó buộc đọc nhiều file. Đúng là tri thức đó nằm trong một module. Không thêm kiến thức mới thì N/A.
- [ ] **O4** Test module tách theo thứ tự chạy. FAIL nếu diff chia code thành các phần mirror đúng flow execution (đọc → parse → xử lý → ghi) mà các phần chia sẻ một tri thức (format, schema) — tri thức đó rò qua mọi interface thay vì nằm trong một module deep. Không chia module thì N/A.
- [ ] **O5** Test method chỉ chuyển tiếp. FAIL nếu diff thêm method chỉ forward args sang method khác signature gần giống mà không thêm validation, transformation, boundary contract, hoặc cái tên thêm thông tin. Ngoại lệ: dispatcher chọn giữa nhiều implementation. Không thêm method thì N/A.
- [ ] **O6** Test biến đi xuyên tầng. FAIL nếu diff truyền một biến qua nhiều lớp chỉ để đến chỗ dùng cuối — prop drilling qua component không đọc nó. Đúng là object state hoặc context phạm vi hẹp chứa thứ đi cùng nhau. Không có truyền xuyên tầng thì N/A.
- [ ] **O7** Test cơ chế general chứa code special. FAIL nếu interface general-purpose nhận param hoặc branch phục vụ một trường hợp cụ thể hiện tại — phần special đổi theo feature, phần general nên đứng yên. Đúng là phần special nằm ở layer trên. Không có interface general thì N/A.
- [ ] **O8** Test ai chịu khổ. FAIL nếu interface mới hoặc đổi đẩy lên caller việc module tự hấp thụ được — caller phải chuẩn bị, normalize, validate, hoặc quyết định thứ module tự tính được; config bắt buộc thay cho mặc định hợp lý. Ngoại lệ: tri thức chỉ caller có — quyết định nghiệp vụ khi lỗi — thì đẩy lên đúng. Không có interface mới hoặc đổi thì N/A.
- [ ] **O9** Test hai method buộc hiểu cùng nhau. FAIL nếu diff thêm cặp method mà hiểu một cái bắt buộc hiểu cái kia, hoặc caller phải gọi đúng thứ tự mà không contract nào nói. Đúng là một method bao trọn flow. Không có cặp đó thì N/A.
- [ ] **O10** Test error path mới có cần tồn tại không. FAIL nếu diff thêm throw hoặc error code cho trường hợp định nghĩa lại được thành hợp lệ — xóa thứ không tồn tại thành no-op, slice quá biên thành clamp, lookup thành empty result. Mỗi error case là một chỗ caller phải xử lý; đúng là không có case đó. Không thêm error path thì N/A.
- [ ] **O13** Test interface lộ ruột. FAIL nếu signature hoặc interface comment trong diff lộ chi tiết bên trong caller không cần — tên field nội bộ, format storage, thuật toán. Interface nói what và contract; chi tiết implementation nằm trong body. Không có interface mới thì N/A.
- [ ] **O14** Test tên mơ hồ. FAIL nếu diff thêm tên `data`, `info`, `result`, `handle` không nói việc nó giữ, hoặc đơn vị không đặt được tên vì thiết kế mờ. Trùng N1; đếm 1 lần. Không có tên mới thì N/A.
- [ ] **O15** Test mô tả một câu. FAIL nếu module hoặc hàm trong diff cần một đoạn dài để nói làm gì — đang gộp nhiều việc hoặc shallow. Đúng là tách theo việc mô tả được bằng một câu. Không có đơn vị mới thì N/A.
- [ ] **O16** Test đọc hiểu lần đầu. FAIL nếu phải trace nhiều chỗ mới hiểu hành vi của code trong diff — event chain khó theo, container mất type, khai báo khác nghĩa dùng. Chỗ nào gọi tên được bằng item khác thì ghi item đó; O16 cho phần không đặt tên được. Không có phần đó thì PASS.
- [ ] **N1** Test tên trong diff. FAIL nếu tên không nói việc nó giữ. Không có tên mới thì N/A.
- [ ] **N2** Test hàm có làm một việc không. FAIL nếu nesting sâu hơn 2 mà nhánh đặc biệt viết được thành guard clause/early return, hoặc sâu hơn 4 bất kể. Một việc thì PASS.
- [ ] **N3** Test magic number hoặc magic string. FAIL nếu giá trị cứng lẽ ra là hằng. UI copy không tính. Secret tính ở S5.
- [ ] **N4** Test comment theo `rules/comments.md`. FAIL nếu comment cũ sai sau diff; tắt lint/TypeScript (`eslint-disable`, `@ts-ignore`, `@ts-expect-error`) cho rule bắt bug, correctness, hoặc safety; comment giải thích workaround hay hành vi bất ngờ của chính code mình (nên sửa gốc rồi xóa); comment ràng buộc (`IMPORTANT`, `do not remove`, `do not change wording`, `talk to X`) về code mình chưa được encode bằng type, runtime check, test, hoặc lint; hoặc comment lặp lại code, banner, lời biện minh dài. Chỉ giữ comment có bằng chứng thuộc danh sách ngoại lệ (license, ràng buộc hệ ngoài còn sống không sửa được, `prettier-ignore` hoặc lint thuần style, doc public API, link issue/RFC). TODO không có owner theo DOC4. Không có comment thì PASS.
- [ ] **N5** Test block viết hai lần. FAIL nếu hai block gộp được mà không mất nghĩa. Không có bản sao thì PASS.
- [ ] **E1** Test nuốt lỗi. FAIL nếu empty `catch`, hoặc thất bại mà thoát như thành công. Không có đường lỗi thì N/A.
- [ ] **E2** Test lỗi có giữ context không. FAIL nếu map sai tầng hoặc mất stack cần thiết. Không có lỗi được ném thì N/A.
- [ ] **E3** Test fallback có che bug không. FAIL nếu fallback giấu lỗi. Không có fallback thì N/A.
- [ ] **E4** Test giới hạn I/O ngoài. FAIL nếu không có timeout, retry cap, hoặc cancel. Không có I/O ngoài thì N/A.
- [ ] **E5** Test lỗi user thấy. FAIL nếu message lộ stack, path, hoặc secret. Không có message lỗi thì N/A.
- [ ] **E6** Test cleanup. FAIL nếu file, connection, listener, hoặc lock sót ở một nhánh thoát. Không có resource thì N/A.
- [ ] **SEC1** Test credential hardcode. FAIL nếu có API key, token, hoặc password trong diff. Không có thì PASS.
- [ ] **SEC2** Test input từ user hoặc ngoài. FAIL nếu boundary không validate. Input trong UI là boundary. Không có input đó thì N/A.
- [ ] **SEC3** Test injection. FAIL nếu SQL, command, template, hoặc path ghép từ input. Không ghép thì N/A.
- [ ] **SEC4** Test XSS. FAIL nếu HTML hoặc DOM không encode. Không có output HTML thì N/A.
- [ ] **SEC5** Test auth trên action mới. FAIL nếu endpoint hoặc action mới thiếu AuthN hoặc AuthZ. Không có action đó thì N/A.
- [ ] **SEC6** Test ownership theo id. FAIL nếu lấy resource theo id mà không check chủ. Không có id resource thì N/A.
- [ ] **SEC7** Test dữ liệu nhạy trong log hoặc client bundle. FAIL nếu secret không cần mà vẫn lộ. Không có dữ liệu nhạy thì PASS.
- [ ] **SEC8** Test cookie và chỗ lưu token. FAIL nếu sai httpOnly, secure, hoặc dùng localStorage khi repo cấm. Không có cookie hoặc token storage thì N/A.
- [ ] **SEC9** Test dependency mới. FAIL nếu package mới không có lý do hoặc quyền quá rộng. Không thêm package thì N/A.
- [ ] **SEC10** Test CORS, CSRF, SSRF. FAIL nếu diff chạm network mà bỏ qua. Không chạm network thì N/A.
- [ ] **SEC11** Test output encode theo interpreter đích. FAIL nếu export hoặc serialize data do user nhập ra format có interpreter (CSV/TSV mở bằng spreadsheet, HTML, XML, email) mà không encode theo interpreter đó — ô CSV bắt đầu bằng `=`, `+`, `-`, `@` phải prefix `'` hoặc tương đương, kể cả ô đã quote theo CSV. Validate input ở boundary không thay encode output. Không có export/serialize ra format ngoài thì N/A.
- [ ] **P1** Test N+1. FAIL nếu query hoặc mạng nằm trong loop. Không có loop gọi mạng thì N/A.
- [ ] **P2** Test độ phức tạp trên hot path. FAIL nếu O(n²) vô cớ với input lớn. Không có hot path thì N/A.
- [ ] **P3** Test list lớn. FAIL nếu list không có limit khi cần. Không có list thì N/A.
- [ ] **P4** Test file lớn trong memory. FAIL nếu đọc cả blob khi có stream. Không có blob thì N/A.
- [ ] **P5** Test cache. FAIL nếu sai key hoặc không xóa cache khi data đổi. Không có cache thì N/A.
- [ ] **P6** Test work nặng có block UI không. FAIL nếu chạy trên event loop hoặc UI thread. Không có work nặng thì N/A.
- [ ] **P7** Test leak listener, timer, subscription. FAIL nếu không gỡ. Không có thì N/A.
- [ ] **T1** Test logic mới có test không. FAIL nếu đổi hành vi mà không có test. Không đổi hành vi thì N/A.
- [ ] **T2** Test error path của test đã có. FAIL nếu test chỉ có happy path. Chưa có test thì N/A.
- [ ] **T3** Test assertion có kiểm tra hành vi không. FAIL nếu chỉ assert mock được gọi. Không có test thì N/A.
- [ ] **T4** Test có deterministic không. FAIL nếu phụ thuộc thứ tự, giờ thật, hoặc mạng. Không có test thì N/A.
- [ ] **T5** Test selector Playwright. FAIL nếu dùng CSS hoặc xpath dễ gãy. Không có E2E thì N/A.
- [ ] **T6** Test chờ Playwright. FAIL nếu `waitForTimeout` cố định. Không có E2E thì N/A.
- [ ] **T7** Test isolation Playwright. FAIL nếu dùng chung state bẩn. Không có E2E thì N/A.
- [ ] **T8** Test flaky UI. FAIL nếu race hoặc animation không được xử lý. Không có UI test thì N/A.
- [ ] **T9** Test có đỏ khi behavior hỏng không. FAIL nếu test vẫn xanh khi code hỏng. Không có test thì N/A.
- [ ] **T10** Test bị xóa hoặc skip. FAIL nếu xóa hoặc skip để cho xanh, không có lý do. Không xóa test thì PASS.
- [ ] **T11** Test của list/table có đủ mức số bản ghi không. FAIL nếu diff thêm/sửa test cho màn có list/table mà chỉ chạy một mức — bắt buộc đủ: 0 record (empty state), 1 record, ít record, nhiều record vượt vùng hiển thị. Trùng U17; đếm 1 lần. Diff không đụng test của list/table thì N/A.
- [ ] **TY1** Test type có giữ invariant không. FAIL nếu `any` hoặc cast rộng khi repo cấm. Không có type trong diff thì N/A.
- [ ] **TY2** Test schema khớp implementation. FAIL nếu DTO hoặc Zod lệch code. Không có schema thì N/A.
- [ ] **TY3** Test breaking change. FAIL nếu gãy caller mà không có version hoặc migration. Không gãy contract thì N/A.
- [ ] **TY4** Test nullability giữa client, server, DB. FAIL nếu lệch. Không có field đó thì N/A.
- [ ] **TY5** Test enum hoặc error code mới. FAIL nếu consumer trong diff chưa cập nhật. Không có mã mới thì N/A.
- [ ] **TY6** Test check validate mới. FAIL nếu check viết tay lặp lại rule mà schema hoặc validator sẵn có đã giữ, hoặc coi field thiếu là hợp lệ khi field bắt buộc. Không đòi schema cho check trên field đã có type. Không có check mới thì N/A.
- [ ] **TY7** Test case mà message cấm. FAIL nếu check cho qua case đó, kể cả `""`, `undefined`, `null`, space đầu, hoặc space cuối. Không bắt thư viện. Không có check mới thì N/A.
- [ ] **TY8** Test helper validate mới. FAIL nếu thêm hàm tự filter, map, hoặc bọc `safeParse`, `trim`, hoặc `startsWith` trong khi repo đã có schema, resolver, hoặc field rule. Gọi tool đó. Không có tool sẵn thì N/A.
- [ ] **TY9** Test helper `(values[field] ?? '')` rồi check. FAIL nếu `""`, `undefined`, hoặc `null` không ra lỗi. Không cần schema sẵn. Không cần message nói tới trống. Không có kiểu helper đó thì N/A.
- [ ] **R1** Test refactor có giữ behavior không. FAIL nếu đổi output mà plan không nói. Không phải refactor thì N/A.
- [ ] **R2** Test import sau move. FAIL nếu path gãy. Không move thì N/A.
- [ ] **R3** Test caller cũ sau move. FAIL nếu chưa migrate và không có shim có hạn. Không có caller cũ thì N/A.
- [ ] **R4** Test dead code sau move. FAIL nếu file hoặc export thừa còn. Không move thì N/A.
- [ ] **R5** Test rename. FAIL nếu tên cũ còn ngoài chỗ cố ý giữ. Không rename thì N/A.
- [ ] **R6** Test registry. FAIL nếu route, DI, hoặc plugin registry trỏ module cũ. Không có registry thì N/A.
- [ ] **R7** Test path trong test và fixture. FAIL nếu vẫn trỏ path cũ. Không move thì N/A.
- [ ] **R8** Test pure move có đổi logic không. FAIL nếu sửa behavior trong lúc rename. Không phải move thì N/A.
- [ ] **DOC1** Test docs cách chạy. FAIL nếu đổi build, test, hoặc deploy mà README không cập nhật. Không đổi cách chạy thì N/A.
- [ ] **DOC2** Test ghi chú public API. FAIL nếu breaking mà không có ADR hoặc changelog. Không có quyết định đó thì N/A.
- [ ] **DOC3** Test commit message. FAIL nếu không nói why hoặc lệch diff. Không có commit thì N/A.
- [ ] **DOC4** Test TODO. FAIL nếu TODO mới không có owner, hoặc TODO đã xong còn đó. Không có TODO thì PASS.
- [ ] **DOC5** Test comment cũ. FAIL nếu comment sai sau refactor. Không có comment thì PASS.

---

## Lỗi riêng của repo (thêm từ feedback reviewer)

Bảng dưới đây trong file skill này để trống. Reviewer không đi hàng trống. Hàng đã điền nằm ở `REVIEW_CHECKLIST.md` tại root repo đang review, nếu file đó có. Luật riêng khác của repo nằm trong các file mà `scripts/project_config.py` in ở dòng `read:` (bước 1 của `playbooks/review-diff.md`).

| ID | Rule (viết dạng có/không) | Ví dụ sai | Ví dụ đúng | Severity |
|----|---------------------------|-----------|------------|----------|
| L1 | | | | |
| L2 | | | | |
| L3 | | | | |
