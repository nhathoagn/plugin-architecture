import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import worktree_guard


def _git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


def _touch_with_age(path, content, age_seconds, now):
    with open(path, "wb") as handle:
        handle.write(content)
    mtime = now - age_seconds
    os.utime(path, (mtime, mtime))


class WorktreeGuardStorageTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.state_dir = os.path.join(self._tmp.name, "state")
        os.makedirs(self.state_dir, exist_ok=True)
        self._old_env = os.environ.get("FE_GATE_STATE_DIR")
        os.environ["FE_GATE_STATE_DIR"] = self.state_dir

    def tearDown(self):
        if self._old_env is None:
            os.environ.pop("FE_GATE_STATE_DIR", None)
        else:
            os.environ["FE_GATE_STATE_DIR"] = self._old_env
        self._tmp.cleanup()

    def test_prune_respects_1h_tmp_24h_snap_and_30d_state_ttls(self):
        now = time.time()
        old_tmp = os.path.join(self.state_dir, "snap-old.json.tmp")
        fresh_tmp = os.path.join(self.state_dir, "snap-fresh.json.tmp")
        old_snap = os.path.join(self.state_dir, "snap-old.json")
        fresh_snap = os.path.join(self.state_dir, "snap-fresh.json")
        old_state = os.path.join(self.state_dir, "agy-old.json")
        fresh_state = os.path.join(self.state_dir, "agy-fresh.json")
        old_lock = os.path.join(self.state_dir, "abc.json.lock")

        _touch_with_age(old_tmp, b"{}", worktree_guard.TMP_TTL_SECONDS + 60, now)
        _touch_with_age(fresh_tmp, b"{}", worktree_guard.TMP_TTL_SECONDS - 60, now)
        _touch_with_age(old_snap, b"{}", worktree_guard.SNAP_TTL_SECONDS + 60, now)
        _touch_with_age(fresh_snap, b"{}", worktree_guard.SNAP_TTL_SECONDS - 60, now)
        _touch_with_age(old_state, b"{}", worktree_guard.STATE_TTL_SECONDS + 60, now)
        _touch_with_age(fresh_state, b"{}", worktree_guard.STATE_TTL_SECONDS - 60, now)
        _touch_with_age(old_lock, b"", worktree_guard.STATE_TTL_SECONDS + 60, now)

        removed = worktree_guard.prune_state_dir(self.state_dir, now=now, force=True)

        self.assertEqual(removed, 4)
        self.assertFalse(os.path.exists(old_tmp))
        self.assertTrue(os.path.exists(fresh_tmp))
        self.assertFalse(os.path.exists(old_snap))
        self.assertTrue(os.path.exists(fresh_snap))
        self.assertFalse(os.path.exists(old_state))
        self.assertTrue(os.path.exists(fresh_state))
        self.assertFalse(os.path.exists(old_lock))

    def test_prune_evicts_oldest_snaps_when_over_size_cap(self):
        now = time.time()
        old_cap = worktree_guard.MAX_SNAP_DIR_BYTES
        worktree_guard.MAX_SNAP_DIR_BYTES = 100
        try:
            oldest = os.path.join(self.state_dir, "snap-1.json")
            middle = os.path.join(self.state_dir, "snap-2.json")
            newest = os.path.join(self.state_dir, "snap-3.json")
            _touch_with_age(oldest, b"a" * 60, 300, now)
            _touch_with_age(middle, b"b" * 60, 200, now)
            _touch_with_age(newest, b"c" * 60, 100, now)

            removed = worktree_guard.prune_state_dir(self.state_dir, now=now, force=True)

            self.assertEqual(removed, 2)
            self.assertFalse(os.path.exists(oldest))
            self.assertFalse(os.path.exists(middle))
            self.assertTrue(os.path.exists(newest))
        finally:
            worktree_guard.MAX_SNAP_DIR_BYTES = old_cap

    def test_capture_snapshot_writes_single_file_for_tool_id_and_filters_backups(self):
        repo = os.path.join(self._tmp.name, "repo")
        os.makedirs(repo, exist_ok=True)
        _git(repo, "init")
        _git(repo, "config", "user.email", "test@example.com")
        _git(repo, "config", "user.name", "Test")
        tracked = os.path.join(repo, "app.ts")
        with open(tracked, "w", encoding="utf-8") as handle:
            handle.write("export const a = 1;\n")
        _git(repo, "add", "app.ts")
        _git(repo, "commit", "-m", "init")

        with open(tracked, "w", encoding="utf-8") as handle:
            handle.write("export const a = 2;\n")
        with open(os.path.join(repo, "debug.log"), "w", encoding="utf-8") as handle:
            handle.write("x" * 1024)

        ok = worktree_guard.capture_snapshot(repo, repo, "sess-1", tool_id="call-42")
        self.assertTrue(ok)

        snap_files = [name for name in os.listdir(self.state_dir) if name.startswith("snap-")]
        self.assertEqual(len(snap_files), 1)
        with open(os.path.join(self.state_dir, snap_files[0]), encoding="utf-8") as handle:
            snap = json.load(handle)
        self.assertIn("app.ts", snap["backups"])
        self.assertNotIn("debug.log", snap["backups"])


if __name__ == "__main__":
    unittest.main()
