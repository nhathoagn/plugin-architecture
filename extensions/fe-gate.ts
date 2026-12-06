import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

type GateOutcome =
  | { kind: "pass" }
  | { kind: "deny"; reason: string }
  | { kind: "post-error"; text: string }
  | { kind: "post-note"; text: string }
  | { kind: "prompt-note"; text: string };

interface ExtensionAPI {
  on(
    event: "tool_call" | "tool_result" | "before_agent_start" | "session_start",
    handler: (event: GateEvent, ctx: GateCtx) => unknown,
  ): void;
}

interface GateCtx {
  cwd?: string;
  sessionManager?: { getEntries?: () => unknown; getSessionId?: () => unknown };
  ui?: {
    setStatus?: (key: string, text: string | undefined) => void;
    theme?: { fg?: (name: string, text: string) => string };
  };
}

interface GateEvent {
  type?: string;
  parentToolCallId?: string;
  toolName?: string;
  prompt?: unknown;
  input?: unknown;
  content?: unknown;
  structuredContent?: unknown;
}

interface GatePayload {
  hook_event_name: "PreToolUse" | "PostToolUse" | "UserPromptSubmit";
  prompt?: string;
  tool_name?: string;
  tool_input: Record<string, unknown>;
  cwd: string;
  transcript_path: string;
  session_id?: string;
}

interface ResultModification {
  content: unknown[];
  isError?: boolean;
  structuredContent?: unknown;
}

interface GateHookOutput {
  permissionDecision?: unknown;
  permissionDecisionReason?: unknown;
  additionalContext?: unknown;
}

const GATE_SCRIPT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "scripts", "fe-gate.sh");
const GATE_TIMEOUT_MS = 15_000;

// The badge mirrors the last verdict of this session, so a blocked edit stays
// visible after the tool result scrolls away.
type GateVerdict = "ok" | "note" | "blocked" | "rules";
const VERDICT_DISPLAY = {
  ok: { filled: false, icon: "✓", label: "ok" },
  note: { filled: true, icon: "✎", label: "note" },
  blocked: { filled: true, icon: "⛔", label: "blocked" },
  rules: { filled: true, icon: "⚡", label: "rules" },
} as const satisfies Record<GateVerdict, { filled: boolean; icon: string; label: string }>;

function showGateStatus(ctx: GateCtx, verdict: GateVerdict): void {
  const { filled, icon, label } = VERDICT_DISPLAY[verdict];
  try {
    // A theme proxy can throw before initTheme; the badge is never worth a failed edit.
    const theme = ctx.ui?.theme;
    const mark = theme?.fg?.(filled ? "accent" : "dim", filled ? "●" : "○") ?? (filled ? "●" : "○");
    const name = theme?.fg?.("muted", "fe-kit: ") ?? "fe-kit: ";
    const text = theme?.fg?.("text", `${icon} ${label}`) ?? `${icon} ${label}`;
    ctx.ui?.setStatus?.("fe-kit", `${mark} ⚛ ${name}${text}`);
  } catch {}
}

function contentBlocks(content: unknown, role: unknown): Record<string, unknown>[] {
  if (typeof content === "string") {
    return content ? [{ type: "text", text: content }] : [];
  }
  if (!Array.isArray(content)) return [];
  const blocks: Record<string, unknown>[] = [];
  for (const raw of content) {
    if (typeof raw !== "object" || raw === null || !("type" in raw)) continue;
    const kind: unknown = raw.type;
    if (kind === "text" && "text" in raw && typeof raw.text === "string") {
      blocks.push({ type: "text", text: raw.text });
    } else if (role === "assistant" && kind === "thinking" && "thinking" in raw && typeof raw.thinking === "string") {
      blocks.push({ type: "thinking", thinking: raw.thinking });
    } else if (role === "assistant" && kind === "toolCall" && typeof raw.id === "string" && typeof raw.name === "string") {
      // fe-gate verifies declarations by matching the echo call id to a successful result.
      blocks.push({ type: "tool_use", id: raw.id, name: raw.name === "bash" ? "Bash" : raw.name, input: raw.arguments ?? {} });
    }
  }
  return blocks;
}

function mapTranscript(entries: unknown): string {
  if (!Array.isArray(entries)) return "";
  const lines: string[] = [];
  for (const raw of entries) {
    if (typeof raw !== "object" || raw === null) continue;
    if (!("type" in raw) || !("message" in raw)) continue;
    if (raw.type !== "message") continue;
    const message: unknown = raw.message;
    if (typeof message !== "object" || message === null) continue;
    if (!("role" in message) || !("content" in message)) continue;
    if (message.role !== "user" && message.role !== "assistant" && message.role !== "toolResult") continue;
    if (message.role === "toolResult") {
      const result = message as Record<string, unknown>;
      const id = typeof result["toolCallId"] === "string" ? result["toolCallId"] : "";
      if (!id) continue;
      lines.push(JSON.stringify({
        type: "user",
        message: {
          content: [{
            type: "tool_result",
            tool_use_id: id,
            content: result["content"],
            is_error: result["isError"] === true,
          }],
        },
      }));
      continue;
    }
    const blocks = contentBlocks(message.content, message.role);
    if (blocks.length > 0) {
      lines.push(JSON.stringify({ type: message.role, message: { content: blocks } }));
    }
  }
  return lines.length > 0 ? lines.join("\n") + "\n" : "";
}

function filePaths(input: unknown): string[] {
  const out: string[] = [];
  if (typeof input !== "object" || input === null) return out;
  if ("paths" in input && Array.isArray(input.paths)) {
    for (const filePath of input.paths) {
      if (typeof filePath === "string" && filePath) out.push(filePath);
    }
  }
  if (out.length === 0 && "path" in input && typeof input.path === "string" && input.path) {
    out.push(input.path);
  }
  return out;
}

function postPayload(
  claudeName: string,
  toolInput: Record<string, unknown>,
  cwd: string,
  transcriptPath: string,
): GatePayload {
  return {
    hook_event_name: "PostToolUse",
    tool_name: claudeName,
    tool_input: toolInput,
    cwd,
    transcript_path: transcriptPath,
  };
}

function prePayload(
  claudeName: string,
  toolInput: Record<string, unknown>,
  cwd: string,
  transcriptPath: string,
): GatePayload {
  return {
    hook_event_name: "PreToolUse",
    tool_name: claudeName,
    tool_input: toolInput,
    cwd,
    transcript_path: transcriptPath,
  };
}

const OLD_NEW_KEYS = [
  ["old_string", "new_string"],
  ["oldText", "newText"],
  ["oldString", "newString"],
  ["old_str", "new_str"],
  ["old", "new"],
  ["search", "replace"],
] as const;

function editPair(input: unknown): { old: string; new: string } | undefined {
  // omp and other hosts name the two sides differently; one pair is enough for the gate.
  if (typeof input !== "object" || input === null) return undefined;
  const record = input as Record<string, unknown>;
  for (const [oldKey, newKey] of OLD_NEW_KEYS) {
    const oldValue = record[oldKey];
    const newValue = record[newKey];
    if (typeof oldValue === "string" && typeof newValue === "string") {
      return { old: oldValue, new: newValue };
    }
  }
  return undefined;
}

function editList(input: unknown): { old_string: string; new_string: string }[] | undefined {
  if (typeof input !== "object" || input === null) return undefined;
  const record = input as Record<string, unknown>;
  if (!Array.isArray(record["edits"])) return undefined;
  const edits: { old_string: string; new_string: string }[] = [];
  for (const raw of record["edits"]) {
    const pair = editPair(raw);
    if (pair) edits.push({ old_string: pair.old, new_string: pair.new });
  }
  return edits.length > 0 ? edits : undefined;
}

function toPayload(event: GateEvent, ctx: GateCtx, transcriptPath: string): GatePayload[] {
  const cwd = typeof ctx.cwd === "string" ? ctx.cwd : "";
  const pre = event.type === "tool_call";
  const paths = filePaths(event.input);

  if (event.toolName === "edit" || event.toolName === "ast_edit") {
    const filePath = paths[0];
    if (filePath === undefined) return [];
    if (!pre) return paths.map((each) => postPayload("Edit", { file_path: each }, cwd, transcriptPath));
    if (paths.length > 1) {
      return paths.map((each) => prePayload("MultiEdit", { file_path: each }, cwd, transcriptPath));
    }
    const pair = editPair(event.input);
    if (pair) {
      return [
        prePayload(
          "Edit",
          { file_path: filePath, old_string: pair.old, new_string: pair.new },
          cwd,
          transcriptPath,
        ),
      ];
    }
    const edits = editList(event.input);
    if (edits) {
      return [prePayload("MultiEdit", { file_path: filePath, edits }, cwd, transcriptPath)];
    }
    return [prePayload("MultiEdit", { file_path: filePath }, cwd, transcriptPath)];
  }

  // A bash command can write a frontend file too. PreToolUse captures a worktree snapshot and gates
  // known targets; PostToolUse verifies actual modified product files and rolls back unauthorized writes.
  if (event.toolName === "bash") {
    const input: unknown = event.input;
    const command = typeof input === "object" && input !== null && "command" in input
      && typeof input.command === "string" ? input.command : "";
    if (!command) return [];
    return [pre ? prePayload("Bash", { command }, cwd, transcriptPath) : postPayload("Bash", { command }, cwd, transcriptPath)];
  }

  if (event.toolName === "write") {
    const input: unknown = event.input;
    const content = typeof input === "object" && input !== null && "content" in input
      && typeof input.content === "string" ? input.content : undefined;
    return paths.map((filePath): GatePayload => (pre
      ? prePayload("Write", content === undefined ? { file_path: filePath } : { file_path: filePath, content }, cwd, transcriptPath)
      : postPayload("Write", { file_path: filePath }, cwd, transcriptPath)));
  }

  return [];
}

function parseHookOutput(stdout: string): GateHookOutput | undefined {
  let parsed: unknown;
  try {
    parsed = JSON.parse(stdout);
  } catch {
    // Unparseable gate output fails open.
    return undefined;
  }
  if (typeof parsed !== "object" || parsed === null) return undefined;
  if (!("hookSpecificOutput" in parsed)) return undefined;
  const body: unknown = parsed.hookSpecificOutput;
  if (typeof body !== "object" || body === null) return undefined;
  const output: GateHookOutput = {};
  if ("permissionDecision" in body) output.permissionDecision = body.permissionDecision;
  if ("permissionDecisionReason" in body) output.permissionDecisionReason = body.permissionDecisionReason;
  if ("additionalContext" in body) output.additionalContext = body.additionalContext;
  return output;
}

function parseOutcome(payload: GatePayload, code: number | null, stdout: string, stderr: string): GateOutcome {
  if (payload.hook_event_name === "UserPromptSubmit") {
    if (code === 0) {
      const context = parseHookOutput(stdout)?.additionalContext;
      if (typeof context === "string" && context) return { kind: "prompt-note", text: context };
    }
    return { kind: "pass" };
  }
  if (payload.hook_event_name === "PostToolUse") {
    if (code === 2 && stderr.trim()) return { kind: "post-error", text: stderr.trim() };
    if (code === 0) {
      const note = parseHookOutput(stdout)?.additionalContext;
      if (typeof note === "string" && note) return { kind: "post-note", text: note };
    }
    return { kind: "pass" };
  }
  if (code === 0) {
    const output = parseHookOutput(stdout);
    if (output?.permissionDecision === "deny") {
      const reason = output.permissionDecisionReason;
      if (typeof reason === "string" && reason) return { kind: "deny", reason };
    }
  }
  return { kind: "pass" };
}

function lookupInPath(exe: string): string | undefined {
  for (const dir of (process.env["PATH"] ?? "").split(path.delimiter)) {
    if (!dir) continue;
    for (const suffix of process.platform === "win32" ? [".exe", ""] : [""]) {
      const candidate = path.join(dir, exe + suffix);
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  return undefined;
}

// Git for Windows puts cmd\git.exe on PATH but keeps sh.exe in bin\, so a bare "sh" spawn fails
// in processes launched outside a shell (omp, editors) and the gate fails open.
function resolveShOnWindows(): string {
  const inPath = lookupInPath("sh");
  if (inPath) return inPath;
  const git = lookupInPath("git");
  if (git) {
    const gitDir = path.dirname(git);
    const candidates = [
      path.join(gitDir, "sh.exe"),
      path.join(path.dirname(gitDir), "bin", "sh.exe"),
      path.join(path.dirname(gitDir), "usr", "bin", "sh.exe"),
    ];
    for (const candidate of candidates) {
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  const localAppData = process.env["LOCALAPPDATA"];
  const wellKnown = [
    localAppData ? path.join(localAppData, "Programs", "Git", "bin", "sh.exe") : "",
    "C:\\Program Files\\Git\\bin\\sh.exe",
    "C:\\Program Files (x86)\\Git\\bin\\sh.exe",
  ];
  for (const candidate of wellKnown) {
    if (candidate && fs.existsSync(candidate)) return candidate;
  }
  return "sh";
}

function runGate(payload: GatePayload): Promise<GateOutcome> {
  const { promise, resolve } = Promise.withResolvers<GateOutcome>();
  // Windows cannot run a .sh file directly, so the spawn failed and the gate always passed. Run it through sh,
  // with forward slashes: fe-gate.sh finds its folder with ${0%/*}, which does not split a backslash path.
  const child =
    process.platform === "win32"
      ? spawn(resolveShOnWindows(), [GATE_SCRIPT.replaceAll("\\", "/")], { stdio: ["pipe", "pipe", "pipe"] })
      : spawn(GATE_SCRIPT, { stdio: ["pipe", "pipe", "pipe"] });
  let settled = false;
  // Fail open: a gate that never answers must not block the session.
  const timer = setTimeout(() => {
    child.kill();
    settle({ kind: "pass" });
  }, GATE_TIMEOUT_MS);
  const settle = (outcome: GateOutcome): void => {
    if (settled) return;
    settled = true;
    clearTimeout(timer);
    resolve(outcome);
  };
  let stdout = "";
  let stderr = "";
  child.stdout.setEncoding("utf8");
  child.stderr.setEncoding("utf8");
  child.stdout.on("data", (chunk: string) => {
    stdout += chunk;
  });
  child.stderr.on("data", (chunk: string) => {
    stderr += chunk;
  });
  child.on("error", () => {
    settle({ kind: "pass" });
  });
  child.on("close", (code) => {
    settle(parseOutcome(payload, code, stdout, stderr));
  });
  // A gate that exits before reading stdin breaks the pipe; close still fires.
  child.stdin.on("error", () => {});
  child.stdin.end(JSON.stringify(payload));
  return promise;
}

function sessionIdOf(ctx: GateCtx): string {
  try {
    const id = ctx.sessionManager?.getSessionId?.();
    return typeof id === "string" ? id : "";
  } catch {
    return "";
  }
}

async function withTranscript<T>(ctx: GateCtx, run: (transcriptPath: string) => Promise<T>): Promise<T> {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "fe-gate-"));
  try {
    const transcriptPath = path.join(dir, "session.jsonl");
    let entries: unknown;
    try {
      entries = ctx.sessionManager?.getEntries?.();
    } catch {
      entries = undefined;
    }
    fs.writeFileSync(transcriptPath, mapTranscript(entries));
    return await run(transcriptPath);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

function skipEvent(event: GateEvent): boolean {
  if (event.parentToolCallId) return true;
  return event.toolName !== "edit" && event.toolName !== "write" && event.toolName !== "ast_edit"
    && event.toolName !== "bash";
}

async function handleToolCall(
  event: GateEvent,
  ctx: GateCtx,
): Promise<{ block: boolean; reason: string } | undefined> {
  if (skipEvent(event)) return undefined;
  try {
    return await withTranscript(ctx, async (transcriptPath) => {
      const payloads = toPayload(event, ctx, transcriptPath);
      // The transcript file is new on every call, so declared labels are keyed by the session id.
      const sessionId = sessionIdOf(ctx);
      for (const payload of payloads) {
        const outcome = await runGate(sessionId ? { ...payload, session_id: sessionId } : payload);
        if (outcome.kind === "deny") {
          showGateStatus(ctx, "blocked");
          return { block: true, reason: outcome.reason };
        }
      }
      // Most bash commands write no frontend file, so an allowed bash call leaves the verdict as it is.
      if (payloads.length > 0 && event.toolName !== "bash") showGateStatus(ctx, "ok");
      return undefined;
    });
  } catch {
    // Fail open: a broken gate never blocks the edit.
    return undefined;
  }
}

function resultModification(event: GateEvent, text: string, isError: boolean): ResultModification {
  const original: unknown[] = Array.isArray(event.content) ? event.content : [];
  const block = { type: "text", text };
  const modification: ResultModification = {
    content: isError ? [block, ...original] : [...original, block],
  };
  if (isError) modification.isError = true;
  if (event.structuredContent !== undefined) modification.structuredContent = event.structuredContent;
  return modification;
}

async function handleToolResult(event: GateEvent, ctx: GateCtx): Promise<ResultModification | undefined> {
  if (skipEvent(event)) return undefined;
  try {
    return await withTranscript(ctx, async (transcriptPath) => {
      const payloads = toPayload(event, ctx, transcriptPath);
      const sessionId = sessionIdOf(ctx);
      let note: string | undefined;
      for (const payload of payloads) {
        const outcome = await runGate(sessionId ? { ...payload, session_id: sessionId } : payload);
        if (outcome.kind === "post-error") {
          showGateStatus(ctx, "blocked");
          return resultModification(event, outcome.text, true);
        }
        if (outcome.kind === "post-note" && note === undefined) note = outcome.text;
      }
      if (payloads.length === 0) return undefined;
      if (event.toolName !== "bash" || note !== undefined) {
        showGateStatus(ctx, note === undefined ? "ok" : "note");
      }
      return note === undefined ? undefined : resultModification(event, note, false);
    });
  } catch {
    // Fail open: a broken gate never rewrites the result.
    return undefined;
  }
}

async function handleBeforeAgentStart(event: GateEvent, ctx: GateCtx): Promise<void> {
  const prompt = typeof event.prompt === "string" ? event.prompt : "";
  if (!prompt) return;
  try {
    await withTranscript(ctx, async (transcriptPath) => {
      const cwd = typeof ctx.cwd === "string" ? ctx.cwd : "";
      const sessionId = sessionIdOf(ctx);
      const payload: GatePayload = {
        hook_event_name: "UserPromptSubmit",
        prompt,
        tool_input: {},
        cwd,
        transcript_path: transcriptPath,
        ...(sessionId ? { session_id: sessionId } : {}),
      };
      // The rules are always-on here, so the reply is only a signal: this prompt
      // matched an intent the gate knows.
      const outcome = await runGate(payload);
      if (outcome.kind === "prompt-note") showGateStatus(ctx, "rules");
    });
  } catch {
    // Fail open: a broken gate never blocks the prompt.
  }
}

export default function (pi: ExtensionAPI): void {
  pi.on("tool_call", handleToolCall);
  pi.on("tool_result", handleToolResult);
  pi.on("before_agent_start", handleBeforeAgentStart);
  // A resumed session must not keep the verdict of the previous one.
  pi.on("session_start", (_event, ctx) => {
    showGateStatus(ctx, "ok");
  });
}
