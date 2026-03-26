# fix-jiaoyi-1（RL 交易能力设计缺口｜记录问题 + 路线图｜不入 git）

> 本文档目标（贴近炒股赚钱）：把 RL 从“几乎不交易/学不会买卖”推进到“能在真实市场规则下学会选股、组合、仓位、止盈止损，并长期稳定赚钱”。
>
> 约束：
> - `DESIGN.md` 优先；先证据后改动；训练/评估口径统一；不为通过测试扭曲真实业务语义。
> - `trad-old-backup/` 仅做旧设计参考，**不允许**与本项目产生任何数据交互/依赖（只读借鉴思想）。

---

## 0) 现状事实（facts-only，避免脑裂）

- 当前 RL 训练入口（SSOT）：
  - 调度：`config/training_schedule.json`（weekly + 4 trader）
  - 执行：`tools/run_rl_training_from_schedule.py`
  - 运行时：`zservices/training/rl_training_runtime.py`
  - 交易环境：`strategies/ai_traders/trader_stable.py::TradingEnv`

- 动作空间（当前能力边界）：
  - RL 动作：`HOLD/BUY/SELL`（Discrete(3)）
  - 当前训练 **不直接学习**：
    - “从股票池里挑哪只买”（选股）
    - “同一天多只股票怎么分配仓位”（组合/资金分配）
    - “风险预算/最大仓位如何动态调整”（更多由风控/环境参数控制）

- 动态风控（RiskManager）现状：
  - `strategies/risk/risk_manager.py` 明确：不启用 ML 风控优化器（optimizer=None），主要是规则 + paper-only 覆盖（paper-only：人话=只允许在模拟盘改的参数覆盖）。
  - `TradingEnv` 内会周期性回灌表现并刷新 `risk_params`（训练早期可能把预算越缩越小，导致“强烈压制交易”）。

- 训练期“几乎不交易”的证据路径（必须保留，后续用于验收）：
  - `runtime_data/training_runs/<run_id>/manifest.json`
  - 关键字段：`metrics.eval.action_diagnostics`（含 HOLD/BUY/SELL 占比与“成交/拦截原因”诊断）

---

## 1) 发现的问题（业务后果要说清）

- P0：训练期交易被强烈压制（接近无交易）
  - 后果：模型学不到“怎么买/何时买”，训练成本很高但赚钱能力提升很小；容易出现收益全 0、或 Sharpe 等指标无意义。
  - 验证：`manifest.json::metrics.eval.action_diagnostics.action_rates.buy` 接近 0；并且 `trade_execution.buy.block_reasons` 显示大量被拦截原因（例如 max_position/no_cash 等）或模型根本不尝试 BUY。

- P1：能力缺口——“多股票池 → 组合/仓位分配”未覆盖
  - 后果：即使单票学会买卖，也可能无法迁移到生产“多标的 + 资金分配”的真实赚钱场景。
  - 验证：当前 env 一次 episode 只交易一只 symbol，策略层没有“同时持多只”的组合决策动作。

- P2：风控“简单规则”缺少自适应能力（不是自进化）
  - 后果：生产环境可能出现过度不交易（风控把一切压掉），或在市场变化时无法自动变合理。
  - 验证：RiskManager 没有学习器；主要依赖阈值规则 + 人工 overrides。

---

## 2) 推荐路线图（稳妥、长期、可验收）

> 状态标记约定（防断电/换窗口脑裂）：
> - ✅ 已落地：代码/证据路径已存在，可复验
> - ⬜ 未落地：仅设计/路线图，后续需单独立项实现

### Phase 1（最小入侵，先让 RL “敢交易”）

- 目标：
  - 保留真实市场硬规则（资金、T+1、滑点/手续费等如果已在统一引擎里实现则继续保持），但训练阶段冻结“动态风控缩放”，避免把探索压死。
- 已落地 / 执行方式（以代码事实为准）：
  - 训练 meta 增加 `disable_dynamic_risk_scaling=true`（训练域冻结动态缩放；生产不变）
  - manifest 增加 `trade_execution` 诊断（BUY/SELL 的尝试/成交/拦截原因 TopK）
- 验收（必须可执行）：
  - BUY rate > 0（不要求很高，但不能为 0）
  - `trade_execution.buy.executed` > 0（不是“尝试买但全部被拒”）
  - 训练收益指标不再全 0（profitability_mean / win_rate_mean 至少有波动）

- 状态：✅（已落地；证据路径见「0) 现状事实」与 README 的 RL 段落）

### Phase 2（对齐真实业务：股票池驱动的训练分布）

- 目标：
  - 不改动作空间前提下，让训练 sample 的 symbol 分布更贴近生产“候选池/交易员风格”。
- 做法（不引入适配器技术债务）：
  - 以 `candidate_symbols_by_trader.json`（或未来统一的 stock_pool SSOT）为训练采样来源
  - 训练窗口与评估窗口保持同一口径（同一 backtest engine + 同一成本规则）
- 验收：
  - 不同 trader_type 的训练/评估 symbol hash 有记录，可复现
  - 训练效果对近期窗口（例如 20~60 交易日）能产生可观测提升

- 状态：⬜（未落地；建议在“多股组合训练”方案确定前先只做 sampling/口径落盘，不扩张动作空间）

### Phase 3（长期目标：组合级能力）

- 本阶段已迁移到独立方案文档：`fix-RL-1.md`（避免多文档重复/矛盾）。
- 本文档仅保留“单票 RL 训练闭环 + 采样分布对齐”的范围，防止跨层大改导致脑裂。

---

## 3) 训练对象建议（训练股票范围 / 时间范围 / 频率 / 奖励）

- 股票范围（建议）：
  - 基线：按 trader_type 的候选池（“推送股票池”）采样，避免训练在无关标的上浪费算力
  - 质量控制：剔除数据缺失/停牌过多/异常波动标的（以统一数据质量门禁为准）

- 时间范围与频率（借鉴“长期 + 短期”双周期）
  - 可借鉴 `trad-old-backup/README-old.md` 的理念（只借鉴思想，不依赖代码/数据）：
    - 长期训练（3-5 年）：学“相对稳定的市场规律”，提高泛化与稳健
    - 短期训练（5-20 个交易日，每周学习）：快速适应近期市场风格
  - 对应到当前实现（可落地）：
    - `window_days`（例如 365/720/1200）作为长期/中期旋钮
    - `weekly` schedule 做短期微调（as_of_date 滚动到最新快照交易日）

- 多重奖励（reward）建议（先记录为设计项，避免立即改语义）
  - 必须对齐“成本后收益”（否则会学到无法实盘执行的假收益）
  - 建议拆分并落盘：
    - 赚钱：成本后收益、回撤惩罚、波动惩罚
    - 行为：交易活性（避免全 HOLD）、换手惩罚（避免刷交易量）
    - 风险：仓位暴露惩罚、尾部风险（CVaR 等）
  - 验收：reward 分解项在 manifest 里可见，便于定位“为什么学成不交易/为什么学成乱交易”

---

## 4) 下一步需要补齐的“长期设计契约”（只列要点，便于后续开工）

- 训练/评估统一口径（SSOT）：
  - 统一撮合、成本、滑点、T+1、最小交易单位等规则
  - 统一绩效指标口径（收益/Sharpe/回撤/胜率/交易次数）

- Gate（门禁，人话=过关标准）建议：
  - Gate-Trade-1：必须有成交（不是只输出 BUY 动作但全部被拒）
  - Gate-Trade-2：换手/交易次数不允许异常（防刷单）
  - Gate-Trade-3：成本后收益为正 + 回撤不爆

- 回滚与灰度：
  - 训练失败/异常必须自动回退（不影响生产链路）
  - 晋升必须走 paper-only → evidence → gate → promote 的证据链
