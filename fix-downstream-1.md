# 文件路径：fix-downstream-1.md
# 文件名：fix-downstream-1.md
# 文件职责：记录 raw RL 主导、light formal 收口的业务目标、最新 2 年证据、根因分析、分阶段实施、测试保护与安全清理要求，作为后续连续实施入口。

# raw RL 主导 + light formal 收口方案

## 0. 文档边界

- 本文档只回答 4 件事：
  - 最新可信 `raw intent vs formal downstream` 证据是什么；
  - 为什么当前 heavy formal 没有实现“更稳”，反而同时吃掉收益和一部分回撤质量；
  - `light formal` 应保留什么，哪些职责应退回 `raw RL`；
  - 后续如何按阶段实施、验证、测试、防脑裂和安全清理。
- 本文档不替代：
  - `DESIGN.md`
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `runtime_data/readme-runtime.md`
- 本文档不是“今天立刻切正式主链”的批准文件。
- 未按本文档完成验证前：
  - 不得新建第二套正式交易计划主链；
  - 不得把研究 compare 结果写回正式 `runtime_data/accounting/`、`reports/trader_plans/`；
  - 不得把 `single_seed` 旧口径重新包装成默认正式证据。

## 0.1 新人速读

- 当前最重要结论：
  - 最新可信主证据已经补齐：
    - `temp/raw_intent_vs_formal_long_window_compare_20240603_20260602_snapshot_aligned_02/raw_intent_vs_formal_long_window_compare_last.json`
    - 在 `2024-06-03 -> 2026-06-02` 的 2 年 `snapshot_aligned` 全窗口里：
      - `formal total_return = +23.52%`
      - `raw total_return = +33.42%`
      - `raw - formal = +9.90pct`
      - `formal max_drawdown = -19.58%`
      - `raw max_drawdown = -18.63%`
  - 当前真正可确认的是：
    - 在这 2 年主证据窗口里，`raw` 的收益更高，最大回撤也没有更差；
    - `heavy formal` 职责仍然过厚，必须收窄成 `light formal`；
    - `Bayes/Kelly` 不是当前问题主因，它只是更下游的仓位缩放部件。
    - 当前可信研究链基础设施已经够用：
      - `snapshot_aligned` 是默认主 compare 口径；
      - compare 路径已补计划日缓存，避免重复全盘扫描；
      - 同一 `sandbox_root` 已有并发锁保护；
      - 已支持 `--resume-mode compare_only`，失败后可只重跑 `raw adapter + compare`。
  - 这不等于“formal 全删”。
  - 当前更合理方向是：保留 `formal` 的预算、硬风控、执行约束；尽量把策略判断还给 `raw RL`。
- 当前最不该做的事：
  - 不要新造 `raw-only` 正式计划生成器；
  - 不要把 Team Gate / PositionSizing / RebalanceScheduler / OrderBuilder 一起推翻重写；
  - 不要因为 `Bayes/Kelly` 名字高级，就默认它一定带来更好回撤；
  - 不要继续让 heavy formal 兼任“第二个策略脑子”。

## 0.2 新人执行顺序

- 第一次接手本题时，先按下面顺序读，不要跳步：
  1. 先看本文 `2 / 6 / 8 / 11`
  2. 再看主证据产物：
     - `temp/raw_intent_vs_formal_long_window_compare_20240603_20260602_snapshot_aligned_02/raw_intent_vs_formal_long_window_compare_last.json`
  3. 再看研究入口：
     - `tools/run_raw_intent_vs_formal_long_window_compare.py`
- 当前推荐工作顺序也固定为：
  1. 先补分层证据
  2. 再出 `保留 / 减重 / 降级 / 删除候选` 清单
  3. 最后才允许碰正式主链减重编码
- 禁止新人一上来就：
  - 改 `trading_policy_service` 正式 apply 语义
  - 新建 `raw-only` 主链
  - 把研究结论直接宣称为正式上线结论

## 1. 业务目标

- 核心目标不是“删除 downstream”。
- 核心目标是：
  - 让 `raw RL` 重新成为策略判断主脑；
  - 让 `formal` 收窄成可解释、可审计、可回放的薄层；
  - 减少 heavy formal 对 alpha 的二次改写；
  - 同时保留真钱系统必须有的预算、风险和执行保护。
- 对交易业务的直接意义：
  - 如果 `raw RL` 本身更赚钱，就不要继续让下游大量吞掉收益；
  - 如果 `formal` 在极端期确实有保护价值，就只保留那部分；
  - 最终要能清楚回答：
    - 谁负责“想买什么、想卖什么”；
    - 谁负责“今天给每个 trader 多少钱”；
    - 谁负责“哪些交易根本不能做”；
    - 谁负责“今天最多推进多少，不要因为执行节奏过猛破坏真钱纪律”。

## 2. 当前已确认事实

### 2.1 当前证据分层

- 当前主结论口径仍应是：
  - `snapshot_aligned`
  - 人话：每个计划日都从当天真实账户快照重新起跑，只度量“这一天的计划，对下一交易日收盘的影响”，然后把这些日段复利汇总。
- 当前可复核证据分 3 层：
  - `A层：2 年 snapshot_aligned（当前主证据，已补齐）`
    - 目录：`temp/raw_intent_vs_formal_long_window_compare_20240603_20260602_snapshot_aligned_02`
    - 顶层产物：
      - `raw_intent_vs_formal_long_window_compare_last.json`
      - `generated_at = 2026-06-04T05:30:01+00:00`
    - 已确认事实：
      - `round1/paper_trading_last.json` 覆盖 `2024-06-03 -> 2026-06-02`
      - `plan_days_expected = 484`
      - `plan_days_present = 484`
      - `portfolio_history_count = 484`
      - `round2/account_snapshot_history = 484`
      - `snapshot_aligned_compared_days = 483`
      - `snapshot_missing_days = 0`
    - 当前主结论数字：
      - `formal total_return = +23.52%`
      - `raw total_return = +33.42%`
      - `raw - formal total_return = +9.90pct`
      - `formal final_value = 123,517.12`
      - `raw final_value = 133,421.77`
      - `formal max_drawdown = -19.58%`
      - `raw max_drawdown = -18.63%`
      - `formal trade_count = 418`
      - `raw trade_count = 259`
    - 当前可直接下的业务结论：
      - 在这个 2 年主证据窗口里，`raw` 明显优于当前 `formal`；
      - `formal` 不仅吃掉了收益，也没有换来更好的最大回撤。
    - 当前必须同时记住的边界：
      - 这组 `raw/formal` 数字不是“raw 零执行成本、formal 真执行成本”的比较；
      - 两边都走同一套 `generate_paper_trading_last_report()` 离线评估引擎，使用同类纸面账户、成本和成交诊断口径；
      - 但它仍不是实盘成交回放，不能替代真实市场冲击、滑点漂移、部分成交、停牌/涨跌停细节带来的正式真钱证据。
  - `B层：2 年 single_seed（历史排障证据，不得当主结论）`
    - 目录：`temp/raw_intent_vs_formal_long_window_compare_20240603_20260601/raw_intent_vs_formal_long_window_compare_last.json`
    - 它仍显示 `raw` 好于 `formal`，但带有：
      - `single initial account seed`
      - `replay path diverge`
      - `formal_vs_round2_snapshot_drift`
    - 人话：
      - 这更像排查链路漂移的证据，不是正式的赚钱能力对比证据。
  - `C层：81 日 snapshot_aligned 短窗（可跑通，但对比信息量不足）`
    - 目录：`temp/raw_intent_vs_formal_long_window_compare_20250303_20250630_snapshot_aligned_01/raw_intent_vs_formal_long_window_compare_last.json`
    - 当前结果：
      - `segment_days_expected = 80`
      - `segment_days_evaluated = 14`
      - `raw = formal`
    - 人话：
      - 这更像一次“研究链能跑”的短窗冒烟，不足以支持业务方向判断。
- 当前可由数据支持的结论：
  - 现在已经可以用仓库现状宣称“最新 2 年可信主证据显示 raw 胜出当前 formal”；
  - 但仍不能把 `single_seed` 老结果包装成正式主结论；
  - 也不能把这组结果误读成“raw 完全没执行成本、formal 才有执行成本”；
  - 下一步重点不再是“补链”，而是做分状态 / 分席位 / 极端期归因，决定 `light formal` 具体怎么减重。
- 当前默认研究窗口也应随之收口：
  - 业务主判断优先使用“最近 2 年”；
  - 更早历史只在回答某个特定压力问题时再定向补充；
  - 不应默认继续向更早、制度与市场结构差异更大的年份无限扩窗。

### 2.2 为什么旧 2 年结果不能再当主结论

- 仓库里仍可看到旧的长窗 replay 产物：
  - `temp/raw_intent_vs_formal_long_window_compare_20240603_20260601/raw_intent_vs_formal_long_window_compare_last.json`
- 该产物仍保留 `single_seed` 式长路径回放痕迹：
  - 会出现 `formal_vs_round2_snapshot_drift` 大量漂移；
  - `known_limitations` 明确写了“single initial account seed”和“replay path diverge”。
- 人话：
  - 这类结果更适合排查链路问题，不适合作为“谁更赚钱”的主证据。
- 当前默认结论必须回到：
  - `snapshot_aligned`
  - 隔离研究链
  - 同日快照起跑

### 2.3 当前 2 年 snapshot_aligned 链路的真实问题

- 历史问题已经定位并修复：
  - 旧目录 `snapshot_aligned_01` 的问题不是计划生成，而是评估链错误截断：
    - `round1 paper` 只认到 `2025-04-28 -> 2026-06-02`
    - 只生成了 `265` 份 round2 快照
    - 顶层 summary 没有落盘
  - 新目录 `snapshot_aligned_02` 已用当前代码重建完成：
    - `round1 paper -> round2 snapshot -> compare` 全链覆盖完整 2 年窗口
    - 顶层 summary 已安全落盘
- 业务解读：
  - “研究证据链自己没补齐”这个问题已经不再是当前阻塞；
  - 现在应把精力转到：
    - 为什么 `formal` 在完整窗口里仍然吃掉了 `+9.90pct` 收益；
    - 哪些保护必须保留，哪些策略性改写必须退场。

### 2.4 当前能读的 blocker 画像

- 当前可按完整 2 年窗口读取 blocker 摘要：
  - 覆盖窗口：`2024-06-03 -> 2026-06-02`
  - `trading_plan_status_counts`
    - `success = 133`
    - `no_signals = 351`
  - `permission_mode_counts`
    - `normal = 136`
    - `sell_only = 347`
    - `capped_reentry_l1 = 1`
  - `risk_hard_limits_status_counts`
    - `ok = 136`
    - `risk_capped = 348`
  - `top_constraint_reason_counts`
    - `no_owned_signals_today = 2172`
    - `global_risk_blocked = 1711`
    - `holdings_without_new_signal = 442`
    - `same_symbol_multi_seat_crowding = 164`
    - `industry_crowding = 11`
- 正确读法：
  - 这些 blocker 现在代表完整 2 年窗口，不再只是残缺样本；
  - 最显眼的信号不是“预算略紧”，而是：
    - 大量 `no_signals`
    - 大量 `sell_only`
    - 大量 `global_risk_blocked`
  - 这已经足够说明：
    - 下游不只是做预算和执行；
    - 它仍在大规模参与“哪些机会最终能不能表达”的策略性裁决。

### 2.5 `trade_count` 更高并不代表 formal 更激进

- 代码口径：
  - `trade_count = len(trade_history)`
  - 位置：`zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_execution_diagnostics.py`
- 人话：
  - `trade_count` 统计的是所有成交事件，不是“新增买入想法的次数”。
- 因此 formal 出现 `trade_count > raw` 并不矛盾，原因大概率是：
  - formal 有更多卖出、减仓、清仓；
  - formal 有更多被约束后的拆单或再平衡碎单；
  - raw 虽然策略更敢表达，但可能更少来回折腾。
- 结合当前完整 2 年主证据里的指标：
  - `formal trade_count = 418`
  - `raw trade_count = 259`
  - `formal avg_invested_ratio = 0.3386`
  - `raw avg_invested_ratio = 0.3329`
- 当前更稳妥的业务解释是：
  - `trade_count` 更高，不代表 formal 更敢承担风险；
  - 更可能代表 formal 在和 raw 接近的资金强度下，做了更多卖出、减仓、拆单和再平衡；
  - 结果却没有换来更高收益，也没有换来更低最大回撤。

### 2.6 当前主证据能证明什么，不能证明什么

- 当前已经被数据支持的结论：
  - 在这 2 年 `snapshot_aligned` 主窗口里，当前 `raw` 比当前 `formal` 更赚钱；
  - 当前 `formal` 没有用更低收益换来更低最大回撤；
  - `formal` 现在确实像“过厚下游”，而不只是预算/风控/执行薄层。
- 当前还没有被充分证明的结论：
  - `raw` 在所有市场状态下都比 `formal` 好；
  - `raw` 的优势主要来自真实 alpha，而不是少数强势阶段放大；
  - `light formal` 一旦落地，就一定还能保住当前 `raw` 的全部优势；
  - 只要打薄 `formal`，真钱系统回撤就不会恶化。
- 因此当前最合理读法不是：
  - “结论已经够了，可以直接大改主链”
- 而是：
  - “主方向已足够明确，但正式编码仍需要先补分层证据和职责边界清单”

### 2.7 多市场状态分层：当前可复用结论与边界

- 当前仓内已经存在可复用的旧研究分层产物：
  - `temp/raw_vs_formal_research_2024_h1/raw_vs_formal_by_regime_bucket_last.json`
  - `temp/raw_vs_formal_research_2024_h2/raw_vs_formal_by_regime_bucket_last.json`
  - `temp/raw_vs_formal_research_2025/raw_vs_formal_by_regime_bucket_last.json`
  - `temp/raw_vs_formal_research_2026/raw_vs_formal_by_regime_bucket_last.json`
- 这些分层结果不是当前 `snapshot_aligned_02` 主证据的同口径复算；
  - 它们更适合作为 `P2.5` 的方向性前置证据；
  - 不应冒充当前 2 年主结论本身。
- 按 4 个年度/半年度窗口加权后的方向性读法：
  - `normal`
    - `valid_windows = 353`
    - `raw_better_rate = 67.7%`
    - `avg_return_delta_raw_minus_formal = +1.18pct`
    - `avg_drawdown_delta_raw_minus_formal = -0.04pct`
    - 当前最稳妥读法：
      - `normal` 仍是最强的 `light formal` 放权候选档；
      - 收益优势最稳定，回撤并未明显恶化。
  - `strong`
    - `valid_windows = 104`
    - `raw_better_rate = 62.5%`
    - `avg_return_delta_raw_minus_formal = -0.01pct`
    - `avg_drawdown_delta_raw_minus_formal = -0.20pct`
    - 当前最稳妥读法：
      - `strong` 不是稳定放权档；
      - `2024` 看起来偏正，`2025` 基本打平，`2026` 明显转弱；
      - 不能把它当成“市场好就默认更该放松 formal”的依据。
  - `short_risk`
    - `valid_windows = 57`
    - `raw_better_rate = 45.6%`
    - `avg_return_delta_raw_minus_formal = -0.06pct`
    - `avg_drawdown_delta_raw_minus_formal = +0.29pct`
    - 当前最稳妥读法：
      - `short_risk` 仍应保持 conservative default；
      - 不适合作为正式放权优先档。
  - `extreme_risk`
    - `valid_windows = 42`
    - `raw_better_rate = 64.3%`
    - `avg_return_delta_raw_minus_formal = +3.82pct`
    - `avg_drawdown_delta_raw_minus_formal = +1.75pct`
    - 但必须同时看到：
      - 该档样本仍偏少；
      - 年度间方向并不稳定：`2024 H1` formal 更像保护层，`2025` raw 反而明显更强；
      - 当前不能把它直接翻译成“极端风险日可以放心放松 formal”。
- 当前可下的中间结论：
  - 旧研究对 `normal-only` 的偏好，整体仍与仓内数据一致；
  - 旧研究里“`short_risk / extreme_risk` 一律由 formal 保护更好”的说法不够准确；
  - 更准确的说法应是：
    - `short_risk` 倾向继续保守；
    - `extreme_risk` 证据混合且样本不厚，暂不作为正式放权依据。

### 2.8 极端回撤期：当前 2 年主证据的直接读法

- 本节基于当前主证据目录：
  - `temp/raw_intent_vs_formal_long_window_compare_20240603_20260602_snapshot_aligned_02/compare/snapshot_aligned_chunks/*.json`
- 这组数据和 `2.1 A层` 同口径；
  - 属于当前最可信的极端期事实来源。
- 当前 2 年窗口里，formal 的 3 个主要回撤段如下：
  - `2024-07-15 -> 2024-09-09`
    - `formal = -17.47%`
    - `raw = -17.16%`
    - `raw - formal = +0.32pct`
  - `2024-11-06 -> 2024-12-18`
    - `formal = -16.02%`
    - `raw = -13.34%`
    - `raw - formal = +2.68pct`
  - `2026-01-13 -> 2026-04-03`
    - `formal = -17.65%`
    - `raw = -17.65%`
    - 两边基本相同
- 对应最大回撤读法也一致：
  - `formal max_drawdown = -19.58%`
  - `raw max_drawdown = -18.63%`
- 当前可直接下的业务结论：
  - 在当前 2 年主证据里，heavy formal 没有在 3 个主要回撤段表现出更强保护；
  - 真正应该保留的“极端期保护”，更应收敛到：
    - `risk_hard_limits`
    - `team_seat_budget / team_account_exposure`
    - `rebalance_scheduler / order_builder` 的执行纪律
  - 不应继续把“大面积 target rewrite”包装成极端期保护主力。

### 2.9 按 trader 分层：当前能确认的是“被改写画像”，不是单席位已实现 PnL

- 当前主证据仓内，还没有一份可直接复用、且与 `snapshot_aligned_02` 同口径的“按 trader 已实现收益归因”稳定产物。
- 但已经可以先回答一个更直接、也更贴近 `light formal` 设计的问题：
  - 当前 downstream 到底在对哪些 trader 做什么样的二次改写。
- 本节使用：
  - `compare/formal_resolved/<day>/trading_plan_final.json`
  - `compare/raw_intent/<day>/trading_plan_final.json`
  - 按 `owner_trader` 对 484 个计划日的成对信号做 plan-layer 对照。
- 这是“计划层改写画像”，不是“席位已实现收益结论”。
- 当前读到的核心事实：
  - `explorer`
    - `signal_count = 324`
    - `raised_vs_raw = 266`
    - `reduced_vs_raw = 58`
    - `raw_positive_formal_zero = 2`
    - 人话：
      - downstream 对 `explorer` 并不只是压制；
      - 它大量把 `raw` 本地目标又往别的账户级目标重写。
  - `stable`
    - `signal_count = 59`
    - `raised_vs_raw = 34`
    - `reduced_vs_raw = 25`
    - 人话：
      - `stable` 也存在显著的双向重写，不是纯 budget cap。
  - `trend`
    - `signal_count = 12`
    - `raised_vs_raw = 4`
    - `reduced_vs_raw = 8`
    - `raw_positive_formal_zero = 1`
    - 人话：
      - `trend` 更常被压。
  - `opportunistic`
    - `signal_count = 16`
    - `raised_vs_raw = 3`
    - `reduced_vs_raw = 13`
    - 人话：
      - `opportunistic` 也更常被压。
  - `unknown`
    - 主要来自持仓延续/账户层 carry-forward 场景；
    - 典型表现是 `raw = 0`、`formal > 0`
    - 不应把它误读成“第 5 个 trader”。
- 当前最关键结论不是哪一席位绝对更赚钱，而是：
  - downstream 正在不同 trader 上做方向不一致的二次策略判断；
  - 它不是单纯的“预算官”或“风控官”；
  - 更像一个账户级第二策略脑。
- 因此 `light formal` 的第一优先级不应是“继续加细 budget 参数”；
  - 而应是先减少这种按 trader 双向重写 `raw` 目标的行为。

## 3. 根因分析

### 3.1 当前问题不是“formal 有没有价值”

- 当前问题是：
  - `formal` 混入了过多策略判断；
  - 让系统很难回答“到底是谁在赚钱，谁在吃掉 alpha”；
  - 一旦收益差，也很难归因到底是：
    - 上游 `raw RL` 不行；
    - 预算层太紧；
    - 风控层过度阻断；
    - 执行节奏过慢；
    - 还是账户级 policy 在重写交易意图。

### 3.2 为什么有 Bayes/Kelly，却没有更好回撤控制

- 先说结论：
  - `Bayes/Kelly` 本身不是“坏设计”；
  - 当前问题是它所在的生效层太靠下，而且主要做的是仓位缩放，不是策略裁决；
  - 只要上层预算、风险、拥挤和账户级 apply 已经先把机会压掉，它根本没有足够空间发挥。
- 代码与契约事实：
  - `trading_plan_generation_service_position_sizing.py` 里，`bayes_kelly` 的主作用是：
    - `volatility cap`
    - `posterior shrink`
    - 可选 overlay
  - 它做的是 `target_position` 缩放，不负责发明买卖动作；
  - `docs/architecture/PROJECT_CONTRACTS.md` 明确要求：
    - `bayes_kelly_sizing_overlay_v0` 不是第 5 个交易员；
    - 不得输出买入、卖出、止盈、清仓动作；
    - 证据不足时必须 fail-closed 回退。
- 研究结论也一致：
  - `docs/research/bayes_kelly_position_sizing_research_archive_2026_05.md` 已明确：
    - 它没有稳定做到“强市放大赚钱、弱市降低回撤”；
    - 当前更像是对目标仓位做小幅扰动，而不是有效动态仓位管理器。
- 所以当前现象并不奇怪：
  - 上层全局风险阻断太重；
  - 中层 team gate / crowding / no_owned_signals_today 约束过密；
  - 下层 Bayes/Kelly 只能在“还允许交易”的极小空间内缩放仓位；
  - 结果就是：
    - 它救不了被压死的 alpha；
    - 也换不来足够显著的回撤改善。
- 当前对这两类能力的落地决策应分开：
  - `Kelly / volatility cap / market-regime cap`
    - 继续保留在正式仓位层；
    - 它的职责是“不给单票和总暴露失控”，不是替 trader 决定动作。
  - `Bayes posterior shrink / overlay`
    - 当前先不作为正式主依赖；
    - 先降级为 shadow / compare / diagnostics；
    - 等主链简化、输入契约稳定后，再判断是否重新纳入正式行为。

### 3.3 为什么“优秀设计”没转成优秀结果

- Bayes/Kelly、后验、Kelly cap 这些设计本身可以是优秀部件；
- 但当前链路里至少有 4 个落位问题：
  - 它们承担的是仓位缩放，不是策略主判断；
  - 它们后面还叠加了更强的预算/风险/拥挤约束；
  - 它们经常处在 `fail-closed` 的保守工作模式；
  - 它们的收益来源需要上游先给出足够好的交易机会，而当前机会先被别的模块压掉了。
- 人话：
  - 好的刹车系统，不会自动把发动机调得更强；
  - 如果前面已经不让车起步，再好的刹车也无法提升到达效率。

## 4. 目标结构：light formal 只保留什么，哪些必须修

### 4.1 推荐目标结构

- `raw RL` 负责：
  - 选股/候选标的判断；
  - 买卖方向判断；
  - 相对目标仓位意图；
  - 持仓续航/退出意图的主判断。
- `light formal` 只保留 3 类职责：
  - `trader 预算分配`
    - 给 `stable / trend / opportunistic / explorer` 分配当天可动用预算
  - `硬风控`
    - 全局不得新开仓
    - 只许卖不许买
    - 单票/组合不得突破硬上限
    - 现金、风险暴露、合规边界
  - `执行约束`
    - 把目标仓位转换成“今天先买/卖多少”
    - 一手约束
    - 缺价格/缺流动性时不下不可信订单
    - 订单可执行性与分批推进

- 为了避免新人实施时再次长出“第二策略脑”，这里再补 4 条硬边界：
  1. `formal` 不得新增 `raw` 没选中的股票
  2. `formal` 不得把 `raw` 的 `0 -> 正值 target` 改成新开仓
  3. `formal` 不得把同一 trader 的想法改写成账户层新的方向判断
  4. `formal` 若保留“少卖一点 / 晚卖一点”，也只能发生在：
     - 已持仓标的
     - 已触发正式签字的续航/止盈节奏规则
     - 不抬高账户总目标暴露
     - 不覆盖显式 `sell / stop_loss / risk_hard_limits`

### 4.1A 什么才算“有益补充”

- `light formal` 不是“凡是能让计划更像人工直觉就都可以保留”。
- 只有同时满足下面 4 条，才算对 `raw` 的有益补充：
  1. `不改选股`
     - 不新增 `raw` 没选中的股票
     - 不把 `raw=0` 的标的改成正式买入目标
  2. `不改方向`
     - 不把原本应持有/买入的意图改写成新的策略判断
     - 不把一个 trader 的想法挪成另一个 trader 的想法
  3. `只做限额、裁剪、排程`
     - 允许：预算限额、风险压降、执行分批、可成交性过滤
     - 不允许：借预算/现金利用率名义重做择时、择股、加减仓判断
  4. `补充行为必须可证明伤害更少`
     - 至少要能解释它减少了哪类真实伤害：
       - 超预算
       - 超风险
       - 不可执行订单
       - 过早止盈/过早减仓
     - 不能只因为“看起来更稳”就保留

- 当前唯一可以继续保留、且业务语义相对清楚的“正向补充”类型是：
  - `已签字的正式续航/止盈节奏`
  - 但边界必须再强调：
    - 只允许 `少卖一点 / 晚卖一点`
    - 不允许 `多买一点 / 新开一只 / 提高仓位上限`
    - 不得覆盖显式 `sell`、`stop_loss`、`risk_hard_limits`

- `trader 预算分配` 也必须按“限额器”理解：
  - 它负责回答“每个 trader 今天最多能动多少资金”
  - 不负责回答“谁今天更值得押注、应该替谁改想法”

- `执行约束` 也必须按“排程器”理解：
  - 它负责回答“今天先推进多少、哪些订单今天不能下”
  - 不负责回答“这只票值不值得继续拿、今天应不应该新增”

### 4.2 不应继续由 heavy formal 主导的职责

- 不应继续由 heavy formal 主导：
  - 再造一个独立策略脑；
  - 用大面积账户级规则重写 raw 的买卖方向；
  - 在非极端风险日普遍压低 raw 的目标表达；
  - 在多个模块重复做“该不该持有/该不该买入”的二次裁决。

### 4.3 对现有模块的收口方向

- `保留（正式骨架）`
  - `zservices/trading/team_seat_budget_snapshot_service.py`
    - 继续负责席位预算快照
  - `zservices/trading/team_account_exposure_service.py`
    - 继续负责账户级暴露/拥挤事实
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py`
    - 继续负责把预算/暴露事实装配进 `seat_state_snapshot`
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py`
    - 继续负责 A 股一手约束、现金可行性、卖先买后、订单可执行性
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_evidence_snapshot.py`
    - 继续只做证据收缩与展示，不做策略改写
- `重点减重（正式保留，但缩职责）`
  - `zservices/trading/trading_policy_service.py`
    - 当前问题最大；
    - 应优先收窄：
      - `desired` 持仓 carry-forward
      - 账户级 `target_position` 重写
      - `entry_threshold` 对新开仓的统一二次筛选
      - 通用 `take_profit_ladder`
      - `idle_cash_deployment`
      - `exposure entry score curve`
      - 其它非硬风控日的大面积策略性改写
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py`
    - 应保留：
      - `kelly_cap_only`
      - 市场状态仓位上限
      - fail-closed 的仓位护栏
    - 应收窄：
      - 把 `learning_intent_successor` 当成新的 target owner 的行为
      - 非必要的 target 语义重写
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py`
    - 应保留：
      - `max_trade_fraction_per_day`
      - 分批执行、卖先买后、urgency 调度
    - 应收窄：
      - `_LEARNING_INTENT_TRADER_STYLE_PROFILES`
      - 执行层里按 trader 再次缩放 `target/urgency` 的行为
- `有条件保留（必须写清正式边界，否则继续降级）`
  - `trading_policy_service.py` 中的 `idle_cash_deployment`
    - 只允许作为 `日内买入换手上限放松器`
    - 前提必须同时满足：
      - `raw` 当天本来就已经有买入意图
      - 不新增股票
      - 不提高单票 `target_position`
      - 不提高 `target_gross_exposure_after_policy_cash`
    - 人话：
      - 它可以决定“今天把已有想买的票多推进一点”，
      - 不能决定“今天应该因为现金多而额外更看多”
  - `trading_policy_service.py` 中的 `continuation_policy_v1`
    - 只允许保留 `take_profit_slowdown_only`
    - 不允许升级成：
      - 新开仓
      - 加仓
      - 提高仓位上限
      - 覆盖显式卖出/止损/硬风控
- `待证据审计后决定保留还是降级`
  - `trading_policy_service.py` 中的 `entry_threshold`
    - 当前更像“统一二次入场裁决”，不是纯预算/执行约束
    - 若不能证明它主要减少不可执行订单或极差入场质量，而不是吃掉 RAW alpha：
      - 应降级为 `shadow / diagnostics-only`
  - `trading_policy_service.py` 中的通用 `take_profit_ladder`
    - 当前更像“账户层统一卖赢规则”
    - 它不是硬风控，也不是预算层
    - 若不能证明它确实降低真钱伤害、且没有系统性卖飞赢家：
      - 应降级，正式只保留 `stop_loss + continuation_slowdown`
- `降级为 shadow / research-only / diagnostics-only`
  - `trading_policy_service.py` 中的 `market_fact_shadow_advice*`
    - 只保留证据说明，不直接驱动正式 apply
  - `trading_policy_service.py` 中的 `reserve_release_extra_gross_exposure_by_risk`
    - 已退出正式行为路径；继续只保留 diagnostics/readback
  - `trading_policy_service.py` 中的 `exposure_entry_score_curve_by_risk`
    - 已退出正式行为路径；继续只保留 diagnostics/readback
  - `trading_plan_generation_service_position_sizing.py` 中的 `bayes_kelly_sizing_overlay_v0`
    - 继续保留为研究/对比模式，不作为正式默认行为
  - 不能稳定证明收益/回撤改善的 apply 候选
    - 先降级只读，再决定是否删除
- `当前可进入退役候选，但不能立即删除`
  - `continuation_shadow_v1` 旧兼容别名
    - 当前仍有 README / PROJECT_CONTRACTS / UI / tests / diagnostics 消费者；
    - 必须先迁移这些消费者，再删除兼容写法

### 4.4 对 4 类争议能力的当前决策

- 这轮 downstream 收口，不应被理解成“只减不修”。
- 更准确的执行口径应是：
  - `删掉不该存在的第二策略脑`
  - `修好必须继续保留的正式骨架`
  - `把不成熟但可能有价值的能力降级到 shadow/research`

- `A. TradingPolicy 会重写 target`
  - 当前判断：`部分合理，但当前范围过大，必须收窄并修`
  - 允许继续保留的 target rewrite：
    - 硬风控导致的压降/清零
    - 已明确签字的正式退出纪律
    - 预算/暴露上限导致的硬裁剪
  - 不应继续保留的 target rewrite：
    - 非极端日的大面积账户级重写
    - 用 policy 代替 trader/RL 判断“该不该继续拿、该不该买更多”
    - 按账户级统一规则把不同 trader 意图双向改写
  - 结论：
    - 这是 `P3` 第一优先级；
    - 不是先修成“更聪明的 TradingPolicy”，而是先修成“更窄、更少管闲事的 TradingPolicy”。

- `A.1 TradingPolicy 的 idle_cash_deployment`
  - 当前判断：`可以保留，但只能做 turnover relax，不得继续长成 exposure/target 重写器`
  - 代码现实已经支持的正确方向：
    - 目前它主要放松的是 `max_daily_turnover_buy`
    - `reserve_release_extra_gross_exposure_by_risk` 已退回 diagnostics-only
  - 文档口径必须同步钉死：
    - 允许它“把已有 raw 买入意图多执行一点”
    - 不允许它“因为现金多，所以正式层替 raw 再次决定更激进”
  - 结论：
    - 这是 `保留但限权`，不是下一刀直接物理删除的对象

- `A.2 TradingPolicy 的 entry_threshold`
  - 当前判断：`边界不清，偏像第二次入场裁决`
  - 原因：
    - 它会对 `raw` 已给出的新开仓目标再做统一门槛筛掉
    - 这更接近“该不该买”而不是“预算够不够、能不能执行”
  - 当前推荐：
    - 先把它列入 `P3-PR1` 审计清单；
    - 若缺少强证据证明它主要减少的是真实执行伤害，就降级为 `shadow / diagnostics-only`
  - 结论：
    - 它不应再被默认视为 light formal 天然保留项

- `A.3 TradingPolicy 的通用 take_profit_ladder`
  - 当前判断：`边界也不清，且有较大概率直接伤害 RAW 持赢能力`
  - 原因：
    - 它是账户层统一卖赢规则
    - 它不是硬风控，也不是预算器
    - 现有 2 年主证据没有证明 heavy formal 因此换来更好回撤
  - 当前推荐：
    - 正式优先保留 `stop_loss`
    - `take_profit_ladder` 进入专项审计
    - 若证据不足，则把正式保留范围收窄成：
      - `stop_loss`
      - `continuation_policy_v1.take_profit_slowdown_only`
  - 结论：
    - 这是方案里此前最容易被忽略、但对保留 RAW alpha 很关键的一刀

- `B. PositionSizing 有时退化成 shadow`
  - 当前判断：`这不是简单 bug，而是当前职责设计本身不稳；不建议强修现状，应改职责`
  - 已确认事实：
    - 当前正式配置是 `apply_mode_requested = enforce`
    - 但在 2 年主证据里，进入该模块的 137 天全部以 `degraded -> shadow` 收场
    - 主因不是配置写成 shadow，而是：
      - `missing_learning_intent_successor_target`
      - `learning_intent_governed_apply_guard_blocked`
  - 正确决策不是：
    - 先想办法把 `learning_intent_successor_v1` 强行补齐成正式 target owner
  - 当前更优决策是：
    - 让 PositionSizing 退回“仓位上限 / 波动率 cap / 市场状态 cap”的纯仓位层；
    - 不再让它承担新的 target 所有权迁移。
  - 结论：
    - `learning_intent_successor_v1` 作为正式 target owner 不修主线、降级；
    - `PositionSizing` 作为 cap layer 保留并修稳。

- `C. RebalanceScheduler 大量 fallback`
  - 当前判断：`fallback 本身不是罪，问题是正式主路径不该长期依赖 fallback；要么修成单主路径，要么降级`
  - 已确认事实：
    - 当前正式配置是 `learning_intent_successor_v1 + enforce`
    - 但 2 年主证据里：
      - `111` 天回退到 `static_urgency_v1`
      - `26` 天只做 `urgency_only_after_target_guard_blocked`
  - 最差决策是：
    - 直接删除 fallback
    - 因为那会把缺字段日直接变成不可执行计划
  - 当前更优决策：
    - 如果继续保留 successor urgency 正式行为：
      - 必须先做到字段覆盖稳定、契约单一、100% 可读，再移除 fallback
    - 如果不保留 successor urgency 正式行为：
      - 就把 `static_urgency_v1` 收回为正式单主路径
      - successor urgency 降级为 diagnostics/shadow
  - 当前推荐：
    - 短中期先用单一、稳定的执行节奏主路径；
    - 不让 scheduler 再承担“候选行为半发布”的复杂状态机。

- `D. 不同 trader 被账户层双向重写`
  - 当前判断：`不合理，必须改`
  - 人话：
    - trader 差异应该主要来自：
      - 上游 RL/选股/持仓判断
      - 席位预算分配
    - 不该主要来自账户层再做一次“你多一点、你少一点、你换个 target”
  - 当前最佳决策：
    - formal 可以决定“每个 trader 今天最多能动多少预算”
    - formal 可以决定“哪些交易不能做”
    - formal 不应继续决定“stable/explorer/trend/opportunistic 的想法谁该被账户层重新改写成另一个想法”
  - 结论：
    - 这是当前 downstream 最像“第二策略脑”的部分；
    - 应进入第一批减重/修边界任务。

## 5. 非目标

- 不立即物理删除全部 `formal` 模块。
- 不把 `default` 入口退役和 downstream 收口绑成一刀。
- 不新建第二套 `raw-only` 正式计划生成器。
- 不新建第二套回测/compare 平台。
- 不在没有分层验证前，把“raw 更强”直接升级为“正式只用 raw”。

## 6. 当前阶段判断

### 6.1 已完成

- `raw vs formal` 默认 compare 口径已收口到 `snapshot_aligned`
- 分段 prepare 方案已跑通 2 年长窗，修复了之前长进程隐性失败
- 已修复旧版 `snapshot_aligned_01` 的有效窗口截断
- 已补齐当前 2 年 `snapshot_aligned_02` 顶层 summary 落盘
- 已拿到完整 2 年主证据：`raw` 收益高于 `formal`，且最大回撤不更差
- 已确认 `trade_count` 口径与“被压制但成交次数更多”并不矛盾
- 已确认当前主问题不是 Bayes/Kelly 本身，而是 heavy formal 职责过厚、策略性改写过多

### 6.2 仍待完成

- 多市场状态分层
  - 已完成首版方向性结论；
  - 待补的是：如进入 P3 前，是否还需要按当前 `snapshot_aligned` 主链同口径重算一次
- 极端回撤期分层
  - 已完成当前 2 年主证据口径下的首版回撤段审计；
  - 待补的是：把“哪些保护应保留”进一步映射到具体模块/规则
- 按 trader 分层
  - 已完成按 `owner_trader` 的计划层改写画像；
  - 待补的是：如后续仍有争议，再补更重的席位级已实现 PnL 归因，而不是现在就扩链
- 执行现实性补充审计
  - 目标不是重说“raw 零成本”，而是补清：
    - 当前离线 compare 已包含哪些统一成本/成交假设；
    - 仍缺哪些 live execution 风险（如真实冲击、部分成交、停牌/板限制漂移）
- downstream 模块清单
  - 已产出首版真实文件归档清单；
  - 待补的是：删除候选的消费者迁移顺序与最小回滚卡

### 6.3 当前允许下的业务判断

- 现在已经可以下的判断：
  - 当前 2 年主证据窗口支持：`raw` 比当前 `formal` 更赚钱；
  - 当前 2 年主证据窗口支持：`formal` 没有用更差的收益换来更好的最大回撤；
  - 当前正式链不该继续让 heavy formal 充当第二策略脑；
  - 下一步应做 `light formal`；
  - `Bayes/Kelly` 不应被误当成“解决 heavy formal 失效”的主药方。
- 现在还不能直接下的判断：
  - “以后正式链完全只用 raw”
  - “formal 所有模块都应删除”
  - “所有市场状态下 raw 都比 formal 好”
  - “当前主证据已经足够支持立刻进入 P3 正式主链减重编码”

## 7. 反脑裂规则

### 7.1 主链规则

- 正式唯一交易计划入口继续保持：
  - `zservices/trading/trading_plan_generation_service.py`
- 不允许：
  - 新建 `raw_trading_plan_generation_service.py`
  - 新建 `light_formal_plan_mainline.py`
  - 新建第二套正式 default/final 入口

### 7.2 研究规则

- `raw vs formal` compare、分层诊断、极端期审计继续走隔离研究链。
- 研究输出优先写：
  - `temp/`
  - namespaced `runtime_data/*__<channel>.json`
- 不允许研究结果直接覆盖：
  - `runtime_data/accounting/*`
  - `reports/trader_plans/*`
  - 正式 `*_last.json`

### 7.3 职责收口规则

- 只允许在现有模块上做“减重、迁移、降级、删冗余”。
- 不允许为了做 `light formal` 再造新的中间层平台。
- 如果某能力只是解释强、行为弱：
  - 优先降级为 `diagnostics / shadow / research-only`
  - 不要继续保留 `apply` 幻觉。

### 7.4 实施前路径规划（必须先钉死）

- 这个问题可以在实施前先解决，而且必须先解决。
- 目标不是“所有任务都不共享任何目录”；
  - 而是把 `正式主链`、`研究长跑`、`本轮减重验证` 三类写路径彻底分开。

- `A. 正式主链路径`
  - 继续只认：
    - `reports/trader_plans/<plan_date>/`
    - `runtime_data/accounting/`
    - 正式 `runtime_data/*_last.json` / `*_history/`
  - `fix-downstream-1` 编码期不得新增第二套正式计划根。
  - `app` 容器内的页面验证、单测、短验证不得把候选结果写回这些正式根。

- `B. 研究长跑路径`
  - 长窗 compare / replay / A/B 继续优先写：
    - `temp/<research_name>_<window>_<trace_id>/`
  - 命名至少包含 4 段：
    - `业务名`
    - `日期窗口`
    - `口径`
    - `序号或 trace_id`
  - 例如：
    - `temp/raw_intent_vs_formal_long_window_compare_20240603_20260602_snapshot_aligned_03/`
    - `temp/fix_downstream_1_replay_20240603_20260602_formal_light_pr1_01/`
  - 原则：
    - 不复用正在运行中的旧 `sandbox_root`
    - 不把新实验写进历史成功样本目录
    - 同一实验续跑只允许复用自己的目录

- `C. 本轮 fix-downstream-1 验证路径`
  - 本轮正式主链减重后的验证，统一单独收口到：
    - `temp/fix_downstream_1/`
  - 推荐二级结构：
    - `temp/fix_downstream_1/replay_<window>_<change_tag>/`
    - `temp/fix_downstream_1/compare_<window>_<change_tag>/`
    - `temp/fix_downstream_1/probes_<change_tag>/`
  - `change_tag` 建议直接用：
    - `trading_policy_pr1`
    - `position_sizing_pr2`
    - `rebalance_scheduler_pr3`
  - 人话：
    - 以后看目录名，就能立刻知道“这是 fix-downstream-1 哪一刀的验证产物”。

- `D. runtime_data 内允许写什么`
  - 如果本轮验证必须写 `runtime_data/`，只允许写：
    - namespaced runtime 文件
    - namespaced research latest/history
  - 命名必须带 channel，例如：
    - `production_aligned_replay_runtime__fix_downstream_1_pr1.json`
    - `production_aligned_replay_last__fix_downstream_1_pr1.json`
  - 不允许写：
    - 无 channel 的研究 runtime
    - 冒充正式 `*_last.json`
    - 覆盖正式 `runtime_data/accounting/`

- `E. 容器分工`
  - `app`：
    - 代码修改后的单测、页面验证、短命令
  - `scheduler_iofast`：
    - 长 replay、长 compare、重 I/O 研究任务
  - 原则：
    - 不在 `scheduler_iofast` 仍有长任务运行时，再随手开启另一组重 I/O 验证
    - 本轮编码与单测可以先走 `app`，等长任务空出后再跑 P3 对照验证

- `F. 锁与并发纪律`
  - `run_raw_intent_vs_formal_long_window_compare.py` 当前只保证：
    - 同一 `sandbox_root` 不并发互踩
  - 它不保证：
    - 不同 sandbox 之间没有 I/O 争抢
    - 不同研究任务不会让人读错目录
  - 所以本轮纪律必须是：
    - `一个长任务 = 一个独立 sandbox_root`
    - `一个 change_tag = 一组独立验证目录`
    - `未结束任务的 sandbox_root 不复用`

- `G. 进入 P3 前的落地动作`
  - 在真正开始 `P3-PR1` 编码前，先做 3 件事：
    1. 选定本轮 `change_tag`
    2. 预登记将使用的 `temp/` sandbox_root
    3. 如需 runtime 通道文件，先定好 `__channel` 名称
  - 这 3 件事必须写进：
    - PR 说明
    - 本文档对应实施记录
  - 目的：
    - 防止后面出现“代码改对了，但验证产物目录乱了、旧目录被误读成新结果”。

## 8. 分阶段实施计划

### 8.1 P0 compare 口径修复

- 状态：`已完成`
- 已完成工作：
  - `snapshot_aligned` 成为主结论口径
  - 长窗分段 prepare 跑通
  - 修复长跑中隐性失败与静默截断问题
  - compare 路径已补计划日缓存，显著减少重复扫描计划根目录的 I/O
  - 同一 `sandbox_root` 已补 no-overlap 锁，避免并发互踩产物
  - 已补 `compare_only` 续跑能力，失败后可复用已有 `round1/round2` 产物
- 当前统一入口：
  - `tools/run_raw_intent_vs_formal_long_window_compare.py`

### 8.2 P1 2 年主证据完成

- 状态：`已完成`
- 已完成工作：
  - 重新生成 `snapshot_aligned_02` 目录
  - 修复 `round1 paper -> round2 snapshot -> compare` 全链覆盖
  - 补齐顶层 `raw_intent_vs_formal_long_window_compare_last.json`
  - 产出完整 2 年主证据：`raw +33.42%`，`formal +23.52%`
- 当前产出：
  - 已拿到完整 2 年 `snapshot_aligned` 可信主证据
  - 已确认旧目录 `_01` 只能保留为问题复盘样本，不再当主结论入口
- 仍待补充：
  - 补一版“离线 compare 已覆盖的执行成本 / 尚未覆盖的 live execution 风险”短审计

### 8.3 P2 light formal 设计收口

- 状态：`已完成设计，待编码`
- 目标：
  - 把 future-state 明确到可以开始编码的粒度
- 结论：
  - `light formal = trader预算分配 + 硬风控 + 执行约束`
  - `raw RL = 选股 + 方向 + 相对目标仓位 + 主退出/续航判断`

### 8.4 P2.5 编码前强制前置项

- 状态：`已完成首版，待执行现实性补充审计`
- 这是正式进入 P3 之前必须完成的前置层，不允许跳过
- 当前已交付的 4 份结果：
  1. `多市场状态分层结论`
  2. `极端回撤期结论`
  3. `按 trader 分层结论`
  4. `downstream 模块保留/减重/降级清单`
- 当前仍需补的第 5 份结果：
  5. `执行现实性补充审计摘要`
- 至少满足以下条件后，才允许进入 P3：
  - 能说明 `raw` 的主要超额收益来自哪些状态；
  - 能说明哪些保护在极端期确实有价值、不能动；
  - 能指出至少 1 个“减掉后最可能高收益、且职责边界清楚”的具体行为抓手；
  - 能说清这次改动碰到的真实文件和测试，而不是停留在抽象口号。

### 8.5 P3 正式主链减重迁移

- 状态：`前置条件未满足，暂不开始`
- 实施顺序建议：
  1. 先收口 `trading_policy_service` 的策略性改写边界
  2. 再收口 `position_sizing / execution` 里非必要的策略性改写
  3. 最后清理残留 diagnostics/apply 开关
- 每轮改动纪律：
  - 每轮只改一个行为抓手；
  - 每轮都要能回答“这次删掉的是哪一层二次策略判断”；
  - 每轮都要能回退到上一版正式口径。

### 8.5A P3 推荐拆单顺序（新人按这个顺序执行）

- `P3-PR1：TradingPolicy 边界收窄`
  - 目标：
    - 先砍掉最像“第二策略脑”的账户级 target rewrite
  - 推荐首刀二选一：
    - `desired` 持仓 carry-forward
    - 非极端日账户级 `target_position` 重写
  - 同步要求：
    - 改代码
    - 补/改 `test_trading_policy_service.py`
    - 补 `light_formal_boundary_guard`
    - 同步 README / PROJECT_CONTRACTS 中相关业务口径
  - 完成标准：
    - 非极端风险日，不再出现无明确硬理由的大面积账户级 target 改写

- `P3-PR2：PositionSizing 收回纯仓位层`
  - 目标：
    - 保留 `kelly_cap_only / volatility cap / market-regime cap`
    - 停止把 `learning_intent_successor_v1` 当成正式 target owner
  - 同步要求：
    - 改 `trading_plan_generation_service_position_sizing.py`
    - 补 position sizing 单测
    - 同步 PROJECT_CONTRACTS 对 `mode_effective / apply_mode_effective` 的解释
  - 完成标准：
    - PositionSizing 正式职责只剩“cap / shrink / fail-closed risk guard”

- `P3-PR3：RebalanceScheduler 收回单主路径`
  - 目标：
    - 明确正式只保留 1 条执行节奏主路径
    - successor urgency 若证据不足则降级，不再长期半发布
  - 推荐默认：
    - 若 upstream 覆盖率未达 100%，正式回到 `static_urgency_v1`
  - 同步要求：
    - 改 `trading_plan_generation_service_rebalance_scheduler.py`
    - 补 scheduler 边界测试
    - 同步 evaluation entrypoints / docs 说明 fallback 的最终处理
  - 完成标准：
    - 正式计划不再长期依赖 `fallback_to_static_urgency_v1_*` 作为常态

- `P3-PR4：清理影子/兼容残留`
  - 目标：
    - 清理已不再承担正式行为的候选 apply 开关、兼容字段、旧读法
  - 首批候选：
    - `continuation_shadow_v1` 兼容别名
    - 研究专用 `bayes_kelly_sizing_overlay_v0` 的正式存在感
  - 同步要求：
    - 迁移 UI / tests / docs / diagnostics 消费者
    - 更新 README / PROJECT_CONTRACTS / 页面读法
  - 完成标准：
    - 正式主链读法与代码实际行为一致，不再靠兼容名维持假稳定

### 8.6 P4 废弃代码 / 脚本清理

- 状态：`待开始`
- 目标：
  - 清理已退役、无消费者、只会制造认知噪音的 downstream 历史残留
- 原则：
  - 先禁新写，再迁移消费者，再删代码；
  - 没有消费者确认，禁止删；
  - 没有回滚点，禁止删。

## 9. 测试与回归保护

### 9.1 当前必须保留并扩展的测试

- compare 研究链：
  - `tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py`
  - 保护点：
    - 默认主结论口径必须是 `snapshot_aligned`
    - 研究链必须继续走隔离 `round1 -> paper -> round2 -> compare`
    - 同一 `sandbox_root` 不得并发互踩
    - `compare_only` 续跑不得偷偷重跑前两轮
    - 不得误写正式账本与正式计划目录
- replay 产物稳定性：
  - `tests/unit/zservices/test_production_aligned_replay_service.py`
  - 保护点：
    - `prepare_only` 分段行为
    - `error_samples / error_type_counts` 留痕
- seat/预算/执行主骨架：
  - `tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`
  - `tests/unit/zservices/test_trading_plan_order_builder.py`
  - `tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py`
- policy 行为层：
  - `tests/zservices/trading/test_trading_policy_service.py`
  - `tests/unit/zservices/test_trading_policy_cash_deployment.py`

### 9.2 后续必须新增的测试保护

- `light_formal_boundary_guard`
  - 保护点：
    - `TradingPolicy` 不得再直接接管 raw 的策略方向判断
    - 新字段只能是预算/硬风控/执行约束证据
- `downstream_module_inventory_guard`
  - 保护点：
    - 每个拟减重模块必须有：
      - 当前职责
      - 目标职责
      - 正式消费者
      - 回滚方式
    - 不允许只写“大方向减重”，不落到真实文件
- `raw_intent_preservation_tests`
  - 保护点：
    - 非极端风险日，formal 不得无证据把 raw 大面积压成 `0`
    - 预算不足、风险阻断、执行不可行三类原因必须可区分
- `research_path_isolation_tests`
  - 保护点：
    - 长窗 compare 只写 sandbox
    - 不得误写正式 `runtime_data/accounting/`、`reports/trader_plans/`

### 9.2A 每个 P3 PR 的最小同步动作

- 每个正式改动 PR 至少同步 5 件事：
  1. `代码`
  2. `单测/集成测试`
  3. `README`
  4. `docs/architecture/PROJECT_CONTRACTS.md`
  5. `docs/howto/evaluation_entrypoints.md`
- 如改到职责边界判断、fallback 语义、正式/影子切换点：
  - 还必须同步：
    - 相关实现文件内的短注释
    - 注释里的正式职责、人话读法、降级原因
  - 原则：
    - 注释只解释“为什么这里仍保留/为什么这里降级”
    - 不重复代码表面行为
- 如改到页面展示口径：
  - 还必须同步：
    - `zui` 对应展示适配器
    - 页面测试
- 如改到兼容字段或 diagnostics 名称：
  - 还必须同步：
    - 旧消费者迁移说明
    - 删除前回滚方法

### 9.3 测试修改纪律

- 不允许为了让 heavy formal 旧测试继续通过，而反向保留已决定退役的旧行为。
- 测试应服务于：
  - `raw 主导`
  - `formal 变薄`
  - `研究/正式边界稳定`

## 10. 废弃代码 / 脚本安全清理计划

### 10.1 可以进入候选退役清单的对象

- 旧 compare 主结论口径：
  - `single_seed`
  - 允许保留一段时间做诊断，不再允许当默认正式证据
- 旧兼容诊断别名：
  - `continuation_shadow_v1`
  - 先迁移 UI / docs / tests / diagnostics 消费者，再删除
- 长期未证明增益、且本质属于第二策略脑的 apply 行为：
  - 先降级成 `shadow / diagnostics`
  - 再评估是否物理删除
- 研究专用仓位 overlay：
  - `bayes_kelly_sizing_overlay_v0`
  - 保留研究入口，但不应继续扩大正式 apply 存在感
- heavy formal 历史文档入口：
  - 只保留 archive
  - 不再冒充当前实施入口

### 10.2 删除前必须满足的条件

- 明确无正式消费者；
- README/docs 已移除当前入口引用；
- 有替代入口；
- 有最小回滚方式；
- 对应测试已改成保护新口径；
- 至少经历一轮研究验证，确认删除后不影响现行工作流。

### 10.3 当前不建议直接删除的对象

- `default` 计划入口
  - 当前仍是正式下游入口别名，不建议与本轮 downstream 收口绑成一刀
- `order_builder / rebalance_scheduler`
  - 这是 light formal 天然骨架，不应误删
- `seat_state_snapshot / team_seat_budget`
  - 这是预算与执行约束的正式事实来源，应保留

## 11. 当前阶段任务清单

- `[已完成]` 修正 `raw vs formal` 主 compare 口径为 `snapshot_aligned`
- `[已完成]` 修正长窗分段 prepare 与异常留痕
- `[已完成]` 修正 compare 路径重复扫描计划根目录的性能问题
- `[已完成]` 补同一 sandbox 的并发锁保护
- `[已完成]` 补 `compare_only` 失败续跑能力
- `[已完成]` 定位当前 2 年 snapshot_aligned 证据链的有效窗口截断
- `[已完成]` 撤回旧版“2 年 full coverage + raw 胜出”的错误写法
- `[已完成]` 明确 `trade_count` 更高不代表 formal 更敢做交易
- `[已完成]` 明确 `Bayes/Kelly` 不是当前主问题核心
- `[已完成]` 明确下一步方向不是“删 formal”，而是“改成 light formal”
- `[已完成]` 修复 round1 paper 有效窗口只从 `2025-04-28` 开始的问题
- `[已完成]` 补齐 2 年 snapshot_aligned 顶层 summary 落盘
- `[已完成]` 产出当前可信 2 年主证据：raw `+33.42%` vs formal `+23.52%`
- `[已完成]` 输出多市场状态分层首版结论
- `[已完成]` 输出极端回撤期首版结论
- `[已完成]` 输出按 trader 的计划层改写画像
- `[已完成]` `P3-PR1` 首刀：`exposure_entry_score_curve_by_risk` 退出正式行为路径，只保留 diagnostics/readback
- `[已完成]` `P3-PR1` 第二刀：显式 `target_position=0` 的 held 退出意图不再被 `TradingPolicy` carry-forward 续持
- `[已完成]` `P3-PR1` 第三刀：`reserve_release_extra_gross_exposure_by_risk` 退出正式行为路径，只保留 diagnostics/readback
- `[已完成]` `P3-PR1` 第四刀：`entry_threshold` 退出正式阻断行为，只保留 diagnostics/readback，正式不再把 upstream 新买入直接清零
- `[已完成]` `P3-PR1` 第五刀：`take_profit_ladder` 退出正式行为路径，只保留 diagnostics/readback，正式不再用统一账户层规则提前卖赢家
- `[待完成]` 补一版“离线 compare 已覆盖的执行成本 / 尚未覆盖的 live execution 风险”短审计
- `[已完成]` 输出现有 downstream 模块的保留/减重/降级首版清单
- `[已完成]` 设计并补齐 `light formal boundary guard` 首版测试（已覆盖 exposure curve 退役、显式 zero-target 不得被续持、reserve_release 不得抬高正式仓位）
- `[已完成]` 明确 `idle_cash_deployment` 的正式边界只剩“turnover relax”，不得再抬高正式 target exposure
- `[已完成]` 审计 `entry_threshold` 属于第二次入场裁决，并已降级为 diagnostics-only
- `[已完成]` 审计通用 `take_profit_ladder` 属于账户层统一卖赢规则，并已降级为 diagnostics-only
- `[待完成]` 依据分层证据决定哪些 `TradingPolicy` 行为降级为 shadow 或删除
- `[待完成]` 同步 README / PROJECT_CONTRACTS / evaluation entrypoints 的新口径

## 11.1 当前最高收益优先项

- 优先项 1：补 `执行现实性补充审计`
  - 原因：现在最容易被误读的地方，不是“raw 是否更优”，而是“当前 compare 已经覆盖了哪些执行现实，没覆盖哪些”
- 优先项 2：从 `trading_policy_service` 选 1 个最窄的正式行为抓手进入编码
  - 推荐从：
    - `desired` 持仓 carry-forward
    - `exposure entry score curve`
    - 非极端日的账户级 `target_position` 重写
    - `entry_threshold` / `take_profit_ladder` 的去正式化审计
  - 不推荐从：
    - 同时改 `budget + position_sizing + rebalance_scheduler + order_builder`
- 优先项 3：补 `light formal boundary guard` 测试
  - 原因：
    - 没有这层保护，后续很容易一边说“formal 变薄”，一边又把策略判断偷偷写回下游

## 11.2 `/goal 完成fix-downstream-1实施` 的完成标准

- 如果后续直接用：
  - `/goal 完成fix-downstream-1实施`
- 则目标完成不应被理解成“只改了几处代码”；
- 必须至少同时满足下面 6 条：
  1. `P3-PR1 ~ P3-PR3` 已完成，且主链职责边界收口到文档口径
  2. `TradingPolicy / PositionSizing / RebalanceScheduler` 的正式职责已与本文 `4.3 / 4.4` 一致
  3. `light_formal_boundary_guard` 与相关回归测试已补齐并通过
  4. `README / PROJECT_CONTRACTS / evaluation_entrypoints` 已同步为新口径
  5. 页面/UI/diagnostics 不再继续用旧名词误导正式行为
  6. 至少完成一轮基于新主链的 compare / replay 验证，确认：
     - 没有重新长出第二策略脑
     - RAW 优势没有被无意义吃掉

- 反过来说，以下情况都不应标记 `/goal` 完成：
  - 只完成方案文档
  - 只做研究链，不改正式主链
  - 只删代码，不补契约/测试
  - 只改代码，不核对 RAW 优势是否被保住

## 12. 当前唯一推荐方向

- 推荐方向：
  - 保留正式单主链；
  - 不新造第二套 raw 主链；
  - 尽量保留 RAW 的 alpha 表达；
  - 让 formal 退回到预算、硬风控、执行约束三件事。
- 人话：
  - 让会挑股票、会判断方向的模块负责“想法”；
  - 让 formal 负责“别超预算、别越风险线、别下不可执行订单”；
  - 不要再让 formal 在大多数正常交易日里替 RL 重做一遍策略判断。
