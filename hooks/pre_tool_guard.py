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

WRAPPER_CMDS = {"sudo", "command", "nohup", "time", "exec"}
SUDO_OPTS_WITH_ARG = {
    "-u", "-g", "-C", "-h", "-p", "-U", "-r", "-t", "-T", "-D", "-R",
    "--user", "--group", "--host", "--prompt", "--chdir", "--chroot",
    "--close-from", "--command-timeout", "--role", "--type", "--other-user",
}
ENV_OPTS_WITH_ARG = {"-u", "-C", "-P", "-a", "--unset", "--chdir", "--argv0"}
ENV_SHORT_VALUE_FLAGS = {"u", "C", "P", "a"}
WRAPPER_OPTS_BY_CMD = {
    "sudo": SUDO_OPTS_WITH_ARG,
    "exec": {"-a"},
    "time": {"-o", "-f", "--output", "--format"},
}
WRAPPER_SHORT_VALUE_FLAGS = {
    "sudo": {"u", "g", "C", "h", "p", "U", "r", "t", "T", "D", "R"},
    "exec": {"a"},
    "time": {"o", "f"},
}
GIT_OPTS_WITH_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
PUSH_OPTS_WITH_ARG = {"--receive-pack", "--exec", "-o", "--push-option"}
XARGS_OPTS_WITH_ARG = {
    "-n", "-L", "-I", "-P", "-d", "-a", "-s", "-E", "-J", "-R", "-S",
    "--max-args", "--max-procs", "--delimiter", "--arg-file",
}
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
        head = _norm_cmd_name(tok)
        if head in WRAPPER_CMDS:
            opts_with_arg = WRAPPER_OPTS_BY_CMD.get(head, set())
            short_val_flags = WRAPPER_SHORT_VALUE_FLAGS.get(head, set())
            i += 1
            while i < len(tokens) and (tokens[i].startswith("-") or "=" in tokens[i]):
                cur = tokens[i]
                if cur == "--":
                    i += 1
                    break
                if cur in opts_with_arg and i + 1 < len(tokens):
                    i += 2
                    continue
                if cur.startswith("-") and not cur.startswith("--") and short_val_flags:
                    consumed = False
                    for pos, ch in enumerate(cur[1:], start=1):
                        if ch in short_val_flags:
                            i += 1 if pos < len(cur) - 1 else 2
                            consumed = True
                            break
                    if consumed:
                        continue
                i += 1
            continue
        break
    return tokens[i:]


def _check_git_push(rest: list):
    positionals = []
    has_repo = False
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok == "--":
            positionals.extend(rest[i + 1 :])
            break
        if tok == "--repo":
            has_repo = True
            i += 2
            continue
        if tok.startswith("--repo="):
            has_repo = True
            i += 1
            continue
        if tok in PUSH_OPTS_WITH_ARG:
            i += 2
            continue
        if tok in ("-f", "--force") or (tok.startswith("-") and not tok.startswith("--") and "f" in tok[1:]):
            return "force push rewrites remote history"
        if not tok.startswith("-"):
            positionals.append(tok)
        i += 1
    refs = positionals if has_repo else positionals[1:]
    if any(ref.startswith("+") for ref in refs):
        return "force push via +refspec rewrites remote history"
    return None


def _check_git_clean(rest: list):
    dry_run = False
    has_force = False
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok == "--":
            break
        if tok in ("-e", "--exclude"):
            i += 2
            continue
        if tok.startswith("--exclude="):
            i += 1
            continue
        if tok == "--dry-run":
            dry_run = True
            i += 1
            continue
        if tok == "--no-dry-run":
            dry_run = False
            i += 1
            continue
        if tok == "--force":
            has_force = True
            i += 1
            continue
        if tok.startswith("-") and not tok.startswith("--"):
            for ch in tok[1:]:
                if ch == "e":
                    break
                if ch == "n":
                    dry_run = True
                if ch == "f":
                    has_force = True
        i += 1
    if has_force and not dry_run:
        return "git clean -f permanently deletes untracked files"
    return None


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
        return _check_git_push(rest)
    if sub == "reset":
        return "git reset --hard discards uncommitted changes" if "--hard" in rest else None
    if sub == "clean":
        return _check_git_clean(rest)
    if sub in ("checkout", "restore") and any(t in (".", "./") for t in rest):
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


def _join_env_split(payload: str, tail: list) -> str:
    quoted_tail = " ".join(shlex.quote(t) for t in tail)
    return f"{payload} {quoted_tail}".strip() if quoted_tail else payload


def _unwrap_env(rest: list):
    """Return (is_split_str, payload_or_tokens) by scanning only env's own leading flags."""
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok == "--":
            return False, rest[i + 1 :]
        if tok in ENV_OPTS_WITH_ARG:
            i += 2
            continue
        if tok in ("-S", "--split-string"):
            payload = rest[i + 1] if i + 1 < len(rest) else ""
            return True, _join_env_split(payload, rest[i + 2 :])
        if tok.startswith("--split-string="):
            return True, _join_env_split(tok.split("=", 1)[1], rest[i + 1 :])
        if tok.startswith("-") and not tok.startswith("--"):
            consumed = False
            for pos, ch in enumerate(tok[1:], start=1):
                if ch in ENV_SHORT_VALUE_FLAGS:
                    i += 1 if pos < len(tok) - 1 else 2
                    consumed = True
                    break
                if ch == "S":
                    suffix = tok[pos + 1 :]
                    if suffix:
                        return True, _join_env_split(suffix, rest[i + 1 :])
                    payload = rest[i + 1] if i + 1 < len(rest) else ""
                    return True, _join_env_split(payload, rest[i + 2 :])
            if consumed:
                continue
            i += 1
            continue
        if tok.startswith("-") or ("=" in tok and not tok.startswith("-")):
            i += 1
            continue
        return False, rest[i:]
    return False, []


def _unwrap_xargs_target(rest: list) -> list:
    i = 0
    while i < len(rest) and rest[i].startswith("-"):
        tok = rest[i]
        if tok == "--":
            return rest[i + 1 :]
        if tok in XARGS_OPTS_WITH_ARG and i + 1 < len(rest):
            i += 2
            continue
        i += 1
    return rest[i:]


def _unwrap_powershell_cmd(rest: list):
    i = 0
    while i < len(rest):
        low = rest[i].lower()
        if low == "-file":
            return None
        if low in ("-c", "-command"):
            return " ".join(rest[i + 1 :]) if i + 1 < len(rest) else None
        i += 1
    return None


def _ps_active_flags(rest: list) -> set:
    active = set()
    for tok in rest:
        if not tok.startswith("-"):
            continue
        if ":" in tok:
            name, val = tok.split(":", 1)
            if val.lower() in ("$false", "0"):
                continue
            active.add(name.lower())
        else:
            active.add(tok.lower())
    return active


def _check_segment(raw_tokens: list, depth: int = 0):
    if depth > MAX_RECURSION_DEPTH:
        return "shell nesting exceeds guard depth limit"
    tokens = _strip_wrappers(raw_tokens)
    if not tokens:
        return None
    head = _norm_cmd_name(tokens[0])
    rest = tokens[1:]
    if head in SEARCH_OR_PRINT_CMDS:
        return None
    if head == "env":
        is_split, payload = _unwrap_env(rest)
        if not payload:
            return None
        return detect_destructive_reason(payload, depth + 1) if is_split else _check_segment(payload, depth + 1)
    if head == "xargs":
        target = _unwrap_xargs_target(rest)
        return _check_segment(target, depth + 1) if target else None
    if head == "eval":
        eval_args = rest[1:] if rest and rest[0] == "--" else rest
        return detect_destructive_reason(" ".join(eval_args), depth + 1) if eval_args else None
    if head == "git":
        return _check_git(rest)
    if head in RM_CMDS:
        return _check_rm(rest)
    if head in PS_REMOVE_CMDS:
        low_flags = _ps_active_flags(rest)
        if (low_flags & {"-recurse", "-r"}) and (low_flags & {"-force", "-fo"}):
            return "PowerShell recursive forced deletion"
        return None
    if head in ("sh", "bash", "zsh"):
        inner = _unwrap_shell_c(rest)
        return detect_destructive_reason(inner, depth + 1) if inner else None
    if head in ("pwsh", "powershell"):
        inner = _unwrap_powershell_cmd(rest)
        return detect_destructive_reason(inner, depth + 1) if inner else None
    joined = " ".join(tokens)
    if SQL_DESTRUCTIVE_RE.search(joined):
        return "destructive SQL table/database operation"
    return None


def detect_destructive_reason(cmd: str, _depth: int = 0):
    if not cmd:
        return None
    if _depth > MAX_RECURSION_DEPTH:
        return "shell nesting exceeds guard depth limit"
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
