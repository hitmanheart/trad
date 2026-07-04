# 新增数据类型工作清单

> 适用范围：本项目后续新增任意 `DataType`
> 目标：避免"能下载但没控频、能初始化但没日更、能落盘但没消费者、能跑宿主机但没做 Docker 正式验证"这类半接入假能力
> 更新时间：2026-03-13

## 1. 当前正式语义

- 把一个新数据类型，沿**正式主链**接完整：
  - `DataType`
  - `config/data_download_config.py`
  - `zservices/data/core/unified_storage_layout.py`
  - `zservices/data/core/metadata_manager.py`
  - `zservices/data/extensions/tushare_download_handler.py`
  - `zservices/data/core/unified_download_core.py`
  - `zservices/data/data_download_web_service.py`
  - `scheduler / UI / consumers / preflight / docs / tests`
- 半接入的直接风险：
  - 下载成功但频控漏接，形成大面积数据缺口；
  - UI 能初始化但每日不更新，训练继续吃旧数据；
  - 数据落盘但没有消费者，无法进入交易语义；
  - 宿主机可跑但 Docker 正式链路失败，生产调度仍会掉链子。
- 赚钱相关后果：
  - observation 混日期、缺字段、缺 symbol；
  - 交易信号误判市场状态；
  - 回测和实盘口径不一致；
  - 收益、回撤和稳定性评估失真。

## 2. 正式验收口径

- 至少同时满足下面 9 条，才允许说"这个数据类型接完了"：
  - 能在 Docker 正式环境触发下载；
  - 正式频控已登记，不靠拍脑袋 sleep；
  - 落盘路径、文件名、metadata 都符合 SSOT；
  - UI 是否开放初始化下载，语义写清；
  - 是否纳入每日自动更新，口径写清；
  - 是否纳入"前一交易日 / 近几交易日缺口审计与自动补齐"，口径写清；
  - 至少有 1 个正式消费者或明确写"暂不消费"；
  - 相关 preflight / audit / coverage 口径已补；
  - 文档与 Docker 测试都已补齐。

## 3. 推荐接入清单

### A. 业务语义

- 必须先回答 6 个问题：
  - 这是什么业务数据？
  - 是按 `trade_date` 全市场快照，还是按 `symbol` 历史序列？
  - 默认是每日自动更新，还是仅初始化/按需补齐？
  - 是全市场范围，还是基础股票池/候选池范围？
  - 未来谁消费它？
  - 缺数据时是允许 best-effort，还是必须 fail-closed？

### B. 类型与配置

- 文件：`share/types/business/data_types.py`
  - 新增 `DataType`
- 文件：`config/data_download_config.py`
  - 明确是否进入：
    - `DAILY_UPDATE_DATA_TYPES`
    - `MONTHLY_UPDATE_DATA_TYPES`
    - `QUARTERLY_UPDATE_DATA_TYPES`
    - `D_STAGE_REGISTERED_DATA_TYPES`
    - `D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES`
    - `D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES`
  - 补：
    - `BATCH_API_CONFIG`
    - `STORAGE_MODE_CONFIG`
    - 注释中的业务语义

### C. 路径与元数据 SSOT

- 文件：`zservices/data/core/unified_storage_layout.py`
  - 补目录映射
  - 补文件后缀映射
- 文件：`zservices/data/core/metadata_manager.py`
  - 确保该类型 metadata 能生成、读取、索引

### D. 下载器与统一落盘

- 文件：`zservices/data/extensions/tushare_download_handler.py`
  - 补下载分支
  - 补重试逻辑
  - **若是低频接口，必须登记接口级独立频控**
- 文件：`zservices/data/core/unified_download_core.py`
  - 补 storage mode 分支
  - 补归一化
  - 补落盘与日期扫描

### E. 正式入口与 UI

- 文件：`zservices/data/data_download_web_service.py`
  - 初始化下载是否开放
  - 每日更新是否纳入
  - symbol universe / 基础股票池口径是否明确
- 文件：`zui/pages/data_management_page_modules/simplified_download_tab.py`
  - 是否允许用户勾选
  - 文案是否明确"全市场 / 基础股票池 / 按需补齐"
  - 下载进行中按钮是否正确置灰

### F. 消费者与门禁

- 至少检查：
  - `providers/*`
  - `trading_plan_generation_service.py`
  - `preflight/*`
  - `coverage audit / facts-only 报告`
- 若该数据在业务上属于"每个交易日都应产生日快照"的类型，还必须继续检查：
  - `zservices/preflight/raw_snapshot_coverage_audit_service.py`
  - `zservices/data/data_download_web_service.py::repair_recent_required_open_day_snapshot_gaps(...)`
  - `scheduler_handlers_mixin.py` 是否已复用同一条自动补齐主链
- 原则：
  - 没有消费者，不代表不能先下载；
  - 但必须明确写"当前仅积累，不进交易语义"。

### G. 文档与测试

- 必补文档：
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `trad_data/unified/raw/DATA_CATALOG.md`
  - 当前阶段主线实施文档（当前 RL 为 `docs/architecture/RL_MAINLINE_GUIDE.md`）
- 必补测试：
  - Docker 内正式测试
  - 下载器/频控测试
  - Web 服务契约测试
  - 若 UI 状态有变化，补最小状态测试

## 4. 高频漏项清单

### 4.1 频控漏接

- 风险：
  - 接口表面能调通，但大量 symbol/date 因频控被丢掉。
- 必查：
  - `zservices/data/extensions/tushare_download_handler.py::_API_RATE_LIMITS_PER_MINUTE`
  - 是否同时复用共享频控 + 接口级独立频控
- 验收：
  - Docker 正式日志里没有持续性的 `每分钟最多访问 / 429 / too many requests`

### 4.2 初始化下载有，自动日更没有

- 风险：
  - 你第一次下得很全，几天后自动链路不更新，训练开始吃旧数据。
- 必查：
  - 是否进入 `DAILY_UPDATE_DATA_TYPES`
  - `scheduler_handlers_mixin.py` 是否真的消费这份列表
- 验收：
  - 正式 daily 任务后，下载状态库里能看到该类型的成功记录

### 4.2.1 基础股票池新增标的没有自动补历史

- 风险：
  - 某只股票一开始不在基础池，后来进池了；如果系统只下当天一条，训练看到的筹码/特征历史会太短。
- 必查：
- 若数据类型是"基础股票池范围 + symbol_based"（例如 `cyq_perf`），是否有"新进池标的自动补一段历史"的正式主链能力。
- 验收：
  - 新进池股票第一次进入正式 daily 主链时，会自动补一段历史窗口，而不是只拿当天一条。

### 4.3 UI 文案与真实范围不一致

- 风险：
  - 用户以为是一键全市场，实际只是基础股票池；
  - 或以为每天自动更，实际只是初始化补齐。
- 必查：
  - 页面文案是否写清范围与频率
- 验收：
  - 非程序用户只看 UI 说明，也不会误解

### 4.4 消费者没接，数据白下

- 风险：
  - 数据落盘很多，但训练 / trader 根本看不到。
- 必查：
  - provider / preflight / observation / audit 是否补齐
- 验收：
  - 至少 1 条正式消费链路能读到它

### 4.5 宿主机验证冒充正式结论

- 风险：
  - 宿主机脚本能跑，不代表 Docker 正式环境能跑。
- 必查：
  - 所有正式结论必须来自 Docker
- 验收：
  - 用 `docker compose exec -T ...` 给出正式验证结果

## 5. 新增数据类型时必须回答的决策表

| 问题 | 必答项 |
|------|--------|
| 下载范围 | 全市场 / 基础股票池 / 候选池 |
| 更新频率 | 每日 / 月度 / 季度 / 初始化-only |
| 存储模式 | date_based / symbol_based / global_versioned / period_based |
| 是否低频接口 | 是 / 否 |
| 独立频控值 | 必填（低频接口） |
| 是否进 UI 初始化下载 | 是 / 否 |
| 是否进自动日更 | 是 / 否 |
| 正式消费者 | 文件路径 + 字段名 |
| 缺数据策略 | fail-closed / best-effort |
| 正式验证命令 | Docker 命令 |

## 6. Docker 正式验证模板

- 语法检查：
  - `docker compose exec -T app sh -lc "cd /app && python -m py_compile <files>"`
- 精确测试：
  - `docker compose exec -T app sh -lc "cd /app && pytest -q <tests>"`（正式默认口径）
- 运行时检查：
  - `docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... PY"`

## 7. 只读历史背景：D 阶段三类数据经验

- `cyq_perf`
  - 关键经验：基础股票池范围的 symbol_based 数据，必须同时接初始化、daily 增量、消费者、preflight 和独立频控。
  - 重点风险：独立频控漏接会让接口表面可用、实际数据缺口扩大。

- `moneyflow_ind_ths / moneyflow_cnt_ths`
  - 关键经验：行业/概念资金流类型必须同时明确初始化、每日自动更新、消费者、preflight、存储路径与 metadata。
  - 重点风险：若接口存在共享频控之外的更低频限制，必须补接口级独立频控与对应 Docker 回归。

## 8. 当前 Tushare 频控与特例样本

- 当前正式实现参考：
  - `zservices/data/extensions/tushare_download_handler.py::_API_RATE_LIMITS_PER_MINUTE`
  - `config/data_download_config.py`
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 已有低频接口样本值（用于新增数据类型时比照，不代表未来可以绕过代码登记）：
  - `daily_basic=200/min`
  - `stk_factor=90/min`
  - `moneyflow=200/min`
  - `index_daily=300/min`
  - `top_list=200/min`
  - `block_trade=200/min`
  - `cn_cpi=10/min`
  - `share_float=100/min`
- 原则：
  - 这些值只能作为“接入时应登记接口级独立频控”的现有样本，不得替代代码里的正式频控表。
  - 若真实接口限速低于共享 `450/min`，必须在统一下载处理器中显式登记，而不是靠临时 sleep 或宿主机经验。

## 9. 当前数据类型特例样本

- `DataType.MACRO`
  - 当前正式口径为 `macro_v2`：复用既有 `DataType.MACRO`、`global_versioned`
    下载入口和 metadata 基础设施；正式长期落盘路径为
    `trad_data/unified/raw/macro/yearly/{YYYY}_macro.csv`。
  - 文件按自然年分区保存宏观事实长表：`2025_macro.csv` 只保存 2025 年事实，
    `2026_macro.csv` 保存 2026 年已可得事实并在本年度后续刷新；进入 2027 年后生成
    `2027_macro.csv`。不得再把 `macro/{YYYYMMDD}_macro.csv` 运行日快照作为正式长期口径。
  - 周期性更新复用 DataUpdateScheduler 既有 `global_snapshot` 机制：
    `monthly_macro_snapshot_update` 每月 8 日 03:10 触发，实际仍走
    `download_global_versioned(DataType.MACRO, force=True)`，由 `DataType.MACRO` 分支写入年度分区。
  - 字段口径固定为事实长表：`as_of_date / period / frequency / indicator_name /
    value / unit / source / api_name / schema_version / publish_lag_policy`。
  - `cn_cpi / cn_ppi / cn_m / sf_month / cn_pmi / shibor` 属于同一个
    `macro_v2` 契约内的明确指标集合，不再把 `shibor` 作为 `cn_cpi` 不可用时的 fallback。
  - 第一阶段只允许数据层和只读诊断使用；禁止直接接入正式 MarketEnv active profile、
    RL observation、订单、仓位、Team Gate 或 trader 权重。
- `stock / index_daily / stock_fundamental / institutional_flow`
  - 这些更接近“日期驱动 + 写入日期版本文件”的统一主链样式。
- `stock_technical`
  - 当前正式口径已经收口为本地计算，不再按新的 Tushare 下载类型接入。
- `share_capital`
  - 当前正式口径是复用 `stock_fundamental` 的 `daily_basic` 快照派生。
  - `share_float` 属于不同数据类型，不得混入 `share_capital` 语义。

## 8. 一句话红线

- **任何新增数据类型，如果没有同时回答"频控、日更、范围、消费者、Docker 正式验证、文档"这 6 件事，就不能对外说"已经接完"。**
