# 结论小结（先结论）
- MoE 去留的“12个月离线重跑 + 自然周对照（10交易日信号层 + 周调仓B组合层）”**可以落地**，但前提是：评估链路必须**强制离线**且**只读本地落盘**，任何缺数据都必须“显式暴露/样本缩水/失败”，禁止隐式下载与禁止造假兜底。
- 当前系统做该评估的最小数据集是：**交易日历 + 个股日线OHLCV/amount（至少含 open 用于T+1）**；若启用基本面/估值特征，则还需要 **fundamental（日频 daily_basic 类字段）**。
- 若要展示/利用“市场环境官（market_env）”的状态，必须明确其真实数据来源（通常是**指数日线**），否则会发生“拿个股快照当指数输入”的语义漂移；在未补齐指数数据前，建议评估链路里对 market_env 只做**可选展示**而不作为硬过滤。

# 背景与目标（最小信息集）
- 目标：用回测/对照证据决定 MoE 是否纳入生产核心（当前 MoE 仅 shadow，不自动切换生产）。
- 约束：
  - 禁止任何假数据/模拟数据/默认值兜底影响真实业务分析。
  - 禁止随意下载数据；必须先明确“需要哪些数据/来源/路径/口径”，再按计划下载并落盘本地。

# 数据需求清单（按“必需 → 可选”排序）
## P0（必需：没有就无法评估/回测）
- 交易日历（Trading Calendar）
  - 用途：自然周划分、10交易日 horizon 取样、回测交易日对齐
  - 本地落盘：`trad_data/unified/trading_calendar.csv`
  - 要求字段：至少能输出 `YYYY-MM-DD` 序列
- 个股日线行情（Stock Daily OHLCV）
  - 用途：
    - 信号层：10交易日 forward return 计算
    - 组合层：RealDailyBacktestEngine 的 **T+1 open 执行语义**（必须有 open）
    - MoE/监督特征：200天 lookback（至少 close/volume；建议齐全 OHLCV+amount）
  - 本地落盘（任意一种存在即可，推荐 stock_daily/symbol）：
    - `trad_data/unified/raw/stock/stock_daily/symbol/{ts_code}_stock_daily.csv`
    - `trad_data/unified/raw/stock/daily/{ts_code}_daily.csv`
  - 必需字段（最低）：`trade_date`（或 `date`）、`open`、`close`、`volume`
  - 强烈建议字段：`high`、`low`、`amount`

## P1（可选但强烈建议：提升“完整模式/特征质量”）
- 基本面/估值/市值（日频 fundamental）
  - 用途：
    - 完整模式过滤（例如：pe/pb/市值/换手/量比等）
    - MoE/监督特征补充（提高可解释性与稳定性）
  - 本地落盘：
    - `trad_data/unified/raw/stock/fundamental/{ts_code}_fundamental.csv`
  - 常见字段（示例）：`trade_date, pe, pe_ttm, pb, ps, ps_ttm, dv_ratio, dv_ttm, total_mv, circ_mv, turnover_rate, volume_ratio`

## P2（可选：用于“市场环境官/大盘状态”展示与解释）
- 指数日线（Index Daily）
  - 用途：market_env 的真实输入（大盘状态/风格/风险偏好等）
  - 本地落盘（待确认仓库实际路径/口径）：建议与 unified 体系一致（按指数 symbol 存放）
  - 停止条件：若指数数据缺失，则 market_env 仅展示“不可用/缺数据”，禁止用个股数据替代。

# 数据覆盖预检（不下载）
- 预检目标：在点“离线重跑12个月”前，先回答两个问题：
  - 本地数据**是否覆盖**窗口（start/end）？
  - 缺口在哪些 symbol/字段/日期范围？
- 已实现（样本预检，不触发下载）：
  - `zservices/preflight/local_data_coverage_service.py`：检查本地文件存在、关键列存在、日期范围覆盖（默认抽样 200 只）
  - 周对照报告会把预检摘要写入 `data_preflight` 字段（SSOT）。

# 下载计划（仅作为“执行前清单”，不自动执行）
- 原则：
  - 先跑预检拿到缺口清单 → 再按缺口下载 → 再离线重跑
  - 下载入口必须是显式命令/任务（不能由评估链路隐式触发）
- 待确认项（需要你拍板/或我继续调研后给最终命令）：
  - 指数日线的统一落盘路径与下载命令入口
  - 是否需要复权因子/除权处理（当前回测口径默认按落盘原始字段）
