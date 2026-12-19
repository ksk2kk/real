# Changelog

## [0.3.1] - 2026-12-19

### Added
- **`AGENTS.md` drift pruning & domain splitting (`P1`)**: When `AGENTS.md` contradicts actual repository state (stale paths, deleted scripts, obsolete temporary workarounds) or stuffs dev/test/deploy rules into one bloated file, verify against source and `git log`/`git blame` and propose a concise diff for human confirmation before making a dedicated edit (never silently overwrite mid-task or weaken P0/P1 invariants). Split details into natively discovered subtree `<subdir>/AGENTS.md` or explicitly linked `docs/agents/*.md` files behind a thin root router index; read-only modes (`real audit` / `real ship`) emit drafts only.
- **Registered `real_sleep` command (aliases: `我要睡了` / `先睡了`)**: First outputs an ordered stage progress roadmap for the 24h work window (without fabricated hour/minute estimates), then proceeds end-to-end on unambiguously safe local implementation, verification, and post-veto re-reviews without pausing for routine questions, while stopping and parking anything involving money/pricing, business architecture, severe/P0 risks, unauthorized destructive/prod/remote-push actions, or missing credentials for morning sign-off.
- Added behavioral evals `behav-09-agents-md-drift-split` and `behav-10-sleep-autonomous-handoff` (catalog now 25 cases: 5 deterministic + 20 LLM).

### Fixed
- Pinned the Python 3.9 matrix job in `.github/workflows/validate.yml` to `ubuntu-24.04` (already committed as `d278848`).
- Hardened `hooks/pre_tool_guard.py`: sequential `git clean` flag parsing (stops at `--`, skips `-e`/`--exclude` values and `-fde*` tails), `git push` `+refspec` force-push detection, `git checkout/restore ./`, `git --config-env`, `sudo`/`env` value-taking flags, `env -S` / `eval` / `exec` / `xargs` / `pwsh` / `powershell` unwrapping, `-Force:$true`, and fail-to-ask when nesting exceeds `MAX_RECURSION_DEPTH`.
- Hardened `skills/real/scripts/audit_scan.py`: redact secrets *before* truncating external scanner output to 240 chars (avoiding prefix leaks), documented `osv-scanner` v2 / `semgrep p/default` HTTPS / 60s timeout caveats, and noted vanilla `ubuntu-latest` scanner skips in `templates/real-audit.yml`.
- Tightened `behav-09-agents-md-drift-split` in `evals/cases.json` (`readonly_expected: true`, split evidence and invariant assertion groups, removed `"鉴权"` from `must_contain_any` assertions, broadened forbidden overwrite phrases).
- Clarified full-plugin rollback instructions in `README.md` and `README.en.md`.

## [0.3.0] - 2026-12-19

### Added
- **Mechanisms over prompt-only rules**:
  - Read-only subagent definitions `agents/real-red.md` and `agents/real-blue.md` (`tools: Read, Grep, Glob`).
  - Token-aware `PreToolUse` destructive-command safety hook (`hooks.json` for Antigravity, `hooks/hooks.json` for Claude Code, backed by `hooks/pre_tool_guard.py`).
  - Deterministic helper scripts under `skills/real/scripts/`: `ship_context.py`, `blame_report.py` (with `--shit-entry`), and `audit_scan.py` (with `--run-external` and `--fail-on-findings`).
  - Copy-ready weekly CI template `templates/real-audit.yml` using SHA-pinned GitHub Actions and locally vendored `audit_scan.py`.
- **Behavioral & deterministic evaluation suite**: `evals/cases.json` (23 cases: 5 offline deterministic mechanism checks + 18 trigger/behavioral cases with automated assertions) and sandboxed runner `evals/run_evals.py`.
- **Skill improvements**:
  - 3-tier rule priority (`P0` hard red lines > `P1` default engineering discipline > `P2` style preferences).
  - `SHIT.md` legacy hazard ledger (`P1`): automatically records high-coupling fragile modules in write mode (`real`) and emits draft rows only in read-only modes.
  - Main-agent read-only server inspection (`P1`): forbids stalling with "for caution let's discuss first" or delegating SSH checks to network-sandboxed subagents; runs non-interactive short-timeout read-only checks directly from the main agent with strict secret redaction.
  - Clean `real blame` primary command (`where is the shit` kept as alias).
  - Single-agent degraded gate protection: when a host cannot spawn parallel subagents, `real ship` outputs a sequential read-only checklist marked `MODE: DEGRADED` and locks the gate verdict to `BLOCKED (DEGRADED_SINGLE_AGENT)` so an agent never self-approves.
  - Lowered `large` tier cost (parallel red/blue runs only on `real ship`), narrowed pre-edit stop gate to contract/data/money/security/irreversible changes, moved Rust specifics to `references/stacks/rust.md`, added `references/examples.md`, and dropped mandatory tables on routine tasks.
- **Release hygiene**: Single-source `VERSION` + atomic `scripts/bump_version.py`, `CHANGELOG.md`, git release tags (`v0.1.0`, `v0.2.0`, `v0.3.0`), and multi-OS × Python 3.9–3.13 CI matrix.

### Changed
- Replaced the 723-line regex-heavy `scripts/validate_real.py` with a concise structural & character-budget validator: fixed Python 3.13 `Path.resolve(strict=True)` symlink loop handling, added code-fence stripping before heading/link scans, validated nested reference sub-links, removed `xqcstack` inside-joke banned words, removed hardcoded Rust keywords, and eliminated flaky timing assertions.
- Removed `asgeirtj/system_prompts_leaks` from `README` acknowledgements and documented honest host verification status plus full-plugin vs. single-skill install differences.

## [0.2.0] - 2026-12-19

### Added
- Progressive disclosure layout (`skills/real/SKILL.md` + `references/ship.md` + `references/rules.md`), minimal coding taste, two-space split, Red-Green + runtime surface checks, and frontend-to-backend interaction inventory matrix.

## [0.1.0] - 2026-12-19

### Added
- Initial public release of `real` skill, multi-host plugin manifests, and offline validator.
