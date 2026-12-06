import glob
import hashlib
import json
import os
import re
import sys
import subprocess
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

# The hook payload is UTF-8. Windows Python decodes stdin as cp1252 by default, which breaks Vietnamese prompts.
raw = sys.stdin.buffer.read().decode("utf-8", errors="replace").strip()
if not raw:
    sys.exit(0)
try:
    event = json.loads(raw)
except json.JSONDecodeError:
    sys.exit(0)

name = event.get("hook_event_name") or ""
prompt = event.get("prompt") or ""
tool_name = event.get("tool_name") or ""
tool_input = event.get("tool_input") or {}
path = ""
if isinstance(tool_input, dict):
    path = tool_input.get("file_path") or tool_input.get("path") or ""

cwd = event.get("cwd") or ""

GIT_BIN_RE = re.compile(r"^git(?:\.exe)?$", re.I)
GIT_GROUP_TOKENS = {"(", ")", "{", "}"}
GIT_VALUE_GLOBALS = {"--git-dir", "--work-tree", "--exec-path", "--html-path",
                     "--man-path", "--info-path", "--namespace"}
GIT_INNER_SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}

def segment_dir(tokens, index):
    # Folder a `cd`/`pushd` segment enters; None when it is unreadable or not a cd.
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
    # NAME=value assignments before the command token (e.g. GIT_DIR=/x/.git).
    env = {}
    for token in tokens[:index]:
        if bash_target.ASSIGN_TOKEN_RE.match(token):
            env[token.split("=", 1)[0]] = token.split("=", 1)[1]
    return env

def inner_command(tokens, index):
    # Command text a wrapper runs: bash -c 'cmd' or eval 'cmd'; "" when none.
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
    # True when commit flags change more files than the index holds: -a/--all stages
    # every tracked change, -i/--include and -o/--only commit files the index never
    # staged. Either way the staged-only handoff check is not enough.
    for token in args:
        if token == "--":
            break
        if token in ("--all", "--include", "--only") \
                or token.startswith("--include=") or token.startswith("--only="):
            return True
        if re.match(r"^-[a-zA-Z]+$", token) and re.search(r"[aio]", token[1:]):
            return True
    return False

def git_commit(command, cwd, depth=0):
    # (repo root, stages extra files) when the command runs git commit, else None.
    if not bash_target or not command:
        return None
    command = bash_target.expand_variables(command)[:bash_target.COMMAND_MAX_BYTES]
    run_dir = cwd or "."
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
            # One recursion level unwraps `bash -c 'git commit ...'`/`eval '...'`.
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
                # Unknown globals are skipped; an unknown value-taking one (e.g.
                # --exec-path /x) leaves its value looking like the subcommand.
                position += 1
                continue
            break
        # The subcommand is the first positional. Past `commit`, -C/-c mean
        # --reuse-message/--reedit-message, never a directory switch.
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
        return gate_scope.handoff_disabled(root, allow_uncommitted=not bool(event.get("session_id")))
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

def label_session():
    # omp writes a new transcript file on every call, so the session id comes first.
    session = event.get("session_id") or ""
    if session:
        return "session:" + session
    transcript = event.get("transcript_path") or ""
    return "transcript:" + os.path.normcase(os.path.abspath(transcript)) if transcript else ""

def project_root(start):
    env_root = os.environ.get("CLAUDE_PROJECT_DIR") or ""
    if env_root and os.path.isdir(env_root):
        return env_root
    root = gate_scope.repo_root(start) if gate_scope and start else None
    return root or start or ""

def _session_state_dir():
    return os.environ.get("FE_GATE_STATE_DIR") or os.path.join(tempfile.gettempdir(), "fe-kit-gate")

def _session_state_path():
    sid = event.get("session_id") or ""
    if not sid:
        return ""
    key = hashlib.sha1(("fe|" + sid).encode("utf-8")).hexdigest()
    return os.path.join(_session_state_dir(), "fe-" + key + ".json")

def load_session_state():
    sp = _session_state_path()
    if not sp:
        return {}
    try:
        with open(sp, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}

def save_session_state(data):
    sp = _session_state_path()
    if not sp:
        return False
    try:
        os.makedirs(_session_state_dir(), exist_ok=True)
        tmp = sp + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        os.replace(tmp, sp)
        return True
    except OSError:
        return False

session_state = load_session_state()

tool_use_id = event.get("tool_use_id") or ""
commit = None
command = ""
declared = []
if tool_name == "Bash" and isinstance(tool_input, dict):
    command = tool_input.get("command") or ""
    if name == "PreToolUse":
        commit = git_commit(command, cwd)
    path = bash_target.write_target(command, cwd) if bash_target else ""
    declared = label_store.declared_lines(command) if label_store and not path else []
    if name == "PreToolUse" and not path and not declared and not commit:
        # Snapshot the worktree before any non-declaration Bash command runs so PostToolUse can
        # detect and roll back dynamic scripts or redirects that evade static parsing.
        if worktree_guard is not None:
            worktree_guard.capture_snapshot(project_root(cwd), cwd, label_session(), tool_use_id)
        # A rejected declaration must say why, or the agent runs it again and reads the same deny.
        if label_store and label_store.LABEL_RE.search(command):
            note = "fe-kit could not read a declaration from this command. " + (
                label_store.declaration_problem(command)
                or 'Run one plain echo with quoted labels: echo "Runtime owner: OrderForm" "Decision: reuse"'
            )
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}))
        sys.exit(0)

full_path = path
if path and not os.path.isabs(path) and cwd:
    full_path = os.path.join(cwd, path)

prompt_hit = re.search(
    r"frontend|front-end|\breact\b|\bvue\b|\bsvelte\b|\.tsx\b|\.jsx\b|\.vue\b|\.svelte\b|\btsx\b|\bjsx\b|\bcomponents?\b|\bUI\b|giao diện|viết\s+(ui|frontend|component)|fe-kit|fe kit|skill://fe-kit",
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
    # A broken install degrades to the narrowest signal rather than dying at startup.
    BUG_RE = re.compile(r"\bbug\b|lỗi", re.I)
    WORDING_RE = re.compile(r"\btypo\b|wording", re.I)
    META_RE = re.compile(r"fe-gate|fe-kit", re.I)

def bug_signal(text):
    # label_store carries the widened symptom vocabulary (crash, exception, fails, stuck,
    # không lưu/gọi/gửi/cập nhật, bị lệch/lặp, ra null/undefined/NaN); it is the one owner
    # of this logic so the two gates cannot drift apart again.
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
path_hit = re.search(r"\.(tsx|jsx|vue|svelte)$", path, re.I)
source_hit = re.search(
    r"\.(tsx?|jsx?|mjs|cjs|vue|svelte|py|go|rs|java|kt|kts|rb|php|cs|swift)$",
    path,
    re.I,
)
def transcript_lines(path):
    if not path or not os.path.isfile(path):
        return []
    try:
        handle = open(path, encoding="utf-8", errors="ignore")
    except OSError:
        return []
    with handle:
        return handle.readlines()

DENY_REASON = "Only a behaviorless wording or style change is exempt."
DENY_BUG_REASON = "A bug fix also needs Trigger:, Expected:, Actual:, and Root cause: (the upstream producer/rule causing Actual), each with a value, from playbooks/fix-bug.md."
REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
# A Japanese IME types the full-width colon.
COLON = "[:：]"
# A label can be bold or italic, as in **Decision**: or _Decision_:.
LABEL_END = "[*_]*" + COLON
# A value starts after the colon. A comma, or a backquote right after the colon, is prose that names the field.
VALUE = r"(?:[ \t]+`?[^\s,`<]|[^\s,`<])"
REPRODUCE_LABELS = {
    "Trigger": "Trigger|Steps?",
    "Expected": "Expected",
    "Actual": "Actual",
    "Root cause": "Root cause",
}
# A person can end a line with the label and put the value on the next line.
NEXT_LINE_VALUE = r"[ \t]*\n\s*(?!`|\||(?:Trigger|Steps?|Expected|Actual|Root cause)\b)\S"
# A short reply continues the current task. Anything else starts a new task, so old labels do not count.
CONTINUATION_RE = re.compile(
    r"^\s*(?:"
    r"ok(?:ay|i|ie)?(?:\s+(?:nhé|nha|nhe|bạn|ạ|đi|làm tiếp(?: đi)?))?|"
    r"oke|yes|yeah|yep|sure|go on|go ahead|continue|proceed|do it|"
    r"thanks|lgtm|ừ|uh|vâng|dạ|đồng ý|"
    r"được(?:\s+(?:nhé|nha|nhe|ạ|rồi|đấy))?|"
    r"(?:cứ\s+)?(?:làm|đi)?\s*tiếp(?:\s*(?:đi|nhé|nha|tục))?|"
    r"(?:làm|chạy|sửa|đi)\s+(?:tiếp|đi)(?:\s*(?:đi|nhé))?"
    r")\s*[.!…]*\s*$",
    re.I,
)

def entry_texts(entry):
    message = entry.get("message")
    if not isinstance(message, dict):
        return []
    content = message.get("content")
    if isinstance(content, str):
        return [content]
    if not isinstance(content, list):
        return []
    # The transcript keeps the thinking text that the user sees as a summary, so it counts as authored too.
    texts = []
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            texts.append(block.get("text") or "")
        elif block.get("type") == "thinking":
            texts.append(block.get("thinking") or "")
    return texts

def entry_blocks(entry):
    message = entry.get("message")
    if not isinstance(message, dict):
        return []
    content = message.get("content")
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict)]

def entry_bash_calls(entry):
    calls = []
    for block in entry_blocks(entry):
        if block.get("type") != "tool_use" or block.get("name") != "Bash":
            continue
        tool_input = block.get("input")
        if isinstance(tool_input, dict):
            calls.append((block.get("id") or "", tool_input.get("command") or ""))
    return calls

def entry_tool_results(entry):
    results = []
    for block in entry_blocks(entry):
        if block.get("type") == "tool_result":
            results.append((block.get("tool_use_id") or "", block.get("is_error") is True))
    return results

def entry_request_id(entry):
    # Claude Code writes the prompt UUID on every entry of a turn. uuid is the older stable id.
    for key in ("promptId", "uuid"):
        value = entry.get(key)
        if isinstance(value, str) and value:
            return value
    return ""

_TRANSCRIPT_CACHE = {}

def parse_transcript(path):
    # A line the host is still writing is not a declaration. It is not authored text either.
    # One hook process parses the same file many times, so the parsed list is cached by mtime and size.
    if not path or not os.path.isfile(path):
        return []
    try:
        stat = os.stat(path)
    except OSError:
        return []
    key = (path, stat.st_mtime_ns, stat.st_size)
    cached = _TRANSCRIPT_CACHE.get(key)
    if cached is not None:
        return cached
    entries = []
    for line in transcript_lines(path):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    if len(_TRANSCRIPT_CACHE) > 8:
        _TRANSCRIPT_CACHE.clear()
    _TRANSCRIPT_CACHE[key] = entries
    return entries

def transcript_signature(path):
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size

# The host writes these as user entries, but no person typed them. They do not start a request.
HOST_NOTICE_RE = re.compile(
    r"<(?:task-notification|command-name|command-message|command-args|local-command-[a-z-]+|"
    r"bash-input|bash-stdout|bash-stderr|bash-exit-code|total_tokens|user-prompt-submit-hook|"
    r"post-tool-use-hook|mcp-resource-update|mcp-polling-update|agent-message|teammate-message|"
    r"cross-session-message|ide_selection|ide_opened_file|wake|tick|slack-ping)\b"
)
COMMAND_ARGS_RE = re.compile(r"<command-args>(.*?)</command-args>", re.S)

def typed_by_person(entry):
    origin = entry.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return False
    text = REMINDER_RE.sub("", "\n".join(entry_texts(entry)))
    return not HOST_NOTICE_RE.search(text)

def person_texts(entry):
    # A slash command carries the only person-typed text in its <command-args>.
    if typed_by_person(entry):
        texts = entry_texts(entry)
        if texts:
            return texts
        if any(block.get("type") == "image" for block in entry_blocks(entry)):
            return ["[image]"]
        return []
    match = COMMAND_ARGS_RE.search(REMINDER_RE.sub("", "\n".join(entry_texts(entry))))
    return [match.group(1)] if match and match.group(1).strip() else []

def clean_text(text):
    return REMINDER_RE.sub("", text).replace(DENY_REASON, "").replace(DENY_BUG_REASON, "")

def authored_entries(path, roles):
    # Only text a person typed or Claude wrote, as (role, text) in transcript order.
    # Tool output, reminders, and hook notes are not authored.
    entries = []
    for entry in parse_transcript(path):
        if entry.get("type") not in roles or entry.get("isMeta"):
            continue
        texts = person_texts(entry) if entry.get("type") == "user" else entry_texts(entry)
        # A compact summary is a user entry that no person typed. Its text counts, but it is not a request.
        role = "summary" if entry.get("isCompactSummary") else entry.get("type")
        for text in texts:
            text = clean_text(text)
            if text.strip():
                entries.append((role, text))
    return entries

def is_continuation(text):
    # "ok", "làm đi", and an interrupt continue the current task. Everything else starts one.
    if text.lstrip().startswith("[Request interrupted"):
        return True
    if text.strip() == "[image]":
        # An image-only message is a screenshot for the task in flight, not a new one.
        return True
    if bool(CONTINUATION_RE.match(text)):
        return True
    # A steering reply ("không, đừng sửa file c.ts", "only touch one file") redirects the
    # fix in flight; it is not a new task, so it must not shed bug mode or its labels.
    return bool(label_store and label_store.is_bug_followup(text))

def request_scope(path):
    # Labels count from the latest task on, so labels for an earlier task do not open a later one.
    entries = authored_entries(path, ("user", "assistant"))
    for index in range(len(entries) - 1, -1, -1):
        role, text = entries[index]
        if role == "user" and not is_continuation(text):
            return entries[index:]
    return entries

def latest_user_request(path):
    # (text, request id) of the latest person message that starts a request.
    for entry in reversed(parse_transcript(path)):
        if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isCompactSummary"):
            continue
        texts = [clean_text(text) for text in person_texts(entry)]
        texts = [text for text in texts if text.strip()]
        if not texts or any(is_continuation(text) for text in texts):
            continue
        text = "\n".join(texts)
        return text, (entry_request_id(entry) or text)
    return "", ""

def latest_user_text(path):
    return latest_user_request(path)[0]

def user_is_bug(path):
    # Session state captured on UserPromptSubmit wins when transcript is empty or matches the active prompt.
    if _use_session_state_for_prompt(path):
        return bool(session_state.get("bug"))
    # The latest task decides, so an old bug report does not gate later work.
    return bug_signal(latest_user_text(path))

ROOT_CAUSE_LINE_RE = re.compile(r"Root cause[*_]*[:：][ \t]*([^\n]*)", re.I)
NEXT_LINE_TEXT_RE = re.compile(r"^[ \t]*\n[ \t]*([^\n]+)")

def valid_root_cause_text(raw):
    # label_store requires a real locator (file, path, file:symbol, obj.method, func())
    # so "state is wrong" cannot satisfy the label.
    if label_store is not None:
        return label_store.valid_root_cause_text(raw)
    text = raw.strip("*_` \t")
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

def person_text_turn_count(path):
    if _use_session_state_for_prompt(path):
        return int(session_state.get("turn") or 0)
    # Only real text turns from the user count; [image] and interrupts do not lift a budget block.
    count = 0
    for entry in parse_transcript(path):
        if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isCompactSummary"):
            continue
        texts = [clean_text(text) for text in person_texts(entry)]
        texts = [text for text in texts if text.strip()]
        if not texts:
            continue
        if all(text.strip() == "[image]" or text.lstrip().startswith("[Request interrupted") for text in texts):
            continue
        count += 1
    return count

def reproduce_present(path):
    return all(reproduce_found().values())

def subagent_transcript():
    # Inside a subagent, transcript_path is the main session. The subagent writes its own text to
    # <session>/subagents/agent-<id>.jsonl, so read that file too when the payload names the agent.
    explicit = event.get("agent_transcript_path") or ""
    if explicit and os.path.isfile(explicit):
        return explicit
    agent_id = event.get("agent_id") or ""
    main = event.get("transcript_path") or ""
    if not agent_id or not main:
        return ""
    session_dir = os.path.splitext(main)[0]
    candidate = os.path.join(session_dir, "subagents", "agent-%s.jsonl" % agent_id)
    if os.path.isfile(candidate):
        return candidate
    # A workflow-spawned agent lives in subagents/workflows/<run>/agent-<id>.jsonl.
    matches = glob.glob(os.path.join(session_dir, "subagents", "**", "agent-%s.jsonl" % agent_id), recursive=True)
    return matches[0] if matches else ""

def payload_prompt_id():
    # Claude Code sends one UUID per user prompt on every hook call of that turn.
    value = event.get("prompt_id")
    return value if isinstance(value, str) and value else ""

def _use_session_state_for_prompt(path):
    if not (event.get("session_id") and session_state.get("request")):
        return False
    if not path or not os.path.isfile(path):
        return True
    pid = payload_prompt_id()
    if pid and pid in (session_state.get("prompt_ids") or []):
        return True
    return not latest_user_text(path)

def own_request_id(path):
    if _use_session_state_for_prompt(path):
        return session_state.get("request") or payload_prompt_id()
    # The active request is the latest non-continuation user message. A rotating prompt id
    # counts only when it belongs to that same head message: a continuation turn (an "ok",
    # an image-only screenshot) shares the request of the message it continues.
    entries = parse_transcript(path) if path and os.path.isfile(path) else []
    for entry in reversed(entries):
        if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isCompactSummary"):
            continue
        texts = [clean_text(text) for text in person_texts(entry)]
        texts = [text for text in texts if text.strip()]
        if not texts:
            continue
        entry_id = entry_request_id(entry) or "\n".join(texts)
        if any(is_continuation(text) for text in texts):
            # The head is a continuation: the request it continues owns this turn,
            return latest_user_request(path)[1] or payload_prompt_id()
        return payload_prompt_id() or entry_id
    return payload_prompt_id() or latest_user_request(path)[1]

def request_boundary(entries):
    boundary = 0
    for index, entry in enumerate(entries):
        if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isCompactSummary"):
            continue
        texts = [clean_text(text) for text in person_texts(entry)]
        texts = [text for text in texts if text.strip()]
        if texts and not any(is_continuation(text) for text in texts):
            boundary = index
    return boundary

def failed_declared_lines(path, request_id):
    # Lines from an echo whose tool_result explicitly failed without a matching success.
    if not label_store or not path or not os.path.isfile(path):
        return set()
    entries = parse_transcript(path)
    success = set()
    errored = set()
    for entry in entries:
        for tool_id, is_error in entry_tool_results(entry):
            if is_error:
                errored.add(tool_id)
            else:
                success.add(tool_id)
    if not errored:
        return set()
    boundary = request_boundary(entries)
    succeeded_lines = set()
    failed_lines = set()
    for index, entry in enumerate(entries):
        if entry.get("type") != "assistant":
            continue
        item_id = entry_request_id(entry)
        if item_id and request_id:
            if item_id != request_id:
                continue
        elif index < boundary:
            continue
        for tool_id, cmd in entry_bash_calls(entry):
            if tool_id in success:
                succeeded_lines.update(label_store.declared_lines(cmd))
            elif tool_id in errored:
                failed_lines.update(label_store.declared_lines(cmd))
    return failed_lines - succeeded_lines

def transcript_declarations(path, request_id):
    # A declaration counts only when its prompt matches and the echo actually ran.
    if not label_store or not request_id or not path or not os.path.isfile(path):
        return []
    entries = parse_transcript(path)
    success = set()
    for entry in entries:
        for tool_id, is_error in entry_tool_results(entry):
            if not is_error:
                success.add(tool_id)
    boundary = request_boundary(entries)
    lines = []
    for index, entry in enumerate(entries):
        if entry.get("type") != "assistant":
            continue
        item_id = entry_request_id(entry)
        if item_id:
            # The prompt UUID orders the turn even when the host flushed the prompt line after the echo.
            if item_id != request_id:
                continue
        elif index < boundary:
            continue
        for tool_id, cmd in entry_bash_calls(entry):
            if tool_id in success:
                lines.extend(label_store.declared_lines(cmd))
    return lines

def declared_texts():
    # Labels stored per session_id/request_id when echo runs at PreToolUse; falls back to
    # transcript declarations only for legacy/stateless callers without state-store hits.
    if not label_store:
        return []
    main = event.get("transcript_path") or ""
    own = event.get("agent_id") or ""
    own_request = own_request_id(main)
    main_request = own_request if _use_session_state_for_prompt(main) else (latest_user_request(main)[1] if own else own_request)
    failed_main = failed_declared_lines(main, main_request)
    agent_ids = [""]
    if own:
        agent_ids.append(own)
    texts = []
    for agent_id in agent_ids:
        request = own_request if agent_id else main_request
        lines = label_store.load(label_session(), agent_id, request)
        if failed_main and not agent_id:
            lines = [line for line in lines if line not in failed_main]
        if lines:
            texts.append("\n".join(lines))
    if not texts:
        transcripts = [(main, main_request)]
        own_transcript = subagent_transcript() if own else ""
        if own_transcript:
            transcripts.append((own_transcript, own_request))
        for transcript, request in transcripts:
            lines = transcript_declarations(transcript, request)
            if lines:
                texts.append("\n".join(lines))
    return texts

def declared_only():
    # With a session id, Claude's labels count only from a declaration.
    # The hook can read the transcript before the host writes the reply text.
    return label_store is not None and bool(event.get("session_id"))

def scoped_entries():
    entries = []
    for transcript in (event.get("transcript_path") or "", subagent_transcript()):
        if transcript and os.path.isfile(transcript):
            entries.extend(request_scope(transcript))
    if declared_only():
        # Text a person typed and a compact summary are in the transcript before the hook runs.
        entries = [(role, text) for role, text in entries if role != "assistant"]
    if _use_session_state_for_prompt(event.get("transcript_path") or "") and session_state.get("prompt"):
        entries.append(("user", session_state.get("prompt")))
    entries.extend(("declared", text) for text in declared_texts())
    return entries

DECISION_WORD = r"\b(reuse|extend|feature-local|shared|n/a)\b"
REUSE_HEADING_RE = re.compile(r"^\s*(?:#{1,6}\s*|[*_]{2})?\s*Reuse Decision\b", re.I)
HEADING_RE = re.compile(r"^\s*#{1,6}\s")
# Under a Reuse Decision heading, any label can carry the decision, as in "- FE side: **reuse**".
SECTION_DECISION_RE = re.compile(r"[:：]\s*[*_`]*\s*" + DECISION_WORD, re.I)
OWNER_LINE_RE = re.compile(r"Runtime owner[*_]*[:：][ \t]*[*_`]*[ \t]*([^\s,`]+)", re.I)
OWNER_PLACEHOLDER_RE = re.compile(
    r"^(?:tbd\w*|tba|todo|to-do|none|no[- ]?one|nobody|null|nil|unknown|n/?a|na|pending|placeholder|"
    r"not[- ]?applicable|see|the|this|that|below|above|same|\$.*|%s|x+|\.+|\?+|-+|<.*)$",
    re.I,
)
# The decision word must follow the colon, so "Decision: do not reuse" is not a reuse decision.
DECISION_LINE_RE = re.compile(r"Decision[*_]*[:：][ \t]*[*_`]*[ \t]*" + DECISION_WORD, re.I)
# A menu of the allowed values is the template, not a decision.
DECISION_MENU_RE = re.compile(
    r"\b(?:reuse|extend|feature-local|shared|n/a)\b\s*[/,|]\s*(?:reuse|extend|feature-local|shared|n/a)\b",
    re.I,
)

DEPTH_WORD = r"\b(designed|unchanged)\b"
# The depth word must follow the colon, so the template menu "<designed|unchanged>" is not a depth label.
DEPTH_LINE_RE = re.compile(r"Interface depth[*_]*[:：][ \t]*[*_`]*[ \t]*" + DEPTH_WORD, re.I)

def clean_label_value(value):
    return value.strip("*_` \t.,;:()[]{}")

def owner_value(line):
    match = OWNER_LINE_RE.search(line)
    if not match:
        return ""
    value = clean_label_value(match.group(1))
    if OWNER_PLACEHOLDER_RE.match(value):
        return ""
    return value

def decisions_found():
    # Returns (owner found, decision found, depth found) for the current request.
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
    # Name what the gate did not find, so the agent does not retry the same edit.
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
        return "The lines were not in the transcript when the hook read it. Run the command, then retry."
    note = "Not found after the latest request: " + "; ".join(missing) + ". "
    if declared_only():
        note += "Labels in the reply text, in thinking, or in prose do not count. "
    else:
        note += ("This payload has no session id, so a reply-text line such as `Runtime owner: <name>` also counts. "
                 "Thinking, prose, and a table row do not count. ")
    note += (
        "Labels written before the latest user message do not count, so declare them again for this request. "
        + DENY_REASON + " Run the command now and retry the edit in this turn. Do not end the turn to ask the user to continue."
    )
    if tool_name == "Bash":
        note += " A Bash command that writes a frontend file is gated like Edit. Do not route the change through Bash to skip the gate."
    return note


CONFLICT_MARKER_RE = re.compile(r"^(?:<{7}|={7}|>{7}|\|{7})(?:\s|$)", re.M)

def conflict_edit():
    if tool_name != "Edit" or not isinstance(tool_input, dict):
        return False
    return bool(CONFLICT_MARKER_RE.search(tool_input.get("old_string") or ""))

def conflict_lines_only():
    # A resolution that only keeps or reorders lines from the conflict block writes no new code.
    if not conflict_edit():
        return False
    old = tool_input.get("old_string") or ""
    new = tool_input.get("new_string") or ""
    if CONFLICT_MARKER_RE.search(new):
        return False
    old_lines = {line.strip() for line in old.splitlines() if not CONFLICT_MARKER_RE.match(line)}
    return all(line.strip() in old_lines for line in new.splitlines() if line.strip())

TOKEN_RE = re.compile(r"[\w$]+|[^\s\w]")

def conflict_merge_only():
    # A one-line merge that only combines tokens already present in the conflict block writes no new code.
    if not conflict_edit():
        return False
    old = tool_input.get("old_string") or ""
    new = tool_input.get("new_string") or ""
    if len(new.splitlines()) != 1 or CONFLICT_MARKER_RE.search(new):
        return False
    old_lines = "\n".join(line for line in old.splitlines() if not CONFLICT_MARKER_RE.match(line))
    old_tokens = set(TOKEN_RE.findall(old_lines))
    new_tokens = set(TOKEN_RE.findall(new))
    return bool(new_tokens) and new_tokens <= old_tokens

GATED_EXT_RE = re.compile(r"\.(tsx|jsx|js|ts|mjs|cjs|vue|svelte|astro|mdx|py|go|rs|java|kt|kts|rb|php|cs|swift)$", re.I)

def edit_pairs():
    # Edit has one pair. MultiEdit has one pair per edit. A path-only payload has none and stays gated.
    if tool_name == "Edit":
        old = tool_input.get("old_string")
        new = tool_input.get("new_string")
        if isinstance(old, str) and isinstance(new, str):
            return [(old, new)]
        return []
    if tool_name == "MultiEdit":
        edits = tool_input.get("edits")
        if not isinstance(edits, list):
            return []
        pairs = []
        for edit in edits:
            if not isinstance(edit, dict):
                continue
            old = edit.get("old_string")
            new = edit.get("new_string")
            if isinstance(old, str) and isinstance(new, str):
                pairs.append((old, new))
        return pairs
    return []

def wording_exempt():
    # Fail closed: a missing lexer, an unreadable file, or an unknown extension is gated.
    if wording is None or os.environ.get("FE_GATE_WORDING") == "off":
        return False
    if tool_name not in ("Edit", "MultiEdit") or conflict_edit():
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
    tool_name in ("Write", "Edit", "MultiEdit", "Bash")
    and GATED_EXT_RE.search(path)
    and (tool_name == "Bash" or gate_scope is None or gate_scope.in_scope(full_path, cwd))
    and not wording_exempt()
    and not conflict_lines_only()
    and not conflict_merge_only()
)

def gate_open(bug_edit):
    return decisions_present() and not (bug_edit and not reproduce_present(event.get("transcript_path") or ""))

def gate_open_after_flush(bug_edit):
    # Claude Code can write the reply text of the current turn after this hook reads the transcript.
    # Read again for a short time before a deny, but only when the transcript actually changed.
    import time
    if os.environ.get("FE_GATE_NO_FLUSH") == "1" or declared_only():
        return gate_open(bug_edit)
    if gate_open(bug_edit):
        return True
    transcript = event.get("transcript_path") or ""
    signature = transcript_signature(transcript)
    for _ in range(FLUSH_RETRIES):
        time.sleep(FLUSH_WAIT_SECONDS)
        current = transcript_signature(transcript)
        if current == signature:
            continue
        signature = current
        if gate_open(bug_edit):
            return True
    return False

FLUSH_RETRIES = 10
FLUSH_WAIT_SECONDS = 0.3

# A conflict resolution is a merge, not a bug fix, even when the user said the merge failed.
if name == "PreToolUse" and tool_name == "Bash" and not path and not commit:
    # A declaration is allowed. Its labels are saved immediately by session_id/request_id.
    transcript = event.get("transcript_path") or ""
    saved = label_store.save(label_session(), event.get("agent_id") or "", own_request_id(transcript), declared, executed=True)
    note = "fe-kit recorded these labels for this request: %s. Retry the edit now." % "; ".join(declared)
    if not saved and declared_only():
        note = "fe-kit could not save the labels, because the state folder is not writable. Tell the user."
    elif not saved:
        note = "fe-kit could not save the labels, because the payload has no session. Write them in the reply text."
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}))
    sys.exit(0)

def declare_command(bug_edit):
    target = os.path.basename(path) or "this file"
    parts = ['"Runtime owner: <the component or hook that runs %s>"' % target,
             '"Decision: <reuse|extend|feature-local|shared|n/a>"',
             '"Interface depth: <designed|unchanged>"']
    if bug_edit:
        parts += ['"Trigger: <steps>"', '"Expected: <value>"', '"Actual: <value>"',
                  '"Root cause: <upstream file:symbol causing Actual>"']
    return "echo " + " ".join(parts)

if name == "PreToolUse" and tool_name == "Read":
    # Claude Code shows every deny as "hook error", so the reminder comes at Read, before the edit.
    if GATED_EXT_RE.search(path) and (gate_scope is None or gate_scope.in_scope(full_path, cwd)):
        read_bug = user_is_bug(event.get("transcript_path") or "")
        if not gate_open(read_bug):
            note = (
                "fe-kit: before the first edit of %s in this request, run this declaration once, "
                "with each <...> replaced by a real value: %s . Without it, fe-kit denies the edit."
                % (os.path.basename(path), declare_command(read_bug))
            )
            print(json.dumps({"hookSpecificOutput": {"hookEventName": name, "additionalContext": note}}))
    sys.exit(0)

bug_edit = gated_view and not conflict_edit() and user_is_bug(event.get("transcript_path") or "")
if name == "PreToolUse" and gated_view and not gate_open_after_flush(bug_edit):
    # The command comes first, because an agent follows "run X" more reliably than "write text".
    reason = (
        "fe-kit: declare labels first. This is a required fe-kit step, not a plugin error. "
        "Run this Bash command with each <...> replaced by a real value, then retry the same edit: "
        + declare_command(bug_edit) + " . "
    )
    if bug_edit:
        reason += DENY_BUG_REASON + " "
    reason += missing_note(bug_edit)
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    sys.exit(0)

def repo_tracked_files(root):
    # Committed HEAD paths for matching a bare Root cause file name; empty outside a repo.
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

def budget_targets():
    # Every product-code file this edit writes. A Bash write lists them all; a plain
    # file edit lists its one path. Counting only the first file let one Bash command
    # slip past the file budget.
    if tool_name == "Bash" and bash_target is not None and command:
        found = []
        for target in bash_target.write_targets(command, cwd):
            full = target if os.path.isabs(target) else os.path.join(cwd, target) if cwd else target
            if full not in found:
                found.append(full)
        if found:
            return found
    return [full_path] if full_path else []

if name == "PreToolUse" and bug_edit and label_store and full_path:
    targets = budget_targets()
    budgets = [gate_scope.bug_file_budget(t, cwd) for t in targets] if gate_scope else [label_store.BUG_FILE_BUDGET]
    int_budgets = [b for b in budgets if isinstance(b, int)]
    budget = min(int_budgets) if int_budgets else None
    if targets and budget is not None:
        transcript = event.get("transcript_path") or ""
        root = project_root(cwd)
        rc_files = label_store.extract_root_cause_files(scoped_entries())
        allowed, existing, blocked, detail = label_store.check_and_record_bug_files(
            label_session(),
            "",
            own_request_id(transcript),
            targets,
            root=root,
            turn=person_text_turn_count(transcript),
            limit=budget,
            root_cause_files=rc_files,
            repo_files=repo_tracked_files(root) if rc_files else None,
        )
        if not allowed:
            if detail.get("kind") == "alignment":
                deny = label_store.root_cause_mismatch_reason(detail.get("declared") or [], existing, blocked, root)
            else:
                deny = label_store.bug_budget_reason(existing, blocked, root, limit=detail.get("limit") or budget)
            print(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": deny,
                }
            }))
            sys.exit(0)

if name == "PreToolUse" and tool_name == "Bash" and commit:
    # The commit check runs late because bug mode needs the transcript machinery: a bug-fix
    # commit must also carry a staged regression test. Nothing else applies to a commit
    # command, so an allowed one exits here like before.
    reason = commit_block(
        commit[0], commit[1], bug=user_is_bug(event.get("transcript_path") or ""))
    if reason:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }))
    sys.exit(0)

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
    path = os.path.join(plugin_root(), "rules", filename)
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError):
        return ""
    return re.sub(r"^---\n.*?\n---\n*", "", text, count=1, flags=re.S).strip()

def project_rules_command(mode):
    script = os.path.join(plugin_root(), "scripts", "project_config.py").replace("\\", "/")
    root = (project_root(cwd) or ".").replace("\\", "/")
    return 'python3 "%s" --root "%s" --mode %s' % (script, root, mode)

def review_context():
    playbook = os.path.join(plugin_root(), "skills", "fe-kit", "playbooks", "review-diff.md")
    return (load_rule("review-diff.md") + "\n\nPlaybook path: " + playbook
            + "\n\nProject rules command: " + project_rules_command("review"))

def project_config_context():
    # Only a repo that wrote a config gets this line, because the fallback search needs no reminder.
    if not project_config:
        return ""
    cfg_rel = project_config.find_config_path(project_root(cwd))
    if not cfg_rel:
        return ""
    return ("This repo has %s. Before the first edit, run `%s --files <each file you will change>` "
            "and read each `read:` line. Use its `gate:` commands to verify."
            % (cfg_rel, project_rules_command("author")))

def rule_bundle():
    return load_rule("reuse-duplication.md") + "\n\n" + load_rule("modules.md") + "\n\n" + load_rule("comments.md")

def text_has_frontend(text):
    if not text:
        return False
    if re.search(r"skill://fe-kit|Runtime owner:|Reuse Decision", text):
        return True
    return bool(re.search(
        r"frontend|front-end|\breact\b|\bvue\b|\bsvelte\b|\.tsx\b|\.jsx\b|\.vue\b|\.svelte\b|\btsx\b|\bjsx\b|\bcomponents?\b|\bUI\b|giao diện|viết\s+(ui|frontend|component)",
        text,
        re.I,
    ))

def transcript_has_frontend(event):
    if text_has_frontend(event.get("compact_summary") or ""):
        return True
    transcript = event.get("transcript_path") or ""
    if not transcript or not os.path.isfile(transcript):
        return False
    try:
        with open(transcript, encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                if text_has_frontend(line):
                    return True
    except OSError:
        return False
    return False

CODE_EDIT_RE = re.compile(
    r'"file_path"\s*:\s*"[^"]*\.(tsx?|jsx?|mjs|cjs|vue|svelte|py|go|rs|java|kt|kts|rb|php|cs|swift)"',
    re.I,
)

def transcript_has_code(event):
    if transcript_has_frontend(event):
        return True
    transcript = event.get("transcript_path") or ""
    if not transcript or not os.path.isfile(transcript):
        return False
    try:
        with open(transcript, encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                if CODE_EDIT_RE.search(line):
                    return True
    except OSError:
        return False
    return False

def run_repo_rules(start, target):
    root = project_root(start)
    script = os.path.join(root, ".claude", "rules.sh")
    if not (os.path.isfile(script) and os.access(script, os.X_OK)):
        return ""
    try:
        result = subprocess.run(
            ["sh", script, target or ""] if os.name == "nt" else [script, target or ""],
            cwd=root or None,
            capture_output=True,
            text=True,
            timeout=150,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return ".claude/rules.sh failed: %s" % exc
    if result.returncode == 0:
        return ""
    lines = ((result.stdout or "") + (result.stderr or "")).splitlines()[:40]
    return "VI PHẠM RULE / LỖI CHECK. Sửa ngay trước khi làm tiếp:\n" + "\n".join(lines)

def emit(event_name, bodies):
    if not bodies:
        sys.exit(0)
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": event_name,
            "additionalContext": "\n\n".join(bodies),
        }
    }))

def fail(message):
    sys.stderr.write(message.rstrip() + "\n")
    sys.exit(2)

if name == "PreCompact":
    if transcript_has_code(event):
        sys.stdout.write(
            "Keep these rules in the summary. Read skill://fe-kit before a non-trivial frontend edit. "
            "A different job goes in a new file, per rules/modules.md. "
            "Keep any Architecture ownership and Reuse Decision already recorded.\n"
        )
    sys.exit(0)

PROMPT_LABEL_RE = re.compile(
    r"^\s*(?:[-*]\s*)?(?:Runtime owner|Decision|Interface depth|Trigger|Steps?|Expected|Actual|Root cause)[*_]*[:：].+$",
    re.I | re.M,
)

def is_real_text_prompt(text):
    stripped = (text or "").strip()
    return bool(stripped) and stripped != "[image]" and not stripped.startswith("[Request interrupted")

if name == "PostToolUse":
    if tool_name == "Bash" and worktree_guard is not None:
        changed_files, snap = worktree_guard.diff_snapshot(
            project_root(cwd), cwd, label_session(), tool_use_id, GATED_EXT_RE
        )
        if changed_files:
            post_bug = not repo_in_conflict(cwd) and user_is_bug(event.get("transcript_path") or "")
            if not gate_open(post_bug):
                worktree_guard.rollback_changes(project_root(cwd), snap, changed_files)
                path = changed_files[0]
                reason = (
                    "fe-kit: declare labels first. This is a required fe-kit step, not a plugin error. "
                    "Run this Bash command with each <...> replaced by a real value, then retry: "
                    + declare_command(post_bug) + " . "
                )
                if post_bug:
                    reason += DENY_BUG_REASON + " "
                reason += missing_note(post_bug)
                fail(reason)
            if post_bug and label_store:
                budgets = [gate_scope.bug_file_budget(t, cwd) for t in changed_files] if gate_scope else [label_store.BUG_FILE_BUDGET]
                int_budgets = [b for b in budgets if isinstance(b, int)]
                budget = min(int_budgets) if int_budgets else None
                if budget is not None:
                    root = project_root(cwd)
                    transcript = event.get("transcript_path") or ""
                    rc_files = label_store.extract_root_cause_files(scoped_entries())
                    allowed, existing, blocked, detail = label_store.check_and_record_bug_files(
                        label_session(),
                        "",
                        own_request_id(transcript),
                        changed_files,
                        root=root,
                        turn=person_text_turn_count(transcript),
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
                        fail(deny)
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
                fail("\n".join(errors))
            if post_bug:
                emit(name, [
                    "Write or update the unit test beside the owner. It must fail on Actual and pass on Expected. For a text check, include undefined, null, empty, leading space, and trailing space. Then re-run that test and the reproduction."
                ])
        sys.exit(0)
    errors = []
    if file_has_markers(full_path):
        errors.append(
            "Conflict markers remain in %s. Finish the resolution before the next edit." % full_path
        )
    rule_error = run_repo_rules(cwd, full_path) if full_path else ""
    if rule_error:
        errors.append(rule_error)
    if errors:
        fail("\n".join(errors))
    if source_hit and user_is_bug(event.get("transcript_path") or ""):
        emit(name, [
            "Write or update the unit test beside the owner. It must fail on Actual and pass on Expected. For a text check, include undefined, null, empty, leading space, and trailing space. Then re-run that test and the reproduction."
        ])
    sys.exit(0)

bodies = []
if name == "SessionStart" and event.get("source") == "compact" and transcript_has_code(event):
    if transcript_has_frontend(event):
        bodies.append(load_rule("fe-implementation.md"))
    bodies.append(rule_bundle())
    if project_config_context():
        bodies.append(project_config_context())
elif name == "UserPromptSubmit":
    if event.get("session_id"):
        if is_real_text_prompt(prompt):
            session_state["turn"] = int(session_state.get("turn") or 0) + 1
        pid = payload_prompt_id()
        if not is_continuation(prompt):
            req_key = pid or hashlib.sha1((str(session_state.get("turn") or 0) + "|" + prompt.strip()).encode("utf-8")).hexdigest()
            session_state["request"] = req_key
            session_state["prompt"] = prompt
            session_state["bug"] = bool(bug_hit)
            session_state["prompt_ids"] = [pid] if pid else []
            if prompt_hit or bug_hit:
                session_state["frontend"] = True
        else:
            req_key = session_state.get("request") or ""
            pids = session_state.get("prompt_ids") or []
            if pid and pid not in pids:
                pids.append(pid)
                session_state["prompt_ids"] = pids
            if is_real_text_prompt(prompt) and label_store and label_session() and req_key:
                label_store.approve_bug_budget(label_session(), "", req_key)
        prompt_labels = PROMPT_LABEL_RE.findall(prompt)
        if prompt_labels and label_store and label_session() and req_key:
            label_store.save(label_session(), "", req_key, prompt_labels, executed=True)
        save_session_state(session_state)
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
elif name == "PreToolUse":
    if tool_name == "Bash" and worktree_guard is not None:
        worktree_guard.capture_snapshot(project_root(cwd), cwd, label_session(), tool_use_id)
    if path_hit:
        bodies.append(load_rule("fe-implementation.md"))
    if source_hit:
        # Review instructions are not injected on every source edit: review rules apply
        # only when the user asks for a review. The edit gate already injects implementation rules.
        bodies.append(rule_bundle())
    if file_has_markers(full_path) or repo_in_conflict(cwd):
        bodies.append(load_rule("conflict-fix.md"))

emit(name, bodies)
