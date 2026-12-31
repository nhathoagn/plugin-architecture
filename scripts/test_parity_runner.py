"""Tests for skills/legacy-parity-check/scripts: scope, locks, stop, resume, reuse of legacy results, and the gates before and after a run."""
import hashlib
import json
import os
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "legacy-parity-check" / "scripts"
CONFIG = """
import { CASES } from './cases.mjs';
const url = 'http://127.0.0.1:%d/';
export default {
    name: 'FAKE', cases: CASES, launch: async () => ({ close: async () => {} }), processMb: 1, watchMs: 200, code: ['./app'],
    sides: { old: { url, file: './old.mjs', open: 'open' }, new: { url, file: './new.mjs', open: 'open' } },
    exclusions: { 'CR-1': { cr: true, why: 'approved' } }, translate: (l) => l,
};
"""
SIDE = """
import { appendFileSync, writeFileSync } from 'node:fs';
import { setTimeout as pause } from 'node:timers/promises';
const at = (p) => new URL(p, import.meta.url);
export const open = async () => {
    let value = '';
    const page = { url: () => 'fake', context: () => ({ close: async () => {} }), screenshot: async ({ path }) => writeFileSync(path, Buffer.from([255, 216, 255, 217])) };
    return {
        page, name: '%(side)s',
        open: async (id) => { appendFileSync(at('./calls.txt'), '%(side)s ' + id + '\\n'); value = ''; },
        set: async (_, v) => { value = v; },
        wait: (ms) => pause(ms),
        write: async (file, text) => writeFileSync(at(file), text),
        fail: async () => { throw new Error('boom'); },
        snap: async () => ({ dialogs: [], lines: ['%(side)s' === 'new' && value === 'x' ? 'other' : value], red: [], dis: [], shown: [], table: false, vals: {}, rows: [], popups: [], errorPage: false, max: {} }),
        close: async () => {},
    };
};
"""


def case(cid, *steps, **extra):
    return {"id": cid, "sid": extra.pop("sid", "S1"), "title": cid, "steps": [["open", cid], *steps, ["snap"]], **extra}


class Ok(BaseHTTPRequestHandler):
    body = b""

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *_):
        pass


class ParityRunner(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Ok)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.locks = self.dir / "locks"
        (self.dir / "app").mkdir()
        (self.dir / "app" / "a.txt").write_text("1")
        self.write("parity.config.mjs", CONFIG % self.server.server_port)
        for side in ("old", "new"):
            self.write(f"{side}.mjs", SIDE % {"side": side})
        self.cases([case("A", ["set", "f", "1"]), case("B", ["set", "f", "x"]), case("C", sid="S2")])
        subprocess.run(["git", "-C", str(self.dir), "init", "-q"], check=True)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def write(self, name, text):
        (self.dir / name).write_text(text, encoding="utf-8")

    def cases(self, cases):
        self.write("cases.mjs", f"export const CASES = {json.dumps(cases)};")

    def node(self, script, *args):
        return subprocess.run(["node", str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                              env={**os.environ, "PARITY_LOCK_DIR": str(self.locks)}, timeout=60)

    def run_all(self, name, *args):
        done = self.node("run-all.mjs", self.dir, *args, *([] if "--resume" in args else ["--name", name]))
        path = self.dir / "out" / name / "summary.json"
        return done, json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def calls(self):
        path = self.dir / "calls.txt"
        lines = path.read_text().split("\n")[:-1] if path.exists() else []
        path.unlink(missing_ok=True)
        return sorted(lines)

    def test_full_run_is_conclusive_and_reports_the_difference(self):
        done, summary = self.run_all("r1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(summary["conclusive"])
        self.assertEqual((summary["cases"], summary["differ"]), (3, ["B"]))
        self.assertEqual(list(self.locks.iterdir()), [])

    def test_a_partial_run_is_never_conclusive(self):
        for args in (["--cases", "A"], ["--screen", "S2"], ["--filter", "^A$"], ["--only", "new"]):
            with self.subTest(args=args):
                done, summary = self.run_all("p" + args[0].strip("-"), *args)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertFalse(summary["conclusive"])

    def test_a_run_error_makes_the_run_incomplete(self):
        self.cases([case("A"), case("BAD", ["fail"])])
        done, summary = self.run_all("r1")
        self.assertEqual((done.returncode, summary["errors"], summary["complete"]), (1, ["BAD"], False))

    def lock(self, pid):
        self.run_all("seed")
        self.locks.mkdir(exist_ok=True)
        probe = "import {acquire,lockNames} from '%s'; import {loadModule} from '%s'; acquire(lockNames(await loadModule(process.argv[1])),{runDir:process.argv[1]+'/none',moduleDir:process.argv[1]});" % (
            (SCRIPTS / "lib" / "lock.mjs").as_uri(), (SCRIPTS / "lib" / "module-config.mjs").as_uri())
        subprocess.run(["node", "--input-type=module", "-e", probe, str(self.dir)], check=True, env={**os.environ, "PARITY_LOCK_DIR": str(self.locks)})
        for file in self.locks.iterdir():
            holder = json.loads(file.read_text(encoding="utf-8"))
            file.write_text(json.dumps({**holder, "pid": pid or holder["pid"]}), encoding="utf-8")

    def test_a_live_lock_refuses_a_second_run(self):
        self.lock(os.getpid())
        done, summary = self.run_all("r2")
        self.assertNotEqual(done.returncode, 0)
        self.assertIsNone(summary)
        self.assertIn("đang được lượt khác dùng", done.stderr)
        self.assertEqual(len(list(self.locks.iterdir())), 1)

    def test_a_dead_lock_is_taken_over(self):
        self.lock(None)
        done, summary = self.run_all("r2")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(summary["complete"])

    def test_a_code_change_stops_the_run_and_blocks_resume(self):
        self.cases([case("A", ["write", "./app/a.txt", "2"], ["wait", 1500]), case("B"), case("C")])
        self.write("parity.config.mjs", (self.dir / "parity.config.mjs").read_text(encoding="utf-8").replace("processMb: 1", "parallel: 1, processMb: 1"))
        done, summary = self.run_all("r1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("code", summary["stopped"])
        self.assertGreater(summary["missing"], 0)
        again, _ = self.run_all("r1", "--resume", "r1")
        self.assertIn("đã đổi: code", again.stderr)

    def test_resume_runs_only_what_is_missing(self):
        self.cases([case("A", ["write", "./out/r1/stop.txt", "test"]), case("B"), case("C")])
        self.write("parity.config.mjs", (self.dir / "parity.config.mjs").read_text(encoding="utf-8").replace("processMb: 1", "parallel: 1, processMb: 1"))
        _, summary = self.run_all("r1")
        self.assertEqual((summary["cases"], summary["conclusive"]), (1, False))
        self.calls()
        done, summary = self.run_all("r1", "--resume", "r1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.calls(), ["new B", "new C", "old B", "old C"])
        self.assertTrue(summary["conclusive"])

    def test_reuse_skips_legacy_only_for_unchanged_cases(self):
        self.run_all("r1")
        self.calls()
        self.cases([case("A", ["set", "f", "2"]), case("B", ["set", "f", "x"]), case("C", sid="S2")])
        done, summary = self.run_all("r2", "--reuse", "r1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.calls(), ["new A", "new B", "new C", "old A"])
        self.assertEqual((summary["reusedOld"], summary["differ"], summary["conclusive"]), (2, ["B"], False))

    def test_compare_runs_reports_a_regression(self):
        self.run_all("r1")
        self.write("new.mjs", (SIDE % {"side": "new"}).replace("value === 'x'", "value === '1'"))
        self.run_all("r2")
        done = self.node("compare-runs.mjs", self.dir, "r1", "r2")
        self.assertEqual(done.returncode, 1)
        self.assertIn("REGRESSION A", done.stdout)
        self.assertIn("HẾT LỆCH B", done.stdout)

    def test_report_lists_every_case_and_marks_a_partial_run(self):
        self.run_all("r1", "--cases", "A,B")
        done = self.node("report-html.mjs", self.dir, "r1", self.dir / "r.html")
        self.assertEqual(done.returncode, 0, done.stderr)
        html = (self.dir / "r.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("<tr data-g="), 3)
        self.assertIn("Không dùng để kết luận", html)

    def test_config_refuses_a_remote_host_and_an_undescribed_exclusion(self):
        config = (self.dir / "parity.config.mjs").read_text(encoding="utf-8")
        self.write("parity.config.mjs", config.replace("http://127.0.0.1", "http://192.0.2.1"))
        done, _ = self.run_all("r1")
        self.assertIn("không phải local", done.stderr)
        self.write("parity.config.mjs", config)
        self.cases([case("A", allow={"5 rows": "CR-404"})])
        done, _ = self.run_all("r1")
        self.assertIn("exclusions chưa mô tả CR-404", done.stderr)

    def script(self, body):
        done = subprocess.run(["node", "--input-type=module", "-e", body], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_parallel_shards_may_not_write_the_same_order(self):
        out = self.script("""import { planShards } from '%s';
            const cases = ['a', 'b'].map((id) => ({ id, steps: [], orders: ['1'] }));
            try { planShards({ parallel: 2, stages: [['a', 'b']], shardOf: (c) => c.id }, cases, new Map()); } catch (e) { console.log(e.message); }""" % (SCRIPTS / "lib" / "plan.mjs").as_uri())
        self.assertIn("cùng ghi 1", out)

    def test_changed_values_lists_updates_and_new_rows(self):
        out = self.script("""import { changedValues } from '%s';
            const spec = { volatile: /^D_/, tables: { T: { key: ['K'] }, H: { key: ['K'], appendOnly: true } } };
            const before = { T: [{ K: '1', V: 'a', D_U: 'x' }], H: [{ K: '1', V: 'old' }] };
            const after = { T: [{ K: '1', V: 'b', D_U: 'y' }], H: [{ K: '1', V: 'old' }, { K: '1', V: 'new' }] };
            console.log(JSON.stringify(changedValues(spec, before, after)));""" % (SCRIPTS / "lib" / "db.mjs").as_uri())
        self.assertEqual(json.loads(out), ["H 1 K=1", "H 1 V=new", "T 1 D_U=<changed>", "T 1 V=b"])

    def diff(self, old, new):
        empty = {"dialogs": [], "lines": [], "red": [], "dis": [], "shown": [], "table": False, "vals": {}, "rows": [], "popups": [], "errorPage": False, "max": {}}
        sides = [{"snaps": [{**empty, **snap}]} for snap in (old, new)]
        out = self.script("import { diffCase } from '%s'; console.log(JSON.stringify(diffCase({ id: 'A' }, ...%s).map((d) => d.facet)));" % (
            (SCRIPTS / "lib" / "diff.mjs").as_uri(), json.dumps(sides)))
        return json.loads(out)

    def test_width_and_space_differences_are_reported_on_every_facet(self):
        for field, facet, wrap in (("lines", "1 message", lambda v: [v]), ("red", "2 red", lambda v: [v]), ("vals", "4 value day", lambda v: {"day": v}),
                                   ("rows", "5 rows", lambda v: [["a", v]]), ("popups", "7 navigation", lambda v: [{"lines": [v]}]), ("exports", "7 export", lambda v: [{"day": v}])):
            for other in ("\uff12\uff10", " 20", "20 "):
                with self.subTest(field=field, other=other):
                    self.assertEqual(self.diff({field: wrap("20")}, {field: wrap(other)}), [f"{facet} width"])
            with self.subTest(field=field, other="21"):
                self.assertEqual(self.diff({field: wrap("20")}, {field: wrap("21")}), [facet])
            self.assertEqual(self.diff({field: wrap("20")}, {field: wrap("20")}), [])

    def test_a_real_row_difference_is_not_hidden_by_an_earlier_width_difference(self):
        self.assertEqual(self.diff({"rows": [["1"], ["b"]]}, {"rows": [["\uff11"], ["c"]]}), ["5 rows"])

    def test_db_values_keep_leading_space_and_drop_column_padding(self):
        out = self.script("import { plain } from '%s'; console.log(JSON.stringify([' 20', '20  ', 'NULL', '5.00'].map(plain)));" % (SCRIPTS / "lib" / "db.mjs").as_uri())
        self.assertEqual(json.loads(out), [" 20", "20", "<null>", "5"])

    def test_the_state_after_forward_and_after_the_last_step_is_captured(self):
        for side in ("old", "new"):
            self.write(f"{side}.mjs", (SIDE % {"side": side}).replace("fail:", "forward: async () => { value = 'x'; },\n        fail:"))
        last = {**case("LAST"), "steps": [["open", "LAST"], ["set", "f", "x"]]}
        self.cases([case("FWD", ["forward"], ["set", "f", "1"]), last])
        done, summary = self.run_all("r1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(summary["differ"]), ["FWD", "LAST"])

    def test_the_summary_names_uncommitted_code(self):
        _, summary = self.run_all("r1")
        self.assertIn("1 file chưa commit", summary["commits"][0])
        subprocess.run(["git", "-C", str(self.dir), "add", "app"], check=True)
        subprocess.run(["git", "-C", str(self.dir), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", "x"], check=True)
        _, summary = self.run_all("r2")
        self.assertRegex(summary["commits"][0], r"^app [0-9a-f]{7,}$")

    def test_a_dev_server_run_is_never_conclusive(self):
        page = b'<script type="module" src="/@vite/client"></script>'
        with mock.patch.object(Ok, "body", page):
            done, summary = self.run_all("r1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((summary["complete"], summary["devServer"], summary["conclusive"]), (True, True, False))
        self.assertIn("bản build production", done.stdout)

    def plan(self, **changes):
        """A module that passes every gate up to the freeze; `changes` replaces whole files or keys."""
        code = {"app/Old.java": "HttpSession s = request.getSession();\n", "app/Screen.tsx": "const [open, setOpen] = useState(false);\n", "app/main.tsx": "retry()\n", **changes.get("code", {})}
        for name, body in code.items():
            self.write(name, body)
        entry = lambda file, side, role, ids: {"file": file, "side": side, "role": role, "ids": ids, "lines": 1, "sha256": hashlib.sha256((self.dir / file).read_bytes()).hexdigest()}
        inventory = [entry("app/Old.java", "old", "own", ["E01"]), entry("app/Screen.tsx", "new", "own", ["N01"]), entry("app/main.tsx", "new", "startup", ["N02"])]
        self.write("inventory.json", json.dumps(changes.get("inventory", lambda x: x)(inventory)))
        both = {"text": "form is empty", "at": "app/x:1"}
        flows = {
            "flows": [{
                "id": "F01", "action": "press Back", "from": ["E01", "N01", "N02"],
                "steps": [{"id": "F01.1", "kind": "read", "old": both, "new": both, "verdict": "same"}],
                "cells": {"S01": {"old": "closed", "new": "open", "at": "app/Screen.tsx:1", "verdict": "differ"}},
                "still": {"ids": ["S02"], "why": "Back does not touch the session"},
            }],
            "states": [{"id": "S01", "name": "popup", "at": ["app/Screen.tsx:1"]}, {"id": "S02", "name": "session", "at": ["app/Old.java:1"]}],
        }
        changes.get("flows", lambda x: None)(flows)
        self.write("flows.json", json.dumps(flows))
        self.write("cr.txt", changes.get("source", "1. label\n2. other table\n"))
        rows = [{"code": "CR-1", "applies": True, "source": "cr.txt:1"}, {"code": "CR-2", "applies": False, "source": "cr.txt:2", "why": "screen does not read it"}]
        self.write("cr.json", json.dumps({"sources": [{"file": "cr.txt", "item": r"^(\d+)\.", "prefix": "CR-"}], "rows": changes.get("rows", rows)}))
        self.write("platform.json", json.dumps(changes.get("platform", [{"id": "PL1", "rule": "Back changes the page", "verdict": "differ", "source": "run p1"}])))
        config = CONFIG % self.server.server_port
        extra = "own: ['app/Old.java', 'app/Screen.tsx'], startup: ['app/main.tsx'], platform: './platform.json',"
        self.write("parity.config.mjs", config.replace("name: 'FAKE',", f"name: 'FAKE', {extra} {changes.get('config', '')}"))
        self.cases(changes.get("cases", [case("A", ["set", "f", "x"], ids=["F01.S01"])]))

    def gate(self, *args):
        return self.node("check-flows.mjs", self.dir, *args)

    def assertGap(self, line, *args, **changes):
        self.plan(**changes)
        done = self.gate(*args)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(line, done.stdout)

    def test_a_complete_module_freezes_and_then_passes(self):
        self.plan()
        before = self.gate()
        self.assertEqual(before.returncode, 1, before.stderr)
        self.assertIn("chưa đóng băng", before.stdout)
        frozen = self.gate("--freeze")
        self.assertEqual(frozen.returncode, 0, frozen.stdout + frozen.stderr)
        after = self.gate()
        self.assertEqual(after.returncode, 0, after.stdout + after.stderr)
        self.assertIn("đã trả lời 2/2 ô (1 ô ghi không đổi)", after.stdout)
        self.assertNotEqual(self.gate("--freeze").returncode, 0)

    def test_every_cr_item_needs_its_own_row(self):
        self.assertGap("mục CR chưa có dòng: CR-3", source="1. a\n2. b\n3. forgotten\n")
        self.assertGap("CR không áp mà thiếu lý do (why): CR-2", rows=[{"code": "CR-1", "applies": True, "source": "x"}, {"code": "CR-2", "applies": False, "source": "x"}])
        self.assertGap("nguồn CR không tìm thấy mục nào: cr.txt", source="no items\n", rows=[])

    def test_the_first_open_gate_stops_the_later_ones(self):
        self.plan(source="1. a\n2. b\n3. c\n")
        self.assertNotIn("cổng read", self.gate().stdout)

    def test_reading_covers_own_files_and_startup_files(self):
        self.assertGap("cấu hình tự chạy chưa đọc: app/main.tsx", inventory=lambda files: files[:2])
        self.assertGap("file riêng chưa đọc: app/Screen.tsx", inventory=lambda files: [files[0], files[2]])
        self.assertGap("cấu hình tự chạy chưa có ID: app/main.tsx", inventory=lambda files: [*files[:2], {**files[2], "ids": []}])
        self.assertGap("file đã đổi sau khi đọc: app/main.tsx", inventory=lambda files: [*files[:2], {**files[2], "sha256": "0"}])
        self.assertGap("file chung chưa ghi hàm đã đọc (parts): app/a.txt", inventory=lambda files: [*files, {**files[1], "file": "app/a.txt", "role": "shared"}])

    def test_every_step_is_paired_and_new_branches_are_not_skipped(self):
        self.assertGap("bước chưa ghép cặp mà ghi same: F01.1", flows=lambda m: m["flows"][0]["steps"][0].update(old=None))
        def skip_new(m):
            m["flows"][0]["from"].remove("N02")
            m["skipped"] = {"N02": "not reached"}
        self.assertGap("nhánh của hệ mới không được bỏ qua: N02", flows=skip_new)

    def test_every_cell_of_the_state_table_is_answered(self):
        self.assertGap("ô chưa trả lời: F01.S02", flows=lambda m: m["flows"][0].pop("still"))
        self.assertGap("ô ghi same mà hai giá trị khác nhau: F01.S01", flows=lambda m: m["flows"][0]["cells"]["S01"].update(verdict="same"))
        self.assertGap("chỗ giữ dữ liệu chưa khai: app/Screen.tsx:2", code={"app/Screen.tsx": "const [open, setOpen] = useState(false);\nconst typed = useRef<string>('');\n"})

    def test_a_platform_cell_needs_a_measured_rule_and_no_case(self):
        rule = lambda name: lambda m: m["flows"][0]["cells"].update(S01={"platform": name})
        self.assertGap("luật nền không có trong platform.json: F01.S01", flows=rule("PL9"))
        self.assertGap("luật nền chưa có kết quả: PL1", platform=[{"id": "PL1", "verdict": "unknown"}])
        self.plan(flows=rule("PL1"), cases=[case("A", ids=["F01.1"])])
        self.assertEqual(self.gate("--freeze").returncode, 0)

    def test_cases_wait_for_the_comparison_and_cover_it(self):
        self.assertGap("có case trước khi so xong hai hệ: A", "--stage", "compare", flows=lambda m: m["flows"][0].pop("still"))
        self.assertGap("khác hoặc chưa rõ mà chưa có case: F01.S01", cases=[case("A", ids=["F01.1"])])
        self.assertGap("case không gắn ID: B", cases=[case("A", ids=["F01.S01"]), case("B")])
        self.assertGap("case trỏ tới ID không tồn tại: F99", cases=[case("A", ids=["F01.S01", "F99"])])
        same = lambda m: m["flows"][0]["cells"]["S01"].update(new="closed", verdict="same")
        self.assertGap("flow chưa có case chạy thật: F01", flows=same, cases=[case("A", ids=["E01"])])

    def test_a_frozen_set_only_grows_for_a_stated_reason(self):
        self.plan()
        self.gate("--freeze")
        kept = case("A", ids=["F01.S01"])
        self.cases([kept, case("B", ids=["F01.S01"])])
        self.assertIn("source }: B", self.gate().stdout)
        self.cases([kept, case("B", ids=["F01.S01"], added={"kind": "bug", "source": "#123"})])
        done = self.gate()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.cases([case("B", ids=["F01.S01"], added={"kind": "bug", "source": "#123"})])
        self.assertIn("case đã đóng băng bị bỏ: A", self.gate().stdout)

    def test_the_run_is_checked_against_cr_causes_and_severity(self):
        self.plan()
        self.gate("--freeze")
        self.run_all("r1")
        done = self.gate("--run", "r1")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("CR có áp mà không thấy khác, nghi chưa làm: CR-1", done.stdout)
        self.assertIn("lệch chưa có nguyên nhân: A", done.stdout)
        cause = "causes: [{ key: 'K', title: 't', effect: 'e', cases: ['A']%s }],"
        self.plan(config=cause % "", cases=[case("A", ["set", "f", "x"], ids=["F01.S01"])])
        self.assertIn("nguyên nhân thiếu severity hoặc proof: K", self.gate("--run", "r1").stdout)
        rows = [{"code": "CR-1", "applies": True, "source": "x", "noDiff": "legacy already did it, a:1"}, {"code": "CR-2", "applies": False, "source": "x", "why": "w"}]
        self.plan(config=cause % ", severity: 'result', proof: 'r1 A'", rows=rows)
        done = self.gate("--run", "r1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_platform_cause_is_not_counted_against_the_screen(self):
        self.plan(config="causes: [{ key: 'K', title: 't', effect: 'e', cases: ['A'], platform: 'PL1' }],")
        self.run_all("r1")
        done = self.node("report-html.mjs", self.dir, "r1", self.dir / "r.html")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('{"platform":1}', done.stdout)


if __name__ == "__main__":
    unittest.main()
