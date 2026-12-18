"""Tests for fe-gate.py: payload-level characterization of the edit label gate and the
pre-commit handoff gate. The script executes at import time, so each test feeds it a JSON
payload on stdin and reads the JSON decision on stdout.

REGRESSION classes below name the bug they pin down (A3a, A3b, A3c, B6, A4); they fail on
purpose until the fix wave lands.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

GATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fe-gate.py")
HANDOFF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "handoff.py")
PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DECL_ECHO = 'echo "Runtime owner: OrderForm" "Decision: extend" "Interface depth: unchanged"'
BUG_DECL_NO_ROOT_CAUSE = ('echo "Runtime owner: OrderForm" "Decision: extend" '
                          '"Interface depth: unchanged" "Trigger: apply discount" '
                          '"Expected: 90" "Actual: 100"')
BUG_DECL_ECHO = (BUG_DECL_NO_ROOT_CAUSE +
                 ' "Root cause: pricing.ts:applyDiscount skips discount"')

TSX_SOURCE = (
    "export function OrderForm() {\n"
    "  const submit = () => {};\n"
    "  return (\n"
    "    <form onSubmit={submit}>\n"
    "      <button type=\"submit\">Place your order</button>\n"
    "    </form>\n"
    "  );\n"
    "}\n"
)


def write_file(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def git(root, *args):
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, check=True)


def make_repo(path):
    """A real repo with one committed file, so gate_scope sees product code."""
    os.makedirs(path, exist_ok=True)
    git(path, "init")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "user.name", "test")
    write_file(path, "src/app.tsx", TSX_SOURCE)
    git(path, "add", "-A")
    git(path, "commit", "-m", "init")
    return path


def stage_source(root, rel="app.ts"):
    path = write_file(root, rel, "export const value = 1;\n")
    git(root, "add", rel)
    return path


def user_entry(text, request="req-1"):
    return {"type": "user", "message": {"content": text}, "promptId": request, "uuid": request}


def assistant_text(text, request="req-1"):
    return {
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": text}]},
        "promptId": request,
        "uuid": request + "-a",
    }


def assistant_echo(command, tool_id="t1", request="req-1"):
    return {
        "type": "assistant",
        "message": {
            "content": [{
                "type": "tool_use", "name": "Bash", "id": tool_id,
                "input": {"command": command},
            }]
        },
        "promptId": request,
        "uuid": request + "-a",
    }


def tool_result(tool_id="t1", is_error=False, request="req-1"):
    return {
        "type": "user",
        "message": {
            "content": [{
                "type": "tool_result", "tool_use_id": tool_id,
                "content": "ok", "is_error": is_error,
            }]
        },
        "promptId": request,
        "uuid": request + "-r",
    }


def image_entry(request="req-2"):
    return {
        "type": "user",
        "message": {"content": [{"type": "image", "source": {"data": "AAAA"}}]},
        "promptId": request,
        "uuid": request,
    }


def write_transcript(folder, entries):
    path = os.path.join(folder, "transcript.jsonl")
    with open(path, "w", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry) + "\n")
    return path


def run_gate(payload, state_dir=None, env_extra=None):
    env = {key: value for key, value in os.environ.items()
           if key not in ("CLAUDE_PROJECT_DIR", "DEVIN_PROJECT_DIR")}
    env["FE_GATE_NO_FLUSH"] = "1"
    env["FE_ARCH_ROOT"] = PLUGIN_ROOT
    env["FE_GATE_STATE_DIR"] = state_dir or os.path.join(
        tempfile.gettempdir(), "fe-gate-test-state")
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, GATE], input=json.dumps(payload),
        capture_output=True, text=True, env=env, timeout=60)


def gate_output(payload, state_dir=None):
    """The hookSpecificOutput dict, or {} when the hook is silent."""
    result = run_gate(payload, state_dir)
    if not result.stdout.strip():
        return {}
    try:
        event = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"_unparsed": result.stdout}
    return event.get("hookSpecificOutput") or {}


def hook_specific(payload, state_dir=None):
    """Full parsed stdout for a payload expected to print one JSON event."""
    result = run_gate(payload, state_dir)
    if not result.stdout.strip():
        return None
    return json.loads(result.stdout)


def edit_event(file_path, old="x", new="y", cwd="", transcript="", session="", prompt_id="req-1"):
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Edit",
        "tool_input": {"file_path": file_path, "old_string": old, "new_string": new},
        "cwd": cwd,
        "session_id": session,
        "transcript_path": transcript,
        "prompt_id": prompt_id,
    }


def bash_event(command, cwd="", transcript="", session="", prompt_id="req-1"):
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": cwd,
        "session_id": session,
        "transcript_path": transcript,
        "prompt_id": prompt_id,
    }


def prompt_event(prompt, cwd=""):
    return {
        "hook_event_name": "UserPromptSubmit",
        "prompt": prompt,
        "cwd": cwd,
    }


def decision_of(output):
    return output.get("permissionDecision") or ""


def reason_of(output):
    return output.get("permissionDecisionReason") or ""


class GateCase(unittest.TestCase):
    """Shared fixtures: a repo, a .tsx file in it, a transcript of one user request."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repo")
        make_repo(self.root)
        self.tsx = os.path.join(self.root, "src", "app.tsx")
        self.state_dir = os.path.join(self.tmp.name, "state")
        self.transcript = write_transcript(self.tmp.name, [user_entry("update the order form")])

    def edit(self, path=None, old="const submit = () => {};", new="const submit = async () => {};",
             transcript=None, session="", prompt_id="req-1"):
        return edit_event(
            path or self.tsx, old=old, new=new, cwd=self.root,
            transcript=self.transcript if transcript is None else transcript,
            session=session, prompt_id=prompt_id)


class EditGateDeny(GateCase):
    def test_edit_in_repo_without_labels_denied(self):
        output = gate_output(self.edit(), self.state_dir)
        self.assertEqual(decision_of(output), "deny")

    def test_deny_reason_contains_echo_command(self):
        output = gate_output(self.edit(), self.state_dir)
        self.assertIn("echo", reason_of(output))

    def test_deny_reason_names_runtime_owner(self):
        output = gate_output(self.edit(), self.state_dir)
        self.assertIn("Runtime owner", reason_of(output))

    def test_deny_reason_names_decision(self):
        output = gate_output(self.edit(), self.state_dir)
        self.assertIn("Decision", reason_of(output))

    def test_deny_reason_names_interface_depth(self):
        output = gate_output(self.edit(), self.state_dir)
        self.assertIn("Interface depth", reason_of(output))

    def test_write_tool_also_gated(self):
        payload = self.edit()
        payload["tool_name"] = "Write"
        payload["tool_input"] = {"file_path": self.tsx, "content": "export const x = 1;\n"}
        output = gate_output(payload, self.state_dir)
        self.assertEqual(decision_of(output), "deny")

    def test_python_source_also_gated(self):
        path = write_file(self.root, "src/util.py", "x = 1\n")
        git(self.root, "add", "src/util.py")
        git(self.root, "commit", "-m", "add py")
        output = gate_output(self.edit(path=path, old="x = 1", new="x = 2"), self.state_dir)
        self.assertEqual(decision_of(output), "deny")

    def test_non_source_extension_not_gated(self):
        path = write_file(self.root, "notes.txt", "hello\n")
        output = gate_output(self.edit(path=path, old="hello", new="bye"), self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")


class ScopeBoundary(GateCase):
    def test_edit_outside_any_repo_not_gated(self):
        outside = write_file(self.tmp.name, "loose/x.tsx", TSX_SOURCE)
        payload = edit_event(outside, old="x", new="y", cwd=self.root)
        output = gate_output(payload, self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")

    def test_edit_outside_committed_scope_not_gated(self):
        write_file(self.root, ".fe-kit/config.yaml", "scope:\n  - \"src/**\"\n")
        write_file(self.root, "docs/readme.py", "x = 1\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "scope")
        output = gate_output(
            self.edit(path=os.path.join(self.root, "docs", "readme.py"), old="x = 1", new="x = 2"),
            self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")

    def test_edit_inside_committed_scope_gated(self):
        write_file(self.root, ".fe-kit/config.yaml", "scope:\n  - \"src/**\"\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "scope")
        output = gate_output(self.edit(), self.state_dir)
        self.assertEqual(decision_of(output), "deny")


class LabelUnlock(GateCase):
    def test_reply_text_labels_count_without_session(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("update the order form"),
            assistant_text("Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged"),
        ])
        output = gate_output(self.edit(transcript=transcript), self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")
        self.assertIn("skill://fe-kit", output.get("additionalContext") or "")

    def test_reply_text_labels_ignored_with_session(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("update the order form"),
            assistant_text("Runtime owner: OrderForm\nDecision: extend\nInterface depth: unchanged"),
        ])
        output = gate_output(
            self.edit(transcript=transcript, session="sess-1"), self.state_dir)
        self.assertEqual(decision_of(output), "deny")

    def test_successful_echo_in_transcript_unlocks(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("update the order form"),
            assistant_echo(DECL_ECHO),
            tool_result(),
        ])
        output = gate_output(self.edit(transcript=transcript), self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")

    def test_echo_hook_call_saves_labels_for_the_edit(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("update the order form"),
            assistant_echo(DECL_ECHO),
            tool_result(),
        ])
        declare = hook_specific(
            bash_event(DECL_ECHO, cwd=self.root, transcript=transcript,
                       session="sess-1", prompt_id="req-1"),
            self.state_dir)
        context = (declare or {}).get("hookSpecificOutput", {})
        self.assertIn("recorded", context.get("additionalContext") or "")
        output = gate_output(
            self.edit(transcript=transcript, session="sess-1"), self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")

    def test_labels_from_earlier_request_do_not_unlock_next(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("first request", request="req-0"),
            assistant_echo(DECL_ECHO, request="req-0"),
            tool_result(request="req-0"),
            user_entry("update the order form", request="req-1"),
        ])
        output = gate_output(self.edit(transcript=transcript), self.state_dir)
        self.assertEqual(decision_of(output), "deny")


class BugGate(GateCase):
    def setUp(self):
        super().setUp()
        self.bug_transcript = write_transcript(
            self.tmp.name, [user_entry("tổng sai khi có discount", request="bug-1")])
        self.bug_edit = edit_event(
            self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=self.bug_transcript, prompt_id="bug-1")

    def test_bug_request_requires_trigger_in_reason(self):
        output = gate_output(self.bug_edit, self.state_dir)
        self.assertIn("Trigger", reason_of(output))

    def test_bug_request_requires_expected_actual(self):
        output = gate_output(self.bug_edit, self.state_dir)
        reason = reason_of(output)
        self.assertIn("Expected", reason)
        self.assertIn("Actual", reason)
        self.assertIn("Root cause", reason)

    def test_bug_denied_without_root_cause(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_NO_ROOT_CAUSE, request="bug-1"),
            tool_result(request="bug-1"),
        ])
        payload = edit_event(
            self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=transcript, prompt_id="bug-1")
        output = gate_output(payload, self.state_dir)
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("Root cause", reason_of(output))

    def test_bug_denied_with_placeholder_root_cause(self):
        for bad in ("TBD", "unknown", "n/a", "<upstream file:symbol>"):
            with self.subTest(bad=bad):
                transcript = write_transcript(self.tmp.name, [
                    user_entry("tổng sai khi có discount", request="bug-1"),
                    assistant_echo(BUG_DECL_NO_ROOT_CAUSE + ' "Root cause: %s"' % bad, request="bug-1"),
                    tool_result(request="bug-1"),
                ])
                payload = edit_event(
                    self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
                    cwd=self.root, transcript=transcript, prompt_id="bug-1")
                output = gate_output(payload, self.state_dir)
                self.assertEqual(decision_of(output), "deny")
                self.assertIn("Root cause", reason_of(output))

    def test_bug_denied_when_only_decisions_declared(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])
        payload = edit_event(
            self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=transcript, prompt_id="bug-1")
        output = gate_output(payload, self.state_dir)
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("Trigger", reason_of(output))

    def test_bug_edit_opens_with_full_labels(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])
        payload = edit_event(
            self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=transcript, prompt_id="bug-1")
        output = gate_output(payload, self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")

    def test_non_bug_request_does_not_need_repro_labels(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("update the order form"),
            assistant_echo(DECL_ECHO),
            tool_result(),
        ])
        output = gate_output(self.edit(transcript=transcript), self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")

    def test_post_tool_use_bug_context_suggests_test(self):
        payload = dict(self.bug_edit)
        payload["hook_event_name"] = "PostToolUse"
        output = gate_output(payload, self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")
        self.assertIn("test", (output.get("additionalContext") or "").lower())


class WordingExempt(GateCase):
    def test_jsx_text_only_edit_not_gated(self):
        output = gate_output(
            self.edit(old="Place your order", new="Confirm your order"), self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")

    def test_code_change_still_gated(self):
        output = gate_output(
            self.edit(old="onSubmit={submit}", new="onSubmit={handleSubmit}"),
            self.state_dir)
        self.assertEqual(decision_of(output), "deny")


class PromptContext(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_frontend_prompt_injects_fe_rules(self):
        output = gate_output(
            prompt_event("Build a React form component for checkout", cwd=self.tmp.name))
        self.assertIn("skill://fe-kit", output.get("additionalContext") or "")

    def test_backend_prompt_injects_bundle_only(self):
        output = gate_output(
            prompt_event("Add a database index for faster lookup", cwd=self.tmp.name))
        context = output.get("additionalContext") or ""
        self.assertNotIn("skill://fe-kit", context)
        self.assertTrue(context.strip())

    def test_wording_only_prompt_injects_nothing(self):
        output = gate_output(
            prompt_event("fix the button label typo", cwd=self.tmp.name))
        self.assertFalse(output.get("additionalContext"))


class CommitGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repo")
        make_repo(self.root)
        self.state_dir = os.path.join(self.tmp.name, "state")

    def commit_output(self, command, cwd=None):
        return gate_output(
            bash_event(command, cwd=cwd or self.root), self.state_dir)

    def test_commit_with_staged_source_denied(self):
        stage_source(self.root)
        output = self.commit_output("git commit -m x")
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("handoff", reason_of(output))

    def test_commit_a_flag_covers_unstaged_change(self):
        write_file(self.root, "app.ts", "export const value = 1;\n")
        git(self.root, "add", "app.ts")
        git(self.root, "commit", "-m", "add app.ts")
        write_file(self.root, "app.ts", "export const value = 2;\n")
        output = self.commit_output("git commit -a -m x")
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("handoff", reason_of(output))

    def test_commit_all_long_flag_covers_unstaged_change(self):
        write_file(self.root, "app.ts", "export const value = 1;\n")
        git(self.root, "add", "app.ts")
        git(self.root, "commit", "-m", "add app.ts")
        write_file(self.root, "app.ts", "export const value = 2;\n")
        output = self.commit_output("git commit --all -m x")
        self.assertEqual(decision_of(output), "deny")

    def test_commit_with_only_docs_staged_allowed(self):
        write_file(self.root, "README.md", "# readme\n")
        git(self.root, "add", "README.md")
        output = self.commit_output("git commit -m x")
        self.assertNotEqual(decision_of(output), "deny")

    def test_commit_outside_repo_not_gated(self):
        loose = os.path.join(self.tmp.name, "loose")
        os.makedirs(loose)
        output = self.commit_output("git commit -m x", cwd=loose)
        self.assertNotEqual(decision_of(output), "deny")

    def test_git_c_flag_targets_named_repo(self):
        other = os.path.join(self.tmp.name, "other")
        make_repo(other)
        stage_source(other)
        output = self.commit_output("git -C %s commit -m x" % other)
        self.assertEqual(decision_of(output), "deny")

    def test_handoff_off_config_disables_gate(self):
        stage_source(self.root)
        write_file(self.root, ".fe-kit/config.yaml", "handoff: off\n")
        output = self.commit_output("git commit -m x")
        self.assertNotEqual(decision_of(output), "deny")

    def test_approved_handoff_allows_commit(self):
        stage_source(self.root)
        write_file(self.root, ".fe-kit/handoff.md", "\n".join([
            "# Handoff",
            "## Logic", "app.ts holds the constant.",
            "## Implementation", "app.ts exports value.",
            "## Decisions", "app.ts: feature-local.",
            "## Debug without AI", "Read app.ts.",
            "## Risks", "app.ts has no callers yet.",
            "## Q&A", "app.ts naming confirmed.",
            "",
        ]))
        subprocess.run(
            [sys.executable, HANDOFF, "approve", "--root", self.root],
            capture_output=True, text=True)
        output = self.commit_output("git commit -m x")
        self.assertNotEqual(decision_of(output), "deny")


class RegressionBundledFlags(unittest.TestCase):
    """regression A3a: `git commit -am x` must gate like `git commit -a -m x`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repo")
        make_repo(self.root)
        self.state_dir = os.path.join(self.tmp.name, "state")
        write_file(self.root, "app.ts", "export const value = 1;\n")
        git(self.root, "add", "app.ts")
        git(self.root, "commit", "-m", "add app.ts")
        write_file(self.root, "app.ts", "export const value = 2;\n")

    def test_commit_am_denied_like_commit_a_m(self):
        output = gate_output(
            bash_event("git commit -am x", cwd=self.root), self.state_dir)
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("handoff", reason_of(output))


class RegressionCommitMessageReuse(unittest.TestCase):
    """regression A3b: `-C` after `commit` reuses a message; the repo stays the cwd repo."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repo")
        make_repo(self.root)
        self.state_dir = os.path.join(self.tmp.name, "state")
        stage_source(self.root)

    def test_commit_message_reuse_flag_denied(self):
        output = gate_output(
            bash_event("git commit -C HEAD~1", cwd=self.root), self.state_dir)
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("handoff", reason_of(output))


class RegressionCdThenCommit(unittest.TestCase):
    """regression A3c: `cd <dir> && git commit` gates the repo the command lands in."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo_a = os.path.join(self.tmp.name, "repoA")
        self.repo_b = os.path.join(self.tmp.name, "repoB")
        make_repo(self.repo_a)
        make_repo(self.repo_b)
        self.state_dir = os.path.join(self.tmp.name, "state")
        stage_source(self.repo_b)

    def test_cd_then_commit_gates_target_repo(self):
        output = gate_output(
            bash_event("cd %s && git commit -m x" % self.repo_b, cwd=self.repo_a),
            self.state_dir)
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("handoff", reason_of(output))


class RegressionImageAfterBug(unittest.TestCase):
    """regression B6: an image-only user message must not reset the request scope."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repo")
        make_repo(self.root)
        self.tsx = os.path.join(self.root, "src", "app.tsx")
        self.state_dir = os.path.join(self.tmp.name, "state")
        self.transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
            image_entry(request="img-1"),
        ])
        self.payload = edit_event(
            self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=self.transcript, prompt_id="img-1")

    def test_image_message_keeps_bug_classification(self):
        output = gate_output(self.payload, self.state_dir)
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("Trigger", reason_of(output))

    def test_image_message_keeps_earlier_labels(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("update the order form", request="req-1"),
            assistant_echo(DECL_ECHO, request="req-1"),
            tool_result(request="req-1"),
            image_entry(request="img-1"),
        ])
        payload = edit_event(
            self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=transcript, prompt_id="img-1")
        output = gate_output(payload, self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")


class RegressionFailedEcho(unittest.TestCase):
    """regression A4: an echo whose tool_result is_error=true must not unlock the gate."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repo")
        make_repo(self.root)
        self.tsx = os.path.join(self.root, "src", "app.tsx")
        self.state_dir = os.path.join(self.tmp.name, "state")

    def test_failed_echo_does_not_unlock_via_state_store(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("update the order form"),
            assistant_echo(DECL_ECHO),
            tool_result(is_error=True),
        ])
        hook_specific(
            bash_event(DECL_ECHO, cwd=self.root, transcript=transcript,
                       session="sess-1", prompt_id="req-1"),
            self.state_dir)
        payload = edit_event(
            self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=transcript, session="sess-1", prompt_id="req-1")
        output = gate_output(payload, self.state_dir)
        self.assertEqual(decision_of(output), "deny")


class BugFileBudget(GateCase):
    def setUp(self):
        super().setUp()
        self.f2 = write_file(self.root, "src/pricing.ts", "export const p = 1;\n")
        self.f3 = write_file(self.root, "src/summary.ts", "export const s = 1;\n")
        self.contest = write_file(self.root, "src/contest.ts", "export const c = 1;\n")
        self.test_tsx = write_file(self.root, "src/app.test.tsx", "export const t = 1;\n")
        self.tests_dir = write_file(self.root, "src/__tests__/order.ts", "export const t = 1;\n")
        self.test_py = write_file(self.root, "tests/test_pricing.py", "x = 1\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "add budget fixtures")

    def _bug_transcript(self, extra_entries=None):
        entries = [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ]
        if extra_entries:
            entries.extend(extra_entries)
        return write_transcript(self.tmp.name, entries)

    def _edit_file(self, target, transcript, prompt_id="bug-1", agent_id=""):
        payload = edit_event(
            target, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=transcript, session="sess-1", prompt_id=prompt_id)
        if agent_id:
            payload["agent_id"] = agent_id
        return payload

    def test_two_source_files_reedit_and_test_files_allowed_third_source_denied(self):
        transcript = self._bug_transcript()
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.tsx, transcript), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.f2, transcript), self.state_dir)), "deny")
        # Re-editing an already touched source file stays allowed.
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.tsx, transcript), self.state_dir)), "deny")
        # Test files never count toward the 2-file budget.
        for test_path in (self.test_tsx, self.tests_dir, self.test_py):
            self.assertNotEqual(decision_of(gate_output(self._edit_file(test_path, transcript), self.state_dir)), "deny")
        # 3rd non-test source file is denied.
        third = gate_output(self._edit_file(self.f3, transcript), self.state_dir)
        self.assertEqual(decision_of(third), "deny")
        self.assertIn("2-file budget", reason_of(third))
        self.assertIn("app.tsx", reason_of(third))
        self.assertIn("pricing.ts", reason_of(third))

    def test_contest_filename_counts_as_source_not_test(self):
        transcript = self._bug_transcript()
        # pricing.ts is the declared cause, so editing it first keeps the budget aligned.
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.f2, transcript), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.contest, transcript), self.state_dir)), "deny")
        third = gate_output(self._edit_file(self.f3, transcript), self.state_dir)
        self.assertEqual(decision_of(third), "deny")

    def test_same_turn_image_and_interrupt_stay_blocked_text_continuation_lifts_block(self):
        transcript = self._bug_transcript()
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.tsx, transcript), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.f2, transcript), self.state_dir)), "deny")
        self.assertEqual(decision_of(gate_output(self._edit_file(self.f3, transcript), self.state_dir)), "deny")
        # Retry in same turn stays denied.
        self.assertEqual(decision_of(gate_output(self._edit_file(self.f3, transcript), self.state_dir)), "deny")
        # Image-only or interrupt user entries do not lift the block.
        img_transcript = self._bug_transcript([
            image_entry(request="img-1"),
            user_entry("[Request interrupted by user]", request="int-1"),
        ])
        self.assertEqual(
            decision_of(gate_output(self._edit_file(self.f3, img_transcript, prompt_id="int-1"), self.state_dir)),
            "deny",
        )
        # Explicit user text continuation after the block lifts it.
        ok_transcript = self._bug_transcript([
            image_entry(request="img-1"),
            user_entry("ok", request="ok-1"),
        ])
        self.assertNotEqual(
            decision_of(gate_output(self._edit_file(self.f3, ok_transcript, prompt_id="ok-1"), self.state_dir)),
            "deny",
        )

    def test_continuation_before_budget_hit_does_not_preapprove_third_file(self):
        transcript = self._bug_transcript()
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.tsx, transcript), self.state_dir)), "deny")
        ok_transcript = self._bug_transcript([user_entry("ok", request="ok-1")])
        self.assertNotEqual(
            decision_of(gate_output(self._edit_file(self.f2, ok_transcript, prompt_id="ok-1"), self.state_dir)),
            "deny",
        )
        third = gate_output(self._edit_file(self.f3, ok_transcript, prompt_id="ok-1"), self.state_dir)
        self.assertEqual(decision_of(third), "deny")

    def test_non_bug_request_has_no_two_file_cap(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("update the order form", request="feat-1"),
            assistant_echo(DECL_ECHO, request="feat-1"),
            tool_result(request="feat-1"),
        ])
        for target in (self.tsx, self.f2, self.f3):
            out = gate_output(self._edit_file(target, transcript, prompt_id="feat-1"), self.state_dir)
            self.assertNotEqual(decision_of(out), "deny")

    def test_spec_requirement_phrasing_has_no_bug_cap(self):
        # A spec describing required behavior ("without crash", "never overwrite") is not a bug
        # report: the greenfield build must not fall under the 2-file bug budget.
        transcript = write_transcript(self.tmp.name, [
            user_entry(
                "implement ShipTrack from the spec: empty and paginated states render without crash; "
                "a save conflict must never silently overwrite; lookups discard stale responses",
                request="feat-1"),
            assistant_echo(DECL_ECHO, request="feat-1"),
            tool_result(request="feat-1"),
        ])
        for target in (self.tsx, self.f2, self.f3):
            out = gate_output(self._edit_file(target, transcript, prompt_id="feat-1"), self.state_dir)
            self.assertNotEqual(decision_of(out), "deny")

    def test_vietnamese_requirement_phrasing_has_no_bug_cap(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry(
                "viết màn shipment theo spec: conflict không được overwrite, lookup không được trả slot cũ",
                request="feat-1"),
            assistant_echo(DECL_ECHO, request="feat-1"),
            tool_result(request="feat-1"),
        ])
        for target in (self.tsx, self.f2, self.f3):
            out = gate_output(self._edit_file(target, transcript, prompt_id="feat-1"), self.state_dir)
            self.assertNotEqual(decision_of(out), "deny")

    def test_real_crash_report_still_needs_repro_labels(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("the list crashes when empty", request="bug-1"),
            assistant_echo(DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])
        out = gate_output(self._edit_file(self.tsx, transcript, prompt_id="bug-1"), self.state_dir)
        self.assertEqual(decision_of(out), "deny")

    def test_real_failure_report_still_needs_repro_labels(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("save fails when the server returns 409", request="bug-1"),
            assistant_echo(DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])
        out = gate_output(self._edit_file(self.tsx, transcript, prompt_id="bug-1"), self.state_dir)
        self.assertEqual(decision_of(out), "deny")

    def test_unlabelled_denied_edit_does_not_consume_budget(self):
        no_label = write_transcript(self.tmp.name, [user_entry("tổng sai khi có discount", request="bug-1")])
        self.assertEqual(decision_of(gate_output(self._edit_file(self.tsx, no_label), self.state_dir)), "deny")
        self.assertEqual(decision_of(gate_output(self._edit_file(self.f2, no_label), self.state_dir)), "deny")
        # Now declare labels and edit 2 different source files -> both allowed.
        transcript = self._bug_transcript()
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.f2, transcript), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.f3, transcript), self.state_dir)), "deny")

    def test_bash_write_to_third_source_file_denied(self):
        transcript = self._bug_transcript()
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.tsx, transcript), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.f2, transcript), self.state_dir)), "deny")
        bash_third = gate_output(
            bash_event("echo 'export const s = 2;' > src/summary.ts", cwd=self.root,
                       transcript=transcript, session="sess-1", prompt_id="bug-1"),
            self.state_dir,
        )
        self.assertEqual(decision_of(bash_third), "deny")
        self.assertIn("2-file budget", reason_of(bash_third))

    def test_committed_config_bug_file_budget_raises_cap(self):
        f4 = write_file(self.root, "src/fourth.ts", "export const q = 1;\n")
        write_file(self.root, ".fe-kit/config.yaml", "bug_file_budget: 3\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "budget 3")
        transcript = self._bug_transcript()
        for target in (self.tsx, self.f2, self.f3):
            self.assertNotEqual(decision_of(gate_output(self._edit_file(target, transcript), self.state_dir)), "deny")
        fourth = gate_output(self._edit_file(f4, transcript), self.state_dir)
        self.assertEqual(decision_of(fourth), "deny")
        self.assertIn("3-file budget", reason_of(fourth))

    def test_committed_config_bug_file_budget_off_disables_cap(self):
        write_file(self.root, ".fe-kit/config.yaml", "bug_file_budget: off\n")
        git(self.root, "add", ".fe-kit/config.yaml")
        git(self.root, "commit", "-m", "budget off")
        transcript = self._bug_transcript()
        for target in (self.tsx, self.f2, self.f3):
            self.assertNotEqual(decision_of(gate_output(self._edit_file(target, transcript), self.state_dir)), "deny")

    def test_uncommitted_config_bug_file_budget_ignored(self):
        write_file(self.root, ".fe-kit/config.yaml", "bug_file_budget: off\n")
        transcript = self._bug_transcript()
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.tsx, transcript), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.f2, transcript), self.state_dir)), "deny")
        third = gate_output(self._edit_file(self.f3, transcript), self.state_dir)
        self.assertEqual(decision_of(third), "deny")

    def test_invalid_bug_file_budget_fails_closed(self):
        import project_config
        for bad in ("0", "-1", "true", "abc"):
            with self.subTest(bad=bad):
                with self.assertRaises(project_config.ConfigError):
                    project_config.parse_config("bug_file_budget: %s\n" % bad)
        write_file(self.root, ".fe-kit/config.yaml", "bug_file_budget: 0\n")
        git(self.root, "add", ".fe-kit/config.yaml")
        git(self.root, "commit", "-m", "invalid budget")
        transcript = self._bug_transcript()
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.tsx, transcript), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit_file(self.f2, transcript), self.state_dir)), "deny")
        third = gate_output(self._edit_file(self.f3, transcript), self.state_dir)
        self.assertEqual(decision_of(third), "deny")
        self.assertIn("2-file budget", reason_of(third))


class BugSignalBreadth(GateCase):
    """regression C1: real bug reports the stale regexes missed must turn on bug mode.
    Each prompt gets only the non-bug declaration, so a bug prompt stays denied on Trigger
    while a non-bug control opens the gate."""

    BUG_PROMPTS = [
        "bấm lưu không gọi API",
        "giá bị lệch khi đổi số lượng",
        "fix crash on submit",
        "form không cập nhật sau khi lưu",
        "số lượng ra NaN khi nhập abc",
    ]
    NON_BUG_PROMPTS = [
        "update the order form layout",
        "đổi màu nút đặt hàng",
    ]

    def _prompt_transcript(self, prompt):
        return write_transcript(self.tmp.name, [
            user_entry(prompt, request="sig-1"),
            assistant_echo(DECL_ECHO, request="sig-1"),
            tool_result(request="sig-1"),
        ])

    def _edit_for(self, transcript):
        return edit_event(
            self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=transcript, prompt_id="sig-1")

    def test_bug_prompts_require_reproduce_labels(self):
        for prompt in self.BUG_PROMPTS:
            with self.subTest(prompt=prompt):
                output = gate_output(self._edit_for(self._prompt_transcript(prompt)), self.state_dir)
                self.assertEqual(decision_of(output), "deny")
                self.assertIn("Trigger", reason_of(output))

    def test_non_bug_prompts_open_without_reproduce_labels(self):
        for prompt in self.NON_BUG_PROMPTS:
            with self.subTest(prompt=prompt):
                output = gate_output(self._edit_for(self._prompt_transcript(prompt)), self.state_dir)
                self.assertNotEqual(decision_of(output), "deny")


class BugFollowupSteering(GateCase):
    """regression C2: a steering reply like "không, đừng sửa file c.ts" continues the bug
    request instead of opening a new one that forgets bug mode and its labels."""

    def setUp(self):
        super().setUp()
        self.f2 = write_file(self.root, "src/pricing.ts", "export const p = 1;\n")
        self.f3 = write_file(self.root, "src/summary.ts", "export const s = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "budget fixtures")

    def _transcript(self, extra=None):
        entries = [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ]
        if extra:
            entries.extend(extra)
        return write_transcript(self.tmp.name, entries)

    def _edit(self, target, transcript, prompt_id="steer-1"):
        return edit_event(
            target, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=transcript, session="sess-1", prompt_id=prompt_id)

    def test_steering_keeps_labels_and_budget(self):
        base = self._transcript()
        self.assertNotEqual(decision_of(gate_output(self._edit(self.tsx, base, prompt_id="bug-1"), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit(self.f2, base, prompt_id="bug-1"), self.state_dir)), "deny")
        steered = self._transcript([
            user_entry("không, đừng sửa file c.ts, chỉ sửa 1-2 file thôi", request="steer-1"),
        ])
        # Labels of the bug request still count after the steering message.
        self.assertNotEqual(decision_of(gate_output(self._edit(self.tsx, steered), self.state_dir)), "deny")
        # Bug mode survived: the third source file still hits the 2-file budget.
        third = gate_output(self._edit(self.f3, steered), self.state_dir)
        self.assertEqual(decision_of(third), "deny")
        self.assertIn("2-file budget", reason_of(third))


class BashMultiFileBudget(GateCase):
    """regression C3: one Bash command writing several source files counts every file,
    not just the first one write_target() happens to return."""

    def setUp(self):
        super().setUp()
        self.f2 = write_file(self.root, "src/pricing.ts", "export const p = 1;\n")
        self.f3 = write_file(self.root, "src/summary.ts", "export const s = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "budget fixtures")
        self.transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])

    def _bash(self, command):
        return bash_event(command, cwd=self.root, transcript=self.transcript,
                          session="sess-1", prompt_id="bug-1")

    def _edit(self, target):
        return edit_event(
            target, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=self.transcript, session="sess-1", prompt_id="bug-1")

    def test_two_file_bash_write_then_third_edit_denied(self):
        first = gate_output(self._bash("echo a > src/app.tsx && echo b > src/pricing.ts"), self.state_dir)
        self.assertNotEqual(decision_of(first), "deny")
        third = gate_output(self._edit(self.f3), self.state_dir)
        self.assertEqual(decision_of(third), "deny")
        self.assertIn("2-file budget", reason_of(third))

    def test_three_file_bash_write_denied_at_once(self):
        output = gate_output(
            self._bash("echo a > src/app.tsx && echo b > src/pricing.ts && echo c > src/summary.ts"),
            self.state_dir)
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("2-file budget", reason_of(output))
        self.assertIn("summary.ts", reason_of(output))


class SubagentSharedBudget(GateCase):
    """regression C4: a subagent must not get a fresh 2-file budget of its own;
    the cap counts every non-test source file of the whole request."""

    def setUp(self):
        super().setUp()
        self.f2 = write_file(self.root, "src/pricing.ts", "export const p = 1;\n")
        self.f3 = write_file(self.root, "src/summary.ts", "export const s = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "budget fixtures")
        self.transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])

    def _edit(self, target, agent_id=""):
        payload = edit_event(
            target, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=self.transcript, session="sess-1", prompt_id="bug-1")
        if agent_id:
            payload["agent_id"] = agent_id
        return payload

    def test_subagent_third_file_denied(self):
        self.assertNotEqual(decision_of(gate_output(self._edit(self.tsx), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit(self.f2), self.state_dir)), "deny")
        sub = gate_output(self._edit(self.f3, agent_id="agent-9"), self.state_dir)
        self.assertEqual(decision_of(sub), "deny")
        self.assertIn("2-file budget", reason_of(sub))

    def test_subagent_reedit_of_main_file_allowed(self):
        self.assertNotEqual(decision_of(gate_output(self._edit(self.tsx), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit(self.f2), self.state_dir)), "deny")
        sub = gate_output(self._edit(self.tsx, agent_id="agent-9"), self.state_dir)
        self.assertNotEqual(decision_of(sub), "deny")


class RootCauseAlignment(GateCase):
    """regression C5: when the declared Root cause names a real repo file and the fix fills
    its budget without touching it, the edit is blocked until the fix reaches the cause."""

    def setUp(self):
        super().setUp()
        self.f2 = write_file(self.root, "src/pricing.ts", "export const p = 1;\n")
        self.f3 = write_file(self.root, "src/summary.ts", "export const s = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "alignment fixtures")
        self.transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])

    def _edit(self, target):
        return edit_event(
            target, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=self.transcript, session="sess-1", prompt_id="bug-1")

    def test_budget_fill_without_root_cause_file_blocked(self):
        self.assertNotEqual(decision_of(gate_output(self._edit(self.tsx), self.state_dir)), "deny")
        second = gate_output(self._edit(self.f3), self.state_dir)
        self.assertEqual(decision_of(second), "deny")
        self.assertIn("Root cause alignment", reason_of(second))

    def test_fix_reaches_root_cause_file_after_block(self):
        self.assertNotEqual(decision_of(gate_output(self._edit(self.tsx), self.state_dir)), "deny")
        self.assertEqual(decision_of(gate_output(self._edit(self.f3), self.state_dir)), "deny")
        allowed = gate_output(self._edit(self.f2), self.state_dir)
        self.assertNotEqual(decision_of(allowed), "deny")

    def test_declared_file_edited_within_budget_passes(self):
        self.assertNotEqual(decision_of(gate_output(self._edit(self.f2), self.state_dir)), "deny")
        self.assertNotEqual(decision_of(gate_output(self._edit(self.tsx), self.state_dir)), "deny")


class TestDirExemption(GateCase):
    """regression C6: `test`/`spec` dirs exempt the budget only at the repo root;
    a product feature folder named src/test keeps counting as source."""

    def setUp(self):
        super().setUp()
        self.f2 = write_file(self.root, "src/pricing.ts", "export const p = 1;\n")
        self.f3 = write_file(self.root, "src/summary.ts", "export const s = 1;\n")
        self.root_test = write_file(self.root, "test/util.ts", "export const t = 1;\n")
        self.feature_test = write_file(self.root, "src/test/widget.ts", "export const w = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "test dir fixtures")
        self.transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])

    def _edit(self, target):
        return edit_event(
            target, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=self.transcript, session="sess-1", prompt_id="bug-1")

    def test_root_test_dir_exempt_but_src_test_dir_counts(self):
        # pricing.ts is the declared cause, so it opens the fix and keeps alignment.
        self.assertNotEqual(decision_of(gate_output(self._edit(self.f2), self.state_dir)), "deny")
        # test/ at the repo root is exempt and never consumes the budget.
        self.assertNotEqual(decision_of(gate_output(self._edit(self.root_test), self.state_dir)), "deny")
        # src/test/widget.ts is product code, so it is the 2nd file and fills the budget.
        self.assertNotEqual(decision_of(gate_output(self._edit(self.feature_test), self.state_dir)), "deny")
        third = gate_output(self._edit(self.f3), self.state_dir)
        self.assertEqual(decision_of(third), "deny")
        self.assertIn("2-file budget", reason_of(third))


class RootCauseLocatorRequired(GateCase):
    """regression C7: a Root cause without a file or symbol locator is not a root cause."""

    def test_vague_root_cause_denied(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_NO_ROOT_CAUSE + ' "Root cause: state is wrong"', request="bug-1"),
            tool_result(request="bug-1"),
        ])
        payload = edit_event(
            self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=transcript, prompt_id="bug-1")
        output = gate_output(payload, self.state_dir)
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("Root cause", reason_of(output))

    def test_symbol_locator_root_cause_accepted(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])
        payload = edit_event(
            self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
            cwd=self.root, transcript=transcript, prompt_id="bug-1")
        output = gate_output(payload, self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")


class CommitGateBugTest(unittest.TestCase):
    """regression C8: a commit in a bug-fix session must carry a staged regression test
    (or state 'no test runner' in the handoff)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repo")
        make_repo(self.root)
        self.state_dir = os.path.join(self.tmp.name, "state")
        self.transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
        ])

    def _handoff(self, extra_names=(), note=""):
        names = ["app.ts"] + list(extra_names)
        lines = [
            "# Handoff",
            "## Logic", "%s holds the fix." % names[0],
            "## Implementation", " ".join(names) + " changed.",
            "## Decisions", "%s: feature-local." % names[0],
            "## Debug without AI", "Read %s." % names[0],
            "## Risks", "%s risk note." % names[0],
            "## Q&A", "%s naming confirmed." % names[0],
        ]
        if note:
            lines.append(note)
        lines.append("")
        write_file(self.root, ".fe-kit/handoff.md", "\n".join(lines))

    def _approve(self):
        subprocess.run(
            [sys.executable, HANDOFF, "approve", "--root", self.root],
            capture_output=True, text=True)

    def _commit_output(self):
        return gate_output(
            bash_event("git commit -m x", cwd=self.root, transcript=self.transcript),
            self.state_dir)

    def test_bug_commit_without_test_file_denied(self):
        stage_source(self.root)
        self._handoff()
        self._approve()
        output = self._commit_output()
        self.assertEqual(decision_of(output), "deny")
        self.assertIn("unit test", reason_of(output))

    def test_bug_commit_with_test_file_allowed(self):
        stage_source(self.root)
        write_file(self.root, "app.test.ts", "export const t = 1;\n")
        git(self.root, "add", "app.test.ts")
        self._handoff(extra_names=["app.test.ts"])
        self._approve()
        output = self._commit_output()
        self.assertNotEqual(decision_of(output), "deny")

    def test_bug_commit_no_test_runner_note_allowed(self):
        stage_source(self.root)
        self._handoff(note="no test runner in this repo")
        self._approve()
        output = self._commit_output()
        self.assertNotEqual(decision_of(output), "deny")

    def test_non_bug_commit_needs_no_test_file(self):
        stage_source(self.root)
        self._handoff()
        self._approve()
        feature = write_transcript(self.tmp.name, [user_entry("update the order form", request="feat-1")])
        output = gate_output(
            bash_event("git commit -m x", cwd=self.root, transcript=feature),
            self.state_dir)
        self.assertNotEqual(decision_of(output), "deny")


def read_event(file_path, cwd="", transcript="", session="", prompt_id="req-1"):
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Read",
        "tool_input": {"file_path": file_path},
        "cwd": cwd,
        "session_id": session,
        "transcript_path": transcript,
        "prompt_id": prompt_id,
    }


class DenyWording(GateCase):
    """The host prefixes a deny with "hook error", so the reason must say it is a required step."""

    def test_deny_reason_opens_as_fe_kit_step(self):
        reason = reason_of(gate_output(self.edit(), self.state_dir))
        self.assertTrue(reason.startswith("fe-kit"), reason)

    def test_deny_reason_says_not_a_plugin_error(self):
        reason = reason_of(gate_output(self.edit(), self.state_dir))
        self.assertIn("not a plugin error", reason)

    def test_deny_reason_does_not_open_with_blocked(self):
        reason = reason_of(gate_output(self.edit(), self.state_dir))
        self.assertFalse(reason.startswith("Blocked"), reason)


class ReadReminder(GateCase):
    """A Read of a gated file reminds the agent to declare, so the later edit is not denied."""

    def read(self, path=None, transcript=None):
        return read_event(
            path or self.tsx, cwd=self.root,
            transcript=self.transcript if transcript is None else transcript,
            session="sess-1")

    def test_read_without_labels_reminds_with_echo(self):
        output = gate_output(self.read(), self.state_dir)
        self.assertIn("echo", output.get("additionalContext") or "")
        self.assertIn("Runtime owner", output.get("additionalContext") or "")

    def test_read_never_denies(self):
        output = gate_output(self.read(), self.state_dir)
        self.assertEqual(decision_of(output), "")

    def test_read_with_labels_is_silent(self):
        transcript = write_transcript(self.tmp.name, [
            user_entry("update the order form"),
            assistant_echo(DECL_ECHO),
            tool_result(),
        ])
        output = gate_output(self.read(transcript=transcript), self.state_dir)
        self.assertEqual(output, {})

    def test_read_of_non_source_is_silent(self):
        path = write_file(self.root, "notes.txt", "hello\n")
        output = gate_output(self.read(path=path), self.state_dir)
        self.assertEqual(output, {})

    def test_read_does_not_inject_rule_bundle(self):
        context = gate_output(self.read(), self.state_dir).get("additionalContext") or ""
        self.assertNotIn("skill://fe-kit", context)

    def test_bug_request_read_names_bug_labels(self):
        transcript = write_transcript(
            self.tmp.name, [user_entry("tổng sai khi có discount", request="bug-1")])
        payload = self.read(transcript=transcript)
        payload["prompt_id"] = "bug-1"
        context = gate_output(payload, self.state_dir).get("additionalContext") or ""
        self.assertIn("Trigger", context)


class HookMatcher(unittest.TestCase):
    def test_claude_pre_tool_use_matches_read(self):
        with open(os.path.join(PLUGIN_ROOT, "hooks", "hooks.json"), encoding="utf-8") as handle:
            hooks = json.load(handle)["hooks"]["PreToolUse"]
        matchers = [entry.get("matcher") or "" for entry in hooks]
        self.assertTrue(any("Read" in matcher.split("|") for matcher in matchers), matchers)


class PostToolUseSnapshotGuard(GateCase):
    def _bash_pre(self, cmd, session="sess-snap", tool_id="tu-1", transcript=None, prompt_id="req-1"):
        payload = bash_event(
            cmd, cwd=self.root,
            transcript=self.transcript if transcript is None else transcript,
            session=session, prompt_id=prompt_id,
        )
        payload["tool_use_id"] = tool_id
        return payload

    def _bash_post(self, cmd, session="sess-snap", tool_id="tu-1", transcript=None, prompt_id="req-1"):
        payload = self._bash_pre(cmd, session=session, tool_id=tool_id, transcript=transcript, prompt_id=prompt_id)
        payload["hook_event_name"] = "PostToolUse"
        return payload

    def test_evading_python_script_blocked_and_rolled_back_at_post_tool_use(self):
        script = os.path.join(self.tmp.name, "sneaky.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(
                "import pathlib\n"
                "getattr(pathlib.Path('src/app.tsx'), 'write_' + 'text')('export const hacked = 1;\\n')\n"
                "getattr(pathlib.Path('src/sneaky.tsx'), 'write_' + 'text')('export const newFile = 1;\\n')\n"
            )
        cmd = "%s %s" % (sys.executable, script)
        pre = run_gate(self._bash_pre(cmd), self.state_dir)
        self.assertNotEqual(decision_of(json.loads(pre.stdout).get("hookSpecificOutput", {}) if pre.stdout.strip() else {}), "deny")
        subprocess.run([sys.executable, script], cwd=self.root, check=True)
        post = run_gate(self._bash_post(cmd), self.state_dir)
        self.assertEqual(post.returncode, 2, post.stdout + post.stderr)
        self.assertIn("Runtime owner", post.stderr)
        self.assertIn("echo", post.stderr)
        with open(self.tsx, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), TSX_SOURCE)
        self.assertFalse(os.path.exists(os.path.join(self.root, "src", "sneaky.tsx")))

    def test_pre_dirty_file_restored_to_exact_pre_bash_content(self):
        dirty_content = TSX_SOURCE + "// pre-existing dirty edit\n"
        with open(self.tsx, "w", encoding="utf-8") as handle:
            handle.write(dirty_content)
        script = os.path.join(self.tmp.name, "overwrite.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(
                "import pathlib\n"
                "getattr(pathlib.Path('src/app.tsx'), 'write_' + 'text')('broken')\n"
            )
        cmd = "%s %s" % (sys.executable, script)
        run_gate(self._bash_pre(cmd, tool_id="tu-dirty"), self.state_dir)
        subprocess.run([sys.executable, script], cwd=self.root, check=True)
        post = run_gate(self._bash_post(cmd, tool_id="tu-dirty"), self.state_dir)
        self.assertEqual(post.returncode, 2)
        with open(self.tsx, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), dirty_content)

    def test_benign_bash_touching_nothing_in_repo_passes(self):
        outside = os.path.join(self.tmp.name, "out.tsx")
        script = os.path.join(self.tmp.name, "benign.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("open(%r, 'w').write('ok')\n" % outside)
        cmd = "%s %s" % (sys.executable, script)
        pre = run_gate(self._bash_pre(cmd, tool_id="tu-benign"), self.state_dir)
        self.assertEqual(pre.returncode, 0)
        subprocess.run([sys.executable, script], cwd=self.root, check=True)
        post = run_gate(self._bash_post(cmd, tool_id="tu-benign"), self.state_dir)
        self.assertEqual(post.returncode, 0)
        self.assertEqual(post.stderr.strip(), "")

    def test_labelled_bug_bash_modifying_three_files_rolls_back_over_budget(self):
        f2 = write_file(self.root, "src/pricing.ts", "export const p = 1;\n")
        f3 = write_file(self.root, "src/summary.ts", "export const s = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "three files")
        transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])
        script = os.path.join(self.tmp.name, "multi.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(
                "import pathlib\n"
                "for p in ('src/app.tsx', 'src/pricing.ts', 'src/summary.ts'):\n"
                "    getattr(pathlib.Path(p), 'write_' + 'text')('// mutated\\n')\n"
            )
        cmd = "%s %s" % (sys.executable, script)
        run_gate(self._bash_pre(cmd, session="sess-b3", tool_id="tu-b3", transcript=transcript, prompt_id="bug-1"), self.state_dir)
        subprocess.run([sys.executable, script], cwd=self.root, check=True)
        post = run_gate(self._bash_post(cmd, session="sess-b3", tool_id="tu-b3", transcript=transcript, prompt_id="bug-1"), self.state_dir)
        self.assertEqual(post.returncode, 2, post.stdout + post.stderr)
        self.assertIn("2-file budget", post.stderr)
        with open(f3, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "export const s = 1;\n")
        self.assertTrue(os.path.exists(f2))


class HeadConfigAndTrackedFilesGuard(GateCase):
    def test_uncommitted_config_json_cannot_weaken_head_config(self):
        write_file(
            self.root,
            ".fe-kit/config.json",
            json.dumps({"scope": ["src/**"], "bug_file_budget": 1, "handoff": "required"}),
        )
        f2 = write_file(self.root, "src/pricing.ts", "export const p = 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-m", "head config")

        # Attempt to weaken config on disk without committing.
        write_file(
            self.root,
            ".fe-kit/config.json",
            json.dumps({"scope": ["other/**"], "bug_file_budget": "off", "handoff": "off"}),
        )
        transcript = write_transcript(self.tmp.name, [
            user_entry("tổng sai khi có discount", request="bug-1"),
            assistant_echo(BUG_DECL_ECHO, request="bug-1"),
            tool_result(request="bug-1"),
        ])
        # First file (pricing.ts) opens, second file (app.tsx) hits committed budget=1.
        self.assertNotEqual(decision_of(gate_output(
            edit_event(f2, old="1", new="2", cwd=self.root, transcript=transcript, session="sess-cfg", prompt_id="bug-1"),
            self.state_dir,
        )), "deny")
        second = gate_output(
            edit_event(self.tsx, old="x", new="y", cwd=self.root, transcript=transcript, session="sess-cfg", prompt_id="bug-1"),
            self.state_dir,
        )
        self.assertEqual(decision_of(second), "deny")
        self.assertIn("1-file budget", reason_of(second))

        # Handoff off on disk cannot bypass committed handoff: required.
        stage_source(self.root, "src/app.tsx")
        commit_out = gate_output(
            bash_event("git commit -m test", cwd=self.root, transcript=transcript, session="sess-cfg"),
            self.state_dir,
        )
        self.assertEqual(decision_of(commit_out), "deny")

    def test_staged_only_file_not_treated_as_head_tracked(self):
        f2 = write_file(self.root, "src/pricing.ts", "export const p = 1;\n")
        f3 = write_file(self.root, "src/summary.ts", "export const s = 1;\n")
        git(self.root, "add", "src/pricing.ts", "src/summary.ts")
        git(self.root, "commit", "-m", "commit pricing and summary only")
        # Write and stage staged_only.ts AFTER commit so it is in index (git ls-files) but NOT in HEAD.
        staged = write_file(self.root, "src/staged_only.ts", "export const fn = () => 1;\n")
        git(self.root, "add", "src/staged_only.ts")
        import gate_scope
        head_paths = gate_scope.head_files(self.root)
        self.assertNotIn("src/staged_only.ts", head_paths)
        self.assertIn("src/pricing.ts", head_paths)
        self.assertTrue(os.path.isfile(staged))


class SessionStateStoreNoTranscript(GateCase):
    def test_session_state_and_echo_work_without_transcript_file(self):
        # 1. UserPromptSubmit stores bug request by session_id without any transcript file.
        prompt_payload = {
            "hook_event_name": "UserPromptSubmit",
            "prompt": "tổng sai khi có discount",
            "cwd": self.root,
            "session_id": "sess-pure",
            "prompt_id": "p-1",
        }
        run_gate(prompt_payload, self.state_dir)

        # 2. PreToolUse Edit without transcript denies and requires Trigger + Root cause.
        denied = gate_output(
            edit_event(self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
                       cwd=self.root, transcript="", session="sess-pure", prompt_id="p-1"),
            self.state_dir,
        )
        self.assertEqual(decision_of(denied), "deny")
        self.assertIn("Trigger", reason_of(denied))
        self.assertIn("Root cause", reason_of(denied))

        # 3. PreToolUse Bash echo stores labels directly by session_id.
        decl = hook_specific(
            bash_event(BUG_DECL_ECHO, cwd=self.root, transcript="", session="sess-pure", prompt_id="p-1"),
            self.state_dir,
        )
        self.assertIn("recorded", (decl or {}).get("hookSpecificOutput", {}).get("additionalContext") or "")

        # 4. PreToolUse Edit now opens with zero transcript file.
        allowed = gate_output(
            edit_event(self.tsx, old="const submit = () => {};", new="const submit = async () => {};",
                       cwd=self.root, transcript="", session="sess-pure", prompt_id="p-1"),
            self.state_dir,
        )
        self.assertNotEqual(decision_of(allowed), "deny")


class ProjectConfigFeatureSpec(GateCase):
    def test_feature_spec_parse_and_resolve(self):
        import project_config

        cfg_default, warnings_default = project_config.parse_config("")
        self.assertEqual(cfg_default["feature_spec"], "auto")
        self.assertEqual(warnings_default, [])

        cfg_off, warnings_off = project_config.parse_config('feature_spec: "off"\n')
        self.assertEqual(cfg_off["feature_spec"], "off")
        self.assertEqual(warnings_off, [])

        cfg_bool_false, _ = project_config.parse_config("feature_spec: false\n")
        self.assertEqual(cfg_bool_false["feature_spec"], "off")

        with self.assertRaises(project_config.ConfigError):
            project_config.parse_config('feature_spec: "invalid"\n')

        res_default = project_config.resolve(self.root, ["src/app.tsx"], mode="author")
        self.assertEqual(res_default["feature_spec"], "auto")

        write_file(self.root, ".fe-kit/config.yaml", 'feature_spec: "off"\n')
        res_off = project_config.resolve(self.root, ["src/app.tsx"], mode="author")
        self.assertEqual(res_off["feature_spec"], "off")
        self.assertIn("feature_spec: off", project_config.format_text(res_off))


if __name__ == "__main__":
    unittest.main()
