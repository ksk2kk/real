#!/usr/bin/env python3
"""Deterministic `real blame` / `where is the shit` git history tracer. Stdlib only.

Usage: python3 skills/real/scripts/blame_report.py <file> [start_line] [end_line] [-S=<term>] [--shit-entry]
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

PORCELAIN_SHA_RE = re.compile(r"^([0-9a-f]{40}) \d+ \d+")
ZERO_SHA = "0" * 40


def _git(cwd: Path, *args: str):
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, str(exc)
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
    return proc.stdout.rstrip("\r\n"), None


def _escape_md_cell(text: str) -> str:
    return text.replace("`", "'").replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def _resolve_range_commit(cwd: Path, rel_name: str, start: int, actual_end: int) -> str:
    porc_out, porc_err = _git(cwd, "blame", "--porcelain", "-L", f"{start},{actual_end}", "--", rel_name)
    if porc_err or not porc_out:
        return "UNKNOWN"
    shas = []
    seen = set()
    for ln in porc_out.splitlines():
        m = PORCELAIN_SHA_RE.match(ln)
        if m:
            sha = m.group(1)
            if sha != ZERO_SHA and sha not in seen:
                seen.add(sha)
                shas.append(sha)
    if not shas:
        return "UNKNOWN"
    log_out, log_err = _git(cwd, "log", "--no-walk", "--date=short", "--format=%h %ad %s", *shas)
    if log_err or not log_out:
        return "UNKNOWN"
    lines = [ln for ln in log_out.splitlines() if ln.strip()]
    return _escape_md_cell(lines[-1]) if lines else "UNKNOWN"


def build_report(file_path: Path, start: int = 1, end: int = None, search_term: str = None, shit_entry: bool = False) -> str:
    actual_end = (start + 39) if end is None else end
    abs_path = Path(os.path.abspath(str(file_path)))
    loc_cell = _escape_md_cell(f"{file_path}:L{start}-L{actual_end}")
    if not (abs_path.is_file() or abs_path.is_symlink()):
        if shit_entry:
            return f"| `{loc_cell}` | <待填:负责功能> | <待填:为什么难改与波及调用链> | `UNKNOWN` |\n"
        return (
            f"## Blame Report: `{file_path}`\n"
            "- **Introduced Commit / Date**: `UNKNOWN` (file does not exist)\n"
            "- **Recent History**: `UNKNOWN`\n"
        )

    cwd = abs_path.parent
    rel_name = abs_path.name
    if shit_entry:
        commit_cell = _resolve_range_commit(cwd, rel_name, start, actual_end)
        return f"| `{loc_cell}` | <待填:负责功能> | <待填:为什么难改与波及调用链> | `{commit_cell}` |\n"

    blame_out, blame_err = _git(cwd, "blame", "--date=short", "-L", f"{start},{actual_end}", "--", rel_name)
    log_out, log_err = _git(cwd, "log", "-n", "5", "--date=short", "--format=%h %ad %s", "--", rel_name)

    pickaxe_block = ""
    if search_term:
        px_out, px_err = _git(cwd, "log", f"-S{search_term}", "-n", "5", "--date=short", "--format=%h %ad %s")
        px_text = px_out if px_out else f"UNKNOWN ({px_err or 'no matching commits'})"
        pickaxe_block = f"\n### Pickaxe (`git log -S {search_term!r}`)\n```text\n{px_text}\n```\n"

    blame_text = blame_out if blame_out else f"UNKNOWN ({blame_err or 'untracked or no blame data'})"
    log_text = log_out if log_out else f"UNKNOWN ({log_err or 'untracked or no commit history'})"

    return (
        f"## Blame Report: `{file_path}` (L{start}..L{actual_end})\n\n"
        f"### 1. Recent File Commits\n```text\n{log_text}\n```\n\n"
        f"### 2. Line Blame\n```text\n{blame_text}\n```\n"
        f"{pickaxe_block}\n"
        "### 3. Impact & `SHIT.md` Checklist (Fill from code reading, never guess)\n"
        "- **Function owned**: (what business capability lives here)\n"
        "- **Why hard to change & blast radius**: (coupling / hidden state / callers & invariants broken)\n"
        "- **Safest entry point**: (characterization test before edit)\n"
    )


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Trace commit origin for painful code.")
    parser.add_argument("file", help="Target file path")
    parser.add_argument("start", nargs="?", type=int, default=1, help="Start line (default: 1)")
    parser.add_argument("end", nargs="?", type=int, default=None, help="End line (default: start + 39)")
    parser.add_argument("-S", "--search", help="Optional git log -S pickaxe search string (use -S=--flag for leading dash)")
    parser.add_argument("--shit-entry", action="store_true", help="Emit a ready-to-fill SHIT.md markdown table row")
    ns = parser.parse_args(argv)
    actual_end = (ns.start + 39) if ns.end is None else ns.end
    if ns.start < 1 or actual_end < ns.start:
        print("ERROR: invalid line range", file=sys.stderr)
        return 2
    sys.stdout.write(build_report(Path(ns.file), ns.start, actual_end, ns.search, ns.shit_entry))
    return 0


if __name__ == "__main__":
    sys.exit(main())
