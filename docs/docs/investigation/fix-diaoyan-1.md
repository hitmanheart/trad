# fix-diaoyan-1：项目体检（轻量+深度）与 TOP5 优先级（可复现版）

- **结论小结（先看这里）**
  - 当前项目的“最需要做”的首要项不是新增策略，而是修复“运行态不可复现/文档与实现错位/关键链路口径不一致”的高风险点，否则任何策略迭代都会被环境漂移与口径噪音吞噬。
  - 本次体检确认了系统核心分层与约束：`DESIGN.md` + `pyproject.toml` 的 Import Linter 契约（`zui -> zservices -> zcore -> zinfra`，以及训练域边界）。
  - 发现 3 个 P0 级风险（需要优先闭环证据）：① 运行中的 `trad-scheduler-1` 以 `python scripts/start_data_update_scheduler.py` 启动，但该入口脚本在当前代码库与容器文件系统中均不存在（重启即不可用）；② `daily_workflow` 的日志描述与真实依赖链不一致（会误导运维/排障）；③ `README.md/readme2.md` 引用不存在的方法 `GapAnalysisService._check_metadata_integrity`（典型脑裂触发器）。
  - TradeGate 当前为“最小实现”，门禁事实被写入 `stock_selection` 快照 payload（可回放），但“门禁事实 SSOT 的稳定落盘契约”仍需明确（按 `DESIGN.md#TradeGate` 要求）。
  - TOP5 优先级与可执行步骤见文末；所有步骤都给出“命令 + 路径 + 预期结果”，保证其他 AI 在未调研前提下也能不脑裂复现。

---

## 0. 背景与目标（SSOT）

- **背景**
  - 项目定位：可回测、可评估、可进化系统（不是“预测器”）。
  - 运行形态：Docker Compose 驱动（UI/服务/依赖统一在容器中）。
  - 核心风险类型：口径不一致（回测/离线/线上）、运行态漂移（容器与代码不一致）、文档错位（README/脚本/契约脱节）。

- **本次体检的目标（可验证）**
  - 找出项目“最需要做”的 TOP5（基于代码证据，不拍脑袋）。
  - 输出可复现的调研与验证步骤，确保后续 AI 不会脑裂开发。
  - 给出停止条件：当证据不足/冲突未闭环时，明确“暂停点”与“待确认项”。

---

## 1. 最高约束（必须遵守）

- **设计门禁**
  - 以 `DESIGN.md` 为最高约束；发现冲突必须暂停并标注。
  - “最小可验证闭环”优先于“最优解”。

- **分层与依赖契约（Import Linter）**
  - 配置位置：`pyproject.toml` 的 `[tool.importlinter]`。
  - 分层方向：`zui -> zservices -> zcore -> zinfra` 不得反向。
  - 训练域边界：`strategies.ai_traders` 禁止依赖 `zui/zservices/zcore/zinfra/config/trad_data/news`。

- **命令执行规则（容器内）**
  - 统一命令形式（建议）：`docker compose exec app sh -lc "<cmd>"`
  - 若需查看其他容器：`docker exec <container> sh -lc "<cmd>"`
  - Import Linter 推荐执行方式：`lint-imports --config pyproject.toml`

---

## 2. 体检方法（工作流：轻量 → 深度）

- **轻量体检（10–20 分钟，目的：建立证据基线）**
  - 确认运行入口：UI/API/调度器/CLI。
  - 确认分层与契约：Import Linter、DI 规则、SSOT 配置。
  - 识别关键链路：`daily_workflow`、`stock_selection`、`TradeGate`、`GapAnalysis/MetaManager`。

- **深度体检（60–120 分钟，目的：锁定 TOP5 并给出可落地修复路线）**
  - 对每个关键链路做：入口 → 关键 I/O → 落盘事实（SSOT）→ 测试/烟测覆盖 → 运维可观测性。
  - 对每个“文档/日志/代码”不一致点做闭环：证据 → 影响范围 → 修复方案 → 验证命令。

---

## 3. Anti-Split（反脑裂）全局检索

- **检索关键词（≤10，已使用/建议复用）**
  - `DataUpdateScheduler`
  - `daily_workflow`
  - `scheduler.py`
  - `scheduler_stock_selection`
  - `TradeGate`
  - `TradeGateService`
  - `GapAnalysisService`
  - `MetaManagerFactory`
  - `importlinter`
  - `_check_metadata_integrity`

- **关键命中摘要（≤10，路径/符号）**
  - `zservices/jobs/data_update_scheduler/scheduler.py`：`DataUpdateScheduler` + `_create_daily_workflow` + `_execute_*`
  - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`：`execute_stock_selection` + `_persist_stock_selection_snapshots`
  - `zservices/trading/trade_gate_service.py`：`TradeGateService.decide`
  - `zservices/data/gap_analysis_service.py`：`class GapAnalysisService` + `analyze_gaps(...)`
  - `trad_data/metadata/manager_factory.py`：`class MetaManagerFactory.get_manager(...)`
  - `pyproject.toml`：`[tool.importlinter]` + contracts（layers/forbidden）
  - `dashboard.py`：启动 `DataUpdateScheduler` 的 UI 集成入口
  - `scripts/testing/smoke_daily_workflow.py`：每日工作流 smoke 脚本（验证 DAG 结构）
  - `README.md` / `readme2.md`：引用 `GapAnalysisService._check_metadata_integrity`（但代码中未发现同名方法）
  - 运行态容器：`trad-scheduler-1` 的 PID1 命令行（见第 5 节）

- **复用/替换/扩展判定（防重复实现）**
  - `daily_workflow`：扩展现有 `DataUpdateScheduler`（不新建第二套调度器）。
  - `TradeGate`：复用 `zservices/trading/trade_gate_service.py`，只在契约与落盘层做扩展（不另起 Gate 模块）。
  - Gap/Metadata：复用 `zservices/data/gap_analysis_service.py` 与 `trad_data/metadata/*`，优先修正文档/契约错位而非重写实现。

---

## 4. 轻量体检结果（基线图谱）

- **运行入口（来自代码与 compose）**
  - UI（Streamlit）：`docker-compose.yml` → `streamlit run dashboard.py`
  - API（FastAPI）：`docker-compose.yml` → `uvicorn zapi.main:app`
  - CLI/统一入口：`app.py`
  - 调度器（运行态存在，但 compose 文件未定义）：`trad-scheduler-1`（见第 5 节）

- **核心目录（按分层理解）**
  - `zui/`：UI 层
  - `zservices/`：服务编排/任务调度/对外服务
  - `zcore/`：核心领域/算法/接口（对外通过接口/契约）
  - `zinfra/`：基础设施（配置 SSOT、持久化、日志、DI 容器等）
  - `strategies/`：策略与训练（受训练域边界约束）
  - `trad_data/`：数据与元数据管理

---

## 5. 深度体检发现（带证据）

### 5.1 运行态漂移：`trad-scheduler-1` 启动脚本缺失（P0）

- **证据**
  - 运行态 PID1 命令行：
    - 命令：`docker exec trad-scheduler-1 sh -lc "tr '\\0' ' ' < /proc/1/cmdline"`
    - 预期输出：`python scripts/start_data_update_scheduler.py`
  - scheduler 容器确实来自 Compose 项目（不是手工 `docker run`）：
    - 证据：`docker inspect trad-scheduler-1` 标签中存在 `com.docker.compose.service=scheduler`，且 `restart=unless-stopped`
  - 入口脚本在容器内不存在：
    - 命令：`docker exec trad-scheduler-1 sh -lc "ls -la /app/scripts/start_data_update_scheduler.py || true"`
    - 预期输出：`No such file or directory`
  - 入口脚本在代码库（app 容器挂载）也不存在：
    - 命令：`docker compose exec app sh -lc "ls -la scripts/start_data_update_scheduler.py || true"`
    - 预期输出：`No such file or directory`
  - `docker compose config` 的最终渲染结果中已不包含 `scheduler` 服务（说明“当前仓库的 compose 定义”无法复现现有 scheduler 容器）：
    - 命令：`docker compose config --no-interpolate`
    - 现象：输出仅包含 `app/api/mongo/redis`，无 `scheduler`

- **影响范围**
  - 任何重启/重建 `trad-scheduler-1` 都会失败（不可恢复风险）。
  - “当前仓库的 compose 定义”无法复现 scheduler 运行态：一旦误删容器/换机/迁移，将丢失所有周期任务与工作流。
  - 同时存在“Web-App 内尝试启动 scheduler 的代码路径”，但实际失败（见 5.3），会进一步制造理解混乱。

- **停止条件（必须先闭环）**
  - 在确认“调度器应当如何启动（官方入口/替代入口/是否弃用）”前，禁止写新调度器或在 UI/脚本层另起一套定时任务。

### 5.2 `daily_workflow`：日志与真实依赖链不一致（P0）

- **证据（代码依赖链）**
  - 文件：`zservices/jobs/data_update_scheduler/scheduler.py`
  - 真实依赖：
    - `task_selection.depends_on = [task_fundamental.task_id]`（选股不被对手盘验证阻断）
    - 但日志输出写成：`任务5: 智能选股 [依赖: 对手盘分析]`

- **影响范围**
  - 运维/排障会被误导：认为选股被对手盘阻断，实际不是。
  - 文档与真实行为错位会触发“按错口径修复/回归”的脑裂链路。

### 5.3 Web-App 内“启动调度器”的实现已失效（P0/P1：现状混乱）

- **证据**
  - Web 入口：`dashboard.py` 在后台线程中尝试调用 `DataUpdateScheduler.start_scheduler()`。
  - 但 `DataUpdateScheduler` 实现中不存在 `start_scheduler` 方法；Web 容器日志里出现真实异常：
    - `AttributeError: 'DataUpdateScheduler' object has no attribute 'start_scheduler'`
  - 结论：Web-App 并未真正承担“后台周期任务”的启动职责；目前周期任务靠独立 scheduler 容器常驻运行。

- **影响范围**
  - 容易让人误以为“打开 Web 就会启动后台任务”，实际不会（或失败）；排障口径与职责边界不清晰。

### 5.4 TradeGate：事实进入快照，但“稳定 SSOT 契约”需明确（P1）

- **证据**
  - Gate 最小实现：`zservices/trading/trade_gate_service.py`
    - `TradeGateService.decide(...)` 返回 dict，默认 `PASS`，不改变生产行为。
  - Gate 被写入选股快照 payload：
    - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py#_persist_stock_selection_snapshots`
    - payload 字段包含 `trade_gate: task.metadata.get("trade_gate")`
  - 快照落盘路径由 `DataUpdateScheduler._persist_stock_selection_snapshot` 双写到：
    - `runtime_data/...` 与 `cache/runtime_data/...`

- **待确认项（≤7）**
  - Gate 的“SSOT 最小字段集”是否仅依赖选股快照即可，还是需要单独产物（便于审计/回放/对照）。
  - Gate 是否需要接入 DI 容器（当前在 `scheduler_stock_selection.py` 里直接 `TradeGateService()`）。

### 5.5 GapAnalysis：README 声称的方法在实现中不存在（P0 文档错位）

- **证据**
  - `README.md` / `readme2.md` 引用：`GapAnalysisService._check_metadata_integrity`
  - 实现文件：`zservices/data/gap_analysis_service.py`
    - 未检索到同名方法；也未发现 `cache_used/cache_ttl_hours/quality_issues/total_size_mb` 等承诺字段的完整实现链路。
  - 说明：当前 GapAnalysis 内确有 metadata 预加载与覆盖率转换逻辑（例如 `file_count/last_updated/status`），但与 README 的字段承诺存在缺口。

- **影响范围**
  - 新人/AI 会按 README 去找/调用不存在的接口，极易产生重复实现或错误补丁（脑裂高发）。

### 5.5 CI/契约配置漂移：Import Linter 工作流引用缺失文件（P1）

- **证据**
  - CI 文件：`.github/workflows/import-rules-check.yml`
    - 引用：`lint-imports --config tools/importlinter/contracts_blocking.ini`
  - 当前仓库中目录 `tools/importlinter/` 为空，未发现 `contracts_blocking.ini`。
  - 但 `pyproject.toml` 内存在 `[tool.importlinter]` 并可通过 `lint-imports --config pyproject.toml` 正常执行。

- **影响范围**
  - CI 可能在主分支上已失效或与本仓库版本不同步；本地/CI 的“契约门禁”口径不一致会导致回归与发布不可控。

### 5.6 计划任务体系“实际 SSOT”与 `config/*.json` 存在错位（P0/P1：易脑裂）

- **证据**
  - `DataUpdateScheduler` 的 cron 来源为代码内 `DEFAULT_SCHEDULE_CONFIG`（`zservices/jobs/data_update_scheduler/defaults.py`），并在 scheduler 容器日志中确认实际加载。
  - 仓库中存在：
    - `config/daily_workflow_config.json`
    - `config/data_update_schedule.json`
    - 但在 `*.py` 范围内未发现它们被消费（grep 无命中），即它们更像“遗留/未来规划配置”。

- **影响范围**
  - 业务/运维可能以为改了 `config/*.json` 就能改变调度行为，但实际上调度器并不读它们 → 口径分裂与脑裂高风险。

- **最新调研结论（用于后续“安全删除”决策）**
  - 已在仓库 `*.py` 范围内检索关键文件名：
    - `config/daily_workflow_config.json`：未发现任何代码读取/引用（grep 无命中）
    - `config/data_update_schedule.json`：未发现任何代码读取/引用（grep 无命中）
  - 说明：这意味着它们**大概率**是遗留/规划文件；但若要删除，仍需按“安全删除流程”补齐非 Python（如 shell/文档/外部工具）引用闭环，避免误删导致回归。

### 5.7 自动计划任务与工作流清单（已证据化，供“无遗漏确认”）

- **周期触发的统一入口**
  - 容器：`trad-scheduler-1`
  - 模块：`zservices/jobs/data_update_scheduler/scheduler.py`
  - 机制：APScheduler cron → `DataUpdateScheduler._create_scheduled_task(job_id)`

- **周期 job 清单（来自 `DEFAULT_SCHEDULE_CONFIG`，并已在日志中确认加载）**
  - `stock_price_update`（工作日 16:00）：股票价格更新
  - `daily_workflow`（工作日 17:30）：每日 DAG（数据采集→股票池→基本面→(对手盘验证 ⟂ 智能选股)→信号→计划导出）
  - `daily_basic_update`（工作日 18:00）：日线基础数据更新
  - `news_data_update`（每 6 小时）：新闻数据更新
  - `weekly_redownload`（周六 03:00）：周度重下/补全
  - `monthly_trading_calendar_update`（每月 1 日 05:00）：交易日历刷新
  - `training_schedule_runner`（每天 04:00）：读取 `config/training_schedule.json` 并创建训练任务（当前仓库缺失该文件，意味着此 job 可能“空跑”）
  - `candidate_generation_governance`（周六 06:00）：候选集治理评估/晋升
  - `moe_canary_governance`（每 6 小时）：MoE Canary 治理评估（必要时回滚）

- **额外的 APScheduler（需纳入“无遗漏确认”）**
  - `zservices/jobs/optimization_scheduler.py` 也是 APScheduler（Web 日志出现“优化调度器初始化完成”），其内置周期任务包括：
    - 每天 02:00 清理已完成优化任务（历史维护）
    - 每 30 秒处理优化任务队列（轮询）
  - 这属于“第二套常驻调度系统”，需要在收敛方案中明确是否允许其在 Web 容器内常驻，避免与 `trad-scheduler-1` 的职责长期漂移。

- **当前健康状态（从 scheduler 日志抽样确认）**
  - `stock_price_update`：反复失败（`DataOperationServiceAdapter` 抽象类无法实例化，缺 `_perform_shutdown`）
  - `news_data_update`：反复失败（同上）
  - `moe_canary_governance`：反复失败（缺少模块 `zservices.governance.moe_canary_release_service`）
  - `daily_workflow`：能触发并创建 DAG 起点任务（但其起点为 `STOCK_PRICE`，若数据采集失败则后续链路大概率无法推进，需要以“产物/任务历史”进一步核验是否跑完）

---

## 6. Contract-First（关键契约摘要，供后续修复对齐）

- **调度任务契约（核心数据结构）**
  - `DataUpdateTask`（见 `zservices/jobs/data_update_scheduler/state_store.py` 与 `task_defs.py`）
    - 必备字段：`task_id/task_type/metadata/depends_on/dependent_tasks/max_retries`

- **daily_workflow 关键 metadata（按任务类型）**
  - `FUNDAMENTAL_ANALYSIS`：
    - 输出：`task.metadata["fundamental_summary"]`
    - 关键字段：`ranked_symbols`（供后续候选预收敛）
  - `STOCK_SELECTION`：
    - 输出：`task.metadata["stock_selection_by_trader"]`
    - 输出：`task.metadata["trade_gate"]`
    - 输出：`task.metadata["stock_selection_snapshot_paths"]`（落盘可回放路径）
  - `SIGNAL_GENERATION`：
    - 输出：`task.metadata["signal_generation"]`（包含 output_path/信号数量/治理预览路径等）
  - `TRADER_PLAN_EXPORT`：
    - 输出：计划文件（默认 `reports/trader_plans` 下）

---

## 7. TOP5：当前项目“最需要做什么”（基于本次证据）

- **TOP1（P0）：补齐/收敛 Scheduler 启动入口（可复现）**
  - 目标：保证 `trad-scheduler-1` 能从“当前仓库 + docker-compose.yml”可重复构建与启动。
  - 最小验收：`docker compose up -d` 后，scheduler 服务存在且健康；重启不依赖丢失脚本。

- **TOP2（P0）：修正 daily_workflow 的日志/文档与真实依赖链一致性**
  - 目标：日志输出必须反映真实 `depends_on`，避免排障口径错误。
  - 最小验收：`scripts/testing/smoke_daily_workflow.py` + 人工核对日志输出一致。

- **TOP3（P0）：修复 README 对 GapAnalysis 的错位引用（或补齐真实接口）**
  - 目标：要么删除/更正 `_check_metadata_integrity` 的引用，要么提供与 README 字段一致的真实实现与测试。
  - 最小验收：README 指向的符号在代码中可定位，且存在最小测试/烟测覆盖。

- **TOP4（P1）：TradeGate 的 SSOT 契约固化（字段/落盘/回放）**
  - 目标：按 `DESIGN.md#TradeGate`，形成稳定“门禁决策事实”产物（现状为写入选股快照，需确认是否足够）。
  - 最小验收：能在 `runtime_data` 找到可回放事实；缺失时 fail-fast 或至少被健康检查/测试捕获（禁止静默降级）。

- **TOP5（P1）：最小可验证闭环脚本/命令清单固化（面向回归）**
  - 目标：把“最小验证 → 全量验证”固化成一套可重复执行的命令清单（先覆盖 importlinter + daily_workflow + gap/metadata 关键路径）。
  - 最小验收：新 AI/新人能按清单在 15 分钟内跑通最小验证并得到明确失败信号。
  - 备注：需要同时对齐 CI 的 Import Linter 配置来源（避免本地用 `pyproject.toml`、CI 用缺失的 `.ini` 造成口径分裂）。

---

## 8. 可复现执行步骤（给“未调研的其他 AI”）

### Step A：确认运行态与配置一致（P0）

- 命令（运行态容器列表）：
  - `docker compose ps`
- 命令（scheduler PID1）：
  - `docker exec trad-scheduler-1 sh -lc "tr '\\0' ' ' < /proc/1/cmdline"`
- 命令（入口脚本是否存在）：
  - `docker exec trad-scheduler-1 sh -lc "ls -la /app/scripts/start_data_update_scheduler.py || true"`
  - `docker compose exec app sh -lc "ls -la scripts/start_data_update_scheduler.py || true"`
- 判定：
  - 若 PID1 指向不存在脚本：立即记录为 P0，不做任何“新增功能”，先修复可复现性。

### Step B：核对 daily_workflow 依赖链与日志（P0）

- 命令（查看依赖链片段）：
  - `docker compose exec app sh -lc "sed -n '630,770p' zservices/jobs/data_update_scheduler/scheduler.py"`
- 判定：
  - 若 `depends_on` 与日志不一致：记录为 P0，修日志/文档/测试之一以闭环。
  - 以代码为准的关键语义：
    - `OPPONENT_ANALYSIS` 与 `STOCK_SELECTION` 都依赖 `FUNDAMENTAL_ANALYSIS`，因此是**并行**触发；
    - 选股不应被对手盘验证失败阻断（代码注释明确），主线应继续产出信号与计划；
    - 当前日志仍打印“选股依赖对手盘”，属于错误口径，需要修正以防误判。

### Step C：核对 README 与 GapAnalysis 实现对齐（P0）

- 命令（定位 README 引用）：
  - `docker compose exec app sh -lc "grep -n '_check_metadata_integrity' README.md readme2.md || true"`
- 命令（定位实现文件）：
  - `docker compose exec app sh -lc "grep -n 'class GapAnalysisService' zservices/data/gap_analysis_service.py"`
  - `docker compose exec app sh -lc "grep -n '_check_metadata_integrity' zservices/data/gap_analysis_service.py || true"`
- 判定：
  - README 引用不存在符号：记录为 P0（文档错位），后续修复必须“以真实实现为准”，不要按 README 造新实现。

### Step D：核对 TradeGate 落盘事实（P1）

- 命令（查看 Gate 实现）：
  - `docker compose exec app sh -lc "sed -n '1,140p' zservices/trading/trade_gate_service.py"`
- 命令（查看写入快照 payload）：
  - `docker compose exec app sh -lc "grep -n 'trade_gate' -n zservices/jobs/data_update_scheduler/scheduler_stock_selection.py | head -n 50"`

---

## 9. 验证清单（最小 → 全量）

- **最小验证（优先跑）**
  - `docker compose exec app sh -lc "python -m compileall -q ."`
  - `docker compose exec app sh -lc "lint-imports --config pyproject.toml"`
  - `docker compose exec app sh -lc "python scripts/testing/smoke_daily_workflow.py"`

- **全量验证（时间充足再跑）**
  - `docker compose exec app sh -lc "pytest -q"`（或按项目约定选择性执行）
  - `docker compose exec app sh -lc "bash scripts/testing/verify_imports_in_docker.sh"`

---

## 10. 备注与注意事项（避免踩坑）

- **注意事项**
  - 不要为了“让测试绿”而扭曲生产语义；先确认真实业务语义，再决定改代码还是改测试。
  - 不要新建第二套调度器/第二套 GapAnalysis/第二套 Gate：先 Anti-Split 搜索并复用现有实现。
  - 任何结构性新增（新模块/新规则）必须先更新 `DESIGN.md`，否则视为禁止。
