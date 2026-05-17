文件路径：docs/research/bayes_kelly_position_sizing_research_archive_2026_05.md
文件名：bayes_kelly_position_sizing_research_archive_2026_05.md
文件职责：归档 2026-05 Bayes/Kelly 仓位研究的关键结论、边界、卡点与后续唯一推荐项。

# Bayes/Kelly 仓位研究归档（2026-05）

## 当前状态

- 本文档已从 `fix-yk-1.md` 收尾归档，不再作为当前活跃主线方案。
- 当前项目正式主线不是 Bayes/Kelly，而是：
  - `TradingPolicy`
  - `v3.2 strong-only take-profit slowdown`
  - `仓位管理 / 持仓续航 / 止盈节奏` 的最小正式增强

## 归档结论

- `market_breadth_daily` 只读证据已补齐，可作为市场强弱的原始事实输入。
- Bayes/Kelly 当前**不能**切入正式 `enforce`。
- 不恢复低置信 MarketEnv 牛熊/五轴标签作为正式仓位开关。
- 不新增第二套正式仓位主链；相关研究仍应复用：
  - `score_return_calibration`
  - `position_sizing_posterior`
  - `position_sizing_mode_policy`

## 关键结果

### 1. breadth 数据链

- `runtime_data/market_breadth_daily_history/` 已补齐到研究窗口需要的日期。
- `market_breadth_daily` 只允许用于：
  - 只读分层评估
  - 人工复盘
  - 周治理 / brief 展示
- 禁止直接改：
  - 订单
  - 仓位
  - `cap_factor`
  - Team Gate
  - RL 正式消费者

### 2. Bayes/Kelly 分层评估结论

- 评估口径：
  - A=`kelly_cap_only`
  - B=`bayes_kelly`
- 总体结果已收敛为：
  - Bayes/Kelly 没有稳定做到“强市放大赚钱、弱市降低回撤”
  - 当前更像是对目标仓位做小幅扰动，而不是有效动态仓位管理器
- 结论：
  - 当前只允许继续作为 `shadow / research` 证据
  - 不得进入正式仓位主链

### 3. 当前真实卡点

- `score_return_calibration_last.json` 仍是样本不足
- 已记录样本不足现状：
  - `n_samples_total=155`
  - `5d=98`
  - `20d=57`
  - `60d=0`
- `position_sizing_posterior` 的读取口径问题已修复
- `position_sizing_mode_policy` 也已补 fail-closed 护栏，避免把研究 compare 误读成正式接管证据

## 关于 overlay v0 / v1 的准确认知

- 现在项目里**仍保留** `bayes_kelly_sizing_overlay_v0`，但它只是：
  - 研究 / 对比模式
  - 只读诊断工具
  - 未进生产
- 当前正式 policy 仍是 fail-closed 回到 `kelly_cap_only`，证据见：
  - `runtime_data/position_sizing_mode_policy_last.json`
- 你提到的“v1”，当前更准确地说是：
  - `evaluate_bayes_kelly_sizing_overlay_v0.py` 里保留了更细的只读 profile
  - 例如 `gentle_restore_v1`、`regime_realign_v1`
- 这些 **不是新的正式生产模式名**，而是 `overlay_v0` 工具内部的研究 profile

## 保留的边界信息

- `bayes_kelly_sizing_overlay_v0` 不得：
  - 输出买入/卖出/止盈/清仓动作
  - 进入 `auto` 默认选择
  - 冒充正式仓位接管结论
- 若比较批次的 `mode_a / mode_b` 与正式 policy 期望不一致，必须：
  - `degraded`
  - `fail_closed`
  - 回落到 `kelly_cap_only`

## 对后续开发真正有用的信息

- 若未来重启 Bayes/Kelly 线，优先检查：
  - `score_return_calibration` 样本口径为什么长期不足
  - 是否需要调整 horizon 成熟口径或样本门槛
  - 是否值得继续保留 `overlay_v0` 研究链
- 若这些问题不先解决，不应再继续堆：
  - overlay 新规则
  - 价格/风险新护栏
  - 更多只读候选分层

## 当前唯一推荐后续项

- 如果未来还要继续这条线，只推荐做一件事：
  - 专门排查并收敛 `score_return_calibration` 样本不足的真实根因

## 不再继续的内容

- 本文不再保留：
  - 大段执行流程
  - 旧的详细验收命令
  - 已完成的中间讨论
  - 不再进入当前主线的候选设计细节

## 与当前主线的关系

- 本归档文档仅保留历史研究结论与边界提醒。
- 当前生产主线判断，仍应以：
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `runtime_data/position_sizing_mode_policy_last.json`
  - 当前 `TradingPolicy / v3.2` 主线研究文档
  为准。
