文件路径：fix-yk-1.md
文件名：fix-yk-1.md
文件职责：记录本次 Bayes/Kelly 动态仓位分层评估前的只读数据决策、执行边界与验收标准。

# Bayes/Kelly 动态仓位分层评估执行记录

## 结论

- 本次先补齐 `market_breadth_daily` 只读证据，再做 Bayes/Kelly 分层评估。
- 不恢复低置信牛熊标签作为正式仓位开关。
- 不新增第二套仓位主链；后续仍复用 `score_return_calibration -> position_sizing_posterior -> position_sizing_mode_policy`。
- `market_breadth_daily` 只允许作为市场强弱交叉验证和分层评估输入，不得直接改订单、仓位、`cap_factor`、Team Gate、selector registry 或 RL 正式消费者。

## 目标

- 用更可靠的原始事实辅助判断市场强弱：
  - 指数事实：趋势、波动、回撤位置。
  - 市场宽度：全市场上涨、下跌、平盘家数。
  - 个股事实：目标股票的趋势、波动、回撤、成交额。
  - 选股质量：不同 trader 和不同 horizon 的历史有效性。
- 验证 Bayes/Kelly 是否能在强市场提高资金利用率，在弱市场降低仓位和回撤。

## 为什么先补 market breadth

- 现有 MarketEnv 牛熊/五轴标签置信度低，不适合直接接管仓位。
- `market_breadth_daily_last.json` 当前滞后到 2026-03-31，不能代表 2026-05-08 计划日。
- 市场宽度是原始事实，不是未来数据；它回答“当天有多少股票上涨/下跌”，适合做后验分层验证。
- 先补齐 breadth 可以让后续报告判断：
  - 指数涨但大多数股票跌时，是否应降低仓位。
  - 指数、板块、个股共振向上时，Bayes/Kelly 是否值得放大仓位。

## 执行边界

- 允许：
  - 复用 `tools/diagnostics/backfill_market_breadth_daily_history.py`。
  - 输出 `runtime_data/market_breadth_daily_history/` 与 `runtime_data/market_breadth_daily_last.json`。
  - 用于人工复盘、周治理、交易计划 brief 展示和后续只读分层评估。
- 禁止：
  - 不改 TradingPolicy 正式规则。
  - 不改 PositionSizing 正式 enforce 模式。
  - 不接 RL reward、observation、action、label、serving。
  - 不改订单、仓位、Team Gate、selector registry。
  - 不把 backfill 冒充 governed-safe。

## 验收方式

- Docker 预检：
  - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/backfill_market_breadth_daily_history.py --start-day 2026-04-01 --end-day 2026-05-08 --no-write"`
- Docker 正式只读证据刷新：
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/diagnostics/backfill_market_breadth_daily_history.py --start-day 2026-04-01 --end-day 2026-05-08"`
- 刷新后检查：
  - `runtime_data/market_breadth_daily_last.json` 的 `as_of_date` 应到 2026-05-08。
  - `status` 应为 `ready` 或可解释的 `partial`。
  - `no_behavior_change` 应为 `true`。
  - `consumers_forbidden` 应继续包含订单、仓位、cap_factor、RL 等禁止消费者。

## 下一步

- 若 breadth 补齐成功：做 Bayes/Kelly 分层评估报告。
- 若 breadth 补齐失败：不阻塞 Bayes/Kelly 主链，先用指数原始 facts + 个股日线 + 选股质量证据做分层评估，并记录 breadth 缺口原因。

## 数据源准入结论

### 可进入 Bayes/Kelly 分层评估的输入

- `trad_data/unified/raw/stock/stock_daily/daily`
  - 职责：提供目标股票和全市场股票的日线事实。
  - 当前质量：840 个交易日，最新到 2026-05-08；2026-05-08 文件 5491 行，核心字段无空值。
  - 持续更新机制：数据更新调度包含 `stock_daily`，交易计划生成前有 `local_market_data_preflight` 缺失/落后/短历史检查。
  - 消费边界：允许用于目标股票趋势、波动、最大回撤、成交额和一手可执行性检查。
- `runtime_data/market_env_daily_facts_last.json` 及其解引用 CSV
  - 职责：提供指数层面的原始事实和 MarketEnv 概率参考。
  - 当前质量：4 个核心指数均 coverage_ready，逐日 CSV 最新到 2026-05-08，字段包含趋势、波动、回撤、量能、概率诊断。
  - 持续更新机制：daily workflow 中有 `market_env_daily_facts` 任务，MarketEnv 训练完成后同步刷新 daily facts。
  - 消费边界：允许读取原始事实列；低置信 top1 牛熊/五轴标签不得作为正式仓位开关。
- `runtime_data/market_breadth_daily_last.json` 与 `runtime_data/market_breadth_daily_history/`
  - 职责：提供全市场上涨/下跌/平盘家数与 breadth rolling facts。
  - 当前质量：已补到 2026-05-08，status=ready，no_behavior_change=true。
  - 持续更新机制：复用 `tools/diagnostics/backfill_market_breadth_daily_history.py` 和 `build_market_breadth_daily.py`，从本地 `stock_daily` 生成。
  - 消费边界：只允许用于只读分层评估、人工复盘、周治理和 brief 展示，不得改订单、仓位、cap_factor、RL 或 Team Gate。
- `runtime_data/stock_selection_quality_last.json` 与 history
  - 职责：提供 trader / horizon / feature group 的历史选股质量证据。
  - 当前质量：latest 生成于 2026-05-11；history 43 个快照。
  - 持续更新机制：已有 `tools/build_stock_selection_quality_snapshot.py`、weekly rollup、regime slice 工具。
  - 消费边界：允许作为分层评估的先验/解释输入；不得单独替代收益、回撤、成本 A/B 评估。
- `runtime_data/score_return_calibration_last.json`、`runtime_data/position_sizing_posterior_last.json`、`runtime_data/position_sizing_mode_policy_last.json`
  - 职责：Bayes/Kelly 主证据链。
  - 当前质量：窗口到 2026-05-08；mode policy 当前选择 `kelly_cap_only`，原因是 Bayes/Kelly 未满足收益目标。
  - 持续更新机制：`tools/refresh_bayes_evidence_closure.py` 和周治理链路刷新。
  - 消费边界：后续只做分层评估，不直接改正式 enforce。

### 暂不进入仓位评估主输入的来源

- `runtime_data/sector_env_validation_last.json`
  - 原因：仍是 `research_only`；板块成员快照最早仅 2026-03-01，缺真实历史成员生效日期，不能当 governed-safe。
- `trad_data/unified/raw/sector/ths_daily/daily`
  - 原因：虽然 840 个交易日且最新到 2026-05-08，但不是单日问题：
    - 595/840 个文件存在空值，主要集中在 `turnover_rate` 等可选流动性字段；
    - 101/840 个文件的价格涨跌核心字段存在少量空值；
    - 21/840 个文件行数低于 1000，2026-03 到 2026-04 有多个明显不完整快照。
  - 当前读法：价格涨跌类字段可作为旁路诊断；`turnover_rate` 不得作为主验收字段；不完整日不得进入正式仓位评估主输入。
- 低置信 MarketEnv 牛熊/五轴标签
  - 原因：验证报告显示低置信比例高；只能作为诊断，不作为正式交易/RL/仓位消费者。

### 板块数据修复判断

- `sector_env_validation` 对“是否存在行情主线板块”有业务价值，但不是 Bayes/Kelly 第一阶段接管仓位的关键输入。
- `ths_member` 历史不能真实补全：
  - 当前只有 10 个快照，最早 2026-03-01；
  - 文件列只有 `ts_code / con_code / con_name`，没有 `in_date / out_date / start_date / end_date`；
  - 因此不能把 2026-03-01 之前的板块成分历史伪造成真实历史。
- 后续可做的可靠修复：
  - 保持 `weekly_sector_snapshot_update` 每周归档 `ths_index / ths_member`；
  - 用 `archive_sector_snapshot_once.py` 手工补最新快照，避免未来缺口扩大；
  - 对 `ths_daily` 做缺口审计和按交易日重拉，只修真实可下载的当日快照，不插值、不伪造；
  - 只在 `ths_daily` 行数、核心字段、成员快照窗口都达标后，进入 `SectorEnv governed-safe samples v0` 的 tmp/no-write 验证。

## 数据质量前置验收

- 后续 Bayes/Kelly 分层评估开跑前必须检查：
  - 目标评估窗口内 `stock_daily` 交易日完整；
  - 目标股票在 `stock_daily` 中不缺最新行；
  - `market_env_daily_facts` 解引用 CSV 覆盖到计划日；
  - `market_breadth_daily_history` 覆盖到计划日，且 `no_behavior_change=true`；
  - Bayes/Kelly 主证据链窗口不 stale；
  - 禁止用 `sector_env research_only` 或低置信牛熊标签改变正式仓位。

## Bayes/Kelly 只读分层评估结果

- 数据源：
  - `runtime_data/position_sizing_mode_offline_compare_batch_last.json`
  - `runtime_data/position_sizing_mode_offline_compare_history/*.json`
  - `reports/position_sizing_mode_compare/plans_a|plans_b/<window_end>/trading_plan_default.json`
  - `runtime_data/market_breadth_daily_history/*.json`
  - `runtime_data/market_env_daily_facts_last.json` 解引用 CSV
  - `trad_data/unified/raw/stock/stock_daily/daily/*.csv`
- 评估口径：
  - A：`kelly_cap_only`
  - B：`bayes_kelly`
  - 有效窗口：49 个；最近 3 个未成熟窗口 delta 为 `null`，排除。
  - 只读临时聚合，不写正式 latest/history/schema，不改变仓位行为。
- 总体结果：
  - `mean_delta_total_return = -0.000452`
  - `median_delta_total_return = -0.000222`
  - `win_rate_return = 20.41%`
  - `mean_delta_max_drawdown = -0.000916`
  - `drawdown_improve_rate = 14.29%`
  - `mean_delta_trade_count = +0.265`
  - `mean_target_delta_b_minus_a = +0.00466`
- 人话结论：
  - 当前 Bayes/Kelly 版本不是“动态仓位管理器”，更像在部分窗口把目标仓位平均小幅加了约 0.47 个百分点；
  - 它没有稳定做到强市放大赚钱、弱市降低回撤；
  - 因此不能接正式仓位，只能继续作为 shadow/研究证据。
- 分层观察：
  - `breadth_strong>=0.60`：14 窗口，平均收益差 `-0.000834`，胜率 `7.14%`。
  - `breadth_weak<0.45`：22 窗口，平均收益差 `-0.000395`，胜率 `22.73%`。
  - `index_up_near_high`：33 窗口，平均收益差 `-0.000781`，胜率 `24.24%`。
  - `index_down_cross`：12 窗口，平均收益差 `+0.000708`，但胜率仅 `16.67%`，样本不足且不稳定。
  - `score_high>=0.9`：35 窗口，平均收益差 `-0.000284`，胜率 `22.86%`。
  - `stock_mom_strong>=20%`：15 窗口，平均收益差 `-0.000475`，胜率 `6.67%`。
- 停止条件：
  - 在当前证据下禁止把 `bayes_kelly` 切为正式 enforce；
  - 不把低置信 MarketEnv 牛熊/五轴、`sector_env research_only` 或不完整 `ths_daily` 当作补救开关。

## Bayes/Kelly 下一轮改进方向

- 推荐最小改进：
  - 不直接全局放大仓位；
  - 先做 `Bayes/Kelly sizing overlay v0` 的 no-write 仓位缩放候选：
    - 市场宽度强但个股已大涨/高波动/大回撤时，不继续机械放大仓位；
    - 市场宽度弱或指数下穿时，只允许压低仓位上限或保持，不允许因单个高分信号盲目放大；
    - 高分信号只作为必要条件，不作为充分条件；
    - 放大仓位必须同时满足：分数高、历史 edge 为正、个股波动/回撤不过热、市场宽度或指数事实不冲突。
- 验收方式：
  - 仍用 `position_sizing_mode_offline_compare` 同一批 52 窗口复评；
  - 主指标：平均扣费后收益差；
  - 安全底线：最大回撤不得明显恶化、交易成本和换手不得显著增加；
  - 分层指标：强市场资金利用率提高，弱市场回撤下降。

## 价格/风险比接入评估

- 结论：
  - 支持把目标股票当前价格和历史价格纳入 Bayes/Kelly 动态仓位参考；
  - 但不建议做成“价格便宜就买、价格贵就卖”的规则；
  - 更适合做 `price_risk_gate`：判断当前股价状态是否允许 Bayes/Kelly 加仓，或是否必须缩小/禁止加仓。
- 可复用数据：
  - `trad_data/unified/raw/stock/stock_daily/daily/*.csv`
  - 字段：`open / high / low / close / pct_chg / volume / amount`
  - 当前本地数据足够计算：近 5/10/20/60 日收益、近 20/60 日波动、距离 20/60 日高点回撤、距离 20/60 日低点反弹、相对 20 日均线偏离、近 20 日平均成交额。
- 人话解释：
  - “性价比”不等于价格绝对低；
  - 对股票来说更有用的是：
    - 是否已经短期涨太多；
    - 是否离高点太远，说明趋势破坏；
    - 是否波动太大，容易回撤；
    - 是否成交额太低，买卖冲击成本高；
    - 是否只是反弹过猛，而不是稳健趋势。
- 只读分层观察：
  - 当前粗略 `price/risk` 健康桶没有稳定收益优势：
    - `rr_healthy`：20 窗口，平均收益差 `-0.000455`，胜率 `10%`；
    - `boost + rr_healthy`：17 窗口，平均收益差约 `-0.000076`，胜率 `11.76%`。
  - 因此不能把“价格/风险比健康”直接作为加仓充分条件。
  - 更适合的用法是反向护栏：
    - 深回撤、趋势破坏、高波动、短期过热、成交额不足时，禁止或缩小 Bayes/Kelly 加仓。
- `price_risk_gate v0` 候选规则：
  - 允许加仓的必要条件：
    - `policy_entry_score >= 0.90`；
    - 近 20 日收益不过热，默认不超过 `30%`；
    - 距 60 日高点回撤不深，默认不低于 `-20%`；
    - 近 20 日年化波动不过高，默认不超过 `80%`；
    - 近 20 日平均成交额达到最低流动性要求；
    - 市场宽度或指数事实不冲突。
  - 禁止加仓/缩小加仓的候选条件：
    - 近 20 日收益过高且距离 20 日低点反弹过猛；
    - 距 60 日高点回撤超过 `20%`；
    - 近 20 日年化波动超过 `80%`；
    - 价格低于 20 日均线且市场宽度偏弱；
    - 成交额不足导致一手/冲击成本风险上升。
- 验收方式：
  - 先做 no-write 模拟，不接正式仓位；
  - 同一批 52 窗口复评；
  - 主指标必须看扣费后收益和最大回撤；
  - 辅助指标看平均仓位、交易成本、换手、买入成交金额和一手过滤。

## Bayes/Kelly Sizing Overlay v0 只读诊断契约

### 全局架构分工

- 4 个 Trader / RL：
  - 职责：输出标的、方向、动作意图和原始目标仓位。
  - 正式语言：`local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders`。
  - 人话：它们回答“想买谁、想持有谁、想减谁、紧不紧急”。
- Team Gate：
  - 职责：融合 4 个 Trader 的团队权重和冲突。
  - 人话：它回答“多个交易员意见不一致时，谁的话权重大一点”。
- Bayes/Kelly PositionSizing：
  - 职责：根据历史证据、后验胜率/收益和风险事实，对 Trader/RL 给出的目标仓位做科学缩放。
  - 允许输出：`scale_up / keep_or_cap / scale_down / cash_cap / watch_only` 这类仓位缩放解释，以及候选目标仓位。
  - 禁止输出：买入、卖出、止盈、清仓等 Trader/RL 动作信号。
  - 人话：它是资金分配官，不是第 5 个交易员。
- TradingPolicy：
  - 职责：账户级执行保护，包括现金、换手、仓位曲线、一手可执行性、止损/止盈执行约束。
  - 人话：它回答“今天账户风险和交易成本是否允许这么做”。
- 订单层：
  - 职责：把最终目标仓位转换成可执行订单，并处理 A 股一手、T+1、停牌、涨跌停等现实限制。

### 业务流程

- Step 1：4 个 Trader / RL 生成候选信号与原始动作意图。
- Step 2：Team Gate 融合多 Trader 意见，形成 team/default plan 的候选目标。
- Step 3：Bayes/Kelly sizing overlay 只缩放目标仓位：
  - `scale_up`：证据强，允许比基线多配一点仓位；
  - `keep_or_cap`：信号可以保留，但仓位不放大或封顶；
  - `scale_down`：风险较高，只压低仓位，不声称发出卖出动作；
  - `cash_cap`：弱市场提高现金比例，降低组合仓位上限；
  - `watch_only`：只解释风险，不改变 Trader/RL 动作。
- Step 4：TradingPolicy 做账户级执行护栏，尤其是高仓位提高买入分数要求、低仓位避免资金长期闲置。
- Step 5：订单层生成最终订单。

### 设计边界

- 业务目标：
  - 牛市/强市场允许 Bayes/Kelly 放大仓位；
  - 熊市/弱市场缩减组合目标仓位或提高现金上限；
  - 仓位越高，买入质量要求越高；
  - 仓位低但信号质量高、市场和价格事实不冲突时，提高资金利用率；
  - 所有输出都必须是仓位缩放解释，不得变成新的交易动作源。
- 本轮定位：
  - 新增 `tools/diagnostics/evaluate_bayes_kelly_sizing_overlay_v0.py`。
  - 只读复用 `position_sizing_mode_offline_compare`、A/B 计划、`market_breadth_daily_history` 和 `stock_daily`。
  - 不写正式 latest/history/manifest；默认只 stdout，可选输出到 `runtime_data/tmp/`。
  - 不接订单、仓位、RL、Team Gate、TradingPolicy 正式规则或 PositionSizing enforce。
- 规则边界：
  - `scale_up`：Trader/RL 已有正向仓位意图，且分数高、市场强、个股价格/风险不过热不过弱，才允许放大。
  - `keep_or_cap`：Trader/RL 意图保留，但市场弱、价格过热、趋势破坏、高波动、流动性不足或分数不够时，仓位不放大或封顶。
  - `scale_down`：价格趋势破坏、高波动或弱市风险较高时，只压低候选目标仓位，不直接发出卖出动作。
  - `cash_cap`：市场宽度很弱且个股状态冲突时，提高现金比例/降低组合目标上限，不直接发出清仓动作。
  - `watch_only`：短期涨幅和反弹过猛时只做观察解释，不直接伪造成止盈收益。
- 验收方式：
  - Docker 运行脚本必须能输出窗口数、信号数、缩放解释计数、理论目标仓位变化和原 A/B 收益/回撤对照。
  - 第一版不得宣称真实收益改善；只回答“仓位缩放是否按业务目标把风险和机会分出来”。
  - 若分类结果合理，下一步再生成隔离 plan root 做正式离线收益/回撤复评。
- 停止条件：
  - 若输出显示大多数加仓都被价格/市场护栏拦截，说明当前 Bayes/Kelly 更像“噪声加仓器”，不得接正式仓位。
  - 若强市场中 `scale_up` 样本极少，说明缺少可放大证据，优先查 Bayes posterior 和 selector 质量，不继续堆规则。
  - 若弱市场无法识别 `scale_down` 或 `cash_cap`，说明还不能满足“熊市保护账号”的业务目标。

## 交易日历口径修正与证据闭环结果

- 自然周五缺口复核：
  - 之前用自然日周五检查时，误报 `2025-10-03 / 2026-01-02 / 2026-02-20 / 2026-05-01` 还有缺口。
  - 交易日历确认这 4 天均为非交易日，因此不应要求生成 trading plan。
  - `tools/replay_weekly_offline_eval_history.py` 已按交易日历选取每个有交易日 ISO 周的最后一个可用计划日，属于复用既有机制，不新增第二套证据链。
- 严格周度 replay：
  - 命令未使用 `--allow-missing-weeks`。
  - 结果：52 个交易周全部 replay 成功，`weekly_evidence_progress_last.json` 显示 `unique_iso_weeks=52`、`weeks_remaining=0`。
- Bayes/Kelly 主证据链刷新后卡点：
  - `score_return_calibration_last.json` 仍为 `insufficient_calibration_data / too_few_total_samples`。
  - 样本数：`n_samples_total=155`，`samples_by_horizon={"5":98,"20":57,"60":0}`。
  - 主要跳过原因包括：`policy_carry_forward_without_score=33`、`missing_calendar=12`、`exit_day_in_future=9`、`missing_price=1`。
  - 初次刷新时 `position_sizing_posterior_last.json` 为 `insufficient_posterior_data / too_few_windows_per_trader`，原因是较新的周度薄 replay 报告覆盖了同窗口较早但有效的 trader/horizon 样本。
  - 已修复 posterior 读取口径：同一 `window_end`、同一 `trader_type × horizon` 优先选择能提取有效 edge 样本的报告。
  - 修复后 `position_sizing_posterior_last.json` 为 `success / ok`，`ready_for_governed_enforce=true`，4 个 trader 均 ready，`ready_horizons=[5,20,60]`。
- Mode policy 口径修复：
  - 发现 `position_sizing_mode_policy` 会默认读取 `runtime_data/position_sizing_mode_offline_compare_batch_last.json`；若该文件刚被 overlay 对比覆盖，会把 `bayes_kelly -> bayes_kelly_sizing_overlay_v0` 的结果误读成 `kelly_cap_only -> bayes_kelly`。
  - 已在 `position_sizing_mode_policy_service` 增加 compare batch 模式匹配护栏：实际 `mode_a/mode_b` 与 policy 期望不一致时，必须 degraded 并 fail-closed 到 `kelly_cap_only`。
  - 当前 `position_sizing_mode_policy_last.json` 已修正为 `partial_error / compare_batch_mode_mismatch`，不再把 overlay 结果冒充 Bayes/Kelly 正式接管依据。
- 人话结论：
  - 补周问题已经解决；posterior 证据读取问题也已修复。
  - 当前不能让 Bayes/Kelly 正式接管仓位；剩余真实阻塞集中在 `score_return_calibration` 样本不足。
  - 下一步应聚焦校准样本口径：当前 5d 有 98 个样本、20d 有 57 个样本、60d 为 0；如果继续要求单 horizon 200 个样本，周度 default 计划很难在短期内 ready。
