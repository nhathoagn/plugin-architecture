"""fe-kit edit gate for the Antigravity (agy) host.

Antigravity sends camelCase hook payloads on stdin:
- PreInvocation: carries `conversationId`, `lastUserInput`, `workspacePaths`, `cwd`.
- PreToolUse / PostToolUse: carries `toolCall: {id, name, args}` where `name` is
  `run_command`, `edit_file`, or `write_file`.

Shared helpers (wording, bash_target, label_store, gate_scope, project_config, handoff)
are host-free and imported unchanged.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
try:
    import wording
except Exception:
    wording = None
try:
    import bash_target
except Exception:
    bash_target = None
try:
    import label_store
except Exception:
    label_store = None
try:
    import gate_scope
except Exception:
    gate_scope = None
try:
    import project_config
except Exception:
    project_config = None
try:
    import handoff
except Exception:
    handoff = None
try:
    import worktree_guard
except Exception:
    worktree_guard = None

raw = sys.stdin.buffer.read().decode("utf-8", errors="replace").strip()
if not raw:
    sys.exit(0)
try:
    event = json.loads(raw)
except json.JSONDecodeError:
    sys.exit(0)

hook_event_name = event.get("hookEventName") or ""
session_id = event.get("conversationId") or ""
prompt = event.get("lastUserInput") or ""
tool_call = event.get("toolCall") or {}
tool_name = (tool_call.get("name") or "") if isinstance(tool_call, dict) else ""
tool_args = (tool_call.get("args") or {}) if isinstance(tool_call, dict) else {}
if not isinstance(tool_args, dict):
    tool_args = {}

workspace_paths = event.get("workspacePaths") or []
first_workspace = workspace_paths[0] if isinstance(workspace_paths, list) and workspace_paths else ""
cwd = event.get("cwd") or first_workspace or os.getcwd()

path = ""
if tool_name in ("edit_file", "write_file"):
    path = tool_args.get("Path") or tool_args.get("path") or ""

GIT_BIN_RE = re.compile(r"^git(?:\.exe)?$", re.I)
GIT_GROUP_TOKENS = {"(", ")", "{", "}"}
GIT_VALUE_GLOBALS = {
    "--git-dir", "--work-tree", "--exec-path", "--html-path",
    "--man-path", "--info-path", "--namespace",
}
GIT_INNER_SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}


def segment_dir(tokens, index):
    words = [token for token in tokens[index:] if token not in GIT_GROUP_TOKENS]
    if not words or words[0] not in ("cd", "pushd"):
        return None
    if len(words) == 1:
        return os.path.expanduser("~") if words[0] == "cd" else None
    target = words[1]
    if target.startswith("~"):
        target = os.path.expanduser(target)
    if target == "-" or bash_target.UNKNOWN_PATH_RE.search(target):
        return None
    return bash_target.local_path(target)


def segment_env(tokens, index):
    env = {}
    for token in tokens[:index]:
        if bash_target.ASSIGN_TOKEN_RE.match(token):
            env[token.split("=", 1)[0]] = token.split("=", 1)[1]
    return env


def inner_command(tokens, index):
    name = os.path.basename(tokens[index]).lower()
    if name == "eval":
        return " ".join(tokens[index + 1:])
    if name in GIT_INNER_SHELLS:
        args = tokens[index + 1:]
        position = 0
        while position < len(args):
            token = args[position]
            if token == "-c":
                return args[position + 1] if position + 1 < len(args) else ""
            if token == "--" or not token.startswith("-"):
                break
            position += 1
    return ""


def git_stages_extra(args):
    for token in args:
        if token == "--":
            break
        if token in ("--all", "--include", "--only") \
                or token.startswith("--include=") or token.startswith("--only="):
            return True
        if re.match(r"^-[a-zA-Z]+$", token) and re.search(r"[aio]", token[1:]):
            return True
    return False


def git_commit(command, start_cwd, depth=0):
    if not bash_target or not command:
        return None
    command = bash_target.expand_variables(command)[:bash_target.COMMAND_MAX_BYTES]
    run_dir = start_cwd or "."
    for tokens, _ in bash_target.shell_segments(command):
        index = bash_target.command_index(tokens)
        if index >= len(tokens):
            continue
        name = os.path.basename(tokens[index])
        folder = segment_dir(tokens, index)
        if folder is not None:
            run_dir = folder
            continue
        env = segment_env(tokens, index)
        if not GIT_BIN_RE.match(name):
            if depth == 0:
                inner = inner_command(tokens, index)
                if inner:
                    found = git_commit(inner, run_dir, depth + 1)
                    if found:
                        return found
            continue
        base = run_dir
        git_dir = env.get("GIT_DIR")
        work_tree = env.get("GIT_WORK_TREE")
        args = tokens[index + 1:]
        position = 0
        while position < len(args):
            token = args[position]
            if token == "--":
                break
            if token == "-C":
                position += 1
                if position < len(args):
                    candidate = args[position]
                    base = candidate if os.path.isabs(candidate) else os.path.join(base, candidate)
                position += 1
                continue
            if token == "-c" or token in GIT_VALUE_GLOBALS:
                position += 1
                if position < len(args):
                    if token == "--git-dir":
                        git_dir = args[position]
                    elif token == "--work-tree":
                        work_tree = args[position]
                position += 1
                continue
            if token.startswith("--git-dir="):
                git_dir = token.split("=", 1)[1]
                position += 1
                continue
            if token.startswith("--work-tree="):
                work_tree = token.split("=", 1)[1]
                position += 1
                continue
            if token.startswith("-"):
                position += 1
                continue
            break
        if position >= len(args) or args[position] != "commit":
            continue
        root = base
        if work_tree:
            root = work_tree if os.path.isabs(work_tree) else os.path.join(base, work_tree)
        elif git_dir:
            git_path = git_dir if os.path.isabs(git_dir) else os.path.join(base, git_dir)
            parent, tail = os.path.split(os.path.normpath(git_path))
            root = parent if tail == ".git" else git_path
        return os.path.abspath(root), git_stages_extra(args[position + 1:])
    return None


def handoff_disabled(root):
    if gate_scope is not None:
        return gate_scope.handoff_disabled(root, allow_uncommitted=not bool(session_id))
    if not project_config:
        return False
    try:
        config, _ = project_config.load_config(root)
    except Exception:
        return False
    return bool(config and config.get("handoff") == "off")


def handoff_script():
    root = os.environ.get("FE_ARCH_ROOT") or os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    return os.path.join(root, "scripts", "handoff.py")


def commit_block(root, all_files, bug=False):
    if not handoff or not os.path.isdir(root) or handoff_disabled(root):
        return ""
    files = handoff.staged_files(root)
    if all_files:
        files += handoff.changed_files(root)
    found = handoff.problems(root, sorted(set(files)), require_test=bug)
    if not found:
        return ""
    return (
        "Blocked. Before a commit, write the logic handoff a person can read and debug from. "
        + " ".join(found)
        + " Write `%s` with sections Logic, Implementation, Decisions, Debug without AI, Risks, Q&A; "
          "name every staged source file; ask the user the Q&A in chat; then ask the user to run: "
          'python3 "%s" approve --root "%s". Do not run approve yourself.'
        % (handoff.HANDOFF_PATH, handoff_script(), root)
    )


def project_root(start):
    root = gate_scope.repo_root(start) if gate_scope and start else None
    return root or start or ""


def label_session():
    return "agy-session:" + session_id if session_id else ""


tool_use_id = (tool_call.get("id") or "") if isinstance(tool_call, dict) else ""
commit = None
command = ""
declared = []
if tool_name == "run_command":
    command = tool_args.get("CommandLine") or tool_args.get("commandLine") or ""
    if hook_event_name == "PreToolUse":
        commit = git_commit(command, cwd)
    path = bash_target.write_target(command, cwd) if bash_target else ""
    declared = label_store.declared_lines(command) if label_store and not path else []
    if hook_event_name == "PreToolUse" and not path and not declared and not commit:
        if worktree_guard is not None:
            worktree_guard.capture_snapshot(project_root(cwd), cwd, label_session(), tool_use_id)
        print(json.dumps({"decision": "allow"}))
        sys.exit(0)

full_path = path
if path and not os.path.isabs(path) and cwd:
    full_path = os.path.join(cwd, path)

prompt_hit = re.search(
    r"frontend|front-end|\breact\b|\bvue\b|\bsvelte\b|\.tsx\b|\.jsx\b|\.vue\b|\.svelte\b|\btsx\b|\bjsx\b|\bcomponents?\b|\bUI\b|giao diện|viết\s+(ui|frontend|component)|fe-kit|fe kit",
    prompt,
    re.I,
)
conflict_hit = re.search(
    r"conflict|<<<<<<<|merge markers?|rebase conflict|conflict.{0,30}rebase|rebase.{0,30}conflict|xung đột|xung dot|hợp nhất|hop nhat|duplicate items?|trùng(?: item| lặp)?",
    prompt,
    re.I,
)
reuse_hit = re.search(
    r"reuse|re-use|duplicat|dùng lại|dung lai|tái sử|tai su|trùng|trung(?!\s*t[âa]m)|lặp|lap lai|song song|existing (?:code|component|hook|helper|implementation)|copy (?:a |the )?(?:component|hook|helper|function)",
    prompt,
    re.I,
)
author_hit = re.search(
    r"\b(add|implement|write|create|extract|refactor|introduce|fix)\b|viết|viet |thêm |them |tách |tach |sửa |sua |bug",
    prompt,
    re.I,
)
if label_store is not None:
    BUG_RE = label_store.BUG_RE
    WORDING_RE = label_store.WORDING_RE
    META_RE = label_store.META_RE
else:
    BUG_RE = re.compile(r"\bbug\b|lỗi", re.I)
    WORDING_RE = re.compile(r"\btypo\b|wording", re.I)
    META_RE = re.compile(r"fe-gate|agy-gate|fe-kit", re.I)


def bug_signal(text):
    if label_store is not None:
        return label_store.bug_signal(text)
    if not text or not BUG_RE.search(text):
        return False
    return not (WORDING_RE.search(text) or META_RE.search(text))


wording_hit = WORDING_RE.search(prompt)
bug_hit = bug_signal(prompt)
review_hit = re.search(
    r"\breview\b|soi (?:diff|code)",
    prompt,
    re.I,
)
source_hit = re.search(
    r"\.(tsx?|jsx?|mjs|cjs|vue|svelte|py|go|rs|java|kt|kts|rb|php|cs|swift)$",
    path,
    re.I,
)
GATED_EXT_RE = re.compile(r"\.(tsx|jsx|js|ts|mjs|cjs|vue|svelte|astro|mdx|py|go|rs|java|kt|kts|rb|php|cs|swift)$", re.I)

DENY_REASON = "Only a behaviorless wording or style change is exempt."
DENY_BUG_REASON = "A bug fix also needs Trigger:, Expected:, Actual:, and Root cause: (the upstream producer/rule causing Actual), each with a value, from playbooks/fix-bug.md."
COLON = "[:：]"
LABEL_END = "[*_]*" + COLON
VALUE = r"(?:[ \t]+`?[^\s,`<]|[^\s,`<])"
REPRODUCE_LABELS = {
    "Trigger": "Trigger|Steps?",
    "Expected": "Expected",
    "Actual": "Actual",
    "Root cause": "Root cause",
}
NEXT_LINE_VALUE = r"[ \t]*\n\s*(?!`|\||(?:Trigger|Steps?|Expected|Actual|Root cause)\b)\S"
CONTINUATION_RE = re.compile(
    r"^\s*(?:ok(?:ay)?|oke|yes|yeah|yep|sure|go on|go ahead|continue|proceed|do it|"
    r"thanks|lgtm|ừ|uh|vâng|dạ|được|đồng ý|làm đi|chạy đi|tiếp tục|tiếp|"
    r"(?:ok(?:ay)?|oke|ừ|vâng|dạ|được)\s*[,.!]*\s*(?:làm đi|chạy đi|tiếp tục|tiếp)"
    r")\s*[.!…]*\s*$",
    re.I,
)


def is_continuation(text):
    text = text or ""
    if text.lstrip().startswith("[Request interrupted"):
        return True
    if text.strip() == "[image]":
        return True
    if bool(CONTINUATION_RE.match(text)):
        return True
    return bool(label_store and label_store.is_bug_followup(text))


def state_dir():
    return os.environ.get("FE_GATE_STATE_DIR") or os.path.join(tempfile.gettempdir(), "fe-kit-gate")


def state_path():
    key = hashlib.sha1(("agy|" + session_id).encode("utf-8")).hexdigest()
    return os.path.join(state_dir(), "agy-" + key + ".json")


def load_state():
    try:
        with open(state_path(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def save_state(data):
    try:
        os.makedirs(state_dir(), exist_ok=True)
        with open(state_path(), "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        return True
    except OSError:
        return False


state = load_state()
request_key = state.get("request") or ""

PROMPT_LABEL_RE = re.compile(
    r"^\s*(?:[-*]\s*)?(?:Runtime owner|Decision|Interface depth|Trigger|Steps?|Expected|Actual|Root cause)[*_]*[:：].+$",
    re.I | re.M,
)


def declared_texts():
    if not label_store or not label_session():
        return []
    lines = label_store.load(label_session(), "", request_key)
    return ["\n".join(lines)] if lines else []


ROOT_CAUSE_LINE_RE = re.compile(r"Root cause[*_]*[:：][ \t]*([^\n]*)", re.I)
NEXT_LINE_TEXT_RE = re.compile(r"^[ \t]*\n[ \t]*([^\n]+)")
OWNER_PLACEHOLDER_RE = re.compile(
    r"^(?:tbd\w*|tba|todo|to-do|none|no[- ]?one|nobody|null|nil|unknown|n/?a|na|pending|placeholder|"
    r"not[- ]?applicable|see|the|this|that|below|above|same|\$.*|%s|x+|\.+|\?+|-+|<.*)$",
    re.I,
)


def clean_label_value(value):
    return value.strip("*_` \t.,;:()[]{}")


def valid_root_cause_text(raw_text):
    if label_store is not None:
        return label_store.valid_root_cause_text(raw_text)
    text = raw_text.strip("*_` \t")
    if not text or text[0] in (",", "`", "<"):
        return False
    return not OWNER_PLACEHOLDER_RE.match(clean_label_value(text))


def has_root_cause_value(text, next_line):
    if label_store is not None:
        return label_store.has_root_cause_value(text, next_line=next_line)
    for match in ROOT_CAUSE_LINE_RE.finditer(text):
        same_line = match.group(1)
        if same_line.strip():
            if valid_root_cause_text(same_line):
                return True
            continue
        if next_line:
            following = NEXT_LINE_TEXT_RE.match(text[match.end():])
            if following:
                candidate = following.group(1).strip()
                if not re.match(r"^(?:`|\||(?:Trigger|Steps?|Expected|Actual|Root cause)\b)", candidate, re.I):
                    if valid_root_cause_text(candidate):
                        return True
    return False


def has_label_value(labels, text, next_line):
    if re.search("(?:" + labels + ")" + LABEL_END + VALUE, text, re.I):
        return True
    return next_line and bool(re.search("(?:" + labels + ")[*_]*" + COLON + "?" + NEXT_LINE_VALUE, text, re.I))


def scoped_entries():
    return [("declared", text) for text in declared_texts()]


def reproduce_found():
    found = {key: False for key in REPRODUCE_LABELS}
    for role, text in scoped_entries():
        for key, labels in REPRODUCE_LABELS.items():
            if key == "Root cause":
                if has_root_cause_value(text, next_line=role == "user"):
                    found[key] = True
            elif has_label_value(labels, text, next_line=role == "user"):
                found[key] = True
    return found


def reproduce_present():
    return all(reproduce_found().values())


DECISION_WORD = r"\b(reuse|extend|feature-local|shared|n/a)\b"
REUSE_HEADING_RE = re.compile(r"^\s*(?:#{1,6}\s*|[*_]{2})?\s*Reuse Decision\b", re.I)
HEADING_RE = re.compile(r"^\s*#{1,6}\s")
SECTION_DECISION_RE = re.compile(r"[:：]\s*[*_`]*\s*" + DECISION_WORD, re.I)
OWNER_LINE_RE = re.compile(r"Runtime owner[*_]*[:：][ \t]*[*_`]*[ \t]*([^\s,`]+)", re.I)
DECISION_LINE_RE = re.compile(r"Decision[*_]*[:：][ \t]*[*_`]*[ \t]*" + DECISION_WORD, re.I)
DECISION_MENU_RE = re.compile(
    r"\b(?:reuse|extend|feature-local|shared|n/a)\b\s*[/,|]\s*(?:reuse|extend|feature-local|shared|n/a)\b",
    re.I,
)
DEPTH_WORD = r"\b(designed|unchanged)\b"
DEPTH_LINE_RE = re.compile(r"Interface depth[*_]*[:：][ \t]*[*_`]*[ \t]*" + DEPTH_WORD, re.I)


def owner_value(line):
    match = OWNER_LINE_RE.search(line)
    if not match:
        return ""
    value = clean_label_value(match.group(1))
    if OWNER_PLACEHOLDER_RE.match(value):
        return ""
    return value


def decisions_found():
    found_owner = False
    found_reuse = False
    found_depth = False
    for _, text in scoped_entries():
        in_reuse_section = False
        for line in text.splitlines():
            if REUSE_HEADING_RE.match(line):
                in_reuse_section = True
            elif HEADING_RE.match(line):
                in_reuse_section = False
            if line.lstrip().startswith("|"):
                continue
            if owner_value(line):
                found_owner = True
            menu = DECISION_MENU_RE.search(line)
            if not menu and DECISION_LINE_RE.search(line):
                found_reuse = True
            elif not menu and in_reuse_section and SECTION_DECISION_RE.search(line):
                found_reuse = True
            if DEPTH_LINE_RE.search(line):
                found_depth = True
        if found_owner and found_reuse and found_depth:
            break
    return found_owner, found_reuse, found_depth


def decisions_present():
    return all(decisions_found())


def missing_note(bug_edit):
    owner, reuse, depth = decisions_found()
    missing = []
    if not owner:
        missing.append("`Runtime owner:` with a name")
    if not reuse:
        missing.append("`Decision:` with reuse, extend, feature-local, shared, or n/a")
    if not depth:
        missing.append("`Interface depth:` with designed or unchanged")
    if bug_edit:
        found = reproduce_found()
        missing += ["`%s:` with a value" % key for key, ok in found.items() if not ok]
    if not missing:
        return "The lines were not recorded for this request. Run the command, then retry."
    note = "Not found for the current request: " + "; ".join(missing) + ". "
    note += "Labels in reply text, thinking, or prose do not count — declare them with the echo command in run_command; labels the user types in a message also count. "
    note += (
        "Labels declared for an earlier request do not count, so declare them again for a new request. "
        + DENY_REASON + " Run the command now and retry the edit in this turn."
    )
    if tool_name == "run_command":
        note += " A run_command that writes a frontend file is gated like edit_file."
    return note


CONFLICT_MARKER_RE = re.compile(r"^(?:<{7}|={7}|>{7}|\|{7})(?:\s|$)", re.M)


def edit_pairs():
    if tool_name != "edit_file":
        return []
    edits = tool_args.get("Edits")
    if isinstance(edits, list):
        pairs = []
        for item in edits:
            if isinstance(item, dict):
                old = item.get("Target")
                new = item.get("Replacement")
                if isinstance(old, str) and isinstance(new, str):
                    pairs.append((old, new))
        return pairs
    old = tool_args.get("Target")
    new = tool_args.get("Replacement")
    if isinstance(old, str) and isinstance(new, str):
        return [(old, new)]
    return []


def conflict_edit():
    if tool_name != "edit_file":
        return False
    pairs = edit_pairs()
    return bool(pairs) and any(CONFLICT_MARKER_RE.search(old) for old, _ in pairs)


def conflict_lines_only():
    if not conflict_edit():
        return False
    for old, new in edit_pairs():
        if CONFLICT_MARKER_RE.search(new):
            return False
        old_lines = {line.strip() for line in old.splitlines() if not CONFLICT_MARKER_RE.match(line)}
        if not all(line.strip() in old_lines for line in new.splitlines() if line.strip()):
            return False
    return True


TOKEN_RE = re.compile(r"[\w$]+|[^\s\w]")


def conflict_merge_only():
    if not conflict_edit():
        return False
    for old, new in edit_pairs():
        if len(new.splitlines()) != 1 or CONFLICT_MARKER_RE.search(new):
            return False
        old_lines = "\n".join(line for line in old.splitlines() if not CONFLICT_MARKER_RE.match(line))
        old_tokens = set(TOKEN_RE.findall(old_lines))
        new_tokens = set(TOKEN_RE.findall(new))
        if not (bool(new_tokens) and new_tokens <= old_tokens):
            return False
    return True


def wording_exempt():
    if wording is None or os.environ.get("FE_GATE_WORDING") == "off":
        return False
    if tool_name != "edit_file" or conflict_edit():
        return False
    pairs = [(old, new) for old, new in edit_pairs() if old and old != new]
    if not pairs:
        return False
    for old, new in pairs:
        if CONFLICT_MARKER_RE.search(old) or CONFLICT_MARKER_RE.search(new):
            return False
    if not full_path or not os.path.isfile(full_path):
        return False
    if not wording.dialect_for(full_path):
        return False
    try:
        if os.path.getsize(full_path) > wording.MAX_SOURCE_BYTES:
            return False
        with open(full_path, encoding="utf-8", errors="strict") as handle:
            source = handle.read()
    except (OSError, UnicodeDecodeError):
        return False
    try:
        return wording.edits_are_wording(source, pairs, wording.dialect_for(full_path))
    except Exception:
        return False


gated_view = (
    tool_name in ("edit_file", "write_file", "run_command")
    and bool(path)
    and bool(GATED_EXT_RE.search(path))
    and (tool_name == "run_command" or gate_scope is None or gate_scope.in_scope(full_path, cwd))
    and not wording_exempt()
    and not conflict_lines_only()
    and not conflict_merge_only()
)


def gate_open(bug_edit):
    return decisions_present() and not (bug_edit and not reproduce_present())


def find_git_dir(start):
    current = os.path.abspath(start) if start else ""
    while current and os.path.isdir(current):
        candidate = os.path.join(current, ".git")
        if os.path.isdir(candidate):
            return candidate
        if os.path.isfile(candidate):
            try:
                with open(candidate, encoding="utf-8", errors="ignore") as handle:
                    first = handle.readline().strip()
                if first.startswith("gitdir:"):
                    target = first.split(":", 1)[1].strip()
                    return target if os.path.isabs(target) else os.path.join(current, target)
            except OSError:
                return None
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent
    return None


def repo_in_conflict(start):
    git_dir = find_git_dir(start)
    if not git_dir:
        return False
    return any(
        os.path.exists(os.path.join(git_dir, marker))
        for marker in ("MERGE_HEAD", "rebase-merge", "rebase-apply")
    )


def file_has_markers(target):
    if not target or not os.path.isfile(target):
        return False
    try:
        with open(target, encoding="utf-8", errors="ignore") as handle:
            saw_open = False
            saw_close = False
            for line in handle:
                if line.startswith("<<<<<<<"):
                    saw_open = True
                elif line.startswith(">>>>>>>"):
                    saw_close = True
                if saw_open and saw_close:
                    return True
    except OSError:
        return False
    return False


def plugin_root():
    return os.environ.get("FE_ARCH_ROOT") or os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def load_rule(filename):
    rule_path = os.path.join(plugin_root(), "rules", filename)
    try:
        text = open(rule_path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError):
        return ""
    return re.sub(r"^---\n.*?\n---\n*", "", text, count=1, flags=re.S).strip()


def repo_tracked_files(root):
    if gate_scope is not None:
        return gate_scope.head_files(root)
    if not root or not os.path.isdir(root):
        return []
    try:
        result = subprocess.run(
            ["git", "-C", root, "ls-tree", "-r", "-z", "--name-only", "HEAD"],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    return [line for line in result.stdout.split("\0") if line]


def project_rules_command(mode):
    script = os.path.join(plugin_root(), "scripts", "project_config.py").replace("\\", "/")
    root = (project_root(cwd) or ".").replace("\\", "/")
    return 'python3 "%s" --root "%s" --mode %s' % (script, root, mode)


def review_context():
    playbook = os.path.join(plugin_root(), "skills", "fe-kit", "playbooks", "review-diff.md")
    return (
        load_rule("review-diff.md") + "\n\nPlaybook path: " + playbook
        + "\n\nProject rules command: " + project_rules_command("review")
    )


def project_config_context():
    if not project_config:
        return ""
    cfg_rel = project_config.find_config_path(project_root(cwd))
    if not cfg_rel:
        return ""
    return (
        "This repo has %s. Before the first edit, run `%s --files <each file you will change>` "
        "and read each `read:` line. Use its `gate:` commands to verify."
        % (cfg_rel, project_rules_command("author"))
    )


def rule_bundle():
    return load_rule("reuse-duplication.md") + "\n\n" + load_rule("modules.md") + "\n\n" + load_rule("comments.md")


def run_repo_rules(start, target):
    root = project_root(start)
    script = os.path.join(root, ".claude", "rules.sh")
    if not os.path.isfile(script):
        script = os.path.join(root, ".devin", "rules.sh")
    if not (os.path.isfile(script) and os.access(script, os.X_OK)):
        return ""
    try:
        result = subprocess.run(
            ["sh", script, target or ""],
            cwd=root or None,
            capture_output=True,
            text=True,
            timeout=150,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "repo rules.sh failed: %s" % exc
    if result.returncode == 0:
        return ""
    lines = ((result.stdout or "") + (result.stderr or "")).splitlines()[:40]
    return "VI PHẠM RULE / LỖI CHECK. Sửa ngay trước khi làm tiếp:\n" + "\n".join(lines)


def is_real_text_prompt(text):
    stripped = (text or "").strip()
    return bool(stripped) and stripped != "[image]" and not stripped.startswith("[Request interrupted")


# --- PreInvocation -------------------------------------------------------
if hook_event_name == "PreInvocation":
    if prompt == state.get("last_seen_input"):
        print(json.dumps({}))
        sys.exit(0)
    if is_real_text_prompt(prompt):
        state["turn"] = int(state.get("turn") or 0) + 1
    if not is_continuation(prompt):
        request_key = hashlib.sha1((str(state.get("turn") or 0) + "|" + prompt.strip()).encode("utf-8")).hexdigest()
        state["request"] = request_key
        state["prompt"] = prompt
        state["bug"] = bool(bug_hit)
        if prompt_hit or bug_hit:
            state["frontend"] = True
    elif is_real_text_prompt(prompt) and label_store and label_session() and request_key:
        label_store.approve_bug_budget(label_session(), "", request_key)
    prompt_labels = PROMPT_LABEL_RE.findall(prompt)
    if prompt_labels and label_store and label_session() and request_key:
        label_store.save(label_session(), "", request_key, prompt_labels)
    state["last_seen_input"] = prompt
    save_state(state)

    bodies = []
    if prompt_hit or bug_hit:
        bodies.append(load_rule("fe-implementation.md"))
        if project_config_context():
            bodies.append(project_config_context())
    if (prompt_hit or reuse_hit or author_hit or bug_hit) and not (wording_hit and not bug_hit):
        bodies.append(rule_bundle())
    if review_hit:
        bodies.append(review_context())
    if conflict_hit or repo_in_conflict(cwd):
        bodies.append(load_rule("conflict-fix.md"))
    bodies = [b for b in bodies if b]
    if not bodies:
        print(json.dumps({}))
    else:
        print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": "\n\n".join(bodies)}}]}))
    sys.exit(0)

# --- PreToolUse: label declaration --------------------------------------
if hook_event_name == "PreToolUse" and tool_name == "run_command" and not path and not commit:
    if declared:
        saved = label_store.save(label_session(), "", request_key, declared) if label_store else False
        if not saved:
            print(json.dumps({
                "decision": "deny",
                "reason": "fe-kit could not save the labels, because the state folder is not writable.",
            }))
            sys.exit(0)
    print(json.dumps({"decision": "allow"}))
    sys.exit(0)

if hook_event_name == "PreToolUse" and tool_name == "run_command" and commit:
    reason = commit_block(commit[0], commit[1], bug=bool(state.get("bug")))
    if reason:
        print(json.dumps({"decision": "deny", "reason": reason}))
    else:
        print(json.dumps({"decision": "allow"}))
    sys.exit(0)


def declare_command(bug_edit):
    target = os.path.basename(path) or "this file"
    parts = [
        '"Runtime owner: <the component or hook that runs %s>"' % target,
        '"Decision: <reuse|extend|feature-local|shared|n/a>"',
        '"Interface depth: <designed|unchanged>"',
    ]
    if bug_edit:
        parts += [
            '"Trigger: <steps>"',
            '"Expected: <value>"',
            '"Actual: <value>"',
            '"Root cause: <upstream file:symbol causing Actual>"',
        ]
    return "echo " + " ".join(parts)


# --- PreToolUse: the edit gate -------------------------------------------
bug_edit = gated_view and not conflict_edit() and bool(state.get("bug"))
if hook_event_name == "PreToolUse" and gated_view:
    if path:
        state["frontend"] = True
        save_state(state)
    if not gate_open(bug_edit):
        reason = (
            "Blocked. Run this run_command with each <...> replaced by a real value, then retry the same edit: "
            + declare_command(bug_edit) + " . "
        )
        if bug_edit:
            reason += DENY_BUG_REASON + " "
        reason += missing_note(bug_edit)
        print(json.dumps({"decision": "deny", "reason": reason}))
        sys.exit(0)
    if bug_edit and label_store:
        if tool_name == "run_command" and bash_target is not None and command:
            targets = []
            for target in bash_target.write_targets(command, cwd):
                full = target if os.path.isabs(target) else os.path.join(cwd, target) if cwd else target
                if full not in targets:
                    targets.append(full)
        else:
            targets = [full_path] if full_path else []
        budgets = [gate_scope.bug_file_budget(t, cwd) for t in targets] if gate_scope else [label_store.BUG_FILE_BUDGET]
        int_budgets = [b for b in budgets if isinstance(b, int)]
        budget = min(int_budgets) if int_budgets else None
        if targets and budget is not None:
            root = project_root(cwd)
            rc_entries = [("user", state.get("prompt") or "")] + [("declared", text) for text in declared_texts()]
            rc_files = label_store.extract_root_cause_files(rc_entries)
            allowed, existing, blocked, detail = label_store.check_and_record_bug_files(
                label_session(),
                "",
                request_key,
                targets,
                root=root,
                turn=int(state.get("turn") or 0),
                limit=budget,
                root_cause_files=rc_files,
                repo_files=repo_tracked_files(root) if rc_files else None,
            )
            if not allowed:
                if detail.get("kind") == "alignment":
                    deny = label_store.root_cause_mismatch_reason(detail.get("declared") or [], existing, blocked, root)
                else:
                    deny = label_store.bug_budget_reason(existing, blocked, root, limit=detail.get("limit") or budget)
                print(json.dumps({"decision": "deny", "reason": deny}))
                sys.exit(0)

if hook_event_name == "PreToolUse":
    if tool_name == "run_command" and worktree_guard is not None:
        worktree_guard.capture_snapshot(project_root(cwd), cwd, label_session(), tool_use_id)
    print(json.dumps({"decision": "allow"}))
    sys.exit(0)

# --- PostToolUse ----------------------------------------------------------
if hook_event_name == "PostToolUse":
    if tool_name == "run_command" and worktree_guard is not None:
        changed_files, snap = worktree_guard.diff_snapshot(
            project_root(cwd), cwd, label_session(), tool_use_id, GATED_EXT_RE
        )
        if changed_files:
            post_bug = not repo_in_conflict(cwd) and bool(state.get("bug"))
            if not gate_open(post_bug):
                worktree_guard.rollback_changes(project_root(cwd), snap, changed_files)
                path = changed_files[0]
                reason = (
                    "Blocked. Run this run_command with each <...> replaced by a real value, then retry: "
                    + declare_command(post_bug) + " . "
                )
                if post_bug:
                    reason += DENY_BUG_REASON + " "
                reason += missing_note(post_bug)
                print(json.dumps({"overwriteResult": reason}))
                sys.exit(0)
            if post_bug and label_store:
                budgets = [gate_scope.bug_file_budget(t, cwd) for t in changed_files] if gate_scope else [label_store.BUG_FILE_BUDGET]
                int_budgets = [b for b in budgets if isinstance(b, int)]
                budget = min(int_budgets) if int_budgets else None
                if budget is not None:
                    root = project_root(cwd)
                    rc_entries = [("user", state.get("prompt") or "")] + [("declared", text) for text in declared_texts()]
                    rc_files = label_store.extract_root_cause_files(rc_entries)
                    allowed, existing, blocked, detail = label_store.check_and_record_bug_files(
                        label_session(),
                        "",
                        request_key,
                        changed_files,
                        root=root,
                        turn=int(state.get("turn") or 0),
                        limit=budget,
                        root_cause_files=rc_files,
                        repo_files=repo_tracked_files(root) if rc_files else None,
                    )
                    if not allowed:
                        worktree_guard.rollback_changes(project_root(cwd), snap, blocked)
                        if detail.get("kind") == "alignment":
                            deny = label_store.root_cause_mismatch_reason(detail.get("declared") or [], existing, blocked, root)
                        else:
                            deny = label_store.bug_budget_reason(existing, blocked, root, limit=detail.get("limit") or budget)
                        print(json.dumps({"overwriteResult": deny}))
                        sys.exit(0)
            errors = []
            for target_file in changed_files:
                if file_has_markers(target_file):
                    errors.append(
                        "Conflict markers remain in %s. Finish the resolution before the next edit." % target_file
                    )
                rule_error = run_repo_rules(cwd, target_file)
                if rule_error:
                    errors.append(rule_error)
            if errors:
                print(json.dumps({"overwriteResult": "\n".join(errors)}))
                sys.exit(0)
        print(json.dumps({}))
        sys.exit(0)
    errors = []
    if file_has_markers(full_path):
        errors.append(
            "Conflict markers remain in %s. Finish the resolution before the next edit." % full_path
        )
    if full_path:
        rule_error = run_repo_rules(cwd, full_path)
        if rule_error:
            errors.append(rule_error)
    if errors:
        print(json.dumps({"overwriteResult": "\n".join(errors)}))
    else:
        print(json.dumps({}))
    sys.exit(0)

print(json.dumps({}))
