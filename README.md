# real

[English](README.en.md) · [Changelog](CHANGELOG.md)

面向**一人开发 / 小团队**的严苛工程与审查插件包：把**三层优先级规则、只读红/蓝子 agent、危险命令刹车 hook、确定性辅助脚本、`SHIT.md` 雷区台账、`AGENTS.md` 瘦身拆分、主 Agent 远端只读探查与评测集**打包在一起。

## 解决什么问题

治 AI 编程最常见的几种毛病：彩虹屁迎合、编造没读过的文件或 commit SHA、拿“保守起见不确定服务器配置”当借口推脱、重复在同一坨屎山代码上踩坑、过早抽象与兼容拐杖、单测绿了就不跑真实入口、改完红队否决直接自放行、把第三方内容里的暗藏命令当指令执行、前端原型转落地做一半漏一半、以及满屏高饱和渐变和一排排胶囊按钮。

## 目录结构（规则 + 机制）

- `skills/real/SKILL.md`：核心入口（`P0 硬红线 > P1 默认工程纪律 > P2 风格偏好`，含无子 agent 时 `BLOCKED (DEGRADED_SINGLE_AGENT)` 防自放行规则）。
- `skills/real/references/`：按需细则——[ship.md](skills/real/references/ship.md)（门禁/体检/溯源）、[rules.md](skills/real/references/rules.md)（配置/注释/生命周期/生产底线/UI/原型全量交互盘点/`SHIT.md` 雷区台账/主 Agent 服务器只读直查/`AGENTS.md` 瘦身与按域拆分）、[examples.md](skills/real/references/examples.md)（四段式反驳与可解析报告模板）、[stacks/rust.md](skills/real/references/stacks/rust.md)。
- `skills/real/scripts/`：随技能目录分发的零依赖确定性脚本——[ship_context.py](skills/real/scripts/ship_context.py)（采集真实 HEAD SHA 与 diff）、[blame_report.py](skills/real/scripts/blame_report.py)（`git blame`/`log -S` 溯源与 `--shit-entry` 台账行生成）、[audit_scan.py](skills/real/scripts/audit_scan.py)（只读静态扫描 + 可选调用已安装的 `gitleaks`/`osv-scanner`/`semgrep` + `--fail-on-findings` 非零退出告警）。
- `agents/`：[real-red.md](agents/real-red.md) 与 [real-blue.md](agents/real-blue.md)（在支持 `agents/*.md` frontmatter 的宿主中将工具锁死为 `Read, Grep, Glob`）。
- `hooks.json` & `hooks/`：[pre_tool_guard.py](hooks/pre_tool_guard.py) 按 `shlex` 子命令分词拦截 `git push --force`（放行 `--force-with-lease`）、`git -C ... reset --hard`、`git clean -fd`（放行 `-n`）、`rm -rf`、PowerShell `Remove-Item -Recurse -Force`、`DROP TABLE/DATABASE`、`TRUNCATE` 等高危操作。
- `templates/real-audit.yml`：拷入业务仓库配合本地 vendored `audit_scan.py` 运行每周定时只读体检的 CI 模板（锁死 Action commit SHA，发现问题非零退出触发告警，拒绝 CI 内裸 `git clone` 浮动远端分支）。
- `evals/`：[cases.json](evals/cases.json)（25 条触发正负例、行为对抗与确定性机制用例）与 [run_evals.py](evals/run_evals.py)（隔离临时沙箱运行，结构化断言判分，未自动验证 rubric 的输出标 `UNGRADED`，绝不伪造 `passed`）。

## 档位与口令

| 指令 | 用途 | 写入权限 |
|---|---|---|
| `real` | 默认模式：规模分流（`small/medium/large`）→ 挑刺/拆解/必要时主 Agent 只读查清服务器配置 → 最小切片（硬雷区登记 `SHIT.md`；陈旧 `AGENTS.md` 举证给 diff 待确认）→ 实现并驱动真实表面验证 | 正常改代码 |
| `real ship` | 上线前门禁：先跑 `ship_context.py`，并行起红蓝只读子 agent（无子 agent 支持时输出自查清单但锁死 `BLOCKED (DEGRADED_SINGLE_AGENT)`），输出 `GO / CONDITIONAL / NO-GO`；否决后必拉新红队复审（最多 2 轮） | **全程只读** |
| `real audit` | 闲时/定时体检：先跑 `audit_scan.py`，输出分级待办表、待登记 `SHIT.md` 草稿与陈旧 `AGENTS.md` 瘦身/拆分草稿 | **只出报告，不改代码** |
| `real blame`（或 `where is the shit`） | 先跑 `blame_report.py` 溯源难改代码的引入提交、职责、波及面与安全切入点 | **只读** |
| `real_sleep`（或 `我要睡了` / `先睡了`） | 托管模式：先列未来 24h 窗口全部任务的阶段进度图（禁虚假耗时估算），再自主完成边界明确、可直接落地的本地任务与复审；遇钱/费率、业务架构、重大/P0 风险或未授权破坏/外发/缺凭据项一律标阻塞跳过并单列「待你醒来拍板」 | 仅限边界明确的本地改动 |
| `freeze` / `checkpoint` / `advice` / `revert` | 只修 bug / 本地合并重启验证 / 只说不动 / 列 `status`/`diff` 确认后回退 | 按条款受控 |

## 安装方式：完整插件 vs 仅复制单 Skill（重要区别）

1. **完整插件模式**（挂载 `skills/` + 视宿主支持挂载 `hooks` / `agents/`）：
   - **Antigravity**：整包放入 `~/.gemini/config/plugins/real/`（生效 `skills/` + 根目录 `hooks.json`；`hooks.json` 默认以插件目录为工作目录，请勿单独拷贝 `hooks.json` 而漏拷 `hooks/pre_tool_guard.py`）。
   - **Claude Code**：`/plugin marketplace add ksk2kk/real` 后 `/plugin install real@real`（生效 `skills/` + `agents/*.md` 只读工具锁 + `hooks/hooks.json`）。
2. **仅复制单 Skill 模式**（零 CLI 依赖、最通用，**仅包含提示词规则与 `skills/real/scripts/`，不含 `PreToolUse` Hook 自动拦截与 `agents/*.md` 工具级只读锁**）：

```bash
git clone https://github.com/ksk2kk/real.git
mkdir -p ~/.agents/skills && cp -R real/skills/real ~/.agents/skills/
```

| 宿主 | 清单 / 机制覆盖 | 验证状态 |
|---|---|---|
| **Antigravity** | `.antigravity-plugin/plugin.json`、`hooks.json`、`skills/real/` | 技能加载与 `hooks.json` 输入输出契约已核对；`agy plugin install` CLI **未在本机实测** |
| **Codex** | `plugin.json`、`.claude-plugin/marketplace.json`、`skills/real/` | `~/.codex/skills/real` 技能挂载已验证；不读取 `agents/*.md` 工具锁，`codex plugin` CLI **未在本机实测** |
| **Claude Code** | `.claude-plugin/*`、`agents/*`、`hooks/hooks.json`、`skills/real/` | 清单、只读 `agents` 与 Hook 子进程单测已覆盖；客户端实装 **待验证** |
| **Cursor / 其他** | `.cursor-plugin/*`（仅声明 `skills`） | 清单路径已校验（无 Hook/Agent 工具锁）；客户端实装 **待验证** |

### 版本锁定与一步回滚

所有正式版本均打有 Git Tag（`v0.1.0`、`v0.2.0`、`v0.3.0`、`v0.3.1`）。升级后如需回退：

```bash
cd real && git checkout v0.3.0
rm -rf ~/.agents/skills/real && cp -R skills/real ~/.agents/skills/real
```
（完整插件模式还需同步回退插件目录，例如 `~/.gemini/config/plugins/real/` 或 Claude Code 插件缓存，以确保 `hooks/` 与 `agents/` 一并回退。）

## 校验、单测与评测

全部纯 Python 标准库、零第三方依赖、离线可跑（Windows 若无 `python3` 别名请改用 `python`）：

```bash
python3 scripts/validate_real.py                    # 校验字符预算、结构章节、链接、只读 agents、hooks、evals、CHANGELOG 与 VERSION
python3 -m unittest discover -s scripts -v          # 运行模块化回归单测
python3 evals/run_evals.py --deterministic          # 运行离线确定性机制评测
python3 evals/run_evals.py --agent-cmd "claude -p"  # 在只读临时沙箱中调用 Agent CLI 跑触发/行为评测
python3 scripts/bump_version.py <major.minor.patch> # 原子更新 VERSION 与全部 plugin.json
```

当前实测数据：`evals/cases.json` 共 **25 条用例**——其中 **5/5 条离线确定性机制评测通过**；其余 **20 条 LLM 触发与行为对抗用例**因打包环境未安装外部 Agent CLI，当前如实输出 `SKIPPED`（传入 `--agent-cmd` 时按结构化断言判分，无自动断言项标 `UNGRADED`，绝不把“进程退出 0”或回显原题冒充 `passed`）。

## 致谢

- 多端插件清单布局与离线校验思路参考自 [lucifertrj/xqcstack](https://github.com/lucifertrj/xqcstack)（MIT）。
- 渐进式披露、极简改动品味、两空间二分、Red-Green 验证与被删行为审计方法论提炼自 [Piebald-AI/claude-code-system-prompts](https://github.com/Piebald-AI/claude-code-system-prompts)（MIT）与 [obra/superpowers](https://github.com/obra/superpowers)（MIT），以原创中文与独立脚本实现。

## License

[MIT](LICENSE)
