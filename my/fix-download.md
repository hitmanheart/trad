# fix-download.md（已归档）

- 归档日期：2026-01-13
- 状态：已归档（历史记录，不作为当前 runbook / 主入口）
- 当前推荐入口（以代码与落盘事实为准）：
  - 下载主入口（Web）：`zservices/data/data_download_web_service.py`
  - 下载完整性检测说明（长期维护）：`docs/fixes/fix-download-integrity-checks.md`
- 备注：本文记录了 2026-01-03 前后的现场排查/决策与当时的实现细节；后续代码演进可能已改变部分结论。若本文与代码冲突，以代码为准。

---

## 历史元信息（保留）

- 生成日期：2026-01-03（历史）
- 当时状态：进行中（历史记录，仅供追溯）
- 约束优先级（历史记录）：`DESIGN.md` ＞ 用户当前指令 ＞ 代码现状（冲突时暂停并记录）

---

## 结论小结（先结论）

- 本次治理目标是：**恢复“数据管理页→初始数据下载”可控性**，并在不破坏既有落盘事实（目录/格式/命名）的前提下，形成一套可扩展的下载与存储策略。
- 策略核心：**日期快照（date snapshot）是事实源（SSOT）；symbol 文件是派生物（consumer-friendly），由日期快照回放/增量更新生成**；严禁反向用 symbol 文件推导/覆盖日期快照。
- 实施节奏：**先方案A（止血：UI 可选类型+日期范围，直接下载覆盖）→再方案B（收敛：统一入口/路径SSOT/长期治理）**。
- 覆盖/合并口径：**日期版本文件=覆盖写入（force=true）；symbol 文件=增量合并去重（同日期以新数据覆盖旧记录，但不能丢历史日期）**。
- 范围确认：**不纳入 `NEWS/POLICY`**；本次仅治理“可交易相关的结构化行情/资金/指数/基础信息”等数据下载闭环。
- 数据类型治理重点：`hsgt_flow` 对应数据已停服（Tushare 不再提供）；本次按用户确认 **彻底下线（删除默认链路 + 清理验证规则/处理器/映射 + 更新文档）**，避免拖垮 `FUND_DATA` 全流程。

---

## 现场验证记录（2026-01-03）

- UI 侧“0.16 年初始化下载”（约 40 个交易日）观测结果（以落盘事实为准）：
  - ✅ `trad_data/test_unified/raw/**` 下生成了 40 个交易日的 date 快照文件：
    - `stock/stock_daily/daily/*_stock_daily.csv`：40 个
    - `stock/fundamental/daily/*_fundamental.csv`：40 个
    - `stock/share_capital/daily/*_share_capital.csv`：40 个（来自 daily_basic 快照派生）
    - `fund/flow/fund_flow_*.csv`：40 个（原始 moneyflow 口径）
    - `fund/moneyflow/*_moneyflow.csv`：40 个（增强口径：small/medium/large/xlarge）
    - `dragon_tiger/*_dragon_tiger.csv`：40 个
    - `fund/institutional_flow/daily/*_institutional_flow.csv`：40 个
    - `index/daily/{ts_code}_daily.csv`：6 个指数 symbol 文件（按 symbol 存储）
  - ❌ 未生成 symbol 派生目录（例如 `stock/stock_daily/symbol/`、`fund/moneyflow/{symbol}_moneyflow.csv`），根因见“已修复问题清单”。
  - ❌ `index/daily/{date}_index_daily.csv` 未生成（原因：Tushare `index_daily` 需要 `ts_code`，不能仅凭 `trade_date` 直接批量拉取；已修复）。

- download_status 状态库落点（用于 UI 展示/缺口提示，不影响真实数据 SSOT）：
  - 旧 UI 进程未重启时，仍可能写入 `runtime_data/test/download_status.db`（测试隔离路径）。
  - 重启 UI 后应写入 `runtime_data/download_status.db`。

### 已修复问题清单（必须满足“可用+不脑裂”）

- ✅ 修复 UI 误判 testing 环境导致落盘到 `test_unified/`：`config/path_manager.py`
  - 修复点：不再用 `sys.modules` 是否存在 `unittest/pytest` 作为 testing 判断（UI 导入链路会带入 `unittest.mock`）。
  - 注意：此修复需要重启 Streamlit 容器/进程才能生效。
- ✅ 修复 DataUpdateScheduler 在 UI 启动时报错：
  - `zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py`：清理缩进错误/重复 handler 残留。
  - `zservices/jobs/data_update_scheduler/scheduler_settings_service.py`：修复 `get_runtime_dir("file.json")` 误用导致 `FileExistsError`。
  - `web_ui.py`：修复错误调用 `start_scheduler()`（不存在），改为调用 `initialize()` 启动 APScheduler + 队列监控线程。
  - `zservices/jobs/data_update_scheduler/__init__.py` + `zui/pages/data_management_page_modules/simplified_download_tab.py`：
    - 新增/使用 `ensure_data_update_scheduler_started()`（短等待→兜底自启动），避免用户点击按钮时后台服务未就绪导致“无法提交后台任务”。
    - UI 可在 session_state 丢失时，从调度器内存任务列表弱恢复最近一次初始下载任务，便于返回页面继续看进度。
  - `zui/pages/data_management_page_modules/simplified_download_tab.py`：
    - 数据下载 sheet 新增“初始下载任务状态（后台）+ 完成态摘要（download_status.db）”展示，页面刷新后仍可判断是否已完成。
    - 兜底：若调度器任务历史不可用，则用 download_status.db 最近 30 分钟窗口汇总展示最近一次批量写入完成态。
- ✅ 删除数据管理页顶部 legacy quick actions 三按钮（仅保留 sheet 内入口）：
  - 删除原因：这三按钮与 “📥 数据下载” sheet 内入口功能重叠，且属于旧链路入口，易造成调研误导与行为分叉（脑裂风险）。
  - 影响：页面只保留 tabs + sheet；不再提供顶部“下载统一数据 / 下载股票数据 / 刷新缓存”。
  - 兼容性：相关内部方法仍保留（后续如要进一步删除，需要连同引用点与测试一起闭环）。
- ✅ 修复 Streamlit “配置页”表格 ArrowTypeError：`zui/pages/data_management_page_modules/config_tab_renderer.py`
  - 修复点：展示前将 `value` 列统一转为字符串（Path/int 混合类型会触发 Arrow 序列化异常）。
- ✅ 修复 `index_daily` 的 date snapshot：`zservices/data/extensions/tushare_download_handler.py`
  - 修复点：按 `DEFAULT_INDEX_SYMBOLS` 逐个 `ts_code` 拉取并拼接，生成 `index/daily/{date}_index_daily.csv`。
- ✅ 修复“初始下载后处理(symbol 派生)找不到日期快照”的根因：`zservices/data/core/unified_download_core.py`
  - 修复点：`_list_snapshot_trade_dates` 的正则写法纠正；此前无法匹配文件名，导致永远返回空列表 → symbol 派生永远不执行。
  - 并优化：`convert_date_snapshots_to_symbol_store` 按日期分批聚合再按 symbol 合并，减少重复读写。

---

## 工作背景（为什么要做）

- 现象（用户反馈）
  - 数据管理页点击“初始数据下载”后：
    - UI 看不到“数据类型选择”（以前有）。
    - 下载方法/落盘行为疑似被改乱，导致数据下载不可控。
  - 错误目录反复出现：`trad_data/unified/unified`（double-unified）曾多次出现并治理。
- 风险
  - 任何“新目录/新格式/新命名”的下载实现都会破坏下游业务消费与历史数据一致性，属于高风险脑裂。
  - 测试/工具链路写入生产目录会导致“目录复活/污染”，属于治理红线。

---

## 业务目标（目标可验证）

- UI 目标
  - 数据管理页能明确展示：可下载的数据类型集合、默认勾选策略、起止时间范围。
  - 用户选择 `数据类型 + 日期范围` 后，按选择执行下载，并在 UI 显示逐类型成功/失败原因。
- 下载目标（核心）
  - “初始数据下载”路径默认不做复杂缺口计算：**直接按交易日序列下载并覆盖日期快照**。
  - 对“需要双存储”的类型，在**整个日期范围下载完成后**统一执行：日期快照 → symbol 增量更新（不丢历史）。
- 日常闭环一致性：后续“每日工作流”应复用同一下载流程（与按钮一致），不引入第二套隐藏下载路径。
- 存储目标（不可破坏）
  - 绝不改变现有：目录结构、文件命名、CSV 字段/格式（除非代码已经在写错目录，修复为“回到既有事实”）。

---

## 工作阶段（当前处于哪一步）

- 阶段0（已完成）：路径治理/防复活（测试数据隔离 + fail-fast）
  - 目标：避免测试/工具链路污染生产数据目录并复活 `unified/unified`。
  - 结果：已清理两处历史残留目录，并引入测试数据隔离与错误 env 的 fail-fast（详见相关改动与回归测试）。
- 阶段1（进行中，方案A）：UI 与下载“止血回归”
  - 恢复 UI 数据类型选择。
  - 默认勾选采用“保守默认”（基于历史成功与现有落盘证据），但允许用户手动勾选。
  - 下载执行：按交易日范围逐日下载日期快照（覆盖），范围完成后统一增量更新 symbol。
- 阶段2（待推进，方案B）：收敛到长期最优
  - 收敛路径构造到 SSOT（减少硬编码目录拼接）。
  - 统一“下载核心入口”与“后处理（symbol 回放/增量）”的可观测性与可测试性。

---

## 调研结果（关键事实与证据路径）

### 1）当前 UI 状态

- 当前数据管理页使用：`zui/pages/data_management_page_modules/simplified_download_tab.py`
  - 仅提供年数 slider 与按钮，**没有 data_type 多选控件**。
- 历史文档引用的：`zui/pages/data_management_page_modules/download_tab_renderer.py` 在仓库中不存在（导致 UI 功能回归）。

### 2）当前“初始下载”默认数据类型不是 11 种

- 当前默认集合来自：`config/data_download_config.py`
  - `DAILY_UPDATE_DATA_TYPES`：7 种
  - `MONTHLY_UPDATE_DATA_TYPES`：2 种
  - `QUARTERLY_UPDATE_DATA_TYPES`：1 种
  - 合计：**10 种**（这解释了“不是 11 种”的历史记忆差异）。
- `trading_calendar` 是单独 SSOT 文件（依赖/特殊类型），不在上述 10 种里。
- ✅ 用户确认：本次不纳入 `NEWS/POLICY`（当前默认集合也未包含这两类）。

### 3）存储现状（以落盘事实为准）

- 约束：**以现有落盘事实为准**，本次治理不引入新目录/新命名；仅在确认“当前实现写错目录/命名”时回退到既有事实。
- 已观测到的目录/命名事实（重点：与“日期快照 → symbol 派生”双存储对齐）：
  - 股票日频（双存储并存，且消费侧本地优先读取 `stock_daily/symbol`）
    - 日期快照（SSOT 候选）：`trad_data/unified/raw/stock/stock_daily/daily/<YYYYMMDD>_stock_daily.csv`
    - symbol 派生（consumer-friendly）：`trad_data/unified/raw/stock/stock_daily/symbol/<TS_CODE>_stock_daily.csv`
    - 历史兼容口径（仍存在）：`trad_data/unified/raw/stock/daily/<TS_CODE>_daily.csv`
  - 股票基本面（双存储已存在）
    - 日期快照（SSOT 候选）：`trad_data/unified/raw/stock/fundamental/daily/<YYYYMMDD>_fundamental.csv`
    - symbol 派生：`trad_data/unified/raw/stock/fundamental/<TS_CODE>_fundamental.csv`
  - 指数日频（双口径并存）
    - 日期快照：`trad_data/unified/raw/index/daily/<YYYYMMDD>_index_daily.csv`
    - 指数 symbol 文件：`trad_data/unified/raw/index/daily/<INDEX_CODE>_daily.csv`（例如 `000300.SH_daily.csv`）
  - 资金/资金流
    - 港股通资金汇总（date_based）：`trad_data/unified/raw/fund/flow/fund_flow_<YYYYMMDD>.csv`
      - 说明：该类型在配置中对应 `moneyflow`（Tushare moneyflow），落盘命名以 `fund_flow_<date>.csv` 为准（不引入新命名口径）。
    - 个股资金流（date snapshot 已存在）：`trad_data/unified/raw/fund/moneyflow/<YYYYMMDD>_moneyflow.csv`
      - 说明：该目录当前是“按日快照文件”为主；如业务确需 consumer-friendly 的 per-symbol 文件，将基于日期快照派生出 `trad_data/unified/raw/fund/moneyflow/<TS_CODE>_moneyflow.csv`（增量合并，不丢历史）。
  - 龙虎榜（存在两套目录形态，需谨慎）
    - 日期快照（SSOT 候选）：`trad_data/unified/raw/dragon_tiger/<YYYYMMDD>_dragon_tiger.csv`
    - 另见（疑似历史/兼容/实验口径）：`trad_data/unified/raw/fund/dragon_tiger_list/daily/<CODE>.csv`
  - 机构资金流（目录形态符合双存储）
    - 日期快照：`trad_data/unified/raw/fund/institutional_flow/daily/<YYYYMMDD>_institutional_flow.csv`
    - symbol 目录：`trad_data/unified/raw/fund/institutional_flow/symbol/`（目录存在）
  - 全局版本类（非双存储）
    - 股票基本信息：`trad_data/unified/raw/stock/basic/stock_basic_<YYYYMMDD>.csv`

### 4）下载核心入口（以现有实现为准，禁止脑裂新入口）

- UI / WEB 服务入口：`zservices/data/data_download_web_service.py`
  - `download_initial_data(years, data_types, progress_callback)`：逐交易日调用 `download_single_day(..., force=True)`。
- 核心下载门面：`zservices/data/download_facade.py` → `zservices/data/unified_download_service.py` → `zservices/data/core/unified_download_core.py`
- Tushare 下载处理器：`zservices/data/extensions/tushare_download_handler.py`
  - 说明：该处理器声称“支持10种数据类型”，但其实现细节必须与 `trad_data/sources/tushare/tushare_loader.py` 的真实下载能力对齐（目前发现部分 data_type 的调用方式存在不一致风险，见下节风险清单）。

### 4.5）当前实现的硬缺陷（必须修，否则方案不可用）

- date_based/global_versioned 类型当前走 `DataDownloadWebService.download_single_day()` 会进入 symbols=None 分支，但实际调用 `UnifiedDownloadCore.download_data()` 仍要求 symbols 参数，导致 FUND/DRAGON_TIGER 等类型无法下载（必须修复签名或提供专用入口）。
- symbol_based 类型当前在 `UnifiedDownloadCore._save_data()` 中是 `to_csv(..., index=False)` 覆盖写入；若按“逐交易日下载”会把多年历史 symbol 文件覆盖成单日数据（必须改为增量合并去重）。
- 部分类型的文件命名与现有落盘事实不一致（例如 fund_flow 的前缀），若不对齐会生成“新文件名”造成脑裂（见风险4）。

### 5）`HSGT_FLOW` 的真实现状（需要治理）

- 历史文档提到 `HSGT_FLOW`（并标注“已停服，按跳过处理”），但当前 `DataType` 枚举中不存在该项。
- 代码仍存在 `hsgt_flow`（注意：这是“资金子类型 key”，不是顶层 DataType）：
  - `trad_data/sources/tushare/fund_data_processors.py`：`FundDataProcessorFactory` 默认支持 `hsgt_flow`。
  - `zservices/validation/validation_service_factory.py`：fund 验证规则包含 `hsgt_flow`。
  - `zservices/data/handlers/fund_data_handler.py` 等：fund_types 映射包含 `hsgt_flow`。
- ✅ 用户确认：`hsgt_flow` 对应数据已停服（Tushare 不再提供），本次治理目标升级为 **彻底下线**：
  - 从所有默认链路移除（下载/验证/完整性检测/UI 展示）。
  - 清理处理器/映射/规则注册，避免“误以为还支持”的暗门。
  - 文档与测试同步更新，确保删除后 fail-fast（导入/引用错误必须被测试捕获）。

---

## 关键风险清单（按严重度排序）

- 🔴 风险1：下载落盘路径漂移/硬编码散落，导致“同一数据类型写入不同目录”或复活错误目录结构。
- 🔴 风险2：symbol 文件写入策略错误（覆盖/裁剪历史）会导致业务消费丢历史数据。
- 🟠 风险3：`hsgt_flow` 等停服子类型仍在默认下载/验证集合中，导致“整体失败”或误报警（本次按“彻底下线”治理）。
- 🟠 风险4：命名口径不一致（例如 `fund_flow_<date>.csv` vs `{trade_date}_flow.csv`）会产生“新文件名”，等价于脑裂落盘。
- 🟠 风险5：测试/工具链路写入生产目录（已阶段0治理，但仍需防回归）。

---

## 策略与决策（实施必须遵守）

### 决策A：方案A→方案B 的阶段推进

- 先恢复可用性（UI+下载可控），再做结构收敛（SSOT/去硬编码）。
- 禁止一次任务跨层重构或新增多模块（遵守 `DESIGN.md`）。

### 决策B：默认勾选集采用“保守默认”

- UI 不再默认“全选所有类型”。
- 默认勾选需基于证据：
  - 近期下载成功记录（SQLite 下载状态）；或
  - 本地已有稳定落盘文件（存在即说明历史可用/有消费者）。
- 用户仍可手动勾选“高风险类型”，但 UI 必须提示风险（例如“最近失败较多/接口可能停服”）。

### 决策C：覆盖/合并口径（强约束）

- 日期快照（date-based / 日期版本文件）：覆盖写入（force=true）。
- symbol 文件：增量合并去重（同日期以新数据覆盖旧行，不丢历史日期）。
- symbol 更新触发时机：**整个日期范围下载完成后**统一回放/增量更新（非逐日）。



### 决策G：share_capital（daily_basic）复用 stock_fundamental 快照派生（强约束）

- 业务目标：share_capital 需要每日更新，但避免重复请求 / 5000+ symbol 高请求。
- 事实口径：本项目里 share_capital 的有效字段集合（股本/市值/估值）与 Tushare daily_basic 高度一致。
- 决策：share_capital 不再单独请求 Tushare API；其 date snapshot 由 stock_fundamental 的 daily_basic 当日快照派生。
- 数据血缘（可审计）：
  - 源（SSOT 源）：trad_data/unified/raw/stock/fundamental/daily/<YYYYMMDD>_fundamental.csv
  - 派生 date snapshot：trad_data/unified/raw/stock/share_capital/daily/<YYYYMMDD>_share_capital.csv
  - 派生 symbol 长文件：trad_data/unified/raw/stock/share_capital/symbol/<TS_CODE>_share_capital.csv
- 字段映射（源 fundamental → 目标 share_capital）：
  - ts_code → symbol
  - trade_date → date（YYYYMMDD）
  - turnover_rate_f → turnover_rate_free
  - pe/pb/ps → pe_ratio/pb_ratio/ps_ratio
  - total_share/float_share/free_share → total_shares/float_shares/free_shares
  - total_mv/circ_mv → total_market_value/float_market_value
- 失败策略（fail-fast）：若同日 stock_fundamental 快照缺失，则 share_capital 派生失败并返回明确错误（禁止静默造假/静默降级）。
- 边界澄清：share_float（解禁事件）不属于 share_capital；不得再写入 share_capital 目录。
### 决策D：`HSGT_FLOW` / `hsgt_flow` 治理

- ✅ 彻底下线：从默认下载/默认验证/默认完整性检测/UI 展示中**移除 `hsgt_flow`**。
- ✅ 行为约束：若仍有旧链路传入/引用 `hsgt_flow`，应 **fail-fast**（明确错误信息：停服且已下线），禁止静默降级。

### 决策E：下载状态（download_status）持久化策略（建议）

- 建议持久化（理由：日常闭环需要“跨重启的下载成功证据”，用于缺口检测与 UI 提示）。
  - 推荐落点：从 `temp/download_status.db` 迁移到 `runtime_data/download_status.db`（通过 `config/path_manager.py` 的 runtime_dir 获取），避免容器重启丢失。
  - 保留策略：仅保留最近 N 天（例如 90 天）下载历史，避免长期膨胀；并提供清理命令/维护入口。
  - 业务意义：download_status 只用于“最近运行态可观测性”（UI 展示/缺口提示/排障证据），不承载真实历史行情 SSOT；超过 90 天的状态记录对日常运维价值显著下降，且可从落盘文件重新计算，因此可安全裁剪以控制体积。

  ### 决策F：并发与限频策略（用户确认：不需要并发）

- 统一策略：**顺序执行**（按交易日 → 按数据类型），不做并发。
- 关键控制：复用现有的 API 频率限制/重试机制（例如 Tushare 480次/分钟限频逻辑），并在 UI 展示“预估请求量/耗时”。
- 对“非 batch 且需逐 symbol”的类型（如 `STOCK_TECHNICAL`）：默认不应与“按日快照”路径混在一起；后续优先考虑改为由 `stock_daily` 派生计算（方案B 优化点），避免每日 5000+ 请求。
---

## 工作项清单（后续实施按此执行）

### W1：UI 恢复数据类型选择（方案A）

- 在 `zui/pages/data_management_page_modules/simplified_download_tab.py` 增加：
  - data_types 多选（显示“允许的数据类型集合”：排除 `NEWS/POLICY`；`trading_calendar` 单独入口）。
  - 日期范围/年数选择（沿用现有 slider 或提供 start/end）。
  - 默认勾选使用“保守默认”算法（见 W2）。

### W2：默认勾选“保守默认”算法（方案A）

- 输入：`DownloadStatusManager` 最近 N 天成功率 + 本地目录存在性（不引入新 DB）。
- 输出：默认勾选的数据类型集合 + UI 风险提示。

### W3：初始下载按日期范围执行（方案A）

- 按交易日序列逐日下载：覆盖日期快照。
- 全范围完成后：对双存储类型执行 symbol 增量更新（合并去重，不丢历史）。

### W4：`hsgt_flow` 治理（方案A）

- 彻底下线：从默认 fund_types/验证规则/默认 UI 选择中移除，并清理处理器/映射/规则注册。
- 删除后要求 fail-fast：任何残留引用必须被测试/健康检查捕获（禁止静默降级）。

### W5：验证（最小闭环→全量）

- 最小闭环（必需）：UI 选择→下载→落盘路径核对→抽样读取验证（symbol 历史不丢）。
- 容器内验证（建议）：按 `Agents.md` 的质量闸门与必要的 pytest 子集执行。

---

## 附：已完成的治理记录（与本议题相关）

- `trad_data/unified/unified`（double-unified）目录复活治理：已做测试数据隔离与 fail-fast（避免测试/工具污染生产目录），并已清理历史残留目录。

## 补充说明（2026-01-02）

### 1）资金数据：fund_flow 与 moneyflow 的关系与消费者优先级
- `fund/flow/fund_flow_{YYYYMMDD}.csv`：来自 Tushare `moneyflow` 的原始口径（字段更全，适合按日横截面分析/回溯）。
- `fund/moneyflow/{YYYYMMDD}_moneyflow.csv`：同样来自 `moneyflow`，但按项目既有口径做了轻量化与字段重命名（`date/symbol/small_buy/...`），用于后续派生 symbol 长文件。
- `fund/moneyflow/{TS_CODE}_moneyflow.csv`：由日期版本增量回放得到（同日期覆盖，不丢历史）。
- 建议优先级：
  - 做“按日全市场横截面”→ 优先使用 `fund_flow_{date}`；
  - 做“按股票长序列”→ 优先使用 `{symbol}_moneyflow`；
  - 二者都持续更新：每日先落 `fund_flow_{date}` 与 `moneyflow_{date}`，再由 `moneyflow_{date}` 派生 `{symbol}_moneyflow`。

### 2）下载状态 DB（保留 90 天）的业务意义
- 该策略仅作用于 `runtime_data/download_status.db`（SQLite 运行态状态库），不影响 `trad_data/unified/raw/**` 真实数据文件。
- 业务价值：为 UI 缺失检测/下载历史/成功率统计提供跨重启证据，避免每次都全盘扫文件系统。
- 保留 90 天：控制 DB 体积与查询性能，且日常运营主要关注“最近一段时间是否连续更新”。

### 3）UI 初始下载（例如 0.16 年≈约 40 个交易日）是否能一次全部成功
- 入口：`zservices/data/data_download_web_service.py::download_initial_data`。
- 行为：
  - `global_versioned`（如 `stock_basic/macro`）只下载一次；
  - 其余类型按交易日逐日下载日期快照（`force=True` 覆盖写入）；
  - 日期范围完成后，对双存储类型统一执行“日期快照 → symbol 长文件”的回放/增量更新。
- 是否“全部成功”：取决于外部数据源权限/当日是否有业务数据/网络等；但方案保证落盘路径与命名口径稳定且可审计。

### 4）每日工作流是否复用按钮同一套下载逻辑（已落地）
- 已落地：`daily_workflow` 的“数据采集”步骤复用 `DataDownloadWebService.download_single_day`（与 UI 按钮同链路）。
- `daily_workflow` 仍是一个包含多步业务任务的 DAG（数据采集只是第 1 步）。
- 每周二次确保：`weekly_redownload` 强制重下最近 5 个交易日（`force=True`）并派生 symbol 文件，用于对抗数据源补更/延迟。
- 已决策：方案B，移除 `stock_price_update` 作为默认调度入口，仅保留 `daily_workflow` 作为每日主链路。
- 兼容策略（已落地）：`stock_price_update` 若仍被旧配置/外部 cron 触发：
  - 当 `daily_workflow` 已启用（默认启用）时，调度器会跳过该 job_id，避免重复下载；
  - 当用户自定义 schedule_config 且未启用 `daily_workflow` 时，调度器会将其降级为“仅数据采集”任务（不跑完整工作流）。
- 回滚/恢复“提前预更新”策略（建议）：不要默认恢复 `stock_price_update` 作为第二条日常主线；如确需提前下载（仅下载不跑工作流），建议显式配置明确 cron，并评估是否会与 `daily_workflow` 产生重复请求。

### 5）测试/工具脚本不再写坏生产数据目录（关键加固点）
- 修复 `config/path_manager.py`：对 `tools/pytest/...` 脚本的测试环境识别不再依赖前导斜杠，避免手工执行脚本误写入 `trad_data/unified`。
- 将 `tests/integration/test_data_flow_validation.py` 默认改为跳过（需 `RUN_E2E_DATA_FLOW_TESTS=1` 才运行），避免 pytest 误触发真实下载/写盘。
- 修复 `tools/pytest` 中对已下线/不应调用接口的引用：`moneyflow_hsgt`→`moneyflow`，并禁止 `share_float` 写回 `share_capital`。

## 补充说明（2026-01-03）

### 6）自动任务与按钮下载入口统一（已落地）
- 目标：计划任务/每日工作流触发的数据下载，与 UI 按钮完全复用同一套下载链路（`DataDownloadWebService`）。
- 已调整：
  - `daily_workflow` 的“数据采集”步骤走 `DataDownloadWebService.download_single_day(date=today, force=False)`。
  - `weekly_redownload`（周六 03:00）语义改为：强制重下“最近 5 个交易日”的所有每日更新类型（`force=True`），用于二次确保完整性。

### 7）缺口增量链路（trigger_unified_download）的处置策略
- 现状：原先调度器的 `STOCK_PRICE` 任务使用 `trigger_unified_download`（缺口增量下载）。
- 本轮策略：先从生产主线下线（调度器不再使用），避免代码调研误导；暂不物理删除，等待稳定期后再做 Git 闭环删除。
- 删除前置条件（建议）：全局检索无调度/工作流/关键脚本依赖 + 线上稳定运行一段时间（例如 2-4 周）。

### 8）NEWS/POLICY（不纳入）与 news_data_update
- `news_data_update` 默认调度已移除；handler 保留但默认 no-op（记录 disabled 原因），以防残留任务误触发写盘。

### 9）share_capital 路径 SSOT 与目录污染修复（已落地）
- `share_capital` 的既有落盘事实在 `trad_data/unified/raw/stock/share_capital/{daily|symbol}`。
- 修复 `zinfra/config/unified_data_type_manager.py`：将 share_capital 的路径映射从 `raw/share_capital` 改为 `raw/stock/share_capital`，避免意外创建错误目录并造成调研/消费误导。

### 10）moneyflow 的 symbol 版本生成时机（重要说明）
- 日期版本：`fund/moneyflow/{YYYYMMDD}_moneyflow.csv` 会按日下载并覆盖写入（SSOT 候选之一）。
- symbol 版本：`fund/moneyflow/{TS_CODE}_moneyflow.csv` 由日期版本回放/增量生成；若历史目录中暂时没有该文件，完成一次“初始下载后处理”或后续每日/每周流程后会逐步补齐。

### 11）Legacy 缺口链路的 UI 入口处置（已落地一部分）
- 为避免误触发缺口下载，本轮已将数据管理页的 legacy 快捷入口重定向到 `DataDownloadWebService.download_initial_data`（同按钮链路），旧的 gap-based UI 逻辑保留待后续 Git 闭环删除。

## 补充说明（2026-01-04）

### 12）基础股票池（Universe）完整模式本地化（SSOT）（已落地）
- 背景：`stock_selection`/候选生成链路默认“完整模式优先”，若完整模式不可用会导致 Universe 退化为 5000+ 全市场集合（噪音过大），且在缺外部数据权限时会不可用。
- 目标：完整模式优先使用“本地落盘快照（SSOT）”派生关键字段，避免逐 symbol 在线请求导致慢/不稳定/不可审计；轻量模式保持仅基于 `stock_basic` 的最小过滤。
- 补充（关键兼容点）：本地 `stock/basic` 目录同时存在两种文件命名口径：
  - 历史：`{YYYYMMDD}_stock_basic.csv`
  - 新口径：`stock_basic_{YYYYMMDD}.csv`
  已在 LocalLoader 中兼容两者并按文件名日期选择最新快照，避免误读旧数据。

- SSOT 字段血缘（用于完整模式额外过滤）：
  - 近 60 个交易日成交额均值：`avg_amount_60d`
    - 来源：`trad_data/unified/raw/stock/stock_daily/daily/{YYYYMMDD}_stock_daily.csv`
    - 用法：替代历史“逐 symbol 拉 daily”路径，仅用于完整模式的 `avg_volume_threshold`
  - 最新收盘价：`close_latest`
    - 来源：同上（取最近快照的 `close`）
    - 用法：完整模式的 `price_threshold`
  - 近 20 个交易日收益与波动：`return_20d` / `volatility_20d`
    - 来源：同上（pct_change 派生）
    - 目前：作为可观测字段落在结果中（后续可用于更强过滤/排序，但本轮不新增规则）
  - 流通市值：`float_mv_billion`（单位：亿）
    - 来源：`trad_data/unified/raw/stock/share_capital/daily/{YYYYMMDD}_share_capital.csv`
    - 计算：`float_mv_billion = float_market_value / 10000`

- 过滤语义（重要）：
  - 完整模式对缺失值（NaN）采取“未知不剔除”的保守策略：
    - 目的：避免某个交易日快照缺字段/缺 symbol 导致 Universe 过度收缩到不合理规模
  - `loss_threshold`（连续亏损）本轮默认跳过：
    - 原因：当前缺少“本地财报 SSOT”以支撑该口径；为避免隐式在线请求，选择 skip 并在诊断报告中显式标注 `missing local SSOT for financial reports`。

- 防回归加固：
  - 修复 `StockPoolManager` 的“模式串台”风险：完整/轻量的缓存与 last_update_date 按 mode 维度隔离存储，避免先构建 full 再读 lightweight 时返回带 full 列的结果。
  - 运行态可观测：`runtime_data/stock_pool_last.json` / `runtime_data/stock_pool_last.json` 记录最近一次生成的规模与时间，供 Web 只读展示。
  - 新增回归测试：`tests/trad_data/test_stock_pool_manager_local_features.py`
  - 新增回归测试：`tests/unit/test_local_loader_stock_basic_selection.py`

- 已验证（容器内本地数据，2025-12-31 最新快照）：
  - 全市场 `stock_basic`：5459
  - 轻量模式：5283（主要过滤 ST）
  - 完整模式：5041（ST + 流通市值/低价等额外过滤）
