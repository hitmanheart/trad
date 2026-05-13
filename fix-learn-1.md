# 文件路径：fix-learn-1.md
# 文件名：fix-learn-1.md
# 文件职责：记录结构意图标签、后继路径统计与 learning intent 后续改进的只读研究设计，防止误接生产仓位主链。

# 结构意图研究链设计记录

## 结论小结（北京时间 2026-05-13 14:01）

- 当前生产仓位控制继续保持 `PositionSizing 30/20/15 + TradingPolicy 阶梯`。
- `learning_intent_successor_v1` 当前不是训练模型，而是确定性学习意图适配器；它适合做调仓节奏参考，不适合作为每日仓位主控。
- 新方向是“结构意图标签 + 后继路径统计 + 监督学习候选”，第一阶段只做 research-only 只读统计，不改订单、不改仓位、不改 RL observation/reward/action/label。
- 目标是验证：不同结构意图是否能稳定区分未来收益、最大回撤、胜率和适合动作，之后再决定是否增强 `style_fit`、LGBM、RL 输入或 RebalanceScheduler。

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
- 扩展：新增只读结构意图统计报告。
- 不替换：不替代 PositionSizing、TradingPolicy、RL、LGBM selector 或订单层。

## 二、业务目标

我们想做什么：

- 给每日股票打“结构意图标签”，例如启动、洗盘、加速、出货、修复、防守。
- 统计每类标签未来 1/3/5/10 交易日的收益、最大回撤、胜率、冲高回落风险。
- 统计 4 个 trader 命中的标签分布，判断哪些 trader 更容易命中好结构，哪些更容易踩风险结构。
- 输出只读建议：哪些标签适合加仓、观察、减仓或回避。
- 让这套标签和统计，未来可以作为 `LGBM / 选股 / RL / 策略生成` 的共享数据服务，而不是一次性研究稿。

为什么对炒股赚钱有用：

- 仅看分数容易把“低位启动”和“高位诱多”混在一起。
- 结构意图能帮助区分同样高分股票背后的风险收益形态。
- 如果某类标签历史上收益高、回撤低，就可以作为后续选股、调仓节奏、仓位上限增强的证据。
- 如果某类标签历史上冲高回落和最大回撤明显更大，就可以帮助减少追高、降低卖飞与被套风险。

## 三、第一阶段只读统计设计

### 第 1 步：每日每股意图标签

第一版不全量重型建模，先做确定性规则标签。

推荐样本范围：

- 主样本：`stock_selection` 候选池、4 个 trader 命中股票、正式/隔离计划 signals。
- 对照样本：每天抽取或批量统计全市场可交易股票的背景分布。
- 不建议第一版直接把全部几千只股票全字段长窗口重算作为硬要求；可以在性能确认后扩全量。

推荐改成“三层标签”而不是一层平铺：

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

本次高必要调整：

- 把 `defensive_intent` 从“主标签”降级为“上下文标签”。
- 补一个 `breakdown_or_decay_risk` 风险标签，避免弱市里大量“已走坏但不是高位出货”的票漏判。

### 第 2 步：后继路径统计

按标签统计未来路径：

- 未来 1/3/5/10 交易日收益。
- 未来 1/3/5/10 交易日最大回撤。
- 胜率：收益大于 0 的比例。
- 上冲后回落：盘中或收盘收益曾明显转好但最终回落的比例。
- 样本数和跨日期覆盖，防止单一窗口偶然有效。
- 结构标签、风险标签、上下文标签分开统计，避免把“股票自身结构”和“市场背景”混成一张表。

### 第 3 步：Trader 命中分布

按 `stable / trend / opportunistic / explorer` 汇总：

- 每个 trader 命中各标签的数量和占比。
- 各标签对应的未来收益、回撤、胜率。
- 与候选池背景分布比较，判断 trader 是否真的更会挑好结构。

### 第 4 步：动作建议读法

只输出只读建议，不直接改仓位：

- `add_candidate`：历史收益/胜率较好，回撤可控，可作为后续加仓候选。
- `watch_only`：收益分层不稳或回撤偏高，只观察。
- `reduce_candidate`：历史回撤明显偏大，适合作为减仓候选证据。
- `avoid_or_block_candidate`：长期负分层或冲高回落高发，适合作为回避/降速证据。

## 四、与现有模块的关系

不是替换：

- 不替代 `PositionSizing 30/20/15`。
- 不替代 `TradingPolicy` 阶梯曲线。
- 不替代 RL 的 `seat_portfolio_v1`。
- 不替代 LGBM selector。
- 不替代 `stock_behavior`、正式 `stock_selection` 基础特征、正式 RL raw facts observation。

是增强：

- 短期增强只读诊断：帮助解释“为什么这只票适合加仓/观察/减仓”。
- 中期增强 `style_fit` 或 LGBM 特征：让选股更懂结构路径。
- 长期可作为 RL observation 候选：只有在覆盖率、稳定性、离线收益证据足够时再讨论。
- 后续可增强 RebalanceScheduler：只在历史证明有效的结构里加快或放慢推进。

按消费者拆分边界：

- 对 `LGBM / 选股`：
  - 更像“高置信补充数据”。
  - 适合新增：结构标签、风险标签、标签置信度、标签历史统计、标签覆盖率。
  - 不适合替换：`return_5d/10d/20d`、`relative_strength`、`stock_behavior`、基础量价/财务事实。
- 对 `RL observation`：
  - 只能先做 candidate/research-only 输入候选。
  - 适合新增：低维标签摘要、风险标签、置信度桶、结构统计摘要。
  - 不适合替换：正式 raw facts、`stock_behavior` 主干、现有价格/成交量/市场事实。
- 对 `策略生成 / TradingPlan / RebalanceScheduler`：
  - 第一阶段只适合做 diagnostics 和只读建议。
  - 未来若证据稳定，才讨论把“标签驱动的节奏差异”接到 RebalanceScheduler shadow 候选。
- 对 `TradingPolicy / PositionSizing`：
  - 当前不直接消费。
  - 后续最多作为研究证据，不直接替代现有账户级和单票上限控制。

## 四点五、fix-learn-1 最擅长产出的数据服务

推荐优先产出的，不是“最终决策”，而是“高置信中间数据”。

最值得产出的数据：

- `daily_symbol_structure_label`
  - 每日每股主结构标签。
  - 适合给 `选股解释`、`style_fit` 候选、未来监督学习候选使用。
- `daily_symbol_risk_flags`
  - 每日每股风险标签，例如 `distribution_risk / breakdown_or_decay_risk`。
  - 适合给 `减仓候选 / 回避候选 / 弱结构提醒` 使用。
- `daily_symbol_context_tags`
  - 每日每股上下文标签，例如 `defensive_context`。
  - 适合给读板解释和弱市筛查，不适合直接当单票结构打分。
- `daily_symbol_label_confidence`
  - 每日每股标签置信度、支持证据数、冲突证据数、覆盖率。
  - 这是最关键的数据质量层，未来所有消费者都该优先读它。
- `label_forward_path_stats`
  - 按标签汇总未来 1/3/5/10 日收益、回撤、胜率、回落风险。
  - 适合给 `LGBM`、`style_fit`、后续监督学习候选提供标签价值证明。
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

- 规则标签 + 后继统计：中等复杂度，可落地。
- 监督学习模型：更复杂，必须等只读统计证明标签有分层价值。
- 直接接生产仓位：高复杂度、高风险，当前禁止。

停止条件：

- 标签之间未来收益/回撤没有明显分层。
- 分层只在单一月份有效，跨年份或跨行情不稳定。
- 样本覆盖不足，主标签大量落在 `unknown_or_mixed`。
- trader 命中分布不优于候选池背景。
- 任何结果需要依赖未来数据才能在生产当天判断。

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

## 七、验收方式

只读统计报告通过条件：

- 输出 latest 和 history。
- 至少包含标签分布、未来收益、最大回撤、胜率、trader 命中分布。
- 明确样本范围：候选池 / trader 命中 / signals / 全市场背景。
- 明确 `research_only=true`，不得改变正式订单、仓位、RL 训练、LGBM registry。
- Docker 验证使用：
  - `docker compose exec -T app sh -lc "cd /app && <cmd>"`
  - 大范围历史统计优先使用 `scheduler_iofast`。

下一步推荐：

- 先实现只读统计报告，不训练模型、不接生产。
- 报告证明有稳定分层后，再决定是否进入 `style_fit` / LGBM 特征候选。

## 八、训练/刷新周期与自动调度建议

先区分两个阶段：

- 第一阶段不是“训练模型”，而是“每日标签与后继路径统计刷新”。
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

## 十、产物位置、latest/history/manifest 与失败回退

### 阶段一：research-only 标签统计产物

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

## 十一、UI 展示建议

推荐方案（最省心）：

- 保留现有正式页面摘要。
- 另外新增一个独立的 `research-only` 结构意图页面，专门展示单票标签明细与近 10 个交易日历史。

建议落位：

- `选股信息`：展示当天候选/命中股票的结构标签分布、主要标签、标签置信度。
- `交易计划页` 或 `trading_plan_brief`：展示明日信号命中的标签摘要，以及“为什么适合观察/回避/加仓候选”。
- `weekly_governance_review`：展示跨周的标签收益、回撤、胜率分层稳定性。
- `context_hub`：挂 index，方便后续开发者和分析者知道研究产物是否已生成、在哪、状态如何。
- 新增独立页面 `结构意图研究`：
  - 展示最新标签判断时间；
  - 展示最近 10 个交易日标签变化；
  - 展示主结构标签 / 风险标签 / 上下文标签；
  - 展示标签置信度、覆盖率、缺字段、支持/冲突证据；
  - 展示历史已成熟窗口的未来兑现统计。

为什么支持独立 UI 但仍保持 research-only：

- 单票标签、近 10 日变化和置信度明细，已经超出 `选股信息` 或 `交易计划页` 摘要容量。
- 如果全部硬塞进现有正式页面，会把正式主读板变得拥挤。
- 但当前仍是 research-only，所以必须和正式下单读板分层，避免用户误以为它已经是正式裁决依据。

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

## 十二、置信度与数据质量输出建议

支持一开始就加入置信度输出。

为什么必须加：

- 后面如果效果不好，需要分清楚是“标签本身没用”，还是“样本太少”，还是“数据缺口太大”，还是“历史分层本来就不稳定”。
- 未来它可能给多个业务供数，没有置信度就很难决定是否继续开发还是及时止损。

推荐把置信度拆成两层：

- `label_confidence`：当天这只股票被打上某标签的把握度。
- `path_stat_confidence`：这个标签历史未来路径统计本身的可靠度。

推荐字段：

- `label_confidence`
- `label_confidence_bucket`
- `rule_support_count`
- `rule_conflict_count`
- `sample_count_by_label`
- `forward_path_stability_score`
- `coverage_ratio`
- `missing_required_features`
- `freshness_days`
- `status`

字段人话解释：

- `label_confidence`：这只票今天像不像这个结构。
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

## 十三、是否纳入自动训练周期工作的推荐结论

推荐方案：

- 第一阶段纳入“自动刷新周期”，但不叫“自动训练周期”。
- 第二阶段若升级为监督学习候选，再纳入“周度训练周期”。

短期推荐动作：

1. 先做 research-only 的日更标签刷新与周更汇总。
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

## 十四、面向多个业务消费者的数据服务结论

这套能力未来不应只服务一个模块，而应优先服务“多个消费者共享的高置信数据层”。

推荐服务对象与关系：

- `LGBM / stock_selection`
  - 关系：新增补充数据，不替换现有正式基础特征。
  - 最适合补充：结构标签、风险标签、标签置信度、标签路径统计。
- `style_fit / 监督学习候选`
  - 关系：高潜力补充数据。
  - 最适合补充：结构标签、修复/启动/衰退风险分层、近 10 日标签变化摘要。
- `RL training / observation`
  - 关系：远期候选，不是第一阶段正式输入。
  - 最适合补充：低维标签摘要、风险标签、置信度桶。
  - 不适合：直接替换现有 raw facts 或把多维标签全部硬塞进 observation。
- `策略生成 / TradingPlan diagnostics`
  - 关系：第一阶段正式推荐消费者。
  - 最适合补充：为什么观察、为什么回避、为什么减速、为什么该谨慎加仓的解释数据。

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

- 把 `fix-learn-1` 定位成“结构标签与风险标签数据服务层”。
- 第一阶段先产出高置信中间数据。
- 第二阶段再决定哪些消费者值得接、哪些只保留 research-only。
