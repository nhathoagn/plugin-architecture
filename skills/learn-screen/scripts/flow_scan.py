"""Đếm flow bắt buộc của một màn hoặc module, theo hồ sơ của dự án.

flow_scan.py <repo> <mã>                      in flow bắt buộc và mọi điểm code
flow_scan.py <repo> <mã> --check <doc>        exit 1 nếu tài liệu thiếu flow hoặc sót điểm
flow_scan.py <repo> --calibrate <mã> <mã>...  thử hồ sơ trên nhiều màn, báo luật không khớp gì
Thêm --profile <tên | file.toml> để chọn hồ sơ.

Chỉ đọc. Cách viết hồ sơ: references/profile.md
"""

import argparse
import hashlib
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import coverage

PROFILES = Path.home() / "Documents" / "learn-screen" / "profiles"
REFERENCE = Path(__file__).resolve().parent.parent / "references" / "profile.md"
SHAPE = {
    "": {"name", "title", "default", "detect", "unit", "encoding", "source", "events", "sends", "functions",
         "trigger", "inline", "flow", "point", "note", "assets", "callers", "guide"},
    "unit": {"pattern", "upper", "vars"},
    "source": {"name", "glob", "main", "tag", "trace", "line_comment", "encoding"},
    "events": {"in", "find"},
    "trigger": {"find", "name"},
    "inline": {"in", "find"},
    "flow": {"in", "find", "code"},
    "point": {"in", "find", "kind", "key", "cite", "loads"},
    "note": {"in", "find", "text"},
    "callers": {"roots", "extensions", "find", "owner", "many"},
}
ORDER = ("UI", "IN", "OUT", "SYS")


@dataclass
class Scan:
    flows: dict = field(default_factory=dict)
    points: dict = field(default_factory=dict)
    cite: set = field(default_factory=set)
    notes: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    hits: dict = field(default_factory=dict)
    texts: dict = field(default_factory=dict)
    digest: str = ""

    def flow(self, code, where):
        self.flows.setdefault(code, []).append(where)

    def point(self, kind, key, where, text):
        self.points.setdefault((kind, key), (where, " ".join(text.split())[:110]))


def load_profile(repo, wanted):
    if wanted and Path(wanted).is_file():
        return read_profile(Path(wanted))
    known = [read_profile(p) for p in sorted(PROFILES.glob("*.toml"))]
    if wanted:
        found = [p for p in known if p["name"] == wanted]
    else:
        found = [p for p in known if all((repo / d).exists() for d in p["detect"])]
        found = [p for p in found if p.get("default")] or found
    if len(found) == 1:
        return found[0]
    names = ", ".join(p["name"] for p in found or known) or "chưa có"
    reason = "Nhiều hồ sơ khớp dự án này, chọn bằng --profile" if found else "Chưa có hồ sơ cho dự án này"
    sys.exit(f"{reason}: {names}\nCách viết hồ sơ: {REFERENCE}\nNơi đặt hồ sơ: {PROFILES}")


def read_profile(path):
    try:
        profile = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        sys.exit(f"{path}: {error}")
    wrong = sorted(set(profile) - SHAPE[""])
    names = {s.get("name") for s in profile.get("source", [])}
    for section, allowed in SHAPE.items():
        entries = profile.get(section, []) if section else []
        for entry in entries if isinstance(entries, list) else [entries]:
            wrong += [f"{section}.{key}" for key in sorted(set(entry) - allowed)]
            wrong += [f"{section}.in = {name}" for name in sorted(set(entry.get("in", [])) - names)]
    missing = [key for key in ("name", "detect", "unit", "source") if key not in profile]
    if wrong or missing:
        sys.exit(f"{path}: khóa không hợp lệ: {wrong or 'không'}; thiếu: {missing or 'không'}")
    return profile


def fill(template, match, at):
    def value(slot):
        if slot.group(1) == "at":
            return at
        return next((match.group(int(n)).strip() for n in slot.group(1).split("|") if match.group(int(n))), "")
    return re.sub(r"\{(at|\d+(?:\|\d+)*)\}", value, template)


def read_lines(path, encoding):
    return path.read_bytes().decode(encoding, errors="replace").splitlines()


def read_code(path, encoding, line_comment):
    text = "\n".join(read_lines(path, encoding))
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return ["" if line.lstrip().startswith(line_comment) else line for line in text.splitlines()]


def split_blocks(lines, functions, triggers):
    """Mỗi khối chạy từ một hàm hoặc nơi gắn thao tác tới hàm hoặc nơi gắn kế tiếp."""
    blocks = []
    for number, line in enumerate(lines, 1):
        name = next((m.group(1) for f in functions if (m := f.search(line))), None)
        ui = None if name else next((fill(t["name"], m, "") for t in triggers if (m := t["re"].search(line))), None)
        if name or ui:
            blocks.append({"function": name, "ui": ui, "line": number, "body": []})
        if blocks:
            blocks[-1]["body"].append(line)
    return blocks


class Scanner:
    def __init__(self, repo, unit, profile):
        self.repo, self.profile = repo, profile
        self.unit = unit.upper() if profile["unit"].get("upper") else unit
        if not re.fullmatch(profile["unit"]["pattern"], self.unit):
            sys.exit(f"{self.unit} không đúng dạng mã của hồ sơ {profile['name']}: {profile['unit']['pattern']}")
        self.words = {"unit": self.unit, "unit_lower": self.unit.lower()}
        for name, pattern in profile["unit"].get("vars", {}).items():
            self.words[name] = re.match(pattern, self.unit).group(1)
            self.words[f"{name}_lower"] = self.words[name].lower()
        self.result = Scan()

    def text(self, template):
        return re.sub(r"\{([a-z_]+)\}", lambda m: self.words.get(m.group(1), m.group(0)), template)

    def regex(self, pattern):
        return re.compile(self.text(pattern), re.I if pattern.startswith("(?i)") else 0)

    def rules(self, section):
        return [{**rule, "id": f"{section}[{i}] {rule.get('kind') or rule.get('code') or rule['find'][:40]}",
                 "re": self.regex(rule["find"])} for i, rule in enumerate(self.profile.get(section, []), 1)]

    def files(self, globs):
        found = {p for g in globs for p in self.repo.glob(self.text(g)) if p.is_file()}
        return sorted(found)

    def hit(self, rule, count):
        self.result.hits[rule["id"]] = self.result.hits.get(rule["id"], 0) + count

    def run(self):
        out, profile = self.result, self.profile
        flow_rules, point_rules = self.rules("flow"), self.rules("point")
        inline_rules, note_rules, event_rules = self.rules("inline"), self.rules("note"), self.rules("events")
        triggers = self.rules("trigger")
        functions = [self.regex(p) for p in profile.get("functions", [])]
        blocks, inline, loaded, seen = [], [], set(), {}
        active = lambda rules, name: [r for r in rules if name in r.get("in", [name])]

        for source in profile["source"]:
            main = self.text(source.get("main", ""))
            for path in self.files(source["glob"]):
                if path in out.sources:
                    continue
                out.sources.append(path)
                encoding = source.get("encoding", profile.get("encoding", "utf-8"))
                lines = read_code(path, encoding, source.get("line_comment", "//"))
                tag = source["tag"] if path.name == main else path.name
                out.texts[tag] = out.texts[path.name] = read_lines(path, encoding)
                if source.get("trace"):
                    blocks += [{**b, "at": f"{tag}:{b['line']}"} for b in split_blocks(lines, functions, triggers)]
                for number, line in enumerate(lines, 1):
                    at = f"{tag}:{number}"
                    for rule in active(point_rules, source["name"]):
                        for match in rule["re"].finditer(line):
                            key = fill(rule["key"], match, at)
                            if key == self.unit:
                                continue
                            self.hit(rule, 1)
                            out.point(rule["kind"], key, at, line)
                            if rule.get("cite"):
                                out.cite.add((rule["kind"], key))
                            if rule.get("loads"):
                                loaded.add(key)
                    for rule in active(flow_rules, source["name"]):
                        for match in rule["re"].finditer(line):
                            code = fill(rule["code"], match, at)
                            if not code.endswith(f":{self.unit}"):
                                self.hit(rule, 1)
                                out.flow(code, at)
                    for rule in active(inline_rules, source["name"]):
                        for match in rule["re"].finditer(line):
                            self.hit(rule, 1)
                            inline.append((match.group(1), at))
                    for rule in active(event_rules, source["name"]):
                        for match in rule["re"].finditer(line):
                            self.hit(rule, 1)
                            seen.setdefault(match.group(1), set()).add(source["name"])
                            out.point("Sự kiện", match.group(1), at, line)
                    for rule in active(note_rules, source["name"]):
                        for match in rule["re"].finditer(line):
                            self.hit(rule, 1)
                            out.notes.append(f"{fill(rule['text'], match, at)} ({at})")

        if not out.sources:
            sys.exit(f"Không thấy file nào của {self.unit} trong {self.repo} (hồ sơ {profile['name']})")
        self.attach(blocks, inline, seen, event_rules)
        self.find_callers()
        assets = self.files(profile.get("assets", []))
        for path in assets:
            out.texts.setdefault(path.name, read_lines(path, profile.get("encoding", "utf-8")))
        for path in sorted({*out.sources, *assets}):
            out.digest += path.name + "\0" + path.read_bytes().replace(b"\r\n", b"\n").hex()
        out.digest = hashlib.sha256(out.digest.encode()).hexdigest()[:12]
        for path in assets:
            if path not in out.sources and path.name not in loaded:
                out.point("File không thấy nơi nạp bằng tên", path.name, path.relative_to(self.repo).as_posix(),
                          "tìm nơi nạp, hoặc ghi là không dùng")
        return out

    def attach(self, blocks, inline, seen, event_rules):
        """Gắn mỗi thao tác vào sự kiện nó gửi. Không gửi sự kiện nào thì nó là flow UI."""
        out = self.result
        functions = {b["function"]: b for b in blocks if b["function"]}
        sends = self.regex(self.profile["sends"]) if "sends" in self.profile else None

        def reach(names, body):
            found, queue, visited = set(), ["\n".join(body)], set(names)
            while queue and sends:
                code = queue.pop()
                found.update(next(filter(None, m.groups())) for m in sends.finditer(code))
                for name in set(re.findall(r"\b(\w+)\s*\(", code)) & set(functions) - visited:
                    visited.add(name)
                    queue.append("\n".join(functions[name]["body"]))
            return found

        for block in blocks:
            if block["ui"]:
                own = {m.group(1) for r in event_rules for m in r["re"].finditer(block["body"][0])}
                for code in reach([], block["body"]) | own or [f"UI:{block['ui']}"]:
                    out.flow(code, block["at"])
        for name, at in inline:
            body = functions[name]["body"] if name in functions else []
            for code in reach([name], body) or [f"UI:{name}"]:
                out.flow(code, at)
        for code, places in seen.items():
            out.flows.setdefault(code, [])
            if len(places) == 1 and len({s for r in event_rules for s in r["in"]}) > 1:
                out.notes.append(f"{code}: chỉ có ở {next(iter(places))}, tìm nơi gửi hoặc nơi xử lý ở phía kia")
        for name in sorted({n for n, _ in inline} - set(functions)):
            out.notes.append(f"Hàm được gọi nhưng định nghĩa ở file dùng chung: {name}()")
        if not any(code.split(":")[0] not in ORDER for code in out.flows):
            out.flow("RUN", "chạy cả màn")

    def find_callers(self):
        rule = self.profile.get("callers")
        if not rule:
            return
        callers, find, owner = {}, self.regex(rule["find"]), re.compile(rule["owner"])
        for root in rule["roots"]:
            for path in sorted((self.repo / root).rglob("*")):
                names = owner.findall(path.relative_to(self.repo).as_posix())
                if path.suffix not in rule["extensions"] or not names or names[-1].upper() == self.unit.upper():
                    continue
                if names[-1] in callers:
                    continue
                lines = read_code(path, self.profile.get("encoding", "utf-8"), "//")
                number = next((n for n, line in enumerate(lines, 1) if find.search(line)), None)
                if number:
                    callers[names[-1]] = f"{path.name}:{number}"
        if len(callers) > rule.get("many", 5):
            self.result.flow("IN:*", f"{len(callers)} nơi gọi: " + ", ".join(sorted(callers)))
        else:
            for name, at in callers.items():
                self.result.flow(f"IN:{name}", at)


def flow_order(code):
    prefix = code.split(":")[0]
    return (ORDER.index(prefix) + 1 if prefix in ORDER else 0, code)


def show(scan, profile):
    print(f"Hồ sơ: {profile['name']} ({profile.get('title', '')})")
    print(f"\n## Riêng của dự án\n{profile.get('guide', 'không có').strip()}\n")
    print("Nguồn:", *(f"  {p}" for p in scan.sources), sep="\n")
    print(f"\nDấu nguồn: `{scan.digest}`")
    print(f"\n## FLOW BẮT BUỘC: {len(scan.flows)}")
    for code in sorted(scan.flows, key=flow_order):
        print(f"[{code}] ← {', '.join(dict.fromkeys(scan.flows[code])) or 'chưa thấy nơi kích hoạt, phải tìm'}")
    kinds = {}
    for (kind, key), value in scan.points.items():
        kinds.setdefault(kind, []).append((key, *value))
    for kind, rows in kinds.items():
        print(f"\n## {kind} ({len(rows)})")
        for key, where, text in rows:
            print(f"{key} | {where} | {text}")
    print("\n## Cần đọc thêm")
    print(*(dict.fromkeys(scan.notes) or ["không có"]), sep="\n")
    print(f"\nTổng: {len(scan.flows)} flow bắt buộc, {len(scan.points)} điểm code")


def calibrate(repo, units, profile):
    total = {}
    for unit in units:
        scanner = Scanner(repo, unit, profile)
        scan = scanner.run()
        print(f"{scanner.unit}: {len(scan.sources)} file, {len(scan.flows)} flow, {len(scan.points)} điểm")
        for section in ("flow", "point", "inline", "events", "note"):
            for rule in scanner.rules(section):
                total[rule["id"]] = total.get(rule["id"], 0) + scan.hits.get(rule["id"], 0)
    silent = [name for name, count in total.items() if count == 0]
    print(f"\nLuật không khớp dòng nào ở mọi màn đã thử ({len(silent)}/{len(total)}):", *silent or ["không có"], sep="\n  ")
    return 1 if silent else 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo", type=Path)
    parser.add_argument("unit", nargs="?")
    parser.add_argument("--profile")
    parser.add_argument("--check", type=Path)
    parser.add_argument("--calibrate", nargs="+")
    args = parser.parse_args()
    if bool(args.unit) == bool(args.calibrate):
        parser.error("cần đúng một trong hai: <mã> hoặc --calibrate")
    profile = load_profile(args.repo, args.profile)
    if args.calibrate:
        sys.exit(calibrate(args.repo, args.calibrate, profile))
    scan = Scanner(args.repo, args.unit, profile).run()
    if args.check:
        sys.exit(coverage.check(scan, sorted(scan.flows, key=flow_order), args.check, args.repo))
    show(scan, profile)


if __name__ == "__main__":
    main()
