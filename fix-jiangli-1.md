文件路径：fix-jiangli-1.md
文件名：fix-jiangli-1.md
文件职责：RL 训练奖励函数（人话：训练时“怎么打分”）的业务目标、设计方案、风险与验收口径（仅文档；待确认后再实施代码）

# fix-jiangli-1（RL 训练奖励函数：更贴近真实炒股赚钱）

## 结论小结（先给你可决策的版本）

- 我们想做什么（目标）：把 RL 训练的“打分方式”从当前偏向“少波动就高分”的设计，改成更贴近“赚到钱”的目标函数，让模型自然产生买入/持有/卖出的动力，而不是学成几乎全 HOLD（不交易）。
- 为什么要做（贴近炒股赚钱）：不交易=没有赚钱机会；奖励函数如果把“波动”当成主要扣分项，RL 会学到“别动最安全”，训练再久也不赚钱。
- 做完如何判断有没有用（验收）：formal RL 4-trader batch 的每个 `manifest.json` 必须满足：
  - `metrics.eval.action_diagnostics.action_rates.buy > 0` 且 `metrics.eval.action_diagnostics.trade_execution.buy.executed > 0`
  - `metrics.eval.profitability_mean` 不再长期为 0（至少部分 trader 出现正/负波动并能成交）
  - Gate（门禁，人话：最低合格线）若仍不通过，必须给出“因奖励设计导致/因环境约束导致”的可复现证据（同 run_id 可重复）。

## Step 1 需求理解（业务目标 / 影响模块 / 输入输出 / 长期演化）

- 业务目标（赚钱角度）
  - 训练出来的 4 类 trader（stable/trend/opportunistic/explorer）在“真实市场规则”（资金约束、手续费、滑点、T+1 等）下，能形成可交易、可回测、可迭代的策略，不是“训练完成但几乎不交易”。
  - 奖励函数优先对齐长期赚钱能力：收益 > 风险（回撤/波动）> 交易成本 > 交易频率（非强制）。

- 当前痛点（facts-only）
  - 曾出现过 “buy_rate=0/几乎全 HOLD”（即使 warm-start teacher 已加载成功），根因与 step 奖励把“低波动”当高分强相关。
  - 当前已通过 Phase 0（A1=log_return + 轻量成本/无效动作惩罚 + action_diagnostics）显著改善：`buy_rate>0` 且 `executed_buy>0` 已能稳定出现；但仍需要用证据门禁与数据口径说明，避免把“近似口径/小样本噪声”误当成可晋升结论。
  - 当前 step 奖励核心是 `daily_return / (volatility + 1e-6)`（人话：类似简化 Sharpe），会天然惩罚波动，容易诱导 RL 选择“不交易最安全”。

- 已存在能力（利旧清单；来自 `111.txt` 的校对点；本方案必须“打通已有能力”，禁止从零重造）
  - 契约化奖励函数体系（多维分量：Sharpe/回撤/胜率/盈利能力/总收益等）
    - 文件：`zcore/evaluation/reward_functions.py`
    - 现状：已实现多维奖励分量的契约化计算（更适合做“评估/分解/诊断证据”，不强制要求直接当 step reward）
    - 本方案的“利旧边界”（冻结，防误解）
      - Phase 0：不把该体系直接塞进 `TradingEnv.step()` 作为逐步奖励（step reward），避免再次诱导“全 HOLD 最优”或引入训练不稳定
      - Phase 1+：复用其“分量化指标”用于诊断/证据链/Gate（门禁）解释（例如：为什么交易频繁但收益差、为什么回撤过大）
  - 训练域统一评估入口（统一评估器）
    - 文件：`strategies/ai_traders/unified_training_evaluator.py`
    - 现状：可从 daily_returns/portfolio_history/trade_history 计算 PerformanceMetrics；并明确“禁止伪造数据”
    - 补充澄清（防脑裂）：历史上该文件内部曾有一个 `_SimpleRewardMechanism`（兼容/适配用），它不是 `zcore/evaluation/reward_functions.py` 那套契约化体系；两者不要混用/互相替代
    - 技术债说明（你提出的疑虑属实）
      - ✅ 已完成：`_SimpleRewardMechanism` 已删除（避免误导与脑裂）
      - 本方案的长期标准化方向（冻结为路线，不在 Phase 0 强行大改）
        - 把“奖励分量/指标分解”的 SSOT 统一到 `share.contracts` 的契约之上（接口一致、落盘一致）
        - `UnifiedTrainingEvaluator` 只做“路由/格式化/事实合并”，不再内置自己的奖励实现
        - 迁移策略（你已要求“必须明确删除”）：先标注 deprecated（人话：将废弃）+ 禁止新调用；等 Phase 0 稳定后，删除 `_SimpleRewardMechanism` 及其相关调用点，确保项目代码干净简洁、无歧义
  - 更高保真的撮合/费用模型（真实交易口径的一部分）
    - 文件：`zcore/execution/paper_trading.py`、`zcore/execution/realistic_fee_model.py`
    - 现状：已存在 RealisticFeeModel；但 RL 的 TradingEnv 目前不走该执行核心（口径不一致风险需在 Backlog 处理）

- 影响模块（预计只动训练域，不改生产交易语义）
  - `strategies/ai_traders/trader_stable.py`：`TradingEnv.step()` 的 reward 计算（训练主影响点）。
  - `zservices/training/rl_training_runtime.py`：训练运行时的 metadata/manifest 落盘（用于可追溯，不改变交易语义）。
  - `config/training_schedule.json`：可选，仅用于“每类 trader 的 reward 配置参数”落到 SSOT（Single Source of Truth，单一事实来源/正式配置）。

- 输入 / 输出（契约级）
  - 输入：OHLCV（`raw/stock/stock_daily/symbol/*_stock_daily.csv`）、训练窗口 `window_days`、训练参数（timesteps、symbols 等）、reward 配置（本文件拟新增）。
  - 输出（SSOT）：`runtime_data/training_runs/<run_id>/manifest.json`（记录 reward 配置/生效值/训练结果与诊断）。

- 与系统长期演化的关系
  - 本次先解决“RL 训练不交易”的 P0，确保 RL 链路可用。
  - 不在本次引入“多资产组合同时交易”的新环境（那是更大改造，另文档/另 Gate）。

## Step 2 方案对比（推荐方案 + 备选方案；收益/风险/代价）

### 推荐方案 A（最省心：收益主导的 step 奖励 + 轻量成本惩罚）

- 核心思路（人话）
  - 训练每一步的打分，直接用“账户净值增长”作为主信号：赚就加分，亏就扣分。
  - 同时把手续费/滑点等交易成本作为自然惩罚项（避免“乱交易刷分”）。
  - 风险控制（回撤/波动）不做成 step 主项（否则又回到“不动最安全”），仅在评估/Gate 里看（Sharpe/MDD 等）。

- 形式（建议）
  - `reward = log(portfolio_value_t / portfolio_value_{t-1})`
  - `reward -= turnover_penalty_coef * turnover`（turnover 人话：换手/交易频率的成本 proxy）
  - `reward -= invalid_action_penalty`（人话：点了买/卖但被规则拦截没成交的“无效动作”，用很小的惩罚引导别做无意义撞墙；当前实现口径=attempted 且未 executed 的 BUY/SELL）
  - 诊断与证据链（必须同时落盘，防“改了但不知道为什么有效/无效”）
    - 复用现有 action_diagnostics（action_rates + trade_execution.block_reasons）
    - Phase 1 起把契约化奖励分量（来自 `reward_functions.py`）作为“诊断输出/门禁证据”，而不是把它们硬塞进 step reward 里导致再次“全 HOLD 最优”

- 对 4 类 trader 是否需要不同 reward？
  - 建议“同一套结构 + 不同系数”，而不是 4 套完全不同函数（避免脑裂与维护复杂度）。
  - 默认共用系数；仅当某类 trader 明确需要（例如 stable 更厌恶回撤、opportunistic 更厌恶持仓过久）再做 override。

- 直接收益（贴近赚钱）
  - 让 RL 从根上有动力去寻找“能产生正收益的买入/持有/卖出序列”，而不是靠“少波动”得高分。

- 风险（短期/长期）
  - 短期：可能出现“交易更频繁/波动更大”，需要用成本惩罚与 Gate 约束住。
  - 长期：如果成本/无效动作惩罚设计不当，可能学成“高频但不赚钱”或“为了避罚又回到 HOLD”。

### 备选方案 B（更强但更复杂：多组件奖励 + trader 风格显式化）

- 核心思路
  - reward 由多组件构成：短期收益/中期回撤/仓位风险/交易成本/持仓时间等，按 trader_type 不同权重。
  - 例如：
    - stable：更强 drawdown penalty + 更强 turnover penalty
    - trend：更高对趋势持仓收益的权重，较弱 turnover penalty
    - opportunistic：更强短周期收益（1-5 天）权重，较强持仓时间惩罚
    - explorer：更强探索（entropy）激励，但需要额外防“乱动”

- 收益/代价
  - 收益：更贴近“不同风格 trader”业务含义。
  - 代价：参数更多、调参空间更大；更容易脑裂（同一指标变动难解释），需要更严格 SSOT 与实验记录。

### 决策建议（军师）

- 我支持方案 A 先落地：它是“把方向纠正为赚钱”的最小复杂度改动。
- 方案 B 作为 backlog：等 A 证明“能交易且能赚钱”后，再把风格差异做精细化，否则很容易在复杂参数里迷失。

## 2.x 分阶段落地路线（你已确认必须写进方案里）

- Phase 0：统一奖励结构跑通并验证“不塌缩”（✅已完成）
  - 我们想做什么（目标）：先用 1 套 reward 结构让 4 类 trader 都能产生有效交易（buy_rate>0 且 executed_buy>0），并且收益/回撤等评估指标有波动（不再全 0）。
  - 为什么要做（贴近炒股赚钱）：先确保“能交易且能赚钱的学习信号存在”，否则后面的“风格差异化”只是在空转上加复杂度。
  - 做完如何判断有没有用（验收）：见本文顶部 Gate；此外必须把 reward_mode 与参数 effective 值写进 manifest 便于复现。
  - 冻结训练窗口（你已确认）
    - window_days：统一使用近 2 年（`730` 天），4 个 trader 保持一致口径（避免“窗口不同导致对比失真/脑裂”）。
    - 预期收益（贴近赚钱）：更容易学到跨行情更稳的赚钱规律，减少“只适配最近几个月风格”的偶然性。
    - 重要副作用（必须监控，不是坏事但会影响风格）
      - 当前 env 为“每个 episode 只交易 1 只股票”（`_MultiSymbolTradingEnv`），窗口变长会导致单 episode 更长；
      - 在总 timesteps 固定时，episode 数可能下降，换股频率降低，可能影响“泛化/多标的覆盖”；
      - 验收时必须额外观察：是否出现“只在少数股票上有效、整体泛化变差”的迹象（后续可考虑加 episode 最大步数上限，但不作为本次默认项）。
  - 冻结决策（军师 + 你已同意）
    - 主奖励项选择：A1（`log_return`）而非 A2（`daily_return`）
    - `log_return` 定义（人话：更贴近复利）
      - `log_return = log(max(portfolio_value_t, eps) / max(portfolio_value_{t-1}, eps))`
      - 说明：这里的 `eps` 只是数值安全护栏（防 NaN/inf），不是“限制亏钱/强制不亏”。
    - 为什么不选 A2 做默认
      - A1 与 A2 在日收益较小时几乎等价（`log(1+r)≈r`），但 A1 对极端亏损更敏感，更贴近“避免爆仓/避免一次大亏毁掉长期收益”的真实炒股常识。
    - opportunistic（机会型）是否更适合 A2？
      - 结论：不建议仅靠 A2/A1 来定义“机会型风格”。
      - 原因：机会型更本质的差异来自“更短的有效持仓周期/更强短期偏好/更强探索”，这些更适合通过
        - Phase 2 的系数（例如 `hold_time_penalty_coef`）以及
        - 训练算法/超参（例如 `gamma` 更偏短期、`ent_coef` 更鼓励探索）
        来实现，而不是把主奖励项换成 A2。
      - 约束（你已确认，防误触真实炒股语义）
        - 禁止把 opportunistic 的持仓“强行拉短”做成硬规则；
        - 若使用 `hold_time_penalty_coef`，只能是“软偏好”（soft preference），且惩罚必须弱到不压过真实盈利（例如持有 2 周后仍可因趋势继续赚钱而拿住）。
  - Phase 0 额外诊断（来自 `111.txt` 的有效建议；用于避免误判根因）
    - 在改 reward 前后，都要检查 BUY 的“拦截路径”
      - 是模型根本不输出 BUY？
      - 还是 BUY 被 no_cash/max_position_size 等路径挡住？
    - 验收证据（facts-only）：`manifest.json::metrics.eval.action_diagnostics.trade_execution.buy` 的 attempts/executed/blocked + block_reasons
- Phase 0 实施状态（2026-02-28）
    - ✅ 已完成：`TradingEnv.step()` 支持 `reward_mode=log_return`（A1）+ `turnover_penalty_coef` + `invalid_action_penalty`（口径=attempted 且未 executed 的 BUY/SELL）
    - ✅ 已完成：`state_standardization_mode=window`（anti-peek 友好）已贯通 warm-start dataset 与训练 env，并落盘到 `manifest.metadata.*_effective`
    - ✅ 已完成：anti_peek 单测已新增并在容器内通过（只改“未来部分”数据不影响当前 `_get_state()`）
    - ✅ 已验证（smoke）
      - 单 trader：`2026-02-28` stable smoke 已出现 `buy_rate>0` 且 `executed_buy>0`
        - 证据：`runtime_data/tmp/rl_training_batch/6ad64015f953.json`
      - 4-trader：`2026-02-28` smoke batch 4 个 trader 均 `buy_rate>0` 且 `executed_buy>0`（explorer 在 smoke 下 profitability 轻微为负属可接受噪声）
        - 证据：`runtime_data/tmp/rl_training_batch/d24e45267cd7.json`
    - ✅ 已验收（formal，4-trader）
      - 第 1 次 formal batch（4 个 trader 全部 `buy_rate>0` 且 `executed_buy>0`，且 `hold_collapse_suspected=false`）
        - 证据：`runtime_data/tmp/rl_training_batch/184753f55775.json`
        - run_id（便于复现/追溯）
          - stable：`rl_stable_20260228_214416_10`
          - trend：`rl_trend_20260228_214721_10`
          - opportunistic：`rl_opportunistic_20260228_215017_10`
          - explorer：`rl_explorer_20260228_215551_10`
      - 第 2 次 formal batch（连续 2 次 formal 复验稳定：同口径/同 seed 下结果一致属于“可复现”，不是异常）
        - 证据：`runtime_data/tmp/rl_training_batch/387da1209091.json`
        - run_id（便于复现/追溯）
          - stable：`rl_stable_20260228_223559_10`
          - trend：`rl_trend_20260228_223903_10`
          - opportunistic：`rl_opportunistic_20260228_224200_10`
          - explorer：`rl_explorer_20260228_224749_10`
      - 第 3 次 formal batch（2026-03-01；4-trader；evidence_gate 通过；板块成分 fallback 未触发）
        - 证据：`runtime_data/tmp/rl_training_batch/454f550648cc.json`
        - run_id（便于复现/追溯）
          - stable：`rl_stable_20260301_185052_145`
          - trend：`rl_trend_20260301_185447_145`
          - opportunistic：`rl_opportunistic_20260301_185836_145`
          - explorer：`rl_explorer_20260301_190458_145`

- Phase 1：同质化检测 Gate（门禁，人话：触发差异化的条件；✅已完成）
  - 我们想做什么（目标）：把“是否同质化”变成可量化指标，而不是靠感觉决定要不要差异化。
  - 为什么要做（贴近炒股赚钱）：4 个 trader 如果收益曲线高度相关，相当于把资金押在同一套玩法上，遇到不适配行情会一起亏。
  - 做完如何判断有没有用（验收）：每次 formal batch 输出一份“同质化报告”（可先落盘到 `manifest.metadata`，后续再升级为独立报告文件）。
  - 指标建议（先定义口径；阈值后续可调）
    - 收益相关性：任意两类 trader 的日收益相关系数长期 > 0.9（提示同质化风险）
    - 交易标的重叠：traded symbols 的 Jaccard（交集/并集）> 0.7
    - 行为相似度：action_rates 的 KL/JS 距离过小 + 平均持仓周期/换手接近
  - 触发规则（建议）：当上述任意两项超阈值 → 进入 Phase 2 启用差异化系数
  - 落盘位置（冻结，先简单可用）
    - Phase 1 的“同质化报告”先落到 `manifest.metadata.homogeneity_report`（每次 batch 每个 trader 自己携带一份摘要）
    - 后续若需要跨 trader 汇总，再升级到独立文件（例如 `runtime_data/tmp/rl_training_homogeneity_last.json`），但不作为 Phase 1 的前置
  - Phase 1 实施状态（2026-02-28）
    - ✅ 已完成：formal batch 结束后生成 cross-trader 同质化报告
      - `runtime_data/tmp/rl_training_homogeneity/202a7c698edc.json`（formal 证据）
      - `runtime_data/tmp/rl_training_homogeneity/5cc7d22ec3d5.json`（smoke 证据）
      - `runtime_data/tmp/rl_training_homogeneity_last.json`（稳定指针，方便交接）
    - ✅ 已复验（2026-03-01）：本次 formal batch（`454f550648cc`）同质化报告已生成且 `_last.json` 已指向最新
      - `runtime_data/tmp/rl_training_homogeneity/454f550648cc.json`
    - ✅ 已完成：每个 trader 的 `manifest.metadata.homogeneity_report` 已回写指向对应 batch 文件（facts-only）
    - ✅ 已完成：每个 trader 的 `manifest.metadata.reward_decomposition_report` 已生成（facts-only；不影响训练语义）
  - 注（facts-only）：在 eval_episodes 很小（默认 6）且 episode=单股票 的情况下，`symbols_traded_jaccard` 可能经常为 1.0，这更像“抽样太小”而非“真的完全同质化”；Phase 2 是否差异化仍需更多证据（例如更长 eval、或未来增加 daily_return 序列相关性）。

- Phase 0.4（证据门禁与数据口径提示；2026-03-01；✅已完成）
  - 我们想做什么（目标）：当训练输入口径存在“近似/回退”（例如板块成分快照 fallback）时，必须显式标记为“不可作为晋升证据”，避免后续把结果当作严肃上线依据。
  - 为什么要做（贴近炒股赚钱）：否则回测/训练可能因为口径近似带来虚高或不可复现，实盘容易回撤更大，赚钱不稳。
  - 做完如何判断有没有用（验收）：`runtime_data/training_runs/<run_id>/manifest.json` 中 `metrics.evidence_gate.passed` 与 `metadata.sector_features.coverage.member_snapshot_fallback_used` 的事实一致；当 fallback_used=true 时 evidence_gate 必须为 false 且 reasons 里包含 `sector_member_snapshot_fallback_used`。
  - 重要说明（避免误解）：当前 evidence_gate 仅用于证据/解释（facts-only），不会阻断模型保存，也不会自动阻断 Expert 加载；未来若要强约束晋升，需要把 evidence_gate 纳入晋升流程（另立项）。
  - 配套工程（调度/工程优化，不改业务语义）：周度归档 ths_index/ths_member 快照，降低 fallback 概率
    - job：`weekly_sector_snapshot_update`（DataUpdateScheduler 内建）
    - 手工验收（已完成）：通过 task_request inbox 触发 `download_mode=sector_snapshot` 后，`cache/data/data_update_history/<task_id>.json` 显示 `global_results.ths_index/ths_member=success`，且 `trad_data/unified/raw/sector/ths_member/ths_member_YYYYMMDD.csv` 的 LastWriteTime 刷新。

- Phase 2：配置层系数差异化（同结构不同权重）实现风格分化（你要求必须包含专属权重设计；✅已完成）
  - 我们想做什么（目标）：不改 reward 结构、不分叉 4 套函数，仅通过配置权重把 4 类 trader 拉开风格。
  - 为什么要做（贴近炒股赚钱）：同一套结构便于长期维护与复现；系数差异化能让不同 trader 在不同市场环境下互补，提高组合层面的赚钱稳定性。
  - 做完如何判断有没有用（验收）：同质化指标下降（相关性/重叠度下降），同时各 trader 仍保持 Gate 通过（不因差异化导致某类 trader 再次塌缩或无交易）。
  - 建议的“专属权重”设计（默认值为建议起点；范围用于后续调参，不是一次定死）
    - 统一 reward 结构（结构不变，系数可变）：
      - `reward = log_return`
      - `- turnover_penalty_coef * turnover_proxy`（换手成本 proxy，防止乱交易）
      - `- invalid_action_penalty * invalid_action_flag`（无效动作：attempted 且未 executed 的 BUY/SELL）
      - `- drawdown_penalty_coef * drawdown_step`（默认 0；仅在 Phase2 需要更稳时启用）
      - `- hold_time_penalty_coef * hold_time_step`（默认 0；仅在 Phase2 需要更短周期时启用）
    - 系数建议表（Phase 2 默认；Phase 0/1 先全部用 base）
      - stable：`turnover_penalty_coef` 高；`drawdown_penalty_coef` 小到中；`hold_time_penalty_coef` 0
      - trend：`turnover_penalty_coef` 中；`drawdown_penalty_coef` 小；`hold_time_penalty_coef` 0
      - opportunistic：`turnover_penalty_coef` 中；`hold_time_penalty_coef` 默认 0（不强行拉短）；如 Phase 1 证明同质化且确需分化，可设为“小到中”的软偏好；`drawdown_penalty_coef` 小
      - explorer：`turnover_penalty_coef` 低到中（保留探索空间）；`drawdown_penalty_coef` 0~小（避免过早压死探索）
    - 注：以上“专属权重”不会强制交易，只是在“赚同样的钱”时，偏好不同的风险/频率/持仓周期形态。
  - 与板块（bankuai，板块/行业/概念）数据的扩展点（与 `fix-bankuai.md` 对齐；仅预留，不作为本次实现）
    - facts-only：`fix-bankuai` 的 SSOT 落盘 + 默认消费（选股/RL attach）+ THS_DAILY 近 2 年回补 + ths_index/ths_member 周度归档快照，已经落地。
    - 目标：在“板块输入已稳定可用”的前提下，未来训练采样/候选池可按板块分布加权，形成更贴近市场热点轮动的训练分布
    - 约束：仅作为 Phase 2+ 的扩展点，不作为 Phase 0/1 前置（避免把奖励修复拖成数据工程）
  - Phase 2 实施状态（2026-03-01）
    - ✅ 已完成（smoke）：改动 `turnover_penalty_coef` 差异化后跑 smoke 4-trader，配置已在 manifest 落盘且能成交
      - 证据：`runtime_data/tmp/rl_training_batch/8610b393d969.json`
    - ✅ 已完成（formal）：改动 `turnover_penalty_coef` 差异化后跑 formal 4-trader，证据门禁通过且同质化均值有所下降
      - 证据：`runtime_data/tmp/rl_training_batch/eb90f7353911.json`
      - 同质化报告：`runtime_data/tmp/rl_training_homogeneity/eb90f7353911.json`
      - 对比（facts-only）：action_rates_cosine 均值从 `~0.9824`（`454f550648cc`）下降到 `~0.9756`（`eb90f7353911`）
    - ✅ 已完成（formal，微调 1 次）：进一步拉开 `turnover_penalty_coef` 差异后跑 formal 4-trader，证据门禁通过且同质化均值继续下降
      - 证据：`runtime_data/tmp/rl_training_batch/c7941ed0230c.json`
      - 同质化报告：`runtime_data/tmp/rl_training_homogeneity/c7941ed0230c.json`
      - 对比（facts-only）：action_rates_cosine 均值从 `~0.9756`（`eb90f7353911`）下降到 `~0.9703`（`c7941ed0230c`）
    - ✅ 已完成（formal，最新基线；2026-03-02）：按同一套差异化系数跑 4-trader formal，4 个 trader 均有成交且 evidence_gate 通过
      - 证据：`runtime_data/tmp/rl_training_batch/cb33c1facb4d.json`
      - 对应 run_id（便于直接定位 manifest）：
        - stable：`rl_stable_20260301_225003_1293`
        - trend：`rl_trend_20260301_225404_1293`
        - opportunistic：`rl_opportunistic_20260301_225754_1293`
        - explorer：`rl_explorer_20260301_230422_1293`
      - 同质化报告：`runtime_data/tmp/rl_training_homogeneity/cb33c1facb4d.json`
      - 同质化摘要（facts-only）：本次从 report 的 `pairwise[*].action_rates_cosine` 计算得到均值 `~0.9703`（min ~= 0.9354, max ~= 0.9929）
        - 重要说明（防脑裂）：从 2026-03-02 起，新生成的 `rl_training_homogeneity` 报告会额外落盘 `summary.action_rates_cosine.avg` 以及兼容别名 `avg_cosine_similarity`，避免不同窗口各自重算口径
      - 费用对照诊断（facts-only）：4 个 trader 的 `manifest.metrics.eval.cost_diagnostics` 均落盘（用于判断“手续费是否吃掉收益”）
        - 新增（2026-03-02）：`manifest.metrics.eval.cost_diagnostics.env_cost_proxy` 显式记录训练域成本 proxy（turnover/invalid_action）与 slippage_model=none，避免被误解为“训练已统一走真实撮合”
      - 指标扩展钩子（facts-only；2026-03-02）：`manifest.metrics.eval.schema_version=1` + `manifest.metrics.eval.episode_metrics`（每个 episode 的原始指标样本），用于后续新增指标时不必重跑训练
    - 结论（军师）：差异化方向有效（同质化下降且未塌缩），但下降幅度仍有限；后续如需更强风格分化，优先考虑“系数小步再拉开”或增加新的可解释软惩罚项（需单独评估风险）

## 2.z 下一阶段最小可验证改动清单（推荐顺序；先工程防脑裂，再考虑更重的训练语义改造）

- 我们想做什么（目标）：把“可复现证据 + 防脑裂入口 + 一眼看懂结论”先做扎实，避免后续一边跑一边猜。
- 为什么要做（贴近炒股赚钱）：只有结论可追溯、可解释，才能放心把好策略推进到周更/生产链路；否则很容易拿错结果或误判收益来源，实盘回撤更大。
- 做完如何判断有没有用（验收）：换窗口/换 AI 仅凭 README + 这几个指针文件，就能定位到最新 batch 并复核关键指标（成交/收益/费用/同质化）。

- ✅ 2.z.1 同质化报告输出“稳定摘要字段”（2026-03-02）
  - 落盘：`runtime_data/tmp/rl_training_homogeneity_last.json` 里包含 `summary.action_rates_cosine.avg` 以及兼容别名 `avg_cosine_similarity`
  - 目的：避免各窗口各自重算均值导致口径漂移
- ✅ 2.z.2 批量结果“一眼汇总”脚本（2026-03-02）
  - 工具：`tools/show_rl_training_batch_summary.py`
  - 目的：不用翻 4 份 manifest 也能先判断“是否交易/是否被费用吃掉/是否同质化”
- ✅ 2.z.3（已完成，低风险）把 batch 结束回执（finish receipt）补齐 run_id 列表与关键路径（2026-03-02）
  - 目的：只看 `runtime_data/tmp/run_receipts/` 就能快速交接，不用再去反查 batch json
  - 验收：`*__run_rl_training_from_schedule__rl_training_batch__finish__<batch_id>.json` payload 内包含 `results_by_trader_type.<tt>.run_id/manifest_path`

## 2.y 转场检查表（历史记录：fix-bankuai 已完成；本段用于防遗忘/防脑裂）

- 我们想做什么（目标）：明确“做到哪一步就可以转去做 fix-bankuai”，并把转场条件写死，避免中途忘记或做乱。
- 为什么要做（贴近炒股赚钱）：板块轮动很重要，但必须在 RL 已能交易/能赚钱信号成立后再引入，否则很难验真增益。
- 转场点（推荐，冻结）
  - 当 Phase 0 通过（统一 reward=A1(log_return) + window_days=730 + anti_peek 单测 + BUY 拦截路径诊断落盘）且连续 2 次 formal batch 复验不塌缩
  - 并且 Phase 1 的最小落盘已完成（`homogeneity_report` + `reward_decomposition_report` 至少能生成，便于未来对比）
  - 满足以上条件后：优先转入 `fix-bankuai` 的“SSOT 数据落盘 + 契约 + 可回放”阶段（已完成）
  - 当前状态：`fix-bankuai` 已完成后，回到本文件推进 Phase 2+（如需“板块加权采样/训练分布”等增强，建议新开 `fix-bankuai-*` 或在 `fix-bankuai` Backlog 追加，避免把奖励修复与数据工程搅在一起）

## Step 3 关键确认点（必须你确认，否则禁止实施）

- 目标优先级确认（必须选 1 个排序）
  - A：先确保能稳定正收益（profitability）→ 再提升 Sharpe → 再控制回撤/交易频率
  - B：先确保 Sharpe 达标（更稳）→ 再追求收益
  - ✅ 你的选择：A

- “不强制交易”的边界
  - 是否接受 reward 里出现“长时间空仓/全 HOLD 的轻微机会成本惩罚”？
    - 我建议先不加（避免你说的“强制交易”感），先靠“收益主导 + 成本惩罚 + 无效动作惩罚”解决。

- 对 4 类 trader 是否要一开始就差异化 reward 系数？
  - 我建议：先统一（减少复杂度），只在 stable/opportunistic 出现明确偏差时再 override。
  - 你已确认采用“先统一→再差异化”的路线：因此本次实施前只需要你确认 Phase 0 的 reward 结构与验收口径即可。

- Phase 2（差异化）实施形态确认（军师决策，默认采用；除非你明确反对）
  - 决策：不做 4 套不同 reward 函数；做“同一结构 + 配置层权重（同结构不同权重）”。
  - 原因（贴近赚钱）
    - 4 套函数=4 套调参空间，容易把“是否更赚钱”的问题变成“谁的参数更会凑分”，长期难维护。
    - 同结构+权重：更容易解释、复现、回滚；也更容易在组合层做“风格互补”。
  - 验收：差异化后必须同时满足
    - 4 个 trader 仍能交易（buy_rate/executed_buy 不为 0，且不塌缩）
    - 同质化检测指标下降（相关性/标的重叠/行为相似度下降）

## Step 4 反脑裂调研（动手前必须；本次为设计调研记录）

- 使用的检索关键词（<=10）
  - `reward +=` / `daily_return` / `volatility` / `TradingEnv.step` / `_MultiSymbolTradingEnv` / `action_diagnostics` / `trade_execution` / `reward_functions.py` / `UnifiedTrainingEvaluator` / `RealisticFeeModel`

- 关键命中摘要（<=10）
  - `strategies/ai_traders/trader_stable.py`：action_space=3（hold/buy/sell）
  - `strategies/ai_traders/trader_stable.py`：step reward 主项为 `daily_return/(volatility+1e-6)`（简化 Sharpe）
  - `zservices/training/rl_training_runtime.py`：训练 env 是 `_MultiSymbolTradingEnv`（每个 episode 选 1 只股票）
  - `zservices/training/rl_training_runtime.py`：数据窗口按 `as_of_date` 截断 + `window_days` 切片
  - `manifest.json`：已落盘 action_diagnostics（可验收 buy_rate / executed buy）
  - `zcore/evaluation/reward_functions.py`：已实现契约化多维奖励分量（评估/分解用）
  - `strategies/ai_traders/unified_training_evaluator.py`：已实现训练域统一评估入口（可从 daily_returns/portfolio_history/trade_history 计算指标）
  - `zcore/execution/realistic_fee_model.py`：已实现更真实的费用模型（不作为本次前置，但必须在方案中承认存在并规划对齐）

- 结论：本次是“扩展/修订训练奖励”，不是新建模块、不是替换生产交易逻辑。

## Step 5 契约优先（Contract First：接口/配置/落盘字段）

- 拟新增 SSOT 配置（建议落在 `config/training_schedule.json` 的每个 trader 下）
  - `reward_mode`（字符串）：`"legacy_sharpe_like"`（现状）| `"log_return"`（推荐）
  - `turnover_penalty_coef`（浮点）：默认 0.0~1e-3 量级（先小，避免逼迫不交易）
  - `invalid_action_penalty`（浮点）：默认很小（例如 0.001~0.01），用于减少“无效 BUY/SELL（尝试了但没成交）”的撞墙噪声
  - 说明：这些配置仅用于训练域；必须在 manifest.metadata 中记录 effective 值。
  - 关键字段口径（冻结，避免未来实现各写各的）
    - `turnover_proxy`（人话：换手成本 proxy）
      - 建议口径（适配当前离散动作）：当 step 动作为 BUY 或 SELL 且 executed=True 时记 1，否则记 0；再按系数扣分
      - 说明：Phase 0 先用“是否成交”的 proxy，避免引入更复杂的成交量/金额计算；后续若接入更高保真撮合，可升级为“成交金额/资产”的比例
    - `invalid_action_flag`（人话：无效动作）
      - 现状实现口径（已落地；SSOT）：当 trade 记录为 attempted 且 executed=False 时记 1；其余为 0
      - 人话解释：包含 `no_position`、`t_plus_1_blocked`、`max_position_reached` 等拦截原因；系数必须很小，否则可能诱导模型“为了避罚而回到 HOLD”
      - 备注（可选优化，非 Phase 0 前置）：未来可把 invalid 拆分为“明显无意义动作”（例如空仓卖）与“合理约束拦截”（例如满仓买）两类，差异化惩罚强度，但必须保持可复现并写入 manifest

- 拟新增 manifest 落盘字段（facts-only）
  - `manifest.metadata.reward_mode_effective`
  - `manifest.metadata.reward_params_effective`（包含上述系数）
  - `manifest.metadata.homogeneity_report`（Phase 1 起落盘；用于判定是否需要 Phase 2 差异化）
  - `manifest.metadata.reward_decomposition_report`（Phase 1+ 可选：复用 `zcore/evaluation/reward_functions.py` 输出分量化诊断；不作为 step reward）
    - 分层说明（防脑裂）：分量化诊断建议在 `zservices/training/rl_training_runtime.py` 侧生成并落盘（允许依赖 zcore），避免把 `UnifiedTrainingEvaluator`（训练域）拉入 zcore 依赖
  - `manifest.metrics.evidence_gate`（新增；facts-only）
    - 人话：本次结果是否允许当作“可晋升/可上线结论”的证据（例如当板块成分口径发生 fallback 近似时，应明确标记不通过）

## Step 6 集成设计（改哪些文件 / 依赖方式 / 是否清理旧逻辑）

- 修改文件清单（已实施；用于防脑裂复核）
  - `strategies/ai_traders/trader_stable.py`
    - 原职责：TradingEnv 交易环境（状态/动作/奖励）
    - 修改原因：奖励函数改为收益主导（A1=log_return），降低“全 HOLD 最优”的诱导；并补齐 anti_peek（禁止 bfill）与 window 标准化
  - `zservices/training/rl_training_runtime.py`
    - 原职责：组装训练数据/环境/运行训练并落盘 manifest
    - 修改原因：把 reward 配置通过 metadata 传入 env，并落盘 effective 值（可追溯）；同时把 warm-start dataset 的 state_standardization_mode 与训练 env 对齐
  - `config/training_schedule.json`（可选）
    - 原职责：训练计划 SSOT
    - 修改原因：把 reward_mode/参数/state_standardization_mode 写成可审计配置，避免“代码里硬编码”导致脑裂

- 转场检查表（跑满条件就切到 fix-bankuai；避免“做到一半忘了为什么”）
  - 入口：见本文 `2.y 转场检查表（跑满条件就切到 fix-bankuai）`（冻结）
  - 目的：等 RL 已能交易/能形成赚钱信号后，再引入板块维度，否则很难验真增益

- 依赖注入（DI，人话：不在代码里硬 new）
  - reward 配置从 schedule/extra_metadata 注入 env，不在 env 内部读配置文件。

- 是否需要“安全删除”旧的简单奖励逻辑（防误导）？
  - 推荐做法（最省心，风险最低）：不立刻删除，采用“显式 reward_mode + 去误导标注 + 迁移窗口后再删除”
    - 原因（贴近赚钱）：直接删除属于行为级改动，若有未覆盖路径仍依赖 legacy reward，会造成训练/回测不可控漂移；先显式切换可复现、可回滚
    - 落地约束（必须写入代码注释/日志）
      - legacy reward 仅保留为兼容模式，训练 schedule 必须显式启用 `log_return`
      - 训练时若仍落到 legacy reward，必须在 manifest.metadata 写明原因（禁止静默）
    - 删除窗口（建议）：Phase 0 验收通过 + 连续 2 次 formal batch 复验稳定后，再删除 legacy 分支（避免“没跑稳就删掉退路”）
  - 备选做法（更干净但风险更高）：本次直接删除 legacy reward
    - 代价：一旦发现隐藏依赖/测试未覆盖，回滚成本更高；且更难解释训练行为变化来自哪里

## Step 7 验证与提交（测试清单 / 关键路径 / 验收方式）

- 单元测试（Phase 0：已落地）
  - ✅ 已完成：reward_mode 切换不改变 observation/action 契约（shape 不变）
  - ✅ 已完成：log_return reward 在 portfolio_value 不变时为 0（不应出现 NaN/inf）
  - ✅ 已完成：invalid_action_penalty 生效：sell 无仓位会产生可控的小惩罚并记录 reason
    - 测试文件：`tests/unit/strategies/test_trading_env_reward_mode_log_return.py`
  - ✅ 已完成：anti_peek（防偷窥，人话：不能偷看未来数据作弊）
    - 测试文件：`tests/unit/strategies/test_trading_env_anti_peek_get_state.py`
    - 验收意义（贴近赚钱）：若未来变化会影响当前状态，RL 会在回测中“看起来很赚钱”但实盘必然失效
    - 建议运行方式（容器内，避开 coverage 长尾）：
      - `docker compose exec -T app sh -lc 'python -m pytest -q -o addopts= tests/unit/strategies/test_trading_env_anti_peek_get_state.py'`

- 关键路径测试（容器内）
  - 跑 1 次 `--mode smoke`（只验证链路）
  - 再跑 1 次 `--mode formal` 4-trader batch（验收 buy_rate/executed buy）
  - 验收文件（SSOT）
    - `runtime_data/tmp/rl_training_batch_last.json`
    - `runtime_data/training_runs/<run_id>/manifest.json`
  - 证据读取优先级（防误用旧产物/防串台；换窗口也能自助验收）
    - 第 1 优先级（稳定指针）：`runtime_data/tmp/rl_training_batch_last.json`
      - 用法：按 `results_by_trader_type.<trader_type>.result.run_id` 拿到每个 trader 的 `run_id`
      - 说明：不要用“目录名像日期/文件修改时间最新”去猜最新 batch；遇到重启/自动重跑时，靠猜会把旧结果当新结果，导致结论误判
    - 第 2 优先级（事实 SSOT）：`runtime_data/training_runs/<run_id>/manifest.json`
      - 用法：用 `run_id` 打开对应 manifest，验收 `metrics.eval.*`（是否成交、是否有收益波动）+ `metrics.evidence_gate.*`（证据是否可用）
      - 说明：`rl_training_batch_last.json` 里的 `manifest_path` 通常是容器路径（`/app/...`）；在宿主机上用同一个 `run_id` 去找 `runtime_data/training_runs/<run_id>/manifest.json` 最稳妥
    - 第 3 优先级（跨 trader 汇总/诊断）：`runtime_data/tmp/rl_training_homogeneity_last.json`（同质化报告稳定指针）
      - 用法：先看 `_last.json`，再追溯其指向的具体报告文件；避免误读旧汇总导致“看起来同质化/看起来不一致”的假象

- 同步测试脚本规划（防“方案写了但不会跑/不会验收”）
  - 目标：每次改 reward 或训练窗口后，都能用 1 条命令跑出“对比可复现”的验收结果
  - 规划（建议纳入本次实现范围；强调“可交接/可复验”，不靠记忆）
    - ✅ 单测：anti_peek（已写入）、reward 数值稳定性（NaN/inf）、reward_mode 切换契约不变
    - ✅ 工具脚本：已落地“reward 回归验收”固定跑法（同 seed/as_of_date；见 Backlog-推荐 B2）
    - ✅ 文档：已把“一键验收 reward 改动”的入口写入 README（避免换窗口脑裂；并写清 baseline/稳定指针）

## Backlog（不阻塞本次 P0）

> 状态标记约定（防断电/换人/换窗口）：
> - ⬜ 未做 / 进行中：保留待办条目 + 写清楚“下一步要跑的命令/要看的产物”
> - ✅ 已做完：必须写 3 件事：验收命令、验收产物路径、关键结论字段（人话+字段名）

### Backlog-推荐（低风险/低复杂度/高收益：先做这些，最贴近“真实炒股赚钱不被成本吃掉”）

- ✅ B1：成本假设契约化（Contract，契约=字段/假设写死，防口径漂移）
  - 我们想做什么（目标）：把“训练/评估/回测”使用的成本与滑点假设（proxy/真实费率估算/是否启用滑点模型）显式写入 SSOT，并做契约校验。
  - 为什么要做（贴近炒股赚钱）：不把成本口径写清楚，会出现“回测赚钱→实盘一扣手续费就不赚钱”，还会出现不同脚本各算各的导致晋升决策失真。
  - 做完如何判断有没有用（验收）：同一批 `runtime_data/training_runs/<run_id>/manifest.json` 内能稳定看到
    - `metrics.eval.cost_diagnostics.env_cost_proxy`（明确 proxy 的 turnover/invalid/slippage_model）
    - `metrics.eval.cost_diagnostics.estimated_fees_ratio_of_notional`（真实费率估算）
    - `metrics.eval.profitability_after_fee_estimate.*`（仅诊断；不影响训练语义；2026-03-02 已落地，可作为 B1 子项 a 的完成证据）
    - 可选增强（facts-only）：`metrics.eval.cost_diagnostics.slippage_model_enabled: bool`（人话：这次评估到底“开没开滑点”）
    - 并且有 1 个契约测试能 fail-fast（人话：字段缺了就直接报错，不允许“静默缺字段”）。
  - 建议落点（避免新建乱文件）：优先在 `share/contracts/` 下新增一个小契约（例如 cost_assumptions），并在 `docs/howto/rl_metrics_extension_and_cost_alignment.md` 里补上字段解释与扩展规则。
  - 停止条件：若需要修改生产交易语义/撮合语义才能落地 → 立刻停止并单独开 fix（避免跨层重构）。
  - 实施落地（facts-only；2026-03-02）：
    - 契约文件：`share/contracts/cost_assumptions_contract.py`
    - 契约单测：`tests/contracts/test_cost_assumptions_contract.py`
    - 训练落盘：`metrics.eval.cost_diagnostics.env_cost_proxy`（由契约构造器生成）+ `metrics.eval.cost_diagnostics.slippage_model_enabled=false`
    - 文档 SSOT：`docs/howto/rl_metrics_extension_and_cost_alignment.md`
  - 快速验收（容器内）：
    - `docker compose exec -T scheduler_iofast sh -lc "python tools/show_rl_training_batch_summary.py --auto-mode formal"`
    - 打开任一 `runtime_data/training_runs/<run_id>/manifest.json` 验收上述字段存在且含义清晰（含 notes）。

- ✅ B2：reward 回归验收固定跑法（同 seed/as_of_date；一条命令复验“奖励改动是否更贴近赚钱”）
  - 我们想做什么（目标）：每次改 reward / cost proxy / window_days 后，都能用“固定跑法”快速复验，不靠“看起来差不多”。
  - 为什么要做（贴近炒股赚钱）：奖励函数最容易把模型带偏（例如学成不交易/乱交易刷分），没有回归验收会导致长期漂移，最后策略在真实市场亏钱。
  - 做完如何判断有没有用（验收）：
    - 1 条命令跑出 smoke + formal（同 seed/as_of_date），stdout 输出稳定摘要：`prof / net0 / net5 / buy_rate / executed_buy`。
    - 产物落盘到稳定指针（例如 `runtime_data/tmp/rl_reward_regression_last.json`），确保换窗口也能读。
    - 关键约束（防“基线被周更覆盖导致假 diff”）：baseline 必须“可追溯到具体 batch_id/run_id”，不要只依赖 `rl_training_batch_last.json` 作为唯一基线。
  - 实现方式建议（最省心）：复用 `tools/run_rl_training_from_schedule.py`，新增一个 `--mode regression`（或等价参数）而不是新造入口；并在 README 的 RL 段落补一行入口。
  - 实施落地（facts-only；2026-03-02）：
    - 入口：`tools/run_rl_training_from_schedule.py --mode regression`
    - baseline：`runtime_data/tmp/rl_reward_regression/baseline.json`（仅在 `--update-baseline` 或 baseline 缺失时更新）
    - 最新回归报告（稳定指针）：`runtime_data/tmp/rl_reward_regression_last.json`
    - 单测：`tests/tools/test_rl_reward_regression_helpers.py`（不跑训练即可验证指标提取逻辑）
  - 快速验收（容器内）：
    - 固定日期（避免 baseline 失真）：`docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --mode regression --as-of-date 2026-03-01"`

### Backlog-中期（收益也大，但需要更多证据/更严谨的口径约束）

- ✅ M1：reward 与 Gate 的一致性更强（人话：训练“打分”与晋升“门禁”同方向，避免一边鼓励一边否决）
  - 目标：把 eval 的 profitability/sharpe/MDD 等与 reward 的解释链固化为“可落盘证据”，让 Gate 的结论可解释、可追溯。
  - 验收：给出 1 份固定格式的 “reward_decomposition_report（奖励分解报告，人话：告诉你为什么得分高/低）”，并把与 Gate 决策相关的关键字段写入 manifest/报告。
  - 重要澄清（防误解）：当前 RL eval 的 `risk_adjusted_return_mean` 实际是 Sharpe-like（人话：风险调整后收益）口径；若 Gate 口径用 Sharpe，则需在报告中显式给出“对应字段映射”，避免同一件事用不同名字造成误判。
  - 建议最小落地（facts-only）：在 `reward_decomposition_report` 里新增 `gate_aligned_metrics`，至少包含
    - `risk_adjusted_return_mean`（Sharpe-like）
    - `max_drawdown_mean`
    - `profitability_mean`
  - 风险：若要改 Gate 规则本身或生产晋升逻辑 → 需单独立项，不在此处“就地改”。
  - 实施落地（facts-only；2026-03-02）：
    - `runtime_data/training_runs/<run_id>/manifest.json` 的 `metadata.reward_decomposition_report.gate_aligned_metrics` 已落盘
  - 快速验收（容器内）：
    - 跑 1 次 formal batch 后：
      - `docker compose exec -T scheduler_iofast sh -lc "python tools/write_rl_training_handoff.py --auto-mode formal"`
      - 打开 handoff 里列出的任一 `manifest.json`，确认 `gate_aligned_metrics` 存在且字段齐全。

- ⬜ M2：训练周期分层（长期基线 2 年 + 短期微调 5-20 天；先固化口径再做自动化工作流）
  - 目标：用“长期窗口”学不变规律，用“短期窗口”适配近市场风格；并通过 OOS（Out Of Sample，人话：样本外验证）避免过拟合。
  - 验收：在 `config/training_schedule.json`（或其配套 SSOT）里能表达两种训练配置；每次 batch 的 manifest 明确记录属于 long/short 哪一类。
  - 风险：若短期权重过大，可能追涨杀跌；必须配合 Gate/OOS 约束，否则容易亏钱。
  - 结论（军师建议，默认）：暂停（不实施）；作为独立立项推进（原因：容易牵扯 schedule schema/manifest schema 与多处读取方，改动面大）。
  - 暂停原因（贴近当前路线）：组合持仓/仓位方法（Bayes/凯利/多票 target_position 等）会改变“训练目标/评估口径/证据链路”的整体约束；先把 Phase 0/1 的 reward 与证据链做稳，再进入组合级改造，能显著降低返工风险（详见 `fix-RL-1.md`）。

- 统一执行核心/口径一致性（重要但属于更大工程：不应在本次奖励修复前置）
  - 结论（军师）：不作为 Phase 0/1 的前置条件；否则会把“奖励函数修正”拖成跨层大重构，违反 DESIGN.md 的单层改动约束。
  - 但必须在本方案中明确“口径一致性”的最低要求（Phase 0 就要做到）
    - 训练与评估必须使用同一套 env 规则与成本假设（同一 reward_mode 与 cost proxy）
    - 关键假设写入 manifest（facts-only），否则无法解释“为什么这次赚钱/下次不赚钱”
    - ✅ 已增强（facts-only）：在 RL 训练 eval 阶段增加 `RealisticFeeModel`（人话：更贴近A股费用）的费用估算对照落盘
      - 目的：回答“如果按更真实费率扣费，收益会不会被吃掉”
      - 证据字段：`manifest.metrics.eval.cost_diagnostics` + `manifest.metadata.reward_decomposition_report.realistic_cost_estimate`
    - ✅ 已增强（facts-only）：run_receipts + progress 的“可复现时长证据”
      - 目的：避免“怀疑自动重跑/怀疑中断但没证据”，让每次训练都有可追溯的开始/结束/耗时
      - 证据：`runtime_data/tmp/run_receipts/*__rl_training_runtime__trader_rl_training__start__*.json` / `finish__*.json` 的 `started_at_utc/finished_at_utc/duration_sec`
      - 进度文件：`runtime_data/tmp/rl_training_progress/<run_id>.json` 在 finished 状态下仍会给出 `overall=done/total=100%`，避免显示 0/0（未知）

- 成本/滑点/订单生命周期（真实赚钱很重要，但分层推进）
  - 结论（军师）：Phase 0 不要求先实现完整订单生命周期；Phase 0 先用“成本 proxy（换手惩罚/无效动作惩罚）”兜底，防止未来出现“乱交易刷收益”。
  - Phase 1/2（后续立项）再考虑逐步引入更高保真的成本/滑点模型（必须保证不改变生产交易语义，且与回测口径一致）

- 多资产组合级能力（多票仓位分配 / 组合约束 / Bayes+凯利）
  - 已迁移到独立方案文档：`fix-RL-1.md`（避免与 reward 修复文档范围重叠）。
