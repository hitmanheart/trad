# 文件路径：docs/archive/fix-learn-1-archive.md
# 文件名：fix-learn-1-archive.md
# 文件职责：归档结构意图标签、后继路径统计与 learning intent 后续改进的只读研究设计，防止误接生产仓位主链。

# 结构意图研究链设计记录

## 结论小结（北京时间 2026-05-17 14:36）

- 本文档与当前代码/产物状态此前存在一处明显不匹配：旧口径仍把 `structure_pullback_quality / structure_distribution_risk_score` 主要写成 v9 research-only 候选和“LGBM 更深一层未完成”，但当前正式选股链已进入 `stock_selection_features_v11_1_energy_profile_trader_specific`。
- 当前真实状态：`runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json` 已作为 full-scope 结构分数来源；`runtime_data/stock_selection_by_trader.json` 当前 `feature_set_version=stock_selection_features_v11_1_energy_profile_trader_specific`，四个 trader 的特征留痕均包含 `structure_pullback_quality / structure_distribution_risk_score`。
- 结论修订：v9 当时“不适合全体共享正式采用”的结论仍成立，但它不是最终状态；后续 v10/v11/v11.1 已通过更合适的组合方式，把这两个结构字段晋级为当前正式 LGBM selector 的共享结构特征。
- 仍需保持边界：该晋级只授权 LGBM 选股特征，不授权 RL observation、订单、仓位、TradingPolicy 或 PositionSizing 直接读取整套结构研究产物。
- 当前不推荐继续扩写 `fix-learn-1` 的第一阶段方案，也不推荐把 TradingPolicy / RebalanceScheduler / RL 作为下一步主线；更推荐做 v11.1 上线后的只读赚钱闭环复核，例如正式 top20 与人工关注票差异、feature importance / trader 分层归因、近期窗口稳定性和后续真实表现跟踪。

## 结论小结（北京时间 2026-05-13 14:01）

- 当前生产仓位控制继续保持 `PositionSizing 30/20/15 + TradingPolicy 阶梯`。
- `learning_intent_successor_v1` 当前不是训练模型，而是确定性学习意图适配器；它适合做调仓节奏参考，不适合作为每日仓位主控。
- `Phase 1a` 离散标签验证已经完成最小闭环：它能拉开“正向标签 vs 风险标签”的收益差，但主标签覆盖率不足，不能继续作为主攻方向硬推。
- 修订后的主方向是“高置信离散标签基线 + 连续结构分数 + 后继路径统计”，第一阶段继续保持 research-only，只做只读统计，不改订单、不改仓位、不改 RL observation/reward/action/label。
- 目标改为验证：连续结构分数是否比纯离散标签更适合做共享数据服务，之后再决定是否增强 `style_fit`、LGBM、交易计划 diagnostics 或 RebalanceScheduler shadow。

## 一、当前调研摘要

检索关键词：

- `learning_intent_successor_v1`
- `stock_behavior`
- `style_fit shadow`
- `held_action_score`
- `future_return`
- `score_return_calibration`
- `market_regime_position_overlay_v1`
- `PositionSizing`
- `TradingPolicy`
- `technical_feature_snapshot`

关键命中：

- README 已确认 `PositionSizing` 当前正式默认是 `market_regime_position_overlay_v1`：用创业板指 `399006.SZ` 的 3/10/30/60 交易日收益决定单票上限 30% / 20% / 15%。
- README 已确认 `TradingPolicy` 负责现金比例、买入预算、总仓位上限、高仓位买入分数阶梯、止盈止损等账户级纪律。
- `learning_intent_successor_v1` 当前由确定性适配逻辑生成目标仓位、推进速度和动作意图，主要依赖 `effective_selection_score`、`confidence` 和 trader 风格缩放。
- 项目已有 `stock_behavior` 正式派生层，路径为 `trad_data/unified/derived/stock_behavior/daily/<YYYYMMDD>_stock_behavior.csv`，并有 `runtime_data/stock_behavior_last.json` latest 指针。
- 项目已有 `style_fit shadow` 监督式影子模型，用于判断候选是否贴合 4 个 trader 风格；正式读板已绑定到 supervised shadow。
- 项目已有 `held_action_score` 只读研究链，边界是不进入正式持仓裁决、订单或 RL label。
- LGBM 训练链已有 `future_return_diagnostics`，说明项目已有未来收益统计和标签评估基础。
- MarketEnv 五轴低置信，不得接入正式交易、RL、仓位或 Team Gate。

本次定位：

- 复用：`stock_behavior`、本地 OHLCV、板块/筹码/相对强弱事实、LGBM 未来收益诊断经验、style_fit / held_action_score 的 research-only 边界。
- 扩展：新增只读结构意图统计报告，并把离散标签从“主交付”降级为“高置信解释层基线”。
- 不替换：不替代 PositionSizing、TradingPolicy、RL、LGBM selector 或订单层。

## 二、业务目标

我们想做什么：

- 保留每日股票的高置信结构标签，用于解释“这只票为什么像启动、像洗盘，或者为什么风险大”。
- 新增每日股票的连续结构分数，例如：
  - `startup_strength`
  - `pullback_quality`
  - `distribution_risk_score`
  - `breakdown_risk_score`
- 统计这些标签和分数未来 1/3/5/10 交易日的收益、最大回撤、胜率和回落风险。
- 统计 4 个 trader 命中的结构分布，判断哪些 trader 更容易命中高质量结构，哪些更容易踩风险结构。
- 输出只读建议：哪些股票更适合观察、候选加仓、减仓提醒或回避。
- 让这套能力未来更像“共享中间数据服务”，而不是强迫每只股票都贴一个离散主标签。

为什么对炒股赚钱有用：

- 仅看分数容易把“低位启动”和“高位诱多”混在一起。
- 高置信结构标签能帮助区分同样高分股票背后的风险收益形态。
- 连续结构分数更适合描述“这只票有多像启动、多像洗盘、风险有多强”，比强制二选一更贴近真实行情。
- 如果某类结构分数历史上收益高、回撤低，就可以作为后续选股、调仓节奏或候选仓位增强的证据。
- 如果某类风险分数历史上冲高回落和最大回撤明显更大，就可以帮助减少追高、降低卖飞与被套风险。

## 三、Phase 1 分阶段设计

### 3.0 为什么要修订 Phase 1 路线

`1234.txt` 的批评有一条是对的：如果第一阶段同时追求“完整标签体系 + 全指标统计 + 落盘 + 调度 + UI”，范围会过宽。

同时，这次 `Phase 1a` 的已验证结果说明：

- 离散标签已经能给出部分分层价值；
- 但主标签覆盖率长期偏低，说明“继续压离散标签 unknown 占比”不是最优主线；
- 下一步更应该把离散标签保留为高置信解释层，把连续结构分数升级为主线。

因此修订为：

- `Phase 1a`：离散标签最小闭环与停止判断。
- `Phase 1b`：连续结构分数 research-only 原型。
- `Phase 1c`：在 1b 证明有价值后，再扩成完整 research-only 统计服务。

### 3.1 Phase 1a：规则验证最小闭环

目标：

- 不先做完整平台。
- 先验证 2-3 个离散标签是否真的能分层未来收益和回撤。

交付范围：

- 2-3 个标签初版规则草案。
- 单窗口或少量代表窗口的 no-write 统计摘要。
- 命令行输出即可，先不要求 latest/history/manifest。
- 先不要求独立 UI 页面落地。

建议首批验证标签：

- `startup_intent`
- `pullback_wash_intent`
- `distribution_risk` 或 `breakdown_or_decay_risk`

验收重点：

- 标签能在代码中稳定打出来。
- `unknown_or_mixed` 占比不能高到把样本全部吞没。
- 至少能看到“偏正向标签 vs 偏风险标签”在未来 5 日/10 日收益或回撤上有方向性差异。

停止条件：

- 规则难以编码。
- 大部分样本落入 `unknown_or_mixed`。
- 标签分层不优于简单连续特征分桶。
- 多窗口方向不稳定。

当前结论（2026-05-13 已验证）：

- `Phase 1a` 代码闭环已完成。
- 已能看到“偏正向标签 vs 偏风险标签”的未来收益差异。
- 但主标签覆盖率仍不足，因此 `Phase 1a` 不再继续做第四轮、第五轮离散规则调参。
- 该阶段产物保留为“高置信离散标签基线”和“后续连续结构分数的对照组”。

### 3.2 Phase 1b：连续结构分数 research-only 原型

仅当确认“不再继续压离散标签覆盖率”后，进入 `Phase 1b`。

交付范围：

- 不再要求每只股票必须落入单一主标签。
- 先产出连续结构分数原型，建议第一版最小集合：
  - `startup_strength`
  - `pullback_quality`
  - `distribution_risk_score`
  - `breakdown_risk_score`
- 保留高置信离散标签，但它降级为解释层和切片层，不再承担全覆盖主分类职责。
- 连续分数只做 no-write 统计，不先要求 latest/history/manifest。
- 先验证连续分数是否比离散标签更适合表达结构、是否更容易被下游消费。

重要边界说明：

- `Phase 1b` 当前仍属于 research-only。
- `Phase 1b` 当前只要求：
  - 连续分数定义；
  - no-write 统计；
  - 与离散标签基线、`stock_behavior` baseline 的对照；
  - 停止/通过判断。
- `latest/history/manifest`、自动刷新、调度、UI、监督训练、RebalanceScheduler shadow 都属于 `Phase 1c+`。

### 3.3 每日每股结构表达

第一版不全量重型建模，先做“高置信离散标签 + 连续结构分数”的组合表达。

推荐样本范围：

- 主样本：`stock_selection` 候选池、4 个 trader 命中股票、正式/隔离计划 signals。
- 对照样本：每天抽取或批量统计全市场可交易股票的背景分布。
- 不建议第一版直接把全部几千只股票全字段长窗口重算作为硬要求；可以在性能确认后扩全量。

推荐维持“三层标签 + 连续分数”：

- 主结构标签
  - `startup_intent`：启动意图，低位放量突破、相对强度改善。
  - `pullback_wash_intent`：洗盘意图，回踩支撑、缩量不破结构。
  - `acceleration_intent`：加速意图，趋势中继、放量上攻。
  - `repair_intent`：修复意图，前期强势股反包、止跌回稳。
  - `unknown_or_mixed`：证据不足或多标签冲突。
- 风险标签
  - `distribution_risk`：出货风险，高位爆量、冲高回落、承接弱。
  - `breakdown_or_decay_risk`：破位或衰退风险，不一定是高位出货，但已经出现趋势破坏、跌破关键结构、弱反弹失败。
- 上下文标签
  - `defensive_context`：防守背景，指数弱、资金偏向防御或高股息；它更适合作为市场/风格背景，不再作为单票主结构标签。
- 连续结构分数
  - `startup_strength`：这只票今天有多像“低位启动/重新转强”。
  - `pullback_quality`：这只票今天有多像“强趋势中的回踩洗盘”。
  - `distribution_risk_score`：这只票今天有多像“高位放量冲高回落、承接走弱”。
  - `breakdown_risk_score`：这只票今天有多像“结构破坏、趋势衰退”。

本次高必要调整：

- 把 `defensive_intent` 从“主标签”降级为“上下文标签”。
- 补一个 `breakdown_or_decay_risk` 风险标签，避免弱市里大量“已走坏但不是高位出货”的票漏判。
- 把“离散标签必须覆盖大多数样本”的要求降级。
- 把“连续结构分数是否能稳定表达大多数样本”提升为新的主验收对象。

### 3.4 标签规则草案（Phase 1a 必需）

这里先给出“能编码、能验证、能失败”的初版规则草案。它们不是正式真理，只是第一轮研究假设。

#### `startup_intent` 初版规则

建议满足以下多数条件：

- `close > ma20`，且前 1 日 `close <= ma20`，表示刚重新站上 20 日线；
- `volume / volume_ma20 >= 1.5`，表示放量；
- `drawdown_from_60d_high <= 0.18`，不能已经离 60 日高点太远；
- `return_5d > 0`，短期相对强度已转正；
- 若可用，再加 `close / ma20 <= 1.10`，避免已经过度拉升。

人话：

- 不是随便涨一天就叫启动；
- 要求“刚站上关键线 + 成交明显放大 + 还没涨得太远”。

#### `pullback_wash_intent` 初版规则

建议满足以下多数条件：

- `close > ma20` 或 `close` 仅小幅跌破 `ma20` 但 `ma20 > ma60`；
- 最近 3 日有回撤，但 `drawdown_3d` 不超过中等阈值，例如 `3%~8%`；
- `volume / volume_ma20 <= 0.9`，表示缩量；
- `lower_shadow_ratio` 或“日内下探后收回”特征较好；
- `return_20d > 0`，说明它仍处于中期偏强背景。

人话：

- 这是“强趋势里的回踩洗盘”，不是已经跌坏。

#### `distribution_risk` 初版规则

建议满足以下多数条件：

- 距离近 20 日高点较近，说明位置偏高；
- `upper_shadow_ratio` 较高，表示冲高回落；
- `volume / volume_ma20 >= 1.5`，表示放量但承接不稳；
- `close < open` 且 `return_3d <= 0`；
- 若可用，再加 `close < ma10`，表示短线转弱。

人话：

- 不是所有放量都危险；
- 真正危险的是“高位放量但收得差，像有人借机派发筹码”。

#### `breakdown_or_decay_risk` 初版规则

建议满足以下多数条件：

- `close < ma20` 且 `ma20 <= ma60`；
- `return_5d < 0` 且 `return_20d <= 0`；
- `drawdown_from_20d_high` 或 `drawdown_from_60d_high` 已明显扩大；
- 近几日反弹弱，`volume` 无明显修复。

人话：

- 这类票不一定是高位出货，但走势已经持续衰退，容易越拿越弱。

#### 冲突与未知处理

- 若同时命中多个主结构标签，优先写入 `unknown_or_mixed`，并把冲突规则数记入 `rule_conflict_count`。
- 风险标签允许与主结构标签并存。
- 上下文标签不参与主结构排他竞争。

### 3.5 后继路径统计

按标签统计未来路径：

## 附录：v3.2 held-specific continuation 当前状态（2026-05-16）

### A. 当前主线定位

本附录服务于当前主线：

- 判断 downstream 是否压缩过头；
- 为 `仓位管理 / 持仓续航 / 止盈节奏` 提供方向性证据；
- 不扩自动加仓，不扩仓位上限，不新建第二套主链。

当前推荐的 `v3.2` 下一阶段方向仍是：

- `normal-only`
- held-specific
- continuation / take-profit slowdown

但这个方向目前还停留在“字段方向合理”，不等于“当前阈值已成熟”。

### B. 字段角色判断没有变化

到目前为止，字段职责判断仍然成立：

- `pullback_quality`
  - 最适合描述“强趋势持仓是否值得继续拿一拿”
- `distribution_risk_score`
  - 最适合作为 continuation 的反向约束，避免拿到高位派发风险票
- `startup_strength`
  - 更偏买点/转强语义，不是当前 held continuation 主字段
- `breakdown_risk_score`
  - 目前信号强度不够，不建议作为本轮正式主字段

### C. held-aware pilot 新证据

已完成真实 held-aware 隔离 pilot：

- sandbox：
  - `runtime_data/held_action_replay_sandboxes/normal_only_held_pilot_20240507_20240628`

统计口径：

- 真实历史持仓快照
- 正式 `4` 档市场环境
- 本地 breadth 历史
- 本地结构分数
- 未来 `5/10` 交易日收益与最大回撤

结果：

- held observation：`103`
- held date：`38`
- `normal-only` 触发：`1`
- `strong-only` 触发：`0`

唯一一次 `normal-only` 触发：

- `2024-06-18 / 688702.SH`
- `breadth=0.7464`
- `pullback_quality=0.5137`
- `distribution_risk_score=0.2169`
- 未来 `5` 日收益：`-16.88%`
- 未来 `5` 日最大回撤：`-17.61%`

### D. 当前应如何解释

不能把这次结果解释成：

- `pullback_quality` 无效；
- `normal-only` 方向错误；
- continuation 一定不该做。

更准确的解释是：

1. held-aware 正确证据链已经打通。
2. 当前规则在真实 held 场景里几乎不触发。
3. 因而当前风险主要是“过稀”，不是“过多错误触发”。
4. 所以现在还不能把现阈值原样写成正式 `v3.2` 行为。

### E. 对 v3.2 的直接指导

当前推荐不变，但语气需要更精确：

- `v3.2` 的主线仍应锁定：
  - `normal-only`
  - held-specific
  - `持仓续航 / 止盈节奏`
- 但要先做阈值再校准，再决定是否接正式行为。

当前不建议推进：

- `strong-only` 直接扩正式
- 自动加仓
- 四档多套行为参数
- 把 `startup_strength` / `breakdown_risk_score` 一起塞进正式 continuation

### F. 当前最值得验证的点

优先验证：

1. breadth 阈值是否压得过高；
2. `pullback_quality` 是否更适合做分层/打分，而不是硬阈值；
3. 阈值放松后，触发频率是否进入“真实会动作”的量级；
4. 放松后收益分布与回撤分布是否仍能接受。

如果这些点验证不成立，再考虑回退到：

- 仅保留 `v3.2 strong-only take-profit slowdown`
- 不继续扩 held continuation 正式行为

### G. 当前状态收敛（2026-05-16）

本轮 held-aware pilot 与阈值敏感性扫描完成后，当前状态应收敛为：

1. `normal-only held continuation` 当前降回候选研究项。
2. 该分支当前不进入正式 `v3.2` 行为接线。
3. `pullback_quality + distribution_risk_score` 仍保留为后续候选字段，不删除研究价值。
4. 主线注意力回到更稳的：
   - `仓位管理`
   - `止盈节奏`
   - 已有 diagnostics / shadow 证据整理

当前不建议再做的事：

- 继续围绕这条分支反复调小阈值硬推上线
- 为候选 continuation 新增正式代码路径
- 扩成 `strong / normal / short_risk / extreme_risk` 四套正式参数

当前建议的项目口径：

- `v3.2` 不应再被描述为“即将接入 normal-only held continuation”
- 更准确的说法应是：
  - 该方向已完成真实 held-aware 验证；
  - 当前证据不足以支持正式接线；
  - 暂保留为候选研究结论

### H. 厚窗复核后的进一步收敛（2026-05-17）

本轮又补了两段 held-aware 厚窗的“历史当天原始数据重算”：

- `2025-04-01 ~ 2025-05-30`
- `2024-05-07 ~ 2024-06-28`

关键补充结论：

1. 这两段窗口里，真实 held continuation 候选都没有表现出“只差一个条件、放宽就会明显转好”的结构。
2. `fail_multi` 在两段窗口里都占主导。
3. 因此，当前问题不能再主要理解成：
   - `pullback_quality` 阈值太严；
   - `breadth` 阈值太严；
   - 或 `distribution_risk_score` 阈值太严。
4. 更接近的解释是：
   - 真实 held continuation 候选本身质量不稳；
   - continuation 这条业务面当前不是近期最容易出正结果的正式增强方向。

因此当前必须进一步收口为：

- `pullback_quality / distribution_risk_score / breadth` 的字段方向仍然保留；
- 但近期更适合服务：
  - `止盈节奏`
  - `减仓节奏`
  - 少一点过早卖错
- 不适合继续作为“held continuation 正式接线”的近期主攻方向。

额外注意：

- `round2` 计划内嵌的 `continuation_shadow_v1.structure_readout` 与 `market_breadth_read` 已发现 latest 污染风险；
- 后续如再做 held-aware 研究，必须继续坚持：
  - 真实 held symbol
  - 历史当天 structure
  - 历史当天 breadth
  - 本地真实后续收益/回撤
  这条原始只读重算链路。

- 未来 1/3/5/10 交易日收益。
- 未来 1/3/5/10 交易日最大回撤。
- 胜率：收益大于 0 的比例。
- 上冲后回落：盘中或收盘收益曾明显转好但最终回落的比例。
- 样本数和跨日期覆盖，防止单一窗口偶然有效。
- 结构标签、风险标签、上下文标签分开统计，避免把“股票自身结构”和“市场背景”混成一张表。

### 3.6 Trader 命中分布

按 `stable / trend / opportunistic / explorer` 汇总：

- 每个 trader 命中各标签的数量和占比。
- 各标签对应的未来收益、回撤、胜率。
- 与候选池背景分布比较，判断 trader 是否真的更会挑好结构。

### 3.7 动作建议读法

只输出只读建议，不直接改仓位：

- `add_candidate`：历史收益/胜率较好，回撤可控，可作为后续加仓候选。
- `watch_only`：收益分层不稳或回撤偏高，只观察。
- `reduce_candidate`：历史回撤明显偏大，适合作为减仓候选证据。
- `avoid_or_block_candidate`：长期负分层或冲高回落高发，适合作为回避/降速证据。

### 3.8 与 `stock_behavior` 的增量价值检验

这条批评成立，必须补。

为什么要补：

- 如果结构标签只是把 `stock_behavior` 的连续值重新换个名字离散化，而没有增加新信息，那就不值得进入后续主链。

Phase 1a 建议同时跑一个简单基线：

- 用 `stock_behavior` 已有字段做简单分桶，例如：
  - `gap_up_freq_20d`
  - `return_skew_20d`
  - `crash_tail_ratio_20d`
  - `turnover_spike_freq_20d`
- 对这些连续字段做等频分桶，看其对未来 5 日/10 日收益和回撤的分层能力。

修订后的验收口径：

- 不要求结构标签在所有窗口、所有指标上都“显著优于”简单分桶。
- 但至少应满足以下其一：
  - 分层效果更清晰；
  - 风险标签对回撤识别更强；
  - 解释性明显更好，且没有明显丢失收益分层能力。

若三者都做不到：

- 方案降级为研究记录，不推进 `Phase 1b`。

### 3.9 前向样本独立性与异常样本处理

这也是应补项。

#### 相邻样本不独立

- 连续交易日的未来 5 日/10 日窗口大量重叠，样本并不独立。

第一版最小处理：

- 主报告继续保留全样本统计；
- 同时增加一份“降重锚点统计”，例如每 5 个交易日抽一个锚点样本；
- 若全样本和锚点样本方向完全相反，则默认视为不稳定。

#### 涨停 / 跌停 / 停牌

- 停牌或缺失价格：标为 `suspended_or_missing_future_path`，不纳入核心 forward 统计。
- 涨停 / 跌停锁死日：保留计数，但单独标记 `limit_locked_sample`。
- 核心结论默认优先看“可正常交易样本”。

人话：

- 不能把“理论上涨了、但现实里买不到/卖不掉”的样本，直接和普通样本混为一谈。

## 四、与现有模块的关系

不是替换：

- 不替代 `PositionSizing 30/20/15`。
- 不替代 `TradingPolicy` 阶梯曲线。
- 不替代 RL 的 `seat_portfolio_v1`。
- 不替代 LGBM selector。
- 不替代 `stock_behavior`、正式 `stock_selection` 基础特征、正式 RL raw facts observation。

是增强：

- 短期增强只读诊断：帮助解释“为什么这只票适合观察、回避、谨慎加仓”。
- 中期增强 `style_fit` 或 LGBM 特征：让选股更懂结构路径。
- 长期可作为 RL observation 候选：只有在覆盖率、稳定性、离线收益证据足够时再讨论。
- 后续可增强 RebalanceScheduler shadow：只在历史证明有效的结构里加快或放慢推进。

按消费者拆分边界：

- 对 `LGBM / 选股`：
  - 更像“高置信补充数据”。
  - 适合新增：高置信结构标签、风险标签、连续结构分数、标签置信度、标签历史统计、标签覆盖率。
  - 不适合替换：`return_5d/10d/20d`、`relative_strength`、`stock_behavior`、基础量价/财务事实。
- 对 `RL observation`：
  - 只能先做 candidate/research-only 输入候选。
  - 适合新增：低维高置信标签摘要、风险标签、连续结构分数桶、结构统计摘要。
  - 不适合替换：正式 raw facts、`stock_behavior` 主干、现有价格/成交量/市场事实。
- 对 `策略生成 / TradingPlan / RebalanceScheduler`：
  - 第一阶段只适合做 diagnostics 和只读建议。
  - 未来若证据稳定，才讨论把“连续结构分数驱动的节奏差异”接到 RebalanceScheduler shadow 候选。
- 对 `TradingPolicy / PositionSizing`：
  - 当前不直接消费。
  - 后续最多作为研究证据，不直接替代现有账户级和单票上限控制。

### 4.1 TradingPolicy 远期增强边界：只接高置信市场事实，不接低置信语义标签

后续如果要增强 `TradingPolicy`，方向不是把本方案的结构标签、MarketEnv 五轴语义标签或概率判断直接接进去，而是先补一批“原始、稳定、可回放、与仓位直接相关”的市场事实数据。

允许优先研究的市场事实：

- 指数收益事实：
  - 例：上证指数、沪深 300、创业板指、中证 1000 的 `3/10/20/30/60` 交易日收益。
  - 人话：市场主要指数最近是涨是跌，直接影响总仓位和买入预算是否该保守。
- 指数回撤事实：
  - 例：主要指数相对 `20/60` 日高点的最大回撤、当前位置距离阶段高点的比例。
  - 人话：市场是否已经明显走弱，直接影响是否降低总仓位上限或高仓位买入门槛。
- 指数波动事实：
  - 例：主要指数 `20/60` 日实现波动率、单日大跌次数、连续下跌天数。
  - 人话：波动越大，仓位越需要保守，避免单日回撤过大。
- 市场广度事实：
  - 例：全市场或正式股票池中，站上 `20/60` 日均线的比例、上涨家数占比、创新高/新低比例。
  - 人话：指数上涨但多数股票不涨时，不能把市场当成真正强势。
- 成交活跃度事实：
  - 例：全市场成交额、成交额 `20/60` 日分位数、成交额放大/萎缩比例。
  - 人话：没有量能支撑时，高仓位追涨更容易失败。

字段准入要求：

- 高置信：
  - 必须来自原始行情、指数行情、成交额、股票池日线或可复算 breadth 统计。
  - 不允许来自低置信模型标签、人工主观描述或不可解释概率输出。
- 覆盖全面：
  - 必须覆盖正式交易日历内的关键交易日。
  - 指数类字段至少覆盖上证指数、沪深 300、创业板指；若使用中证 1000 或全市场广度，必须说明缺失日期和替代口径。
  - 股票池广度字段必须说明统计范围：全市场、正式股票池、候选池，不能混用。
- 可持续自动更新：
  - 必须复用现有日更数据链或正式可维护的数据源，不允许依赖手工导出。
  - 必须有 latest 指针或等价的当日快照入口，确保后续 `TradingPolicy` 使用的是同一天可追溯事实。
  - 自动更新失败时必须保留上一版可用事实，并显式标记 `stale`，不得静默用空值当正常值。
- 可回放：
  - 每个字段必须能按历史 `as_of_date` 重建，支持离线对比和回归测试。
  - 禁止使用未来数据，例如当天收盘后才知道但盘中决策假装已知的字段。
- 与仓位直接相关：
  - 字段必须能明确映射到 `TradingPolicy` 的职责：现金比例、买入预算、总仓位上限、高仓位买入分数阶梯、止盈止损纪律。
  - 如果字段只能解释个股结构或选股理由，不应放进 `TradingPolicy`，应留在 `style_fit / LGBM / TradingPlan diagnostics`。

字段组合要提升的业务能力：

- 识别系统性弱市：
  - 使用指数收益、指数回撤、市场广度组合。
  - 目标能力：在多数指数走弱、广度变差时，降低总仓位上限或提高高仓位买入分数门槛。
- 识别指数虚强：
  - 使用指数收益与市场广度背离组合。
  - 目标能力：避免“指数涨、多数股票不涨”时误判为强市场并扩大买入预算。
- 识别高波动风险期：
  - 使用指数波动、连续下跌天数、单日大跌次数组合。
  - 目标能力：减少极端波动期间的主动加仓，优先保护回撤。
- 识别量能不足：
  - 使用成交额分位、成交额萎缩比例组合。
  - 目标能力：避免无量反弹期间提高仓位，减少追涨失败。
- 识别可承受风险恢复期：
  - 使用指数回撤收敛、广度修复、成交额恢复组合。
  - 目标能力：在市场事实改善后，允许 TradingPolicy 从保守档逐步恢复到正常纪律，而不是长期过度保守。

建议使用方式：

- 不把单个字段做成硬开关。
- 优先组合成 `market_fact_risk_score` 或等价的只读 shadow 摘要，但摘要必须保留原始字段明细。
- 第一阶段只输出 shadow 建议，例如：
  - `keep_policy_unchanged`
  - `reduce_buy_budget_shadow`
  - `raise_high_position_score_threshold_shadow`
  - `cap_total_position_shadow`
- 正式接线前必须证明这些建议在历史回放中减少回撤或减少极弱市场错误加仓，且没有显著增加空仓错失收益。

禁止接入 `TradingPolicy` 的数据：

- `risk_level / trend_direction / volatility_state / probability_distribution / confidence` 这类低置信 MarketEnv 语义输出。
- `strong / normal / short_risk / extreme_risk` 这类仓位档位描述本身。
- `startup_strength / pullback_quality / distribution_risk_score` 这类个股结构研究标签或连续分数。
- 任何无法按历史日期回放、无法解释数据来源、无法稳定复算的字段。

接入顺序：

1. 先做只读事实快照：确认字段每天可生成、可回放、缺失率低。
2. 再做 shadow 评估：只记录“如果 TradingPolicy 看到这些事实，会怎样调整现金比例、买入预算、总仓位上限或高仓位买入分数阶梯”，不改变正式订单。
3. 再做离线对比：比较回撤、胜率、收益回撤比、交易次数和空仓错失收益。
4. 最后才讨论正式接线：只允许接入被证明稳定有效的事实字段，不允许接入低置信语义标签。

验收标准：

- 字段必须能用历史数据按任意交易日重放。
- 字段缺失率必须低，且缺失时有明确保守回退。
- 字段变化必须能解释到原始行情事实，而不是模型主观判断。
- 接入后至少应降低回撤、减少极弱市场下错误加仓，不能只追求收益单点提升。

人话：

- `TradingPolicy` 是账户级纪律，不应该听“市场像强/弱”这种低置信判断；它更应该看“沪深 300 最近跌了多少、创业板回撤多深、全市场有多少股票站上均线、成交量是否萎缩”这类硬事实。
- 这些事实不保证每次都赚钱，但能让仓位规则在明显坏行情里更少犯大错。

## 4.5、fix-learn-1 最擅长产出的数据服务

推荐优先产出的，不是“最终决策”，而是“高置信中间数据”。

最值得产出的数据：

- `daily_symbol_structure_label`
  - 每日每股高置信主结构标签。
  - 适合给 `选股解释`、`style_fit` 候选、未来监督学习候选使用。
- `daily_symbol_risk_flags`
  - 每日每股风险标签，例如 `distribution_risk / breakdown_or_decay_risk`。
  - 适合给 `减仓候选 / 回避候选 / 弱结构提醒` 使用。
- `daily_symbol_structure_scores`
  - 每日每股连续结构分数，例如 `startup_strength / pullback_quality / distribution_risk_score / breakdown_risk_score`。
  - 这是修订后的主数据层，适合给 `LGBM / style_fit / 交易计划 diagnostics / 后续 shadow scheduler` 使用。
- `daily_symbol_context_tags`
  - 每日每股上下文标签，例如 `defensive_context`。
  - 适合给读板解释和弱市筛查，不适合直接当单票结构打分。
- `daily_symbol_label_confidence`
  - 每日每股标签置信度、支持证据数、冲突证据数、覆盖率。
  - 这是最关键的数据质量层，未来所有消费者都该优先读它。
- `label_forward_path_stats`
  - 按高置信标签和连续结构分数分桶，汇总未来 1/3/5/10 日收益、回撤、胜率、回落风险。
  - 适合给 `LGBM`、`style_fit`、后续监督学习候选提供价值证明。
- `trader_label_hit_distribution`
  - 各 trader 命中的标签分布与表现。
  - 适合评估哪些 trader 真的更会挑某类结构。
- `label_history_last_10d`
  - 某只股票最近 10 个交易日标签与置信度变化。
  - 适合给 research UI 和人工复盘。

不建议让 fix-learn-1 直接产出的数据：

- 最终目标仓位。
- 最终买卖动作。
- 最终交易开关。
- 市场牛熊正式裁决。

原因：

- 这些属于 `PositionSizing / TradingPolicy / RL / 计划生成` 的职责，不应被结构标签研究链直接越权接管。
- fix-learn-1 更擅长做“结构识别 + 风险识别 + 置信度 + 历史路径统计”，这正是高复用的数据服务层。

## 五、复杂度与停止条件

最小版本复杂度：

- 高置信规则标签 + 连续结构分数 + 后继统计：中等复杂度，可落地。
- 监督学习模型：更复杂，必须等只读统计证明标签有分层价值。
- 直接接生产仓位：高复杂度、高风险，当前禁止。

停止条件：

- 标签之间未来收益/回撤没有明显分层。
- 分层只在单一月份有效，跨年份或跨行情不稳定。
- 样本覆盖不足，主标签大量落在 `unknown_or_mixed`。
- trader 命中分布不优于候选池背景。
- 任何结果需要依赖未来数据才能在生产当天判断。

补充量化阈值（修订后）：

- `Phase 1a` 的 `unknown_or_mixed` 阈值只用于判断“离散标签是否适合作为广覆盖主服务”，不再作为整条 fix-learn-1 是否继续的唯一门槛；
- 若高置信离散标签样本数足够、且“正向标签 vs 风险标签”的未来 `5d` 收益均值差异达到 `0.5%` 以上，允许把离散标签保留为解释层基线；
- `Phase 1b` 更核心的验收，不是继续压低 `unknown_or_mixed`，而是连续结构分数是否：
  - 比离散标签更少落入“无法表达”状态；
  - 保留或提升未来收益/回撤分层能力；
  - 更容易被 `style_fit / LGBM / trading plan diagnostics` 以 research-only 方式消费；
- `Phase 1b` 研究分桶默认允许使用“按分数自身历史分布自适应的 quartile bucket（四分位分桶）”，不强制所有分数共用固定 `0.25 / 0.50 / 0.75` 阈值；人话：每个分数先按它自己的常见高低范围分层，再看未来收益和回撤，避免因为分数天然偏低而永远进不了高分桶；
- 若降重锚点统计与全样本统计方向相反，默认不通过。

## 六、learning_intent_successor_v1 后续改进边界

当前不建议直接改 `learning_intent_successor_v1`。

原因：

- 当前 `learning_intent_successor_v1` 是确定性适配器，不是结构路径模型。
- 直接给它加入结构意图，会改变每日交易节奏，属于资金行为变化。
- 未经只读统计验证就接入，容易把错误标签变成系统性少买、错买或卖飞。

可行改进路径：

1. 先只读统计结构意图是否有效。
2. 若有效，把结构意图作为 RebalanceScheduler 的 shadow-only 诊断字段。
3. 再做 `static_urgency_v1` vs `learning_intent_successor_v1` vs `structure_aware_urgency_candidate` 的隔离对比。
4. 只有当收益、最大回撤、换手、手续费/滑点综合更好，才申请生产 enforce。

后续若实现，职责边界应是：

- 买入 urgency：适合低位启动、缩量回踩后继续强的结构。
- 加仓 urgency：只在持仓已有盈利缓冲且结构未恶化时加快。
- 减仓 urgency：出货风险、冲高回落、高位爆量承接弱时加快。
- 止盈 urgency：加速末端或高位波动扩大时提高观察/分批兑现倾向。

## 七、Phase 1b / 1c 验收方式

`Phase 1b` 连续结构分数原型通过条件：

- 不要求写 latest 和 history。
- 至少包含连续结构分数分布、未来收益、最大回撤、胜率、trader 命中分布。
- 至少保留一份高置信离散标签基线对照和一份 `stock_behavior` baseline 对照。
- 明确样本范围：候选池 / trader 命中 / signals / 全市场背景。
- 明确 `research_only=true`，不得改变正式订单、仓位、RL 训练、LGBM registry。
- Docker 验证使用：
  - `docker compose exec -T app sh -lc "cd /app && <cmd>"`
  - 大范围历史统计优先使用 `scheduler_iofast`。

下一步推荐：

- 先实现连续结构分数只读统计报告，不训练模型、不接生产。
- 报告证明有稳定分层后，再决定是否进入 `Phase 1c` 的 latest/history/manifest。
- `Phase 1c` 通过后，才讨论是否进入 `style_fit` / LGBM 特征候选。

## 八、Phase 1c+ 训练/刷新周期与自动调度建议

以下内容不属于 `Phase 1a` 或 `Phase 1b` 当前实施范围，只在 `Phase 1c+` 通过后讨论。

先区分两个阶段：

- 第一阶段不是“训练模型”，而是“每日高置信标签 + 连续结构分数与后继路径统计刷新”。
- 第二阶段如果证据稳定，再升级为“监督学习候选训练”。

### 第一阶段：标签统计刷新

目标：

- 每天把新交易日的结构意图标签补齐。
- 每天把未来路径已成熟的样本增量写入统计汇总。
- 每周做一次重算，修正日更过程中可能遗漏的成熟窗口。

推荐周期：

- 日更：每个交易日正式 `stock_selection`、signals、股性派生层写完后，刷新当日标签 latest。
- 周更：周末做一次最近窗口重算和汇总校验，修正样本成熟状态与覆盖统计。

为什么这样设计：

- 日更可以让读板尽快看到“今天命中的结构标签”。
- 周更可以减少“1/3/5/10 日未来路径刚成熟时”的累计误差。
- 第一阶段不做重训练，计算更轻，也更容易把研究链和正式主链隔离。

是否纳入自动周期工作：

- 支持纳入自动刷新，但只放 `research-only` 调度，不直接塞进正式资金行为链。
- 第一版推荐新增独立 research refresh 任务，避免把 `stock_selection_lgbm_weekly_workflow` 第一批职责继续做重。

### 第二阶段：监督学习候选训练

触发前提：

- 标签覆盖率稳定。
- 各主标签有足够样本数。
- 分层收益/回撤跨年份、跨窗口仍成立。
- 置信度与数据缺口输出已经稳定。

推荐周期：

- 日更 latest：继续每日刷新最新标签分布、最新命中样本和只读诊断。
- 周训重训：参考 `style_fit shadow`，每周用滚动窗口重训一次监督学习候选。

失败回退：

- 若本周训练失败，保留上一版成功研究 artifact，并显式写 `stale_previous_version_kept`。
- 禁止因为本周没训练成功，就把昨天还能读的研究证据清空。

## 九、数据范围、覆盖率与持续更新建议

### 推荐数据范围

硬依赖：

- `stock_behavior` 正式派生层。
- 本地股票日线 `OHLCV`（开高低收量，人话：每天价格和成交量）。
- 正式 `stock_selection` 历史与 4 个 trader 命中结果。
- 正式/隔离 `signals` 与 `trading_plan` 命中记录。

增强依赖：

- `ths_daily` 指数/板块日线事实。
- 板块成分与板块共振事实。
- 相对强弱、成交量放大、回撤、反包、波动压缩等确定性特征。

候选但非硬依赖：

- 筹码、资金流、板块细粒度热度等覆盖率可能不稳定的增强字段。

### 为什么这样划分

- 硬依赖必须来自已持续更新、正式链已经在用的数据，后续更容易长期维护。
- 增强依赖可以提高标签解释力，但不应成为第一阶段阻断。
- 候选字段若覆盖率低，不应该逼着第一版等它们全补齐才开工。

### 覆盖与持续更新判断

第一阶段建议优先覆盖：

- `stock_selection` 候选池。
- 4 个 trader 实际命中股票。
- 正式/隔离计划中的 action signals。

为什么不先要求全市场全历史全字段：

- 你关心的是“计划阶段能不能帮助赚钱”，先覆盖系统真的会考虑交易的股票，投入产出更高。
- 全市场背景样本仍然保留，但作为对照，不作为第一阶段硬阻断。

持续更新要求：

- 每次刷新必须输出覆盖率、缺字段列表、最新交易日、样本成熟比例。
- 对缺失板块/增强字段，允许降级到只读 `degraded`，但禁止伪造补值。

## 十、Phase 1c+ 产物位置、latest/history/manifest 与失败回退

### 阶段一：research-only 结构统计产物（Phase 1c 起）

推荐起步位置：

- latest：`runtime_data/tmp/structure_intent_report_last.json`
- history：`runtime_data/tmp/structure_intent_report_history/<timestamp>.json`
- manifest：`runtime_data/tmp/structure_intent_manifest_last.json`

为什么先放 `runtime_data/tmp`：

- 这能明确告诉后续开发者：它现在还是 research-only 证据，不是正式交易主链产物。
- 可以复用项目现有 `held_action_score shadow`、`style_fit shadow` 的只读落盘习惯。

建议 manifest 至少包含：

- `version`
- `label_spec_version`
- `score_spec_version`
- `data_window_start`
- `data_window_end`
- `latest_trade_date`
- `sample_scope`
- `feature_source_summary`
- `coverage_ratio`
- `missing_required_features`
- `status`
- `generated_at`

### 阶段二：若进入监督学习候选

推荐产物分层：

- latest 预测/诊断：继续走 `runtime_data/tmp/..._last.json`
- history：保留每次重训后的诊断快照
- artifact manifest：单独保存训练窗口、样本数、标签分布、特征清单、训练状态

### 失败回退

必须显式区分：

- `ready`：数据和统计完整，可以消费只读证据。
- `degraded`：有结果，但覆盖率或关键增强字段不足，只能谨慎使用。
- `no_data`：基础样本不足，不给出可读结论。
- `stale_previous_version_kept`：本次刷新/训练失败，保留上一版成功产物。

禁止行为：

- 不得因失败覆盖掉上一版 latest 为一份空字典。
- 不得把 research-only latest 写进正式 selector registry、RL serving current、PositionSizing current。

## 十一、Phase 1c+ UI 展示建议

推荐方案（结合用户要求后的修订版）：

- `Phase 1a` 不做 UI 落地，先命令行验证标签规则；
- `Phase 1b` 不做 UI，先命令行验证连续结构分数是否有价值；
- `Phase 1c` 保留现有正式页面摘要；
- 独立的 `research-only` 结构意图页面保留在路线图中，但放在 `Phase 1c` 之后实现。

建议落位：

- `选股信息`：展示当天候选/命中股票的高置信标签分布、连续结构分数摘要、标签置信度。
- `交易计划页` 或 `trading_plan_brief`：展示明日信号命中的分数摘要，以及“为什么适合观察/回避/加仓候选”。
- `weekly_governance_review`：展示跨周的分数分层收益、回撤、胜率稳定性。
- `context_hub`：挂 index，方便后续开发者和分析者知道研究产物是否已生成、在哪、状态如何。
- 新增独立页面 `结构意图研究`：
  - 展示最新标签判断时间；
  - 展示最新连续结构分数判断时间；
  - 展示最近 10 个交易日标签变化；
  - 展示最近 10 个交易日连续结构分数变化；
  - 展示主结构标签 / 风险标签 / 上下文标签 / 连续结构分数；
  - 展示标签置信度、覆盖率、缺字段、支持/冲突证据；
  - 展示历史已成熟窗口的未来兑现统计。

为什么支持独立 UI 但调整实现时序：

- 单票标签、近 10 日变化和置信度明细，已经超出 `选股信息` 或 `交易计划页` 摘要容量。
- 如果全部硬塞进现有正式页面，会把正式主读板变得拥挤。
- 但在规则是否有效还没验证前，先做新页面会过早投入。
- 因此保留独立 UI 方向，但延后到连续结构分数有效性通过之后。

备选方案（更强但更复杂）：

- 只做现有页面摘要，不建独立页面。
- 代价是单票历史变化、置信度和多维标签读法不够直观，后续评估这套能力是否值得继续会更困难。

独立 UI 的最小字段建议：

- `trade_date`：这条标签对应的交易日。
- `generated_at`：这份结果什么时候生成。
- `label_spec_version`
- `structure_label`
- `risk_flags`
- `context_tags`
- `startup_strength`
- `pullback_quality`
- `distribution_risk_score`
- `breakdown_risk_score`
- `label_confidence`
- `label_confidence_bucket`
- `rule_support_count`
- `rule_conflict_count`
- `coverage_ratio`
- `missing_required_features`
- `status`

读板纪律：

- 必须同时显示 `trade_date` 和 `generated_at`，避免把“生成时间”和“判断对应哪天”看混。
- 必须显式标出 `research_only=true`。
- 若未来 1/3/5/10 日尚未成熟，只允许显示 `not_matured_yet`，禁止偷看未来结果。

## 十二、Phase 1b / 1c 置信度与数据质量输出建议

支持一开始就加入置信度输出。

为什么必须加：

- 后面如果效果不好，需要分清楚是“标签本身没用”，还是“样本太少”，还是“数据缺口太大”，还是“历史分层本来就不稳定”。
- 未来它可能给多个业务供数，没有置信度就很难决定是否继续开发还是及时止损。

推荐把置信度拆成三层：

- `label_confidence`：当天这只股票被打上某标签的把握度。
- `score_confidence`：当天连续结构分数的可信度，回答“分数是强证据还是弱证据”。
- `path_stat_confidence`：这个标签历史未来路径统计本身的可靠度。

推荐字段：

- `label_confidence`
- `label_confidence_bucket`
- `score_confidence`
- `score_confidence_bucket`
- `rule_support_count`
- `rule_conflict_count`
- `sample_count_by_label`
- `sample_count_by_score_bucket`
- `forward_path_stability_score`
- `coverage_ratio`
- `missing_required_features`
- `freshness_days`
- `status`

字段人话解释：

- `label_confidence`：这只票今天像不像这个结构。
- `score_confidence`：这只票今天的连续分数是不是主要由高质量证据支持出来的。
- `rule_support_count`：有多少证据支持这个标签。
- `rule_conflict_count`：有多少证据和这个标签打架。
- `forward_path_stability_score`：这个标签过去的未来走势是不是稳定，不是只在少数月份碰巧有效。
- `coverage_ratio`：需要的数据实际到位了多少。

推荐置信桶：

- `high`
- `medium`
- `low`
- `unknown`

只读消费纪律：

- 低置信标签可以展示，但默认不建议据此直接做生产动作。
- `unknown` 不能被包装成“中性可用”，必须明确告诉读板这是证据不足。

### 12.1 2026-05-13 阶段结论：第一阶段质量层已完成

当前推荐结论：

- 第一阶段不要再继续重做“覆盖率类字段设计”，因为最小可用质量层已经真正落地，并且 latest 运行态已恢复到 `ready`。
- 这一阶段已经能稳定回答两件事：
  - 这次结构判断是不是建立在完整数据上；
  - 这批研究结论今天是否应该降级阅读。

已完成并确认落地的质量字段：

- 单票层：`row_status / coverage_ratio / coverage_ratio_bucket / missing_required_features / freshness_days`
- 分数层：`forward_path_stability_score`
- 顶层摘要：`coverage_ratio / avg_row_coverage_ratio / missing_required_features / quality_status / degraded_window_count / row_total_count_preview / row_degraded_count_preview / row_degraded_ratio_preview`

当前运行态结论：

- `runtime_data/tmp/structure_intent_report_last.json`
  - `status=ready`
  - `mode=phase1b_scores`
  - `quality_status=ready`
  - `coverage_ratio=1.0`
  - `missing_required_features=[]`
  - `degraded_window_count=0`
- 最新 `trader_hit` 预览样本当前均为：
  - `row_status=ready`
  - `coverage_ratio=1.0`
  - `missing_required_features=[]`
- 三个第一批消费者当前口径一致：
  - `TradingPlan diagnostics`
  - `ICIR / 选股质量分析`
  - `StockSelectionInfoPage`

已修复的真实问题：

- `stock_behavior` 就绪判定曾存在误降级 BUG。
- 根因：服务实际读取到的是 `DataFrame`，但旧逻辑按 `dict` 去判断是否 ready，导致明明有数据也会被当成缺失。
- 当前修复后口径：只要 `stock_behavior` 是非空 `DataFrame` 且包含 `symbol` 列，就视为 ready。
- 人话：以前像是“货到了，但验货规则写错，系统还说没到货”；现在这个误判已经修掉，并有单测防回归。

对后续工作的直接影响：

- 当前不建议继续平均投入到所有覆盖率/缺字段类工作。
- 第二阶段若继续深挖，优先方向应改成“历史稳定性可信度层”，也就是 `path_stat_confidence`。
- 第二阶段优先服务对象：
  - `pullback_quality`
  - `distribution_risk_score`
- 当前不建议平均推进：
  - `startup_strength`
  - `breakdown_risk_score`

为什么这样收口：

- `pullback_quality` 当前历史分层最稳，已经证明它更像能真正服务选股和计划解释的数据。
- `distribution_risk_score` 能较稳定提示“看起来强，但可能在派发走弱”的风险。
- 其余两个分数暂时证据不够稳，继续平均投入，性价比不高。

### 12.2 2026-05-13 latest 实测结论：第二阶段可信度层已跑通

本轮已用正式 research-only 刷新命令完成一次 latest 实测：

- 命令：
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/diagnostics/build_structure_intent_phase1a_probe.py --mode phase1b_scores --latest-n 12 --horizons 5,10 --write"`
- 结果：
  - 刷新成功；
  - `runtime_data/tmp/structure_intent_report_last.json` 已真实写出 `path_stat_confidence / path_stat_confidence_bucket`。

本轮 latest 顶层状态：

- `status=ready`
- `mode=phase1b_scores`
- `quality_status=ready`
- `coverage_ratio=1.0`
- `missing_required_features=[]`
- `degraded_window_count=0`
- `window_count_requested=12`
- `window_count_ready=12`

四个连续结构分数当前实测结论：

- `pullback_quality`
  - `forward_path_stability_score=1.0`
  - `path_stat_confidence=1.0`
  - `path_stat_confidence_bucket=high`
  - `passed=true`
  - 结论：当前最强，既有明显收益分层，也有最高历史稳定性，优先级最高。
- `distribution_risk_score`
  - `forward_path_stability_score=0.7143`
  - `path_stat_confidence=0.8857`
  - `path_stat_confidence_bucket=high`
  - `passed=true`
  - 结论：当前可作为高置信风险研究证据，优先级仅次于 `pullback_quality`。
- `startup_strength`
  - `forward_path_stability_score=0.5714`
  - `path_stat_confidence=0.8286`
  - `path_stat_confidence_bucket=high`
  - `passed=false`
  - 结论：样本和稳定性不差，但当前收益分层不够强，暂不建议当核心推进对象。
- `breakdown_risk_score`
  - `forward_path_stability_score=0.2857`
  - `path_stat_confidence=0.7143`
  - `path_stat_confidence_bucket=medium`
  - `passed=false`
  - 结论：当前证据明显弱于前两者，只保留研究观察，不建议平均投入。

本轮 latest 实测后的收口建议：

- 当前可以正式确认：第二阶段不再是“建议做 `path_stat_confidence`”，而是“`path_stat_confidence` 已经做完并跑通”。
- 当前最值得继续深挖的对象，仍然只保留：
  - `pullback_quality`
  - `distribution_risk_score`
- 当前不建议平均推进：
  - `startup_strength`
  - `breakdown_risk_score`

为什么这个结论重要：

- 这意味着后续不必再围绕“可信度字段要不要做”讨论。
- 现在真正值得讨论的是：这份高置信 research-only 数据，下一步优先服务哪个消费者、怎样服务，才能更贴近选股质量提升和计划解释力提升。

## 十三、Phase 1c+ 是否纳入自动训练周期工作的推荐结论

推荐方案：

- 第一阶段纳入“自动刷新周期”，但不叫“自动训练周期”。
- 第二阶段若升级为监督学习候选，再纳入“周度训练周期”。

通过 `Phase 1b` 后的推荐动作：

1. 先做 research-only 的日更高置信标签 + 连续结构分数刷新与周更汇总。
2. 把 latest/history/manifest、覆盖率、置信度、失败回退一次设计齐。
3. 先接 `选股信息 / 交易计划页摘要 / weekly_governance_review / context_hub`。
4. 只在只读证据稳定后，再决定要不要进监督学习和自动周训。

为什么对炒股赚钱有用：

- 先把“哪些结构真正容易赚钱、哪些结构容易大回撤”看清楚，再谈训练和自动接线，能少走很多弯路。
- 先把数据质量和置信度做好，后续无论继续开发还是放弃，都有依据，不会反复试错。

停止条件：

- 如果标签覆盖率长期过低。
- 如果主标签长期缺乏样本。
- 如果跨窗口未来收益/回撤分层不稳定。
- 如果 research-only 报告持续依赖大量缺失增强字段才能成立。

## 十四、Phase 1b / 1c 面向多个业务消费者的数据服务结论

这套能力未来不应只服务一个模块，而应优先服务“多个消费者共享的高置信数据层”。

推荐服务对象与关系：

- `LGBM / stock_selection`
  - 关系：新增补充数据，不替换现有正式基础特征。
  - 最适合补充：高置信结构标签、风险标签、连续结构分数、标签置信度、路径统计。
- `style_fit / 监督学习候选`
  - 关系：高潜力补充数据。
  - 最适合补充：连续结构分数、修复/启动/衰退风险分层、近 10 日标签与分数变化摘要。
- `RL training / observation`
  - 关系：远期候选，不是第一阶段正式输入。
  - 最适合补充：低维标签摘要、风险标签、连续分数桶、置信度桶。
  - 不适合：直接替换现有 raw facts 或把多维标签全部硬塞进 observation。
- `策略生成 / TradingPlan diagnostics`
  - 关系：第一阶段 research-only 推荐消费者。
  - 最适合补充：为什么观察、为什么回避、为什么减速、为什么该谨慎加仓的解释数据与连续分数摘要。

高置信度可实现性判断：

- 可以较高置信实现的：
  - 价格结构类标签。
  - 风险退化类标签。
  - 标签置信度、覆盖率、缺字段、新鲜度。
  - 标签历史路径统计。
- 当前不适合承诺高置信的：
  - 纯市场风格正式裁决。
  - 板块强弱最终裁决。
  - 直接给出最终仓位或最终动作。

为什么：

- `fix-learn-1` 最擅长的是从已稳定更新的 `OHLCV + stock_behavior + stock_selection/signal history` 中提炼“结构”和“风险”。
- 它不擅长替代账户级、订单级、环境级正式裁决模块。

最终推荐：

- 把 `fix-learn-1` 定位成“高置信结构标签 + 连续结构分数 + 风险标签”的 research-only 数据服务层。
- 第一阶段先产出高置信中间数据和连续结构分数基线。
- 第二阶段再决定哪些消费者值得接、哪些只保留 research-only。

## 十五、当前工作项完成状态与消费者接入顺序（2026-05-13 修订）

### 15.1 当前工作项完成状态

- `Phase 1a`：已完成。
  - 已完成内容：离散标签最小闭环、只读统计、最小单测。
  - 当前结论：可保留为高置信解释层基线，但覆盖率不足，不再继续重压离散标签调参。
- `Phase 1b`：已完成。
  - 已完成内容：连续结构分数原型、分桶统计、与离散标签/`stock_behavior` baseline 对照。
  - 当前结论：`pullback_quality` 最有业务价值，`distribution_risk_score` 适合作为风险研究证据；其余分数先保留研究状态。
- `Phase 1c`：已完成最小 research-only 落盘闭环。
  - 已完成内容：`latest/history/manifest` 写入 `runtime_data/tmp/structure_intent_*`，并明确 `research_only=true`、不得进入正式交易主链。
  - 当前结论：已经具备“研究证据可持续沉淀”的最小数据服务能力。
- `Phase 1c+`：部分完成，未全部完成。
  - 已完成内容：
    - 自动刷新主纪律已明确：正式 `stock_selection` canonical 4-trader 快照成功后，允许 best-effort 刷新 `structure_intent_report_last / manifest_last`；partial snapshot 必须跳过 latest 冒充。
    - 第一批推荐 research-only 消费者已接线完成：
      - `TradingPlan diagnostics`
      - `ICIR / 选股质量分析`
      - `style_fit / stock_selection` 候选增强
    - 当前已存在页面级展示：`TradingPlan diagnostics`、`ICIR选股质量`、`StockSelectionInfoPage`
    - 第一阶段最小质量层已完成并跑通：
      - 单票层已提供 `row_status / coverage_ratio / missing_required_features / freshness_days`
      - 顶层摘要已提供 `quality_status / coverage_ratio / degraded_window_count`
      - 当前 latest 真实状态为：`quality_status=ready`、`coverage_ratio=1.0`、`missing_required_features=[]`
    - `stock_behavior` 误降级 BUG 已修复并补单测，避免“有数据却被错判为缺数据”的假降级
    - 第二阶段最小可信度层已完成并跑通：
      - `score_rows[*]` 已提供 `path_stat_confidence / path_stat_confidence_bucket`
      - 已通过 latest 实测确认 `pullback_quality=1.0/high`、`distribution_risk_score=0.8857/high`
  - 仍未完成内容：
    - 独立专题 UI（若后续仍认为有必要）
    - 监督学习候选训练与周训闭环
    - `RebalanceScheduler shadow` 接线
    - `LGBM / stock_selection` 更深一层 research-only 特征候选长跑对比（2026-05-17 修订：该项已不再是完全未完成；v9 的全体共享候选结论为不推荐，但后续 v10/v11/v11.1 已把 `structure_pullback_quality / structure_distribution_risk_score` 通过 full-scope 数据源晋级为当前正式 LGBM selector 共享结构字段。未完成的是更宽结构读板、其他结构字段、RL/仓位/订单等消费者的证据评估，不是这两个字段的 LGBM 正式接线。）
    - 远期 `RL training / observation` 候选评估
  - 当前结论：`fix-learn-1` 已完成“research-only 数据服务层 + 第一批读板消费者 + 第一阶段质量层”的最小可用闭环；截至 2026-05-17，`structure_pullback_quality / structure_distribution_risk_score` 已进一步进入当前正式 LGBM selector 特征集，但这不等于整套结构意图研究链已全面生产化。
  - 当前结论补充：第二阶段最小可信度层也已完成，不再停留在方案建议阶段。
  - 下一阶段推荐收口：不要再继续扩第一阶段覆盖率层，也不要平均推进全部结构分数；后续只优先深挖 `pullback_quality / distribution_risk_score` 的消费者利用方式。
  - 2026-05-13 UI/统计补充：
    - 已新增共用展示 helper：`zui/pages/structure_intent_display.py`，`StockSelectionInfoPage`、`ICIR选股质量`、`TradingPlan diagnostics` 复用同一套“先结论、再表格、少 caption”的展示口径，降低大字号和浅色小字堆叠。
    - 已新增 research-only 研究摘要入口：`tools/diagnostics/build_structure_intent_research_readout.py`，输出 `runtime_data/tmp/structure_intent_research_readout_last.json`，汇总结构分数历史分层证据和当前 style_fit 候选读法分布。
    - 独立专题 UI 仍保留为后续工作项，不因本轮共用 helper 而取消；后续专题页应复用该 helper，不重新发明第二套结构意图 UI 读法。
  - 2026-05-14 LGBM 候选接线补充：
    - 已新增 `stock_selection_features_v9_structure_intent_candidate` 作为 research-only 候选特征集，显式入口为 `tools/run_stock_selector_quality_repair.py --retrain-feature-set-experiment v9_structure_intent_candidate`。
    - v9 只加入 `structure_pullback_quality / structure_distribution_risk_score` 两列，用于 paired-control 验证结构意图是否提升选股前排质量。
    - 数据读取边界：只读 `runtime_data/tmp/structure_intent_report_last.json` 与 history 的同日 `symbol_readout_map[*].structure_scores`；缺日期或缺单票保留 `NaN`，不得用未来收益/回撤补值。
    - 覆盖率修订：结构意图报告默认 `symbol_scope=snapshot_candidates`，只覆盖选股候选池，适合 UI/解释层；若要给 LGBM v9 做训练覆盖率验证，必须显式使用 `tools/diagnostics/build_structure_intent_phase1a_probe.py --mode phase1b_scores --symbol-scope stock_daily_symbols --write` 补历史窗口，避免训练样本大面积缺值。
    - 加速修订：LGBM paired-control 共享缓存允许把宽特征集缓存投影成窄特征视图，方向只允许“宽到窄”，例如先跑 v9 后跑 v6 可复用扫描结果；窄到宽不允许，因为缺少新增列。
    - 2026-05-14 长跑结论：已完成 `pair_20260514_v9_structure_intent_20w_v1` 的 v6 baseline vs v9 structure-intent candidate paired-control。v9 训练成功，但不建议推进为全体共享正式候选：
      - v6 baseline：`stock_selection_features_v6_sector_top3`，报告 `runtime_data/stock_selector_quality_repair_history/2026-05-13__selector_quality_repair__20260514T053625Z.json`，manifest `runtime_data/stock_selection_lgbm_ranker/2026-05-13_lgbm_ranker_manifest__selector_quality_repair__lgbm_train_20260514_133626.json`。
      - v9 candidate：`stock_selection_features_v9_structure_intent_candidate`，报告 `runtime_data/stock_selector_quality_repair_history/2026-05-13__selector_quality_repair__20260514T062437Z.json`，manifest `runtime_data/stock_selection_lgbm_ranker/2026-05-13_lgbm_ranker_manifest__selector_quality_repair__lgbm_train_20260514_142438.json`。
      - 输入差异：v9 仅新增 `structure_pullback_quality / structure_distribution_risk_score` 两列；这是同日结构分数，不是未来收益字段，也不是完整置信度字段。
      - 对比结论：`opportunistic` 加权前排收益改善约 `+0.0117`，但 `stable / trend / explorer` 分别恶化约 `-0.0115 / -0.0667 / -0.0233`，其中 `trend` 从正收益基准被拉到负收益；因此不得把 v9 作为全体共享特征集推进正式 adopt。
      - 工程结论：首次 v6/v9 训练集构建仍是主要 ETA 来源；本轮缓存均为 `miss_rebuilt`。宽到窄投影缓存仍有效，但只有“先有宽缓存再跑窄特征”时才省时。
      - 报告层修订：`shared_feature_set_delta` 的 adopt_readiness 目标 trader 解析已修正为按全部有效 trader 展开，避免误报 `not_paired_control_candidate`。
      - 2026-05-14 加速修订：后续 LGBM shared_dataset_build 缓存从“只按 paired_control_run_id 复用”升级为“内容寻址全局缓存 + 旧批次目录兼容读取”。人话：v10/v11 只要走同一训练集构建链路，第一次新增宽特征仍要构建，之后它自己和更窄版本可跨实验复用；不需要每个版本重新开发一套加速。
      - 2026-05-17 状态修订：上述 v9 失败结论只说明“单独把两个结构字段作为 v6 的全体共享增量”不适合直接采用；后续 v10/v11/v11.1 已结合市场热度、energy profile 与 trader-specific scope 完成正式晋级。当前正式口径以 README / `PROJECT_CONTRACTS.md` / `stock_selection_features_v11_1_energy_profile_trader_specific` 为准。

### 15.2 这个新能力现在怎么利用

推荐先按“共享 research-only 数据服务”来用，而不是直接接管仓位或交易动作。

已完成的第一批推荐消费者：

- `TradingPlan diagnostics`
  - 用途：解释“为什么这只票更像高质量回踩”“为什么这只票风险更高、应观察或回避”。
  - 直接收益：先提升计划解释力和人工复核效率，不改真钱行为，风险最低。
  - 当前状态：已完成接线。

- `style_fit / stock_selection` 候选增强
  - 用途：给选股补充“结构更顺不顺、风险更大不大”的连续证据。
  - 直接收益：帮助现有选股模型更懂结构，而不是只看原始分数。
  - 当前状态：已完成接线；当前做法是 research-only 挂到 `style_fit shadow top_candidates`，并在 `StockSelectionInfoPage` 展示候选级结构解释。

- `ICIR / 选股质量分析`
  - 用途：检验“高结构分数股票”是否真的有更好的未来收益、回撤、胜率分层。
  - 直接收益：它能回答“这套新数据到底有没有信息含量”，相当于给新能力做体检。
  - 当前状态：已完成接线。

### 15.2A 下一优先：style_fit / stock_selection research-only 加深利用

推荐把 `pullback_quality / distribution_risk_score` 的下一步优先消费者，放在 `style_fit / stock_selection`。

为什么优先它：

- 它离“选到更好的票”最近，比纯解释页和纯验证页更接近业务收益。
- 当前代码已经有真实挂点，不需要新开第二套链路：
  - `style_fit_shadow_report_last.json.per_trader[*].top_candidates[*]`
  - 已能挂接 `structure_intent_pullback_quality / structure_intent_distribution_risk_score`
  - 已能写出候选级 reason code，例如：
    - `structure_intent_available`
    - `structure_pullback_quality_high`
    - `structure_distribution_risk_high`
- 当前边界也已经足够清楚：
  - `formal_use_allowed=false`
  - 只允许 research-only 候选增强与候选解释，禁止静默改正式主分、正式排序或 adopt。

架构设计师视角：

- 当前结构：
  - `style_fit shadow` 已是监督式风格影子证据层；
  - `structure_intent` 已能把高质量回踩/派发风险等单票结构证据挂到 `top_candidates[*]`；
  - `StockSelectionInfoPage` 已能同时展示风格贴合和结构解释。
- 目标结构：
  - 不改变正式 `style_fit` 主分；
  - 只增强 research-only 候选层，让人和后续研究更快看出：
    - 哪些候选是“风格贴合 + 高质量回踩”；
    - 哪些候选是“风格贴合，但派发风险偏高”。
- 迁移动线：
  1. 保持当前 `style_fit shadow` 监督式主干不变；
  2. 在 research-only 候选输出层，继续加深结构证据读法与 reason code 归因；
  3. 先用 `ICIR` 继续验证这类候选增强是否真有信息含量；
  4. 若证据长期稳定，再讨论是否值得正式候选化，但不是当前阶段。

技术军师视角：

- 支持点：
  - 离业务收益最近；
  - 现有实现已经具备最小复用基础；
  - 输入范围天然是“正式候选池”，不必先扩全市场消费者。
- 反对点：
  - 当前不应直接把 `pullback_quality / distribution_risk_score` 混成正式 `style_fit` 主分或 selector adopt 依据；
  - 当前也不建议额外新增复杂中间层，只做 research-only 候选增强即可。
- 最省心替代方案：
  - 保持现状，只展示不深挖；
  - 代价是高置信结构数据停留在“会看”，难转成更贴近选股质量的证据闭环。

代码执行者视角：当前已存在的最小链路

- 生产者：
  - `zservices/preflight/style_fit_shadow_report_service.py`
- 输入：
  - 正式 `stock_selection_history` 快照
  - `style_fit shadow` 监督式模型与标定信息
  - `runtime_data/tmp/structure_intent_report_last.json` 最新窗口单票结构证据
- 产物位置：
  - `runtime_data/tmp/style_fit_shadow_report_last.json`
- 当前消费者：
  - `StockSelectionInfoPage`
- 当前失败回退：
  - 缺正式快照、缺监督式 shadow、缺结构意图时，只降级为缺证据；
  - 固定 `formal_use_allowed=false`；
  - 不改正式排序、不改真钱行为。

当前最推荐的 research-only 加深利用方式：

- 候选级组合读法：
  - `style_fit_score_0_1` 高 + `pullback_quality` 高：
    - 倾向解释为“这只票既像这个 trader 的风格，也更像健康回踩后的可持续机会”。
  - `style_fit_score_0_1` 高 + `distribution_risk_score` 高：
    - 倾向解释为“风格上看似贴合，但结构上可能在高位派发，需要提高警惕”。
- 候选级信号形式：
  - 优先继续走 `structure_intent_candidate_readout`、reason code 和候选解释，不先发明第二套总分。
  - `structure_intent_candidate_readout` 当前只允许表达四类 research-only 候选读法：
    - `pullback_confirmed`
    - `distribution_risk_warning`
    - `mixed_structure`
    - `insufficient_structure_evidence`
- 候选级研究目标：
  - 不是直接替代 `style_fit`，而是回答：
    - “哪些 style_fit 高分候选，在结构上更值得信？”
    - “哪些 style_fit 高分候选，其实是结构风险票？”

验收方式（必须可执行）：

- 目标：
  - 看 `style_fit` 候选层是否因为这两个高置信结构字段，产生更有区分度的候选解释和后续研究样本。
- 为什么对赚钱有用：
  - 它更接近“选谁进后续计划”这一步，而不是停留在事后解释。
- 建议验收指标：
  - 候选层：
    - `style_fit` 高分候选中，命中 `structure_pullback_quality_high` 的占比；
    - `style_fit` 高分候选中，命中 `structure_distribution_risk_high` 的占比；
  - ICIR 侧：
    - “高风格贴合 + 高质量回踩”候选组，是否比普通高风格贴合候选组有更好未来收益/胜率分层；
    - “高风格贴合 + 高派发风险”候选组，是否显著更差或更不稳。
- 通过标准：
  - 这两个结构证据能稳定帮助区分更优和更差的候选群体。
- 失败标准：
  - 增加了很多解释，但候选层未来表现没有更清楚分层；
  - 或强依赖少量偶然样本，跨窗口不稳定。

停止条件：

- 如果 `pullback_quality / distribution_risk_score` 在候选层长期不能帮助区分更优/更差候选；
- 如果候选增强只能制造更复杂的解释，而没有带来更清楚的 ICIR 分层；
- 如果后续实现不得不新增复杂流程、第二套候选总分或越过正式边界，当前方案就应暂停。

下一优先：

- `RebalanceScheduler shadow`
  - 用途：只在研究态判断“好结构是否该更快推进、风险结构是否该更慢推进”。
  - 直接收益：它更像节奏研究，不直接改正式仓位上限。
  - 当前状态：未接线。

远期候选：

- `RL training / observation`
  - 用途：只作为低维候选输入评估，不直接替换现有 `raw facts`。
  - 原因：RL 输入一旦接错，会把低质量研究字段混进训练，代价太高。

当前推荐的自动工作方式：

- 不做自动训练。
- 先做自动刷新。
- 推荐挂点：正式 `stock_selection` canonical 4-trader 快照成功后，best-effort 自动刷新 `structure_intent_report_last / manifest_last`。
- 若当天只是 partial snapshot，则跳过 latest 刷新，只保留已有完整 latest。

当前推荐的 UI 展示方式：

- 展示格式固定为：`中文名（英文字段名）`。
- 紧跟一行人话解释，说明这个字段到底在回答什么问题。
- 例如：
  - `高质量回踩（pullback_quality）`
  - `派发风险（distribution_risk_score）`
  - `结构置信度（label_confidence）`

### 15.2B 远期工作项：TradingPolicy 高置信市场事实增强

当前状态：

- 未启动。
- 当前只允许作为后续增强方案的评估工作项，不允许直接进入正式仓位控制。
- 本工作项不属于 `fix-learn-1` 结构标签正式接线；它只是记录 TradingPolicy 远期增强时必须遵守的数据准入和验证依据。

想做什么：

- 为 `TradingPolicy` 增加一批高置信市场事实输入候选。
- 这些字段必须原始、稳定、可回放、覆盖全面、可持续自动更新，并且能解释到仓位纪律。

为什么要做：

- `TradingPolicy` 当前负责账户级纪律，后续如果只靠固定阈值，可能无法充分识别系统性弱市、指数虚强、高波动风险和量能不足。
- 高置信市场事实有机会让现金比例、买入预算、总仓位上限和高仓位买入分数阶梯更贴近真实市场风险。

候选字段清单必须包含的说明：

- 字段名和中文含义。
- 原始数据源。
- 覆盖范围：哪些指数、哪些股票池、哪些交易日。
- 自动更新方式：由哪个既有日更链路生成，latest 指针或快照在哪里。
- 历史回放方式：给定 `as_of_date` 如何复算。
- 缺失处理：缺数据时如何保守回退，是否标记 `stale`。
- 业务映射：字段或字段组合影响 `TradingPolicy` 哪个能力。
- 禁用理由：若字段来自低置信语义标签、不可回放或无法解释，必须明确排除。

字段组合要回答的问题：

- 市场是否进入系统性弱市，是否应降低总仓位上限。
- 指数是否虚强，是否应限制买入预算。
- 波动是否异常放大，是否应提高高仓位买入分数门槛。
- 成交额是否不足，是否应避免追涨扩大仓位。
- 市场是否从极弱状态修复，是否允许从保守纪律恢复到正常纪律。

实施顺序：

1. 数据源盘点：确认现有项目是否已经稳定产出这些原始市场事实。
2. 字段可用性报告：统计覆盖率、缺失率、更新延迟、可回放性。
3. shadow 规则草案：只写出 TradingPolicy 会如何参考这些事实，不改正式订单。
4. 离线对比：比较原 TradingPolicy 与 shadow TradingPolicy 的回撤、收益回撤比、交易次数、空仓错失收益。
5. 小范围正式接线评审：只有 shadow 证据稳定时才允许讨论正式接线。

验收指标：

- 数据层：
  - 覆盖率高；
  - 缺失率低；
  - 可按历史日期重放；
  - 自动更新可持续；
  - 缺失时保守回退明确。
- 业务层：
  - 极弱市场错误加仓减少；
  - 最大回撤下降；
  - 收益回撤比改善；
  - 交易次数不过度增加；
  - 空仓错失收益不能明显恶化。

停止条件：

- 字段依赖低置信语义标签。
- 字段无法稳定自动更新。
- 字段历史覆盖不完整且无法解释缺失。
- 字段无法按历史日期重放。
- shadow 对比不能证明对回撤或错误加仓有帮助。
- 为接入这些字段需要重建第二套 TradingPolicy 主链。

2026-05-14 当前项目调研结论：

- 已有可复用事实层：
  - `zservices/market_env/market_index_risk_facts_service.py`
  - 当前职责：输出多指数市场价格风险 facts-only 事实，不改变交易行为。
  - 当前默认指数：`399006.SZ` 创业板指、`000300.SH` 沪深300、`000001.SH` 上证指数。
  - 当前已支持字段：`ret_3d / ret_10d / ret_20d / ret_30d / ret_60d`、`ma60_gap`、三档风险 floor、四档 `strong / normal / short_risk / extreme_risk` 只读事实。
- 当前本地数据覆盖：
  - 指数日线目录：`trad_data/unified/raw/index/daily`
  - `000001.SH`：844 行，覆盖 `2022-11-16` 到 `2026-05-13`
  - `000300.SH`：845 行，覆盖 `2022-11-16` 到 `2026-05-13`
  - `399006.SZ`：845 行，覆盖 `2022-11-16` 到 `2026-05-13`
  - `000905.SH`：845 行，覆盖 `2022-11-16` 到 `2026-05-13`
  - `000852.SH`：844 行，覆盖 `2022-11-16` 到 `2026-05-13`
  - 股票日线快照目录：`trad_data/unified/raw/stock/stock_daily/daily`
  - 股票日线快照：843 个交易日文件，最新 `20260513_stock_daily.csv`，约 5493 只股票，`close / amount` 当前完整。
- 当前不足：
  - `runtime_data/market_breadth_daily_history` 最新只到 `2026-05-08`，晚于指数和股票日线最新日期 `2026-05-13`。
  - 因此广度事实可作为候选，但在自动刷新恢复和覆盖率证明前，不应作为第一批 TradingPolicy shadow 主输入。
  - 2026-05-14 追查结论：
    - 不是业务上不应该有数据。
    - 不是 stock_daily 数据源问题：`2026-05-11 / 2026-05-12 / 2026-05-13` 的 stock_daily 均存在且可生成广度。
    - 不是广度生成逻辑问题：`tools/diagnostics/build_market_breadth_daily.py --as-of-date 2026-05-13 --no-write` 可成功生成 `status=ready`，`breadth≈0.5853`，`symbol_count=5493`。
    - 不是交易日历问题：`tools/diagnostics/backfill_market_breadth_daily_history.py --start-day 20260509 --end-day 20260513 --no-write` 能识别 3 个开市日，并全部生成 `ready`。
    - 根因判断：当前更像“更新机制 / 调度接线问题”，即 market breadth 有手工工具和回填工具，但没有稳定挂到每日正式数据更新链；5 月 8 日后的缺口不是数据不可得，而是没有持续自动刷新。
    - 风险：若直接把当前广度接入 TradingPolicy，会出现“事实本身可靠，但 latest 过期”的行为风险。
    - 处理建议：先补自动刷新或在 TradingPolicy shadow 前强制做 freshness 检查；未恢复日更前，广度只做候选，不做第一批硬依赖。
    - 2026-05-14 实施进展：已选择最小接线方案，复用每日工作流 `MARKET_ENV_TRAINING` 的 `facts_refresh_only` 节点，在 `market_env_daily_facts` 刷新成功后 best-effort 刷新 `market_breadth_daily_last/history`；不新增任务类型、不新增第二套调度链，刷新失败只写 task metadata，不阻断主链、不清空上一版可用产物。
    - 2026-05-14 回填进展：已真实回填 `20260509~20260513`，其中开市日 `2026-05-11 / 2026-05-12 / 2026-05-13` 全部 `ready`；`runtime_data/market_breadth_daily_last.json` 已指向 `source_trade_date=2026-05-13`，`breadth≈0.5853`，`symbol_count=5493`，`no_behavior_change=true`。
- 当前 TradingPolicy 已有接入口：
  - `TradingPolicy` 已通过 `market_regime_evidence.position_cap_4_state_read` 消费四档市场事实，并映射为 `risk_level`：
    - `strong / normal` -> `low`
    - `short_risk` -> `medium`
    - `extreme_risk` -> `high`
  - 这说明后续增强不需要新造第二套主链，应沿用 `market_regime_evidence` 或其 facts-only 扩展。
- 当前最适合第一批评估的字段：
  - 第一优先：多指数收益 `ret_3d / ret_10d / ret_20d / ret_30d / ret_60d`
  - 第一优先：多指数 `ma60_gap`
  - 第二优先：多指数 `20/60` 日回撤，可直接由现有指数 `close/high` 历史复算。
  - 第二优先：多指数 `20/60` 日波动率，可直接由现有指数 `pct_chg` 历史复算。
  - 第二优先：指数成交额 `amount` 的 `20/60` 日分位和变化率，可直接由现有指数 `amount` 复算。
  - 暂缓：全市场广度、正式股票池广度，等日更与 latest 覆盖恢复后再纳入。
- 当前推荐实施判断：
  - 可以推进“字段清单 + 覆盖率报告 + shadow 规则草案”。
  - 不建议立即正式接线。
  - 不建议把广度字段作为第一批硬依赖。
  - 不建议引入 MarketEnv 低置信语义输出。

第一批 shadow 字段与业务能力映射：

- `multi_index_ret_3d / 10d / 20d / 30d / 60d`
  - 数据源：`market_index_risk_facts_service` 已有。
  - 覆盖判断：当前覆盖充足。
  - 提升能力：识别系统性弱市和恢复期。
  - 使用方式：用于调节 `target_cash_ratio`、`max_daily_turnover_buy`、`max_gross_exposure_by_risk` 的 shadow 建议。
- `multi_index_ma60_gap`
  - 数据源：`market_index_risk_facts_service` 已有。
  - 覆盖判断：当前覆盖充足。
  - 提升能力：判断市场是否处于中期趋势上方或下方。
  - 使用方式：与收益组合判断 `strong / normal / short_risk / extreme_risk` 的稳定性，不单独做硬开关。
- `multi_index_drawdown_20d / 60d`
  - 数据源：现有指数日线可复算，已在 `market_index_risk_facts_service.py` 显式输出 `index_facts.*.drawdowns.drawdown_20d / drawdown_60d` 与 `multi_index_read.avg_drawdowns`。
  - 覆盖判断：数据具备；缺少足够 20/60 日历史时字段为 `null`，不改变四档 bucket 行为。
  - 提升能力：识别“指数还没大跌但已明显回撤”的风险。
  - 使用方式：只在多指数共振回撤时建议提高现金比例或限制买入预算。
- `multi_index_volatility_20d / 60d`
  - 数据源：现有指数收盘价可复算，已在 `market_index_risk_facts_service.py` 显式输出 `index_facts.*.volatility.volatility_20d / volatility_60d` 与 `multi_index_read.avg_volatility`。
  - 覆盖判断：数据具备；口径为窗口内收盘到收盘日收益的实现波动，只读事实，不直接清仓。
  - 提升能力：识别高波动风险期。
  - 使用方式：用于限制扩仓速度，不用于直接清仓。
- `index_amount_percentile_20d / 60d`
  - 数据源：现有指数 `amount` 可复算，已在 `market_index_risk_facts_service.py` 显式输出 `index_facts.*.amount.amount_percentile_20d / amount_percentile_60d` 与 `multi_index_read.avg_amount_percentiles`。
  - 覆盖判断：数据具备；不同指数成交额绝对值不直接横比，只用各指数自身历史分位，降低口径差异风险。
  - 提升能力：识别无量反弹或放量恢复。
  - 使用方式：只作为辅助证据，不作为第一批硬条件。

当前第一批不采用字段：

- MarketEnv 五轴语义输出：
  - 原因：低置信，不适合账户级仓位纪律。
- `strong / normal / short_risk / extreme_risk` 字符串本身：
  - 原因：它是读法，不是原始事实；可以展示和诊断，但正式 shadow 必须保留原始收益、回撤、波动等明细。
- 结构意图单票字段：
  - 原因：它解释个股结构，不是账户级市场风险事实。
- 广度字段：
  - 原因：自动刷新刚接入，需先观察 latest/history 是否连续更新，再纳入 TradingPolicy shadow；短期仍不做正式硬依赖。

本工作项下一步最小闭环：

1. 在现有 `market_index_risk_facts_service.py` 上扩展 facts-only 字段，不新建第二套市场事实服务。（2026-05-14 已完成代码与单测，仍需看覆盖率报告）
2. 生成只读覆盖率报告，确认字段覆盖、缺失、最新日期和可回放。（2026-05-14 已完成 no-write 统计，结论见下）
3. 生成 TradingPolicy shadow 建议，不改正式 `apply_trading_policy` 行为。
4. 用现有离线对比能力评估是否减少回撤和极弱市场错误加仓。
5. 若无收益或风险改善，停止，不进入正式接线。

2026-05-14 覆盖率报告结论：

- 统计口径：
  - 数据窗口：`2022-11-16` 到 `2026-05-13`。
  - 交易日数：`844`。
  - 指数范围：`399006.SZ` 创业板指、`000300.SH` 沪深300、`000001.SH` 上证指数。
  - 执行方式：Docker 内 no-write 逐交易日调用 `build_market_index_risk_facts`，不写产物、不改变交易行为。
- 指数 facts 覆盖：
  - `ret_3d`：`842/844`，覆盖率约 `99.76%`，缺失只来自最早 2 天窗口不足。
  - `ret_10d`：`835/844`，覆盖率约 `98.93%`，缺失只来自最早 9 天窗口不足。
  - `ret_20d / drawdown_20d / amount_percentile_20d`：`825/844`，覆盖率约 `97.75%`，缺失只来自最早 19 天窗口不足。
  - `volatility_20d`：`824/844`，覆盖率约 `97.63%`，因波动率需要 21 个收盘点，比 20 日字段多缺 1 天。
  - `ret_30d`：`815/844`，覆盖率约 `96.56%`，缺失只来自最早 29 天窗口不足。
  - `ret_60d / ma60_gap / drawdown_60d / amount_percentile_60d`：`785/844`，覆盖率约 `93.01%`，缺失只来自最早 59 天窗口不足。
  - `volatility_60d`：`784/844`，覆盖率约 `92.89%`，因波动率需要 61 个收盘点，比 60 日字段多缺 1 天。
  - 三个指数覆盖率一致，最新有效日均到 `2026-05-13`，未发现中间断档。
- 最新样本：
  - `as_of_date=2026-05-14`，`status=ready`，`bucket_4_state=strong`。
  - `avg_drawdowns.drawdown_20d=0.0`，`avg_drawdowns.drawdown_60d=0.0`。
  - `avg_volatility.volatility_20d≈0.0091`，`avg_volatility.volatility_60d≈0.0128`。
  - `avg_amount_percentiles.amount_percentile_20d=0.90`，`amount_percentile_60d≈0.9667`。
- market breadth 覆盖：
  - 近期开市窗口 `2026-05-06` 到 `2026-05-13` 共 `6` 个交易日，history 已覆盖 `6/6`。
  - `runtime_data/market_breadth_daily_last.json`：`status=ready`，`source_trade_date=2026-05-13`，`breadth≈0.5853`，`symbol_count=5493`。
- 结论：
  - 新增指数回撤、波动、成交额分位字段自身可回放、覆盖连续、可信度高，适合作为下一步 TradingPolicy shadow 输入候选。
  - 早期缺失是滚动窗口自然不足，不是数据质量问题。
  - 广度 latest/history 已补齐近期缺口，但建议先观察下一次每日 workflow 是否能自动延续，再作为 TradingPolicy shadow 的辅助字段。

2026-05-14 TradingPolicy shadow 建议草案与实现进展：

- 接入位置：
  - 复用 `zservices/trading/trading_policy_service.py::derive_policy_params` 的 diagnostics 输出。
  - 新增字段：`diagnostics.trading_policy.market_fact_shadow_advice`。
  - 不修改 `TradingPolicyParams`，不参与真实预算、换手、入场阈值、目标仓位计算。
- 输入来源：
  - 只读 `market_regime_evidence.multi_index_readonly_state`。
  - 只消费 `market_index_risk_facts` 已有/新增的原始聚合事实：`avg_returns`、`avg_drawdowns`、`avg_volatility`、`avg_amount_percentiles`。
  - 不消费 MarketEnv 五轴语义标签、低置信 `risk_level / trend_direction / volatility_state / probability_distribution / confidence`。
- shadow 输出：
  - `advice_level`：`neutral_shadow / recovery_support_shadow / watch_shadow / caution_shadow / risk_reduce_shadow`。
  - `risk_score` 与 `risk_reasons`：解释为什么建议观察、谨慎或减风险。
  - `shadow_suggestions`：只读建议值，包括 `target_cash_ratio_shadow`、`max_daily_turnover_buy_shadow`、`max_gross_exposure_shadow`、`entry_delta_score_add_shadow`。
  - 固定 `used_for_behavior=false`、`no_behavior_change=true`。
- 当前启发式规则：
  - 多指数 `ret_3d<=0 且 ret_10d<=-2%`：短期走弱，风险加分。
  - 多指数 `ret_20d<=-3% 或 ret_60d<=-5%`：中期走弱，风险加分。
  - 多指数 `drawdown_20d<=-5% 或 drawdown_60d<=-8%`：回撤压力，风险加分。
  - 多指数 `volatility_20d>=1.8% 或 volatility_60d>=2.0%`：高波动，风险加分。
  - 多指数 `amount_percentile_20d<=25% 且 ret_20d<=0`：无量弱势，风险加分。
  - 多指数 `ret_20d>=3% 且 drawdown_20d>=-2% 且 amount_percentile_20d>=60%`：恢复支持，只读记录，不自动加仓。
- 行为边界：
  - 禁止用于订单、仓位、RL observation、selector registry。
  - 正式接线前必须用离线对比证明减少最大回撤或弱市错误加仓，且不能造成不可接受收益损失。
  - 若 shadow 不能改善 `max_drawdown / return_drawdown_ratio / wrong_add_in_weak_market_count`，停止，不进入正式行为。

2026-05-14 TradingPolicy 对比 smoke 耗时与卡点：

- 执行方式：
  - 容器：`scheduler_iofast`。
  - 命令口径：Docker 内 no-write 调用现有 `generate_trading_policy_tuning_report`。
  - 窗口：`window_end=2026-04-03`，`window_start=2025-12-31`，`horizon=60`。
  - 候选：`2` 路最小候选，用于观察回测 I/O 和执行耗时；这一步是测速 smoke，不是最终 market_fact_shadow 正式对比报告。
- 结果：
  - 总耗时：约 `11.8` 秒。
  - universe：原始 `130`，过滤后 `121`。
  - 两路候选均 `ok`。
  - 回测引擎单路耗时约 `1.8~2.8` 秒，其余时间主要是初始化、读计划、过滤 universe、重复加载股票日线和日志输出。
- 观察到的卡点：
  - `local_loader` 对同一窗口、同一 universe 在每个候选里重复加载 `stock_daily`。
  - debug 日志非常多，放大前台输出成本，但不是业务计算瓶颈。
  - 当前 `2` 路候选约 `12` 秒，说明近 `12` 个窗口如果仍是双路，大致可控；若跑 27 候选网格，重复 I/O 会快速放大。
- 加速判断：
  - 最低风险加速是继续用 `scheduler_iofast`、限制为 `baseline vs shadow` 两路、开启窗口级 resume。
  - 中等风险加速是给最终 shadow compare 增加窗口内 OHLCV 内存缓存，让 baseline/shadow 共用同一批价格数据；需要小心不改变回测语义。
  - 暂不建议多进程并行全量跑，避免把慢盘 I/O 打满。

2026-05-14 TradingPolicy market_fact_shadow 真正 baseline 对比 smoke：

- 执行方式：
  - 容器：`scheduler_iofast`。
  - 写盘：`write=false`，不写正式 SSOT，不改变交易行为。
  - 窗口：`2025-12-31` 到 `2026-04-03`，`60` 个交易日。
  - universe：原始 `130`，过滤后 `121`，过滤 `9`。
  - 对比：同一窗口、同一 pre-policy signals、同一价格数据、同一成本模型；只比较 `baseline TradingPolicy` 与“应用 `market_fact_shadow_advice` 建议后的 shadow TradingPolicy”。
- 耗时：
  - 总耗时：约 `11.8` 秒。
  - 准备阶段：列日目录约 `4.77` 秒，读计划约 `0.44` 秒，过滤 universe 约 `1.64` 秒，生成 market facts 约 `0.44` 秒。
  - 回测阶段：baseline 约 `2.54` 秒，shadow 约 `1.86` 秒。
  - 卡点仍是初始化 / 列目录 / 重复加载日线 / 日志输出，不是核心策略计算。
- baseline：
  - `total_return≈-1.95%`
  - `max_drawdown≈-17.54%`
  - `volatility≈2.29%`
  - `trade_count=106`
  - `turnover≈323234.62`
- shadow：
  - `total_return≈-1.41%`
  - `max_drawdown≈-17.08%`
  - `volatility≈2.28%`
  - `trade_count=104`
  - `turnover≈318649.29`
  - `shadow_days_ready=48`
  - `shadow_days_applied=14`
  - 动作次数：提高现金 `2` 天、降低买入预算 `2` 天、限制总仓位 `2` 天、提高高仓位买入门槛 `14` 天。
- 差异：
  - `total_return` 改善约 `+0.54` 个百分点。
  - `max_drawdown` 改善约 `+0.46` 个百分点（回撤绝对值变小）。
  - `volatility` 小幅下降约 `0.013` 个百分点。
  - 换手和交易次数略降。
- 结论边界：
  - 这是 `1` 个窗口 smoke，只能说明链路能跑、指标能对齐、该窗口 shadow 方向没有明显负面效果。
  - 不能据此宣布正式有效，下一步至少需要 `3` 窗口 pilot，再看 `12` 窗口近窗证据。
  - 若多窗口中收益改善只来自个别窗口，或回撤改善不稳定，不得推进正式接线。

这一步是不是“为 TradingPolicy 增加新字段”：

- 是，但第一阶段不是直接改正式 `TradingPolicy` 行为。
- 准确说法是：先为 TradingPolicy 增加“可审计的市场事实输入候选 + shadow 建议”，证明有效后再考虑正式行为接线。
- 第一阶段产物应包括：
  - 高置信市场事实字段；
  - 字段覆盖率 / 新鲜度报告；
  - TradingPolicy shadow 建议；
  - 离线对比报告。

预计提升的业务能力：

- 系统性弱市识别能力：
  - 通过多指数收益、回撤、波动共振识别弱市，不只看单一创业板口径。
  - 目标：减少弱市中继续扩大买入预算或推高总仓位的错误。
- 指数虚强识别能力：
  - 后续在广度恢复后，用“指数上涨 + 多数股票未同步上涨”的事实识别虚强。
  - 目标：避免指数表面强、实际赚钱效应弱时误加仓。
- 高波动风险识别能力：
  - 用 `20/60` 日波动率、连续下跌和回撤事实约束扩仓速度。
  - 目标：降低大波动环境下单日和阶段性回撤。
- 仓位纪律恢复能力：
  - 市场事实改善后，允许从保守纪律逐步恢复正常，而不是长期过度保守。
  - 目标：降低“风险过去后仍然不敢买”的机会成本。
- TradingPolicy 可解释能力：
  - 每次现金比例、买入预算、总仓位上限和高仓位分数门槛变化，都能解释到原始市场事实。
  - 目标：减少黑箱调参和经验拍脑袋。

理论提升预期：

- 这些比例是“shadow 前理论目标”，不是收益承诺。
- 极弱市场错误加仓次数：目标相对减少 `10%~25%`。
- 最大回撤：目标相对下降 `3%~8%`。
- 收益回撤比：目标相对改善 `3%~10%`。
- 买入预算使用效率：目标相对改善 `5%~15%`，主要体现为弱市少买、修复期逐步恢复。
- 年化收益：不设硬承诺；合理预期是“不明显牺牲收益的前提下降低回撤”，若离线对比出现收益明显下降且回撤改善不充分，则停止。

验收时必须看的指标：

- `wrong_expansion_in_weak_market_count`：弱市错误扩仓次数。
- `max_drawdown`：最大回撤。
- `return_drawdown_ratio`：收益回撤比。
- `buy_turnover_in_risk_state`：风险状态下买入换手。
- `missed_rebound_cost`：修复期过度保守导致的错失收益。
- `order_count / turnover`：不能为了少犯错导致交易次数异常增加。

### 15.2C `fix-learn-1` 新字段能力当前有用性评估

当前已落地的新字段：

- `structure_pullback_quality`
- `structure_distribution_risk_score`
- `structure_intent_candidate_readout`
- `path_stat_confidence`
- `path_stat_confidence_bucket`

本地实测证据：

- `runtime_data/tmp/structure_intent_research_readout_last.json`
  - 状态：`ready`
  - 结论：`worth_lgbm_stock_selection_research_candidate`
  - 明确边界：不得读作 selector adopt、正式 LGBM 已启用、交易信号、仓位输入。
- `pullback_quality`
  - 高分桶样本数：114
  - 低分桶样本数：116
  - 高分桶平均未来收益：约 `9.85%`
  - 低分桶平均未来收益：约 `4.91%`
  - 高低分桶收益差：约 `+4.93%`
  - 方向稳定窗口：`7/7`
  - `path_stat_confidence=1.0 / high`
  - 当前判断：有用，优先继续作为 `style_fit / stock_selection` research-only 候选增强字段。
- `distribution_risk_score`
  - 高分桶样本数：114
  - 低分桶样本数：116
  - 高分桶平均未来收益：约 `7.32%`
  - 低分桶平均未来收益：约 `10.26%`
  - 高低分桶收益差：约 `-2.94%`
  - 方向稳定窗口：`6/7`
  - `path_stat_confidence≈0.94 / high`
  - 当前判断：有用，适合作为风险提醒和候选解释字段，但不应单独做正式排除规则。
- `startup_strength`
  - 高低分桶收益差：约 `+0.75%`
  - `path_stat_confidence≈0.83 / high`
  - 当前判断：有一定信息量，但弱于 `pullback_quality`，暂不作为下一优先。
- `breakdown_risk_score`
  - `path_stat_confidence≈0.77 / medium`
  - 当前判断：未通过，暂不推进。

当前候选层效果：

- `runtime_data/tmp/style_fit_shadow_report_last.json`
  - 状态：`ok`
  - 最新日期：`2026-05-13`
  - 4/4 trader 已有 supervised style_fit 读板。
- 当前候选读法：
  - 候选数：40
  - `pullback_confirmed`：2
  - `mixed_structure`：2
  - `distribution_risk_warning`：0
  - `insufficient_structure_evidence`：36
- 业务判断：
  - 结构意图字段不是“全覆盖字段”，而是“少量高置信候选解释字段”。
  - 当前对 `style_fit / stock_selection` 的价值在于识别少数更值得深挖的候选，而不是替代正式排序。
  - 这类字段如果进入 LGBM v9 research-only 候选，需要先补历史覆盖，避免默认候选池覆盖导致训练样本大面积缺值。

推荐结论：

- `pullback_quality`：继续推进 research-only 候选增强和 LGBM v9 paired-control。
- `distribution_risk_score`：继续推进风险解释和 paired-control，但禁止单字段硬排除。
- `startup_strength`：保留观察，不作为下一优先。
- `breakdown_risk_score`：暂停推进。
- 所有结构意图字段：不得无边界进入 `TradingPolicy / PositionSizing / 订单 / RL serving` 正式行为；若未来进入业务主线，必须限制在“已持仓的续航 / 止盈节奏”这一窄边界，并先由隔离历史分析证明正向。

### 15.5 补充结论：v3.2 下一阶段的推荐收口

这一步基于后续补齐的隔离研究链路：

- `2024-01-02` 至 `2026-05-15` 的 research account 快照；
- 隔离 formal plan root；
- `raw trader layer vs formal downstream layer` 的跨年只读对照；
- 正式 `4` 档市场环境分桶：
  - `strong`
  - `normal`
  - `short_risk`
  - `extreme_risk`

得到的补充业务判断：

- `downstream` 不是“全面压缩过头”。
- `normal` 是最稳定的有限放权档。
- `strong` 跨年份分歧明显，不能直接读作“强市就该更激进”。
- `short_risk / extreme_risk` 默认继续保守更合理。

对 4 个结构字段的推进优先级进一步收口为：

- `pullback_quality`
  - 最适合作为“已持仓是否仍像高质量续航”的主证据。
- `distribution_risk_score`
  - 最适合作为“是否存在派发走弱风险”的反向约束。
- `startup_strength`
  - 更偏买点/转强解释，不是当前 `v3.2` 主线优先消费者。
- `breakdown_risk_score`
  - 当前证据仍弱，不进入下一阶段正式行为。

因此，`v3.2` 下一阶段推荐定义为：

- 只在 `normal` 档研究 downstream 放松；
- 只影响：
  - `持仓续航`
  - `止盈节奏`
- 不影响：
  - 新开仓
  - 自动加仓
  - 仓位上限
  - `PositionSizing`
  - `RL target position`

推荐的 `normal-only` 候选条件：

- `bucket_4_state == normal`
- `pullback_quality >= 0.45`
- `distribution_risk_score <= 0.30`
- `breadth >= 0.70`

推荐的正式业务语义：

- 只允许减弱“过早止盈 / 过早减仓”；
- 不得覆盖显式 `sell`、`stop_loss_policy`、`risk_hard_limits`、`exit_policy`；
- 不得放大买入、不得提高仓位上限、不得演变成 `4` 档参数切换器。

当前推荐推进顺序：

1. 先把 `normal-only` 收敛成可执行规则。
2. 先看 `TradingPlan diagnostics` 的触发频率、收益分布、回撤分布。
3. 证据稳定后，再决定是否从方案推进到正式代码。

### 15.6 TradingPolicy 高置信市场事实 shadow 的 3 窗口 pilot 结果

这一步是对前面 `1` 窗口 smoke 的扩展验证，仍然满足以下边界：

- 只读对比，不写正式产物。
- 使用 `scheduler_iofast`。
- 只比较 `baseline TradingPolicy` 与 `market_fact_shadow`。
- 仍然不消费低置信 MarketEnv 语义标签。

执行口径：

- 窗口 `1`：`2026-04-03`，回看 `60` 个交易日，窗口起点 `2025-12-31`。
- 窗口 `2`：`2026-03-27`，回看 `60` 个交易日，窗口起点 `2025-12-24`。
- 窗口 `3`：`2026-03-20`，回看 `60` 个交易日，窗口起点 `2025-12-17`。
- 三个窗口都复用同一套 `plan_root=reports/position_sizing_mode_compare/plans_b`、同一套 pre-policy signals、同一套价格与成本模型。

3 窗口结果摘要：

- 总耗时：`32.805s`。
- 窗口 `1`（`2026-04-03`）：
  - baseline：`total_return=-1.9483%`，`max_drawdown=-17.5381%`，`volatility=2.2908%`，`trade_count=106`，`turnover≈323234.62`
  - shadow：`total_return=-1.4059%`，`max_drawdown=-17.0819%`，`volatility=2.2776%`，`trade_count=104`，`turnover≈318649.29`
  - delta：`return +0.5425pp`，`drawdown +0.4562pp`，`volatility -0.0132pp`
- 窗口 `2`（`2026-03-27`）：
  - baseline：`total_return=4.3586%`，`max_drawdown=-16.2204%`，`volatility=2.4920%`，`trade_count=131`，`turnover≈410654.69`
  - shadow：`total_return=3.0025%`，`max_drawdown=-16.8541%`，`volatility=2.4980%`，`trade_count=134`，`turnover≈420365.89`
  - delta：`return -1.3561pp`，`drawdown -0.6338pp`，`volatility +0.0060pp`
- 窗口 `3`（`2026-03-20`）：
  - baseline：`total_return=6.4126%`，`max_drawdown=-18.4549%`，`volatility=2.8183%`，`trade_count=118`，`turnover≈373551.91`
  - shadow：与 baseline 完全一致
  - delta：`0`

解释与判断：

- 这是 `1` 胜 `1` 负 `1` 平，不是稳定正向。
- `window 1` 说明 shadow 规则在弱市/修复市里有机会减少回撤并少量改善收益。
- `window 2` 说明同样的规则在更强市场里会压掉一部分收益，且最大回撤也变差，当前阈值存在误伤风险。
- `window 3` 说明在某些窗口里，shadow 即使有触发记录，也可能不改变最终回测指标，当前规则对全市场的有效作用还不够一致。
- 结论：当前 `market_fact_shadow` 还不具备正式接线条件，只能继续做研究与分层调优。

当前可执行结论：

- 不正式接入 `TradingPolicy`。
- 不把 shadow 结果升级为硬门禁。
- 下一步如果继续，只应该先分析 `watch_shadow / caution_shadow / recovery_support_shadow` 的分层效果，再决定是否要调整阈值，而不是直接扩大接线面。

这一步对项目的真实帮助：

- 帮我们排除了“1 个窗口偶然有效就正式上线”的风险。
- 帮我们确认了当前规则更像“弱市保护器”，不是“全市场普适增益器”。
- 帮我们知道后续要继续优化的重点，不是再加字段，而是把 shadow 触发条件分层做细，避免在强势窗口牺牲收益。

### 15.7 TradingPolicy 高置信市场事实 shadow 的 20 窗口长期验证与负贡献归因

执行口径：

- 容器：`scheduler_iofast`。
- 写盘：只写临时诊断 `runtime_data/tmp/trading_policy_market_fact_shadow_20w_pilot.json`，不写正式 SSOT，不改变正式交易行为。
- 窗口：近 `20` 个周度窗口，`2025-11-07` 到 `2026-04-03`。
- 每个窗口：回看 `60` 个交易日，比较 `baseline TradingPolicy` 与 `market_fact_shadow`。
- 归因方式：对负贡献窗口额外做 advice level 隔离回测，只分别启用 `watch_shadow / caution_shadow / risk_reduce_shadow`。

长期验证结果：

- 总耗时：`251.242s`。
- 样本：`20` 个窗口。
- 胜负：`win=4`，`loss=12`，`flat=4`。
- 平均收益差：`-1.6508pp`。
- 平均最大回撤差：`+0.1409pp`，即回撤平均略改善，但不足以覆盖收益损失。
- 平均波动差：`-0.0631pp`。
- 平均交易次数变化：`+4.6`。
- 平均换手变化：`+2976.75`。

最差收益窗口：

- `2026-02-27`：收益 `-13.3068pp`，回撤 `+4.6601pp`。
- `2026-02-13`：收益 `-9.7481pp`，回撤 `+1.0410pp`。
- `2026-03-06`：收益 `-5.1146pp`，回撤 `+0.6047pp`。
- `2026-01-09`：收益 `-5.0954pp`，回撤 `-1.3700pp`。
- `2025-11-28`：收益 `-1.8287pp`，回撤 `-0.0596pp`。

最差回撤窗口：

- `2026-01-23`：收益 `+1.3710pp`，回撤 `-1.4259pp`。
- `2026-01-09`：收益 `-5.0954pp`，回撤 `-1.3700pp`。
- `2026-03-27`：收益 `-1.3561pp`，回撤 `-0.6338pp`。
- `2026-01-16`：收益 `-1.2337pp`，回撤 `-0.4426pp`。
- `2025-12-12`：收益 `+0.3133pp`，回撤 `-0.2466pp`。

负贡献归因：

- 全部窗口 advice 出现次数：
  - `neutral_shadow=539`
  - `recovery_support_shadow=304`
  - `watch_shadow=124`
  - `caution_shadow=92`
  - `risk_reduce_shadow=51`
- 真正改变行为的 advice：
  - `watch_shadow=124`
  - `caution_shadow=92`
  - `risk_reduce_shadow=51`
- 行为动作总次数：
  - `raise_high_position_score_threshold_shadow=267`
  - `raise_target_cash_ratio_shadow=143`
  - `reduce_buy_budget_shadow=143`
  - `cap_total_position_shadow=143`

负贡献窗口隔离归因结论：

- `caution_shadow` 是第一优先问题：
  - 在 `12` 个负贡献窗口中隔离启用时，平均收益差 `-2.9318pp`。
  - 收益负贡献窗口 `10/12`。
  - 平均回撤差 `+0.2708pp`，说明它有时能减回撤，但收益损失明显更大。
  - 典型误伤：`2026-02-27` 单独 `caution_shadow` 即造成收益 `-13.3068pp`。
- `risk_reduce_shadow` 是第二优先问题：
  - 在 `12` 个负贡献窗口中隔离启用时，平均收益差 `-1.4708pp`。
  - 收益负贡献窗口 `7/12`。
  - 平均回撤差 `-0.0326pp`，几乎没有稳定降低回撤，且部分窗口加重回撤。
- `watch_shadow` 暂不是主要问题：
  - 隔离启用时，`12/12` 个负贡献窗口指标变化均为 `0`。
  - 人话：当前 `watch_shadow` 虽有触发记录，但单独看没有改变最终回测结果，不是这轮收益误伤的主因。

业务判断：

- 当前 shadow 规则不具备正式接入 `TradingPolicy` 的条件。
- `20` 窗口结果已经触发停止条件：收益明显下降，回撤改善不稳定且不足以补偿收益损失。
- 当前事实证明，问题不是“字段不够多”，而是 `caution_shadow / risk_reduce_shadow` 的触发阈值和动作强度过粗，容易在修复或强势窗口压掉收益。
- 后续若继续，只能作为研究路线做阈值收缩和分层重测，不能接正式仓位、订单、RL、selector。

下一步建议：

- 暂停正式接线。
- 不新增更多字段。
- 优先只改 shadow 规则研究版：
  - 缩窄 `caution_shadow` 触发条件；
  - 降低 `caution_shadow` 的现金/买入预算/总仓位动作强度；
  - 对 `risk_reduce_shadow` 增加更严格的多指数共振确认；
  - 保留 `watch_shadow` 观察，不作为优先优化点。
- 所有调整必须继续用同一 `20` 窗口回测，且至少满足：收益不显著下降、最大回撤稳定改善、换手不异常增加。

### 15.8 TradingPolicy 高置信市场事实 shadow v2 设计与 20 窗口验证

v2 设计目标：

- 解决 v1 的主要问题：`caution_shadow / risk_reduce_shadow` 把高置信市场事实过早、过重地转成减风险行为。
- 不新增字段，不新增训练链，不新建第二套主链。
- 仍然只消费高置信 facts-only 市场事实：多指数收益、回撤、波动、成交额分位。
- 仍然不消费低置信 MarketEnv 五轴语义标签。
- 固定 `used_for_behavior=false / no_behavior_change=true`，只做研究诊断，不改正式计划。

v2 规则变化：

- 新增诊断字段：`diagnostics.trading_policy.market_fact_shadow_advice_v2`。
- `caution` 降级：
  - `caution_shadow_v2_diagnostic` 只记录诊断，不改现金、不改买入预算、不 cap 总仓位、不提高入场门槛。
- `watch` 保持诊断：
  - `watch_shadow_v2_diagnostic` 不改行为。
- `risk_reduce` 收紧：
  - 只有多指数短期、中期、长期走弱，且回撤确认，且波动或缩量压力确认，且不处于修复期时，才允许 `risk_reduce_shadow_v2_action`。
  - v2 行为也只允许轻量降低新增买入预算，不允许提高目标现金、不允许 cap 总仓位、不允许提高入场门槛。
- 修复期否决：
  - 如果 `ret60 > 3%` 且波动不高，或出现恢复支持条件，则禁止减风险，只记录 `recovery_support_shadow_v2`。

v2 20 窗口验证：

- 执行容器：`scheduler_iofast`。
- 临时报告：`runtime_data/tmp/trading_policy_market_fact_shadow_v2_20w_pilot.json`。
- 窗口：同 v1，`2025-11-07` 到 `2026-04-03`，共 `20` 个周度窗口。
- 总耗时：`197.772s`。
- 结果：
  - `flat=20`，`win=0`，`loss=0`。
  - 平均收益差：`0.0pp`。
  - 平均最大回撤差：`0.0pp`。
  - 平均波动差：`0.0pp`。
  - 平均交易次数变化：`0.0`。
  - 平均换手变化：`0.0`。
- advice 分布：
  - `recovery_support_shadow_v2=919`
  - `neutral_shadow_v2=121`
  - `caution_shadow_v2_diagnostic=35`
  - `watch_shadow_v2_diagnostic=35`
  - `risk_reduce_shadow_v2_action=0`
- 行为动作：
  - `applied_by_level={}`。
  - `action_counts={}`。

v2 结论：

- v2 成功解决 v1 的收益拖累问题：从 v1 平均收益 `-1.6508pp` 改为 `0.0pp`。
- 但 v2 在这 `20` 个窗口没有触发任何行为动作，也没有带来回撤改善。
- 因此 v2 只能作为“安全诊断版”保留，不能作为正式 TradingPolicy 行为接线依据。
- 当前最重要的结论不是“v2 已经有效”，而是“v1 过重，v2 安全但保护能力尚未被证明”。

后续建议：

- 不接正式行为。
- 保留 `market_fact_shadow_advice_v2` 诊断，让后续窗口继续积累极端市场样本。
- 若要继续研究行为能力，需要找更长历史或更极端风险窗口验证 `risk_reduce_shadow_v2_action` 是否能在真正极端市场触发并改善回撤。
- 禁止为了让 v2 产生动作而放宽阈值；任何放宽都必须先解释会防止什么真实风险，并用同一 `20` 窗口 + 更长历史窗口复测收益误伤。

### 15.9 V3 前置统计：从“减风险”改为“进攻质量许可”

本节是 V3 设计前的统计判断，不是实现结论。

用户关键提醒：

- 极端弱势后可能继续跌，也可能长期看赚钱。
- 极端弱势持续时间不固定。
- 因此不能只因为市场极端弱，就简单减仓或禁止买入。

数据可用性：

- `reports/position_sizing_mode_compare/plans_b`：
  - 计划日：`642`。
  - 范围：`2023-09-06` 到 `2026-05-08`。
- 周度窗口：
  - 总周五窗口：`126`。
  - 到 `2026-04-03` 前可用周五窗口：`122`。
  - 可做近 `50` 个周度窗口，范围约 `2025-03-21` 到 `2026-04-03`。
- 抽样 universe 覆盖：
  - `2025-03-21`：`110 -> 108`。
  - `2025-06-13`：`119 -> 117`。
  - `2025-08-22`：`104 -> 98`。
  - `2025-11-07`：`108 -> 103`。
  - `2026-01-23`：`96 -> 87`。
  - `2026-04-03`：`130 -> 121`。
- 结论：
  - 50 个周度窗口评估具备数据条件。
  - 但不建议先拿 v2 跑 50 窗口，因为 v2 在 20 窗口内没有行为动作，扩窗大概率只证明“无动作仍无变化”。

更长历史市场事实统计：

- 本次统计口径：
  - 使用全部 `642` 个计划日，不只看 `50` 个周度窗口。
  - 市场事实来自 `market_index_risk_facts_service` 的三指数 facts-only 输出：创业板指、沪深300、上证指数。
  - 未来收益使用三指数后续 `5 / 10 / 20 / 40 / 60` 个交易日平均收益；人话：不是只看短线一天涨跌，而是看不同持有周期下大盘事实有没有方向价值。
- 全样本后续收益基线：
  - 后续 `5` 日平均 `+0.37%`。
  - 后续 `10` 日平均 `+0.72%`。
  - 后续 `20` 日平均 `+1.45%`。
  - 后续 `40` 日平均 `+2.88%`。
  - 后续 `60` 日平均 `+4.47%`。
- 四档市场状态后续 `20` 日多指数平均收益：
  - `strong`：约 `+2.87%`，平均后续 `20` 日回撤约 `-2.41%`。
  - `normal`：约 `+0.95%`，平均后续 `20` 日回撤约 `-3.26%`。
  - `short_risk`：约 `+0.07%`，平均后续 `20` 日回撤约 `-3.54%`。
  - `extreme_risk`：约 `+4.44%`，平均后续 `20` 日回撤约 `-1.52%`。
- 四档市场状态后续 `60` 日多指数平均收益：
  - `strong`：约 `+4.06%`。
  - `normal`：约 `+3.93%`。
  - `short_risk`：约 `+3.57%`。
  - `extreme_risk`：约 `+10.03%`。
- 解释：
  - `strong` 确实偏适合进攻。
  - `short_risk` 短期最弱，应限制“额外加速”，但不应该砍基础买入，因为 `40 / 60` 日仍可能修复。
  - `extreme_risk` 不是天然看空，反而经常出现在跌完后的修复段，不能简单减仓。
  - 用户提醒是正确的：极端弱势买入后可能继续跌，也可能长期赚钱；本项目不能把 `extreme_risk` 设计成“自动看空 / 自动禁止买入”。

极端弱势专项统计：

- 全样本共有 `17` 段 `extreme_risk` 连续区间，持续长度从 `1` 个计划日到 `18` 个计划日不等。
- 确认“可能继续跌”的例子：
  - `2023-09-15 ~ 2023-09-18`：首日后续 `20` 日约 `-5.42%`，后续 `60` 日约 `-8.17%`。
  - `2023-09-20 ~ 2023-09-22`：首日后续 `20` 日约 `-5.86%`，后续 `60` 日约 `-9.49%`。
- 确认“可能长期赚钱”的例子：
  - `2024-01-30 ~ 2024-02-08`：首日后续 `20` 日约 `+8.85%`，后续 `60` 日约 `+12.15%`。
  - `2025-04-08 ~ 2025-05-06`：首日后续 `20` 日约 `+9.30%`，后续 `60` 日约 `+14.13%`。
- 极端弱势内部分层：
  - `extreme_risk + amount_percentile_20d >= 0.60`：样本 `16`，后续 `20` 日约 `+9.35%`，后续 `20` 日平均回撤约 `-0.20%`。
  - `extreme_risk + amount_percentile_20d < 0.60`：样本 `38`，后续 `20` 日约 `+2.37%`，后续 `20` 日平均回撤约 `-2.08%`。
- 结论：
  - 极端弱势不能作为减仓开关。
  - 极端弱势也不能直接作为抄底加速开关，因为连续下跌段真实存在。
  - 如果未来要利用极端弱势，只能做 `extreme_repair_probe_v3`：必须有成交额回升等修复证据，先做 shadow 观察，不直接正式放大仓位。

v1/v2 advice 的未来收益统计：

- v1：
  - `risk_reduce_shadow` 后续 20 日约 `+2.96%`。
  - `caution_shadow` 后续 20 日约 `+1.93%`。
  - `watch_shadow` 后续 20 日约 `-1.10%`。
  - `recovery_support_shadow` 后续 20 日约 `+3.81%`。
- v2：
  - `recovery_support_shadow_v2` 后续 20 日约 `+2.56%`。
  - `caution_shadow_v2_diagnostic` 后续 20 日约 `+3.02%`。
  - `watch_shadow_v2_diagnostic` 后续 20 日约 `+0.28%`。
- 解释：
  - v1 的 `risk_reduce / caution` 并不是“未来会跌”的高胜率信号。
  - v1 最大错误是把“过去已经弱”误当成“未来一定还弱”。
  - `recovery_support` 比减风险类 advice 更有价值。

单字段边际价值：

- `amount_percentile_20d`：
  - 高分位后续 `20` 日约 `+3.25%`。
  - 低分位后续 `20` 日约 `+0.13%`。
  - 高分位后续 `20` 日平均回撤约 `-2.17%`，低分位约 `-3.40%`。
- `amount_percentile_60d`：
  - 高分位后续 `20` 日约 `+2.99%`。
  - 低分位后续 `20` 日约 `+1.57%`。
  - 高分位后续 `20` 日平均回撤约 `-1.90%`，低分位约 `-3.20%`。
- `volatility_20d`：
  - 低分位后续 `20` 日约 `+4.03%`。
  - 高分位后续 `20` 日约 `+2.33%`。
  - 低分位后续 `60` 日约 `+11.29%`，高分位约 `+3.07%`。
- `ret_20d`：
  - 高分位后续 `20` 日约 `+2.34%`。
  - 低分位后续 `20` 日约 `+2.97%`。
  - 这说明“过去跌得多”常有修复，不能把 `ret_20d` 低直接读成未来更差。
- 解释：
  - 成交额分位是最适合做 V3 的核心字段：它同时改善未来收益和未来回撤。
  - 低波动适合做辅助字段：它尤其改善 `60` 日长期结果，但单独不能决定是否进攻。
  - 正收益趋势只能做确认字段，不能单独做买入加速，因为弱后修复同样真实存在。
  - 它们不适合直接作为“看到弱就减仓”的开关。

组合阈值统计：

- `strong/normal + ret20 > 0 + 成交额分位 >= 0.80`：
  - 样本 `165`。
  - 后续 `20` 日约 `+2.74%`，高于全样本 `+1.45%`。
  - 后续 `20` 日平均回撤约 `-1.89%`，好于全样本 `-3.01%`。
- `strong/normal + ret10 或 ret20 为正 + 成交额分位 >= 0.80 + volatility_20d <= 0.018`：
  - 样本 `157`。
  - 后续 `20` 日约 `+2.72%`。
  - 后续 `60` 日约 `+6.49%`。
  - 后续 `20` 日平均回撤约 `-1.81%`。
- `short_risk + ret10 <= 0 + ret20 <= 0 + amount_percentile_20d <= 0.35`：
  - 样本 `38`。
  - 后续 `20` 日约 `-0.03%`。
  - 后续 `20` 日平均回撤约 `-3.53%`。
  - 结论：这是“不要额外加速买入”的有效负面条件，但不是卖出条件。
- `pullback_in_uptrend` 原草案：
  - 样本 `21`。
  - 后续 `20` 日约 `+1.18%`，低于全样本。
  - 结论：不适合作为进攻许可，只适合作为“别误判成减仓”的诊断。

V3 方向判断：

- 放弃：
  - 放弃 v1/v2 这种“市场弱势事实 -> 降仓 / 限买 / 提高入场门槛”的主方向。
  - 不再尝试用这些字段做常规减仓开关。
- 保留：
  - 保留高置信市场事实作为“进攻质量许可”。
  - 用于判断是否允许 TradingPolicy 的现有现金部署能力更积极一点，而不是新建第二套仓位控制。

V3 推荐定位：

- 名称建议：`market_fact_attack_quality_shadow_v3`。
- 职责：只回答“当前市场事实是否支持更积极部署现金”。
- 不做：
  - 不卖出。
  - 不降低现有仓位。
  - 不提高入场门槛。
  - 不 cap 总仓位。
  - 不替代 PositionSizing 四档。
  - 不绕过 TradingPolicy 现有现金、单票、风险、费用和订单约束。
- 只做：
  - 允许或禁止“额外买入加速 / 现金缓冲释放 / idle cash deployment 增量”。
  - 所有动作必须以已有高质量买入信号为前提，不允许无信号主动加仓。

V3 初版规则建议：

- `attack_support_v3`（推荐作为 V3 主信号）：
  - `bucket_4_state in {strong, normal}`。
  - `ret_20d > 0`。
  - `max(amount_percentile_20d, amount_percentile_60d) >= 0.80`。
  - `volatility_20d <= 0.018`。
  - 用途：允许 shadow 记录“可考虑释放一小段额外买入预算 / idle cash deployment 增量”，但仍必须由高质量买入信号触发。
  - 人话：大盘不是只涨，而是“涨得有量、波动不过分乱”，才允许研究多踩一点油门。
- `attack_probe_v3`（次级观察信号，不建议第一批正式行为使用）：
  - `bucket_4_state in {strong, normal}`。
  - `ret_20d > 0`。
  - `max(amount_percentile_20d, amount_percentile_60d) >= 0.70`。
  - `volatility_20d <= 0.014`。
  - 用途：用于观察较稳市场中的次级加速机会；若与主信号冲突，以主信号为准。
- `recovery_support_v3`（从行为候选降级为诊断）：
  - 原草案 `ret_20d >= 0.03 + drawdown_20d >= -0.02 + amount_percentile_20d >= 0.60` 的样本后续 `20` 日不明显优于全样本。
  - 第一阶段只输出诊断，不允许作为额外加速买入的依据。
- `pullback_in_uptrend_v3`：
  - `ret_60d > 0.03`。
  - `ret_20d < -0.02`。
  - `drawdown_20d > -0.07`。
  - `volatility_20d < 0.018`。
  - 用途：明确“上升趋势里的回调不等于减风险信号”，但也不自动加速买入。
- `weak_no_accelerate_v3`：
  - `bucket_4_state == short_risk`。
  - `ret_10d <= 0` 且 `ret_20d <= 0`。
  - `amount_percentile_20d <= 0.35`。
  - 用途：不砍基础买入，只禁止额外买入加速和现金缓冲释放。
- `extreme_repair_probe_v3`：
  - `bucket_4_state == extreme_risk`。
  - `amount_percentile_20d >= 0.60`。
  - 可选加强：`ret_3d > 0` 或 `volatility_20d > 0.014` 代表恐慌后有修复交易活跃度。
  - 用途：只做 shadow probe，不直接正式放大仓位；如果后续 `20/50` 窗口回测确认，才考虑极小幅释放现金缓冲。
- `extreme_observe_v3`：
  - `bucket_4_state == extreme_risk`。
  - 不直接减仓。
  - 不因为长期修复均值好就直接抄底加速。
  - 没有 `amount_percentile_20d >= 0.60` 这类修复证据时，只保持观察。
  - 用途：解决“极端弱势可能继续跌，也可能长期赚钱”的不确定性。

V3 的关键业务收益假设：

- 不是靠大盘事实直接预测个股涨跌。
- 而是用大盘事实决定“账户层面是否值得更积极部署已有好信号”。
- 人话：好股票信号已经出现时，市场事实决定“油门踩多少”，而不是决定“方向盘往哪打”。

V3 验收建议：

- 第一阶段只实现 shadow-only 诊断，不改正式行为。
- 先跑近 `20` 周度窗口 smoke：
  - 必须有实际 shadow 建议分布，不再是 v2 的全零动作。
  - `attack_support_v3` 必须覆盖足够样本，且不能主要集中在事后弱窗口。
  - `extreme_repair_probe_v3` 只统计，不作为正式行为通过依据。
- 再跑近 `50` 周度窗口：
  - 对比 baseline / V3 shadow。
  - 指标：收益、最大回撤、收益回撤比、换手、买入预算使用率、闲置现金、错误加速买入次数。
- 通过条件：
  - 平均收益不下降。
  - 最大回撤不显著恶化。
  - 闲置现金减少或买入预算使用更合理。
  - 换手不异常增加。
  - `attack_support_v3` 触发窗口的收益 / 回撤表现必须优于 baseline 或至少不伤害 baseline；不能只靠少数极端反弹窗口拉高均值。
- 停止条件：
  - 如果 V3 仍不能产生真实差异，停止行为增强。
  - 如果 V3 提高收益但显著放大回撤，停止正式接线。
  - 如果 V3 只在少数窗口有效、大多数窗口无效，继续保持诊断，不接正式行为。
  - 如果 `extreme_repair_probe_v3` 在回测中带来明显“接飞刀”亏损，极端弱势只保留 `observe` 诊断，不进入任何现金释放逻辑。

### 15.10 V3 shadow-only 实施与 50 周窗口验证结果

实施边界：

- 已实现字段：`diagnostics.trading_policy.market_fact_attack_quality_shadow_v3`。
- 实现位置：`zservices/trading/trading_policy_service.py`。
- 文档契约：`README.md` 与 `docs/architecture/PROJECT_CONTRACTS.md` 已同步写明边界。
- 测试覆盖：`tests/zservices/trading/test_trading_policy_service.py` 已覆盖：
  - `attack_support_v3` 只允许 shadow 进攻许可；
  - `weak_no_accelerate_v3` 只禁止额外加速，不减仓；
  - `extreme_repair_probe_v3` 只观察，不正式抄底；
  - 缺少必要 market facts 时降级为 `degraded`。
- 固定边界：
  - `used_for_behavior=false`。
  - `no_behavior_change=true`。
  - 不改正式订单、仓位、RL、selector、PositionSizing 四档。

Docker 验证：

- 命令：
  - `docker compose exec -T app sh -lc "cd /app && pytest -q -o addopts='' --no-cov tests/zservices/trading/test_trading_policy_service.py"`
- 结果：
  - `16 passed in 2.78s`。

50 周隔离长跑口径：

- 容器：`scheduler_iofast`。
- 窗口：`runtime_data/window_ends_position_sizing_52.txt` 前 `50` 个窗口。
- 计划根：`reports/position_sizing_mode_compare/plans_b`。
- 每窗口：`60` 个交易日。
- 对比：baseline TradingPolicy vs V3 shadow 行为模拟。
- 写盘：只写临时报告 `runtime_data/tmp/trading_policy_market_fact_attack_quality_v3_50w_pilot.json`，不写正式 SSOT，不改变正式交易行为。
- V3 shadow 行为模拟说明：
  - `attack_support_v3` 时，仅把当日买入预算上限小幅提高到诊断建议值，并提高 idle cash deployment 的释放比例。
  - `weak_no_accelerate_v3` 时，仅关闭额外 idle cash 加速，不砍基础买入。
  - `extreme_repair_probe_v3` 只统计，不产生行为。

50 周结果：

- 总耗时：约 `487.86s`。
- 样本：`50` 个窗口。
- 胜负：`win=22 / loss=26 / flat=2`。
- 平均收益差：`-0.1379pp`。
- 平均最大回撤差：`-0.0302pp`，即回撤略差。
- 平均波动差：`-0.0143pp`。
- 平均交易次数变化：`+2.64`。
- 平均换手变化：`+9198.73`。

触发分布：

- `attack_support_v3=1041`。
- `neutral_shadow_v3=1207`。
- `attack_probe_v3_diagnostic=113`。
- `weak_no_accelerate_v3=72`。
- `pullback_in_uptrend_v3_diagnostic=91`。
- `recovery_support_v3_diagnostic=83`。
- `extreme_observe_v3=112`。
- `extreme_repair_probe_v3=38`。

关键归因：

- `attack_support_v3` 在 `50/50` 个窗口都有触发，说明初版阈值仍然太宽；它不再是“少数高质量进攻许可”，而变成了接近常态的加速器。
- 按窗口内 `attack_support_v3` 触发次数分层：
  - `1~19` 次：`24` 个窗口，平均收益约 `+0.1148pp`，平均回撤约 `+0.1274pp`。
  - `20~39` 次：`19` 个窗口，平均收益约 `-0.3478pp`，平均回撤约 `-0.3043pp`。
  - `>=40` 次：`7` 个窗口，平均收益约 `-0.4347pp`，平均回撤约 `+0.1734pp`。
- 解释：
  - V3 的高置信字段方向没有被否定；短促出现的进攻信号是有正价值的。
  - 初版失败的核心是“持续高频加速”，容易在已经上涨较久或窗口后段继续加仓，导致收益被吃掉或回撤变差。
  - 人话：看到市场好，可以考虑踩油门；但不能一直踩，踩久了就容易追高。

极端弱势成交量理解：

- 用户提出“极端弱势成交量放大可能是最后下跌的疯狂”是合理风险。
- 本次方案不把放量直接读成抄底信号：
  - `extreme_repair_probe_v3` 只做观察；
  - 不产生正式加仓；
  - 不纳入本次 50 周行为通过依据。
- 当前更稳的读法：
  - 极端弱势放量可能是恐慌出清，也可能是修复起点；
  - 单靠成交额放大无法区分两者；
  - 需要等趋势/价格修复确认，或者至少用 shadow 多窗口证明“等确认后再买”优于“见放量就买”。

V3 当前结论：

- 不通过正式接线。
- 不建议把 `attack_support_v3` 直接作为现金释放行为。
- 保留 V3 只读诊断字段，因为它能提供有价值的市场事实分层。
- 后续若继续优化，不应加更多字段，而应把行为从“每天满足就加速”改为“短促许可 + 冷却 / 去追高”。

下一版建议：

- 推荐方向：`V3.1 stateful attack permission`。
- 最小规则：
  - 仍使用高成交额、正 `ret20`、低波动事实。
  - 新增“连续 attack_support 过久则不再加速”的冷却条件。
  - 降低单日加速幅度，优先测试 `+1pp` 或 `+10%` 买入预算上限，而不是当前最多约 `+3pp`。
  - 极端弱势继续只做 `probe/observe`，不行为。
- 停止条件：
  - 若 V3.1 仍不能让 `50` 周平均收益不下降、回撤不恶化、换手不异常增加，则 TradingPolicy 不再推进市场事实行为增强，只保留诊断。

### 15.11 V3.1 本地数据预判、参数调优与停止结论

本节记录 2026-05-14 的 V3.1 调优结论，目的不是继续堆规则，而是回答一个关键问题：高置信市场事实到底能不能让 TradingPolicy 通过“释放买入预算 / 加快现金部署”真实改善交易。

本次目标：

- 业务目标：提高账户交易能力，优先看收益是否改善，同时不能明显放大回撤、换手和追高风险。
- 技术目标：只使用高置信 facts-only 市场事实，不接低置信 MarketEnv 五轴语义标签。
- 验证目标：先用本地指数事实做统计预判，再用 50 周隔离窗口验证候选参数。

本地事实统计结论：

- `attack_support_v3` 使用的市场事实本身没有被否定：
  - 在 2025-01-02 到 2026-04-10 的本地三指数事实样本中，V3 attack 条件命中约 `100` 个交易日。
  - 命中日后三指数平均未来 `20` 日收益约 `+3.51pp`，胜率约 `73%`。
  - `ret20` 位于 `4%~8%` 的子样本，未来 `20` 日平均约 `+5.27pp`，胜率约 `76%`。
  - `amount_best >= 0.90` 的子样本，未来 `20` 日平均约 `+4.16pp`，胜率约 `70%`。
  - `drawdown_20d > -1%` 的子样本，未来 `20` 日平均约 `+3.92pp`，胜率约 `77%`。
- 人话：这些字段能比较好地看出“大盘环境是不是顺风”，不是噪音字段。
- 但这些字段只证明“市场顺风概率更高”，不能证明“此时多买一批股票一定比继续持有原组合更赚钱”。

V3.1 50 周隔离网格结果：

- 报告路径：`runtime_data/tmp/trading_policy_market_fact_attack_quality_v31_design_grid_50w.json`。
- 候选 `v31_first3_add1pp_deploy055`：
  - 平均收益差 `-0.4296pp`，胜/负/平 `13/25/12`，平均换手增加约 `5146.93`。
- 候选 `v31_first5_add1pp_deploy055`：
  - 平均收益差 `-0.2872pp`，胜/负/平 `17/23/10`，平均回撤差 `-0.0878pp`。
- 候选 `v31_first5_add05pp_deploy052`：
  - 平均收益差 `-0.1057pp`，胜/负/平 `9/15/26`，平均回撤差 `+0.0866pp`。
  - 这是本轮最接近可接受的候选，但收益仍为负，且仍增加换手约 `4863.17`。
- 候选 `v31_first5_near_high_add1pp`：
  - 平均收益差 `-0.3316pp`，胜/负/平 `6/14/30`，平均换手增加约 `4323.74`。

根因判断：

- 失败的不是高置信市场事实，而是“行为使用方式”。
- 市场事实擅长回答：大盘顺风、缩量、波动、回撤和趋势状态。
- 这批事实不擅长单独回答：今天新增买入的股票是否会跑赢当前持仓、是否会稀释已有强势持仓收益、是否值得提高当日买入预算。
- V3 / V3.1 直接把市场顺风转换成“额外买入预算”，容易产生两个负面后果：
  - 在已有持仓很强时，新买入会稀释原组合收益；
  - 在连续顺风期里反复加速，容易把买入动作推到趋势中后段，产生追高。
- 人话：大盘好不等于“今天应该多买”；更可能意味着“好股票可以多拿一会儿，普通新票不能随便追”。

V3.1 最终结论：

- 不建议正式接线任何 V3.1 买入加速候选。
- 不建议继续用 `attack_support_v3` 直接提高 `max_daily_turnover_buy` 或 `deployment_fraction`。
- 当前最优参数也只能作为反例留档：
  - 若未来必须做极小 shadow 复验，只能从 `max_streak <= 5`、单日买入预算最多 `+0.5pp`、`deployment_fraction <= 0.52` 起步；
  - 但该组合已经在 50 周结果中平均收益为负，默认不得正式接线。
- 保留 `market_fact_attack_quality_shadow_v3` 只读诊断字段，用于说明市场事实方向和后续研究，不得影响正式订单、仓位、RL、selector 或 PositionSizing。

输入字段调整建议：

- 继续保留：
  - `bucket_4_state`：四档市场事实状态；
  - `ret_10d / ret_20d / ret_60d`：短中期趋势；
  - `drawdown_20d`：是否接近近期高位或仍在回撤；
  - `volatility_20d`：波动是否异常；
  - `amount_percentile_20d / amount_percentile_60d`：成交额是否支持行情。
- 不建议新增：
  - 低置信 MarketEnv `risk_level / trend_direction / volatility_state / probability_distribution / confidence`；
  - 不可回放的主观标签；
  - 与仓位、买入预算、止盈节奏无直接关系的宽泛宏观字段。
- 若后续要继续增强 TradingPolicy，应新增或复用更贴近交易动作的高置信内部事实：
  - `best_policy_entry_score`：当日最高买入质量；
  - `qualified_buy_signal_count`：高质量买入数量；
  - `current_gross_exposure / cash_ratio`：当前仓位和现金；
  - `take_profit_applied_symbols` 与持仓浮盈分布：判断是否应延迟止盈，而不是盲目加买。

后续更合理的方向：

- 推荐方向：从“买入加速”改成“持仓续航 / 止盈节奏 shadow”。
- 原因：
  - 本地市场事实证明顺风环境有价值；
  - 回测证明把顺风环境直接变成额外买入预算不赚钱；
  - 更合理的用法是：市场顺风且成交额确认时，先评估是否少卖一点强势持仓，而不是多追一批新买入。
- 最小候选：
  - 只在 `bucket_4_state in {strong, normal}`、`ret20` 约 `4%~12%`、`amount_best >= 0.90`、`drawdown_20d > -1%`、`volatility_20d <= 0.014` 时启用 shadow；
  - 只观察“把第一档止盈卖出比例从 `1/3` 降到 `1/4` 或延后一档阈值”的影响；
  - 不改变止损，不增加买入预算，不提高总仓位上限。
- 停止条件：
  - 如果持仓续航 shadow 在 50 周窗口不能同时做到平均收益不下降、最大回撤不恶化、换手不异常上升，则 TradingPolicy 市场事实行为增强停止，只保留诊断。

### 15.3 当前明确不做的接线

- 不把本方案的结构标签、连续结构分数或低置信 MarketEnv 语义输出直接接 `TradingPolicy`。
- `TradingPolicy` 远期增强如果要做，只能另走“高置信市场事实 shadow 评估”路线，候选字段必须满足原始、稳定、可回放、与仓位直接相关。
- 不直接接 `PositionSizing`。
- 不直接接正式 `RL serving / reward / label / action`。
- 不直接接订单层或正式交易开关。

人话：

- 这套能力现在更像“把股票看清楚的研究显微镜”，不是“现在就替你下单的总指挥”。
- 后续账户级仓位纪律要增强，也应先看主要指数收益、回撤、波动、广度、成交额这些硬事实，而不是听低置信语义标签。

### 15.4 是否需要修订设计

需要，但只需要最小修订，不需要重写整套方案。

本次修订结论：

- 保留原有 `Phase 1a / 1b / 1c / 1c+` 主结构，不新造第二套路线。
- 明确 `Phase 1a / 1b / 1c` 已完成，避免后续重复开发。
- 明确“利用方案”的消费者优先级，避免大家各自理解、乱接正式主链。
- 明确“不做”的边界，防止把 research-only 结果误接到真钱路径。

### 15.5 面向多个模块的数据服务结论

这项设计在早期就已经考虑过“服务多个消费者”，不是只给一个模块用。

已明确规划过的消费者包括：

- `LGBM / stock_selection`
- `style_fit`
- `ICIR / 选股质量分析`
- `TradingPlan diagnostics`
- `RebalanceScheduler shadow`
- `RL training / observation`（远期候选）

但当前状态要说清楚：

- “已设计过”不等于“已接入完成”。
- 现在真正落地完成的是：
  - research-only 结构数据服务层；
  - `TradingPlan diagnostics`；
  - `ICIR / 选股质量分析`；
  - `style_fit / stock_selection` 候选增强。
- 现在还没有完成的是：
  - `RebalanceScheduler shadow`；
  - `LGBM / stock_selection` 更深层特征候选；
  - `RL training / observation` 远期候选。
- 下一阶段最值得推进的是：先评估这三类已落地消费者的实际研究价值，再决定是否值得继续往节奏层、监督学习候选或 RL 候选扩展。
