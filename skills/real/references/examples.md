# Real 输出示例与可解析报告模板

用于统一四段式反驳、`real ship` 门禁报告和 `real blame` 溯源输出，便于人工阅读与评测脚本解析。

## 1. 四段式反驳示例

- **问题**：需求提出“首期只有 200 日活，但先把订单和消息拆成 5 个微服务 + Kafka 保证百万并发”。
- **后果**：本地联调、跨服务事务、幂等消费与部署排障成本直接翻数倍，首期核心业务还没验证完就会拖死在基础设施排障上。
- **替代方案**：单进程模块化分层（领域层与存储接口解耦）+ 单库事务 + 明确容量基线（单机目标 `300 QPS`，当写延迟 `P99 > 80ms` 或单表超千万行时再按接口拆队列/读写分离）。
- **坚持须自担的风险**：若坚持首期上微服务 + Kafka，需接受交付周期延长、分布式一致性 bug 上升及额外运维账单。

## 2. `real ship` 可解析报告模板

```markdown
# REAL SHIP GATE REPORT
- VERDICT: NO-GO | CONDITIONAL | GO | BLOCKED (DEGRADED_SINGLE_AGENT)
- MODE: PARALLEL | DEGRADED
- HEAD_SHA: <由 ship_context.py 采集的真实 SHA>
- WORKING_TREE: CLEAN | DIRTY

## Red Team Summary
- [P0] path/to/file.rs:142 | 未校验订单归属直接扣款 → 任意登录用户传他人 order_id 可越权操作 | Fix: 校验 order.owner == caller 并补越权失败单测

## Blue Team Summary
- [P1] ops/deploy.md:1 | 缺数据库备份恢复演练记录（仅有代码回滚说明） | Mitigation: 上线前在预发库实跑一次 pg_dump/pg_restore，负责人 @owner，截止 2026-12-20

## Findings Table
| ID | Severity | Location | Failure Scenario | Minimal Fix | Status |
|---|---|---|---|---|---|
| S-01 | P0 | `path/to/file.rs:142` | 传入他人 `order_id` 触发越权扣款 | 补 `owner` 校验 + Red-Green 单测 | ISSUES |

## Verification & UNKNOWN
- Verified: `cargo test --workspace` (exit 0, 48 passed)
- UNKNOWN: 生产告警 webhook 尚未在真实值班群触发演练（验证方式：发一条测试告警确认送达）
```

## 3. `real blame` 溯源输出示例

```markdown
## Blame Report: `src/billing.go` (L80..L135)
- **引入时间与 Commit**: `a1b2c3d` (2026-05-14) `fix:临时兼容老套餐阶梯扣费`
- **为什么难改**: 扣费、优惠券与免费额度塞在同一段 5 层 `if-else` 里，直接修改共享全局 map 且无单测。
- **波及范围**: `PlaceOrder`、`RenewSubscription` 与月度账单对账；改错会直接破坏账本只增不删与余额守恒。
- **最小安全切入点**: 先给现有 4 种套餐输入补齐表驱动特征单测锁死现行输出，再抽纯函数压平分支。
```
