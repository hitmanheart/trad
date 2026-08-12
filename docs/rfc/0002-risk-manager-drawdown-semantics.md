# RFC 0002: RiskManager 回撤/亏损口径（SSOT + 消费链路对齐）

- 结论小结
  - `max_peak_drawdown` 与 `max_daily_drawdown` 是两个不同概念：前者是“历史峰值 -> 当前”的回撤，后者是“日内峰值 -> 当前”的回撤；不应强行合并为一个参数。
  - `max_daily_loss` 定义为“日初权益 -> 当前权益”的当日亏损（权益口径，含截至日频估值点的浮盈浮亏），与 `max_daily_drawdown` 语义不同。
  - 风控输入的唯一落盘 SSOT 是 `runtime_data/accounting/account_snapshot_last.json`；RiskManager 只消费其中 `risk_inputs` 对应字段，不读取 paper 或独立 seat ledger 补值。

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
  - `intraday_peak_portfolio_value`（可选）：只有存在同一交易日内多个可信权益采样点时，才表示从 day_start 到当前的日内峰值；当前只有日频快照时必须缺失，不得用日初、收盘或历史峰值伪造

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
  - 业务语义：当日从日初到当前可用估值点“亏了多少”（当前日频系统通常是收盘估值，不代表盘中实时亏损）

- `daily_drawdown`（对应阈值 `max_daily_drawdown`）
  - 定义（强约束）：
    - 仅当提供 `day_peak` 时：`(day_peak - cur) / day_peak`
    - 若缺失 `day_peak`：`daily_drawdown` 口径不可用（不得回退为 `(day0 - cur) / day0`），并且 `max_daily_drawdown` 的硬线不启用
  - 业务语义：同一交易日内从已观测最高权益点回撤了多少；只有日频快照时不可用，不能据此宣称具备盘中风险控制能力

## 4. fail-fast 约束（生产语义优先）

- 当缺失以下关键字段任一项时，应返回 `status=no_data`，而不是“假装风险为 0”：
  - `current_portfolio_value`
  - `peak_portfolio_value`
  - `day_start_portfolio_value`

（说明：`intraday_peak_portfolio_value` 缺失不阻断账户快照和其他风险字段，但会导致 `daily_drawdown` 口径不可用；此时应在输出 evidence 中标注来源为 `no_data`，并且不启用 `max_daily_drawdown` 硬线。日频系统不得通过 snapshot carry-forward 或其他字段回填该值。）

## 5. 阈值策略建议（不改行为的长期演进方向）

- Baseline（默认基线）
  - 默认阈值可以先作为“静态基线”，但必须明确它只是初始模式，后续应支持治理与演进。

## 5.1 方案 A：风险状态与交易权限拆分（最小正式口径）

- 背景
  - 仅用 `status=ok/risk_blocked` 表达风险，会把“禁止新买”和“允许减仓保命”混在一起。
  - 真实业务里，这会产生最危险的后果：账户已经回撤较大时，本该允许卖出降风险，却被一起冻住。

- 新增输出契约（`RiskManager.get_hard_risk_limits(...)`）
  - `trade_permissions.allow_new_buy`
    - 人话：今天还能不能继续开新仓/加新风险。
  - `trade_permissions.allow_reduce_sell`
    - 人话：今天还能不能减仓、清仓、卖出保命。
  - `trade_permissions.allow_hold`
    - 人话：今天能不能继续维持原持仓不动。
  - `trade_permissions.permission_mode`
    - `normal`
    - `sell_only`
    - `capped_reentry`
    - `halted`

- Phase A 业务语义
  - `daily_loss` / `daily_drawdown` 超线
    - `status=risk_blocked`
    - `permission_mode=sell_only`
    - 禁止新买，但允许减仓/卖出。
  - 仅 `peak_drawdown` 超线
    - `status=risk_capped`
    - `permission_mode=capped_reentry`
    - 不再永久冻结，而是进入“保守恢复”状态，只允许更低的单票上限。
  - `no_data` / `error`
    - `permission_mode=halted`
    - Phase A 仍保持 fail-fast，不放开交易权限。

- 设计边界
  - Phase A 只修正“风险期允许卖出、peak drawdown 不再永久冻结”的正式语义。
  - 更复杂的恢复状态机、分阶段晋级/降级，留给后续方案 B。

- 长期自进化路径（建议）
  - 以 `MarketEnv`/波动率状态作为“治理建议”的输入，生成 `cap_factor` 等受控产物（governed artifacts），再决定是否进入 enforce 阶段。
  - 禁止 UI/运行时开关直接改变 enforce 行为；只能通过版本推进 + 可回滚发布实现。

## 5.2 方案 B：最小恢复治理叠加层（正式推荐）

- 目标
  - 在 `status=risk_capped` 时，不再只有一种固定的小仓位恢复，而是根据“账户是否止跌、大盘是否企稳、板块证据是否至少不空白”来决定：
    - 继续只卖不买；
    - 小仓位试探恢复；
    - 中等仓位恢复。

- 为什么要做
  - 直接收益：避免两种同样危险的极端：
    - 明明市场和账户已经缓和，但系统一直卡死，错过回升赚钱窗口；
    - 只是回撤硬线从 `peak_drawdown` 触发转成了 `risk_capped`，系统就机械恢复买入，导致在坏环境里越补越亏。

- 正式落点（不改 `RiskManager` 主体）
  - `RiskManager`
    - 继续只负责“硬风险事实”：
      - `risk_blocked`
      - `risk_capped`
      - `trade_permissions`
  - `trading_plan_generation_service_generate.py`
    - 负责在生成当天计划时，叠加“恢复治理”：
      - 账户恢复证据
      - 大盘恢复证据
      - 轻量板块证据

- Phase B 最小输出口径
  - 仅当 `status=risk_capped` 时，允许把 `trade_permissions.permission_mode` 进一步细分为：
    - `sell_only`
      - 人话：虽然根因还是 peak drawdown 恢复期，但今天证据不够，先不恢复买入。
    - `capped_reentry_l1`
      - 人话：允许小仓位试探恢复。
    - `capped_reentry_l2`
      - 人话：允许中等仓位恢复，但仍不是完全解封。

- 恢复证据（最小版）
  - 账户恢复
    - 最近几天不再持续创新低；
    - 当前权益已明显高于最近低点；
    - 当天没有重新触发 `daily_loss / daily_drawdown` 硬阻断。
  - 大盘恢复
    - `market_env.status=success`
    - `risk_level` 不为高风险；
    - `environment / trend_direction` 不再明显恶化。
  - 板块证据
    - 当前阶段只做轻量辅助；
    - 缺失时不做硬阻断，但会限制不能直接进入更高恢复档位。

- 设计纪律
  - 不引入复杂状态机。
  - 不把“是否开放恢复”直接交给 RL 决定。
  - 所有恢复判断都必须把诊断落入 `risk_hard_limits.evidence.reentry_governance`，便于回放与审计。
