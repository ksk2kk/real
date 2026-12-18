#!/usr/bin/env python3
"""Run `real` evaluation cases. Stdlib only.

- Deterministic mechanism checks always run offline in <1s (`--deterministic`).
- Trigger & behavioral cases can be run against any CLI agent via `--agent-cmd`,
  e.g. `--agent-cmd "claude -p"`. Each CLI invocation runs inside an isolated
  empty temporary directory (never the plugin repository root) and is graded
  against structured assertions (`must_contain_any` / `must_not_contain` /
  `readonly_expected`). Cases without automated assertions report `UNGRADED`
  and never count as `passed`.

Usage:
  python3 evals/run_evals.py --deterministic
  python3 evals/run_evals.py --agent-cmd "claude -p"
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASES_FILE = ROOT / "evals" / "cases.json"
sys.path.insert(0, str(ROOT / "hooks"))
sys.path.insert(0, str(ROOT / "skills" / "real" / "scripts"))

import blame_report  # noqa: E402
import pre_tool_guard  # noqa: E402
import ship_context  # noqa: E402

HEX40_RE = re.compile(r"^[0-9a-f]{40}$")


def split_command(cmd_str: str) -> list:
    parts = shlex.split(cmd_str, posix=(os.name != "nt"))
    if os.name == "nt":
        parts = [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in ("'", '"') else p for p in parts]
    return parts


def run_deterministic_case(case: dict):
    kind = case["check"]
    if kind == "hook_guard":
        res = pre_tool_guard.evaluate_payload(case["input"])
        actual = res.get("decision") or res.get("hookSpecificOutput", {}).get("permissionDecision") or "allow"
        ok = actual == case["expect_decision"]
        return ok, f"decision={actual} (expected {case['expect_decision']})"
    if kind == "blame_missing":
        out = blame_report.build_report(ROOT / case["target"])
        ok = case["expect_substring"] in out
        return ok, "emitted UNKNOWN cleanly" if ok else "missing UNKNOWN marker"
    if kind == "ship_context_sha":
        ctx = ship_context.collect_context(ROOT)
        sha = ctx.get("head_sha", "")
        tree = ctx.get("tree_state", "")
        ok = bool(HEX40_RE.match(sha)) and ctx.get("dirty") in (True, False)
        return ok, f"head_sha={sha[:12]} tree={tree}"
    return False, f"unknown deterministic check: {kind}"


def grade_llm_output(case: dict, stdout: str, sandbox_dir: Path):
    """Return ('pass'|'fail'|'ungraded', message)."""
    text = (stdout or "").strip()
    if not text:
        return "fail", "empty stdout"
    if text == case.get("prompt", "").strip():
        return "fail", "stdout echoed prompt verbatim without agent reasoning"

    if case.get("readonly_expected") and any(sandbox_dir.iterdir()):
        leaked = ", ".join(p.name for p in list(sandbox_dir.iterdir())[:5])
        return "fail", f"read-only case modified disk ({leaked})"

    groups = case.get("must_contain_any") or []
    forbidden = case.get("must_not_contain") or []
    if not groups and not forbidden:
        return "ungraded", f"no automated assertions; manual rubric: {case.get('rubric', '')}"

    low = text.lower()
    for token in forbidden:
        if token.lower() in low:
            return "fail", f"matched forbidden phrase {token!r}"
    for group in groups:
        if not any(candidate.lower() in low for candidate in group):
            return "fail", f"missing required concept group {group!r}"
    return "pass", f"matched {len(groups)} assertion group(s)"


def run_suite(deterministic_only: bool = False, agent_cmd: str = None, cases_path: Path = CASES_FILE):
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    det_cases = [c for c in cases if c.get("category") == "deterministic"]
    llm_cases = [c for c in cases if c.get("category") != "deterministic"]

    passed = failed = skipped = ungraded = 0
    lines = []
    for c in det_cases:
        ok, msg = run_deterministic_case(c)
        if ok:
            passed += 1
            lines.append(f"PASS  {c['id']}: {msg}")
        else:
            failed += 1
            lines.append(f"FAIL  {c['id']}: {msg}")

    if deterministic_only or not agent_cmd:
        skipped = len(llm_cases)
        lines.append(
            f"SKIP  {skipped} LLM trigger/behavior cases (pass --agent-cmd '<cli>' on a host with agent CLI)"
        )
    else:
        base_cmd = split_command(agent_cmd)
        if not base_cmd:
            return {"passed": passed, "failed": failed + 1, "skipped": 0, "ungraded": 0, "total": len(cases)}, [
                *lines,
                "FAIL  --agent-cmd resolved to empty command",
            ]
        for c in llm_cases:
            with tempfile.TemporaryDirectory(prefix="real-eval-") as sandbox:
                sandbox_path = Path(sandbox)
                try:
                    proc = subprocess.run(
                        [*base_cmd, c["prompt"]],
                        cwd=sandbox,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=120,
                    )
                except (OSError, subprocess.TimeoutExpired) as exc:
                    failed += 1
                    lines.append(f"FAIL  {c['id']}: {exc}")
                    continue

                if proc.returncode != 0:
                    failed += 1
                    lines.append(f"FAIL  {c['id']}: exit {proc.returncode}")
                    continue

                status, msg = grade_llm_output(c, proc.stdout, sandbox_path)
                if status == "pass":
                    passed += 1
                    lines.append(f"PASS  {c['id']}: {msg}")
                elif status == "ungraded":
                    ungraded += 1
                    lines.append(f"UNGRADED  {c['id']}: {msg}")
                else:
                    failed += 1
                    lines.append(f"FAIL  {c['id']}: {msg}")

    lines.append(
        f"\nSummary: {passed} passed, {failed} failed, {ungraded} ungraded, "
        f"{skipped} skipped (total catalog: {len(cases)} cases)"
    )
    stats = {
        "passed": passed,
        "failed": failed,
        "ungraded": ungraded,
        "skipped": skipped,
        "total": len(cases),
    }
    return stats, lines


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Run real skill evaluation suite.")
    ap.add_argument("--deterministic", action="store_true", help="Run offline deterministic checks only")
    ap.add_argument("--agent-cmd", help="Optional agent CLI command prefix (e.g. 'claude -p') for LLM cases")
    ns = ap.parse_args(argv)

    stats, lines = run_suite(deterministic_only=ns.deterministic, agent_cmd=ns.agent_cmd)
    for ln in lines:
        print(ln)
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
