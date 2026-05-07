# 文件路径：fix-menv-1.md
# 文件名：fix-menv-1.md
# 文件职责：记录 MarketEnv / SectorEnv 准确性专项评估、正向结论、数据缺口根因与后续最小闭环待办。

# fix-menv-1：MarketEnv / SectorEnv 准确性专项

## 结论小结（北京时间 2026-05-04）

- 当前目标：让大盘环境、板块环境判断更准确，并确认它们是否能为 RL 输入、trader 权重和最终交易计划提供有用证据。
- 当前正向结论：MarketEnv 从 `990.md` 单指数基线扩展到 4 指数后，语义一致率从约 `14.95%` 提升到均值约 `24.47%`，转折捕获从 `0%` 提升到约 `6.84%`。
- 当前边界：低置信度均值仍约 `85.83%`，所以该结论应进入“候选正向证据 / 后续利用待办”，但不得直接升级为强 RL 输入、仓位/订单裁决或硬门禁。
- 当前数据根因：自动日更的 date snapshot 已包含 6 个默认指数；MarketEnv 读取的 symbol 文件存在日期格式混合与同步缺口，导致部分新指数数据没有被 MarketEnv 正确吃到。
- 当前标签质量证据：低波吸收错配均值约 `82.22%`，短状态段比例约 `55.26%`，3 日无前视候选平滑可把翻转率降低约 `11.37` 个百分点，但语义一致率只提升约 `0.72` 个百分点。
- 当前主责口径：MarketEnv 首要考核是“市场环境判断是否准确、表达是否清晰、状态是否稳定”；未来收益、回撤、波动只能作为辅助交叉验证，不能作为主责指标。
- 推荐处理：继续只做候选标签映射 / 平滑对照，不直接改正式 RL observation、订单、仓位或交易裁决。

## 业务目标

- 人话目标：不要只让系统说“今天低波/上涨/下跌”，而是让环境判断能回答“当前市场更适合谁出手、风险在哪、是否值得给 RL 或交易计划更高权重”。
- 炒股收益关联：
  - 更准确的大盘环境可减少 RL 在错误市场阶段学错动作。
  - 更准确的板块环境可减少选股和 trader 权重被短期噪音误导。
  - 更稳定的状态输出可降低频繁切换带来的过度交易风险。

## 当前证据

- `000001.SH / 000300.SH / 000905.SH / 000852.SH` 多指数验证已能跑通。
- 多指数覆盖后有明确正向改善，但还不足以正式放权。
- 从 `990.md` 早期基线到当前正式 `scheduler` 复核的主责指标变化：
  - 语义一致率：`14.95%` → `24.47%`，有改善，但仍偏低。
  - 转折捕获率：`0%` → `6.84%`，从完全没抓到变成少量抓到，但仍弱。
  - 低置信度率：`79.31%` → `85.83%`，没有改善，反而更高；说明多指数覆盖后系统更诚实地暴露“不确定”。
  - 状态稳定性：早期单指数 `flip_rate=17.01%`、平均连续 `5.85` 天、中位连续 `2` 天；当前多指数均值 `short_run_le_2d_rate=55.26%`，说明短状态段仍偏多。
  - 多指数分歧率：当前均值 `24.01%`，说明 A 股大盘不能再只看上证指数，沪深300/中证500/中证1000 会给出不同环境侧面。
- 主责结论：准确率和转折捕获有正向改善；表达清晰度已有 `label_quality_candidate_review / market_env_primary_judgment_metrics` 等只读字段辅助解释；但低置信度、低波吸收错配和短状态段问题仍未解决。
- 最新主责诊断短摘要：
  - `tools/diagnostics/build_market_env_validation.py --no-write` 已输出 `market_env_primary_judgment_review`。
  - 4 个指数共同 blocker 为：`semantic_agreement_low`、`turn_capture_weak`、`low_volatility_absorption`、`short_state_runs`。
  - 报告已显式标记 `future_return / future_max_drawdown / future_volatility` 为 `auxiliary_metrics_only`，避免把收益、回撤、波动误当 MarketEnv 主考核。
- 最新 `low_volatility` 映射候选复核：
  - `tools/diagnostics/build_market_env_validation.py --no-write` 已输出 `low_volatility_mapping_review`。
  - 低波吸收的最大来源是 `neutral`，不是趋势：`000001.SH=45.75%`、`000300.SH=47.83%`、`000905.SH=53.51%`、`000852.SH=60.51%`。
  - `trend_up/trend_down/high_volatility` 也被吸收，但属于次级问题；当前第一优先应复核“低波 vs 中性震荡”的边界表达。
  - `low_volatility_proxy_remap_readonly` 仍只能证明当前标签桶过宽，因为它使用语义代理做诊断重映射，不能直接作为正式标签规则。
- 最新“低波 vs 中性震荡”边界候选：
  - `low_volatility_mapping_review.low_volatility_vs_neutral_boundary_review` 已新增只读字段，专门对比 `neutral_absorption_profile` 与 `true_low_volatility_profile`。
  - 该字段输出趋势强度、置信度、60 日高位回撤、60 日低位反弹、RSI 5 日变化的差异，帮助解释低波桶里哪些样本更像中性震荡。
  - 候选表达仅为 `calm_neutral / low_volatility_trend_up / low_volatility_trend_down / low_volatility_range` 的诊断读法；仍显式标记 `must_not_read_as=formal_label_mapping_change / rl_observation_change / trading_decision_change / team_gate_or_position_sizing_signal`。
  - `label_quality_candidate_review.candidate_comparison` 已新增 `low_volatility_boundary_expression_readonly`，把上述 4 个表达放进同一套只读候选对照，输出语义一致率、翻转率、短状态段、低波吸收错配率和辅助未来收益/回撤/波动。
  - `label_quality_candidate_review.candidate_comparison` 已新增 `low_volatility_boundary_expression_trailing_3d_readonly`，用于验证“边界表达 + 3 日无前视平滑”是否能同时改善表达清晰度和状态稳定性。
  - 最新 4 指数 no-write 复核：组合候选相对未平滑边界候选，语义一致率小幅下降，但翻转率和短状态段显著下降；低波吸收错配从 `0.0` 回升到约 `14.47%~16.67%`，说明它是“稳定性候选”，不是可直接替换正式标签的无代价方案。
    - `000001.SH`：语义一致率 `0.7165`，翻转率 `0.1162`，短状态段 `0.2857`，低波吸收错配 `0.1447`。
    - `000300.SH`：语义一致率 `0.6866`，翻转率 `0.1198`，短状态段 `0.3663`，低波吸收错配 `0.1667`。
    - `000905.SH`：语义一致率 `0.5472`，翻转率 `0.0969`，短状态段 `0.3659`，低波吸收错配 `0.1633`。
    - `000852.SH`：语义一致率 `0.4934`，翻转率 `0.0754`，短状态段 `0.2500`，低波吸收错配 `0.1591`。
  - 当前结论：可以继续只读验证“表达更清楚”是否带来语义一致率提升、低波吸收错配下降和短状态段下降；在这些指标未稳定改善前，不进入正式标签或 RL 接线。
  - `label_quality_historical_window_comparison` 已新增 `boundary_expression_trailing_3d_delta_vs_boundary_expression`，按 `60 / 120 / 252` 交易日窗口比较组合候选相对未平滑边界候选的语义一致率、翻转率、短状态段和低波吸收错配变化。
  - 最新历史窗口结论：12 个指数×窗口组合里，组合候选的翻转率全部下降，短状态段比例全部下降；语义一致率在 `000905.SH / 000852.SH` 的短窗口持平或小幅提升，在 `000001.SH / 000300.SH` 多数窗口小幅下降；低波吸收错配在部分 252 日窗口和 `000300.SH` 窗口回升，短窗口样本不足时该项为 `null`。
  - 人话结论：组合候选“更稳”已被多窗口支持，但“更准且无低波代价”未被证明；当前只能继续只读观察，不能作为正式标签替换。
- `trad_data/unified/raw/index/daily/20260430_index_daily.csv` 已包含 `000001.SH / 399001.SZ / 000300.SH / 000905.SH / 399006.SZ / 000852.SH`。
- `000300.SH_daily.csv / 000905.SH_daily.csv / 000852.SH_daily.csv` 的 symbol 文件存在 `YYYY-MM-DD` 与 `YYYY-MM-DD 00:00:00` 混合格式，当前 MarketEnv 日期解析会误丢 timestamp-like 行。
- 修复后复核：
  - 已用本地 date snapshot 受控回填 `2026-01-27` 到 `2026-04-30` 的 6 个默认指数 symbol 文件。
  - `scheduler` 正式写入视图中，`000001.SH / 000300.SH / 000905.SH / 000852.SH / 399001.SZ / 399006.SZ` 均可读到 `2026-04-30`，坏日期数为 `0`；后续同步逻辑已补 date-only 写入，避免 raw symbol 文件继续混入 `YYYY-MM-DD 00:00:00`。
  - 注意：`scheduler_iofast` 是重 I/O 只读/快照视图，刚回放后可能仍读到旧 raw symbol 文件；正式写入确认以 `scheduler` 为准，正式验证报告可在 `scheduler` 或刷新后的 `scheduler_iofast` 中复核。
  - 重新刷新 4 指数 MarketEnv daily facts 后，4 个目标指数均 `coverage_ready=true`，`trade_date_max=2026-04-30`。
  - `scheduler` 多指数 no-write 验证结果：`semantic_agreement_rate_mean=0.2447`，`turn_capture_rate_mean=0.0684`，`low_confidence_rate_mean=0.8583`，`multi_index_divergence_rate_mean=0.2401`。
- 标签质量候选复核：
  - 已在验证报告中新增 `label_quality_candidate_review`，状态为 `candidate_observing`，路径为 `readonly_or_zero_behavior`。
  - 多指数 no-write 验证结果：`label_quality_low_volatility_absorption_mismatch_rate_mean=0.8222`，`label_quality_short_run_le_2d_rate_mean=0.5526`，`label_quality_smoothing_semantic_delta_mean=0.0072`，`label_quality_smoothing_flip_rate_delta_mean=-0.1137`。
  - 结论：标签有明显噪声和低波吸收问题，平滑能降噪但不能单独解决语义准确率问题。
- 候选标签 walk-forward 风格只读对照：
  - 已在 `label_quality_candidate_review.candidate_comparison` 中比较现行标签、3 日无前视平滑标签、`low_volatility` 代理重映射候选。
  - 已补齐候选边界字段：每个候选均显式带 `apply_path=readonly_or_zero_behavior`、`facts_only=true`、`must_not_read_as`，避免被误读为正式标签、RL observation、交易裁决或 Team Gate 信号。
  - 已补齐候选未来风险分层：短摘要不只看未来 5/10/20 日收益，也同步暴露最大回撤和波动均值，便于判断“环境更稳”是否同时体现在赚钱与风险两端。
  - 已补齐候选历史窗口对照：同一指数历史内按最近 `60 / 120 / 252` 个交易日输出平滑候选相对现行标签的语义一致率、翻转率、短状态段变化，仍保持 `readonly_or_zero_behavior`。
  - 最新 4 指数 no-write 窗口复核：`000001.SH / 000300.SH / 000905.SH / 000852.SH` 的 `60 / 120 / 252` 交易日窗口里，3 日无前视平滑的 `flip_rate_delta` 全部为负，`short_run_le_2d_rate_delta` 全部为负；语义一致率变化很小且有正有负。人话结论：降噪证据更稳，但“更准”仍未被充分证明。
  - 4 指数 no-write 均值：
    - 现行标签：`semantic_mean=0.2428`，`flip_mean=0.1824`，`short_run_le_2d_mean=0.5544`；20 日收益均值较高环境为 `high_volatility=0.0270`、`trend_up=0.0263`、`trend_down=0.0260`。
    - 3 日无前视平滑：`semantic_mean=0.2494`，`flip_mean=0.0682`，`short_run_le_2d_mean=0.2526`；20 日收益均值较高环境为 `trend_up=0.0599`、`trend_down=0.0260`、`high_volatility=0.0259`。
    - `low_volatility` 代理重映射：`semantic_mean=0.6295`，`flip_mean=0.2076`，`short_run_le_2d_mean=0.5668`；20 日收益均值较高环境为 `trend_up=0.0283`、`trend_down=0.0216`、`high_volatility=0.0132`。
  - 结论：平滑候选对“少翻转、少短段”有明确收益，且 `trend_up` 的 20 日收益分层更清晰；`low_volatility` 代理重映射语义分数明显更高，但因为使用语义代理做诊断重映射，不能读作可直接上线的正式标签规则。
  - 当前仍保持 `readonly_or_zero_behavior`，不得改变正式 MarketEnv 标签、RL observation、reward、action、label、订单、仓位或 Team Gate 裁决。

## 当前边界

- 本专项当前属于 `readonly_or_zero_behavior`。
- 禁止把当前正向改善包装成正式赚钱突破。
- 禁止直接改 RL 正式 observation、reward、action、label、订单、仓位或 Team Gate 正式裁决。
- 后续若申请改变正式交易行为，必须重新进入 `bounded_responsibility_transfer` 或 `capital_behavior_change` 证据链。

## 待办

- 已完成：修复 index_daily symbol 文件对 date snapshot 的增量同步，避免自动日更拿到 6 指数快照后，MarketEnv 仍读取旧 symbol 文件。
- 已完成：修复 MarketEnv 指数日线日期解析，兼容 `YYYY-MM-DD 00:00:00` 这类 timestamp-like 日期。
- 已完成：修复 index_daily 批量 date snapshot 回放入口，避免历史回放漏掉 `INDEX_DAILY` 后出现 `processed_trade_dates=0` 的假成功。
- 已完成：用 Docker 定向验证：
  - `python -m py_compile` 覆盖改动文件与测试；
  - `pytest -q -o addopts=''` 覆盖 MarketEnv 日期解析和 index_daily dual-storage；
  - `ruff check` 覆盖改动文件。
- 已完成：进入标签质量候选改造，不直接改正式交易行为。
  - 复核 `low_volatility` 吸收情况；
  - 复核状态持续天数和短状态段比例；
  - 输出 3 日无前视 trailing majority 候选平滑对照；
  - 将候选字段接入 `tools/diagnostics/build_market_env_validation.py --no-write` 摘要。
- 已完成：只读候选标签对照闭环。
  - 复用 `generate_market_env_validation_report`，未新建第二套评估主链；
  - 对现行标签、3 日无前视平滑标签、`low_volatility` 代理重映射候选输出语义一致率、翻转率、短状态段比例和未来 5/10/20 日收益分层；
  - `tools/diagnostics/build_market_env_validation.py --no-write` 已输出 `label_quality_candidate_comparison` 摘要；
  - 单测已覆盖候选字段和 `readonly_or_zero_behavior` / `must_not_read_as` 边界。
- 已完成：主责诊断表达收敛。
  - 每个指数输出 `primary_judgment_review`，专门回答 MarketEnv 自己是否判得准、说得清、状态稳；
  - 转折点报告新增 `missed_turn_samples`，便于复核是完全漏抓还是离真实转折太远；
  - 短摘要新增 `market_env_primary_judgment_review`，把主责 blocker 和下一步候选动作直接暴露出来。
- 已完成：`low_volatility` 标签映射候选复核。
  - 每个指数输出 `low_volatility_mapping_review`，按语义代理拆解低波吸收来源；
  - 输出 dominant absorbed proxy、趋势方向分布、波动状态分布、趋势强度、置信度、60 日高低位、RSI 5 日变化；
  - 明确标记 `must_not_read_as=formal_label_mapping_change / rl_observation_change / trading_decision_change`。
- 已完成：“低波 vs 中性震荡”边界候选复核。
  - 在现有 `low_volatility_mapping_review` 下新增 `low_volatility_vs_neutral_boundary_review`，未新增第二套评估主链；
  - 输出 neutral 吸收样本与真实 low_volatility 样本的画像差异；
  - 输出 `calm_neutral / low_volatility_trend_up / low_volatility_trend_down / low_volatility_range` 只读候选表达；
  - 在现有 `candidate_comparison` 中新增 `low_volatility_boundary_expression_readonly` 候选，用同一套指标判断拆分表达是否真的更清楚；
  - 在现有 `candidate_comparison` 中新增 `low_volatility_boundary_expression_trailing_3d_readonly` 候选，用同一套指标判断“拆分表达 + 3 日无前视平滑”是否能减少短状态段和翻转；
  - 当前组合候选结论：降噪效果明确，但低波吸收错配有回升，仍只能作为 `candidate_observing`，不得进入正式标签或 RL 接线。
  - 已在历史窗口对照中新增组合候选相对边界候选的稳定性 delta，下一步优先用窗口结果判断这个取舍是否稳定。
  - 历史窗口复核后，组合候选稳定降低翻转率和短状态段，但低波吸收错配回升仍是主要代价；下一步若继续，只能先只读复核转折捕获和低置信度是否同步改善。
  - 最新只读扩展：候选对照新增 `turning_points` 与 `low_confidence_boundary_review`，用于判断组合候选是否牺牲转折捕获、增加假转折，或把低置信度不确定样本伪装成更可靠；该字段只读、facts-only，不改变正式标签。
  - 最新转折/低置信度复核结论：组合候选相对未平滑边界候选，假转折率在 `000001.SH / 000300.SH / 000905.SH` 下降，但 `000852.SH` 仍偏高；转折捕获在 `000300.SH` 小幅改善、`000905.SH` 持平、`000001.SH / 000852.SH` 下降，其中 `000852.SH` 从 `0.4286` 降到 `0.1429`；低置信度率不变，但低置信度区间的 proxy mismatch / harmful rate 多数小幅上升。人话结论：组合候选更稳，但有“抹平拐点、掩盖不确定”的代价，不能进入正式标签或 RL 接线。
  - 最新 `000852.SH` 追因字段：`candidate_comparison.boundary_expression_trailing_3d_turning_delta_vs_boundary_expression` 已记录组合候选相对边界候选的捕获率差值、漏转折差值、预测转折差值和新增漏掉转折样本；用途仅是解释“为什么更稳但漏拐点”，不得作为正式标签替换依据。
    - `000852.SH` no-write 追因：`capture_rate_delta=-0.2857`、`captured_count_delta=-4`、`missed_count_delta=4`、`predicted_count_delta=-33`、`false_positive_rate_delta=0.0132`；新增漏掉转折样本包括 `2023-11-21`、`2025-02-21`、`2026-01-05`。人话：它少报了很多转折，但少报里混进了真实拐点，不适合作为正式替换。
  - 本轮新增只读候选：`low_volatility_boundary_expression_turn_guarded_smoothing_readonly`。
    - 设计意图：以 `low_volatility_boundary_expression_readonly` 为主，只在非转折风险区复用 3 日 trailing majority 降噪；遇到趋势方向变化、RSI 急变、60 日高低位快速切换、低置信度或波动状态切换时保留原候选表达。
    - 字段边界：该候选仍固定 `apply_path=readonly_or_zero_behavior`、`facts_only=true`，并标记不得读作正式标签映射、RL observation、交易决策或 Team Gate / 仓位信号。
    - 验收读法：主看 `semantic_agreement_rate / turn_capture_rate / turn_false_positive_rate / missed_count / newly_missed_turn_samples / low_confidence_proxy_mismatch_rate / low_confidence_harmful_rate / flip_rate / short_run_le_2d_rate / low_volatility_absorption_mismatch_rate`；未来收益、回撤、波动只做辅助交叉验证。
  - no-write 复核结论：相对未平滑边界候选，该候选在 4 个指数上未新增漏掉真实转折，`capture_rate_delta=0.0`、`missed_count_delta=0`、`newly_missed_turn_samples=[]`；但低置信度 harmful rate 均小幅上升，且语义一致率、低波吸收错配和短状态段改善不足。
  - 当前处置：触发“低置信度 harmful rate 上升”停止条件；保留为只读研究证据，不进入正式标签、RL observation、reward、action、label、订单、仓位或 Team Gate 接线，也不作为下一轮主候选继续包装。
  - 本轮转向：不再继续调平滑强度，新增 `market_state_axis_review` 和 `market_sector_state_framework_review` 只读字段。
    - 识别框架：趋势方向、趋势质量、波动状态、60 日高低位位置、转折风险、置信度分轴表达；市场宽度 / 板块方向只作为旁证，不替代 MarketEnv 标签。
    - 人话：先判断市场往哪边走，再判断这股劲强不强、波动大不大、位置靠近高位还是低位、是不是临近变盘；板块和个股宽度只帮忙确认，不直接变成仓位或订单。
    - 备选方案评估：暂不新开 SectorEnv 独立候选主线；当前优先把 MarketEnv 多轴事实读清楚，再用已有 `market_breadth_daily` 的 `sector_direction` 做只读交叉验证。
  - 最新只读扩展：`market_state_axis_review.historical_window_stability` 按 `60 / 120 / 252` 交易日窗口输出低置信度率、语义代理错配率、转折风险上下文比例、短状态段比例、正式标签/语义代理/波动状态分布。
  - 验收读法：如果某个指数在多个窗口持续低置信、持续错配或持续 turn context 高，说明当前 MarketEnv 不应被接成强 RL 输入或仓位信号；应先修状态事实表达。
  - 本轮最小闭环：`market_state_axis_review.historical_window_stability.windows[].axis_driver_breakdown` 新增只读追因字段。
    - 输出 `driver_priorities` / `top_driver_axis`，用于回答低置信、语义错配、短状态段、转折风险、波动标签冲突哪个轴更像主因。
    - 输出 `uncertainty_reason_breakdown`，用于解释低置信、错配、转折上下文是否叠加出现。
    - 输出 `semantic_mismatch_breakdown`，用于追 `low_volatility / neutral / high_volatility / trend_up` 等错配集中在哪些组合。
    - 输出 `volatility_label_conflict_review`，用于追低波/高波标签和波动状态事实是否冲突。
    - 边界：全部仍是 `readonly_or_zero_behavior` 与 `facts_only=true`，只能作为诊断或未来 `bounded_responsibility_transfer` 候选评审输入，不得读作正式标签映射、RL observation、交易决策或 Team Gate / 仓位信号。
  - 本轮继续收敛：新增 `market_state_axis_review.historical_window_stability.multi_window_axis_driver_summary` 与顶层 `multi_index_axis_consensus_review`。
    - `multi_window_axis_driver_summary`：把同一指数 60 / 120 / 252 日窗口的 `top_driver_axis`、均值、持续 high/severe 轴和错配组合汇总，避免只看单窗口。
    - `multi_index_axis_consensus_review`：把 4 指数的主因汇总成跨指数共识，回答主因是否稳定集中在语义错配、低置信或波动标签冲突。
    - 边界：只用于定位 MarketEnv 准确性短板；不得读作正式标签映射、RL observation、交易决策或 Team Gate / 仓位信号。
  - 本轮语义错配追因：在 `multi_window_axis_driver_summary` 下新增 `semantic_mismatch_window_rows` 和 `semantic_mismatch_pair_summary`，在 `multi_index_axis_consensus_review` 下新增 `semantic_mismatch_pair_consensus`。
    - 用途：回答错配是否集中在 `low_volatility -> neutral/high_volatility`、`neutral -> high_volatility/trend_up` 等组合。
    - 人话：不是只知道“错了”，而是知道“系统把什么市场说成了什么市场”。
    - 边界：只读诊断，不直接生成正式标签规则；若未来申请进入 RL 或交易链，必须另走 `bounded_responsibility_transfer` 或更高证据链。
  - 本轮事实画像闭环：新增 `market_state_axis_review.historical_window_stability.semantic_mismatch_fact_profile`，并在 `multi_index_axis_consensus_review.semantic_mismatch_fact_profile` 与 no-write 摘要中暴露。
    - 用途：对高频语义错配组合输出样本画像，包括 `sample_count`、趋势强度均值/中位数、置信度均值/中位数、低置信率、波动状态分布、60 日高位回撤均值/中位数、60 日低位反弹均值/中位数、转折上下文比例、短状态段比例。
    - 边界：固定 `apply_path=readonly_or_zero_behavior`、`facts_only=true`，并标记不得读作正式标签映射、RL observation、交易决策或 Team Gate / 仓位信号。
    - no-write 4 指数复核：`low_volatility -> neutral` 是最稳定画像之一，4 指数样本分别为 `264 / 242 / 145 / 118`；低置信率分别约 `72.35% / 80.17% / 88.97% / 89.83%`，其中 `000300.SH / 000905.SH / 000852.SH` 的波动状态以 `medium` 为主，说明它更像“中性事实被低波标签吸收”，不是纯低波事实。
    - no-write 追因补充：`trend_down -> high_volatility` 在 `000852.SH / 000905.SH` 的全历史画像低置信率约 `93.81% / 100%`，波动状态多为 `medium` 而非 `high`；说明这类错配不仅是趋势 vs 高波问题，还叠加了低置信和波动事实边界不清。
    - 人话结论：新增字段能解释“错配样本长什么样”，不只是重复统计错配数量；但它仍只支持下一轮做只读边界表达/特征复核，不支持直接改正式标签。
  - 本轮继续收敛：`multi_index_axis_consensus_review.semantic_mismatch_fact_profile.pair_summary` 新增跨指数同一错配组合画像汇总。
    - 用途：把同一种错配在多个指数上的画像合成一行，直接比较样本量、指数覆盖、低置信率、波动状态分布、60 日位置、转折上下文和短状态段。
    - no-write 4 指数聚合读数：`low_volatility -> neutral` 覆盖 4 指数、`sample_count=769`、低置信率约 `80.62%`、波动状态分布 `medium=518 / low=251`、转折上下文比例约 `44.47%`，是最该优先只读复核的低波/中性边界组合。
    - no-write 4 指数聚合读数：`trend_down -> high_volatility` 覆盖 4 指数、`sample_count=304`、低置信率约 `90.46%`、波动状态分布 `medium=278 / high=24 / low=2`，说明高波事实常被表达成下跌趋势，但当前波动事实本身也多落在 medium，不能直接改成高波标签规则。
    - 人话结论：优先级更清楚了；下一步先修“低波标签吸收中性事实”的只读表达，比继续调平滑或直接改正式标签更稳。
  - 本轮最小闭环：`semantic_mismatch_fact_profile.pairs[].neutral_boundary_fact_classification` 与跨指数 `pair_summary[].neutral_boundary_fact_classification` 新增 `low_volatility -> neutral` 专项分类。
    - 用途：回答被低波吸收的 neutral 事实到底更像 `medium_volatility_neutral_boundary`、`low_confidence_neutral_boundary`、`turn_context_neutral_boundary`、`short_run_neutral_boundary`，还是 `calm_neutral_low_volatility_like`。
    - 读法：这是多标签分类，同一样本可同时属于低置信和转折上下文；只用于解释错配来源，不生成正式标签映射。
    - 边界：固定 `apply_path=readonly_or_zero_behavior`、`facts_only=true`，并标记不得读作正式标签映射、RL observation、交易决策或 Team Gate / 仓位信号。
    - 验收：`tools/diagnostics/build_market_env_validation.py --no-write` 需要能在 `semantic_mismatch_fact_profile` 和跨指数 `semantic_mismatch_fact_profile_pair_summary` 中看到该分类；单测覆盖字段存在与只读边界。
  - 本轮继续只读追因：`neutral_boundary_fact_classification.low_confidence_detail` 新增低置信子画像。
    - 用途：在 `low_volatility -> neutral` 已确认主因偏低置信后，继续拆解低置信样本是否同时叠加 `medium` 波动、转折上下文、短状态段，或只是孤立低置信。
    - 读法：如果 `low_confidence_with_medium_volatility` 占比高，优先解释为“中性事实 + medium 波动 + 低置信”的边界不清；如果 `low_confidence_with_turn_context` 占比高，优先解释为临近变盘；如果孤立低置信高，再考虑置信度校准问题。
    - no-write 4 指数聚合读数：`low_volatility -> neutral` 的主分类仍是 `low_confidence_neutral_boundary`，低置信样本内部 `low_confidence_with_medium_volatility=413/620≈66.61%`、`low_confidence_with_turn_context=289/620≈46.61%`、`low_confidence_with_low_volatility_state=207/620≈33.39%`、孤立低置信 `103/620≈16.61%`。
    - 人话结论：这类错配不是“真低波”占主导，而是“中性事实 + medium 波动 + 低置信”，并且将近一半叠加转折上下文；下一步不应直接改成正式标签，而应先复核 medium 波动边界与低置信校准。
    - 边界：仍是只读事实画像，不得作为正式标签、RL 输入、交易决策或 Team Gate / 仓位信号。
  - 本轮继续只读追因：`neutral_boundary_fact_classification.medium_volatility_detail` 新增 medium 波动子画像。
    - 用途：在 `low_volatility -> neutral` 的 medium 波动占比较高后，继续拆解 medium 波动样本是否同时叠加低置信、转折上下文、短状态段、60 日高低位位置或 RSI 5 日变化。
    - 读法：如果 `medium_volatility_with_low_confidence` 最高，说明问题仍偏“置信度/边界表达”；如果 `medium_volatility_with_turn_context` 最高，说明 medium 波动多发生在变盘附近；如果 `isolated_medium_volatility_neutral` 高，才更像波动桶本身与低波标签冲突。
    - no-write 4 指数聚合读数：`medium_volatility_count=518`，其中 `medium_volatility_with_low_confidence=413/518≈79.73%`、`medium_volatility_near_60d_high=296/518≈57.14%`、`medium_volatility_with_rsi_move=294/518≈56.76%`、`medium_volatility_with_turn_context=220/518≈42.47%`、孤立 medium `22/518≈4.25%`。
    - 人话结论：medium 波动边界不是孤立“波动桶冲突”，而是多数叠加低置信、60 日高位附近和 RSI 变化；下一步若继续，应复核“高位附近的 medium 波动 neutral 是否被 low_volatility 过度吸收”，仍不能直接改正式标签。
    - 边界：仍是只读事实画像，不得作为正式标签、RL 输入、交易决策或 Team Gate / 仓位信号。
  - 本轮最小闭环：`neutral_boundary_fact_classification.medium_volatility_detail.high_position_medium_neutral_detail` 新增高位 medium neutral 子画像。
    - 用途：专门回答“60 日高位附近的 medium 波动 neutral 为什么被 low_volatility 吸收”，拆解它是否叠加低置信、RSI 变化、转折上下文、短状态段，还是更像单纯高位平静中性。
    - 候选读法：只输出 `low_confidence_high_position_boundary`、`high_position_turn_risk_neutral`、`high_position_rsi_move_neutral_boundary`、`high_position_calm_neutral` 这类事实表达候选；不得读作正式标签变更。
    - 验收：`tools/diagnostics/build_market_env_validation.py --no-write` 需要能在 `semantic_mismatch_fact_profile` 和跨指数 `semantic_mismatch_fact_profile_pair_summary` 的 medium 子画像中看到该字段；单测覆盖字段存在、只读边界和关键计数。
    - 停止条件：如果该字段只重复 medium 波动已有统计，不能解释高位、动量、转折、低置信之间的关系，则停止继续包装。
  - 本轮继续只读收敛：`high_position_medium_neutral_detail.low_confidence_high_position_detail` 新增低置信高位子画像。
    - 用途：在确认主导读法为 `low_confidence_high_position_boundary` 后，继续判断低置信高位样本更像“高位盘整”还是“变盘前震荡”。
    - 读法：`low_confidence_high_position_transition_risk_like` 高，说明更像变盘前震荡；`low_confidence_high_position_consolidation_like` 高，才更像高位盘整。
    - 边界：仍是 `readonly_or_zero_behavior`、`facts_only=true`，不得读作正式标签映射、RL observation、交易决策或 Team Gate / 仓位信号。
    - 停止条件：如果低置信高位样本仍主要叠加转折或 RSI 变化，不继续包装成“高位平静低波”。
  - 本轮转向置信度体系审计：新增只读 `confidence_system_review`。
    - 用途：不再继续给低置信高位样本起新候选名，而是回答置信度为什么长期偏低、`0.35 / 0.5 / 0.8` 这些阈值在当前数据上应如何理解。
    - 字段内容：每个指数输出置信度来源说明、实践阈值说明、旧监控桶位、分布统计、分箱经验正确率、校准误差、低置信画像；顶层输出跨指数汇总。
    - 来源可追溯补充：新增 `confidence_traceability_review`，专门检查 daily facts 是否逐行保存 `prediction_source` 与 `probability_distribution`。当前若缺字段，报告必须明确写 `source_trace_missing`，不得假装已能区分模型概率低还是 fallback 低。
    - 最小产物补丁：`daily_facts_runtime` 新生成的 daily facts 行会追加 `market_env_prediction_source` 与 `market_env_probability_distribution_json` 两个 facts-only 字段；它们不进入 D1 正式特征数组，不改变 `market_env_confidence`、标签、RL observation、reward、action、label、订单、仓位或 Team Gate。
    - 注意：本轮未刷新正式 `market_env_daily_facts_last.json`；既有 latest/history 在自然刷新或后续正式刷新前仍可能显示 `source_trace_missing`，这是历史产物缺字段，不是报告失效。
    - 历史回放验证补充：可用独立 `runtime_data/test/confidence_trace_replay_20260505` 临时 pointer 验证来源字段，无需等待真实时间刷新，也不覆盖正式 latest/history。
    - 概率形态审计补充：`probability_distribution_shape_review` 统计 top1 概率、top2 margin、归一化熵、flat distribution rate、按 prediction_source 的低置信比例，用于判断低置信是否来自模型概率过平而不是 fallback。
    - 概率过平边界补充：`flat_probability_label_boundary_review` 输出 top1/top2 标签边界、正式标签 -> 语义代理组合、prediction_source 组合，用于回答哪些环境标签最容易把模型概率压平。
    - 低波桶长期画像补充：`low_volatility_bucket_taxonomy_review` 在 `low_volatility_mapping_review` 内稳定拆分 `true_low_volatility_low_amplitude / neutral_chop_boundary / downtrend_low_volatility / uptrend_low_volatility / high_volatility_absorbed / low_volatility_state_boundary`，只用于诊断 low_volatility 桶是否过宽，不作为正式标签拆分。
    - taxonomy 表现补充：`low_volatility_bucket_taxonomy_review.classes[]` 新增 `turn_overlap_rate`，并新增 `future_performance_by_taxonomy_class`，复用既有未来 `5/10/20d` 收益、回撤、波动字段名，避免另造表现口径。
    - 跨指数 taxonomy 共识补充：顶层新增 `low_volatility_taxonomy_consensus_review`，聚合各指数 taxonomy 类别的样本数、未来表现、转折覆盖和 `uptrend_vs_downtrend_delta`；仍是只读共识表，不代表正式标签拆分。
    - 候选表达评审补充：`low_volatility_taxonomy_consensus_review.candidate_expression_review` 新增 `low_volatility_uptrend_boundary_readonly` 与 `low_volatility_downtrend_boundary_readonly`，只承接 taxonomy 共识证据，不新增正式标签、不进入 RL / 交易 / Team Gate。
    - 年度稳定性补充：`candidate_expression_review.period_stability_review` 按 `calendar_year` 聚合 `uptrend_low_volatility / downtrend_low_volatility` 的样本、未来表现、回撤、波动、转折覆盖；这是只读稳定性证据，不是正式行情阶段定义。
    - 最小规则草案补充：`candidate_expression_review.minimal_candidate_rule_draft` 只定义进入下一轮 `bounded_responsibility_transfer` 前的最低支持条件与停止条件；状态固定 `draft_observing`，不得读作正式门禁。
    - 读法：先看置信度是否整体挤在 `<0.4`，再看分箱经验正确率是否随置信度上升，最后看低置信是否叠加语义错配、转折上下文、medium 波动、高位或短状态段。
    - 边界：固定 `apply_path=readonly_or_zero_behavior`、`facts_only=true`，不得读作正式标签映射、RL observation、reward、action、label、订单、仓位或 Team Gate / 仓位信号。
    - 验收：`tools/diagnostics/build_market_env_validation.py --no-write` 需要能看到 `confidence_system_review` 与 `confidence_system_review_by_index`；单测覆盖字段存在、只读边界、关键分箱和低置信画像。
    - 停止条件：如果该字段不能区分“模型概率整体低、标签语义混乱、特征表达不足、校准偏差”，停止继续包装新表达，先回到 confidence 来源和训练/标签审计。
  - 本轮收口决策：已用历史临时 pointer 验证，不等待真实时间刷新。
    - 验证命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write > runtime_data/test/confidence_trace_replay_20260505/validation_no_write_brt_decision_20260505.json"`。
    - 产物：`runtime_data/test/confidence_trace_replay_20260505/validation_no_write_brt_decision_20260505.json`，未覆盖正式 `runtime_data/market_env_validation_last.json`。
    - 读数：`index_count_ready=4`，`semantic_agreement_rate_mean≈0.2428`，`turn_capture_rate_mean≈0.0697`，`low_confidence_rate_mean≈0.8603`。
    - 最小规则草案读数：`cross_index_sample_support=pass`，`cross_index_directional_separation=pass`，`calendar_year_stability_not_proven=observe_only`。
    - AI 审阅结论：历史数据说明“低波里的上行/下行段确实有差别”，但每年是否稳定还没证明；其中 2024 年 `downtrend_low_volatility` 收益高，同时回撤和波动也显著更高，更像高波反弹/行情修复期样本，不应被读作稳定赚钱规则。
    - 决策建议：支持进入 `bounded_responsibility_transfer` 的“AI 审阅后人类确认”环节，不支持进入正式标签、RL observation、reward、action、label、订单、仓位或 Team Gate 接线。
    - 人类确认范围：人类不需要审大数据明细，只需要确认是否接受 AI 的保守建议：保留只读候选、暂不接正式交易链、下一轮只解释年度反转。
    - 人话结论：现在能证明“这个现象值得继续观察”，不能证明“它可以直接帮交易系统赚钱”；不该让交易系统用钱验证未稳定的年度反转。
  - 2024 年度反转 AI 审阅结论：不支持把 `downtrend_low_volatility` 读作稳定赚钱规则。
    - 口径校正：报告里的 2024 `downtrend_low_volatility future_20d_return_mean≈+10.34%` 是按指数均值再平均，受 `000852.SH` 单条 `+36.09%` 极端样本影响；按样本加权后，165 条样本的 20 日收益均值约 `+2.64%`，中位数约 `-1.74%`。
    - 月份拆解：2024 年 9 月 31 条样本 20 日收益均值约 `+21.66%`，正收益率 `100%`；剔除 9 月后，134 条样本 20 日收益均值约 `-1.76%`，中位数约 `-2.31%`，正收益率约 `19.40%`。
    - 风险拆解：9 月样本 20 日最大回撤均值约 `-9.65%`，年化波动均值约 `51.23%`，低置信率 `100%`；这不是“低波稳定上涨”，而是低位下跌状态遇到高波反弹。
    - 指数拆解：`000001.SH / 000300.SH` 的 2024 下行低波样本量较大但中位数仍为负；`000905.SH` 样本少且均值略负；`000852.SH` 只有 1 条极端正样本，不能作为规则依据。
    - AI 判断：2024 反转主要由 9 月集中反弹窗口贡献；非 9 月样本整体不赚钱，且低置信、回撤、波动都高。该现象可作为“反弹风险/状态滞后”的诊断信号，不可作为正式做多或提高仓位规则。
    - 下一步建议：若继续，只读分析 2024 年 9 月这类“下行标签滞后遇到快速反弹”的状态，目标是减少 MarketEnv 滞后或低置信误读；不新增正式标签，不接 RL 或 Team Gate。
  - 2024 年 9 月快速反弹滞后 AI 审阅结论：主要是“突发反弹前事实仍弱”，不是稳定可提前做多信号。
    - 反弹前画像：9 月 `downtrend_low_volatility` 样本均为 `market_trend_direction=downward`，60 日高位回撤均值约 `-9.19%`，60 日低位反弹均值仅约 `+0.49%`，RSI 均值约 `28.14`，10 日历史收益均值约 `-2.76%`。
    - 低置信画像：9 月该类样本低置信率 `100%`，置信度均值约 `0.303`；人话是系统当时本来就在说“我没把握”，不能把后续大涨倒推成当时应高置信做多。
    - 风险画像：同一批样本未来 20 日收益高，但未来 20 日回撤均值约 `-9.65%`、波动均值约 `51.23%`；更像政策/情绪驱动的高波反弹，不是低波趋势优势。
    - 标签切换画像：以 `000001.SH / 000300.SH` 为例，9 月 23 日前仍是 `low_volatility + downward`，9 月 24 日起快速切到 `trend_up`，语义代理多切到 `high_volatility`；说明 MarketEnv 不是长期不切，而是突发跳变发生后才确认。
    - AI 判断：正式交易链不应把 `downtrend_low_volatility` 当成买入或加仓规则；更合理的只读读法是“低位下跌 + 低置信 + 可能突发反弹/状态滞后风险”。
    - 后续最小方向：若继续，只做低置信提示语义或状态滞后诊断的只读收敛；不新增正式标签、不改 reward、不接 RL observation、不接 Team Gate。
  - 边界仍是 `readonly_or_zero_behavior`，不得直接改正式标签、RL observation、reward、action、label、订单、仓位或 Team Gate 裁决。
- 下一步：只读收敛候选价值，不改变正式 MarketEnv 标签。
  - 推荐方案（最省心）：先用 `confidence_system_review` 复核置信度分布、分箱校准和低置信画像，再决定是否回到标签边界或特征表达；不要直接把 `high_position_turn_risk_neutral` 接成正式表达候选。
  - 推荐验收补充：主看语义一致率、转折捕获、低置信度、低波吸收错配、短状态段比例；未来收益、最大回撤、波动只作辅助交叉验证。
  - 最新最小闭环：优先读取 `market_env_primary_judgment_review`、`low_volatility_mapping_review` 和 `label_quality_historical_window_comparison`，确认 blocker 是否仍集中在低波吸收和短状态段。
  - 备选方案（更强但更复杂）：追到模型训练/标签定义层，复核 confidence 是 `predict_proba max`、fallback、规则融合还是其他来源；该方案更接近模型治理，必须继续只读审计，不得改正式模型接线。

## 停止条件

- 如果修复数据同步与日期解析后，多指数准确率仍低且低置信度仍高，不继续强化正式接线。
- 下一阶段仍只读：若平滑候选在更多窗口不能稳定改善收益分层或风控识别，则停止推进正式接线；若要接 trader advantage，必须先说明 offline eval 数据源、消费者和不污染正式 latest/history 的边界。
- 如果 `semantic_mismatch_fact_profile` 只能重复已有错配数量，不能解释低置信、波动事实冲突、60 日位置或转折上下文差异，则停止继续包装该字段。
- 如果 `confidence_system_review` 只能输出分布，不能解释低置信与校准、语义错配、转折上下文、medium 波动、高位位置之间的关系，则停止继续包装新标签表达。
- RSI 瘦身候选停止条件：如果多 seed / 多窗口显示 `probability_flat_distribution_rate_mean`、`probability_top2_margin_mean`、低置信率改善不稳定，或 `confidence_ece_proxy_mean` 明显恶化、`turn_capture_rate_mean` 下降，则停止 `index_core_v5_no_rsi_5d_change_shadow`，不得继续包装为正式 active profile。

## AI 关键分析结论归档（北京时间 2026-05-05）

- 总体决策：本分支停止推进 `downtrend_low_volatility` 正式化；只保留为 `readonly_or_zero_behavior` 下的风险解释 / 调试提示。
- 人话结论：历史数据能说明“低波桶里混入了趋势段”，但不能说明“下行低波能稳定赚钱”；不应让交易系统用真仓位验证未稳定的历史反弹现象。
- 核心风险：把 2024 年 9 月突发反弹倒推成可提前做多规则，会诱导 RL、Team Gate 或仓位模块学习错误奖励，长期可能放大回撤和波动。
- 2024 口径校正：原报告里的 2024 `downtrend_low_volatility future_20d_return_mean≈+10.34%` 是按指数均值再平均，受 `000852.SH` 单条 `+36.09%` 极端样本影响；按样本加权后，165 条样本 20 日收益均值约 `+2.64%`，中位数约 `-1.74%`。
- 9 月集中效应：2024 年 9 月 31 条 `downtrend_low_volatility` 样本 20 日收益均值约 `+21.66%`，正收益率 `100%`；剔除 9 月后，134 条样本 20 日收益均值约 `-1.76%`，中位数约 `-2.31%`，正收益率约 `19.40%`。
- 风险收益不对称：9 月样本未来 20 日最大回撤均值约 `-9.65%`，年化波动均值约 `51.23%`，低置信率 `100%`；这不是低波稳定上涨，而是低位下跌状态遇到高波反弹。
- 反弹前事实画像：9 月 `downtrend_low_volatility` 样本均为 `market_trend_direction=downward`，60 日高位回撤均值约 `-9.19%`，60 日低位反弹均值仅约 `+0.49%`，RSI 均值约 `28.14`，10 日历史收益均值约 `-2.76%`。
- 标签切换画像：以 `000001.SH / 000300.SH` 为例，9 月 23 日前仍是 `low_volatility + downward`，9 月 24 日起快速切到 `trend_up`，语义代理多切到 `high_volatility`；说明 MarketEnv 不是长期不切，而是突发跳变发生后才确认。
- AI 判断：`downtrend_low_volatility` 不应作为买入、加仓、正式标签拆分、RL observation、reward、action、label、订单、仓位或 Team Gate 信号；更合理读法是“低位下跌 + 低置信 + 可能突发反弹 / 状态滞后风险”。
- 推荐后续：若继续，只做低置信提示语义或状态滞后诊断的只读收敛；不新增正式标签，不改 reward，不接 RL observation，不接 Team Gate。
- 验收标准：报告必须能清楚表达“低置信状态滞后风险不是交易信号”；只有跨年份、跨指数稳定降低误读，并且不引导加仓，才允许进入下一轮设计评审。

## P8 transition_axis_weak_label_readonly 只读轴（北京时间 2026-05-05）

- 执行目标：把“市场处于什么阶段”和“是否临近变盘/转折风险”拆开；人话是不要让一个 `market_environment` 标签同时承担方向、波动、拐点和交易提示，避免 RL 或交易计划把噪声当信号。
- 架构结论：当前结构仍复用 `zservices/market_env/validation_report_service.py` 与 `tools/diagnostics/build_market_env_validation.py`，没有新建第二套 MarketEnv 主链；目标结构是在 `market_state_axis_review.state_axes.transition_axis` 和顶层 `transition_axis_weak_label_review` 暴露只读轴；迁移动线是先评估、再降噪、最后才讨论是否进入更高等级设计评审。
- 技术军师结论：支持 P8 作为只读诊断轴；反对把它当交易信号。支持点是它把转折职责从单一阶段标签里拆出来，能解释弱监督候选漏拐点；反对点是当前误报率过高，若直接接交易会导致系统频繁以为“要变盘”，增加过度交易和错误避险。
- 代码执行范围：新增/收敛 `transition_axis_weak_label_readonly`，组件包括 `weak_label_trend_change / ma20_ma60_cross_recent / ma20_ma60_gap_near_zero / rsi_shock / sixty_day_position_switch / volatility_state_change`；固定 `apply_path=readonly_or_zero_behavior`、`facts_only=true`、`axis_version=transition_axis_weak_label_v1`。
- Docker no-write 真实读数：命令为 `docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... generate_market_env_validation_report(..., write=False) ... PY"`；4 指数 `index_count=4`，`transition_risk_rate_mean≈0.4952`，`turn_capture_rate_mean=1.0`，`turn_false_positive_rate_mean≈0.9662`，`low_confidence_rate_within_transition_mean≈0.8515`。
- 组件读数：`ma20_ma60_gap_near_zero=688`，`rsi_shock=681`，`ma20_ma60_cross_recent=346`，`weak_label_trend_change=251`，`sixty_day_position_switch=227`，`volatility_state_change=107`；人话是当前轴偏敏感，很多日子都被判成“可能变盘”，更像风险雷达，不像交易开关。
- AI 判断：P8 证明“单独拆转折轴”方向正确，因为转折捕获率能到 `1.0`；但 `≈96.62%` 误报率说明它还不能给 RL、仓位或订单使用，只能作为后续降噪和解释单一标签滞后的研究底座。
- 对交易赚钱的直接意义：正收益是减少把低置信、MA 贴近、RSI 冲击、60 日位置切换误读成稳定趋势；风险控制是明确告诉系统“这只是可能变盘，不是买卖建议”，避免过度交易。
- 验收结果：`py_compile`、`ruff check`、`pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q` 已通过，结果 `9 passed`；单测已覆盖单指数 `transition_axis` 和顶层 `transition_axis_weak_label_review` 的只读边界与禁止接线字段。
- 边界声明：不得读作正式标签映射、MarketEnv 训练 target、RL observation/reward/action/label、订单、仓位、Team Gate 或仓位 sizing 信号；如果后续要改变正式行为，必须另走 `bounded_responsibility_transfer` 或更高等级评审。
- 下一步建议：推荐方案是继续在 P8 内做只读降噪评估，优先降低 `ma20_ma60_gap_near_zero` 与 `rsi_shock` 的误报贡献，例如要求多组件共振或状态持续确认；备选方案是先暂停 P8，回到弱监督标签候选重建，但代价更高且会更接近训练/标签治理。
- 停止条件：如果降噪后转折捕获明显下降且误报仍高，P8 降级为调试解释字段，不进入正式 MarketEnv、SectorEnv、RL 或交易链路。

## P8.1 transition_axis 降噪策略只读对照（北京时间 2026-05-05）

- 执行目标：在不改变正式交易行为的前提下，回答 P8 原始 OR 雷达为什么太敏感，以及要求多组件共振后是否能降低误报。
- 流程复杂度自检：
  - 当前流程：已有一个 P8 transition 只读轴；最重处是误报解释，不是代码链路。
  - 本轮新增：只在同一轴内增加 `denoise_policy_review` 策略对照字段，不新增第二套 MarketEnv 主链、不新增正式消费者、不新增训练或调度入口。
  - 防止风险：防止把 `ma20_ma60_gap_near_zero` 或 `rsi_shock` 单点触发误读成交易信号。
  - 更小替代：只看原始 P8 指标也可以，但无法判断“降低误报会不会漏拐点”，所以保留策略对照是必要且可逆的。
  - 删除/降级条件：如果所有策略都不能同时控制误报和漏报，`denoise_policy_review` 只保留为调试解释，不进入正式链路。
- 架构结论：
  - 当前结构：`market_state_axis_review.state_axes.transition_axis` 已有原始 OR 变盘雷达。
  - 目标结构：同一 transition 轴内新增 `denoise_policy_review`，比较原始、双组件共振、强组件确认、三组件严格确认等策略。
  - 迁移动线：先只读比较策略，再决定下一轮是否优化组件阈值；不替换正式 `market_environment`。
- 技术军师结论：
  - 支持保留 `strong_or_confirmed_v1` 作为“保守不漏拐点”的只读推荐观察口径。
  - 反对把 `strict_3_components` 直接当主口径；它误报显著下降，但漏掉约 29% 真实转折代理，容易让系统在关键变盘时失明。
  - 短期风险：保守策略仍有高误报，不能指导交易。
  - 长期风险：如果只追求低误报，会牺牲拐点捕获；若只追求不漏拐点，会继续产生过多噪声。
- Docker no-write 真实读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... generate_market_env_validation_report(..., write=False) ... PY"`。
  - 原始 `raw_or_v1`：触发率约 `0.4952`，捕获率 `1.0`，误报率约 `0.9662`，总预测 `1657`，总误报 `1601`。
  - `strong_or_confirmed_v1`：触发率约 `0.1497`，捕获率 `1.0`，误报率约 `0.8876`，总预测 `501`，总误报 `445`；相对原始误报率下降约 `7.86` 个百分点，预测数量减少约 `69.76%`。
  - `quorum_2_components`：触发率约 `0.1551`，捕获率 `1.0`，误报率约 `0.8917`，总预测 `519`，总误报 `463`。
  - `strict_3_components`：触发率约 `0.0311`，捕获率约 `0.7066`，误报率约 `0.6034`，总预测 `104`，总误报 `64`，总漏拐点 `16`。
  - `trend_cross_or_quorum_3_v1`：触发率约 `0.0329`，捕获率约 `0.7066`，误报率约 `0.6284`，总预测 `110`，总误报 `70`，总漏拐点 `16`。
- AI 判断：
  - 降噪有效，但还没有达到可交易质量；人话是“报警次数少了很多，但报警大多仍不是真拐点”。
  - 当前最省心读法：`strong_or_confirmed_v1` 用于只读观察，因为它没有新增漏拐点；`strict_3_components` 只能作为“如果更重视少误报会漏多少拐点”的风险参考。
  - 不支持现在接 RL、仓位、订单、Team Gate 或正式标签；如果接入，系统要么过度报警，要么错过关键拐点。
- 对交易赚钱的直接意义：
  - 正收益：帮助未来减少“看到一个 RSI 或均线贴近就过度交易”的风险。
  - 风险控制：明确展示误报/漏报取舍，避免人为只看误报下降而忽略漏拐点。
- 验收结果：
  - `py_compile`、`ruff check`、`pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q` 已通过，结果 `9 passed`。
  - 单测覆盖单指数与多指数 `denoise_policy_review`、策略 ID、只读边界和禁止接线字段。
- 下一步建议：
  - 推荐方案：继续 P8.2，只读分析误报样本画像，重点看误报是否集中在 MA 贴近但无趋势方向变化、低置信平盘、或政策/情绪高波窗口；目标是找出能进一步降噪且不漏拐点的事实条件。
  - 备选方案：暂停 P8，转向 MarketEnv 标签弱监督重建；代价更高，且目前 transition 轴仍有可解释优化空间。
- 停止条件：若 P8.2 只能继续小幅调阈值、不能解释误报来源，停止 P8 降噪，保留为只读风险雷达。

## P8.2 transition_axis 误报样本画像（北京时间 2026-05-05）

- 执行目标：解释 `strong_or_confirmed_v1` 为什么仍有高误报；人话是找出“系统为什么总觉得要变盘，但真实 MA 转折代理并没出现”。
- 流程复杂度自检：
  - 当前流程：P8 已有 transition 轴，P8.1 已有降噪策略对照；最重处是误报来源不清。
  - 本轮新增：只在 `denoise_policy_review` 下新增 `false_positive_profile`，不新增模型、不新增训练、不新增正式消费者、不写 latest/history。
  - 防止风险：防止继续盲目调阈值，或把高误报风险雷达误接成交易开关。
  - 更小替代：只看误报率也可以，但无法知道误报集中在哪些事实组合，不能指导下一轮改进。
  - 删除/降级条件：如果画像不能稳定解释误报来源，只保留为调试字段，不再继续扩写。
- 架构结论：
  - 当前结构：`transition_axis.denoise_policy_review` 已比较多个只读策略。
  - 目标结构：同一 review 下新增 `false_positive_profile`，按组件组合、当前标签、语义代理、波动状态和低置信率解释误报来源。
  - 迁移动线：只读画像 → 判断是否有可验证降噪条件 → 若没有则停止 P8 降噪。
- 技术军师结论：
  - 支持继续只读分析，因为画像能说明误报不是单一 MA 或 RSI 一项造成，而是多个“弱风险事实”叠加。
  - 反对继续只靠更严格组件数降噪，因为 P8.1 已证明 `strict_3_components` 会漏掉约 29% 拐点。
  - 短期风险：误报仍高，不能交易。
  - 长期风险：如果把“低置信 + 中波 + RSI/MA 扰动”当强转折，会让系统长期过度防守或过度调仓。
- 误报口径说明：
  - `_evaluate_turn_points` 的 `evaluation_false_positive_count` 是一对一匹配后多出来的预测，包括同一真实拐点附近的重复报警。
  - `false_positive_profile` 的画像口径是 `predicted_transition_outside_actual_turn_tolerance_window`，只统计完全落在真实转折 ±5 日窗口外的报警。
  - 人话：前者回答“报警数量是否过多”，后者回答“哪些报警离真拐点很远、最值得解释”。
- Docker no-write 真实读数：
  - 推荐只读策略仍是 `strong_or_confirmed_v1`。
  - 评估口径总误报 `evaluation_false_positive_count_total=445`。
  - 画像口径窗口外误报 `outside_turn_window_false_positive_count_total=276`。
  - 窗口外误报率均值 `false_positive_rate_within_policy_mean≈0.5588`。
  - 组件计数：`rsi_shock=186`，`ma20_ma60_gap_near_zero=146`，`weak_label_trend_change=91`，`sixty_day_position_switch=73`，`ma20_ma60_cross_recent=63`，`volatility_state_change=41`。
  - 主要组件组合：`weak_label_trend_change+rsi_shock=55`，`ma20_ma60_gap_near_zero+rsi_shock=46`，`ma20_ma60_cross_recent+ma20_ma60_gap_near_zero=33`，`rsi_shock+sixty_day_position_switch=29`。
  - 当前正式标签分布：`low_volatility=163`，`trend_up=61`，`trend_down=29`，`neutral=17`，`high_volatility=6`。
  - 语义代理分布：`neutral=134`，`high_volatility=47`，`trend_down=36`，`low_volatility=34`，`trend_up=25`。
  - 波动状态分布：`medium=191`，`low=83`，`high=2`。
  - 低置信率均值 `≈0.8428`；`ma_gap_only_rate_mean=0.0`，`rsi_shock_only_rate_mean=0.0`，`no_strong_component_rate_mean≈0.1710`。
- AI 判断：
  - 误报不是简单由“MA 贴近单独触发”或“RSI 单独触发”造成，因为二者单独误报率都是 `0.0`。
  - 核心画像是：低置信、medium 波动、正式 `low_volatility` 标签、语义代理 `neutral/high_volatility`，再叠加 RSI shock、MA 贴近或弱标签变化。
  - 人话：系统很多时候不是乱报，而是在“低波标签里混入中波/震荡/高波边界，同时模型没把握”的地方反复报警；这更像标签边界与置信度问题，不是简单阈值问题。
- 对交易赚钱的直接意义：
  - 正收益：未来可以避免在 `low_volatility` 但低置信、中波、RSI/MA 扰动的环境中误以为出现可交易拐点。
  - 风险控制：当前更应把这类样本读成“环境判断不稳/标签边界模糊”，不是“马上买卖”。
- 验收结果：
  - `py_compile`、`ruff check`、`pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q` 已通过，结果 `9 passed`。
  - 单测覆盖单指数与多指数 `false_positive_profile`、误报定义、画像字段和禁止接线字段。
- 下一步建议：
  - 推荐方案：P8.3 不再继续堆更多阈值；转向“低置信 + low_volatility 边界 + medium 波动”只读复核，判断这些误报是否应回到标签边界/置信度校准，而不是 transition 轴继续调参。
  - 备选方案：直接停止 P8 降噪，把 transition 轴定为只读风险雷达；代价是暂时无法进一步减少误报。
- 停止条件：若 P8.3 仍只能说明“低置信很多”，不能提出可验证的边界改进或校准方向，则停止 P8 系列，回到 MarketEnv 标签/置信度治理主线。

## P8.3 low_volatility + 低置信 + medium 波动边界复核（北京时间 2026-05-05）

- 执行目标：验证 P8.2 发现的误报是否主要来自 `low_volatility` 标签边界、低置信和 medium 波动叠加；人话是判断“该继续调变盘轴，还是回去修低波标签/置信度”。
- 流程复杂度自检：
  - 当前流程：P8 transition 轴已有原始雷达、降噪策略和误报画像；最慢处是如果继续堆阈值会越来越难解释。
  - 本轮新增：只在 `denoise_policy_review` 下新增 `low_volatility_low_confidence_boundary_review`，不新增模型、不新增训练、不新增正式消费者、不写 latest/history。
  - 防止风险：防止把标签边界和置信度问题继续伪装成 transition 阈值问题。
  - 更小替代：直接停止 P8 也可以，但无法判断是否应回到低波/置信度治理；本字段能给出明确方向。
  - 删除/降级条件：若该边界占比不高或不能跨指数稳定出现，降级为调试字段。
- 架构结论：
  - 当前结构：`transition_axis.denoise_policy_review.false_positive_profile` 已能找窗口外误报。
  - 目标结构：同一 review 下新增 `low_volatility_low_confidence_boundary_review`，只复核窗口外误报中 `market_environment=low_volatility`、低置信、`market_volatility_state=medium` 的重叠。
  - 迁移动线：P8.3 只读复核 → 若占比材料级别，停止继续堆 transition 阈值 → 回到低波标签边界 / 置信度治理主线。
- 技术军师结论：
  - 支持停止 P8 继续阈值堆叠，因为当前证据显示根因更像标签边界和置信度问题。
  - 反对把 P8.3 结论接成交易规则；“低波+低置信+medium 波动”只能说明环境判断不稳，不等于涨跌信号。
  - 短期风险：若继续用 transition 轴硬降噪，可能漏掉拐点；若不降噪，报警仍多。
  - 长期风险：不处理低波/置信度边界，RL 或交易计划未来仍可能把模糊环境当成强事实输入。
- Docker no-write 真实读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... generate_market_env_validation_report(..., write=False) ... PY"`。
  - 推荐只读策略仍为 `strong_or_confirmed_v1`。
  - 窗口外误报样本 `sample_count_total=276`。
  - `low_volatility_count_total=163`，`low_confidence_count_total=232`，`medium_volatility_count_total=191`，`semantic_mismatch_count_total=225`。
  - 三者重叠 `low_volatility_low_confidence_medium_count_total=83`，占窗口外误报 `≈30.07%`。
  - 跨指数占比：`000001.SH≈28.57%`，`000300.SH≈43.42%`，`000905.SH≈23.81%`，`000852.SH≈21.67%`。
  - 边界内语义代理分布：`neutral=39`，`trend_down=16`，`high_volatility=11`，`trend_up=9`，`low_volatility=8`。
  - 边界内组件计数：`rsi_shock=58`，`ma20_ma60_gap_near_zero=46`，`sixty_day_position_switch=28`，`weak_label_trend_change=22`，`ma20_ma60_cross_recent=16`，`volatility_state_change=8`。
- AI 判断：
  - P8.3 支持“误报应回到低波标签边界 / 置信度校准治理”，而不是继续堆 transition 轴阈值。
  - 人话：不少误报发生在系统正式说“低波”，但语义代理多是“中性/下跌/高波”，且置信度低、波动状态是 medium；这说明低波标签太宽或置信度表达不够可信。
  - P8 transition 轴应该保留为只读风险雷达，不应继续尝试包装成交易信号或 RL 输入。
- 对交易赚钱的直接意义：
  - 正收益：未来能避免把“低波但其实低置信、中波、语义错配”的环境误读成可交易拐点。
  - 风险控制：这类状态更应该降低解释强度或提示不确定，而不是触发买卖/调仓。
- 验收结果：
  - `py_compile`、`ruff check`、`pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q` 已通过，结果 `9 passed`。
  - 单测覆盖单指数与多指数 `low_volatility_low_confidence_boundary_review`、只读边界和禁止接线字段。
- 下一步建议：
  - 推荐方案：停止 P8 阈值降噪扩写，进入 P9：`low_volatility_boundary_confidence_review`，只读复核低波标签在低置信/medium 波动/语义错配处是否应拆成“真实低波”和“低波边界不确定”。
  - 备选方案：把 P8 transition 轴固定为只读风险雷达并暂停；更稳但不能继续解决低波标签边界。
- 停止条件：若 P9 不能提出可验证的标签边界或置信度校准方向，停止 MarketEnv 表达层扩写，回到训练标签/模型校准治理。

## P9 low_volatility 边界与置信度只读复核（北京时间 2026-05-05）

- 执行目标：验证 `low_volatility` 是否主要是真实低波，还是大量混入低置信、medium 波动、语义错配或转折上下文；人话是确认“低波标签到底靠不靠谱”。
- 流程复杂度自检：
  - 当前流程：P8 已证明 transition 误报根因指向低波边界；最重处是继续调 transition 阈值会偏离根因。
  - 本轮新增：在 `low_volatility_mapping_review` 下新增 `low_volatility_boundary_confidence_review`，并新增顶层跨指数共识 `low_volatility_boundary_confidence_review`；不新增模型、不训练、不改正式标签、不接交易。
  - 防止风险：防止把“低波桶过宽”继续包装成“变盘轴阈值问题”。
  - 更小替代：直接停止 P8 也可以，但无法量化低波桶内真实低波比例；P9 给出可验证方向。
  - 删除/降级条件：若 P9 不能跨指数稳定证明边界问题，则降级为调试字段。
- 架构结论：
  - 当前结构：`label_quality_candidate_review.low_volatility_mapping_review` 已有低波吸收和 taxonomy。
  - 目标结构：新增 `low_volatility_boundary_confidence_review`，把低波桶拆成只读候选读法：`true_low_volatility_readonly` 与 `low_volatility_boundary_uncertain_readonly`。
  - 迁移动线：只读确认低波边界问题 → 停止 P8 阈值堆叠 → 后续若继续，进入标签边界/置信度治理，不进入正式交易。
- 技术军师结论：
  - 支持停止 P8 系列继续扩写，因为 P9 已给出更强根因：当前 `low_volatility` 桶绝大多数不是“干净真实低波”。
  - 反对直接把 `low_volatility_boundary_uncertain_readonly` 接成正式标签或 RL 输入；它只是提示“当前低波标签不可信”。
  - 短期风险：若不处理，交易系统可能把低波误读成安全环境。
  - 长期风险：RL 若把这种低波标签当强输入，会学习到“低置信/中波/语义错配也叫低波”的错误状态。
- Docker no-write 真实读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... generate_market_env_validation_report(..., write=False) ... PY"`。
  - 4 指数低波样本总数 `sample_count_total=1549`。
  - `true_low_volatility_count_total=68`，真实低波占比 `≈4.39%`。
  - `boundary_uncertain_count_total=1193`，边界不确定占比 `≈77.02%`。
  - 低置信占比 `≈81.73%`，medium 波动占比 `≈63.72%`，语义错配占比 `≈83.34%`，转折窗口重叠占比 `≈9.30%`。
  - 边界不确定内语义代理分布：`neutral=620`，`trend_down=198`，`trend_up=183`，`high_volatility=100`，`low_volatility=92`。
  - 跨指数一致性：`000001.SH / 000300.SH / 000905.SH / 000852.SH` 全部为 `boundary_uncertain_dominant`。
- AI 判断：
  - 当前 `low_volatility` 不是干净低波标签，而是一个过宽吸收桶；真实低波只占约 `4.39%`，边界不确定占约 `77.02%`。
  - 人话：系统说“低波”时，大部分时候其实是在说“我没把握、波动不低、语义代理不一致或边界模糊”。
  - 这解释了为什么 P8 transition 轴误报多：它经常在低波桶的边界不确定样本里报警，而不是在干净低波里乱报。
  - 不支持继续调 transition 阈值；支持转入 MarketEnv 标签边界 / 置信度校准治理。
- 对交易赚钱的直接意义：
  - 正收益：避免在“伪低波”环境里错误降低风险警惕或让 RL 加大权重。
  - 风险控制：在正式治理前，`low_volatility` 应被视为弱可信环境标签，不能作为加仓、安全市场或低风险依据。
- 验收结果：
  - `py_compile`、`ruff check`、`pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q` 已通过，结果 `9 passed`。
  - 单测覆盖单指数与多指数 `low_volatility_boundary_confidence_review`、只读边界和禁止接线字段。
- 下一步建议：
  - 推荐方案：停止 P8/P9 表达层继续扩写，进入 P10：低波标签治理方案设计，只读比较“保留正式 low_volatility + 新增不确定解释”与“重建 MarketEnv 标签/置信度校准”的长期路径。
  - 备选方案：直接把 P9 结论作为停止证据，暂停 MarketEnv 环境表达优化，转向 SectorEnv 或 RL 独立章节；代价是低波标签问题暂不修。
- 停止条件：如果 P10 不能提出清晰的生产者/消费者/回退/版本契约，禁止进入任何正式标签、训练或 RL 接线。

## MarketEnv / SectorEnv 长期统一改造路线（北京时间 2026-05-05）

- 总目标：把“大盘环境 / 板块环境”从单一含混标签，升级为“概率分布 + 五轴事实”的可解释、可回测、可稳定复用状态体系；先说清市场状态，再为未来 RL 提供更高质量输入。
- 总边界：当前阶段只推进 `readonly_or_zero_behavior` 和评估设计；不得改正式 MarketEnv 标签、SectorEnv 正式输入、RL observation、reward、action、label、订单、仓位或 Team Gate。
- 人话目标：不是让系统更会“猜涨跌”，而是让它用概率表达不确定性，用五轴说清“市场趋势、波动、位置、转折风险、置信稳定和板块旁证”。

### 1）当前结构 → 目标结构 → 迁移动线

- 当前结构：
  - MarketEnv：`index_daily` → 技术/波动/成交量/位置特征 → KMeans + Transformer → `probability_distribution` + 迁移期兼容 `market_environment` 标签/趋势/波动/风险辅助字段。
  - SectorEnv：`ths_daily / ths_member / moneyflow` → 板块 heat / breadth / concentration / persistence / resonance → facts-only summary。
  - 验证：`tools/diagnostics/build_market_env_validation.py` 与 `tools/diagnostics/build_sector_env_validation.py` 已能做只读 no-write 验证。
- 目标结构：
  - MarketEnv 以 `probability_distribution` 作为目标主表达，以五轴事实作为解释层；`market_environment` 只保留迁移期兼容和历史对照语义。
  - SectorEnv 不直接给买卖建议；目标是提供板块热度、持续性、扩散度、集中度、资金共振和阶段成熟度，用于确认或反证大盘环境。
  - RL 接入单独治理；大盘/板块环境先证明自己准确、稳定、可解释，再进入 RL 输入评审。
- 迁移动线：
  - 第一步：统一文档和契约口径，明确概率市场是目标主表达，标签字段是迁移期兼容。
  - 第二步：只读评估升级，用五轴诊断验证趋势、波动、位置、转折、置信稳定。
  - 第三步：并行设计概率 observation 契约，隔离比较完整概率向量 + 五轴事实与当前兼容六字段。
  - 第四步：消费者按 schema 版本迁移；完成后再降级或物理删除标签字段。

### 2）推荐方案、中期方案、长期方案

- 推荐方案（先执行，长期一致的评估底座）：
  - 目标：升级 MarketEnv / SectorEnv 只读验证报告，让报告稳定回答“准不准、稳不稳、转折抓不抓、是否低置信、是否板块共振”。
  - 做法：复用现有 validation 服务，不新建第二套评估系统；新增或收敛多轴诊断时必须统一 `apply_path=readonly_or_zero_behavior`、`facts_only=true`、`must_not_read_as`。
  - 验收：4 指数历史 no-write 报告能输出语义一致率、转折捕获率、翻转率、短状态段比例、低置信画像、板块共振状态和状态持续性。
- 中期方案（概率 + 多轴事实体系）：
  - 目标：把 MarketEnv 主表达收口到概率分布，并用更稳定的多轴候选事实解释状态；不在消费者迁移完成前删除兼容标签。
  - 建议轴：趋势方向、趋势质量、波动状态、60 日位置、转折风险、置信度、状态持续性、板块共振。
  - 验收：多轴候选必须比当前单一标签更稳定，且能解释 `low_volatility` 吸收趋势/中性/高波样本的问题。
- 长期方案（重建标签与模型训练口径）：
  - 目标：用第一性原理弱监督标签或人工可解释规则生成长期历史标签，再训练模型学习这些稳定状态。
  - 原则：训练在学什么、正式考什么、业务想要什么必须一致；不得继续让聚类标签靠少量 20 日收益/波动映射后承担全部市场阶段语义。
  - 验收：跨年份、跨指数、跨市场阶段验证通过；高置信样本应更准，低置信样本应明确代表不确定或转折风险。

### 3）板块方案与 governed-safe 历史补证

- 当前判断：SectorEnv 现有 provider 已有 3/5/7/10/20 日 persistence 和 resonance，结构上更接近“平滑阶段判断”；但当前验证仍是 `research_only_member_snapshot_proxy`。
- governed-safe 短板：历史板块成员快照不足，当前旧历史使用当前或近似成员快照，会污染“当时真实板块成分”的判断。
- 是否能用已有数据补充：
  - 可以先做只读可行性审计：检查 `ths_member` 是否有 `in_date / out_date`、本地 snapshot 历史、reset archive 或既有 sector validation history。
  - 如果已有 `in_date / out_date` 足够，可重建历史成员关系，提升到更接近 governed-safe。
  - 如果没有足够历史成员关系，只能继续 future snapshot 归档，历史补证仍保持 research-only，不能冒充 governed-safe。
- 推荐推进：
  - 第一步只读审计本地板块成员历史可恢复性。
  - 第二步若可恢复，生成独立验证报告说明 governed-safe 覆盖区间、缺口和不可用日期。
  - 第三步才讨论是否把 SectorEnv resonance 作为更强环境确认输入。

### 4）RL 接入独立章节（后续独立推进）

- 当前决策：RL 接入不和 MarketEnv / SectorEnv 判断准确性改造混在一起；先在本文单独记录，后续另开任务。
- RL 接入前置条件：
  - MarketEnv 多轴事实自身通过历史准确率、稳定性、转折捕获验证。
  - SectorEnv governed-safe 或至少 clearly research-only 的边界明确。
  - 环境输入进入 RL 前必须定义版本、特征契约、失败回退、latest/history/manifest、消费者边界。
- 禁止事项：
  - 禁止把当前低准确率 `market_environment` 作为强 RL 信号继续放大。
  - 禁止把 `downtrend_low_volatility` 或 2024 年 9 月反弹案例包装成 RL reward 或做多标签。
  - 禁止把板块 research-only 结论伪装成正式 RL observation。
- 后续独立任务目标：
  - 只评估环境 facts 对 RL 输入质量的增益，不改 reward、不改 action、不改正式 serving。
  - 若要进入 RL observation，必须走 `bounded_responsibility_transfer` 或更高等级评审。

### 5）流程复杂度自检

- 当前流程：已有 MarketEnv 验证、SectorEnv 验证、fix 文档记录、Docker no-write 验证；最慢处是历史证据解释和板块成员历史补证。
- 是否新增流程：不新增第二套流程；继续复用现有 diagnostics、validation report、runtime_data/test 隔离产物和 Docker 验证。
- 新增成本：会增加多轴诊断、板块历史可恢复性审计、RL 接入独立记录；但这些都服务于长期统一，避免字段和契约混乱。
- 防止的真实风险：防止低准确率环境标签直接污染 RL、Team Gate、仓位和交易计划。
- 更小替代：如果任何阶段不能产生可验证状态变化，就停止扩写字段，只保留文档结论。
- 删除 / 降级条件：若多轴候选不能提高稳定性、转折捕获或语义一致率，应降级为只读研究，不进入正式标签或 RL。

### 6）下一步执行顺序

- P0：只读审计板块 governed-safe 历史可恢复性，回答是否能用已有 `ths_member / snapshot / archive` 补历史。
- P1：升级 MarketEnv 多轴评估读法，优先解释准确率低、低置信高、短状态段多、转折捕获弱的根因。
- P2：形成 MarketEnv 多轴候选事实，不替换正式标签，只进验证报告。
- P3：形成 SectorEnv resonance governed-safe 覆盖判断，明确哪些年份 / 日期可正式验证，哪些只能 research-only。
- P4：另开 RL 接入评审任务，只记录输入契约和评估计划，不改 RL 主链。

## P0 板块 governed-safe 历史可恢复性审计结果（北京时间 2026-05-05）

- 审计目标：回答“能不能用已有数据把板块历史补成 governed-safe”，避免把当前板块成分倒灌到旧历史，误导交易系统以为当时板块共振更可靠。
- 执行方式：复用 `zservices/sector/sector_validation_service.py` 与 `tools/diagnostics/build_sector_env_validation.py`，新增 `summary.member_history_audit` 只读字段；不新建第二套板块环境主链，不改变正式 `sector_env`、RL、订单、仓位或 Team Gate。
- 本地数据结论：
  - `ths_member` 现有 9 份周度快照，范围 `20260301 -> 20260503`。
  - 最新 `ths_member_20260503.csv` 约 `281209` 行，字段只有 `ts_code / con_code / con_name`。
  - 未发现 `in_date / out_date / start_date / end_date` 等成员生效日期字段。
  - `ths_daily` 有 `20221116 -> 20260430` 的板块日行情，`moneyflow_ind_ths / moneyflow_cnt_ths` 有 `20240910 -> 20260430` 的资金流日数据；但这些不能反推出历史成分股入退关系。
- AI 判断：
  - 不支持把 2026-03-01 之前的 SectorEnv 历史补成 governed-safe；因为缺少当时真实板块成分，强行补会制造“看起来准确、其实偷看未来成分”的风险。
  - 支持从 `2026-03-01` 起做 `snapshot_archive_partial_only` 的部分快照回放；人话是“从有快照那天开始可以更可信地回放，但快照之间仍是周度近似，不是逐日真实成员变动”。
  - 当前 365 日验证仍必须保持 `research_only_member_snapshot_proxy`，因为验证窗口从 `2025-05-05` 附近开始，而成员快照最早只有 `2026-03-01`，真实窗口被后验快照覆盖。
- 最新 Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_sector_env_validation.py --window-days 365 --no-write"`。
  - `status=research_only`，`claim_boundary=research_only_member_snapshot_proxy`。
  - `member_history_audit.snapshot_count=9`，`snapshot_oldest_date=20260301`，`snapshot_latest_date=20260503`。
  - `membership_effective_date_columns=[]`，`historical_member_backfill_feasible=false`。
  - `partial_snapshot_replay_feasible=true`，`governed_safe_start_date=2026-03-01`。
- 对交易赚钱的直接意义：
  - 正收益：避免 RL 或策略把“未来才知道的板块成分”当作训练事实，减少过拟合和实盘失真。
  - 风险控制：SectorEnv resonance 可以继续作为更平滑的只读观察，但不能因为看起来平滑就直接升级成仓位或订单裁决。
- 验收标准：
  - 报告必须能一眼看出历史成员能否补证、从哪天开始可信、哪些日期只能 research-only。
  - 若未来 `ths_member` 出现 `in_date/out_date`，`historical_member_backfill_feasible` 才允许变为 true；否则不得宣称旧历史 governed-safe。
- 下一步建议：
  - 推荐方案：推进 P1/P2，把 MarketEnv 多轴评估做成同样可读的只读报告，重点解释“准不准、稳不稳、转折是否滞后”。
  - 备选方案：先做 2026-03-01 之后 SectorEnv 小窗口回放，但样本时间短，不能替代长期历史验证。

## P1/P2 MarketEnv 多轴评估执行结果（北京时间 2026-05-05）

- 执行目标：把大盘环境从单一 `market_environment` 标签，拆成“趋势、波动、位置、转折风险、置信度、稳定性、板块/宽度旁证”多轴读法；人话是不要再只问“今天是什么标签”，而要问“这个标签准不准、稳不稳、靠不靠谱、有没有可能滞后”。
- 执行方式：复用 `zservices/market_env/validation_report_service.py` 与 `tools/diagnostics/build_market_env_validation.py` 现有主链，使用 `market_state_axis_review / multi_index_axis_consensus_review / market_sector_state_framework_review`；保持 `readonly_or_zero_behavior`，不改正式标签、RL、订单、仓位或 Team Gate。
- 最新 Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write"`。
  - 截至日期：`2026-04-30`。
  - 语义一致率均值约 `0.2447`；人话是当前标签和长期 K 线阶段代理一致度偏低。
  - 转折捕获率均值约 `0.0684`；人话是变盘识别弱，容易晚确认或漏确认。
  - 低置信率均值约 `0.8583`；人话是模型多数时候自己也没很大把握。
  - `low_volatility` 吸收错配率约 `0.8222`；人话是“低波”桶里混入太多趋势/中性/高波边界状态。
  - 短状态段比例约 `0.5526`；人话是超过一半状态段只有 1-2 天，仍有跳来跳去的噪声。
  - 多指数分歧率约 `0.2401`；人话是不同宽基指数经常不在同一环境标签，单指数判断容易偏。
- 最新多轴当前状态：
  - `000001.SH`：正式标签 `low_volatility`，K 线语义代理 `neutral`，当前段 `8` 天，波动 `low`，低置信 true，转折风险 true，风险原因为低置信 + 语义错配。
  - `000300.SH`：正式标签 `low_volatility`，K 线语义代理 `neutral`，当前段 `6` 天，波动 `medium`，低置信 true，转折风险 true，风险原因为低置信 + 语义错配。
  - `000905.SH`：正式标签 `neutral`，K 线语义代理 `neutral`，当前段 `11` 天，波动 `medium`，低置信 true，转折风险 true，风险原因主要是低置信。
  - `000852.SH`：正式标签 `neutral`，K 线语义代理 `trend_up`，当前段 `12` 天，波动 `medium`，低置信 true，转折风险 true，风险原因为低置信 + 语义错配。
- AI 判断：
  - 当前大盘环境判断不是“只看当日数据”；报告已经使用长期 K 线代理、历史窗口、状态持续天数、转折点、未来 5/10/20 日分层、多指数分歧和低置信画像参与评估。
  - 当前市场状态不是完全随机上窜下跳，但稳定性仍不足；状态段中位数约 `2` 天、短状态段比例约 `55%`，说明存在明显碎片化噪声。
  - 多轴共识主因显示：`semantic_mismatch_axis` 与 `low_confidence_axis` 各主导 2 个指数；按窗口计数，语义错配更突出。人话是当前最大问题不是“没字段”，而是标签含义和真实 K 线阶段不够一致，且模型把握度偏低。
  - 不支持把当前 `market_environment` 直接当强交易信号或 RL 强输入；支持继续把多轴评估作为长期干净底座，用于定位标签/训练口径问题。
- 对交易赚钱的直接意义：
  - 正收益：减少把“低置信、语义错配、变盘附近”的环境误读成买入或加仓机会。
  - 风险控制：避免 RL 学到“标签一变就交易”的噪声行为，先让环境输入更像事实，而不是事后收益倒推出来的故事。
- 验收标准：
  - 验证报告必须同时回答准确率、稳定性、转折捕获、置信度、低波桶错配、多指数分歧和板块/宽度旁证。
  - 任何候选表达只有在跨指数、跨窗口稳定改善这些指标，且不引导直接加仓时，才允许进入下一轮评审。
- 下一步建议：
  - 推荐方案：进入 P3，基于 `member_history_audit` 把 SectorEnv resonance 分成“2026-03-01 之后部分快照可回放”和“更早历史 research-only”两条读法。
  - 备选方案：先做 MarketEnv 弱监督标签重建设计，但这会进入训练/标签治理，成本更高，应作为长期 P4/P5 独立任务推进。

## P3 SectorEnv resonance 覆盖判断（北京时间 2026-05-05）

- 执行目标：判断板块环境里的多日共振 `sector_heat_resonance_*` 是否可以作为比单日热度更平滑的环境旁证，并明确哪些历史范围可验证、哪些只能研究。
- 当前证据：
  - 365 日验证中 `sector_heat_level_code` 切换 `160` 次，`sector_heat_persistence_state` 切换 `37` 次，`sector_heat_resonance_level_code` 切换 `20` 次。
  - 人话：多日共振比单日热度平滑很多，更符合“板块阶段”这种慢变量，但历史成分边界仍限制了正式验证等级。
- governed-safe 覆盖结论：
  - `2026-03-01` 之前：没有历史成员生效日期，也没有对应快照链，必须保持 `research_only_member_snapshot_proxy`，不得声称 governed-safe。
  - `2026-03-01 -> 2026-05-03`：已有周度成员快照链，可做 `snapshot_archive_partial_only` 的部分快照回放；但快照间仍是周度近似，不是逐日真实入退。
  - `2026-05-03` 之后：只要周度归档持续，未来样本可逐步积累更干净的 governed-safe 证据。
- AI 判断：
  - 支持把 SectorEnv resonance 继续保留为只读环境旁证，用来确认或反证 MarketEnv。
  - 不支持现在把 SectorEnv resonance 接入 RL observation、selector、cap_factor、订单、仓位或 Team Gate。
  - 真正长期干净方案不是伪造旧历史，而是从现在起持续归档快照，同时明确报告里的 claim boundary。
- 验收标准：
  - 每次 SectorEnv 报告必须带 `member_history_audit`，让人一眼知道本次验证是不是用了历史近似。
  - 只有当验证窗口完全落在可信快照覆盖区间，且没有 fallback / earliest-anchor / proxy window，才允许 `ready_for_governed_reference=true`。
- 下一步建议：
  - 推荐方案：继续周度归档 `ths_index / ths_member`，把 future governed-safe 样本越积越厚；旧历史不补假数据。
  - 备选方案：如果以后能获取带 `in_date/out_date` 的权威成分历史，再把 `historical_member_backfill_feasible` 升级为 true，并重跑长期验证。

## P4 RL 接入独立记录（北京时间 2026-05-05）

- 当前决策：RL 接入独立推进，不和 MarketEnv / SectorEnv 准确性改造混做。
- 当前状态：本轮没有修改 RL observation、reward、action、label、训练入口、serving、订单、仓位或 Team Gate。
- AI 判断：
  - 不支持把当前 `market_environment` 或 SectorEnv research-only 结论直接塞给 RL 放大。
  - 支持后续另开 RL 专项，只评估“环境多轴 facts 是否提升训练输入质量”，且先做离线验证和版本契约。
- 独立任务前置条件：
  - MarketEnv 多轴事实要通过跨指数、跨窗口稳定性验证。
  - SectorEnv 必须明确 `governed_reference_ready` 或 `research_only` 边界。
  - RL 输入必须有版本、manifest、latest/history、失败回退和消费者边界。
- 禁止事项：
  - 禁止把 `downtrend_low_volatility` 或 2024 年 9 月反弹包装成 RL reward 或做多标签。
  - 禁止把板块 research-only 结论伪装成正式 RL observation。
  - 禁止通过 reward / 参数把 selector、posterior、Team Gate 的职责偷偷转移给 RL。
- 验收标准：
  - RL 专项启动时必须有独立文档章节、独立验证命令、独立产物路径，不污染本轮 MarketEnv / SectorEnv 评估链。

## P5 MarketEnv 弱监督标签候选审计（北京时间 2026-05-05）

- 执行目标：进入长期标签重建的第一步，但只做可验证候选审计；人话是先回答“如果不用旧聚类标签，改用可解释 K 线事实当弱监督标签，会和现在差多少、是否更稳”，不直接训练、不替换正式标签。
- 执行方式：
  - 复用 `zservices/market_env/validation_report_service.py` 的长期 K 线语义代理 `semantic_proxy_environment`。
  - 新增 `weak_supervision_label_candidate_review`，候选版本为 `market_env_weak_supervision_kline_rules_v1`。
  - 只读输出 `current_label_agreement_rate / mismatch_rate / run_lengths / turn_capture / future_performance_by_environment / training_alignment_check / must_not_read_as`。
  - 不新增第二套 MarketEnv 主链，不改训练 target、正式 latest/history、RL、订单、仓位或 Team Gate。
- 最新 Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write"`。
  - `weak_supervision_label_candidate_review.status=candidate_observing`。
  - 当前正式标签与弱监督候选一致率均值约 `0.2447`，错配率约 `0.7553`。
  - 最大错配：`low_volatility -> neutral` 共 `769` 条；其次是 `trend_down -> high_volatility` 共 `304` 条、`low_volatility -> trend_up` 共 `180` 条。
  - 弱监督候选状态段中位数约 `3-4` 天，短状态段约 `39.8%-43.8%`；相比当前正式状态段中位数约 `2` 天、短状态段约 `55%`，候选更平滑。
  - 弱监督候选当前转折捕获率仍为 `0`；说明它现在更适合做标签重建样板，不足以直接解决变盘捕获。
- AI 判断：
  - 支持继续推进弱监督标签候选审计，因为它能清楚暴露当前标签和第一性原理 K 线阶段的错配结构。
  - 不支持直接训练或替换正式标签；候选虽然更平滑，但转折捕获未改善，直接接交易会有“更慢但不一定更准”的风险。
  - 当前最重要的长期问题是训练目标一致性：如果训练仍学旧聚类标签，而验证和业务想要的是弱监督阶段，系统会继续学错题。
- 对交易赚钱的直接意义：
  - 正收益：未来能减少“低波桶过宽、标签含义混乱”导致的错误交易环境输入。
  - 风险控制：先识别候选不足，避免把一个更平滑但转折弱的规则直接交给 RL 或仓位模块。
- 验收标准：
  - 下一轮必须做 paired no-write 对照：当前聚类标签 vs 弱监督候选标签，统一比较语义一致率、转折捕获、短状态段、未来收益/回撤分层。
  - 只有候选在跨指数、跨窗口稳定改善，并且不损害转折捕获，才允许进入训练候选评审。
- 下一步建议：
  - 推荐方案：做 `market_env_label_candidate_paired_review` 只读对照报告，专门比较当前标签、弱监督候选、转折保护弱监督候选三者，不训练、不接 RL。
  - 备选方案：先改弱监督规则提升转折捕获；代价是容易变成调参，必须保持 no-write 对照和停止条件。

## P6 MarketEnv 标签候选配对 no-write 对照（北京时间 2026-05-05）

- 执行目标：把“当前聚类标签、第一性原理弱监督标签、转折保护弱监督标签”放到同一张表里比较；人话是只看谁更准、更稳、更不漏拐点，不训练、不接 RL、不改正式标签。
- 执行方式：
  - 新增 `market_env_label_candidate_paired_review`。
  - 候选 1：`current_market_env_label`，当前正式标签，只作为对照基线。
  - 候选 2：`first_principles_kline_weak_label_readonly`，长期 K 线规则弱监督候选。
  - 候选 3：`first_principles_kline_weak_label_turn_guarded_smoothing_readonly`，弱监督候选 + 3 日尾随平滑 + 转折风险保护。
  - 输出 `candidate_consensus / metric_delta_vs_current / turning_delta_vs_current / weak_turn_guarded_smoothing_summary / decision_read`；全部 `apply_path=readonly_or_zero_behavior`。
- 最新 Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write"`。
  - 当前标签：语义一致率约 `0.2447`，翻转率约 `0.1816`，短状态段约 `0.5526`，状态段中位数 `2` 天，标签候选口径转折捕获约 `0.3637`。
  - 弱监督候选：语义一致率 `1.0`，翻转率约 `0.1254`，短状态段约 `0.4227`，状态段中位数约 `3.25` 天，但转折捕获 `0.0`。
  - 转折保护弱监督候选：语义一致率约 `0.9761`，翻转率约 `0.1119`，短状态段约 `0.3625`，状态段中位数约 `4.25` 天，但转折捕获仍为 `0.0`。
- AI 判断：
  - 弱监督候选和转折保护弱监督候选确实更平滑，也显著修掉 `low_volatility` 吸收错配。
  - 但它们明显漏拐点：候选转折捕获没有改善，反而从当前标签候选口径的约 `0.3637` 降到 `0.0`。
  - 因此不支持进入训练、不支持替换正式标签、不支持接 RL；只能保留为长期标签重建的候选对照和问题定位工具。
- 对交易赚钱的直接意义：
  - 正收益：我们避免把“更平滑”误当成“更能赚钱”，防止系统在变盘时反应更慢。
  - 风险控制：明确停止条件，避免把弱监督标签直接喂给 RL，让 RL 学到“少换状态但漏掉关键拐点”的危险行为。
- 验收标准：
  - 候选若要进入下一阶段，必须同时改善语义一致、短状态段、低波错配和转折捕获；不能只改善平滑度。
  - 若转折捕获继续为 `0` 或显著低于当前标签候选口径，必须停止在只读层。
- 下一步建议：
  - 推荐方案：不要训练；下一步只做“转折定义/弱监督规则”问题定位，重点查为什么 K 线弱监督候选几乎不产生可捕获拐点。
  - 备选方案：设计 `transition_axis_weak_label_readonly`，把“趋势阶段”和“转折风险阶段”拆开，不再强迫单一标签同时承担趋势和拐点职责；代价是字段更多，必须继续 no-write。

## P7 弱监督候选漏拐点根因审计（北京时间 2026-05-05）

- 执行目标：只定位“弱监督候选为什么几乎不产生可捕获拐点”，不训练、不改标签、不接 RL。
- 执行方式：
  - 在 `market_env_label_candidate_paired_review` 下新增 `weak_label_turn_miss_rootcause_review`。
  - 对每个真实 MA20/MA60 转折代理日，查看 ±5 天窗口内弱监督候选标签分布、趋势符号分布、最近弱监督预测转折距离。
  - 输出 `rootcause_counts / top_rootcause / turn_rows / ai_read / must_not_read_as`。
- 最新 Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write"`。
  - 根因汇总：`neutral_bucket_masks_transition=24`，`volatility_or_low_vol_bucket_masks_transition=21`，`single_trend_sign_no_cross_in_turn_window=11`。
  - 最大主因：`neutral_bucket_masks_transition`。
- AI 判断：
  - 弱监督候选漏拐点不是单纯“平滑太强”，而是单一阶段标签把趋势转折压进了 `neutral / high_volatility / low_volatility` 桶里。
  - 人话：系统在很多真正 MA 趋势拐点附近说的是“震荡/波动/低波”，而不是“趋势正在翻转”，所以按 `trend_up/trend_down` 标签切换去算转折时自然抓不到。
  - 这说明长期方向应该拆轴：`market_stage_axis` 继续描述趋势/波动/震荡阶段，`transition_axis` 单独描述拐点/变盘风险；不要强迫一个 `market_environment` 同时承担阶段和拐点职责。
- 对交易赚钱的直接意义：
  - 正收益：避免把“更稳的阶段标签”误用成“更会抓变盘”的信号。
  - 风险控制：未来 RL 若需要转折信息，应读取单独 transition facts，而不是从平滑阶段标签里猜。
- 验收标准：
  - 若下一步拆 `transition_axis_weak_label_readonly`，必须只读输出，且与阶段标签分开验证。
  - transition 轴必须验证真实转折捕获、提前/滞后天数、误报率、低置信重叠和未来回撤风险；不得用未来收益反向定义当天转折。
- 下一步建议：
  - 推荐方案：设计并实现 `transition_axis_weak_label_readonly` 只读轴，用 MA 交叉邻近、RSI shock、60 日位置快速变化、波动状态切换构造转折风险候选，并与当前标签分开评估。
  - 备选方案：继续调单一弱监督标签规则；不推荐，因为根因已经说明单一标签职责过载，继续调参可能只是把错误从一个桶挪到另一个桶。

## P10 low_volatility 标签治理方案只读评审（北京时间 2026-05-05）

- 执行目标：在 P9 已证明 `low_volatility` 不是干净低波标签后，做治理路线评审；人话是先判断“保留解释、重建标签、还是冻结强读法”哪条路更安全，不直接改交易系统。
- 流程复杂度自检：
  - 当前流程已有 P5-P9 证据链，最慢处是继续堆 transition 阈值会反复调参但不解决低波标签含义混乱。
  - 新增内容只有一个只读顶层字段 `low_volatility_label_governance_review`，没有新增模型、调度、训练、latest/history 或正式消费者。
  - 防止的真实风险：把 `low_volatility` 误当低风险、加仓、RL 强输入，导致交易在边界不确定或低置信环境中放大错误。
  - 更小方案是只在文档写结论；不够，因为消费者无法从 no-write 报告稳定读取治理建议。
  - 删除/降级条件：若后续正式标签版本、置信度校准、manifest、影子回测已落地，本字段降级为历史治理证据，不再作为主决策入口。
- 架构结论：
  - 当前结构：P5-P9 已有 `confidence_system_review / weak_supervision_label_candidate_review / market_env_label_candidate_paired_review / low_volatility_boundary_confidence_review / low_volatility_taxonomy_consensus_review`。
  - 目标结构：新增顶层 `low_volatility_label_governance_review`，只汇总路线选择，不产生新标签、不接 RL、不改变正式 `market_environment`。
  - 迁移动线：先只读治理建议；下一阶段若推进，必须另起标签版本和置信度校准版本，再做 shadow/no-write 验证与消费者迁移。
- 技术军师结论：
  - 支持 P10，因为 P9 的真实低波占比只有约 `4.39%`，边界不确定约 `77.02%`，继续把它当低风险强信号风险很高。
  - 反对直接接正式标签、训练 target、RL observation、订单、仓位或 Team Gate；这会把脏标签放大成真钱风险。
  - 推荐方案（最省心）：短期冻结 `low_volatility` 强交易读法，只作为弱信号/风险提示；中长期走 `rebuild_label_and_confidence_calibration_readonly`，重建标签边界并同步校准置信度。
  - 备选方案（更强但更复杂）：重新设计多轴 MarketEnv label schema，把趋势、波动、震荡、转折拆成独立事实轴；代价是需要版本、回测、影子消费者和迁移计划。
- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 P10 契约，固定字段、生产者、消费者、禁止接线边界。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_low_volatility_label_governance_review`，复用既有 P5-P9 证据生成顶层只读评审。
  - `tools/diagnostics/build_market_env_validation.py`：短报告同步输出 `low_volatility_label_governance_review`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补充版本、只读边界、三条治理选项、禁止接线字段断言。
- Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... generate_market_env_validation_report(..., write=False) ... PY"`。
  - `status=ok`。
  - `recommended_readonly_option=rebuild_label_and_confidence_calibration_readonly`。
  - 关键证据：`sample_count_total=1549`，`true_low_volatility_share≈0.0439`，`boundary_uncertain_share≈0.7702`，`low_confidence_share≈0.8173`，`medium_volatility_share≈0.6372`，`semantic_mismatch_share≈0.8334`。
- AI 判断：
  - 当前 `low_volatility` 更像“边界吸收桶”，不是“低风险可加仓状态”。
  - 对最终交易更有用的长期方案，是重建标签边界并校准置信度；否则 RL 和交易策略会把错误环境输入学成稳定但危险的规则。
  - P10 仍是只读评审，不是正式治理执行；没有改变任何训练、交易、仓位或 Team Gate 行为。
- 验收标准：
  - Docker 内 `py_compile + ruff + pytest` 通过。
  - no-write 报告顶层能读到 `low_volatility_label_governance_review`，且 `must_not_read_as` 明确包含 `market_env_training_target_change / rl_observation_change / trading_decision_change / team_gate_or_position_sizing_signal`。
  - 后续若要从评审进入执行，必须先补 label_version、confidence calibration version、manifest、latest/history、失败回退和影子验证。
- 下一步建议：
  - 推荐方案：进入 P11，设计“低波标签重建 + 置信度校准”的只读候选规格，先定义新标签职责、输入事实、版本和验证指标，不接正式消费者。
  - 备选方案：先暂停 MarketEnv 标签改造，转去做 SectorEnv governed-safe 样本积累；代价是 MarketEnv 低波问题会继续留在报告里，只能靠禁止强读法防风险。

## P11 low_volatility 标签重建与置信度校准候选规格（北京时间 2026-05-05）

- 执行目标：把 P10 推荐的“重建标签边界 + 校准置信度”落成 no-write 候选规格；人话是先把下一版低波标签怎么拆、置信度怎么校准、将来怎么验证和回退说清楚，不改正式交易。
- 流程复杂度自检：
  - 当前流程已有 P9 边界证据和 P10 治理路线，最容易返工处是直接写新标签或新产物，导致消费者和字段口径混乱。
  - 新增内容只有 `low_volatility_rebuild_candidate_spec_review`，没有新增调度、训练、正式 latest/history/manifest 或正式消费者。
  - 防止的真实风险：只说“要重建”，但没有 label_version、confidence version、验证窗口、回退和禁止接线，后续容易被误接进 RL 或交易。
  - 不新增会造成的后果：P10 结论只能停留在建议，无法被 no-write 报告稳定消费和验收。
  - 更小方案是只写文档；不选，因为报告字段本身就是后续自动审计和读板的可执行状态变化。
  - 降级条件：后续如果正式候选产物、manifest 和影子验证已落地，本字段降级为设计草案引用，不再作为主证据。
- 架构结论：
  - 当前结构：正式 `market_environment` 仍不变；P9/P10 已输出低波边界证据和治理路线。
  - 目标结构：新增顶层 `low_volatility_rebuild_candidate_spec_review`，只定义候选标签、候选置信度规则、验证计划、产物契约草案和回退策略。
  - 迁移动线：P11 只读规格 → P12 影子候选产物 no-write/diagnostic → P13 历史窗口验证 → 通过后才讨论 bounded responsibility transfer。
- 技术军师结论：
  - 支持 P11，因为 `boundary_uncertain_share≈77.02%`、`low_confidence_share≈81.73%`、`semantic_mismatch_share≈83.34%`，说明低波标签必须拆语义和校准置信度。
  - 反对现在写正式 latest/history/manifest；这会把“候选规格”伪装成“可消费产物”。
  - 推荐方案（最省心）：候选标签先拆为 `true_low_volatility_readonly_candidate`、`low_volatility_boundary_uncertain_readonly_candidate`、`low_volatility_trend_context_readonly_candidate` 三类，再用影子验证证明是否真的有交易分层价值。
  - 备选方案（更强但更复杂）：直接设计 MarketEnv 多轴新 schema；代价是会影响更多消费者、测试和文档，不适合在 P11 一步完成。
- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 P11 契约，明确字段、来源、验证计划、产物草案和禁止接线。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_low_volatility_rebuild_candidate_spec_review` 并挂到顶层报告。
  - `tools/diagnostics/build_market_env_validation.py`：短报告输出 P11 字段。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补候选版本、三类候选标签、置信度规则、验证计划、no-write 产物策略和禁止接线断言。
- Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... generate_market_env_validation_report(..., write=False) ... PY"`。
  - `status=ok`。
  - `review_version=low_volatility_rebuild_candidate_spec_review_v1`。
  - `candidate_label_version_draft=market_env_low_volatility_rebuild_candidate_v1_readonly`。
  - `confidence_calibration_version_draft=market_env_confidence_calibration_candidate_v1_readonly`。
  - `readiness.ready_for_shadow_spec_review=true`，`readiness.ready_for_formal_promotion=false`。
  - 候选标签：`true_low_volatility_readonly_candidate / low_volatility_boundary_uncertain_readonly_candidate / low_volatility_trend_context_readonly_candidate`。
  - `artifact_contract_draft.write_policy=no_write_in_p11`。
- AI 判断：
  - P11 已把“低波标签治理”从口头建议变成可审计规格，但仍没有改变任何正式交易行为。
  - 当前最科学的方向不是继续优化单一 `market_environment` 标签，而是把低波桶拆为“真实低波、边界不确定、趋势上下文”，并让置信度说明自己是否可信。
  - 对交易赚钱的直接意义：未来能减少“低波=安全”的误读，避免 RL 和策略在脏标签上学到错误加仓逻辑。
- 验收标准：
  - Docker 内 `py_compile + ruff + pytest` 通过。
  - no-write 报告顶层能稳定读到 P11 字段，且正式发布 readiness 必须为 false。
  - `must_not_read_as` 必须包含 `formal_label_mapping_change / market_env_training_target_change / rl_observation_change / trading_decision_change / formal_latest_history_manifest_written`。
- 下一步建议：
  - 推荐方案：推进 P12，基于 P11 规格生成“影子候选标签 daily rows”诊断产物，但仍 `no formal latest`，只写研究/诊断路径或先 no-write 打印摘要。
  - 备选方案：先只跑历史窗口评估，不落影子产物；代价是调试不方便，后续难追溯每一天为什么被分到候选标签。

## P12 low_volatility 影子候选逐日行诊断（北京时间 2026-05-05）

- 执行目标：基于 P11 规格生成低波候选标签逐日行；人话是把每一天为什么被读成“真实低波 / 边界不确定 / 趋势上下文”摊开，方便后续历史验证和调试。
- 流程复杂度自检：
  - 当前流程已有 P11 候选规格，最容易返工处是没有逐日行，导致只能看汇总比例，无法解释某一天为什么被归类。
  - 新增内容只有顶层 `low_volatility_shadow_candidate_daily_rows_review`，嵌入 MarketEnv validation 诊断报告；没有新增正式 latest/history/manifest、训练入口、RL 输入或交易消费者。
  - 防止的真实风险：只看汇总会把标签重建做成黑箱，后续发现问题时无法追溯具体日期、指数、原因码和置信度。
  - 不新增会造成的后果：P13 历史窗口验证只能看平均数，不能抽查逐日分类是否合理。
  - 更小方案是只打印摘要；不选，因为逐日 rows 是后续验证和调试的最低可执行证据。
  - 降级条件：如果后续有正式 shadow candidate artifact，本字段可降级为报告内摘要，逐日行改由专门研究产物承接。
- 架构结论：
  - 当前结构：P12 只复用同一次 validation 已合并的 `frames_by_symbol`，不另起数据源。
  - 目标结构：顶层新增 `low_volatility_shadow_candidate_daily_rows_review`，输出候选版本、置信度版本、逐日 rows、按指数分布、候选标签未来表现摘要和禁止接线边界。
  - 迁移动线：P12 逐日 rows → P13 历史窗口验证 → 若通过，再讨论是否写研究路径 shadow artifact；仍不能直接进入正式消费者。
- 技术军师结论：
  - 支持 P12，因为它把低波标签治理从“汇总判断”推进到“逐日可解释证据”，更方便找错和提高准确率。
  - 反对 P12 写正式 latest/history/manifest；当前仍是诊断嵌入字段，`formal_latest_written=false`。
  - 推荐方案（最省心）：先用 P12 rows 做 P13 历史窗口验证，重点看三类候选标签的未来收益、回撤、波动和转折覆盖是否有稳定分层。
  - 备选方案（更强但更复杂）：立即写 `runtime_data/tmp` 研究产物；代价是新增产物生命周期和清理规则，当前还没必要。
- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 P12 契约，明确逐日 rows 来源、字段、future 字段用途和禁止接线。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_low_volatility_shadow_candidate_daily_rows_review`，按 P11 三类候选输出逐日行。
  - `tools/diagnostics/build_market_env_validation.py`：短报告同步输出 P12 字段。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补字段回归和三类候选分类单测。
- Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... generate_market_env_validation_report(..., write=False) ... PY"`。
  - `status=ok`。
  - `review_version=low_volatility_shadow_candidate_daily_rows_review_v1`。
  - `row_count_total=1549`。
  - 候选分布：`low_volatility_trend_context_readonly_candidate=1275`，`low_volatility_boundary_uncertain_readonly_candidate=206`，`true_low_volatility_readonly_candidate=68`。
  - `ready_for_shadow_history_validation=true`，`ready_for_formal_promotion=false`。
  - `diagnostic_write_policy=embedded_in_market_env_validation_report_only`，`formal_latest_written=false`，`classification_uses_future_data=false`。
- AI 判断：
  - P12 进一步证明当前 low_volatility 桶主要不是“纯低波”，而是大量趋势上下文和边界不确定样本。
  - 真正低波逐日样本只有 `68 / 1549`，与 P9 真实低波计数对齐；这说明 P12 没有自造新口径。
  - 对交易赚钱的直接意义：未来可以验证“真实低波是否真的回撤更小、边界不确定是否风险更高、趋势上下文是否应该交给趋势轴”，避免把低波桶一刀切成加仓信号。
- 验收标准：
  - Docker 内 `py_compile + ruff + pytest` 通过。
  - 单测覆盖 P12 字段存在、三类候选标签分类、future 字段只作 validation-only。
  - no-write 报告中 `formal_latest_written=false`、`classification_uses_future_data=false`、`ready_for_formal_promotion=false`。
- 下一步建议：
  - 推荐方案：推进 P13，对 P12 三类候选做历史窗口验证，按全历史、年度、最近 120 交易日、转折窗口分别看未来收益/回撤/波动/转折覆盖。
  - 备选方案：先抽样人工复核 P12 rows 的典型日期；更安全但慢，建议作为 P13 的辅助而不是阻塞项。

## P13 low_volatility 影子候选历史窗口验证（北京时间 2026-05-05）

- 执行目标：验证 P12 三类低波候选在历史窗口里是否真的有分层价值；人话是看“真实低波是否比边界不确定更安全、更值得信”，而不是只看分类名字好不好听。
- 流程复杂度自检：
  - 当前流程已有 P12 逐日 rows，最容易返工处是只看全样本平均，忽略年度、近期和转折窗口稳定性。
  - 新增内容只有 `low_volatility_shadow_candidate_history_validation_review`，复用 P12 rows，不新增正式产物、不新增门禁、不接交易。
  - 防止的真实风险：只凭 P12 分类规则就推进产物，可能把“看起来合理”的候选标签接入后续系统，但历史分层并不稳定。
  - 不新增会造成的后果：无法回答用户最关心的“历史长期 K 线真实情况能不能验证准确率和改进方案”。
  - 更小方案是只看 P12 全历史 `future_performance_by_candidate_label`；不选，因为 P13 需要明确年度、近期和转折窗口验证口径。
  - 降级条件：若后续有更完整 shadow artifact + 回测报告，P13 字段降级为 validation report 摘要。
- 架构结论：
  - 当前结构：P13 只读取同一报告内 `low_volatility_shadow_candidate_daily_rows_review.rows`。
  - 目标结构：顶层新增 `low_volatility_shadow_candidate_history_validation_review`，输出全历史、最近 120/252 候选行、年度、转折窗口和候选 delta 摘要。
  - 迁移动线：P13 只读历史验证 → P14 可选研究 shadow artifact 或更深窗口验证 → 仍不能跳过 bounded responsibility transfer。
- 技术军师结论：
  - 支持 P13，因为它首次把“低波候选是否更有用”落到收益、回撤、波动、转折覆盖这些历史事实。
  - 反对把 P13 当正式门禁；当前有分层证据，但转折覆盖条件未完全通过。
  - 推荐方案（最省心）：下一步先做更深窗口验证或研究 shadow artifact，用于追溯典型日期和年度稳定性；不进入正式交易。
  - 备选方案（更强但更复杂）：直接产出 `runtime_data/tmp` 研究影子产物；代价是新增产物生命周期和清理策略。
- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 P13 契约，固定来源、窗口、结论边界和禁止接线。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_low_volatility_shadow_candidate_history_validation_review`，复用 P12 rows 做窗口验证。
  - `tools/diagnostics/build_market_env_validation.py`：短报告同步输出 P13 字段。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补 P13 字段断言和窗口汇总单测。
- Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... generate_market_env_validation_report(..., write=False) ... PY"`。
  - `status=ok`。
  - `review_status=candidate_separation_observed_readonly`。
  - `source_row_count_total=1549`。
  - 全历史候选分布：`trend_context=1275`，`boundary_uncertain=206`，`true_low=68`。
  - `true_low`：20 日收益均值约 `-0.000062`，20 日最大回撤均值约 `-0.03564`。
  - `boundary_uncertain`：20 日收益均值约 `-0.01120`，20 日最大回撤均值约 `-0.04255`。
  - `trend_context`：20 日收益均值约 `0.00749`，20 日最大回撤均值约 `-0.04132`。
  - `true_vs_boundary_future_20d_return_mean_delta≈0.01114`，`true_vs_boundary_future_20d_max_drawdown_mean_delta≈0.00691`。
  - 支持条件：样本覆盖 `pass`；真实低波不差于边界不确定 `pass`；边界不确定转折覆盖不低于真实低波 `fail`；正式晋级 `observe_only`。
- AI 判断：
  - 历史上“真实低波”确实比“边界不确定”在 20 日收益和回撤上更好，说明拆分低波桶有交易解释价值。
  - 但转折覆盖条件未通过，说明边界不确定不等于所有转折风险；不能把它直接变成卖出、减仓或 Team Gate 信号。
  - `trend_context` 20 日收益最好但回撤仍深，说明它更可能属于趋势轴职责，不应继续塞在 low_volatility 主桶里。
- 对交易赚钱的直接意义：
  - 正收益：低波拆分能帮助系统避免把较差的边界不确定样本误当安全低波。
  - 风险控制：当前证据支持继续影子验证，不支持正式接入；能避免“看到一个指标好就马上上交易”的过拟合风险。
- 验收标准：
  - Docker 内 `py_compile + ruff + pytest` 通过。
  - no-write 报告能输出 P13 字段，且 `ready_for_formal_promotion=false`、`formal_latest_written=false`。
  - P13 结论必须同时给出通过项和失败项，不能只报好消息。
- 下一步建议：
  - 推荐方案：推进 P14，生成 `runtime_data/tmp` 研究影子产物或更深窗口读板，专门追溯年度稳定性和典型日期；仍不接正式消费者。
  - 备选方案：先人工抽查 P13 中三类候选的代表日期，再决定是否写研究产物；更稳但慢。

## P14 low_volatility 影子候选研究读板产物（北京时间 2026-05-05）

- 执行目标：把 P12/P13 的低波影子候选 rows、历史窗口验证和典型日期，写成 `runtime_data/tmp` 研究读板产物；人话是给后续复盘一个固定文件，不用每次在超大 validation 报告里翻字段。
- 流程复杂度自检：
  - 当前流程已有 P12 rows 与 P13 历史验证，最慢处是人工追溯典型日期时要重复跑 no-write 并手动过滤。
  - 新增步骤只有显式 CLI 开关 `--write-low-vol-shadow-research`；默认不写，避免日常 validation 自动生成额外产物。
  - 新增产物仅在 `runtime_data/tmp`：`market_env_low_volatility_shadow_candidate_research_last.json` 与 history；不覆盖正式 `market_env_validation_last.json`。
  - 防止的真实风险：研究结论无法复盘、无法给新 AI 或人类快速读取典型样本，后续容易重复分析。
  - 不新增会造成的后果：P13 虽有验证结论，但缺少固定研究读板，典型日期和年度稳定性复核效率低。
  - 删除/降级条件：若未来正式 shadow artifact 成熟，P14 研究读板可以降级为摘要或被正式 shadow artifact 替代。
- 架构结论：
  - 当前结构：正式 MarketEnv validation 仍是 `runtime_data/market_env_validation_last.json`；P14 不改它。
  - 目标结构：新增 `runtime_data/tmp/market_env_low_volatility_shadow_candidate_research_last.json`，只消费同次 P12/P13 字段，写代表样本、窗口验证和禁止接线边界。
  - 迁移动线：P14 研究读板 → P15 年度/典型日期深复核 → 若证据仍稳定，再讨论是否做 shadow artifact 生命周期治理。
- 技术军师结论：
  - 支持 P14，因为它把“可验证结论”固化成研究读板，方便长期调试和人类复盘。
  - 反对默认写入或覆盖正式 validation latest；因此实现为显式开关，且可配输出根目录。
  - 推荐方案（最省心）：用 P14 产物做 P15 年度稳定性和典型日期复核，暂不接正式消费者。
  - 备选方案（更强但更复杂）：把 P14 升级成有保留策略、读板消费者、周更调度的完整 shadow artifact；当前不建议，因为证据还没到正式影子生命周期阶段。
- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 P14 研究读板产物契约。
  - `zservices/market_env/validation_report_service.py`：新增 `build_low_volatility_shadow_candidate_research_payload` 与 `write_low_volatility_shadow_candidate_research_artifact`。
  - `tools/diagnostics/build_market_env_validation.py`：新增 `--write-low-vol-shadow-research` 与 `--low-vol-shadow-research-output-root`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补研究读板写入 `tmp`、正式消费者为空、禁止接线字段断言。
- Docker 产物读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write --write-low-vol-shadow-research"`。
  - 写入文件：`runtime_data/tmp/market_env_low_volatility_shadow_candidate_research_last.json`。
  - 历史文件：`runtime_data/tmp/market_env_low_volatility_shadow_candidate_research_history/20260505T045830Z_0f2e7d218f67_low_vol_shadow_research.json`。
  - `row_count_total=1549`。
  - 候选分布：`trend_context=1275`，`boundary_uncertain=206`，`true_low=68`。
  - `history_validation_status=candidate_separation_observed_readonly`。
  - `ready_for_formal_promotion=false`，`formal_latest_written=false`，`formal_consumers=[]`。
  - `representative_rows_count=15`，即三类候选各取最多 5 条代表样本，方便人工/AI 快速复核。
- AI 判断：
  - P14 没有提高或改变交易行为，但显著提高了后续复盘效率和可追溯性。
  - 当前最有价值的信息仍是：真实低波比边界不确定的 20 日收益/回撤更好，但边界不确定不是纯转折风险信号。
  - 因此 P14 只能作为研究读板，不应进入训练、RL、交易、仓位或 Team Gate。
- 验收标准：
  - Docker 内 `py_compile + ruff + pytest` 通过。
  - CLI 使用 `--no-write --write-low-vol-shadow-research` 时，只写 `runtime_data/tmp` 研究产物，不刷新正式 MarketEnv validation latest。
  - 研究产物必须包含 `formal_consumers=[]`、`formal_latest_written=false` 和 `must_not_read_as` 禁止接线字段。
- 下一步建议：
  - 推荐方案：推进 P15，用 P14 研究读板做年度稳定性和代表日期复核，找出“真实低波 / 边界不确定 / 趋势上下文”在不同年份和指数上的失效场景。
  - 备选方案：暂停低波专项，先整理阶段总结；代价是还没有完成典型日期复核，后续正式影子产物设计证据不足。

## P15 low_volatility 年度稳定性与代表日期复核（北京时间 2026-05-05）

- 执行目标：用 P14 研究读板复核三类低波候选在不同年份和典型日期上是否稳定；人话是专门找“看起来有效的规则在哪些年份会失效”，避免把平均数好看的候选接进交易。
- 流程复杂度自检：
  - 当前流程已有 P14 研究读板，最慢处是年度和代表日期人工筛查重复劳动。
  - 新增内容只是在 P14 payload 内追加 `annual_stability_and_representative_case_review`，不新增产物路径、不新增调度、不新增正式消费者。
  - 防止的真实风险：P13 全历史显示真实低波优于边界不确定，但年度拆开后可能反转；若不查，会把年份不稳定的规则误当长期稳定规律。
  - 不新增会造成的后果：无法回答“不同年份/指数是否稳定”这个正式接线前的关键问题。
  - 更小方案是只人工看 P14 文件；不选，因为 AI 应该自动审阅大数据并给人类结论。
  - 降级条件：若 P16 失效根因完成并形成更稳定规则，P15 只保留为阶段性审计证据。
- 架构结论：
  - 当前结构：P15 不改 `market_env_validation_last.json`，只扩展 `runtime_data/tmp/market_env_low_volatility_shadow_candidate_research_last.json` 的研究读板内容。
  - 目标结构：新增 `annual_failure_scenarios / representative_case_review / failed_support_conditions / recommended_next_step`。
  - 迁移动线：P15 找失效场景 → P16 做失效根因与规则修正建议 → 再决定是否继续 shadow artifact 生命周期。
- 技术军师结论：
  - 支持 P15，因为它发现了 P13 全历史均值掩盖的年度反转。
  - 反对进入正式 shadow 生命周期治理；年度失效还没解释清楚。
  - 推荐方案（最省心）：先做 P16 年度失效根因，重点查 2023/2024 为什么真实低波反而弱于边界不确定。
  - 备选方案（更强但更复杂）：直接重写候选规则，把年份和指数状态加入候选分类；不推荐，因为容易过拟合年份。
- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 P15 研究读板子契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_annual_stability_and_representative_case_review`，挂入 P14 payload。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补年度失效、代表日期 flags、禁止接线字段断言。
- Docker 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write --write-low-vol-shadow-research"`。
  - `row_count_total=1549`。
  - `history_validation_status=candidate_separation_observed_readonly`。
  - `annual_failure_count=4`。
  - 年度失效：
    - `2022`：真实低波样本缺失，`true_low_sample_count=0`。
    - `2023`：真实低波收益和回撤均弱于边界不确定，20 日收益差约 `-0.01773`，20 日回撤差约 `-0.01381`。
    - `2024`：真实低波收益和回撤均弱于边界不确定，20 日收益差约 `-0.04319`，20 日回撤差约 `-0.00143`。
    - `2026`：真实低波样本缺失，`true_low_sample_count=0`。
  - 代表日期复核：`representative_case_count=15`。
  - 失败支持条件：`boundary_uncertain_has_at_least_true_low_turn_overlap=fail`。
  - 推荐下一步：`deeper_failure_case_review_before_formal_shadow_lifecycle`。
- AI 判断：
  - P13 的全历史分层不能直接推广到所有年份；2023/2024 已出现年度反转。
  - “真实低波”这个候选定义仍可能过窄或受年份/指数状态影响，不能直接上正式 shadow 生命周期。
  - `boundary_uncertain` 不是纯风险信号；它在某些年份反而比真实低波更好，说明它可能混入了反弹或趋势修复环境。
- 对交易赚钱的直接意义：
  - 正收益：提前发现年度反转，避免系统用真钱验证一个在 2023/2024 失效的规则。
  - 风险控制：现在应继续根因分析，而不是把候选标签接到 RL 或仓位。
- 验收标准：
  - Docker 内 `py_compile + ruff + pytest` 通过。
  - P14 研究读板能输出 P15 字段，且列出年度失效场景和失败支持条件。
  - 研究读板仍保持 `formal_latest_written=false / formal_consumers=[] / must_not_read_as`。
- 下一步建议：
  - 推荐方案：推进 P16，针对 2023/2024 年度反转做失效根因审计，拆解指数、候选标签、趋势方向、波动状态、置信度、未来回撤和代表日期。
  - 备选方案：暂停低波专项做阶段总结；不推荐，因为已经发现关键年度反转，应该先解释清楚再总结。

## P16 low_volatility 年度反转失效根因审计（北京时间 2026-05-05）

- 执行目标：解释 P15 中 `2023/2024` 为什么出现“真实低波弱于边界不确定”的年度反转；人话是查清楚这个候选标签到底哪里失效，避免把错误规则接进交易。
- 流程复杂度自检：
  - 当前流程已有 P14 研究读板和 P15 年度失效场景，最重处是如果不自动拆根因，人类需要手工翻 1549 条逐日样本。
  - 新增内容只是在 P14 研究读板内追加 `annual_failure_rootcause_review`，不新增文件路径、不新增调度、不新增正式消费者。
  - 防止的真实风险：把 `boundary_uncertain` 简单读成风险桶，但它在 2023/2024 可能混入修复/反弹样本。
  - 不新增会造成的后果：只知道年度反转，不知道该停、该拆、还是该继续验证。
  - 更小方案是人工抽查；不选，因为 AI 应该自动审阅大数据并把结论告诉人类。
  - 降级条件：若 P17 拆出更稳定的修复上下文候选，P16 只保留为失效根因证据。
- 架构结论：
  - 当前结构：P16 仍只扩展 `runtime_data/tmp/market_env_low_volatility_shadow_candidate_research_last.json`。
  - 目标结构：新增 `annual_failure_rootcause_review`，输出 `target_periods / rootcause_by_period / rootcause_counts / recommended_rule_adjustment_candidates`。
  - 迁移动线：P16 解释反转 → P17 只读拆分 boundary_uncertain 修复上下文 → 再决定是否继续 shadow artifact 生命周期。
- 技术军师结论：
  - 支持 P16，因为它把“年度失效”进一步落到可行动根因。
  - 反对继续把 `boundary_uncertain` 当统一风险标签；它显然不是单一风险桶。
  - 推荐方案（最省心）：P17 只读拆 `boundary_uncertain_repair_context`，专门识别 medium 波动 + 语义错配 + 低置信中的修复/反弹样本。
  - 备选方案（更强但更复杂）：重设整个低波候选 schema；不推荐，因为根因集中在 boundary_uncertain 子桶，不必推倒重来。
- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 P16 研究读板子契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_annual_failure_rootcause_review`，按年度拆指数、趋势方向、波动状态、原因码和代表样本。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补 rootcause counts、年度拆解、禁止接线断言。
- Docker 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write --write-low-vol-shadow-research"`。
  - `target_periods=[2022, 2023, 2024, 2026]`。
  - 根因计数：
    - `boundary_uncertain_contains_medium_volatility_repair_samples=4`。
    - `boundary_uncertain_contains_semantic_mismatch_repair_samples=4`。
    - `boundary_uncertain_return_better_than_true_low=2`。
    - `boundary_uncertain_drawdown_shallower_than_true_low=2`。
    - `true_low_sample_missing=2`。
    - `true_low_sample_too_sparse=1`。
  - 2023 根因：真实低波 24 条，20 日收益均值约 `-3.29%`，边界不确定 114 条，20 日收益均值约 `-1.52%`；边界不确定主要由 `semantic_mismatch=109`、`low_confidence=107`、`medium_volatility=97` 构成。
  - 2024 根因：真实低波只有 5 条且 20 日收益均值约 `-3.72%`，边界不确定 32 条且 20 日收益均值约 `+0.60%`；边界不确定主要由 `low_confidence=24`、`semantic_mismatch=24`、`medium_volatility=21` 构成。
- AI 判断：
  - 年度反转不是 P12/P13 算错，而是 `boundary_uncertain` 不是单一风险桶。
  - `boundary_uncertain` 中的 medium 波动 + 语义错配 + 低置信，部分年份可能代表“修复/反弹前的不确定”，而不只是“危险”。
  - `true_low` 样本在 2024 过少，且集中在下跌后的低波阶段，因此不能被读作稳定安全信号。
- 对交易赚钱的直接意义：
  - 正收益：避免错杀边界不确定中的修复机会。
  - 风险控制：避免把真实低波误读成一定安全；在弱趋势/下跌低波中仍可能继续亏。
- 验收标准：
  - Docker 内 `py_compile + ruff + pytest` 通过。
  - 研究读板能输出 `annual_failure_rootcause_review`，并列出年度根因、代表样本和规则调整候选。
  - 仍保持 `formal_latest_written=false / formal_consumers=[] / must_not_read_as`。
- 下一步建议：
  - 推荐方案：推进 P17，只读拆分 `boundary_uncertain_repair_context`，验证它是否能解释 2023/2024 的反弹样本，同时继续禁止正式接线。
  - 备选方案：阶段性总结 P10-P16；不推荐，因为已经找到了明确可拆的子桶，继续 P17 更能提高环境判断准确率。

## P17 boundary_uncertain 修复上下文只读拆分（北京时间 2026-05-05）

- 执行目标：在 `low_volatility_boundary_uncertain_readonly_candidate` 内拆出 `boundary_uncertain_repair_context` 子桶；人话是验证“边界不确定里是不是有一部分其实是修复/反弹机会，而不是纯风险”。
- 流程复杂度自检：
  - 当前流程已有 P16 根因，最容易返工处是继续把 `boundary_uncertain` 当统一风险桶。
  - 新增内容只是在 P14 研究读板内追加 `boundary_uncertain_repair_context_review`，不新增产物路径、不新增正式消费者、不改交易行为。
  - 防止的真实风险：错杀边界不确定中的修复/反弹样本，或者反过来把所有边界不确定都当机会。
  - 不新增会造成的后果：P16 找到“修复样本混入”但不能量化该子桶是否真的有分层价值。
  - 更小方案是只写建议；不选，因为已有逐日 rows，可以直接做历史验证。
  - 降级条件：若后续 P18 证明分年不稳定，该字段只保留为失败证据，不再推进规则候选。
- 架构结论：
  - 当前结构：P17 仍只扩展 `runtime_data/tmp/market_env_low_volatility_shadow_candidate_research_last.json`。
  - 目标结构：新增 `boundary_uncertain_repair_context_review`，输出修复上下文规则、总体分层、分年度分层和禁止接线边界。
  - 迁移动线：P17 修复上下文只读拆分 → P18 分年稳定性/失效复核 → 再决定是否设计下一版候选规则。
- 技术军师结论：
  - 支持 P17，因为它用历史数据验证 P16 根因，而不是凭直觉改规则。
  - 反对把 `repair_context` 直接读成买入/加仓信号；2026 已显示该子桶会失效。
  - 推荐方案（最省心）：P18 专门审计 repair_context 的分年稳定性和 2026 失效根因。
  - 备选方案（更强但更复杂）：直接把 repair_context 加入候选标签 schema；不推荐，因为 2026 负向很明显。
- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 P17 研究读板子契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_boundary_uncertain_repair_context_review`，只读拆分 `boundary_uncertain` 子桶。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补 repair/non-repair 样本、验证读法和禁止接线断言。
- Docker 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write --write-low-vol-shadow-research"`。
  - `review_version=low_volatility_boundary_uncertain_repair_context_review_v1`。
  - `status=repair_context_separation_observed_readonly`。
  - 总体 repair_context：`sample_count=156`，20 日收益均值约 `-0.77%`，20 日最大回撤均值约 `-4.06%`。
  - 总体 non_repair_boundary：`sample_count=50`，20 日收益均值约 `-2.19%`，20 日最大回撤均值约 `-4.85%`。
  - 总体 delta：收益约 `+1.42%`，回撤约 `+0.79%`；说明修复上下文子桶总体优于非修复边界。
- 分年读数：
  - `2023`：repair 93 条，收益均值约 `-1.40%`；non-repair 21 条，收益均值约 `-2.08%`；repair 小幅占优。
  - `2024`：repair 16 条，收益均值约 `+4.50%`；non-repair 16 条，收益均值约 `-3.31%`；repair 明显解释了 2024 反弹样本。
  - `2025`：repair 32 条，收益均值约 `-0.21%`；non-repair 9 条，收益均值约 `-1.06%`；repair 小幅占优且回撤明显更浅。
  - `2026`：repair 14 条，收益均值约 `-4.17%`；non-repair 4 条，收益均值约 `-0.88%`；repair 明显失效。
- AI 判断：
  - P17 证明 `boundary_uncertain` 里确实存在“修复上下文”子桶，能解释 2024 的反弹样本。
  - 但 `repair_context` 不是稳定赚钱信号，2026 表现很差；它只能作为后续只读候选，不可正式接线。
  - 更科学的读法是：`boundary_uncertain` 至少要拆成 repair_context 与 non_repair_boundary，不能再作为单一风险或单一机会标签。
- 对交易赚钱的直接意义：
  - 正收益：未来可能避免错杀修复行情前的低波边界样本。
  - 风险控制：2026 失效提醒我们不能把 repair_context 直接当买点，否则会在某些年份亏得更快。
- 验收标准：
  - Docker 内 `py_compile + ruff + pytest` 通过。
  - 研究读板能输出 repair/non-repair 总体和分年度读数。
  - `validation_read.ready_for_formal_promotion=false`，且 `must_not_read_as` 禁止训练、RL、交易、Team Gate。
- 下一步建议：
  - 推荐方案：推进 P18，专门审计 `repair_context` 的 2026 失效根因，拆指数、趋势方向、低置信、medium 波动和代表日期。
  - 备选方案：阶段性总结 P10-P17；不推荐，因为 P17 已发现清晰但不稳定的候选子桶，先解释 2026 失效更有价值。

## 主线回收评审：MarketEnv / SectorEnv 五轴准确率框架（北京时间 2026-05-05）

- 结论小结：
  - 本轮不进入 P18；先把 P1-P17 的成果回收到“趋势轴 / 波动轴 / 位置轴 / 转折轴 / 置信与稳定轴”。
  - 当前 MarketEnv 已有五轴只读事实字段，但准确率、转折捕获和低置信仍不足，不能作为强 RL 输入、仓位、订单或 Team Gate 裁决。
  - 当前 SectorEnv 只能做 facts-only / research-only 旁证；历史成员快照缺少有效入退日期，不能伪造成旧历史真实板块环境。
  - 对炒股赚钱的直接意义：先判断环境标签有没有把市场阶段说准，能减少 RL 在错误行情里学错动作，也能减少交易计划把噪音当趋势。

- 流程复杂度自检：
  - 当前流程：P1-P17 已走过数据修复、多指数验证、标签质量候选、置信度审计、低波影子候选和研究读板，共多轮只读扩展；最慢处是继续围绕单个 `low_volatility` 子桶拆更多规则。
  - 新流程增加内容：只在现有 `fix-menv-1.md` 追加主线回收评审，不新增代码、不新增字段、不新增产物路径、不新增调度、不新增门禁。
  - 防止的真实风险：避免把 2024 极端反弹样本过拟合成低波规则，导致 RL 或仓位模块学到错误环境信号。
  - 不新增的后果：如果不做主线回收，后续容易继续深挖 `repair_context`，但无法回答 MarketEnv / SectorEnv 整体环境判断是否真的更准。
  - 替代方案：可直接推进 P18，但该方案更复杂且更偏单桶根因；当前不推荐。
  - 删除/降级条件：如果后续五轴读板已稳定进入 README / PROJECT_CONTRACTS 或正式验证报告，本章节只作为阶段归档，不再继续扩写。

- 反脑裂检索：
  - 检索关键词：`market_state_axis_review`、`multi_index_axis_consensus_review`、`transition_axis_weak_label_review`、`confidence_system_review`、`market_sector_state_framework_review`、`sector_env_validation`、`resonance_shadow_summary`、`low_volatility_shadow_candidate`、`PROJECT_CONTRACTS`、`fix-menv-1`。
  - 关键命中摘要：
    - `validation_report_service.py` 已生产 `market_state_axis_review`，包含趋势、波动、位置、转折、置信等分轴事实。
    - `validation_report_service.py` 已生产 `multi_index_axis_consensus_review`，用于跨指数汇总主因和语义错配共识。
    - `validation_report_service.py` 已生产 `transition_axis_weak_label_review`，用于转折轴弱标签与误报漏报只读审计。
    - `validation_report_service.py` 已生产 `confidence_system_review`，用于置信度分布、校准误差和低置信画像审计。
    - `validation_report_service.py` 已生产 `market_sector_state_framework_review`，用于把市场状态与板块方向做只读框架对齐。
    - `sector_validation_service.py` 已生产 `sector_env_validation` 与 `resonance_shadow_summary`，但明确受成员历史快照边界限制。
    - `PROJECT_CONTRACTS.md` 已固定 MarketEnv / SectorEnv 验证闭环为 facts-only，禁止直接改训练、计划或自动回滚行为。
    - `PROJECT_CONTRACTS.md` 已固定 P14-P17 研究读板是 `runtime_data/tmp` research-only，不得接训练、RL、交易、仓位或 Team Gate。
  - 本次处理方式：复用现有验证报告与文档归档；不替换主链，不扩展代码，不新增正式产物。

- 架构设计师结论：
  - 当前结构：MarketEnv 五轴能力分散在 `market_state_axis_review / multi_index_axis_consensus_review / transition_axis_weak_label_review / confidence_system_review / low_volatility_*`；SectorEnv 分散在 `sector_env_validation / resonance_shadow_summary / member_history_audit`。
  - 目标结构：先形成一张五轴能力映射表，明确每个轴“已有字段、是否有 K 线验证、是否能读准确率/稳定性/误报漏报、能否作为 RL 候选输入”。
  - 迁移动线：P1-P17 成果回收成五轴读法 -> 找缺口最大的轴 -> 只读补最小证据 -> 证据稳定后才讨论候选输入或正式契约升级。
  - 本轮不做结构迁移，不新增模块，不动 `AGENTS.md / DESIGN.md`。

- 技术军师结论：
  - 支持主线回收，因为当前核心问题已不是“低波子桶还能不能拆”，而是“环境判断整体是否准确、稳定、可被 RL 信任”。
  - 反对直接推进 P18，因为 `repair_context` 已证明 2026 失效，继续围绕它调规则容易过拟合局部年份。
  - 短期风险：如果五轴没有统一读法，后续可能把低波研究证据误读成正式赚钱规则。
  - 长期风险：如果 SectorEnv 忽略 governed-safe 成员边界，会把当前成分股倒灌到旧历史，得到虚假的板块环境准确率。
  - 推荐方案（最省心）：先保持 research-only，补一版人工可读的五轴差距清单；下一轮只选择缺口最大的轴做最小只读验证。
  - 备选方案（更强但更复杂）：开发统一五轴诊断汇总字段；代价是需要同步 PROJECT_CONTRACTS、代码、测试和 Docker 验证，当前还不是必要步骤。

- 代码执行者结论：
  - 本轮只追加文档，不改生产代码、不新增测试、不刷新正式 latest/history。
  - 如果后续需要代码，优先在 `zservices/market_env/validation_report_service.py` 或现有 diagnostics 内扩展只读汇总；不得新建第二套 MarketEnv / SectorEnv 主链。
  - 本轮不触碰 `zservices/trading/team_gate_long_window_compare_service.py`，该文件属于其他任务差异。

- MarketEnv 五轴映射：
  - 趋势轴：已有 `market_state_axis_review.state_axes.trend_axis`、`market_env_primary_judgment_metrics.semantic_agreement_rate`、语义代理错配画像支持；有历史 K 线语义代理验证。当前 4 指数语义一致率均值约 `24.47%`，只能作为弱候选诊断，不能作为强 RL 输入。
  - 波动轴：已有 `low_volatility_mapping_review`、`low_volatility_bucket_taxonomy_review`、`low_volatility_shadow_candidate_*` 支持；有未来收益、回撤、波动分层辅助验证。当前 `low_volatility` 吸收错配均值约 `82.22%`，说明波动轴表达过宽，只能 research-only。
  - 位置轴：已有 60 日高位回撤、60 日低位反弹、RSI 变化和高位 medium neutral 子画像支持；但它更多用于解释错配，还没有独立准确率读板。当前只能作为环境解释因子，不宜直接进 RL。
  - 转折轴：已有 `transition_axis_weak_label_review`、转折捕获率、误报率、漏报样本和 no-lookahead 候选对照支持；有历史真实 K 线转折验证。当前转折捕获率均值约 `6.84%`，漏报风险仍高，不宜正式放权。
  - 置信与稳定轴：已有 `confidence_system_review`、`historical_window_stability`、flip rate、短状态段比例支持；有多窗口稳定性验证。当前低置信率均值约 `85.83%`，短状态段比例约 `55.26%`，说明系统更诚实地暴露不确定，但还不能作为高可信环境开关。

- SectorEnv 五轴映射：
  - 趋势轴：`resonance_shadow_summary.latest.sector_heat_trend_phase_code` 和 resonance level 可做只读趋势/热度旁证，但不是 governed-safe 全历史真值。
  - 波动轴：当前 SectorEnv 更偏板块热度、集中度、持续性，不具备与 MarketEnv 完全同构的低/中/高波验证。
  - 位置轴：当前没有稳定的“板块高位/低位/回撤/反弹位置”历史验证入口；若要补，必须先解决成员历史边界或限定在 governed-safe 起点之后。
  - 转折轴：`resonance_shadow_summary.switch_counts` 可观察切换次数，最新 no-write 读数为旧热度切换 `160`、5 日 persistence 切换 `37`、resonance level 切换 `20`，说明 resonance 更稳；但它仍是只读稳定性观察。
  - 置信与稳定轴：`member_history_audit` 明确 `pre_snapshot_history_governed_safe=false`，最新 no-write 为 `claim_boundary=research_only_member_snapshot_proxy`，所以 SectorEnv 当前只能作为 research-only 旁证。

- 最新 Docker 只读复核：
  - MarketEnv 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write"`。
  - MarketEnv 结果：`index_count_ready=4`，`as_of_date_max=2026-04-30`，`semantic_agreement_rate_mean=0.2447`，`turn_capture_rate_mean=0.0684`，`low_confidence_rate_mean=0.8583`，`label_quality_low_volatility_absorption_mismatch_rate_mean=0.8222`，`label_quality_short_run_le_2d_rate_mean=0.5526`，`multi_index_divergence_rate_mean=0.2401`。
  - SectorEnv 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_sector_env_validation.py --window-days 365 --no-write"`。
  - SectorEnv 结果：`status=research_only`，`ready_for_governed_reference=false`，`claim_boundary=research_only_member_snapshot_proxy`，`member_snapshot_effective_date=20260503`，`historical_member_backfill_feasible=false`，`pre_snapshot_history_governed_safe=false`。

- 影响面：
  - 数据源：只读消费 `runtime_data/market_env_daily_facts_last.json`、MarketEnv daily facts CSV、本地指数日线、`runtime_data/sector_env_model_last.json`、SectorFeatureProvider、本地板块 raw、成员快照审计。
  - 消费者：本轮只影响 `fix-menv-1.md` 人工/AI 读法；不影响正式训练、RL、交易计划、订单、仓位、Team Gate、weekly governance latest 或 validation latest。
  - 直接影响模块：无代码影响；只追加阶段评审文档。
  - 间接影响模块：后续任务优先级从 P18 单桶根因转为五轴准确率缺口评估。
  - 同步修订内容：本轮无需改代码/测试/契约，因为没有新增字段、产物、消费者或行为。
  - 确认不受影响模块：正式 MarketEnv 标签、RL observation/reward/action/label、SectorEnv 模型、Team Gate、仓位和订单均不受影响，原因是本轮只读验证和文档追加。

- 停止条件：
  - 如果下一轮仍只能继续给 `low_volatility` 或 `repair_context` 起更多子桶名，而不能提升五轴准确率读法，停止继续扩写。
  - 如果要把任一轴接入 RL/交易，必须先补 PROJECT_CONTRACTS、版本/manifest/latest/history、失败回退、消费者边界和 Docker 最小验证。
  - 如果 SectorEnv 仍无法证明历史成员 governed-safe，禁止宣称旧历史板块环境准确率。

- 下一步建议：
  - 推荐方案（最省心）：下一轮先做“MarketEnv 五轴缺口优先级读板”，只读输出每个轴的当前指标、最大 blocker、是否有真实 K 线验证、是否可作为 RL 候选输入；优先补位置轴独立读板或转折轴漏报读板二选一。
  - 备选方案（更强但更复杂）：开发统一 `market_env_axis_accuracy_summary` 只读字段，并同步 `PROJECT_CONTRACTS.md`、单测和 diagnostics；代价是会进入代码改动和契约更新，本轮不建议。

## MarketEnv 五轴缺口优先级读板（北京时间 2026-05-05）

- 结论小结：
  - 已按主线回收评审的推荐方案新增 `market_env_axis_accuracy_priority_review`。
  - 该字段只读、facts-only，只回答“五轴哪个最该先修、哪些轴只能 research-only、哪些轴可进入候选观察”。
  - 不新增正式 latest/history/manifest，不接 RL observation、reward、action、label，不影响订单、仓位或 Team Gate。

- 流程复杂度自检：
  - 当前流程：已有 `market_state_axis_review / multi_index_axis_consensus_review / transition_axis_weak_label_review / confidence_system_review / low_volatility_*`，但人需要手工跨字段判断优先级。
  - 新增内容：只在同一次 MarketEnv validation payload 顶层增加一个聚合读板，并在 diagnostics short payload 暴露；不新增数据源、不新增调度、不新增正式消费者。
  - 防止的真实风险：继续围绕 `low_volatility` 或 `repair_context` 过拟合局部年份，而忽略转折、置信和位置轴的整体缺口。
  - 不新增的后果：下一轮仍难以回答“先修哪个轴最能减少 RL 学错市场状态”。
  - 更小替代：只写文档清单；不选，因为代码读板能随 no-write 验证自动更新，不需要每次人工重算。
  - 删除/降级条件：如果后续五轴优先级进入更稳定的治理读板或正式契约摘要，本字段可降级为诊断辅助。

- 架构结论：
  - 当前结构：复用 `zservices/market_env/validation_report_service.py` 的现有顶层报告生成流程。
  - 目标结构：新增顶层 `market_env_axis_accuracy_priority_review`，读取同次 `summary / transition_axis_weak_label_review / confidence_system_review / multi_index_axis_consensus_review / low_volatility_*`。
  - 迁移动线：已有轴事实 -> 五轴缺口读板 -> 下一轮只选最高缺口轴做最小只读验证。
  - 本轮没有新建模块，没有第二套 MarketEnv 主链。

- 技术军师结论：
  - 支持新增该读板，因为它把“继续做什么”从经验判断变成报告字段。
  - 反对把 `recommended_next_axis` 当作硬门禁；它只是 research-only 优先级，不代表正式接线顺序。
  - 短期风险：gap_score 是诊断排序，不是赚钱分数；不能把分数高低直接解释成交易收益。
  - 长期风险：如果不补位置轴独立验证，位置相关事实会一直停留在错配解释层，难以成为 RL 候选输入。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.market_env_axis_accuracy_priority_review` 契约，固定来源、字段和禁止接线边界。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_market_env_axis_accuracy_priority_review`，输出五轴 `axis_rows / priority_order / recommended_next_axis`。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要新增 `market_env_axis_accuracy_priority_review`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补五轴数量、位置轴 research-only、formal_consumers 为空和禁止接线断言。

- 验收方式：
  - Docker 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - no-write 验证：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write"`。
  - 通过标准：字段存在，五轴齐全，`formal_consumers=[]`，`ready_for_formal_promotion=false`，`must_not_read_as` 禁止 RL、交易、仓位和 Team Gate。

- 下一步建议：
  - 推荐方案（最省心）：根据 no-write 的 `recommended_next_axis`，只做最高缺口轴的只读漏斗；若最高缺口仍是转折轴，就先补转折漏报/误报读板。
  - 备选方案（更强但更复杂）：补位置轴独立历史验证；代价是需要定义高位/低位/回撤/反弹真值代理，容易进入新标签设计，必须继续只读。

## confidence_stability_axis 低置信与短状态段只读漏斗（北京时间 2026-05-05）

- 结论小结：
  - 已新增 `confidence_stability_axis_funnel_review`，专门拆 `confidence_stability_axis` 的低置信和短状态段来源。
  - 该字段只读、facts-only，只回答“先查 trace 缺口、概率压缩、语义错配、medium 波动、转折上下文还是短状态段”。
  - 不新增正式 latest/history/manifest，不接 RL observation、reward、action、label，不影响订单、仓位或 Team Gate。

- 流程复杂度自检：
  - 当前流程：`market_env_axis_accuracy_priority_review` 已把 `confidence_stability_axis` 排为优先轴，但还不能说明低置信主因。
  - 新增内容：只在同一次 MarketEnv validation 顶层增加 `confidence_stability_axis_funnel_review`，并在 diagnostics short payload 暴露；不新增数据源、不新增调度、不新增正式消费者。
  - 防止的真实风险：把低置信直接当“模型差”或把短状态段直接用平滑掩盖，导致 RL 学到错误稳定状态。
  - 不新增的后果：下一轮不知道应先补 facts trace、查概率过平、查语义错配，还是查状态频繁跳变。
  - 更小替代：人工读 `confidence_system_review`；不选，因为多指数主因排序会随 no-write 数据变化，自动读板更稳。
  - 删除/降级条件：如果后续 trace 字段完整且低置信主因稳定落到某一轴，本漏斗可降级为诊断辅助。

- 架构结论：
  - 当前结构：复用 `confidence_system_review`、`summary` 和 `market_env_axis_accuracy_priority_review`。
  - 目标结构：新增顶层 `confidence_stability_axis_funnel_review`，输出 `driver_rows / priority_order / recommended_next_probe / by_index`。
  - 迁移动线：五轴优先级读板 -> 置信稳定轴漏斗 -> 只选最高 driver 做下一轮最小只读验证。
  - 本轮没有新建模块，没有第二套 MarketEnv 主链。

- 技术军师结论：
  - 支持新增漏斗，因为它把低置信问题拆成可验证原因，而不是继续笼统说“置信度低”。
  - 反对把 `recommended_next_probe` 当硬门禁或交易信号；它只是研究排队顺序。
  - 短期风险：如果 trace 缺口仍最高，下一轮应优先补证据或等待 refreshed facts，不能直接调模型参数。
  - 长期风险：如果短状态段继续偏高但只靠平滑解决，可能会抹掉真实转折。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.confidence_stability_axis_funnel_review` 契约，固定来源、字段和禁止接线边界。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_confidence_stability_axis_funnel_review`，输出低置信/短状态段 driver 排序。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要新增 `confidence_stability_axis_funnel_review`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补 driver 集合、`formal_consumers=[]`、`ready_for_formal_promotion=false` 和禁止接线断言。

- 验收方式：
  - Docker 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - no-write 验证：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write"`。
  - 通过标准：字段存在，driver 齐全，`formal_consumers=[]`，`ready_for_formal_promotion=false`，`must_not_read_as` 禁止 RL、交易、仓位和 Team Gate。

- 下一步建议：
  - 推荐方案（最省心）：按 no-write 的 `recommended_next_probe` 做下一轮只读验证；若是 `source_traceability_gap`，先复核 daily facts trace 是否已刷新，不直接调模型或标签。
  - 备选方案（更强但更复杂）：直接做短状态段平滑候选复核；代价是可能掩盖真实转折，必须同步看漏拐点。

## source_traceability_gap 正式 facts 只读复核（北京时间 2026-05-05）

- 结论小结：
  - 已新增 `source_traceability_gap_review`，专门复核当前 MarketEnv daily facts 是否已经逐行带 `prediction_source` 和 `probability_distribution`。
  - 该字段只读、facts-only，只回答“能不能继续查概率过平”；不刷新、不覆盖正式 latest/history，不改变模型、标签、训练、RL、订单、仓位或 Team Gate。

- 目标：
  - 把 `confidence_stability_axis_funnel_review` 里最高优先级的 `source_traceability_gap` 落成可验收读板。
  - 人话：先确认每一天的置信度来自模型概率还是 fallback，避免凭空判断模型“概率太平”。

- 为什么对炒股赚钱有用：
  - RL 或交易计划如果把低置信误读成“市场一定危险”，可能错过反弹或在震荡中乱减仓。
  - 有 trace 证据后，才能区分是模型真的犹豫、fallback 补值、还是历史 facts 没刷新；这样后续修置信度才不容易修错方向。

- 流程复杂度自检：
  - 当前流程：单指数 `confidence_traceability_review` 已能检查 trace 字段，但多指数层还没有统一完整率。
  - 新增内容：只在同一次 MarketEnv validation 顶层增加一个汇总读板，并在 diagnostics short payload 暴露；不新增数据源、调度、latest、history、manifest 或正式消费者。
  - 防止的真实风险：trace 不完整时直接调模型、标签、RL 输入或交易规则，会把“证据缺口”误当成“模型结论”。
  - 不新增的后果：下一步可能越过 facts 刷新问题，直接进入概率形态分析，结论不可复现。
  - 更小替代：人工逐个读 `by_index_symbol.*.confidence_traceability_review`；不选，因为多指数完整率需要随 no-write 自动更新。
  - 删除/降级条件：当正式 facts 长期 trace 完整且概率形态读板稳定后，本字段可降级为诊断辅助。

- 架构结论：
  - 当前结构：单指数报告已有 `confidence_system_review.confidence_traceability_review` 和 `files.facts_csv`。
  - 目标结构：新增顶层 `source_traceability_gap_review`，聚合 `index_count / complete_index_count / missing_trace_index_count / probability_distribution_available_rate_mean / by_index`。
  - 迁移动线：置信稳定轴漏斗 -> trace 完整率复核 -> 若完整，再做概率分布压缩复核。
  - 本轮没有新建模块，没有第二套 MarketEnv 主链。

- 技术军师结论：
  - 支持新增该读板，因为它把“先补证据还是先调模型”变成可执行判断。
  - 反对把 `status=complete` 读成可接 RL 或交易；它只代表 trace 证据足够继续研究。
  - 短期风险：如果正式 facts 尚未刷新，报告会继续显示缺口，下一步应确认刷新链路，不应继续调规则。
  - 长期风险：如果跳过 trace 证据，后续所有低置信治理都可能混入 fallback 噪音。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.source_traceability_gap_review` 契约，固定来源、字段和禁止接线边界。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_source_traceability_gap_review`，输出多指数 trace 完整率。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要新增 `source_traceability_gap_review`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补版本、facts-only、消费者为空、ready=false、by_index 和禁止接线断言。

- 验收方式：
  - Docker 静态和单测：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - no-write 抽样：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write"`。
  - 通过标准：字段存在，`formal_consumers=[]`，`ready_for_formal_promotion=false`，`must_not_read_as` 禁止训练、RL、交易、仓位和 Team Gate。

- 下一步建议：
  - 推荐方案（最省心）：若 no-write 显示 `missing_trace_index_count > 0`，先确认正式 daily facts 是否在 trace 字段上线后刷新；不调模型、不调标签、不接 RL。
  - 备选方案（更强但更复杂）：若 trace 已完整，再做 `compressed_confidence_distribution` 概率形态只读复核；代价是需要解读概率向量熵、top2 margin 和标签边界组合，仍只能 research-only。

## source_traceability_gap 正式产物与隔离回放对照（北京时间 2026-05-05）

- 结论小结：
  - 正式 `runtime_data/market_env_daily_facts_last.json` 指向的 4 个指数 facts CSV 仍缺少 `market_env_prediction_source` 与 `market_env_probability_distribution_json`。
  - 隔离回放 `runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json` trace 完整，说明生成逻辑可产出 trace 字段，正式缺口来自正式 facts 尚未刷新。
  - 本轮只读检查和 no-write 验证未覆盖正式 latest/history，未接训练、RL、交易、仓位或 Team Gate。

- 正式 facts 只读检查：
  - pointer：`runtime_data/market_env_daily_facts_last.json`。
  - model：`kmeans_transformer_20260503_034012_e8fac2d9_b6515ce7`，`model_feature_profile=index_core_v5`，`model_feature_count=16`。
  - 覆盖：`000001.SH / 000300.SH / 000905.SH / 000852.SH` 均 `coverage_ready=true`，最新日期均到 `2026-04-30`。
  - 表头结果：4 个 CSV 均 `has_market_env_prediction_source=false`，`has_market_env_probability_distribution_json=false`。
  - 人话：正式 facts 是可用的旧字段版本，但还不是 trace 完整版本。

- 隔离回放 no-write 对照：
  - 命令口径：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - `source_traceability_gap_review.status=complete`。
  - `index_count=4`，`complete_index_count=4`，`missing_trace_index_count=0`。
  - `probability_distribution_available_rate_mean=1.0`。
  - `probability_compression_driver_counts={"model_probability_flat_or_ambiguous": 4}`。
  - `probability_top2_margin_mean=0.06781830194262767`，`probability_flat_distribution_rate_mean=0.7534921579443641`。
  - 人话：一旦 facts trace 完整，下一步确实可以做概率过平分析；但正式主链当前还不能直接用这个结论。

- 技术军师结论：
  - 支持停止调 low_volatility 子桶和 RL 输入；当前最小阻塞是正式 facts trace 未刷新。
  - 反对直接把隔离回放的概率过平结论接入正式训练或交易，因为隔离回放不是正式 latest。
  - 推荐下一步：做一个最小“正式刷新方案评审”，确认是否允许刷新正式 MarketEnv daily facts；刷新前必须说明会写哪些 CSV/pointer、是否备份、如何验证、如何回退。

- 下一步建议：
  - 推荐方案（最省心）：先不刷新正式产物，只把 `compressed_confidence_distribution` 放在隔离回放 pointer 上继续 research-only 验证，避免打扰正式主链。
  - 备选方案（更强但更复杂）：用户明确授权后，刷新正式 MarketEnv daily facts，使 formal pointer trace 完整；代价是会改写正式 facts CSV 和 pointer，必须先做备份、验收和回退说明。

## compressed_confidence_distribution 隔离回放概率形态验证（北京时间 2026-05-05）

- 结论小结：
  - 已用隔离回放 pointer 完成 `compressed_confidence_distribution` 概率形态只读验证。
  - 4 个指数均判定为 `model_probability_flat_or_ambiguous`，说明低置信主因不是 fallback，而是模型概率在多个环境标签之间拉不开。
  - 本轮仍是 research-only；没有覆盖正式 latest/history，没有接训练、RL、交易、仓位或 Team Gate。

- 目标：
  - 在 trace 完整的隔离回放 facts 上，验证低置信是否来自模型概率压缩。
  - 人话：看模型是不是经常觉得“低波、下跌、震荡都差不多”，导致置信度长期上不去。

- 为什么对炒股赚钱有用：
  - 如果模型分不清低波、震荡和下跌，RL 可能把“防守”“观望”“趋势下行”学混，导致该控仓时没控、该参与时过度保守。
  - 这一步能把后续修复方向从“盲目调阈值”收敛到“标签边界/特征表达是否让模型难以区分”。

- 流程复杂度自检：
  - 当前流程：已有 `source_traceability_gap_review` 证明隔离回放 trace 完整。
  - 新增内容：只复用 `probability_distribution_shape_review / flat_probability_label_boundary_review` 读板并记录结果；不新增字段、不新增代码、不新增调度、不新增消费者。
  - 防止的真实风险：把低置信误判成 fallback 或旧 facts 缺字段，进而错误调整交易阈值。
  - 不新增的后果：只知道 trace 完整，但不知道模型概率具体在哪里压平。
  - 更小替代：只看 `low_confidence_rate`；不选，因为无法解释低置信来自哪几个标签边界。
  - 删除/降级条件：正式 facts trace 刷新并完成正式 no-write 复核后，本隔离回放结论必须降级为参考，不可冒充 formal latest 结论。

- 架构结论：
  - 当前结构：复用 `confidence_system_review.probability_distribution_shape_review` 和顶层 `confidence_system_review.by_index`。
  - 目标结构：不新增结构，只把隔离回放的概率形态读数写入专项记录。
  - 迁移动线：trace 完整 -> 概率压缩确认 -> 下一轮查标签边界/特征表达，而不是直接改 RL 或交易规则。

- 技术军师结论：
  - 支持继续查概率压缩，因为 4 个指数一致指向 `model_probability_flat_or_ambiguous`。
  - 反对直接调 `low_confidence_threshold`；当前证据显示 top2 margin 过小，调阈值只是遮盖模型区分力问题。
  - 短期风险：隔离回放不是正式 latest，不能直接作为正式训练或交易依据。
  - 长期风险：如果不拆 `low_volatility -> trend_down/neutral` 边界，模型会持续把低波、震荡、下跌混在一起。

- 关键读数：
  - `source_traceability_gap_review.status=complete`，`complete_index_count=4`。
  - `probability_compression_driver_counts={"model_probability_flat_or_ambiguous": 4}`。
  - `probability_top2_margin_mean=0.06781830194262767`。
  - `probability_normalized_entropy_mean=0.6251696621228211`。
  - `probability_flat_distribution_rate_mean=0.7534921579443641`。
  - `confidence_stability_axis_funnel_review.recommended_next_probe=compressed_confidence_distribution`。

- 跨指数最集中的 flat 标签边界：
  - `low_volatility -> trend_down`：`sample_count=613`。
  - `low_volatility -> neutral`：`sample_count=496`。
  - `trend_down -> low_volatility`：`sample_count=347`。
  - `neutral -> low_volatility`：`sample_count=277`。
  - 人话：模型最常在“低波 vs 下跌/震荡”之间犹豫。

- 跨指数最集中的正式标签与 K 线语义代理错配：
  - `low_volatility -> neutral`：`sample_count=588`。
  - `trend_down -> high_volatility`：`sample_count=230`。
  - `low_volatility -> trend_down`：`sample_count=177`。
  - 人话：当前 `low_volatility` 桶里混入不少震荡/下跌语义，`trend_down` 里也有高波动语义，模型概率被这些边界压平。

- 验收方式：
  - Docker 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - 通过标准：trace 完整、4 指数都有 probability shape、driver 一致、`must_not_read_as` 禁止 RL/交易/仓位/Team Gate。

- 下一步建议：
  - 推荐方案（最省心）：做 `low_volatility_trend_down_neutral_boundary_review` 只读边界复核，专门拆 `low_volatility` 与 `trend_down/neutral` 的 K 线、位置、波动差异；不改正式标签。
  - 备选方案（更强但更复杂）：做特征表达缺口复核，比较当前 `index_core_v5` 特征是否足以区分低波震荡、低波下跌、高波下跌；代价是需要更细的特征分组和历史窗口验证。

## low_volatility_trend_down_neutral 边界只读复核与 fallback 治理判断（北京时间 2026-05-05）

- 结论小结：
  - 新增 `low_volatility_trend_down_neutral_boundary_review`，专门复核低波、下跌、震荡之间概率压平的事实画像。
  - fallback 的业务结论：不应被当成可靠 MarketEnv 判断；短期应作为显式降级证据，长期应改成模型不可用/不可交易或低可信状态，而不是静默给正常环境。
  - 本轮不删除 fallback、不改正式运行时、不接训练、RL、交易、仓位或 Team Gate。

- 目标：
  - 看 `low_volatility` 与 `trend_down/neutral` 的 flat 概率样本，在 K 线趋势、波动、位置上到底长什么样。
  - 人话：找出模型为什么把“低波、下跌、震荡”看得差不多。

- 为什么对炒股赚钱有用：
  - 如果低波里混入阴跌或震荡，交易系统会把“风险下降”误读成“安全”，容易在该防守时继续暴露仓位。
  - 如果 fallback 被当成正常预测，RL 会学到不可靠状态，实盘会把系统能力缺口误读成确定判断。

- 流程复杂度自检：
  - 当前流程：已有 trace 完整性、概率压缩和 flat 标签边界结果。
  - 新增内容：只在 MarketEnv validation 顶层增加一个只读边界画像，并在 diagnostics short payload 暴露；不新增数据源、调度、latest/history/manifest 或正式消费者。
  - 防止的真实风险：继续调阈值或交易规则，却没有解释低波/下跌/震荡边界为什么混。
  - 不新增的后果：只能看到概率压平，不能看到这些样本对应的 K 线、位置、波动事实。
  - 更小替代：人工看 flat_probability_label_boundary；不选，因为它没有系统聚合位置/波动/K 线画像。
  - 删除/降级条件：如果后续正式 facts trace 刷新并完成更完整的标签/特征表达验证，本字段可降级为诊断辅助。

- 架构结论：
  - 当前结构：复用同一次 validation 已合并的 `frames_by_symbol`、`probability_distribution_shape_review` 和 `source_traceability_gap_review`。
  - 目标结构：新增顶层 `low_volatility_trend_down_neutral_boundary_review`，输出 `boundary_rows / overall_profile / by_index / fallback_policy_read`。
  - 迁移动线：概率压缩确认 -> 低波/下跌/震荡边界画像 -> 下一轮决定查标签边界还是特征表达。

- 技术军师结论：
  - 支持做边界复核，因为当前证据已经集中在 `low_volatility -> trend_down/neutral`。
  - 反对直接取消 fallback 后让系统异常崩溃；更稳的做法是把 fallback 改成显式 `model_unavailable_or_low_reliability`，下游按不可交易或低可信处理。
  - 短期风险：只读画像不是正式标签，不能直接拿来调仓。
  - 长期风险：如果 fallback 继续被静默当正常预测，训练和实盘都会污染。

- fallback 是否可以取消：
  - 业务判断：可以取消“fallback 作为正常环境判断”的地位。
  - 不建议的做法：直接删掉 fallback，让调用失败变成隐性异常或空值扩散。
  - 推荐做法：保留可观测失败状态，把 `prediction_source=fallback_*` 视为 `model_unavailable_or_low_reliability`；正式消费者看到该状态时只能降级、阻断或要求人工复核，不能当正常 MarketEnv 信号。
  - 后续若要正式改：必须先补契约、失败回退、训练/RL/Team Gate 消费者边界和 Docker 验证，避免把“取消 fallback”变成实盘不可控故障。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.low_volatility_trend_down_neutral_boundary_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增低波/下跌/震荡概率边界画像函数和顶层字段。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要新增该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补顶层字段和直接画像函数断言。

- 验收方式：
  - Docker 静态和单测：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 隔离回放 no-write：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - 通过标准：字段存在，`formal_consumers=[]`，`ready_for_formal_promotion=false`，`must_not_read_as` 禁止训练、RL、交易、仓位和 Team Gate。

- 下一步建议：
  - 推荐方案（最省心）：先跑隔离回放 no-write，确认 `overall_profile / boundary_rows / by_index` 是否显示低波下跌和低波震荡边界有稳定事实差异。
  - 备选方案（更强但更复杂）：另起 fallback 正式治理专项，把 fallback 从正常预测改成显式不可用状态；代价是会影响运行时、消费者、测试和契约，必须单独评审。

- 隔离回放验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - `review_version=low_volatility_trend_down_neutral_boundary_review_v1`。
  - `status=candidate_observing`，`source_traceability_status=complete`。
  - `overall_profile.sample_count=1733`，`low_confidence_rate=0.9803808424697057`，`semantic_mismatch_rate=0.7980380842469705`。
  - `prediction_source_distribution={"model_predict_proba": 1733}`，说明目标边界不是 fallback 造成。
  - `top2_margin_mean=0.047014461833498035`，`market_env_confidence_mean=0.30622878480230936`。
  - `market_volatility_state_distribution={"medium": 1408, "low": 325}`，说明大部分不是纯低波，而是 medium 波动边界。

- 两类边界画像：
  - `low_volatility_vs_trend_down`：`sample_count=960`，`low_confidence_rate=0.9833333333333333`，`semantic_mismatch_rate=0.7916666666666666`，`drawdown_from_60d_high_mean=-0.06789423472814038`，`rsi_5d_change_mean=-1.2290055273660991`，`market_trend_direction_distribution={"downward": 871, "sideways": 63, "upward": 26}`。
  - 人话：低波 vs 下跌边界更像“下跌趋势里的低波/中波”，不是干净安全低波。
  - `low_volatility_vs_neutral`：`sample_count=773`，`low_confidence_rate=0.9767141009055628`，`semantic_mismatch_rate=0.8059508408796895`，`drawdown_from_60d_high_mean=-0.016757893288542308`，`rally_from_60d_low_mean=0.11132034354932495`，`market_trend_direction_distribution={"upward": 719, "sideways": 36, "downward": 18}`。
  - 人话：低波 vs 震荡边界更像“反弹/上行里的低波或震荡”，与下跌边界不是同一类风险。

- 验收结论：
  - 当前 `low_volatility` 概率压平不是单一问题，至少应拆成“低波下跌边界”和“低波震荡/反弹边界”继续只读验证。
  - 不建议调 `low_confidence_threshold` 掩盖问题；也不建议把这两个边界直接变成买卖信号。
  - fallback 可以从“正常预测”语义中取消，但必须单独做正式治理：先显式化不可用状态，再让消费者按不可交易/低可信处理。

## low_volatility 边界特征表达只读复核（北京时间 2026-05-05）

- 结论小结：
  - 新增 `low_volatility_boundary_feature_expression_review`，复用上一轮低波/下跌/震荡边界画像，比较现有 `index_core_v5` 特征能否拆开两类边界。
  - 本轮仍只读、facts-only；不新增训练特征、不改正式标签、不接 RL、交易、仓位或 Team Gate。

- 目标：
  - 判断现有趋势、位置、波动特征对 `low_volatility_vs_trend_down` 和 `low_volatility_vs_neutral` 是否有区分度。
  - 人话：看系统手里已有的指标，能不能看出“阴跌低波”和“反弹震荡低波”不是一回事。

- 为什么对炒股赚钱有用：
  - 如果现有特征已经能区分两类边界，下一步应优先修标签表达；如果现有特征也区分不清，才需要进入特征表达专项。
  - 这样能避免直接把诊断结果接交易，减少把阴跌误当安全低波的风险。

- 流程复杂度自检：
  - 当前流程：已有 `low_volatility_trend_down_neutral_boundary_review` 的两个边界画像。
  - 新增内容：只新增一个聚合读板，比较 `drawdown_from_60d_high / rally_from_60d_low / rsi_5d_change / market_trend_strength / volatility_* / top2_margin` 的两类边界差异。
  - 防止的真实风险：把边界问题误判成“缺新特征”，或反过来在标签不清时盲目加特征。
  - 不新增的后果：下一步不知道该先修标签边界，还是先做特征工程。
  - 更小替代：人工看上一轮画像；不选，因为读板能随 no-write 自动输出排序和推荐 focus。
  - 删除/降级条件：如果后续有正式特征表达专项或标签重建专项，本字段可降级为诊断辅助。

- 架构结论：
  - 当前结构：复用同一次 validation 的 `low_volatility_trend_down_neutral_boundary_review`。
  - 目标结构：新增顶层 `low_volatility_boundary_feature_expression_review`，输出 `feature_separation_rows / axis_separation_scores / recommended_expression_focus`。
  - 迁移动线：边界画像 -> 特征表达区分度 -> 下一轮决定标签边界修复或特征表达专项。

- 技术军师结论：
  - 支持新增该读板，因为它能阻止“看到概率压平就立刻加特征/调阈值”的低效路径。
  - 反对把 `recommended_expression_focus` 当正式门禁；它只是 research-only 排查顺序。
  - 短期风险：分离度是描述性差异，不是收益承诺。
  - 长期风险：如果把特征表达读板接入 RL，会让诊断字段变成行为信号，必须禁止。

- fallback 处理边界：
  - 本轮不改 fallback 运行时。
  - 后续可以取消 fallback 的“正常预测”语义，但必须另起治理专项：输出显式失败状态、消费者处理规则、测试和回退策略。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.low_volatility_boundary_feature_expression_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_low_volatility_boundary_feature_expression_review` 并挂载顶层字段。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要新增该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补顶层字段和直接函数断言。

- 验收方式：
  - Docker 静态和单测：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 隔离回放 no-write：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - 通过标准：字段存在，`formal_consumers=[]`，`ready_for_formal_promotion=false`，`must_not_read_as` 包含 `new_training_feature_contract / rl_observation_change / team_gate_or_position_sizing_signal`。

- 下一步建议：
  - 推荐方案（最省心）：用隔离回放 no-write 读取 `recommended_expression_focus`；若重点落在位置/趋势轴，下一步做只读标签边界修复方案，不新增特征。
  - 备选方案（更强但更复杂）：若特征分离度整体偏弱，再开 `index_core_v5_feature_expression_gap` 专项；代价是需要更完整的特征契约、历史窗口和训练影响评审。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`14 passed`；仅有第三方 `requests` 依赖版本 warning，不影响本轮只读验证。
  - 隔离回放 no-write 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - `review_version=low_volatility_boundary_feature_expression_review_v1`。
  - `status=candidate_observing`，`source_status=candidate_observing`，`source_traceability_status=complete`。
  - `recommended_expression_focus=trend_axis`。
  - `axis_separation_scores={"trend_axis": 1.5298754212321146, "location_axis": 0.14322528473031665, "volatility_axis": 0.0967190950765639, "confidence_stability_axis": 0.006726930736652169}`。
  - `formal_consumers=[]`，`ready_for_formal_promotion=false`。

- 特征表达读法：
  - 区分度最高的是 `rsi_5d_change_mean`：低波 vs 下跌为 `-1.2290055273660991`，低波 vs 震荡为 `0.2739989466459151`，差值 `-1.5030044740120143`。
  - 位置轴也有辅助区分：`rally_from_60d_low_mean` 差值 `-0.0920889432907186`，`drawdown_from_60d_high_mean` 差值 `-0.05113634143959807`。
  - 波动轴区分较弱：`volatility_percentile_mean` 差值 `0.06753818090825986`，`volatility_ratio_mean` 差值 `-0.02918091416830404`。
  - 置信稳定轴几乎不能拆边界：`top2_margin_mean` 差值 `-0.006726930736652169`。
  - 人话：这批边界样本不是“fallback 不可靠”导致，也不是单纯波动率分不清；更像趋势表达把阴跌低波和反弹震荡低波混在一起。

- 验收结论：
  - 当前证据支持下一步优先做趋势/标签边界只读修复方案，而不是继续新增特征或调 fallback。
  - 本轮没有写正式 latest/history/manifest，没有接训练、RL、交易、仓位或 Team Gate。

## low_volatility 趋势/标签边界只读修复方案（北京时间 2026-05-05）

- 结论小结：
  - 新增 `low_volatility_trend_label_boundary_repair_plan_review`，把上一轮边界画像和特征表达结果翻译成下一步只读标签边界修复方案。
  - 当前推荐方向：优先验证 `downtrend_low_volatility_boundary_readonly`，同时保留 `rebound_or_calm_neutral_low_volatility_boundary_readonly` 作为第二候选。
  - 本轮仍不改正式标签、不新增训练 label、不接 RL、交易、仓位或 Team Gate。

- 目标：
  - 回答“低波和下跌/震荡打平时，下一步该优先修哪条标签边界”。
  - 人话：先把可能的标签拆法写成只读方案，避免直接动正式模型和交易系统。

- 为什么对炒股赚钱有用：
  - 如果把下跌里的低波当安全低波，系统容易在弱势阴跌里误加风险暴露。
  - 如果把反弹震荡里的低波和真实低风险低波混在一起，仓位系统会分不清“可防守观察”和“可进攻参与”。

- 流程复杂度自检：
  - 当前流程：已有 `low_volatility_trend_down_neutral_boundary_review` 和 `low_volatility_boundary_feature_expression_review`。
  - 新增内容：只新增一个方案读板，输出候选边界、证据、验收检查和 fallback 处理边界。
  - 防止的真实风险：下一步直接改标签或新增特征，却没有明确先修哪条边界。
  - 不新增的后果：证据停留在画像层，不能形成可回放的下一步候选。
  - 更小替代：人工读上一轮结果；不选，因为候选优先级需要随 no-write 样本自动更新。
  - 删除/降级条件：如果后续进入正式标签版本契约或影子回放，本字段降级为阶段性方案记录。

- 架构结论：
  - 当前结构：复用同一次 validation 的低波边界画像和特征表达读板。
  - 目标结构：新增顶层 `low_volatility_trend_label_boundary_repair_plan_review`，输出 `recommended_boundary_action / repair_candidate_rows / acceptance_checks / fallback_policy`。
  - 迁移动线：边界画像 -> 特征表达 -> 标签边界修复方案 -> 下一轮只读候选回放。

- 技术军师结论：
  - 支持新增该读板，因为它把“继续怎么验”变成可执行对象，而不是继续扩写解释。
  - 反对本轮直接改正式标签；当前还缺影子回放、版本契约、manifest/latest/history 和消费者边界。
  - fallback 结论保持不变：可以取消“正常判断”地位，但本轮不改运行时；后续应显式化为 `model_unavailable_or_low_reliability`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.low_volatility_trend_label_boundary_repair_plan_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_low_volatility_trend_label_boundary_repair_plan_review` 并挂载顶层字段。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要新增该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补顶层字段和直接函数断言。

- 验收方式：
  - Docker 静态和单测：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 隔离回放 no-write：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - 通过标准：字段存在，`formal_consumers=[]`，`ready_for_formal_promotion=false`，`fallback_policy.runtime_change_in_this_review=false`，`must_not_read_as` 包含 `new_training_label_contract / rl_observation_change / team_gate_or_position_sizing_signal`。

- 下一步建议：
  - 推荐方案（最省心）：跑隔离回放 no-write，读取 `recommended_boundary_action` 和 `repair_candidate_rows`，确认是否优先进入 `downtrend_low_volatility_boundary_readonly` 影子回放。
  - 备选方案（更强但更复杂）：如果修复方案无法稳定给出候选，回到 trace 与 probability distribution 数据源治理；代价是要处理正式 facts 刷新和来源字段完整性。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`15 passed`；仅有第三方 `requests` 依赖版本 warning，不影响本轮只读验证。
  - 隔离回放 no-write 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - `review_version=low_volatility_trend_label_boundary_repair_plan_review_v1`。
  - `status=candidate_plan_ready`。
  - `source_reviews.recommended_expression_focus=trend_axis`。
  - `recommended_boundary_action=prioritize_downtrend_low_volatility_boundary`。
  - `formal_consumers=[]`，`ready_for_formal_promotion=false`。
  - `fallback_policy.can_remove_as_normal_judgment=true`，`fallback_policy.runtime_change_in_this_review=false`。

- 候选修复读数：
  - `downtrend_low_volatility_boundary_readonly`：`sample_count=960`，趋势方向分布 `downward=871 / sideways=63 / upward=26`，`rsi_5d_change_mean=-1.2290055273660991`，`drawdown_from_60d_high_mean=-0.06789423472814038`，低置信率 `0.9833333333333333`。
  - 人话：低波和下跌打平时，大多数样本实际更像下跌趋势里的低波/中波，不能读成安全低波。
  - `rebound_or_calm_neutral_low_volatility_boundary_readonly`：`sample_count=773`，趋势方向分布 `upward=719 / sideways=36 / downward=18`，`rally_from_60d_low_mean=0.11132034354932495`，`drawdown_from_60d_high_mean=-0.016757893288542308`，低置信率 `0.9767141009055628`。
  - 人话：低波和震荡打平时，大多数样本更像反弹/震荡低波，也不能直接读成低风险环境。

- 验收结论：
  - 当前只读方案已经能给出下一步优先级：先做 `downtrend_low_volatility_boundary_readonly` 影子回放，再验证反弹/震荡低波候选。
  - 本轮没有写正式 latest/history/manifest，没有接训练、RL、交易、仓位或 Team Gate。

## downtrend_low_volatility_boundary 影子回放（北京时间 2026-05-05）

- 结论小结：
  - 新增 `low_volatility_downtrend_boundary_shadow_replay_review`，专门验证 `downtrend_low_volatility_boundary_readonly` 是否比反弹/震荡低波候选更能暴露未来收益和回撤风险。
  - 本轮只做 embedded validation 只读回放，不写正式 latest/history/manifest，不接训练、RL、交易、仓位或 Team Gate。

- 目标：
  - 用同一次 probability boundary rows，把 `low_volatility_vs_trend_down` 标成 `downtrend_low_volatility_boundary_readonly`，把 `low_volatility_vs_neutral` 标成 `rebound_or_calm_neutral_low_volatility_boundary_readonly`。
  - 人话：验证“阴跌低波”和“反弹/震荡低波”在历史未来表现上是不是真的不一样。

- 为什么对炒股赚钱有用：
  - 如果阴跌低波未来收益更差、回撤更深，就说明它不能当安全低波，后续仓位/RL 也不能把它学成低风险环境。
  - 如果分层不稳定，就应停止推进这个候选，避免把噪音标签接进交易。

- 流程复杂度自检：
  - 当前流程：已有修复方案 `low_volatility_trend_label_boundary_repair_plan_review`，但还没有回放表现。
  - 新增内容：只新增一个 shadow replay 读板，输出候选指标、年度窗口、近期窗口和 delta 摘要。
  - 防止的真实风险：仅凭 K 线画像就推进标签候选，没有证明它对未来收益/回撤有风险分层价值。
  - 不新增的后果：无法回答该候选对赚钱/避亏是否有实际帮助。
  - 更小替代：人工看上一轮 `future_20d` 均值；不选，因为需要自动按候选、年度和近期窗口复核。
  - 删除/降级条件：若后续进入正式影子候选 daily rows，本字段降级为阶段回放证据。

- 架构结论：
  - 当前结构：复用 `frames_by_symbol`、probability boundary rows 和修复方案读板。
  - 目标结构：新增顶层 `low_volatility_downtrend_boundary_shadow_replay_review`，输出 `candidate_metrics / calendar_year_rows / recent_window_rows / delta_summary`。
  - 迁移动线：修复方案 -> 影子回放 -> 若分层稳定，再进入逐日候选回放；若不稳定，停止推进该候选。

- 技术军师结论：
  - 支持本轮影子回放，因为它产生可验收状态变化，能证明候选是否有避亏价值。
  - 反对直接把候选接成正式标签；当前仍缺版本、manifest、正式消费者边界和回退策略。
  - 短期风险：future 字段只用于历史验证，不能反向定义当天标签。
  - 长期风险：如果候选年度不稳定却继续推进，会把特定年份行情噪音学进系统。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.low_volatility_downtrend_boundary_shadow_replay_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增影子回放函数并挂载顶层字段。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要新增该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补顶层字段和直接函数测试。

- 验收方式：
  - Docker 静态和单测：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 隔离回放 no-write：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - 通过标准：字段存在，`classification_uses_future_data=false`，`formal_consumers=[]`，`ready_for_formal_promotion=false`，`must_not_read_as` 包含 `new_training_label_contract / rl_observation_change / team_gate_or_position_sizing_signal`。

- 下一步建议：
  - 推荐方案（最省心）：先跑隔离 no-write 看 `delta_summary` 与年度窗口；若下跌低波稳定更差，再进入逐日候选回放。
  - 备选方案（更强但更复杂）：同时把反弹/震荡低波也做逐日候选；代价是候选数增加，年度稳定性解释更复杂。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`16 passed`；仅有第三方 `requests` 依赖版本 warning，不影响本轮只读验证。
  - 隔离回放 no-write 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - `review_version=low_volatility_downtrend_boundary_shadow_replay_review_v1`。
  - `status=shadow_replay_ready`，`row_count_total=1733`。
  - `formal_consumers=[]`，`ready_for_formal_promotion=false`，`classification_uses_future_data=false`。

- 全历史回放读数：
  - `downtrend_low_volatility_boundary_readonly`：`sample_count=960`，20 日收益均值 `0.008782727719620513`，中位数 `-0.008544847610864492`，负收益率 `0.5760416666666667`，20 日最大回撤均值 `-0.04897796678051259`，回撤差于 5% 比例 `0.35625`。
  - `rebound_or_calm_neutral_low_volatility_boundary_readonly`：`sample_count=773`，20 日收益均值 `0.0031703935935742567`，中位数 `-0.0019735538664540364`，负收益率 `0.5233644859813084`，20 日最大回撤均值 `-0.04362745045905634`，回撤差于 5% 比例 `0.30173564753004006`。
  - `delta_summary.downtrend_minus_neutral_future_20d_return_mean_delta=0.005612334126046257`。
  - `delta_summary.downtrend_minus_neutral_future_20d_max_drawdown_mean_delta=-0.00535051632145625`。
  - `delta_summary.downtrend_minus_neutral_negative_return_rate_delta=0.052677180685358316`。
  - 人话：下跌低波的均值收益没有更差，但中位数、负收益率和回撤更差，说明它更像风险桶而不是收益桶。

- 近期与年度稳定性：
  - 最近 252 条边界样本：下跌低波 `sample_count=107`，20 日回撤均值 `-0.09090037324568312`，回撤差于 5% 比例 `0.7476635514018691`，明显比反弹/震荡低波更危险。
  - 最近 120 条边界样本：下跌低波只有 `sample_count=11`，20 日收益均值 `0.052831561559059305`，回撤均值 `-0.03988171441782964`，样本太少且方向反转，不能作为正式结论。
  - 2023：下跌低波 20 日收益均值 `-0.010066273227679085`，反弹/震荡低波 `-0.01792212755420544`；两者都弱，反弹/震荡低波收益更差。
  - 2024：下跌低波均值 `0.026375610434943898`，但中位数 `-0.01863560710298362`、回撤均值 `-0.07183564775277981`，说明均值受反弹极端样本影响。
  - 2025：下跌低波均值 `0.04351590060148605`、回撤均值 `-0.026246210282074835`，反而更好，说明该候选不是跨年稳定风险桶。
  - 2026：下跌低波 `sample_count=15`，收益均值 `-0.017845264078678383`，回撤均值 `-0.058603200642189816`，样本少但风险更高。

- 验收结论：
  - `downtrend_low_volatility_boundary_readonly` 有风险提示价值：负收益率更高、回撤更深，尤其最近 252 条样本明显。
  - 但它不是稳定收益/风险分层标签：2025 和最近 120 条样本出现反转，不能推进正式标签、训练 target 或 RL 输入。
  - 下一步不建议直接进入正式候选；应先做“年度反转根因只读复核”，重点解释 2024/2025/2026 为什么方向不一致。

## downtrend_low_volatility 年度反转根因只读复核（北京时间 2026-05-05）

- 结论小结：
  - 新增 `low_volatility_downtrend_annual_reversal_rootcause_review`，复用上一轮 shadow replay 的年度和近期窗口，解释为什么下跌低波候选不能稳定成立。
  - 本轮只解释根因，不新增候选标签，不写正式 latest/history/manifest，不接训练、RL、交易、仓位或 Team Gate。

- 目标：
  - 找出 `downtrend_low_volatility_boundary_readonly` 在 2024/2025/2026 和最近窗口方向不一致的原因。
  - 人话：判断它到底是稳定风险桶，还是某些年份被极端反弹、样本稀疏或回撤冲突干扰。

- 为什么对炒股赚钱有用：
  - 如果一个候选只在某些年份有效，直接接交易会导致某些年份误判风险。
  - 根因读板能告诉我们：该候选应该停止、继续只读观察，还是拆掉极端反弹尾部后再验证。

- 流程复杂度自检：
  - 当前流程：已有 `low_volatility_downtrend_boundary_shadow_replay_review`，能看到年度和近期表现反转。
  - 新增内容：只新增一个根因读板，统计样本稀疏、均值/中位数冲突、回撤更深但均值更好、负收益率更高等原因。
  - 防止的真实风险：把 2024/2025 的局部反弹样本误包装成正式规则。
  - 不新增的后果：只能说“年度不稳定”，不能说明不稳定来自哪里。
  - 更小替代：人工看年度窗口；不选，因为每次 no-write 样本变化后根因要自动更新。
  - 删除/降级条件：如果后续停止推进该候选，本字段作为阶段归档；如果进入更完整 shadow candidate，本字段降级为解释辅助。

- 架构结论：
  - 当前结构：复用 `low_volatility_downtrend_boundary_shadow_replay_review.calendar_year_rows / recent_window_rows / delta_summary`。
  - 目标结构：新增顶层 `low_volatility_downtrend_annual_reversal_rootcause_review`，输出 `target_period_rows / rootcause_counts / stability_read`。
  - 迁移动线：影子回放 -> 年度反转根因 -> 决定停止推进或继续只读拆极端尾部。

- 技术军师结论：
  - 支持做根因复核，因为当前候选已经出现年度反转，不能继续用单一全历史均值推进。
  - 反对继续为了 2024 极端行情无限调规则；若根因是尾部和样本稀疏，应停止正式化。
  - 短期风险：根因读板只解释现象，不保证下一年有效。
  - 长期风险：如果把单一年份根因做成交易规则，会变成过拟合。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.low_volatility_downtrend_annual_reversal_rootcause_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增年度反转根因函数并挂载顶层字段。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要新增该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补顶层字段和直接函数测试。

- 验收方式：
  - Docker 静态和单测：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 隔离回放 no-write：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - 通过标准：字段存在，`stable_for_formal_label=false`，`formal_consumers=[]`，`ready_for_formal_promotion=false`，`must_not_read_as` 禁止训练、RL、交易、仓位和 Team Gate。

- 下一步建议：
  - 推荐方案（最省心）：跑 no-write 读取 `rootcause_counts`；若根因集中在极端尾部和样本稀疏，停止推进该候选正式化。
  - 备选方案（更强但更复杂）：只读拆“极端反弹尾部”子桶；代价是可能继续围绕局部年份过拟合，不建议优先。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`17 passed`；仅有第三方 `requests` 依赖版本 warning，不影响本轮只读验证。
  - 隔离回放 no-write 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - `review_version=low_volatility_downtrend_annual_reversal_rootcause_review_v1`。
  - `status=annual_reversal_rootcause_observed`。
  - `stable_for_formal_label=false`。
  - `formal_consumers=[]`，`ready_for_formal_promotion=false`。

- 根因计数：
  - `downtrend_mean_return_not_worse=5`：多数年度/窗口里，下跌低波均值收益并不比反弹/震荡低波差。
  - `candidate_direction_reversal_against_risk_hypothesis=4`：多个窗口直接违背“下跌低波稳定更危险”的假设。
  - `downtrend_drawdown_worse_despite_return=3`：有些窗口收益均值看起来更好，但回撤更深。
  - `downtrend_negative_return_rate_higher=2`：部分窗口负收益率更高。
  - `downtrend_sample_too_sparse=2`：2026 和最近 120 条下跌低波样本过少。
  - `positive_mean_negative_median_extreme_tail=2`：2024 和最近 252 条出现均值为正但中位数为负，说明受极端尾部影响。
  - `neutral_reference_sample_too_sparse=1`：2022 对照样本太少。

- 年度/近期读法：
  - 2024：下跌低波收益均值 `0.026375610434943898`，但中位数 `-0.01863560710298362`、回撤均值 `-0.07183564775277981`，典型“均值被极端反弹抬高但风险仍深”。
  - 2025：下跌低波收益均值 `0.04351590060148605`、回撤均值 `-0.026246210282074835`，明显不支持把它读成稳定风险桶。
  - 2026：下跌低波样本 `15`，收益均值 `-0.017845264078678383`、回撤均值 `-0.058603200642189816`，方向偏风险但样本太少。
  - 最近 252 条：下跌低波收益均值 `0.009046867379580534`、中位数 `-0.01740070057223253`、回撤均值 `-0.09090037324568312`，风险提示强。
  - 最近 120 条：下跌低波样本 `11`，收益和回撤都不差，不能证明稳定。

- 验收结论：
  - `downtrend_low_volatility_boundary_readonly` 应停止推进正式化。
  - 它只能保留为只读风险提示：提醒“低波不等于安全”，尤其在回撤更深、负收益率更高的窗口。
  - 不建议继续为了 2024 或最近 252 条样本拆更多交易规则；如果继续，只能做 research-only 的极端尾部解释，且必须设置退出条件。

## 五轴主线：趋势轴与转折轴只读复核（北京时间 2026-05-05）

- 结论小结：
  - 新增 `market_env_trend_transition_mainline_review`，把 P1-P17 的成果从低波子桶拉回 MarketEnv / SectorEnv 五轴主线。
  - 本轮优先复核趋势轴和转折轴：趋势轴回答“上行、下行、震荡是否描述准确”；转折轴回答“临近变盘、拐点风险是否漏报或误报”。
  - 本字段只读、facts-only，不新增正式产物路径，不接正式训练、RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 先验证 MarketEnv 是否能准确描述市场大方向和变盘风险，再决定哪些轴能作为 RL/交易候选输入观察。
  - SectorEnv 只作为 governed-safe 旁证：板块环境可以帮助解释市场状态，但不能伪造历史成员边界，也不能冒充旧历史真值。

- 为什么对炒股赚钱有用：
  - 趋势轴不准，系统会在大方向上学错，例如把下行震荡误读成低风险横盘。
  - 转折轴不准，系统会在该防守、减仓或换挡时慢半拍；误报太多又会导致频繁错过行情。
  - 先把“市场状态说得准不准”验清楚，比继续优化单个低波标签更接近真实交易收益和回撤控制。

- 流程复杂度自检：
  - 当前流程：已有 `market_env_axis_accuracy_priority_review`、`transition_axis_weak_label_review`、`market_sector_state_framework_review` 和 `multi_index_axis_consensus_review`，但缺少一个聚焦趋势/转折主线的入口。
  - 新增内容：只新增一个顶层只读汇总字段、diagnostics no-write 摘要和单测断言；不新增调度、latest/history/manifest、门禁或训练接线。
  - 防止的真实风险：继续围绕 `low_volatility` 子桶过拟合，忽略真正决定交易胜率和风险的方向/拐点判断。
  - 不新增的后果：五轴评审散落在多个读板里，容易继续被低波专题牵走。
  - 更小替代：只在文档里提醒回到主线；不选，因为没有可执行字段，后续 no-write 无法稳定验收。
  - 删除/降级条件：如果后续五轴统一读板进入正式验证报告稳定入口，本字段可降级为趋势/转折子摘要；若趋势/转折指标长期无改进，停止继续扩写，转入数据源或标签契约复核。

- 架构设计师结论：
  - 当前结构：MarketEnv validation 已有多份只读 review，SectorEnv 已有 governed-safe 旁证材料；P10-P17 的低波治理也都留在 research-only 边界内。
  - 目标结构：新增 `market_env_validation.market_env_trend_transition_mainline_review`，只复用同一次 validation 的现有字段，形成趋势轴/转折轴主线读板。
  - 迁移动线：五轴缺口优先级 -> 趋势/转折主线复核 -> 按指数/窗口查错配和漏报误报 -> 仍只读观察，满足契约后才讨论 RL/交易候选输入。

- 技术军师结论：
  - 支持回到趋势/转折主线，因为低波治理已经证明“单个子桶不是干净标签”，继续深挖容易把 2024/2026 局部行情过拟合成规则。
  - 反对静默 fallback：环境判断证据不足时应输出不可靠和禁止接线，而不是用替代桶或默认值冒充业务能力。
  - 短期风险：该字段只是主线汇总，不会自动提高准确率；真正修复还要看错配样本和漏报误报画像。
  - 长期风险：如果未来把只读主线摘要直接接交易，会绕过模型/门禁治理；必须先补版本、产物、消费者和失败处理契约。
  - 可落地替代方案：若本字段仍太粗，可只读拆 `semantic_proxy_mismatch_by_index_and_window`；代价是会进入样本画像，必须避免再次变成单桶深挖。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.market_env_trend_transition_mainline_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增并挂载趋势/转折主线只读 review。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要透出该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补顶层字段、只读边界和禁止正式消费者断言。

- 验收方式：
  - Docker 静态和单测：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 隔离 no-write 摘要：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - 通过标准：字段存在，`review_version=market_env_trend_transition_mainline_review_v1`，`apply_path=readonly_or_zero_behavior`，`facts_only=true`，`formal_consumers=[]`，`ready_for_formal_promotion=false`，`ready_for_rl_observation=false`，并明确禁止训练、RL、交易、仓位和 Team Gate 读取。

- 下一步建议：
  - 推荐方案（最省心）：先跑 no-write 看趋势/转折主线状态；若趋势轴未达候选观察标准，下一步只做“趋势语义错配按指数/窗口复核”。
  - 备选方案（更强但更复杂）：同时拆趋势、转折、SectorEnv 旁证三张画像；代价是样本和文档会变重，当前只在主线读板证明确有缺口后再做。

- 正式影响边界：
  - 不影响正式训练、RL observation、reward、action、label。
  - 不影响交易计划、订单、仓位、Team Gate。
  - 不刷新正式 latest/history/manifest。
  - 不修改 `runtime_data/tmp/market_env_low_volatility_shadow_candidate_research_last.json` 的 research-only 属性。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`17 passed`；仅有第三方 `requests` 依赖版本 warning，不影响本轮只读验证。
  - 隔离 no-write 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - `review_version=market_env_trend_transition_mainline_review_v1`。
  - `status=trend_and_transition_need_repair`。
  - `formal_consumers=[]`，`ready_for_formal_promotion=false`。
  - `ready_for_rl_observation=false`，`ready_for_trading_or_position_signal=false`。

- no-write 读法：
  - 趋势轴：`semantic_agreement_rate_mean=0.24278403330538437`，低于 `0.50` 参考线，`ready_for_candidate_input=false`；主要阻塞是 `semantic_agreement_low`。
  - 趋势旁证：`multi_index_divergence_rate_mean=0.24036144578313254`，`consensus_top_driver_axis=semantic_mismatch_axis`，说明多指数之间和语义代理错配都值得优先查。
  - 转折轴：`turn_capture_rate_mean=0.06973581973581974`，低于 `0.30` 参考线，`ready_for_candidate_input=false`。
  - 转折误报：`turn_false_positive_rate_mean=0.9665884716302576`，误报过高；主要阻塞是 `turn_capture_weak` 和 `turn_false_positive_high`。
  - SectorEnv 边界：`market_sector_framework_status=candidate_observing`，`sector_breadth_crosscheck.status=ready`，`crosscheck_signal=YELLOW`，只能作为 governed-safe 旁证，不能冒充历史真值。

- 验收结论：
  - 当前 MarketEnv 趋势轴和转折轴都不能接正式训练、RL 或交易。
  - 本轮确认了主线优先级：先修趋势语义错配，再保留转折漏报/误报画像；停止继续围绕单个 `low_volatility` 子桶扩写规则。
  - fallback 口径：本轮没有把证据不足 fallback 成业务可用结果；证据不足时只输出不可靠、只读和禁止接线。

## 五轴主线：趋势错配窗口与转折误报画像（北京时间 2026-05-05）

- 结论小结：
  - 已按用户确认顺序推进：先完成推荐方案 `trend_axis_semantic_mismatch_window_review`，再完成备选方案 `transition_axis_miss_false_positive_profile_review`。
  - 两个字段都只读、facts-only，只复用同一次 MarketEnv validation 已有材料，不新增正式 latest/history/manifest，不接正式训练、RL、交易、仓位或 Team Gate。
  - fallback 继续取消“正常业务判断”地位：本轮证据不足时输出不可靠和禁止接线，不做静默兜底。

- 我们想做什么：
  - 推荐方案：把趋势轴语义错配按指数和 `60/120/252` 日窗口摊开，找到最该先看的指数、窗口和错配组合。
  - 备选方案：把转折轴拆成“正式标签是否漏拐点”和“transition 只读雷达是否误报过多”两部分，避免混在一起误判。

- 为什么对炒股赚钱有用：
  - 趋势错配窗口能告诉我们系统在什么市场阶段最容易把方向读错；方向读错会直接污染选股、仓位和 RL 学习。
  - 转折画像能告诉我们是没抓住拐点，还是警报太密；前者会慢半拍，后者会过度防守、错过行情。
  - 这两个问题比继续细拆单个低波标签更接近交易收益和回撤控制。

- 流程复杂度自检：
  - 当前流程：已有 `market_state_axis_review` 的窗口稳定性和 `transition_axis_weak_label_review` 的误报画像，但分散在底层字段。
  - 新增内容：只新增两个顶层只读汇总字段、diagnostics 摘要和单测断言。
  - 防止的真实风险：继续手工跨字段读报告，导致主线问题被低波子桶或单一指标带偏。
  - 不新增的后果：无法稳定验收“先做趋势错配，再推进转折画像”的执行结果。
  - 更小替代：只在文档写结论；不选，因为没有可执行报告字段，后续 no-write 无法自动复核。
  - 删除/降级条件：如果后续五轴统一读板稳定覆盖这两个字段，本字段降级为子摘要；如果连续两轮只增加说明而没有代码行为或指标变化，停止继续扩写。

- 架构设计师结论：
  - 当前结构：MarketEnv validation 已生产 `by_index_symbol.*.market_state_axis_review.historical_window_stability`、`multi_index_axis_consensus_review` 和 `transition_axis_weak_label_review`。
  - 目标结构：新增两个顶层只读入口，分别服务趋势轴错配定位和转折轴漏报/误报定位。
  - 迁移动线：趋势/转折主线复核 -> 趋势错配窗口读板 -> 转折漏报/误报画像 -> 下一步只读修复候选，不进入正式消费者。

- 技术军师结论：
  - 支持推荐方案先做，因为当前趋势语义一致率约 `0.243`，不先定位错配窗口，后续训练或 RL 输入都会建立在弱标签上。
  - 支持备选方案随后推进，因为转折轴存在两个不同问题：正式标签自身转折捕获弱，只读 transition 雷达覆盖真实转折但误报高。
  - 反对直接调阈值或接交易：当前证据只说明“哪里不准”，还没有证明“怎么改能赚钱且稳定”。
  - 短期风险：窗口画像可能重复已有底层材料；已通过顶层 no-write 和单测降低读法分散问题。
  - 长期风险：如果未来把只读雷达当正式转折标签，会把高误报直接传给交易。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增两个只读 review 契约。
  - `zservices/market_env/validation_report_service.py`：新增并挂载 `trend_axis_semantic_mismatch_window_review` 和 `transition_axis_miss_false_positive_profile_review`。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要透出两个 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补只读边界、正式消费者为空和禁止接线断言。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`17 passed`；仅有第三方 `requests` 依赖版本 warning，不影响本轮只读验证。
  - 隔离 no-write 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。

- 趋势错配 no-write 读法：
  - `review_version=trend_axis_semantic_mismatch_window_review_v1`。
  - `status=trend_semantic_mismatch_needs_repair`。
  - 最高错配窗口：`000001.SH` 的 `60` 日与 `120` 日窗口，`semantic_proxy_mismatch_rate=0.9833333333333333`。
  - 次高错配：`000852.SH` 的 `60` 日窗口 `0.9166666666666666`，`120` 日窗口 `0.9083333333333333`；`000905.SH` 的 `120` 日窗口 `0.8916666666666667`。
  - 跨指数主要错配组合：
    - `trend_down -> high_volatility`：`total_count=249`，覆盖 4 个指数。
    - `low_volatility -> neutral`：`total_count=321`，覆盖 4 个指数。
    - `neutral -> high_volatility`：`total_count=248`，覆盖 4 个指数。
    - `neutral -> trend_up`：`total_count=197`，覆盖 3 个指数。
  - 人话：当前趋势轴不是单纯“方向错”，还混入了波动和位置语义；尤其低波、震荡、高波之间互相吸收。

- 转折画像 no-write 读法：
  - `review_version=transition_axis_miss_false_positive_profile_review_v1`。
  - `status=miss_and_false_positive_need_repair`。
  - 正式环境标签自身转折捕获：`formal_label_turn_capture_rate_mean=0.06973581973581974`，明显偏弱。
  - 只读 transition 雷达捕获：`transition_radar_turn_capture_rate_mean=1.0`，推荐策略 `strong_or_confirmed_v1` 也为 `1.0`。
  - 误报仍高：原始误报率 `0.9665884716302576`，推荐策略误报率 `0.8888327802289242`。
  - 误报数量：原始 `raw_false_positive_count_total=1591`，推荐策略 `recommended_false_positive_count_total=442`；窗口外画像 `false_positive_count_total=275`。
  - 误报主组件：`rsi_shock=185`、`ma20_ma60_gap_near_zero=146`、`weak_label_trend_change=89`、`sixty_day_position_switch=73`。
  - 误报环境分布：`low_volatility=163`、`trend_up=60`、`trend_down=30`、`neutral=16`、`high_volatility=6`；低置信均值 `0.8461806802573975`。
  - 人话：只读雷达能抓住拐点，但报警太密，且大量误报和低波/低置信/RSI 冲击、均线接近有关。

- 验收结论：
  - 推荐方案已完成：趋势错配已能按指数和窗口定位，下一步优先看 `000001.SH` 的 60/120 日窗口。
  - 备选方案已完成：转折问题必须分开读，正式标签漏拐点，transition 雷达高误报。
  - 两个字段均 `formal_consumers=[]`、`ready_for_formal_promotion=false`，不得接 RL、交易、仓位、Team Gate。

- 下一步建议：
  - 推荐方案（最省心）：只读抽样复核 `000001.SH` 的 60/120 日最高错配窗口，重点看 `trend_down -> high_volatility` 与 `low_volatility -> neutral` 是否来自标签语义混用。
  - 备选方案（更强但更复杂）：为 transition 推荐策略增加“强趋势确认/低置信降权”的只读候选对照；代价是需要继续补契约、测试和 no-write，且必须防止把高误报雷达直接变成交易信号。

## 五轴主线：000001.SH 最高趋势错配窗口样本复核（北京时间 2026-05-05）

- 结论小结：
  - 新增 `trend_axis_top_mismatch_window_sample_review`，只读抽样复核最高错配窗口里的具体日期和当天事实。
  - 本轮只解释 `trend_down -> high_volatility` 与 `low_volatility -> neutral` 两类目标错配，不改标签、不写正式产物、不接训练、RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 把 `000001.SH` 60/120 日最高错配窗口从“统计比例”推进到“样本事实”。
  - 人话：不仅知道错得多，还要看到错配日当天到底像低波、震荡、高波、下跌，还是模型低置信。

- 为什么对炒股赚钱有用：
  - 如果低波标签实际覆盖了中性或上行窗口，交易系统会把“可观察但不确定”的行情误读成低风险。
  - 如果下跌标签实际覆盖了高波语义代理，但真实波动状态又多是 medium，说明趋势轴和波动轴混在一起，仓位和风控容易读错风险来源。

- 流程复杂度自检：
  - 当前流程：已有 `trend_axis_semantic_mismatch_window_review` 指出最高错配窗口，但缺样本日事实。
  - 新增内容：只新增一个样本复核字段，输出 `focus_pair_rows / sample_rows`；不新增调度、latest/history/manifest 或门禁。
  - 防止的真实风险：仅凭错配率调标签，导致把代理定义问题、置信问题和真实标签语义问题混为一谈。
  - 不新增的后果：下一步只能继续猜测 `000001.SH` 60/120 日错配原因。
  - 更小替代：人工打开 daily facts 查样本；不选，因为后续 no-write 需要稳定复核。
  - 删除/降级条件：如果后续形成统一样本画像工具，本字段降级；如果样本读板不能提供比聚合统计更多信息，停止继续扩写。

- 架构设计师结论：
  - 当前结构：同一次 validation 已持有 `frames_by_symbol` 和趋势错配窗口读板。
  - 目标结构：新增 `trend_axis_top_mismatch_window_sample_review`，只从最高错配窗口抽取当天事实样本。
  - 迁移动线：趋势错配窗口 -> 目标错配样本 -> 决定优先修标签语义边界还是 semantic_proxy 规则。

- 技术军师结论：
  - 支持样本复核，因为当前 `000001.SH` 60/120 日错配率接近 `98.33%`，只看比例已不足以指导修复。
  - 反对直接把 `high_volatility` 或 `neutral` 代理当真值改正式标签；当前只能读作弱监督代理证据。
  - 短期风险：样本抽样只覆盖前若干条，不代表完整分布；已用 `focus_pair_rows` 聚合降低抽样偏差。
  - 长期风险：若未来把样本解释写成硬规则，容易过拟合 2026 年窗口。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增样本复核只读契约。
  - `zservices/market_env/validation_report_service.py`：新增并挂载 `trend_axis_top_mismatch_window_sample_review`。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要透出该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补只读边界和禁止接线断言。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`17 passed`；仅有第三方 `requests` 依赖版本 warning，不影响本轮只读验证。
  - 隔离 no-write 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - `review_version=trend_axis_top_mismatch_window_sample_review_v1`。
  - `status=candidate_observing`。
  - `formal_consumers=[]`，`ready_for_formal_promotion=false`。

- no-write 样本读法：
  - `000001.SH / 60日 / low_volatility -> neutral`：`sample_count=16`，置信均值 `0.3345893673996732`，波动状态 `medium=11 / low=5`，趋势方向 `upward=12 / downward=3 / sideways=1`。
  - `000001.SH / 60日 / trend_down -> high_volatility`：`sample_count=17`，置信均值 `0.3613750915990114`，波动状态 `medium=17`，趋势方向 `downward=12 / sideways=4 / upward=1`。
  - `000001.SH / 120日 / low_volatility -> neutral`：`sample_count=41`，置信均值 `0.3378205801779153`，波动状态 `low=30 / medium=11`，趋势方向 `upward=20 / downward=17 / sideways=4`。
  - `000001.SH / 120日 / trend_down -> high_volatility`：`sample_count=17`，与 60 日窗口同批核心样本一致，波动状态仍是 `medium=17`。
  - 代表日期：`2026-02-03` 至 `2026-03-16` 多条 `low_volatility -> neutral` 样本，市场趋势多为 upward，波动多为 medium，置信约 `0.325-0.409`。
  - 代表日期：`2026-03-24` 至 `2026-03-27` 多条 `trend_down -> high_volatility` 样本，市场趋势为 downward，波动为 medium，回撤约 `-5.99%` 到 `-7.20%`。

- 验收结论：
  - `low_volatility -> neutral` 更像“低波标签吸收了中性/上行/低置信样本”，不是干净低波。
  - `trend_down -> high_volatility` 更像“下跌趋势和高波语义代理冲突”，但实际 `market_volatility_state` 多为 medium，不能直接改成高波标签。
  - 下一步不建议直接调正式标签；应先做只读“标签语义边界候选”，明确哪些样本该从单一 `market_environment` 拆到趋势轴、波动轴、置信轴。

- 下一步建议：
  - 推荐方案（最省心）：只读提出 `market_environment` 标签语义边界候选，不改正式标签，只说明 `low_volatility`、`neutral`、`trend_down` 与 `high_volatility` 哪些职责应拆到五轴。
  - 备选方案（更强但更复杂）：直接做弱监督标签候选对照；代价是会进入 label 候选验证，必须补更严格历史窗口、未来收益/回撤分层和消费者边界。

## 五轴主线：market_environment 标签语义边界候选（北京时间 2026-05-05）

- 结论小结：
  - 新增 `market_environment_label_semantic_boundary_candidate_review`，只读说明 `market_environment` 单标签里哪些职责应拆到趋势轴、波动轴、置信轴。
  - 本轮不生成新正式标签，不改训练 target，不接 RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 把 `low_volatility -> neutral` 和 `trend_down -> high_volatility` 两类错配，从“样本现象”整理成五轴职责拆分候选。
  - 人话：不是马上改标签，而是先说明“低波、震荡、下跌、高波”这些含义哪些应该由单标签表达，哪些应该拆到趋势/波动/置信轴。

- 为什么对炒股赚钱有用：
  - 单标签混入太多含义时，RL 或交易计划会把“低置信中性样本”当成确定低波，把“medium 波动下跌”当成高波风险。
  - 职责拆清楚后，后续训练和交易计划才能分别读方向、波动、置信和转折，减少错误仓位和错误防守。

- 流程复杂度自检：
  - 当前流程：已有趋势错配窗口和样本复核，能看到具体样本事实。
  - 新增内容：只新增一个语义边界候选读板，输出 `boundary_candidate_rows / axis_responsibility_split / acceptance_checks_before_any_label_change`。
  - 防止的真实风险：直接把样本结论写成正式标签变更，绕过历史验证和消费者契约。
  - 不新增的后果：下一步容易在“改标签”与“拆五轴职责”之间混淆。
  - 更小替代：只在文档写建议；不选，因为 no-write 报告需要稳定产出候选边界和禁止接线。
  - 删除/降级条件：如果后续进入弱监督标签候选，本字段降级为输入依据；如果后续证明单标签不再扩展正式用途，本字段归档。

- 架构设计师结论：
  - 当前结构：`market_environment` 仍是历史兼容单标签，五轴读板已能描述趋势、波动、位置、转折、置信。
  - 目标结构：新增只读边界候选，明确单标签不再继续吸收新职责，后续能力优先落到五轴。
  - 迁移动线：错配样本 -> 语义边界候选 -> 历史窗口/未来分层验证 -> 才能讨论弱监督标签候选或 RL 输入候选。

- 技术军师结论：
  - 支持当前只读边界候选，因为它把“修标签”和“拆职责”分开，避免用一个单标签继续承包趋势、波动、置信。
  - 反对直接改正式标签：当前证据说明边界混乱，但还没有证明任何新标签在历史收益、回撤、转折捕获上更稳。
  - 短期风险：候选读板仍是解释性结论，不能提高模型准确率。
  - 长期风险：如果未来继续让 `market_environment` 吸收五轴职责，会让 RL observation 变成含义不稳定的混合变量。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.market_environment_label_semantic_boundary_candidate_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增并挂载语义边界候选 review。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要透出该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补只读边界、正式消费者为空、禁止训练/RL/交易/Team Gate 断言。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`17 passed`；仅有第三方 `requests` 依赖版本 warning，不影响本轮只读验证。
  - 隔离 no-write 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - `review_version=market_environment_label_semantic_boundary_candidate_review_v1`。
  - `status=semantic_boundary_candidate_observing`。
  - `formal_consumers=[]`，`ready_for_formal_promotion=false`。

- no-write 读法：
  - `low_volatility -> neutral`：`sample_count=175`，置信均值 `0.3304235426357865`，波动状态 `medium=104 / low=71`，趋势方向 `upward=97 / downward=61 / sideways=17`。
  - 读法：`low_volatility` 当前吸收了 `neutral/upward/low_confidence` 样本；应先拆到 `volatility_axis / trend_axis / confidence_stability_axis`，不生成新正式标签。
  - `trend_down -> high_volatility`：`sample_count=108`，置信均值 `0.3217066756652638`，波动状态 `medium=108`，趋势方向 `downward=83 / sideways=22 / upward=3`。
  - 读法：`trend_down` 与 `high_volatility` 代理冲突，但样本实际波动状态全是 `medium`；应先拆趋势方向和波动强度，不直接改成 `high_volatility`。
  - 所有五轴 readiness 仍是 research-only：趋势、波动、转折、置信稳定都有 gap，位置轴缺独立验证。

- 验收结论：
  - 当前只能确认“单标签职责过重”，不能确认“新标签已可训练”。
  - `market_environment` 应继续作为历史兼容单标签，不应扩展正式用途。
  - 后续若要动标签，必须先通过历史窗口、年度稳定、未来收益/回撤分层、转折误报漏报、置信来源完整性和消费者契约审查。

- 下一步建议：
  - 推荐方案（最省心）：进入弱监督标签候选前，先做只读 `axis_observation_candidate_spec`，列出 RL 未来可能读的五轴字段候选和禁止接线条件。
  - 备选方案（更强但更复杂）：直接做弱监督标签候选历史验证；代价是更接近训练标签治理，必须补版本、manifest/latest/history、失败回退和消费者边界。

## 五轴主线：axis observation 候选规格只读评审（北京时间 2026-05-05）

- 结论小结：
  - 新增 `axis_observation_candidate_spec_review`，只列未来 RL 可能读取的五轴字段候选和当前阻断条件。
  - 本轮没有修改 RL `observation_space`、`feature_names`、训练 schedule、reward、action、label、交易、仓位或 Team Gate。

- 我们想做什么：
  - 把五轴字段从“环境诊断材料”整理成“未来 RL observation 候选清单”。
  - 人话：先列清楚 RL 将来可能读哪些字段，但当前哪些证据不够，所以绝不能现在接。

- 为什么对炒股赚钱有用：
  - RL 最怕输入含义不稳定；如果把当前不准的 `market_environment` 或高误报 transition 直接喂给 RL，会让模型学错市场阶段。
  - 先列候选和阻断条件，可以避免“为了快接 RL，把脏环境字段放大成真钱交易动作”。

- 流程复杂度自检：
  - 当前流程：已有五轴准确率、语义边界候选和转折误报画像。
  - 新增内容：只新增一个 observation 候选规格读板，不改任何 RL 代码、配置或产物。
  - 防止的真实风险：后续误把只读五轴字段直接加入 RL observation。
  - 不新增的后果：RL 接入前缺少字段候选与阻断条件的统一入口。
  - 更小替代：只在文档写禁止接线；不选，因为 diagnostics no-write 需要可执行输出。
  - 删除/降级条件：如果正式 RL observation 契约另起并通过验证，本字段降级为历史证据；如果五轴长期不能通过验证，候选字段保持 blocked，不再扩写。

- 模型治理 5 问：
  - 模型在学什么：本轮没有模型学习；只是列未来 RL observation 候选。
  - 谁生产它：`zservices.market_env.validation_report_service.generate_market_env_validation_report` 生产只读报告字段。
  - 谁消费它：仅 `tools/diagnostics/build_market_env_validation.py --no-write` 和 `fix-menv-1.md`；正式 RL 不消费。
  - 失败时如何回退：输出 `blocked_research_only / no_data`，不 fallback 成可用 observation。
  - 版本与产物如何追踪：字段版本 `axis_observation_candidate_spec_review_v1`；本轮不写正式 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：MarketEnv 五轴仍在 validation 只读层，RL observation 主链未变。
  - 目标结构：先形成五轴候选字段规格，后续如要接 RL，必须另走 PROJECT_CONTRACTS / RL_MAINLINE_GUIDE / observation_space / feature_names 版本变更。
  - 迁移动线：五轴准确性证据 -> observation 候选规格 -> 离线 ablation 验证 -> 契约变更 -> 才能训练或接线。

- 技术军师结论：
  - 支持先做候选规格，因为这能提前阻断“把 research-only 字段误接 RL”的风险。
  - 反对现在接 RL：趋势、波动、转折、置信稳定仍是 `research_only_gap_too_large`，位置轴还缺独立验证。
  - 短期风险：候选规格不提升模型收益，只提供接线前的证据边界。
  - 长期风险：如果跳过 offline ablation 和 feature contract，RL 会学到含义漂移的环境输入。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.axis_observation_candidate_spec_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增并挂载 observation 候选规格 review。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要透出该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补候选轴、RL readiness 和禁止接线断言。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`17 passed`；仅有第三方 `requests` 依赖版本 warning，不影响本轮只读验证。
  - 隔离 no-write 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --pointer-path runtime_data/test/confidence_trace_replay_20260505/market_env_daily_facts_last.json --no-write"`。
  - `review_version=axis_observation_candidate_spec_review_v1`。
  - `status=blocked_research_only`。
  - `formal_consumers=[]`，`ready_for_formal_promotion=false`。

- no-write 读法：
  - 趋势轴候选字段：`market_trend_direction / market_trend_strength / semantic_proxy_mismatch_rate_by_window`；当前 `research_only_gap_too_large`，阻塞是 `semantic_agreement_low`。
  - 波动轴候选字段：`market_volatility_state / volatility_percentile / low_medium_high_volatility_boundary_read`；当前 `research_only_gap_too_large`，阻塞是 `low_volatility_absorption`。
  - 位置轴候选字段：`drawdown_from_60d_high / rally_from_60d_low`；当前 `research_only_missing_standalone_validation`。
  - 转折轴候选字段：`transition_risk_readonly / recommended_policy_false_positive_profile / formal_label_turn_capture_rate`；当前 `research_only_gap_too_large`，阻塞是 `turn_capture_weak / turn_false_positive_high`。
  - 置信稳定轴候选字段：`market_env_confidence / confidence_ece_proxy / short_run_instability`；当前 `research_only_gap_too_large`，阻塞是 `low_confidence_high / short_state_runs`。

- promotion blockers：
  - `market_environment_semantic_boundary_not_promoted`。
  - `trend_transition_mainline_status:trend_and_transition_need_repair`。
  - `transition_profile_status:miss_and_false_positive_need_repair`。
  - 五轴 readiness 均未达到正式接线要求。

- 验收结论：
  - 当前没有任何五轴字段可直接进入 RL observation。
  - 本字段只作为后续 RL 接入前的候选清单和阻断清单。
  - 若未来要推进 RL，必须先补 `PROJECT_CONTRACTS`、`RL_MAINLINE_GUIDE`、`observation_space.shape`、`feature_names`、latest/history/manifest、rollback policy 和 offline ablation。

- 下一步建议：
  - 推荐方案（最省心）：补位置轴独立验证只读读板，因为位置轴现在是唯一明确缺“standalone validation”的轴。
  - 备选方案（更强但更复杂）：进入弱监督标签候选历史验证；代价是更接近训练标签治理，必须补更重的版本和产物契约。

## 五轴主线：位置轴独立验证只读读板（北京时间 2026-05-05）

- 结论小结：
  - 新增 `location_axis_standalone_validation_review`，用于独立验证高位、低位、深回撤、强反弹、中间位置这些分桶是否有历史收益/回撤分层。
  - 本轮仍是 research-only：不改正式标签、训练 target、RL observation、reward/action/label、交易、仓位或 Team Gate。

- 我们想做什么：
  - 用已有 K 线事实字段 `drawdown_from_60d_high / rally_from_60d_low` 做位置分桶。
  - 用 `future_20d_return / future_20d_max_drawdown` 只做历史验证，检查这些位置桶后续收益和回撤是否有分层价值。
  - 人话：判断“高位追、低位买、深回撤、反弹中”这些位置说法有没有历史证据，而不是凭感觉喂给 RL。

- 为什么对炒股赚钱有用：
  - 位置判断如果不准，交易系统可能在高位加仓、在低位误杀，或者把反弹误读成趋势。
  - 位置轴先通过历史分层，后续才有资格成为 RL 或交易计划的候选输入；否则只会把噪声放大成真钱动作。

- 流程复杂度自检：
  - 当前流程：已有五轴优先级和 observation 候选规格，但位置轴缺独立验证。
  - 新增内容：只新增一个现有 validation 报告内的只读 review 和 diagnostics 摘要字段；不新增调度、产物路径、latest/history/manifest、门禁。
  - 防止的真实风险：把 `drawdown/rally` 字段未经历史验证直接当 RL observation。
  - 更小替代：只在文档说明位置轴缺口；不选，因为没有可执行 no-write 结果。
  - 删除/降级条件：若未来位置轴进入正式 observation 契约，本字段降级为历史证据；若年度/跨指数不稳定，则保持 research-only。

- 模型治理 5 问：
  - 模型在学什么：本轮没有训练；只是验证位置轴历史分层。
  - 谁生产它：`generate_market_env_validation_report` 在只读 validation 层生成。
  - 谁消费它：仅 diagnostics no-write 和本修复文档；正式训练、RL、交易不消费。
  - 失败时如何回退：输出 `missing_required_columns / no_data / candidate_observing`，不 fallback 成可靠位置判断。
  - 版本与产物如何追踪：字段版本 `location_axis_standalone_validation_review_v1`；本轮不写新增正式 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：MarketEnv validation 已持有合并后的 `frames_by_symbol` 和历史 future 分层字段。
  - 目标结构：在同一报告内补位置轴独立验证，供五轴准确率主线读取。
  - 迁移动线：位置分桶只读验证 -> 年度/跨指数稳定性复核 -> 如通过，再另起 RL observation 契约。

- 技术军师结论：
  - 支持本轮补位置轴读板，因为它解决五轴主线里最明确的证据缺口。
  - 反对现在接 RL：当前只有全样本分桶信号，还没做年度稳定和离线 ablation。
  - 短期风险：读板只能证明“历史分层存在”，不能证明“可交易赚钱”。
  - 长期风险：若跳过稳定性复核，可能把 2024/2026 这类年份反转误读成固定规律。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.location_axis_standalone_validation_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增位置分桶、分桶汇总、稳定性读法，并挂到顶层报告和五轴优先级。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要透出 `location_axis_standalone_validation_review`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补完整位置分桶单测、缺列显式不可靠单测、禁止接线断言。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`18 passed`；仅第三方 `requests` 依赖版本 warning。
  - no-write 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write"`。
  - 结果：`status=ok`，`artifacts=null`，未写正式 latest/history。

- no-write 读法：
  - `location_axis_standalone_validation_review.status=candidate_observing`。
  - `sample_count_total=3346`。
  - 分桶样本和 20 日历史表现：
    - `near_high`：1138 条，20 日收益均值约 `-0.03%`，中位数约 `-0.50%`，负收益率约 `54.83%`，最大回撤均值约 `-4.75%`。
    - `deep_drawdown`：622 条，20 日收益均值约 `+3.96%`，中位数约 `+2.10%`，负收益率约 `37.79%`，最大回撤均值约 `-5.44%`。
    - `strong_rebound`：415 条，20 日收益均值约 `-0.16%`，中位数约 `+0.36%`，负收益率约 `46.85%`，最大回撤均值约 `-5.85%`。
    - `near_low`：752 条，20 日收益均值约 `-0.11%`，中位数约 `-0.91%`，负收益率约 `59.25%`，最大回撤均值约 `-4.01%`。
    - `middle_position`：419 条，20 日收益均值约 `+0.34%`，中位数约 `-0.28%`，负收益率约 `51.74%`，最大回撤均值约 `-4.28%`。
  - `candidate_history_signal_observed=true`，收益均值最大分层差约 `4.12%`；但 `stable_enough_for_rl_observation=false`，因为还缺年度和跨指数稳定性复核。

- 验收结论：
  - 位置轴已经从“缺独立验证”推进到“有只读历史分层证据”。
  - 深回撤桶在全样本里后续 20 日收益均值更高，但最大回撤也更深；这说明位置轴有研究价值，但不是可直接交易信号。
  - 当前仍不能接 RL/交易，因为还没有证明每年、每个指数都稳定。

- 下一步建议：
  - 推荐方案（最省心）：做位置轴年度/跨指数稳定性只读复核，确认 `deep_drawdown` 的收益优势是否被单一年份或单一指数驱动。
  - 备选方案（更强但更复杂）：同时做位置轴与趋势轴交叉分层，例如 `deep_drawdown + trend_down/upward`；代价是组合桶会稀疏，必须更谨慎防止过拟合。

## 五轴主线：位置轴年度/跨指数稳定性只读复核（北京时间 2026-05-05）

- 结论小结：
  - 已在 `location_axis_standalone_validation_review.stability_read` 内补年度/跨指数稳定性复核。
  - `deep_drawdown` 在当前 4 个指数、2023-2026 四个有效年份里均有正向 20 日收益差，说明位置轴有更进一步研究价值。
  - 本轮仍不接正式训练、RL、交易、仓位或 Team Gate；阻断点已从“缺稳定性”更新为“缺 offline RL ablation 和 observation 契约”。

- 我们想做什么：
  - 检查 `deep_drawdown` 的全样本收益优势是否被单一指数或单一年份撑出来。
  - 人话：不是只看总分好不好，而是看这套位置判断在不同市场宽基、不同年份里是不是都大体有效。

- 为什么对炒股赚钱有用：
  - 如果收益优势只来自某一年或某个指数，拿去指导真钱交易会很危险。
  - 如果跨指数、跨年份都成立，它可以成为后续 RL observation 的候选，但仍必须先做离线 ablation，证明不会把风险放大。

- 流程复杂度自检：
  - 当前流程：已有位置轴独立分桶和全样本历史分层。
  - 新增内容：只在同一个 `stability_read` 内追加 `cross_index_rows / calendar_year_rows`，不新增产物路径、调度、门禁或正式消费者。
  - 防止的真实风险：把单一年份或单一指数的反弹规律误当长期位置规律。
  - 更小替代：只人工看全样本分桶；不选，因为无法证明稳定性。
  - 退出条件：若 offline RL ablation 和 observation 契约完成，本读板降级为证据来源；若后续年份反转，本字段继续阻断接线。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只做位置轴历史稳定性验证。
  - 谁生产它：`generate_market_env_validation_report` 的只读 validation 层。
  - 谁消费它：diagnostics no-write 和本修复文档；正式训练/RL/交易不消费。
  - 失败时如何回退：输出 blocker，不 fallback 成可交易位置判断。
  - 版本与产物如何追踪：沿用 `location_axis_standalone_validation_review_v1`；不新增正式 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：位置轴验证已在 MarketEnv validation 顶层报告内。
  - 目标结构：同一读板内补稳定性判断，避免另建第二套位置轴报告。
  - 迁移动线：位置轴分桶 -> 年度/跨指数稳定性 -> offline RL ablation -> observation 契约评审。

- 技术军师结论：
  - 支持继续推进到 offline RL ablation 前置评审，因为稳定性初步证据已经出现。
  - 反对现在接 RL 或交易：还没证明加入 observation 后对策略无害，也没有版本化 observation 契约。
  - 短期风险：`deep_drawdown` 同时可能伴随更深回撤，不能被读作单独买入信号。
  - 长期风险：若市场制度或指数成分变化导致未来年度反转，必须回到只读观察。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补充 `stability_read` 必须输出年度/跨指数复核字段。
  - `zservices/market_env/validation_report_service.py`：新增 `deep_drawdown` 对非目标桶的跨指数、年度 delta 汇总；五轴优先级同步改为 `research_only_needs_rl_ablation_or_contract`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补稳定性字段、稀疏样本阻断和年度/指数不一致断言。
  - `tools/diagnostics/build_market_env_validation.py`：沿用上一轮透出字段，无新增正式入口。

- Docker 验收结果：
  - 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`19 passed`；仅第三方 `requests` 依赖版本 warning。
  - no-write 摘要命令：`docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... generate_market_env_validation_report(..., write=False) ... PY"`。

- no-write 读数：
  - `status=candidate_observing`，`sample_count_total=3346`。
  - `stable_across_index=true`：4 个有效指数中 4 个 `deep_drawdown` 对非目标桶 20 日收益 delta 为正。
    - `000001.SH`：delta 约 `+5.77%`，目标样本 55。
    - `000300.SH`：delta 约 `+2.68%`，目标样本 143。
    - `000852.SH`：delta 约 `+4.08%`，目标样本 237。
    - `000905.SH`：delta 约 `+4.81%`，目标样本 187。
  - `stable_across_year=true`：2023、2024、2025、2026 四个有效年份均为正；2022 样本稀疏，不纳入稳定性通过计数。
    - 2023：delta 约 `+1.29%`。
    - 2024：delta 约 `+5.96%`。
    - 2025：delta 约 `+3.22%`。
    - 2026：delta 约 `+9.46%`。
  - 当前阻断：`offline_rl_ablation_missing / observation_contract_not_defined`。
  - 五轴优先级：`location_axis.rl_candidate_readiness=research_only_needs_rl_ablation_or_contract`。

- 验收结论：
  - 位置轴已经具备“跨指数、跨年份初步稳定”的历史证据。
  - 这不是正式交易信号，也不是 RL 输入变更；它只说明下一步值得做离线 RL 消融和 observation 契约评审。
  - fallback 口径未改变：fallback 仍不能被读成可靠业务能力。

- 下一步建议：
  - 推荐方案（最省心）：做位置轴进入 RL observation 前的只读契约预评审，列清楚字段、版本、offline ablation、rollback、禁止接线条件；仍不改 RL 代码。
  - 备选方案（更强但更复杂）：做位置轴 × 趋势轴交叉分层，验证 `deep_drawdown` 在上行/下行/震荡中的收益和回撤是否分化；代价是样本桶变稀疏，容易过拟合。

## 五轴主线：位置轴 RL observation 契约预评审（北京时间 2026-05-05）

- 结论小结：
  - 新增 `location_axis_rl_observation_contract_precheck_review`，只回答位置轴未来进入 RL observation 前还缺哪些契约、离线消融和回滚证据。
  - 本轮没有修改 `observation_space / feature_names / reward / action / label / training schedule / latest/history/manifest`。
  - `future_20d_return / future_20d_max_drawdown` 明确只能 `validation_only`，不得进入 observation。

- 我们想做什么：
  - 把已通过年度/跨指数初步稳定性的位置轴，推进到“进 RL 前先看契约是否齐”的只读预评审。
  - 人话：不是马上让 RL 用它，而是先把“能不能用、怎么试、坏了怎么退、哪些字段绝不能用”写清楚。

- 为什么对炒股赚钱有用：
  - 位置轴可能帮助 RL 区分深回撤、反弹、高位和中间位置，减少在不合适位置追涨或过早割肉。
  - 但如果未经离线消融直接接入，可能让策略动作分布变形，回测看似更好、实盘风险更大。

- 流程复杂度自检：
  - 当前流程：已有位置轴分桶、年度/跨指数稳定性、五轴 observation 候选总表。
  - 新增内容：只在同一 validation payload 增加一个 contract precheck 字段，并在 diagnostics short payload 暴露；不新增产物路径、调度、门禁或正式消费者。
  - 防止的真实风险：把 research-only 位置字段误接进 RL observation，或把 future 验证字段偷放进训练输入。
  - 更小替代：只在本文档人工写清单；不选，因为没有单测长期守住禁止接线边界。
  - 退出条件：完成正式 observation contract 与 offline RL paired-control 消融后，本预评审降级为证据来源；若消融无收益或有伤害，则停止接线。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只定义位置轴未来可实验字段和禁止字段。
  - 谁生产它：`generate_market_env_validation_report` 的只读 validation 层。
  - 谁消费它：diagnostics no-write 和本修复文档；正式 RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：本轮无正式接线；未来若晋级，必须能回退 `feature_set_id / observation_schema_version / incumbent manifest`。
  - 版本与产物如何追踪：新增字段版本 `location_axis_rl_observation_contract_precheck_review_v1`；不写新增正式 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：`location_axis_standalone_validation_review` 证明位置轴有历史分层，`axis_observation_candidate_spec_review` 只列五轴总候选。
  - 目标结构：新增一个专门聚焦 `location_axis` 的 RL observation 前置契约预评审。
  - 迁移动线：历史稳定性 -> 契约预评审 -> paired-control 离线 RL 消融 -> 正式 observation contract 变更评审。

- 技术军师结论：
  - 支持本轮只读预评审，因为它能减少“稳定性证据被误读成可交易信号”的风险。
  - 反对现在取消 RL 层面的失败保底或 fallback 机制；fallback 发生确实代表业务能力不可靠，但在正式资金链路里应显式阻断或保留上一版可用 incumbent，而不是静默空跑或伪装成功。
  - 短期风险：字段草案被人工误读为已生效输入。
  - 长期风险：如果后续消融只看收益、不看回撤和动作分布，可能引入更激进的持仓行为。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.location_axis_rl_observation_contract_precheck_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_location_axis_rl_observation_contract_precheck_review` 并挂到 MarketEnv validation 顶层。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要透出该预评审字段。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补顶层字段与独立函数单测，断言不接正式 RL、交易、仓位、Team Gate。

- 验收方式：
  - Docker 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 通过标准：`py_compile / ruff / pytest` 全通过；报告字段包含 `formal_consumers=[]`、`ready_for_rl_observation=false`、`ready_for_formal_promotion=false`。

- Docker 验收结果：
  - `py_compile` 通过。
  - `ruff check` 通过。
  - `pytest` 通过，结果 `20 passed`；仅第三方 `requests` 依赖版本 warning。
  - `git diff --check` 无输出，通过。

- no-write 读数：
  - `review_version=location_axis_rl_observation_contract_precheck_review_v1`。
  - `status=precheck_ready_but_blocked_research_only`。
  - 候选 observation 字段只有 `drawdown_from_60d_high / rally_from_60d_low / location_axis_bucket_onehot_or_ordinal_draft / deep_drawdown_flag`。
  - `future_20d_return / future_20d_max_drawdown` 只在 `validation_only_fields`，未进入候选 observation 字段。
  - 当前阻断为 `formal_feature_set_version_not_defined / observation_contract_not_defined / offline_rl_ablation_missing`。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练。
  - 不改变 RL observation、feature names、reward、action、label 或训练 schedule。
  - 不影响交易计划、订单、仓位和 Team Gate。
  - 不写新增正式 latest/history/manifest；只读 diagnostics 和本文档消费。

- 下一步建议：
  - 推荐方案（最省心）：按该预评审设计 paired-control 离线 RL ablation，只比较“当前 observation”与“当前 observation + 位置轴草案字段”，仍不写交易。
  - 备选方案（更强但更复杂）：先做位置轴 × 趋势轴交叉分层，再决定消融字段是否包含交叉桶；代价是样本更稀疏，验证周期更长。

## 五轴主线：MarketEnv 五轴准确率总验收读板（北京时间 2026-05-05）

- 结论小结：
  - 已新增 `market_env_five_axis_acceptance_review`，把趋势、波动、位置、转折、置信稳定五轴统一拉回“环境状态判断准不准”的主责验收。
  - 本轮不再把 Team Gate 端到端赚钱结果当作 MarketEnv / SectorEnv 主责结论；未来收益/回撤只作辅助历史验证。
  - SectorEnv 本轮只作为边界摘要，不改 SectorEnv 代码；历史成员不完整时仍不能伪造成旧历史板块真值。

- 我们想做什么：
  - 在模型跑出 MarketEnv 结果后，用已有历史 K 线、状态切换、置信度和板块旁证去验它说得准不准、稳不稳。
  - 人话：先看“市场地图画得对不对”，再谈 RL、仓位和最终赚钱。

- 为什么对炒股赚钱有用：
  - 市场/板块环境是后续 RL、选股、仓位和 Team Gate 的上游地图。
  - 如果地图把震荡说成低波、把下跌说成高波、把拐点漏掉，后面模块很容易学错动作。
  - 但赚钱是多个模块串联结果，本轮只验环境判断本身，不用赚钱结果一票否定或一票放行。

- 流程复杂度自检：
  - 当前流程：已有五轴优先级、趋势/转折主线、位置轴验证、置信漏斗和 observation 候选。
  - 新增内容：只在同一 MarketEnv validation payload 增加一个总验收读板，并在 diagnostics short payload 暴露。
  - 防止的真实风险：继续围绕单个低波/位置子桶扩写，忘记 MarketEnv / SectorEnv 主责是准确描述环境状态。
  - 更小替代：只在本文档人工总结；不选，因为无法由单测守住五轴齐全和禁止接线边界。
  - 退出条件：五轴总验收稳定覆盖后，后续每轮只修最高 blocker；若连续只增加说明没有指标变化，停止扩写材料。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只验 MarketEnv 已输出状态是否能被历史事实支持。
  - 谁生产它：`generate_market_env_validation_report` 的只读 validation 层。
  - 谁消费它：diagnostics no-write 和本修复文档；正式训练/RL/交易不消费。
  - 失败时如何回退：输出 research-only blocker，不 fallback 成可用 observation 或交易信号。
  - 版本与产物如何追踪：新增字段版本 `market_env_five_axis_acceptance_review_v1`；不写新增正式 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：五轴证据分散在多个 MarketEnv validation review。
  - 目标结构：新增统一总验收读板，按五轴分别输出验收状态、主指标、阻断点、是否可接 RL/交易。
  - 迁移动线：五轴总验收 -> 只选最高 blocker 做最小修复 -> 再回到总验收复核。

- 技术军师结论：
  - 支持本轮总验收读板，因为它能防止专项继续走散。
  - 反对现在做位置轴 RL ablation：位置轴虽有历史分层，但整体五轴仍有 4 个轴需要准确性修复。
  - 短期风险：读板被误读为正式准入门禁。
  - 长期风险：若继续用端到端收益评价 MarketEnv，本层问题会被 selector/RL/仓位噪音掩盖。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.market_env_five_axis_acceptance_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_market_env_five_axis_acceptance_review` 并挂到报告顶层。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要透出五轴总验收。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补五轴齐全、只读边界、SectorEnv 不触碰代码和禁止接线断言。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`20 passed`；仅第三方 `requests` 依赖版本 warning。
  - `git diff --check` 无输出，通过。

- no-write 读数：
  - `review_version=market_env_five_axis_acceptance_review_v1`。
  - `status=research_only_needs_axis_accuracy_repair`。
  - 五轴状态：4 个轴为 `research_only_needs_accuracy_repair`，1 个位置轴为 `accuracy_evidence_observed_contract_blocked`。
  - 趋势轴：`semantic_agreement_rate_mean≈0.2447`，阻断 `semantic_agreement_low`。
  - 波动轴：`label_quality_low_volatility_absorption_mismatch_rate_mean≈0.8222`，阻断 `low_volatility_absorption`。
  - 位置轴：`future_20d_location_bucket_spread_validation_only≈0.0412`，阻断 `offline_rl_ablation_missing / observation_contract_not_defined`。
  - 转折轴：`turn_capture_rate_mean≈0.0684`，阻断 `turn_capture_weak / turn_false_positive_high`。
  - 置信稳定轴：`low_confidence_rate_mean≈0.8583`，阻断 `low_confidence_high / short_state_runs`。
  - SectorEnv 边界：`market_sector_framework_status=candidate_observing`，`sector_breadth_crosscheck_signal=YELLOW`，本轮 `touches_sector_env_code=false`。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练。
  - 不改变 RL observation、feature names、reward、action、label 或训练 schedule。
  - 不影响交易计划、订单、仓位和 Team Gate。
  - 不写新增正式 latest/history/manifest。

- 下一步建议：
  - 推荐方案（最省心）：继续围绕 `market_env_five_axis_acceptance_review.top_blockers`，下一轮优先修趋势轴语义一致率或置信稳定轴低置信来源，二选一，不再扩写位置轴 RL 接线。
  - 备选方案（更强但更复杂）：等 SectorEnv 其他任务差异收口后，再做 SectorEnv 自己的五轴映射读板；代价是会碰 SectorEnv validation 代码和 governed-safe 历史边界。

## 五轴主线：置信稳定轴低置信来源修复路线读板（北京时间 2026-05-05）

- 结论小结：
  - 本轮选择先做 `confidence_stability_axis_repair_strategy_review`，不是继续钻单个低置信子桶。
  - 目标是把低置信和短状态段拆成 7 条可执行修复路线：数据追踪、概率校准、标签语义、波动边界、转折上下文、状态稳定、外部旁证。
  - 这张读板是“下一步怎么修”的路线图，不是模型已修好，也不是交易信号。

- 我们想做什么：
  - 用同一次 MarketEnv validation 已有结果，判断低置信主要来自哪里。
  - 人话：先分清是“数据没带来源”“模型概率太平”“标签边界混乱”“市场真在转折附近”，还是“状态一天一变太不稳”。

- 为什么对炒股赚钱有用：
  - 上游市场环境如果长期低置信，后面的 RL、选股、仓位就很难知道该信哪种市场状态。
  - 但本轮不直接比较能不能赚钱；赚钱要经过环境判断、选股、仓位、交易执行多个模块串联，不能把 MarketEnv 自身职责和最终收益混在一起。
  - 本轮只解决“环境判断是否清晰、真实、稳定表达市场状态”。

- 流程复杂度自检：
  - 当前流程：已有置信漏斗、trace 复核、五轴总验收，但缺少“修复路线排序”。
  - 新增内容：只新增一个顶层只读 review 和 no-write 摘要字段；不新增正式产物、不新增调度、不新增门禁。
  - 防止的真实风险：继续围绕单一低波/低置信样本扩写，导致修复方向走散。
  - 更小替代：人工读多个底层字段；不选，因为修复路线需要被单测守住字段和禁止接线边界。
  - 退出条件：读板稳定输出后，下一轮必须选择一条最高证据路线做可验证修复，不能继续只扩写说明。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只评估置信稳定轴低置信来源。
  - 谁生产它：`generate_market_env_validation_report` 的只读 validation 层。
  - 谁消费它：diagnostics no-write 和本文档；正式训练、RL、交易不消费。
  - 失败时如何回退：输出 `no_data` 或 research-only blocker；fallback 若出现只能视为业务能力不可靠证据，不得包装成可交易能力。
  - 版本与产物如何追踪：新增字段版本 `confidence_stability_axis_repair_strategy_review_v1`；不写新增正式 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：低置信证据分散在 `confidence_stability_axis_funnel_review / confidence_system_review / source_traceability_gap_review / market_env_five_axis_acceptance_review`。
  - 目标结构：新增统一修复路线读板，把每条路线的证据率、下一步验收、是否允许改模型写清楚。
  - 迁移动线：修复路线排序 -> 选择最高证据路线 -> 做只读历史验证 -> 通过后再另起 label/feature/model 契约。

- 技术军师结论：
  - 支持先做修复路线读板，因为它能回答“后续 4 个轴怎么优化”，避免钻牛角尖。
  - 反对现在直接调参或把涨跌家数、板块、资金塞进模型；这些数据先当旁证，用来验证环境状态是否真实。
  - 短期风险：读板被误读为已完成修复。
  - 长期风险：若未区分概率校准、标签语义和状态稳定，后面可能用一个参数掩盖多个问题。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.confidence_stability_axis_repair_strategy_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_confidence_stability_axis_repair_strategy_review` 并挂到报告顶层。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要透出该修复路线读板。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补 7 条修复路线、旁证策略、禁止模型/RL/交易接线断言。

- Docker 验收结果：
  - Docker 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - no-write 读数命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --no-write"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`20 passed`；仅第三方 `requests` 依赖版本 warning。
  - `git diff --check` 无输出，通过。

- no-write 读数：
  - `review_version=confidence_stability_axis_repair_strategy_review_v1`。
  - `status=repair_route_observing`。
  - 7 条路线齐全：`data_traceability / probability_calibration / label_semantic_boundary / volatility_boundary / transition_context / state_stability / auxiliary_market_sector_moneyflow_evidence`。
  - 当前推荐修复顺序：先 `data_traceability` 与 `probability_calibration`，再看 `volatility_boundary / label_semantic_boundary / state_stability / auxiliary_market_sector_moneyflow_evidence / transition_context`。
  - 当前最高证据：`data_traceability=1.0`、`probability_calibration=1.0`；说明应先确认 daily facts 的 trace/probability 是否完整，再讨论概率校准或模型边界。
  - `auxiliary_data_policy.validation_only=true`，`direct_model_feature_change_now=false`，`direct_rl_observation_change_now=false`。
  - `model_change_policy.current_model_change_allowed=false`，fallback 若出现只能读作业务能力不可靠证据。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练。
  - 不改变 RL observation、feature names、reward、action、label 或训练 schedule。
  - 不影响交易计划、订单、仓位和 Team Gate。
  - 涨跌家数、板块、资金只作为 validation-only 旁证；不直接进模型或 RL。

- 下一步建议：
  - 推荐方案（最省心）：跑 no-write 摘要后，按 `recommended_repair_sequence[0]` 选择最高证据路线做第一条可验证修复。
  - 备选方案（更强但更复杂）：同时做趋势轴语义错配和置信稳定轴概率校准的双线对照；代价是更耗时，且更容易把职责边界混在一起。

## 五轴主线：trace 与概率校准预检读板（北京时间 2026-05-05）

- 结论小结：
  - 本轮新增 `confidence_probability_trace_precheck_review`，专门回答“先补 trace，还是可以继续做概率过平校准复核”。
  - fallback 不再被当成正常低置信来源；若出现，只能读作模型不可用或业务能力不可靠证据。
  - 这仍是只读 validation，不改模型、不改阈值、不改训练、不接 RL 和交易。

- 我们想做什么：
  - 把 `source_traceability_gap_review` 和 `confidence_system_review` 合成一张预检读板。
  - 人话：先确认每一行 MarketEnv 结果有没有来源、有没有概率向量，再判断概率是不是太平、模型是不是在多个环境之间犹豫。

- 为什么对炒股赚钱有用：
  - 如果 trace 不完整，就分不清低置信是模型真的犹豫，还是 fallback / 缺数据造成。
  - 这种情况下直接调模型、调阈值或接交易，会把“不可靠状态”误当成“市场状态判断”。
  - 本轮收益不是直接赚钱，而是减少后续 RL/交易被脏上游状态误导的风险。

- 流程复杂度自检：
  - 当前流程：已有底层 trace 复核和概率形态审计，但需要人工跨字段判断是否可进入概率校准。
  - 新增内容：只新增一个顶层只读预检 review 和 diagnostics 摘要字段。
  - 防止的真实风险：trace 缺失时继续解释概率过平，或把 fallback 读作正常模型信号。
  - 更小替代：人工看两个 review；不选，因为 fallback 边界需要由单测固定，避免以后被误接。
  - 退出条件：预检稳定后，下一轮必须根据 `status` 做实际修复或停止；不能继续只加读板。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只预检概率校准前置条件。
  - 谁生产它：`generate_market_env_validation_report` 的只读 validation 层。
  - 谁消费它：diagnostics no-write 和本文档；正式训练、RL、交易不消费。
  - 失败时如何回退：输出 `blocked_by_source_trace_gap / trace_complete_with_fallback_reliability_warning / no_data`；不得 fallback 成可用信号。
  - 版本与产物如何追踪：新增字段版本 `confidence_probability_trace_precheck_review_v1`；不写新增正式 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：trace 与概率形态分散在底层字段。
  - 目标结构：新增顶层预检，输出 `trace_gate / probability_calibration_read / fallback_policy_read / by_index`。
  - 迁移动线：trace gate -> fallback 隔离读法 -> 概率校准是否允许 -> 后续再决定是否进入标签/模型契约。

- 技术军师结论：
  - 支持该预检，因为它能阻止“数据来源不明时调模型”的错误路径。
  - 反对现在删除 fallback 或把 fallback 当业务能力；正确做法是先暴露并标记为不可靠，再由正式消费者做降级/阻断设计。
  - 短期风险：预检被误读为模型校准已经完成。
  - 长期风险：如果 fallback 不被隔离，后续所有低置信统计都会混入模型不可用噪音。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.confidence_probability_trace_precheck_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_confidence_probability_trace_precheck_review` 并挂到报告顶层。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 短摘要透出该预检读板。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补 trace gate、概率校准禁止改模型、fallback 不算模型置信、禁止接线断言。

- Docker 验收结果：
  - Docker 静态和单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - no-write 抽读：确认 `confidence_probability_trace_precheck_review_v1`、`trace_gate`、`probability_calibration_read`、`fallback_policy_read` 齐全。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`20 passed`；仅第三方 `requests` 依赖版本 warning。
  - `git diff --check` 无输出，通过。

- no-write 读数：
  - `review_version=confidence_probability_trace_precheck_review_v1`。
  - `status=blocked_by_source_trace_gap`。
  - `trace_gate.status=source_trace_missing`，`index_count=4`，`complete_index_count=0`，`missing_trace_index_count=4`。
  - `trace_complete_enough_for_probability_review=false`，说明当前正式 daily facts 还不能支撑概率过平校准结论。
  - `p90_mean≈0.3568`，但 `probability_top2_margin_mean / probability_normalized_entropy_mean / probability_flat_distribution_rate_mean` 都是 `null`，因为概率向量 trace 缺失。
  - `calibration_review_allowed_now=false`，`model_change_allowed_now=false`，`threshold_change_allowed_now=false`。
  - `fallback_counts_as_model_confidence=false`；fallback 若出现只能视为模型不可用或业务能力不可靠证据。
  - 推荐下一步：先刷新或补齐 daily facts 的 `prediction_source` 与 `probability_distribution`，再谈概率校准。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练。
  - 不改变 RL observation、feature names、reward、action、label 或训练 schedule。
  - 不影响交易计划、订单、仓位和 Team Gate。
  - 不写新增正式 latest/history/manifest。

- 下一步建议：
  - 推荐方案（最省心）：跑 no-write 后，若状态是 `blocked_by_source_trace_gap`，先补/刷新 daily facts trace；若 trace 完整，再推进概率校准只读复核。
  - 备选方案（更强但更复杂）：同时设计正式消费者的 fallback 降级/阻断策略；代价是会碰正式消费链，本轮暂不建议。

## 五轴主线：MarketEnv 正常预测 fallback 链 fail-closed 收口（北京时间 2026-05-05）

- 结论小结：
  - 本轮把 MarketEnv daily facts 与实时 judge 的正常预测 fallback 链收口为 fail-closed。
  - 模型未加载、模型未训练、模型预测失败或特征不可用时，不再生成 `fallback_prediction / fallback_error_default` 这种看似可用的环境判断。
  - 窗口不足的历史起始行只允许标记为 `insufficient_lookback_no_prediction`，不得读作模型置信或交易信号。

- 我们想做什么：
  - 删除“模型不可用时用规则/默认值冒充 MarketEnv 正常判断”的路径。
  - 人话：模型坏了就明确说坏了，不能拿 fallback 当市场环境结论。

- 为什么对炒股赚钱有用：
  - 如果模型失效但系统还输出一个正常环境标签，后面的 RL、选股、仓位会把系统能力缺口当作市场事实。
  - fail-closed 可以让问题尽早暴露，避免把脏环境状态传给交易链路。

- 之前不能输出完整来源和概率向量是否算设计缺失：
  - 结论：算治理缺失。
  - 原因：正式 latest 指向的历史 facts 没有逐行 `prediction_source / probability_distribution`，导致不能区分模型概率低、fallback、还是旧 facts 未刷新。
  - 近期代码已具备新生成 facts 写 trace 字段的能力；本轮进一步删除正常预测 fallback，避免新事实继续混入 fallback 行。

- 流程复杂度自检：
  - 当前流程：有 trace 预检，但运行时仍可能产生 fallback 语义。
  - 新增内容：不新增流程，只把运行时 fallback 变成显式失败，并补契约和单测。
  - 防止的真实风险：fallback 被误读为模型能力或市场环境判断。
  - 更小替代：只在读板里提示 fallback 不可靠；不选，因为生产链仍可能继续生成 fallback 行。
  - 退出条件：正式 daily facts 刷新后，`prediction_source` 不再出现 `fallback_*`，且 trace 预检可进入概率校准复核。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只改模型不可用时的运行时行为。
  - 谁生产它：`MarketEnvJudgeService._predict_with_model` 仍是唯一正常预测来源。
  - 谁消费它：`market_env_daily_facts`、MarketEnv validation、后续 RL/交易只应消费模型成功输出或显式失败状态。
  - 失败时如何回退：不回退成可用环境判断；直接 fail-closed，由调用方暴露失败。
  - 版本与产物如何追踪：不写新增正式 latest/history/manifest；契约写入 `PROJECT_CONTRACTS.md`，单测固定行为。

- 架构设计师结论：
  - 当前结构：`daily_facts_runtime` 与 `market_env_judge_service_heavy_mixin` 都有 fallback 预测路径。
  - 目标结构：正常主链只允许 `_predict_with_model` 成功输出；失败即显式失败。
  - 迁移动线：删除运行时 fallback 调用 -> 更新置信来源读法 -> 单测固定 fail-closed -> 后续刷新 facts trace。

- 技术军师结论：
  - 支持删除 fallback 正常判断地位，因为 fallback 代表业务能力不可靠。
  - 风险：正式 latest 旧历史 facts 仍缺 trace，刷新前 validation 仍会显示 `blocked_by_source_trace_gap`。
  - 替代方案：先只读标记 fallback 不可靠；已不采用，因为用户明确要求安全删除 fallback 链。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_daily_facts` fail-closed 契约。
  - `zservices/market_env/daily_facts_runtime.py`：删除模型不可用时 `_fallback_prediction` 调用；预测失败直接失败；窗口不足行改为 `insufficient_lookback_no_prediction`。
  - `zservices/market_env/market_env_judge_service_heavy_mixin.py`：删除 `_fallback_prediction` 方法和预测失败/模型未加载时的 fallback 调用。
  - `zservices/market_env/validation_report_service.py`：更新置信来源读法为 `_predict_with_model only / fail-closed`。
  - `tests/unit/zservices/test_market_env_training_runtime.py`：补 daily facts 无模型时 fail-closed 单测，并更新允许来源。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：更新置信来源断言。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/daily_facts_runtime.py zservices/market_env/market_env_judge_service_heavy_mixin.py zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/test_market_env_training_runtime.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/daily_facts_runtime.py zservices/market_env/market_env_judge_service_heavy_mixin.py zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/test_market_env_training_runtime.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/test_market_env_training_runtime.py tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`35 passed`；仅第三方 `requests` 依赖版本 warning。
  - `git diff --check` 无输出，通过。

- no-write 读数：
  - `confidence_probability_trace_precheck_review.status=blocked_by_source_trace_gap`。
  - `complete_index_count=0`，`missing_trace_index_count=4`，说明正式 latest 旧 facts 仍未刷新 trace。
  - `runtime_source=daily_facts_runtime uses _predict_with_model only; model unavailable or predict failure is fail-closed.`。
  - `fallback_confidence_source=disabled_for_market_env_daily_facts_mainline`。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不改变训练 target，不改变 RL observation/reward/action/label。
  - 不直接改变交易计划、订单、仓位或 Team Gate。
  - 会改变 MarketEnv 运行时失败语义：模型不可用时不再产出 fallback 环境判断，而是显式失败。
  - 不写新增正式 latest/history/manifest。

- 下一步建议：
  - 推荐方案（最省心）：刷新正式 `market_env_daily_facts`，让 4 个指数 facts 带上 `market_env_prediction_source=model_predict_proba` 和概率向量，再复跑 validation。
  - 备选方案（更强但更复杂）：补正式消费者的模型失败阻断/人工复核读法；代价是会碰交易计划或 Team Gate 消费链，本轮不建议直接推进。

## 五轴主线：正式 daily facts trace 刷新与旧 cache 护栏（北京时间 2026-05-05）

- 结论小结：
  - 本轮把 4 个指数的正式 `market_env_daily_facts` 重新生成到既有路径，并补齐逐行来源与概率向量。
  - 同时修复一个旧 cache 复用缺口：旧 CSV 即使缺 `market_env_prediction_source / market_env_probability_distribution_json`，过去也可能被判定为 `up_to_date`。
  - 现在缺来源或概率向量会触发全量重建，避免旧 facts 冒充可校准模型输出。

- 我们想做什么：
  - 让 MarketEnv 每一行判断都能说明“是不是模型预测、概率向量是什么、有没有 fallback”。
  - 人话：先把市场环境判断的来源账本补齐，再谈模型概率准不准。

- 为什么对炒股赚钱有用：
  - 这一步不直接验证赚钱，也不应该用单模块直接对比赚钱。
  - 它解决的是上游环境状态可信度：如果市场环境本身来源不清，后续 RL、选股、仓位再复杂也可能被错误状态带偏。

- 流程复杂度自检：
  - 当前流程：已有 daily facts 生成、source trace validation 和概率预检。
  - 新增内容：只新增一处旧 cache 复用护栏和一条单测；不新增路径、不新增门禁、不新增消费者。
  - 防止的真实风险：旧 CSV 缺 trace 却被当成 ready，导致概率校准读板继续 blocked 或误读。
  - 更小替代：手动删除旧 CSV 后重跑；不选，因为以后同类旧 cache 仍会复发。
  - 退出条件：`trace_gate.status=complete` 且 fallback 样本为 0 后，不再继续扩写 trace 材料，转入概率校准只读复核。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；使用正式 active 模型 `kmeans_transformer_20260503_034012_e8fac2d9_b6515ce7` 重新产出 daily facts。
  - 谁生产它：`zservices/market_env/daily_facts_runtime.py::refresh_market_env_daily_facts_for_model`。
  - 谁消费它：MarketEnv validation 与后续只读诊断；本轮不改变 RL、交易、仓位或 Team Gate 消费。
  - 失败时如何回退：不 fallback；模型不可用或预测失败即 fail-closed。
  - 版本与产物如何追踪：继续写既有 `runtime_data/market_env_daily_facts_last.json` 与 `runtime_data/market_env_daily_facts/*.csv`，不新增 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：daily facts pointer 指向 CSV；刷新函数可复用同模型同 lookback 的旧 CSV。
  - 目标结构：旧 CSV 必须同时具备模型特征列、来源列、概率向量列，才算可复用。
  - 迁移动线：契约补齐旧 cache 复用条件 -> runtime 增加 provenance columns 检查 -> 单测固定 -> 正式刷新 -> validation no-write 验收。

- 技术军师结论：
  - 支持本轮小修，因为它产生可验证状态变化：trace 从缺失变为完整。
  - 反对现在直接改模型、调阈值或接交易，因为 validation 显示下一层问题是概率分布偏平，需要先只读校准复核。
  - 短期风险：刷新正式 latest 会改变 validation 读数；已用 no-write validation 复核。
  - 长期风险：如果不加旧 cache 护栏，未来模型版本未变但 schema 治理字段变化时，仍可能复用脏 CSV。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补充 `market_env_daily_facts` 复用旧 CSV 的 provenance 列完整性契约。
  - `zservices/market_env/daily_facts_runtime.py`：新增 `MARKET_ENV_DAILY_FACTS_PROVENANCE_COLUMNS`，缺来源/概率列时 `full_rebuild_missing_provenance_columns`。
  - `tests/unit/zservices/test_market_env_training_runtime.py`：新增旧 CSV 缺 provenance columns 时必须重建的单测。
  - `runtime_data/market_env_daily_facts_last.json` 与 4 个 CSV：按既有正式路径刷新；未新增正式路径。

- 执行命令与刷新结果：
  - active context 命令：`docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... resolve_active_market_env_model_context ... PY"`。
  - 结果：`status=ready`，`source=formal_pointer`，模型版本 `kmeans_transformer_20260503_034012_e8fac2d9_b6515ce7`。
  - 正式刷新命令：`docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... refresh_market_env_daily_facts_for_model ... PY"`。
  - 结果：4 个指数均 `status=ready`，`refresh_mode=full_rebuild_missing_provenance_columns`，`trade_date_max=2026-04-30`。

- 刷新后抽查读数：
  - 指数：`000001.SH / 000300.SH / 000905.SH / 000852.SH`。
  - 每个指数：`rows=837`，`model_predict_proba=818`，`insufficient_lookback_no_prediction=19`。
  - 每个指数：`prob_non_empty_rate≈0.9773`；窗口不足的 19 行不强行预测，不读作模型置信。

- no-write validation 读数：
  - `confidence_probability_trace_precheck_review.status=trace_complete_probability_calibration_observing`。
  - `trace_gate.status=complete`，`index_count=4`，`complete_index_count=4`，`missing_trace_index_count=0`。
  - `fallback_sample_count=0`，`model_predict_proba_sample_count=3272`，`model_predict_proba_sample_rate≈0.9773`。
  - `calibration_review_allowed_now=true`，但 `model_change_allowed_now=false`，`threshold_change_allowed_now=false`。
  - 概率形态：`p90_mean≈0.3570`，`top2_margin_mean≈0.0680`，`normalized_entropy_mean≈0.6252`，`flat_distribution_rate_mean≈0.7524`。
  - 人话：来源已经补齐；下一步看到的是“模型概率偏平、区分度弱”，只能先做只读校准复核。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改训练 target、feature profile、label 或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 会刷新正式 MarketEnv daily facts 产物本身；刷新内容只补齐来源/概率 trace，并继续 fail-closed 禁止 fallback 当正常信号。

- 下一步建议：
  - 推荐方案（最省心）：围绕 `fix-menv-1.md` 继续做“概率过平校准只读复核”，先解释为什么 75% 左右样本概率偏平，再决定是否需要模型/标签层方案。
  - 备选方案（更强但更复杂）：同时引入 SectorEnv、涨跌家数、资金等旁证做五轴交叉验证；代价是影响面更大，必须保持 validation-only，不能直接塞进模型或 RL。

## 五轴主线：概率过平校准只读复核（北京时间 2026-05-05）

- 结论小结：
  - 本轮新增 `confidence_probability_flatness_calibration_review`，专门解释 MarketEnv 概率为什么偏平。
  - 当前真实 4 指数读数显示：trace 完整、fallback 为 0，概率偏平主因不是来源缺失，而是模型在几个环境标签边界上区分度弱。
  - 这仍是 validation-only；不改模型、不改标签、不改阈值、不接 RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 把“概率偏平”拆成几个可验证原因：trace 缺口、fallback 可靠性、模型概率区分度、标签对边界混杂、正式标签与 K 线语义代理错配、置信校准误差。
  - 人话：不是只说“模型没信心”，而是说明“它主要在哪些环境之间分不清”。

- 为什么对炒股赚钱有用：
  - 这一步仍不直接评价赚钱。
  - 它服务于环境判断主责：市场环境如果对“低波、下跌、震荡”等状态分不清，后续交易系统就不该把它当确定信号。
  - 先把不确定来源说清楚，后续 RL/交易计划才知道哪些环境字段可用、哪些只能降权或观察。

- 流程复杂度自检：
  - 当前流程：trace 已补齐，预检允许继续做概率校准观察。
  - 新增内容：一个顶层只读 review、一段 diagnostics no-write 摘要透出、一条单测；不新增产物路径、不新增调度、不新增门禁。
  - 防止的真实风险：看到 `flat_distribution_rate≈0.75` 后直接调模型、调阈值或接交易，误把标签边界问题当交易参数问题。
  - 更小替代：人工读 `confidence_system_review` 里的 top pair；不选，因为容易遗漏“trace/fallback 已排除”这个前提。
  - 退出条件：若下一轮仍只增加读板而没有形成可验证修复动作，应停止扩写，转入候选标签边界或概率校准实验设计。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只复核已有 active 模型输出概率形态。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write 和 `fix-menv-1.md`；正式训练、RL、交易不消费。
  - 失败时如何回退：trace 不完整则 `blocked_by_trace_gap`；fallback 出现则 `blocked_by_fallback_reliability`；不得包装成正常模型信号。
  - 版本与产物如何追踪：新增字段版本 `confidence_probability_flatness_calibration_review_v1`；不写新增 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：概率形态散落在各指数 `probability_distribution_shape_review` 和跨指数 `confidence_system_review`。
  - 目标结构：顶层输出 `calibration_axis_read / dominant_flatness_drivers / top_flat_label_pair_rows / top_flat_semantic_pair_rows / by_index`。
  - 迁移动线：trace precheck 放行 -> flatness review 解释主因 -> 下一步决定是否进入标签边界或概率校准候选实验。

- 技术军师结论：
  - 支持本轮小改，因为它把“概率偏平”从一个笼统现象拆成可验证原因。
  - 反对现在直接调模型参数、训练 target 或交易阈值；证据显示边界集中在标签对和语义代理错配上，应先只读复核边界。
  - 短期风险：读板被误读成模型修复完成。
  - 长期风险：如果不区分概率校准和标签语义，后面可能用阈值掩盖标签边界问题。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.confidence_probability_flatness_calibration_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_confidence_probability_flatness_calibration_review` 并挂到报告顶层。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 摘要透出该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补只读边界、禁止改模型/阈值/训练 target、禁止接 RL/交易/Team Gate 断言。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`20 passed`；仅第三方 `requests` 依赖版本 warning。

- no-write 读数：
  - `review_version=confidence_probability_flatness_calibration_review_v1`。
  - `status=flat_probability_boundary_review_needed`。
  - `trace_complete=true`，`fallback_sample_rate=0.0`。
  - `probability_flat_distribution_rate_mean≈0.7524`。
  - `probability_top2_margin_mean≈0.0680`，说明第一名和第二名环境概率差距很小。
  - `p90_mean≈0.3570`，说明即使高分位样本，模型最高概率也不高。
  - `confidence_ece_proxy_mean≈0.0604`，置信误差不是最大主因。
  - 主要标签对：`low_volatility -> trend_down` 614、`low_volatility -> neutral` 497、`trend_down -> low_volatility` 346。
  - 主要正式标签/K 线语义代理错配：`low_volatility -> neutral` 590、`trend_down -> high_volatility` 234、`low_volatility -> trend_down` 177。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写新增正式 latest/history/manifest。

## 路线切换：RL Raw Facts 环境输入设计（北京时间 2026-05-07）

- 我们想做什么：
  - 停止继续推进 `MarketStateLayeredShadow v0 -> P1/P2`、趋势 override 和 `SectorEnv governed-safe samples v0` 作为状态路线。
  - 新路线改为 `docs/architecture/RL_RAW_FACTS_ENV_INPUT_DESIGN.md`：把更可靠、可追溯的原始市场/板块事实喂给 RL。
- 为什么要做：
  - MarketEnv / SectorEnv 状态中间层已经证明不稳定；继续把不可靠状态做成人话读板，容易让交易系统误以为“市场看清了”，最终误导买卖节奏和仓位。
  - 对赚钱更直接的做法是让 RL 在真实 OHLCV、市场广度、板块行情、资金流、组合事实上学习，而不是强迫本项目先输出一个未验证可靠的市场/板块状态。
- 调研结果：
  - 检索关键词：`MarketStateLayeredShadow`、`trend_override`、`market_state_layered_shadow`、`market_env_trend_override_candidate`、`governed-safe`、`sector_env_governed_safe`、`p1_metric_draft_review`、`score_ema3_ema5_raw_v1`、`build_trading_env_observation_contract`、`D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES`。
  - 关键命中摘要：
    - `README.md` 已记录 P1 少于两项胜出必须停止。
    - `PROJECT_CONTRACTS.md` 已禁止分层、趋势 override、SectorEnv 样本接 RL / 交易 / 仓位。
    - `trader_stable_observation.py` 是当前 RL observation 字段清单入口。
    - `market_env_contracts.py` 定义当前 MarketEnv 概率 14 字段。
    - `model_version_contracts.py` 固定当前正式 schema 为 `d1_observation_v9_sector13`。
    - `tests/zservices/training/test_rl_training_env_enable_fundamental.py` 锁定 sector13 / market14 observation 契约。
    - `tests/unit/zservices/test_rl_serving_runtime.py` 锁定 serving 签名和 observation 兼容。
    - `123p0.txt` 认可 P0 工程隔离，但指出硬编码规则没有解决根因。
    - 未在仓库定位到 `市场状态建议-1/2/3/4/5` 原文，不能伪造已采纳结论。
  - 本次性质：替换路线；先替换项目设计入口，不直接改正式训练代码。
- 架构师结论：
  - 当前结构：`MarketEnv/SectorEnv 状态读板 -> 只读验证/部分正式 observation 字段 -> RL`。
  - 目标结构：`原始准确 facts -> RL observation v10 -> 正式 RL 训练 -> offline_eval / promotion_evidence 验收`。
  - 迁移动线：先写设计 SSOT，再定义 v10 observation，再改 builder 和版本契约，最后安排 RL 正式训练；旧 shadow 状态路线只保留护栏和历史解释。
- 技术军师结论：
  - 支持停止状态分类路线；反对继续用 P0.7、阈值 sweep、分层字段补丁拖延。
  - 短期风险：直接改 observation 会让新 RL 训练结果不可与 v9 硬续训，必须显式新 schema 和回退。
  - 长期风险：如果 v10 只是把旧状态换名，仍会臃肿；必须用测试禁止状态结论回流。
  - 可落地替代：若 v10 正式训练失败，保留 v9 incumbent，不清空上一版模型。
- 代码执行动作：
  - 新增 `docs/architecture/RL_RAW_FACTS_ENV_INPUT_DESIGN.md`。
  - 更新 `README.md` 快速入口和 Market/Sector 归档附近的新路线指针。
  - 更新 `docs/architecture/PROJECT_CONTRACTS.md`，固定 raw facts to RL 新路线边界。
  - 本轮不删除文件、不改 RL observation、不跑训练。
- 做完如何判断有没有用：
  - 短期：后续 AI 能从新文档知道 MarketEnv / SectorEnv 状态路线已停止，下一步应做 v10 raw facts observation。
  - 中期：v10 manifest 能清楚写出字段、版本、生产者、消费者和回退。
  - 最终：RL 正式训练后看 `offline_eval / promotion_evidence / phase25`，而不是继续看 MarketEnv 五轴是否变好。
- 下一步建议：
  - 推荐方案：进入 P1，设计 `d1_observation_v10_raw_env_facts` 字段清单和测试守卫。
  - 备选方案：先等待用户补充 `市场状态建议-1/2/3/4/5` 原文，再补采纳矩阵；代价是路线切换会暂停。
  - 停止条件：如果 P1 不能产生 observation 行为变化，只是在继续扩写说明，则停止文档扩写，转最小代码闭环。

## 五轴主线：概率状态与单标签状态统一方向只读契约（北京时间 2026-05-06）

- 结论小结：
  - 当前 MarketEnv 确实存在“概率状态”和“标签状态”两种表达，但不是两套完全独立系统。
  - 概率分布来自模型输出和 daily facts 留痕；`market_environment / market_environment_code` 是单标签摘要，并仍被 RL/LGBM 等正式链路消费。
  - 推荐统一方向不是删除其中一种，而是统一层级：`probability_distribution + five_axis_facts` 作为 canonical state，`market_environment` 作为 derived / legacy-compatible summary。
  - 本轮新增 `market_env_axis_probability_contract_design_review`，只读设计，不改变正式训练、RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 先把“市场状态到底以概率为主还是标签为主”说清楚。
  - 人话：以后不要让一个单标签同时承担趋势、波动、转折、置信稳定等多种含义；用概率表达不确定性，用五轴表达具体市场状态。

- 为什么对炒股赚钱有用：
  - 这一步仍不直接证明赚钱。
  - 它降低的是上游状态表达错误：如果市场状态只有一个标签，RL、选股、仓位可能把“模型不确定”误读成“明确低波/震荡/下跌”。
  - 概率 + 五轴更适合表达真实市场不确定性，后续模块才更容易按不同风险环境做决策。

- 流程复杂度自检：
  - 当前流程：已有 `market_env_input_probability_consistency_review` 说明概率分布存在，但正式 D1 RL 不读完整概率向量。
  - 新增内容：只新增一个 validation-only 设计读板和契约段；不新增模块、不新增数据源、不改 schema、不写 latest/history、不改调度。
  - 防止的真实风险：直接删 `market_environment_code` 会破坏正式消费者；直接把概率向量塞进 RL 会改变 observation schema。
  - 更小替代：只在回复里说明统一方向；不选，因为无法被测试和 no-write 固定。
  - 退出条件：若离线消融不能证明概率 + 五轴候选优于或不弱于单标签基线，继续保留当前正式标签消费口径。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只设计未来 MarketEnv 状态契约；候选方向是概率分布表达不确定性，五轴事实表达趋势、波动、位置、转折、置信稳定。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工评审；正式训练、RL、交易不消费。
  - 失败时如何回退：继续使用当前正式 `market_environment_code / market_env_confidence / risk / trend / volatility` 六字段契约。
  - 版本与产物如何追踪：读板版本 `market_env_axis_probability_contract_design_review_v1`；不写新增 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：模型和 facts 有概率分布；正式 D1 MarketEnv 输入仍固定 6 个标签/辅助字段。
  - 目标结构：概率分布 + 五轴事实成为未来 canonical state，单标签降级为派生兼容视图。
  - 迁移动线：只读契约 -> 候选五轴/概率 observation 行 -> 离线消融 -> 新 schema 版本 -> 消费者迁移 -> 单标签降级。

- 技术军师结论：
  - 支持统一语义层级，因为单标签承担多轴职责是当前低置信和语义错配的重要来源。
  - 反对现在一刀切统一正式代码；影响 `D1_MARKET_ENV_FEATURE_NAMES`、RL observation、LGBM 特征、选股特征、交易计划读板和 gating adapter。
  - 短期风险：把“概率为主”误解成“马上加概率向量到正式 RL”。
  - 控制方式：读板固定 `formal_consumers=[]`、`ready_for_formal_promotion=false`、禁止 `daily_facts_schema_change / rl_observation_space_change / lgbm_feature_schema_change`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_axis_probability_contract_design_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_market_env_axis_probability_contract_design_review` 并挂入现有 report。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补只读边界、双表达结论、canonical 方向和高影响面断言。
  - `fix-menv-1.md`：追加本章节记录。

- 下一步建议：
  - 推荐方案（最省心）：做 validation-only 候选五轴 + 概率 observation 行设计或导出，不接正式训练，用离线消融比较它相对单标签基线是否改善四个较差轴。
  - 备选方案（更强但更复杂）：同步纳入 SectorEnv、涨跌家数、资金旁证做概率状态交叉验证；代价是影响面更大，仍必须只读。

## 五轴主线：概率市场候选 observation 行只读读板（北京时间 2026-05-06）

- 结论小结：
  - 用户明确长期偏好：未来只保留概率市场作为主表达，取消标签市场主语义入口。
  - 本轮按最小闭环新增 `market_env_probability_observation_candidate_rows_review`。
  - 它只读展示“概率向量 + 五轴事实”候选 observation 行长什么样；`market_environment` 只作为 legacy 对照，不作为未来主输入。
  - 不改正式 RL、LGBM、训练、交易、仓位或 Team Gate。

- 我们想做什么：
  - 把“未来概率市场替代标签市场”的第一步落成可读样本。
  - 人话：先看到概率市场输入长什么样，再决定下一步怎么拿它和当前标签输入做离线对比。

- 为什么对炒股赚钱有用：
  - 概率市场能表达“不确定”，比单标签更接近真实市场。
  - 如果后续 RL、选股、仓位能读到概率 + 五轴事实，就不容易把“模型没把握”误当成“明确市场状态”。
  - 这一步仍不直接证明赚钱，只为后续更干净的环境输入准备证据。

- 流程复杂度自检：
  - 当前流程：已有只读统一方向设计，但没有候选输入样本。
  - 新增内容：只在同一 validation report 内新增样本读板；不写文件、不新增 CLI、不新增调度、不改 schema。
  - 防止的真实风险：直接删除标签字段会破坏正式消费者；只讨论方向又无法验证候选输入是否可用。
  - 更小替代：继续只写文档；不选，因为不能产生可验证状态变化。
  - 退出条件：如果概率向量覆盖率不足或五轴事实缺口过多，先修 facts 覆盖，不进入正式消费者迁移。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只读候选输入形态。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工评审；正式训练、RL、交易不消费。
  - 失败时如何回退：无概率向量则输出 `probability_distribution_missing`，不 fallback 成标签市场。
  - 版本与产物如何追踪：读板版本 `market_env_probability_observation_candidate_rows_review_v1`；不写 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：正式消费者仍读标签/辅助六字段。
  - 目标结构：概率分布 + 五轴事实成为 MarketEnv canonical state；标签只在迁移期作为 legacy 对照。
  - 迁移动线：候选样本读板 -> 覆盖率检查 -> 离线消融 -> 版本化 RL/LGBM schema -> 消费者迁移 -> 标签主语义退役。

- 技术军师结论：
  - 支持“未来只保留概率市场主表达”，因为它能保留不确定性，避免单标签混合趋势、波动、转折和置信职责。
  - 反对现在物理删除标签市场字段；影响面包括 RL observation、LGBM 特征、选股特征和历史报告。
  - 短期风险：把候选样本误读成正式训练数据。
  - 控制方式：字段固定 `formal_consumers=[]`、`ready_for_formal_promotion=false`、`formal_schema_change=false`、`writes_candidate_artifact=false`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_probability_observation_candidate_rows_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增只读候选行 builder 并挂入现有 report。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补概率覆盖率、样本行、五轴候选事实和 legacy 标签只作对照断言。
  - `fix-menv-1.md`：追加本章节记录。

- 下一步建议：
  - 推荐方案（最省心）：no-write 抽真实读数后，做一个轻量离线消融设计读板，比较当前 6 字段标签输入 vs 概率 + 五轴候选输入对 4 个较差轴的表达改善。
  - 备选方案（更强但更复杂）：先补 SectorEnv、涨跌家数、资金旁证，再一起做概率市场输入候选；代价是数据源更多、治理边界更重。

## 五轴主线：概率市场 vs 标签市场离线消融设计读板（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `market_env_probability_vs_label_offline_ablation_design_review`。
  - 它只定义后续如何比较“当前 6 字段标签输入”和“概率向量 + 五轴事实候选输入”。
  - 本轮不是消融结果，不启动训练，不写候选数据，不改正式 RL/LGBM schema。
  - 评价主线仍是趋势、波动、转折、置信稳定 4 个较差轴，不用最终赚钱结果硬卡 MarketEnv 单模块。

- 我们想做什么：
  - 给“未来只保留概率市场主表达”补一张可执行比较方案。
  - 人话：先定清楚怎么比，后面再跑，不要直接把标签字段删掉或把概率向量塞进正式 RL。

- 为什么对炒股赚钱有用：
  - 如果概率 + 五轴输入能让市场状态更清楚，后续 RL、选股、仓位更可能在正确环境下工作。
  - 但这一步只证明上游环境输入是否更好，不直接证明最终赚钱。

- 流程复杂度自检：
  - 当前流程：已有概率候选 observation 行，但缺少与当前标签输入的比较方案。
  - 新增内容：只在现有 validation report 里新增一个 design review；不新增脚本、不写数据、不跑训练、不改 schema。
  - 防止的真实风险：把概率市场迁移跳过评估，直接破坏正式消费者。
  - 更小替代：只用口头说明怎么比；不选，因为无法被测试和 no-write 固定。
  - 退出条件：若概率覆盖率低于 95%、五轴事实缺口明显、或消融设计必须依赖未来字段进入 observation，则停止。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只设计后续离线消融比较。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工评审；正式训练、RL、交易不消费。
  - 失败时如何回退：若候选数据不足，输出 `blocked_by_probability_candidate_data`，继续使用当前 6 字段标签输入。
  - 版本与产物如何追踪：读板版本 `market_env_probability_vs_label_offline_ablation_design_review_v1`；不写 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：正式消费者读 `current_d1_market_env_6_field_label_contract`。
  - 目标结构：候选输入为 `probability_distribution_plus_five_axis_facts_candidate`。
  - 迁移动线：设计消融 -> no-write/隔离消融读板 -> 按指数/年度评估 -> 版本化 schema -> 消费者迁移 -> 标签主入口退役。

- 技术军师结论：
  - 支持本轮，因为它把“未来只保留概率市场”从方向变成可验收计划。
  - 反对现在跑训练或改正式 schema；当前只有设计和候选行，还没有消融结果。
  - 短期风险：把 design review 误读成已经证明概率输入更好。
  - 控制方式：字段固定 `ready_to_run_training=false`、`ready_to_change_formal_schema=false`、`candidate_dataset_written` 禁止。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增消融设计读板契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_market_env_probability_vs_label_offline_ablation_design_review` 并挂入 report。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补 baseline/candidate、四轴目标、安全底线和禁止正式接线断言。
  - `fix-menv-1.md`：追加本章节记录。

- 下一步建议：
  - 推荐方案（最省心）：下一刀做 isolated/no-write 离线消融读板，不启动训练，只用现有 validation 数据计算新旧输入在 4 个较差轴上的可比指标。
  - 备选方案（更强但更复杂）：先把 SectorEnv、涨跌家数、资金旁证纳入候选输入旁证，再做消融；代价是影响面更大。

## 五轴主线：概率市场 vs 标签市场 no-write 代理消融读板（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `market_env_probability_vs_label_offline_ablation_readout_review`。
  - 它只用现有 validation 数据做轻量代理比较：当前 `market_environment` 标签输入 vs 概率向量 top1 + 五轴事实候选输入。
  - 它不是正式离线消融结果，不启动训练，不写候选数据，不改正式 RL/LGBM schema。
  - 目标仍是趋势、波动、转折、置信稳定 4 个较差轴；不把最终赚钱结果作为本层硬门禁。

- 我们想做什么：
  - 在不改正式链路的前提下，先看概率市场候选是否有进入更正式隔离实验的价值。
  - 人话：先用现有数据做一次小型对照体检，不急着改训练或正式输入。

- 为什么对炒股赚钱有用：
  - 如果概率市场候选在语义错配、波动边界、短状态段和置信表达上更好，后续 RL/选股/仓位更可能用对市场环境。
  - 如果读板显示候选没有改善，就能及时停住，避免把不成熟输入接到正式交易链。

- 流程复杂度自检：
  - 当前流程：已有消融设计，但没有任何可比读数。
  - 新增内容：只在现有 validation report 中新增 readout；不新增脚本、不写文件、不跑训练、不改 schema。
  - 防止的真实风险：把“设计已就绪”误读成“概率输入已经更好”。
  - 更小替代：只看样本行覆盖率；不选，因为覆盖率不能说明四轴表达是否改善。
  - 退出条件：如果代理读板明显不改善或恶化，先改候选输入定义，不进入正式离线实验。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只做现有 validation 数据上的代理对照。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工评审；正式训练、RL、交易不消费。
  - 失败时如何回退：无候选样本则 `no_candidate_rows`，继续使用当前正式标签输入。
  - 版本与产物如何追踪：读板版本 `market_env_probability_vs_label_offline_ablation_readout_review_v1`；不写 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：baseline 是 `market_environment` 当前标签，candidate 是概率分布 top1 代理 + 五轴事实。
  - 目标结构：先用代理指标判断候选是否值得进入 isolated offline experiment。
  - 迁移动线：代理读板 -> 隔离正式消融 -> schema 版本化 -> 消费者迁移 -> 标签主入口退役。

- 技术军师结论：
  - 支持本轮，因为它产生可验证状态变化，而不是继续堆说明。
  - 反对把本轮结果当正式消融或训练证据；它只是 no-write 代理对照。
  - 短期风险：概率 top1 仍是标签化代理，可能低估概率分布完整向量的价值。
  - 控制方式：字段固定 `readout_is_formal_ablation_result=false`、`formal_consumers=[]`、`candidate_dataset_written` 禁止。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 no-write 代理消融读板契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_market_env_probability_vs_label_offline_ablation_readout_review` 并挂入 report。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补 baseline/candidate 指标、delta rows、verdict 和禁止接线断言。
  - `fix-menv-1.md`：追加本章节记录。

- 下一步建议：
  - 推荐方案（最省心）：根据 no-write 真实读数决定是否进入隔离正式消融；若候选代理没有改善，先修候选输入定义，不跑训练。
  - 备选方案（更强但更复杂）：把完整概率向量而不是 top1 标签代理用于隔离消融，这更接近“只保留概率市场”的长期目标，但需要新增隔离数据构造和更严格 schema 版本设计。

## 概率市场统一表达：标签市场退役影响面审计（北京时间 2026-05-06）

- 结论小结：
  - 用户明确要求：推进五轴改善前，先把市场状态用统一方式说清楚，聚焦用概率市场表达取代标签市场表达。
  - 本轮新增 `probability_market_unification_migration_audit_review`。
  - 结论支持长期方向：概率市场应成为目标主表达，标签市场不应继续作为主语义。
  - 但当前不能直接物理删除标签市场契约/字段，因为 RL、LGBM、选股、daily facts、交易计划读板和测试仍在正式消费。

- 我们想做什么：
  - 把“删除标签市场相关契约、脚本、代码、测试、文档描述”的影响面先分层。
  - 人话：哪些能马上清，哪些必须先迁移消费者，哪些现在删会把正式链弄断。

- 为什么对炒股赚钱有用：
  - 市场状态如果有两套主表达，会让 RL、选股、仓位读到不一致环境。
  - 先统一成概率市场，有助于表达真实不确定性，减少单标签误导。
  - 但如果直接删正式字段，会造成训练/特征链断裂，风险大于收益。

- 流程复杂度自检：
  - 当前流程：已有概率候选、代理消融和统一方向设计，但还没有删除/迁移影响面清单。
  - 新增内容：只在 validation report 增加 migration audit；不删除字段、不改 schema、不迁移消费者、不跑训练。
  - 防止的真实风险：把“长期目标正确”误操作成“现在可以物理删除正式标签字段”。
  - 更小替代：只在回复里说明不能删；不选，因为后续开发需要可测试、可追踪的迁移清单。
  - 退出条件：如果下一步仍不能产生消费者迁移或文档清理，就停止继续扩写，改做具体 batch。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只审计概率市场统一表达的迁移影响面。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工评审；正式训练、RL、交易不消费。
  - 失败时如何回退：继续保留当前 6 字段标签契约，直到概率向量消费者迁移完成。
  - 版本与产物如何追踪：读板版本 `probability_market_unification_migration_audit_review_v1`；不写 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：`D1_MARKET_ENV_FEATURE_NAMES` 固定 6 个标签/辅助字段，daily facts 同时写标签字段和 probability distribution。
  - 目标结构：`probability_distribution` 成为 canonical state；标签字段只在迁移期作为 formal compatibility，之后退役。
  - 迁移动线：batch 0 文档主语义清理 -> batch 1 并行概率契约 -> batch 2 迁移 RL/LGBM/选股消费者 -> batch 3 标签字段降级 legacy -> batch 4 物理删除。

- 技术军师结论：
  - 支持长期删除标签市场主表达。
  - 反对当前直接删 `market_environment_code / D1_MARKET_ENV_FEATURE_NAMES`，因为正式消费者仍在读。
  - 当前可做：清理文档里把标签市场描述成正式主语义的旧口径；新增并行概率 observation 契约。
  - 当前不可做：删除 daily facts 标签字段、删除 RL/LGBM 标签特征、删除测试锁定前未迁移消费者。

- 当前正式标签消费者：
  - `share/contracts/market_env_contracts.py::D1_MARKET_ENV_FEATURE_NAMES`。
  - `strategies/ai_traders/trader_stable_observation.py`。
  - `zservices/training/rl_training_runtime_market_env.py`。
  - `zservices/training/lgbm_training_runtime.py`。
  - `share/utils/stock_selection_features_v2.py`。
  - `zservices/market_env/daily_facts_runtime.py`。
  - trading plan / preflight 读板和相关测试。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增迁移审计契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_probability_market_unification_migration_audit_review` 并挂入 report。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补目标契约、正式消费者、删除 batch 和阻断断言。
  - `fix-menv-1.md`：追加本章节记录。

- 当前文档口径：
  - 概率市场 `probability_distribution` 是目标主表达。
  - `market_environment_code / market_environment` 等标签字段只作为迁移期兼容输入或历史对照。
  - 未完成 batch 2 消费者迁移前，不得物理删除标签字段或把其继续扩展为 MarketEnv 主语义。

- 下一步建议：
  - 推荐方案（最省心）：继续清理 README / PROJECT_CONTRACTS / fix-menv-1 中同类旧口径；只改文档，不改代码行为。
  - 备选方案（更强但更复杂）：做 batch 1 并行概率 observation 契约草案，定义未来 RL/LGBM/选股要读的完整概率向量字段；代价是会进入更大 schema 设计。

## 概率市场统一表达：batch 1 并行概率 observation 契约草案（北京时间 2026-05-06）

- 结论小结：
  - 本轮完成 batch 1 的最小契约草案。
  - 候选契约 ID 固定为 `market_env_probability_distribution_plus_five_axis_facts_candidate_v1`。
  - 它只定义未来 RL/LGBM/选股如何读取“完整概率向量 + 五轴事实”；不迁移正式消费者、不改训练、不删除当前 6 个兼容字段。

- 我们想做什么：
  - 把“未来用概率市场取代标签市场”的下一步输入边界说清楚。
  - 人话：先规定未来该吃哪些字段、怎么留痕、什么时候升级 schema，避免后续开发各自拼一套概率输入。

- 为什么对炒股赚钱有用：
  - 市场状态用完整概率向量表达，可以保留“不确定性”，比单一标签更不容易误导 RL、选股和仓位。
  - 五轴事实能把趋势、波动、位置、转折和置信稳定拆开，让后续模块更容易知道“这是什么盘面、这个判断靠不靠谱”。
  - 但本轮仍不证明能赚钱，只是为后续更干净的离线对比和消费者迁移做基础。

- 流程复杂度自检：
  - 当前流程：已有概率候选行、no-write 代理消融和迁移审计，但缺少未来 observation 字段契约。
  - 新增内容：只补 `PROJECT_CONTRACTS.md / README.md / fix-menv-1.md` 文档契约；不新增脚本、不改代码、不写产物、不跑训练。
  - 防止的真实风险：后续直接把概率向量塞进正式 RL，或不同消费者各自定义概率字段顺序。
  - 更小替代：只在回复里说明字段；不选，因为无法成为后续开发共同口径。
  - 退出条件：若下一步不能进入隔离离线对比或消费者迁移设计，停止继续扩写文档。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只定义未来 observation 候选契约。
  - 谁生产它：未来仍由 `market_env_daily_facts` 解引用 CSV 供给概率分布和五轴事实；本轮只写契约。
  - 谁消费它：当前只有文档和人工评审；正式 RL、LGBM、选股、交易计划不消费。
  - 失败时如何回退：继续使用当前 `D1_MARKET_ENV_FEATURE_NAMES` 六字段兼容输入。
  - 版本与产物如何追踪：未来若接 RL 必须新增 `observation_schema_version`，并在 manifest 写 `market_env_probability_label_order / probability_distribution_available_rate / probability_distribution_source_column`；本轮不写 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：正式 D1 observation 仍读 6 个 MarketEnv 兼容字段。
  - 目标结构：候选 schema 读取完整概率向量 + 五轴事实，标签字段仅作 legacy 对照。
  - 迁移动线：batch 1 契约草案 -> 隔离离线对比 -> schema 版本化 -> RL/LGBM/选股消费者迁移 -> 标签字段降级和物理删除。

- 技术军师结论：
  - 支持本轮，因为它把未来迁移的字段、顺序、留痕和禁止项先固定住。
  - 反对当前接正式训练；还没有完整概率向量离线对比，也没有 schema 版本。
  - 短期风险：把候选契约误读成正式可消费字段。
  - 控制方式：文档明确 `未接线 / 不迁移消费者 / 不删除兼容字段 / 不写正式产物`。

- 契约要点：
  - 概率主字段来自 `market_env_probability_distribution_json` 解包后的完整概率向量。
  - 未来 observation 必须固定 label 顺序，并在 manifest 留痕。
  - 五轴事实只能使用同日或过去事实；future return / drawdown 只能 validation-only。
  - 当前 6 个兼容字段继续保留到 batch 2 消费者迁移完成。
  - 若进入 RL observation，必须新增 `observation_schema_version`；同候选 schema 内的小配方变化至少更新 `feature_set_id`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增候选契约草案。
  - `README.md`：补 RL 段简短入口。
  - `fix-menv-1.md`：追加本章节记录。
  - 无代码行为修改。

- 下一步建议：
  - 推荐方案（最省心）：做隔离离线对比设计，专门比较“完整概率向量 + 五轴事实”相对当前 6 字段兼容输入是否改善 4 个较差轴。
  - 备选方案（更强但更复杂）：先写一个只读 schema sample exporter，把候选字段展开成 tmp 样本文件；代价是会多一个临时产物，需要清理和留痕规则。

## 概率市场统一表达：统一闭环审计（北京时间 2026-05-06）

- 结论小结：
  - 用户明确调整顺序：先完成市场标签方式统一为概率市场表达，再继续五轴改善，最后才考虑 RL/LGBM/选股消费。
  - 本轮扩展 `probability_market_unification_migration_audit_review.unification_closure_audit`。
  - 真实状态应读作：`probability_expression_not_unified_yet`，所以当前不进入五轴改善、不迁移正式消费者、不删除标签字段。

- 我们想做什么：
  - 把“概率市场统一”拆成可验收闭环，而不是直接跳到五轴或 RL。
  - 人话：先把市场状态到底怎么用概率说清楚，包括字段顺序、缺失怎么办、谁还在读旧标签、manifest 怎么记录。

- 为什么对炒股赚钱有用：
  - 如果上游市场状态表达本身不统一，RL、选股和仓位可能读到互相矛盾的市场环境。
  - 概率表达统一后，后续五轴和训练才是在同一种语言上改进，减少“看似优化、实际脑裂”的风险。

- 流程复杂度自检：
  - 当前流程：已有 batch 0 文档清理和 batch 1 候选契约，但缺少“统一完成了吗”的闭环判断。
  - 新增内容：只在既有 migration audit 里补 `unification_closure_audit`；不新建模块、不新增脚本、不改正式 schema、不写产物。
  - 防止的真实风险：在概率表达未统一时继续做五轴优化或 RL 接线。
  - 更小替代：只在文档里写顺序；不选，因为无法被 no-write 和单测固定。
  - 退出条件：当 label 顺序、缺失策略、manifest 留痕和消费者状态都固定后，该审计可降级为维护检查。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；只审计 MarketEnv 表达层是否统一。
  - 谁生产它：`generate_market_env_validation_report(write=False)` 生产只读审计。
  - 谁消费它：diagnostics、本文档和人工评审；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：继续保留当前 6 个标签兼容字段，不迁移消费者。
  - 版本与产物如何追踪：字段仍属于 `probability_market_unification_migration_audit_review_v1`；本轮不写 latest/history/manifest。

- 当前闭环缺口：
  - `probability_label_order_not_formalized`：概率向量展开前必须固定 label 顺序。
  - `probability_missing_policy_not_formalized_for_consumers`：概率缺失时必须 fail-closed 或 explicit_missing，不能静默 fallback 成标签市场。
  - `formal_consumers_still_read_label_fields`：RL/LGBM/选股/交易计划仍读标签字段。
  - `manifest_probability_trace_not_required_for_consumers`：未来消费者还没有强制记录概率来源、覆盖率和 label 顺序。

- 当前必须保留的兼容字段：
  - `market_environment / market_environment_code`
  - `market_env_confidence`
  - `market_risk_level / market_risk_level_code`
  - `market_trend_direction / market_trend_direction_code / market_trend_strength`
  - `market_volatility_state / market_volatility_state_code`

- 最小验收清单：
  - `probability_distribution` 被文档和契约固定为唯一目标主表达。
  - `market_env_probability_label_order` 固定。
  - 所有活跃消费者要么读概率表达，要么显式标记为 `legacy_compatibility`。
  - 概率缺失处理为 fail-closed 或 explicit_missing，不允许静默标签 fallback。
  - manifest/readout 记录概率来源列、覆盖率和 label 顺序。
  - 文档/测试不再把 `market_environment` 描述为 MarketEnv 主语义。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：扩展迁移审计契约。
  - `zservices/market_env/validation_report_service.py`：新增 `unification_closure_audit` 只读字段。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补闭环状态、缺口、保留字段和延后项断言。
  - `README.md`：同步当前推进顺序。
  - `fix-menv-1.md`：追加本章节记录。

- 下一步建议：
  - 推荐方案（最省心）：先做概率 label 顺序和缺失策略契约，把“概率市场表达统一”的两个基础缺口补齐。
  - 备选方案（更强但更复杂）：同时设计 manifest 留痕 schema；代价是会碰到训练/读板产物边界，影响面更大。

## 概率市场统一表达：label 顺序与缺失策略只读契约（北京时间 2026-05-06）

- 结论小结：
  - 本轮补齐两个基础契约：`probability_label_order_contract` 和 `probability_missing_policy_contract`。
  - 这两个缺口已从 `contract_gaps_before_unified_expression` 移入 `closed_contract_items`。
  - 概率表达仍未完成统一，因为正式消费者还在读标签字段，manifest 留痕也还未强制。

- 我们想做什么：
  - 固定概率向量展开顺序，避免未来 RL/LGBM/选股把概率列读错。
  - 固定概率缺失策略，避免概率缺失时又偷偷 fallback 成 `market_environment` 标签。

- 为什么对炒股赚钱有用：
  - 概率列顺序错会让模型把“高波概率”当成“上涨概率”之类的错误输入，后果比不用还坏。
  - 缺失时静默回标签，会让系统表面统一成概率市场，实际仍在旧标签上运行，后续训练和复盘都会误判。

- 流程复杂度自检：
  - 当前流程：已有统一闭环审计，但两个基础缺口只停在“未定义”。
  - 新增内容：只在既有审计读板内新增两个只读契约字段；不新建脚本、不改正式 schema、不迁移消费者、不写产物。
  - 防止的真实风险：未来各消费者各自定义概率列顺序或缺失兜底。
  - 更小替代：只在文档写一句；不选，因为无法被 no-write 和单测固定。
  - 退出条件：当 manifest 留痕和消费者迁移完成后，这两个契约变成长期维护约束。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；只固定未来概率表达的字段顺序和缺失策略。
  - 谁生产它：`generate_market_env_validation_report(write=False)` 生产只读契约读板。
  - 谁消费它：当前为 diagnostics、本文档和人工评审；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：继续保留当前 6 个标签兼容字段；概率缺失不得静默 fallback 成标签市场主表达。
  - 版本与产物如何追踪：契约 ID 为 `market_env_probability_label_order_active_model_v1` 与 `market_env_probability_missing_policy_v1`；本轮不写 latest/history/manifest。

- label 顺序契约：
  - `contract_id=market_env_probability_label_order_active_model_v1`
  - `label_order=high_volatility / low_volatility / trend_up / trend_down / neutral`
  - 来源：当前 active MarketEnv 训练 runtime 的 5 类 label mapping。
  - 边界：这是当前 active 模型概率类顺序，不是 `MarketEnvironment` 枚举全量。
  - 未来 manifest 字段：`market_env_probability_label_order`。

- 缺失策略契约：
  - `contract_id=market_env_probability_missing_policy_v1`
  - 源字段：`market_env_probability_distribution_json`
  - 迁移前：legacy consumers 继续读现有 6 字段兼容契约。
  - 迁移后：消费者只能 fail-closed 或显式写 `probability_distribution_missing`。
  - `silent_label_fallback_allowed=false`。
  - 最小 trace 字段：`probability_distribution_source_column / probability_distribution_available_rate / market_env_probability_label_order / probability_missing_policy_id`。

- 剩余闭环缺口：
  - `formal_consumers_still_read_label_fields`
  - `manifest_probability_trace_not_required_for_consumers`

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补 label 顺序和缺失策略契约说明。
  - `zservices/market_env/validation_report_service.py`：新增只读契约字段。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补契约字段和剩余缺口断言。
  - `README.md`：同步当前闭环状态。
  - `fix-menv-1.md`：追加本章节记录。

- 下一步建议：
  - 推荐方案（最省心）：补 manifest/readout 留痕契约，只定义未来必须记录哪些概率字段，不改训练产物。
  - 备选方案（更强但更复杂）：开始做 legacy 消费者分批迁移设计；代价是会进入 RL/LGBM/选股影响面，当前不如先补 manifest 契约稳。

## 概率市场统一表达：manifest/readout 留痕只读契约（北京时间 2026-05-06）

- 结论小结：
  - 本轮补齐 `probability_manifest_readout_trace_contract`。
  - 它只定义未来 manifest/readout 必须记录哪些概率表达字段。
  - 本轮不写正式 manifest/readout，不改训练产物，不迁移消费者。

- 我们想做什么：
  - 让未来任何消费者迁移到概率市场时，都能追踪“概率来自哪列、覆盖率多少、按什么 label 顺序展开、缺失策略是什么”。
  - 人话：以后不能只看到一堆概率列，却不知道这些列怎么来的、顺序是什么、缺了怎么办。

- 为什么对炒股赚钱有用：
  - 训练和复盘如果缺少概率来源/顺序/覆盖率留痕，就无法判断模型到底吃了正确市场状态，还是吃了错列、缺列或旧标签 fallback。
  - 留痕不是直接赚钱，但能避免错误输入进入 RL/LGBM/选股后难以追责。

- 流程复杂度自检：
  - 当前流程：label 顺序和缺失策略已定义，但未来 manifest/readout 最小留痕还没有固定。
  - 新增内容：只在既有审计读板内新增 `probability_manifest_readout_trace_contract`；不写文件、不改训练、不改 schema。
  - 防止的真实风险：消费者迁移后无法复盘概率字段来源与覆盖率。
  - 更小替代：只依赖代码字段名；不选，因为字段名不能证明覆盖率、label 顺序和缺失策略。
  - 退出条件：当正式消费者迁移并稳定写 manifest/readout 后，该契约转为维护项。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；只定义未来概率表达留痕。
  - 谁生产它：`generate_market_env_validation_report(write=False)` 生产只读契约。
  - 谁消费它：当前为 diagnostics、本文档和人工评审；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：继续保留当前 6 个标签兼容字段。
  - 版本与产物如何追踪：契约 ID 为 `market_env_probability_manifest_readout_trace_v1`；本轮不写 latest/history/manifest。

- 留痕契约：
  - `contract_id=market_env_probability_manifest_readout_trace_v1`
  - 未来适用对象：`rl_observation_manifest / lgbm_feature_manifest / stock_selection_feature_manifest / trading_plan_market_env_readout`
  - 必须字段：
    - `probability_distribution_source_column`
    - `probability_distribution_available_rate`
    - `market_env_probability_label_order`
    - `probability_missing_policy_id`
  - 推荐 metadata 路径：`metadata.market_env_probability_expression`
  - 当前写入策略：`contract_only_no_manifest_write_now`
  - `formal_manifest_written_now=false`
  - `formal_readout_written_now=false`

- 当前剩余闭环缺口：
  - `formal_consumers_still_read_label_fields`

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补 manifest/readout 留痕契约。
  - `zservices/market_env/validation_report_service.py`：新增只读 trace contract 字段。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补字段和剩余缺口断言。
  - `README.md`：同步闭环状态。
  - `fix-menv-1.md`：追加本章节记录。

- 下一步建议：
  - 推荐方案（最省心）：做 legacy 消费者迁移清单审计，只列每个消费者当前读什么、迁移到概率表达需要什么、是否能先标记 legacy，不改代码行为。
  - 备选方案（更强但更复杂）：直接开始第一个消费者的候选迁移设计；代价是会进入 RL/LGBM/选股影响面，建议先审计清单。

## 概率市场统一表达：legacy 消费者迁移清单审计（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `legacy_consumer_migration_audit`。
  - 它只列当前哪些消费者仍读标签字段、未来迁移需要什么、现在能否先标记 legacy。
  - 结论：5 类消费者都可以标记为 legacy compatibility，但 `can_migrate_now=false`，不能现在迁移正式消费者。

- 我们想做什么：
  - 完成概率市场统一闭环最后一类缺口的只读拆解：正式消费者仍在读旧标签字段。
  - 人话：先把谁还在用旧标签、为什么不能马上迁、迁之前要准备什么列清楚。

- 为什么对炒股赚钱有用：
  - 如果不知道谁还在读旧标签，直接切概率市场会造成训练、选股或交易计划读板断裂。

## 概率市场统一表达：契约闭环与五轴恢复判断（北京时间 2026-05-06）

- 结论小结：
  - 概率市场表达的契约层已完成：label 顺序、缺失策略、manifest/readout 留痕和 legacy 消费者标记都已固定。
  - 正式消费者迁移未完成：RL/LGBM/选股/交易计划仍读标签兼容字段。
  - 因此当前状态改为 `probability_expression_contract_unified_consumer_migration_deferred`：可以恢复 MarketEnv 五轴准确性改善，但不能迁移正式消费者、不能删除标签字段。

- 我们想做什么：
  - 把“概率表达契约已统一”和“消费者已迁移”拆开。
  - 人话：市场状态以后以概率表达为主这件事已经说清楚了；但旧字段还在被正式链路使用，所以不能马上拆。

- 为什么对炒股赚钱有用：
  - 五轴改善可以继续推进，避免因为旧消费者未迁移而卡住上游环境准确性专项。
  - 同时保留迁移阻断，避免 RL、选股或交易计划误吃半迁移字段，造成训练和真实计划口径错乱。

- 流程复杂度自检：
  - 当前流程：已有统一审计读板，但把“消费者未迁移”误当成“五轴不能恢复”的阻塞。
  - 新增内容：只修正既有 `unification_closure_audit` 状态和布尔读法；不新增模块、不新增脚本、不改 schema、不写产物。
  - 可验证收益：no-write 读数应显示 `expression_contract_unified=true`、`ready_to_resume_five_axis_improvement=true`、`ready_to_migrate_formal_consumers=false`、`ready_to_delete_label_fields=false`。
  - 停止条件：若后续要迁移 RL/LGBM/选股/交易计划消费者，必须另走消费者版本化迁移、manifest 留痕和 rollback 设计。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补充“契约统一”和“消费者迁移”分离语义。
  - `zservices/market_env/validation_report_service.py`：修正 `unification_closure_audit` 状态和恢复五轴读法。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：锁定新状态、保留消费者迁移和字段删除阻断。
  - `README.md`：同步当前推进顺序。
  - `fix-menv-1.md`：记录本轮判断。

- 下一步建议：
  - 推荐方案（最省心）：回到 fix-menv-1 五轴主线，优先继续趋势、波动、转折、置信稳定 4 个较差轴的准确性改善。
  - 备选方案（更强但更复杂）：先做第一个正式消费者的概率表达迁移设计；代价是会进入 RL/LGBM/选股影响面，当前不建议抢跑。

## 概率市场统一表达：正式消费者迁移与旧标签字段删除设计（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `formal_consumer_migration_and_label_deletion_design`，只做设计，不迁移消费者，不删字段。
  - 旧市场标签字段不能现在物理删除；它们仍被 RL observation、LGBM/选股特征、选股质量切片、交易计划读板、测试/文档锁消费。
  - 删除路径固定为：先迁移正式消费者，再保留 rollback，最后确认无 active consumer 读取旧字段后删除。

- 我们想做什么：
  - 把“哪些消费者要迁、迁到什么契约、删字段前要过哪些验收”写进可测试读板。
  - 人话：不是说“以后删”，而是把删之前必须搬走的电线一根根列清楚。

- 为什么对炒股赚钱有用：
  - 市场状态从单标签迁到概率表达后，RL/选股/交易计划能看到更完整的不确定性。
  - 分批迁移能避免旧字段突然消失，导致训练或交易计划读错、断链或 silently fallback。

- 流程复杂度自检：
  - 当前流程：已有统一审计和 legacy 消费者清单，但缺少正式迁移批次和物理删除验收。
  - 新增内容：只在既有 migration audit 内新增设计字段；不新增模块、不改 schema、不写 latest/history、不执行删除。
  - 可验证收益：单测和 no-write 能读出 5 个迁移批次、每批 `can_execute_now=false`、删除计划仍 blocked。
  - 不新增的后果：后续可能误把“契约统一”理解成“可以删字段”，直接破坏正式消费者。
  - 退出条件：所有消费者完成版本化迁移、manifest 留痕、rollback 验证和 Docker 主链边界测试后，该设计进入物理删除执行清单。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；未来候选消费者读取概率分布 + 五轴事实。
  - 谁生产它：`market_env_daily_facts` 继续生产 `market_env_probability_distribution_json`。
  - 谁消费它：未来迁移后的 RL observation、LGBM/选股特征、选股质量切片、交易计划读板；当前仍不迁移。
  - 失败时如何回退：回退到 `d1_observation_v9_sector13` 和当前 6 字段 legacy contract。
  - 版本与产物如何追踪：通过新 observation schema、feature set、manifest probability trace 和 validation audit 追踪。

- 迁移批次：
  - `batch_2a_rl_observation_probability_schema`：RL observation 新版本，必须有 schema/version/manifest/rollback。
  - `batch_2b_lgbm_stock_selection_probability_features`：LGBM/选股特征版本化，必须有 registry/schema/offline eval/manifest。
  - `batch_2c_quality_slice_probability_bucket_readout`：选股质量切片改概率桶读法，旧 label 只能作历史上下文。
  - `batch_2d_trading_plan_probability_summary_readout`：交易计划读板改概率摘要展示，不改变订单/仓位。
  - `batch_2e_tests_docs_contract_switch`：测试和文档锁从旧标签主语义切到概率主语义。

- 删除旧字段前硬条件：
  - 所有迁移批次已执行并通过验收。
  - rollback 到 `d1_observation_v9_sector13` 可用。
  - 无 active formal consumer 导入 `D1_MARKET_ENV_FEATURE_NAMES`。
  - 无 active formal consumer 需要 `market_environment_code`。
  - Docker RL/LGBM/选股/交易计划/主链边界测试通过。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补正式消费者迁移和物理删除设计契约。
  - `zservices/market_env/validation_report_service.py`：新增设计读板。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：锁定 5 批迁移和删除阻断。
  - `README.md`：同步删除顺序。
  - `fix-menv-1.md`：记录本轮设计。

- 下一步建议：
  - 推荐方案（最省心）：先做 `batch_2a_rl_observation_probability_schema` 的隔离设计和最小代码迁移，因为 RL observation 是旧字段最大正式消费者。
  - 备选方案（更强但更复杂）：同时推进 LGBM/选股特征迁移；代价是影响面更大，测试范围会明显扩大。

## 概率市场统一表达：batch 2a RL observation 概率 schema precheck（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `rl_observation_probability_schema_precheck`。
  - 这只是 RL observation 概率 schema 的只读 precheck，不注册 runtime profile，不启动训练，不切正式 RL，不删除旧 6 字段。
  - 候选 schema 暂定 `d1_observation_v10_marketprob5_axisfacts_candidate`，正式 rollback 仍是 `d1_observation_v9_sector13`。

- 我们想做什么：
  - 先把 RL 如果要读概率市场，需要哪些字段、manifest 留痕和 rollback 讲清楚。
  - 人话：先画清楚新插头长什么样、旧插头怎么退回，再决定是否真的插上。

- 为什么对炒股赚钱有用：
  - RL 以后可以看到完整市场概率，而不是只看一个单标签摘要。
  - 但在没有离线对比和 rollback 前不切正式训练，避免把不稳定输入直接喂给模型。

- 流程复杂度自检：
  - 当前流程：已有正式消费者迁移设计，但 batch 2a 只有批次名，缺候选 schema 细节。
  - 新增内容：只在既有 migration audit 内新增 `rl_observation_probability_schema_precheck`；不新增模块、不改训练入口、不写产物。
  - 可验证收益：no-write 可读到候选 schema、概率字段、manifest 必填项、rollback 和执行阻断。
  - 不新增的后果：下一步容易直接改 `_OBSERVATION_PROFILE_REGISTRY`，造成正式训练入口提前接受新 schema。
  - 退出条件：当 candidate feature builder、隔离离线对比、runtime profile registry、rollback test 都补齐后，才进入 batch 2a 实现。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；未来候选 RL 才可能学习概率市场 + 五轴事实输入。
  - 谁生产它：`market_env_daily_facts` 生产 `market_env_probability_distribution_json`。
  - 谁消费它：当前只由 validation precheck 和人工评审消费；正式 RL 不消费。
  - 失败时如何回退：rollback 到 `d1_observation_v9_sector13` 和 `D1_MARKET_ENV_FEATURE_NAMES`。
  - 版本与产物如何追踪：候选 schema、candidate feature_set、probability label order、missing policy 和 rollback 字段写入未来 manifest；本轮不写 manifest。

- 候选字段草案：
  - 概率字段：`market_env_prob_high_volatility / low_volatility / trend_up / trend_down / neutral`。
  - 概率诊断：`market_env_probability_top1 / top2_margin / entropy / missing_flag`。
  - 五轴事实草案：趋势、波动、位置、转折、置信稳定 5 个 candidate score；仍需 validation-only 证据，不得用 future 字段。

- 当前阻断：
  - candidate feature builder 未实现。
  - isolated offline ablation 未通过。
  - runtime profile registry 未更新。
  - rollback test 未写。
  - formal consumer cutover 未批准。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补 batch 2a precheck 契约。
  - `zservices/market_env/validation_report_service.py`：新增 precheck 读板。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：锁定 schema、字段、manifest、rollback 和禁止接线。
  - `README.md`：同步 batch 2a 当前状态。
  - `fix-menv-1.md`：记录本轮设计。

- 下一步建议：
  - 推荐方案（最省心）：做隔离 candidate feature builder/exporter，只写 tmp 或 no-write 展开样本，不注册正式 runtime profile。
  - 备选方案（更强但更复杂）：直接实现 runtime profile registry 候选项；代价是更接近正式训练入口，当前不建议抢跑。

## 概率市场统一表达：batch 2a RL observation 概率候选 exporter（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `rl_observation_probability_candidate_export_v1`。
  - 它只把候选 RL MarketEnv 概率字段展开成 no-write / `runtime_data/tmp` 样本。
  - 不注册 runtime profile，不生成训练数据，不启动训练，不切正式 RL，不删除旧 6 字段。

- 我们想做什么：
  - 把 precheck 里的候选字段真正展开成样本行，用来检查字段维度、概率覆盖率和缺失策略。
  - 人话：先把候选输入摊成一小张样表，看列是否齐、数是否能读、缺失会不会乱 fallback。

- 为什么对炒股赚钱有用：
  - RL 如果未来要吃概率市场，第一步必须确认输入字段本身稳定、可追踪、可回退。
  - 这一步不直接提升收益，但能避免后续训练吃错列、缺列或把候选样本误当正式输入。

- 流程复杂度自检：
  - 当前流程：已有 batch 2a schema precheck，但还没有候选字段展开样本。
  - 新增内容：复用同一次 MarketEnv validation report，新增 payload builder 和显式 CLI 写 tmp 开关；不新建训练入口、不改 runtime profile。
  - 可验证收益：单测能验证 feature_count、feature_names、feature_rows、write_policy 和 must_not_read_as；Docker CLI 可写 tmp artifact。
  - 更小替代：只看 precheck 字段清单；不够，因为无法发现实际 sample row 的缺失和维度问题。
  - 退出条件：字段覆盖率、缺失策略和维度稳定后，下一刀才讨论隔离 offline ablation 或 runtime profile 候选。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；只展开候选 observation 样本。
  - 谁生产它：`generate_market_env_validation_report(write=False)` 读取 `market_env_daily_facts` 概率列并构造样本。
  - 谁消费它：人工评审、测试和后续隔离消融；正式 RL 不消费。
  - 失败时如何回退：不接正式链；正式仍使用 `d1_observation_v9_sector13` 和旧 6 字段。
  - 版本与产物如何追踪：export 版本 `rl_observation_probability_candidate_export_v1`；显式写入时只落 `runtime_data/tmp/rl_observation_probability_candidate/`。

- 输出边界：
  - CLI：`tools/diagnostics/build_market_env_validation.py --no-write --write-rl-observation-probability-candidate-export`
  - 默认输出根目录：`runtime_data/tmp`
  - latest：`runtime_data/tmp/rl_observation_probability_candidate/rl_observation_probability_candidate_export_last.json`
  - history：`runtime_data/tmp/rl_observation_probability_candidate/history/`
  - `must_not_read_as` 包含：训练数据、runtime profile、正式 RL 切换、旧字段删除、交易/仓位/Team Gate 信号。

- 代码执行范围：
  - `zservices/market_env/validation_report_service.py`：新增 export payload 和 tmp 写入函数。
  - `tools/diagnostics/build_market_env_validation.py`：新增显式 CLI 写 tmp 开关。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：验证 payload 和 tmp 写入边界。
  - `tests/tools/test_build_market_env_validation.py`：验证 CLI 显式开关。
  - `docs/architecture/PROJECT_CONTRACTS.md / README.md / fix-menv-1.md`：同步契约和使用边界。

- 下一步建议：
  - 推荐方案（最省心）：跑一次 Docker CLI tmp 导出，检查真实 coverage、feature_count 和 missing_count；如果健康，再做隔离 offline ablation 设计。
  - 备选方案（更强但更复杂）：直接做 runtime profile 候选实现；当前不建议，因为还没看真实导出样本质量。
  - 先列清单能避免把“表达统一”误操作成“字段删除”或“正式输入偷换”。

- 流程复杂度自检：
  - 当前流程：概率 label 顺序、缺失策略、manifest/readout 留痕已定义，但消费者清单还没固定。
  - 新增内容：只在既有审计读板内新增消费者迁移清单；不改消费者代码、不改正式 schema、不写产物。
  - 防止的真实风险：漏掉正式消费者，导致后续迁移或删除字段时断链。
  - 更小替代：只靠 rg 结果；不选，因为 rg 结果不能固定迁移目标、阻断原因和 legacy 标记边界。
  - 退出条件：后续每个消费者完成迁移或明确长期 legacy 后，该清单转入维护。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；只审计消费者迁移影响面。
  - 谁生产它：`generate_market_env_validation_report(write=False)` 生产只读审计。
  - 谁消费它：diagnostics、本文档和人工评审；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：继续保留当前标签兼容字段和现有消费者。
  - 版本与产物如何追踪：审计版本 `market_env_probability_legacy_consumer_migration_audit_v1`；本轮不写 latest/history/manifest。

- 消费者清单：
  - `d1_rl_observation_contract`
    - 当前读：6 个 `D1_MARKET_ENV_FEATURE_NAMES`
    - 迁移目标：版本化 probability observation schema
    - 阻断：需要新的 `observation_schema_version / feature_set_id / rollback`
  - `lgbm_training_feature_columns`
    - 当前读：6 个 code/辅助字段
    - 迁移目标：probability feature set version
    - 阻断：需要 feature registry、LGBM schema、paired offline eval
  - `stock_selection_quality_regime_slice`
    - 当前读：`market_environment / risk / trend / volatility` 文本切片
    - 迁移目标：probability bucket readout 或 legacy slice
    - 阻断：概率 bucket 读法未定义
  - `trading_plan_market_env_readout`
    - 当前读：交易计划市场环境文本摘要
    - 迁移目标：probability summary readout + legacy context
    - 阻断：计划读板契约和 UI 文案需更新
  - `tests_and_docs_contract_locks`
    - 当前锁：当前正式兼容契约
    - 迁移目标：legacy 契约锁和新概率契约锁分开
    - 阻断：测试必须继续保护当前正式行为

- 当前审计读数：
  - `consumer_count=5`
  - `can_mark_legacy_count=5`
  - `can_migrate_now_count=0`
  - `current_action=mark_legacy_only_no_behavior_change`

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补 legacy consumer audit 契约要求。
  - `zservices/market_env/validation_report_service.py`：新增只读消费者迁移清单。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补消费者数量、legacy 标记和禁止迁移断言。
  - `README.md`：同步当前闭环状态。
  - `fix-menv-1.md`：追加本章节记录。

- 下一步建议：
  - 推荐方案（最省心）：做“legacy 标记契约”小刀，只在文档/读板里把这 5 类消费者标为 legacy_compatibility，不改消费者代码。
  - 备选方案（更强但更复杂）：选择第一个消费者做候选迁移设计；建议先从读板型消费者开始，不要先碰 RL/LGBM 正式训练。

## 概率市场统一表达：legacy 标记只读契约（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `legacy_compatibility_marking_contract`。
  - 5 类旧标签消费者已在读板中标记为 `legacy_compatibility_marked_readonly`。
  - 该标记不改变行为、不迁移正式消费者、不允许删除字段。

- 我们想做什么：
  - 把“这些消费者还能读旧标签，但不再代表 MarketEnv 目标主表达”固定成契约。
  - 人话：旧字段现在只是兼容读口，不是未来市场状态的正式语言。

- 为什么对炒股赚钱有用：
  - 避免后续开发继续把旧标签字段当主表达扩展，减少上游状态口径混乱。
  - 同时保留旧消费者，避免因为过早删除字段导致训练/读板断链。

- 流程复杂度自检：
  - 当前流程：已有消费者迁移审计，但还缺“已标记 legacy”的契约状态。
  - 新增内容：只在既有审计读板内补标记字段；不改消费者代码、不改 schema、不写产物。
  - 防止的真实风险：清单有了，但下轮仍把旧消费者当正式主表达继续扩展。
  - 更小替代：只在文档说 legacy；不选，因为无法被 no-write 和单测固定。
  - 退出条件：消费者完成迁移或被正式保留为长期 legacy 后，该契约转入维护。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；只标记旧消费者语义边界。
  - 谁生产它：`generate_market_env_validation_report(write=False)` 生产只读标记。
  - 谁消费它：diagnostics、本文档和人工评审；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：继续保留当前标签兼容字段。
  - 版本与产物如何追踪：契约 ID 为 `market_env_legacy_consumer_marking_v1`；本轮不写 latest/history/manifest。

- 标记结果：
  - `d1_rl_observation_contract`
  - `lgbm_training_feature_columns`
  - `stock_selection_quality_regime_slice`
  - `trading_plan_market_env_readout`
  - `tests_and_docs_contract_locks`

- 契约边界：
  - `behavior_change=false`
  - `formal_consumer_migration=false`
  - `field_deletion_allowed=false`
  - 旧字段含义：`compatibility_until_probability_consumer_migration`

- 代码执行范围：
  - `zservices/market_env/validation_report_service.py`：新增 legacy 标记契约字段。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补标记状态、无行为变化、禁止迁移和禁止删除断言。
  - `docs/architecture/PROJECT_CONTRACTS.md`：补契约边界。
  - `README.md`：同步当前闭环状态。
  - `fix-menv-1.md`：追加本章节记录。

- 下一步建议：
  - 推荐方案（最省心）：到这里先停止“概率表达统一闭环”的文档/读板扩写，回头做一次 no-write 总验收，确认现在是否可以恢复五轴改善。
  - 备选方案（更强但更复杂）：选一个读板型消费者做概率摘要候选迁移设计；不建议先碰 RL/LGBM。

## 五轴主线：shadow run 候选实现前置阻断（北京时间 2026-05-06）

- 结论小结：
  - 当前概率压平小候选已有只读设计、负例约束和软阈值，但还没有真实接入训练损失、采样、权重或 profile 开关。
  - 因此不能直接运行现有 `train_market_env_shadow_dry_run.py` 并把结果解释成“概率压平惩罚候选”的效果。
  - 本轮把 `shadow_run_preflight_readiness` 收紧为：设计前置可齐备，但候选训练实现未就绪时必须阻断开训。

- 我们想做什么：
  - 防止把旧 dry-run 复跑误当成新候选实验。
  - 人话：如果药还没真正加进配方，不能只重新煮一锅旧药就说新药有效或无效。

- 为什么对炒股赚钱有用：
  - 这一步不直接证明赚钱。
  - 它保护 MarketEnv 研发质量：后续每次 shadow run 必须对应真实候选变化，否则会浪费长跑时间，还可能得出错误结论，误导 RL、选股和仓位。

- 流程复杂度自检：
  - 当前流程：已有 shadow training spec 和 preflight，只检查设计证据、阈值、负例、隔离和消费者边界。
  - 新增内容：只在现有 preflight 增加 `candidate_implementation_readiness` 和一个 check，不新增脚本、不新增调度、不训练、不写产物。
  - 可验证收益：no-write 报告能明确输出 `blocked_no_new_candidate_implementation`，避免误跑旧候选。
  - 更小替代：只在文档提醒；不选，因为不能被测试锁住。
  - 删除/降级条件：当概率压平惩罚训练实现、采样/权重策略和结果归因全部落地后，此阻断可改为通过项。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；只确认“概率压平小候选”尚未成为可训练目标。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only preflight。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工评审；正式训练、RL、交易不消费。
  - 失败时如何回退：输出 `candidate_implementation_ready=false` 和 `no_probability_flatness_penalty_training_implementation`，保持 `ready_for_training_run=false`。
  - 版本与产物如何追踪：沿用 `market_env_shadow_run_preflight_readiness_v1`；不写候选模型、不写正式 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：只读设计读板和 shadow dry-run 入口已经存在，但 dry-run 仍复用旧训练逻辑。
  - 目标结构：preflight 明确区分“设计前置齐备”和“候选实现齐备”。
  - 迁移动线：只读设计 -> 实现前置检查 -> 用户确认是否实现小候选训练逻辑 -> 再单独 shadow run。

- 技术军师结论：
  - 支持本轮小改，因为它阻止无效长跑，且不引入第二套训练主链。
  - 反对现在直接开训；当前开训只能证明旧逻辑，不证明概率压平惩罚候选。
  - 短期风险：推进速度看似变慢。
  - 控制方式：阻断只针对新候选 shadow run，不影响正式 MarketEnv、已有 validation no-write 或 tmp 读板。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补充 preflight 必须检查候选训练实现，未实现时不得开训。
  - `zservices/market_env/validation_report_service.py`：在 `_build_market_env_shadow_run_preflight_readiness` 增加 `candidate_implementation_readiness`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：锁定阻断状态、缺失实现面和 `ready_for_training_run=false`。
  - `fix-menv-1.md`：追加本章节记录。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写新增正式 latest/history/manifest。

## 五轴主线：概率压平小候选 shadow-only 代理实现（北京时间 2026-05-06）

- 结论小结：
  - 本轮实现 `candidate_objective=probability_flatness_penalty_v1` 的最小 shadow-only 代理。
  - 实现方式不是修改正式 loss，而是在 `run_market_env_shadow_training_dry_run` 内对中波/趋势边界代理样本做确定性重复采样，使候选训练输入发生可追踪变化。
  - 该实现只允许写 `runtime_data/tmp/market_env_shadow_training/`，不接正式训练、RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 让下一次 shadow run 不再只是旧 dry-run 复跑，而是有真实候选输入变化。
  - 人话：先用最小可逆办法把“更重视边界样本”接进影子训练，再看概率压平是否改善。

- 为什么对炒股赚钱有用：
  - 这一步仍不直接证明赚钱。
  - 它验证 MarketEnv 上游表达是否能减少“模型总是犹豫”的概率形态；如果上游市场状态更清楚，后续 RL、选股和仓位才更可能少用错环境。

- 流程复杂度自检：
  - 当前流程：已有只读设计和 preflight，但缺少候选训练实现。
  - 新增内容：一个 shadow-only metadata 开关、一个确定性边界样本重复采样代理、manifest 留痕和测试。
  - 不选择直接改正式 `KMeansTransformerModel` loss：影响正式训练面更大，且当前主目标是先跑最小影子闭环。
  - 可验证收益：manifest 会记录 `candidate_implementation_ready=true / implementation_kind=shadow_only_boundary_resampling_proxy / original_sample_count / resampled_sample_count / emphasized_sample_count`。
  - 停止条件：若 shadow validation 后 flat rate 没有超过噪音带改善，或 ECE/turn 明显恶化，应停止该候选，不继续加复杂参数。

- 模型治理 5 问：
  - 模型在学什么：影子训练让中波/趋势边界代理样本在 KMeans/Transformer 训练输入中权重更高。
  - 谁生产它：`run_market_env_shadow_training_dry_run`，且必须显式传 `candidate_objective=probability_flatness_penalty_v1`。
  - 谁消费它：只允许 `read_market_env_shadow_training.py`、`build_market_env_shadow_validation.py` 和人工评审；正式训练、RL、交易不消费。
  - 失败时如何回退：候选结果留在 tmp；正式 active pointer、registry、daily facts 不变。
  - 版本与产物如何追踪：manifest 记录 `candidate_objective`、`implementation_kind`、重采样诊断和 tmp model path。

- 架构设计师结论：
  - 当前结构：正式训练和 shadow dry-run 共享训练构件，但 shadow dry-run 有独立 tmp writer。
  - 目标结构：只在 shadow dry-run 内打开候选代理，不修改正式训练入口默认语义。
  - 迁移动线：只读设计 -> shadow-only 代理实现 -> 小规模 shadow run -> shadow validation no-write 对照 -> 决定停止或设计正式级方案。

- 技术军师结论：
  - 支持该小改，因为它产生可验证状态变化，并避免直接碰正式模型 loss。
  - 风险：重采样只是代理，不等同真正概率 flatness loss。
  - 控制方式：manifest 明确 `implementation_kind=shadow_only_boundary_resampling_proxy`，下一步只用主目标 + 安全底线评估，不把单次结果包装成正式晋级。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补充 shadow-only 代理实现边界。
  - `zservices/market_env/training_runtime.py`：新增边界样本重复采样代理，并仅在显式候选开关下启用。
  - `tools/diagnostics/train_market_env_shadow_dry_run.py`：新增 `--candidate-objective` 和 `--candidate-boundary-repeat`。
  - `zservices/market_env/validation_report_service.py`：preflight 改为候选代理实现已就绪，但仍需用户显式 shadow run。
  - `tests/unit/zservices/test_market_env_training_runtime.py`、`tests/tools/test_train_market_env_shadow_dry_run.py`、`tests/unit/zservices/market_env/test_validation_report_service.py`：补隔离、CLI 和 preflight 断言。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练默认入口，不注册正式模型，不写正式 history。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写正式 `market_env_daily_facts_last.json` 或 active pointer。

## 五轴主线：概率压平小候选 shadow run 结果（北京时间 2026-05-06）

- 结论小结：
  - 已执行一次小规模 `candidate_objective=probability_flatness_penalty_v1` shadow run，并完成 shadow validation no-write 对照。
  - 结果：语义一致性改善，但概率压平主目标和 ECE 安全底线明显恶化。
  - 当前候选不应继续晋级，应停止该 `shadow_only_boundary_resampling_proxy` 路线。

- 运行产物：
  - shadow model job：`market_env_shadow_20260506_040540_867687_14681`。
  - shadow model：`runtime_data/tmp/market_env_shadow_training/models/market_env_shadow_20260506_040540_867687_14681/shadow_kmeans_transformer_20260506_120543_ebe7bff6_10a060e7.pkl`。
  - shadow validation last：`runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_validation_last.json`。
  - shadow validation history：`runtime_data/tmp/market_env_shadow_training/validation/history/20260506T040630Z_market_env_shadow_validation.json`。
  - 正式副作用：`formal_latest_written=false / formal_history_written=false / active_pointer_updated=false / formal_consumers=[]`。

- 候选实现读数：
  - `candidate_objective=probability_flatness_penalty_v1`。
  - `implementation_kind=shadow_only_boundary_resampling_proxy`。
  - `proxy_status=applied`。
  - `original_sample_count=404`。
  - `resampled_sample_count=487`。
  - `emphasized_sample_count=83`。

- 指标对照：
  - `semantic_agreement_rate_mean`：`0.2428 -> 0.3494`，改善 `+0.1066`。
  - `turn_capture_rate_mean`：`0.0697 -> 0.0697`，持平。
  - `probability_flat_distribution_rate_mean`：`0.7520 -> 0.8023`，恶化 `+0.0504`。
  - `probability_top2_margin_mean`：`0.0680 -> 0.0638`，恶化 `-0.0043`。
  - `confidence_ece_proxy_mean`：`0.0564 -> 0.1286`，明显恶化 `+0.0722`。
  - `low_confidence_rate_mean`：`0.8579 -> 0.9188`，恶化 `+0.0609`。

- 按“主目标 + 安全底线”判断：
  - 主目标 `flat rate` 没有下降，反而上升约 5.0 个百分点，超过噪音带。
  - 安全底线 `ECE` 恶化约 7.2 个百分点，超过停止阈值。
  - `result_record.promotion_recommendation=stop_current_candidate`。
  - 该候选不能正式晋级，不能接训练、RL、交易、仓位或 Team Gate。

- 后续建议：
  - 停止继续调大 `candidate_boundary_repeat`，因为当前方向已让概率更平、校准更差。
  - 下一步应回到标签/概率校准原因分析：为什么重视这些边界样本会提高语义一致性，却让概率分布更犹豫。
  - 若继续做候选，优先设计“边界样本分层/排除策略”或“校准后处理只读评估”，不要继续扩大重采样。

## 五轴主线：shadow 候选失败根因读板（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `shadow_candidate_failure_rootcause_review`，只读解释“语义一致性改善，但 flat rate/ECE 恶化”的原因。
  - 根因判断：`boundary_resampling_improves_label_alignment_but_compresses_probability_calibration`。
  - 后续应停止 `shadow_only_boundary_resampling_proxy`，不要继续加大边界样本权重。

- 我们想做什么：
  - 把失败原因固定到 shadow validation 输出里，避免后续只看到语义一致性改善就误以为候选有价值。
  - 人话：这次不是没效果，而是效果方向冲突；它让标签看起来更对，但让概率更犹豫、更不准。

- 为什么对炒股赚钱有用：
  - 交易系统需要的不只是“标签像对”，还需要“模型知道自己有多确定”。
  - 如果 MarketEnv 概率更平、ECE 更差，后续 RL/仓位可能更难区分强弱环境，交易风险会变大。

- 流程复杂度自检：
  - 当前流程：已有 `metric_rows / confidence_split_diagnosis / result_record`，但缺少失败原因归纳。
  - 新增内容：只在同一个 tmp shadow validation 输出中增加 `shadow_candidate_failure_rootcause_review`；不新增调度、不新增产物路径、不接正式消费者。
  - 可验证收益：报告能明确输出 stop reasons 和下一候选方向。
  - 停止条件：该读板已经足够解释本轮失败，不再继续扩写；下一步必须产生新的 validation-only 候选设计或停止。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只解释已完成 shadow 候选的失败原因。
  - 谁生产它：`build_market_env_shadow_validation_report`。
  - 谁消费它：tmp shadow validation、`fix-menv-1.md` 和人工评审；正式训练、RL、交易不消费。
  - 失败时如何回退：候选结果保留在 tmp，正式 active pointer 和正式 daily facts 不变。
  - 版本与产物如何追踪：读板版本 `market_env_shadow_candidate_failure_rootcause_review_v1`，随 `market_env_shadow_validation_last.json/history` 留痕。

- 当前解释：
  - 重采样代理强调的是低间隔、低置信、边界模糊样本。
  - 这些样本可能帮助聚类映射更接近语义代理，所以 `semantic_agreement_rate_mean` 改善。
  - 但它们本身就是概率难分区域，过度强调后会让 top1/top2 更接近，flat rate 上升，ECE 恶化。

- stop reasons：
  - `primary_flat_rate_worsened_beyond_noise_band`。
  - `ece_safety_bottom_line_breached`。
  - `raw_low_confidence_rate_worsened`。
  - `top2_margin_weakened`。

- 下一步建议：
  - 推荐方案（最省心）：做 validation-only `boundary_exclusion_or_split_review`，判断哪些边界样本应排除或拆层，而不是加权。
  - 备选方案（更强但更复杂）：做 `probability_calibration_postprocess_readonly`，只读评估后处理能否降低 flat rate/ECE；代价是要更谨慎区分“校准显示更准”和“交易可用更强”。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改模型、标签、采样或 loss。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写正式 latest/history/manifest。

## 五轴主线：边界样本排除/拆层只读评审（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `boundary_exclusion_or_split_review`，只读判断哪些边界样本未来应排除、拆层或仅观察。
  - 结论：不要继续整体加权边界样本；应先拆层或排除，再做下一轮 validation-only 评估。
  - 当前不生成训练样本、不改权重、不写候选模型、不接正式训练、RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 把上轮失败的教训转成可执行的下一步边界：哪些样本不能再加权，哪些样本可以先拆层观察。
  - 人话：不是继续给“难分样本”加倍，而是先把难分样本分清类型，有些先不要喂给训练加权。

- 为什么对炒股赚钱有用：
  - 如果 MarketEnv 为了贴近语义标签而让概率更平、更不准，后续仓位和 RL 会更难判断环境强弱。
  - 排除/拆层能降低“模糊样本污染训练方向”的风险，让后续环境判断更稳定。

- 流程复杂度自检：
  - 当前流程：已有四轴边界样本、最小规则回放、中波设计评审和失败 shadow 负例。
  - 新增内容：只在 `market_env_four_axis_boundary_candidate_review` 下新增一个子读板；不新增数据源、不新增产物路径、不新增训练/调度。
  - 可验证收益：报告明确输出 `decision_rows`、`exclude_from_resampling_sample_count`、`failed_shadow_negative_control` 和禁止接线清单。
  - 停止条件：该读板只做下一候选方向，不继续扩写；下一步若推进必须产生新的 validation-only 候选验证或停止。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只设计未来哪些边界样本不应整体加权。
  - 谁生产它：`generate_market_env_validation_report` 的只读 validation 层。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工评审；正式训练、RL、交易不消费。
  - 失败时如何回退：没有样本则 `no_data`；不得 fallback 成训练过滤能力。
  - 版本与产物如何追踪：读板版本 `market_env_boundary_exclusion_or_split_review_v1`；不写 latest/history/manifest。

- 当前只读动作：
  - `medium_volatility_semantic_mismatch_low_confidence_boundary`：建议 `split_before_any_weighting`，并 `exclude_from_resampling=true`。
  - `downward_trend_probability_boundary`：建议 `split_trend_down_subgroup_before_weighting`，暂不直接排除，但不能加权。
  - `neutral_transition_watch_boundary`：建议 `observe_only_or_exclude_from_weighting`，并 `exclude_from_resampling=true`。

- 下一步建议：
  - 推荐方案（最省心）：做 `exclude_medium_low_confidence_boundary_from_resampling` 的 validation-only 设计，不训练，只模拟排除最强低置信中波边界后，flat rate/ECE 是否可能不再恶化。
  - 备选方案（更强但更复杂）：做 `split_downward_trend_boundary_before_weighting`，先拆趋势下行边界，再决定是否值得生成下一版 shadow spec。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改样本过滤、样本权重、loss、标签或模型参数。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写正式 latest/history/manifest。

## 五轴主线：评价口径与概率状态一致性复核（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `four_weak_axis_evaluation_method_review` 和 `market_env_input_probability_consistency_review`。
  - 目标是回到 `fix-menv-1` 主线：评价趋势、波动、转折、置信稳定 4 个较差轴，而不是继续钻局部候选。
  - 当前结论支持“部分改造设计”，但不支持直接改正式训练或 RL observation。

- 我们想做什么：
  - 复核 4 个较差轴的评价方法是否合理。
  - 复核 MarketEnv 输入数据、概率状态、单标签和下游消费是否前后一致。
  - 人话：先确认尺子是不是对、数据是不是可靠，再决定怎么改模型。

- 为什么对炒股赚钱有用：
  - 市场状态判断是上游天气预报，不能直接用赚钱结果硬卡。
  - 如果评价尺子错了，或者 RL 实际吃的不是我们以为的概率状态，后续训练会放大错误。

- 当前关键结论：
  - 原始数据：主要是本地指数历史 OHLCV，属于真实历史事实。
  - 模型输入：不是原始 OHLCV，而是加工后的趋势、波动、成交量、位置等特征，可靠性需要按轴复核。
  - 标签/评价：包含聚类映射、K 线语义代理、转折代理和 validation-only future 指标，不是天然真值。
  - 概率状态：模型和 daily facts 有概率分布留痕，但正式 D1 RL observation 当前主要消费 `market_environment_code / market_env_confidence / risk / trend / volatility`，不消费完整概率向量。

- 关于低置信：
  - 低置信不一定是错误；如果市场确实在趋势/波动/转折混合边界，低置信可能是正确表达不确定。
  - 有害低置信的标志是 flat rate 高、ECE 恶化、短状态段频繁跳变、单标签语义混合。
  - 因此不能把目标设成“低置信越低越好”，而应区分合理不确定与有害概率压平。

- 对较差 4 轴评价方法的判断：
  - 趋势轴：语义代理和窗口错配方向合理，但代理偏弱，需要按窗口/指数复核。
  - 波动轴：低波吸收和中波边界能发现问题，但不能当最终真值；波动轴应从单标签中独立出来。
  - 转折轴：漏报/误报画像方向合理，但对转折定义和容忍窗口敏感。
  - 置信稳定轴：low confidence/top2 margin/flat rate/ECE/短状态段方向合理，但必须把不确定性当成可能正确的状态表达。

- 一致性缺口：
  - `probability_state_not_formal_rl_observation`：模型内部有概率分布，正式 RL 目前不读完整概率向量。
  - `single_label_carries_multi_axis_responsibility`：`market_environment` 单标签仍承担多轴职责。
  - `engineered_feature_reliability_needs_axis_review`：加工特征对 4 个较差轴的表达能力需要复核。

- 是否做备选方案/部分改造：
  - 支持做“部分改造设计”，不建议直接做完整大改造。
  - 推荐范围：`validation_only_axis_probability_contract_design`，即先设计五轴状态 + 概率向量候选契约，不接正式 RL。
  - 备选完整改造影响面太大，会涉及 daily facts、模型产物、RL observation、LGBM、UI 和文档契约，需等只读设计明确后再决定。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改标签、模型、特征或 daily facts schema。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写正式 latest/history/manifest。

## 五轴主线：MarketEnv shadow validation no-write 对照（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `market_env_shadow_validation_no_write_v1`。
  - 它在 `runtime_data/tmp/market_env_shadow_training/validation/` 下生成 shadow daily facts 和 shadow pointer，再复用正式 `generate_market_env_validation_report(write=false, pointer_path=<shadow_tmp_pointer>)` 做 no-write 对照。
  - 当前只证明 shadow 模型输出可以被同一套五轴 validation 读到，并能与正式模型做指标差异表；不代表正式晋级，不接训练、RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 把前面已经完成的 shadow dry-run / readout 推进到“可看指标变化”的最小闭环。
  - 人话：不只是知道候选模型文件存在，还要知道它生成的市场环境判断相对正式模型是变清楚了还是变差了。

- 为什么对炒股赚钱有用：
  - 这一步仍不直接证明赚钱。
  - 它验证上游 MarketEnv 环境判断是否更可信；如果环境判断改善，后续选股、仓位、RL、Team Gate 才有可能用到更干净的市场状态。
  - 人话：先验证天气预报有没有更准，不能把候选天气预报直接拿去下单。

- 流程复杂度自检：
  - 当前流程：已有 shadow manifest、shadow model 和 readout，但缺少对正式 validation 指标的同口径比较。
  - 新增内容：一个 runtime no-write report、一个 CLI、一个 tmp pointer、一个 tmp daily facts 目录、两组单测和一条 PROJECT_CONTRACTS 契约。
  - 防止的真实风险：只看训练成功或模型存在，误以为候选模型有业务价值。
  - 更小替代：人工读取 shadow manifest；不选，因为看不到趋势、转折、置信等 validation 指标变化。
  - 退出条件：如果 readout 未 ready、shadow model 加载失败、tmp pointer 无法被正式 validation 读取，则停止，不允许进入正式链。

- 模型治理 5 问：
  - 模型在学什么：shadow 模型仍学 MarketEnv 环境类别；本轮只验证其 daily facts 输出，不改训练目标。
  - 谁生产它：`run_market_env_shadow_training_dry_run` 生产 tmp shadow model；`build_market_env_shadow_validation_report` 生产 no-write 对照读板。
  - 谁消费它：仅 diagnostics CLI、`fix-menv-1.md` 和人工评审；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：失败只返回 blocked/failed 状态；正式 active model、正式 daily facts pointer 和正式交易链继续使用原状态。
  - 版本与产物如何追踪：读板版本 `market_env_shadow_validation_no_write_v1`；shadow pointer 默认 `runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_daily_facts_last.json`；输出快照 `runtime_data/tmp/market_env_shadow_training/validation_last.json`。

- 架构设计师结论：
  - 当前结构：正式 validation 已支持自定义 `pointer_path`；shadow readout 已能确认 tmp 模型和正式上下文兼容。
  - 目标结构：shadow validation 只生成 tmp pointer，然后复用同一 validation 主链做正式/候选对照。
  - 迁移动线：shadow dry-run -> shadow readout -> shadow validation no-write -> 人工判断是否值得做更完整 shadow validation。

- 技术军师结论：
  - 支持本轮小改，因为它产生可验证状态变化，且没有引入第二套评估主链。
  - 反对当前正式晋级：真实读数里部分指标改善，部分指标变差，不能包装成“候选模型更好”。
  - 短期风险：只看 `semantic_agreement_rate_mean` 改善而忽视低置信或校准指标变差。
  - 控制方式：输出固定 `ready_for_formal_promotion=false`、`formal_consumers=[]`、`active_pointer_updated=false`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `build_market_env_shadow_validation.py` 契约，固定 tmp-only、no-write、禁止正式接线。
  - `zservices/market_env/training_runtime.py`：新增 `build_market_env_shadow_validation_report`，复用 shadow readout、shadow model、tmp daily facts 和正式 validation。
  - `tools/diagnostics/build_market_env_shadow_validation.py`：新增 CLI。
  - `tests/unit/zservices/test_market_env_training_runtime.py`：补 runtime tmp pointer、正式无副作用和指标差异断言。
  - `tests/tools/test_build_market_env_shadow_validation.py`：补 CLI 参数传递断言。

- Docker 验收结果：
  - 单测命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/training_runtime.py tools/diagnostics/build_market_env_shadow_validation.py tests/unit/zservices/test_market_env_training_runtime.py tests/tools/test_build_market_env_shadow_validation.py && ruff check zservices/market_env/training_runtime.py tools/diagnostics/build_market_env_shadow_validation.py tests/unit/zservices/test_market_env_training_runtime.py tests/tools/test_build_market_env_shadow_validation.py && pytest -q -o addopts='' tests/unit/zservices/test_market_env_training_runtime.py tests/tools/test_build_market_env_shadow_validation.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`20 passed`；仅第三方 `requests` 依赖版本 warning。
  - 真实 no-write 命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/diagnostics/build_market_env_shadow_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --output-path runtime_data/tmp/market_env_shadow_training/validation_last.json ..."`。
  - 结果：约 21 秒完成，`status=shadow_validation_no_write_ready`，`formal_latest_written=false`，`formal_history_written=false`，`active_pointer_updated=false`，`formal_consumers=[]`。

- no-write 对照读数：
  - `semantic_agreement_rate_mean`：正式 `0.2428`，shadow `0.2992`，变化 `+0.0564`。
  - `turn_capture_rate_mean`：正式 `0.0697`，shadow `0.0697`，变化 `0.0000`。
  - `low_confidence_rate_mean`：正式 `0.8579`，shadow `0.9925`，变化 `+0.1346`，这是变差，说明 shadow 原始低置信更高。
  - `calibrated_low_confidence_rate_mean`：正式 `0.7551`，shadow `0.2671`，变化 `-0.4880`，这是改善，说明校准后低置信显著下降。
  - `confidence_ece_proxy_mean`：正式 `0.0564`，shadow `0.1165`，变化 `+0.0601`，这是变差，说明概率校准误差代理指标更高。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不刷新正式 `runtime_data/market_env_daily_facts_last.json`。
  - 只写 `runtime_data/tmp/market_env_shadow_training/validation/` 下的 shadow validation 产物。

- 下一步建议：
  - 推荐方案（最省心）：不要正式晋级；先分析 shadow 指标“语义一致性改善、校准后低置信改善，但原始低置信和 ECE 变差”的原因，重点看置信稳定轴和概率校准。
  - 备选方案（更强但更复杂）：做更完整 shadow validation，加入跨年份、跨指数、分市场阶段切片和 SectorEnv/市场广度旁证；代价是运行更重，仍必须 validation-only。

## 五轴主线：Shadow 置信指标分裂原因读板（北京时间 2026-05-06）

- 结论小结：
  - 本轮在 `market_env_shadow_validation_no_write_v1` 输出中新增 `confidence_split_diagnosis`。
  - 真实诊断结论为 `raw_confidence_more_conservative_but_probability_calibration_worse`。
  - 人话：shadow 候选不是简单变好；它更保守、更容易给低置信，同时概率分布更平，校准误差更高。
  - 当前不建议正式晋级。

- 我们想做什么：
  - 解释上一轮 shadow validation 的指标分裂：为什么语义一致性改善、校准后低置信下降，但原始低置信和 ECE 变差。
  - 人话：先看清“好在哪里、坏在哪里”，避免只挑好指标推进。

- 为什么对炒股赚钱有用：
  - MarketEnv 是上游环境状态层。
  - 如果候选模型更保守但概率更平，后续仓位/RL/Team Gate 可能长期把市场读成“不确定”，导致该进攻时不敢进攻，或把仓位控制逻辑带偏。
  - 所以这一步的收益是防止一个“看似更懂语义、实际概率不稳”的候选模型进入交易链。

- 流程复杂度自检：
  - 当前流程：shadow validation 已有正式/影子 summary 差值，但缺少原因归纳。
  - 新增内容：只在同一输出里增加 `confidence_split_diagnosis` 字段；不新增路径、不新增调度、不新增门禁、不新增正式消费者。
  - 防止的真实风险：只看 `semantic_agreement_rate_mean` 改善，忽视低置信和概率校准恶化。
  - 更小替代：人工读 `metric_rows`；不选，因为真实指标有同升同降，容易误判。
  - 退出条件：如果正式/影子报告缺 `confidence_system_review`，诊断返回 `missing_confidence_review`，不得推进正式链。

- 模型治理 5 问：
  - 模型在学什么：本轮不改训练，仍只验证 shadow MarketEnv 模型输出。
  - 谁生产它：`build_market_env_shadow_validation_report` 读取正式/影子 `confidence_system_review` 后生成诊断。
  - 谁消费它：diagnostics CLI、`fix-menv-1.md` 和人工评审；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：诊断缺失只阻止继续评审，不影响正式 active model 和正式 daily facts。
  - 版本与产物如何追踪：字段版本 `market_env_shadow_validation_confidence_split_diagnosis_v1`；输出仍在 `runtime_data/tmp/market_env_shadow_training/validation_last.json`。

- 架构设计师结论：
  - 当前结构：shadow validation 已复用正式 `generate_market_env_validation_report`，正式/影子报告都有 `confidence_system_review`。
  - 目标结构：在同一 no-write report 内对 raw low confidence、calibrated low confidence、ECE、top2 margin、entropy、flat rate 做差异解释。
  - 迁移动线：summary 差值 -> confidence split diagnosis -> 决定停止、切片复核或重新设计候选训练。

- 技术军师结论：
  - 支持本轮小改，因为它直接解释真实风险，不新增正式链路。
  - 反对当前晋级：shadow 的概率更平，`probability_flat_distribution_rate_mean` 上升约 `+0.2033`，这会放大环境不确定性。
  - 短期风险：把校准后低置信下降误读为“置信度已修好”。
  - 控制方式：诊断固定 `ready_for_formal_promotion=false`、`formal_consumers=[]`、`must_not_read_as` 包含 RL/交易/仓位/Team Gate 禁止项。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补充 `confidence_split_diagnosis` 只能读取同次正式/影子 `confidence_system_review`，不得新增正式指标口径。
  - `zservices/market_env/training_runtime.py`：新增 `_build_shadow_validation_confidence_split_diagnosis`。
  - `tests/unit/zservices/test_market_env_training_runtime.py`：补诊断版本、状态、by-index 差异和禁止正式接线断言。
  - `fix-menv-1.md`：追加本章节记录。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/training_runtime.py tools/diagnostics/build_market_env_shadow_validation.py tests/unit/zservices/test_market_env_training_runtime.py tests/tools/test_build_market_env_shadow_validation.py && ruff check zservices/market_env/training_runtime.py tools/diagnostics/build_market_env_shadow_validation.py tests/unit/zservices/test_market_env_training_runtime.py tests/tools/test_build_market_env_shadow_validation.py && pytest -q -o addopts='' tests/unit/zservices/test_market_env_training_runtime.py tests/tools/test_build_market_env_shadow_validation.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`20 passed`；仅第三方 `requests` 依赖版本 warning。
  - 真实 no-write 命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/diagnostics/build_market_env_shadow_validation.py --index-symbols 000001.SH 000300.SH 000905.SH 000852.SH --output-path runtime_data/tmp/market_env_shadow_training/validation_last.json ..."`。
  - 结果：约 20 秒完成，`status=shadow_validation_no_write_ready`，`formal_latest_written=false`，`active_pointer_updated=false`，`diag_status=ready`。

- 真实 no-write 诊断读数：
  - `semantic_agreement_delta=+0.0564`：语义一致性改善。
  - `turn_capture_delta=0.0000`：转折捕获无改善。
  - `raw_low_confidence_delta=+0.1346`：原始低置信变差。
  - `calibrated_low_confidence_delta=-0.4880`：校准后低置信改善。
  - `confidence_ece_proxy_delta=+0.0601`：概率校准误差变差。
  - `probability_top2_margin_mean`：变化 `-0.0271`，候选 top1/top2 更接近，区分度更弱。
  - `probability_normalized_entropy_mean`：变化 `+0.0372`，候选概率更分散。
  - `probability_flat_distribution_rate_mean`：变化 `+0.2033`，候选概率压平更严重。
  - 正式和 shadow 的主因都还是 `compressed_low_confidence_distribution`，概率压缩主因都是 `model_probability_flat_or_ambiguous`。

- 分指数重点：
  - `000300.SH`：校准后低置信从 `1.0` 降到约 `0.0228`，但 ECE 上升约 `+0.0840`，说明校准改善很大但概率误差变差。
  - `000905.SH`：校准后低置信从约 `0.9976` 降到约 `0.0229`，但 ECE 上升约 `+0.0972`。
  - `000001.SH`：原始低置信上升约 `+0.1998`，校准后低置信无改善，ECE 反而下降约 `-0.0244`。
  - `000852.SH`：原始低置信上升约 `+0.0819`，校准后低置信无改善，ECE 上升约 `+0.0837`。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不刷新正式 `runtime_data/market_env_daily_facts_last.json`。
  - 只写 tmp shadow validation 产物。

- 下一步建议：
  - 推荐方案（最省心）：停止当前 shadow 候选晋级，回到候选训练/标签设计层，优先解决概率压平和置信校准；不要继续用这个 shadow 模型做更重回测。
  - 备选方案（更强但更复杂）：若仍想保留该候选，先做跨年份/跨市场阶段切片，确认 000300/000905 的校准后低置信大幅改善是否稳定；代价是运行更重，但仍只能 validation-only。

## 五轴主线：shadow validation 每轮结果记录（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `market_env_shadow_validation_result_record_v1`。
  - 每次 `build_market_env_shadow_validation.py` 跑完后，会在 tmp validation 输出里记录本轮哪些指标改善、哪些指标变差、置信诊断是什么、建议停止还是继续 validation-only。
  - 记录写入 `runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_validation_last.json` 与 `runtime_data/tmp/market_env_shadow_training/validation/history/`，不覆盖正式 `runtime_data/market_env_validation_last.json`。

- 我们想做什么：
  - 把每次 shadow 小步实验的结果固定下来，避免下一轮覆盖 `validation_last.json` 后丢失上一轮判断。
  - 人话：一次很难找到全面改善的因子，所以每次小试都要留下“哪里进步、哪里退步、为什么停”的台账。

- 为什么对炒股赚钱有用：
  - 它不直接证明赚钱。
  - 它让 MarketEnv 改进有连续证据，后续能避免反复试同类坏候选，也能保留小步有效的方向。

- 流程复杂度自检：
  - 当前流程：shadow validation 已有 metric_rows 和 confidence_split_diagnosis，但缺少稳定的逐轮结果台账。
  - 新增内容：只在同一 tmp 输出内新增 `result_record`，并写 tmp last/history；不新增正式路径、不新增调度、不新增正式消费者。
  - 防止的真实风险：每轮结果靠人工记忆，导致后续候选比较混乱。
  - 更小替代：只写文档；不选，因为机器不可读、后续不方便自动比较。
  - 降级条件：若未来有统一实验台账服务，应把该 tmp history 合并进去，不保留第二套长期主链。

- 真实 no-write 读数：
  - `status=shadow_validation_no_write_ready`。
  - `formal_latest_written=false`，`active_pointer_updated=false`。
  - `record_version=market_env_shadow_validation_result_record_v1`。
  - `improved_metric_count=2`，`worse_metric_count=2`，`flat_metric_count=1`。
  - `confidence_diagnosis=raw_confidence_more_conservative_but_probability_calibration_worse`。
  - `promotion_recommendation=stop_current_candidate`。
  - `last_has_artifacts=true`，`history_has_artifacts=true`。

- 代码执行范围：
  - `zservices/market_env/training_runtime.py`：新增每轮 `result_record` 和 tmp last/history artifact 写入；落盘文件自身也带 `artifacts`。
  - `tests/unit/zservices/test_market_env_training_runtime.py`：补 `result_record`、last/history 存在、落盘 artifacts 自描述断言。
  - `docs/architecture/PROJECT_CONTRACTS.md`：同步 tmp shadow validation 结果记录契约。
  - `fix-menv-1.md`：追加本章节记录。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不刷新正式 daily facts，不覆盖正式 validation latest/history。

- 下一步建议：
  - 推荐方案（最省心）：按 `promotion_recommendation=stop_current_candidate` 停止当前 shadow 候选，回到概率压平和置信校准的候选设计层，做更小的候选修复。
  - 备选方案（更强但更复杂）：保留当前候选作为负例，未来新候选统一用 `result_record` 做横向比较。

## 五轴主线：概率压平与置信校准小候选设计（北京时间 2026-05-06）

- 结论小结：
  - 本轮在 `market_env_model_label_repair_design_review` 内新增 `probability_flatness_confidence_small_repair_candidate`。
  - 它把当前失败 shadow 候选固定为负例，不继续做重回测。
  - 下一轮更小候选只允许围绕概率压平和置信校准设计，不允许训练、不允许改正式标签、不允许接 RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 回到候选训练/标签设计层，先设计一个更小的修复目标。
  - 人话：当前候选语义有点进步，但概率更平、ECE 更差，所以不能继续放大；下一轮先专门修“模型没把握、概率拉不开”的问题。

- 为什么对炒股赚钱有用：
  - 它不直接证明赚钱。
  - 但如果 MarketEnv 概率一直很平，后续仓位和 RL 会长期读到“不确定市场”，容易错过该加仓的环境，也可能在风险环境里误判。
  - 小步修复概率表达，能让后续交易模块更可靠地理解市场状态。

- 流程复杂度自检：
  - 当前流程：已有失败 shadow 候选和 result_record，但还缺“下一轮更小候选该修什么”的明确边界。
  - 新增内容：只在现有模型/标签设计读板内新增一个子字段；不新增脚本、不新增训练、不新增调度、不写正式 latest/history。
  - 防止的真实风险：继续重跑当前失败候选，或者只看语义改善而忽略概率压平恶化。
  - 更小替代：只在文档写下一步建议；不选，因为无法被 no-write 和单测固定。
  - 降级条件：如果后续 no-write 看不到 flatness 或 boundary evidence，则该小候选退回等待证据。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；候选设计只定义未来应降低概率压平、提高 top2 margin，并控制 ECE。
  - 谁生产它：`generate_market_env_validation_report(write=False)` 生产只读设计字段。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工评审；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：继续使用当前正式 MarketEnv active model 和 daily facts；当前失败 shadow 候选只作为负例。
  - 版本与产物如何追踪：字段版本 `market_env_probability_flatness_confidence_small_repair_candidate_v1_readonly`；不写候选模型、不写正式产物。

- 架构设计师结论：
  - 当前结构：`market_env_model_label_repair_design_review` 已汇总概率过平、四轴边界和低波标签候选。
  - 目标结构：在同一读板内固定一个更小候选设计，只约束下一轮概率/置信修复目标。
  - 迁移动线：失败 shadow result_record -> 小候选设计 -> 未来显式批准后再生成新 shadow spec/run。

- 技术军师结论：
  - 支持本轮只读设计，因为它把“停止当前候选”和“下一轮小修复指标”固定下来。
  - 反对现在训练：当前只是设计字段，没有新的 candidate artifact，也没有新 shadow validation 结果。
  - 短期风险：把小候选字段误读成训练许可。
  - 控制方式：字段固定 `training_run_allowed_now=false`、`formal_label_change_allowed_now=false`、`feature_profile_change_allowed_now=false`、`formal_consumers=[]`。

- 真实 no-write 读数：
  - `design_status=design_review_ready`。
  - `candidate_version=market_env_probability_flatness_confidence_small_repair_candidate_v1_readonly`。
  - `candidate_status=small_repair_design_ready`。
  - 当前失败 shadow 候选：`last_promotion_recommendation=stop_current_candidate`，`must_use_as_negative_control=true`。
  - 当前正式问题读数：`flat_probability_rate_current≈0.7520`，`top2_margin_current≈0.0680`，`confidence_ece_proxy_current≈0.0564`，`calibrated_low_confidence_rate_current≈0.7551`。
  - 边界样本：`four_axis_boundary_sample_count=1454`，上一轮规则解释比例 `shadow_explained_sample_share≈0.9085`。
  - 下一轮验收口径已修正为“主目标 + 安全底线 + 可接受权衡”，不要求一次小改同时优化所有指标：
    - 主目标：`probability_flat_distribution_rate_mean` 优先下降，并且要明显超过噪音。
    - 二级确认：`probability_top2_margin_mean` 最好上升；如果没有同步上升，必须人工解释。
    - 安全底线：`confidence_ece_proxy_mean` 和 `turn_capture_rate_mean` 不能明显恶化。
    - 允许权衡：`semantic_agreement_rate_mean` 可以小幅波动，不能单独作为晋级理由。
    - 硬停止：如果只改善语义一致性，却让概率更平或 ECE 明显更差，则停止。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：扩展 `market_env_model_label_repair_design_review` 契约，新增小候选字段边界。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_probability_flatness_confidence_small_repair_candidate` 并挂入模型/标签设计读板。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补版本、负例锁定、只读边界、禁止训练和禁止接线断言。
  - `fix-menv-1.md`：追加本章节记录。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`21 passed`；仅第三方 `requests` 依赖版本 warning。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写正式 latest/history/manifest。

- 下一步建议：
  - 推荐方案（最省心）：继续只读设计下一轮 `probability_flatness_penalty_design_readonly`，按“主目标 + 安全底线”设计，不要求所有指标同时优化。
  - 备选方案（更强但更复杂）：同时设计 `label_boundary_sampling_weight_review_readonly`，用边界样本权重解决标签混淆；代价是更接近训练设计，必须更严格防止误接正式训练。

## 五轴主线：小候选验收口径修正（北京时间 2026-05-06）

- 结论小结：
  - 本轮修正 `probability_flatness_confidence_small_repair_candidate.acceptance_policy`。
  - 原先口径要求 flat rate、top2 margin、ECE、语义一致率、转折捕获多个指标同时满足，确实过严。
  - 新口径改为“主目标 + 安全底线 + 可接受权衡”，更符合小幅因子/参数调整的真实研发节奏。

- 我们想做什么：
  - 防止候选修复被不合理门禁卡死。
  - 人话：小步改进很难一次全赢；只要主问题有明确改善，其他指标没有明显伤害，就值得继续观察。

- 为什么对炒股赚钱有用：
  - 过严门禁会错杀有价值的小改进，导致系统无法逐步进化。
  - 过松门禁会把坏候选推到交易链，带来实际风险。
  - 新口径是在两者之间取平衡：允许小步改善，但不允许明显伤害关键安全指标。

- 修正后的验收口径：
  - 主目标：`probability_flat_distribution_rate_mean` 优先下降，且要明显超过噪音。
  - 二级确认：`probability_top2_margin_mean` 最好上升；若不同步，必须人工解释。
  - 辅助收益：`semantic_agreement_rate_mean` 可以小幅波动，不能单独作为晋级理由。
  - 安全底线：`confidence_ece_proxy_mean` 和 `turn_capture_rate_mean` 不能明显恶化。
  - 硬停止：只改善语义一致性但概率更平或 ECE 明显更差，必须停止。

- 真实 no-write 读数：
  - `candidate_status=small_repair_design_ready`。
  - `policy_version=small_repair_tradeoff_policy_v1_readonly`。
  - `principle=小幅因子或参数调整不要求所有指标同时优化；先看主目标是否改善，再看安全底线是否被明显打破。`
  - `ready_for_training_run=false`。
  - `formal_consumers=[]`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补充小修复验收必须采用“主目标 + 安全底线 + 可接受权衡”。
  - `zservices/market_env/validation_report_service.py`：将 `candidate_acceptance_metrics` 改为 `acceptance_policy`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：改为断言主目标、安全底线、可接受权衡和停止条件。
  - `fix-menv-1.md`：追加本章节记录。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`21 passed`；仅第三方 `requests` 依赖版本 warning。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写正式 latest/history/manifest。

- 下一步建议：
  - 推荐方案（最省心）：继续只读设计 `probability_flatness_penalty_design_readonly`，只围绕 flat rate 主目标和 ECE/turn 安全底线展开。
  - 备选方案（更强但更复杂）：同时做 label boundary sampling 权重设计，但必须保留同样的“主目标 + 安全底线”口径。

## 五轴主线：概率压平惩罚只读设计（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `probability_flatness_penalty_design_readonly`。
  - 它只设计未来候选可评估的 flatness penalty 思路，不改训练代码、不写候选模型、不改正式参数。
  - 它吸纳前面结果：shadow replay 的 top2 margin 改善作为正向旁证，shadow validation 的 ECE 恶化作为负例。

- 我们想做什么：
  - 在“主目标 + 安全底线”口径下，明确下一轮小候选如何优先降低 `probability_flat_distribution_rate_mean`。
  - 人话：不是马上调参数，而是先把“怎么减少模型老是犹豫”设计清楚，并防止再次出现“语义好一点但概率更糟”的候选。

- 为什么对炒股赚钱有用：
  - MarketEnv 概率长期偏平，会让后续系统总读成“不确定市场”。
  - 这会影响仓位、RL 和交易计划对市场状态的使用。
  - 先降低概率压平，有助于后续模块更清楚地区分环境，但仍不能直接当赚钱结论。

- 吸纳前序工作：
  - 正向旁证：`minimal_four_axis_candidate_shadow_replay_review` 中 `top2_margin_mean_delta≈+0.0282`，说明概率边界不是完全不可修。
  - 负例约束：`market_env_shadow_validation_result_record_v1` 给出 `promotion_recommendation=stop_current_candidate`，失败模式是 `semantic_improved_but_probability_flatter_and_ece_worse`。
  - 记录口径：后续新候选必须和当前 formal summary 以及 tmp shadow validation last 负例比较。

- 流程复杂度自检：
  - 当前流程：已有小候选范围和权衡策略，但还缺 flatness penalty 的具体只读设计。
  - 新增内容：只在同一个小候选字段内新增子读板；不新增脚本、不训练、不写 artifact、不新增正式消费者。
  - 防止的真实风险：下一步直接调参数，却说不清如何降低 flat rate，也说不清如何防止 ECE 变差。
  - 更小替代：只写“降低 flat rate”；不选，因为缺少负例、基线和安全底线。
  - 停止条件：如果不能定义噪音带、ECE/turn 大幅恶化阈值和负例比较口径，不进入 shadow run。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；只定义未来可能加入的概率压平惩罚目标。
  - 谁生产它：`generate_market_env_validation_report(write=False)` 生产只读设计字段。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工评审；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：继续使用当前正式 MarketEnv active model；当前失败 shadow 候选作为负例。
  - 版本与产物如何追踪：字段版本 `probability_flatness_penalty_design_v1_readonly`；不写候选模型、不写正式产物。

- 真实 no-write 读数：
  - `candidate_status=small_repair_design_ready`。
  - `design_version=probability_flatness_penalty_design_v1_readonly`。
  - `design_status=penalty_design_ready`。
  - 基线：`probability_flat_distribution_rate_mean≈0.7520`，`probability_top2_margin_mean≈0.0680`，`confidence_ece_proxy_mean≈0.0564`，`calibrated_low_confidence_rate_mean≈0.7551`。
  - 候选惩罚项：
    - `flat_distribution_penalty`：目标是降低 flat rate。
    - `top2_margin_floor_reward`：软目标是提高 top2 margin，但不强迫所有样本高置信。
    - `ece_safety_penalty`：防止错误高置信和 ECE 大幅恶化。
  - 明确不要求：`all_metrics_improve_in_same_run`、`semantic_agreement_rate_must_improve`、`top2_margin_must_improve_if_flat_rate_clear_improves`。
  - `ready_for_training_run=false`，`ready_for_formal_promotion=false`，`formal_consumers=[]`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补充 `probability_flatness_penalty_design_readonly` 只能做只读设计，不得改训练代码或正式参数。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_probability_flatness_penalty_design_readonly` 并挂入小候选字段。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补设计版本、吸纳前序结果、禁止训练和权衡策略断言。
  - `fix-menv-1.md`：追加本章节记录。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`21 passed`；仅第三方 `requests` 依赖版本 warning。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写正式 latest/history/manifest。

- 下一步建议：
  - 推荐方案（最省心）：继续只读定义 `noise_band_for_flat_rate_delta` 和 `large_worsening_threshold_for_ece_and_turn_capture`，这是未来允许 shadow run 前必须补齐的两个阈值。
  - 备选方案（更强但更复杂）：同步设计 label boundary sampling 权重，但仍不建议现在进入训练。

## 五轴主线：概率压平小候选软阈值设计（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `threshold_policy_readonly`。
  - 它定义 `noise_band_for_flat_rate_delta` 和 `large_worsening_threshold_for_ece_and_turn_capture`。
  - 这些阈值是未来 shadow run 前的软设计参考，不是正式晋级门禁，不改训练、不接正式消费者。

- 我们想做什么：
  - 把“主目标 + 安全底线”落成可读阈值。
  - 人话：下一轮如果 flat rate 只降一点点，不能吹成进步；如果 ECE 或转折捕获明显变差，也不能因为主目标改善就放行。

- 为什么对炒股赚钱有用：
  - 没有噪音带，系统容易把随机小波动当成真实进步。
  - 没有安全底线，系统可能为了一个指标改善牺牲更关键的市场判断能力。
  - 这一步的收益是让小步迭代更稳，不把坏候选推进后续交易链。

- 阈值设计：
  - `probability_flat_distribution_rate_mean`：
    - `noise_band_abs=0.01`：1 个百分点以内先视为噪音。
    - `weak_improvement_delta_lte=-0.01`：下降 1 个百分点以上算弱改善。
    - `clear_improvement_delta_lte=-0.02`：下降 2 个百分点以上算清晰小步改善。
  - `confidence_ece_proxy_mean`：
    - `review_required_delta_gte=0.01`：上升 1 个百分点以上需要人工复核。
    - `large_worsening_delta_gte=0.02`：上升 2 个百分点以上视为明显恶化。
  - `turn_capture_rate_mean`：
    - `review_required_delta_lte=-0.01`：下降 1 个百分点以上需要人工复核。
    - `large_worsening_delta_lte=-0.02`：下降 2 个百分点以上视为明显伤害。

- 决策例子：
  - 继续观察：`flat_rate_delta <= -0.02` 且 `ece_delta < 0.01` 且 `turn_capture_delta > -0.01`。
  - 人工复核：flat rate 清晰改善，但 ECE 或 turn capture 轻微触碰复核区。
  - 停止候选：flat rate 没有弱改善，或 ECE 上升 `>=0.02`，或 turn capture 下降 `<=-0.02`。

- 真实 no-write 读数：
  - `design_status=penalty_design_ready`。
  - `policy_version=probability_flatness_threshold_policy_v1_readonly`。
  - `thresholds_are=soft_design_thresholds_not_formal_promotion_gates`。
  - baseline：`probability_flat_distribution_rate_mean≈0.7520`，`confidence_ece_proxy_mean≈0.0564`，`turn_capture_rate_mean≈0.0697`。
  - `ready_for_shadow_run=false`。
  - `formal_consumers=[]`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：同步阈值只能作为 shadow run 前软设计参考。
  - `zservices/market_env/validation_report_service.py`：新增 `threshold_policy_readonly`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补软阈值、非正式门禁、禁止 shadow run 断言。
  - `fix-menv-1.md`：追加本章节记录。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`21 passed`；仅第三方 `requests` 依赖版本 warning。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写正式 latest/history/manifest。

- 下一步建议：
- 推荐方案（最省心）：到此先停止继续扩写概率压平材料；下一步若继续推进，应进入“新候选 shadow run 前准备检查”，确认是否已有足够设计进入一次小规模 shadow run。

## 五轴主线：RSI 5 日变化特征瘦身 shadow-only 复核台账（北京时间 2026-05-07）

- 结论小结：
  - 当前方向符合 `fix-menv-1`：仍围绕 MarketEnv 五轴主线中的概率压平、置信稳定和转折捕获问题推进。
  - 本轮不恢复旧标签市场，不新增第二套 MarketEnv 主链，不改变正式 `index_core_v5`，只验证 `rsi_5d_change` 是否放大低置信和概率压平。
  - 当前候选只能是 shadow-only：`candidate_objective=rsi_5d_change_feature_slimming_v1` + `model_feature_profile=index_core_v5_no_rsi_5d_change_shadow`。

- 我们想做什么：
  - 复用现有 `train_market_env_shadow_dry_run.py` 和 `build_market_env_shadow_validation.py`，对 RSI 5 日变化特征瘦身候选做多 seed / 多窗口复核。
  - 人话：不是立刻删正式特征，而是先看“少一个 RSI 短期冲击特征”后，模型是不是更少看不清、更少概率压平。

- 为什么对炒股赚钱有用：
  - 如果短期 RSI 冲击会让大盘环境概率更平、置信更低，后续 RL、选股、仓位可能把本来只是短期扰动的行情误读成状态切换。
  - 如果瘦身后概率更清楚但转折捕获下降或 ECE 变差，说明它可能让系统错过真实变盘，不能为了“看起来更有把握”牺牲风险识别。

- 流程复杂度自检：
  - 当前流程：已有一次 seed=42 / window_days=730 的 shadow dry-run + shadow validation。
  - 新增内容：只增加同一脚本的 3 个 seed、3 个窗口组合复核；不新增字段、不新增长期 schema、不新增门禁、不新增正式产物。
  - 防止的真实风险：单次训练噪音被误读成可晋级候选。
  - 更小替代：只记录单次结果；不选，因为无法判断 seed / 窗口稳定性。
  - 删除/降级条件：若多 seed / 多窗口不稳定，则停止该候选，只保留为负例或观察记录。

- 模型治理 5 问：
  - 模型在学什么：仍是 KMeans 聚类标签，Transformer 复现聚类结果；本轮只改变 shadow 特征 profile，移除 `rsi_5d_change`。
  - 谁生产它：`run_market_env_shadow_training_dry_run`，且必须显式传 `candidate_objective=rsi_5d_change_feature_slimming_v1`。
  - 谁消费它：仅 `build_market_env_shadow_validation.py` 和 `runtime_data/tmp/market_env_shadow_training/validation/` 的 no-write 对照；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：不影响正式 active pointer；失败即停止候选，继续使用正式 `index_core_v5`。
  - 版本与产物如何追踪：manifest 写在 `runtime_data/tmp/market_env_shadow_training/`，validation 台账写在 `runtime_data/tmp/market_env_shadow_training/validation/`；不得写正式 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：正式 active profile 是 `index_core_v5` 共 16 维；shadow 候选 profile 是 `index_core_v5_no_rsi_5d_change_shadow` 共 15 维。
  - 目标结构：保持正式主链不变，只在 tmp shadow 目录形成多 seed / 多窗口证据。
  - 迁移动线：单次 shadow 结果 -> 多 seed / 多窗口 no-write 复核 -> 若稳定，仅进入 shadow-only 候选评审；仍不得直接切 active profile。

- 技术军师结论：
  - 支持继续复核，不支持正式晋级。
  - 支持点：最近 seed=42 / 730 日结果显示 5 个指标改善、1 个持平，值得验证稳定性。
  - 反对点：`turn_capture_rate_mean` 未改善，`confidence_ece_proxy_mean` 小幅变差；单次结果不能证明赚钱能力。
  - 短期风险：不同 seed / window 下改善消失。
  - 长期风险：继续围绕代理标签一致率调特征，偏离“多指数共识 + 近期状态 + 转折风险 + 不确定性表达”的业务目标。
  - 替代方案：若复核失败，停止 RSI 瘦身，转向多指数共识读法审计或重新设计训练目标。

- 已知单次 no-write 结果：
  - `semantic_agreement_rate_mean`：`0.2446 -> 0.2625`，改善 `+0.0179`。
  - `turn_capture_rate_mean`：`0.0684 -> 0.0684`，持平。
  - `low_confidence_rate_mean`：`0.8578 -> 0.8264`，改善 `-0.0315`。
  - `calibrated_low_confidence_rate_mean`：`0.5114 -> 0.2652`，改善 `-0.2461`。
  - `confidence_ece_proxy_mean`：`0.0604 -> 0.0627`，小幅变差 `+0.0023`。
  - `probability_top2_margin_mean`：`0.0680 -> 0.0712`，改善 `+0.0032`。
  - `probability_flat_distribution_rate_mean`：`0.7524 -> 0.7201`，改善 `-0.0324`。

- 下一轮推荐复核：
  - seed：`7 / 42 / 99`。
  - window_days：`365 / 730 / 1095`。
  - 主目标：`probability_flat_distribution_rate_mean` 下降、`probability_top2_margin_mean` 上升、低置信下降。
  - 安全底线：`turn_capture_rate_mean` 不下降，`confidence_ece_proxy_mean` 不能明显恶化。
  - 边界：所有产物只允许写 `runtime_data/tmp/market_env_shadow_training/`，不得复制到正式 registry/history/daily facts。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写正式 registry/history/daily facts，不改 active pointer。

- 下一步建议：
  - 推荐方案（最省心）：立即执行 9 组 shadow-only no-write 复核，并把汇总结果回填到本节。
  - 备选方案（更强但更复杂）：先做多指数共识读法审计；代价是不能判断 RSI 瘦身改善是否稳定。

- 多 seed / 多窗口复核结果（北京时间 2026-05-07）：
  - Docker 命令口径：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/train_market_env_shadow_dry_run.py ..."` + `docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_shadow_validation.py ..."`。
  - 执行范围：`seed=7 / 42 / 99`，`window_days=365 / 730 / 1095`，共 9 组。
  - 正式链路确认：9 组均 `formal_latest_written=false`、`formal_history_written=false`、`active_pointer_updated=false`，未写正式 registry/history/daily facts。
  - `365` 日窗口：3 个 seed 的语义一致率改善约 `+0.0313 ~ +0.0367`，但 raw 低置信恶化约 `+0.1267 ~ +0.1279`，ECE 恶化约 `+0.0247 ~ +0.0290`，top2 margin 下降约 `-0.0155`，flat rate 恶化约 `+0.1142 ~ +0.1181`。
  - `730` 日窗口：3 个 seed 的语义一致率改善约 `+0.0167 ~ +0.0185`，raw 低置信改善约 `-0.0306 ~ -0.0323`，calibrated 低置信改善约 `-0.2461`，top2 margin 改善约 `+0.0032`，flat rate 改善约 `-0.0314 ~ -0.0348`，ECE 小幅恶化约 `+0.0012 ~ +0.0023`。
  - `1095` 日窗口：结果混合；seed=7 的 flat rate 改善 `-0.0580`、top2 margin 改善 `+0.0067`、ECE 改善 `-0.0160`，但语义一致率下降 `-0.0078`；seed=42/99 的语义一致率改善，但 top2 margin 小降、flat rate 小幅恶化。
  - 转折捕获：9 组 `turn_capture_rate_mean` 均持平，未证明 RSI 瘦身能改善转折捕获。

- 复核结论：
  - 候选没有通过稳定性验收：只有 `730` 日窗口表现稳定改善，`365` 日窗口明显违背主目标和安全底线，`1095` 日窗口指标取舍不稳定。
  - 人话：去掉 `rsi_5d_change` 有时让模型更清楚，但换一个训练窗口就可能让概率更平、低置信更高；这不是可以放进真钱链路的稳定改进。
  - 当前处置：停止 `index_core_v5_no_rsi_5d_change_shadow` 的正式晋级，不继续包装成 active profile 候选；只保留为 shadow-only 证据和“窗口敏感”负例。

- 下一步建议：
  - 推荐方案（最省心）：停止 RSI 瘦身候选晋级，转向多指数共识读法审计，判断 3/4 指数一致时是否能更稳定表达大盘状态。
  - 备选方案（更强但更复杂）：回到训练目标设计层，重新设计概率压平 / 置信校准候选；代价是必须先补训练目标、manifest、回退和消费者边界，不能直接复跑当前瘦身 profile。

## 五轴主线：多指数共识读法只读审计（北京时间 2026-05-07）

- 结论小结：
  - 本轮按推荐方案转向多指数共识读法审计，未新增代码、未新增 schema、未新增正式产物。
  - 现有 `market_env_validation` 已有 `multi_index_divergence`、`multi_index_axis_consensus_review`、`market_env_axis_accuracy_priority_review`，足够先做 no-write 审计。
  - 当前不支持把 `3/4` 指数一致直接接成交易、仓位或 Team Gate 信号；它只能作为大盘状态共识的只读读法继续观察。

- 我们想做什么：
  - 复用现有 4 指数 validation，判断多指数分歧是否集中、错配是否有跨指数共识、下一步应先看哪条轴。
  - 人话：不再盯着单个特征，而是看沪深300、中证500、上证、中证1000 是否在说同一个大盘故事。

- 为什么对炒股赚钱有用：
  - 单指数容易偏，尤其 `000852.SH` 与核心大盘指数分歧较高时，单看一个指数可能误判环境。
  - 多指数共识能帮助后续识别“大盘普遍一致”还是“结构分化”，但当前只能指导人工复盘和后续只读设计，不能直接下单或调仓。

- 流程复杂度自检：
  - 当前流程：已有 MarketEnv no-write validation 和多指数分歧/共识读板。
  - 新增内容：只新增本过程记录，不新增代码、字段、报告入口、调度或门禁。
  - 防止的真实风险：继续重复调 RSI / 概率压平特征，而忽略多指数结构分歧这个业务事实。
  - 更小替代：只在最终回复口头说明；不选，因为后续容易重复跑同一轮审计。
  - 删除/降级条件：若后续正式报告已有稳定多指数共识章节，本节只作为历史过程记录，不再继续扩写。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只读取正式 active MarketEnv daily facts 的概率 Top1、置信和 K 线语义代理。
  - 谁生产它：`generate_market_env_validation_report(write=False)`。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工复盘；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：no-write 报告失败则不更新任何正式产物，继续使用现有正式 active pointer。
  - 版本与产物如何追踪：临时产物为 `runtime_data/tmp/market_env_multi_index_consensus_no_write_20260507.json`，不覆盖 `runtime_data/market_env_validation_last.json`。

- 架构设计师结论：
  - 当前结构：MarketEnv 正式主表达仍是 `probability_distribution`，多指数审计已在 validation 层存在。
  - 目标结构：复用现有 validation 层，把多指数共识作为只读人工读法，不上升为训练 target、RL observation 或交易开关。
  - 迁移动线：4 指数 no-write 摘要 -> 多指数分歧/错配共识 -> 判断下一步是共识读法审计、五轴修复还是停止。

- 技术军师结论：
  - 支持本轮只读审计，因为它更贴近大盘状态判断。
  - 反对新增字段或直接把 `3/4` 共识接到正式链路；当前语义一致率、转折捕获和低置信仍弱。
  - 短期风险：把“指数之间标签一致”误读成“能赚钱”。
  - 长期风险：如果不区分核心指数和小盘指数权重，可能把结构性分化误判为整体大盘共识。
  - 可落地替代方案：后续若继续，只做 validation-only 的 `3/4` 共识人工读法抽样，不改变模型、训练、交易或仓位。

- Docker no-write 审计：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000300.SH 000905.SH 000001.SH 000852.SH --no-write > runtime_data/tmp/market_env_multi_index_consensus_no_write_20260507.json"`。
  - 结果：命令完成，产物写入 tmp 路径；未覆盖正式 `runtime_data/market_env_validation_last.json`。

- no-write 关键读数：
  - `index_count_ready=4`，`as_of_date_max=2026-04-30`。
  - `semantic_agreement_rate_mean=0.2446`，仍低。
  - `turn_capture_rate_mean=0.0684`，转折捕获仍弱。
  - `low_confidence_rate_mean=0.8578`，低置信仍高。
  - `calibrated_low_confidence_rate_mean=0.5114`，校准后低置信仍高。
  - `confidence_ece_proxy_mean=0.0604`。
  - `multi_index_divergence_rate_mean=0.2404`。
  - `common_trade_dates=837`。
  - `consensus_top_driver_axis=semantic_mismatch_axis`。
  - `recommended_next_axis=confidence_stability_axis`。

- 多指数分歧读法：
  - 分歧最高：`000001.SH` vs `000852.SH`，`divergence_rate=0.5568`。
  - 次高：`000300.SH` vs `000852.SH`，`divergence_rate=0.5114`。
  - `000300.SH` vs `000001.SH` 分歧较低，`divergence_rate=0.1565`。
  - 人话：核心大盘指数之间更接近，小盘/中证1000 与核心指数分歧明显；后续不能简单一票否决，也不能把 4 指数全等当硬要求。

- 跨指数错配共识：
  - 最大错配：`low_volatility -> neutral`，`sample_count=770`，覆盖 4 指数，低置信率约 `80.65%`，medium 波动占 `516/770`，转折上下文约 `44.81%`。
  - 第二错配：`trend_down -> high_volatility`，`sample_count=304`，覆盖 4 指数，低置信率约 `90.46%`，medium 波动占 `278/304`。
  - 第三错配：`trend_down -> neutral`，`sample_count=217`，覆盖 4 指数，低置信率约 `78.80%`。
  - 人话：当前主问题仍不是某个指数偶然错，而是跨指数共同出现“低置信 + medium 波动 + 语义边界不清”。

- 当前处置：
  - 支持继续多指数共识只读审计。
  - 不支持把 `3/4` 指数一致读作正式交易信号、仓位信号或 Team Gate 信号。
  - 不新增代码；现有读板已足够支持下一步人工读法抽样。

- 下一步建议：
  - 推荐方案（最省心）：基于现有 no-write 产物做 `3/4` 共识人工读法抽样，优先看核心指数 `000300.SH / 000001.SH` 与 `000905.SH / 000852.SH` 是否形成一致或结构分化。
  - 备选方案（更强但更复杂）：新增 validation-only 的 `3_of_4_consensus_read` 短摘要；代价是新增字段和测试，当前不建议，除非人工抽样证明现有字段读起来不够直接。

- `3/4` 共识人工读法抽样（北京时间 2026-05-07）：
  - 数据源：只读读取正式 active daily facts CSV，覆盖 `000300.SH / 000001.SH / 000905.SH / 000852.SH`，未写任何正式 latest/history。
  - 抽样范围：共同交易日 `818` 个。
  - 共识分布：`4/4` 一致 `307` 天，`3/4` 一致 `217` 天，`2/4` 分裂 `294` 天。
  - 最近 `4/4` 样本：`2026-04-20` 四指数均为 `neutral`，平均 top1 概率约 `0.2718`；`2026-04-14 / 2026-04-13 / 2026-04-10` 四指数均为 `trend_down`，平均 top1 概率约 `0.2682 / 0.2883 / 0.3104`。
  - 最近 `3/4` 样本：`2026-04-21 / 2026-04-22` 为 `neutral` 三票，`000001.SH` 为 `low_volatility`；核心指数 `000300.SH` 与 `000001.SH` 不一致，中小盘 `000905.SH / 000852.SH` 一致。
  - 最近 `2/4` 分裂样本：`2026-04-23` 到 `2026-04-30` 多日呈现 `000300.SH / 000001.SH = low_volatility`，`000905.SH / 000852.SH = neutral`。
  - 人话读法：近期不是“全市场明确同一种状态”，而是核心大盘偏低波，中小盘偏中性；这更像结构分化，不适合用一个总标签直接驱动仓位。
  - 置信读法：近期样本平均 top1 概率多在 `0.26 ~ 0.32`，说明即使出现 3/4 或 4/4 一致，也仍是低置信共识，不能包装成强交易信号。

- 人工读法结论：
  - `4/4` 一致可作为“大盘状态共识较强”的只读提示，但当前置信普遍低，仍不能直接接仓位。
  - `3/4` 一致必须先看核心指数是否同向；若 `000300.SH / 000001.SH` 不同向，只能读作“多数标签一致但核心分歧仍在”。
  - `2/4` 且核心/中小盘各自成组时，应读作结构分化，而不是硬选多数标签。
  - 当前不需要新增 `3_of_4_consensus_read` 字段；现有 daily facts + validation 读板足够支撑人工抽样。

- 下一步建议：
  - 推荐方案（最省心）：停止新增字段，先把该读法用于人工复盘：`4/4` 看共识、`3/4` 看核心指数是否同向、`2/4` 看是否核心/中小盘分裂。
  - 备选方案（更强但更复杂）：如果后续人工反复需要这张表，再新增 validation-only 短摘要；代价是要加契约、测试和防误读护栏。

## 阶段路线收口：KM 概率底座 + 分层弱监督只读原型（北京时间 2026-05-07）

- 结论小结：
  - 当前不新建 `fix-menv-2.md`，本路线仍记录在 `fix-menv-1.md`。
  - 当前阶段主线不是继续给 MarketEnv 堆字段，也不是立即重训多个 KMeans。
  - 推荐路线是：保留当前 KM/Transformer 概率底座，先做分层弱监督只读原型；只有只读原型证明更稳定、更清楚、更能解释五轴缺口后，才考虑 shadow feature、shadow label 或监督模型。

- 我们想做什么：
  - 把 MarketEnv 从“单个 5 类概率 Top1 标签”收敛为“概率底座 + 分层市场状态解释”。
  - 人话：不是让 KM 一句话决定市场，而是让它提供一块证据，再结合长期底色、近期节奏、多指数共识、涨跌家数、板块和不确定性，把市场状态说清楚。

- 为什么对炒股赚钱有用：
  - 当前五轴仍不理想，继续围绕单日标签和单个特征调参，容易让 RL 或计划生成学到噪音。
  - 分层读法更接近真实交易判断：先看大方向，再看近期节奏，再看广度/板块是否确认，最后看置信和分歧。
  - 这一步仍不直接证明赚钱；它的直接收益是降低“市场状态描述错、RL 输入错、计划仓位错”的上游风险。

- 流程复杂度自检：
  - 当前流程：已有 MarketEnv validation、SectorEnv validation、market breadth、multi-index no-write 读板和 `fix-menv-1.md` 记录。
  - 新增内容：只新增本路线记录；不新增代码、不新增 schema、不新增模型、不新增正式消费者。
  - 防止的真实风险：继续扩写字段和候选，但没有改变“市场状态说不清”的核心问题。
  - 不新增的后果：后续容易重复回到“喂更多特征给 KM / 多跑 shadow / 新增读板”的低效路线。
  - 更小替代：只在最终回复口头说明；不选，因为后续 AI 容易丢失这次方向决策。
  - 删除/降级条件：如果分层只读原型不能比当前 KM Top1 更稳定、更可解释，或不能解释五轴缺口，则停止本路线，不进入 shadow/RL。

- 模型治理 5 问：
  - 模型在学什么：本阶段不训练新模型；KM/Transformer 仍输出当前 5 类概率分布，分层只读原型只做后处理解释。
  - 谁生产它：短期由 diagnostics/no-write 脚本复用现有 daily facts、market breadth、SectorEnv validation 和多指数事实。
  - 谁消费它：仅人工复盘、`fix-menv-1.md`、后续 no-write 报告；正式训练、RL、计划生成、仓位、Team Gate 不消费。
  - 失败时如何回退：无正式行为变化；分层读法失败则继续只读，回到当前正式 `index_core_v5` + validation 读板。
  - 版本与产物如何追踪：短期只写 `runtime_data/tmp/` no-write 样例；若未来进入 shadow feature/label，再另补 manifest、latest/history、回退和消费者边界。

- 架构设计师结论：
  - 当前结构：MarketEnv 正式模型仍是 `market_env_kmeans_transformer_v1 / index_core_v5`，SectorEnv 仍是 `sector_env_calibration_v1 / sector_summary_features_v1`，market breadth 是 facts-only 旁证。
  - 目标结构：形成只读 `MarketStateLayeredShadow v0` 样例，输出长期底色、中期结构、近期节奏、今日概率、多指数共识、广度确认、板块旁证、不确定性和五轴风险提示。
  - 迁移动线：现有 facts -> no-write 分层样例 -> 弱标签稳定性验证 -> shadow feature/label 评审 -> 监督/多任务模型候选 -> RL/计划生成 offline ablation。

- 技术军师结论：
  - 支持 `KM + 分层弱监督` 作为当前主线收口，因为它比继续调单个特征更贴近真实炒股业务。
  - 反对现在直接做多个 KMeans：多个 KM 会把一个黑盒变成多个黑盒，簇命名和稳定性仍要靠规则解释。
  - 反对现在直接接 RL/计划生成：当前五轴弱，低置信高，直接接会放大错误输入。
  - 短期风险：分层规则变成新的硬编码黑箱。
  - 控制方式：每个分层结论必须写清证据来源、窗口、置信和禁止用途；先 no-write，不改正式消费者。

- 推荐技术路线：
  - P0：只读分层样例。
    - 窗口：`3 / 7 / 10 / 20 / 60 / 120 / 252`。
    - 输出：长期底色、中期结构、近期节奏、今日 KM 概率、多指数共识、涨跌家数确认、板块确认、不确定性、人话结论。
    - 产物：只写 `runtime_data/tmp/`。
  - P1：弱标签稳定性验证。
    - 验证分层读法是否比 KM Top1 更少跳变、更能解释转折和结构分化。
    - 不看单次收益当主结论，收益/回撤/波动只作辅助。
  - P2：shadow feature / shadow label 评审。
    - 只把稳定的数值化维度作为候选，例如长期趋势分数、位置分数、多指数一致度、广度分数、不确定性分数。
    - 仍不得接正式 RL/计划生成。
  - P3：监督或多任务模型候选。
    - 只有 P1/P2 证明弱标签稳定后，才考虑 LightGBM/CatBoost/多任务模型学习这些维度。
    - KM 保留为相似环境/无监督对照，不再作为唯一主判官。
  - P4：RL / 计划生成 offline ablation。
    - 比较有无这些环境输入时，收益、回撤、换手、稳定性是否改善。
    - 通过前不得进入正式 observation、cap_factor、订单、仓位或 Team Gate。

- 明确不推荐路线：
  - 不推荐直接把长期底色、近期节奏、广度、板块全部喂给当前 KM 重训。
  - 不推荐马上做多个 KM 分别负责趋势/波动/位置/广度。
  - 不推荐把 `牛市 / 熊市` 硬标签直接喂给 RL。
  - 不推荐继续为了报告更完整而新增字段、读板或门禁。

- 五轴对应读法：
  - 趋势轴：长期底色 + 中期结构 + KM 趋势概率。
  - 波动轴：20/60 日波动分位 + KM 高/低波概率。
  - 位置轴：60/120/252 日高低位、回撤和修复。
  - 转折轴：近期节奏变化、多指数分裂、广度/板块背离。
  - 置信稳定轴：KM 熵、top2 margin、低置信、多指数一致度、短状态段。

- 停止条件：
  - 分层样例仍只是换说法，不能减少跳变或解释分歧，则停止。
  - 分层结论大量依赖主观阈值且无法回测，则停止。
  - 多指数、广度、板块旁证经常互相打架且无法形成稳定读法，则停止。
  - 任何阶段想接 RL/计划生成但没有 offline ablation、manifest、回退和消费者边界，则停止。

- 下一步建议：
  - 推荐方案（最省心）：实现一次 no-write `MarketStateLayeredShadow v0` 样例，不新增正式字段，不改模型，不接消费者。
  - 备选方案（更强但更复杂）：设计多个 KM 或直接监督模型；代价高、解释不稳，当前证据不足，不建议。
  - 备选方案（更强但更复杂）：设计 label boundary sampling 权重，但这会更接近训练策略，当前不是优先项。

## P0 MarketStateLayeredShadow v0 最小实现记录（北京时间 2026-05-07）

- 结论小结：
  - 已按当前路线推进 P0，不直接推进 P1-P4 正式化。
  - P0 只新增 no-write 分层样例入口，复用现有 MarketEnv daily facts、market breadth 与 SectorEnv validation。
  - 该产物只写 `runtime_data/tmp/market_state_layered_shadow/`，不得作为 RL、计划生成、订单、仓位、Team Gate 或训练目标输入。

- 我们想做什么：
  - 用同一批既有事实生成“长期底色 / 中期结构 / 近期节奏 / 位置 / 今日 KM 概率 / 多指数共识 / 广度和板块旁证 / 不确定性”的最近样例。
  - 人话：先看这套读法能不能把当前市场说清楚，而不是继续让 5 类 Top1 单标签硬扛所有解释职责。

- 为什么对炒股赚钱有用：
  - 如果市场状态描述不清，RL 或计划生成后续会把噪音当环境输入，容易在错误行情里学错动作。
  - P0 不直接产生赚钱结论，它的收益是降低后续接线前的误读风险。

- 做完如何判断有没有用：
  - 输出样例必须能解释多指数是否形成 3/4 共识、概率是否偏平、广度/板块是否确认，以及当前不确定性来自哪里。
  - 如果样例只是换话术，不能解释五轴缺口或结构分歧，则停止，不进入 P1/P2。

- 调研结果：
  - 复用数据源：`runtime_data/market_env_daily_facts_last.json` 解引用 CSV、`runtime_data/market_breadth_daily_last.json`、`runtime_data/sector_env_validation_last.json`。
  - 复用消费者边界：人工复盘 / `fix-menv-1.md` 路线验证；正式消费者为空。
  - 直接影响：新增 diagnostics 脚本、最小测试、README / PROJECT_CONTRACTS 边界说明。
  - 间接影响：RL、交易、仓位、Team Gate、训练 target 不受影响，因为产物写明禁止用途且不写正式 latest/history。
  - 本次类型：扩展，但限定为 no-write diagnostics 扩展，不新增正式模型主链。

- 架构设计师结论：
  - 当前结构：正式 MarketEnv 仍是 `market_env_kmeans_transformer_v1 / index_core_v5`，Market breadth 和 SectorEnv validation 只读旁证已存在。
  - 目标结构：新增 `tools/diagnostics/build_market_state_layered_shadow.py` 作为 P0 临时诊断入口。
  - 迁移动线：现有 facts -> P0 tmp 样例 -> 若有效再做 P1 稳定性验证；不得跳到正式 RL 或计划生成。

- 技术军师结论：
  - 支持本轮 P0，因为它产生可验证状态变化，并且不会把弱规则接到真钱链路。
  - 反对一次性“P0-P4 都做完”的执行方式，因为 P1-P4 必须由 P0 证据触发，否则会把未经验证的分层读法包装成模型能力。
  - 代价：新增一个诊断脚本和少量文档边界；好处是避免继续污染已很重的 MarketEnv validation report。

- 代码执行动作：
  - 新增 `tools/diagnostics/build_market_state_layered_shadow.py`。
  - 新增 `tests/tools/test_build_market_state_layered_shadow.py`。
  - 更新 `README.md` 与 `docs/architecture/PROJECT_CONTRACTS.md` 的 P0 no-write 边界。

- 下一步建议：
  - 推荐方案：Docker 内运行 P0 脚本，检查最近样例是否能解释 2026-04-30 前后的结构分化和不确定性。
  - 备选方案：若 P0 样例读法混乱，立即停止分层路线，回到 MarketEnv 标签/置信度治理，不继续扩 P1-P4。

- Docker 验证结果：
  - 测试命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m pytest tests/tools/test_build_market_state_layered_shadow.py --no-cov -q"`。
  - 测试结果：`2 passed`。
  - 脚本命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_state_layered_shadow.py --index-symbols 000300.SH 000905.SH 000001.SH 000852.SH --sample-days 10"`。
  - 脚本结果：生成 `runtime_data/tmp/market_state_layered_shadow/market_state_layered_shadow_last.json`；`facts_only=true`、`formal_consumers=[]`、`formal_latest_written=false`、`formal_history_written=false`、`active_pointer_updated=false`。
  - 最新样例日期：`2026-04-30`。
  - 最新样例人话读法：长期底色分裂为 `sideways=2 / upward=2`，近期节奏分裂为 `downward=2 / sideways=1 / upward=1`，KM Top1 分裂为 `low_volatility=2 / neutral=2`，位置轴有 `near_60d_high=3/4` 共识。
  - 广度旁证：`market_breadth_daily` 为 `YELLOW`，指数/板块方向向上，个股方向偏平；说明不是全面强一致上涨。
  - 不确定性：4 个指数均出现低置信或概率偏平特征，读作 `signals_split_or_low_confidence`。
- P0 初步业务结论：分层样例能把“位置偏高位，但长期底色、近期节奏和 KM Top1 分裂”说清楚，比单日 `low_volatility / neutral` Top1 更贴近人工复盘；但它仍只是解释样例，不得接正式 RL 或计划生成。

## P0.5 趋势轴多周期共振 no-write 对照（北京时间 2026-05-07）

- 结论小结：
  - 用户同意优先处理 `_analyze_trend` 的硬阈值问题。
  - 本轮不直接改 `market_env_judge_service._analyze_trend`，先在 `MarketStateLayeredShadow v0` 内新增 `trend_resonance_shadow_review` 只读对照。
  - P1 暂缓，待 P0.5 判断“多周期共振趋势是否更稳、更贴近广度确认”后再修订进入。

- 我们想做什么：
  - 用 3/7/10/20/60 日窗口的 RSI 变化和 60 日低位修复变化，生成多周期趋势共振 shadow 方向。
  - 与正式 daily facts 里的 `market_trend_direction` 做 paired 对照，并用 `market_breadth_daily.market_state_crosscheck` 做市场广度确认。

- 为什么对炒股赚钱有用：
  - 当前 `_analyze_trend` 的 `±0.15` 硬阈值容易把短期指标噪音读成趋势。
  - 多周期共振能降低假上涨/假下跌，让后续 RL 或计划生成少吃噪音环境。
  - 市场广度确认能提示“指数涨但多数股票没跟”的风险，避免把结构性行情误读成全面上涨。

- 调研结果：
  - `_analyze_trend` 当前仍使用 RSI、MACD、BOLL、volume 组成分数后接 `±0.15` 阈值。
  - `SectorEnv` 的 S2 resonance 已验证切换次数更少，但契约仍是 shadow-only / facts-only，不允许直接进入 MarketEnv 正式判断。
  - `market_breadth_daily` 也是 facts-only，只能先做交叉确认，不能直接塞进模型或 RL。
  - 本次是扩展，且限定为 no-write diagnostics 扩展；不替换正式 `_analyze_trend`。

- 架构设计师结论：
  - 当前结构：正式趋势方向仍来自 daily facts 的 `market_trend_direction`。
  - 目标结构：同一 P0 tmp 产物增加 `trend_resonance_shadow_review`，比较正式趋势与共振趋势。
  - 迁移动线：P0.5 no-write 对照 -> 若更稳且不漏转折，再进入 P1 稳定性验证 -> 未来才讨论正式替换。

- 技术军师结论：
  - 支持 P0.5 优先于 P1，因为趋势轴是分层读法底座。
  - 反对直接改 `_analyze_trend`，因为会改变 formal daily facts 和正式消费者看到的趋势方向。
  - 代价：新增少量 no-write 字段和测试；收益是避免 P1 建立在旧趋势硬阈值上。

- 代码执行动作：
  - 扩展 `tools/diagnostics/build_market_state_layered_shadow.py`，新增 `trend_resonance_shadow_review`。
  - 扩展 `tests/tools/test_build_market_state_layered_shadow.py`，覆盖 shadow-only、formal consumers 为空和广度确认读法。
  - 更新 `README.md` 与 `docs/architecture/PROJECT_CONTRACTS.md`，明确 P0.5 不得改写 `_analyze_trend` 或 daily facts。

- 做完如何判断有没有用：
  - 主看 `formal_consensus_flip_count` vs `resonance_consensus_flip_count`。
  - 看 `breadth_aligned_rate` 是否更高。
  - 看最新样例里共振趋势是否能解释正式趋势与广度的冲突。
  - 停止条件：若共振趋势更频繁翻转，或经常与广度冲突，则不进入 P1/P2。

- Docker 初次 no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_state_layered_shadow.py --index-symbols 000300.SH 000905.SH 000001.SH 000852.SH --sample-days 30"`。
  - 产物：`runtime_data/tmp/market_state_layered_shadow/market_state_layered_shadow_last.json`。
  - 正式写入边界：`formal_consumers=[]`、`formal_latest_written=false`、`formal_history_written=false`、`active_pointer_updated=false`。
  - `formal_consensus_flip_count=2`。
  - `resonance_consensus_flip_count=6`。
  - `direction_changed_sample_count=8`。
  - `breadth_aligned_rate=0.6`。
  - 读法：`resonance_more_flip_needs_stop`。
  - 最新日期 `2026-04-30`：正式趋势 4/4 为 `upward`；共振趋势为 `upward=2 / sideways=2`，没有 3/4 共识；广度为 `YELLOW`，个股方向偏平。

- P0.5 初步结论：
  - 当前这版多周期共振候选没有证明优于正式趋势轴，反而在最近 30 个共同交易日里更频繁翻转。
  - 人话：多周期共振方向听起来更科学，但这版规则可能过度敏感；不能直接接入 `_analyze_trend`。
  - 当前处置：停止把这版共振候选推进为正式替换；只保留 no-write 负例证据。

- 下一步建议：
  - 推荐方案：不改正式 `_analyze_trend`，先分析为什么共振候选 flip 更多，若要继续只允许调成更保守的 no-write 对照。
  - 备选方案：回到 P1，但在 P1 里把“正式趋势轴仍有硬阈值缺陷、首版共振候选失败”作为已知风险记录。

## P1 前 validation_report_service 降载与硬退出条件（北京时间 2026-05-07）

- 结论小结：
  - P1 前先做最小清理，不做全文件大拆。
  - `validation_report_service.py` 从 `18962` 行降到约 `18294` 行，先抽离已降级的低波 shadow 研究 artifact 链。
  - P1 硬退出条件已写入 README / PROJECT_CONTRACTS：三项至少两项胜出，否则停止 `fix-menv-1` MarketEnv 分层路线。

- 我们想做什么：
  - 把低波 shadow 候选的代表样本、年度失败、repair_context 和 tmp research artifact 写出逻辑移到归档模块。
  - 保留主 validation service 的正式入口和兼容导出，避免调用方断裂。

- 为什么对炒股赚钱有用：
  - 主验证文件越臃肿，越容易把已否决研究误读成可交易证据。
  - 清理后，P1 更容易聚焦“分层原型是否真的比 KM Top1 更稳、更能解释转折、更有多指数共识”，而不是继续翻旧子桶。

- 调研结果：
  - `validation_report_service.py` 是 MarketEnv facts-only 验证闭环，不应继续承载所有历史研究。
  - 已降级链条包括 `low_volatility_shadow_candidate_research_payload`、年度失败 rootcause、boundary uncertain repair_context 等。
  - 本轮先抽离归档研究产物链；P12/P13 主 report 仍保留，避免扩大回归面。

- 架构设计师结论：
  - 当前结构：主 validation 文件承载主验证 + 历史研究。
  - 目标结构：主文件保留当前 active validation，归档模块承载已降级低波研究 artifact。
  - 迁移动线：先抽归档链 -> 验证无回归 -> P1 前不再继续往主 validation 塞历史研究。

- 技术军师结论：
  - 支持本轮轻量清理。
  - 反对一次性全量拆分，因为 `validation_report_service` 测试覆盖很广，贸然大拆会拖慢主线。
  - 代价：新增一个归档模块；收益：主文件降载约 668 行，并明确后续不得无序扩大。

- 代码执行动作：
  - 新增 `zservices/market_env/validation_archived_low_volatility_reviews.py`。
  - `validation_report_service.py` 改为导入归档模块的 `build_low_volatility_shadow_candidate_research_payload` 与 `write_low_volatility_shadow_candidate_research_artifact`。
  - README / PROJECT_CONTRACTS 新增 P1 硬退出条件。

- P1 硬退出条件：
  - 对比对象：分层原型 vs KM Top1。
  - 指标 1：`jump_rate`，分层原型必须更少跳变才算胜出。
  - 指标 2：`turn_explanation`，分层原型必须更好解释或捕获转折才算胜出。
  - 指标 3：`multi_index_consensus`，分层原型必须更高 3/4 或 4/4 共识比例才算胜出。
  - 通过条件：三项至少两项胜出。
  - 失败处理：少于两项胜出，立即停止 `fix-menv-1` MarketEnv 分层路线，转向 SectorEnv governed-safe 样本积累或 RL 独立专项。
  - 禁止处理：不得把失败改写成“继续观察”“再加字段”“再补读板”。

## P0.6 raw score EMA 平滑 no-write 对照（北京时间 2026-05-07）

- 结论小结：
  - P1 继续暂缓，先试用户提出的 `score_resonance_shadow`。
  - 本轮不改正式 `market_env_judge_service._analyze_trend`，只在 `MarketStateLayeredShadow v0` 内复刻 raw score 做 EMA 平滑对照。
  - 若 EMA 平滑后的共识翻转次数没有低于 formal，立即停止；若下降，再把 `market_state_crosscheck` 作为 latest/sample 旁证过滤，不进入正式链。

- 我们想做什么：
  - 复刻 `_analyze_trend` 的 raw score：RSI、MACD、BOLL 位置、成交量趋势四项合成。
  - 对 raw score 做 `3/5/7/10/20` 日 EMA 平滑。
  - 先用 10 日 EMA 和同一 `±0.15` 阈值生成 `score_smoothed` 趋势方向。
  - 对比 `formal_consensus_flip_count` 与 `score_smoothed_consensus_flip_count`。

- 为什么对炒股赚钱有用：
  - 如果趋势方向频繁翻转，RL 和计划生成会误读市场节奏，容易在震荡里反复换方向。
  - EMA 平滑若能减少假翻转，就可能让“大盘趋势底色”更稳定。
  - 但过度平滑会漏掉拐点，所以本轮只读验证，不接正式交易或仓位。

- 调研结果：
  - `_analyze_trend` 当前 raw score 仍是单日四组件加权平均后接 `±0.15`。
  - P0.5 的窗口投票式共振已失败：`formal_consensus_flip_count=2`，`resonance_consensus_flip_count=6`。
  - `market_breadth_daily.market_state_crosscheck` 当前适合作 latest/sample 旁证，不应伪装成逐日历史标签。
  - 本次是扩展现有 no-write diagnostics，不替换正式 `_analyze_trend`。

- 架构设计师结论：
  - 当前结构：正式趋势方向仍来自 daily facts。
  - 目标结构：同一 P0 tmp 产物增加 `score_resonance_shadow_review`。
  - 迁移动线：P0.6 no-write 对照 -> 若翻转下降且旁证不冲突，再进入 P1 稳定性验证；否则停止。

- 技术军师结论：
  - 支持先做 P0.6，因为它直接针对硬阈值噪音，而不是继续堆分层字段。
  - 反对直接把 EMA 平滑接入正式 `_analyze_trend`，因为会改变 formal daily facts 和正式消费者。
  - 代价：增加一个只读 review 和测试；收益是用数据判断“平滑 raw score 是否真的更稳”。

- 代码执行动作：
  - 扩展 `tools/diagnostics/build_market_state_layered_shadow.py`，新增 `score_resonance_shadow_review`。
  - 扩展 `tests/tools/test_build_market_state_layered_shadow.py`，覆盖 EMA spans、shadow-only、formal consumers 为空和 forbidden uses。
  - 更新 README / PROJECT_CONTRACTS，明确 P0.6 不得改写 `_analyze_trend`、daily facts、RL、计划、订单、仓位或 Team Gate。

- 做完如何判断有没有用：
  - 主看 `score_smoothed_consensus_flip_count < formal_consensus_flip_count`。
  - 辅看 `direction_changed_sample_count` 和 `breadth_aligned_rate`。
  - 停止条件：翻转不下降，或下降但广度旁证明显冲突，则不进入正式趋势替换。

- Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_state_layered_shadow.py --index-symbols 000300.SH 000905.SH 000001.SH 000852.SH --sample-days 30 --no-write"`。
  - 正式写入边界：`formal_latest_written=false`、`formal_history_written=false`、`active_pointer_updated=false`。
  - `sample_count=30`。
  - `formal_consensus_flip_count=2`。
  - `score_smoothed_consensus_flip_count=3`。
  - `direction_changed_sample_count=7`。
  - `breadth_aligned_rate=0.4`。
  - 读法：`score_smoothed_not_better_stop`。
  - 最新日期样例：formal 与 score-smoothed 均为 `upward=4/4`，latest 广度旁证为 `confirmed_by_breadth`，但由于整体 30 日翻转未下降，旁证过滤不进入候选。

- P0.6 初步结论：
  - raw score EMA 平滑没有证明优于正式趋势轴。
  - 人话：10 日 EMA 听起来能降噪，但在最近 30 个共同交易日里没有减少大盘趋势共识翻转，反而多 1 次；不能把它接到正式 `_analyze_trend`。
  - 当前处置：保留为 no-write 负例证据；P1 可继续，但必须把“P0.5 窗口投票共振失败、P0.6 raw score EMA 平滑失败”作为趋势轴风险前提。

### P0.6b raw score 组合平滑最小 no-write 对照（北京时间 2026-05-07）

- 用户确认在 P1 前做一次最小尝试：在 `_analyze_trend` raw score 影子复刻层比较 `0.3*EMA3 + 0.3*EMA5 + 0.4*raw_score` 后再切 `±0.15`。
- 本轮仍不改正式 `_analyze_trend`、daily facts、active pointer、latest/history/manifest，也不接 RL、计划生成、订单、仓位或 Team Gate。
- 推荐验收：30 日样本中 `score_smoothed_candidate_consensus_flip_count <= 2` 只代表 shadow 候选有继续观察价值；若 `>2` 或旁证更差，立即停止，不包装成正式候选。

- Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_state_layered_shadow.py --index-symbols 000300.SH 000905.SH 000001.SH 000852.SH --sample-days 30 --no-write"`。
  - 正式写入边界：`formal_latest_written=false`、`formal_history_written=false`、`active_pointer_updated=false`、`formal_consumers=[]`。
  - `sample_count=30`。
  - `formal_consensus_flip_count=2`。
  - 旧 10 日 EMA：`score_smoothed_consensus_flip_count=3`，读法仍为 `score_smoothed_not_better_stop`。
  - 组合平滑候选：`score_smoothed_candidate_consensus_flip_count=2`，达到用户口径 `<=2`。
  - `score_smoothed_candidate_direction_changed_sample_count=1`。
  - `score_smoothed_candidate_breadth_aligned_rate=0.43333333333333335`。
  - 最新样例：formal、旧 10 日 EMA、组合 candidate 均为 `upward=4/4`，candidate 广度旁证为 `confirmed_by_breadth`。

- P0.6b 初步结论：
  - 组合平滑候选在最近 30 个共同交易日没有比 formal 多翻转，满足“翻转 `<=2`”的最小成功口径。
  - 人话：这版确实比单独 10 日 EMA 更像“吃掉尖刺、但不拖太久”；但它只是 shadow 证据，不能直接改正式 `_analyze_trend`。
  - 当前处置：允许带着该正例进入 P1 前对照讨论；若下一步发现 turn explanation 或多指数共识变差，仍必须停止，不得包装成正式候选。

### P1 前三指标草案读板（北京时间 2026-05-07）

- 用户同意推荐方案：先不进入完整 P1 编码，复用现有 P0 样本补 `jump_rate / turn_explanation / multi_index_consensus` 三项草案读数。
- 草案口径：
  - `jump_rate`：用 `recent_tempo` 多指数共识翻转率对比 `probability_top1_label` 多指数共识翻转率。
  - `turn_explanation`：用正式趋势共识翻转日是否被近期节奏变化或不确定性解释，对比 KM Top1 是否同步变化。
  - `multi_index_consensus`：用长期底色、近期节奏、位置三轴的 3/4 共识率均值，对比 KM Top1 3/4 共识率。
- 边界：该读板为 no-write P1 precheck proxy，不是正式 P1 验收，不得新增正式 schema，不得接 RL、交易、仓位或 Team Gate。

- Docker no-write 读数：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_state_layered_shadow.py --index-symbols 000300.SH 000905.SH 000001.SH 000852.SH --sample-days 30 --no-write"`。
  - 正式写入边界：`formal_latest_written=false`、`formal_history_written=false`、`active_pointer_updated=false`。
  - `sample_count=30`。
  - `jump_rate`：KM Top1 `0.2413793103448276`，分层 recent_tempo 草案 `0.27586206896551724`，分层未胜出。
  - `turn_explanation`：KM Top1 `0.5`，分层近期节奏或不确定性草案 `1.0`，分层胜出；正式趋势共识翻转点 `turn_point_count=2`。
  - `multi_index_consensus`：KM Top1 `0.7333333333333333`，分层三轴均值 `0.7`，分层未胜出。
  - `layered_win_count=1`，低于 `required_win_count_for_p1=2`。
  - 读法：`p1_stop_or_revise_before_more_fields`。

- P1 前草案结论：
  - 分层原型只在转折解释 proxy 上胜出，未在跳变率和多指数共识上胜出。
  - 人话：这说明“分层读法更会解释为什么变盘”，但它目前更容易跳、跨指数共识也没比 KM Top1 更强；不能直接进入正式 P1 扩展。
  - 当前处置：停止继续加 P0.x 字段；若继续推进，必须先修正分层主状态定义或转向 SectorEnv governed-safe / RL 独立专项，而不是再堆读板。

### P1 路线状态修订与底层趋势 override 转向（北京时间 2026-05-07）

- 用户给出根因链条：`_analyze_trend ±0.15` 硬切带来尖刺噪声 -> KMeans 概率/低置信在噪声底座上不稳 -> 分层表达在噪声上叠规则导致 jump_rate 变差。
- 当前判断：该链条基本成立，但只覆盖 tmp CSV 的 `market_trend_direction` 不会重算 KMeans/Transformer 概率，因此不能期待 `semantic_agreement_rate / low_confidence / flat_distribution` 因本步骤直接改善。
- P1 及后续修订：
  - 不删除历史 P1/P0 记录，保留作为停止证据。
  - 将 `MarketStateLayeredShadow v0 -> P1` 当前路线状态修订为 `stopped_by_p1_metric_draft_win_count_1_of_3`。
  - 不再新增 P0.7/P0.8 分层字段，不把 P0.6b 接正式 `_analyze_trend`。
  - 下一步转为 `score_ema3_ema5_raw_v1` 趋势底层尖刺 validation-only override：只写 tmp pointer，复用正式 validation no-write 对照趋势翻转与 turn capture。
- 人话：前面不是白做，而是终于证明了“上层分层能解释转折，但会放大底层噪声”；现在应先验证底层趋势方向能不能降噪，再决定是否还有必要恢复分层。

- Docker no-write 趋势 override 对照：
  - writer 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/build_market_env_validation.py --index-symbols 000300.SH 000905.SH 000001.SH 000852.SH --no-write --write-market-env-trend-override-candidate-pointer score_ema3_ema5_raw_v1"`。
  - 候选 pointer：`runtime_data/tmp/market_env_trend_override_candidate/score_ema3_ema5_raw_v1/20260507T084442Z/market_env_trend_override_candidate_pointer_last.json`。
  - 候选写入边界：`formal_latest_written=false`、`formal_history_written=false`、`active_pointer_updated=false`、`formal_consumers=[]`。
  - 候选覆盖范围：`rows_total=3348`，`trend_direction_rows_changed=117`。
  - baseline validation：`semantic_agreement_rate_mean=0.2446236559139785`，`turn_capture_rate_mean=0.06836219336219336`，`low_confidence_rate_mean=0.8578255675029869`，`calibrated_low_confidence_rate_mean=0.5113500597371565`，`confidence_ece_proxy_mean=0.06042078432654676`，`multi_index_divergence_rate_mean=0.240442054958184`。
  - candidate validation：`semantic_agreement_rate_mean=0.2446236559139785`，`turn_capture_rate_mean=0.04563492063492063`，`low_confidence_rate_mean=0.8578255675029869`，`calibrated_low_confidence_rate_mean=0.5113500597371565`，`confidence_ece_proxy_mean=0.06042078432654676`，`multi_index_divergence_rate_mean=0.240442054958184`。
  - 差异：语义一致、低置信、ECE、多指数分歧均不变；`turn_capture_rate_mean` 下降 `-0.022727272727272728`。

- 趋势 override 结论：
  - `score_ema3_ema5_raw_v1` 不能作为正式 `_analyze_trend` 替换候选。
  - 人话：它确实能改掉一部分尖刺方向，但会漏掉更多真实转折；对炒股来说，这可能让系统反应变慢，比噪声本身更危险。
  - 当前处置：停止趋势 override 候选，不再包装为正式修复；如果还要修底层，只能进入更底层的模型/特征训练专项，而不是覆盖输出字段。

### SectorEnv governed-safe 数据供需差异表与 v0 样本规格（北京时间 2026-05-07）

- 结论小结：
  - `MarketStateLayeredShadow v0 -> P1` 已按硬退出条件停止，下一步转向 `SectorEnv governed-safe` 样本积累。
  - 本阶段先写规格，不直接接 RL、计划生成、订单、仓位或 Team Gate。
  - 不新建 `fix-menv-2.md`；当前仍属于 `fix-menv-1` 的停止后路线切换记录。

- 我们想做什么：
  - 先对齐“交易侧需要什么板块数据”和“当前代码真实能提供什么板块数据”。
  - 再做 `SectorEnv governed-safe samples v0`，验证板块 resonance / phase / breadth 是否对应后续收益和回撤。

- 为什么对炒股赚钱有用：
  - A 股机会经常来自板块轮动；如果能识别板块主线是否启动、延续、高潮或退潮，计划生成和 RL 才可能少追一日游热点。
  - MarketEnv 大盘五轴当前低置信、转折弱、分层会放大噪声；继续强修大盘状态不如先验证更具体的板块环境。

- 交易侧需要的板块有效数据：
  - `sector_strength`：板块当前强弱，回答“主线在哪里”。
  - `sector_persistence`：强势是否持续 3/5/10/20 日，回答“是不是一日游”。
  - `sector_phase`：启动 / 延续 / 高潮 / 回调 / 反转，回答“该追、拿、减还是避开”。
  - `sector_breadth`：板块内多数股票是否一起涨，回答“行情是否健康”。
  - `sector_concentration`：机会是否只在少数龙头，回答“选股容错率高不高”。
  - `stock_sector_membership`：股票所属行业 / 概念，回答“这只股票是否踩中主线”。
  - `future_validation`：未来 5/10/20 日收益、最大回撤、胜率，回答“板块信号有没有赚钱含义”。
  - `trust_boundary`：成分股历史是否 governed-safe，回答“能不能用于正式训练 / 只读验证 / research-only”。

- 当前代码可提供的数据与可信度：
  - 真实原始数据：
    - `ths_index`：板块列表，本地 SSOT。
    - `ths_member`：板块成分股快照，本地 SSOT；当前最早可用快照约 `2026-03-01`。
    - `ths_daily`：板块日行情，本地 SSOT。
    - `moneyflow_ind_ths / moneyflow_cnt_ths`：行业 / 概念资金流，本地有入口但历史缺口较大，当前只能 partial / candidate。
  - 已加工正式 / 兼容字段：
    - `sector_pct_change / sector_turnover_rate / sector_count`。
    - `industry_net_amount / concept_net_amount / industry_flow_balance_ratio / concept_flow_balance_ratio / industry_net_amount_per_company`。
    - `sector_heat_level_code / sector_heat_strength / sector_heat_persistence / sector_breadth_ratio / sector_concentration_hhi`。
  - 已加工 shadow-only 字段：
    - `sector_heat_resonance_score / sector_heat_resonance_level_code / sector_heat_trend_phase_code`。
    - 现有稳定性证据：`sector_heat_level_code` 切换 `160` 次，5d persistence 切换 `37` 次，resonance 切换 `20` 次。
  - 当前正式 RL sector13：
    - 已包含 `sector_pct_change / sector_turnover_rate / sector_count / industry_net_amount / concept_net_amount / industry_flow_balance_ratio / concept_flow_balance_ratio / industry_net_amount_per_company / sector_heat_level_code / sector_heat_strength / sector_heat_persistence / sector_breadth_ratio / sector_concentration_hhi`。
    - 不包含 resonance / phase。

- 供需差异与完善方式：
  - 差异 1：需要 `sector_phase`，现有 `sector_heat_trend_phase_code` 仍是 shadow-only。
    - 完善：v0 样本按 phase 分组，验证未来 5/10/20 日收益和回撤。
    - 数据：本地具备，暂不需要 Tushare。
  - 差异 2：需要证明板块信号有赚钱含义，现有 validation 主要证明稳定性。
    - 完善：v0 样本新增 future validation 分层，不接正式消费者。
    - 数据：本地近期具备；governed-safe 起点从 `2026-03-01`。
  - 差异 3：需要真实历史成分股，现有早期历史受限。
    - 完善：v0 只承认 `2026-03-01` 之后的 governed-safe 样本；更早历史保持 research-only 或 excluded。
    - 数据：本地只具备短窗口；若后续必须扩历史，再单独评估 Tushare `ths_member` 多期快照能力。
  - 差异 4：需要板块资金流，现有 moneyflow 历史缺口大。
    - 完善：v0 主样本不依赖资金流；另列 `moneyflow_research_candidate` 覆盖率审计，覆盖不足则不进入主样本。
    - 数据：本地不稳定；只有证明特别必要且本地阻断时，才申请 Tushare 补数。
  - 差异 5：RL 已有 sector13，但没有 resonance / phase 正式输入。
    - 完善：先用 v0 样本证明 resonance / phase 有收益或回撤分层，再设计 RL observation candidate。
    - 数据：本地具备 no-write 验证，不需要先补 Tushare。

- v0 样本积累规格：
  - 输入：
    - `runtime_data/sector_env_validation_last.json` 与 `runtime_data/sector_env_validation_history/`。
    - `trad_data/unified/raw/sector/ths_daily/daily/`。
    - `trad_data/unified/raw/sector/ths_member/`，只承认 governed-safe 起点之后的快照。
    - `SectorFeatureProvider` 现有 summary / resonance 输出。
  - 输出：
    - 仅允许写 `runtime_data/tmp/sector_env_governed_safe_samples/`。
    - 顶层必须写 `facts_only=true / formal_consumers=[] / formal_latest_written=false / formal_history_written=false / active_pointer_updated=false / must_not_read_as`。
  - 样本字段草案：
    - `as_of_date / governed_safe_start_date / claim_boundary / member_snapshot_effective_date`。
    - `sector_heat_level_code / sector_heat_strength / sector_heat_persistence`。
    - `sector_heat_resonance_score / sector_heat_resonance_level_code / sector_heat_trend_phase_code`。
    - `sector_breadth_ratio / sector_concentration_hhi`。
    - `future_5d_return / future_10d_return / future_20d_return`。
    - `future_5d_max_drawdown / future_10d_max_drawdown / future_20d_max_drawdown`。
    - `moneyflow_coverage_read`，仅作 research 附录，不作为 v0 主验收。
  - 样本聚合：
    - 按 resonance 高 / 中 / 低分桶。
    - 按 phase 分桶。
    - 按 breadth 健康 / 分化分桶。
    - 输出每桶样本数、收益均值、中位数、胜率、最大回撤均值。

- 验收方式：
  - 样本数足够，且不依赖 pre-`2026-03-01` 伪历史。
  - 高 resonance 或健康 breadth 的未来收益 / 回撤优于低 resonance 或分化样本。
  - phase 能解释启动、延续、高潮、回调或退潮中的至少一种可交易差异。
  - 结论不依赖 partial moneyflow 才成立。

- 停止条件：
  - governed-safe 样本不足，停止。
  - 成分股历史无法证明 governed-safe，停止。
  - resonance / phase / breadth 对未来收益和回撤没有分层，停止。
  - 只有 moneyflow partial 字段有信号，停止正式化，只保留 research。
  - 任何接 RL、计划生成、订单、仓位或 Team Gate 的动作，都必须另补 observation / 计划生成契约、offline evidence、manifest、回退和用户确认。

- 下一步建议：
  - 推荐方案：实现 `SectorEnv governed-safe samples v0` tmp/no-write 脚本。
  - 备选方案：先跑最新 `build_sector_env_validation.py --no-write` 更新现有摘要；代价是仍缺少跨日期样本表。

## 五轴主线：新候选 shadow run 前准备检查（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `shadow_run_preflight_readiness`。
  - 真实读数显示 `status=manual_shadow_run_approval_prereqs_ready`，说明设计前置条件齐了。
  - 但它仍是只读检查：`ready_for_training_run=false`，不得自动开训，必须用户显式批准，并且只能走 tmp 隔离。

- 我们想做什么：
  - 判断是否已经具备一次小规模 shadow run 的前置设计条件。
  - 人话：不是现在开跑，而是先检查“设计、阈值、负例、隔离、记录”是不是齐了。

- 为什么对炒股赚钱有用：
  - 如果没有 preflight，容易因为前面材料看起来完整就直接训练，污染正式链或重复失败候选。
  - preflight 能确保下一次实验真正围绕“概率压平主目标 + ECE/turn 安全底线”，并且结果可追踪。

- 流程复杂度自检：
  - 当前流程：已有 shadow spec、tmp writer、dry-run、readout、validation result_record 和 soft threshold，但还缺一个统一 preflight 读板。
  - 新增内容：只在 `market_env_shadow_training_spec_review` 内新增 `shadow_run_preflight_readiness`；不新增脚本、不训练、不写 artifact。
  - 防止的真实风险：把设计字段误读成开训许可。
  - 更小替代：人工看各字段；不选，因为容易漏掉负例和隔离检查。
  - 退出条件：如果任一 preflight check 失败，则停在设计层，不申请 shadow run。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；只检查未来 shadow run 前置条件。
  - 谁生产它：`generate_market_env_validation_report(write=False)` 生产只读 preflight。
  - 谁消费它：diagnostics no-write、`fix-menv-1.md` 和人工评审；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：继续停在设计层，正式 MarketEnv 不变。
  - 版本与产物如何追踪：字段版本 `market_env_shadow_run_preflight_readiness_v1`；不写候选模型、不写正式产物。

- 真实 no-write 读数：
  - `review_version=market_env_shadow_run_preflight_readiness_v1`。
  - `status=manual_shadow_run_approval_prereqs_ready`。
  - `design_ready_for_manual_shadow_run_approval=true`。
  - checks 全部通过：
    - `model_label_design_ready=true`。
    - `small_repair_design_ready=true`。
    - `flatness_penalty_design_ready=true`。
    - `soft_threshold_policy_defined=true`。
    - `failed_shadow_negative_control_locked=true`。
    - `formal_consumers_empty=true`。
    - `training_still_blocked=true`。
  - `ready_for_training_run=false`。
  - `ready_for_candidate_artifact_write=false`。
  - `formal_consumers=[]`。

- 若未来真的申请 shadow run，必须满足：
  - 用户显式批准：`user_explicit_approval`。
  - 输出根必须隔离在 tmp：`isolated_tmp_output_root`。
  - 必须和当前失败 shadow validation last 比较：`negative_control_compare_against_current_failed_shadow_validation_last`。
  - 必须启用 `result_record` history。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补 `shadow_run_preflight_readiness` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_market_env_shadow_run_preflight_readiness` 并挂入 shadow spec。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补 preflight 版本、checks、禁止训练和用户显式批准断言。
  - `fix-menv-1.md`：追加本章节记录。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`21 passed`；仅第三方 `requests` 依赖版本 warning。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写正式 latest/history/manifest。

- 下一步建议：
  - 推荐方案（最省心）：如果继续推进，可以申请一次小规模 shadow run，但必须明确 run scope：只跑 tmp、只比较 flat rate 主目标和 ECE/turn 安全底线、保留 result_record。
  - 备选方案（更稳但慢）：先不跑，人工再审一遍阈值和负例口径。

## 五轴主线：模型/标签层修复只读设计（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `market_env_model_label_repair_design_review`，把概率过平、单标签语义边界、四轴边界候选和低波重建规格合并成一个模型/标签修复设计读板。
  - 它只回答“下一版如果要修，模型应学什么、谁生产、谁消费、坏了怎么退、版本怎么追”。
  - 本轮不训练模型，不生成 candidate artifact，不写正式 latest/history/manifest，不接 RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 从继续加诊断字段，转入模型/标签层修复设计。
  - 人话：现在问题已不是“有没有数据”，而是 `market_environment` 单标签把趋势、波动、转折、置信混在一起；下一步要先设计清楚修法，不能直接开训。

- 为什么对炒股赚钱有用：
  - 这一步不直接证明赚钱。
  - 它减少上游市场状态误判：市场环境说得更清楚，后续 RL、选股、仓位、Team Gate 才更可能基于正确环境做决策。

- 模型治理 5 问：
  - 模型在学什么：候选方向是拆清趋势方向、波动边界、转折风险和置信校准，不让单一 `market_environment` 承担所有职责。
  - 谁生产它：若未来晋级，仍由 `zservices.market_env.training_runtime` 生产；本轮只由 `generate_market_env_validation_report` 产出只读设计。
  - 谁消费它：当前只有 diagnostics no-write 和本文档；正式训练、RL、交易、仓位、Team Gate 都不消费。
  - 失败时如何回退：继续使用当前正式 `market_environment / market_env_confidence / index_core_v5 / market_env_training_manifest_v1`。
  - 版本与产物如何追踪：本轮只写 `market_env_model_label_repair_design_review_v1`；未来若训练，必须先补候选 label/profile/confidence/manifest/latest/history/rollback。

- 架构设计师结论：
  - 当前结构：MarketEnv validation 已有概率过平、语义边界、四轴候选、低波重建规格和 RL observation 候选读板。
  - 目标结构：新增一个汇总设计读板，统一约束候选标签、候选模型 profile、置信校准、产物契约和晋级阻断。
  - 迁移动线：validation 证据 -> 只读修复设计 -> shadow training spec -> candidate artifact -> shadow validation -> 再评估是否进入正式晋级。

- 技术军师结论：
  - 支持本轮小改，因为它产生可验证状态变化，并防止下一步直接误训练。
  - 反对现在训练或接正式链路；当前只有设计证据，没有 candidate artifact、shadow validation 和消费者迁移契约。
  - 停止条件：如果下一步不能产生候选 artifact 契约或 shadow spec，就停止继续扩写材料。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_model_label_repair_design_review` 契约。
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`：补 MarketEnv 候选设计不得改变正式版本/产物/消费者的红线。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_market_env_model_label_repair_design_review` 并挂到报告。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补版本、只读、产物不写、禁止训练和禁止接线断言。

- 验收口径：
  - Docker py_compile / ruff / pytest 通过。
  - no-write 能读出 `market_env_model_label_repair_design_review.status`、当前正式 model/profile/manifest、候选 label/confidence 草案和 `formal_consumers=[]`。
  - 确认不写正式 latest/history/manifest。

## 五轴主线：MarketEnv 影子训练规格只读评审（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `market_env_shadow_training_spec_review`。
  - 它只定义下一步若要开影子训练时的训练窗口、候选版本、产物隔离、验证指标和回退边界。
  - 本轮不启动训练、不写 candidate artifact、不改正式 active pointer、不接 RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 把上一轮模型/标签修复设计推进到“可执行前规格”，但仍停在只读层。
  - 人话：先把将来怎么试训、试训产物放哪里、怎么证明没污染正式链路写清楚，再决定是否真的开训。

- 为什么对炒股赚钱有用：
  - 它不直接证明赚钱。
  - 它降低的是试训污染风险：候选模型如果没有隔离和回退，容易误伤正式环境判断，进而影响后续 RL、选股、仓位。

- 流程复杂度自检：
  - 当前流程：已有模型/标签修复设计，但还没有影子训练前的产物隔离和验证规格。
  - 新增内容：只新增一个 validation-only 读板字段；不新增训练脚本、不新增调度、不写文件。
  - 防止的真实风险：后续直接调用正式训练入口，误写 latest/history/active pointer。
  - 更小替代：只在文档写一句“注意隔离”；不选，因为无法被 no-write 和单测固定。
  - 退出条件：若下一步没有显式 shadow run 命令和隔离 writer，就停止继续扩写规格。

- 模型治理 5 问：
  - 模型在学什么：候选只允许学习 axis-aware environment 和 confidence calibration，不允许学习交易收益、RL reward/action 或 Team Gate 权重。
  - 谁生产它：本轮只由 `generate_market_env_validation_report` 生产只读规格；未来若用户明确批准，才允许单独实现 shadow run。
  - 谁消费它：diagnostics no-write 和本文档；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：不写正式产物；未来 shadow run 失败也必须保留当前 active pointer。
  - 版本与产物如何追踪：规格版本 `market_env_shadow_training_spec_review_v1`；候选 manifest 草案 `market_env_shadow_training_manifest_v1_readonly`。

- 当前 no-write 读数：
  - `status=shadow_training_spec_ready`。
  - `training_run_allowed_now=false`。
  - `candidate_label_version=market_env_low_volatility_rebuild_candidate_v1_readonly`。
  - `candidate_feature_profile=market_env_axis_repair_profile_v1_readonly`。
  - `candidate_manifest_schema_version=market_env_shadow_training_manifest_v1_readonly`。
  - `write_policy=no_write_in_spec_review`。
  - `candidate_artifact_written_now=false`。
  - `ready_for_training_run=false`。
  - `ready_for_candidate_artifact_write=false`。
  - `ready_for_formal_promotion=false`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_shadow_training_spec_review` 契约。
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`：补影子训练规格不得改 active pointer 的红线。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_market_env_shadow_training_spec_review` 并挂到报告。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补训练不允许、产物不写、active pointer 不变、禁止接线断言。
  - `requirements-dev.txt`：将 `chardet` 约束为 `>=5.0.0,<6`，避免未来重装依赖时触发 requests 依赖 warning。

- 验收口径：
  - Docker py_compile / ruff / pytest 通过。
  - no-write 能读出 shadow spec 且确认 `formal_consumers=[]`、`training_run_allowed_now=false`、`formal_latest_written=false`。
  - 当前容器仍可能出现 requests warning，因为已安装的是 `chardet 7.3.0`；仓库约束已修，需重装 dev 依赖后才会消失。

## 五轴主线：MarketEnv 影子训练 manifest 隔离 writer（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增显式 CLI 开关 `--write-market-env-shadow-training-manifest`。
  - 它只写 `runtime_data/tmp/market_env_shadow_training/` 下的 manifest 快照，不启动训练，不写模型文件，不改正式 latest/history/active pointer。
  - 这是影子训练前的隔离产物闭环，不是 shadow training run。

- 我们想做什么：
  - 把上一轮 `market_env_shadow_training_spec_review` 从只读规格，推进到可落盘、可复盘的隔离 manifest。
  - 人话：先留下一份“将来如果开训，应该按什么规格开训”的文件，且保证它放在 tmp 研究区，不污染正式系统。

- 为什么对炒股赚钱有用：
  - 它不直接证明赚钱。
  - 它降低的是研发风险：候选训练规格有文件可追溯，后续真的开影子训练时更容易比较、回滚，避免误把实验模型接到正式交易链。

- 流程复杂度自检：
  - 当前流程：已有 shadow training spec，但只能在 no-write 报告里看，不能作为一次候选训练前规格快照保存。
  - 新增内容：一个显式 CLI 开关和一个 tmp writer；默认不写，不新增调度，不调用正式训练入口。
  - 防止的真实风险：后续口头规格变动后无法追溯，或误用正式训练 history/active pointer。
  - 更小替代：只继续看 stdout；不选，因为无法保留 run_id、候选版本、隔离路径和 must_not_write_paths。
  - 退出条件：下一步若不能实现真正隔离 shadow run，停止继续扩写 manifest 字段。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练；manifest 只记录候选学习目标。
  - 谁生产它：`tools/diagnostics/build_market_env_validation.py --no-write --write-market-env-shadow-training-manifest` 显式生产。
  - 谁消费它：人工 review、本文档和未来 shadow run；正式训练、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：因为不改正式 active pointer，所以失败只删除或忽略 tmp manifest。
  - 版本与产物如何追踪：manifest version 为 `market_env_shadow_training_manifest_v1`；latest 在 `runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json`，history 在 `runtime_data/tmp/market_env_shadow_training/history/`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补显式 CLI 和 tmp manifest 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `build_market_env_shadow_training_manifest_payload` 和 `write_market_env_shadow_training_manifest_artifact`。
  - `tools/diagnostics/build_market_env_validation.py`：新增 `--write-market-env-shadow-training-manifest` 与输出根参数。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：验证 writer 只写 tmp，且 `training_executed=false / model_artifact_written=false / formal_latest_written=false`。
  - `tests/tools/test_build_market_env_validation.py`：验证 CLI 显式开关走隔离 writer，且 validation 本体仍 `write=false`。

- 验收口径：
  - Docker py_compile / ruff / pytest 通过。
  - 显式 CLI 写出的 artifact 必须位于 `runtime_data/tmp/market_env_shadow_training/`。
  - 输出必须包含 `training_executed=false`、`model_artifact_written=false`、`formal_latest_written=false`、`formal_consumers=[]`。
  - 禁止写 `runtime_data/market_env_training_history.json` 或 active pointer。

## 五轴主线：MarketEnv 隔离 shadow training dry-run（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增真正的隔离 shadow training dry-run。
  - 它会训练一个 shadow model，并写入 `runtime_data/tmp/market_env_shadow_training/models/{run_id}/` 与对应 manifest。
  - 它不注册正式 model registry，不写正式 training history，不刷新 daily facts，不改 active pointer，不接 RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 把上一轮“影子训练前 manifest”推进到真正可运行的隔离训练 dry-run。
  - 人话：先在研究区试着训出一个模型文件，看训练链路能否跑通，但不让它进入正式系统。

- 为什么对炒股赚钱有用：
  - 它仍不直接证明赚钱。
  - 它验证的是后续模型修复的工程闭环：候选模型可以被隔离训练、留痕和回滚，后续才有条件做 shadow validation 和正式晋级评估。

- 流程复杂度自检：
  - 当前流程：已有 shadow spec 和 manifest，但还没有真正训练产物。
  - 新增内容：一个隔离 dry-run 函数和一个显式 CLI；不改正式训练入口，不新增调度。
  - 防止的真实风险：直接复用正式训练入口会写 registry、daily facts 和正式 history，污染正式链。
  - 更小替代：只保留 manifest；不选，因为无法验证训练链路能否在隔离目录跑通。
  - 退出条件：如果 shadow dry-run 产物不能被后续 shadow validation 读取，就停止继续训练，先补 readout/compare。

- 模型治理 5 问：
  - 模型在学什么：沿用当前 KMeansTransformer 训练逻辑，只作为 axis-repair 候选工程 dry-run；不学习收益、RL reward/action 或 Team Gate 权重。
  - 谁生产它：`tools/diagnostics/train_market_env_shadow_dry_run.py` 显式生产。
  - 谁消费它：当前只有人工 review 和未来 shadow validation；正式 daily facts、RL、交易、仓位、Team Gate 不消费。
  - 失败时如何回退：删除或忽略 tmp 产物；正式 active pointer 未变。
  - 版本与产物如何追踪：run manifest 写在 `runtime_data/tmp/market_env_shadow_training/runs/{run_id}/manifest.json`；模型写在 `runtime_data/tmp/market_env_shadow_training/models/{run_id}/`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补 shadow dry-run CLI 契约。
  - `zservices/market_env/training_runtime.py`：新增 `run_market_env_shadow_training_dry_run`，复用正式训练内部数据准备和模型训练构件，但禁用正式 registry / daily facts / history 副作用。
  - `tools/diagnostics/train_market_env_shadow_dry_run.py`：新增显式 CLI。
  - `tests/unit/zservices/test_market_env_training_runtime.py`：验证 shadow dry-run 只写 tmp，不写正式 history / daily facts / registry。
  - `tests/tools/test_train_market_env_shadow_dry_run.py`：验证 CLI 参数只传隔离训练入口。

- 验收口径：
  - Docker py_compile / ruff / pytest 通过。
  - CLI dry-run 能产出 shadow model 和 manifest。
  - 返回值和 manifest 必须包含 `formal_latest_written=false / formal_history_written=false / active_pointer_updated=false / daily_facts_written=false`。
  - 正式 `runtime_data/market_env_training_history.json`、`runtime_data/market_env_daily_facts_last.json`、`models/registry/versions.json` 不得因 shadow dry-run 写入。

## 五轴主线：MarketEnv shadow model readout/compare（北京时间 2026-05-06）

- 结论小结：
  - 本轮新增 `market_env_shadow_training_readout_v1`。
  - 它只读比较 tmp shadow manifest/model 与当前正式 MarketEnv 上下文，判断是否具备继续 shadow validation 的基本条件。
  - 它不加载 shadow model 到正式推理，不刷新 daily facts，不改 active pointer，不接 RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 对上一轮训练出的 shadow model 做工程读板。
  - 人话：先确认“候选模型文件存在、训练完成、标签映射完整、特征口径和正式模型一致、正式副作用为零”，再决定是否进入下一步 shadow validation。

- 为什么对炒股赚钱有用：
  - 它不直接证明赚钱。
  - 它避免拿一个工程条件不完整的候选模型继续评估，减少后续误判 MarketEnv 修复效果的风险。

- 流程复杂度自检：
  - 当前流程：shadow dry-run 已能产出模型和 manifest，但还没有基本 readout。
  - 新增内容：一个只读函数和一个 CLI；默认只打印，可选写 tmp 输出。
  - 防止的真实风险：特征口径不一致、标签映射缺状态、模型文件缺失或正式副作用未清零时继续做 validation。
  - 更小替代：人工打开 manifest；不选，因为无法稳定比较正式 active context。
  - 退出条件：如果 readout 不通过，不进入 shadow validation，先修复失败条件。

- 模型治理 5 问：
  - 模型在学什么：本轮不新增训练，只读上一轮 shadow dry-run 产物。
  - 谁生产它：`tools/diagnostics/read_market_env_shadow_training.py` 生成 readout。
  - 谁消费它：人工 review、本文档和未来 shadow validation；正式链不消费。
  - 失败时如何回退：忽略 tmp shadow 产物；正式 active pointer 未变。
  - 版本与产物如何追踪：读板版本 `market_env_shadow_training_readout_v1`；输入 manifest 默认 `runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：补 readout CLI 契约。
  - `zservices/market_env/training_runtime.py`：新增 `build_market_env_shadow_training_readout`。
  - `tools/diagnostics/read_market_env_shadow_training.py`：新增只读 CLI。
  - `tests/unit/zservices/test_market_env_training_runtime.py`：补 readout 对正式 active context 的比较单测。
  - `tests/tools/test_read_market_env_shadow_training.py`：补 CLI 单测。

- 验收口径：
  - Docker py_compile / ruff / pytest 通过。
  - 真实 readout 输出 `readout_version=market_env_shadow_training_readout_v1`。
  - 若条件满足，输出 `ready_for_shadow_validation=true`；否则列出失败条件。
  - 不改变正式模型、daily facts、active pointer、RL、交易、仓位或 Team Gate。

- 当前真实 readout 读数：
  - `status=ready_for_shadow_validation`。
  - `ready_for_shadow_validation=true`。
  - `shadow_model_exists=true`。
  - `same_feature_profile=true`。
  - `same_feature_count=true`。
  - `formal_side_effects_absent=true`。
  - `formal_context_status=ready`。
  - `failed_checks=[]`。

## 五轴主线：中波边界旁证交叉验证读板（北京时间 2026-05-05）

- 结论小结：
  - 本轮继续扩展 `medium_volatility_semantic_mismatch_low_confidence_boundary_design_review`，新增 `auxiliary_crosscheck_read`。
  - 它只读摘录同次 `market_breadth_confirmation / market_sector_state_framework_review` 与当前 `sector_env_validation.resonance_shadow_summary` 边界。
  - 目的不是证明赚钱，也不是正式接线，而是检查“波动轴 + 置信稳定轴联合问题”是否有市场广度、板块方向和 SectorEnv 边界旁证。

- 我们想做什么：
  - 给 911 个中波语义错配低置信命中样本补旁证读板。
  - 人话：看 MarketEnv 自己说不清楚时，全市场涨跌家数、板块方向、SectorEnv 当前状态是否也提示“环境不清楚/不稳定”。

- 为什么对炒股赚钱有用：
  - 这一步仍不直接证明赚钱。
  - 它降低上游环境误判风险：如果 MarketEnv、市场广度和板块方向互相打架，后续交易系统就应该先知道“不确定”，而不是误把单标签当强信号。
  - 人话：不确定时少犯错，比假装确定更重要。

- 流程复杂度自检：
  - 当前流程：已有中波边界 design review，但旁证仍分散在市场广度、市场-板块框架和 SectorEnv latest。
  - 新增内容：只新增一个子读板字段；不新增模块、不新增数据源、不新增 latest/history、不新增调度、不新增门禁。
  - 防止的真实风险：把 MarketEnv 内部边界解释当成自证循环，缺少外部只读旁证。
  - 更小替代：人工分别看三个字段；不选，因为无法被测试和 no-write 固定。
  - 删除/降级条件：如果 SectorEnv 不是 governed reference，只能保留边界说明，不能逐日 join；如果旁证缺失则输出 missing，不得 fallback。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只读现有 MarketEnv validation、market breadth 和 SectorEnv validation 产物。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write 和 `fix-menv-1.md`；正式训练、RL、交易不消费。
  - 失败时如何回退：旁证缺失则 `missing_auxiliary_facts`；不得 fallback 成正式能力。
  - 版本与产物如何追踪：沿用 `medium_volatility_semantic_mismatch_low_confidence_boundary_design_review_v1`；不写新增 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：MarketEnv 四轴候选读板已有内部样本画像；market breadth / SectorEnv 是独立只读事实。
  - 目标结构：在同一 design review 内新增 `auxiliary_crosscheck_read`，只摘录市场广度、板块方向、SectorEnv 当前 governed-safe 边界。
  - 迁移动线：内部四轴读板 -> 旁证只读交叉验证 -> 决定是否继续做更小范围 validation-only 方案或停止。

- 技术军师结论：
  - 支持本轮小改，因为它避免 MarketEnv 自我解释循环。
  - 反对做逐日 SectorEnv 历史 join；当前 SectorEnv latest 仍可能是 `research_only_member_snapshot_proxy`，不能伪造旧历史板块成员。
  - 短期风险：旁证被误读为正式交易开关。
  - 控制方式：字段固定 `classification_uses_future_data=false`、`future_fields_usage=validation_only`、`formal_consumers=[]`、`ready_for_formal_promotion=false`，并禁止 `sector_env_historical_truth_join`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：扩展四轴边界候选契约，加入 `auxiliary_crosscheck_read` 边界。
  - `zservices/market_env/validation_report_service.py`：新增 SectorEnv latest 只读读取 helper，并把市场广度/板块方向/SectorEnv 边界传入 design review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补旁证读板只读、future 禁用、formal consumers 为空和禁止历史 join 断言。
  - `fix-menv-1.md`：追加本章节记录。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写新增正式 latest/history/manifest。

- 下一步建议：
  - 推荐方案（最省心）：针对 top 标签边界做最小候选实验设计，优先看 `low_volatility / trend_down / neutral` 三者是否应拆到趋势轴、波动轴、置信轴，而不是继续调一个总标签。
  - 备选方案（更强但更复杂）：引入 SectorEnv、涨跌家数、资金等旁证做同一批边界样本的五轴交叉验证；代价是数据源和影响面更大，必须保持只读。

## 五轴主线：四轴修复聚焦防走偏复核（北京时间 2026-05-05）

- 结论小结：
  - 本轮新增 `market_env_four_axis_repair_focus_review`，把概率偏平的 top 边界样本映射回趋势、波动、转折、置信稳定 4 个轴。
  - 目的不是继续钻 `low_volatility`，而是确保每个边界样本都同时回答“趋势、波动、转折、置信稳定”这 4 个较差轴的问题。
  - 位置轴已有 standalone validation，当前不是概率偏平第一主因，本轮列为观察轴，不作为主攻。

- 我们想做什么：
  - 给后续工作加一个只读方向盘：只允许围绕 4 轴共同验收推进，不允许继续把问题命名成单一 `low_volatility` 子桶深挖。
  - 人话：同一批混淆样本要同时说明“趋势是不是错、波动是不是错、是不是临近变盘、模型有多不确定”。

- 为什么对炒股赚钱有用：
  - 市场环境不是一个标签能说清的；如果只盯低波，可能忽略下跌趋势、震荡转折和低置信。
  - 四轴共同验收能降低后续 RL/交易计划把“模糊状态”误当“明确环境”的风险。

- 流程复杂度自检：
  - 当前流程：已有五轴优先级、概率过平复核，但缺一个明确防止单桶深挖的主线约束。
  - 新增内容：一个顶层只读 review、diagnostics 摘要透出、单测断言；不新增产物路径、不新增调度、不新增门禁。
  - 防止的真实风险：后续继续围绕 `low_volatility` 扩写材料，而没有改善趋势、波动、转折、置信稳定 4 个轴。
  - 更小替代：只在文档提醒“不走偏”；不选，因为无法被 validation 和测试固定。
  - 退出条件：下一轮必须产生四轴候选实验或验收指标变化；如果只继续扩写说明，应停止。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只复核已有 validation 读数如何映射到四轴修复。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write 和 `fix-menv-1.md`；正式训练、RL、交易不消费。
  - 失败时如何回退：无数据则 `no_data`；不得 fallback 成业务信号。
  - 版本与产物如何追踪：新增字段版本 `market_env_four_axis_repair_focus_review_v1`；不写新增 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：五轴优先级和概率过平复核分开。
  - 目标结构：新增四轴聚焦层，输出 `focus_axis_rows / boundary_pair_to_axis_map / excluded_axis_rows / anti_tunnel_policy`。
  - 迁移动线：概率偏平 top pair -> 映射到 4 个轴 -> 下一步四轴候选实验同表验收。

- 技术军师结论：
  - 支持，因为它直接回应“不要钻牛角尖”的风险，并产生可验证字段和测试。
  - 反对继续新增低波专项读板；下一步必须用四轴表验收边界样本。
  - 短期风险：读板变成又一层说明。
  - 控制方式：`anti_tunnel_policy.required_next_work_shape=bounded_four_axis_boundary_candidate_design_readonly`，下一轮必须做候选实验设计。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.market_env_four_axis_repair_focus_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_market_env_four_axis_repair_focus_review` 并挂到报告顶层。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 摘要透出该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补四轴覆盖、位置轴排除观察、防单桶深挖、禁止接线断言。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`20 passed`；仅第三方 `requests` 依赖版本 warning。

- no-write 读数：
  - `status=four_axis_focus_ready`。
  - `focus_axis_ids=trend_axis / volatility_axis / transition_axis / confidence_stability_axis`。
  - top 边界映射：
    - `low_volatility -> trend_down`：映射到趋势、波动、置信稳定。
    - `low_volatility -> neutral`：映射到趋势、波动、转折、置信稳定。
    - `trend_down -> low_volatility`：映射到趋势、波动、置信稳定。
  - `anti_tunnel_policy.single_bucket_deep_dive_allowed=false`。
  - 下一步形态：`bounded_four_axis_boundary_candidate_design_readonly`。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写新增正式 latest/history/manifest。

- 下一步建议：
  - 推荐方案（最省心）：设计四轴边界候选实验，同一批 top 边界样本同时输出趋势语义、波动事实、转折上下文、置信稳定 4 组验收指标。
  - 备选方案（更强但更复杂）：在四轴候选实验中加入 SectorEnv、涨跌家数、资金旁证；代价是影响面扩大，仍必须只读。

## 五轴主线：四轴边界候选实验只读验收（北京时间 2026-05-05）

- 结论小结：
  - 本轮新增 `market_env_four_axis_boundary_candidate_review`，把概率最混淆的 `low_volatility / trend_down / neutral` 边界样本放到同一张四轴验收表里看。
  - 这不是继续做低波专项，而是用同一批边界样本同时检查趋势、波动、转折、置信稳定 4 个较差轴。
  - 当前结论很清楚：这些边界样本大量存在趋势语义错配、中波事实、低置信和少量转折重叠；下一步应做最小候选规则或停止，不应继续扩写材料。

- 我们想做什么：
  - 把模型分不清的 top 边界对转成四轴事实画像。
  - 人话：不再只问“是不是低波”，而是同时问“趋势方向说对没、波动状态说对没、是不是接近变盘、模型自己有没有把握”。

- 为什么对炒股赚钱有用：
  - 这一步仍不直接评价能不能赚钱，也不把赚钱结果当 MarketEnv 单模块门禁。
  - 它的直接价值是让市场环境状态更真实：如果系统把中波下跌或震荡边界误写成低波，后续 RL、选股、仓位可能把风险环境看轻。
  - 人话：先把“市场现在到底是什么状态”说清楚，后面多个业务模块串起来谈收益才有基础。

- 流程复杂度自检：
  - 当前流程：已有概率过平复核和四轴聚焦复核，但还缺一张可执行的边界样本验收表。
  - 新增内容：一个顶层只读 review、diagnostics no-write 摘要透出、单测断言；不新增产物路径、不新增调度、不新增门禁。
  - 防止的真实风险：继续围绕 `low_volatility` 单桶解释，导致趋势、波动、转折、置信稳定 4 个轴没有可验证改善。
  - 更小替代：只保留 `market_env_four_axis_repair_focus_review` 的方向提醒；不选，因为它不能展示边界样本的真实 K 线事实画像。
  - 删除/降级条件：如果下一轮不能产生最小候选规则或清晰停止结论，就停止继续增加读板材料。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只复核现有 active MarketEnv 模型输出的边界样本。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write 和 `fix-menv-1.md`；正式训练、RL、交易不消费。
  - 失败时如何回退：无有效边界样本则 `no_data`；不得 fallback 成业务信号。
  - 版本与产物如何追踪：新增字段版本 `market_env_four_axis_boundary_candidate_review_v1`；不写新增 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：概率偏平 top pair、四轴聚焦和逐日 K 线事实分散在不同 review 与 `frames_by_symbol`。
  - 目标结构：顶层输出 `candidate_scope / boundary_candidate_rows / by_index / four_axis_acceptance_read`，把同一批边界样本四轴验收固定下来。
  - 迁移动线：概率偏平 top pair -> 抽取边界逐日样本 -> 同表输出趋势、波动、转折、置信稳定 -> 下一步只允许做最小候选规则或停止。

- 技术军师结论：
  - 支持本轮小改，因为它产生可验证状态变化：从“知道概率偏平”推进到“知道偏平样本在哪 4 个轴上错”。
  - 反对继续新增低波子桶研究；现有读数已经说明问题跨趋势、波动和置信，不是单一低波桶能解决。
  - 短期风险：读板被误解为已经修复模型。
  - 控制方式：`recommended_next_step` 固定为四轴候选修复设计，且 `must_not_read_as` 禁止接线。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：新增 `market_env_validation.market_env_four_axis_boundary_candidate_review` 契约。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_market_env_four_axis_boundary_candidate_review` 并挂到报告顶层。
  - `tools/diagnostics/build_market_env_validation.py`：no-write 摘要透出该 review。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补四轴覆盖、边界样本、只读边界和禁止接线断言。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`20 passed`；仅第三方 `requests` 依赖版本 warning。

- no-write 读数：
  - `review_version=market_env_four_axis_boundary_candidate_review_v1`。
  - `status=candidate_observing`。
  - `candidate_scope.sample_count_total=1457`。
  - 目标边界对：`low_volatility -> neutral`、`low_volatility -> trend_down`、`trend_down -> low_volatility`。
  - `all_required_axes_represented=true`，覆盖趋势、波动、转折、置信稳定 4 个轴。
  - 趋势轴：`semantic_match_rate≈0.1695`，`semantic_mismatch_rate≈0.8305`；方向分布为 downward 888、upward 479、sideways 90。
  - 波动轴：`market_volatility_state_distribution` 为 medium 1132、low 325；说明大量所谓低波边界实际处在中波事实里。
  - 转折轴：`turn_overlap_rate≈0.1057`，`neutral_boundary_share≈0.3411`。
  - 置信稳定轴：`low_confidence_rate≈0.9808`，`top2_margin_mean≈0.0465`，`market_env_confidence_mean≈0.3083`，来源全部为 `model_predict_proba`。
  - 人话结论：模型不是简单“少一点低波规则”就能修好；它在趋势语义、波动事实和低置信边界上同时模糊。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写新增正式 latest/history/manifest。
  - 该 review 只能用于 validation-only / research-only 人工复核。

- 下一步建议：
  - 推荐方案（最省心）：做一个最小四轴候选规则设计，仍只读，不改正式 `market_environment`；验收看趋势语义错配率、中波误归类、转折重叠、低置信率是否有清晰改善。
  - 备选方案（更强但更复杂）：加入 SectorEnv、涨跌家数、资金等旁证做边界样本交叉验证；代价是影响面更大，必须先确认 governed-safe 历史边界，且仍不得接 RL/交易。

## 五轴主线：最小四轴候选规则草案只读闭环（北京时间 2026-05-05）

- 结论小结：
  - 本轮在 `market_env_four_axis_boundary_candidate_review` 内新增 `minimal_four_axis_candidate_rule_draft`。
  - 它不是正式规则，也不是标签修改；它只把下一轮可验证的最小四轴候选规则列出来。
  - 真实 4 指数 no-write 读数显示 3 条规则都有命中，说明下一步可以做只读 shadow replay，而不是继续扩写材料。

- 我们想做什么：
  - 把“四轴边界候选实验”的发现收敛成最小规则草案。
  - 人话：前一轮已经知道哪里模糊，这一轮要把“下一步试着怎么分组验证”写成机器可读规则。

- 为什么对炒股赚钱有用：
  - 这一步仍不直接对比赚钱。
  - 它服务于 MarketEnv 主责：让系统更准确表达市场趋势、波动、转折和置信状态。
  - 人话：市场状态说得更清楚，后面 RL、选股、仓位才有更可靠的上游输入；但最终赚钱仍需要多个业务模块串联验证。

- 流程复杂度自检：
  - 当前流程：已有四轴候选样本表，但下一步如果只靠人工读法，容易再次走散。
  - 新增内容：只在现有 review 内新增一个规则草案字段和单测；不新增模块、不新增产物路径、不新增调度、不新增门禁。
  - 防止的真实风险：继续把同一问题拆成更多说明材料，而没有形成可验证的下一轮 shadow replay 条件。
  - 更小替代：只在文档写“下一步做规则”；不选，因为不能被测试和 no-write 固定。
  - 退出条件：下一轮必须做只读 shadow replay 前后四轴指标对照；如果不能产生指标变化，就停止推进规则。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只读取现有 active MarketEnv 模型的概率边界样本。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write 和 `fix-menv-1.md`；正式训练、RL、交易不消费。
  - 失败时如何回退：无边界样本则 `no_data`；不得 fallback 成正式业务信号。
  - 版本与产物如何追踪：新增草案版本 `market_env_four_axis_minimal_candidate_rule_draft_v1`；不写新增 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：`market_env_four_axis_boundary_candidate_review` 已有边界样本和四轴画像。
  - 目标结构：在同一 review 内新增 `minimal_four_axis_candidate_rule_draft`，输出 `candidate_rule_rows / support_conditions / next_validation_metrics / stop_conditions`。
  - 迁移动线：四轴边界样本 -> 最小规则草案 -> 下一轮只读 shadow replay -> 再决定停止或进入更高等级设计评审。

- 技术军师结论：
  - 支持本轮小改，因为它把“继续做什么”变成可测试规则，不再停留在说明材料。
  - 反对现在直接改正式标签或训练 target；当前只是证明规则有样本、有四轴覆盖，不证明可正式上线。
  - 短期风险：规则草案被误读为正式规则。
  - 控制方式：字段固定 `classification_uses_future_data=false`、`formal_consumers=[]`、`ready_for_formal_promotion=false`，并写明禁止接线。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：扩展 `market_env_four_axis_boundary_candidate_review` 契约，加入 `minimal_four_axis_candidate_rule_draft`。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_minimal_four_axis_candidate_rule_draft` 和规则行构建逻辑。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补规则草案版本、只读边界、future 禁用、formal consumers 为空和禁止接线断言。
  - `fix-menv-1.md`：追加本章节记录。

- Docker 验收结果：
  - 命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`20 passed`；仅第三方 `requests` 依赖版本 warning。

- no-write 读数：
  - `review_status=candidate_observing`。
  - `sample_count_total=1457`。
  - `draft_status=draft_observing`。
  - `classification_uses_future_data=false`，`future_fields_usage=validation_only`。
  - 规则 1：`medium_volatility_semantic_mismatch_low_confidence_boundary` 命中 `914`，占边界样本约 `62.73%`。
  - 规则 2：`downward_trend_probability_boundary` 命中 `872`，占边界样本约 `59.85%`。
  - 规则 3：`neutral_transition_watch_boundary` 命中 `276`，占边界样本约 `18.94%`。
  - 支持条件：样本量、四轴覆盖、至少两条规则有样本、中波边界占比均通过；正式晋级仍为 `observe_only`。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写新增正式 latest/history/manifest。
  - 该草案只能用于 validation-only / research-only 的下一轮 shadow replay。

- 下一步建议：
  - 推荐方案（最省心）：做只读 shadow replay，对这 3 条最小规则做前后四轴指标对照，验收 `semantic_mismatch_rate_delta / medium_volatility_misclassification_share_delta / turn_overlap_rate_delta / low_confidence_rate_delta / top2_margin_mean_delta / short_state_run_rate_delta`。
  - 备选方案（更强但更复杂）：在 shadow replay 中并列加入 SectorEnv、涨跌家数、资金旁证；代价是影响面更大，必须先确认 governed-safe 历史边界，仍不得接正式训练或交易。

## 五轴主线：最小四轴候选规则 shadow replay 只读验收（北京时间 2026-05-05）

- 结论小结：
  - 本轮新增 `minimal_four_axis_candidate_shadow_replay_review`，对 3 条最小四轴候选规则做只读 shadow replay。
  - 真实 4 指数 no-write 读数显示：规则解释了约 `90.85%` 的边界样本，6 个四轴指标全部改善。
  - 这说明候选规则有继续做更小范围设计评审的价值，但仍不能直接改正式标签、训练、RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 对上一轮 3 条最小候选规则做前后对照。
  - 人话：不是只说“规则看起来合理”，而是看规则解释掉一批边界样本后，剩下没解释的样本是否真的更少、更清楚、更不模糊。

- 为什么对炒股赚钱有用：
  - 这一步仍不直接证明赚钱。
  - 它验证的是 MarketEnv 主责：市场状态表达能不能更清楚地区分下跌、中波、震荡/转折和低置信。
  - 人话：上游市场环境判断更真实，后续 RL、选股、仓位才更可能用对环境；最终赚钱仍要多个模块串联后再验证。

- 流程复杂度自检：
  - 当前流程：已有最小规则草案，但还不知道规则应用后四轴指标是否改善。
  - 新增内容：只在现有 `market_env_four_axis_boundary_candidate_review` 内新增 shadow replay 子读板；不新增模块、不新增产物路径、不新增调度、不新增门禁。
  - 防止的真实风险：只凭规则草案继续推进，实际却不能改善趋势、波动、转折、置信稳定表达。
  - 更小替代：人工看规则命中数；不选，因为无法证明前后四轴指标变化。
  - 退出条件：如果下一步不能进入更小范围候选设计评审，或加入旁证后指标反转，应停止扩展规则。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只读取现有 active MarketEnv 模型的概率边界样本。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write 和 `fix-menv-1.md`；正式训练、RL、交易不消费。
  - 失败时如何回退：无边界样本则 `no_data`；不得 fallback 成正式业务信号。
  - 版本与产物如何追踪：新增读板版本 `market_env_four_axis_minimal_candidate_shadow_replay_review_v1`；不写新增 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：四轴边界候选读板已有样本、规则草案和四轴画像。
  - 目标结构：新增 `minimal_four_axis_candidate_shadow_replay_review`，输出 `baseline_boundary_profile / explained_candidate_profile / residual_ambiguous_profile / rule_replay_rows / before_after_metric_rows`。
  - 迁移动线：最小规则草案 -> 只读 shadow replay -> 前后四轴指标对照 -> 决定是否进入更小范围候选设计评审或停止。

- 技术军师结论：
  - 支持本轮小改，因为它产生真实可验证状态变化：6 个四轴指标都有前后对照。
  - 反对现在直接正式接线；当前只证明“规则能解释边界模糊”，还没证明跨年度、跨指数、旁证数据稳定。
  - 短期风险：把 explained sample share 误读为准确率。
  - 控制方式：读板固定 `classification_uses_future_data=false`、`formal_consumers=[]`、`ready_for_formal_promotion=false`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：扩展 `market_env_four_axis_boundary_candidate_review` 契约，加入 `minimal_four_axis_candidate_shadow_replay_review`。
  - `zservices/market_env/validation_report_service.py`：新增 shadow replay 构建逻辑；边界样本补 `short_run_context`，使稳定轴能验收短状态段。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补 shadow replay 版本、指标行、规则回放行、future 禁用、formal consumers 为空和禁止接线断言。
  - `fix-menv-1.md`：追加本章节记录。

- Docker 验收结果：
  - 轻量验证命令：`docker compose exec -T scheduler sh -lc "cd /app && python -m py_compile zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && ruff check zservices/market_env/validation_report_service.py tools/diagnostics/build_market_env_validation.py tests/unit/zservices/market_env/test_validation_report_service.py && pytest -q -o addopts='' tests/unit/zservices/market_env/test_validation_report_service.py -q"`。
  - 结果：`py_compile` 通过，`ruff check` 通过，`pytest` 通过，`20 passed`；仅第三方 `requests` 依赖版本 warning。
  - 真实 no-write 抽数命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python - <<'PY' ... generate_market_env_validation_report(write=False) ... PY"`。
  - 结果：约 9 秒完成，未写 latest/history。

- no-write 读数：
  - `review_status=candidate_observing`。
  - `sample_count_total=1454`。
  - `shadow_status=shadow_replay_ready`。
  - `explained_sample_count=1321`，`residual_ambiguous_sample_count=133`，`explained_sample_share≈0.9085`。
  - 规则 1：`medium_volatility_semantic_mismatch_low_confidence_boundary` 命中 `911`，占比约 `62.65%`。
  - 规则 2：`downward_trend_probability_boundary` 命中 `872`，占比约 `59.97%`。
  - 规则 3：`neutral_transition_watch_boundary` 命中 `275`，占比约 `18.91%`。
  - 趋势轴：`semantic_mismatch_rate` 从 `0.8301` 降到 `0.8195`，改善 `-0.0106`。
  - 波动轴：`medium_volatility_boundary_share` 从 `0.7765` 降到 `0.1880`，改善 `-0.5885`。
  - 转折轴：`turn_overlap_rate` 从 `0.1039` 降到 `0.0075`，改善 `-0.0963`。
  - 置信轴：`low_confidence_rate` 从 `0.9807` 降到 `0.9248`，改善 `-0.0559`。
  - 置信轴：`top2_margin_mean` 从 `0.0465` 升到 `0.0747`，改善 `+0.0282`。
  - 稳定轴：`short_state_run_rate` 从 `0.0935` 降到 `0.0226`，改善 `-0.0710`。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写新增正式 latest/history/manifest。
  - 该 shadow replay 只能用于 validation-only / research-only。

- 下一步建议：
  - 推荐方案（最省心）：进入更小范围候选设计评审，只围绕已改善最明显的“中波 + 语义错配 + 低置信”边界，设计是否应拆到波动轴/置信轴，而不是改总标签。
  - 备选方案（更强但更复杂）：先加入 SectorEnv、涨跌家数、资金旁证做交叉验证；代价是影响面更大，必须确认 governed-safe 历史边界，仍不得正式接线。

## 五轴主线：中波语义错配低置信边界设计评审（北京时间 2026-05-05）

- 结论小结：
  - 本轮在 `market_env_four_axis_boundary_candidate_review` 内新增 `medium_volatility_semantic_mismatch_low_confidence_boundary_design_review`。
  - 它只看最强边界：`medium_volatility_semantic_mismatch_low_confidence_boundary`。
  - 目标不是改总标签，而是判断这类样本应先归到波动轴、置信稳定轴、趋势轴，还是继续不可判定。
  - 当前仍是 validation-only / research-only，不接正式训练、RL、交易、仓位或 Team Gate。

- 我们想做什么：
  - 把 shadow replay 中命中最多的一条规则单独做设计评审。
  - 人话：先看清这类“中波事实 + 标签语义打架 + 模型没把握”的样本到底是哪条轴坏了，不急着把 `market_environment` 改成新标签。

- 为什么对炒股赚钱有用：
  - 这一步仍不直接证明赚钱。
  - 它降低的是上游环境误读风险：如果市场真实是中波边界却被总标签含混表达，后续 RL、选股、仓位可能用错市场状态。
  - 人话：先把天气预报说准，再谈怎么开车；不能把天气诊断直接当交易信号。

- 流程复杂度自检：
  - 当前流程：已有四轴候选 review、3 条最小规则和 shadow replay，但最强边界还缺少“该归哪条轴”的设计读板。
  - 新增内容：只在现有 review 内新增一个子字段；不新增模块、不新增数据源、不新增 latest/history、不新增调度、不新增门禁。
  - 防止的真实风险：把 explained_sample_share 误读为准确率，或者把中波边界直接改成正式总标签。
  - 更小替代：只在文档写“建议拆到波动轴/置信轴”；不选，因为不能被测试和 no-write 固定。
  - 删除/降级条件：若命中样本为 0、跨指数集中在单一指数且无法解释，或需要未来收益定义当天分类，则降级为观察并停止推进。

- 模型治理 5 问：
  - 模型在学什么：本轮不训练，只读取现有 active MarketEnv 模型概率边界样本。
  - 谁生产它：`generate_market_env_validation_report` 的 validation-only 层。
  - 谁消费它：diagnostics no-write 和 `fix-menv-1.md`；正式训练、RL、交易不消费。
  - 失败时如何回退：无命中样本则 `no_matching_rows`；不得 fallback 成正式业务能力。
  - 版本与产物如何追踪：新增读板版本 `medium_volatility_semantic_mismatch_low_confidence_boundary_design_review_v1`；不写新增 latest/history/manifest。

- 架构设计师结论：
  - 当前结构：`market_env_four_axis_boundary_candidate_review` 已有边界样本、最小规则和 shadow replay。
  - 目标结构：在同一 review 内新增最强边界 design review，输出 `candidate_scope / four_axis_profile / by_index / axis_assignment_rows / support_evidence / opposing_evidence / stop_conditions`。
  - 迁移动线：shadow replay 识别最强边界 -> 设计评审归轴 -> 再决定是否做 validation-only 旁证交叉验证或停止。

- 技术军师结论：
  - 支持本轮小改，因为它产生可验证状态变化，并防止继续低波单桶深挖。
  - 反对现在加入 SectorEnv、涨跌家数、资金旁证；这些更强但影响面更大，应等本设计读板确认后再做。
  - 短期风险：被误读成“规则可上线”。
  - 控制方式：字段固定 `classification_uses_future_data=false`、`future_fields_usage=validation_only`、`formal_consumers=[]`、`ready_for_formal_promotion=false`。

- 代码执行范围：
  - `docs/architecture/PROJECT_CONTRACTS.md`：扩展四轴边界候选契约，加入新 design review 子字段。
  - `zservices/market_env/validation_report_service.py`：新增 `_build_medium_volatility_semantic_mismatch_low_confidence_boundary_design_review` 并挂入 `market_env_four_axis_boundary_candidate_review`。
  - `tests/unit/zservices/market_env/test_validation_report_service.py`：补版本、只读边界、future 禁用、formal consumers 为空和禁止接线断言。
  - `fix-menv-1.md`：追加本章节记录。

- 是否影响正式训练、RL、交易、仓位、Team Gate：
  - 不影响正式训练，不改变训练 target、标签、模型参数或 schedule。
  - 不改变 RL observation、reward、action、label。
  - 不改变交易计划、订单、仓位或 Team Gate。
  - 不写新增正式 latest/history/manifest。
