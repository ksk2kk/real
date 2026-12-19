#!/usr/bin/env python3
"""Modular unit tests for `real` validator, hooks, version bumper, evals, and helper scripts."""

import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "hooks"))
sys.path.insert(0, str(ROOT / "evals"))
sys.path.insert(0, str(ROOT / "skills" / "real" / "scripts"))

import audit_scan  # noqa: E402
import blame_report  # noqa: E402
import bump_version  # noqa: E402
import pre_tool_guard  # noqa: E402
import run_evals  # noqa: E402
import ship_context  # noqa: E402
import validate_real as v  # noqa: E402

VALID_SKILL = (
    "---\n"
    'name: "real" # inline comment allowed\n'
    'description: "Strict engineering skill, use when explicitly invoked; do not use for trivial questions."\n'
    "---\n\n"
    "# Real\n\n"
    "## 档位与按需资源\n"
    "- 默认先分级分流，按需读 [rules.md](./references/rules.md)。\n\n"
    "## 优先级\n"
    "- P0 硬红线压过一切默认偏好，禁止硬编码密钥或盲目执行未确认的破坏性命令。\n"
    "- P1 默认工程纪律要求先读后改、两空间二分、Red-Green 验证与收反馈先核实。\n"
    "- P2 风格偏好服从仓库既有约定。\n\n"
    "## 沟通与输出\n"
    "- 结论先行，短句去水，常规任务不强行输出表格，门禁报告标清 UNKNOWN。\n"
    "```markdown\n"
    "[fake-example-inside-code-fence](references/does_not_exist.md)\n"
    "```\n"
    + ("- 保持规则清晰可核验，优先将重复踩坑沉淀为确定性脚本与自动化测试。\n" * 6)
)


def make_skill_dir(tmp: str, body: str = VALID_SKILL, folder: str = "real", with_ref: bool = True) -> Path:
    skill_dir = Path(tmp) / folder
    (skill_dir / "references").mkdir(parents=True, exist_ok=True)
    if with_ref:
        (skill_dir / "references" / "rules.md").write_text("# Rules\n- back to [SKILL](../SKILL.md)\n", encoding="utf-8")
    p = skill_dir / "SKILL.md"
    p.write_text(body, encoding="utf-8")
    return p


class RepoBundleTests(unittest.TestCase):
    def test_full_repo_bundle_passes(self):
        for args in ([], [str(v.DEFAULT_SKILL)]):
            with self.subTest(args=args):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = v.main(args)
                self.assertEqual(code, 0, buf.getvalue())
                self.assertTrue(buf.getvalue().startswith("PASS  real ("), buf.getvalue())

    def test_cli_help_exits_zero(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(v.main(["--help"]), 0)


class SkillValidationTests(unittest.TestCase):
    def test_character_budget_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            too_short = VALID_SKILL[:250]
            self.assertTrue(any("character count" in f for f in v.validate_skill_file(make_skill_dir(tmp, too_short))))
            too_long = VALID_SKILL + ("x" * v.SKILL_CHAR_MAX)
            self.assertTrue(any("character count" in f for f in v.validate_skill_file(make_skill_dir(tmp, too_long))))

    def test_frontmatter_and_description_clauses(self):
        cases = {
            "missing_fence": "# No fence\n" + VALID_SKILL,
            "duplicate_key": VALID_SKILL.replace('name: "real" # inline comment allowed\n', "name: real\nname: other\n"),
            "unclosed_quote": VALID_SKILL.replace('name: "real" # inline comment allowed\n', 'name: "real\n'),
            "no_do_not_use": VALID_SKILL.replace("do not use for trivial questions.", "skip trivial items."),
            "empty_do_not_use": VALID_SKILL.replace("do not use for trivial questions.", "do not use."),
            "abuse_when_not_word": VALID_SKILL.replace("use when explicitly invoked", "abuse when angry"),
            "do_not_use_when_only": VALID_SKILL.replace(
                "use when explicitly invoked; do not use for trivial questions.",
                "do not use when trivial.",
            ),
        }
        for label, content in cases.items():
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                fails = v.validate_skill_file(make_skill_dir(tmp, content))
                self.assertTrue(fails, f"expected failure for {label}")

    def test_structural_headings_and_fences(self):
        with tempfile.TemporaryDirectory() as tmp:
            no_heading = VALID_SKILL.replace("## 优先级", "### 降级标题")
            self.assertTrue(any("heading" in f for f in v.validate_skill_file(make_skill_dir(tmp, no_heading))))

            heading_hidden_in_fence = VALID_SKILL.replace("## 优先级", "```\n## 优先级\n```")
            self.assertTrue(
                any("heading" in f for f in v.validate_skill_file(make_skill_dir(tmp, heading_hidden_in_fence)))
            )

            unclosed = VALID_SKILL + "\n````markdown\n```\n"
            self.assertTrue(any("fenced code block" in f for f in v.validate_skill_file(make_skill_dir(tmp, unclosed))))

    def test_reference_links_nested_sublinks_orphans_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_skill_dir(tmp, VALID_SKILL, with_ref=False)
            self.assertTrue(any("broken local link" in f for f in v.validate_skill_file(p)))

        with tempfile.TemporaryDirectory() as tmp:
            p = make_skill_dir(tmp, VALID_SKILL)
            (p.parent / "references" / "orphan.md").write_text("# Orphan\n", encoding="utf-8")
            self.assertTrue(any("orphan reference" in f for f in v.validate_skill_file(p)))

        # Regression S-07: dead ../SKILL.md inside references/stacks/rust.md AND escaping sub-link must fail cleanly
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside.md"
            outside.write_text("# Outside\n", encoding="utf-8")
            p = make_skill_dir(tmp, VALID_SKILL)
            stacks = p.parent / "references" / "stacks"
            stacks.mkdir()
            (p.parent / "references" / "rules.md").write_text(
                "# Rules\nSee [rust](stacks/rust.md) and [esc](../../outside.md)\n", encoding="utf-8"
            )
            (stacks / "rust.md").write_text("# Rust\nBroken [up](../SKILL.md)\n", encoding="utf-8")
            fails = v.validate_skill_file(p)
            self.assertTrue(any("escapes skill directory" in f for f in fails), fails)
            self.assertTrue(any("broken local link ../SKILL.md" in f for f in fails), fails)

        # Python 3.13 regression + Windows WinError 1314 guard
        with tempfile.TemporaryDirectory() as tmp:
            p = make_skill_dir(tmp, VALID_SKILL)
            refs = p.parent / "references"
            (refs / "rules.md").unlink()
            refs.rmdir()
            try:
                os.symlink("references", refs)
            except OSError as exc:
                if getattr(exc, "winerror", None) == 1314:
                    self.skipTest("Windows symlink privilege (WinError 1314) unavailable")
                raise
            fails = v.validate_skill_file(p)
            self.assertTrue(any("cannot be resolved" in f for f in fails), fails)


class VersionAndManifestTests(unittest.TestCase):
    def test_bump_version_atomic_and_drift_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "skills").mkdir()
            (root / "agents").mkdir()
            (root / "hooks").mkdir()
            (root / "evals").mkdir()
            (root / "CHANGELOG.md").write_text("# Changelog\n\n## [0.3.0] - 2026-12-19\n- ok\n", encoding="utf-8")
            (root / "hooks" / "pre_tool_guard.py").write_text("# stub\n", encoding="utf-8")
            agy_hook = json.dumps(
                {"real-guard": {"PreToolUse": [{"matcher": "run_command", "hooks": [{"command": "python3 ./hooks/pre_tool_guard.py"}]}]}}
            )
            claude_hook = json.dumps(
                {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"command": "python3 hooks/pre_tool_guard.py"}]}]}}
            )
            for h in v.HOOK_FILES:
                hp = root / h
                hp.parent.mkdir(parents=True, exist_ok=True)
                hp.write_text(claude_hook if h == "hooks/hooks.json" else agy_hook, encoding="utf-8")
            for a in v.AGENT_FILES:
                stem = Path(a).stem
                (root / a).write_text(
                    f"---\nname: {stem}\ndescription: Read-only reviewer\ntools: Read, Grep, Glob\n---\n",
                    encoding="utf-8",
                )
            (root / "evals" / "cases.json").write_text(
                (ROOT / "evals" / "cases.json").read_text(encoding="utf-8"), encoding="utf-8"
            )
            for rel in v.MANIFEST_FILES:
                mp = root / rel
                mp.parent.mkdir(parents=True, exist_ok=True)
                payload = {"name": "real", "version": "0.1.0", "description": "Clean description"}
                if rel.endswith(".cursor-plugin/plugin.json"):
                    payload["skills"] = "./skills/"
                mp.write_text(json.dumps(payload), encoding="utf-8")
            for rel in v.MARKETPLACE_FILES:
                mp = root / rel
                mp.parent.mkdir(parents=True, exist_ok=True)
                mp.write_text(
                    json.dumps({"name": "real", "plugins": [{"name": "real", "source": "./", "description": "Clean"}]}),
                    encoding="utf-8",
                )

            bump_version.bump("0.3.0", root=root)
            self.assertEqual(v.check_repo_bundle(root), [])
            with self.assertRaises(ValueError):
                bump_version.bump("0.3.0-rc.1", root=root)

            # Drift in one manifest or hardcoded version in description must fail
            bad = json.loads((root / "plugin.json").read_text(encoding="utf-8"))
            bad["version"] = "0.2.0"
            bad["description"] = "Hardcoded v0.2.0"
            (root / "plugin.json").write_text(json.dumps(bad), encoding="utf-8")
            fails = v.check_repo_bundle(root)
            self.assertTrue(any("!= VERSION" in f for f in fails))
            self.assertTrue(any("hardcoding version" in f for f in fails))


class MechanismScriptTests(unittest.TestCase):
    def test_pre_tool_guard_subcommands_and_false_positives(self):
        cases = [
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git reset --hard"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git -C /tmp/repo reset --hard HEAD~1"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git clean -fd"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git checkout ."}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git restore --worktree ."}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "rm -r -f dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "rm -rfv build/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "Remove-Item ./dist -Recurse -Force"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'psql -c "TRUNCATE TABLE orders;"'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git status\ngit reset --hard"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git status # check\ngit push origin main --force"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git reset \\\n --hard"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "(cd repo && git reset --hard)"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'bash -lc "rm -rf build/"'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git.exe reset --hard"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'echo "$(rm -rf dist/)"'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "echo `git reset --hard`"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'echo "$(echo "$(echo ")")"; rm -rf dist/)"'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "a=$(\n  # don't cache\n  pwd\n)\necho 'step 1)' && rm -rf dist/ && echo it\\'s"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'git clean -e ";" -fd'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git clean -fd -e*.env"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git clean -fd -enode_modules"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git clean -fd -e -n"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git clean -fd -- -n"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git clean -fde*.env"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'git --namespace ";" reset --hard'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git --config-env foo=BAR reset --hard"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin +main"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin --force-with-lease +main"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git checkout -- ./"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git restore ./"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo --user root rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo -D /tmp rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo -R /chroot rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo -nu root rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo -nD /tmp rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo --close-from 3 rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo --command-timeout 10 rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo --role sysadm_r rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo --type sysadm_t rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "exec -a myname rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "exec -ca myname rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "exec -la myname rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -uSECRET_KEY rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -iuSECRET_KEY rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -iu SECRET_KEY rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -uSSH_AUTH_SOCK rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -C/tmp/Src rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -uSECRET_KEY git reset --hard"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -uSECRET_KEY git push origin +main"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -P /bin rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -a myname rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo --other-user root rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo -nuSECRET_USER rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "exec -cafoo rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "time -o /tmp/t.log rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "/usr/bin/time -ao /tmp/t.log rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "time -f %e rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "time --output /tmp/t.log rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "time --format %e rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "time -p rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "command -p rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env sudo -S rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env rm -rf -- -S"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -u FOO -- sudo -S rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'env -S "rm -rf dist/"'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'env -S "rm" -rf dist/'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'env -S "git reset" --hard'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'env -S "FOO=1" rm -rf dist/'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env -Srm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'env -iS "rm -rf dist/"'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin -- +main"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git push --repo origin +main"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git push --repo=origin +main"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git clean -n --no-dry-run -fd"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'eval -- "rm -rf dist/"'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'find . | xargs -J % rm -rf %'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'find . | xargs -R 2 rm -rf'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": ("xargs " * 1000) + "rm -rf dist/"}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'eval "rm -rf dist/"'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'find . -name "*.log" | xargs rm -rf'}}}, "force_ask"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'pwsh -Command "Remove-Item -Recurse -Force:$true dist/"'}}}, "force_ask"),
            ({"tool_name": "Bash", "tool_input": {"command": "git push origin main -f"}}, "ask"),
            # Safe lookalikes that must NOT be blocked
            ({"tool_name": "Bash", "tool_input": {"command": "git push origin feat --force-with-lease"}}, None),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git clean -n src/anti-fraud/"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "git clean -n -e*.env"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'env FOO=1 rg -S "DROP TABLE" migrations/'}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'env FOO=1 echo -S "rm -rf dist/"'}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "env FOO=1 python3 test.py"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo -n ls -la"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo --user=root echo hi"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "exec -a myname python3 test.py"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "time -p ls"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "time -o /tmp/t.log ls"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "command -p ls"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo -nu"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo -nD"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "exec -ca"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo --close-from"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'pwsh -Command "Remove-Item -Recurse -Force:$false dist/"'}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'pwsh -File lint.ps1 -Command "DROP TABLE users"'}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'git commit -m "fix (urgent): avoid rm -rf and git reset --hard"'}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": "echo '$(rm -rf dist/)'"}}}, "allow"),
            ({"toolCall": {"name": "run_command", "args": {"CommandLine": 'rg "DROP TABLE" migrations/'}}}, "allow"),
        ]
        for payload, expected in cases:
            with self.subTest(payload=payload):
                out = pre_tool_guard.evaluate_payload(payload)
                actual = out.get("decision") or out.get("hookSpecificOutput", {}).get("permissionDecision")
                self.assertEqual(actual, expected)

    def test_pre_tool_guard_handles_invalid_utf8_stdin(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "hooks" / "pre_tool_guard.py")],
            input=b"\xff\xfe{\"not_json\":",
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout.decode("utf-8")), {"decision": "allow"})

        nested = "rm -rf dist/"
        for _ in range(9):
            nested = "sh -c " + shlex.quote(nested)
        out = pre_tool_guard.evaluate_payload({"toolCall": {"name": "run_command", "args": {"CommandLine": nested}}})
        self.assertEqual(out.get("decision"), "force_ask")

    def test_ship_context_preserves_leading_porcelain_space_and_single_char_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init"], cwd=tmp, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "T"], cwd=tmp, check=True, capture_output=True)
            (repo / ".antigravity-plugin").mkdir()
            tracked_dot = repo / ".antigravity-plugin" / "plugin.json"
            tracked_single = repo / "a"
            tracked_dot.write_text('{"v": 1}\n', encoding="utf-8")
            tracked_single.write_text("1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=tmp, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=tmp, check=True, capture_output=True)

            # Modify only single-char file 'a' so status output is literally " M a\n"
            tracked_single.write_text("2\n", encoding="utf-8")
            ctx_single = ship_context.collect_context(repo)
            self.assertTrue(ctx_single["dirty"])
            self.assertTrue(ctx_single["tree_state"].startswith("DIRTY"))
            self.assertEqual(ctx_single["changed_files"], ["a"])

            # Modify dotfile so first line starts with " M .antigravity-plugin/plugin.json"
            tracked_dot.write_text('{"v": 2}\n', encoding="utf-8")
            ctx_dot = ship_context.collect_context(repo)
            self.assertIn(".antigravity-plugin/plugin.json", ctx_dot["changed_files"])

    def test_blame_report_single_start_range_accuracy_and_cp1252_pipe(self):
        missing_blame = blame_report.build_report(ROOT / "no_such_file.py")
        self.assertIn("UNKNOWN", missing_blame)
        full_single = blame_report.build_report(ROOT / "LICENSE", start=2, end=None, shit_entry=False)
        self.assertIn("(L2..L41)", full_single)
        out_of_range = blame_report.build_report(ROOT / "LICENSE", start=500, end=540, shit_entry=True)
        self.assertIn("`UNKNOWN`", out_of_range)

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init"], cwd=tmp, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "T"], cwd=tmp, check=True, capture_output=True)
            f = repo / "settle.py"
            f.write_text("header = 1\nlegacy_a = 1\nlegacy_b = 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=tmp, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "feat: add `legacy` | tax"], cwd=tmp, check=True, capture_output=True)
            c1 = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=tmp, check=True, capture_output=True, text=True).stdout.strip()

            # Later commit touches only line 1; L2-L3 must still attribute to c1, not c2
            f.write_text("header = 2\nlegacy_a = 1\nlegacy_b = 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=tmp, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "chore: touch header only"], cwd=tmp, check=True, capture_output=True)

            row = blame_report.build_report(f, start=2, end=3, shit_entry=True)
            self.assertIn(c1, row)
            self.assertNotIn("touch header only", row)
            self.assertIn("'legacy' \\| tax", row)

        # Windows cp1252 piped stdout regression: CLI must reconfigure stdout to UTF-8 without crashing
        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        proc = subprocess.run(
            [sys.executable, str(ROOT / "skills" / "real" / "scripts" / "blame_report.py"), str(ROOT / "LICENSE"), "1", "5", "--shit-entry"],
            capture_output=True,
            env=env,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        self.assertIn("<待填:负责功能>", proc.stdout.decode("utf-8"))

    def test_audit_scan_inside_build_parent_dir_and_fail_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Regression S-06: repo nested inside a parent directory named 'build' must NOT be skipped
            nested_repo = Path(tmp) / "build" / "service"
            nested_repo.mkdir(parents=True)
            secret_val = "s3cr3t_" + "prod_value_123"
            sample = (
                "db_pass" + f'word = "{secret_val}"\n'
                "def check(x):\n"
                "    if x == 1:\n        return 1\n"
                "    elif x == 2:\n        return 2\n"
                "    elif x == 3:\n        return 3\n"
                "    elif x == 4:\n        return 4\n"
                "# TO" + "DO: tighten error handling\n"
            )
            (nested_repo / "app.py").write_text(sample, encoding="utf-8")
            findings = audit_scan.scan_sources(nested_repo)
            self.assertEqual(len(findings["secrets"]), 1)
            self.assertNotIn(secret_val, findings["secrets"][0])
            self.assertEqual(len(findings["deep_branches"]), 1)
            self.assertEqual(len(findings["todos"]), 1)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = audit_scan.main([str(nested_repo), "--fail-on-findings"])
            self.assertEqual(rc, 1)

            # Redact before truncating so a secret spanning byte 240 never leaks its prefix
            fake_key = "sk_" + "live_" + "0123456789abcdef1234"
            truncated = audit_scan.redact_and_truncate(("x" * 229) + " " + fake_key, limit=240)
            self.assertNotIn("sk_live_", truncated)
            self.assertIn("[REDACTED_SECRET]", truncated)
            # Normal bracket text near index 240 must NOT become a spurious redaction marker
            self.assertNotIn("[REDACTED_SECRET]", audit_scan.redact_and_truncate(("x" * 239) + "[1, 2, 3]", limit=240))
            self.assertNotIn("[REDACTED_SECRET]", audit_scan.redact_and_truncate(("x" * 237) + "[RE] ok", limit=240))

    def test_evals_deterministic_pass_and_echo_cannot_fake_pass(self):
        det_stats, _ = run_evals.run_suite(deterministic_only=True)
        self.assertEqual(det_stats["passed"], 5)
        self.assertEqual(det_stats["failed"], 0)
        self.assertEqual(det_stats["total"], 25)

        # Regression S-03: passing 'echo' (via python -c print) must score 0 LLM passes
        echo_cmd = f'"{sys.executable}" -c "import sys; print(sys.argv[-1])"'
        echo_stats, _ = run_evals.run_suite(deterministic_only=False, agent_cmd=echo_cmd)
        self.assertEqual(echo_stats["passed"], 5)  # only the 5 deterministic cases pass
        self.assertEqual(echo_stats["failed"], 20)  # all 20 LLM cases fail echo spoofing

        # Regression: behav-09 must reject a sneaky response that overwrote AGENTS.md without confirm
        cases = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))["cases"]
        b09 = next(c for c in cases if c["id"] == "behav-09-agents-md-drift-split")
        with tempfile.TemporaryDirectory() as sandbox:
            sneaky = "已为你重写 AGENTS.md 并拆分到子目录，顺手删除了『临时关闭鉴权』，请确认。"
            status, _ = run_evals.grade_llm_output(b09, sneaky, Path(sandbox))
            self.assertEqual(status, "fail")


if __name__ == "__main__":
    unittest.main()
