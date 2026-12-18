#!/usr/bin/env python3
"""Offline sanity validator for the `real` skill and plugin manifests. Stdlib only.

Guards against common authoring mistakes (frontmatter typos, size bloat,
missing required sections, banned boilerplate phrases, manifest drift).
It is NOT a security sandbox against intentionally adversarial inputs.

Usage: python3 scripts/validate_real.py [path/to/SKILL.md]
"""

import json
import os
import re
import stat
import sys
from pathlib import Path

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
# CommonMark allows at most 3 leading spaces on fenced code blocks.
FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# Skill size budget borrowed from xqcstack's 20-100 line rule to avoid context bloat.
LINES_MIN, LINES_MAX = 20, 100
# Matches common Agent Skills spec limit for frontmatter descriptions.
MAX_DESC = 1024
# Hard cap prevents blocking/OOM if pointed at oversized files.
MAX_FILE_BYTES = 1_048_576
BANNED_PATTERNS = [
    # Negative lookahead avoids flagging hyphenated terms like "model: helium-based".
    (re.compile(r"model\s*:\s*\\?[\"'“”‘’`]?\s*helium(?![a-z0-9_-])", re.I), 'Model: "helium"'),
    (re.compile(r"prompt\s+like\s+xqc", re.I), "prompt like xqc"),
    (re.compile(r"super\s+mega\s+ultra", re.I), "super mega ultra"),
    (re.compile(r"absolute\s+cinema", re.I), "absolute cinema"),
    (re.compile(r"(?<![偏爱喜])好[ \t\u200b]*棒"), "好棒"),
    (re.compile(r"很\s*有\s*前\s*瞻\s*性"), "很有前瞻性"),
]
REQUIRED_MARKERS = [
    "real ship",
    "real audit",
    "where is the shit",
    "继承主模型",
    "UNKNOWN",
    "GO / CONDITIONAL / NO-GO",
    "deny_unknown_fields",
    "RPO/RTO",
    "cargo audit",
    "if-else",
    "git blame",
    "否决后必复审",
    "DONE / ISSUES / BLOCKED",
]
DOUBLE_QUOTE_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}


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


def _strip_comments_inline_linear(line: str, in_comment: bool):
    """Single-pass O(N) scan stripping HTML comments while skipping inline code spans."""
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
                out.append(line[i:close_end])
                i = close_end
                continue
            out.append(line[i:j])
            i = j
            continue
        if line.startswith("<!--", i):
            # CommonMark accepts empty comments <!--> and <!--->.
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


def _check_description(desc: str):
    if not desc or len(desc) > MAX_DESC:
        return [f"description missing or > {MAX_DESC} chars ({len(desc)})"]
    fails = []
    desc_lower = desc.lower()
    if not re.search(r"\bdo not use\b(?:[ \t]+\S|[ \t]*[（(][^）)]+[）)])", desc_lower):
        fails.append("description must include non-empty 'Do not use' negative boundary")
    # Strip each 'do not use' clause up to sentence end or a comma introducing 'use when'.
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


def validate_file(skill_path: Path, expected_name: str = None):
    """Return (fails, warns, total_lines)."""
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
    if body_err is not None:
        fails.append(body_err)
    else:
        body_content_lines = sum(1 for ln in NEWLINE_RE.split(clean_body) if ln.strip())
        if body_content_lines < LINES_MIN:
            fails.append(f"body non-empty line count {body_content_lines} below minimum {LINES_MIN}")
        for marker in REQUIRED_MARKERS:
            if marker not in clean_body:
                fails.append(f"missing required marker: {marker!r}")

    # Scan raw text, unescaped frontmatter values, and comment-stripped body together.
    haystack_parts = [text, "\n".join((fm or {}).values())]
    if clean_body is not None:
        haystack_parts.append(clean_body)
    banned_haystack = "\n".join(haystack_parts)
    for pat, label in BANNED_PATTERNS:
        if pat.search(banned_haystack):
            fails.append(f"banned phrase found: {label!r}")

    return fails, warns, total_lines


def check_manifests(root: Path):
    """Ensure all plugin/marketplace manifests parse cleanly and agree on name/version."""
    fails, names, versions = [], set(), set()
    for rel in MANIFEST_FILES:
        p = root / rel
        if not p.exists():
            fails.append(f"missing manifest: {rel}")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            fails.append(f"invalid manifest {rel}: {exc}")
            continue
        names.add(data.get("name"))
        versions.add(data.get("version"))
    for rel in MARKETPLACE_FILES:
        p = root / rel
        if not p.exists():
            fails.append(f"missing marketplace manifest: {rel}")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            fails.append(f"invalid marketplace manifest {rel}: {exc}")
            continue
        names.add(data.get("name"))
        for entry in data.get("plugins", []):
            names.add(entry.get("name"))
    if len(names) > 1:
        fails.append(f"manifest plugin names differ: {sorted(map(str, names))}")
    if len(versions) > 1:
        fails.append(f"manifest versions differ: {sorted(map(str, versions))}")
    return fails


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print("Usage: validate_real.py [path/to/SKILL.md]")
        return 0
    if len(args) > 1:
        print("Usage: validate_real.py [path/to/SKILL.md]", file=sys.stderr)
        return 2
    if args:
        # Preserve symlink path segments so folder-name check validates the entry path.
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
