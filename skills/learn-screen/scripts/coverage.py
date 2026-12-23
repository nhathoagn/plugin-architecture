"""So tài liệu với kết quả quét: đủ flow, đủ mục, đủ điểm code, trích dẫn có thật, nguồn chưa đổi."""

import re

FIELDS = ("Kích hoạt", "Đầu vào", "Các bước", "Nhánh", "Ghi dữ liệu", "Sau khi xong", "Ảnh hưởng", "Bẫy", "Kiểm chứng")
NEED_PROOF = ("Các bước", "Nhánh", "Bẫy")
CITATION = re.compile(r"(?<![\w./-])([\w./-]+):(\d+)(?:-(\d+))?(?!\d)")
RUN_STATES = ("đã chạy", "chạy một phần", "chỉ đọc code")


def read_sections(text):
    found = []
    for match in re.finditer(r"^###\s+(F\d+)\s+\[([^\]]+)\]", text, re.M):
        end = re.search(r"^#{1,3}\s", text[match.end():], re.M)
        found.append((*match.groups(), text[match.end():match.end() + end.start()] if end else text[match.end():]))
    return found


def read_table(text):
    rows = {}
    for line in text.splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if line.lstrip().startswith("|") and len(cells) >= 2:
            rows[cells[0]] = cells[1]
    return rows


def read_fields(body):
    parts = re.split(rf"\*\*({'|'.join(FIELDS)}):\*\*", body)
    return {name: text.strip() for name, text in zip(parts[1::2], parts[2::2])}


def citations(text, scan, repo):
    """Trả về (vị trí, lý do sai) của từng trích dẫn. Lý do rỗng là đúng, None là không kiểm được."""
    for match in CITATION.finditer(text):
        name, start, end = match.group(1), int(match.group(2)), int(match.group(3) or match.group(2))
        lines = scan.texts.get(name)
        if lines is None and "/" in name and (repo / name).is_file():
            lines = (repo / name).read_bytes().decode("latin-1").split("\n")
        if lines is None:
            if "." in name or "/" in name:
                yield match.group(0), None
        elif not 1 <= start <= end <= len(lines):
            yield match.group(0), f"file chỉ có {len(lines)} dòng"
        elif not any(line.strip() for line in lines[start - 1:end]):
            yield match.group(0), "dòng trống"
        else:
            yield match.group(0), ""


def check(scan, codes, doc, repo):
    if not doc.is_file():
        print(f"Không thấy tài liệu: {doc}")
        return 1
    text = doc.read_text(encoding="utf-8")
    bodies, written, problems, states = {}, [], [], []
    stamp = re.search(r"Dấu nguồn:\W*([0-9a-f]{12})", text)
    if not stamp:
        problems.append(f"THIẾU DẤU  ghi ở đầu tài liệu: Dấu nguồn: `{scan.digest}`")
    elif stamp.group(1) != scan.digest:
        problems.append(f"NGUỒN ĐÃ ĐỔI {stamp.group(1)} → {scan.digest}: xem lại phần code đã đổi, sửa tài liệu rồi mới thay dấu")
    for name, code, body in read_sections(text):
        if name in bodies:
            problems.append(f"TRÙNG SỐ   {name}")
        if code in written:
            problems.append(f"TRÙNG FLOW [{code}]")
        if code not in codes and not code.startswith("+"):
            problems.append(f"FLOW LẠ    {name} [{code}]: không có trong danh sách. Flow tự thêm ghi [+tên]. Không gộp nhiều mã")
        bodies[name] = body
        written.append(code)
        fields = read_fields(body)
        problems += [f"THIẾU MỤC  {name} [{code}]: {field}" for field in FIELDS if not fields.get(field)]
        problems += [f"THIẾU BẰNG CHỨNG {name} [{code}]: {field} không có vị trí code, cũng không ghi 'không có'"
                     for field in NEED_PROOF if fields.get(field)
                     and not fields[field].lower().startswith("không có") and not CITATION.search(fields[field])]
        state = next((s for s in RUN_STATES if fields.get("Kiểm chứng", "").lower().startswith(s)), None)
        states.append(state)
        if fields.get("Kiểm chứng") and not state:
            problems.append(f"KIỂM CHỨNG {name}: bắt đầu bằng một trong: {', '.join(RUN_STATES)}")
    problems += [f"THIẾU FLOW [{code}]" for code in codes if code not in written]

    rows, excluded = read_table(text), []
    for (kind, key), (where, _) in scan.points.items():
        target = rows.get(key)
        named = re.findall(r"\bF\d+\b", target or "")
        if target is None:
            problems.append(f"SÓT ĐIỂM   {key} ({kind}, {where})")
        elif named:
            problems += [f"SAI FLOW   {key} → {f}: không có flow này" for f in named if f not in bodies]
            cited = any(re.search(rf"(?<![\w.]){re.escape(where)}(?!\d)", bodies.get(f, "")) for f in named)
            if (kind, key) in scan.cite and not cited:
                problems.append(f"CHƯA VIẾT  {key}: phần viết của {', '.join(named)} không nhắc tới {where}")
        elif re.match(r"không phải flow:\s*\S.{5,}", target, re.I):
            excluded.append(f"{key}: {target}")
        else:
            problems.append(f"CHƯA GẮN   {key}: ghi F<số>, hoặc 'không phải flow: <lý do>'")

    checked = list(citations(text, scan, repo))
    problems += [f"TRÍCH SAI  {where}: {reason}" for where, reason in checked if reason]
    problems += [f"TRÍCH MƠ HỒ {where}: ghi đường dẫn đầy đủ từ gốc repo"
                 for where in sorted({where for where, reason in checked if reason is None})]
    lesson = re.search(r"^## Giải thích.*?(?=^## |\Z)", text, re.M | re.S)
    taught = set(re.findall(r"\bF\d+\b", lesson.group(0))) if lesson else set()
    problems += [f"CHƯA GIẢI THÍCH {name}: không có trong phần '## Giải thích'" for name in bodies if name not in taught]

    print(*problems, sep="\n")
    if excluded:
        print(f"\nĐiểm bị loại, cần người đọc duyệt ({len(excluded)}):", *excluded, sep="\n  ")
    print(f"\nKiểm chứng: " + " · ".join(f"{s} {states.count(s)}" for s in RUN_STATES))
    print(f"Flow bắt buộc: {len(set(codes) & set(written))}/{len(codes)}"
          f" · flow tự thêm: {sum(c.startswith('+') for c in written)}"
          f" · điểm code: {len(scan.points)} · vấn đề: {len(problems)} · {'CHƯA ĐẠT' if problems else 'ĐẠT'}")
    return 1 if problems else 0
