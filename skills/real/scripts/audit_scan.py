#!/usr/bin/env python3
"""Read-only `real audit` deterministic scanner. Stdlib only.

Checks optional external scanners (reporting SKIPPED when absent, never faking output)
and scans source/config files for suspected hardcoded secrets, deep branching, and TODOs.

External scanner notes:
- `osv-scanner` uses v2 CLI (`scan .`); monorepos with nested lockfiles may need `-r`.
- `semgrep` (`--config p/default`) fetches rules over HTTPS even with `--metrics=off`
  and shares the 60s per-scanner timeout; offline runners should install local rules.

Usage: python3 skills/real/scripts/audit_scan.py [target_dir] [--run-external] [--fail-on-findings]
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKIP_DIRS = {".git", "target", "node_modules", ".venv", "venv", "dist", "build", "__pycache__"}
CODE_EXTS = {".rs", ".go", ".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".rb"}
CONFIG_EXTS = {".json", ".yaml", ".yml", ".toml", ".env", ".ini", ".sh"}
SCAN_EXTS = CODE_EXTS | CONFIG_EXTS
MAX_SCAN_BYTES = 1_048_576

SECRET_RE = re.compile(
    r"(?:(?:^|[^A-Za-z0-9])(?:[A-Za-z0-9_]*_)?(?:api[_-]?key|secret|password|passwd|access[_-]?token)"
    r"\s*[:=]\s*[\"'](?!(?:CHANGE_ME|YOUR_|REPLACE_|example|dummy|test|<)[A-Za-z0-9_<>\-]*[\"'])"
    r"[A-Za-z0-9_\-/.+=]{12,}[\"']"
    r"|\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]{20,}\b"
    r"|\bsk_(?:live|test)_[A-Za-z0-9]{16,}\b"
    r"|\bsk-[A-Za-z0-9_\-]{20,}\b"
    r"|\bAKIA[0-9A-Z]{16}\b)",
    re.I,
)
BRANCH_START_RE = re.compile(r"^([ \t]*)(if)\b")
BRANCH_CONT_RE = re.compile(r"^([ \t]*)(?:else\s+if|elif|}\s*else\s+if)\b")
TODO_RE = re.compile(r"(?://|#|/\*|--)[ \t]*(?:TODO|FIXME|HACK|XXX)\b")

EXTERNAL_SCANNERS = [
    ("gitleaks", ["gitleaks", "detect", "--no-banner", "--redact"]),
    ("osv-scanner", ["osv-scanner", "scan", "."]),
    ("semgrep", ["semgrep", "scan", "--config", "p/default", "--error", "--quiet", "--metrics=off"]),
]


def redact_text(text: str) -> str:
    return SECRET_RE.sub("[REDACTED_SECRET]", text).replace("|", "\\|")


def redact_and_truncate(text: str, limit: int = 240) -> str:
    redacted = redact_text((text or "").strip())
    if len(redacted) <= limit:
        return redacted
    cut = redacted[:limit]
    marker = "[REDACTED_SECRET]"
    idx = cut.rfind("[")
    if idx != -1 and idx > cut.rfind("]") and redacted.startswith(marker, idx):
        cut = cut[:idx] + marker
    return cut


def check_external(cwd: Path, run_external: bool):
    rows = []
    any_failed = False
    for name, cmd in EXTERNAL_SCANNERS:
        if shutil.which(cmd[0]) is None:
            rows.append((name, "SKIPPED (not installed)", "-"))
            continue
        if not run_external:
            rows.append((name, "AVAILABLE (pass --run-external to execute)", "-"))
            continue
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(cwd),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            if proc.returncode == 0:
                rows.append((name, "PASS", "-"))
            elif name == "osv-scanner" and proc.returncode == 128:
                rows.append((name, "SKIPPED (no lockfiles found)", "-"))
            else:
                any_failed = True
                raw = (proc.stdout or "") + " " + (proc.stderr or "")
                rows.append((name, f"ISSUES (exit {proc.returncode})", redact_and_truncate(raw) or "-"))
        except (OSError, subprocess.TimeoutExpired) as exc:
            any_failed = True
            rows.append((name, f"ERROR ({exc})", "-"))
    return rows, any_failed


def _count_stacked_branches(lines: list) -> list:
    """Detect >=4 chained if/elif/else-if arms at the same indentation level."""
    flagged = []
    chains = {}
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "#", "/*", "*")):
            continue
        m_cont = BRANCH_CONT_RE.match(line)
        if m_cont:
            indent = len(m_cont.group(1).expandtabs(4))
            chains[indent] = chains.get(indent, 1) + 1
            if chains[indent] == 4:
                flagged.append(idx)
            for deeper in [k for k in chains if k > indent]:
                del chains[deeper]
            continue
        m_start = BRANCH_START_RE.match(line)
        if m_start:
            indent = len(m_start.group(1).expandtabs(4))
            chains[indent] = 1
            for deeper in [k for k in chains if k > indent]:
                del chains[deeper]
            continue
        indent = len(line[: len(line) - len(line.lstrip())].expandtabs(4))
        if not stripped.startswith("}"):
            for col in [k for k in chains if k >= indent]:
                del chains[col]
    return flagged


def scan_sources(root: Path) -> dict:
    secrets, deep_branches, todos = [], [], []
    for dirpath, dirnames, filenames in os.walk(str(root), followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        base = Path(dirpath)
        for fname in sorted(filenames):
            path = base / fname
            if path.is_symlink():
                continue
            ext = path.suffix.lower()
            is_env_file = fname == ".env" or fname.startswith(".env.")
            if ext not in SCAN_EXTS and not is_env_file:
                continue
            try:
                if path.stat().st_size > MAX_SCAN_BYTES:
                    continue
                lines = path.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                continue
            rel = path.relative_to(root).as_posix()
            for idx, line in enumerate(lines, start=1):
                if SECRET_RE.search(line):
                    secrets.append(f"{rel}:{idx}")
                if TODO_RE.search(line):
                    todos.append(f"{rel}:{idx}")
            if ext in CODE_EXTS:
                for idx in _count_stacked_branches(lines):
                    deep_branches.append(f"{rel}:{idx}")
    return {"secrets": secrets, "deep_branches": deep_branches, "todos": todos}


def format_report(root: Path, ext_rows: list, findings: dict) -> str:
    out = [
        f"## Real Audit Deterministic Report (`{root.name}`)",
        "",
        "### External Scanners",
        "| Scanner | Status | Notes |",
        "|---|---|---|",
    ]
    for name, status, note in ext_rows:
        out.append(f"| `{name}` | {status} | {note.replace(chr(10), ' ')} |")
    out.extend(
        [
            "",
            "### Built-in Heuristic Signals (Locations only, secret values redacted)",
            f"- **Suspected hardcoded secrets** ({len(findings['secrets'])}): "
            + (", ".join(findings["secrets"][:15]) or "none"),
            f"- **Stacked branch clusters** ({len(findings['deep_branches'])}): "
            + (", ".join(findings["deep_branches"][:15]) or "none"),
            f"- **TODO/FIXME/HACK markers** ({len(findings['todos'])}): "
            + (", ".join(findings["todos"][:15]) or "none"),
        ]
    )
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Run deterministic read-only audit checks.")
    ap.add_argument("target", nargs="?", default=".", help="Directory to scan")
    ap.add_argument("--run-external", action="store_true", help="Execute installed external scanners")
    ap.add_argument(
        "--fail-on-findings",
        action="store_true",
        help="Exit 1 when suspected hardcoded secrets or external scanner failures are found",
    )
    ns = ap.parse_args(argv)
    root = Path(ns.target).resolve()
    if not root.is_dir():
        print(f"ERROR: directory not found: {root}", file=sys.stderr)
        return 1
    ext_rows, ext_failed = check_external(root, ns.run_external)
    findings = scan_sources(root)
    sys.stdout.write(format_report(root, ext_rows, findings))
    if ns.fail_on_findings and (findings["secrets"] or ext_failed):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
