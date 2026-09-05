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

### 2026-09-05 低风险零调用候选复核

- `tools/rl_training_schedule_audit_helpers.py::_safe_len` 与 `_safe_dict_float` 仅有定义，未列入 `__all__`，仓内脚本、服务、测试和文档均无调用证据；已删除。该清理不影响训练、模型产物或正式调度；相关调度边界测试和治理检查已复核通过。

### 2026-09-05 复杂度扫描复核

- Docker/app `tools/checks/complexity_analyzer.py --no-write` 扫描 883 个源码文件；结果仅用于选题，不写入 runtime_data，也不作为删除或拆分依据。
- 扫描显示高复杂度与重复率仍集中在多个正式业务和 UI 聚合模块；其中 `backtest/engine/real_daily_backtest.py::run_backtest` 继续属于高风险对象。本轮不改这些函数，避免用复杂度分数替代行为等价证据。
- Docker/app 架构快速检查仍为 8 个契约通过、0 个 import-linter 违规；治理门禁、相关单测、ruff、compileall 和 `git diff --check` 均通过。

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
