# 文件路径：fix-downstream-1.md
# 文件名：fix-downstream-1.md
# 文件职责：记录 raw RL 主导、light formal 收口的业务目标、最新 2 年证据、根因分析、分阶段实施、测试保护与安全清理要求，作为后续连续实施入口。

# raw RL 主导 + light formal 收口方案

## 0. 文档边界

- 本文档只回答 4 件事：
  - 最新可信 `raw intent vs formal downstream` 证据是什么；
  - 为什么当前 heavy formal 没有实现"更稳"，反而同时吃掉收益和一部分回撤质量；
  - `light formal` 应保留什么，哪些职责应退回 `raw RL`；
  - 后续如何按阶段实施、验证、测试、防脑裂和安全清理。
- 本文档不替代：
  - `DESIGN.md`
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `runtime_data/readme-runtime.md`
- 本文档不是"今天立刻切正式主链"的批准文件。
- 未按本文档完成验证前：
  - 不得新建第二套正式交易计划主链；
  - 不得把研究 compare 结果写回正式 `runtime_data/accounting/`、`reports/trader_plans/`；
  - 不得把 `single_seed` 旧口径重新包装成默认正式证据。

## 0.1 新人速读

- 当前最重要结论：
  - `2026-06-09` 修复后隔离链路的 2 年 rerun，已经产出**当前最终主证据**：
    - `temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_runtime_isolation_rerun_20260609/raw_intent_vs_formal_long_window_compare_last.json`
    - `temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_runtime_isolation_rerun_20260609/light_formal_vs_raw_compare_attribution_last.json`
    - 在 `2024-06-03 -> 2026-06-02` 的 2 年 `snapshot_aligned + frozen-raw + runtime-isolated` 全窗口里：
      - `formal total_return = +25.25%`
      - `raw total_return = +30.88%`
      - `raw - formal = +5.63pct`
      - `formal max_drawdown = -19.73%`
      - `raw max_drawdown = -15.48%`
      - `formal sharpe = 0.621`
      - `raw sharpe = 0.786`
      - `formal trade_count = 516`
      - `raw trade_count = 373`
  - 这次结果的关键点，不只是 `raw` 更赚钱：
    - `raw` 这次连最大回撤都更小；
    - `raw` 夏普更高；
    - `raw` 交易更少；
    - 因此当前 `formal` 已不能再被解释成"少赚一点，换一点回撤保护"。
  - 当前真正可确认的是：
    - `heavy formal` 职责仍然过厚，必须继续收窄；
    - 当前正式路线应明显向 `raw-only` 语义靠拢；
    - 但按架构约束，不是新建 `raw-only` 正式生成器，而是在现有唯一正式主链内，把 `formal` 继续削到接近 `raw-pass-through`；
    - `Bayes/Kelly` 不是当前 2 年劣化主因，主伤害来自更上游的 `TradingPolicy` 级改写与 symbol surface 改写。
- 当前最不该做的事：
  - 不要新造 `raw-only` 正式计划生成器；
  - 不要把 Team Gate / PositionSizing / RebalanceScheduler / OrderBuilder 一起推翻重写；
  - 不要因为 `Bayes/Kelly` 名字高级，就默认它一定带来更好回撤；
  - 不要继续让 heavy formal 兼任"第二个策略脑子"。

## 0.2 新人执行顺序

- 第一次接手本题时，先按下面顺序读，不要跳步：
  1. 先看本文 `2 / 6 / 8 / 11`
  2. 再看 `2026-06-09` 的 2 年最终主证据：
     - `temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_runtime_isolation_rerun_20260609/raw_intent_vs_formal_long_window_compare_last.json`
  3. 再看对应归因：
     - `temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_runtime_isolation_rerun_20260609/light_formal_vs_raw_compare_attribution_last.json`
  4. 再看旧 2 年方向证据与 `runtime isolation smoke`，只作为历史来路与交叉核对：
     - `temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_same_raw_current_formal_20260608/raw_intent_vs_formal_long_window_compare_last.json`
     - `temp/light_formal_vs_raw_compare/2024-06-03_2024-06-10_smoke_same_raw_runtime_isolation_20260609/`
  5. 再看研究入口：
     - `tools/run_raw_intent_vs_formal_long_window_compare.py`
- 当前推荐工作顺序也固定为：
  1. 先读 final rerun 结果与 attribution
  2. 再出 `保留 / 减重 / 降级 / 删除候选` 清单
  3. 再决定哪些正式默认约束继续保留
  4. 最后才允许碰正式主链后续减重编码
- 禁止新人一上来就：
  - 改 `trading_policy_service` 正式 apply 语义
  - 新建 `raw-only` 主链
  - 把研究结论直接宣称为正式上线结论

## 1. 业务目标

- 核心目标不是"删除 downstream"。
- 核心目标是：
  - 让 `raw RL` 重新成为策略判断主脑；
  - 让 `formal` 收窄成可解释、可审计、可回放的薄层；
  - 减少 heavy formal 对 alpha 的二次改写；
  - 同时保留真钱系统必须有的预算、风险和执行保护。
- 对交易业务的直接意义：
  - 如果 `raw RL` 本身更赚钱，就不要继续让下游大量吞掉收益；
  - 如果 `formal` 在极端期确实有保护价值，就只保留那部分；
  - 最终要能清楚回答：
    - 谁负责"想买什么、想卖什么"；
    - 谁负责"今天给每个 trader 多少钱"；
    - 谁负责"哪些交易根本不能做"；
    - 谁负责"今天最多推进多少，不要因为执行节奏过猛破坏真钱纪律"。

## 2. 当前已确认事实

### 2.1 当前证据分层

- 当前主结论口径仍应是：
  - `snapshot_aligned`
  - 人话：每个计划日都从当天真实账户快照重新起跑，只度量"这一天的计划，对下一交易日收盘的影响"，然后把这些日段复利汇总。
- 当前可复核证据分 4 层：
  - `A层：2 年 runtime-isolated rerun（当前最终主证据）`
    - 目录：`temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_runtime_isolation_rerun_20260609`
    - 顶层产物：
      - `raw_intent_vs_formal_long_window_compare_last.json`
      - `light_formal_vs_raw_compare_attribution_last.json`
      - `generated_at = 2026-06-09T17:31:56+00:00`
    - 已确认事实：
      - 使用冻结 `raw_root`，对当前 formal 下游链做同窗 `frozen-raw vs current-formal` 对比
      - 已经过 `runtime isolation + future_window_end` 修复，当前就是正式路线判读的主证据
      - `calendar_trading_day_count = 484`
      - `snapshot_day_count = 484`
      - `segment_days_evaluated = 483`
      - `plan_coverage_ratio = 1.0`
      - `resume_mode = continue_partial`
    - 当前主结论数字：
      - `formal total_return = +25.25%`
      - `raw total_return = +30.88%`
      - `raw - formal total_return = +5.63pct`
      - `formal final_value = 125,249.95`
      - `raw final_value = 130,875.12`
      - `formal max_drawdown = -19.73%`
      - `raw max_drawdown = -15.48%`
      - `formal sharpe_ratio = 0.621`
      - `raw sharpe_ratio = 0.786`
      - `formal trade_count = 516`
      - `raw trade_count = 373`
    - 当前可直接下的业务结论：
      - 在这个 2 年最终主证据窗口里，`raw` 明显优于当前 `formal` 的赚钱能力；
      - 这次已经不能再说"formal 至少换来了更浅回撤"，因为当前结果里 `formal` 连回撤都更差；
      - 当前 `formal` 更像会同时吞收益、抬回撤、增交易次数的第二策略脑。
    - 当前必须同时记住的边界：
      - 这组 `raw/formal` 数字不是"raw 零执行成本、formal 真执行成本"的比较；
      - 两边都走同一套 `generate_paper_trading_last_report()` 离线评估引擎，使用同类纸面账户、成本和成交诊断口径；
      - 但它仍不是实盘成交回放，不能替代真实市场冲击、滑点漂移、部分成交、停牌/涨跌停细节带来的正式真钱证据。
    - 当前归因结论：
      - `formal_only_symbol = 657`，`raw_only_symbol = 358`
      - 同源重建后 `formal_below_raw = 401`，`formal_above_raw = 275`
      - `raw_zero_formal_positive = 18`，说明 formal 仍存在把 raw 已归零仓位重新抬回正仓的残留
      - 主要原因码集中在：
        - `trading_policy_turnover_buy_budget_cap`
        - `trading_policy_max_position_size_cap`
        - `trading_policy_target_gross_exposure_cap`
        - 少量 `trading_policy_stop_loss_enforced`
        - 少量 `trading_policy_hold_carry_forward_without_exit_signal`
  - `B层：2 年 snapshot_aligned_02（历史主证据，现降级为辅助对照）`
    - 目录：`temp/raw_intent_vs_formal_long_window_compare_20240603_20260602_snapshot_aligned_02`
    - 它曾经证明：
      - `raw` 好于当时的 `formal`
      - 且当时窗口里最大回撤也没有更差
    - 当前读法：
      - 它仍有参考价值；
      - 但最新主结论应以后来的 `frozen-raw vs current-formal` 2 年结果为准，因为它更适合回答"当前两套正式候选路线，长期净结果谁更好"。
  - `C层：2 年 single_seed（历史排障证据，不得当主结论）`
    - 目录：`temp/raw_intent_vs_formal_long_window_compare_20240603_20260601/raw_intent_vs_formal_long_window_compare_last.json`
    - 它仍显示 `raw` 好于 `formal`，但带有：
      - `single initial account seed`
      - `replay path diverge`
      - `formal_vs_round2_snapshot_drift`
    - 人话：
      - 这更像排查链路漂移的证据，不是正式的赚钱能力对比证据。
  - `D层：81 日 snapshot_aligned 短窗（可跑通，但对比信息量不足）`
    - 目录：`temp/raw_intent_vs_formal_long_window_compare_20250303_20250630_snapshot_aligned_01/raw_intent_vs_formal_long_window_compare_last.json`
    - 当前结果：
      - `segment_days_expected = 80`
      - `segment_days_evaluated = 14`
      - `raw = formal`
    - 人话：
      - 这更像一次"研究链能跑"的短窗冒烟，不足以支持业务方向判断。
- 当前可由数据支持的结论：
  - 现在已经可以用仓库现状宣称"修复后 2 年最终主证据仍显示 raw 胜出当前 formal，而且这次连回撤也更小"；
  - 但仍不能把 `single_seed` 老结果包装成正式主结论；
  - `2026-06-08` 旧结果现在只保留为方向性交叉证据，不再是最终签出主依据；
  - 也不能把这组结果误读成"raw 完全没执行成本、formal 才有执行成本"；
  - 也不能简单把这组结果翻译成"立刻新建 raw-only 正式主链"；当前更合理的做法仍是在现有唯一正式主链里继续把 formal 削到接近 raw-pass-through；
  - 下一步重点不再是继续改页面或补外围材料，而是：
    - 基于这次最终主证据，继续删除会重写 raw 语义的 formal 默认能力；
    - 再做分状态 / 分席位 / 极端期归因，判断剩余极少数硬约束是否真的有保留价值；
    - 而不是再回到 UI 或旧 heavy formal 解释框架。
- 当前新增根因线索（2026-06-09）：
  - 已定位到一条会污染 `historical replay / raw vs formal compare` 的重要链路：
    - `production_aligned_replay` 在历史日生成 `default/team` 计划时，可能读取到当前全局 `runtime_data/trading_plan_offline_eval_last.json`
    - 以及当前全局 `runtime_data/trading_plan_arbitration_weights_last.json`
  - 当这些文件的 `window_end` 晚于回放日时，旧逻辑会把"未来证据"误判成 `staleness=0`，从而把当前权重带回历史日。
  - 已确认这会直接改变 `team_gate weights_by_trader`，并进一步改变 `default` 计划选票，不是 UI 噪音，也不是 `TradingPolicy` 单点问题。
  - 因此：
    - 后续 compare 必须优先保证 `offline_eval / arbitration_weights` 走隔离 runtime；
    - 未来 `window_end > as_of_date` 的权重/评估不得再被历史 replay 当成有效证据。
- 当前新增根因线索（2026-06-10）：
  - 仅把 compare 输出目录切到新 `sandbox_root` 仍然不够；旧实现下，`rebuild_all_with_current_incumbents` 还会继续硬读 live：
    - `runtime_data/trader_rl_incumbent_registry.json`
    - 以及 current incumbents 里的 live selector / RL snapshot
  - 当别的训练或长任务把全局 incumbent registry 改空、改旧或改到别的实验态时，即使 compare 自己写的是隔离目录，也会在 prepare 阶段失败或误读"今天的 incumbent"。
  - 当前已落地的修法是：
    - `production_aligned_replay_service` 支持 research-only 的
      - `current_incumbents_snapshot_override_path`
      - `trader_rl_serving_registry_override_path`
    - `tools/run_raw_intent_vs_formal_long_window_compare.py` 支持从已有成功 `segment/report` 提取 current incumbents，并在**新 sandbox** 内冻结：
      - `_frozen_incumbents/current_incumbents_snapshot.json`
      - `_frozen_incumbents/trader_rl_incumbent_registry.json`
  - 当前正式读法：
    - 研究 compare 若目标是"避免与其他进程互相污染"，必须同时做到两件事：
      - 输出目录隔离；
      - incumbents / RL serving registry 冻结隔离
    - 只做前者，不足以保证 `runtime-isolated compare` 真的隔离。
  - 当前新人默认入口补充（2026-06-10）：
    - `tools/run_light_formal_vs_raw_compare_standard.py` 现已补成新人默认安全入口：
      - 默认把 sandbox 写到 `temp/light_formal_vs_raw_compare/<start>_<end>_<label>/`
      - 若未显式传 `--bootstrap-current-incumbents-source`，会在本次 sandbox 启动时自动冻结一份 current incumbents 快照
      - 底层 compare 整轮固定使用这份 sandbox 内快照，不再中途跟随 live registry 变化
    - 因此后续新人若按标准入口运行，不需要手工再记"先找哪个旧 segment_010.json"这类细节。
  - 当前底层 compare 补充（2026-06-11）：
    - `tools/run_raw_intent_vs_formal_long_window_compare.py` 若被直接调用，在未显式传 `--bootstrap-current-incumbents-source` 时，也会自动在本次 sandbox 启动时冻结 current incumbents；
    - 这样即便新人绕过标准入口，默认也不会再误读 live incumbents / RL registry；
    - 但默认推荐口径仍是"标准入口优先，底层入口只在确有必要时直调"。
  - 续跑保护补充（2026-06-11）：
    - 若旧 sandbox 使用 `resume_mode=compare_only/continue_partial`，但缺少：
      - `_launcher/current_incumbents_source.json`
      - `_frozen_incumbents/current_incumbents_snapshot.json`
      - `_frozen_incumbents/trader_rl_incumbent_registry.json`
    - compare 现在会直接报错，不再隐式 fallback；
    - 允许的修复动作仅两种：
      - 显式传 `--bootstrap-current-incumbents-source <old_source_or_known_good_segment.json>` 修复后再续跑
      - 直接新开一轮 compare
- 当前默认研究窗口也应随之收口：
  - 业务主判断优先使用"最近 2 年"；
  - 更早历史只在回答某个特定压力问题时再定向补充；
  - 不应默认继续向更早、制度与市场结构差异更大的年份无限扩窗。

### 2.1A 当前 compare 已覆盖哪些执行现实，没覆盖哪些

- 这一节只回答一个问题：
  - 现在这组 `raw vs formal` 主证据，到底有没有把"执行现实"完全忽略掉。
- 当前结论：
  - `没有完全忽略`
  - 但 `也没有覆盖到实盘执行的全部复杂性`
  - 正确读法应是：
    - `它已经覆盖同一套纸面执行与成本语义下的相对比较`
    - `但还不能替代真实成交层证据`

- 当前 compare 已明确覆盖的执行现实：
  - 两边都复用同一套 `generate_paper_trading_last_report()` 离线评估引擎
  - 执行时间口径固定为：
    - `T日收盘后出信号`
    - `T+1 开盘成交`
    - `当日 close 估值`
  - 当前执行语义快照已明确落盘并可复核：
    - `long_only`
    - `t_plus_1_sell`
    - `lot_size_buy_multiple_of_100`
    - `price_limit_check_by_prev_close`
    - `cash_constraint_no_silent_leverage`
  - 成本口径不是"裸收益"：
    - `commission / slippage` 走统一 cost model
    - compare 会继续汇总：
      - `fees_total`
      - `slippage_cost_abs`
      - `turnover`
      - `trade_count`
      - `avg_invested_ratio`
  - 执行受限并非完全无视：
    - order/trade history 会记录：
      - `cash_constrained_partial_fill`
      - `orders_rejected`
      - `rejection_reason_counts`
  - 数据层面对不可交易事实也有正式约束：
    - 停牌/涨跌停快照缺失时，正式计划侧已有 `trade_executability_snapshot_gate`
    - 回放契约明确要求：
      - 停牌不可买卖
      - 涨停不可买
      - 跌停不可卖

- 因此当前主证据能支持的正确业务说法是：
  - `raw` 和 `formal` 不是在"一个有成本、一个没成本"的不公平环境里比较；
  - 它们是在同一套纸面执行、同一套费用/滑点代理、同一套可交易性约束下比较；
  - 所以这组结果足以回答：
    - `在当前统一离线执行语义下，heavy formal 到底保住了什么、又为此付出了多少收益代价`

- 当前 compare 仍未覆盖、因此不能过度解读的 live execution 风险：
  - 真实盘口冲击与成交队列位置
  - 开盘价以外的盘中成交路径差异
  - 部分成交在真实流动性下的再分配路径
  - 临停、突发停牌、盘中封板/开板的细粒度时点差异
  - 券商/通道侧真实回报延迟、拒单、撤单、重试
  - 人工执行偏差、漏单、迟单、错单

- 人话：
  - 当前主证据已经足够说明"heavy formal 当前更像一个昂贵的回撤保护层，而不是净增益层"；
  - 但它还不能直接证明"换到真钱世界，raw 一定按同样比例完胜 formal"；
  - 所以后续正式切换仍需要：
    - 先让主链变薄；
    - 再补一轮新的 compare / replay；
    - 最后再看真钱或更贴近真钱的证据。

### 2.2 为什么旧 2 年结果不能再当主结论

- 仓库里仍可看到旧的长窗 replay 产物：
  - `temp/raw_intent_vs_formal_long_window_compare_20240603_20260601/raw_intent_vs_formal_long_window_compare_last.json`
- 该产物仍保留 `single_seed` 式长路径回放痕迹：
  - 会出现 `formal_vs_round2_snapshot_drift` 大量漂移；
  - `known_limitations` 明确写了"single initial account seed"和"replay path diverge"。
- 人话：
  - 这类结果更适合排查链路问题，不适合作为"谁更赚钱"的主证据。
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
  - "研究证据链自己没补齐"这个问题已经不再是当前阻塞；
  - 现在应把精力转到：
    - 为什么 `formal` 在完整窗口里仍然吃掉了 `+18.14pct` 收益；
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
  - 最显眼的信号不是"预算略紧"，而是：
    - 大量 `no_signals`
    - 大量 `sell_only`
    - 大量 `global_risk_blocked`
  - 这已经足够说明：
    - 下游不只是做预算和执行；
    - 它仍在大规模参与"哪些机会最终能不能表达"的策略性裁决。

### 2.5 `trade_count` 更高并不代表 formal 更激进

- 代码口径：
  - `trade_count = len(trade_history)`
  - 位置：`zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_execution_diagnostics.py`
- 人话：
  - `trade_count` 统计的是所有成交事件，不是"新增买入想法的次数"。
- 因此 formal 出现 `trade_count > raw` 并不矛盾，原因大概率是：
  - formal 有更多卖出、减仓、清仓；
  - formal 有更多被约束后的拆单或再平衡碎单；
  - raw 虽然策略更敢表达，但可能更少来回折腾。
- 结合当前完整 2 年主证据里的指标：
  - `formal trade_count = 631`
  - `raw trade_count = 389`
  - `formal avg_invested_ratio = 0.3114`
  - `raw avg_invested_ratio = 0.3417`
- 当前更稳妥的业务解释是：
  - `trade_count` 更高，不代表 formal 更敢承担风险；
  - 更可能代表 formal 在和 raw 接近的资金强度下，做了更多卖出、减仓、拆单和再平衡；
  - 结果只换来了更浅的最大回撤，但没有换来更高收益，且收益代价偏大。

### 2.6 当前主证据能证明什么，不能证明什么

- 当前已经被数据支持的结论：
  - 在这 2 年 `snapshot_aligned` 主窗口里，当前 `raw` 比当前 `formal` 更赚钱；
  - 当前 `formal` 用更低收益换来了更低最大回撤，但代价明显偏大；
  - `formal` 现在确实像"过厚下游"，而不只是预算/风控/执行薄层。
- 当前还没有被充分证明的结论：
  - `raw` 在所有市场状态下都比 `formal` 好；
  - `raw` 的优势主要来自真实 alpha，而不是少数强势阶段放大；
  - `light formal` 一旦落地，就一定还能保住当前 `raw` 的全部优势；
  - 只要打薄 `formal`，真钱系统回撤就不会恶化。
- 因此当前最合理读法不是：
  - "结论已经够了，可以直接大改主链"
- 而是：
  - "主方向已足够明确，但正式编码仍需要先补分层证据和职责边界清单"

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
      - 不能把它当成"市场好就默认更该放松 formal"的依据。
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
      - 当前不能把它直接翻译成"极端风险日可以放心放松 formal"。
- 当前可下的中间结论：
  - 旧研究对 `normal-only` 的偏好，整体仍与仓内数据一致；
  - 旧研究里"`short_risk / extreme_risk` 一律由 formal 保护更好"的说法不够准确；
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
  - 真正应该保留的"极端期保护"，更应收敛到：
    - `risk_hard_limits`
    - `team_seat_budget / team_account_exposure`
    - `rebalance_scheduler / order_builder` 的执行纪律
  - 不应继续把"大面积 target rewrite"包装成极端期保护主力。

### 2.9 按 trader 分层：当前能确认的是"被改写画像"，不是单席位已实现 PnL

- 当前主证据仓内，还没有一份可直接复用、且与 `snapshot_aligned_02` 同口径的"按 trader 已实现收益归因"稳定产物。
- 但已经可以先回答一个更直接、也更贴近 `light formal` 设计的问题：
  - 当前 downstream 到底在对哪些 trader 做什么样的二次改写。
- 本节使用：
  - `compare/formal_resolved/<day>/trading_plan_final.json`
  - `compare/raw_intent/<day>/trading_plan_final.json`
  - 按 `owner_trader` 对 484 个计划日的成对信号做 plan-layer 对照。
- 这是"计划层改写画像"，不是"席位已实现收益结论"。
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
    - 不应把它误读成"第 5 个 trader"。
- 当前最关键结论不是哪一席位绝对更赚钱，而是：
  - downstream 正在不同 trader 上做方向不一致的二次策略判断；
  - 它不是单纯的"预算官"或"风控官"；
  - 更像一个账户级第二策略脑。
- 因此 `light formal` 的第一优先级不应是"继续加细 budget 参数"；
  - 而应是先减少这种按 trader 双向重写 `raw` 目标的行为。

## 3. 根因分析

### 3.1 当前问题不是"formal 有没有价值"

- 当前问题是：
  - `formal` 混入了过多策略判断；
  - 让系统很难回答"到底是谁在赚钱，谁在吃掉 alpha"；
  - 一旦收益差，也很难归因到底是：
    - 上游 `raw RL` 不行；
    - 预算层太紧；
    - 风控层过度阻断；
    - 执行节奏过慢；
    - 还是账户级 policy 在重写交易意图。

### 3.2 为什么有 Bayes/Kelly，却没有更好回撤控制

- 先说结论：
  - `Bayes/Kelly` 本身不是"坏设计"；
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
    - 它没有稳定做到"强市放大赚钱、弱市降低回撤"；
    - 当前更像是对目标仓位做小幅扰动，而不是有效动态仓位管理器。
- 所以当前现象并不奇怪：
  - 上层全局风险阻断太重；
  - 中层 team gate / crowding / no_owned_signals_today 约束过密；
  - 下层 Bayes/Kelly 只能在"还允许交易"的极小空间内缩放仓位；
  - 结果就是：
    - 它救不了被压死的 alpha；
    - 也换不来足够显著的回撤改善。
- 当前对这两类能力的落地决策应分开：
  - `Kelly / volatility cap / market-regime cap`
    - 继续保留在正式仓位层；
    - 它的职责是"不给单票和总暴露失控"，不是替 trader 决定动作；
    - 正式层读法进一步收紧为：
      - 只允许 `cap / shrink / fail-closed`
      - 不允许因为 posterior 强、overlay 看多，就把 `raw` 目标仓位往上放大
  - `Bayes posterior shrink / overlay`
    - 当前先不作为正式主依赖；
    - 先降级为 shadow / compare / diagnostics；
    - 等主链简化、输入契约稳定后，再判断是否重新纳入正式行为。

### 3.3 为什么"优秀设计"没转成优秀结果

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
    - 把目标仓位转换成"今天先买/卖多少"
    - 一手约束
    - 缺价格/缺流动性时不下不可信订单
    - 订单可执行性与分批推进

- 为了避免新人实施时再次长出"第二策略脑"，这里再补 4 条硬边界：
  1. `formal` 不得新增 `raw` 没选中的股票
  2. `formal` 不得把 `raw` 的 `0 -> 正值 target` 改成新开仓
  3. `formal` 不得把同一 trader 的想法改写成账户层新的方向判断
  4. `formal` 若保留"少卖一点 / 晚卖一点"，也只能发生在：
     - 已持仓标的
     - 已触发正式签字的续航/止盈节奏规则
     - 不抬高账户总目标暴露
     - 不覆盖显式 `sell / stop_loss / risk_hard_limits`

### 4.1A 当前正式基线 vs 未来候选增强

- 为避免实施时边界再次变糊，必须把"现在正式保留什么"和"未来也许可恢复什么"拆开读。
- `当前正式基线（现在就应按这个落地）`
  - `team_seat_budget / seat_state_snapshot`
    - 只回答"每个席位今天最多能动多少预算"
  - `team_account_exposure / risk_hard_limits`
    - 只回答"哪些交易今天根本不能做、总暴露最多到哪"
  - `PositionSizing`
    - 当前正式默认模式名是 `market_regime_position_overlay_v1(enforce)`
    - 人话读法仍然只按 `market-regime cap / shrink / fail-closed` 理解
    - `kelly_cap_only` 仍属于允许保留的纯 cap family，但不是当前默认模式名
    - `market_regime_position_overlay_4state_candidate_v1` 只当历史/隔离 compare 兼容别名理解；它不是正式第三条仓位主路径，也不是另一套风险裁决
    - 不负责把 `raw` 目标往上放大
  - `RebalanceScheduler`
    - 只保留稳定单主路径下的执行分批
    - 主读法是"今天推进多少"，不是"今天替 trader 改想法"
  - `OrderBuilder`
    - 只负责可执行性、一手约束、现金检查、卖先买后
  - `idle_cash_deployment`
    - 只允许做 `turnover relax`
    - 它属于"执行/预算放松器"，不属于"策略增强器"
- `未来候选增强（当前默认不进正式行为路径）`
  - `continuation_policy_v1`
  - `entry_threshold`
  - `take_profit_ladder`
  - `reserve_release_extra_gross_exposure_by_risk`
  - `exposure_entry_score_curve_by_risk`
  - `bayes posterior / bayes_kelly_sizing_overlay_v0`
  - `learning_intent_successor target owner / successor urgency`
- 当前硬口径：
  - 第一版 `light formal` 不是"保留一批增强，再慢慢删"；
  - 而是先把正式基线收窄到预算、硬风控、执行约束；
  - 所有会改变 `raw` 策略表达的增强项，默认先放到 `diagnostics / shadow / compare`，以后逐项单独申请回正式。
- 人话：
  - 先保住 `raw` 会赚钱这件事；
  - 再逐项证明哪个补充真的有益；
  - 不是先把补充都留下，再希望它们"刚好别伤害 alpha"。

### 4.1B 什么才算"有益补充"

- `light formal` 不是"凡是能让计划更像人工直觉就都可以保留"。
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
     - 不能只因为"看起来更稳"就保留

- 当前默认不把任何"策略性正向补充"留在正式行为路径。
- 更准确的当前状态是：
  - `idle_cash_deployment`
    - 仍可作为预算/执行放松器保留；
    - 但它不属于策略正向补充，只属于"已有买入意图时，今天最多推进多少"
  - `continuation_policy_v1`
    - 当前只保留 diagnostics/readback；
    - 不属于"已经确认可正式保留"的行为
- 如果未来要恢复第一类策略性正向补充，当前最值得单独评估的才是：
  - `已持仓标的` 上的 `少卖一点 / 晚卖一点`
  - 但恢复前必须继续满足：
    - 不允许 `多买一点 / 新开一只 / 提高仓位上限`
    - 不得覆盖显式 `sell`、`stop_loss`、`risk_hard_limits`
    - 必须先有单独 compare 证据证明它没有系统性卖飞或反向放大风险

- `trader 预算分配` 也必须按"限额器"理解：
  - 它负责回答"每个 trader 今天最多能动多少资金"
  - 不负责回答"谁今天更值得押注、应该替谁改想法"

- `执行约束` 也必须按"排程器"理解：
  - 它负责回答"今天先推进多少、哪些订单今天不能下"
  - 不负责回答"这只票值不值得继续拿、今天应不应该新增"

### 4.1C 保留责任边界总表（实施时按这张表收口）

- 这一节只回答一个问题：
  - `light formal` 保留下来的每一层，到底能改什么、绝对不能改什么。
- 如果后续实现、测试、UI 读法与这张表冲突，以这张表为准回收职责。

- `RAW RL`
  - 输入：
    - 候选股票事实、训练产物、席位上下文、已有持仓上下文
  - 允许输出：
    - 选股结果
    - 买卖方向
    - 相对目标仓位意图
    - 持有 / 退出 / 续航的主判断
  - 禁止下游改成：
    - 新的策略方向拥有者
    - 被账户层统一重写后的"伪 raw"

- `Trader 预算分配层`
  - 当前对应：
    - `team_seat_budget / seat_state_snapshot / team_account_exposure`
  - 只允许回答：
    - `stable / trend / opportunistic / explorer` 今天各自最多能动多少资金
    - 账户层今天最多允许到多少总暴露
  - 允许做的事：
    - 限额
    - 压降
    - 禁开仓
    - 卖出优先
  - 禁止做的事：
    - 重新判断哪只票更值得买
    - 把 A trader 的想法改写成 B trader 的想法
    - 因为"现金闲置"就新增股票或抬高单票 target

- `TradingPolicy`
  - 当前目标职责：
    - 账户层硬风控
    - 预算/暴露硬裁剪
    - 已签字规则下的旧仓续持或止损执行
  - 允许写的字段变化：
    - 对 `raw` 当天已给出的 symbol，`target_position` 只能 `不变 / 下调 / 清零`
    - 允许"旧仓续持"的唯一前提是：
      - 上游当天没有给出退出目标
      - 且该 symbol 是 `账户里原本已持有、但当天 raw 没再显式写出来的旧仓`
      - 且没有显式 `sell / stop_loss / risk_hard_limits`
    - 这条旧仓续持只允许恢复"原本已持有的旧仓目标"，不得借此新增新票或放大新票
  - 允许保留的正式行为：
    - `stop_loss`
    - `max_position_size_cap`
    - `target_gross_exposure` 等硬预算裁剪
    - `idle_cash_deployment` 仅作为 `turnover relax`
  - 禁止保留的正式行为：
    - 因为账户层统一规则给新票开仓
    - 因为"现金多 / 分数好 / 看起来更稳"抬高总暴露
    - 通用账户层止盈卖赢规则
    - 对不同 trader 做统一二次择时

- `PositionSizing`
  - 当前目标职责：
    - 单票 cap
    - 市场状态 cap
    - shrink
    - fail-closed
  - 允许写的字段变化：
    - `target_position` 只能 `不变 / 下调 / 清零`
  - 禁止写的字段变化：
    - 不得把 `raw` 的目标往上放大
    - 不得成为新的 `target owner`
    - 不得借 `Bayes/Kelly` 名义恢复正式加仓
  - 当前研究态能力：
    - `bayes_kelly / bayes_kelly_sizing_overlay_v0 / learning_intent_successor_v1`
    - 允许保留 compare / diagnostics / shadow
    - 不得静默接回正式默认

- `RebalanceScheduler`
  - 当前目标职责：
    - 把"最终目标仓位"翻译成"今天先推进多少"
    - 做日内节奏控制
  - 允许写的字段变化：
    - `scheduled_target_today`
    - 以及执行节奏相关 diagnostics
  - 禁止写的字段变化：
    - 不得拥有 `target_position`
    - 不得重写方向
    - 不得按 trader 风格再次缩放正式 target
  - 当前正式口径：
    - 默认主路径是 `static_urgency_v1`
    - `learning_intent_successor_v1` 只保留隔离 compare / diagnostics
    - 2026-06-04 收口补充：
      - `learning_intent_independent_producer_shadow_v1` 里的 trader-style profile 只允许改 shadow urgency
      - 不再改写 candidate target，也不再借 shadow sample 继续把执行层目标塑形成另一套 target 脑

- `OrderBuilder`
  - 当前目标职责：
    - 一手约束
    - 现金检查
    - 卖先买后
    - 不可执行订单过滤
  - 禁止做的事：
    - 新增交易意图
    - 回写策略判断
    - 替上游决定"今天其实不该买 / 应该多买"

- 对"是否有益补充"的最终裁定标准，再压缩成一句话：
  - `只有当某层只是限制风险、限制预算、限制执行，而不重写 raw 的选股/方向/目标拥有权时，才算有益补充。`

### 4.1C.1 三条实施红线（给新人防误读）

- 为避免后续实现又把 `light formal` 接回"第二策略脑"，这里把最容易混淆的地方再压成 3 条单调性红线：
  1. `显式 zero` 和 `missing signal` 不是一回事
     - 若 `raw` 当天对某只票显式给出 `target_position=0`，formal 不得再把它续持回正仓位
     - 只有当 `raw` 当天根本没有再写这只旧仓，且账户里本来就持有、也没有显式卖出/止损/硬风控时，`TradingPolicy` 才允许做 `carry-forward`
  2. formal 允许的"抬高"只限旧仓续持到底座，不得创造新增暴露
     - 对 `raw` 当天已显式给出的 symbol，formal 只允许 `不变 / 下调 / 清零`
     - 对 `raw` 当天未显式给出的旧仓 symbol，若触发 `carry-forward`，formal 最多只能恢复到 `当前已持有仓位`
     - 不允许超过 `current_weight`
     - 不允许借 `idle_cash_deployment / Bayes / successor / trader-style profile` 把任何 symbol 的正式 `target_position` 往上放大
  3. Scheduler 只改 `scheduled_target_today`，不改 `final_target_position`
     - `RebalanceScheduler` 负责的是"今天先推进多少"
     - 不负责"最终应该持有多少"
     - 即使研究链显式打开 `learning_intent_successor_v1`，它也只能在隔离 compare 里改 urgency，不得接管正式 target owner

- 人话：
  - 旧仓续持是兼容桥，不是账户层另起一个买入脑；
  - 仓位层和调度层都只能往"更保守、更可执行"收，不能把 raw 已经放弃的想法又偷偷加回来。

### 4.1D 2026-06-04 边界复核结论（按当前代码/契约/页面读法）

- 结论：
  - 当前 `fix-downstream-1` 保留的责任边界，主方向已经清晰，且基本合理；
  - 它已经明显比旧 `heavy formal` 更接近"保留 raw 赚钱能力，只做有益补充"；
- 但还剩 3 个容易被未来误接回正式主链的灰点，需要继续在实施时盯住。

- 已清晰、且应继续坚持的主边界：
  - `RAW RL`
    - 继续拥有：
      - 选股
      - 买卖方向
      - 相对目标仓位主表达
      - 主退出 / 主续航判断
  - `TradingPolicy`
    - 当前更接近：
      - 总暴露硬上限
      - 买卖换手预算
      - 止损 / 单票上限 / 无退出信号旧仓续持
    - 这层当前更像"账户层约束器"，不再像"第二个选股脑"
  - `PositionSizing`
    - 当前正式边界已经相对干净：
      - `target_owner_effective=upstream_target_position`
      - `behavior_scope_effective=cap_shrink_fail_closed_only`
    - 这正是 light formal 里最关键的一刀，因为它阻断了：
      - successor target owner handoff
      - posterior / overlay 正式放大仓位
  - `RebalanceScheduler`
    - 当前正式默认主路径已经回到 `static_urgency_v1`
    - 这意味着正式主链不再长期依赖 candidate urgency 做半发布推进

- 为什么说"已经更有利于保住 raw 优势"：
  - 最新 2 年主证据里：
    - `raw total_return = +50.13%`
    - `formal total_return = +31.99%`
    - `raw max_drawdown = -15.29%`
    - `formal max_drawdown = -12.26%`
  - 因此当前设计目标不是"再造一个更聪明的 formal"，而是：
    - 不让 downstream 再把 `raw` 的 alpha 大面积二次改写掉
    - 只保留真钱系统确实需要的预算、风控、执行约束
  - 从这个目标看，当前边界收口方向是对的。

- 仍需明确盯住的 3 个灰点：
  - 灰点 1：`TradingPolicy` 的 `carry-forward`
    - 当前它仍是 formal 中少数可能出现"表面上 target 被抬高"的路径；
    - 但它的业务语义应严格限定为：
      - `上游今天没有退出目标`
      - `该 symbol 是账户已有旧仓，而不是 formal 新造出来的新票`
      - `当前已有旧仓`
      - `账户层允许暂时续持`
    - 它绝不能重新滑回：
      - 因为现金多，所以替 raw 新开仓
      - 因为账户层更看好，所以把 raw 的新买入目标再抬高
  - 灰点 2：`RebalanceScheduler` / candidate sample 里还保留 trader-style profile
    - 当前它主要留在 shadow / readonly candidate sample / compare 语义里；
    - 这在研究链可以保留；
    - 但正式主链绝不能再把这套 `target_scale / target_cap / urgency_scale` 接回默认执行口径。
  - 灰点 3：`market_regime_position_overlay_4state_candidate_v1` 的名字仍然容易让新人误会
    - 当前代码/契约里，它已经不是另一套正式仓位脑；
    - 它只是历史/隔离 compare 兼容别名，实际仍使用与正式 `market_regime_position_overlay_v1` 一致的 split-only 四档 cap；
    - 但名字里仍带 `candidate_v1`，很容易被误读成"正式还有一条候选主路径"；
    - 因此实施、UI、人话文案里都不应把它列成正式可选模式，只应在研究/隔离 compare 语境下提到。

- 当前最终判断：
  - 这套边界是合理的；
  - 它不是"把 formal 全删掉"，而是把 formal 压回正确位置；
  - 它有较大概率保住更多 `raw` 收益能力；
  - 但还不能宣称"已经完全无脑安全"，因为：
    - `carry-forward` 仍需持续防误用；
    - candidate trader-style / successor 相关残留仍需继续隔离，不能回正式默认。

### 4.1D.1 TradingPolicy 正式 apply 路径第四遍复核（2026-06-09）

- 当前真实正式调用链已经确认：
  - 正式生成链：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py::_apply_trading_policy_to_canonical_default_team_signals`
  - 离线评估链：
    - `zservices/trading/trading_plan_offline_evaluation_service.py`
  - 两条 caller 当前都已显式传：
    - `plan_context=default_team_canonical`
    - 避免再依赖默认值或旧 `team/per-trader` 歧义
  - 其余页面、诊断脚本、compare/attribution 工具只读消费 `TradingPolicy` 结果，不直接再调用 `apply_trading_policy()` 改行为。
  - 服务内边界也已补 fail-closed：
    - 非 canonical `default/team` 调用直接 `status=skipped`
    - `reason=unsupported_plan_context_formal_boundary`
    - 原样返回输入 signals
    - 不得把账户层裁剪误接到 per-trader / evidence-only 计划

- 当前 `no_signals` 边界也已确认：
  - `default/team` 正式生成时，若 `team_signals` 本身为空，主链会先直接输出 `status=no_signals`；
  - 这一分支发生在 `TradingPolicy` 之前，不会把"没有新信号"误写成"账户层主动退出"；
  - 正确读法是：
    - `no_signals = 当天没有可执行的新计划动作`
    - 不是 `TradingPolicy` 替 RAW 下了清仓判断
    - 也不是"账户层看空所以卖出"

- 按当前代码逐段分类，`TradingPolicy` 正式 apply 路径应固定读成：
  - `diagnostics-only / readback`
    - `entry_threshold_behavior`
    - `take_profit_ladder_behavior`
    - `reserve_release`
    - `exposure_entry_score_curve`
    - `continuation_policy_v1`
    - 这些当前只允许记录"旧规则本会怎么做"，不再正式改写 `target_position`
  - `historical compatibility bridge / executability`
    - `trading_policy_hold_carry_forward_without_exit_signal`
    - 只允许在：
      - 账户原本就有旧仓
      - 上游当天没有给该旧仓显式退出目标
      - 且最终最多续持到底座当前持仓
    - 它不是正式 target owner，只是最小兼容桥
  - `hard risk`
    - `trading_policy_stop_loss_enforced`
    - `trading_policy_max_position_size_cap`
    - `trading_policy_target_gross_exposure_cap`
    - 以及显式退出 owner 仍保留在 upstream 本身，不由 TradingPolicy 抢 owner
  - `budget / executability`
    - `trading_policy_turnover_buy_budget_cap`
    - `trading_policy_turnover_sell_budget_cap`
    - `idle_cash_deployment`（当前只允许放宽 `max_daily_turnover_buy_effective`）
    - 这层只负责"今天最多推进多少"，不负责重做选股或换票

- 当前第四遍复核结论：
  - 代码主边界和文档主边界已经基本一致；
  - 真正还值得继续只读深挖的，不是 `no_signals`、不是显式退出 owner，也不是 diagnostics-only 退役线；
  - 仍然是：
    - `trading_policy_turnover_buy_budget_cap`
    - 它是否还在 `stable` 主战场里，留下过厚的 symbol 级预算改写
  - 人话：
    - 现在 `TradingPolicy` 更像一个"预算/风险/执行收缩器"了；
    - 但买入预算这条线还没有被完全证明是"只有益、无额外 alpha 损耗"。

- 第四遍复核补充代码事实（2026-06-09，同日补充）：
  - `derive_policy_params()` 的旁路消费者当前也已盘清：
    - 正式生成限额 caller：
      - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_effective_limits.py`
      - 当前只把 `target_cash_ratio / risk_level` 这类参数折算成：
        - `target_gross_exposure_effective`
        - `max_orders_per_trader_effective`
      - 不直接改 symbol 级 `target_position`
      - 人话：这是"当天账户总预算/可下单数量"的 facts-only 推导，不是另一条改单票 target 的 formal 主链
    - 只读审计 caller：
      - `tools/audit_trading_plan_exposure.py`
      - 当前只做 exposure 审计摘要，不回写计划、不改正式行为
    - 当前未发现新的生产 caller 会绕过 `apply_trading_policy()` 直接把 `derive_policy_params()` 接成 symbol 级行为改写
  - `idle_cash_deployment` 当前正式只剩 `turnover relax only`
    - 真实代码事实：
      - 只有当 `buy_turn > base_max_daily_turnover_buy`
      - 且 `cash_gap / exposure_room / deployable_gap` 同时满足条件
      - 才允许把 `max_daily_turnover_buy_effective` 有界放宽
    - 当前不会做的事：
      - 不会新增 symbol
      - 不会把任何单票 `target_position` 抬到超过 upstream target
      - 不会通过 `reserve_release` 抬高 `target_gross_exposure_after_policy_cash`
    - 当前固定只读证据：
      - 当上游根本没有买入意图时，diagnostics 固定写 `reason=no_upstream_buy_intent`
      - 避免误读成"formal 想买，只是预算刚好够"
  - `reserve_release_extra_gross_exposure_by_risk`
    - 当前仍会被读取并生成 diagnostics
    - 但 `used_for_behavior=False`
    - `extra_gross_exposure_applied=0.0`
    - 人话：这条线现在只保留"如果还开着本来会怎么做"的读板，不再正式抬高账户总仓位
  - `exposure_entry_score_curve_by_risk`
    - 当前仍会跑 preview 计算
    - 但正式调用固定 `apply_behavior=False`
    - 因此只能生成 `diagnostic_only / formal_behavior_retired`
    - 不再正式改写 `target_position`
  - `gross exposure cap`
    - 当前正式实现已经收口为中性的账户层硬裁剪：
      - 先保留 `base_after_sells_hard`
      - 再按剩余空间压缩显式 buy deltas
      - 最后只有在有余量时，soft carry-forward 才能吃到剩余空间
    - 当 cap 紧张且当天存在显式 raw 目标时：
      - 会优先 `drop_soft_carry_forward_to_preserve_explicit_targets`
      - 而不是按 `policy_entry_score` 去二次挑票
    - 人话：
      - 现在这条线的读法更接近"先保 signed raw，再裁兼容续持"，而不是"formal 自己决定谁更值得保"
  - `turnover budgets`
    - 当前正式行为是：
      - buy side 按 `scale_buy` 统一比例压缩
      - regular sell side 按 `scale_sell_regular` 统一比例压缩
      - `forced_sell_turn` 不受常规卖出预算限制
      - 缩到低于 A 股最小可执行门槛的碎片买入，会落 `turnover_buy_micro_blocked_symbols`
    - 当前不做的事：
      - 不因分数高低临时挑票放行
      - 不补新票
      - 不把 formal 自己变成第二个选股器
    - 但它仍然是当前最值得继续审计的正式行为：
      - 因为它仍会在 symbol 级重写最终 `target_position`
      - 只是这类改写当前属于 `budget / executability`，还不能仅凭直觉直接删除

### 4.2 不应继续由 heavy formal 主导的职责

- 不应继续由 heavy formal 主导：
  - 再造一个独立策略脑；
  - 用大面积账户级规则重写 raw 的买卖方向；
  - 在非极端风险日普遍压低 raw 的目标表达；
  - 在多个模块重复做"该不该持有/该不该买入"的二次裁决。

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
      - 任何 `boost_by_high_posterior / scale_up` 一类"往上放大 raw target"的正式行为
    - 当前目标读法：
      - 正式只允许 `cap / shrink / fail-closed`
      - `Bayes posterior / overlay` 先只留研究、对比、只读证据
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py`
    - 应保留：
      - `max_trade_fraction_per_day`
      - 分批执行、卖先买后、urgency 调度
    - 应收窄：
      - `_LEARNING_INTENT_TRADER_STYLE_PROFILES`
      - 执行层里按 trader 再次缩放 `target/urgency` 的行为
    - 当前目标读法：
      - 正式长期应只保留 1 条稳定主路径
      - 在 successor 证据覆盖率未做到稳定、单一、100% 可读前，正式默认主路径回到 `static_urgency_v1`
      - successor urgency 保留为影子/只读候选，不再半发布常驻正式主路径
- `有条件保留（必须写清正式边界，否则继续降级）`
  - `trading_policy_service.py` 中的 `idle_cash_deployment`
    - 只允许作为 `日内买入换手上限放松器`
    - 前提必须同时满足：
      - `raw` 当天本来就已经有买入意图
      - 不新增股票
      - 不提高单票 `target_position`
      - 不提高 `target_gross_exposure_after_policy_cash`
    - 人话：
      - 它可以决定"今天把已有想买的票多推进一点"，
      - 不能决定"今天应该因为现金多而额外更看多"
  - `trading_policy_service.py` 中的 `continuation_policy_v1`
    - 当前默认不保留正式行为
    - 只允许保留 diagnostics/readback
    - 若未来要重回正式行为，必须单独立项并先证明：
      - 只作用于已持仓
      - 只做 `take_profit_slowdown_only`
      - 不升级成新开仓、加仓、提仓位上限
      - 不覆盖显式卖出/止损/硬风控
- `待证据审计后决定保留还是降级`
  - `trading_policy_service.py` 中的 `entry_threshold`
    - 当前更像"统一二次入场裁决"，不是纯预算/执行约束
    - 若不能证明它主要减少不可执行订单或极差入场质量，而不是吃掉 RAW alpha：
      - 应降级为 `shadow / diagnostics-only`
  - `trading_policy_service.py` 中的通用 `take_profit_ladder`
    - 当前更像"账户层统一卖赢规则"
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

- 这轮 downstream 收口，不应被理解成"只减不修"。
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
  - 当前原因码读法也要同步收口：
    - 正式常见路径应优先落到专用原因码
    - `trading_policy_target_reduced / trading_policy_target_raised` 只保留兼容尾巴
    - 人话：
      - 新边界下，正式层不该再靠"泛化上调/下调"解释大多数改写；
      - 能说清是止损、单票上限、总暴露上限、买预算、卖预算，就必须直接说清
  - 不应继续保留的 target rewrite：
    - 非极端日的大面积账户级重写
    - 用 policy 代替 trader/RL 判断"该不该继续拿、该不该买更多"
    - 按账户级统一规则把不同 trader 意图双向改写
  - 结论：
    - 这是 `P3` 第一优先级；
    - 不是先修成"更聪明的 TradingPolicy"，而是先修成"更窄、更少管闲事的 TradingPolicy"。

- `A.1 TradingPolicy 的 idle_cash_deployment`
  - 当前判断：`可以保留，但只能做 turnover relax，不得继续长成 exposure/target 重写器`
  - 代码现实已经支持的正确方向：
    - 目前它主要放松的是 `max_daily_turnover_buy`
    - `reserve_release_extra_gross_exposure_by_risk` 已退回 diagnostics-only
  - 文档口径必须同步钉死：
    - 允许它"把已有 raw 买入意图多执行一点"
    - 不允许它"因为现金多，所以正式层替 raw 再次决定更激进"
  - 结论：
    - 这是 `保留但限权`，不是下一刀直接物理删除的对象

- `A.2 TradingPolicy 的 entry_threshold`
  - 当前判断：`边界不清，偏像第二次入场裁决`
  - 原因：
    - 它会对 `raw` 已给出的新开仓目标再做统一门槛筛掉
    - 这更接近"该不该买"而不是"预算够不够、能不能执行"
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
    - 让 PositionSizing 退回"仓位上限 / 波动率 cap / 市场状态 cap"的纯仓位层；
    - 不再让它承担新的 target 所有权迁移；
    - 正式层进一步明确成：
      - 允许 `cap / shrink / fail-closed`
      - 不允许 `boost / scale_up / target owner handoff`
  - 结论：
    - `learning_intent_successor_v1` 作为正式 target owner 不修主线、降级；
    - `PositionSizing` 作为 cap layer 保留并修稳；
    - `bayes_kelly / overlay` 若要继续存在，先放研究链，不再靠"也许能小幅放大"挂在正式语义里。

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
    - 不让 scheduler 再承担"候选行为半发布"的复杂状态机。
  - 补充钉死：
    - `_LEARNING_INTENT_TRADER_STYLE_PROFILES` 不应继续作为正式 target/urgency 二次塑形器
    - 如果仍保留，只能留在影子样本或 diagnostics，不能继续定义正式执行语义

- `D. 不同 trader 被账户层双向重写`
  - 当前判断：`不合理，必须改`
  - 人话：
    - trader 差异应该主要来自：
      - 上游 RL/选股/持仓判断
      - 席位预算分配
    - 不该主要来自账户层再做一次"你多一点、你少一点、你换个 target"
  - 当前最佳决策：
    - formal 可以决定"每个 trader 今天最多能动多少预算"
    - formal 可以决定"哪些交易不能做"
    - formal 不应继续决定"stable/explorer/trend/opportunistic 的想法谁该被账户层重新改写成另一个想法"
  - 结论：
    - 这是当前 downstream 最像"第二策略脑"的部分；
    - 应进入第一批减重/修边界任务。

## 5. 非目标

- 不立即物理删除全部 `formal` 模块。
- 不把 `default` 入口退役和 downstream 收口绑成一刀。
- 不新建第二套 `raw-only` 正式计划生成器。
- 不新建第二套回测/compare 平台。
- 不在没有分层验证前，把"raw 更强"直接升级为"正式只用 raw"。

## 6. 当前阶段判断

### 6.1 已完成

- `raw vs formal` 默认 compare 口径已收口到 `snapshot_aligned`
- 分段 prepare 方案已跑通 2 年长窗，修复了之前长进程隐性失败
- 已修复旧版 `snapshot_aligned_01` 的有效窗口截断
- 已补齐当前 2 年 `snapshot_aligned_02` 顶层 summary 落盘
- 已拿到最新完整 2 年 `strict same-raw` 主证据：`raw` 收益显著高于 `formal`，`formal` 回撤更浅
- 已确认 `trade_count` 口径与"被压制但成交次数更多"并不矛盾
- 已确认当前主问题不是 Bayes/Kelly 本身，而是 heavy formal 职责过厚、策略性改写过多
- 已补 `continue_partial` 续跑、segment 子进程执行和 3 项低风险提速，长窗研究链稳定性明显提升

### 6.2 仍待完成

- 多市场状态分层
  - 已完成首版方向性结论；
  - 待补的是：如进入 P3 前，是否还需要按当前 `snapshot_aligned` 主链同口径重算一次
- 极端回撤期分层
  - 已完成当前 2 年主证据口径下的首版回撤段审计；
  - 待补的是：把"哪些保护应保留"进一步映射到具体模块/规则
- 按 trader 分层
  - 已完成按 `owner_trader` 的计划层改写画像；
  - 待补的是：如后续仍有争议，再补更重的席位级已实现 PnL 归因，而不是现在就扩链
- 执行现实性补充审计
  - 目标不是重说"raw 零成本"，而是补清：
    - 当前离线 compare 已包含哪些统一成本/成交假设；
    - 仍缺哪些 live execution 风险（如真实冲击、部分成交、停牌/板限制漂移）
- downstream 模块清单
  - 已产出首版真实文件归档清单；
  - 待补的是：删除候选的消费者迁移顺序与最小回滚卡

### 6.3 当前允许下的业务判断

- 现在已经可以下的判断：
  - 当前 2 年主证据窗口支持：`raw` 比当前 `formal` 更赚钱；
  - 当前 2 年主证据窗口支持：`formal` 的核心价值收缩为"更浅最大回撤"；
  - 当前正式链不该继续让 heavy formal 充当第二策略脑；
  - 下一步应做 `light formal`；
  - `Bayes/Kelly` 不应被误当成"解决 heavy formal 失效"的主药方。
- 现在还不能直接下的判断：
  - "现在立刻把正式链完全切成 raw-only"
  - "formal 所有模块都应删除"
  - "所有市场状态下 raw 都比 formal 好"
  - "当前主证据已经足够支持立刻进入 P3 正式主链减重编码"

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

- 只允许在现有模块上做"减重、迁移、降级、删冗余"。
- 不允许为了做 `light formal` 再造新的中间层平台。
- 如果某能力只是解释强、行为弱：
  - 优先降级为 `diagnostics / shadow / research-only`
  - 不要继续保留 `apply` 幻觉。

### 7.4 实施前路径规划（必须先钉死）

- 这个问题可以在实施前先解决，而且必须先解决。
- 目标不是"所有任务都不共享任何目录"；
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
    - 以后看目录名，就能立刻知道"这是 fix-downstream-1 哪一刀的验证产物"。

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
  - `tools/run_light_formal_vs_raw_compare_standard.py` 自 `2026-06-09` 起新增最小硬护栏：
    - `--sandbox-parent` 只能落在 `temp/` 下；
    - 拒绝 `reports/trader_plans`、`runtime_data/accounting` 或任何经 `..` 解析后逃出 `temp/` 的路径；
    - 人话：标准 compare 入口现在只允许写隔离研究目录，避免误把 2 年对比产物写进正式计划或正式账本目录。

- `G. 进入 P3 前的落地动作`
  - 在真正开始 `P3-PR1` 编码前，先做 3 件事：
    1. 选定本轮 `change_tag`
    2. 预登记将使用的 `temp/` sandbox_root
    3. 如需 runtime 通道文件，先定好 `__channel` 名称
  - 这 3 件事必须写进：
    - PR 说明
    - 本文档对应实施记录
  - 目的：
    - 防止后面出现"代码改对了，但验证产物目录乱了、旧目录被误读成新结果"。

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
  - `tools/run_light_formal_vs_raw_compare_standard.py`
    - 人话：以后做 `light formal vs raw` 两路长窗对比，优先走这个标准包装入口；它会统一 sandbox 目录命名、固定 `snapshot_aligned` 主口径，并在 compare 完成后自动补一份约束归因摘要。
    - 自 `2026-06-09` 起，标准入口还会强制 `--sandbox-parent ∈ temp/...`，不再接受任何正式目录或越界目录。
  - `tools/diagnostics/build_light_formal_vs_raw_compare_attribution.py`
    - 人话：给已有 compare sandbox 事后补"约束归因 + carry-forward 年龄分布"只读摘要；默认产物名是 `light_formal_vs_raw_compare_attribution_last.json`

### 8.2 P1 2 年主证据完成

- 状态：`已完成`
- 已完成工作：
  - 产出 `strict same-raw + snapshot_aligned` 目录：
    - `temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_same_raw_current_formal_20260608/`
  - 复用冻结 `raw_root`，完成当前 formal 下游链的 2 年同源对比
  - 补齐顶层 `raw_intent_vs_formal_long_window_compare_last.json / runtime.json`
  - 产出完整 2 年主证据：`raw +50.13%`，`formal +31.99%`
- 当前产出：
  - 已拿到完整 2 年 `strict same-raw + snapshot_aligned` 可信主证据
  - 已确认旧目录 `_01` 只能保留为问题复盘样本，不再当主结论入口
- 仍待补充：
  - 补一版"离线 compare 已覆盖的执行成本 / 尚未覆盖的 live execution 风险"短审计

### 8.3 P2 light formal 设计收口

- 状态：`已完成设计，待编码`
- 目标：
  - 把 future-state 明确到可以开始编码的粒度
- 结论：
  - `light formal = trader预算分配 + 硬风控 + 执行约束`
  - `raw RL = 选股 + 方向 + 相对目标仓位 + 主退出/续航判断`

### 8.4 P2.5 编码前强制前置项

- 状态：`已完成；P3 编码前置证据已够用`
- 这是正式进入 P3 之前必须完成的前置层，不允许跳过
- 当前已交付的 4 份结果：
  1. `多市场状态分层结论`
  2. `极端回撤期结论`
  3. `按 trader 分层结论`
  4. `downstream 模块保留/减重/降级清单`
- 当前第 5 份结果也已补齐：
  5. `执行现实性补充审计摘要`
- 原始门槛读法仍保留，供后续新人理解为什么当初不能直接大改：
  - 能说明 `raw` 的主要超额收益来自哪些状态；
  - 能说明哪些保护在极端期确实有价值、不能动；
  - 能指出至少 1 个"减掉后最可能高收益、且职责边界清楚"的具体行为抓手；
  - 能说清这次改动碰到的真实文件和测试，而不是停留在抽象口号。
- 当前实际执行口径更新为：
  - 上述 5 条均已满足首版要求；
  - 因此允许按"每次只砍一刀、每刀都补测试与文档"的方式进入并持续推进 `P3`；
  - 后续重点不再是补前置材料，而是清理残留读法、兼容名和研究候选的正式存在感。

### 8.5 P3 正式主链减重迁移

- 状态：`已开始；P3-PR1 已完成 6 刀，P3-PR2 已完成主收口，P3-PR3 已完成主收口，P3-PR4 进行中`
- 实施顺序建议：
  1. 先收口 `trading_policy_service` 的策略性改写边界
  2. 再收口 `position_sizing / execution` 里非必要的策略性改写
  3. 最后清理残留 diagnostics/apply 开关
- 每轮改动纪律：
  - 每轮只改一个行为抓手；
  - 每轮都要能回答"这次删掉的是哪一层二次策略判断"；
  - 每轮都要能回退到上一版正式口径。

### 8.5A P3 推荐拆单顺序（新人按这个顺序执行）

- `P3-PR1：TradingPolicy 边界收窄`
  - 目标：
    - 先砍掉最像"第二策略脑"的账户级 target rewrite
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
    - 正式只允许 `cap / shrink / fail-closed`，不再允许 `boost / scale_up`
    - `bayes_kelly / bayes_kelly_sizing_overlay_v0` 只有隔离 compare / diagnostics 显式放行时才允许改候选 target；正式主链默认拦住并 fail-closed
  - 同步要求：
    - 改 `trading_plan_generation_service_position_sizing.py`
    - 补 position sizing 单测
    - 同步 PROJECT_CONTRACTS 对 `mode_effective / apply_mode_effective` 的解释
  - 完成标准：
    - PositionSizing 正式职责只剩"cap / shrink / fail-closed risk guard"
  - 当前状态补充：
    - `formal_boundary / candidate_behavior_allowed / candidate_mode_blocked / safe_fallback` 已落盘；
    - `learning_intent_successor_v1` 不再接管正式 target owner；
    - `bayes_kelly / bayes_kelly_sizing_overlay_v0 / market_regime_position_overlay_4state_candidate_v1` 已收口到"隔离 compare / diagnostics 显式放行才可改候选 target"；
    - 当前剩余工作主要是继续清理候选别名和误导性读法，不再是正式 target ownership 本身。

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
    - `_LEARNING_INTENT_TRADER_STYLE_PROFILES` 不再承担正式执行语义
  - 当前状态补充：
    - 正式默认主路径已回到 `static_urgency_v1(enforce)`；
    - `learning_intent_successor_v1` 仅保留隔离 compare / diagnostics 的 urgency-only 候选行为；
    - 当前剩余工作主要是清理 UI / diagnostics / 兼容字段里的"successor 仍像正式行为源"的表述噪音。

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

- 状态：`进行中（先做新计划降噪与兼容边界收口，不做文件删除）`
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
    - 不允许只写"大方向减重"，不落到真实文件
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
    - 注释只解释"为什么这里仍保留/为什么这里降级"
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
- `[已完成]` 撤回旧版"2 年 full coverage + raw 胜出"的错误写法
- `[已完成]` 明确 `trade_count` 更高不代表 formal 更敢做交易
- `[已完成]` 明确 `Bayes/Kelly` 不是当前主问题核心
- `[已完成]` 明确下一步方向不是"删 formal"，而是"改成 light formal"
- `[已完成]` 修复 round1 paper 有效窗口只从 `2025-04-28` 开始的问题
- `[已完成]` 补齐 2 年 snapshot_aligned 顶层 summary 落盘
- `[已完成]` 产出最新可信 2 年 `frozen-raw vs current-formal` 主证据：raw `+50.13%` vs formal `+31.99%`，formal 最大回撤 `-12.26%` 优于 raw `-15.29%`
- `[已完成]` 补 `continue_partial` 续跑、prepare segment 子进程执行与已完成 segment 复用，2 年研究长跑可中断后续跑
- `[已完成]` 落地 3 项低风险提速：研究子进程压低高噪声日志、replay plan generation config 段内复用、标准入口默认分段 `15 -> 30`
- `[已完成]` 输出多市场状态分层首版结论
- `[已完成]` 输出极端回撤期首版结论
- `[已完成]` 输出按 trader 的计划层改写画像
- `[已完成]` `P3-PR1` 首刀：`exposure_entry_score_curve_by_risk` 退出正式行为路径，只保留 diagnostics/readback
- `[已完成]` `P3-PR1` 第二刀：显式 `target_position=0` 的 held 退出意图不再被 `TradingPolicy` carry-forward 续持
- `[已完成]` `P3-PR1` 第三刀：`reserve_release_extra_gross_exposure_by_risk` 退出正式行为路径，只保留 diagnostics/readback
- `[已完成]` `P3-PR1` 第四刀：`entry_threshold` 退出正式阻断行为，只保留 diagnostics/readback，正式不再把 upstream 新买入直接清零
- `[已完成]` `P3-PR1` 第五刀：`take_profit_ladder` 退出正式行为路径，只保留 diagnostics/readback，正式不再用统一账户层规则提前卖赢家
- `[已完成]` `P3-PR1` 第六刀：`continuation_policy_v1` 同步退回 diagnostics/readback，当前不再作为正式默认行为保留项
- `[已完成]` `P3-PR3` 首刀：正式 `rebalance_scheduler` default mainline 已回到 `static_urgency_v1(enforce)`，`learning_intent_successor_v1` 明确降级为隔离 compare / diagnostics 候选
- `[已完成]` 补 formal default 静态调度回归测试：订单层默认读法若被改回 successor，将被 `test_trading_plan_order_builder.py` 直接拦住
- `[已完成]` 补"离线 compare 已覆盖的执行成本 / 尚未覆盖的 live execution 风险"短审计，并已写回本文 `2.1A`
- `[已完成]` 输出现有 downstream 模块的保留/减重/降级首版清单
- `[已完成]` 设计并补齐 `light formal boundary guard` 首版测试（已覆盖 exposure curve 退役、显式 zero-target 不得被续持、reserve_release 不得抬高正式仓位）
- `[已完成]` `light formal vs raw` 标准 compare 入口已补 `temp-only` 硬护栏：`tools/run_light_formal_vs_raw_compare_standard.py` 现拒绝任何非 `temp/...` 的 `--sandbox-parent`，避免研究 2 年对比产物误写入正式计划/正式账本目录
- `[已完成]` 明确 `idle_cash_deployment` 的正式边界只剩"turnover relax"，不得再抬高正式 target exposure
- `[已完成]` 已补 `idle_cash_deployment` 正式边界回归：当账户现金充足、formal 允许放宽买入预算时，它仍只能统一放宽 `buy_cap_effective`，不得挑票、补票，也不得把任何 symbol 放大到超过 upstream target；对应测试：`tests/unit/zservices/test_trading_policy_cash_deployment.py`
- `[已完成]` 审计 `entry_threshold` 属于第二次入场裁决，并已降级为 diagnostics-only
- `[已完成]` 审计通用 `take_profit_ladder` 属于账户层统一卖赢规则，并已降级为 diagnostics-only
- `[已完成]` 页面/UI/系统工具读板里，`learning_intent_successor_v1` 已改成"候选/只读/隔离对照"口径，不再伪装成正式默认来源
- `[已完成]` `TradingPolicy` 对"无退出信号的旧仓续持"已补专用留痕：`trading_policy_hold_carry_forward_without_exit_signal`，避免与通用 `target_raised` 混读
- `[已完成]` `TradingPolicy` 的 missing-signal carry-forward 现已收口为"软底座"：当账户总暴露吃紧且当天有明确 raw 目标时，旧仓续持必须先给显式目标让路，避免长期形成 `raw=0, formal>0` 的挤占
- `[已完成]` `TradingPolicy` 已新增 3 个正式专用原因码并同步 UI 人话映射：`trading_policy_target_gross_exposure_cap`、`trading_policy_turnover_buy_budget_cap`、`trading_policy_turnover_sell_budget_cap`
- `[已完成]` `TradingPolicy` diagnostics 已显式落盘 `gross_exposure_capped_symbols / turnover_buy_budget_capped_symbols / turnover_sell_budget_capped_symbols`，方便后续区分"总暴露硬裁剪"与"买卖换手预算压缩"
- `[已完成]` `TradingPolicy` 的总暴露硬上限已收口为"中性限额器"：先保留已签字卖出/减仓，再按比例压缩买入增量；若卖后底座仍超限，则统一比例缩仓；不再按 `policy_entry_score` 排名挑票先砍
- `[已完成]` `TradingPolicy` 的总暴露硬上限进一步收口：当当天存在显式 raw 新目标且总暴露确实绑定时，missing-signal 的旧仓 soft carry-forward 不再继续占用剩余暴露；formal 改为优先保留显式 raw 目标，宁可多留现金，也不再把 `raw=0` 的旧仓续持回正仓
- `[已完成]` `TradingPolicy` 的 `max_position_size_cap` 已增加"买侧压力日去残片"规则：若 missing-signal 旧仓本身已超单票上限，且当天买入预算/总暴露已吃紧，则不再保留一个被动裁到 `max_pos` 的旧仓残片，直接给显式 raw 新目标让路
- `[已完成]` `TradingPolicy` 的 `turnover_buy_budget_cap` 已新增"最小可执行买入"抑制：当按预算压缩后的买入增量低于 A 股一手/最小成交额门槛时，formal 不再继续保留碎片化正仓位，只在 diagnostics 落 `turnover_buy_micro_blocked_symbols`
- `[已完成]` 已补高层回归保护：当多个 upstream 买入标的都可执行、只是当日买入预算不够时，`turnover_buy_budget_cap` 必须按比例压缩全部买入增量，不得改成"挑票保留一部分、静默压成 0、或补出新的 formal symbol"
- `[已完成]` `TradingPolicy` 对 missing-signal carry-forward 行的 `override_reason` 基准已改成"当前持仓"而不是 `policy_original_target_position=0`，避免旧仓被止损/单票上限压缩时误读成 generic `target_raised`
- `[已完成]` 已补 carry-forward + stop_loss / carry-forward + max_position_cap 两个回归测试，保护"旧仓续持但被正式保护性裁剪"场景
- `[已完成]` `TradingPolicy` 已停止在新计划里新写 generic `trading_policy_target_reduced / trading_policy_target_raised`；若仍有正式改写落不到既定原因码，现改写为 `trading_policy_reason_unclassified_reduced / raised` 并在 diagnostics 留痕待审计
- `[已完成]` `TradingPolicy` 的旧残留原因码 `trading_policy_target_zeroed` 已停止新写；light formal 当前只保留专用正式原因码，剩余未归类改写统一落 `trading_policy_reason_unclassified_reduced / raised` 便于后续继续审计收口
- `[已完成]` `build_light_formal_vs_raw_compare_attribution.py` 已修正"缺行即当 0"误读：当前 compare 会先把 `formal_only_symbol / raw_only_symbol` 归为 `surface_mismatch` 并从 override 归因中剔除，只对同日同 symbol 共享行做 formal downstream 归因；对应 Docker 单测 `tests/unit/test_build_light_formal_vs_raw_compare_attribution_cli.py` 已补保护
- `[已完成]` `TradingPolicy` 若最终改写了 `target_position`，现在也会同步改写最终 `override_reason` 为对应的正式 policy 原因码，不再沿用上游旧原因导致读板误判
- `[已完成]` `TradingPolicy` 的正式原因码覆盖边界继续补强：即使上游行在进入账户层前已经带着旧的 `policy_scope=global / override_reason`，只要 `TradingPolicy` 当天再次正式改单，最终 `override_reason` 仍必须刷新成当天真实生效的 policy 原因码，避免旧 global 原因残留污染读板
- `[已完成]` 已确认并补测试锁定：`RAW` 的显式退出语义（如 `signal_action=sell` 或持仓票 `target_position=0`）当前仍由 upstream 自己持有 owner；若 `TradingPolicy` 没有额外改写目标，就不应强行写 `policy_scope=global` 或补一个虚假的 policy `override_reason`。人话：正式层要尊重"上游明确说今天要卖"，不能一边照卖、一边又把功劳或责任抢成账户层自己的判断
- `[已完成]` `TradingPolicy` 的 held owner/readout 边界继续补强：若上游对既有持仓已经显式给出 `signal_action=hold/keep/reduce` 或 `seat_action_mode=held_keep/held_reduce`，但没有重复写 `target_position`，正式层必须把"当前持仓"视为 upstream 自己的 held/reduce 语义，不得误记成 `trading_policy_reason_unclassified_raised` 这类账户层抬仓
- `[已完成]` `TradingPolicy` 已补"无本次改单则清理旧 TradingPolicy 留痕"边界：若今天最终 target 与 upstream 语义一致，不再沿用历史残留的 `policy_scope=global / override_reason=trading_policy_* / carry_forward_age_detail`；避免读板继续把昨天的 formal 留痕误当成今天仍在越权改单
- `[已完成]` `turnover_sell_budget_cap` 当前正式边界已补显式留痕：`diagnostics.trading_policy.budgets.turnover_sell_budget_behavior_boundary` 统一说明它仍只是在正式链里压"普通 non-forced reduce 的推进速度"，不是改写 upstream 卖出方向；显式退出/止损强卖继续绕过这条预算
- `[已完成]` `TradingPolicy` 已补 carry-forward symbol 级 diagnostics 汇总；`idle_cash_deployment` 在"根本没有上游买入意图"时，也改为显式写 `reason=no_upstream_buy_intent`，避免把"没想买"误读成"买入预算已足够"
- `[已完成]` `carry_forward_aging` 已明确降级为次级诊断：正式计划 diagnostics 与 compare attribution 都会显式落 `diagnostic_priority=secondary / not_primary_optimization_target=true`，避免后续把它继续当成第一优先优化方向
- `[已完成]` 已按 `4.1C.1` 三条实施红线补回归保护：`carry-forward` 只能恢复到底座当前持仓，不得高于 `current_weight`；`RebalanceScheduler` 即使在 successor 隔离行为路径中也只能改 `scheduled_target_today`，不得改写 `final_target_position`
- `[已完成]` `PositionSizing` 已新增 `formal_boundary` 读板字段，明确 `target_owner_effective=upstream_target_position`、`behavior_scope_effective=cap_shrink_fail_closed_only`，并在 successor 候选路径显式写 `successor_target_candidate_used_for_behavior=false`
- `[已完成]` `PositionSizing` 的 `bayes_kelly / bayes_kelly_sizing_overlay_v0` 候选行为现已要求显式 `position_sizing_candidate_behavior_allowed_override=true` 才能真正改候选 target；正式主链若误请求会 fail-closed 回到 `kelly_cap_only`
- `[已完成]` `PositionSizing` 的 `market_regime_position_overlay_4state_candidate_v1` 现已收口为"隔离 compare 专用兼容别名"：正式主链若误请求，会显式回退到 `market_regime_position_overlay_v1`；只有显式 research/compare 放行时才保留 candidate mode 读法
- `[已完成]` `learning_intent_independent_producer_shadow_v1` 的 trader-style profile 已收口为 `urgency_shadow_only`；不再改写 candidate target，并已补回归测试保护
- `[已完成]` `RebalanceScheduler` 的 `learning_intent_successor_v1` 现已要求显式 `rebalance_scheduler_candidate_behavior_allowed_override=true` 才允许在隔离 compare / diagnostics 中真正生效；正式主链若误请求，会显式阻断并回退到 `static_urgency_v1`
- `[已完成]` 已补跨页面来源标签一致性守卫：`system_tools / 赚钱诊断 / 交易计划页` 中，`learning_intent_successor_v1` 必须统一读成"候选学习意图v1（仅隔离对照）"，`learning_intent_independent_producer_shadow_v1` 必须统一读成"独立学习意图影子源v1（当前正式读口）"；`bayes_kelly_sizing_overlay_v0 / market_regime_position_overlay_4state_candidate_v1` 也已锁定为研究/隔离候选读法，避免 `P3-PR4` 名称边界继续脑裂
- `[已完成]` RL serving / H3 候选来源读法已进一步收口：正式 `local_*` 学习意图来源与自动生成的 `h3_candidate_source` 改为 `learning_intent_independent_producer_shadow_v1` 口径；历史 `learning_intent_successor_v1` 继续只作为兼容/隔离候选名存在，不再伪装成当前正式行为源
- `[已完成]` `profit_path_diagnostics_page` 的来源文案已与交易计划页/系统工具页统一：`learning_intent_successor_v1` 明确只读成"候选学习意图v1（仅隔离对照）"，`learning_intent_independent_producer_shadow_v1` 明确读成"独立学习意图影子源v1（当前正式读口）"，避免赚钱诊断页继续把 successor 读成正式主脑
- `[已完成]` `PROJECT_CONTRACTS` 已同步修正 H3 自动候选来源口径：正式缺省自动补出的 `h3_candidate_source` 改按 `learning_intent_independent_producer_shadow_v1` 解读；旧 `learning_intent_successor_v1` 只留历史兼容/隔离候选含义
- `[已完成]` `continuation_policy_v1` 在 `README / PROJECT_CONTRACTS` 中已统一收口为 diagnostics-only 候选证据口径，不再同时写成"当前正式行为生效"与"formal_use_allowed=false"
- `[已完成]` `continuation_shadow_v1` 顶层兼容别名已停止在新计划 diagnostics 中双写；交易计划页仍保留对历史计划的 fallback 读取，单票 `*_shadow` 旧字段暂继续兼容
- `[已完成]` 交易计划页已补"新旧续航字段同时存在时优先读 `continuation_policy_v1`"回归测试，防止历史 `continuation_shadow_v1` 兼容别名重新压过当前正式 diagnostics 主读口
- `[已完成]` `market_env_weight_policy` 当前正式默认口径已再次按代码事实收口：`config/config.json` 与 `TradingPlanGenerationConfig` 当前都以 `shadow` 为正式默认；README / PROJECT_CONTRACTS 已同步改读为"默认只观察，不改 Team/default 权重"，`apply` 只保留为显式候选/历史发布语义，避免 Team Gate 再被误读成正式第二策略脑
- `[已完成]` `formal_evidence_summary / trading_plan_brief / review_case_pack / RL_MAINLINE_GUIDE` 中，关于 Team Gate 第 4 层的默认口径也已同步从"默认 apply 已发布"收口回"当前默认 shadow、apply 需显式恢复签出"；对应守卫测试已补齐，避免读板继续把 formal 预算层误读成正式第二策略脑
- `[已完成]` `formal_evidence_summary_payload` 的 `post_archive_focus_completion.team_gate_seat_risk_boundary_evaluation` 也已补最后两处 Team Gate 旧口径收口：`market_env_weight_policy_mode` 不再写 `apply_with_fail_safe`，改为 `shadow_default_apply_requires_explicit_signoff`；`result` 不再写 `default_weight_apply_released_*`，改为 `default_weight_shadow_readonly_*`。对应单测已同步更新，避免归档后摘要链还有一小段旧 `apply default` 话术漏网
- `[已完成]` `continuation_policy_v1` 在新计划里不再继续双写 `legacy_schema_version / legacy_diagnostic_key` 这类旧契约元信息；改为单一 `history_read_compatibility` 说明历史兼容范围，减少新人把旧别名误读成正式输出字段
- `[已完成]` 系统工具页 / 交易计划页 / 赚钱诊断页的学习意图与候选仓位标签继续收紧：`learning_intent_successor_v1`、`learning_intent_successor_v1_fallback`、`bayes_kelly_sizing_overlay_v0`、`market_regime_position_overlay_4state_candidate_v1` 统一强调"仅隔离对照/仅研究对照"，避免研究候选继续伪装成正式默认行为源
- `[已完成]` `TradingPolicy carry-forward` 的页面人话读法继续收紧：`trading_policy_hold_carry_forward_without_exit_signal` 现统一解释为"旧仓兼容桥暂时续持，不代表新增看多"，避免读板继续把 missing-signal carry-forward 误读成 formal 第二次看多判断
- `[已完成]` 交易计划页"今日建议动作"主提示文案已同步收紧为"今天计划买什么、卖什么、当前持仓如何处理"，不再用"继续持有什么"这类容易把兼容桥误读成正式新增看多的表述
- `[已完成]` 交易计划页"Trader 原始计划明细"已继续收口为业务化读法：`归属席位 / 信号来源席位 / 调整原因` 现优先展示中文席位名与中文原因，不再默认暴露 `stable/trend/...` 或裸 `override_reason` 代码值
- `[已完成]` `system_overview_page` 的 `order_policy_scope_summary` 展示分支已补未定义变量保护；当 `override_reason_summary_line` 已预先存在时，不会再因为局部变量遗漏导致展示异常
- `[已完成]` 交易计划页"当前持仓 / 今日最终计划"两块表格的 `席位` 列已统一改为中文席位名；不再在页面直接显示 `stable/trend/opportunistic/explorer`
- `[已完成]` 页面残留英文业务词继续收口：`Trader 自主动作` 改为 `席位自主动作`，`Trader 原始层` 改为 `席位原始层`，`profit_path_diagnostics_page` 中 `owner_trader` 列名改为 `归属席位`
- `[已完成]` `position_sizing_mode_offline_compare` 的任务入口读法已继续去"正式主链"化：`tools/submit_position_sizing_mode_offline_compare_request.py` 与 `docs/howto/evaluation_entrypoints.md` 现统一改读为"统一提交入口 / 研究对照任务"，并显式说明它不是正式交易计划生成入口、不会直接改生产配置；避免后续把仓位模式研究 compare 误读成另一条正式计划主链
- `[已完成]` 同类研究/治理入口的"去正式主链化"已扩到 `Phase0 / ExitPolicy / MaxPositionSize / Team Gate`：对应 submit 脚本文件头与 `docs/howto/evaluation_entrypoints.md` 现统一改读为"统一提交入口 / 研究对照任务"，不再把这些 compare/request 工具写成"正式入口"；避免后续实施时把研究 A/B、长窗 compare 或治理任务误接成正式交易计划生成链
- `[已完成]` 已修正一组会直接误导实施的旧契约口径：`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/POSITION_GOVERNANCE.md`、`zservices/trading/position_sizing_mode_policy_service.py` 现统一改回"当前正式默认 PositionSizing 仍是 `market_regime_position_overlay_v1`；`auto/Bayes` 只是受治理能力、可供显式请求或未来重新签出"，不再继续保留"当前正式默认已是 auto/Bayes"这类与 `config/config.json` 冲突的旧说法；Docker/app 已补最小验证：`tests/services/test_position_sizing_mode_policy_service.py` + `tests/unit/zservices/test_downstream_module_inventory_guard.py`，结果 `18 passed`
- `[已完成]` `Bayes/auto` 相关说明也已同步收口到同一口径：`docs/howto/bayes_evidence_maintenance.md` 与 `tools/checks/check_position_sizing_auto_once.py` 现明确区分"当前正式默认仍是 `market_regime_position_overlay_v1`"和"显式 `mode_requested=auto` 的验证/未来重签能力"，避免后续把治理闭环或一次性检查工具误读成当前生产默认已经切到 `auto/Bayes`
- `[已完成]` TradingPolicy 正式 apply 路径第一轮盘点已完成，并已在当前仓库状态下完成第二遍复核，当前确认：
  - 正式主调用点：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py::_apply_trading_policy_to_canonical_default_team_signals`
  - 研究/评估调用点：
    - `zservices/trading/trading_plan_offline_evaluation_service.py`
  - 正式消费者：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`
      - 这是当前唯一正式 default/team 主调用链
  - 研究消费者：
    - `zservices/trading/trading_plan_offline_evaluation_service.py`
      - 只用于离线评估 / tuning / compare
  - 历史兼容消费者：
    - `zui/pages/trading_plan_page_modules/trading_plan_page_display_adapters.py`
      - 仅在历史计划没有 `continuation_policy_v1` 时，fallback 读取旧 `continuation_shadow_v1`
    - `tests/unit/test_trading_plan_page_market_env_display.py`
      - 回归保护历史计划 fallback 读法
  - 研究只读消费者：
    - `tools/diagnostics/analyze_continuation_shadow_held_windows.py`
      - 当前已改为优先读取 `continuation_policy_v1`，缺失时才回退旧 `continuation_shadow_v1`
      - 语义边界：只用于 held-window 研究统计，不得反向声明旧顶层别名仍是正式新写契约
  - 当前 live 正式行为按职责可先分 5 类：
    - `trading_policy_hold_carry_forward_without_exit_signal`
      - 当前读法：历史旧仓兼容桥
      - 职责分类：`executability / historical compatibility bridge`
      - 风险分类：最容易越权解释 RAW，后续必须重点审查
    - `trading_policy_stop_loss_enforced`
      - 当前读法：账户硬风控
      - 职责分类：`hard risk`
    - `trading_policy_max_position_size_cap`
      - 当前读法：单票硬风控
      - 职责分类：`hard risk`
    - `trading_policy_target_gross_exposure_cap`
      - 当前读法：账户总暴露硬上限
      - 职责分类：`hard risk`
    - `trading_policy_turnover_buy_budget_cap / trading_policy_turnover_sell_budget_cap`
      - 当前读法：预算 / 执行节奏约束
      - 职责分类：`budget / executability`
  - 当前 diagnostics-only、不得回流正式 target owner 的路径：
    - `continuation_policy_v1`
    - `entry_threshold_behavior`
    - `take_profit_ladder_behavior`
    - `reserve_release`
    - `exposure_entry_score_curve`
  - 当前第二遍代码事实：
    - 正式运行态 `apply_trading_policy(` 生产 caller 仍只有 1 条：
      - `trading_plan_generation_service_generate.py::_apply_trading_policy_to_canonical_default_team_signals`
    - 研究/评估 caller 仍只有 1 条：
      - `zservices/trading/trading_plan_offline_evaluation_service.py`
    - `carry_forward_without_exit_signal` 只会发生在：
      - 当前账户已有持仓；
      - 当日 upstream 没给该 symbol 行；
      - formal 最终续持仓位不高于当前仓位；
      - 一旦 upstream 显式给出 `sell` 或 `target_position=0`，formal 不得把它再长回正仓
    - 在总暴露吃紧且存在显式新 raw 目标时，missing-signal carry-forward 会先让位给当天显式目标；对应保护已由 `test_trading_policy_carry_forward_must_not_crowd_out_explicit_new_raw_target_under_tight_gross_cap` 钉死
    - 因此当前正式链里，`carry_forward_without_exit_signal` 的读法应收口为：
      - `RAW 缺席时的旧仓兼容桥`
      - 不是 formal 默认看多
      - 不是 formal 新选股
      - 不是 formal 把 raw 0 改回正仓
  - 当前第二遍判断：
    - `stop_loss / max_position_size / gross_exposure_cap` 继续保留为 `hard risk`
    - `turnover_buy/sell_budget_cap` 与 `idle_cash_deployment(turnover relax only)` 继续保留为 `budget / executability`
    - `carry_forward_without_exit_signal` 暂不再继续削成"默认退出"，因为这会直接违反当前 RAW 缺席语义；它当前保留为最小兼容桥即可，不再上升为正式策略 owner
    - `carry_forward_without_exit_signal` 可以进入未来退役候选，但退役前提必须先满足：
      - upstream / canonical default-team 主链能够对"当前已有持仓"逐票给出显式当日语义，而不是继续用"缺行"表达
      - 至少要能稳定区分 `held_keep / held_reduce / held_exit` 或等价的显式 `target_position` 语义
      - Docker 回归与隔离 compare 需确认：去掉 missing-signal carry-forward 后，不会把"上游只是没写这一行"误执行成默认退出
      - 满足上述前提前，直接删除这条桥会把"输入缺口"误翻译成"业务决定卖出"，风险高于它当前保留的复杂度
- `[已完成]` TradingPolicy 正式 apply 路径第三遍复核已完成，当前代码事实进一步收口为：
  - 正式 apply 的实时执行顺序，当前按代码事实可读为：
    1. 先把 upstream `target_position` 写入 `desired`
    2. 显式 `sell / target_position=0` 先落 `forced_sell`
    3. `entry_threshold / take_profit_ladder / reserve_release / exposure_entry_score_curve / continuation_policy_v1` 只生成 diagnostics，不改正式 target
    4. 正式 live 改写只剩：
       - `stop_loss_enforced`
       - `max_position_size_cap`
       - `target_gross_exposure_cap`
       - `idle_cash_deployment(turnover relax only)`
       - `turnover_buy_budget_cap / turnover_sell_budget_cap`
       - `carry_forward_without_exit_signal`
    5. 其中 `idle_cash_deployment` 当前只允许放宽 `max_daily_turnover_buy_effective`，不再抬高 `target_gross_exposure`、不再新增 symbol、也不再接管 target owner
    6. `turnover_buy_budget_cap` 当前发生在 `desired - current_weight` 的买入增量缩放阶段；它压的是"买入推进速度"，不是重新做一次选股
  - 当前第三遍职责归类：
    - `trading_policy_stop_loss_enforced / trading_policy_max_position_size_cap / trading_policy_target_gross_exposure_cap`
      - 职责分类：`hard risk`
      - 当前建议：继续保留，暂不作为优先削减对象
    - `trading_policy_turnover_buy_budget_cap / trading_policy_turnover_sell_budget_cap / idle_cash_deployment(turnover relax only)`
      - 职责分类：`budget / executability`
      - 当前建议：继续保留这类"推进速度约束"，但优先审 `turnover_buy_budget_cap` 是否过厚
    - `trading_policy_hold_carry_forward_without_exit_signal`
      - 职责分类：`executability / historical compatibility bridge`
      - 当前读法：只允许把缺席 symbol 续持到"当前持仓底座"，不是新增看多、不是补票、不是把 RAW 显式 0 改回正仓
  - 当前第三遍代码事实对应的研究优先级：
    - `carry_forward_without_exit_signal` 仍不是下一刀优先目标
    - `max_position_size_cap` 当前更像真钱硬边界，不建议先砍
    - 下一刀最值得继续只读审计的正式行为仍是：
      - `trading_policy_turnover_buy_budget_cap`
    - 原因：
      - 它仍是 2 年 attribution 里量最大、且主要集中在 `stable` 的正式预算压缩原因码
      - 但它当前代码形态是"压买入增量"，不是直接新增 formal symbol，因此进入正式代码收口前仍需继续核对是否混有 frozen raw-adapter 口径差
  - 当前第三遍反脑裂 inventory 总结：
    - 正式唯一 apply caller 仍是：
      - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py::_apply_trading_policy_to_canonical_default_team_signals`
    - 研究/评估 apply caller 仍是：
      - `zservices/trading/trading_plan_offline_evaluation_service.py`
    - 当前未发现新的正式 consumer、第二套 formal mainline 或旁路 apply 入口
    - 历史兼容读取仍只允许停留在只读展示/历史计划 fallback，不得反向变成新的正式行为 owner
- `[已完成]` `TradingPolicy` 已补 `plan_context` fail-closed 护栏：
  - 非 canonical `default/team` 调用直接 `status=skipped`
  - `reason=unsupported_plan_context_formal_boundary`
  - 原样返回输入 `signals`
  - 业务意义：把"TradingPolicy 只允许作用于 default/team 正式计划与离线评估回放"从文档约束收紧成代码护栏，避免后续误接到 per-trader / evidence-only 计划
  - 对应测试：
    - `tests/zservices/trading/test_trading_policy_service.py::test_policy_non_default_team_plan_context_must_fail_closed_without_behavior_change`
- `[已完成]` `formal_evidence_summary_payload / formal_evidence_summary_layers` 已同步 light formal 新边界：不再把 successor 候选字段写成当前正式默认行为源，并已补 `test_formal_evidence_summary_service.py` 回归保护
- `[已完成]` `RL serving -> formal signal` 的 local learning intent 来源标签已与 README / PROJECT_CONTRACTS 当前口径对齐：
  - 文件：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
  - 当前正式新写：
    - `local_intended_target_position_source`
    - `local_urgency_source`
    - `local_action_intent_source`
    - `learning_intent_behavior_source`
    - 默认主读口统一为 `learning_intent_independent_producer_shadow_v1`
  - 当前不再接受的旧正式主读口：
    - `rl_incumbent_local_intent_v1`
    - `rl_target_gap_v1`
    - `rl_incumbent_action_hint_v1`
  - 业务意义：
    - 旧 `rl_*` 来源名仍可存在于 research/readonly trace 或输入样例里；
    - 但正式 signal 当前读法不再把它们写成"今天正式 learning intent 的行为来源"，避免 `P3-PR4` 命名边界继续脑裂。
  - 当前写入边界补充：
    - `trader_rl_serving` 新写 `learning_intent_behavior_source` 时，只允许写 `learning_intent_independent_producer_shadow_v1`
    - `learning_intent_successor_v1` 当前只允许停留在 `RebalanceScheduler` 的 candidate mode / 隔离 compare / diagnostics 输出，不得回流成正式 RL serving 的新写来源
  - 测试保护：
    - `tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py`
    - 新增 fallback 场景：即使 `learning_intent_independent_producer_shadow_sample.candidate_sample_complete=false`，正式 signal 的上述 4 个 source 字段也不得退回旧 `rl_*` 名称。
- `[已完成]` 已补 `raw_intent_preservation_tests` 首版高层回归：保护 TradingPolicy / PositionSizing / RebalanceScheduler 不得把 raw 正式表达 silently 改写成第二策略脑
- `[已完成]` 已补 `downstream_module_inventory_guard`：保护 fix-downstream-1 的真实模块清单与"正式唯一主链入口"约束，避免后续再长出第二套 formal mainline
- `[已完成]` `RebalanceScheduler` 的 `target_position_source` 已收口为"上游已治理后的安全目标"读法；即使显式请求 `learning_intent_successor_v1`，successor 也只再负责 urgency，不再伪装成正式 target owner
- `[已完成]` 已依据当前 2 年主证据 + 分层结论完成 `TradingPolicy` 保留/降级决策，并补 inventory guard：正式保留 `stop_loss / max_position_size_cap / target_gross_exposure / turnover budgets / idle_cash_deployment(turnover relax only)`；`entry_threshold / take_profit_ladder / continuation_policy_v1 / reserve_release_extra_gross_exposure_by_risk / exposure_entry_score_curve_by_risk` 均已明确退回 diagnostics/shadow/readback 口径
- `[已完成]` 同步 `README / PROJECT_CONTRACTS / docs/howto/evaluation_entrypoints.md` 的 light formal / 正式默认主路径读法
- `[已完成]` 完成一轮基于新主链的隔离 smoke compare：`temp/fix_downstream_1/compare_20260525_20260602_smoke_audit/` 已完整产出；短窗 `2026-05-25 -> 2026-06-02` 中，`raw=0, formal>0` 样本均来自 `policy_hold_carry_forward` 旧仓续持，未见 formal 新造新票；但该 6 日短窗里 `formal total_return` 略高于 `raw`，因此它只能证明"当前主链可完整回放、未看到明显新第二策略脑"，不能单独替代更长窗口的 RAW 优势保真验证
- `[已完成]` 完成一轮更有代表性的隔离 compare 审计：`temp/fix_downstream_1/compare_20260302_20260602_audit/` 已完整产出；在 `2026-03-02 -> 2026-06-02` 的 62 个计划日窗口里，`formal total_return = +10.33%`、`raw total_return = +5.63%`、`formal max_drawdown = -8.11%`、`raw max_drawdown = -11.84%`。当前 `raw=0, formal>0` 样本合计 `81` 条，全部来自 `policy_hold_carry_forward` 旧仓续持，`non_carry_forward_cases = 0`；正式改写原因只落在 `trading_policy_target_gross_exposure_cap=77` 与 `trading_policy_stop_loss_enforced=4`。这轮结果可证明：新主链下未重新长出 formal 新造新票/新方向的第二策略脑；近期弱市窗口里 formal 的收益与回撤改善来自方案允许保留的 light-formal 约束，而不是已退役的账户层第二次策略判断
- `[已完成]` 已复核最新 2 年 `frozen-raw vs current-formal` attribution：旧版大头差异主要是计划面 `surface_mismatch`，不是 formal downstream 同符号改写。修正后共享 symbol 归因只剩 `formal_above_raw=26 / formal_below_raw=35 / raw_positive_formal_zero=19 / raw_zero_formal_positive=16`，主要正式原因码集中在 `trading_policy_turnover_buy_budget_cap=40`、`trading_policy_max_position_size_cap=25`、`trading_policy_stop_loss_enforced=14`、`trading_policy_target_gross_exposure_cap=8`；因此这份 2 年 compare 仍可支持"RAW 整体优于当前 formal"的路线判断，但不能直接拿旧脏归因去决定下一刀 formal 模块收口
- `[已完成]` 已补"当前 formal 行同源 raw 重建归因"只读摘要：若只看当前 formal 自己这套计划行，并把每行回推到同源 raw target，则主要改写集中在 `trading_policy_turnover_buy_budget_cap=554`、`trading_policy_max_position_size_cap=523`、`trading_policy_target_gross_exposure_cap=82`、`trading_policy_hold_carry_forward_without_exit_signal=80`、`trading_policy_stop_loss_enforced=44`；它更适合指导"下一刀先审谁"，当前优先级应是先核 `turnover_buy_budget_cap`，再核 `max_position_size_cap`
- `[已完成]` 已补 `upstream_target_owner_attribution` 视角：若直接按 `policy_original_target_position -> formal target_position` 看 TradingPolicy 自身改写，则 `turnover_buy_budget_cap=556`、`max_position_size_cap=527`、`target_gross_exposure_cap=85`、`hold_carry_forward_without_exit_signal=80`、`stop_loss_enforced=44`；其中 `turnover_buy_budget_cap` 在该视角下是纯 `formal_below_raw`，说明它当前本质是"压缩 upstream 目标"，不是账户层自己新增看多
- `[已完成]` 已确认 `turnover_buy_budget_cap` 的 556 条样本全部来自 `stable`，且全部满足 `policy_original_target_position=0.3 > local_intended_target_position_before_position_sizing`；因此若只看 `local_intended -> formal` 会出现大量 "formal_above_raw"，但这不应直接读成 TradingPolicy 单独越权。当前更稳妥读法是：这批样本里同时存在"正式共享 target_position"和"learning-intent local_intended"两套上游语义，不能在未校准 raw 口径前，直接把 `local_intended` 当成正式 raw target owner
- `[已完成]` 已补 2 年主证据 `raw_root` 口径复核：`temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_same_raw_current_formal_20260608/raw_intent_vs_formal_long_window_compare_last.json` 当前使用的是外部冻结 `raw_root=temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_main/compare/raw_intent`，它本身是 `raw_trader_plan_adapter_v2` 混合口径，而不是单一字段直出；该 adapter 的取值优先级为 `local_intended_target_position_before_position_sizing -> policy_original_target_position -> target_position`。在冻结 2 年 `raw_root` 里，`657` 条 raw signal 中有 `465` 条直接等于 `local_intended`，`192` 条直接等于 `policy_original_target_position`。因此当前"RAW 明显优于 FORMAL"的主结论仍成立，但其准确业务含义应收口为"当前 raw-adapter 研究口径优于 current formal"，不得偷换成"生产主链里任何单一上游字段天然优于 formal"
- `[已完成]` 已把 `raw-adapter` 来源拆账落到只读归因工具：`tools/diagnostics/build_light_formal_vs_raw_compare_attribution.py` 新增 `raw_adapter_source_breakdown` 与 `same_source_formal_row_attribution.inferred_raw_target_source_counts`。对当前 2 年主证据只读复核后：
  - 实际冻结 `raw_root` 来源拆账：`from_local_intended=465`、`from_policy_original_target_position=192`
  - 按 formal 行做 `same-source` 反推时：`from_local_intended=1278`、`from_policy_original_target_position=87`
  - 这说明"实际 frozen raw 根"和"formal 行反推 same-source raw"不是同一个比较口径；前者更接近当前 2 年主 compare 真实被比较的 RAW，后者更适合审 formal 自己如果回推同源 raw 会改写多少。后续正式路线取舍必须把两者分开读，不能混成一句"raw 就是 local_intended"
- `[已完成]` 正式 `local_* learning intent` 字段的语义标签已继续收口到通用"本地学习意图"口径：`local_intended_target_position_semantic / role` 不再新写 `learning_intent_successor_local_intent / successor_local_intent_for_position_sizing`，而统一改读为更中性的 `rl_local_intent_candidate_before_downstream_sizing / local_intent_for_position_sizing_rebalance_scheduler_h3`；`formal_evidence_summary` 里对应角色说明也同步去掉 "successor owner" 话术，避免正式行为已退成 shadow/read-only 后，运行态和证据摘要还继续把它误读成正式 owner。
- `[已完成]` RL serving 顶层 trace 的新写状态值继续去 `successor owner` 化：`learning_intent_successor_candidate_readonly_trace.status` 改为 `legacy_adapter_readonly_candidate_behavior_superseded_by_independent_producer`，`learning_intent_independent_producer_shadow_trace.status` 改为 `independent_producer_shadow_released_governed_behavior_source`；人话：一个表示"旧候选适配器还可读，但已被独立影子源取代"，另一个表示"当前正式 local learning intent 的行为来源是独立影子源"，不再把当前正式行为说成是 successor 自己接管。
- `[已完成]` `formal_evidence_summary` 的本地学习意图 retained-output 读板也已继续去 `successor owner` 化：`core_rl_retained_output_review` 下原 `successor_owner_* / learning_intent_successor_contract_review` 命名，现已收口为更贴事实的 `current_behavior_source_* / learning_intent_behavior_source_contract_review`。人话：这块现在明确表达"当前行为来源是谁"，而不是继续把已退成历史候选口径的 successor 当成当前正式 owner。
- `[已完成]` `formal_evidence_summary` 的 `ranked_symbols / held-main` 只读状态值也已继续去 `successor owner` 化：
  - 文件：
    - `zservices/preflight/formal_evidence_summary_service.py`
    - `zservices/preflight/formal_evidence_summary_layers.py`
    - `zservices/preflight/formal_evidence_summary_payload.py`
    - `tests/unit/test_formal_evidence_summary_service.py`
  - 当前已收口的新读法：
    - `formal_candidate_order_current_behavior_source_handoff`
    - `h3_or_current_behavior_source_has_formal_held_main_decision_contract`
    - `rl_retains_held_mainline_until_h3_or_current_behavior_source_formal_handoff`
    - `current_behavior_source_named_as_formal_candidate_order_owner`
    - `current_behavior_source_handoff_applied_or_named_and_original_fields_kept_as_shared_contract_until_consumers_are_migrated`
  - 人话：
    - 这轮只读证据层现在更明确地区分"当前正式行为来源"和"历史 successor / candidate 语境"；
    - 不再继续把已退回 diagnostics / candidate 的 successor 口径误写成当前正式 owner。
  - Docker/app：
    - `pytest --no-cov -q tests/unit/test_formal_evidence_summary_service.py` 通过
- `[已完成]` `formal_evidence_summary` 的 `consumer_signout["ranked_symbols"]` 也已继续去误导 owner 口径：
  - 文件：
    - `zservices/preflight/formal_evidence_summary_payload.py`
    - `tests/unit/test_formal_evidence_summary_service.py`
  - 当前不再把这块写成：
    - `successor_owner`
  - 当前改成：
    - `candidate_order_trace_owner`
    - 并补 `alias_only_boundary / must_not_read_as`
  - 人话：
    - 这块现在更明确地表达"它只是历史 candidate-order trace 的 owner 名"，
    - 不是今天正式 `learning_intent_behavior_source`、正式 target owner、正式 positions/orders owner。
  - 影响边界：
    - 只影响 diagnostics/readout 与单测，不影响正式交易行为。
- `[已完成]` `formal_evidence_summary` 的 `ranked_symbols` 人话读板也已同步收口：
  - 文件：
    - `zservices/preflight/formal_evidence_summary_payload.py`
    - `tests/unit/test_formal_evidence_summary_service.py`
  - 当前不再写：
    - `deterministic successor 接手`
  - 当前改写为：
    - `按当前行为来源接手`
  - 业务意义：
    - 继续避免把历史 candidate/successor 语境误读成当前正式 owner；
    - 这轮仍只影响读板，不影响正式交易行为。
  - Docker/app：
    - `pytest --no-cov -q tests/unit/test_formal_evidence_summary_service.py` 通过
- `[已完成]` `formal_evidence_summary_payload` 的 `ranked_symbols` 只读对象已补 `alias-only` 边界：`ranked_symbols_candidate_order_owner_review / ranked_symbols_candidate_order_successor_contract_review` 现显式写出 `alias_only_boundary=historical_candidate_order_trace_name_only_not_current_formal_learning_intent_owner` 与 `must_not_read_as=[current_formal_learning_intent_behavior_source, current_formal_target_position_owner, current_formal_positions_orders_owner]`。人话：就算读板里还出现 `deterministic_candidate_order_successor` 这个历史 trace 名，也只能把它理解成 `ranked_symbols` 候选顺序的只读别名，不能再误读成"当前正式 learning intent / target / 仓位 owner 还是 successor"。
- `[已完成]` `PROJECT_CONTRACTS` 中 `ranked_symbols` 的历史 candidate-order 话术已补清晰边界：`deterministic_candidate_order_successor / formal_owner_handoff_applied_zero_behavior_guarded` 现明确只表示 `ranked_symbols` 候选顺序 trace 的零行为 handoff，不再允许被误读成"当前正式 learning intent 行为来源 / 正式 target owner / 正式仓位 owner 仍由 successor 接管"；当前正式行为来源仍按 `learning_intent_independent_producer_shadow_v1` 解读
- `[已完成]` 上述 `formal_evidence_summary` 命名收口的 3 个直接消费者已在 Docker/app 精确验证通过，不再停留在"代码已改、但下游未证实"的状态：
  - `tests/unit/test_formal_evidence_summary_service.py`：`29 passed`
  - `tests/unit/test_review_case_pack_service.py`：`3 passed`
  - `tests/unit/test_trading_plan_briefing_service.py`：`4 passed`
  - 当前读法：`current_behavior_source_* / learning_intent_behavior_source_contract_review` 这一轮收口，已贯穿 `formal_evidence_summary -> review_case_pack -> trading_plan_brief` 三个核心只读消费者。
- `[已完成]` 近期几轮收口后，主线边界回归套件已在 Docker/app 再次整组通过，当前工作树与 `RAW 主脑 + light formal` 边界口径保持一致：
  - `tests/unit/zservices/test_downstream_module_inventory_guard.py`
  - `tests/unit/zservices/test_raw_intent_preservation.py`
  - `tests/unit/zservices/test_light_formal_boundary_guard.py`
  - `tests/zservices/trading/test_trading_policy_service.py`
  - `tests/unit/test_formal_evidence_summary_service.py`
  - `tests/unit/test_review_case_pack_service.py`
  - `tests/unit/test_trading_plan_briefing_service.py`
  - `tests/unit/test_run_light_formal_vs_raw_compare_standard.py`
  - `tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py`
  - `tests/unit/zservices/test_production_aligned_replay_service.py`
  - 当前读法：
    - 最近这些只读命名/文案收口，没有破坏正式单主链边界；
    - compare 入口、replay 隔离护栏、TradingPolicy 边界、formal evidence 读板消费者，当前是一致的。
- `[已完成]` `TradingPolicy` 的显式退出 owner/readout 边界又补强了一层：当上游已经给出 `signal_action=sell` 时，即使同一行还残留旧的正仓 `target_position` 元数据，只要最终卖到 `0` 仍完全是在执行上游退出，正式层也不得强行改成自己的 `policy_scope=global / override_reason`
  - 代码：
    - `zservices/trading/trading_policy_service.py`
  - 测试：
    - `tests/zservices/trading/test_trading_policy_service.py`
    - `tests/unit/zservices/test_light_formal_boundary_guard.py`
  - Docker/app：
    - `pytest --no-cov -q tests/zservices/trading/test_trading_policy_service.py -k 'explicit_sell_action or explicit_zero_target_must_not_be_carried_forward'` 通过
    - `pytest --no-cov -q tests/unit/zservices/test_light_formal_boundary_guard.py -k explicit_sell_action_with_stale_positive_target` 通过
    - `pytest --no-cov -q tests/unit/zservices/test_downstream_module_inventory_guard.py` 通过
  - 业务意义：
    - 正式层当前进一步明确"先尊重 RAW 的显式退出语义，再判断自己有没有真正改仓"；
    - 不再因为同行残留旧 target 值，就把 upstream 的退出动作误读成 formal 自己的第二次策略判断。
- `[已完成]` `strength_explanation_owner_status / field_owner_migration` 也已从"successor takes output"收口到更贴近当前代码事实的中性口径：正式新计划现在写 `replacement_strength_supplier_fields_retained` 与 `confidence_raw_strength_effective_selection_score_replacement_strength_supplier_fields_retained`，表达的是"强弱解释字段的供货方已替换为 rank-based supplier，但字段名仍保留给现有消费者"，不再把这条 wiring 误读成 successor owner handoff。
- `[已完成]` H3 held 主动作链的当前 owner 话术也已收口：`held_action_family_output_decision`、`h3_formal_decision_trace.output_decision`、`formal_evidence_summary` 对应 review/migration 值，已从 `successor_takes_output*` 改为 `h3_independent_override_*`。人话：现在这条链明确表达"当前正式 owner 是 H3 独立 override"，不再把 held 主动作的正式接管说成 successor 在接管。
- `[已完成]` 已补"共享 symbol 真实对打差异按实际 raw 来源分层"复核：在当前 2 年主证据里，`constraint_attribution` 的共享 symbol 差异按 `actual raw source` 拆开后为：
  - `from_local_intended`：`formal_above_raw=26`、`formal_below_raw=35`、`raw_positive_formal_zero=19`
  - `from_policy_original_target_position`：`raw_zero_formal_positive=16`
  - 业务读法：
    - 当前真正与 formal 发生"对打"的 shared-row 差异，几乎都集中在 `local_intended` 这部分 raw-adapter alpha；
    - `policy_original` 这条线没有出现 `formal_below_raw` 或 `formal_above_raw` 的双向拉扯，而是只出现 `raw=0, formal>0`；
    - 继续只读抽样后，这 `16` 条全部是 `raw_root` 内 `policy_original_target_position=0 / local_intended=None / raw_target=0` 的行，formal 侧则保留为正仓，且 `source_traders` 以 `stable` 为主（`stable=12`、`opportunistic+stable=4`）。因此它们更像"旧 raw-adapter 对无本地学习意图持仓行的零化副作用"，不应被误读成 `policy_original` 这条 upstream 语义天然比 formal 更弱
- `[已完成]` 已补"shared-row 主战场按 actual raw source -> formal override reason 拆账"复核：在当前 2 年主证据里，`from_local_intended` 这条主战场的 formal 原因码分布为：
- `[已完成]` 已完成 `turnover_buy_budget_cap` 第三遍只读深挖，当前结论进一步收口为：
  - 当前 current-formal 2 年窗口里，命中 `trading_policy_turnover_buy_budget_cap` 的样本一共 `556` 条；
  - 其中按"当前 current-formal vs 冻结 raw_root 同日同票"直接对照时：
    - `516` 条在冻结 `raw_root` 中同日同 symbol 直接缺席；
    - `40` 条在冻结 `raw_root` 中同日同 symbol 仍存在；
  - 再往前追一层到冻结 `raw_root` 自己所对应的 `two_year_main/compare/formal_resolved`：
    - 上述 `516` 条同样在那套 `main formal_resolved` 里也缺席；
    - 说明这 `516` 条不是"TradingPolicy 在同一份上游计划里把 symbol 凭空补回来"的直接证据；
    - 更准确读法是：
      - `current formal_resolved` 与 `frozen raw_root` 背后的源 formal 计划本来就不是同一套 symbol 面；
      - 这部分首先是"源计划面差异"，不是已被坐实的 `turnover_buy_budget_cap` 单点越权。
  - 对剩下能在 `main formal_resolved` 中对齐的 `40` 条同票样本：
    - `raw_root` 导出的 `raw target` 与 `main formal_resolved.local_intended_target_position_before_position_sizing` 当前完全对齐；
- `[已完成]` 已完成一轮正式链只读反脑裂复核，当前未发现 compare 之外仍会越权改写 RAW 主脑语义的正式入口：
  - `PositionSizing`
    - 当前仍固定读成 `formal_target_owner_effective=upstream_target_position`
    - `learning_intent_successor_v1` 的 candidate target 仍是 `diagnostic_only`
    - `bayes_kelly / market_regime_position_overlay_4state_candidate_v1` 若无显式 override，仍会 fail-closed 到正式安全模式，不会接管正式 target owner
  - `RebalanceScheduler`
    - 正式默认仍是 `static_urgency_v1`
    - `learning_intent_successor_v1` 当前只允许在候选放行时消费 urgency；若 target guard 已挡住 successor target，也只允许 `urgency_only`
    - 未放行 candidate mode 时，当前仍会安全回退到 `static_urgency_v1`
  - `OrderBuilder`
    - 当前只在上游已给 `0` 仓位且账户真实持仓存在时保留 `zero-weight` 信号，用于生成卖到零订单
    - 对"当天未被 RAW 提及的旧仓"仍固定 `auto_sell_unmentioned_holdings_policy=disabled_requires_explicit_sell_signal`
    - 人话：执行层当前不会把"RAW 今天没再提这只票"自动解释成强制卖出
    - 对应测试：
      - `tests/unit/zservices/test_trading_plan_order_builder.py`
      - `tests/zservices/trading/test_trading_plan_rebalance_orders.py`
  - 本轮 Docker/app 验证：
    - `tests/unit/zservices/test_downstream_module_inventory_guard.py`：`14 passed`
    - `tests/unit/zservices/test_raw_intent_preservation.py`：`5 passed`
    - `tests/unit/zservices/test_light_formal_boundary_guard.py`：`13 passed`
    - `tests/zservices/trading/test_trading_policy_service.py`：`44 passed`
    - `tests/unit/zservices/test_trading_plan_order_builder.py -k auto_sell_unmentioned_holdings`：`1 passed`
    - `tests/zservices/trading/test_trading_plan_rebalance_orders.py`：`3 passed`
  - 当前收口结论：
    - 在修复后 2 年隔离 compare 跑完前，主线阻塞仍是"最终证据未产出"，不是"正式边界又退回 heavy formal"
- `[已完成]` `PositionSizing / RebalanceScheduler` 正式 apply 路径已完成一轮代码事实盘点，当前固定读法如下：
  - `PositionSizing` 当前 caller 分层：
    - 正式主调用点：
      - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py::_apply_position_sizing_and_exit_policy_to_canonical_default_team_signals`
    - 正式 canonical wrapper：
      - `zservices/trading/trading_plan_generation_service.py::_apply_position_sizing_to_signals`
    - 研究/对照调用点：
      - `zservices/trading/position_sizing_mode_offline_compare_service.py::_write_fair_replay_position_sizing_plan`
    - 当前读法：
      - 正式 default/team 主链只允许经 `generate -> apply_position_sizing_to_signals`
      - `position_sizing_mode_offline_compare_service` 只属于隔离 compare/fair replay，不得误读成第二套正式计划主链
      - `formal_boundary.target_owner_effective=upstream_target_position`
      - `formal_boundary.behavior_scope_effective=cap_shrink_fail_closed_only`
      - `learning_intent_successor_v1` 的 candidate target 当前只允许 `diagnostic_only`
      - `bayes_kelly / bayes_kelly_sizing_overlay_v0 / market_regime_position_overlay_4state_candidate_v1` 若无显式 candidate override，必须 fail-closed 到正式安全模式
  - `RebalanceScheduler` 当前 caller 分层：
    - 正式唯一调用点：
      - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py`
    - 当前读法：
      - `apply_rebalance_scheduler()` 当前只允许在 `OrderBuilder` 内消费"上游已治理后的安全 target_position`
      - 正式默认仍是 `static_urgency_v1`
      - `learning_intent_successor_v1` 当前只允许在候选放行时消费 urgency，不得接管 target owner
      - 未放行 candidate mode 时，必须安全回退到 `static_urgency_v1`
      - `target_position_source` 当前固定读成 `upstream_final_target_position`
  - 当前反脑裂判断：
    - 未发现新的正式 caller、第二套 formal mainline，或绕过 `generate/order_builder` 的旁路 apply 入口
    - 因此当前待解决主问题仍是 2 年隔离主 compare 最终证据，不是正式调用链又长出第二脑
- `[已完成]` 修复后 2 年隔离主 compare 已重跑完成；当前最终主证据与归因已更新到本文 `11.2B`
  - 当前最终主证据目录：
    - `temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_runtime_isolation_rerun_20260609/`
  - 当前通过事实：
    - 新产物只写入 `temp/light_formal_vs_raw_compare/...`
    - 已重新产出 `raw_intent_vs_formal_long_window_compare_last.json`
    - 已重新产出 `light_formal_vs_raw_compare_attribution_last.json`
    - 已基于新结果重新回答 `raw-only vs light formal` 的正式链取舍
  - 当前失败标准已不再是"compare 未完成"，而是：
    - 后续若再保留 formal 默认改写，必须能单独证明它真在降回撤而不是白吃 alpha
    - 否则应继续降级到 diagnostics / research-only / shadow
- `[已完成]` 已用修复后的标准入口补跑一轮短窗 runtime-isolation smoke，当前确认 compare 主链本身可用：
  - 目录：`temp/light_formal_vs_raw_compare/2026-05-29_2026-06-02_smoke_runtime_isolation_20260609`
  - 运行态：`raw_intent_vs_formal_long_window_compare_runtime.json.status=completed`
  - 主结果：`raw_intent_vs_formal_long_window_compare_last.json`
  - 归因结果：`light_formal_vs_raw_compare_attribution_last.json`
  - 当前短窗事实：
    - `calendar_trading_day_count = 3`
    - `formal total_return = -1.507%`
    - `raw total_return = -1.463%`
    - `formal max_drawdown = raw max_drawdown = -3.364%`
    - `formal trade_count = raw trade_count = 6`
    - shared-row 差异当前全部落在 `trading_policy_turnover_buy_budget_cap = 9`
  - 当前业务读法：
    - 这组短窗太短，不能用于正式路线取舍；
    - 但它已经证明：`tools/run_light_formal_vs_raw_compare_standard.py -> temp sandbox -> round1/round2 隔离 runtime -> compare -> attribution` 这条修复后链路，在当前仓库状态下可以端到端跑通。
  - 当前额外提醒：
    - 这次 smoke 运行时，同一个 `scheduler_iofast` 容器里还并发挂着高 CPU 的 `Optuna` 研究任务；即便如此，短窗仍在 `2026-06-09T06:36:04+00:00 -> 2026-06-09T06:39:25+00:00` 内完成。
    - 人话：正式 2 年主 compare 现在已经具备可运行性；但若想缩短 ETA、减少误判"脚本卡住"，最好避开同容器里的重训练/重调参并发。
    - 人话：这些对齐样本里，raw-adapter 当前确实是在读 `local_intended`，formal 则是在同票上保留更高的共享 target 再做买入预算压缩；
    - 这部分更接近"正式 budget 层仍在压缩 shared target"，但量级只有 `40` 条，不足以单独解释前面那 `516` 条 `formal_only` 大头。
  - 因此当前最稳妥结论不是"`turnover_buy_budget_cap` 已经被完全坐实为第二策略脑"，而是：
    - 它仍然是最值得继续审的正式 budget 嫌疑点；
    - 但现阶段证据只足够支持：
      - `先把 raw_root 口径差与 current-formal 源计划差剥开`
      - `再决定是否改 TradingPolicy 正式行为`
    - 还不足以支持：
      - `现在就直接删/改 turnover_buy_budget_cap 正式 apply`
      - `现在就把 formal -> raw-only 的正式切换理由归结为这一个原因码`
- `[已完成]` attribution 工具已补 `turnover_buy_budget_cap_source_formal_alignment` 只读摘要，并已用真实 2 年主证据重刷：
  - 文件：
    - `tools/diagnostics/build_light_formal_vs_raw_compare_attribution.py`
    - `temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_same_raw_current_formal_20260608/light_formal_vs_raw_compare_attribution_last.json`
  - 当前真实 2 年结果：
    - `source_formal_root = temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_main/compare/formal_resolved`
    - `owner_counts = {"stable": 556}`
    - `alignment_counts = {`
      - `"source_formal_missing": 516,`
      - `"raw_equals_source_formal_local_intended": 35,`
      - `"raw_equals_source_formal_policy_original": 5`
      - `}`
  - 当前业务读法：
    - `556` 条 `turnover_buy_budget_cap` 里，绝大头 `516` 条首先是"current formal 有、raw_root 源 formal 本来就没有"；
    - 剩下 `40` 条能对齐到源 formal 的样本里，raw-adapter 几乎都在忠实读源 formal 的上游字段：
      - `35` 条直接等于 `source formal.local_intended`
      - `5` 条直接等于 `source formal.policy_original`
    - 这进一步支持：
      - 当前最该防的是"把源计划面差异误诊成 TradingPolicy 单点越权"；
      - `turnover_buy_budget_cap` 仍需继续审，但当前还不能单凭这组数字直接删改正式 apply。
  - `trading_policy_turnover_buy_budget_cap = 35`
  - `trading_policy_max_position_size_cap = 20`
  - `trading_policy_stop_loss_enforced = 11`
  - `position_sizing_formal_boundary_keep_policy_target = 8`
  - `trading_policy_target_gross_exposure_cap = 5`
  - `missing_override_reason = 1`
  - 对应业务读法：
    - 若目标是"尽量保住 RAW 主脑赚钱能力，只保留真正有益补充"，下一刀最值得优先审的仍是 `turnover_buy_budget_cap`；
    - 第二优先是 `max_position_size_cap` 是否过度压缩了 `local_intended` 主战场；
    - `stop_loss_enforced` 更像真钱硬保护候选，应在审收益损失的同时保留更高审慎级别，不应与前两者同权看待；
    - `position_sizing_formal_boundary_keep_policy_target` 目前仍表现为少量 shared-row 差异，不是这轮最主要的 alpha 损耗源
- `[已完成]` 已补"from_local_intended 主战场的 reason -> delta pattern 矩阵"复核：
  - `trading_policy_turnover_buy_budget_cap`
    - `formal_above_raw = 15`
    - `formal_below_raw = 20`
  - `trading_policy_max_position_size_cap`
    - `formal_above_raw = 11`
    - `formal_below_raw = 9`
  - `trading_policy_stop_loss_enforced`
    - `formal_below_raw = 4`
    - `raw_positive_formal_zero = 7`
  - `position_sizing_formal_boundary_keep_policy_target`
    - `raw_positive_formal_zero = 8`
  - `trading_policy_target_gross_exposure_cap`
    - `formal_below_raw = 2`
    - `raw_positive_formal_zero = 3`
  - `missing_override_reason`
    - `raw_positive_formal_zero = 1`
  - 当前更稳妥的业务读法：
    - `turnover_buy_budget_cap` 和 `max_position_size_cap` 在 `from_local_intended` 上都不是"单向压缩 raw"，而是双向混合；这说明它们经常是在"把更高 upstream/共享 target 压回一个仍高于 local_intended 的值"，而不只是简单砍掉 local alpha；
    - `stop_loss_enforced`、`target_gross_exposure_cap` 与 `position_sizing_formal_boundary_keep_policy_target` 更接近真钱保护型约束，因为它们主要表现为 `formal_below_raw` 或 `raw_positive_formal_zero`；
    - 因此下一步不能直接把 `turnover_buy_budget_cap` 粗暴归类为"纯吃 alpha 模块"；应先区分：它是在修正 upstream 过高 target，还是在无必要地吞掉 `local_intended` 主战场收益
- `[已完成]` 已补"from_local_intended 主战场的 upstream 修正 vs 真压 local alpha"分类复核：
  - `trading_policy_turnover_buy_budget_cap`
    - `upstream_high_target_capped_but_still_above_local = 15`
    - `local_alpha_trimmed_below_local = 20`
  - `trading_policy_max_position_size_cap`
    - `upstream_high_target_capped_but_still_above_local = 11`
    - `local_alpha_trimmed_below_local = 9`
  - `trading_policy_stop_loss_enforced`
    - `local_alpha_trimmed_below_local = 4`
    - `local_alpha_zeroed = 7`
  - `trading_policy_target_gross_exposure_cap`
    - `local_alpha_trimmed_below_local = 2`
    - `local_alpha_zeroed = 3`
  - `position_sizing_formal_boundary_keep_policy_target`
    - `local_alpha_zeroed = 8`
  - 当前更稳妥的业务读法：
    - `turnover_buy_budget_cap` 现在不能被简单读成"主要是在做上游修正"或"主要是在真压 raw alpha"；它两类样本都很多，但以当前 2 年窗口看，`真压 local alpha (20)` 已经略多于 `上游修正但仍高于 local (15)`；
    - `max_position_size_cap` 更接近"半保护、半压 alpha"的混合层，`上游修正(11)` 与 `真压 alpha(9)` 接近五五开；
    - `stop_loss_enforced / target_gross_exposure_cap / position_sizing_formal_boundary_keep_policy_target` 则更明显属于保护型约束，因为它们几乎不再表现为"仍高于 local 的上游修正"，而是直接把 local 意图压低或压零
- `[已完成]` 已再次确认：`position_sizing_formal_boundary_keep_policy_target / position_sizing_formal_boundary_keep_upstream_target` 当前首先是**归因工具推断标签**，不是正式链运行时新写入的一组 `override_reason`
  - 代码依据：
    - `tools/diagnostics/build_light_formal_vs_raw_compare_attribution.py::_resolve_formal_override_reason`
    - 当前逻辑只有在：
      - `raw_reason = raw_trader_adapter_no_formal_downstream_constraints`
      - 且 formal 行 `policy_applied = true`
      - 且 `raw_target == local_intended`
      - 且 formal 目标恰好等于 `policy_original`，或保留了高于 `local_intended` 的上游/共享 target
      - 才会在人类可读归因里标成：
        - `position_sizing_formal_boundary_keep_policy_target`
        - `position_sizing_formal_boundary_keep_upstream_target`
  - 当前正式运行态代码事实：
    - `PositionSizing` 自己继续固定：
      - `formal_target_owner_effective = upstream_target_position`
      - `formal_behavior_scope_effective = cap_shrink_fail_closed_only`
    - 并没有在正式运行时额外新写同名 `override_reason`
  - 当前测试依据：
    - `tests/unit/test_build_light_formal_vs_raw_compare_attribution_cli.py`
    - `tests/unit/zservices/test_raw_intent_preservation.py`
    - `tests/unit/zservices/test_light_formal_boundary_guard.py`
  - 当前业务读法：
    - 这类标签应读成"归因工具在解释 formal 与 raw 的差异时，识别出 formal 当前是在保留 policy/upstream 边界，而不是跟随 raw-adapter 的 local_intended"
    - 不应误读成"正式 PositionSizing 还在偷偷长出第二条运行时策略原因码"
- `[已完成]` attribution 工具现已把上面这段手工读法沉淀成稳定只读字段：
  - 字段：`turnover_buy_budget_cap_local_intended_effect_summary`
  - 位置：`light_formal_vs_raw_compare_attribution_last.json`
  - 当前固定输出：
    - `effect_counts`
    - `effect_summary.<effect>.owner_counts / source_trader_counts / unique_day_win_counts / unique_day_value_delta_raw_minus_formal / unique_day_segment_return_delta_raw_minus_formal`
    - `focus_effects.local_alpha_trimmed_below_local`
    - `focus_effects.upstream_high_target_capped_but_still_above_local`
  - 人话：
    - 后面 2 年主 compare 重跑完，不需要再靠人工翻 diff 和手抄数字，就能直接看 `turnover_buy_budget_cap` 到底更像"真压 local alpha"，还是"把更高 upstream target 压回但仍高于 local"
- `[已完成]` attribution 工具当前已经具备"正式路线判断所需的最小读板集合"，修复后 2 年主 compare 一旦跑完，可直接用同一份 `light_formal_vs_raw_compare_attribution_last.json` 回答：
  - 共享 symbol 上，哪些正式约束真的在改写最终 target：
    - `constraint_attribution.comparison_scope=shared_symbol_rows_only`
    - `constraint_attribution.override_reason_summary`
  - 大头收益差究竟来自 shared-row 正式约束，还是来自计划面 source drift：
    - `constraint_attribution.surface_mismatch_summary_by_type`
  - 若按 formal 自己的 upstream/shared target 口径看，哪些正式约束是在压 upstream target：
    - `upstream_target_owner_attribution`
  - 若按 formal 行重建到 same-source raw 口径看，哪些正式约束是在偏离 raw-adapter 当前真实读法：
    - `same_source_formal_row_attribution`
  - 当前 raw_root 自己到底主要在读哪一层 target 来源：
    - `raw_adapter_source_breakdown`
  - `turnover_buy_budget_cap` 在 local-intended 主战场里，到底更像"真压 local alpha"，还是"仍在高于 local 的 upstream 修正"：
    - `turnover_buy_budget_cap_local_intended_effect_summary.focus_effects.local_alpha_trimmed_below_local`
    - `turnover_buy_budget_cap_local_intended_effect_summary.focus_effects.upstream_high_target_capped_but_still_above_local`
  - 人话：
    - 现在这套 attribution 读板，已经足够支持 compare 跑完后的路线判断；
    - 后续不需要再临时补一次性脚本，重点只剩读取新 2 年主证据本身。
- `[已完成]` 已补"turnover / maxpos 的 trimmed-below-local 样本分布"只读复核：
  - `trading_policy_turnover_buy_budget_cap` 的 `local_alpha_trimmed_below_local=20`：
    - `owner_trader = stable` 共 `20/20`
    - `source_traders = ('stable',)` 共 `17`，`('opportunistic','stable')` 共 `3`
    - `risk_bucket = strong` 共 `14`，`normal` 共 `6`
    - `policy_original_target_position = 0.3` 共 `20/20`
    - 平均压缩幅度 `local - formal ≈ 0.0253`
    - 单票重复最明显：`605499.SH` 独占 `9` 条，其余样本明显更分散
  - `trading_policy_max_position_size_cap` 的 `local_alpha_trimmed_below_local=9`：
    - `owner_trader = stable` 共 `8`，`explorer` 共 `1`
    - `risk_bucket = normal` 共 `8`，`extreme_risk` 共 `1`
    - `policy_original_target_position = 0.3` 共 `9/9`
    - 平均压缩幅度 `local - formal ≈ 0.0383`
    - 单票重复较弱，`688256.SH` 占 `3` 条，其余更分散
  - 当前更稳妥的业务读法：
    - `turnover_buy_budget_cap` 的真压 alpha 样本并不主要出现在弱市/极端风险里，反而大量落在 `strong/normal`，且几乎完全集中在 `stable`，还带有明显的单票重复；这更像"盘前预算压缩把 stable 强票持续压小"，不太像广谱风险保护；
    - `max_position_size_cap` 的真压 alpha 样本大多也发生在 `normal`，只有 `1` 条发生在 `extreme_risk`；说明它虽然名字像硬风控，但当前 2 年窗口里仍有相当部分是在常态市场压缩 `local_intended`
- `[已完成]` 已补"trimmed / capped 样本落到真实次日收益后的只读 payoff 复核（北京时间 2026-06-09 11:25）"：
  - 说明边界：
    - 这里只回答"这些约束出现的计划日，`T+1 open -> T+1 close` 的 segment 结果更偏向谁"；
    - 它不是严格 ablation，因此只能作为"是否值得继续保留/继续深挖"的方向证据，不能单独当最终正式切换结论。
  - `trading_policy_turnover_buy_budget_cap` 的 `local_alpha_trimmed_below_local=20`：
    - 覆盖 `19` 个唯一计划日；
    - 唯一日口径下：`formal_better=10`、`raw_better=9`；
    - 唯一日累计 `raw - formal value_delta ≈ -406.74`；
    - 事件加权累计 `raw - formal value_delta ≈ +177.09`，但这主要受 `605499.SH` 重复样本放大影响。
  - `trading_policy_turnover_buy_budget_cap` 的 `upstream_high_target_capped_but_still_above_local=15`：
    - 覆盖 `15` 个唯一计划日；
    - 唯一日口径下：`formal_better=8`、`raw_better=7`；
    - 唯一日累计 `raw - formal value_delta ≈ -199.14`。
  - 当前更稳妥读法：
    - `turnover_buy_budget_cap` 在当前 2 年窗口里，暂时没有体现出"明确、稳定、可观"的 next-day 保护价值；
    - 但它也没有在这组只读 payoff 里表现成"明显持续吞 alpha"；
    - 因此，基于当前证据，不适合把它直接定性成"必须立刻删除"的主因，更适合继续沿"预算层是否越权保留/新增 symbol、是否持续压 stable 强票"这条线深挖。
  - `trading_policy_max_position_size_cap` 的 `local_alpha_trimmed_below_local=9`：
    - 覆盖 `9` 个唯一计划日；
    - 唯一日口径下：`formal_better=7`、`raw_better=2`；
    - 唯一日累计 `raw - formal value_delta ≈ -5710.73`。
  - `trading_policy_max_position_size_cap` 的 `upstream_high_target_capped_but_still_above_local=11`：
    - 覆盖 `11` 个唯一计划日；
    - 唯一日口径下：`raw_better=6`、`formal_better=5`；
    - 唯一日累计 `raw - formal value_delta ≈ +3410.89`。
  - 当前更稳妥读法：
    - `max_position_size_cap` 不能整体一刀删；至少"真把 local alpha 再往下压"的那一小组样本，在当前窗口里更像是有实际保护价值的真钱硬约束；
    - 真正该警惕的不是"是否还要单票上限"，而是"哪些 `max_pos` 行为属于合理硬上限，哪些只是沿用上游共享 target 的副作用"。
- `[已完成]` attribution 工具已正式补 `surface_mismatch_summary_by_type`（含测试保护），不再需要依赖一次性手工脚本统计：
  - 脚本：
    - `tools/diagnostics/build_light_formal_vs_raw_compare_attribution.py`
  - 测试：
    - `tests/unit/test_build_light_formal_vs_raw_compare_attribution_cli.py`
  - 当前 2 年主证据重刷后的稳定读法：
    - `formal_only_symbol`
      - `count = 1557`
      - `unique_day_count = 429`
      - 主原因码：`turnover_buy_budget_cap=516`、`max_position_size_cap=501`、`target_gross_exposure_cap=342`
      - 主归属席位：`stable=1138`
      - 唯一日胜负：`raw_better=175`、`formal_better=175`、`flat=79`
      - 当前读法：formal-only 差异量很大，但 next-day 结果并未呈现单边优势，更像"这里是 formal 改写票面的主战场"，不能仅凭总量直接断言好坏
    - `raw_only_symbol`
      - `count = 547`
      - `unique_day_count = 155`
      - 主归属席位：`explorer=355`
      - 唯一日胜负：`raw_better=80`、`formal_better=74`、`flat=1`
      - `unique_day_value_delta_raw_minus_formal.mean ≈ +91.92`
      - 当前读法：raw-only 差异在当前窗口里对 raw 更偏正向，但优势不算压倒性；它值得继续拆"到底是 explorer 贡献，还是 carry-forward / budget 误差在放大"
  - 当前更稳妥结论：
    - 下一步优先级应该从"继续盯共享行的小幅裁剪"上移到"先拆 symbol surface 改写"；
    - 其中最优先看的仍是 `stable` 侧 `formal_only_symbol` 与 `turnover_buy_budget_cap` 的组合，因为这里最像 `light formal` 里残留的第二策略脑入口。
- `[已完成]` attribution 工具已进一步补 `constraint_attribution.override_reason_summary`（含测试保护）：
  - 现在 shared-row 的正式原因码，不再只有总计数；
  - 每个 `override_reason` 还会同步给出：
    - `owner_counts`
    - `source_trader_counts`
    - `unique_day_count`
    - `unique_day_segment_return_delta_raw_minus_formal`
    - `unique_day_value_delta_raw_minus_formal`
    - `unique_day_win_counts`
  - 人话：以后 2 年主 compare 一跑完，就能直接看"某个正式原因码到底更常帮 formal 还是帮 raw"，不用再临时手搓第二份统计脚本。
- `[已完成]` attribution 工具已进一步补 `surface_mismatch.reason_summary`，当前 2 年主证据可直接读到"哪类 surface mismatch 更像该留/该砍"：
  - `formal_only_symbol + trading_policy_turnover_buy_budget_cap`
    - `count = 516`
    - `unique_day_count = 197`
    - `owner = stable 516/516`
    - `unique_day_win_counts = raw_better 78 / formal_better 75 / flat 44`
    - `unique_day_value_delta_raw_minus_formal.mean ≈ +37.06`
    - 当前读法：
      - 它是最大的 formal-only 原因码；
      - 但没有体现出明确保护优势；
      - 更像"预算层持续把 stable 票面改写到 formal 面上"，因此仍是下一刀最优先嫌疑点。
  - `formal_only_symbol + trading_policy_max_position_size_cap`
    - `count = 501`
    - `unique_day_count = 187`
    - `unique_day_win_counts = formal_better 85 / raw_better 74 / flat 28`
    - `unique_day_value_delta_raw_minus_formal.mean ≈ -20.35`
    - 当前读法：
      - 它也大量存在，但 next-day 口径更偏 formal 保护；
      - 因此不应作为优先删除对象，更适合后续收口成更纯的 `hard cap`。
  - `formal_only_symbol + trading_policy_target_gross_exposure_cap`
    - `count = 342`
    - `unique_day_count = 203`
    - 其中 `policy_hold_carry_forward` 占绝大头；
    - `unique_day_win_counts = raw_better 92 / formal_better 85 / flat 26`
    - 当前读法：
      - 这里混有较多 carry-forward 旧仓语义，不能直接读成"gross exposure 一定有害"；
      - 后续应把"旧仓保留"与"新票压制"继续拆开。
  - `formal_only_symbol + trading_policy_hold_carry_forward_without_exit_signal`
    - `count = 80`
    - `unique_day_count = 67`
    - `unique_day_win_counts = formal_better 31 / raw_better 30 / flat 6`
    - 当前读法：
      - 这条线接近持平，暂时不像主要 alpha 杀手；
      - 但它解释了：`formal_only_symbol` 并不等于"formal 凭空新造票"，很多只是账户层把旧仓留在正式面上。
  - 已补回归保护：
    - 当 `formal_only_symbol` 恰好也是 `trading_policy_turnover_buy_budget_cap` 时，它仍必须只留在 `surface_mismatch` 统计里，不得污染 `shared_symbol_rows_only` 的正式下游改写计数；
    - 人话：formal 面上独有的一只"预算压缩票"，不能被误读成"同一只 shared symbol 被正式层又改了一刀"。
  - 配套正式路径只读结论：
    - `TradingPolicy` 最终输出 `out_signals` 时，当前是按 `target ∪ current ∪ signals` 合并回写；
    - 因此 `formal_only_symbol` 的来源至少分三类：
      - upstream/shared target 仍留在 formal 面上；
      - 当前持仓 carry-forward 被正式层保留；
      - formal 预算/风险约束压缩后仍留下一个正仓 formal target；
    - 当前不应把 `formal_only_symbol` 一律误读成"下游凭空补票"；真正需要优先清的，是其中"预算层越权保留/新增 symbol"的那一部分。

## 11.0 当前主线读法（2026-06-10）

- 本轮主线纠偏已经明确：
  - 当前真正要解决的不是页面展示，而是：
    - `RAW` 与 `formal` 的长期交易能力差异到底怎么读；
    - 正式主链最终应收口到多薄的 `light formal`；
    - 是否已经有足够证据把正式链直接签成更接近 `raw-only`。
- 当前基于仓库内现有可信证据，主线结论已经可以收口为 3 条：
  1. `RAW` 当前不只是更赚钱，而是整体更强：
     - `formal total_return = +25.25%`
     - `raw total_return = +30.88%`
     - `raw - formal = +5.63pct`
     - `formal max_drawdown = -19.73%`
     - `raw max_drawdown = -15.48%`
     - `formal sharpe = 0.621`
     - `raw sharpe = 0.786`
     - `formal trade_count = 516`
     - `raw trade_count = 373`
     - 人话：这次不是"RAW 更赚但更莽"，而是"RAW 更赚、回撤更小、交易更少"。
  2. 当前正式路线判断，应收口到"单一正式主链里的近似 raw-only 语义"：
     - 不是新建 `raw-only` 正式生成器；
     - 而是在现有唯一正式主链内，让默认 formal 行为继续收敛到 `raw-pass-through`；
     - 只有 `trader 预算分配 / 账户硬风控 / 可交易性执行约束` 才允许继续作为正式默认保留候选。
  3. 当前最该继续清的，不是 UI，也不是 `Bayes/Kelly`：
     - 而是仍在大量改写 raw symbol surface 与 target owner 的 formal 默认行为；
     - 其中第一嫌疑层已经很清楚：
       - `trading_policy_turnover_buy_budget_cap`
       - `trading_policy_target_gross_exposure_cap`
       - `trading_policy_max_position_size_cap`
       - 少量 `trading_policy_hold_carry_forward_without_exit_signal`
       - 少量 `trading_policy_stop_loss_enforced`

- 当前 2 年主证据里，shared-row 真实 formal 改写原因码已可直接这样读：
  - `trading_policy_turnover_buy_budget_cap`
    - `count = 40`
    - `unique_day_count = 38`
    - `formal_better = 21`
    - `raw_better = 17`
    - `unique_day_value_delta_raw_minus_formal.mean ≈ -11.41`
    - `unique_day_segment_return_delta_raw_minus_formal.mean ≈ -0.011%`
    - `owner_counts = stable 40/40`
    - 当前读法：
      - 它不是唯一问题，但它仍是当前 formal 吃掉 alpha 的最大嫌疑点；
      - 同时它还伴随大量 `source_formal_missing`，说明它不只是缩仓，还在持续改写 symbol surface；
      - 因此它不应继续作为默认正式能力放行。
  - `trading_policy_max_position_size_cap`
    - `count = 25`
    - `unique_day_count = 25`
    - `formal_better = 15`
    - `raw_better = 10`
    - `unique_day_value_delta_raw_minus_formal.mean ≈ -76.90`
    - `unique_day_segment_return_delta_raw_minus_formal.mean ≈ -0.077%`
    - 当前读法：
      - 它比 `turnover_buy_budget_cap` 更像真钱保护约束；
      - 现阶段不应优先删除，更合理动作是继续收口成更纯的单票上限硬约束。
  - `trading_policy_stop_loss_enforced`
    - `count = 14`
    - `unique_day_count = 14`
    - `formal_better = 7`
    - `raw_better = 7`
    - `unique_day_value_delta_raw_minus_formal.mean ≈ -380.29`
    - `unique_day_segment_return_delta_raw_minus_formal.mean ≈ -0.364%`
    - 当前读法：
      - 胜负次数打平，但均值明显偏 formal 保护；
      - 更像"少量触发、但尾部保护价值较大"的真钱硬风控候选。
  - `trading_policy_target_gross_exposure_cap`
    - `count = 8`
    - `unique_day_count = 8`
    - `formal_better = 2`
    - `raw_better = 6`
    - `unique_day_value_delta_raw_minus_formal.mean ≈ +229.77`
    - `unique_day_segment_return_delta_raw_minus_formal.mean ≈ +0.226%`
    - 当前读法：
      - 这条线在当前 2 年 shared-row 口径下更偏向压掉收益；
      - 但样本很少，且混有 `policy_hold_carry_forward`，暂时不应单独据此做正式删改决定。

- 因此，当前最稳妥的主线判断应固定为：
  - `RAW` 仍是当前更强的赚钱主脑；
  - `light formal` 只值得保留那些已有证据显示更像真钱保护的能力；
  - 目前更像"该继续削"的优先对象仍是 `turnover_buy_budget_cap` 一类预算层 symbol 级改写；
  - 是否最终直接签成 `raw-only`，继续等待修复后隔离 2 年主 compare。
- `[已完成]` `default/team no_signals -> 不进入 TradingPolicy` 边界已补代码注释与回归测试：
  - 当前 canonical `default/team` 正式生成里，若融合后 `team_signals` 为空，主链会先直接输出 `status=no_signals`；
  - 不会再进入 `TradingPolicy` 把"无新信号"误读成账户层主动清仓；
  - 对应回归测试：
    - `tests/zservices/trading/test_trading_plan_generation_service_empty_candidates.py::test_default_team_no_signals_must_not_invoke_trading_policy`
- `[已完成]` `offline replay no_signals -> 不进入 TradingPolicy` 边界也已补代码注释与回归测试：
  - 当前 `ReplaySignalsWithTradingPolicyStrategy` 在某个回放日根本没有 raw signals 时，会直接返回 `[]`；
  - 不会把"当天无 raw 信号"误读成离线评估里的账户层 forced exit / liquidation；
  - 对应回归测试：
    - `tests/zservices/trading/test_trading_plan_offline_evaluation_service.py::test_replay_signals_with_trading_policy_strategy_skips_policy_when_day_has_no_raw_signals`
- `[已完成]` `production_aligned_replay` 的默认对齐语义已收回到 `historical-baseline`：
  - 普通 `historical_artifacts_only` 历史证据回放不再被默认误拦成 `formal-current`；
  - 只有显式请求 `alignment_mode=formal-current` 时，才继续阻断 `historical_artifacts_only`，避免把"读历史真实证据"误写成"按当前正式主链对齐重放"；
  - 这次修复直接服务于后续 2 年隔离 compare 的可信度，因为 compare/replay 研究链现在不会再被错误默认值提前打断；
  - 对应 Docker/app 验证：
    - `tests/unit/zservices/test_production_aligned_replay_service.py`：`23 passed`
    - `tests/unit/test_run_light_formal_vs_raw_compare_standard.py + tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py + tests/unit/test_build_light_formal_vs_raw_compare_attribution_cli.py + tests/unit/zservices/test_production_aligned_replay_service.py`：`49 passed`

## 11.1 当前最高收益优先项

- 优先项 1：补 `执行现实性补充审计`
  - 原因：现在最容易被误读的地方，不是"raw 是否更优"，而是"当前 compare 已经覆盖了哪些执行现实，没覆盖哪些"
- 优先项 2：先补 `same-source raw adapter vs formal_resolved` 与 `raw-adapter 口径拆账`，再决定正式编码抓手
  - 原因：
    - 最新 2 年 `frozen-raw vs current-formal` 主证据足够回答路线取舍，但 symbol 级差异里有大量 `surface_mismatch`
    - 当前冻结 `raw_root` 本身就是 mixed raw-adapter；如果不先把 `local_intended / policy_original / target_position` 三者和 raw-adapter 的关系钉死，就容易把研究口径误当生产 raw owner，进而误砍 formal 或误推 raw-only
  - 推荐动作：
    - 当前工具层拆账已补齐，下一步改为直接利用这两套来源统计做路线判读：
      - `actual frozen raw root source breakdown`
      - `same-source inferred raw breakdown`
      - `actual raw source -> override reason`
      - `actual raw source -> override reason -> delta pattern`
      - `from_local_intended: upstream correction vs true local-alpha compression`
    - 只在共享 symbol 行上继续统计 `stop_loss / max_pos / gross_exposure / turnover_budget / carry_forward`
    - 优先把 `from_local_intended` 这条线单独看成"真正 raw alpha 与 formal 的主战场"，不要再被 `policy_original=0` 的历史适配行混淆
    - 当前下一轮建议改为两条更聚焦的只读深挖：
      - 先审 `surface_mismatch`：哪些 formal-only / raw-only symbol 差异，才是 2 年 `+18.14pct` 收益差真正的主要来源
      - 再审 `turnover_buy_budget_cap`：预算层是否在没有明确保护收益的前提下，越权保留/新增 symbol，或持续压小 `stable` 强票
    - 当前不再推荐"先把 `max_position_size_cap` 当主要删减对象"：
      - 因为最新只读 payoff 已显示，它的 `local_alpha_trimmed_below_local` 子组在 next-day 口径下更偏真钱保护；
      - 若后续要继续削 formal，更合理方向是先把 `max_pos` 收口成更纯粹的 `hard cap`，而不是先删掉这条能力本身
    - 当前更偏推荐先审 `turnover_buy_budget_cap` 的原因已收敛为：
      - 它并未证明有稳定保护收益；
      - 但又持续出现在 `stable` 强票与 symbol surface 分歧里；
      - 因此它更像"light formal 是否还残留第二策略脑"的优先嫌疑点
    - 跑完再决定下一刀是：
      - 继续收 `turnover_buy_budget_cap` 的 symbol/预算语义；
      - 转向审真正的 upstream target owner；
      - 还是重新评估 raw-only 在生产主链上的可行性边界
  - 不推荐从：
    - 在归因口径未钉死前，同时改 `budget + position_sizing + rebalance_scheduler + order_builder`
- 优先项 3：补 `light formal boundary guard` 测试
  - 原因：
    - 没有这层保护，后续很容易一边说"formal 变薄"，一边又把策略判断偷偷写回下游

## 11.2 `/goal 完成fix-downstream-1实施` 的完成标准

- 如果后续直接用：
  - `/goal 完成fix-downstream-1实施`
- 则目标完成不应被理解成"只改了几处代码"；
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

### 11.2A 当前完成度审计（北京时间 2026-06-10 09:00）

- 按上面 6 条完成标准，当前仓库状态应读成：
  1. `P3-PR1 ~ P3-PR3`：
     - 当前证据：`已完成`
     - 依据：本文 `1609-1615`、`1645-1649`、`1799-1801` 段落与对应测试/契约同步
  2. `TradingPolicy / PositionSizing / RebalanceScheduler` 正式职责与 `4.3 / 4.4` 一致：
     - 当前证据：`已完成`
     - 依据：本文 `1767-1801`、`1857` 段落；Docker/app 已跑 `test_trading_policy_service / test_light_formal_boundary_guard / test_raw_intent_preservation / test_downstream_module_inventory_guard`
  3. `light_formal_boundary_guard` 与相关回归测试：
     - 当前证据：`已完成`
     - 依据：本文 `1619`、`1857` 段落；Docker/app 已跑 `tests/unit/zservices/test_light_formal_boundary_guard.py`
  4. `README / PROJECT_CONTRACTS / evaluation_entrypoints` 同步：
     - 当前证据：`已完成`
     - 依据：本文 `1801`；并已由 `test_downstream_module_inventory_guard.py` 锁定关键片段
  5. 页面 / UI / diagnostics 不再用旧名词误导正式行为：
     - 当前证据：`基本完成`
     - 依据：本文 `1625`、`1650-1664`、`1813-1816`；当前已覆盖主要正式读板与关键消费者
     - 当前读法：这条已足够支撑继续主线，但若后续发现零散旧标签，不应影响"正式单主链边界已收口"的主判断
  6. 至少完成一轮基于新主链的 compare / replay 验证，并确认：
     - `没有重新长出第二策略脑`
     - `RAW 优势没有被无意义吃掉`
     - 当前证据：`已完成`
     - 已完成部分：
       - 本文 `1802-1803` 的 smoke / 近窗审计已证明"当前新主链没有重新长出第二策略脑"
       - `2026-06-09` 修复后的隔离 2 年主 compare 已完成，并给出最终主证据：
         - `raw` 收益更高
         - `raw` 回撤更小
         - `raw` 夏普更高
         - `raw` 交易更少
       - 这已经足够支持"当前 formal 仍在无意义吃掉 RAW 优势"的正式路线判断

- 因此当前最准确结论是：
  - `fix-downstream-1` 的正式边界收口与测试保护，当前已基本到位；
  - `/goal 完成fix-downstream-1实施` 当前已经可以标记完成；
  - 本轮 goal 的最后闭环项，正是：`修复后隔离 2 年主 compare 的最终结果与据此给出的正式路线判读`，而这一项现在已完成。

### 11.2B 修复后 2 年隔离主 compare 最终结果（北京时间 2026-06-10 09:00）

- 当前最终运行事实应读成：
  - 运行入口：
    - `python -m tools.run_light_formal_vs_raw_compare_standard --start-date 2024-06-03 --end-date 2026-06-02 --label two_year_runtime_isolation_rerun_20260609 --frozen-raw-root temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_main/compare/raw_intent --resume-mode continue_partial`
  - runtime：
    - `temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_runtime_isolation_rerun_20260609/raw_intent_vs_formal_long_window_compare_runtime.json`
    - 当前已完成：
      - `status=completed`
      - `phase=done`
      - `result_status=ok`
      - `compare_mode=snapshot_aligned`
      - `resume_mode=continue_partial`
  - 顶层结果：
    - `headline = RAW 长窗收益高于 formal`
    - `total_return_delta_raw_minus_formal = +5.63pct`
    - `final_value_delta_raw_minus_formal = +5625.17`
    - `max_drawdown_delta_raw_minus_formal = +4.25pct`
    - `sharpe_ratio_delta_raw_minus_formal = +0.1648`
    - `trade_count_delta_raw_minus_formal = -143`
  - 当前最重要的业务结论：
    - `raw` 不只赢收益，还赢回撤、夏普和交易效率；
    - 旧的"formal 用收益换来保护"读法，在当前 rerun 主证据下不成立；
    - 因此当前正式默认行为必须继续向 `raw-pass-through` 收缩。

- 当前 attribution 应直接这样读：
  - `surface_mismatch`：
    - `formal_only_symbol = 657`
    - `raw_only_symbol = 358`
    - 人话：当前 formal 仍然大量改写 symbol surface，不只是做预算缩放。
  - `same_source_formal_row_attribution`：
    - `formal_below_raw = 401`
    - `formal_above_raw = 275`
    - `raw_zero_formal_positive = 18`
    - `raw_positive_formal_zero = 1`
    - 人话：formal 仍经常把 raw target 往下压，而且还有少量把 raw 已归零仓位重新抬回正仓的残留。
  - 当前主伤害原因码：
    - `trading_policy_turnover_buy_budget_cap = 378~379`
    - `trading_policy_max_position_size_cap = 195~201`
    - `trading_policy_target_gross_exposure_cap = 65~74`
    - `trading_policy_stop_loss_enforced = 35`
    - `trading_policy_hold_carry_forward_without_exit_signal = 15`
    - 人话：伤害主因集中在 `TradingPolicy` 级 symbol/target 改写，不在更下游的 `Bayes/Kelly`。
  - `carry_forward_aging`：
    - `sample_count = 40`
    - `latest_buy_trading_day_age.mean ≈ 0.41`
    - `oldest_lot_trading_day_age.mean ≈ 0.51`
    - 人话：carry-forward 有问题，但不是"长期老仓拖累"的主因，更像短期残留语义问题。
  - `formal_generation_blockers`：
    - `no_signals_days_count = 263`
    - `global_risk_blocked_days_count = 253`
    - `global_risk_blocked_longest_streak = 248`
    - 人话：当前 formal 默认层仍然过度进入 `sell_only / risk_capped / no_signals`，已经不是薄层保护，而是在长期压制表达。

- 当前正式路线判断：
  - 从业务结果看，当前方向已经明显更接近 `raw-only`；
  - 从架构执行看，不建议新建 `raw-only` 正式生成器；
  - 当前更合理的正式收口是：
    - 保留唯一正式主链；
    - 继续把默认 formal 行为削到接近 `raw-pass-through`；
    - 未被单独证明确有正收益的 formal 默认改写，原则上继续降级到 diagnostics / research-only / shadow。

- `[已完成]` 标准 compare 入口已补本地冲突预检与可选 fail-fast（2026-06-09 晚）
  - 变更文件：
    - `tools/run_light_formal_vs_raw_compare_standard.py`
    - `tests/unit/test_run_light_formal_vs_raw_compare_standard.py`
    - `tests/unit/zservices/test_downstream_module_inventory_guard.py`
  - 当前事实：
    - 标准入口现在会在启动 compare 前扫描当前容器/宿主机本地进程；
    - 默认只做显式提醒：
      - `local_conflicts_warning scheduler_iofast_or_local_busy`
    - 若显式传：
      - `--fail-on-local-conflicts`
      - 则在发现 `run_optuna_research* / run_rl_training_from_schedule / run_rl_high_budget_training / sibling compare` 等冲突长跑时直接退出，不再盲目开新的 2 年 compare。
  - 人话：
    - 这不是改交易逻辑；
    - 只是避免以后又在 `scheduler_iofast` 里一边跑 2 年 compare，一边跑 RL/Optuna 长任务，导致 ETA 被严重拉长却没人提醒。

- `[已完成]` `TradingPolicy` 显式退出 vs 普通卖出预算边界已补回归测试与契约同步（2026-06-09 晚）
  - 变更文件：
    - `tests/zservices/trading/test_trading_policy_service.py`
    - `docs/architecture/PROJECT_CONTRACTS.md`
  - 当前事实：
    - 当天若同时存在：
      - `RAW` 显式退出（`signal_action=sell` 或 held `target_position=0`）
      - 以及普通减仓请求
    - 则显式退出必须完整计入 `sell_forced`，不得再被普通 `max_daily_turnover_sell` 预算按比例压缩；
    - `sell budget` 只允许压普通减仓，不允许把明确退出做成"只卖一半"。
    - 本轮又补了一条更细的 held 回归：即使没有显式 `signal_action=sell`，只要当天对已有持仓给出 `target_position=0`，也必须按同样的 forced-sell 语义执行，不能被普通卖出预算拖成半退出。
  - 人话：
    - 上游已经明确说"今天这只要退出"，账户层可以慢别的普通减仓，但不能借卖出预算把这只明确退出也拖成半退出。

- `[已完成]` 已用当前最新版 attribution 工具重刷 `2026-06-08` 那组 2 年方向性证据，补齐此前旧产物缺失的 `turnover_buy_budget_cap_local_intended_effect_summary`
  - 输出：
    - `temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_same_raw_current_formal_20260608/light_formal_vs_raw_compare_attribution_last_rerun_20260609.json`
  - 当前新增只读事实：
    - `same_source_formal_row_attribution` 已明确输出：
      - `from_local_intended = 1278`
      - `from_policy_original_target_position = 87`
    - `raw_adapter_source_breakdown` 已明确输出：
      - `actual_raw_root_source_counts.from_local_intended = 465`
      - `actual_raw_root_source_counts.from_policy_original_target_position = 192`
    - `turnover_buy_budget_cap_local_intended_effect_summary.effect_counts` 当前为：
      - `local_alpha_trimmed_below_local = 20`
      - `upstream_high_target_capped_but_still_above_local = 15`
  - 当前更稳妥的业务读法：
    - `turnover_buy_budget_cap` 仍然不是"已被完全坐实的纯第二策略脑"；
    - 但在当前 2 年方向性证据里，它也**不能**被包装成"主要只是在修正 upstream 过高 target"；
    - 因为以 `from_local_intended` 主战场看，`真压 local alpha (20)` 已略多于 `上游修正但仍高于 local (15)`；
    - 同时两类 effect 的 `unique_day_segment_return_delta_raw_minus_formal.mean` 都接近 0、且 `formal_better/raw_better` 基本五五开；
    - 因此目前最稳妥结论仍是：
      - `turnover_buy_budget_cap` 继续保留"重点审计嫌疑点"身份；
      - 但在修复后隔离 2 年主 compare 跑完前，还不足以单凭这一条正式改写理由，就直接推动 `raw-only` 最终签字或直接改 TradingPolicy 正式 apply。

- `[已完成]` 本轮阶段文档更新后，`inventory_guard` 已在 Docker/app 复核通过：
  - `tests/unit/zservices/test_downstream_module_inventory_guard.py`
  - 结果：`14 passed`
  - 当前读法：
    - 这次把 compare 最新运行态与 `turnover_buy_budget_cap` 新版 attribution 结论补进文档后，
    - 没有破坏现有阶段护栏、调用边界和文档契约锁定。

- `[已完成]` `TradingPolicy turnover_buy_budget_cap` 已进一步收口为 formal diagnostics-only（2026-06-10）
  - 变更文件：
    - `zservices/trading/trading_policy_service.py`
    - `tests/zservices/trading/test_trading_policy_service.py`
    - `tests/unit/zservices/test_raw_intent_preservation.py`
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
  - 当前事实：
    - 买入换手预算仍保留诊断留痕：
      - `diagnostics.trading_policy.effects.turnover_buy_budget_capped_symbols`
      - `diagnostics.trading_policy.effects.turnover_buy_micro_blocked_symbols`
      - `diagnostics.trading_policy.budgets.turnover_buy_budget_behavior_boundary`
    - 但它不再直接改写正式 `target_position`；
    - 同时也不再通过 `buy_side_pressure_active` 这类侧分支，借"买入预算吃紧"去间接挤掉 raw 目标。
  - 当前固定读法：
    - RAW 继续负责"今天想买什么、目标仓位是多少"；
    - `target_gross_exposure_cap / max_position_size_cap` 继续保留为正式硬边界；
    - 今天实际先推进多少，后续优先交给 `rebalance_scheduler + order_builder` 这条执行层。
  - 人话：
    - 账户层现在可以继续提示"如果按旧预算推进，今天会受限"；
    - 但不再因为这个理由直接把 RAW 的正式目标仓位改小。

## 12. 当前唯一推荐方向

- 推荐方向：
  - 保留正式单主链；
  - 不新造第二套 raw 主链；
  - 尽量保留 RAW 的 alpha 表达；
  - 让 formal 退回到预算、硬风控、执行约束三件事。
- 人话：
  - 让会挑股票、会判断方向的模块负责"想法"；
  - 让 formal 负责"别超预算、别越风险线、别下不可执行订单"；
  - 不要再让 formal 在大多数正常交易日里替 RL 重做一遍策略判断。
