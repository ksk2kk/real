# Rust 专项补充细则

仅在 Rust 仓库中按需读取；通用原则见 [../../SKILL.md](../../SKILL.md) 与 [../rules.md](../rules.md)。

- **配置反序列化**：外置配置结构体加 `#[serde(deny_unknown_fields)]`，防止拼错字段名静默退回默认值；不在严格结构体对应 JSON 里塞 `_note` 字段。
- **纯领域层豁免**：无 IO 纯领域 crate 的 `pub const`、`format!` 插值文案模板及编译期类型契约留在代码里，不强拆 JSON。
- **算术与资金安全**：金额用专用强类型（如人民币分 `Fen`），禁裸 `f64`；涉及金额、配额、计费周期的加减乘除一律用 `checked_*` 或显式溢出返回错误。
- **错误处理与 Lint**：生产路径禁 `.unwrap()` / `.expect()`（测试或演示种子可用带说明的辅助函数）；锁内（`RwLock`/`Mutex`）禁做 IO 或跨 `.await` 持锁；提交前跑 `cargo fmt --all`、`cargo clippy --workspace --all-targets`、`cargo test --workspace`，依赖漏洞用 `cargo audit` 检查。
- **SSR 模板（如 `maud`）**：模板层只负责语义 HTML 结构，写操作与计费收口在存储/服务层，不把业务规则散进页面模块。
