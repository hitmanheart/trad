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
    - 读法：先看置信度是否整体挤在 `<0.4`，再看分箱经验正确率是否随置信度上升，最后看低置信是否叠加语义错配、转折上下文、medium 波动、高位或短状态段。
    - 边界：固定 `apply_path=readonly_or_zero_behavior`、`facts_only=true`，不得读作正式标签映射、RL observation、reward、action、label、订单、仓位或 Team Gate / 仓位信号。
    - 验收：`tools/diagnostics/build_market_env_validation.py --no-write` 需要能看到 `confidence_system_review` 与 `confidence_system_review_by_index`；单测覆盖字段存在、只读边界、关键分箱和低置信画像。
    - 停止条件：如果该字段不能区分“模型概率整体低、标签语义混乱、特征表达不足、校准偏差”，停止继续包装新表达，先回到 confidence 来源和训练/标签审计。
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
