# Trade Gate Governance

## 0. 结论小结

- TradeGate 当前正式语义是：
  - 先输出可回放的门禁事实
  - 再用离线对照证据决定是否推进到 governed / enforce
- 它不是“立刻阻断交易”的默认硬门。

## 1. 当前职责边界

- TradeGate 只负责输出门禁决策事实：
  - `trade_enabled`
  - `decision`
  - `reason`
  - `evidence`
  - `gate_version_id`
- 不负责替代：
  - Planner 风控
  - 数据门禁
  - 策略内部 guard

## 2. 当前推进纪律

- 先 facts-only
- 再 preview / governed artifacts
- 最后才允许考虑 enforce
- 全程必须：
  - 可回放
  - 可审计
  - 可回退

## 3. 离线对照硬约束

- 当前 compare/recommendation 口径要求候选方案至少满足：
  - `mdd_improve >= 0.03`
  - `return_not_worse_than -0.03`

人话：
- 最大回撤至少改善 3 个百分点
- 收益最多允许比基线差 3 个百分点

## 4. 产物与证据

- `runtime_data/trade_gate_*`
- `runtime_data/trade_gate_offline_compare_last.json`
- 历史产物必须可用于回放和人工复核

## 5. 历史来路

- 本文由历史阶段的 TradeGate 治理文档压缩迁移而来。
- 历史阶段实现/争论/阻塞细节不再保留为当前入口。
