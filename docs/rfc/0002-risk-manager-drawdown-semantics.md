# RFC 0002: RiskManager 回撤/亏损口径（SSOT + 消费链路对齐）

- 结论小结
  - `max_peak_drawdown` 与 `max_daily_drawdown` 是两个不同概念：前者是“历史峰值 -> 当前”的回撤，后者是“日内峰值 -> 当前”的回撤；不应强行合并为一个参数。
  - `max_daily_loss` 定义为“日初权益 -> 当前权益”的日内亏损（权益口径，含浮盈浮亏），与 `max_daily_drawdown` 同时存在且语义不同。
  - 风控输入的落盘 SSOT 推荐以 `runtime_data/accounting/account_snapshot_last.json` 为准；RiskManager 只消费其中 `risk_inputs` 对应字段。

## 1. 背景与目标（facts-only）

- 目标：明确并固化 RiskManager 口径，避免“参数名相同但业务含义不同/或被误用”的脑裂。
- 本 RFC 只定义口径与契约，不直接改变交易行为阈值策略（阈值演进应走治理路径）。

## 2. 关键名词与数据口径（Contract-First）

- 数据来源（producer）
  - `zservices/accounting/account_snapshot_service.py` 负责从成交回执/出入金账本派生账户快照（SSOT），并提供 `account_config.risk_inputs` 给计划链路消费。

- 风控输入字段（consumer input: dict）
  - `current_portfolio_value`：当前权益/总资产（含现金与持仓市值；权益口径）
  - `peak_portfolio_value`：历史峰值权益（跨日/跨 episode 的“至今最高”）
  - `day_start_portfolio_value`：日初权益（以系统 SSOT 时区的 day_start 为边界）
  - `intraday_peak_portfolio_value`（可选）：日内峰值权益（从 day_start 到当前的最高点）

## 3. 计算定义（数学定义）

- 记号
  - cur = `current_portfolio_value`
  - peak = `peak_portfolio_value`
  - day0 = `day_start_portfolio_value`
  - day_peak = `intraday_peak_portfolio_value`（可选）

- `peak_drawdown`（对应阈值 `max_peak_drawdown`）
  - 定义：`(peak - cur) / peak`，并 clamp 到 `[0, +inf)`（负值视为 0）
  - 业务语义：账户从历史最高点回撤了多少（跨日/跨窗口）

- `daily_loss`（对应阈值 `max_daily_loss`）
  - 定义：`(day0 - cur) / day0`，并 clamp 到 `[0, +inf)`（负值视为 0）
  - 业务语义：今天从日初到当前“亏了多少”（权益口径，含浮盈浮亏）

- `daily_drawdown`（对应阈值 `max_daily_drawdown`）
  - 定义（强约束）：
    - 仅当提供 `day_peak` 时：`(day_peak - cur) / day_peak`
    - 若缺失 `day_peak`：`daily_drawdown` 口径不可用（不得回退为 `(day0 - cur) / day0`），并且 `max_daily_drawdown` 的硬线不启用
  - 业务语义：今天从日内最高点回撤了多少（比 daily_loss 更“敏感”，可用来限制高波动回撤）

## 4. fail-fast 约束（生产语义优先）

- 当缺失以下关键字段任一项时，应返回 `status=no_data`，而不是“假装风险为 0”：
  - `current_portfolio_value`
  - `peak_portfolio_value`
  - `day_start_portfolio_value`

（说明：`intraday_peak_portfolio_value` 缺失不阻断，但会导致 daily_drawdown 口径不可用；此时应在输出 evidence 中标注来源为 `no_data`，并且不启用 `max_daily_drawdown` 硬线。）

## 5. 阈值策略建议（不改行为的长期演进方向）

- Baseline（默认基线）
  - 默认阈值可以先作为“静态基线”，但必须明确它只是初始模式，后续应支持治理与演进。

- 长期自进化路径（建议）
  - 以 `MarketEnv`/波动率状态作为“治理建议”的输入，生成 `cap_factor` 等受控产物（governed artifacts），再决定是否进入 enforce 阶段。
  - 禁止 UI/运行时开关直接改变 enforce 行为；只能通过版本推进 + 可回滚发布实现。
