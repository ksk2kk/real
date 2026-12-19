# real

[中文说明](README.md) · [Changelog](CHANGELOG.md)

An opinionated engineering and code-review plugin bundle for **solo developers and small teams**: combining a **3-tier priority skill** with **read-only red/blue subagents, a token-aware `PreToolUse` destructive-command guard hook, deterministic helper scripts, a `SHIT.md` legacy hazard ledger, `AGENTS.md` drift pruning/splitting, main-agent read-only server inspection, `real_sleep` autonomous handoff, and a 25-case evaluation suite**.

## Bundle Layout (Rules + Mechanisms)

- `skills/real/SKILL.md`: Core workflow (`P0 Hard Red Lines > P1 Default Discipline > P2 Style Preferences`; locks single-agent degraded gate runs to `BLOCKED (DEGRADED_SINGLE_AGENT)` so an agent never grades and approves its own work).
- `skills/real/references/`: On-demand details — [ship.md](skills/real/references/ship.md), [rules.md](skills/real/references/rules.md) (UI-to-backend prototype inventory matrix, `SHIT.md` legacy hazard ledger, `AGENTS.md` drift pruning/splitting, main-agent read-only server inspection), [examples.md](skills/real/references/examples.md), and [stacks/rust.md](skills/real/references/stacks/rust.md).
- `skills/real/scripts/`: Zero-dependency deterministic tools shipped inside the skill folder — [ship_context.py](skills/real/scripts/ship_context.py), [blame_report.py](skills/real/scripts/blame_report.py) (supports `--shit-entry`), and [audit_scan.py](skills/real/scripts/audit_scan.py) (supports `--run-external` and `--fail-on-findings`).
- `agents/`: [real-red.md](agents/real-red.md) and [real-blue.md](agents/real-blue.md) restricted to `tools: Read, Grep, Glob` on hosts supporting agent manifests.
- `hooks.json` & `hooks/`: [pre_tool_guard.py](hooks/pre_tool_guard.py) tokenizes shell subcommands via `shlex` to intercept `git push --force` (while allowing `--force-with-lease`), `git -C ... reset --hard`, `git clean -fd` (while allowing `-n`), `rm -rf`, PowerShell `Remove-Item -Recurse -Force`, `DROP TABLE/DATABASE`, and `TRUNCATE` without false-triggering on `git commit -m` or `rg`.
- `templates/real-audit.yml`: Copy-ready weekly read-only CI audit workflow using a locally vendored `audit_scan.py` and SHA-pinned GitHub Actions (never `git clone`s an unpinned floating branch in CI).
- `evals/`: [cases.json](evals/cases.json) (25 cases: 5 offline deterministic + 20 LLM trigger/behavior) + [run_evals.py](evals/run_evals.py) (runs agent CLIs inside an isolated read-only temp directory and never counts ungraded exit-0 or echoed-prompt runs as `passed`).

## Install: Full Plugin vs. Single-Skill Copy

1. **Full Plugin Mode** (mounts `skills/` plus host-supported `hooks` / `agents/`):
   - **Antigravity**: Copy the repository to `~/.gemini/config/plugins/real/` (`skills/` + root `hooks.json`; do not copy `hooks.json` standalone without `hooks/pre_tool_guard.py`).
   - **Claude Code**: `/plugin marketplace add ksk2kk/real` then `/plugin install real@real` (`skills/` + read-only `agents/*.md` + `hooks/hooks.json`).
2. **Single-Skill Copy** (universal, zero CLI dependencies — **installs prompt rules and `skills/real/scripts/` only; does NOT install `PreToolUse` hooks or tool-locked `agents/*.md`**):

```bash
git clone https://github.com/ksk2kk/real.git
mkdir -p ~/.agents/skills && cp -R real/skills/real ~/.agents/skills/
```

| Host | Coverage | Verification Status |
|---|---|---|
| **Antigravity** | `.antigravity-plugin/plugin.json`, `hooks.json`, `skills/real/` | Local skill loading & `hooks.json` contract verified; `agy plugin install` CLI **unverified** |
| **Codex** | `plugin.json`, `.claude-plugin/marketplace.json`, `skills/real/` | `~/.codex/skills/real` mount verified; does not enforce `agents/*.md` tool locks; `codex plugin` CLI **unverified** |
| **Claude Code** | `.claude-plugin/*`, `agents/*`, `hooks/hooks.json`, `skills/real/` | Manifests, read-only `agents`, and hook subprocess unit-tested; live client install **unverified** |
| **Cursor / Others** | `.cursor-plugin/*` (`skills` only) | Manifest paths validated (no hook/agent tool lock); live client install **unverified** |

### Pinning & One-Step Rollback

Releases are tagged (`v0.1.0`, `v0.2.0`, `v0.3.0`, `v0.3.1`). To roll back:

```bash
cd real && git checkout v0.3.0
rm -rf ~/.agents/skills/real && cp -R skills/real ~/.agents/skills/real
```
(Full-plugin users must also roll back the plugin directory, e.g. `~/.gemini/config/plugins/real/` or Claude Code's plugin cache, so `hooks/` and `agents/` stay in sync.)

## Validate, Test & Eval

Stdlib Python only (use `python` on Windows if `python3` is not aliased):

```bash
python3 scripts/validate_real.py
python3 -m unittest discover -s scripts -v
python3 evals/run_evals.py --deterministic
python3 evals/run_evals.py --agent-cmd "claude -p"
python3 scripts/bump_version.py <major.minor.patch>
```

Offline deterministic mechanism evals pass **5/5**; the remaining **20** LLM trigger/behavior cases in the **25-case** catalog report `SKIPPED` when no `--agent-cmd` is supplied.

## Acknowledgements

- Multi-host plugin layout and offline validation inspired by [lucifertrj/xqcstack](https://github.com/lucifertrj/xqcstack) (MIT).
- Progressive disclosure, minimal coding taste, deterministic-vs-latent split, Red-Green verification, and removed-behavior diff auditing synthesized from [Piebald-AI/claude-code-system-prompts](https://github.com/Piebald-AI/claude-code-system-prompts) (MIT) and [obra/superpowers](https://github.com/obra/superpowers) (MIT).

## License

[MIT](LICENSE)
