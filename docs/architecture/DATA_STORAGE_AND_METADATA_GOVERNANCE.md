# 文件路径：docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md
# 文件名：DATA_STORAGE_AND_METADATA_GOVERNANCE.md
# 文件职责：统一收口数据类型分类、统一存储布局、元数据设计、缺口检测与相关修复结论，作为数据存储与元数据治理的唯一母文档。

# 数据存储与元数据治理

## 结论小结

- 目标：把`数据怎么分类、怎么存、怎么留元数据、怎么补缺口、哪些修复已完成`收口成一个正式治理入口。
- 为什么要做：如果数据类型分类、目录布局、元数据、缺口检测和修复总结分散在多篇文档，最直接的后果就是改下载链、补历史或做训练前检查时读错口径，影响数据真相和后续赚钱证据。
- 做完如何判断有没有用：后续协作者只看本文，就能回答`数据放哪、元数据怎么看、缺口怎么判、哪些是已完成修复、哪些还只是边界约束`。

## 1）当前正式范围

- 数据类型与下载口径
  - 数据类型分类、事件驱动 / 日期驱动差异、无数据语义都以本文为准。
- 存储布局
  - 统一存储与目录分层以本文为总入口，代码事实仍以正式契约和实现为准。
- 元数据
  - 元数据的职责、格式约束、修复边界和重建原则统一收口在本文。
- 缺口治理
  - 缺口检测、事件驱动数据的缺口口径、修复总结统一在本文说明。

## 2）正式入口

- 项目入口
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 代码与契约入口
  - `share/contracts/unified_storage_layout.py`
  - 相关数据下载、元数据管理、GapAnalysis 与下载核心实现
- 运行与修复入口
  - 正式下载 / 元数据重建 / 缺口分析工具链

## 3）固定边界

- 不再维护第二套`数据类型解释文档`、`元数据修复总结文档`、`缺口设计长文`。
- 不得把一次性修复报告重新当作当前正式设计入口。
- 数据目录、元数据、缺口检测若未来要变，必须先更新本文与正式契约，再改代码。

### 3.1 核心数据就绪与 schema 指纹只读契约（2026-07-14）

- 目标：复用已有预检和快照覆盖审计，提供一个只读汇总读法；它不替代 scheduler 的既有 fail-fast，也不新增下载、写盘、告警或正式门禁。
- 本批正式范围只包含以下同构落盘数据集：
  - `trading_calendar`：`trad_data/unified/trading_calendar.csv`；由交易日历服务生产，回测、下载和预检消费；最小字段为 `cal_date`、`is_open`，主键语义为 `cal_date`。
  - `stock_daily`：`trad_data/unified/raw/stock/stock_daily/symbol/{symbol}_stock_daily.csv`；由统一下载与派生链生产，正式交易计划预检消费；最小字段为 `symbol`、`trade_date`（兼容 `date`）以及 `open/high/low/close/volume`，主键语义为 `symbol + trade_date`。
- `raw_snapshot_coverage` 是多个异构按日快照的覆盖率审计结果，已被 scheduler 的交易可执行性检查使用；本批只透传其既有 `write=False` 结果，不将其伪装为单一 CSV schema，也不改变其既有 scheduler 阻断语义。
- `StandardFieldsPool` 只提供字段说明，不是本批 schema 的权威来源；schema 指纹必须以实际落盘列、现有生产者和正式消费者为准。
- schema 指纹只报告 `ready/incompatible/not_checked` 和实际命中的列名，不写 `schema_version`、不重写历史文件、不提供迁移或自动兼容。真实字段语义变化发生时，必须另起任务，补兼容读法、回滚方式和消费者验证。
- 汇总层与 schema 检查默认 no-write、不得被 scheduler、交易计划、训练或下载主链调用；本批唯一消费者为诊断/测试入口。回滚仅删除本批 coverage_readiness 的新增函数与测试，不触及数据文件和既有预检。
- `index_daily` 的唯一生产/读取边界必须在同日期去重前过滤不完整或非正数 `open/high/low/close` 的占位行；有效 OHLC 行不能被同日的坏行覆盖。统一下载核心阻止新坏快照写入，`LocalLoader` 读取现有 per-symbol 文件时也过滤坏行；正式 MarketEnv/风险事实与只读研究入口必须复用同一清洗语义。本修复不自动重写历史 CSV，历史数据修复必须另行只读核验后显式执行。

### 3.2 数据质量趋势监控决策（2026-07-14）

- 结论：本阶段不新建趋势服务、history 写入、dashboard、告警或硬门禁。现有证据足以说明本地日线覆盖有可复核的历史，但没有显示需要新增一套监控的持续恶化。
- 已核验的历史来源：
  - `runtime_data/local_data_coverage_history/` 有 54 份 facts-only 覆盖审计。相同 `lookback_trading_days=60`、`sample_limit=200` 的 52 份中，27 份有 `insufficient_range`，但 `missing_files=0`、`missing_cols=0`；2026-04 至 2026-06 的近期开窗稳定在 1-3 个历史不足样本，未显示上升。
  - `runtime_data/local_market_data_preflight_history/` 有大量预检记录，但其 symbol universe 与检查窗口不同；最近 26 个 distinct window 没有缺文件、落后或历史不足。该来源不得与 200 样本覆盖审计混合计算趋势。
  - `runtime_data/raw_snapshot_coverage_last.json` 只有 latest，没有可比 history；`trad_data.DataQualityReport` 当前没有可用的 `reports/data_quality` 历史样本。context-hub 的 `data_quality` 仅为资产目录，不保存指标时序。
- 后续只有在同一检查口径、同一 universe 与同一窗口下出现连续的恶化证据，且已有正式消费者确实需要跨期判断时，才允许提出一个只读滚动汇总；届时必须直接复用现有 history，不得为了监控另建采集、数据库或告警链。

## 4）吸收范围

- 本文吸收并替代以下文档的正式入口职责：
  - `docs/DATA_TYPE_CLASSIFICATION_AND_DOWNLOAD_STRATEGY.md`
  - `docs/DATA_CHARACTERISTICS_ANALYSIS.md`
  - `docs/UNIFIED_STORAGE_STRATEGY_DESIGN.md`
  - `docs/METADATA_DESIGN.md`
  - `docs/METADATA_FIX_SUMMARY.md`
  - `docs/GAP_DETECTION_DESIGN.md`
  - `docs/GAP_ANALYSIS_FIX_SUMMARY.md`
  - `docs/EVENT_DRIVEN_DATA_GAP_STRATEGY.md`
  - `docs/STOCK_BASIC_INFO_FIX_SUMMARY.md`
  - `docs/symbol_writer_operations.md`
  - `docs/NO_DATA_TYPES_ANALYSIS.md`
  - `docs/data/margin_detail_assessment.md`

## 5）追溯说明

- 上述文档中的历史设计推导、阶段修复过程和单次问题背景，不再分别保留为入口。
- 后续若需要追溯历史实现阶段，以 Git 历史和运行期证据为准，不再回到多篇旧文档分头查找。

## 6）退役数据类型契约

### `INDEX_MINUTE_30M` 指数 30 分钟退役契约（2026-06-11）

- 当前正式语义
  - `INDEX_MINUTE_30M` 是历史遗留数据类型。由于 Tushare `idx_mins` 当前账号无权限，已退出默认日更、专项补数、数据检查、研究候选和正式/影子消费者。
  - 保留 DataType、历史路径和 metadata 读法只为兼容旧产物、旧测试和人工追溯；新链路不得再依赖该数据。
  - 该数据不得直接或间接改变正式交易计划、资金、订单、仓位、Team Gate、RL observation/reward/action/training label、MarketEnv active model serving 或任何模型 latest/history/manifest。
- 数据类型与 SSOT 路径
  - DataType：`DataType.INDEX_MINUTE_30M = "index_minute_30m"`。
  - 频率固定：`30min`；第一阶段不得扩成 1/5/15/60 分钟可配置族。
  - SSOT 路径：`trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv`。
  - 存储模式：`symbol_based`。
  - 首批固定指数 universe：`000300.SH`、`000905.SH`、`000852.SH`、`399006.SZ`。
  - `INDEX_MINUTE_30M_SYMBOLS` 仅作为历史遗留 universe 说明，不代表未来会自动维护。
- 生产者与下载链路
  - 默认日更：禁止纳入 `DAILY_UPDATE_DATA_TYPES`。
  - 非阻断日更：禁止纳入 `DAILY_UPDATE_NON_BLOCKING_DATA_TYPES`；不再以“失败但不阻断”的方式反复请求无权限接口。
  - 专项补数 / 回填 / 数据检查：不得触发 `idx_mins`；只允许历史只读工具展示已存在文件覆盖情况，且必须标记 retired。
  - 允许修改/注册点：`share/types/business/data_types.py`、`share/contracts/unified_storage_layout.py`、`config/data_download_config.py`、`zservices/data/extensions/tushare_download_handler.py`、`zservices/data/core/unified_download_core.py`、`zservices/data/core/metadata_manager.py`、`zservices/data/data_download_web_service.py`、`zservices/data/unified_data_status_service.py`。
  - 禁止新建第二套下载器、第二套 Tushare client、MarketEnv 专属下载器、独立 scheduler、UI 专属下载路径或绕过统一下载服务的 runtime 开关。
  - Tushare 接口当前按 `idx_mins` 口径理解；已确认当前账号无权限。除非未来另起高风险任务并先更新本契约，否则不得重新启用该接口。
- 落盘字段与 metadata
  - 最小稳定 CSV 字段：`ts_code / trade_time / open / high / low / close / vol / amount`。
  - 稳定写入规则：按 `(ts_code, trade_time)` 合并，重复记录保留最后一次拉取结果，按 `trade_time` 升序；禁止按日线的 `date/trade_date` 去重逻辑处理分钟数据。
  - metadata 必须至少能表达 `start_date / end_date / latest_trade_time / bars_per_day_min / bars_per_day_median / time_grid_version`。
  - `time_grid_version` 当前固定为 `cn_a_share_index_30m_v1`。
  - 每个完整交易日应以约 8 根 30 分钟 bar 作为基础完整性原子；低于阈值时不得视为完整。第一阶段不要求自动修复逐 bar 缺口，但必须显式诊断。
- 消费者边界
  - `zservices/market_env/market_index_risk_facts_service.py` 只允许输出 `index_minute_30m_read.status=retired`。
  - `zservices/market_env/validation_report_service.py` 只允许输出 retired/unavailable 诊断。
  - `zservices/preflight/distribution_risk_fact_service.py` 的 30 分钟确认候选必须为 retired，不得读取分钟文件生成分数。
  - `zservices/data/unified_data_status_service.py` 默认 metadata 状态检查不得包含 `INDEX_MINUTE_30M`；只有显式传入该类型时，才允许做历史只读 metadata 展示。
  - 禁止读取并改变 `stock selection`、`TradingPolicy`、`PositionSizing`、`Team Gate`、订单构建、scheduler 主循环、RL observation/reward/action/training label、MarketEnv active 模型训练与 serving。
  - 禁止新增 `index_30m_facts_` 或 `index_minute_30m_shadow_` 新字段；历史字段只能作为 retired 诊断展示。
- 缺失、异常与回退
  - 文件不存在、列缺失、`trade_time` 全部不可解析、权限不可用导致空结果，均必须映射为 `retired/unavailable`。
  - 只读报告必须暴露 `status=retired`、`index_minute_30m_available=false` 和 `reason=idx_mins_permission_unavailable_retired` 或等价诊断。
  - 缺失不得填 0，不得冒充正常样本，不得导致正式交易计划生成失败。
  - 不得因该数据退役而清空既有 latest/history/manifest，也不得阻断正式每日数据采集和交易计划生成。
- 验收与恢复条件
  - 验收重点改为证明默认日更不再请求 `index_minute_30m`，监控/报告不再提示补 `idx_mins`，研究和预检消费者只输出 retired 诊断。
  - 若未来要恢复该数据或替换为其他日内数据源，必须另起高风险任务，补齐数据权限、生产者、消费者、模型版本、feature profile、latest/history/manifest、失败回退、离线对照和人工确认。
