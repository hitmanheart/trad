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
  - 本文档上一版写过“最新 2 年可信证据支持 raw 长期优于 formal”；按当前仓库可复核产物，这个结论必须撤回。
  - 当前真正可确认的是：
    - `raw vs formal` 的 2 年 `snapshot_aligned` 研究链还没有形成可直接下业务结论的全覆盖证据；
    - `heavy formal` 职责仍然过厚，必须收窄成 `light formal`；
    - `Bayes/Kelly` 不是当前问题主因，它只是更下游的仓位缩放部件。
  - 这不等于“formal 全删”。
  - 当前更合理方向是：保留 `formal` 的预算、硬风控、执行约束；尽量把策略判断还给 `raw RL`。
- 当前最不该做的事：
  - 不要新造 `raw-only` 正式计划生成器；
  - 不要把 Team Gate / PositionSizing / RebalanceScheduler / OrderBuilder 一起推翻重写；
  - 不要因为 `Bayes/Kelly` 名字高级，就默认它一定带来更好回撤；
  - 不要继续让 heavy formal 兼任“第二个策略脑子”。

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
  - `A层：2 年 snapshot_aligned（当前主看板，但证据未补齐）`
    - 目录：`temp/raw_intent_vs_formal_long_window_compare_20240603_20260602_snapshot_aligned_01`
    - 已确认事实：
      - `round1/generated_plans` 有 `484` 个计划日；
      - `round1/paper_trading_last.json` 状态是 `partial_data`；
      - `round1` 实际评估窗口从 `2025-04-28` 才开始；
      - `round2/account_snapshot_history` 只有 `265` 份快照，范围 `2025-04-28 -> 2026-06-02`；
      - 顶层汇总文件 `raw_intent_vs_formal_long_window_compare_last.json` 没有落盘。
    - 按当前缓存块复算后的结果：
      - `segment_days_expected = 483`
      - `segment_days_evaluated = 169`
      - `plan_coverage_ratio = 0.3499`
      - `formal total_return = +64.03%`
      - `raw total_return = +51.21%`
      - `formal trade_count = 447`
      - `raw trade_count = 286`
    - 这组数字只能说明：
      - 当前 2 年 `snapshot_aligned` 研究链存在有效窗口被截断的问题；
      - 不能拿来宣称 `formal` 或 `raw` 谁在完整 2 年里更赚钱。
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
  - 还不能用仓库现状宣称“最新 2 年可信证据已经证明 raw 胜出”；
  - 但也不能再把 `single_seed` 老结果包装成正式主结论；
  - 现在最优先任务，是修复 `snapshot_aligned` 2 年链路的有效窗口截断。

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

- 当前已经确认的链路问题：
  - 计划生成不是主瓶颈：
    - `round1/generated_plans/72a6a9ab639e0cd4` 有完整 `484` 个计划日目录；
    - `round2/generated_plans/e6a36877100c9a77` 也有完整 `484` 个计划日目录。
  - 真正的断点在评估链：
    - `round1/paper_trading_last.json` 只把有效窗口认到 `2025-04-28 -> 2026-06-02`；
    - `build_isolated_account_snapshots_from_portfolio_history()` 只能基于这段 `portfolio_history` 生成 `265` 份 round2 快照；
    - `snapshot_aligned` compare 因为缺少 `2024-06-03 -> 2025-04-27` 的 round2 快照，被迫只在后半段做对比；
    - 最新目录甚至没有把顶层汇总 JSON 安全落盘。
- 业务解读：
  - 当前最急的问题还不是 `raw` 和 `formal` 谁赢；
  - 而是研究证据链自己还没完整覆盖 2 年窗口；
  - 在这个问题没修完前，任何“2 年已经证明谁更赚钱”的说法都不该继续保留。

### 2.4 当前能读的 blocker 画像

- 只能按已覆盖窗口读取的 blocker 摘要：
  - 覆盖窗口：`2025-04-28 -> 2026-06-02`
  - `trading_plan_status_counts`
    - `success = 241`
    - `no_signals = 24`
  - `permission_mode_counts`
    - `normal = 258`
    - `sell_only = 7`
  - `risk_hard_limits_status_counts`
    - `ok = 258`
    - `risk_capped = 7`
  - `top_constraint_reason_counts`
    - `no_owned_signals_today = 954`
    - `theme_crowding = 590`
    - `holdings_without_new_signal = 235`
    - `same_symbol_multi_seat_crowding = 177`
    - `shared_only_team_opportunity = 143`
    - `global_risk_blocked = 26`
    - `shared_symbol_crowding = 45`
    - `industry_crowding = 11`
- 正确读法：
  - 这些 blocker 统计只代表已覆盖的 `265` 个计划日；
  - 不能把它外推成完整 2 年全窗口结论；
  - 但已经足够说明：
    - 下游不只是做预算和执行；
    - 它仍在大量参与“哪些机会最终被采用”的策略性裁决。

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
- 结合当前不完整 2 年样本里的指标：
  - `formal trade_count = 447`
  - `raw trade_count = 286`
  - `formal avg_invested_ratio = 0.4243`
  - `raw avg_invested_ratio = 0.3906`
- 当前更稳妥的业务解释是：
  - `trade_count` 更高，不代表 formal 更敢承担风险；
  - 更可能代表 formal 在相近资金强度下做了更多卖出、减仓、拆单和再平衡。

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

## 4. 目标结构：light formal 只保留什么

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

### 4.2 不应继续由 heavy formal 主导的职责

- 不应继续由 heavy formal 主导：
  - 再造一个独立策略脑；
  - 用大面积账户级规则重写 raw 的买卖方向；
  - 在非极端风险日普遍压低 raw 的目标表达；
  - 在多个模块重复做“该不该持有/该不该买入”的二次裁决。

### 4.3 对现有模块的收口方向

- 保留并收窄：
  - `seat_state_snapshot / team_seat_budget / team_account_exposure`
  - `order_builder`
  - `rebalance_scheduler`
- 重点减重：
  - `trading_policy_service` 中超出资金预算、硬风控、执行纪律之外的策略性判断
- 降级为 `shadow / research-only / diagnostics-only` 候选：
  - 不能稳定证明增益的账户级额外策略判断
  - 只读诊断型市场建议
  - 长期未通过长窗验证的 apply 候选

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
- 已定位当前 2 年 `snapshot_aligned` 主链仍存在有效窗口截断
- 已确认当前最新目录缺少顶层 summary 落盘，不能直接当最终证据
- 已确认 `trade_count` 口径与“被压制但成交次数更多”并不矛盾
- 已确认当前主问题不是 Bayes/Kelly 本身，而是 heavy formal 职责过厚、策略性改写过多

### 6.2 仍待完成

- 修复 2 年 `snapshot_aligned` compare 证据链
  - 让 `round1 paper -> round2 snapshot -> compare` 真正覆盖完整窗口
  - 补回顶层 `raw_intent_vs_formal_long_window_compare_last.json`
- 多市场状态分层
  - 看 `strong / normal / short_risk / extreme_risk`
- 极端回撤期分层
  - 看哪些保护必须保留
- 按 trader 分层
  - 看哪些席位被压 alpha 最重，哪些席位最需要预算/执行护栏

### 6.3 当前允许下的业务判断

- 现在已经可以下的判断：
  - 当前正式链不该继续让 heavy formal 充当第二策略脑；
  - 下一步应做 `light formal`；
  - `Bayes/Kelly` 不应被误当成“解决 heavy formal 失效”的主药方。
- 现在还不能直接下的判断：
  - “最新 2 年完整证据已经证明 raw 一定比 formal 更赚钱”
  - “以后正式链完全只用 raw”
  - “formal 所有模块都应删除”
  - “所有市场状态下 raw 都比 formal 好”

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

## 8. 分阶段实施计划

### 8.1 P0 compare 口径修复

- 状态：`已完成`
- 已完成工作：
  - `snapshot_aligned` 成为主结论口径
  - 长窗分段 prepare 跑通
  - 修复长跑中隐性失败与静默截断问题
- 当前统一入口：
  - `tools/run_raw_intent_vs_formal_long_window_compare.py`

### 8.2 P1 2 年主证据完成

- 状态：`进行中，当前结论回退为待修复`
- 已完成工作：
  - 跑通 2 年 `snapshot_aligned` prepare / compare 主链
  - 定位有效窗口截断发生在 `round1 paper -> round2 snapshot` 之间
  - 定位当前最新目录缺失顶层 summary 文件
- 当前产出：
  - 已拿到“链路未补齐”的明确证据
  - 已确认旧版“2 年 full coverage + raw 胜出”写法需要撤回
- 仍待补充：
  - 修复 full-window 评估
  - 补齐正式 summary
  - 再做分状态 / 极端期 / trader 分层摘要

### 8.3 P2 light formal 设计收口

- 状态：`已完成设计，待编码`
- 目标：
  - 把 future-state 明确到可以开始编码的粒度
- 结论：
  - `light formal = trader预算分配 + 硬风控 + 执行约束`
  - `raw RL = 选股 + 方向 + 相对目标仓位 + 主退出/续航判断`

### 8.4 P3 正式主链减重迁移

- 状态：`待开始`
- 实施顺序建议：
  1. 先收口 `trading_policy_service` 的策略性改写边界
  2. 再收口 `position_sizing / execution` 里非必要的策略性改写
  3. 最后清理残留 diagnostics/apply 开关
- 每轮改动纪律：
  - 每轮只改一个行为抓手；
  - 每轮都要能回答“这次删掉的是哪一层二次策略判断”；
  - 每轮都要能回退到上一版正式口径。

### 8.5 P4 废弃代码 / 脚本清理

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
- `raw_intent_preservation_tests`
  - 保护点：
    - 非极端风险日，formal 不得无证据把 raw 大面积压成 `0`
    - 预算不足、风险阻断、执行不可行三类原因必须可区分
- `research_path_isolation_tests`
  - 保护点：
    - 长窗 compare 只写 sandbox
    - 不得误写正式 `runtime_data/accounting/`、`reports/trader_plans/`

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
- 长期未证明增益、且本质属于第二策略脑的 apply 行为：
  - 先降级成 `shadow / diagnostics`
  - 再评估是否物理删除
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
- `[已完成]` 定位当前 2 年 snapshot_aligned 证据链的有效窗口截断
- `[已完成]` 撤回旧版“2 年 full coverage + raw 胜出”的错误写法
- `[已完成]` 明确 `trade_count` 更高不代表 formal 更敢做交易
- `[已完成]` 明确 `Bayes/Kelly` 不是当前主问题核心
- `[已完成]` 明确下一步方向不是“删 formal”，而是“改成 light formal”
- `[待完成]` 修复 round1 paper 有效窗口只从 `2025-04-28` 开始的问题
- `[待完成]` 补齐 2 年 snapshot_aligned 顶层 summary 落盘
- `[待完成]` 输出多市场状态、极端回撤期、按 trader 分层结论
- `[待完成]` 输出现有 downstream 模块的保留/减重/降级清单
- `[待完成]` 设计并补齐 `light formal boundary guard` 测试
- `[待完成]` 依据分层证据决定哪些 `TradingPolicy` 行为降级为 shadow 或删除
- `[待完成]` 同步 README / PROJECT_CONTRACTS / evaluation entrypoints 的新口径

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
