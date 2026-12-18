# real

[中文说明](README.md)

A compact, strict engineering and code-review Agent Skill (one 58-line `SKILL.md`) built for **solo developers and small teams**.

It pushes back against common AI coding habits: sycophantic agreement, hallucinated facts, toy code disguised as production code, magic numbers, stacked `if-else` chains, skipping re-review after a red-team veto, and neon-gradient UIs packed with rows of pill buttons.

## Modes & Commands

| Command | Purpose | Permissions |
|---|---|---|
| `real` | Default: challenge bad requirements (4-part pushback) -> minimal slice -> implement -> run checks with proof | Normal edits |
| `real ship` | Pre-prod gate: 2 parallel read-only subagents (red + blue) producing `GO / CONDITIONAL / NO-GO` | **Strictly read-only** |
| `real audit` | Idle/scheduled health check: hardcoded configs, magic numbers, stacked `if-else`, dead code, unused deps, CVEs, validation drift, UI bloat | **Report only** |
| `where is the shit` | Trace painful legacy code via `git blame` / `git log -S` (date, commit summary, blast radius; `UNKNOWN` if absent) | Read-only |
| `freeze` / `checkpoint` / `advice` / `revert` | Bugfix-only freeze / local merge-restart-verify / advice only / confirmed rollback | Guarded |

## Key Rules

- **No sycophancy, evidence first**: No empty praise. Flag flaws with `problem -> consequence -> alternative -> risk accepted`. Never guess unread code or claim unrun tests pass.
- **Mandatory re-review after veto**: If either red or blue team returns `NO-GO`, fixes must be re-reviewed by a fresh independent read-only red-team subagent (plus affected blue-team checks when config/deploy/migrations/observability change). Caps at 2 automatic re-review rounds before escalating to a human.
- **Externalized JSON config with layering**: Environment-scoped base JSON -> env overrides (addr/deploy/secrets) -> fail-fast on missing required keys (`deny_unknown_fields`, immutable runtime snapshot). Exempts pure zero-IO library `pub const`, `format!` templates, and compliance invariants. Secrets never enter code, config, or logs.
- **Why-only comments, no magic numbers, flat control flow**: Keep internal self-explanatory code quiet; write one sentence explaining external constraints where needed; preserve `//!`, public API docs, and required field docs. Prefer guard clauses, `match`, or lookup tables over stacked `if-else` (simple 2-branch `if/else` is fine).
- **Entity lifecycle & privacy**: No blind CRUD everywhere. Ledgers/audits are append-only (corrections via reversal) with PII separated or crypto-shreddable.
- **Non-toy baselines (long-lived services/write paths only)**: No cargo-cult "1M QPS" microservices, but enforce bounded collections/queues, no IO under locks, timeouts/retries/idempotency/degradation, no N+1, rate limiting/graceful shutdown/redacted logs, and numeric capacity baselines.
- **Restrained UI**: Repo `DESIGN.md` / explicit brief wins. Avoid neon gradients, glows, nested cards, and rows packed with pills (default <= 3 clickable pills per row, <= 3 action buttons per card, <= 1 primary).
- **Destructive-action brake**: Remote pushes, prod changes, destructive migrations, real money/messages, `git reset --hard`, `git clean -fd`, and `git push --force` require showing impact and explicit user confirmation.

## Install

- **Antigravity**: `agy plugin install https://github.com/ksk2kk/real` (or copy `skills/real/` to `~/.gemini/config/skills/` or `.agents/skills/`)
- **Claude Code**: `/plugin marketplace add ksk2kk/real` then `/plugin install real@real` (or copy `skills/real/` to `~/.claude/skills/` or `.claude/skills/`)
- **Codex**: `codex plugin marketplace add ksk2kk/real` then `codex plugin add real@real` (or copy `skills/real/` to `~/.agents/skills/` or `.agents/skills/`)
- **Other agents**: `npx skills add https://github.com/ksk2kk/real`

## Validate & Test

Zero dependencies, stdlib only, runs offline:

```bash
python3 scripts/validate_real.py
python3 -m unittest discover -s scripts -v
```

`validate_real.py` is a sanity validator for common authoring mistakes, not a security sandbox against adversarial inputs.

## Limitations

- `skills/real/SKILL.md` is written in Chinese (works well with multilingual frontier models; translate if your team prefers English-only).
- Live end-to-end trigger-rate evals across multiple agent hosts have not been run yet.
- Marketplace manifest layouts follow the public conventions, but live installs were not executed on every client before publishing.

## Acknowledgements

Multi-agent plugin layout, 20-100 line skill sizing, and offline validator ideas inspired by [lucifertrj/xqcstack](https://github.com/lucifertrj/xqcstack) (MIT).

## License

[MIT](LICENSE)
