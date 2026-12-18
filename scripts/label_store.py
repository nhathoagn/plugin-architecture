"""Labels an agent declares with one Bash echo or printf.

The gate keys a declaration by the host's prompt id, and reads the command again from the
transcript. This module is the one parser: it reconstructs the text the command prints, so an
unquoted label, a cd prefix, or a stdout redirect is judged by what the shell would output.
"""
import hashlib
import json
import os
import re
import shlex
import tempfile

LABEL_RE = re.compile(r"(?:Runtime owner|Decision|Interface depth|Trigger|Steps?|Expected|Actual|Root cause)[*_]*[:：]", re.I)
LABEL_BREAK_RE = re.compile(
    r"\\n(?=(?:Runtime owner|Decision|Interface depth|Trigger|Steps?|Expected|Actual|Root cause)[*_]*[:：])", re.I
)
ASSIGNMENT_RE = re.compile(r"^[A-Za-z_]\w*=")
OPERATORS = {"|", "||", "&&", ";", "&", "(", ")", "<", "<<", ">", ">>", ">&", "&>"}
COMMANDS = ("echo", "printf")
ECHO_FLAGS_RE = re.compile(r"^-[neE]+$")
PRINTF_SPEC_RE = re.compile(r"%([sbiouxXfFeEgGc]|%|[-+ #0]*\d*(?:\.\d+)?[a-zA-Z])")
MAX_PRINTF_ARGS = 64

def tokenize(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    return list(lexer)

def strip_assignments(tokens, index):
    while index < len(tokens) and ASSIGNMENT_RE.match(tokens[index]):
        index += 1
    return index

def skip_command_prefix(tokens):
    # cd is harmless before the echo and common in an agent command. Any other chain is not.
    index = strip_assignments(tokens, 0)
    if index < len(tokens) and tokens[index] == "export":
        index = strip_assignments(tokens, index + 1)
    if index < len(tokens) and tokens[index] == "cd":
        cursor = index + 1
        if cursor < len(tokens) and tokens[cursor] not in OPERATORS:
            cursor += 1
        if cursor < len(tokens) and tokens[cursor] in ("&&", ";"):
            index = strip_assignments(tokens, cursor + 1)
        else:
            return None, "A declaration must be one echo or printf, optionally after `cd <dir> &&`."
    return index, ""

def strip_devnull(tokens):
    # A stdout redirect to /dev/null changes nothing the declaration means.
    remaining = list(tokens)
    while remaining:
        if (len(remaining) >= 3 and remaining[-3] in ("1", "2")
                and remaining[-2] in (">", ">&", "&>") and remaining[-1] in ("/dev/null", "1")):
            del remaining[-3:]
        elif len(remaining) >= 2 and remaining[-2] in (">", "&>") and remaining[-1] == "/dev/null":
            del remaining[-2:]
        else:
            break
    return remaining

def printf_text(format_text, values):
    # Only the conversion forms a declaration needs. Any other spec is left for the caller to reject.
    output = []
    cursor = 0
    used = 0
    for match in PRINTF_SPEC_RE.finditer(format_text):
        output.append(format_text[cursor:match.start()])
        spec = match.group(0)
        if spec == "%%":
            output.append("%")
        elif spec in ("%s", "%b") and used < len(values):
            output.append(values[used])
            used += 1
        else:
            return None
        cursor = match.end()
    output.append(format_text[cursor:])
    return "".join(output)

def unescape(text):
    return text.replace("\\n", "\n").replace("\\t", "\t").replace("\\\\", "\\")

def printed_text(tokens, name):
    args = tokens[1:]
    if name == "printf":
        if not args:
            return None
        text = printf_text(args[0], args[1:MAX_PRINTF_ARGS + 1])
        return unescape(text) if text is not None else None
    escaped = False
    while args and ECHO_FLAGS_RE.match(args[0]):
        if "e" in args[0]:
            escaped = True
        args = args[1:]
    text = " ".join(args)
    text = LABEL_BREAK_RE.sub("\n", text)
    return unescape(text) if escaped else text

def declaration_text(command):
    # (printed text, problem). An empty problem with None text means the command is not a declaration.
    if not command or not LABEL_RE.search(command):
        return None, ""
    if "`" in command:
        return None, "Backticks run a command. Quote the value with double quotes instead."
    if "$(" in command or "${" in command:
        return None, "A command substitution is not a declaration. Write the value literally."
    try:
        tokens = tokenize(command)
    except ValueError:
        return None, "The command is not valid shell syntax, so the gate cannot read the labels."
    index, problem = skip_command_prefix(tokens)
    if problem:
        return None, problem
    if index >= len(tokens) or tokens[index] not in COMMANDS:
        return None, "A declaration must be one echo or printf command with real values."
    name, args = tokens[index], tokens[index + 1:]
    args = strip_devnull(args)
    if any(token in OPERATORS for token in args):
        return None, "A declaration cannot pipe, chain, or redirect. Run one plain echo instead."
    if any("$" in token for token in args):
        return None, "A variable expands before the shell prints it. Write the value literally."
    text = printed_text([name] + args, name)
    if text is None:
        return None, "printf must use %s for each value and no other conversion."
    return text, ""

def declared_lines(command):
    text, _ = declaration_text(command)
    if not text:
        return []
    return [line.strip() for line in text.splitlines() if LABEL_RE.search(line)]

def declaration_problem(command):
    _, problem = declaration_text(command)
    return problem

def _state_path(session, agent_id):
    # The session is the host session id, or the transcript path when the host sends no id.
    root = os.environ.get("FE_GATE_STATE_DIR") or os.path.join(tempfile.gettempdir(), "fe-kit-gate")
    key = "%s|%s" % (session, agent_id or "")
    return os.path.join(root, hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")

def _read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}

def _lock(path):
    # A locked read-modify-write keeps two parallel echoes from losing each other.
    lock = open(path + ".lock", "a+")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
    except (OSError, ImportError):
        pass
    return lock

def _unlock(handle):
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except (OSError, ImportError):
        pass
    handle.close()

def _write(path, data):
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.replace(temp, path)

def save(session, agent_id, request_id, lines, executed=True):
    # Labels of another prompt are dropped, so they do not open a later one.
    # Hosts without a reliable post-execution signal keep the historical trusted behavior.
    # fe-gate passes executed=False for shell echo labels because it can promote them later
    # from the transcript after the echo succeeds; a denied or failed command must not count.
    if not session or not lines:
        return False
    path = _state_path(session, agent_id)
    lock = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        lock = _lock(path)
        data = _read(path)
        if data.get("request") != request_id or not isinstance(data.get("lines"), list):
            data = {"request": request_id, "lines": [], "executed": []}
        if not isinstance(data.get("executed"), list):
            data["executed"] = []
        for line in lines:
            if line not in data["lines"]:
                data["lines"].append(line)
            if executed and line not in data["executed"]:
                data["executed"].append(line)
        _write(path, data)
    except OSError:
        return False
    finally:
        if lock is not None:
            _unlock(lock)
    return True


def promote(session, agent_id, request_id, lines):
    # Mark stored labels as executed once a successful echo of them is visible.
    if not session or not lines:
        return False
    path = _state_path(session, agent_id)
    lock = None
    try:
        lock = _lock(path)
        data = _read(path)
        if data.get("request") != request_id or not isinstance(data.get("lines"), list):
            return False
        executed = data.get("executed")
        if not isinstance(executed, list):
            executed = []
        changed = False
        for line in lines:
            if line in data["lines"] and line not in executed:
                executed.append(line)
                changed = True
        if changed:
            data["executed"] = executed
            _write(path, data)
    except OSError:
        return False
    finally:
        if lock is not None:
            _unlock(lock)
    return True

def load(session, agent_id, request_id):
    if not session:
        return []
    path = _state_path(session, agent_id)
    data = _read(path)
    if data.get("request") != request_id:
        return []
    lines = data.get("lines")
    if not isinstance(lines, list):
        return []
    executed = data.get("executed")
    if not isinstance(executed, list):
        # State written before the pending rule counts fully: the hook that wrote it
        # had no way to keep a failed echo out, so old entries are legacy-trusted.
        return [line for line in lines if isinstance(line, str)]
    return [line for line in lines if isinstance(line, str) and line in executed]


BUG_FILE_BUDGET = 2
TEST_DIR_ANYWHERE = {"__tests__", "__specs__", "tests", "specs"}
TEST_DIR_ROOT_ONLY = {"test", "spec"}
TEST_FILE_RE = re.compile(r"(?:\.(?:test|spec)\.[^./\\]+$|^test_[^./\\]+\.[^./\\]+$|_(?:test|spec)\.[^./\\]+$)", re.I)
TEST_CAMEL_RE = re.compile(r"(?:Test|Tests|Spec)\.(?:java|kt|kts|cs|swift|php)$")

WORDING_RE = re.compile(
    r"\btypo\b|wording|chính tả|chinh ta|button label|style tweak|from blue to|đổi màu|doi mau|"
    r"\btext\b|\bcopy\b|\blabel\b|câu chữ|noi dung|nội dung",
    re.I,
)
META_RE = re.compile(
    r"fe-gate|fe gate|devin-gate|fe-kit|fe kit|skill://fe-kit|\bplugin\b|\blexer\b|\btokenizer\b|"
    r"wording_hit|path_hit",
    re.I,
)
# Strong signals indicate a runtime defect even when the message also mentions wording nouns.
BUG_STRONG_RE = re.compile(
    r"\bbug\b|\bcrash(?:es|ed|ing)?\b|\bexception\b|\b(?:type|reference|range|syntax)error\b|\bnpe\b|"
    r"\binfinite loop\b|\brace condition\b|\bmemory leak\b|\bfails?\b|\bfailing\b|\bstuck\b|\bhang(?:s|ing)?\b|"
    r"\bdoes(?:n't| not) work\b|\bnot working\b|\bbroken\b|"
    r"\bwrong (?:total|value|result|behavior|behaviour|state|count|date|time|price|order)\b|"
    r"\b(?:returns?|shows?|renders?|displays?|is) (?:null|undefined|nan|wrong|blank|empty)\b|"
    r"\bfix (?:the |a |this )?(?:issue|problem|error|regression|crash|failure|race|leak|glitch|defect)\b|"
    r"\bthrows?\s+(?:an?\s+)?error\b|\berror when\b|"
    r"sai khi|(?:tổng|tong|tính|tinh|hiển thị|hien thi|bị|bi|ra) sai\b|"
    r"bị (?:lệch|lech|lặp|lap|treo|crash|trắng|trang|mất|mat|null|undefined|nan)\b|"
    r"ra (?:null|undefined|nan)\b|"
    r"không (?:đúng|dung|hiển thị|hien thi|trừ|tru|chạy|chay|mở|mo|lưu|luu|gọi|goi|gửi|gui|"
    r"cập nhật|cap nhat|reset|đóng|dong|tải|tai|nhận|nhan|hoạt động|hoat dong|ăn|an)\b|"
    r"màn hình trắng|man hinh trang|"
    r"mất (?:dữ liệu|du lieu|focus|state|giá trị|gia tri|nội dung|noi dung)|"
    r"lỗi (?:khi|lúc|luc|không|khong|bị|bi|tính|tinh|submit|api|save|lưu|luu|load|tải|tai|render|hiển thị|hien thi|form)\b",
    re.I,
)
BUG_RE = re.compile(BUG_STRONG_RE.pattern + r"|lỗi", re.I)
BUG_FOLLOWUP_RE = re.compile(
    r"^\s*(?:không|khong|no|nope|stop|dừng|dung|khoan|chờ)\b|"
    r"đừng\s+(?:sửa|sua|chạm|cham|đụng|dung|vá|va)|"
    r"chỉ\s+(?:sửa|sua|chạm|cham|đụng|dung)\b|"
    r"(?:sửa|sua)\s+(?:1\s*[-–]\s*2|một|hai|\d+)\s*file|"
    r"triệu chứng|trieu chung|nguyên nhân gốc|nguyen nhan goc|root cause|\bsymptom\b|"
    r"sai hướng|sai huong|không đúng gốc|chưa đúng gốc|\brevert\b|\broll\s*back\b|\bundo\b|"
    r"\bdon'?t\s+(?:edit|touch|patch|change)\b|\bonly\s+(?:edit|touch|change|fix)\b|"
    r"\bkeep\s+it\s+to\b|\btoo\s+many\s+files\b",
    re.I,
)

OWNER_PLACEHOLDER_RE = re.compile(
    r"^(?:tbd\w*|tba|todo|to-do|none|no[- ]?one|nobody|null|nil|unknown|n/?a|na|pending|placeholder|"
    r"not[- ]?applicable|see|the|this|that|below|above|same|\$.*|%s|x+|\.+|\?+|-+|<.*)$",
    re.I,
)
ROOT_CAUSE_LINE_RE = re.compile(r"Root cause[*_]*[:：][ \t]*([^\n]*)", re.I)
NEXT_LINE_TEXT_RE = re.compile(r"^[ \t]*\n[ \t]*([^\n]+)")
CODE_EXT_PART = r"(?:tsx?|jsx?|mjs|cjs|vue|svelte|astro|mdx|py|go|rs|java|kt|kts|rb|php|cs|swift)"
ROOT_CAUSE_LOCATOR_RE = re.compile(
    r"[\w.-]+\." + CODE_EXT_PART + r"\b|"
    r"[\w.-]+/[\w.-]+|"
    r"[A-Za-z_]\w*:[A-Za-z_0-9]\w*|"
    r"[A-Za-z_]\w*\.[A-Za-z_]\w*|"
    r"[A-Za-z_]\w*\(\)",
    re.I,
)
ROOT_CAUSE_FILE_RE = re.compile(r"(?:[\w.-]+/)*[\w.-]+\." + CODE_EXT_PART + r"\b", re.I)


# Requirement frames make a symptom word a spec of desired behavior, not a defect report:
# "without crash", "never fails", "must not hang", "không được mất dữ liệu". Only frames that
# requirement text actually uses; report phrasings like "won't save" or "it doesn't work" stay
# symptoms. Precision beats recall here: a false positive makes users disable the whole gate,
# a false negative only means one fix escapes the budget.
REQUIREMENT_FRAME_RE = re.compile(
    r"(?:without|never|must\s+not|mustn't|should\s+not|shouldn't|shall\s+not|no\s+longer|"
    r"free\s+(?:of|from)|"
    r"không\s+được(?:\s+phép)?|không\s+bao\s+giờ|tuyệt\s+đối\s+không|tránh|"
    r"khong\s+duoc(?:\s+phep)?|khong\s+bao\s+gio|tuyet\s+doi\s+khong|tranh)"
    r"(?:\s+[\w-]+){0,2}\s*$",
    re.I,
)
SAFE_SUFFIX_RE = re.compile(r"[- ]safe\b", re.I)


def governed_by_requirement(match, text):
    if REQUIREMENT_FRAME_RE.search(text[:match.start()]):
        return True
    return bool(SAFE_SUFFIX_RE.match(text[match.end():]))


def ungoverned_matches(text, pattern):
    return [match for match in pattern.finditer(text) if not governed_by_requirement(match, text)]


def bug_signal(text):
    if not text or not ungoverned_matches(text, BUG_RE):
        return False
    if ungoverned_matches(text, BUG_STRONG_RE):
        return True
    if WORDING_RE.search(text) or META_RE.search(text):
        return False
    return True


def is_bug_followup(text):
    # A declaration line is not steering prose: without stripping it, "Root cause: ..."
    # matches the followup vocabulary and the whole bug report counts as a continuation.
    if not text:
        return False
    stripped = "\n".join(line for line in text.splitlines() if not LABEL_RE.search(line))
    return bool(BUG_FOLLOWUP_RE.search(stripped))


def clean_label_value(value):
    return value.strip("*_` \t.,;:()[]{}")


def valid_root_cause_text(raw):
    text = raw.strip("*_` \t")
    if not text or text[0] in (",", "`", "<"):
        return False
    if re.search(r"<[^>]+>", text):
        return False
    if OWNER_PLACEHOLDER_RE.match(clean_label_value(text)):
        return False
    return bool(ROOT_CAUSE_LOCATOR_RE.search(text))


def _root_cause_match_text(text, match, next_line):
    same_line = match.group(1)
    if same_line.strip():
        return same_line if valid_root_cause_text(same_line) else ""
    if next_line:
        following = NEXT_LINE_TEXT_RE.match(text[match.end():])
        if following:
            candidate = following.group(1).strip()
            if not re.match(r"^(?:`|\||(?:Trigger|Steps?|Expected|Actual|Root cause)\b)", candidate, re.I):
                if valid_root_cause_text(candidate):
                    return candidate
    return ""


def has_root_cause_value(text, next_line=False):
    for match in ROOT_CAUSE_LINE_RE.finditer(text):
        if _root_cause_match_text(text, match, next_line):
            return True
    return False


def extract_root_cause_files(entries):
    files = []
    for role, text in entries:
        next_line = role == "user"
        for match in ROOT_CAUSE_LINE_RE.finditer(text):
            value = _root_cause_match_text(text, match, next_line)
            if not value:
                continue
            for hit in ROOT_CAUSE_FILE_RE.findall(value):
                norm = hit.replace("\\", "/")
                while norm.startswith("./"):
                    norm = norm[2:]
                if norm and norm not in files:
                    files.append(norm)
    return files


def canonical_path(full_path):
    try:
        resolved = os.path.realpath(full_path)
    except OSError:
        resolved = os.path.abspath(full_path)
    return os.path.normcase(resolved)


def is_test_file(full_path, root=None):
    if not full_path:
        return False
    target = canonical_path(full_path)
    rel = os.path.basename(target)
    if root:
        canon_root = canonical_path(root)
        try:
            if os.path.commonpath([canon_root, target]) == canon_root:
                rel = os.path.relpath(target, canon_root)
        except ValueError:
            pass
    parts = [part for part in re.split(r"[\\/]", rel) if part and part != "."]
    if not parts:
        return False
    dirs, basename = parts[:-1], parts[-1]
    if dirs and dirs[0].lower() in TEST_DIR_ROOT_ONLY:
        return True
    if any(part.lower() in TEST_DIR_ANYWHERE for part in dirs):
        return True
    return bool(TEST_FILE_RE.search(basename) or TEST_CAMEL_RE.search(basename))


def _fresh_request_state(request_id):
    return {
        "request": request_id,
        "lines": [],
        "executed": [],
        "bug_files": [],
        "bug_budget_blocked_turn": None,
        "bug_budget_extra": 0,
    }


def _file_in_repo(rc, root, repo_files):
    low = rc.lower()
    if repo_files:
        for entry in repo_files:
            norm = entry.replace("\\", "/").lower()
            if norm == low or norm.endswith("/" + low):
                return True
    if root and os.path.isfile(os.path.join(root, rc)):
        return True
    return False


def _matches_declared(canon_files, declared_files, root):
    for canon in canon_files:
        disp = _display_path(canon, root).replace("\\", "/").lower()
        for rc in declared_files:
            low = rc.lower()
            if disp == low or disp.endswith("/" + low):
                return True
    return False


def check_and_record_bug_files(
    session,
    agent_id,
    request_id,
    paths,
    root=None,
    turn=0,
    limit=BUG_FILE_BUDGET,
    root_cause_files=None,
    repo_files=None,
):
    """Enforce the per-request non-test source file budget and root-cause alignment for bug fixes.

    Returns (allowed, recorded_files, newly_blocked_files, detail). Each user approval turn
    after a budget block adds +1 file rather than unlocking unconditionally.
    """
    if limit is None or not session or not paths:
        return True, [], [], {"kind": "ok", "limit": limit, "declared": []}
    non_test = []
    for raw_path in paths:
        if not raw_path or is_test_file(raw_path, root):
            continue
        canon = canonical_path(raw_path)
        if canon not in non_test:
            non_test.append(canon)
    # The budget is per request, not per agent: the main agent and every subagent share
    # one file cap, so the state file keys on the session alone.
    state_file = _state_path(session, "")
    lock = None
    try:
        os.makedirs(os.path.dirname(state_file), exist_ok=True)
        lock = _lock(state_file)
        data = _read(state_file)
        if data.get("request") != request_id:
            data = _fresh_request_state(request_id)
        bug_files = [item for item in (data.get("bug_files") or []) if isinstance(item, str)]
        extra = int(data.get("bug_budget_extra") or 0)
        if not non_test:
            return True, list(bug_files), [], {"kind": "ok", "limit": limit + extra, "declared": []}
        blocked_turn = data.get("bug_budget_blocked_turn")
        if isinstance(blocked_turn, int) and isinstance(turn, int) and turn > blocked_turn:
            extra += 1
            data["bug_budget_extra"] = extra
            blocked_turn = None
            data["bug_budget_blocked_turn"] = None
        effective_limit = limit + extra
        new_files = [item for item in non_test if item not in bug_files]
        if len(bug_files) + len(new_files) > effective_limit:
            if blocked_turn is None:
                data["bug_budget_blocked_turn"] = turn
            data["bug_files"] = bug_files
            _write(state_file, data)
            return False, list(bug_files), new_files, {"kind": "budget", "limit": effective_limit, "declared": []}
        if extra == 0 and new_files and root_cause_files and len(bug_files) + len(new_files) == effective_limit:
            in_repo = [rc for rc in root_cause_files if _file_in_repo(rc, root, repo_files)]
            if in_repo and not _matches_declared(bug_files + new_files, in_repo, root):
                return False, list(bug_files), new_files, {"kind": "alignment", "limit": effective_limit, "declared": in_repo}
        bug_files.extend(new_files)
        data["bug_files"] = bug_files
        _write(state_file, data)
        return True, list(bug_files), [], {"kind": "ok", "limit": effective_limit, "declared": []}
    except OSError:
        return True, [], [], {"kind": "ok", "limit": limit, "declared": []}
    finally:
        if lock is not None:
            _unlock(lock)


def approve_bug_budget(session, agent_id, request_id):
    """Expand the bug-fix file budget by +1 after an explicit user continuation following a block."""
    if not session:
        return False
    state_file = _state_path(session, "")
    lock = None
    try:
        os.makedirs(os.path.dirname(state_file), exist_ok=True)
        lock = _lock(state_file)
        data = _read(state_file)
        if data.get("request") == request_id and data.get("bug_budget_blocked_turn") is not None:
            data["bug_budget_extra"] = int(data.get("bug_budget_extra") or 0) + 1
            data["bug_budget_blocked_turn"] = None
            _write(state_file, data)
            return True
        return False
    except OSError:
        return False
    finally:
        if lock is not None:
            _unlock(lock)


def _display_path(canon_path, root=None):
    if root:
        canon_root = canonical_path(root)
        try:
            if os.path.commonpath([canon_root, canon_path]) == canon_root:
                return os.path.relpath(canon_path, canon_root).replace("\\", "/")
        except ValueError:
            pass
    return os.path.basename(canon_path)


def bug_budget_reason(existing_files, blocked_files, root=None, limit=BUG_FILE_BUDGET):
    existing_names = ", ".join(_display_path(item, root) for item in existing_files)
    blocked_names = ", ".join(_display_path(item, root) for item in blocked_files)
    span = "1 source file" if limit == 1 else "1-%d source files" % limit
    over = "%d+ source files" % (limit + 1)
    if existing_files:
        head = (
            "Blocked. Bug-fix %d-file budget exceeded: this fix already touched %d non-test source file(s) (%s) "
            "and tried to edit %s." % (limit, len(existing_files), existing_names, blocked_names)
        )
    else:
        head = (
            "Blocked. Bug-fix %d-file budget exceeded: this edit tried to touch %d non-test source files at once (%s)."
            % (limit, len(blocked_files), blocked_names)
        )
    return (
        head
        + " Do not patch symptoms across multiple consumers. Trace back to the single upstream root cause and fix it in %s "
        "(test files do not count toward this limit). If %s are genuinely required (for example changing a shared contract and its callers), "
        "stop editing, report the root cause, the files touched, and why %s cannot fix it, then wait for the user to approve expanding scope by +1 file in a new message."
        % (span, over, span)
    )


def root_cause_mismatch_reason(declared_files, existing_files, blocked_files, root=None):
    declared = ", ".join(declared_files)
    attempted = ", ".join(_display_path(item, root) for item in (existing_files + blocked_files))
    return (
        "Blocked. Root cause alignment mismatch: your Root cause declared %s, "
        "yet this bug fix fills its file budget (%s) without touching %s. "
        "Fix the upstream root cause file directly instead of patching downstream consumers, "
        "or declare the real Root cause if it lives elsewhere."
        % (declared, attempted, declared)
    )
