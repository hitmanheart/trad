# RFC 0004: MarketEnv→Trader 权重影响（历史方案；当前默认退役）

> 当前状态（2026-07-07）：MarketEnv→Trader policy 默认正式刷新/生效已退役；Team Gate/trader 机会分配以 fair25d offline_eval 权重为准。本文仅保留为历史设计和显式研究参考，不得读成当前正式 guarded apply 方案。

- 结论小结
  - 本 RFC 定义“市场环境（MarketEnv）如何影响 Trader 权重”的历史方案：由历史证据校准并落盘为 SSOT；当前生产默认不再消费该 policy，显式研究 apply 仍必须受证据不足、过期、样本不足或行为门禁保护。
  - 禁止固定 multiplier/拍脑袋映射（例如 0.5+score、或固定 0.9-1.1）：证据不足时自然退化为 multiplier=1.0（不依赖 enabled 开关）。
  - 处理真实市场常见缺口（停牌/缺 bar）：离线评估必须输出真实可用结果（partial_data），并把 data_quality 纳入权重证据的收缩/惩罚，避免虚高。

---

## 1) 背景与问题

- 现象（已观测）
  - 部分 Trader 在 20/60 日窗口无有效指标（cand/eq success=false），但在权重融合中仍可能被抬高，导致组合赚钱能力下降。
- 根因（机制层面）
  - “无证据”被当成“中性证据”（例如 raw=0.5 占位）参与融合，属于隐式硬编码，会放大噪声。
  - MarketEnv 若直接以固定 multiplier 影响权重，会压过离线评估证据，且难以证明对赚钱有益。

---

## 2) 目标（赚钱语义优先）

- 业务目标
  - 在不同市场环境下，Trader 权重能反映其“条件优势”（conditional edge），提升整体收益/回撤表现与稳定性。
- 工程目标
  - 证据可回放：仅依赖本地 SSOT。
  - 不造假：证据不足时不强行给出方向性影响，自动退化到不影响（multiplier=1.0）。
  - 可治理：输出 SSOT（+history），支持审计与回滚（git revert）。

---

## 3) 非目标（本阶段明确不做）

- 不在 UI 提供“开关/启用按钮”（避免运行时 enforce、避免脑裂主线）。
- 不在生产权重中直接引入未经验证的 MarketEnv 固定映射矩阵。
- 不做真人成交回执回填闭环（当前阶段仅 paper/offline 证据闭环）。

---

## 4) SSOT 契约（Contract-First）

- 输入 SSOT
  - 离线评估历史：`runtime_data/trading_plan_offline_eval_history/*_trading_plan_offline_eval.json`
  - MarketEnv 证据：通过本地指数 SSOT 推导（与生产链路一致的 MarketEnv judge）。
- 输出 SSOT
  - 最新：`runtime_data/market_env_trader_weight_policy_last.json`
  - 历史：`runtime_data/market_env_trader_weight_policy_history/{window_end}_{run_id}_market_env_trader_weight_policy.json`
- 输出 schema（最小稳定口径）
  - `status`: ok/no_data/error
  - `generated_at`(UTC), `run_id`
  - `window_end_latest`
  - `policy.by_environment.{env}.multipliers.{trader}`：正数，证据不足应接近 1.0
  - `policy.by_environment.{env}.traders.{trader}.sample_count/evidence_quality_mean/data_quality_mean/confidence`

---

## 5) 算法约束（避免拍脑袋）

- 证据来源必须是历史回放指标（cand vs equal_weight），不得凭空指定正负与幅度。
- multiplier 的偏离幅度必须随证据强度自动收缩：
  - 样本数少、evidence_quality 低、data_quality 低 → confidence 低 → multiplier 自动趋近 1.0。
- 任何“影响生产权重”的生效必须满足：
  - 监控产物连续多周稳定；
  - 通过离线回放对照证明确实提升目标函数（收益/回撤/成本等）。
  - 生产消费侧的样本、新鲜度、clip 与行为门禁全部通过。

---

## 6) 真实市场缺口（停牌/缺 bar）处理

- 离线评估中允许产生 `partial_data`：
  - 过滤窗口内无法按交易日历对齐的 symbol（停牌/缺 bar）；
  - 记录 `universe_drop_ratio` 作为数据质量证据；
  - 权重/校准时使用 data_quality 进行收缩，避免“删掉难交易标的导致虚高”。

---

## 7) 回滚策略

- 默认回滚：`git revert HEAD`（或 revert 对应提交）。
- 回滚的业务语义：恢复到“MarketEnv 不影响权重（multiplier=1.0）”的安全基线，离线评估仍可用。
