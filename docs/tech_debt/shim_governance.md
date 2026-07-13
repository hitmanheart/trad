# Shim / Legacy 治理专题索引

## 文件职责

- 文件路径：`docs/tech_debt/shim_governance.md`
- 文件名：`shim_governance.md`
- 文件职责：记录兼容 shim、legacy 命中项、零消费者删除、保留冻结项和防回流护栏的当前治理口径。

## 结论小结

- `shim` 只允许作为薄兼容层：纯 re-export、纯转发、无业务实现。
- 零消费者 shim 可以删除，但删除前必须确认 Git 跟踪状态、生产消费者、测试消费者、文档引用、替代入口、验证命令和回滚方式。
- 仍承载正式 implementation 的 legacy-compatible 文件不能误删，必须先迁实现或迁消费者。

## SSOT 与验证入口

- 扫描器：`tools/checks/track_debt_code.py`
- 运行态导入面审计：`runtime_data/import_surface_audit_last.json`
- 关键词扫描：`runtime_data/legacy_keyword_scan_last.json`
- 完整历史归档：`docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`
- 主技术债入口：`docs/tech_debt_governance.md`

## 当前三分类

### 已退役兼容薄 shim

- `zinfra.persistence.structures` 对 `OrderSide / Signal / OrderRequest` 的 re-export 已退役；正式消费者统一改用 `share/contracts/trading_signal_contracts.py`，由 `tests/unit/share/contracts/test_trading_signal_contracts.py` 防回流。
- 后续如新增兼容面，必须满足：
  - 只包含 docstring、import、`__all__` 或纯 re-export；
  - 不定义业务函数、类、常量计算或写盘逻辑；
  - 有明确迁移期限或消费者说明。

### 已删除 shim

- `zinfra/exceptions.py`：Git 跟踪、仓内生产/测试消费者及用户确认的外部消费者均为零；唯一替代入口为 `share.exceptions.core_exceptions`。由 `tests/unit/share/test_exception_ssot.py` 禁止文件与旧导入回流；回滚只需恢复该文件、该测试和本记录。
- `zcore/kernel/exceptions.py`：Git 跟踪、仓内生产/测试消费者及用户确认的外部消费者均为零；唯一替代入口为 `share.exceptions.core_exceptions`。由 `tests/unit/share/test_exception_ssot.py` 禁止文件与旧导入回流；回滚只需恢复该文件、该测试和本记录。
- `zservices/preflight/*_index_service.py` 相关顶层兼容 shim。
- `zservices/preflight/data_update_scheduler_preflight.py`。
- `zservices/trading/replay_tool_index_service.py`。
- `zservices/data/trad_data_asset_index_service.py`。
- 其他已删除对象、消费者复核和验证命令见完整历史归档的 `index shim 三分类验收快照`。

### 待迁移 / 不得误删 implementation

- 2026-06-21 复扫 `compat_shim_surface_report` 命中 3 个候选，均不得删除：
  - `zui.pages.trading_plan_page`：命中 delegation shim 注释，但仍有生产/UI/测试消费者，且文件承载页面实现与迁移期稳定 import surface。
  - `share.interfaces.i_cache_manager`：命中 shim 字样属于接口迁移说明，仍被 zinfra/web performance 等正式接口消费，不是可删 shim。
  - `zservices.preflight.import_surface_audit_service`：命中 migrate shims 审计说明，仍被 scheduler offline eval 审计链消费，是只读治理服务，不是薄 shim。
- 历史关键词命中里存在多个“命中 legacy 但仍服务正式主链”的对象，例如 GapAnalysis mixin、RL runtime metadata、model artifact utils、UI 组件 legacy render 兼容等。
- 这些对象必须按消费者和业务语义判断，不能按关键词删除。

## 删除前检查

- 是否 Git 跟踪文件。
- 是否有生产导入。
- 是否有测试导入。
- 是否有 README / PROJECT_CONTRACTS / docs 引用。
- 替代 canonical 入口是否存在。
- 删除后是否有防回流测试。
- 回滚是否只需恢复文件和测试，不涉及数据或产物回滚。

## 防回流护栏

- 已删除 shim 应进入 retired-shim AST guard。
- 保留 shim 应进入 thin-shim AST guard。
- 新生产/UI/tools 消费者不得重新导入旧 shim。
- runtime 导入审计应继续保持只读事实来源，不接入交易、训练、资金、订单、仓位主链。

## 业务不受影响边界

- 删除 shim 只允许发生在消费者为零且替代入口明确时。
- 保留旧导出面时必须保持导入兼容，避免正式消费者断裂。
- 不得为了清债改变正式交易、训练、调度、数据写入、模型产物或 schema 语义。

## 后续建议

- 继续按“三分类”治理，不按文件名批量删除。
- 优先处理零消费者纯 shim；implementation 类对象先冻结并补消费者说明。
