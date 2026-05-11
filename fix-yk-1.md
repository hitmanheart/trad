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
