#!/usr/bin/env python3
"""PreToolUse safety guard for Antigravity and Claude Code hooks. Stdlib only.

Parses shell commands by subcommand token (avoiding false positives on quoted commit
messages, grep patterns, quoted ";"/"|" args, or `git push --force-with-lease`) while
catching multiline commands, backslash-newline continuations, subshells `(...)`,
nested command substitutions `$(...)` / backticks, shell `-c`/`-lc`/`-ec` wrappers,
global git flags (`git -C`), split `rm -r -f`, Windows `.exe` binaries, PowerShell
`Remove-Item`, and destructive SQL (`DROP TABLE/DATABASE/SCHEMA`, `TRUNCATE`).
"""

import json
import os
import re
import shlex
import sys

WRAPPER_CMDS = {"sudo", "env", "command", "nohup", "time"}
GIT_OPTS_WITH_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
RM_CMDS = {"rm"}
PS_REMOVE_CMDS = {"remove-item", "ri", "del", "erase", "rd", "rmdir"}
SEARCH_OR_PRINT_CMDS = {"echo", "printf", "grep", "egrep", "fgrep", "rg", "ag", "ack"}
SEGMENT_DELIMS = {";", "|", "&", "\n", "(", ")"}
MAX_RECURSION_DEPTH = 6
SQL_DESTRUCTIVE_RE = re.compile(
    r"\b(?:DROP\s+(?:TABLE|DATABASE|SCHEMA)\b|TRUNCATE\s+(?:TABLE\s+)?[A-Za-z0-9_`\"'.]+)",
    re.I,
)


def _norm_cmd_name(tok: str) -> str:
    base = os.path.basename(tok.replace("\\", "/")).lower()
    return base[:-4] if base.endswith(".exe") else base


def extract_command(payload: dict):
    """Return (host_kind, command_str) for Antigravity or Claude Code PreToolUse payloads."""
    if not isinstance(payload, dict):
        return "unknown", ""
    if "toolCall" in payload:
        tool_call = payload.get("toolCall")
        if not isinstance(tool_call, dict):
            return "antigravity", ""
        args = tool_call.get("args")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        if not isinstance(args, dict):
            return "antigravity", ""
        cmd = args.get("CommandLine") or args.get("command") or ""
        return "antigravity", cmd if isinstance(cmd, str) else ""
    if "tool_input" in payload:
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            return "claude", ""
        cmd = tool_input.get("command") or ""
        return "claude", cmd if isinstance(cmd, str) else ""
    return "unknown", ""


def _skip_backtick_span(cmd: str, start: int) -> int:
    n = len(cmd)
    j = start + 1
    while j < n:
        if cmd[j] == "\\":
            j += 2
            continue
        if cmd[j] == "`":
            return j + 1
        j += 1
    return n


def _scan_dollar_paren(cmd: str, start: int, scan_depth: int = 0):
    """Return (inner_cmd, next_index) for $(...) starting at `start`."""
    n = len(cmd)
    if scan_depth > 12:
        return cmd[start + 2 :], n
    depth = 1
    j = start + 2
    sub_s = sub_d = False
    while j < n and depth > 0:
        c2 = cmd[j]
        if sub_s:
            sub_s = c2 != "'"
            j += 1
            continue
        if c2 == "\\":
            j += 2
            continue
        if c2 == "$" and j + 1 < n and cmd[j + 1] == "(":
            _, j = _scan_dollar_paren(cmd, j, scan_depth + 1)
            continue
        if c2 == "`":
            j = _skip_backtick_span(cmd, j)
            continue
        if sub_d:
            sub_d = c2 != '"'
            j += 1
            continue
        if c2 == "#" and (j == start + 2 or cmd[j - 1] in " \t\r\n;|&()"):
            while j < n and cmd[j] != "\n":
                j += 1
            continue
        if c2 in ("'", '"'):
            sub_s = c2 == "'"
            sub_d = c2 == '"'
            j += 1
            continue
        if c2 in ("(", ")"):
            depth += 1 if c2 == "(" else -1
        j += 1
    end_inner = (j - 1) if depth == 0 else j
    return cmd[start + 2 : max(start + 2, end_inner)], j


def _preprocess_and_extract_substitutions(raw_cmd: str):
    """Mark unquoted segment delimiters with NUL, strip comments/continuations, extract $(...) / `...`."""
    cmd = raw_cmd.replace("\x00", " ")
    out = []
    subs = []
    in_single = False
    in_double = False
    i = 0
    n = len(cmd)

    while i < n:
        ch = cmd[i]
        if in_single:
            if ch == "'":
                in_single = False
            out.append(ch)
            i += 1
            continue

        if ch == "\\":
            if i + 1 < n and cmd[i + 1] == "\n":
                i += 2
                continue
            if i + 2 < n and cmd[i + 1] == "\r" and cmd[i + 2] == "\n":
                i += 3
                continue
            out.append(ch)
            if i + 1 < n:
                out.append(cmd[i + 1])
                i += 2
            else:
                i += 1
            continue

        if ch == "$" and i + 1 < n and cmd[i + 1] == "(":
            inner, j = _scan_dollar_paren(cmd, i)
            subs.append(inner)
            out.append("__SUB__")
            i = j
            continue

        if ch == "`":
            end_bt = _skip_backtick_span(cmd, i)
            subs.append(cmd[i + 1 : max(i + 1, end_bt - 1 if end_bt <= n and cmd[end_bt - 1] == "`" else end_bt)])
            out.append("__SUB__")
            i = end_bt
            continue

        if in_double:
            if ch == '"':
                in_double = False
            out.append(ch)
            i += 1
            continue

        if ch in ("'", '"'):
            in_single = ch == "'"
            in_double = ch == '"'
            out.append(ch)
            i += 1
            continue
        if ch == "#" and (i == 0 or cmd[i - 1] in " \t\r\n;|&()"):
            while i < n and cmd[i] != "\n":
                i += 1
            continue
        if ch in SEGMENT_DELIMS:
            out.append("\x00")
            i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out), subs


def _split_subcommands(nul_delimited_cmd: str) -> list:
    segments = []
    for chunk in nul_delimited_cmd.split("\x00"):
        stripped = chunk.strip()
        if not stripped:
            continue
        try:
            tokens = shlex.split(stripped, posix=True)
        except ValueError:
            tokens = stripped.split()
        if tokens:
            segments.append(tokens)
    return segments


def _strip_wrappers(tokens: list) -> list:
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if "=" in tok and not tok.startswith("-") and i < len(tokens) - 1:
            i += 1
            continue
        if _norm_cmd_name(tok) in WRAPPER_CMDS:
            i += 1
            while i < len(tokens) and (tokens[i].startswith("-") or "=" in tokens[i]):
                if tokens[i] in ("-u", "-g", "-C") and i + 1 < len(tokens):
                    i += 2
                else:
                    i += 1
            continue
        break
    return tokens[i:]


def _check_git(args: list):
    i = 0
    while i < len(args):
        tok = args[i]
        if tok in GIT_OPTS_WITH_ARG:
            i += 2
            continue
        if any(tok.startswith(opt + "=") for opt in GIT_OPTS_WITH_ARG) or tok.startswith("-"):
            i += 1
            continue
        break
    if i >= len(args):
        return None
    sub = args[i]
    rest = args[i + 1 :]
    if sub == "push":
        for t in rest:
            if t == "--":
                break
            if t in ("-f", "--force") or (t.startswith("-") and not t.startswith("--") and "f" in t[1:]):
                return "force push rewrites remote history"
        return None
    if sub == "reset":
        return "git reset --hard discards uncommitted changes" if "--hard" in rest else None
    if sub == "clean":
        flags = [t for t in rest if t.startswith("-")]
        if "-n" in flags or "--dry-run" in flags or any(not f.startswith("--") and "n" in f[1:] for f in flags):
            return None
        if "--force" in flags or any(not f.startswith("--") and "f" in f[1:] for f in flags):
            return "git clean -f permanently deletes untracked files"
        return None
    if sub in ("checkout", "restore") and "." in rest:
        return f"git {sub} . discards working-tree edits"
    if sub == "stash" and rest and rest[0] in ("drop", "clear"):
        return f"git stash {rest[0]} permanently drops stashed work"
    return None


def _check_rm(args: list):
    has_rec = has_force = False
    for tok in args:
        if tok == "--":
            break
        if tok == "--recursive":
            has_rec = True
            continue
        if tok == "--force":
            has_force = True
            continue
        if tok.startswith("-") and not tok.startswith("--"):
            flags = tok[1:]
            if "r" in flags or "R" in flags:
                has_rec = True
            if "f" in flags:
                has_force = True
    return "recursive forced file deletion" if (has_rec and has_force) else None


def _unwrap_shell_c(rest: list):
    idx = 0
    while idx < len(rest):
        arg = rest[idx]
        if arg == "--":
            break
        if arg in ("-o", "+o"):
            idx += 2
            continue
        if arg == "-c" or (arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:]):
            return rest[idx + 1] if idx + 1 < len(rest) else None
        if arg.startswith("-") or arg.startswith("+"):
            idx += 1
            continue
        break
    return None


def _check_segment(raw_tokens: list, depth: int = 0):
    tokens = _strip_wrappers(raw_tokens)
    if not tokens:
        return None
    head = _norm_cmd_name(tokens[0])
    rest = tokens[1:]
    if head in SEARCH_OR_PRINT_CMDS:
        return None
    if head == "git":
        return _check_git(rest)
    if head in RM_CMDS:
        return _check_rm(rest)
    if head in PS_REMOVE_CMDS:
        low_flags = {t.lower() for t in rest if t.startswith("-")}
        if (low_flags & {"-recurse", "-r"}) and (low_flags & {"-force", "-fo"}):
            return "PowerShell recursive forced deletion"
        return None
    if head in ("sh", "bash", "zsh"):
        inner = _unwrap_shell_c(rest)
        return detect_destructive_reason(inner, depth + 1) if inner else None
    joined = " ".join(tokens)
    if SQL_DESTRUCTIVE_RE.search(joined):
        return "destructive SQL table/database operation"
    return None


def detect_destructive_reason(cmd: str, _depth: int = 0):
    if not cmd or _depth > MAX_RECURSION_DEPTH:
        return None
    cleaned, subs = _preprocess_and_extract_substitutions(cmd)
    for seg in _split_subcommands(cleaned):
        reason = _check_segment(seg, _depth)
        if reason:
            return reason
    for sub_cmd in subs:
        reason = detect_destructive_reason(sub_cmd, _depth + 1)
        if reason:
            return reason
    return None


def evaluate_payload(payload: dict) -> dict:
    host, cmd = extract_command(payload)
    if not cmd:
        return {"decision": "allow"} if host == "antigravity" else {}

    why = detect_destructive_reason(cmd)
    if why:
        msg = f"[real guard] Confirm destructive command ({why}): {cmd[:140]}"
        if host == "antigravity":
            return {"decision": "force_ask", "reason": msg}
        if host == "claude":
            return {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "ask",
                    "permissionDecisionReason": msg,
                }
            }
        return {"decision": "ask", "reason": msg}
    return {"decision": "allow"} if host == "antigravity" else {}


def main() -> int:
    raw_bytes = sys.stdin.buffer.read()
    raw = raw_bytes.decode("utf-8", errors="replace")
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as exc:
        print(f"[real guard] invalid hook JSON on stdin: {exc}", file=sys.stderr)
        sys.stdout.write(json.dumps({"decision": "allow"}) + "\n")
        return 0
    sys.stdout.write(json.dumps(evaluate_payload(payload)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
