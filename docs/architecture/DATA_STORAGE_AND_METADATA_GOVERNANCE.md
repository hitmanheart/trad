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
  - Docker/Linux 中，经 `_write_symbol_based_file` 的已有 symbol CSV 逐票增量更新必须先读取、合并，再通过既有原子写入器发布；该阶段读取、合并、序列化或替换失败时保留旧文件并向原下载结果报告失败，不得退回以本次短片段覆盖历史。`INDEX_DAILY` 的独立 symbol 合并分支须在原指数清洗完成后遵守同样的原子发布与失败保旧约束，不改变清洗规则。发布成功后才按实际合并文件更新 metadata；回读失败时报告失败，保留已发布的完整 CSV，不以下载短片段更新 metadata，沿原入口幂等重试。此保旧约束不外推宿主 Windows 写入；它不是 CSV/metadata 双文件事务，不表示逐票下载已同步 dual-storage 日期快照，也不授权重写正式历史或改变空响应语义。
  - `cyq_perf` 的日期快照是增量来源；单日与批量 `date snapshot -> symbol store` 转换都必须保持每股每个可解析交易日唯一，日期统一为 `YYYYMMDD`。同日冲突由本次快照覆盖旧行，既有历史重复保留最后一行，不推断缺失值。批量转换仅覆盖该股票在本批实际出现的日期；某日快照缺少该股票不能删除它已有的该日历史，整批缺席的股票不触碰。快速追加仅适用于实际历史日期可解析、无重复且早于新日期的文件；否则走既有合并路径，修复历史重复并同步 metadata。重复转换不得增加行数。该约束作用于数据生产者，不在 CYQ 特征消费者另建去重链；代码验证不等于正式历史文件已修复，历史修复须另行限定范围并确认写入。
  - 龙虎榜与大宗交易的日期快照允许把供应商成功返回的空表发布为有固定表头的 `no_data` 快照。客户端不可用、响应类型无效或非空响应标准化失败时，下载结果为失败。重拉时若收到空表，保留已有记录和 metadata，回报本次刷新失败。T 轨仍按前一开市日读取龙虎榜快照。
  - `cyq_perf.winner_rate` 沿用供应商百分数尺度，`83.11` 表示 `83.11%`；共享 Pandera 契约按有限的 `[0, 100]` 校验，不能套用概率 `[0, 1]`。数据读取、CYQ 四项派生特征和模型观察不因此除以 100、截断或补值；负数、超过 100 或非有限值仍由既有验证入口报告异常。该修正不新增下载或训练硬门禁，不把契约可调用性视为现行训练已经消费该校验。
  - `ths_member` 全量快照只拼接本次逐板块响应，不合并旧版本。原下载生产者须拒绝非 DataFrame 响应；有行响应必须包含非空 `ts_code/con_code`，且 `ts_code` 与本次请求板块一致，任一显式异常应使整次下载失败，不能发布已收集的部分集合或成功 metadata。合法零行表保留现有无成员语义，不用可能陈旧的 `ths_index.count` 要求精确行数。HTTP 200 的结构合法空表或部分行不能单独证明源集合完整；本约束不补造历史完整性，不增加训练硬门禁或重写既有快照。
  - Tushare 1.4.29 的 `DataApi.query` 默认用明文 HTTP 发送认证请求，并将 HTTP 失败折叠为空表。唯一 Dockerfile 在依赖安装后调用 `tools/apply_tushare_http_status_patch.py`，将同一供应商地址改为 HTTPS，并在原 SDK 请求返回后执行 `res.raise_for_status()`。补丁只接受原版、前一版状态码补丁和目标版的固定源码摘要。请求路径、数据字段、证书校验、解码和重试沿用现有 SDK 与调用链。适用范围为镜像内 `TushareLoader` 及直接 `ts.pro_api()` 产生的 `DataApi.query` 调用。隔离验收以真实 SDK 捕获 HTTPS 请求、原下载链失败保留旧 CSV/metadata、恢复后读到产物及合法空结果为准。现场验收另核 `site-packages` 文件摘要及指定交易日的真实供应商响应。回滚使用原镜像。上游发行版提供相同行为并通过验收后，移除构建补丁及对应版本限制。
  - 双存储单日与批量转换的同日覆盖须按可解析交易日比较，不能因输入 `YYYYMMDD`、已有文件 `YYYY-MM-DD` 或时间戳表示不同而累加重复行。沿用各类型既有输出路径和日期格式，窗口外历史与不可解析历史行保留；metadata 从本次实际文件内容生成。两入口交替或重复执行不得增加行数，不自动重写正式历史。
- 元数据
  - 元数据的职责、格式约束、修复边界和重建原则统一收口在本文。
- 可交易性读取缓存
  - `share/utils/tradability_snapshot_loaders.py` 的停牌/涨跌停缓存须同时区分实际文件版本，不能仅按目录和交易日复用；缓存身份和解析须消费同一次读取的字节，避免两次读取间换文件污染缓存。缺失后补齐、同路径修订、替换或删除须在下一次读取反映；返回对象不得允许消费者改写缓存。现有 reader lease 仍负责运行中冻结，文件缓存失效不替代 lease、数据完整性或历史 PIT 证明。沿用原 loader 与 CSV schema，不增加数据源、下载任务或永久诊断脚本；RAW 恢复沿用既有冻结输入版本隔离旧缓存评分。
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
  - 定向重建用 `tools/diagnostics/backfill_unified_metadata_ssot.py --data-types <类型>`，再用 `tools/diagnostics/unified_metadata_recent_consistency_check.py --data-types <相同类型>` 复核。回填会重写所选类型的元数据索引。两个命令的退出码和 stdout 中的 `ok` 表示报告已生成，结果以 `runtime_data/metadata_backfill_last.json` 和 `runtime_data/unified_metadata_recent_consistency_last.json` 的 `per_type` 为准。验收核对目标类型、扫描与成功数、失败数及抽样结果，同时确认复核状态为 `ok`。`tools/dev/rebuild_metadata.py` 已停用，保留路径并提示按相同类型运行上述两个命令。旧命令退出 2，不生成索引或报告。历史行为可从 Git 恢复。

## 3）固定边界

- 不再维护第二套`数据类型解释文档`、`元数据修复总结文档`、`缺口设计长文`。
- 不得把一次性修复报告重新当作当前正式设计入口。
- 数据目录、元数据、缺口检测若未来要变，必须先更新本文与正式契约，再改代码。
- sector 派生缓存必须先加载本次窗口的 member、daily、index、industry/concept moneyflow 帧与同次 calibration，再以实际内容、列/类型/索引和日期窗口构造缓存身份；同路径修数或校准变化不能命中旧结果。一个 provider 已准备的相同窗口保持实例内稳定，新运行创建新 provider；summary 计算与身份使用同一份 calibration。交易计划本地行情与 sector provider 的共享内存缓存只存活于一次 canonical `generate_trading_plan_for_date` 调用，退出（含异常）即释放，直接独立读取不跨调用复用。保留同源持久缓存，不清旧缓存、不改原始数据、特征公式或模型晋级规则；验收覆盖换源、缺失、校准变化、同源复用及调用作用域恢复。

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
- MarketEnv 日级事实的唯一刷新入口在正式 Docker/Linux 运行中必须复用现有 `AtomicFileWriter`，分别原子发布版本 CSV 和 active pointer；序列化或替换失败时保留该文件上一份完整内容，不向消费者暴露截断或半写结果。CSV 先于 pointer 发布，`update_pointer=False` 仍不得写 active pointer。该约束不提供多文件事务、并发写入仲裁、生成 lookback 身份或运行级冻结；固定模型版本不等于事实文件内容不可变。研究验证仅使用隔离目录，不据代码修复重写正式历史；不外推为宿主 Windows 写入验证。
- 指数 per-symbol 生产统一复用现有清洗函数：直接 symbol 写入、单日和批量快照转换均将可解析日期写为 `YYYY-MM-DD`，在完整历史上按交易日保留最后一条有效行；本次有效新行覆盖同日旧行，不同日历史保留。某指数在批次中的缺席或无效行不授予删除该指数同日有效历史的许可。不得保留时间戳与日期字符串混用造成的重复或读取丢行。生成物必须经实际 LocalLoader 和日期范围消费者验收；metadata 条数与起止日期读取实际落盘文件，不统计合并前响应。可选字段按来源保留，不能为补齐字段而推算未知事实。代码修复不自动改写正式历史文件。

### 3.2 数据质量趋势监控决策（2026-07-14）

- 结论：本阶段不新建趋势服务、history 写入、dashboard、告警或硬门禁。现有证据足以说明本地日线覆盖有可复核的历史，但没有显示需要新增一套监控的持续恶化。
- 已核验的历史来源：
  - `runtime_data/local_data_coverage_history/` 有 54 份 facts-only 覆盖审计。相同 `lookback_trading_days=60`、`sample_limit=200` 的 52 份中，27 份有 `insufficient_range`，但 `missing_files=0`、`missing_cols=0`；2026-04 至 2026-06 的近期开窗稳定在 1-3 个历史不足样本，未显示上升。
  - `runtime_data/local_market_data_preflight_history/` 有大量预检记录，但其 symbol universe 与检查窗口不同；最近 26 个 distinct window 没有缺文件、落后或历史不足。该来源不得与 200 样本覆盖审计混合计算趋势。
  - `runtime_data/raw_snapshot_coverage_last.json` 只有 latest，没有可比 history；`trad_data.DataQualityReport` 当前没有可用的 `reports/data_quality` 历史样本。context-hub 的 `data_quality` 仅为资产目录，不保存指标时序。
  - latest 只允许同日刷新或向更新 `end_day` 推进；较旧的历史审计仍返回本次结果，但不得覆盖共享 latest。比较与原子发布在同一跨进程锁内完成，避免并发审计将日期倒退或写出半文件。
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

### `margin_detail` 覆盖与 AI 使用边界（2026-08-28）

- 统一下载链路仍为 `DataType.MARGIN -> Tushare margin_detail -> trad_data/unified/raw/stock/margin/daily/{YYYYMMDD}_margin.csv`，由 `scheduler` 写盘；不新增下载器、目录或调度任务。
- 文件存在只证明接口返回，不证明全市场覆盖。当前实盘抽查显示最新快照可能只含沪/北交易所而缺少深市，因此在进入 AI 或风险规则前必须按日期、交易所和行数做覆盖审计；`raw_snapshot_coverage_audit` 对最近五个交易日逐日记录 `trailing_coverage_status` 与缺失交易所，不能只看 latest 文件。
- AI 数据健康任务发现 margin 缺文件或交易所不完整时，只能通过 scheduler inbox 提交单日重拉请求；请求日期接受 `YYYY-MM-DD` 或 `YYYYMMDD`，scheduler 统一规范为 ISO 后再做交易日判断。下载器对 `margin_detail` 返回的交易所覆盖执行失败关闭：缺少应有的 `SH/SZ`（以及 2021-11-15 起的 `BJ`）时不发布、不覆盖既有文件，并由后续重试重新请求；已有 partial 文件不能被当作已完成。不能把“任务 completed”当作内容完整。
- 日更结果中可重试的 margin 缺口独立提交既有延迟补拉，不因其他数据类型同时失败而遗漏；其他必需类型仍按原定向恢复链处理，不得因 margin 已排队而把日更标为成功。定向 margin 补拉失败且无法取得下一交易日或已达重试上限时，任务必须失败，不以没有安排补拉的状态冒充成功；普通日更继续保持 margin 非阻塞。
- 覆盖不足时事实状态为 `partial` 或 `unknown`，仅供研究提示；不得生成“全市场融资融券”聚合、不得单因子触发加减仓，也不得阻断其他正式日更数据。
- 两融数据已作为现役 LGBM selector 的 `margin_balance_ratio / margin_buy_chg_5d` 特征输入；缺失时保留为 `NaN` 由 LightGBM 处理，因此它仍是日更非阻塞数据，不得因当日尚未发布而阻断 selector 或交易计划。两融不进入 RL observation、正式 Team Gate，也不得单独触发交易或仓位规则。
- selector 训练与 serving 当前均按目标日读取同日两融快照，但供应商数据通常到下一交易日早盘后才稳定可得，存在训练样本与正式运行可获得时点不一致的风险。在完成同口径覆盖审计和 research-only 对照前，不得静默切换到 T-1、移除两融特征或修改正式 registry/latest；后续若证明移除特征不损害两个不重叠 OOS 窗口的排序、费后收益和风险表现，或证明保留特征有明确增量价值，再按模型治理流程提交正式口径变更。
- `scheduler_iofast` 读取的是冻结快照卷；实时下载和最新覆盖检查必须使用 `scheduler`/`app`，完成后按既有流程刷新 `trad_data_unified_snapshot` 再供长跑读取。
- 快照仅由既有 `ensure_snapshot_ready -> refresh_unified_snapshot` 写入，reader lease期间不得清空。开始删除或复制内容前须先使旧 generation marker 失效，复制成功或失败均清除可能从来源复制的 marker，完整覆盖验收后才发布新代次；部分删除/复制失败不得遗留可供 RL 恢复接受的旧 ready 身份。`build_snapshot_status` 仍诊断数据覆盖。按需刷新在直接复用、等锁和取得锁后准备复制时，均以有效 ready marker 覆盖本次截止日为复用条件。覆盖不足或标记无效时沿原刷新链恢复，无刷新模式返回 stale。新代次记录复制后股票日线、指数日线及日历共同支持的最晚日期，刷新回执保留本次请求截止日。宿主修订同日内容或补齐历史文件后，显式刷新才能将更改复制到冻结卷。普通日期 ready 只代表日期覆盖。显式刷新锁繁忙时返回 refresh_lock_busy，CLI 只有本次复制成功并发布新代次才返回成功。旧 sidecar receipt 必须拒绝跨代次恢复。复用现有锁、marker、receipt 和消费者，不新增文件摘要门或逐自然日数据要求。

### 市场广度与板块资金覆盖边界（2026-08-29）

- `raw_snapshot_coverage` 的三年窗口用于数据资产统计，不是统一训练窗口。`rl_raw_env_facts_readiness` 必须读取四席当前训练配方的最大 `window_days`（当前 80 日历日），只用该消费者窗口内的缺口决定 candidate research readiness。
- 市场广度是由同日 `stock_daily` 和既有板块事实确定性生成的 facts-only 派生数据；原始数据完整时允许复用 `tools/diagnostics/backfill_market_breadth_daily_history.py` 补真实缺日，禁止用 latest 前向填充历史。历史回填只能前进或同日刷新 `market_breadth_daily_last.json`，不得因补旧区间而回退 latest 指针。
- `moneyflow_ind_ths / moneyflow_cnt_ths` 当前上游可验证历史从 `2024-09-10` 开始；更早日期以及已确认上游返回空结果的日期只能记录为历史限制，不得伪造文件或让其永久阻断当前窗口。
- 当前交易日和当前 RL 研究窗口内的数据缺口仍必须 fail-closed 或修复后再消费；窗口外历史限制不得升级成正式 serving、交易计划、订单或仓位门禁。
- AI 数据检查只能在 `daily_workflow` 完成后运行，优先只读审计；发现可修缺口时必须调用既有统一下载/市场广度回填入口，禁止新增下载器或与 `scheduler` 并发写同一日期。上游无数据、超出真实消费者窗口或已达有限重试上限时停止重试并保留事实状态。融资融券按供应商通常滞后一交易日发布；检查截止日为当前本地交易日，或尚未到其下一交易日 `08:45` 发布窗口时，健康检查把该截止日记录为 `deferred_current_day`，不提交该日补拉。原日更遇到空返回或交易所覆盖不完整时，由显式 margin retry request 负责不早于下一交易日 `08:45` 首次补拉，必要时不早于 `09:45` 跟进；实际排队时间还遵守既有最小延迟，不靠下载器把请求日替换成前日。健康检查实际提交其他历史缺口请求时仍复用同一发布时间计算与 `not_before`，发布时间已过则可立即提交。当前实现入口为 `tools/run_ai_data_health_check.py`，主机转发为 `tools/windows/run_ai_data_health_host.ps1`。健康 request 的 `accepted` receipt 只代表 scheduler 已接收，不代表下载任务完成；只有任务终态才停止同一缺口的提交，真实失败最多使用 `retry2`/`retry3` 两个新 request identity，避免“已接收即永久阻塞”和无限重复提交。`--dry-run` 仅返回内存审计与拟议补缺，不更新覆盖率 last/history 或 AI automation receipt；只有正式调度运行才可写入运行态事实。
- 当前已注册 Codex 工作日 21:00 的 `trad 每日数据健康检查与有限补缺` 自动任务（Windows 名称：`trad-ai-data-health-daily`，晚于 17:30 `daily_workflow`）；21:00 是在晚间计划链通常完成后进行检查的协调点，不代表外部供应商在 17:30 已经提供全部数据。任务先确认日更结束，再按数据类型自身频率检查全部仍在管理中的数据：每日类型检查最新交易日和近期窗口，月度/global_versioned 类型检查版本新鲜度，季度类型按报告期和披露截止日检查，symbol 派生/按需类型检查 metadata 与实际文件，不把低频或按需数据误判成“缺少每日快照”。发现当前窗口内、上游可提供且既有统一链路可修复的缺口时，才调用既有补缺入口并复验。该任务是 facts-only 运维编排，不替代 scheduler，不直接接入交易或模型裁决。
- 必需快照历史补缺由健康任务通过原 data_download 收件箱提交。scheduler 以固定截止日复审缺项，在限定天数内沿原数据生产入口补缺、转换并复审。已收件不代表完成。 补缺计划在供应商请求和逐股写入前持久化到原任务历史。逐股派生失败时补缺回执为 partial。近五个开市日内发现必需快照缺项时才提交新请求。更早缺项保留在审计中，健康回执维持 partial。最近五个开市日内复核原请求，允许至多三次尝试，续跑范围限于原计划，复用已有同日快照。每项快照及适用的逐股派生完成后，将剩余计划写回原任务历史。 调度器重启时，若已收件的必需快照补缺任务仍未开始，则将原任务关闭为中断失败，健康任务按原身份和次数限制重试。续跑未完成时健康回执保留 partial。经复审的较旧窗口结果保存在对应任务历史，最新补缺回执仅接受同日或更新窗口的原子替换。
- `ai_trading/runtime/automation/data_health_last.json` 记录健康任务状态、检查截止日和补缺请求。正式交易、A 计划和 RL 训练各自使用其既有输入与就绪检查。需要核对数据覆盖时，消费者读取 `runtime_data/raw_snapshot_coverage_last.json` 的日期及 `missing_required_total`。需要核对补缺结果时，读取 `runtime_data/required_open_day_snapshot_gap_repair_last.json` 并匹配实际窗口日期。健康检查在无需补缺时可只更新覆盖审计，补缺回执保留原生产者、日期和时间。融资融券延后状态见 `deferred_current_day`，季度数据覆盖和补缺终态见 `period_based` 与 `period_repair`。必需快照补缺先完成覆盖率复审，再将同一结果返回调用方并写入回执。复审失败时返回 `failed`，保留上一份已核验的补缺回执及其原日期。
  - 健康任务无法取得必需快照覆盖审计时，运行回执为 `failed`，命令返回非零。必需快照补缺尚未完成、重试被拒或用尽，或必需快照覆盖仍有缺项时，健康回执为 `partial`。当天采集继续使用原同日就绪判定。日更工作流先采集业务日数据，只在本次采集中修复同日必需快照。历史缺口仍由原覆盖审计报告，并由独立有界补缺任务续跑。
  - 健康任务在覆盖审计后、执行必需快照补缺前复核正式下载状态。已有活动任务或状态不可读时暂缓补缺，并在运行回执中区分原因。
- `team_account_exposure_last.json` 与 `team_seat_budget_last.json` 的更新必须在各自快照根的跨进程锁内完成“读取 last → 日期比较 → 原子写 last/history”；锁只保护写入顺序，不改变快照字段或历史覆盖语义。拿不到锁时必须显式失败并由既有任务重试，禁止跳过比较后写入，也禁止把 `.lock` 文件当作业务事实。该护栏覆盖 scheduler 线程池、启动补跑和显式研究调用在同一输出根上的并发，研究根仍必须与正式根隔离。
- 当前另注册每周六 03:00 的 `trad 周度数据完整性检查与有限补缺` 本地项目自动任务（Windows 名称：`trad-ai-data-health-weekly`）；它复用同一套审计和统一下载入口检查上一周实际交易日，补齐周内可修缺口并复验。若 scheduler、周训或其他下载仍在写入，任务必须 deferred，不得并发写。每日与周度任务均不得下载已退役的 `index_minute_30m`；`news / policy` 按 AI 研究 request 的外部事实口径留痕，不伪装成统一 Tushare 日更文件；`fina_indicator` 的 PIT 与 quarterly 必须分开解释，混合 metadata 提示不得直接触发覆盖下载。
- 健康任务发现 `fina_indicator` 报告期文件为 `missing/empty/partial` 时，只通过确定性 request_id 提交 `quarterly_repair`，由 scheduler/core 执行覆盖率校验和原子替换；已接收或在途的请求不重复投递，成功或不可重试终态跳过，真实失败沿用上述 `retry2/retry3` 有限重试。这样“检查所有存储语义”与“仅对已有安全入口补缺”保持一致。
- `moneyflow_ind_ths / moneyflow_cnt_ths` 当日首次返回空表时，统一下载器允许复用既有短时有限重试；重试耗尽仍为空即按 `provider_no_data` 留痕，AI 不得无限重试已确认无数据的历史日。
- `daily_workflow` 的市场广度派生不得依赖 MarketEnv active/bound facts 刷新成功；两者可在同一任务留痕，但 MarketEnv 失败时仍应独立尝试生成目标交易日广度。生成结果必须校验 `source_trade_date` 与请求目标日一致，回落到旧日不得冒充目标日已补齐。
- D1 训练前预检必须消费本次 run 的真实 market calendar，逐日核对启用的 date-based observation sources；训练窗中间缺日必须 fail-closed，三年窗口外缺口只保留为历史资产限制。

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
