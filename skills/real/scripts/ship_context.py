#!/usr/bin/env python3
"""Collect deterministic git context for a `real ship` gate report. Stdlib only.

Usage: python3 skills/real/scripts/ship_context.py [repo_dir]
"""

import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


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
    # Preserve leading porcelain status spaces (" M file"); strip trailing newlines only.
    return proc.stdout.rstrip("\r\n"), None


def collect_context(cwd: Path) -> dict:
    sha, sha_err = _git(cwd, "rev-parse", "HEAD")
    branch, _ = _git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    status, status_err = _git(cwd, "status", "--short", "--branch")
    diff_stat, _ = _git(cwd, "diff", "--stat", "HEAD")
    porcelain, porc_err = _git(cwd, "status", "--porcelain")

    if porc_err is not None:
        files = []
        tree_state = f"UNKNOWN ({porc_err})"
        dirty = None
    else:
        files = [line[3:] for line in (porcelain or "").splitlines() if len(line) >= 4]
        dirty = bool(files)
        tree_state = "DIRTY (uncommitted changes in scope)" if dirty else "CLEAN (matches HEAD)"

    return {
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "head_sha": (sha or "").strip() or f"UNKNOWN ({sha_err})",
        "branch": (branch or "").strip() or "UNKNOWN",
        "dirty": dirty,
        "tree_state": tree_state,
        "status": status or (f"UNKNOWN ({status_err})" if status_err else "clean"),
        "diff_stat": (diff_stat or "").strip() or "(no tracked diff against HEAD)",
        "changed_files": files,
    }


def format_markdown(ctx: dict) -> str:
    lines = [
        "## Ship Context",
        f"- **HEAD SHA**: `{ctx['head_sha']}`",
        f"- **Branch**: `{ctx['branch']}`",
        f"- **Working Tree**: {ctx['tree_state']}",
        f"- **Captured At (UTC)**: `{ctx['timestamp_utc']}`",
        "",
        "### Git Status",
        "```text",
        ctx["status"],
        "```",
        "",
        "### Diff Stat (vs HEAD)",
        "```text",
        ctx["diff_stat"],
        "```",
    ]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print("Usage: ship_context.py [repo_dir]")
        return 0
    target = Path(args[0]).resolve() if args else Path.cwd()
    if not target.is_dir():
        print(f"ERROR: directory not found: {target}", file=sys.stderr)
        return 1
    sys.stdout.write(format_markdown(collect_context(target)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
