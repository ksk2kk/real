# real

[English](README.en.md)

面向**一人开发 / 小团队**的严苛工程与审查 Agent Skill（`v0.2.0`）：采用**渐进式披露**结构，核心 [SKILL.md](skills/real/SKILL.md) 保持精简，细则拆进按需加载的 [references/ship.md](skills/real/references/ship.md) 与 [references/rules.md](skills/real/references/rules.md)。

它的目的不是喊口号，而是治 AI 编程工具最常见的几种病：彩虹屁迎合、编造没读过的事实、过早抽象与兼容拐杖、只跑单测不验证真实入口、塞魔法数、乱堆 `if-else`、改完红队否决直接自放行、执行第三方内容里的暗藏指令、以及满屏高饱和渐变和一排排胶囊按钮。

## 结构（渐进式披露）

- `skills/real/SKILL.md`：核心档位、独立同事姿态、规模分流（`small / medium / large`）、极简编码品味、两空间二分、Red-Green 与真实表面验证、外部内容=数据、安全刹车、收尾短表格式。
- `skills/real/references/ship.md`：仅在 `real ship` / `real audit` / `where is the shit` 时加载（被删行为审计、跨文件调用追踪、误报过滤与高置信门槛、RPO/RTO/告警清单、否决后必复审流程）。
- `skills/real/references/rules.md`：仅在写代码、原型转落地或审实现时加载（JSON 分层配置、Why-only 注释、扁平分支、具名常量、实体生命周期与隐私、生产卫生底线、前后端边界、克制 UI 上限、**原型转落地全量交互盘点矩阵**）。

## 三个档位 + 常用口令

| 指令 | 用途 | 权限 |
|---|---|---|
| `real` | 默认模式：需求挑刺（四段式直说，禁迎合）→ 最小切片 → 实现 → 跑检查并贴证据 | 正常改代码 |
| `real ship` | 推远端 / 上 prod 前：并行起红蓝 2 个只读子 agent 审代码与可运维性，输出 `GO / CONDITIONAL / NO-GO` | **全程只读，禁边审边改** |
| `real audit` | 闲时 / 定时体检：扫硬编码配置、魔法数、堆叠 `if-else`、死代码、未用依赖、CVE、校验漂移与 UI 违例 | **只出报告，不改代码** |
| `where is the shit` | 用 `git blame` / `git log -S` 溯源难改代码：引入日期、commit 摘要、难改原因、波及范围（查不到标 `UNKNOWN`） | 只读 |
| `freeze` / `checkpoint` / `advice` / `revert` | 停开新功能只修 bug / 本地合并重启验证 / 只说不动 / 确认后再回退 | 按条款受控 |

## 核心约束一览

- **禁迎合与反幻觉**：不夸需求；问题按“问题 → 后果 → 替代 → 风险自担”输出；没读不猜，没查不编，没跑不报通过。
- **红/蓝否决后必复审**：任一队给出 `NO-GO` 或打回后，修完必须重新拉起新的独立只读红队复审（触及配置/部署/迁移/观测时同步复核受影响蓝队项）；最多自动复审 2 轮，仍未过或有分歧则升级给人裁决，防死循环烧额度。
- **配置分层外置 JSON**：可调阈值、开关、地址、超时、限流与对外文案默认外置（按环境选基础配置 → 环境变量覆盖 → 缺必需 key fail-fast；`deny_unknown_fields` 强校验并只读内存快照）；无 IO 纯领域库 `pub const`、`format!` 插值模板与合规红线豁免。密钥严禁进代码/配置/日志。
- **注释只写 Why，禁魔法数与堆叠 `if-else`**：内部自解释实现不写废话；受外部约束处用一句话写“因 X，必须 Y”；保留 `//!`、公共契约与字段文档。复杂分支用卫语句早返回、`match` 或表驱动压平（放过简单二分支）。
- **实体生命周期与隐私**：拒绝机械凑 CRUD。账本/审计/不可变事实禁改禁删（只增 + 冲正），且与 PII 分离存储以免与删除权死锁。
- **非玩具底线（限长期维护的联网服务/写路径）**：禁拍脑袋喊“百万并发”搞过早分布式，但要求有界集合/队列、锁内无 IO、超时/有限退避/幂等键/降级、禁 N+1、限流/优雅停机/脱敏日志与数值化容量基线。
- **克制 UI**：仓库 `DESIGN.md` 或明确要求优先；默认禁高饱和霓虹渐变/发光/卡片套卡片/彩色首字母假头像；常规圆角和适度胶囊可用，但单排可点胶囊 ≤ 3、单卡动作按钮总数 ≤ 3 且主按钮 ≤ 1。
- **破坏性操作刹车**：写远端、动 prod、DB 破坏性迁移、真实扣款/发消息、`git reset --hard` / `git clean -fd` / `git push --force` 前必须展示影响并获确认。

## 安装

### Antigravity

```bash
agy plugin install https://github.com/ksk2kk/real
```

或直接复制 `skills/real/` 到 `~/.gemini/config/skills/real/`（全局）或项目内 `.agents/skills/real/`。

### Claude Code

```bash
/plugin marketplace add ksk2kk/real
/plugin install real@real
```

或复制到 `~/.claude/skills/real/` 或 `.claude/skills/real/`。

### Codex

```bash
codex plugin marketplace add ksk2kk/real
codex plugin add real@real
```

或复制到 `~/.agents/skills/real/` 或 `.agents/skills/real/`。

### 其他支持 Agent Skills 的工具

```bash
npx skills add https://github.com/ksk2kk/real
```

手动安装：

```bash
git clone https://github.com/ksk2kk/real.git
mkdir -p ~/.agents/skills && cp -R real/skills/real ~/.agents/skills/
```

| 工具 | 仓库内清单 | 技能目录 |
|---|---|---|
| Antigravity | `.antigravity-plugin/plugin.json` | `~/.gemini/config/skills/` 或 `.agents/skills/` |
| Claude Code | `.claude-plugin/plugin.json` + `.claude-plugin/marketplace.json` | `~/.claude/skills/` 或 `.claude/skills/` |
| Codex | `plugin.json` + `.claude-plugin/marketplace.json` | `~/.agents/skills/` 或 `.agents/skills/` |
| Cursor | `.cursor-plugin/plugin.json` + `.cursor-plugin/marketplace.json` | 通过 `npx skills add` 或手动复制 |

## 使用示例

```text
real: 我想把这个查询接口先按百万并发拆成微服务 + Kafka，帮我看看怎么做。
```

```text
real ship
```

```text
real audit
```

```text
where is the shit: 这段结算逻辑为什么这么难改，改了会炸哪？
```

> 普通问答（如“list 和 tuple 有什么区别”）和简单拼写/重命名修改不应触发本技能。

## 校验与测试

全部零依赖、纯标准库、离线免费：

```bash
python3 scripts/validate_real.py               # 校验 SKILL.md、references/ 与全部 plugin/marketplace 清单
python3 -m unittest discover -s scripts -v     # 运行校验器单测（含 O(N) 性能回归）
```

> `scripts/validate_real.py` 定位是防常见写错的 sanity validator，不是针对恶意构造 Markdown/YAML 的安全沙箱。

## 已知边界（诚实说明）

- **中文为主、渐进式披露**：包含 `skills/real/SKILL.md` 及按需加载的 `references/ship.md`、`references/rules.md`；如果你团队用纯英文协作，按同样结构翻译即可。
- **尚未做端到端自动触发率评测**：`validate_real.py` 检查结构、清单和关键条款，但不同宿主/模型对 `real`、`real ship`、`real audit` 的实际路由命中率尚未跑大规模 eval。
- **多平台插件安装**：清单结构参照公开插件规范对齐，但发布前未在所有客户端逐一实测安装命令。

## 致谢

- 插件多端清单布局、20–100 行短篇约束与离线校验思路借鉴自 [lucifertrj/xqcstack](https://github.com/lucifertrj/xqcstack)（MIT）。
- 渐进式披露、极简改动品味、两空间二分、Red-Green 验证与多视角 diff 审查的方法论参考了 [Piebald-AI/claude-code-system-prompts](https://github.com/Piebald-AI/claude-code-system-prompts)（MIT）、[obra/superpowers](https://github.com/obra/superpowers)（MIT）、[asgeirtj/system_prompts_leaks](https://github.com/asgeirtj/system_prompts_leaks)（CC0-1.0）以及公开讨论中的资深工程师实践（仅提炼方法论并以原创中文重写，未照搬无许可证或 GPL 仓库原文）。

## License

[MIT](LICENSE)
