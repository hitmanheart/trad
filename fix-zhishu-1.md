# 文件路径：fix-zhishu-1.md
# 文件名：fix-zhishu-1.md
# 文件职责：记录指数 30 分钟数据接入的可落地实施方案、边界、复用链路、消费者、验收与停止条件。

# 指数 30 分钟数据接入方案

## 0. 文档边界

- 本文档是阶段实施方案和新人执行说明，不是长期正式 SSOT。
- 本文档不得替代：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - README 明确点名的正式专题文档
- 真正开始代码实施前，必须先把稳定契约同步到正式项目契约入口，至少包括：
  - 新数据类型；
  - SSOT 路径；
  - 生产者；
  - 第一阶段消费者；
  - 禁止进入正式交易行为的边界；
  - 验收与停止条件。
- 契约与阶段方案的切分：
  - 正式契约只写长期稳定内容：`DataType`、SSOT 路径、生产者、消费者白名单、只读边界、停止条件原则。
  - 本文档保留阶段实施内容：近 3 年回填、10 个交易日增量稳定观察、批次安排、接口验证记录、阶段流水。
- 若正式契约与本文档冲突，以正式契约和代码事实为准；不得用本文档绕过正式契约。

## 0.1 新人速读

- 先读顺序：
  - `DESIGN.md`
  - `AGENTS.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 本文档
- 当前已完成：
  - `INDEX_MINUTE_30M` 已注册；
  - 4 个固定指数已回填近 3 年历史；
  - 现有每日更新集合已接入；
  - 现有 `download_single_day()` 已能显式复用；
  - `market_index_risk_facts_service` 和 `validation_report_service` 已接入只读消费。
- 当前短期目标：
  - 保持数据自身稳定下载和定期更新；
  - 保持只读状态可见；
  - 保持 facts-only 消费不越界；
  - 只做低风险治理，不扩张到正式交易行为。
- 当前长期目标：
  - 继续降低脑裂和重复实现；
  - 让项目保持可回测、可评估、可进化；
  - 只把真正有验证价值的能力推进到更强消费者。
- 当前工作方法：
  - 先查契约和现状，再改代码；
  - 每批只改 1-3 个文件；
  - 先复用现有链路，不新造第二套；
  - 任何正式交易、资金、订单、仓位、scheduler 主循环、模型 latest/history/manifest 都不碰。
- 当前验证纪律：
  - 改代码后必须 Docker/app 验证；
  - 最少跑 ruff、py_compile、相关 pytest、`git diff --check`；
  - 验证失败先看是不是契约问题，不为了过测扭曲语义。

## 1. 结论

- 本方案建议接入 `4 个核心指数的 30 分钟历史分钟线`，用于增强 MarketEnv 和市场风险事实的只读判断。
- 本方案不建议接入个股分钟线，不建议接入 15 分钟作为第一步，不建议新增独立下载主链。
- 首批指数固定为：
  - `000300.SH`：沪深300，代表大盘核心与机构权重。
  - `000905.SH`：中证500，代表中盘风格。
  - `000852.SH`：中证1000，代表小盘与高弹性风格。
  - `399006.SZ`：创业板指，代表成长、科技、高弹性风险偏好。
- 第一阶段只允许作为 `facts-only / shadow / validation` 数据，不得直接改变正式交易计划、仓位、订单、Team Gate、模型 latest/history/manifest。
- 数据基础设施与业务有效性分开治理：4 指数 30 分钟数据应完成历史回填与既有每日更新接入；若业务验证不能证明增益，只停止更强消费者接入，不停止数据自身的定期补齐。

## 2. 当前项目事实

- 当前指数日线默认维护在 `config/data_download_config.py::DEFAULT_INDEX_SYMBOLS`，包括：
  - `000001.SH`
  - `399001.SZ`
  - `000300.SH`
  - `000905.SH`
  - `399006.SZ`
  - `000852.SH`
- 当前本地指数日线 SSOT 路径为：
  - `trad_data/unified/raw/index/daily/{symbol}_daily.csv`
  - `trad_data/unified/raw/index/daily/{YYYYMMDD}_index_daily.csv`
- 当前 MarketEnv 主训练更偏 `000300.SH`，多指数验证和相似环境常见使用：
  - `000001.SH`
  - `000300.SH`
  - `000905.SH`
  - `000852.SH`
- 当前 `market_index_risk_facts_service.py` 已把 `399006.SZ` 纳入风险事实默认指数，并以创业板作为正式兼容指数之一。
- 因此，创业板不应被视为边缘展示指数；更合理定位是 `成长/科技/高弹性风险偏好轴`。

## 3. 业务目标

- 补充日线指数无法表达的日内结构风险：
  - 尾盘转弱；
  - 午后接力失败；
  - 日内最大回撤；
  - 收盘靠近日内高位或低位；
  - 大盘稳定但成长/小盘风险偏好恶化；
  - 沪深300、中证500、中证1000、创业板之间的日内分化。
- 服务当前项目模式：
  - 收盘后收集历史数据；
  - 复盘与分析；
  - 生成下个交易日交易计划。
- 不服务盘中实时交易，不服务开盘前临时修正，不接实时分钟接口。

## 4. 不做什么

- 不新增第二套下载器。
- 不在 MarketEnv、报告或 UI 内直接调用 Tushare。
- 不绕过 `TushareDownloadHandler`。
- 不引入个股分钟数据。
- 不做全市场指数分钟数据。
- 不把频率做成可选配置；第一阶段固定 `30min`。
- 不接 1/5/15 分钟。
- 不直接改 MarketEnv active profile。
- 不直接改 `stock selection`、`TradingPolicy`、`PositionSizing`、`Team Gate`、正式计划输出。
- 不写模型 latest/history/manifest，不训练新模型，不替换现有模型。

## 5. 数据源与权限

- 数据源：Tushare `idx_mins`。
- 官方口径：
  - 当前统一下载核心对 `INDEX_MINUTE_30M` 传入 `pro.idx_mins(ts_code=..., freq="30min", start_date="YYYY-MM-DD 09:00:00", end_date="YYYY-MM-DD 16:00:00")`；真实探测确认日级 `YYYYMMDD` 可能漏掉结束交易日。
  - 单次最大 8000 行，可通过指数代码和时间循环获取。
- 频率：`30min`。
- 用户权限前提：
  - 该接口属于分钟历史数据权限，可能需要单独权限，不应假设普通积分已覆盖。
- 接口实施前置检查：
  - 批次 2 写代码前，必须在 Docker/app 内用真实 token 做最小接口探测。
  - 先验证 `pro.idx_mins` 是否可用、字段是否符合预期、账号是否有权限。
  - 若官方接口口径变化，必须先更新本文档和正式契约，再写实现；不得在代码里猜接口。
- 接口字段以 Tushare 实际返回为准，落盘前统一为稳定最小字段：
  - `ts_code`
  - `trade_time`
  - `open`
  - `high`
  - `low`
  - `close`
  - `vol`
  - `amount`
- 日期时间口径：
  - `trade_time` 必须可排序；
  - 不得把缺失分钟 bar 填成假数据；
  - 缺失必须进入覆盖率/缺口诊断。
- 时间网格口径：
  - metadata 需记录 `time_grid_version`，当前实现固定为 `cn_a_share_index_30m_v1`。
  - 若后续发现 Tushare 30 分钟 bar 的时间戳网格变化，必须通过 metadata 定位影响批次。

## 6. 数据类型设计

- 新增数据类型建议命名：
  - `DataType.INDEX_MINUTE_30M = "index_minute_30m"`
- 存储模式：
  - `symbol_based`
- 建议 SSOT 路径：
  - `trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv`
- 每个 symbol 文件的稳定写入规则：
  - 合并键：`(ts_code, trade_time)`。
  - 重复记录：保留最后一次拉取结果。
  - 排序：按 `trade_time` 升序。
  - 不允许按日线的 `date/trade_date` 去重逻辑处理分钟数据。
- 不建议按交易日快照存储：
  - 分钟特征需要历史窗口；
  - 按 symbol 文件更贴合当前指数日线的读取方式；
  - 便于单指数增量合并和缺口诊断。
- 首批固定 universe：
  - `INDEX_MINUTE_30M_SYMBOLS = ["000300.SH", "000905.SH", "000852.SH", "399006.SZ"]`
- metadata 增量字段：
  - `start_date` / `end_date`：仍保留日级覆盖范围，兼容现有 symbol_based metadata。
  - `latest_trade_time`：分钟级最新覆盖时间。
  - `bars_per_day_min`：最近检查窗口内单日最少 bar 数。
  - `bars_per_day_median`：最近检查窗口内单日 bar 数中位数。
  - `time_grid_version`：分钟时间网格版本。

## 7. 必须复用的现有链路

- `share/types/business/data_types.py`
  - 增加 `INDEX_MINUTE_30M` 枚举。
  - 更新 `is_index_related`。
  - 更新字符串映射。
- `share/contracts/unified_storage_layout.py`
  - 增加 `DataType.INDEX_MINUTE_30M` 的 SSOT 相对路径和文件后缀。
- `config/data_download_config.py`
  - 增加固定 4 指数列表。
  - 增加 `BATCH_API_CONFIG` 条目。
  - 增加 `STORAGE_MODE_CONFIG` 条目。
    - 数据基础设施验证稳定后加入默认每日更新列表；这只代表数据补齐，不代表业务有效性通过。
- `zservices/data/extensions/tushare_download_handler.py`
  - 增加 `_download_index_minute_30m`。
  - 通过官方当前口径 `loader.pro.idx_mins(ts_code=symbol, start_date=start_date, end_date=end_date, freq="30min")` 调用。
  - 代码实施前必须先完成最小接口探测；若当前 SDK 不支持 `idx_mins`，暂停并重新评估，不得自行改成第二套 client。
  - 复用 `_call_with_retries` 和限频机制。
  - 不新增独立 Tushare client。
- `zservices/data/core/unified_download_core.py`
  - 复用 `download_data`、`_download_single_symbol`、`_save_data`、元数据更新、symbol 文件增量合并。
  - 必须补分钟数据的 schema 归一、`(ts_code, trade_time)` 去重、按 `trade_time` 升序排序。
  - 必须在 metadata 中写入 `latest_trade_time`、bar 覆盖诊断和 `time_grid_version`。
- `zservices/data/core/metadata_manager.py`
  - 将 `INDEX_MINUTE_30M` 归为 `symbol_based`。
- `zservices/data/data_download_web_service.py`
  - 若 UI/API 需要显式触发下载，走现有 download facade / core，不新增 UI 专用下载路径。
- `zservices/data/unified_data_status_service.py`
  - 若 UI 展示覆盖状态，复用 metadata 状态口径。

## 8. 不应新增的模块

- 不新增 `index_minute_downloader.py`。
- 不新增 `tushare_index_minute_client.py`。
- 不新增独立 scheduler。
- 不新增独立数据库表。
- 不新增 runtime 开关来绕过统一下载服务。
- 不新增 MarketEnv 专属下载器。

## 9. 初始回填与日常更新

  - 初始回填：
    - 范围：近 3 年。
    - 指数：固定 4 个。
    - 方式：通过现有统一下载服务按 symbol 下载。
    - 不直接回填 10 年，除非后续消费者确有长期训练/评估需求。
    - 初始回填可人工显式触发；回填完成后，日常补齐进入既有每日自动更新集合。
  - 初始回填建议避开收盘后常规数据更新窗口，避免与 `daily_basic`、`moneyflow`、`ths_daily` 等共享 Tushare 限频。
  - 粗略规模：3 年约 720 个交易日，每日约 8 根 30 分钟 bar，约 5760 行/指数；4 指数约 23040 行，按单次 8000 行上限需要分段请求。
- 日常更新：
  - `INDEX_MINUTE_30M` 纳入现有 `DAILY_UPDATE_DATA_TYPES`，由既有收盘后数据更新编排定期补齐。
  - 也允许显式调用现有 `DataDownloadWebService.download_single_day(data_types=[DataType.INDEX_MINUTE_30M])` 或统一下载服务补当天/最近缺口；不得新增专项命令、UI 专属按钮或第二套下载入口。
  - 纳入自动更新时必须复用现有 `DAILY_UPDATE_DATA_TYPES` / download facade / `UnifiedDataDownloadCore` 流程，不得新增独立 scheduler。
  - 自动更新触发时间：收盘后、Tushare 分钟历史数据可稳定获取之后；不得使用实时接口补正式数据。
  - 自动更新范围固定为 4 个指数，不随候选池或交易计划动态变化。
  - 自动更新失败必须显式写入状态/日志/metadata 诊断；消费者只能读取 `missing/skipped`，不得把缺失当 0。
  - 仍通过统一下载服务。
  - 不接实时接口。
- 缺口处理：
  - 第一阶段只要求：
    - 每个 symbol 文件存在；
    - 最新 `trade_time` 覆盖到最近交易日；
    - 近 N 日 bar 数明显异常时报告 warning；
    - 每个完整交易日以约 8 根 30 分钟 bar 为基础完整性原子；低于阈值时不得视为完整。
    - 不自动填补假 bar。
  - 第一阶段不做复杂逐 bar 修复，但必须做按交易日 bar 数的最低完整性诊断。

## 9.1 自动更新边界

- 自动更新只表示数据基础设施补齐，不代表业务有效性通过。
- 数据基础设施最低条件：
  - 4 个指数近 3 年初始回填成功；
  - metadata 能正确反映每个指数的最新 `trade_time`；
  - metadata 能输出 `bars_per_day_min` 和 `bars_per_day_median`；
  - `unified_data_status_service` 或同等现有状态入口能展示覆盖状态；
  - 下游只读消费者遇到缺失时输出 `skipped/missing`，不影响正式交易计划；
  - Docker/app 相关下载、状态、只读报告测试通过。
- 自动更新仍属于数据补充，不代表正式模型或交易消费者接入。
- 若自动更新连续失败或缺口率异常，应停止消费者使用分钟事实，并回退到日线 MarketEnv 既有口径。

## 10. 第一阶段消费者

- 只允许以下消费者读取：
  - `zservices/market_env/market_index_risk_facts_service.py`
    - 增加只读风险事实。
  - `zservices/market_env/validation_report_service.py`
    - 增加验证项或附录。
  - `zservices/market_env/validation_report_multi_index_axis.py`
    - 验证多指数分钟结构是否改善边界解释。
  - `zservices/market_env/daily_facts_runtime.py`
    - 只允许 shadow/facts-only 附加，不进入 active model feature profile。
- 第一阶段禁止以下正式消费者读取并改变行为：
  - `stock selection`
  - `TradingPolicy`
  - `PositionSizing`
  - `Team Gate`
  - 订单构建
  - scheduler 主循环
  - RL observation/reward/action
  - MarketEnv active 模型训练与 serving
- 缺失/异常处理：
  - 文件不存在、列缺失、`trade_time` 全部不可解析、权限不可用导致空结果，均映射为 `skipped/missing`。
  - 只读报告必须暴露 `index_minute_30m_available=false` 和 `index_minute_30m_missing_reason`。
  - 不允许异常向上冒泡导致正式交易计划生成失败。
  - 不允许把缺失值填 0 后进入任何分数或模型特征。

## 11. 建议只读特征

- 单指数特征：
  - `intraday_return_30m_total`：当日日内收益。
  - `intraday_max_drawdown_30m`：30 分钟序列最大回撤。
  - `late_session_return_30m`：尾盘最后 1-2 根 30 分钟收益。
  - `afternoon_recovery_30m`：午后从低点修复程度。
  - `close_location_30m`：收盘价在当日 30 分钟高低区间的位置。
  - `late_volume_share_30m`：尾盘成交额占比。
- 多指数分化特征：
  - `cyb_vs_hs300_late_return_spread`
  - `zz1000_vs_hs300_late_return_spread`
  - `zz500_vs_hs300_late_return_spread`
  - `growth_risk_appetite_intraday_state`
- 第一阶段只输出 facts，不输出交易建议。
- 字段命名边界：
  - 第一阶段新增字段建议统一使用 `index_30m_facts_` 或 `index_minute_30m_shadow_` 前缀。
  - 不得使用会被正式交易消费者误读为执行信号的字段名，例如 `buy_signal`、`position_cap`、`team_gate_decision`。
- 所有字段都必须带 coverage/availability：
  - `index_minute_30m_available`
  - `index_minute_30m_coverage_days`
  - `index_minute_30m_missing_reason`

## 12. 验收指标

- 数据验收：
  - 4 个指数均能下载并落盘。
  - 每个文件按 `trade_time` 升序。
  - 同一 `ts_code + trade_time` 去重。
  - 近 3 年覆盖率满足研究验证需要。
  - metadata 包含 `latest_trade_time`、`bars_per_day_min`、`bars_per_day_median`、`time_grid_version`。
  - Docker/app py_compile、ruff、相关 pytest 通过。
- 业务验收：
  - 能在只读报告中解释以下风险之一：
    - 日线收涨但尾盘走弱；
    - 沪深300稳定但创业板/中证1000转弱；
    - 午后修复失败；
    - 日内最大回撤扩大；
    - 收盘位置接近日内低位。
  - 与现有日线 MarketEnv 相比，至少在 validation report 中提供增量解释，而不是重复日线信息。
  - 更强消费者接入条件：
    - 只读验证显示这些特征对次日市场风险、回撤、计划风险等级或 MarketEnv 边界有稳定解释力。
  - 停止条件：
    - 数据权限无法稳定获取；
    - 缺口率高或更新不稳定；
    - 只读报告只有解释性文字，没有可验证增益时，停止正式模型/交易消费者接入，但不等于停止数据自身定期补齐；
  - 需要为了接入它而重写下载主链或新建平行链路；
  - 任何实现尝试影响正式交易行为。

## 12.1 增量解释力评估

- 批次 5 前必须先定义最小评估指标表，不得只写定性描述。
- 最小样本门槛：
  - 至少 60 个交易日。
  - 4 个指数均有可用 30 分钟数据。
- 必须与纯日线 baseline 对照：
  - baseline：仅使用现有指数日线 MarketEnv / risk facts。
  - candidate：日线 baseline + 指数 30 分钟 facts。
- 候选评估指标：
  - `late_session_return_30m < threshold` 后，次日弱势/高回撤状态的 precision / recall。
  - `cyb_vs_hs300_late_return_spread < threshold` 后，成长/小盘风险偏好转弱的命中率。
  - `intraday_max_drawdown_30m` 分层后的次日最大回撤差异。
  - `close_location_30m` 低位收盘样本的次日风险分层。
  - candidate 是否比 baseline 更早识别 MarketEnv 边界样本。
- 通过标准：
  - 至少一个指标在样本外或滚动窗口中稳定优于 baseline；
  - 或能显著减少高回撤日的误判。
- 停止标准：
  - 指标只提供事后解释，不能改善风险分层；
  - 指标高度不稳定；
  - 指标与日线 baseline 高度重复，没有增量。

## 13. 推荐实施批次

### 批次 0：正式契约同步

- 状态：已完成（2026-05-23）。
- 修改：
  - `docs/architecture/PROJECT_CONTRACTS.md`，或 README 明确点名的正式数据契约专题文档。
  - 如 README 需要增加入口，只做最小入口同步。
- 已同步位置：
  - `docs/architecture/PROJECT_CONTRACTS.md::0.0F1 INDEX_MINUTE_30M 指数 30 分钟 facts-only 数据契约`
- 目标：
  - 把 `INDEX_MINUTE_30M` 的数据类型、SSOT 路径、生产者、第一阶段消费者、只读边界、停止条件写入正式契约。
  - 明确本文档只是实施方案，不是长期 SSOT。
  - 明确阶段参数如近 3 年回填保留在本文档，不写入长期契约。
- 禁止：
  - 不得把一次性验证数字写入长期契约。
  - 不得把后续实验流水写入长期契约。
- 验证：
  - 宿主机静态检索确认无第二套入口。
  - Docker/app 可选执行文档相关轻量检查；若只改 Markdown，至少执行 `git diff --check`。

### 批次 1：契约与数据类型

- 状态：已完成（2026-05-23）。
- 修改：
  - `share/types/business/data_types.py`
  - `share/contracts/unified_storage_layout.py`
  - `config/data_download_config.py`
- 已同步测试：
  - `tests/core/test_share_normalize_data_type_contract.py`
  - `tests/core/kernel/test_types.py`
  - `tests/unit/zservices/data/test_metadata_ssot_backfill_contracts.py`
  - `tests/unit/test_data_download_config_d_stage_daily_contract.py`
- 目标：
  - 数据类型存在；
  - 存储路径明确；
  - 固定 4 指数 universe 明确；
  - 不接消费者。
- 本批完成内容：
  - 新增 `DataType.INDEX_MINUTE_30M = "index_minute_30m"`。
  - 注册统一 raw 路径 `index/minute_30m` 与文件后缀 `minute_30m`。
  - 新增固定 4 指数 `INDEX_MINUTE_30M_SYMBOLS`。
  - 注册 `idx_mins + freq=30min` 专项下载配置与 `symbol_based` 存储模式。
  - 初始注册时未加入 `DAILY_UPDATE_DATA_TYPES`；批次 9 已升级为纳入既有每日自动更新。
- 保留边界：
  - 未触发真实 Tushare 下载。
  - 未接入消费者、UI、MarketEnv、scheduler、交易计划、资金、订单、仓位、模型 latest/history/manifest。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：相关 DataType / config / metadata 契约 pytest 52 passed。
  - `git diff --check` passed。

### 批次 2：Tushare 下载接入

- 状态：已完成（2026-05-23）。
- 修改：
  - `zservices/data/extensions/tushare_download_handler.py`
  - `zservices/data/core/unified_download_core.py`
  - `zservices/data/core/metadata_manager.py`
- 已同步测试：
  - `tests/unit/test_tushare_download_handler_index_minute_30m.py`
  - `tests/zservices/data/test_unified_download_core_index_minute_30m.py`
  - `tests/unit/zservices/data/test_metadata_ssot_backfill_contracts.py`
- 前置：
  - Docker/app 内用真实 token 验证 `pro.idx_mins` 最小调用：passed。
  - 最小探测返回字段：`ts_code, trade_time, close, open, high, low, vol, amount`。
  - 单次 8000 行限制仍保留为后续回填窗口拆分约束，本批未做批量回填。
- 目标：
  - 复用现有 `TushareDownloadHandler` 和 `UnifiedDataDownloadCore`。
  - 能下载一个指数 30 分钟数据并落盘。
  - 能按 `(ts_code, trade_time)` 增量合并，不覆盖历史。
  - 能写入分钟级 metadata 诊断。
- 本批完成内容：
  - `TushareDownloadHandler` 增加 `DataType.INDEX_MINUTE_30M` 分支，调用 `pro.idx_mins(ts_code, freq="30min", start_date, end_date)`；`UnifiedDataDownloadCore` 对该类型传入日内时间窗口，避免漏掉结束交易日。
  - `UnifiedDataDownloadCore` 复用 symbol-based 保存路径，新增 `trade_time` 规范化、按 `(ts_code, trade_time)` 去重、按时间升序落盘。
  - metadata 归入 `symbol_based`，写入 `latest_trade_time`、`bars_per_day_min`、`bars_per_day_median`、`time_grid_version`。
  - metadata 统计改为读取最终落盘文件，避免增量合并后只统计本次新数据。
- 保留边界：
  - 未启动 4 指数批量下载或 3 年回填。
  - 未新增下载器、Tushare client、scheduler、UI 专属链路。
  - 未接入消费者、MarketEnv active model、交易计划、资金、订单、仓位、模型 latest/history/manifest。
- 验证：
  - Docker/app：`pro.idx_mins` 最小 no-bulk 探测 passed。
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：handler/core/metadata/config/DataType 契约 pytest 55 passed。
  - `git diff --check` passed。

### 批次 3：状态与 UI 可见性

- 状态：已完成（2026-05-23）。
- 修改：
  - `zservices/data/unified_data_status_service.py`
  - `zservices/data/data_download_web_service.py`
  - `tests/unit/zservices/data/test_unified_data_status_service_index_minute_30m.py`
- 目标：
  - 让统一数据状态能看到 `index_minute_30m`。
  - 不新增 UI 专属下载链路。
- 本批完成内容：
  - `UnifiedDataStatusService.get_metadata_status_summary()` 增加 unified metadata 只读状态摘要，默认覆盖 `INDEX_MINUTE_30M`。
  - 摘要只读取既有 metadata，包含 `available`、`missing_reason`、`file_count`、`latest_date`。
  - 对 `INDEX_MINUTE_30M` 额外汇总 `latest_trade_time`、`bars_per_day_min`、`bars_per_day_median`、`time_grid_version`。
  - `DataDownloadWebService.get_metadata_status_summary()` 只做薄封装，供页面层读取，不触发下载。
- 保留边界：
  - 未修改 UI 下载选项。
  - 当时未把 `INDEX_MINUTE_30M` 加入 `DAILY_UPDATE_DATA_TYPES`；批次 9 已升级为纳入既有每日自动更新，仍不加入 `D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES` 或 `D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES`。
  - 未接入 scheduler、MarketEnv active model、交易计划、资金、订单、仓位、模型 latest/history/manifest。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：状态服务 / Web 服务 / 下载集合契约 pytest passed。
  - `git diff --check` passed。

### 批次 4：只读风险事实

- 状态：已完成（2026-05-23）。
- 修改：
  - `zservices/market_env/market_index_risk_facts_service.py`
  - `tests/unit/zservices/market_env/test_market_index_risk_facts_service.py`
- 目标：
  - 读取 4 指数 30 分钟文件。
  - 生成 facts-only 风险事实。
  - 缺失时显式 `skipped/missing`，不得兜底成 0。
- 本批完成内容：
  - 复用现有 `market_index_risk_facts_service.py`，新增 `index_minute_30m_read` 只读分支。
  - 固定读取 `trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv`，覆盖 `000300.SH / 000905.SH / 000852.SH / 399006.SZ`。
  - 对最近一个 as-of 前交易日分钟线生成 `late_session_return_30m`、`afternoon_return_30m`、`intraday_max_drawdown_30m`、`close_location_30m`。
  - 文件缺失或分钟 bar 不足时返回 `degraded/skipped/missing`，不填 0，不影响整体日线风险 facts。
  - 新增测试覆盖分钟线 ready 与 missing/degraded 两种情况。
- 保留边界：
  - `index_minute_30m_read` 不参与 `risk_floor_read`、`multi_index_read`、PositionSizing cap、订单、仓位或正式交易行为。
  - 未写 latest/history/manifest。
  - 未接 scheduler、MarketEnv active model、交易计划、资金、订单、仓位、RL observation/reward/action/training label。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：market_index_risk_facts 相关 pytest passed。
  - `git diff --check` passed。

### 批次 5：验证报告

- 状态：已完成（2026-05-23）。
- 修改：
  - `zservices/market_env/validation_report_service.py`
  - `tests/unit/zservices/market_env/test_validation_report_service.py`
- 目标：
  - 在只读报告中展示增量解释。
  - 不进入 active model profile。
  - 输出 `12.1` 定义的最小评估指标。
- 本批完成内容：
  - 复用批次 4 的 `build_market_index_risk_facts()` 输出，在 MarketEnv validation report 中新增 `index_minute_30m_validation_read`。
  - 报告展示 4 指数最近可用 30 分钟 session facts，并在 summary 写入 `index_minute_30m_validation_status / ready_count / required_count`。
  - 明确最小评估指标定义：
    - `late_session_return_30m_precision_recall`
    - `cyb_vs_hs300_late_return_spread_hit_rate`
    - `intraday_max_drawdown_30m_next_day_drawdown_delta`
    - `close_location_30m_low_close_risk_layering`
  - 测试确认该读板不改变 `feature_contract`，不成为 active model feature。
- 保留边界：
  - 未修改 `validation_report_multi_index_axis.py`，避免扩大机械迁出模块风险。
  - 未接入 MarketEnv active profile、训练、RL observation、交易计划、资金、订单、仓位、Team Gate、PositionSizing。
  - 本批只定义最小评估口径和展示最新事实，不宣称已有增量解释力结论。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：validation report 相关 pytest passed。
  - `git diff --check` passed。

### 批次 6：回填计划与 dry-run 质量检查

- 状态：已完成（2026-05-23）。
- 修改：
  - `tools/checks/check_index_minute_30m_backfill_plan.py`
  - `tests/tools/test_check_index_minute_30m_backfill_plan.py`
- 目标：
  - 在真实 3 年回填前，先生成固定 4 指数的只读回填计划。
  - 检查当前 raw CSV 与 metadata 覆盖状态。
  - 按 Tushare 单次 8000 行约束拆分请求区间。
  - 不触发下载、不写长期产物、不新增第二套下载链路。
- 本批完成内容：
  - 新增 `check_index_minute_30m_backfill_plan.py`，默认读取 `INDEX_MINUTE_30M_SYMBOLS` 固定 4 指数。
  - 复用 `DataType.INDEX_MINUTE_30M` 与 `unified_storage_layout` 的统一 raw 路径和文件后缀。
  - 输出 JSON 到 stdout，包含 `ready_count / required_count / fixed_symbols / planned_segments / coverage / metadata`。
  - 对已有 CSV 统计 `row_count / trade_time_min / trade_time_max / duplicate_trade_time_rows / invalid_trade_time_rows`。
  - 对未就绪指数生成三年窗口分段计划，单段估算行数不超过 8000。
  - 新增测试覆盖固定 4 指数、分段行数上限、已有 CSV+metadata 识别、CLI JSON 输出。
- 保留边界：
  - 未调用 Tushare。
  - 未触发统一下载服务。
  - 未新增 scheduler、UI 下载按钮、正式回填执行脚本或长期产物。
  - 未接入 MarketEnv active model、交易计划、资金、订单、仓位、Team Gate、PositionSizing、RL observation/reward/action/training label、模型 latest/history/manifest。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：工具测试 pytest 4 passed。
  - `git diff --check` passed。

### 批次 7：真实回填与结束交易日补齐

- 状态：已完成（2026-05-23）。
- 修改：
  - `zservices/data/core/unified_download_core.py`
  - `tests/zservices/data/test_unified_download_core_index_minute_30m.py`
  - `tests/unit/test_tushare_download_handler_index_minute_30m.py`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `fix-zhishu-1.md`
  - `trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv`
  - `trad_data/unified/metadata/index_minute_30m.meta.json`
- 目标：
  - 按 dry-run 计划补齐固定 4 指数近 3 年 30 分钟历史数据。
  - 确保回填覆盖到最新已结束交易日，而不是停在前一交易日。
  - 保持统一下载链路、统一 raw 路径、统一 metadata，不新增第二套下载器或 scheduler。
- 本批完成内容：
  - 先按 dry-run 计划执行 `2023-05-23` 到 `2026-05-22` 的 4 指数回填。
  - 复核发现 Tushare `idx_mins` 使用日级 `YYYYMMDD` 参数会漏掉结束交易日 `2026-05-22`。
  - 通过真实 no-write 探测确认：`YYYY-MM-DD 09:00:00` 到 `YYYY-MM-DD 16:00:00` 可返回结束交易日 9 根 30 分钟 bar。
  - 修正 `UnifiedDataDownloadCore`：仅 `INDEX_MINUTE_30M` 使用日内时间窗口请求，其他数据类型仍保持原 `YYYYMMDD`。
  - 补跑 `2026-05-22` 小窗口，4 指数各补 9 根。
  - 文档同步为当前实现：
    - `time_grid_version=cn_a_share_index_30m_v1`。
    - `INDEX_MINUTE_30M` 请求时间窗口为 `YYYY-MM-DD 09:00:00` 到 `YYYY-MM-DD 16:00:00`。
- 回填结果：
  - `000300.SH`：6498 行，`2023-05-23 09:30:00` 到 `2026-05-22 15:00:00`。
  - `000905.SH`：6498 行，`2023-05-23 09:30:00` 到 `2026-05-22 15:00:00`。
  - `000852.SH`：6498 行，`2023-05-23 09:30:00` 到 `2026-05-22 15:00:00`。
  - `399006.SZ`：6498 行，`2023-05-23 09:30:00` 到 `2026-05-22 15:00:00`。
  - metadata 均为 `start_date=20230523`、`end_date=20260522`、`latest_trade_time=2026-05-22 15:00:00`、`bars_per_day_min=9`、`bars_per_day_median=9.0`。
  - dry-run 复核：`ready_count=4 / required_count=4`。
- 保留边界：
  - 当时未加入 `DAILY_UPDATE_DATA_TYPES`；批次 9 已升级为纳入既有每日自动更新。
  - 未新增 scheduler、UI 下载按钮或第二套下载链路。
  - 未接入 MarketEnv active model、交易计划、资金、订单、仓位、Team Gate、PositionSizing、RL observation/reward/action/training label、模型 latest/history/manifest。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：相关下载核心 / handler / dry-run pytest 8 passed。
  - Docker/app：扩展相关测试 pytest 11 passed。
  - Docker/app：回填后 dry-run ready_count=4。
  - Docker/app：CSV 质量检查 4 文件均为 invalid_ts=0、duplicate(ts_code, trade_time)=0。
  - `git diff --check` passed，仅既有 CRLF warning。

## 14. 正式模型接入前置条件

- 只有满足以下条件，才允许讨论进入正式 MarketEnv 模型：
  - 30 分钟数据至少 3 年稳定可用；
  - 4 指数覆盖稳定；
  - validation report 证明增量有效；
  - 明确 feature profile 版本；
  - 明确模型学什么、谁生产、谁消费、失败怎么回退；
  - latest/history/manifest 版本契约已设计；
  - 离线对照通过；
  - 人工确认。
- 在此之前，所有分钟指数能力只能作为只读事实和 shadow 验证。

## 15. 新人实施注意事项

- 先读：
  - `DESIGN.md`
  - `AGENTS.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 本文档
- 严禁：
  - 新建平行下载器；
  - 在消费者里直接请求 Tushare；
  - 动正式交易计划行为；
  - 修改 scheduler 主循环；
  - 修改资金、订单、仓位；
  - 修改模型 latest/history/manifest；
  - 将缺失数据填 0 后当正常样本；
  - 为了测试通过扭曲生产语义。
- 每批必须：
  - 先做反脑裂检索；
  - 每批只改 1-3 个文件；
  - Docker/app 验证；
  - 记录本批做了什么、是否仍只读、是否影响正式消费者。

## 16. 复核结论

- 本方案可以落地，但必须分阶段实施。
- 最大风险不是下载本身，而是过早让分钟特征进入正式模型或交易计划。
- 最小可落地闭环是：
  - 先注册 `INDEX_MINUTE_30M`；
  - 复用统一下载链路；
  - 下载 4 指数 30 分钟数据；
  - 只进入风险事实和验证报告；
  - 观察是否有增量解释。
- 若任何实现步骤需要新增第二套下载、绕过统一数据服务、或直接改正式消费者，应暂停并重新评估。

### 批次 8：现有下载入口复用收口

- 状态：已完成（2026-05-24）。
- 修改：
  - `zservices/data/data_download_web_service_helpers.py`
  - `tests/zservices/data/test_data_download_web_service_symbol_universe_contract.py`
- 目标：
  - 复用现有 `download_single_day()` 作为 `INDEX_MINUTE_30M` 的显式维护入口。
  - 不新增专项下载命令、不新增第二套自动更新链路。
- 本批完成内容：
  - `resolve_symbols_for_data_type()` 增加 `INDEX_MINUTE_30M` 固定 universe，直接返回 `INDEX_MINUTE_30M_SYMBOLS`。
  - 新增测试确认：
    - `INDEX_MINUTE_30M` 的 symbol 解析走固定 4 指数；
    - `download_single_day(data_types=[INDEX_MINUTE_30M])` 可以复用现有统一下载链路。
- 保留边界：
  - 当时不把 `INDEX_MINUTE_30M` 加入 `DAILY_UPDATE_DATA_TYPES`；批次 9 已升级为纳入既有每日自动更新。
  - 不新增 scheduler、UI 专属按钮、专项更新命令或第二套下载器。
  - 不接入正式交易计划、资金、订单、仓位、RL observation/reward/action/training label、模型 latest/history/manifest。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：相关下载入口 / 配置 / 状态 / 核心 / handler pytest 20 passed。
  - Docker/app：`git diff --check` passed，仅既有 CRLF warning。
- 剩余统计：
    - `zservices=365 / zcore=38 / zinfra=45`。

### 批次 9：既有每日更新接入

- 状态：已完成（2026-05-24）。
- 修改：
  - `config/data_download_config.py`
  - `tests/unit/test_data_download_config_d_stage_daily_contract.py`
  - `tests/unit/zservices/data/test_unified_data_status_service_index_minute_30m.py`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `fix-zhishu-1.md`
- 目标：
  - 将数据基础设施与业务有效性验证解耦。
  - 让 `INDEX_MINUTE_30M` 完成历史回填后，进入既有收盘后每日数据更新集合。
  - 不新增 scheduler、专项命令、UI 专属按钮或第二套下载器。
- 本批完成内容：
  - `INDEX_MINUTE_30M` 加入 `DAILY_UPDATE_DATA_TYPES`。
  - 保持固定 4 指数 universe：`000300.SH / 000905.SH / 000852.SH / 399006.SZ`。
  - 仍不加入 `D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES` 或 `D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES`，避免初始化全量入口误解为额外回填链路。
  - 契约与方案明确：自动更新只代表数据补齐，不代表业务有效性通过；业务验证只决定是否进入更强消费者。
- 保留边界：
  - 不新增下载主链。
  - 不修改 scheduler 主循环。
  - 不接入正式交易计划、资金、订单、仓位、Team Gate、RL observation/reward/action/training label、MarketEnv active model serving 或模型 latest/history/manifest。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：相关下载集合 / 状态 / WebService / 核心 / handler pytest 20 passed。
  - Docker/app：`git diff --check` passed，仅既有 CRLF warning。

## 17. 收口说明

- 业务目标：
  - 先把 4 个核心指数的 30 分钟数据稳定下载、回填、定期更新。
  - 再用只读事实去补 MarketEnv 和风险分析的日内结构背景。
  - 是否进入更强消费者，另做业务有效性判断，不和数据基础设施混在一起。
- 关键信息：
  - 数据类型：`DataType.INDEX_MINUTE_30M`
  - 固定指数：`000300.SH / 000905.SH / 000852.SH / 399006.SZ`
  - 状态：近 3 年历史回填已完成，已接入既有每日更新集合
  - 允许消费：`market_index_risk_facts_service`、`validation_report_service`、`validation_report_multi_index_axis`、`daily_facts_runtime` 的 shadow/facts-only 附加路径
  - 禁止消费：正式交易计划、资金、订单、仓位、Team Gate、RL observation/reward/action/training label、MarketEnv active model、模型 latest/history/manifest
- 工作结论：
  - 这条线已经完成“数据基础设施闭环”。
  - 后续只要发现只读消费或状态展示还有缺口，就按现有统一下载链路和既有文档契约继续补，不另起新链路。

## 18. 30 分钟指数数据的能力定位

- 统一定位：
  - 本方案中的 `facts-only / validation / shadow` 统一按“只读证据层”理解。
  - 只读证据层只允许读取、计算、展示、验证，不允许改变正式交易计划、资金、订单、仓位、Team Gate、RL 或模型 latest/history/manifest。
- `market_index_risk_facts_service`：
  - 实现能力：尾盘收益、午后收益、日内最大回撤、收盘位置、多指数日内分化。
  - 业务价值：提供日线看不到的日内风险事实，用于解释“日线没坏但尾盘转弱”“大盘稳定但成长/小盘走弱”等场景。
  - 当前边界：只输出 facts，不参与 `risk_floor_read`、`multi_index_read`、PositionSizing cap、订单、仓位或正式交易行为。
- `validation_report_service`：
  - 实现能力：展示 30 分钟 facts 与日线 baseline 的差异，并定义最小评估指标。
  - 业务价值：判断 30 分钟 facts 是否有增量解释力，避免凭直觉把新数据接入正式模型或交易链路。
  - 当前边界：验证报告只读展示，不改变 active model feature profile。
- `validation_report_multi_index_axis`：
  - 定位：适合后续验证沪深300、中证500、中证1000、创业板之间的日内分化。
  - 当前边界：只能作为验证 / 解释入口，不作为正式交易消费者。
- `daily_facts_runtime`：
  - 定位：只允许未来 shadow / facts-only 候选研究。
  - 当前边界：不得进入 MarketEnv active model、RL observation/reward/action/training label 或模型 latest/history/manifest。
- 收益判断：
  - 当前确定收益是数据可用、风险事实更完整、验证口径更清楚。
  - 正式交易收益仍未证明，必须通过滚动窗口评估与日线 baseline 对照后，才允许讨论更强消费者接入。
