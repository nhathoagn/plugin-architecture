"""Tests for skills/legacy-parity-check/scripts: scope, locks, stop, resume, and reuse of legacy results."""
import json
import os
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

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
    def do_GET(self):
        self.send_response(200)
        self.end_headers()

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


if __name__ == "__main__":
    unittest.main()
