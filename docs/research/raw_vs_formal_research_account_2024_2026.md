# 文件路径：docs/research/raw_vs_formal_research_account_2024_2026.md
# 文件名：raw_vs_formal_research_account_2024_2026.md
# 文件职责：记录 2024-01-01 至今隔离研究账户快照资产、覆盖度/质量结果、raw vs formal 隔离分析现状与后续工作指引。

## 1. 本文目标

- 让项目内其他研究/回测/诊断工具知道：已经存在一套可复用的隔离研究账户快照资产。
- 说明这套资产的边界：它服务于 `raw trader layer vs formal downstream layer` 研究，不是正式账户，不得冒充 governed-safe 正式证据。
- 记录当前已确认的数据覆盖度、质量结果与初步分析结论。
- 为后续 `仓位管理 / 持仓续航 / 止盈节奏` 设计提供方向性证据。

## 2. 资产位置与用途

- 研究账户根目录：
  - `runtime_data/max_position_size_compare_research_accounts/cash_100000_research_2024_to_2026_mainline`
- 账户快照目录：
  - `runtime_data/max_position_size_compare_research_accounts/cash_100000_research_2024_to_2026_mainline/account_snapshot_history`
- 席位账本目录：
  - `runtime_data/max_position_size_compare_research_accounts/cash_100000_research_2024_to_2026_mainline/seat_ledger_history`
- 生成摘要：
  - `temp/research_accounts/research_2024_to_2026_mainline_research_account_last.json`

用途：

- 给历史 plan 生成 / offline compare / replay 提供有效资金上下文。
- 避免 2024 历史正式账户快照稀疏或空值导致 `deployable_cash=0 -> signals=[]`。
- 支撑隔离研究：
  - formal downstream replay
  - raw trader adapter replay
  - 后续 raw vs formal 对照

边界：

- `research_only=true`
- `not_governed_safe=true`
- 不得写回 `runtime_data/accounting/*`
- 不得当成正式真钱账户历史

## 3. 覆盖度与质量结果

生成口径：

- 时间范围：`2024-01-01` 到 `2026-05-15`
- 初始资金：`100000`
- 交易日来源：`runtime_data/stock_selection_history/*_stock_selection_by_trader.json`

当前结果：

- 研究账户交易日数：`569`
- 首日：`2024-01-02`
- 末日：`2026-05-15`
- 与 `stock_selection_history` 对齐结果：
  - `stock_days=569`
  - `account_days=569`
  - `missing_in_account_count=0`
  - `extra_in_account_count=0`

抽样质量检查：

- 样本日 `2024-01-02 / 2024-01-03 / 2024-01-04 / 2026-05-12 / 2026-05-13 / 2026-05-15`
- 均满足：
  - `status=ok`
  - `cash=100000`
  - `current_portfolio_value=100000`
  - `seat_deployable_cash_by_id.default=100000`
  - 对应 `seat_ledger_path` 存在

结论：

- 这套隔离研究账户快照资产覆盖完整、质量合格、可供后续研究链路复用。

## 4. 为什么不能直接用 2024 正式账户回放

已确认事实：

- `runtime_data/accounting/account_snapshot_history` 在 2024 大量缺失、稀疏或空值。
- 即使部分日期有文件，很多文件也是：
  - `cash=0`
  - `positions={}`
  - `current_portfolio_value=0`
- 这会让 RL / plan 生成阶段得到无效账户上下文，进一步导致：
  - `approved_buying_power=0`
  - `deployable_cash=0`
  - `signals=[]`

因此：

- 2024 正式账户历史不适合作为本轮主证据路径。
- 本轮主线应使用隔离研究账户，不继续陷入正式账户修补。

## 5. raw vs formal 隔离分析现状

### 5.1 当前 smoke 结论

已补齐一段 smoke formal 计划根：

- `temp/research_formal_plans_smoke`

并基于同源 formal 计划生成 raw adapter 计划：

- `temp/raw_vs_formal_research_smoke/reports/trader_plans_raw`

已产出只读分析：

- `temp/raw_vs_formal_research_smoke/raw_vs_formal_research_last.json`

当前 smoke 窗口：

- 日期：`2024-01-02` 到 `2024-01-09`
- horizon：`5`
- 有效窗口数：`6`

smoke 摘要：

- `avg_return_delta_raw_minus_formal = -0.00277`
- `avg_drawdown_delta_raw_minus_formal = -0.00114`
- `avg_invested_ratio_delta_raw_minus_formal = +0.02658`
- `avg_trade_count_delta_raw_minus_formal = +0.5`
- 解释：
  - raw 在这段窗口里确实更激进，平均资金使用率更高、交易数更多；
  - 但收益并没有更好，反而略差，回撤也略深；
  - 说明“formal downstream 压缩过头”并不是所有市场窗口都成立。

### 5.2 与既有 2026 证据合并后的业务判断

既有 2026 短窗研究证据显示：

- raw 相对 formal 收益明显更高；
- raw 的平均持仓/资金使用率也更高。

与当前 2024 年初 smoke 合并后，方向性结论变成：

1. `formal downstream` 确实可能在部分强势/有行动价值的窗口里压缩过头。
2. 但在较弱或不稳定窗口里，formal 的约束也可能是有价值的，不能简单删除。
3. 后续仓位管理 / 持仓续航 / 止盈节奏设计，更适合走：
   - “按市场环境分层放权”
   - 而不是“一刀切全面放松 downstream”

## 6. 对后续设计的直接启发

当前更合理的设计方向：

1. 不建议立即扩大新行为集合。
2. 先继续验证 `TradingPlan diagnostics` 中已存在的 downstream 压缩点：
   - 触发频率
   - 收益分布
   - 回撤表现
3. 优先回答：
   - 哪些市场环境下，formal 压缩是负贡献；
   - 哪些环境下，formal 约束是保护；
   - 哪些字段更适合用于“放宽加仓/延长持仓”，而不是“普遍取消止盈/减仓”。

当前偏好的业务路线：

- 先做“环境适配的有限放权”
- 暂不做“全市场统一放宽”

## 7. 推荐复用方式

研究/回放/compare 工具如支持 `account_snapshot_root`，优先显式传入：

- `runtime_data/max_position_size_compare_research_accounts/cash_100000_research_2024_to_2026_mainline`

推荐场景：

- `phase0_offline_compare`
- `max_position_size_offline_compare`
- `position_sizing_mode_offline_compare`
- `production_aligned_replay`
- `held_action_replay_sandbox`
- 未来 raw vs formal 长窗研究

不推荐场景：

- 正式 `runtime_data/accounting` 覆盖
- governed-safe promotion 直接证据
- 正式资金/订单/仓位裁决

## 8. 现状更新（2026-05-16）

以下工作已完成：

1. `2024-01-01` 至 `2026-05-15` 的隔离 research account 快照已补齐，可直接复用。
2. `temp/research_formal_plans_2024_2026` 已形成可用于研究的隔离 formal plan root。
3. `raw vs formal` 只读分析已补齐以下结果：
   - `2024 H1`
   - `2024 H2`
   - `2025`
   - `2026`
4. 已按正式 `4` 档市场环境补齐分桶：
   - `strong`
   - `normal`
   - `short_risk`
   - `extreme_risk`

## 9. 当前结论

本轮结论基于：

- 本地真实历史数据；
- 隔离 research account；
- 隔离 formal plan replay；
- `raw vs formal` 只读分析；
- 按正式 `4` 档市场环境的二次分桶统计。

已由数据支持的结论：

1. `downstream` 不是“全市场全面压缩过头”。
2. `normal` 是最稳定的放权候选档。
3. `strong` 不是稳定的 raw 优势档，跨年份分歧明显。
4. `short_risk / extreme_risk` 默认仍应保持保守，不适合直接做正式放松。
5. 后续更值得推进的落点是：
   - `持仓续航`
   - `止盈节奏`
   而不是自动加仓或更激进的仓位扩张。

更具体的跨年判断：

- `2024 H1`
  - `normal`：raw 明显占优，但回撤略深。
  - `strong`：raw 占优，但样本较少。
  - `short_risk / extreme_risk`：formal 更像保护层。
- `2024 H2`
  - `normal`：raw 小幅占优。
  - `strong`：raw 占优。
  - `short_risk / extreme_risk`：阶段性看 raw 也不差，但不具备长期推广证据。
- `2025`
  - `normal`：raw 最稳定占优。
  - `strong`：基本打平且略输。
  - `short_risk`：formal 更合适。
- `2026`
  - `normal`：raw 胜率更高且平均收益略优，但回撤更深。
  - `strong`：raw 平均收益明显更差。

## 10. 推荐推进方式

推荐方案（最省心）：

- 把 downstream 放权收敛到 `normal-only`。
- 只研究和实现：
  - `持仓续航`
  - `止盈节奏`
- 不直接推进：
  - 自动加仓
  - 仓位上限放宽
  - 按 `4` 档拆成四套正式参数

推荐的业务含义：

1. `normal` 档允许更少的“过早止盈 / 过早减仓”。
2. `strong` 当前仍保留为上下文或候选，不自动扩展成更激进正式行为。
3. `short_risk / extreme_risk` 继续保持 conservative default。

## 11. 当前未完成项

1. 把 `normal-only` 的 downstream 放松条件收敛成明确可执行规则。
2. 结合 `TradingPlan diagnostics` 继续确认：
   - 触发频率
   - 收益分布
   - 回撤分布

## 12. held-aware pilot 补充结论（2026-05-16）

本节结论基于：

- 隔离 held-aware sandbox：
  - `runtime_data/held_action_replay_sandboxes/normal_only_held_pilot_20240507_20240628`
- 隔离 round2 plan：
  - `runtime_data/held_action_replay_sandboxes/normal_only_held_pilot_20240507_20240628/round2/generated_plans/9d0816ed0baafd08`
- 全量结构分数：
  - `runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json`
- 本地真实历史行情：
  - `trad_data/unified/raw/stock/stock_daily/daily/*.csv`
- 市场 breadth 历史：
  - `runtime_data/market_breadth_daily_history`

### 12.1 为什么要补这段 held-aware pilot

前面的 `raw vs formal research account` 主要解决的是：

- raw trader layer vs formal downstream layer 的 plan 级差异；
- 资金使用率 / 交易数 / 收益分布的隔离比较。

但它有一个重要边界：

- 那条 research account 链路本身不保留真实历史持仓；
- 因此不能直接用于判断：
  - `持仓续航`
  - `止盈节奏`
  - held-specific continuation

这次补跑的 held-aware sandbox 则不同：

- 它会从历史 paper trading 组合回放中重建隔离账户快照；
- 因而可以在真实“当时确实持有该股票”的语境下，检查 continuation 规则是否会触发、触发后未来表现如何。

### 12.2 本次 pilot 口径

窗口：

- `2024-05-07` 至 `2024-06-28`

规则口径：

- `normal-only`
  - `bucket_4_state == normal`
  - `pullback_quality >= 0.45`
  - `distribution_risk_score <= 0.30`
  - `breadth >= 0.70`
- `strong-only`
  - `bucket_4_state == strong`
  - `pullback_quality >= 0.45`
  - `distribution_risk_score <= 0.30`
  - `breadth >= 0.72`

### 12.3 数据结果

真实 held observation 结果：

- held observation 数：`103`
- 有持仓交易日数：`38`

按市场档位分布：

- `normal`：`52`
- `strong`：`24`
- `short_risk`：`3`
- `null`：`24`

触发结果：

- `normal-only` 触发数：`1`
- `strong-only` 触发数：`0`

唯一一次 `normal-only` 触发：

- 日期：`2024-06-18`
- 股票：`688702.SH`
- `breadth = 0.7464`
- `pullback_quality = 0.5137`
- `distribution_risk_score = 0.2169`
- 未来 `5` 日收益：`-16.88%`
- 未来 `5` 日最大回撤：`-17.61%`

本窗口内无有效 `10` 日样本，因为唯一一次触发靠近窗口尾部。

### 12.4 业务解释

已由数据支持的结论：

1. 当前 `normal-only` held-specific continuation 阈值，在真实持仓语境下极度稀疏。
2. 当前 `strong-only` held-specific continuation 阈值，在本窗口内完全不触发。
3. 现在的问题不是 held-aware 链路不可用，而是规则口径太苛，导致真实可执行样本几乎没有。
4. 因此，不能把此前“方向上看好 `normal-only`”直接等同为“当前阈值已足够接正式行为”。

更细一点地看：

- 一批 held 样本已经满足：
  - `pullback_quality` 较高；
  - `distribution_risk_score` 较低；
- 但经常卡在：
  - `breadth < 0.70`
- 也有一部分样本是在 breadth 够强时，被 `pullback_quality < 0.45` 卡掉。

这说明：

- `pullback_quality + distribution_risk_score` 作为 continuation 主字段的方向仍然成立；
- 但若继续坚持当前 breadth / pullback 联合阈值，真实生产里很可能长期几乎不动作。

### 12.5 阈值敏感性扫描后的最终判断

在上述 pilot 基础上，已继续完成 `normal` 档 held 样本的阈值敏感性扫描。

扫描结论：

1. `breadth >= 0.70` 确实是主要稀释项之一。
2. 但把 `breadth`、`pullback_quality`、`distribution_risk_score` 适度放松后，收益分布仍未转正。
3. 因此，当前问题不只是“阈值太苛”，而是这段 `2024-05` 到 `2024-06` 的真实 held 样本中，`normal-only continuation` 本身没有表现出稳定正向优势。

代表性放松组合示例：

- `breadth >= 0.60`、`pullback_quality >= 0.40`、`distribution_risk_score <= 0.25`
  - 触发：`4`
  - 未来 `5` 日平均收益：约 `-5.02%`
  - 未来 `5` 日平均最大回撤：约 `-6.76%`
- `breadth >= 0.55`、`pullback_quality >= 0.30`、`distribution_risk_score <= 0.25`
  - 触发：`5`
  - 未来 `5` 日平均收益：约 `-5.39%`
  - 未来 `10` 日平均收益：约 `-4.00%`

最终判断：

- `pullback_quality + distribution_risk_score` 作为 held continuation 候选字段的方向没有被推翻；
- 但当前 `normal-only held continuation` 规则，无论原阈值还是本轮扫描范围内的放松阈值，都还不足以支持正式 `v3.2` 接线；
- 该分支当前应降回候选研究项，不继续占用正式主线。

## 12. 当前建议

- 建议保留本文作为独立研究记录。
- 建议后续所有 `raw vs formal` 研究统一复用这套 research account root。
- 建议当前主线从 `normal-only held continuation` 分支撤回，明确收敛为：
  - 不接该行为到正式 `v3.2`
  - 继续推进更稳的 `仓位管理 / 止盈节奏` 主线证据
  - 候选 continuation 仅保留研究状态
- 建议不要再把主要精力放回正式账户修复或全市场统一放松讨论。

## 13. held-aware 厚窗二次复核补充结论（2026-05-17）

本节只使用历史当天原始数据重算，不直接采用 `round2` 计划内嵌的 `continuation_shadow_v1.structure_readout` 与 `market_breadth_read`。

原因：

- 已确认这类内嵌字段存在 latest 污染风险：
  - `per_symbol[*].structure_readout.source_trade_date` 在整段历史窗口里统一指向 `2026-05-15`；
  - `market_breadth_read.breadth` 也出现整段重复同一读数的现象。
- 因此，后续 held-aware 研究必须改用：
  - 真实 held symbol：来自 paper trading / round2 plan；
  - 当天 structure：`runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json.results.windows[*].symbol_readout_map`；
  - 当天 breadth：`runtime_data/market_breadth_daily_history/*`；
  - 后续收益与回撤：本地 `stock_daily` 历史。

### 13.1 厚窗一：`2025-04-01 ~ 2025-05-30`

本窗口口径：

- sandbox：
  - `runtime_data/held_action_replay_sandboxes/held_pilot_20250401_20250530_overcompressed_followup`
- 只看真实 held symbol；
- 再单独切一层：
  - `eligible_ctx = market_ctx in {normal, strong}`
  - `overcompressed_like = raw return delta > 0 and raw invested ratio delta > 0`

结果：

- 全部正持仓 held observation：`79`
- `eligible_ctx_only`：`31`
- `eligible_ctx_and_overcompressed_like`：`29`

在最关键的 `eligible_ctx_and_overcompressed_like` 子样本里：

- `candidate`：`1`
- `fail_pq_only`：`3`
- `fail_dr_only`：`1`
- `fail_br_only`：`1`
- `fail_multi`：`23`

后续表现：

- `candidate`
  - `5` 日约 `-32.18%`
  - `10` 日约 `-33.01%`
- `fail_pq_only`
  - `5` 日约 `-4.01%`
  - `10` 日约 `+1.91%`
- `fail_dr_only`
  - `5` 日约 `-9.08%`
  - `10` 日约 `+1.30%`
- `fail_br_only`
  - `5` 日约 `-7.01%`
  - `10` 日约 `-10.02%`
- `fail_multi`
  - `5` 日约 `-2.84%`
  - `10` 日约 `-3.92%`

这说明：

1. 这段窗口里，真实 held continuation 候选整体质量偏弱。
2. downstream 即使存在 plan 层压缩，也不是主要压掉了“高质量但只差一个条件”的样本。
3. 不能把问题简化成：
   - `pullback_quality` 太严；
   - 或 `breadth` 太严；
   - 或 `distribution_risk_score` 太严。

### 13.2 厚窗二：`2024-05-07 ~ 2024-06-28`

本窗口口径：

- sandbox：
  - `runtime_data/held_action_replay_sandboxes/normal_only_held_pilot_20240507_20240628`
- 同样使用“历史当天原始数据重算”口径；
- 同样保留 `eligible_ctx_only` 与 `eligible_ctx_and_overcompressed_like` 两层切片。

结果：

- 全部 held observation：`79`
- `eligible_ctx_only`：`76`
- `eligible_ctx_and_overcompressed_like`：`9`

在 `eligible_ctx_only` 里：

- `candidate`：`1`
- `fail_pq_only`：`6`
- `fail_dr_only`：`1`
- `fail_br_only`：`9`
- `fail_multi`：`59`

在最关键的 `eligible_ctx_and_overcompressed_like` 子样本里：

- `fail_pq_only`：`3`
- `fail_br_only`：`1`
- `fail_multi`：`5`
- 没有 `strong`
- 没有稳定正向 `candidate`

后续表现：

- `fail_pq_only`
  - `5` 日约 `-4.68%`
  - `10` 日约 `-8.08%`
- `fail_br_only`
  - `5` 日约 `-4.11%`
  - `10` 日约 `-6.44%`
- `fail_multi`
  - `5` 日约 `-3.53%`
  - `10` 日约 `-4.51%`

这说明：

1. 第二段厚窗仍然没有出现“单条件放宽后样本明显转正”的结构。
2. `fail_multi` 依旧是主导类别。
3. 即使 raw/formal 在 plan 层面对这几天表现出明显差异，也不能直接翻译成“held continuation 应该放宽”。

### 13.3 额外数据就绪说明

尝试把 `2024-01-02 ~ 2024-02-29` 作为第二验证窗时，发现当前 fullscope structure 产物不覆盖该 held symbol 集合。

已确认现象：

- `round2` plan 中确有真实 held symbol；
- 但这些 held symbol 在当前 `structure_intent_fullscope` 对应日期的 `symbol_readout_map` 中缺失。

因此：

- `2024 Q1` 当前不能作为“历史当天原始数据重算”的有效 held 验证窗；
- 原因是研究输入覆盖不足，不是业务本身“无信号”；
- 后续研究必须继续先做数据覆盖检查，再下 held 业务结论。

### 13.4 两段厚窗合并后的当前结论

基于 `2025-04~05` 与 `2024-05~06` 两段厚窗，当前可以把 held-aware 方向结论收敛为：

1. `normal-only held continuation` 当前不只是“阈值太严”。
2. 两段窗口都没有出现“放宽单条件 -> 明显释放高质量 held 续航收益”的稳定证据。
3. `fail_multi` 连续主导，说明真实 held continuation 候选本身质量并不稳。
4. 因此，当前更合理的主线不是继续深挖 held continuation，而是：
   - `止盈节奏`
   - `减仓节奏`
   - 少一点过早卖出
5. `pullback_quality / distribution_risk_score / breadth` 的字段方向仍然有价值，但近期更适合服务：
   - “少卖错”
   - 而不是“多拿很多”
   - 更不是“多买更多”
