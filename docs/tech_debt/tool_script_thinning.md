# 工具脚本瘦身专题索引

> **2026-07-29 退役边界**：五层职责迁移、Step C / Step D、H2/H3 阶段卡及其专用工具已
> 物理退役。历史条目仅供审计，不得恢复或作为当前工具入口；当前只维护 fair25d、profit-path、
> selector quality、RL manifest 与晋级证据工具。

## 文件职责

- 文件路径：`docs/tech_debt/tool_script_thinning.md`
- 文件名：`tool_script_thinning.md`
- 文件职责：记录厚工具脚本瘦身的当前状态、可继续下沉的低风险壳、必须冻结的业务边界和验证纪律。

## 结论小结

- 工具脚本承载过多业务逻辑的问题真实存在，但不能为了变薄改变训练、selector、registry、manifest/latest/history 或正式业务语义。
- 当前适合继续治理的是 report、progress、context、参数解析、只读路径解析等薄壳。
- 本专题只整理治理索引，不改 CLI、训练命令、selector 产物、模型产物或调度行为。

### 2026-09-06 只读扫描范围收口

- `tools/checks/scan_broken_init_imports.py` 现在只遍历源码和测试包，跳过根级
  `runtime_data/`、`temp/`、`data/`、缓存、报告、备份等生成目录；`zservices/data/`
  和 `trad_data/` 等真实源码包仍会扫描。生成物不是稳定的 Python 包入口，纳入扫描会
  拖慢治理并制造误报；源码树中的扫描规则和发现结果本身不变。
- 新增测试验证：源码中的损坏相对导入仍会被发现，生成目录中的同名文件不会被纳入。
- 该工具仍是只读诊断，不写入正式 runtime、模型、账户、调度或交易产物。
- `tools/checks/complexity_analyzer.py` 的认知复杂度与大函数分析现在复用同一次报告内的
  AST 解析缓存，避免对同一源码重复读取和解析；缓存只存在于当前进程，不改变报告字段、
  阈值、跳过目录或“仅用于选题”的治理边界。Docker/app 实际 `--no-write` 扫描已完成
  882 个源码文件并正常输出报告。

## SSOT 与历史入口

- 完整历史归档：`docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`
- 主技术债入口：`docs/tech_debt_governance.md`
- 相关脚本：
  - `tools/run_stock_selector_quality_repair.py`
  - `tools/run_rl_manual_compat_training.py`
  - `tools/rl_manual_compat_runtime_helpers.py`
  - `tools/stock_selector_quality_repair_flow_helpers.py`

## 已完成状态

- 2026-06-21 已删除 `tools/` 下 18 个 `tmp_*.py` 一次性研究探针，合计约 `5388` 行；删除前已复核 Git 跟踪、生产消费者、测试消费者、文档引用、CI / Makefile / scheduler / UI 引用，历史说明保留在 `docs/archive/fix-celue-1-archive.md`，并由 `tests/tools/test_tmp_probe_import_boundaries.py` 防止回流。
- 2026-06-21 已补 `tests/tools/test_tools_large_file_governance.py`，将当前 `>1500` 行 tools 大文件显式纳入分类护栏；新增超大工具脚本必须先完成职责分类和治理说明。
- 2026-06-21 已删除 5 个零当前消费者旧检查脚本：`tools/checks/scan_large_py.py`（由大工具分类护栏替代）、`tools/syntax_check_ast.py`（由 CI `no_pyc_syntax_gate.py` 关键入口语法检查 / `ruff` 全仓检查替代）、`tools/checks/check_file_encoding.py`（由 CI `check_utf8_readonly.py` 替代）、`tools/checks/check_dependencies.py`（由 CI 依赖安装验证替代）、`tools/dependency_analyzer.py`（由 import-linter / architecture report 替代）；并由 `tests/tools/test_tools_large_file_governance.py` 防止回流到当前入口。
- `run_stock_selector_quality_repair.py` 已完成多批 report、路径、context、CLI kwargs、factor matrix 只读 helper 和 flow helper 下沉。
- `run_rl_manual_compat_training.py` 已完成多批 report、progress、screening、paired diagnostic、runtime hooks、schedule、command 组装等薄壳下沉。
- 旧入口多数保留为兼容转发，便于测试和 monkeypatch 面继续工作。
- 完整批次、验证命令、回滚说明见完整历史归档。

## 当前 `>1500` 行 tools 大文件分类

- `tools/stock_selector_quality_repair_flow_helpers.py`：selector repair flow helper，保留但需瘦身；冻结 retrain / adopt / registry / manifest 边界。
- `tools/rl_manual_compat_runtime_helpers.py`：手工正式训练兼容 runtime helper，保留但需瘦身；冻结训练参数、registry、manifest/latest/history。
- `tools/diagnostics/build_selection_score_saturation_diagnostics.py`：selector 分数饱和只读诊断，研究/诊断保留。
- `tools/run_fair25d_local_intent_shadow_attribution.py`：fair25d-reference 本地学习意图影子归因 CLI；旧 direct 长窗和 RAW/formal 误导入口已退役，工具只复用冻结 fair25d 计划与账户，不得写正式运行态。
- `tools/rl_training_schedule_audit_helpers.py`：训练 schedule 审计 helper，保留但需瘦身；冻结正式训练调度语义。
- `tools/run_optuna_research_once.py`：Optuna research 单次入口，research sandbox 保留；不得接正式训练默认入口。
- `tools/rl_training_schedule_batch_helpers.py`：训练 batch helper，保留但需瘦身；冻结训练 subprocess、产物与 registry 边界。
- `tools/run_rl_training_from_schedule.py`：正式训练 schedule CLI 入口，保留；只允许治理 args / payload / report 壳层，冻结训练调度语义。

## 当前迁移边界

- `tools/stock_selector_quality_repair_flow_helpers.py` 的报告输入字段组装可下沉到专属 helper：它只根据已给定的路径、配置和 retrain context 生成 report payload 字段，不读取或写入模型产物，也不触发 retrain、adopt、registry 或 manifest 操作。
- 旧 `stock_selector_quality_repair_flow_helpers` import surface 必须继续可用，供 CLI 和既有测试使用；迁移只能通过薄 re-export 完成。
- 交易计划 UI 的 `trading_plan_page_modules/*` 只承接 SSOT 读取、view-model、展示格式化或 Streamlit renderer。`TradingPlanPage` 保持页面装配、交互和正式入口，不得在模块迁移中改写正式计划或触发 scheduler。
- RL runtime 继续只有 `rl_training_runtime.py` / `lgbm_training_runtime.py` 与 schedule CLI 三个正式入口；`rl_training_runtime_*` 仅作为内部领域实现，不得因整理文件引入第二套训练入口或改变模型产物边界。

## 可继续治理的低风险对象

- CLI 参数解析与 kwargs 组装。
- stdout / report 文案组装。
- progress detail payload。
- 只读路径解析。
- 无状态 context / metadata 拆包。
- 单调用 wrapper，且能证明旧 monkeypatch/import surface 不变。

## 必须冻结的边界

- selector factor matrix rebuild / retrain / adopt。
- registry 写入。
- manifest/latest/history。
- 模型产物。
- RL training subprocess。
- reward / observation / action / 训练参数。
- 正式调度入口。
- 任何会改变训练结果、推荐状态、selector 产物或历史记录的逻辑。

## 业务不受影响边界

- 瘦身只能改变代码组织，不改变命令参数、默认值、返回码、写盘路径或产物字段。
- 下沉 helper 必须保持旧 CLI/API 入口可用。
- 若需要迁移 monkeypatch 面，必须同步测试并说明兼容方式。
- 不能为了减少脚本行数提前加载训练服务或 selector 服务。

## 后续建议

- 先继续找零消费者、过时、一次性脚本；确认仍有当前价值后再投入瘦身。
- 不再按“脚本还很长”机械拆。
- 只处理能被单元测试锁住的薄壳。
- 靠近训练/selector 产物写入的部分必须转为高风险任务单独评估。

## 2026-09-04 消费者优先复核

本次对四个大工具做了静态消费者、测试护栏和文档交叉核对，结论如下：

| 工具 | 当前分类 | 结论 |
| --- | --- | --- |
| `tools/stock_selector_quality_repair_flow_helpers.py` | 研究/修复 helper | 被 `run_stock_selector_quality_repair.py`、selector 质量测试、训练直接消费者护栏和本专题文档引用；继续保留。可继续处理纯报告/路径/参数壳，冻结 retrain、adopt、registry、manifest。 |
| `tools/rl_manual_compat_runtime_helpers.py` | 兼容运行时 helper | 被 `run_rl_manual_compat_training.py`、RL 活动/进度/报告测试和直接消费者护栏引用；不是第二训练主链。继续保留，仅允许整理无状态 report/progress/context 壳。 |
| `tools/run_optuna_research_once.py` | Optuna research 单次入口 | 被 `run_optuna_research_batch.py`、Optuna 进度诊断、研究测试和训练直接消费者护栏引用；不得并入正式训练主链或删除研究隔离、trial、manifest/history/last 语义。只可做纯函数和只读报告壳的小步重构。 |
| `tools/diagnostics/build_selection_score_saturation_diagnostics.py` | 只读诊断 | 被 README、质量治理 gate、诊断测试和交易直接消费者护栏引用；没有证据表明是零消费者或重复正式主链。继续保留，不接入正式裁决。 |

本次没有发现可安全物理删除的候选，也没有发现可在不扩大参数面的情况下合并两条 selector 扫描主路径的证据。后续第二轮治理对象仅限上述文件中可由直接测试锁住的薄壳；若候选触及训练 subprocess、selector 产物、registry、manifest/latest/history、正式调度或账户资金，立即升级为高风险任务并暂停编码。

## 2026-09-05 扩展消费者与复杂度复核

- `tools/stock_selector_quality_repair_presets.py` 被 paired-scope helper、repair flow、CLI 和多组 preset 测试消费，承载候选 feature/label scope 与 paired-control 角色定义；不是零消费者文件，不删除、不并入正式 selector 主链。
- Docker/app 的 `complexity_analyzer.py --no-write` 仅用于选题，扫描到 882 个源码文件；复杂度/重复度数字不能直接作为删除证据。最高风险业务函数 `backtest/engine/real_daily_backtest.py::run_backtest` 需另行做高风险、行为等价评估，本轮不改。

### 2026-09-05 退役候选补充

- `tools/diagnostics/metadata_and_storage_check.py`：全仓消费者闭包为空，且元数据生产、近期一致性检查和缺口诊断已有正式入口承载；已连同专属 `mypy.ini` 白名单安全退役。Git 工作区保留删除差异，可按对象恢复；不得将其恢复为正式入口。
- `tools/show_score_return_calibration.py`：不是删除对象。它仍可作为显式隔离报告的人工读板入口，但已禁止默认读取退役全局 latest；旧全局 writer/消费者仍需另行做高风险迁移评估。

### 2026-09-05 根目录临时文件审计

- `_host_ai_replay.tmp`、`_prepare_ai_replay.tmp`、`temp_current_incumbents_snapshot.txt` 均未被 Git 跟踪，且分别被 `*.tmp` / `*.txt` 忽略；仓内静态检索未发现脚本、服务、测试、调度、UI、registry、manifest 或文档消费者。
- 三者内容分别是一次研究回放回执、一次准备阶段日志和旧的 selector/RL incumbent 快照；它们不属于正式 SSOT、正式账户、模型 latest/history 或当前业务输入。
- 因仍可能是仓外人工复核或恢复材料，当前只记录审计事实，不自动删除。删除前必须取得针对这三个文件的对象级授权；获授权后应先复制哈希留痕，再删除并验证治理扫描，不得把临时文件恢复成正式入口。
- `temp/research_holding_sensitivity_full2_20260830/`、`temp/research_opportunity_boundary_20260830_full2/`、`temp/research_local_intent_shadow_*` 等目录属于历史 research-only 回放材料，当前无仓内消费者但仍可能用于人工复核；暂按“研究证据保留”分类，不进入正式 latest/history/manifest，也不参与业务读取。若后续确认不再需要，再按对象级删除和备份纪律处理。

### 2026-09-05 一次性探针文件退役

- 已确认 `temp/probe_processstart.ps1`、`temp/codex_probe_response.json`、`temp/metadata_check_20260830.txt` 均未被 Git 跟踪，仓内无消费者，也不属于正式 SSOT、账户、模型或业务输入；它们分别是一次 Codex 进程探针、一次 schema 回执和一次历史元数据检查日志。
- 三个文件已从 `temp/` 物理删除；删除前按 SHA-256 复制到 `backups/retired_temp_probes_20260905/`，便于审计或人工恢复。该退役不改变任何业务路径、产物、调度或交易语义。
- 删除前哈希：`probe_processstart.ps1=29390651F057F6256B6DFF58824F39C9E8B8EA4B7B33BEDE657FA64E7015F75E`；`codex_probe_response.json=ACF954C572135BF8668FFAB06EDE042AEEC6D383D10936D62293FB2880786135`；`metadata_check_20260830.txt=B525F34CA1E65CE49C187849043CBA92FE199F0DCE9DFA957C6E8FC85B123FCB`。
- `ai_local/runtime/runs/architecture_health_review_20260902/.run.lock` 记录的 PID 已不存在，且同目录 `receipt.json` 已明确为终态 `failed/ollama_request_failed:timed out`；已删除这一孤立锁，保留 request/receipt 审计材料。该清理只修正本地助手运行态展示，不影响正式业务。

### 2026-09-05 低风险零调用候选复核

- `tools/rl_training_schedule_audit_helpers.py::_safe_len` 与 `_safe_dict_float` 仅有定义，未列入 `__all__`，仓内脚本、服务、测试和文档均无调用证据；已删除。该清理不影响训练、模型产物或正式调度；相关调度边界测试和治理检查已复核通过。

- `tools/checks/observe_trading_plan_risk.py` 当前仅被自身文件和 `mypy.ini` 命中；未发现正式/研究/诊断、测试、scheduler、UI、registry 或 manifest 的仓内消费者。它与 `run_trading_plan_risk_obs.py` 的隔离账本生成职责不同，不能仅因低消费者就判定为重复。由于仍可能被仓外人工命令调用，现标记为“待人工确认的低消费者诊断”，暂不删除；退役前必须确认 Windows 任务、外部编排和人工使用记录，并补充替代入口及 Docker `--help`/只读扫描验证。
- 2026-09-06 只读复核：Windows Task Scheduler 现有 `trad-*` 任务动作未引用上述两个脚本；在 `G:\gp`（排除 MoA-X 日志、Google Cloud SDK 和运行产物）及 trad 配置/脚本中也未发现 `observe_trading_plan_risk` 或 `run_trading_plan_risk_obs` 的外部编排引用。该证据仍不能排除人工命令或未纳入仓库的外部作业，因此继续保留，未经对象级确认不得删除。

### 2026-09-05 复杂度扫描复核

- Docker/app `tools/checks/complexity_analyzer.py --no-write` 扫描 882 个源码文件；结果仅用于选题，不写入 runtime_data，也不作为删除或拆分依据。
- 扫描显示高复杂度与重复率仍集中在多个正式业务和 UI 聚合模块；其中 `backtest/engine/real_daily_backtest.py::run_backtest` 继续属于高风险对象。本轮不改这些函数，避免用复杂度分数替代行为等价证据。
- Docker/app 架构快速检查仍为 8 个契约通过、0 个 import-linter 违规；治理门禁、相关单测、ruff、compileall 和 `git diff --check` 均通过。

- `temp/reports/governance/` 原有 5 份同日架构报告均无消费者且内容仅为一次性扫描结果；已保留最新 `architecture_report_20260905_183610.json` 作为本轮证据，清理其余 4 份重复临时报告。报告可由 `architecture_report.py --no-write` 或显式生成命令重建，不属于正式 latest/history/manifest。

### 2026-09-05 第二批零调用私有 helper 清理

- 在 `tools/migrate_stock_selection_snapshots_to_v2.py`、`tools/rl_evaluation_p1_facts.py`、`tools/checks/check_index_minute_30m_backfill_plan.py`、`tools/checks/quality_governance_gate.py`、`tools/diagnostics/evaluate_bayes_kelly_sizing_overlay_v0.py`、`tools/diagnostics/show_rl_optuna_batch_progress.py`、`tools/diagnostics/unified_metadata_recent_consistency_check.py` 和 `tools/write_rl_learning_fields_shadow_report.py` 中，删除 9 个未导出且仓内零引用的私有 helper：`_is_iso_date_filename`、`_extract_turnover_cost_ratio`、`_read_metadata`、`_coverage_status`、`_get_float`、`_yyyymmdd_from_iso`、`_read_text_if_exists`、`_sorted_unique`、`_manifest_sort_key`。
- 这些函数均无仓内消费者；保留的 CLI、迁移逻辑、诊断输出、治理门禁、数据/模型路径和正式消费者未改变。Docker/app 相关工具测试、ruff、compileall、治理检查和 `git diff --check` 已通过。

### 2026-09-05 消费者护栏修复

- `zservices/preflight/ai_trading_decision_shadow_service.py` 原本直接导入 replay 底层服务；已改用 `zservices.trading.replay.index_service` canonical 入口，并补齐同语义 re-export，未改变回放函数实现或产物。
- `tools/run_ai_data_health_check.py` 是 AI 数据健康检查的唯一下载状态/覆盖审计编排入口，确实需要调用 `DataDownloadWebService` 的运行状态；已在直接消费者护栏中登记并说明原因，未新增下载实现或第二下载主链。
- Docker/app 直接消费者护栏复核通过。

### 2026-09-05 路径 SSOT 低风险收口

- `share/utils/tradability_snapshot_loaders.py` 原先为缓存键重复读取 `TRAD_DATA_DIR`、`TEST_DATA_DIR`、`DATA_DIR` 等环境变量；实际路径仍由 `PathManager` 决定。已改为先通过 `PathManager.get_data_dir("raw")` 解析唯一 SSOT，再以解析后的 raw root 作为缓存键。
- 这消除了共享工具层绕过路径 SSOT 的违规，也保留测试环境 `test_unified` 隔离和跨数据根缓存隔离；不改变可交易性快照文件路径、字段或选股/回测语义。
- Docker/app：缓存、ruff、mypy、compileall 通过。

### 2026-09-05 UI 路径展示收口

- `zui/pages/data_management_page_modules/config_tab_renderer.py`、`zui/pages/system_introspection_page.py` 的目录巡检已改用 `PathManager` 的 data/cache/runtime 根；异常时仅回退到相对项目路径，不再硬编码 `/app/data*`。
- `zui/pages/trading_plan_page.py` 与 `zui/services/system_tools_data_service.py` 的历史目录回退已改为 `data_cache/data_update_history`，并继续优先使用 scheduler 的 `resolve_history_dir()`；显示/读取语义不变，仅消除容器绝对路径误导。
- Docker/app 路径规范、UI 相关测试、ruff、mypy、compileall、治理检查和 `git diff --check` 均通过。

### 2026-09-05 累计改动回归

- 对本轮累计 58 个已修改 Python 文件执行 Docker/app `ruff`、`compileall` 和 `mypy`，均通过；累计修改测试文件执行 pytest 全部通过。
- `check_path_conventions.py`、`check_repo_governance.py`、`quality_governance_gate.py --summary-only` 和 `git diff --check` 均通过。

### 2026-09-05 只读报告重复死代码清理

- `tools/show_rl_training_batch_summary.py` 与 `tools/write_rl_training_handoff.py` 中的 `_fmt_budget_compact` 均为零调用、同实现重复的私有函数；已删除两段死代码。两工具仍保留原有 CLI、报告读取、manifest/训练产物摘要和正式消费者边界，未改变输出契约或训练/交易语义。
- Docker/app：相关 RL 报告与训练边界测试通过，`mypy`、`ruff`、`compileall` 通过；静态扫描确认 `_fmt_budget_compact` 无剩余调用。

### 2026-09-05 T 轨长窗评估零调用封装清理

- `zservices/preflight/distribution_t_track_long_window_eval_service.py::_resolve_stock_daily_dir` 仅转发到共享层 `distribution_risk_shared_loader.resolve_stock_daily_dir`，仓内无调用、导出或测试引用；已删除该 wrapper 及其专属导入。
- T 轨长窗评估仍通过 `_list_available_trade_days` 和共享层缓存未来收益计算，输入、输出、研究-only 写盘路径、正式消费者和评估口径均未改变。
- Docker/app：该服务 4 个定向测试、ruff、mypy、compileall、`check_repo_governance.py` 和 `git diff --check` 通过；静态扫描确认不存在残留 wrapper 引用。

### 2026-09-05 RL learning-fields 报告零调用 helper 清理

- 删除 `tools/rl_learning_fields_shadow_report_business_helpers.py::_as_list`；全仓仅有定义，没有导入、调用、导出或测试消费者。
- 该文件其余业务验收摘要 helper、`write_rl_learning_fields_shadow_report.py` 的 CLI、临时报告字段和研究-only 边界均保留不变；不得据此恢复已退役的 S1/S3 探针链。
- 回滚方式：恢复该函数即可；Docker/app 验证需覆盖该报告工具的直接测试、ruff、mypy、compileall 和治理扫描。

### 2026-09-05 TradingPolicy 预览零调用 helper 清理

- 删除 `tools/diagnostics/trading_policy_tuning_gate_preview.py::_mean` 及不再需要的 `statistics` 导入；全仓无调用，仅定义存在。
- 预览报告仍按原有候选字段和指标读取、写入隔离 gate-preview 报告，不改变调参、正式配置、资金或下单语义。

### 2026-09-05 S1/S3 临时探针整链退役

- `tools/diagnostics/build_weekly_s1_s3_readonly_probe.py`、`zservices/preflight/weekly_s1_s3_readonly_probe_service.py` 及其专用测试已删除；同时移除 `preflight/readout/index_service.py` 导出、quality governance/mypy 配置和当前 how-to/tools/架构入口。
- 该探针没有正式、研究、UI、scheduler、registry、manifest、账户、订单或 RL 消费者；brief/weekly 已承载所需只读事实。当前 runtime tmp 的 last/history 产物也已清理，不保留误导性临时 latest。
- Docker/app：相关 canonical consumer、quality gate、T 轨长窗评估回归测试通过；治理扫描、production true-strict mypy（594/594）、ruff、compileall 和 `git diff --check` 通过。历史归档文字仅作审计，不是可恢复入口。

### 2026-09-06 本地模型失败任务信封退役

- `ai_local/runtime/tasks/governance_retirement_review_20260905.json` 与 `governance_zero_helper_review_20260905.json` 是已完成治理对象的只读 Qwen 复核请求；对应运行回执均为终态失败（分别为必需字段缺失、JSON 不完整），不具备继续执行价值，也不是正式业务输入。
- 两份任务信封已先复制到 `backups/retired_ai_local_tasks_20260906/`，再从待执行目录物理删除；备份 SHA-256 与删除前原件一致：`4D12A3717DA3BD50559E3CE70A2CD8C6BD588E220030717A3A9BD4ED553BE06C`、`6B544B9AEA959EF8D73412599D51B5D4A9E99BFED7588719C90D3BD4FBF60346`。
- 对应 `ai_local/runtime/runs/governance_retirement_review_20260905/` 和 `governance_zero_helper_review_20260905/` 的失败回执继续保留，用于审计；本次不改变正式代码、调度、账户、模型或交易产物。

### 2026-09-06 Optuna 研究报告 helper 收口

- `run_optuna_research_once.py` 与 `run_optuna_research_batch.py` 原先各自复制相同的 `_pick_top_count_entry` 统计函数；两者均只用于 research-only 报告聚合。
- 已将实现收口到已有共享模块 `tools/optuna_research_runtime_helpers.py::pick_top_count_entry`，两个 runner 仅保留别名导入。排序、计数、占比和空输入结果保持完全一致，不改变 Optuna 参数搜索、训练、模型产物、manifest/latest/history 或正式消费者。
- 回滚方式：恢复两个 runner 的私有函数并移除共享导入即可；验收需覆盖两 runner 的现有测试、共享 helper 的直接行为、ruff、mypy、compileall 与治理扫描。

### 2026-09-06 UI 只读服务零调用 helper 清理

- `zui/services/rl_research_data_service.py` 中 `_yes_no_unknown`、`_number_text` 仅有定义，仓内无调用、导入、测试或文档消费者；已删除。`build_rl_research_view_model` 及其输出字段不变。
- `zui/services/manual_review_data_service.py` 中 `_utc_now_iso`、`_append_jsonl` 仅有定义，人工审核 ack 已由 canonical service 承担；已删除。审核项目读取、ack 路径和 UI 输出不变。
- 两批均未改变正式交易、账户、模型、调度、registry、manifest 或 latest/history；如需回滚，恢复对应私有函数即可。后续验证需覆盖相关 UI service 测试、ruff、compileall、mypy 与治理扫描。

### 2026-09-06 团队快照日期解析补修

- 复核发现 `team_account_exposure` 与 `team_seat_budget` 的 `last` 单调指针既可能读取 ISO 日期（`YYYY-MM-DD`），也可能读取既有紧凑日期（`YYYYMMDD`）。单调判断现统一接受两种格式，并对非法日期保持拒绝更新。
- 该修补只影响 `last` 更新资格判断，不改变 history 写入、账户/预算字段、正式计划、订单、资金或仓位语义；补充了两种合法格式、迟到日期和同日日期测试。

### 2026-09-06 UI 页面零调用 helper 清理

- `zui/pages/rl_research_page.py` 的 `_yes_no_text`、`_track_card`、`_compact_track_summary`、`_extract_metric`，`zui/pages/promotion_review_page.py` 的 `_render_fitness_summary`，以及 `zui/pages/trade_switches_page.py` 的 `_humanize_market_env_mode` 均仅有定义，无仓内调用、导出或动态注册引用；已删除。
- 页面公共入口、view-model、研究事实、正式交易计划、账户、模型、调度和产物边界保持不变；回滚仅需恢复对应私有函数。Docker/app 已通过相关页面与服务定向 pytest（39 passed）、ruff、代码目录 compileall、仓库治理和导入边界扫描。

### 2026-09-06 交易计划团队证据面板低风险分段

- `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_team_panel.py` 的团队风险、席位状态、同质化和诊断展示仍属于正式交易计划 UI 的只读消费者，不能删除或与离线评估页面合并。
- 本批仅将诊断摘要和原始 JSON 展示抽为 `_render_diagnostics_summary()`、`_render_raw_json_details()`；外层函数签名、展示顺序、标签、字段、回调注入和数据口径保持不变，不触碰账户、订单、仓位、模型、registry、latest/history 或 scheduler。
- 已补直接 helper 测试，并通过 Docker/app `ruff`、`compileall`、页面定向 pytest（7 passed）及相关 `mypy`。

### 2026-09-06 选股回放零调用 helper 清理

- 删除 `zservices/trading/stock_selection_snapshot_replay_service.py` 中 8 个仅定义、无仓内消费者的私有 helper；未改变正式选股回放入口、快照写入、PIT 口径、研究隔离或任何模型/交易产物。
- Docker/app：该服务定向 pytest、ruff、mypy、compileall 通过；删除前已检索代码、测试、调度、UI、registry、manifest 和文档引用。

### 2026-09-06 低消费者对象保留决定

- `tools/checks/observe_trading_plan_risk.py` 已完成仓内、Windows Task Scheduler 和 `G:\gp` 外部编排检索，未发现自动消费者；因仍不能排除人工命令或未纳入仓库的外部作业，继续保留，不把“低消费者”误判为可删除。
- `runtime_data/tmp/weekly_s1_s3_readonly_probe_history` 当前为空且无现行消费者；目录删除仍属于对象级删除操作，未取得单独确认前保留。已退役探针不可恢复为正式入口。

### 2026-10-26 四个历史工具脚本安全退役

- 本节退役对象：原路径为 `tools/pytest/test_web_performance.ps1`、`tools/dev/dev_start.sh`、`tools/dev/prod_start.sh`、`tools/pytest/testing/analyze_contracts.sh`；归档副本见下文。
- 事实：四个文件原先被 Git 跟踪，但 `trad` 仓内源码、测试、文档、CI/Makefile、scheduler、UI 和 Windows Task Scheduler 均未发现消费者；对唯一需检查的项目 `G:\\gp\\trading_system` 的只读检索也未发现这四个脚本的调用。该项目仍有对 trad 行情和交易日历的只读数据引用，但不构成这些脚本的消费者。用户已确认仓库外没有人工引用。
- 状态：已先复制到 `backups/retired_tool_scripts_20261026/`，并记录 `manifest.json` 中的路径、字节数和 SHA-256；随后从原路径删除。它们不再是当前入口，不接入正式调度或交易链。`G:\\gp\\trading_system\\dingpan\\scripts\\etf_flow.ps1` 经只读核验没有计划任务消费者，独立项目由活动中的 `daily_review.ps1` 与 Tushare 抓取任务供给复盘；`config/etf_flow.json` 仍被活动生产者/消费者读取，不可随脚本退役。该脚本属于另一项目，本仓不作修改或删除。
- 验收与回滚：删除后必须复核仓内、`G:\\gp\\trading_system`、Windows Task Scheduler 和治理测试无残留引用；需要恢复时按 manifest 校验归档副本后恢复原路径。若发现消费者，先恢复对应文件，再重新评估，不改造为第二入口。
- 本次只影响四个无消费者工具脚本及其治理记录，不改变业务代码、数据、模型、registry/latest/history/manifest、账户、订单或调度行为。

### 2026-10-26 无消费者风险观察脚本安全退役

- `tools/checks/observe_trading_plan_risk.py` 只扫描既有 `reports/trader_plans` 的 `risk_hard_limits`，仓内仅被自身与 `mypy.ini` 命中；没有正式、研究、诊断、测试、scheduler、UI、registry、manifest、Windows 任务或 `G:\\gp\\trading_system` 消费者。用户已明确仓库外不存在人工引用。
- 它与仍受 `quality_governance_gate.py` 保护的 `tools/checks/run_trading_plan_risk_obs.py` 职责不同，但前者没有当前业务消费者或不可替代价值。已先复制到 `backups/retired_tool_scripts_20261026/observe_trading_plan_risk.py`，随后校验 SHA-256 并移除原文件；同步删除其独立 mypy 白名单项。归档副本只用于回滚，不是新入口。
- Docker/app 已完成 `--help`、单文件 mypy、仓库治理和 `git diff --check` 验证；生产计划、risk_hard_limits 计算、账户、订单、模型、registry/latest/history/manifest 和调度不变。回滚时按 manifest 校验归档副本后恢复文件并恢复 mypy 白名单，再重跑同一验证。
- `runtime_data/tmp/weekly_s1_s3_readonly_probe_history` 是空的非 Git 目录，对应探针代码、CLI、测试和自动入口已退役；本轮仅清理空目录并记录其退役，不保留误导性历史入口。brief/weekly 只读摘要是现有替代入口。
