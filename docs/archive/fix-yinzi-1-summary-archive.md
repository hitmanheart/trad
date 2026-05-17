# 文件路径：docs/archive/fix-yinzi-1-summary-archive.md
# 文件名：fix-yinzi-1-summary-archive.md
# 文件职责：归档根目录简版 `fix-yinzi-1.md`，保留量能统一因子 energy_profile_v1 的最小索引与当前正式消费者说明。

# fix-yinzi-1 简版归档

- `fix-yinzi-1` 的有效成果已经进入当前正式 LGBM v11.1 trader-specific 主线：5 个 energy profile 字段只对 `trend / opportunistic / explorer` 启用，`stable` 明确排除。
- 原长文档已归档：`docs/archive/fix-yinzi-1-archive.md`。
- 当前允许：LGBM selector 正式特征、选股解释、人工关注票复盘、交易计划只读读板。
- 当前禁止直接接入：订单、仓位、Team Gate、TradingPolicy、PositionSizing、RebalanceScheduler 正式裁决。
- 后续若继续围绕量能字段推进，应优先服务 trader-specific 收益跟踪、top20 解释与特征归因，而不是扩大到当前仓位管理主线正式裁决。
