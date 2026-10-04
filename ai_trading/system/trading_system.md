# trad AI Trading System

文件路径：`ai_trading/system/trading_system.md`

文件职责：保存 trad A 轨经前瞻证据验证的 AI 交易规则；它是规则唯一 SSOT，不保存每日事实、账户状态或另一个项目的规则。

## Use boundary

- 每日 `trading-decision` 只应用状态为 `trial` 或 `active` 且适用条件完整匹配的规则。
- `performance-retro` 只能提出修订候选，不能自动修改本文件。
- 规则只作用于隔离的 A 轨 AI 业务线；A 轨是独立、连续、可执行的 AI 模拟业务账户线，但当前不接管正式 F 轨的 registry、资金主链或裁决。正式 F 轨、selector、RL、Team Gate、订单和账户均不消费本文件。A 轨有独立账户、持仓、成交和 UI 业务流程；`research_only` 仅作为兼容字段表示“不得接管正式 F 轨”，不是“静态研究材料”。
- AI 业务线的独立机会研究 skill 可以跳出 selector 候选池发现机会并形成纸面动作，但它不是新的业务 lane，也不直接消费或修改本文件；只有经过反例复核、前瞻证据和人工审核的候选，才能进入本文件生命周期或受控纳入 A 轨。
- 分析方法写在 skill，持续有效的交易规则写在本文件，同一语义不得维护两份。

## Rule lifecycle

`candidate -> trial -> active -> degraded -> retired`

- `candidate`：有可复核线索，但成熟前瞻样本不足，不进入每日决策。
- `trial`：有同口径前瞻支持，只允许在声明的 trader 和市场状态中使用。
- `active`：跨多个成熟窗口仍有净收益或风险改善，且代价可接受。
- `degraded`：近期证据与原假设冲突，暂停使用并等待复核。
- `retired`：失效、重复或收益不抵维护成本；保留最小退役原因，不再应用。

## Admission contract

每条规则必须只有一个明确职责，并记录：

| Field | Required meaning |
|---|---|
| `rule_id` / `version` | 稳定身份和递增版本 |
| `status` | 生命周期状态 |
| `traders` / `market_regimes` | 适用席位与市场状态 |
| `trigger` | 可由当时可得事实判断的触发条件 |
| `allowed_action` / `prohibited_action` | 对目标仓位允许或禁止的影响 |
| `invalidation` | 何时不应用或降级 |
| `evidence` | 成熟窗口、request 身份、A-F 账户结果、A-R 动作归因和样本范围 |
| `trade_off` | 收益、回撤、换手、暴露或 fallback 的代价 |
| `rollback` | 恢复上一版本的方法 |

## Active rule ledger

截至 2026-09-30，当前 A/F 前瞻读板仍只有 3 个有效 outcome 日，状态为 `collecting`；没有达到上述准入要求的 `candidate`、`trial` 或 `active` 规则。每日决策继续依据冻结事实、skill 方法和现有确定性约束；不得用“常识”补写固定持有期、硬阈值或风格偏好。

## Candidate ledger

暂无。候选必须由 `performance-retro` 基于成熟的 F/A 前瞻账户结果与 R RAW 动作归因提出，并经人工审核后写入。
