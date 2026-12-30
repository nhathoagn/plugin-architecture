"""Behavioral tests for scripts/agy_gate.py (Antigravity hook adapter)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGY_GATE = os.path.join(ROOT, "scripts", "agy_gate.py")

TSX = 'export function A() {\n  const label = "Save";\n  return <button>{label}</button>;\n}\n'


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


def run_agy(payload, state_dir):
    env = dict(os.environ)
    env["FE_GATE_STATE_DIR"] = state_dir
    env["FE_ARCH_ROOT"] = ROOT
    env["FE_GATE_NO_FLUSH"] = "1"
    return subprocess.run(
        [sys.executable, AGY_GATE],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )


def pre_invocation(prompt, root, session_id="conv-1"):
    return {
        "hookEventName": "PreInvocation",
        "conversationId": session_id,
        "lastUserInput": prompt,
        "workspacePaths": [root],
        "cwd": root,
    }


def edit_file_call(target, root, old="Save", new="Lưu", edits=None, session_id="conv-1", prompt=""):
    args = {"Path": target}
    if edits is not None:
        args["Edits"] = edits
    else:
        args["Target"] = old
        args["Replacement"] = new
    return {
        "hookEventName": "PreToolUse",
        "conversationId": session_id,
        "lastUserInput": prompt,
        "workspacePaths": [root],
        "cwd": root,
        "toolCall": {"id": "toolu_1", "name": "edit_file", "args": args},
    }


def run_command_call(command, root, session_id="conv-1", prompt=""):
    return {
        "hookEventName": "PreToolUse",
        "conversationId": session_id,
        "lastUserInput": prompt,
        "workspacePaths": [root],
        "cwd": root,
        "toolCall": {"id": "toolu_2", "name": "run_command", "args": {"CommandLine": command}},
    }


def out_json(result):
    text = result.stdout.strip()
    return json.loads(text) if text else {}


class AgyGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repo")
        self.target = make_repo(self.root)
        self.state = os.path.join(self.tmp.name, "state")

    def test_unlabelled_edit_file_denied(self):
        run_agy(pre_invocation("update the order form component", self.root), self.state)
        res = run_agy(edit_file_call(self.target, self.root, old="return <button>{label}</button>;", new="return <a href='/x'>{label}</a>;"), self.state)
        data = out_json(res)
        self.assertEqual(data.get("decision"), "deny", res.stdout + res.stderr)

    def test_prompt_typed_labels_open_edit_file_and_repeat_pre_invocation_is_noop(self):
        prompt = "implement the order form component\nRuntime owner: OrderForm\nDecision: extend\nInterface depth: unchanged"
        first = out_json(run_agy(pre_invocation(prompt, self.root), self.state))
        self.assertIn("injectSteps", first)

        second = out_json(run_agy(pre_invocation(prompt, self.root), self.state))
        self.assertEqual(second, {})

        edit_res = out_json(run_agy(
            edit_file_call(self.target, self.root, old="return <button>{label}</button>;", new="return <a href='/x'>{label}</a>;", prompt=prompt),
            self.state,
        ))
        self.assertEqual(edit_res.get("decision"), "allow")

    def test_run_command_echo_saves_labels_and_opens_edit_file(self):
        run_agy(pre_invocation("update the order form component", self.root), self.state)
        cmd = 'echo "Runtime owner: OrderForm" "Decision: extend" "Interface depth: unchanged"'
        echo_res = out_json(run_agy(run_command_call(cmd, self.root), self.state))
        self.assertEqual(echo_res.get("decision"), "allow")

        edit_res = out_json(run_agy(
            edit_file_call(self.target, self.root, old="return <button>{label}</button>;", new="return <a href='/x'>{label}</a>;"),
            self.state,
        ))
        self.assertEqual(edit_res.get("decision"), "allow")

    def test_bug_flow_root_cause_budget_and_continuation(self):
        f2 = os.path.join(self.root, "src", "pricing.ts")
        f3 = os.path.join(self.root, "src", "summary.ts")
        for path in (f2, f3):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("export const x = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "more files")

        missing_rc = (
            "tổng sai khi có discount\n"
            "Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged\n"
            "Trigger: apply discount\nExpected: 90\nActual: 100"
        )
        run_agy(pre_invocation(missing_rc, self.root), self.state)
        denied = out_json(run_agy(
            edit_file_call(self.target, self.root, old="return <button>{label}</button>;", new="return <a href='/x'>{label}</a>;", prompt=missing_rc),
            self.state,
        ))
        self.assertEqual(denied.get("decision"), "deny")
        self.assertIn("Root cause", denied.get("reason", ""))

        full_bug = missing_rc + "\nRoot cause: pricing.ts:applyDiscount skips discount"
        run_agy(pre_invocation(full_bug, self.root), self.state)
        self.assertEqual(out_json(run_agy(
            edit_file_call(self.target, self.root, old="return <button>{label}</button>;", new="return <a href='/x'>{label}</a>;", prompt=full_bug),
            self.state,
        )).get("decision"), "allow")
        self.assertEqual(out_json(run_agy(
            edit_file_call(f2, self.root, old="x = 1", new="x = 2", prompt=full_bug),
            self.state,
        )).get("decision"), "allow")

        third_denied = out_json(run_agy(
            edit_file_call(f3, self.root, old="x = 1", new="x = 2", prompt=full_bug),
            self.state,
        ))
        self.assertEqual(third_denied.get("decision"), "deny")
        self.assertIn("2-file budget", third_denied.get("reason", ""))

        run_agy(pre_invocation("ok", self.root), self.state)
        third_ok = out_json(run_agy(
            edit_file_call(f3, self.root, old="x = 1", new="x = 2", prompt="ok"),
            self.state,
        ))
        self.assertEqual(third_ok.get("decision"), "allow")

    def test_wording_exempt_for_target_and_edits_list(self):
        run_agy(pre_invocation("tweak button text", self.root), self.state)
        single_ok = out_json(run_agy(
            edit_file_call(self.target, self.root, old='const label = "Save";', new='const label = "Lưu";'),
            self.state,
        ))
        self.assertEqual(single_ok.get("decision"), "allow")

        edits_ok = out_json(run_agy(
            edit_file_call(
                self.target,
                self.root,
                edits=[{"Target": 'const label = "Save";', "Replacement": 'const label = "Lưu";'}],
            ),
            self.state,
        ))
        self.assertEqual(edits_ok.get("decision"), "allow")

        edits_code_denied = out_json(run_agy(
            edit_file_call(
                self.target,
                self.root,
                edits=[
                    {"Target": 'const label = "Save";', "Replacement": 'const label = "Lưu";'},
                    {"Target": "return <button>{label}</button>;", "Replacement": "return <a href='/x'>{label}</a>;"},
                ],
            ),
            self.state,
        ))
        self.assertEqual(edits_code_denied.get("decision"), "deny")

    def test_git_commit_allowed_with_staged_source(self):
        with open(self.target, "w", encoding="utf-8") as handle:
            handle.write("export function A() { return <button>Hi</button>; }\n")
        git(self.root, "add", "src/app.tsx")
        res = out_json(run_agy(run_command_call('git commit -m "update"', self.root), self.state))
        self.assertEqual(res.get("decision"), "allow")

    def test_post_tool_use_snapshot_blocks_dynamic_run_command(self):
        script = os.path.join(self.tmp.name, "dyn_agy.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(
                "import pathlib\n"
                "getattr(pathlib.Path('src/app.tsx'), 'write_' + 'text')('hacked')\n"
            )
        cmd = "%s %s" % (sys.executable, script)
        run_agy(pre_invocation("update the order form component", self.root), self.state)
        pre_res = out_json(run_agy(run_command_call(cmd, self.root), self.state))
        self.assertEqual(pre_res.get("decision"), "allow")
        subprocess.run([sys.executable, script], cwd=self.root, check=True)
        post_payload = run_command_call(cmd, self.root)
        post_payload["hookEventName"] = "PostToolUse"
        post_res = out_json(run_agy(post_payload, self.state))
        self.assertIn("Runtime owner", post_res.get("overwriteResult", ""))
        with open(self.target, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), TSX)


    def test_hooks_json_shell_wrapper_executes(self):
        cfg_dir = os.path.join(self.root, ".fe-kit")
        os.makedirs(cfg_dir, exist_ok=True)
        with open(os.path.join(cfg_dir, "config.yaml"), "w", encoding="utf-8") as handle:
            handle.write('rules:\n  - glob: "src/**"\n    read: [AGENTS.md]\n')
        with open(os.path.join(self.root, "AGENTS.md"), "w", encoding="utf-8") as handle:
            handle.write("# House rules\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "add fe-kit config")

        with open(os.path.join(ROOT, "hooks.json"), encoding="utf-8") as handle:
            hooks_cfg = json.load(handle)
        gate_cfg = hooks_cfg["fe-kit-gate"]
        pre_inv_cmd = gate_cfg["PreInvocation"][0]["command"]
        pre_tool_cmd = gate_cfg["PreToolUse"][0]["hooks"][0]["command"]

        env = dict(os.environ)
        env["FE_GATE_STATE_DIR"] = self.state
        env["FE_GATE_NO_FLUSH"] = "1"
        env.pop("FE_ARCH_ROOT", None)

        inv_res = subprocess.run(
            ["sh", "-c", pre_inv_cmd],
            cwd=ROOT,
            input=json.dumps(pre_invocation("fix bug in src/app.tsx", self.root, session_id="conv-sh")),
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        self.assertEqual(inv_res.returncode, 0, inv_res.stderr)
        inv_data = out_json(inv_res)
        self.assertIn("injectSteps", inv_data)
        self.assertIn("python3", inv_data["injectSteps"][0]["systemMessage"]["systemMessage"])

        tool_res = subprocess.run(
            ["sh", "-c", pre_tool_cmd],
            cwd=ROOT,
            input=json.dumps(
                edit_file_call(
                    self.target,
                    self.root,
                    old="return <button>{label}</button>;",
                    new="return <a href='/x'>{label}</a>;",
                    session_id="conv-sh",
                )
            ),
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        self.assertEqual(tool_res.returncode, 0, tool_res.stderr)
        self.assertEqual(out_json(tool_res).get("decision"), "deny")

    def test_synthetic_run_command_markers_do_not_consume_bug_budget(self):
        f2 = os.path.join(self.root, "src", "pricing.ts")
        f3 = os.path.join(self.root, "src", "summary.ts")
        for p in (f2, f3):
            with open(p, "w", encoding="utf-8") as handle:
                handle.write("export const x = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "agy marker budget")

        labels = (
            "Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged\n"
            "Trigger: apply discount\nExpected: 90\nActual: 100\n"
            "Root cause: pricing.ts:applyDiscount skips discount"
        )
        run_agy(pre_invocation("tổng sai khi có discount\n" + labels, self.root, session_id="conv-marker"), self.state)

        for cmd in (
            "python - <<'E'\nopen(name + '.php', 'w').write('x')\nE",
            "git stash pop",
            "cd a; cd b; echo x > src/app.tsx",
        ):
            res = out_json(run_agy(run_command_call(cmd, self.root, session_id="conv-marker"), self.state))
            self.assertEqual(res.get("decision"), "allow", res)

        for allowed_file in (self.target, f2):
            res = out_json(run_agy(
                edit_file_call(allowed_file, self.root, old="const x = 1", new="const x = 2", session_id="conv-marker"),
                self.state,
            ))
            self.assertEqual(res.get("decision"), "allow", res)

        third = out_json(run_agy(
            edit_file_call(f3, self.root, old="const x = 1", new="const x = 2", session_id="conv-marker"),
            self.state,
        ))
        self.assertEqual(third.get("decision"), "deny", third)
        self.assertIn("2-file budget", third.get("reason", ""))


if __name__ == "__main__":
    unittest.main()
