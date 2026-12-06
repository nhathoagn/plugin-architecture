"""Outcome-based worktree snapshot and rollback guard for Bash/exec/run_command hooks.

Captures git status + index/HEAD object IDs + hashes of pre-dirty files at PreToolUse,
compares at PostToolUse to detect actual product-code modifications (including dynamic scripts
that evade static command analysis), and rolls back unauthorized or over-budget writes.
"""
import base64
import hashlib
import json
import os
import subprocess
import tempfile

try:
    import gate_scope
except Exception:
    gate_scope = None

try:
    import project_config
except Exception:
    project_config = None

MAX_BACKUP_BYTES = 524_288


def _state_dir():
    return os.environ.get("FE_GATE_STATE_DIR") or os.path.join(tempfile.gettempdir(), "fe-kit-gate")


def _canon(path):
    if not path:
        return ""
    try:
        return os.path.normcase(os.path.realpath(path))
    except OSError:
        return os.path.normcase(os.path.abspath(path))


def _snap_path(session, key):
    digest = hashlib.sha1(("snap|%s|%s" % (session or "", key or "")).encode("utf-8")).hexdigest()
    return os.path.join(_state_dir(), "snap-" + digest + ".json")


def _run_git_bytes(root, *args):
    try:
        return subprocess.run(
            ["git", "-C", root, "-c", "core.quotepath=off", *args],
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _porcelain_paths(root):
    res = _run_git_bytes(root, "status", "--porcelain=v1", "--no-renames", "-z", "-uall")
    if res is None or res.returncode != 0:
        return None
    paths = {}
    tokens = res.stdout.decode("utf-8", errors="replace").split("\0")
    index = 0
    while index < len(tokens):
        entry = tokens[index]
        index += 1
        if len(entry) < 4:
            continue
        status = entry[:2]
        path = entry[3:].replace("\\", "/")
        if path:
            paths[path] = status
        if ("R" in status or "C" in status) and index < len(tokens):
            index += 1
    return paths


def _index_oids(root):
    res = _run_git_bytes(root, "ls-files", "-s", "-z")
    if res is None or res.returncode != 0:
        return {}
    oids = {}
    for entry in res.stdout.decode("utf-8", errors="replace").split("\0"):
        if "\t" not in entry:
            continue
        meta, path = entry.split("\t", 1)
        parts = meta.split()
        if len(parts) >= 2 and path:
            oids[path.replace("\\", "/")] = parts[1]
    return oids


def _head_oids(root):
    res = _run_git_bytes(root, "ls-tree", "-r", "-z", "HEAD")
    if res is None or res.returncode != 0:
        return {}
    oids = {}
    for entry in res.stdout.decode("utf-8", errors="replace").split("\0"):
        if "\t" not in entry:
            continue
        meta, path = entry.split("\t", 1)
        parts = meta.split()
        if len(parts) >= 3 and path:
            oids[path.replace("\\", "/")] = parts[2]
    return oids


def _disk_fingerprint(full):
    """Return (sha256_or_marker, optional_base64_bytes) for an existing file/link, else (None, None)."""
    if not os.path.lexists(full):
        return None, None
    if os.path.islink(full):
        try:
            target = os.readlink(full)
        except OSError:
            target = ""
        return "symlink:" + target, None
    if os.path.isdir(full):
        return "dir", None
    try:
        size = os.path.getsize(full)
        with open(full, "rb") as handle:
            raw = handle.read()
        digest = hashlib.sha256(raw).hexdigest()
        b64 = base64.b64encode(raw).decode("ascii") if size <= MAX_BACKUP_BYTES else None
        return digest, b64
    except OSError:
        return None, None


def _git_object_bytes(root, spec):
    res = _run_git_bytes(root, "show", spec)
    if res is None or res.returncode != 0:
        return None
    return res.stdout


def _rel_path(root, full):
    try:
        real_root = os.path.realpath(root)
        real_full = os.path.realpath(full)
    except OSError:
        real_root = os.path.abspath(root)
        real_full = os.path.abspath(full)
    if project_config is not None:
        try:
            return project_config.normalize(real_root, real_full)
        except Exception:
            pass
    return os.path.relpath(real_full, real_root).replace("\\", "/")


def capture_snapshot(root, cwd, session, tool_id=""):
    """Capture pre-execution worktree state for a Bash/exec/run_command call."""
    if not root or not os.path.isdir(root):
        return False
    repo = gate_scope.repo_root(root) if gate_scope else root
    if not repo:
        return False
    porcelain = _porcelain_paths(repo)
    if porcelain is None:
        return False
    pre_index = _index_oids(repo)
    pre_head = _head_oids(repo)
    dirty_hashes = {}
    backups = {}
    watch = set(porcelain.keys())
    if project_config is not None:
        for rel in project_config.CONFIG_CANDIDATES:
            if os.path.lexists(os.path.join(repo, rel)):
                watch.add(rel)
    for rel in watch:
        digest, b64 = _disk_fingerprint(os.path.join(repo, rel))
        dirty_hashes[rel] = digest
        if b64 is not None:
            backups[rel] = b64
    data = {
        "repo": repo,
        "porcelain": porcelain,
        "pre_index": pre_index,
        "pre_head": pre_head,
        "dirty_hashes": dirty_hashes,
        "backups": backups,
    }
    try:
        os.makedirs(_state_dir(), exist_ok=True)
        paths = [_snap_path(session, "last|" + _canon(cwd or repo))]
        if tool_id:
            paths.append(_snap_path(session, "id|" + tool_id))
        for path in paths:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            os.replace(tmp, path)
        return True
    except OSError:
        return False


def _load_and_consume(cwd, session, tool_id=""):
    candidates = []
    if tool_id:
        candidates.append(_snap_path(session, "id|" + tool_id))
    fallback = _snap_path(session, "last|" + _canon(cwd))
    if fallback not in candidates:
        candidates.append(fallback)
    loaded = None
    for path in candidates:
        if loaded is None and os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as handle:
                    parsed = json.load(handle)
                if isinstance(parsed, dict):
                    loaded = parsed
            except (OSError, ValueError):
                loaded = None
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
    return loaded


def diff_snapshot(root, cwd, session, tool_id="", gated_ext_re=None):
    """Compare current worktree against captured PreToolUse snapshot.

    Returns (changed_product_full_paths, snap_data).
    """
    snap = _load_and_consume(cwd or root, session, tool_id)
    if not snap:
        return [], None
    repo = snap.get("repo") or (gate_scope.repo_root(root) if gate_scope and root else root)
    if not repo or not os.path.isdir(repo):
        return [], snap
    post_porcelain = _porcelain_paths(repo)
    if post_porcelain is None:
        return [], snap
    post_index = _index_oids(repo)
    post_head = _head_oids(repo)
    pre_porcelain = snap.get("porcelain") or {}
    pre_index = snap.get("pre_index") or {}
    pre_head = snap.get("pre_head") or {}
    dirty_hashes = snap.get("dirty_hashes") or {}

    candidates = (
        set(pre_porcelain.keys())
        | set(post_porcelain.keys())
        | set(pre_index.keys())
        | set(post_index.keys())
        | set(pre_head.keys())
        | set(post_head.keys())
    )
    changed = []
    for rel in sorted(candidates):
        full = os.path.join(repo, rel)
        modified = False
        if rel in dirty_hashes:
            post_digest, _ = _disk_fingerprint(full)
            if post_digest != dirty_hashes[rel] or post_index.get(rel) != pre_index.get(rel) or post_head.get(rel) != pre_head.get(rel):
                modified = True
        elif rel in pre_index:
            if post_index.get(rel) != pre_index[rel] or post_head.get(rel) != pre_head.get(rel):
                modified = True
            elif rel in post_porcelain:
                if not os.path.lexists(full):
                    modified = True
                else:
                    post_digest, _ = _disk_fingerprint(full)
                    expected = _git_object_bytes(repo, ":0:" + rel)
                    if expected is None:
                        modified = True
                    elif hashlib.sha256(expected).hexdigest() != post_digest:
                        modified = True
        else:
            if os.path.lexists(full) or rel in post_index or rel in post_head:
                modified = True
        if not modified:
            continue
        if gated_ext_re is not None and not gated_ext_re.search(rel):
            continue
        if gate_scope is None or gate_scope.in_scope(full, cwd or repo):
            changed.append(full)
    return changed, snap


def rollback_changes(root, snap_data, full_paths):
    """Restore pre-command content for modified/created files in `full_paths`."""
    if not snap_data or not full_paths:
        return
    repo = snap_data.get("repo") or root
    if not repo:
        return
    backups = snap_data.get("backups") or {}
    pre_index = snap_data.get("pre_index") or {}
    pre_head = snap_data.get("pre_head") or {}
    for full in full_paths:
        rel = _rel_path(repo, full)
        if rel in backups:
            try:
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "wb") as handle:
                    handle.write(base64.b64decode(backups[rel].encode("ascii")))
            except OSError:
                pass
        elif rel in pre_index or rel in pre_head:
            raw = _git_object_bytes(repo, ":0:" + rel) if rel in pre_index else _git_object_bytes(repo, "HEAD:" + rel)
            if raw is not None:
                try:
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    with open(full, "wb") as handle:
                        handle.write(raw)
                except OSError:
                    pass
        else:
            try:
                if os.path.lexists(full) and not os.path.isdir(full):
                    os.remove(full)
            except OSError:
                pass
