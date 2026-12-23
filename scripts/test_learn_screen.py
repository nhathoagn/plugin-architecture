"""Tests for skills/learn-screen: required flows come from code, and the document gate rejects gaps."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "skills" / "learn-screen"
SCAN = SKILL / "scripts" / "flow_scan.py"
PROFILE = SKILL / "examples" / "rest-python.toml"
ROUTES = '''# @router.get("/dead")
@router.get("/orders")
def list_orders(db): return db.query(Order).all()
@router.post("/orders")
def create_order(body, db):
    if not body.lines: raise HTTPException(422, "ORDER_EMPTY")
    db.add(Order(**body.dict())); db.commit()
@celery.task(name="orders.expire")
def expire():
    db.execute("UPDATE orders SET status='x'")
'''
FLOWS = ["API:get /orders", "API:post /orders", "JOB:orders.expire", "IN:billing"]
SECTIONS = ["Kích hoạt", "Đầu vào", "Các bước", "Nhánh", "Ghi dữ liệu", "Sau khi xong", "Ảnh hưởng", "Bẫy"]
CITES = "routes.py:3, routes.py:6, routes.py:7, routes.py:10"


class LearnScreen(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.routes = self.repo / "app" / "orders" / "routes.py"
        for path, text in ((self.routes, ROUTES),
                           (self.repo / "app" / "billing" / "jobs.py", "from app.orders import create_order\n")):
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf-8")

    def scan(self, *args, profile=PROFILE):
        env = {**os.environ, "HOME": str(self.repo), "USERPROFILE": str(self.repo)}
        chosen = ["--profile", str(profile)] if profile else []
        done = subprocess.run([sys.executable, str(SCAN), str(self.repo), *args, *chosen],
                              capture_output=True, encoding="utf-8", env=env)
        return done.returncode, done.stdout + done.stderr

    def document(self):
        _, output = self.scan("orders")
        stamp = re.search(r"Dấu nguồn: `(\w+)`", output).group(1)
        body = "\n".join(f"**{name}:** {CITES}" for name in SECTIONS) + "\n**Kiểm chứng:** chỉ đọc code\n"
        flows = "\n".join(f"### F{n} [{code}] x\n{body}" for n, code in enumerate(FLOWS, 1))
        points = [line.split(" | ")[0] for line in output.splitlines() if line.count(" | ") >= 2]
        table = "\n".join(f"| `{point}` | F1, F2, F3, F4 |" for point in points)
        return (f"Dấu nguồn: `{stamp}`\n{flows}\n## Giải thích cặn kẽ\nF1, F2, F3, F4\n"
                f"## Bảng phủ\n| Điểm | Flow |\n|---|---|\n{table}\n")

    def check(self, text):
        doc = self.repo / "orders.md"
        doc.write_text(text, encoding="utf-8")
        return self.scan("orders", "--check", str(doc))

    def rejects(self, text, reason):
        code, output = self.check(text)
        self.assertEqual(code, 1, output)
        self.assertIn(reason, output)

    def test_every_entry_point_is_a_flow_and_commented_code_is_not(self):
        code, output = self.scan("orders")
        self.assertEqual(code, 0, output)
        self.assertEqual(sorted(re.findall(r"^\[([^]]+)\]", output, re.M)), sorted(FLOWS))

    def test_complete_document_passes(self):
        code, output = self.check(self.document())
        self.assertEqual(code, 0, output)

    def test_missing_flow_is_rejected(self):
        self.rejects(self.document().replace("[JOB:orders.expire]", "[+khac]"), "THIẾU FLOW")

    def test_citation_of_a_missing_line_is_rejected(self):
        self.rejects(self.document().replace("routes.py:3,", "routes.py:999,", 1), "TRÍCH SAI")

    def test_trap_without_evidence_is_rejected(self):
        self.rejects(self.document().replace(f"**Bẫy:** {CITES}", "**Bẫy:** abc"), "THIẾU BẰNG CHỨNG")

    def test_changed_source_makes_the_document_stale(self):
        text = self.document()
        self.routes.write_text(ROUTES + "# them\n", encoding="utf-8")
        self.rejects(text, "NGUỒN ĐÃ ĐỔI")

    def test_project_without_a_profile_stops(self):
        code, output = self.scan("orders", profile=None)
        self.assertEqual(code, 1, output)
        self.assertIn("Chưa có hồ sơ", output)


if __name__ == "__main__":
    unittest.main()
