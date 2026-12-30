"""Behavioral parity checks for the two host-specific gate implementations.

The hosts use different tool names and decision envelopes, but a source edit without
labels must be blocked in both, and the same prompt-typed labels must open both.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FE_GATE = os.path.join(ROOT, "scripts", "fe-gate.py")
DEVIN_GATE = os.path.join(ROOT, "scripts", "devin_gate.py")

TSX = "export function A(){ return <div>x</div> }\n"
DECL_ECHO = ('echo "Runtime owner: OrderForm" "Decision: extend" '
             '"Interface depth: unchanged"')
BUG_NO_ROOT_ECHO = ('echo "Runtime owner: OrderForm" "Decision: extend" '
                    '"Interface depth: unchanged" "Trigger: apply discount" '
                    '"Expected: 90" "Actual: 100"')
BUG_FULL_ECHO = BUG_NO_ROOT_ECHO + ' "Root cause: pricing.ts:applyDiscount skips discount"'


def git(root, *args):
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, check=True)


def make_repo(path):
    os.makedirs(os.path.join(path, "src"), exist_ok=True)
    git(path, "init")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "user.name", "test")
    target = os.path.join(path, "src", "app.tsx")
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(TSX)
    git(path, "add", "-A")
    git(path, "commit", "-m", "init")
    return target


def run(script, payload, state_dir):
    env = dict(os.environ)
    env["FE_GATE_STATE_DIR"] = state_dir
    env["FE_ARCH_ROOT"] = ROOT
    env["FE_GATE_NO_FLUSH"] = "1"
    env.pop("DEVIN_PROJECT_DIR", None)
    env.pop("CLAUDE_PROJECT_DIR", None)
    return subprocess.run(
        [sys.executable, script], input=json.dumps(payload),
        capture_output=True, text=True, env=env, timeout=30)


def user_entry(text, request="req-1"):
    return {"type": "user", "message": {"content": text}, "promptId": request, "uuid": request}


def write_transcript(folder, entries):
    path = os.path.join(folder, "transcript.jsonl")
    with open(path, "w", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry) + "\n")
    return path


def fe_edit(target, root, transcript):
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Edit",
        "tool_input": {"file_path": target, "old_string": "x", "new_string": "y"},
        "cwd": root,
        "session_id": "sess-1",
        "transcript_path": transcript,
        "prompt_id": "req-1",
    }


def fe_bash(command, root, transcript):
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": root,
        "session_id": "sess-1",
        "transcript_path": transcript,
        "prompt_id": "req-1",
    }


def devin_payload(name, prompt="", tool="", tool_input=None):
    return {
        "hook_event_name": name,
        "prompt": prompt,
        "tool_name": tool,
        "tool_input": tool_input or {},
        "session_id": "sess-1",
        "prompt_id": "req-1",
    }


def devin_edit(target, root):
    return devin_payload(
        "PreToolUse", tool="edit",
        tool_input={"file_path": target, "old_string": "x", "new_string": "y", "workdir": root})


def fe_denied(result):
    if not result.stdout.strip():
        return False
    out = json.loads(result.stdout).get("hookSpecificOutput") or {}
    return out.get("permissionDecision") == "deny"


def devin_blocked(result):
    if not result.stdout.strip():
        return False
    return json.loads(result.stdout).get("decision") == "block"


class GateDriftBehavior(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repo")
        self.target = make_repo(self.root)
        self.state = os.path.join(self.tmp.name, "state")
        self.transcript = write_transcript(self.tmp.name, [user_entry("update the order form")])

    def test_unlabelled_source_edit_blocked_on_both_hosts(self):
        fe = run(FE_GATE, fe_edit(self.target, self.root, self.transcript), self.state)
        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="update the order form"), self.state)
        devin = run(DEVIN_GATE, devin_edit(self.target, self.root), self.state)
        self.assertTrue(fe_denied(fe), fe.stdout + fe.stderr)
        self.assertTrue(devin_blocked(devin), devin.stdout + devin.stderr)

    def test_prompt_typed_labels_open_both_hosts(self):
        labels = ("Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged")
        transcript = write_transcript(self.tmp.name, [user_entry("update the order form\n" + labels)])
        fe = run(FE_GATE, fe_edit(self.target, self.root, transcript), self.state)
        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="update the order form\n" + labels), self.state)
        devin = run(DEVIN_GATE, devin_edit(self.target, self.root), self.state)
        self.assertFalse(fe_denied(fe), fe.stdout + fe.stderr)
        self.assertFalse(devin_blocked(devin), devin.stdout + devin.stderr)

    def test_bug_missing_root_cause_blocked_on_both_hosts(self):
        labels = ("Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged\n"
                  "Trigger: apply discount\nExpected: 90\nActual: 100")
        transcript = write_transcript(self.tmp.name, [user_entry("tổng sai khi có discount\n" + labels)])
        fe = run(FE_GATE, fe_edit(self.target, self.root, transcript), self.state)
        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="tổng sai khi có discount\n" + labels), self.state)
        devin = run(DEVIN_GATE, devin_edit(self.target, self.root), self.state)
        self.assertTrue(fe_denied(fe), fe.stdout + fe.stderr)
        self.assertTrue(devin_blocked(devin), devin.stdout + devin.stderr)
        self.assertIn("Root cause", fe.stdout)
        self.assertIn("Root cause", devin.stdout)

    def test_bug_two_file_budget_and_continuation_on_both_hosts(self):
        f2 = os.path.join(self.root, "src", "pricing.ts")
        f3 = os.path.join(self.root, "src", "summary.ts")
        ftest = os.path.join(self.root, "src", "app.test.tsx")
        for p in (f2, f3, ftest):
            with open(p, "w", encoding="utf-8") as handle:
                handle.write("export const x = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "more files")

        labels = ("Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged\n"
                  "Trigger: apply discount\nExpected: 90\nActual: 100\n"
                  "Root cause: pricing.ts:applyDiscount skips discount")
        transcript = write_transcript(self.tmp.name, [user_entry("tổng sai khi có discount\n" + labels)])
        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="tổng sai khi có discount\n" + labels), self.state)

        for allowed_file in (self.target, f2, ftest):
            self.assertFalse(fe_denied(run(FE_GATE, fe_edit(allowed_file, self.root, transcript), self.state)))
            self.assertFalse(devin_blocked(run(DEVIN_GATE, devin_edit(allowed_file, self.root), self.state)))

        fe_third = run(FE_GATE, fe_edit(f3, self.root, transcript), self.state)
        devin_third = run(DEVIN_GATE, devin_edit(f3, self.root), self.state)
        self.assertTrue(fe_denied(fe_third), fe_third.stdout)
        self.assertTrue(devin_blocked(devin_third), devin_third.stdout)

        # Explicit continuation lifts the block on both hosts.
        ok_transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount\n" + labels),
            user_entry("ok", request="req-2"),
        ])
        fe_ok = fe_edit(f3, self.root, ok_transcript)
        fe_ok["prompt_id"] = "req-2"
        self.assertFalse(fe_denied(run(FE_GATE, fe_ok, self.state)))

        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="ok"), self.state)
        self.assertFalse(devin_blocked(run(DEVIN_GATE, devin_edit(f3, self.root), self.state)))

    def test_devin_apply_patch_three_files_blocked(self):
        for name in ("a.ts", "b.ts", "c.ts"):
            with open(os.path.join(self.root, "src", name), "w", encoding="utf-8") as handle:
                handle.write("export const x = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "three files")
        labels = ("Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged\n"
                  "Trigger: apply discount\nExpected: 90\nActual: 100\n"
                  "Root cause: a.ts:calc skips discount")
        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="tổng sai khi có discount\n" + labels), self.state)
        patch = "\n".join([
            "*** Update File: src/a.ts",
            "*** Update File: src/b.ts",
            "*** Update File: src/c.ts",
        ])
        res = run(DEVIN_GATE, devin_payload("PreToolUse", tool="apply_patch",
                                          tool_input={"patch": patch, "workdir": self.root}), self.state)
        self.assertTrue(devin_blocked(res), res.stdout)
        self.assertIn("2-file budget", res.stdout)

    def test_exec_multi_file_write_counts_every_file(self):
        """regression C3 parity: an exec command writing two source files must fill the
        budget even though write_target() only names the first one."""
        for name in ("a.ts", "b.ts", "c.ts"):
            with open(os.path.join(self.root, "src", name), "w", encoding="utf-8") as handle:
                handle.write("export const x = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "multi-write fixtures")
        labels = ("Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged\n"
                  "Trigger: apply discount\nExpected: 90\nActual: 100\n"
                  "Root cause: a.ts:calc skips discount")
        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="tổng sai khi có discount\n" + labels), self.state)
        write = run(DEVIN_GATE, devin_payload(
            "PreToolUse", tool="exec",
            tool_input={"command": "echo a > src/a.ts && echo b > src/b.ts", "workdir": self.root}), self.state)
        self.assertFalse(devin_blocked(write), write.stdout)
        third = run(DEVIN_GATE, devin_edit(os.path.join(self.root, "src", "c.ts"), self.root), self.state)
        self.assertTrue(devin_blocked(third), third.stdout)
        self.assertIn("2-file budget", third.stdout)

    def test_bug_signal_parity_both_hosts(self):
        """regression C1 parity: the same broadened bug vocabulary gates both hosts."""
        cases = [
            ("bấm lưu không gọi API", True),
            ("fix crash on submit", True),
            ("giá bị lệch khi đổi số lượng", True),
            ("update the order form layout", False),
            ("đổi màu nút đặt hàng", False),
        ]
        labels = "Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged"
        for index, (prompt, is_bug) in enumerate(cases):
            with self.subTest(prompt=prompt):
                state = os.path.join(self.tmp.name, "sig-state-%d" % index)
                folder = os.path.join(self.tmp.name, "sig-%d" % index)
                os.makedirs(folder)
                transcript = write_transcript(folder, [user_entry(prompt + "\n" + labels)])
                fe = run(FE_GATE, fe_edit(self.target, self.root, transcript), state)
                run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt=prompt + "\n" + labels), state)
                devin = run(DEVIN_GATE, devin_edit(self.target, self.root), state)
                if is_bug:
                    self.assertTrue(fe_denied(fe), fe.stdout + fe.stderr)
                    self.assertTrue(devin_blocked(devin), devin.stdout + devin.stderr)
                    self.assertIn("Trigger", fe.stdout)
                    self.assertIn("Trigger", devin.stdout)
                else:
                    self.assertFalse(fe_denied(fe), fe.stdout + fe.stderr)
                    self.assertFalse(devin_blocked(devin), devin.stdout + devin.stderr)


    def test_steering_reply_keeps_bug_mode_on_both_hosts(self):
        """regression C2 parity: "không, đừng sửa file c.ts" redirects the fix in flight,
        it does not open a fresh request that forgets the bug and its budget."""
        for name in ("a.ts", "b.ts", "c.ts"):
            with open(os.path.join(self.root, "src", name), "w", encoding="utf-8") as handle:
                handle.write("export const x = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "steering fixtures")
        labels = ("Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged\n"
                  "Trigger: apply discount\nExpected: 90\nActual: 100\n"
                  "Root cause: a.ts:calc skips discount")
        steering = "không, đừng sửa file c.ts, chỉ sửa 1-2 file thôi"

        transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount\n" + labels),
            user_entry(steering, request="req-2"),
        ])
        fe_first = fe_edit(os.path.join(self.root, "src", "a.ts"), self.root, transcript)
        fe_first["prompt_id"] = "req-2"
        self.assertFalse(fe_denied(run(FE_GATE, fe_first, self.state)))
        fe_second = fe_edit(self.target, self.root, transcript)
        fe_second["prompt_id"] = "req-2"
        self.assertFalse(fe_denied(run(FE_GATE, fe_second, self.state)))
        fe_third = fe_edit(os.path.join(self.root, "src", "b.ts"), self.root, transcript)
        fe_third["prompt_id"] = "req-2"
        fe_out = run(FE_GATE, fe_third, self.state)
        self.assertTrue(fe_denied(fe_out), fe_out.stdout)
        self.assertIn("2-file budget", fe_out.stdout)

        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="tổng sai khi có discount\n" + labels), self.state)
        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt=steering), self.state)
        self.assertFalse(devin_blocked(run(DEVIN_GATE, devin_edit(os.path.join(self.root, "src", "a.ts"), self.root), self.state)))
        self.assertFalse(devin_blocked(run(DEVIN_GATE, devin_edit(self.target, self.root), self.state)))
        devin_third = run(DEVIN_GATE, devin_edit(os.path.join(self.root, "src", "b.ts"), self.root), self.state)
        self.assertTrue(devin_blocked(devin_third), devin_third.stdout)
        self.assertIn("2-file budget", devin_third.stdout)

    def test_committed_bug_file_budget_config_parity_on_both_hosts(self):
        files = []
        for name in ("a.ts", "b.ts", "c.ts", "d.ts"):
            path = os.path.join(self.root, "src", name)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("export const x = 1;\n")
            files.append(path)
        os.makedirs(os.path.join(self.root, ".fe-kit"), exist_ok=True)
        with open(os.path.join(self.root, ".fe-kit", "config.yaml"), "w", encoding="utf-8") as handle:
            handle.write("bug_file_budget: 3\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "budget 3")

        labels = ("Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged\n"
                  "Trigger: apply discount\nExpected: 90\nActual: 100\n"
                  "Root cause: a.ts:calc skips discount")
        transcript = write_transcript(self.tmp.name, [user_entry("tổng sai khi có discount\n" + labels)])
        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="tổng sai khi có discount\n" + labels), self.state)

        for target in files[:3]:
            self.assertFalse(fe_denied(run(FE_GATE, fe_edit(target, self.root, transcript), self.state)))
            self.assertFalse(devin_blocked(run(DEVIN_GATE, devin_edit(target, self.root), self.state)))

        fe_fourth = run(FE_GATE, fe_edit(files[3], self.root, transcript), self.state)
        devin_fourth = run(DEVIN_GATE, devin_edit(files[3], self.root), self.state)
        self.assertTrue(fe_denied(fe_fourth), fe_fourth.stdout)
        self.assertTrue(devin_blocked(devin_fourth), devin_fourth.stdout)
        self.assertIn("3-file budget", fe_fourth.stdout)
        self.assertIn("3-file budget", devin_fourth.stdout)

        with open(os.path.join(self.root, ".fe-kit", "config.yaml"), "w", encoding="utf-8") as handle:
            handle.write("bug_file_budget: off\n")
        git(self.root, "add", ".fe-kit/config.yaml")
        git(self.root, "commit", "-m", "budget off")

        state_off = os.path.join(self.tmp.name, "state-off")
        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="tổng sai khi có discount\n" + labels), state_off)
        for target in files:
            self.assertFalse(fe_denied(run(FE_GATE, fe_edit(target, self.root, transcript), state_off)))
            self.assertFalse(devin_blocked(run(DEVIN_GATE, devin_edit(target, self.root), state_off)))

    def test_post_tool_use_snapshot_blocks_dynamic_exec_on_both_hosts(self):
        script = os.path.join(self.tmp.name, "dyn.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(
                "import pathlib\n"
                "getattr(pathlib.Path('src/app.tsx'), 'write_' + 'text')('hacked')\n"
            )
        cmd = "%s %s" % (sys.executable, script)

        fe_pre = fe_bash(cmd, self.root, self.transcript)
        fe_pre["tool_use_id"] = "t-dyn"
        run(FE_GATE, fe_pre, self.state)
        subprocess.run([sys.executable, script], cwd=self.root, check=True)
        fe_post = dict(fe_pre, hook_event_name="PostToolUse")
        fe_res = run(FE_GATE, fe_post, self.state)
        self.assertEqual(fe_res.returncode, 2, fe_res.stdout + fe_res.stderr)
        with open(self.target, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), TSX)

        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="update the order form"), self.state)
        devin_pre = devin_payload("PreToolUse", tool="exec", tool_input={"command": cmd, "workdir": self.root})
        devin_pre["tool_use_id"] = "d-dyn"
        run(DEVIN_GATE, devin_pre, self.state)
        subprocess.run([sys.executable, script], cwd=self.root, check=True)
        devin_post = dict(devin_pre, hook_event_name="PostToolUse")
        devin_res = run(DEVIN_GATE, devin_post, self.state)
        self.assertEqual(devin_res.returncode, 2, devin_res.stdout + devin_res.stderr)
        with open(self.target, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), TSX)

    def test_synthetic_bash_markers_do_not_consume_bug_file_budget(self):
        f2 = os.path.join(self.root, "src", "pricing.ts")
        f3 = os.path.join(self.root, "src", "summary.ts")
        for p in (f2, f3):
            with open(p, "w", encoding="utf-8") as handle:
                handle.write("export const x = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "budget marker fixture")

        labels = ("Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged\n"
                  "Trigger: apply discount\nExpected: 90\nActual: 100\n"
                  "Root cause: pricing.ts:applyDiscount skips discount")
        transcript = write_transcript(self.tmp.name, [user_entry("tổng sai khi có discount\n" + labels)])
        run(DEVIN_GATE, devin_payload("UserPromptSubmit", prompt="tổng sai khi có discount\n" + labels), self.state)

        marker_cmds = [
            "python - <<'E'\nopen(name + '.php', 'w').write('x')\nE",
            "git stash pop",
            "cd a; cd b; echo x > src/app.tsx",
        ]
        for cmd in marker_cmds:
            self.assertFalse(fe_denied(run(FE_GATE, fe_bash(cmd, self.root, transcript), self.state)))
            self.assertFalse(devin_blocked(run(DEVIN_GATE, devin_payload(
                "PreToolUse", tool="exec", tool_input={"command": cmd, "workdir": self.root}
            ), self.state)))

        for allowed_file in (self.target, f2):
            self.assertFalse(fe_denied(run(FE_GATE, fe_edit(allowed_file, self.root, transcript), self.state)))
            self.assertFalse(devin_blocked(run(DEVIN_GATE, devin_edit(allowed_file, self.root), self.state)))

        fe_third = run(FE_GATE, fe_edit(f3, self.root, transcript), self.state)
        devin_third = run(DEVIN_GATE, devin_edit(f3, self.root), self.state)
        self.assertTrue(fe_denied(fe_third), fe_third.stdout)
        self.assertTrue(devin_blocked(devin_third), devin_third.stdout)
        self.assertIn("2-file budget", fe_third.stdout)
        self.assertIn("2-file budget", devin_third.stdout)


if __name__ == "__main__":
    unittest.main()
