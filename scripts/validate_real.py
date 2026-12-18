#!/usr/bin/env python3
"""Slim structural validator for the `real` plugin bundle. Stdlib only.

Checks frontmatter, character budget, structural headings, local markdown links
(references/ and scripts/), read-only subagent definitions, hook manifests,
eval catalog structure, CHANGELOG entry, and single-source VERSION consistency.

Usage: python3 scripts/validate_real.py [path/to/SKILL.md]
"""

import json
import os
import re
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
AGENT_FILES = ["agents/real-red.md", "agents/real-blue.md"]
HOOK_FILES = ["hooks.json", "hooks/hooks.json"]

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
KEY_LINE_RE = re.compile(r"^([A-Za-z0-9_-]+):(?:[ \t]+(.*)|[ \t]*)$")
FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)#?\s]+)(?:[#?][^)\s]*)?\)")
VERSION_TAG_RE = re.compile(r"\bv?\d+\.\d+\.\d+\b")
REMOTE_PIPE_RE = re.compile(r"\b(?:curl|wget)\b[^\n|;]*\|\s*(?:sudo\s+)?(?:sh|bash|zsh)\b", re.I)

SKILL_CHAR_MIN, SKILL_CHAR_MAX = 500, 5000
REF_CHAR_MAX = 8000
MAX_DESC_CHARS = 1024
REQUIRED_HEADINGS = ("## 档位", "## 优先级", "## 沟通")
ALLOWED_READONLY_TOOLS = {"Read", "Grep", "Glob"}
EXTERNAL_SCHEMES = ("http://", "https://", "mailto:")


def safe_resolve_strict(path: Path):
    """Resolve symlinks with strict=True so Python 3.13+ still catches symlink loops."""
    try:
        return path.resolve(strict=True), None
    except FileNotFoundError:
        return None, f"target does not exist: {path}"
    except (OSError, RuntimeError, ValueError) as exc:
        return None, str(exc)


def _parse_scalar_value(raw_val: str, line_no: int):
    if not raw_val:
        return "", None
    if raw_val[0] in (">", "|"):
        return None, f"line {line_no}: block scalar '{raw_val}' not supported in single-line subset"
    if raw_val[0] in ("'", '"'):
        q = raw_val[0]
        out = []
        i = 1
        closed = False
        while i < len(raw_val):
            ch = raw_val[i]
            if q == '"' and ch == "\\" and i + 1 < len(raw_val):
                nxt = raw_val[i + 1]
                out.append('"' if nxt == '"' else "\\" if nxt == "\\" else ("\\" + nxt))
                i += 2
                continue
            if q == "'" and ch == "'" and i + 1 < len(raw_val) and raw_val[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            if ch == q:
                closed = True
                rest = raw_val[i + 1 :].strip()
                if rest and not rest.startswith("#"):
                    return None, f"line {line_no}: unexpected trailing text after closing quote"
                break
            out.append(ch)
            i += 1
        if not closed:
            return None, f"line {line_no}: unclosed quoted string"
        return "".join(out), None
    if raw_val.startswith("#"):
        return "", None
    if "#" in raw_val:
        raw_val = re.split(r"[ \t]+#", raw_val, maxsplit=1)[0].rstrip()
    return raw_val, None


def parse_frontmatter(text: str):
    """Parse single-line YAML frontmatter; return (dict, body, error_or_None)."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text, "missing opening --- frontmatter fence"
    end_idx = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end_idx is None:
        return None, text, "unclosed --- frontmatter fence"

    fm = {}
    for line_no, raw in enumerate(lines[1:end_idx], start=2):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = KEY_LINE_RE.match(raw)
        if not m:
            return None, text, f"line {line_no}: expected 'key: value'"
        key, raw_val = m.group(1), (m.group(2) or "").strip()
        if key in fm:
            return None, text, f"line {line_no}: duplicate key '{key}'"
        val, v_err = _parse_scalar_value(raw_val, line_no)
        if v_err:
            return None, text, v_err
        fm[key] = val
    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return fm, body, None


def strip_fenced_code(text: str):
    """Strip fenced code blocks while checking balance; return (prose_only, error_or_None)."""
    open_char = None
    open_len = 0
    out = []
    for ln in text.splitlines():
        m = FENCE_OPEN_RE.match(ln)
        if m:
            seq, rest = m.group(1), m.group(2)
            ch = seq[0]
            if open_char is None:
                if ch == "`" and "`" in rest:
                    out.append(ln)
                    continue
                open_char = ch
                open_len = len(seq)
                out.append("")
                continue
            if ch == open_char and len(seq) >= open_len and not rest.strip():
                open_char = None
                open_len = 0
                out.append("")
                continue
        out.append("" if open_char else ln)
    return "\n".join(out), ("unclosed fenced code block" if open_char else None)


def validate_skill_file(skill_path: Path, expected_name: str = None, check_links: bool = True) -> list:
    fails = []
    if not skill_path.is_file():
        return [f"cannot read skill file: {skill_path}"]
    try:
        text = skill_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"cannot decode UTF-8 in {skill_path}: {exc}"]
    if "\x00" in text:
        return [f"{skill_path.name}: contains NUL byte"]

    char_count = len(text)
    if not (SKILL_CHAR_MIN <= char_count <= SKILL_CHAR_MAX):
        fails.append(f"character count {char_count} outside budget {SKILL_CHAR_MIN}..{SKILL_CHAR_MAX}")

    fm, body, fm_err = parse_frontmatter(text)
    folder_name = expected_name or skill_path.parent.name
    if fm_err:
        fails.append(f"frontmatter error: {fm_err}")
    else:
        name, desc = fm.get("name", ""), fm.get("description", "")
        if name != folder_name or not NAME_RE.match(name):
            fails.append(f"name '{name}' != folder '{folder_name}' or invalid kebab-case")
        if not desc or len(desc) > MAX_DESC_CHARS:
            fails.append(f"description missing or > {MAX_DESC_CHARS} chars ({len(desc)})")
        else:
            low = desc.lower()
            neg_matches = list(re.finditer(r"\bdo not use\b\s*([^.;。；]*)", low))
            if not neg_matches or not any(m.group(1).strip(" ,:-") for m in neg_matches):
                fails.append("description missing non-empty 'Do not use ...' negative boundary")
            pos = re.sub(r"\bdo not use\b[^.;。；]*", "", low)
            if not re.search(r"\buse when\b", pos):
                fails.append("description missing 'Use when' trigger clause")

    prose_body, fence_err = strip_fenced_code(body)
    if fence_err:
        fails.append(fence_err)
    prose_lines = prose_body.splitlines()
    for heading in REQUIRED_HEADINGS:
        if not any(ln.startswith(heading) for ln in prose_lines):
            fails.append(f"missing structural heading prefix: {heading!r}")
    if REMOTE_PIPE_RE.search(text):
        fails.append("forbidden remote pipe-to-shell pattern in SKILL.md")

    if check_links:
        fails.extend(_check_local_links(skill_path.parent, prose_body))
    return fails


def _extract_local_targets(prose_text: str) -> list:
    targets = []
    for raw in MD_LINK_RE.findall(prose_text):
        if raw.startswith(EXTERNAL_SCHEMES):
            continue
        targets.append(raw)
    return targets


def _check_local_links(skill_dir: Path, prose_body: str) -> list:
    fails = []
    skill_root, err = safe_resolve_strict(skill_dir)
    if err:
        return [f"cannot resolve skill directory: {err}"]
    skill_md_resolved = skill_root / "SKILL.md"

    for subdir_name in ("references", "scripts"):
        sub_dir = skill_dir / subdir_name
        if sub_dir.exists() or sub_dir.is_symlink():
            sub_root, r_err = safe_resolve_strict(sub_dir)
            if r_err:
                return [f"{subdir_name}/ cannot be resolved: {r_err}"]
            try:
                sub_root.relative_to(skill_root)
                if sub_root == skill_root:
                    return [f"{subdir_name}/ cannot alias skill root"]
            except ValueError:
                return [f"{subdir_name}/ escapes skill directory"]

    visited_md = set()
    queue = []
    seen_resolved = set()

    for raw in sorted(set(_extract_local_targets(prose_body))):
        norm = raw[2:] if raw.startswith("./") else raw
        if os.path.isabs(norm) or ".." in Path(norm).parts:
            fails.append(f"path traversal or absolute link rejected in SKILL.md: {raw}")
            continue
        if not norm.startswith(("references/", "scripts/")):
            fails.append(f"SKILL.md local link must target references/ or scripts/: {raw}")
            continue
        queue.append(("SKILL.md", skill_root, raw))

    while queue:
        src_label, base_dir, raw_target = queue.pop(0)
        candidate = base_dir / raw_target
        resolved, t_err = safe_resolve_strict(candidate)
        if t_err:
            fails.append(f"{src_label} -> broken local link {raw_target}: {t_err}")
            continue
        try:
            rel_to_skill = resolved.relative_to(skill_root).as_posix()
        except ValueError:
            fails.append(f"{src_label} -> link escapes skill directory: {raw_target}")
            continue
        if resolved.is_dir():
            fails.append(f"{src_label} -> link points to directory instead of file: {raw_target}")
            continue
        if resolved == skill_md_resolved:
            continue
        if resolved in seen_resolved:
            continue
        seen_resolved.add(resolved)

        try:
            content = resolved.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            fails.append(f"{rel_to_skill}: cannot decode UTF-8: {exc}")
            continue
        if REMOTE_PIPE_RE.search(content):
            fails.append(f"{rel_to_skill}: forbidden remote pipe-to-shell pattern")
        if resolved.suffix.lower() == ".md":
            visited_md.add(resolved)
            if len(content) > REF_CHAR_MAX:
                fails.append(f"{rel_to_skill}: {len(content)} chars exceeds limit {REF_CHAR_MAX}")
            ref_prose, f_err = strip_fenced_code(content)
            if f_err:
                fails.append(f"{rel_to_skill}: {f_err}")
            for sub in sorted(set(_extract_local_targets(ref_prose))):
                if os.path.isabs(sub):
                    fails.append(f"{rel_to_skill} -> absolute link rejected: {sub}")
                    continue
                queue.append((rel_to_skill, resolved.parent, sub))

    refs_dir = skill_dir / "references"
    if refs_dir.is_dir() and not refs_dir.is_symlink():
        for md in sorted(refs_dir.rglob("*.md")):
            res, m_err = safe_resolve_strict(md)
            if m_err:
                fails.append(f"broken reference symlink {md.relative_to(skill_dir)}: {m_err}")
            elif res not in visited_md:
                fails.append(f"orphan reference file: {md.relative_to(skill_dir).as_posix()}")
    return fails


def check_repo_bundle(root: Path) -> list:
    """Validate single-source VERSION, CHANGELOG, manifests, agents, hooks, and eval catalog."""
    fails = []
    root_resolved, r_err = safe_resolve_strict(root)
    if r_err:
        return [f"cannot resolve repository root: {r_err}"]

    version_file = root / "VERSION"
    if not version_file.is_file():
        return ["missing VERSION file at repository root"]
    expected_version = version_file.read_text(encoding="utf-8").strip()
    if not SEMVER_RE.match(expected_version):
        fails.append(f"VERSION {expected_version!r} is not valid SemVer (major.minor.patch)")

    changelog = root / "CHANGELOG.md"
    if not changelog.is_file():
        fails.append("missing CHANGELOG.md at repository root")
    else:
        cl_text = changelog.read_text(encoding="utf-8")
        if not re.search(rf"^## \[{re.escape(expected_version)}\]", cl_text, re.M):
            fails.append(f"CHANGELOG.md missing heading '## [{expected_version}]'")

    for rel in MANIFEST_FILES:
        p = root / rel
        if not p.is_file():
            fails.append(f"missing manifest: {rel}")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            fails.append(f"invalid manifest {rel}: {exc}")
            continue
        if not isinstance(data, dict):
            fails.append(f"{rel}: root must be JSON object")
            continue
        if data.get("name") != "real":
            fails.append(f"{rel}: name {data.get('name')!r} != 'real'")
        if data.get("version") != expected_version:
            fails.append(f"{rel}: version {data.get('version')!r} != VERSION {expected_version!r}")
        if VERSION_TAG_RE.search(data.get("description", "")):
            fails.append(f"{rel}: avoid hardcoding version numbers inside description")
        skills_rel = data.get("skills")
        if skills_rel is not None:
            s_res, s_err = safe_resolve_strict(root / str(skills_rel))
            if s_err or not s_res.is_dir():
                fails.append(f"{rel}: skills path {skills_rel!r} does not exist")
            else:
                try:
                    s_res.relative_to(root_resolved)
                except ValueError:
                    fails.append(f"{rel}: skills path {skills_rel!r} escapes repository root")

    for rel in MARKETPLACE_FILES:
        p = root / rel
        if not p.is_file():
            fails.append(f"missing marketplace manifest: {rel}")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            fails.append(f"invalid marketplace manifest {rel}: {exc}")
            continue
        plugins = data.get("plugins") if isinstance(data, dict) else None
        if not isinstance(plugins, list) or not plugins:
            fails.append(f"{rel}: 'plugins' must be a non-empty list")
            continue
        for entry in plugins:
            if not isinstance(entry, dict) or entry.get("name") != "real":
                fails.append(f"{rel}: plugin entry name must be 'real'")
                continue
            src = entry.get("source", "")
            src_res, src_err = safe_resolve_strict(root / str(src)) if src else (None, "empty")
            if src_err or not src_res.is_dir():
                fails.append(f"{rel}: source path {src!r} does not exist")
            else:
                try:
                    src_res.relative_to(root_resolved)
                except ValueError:
                    fails.append(f"{rel}: source path {src!r} escapes repository root")
            if VERSION_TAG_RE.search(entry.get("description", "")):
                fails.append(f"{rel}: avoid hardcoding version numbers inside description")

    for rel in AGENT_FILES:
        p = root / rel
        if not p.is_file():
            fails.append(f"missing read-only agent definition: {rel}")
            continue
        raw_agent = p.read_text(encoding="utf-8")
        if REMOTE_PIPE_RE.search(raw_agent):
            fails.append(f"{rel}: forbidden remote pipe-to-shell pattern")
        fm, agent_body, err = parse_frontmatter(raw_agent)
        if err:
            fails.append(f"{rel}: frontmatter error: {err}")
            continue
        _, f_err = strip_fenced_code(agent_body)
        if f_err:
            fails.append(f"{rel}: {f_err}")
        if fm.get("name") != p.stem:
            fails.append(f"{rel}: agent name {fm.get('name')!r} != file stem {p.stem!r}")
        if not fm.get("description"):
            fails.append(f"{rel}: missing agent description")
        tools = {t.strip() for t in fm.get("tools", "").split(",") if t.strip()}
        if not tools or not tools.issubset(ALLOWED_READONLY_TOOLS):
            fails.append(f"{rel}: tools {sorted(tools)} must be subset of {sorted(ALLOWED_READONLY_TOOLS)}")

    if not (root / "hooks" / "pre_tool_guard.py").is_file():
        fails.append("missing hooks/pre_tool_guard.py")
    for rel in HOOK_FILES:
        p = root / rel
        if not p.is_file():
            fails.append(f"missing hook config: {rel}")
            continue
        try:
            raw_hook = p.read_text(encoding="utf-8")
            hook_data = json.loads(raw_hook)
            if not isinstance(hook_data, dict) or "pre_tool_guard.py" not in raw_hook:
                fails.append(f"{rel}: must be a JSON object invoking pre_tool_guard.py")
                continue
            if rel == "hooks/hooks.json":
                pre_hooks = hook_data.get("hooks", {}).get("PreToolUse") if isinstance(hook_data.get("hooks"), dict) else None
                valid_pre = isinstance(pre_hooks, list) and bool(pre_hooks)
            else:
                valid_pre = any(
                    isinstance(spec, dict) and isinstance(spec.get("PreToolUse"), list) and bool(spec.get("PreToolUse"))
                    for spec in hook_data.values()
                )
            if not valid_pre:
                fails.append(f"{rel}: must define non-empty PreToolUse handlers")
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            fails.append(f"invalid JSON in {rel}: {exc}")

    cases_path = root / "evals" / "cases.json"
    if not cases_path.is_file():
        fails.append("missing evals/cases.json")
    else:
        try:
            cases = json.loads(cases_path.read_text(encoding="utf-8")).get("cases", [])
            ids = [c.get("id") for c in cases if isinstance(c, dict) and c.get("id")]
            cats = {c.get("category") for c in cases if isinstance(c, dict)}
            if len(cases) < 20 or len(ids) != len(cases) or len(ids) != len(set(ids)):
                fails.append("evals/cases.json must contain >= 20 cases with unique non-empty ids")
            for req_cat in ("trigger_positive", "trigger_negative", "behavior", "deterministic"):
                if req_cat not in cats:
                    fails.append(f"evals/cases.json missing category {req_cat!r}")
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            fails.append(f"invalid evals/cases.json: {exc}")
    return fails


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print("Usage: validate_real.py [path/to/SKILL.md]")
        return 0
    if len(args) > 1:
        print("Usage: validate_real.py [path/to/SKILL.md]", file=sys.stderr)
        return 2

    skill_path = Path(os.path.abspath(args[0])) if args else DEFAULT_SKILL
    fails = validate_skill_file(skill_path, expected_name=skill_path.parent.name)
    default_res, _ = safe_resolve_strict(DEFAULT_SKILL)
    target_res, _ = safe_resolve_strict(skill_path)
    if not args or (default_res is not None and target_res == default_res):
        fails.extend(check_repo_bundle(ROOT))

    for f in fails:
        print(f"FAIL  {f}")
    if fails:
        return 1
    chars = len(skill_path.read_text(encoding="utf-8-sig"))
    print(f"PASS  {skill_path.parent.name} ({chars} chars, 0 fail)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
