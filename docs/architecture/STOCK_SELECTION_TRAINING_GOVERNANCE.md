# Stock Selection Training Governance

## 0. 结论小结

- 本文档定义选股训练与评估链里仍然需要长期保留的关键训练口径。
- 重点不是重放历史实验，而是固定今天仍要遵守的几条规则：
  - 训练只读本地 SSOT
  - 标签与切分必须显式留痕
  - 时间切分必须防 lookahead

## 1. 数据与标签边界

- 数据源：本地 SSOT
- 标签主口径：
  - 开盘到开盘的 forward return 语义
  - 允许 trader 分 horizon
  - manifest 中必须显式记录 `label_version`

## 2. K7 时间切分规则

- 当前历史长窗训练/验证/测试推荐切分为：
  - Train：`2022-11 ~ 2024-10`
  - Val：`2024-11 ~ 2025-10`
  - Test：`2025-11 ~ 2026-02`
- 如果本地数据末端变化：
  - 可以按可用末端自动对齐
  - 但必须继续保持 **Train / Val / Test 顺序分段**

## 3. Purged / Embargo 原则

- 近似 embargo 可以按：
  - `entry_delay_days + horizon_days`
- 更严格场景下：
  - 训练/验证/Test 间应保持 purged split / embargo 思想
  - 避免未来窗口信息泄露到前序训练样本

## 4. 候选池与 universe 规则

- 生产选股调度只能通过：
  - `StockPoolManager -> UnifiedSymbolService -> StockSelectionService`
- 不得在调度器里手写 symbol 列表
- 训练侧若要覆盖 universe：
  - 必须通过上游配置或 contract 显式传入

## 5. 评估与留痕

- 必须包含等权候选池基线
- 可选包含沪深 300 等市场基线
- manifest 至少应记录：
  - feature_set_version
  - label_version
  - split 规则
  - group_count

## 6. 历史来路

- 本文由历史阶段的选股训练治理文档压缩迁移而来。
- 若只需查历史阶段背景，统一查看：
  - [stock_selection_training_history_archive.md](/G:/gp/trad/docs/archive/stock_selection_training_history_archive.md)
