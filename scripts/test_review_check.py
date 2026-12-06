"""Tests for review_check.py: verdict/level consistency and the outside-diff warning."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_check


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


REPORT_HEAD = """# Kết quả review

## Kết luận

Sửa rồi hãy đưa. Một việc nên sửa trong lượt này.

## Việc cần sửa

`%s:1` đang sai. Nên sửa trong lượt này.

## Nguồn và độ phủ

Luật đã đọc: không có luật dự án
Cổng: chưa chạy (task không gửi kết quả)
Độ phủ: `a.ts` ✔
"""


class ImportContext(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write(self.root, "src/a.ts",
              'import { helper } from "./lib/helper.ts";\nexport const x = helper();\n')
        write(self.root, "src/lib/helper.ts", "export function helper() { return 1; }\n")
        write(self.root, "src/other.ts", "export const y = 2;\n")

    def tearDown(self):
        self.tmp.cleanup()

    def _check(self, report):
        return review_check.check(self.root, report, ["src/a.ts"])

    def test_imported_file_is_not_a_warning(self):
        errors, warnings = self._check(REPORT_HEAD % "src/lib/helper.ts")
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_unrelated_file_warns(self):
        errors, warnings = self._check(REPORT_HEAD % "src/other.ts")
        self.assertEqual(errors, [])
        self.assertTrue(any("outside the diff" in w for w in warnings))

    def test_missing_file_is_an_error(self):
        errors, _ = self._check(REPORT_HEAD % "src/ghost.ts")
        self.assertTrue(any("not in the repo" in e for e in errors))


class VerdictConsistency(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write(self.root, "a.ts", "const a = 1;\n")

    def tearDown(self):
        self.tmp.cleanup()

    def _report(self, verdict, body):
        return ("# Kết quả review\n\n## Kết luận\n\n%s\n\n## Việc cần sửa\n\n%s\n"
                "## Nguồn và độ phủ\n\nLuật đã đọc: x\nCổng: x\nĐộ phủ: `a.ts` ✔\n"
                % (verdict, body))

    def test_ship_with_open_blocker_fails(self):
        errors, _ = review_check.check(
            self.root, self._report("Đưa được.", "`a.ts:1` lỗi. Nên sửa trước."),
            ["a.ts"])
        self.assertTrue(any("Đưa được" in e for e in errors))

    def test_clean_verdict_passes(self):
        errors, _ = review_check.check(
            self.root, self._report("Đưa được. Không còn việc phải sửa.", ""),
            ["a.ts"])
        self.assertEqual(errors, [])


class SpaceInPathCoverage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.f1 = "src/my folder/order form.tsx"
        self.f2 = "src/order (v2)/item 1.tsx"
        self.f_missed = "src/my folder/missed file.tsx"
        for rel in (self.f1, self.f2, self.f_missed):
            write(self.root, rel, "export const x = 1;\n")

    def _report(self, coverage):
        return (
            "# Kết quả review\n\n## Kết luận\n\nĐưa được.\n\n## Việc cần sửa\n\n"
            "## Nguồn và độ phủ\n\n"
            "Luật đã đọc: không có luật dự án\n"
            "Cổng: chưa chạy\n"
            "Độ phủ: %s\n" % coverage
        )

    def test_backticked_folder_prefix_with_spaces_and_parens(self):
        errors, _ = review_check.check(
            self.root,
            self._report("`src/my folder/` ✔ · `src/order (v2)/` ✔"),
            [self.f1, self.f2],
        )
        self.assertEqual(errors, [])

    def test_unbackticked_bullet_folder_prefix_with_spaces(self):
        errors, _ = review_check.check(
            self.root,
            self._report("src/my folder/ ✔ · src/order (v2)/ ✔"),
            [self.f1, self.f2],
        )
        self.assertEqual(errors, [])

    def test_full_path_and_unique_basename_with_spaces(self):
        errors, _ = review_check.check(
            self.root,
            self._report("`src/my folder/order form.tsx` ✔ · `item 1.tsx` ✔"),
            [self.f1, self.f2],
        )
        self.assertEqual(errors, [])

    def test_uncovered_file_with_spaces_still_errors(self):
        errors, _ = review_check.check(
            self.root,
            self._report("`src/my folder/order form.tsx` ✔"),
            [self.f1, self.f_missed],
        )
        self.assertTrue(any("missed file.tsx" in e for e in errors), errors)


class RenamedFileHandling(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repo")
        os.makedirs(os.path.join(self.root, "src", "old"), exist_ok=True)
        self._git("init")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "Test")
        write(self.root, "src/old/form.tsx", "export function Form() {\n  const a = 1;\n  return a;\n}\n")
        self._git("add", "-A")
        self._git("commit", "-m", "init")
        os.makedirs(os.path.join(self.root, "src", "new"), exist_ok=True)
        self._git("mv", "src/old/form.tsx", "src/new/form.tsx")
        write(self.root, "src/new/form.tsx", "export function Form() {\n  const a = 2;\n  return a;\n}\n")
        self._git("add", "-A")
        self._git("commit", "-m", "rename form")

    def _git(self, *args):
        import subprocess
        return subprocess.run(
            ["git", "-C", self.root] + list(args),
            capture_output=True, text=True, check=True,
        )

    def test_changed_and_renamed_files_track_both_paths(self):
        import project_config
        changed = project_config.changed_files(self.root, diff="HEAD~1..HEAD")
        self.assertIn("src/old/form.tsx", changed)
        self.assertIn("src/new/form.tsx", changed)
        renames = project_config.renamed_files(self.root, diff="HEAD~1..HEAD")
        self.assertEqual(renames, {"src/old/form.tsx": "src/new/form.tsx"})

    def test_report_citing_old_path_and_basename_passes(self):
        report_old = (
            "# Kết quả review\n\n## Kết luận\n\nSửa rồi hãy đưa.\n\n"
            "## Việc cần sửa\n\n`src/old/form.tsx:1` logic cũ. Nên sửa trong lượt này.\n\n"
            "## Nguồn và độ phủ\n\nLuật đã đọc: không có luật dự án\n"
            "Cổng: chưa chạy\nĐộ phủ: `form.tsx` ✔\n"
        )
        report_path = os.path.join(self.tmp.name, "r1.md")
        with open(report_path, "w", encoding="utf-8") as handle:
            handle.write(report_old)
        code = review_check.main([
            "--root", self.root, "--report", report_path,
            "--diff", "HEAD~1..HEAD",
        ])
        self.assertEqual(code, 0)

        code_pkg = review_check.main([
            "--root", self.root, "--report", report_path,
            "--diff", "HEAD~1..HEAD", "--files", "src/new/form.tsx",
        ])
        self.assertEqual(code_pkg, 0)

        report_base = (
            "# Kết quả review\n\n## Kết luận\n\nSửa rồi hãy đưa.\n\n"
            "## Việc cần sửa\n\n`form.tsx:1` sửa lại. Nên sửa trong lượt này.\n\n"
            "## Nguồn và độ phủ\n\nLuật đã đọc: không có luật dự án\n"
            "Cổng: chưa chạy\nĐộ phủ: `form.tsx` ✔\n"
        )
        errors, warnings = review_check.check(
            self.root, report_base, ["src/old/form.tsx", "src/new/form.tsx"],
            diff="HEAD~1..HEAD",
        )
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])


class LocalOverrideSupport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.overrides = os.path.join(self.tmp.name, "overrides")
        os.makedirs(self.overrides, exist_ok=True)
        self._old_env = os.environ.get("FE_KIT_OVERRIDES_DIR")
        os.environ["FE_KIT_OVERRIDES_DIR"] = self.overrides
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        if self._old_env is None:
            os.environ.pop("FE_KIT_OVERRIDES_DIR", None)
        else:
            os.environ["FE_KIT_OVERRIDES_DIR"] = self._old_env

    def test_resolve_includes_local_override_with_and_without_config(self):
        import project_config
        repo = os.path.join(self.tmp.name, "sample-repo")
        write(repo, "src/a.ts", "export const a = 1;\n")
        override = os.path.join(self.overrides, "sample-repo.md")
        with open(override, "w", encoding="utf-8") as handle:
            handle.write("# Overrides\n\n- Keep legacy spacing.\n- Exception A.\n- Exception B.\n")

        for mode in ("review", "author"):
            res = project_config.resolve(repo, ["src/a.ts"], mode)
            self.assertIn(
                {"path": override.replace("\\", "/"), "why": "local override"},
                res["read"],
            )

        write(repo, ".fe-kit/config.yaml", "version: 1\n")
        res_cfg = project_config.resolve(repo, ["src/a.ts"], "review")
        self.assertIn(
            {"path": override.replace("\\", "/"), "why": "local override"},
            res_cfg["read"],
        )

        report = (
            "# Kết quả review\n\n## Kết luận\n\nSửa rồi hãy đưa.\n\n"
            "## Việc cần sửa\n\n`src/a.ts:1` theo `sample-repo.md:3` cần giữ lại. Nên sửa trong lượt này.\n\n"
            "## Nguồn và độ phủ\n\nLuật đã đọc: sample-repo.md\n"
            "Cổng: chưa chạy\nĐộ phủ: `src/a.ts` ✔\n"
        )
        errors, warnings = review_check.check(repo, report, ["src/a.ts"])
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_worktree_remote_origin_resolves_override(self):
        import project_config
        import subprocess
        wt = os.path.join(self.tmp.name, "wt-1")
        write(wt, "src/a.ts", "export const a = 1;\n")
        subprocess.run(["git", "-C", wt, "init"], capture_output=True, check=True)
        subprocess.run(
            ["git", "-C", wt, "remote", "add", "origin", "https://example.com/org/alpha-app.git"],
            capture_output=True, check=True,
        )
        override = os.path.join(self.overrides, "alpha-app.md")
        with open(override, "w", encoding="utf-8") as handle:
            handle.write("# Alpha Overrides\n- Rule 1\n")
        res = project_config.resolve(wt, ["src/a.ts"], "review")
        self.assertIn(
            {"path": override.replace("\\", "/"), "why": "local override"},
            res["read"],
        )


if __name__ == "__main__":
    unittest.main()
