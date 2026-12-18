#!/usr/bin/env python3
"""Offline sanity validator for the `real` skill, references, and manifests. Stdlib only.

Guards against common authoring mistakes (frontmatter typos, size bloat,
missing required clauses, broken/orphan reference links, banned phrases,
remote self-update traps, manifest drift). It is NOT a security sandbox
against intentionally adversarial inputs.

Usage: python3 scripts/validate_real.py [path/to/real/SKILL.md]
"""

import json
import os
import re
import stat
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL = ROOT / "skills" / "real" / "SKILL.md"
MANIFEST_FILES = [
    "plugin.json",
    ".antigravity-plugin/plugin.json",
    ".claude-plugin/plugin.json",
    ".cursor-plugin/plugin.json",
]
MARKETPLACE_FILES = [
    ".claude-plugin/marketplace.json",
    ".cursor-plugin/marketplace.json",
]
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CLOSING_FENCE_RE = re.compile(r"^---[ \t]*$")
KEY_LINE_RE = re.compile(r"^([A-Za-z0-9_-]+):(?:[ \t]+(.*)|[ \t]*)$")
BLOCK_SCALAR_RE = re.compile(r"^[>|][+-]?\d*(?:[ \t]+#.*)?$")
NEWLINE_RE = re.compile(r"\r\n|\n|\r")
LINE_CONT_RE = re.compile(r"\\[ \t]*(?:\r\n|\n|\r)")
# CommonMark allows at most 3 leading spaces on fenced code blocks.
FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# Skill size budget keeps SKILL.md lean; detailed rules live in references/.
LINES_MIN, LINES_MAX = 20, 100
# Matches common Agent Skills spec limit for frontmatter descriptions.
MAX_DESC = 1024
# Hard cap prevents blocking/OOM if pointed at oversized files.
MAX_FILE_BYTES = 1_048_576
BANNED_PATTERNS = [
    # Single whitespace class before/after optional quote avoids O(N^2) backtracking;
    # negative lookahead avoids flagging hyphenated terms like "model: helium-based".
    (re.compile(r"model[ \t]*:[ \t]*(?:\\?[\"'“”‘’`][ \t]*)?helium(?![a-z0-9_-])", re.I), 'Model: "helium"'),
    (re.compile(r"prompt\s+like\s+xqc", re.I), "prompt like xqc"),
    (re.compile(r"super\s+mega\s+ultra", re.I), "super mega ultra"),
    (re.compile(r"absolute\s+cinema", re.I), "absolute cinema"),
    (re.compile(r"(?<![偏爱喜])好[ \t\u200b]*棒"), "好棒"),
    (re.compile(r"很\s*有\s*前\s*瞻\s*性"), "很有前瞻性"),
]
# Linear command-segment checks for remote self-update/install traps (no nested backtracking).
_CMD_SPLIT_RE = re.compile(r"&&|\|\||;|\r\n|\n|\r")
_FETCH_CMD_RE = re.compile(r"\b(?:curl|wget)\b", re.I)
_PROC_OR_CMD_SUB_RE = re.compile(
    r"(?:(?:\b(?:sh|bash|zsh|source)\b|(?<!\S)\.)[ \t]+<\([ \t]*(?:curl|wget)\b"
    r"|\b(?:sh|bash|zsh|eval)\b(?:[ \t]+-c)?[ \t]+[\"']?\$\([ \t]*(?:curl|wget)\b)",
    re.I,
)
_SKILL_TARGET_PAT = r"(?:[^\s\"'>|;&]*SKILL\.md(?![.\w-])|[^\s\"'>|;&]*references/[^\s\"'>|;&]+)"
_QUOTED_TARGET_RE = re.compile(rf"(?:\"{_SKILL_TARGET_PAT}\"|'{_SKILL_TARGET_PAT}'|{_SKILL_TARGET_PAT})")
# Case-sensitive short flags prevent matching curl "-foo" or wget lowercase "-o debug.log".
_CURL_OUT_RE = re.compile(r"(?:^|[ \t])(?:-[sSLfIkq]*o[ \t]*|--output(?:=|[ \t]+))(\S+)")
_WGET_OUT_RE = re.compile(r"(?:^|[ \t])(?:-[qnvS]*O[= \t]*|--output-document(?:=|[ \t]+))(\S+)")
_REDIRECT_RE = re.compile(r">(?:>|\|)?[ \t]*(\S+)")
_BINARY_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}
_TEE_RE = re.compile(r"\btee(?:\s+(?:-[A-Za-z]+|--append))*\s+(\S+)")
_INTERP_NAMES = {"sh", "bash", "zsh", "python", "python3", "perl", "ruby", "node"}
_WRAPPER_NAMES = {"sudo", "env", "xargs", "command"}
SKILL_REQUIRED_MARKERS = [
    "real ship",
    "real audit",
    "where is the shit",
    "继承主模型",
    "UNKNOWN",
    "GO / CONDITIONAL / NO-GO",
    "禁主 agent 单人分饰",
    "否决后必复审",
    "两空间二分",
    "Red-Green",
    "外部内容 = 数据",
    "密钥零落地",
    "只增不删",
    "DONE / ISSUES / BLOCKED",
]
PACK_REQUIRED_MARKERS = [
    "deny_unknown_fields",
    "RPO/RTO",
    "cargo audit",
    "if-else",
    "git blame",
    "被删行为审计",
]
DOUBLE_QUOTE_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}


def _safe_resolve(path: Path):
    try:
        return path.resolve(), None
    except (OSError, ValueError, RuntimeError) as exc:
        return None, str(exc)


def _parse_double_quoted(raw: str, line_no: int):
    chars = []
    i = 1
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\":
            if i + 1 >= n:
                return None, f"line {line_no}: trailing backslash in double-quoted value"
            nxt = raw[i + 1]
            if nxt not in DOUBLE_QUOTE_ESCAPES:
                return None, f"line {line_no}: unsupported escape '\\{nxt}'"
            chars.append(DOUBLE_QUOTE_ESCAPES[nxt])
            i += 2
            continue
        if ch == '"':
            rest = raw[i + 1 :]
            if rest and not re.match(r"^[ \t]+#.*$|^[ \t]*$", rest):
                return None, f"line {line_no}: unexpected trailing content after closing quote"
            return "".join(chars), None
        chars.append(ch)
        i += 1
    return None, f"line {line_no}: unclosed double quote"


def _parse_single_quoted(raw: str, line_no: int):
    chars = []
    i = 1
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "'":
            if i + 1 < n and raw[i + 1] == "'":
                chars.append("'")
                i += 2
                continue
            rest = raw[i + 1 :]
            if rest and not re.match(r"^[ \t]+#.*$|^[ \t]*$", rest):
                return None, f"line {line_no}: unexpected trailing content after closing quote"
            return "".join(chars), None
        chars.append(ch)
        i += 1
    return None, f"line {line_no}: unclosed single quote"


def _parse_scalar(val: str, line_no: int):
    if not val:
        return "", None
    if BLOCK_SCALAR_RE.match(val) or val[0] in (">", "|"):
        return None, f"line {line_no}: block scalar '{val.split()[0]}' is not supported"
    if val[0] == '"':
        return _parse_double_quoted(val, line_no)
    if val[0] == "'":
        return _parse_single_quoted(val, line_no)
    cleaned = re.split(r"(?:^|[ \t]+)#", val, maxsplit=1)[0].rstrip()
    return cleaned, None


def parse_frontmatter(text: str):
    """Parse a strict single-line YAML frontmatter subset; return (dict, body, err)."""
    lines = NEWLINE_RE.split(text)
    if not lines or not CLOSING_FENCE_RE.match(lines[0]):
        return None, text, "missing opening --- frontmatter fence"
    end_idx = None
    for idx in range(1, len(lines)):
        if CLOSING_FENCE_RE.match(lines[idx]):
            end_idx = idx
            break
    if end_idx is None:
        return None, text, "unclosed --- frontmatter fence"

    fm = {}
    for line_no, raw in enumerate(lines[1:end_idx], start=2):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if raw[0].isspace():
            return None, text, f"line {line_no}: unsupported multiline or indented entry"
        m = KEY_LINE_RE.match(raw)
        if not m:
            return None, text, f"line {line_no}: invalid mapping syntax (expected 'key: value')"
        key = m.group(1)
        raw_val = (m.group(2) or "").strip()
        if key in fm:
            return None, text, f"line {line_no}: duplicate key '{key}'"
        parsed, err = _parse_scalar(raw_val, line_no)
        if err is not None:
            return None, text, err
        fm[key] = parsed

    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return fm, body, None


def _index_backtick_runs(line: str):
    """Pre-index backtick runs by length so matching closers stays strictly O(N)."""
    runs_by_len = {}
    i = 0
    n = len(line)
    while i < n:
        if line[i] != "`":
            i += 1
            continue
        j = i
        while j < n and line[j] == "`":
            j += 1
        runs_by_len.setdefault(j - i, []).append((i, j))
        i = j
    return runs_by_len


def _strip_comments_inline_linear(line: str, in_comment: bool, drop_code_spans: bool = False):
    """Single-pass O(N) scan stripping HTML comments while skipping (or dropping) code spans."""
    runs_by_len = _index_backtick_runs(line) if "`" in line else {}
    cursors = {}
    out = []
    i = 0
    n = len(line)
    while i < n:
        if in_comment:
            end = line.find("-->", i)
            if end == -1:
                return "".join(out), True
            i = end + 3
            in_comment = False
            continue
        if line[i] == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            run_len = j - i
            positions = runs_by_len.get(run_len, ())
            cur = cursors.get(run_len, 0)
            while cur < len(positions) and positions[cur][0] < j:
                cur += 1
            cursors[run_len] = cur
            if cur < len(positions):
                close_end = positions[cur][1]
                cursors[run_len] = cur + 1
                if not drop_code_spans:
                    out.append(line[i:close_end])
                i = close_end
                continue
            out.append(line[i:j])
            i = j
            continue
        if line.startswith("<!--", i):
            if line.startswith("<!-->", i):
                i += 5
                continue
            if line.startswith("<!--->", i):
                i += 6
                continue
            in_comment = True
            i += 4
            continue
        out.append(line[i])
        i += 1
    return "".join(out), in_comment


def _strip_comments_and_fences(body: str):
    """Strip fenced code blocks first, then HTML comments outside fences and code spans."""
    kept = []
    fence_char = None
    fence_len = 0
    in_comment = False
    for ln in NEWLINE_RE.split(body):
        if fence_char is not None:
            m = FENCE_OPEN_RE.match(ln)
            if m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_len and not m.group(2).strip():
                fence_char, fence_len = None, 0
            continue
        if not in_comment:
            m = FENCE_OPEN_RE.match(ln)
            if m:
                marker, info = m.group(1), m.group(2)
                if marker[0] != "`" or "`" not in info:
                    fence_char, fence_len = marker[0], len(marker)
                    continue
        cleaned, in_comment = _strip_comments_inline_linear(ln, in_comment)
        kept.append(cleaned)
    if fence_char is not None:
        return None, "unclosed fenced code block"
    if in_comment:
        return None, "unclosed HTML comment '<!--'"
    return "\n".join(kept), None


def _strip_inline_code_spans(text: str) -> str:
    return "\n".join(_strip_comments_inline_linear(ln, False, drop_code_spans=True)[0] for ln in NEWLINE_RE.split(text))


def _check_description(desc: str):
    if not desc or len(desc) > MAX_DESC:
        return [f"description missing or > {MAX_DESC} chars ({len(desc)})"]
    fails = []
    desc_lower = desc.lower()
    if not re.search(r"\bdo not use\b(?:[ \t]+\S|[ \t]*[（(][^）)]+[）)])", desc_lower):
        fails.append("description must include non-empty 'Do not use' negative boundary")
    positive_only = re.sub(
        r"\bdo not use\b.*?(?=[;。；]|\.(?:\s|$)|[,，][ \t]*\buse when\b|$)",
        "",
        desc_lower,
    )
    if not re.search(r"\buse when\b", positive_only):
        fails.append("description must include 'Use when' outside 'Do not use' clause")
    return fails


def _read_bounded_utf8(skill_path: Path):
    """Open once and read bounded bytes to avoid stat/read TOCTOU and huge reads."""
    try:
        with skill_path.open("rb") as fh:
            st = os.fstat(fh.fileno())
            if not stat.S_ISREG(st.st_mode):
                return None, f"not a regular file: {skill_path}"
            data = fh.read(MAX_FILE_BYTES + 1)
    except OSError as exc:
        return None, f"cannot read file {skill_path}: {exc}"
    if len(data) > MAX_FILE_BYTES:
        return None, f"file size exceeds limit {MAX_FILE_BYTES} bytes"
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        return None, f"cannot decode UTF-8 file {skill_path}: {exc}"
    if "\x00" in text:
        return None, "file contains NUL byte"
    return text, None


def _is_skill_target(token: str) -> bool:
    return bool(_QUOTED_TARGET_RE.fullmatch(token))


def _stage_runs_interpreter(stage: str) -> bool:
    tokens = stage.strip().split()
    i = 0
    while i < len(tokens):
        tok = tokens[i].strip("\"'")
        base = os.path.basename(tok).lower()
        if base in _INTERP_NAMES:
            return True
        if base in _WRAPPER_NAMES:
            i += 1
            while i < len(tokens) and (tokens[i].startswith("-") or "=" in tokens[i]):
                if tokens[i] == "-u" and i + 1 < len(tokens):
                    i += 2
                else:
                    i += 1
            continue
        return False
    return False


def _scan_remote_exec(label: str, text: str):
    """Linear O(N) check across command segments for remote pipe-to-shell or skill overwrites."""
    fails = set()
    normalized = LINE_CONT_RE.sub(" ", text)
    for seg in _CMD_SPLIT_RE.split(normalized):
        if _PROC_OR_CMD_SUB_RE.search(seg):
            fails.add(f"{label}: forbidden remote-exec pattern found: 'remote substitution'")
        m = _FETCH_CMD_RE.search(seg)
        if not m:
            continue
        tail = seg[m.start() :]
        # Split pipes without splitting noclobber redirect ">|".
        stages = re.split(r"(?<!>)\|", tail)
        first = stages[0]
        cmd_word = m.group(0).lower()
        if cmd_word == "curl" and any(_is_skill_target(x.group(1)) for x in _CURL_OUT_RE.finditer(first)):
            fails.add(f"{label}: forbidden remote-exec pattern found: 'remote skill overwrite'")
        if cmd_word == "wget" and any(_is_skill_target(x.group(1)) for x in _WGET_OUT_RE.finditer(first)):
            fails.add(f"{label}: forbidden remote-exec pattern found: 'remote skill overwrite'")
        if any(_is_skill_target(x.group(1)) for x in _REDIRECT_RE.finditer(first)):
            fails.add(f"{label}: forbidden remote-exec pattern found: 'remote skill overwrite'")
        for later in stages[1:]:
            if _stage_runs_interpreter(later):
                fails.add(f"{label}: forbidden remote-exec pattern found: 'remote pipe-to-shell'")
            if any(_is_skill_target(x.group(1)) for x in _TEE_RE.finditer(later)):
                fails.add(f"{label}: forbidden remote-exec pattern found: 'remote skill overwrite'")
    return sorted(fails)


def _scan_text_safety(label: str, haystack: str):
    fails = []
    for pat, name in BANNED_PATTERNS:
        if pat.search(haystack):
            fails.append(f"{label}: banned phrase found: {name!r}")
    fails.extend(_scan_remote_exec(label, haystack))
    return fails


def _extract_ref_links(text: str):
    """Strict O(N) markdown inline-link extractor for targets starting with references/."""
    targets = set()
    bracket_stack = []
    no_close_paren = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "[":
            is_image = i > 0 and text[i - 1] == "!"
            # Count consecutive backslashes before '!' so '\![img]' isn't misread as image.
            if is_image:
                bs = 0
                k = i - 2
                while k >= 0 and text[k] == "\\":
                    bs += 1
                    k -= 1
                is_image = (bs % 2 == 0)
            bracket_stack.append(is_image)
            i += 1
            continue
        if ch == "]":
            if not bracket_stack:
                i += 1
                continue
            is_image = bracket_stack.pop()
            if i + 1 < n and text[i + 1] == "(" and not is_image:
                p = i + 2
                while p < n and text[p] in " \t":
                    p += 1
                if p >= n:
                    break
                if text[p] == "<":
                    end = text.find(">", p + 1)
                    if end == -1:
                        break
                    raw_target = text[p + 1 : end]
                    if no_close_paren:
                        i = end + 1
                    else:
                        close_paren = text.find(")", end + 1)
                        if close_paren == -1:
                            no_close_paren = True
                            i = end + 1
                        else:
                            i = close_paren + 1
                else:
                    start = p
                    depth = 0
                    while p < n and text[p] not in " \t\n\r":
                        if text[p] == "(":
                            depth += 1
                        elif text[p] == ")":
                            if depth == 0:
                                break
                            depth -= 1
                        p += 1
                    raw_target = text[start:p]
                    i = p + 1 if p < n and text[p] == ")" else p
                candidate = raw_target[2:] if raw_target.startswith("./") else raw_target
                if candidate.startswith("references/"):
                    targets.add(candidate)
                continue
            i += 1
            continue
        i += 1
    return targets


def _normalize_ref_target(raw_target: str) -> str:
    clean = raw_target.split("#", 1)[0].split("?", 1)[0]
    return unquote(clean)


def check_references(skill_dir: Path, clean_body: str):
    """Verify references/ links exist, stay inside references/, are safe, and leave no orphans."""
    fails = []
    ref_bodies = []
    refs_dir = skill_dir / "references"
    skill_root, err = _safe_resolve(skill_dir)
    if err is not None:
        return [f"cannot resolve skill directory: {err}"], ""

    refs_root = None
    if refs_dir.exists() or refs_dir.is_symlink():
        resolved_refs, r_err = _safe_resolve(refs_dir)
        if r_err is not None:
            fails.append(f"references/ directory cannot be resolved: {r_err}")
        else:
            try:
                resolved_refs.relative_to(skill_root)
                if resolved_refs == skill_root:
                    fails.append("references/ directory cannot alias skill root")
                else:
                    refs_root = resolved_refs
            except ValueError:
                fails.append("references/ directory escapes skill directory")

    link_source = _strip_inline_code_spans(clean_body)
    linked_rels = sorted({_normalize_ref_target(t) for t in _extract_ref_links(link_source)})
    linked_resolved = set()
    reported_paths = set()

    for rel in linked_rels:
        if ".." in Path(rel).parts or Path(rel).is_absolute():
            fails.append(f"reference path traversal rejected: {rel}")
            continue
        candidate = skill_dir / rel
        if refs_root is None or not (candidate.exists() or candidate.is_symlink()):
            fails.append(f"missing reference file: {rel}")
            continue
        resolved, c_err = _safe_resolve(candidate)
        if c_err is not None:
            reported_paths.add(rel)
            fails.append(f"reference symlink error: {rel}: {c_err}")
            continue
        try:
            resolved.relative_to(refs_root)
        except ValueError:
            reported_paths.add(rel)
            fails.append(f"reference symlink escapes references/: {rel}")
            continue
        if candidate.is_symlink() and not candidate.exists():
            reported_paths.add(rel)
            fails.append(f"broken reference symlink: {rel}")
            continue
        if candidate.is_dir():
            reported_paths.add(rel)
            fails.append(f"reference link points to directory: {rel}")
            continue
        linked_resolved.add(resolved)
        ref_text, ref_err = _read_bounded_utf8(candidate)
        if ref_err is not None:
            fails.append(f"reference {rel}: {ref_err}")
            continue
        ref_clean, ref_body_err = _strip_comments_and_fences(ref_text)
        if ref_body_err is not None:
            fails.append(f"reference {rel}: {ref_body_err}")
            ref_haystack = ref_text
        else:
            ref_haystack = ref_text + "\n" + ref_clean
            ref_bodies.append(ref_clean)
        fails.extend(_scan_text_safety(f"reference {rel}", ref_haystack))

    if refs_root is not None and refs_root.is_dir():
        for entry in sorted(refs_dir.rglob("*")):
            rel_name = entry.relative_to(skill_dir).as_posix()
            if rel_name in reported_paths:
                continue
            if entry.is_dir() and not entry.is_symlink():
                continue
            resolved, e_err = _safe_resolve(entry)
            if e_err is not None:
                fails.append(f"reference symlink error: {rel_name}: {e_err}")
                continue
            try:
                resolved.relative_to(refs_root)
            except ValueError:
                fails.append(f"reference symlink escapes references/: {rel_name}")
                continue
            if entry.is_symlink() and not entry.exists():
                fails.append(f"broken reference symlink: {rel_name}")
                continue
            if resolved in linked_resolved:
                continue
            if entry.suffix.lower() == ".md":
                fails.append(f"orphan reference file not linked from SKILL.md: {rel_name}")
            if entry.is_file() and entry.suffix.lower() not in _BINARY_IMAGE_SUFFIXES:
                extra_text, extra_err = _read_bounded_utf8(entry)
                if extra_err is not None:
                    fails.append(f"reference {rel_name}: {extra_err}")
                    continue
                extra_clean, extra_body_err = _strip_comments_and_fences(extra_text)
                if extra_body_err is not None:
                    fails.append(f"reference {rel_name}: {extra_body_err}")
                    extra_haystack = extra_text
                else:
                    extra_haystack = extra_text + "\n" + extra_clean
                fails.extend(_scan_text_safety(f"reference {rel_name}", extra_haystack))
    return fails, "\n".join(ref_bodies)


def validate_file(skill_path: Path, expected_name: str = None, check_refs: bool = True):
    """Return (fails, warns, total_lines). check_refs=False skips references/ checks."""
    text, read_err = _read_bounded_utf8(skill_path)
    if read_err is not None:
        return [read_err], [], 0

    fm, body, fm_err = parse_frontmatter(text)
    fails, warns = [], []
    folder_name = expected_name if expected_name is not None else skill_path.parent.name

    if fm_err is not None:
        fails.append(f"frontmatter error: {fm_err}")
    else:
        name = fm.get("name", "")
        if name != folder_name or not NAME_RE.match(name):
            fails.append(f"name '{name}' != folder '{folder_name}' or invalid kebab-case")
        fails.extend(_check_description(fm.get("description", "")))

    # Strip at most one final line terminator so trailing blank lines still count.
    all_lines = NEWLINE_RE.split(re.sub(r"(?:\r\n|\n|\r)\Z", "", text))
    total_lines = len(all_lines)
    if total_lines > LINES_MAX:
        fails.append(f"line count {total_lines} exceeds hard limit {LINES_MAX}")

    clean_body, body_err = _strip_comments_and_fences(body)
    ref_combined = ""
    if body_err is not None:
        fails.append(body_err)
    else:
        body_content_lines = sum(1 for ln in NEWLINE_RE.split(clean_body) if ln.strip())
        if body_content_lines < LINES_MIN:
            fails.append(f"body non-empty line count {body_content_lines} below minimum {LINES_MIN}")
        for marker in SKILL_REQUIRED_MARKERS:
            if marker not in clean_body:
                fails.append(f"missing required marker: {marker!r}")
        if check_refs:
            ref_fails, ref_combined = check_references(skill_path.parent, clean_body)
            fails.extend(ref_fails)
        pack_text = clean_body + "\n" + ref_combined
        for marker in PACK_REQUIRED_MARKERS:
            if marker not in pack_text:
                fails.append(f"missing required pack marker (SKILL.md or references/): {marker!r}")

    haystack_parts = [text, "\n".join((fm or {}).values())]
    if clean_body is not None:
        haystack_parts.append(clean_body)
    fails.extend(_scan_text_safety(skill_path.name, "\n".join(haystack_parts)))
    return fails, warns, total_lines


def check_manifests(root: Path):
    """Ensure all plugin/marketplace manifests are valid JSON objects agreeing on name/version."""
    fails, names, versions = [], set(), set()
    for rel in MANIFEST_FILES:
        p = root / rel
        if not p.exists():
            fails.append(f"missing manifest: {rel}")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            fails.append(f"invalid manifest {rel}: {exc}")
            continue
        if not isinstance(data, dict):
            fails.append(f"invalid manifest {rel}: root must be a JSON object")
            continue
        name, ver = data.get("name"), data.get("version")
        if not isinstance(name, str) or not name.strip():
            fails.append(f"invalid manifest {rel}: missing non-empty string 'name'")
        else:
            names.add(name)
        if not isinstance(ver, str) or not ver.strip():
            fails.append(f"invalid manifest {rel}: missing non-empty string 'version'")
        else:
            versions.add(ver)
    for rel in MARKETPLACE_FILES:
        p = root / rel
        if not p.exists():
            fails.append(f"missing marketplace manifest: {rel}")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            fails.append(f"invalid marketplace manifest {rel}: {exc}")
            continue
        if not isinstance(data, dict):
            fails.append(f"invalid marketplace manifest {rel}: root must be a JSON object")
            continue
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            fails.append(f"invalid marketplace manifest {rel}: missing non-empty string 'name'")
        else:
            names.add(name)
        plugins = data.get("plugins")
        if not isinstance(plugins, list) or not plugins:
            fails.append(f"invalid marketplace manifest {rel}: 'plugins' must be a non-empty list")
            continue
        for entry in plugins:
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not entry["name"].strip():
                fails.append(f"invalid marketplace manifest {rel}: plugin entry missing non-empty 'name'")
            else:
                names.add(entry["name"])
    if len(names) > 1:
        fails.append(f"manifest plugin names differ: {sorted(names)}")
    if len(versions) > 1:
        fails.append(f"manifest versions differ: {sorted(versions)}")
    return fails


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print("Usage: validate_real.py [path/to/real/SKILL.md]  # validates real skill or a copy")
        return 0
    if len(args) > 1:
        print("Usage: validate_real.py [path/to/real/SKILL.md]", file=sys.stderr)
        return 2
    if args:
        skill_path = Path(os.path.abspath(args[0]))
        fails, warns, total_lines = validate_file(skill_path, expected_name=skill_path.parent.name)
    else:
        skill_path = DEFAULT_SKILL
        fails, warns, total_lines = validate_file(skill_path, expected_name=skill_path.parent.name)
        fails.extend(check_manifests(ROOT))

    for w in warns:
        print(f"WARN  {w}")
    for f in fails:
        print(f"FAIL  {f}")
    if fails:
        return 1
    print(f"PASS  {skill_path.parent.name} ({total_lines} lines, 0 fail, {len(warns)} warn)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
