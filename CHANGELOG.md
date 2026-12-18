# Changelog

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
