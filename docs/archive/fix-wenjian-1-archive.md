# 文件路径：docs/archive/fix-wenjian-1-archive.md
# 文件名：fix-wenjian-1-archive.md
# 文件职责：归档 tools 与生产大文件的 no-write 存活性分析、可退役复核流程与低风险拆分方案；当前实施以 README 点名的正式入口为准。

# tools 与生产大文件治理执行方案（历史归档）

## 结论小结（北京时间 2026-06-22 16:35）

- 本轮先做 no-write 治理分析，不修改业务代码，不删除脚本，不改变训练、诊断、selector、调度、模型产物、latest/history/manifest。
- 当前纳入治理的 7 个对象均有文档、测试或防回流护栏引用；不能仅因行数大直接退役。
- 真正可退役的对象更可能是文件内部的旧子能力、旧 wrapper、旧 monkeypatch 面或已无消费者的辅助函数；必须先做函数级消费者盘点。
- 保留入口的治理方向是先拆薄 CLI、参数、payload、report、只读路径解析、progress/context 组装等低风险壳层；不得碰正式训练语义、selector adopt/retrain、registry、manifest、订单、仓位、资金、正式调度入口。

## 1. 目标和非目标

### 1.1 目标

1. 先判断脚本和脚本内业务能力是否仍在发挥作用，避免治理本应退役的代码。
2. 对仍发挥作用的大脚本做低风险拆分，让主入口变薄、职责更清楚、测试更容易定位。
3. 对无消费者、无当前业务价值、已有替代入口的旧代码安排安全退役流程。
4. 每一批治理都必须可验证、可回滚、可解释，不靠人工感觉判断是否安全。

### 1.2 非目标

- 不追求机械降行数。
- 不一次性跨层重构。
- 不把 research / diagnostics 接入正式交易、训练、资金、订单、仓位或调度主链。
- 不修改正式训练参数、reward、observation、action、selector registry、模型产物、latest/history/manifest。
- 不用删除脚本来制造“瘦身效果”。

## 2. no-write 盘点结果

本节覆盖上一轮“第一到第四”优先级中已明确的 tools 大脚本和大 helper 治理对象，共 7 个文件；生产大文件治理对象见第 2.1 节之后。

| 对象 | 行数 | 入口形态 | 当前判断 | 不能直接退役的证据 | 治理方向 |
| --- | ---: | --- | --- | --- | --- |
| `tools/run_raw_intent_vs_formal_long_window_compare.py` | 2577 | CLI, 有 `main` | 保留，但需拆薄 | README、测试、zservices direct consumer guard、replay canonical guard 均引用；横跨 raw-intent 长窗研究回放、calendar、replay、offline eval | 先拆参数、runtime status、segment report、只读 summary |
| `tools/diagnostics/build_selection_score_saturation_diagnostics.py` | 2967 | 只读诊断 CLI | 保留，但需拆薄 | README 明确登记为 selector 分数饱和与 score-return 标定只读诊断；direct consumer guard 说明其依赖交易计划候选输入口径 | 先拆 score-return 只读统计、CSV/JSON report、summary 打印 |
| `tools/run_optuna_research_once.py` | 1878 | research CLI, 有 `_OptunaTrialLike` | 保留，不能接正式默认入口 | RL_TRAINING_GOVERNANCE 登记为 Optuna research 单次入口；training direct guard 允许其消费 `rl_training_runtime` | 先拆 objective snapshot、acceptance proxy、arg parser 和 report |
| `tools/run_rl_training_from_schedule.py` | 1558 | 正式训练 schedule CLI | 必须保留，禁止机械退役 | README 指定周期训练入口；PROJECT_CONTRACTS、MODEL_VERSION_REGISTRY、RL 文档和大量测试引用 | 只允许治理 args、payload、receipt、report 壳层 |
| `tools/stock_selector_quality_repair_flow_helpers.py` | 4672 | helper, 无 `main` | 保留，但需函数级瘦身 | selector repair flow 测试大量直接引用；training direct guard 允许其消费 LGBM runtime 和 selector quality service | 先拆 parser/kwargs、report builder、request context、只读 acceptance summary |
| `tools/rl_manual_compat_runtime_helpers.py` | 3648 | helper, 无 `main` | 保留，但需函数级瘦身 | 手工正式训练兼容入口相关；training direct guard 允许其消费 schedule 和 activity runtime；高预算训练测试大量引用 | 先拆 progress/context、terminal summary、report profile、兼容 wrapper 存活性 |
| `tools/rl_training_schedule_audit_helpers.py` | 2222 | helper, 无 `main` | 保留，但需继续收口 | local import 治理和 zservices governance 已记录；部分 replay backfill 已收口，plan generation/offline eval 直连仍有 allowlist | 先拆只读 audit summary、prewarm summary、style divergence report |

### 2.1 生产代码补充盘点

上一版治理对象全部是 `tools/`，这是因为当时问题入口是“tools 脚本体量过大”。这不代表生产代码没有大文件。no-write 粗扫显示，生产层同样有需要治理的大文件，但治理方式应单独分组，不能套用 tools 的“CLI thin wrapper”策略。

| 生产对象 | 行数 | 当前判断 | 推荐治理方式 |
| --- | ---: | --- | --- |
| `zservices/training/rl_training_runtime.py` | 3289 | 正式训练 runtime，风险高 | 单独 high-risk 任务；先拆只读 metadata/report/helper，不碰训练语义 |
| `zservices/training/lgbm_training_runtime.py` | 3182 | LGBM 训练 runtime，风险高 | 先拆参数解析、报告、样本统计 helper，不碰训练数据和模型产物 |
| `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py` | 3132 | selector SSOT dataset，风险高 | 先拆只读校验和数据统计，不改 schema/样本口径 |
| `zservices/trading/team_gate_long_window_compare_service.py` | 2991 | Team Gate 长窗 compare，风险高 | 先拆 report/diagnostics，不改 compare 决策口径 |
| `zservices/market_env/validation_report_service.py` | 2978 | validation report 汇总，已治理过动态加载风险 | 继续拆 public helper/report block，不恢复私有调用 |
| `zservices/preflight/formal_evidence_summary_rl_migration.py` | 2876 | preflight/evidence summary | 先拆只读 summary/report，不改正式证据口径 |
| `zui/pages/system_overview_page.py` | 3076 | UI 页面过厚 | 可低风险拆 view model/render helper，不改数据服务 |
| `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py` | 3009 | UI evidence renderer 过厚 | 可低风险拆 renderer section，不改底层业务数据 |

结论：生产代码需要治理，但应另开“生产大文件治理”批次，按 `zservices/training`、`zservices/trading`、`zservices/market_env`、`zui` 分域推进。不能和本文件的 tools 脚本退役流程混做，否则容易把正式训练、交易、数据契约误当成普通脚本瘦身。

### 2.2 生产大文件 no-write inventory（北京时间 2026-06-22 16:49）

本节补齐生产大文件的函数/方法级 no-write 分析。统计口径：扫描 README、docs、tests、tools、zservices、zui、config、CI 配置中的文本引用，并结合 AST 顶层函数/类/方法和文件内调用关系做粗分。该结果用于排序和规划，不得作为直接删除依据。

| 对象 | 定义数 | 零外部引用 | 零外部且无内部调用 | 仅测试外部引用 | 生产或文档引用 | 结论 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `zservices/training/rl_training_runtime.py` | 77 | 26 | 2 | 8 | 43 | 正式训练 runtime，不能按大文件治理；只能拆只读 metadata/report/env helper |
| `zservices/training/lgbm_training_runtime.py` | 53 | 37 | 7 | 8 | 8 | 训练实现集中；先复核 7 个疑似低引用定义，再拆 profile/report/sample-stat |
| `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py` | 64 | 41 | 0 | 9 | 14 | SSOT 数据集构建逻辑厚，但内部链路完整；先拆路径/统计/校验 helper |
| `zservices/trading/team_gate_long_window_compare_service.py` | 68 | 37 | 0 | 14 | 17 | Team Gate research compare 厚；先拆 progress/readout/report，不碰 compare 语义 |
| `zservices/market_env/validation_report_service.py` | 65 | 14 | 1 | 2 | 49 | validation report 聚合厚；已有动态加载风险治理基础，可继续拆公开 helper/report block |
| `zservices/preflight/formal_evidence_summary_rl_migration.py` | 6 | 0 | 0 | 0 | 6 | 只有 6 个顶层函数但 2876 行，说明单函数过长；先拆纯 summary builder |
| `zui/pages/system_overview_page.py` | 75 | 26 | 4 | 20 | 29 | UI 页面过厚；低风险拆 view model/readout loader/render section |
| `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py` | 69 | 32 | 0 | 1 | 36 | UI evidence renderer 过厚；低风险拆 evidence section renderer |

#### 2.2.1 疑似可退役或需复核的生产内部定义

以下只是优先复核清单，不是删除清单：

- `zservices/training/rl_training_runtime.py`
  - `_SeatPortfolioEnv._resolve_runtime_risk_params`
  - `_SeatPortfolioEnv._get_symbol_asset_risk_params`
  - 判断：属于训练 env 内部风险参数读取，名称贴近运行时风险，不得直接删；先确认是否经属性/动态路径调用。
- `zservices/training/lgbm_training_runtime.py`
  - `_SharedDatasetRequestLike`
  - `_EnsureStockBehaviorRangeReady`
  - `_safe_market_code`
  - `_build_feature_scope_tracking_by_trader`
  - `_normalise_ohlcv_df`
  - `_train_supervised_baseline_models`
  - `_train_lgbm_ranker_models_from_selection_history`
  - 判断：其中部分可能是旧 supervised baseline 或 protocol-like helper；删除前必须确认是否仍被旧测试、研究入口或 monkeypatch 使用。
- `zservices/market_env/validation_report_service.py`
  - `_rate_for_mask`
  - 判断：疑似纯统计 helper；若确实零消费者，可优先删除或并入调用点。
- `zui/pages/system_overview_page.py`
  - `_estimate_started_at_from_finish`
  - `_extract_turnover_cost_ratio_from_report`
  - `_find_active_training_task`
  - `_format_uptime`
  - 判断：UI helper 低风险，适合先确认是否还能由现有页面路径触发；若无消费者可退役。

#### 2.2.2 生产大文件为什么大

- `zservices/training/rl_training_runtime.py`：训练 env、训练执行、manifest/receipt、模型产物留痕、shadow observation、algo 选择都在同一 runtime 文件。
- `zservices/training/lgbm_training_runtime.py`：特征契约、样本权重、训练窗口、共享数据集、训练执行、旧 supervised baseline 同文件混合。
- `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`：数据源路径、快照读取、特征构造、label 诊断、Pandera 只读告警、cross-section iterator 同文件混合。
- `zservices/trading/team_gate_long_window_compare_service.py`：replay、selection、计划生成、离线评估、paper replay、readout/report 同文件混合。
- `zservices/market_env/validation_report_service.py`：多轴 validation、turning point、candidate summary、manifest payload、legacy export 安装同文件混合。
- `zservices/preflight/formal_evidence_summary_rl_migration.py`：函数数量少但单函数长，说明 summary payload 构造块过大。
- `zui/pages/system_overview_page.py`：数据读取、状态格式化、多个业务 readout、Streamlit render 同页混合。
- `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py`：多个 evidence section renderer 堆叠，适合按 section 拆。

#### 2.2.3 生产大文件治理原则

- 生产大文件治理优先拆“读”和“展示”，不先拆“决策”和“写入”。
- 允许先动：
  - report/readout/view model builder；
  - metadata payload builder；
  - 纯路径 resolver；
  - 纯统计 helper；
  - UI renderer section；
  - 测试只引用的低风险 helper。
- 暂停不动：
  - RL reward、observation、action、训练参数；
  - LGBM label、sample weight、feature contract、训练窗口；
  - SSOT dataset schema、字段名、样本选择；
  - Team Gate compare 决策、offline eval 口径、paper replay 语义；
  - validation 报告指标口径；
  - latest/history/manifest、模型产物、正式调度、资金、订单、仓位。

### 2.3 生产大文件分批治理规划

#### 生产第 0 批：疑似退役定义复核

目标：先确认生产文件里是否有能安全退役的内部定义，避免无效拆分。

执行：

1. 对 `2.2.1` 清单逐个做 Git 跟踪、文本引用、AST import/call、测试 monkeypatch、文档引用复核。
2. 若仅测试引用，优先判断测试是否应迁到公开入口。
3. 若零消费者且无动态调用，补 AST 防回流测试后删除。
4. 若触碰训练 env、LGBM、SSOT、Team Gate、validation 指标，默认不删，只记录原因。

验收：

- 每个疑似定义有“保留 / 删除 / 待迁移”结论。
- 不改业务语义。
- Docker/app 相关最小测试通过。

#### 生产第 0 批执行结果（北京时间 2026-06-22 16:55）

本批已执行 no-write 评估。结论：生产大文件同样没有大量可直接删除的废弃代码；真正的问题是巨型函数、巨型类和多个 readout/report/metadata 职责聚在一起。低风险治理应优先拆块和迁移展示/只读 helper，而不是删除核心实现。

| 对象 | 最大代码块 | 疑似可退役/需复核点 | 第 0 批结论 |
| --- | --- | --- | --- |
| `zservices/training/rl_training_runtime.py` | `_SeatPortfolioEnv` 1467 行；`run_scheduled_trader_rl_training_job` 853 行；`step` 383 行 | `_resolve_runtime_risk_params`、`_get_symbol_asset_risk_params` 零外部且粗扫未见直接内部调用；多处 env 私有方法仅测试引用 | 不直接删。训练 env 和训练入口过厚，先复核两个 risk params 方法，再拆 env helper / manifest metadata / report payload |
| `zservices/training/lgbm_training_runtime.py` | `_train_lgbm_ranker_models_from_ssot_daily_snapshots` 1045 行；旧 selection history 训练 250 行；supervised baseline 170 行 | `_SharedDatasetRequestLike`、`_safe_market_code`、`_build_feature_scope_tracking_by_trader`、`_normalise_ohlcv_df`、`_train_supervised_baseline_models`、`_train_lgbm_ranker_models_from_selection_history` 等需复核 | 有旧训练路径可疑点，但不能粗删。先确认旧 selection history / supervised baseline 是否还有研究或测试价值 |
| `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py` | `iter_ssot_cross_section_ranker_groups` 752 行；`build_ssot_ranker_datasets_shared_scan` 749 行 | 目录 resolver、Pandera alert、label stats 多为仅测试外部引用，但文件内链路完整 | 不建议删。应拆路径 resolver、stats accumulator、feature matrix builder，不改 schema/label |
| `zservices/trading/team_gate_long_window_compare_service.py` | `generate_team_gate_long_window_compare_report` 632 行；replay 166 行；selection 138 行 | 多个函数仅测试外部引用，但都是主 compare 链内部组成 | 不建议删。应拆 progress/readout/report，保留 Team Gate compare 语义 |
| `zservices/market_env/validation_report_service.py` | `generate_market_env_validation_report` 475 行；candidate window comparison 207 行；symbol report 134 行 | `_rate_for_mask` 是唯一零外部且粗扫未见直接内部调用点 | 可优先复核 `_rate_for_mask`。主治理应继续公开 helper 化 report block |
| `zservices/preflight/formal_evidence_summary_rl_migration.py` | `_build_rl_responsibility_migration_progress_summary` 2754 行 | 无疑似死代码；6 个函数均有生产或文档引用 | 典型单函数过长。必须拆 summary block，不应删除 |
| `zui/pages/system_overview_page.py` | `SystemOverviewPage` 1410 行；`_render_system_status` 1140 行；periodic workbench 232 行 | `_estimate_started_at_from_finish`、`_extract_turnover_cost_ratio_from_report`、`_find_active_training_task`、`_format_uptime` 需复核 | 最适合低风险治理。UI 读板/渲染可分 section 拆，先复核 4 个 helper |
| `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py` | `render_plan_evidence` 761 行；position sizing reason sheet 222 行 | `_humanize_position_sizing_mode` 仅测试外部引用 | 适合低风险拆 renderer section。先保留输出字段，拆 render_plan_evidence |

第 0 批后的直接删除预期很低：

- 可优先复核并可能删除/合并的点：`_rate_for_mask`、`system_overview_page.py` 4 个 UI helper、`lgbm_training_runtime.py` 的旧 supervised/selection-history 路径。
- 不应直接删除的点：训练 env 私有方法、Team Gate compare 内部函数、SSOT dataset 内部统计函数、preflight summary 函数。
- 原因：很多“仅测试外部引用”其实是文件内部主流程调用，只是外部消费者主要通过测试断言其行为；这不是死代码。

#### 生产 UI 批次执行结果（北京时间 2026-06-22 17:22）

- 已修复 `zui/page_factory.py` 页面切换容器隔离：当前页面整体在同一个可替换 page slot 内渲染，切换时先清空旧 slot，再渲染目标页面，避免赚钱诊断等长页面残留到交易计划或其他页面。
- 已补 `tests/unit/zui/test_page_factory_page_switch_placeholder.py`，锁定“先清空旧页面，再渲染新页面”的行为。
- 已安全退役 `zui/pages/system_overview_page.py` 中 4 个零消费者纯 UI helper：
  - `_estimate_started_at_from_finish`
  - `_extract_turnover_cost_ratio_from_report`
  - `_find_active_training_task`
  - `_format_uptime`
- 删除前已确认上述 4 个 helper 只有定义命中，无生产、测试或文档消费者；删除后补 `tests/unit/zui/test_system_overview_periodic_workbench.py::test_system_overview_retired_zero_consumer_helpers_stay_removed` 防止回流。
- 本批不改 zservices 数据服务、不改页面路由、不改交易计划字段、不改训练、selector、manifest/latest/history、调度、资金、订单或仓位。

#### 生产 UI 第 1 批续作执行结果（北京时间 2026-06-22 18:17）

- 已继续治理 `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py` 的 `render_plan_evidence` 巨型渲染函数。
- 本批只把“资金利用率与仓位上限 / 仓位预算”只读展示块抽成同文件私有 helper `_render_exposure_cash_utilization_summary`，并将原局部百分比格式化收口为 `_fmt_pct_metric`。
- 已补 `tests/unit/zui/test_trading_plan_page_evidence_renderers.py::test_render_plan_evidence_keeps_exposure_cash_utilization_readout`，锁定原有 UI 指标标签和值：
  - 有效目标总仓位上限；
  - 目标现金比例；
  - 单 Trader 最大订单数；
  - 目标总仓位、预算分配后总仓位、未分配预算。
- 本批不改 `render_plan_evidence` 对外入口、不改交易计划字段、不改底层交易计划数据读取、不改订单/仓位/资金、不改 `PositionSizing`、`Team Gate`、`TradingPolicy` 或正式调度语义。
- 相关 Docker/app 验证：`ruff` 通过；`tests/unit/zui/test_trading_plan_page_evidence_renderers.py` 与 `tests/unit/zui/test_light_formal_source_labels_guard.py` 共 9 个测试通过；`git diff --check` 无错误，仅有该文件 CRLF/LF 转换提示。

#### 生产第 1 批：UI 大文件低风险拆分

优先对象：

- `zui/pages/system_overview_page.py`
- `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py`

为什么先做：UI renderer 和 view model 主要是读与展示，业务伤害面低于训练/交易 runtime。

允许：

- 把 readout loader 拆到 `zui/pages/system_overview_*_helpers.py` 既有相邻 helper 或新 section helper。
- 把 evidence renderer 按 section 拆为独立 renderer helper。
- 保持页面入口和展示字段不变。

禁止：

- 改数据服务返回结构。
- 改 trading plan evidence 字段含义。
- 改 Streamlit 页面路由。

验证：

```bash
docker compose exec -T app sh -lc "cd /app && ruff check zui/pages/system_overview_page.py zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py <new-ui-helper-files>"
docker compose exec -T app sh -lc "cd /app && pytest --no-cov tests/unit/zui/test_system_overview_periodic_workbench.py tests/unit/zui/test_trading_plan_page_evidence_renderers.py tests/unit/test_system_overview_render_switch.py"
```

#### 生产第 2 批：validation report 继续公开 helper 化

优先对象：

- `zservices/market_env/validation_report_service.py`

允许：

- 拆 report block builder。
- 拆 candidate metric summary。
- 拆 source traceability review。
- 删除确认零消费者的 `_rate_for_mask`。

禁止：

- 改 validation 指标计算口径。
- 恢复动态 `exec(compile(...))` 或私有 `_xxx` 测试调用。
- 改 market-env manifest payload 字段。

验证：

```bash
docker compose exec -T app sh -lc "cd /app && ruff check zservices/market_env/validation_report_service.py <new-validation-helper-files>"
docker compose exec -T app sh -lc "cd /app && pytest --no-cov tests/unit/zservices/market_env/test_validation_report_service.py tests/unit/zservices/market_env/validation_report_service_extracted_tests.py tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py"
```

#### 生产第 2 批执行结果（北京时间 2026-06-22 18:22）

- 已安全退役 `zservices/market_env/validation_report_service.py::_rate_for_mask`。
- 删除前已确认：
  - `validation_report_service.py` 与相关测试均为 Git 跟踪文件；
  - 文本扫描只命中自身定义；
  - AST 扫描 `zservices/tests/tools/zui` 等 Python 文件仅发现自身定义，没有直接调用、属性访问、import-star、patch 或 monkeypatch 消费者。
- 已补 `tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_retired_validation_report_zero_consumer_helpers_stay_removed`，防止旧 helper 以定义或导出形式回流。
- 本批只删除未使用纯统计 helper，不改 validation 指标计算口径、不改 report payload 字段、不恢复动态 `exec(compile(...))` 或私有测试调用、不改 market-env manifest/latest/history。
- 相关 Docker/app 验证：`ruff` 通过；`validation_report_service_extracted_tests.py`、`test_validation_report_service.py`、`test_dynamic_exec_install_guard.py` 共 33 个测试通过；`git diff --check` 无错误，仅有相关文件 CRLF/LF 转换提示。

#### 生产第 3 批：preflight summary 单函数拆分

优先对象：

- `zservices/preflight/formal_evidence_summary_rl_migration.py`

允许：

- 把 `_build_rl_responsibility_migration_progress_summary` 内部纯 payload block 拆成私有纯函数。
- 补对应 summary 单测。

禁止：

- 改证据字段含义。
- 改正式 preflight pass/fail 口径。
- 改 migration 状态判断。

验证：

```bash
docker compose exec -T app sh -lc "cd /app && ruff check zservices/preflight/formal_evidence_summary_rl_migration.py"
docker compose exec -T app sh -lc "cd /app && pytest --no-cov tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py <formal-evidence-summary-related-tests>"
```

#### 生产第 3 批执行结果（北京时间 2026-06-22 18:32）

- 已继续治理 `zservices/preflight/formal_evidence_summary_rl_migration.py` 的巨型 `_build_rl_responsibility_migration_progress_summary`。
- 本批只把重复出现的 `priority_1_to_3_closure` 固定 summary block 抽成 `_build_priority_1_to_3_closure_summary`，并纳入 `SERVICE_EXPORT_NAMES`，保持旧命名空间安装后的解析能力。
- 已补 `tests/unit/test_formal_evidence_summary_service_overview_tail_tests.py::test_priority_1_to_3_closure_summary_keeps_training_contract_frozen`，锁定：
  - money behavior 仍只消费 `position_sizing / rebalance_scheduler`；
  - shared contract 仍保留 `effective_scores / ranked_symbols`；
  - training surface 仍冻结 `reward / observation / action_space / training_label`。
- 本批不改 `rl_responsibility_migration_progress_summary` 字段名、状态值、正式 preflight pass/fail 口径、latest/history/manifest、训练 reward/observation/action/training label、订单、仓位或资金。
- 相关 Docker/app 验证：`ruff` 通过；`test_formal_evidence_summary_service_overview_tail_tests.py` 与 `test_dynamic_exec_install_guard.py` 共 6 个测试通过；`git diff --check` 无错误，仅有相关文件 CRLF/LF 转换提示。

#### 生产第 4 批：training runtime 只读边界拆分

优先对象：

- `zservices/training/rl_training_runtime.py`
- `zservices/training/lgbm_training_runtime.py`

允许：

- 拆 manifest/report metadata builder。
- 拆 training profile 只读组装。
- 拆 progress/log payload。
- 复核并处理旧 supervised baseline 边界。

禁止：

- 改 reward、observation、action、训练参数。
- 改 LGBM label、sample weight、feature contract、训练窗口。
- 改模型保存、latest/history/manifest。
- 改失败回退策略。

验证：

```bash
docker compose exec -T app sh -lc "cd /app && ruff check zservices/training/rl_training_runtime.py zservices/training/lgbm_training_runtime.py <new-training-helper-files>"
docker compose exec -T app sh -lc "cd /app && pytest --no-cov tests/unit/test_run_rl_training_from_schedule.py tests/zservices/training/test_rl_training_runtime_runs.py tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py"
```

#### 生产第 5 批：SSOT dataset 只读 helper 拆分

优先对象：

- `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`

允许：

- 拆路径 resolver。
- 拆 Pandera readonly alert。
- 拆 label distribution / future return diag stats。
- 拆 feature coverage gate。

禁止：

- 改 dataset schema。
- 改 label 编码。
- 改 cross-section group 输出。
- 改样本过滤、交易日窗口、字段默认值。

验证：

```bash
docker compose exec -T app sh -lc "cd /app && ruff check zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py <new-ssot-helper-files>"
docker compose exec -T app sh -lc "cd /app && pytest --no-cov tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v5.py tests/unit/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_pandera.py tests/unit/zservices/training/test_feature_coverage_gate.py"
```

#### 生产第 6 批：Team Gate compare report/readout 拆分

优先对象：

- `zservices/trading/team_gate_long_window_compare_service.py`

允许：

- 拆 stage progress。
- 拆 full research compare readout。
- 拆 default plan trade evidence summary。
- 拆 order sensitivity summary。

禁止：

- 改 selection/replay 结果。
- 改 offline eval 和 policy compare 口径。
- 改 paper trading replay 语义。
- 改 scheduler 任务入口。

验证：

```bash
docker compose exec -T app sh -lc "cd /app && ruff check zservices/trading/team_gate_long_window_compare_service.py <new-team-gate-helper-files>"
docker compose exec -T app sh -lc "cd /app && pytest --no-cov tests/unit/zservices/test_team_gate_long_window_compare_service.py tests/tools/test_replay_weekly_stock_selection_history.py tests/unit/zservices/jobs/test_scheduler_team_gate_long_window_compare_task.py"
```

### 2.4 生产大文件治理后行数预估

| 范围 | 当前行数级别 | 合理治理后 | 判断 |
| --- | ---: | ---: | --- |
| UI 两个大文件 | 约 `6085` | `4200-5000` | 值得优先治理，风险低、可读性收益高 |
| validation + preflight summary | 约 `5854` | `4200-5000` | 值得治理，重点是公开 helper 和单函数拆块 |
| training 三个大文件 | 约 `9603` | `7800-9000` | 只能谨慎治理，行数下降不会很快 |
| Team Gate compare | 约 `2991` | `2400-2700` | 可治理 report/readout，但核心 compare 应接受现状 |

总体判断：生产大文件应继续治理，但不应以“压到某个固定行数”为目标。真正收益是降低正式链路文件的认知负担、把只读/展示/metadata 从决策和写入逻辑旁边拿开，并用测试证明业务语义不变。

#### 2.4.1 逐文件治理后行数评估

| 文件 | 当前行数 | 治理后合理主文件行数 | 总行数变化预期 | 是否继续治理 | 理由 |
| --- | ---: | ---: | ---: | --- | --- |
| `zservices/training/rl_training_runtime.py` | 3289 | `2400-2800` | 总量小降，部分迁到 helper | 继续，但低速谨慎 | 训练 env 和正式训练入口太集中；拆 metadata/report/env helper 有收益，但 reward/observation/action 必须接受现状 |
| `zservices/training/lgbm_training_runtime.py` | 3182 | `2200-2600` | 若旧 supervised 路径可退役，可能多降 `300-500` 行 | 继续 | 单个 SSOT 训练函数 1045 行，维护成本高；先复核旧训练路径，再拆 profile/sample/report |
| `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py` | 3132 | `2300-2600` | 总量小降，职责分散 | 继续，但不追求大幅降行 | 两个 750 行级核心函数过长；应拆 stats/path/feature builder，但 schema/label 口径要冻结 |
| `zservices/trading/team_gate_long_window_compare_service.py` | 2991 | `2300-2600` | 总量小降 | 继续有限治理 | report/readout/progress 可拆；compare、replay、offline eval 主语义应接受现状 |
| `zservices/market_env/validation_report_service.py` | 2978 | `2100-2400` | 中等下降 | 继续 | validation report 已有公开 helper 化基础；适合继续拆 report block 和 candidate summary |
| `zservices/preflight/formal_evidence_summary_rl_migration.py` | 2876 | `900-1300` | 主文件大降，但 helper 总量仍存在 | 强烈建议继续 | 一个函数 2754 行不可维护；拆成 summary block 几乎不改业务语义，收益高 |
| `zui/pages/system_overview_page.py` | 3076 | `1600-2200` | 主文件明显下降 | 强烈建议继续 | UI 读板和渲染堆叠，风险低、收益高；最适合先治理 |
| `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py` | 3009 | `1700-2200` | 主文件明显下降 | 强烈建议继续 | `render_plan_evidence` 761 行，按 evidence section 拆分收益高且业务风险低 |

#### 2.4.2 接受现状还是继续治理

- 应继续治理：
  - UI 两个大文件；
  - `formal_evidence_summary_rl_migration.py`；
  - `validation_report_service.py`。
- 应有限治理、接受核心复杂度：
  - `team_gate_long_window_compare_service.py`；
  - `stock_selection_lgbm_ranker_ssot_dataset_service.py`。
- 应谨慎治理、接受主链复杂度：
  - `rl_training_runtime.py`；
  - `lgbm_training_runtime.py`。

判断标准：

- 如果拆的是 UI/view model/report/metadata/path/stat helper，应继续治理。
- 如果拆到训练目标、样本口径、模型产物、manifest、Team Gate compare 决策、offline eval 口径，应接受现状或另开高风险任务。
- 治理完成后，主文件行数下降是附带收益；更重要的是让正式主链中的“读/写/决策/展示”边界清楚。

## 3. 当前是否还在发挥作用

### 3.1 仍在发挥作用的脚本

- `run_rl_training_from_schedule.py`：正式周期训练入口，仍是训练主链外壳。只能瘦身，不能退役。
- `run_raw_intent_vs_formal_long_window_compare.py`：raw-intent 与 formal 长窗研究对照入口，仍被测试和 replay 约束登记。可拆薄，但不能删除。
- `build_selection_score_saturation_diagnostics.py`：selector 分数饱和只读诊断入口，README 明确列为当前诊断工具。可拆薄，但不能删除。
- `run_optuna_research_once.py`：Optuna research-only 单次入口，仍用于研究参数搜索。可限制边界和瘦身，但不能接入正式默认训练，也不能直接退役。

### 3.2 仍在发挥作用的 helper

- `stock_selector_quality_repair_flow_helpers.py`：承载 selector repair flow 的大量可测 helper。当前不是废弃文件，但内部可能有旧兼容 wrapper 可退役。
- `rl_manual_compat_runtime_helpers.py`：承载手工正式训练兼容入口的 runtime helper。当前不是废弃文件，但内部“compat/private wrapper”需逐个盘点。
- `rl_training_schedule_audit_helpers.py`：承载训练 schedule 审计、输入一致性、prewarm 和 style divergence 等 helper。当前不是废弃文件。

### 3.3 初步可疑退役范围

以下不是立即删除清单，只是后续函数级盘点的优先方向：

- 名称含 `legacy`、`compat`、`deprecated`、`old`、`tmp`、`probe` 的函数或常量。
- 仅服务旧测试 monkeypatch 面、生产无消费者的 `_xxx` 私有 wrapper。
- 已被新 helper 完全替代，但旧入口仍留在同文件的单调用转发函数。
- 只负责打印过时文案、生成不再被文档引用报告字段的 report fragment。
- 只服务已退役 lane、已退役 D/R/S 轨、已删除 tmp 探针的残留函数。

### 3.4 文件内部能力粗分

这一步只做 no-write 粗分，不代表可以立即删除。后续真正删除前仍要按第 4 节逐项复核消费者。

| 对象 | 仍在发挥作用的能力 | 优先复核是否可退役的内部能力 |
| --- | --- | --- |
| `run_raw_intent_vs_formal_long_window_compare.py` | raw/formal 长窗 compare、frozen incumbents bootstrap、segment replay、snapshot aligned metrics、runtime state | 已有 reusable prepare segment report 是否存在旧格式残留；旧 stage resume 分支是否仍有测试/文档消费者；仅服务旧 stdout/stderr 布局的 helper |
| `build_selection_score_saturation_diagnostics.py` | effective/open interval/zscore scores、score-return 分层、calibration stability、plan stats、readiness、micro-turnover 只读评估 | 旧 score 预览字段、旧候选 lane preview、只用于打印但无测试断言的 summary fragment |
| `run_optuna_research_once.py` | Optuna research-only 调用、objective snapshot、formal quality guard、secondary acceptance proxy、hard prune | 旧 proxy score 字段、旧 acceptance report 字段、只为历史 JSON 兼容保留的解析分支 |
| `run_rl_training_from_schedule.py` | schedule 读取、trader lock、preflight、batch 执行、receipt、active training task、regression/smoke/formal 分支 | 纯 parser builder、纯 payload builder、可被 report helper 替代的重复 dict 组装；不得碰训练语义 |
| `stock_selector_quality_repair_flow_helpers.py` | selector repair 编排、paired control、factor matrix、quality report、acceptance/adopt report、shared dataset cache | 旧 report fragment、旧 CLI kwargs wrapper、仅服务旧 monkeypatch 面的 `_xxx` 转发函数 |
| `rl_manual_compat_runtime_helpers.py` | high budget progress、manual report、screening stage、paired diagnostic、active task runtime、preflight/pass failure 退出 | compat/private wrapper、重复 runtime patch dict builder、旧 terminal summary fragment、已迁消费者后的单调用转发 |
| `rl_training_schedule_audit_helpers.py` | training preflight、plan input consistency、OHLCV prewarm、role observation audit、style divergence、post eval review | 已有 canonical 替代的 replay/backfill 残留、旧 style divergence 字段、仅文档历史引用的 audit fragment |

## 4. 安全退役流程

每个疑似可退役脚本、函数或代码块必须按以下顺序执行。任何一步不清楚，停止删除，只做记录。

### 4.1 退役前 no-write 复核

1. 确认 Git 跟踪状态：
   - `git ls-files -- <path>`
   - `git status --short -- <path>`
2. 确认消费者：
   - `rg -n "<函数名|文件名|模块名>" README.md docs tests tools zservices zui config .github pyproject.toml`
   - 对 Python import 使用 AST 扫描，不只靠文本搜索。
3. 确认替代入口：
   - 替代入口必须已经存在，且在 README/docs/测试中能找到当前口径。
   - 如果替代入口只是计划中存在，不能删除。
4. 确认业务影响：
   - 是否影响正式训练、selector adopt/retrain、registry、manifest/latest/history、正式调度、订单、仓位、资金。
   - 任一命中即停止低风险退役，升级为高风险单独任务。
5. 确认测试覆盖：
   - 删除前必须有直接测试或 AST 防回流测试能证明旧入口不会被生产再引用。

### 4.2 退役执行规则

- 零消费者且有替代入口：可以删除，并补防回流测试。
- 只有测试消费者：优先迁测试到公开/canonical 入口；测试迁完再删除旧 wrapper。
- 有生产消费者：不得直接删除，先迁消费者。
- 承载真实 implementation：不得直接删除，先迁实现或迁消费者，再缩成 thin re-export，最后再退役。

### 4.3 回滚方式

- 未提交状态下：用本次补丁反向恢复被删除文件或函数，不使用 `git reset/checkout/clean/stash`。
- 若误删影响测试：立即恢复旧入口，并在治理记录中标记“不可低风险退役”。
- 若触碰业务语义：停止本批，回退代码组织改动，只保留 no-write 结论。

## 5. 推荐拆分结构

### 5.1 拆分原则

- 主 CLI 文件只保留：参数入口、主流程编排、退出码、少量顶层常量。
- 新 helper 只收纯函数、只读 report builder、payload builder、path resolver、context builder。
- 不把训练、selector、replay 的核心业务决策移到 tools 新模块里制造第二套主链。
- 外提后旧 import surface 如被测试依赖，短期可保留 thin wrapper，但必须登记删除窗口。

### 5.2 推荐模块命名

仅在确认需要新文件时使用，且新建代码文件必须带文件头：

- `tools/raw_intent_formal_compare_args.py`
- `tools/raw_intent_formal_compare_reports.py`
- `tools/diagnostics/selection_score_saturation_metrics.py`
- `tools/diagnostics/selection_score_saturation_reports.py`
- `tools/optuna_research_objective_helpers.py`
- `tools/rl_training_schedule_args.py`
- `tools/rl_training_schedule_reports.py`
- `tools/stock_selector_quality_repair_report_helpers.py`
- `tools/rl_manual_compat_progress_helpers.py`
- `tools/rl_training_schedule_audit_report_helpers.py`

这些是候选名，不是强制新增清单。若已有同类 helper，必须优先复用。

## 6. 分批治理顺序

### 第 0 批：函数级存活性 inventory

目标：找出“该退役的内部能力”，避免先拆本该删的代码。

执行：

1. 对 7 个文件输出顶层函数、类、常量清单。
2. 对每个函数做消费者扫描，分为：
   - 生产消费者；
   - 测试消费者；
   - 文档引用；
   - 仅文件内调用；
   - 零消费者。
3. 对零消费者函数标记：
   - 可删除；
   - 仅死代码但同文件风险高，暂缓；
   - 误判，动态调用或 monkeypatch 仍需要。
4. 产物只写本文件或专题文档的“已执行批次”段，不写长期 schema。

验收：

- 有函数级清单。
- 可删除候选都有替代入口或删除理由。
- 没有实际业务代码改动。

### 第 0 批执行结果（北京时间 2026-06-22 16:44）

本批已完成 no-write 函数级 inventory。结论：7 个目标文件当前没有“大量明显死函数”；多数函数要么被文件内部调用，要么有测试、文档或生产引用。可直接删除空间较小，主要治理价值来自拆薄职责块、减少单文件认知负担、把可测纯函数移到更清晰的位置。

| 对象 | 函数数 | 零外部引用 | 零外部且无直接内部调用 | 仅测试外部引用 | 生产或文档外部引用 | 第 0 批判断 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `tools/run_raw_intent_vs_formal_long_window_compare.py` | 77 | 55 | 0 | 5 | 17 | 无明显死函数；适合拆 segment/report/parser |
| `tools/diagnostics/build_selection_score_saturation_diagnostics.py` | 74 | 47 | 0 | 3 | 24 | 无明显死函数；适合拆 score-return/report/summary |
| `tools/run_optuna_research_once.py` | 21 | 13 | 0 | 2 | 6 | 无明显死函数；适合拆 objective/guard/report |
| `tools/run_rl_training_from_schedule.py` | 20 | 6 | 5 | 2 | 12 | 5 个 arg builder 属 tuple 间接调用，不应按死代码删除 |
| `tools/stock_selector_quality_repair_flow_helpers.py` | 142 | 59 | 0 | 7 | 76 | 无明显死函数；测试直接覆盖多，优先拆 report/context |
| `tools/rl_manual_compat_runtime_helpers.py` | 129 | 12 | 0 | 2 | 115 | 外部引用非常多，不能粗删；优先迁兼容 wrapper 消费者 |
| `tools/rl_training_schedule_audit_helpers.py` | 78 | 25 | 1 | 0 | 53 | `_selected_schedule_lanes` 需单独复核，其他不宜直接删 |

注意：本统计是文本和 AST 粗扫，只能用于排序，不能作为删除依据。删除前仍必须按第 4 节逐项确认 Git 跟踪、消费者、替代入口、测试和回滚方式。

### 第 0 批后的行数预估

当前 7 个 tools 目标合计约 `19522` 行。基于第 0 批结果，合理预期如下：

| 治理阶段 | 预估总行数 | 说明 |
| --- | ---: | --- |
| 仅删除明显无用内部函数 | `19000-19500` | 直接可删空间很小，因为没有大量死函数 |
| 完成 parser/payload/report/context 拆薄 | `16000-17500` | 总行数未必大幅下降，但单个主文件会明显变薄 |
| 完成多批 wrapper 消费者迁移和重复 report 合并 | `14500-16500` | 需要更多测试迁移，收益主要是可维护性 |
| 继续压到 `12000` 以下 | 不建议作为近期目标 | 会开始触碰训练、selector、replay、registry 等高风险语义，投入和风险明显升高 |

判断：这批大文件之所以大，主要不是废弃代码堆积，而是研究诊断、正式训练外壳、selector repair、report/receipt/progress、兼容测试面长期叠加在同一文件。近期应继续治理，但目标应是“主入口变薄、职责边界变清、测试可定位”，不是强行把总行数砍半。

### 第 1 批：退役零消费者旧子能力

优先范围：

- 已无任何消费者的旧 wrapper。
- 旧测试 monkeypatch 面迁移后留下的空壳。
- 已被防回流测试覆盖的 tmp/probe 残留引用。

禁止范围：

- `run_rl_training_from_schedule.py::main`
- `run_scheduled_trader_rl_training_job` 调用参数语义
- selector retrain/adopt/registry/manifest 相关函数
- 任何 latest/history/manifest 写入

验收：

- 删除清单明确。
- 防回流测试明确。
- 相关单测通过。

#### tools 第 1 批执行结果（北京时间 2026-06-22 17:29）

- 已安全退役 `tools/rl_training_schedule_audit_helpers.py::_selected_schedule_lanes`。
- 删除前已确认：
  - `tools/rl_training_schedule_audit_helpers.py`、`tests/tools/test_tools_large_file_governance.py` 与本文档均为 Git 跟踪文件；
  - AST 扫描全仓 Python 仅发现该名称存在于自身文件的 `__all__` 字符串，没有直接导入、属性访问、import-star、patch 或 monkeypatch 消费者；
  - 文本扫描只命中本文档和自身定义/导出；
  - 该 helper 只是未被调用的 lane dict 聚合函数，现有调用点仍直接使用 `_normalize_optimization_lane` 或各自的 lane 判断，不需要替代生产入口。
- 已从 `__all__` 移除该名称并删除函数定义。
- 已补 `tests/tools/test_tools_large_file_governance.py::test_retired_rl_training_schedule_audit_helpers_stay_removed`，防止该旧 helper 以定义或导出形式回流。
- 本批不改 CLI 参数、返回码、训练 schedule 读取、preflight 口径、写盘路径、manifest/latest/history、模型产物、正式调度、资金、订单或仓位。
- 回滚方式：如后续发现隐藏消费者，不使用破坏性 Git 操作，按本次补丁反向恢复 `__all__` 项和函数定义，并移除防回流断言。

### 第 2 批：CLI 参数和 kwargs 拆薄

优先对象：

- `run_rl_training_from_schedule.py` 的 `_add_training_schedule_*` 和 `_build_parser`
- `run_raw_intent_vs_formal_long_window_compare.py` 的 `_build_arg_parser`
- `build_selection_score_saturation_diagnostics.py` 的 `_parse_args`
- `run_optuna_research_once.py` 的 `main` 里 parser 片段
- `stock_selector_quality_repair_flow_helpers.py` 的 `_build_parser`、`_build_selector_repair_cli_kwargs`

要求：

- 参数名、默认值、help、返回码不变。
- 新 helper 只做 parser 构造或 kwargs 构造。
- 旧入口保留调用，减少 monkeypatch 破坏。

### 第 3 批：report/payload/summary 拆薄

优先对象：

- `run_raw_intent_vs_formal_long_window_compare.py` 的 runtime status、segment report、snapshot summary。
- `build_selection_score_saturation_diagnostics.py` 的 plan stats、readiness、score-return summary、print summary。
- `run_optuna_research_once.py` 的 objective snapshot、formal quality guard、secondary acceptance proxy。
- `run_rl_training_from_schedule.py` 的 receipt、batch record、style divergence/regression report。
- `stock_selector_quality_repair_flow_helpers.py` 的 acceptance summary、delivery fields、report payload。
- `rl_manual_compat_runtime_helpers.py` 的 terminal summary、progress payload、failure report。
- `rl_training_schedule_audit_helpers.py` 的 preflight summary、prewarm summary、style divergence report。

要求：

- 输出字段、排序、路径、默认值不变。
- 只拆纯计算和纯组装，不改变是否写盘。
- 写盘函数如要移动，必须单独高风险评估。

#### tools 第 3 批执行结果（北京时间 2026-06-22 18:31）

- 已治理 `tools/diagnostics/build_selection_score_saturation_diagnostics.py` 的 stdout summary/report 壳层。
- 本批将 `_print_summary` 内的摘要行构造拆成纯 helper `_build_summary_lines`，`_print_summary` 仅负责逐行打印，CLI 输出顺序和值保持不变。
- 已补 `tests/tools/test_build_selection_score_saturation_diagnostics.py::test_build_summary_lines_keeps_readonly_stdout_contract`，锁定：
  - `diagnostics_only true`；
  - snapshot / plan / default_plan / forward / score-return calibration 摘要；
  - stable trader 的 snapshot 与 plan_signal 行；
  - “不改 selector registry、RL latest/history/manifest、订单、仓位或正式计划”只读边界提示。
- 本批不改 `build_report`、不改 score-return 评估口径、不改隔离候选计划 diff 写盘路径、不改 selector registry、模型 latest/history/manifest、订单、仓位或正式交易计划。
- 相关 Docker/app 验证：`ruff` 通过；`test_build_selection_score_saturation_diagnostics.py`、`test_tools_large_file_governance.py`、`test_trading_direct_consumer_guard.py` 共 9 个测试通过；`git diff --check` 通过。

#### tools 第 4 批执行结果（北京时间 2026-06-22 18:35）

- 已治理 `tools/run_raw_intent_vs_formal_long_window_compare.py` 的 compare fingerprint 输入组装。
- 本批 no-write 复核结论：该 CLI 仍被 README、evaluation howto、标准入口、replay canonical guard、direct consumer guard 和工具测试引用，不能退役；只能拆薄只读 payload/context 壳层。
- 本批将 `main()` 内的 `compare_identity` 字段组装抽成纯 helper `_build_compare_identity`，让缓存 fingerprint、续跑 sandbox 和 frozen incumbents bootstrap 的输入口径集中可测。
- 同批将占锁时的 busy 状态输出组装抽成纯 helper `_build_busy_payload`，`main()` 只负责检测锁、打印 JSON 和返回码，运行状态字段保持不变。
- 已补 `tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py::test_build_compare_identity_keeps_fingerprint_inputs`，锁定 start/end、snapshot root、trader types、segment mode、prepare mode、initial cash、frozen raw root 和 bootstrap mode/source 等 fingerprint 字段。
- 已补 `tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py::test_build_busy_payload_keeps_runtime_status_contract`，锁定 busy 状态、输入字段、lock path、runtime status path、既有运行状态读取和 `facts_only`。
- 自动纠偏：Docker/app 测试收集暴露 `tools/run_raw_intent_vs_formal_long_window_compare.py` 与 `tools/diagnostics/build_research_account_snapshots.py` 仍导入已退役的 `zservices.trading.max_position_size_offline_compare_service._build_research_account_snapshots`。当前 canonical 公开入口是 `build_research_account_snapshots`，已迁移两个 tools 消费者；`run_raw...` 仅在本文件内保留 `_build_research_account_snapshots` 别名以维持既有 monkeypatch 测试面，不恢复 zservices 私有 wrapper。
- 已补 `tests/tools/test_tools_large_file_governance.py::test_tools_do_not_reimport_retired_private_zservices_symbols`，防止 tools 重新导入该退役私有符号。
- 本批不改 CLI 参数、不改默认值、不改 compare 模式、不改 runtime status 路径、不改 sandbox 输出路径、不改 replay/offline eval/paper trading 语义，不写正式 latest/history/manifest。
- 相关 Docker/app 验证：`ruff` 通过；`test_run_raw_intent_vs_formal_long_window_compare.py`、`test_tools_large_file_governance.py`、`test_trading_direct_consumer_guard.py` 共 23 个测试通过；`git diff --check` 通过。
- 回滚方式：如后续发现 helper 抽取影响续跑 fingerprint，不使用破坏性 Git 操作，按本批补丁反向恢复 `main()` 内联组装，并移除新增测试。

#### tools 第 5 批执行结果（北京时间 2026-06-22 18:46）

- 已继续治理 `tools/run_raw_intent_vs_formal_long_window_compare.py` 的 runtime/result payload 壳层。
- 本批 no-write 复核结论：候选块只负责 `main()` 中的运行状态 JSON 与最终结果 `inputs` 组装，不涉及 replay、offline eval、paper trading、adapter、compare 计算或写盘路径。
- 已将初始 runtime status payload 抽成 `_build_initial_runtime_state`，把 `status/phase/pid/lock_path/sandbox_root/snapshot_root/compare_fingerprint/inputs/facts_only` 字段集中可测。
- 已将最终输出的 `inputs` 字段抽成 `_build_result_inputs`，保持 start/end、snapshot/sandbox root、trader types、compare/resume mode、segment mode、prepare mode、initial cash、request source、fingerprint、frozen raw root 和 bootstrap source/mode 不变。
- 已补 `tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py::test_build_initial_runtime_state_keeps_runtime_contract` 与 `test_build_result_inputs_keeps_output_contract`。
- 本批不改 CLI 参数、不改默认值、不改 runtime status 路径、不改 sandbox 输出路径、不改 replay/offline eval/paper trading/compare 语义，不写正式 latest/history/manifest。
- 相关 Docker/app 验证：`ruff` 通过；`test_run_raw_intent_vs_formal_long_window_compare.py`、`test_tools_large_file_governance.py`、`test_trading_direct_consumer_guard.py` 共 25 个测试通过；`git diff --check` 通过。

#### tools 第 6 批执行结果（北京时间 2026-06-22 18:48）

- 已继续治理 `tools/run_raw_intent_vs_formal_long_window_compare.py` 的最终结果 `window` 摘要壳层。
- 本批将交易日/快照日窗口摘要抽成 `_build_window_summary`，只汇总 `calendar_trading_day_count/calendar_first_day/calendar_last_day/snapshot_day_count/snapshot_first_day/snapshot_last_day`。
- 已补 `tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py::test_build_window_summary_keeps_output_contract`，锁定该只读输出字段。
- 本批不改交易日解析、不改 snapshot 收集、不改 compare 计算、不改 sandbox 输出路径，不写正式 latest/history/manifest。
- 相关 Docker/app 验证：`ruff` 通过；`test_run_raw_intent_vs_formal_long_window_compare.py`、`test_tools_large_file_governance.py`、`test_trading_direct_consumer_guard.py` 共 26 个测试通过；`git diff --check` 通过。

#### tools 第 7 批执行结果（北京时间 2026-06-22 18:50）

- 已继续治理 `tools/run_raw_intent_vs_formal_long_window_compare.py` 的最终结果 `compare_plan_roots` 与 `diagnostics` 壳层。
- 本批 no-write 复核结论：两个候选块只负责最终 JSON 读板字段，不控制 replay、adapter、offline eval、paper trading 或 compare 执行，也不写正式产物。
- 已将 `compare_plan_roots` 抽成 `_build_compare_plan_roots_payload`，保持 formal resolved root、raw root、adapter summary、raw root source/validation、frozen incumbents 和 initial account snapshot path 字段不变。
- 已将最终 `diagnostics` 抽成 `_build_result_diagnostics_payload`，保持 resume mode、formal generation blockers、round2 snapshot build monitor、lock/runtime status path，并继续合并 compare 结果里的 diagnostics。
- 已补 `tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py::test_build_compare_plan_roots_payload_keeps_output_contract` 与 `test_build_result_diagnostics_payload_keeps_output_contract`。
- 本批不改 compare 计算、不改 sandbox 输出路径、不改 runtime status 路径、不写正式 latest/history/manifest。
- 相关 Docker/app 验证：`ruff` 通过；`test_run_raw_intent_vs_formal_long_window_compare.py`、`test_tools_large_file_governance.py`、`test_trading_direct_consumer_guard.py` 共 28 个测试通过；`git diff --check` 通过。

#### tools 第 8 批执行结果（北京时间 2026-06-22 18:53）

- 已继续治理 `tools/run_raw_intent_vs_formal_long_window_compare.py` 的最终结果 `round1/round2/formal/raw` 输出壳层。
- 本批 no-write 复核结论：这些候选块只读取已完成的 replay/paper/compare 结果并组装最终 JSON，不控制 replay、adapter、offline eval、paper trading 或 compare 执行。
- 已将 `round1` 输出抽成 `_build_round1_payload`，保持 replay、plan root、paper metrics 和 paper payload path 字段不变；其中 `paper_metrics` 继续复用原 `_extract_metrics` 口径。
- 已将 `round2` 输出抽成 `_build_round2_payload`，保持 snapshot build、replay 和 plan root 字段不变。
- 已将 `formal/raw` 输出抽成 `_build_compare_side_payload`，保持 metrics 与 report 字段不变，并保留原 `report` 非 dict 时回退 `{"status": "error"}` 的语义。
- 已补 `tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py::test_build_round_payloads_keep_output_contract` 与 `test_build_compare_side_payload_keeps_report_fallback`。
- 本批不改 compare 计算、不改 replay/offline eval/paper trading 语义、不改 sandbox 输出路径、不写正式 latest/history/manifest。
- 相关 Docker/app 验证：`ruff` 通过；`test_run_raw_intent_vs_formal_long_window_compare.py`、`test_tools_large_file_governance.py`、`test_trading_direct_consumer_guard.py` 共 30 个测试通过；`git diff --check` 通过。

#### tools 第 9 批执行结果（北京时间 2026-06-22 18:56）

- 已治理 `tools/diagnostics/build_selection_score_saturation_diagnostics.py` 的 `build_report()` 顶层 payload 壳层。
- 本批 no-write 复核结论：候选块只组织已经算出的 snapshot/plan/default-plan/score-return 诊断结果，不改分数统计、score-return 标定、candidate diff、readiness 或 formal review 逻辑。
- 已将报告输入字段抽成 `_build_report_inputs`，保持 snapshot root、plan root、extra plan roots、reset archive、recursive extra root、forward return、stock daily root、horizon、min samples、cost floor、max snapshots 和 max plan days 字段不变。
- 已将顶层报告 dict 抽成 `_build_report_payload`，保持 schema/status/diagnostics_only/no_behavior_change、各诊断块、formal score change review、candidate diff precheck、readiness、interpretation 和 forbidden reads 不变。
- 已补 `tests/tools/test_build_selection_score_saturation_diagnostics.py::test_build_report_inputs_keeps_output_contract` 与 `test_build_report_payload_keeps_readonly_top_level_contract`。
- 本批不改 selector registry、不改 RL latest/history/manifest、不改订单/仓位/正式计划、不改 score-return 计算或候选计划 diff 写盘路径。
- 相关 Docker/app 验证：`ruff` 通过；`test_build_selection_score_saturation_diagnostics.py`、`test_tools_large_file_governance.py`、`test_trading_direct_consumer_guard.py` 共 12 个测试通过；`git diff --check` 通过。

#### tools 第 10 批执行结果（北京时间 2026-06-22 18:58）

- 已继续治理 `tools/diagnostics/build_selection_score_saturation_diagnostics.py` 的报告只读说明块。
- 本批 no-write 复核结论：`interpretation` 和 `forbidden_reads` 只用于人读报告解释，不参与分数统计、score-return 标定、candidate diff、readiness、formal review 或任何写盘。
- 已将 `interpretation` 抽成 `_build_report_interpretation`，保持 raw/effective/open interval/micro-turnover/score-return 读法、`formal_behavior_changed=False` 和 `recommended_next_action` 不变。
- 已将 `forbidden_reads` 抽成 `_build_report_forbidden_reads`，保持“不得读作 selector adopt 证据、订单/仓位变化、RL reward/observation/action/training label 变化”的红线不变。
- 已补 `tests/tools/test_build_selection_score_saturation_diagnostics.py::test_build_report_readonly_guidance_blocks_behavior_reads`。
- 本批不改 selector registry、不改 RL latest/history/manifest、不改订单/仓位/正式计划、不改 score-return 计算或候选计划 diff 写盘路径。
- 相关 Docker/app 验证：`ruff` 通过；`test_build_selection_score_saturation_diagnostics.py`、`test_tools_large_file_governance.py`、`test_trading_direct_consumer_guard.py` 共 13 个测试通过；`git diff --check` 通过。

#### tools 第 11 批执行结果（北京时间 2026-06-22 19:00）

- 已继续治理 `tools/diagnostics/build_selection_score_saturation_diagnostics.py` 的 readiness 状态选择逻辑。
- 本批 no-write 复核结论：`_build_readiness` 只产生只读诊断状态、原因和下一步建议，不改正式 TradingPolicy、selector、订单、仓位或任何写盘。
- 已将 hysteresis readiness 的状态/原因选择抽成 `_resolve_hysteresis_readiness_status`，保持无样本、forward 弱、small-gap、证据不足四个分支的状态和原因不变。
- 已将 readiness 的 `next_action` 映射抽成 `_readiness_next_action`，保持 shadow design、cost coverage review、keep monitoring 三类建议不变。
- 已补 `tests/tools/test_build_selection_score_saturation_diagnostics.py::test_resolve_hysteresis_readiness_status_keeps_branch_contract` 与 `test_readiness_next_action_keeps_status_mapping`。
- 本批不改 selector registry、不改 RL latest/history/manifest、不改订单/仓位/正式计划、不改 score-return 计算或候选计划 diff 写盘路径。
- 相关 Docker/app 验证：`ruff` 通过；`test_build_selection_score_saturation_diagnostics.py`、`test_tools_large_file_governance.py`、`test_trading_direct_consumer_guard.py` 共 15 个测试通过；`git diff --check` 通过。

#### tools 第 12 批执行结果（北京时间 2026-06-22 19:03）

- 已继续治理 `tools/diagnostics/build_selection_score_saturation_diagnostics.py` 的 plan stats 中 `micro_turnover` summary 壳层。
- 本批 no-write 复核结论：该块只读取 `_collect_plan_micro_turnover_pairs` 已写入的统计字段，做 median/rate/preview 组装；不改变配对样本收集、阈值、正式计划或任何写盘。
- 已将 `micro_turnover` 子字典抽成 `_summarize_micro_turnover_stats`，保持 pair count、missing score count、gap median/min/rate、negative gap、near full score count、cost coverage 说明和 samples preview 截断规则不变。
- 已补 `tests/tools/test_build_selection_score_saturation_diagnostics.py::test_summarize_micro_turnover_stats_keeps_output_contract`。
- 本批不改 selector registry、不改 RL latest/history/manifest、不改订单/仓位/正式计划、不改 score-return 计算或候选计划 diff 写盘路径。
- 相关 Docker/app 验证：`ruff` 通过；`test_build_selection_score_saturation_diagnostics.py`、`test_tools_large_file_governance.py`、`test_trading_direct_consumer_guard.py` 共 16 个测试通过；`git diff --check` 通过。

#### `build_selection_score_saturation_diagnostics.py` 当前收口状态（北京时间 2026-06-22 19:05）

- 当前状态：已完成一轮低风险 report/readiness/summary 壳层治理，可暂时接受现状。
- 已完成拆薄范围：
  - stdout summary：`_build_summary_lines`；
  - `build_report()` 顶层 inputs/payload：`_build_report_inputs`、`_build_report_payload`；
  - 只读解释与禁止误读边界：`_build_report_interpretation`、`_build_report_forbidden_reads`；
  - readiness 状态选择：`_resolve_hysteresis_readiness_status`、`_readiness_next_action`；
  - plan stats 的 `micro_turnover` summary：`_summarize_micro_turnover_stats`。
- 保留不继续机械拆的范围：
  - score-return 统计、calibration stability、candidate lane preview、candidate plan diff precheck、隔离候选计划生成前置检查。
- 保留原因：
  - 这些范围虽然仍有体量，但更接近诊断算法、候选计划 diff 边界或只读实验口径；继续拆分需要逐段证明不会改变 score-return、candidate diff、formal signoff 或隔离输出路径。
  - 当前低风险收益已主要兑现：报告输出字段、readiness、summary 和只读边界已有直接测试保护。
- 后续条件：
  - 只有在需要改 score-return / candidate diff 时，再单独 no-write 复核并拆相邻纯函数。
  - 禁止为了降行数继续拆到 selector registry、正式计划、RL latest/history/manifest、订单或仓位相关边界。

### 第 4 批：只读路径解析和 context 拆薄

优先对象：

- 只读 path resolver。
- lock/status path builder。
- report root resolver。
- progress/context dataclass 或 dict builder。

要求：

- 不改变落盘路径。
- 不改变 runtime_data、reports、config、模型产物目录。
- 不提前 import heavy training service。

### 第 5 批：direct consumer 收口

优先对象：

- readout / diagnostics / research sandbox 消费者。
- 已有 canonical 入口的 replay/readout 边界。

要求：

- 只迁低风险导入面。
- 不碰交易主链、训练主链、正式调度、资金、订单、仓位。
- 同步 AST guard allowlist，确保新消费者不再扩散底层 service 直连。

### 第 6 批：保留 wrapper 的退役窗口

执行：

1. 对本轮保留的 thin wrapper 建清单。
2. 标记保留原因：
   - 测试 monkeypatch 面；
   - 外部 CLI import surface；
   - 文档仍引用；
   - 暂无 canonical 替代。
3. 下一批优先迁消费者，迁完再删除 wrapper。

验收：

- wrapper 只能 docstring、import、re-export、简单委托。
- 不允许 wrapper 内继续新增业务逻辑。

## 7. 每个对象的具体治理建议

### 7.1 `run_raw_intent_vs_formal_long_window_compare.py`

- 当前作用：raw-intent 与 formal 长窗只读研究对照。
- 不可退役原因：replay、calendar、offline eval 依赖明确，测试覆盖较多。
- 先拆：
  - parser；
  - runtime status；
  - segment payload/stdout/stderr path；
  - snapshot aligned summary；
  - reusable prepare segment report。
- 暂不拆：
  - replay 调用；
  - current incumbents 冻结口径；
  - compare 主流程；
  - 任何正式写盘语义。

### 7.2 `build_selection_score_saturation_diagnostics.py`

- 当前作用：selector 分数饱和、score-return 标定、候选计划差异只读诊断。
- 不可退役原因：README 当前入口明确，且只读边界清楚。
- 先拆：
  - score-return 统计纯函数；
  - calibration stability summary；
  - plan stats/readiness；
  - print summary。
- 暂不拆：
  - trading plan candidate 输入口径；
  - 任何正式 selector 分数修改；
  - registry 或模型产物写入。

### 7.3 `run_optuna_research_once.py`

- 当前作用：Optuna research-only 单次参数搜索入口。
- 不可退役原因：RL governance 文档登记为 research sandbox，测试和 guard 仍识别。
- 先拆：
  - `_extract_objective_snapshot`；
  - formal quality guard 计算；
  - secondary acceptance proxy；
  - parser 和 JSON 输出。
- 暂不拆：
  - `run_rl_optuna_research` 调用语义；
  - hard prune 业务阈值；
  - research-only 边界。

#### `run_optuna_research_once.py` 当前暂停壳层治理状态（北京时间 2026-06-22 19:06）

- 当前状态：暂停在本 goal 内继续做普通 parser/report 壳层治理。
- no-write 复核结论：
  - `tools/run_optuna_research_once.py`、`tests/tools/test_run_optuna_research_once_tail_objective_tests.py`、`tests/tools/test_run_optuna_research_once_tail_tests.py` 当前已有实质脏改；
  - 现有改动新增 `formal_money_primary_v1/formal_money_hold_primary_v1` 下 severe after-fee + fill collapse hard prune；
  - 该改动影响 research objective / secondary acceptance / hard prune 语义，不是单纯 parser/report/payload 拆薄。
- 暂停原因：
  - 继续在同文件叠加壳层治理，会混淆“大文件治理”与“研究目标门禁语义变更”的验证边界；
  - 该文件涉及 RL research-only 训练搜索，虽然不写正式 latest/history/manifest，但仍需要单独确认 objective、prune、best trial selection 和测试期望。
- 后续处理：
  - 先把当前 hard prune 改动作为独立语义批次完成验证；
  - 验证通过并稳定后，再回到 parser/report 壳层拆薄；
  - 本 goal 内不得为了降行数改 objective 权重、hard prune 阈值、secondary acceptance 语义或训练调用边界。

### 7.4 `run_rl_training_from_schedule.py`

- 当前作用：正式周期训练 schedule CLI。
- 不可退役原因：README、PROJECT_CONTRACTS、MODEL_VERSION_REGISTRY 和测试均把它作为正式训练入口。
- 先拆：
  - `_add_training_schedule_*`；
  - receipt/batch payload；
  - style divergence/report builder；
  - regression report 只读组装。
- 暂不拆：
  - formal/smoke/regression 行为差异；
  - preflight block；
  - parallel/serial batch 执行顺序；
  - `run_scheduled_trader_rl_training_job` 参数语义；
  - manifest/latest/history。

### 7.5 `stock_selector_quality_repair_flow_helpers.py`

- 当前作用：selector quality repair flow helper。
- 不可退役原因：大量 selector repair 测试直接引用，仍消费 LGBM runtime 和 stock selection quality service。
- 先拆：
  - parser/CLI kwargs；
  - experiment accounting 文案；
  - acceptance summary；
  - report payload；
  - request context。
- 暂不拆：
  - retrain；
  - adopt；
  - factor matrix current production；
  - registry/manifest；
  - shared dataset cache 的写入和清理语义。

#### `stock_selector_quality_repair_flow_helpers.py` CLI parser 壳层治理结果（北京时间 2026-06-22 19:15）

- 本批 no-write 复核结论：该文件当前 Git 已跟踪且未脏；`run_stock_selector_quality_repair.py` 通过旧 `_build_parser` 入口消费 parser，测试已锁定默认值和 CLI 参数映射。
- 已将 `_build_parser` 中混合的参数声明拆为同文件内部 helper：
  - `_add_selector_repair_core_cli_args`
  - `_add_selector_repair_retrain_experiment_cli_args`
  - `_add_selector_repair_feature_experiment_cli_args`
  - `_add_selector_repair_label_experiment_cli_args`
  - `_add_selector_repair_retrain_control_cli_args`
  - `_add_selector_repair_maintenance_cli_args`
- 本批只整理 CLI 参数声明结构；后续同批继续把 feature experiment 参数和 label experiment 参数拆为独立内部 helper，不改参数名、默认值、choices、action、返回码、写盘路径、训练参数、selector retrain/adopt、registry、manifest/latest/history 或 factor matrix current production。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_stock_selector_quality_repair_parser_group_helpers_stay_internal`，确认新增分组 helper 不暴露到旧 CLI 兼容面，避免把内部拆分误当成新的公共 API。
- 回滚方式：还原 `tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本节记录即可；不涉及 runtime 数据或模型产物回滚。

#### `stock_selector_quality_repair_flow_helpers.py` experiment accounting 壳层治理结果（北京时间 2026-06-22 19:20）

- 本批 no-write 复核结论：`_build_experiment_accounting` 属于 selector repair report 的实验归因摘要，只读组装 label/factor/scope 变化说明，不执行 retrain、adopt、registry、manifest 或 factor matrix current production。
- 已将重复的 scope delta trader 提取逻辑抽成 `_collect_scope_delta_traders`，保持排序和 `_scope_node_has_delta` 判定口径不变。
- 后续同批继续将 label / feature-set experiment 输入归一化抽成 `_normalize_experiment_accounting_label_payload` 与 `_normalize_experiment_accounting_feature_set_payload`，保持 report 字段和原始 sample half-life 值不变。
- 后续同批继续将 label change item 构造抽成 `_build_experiment_accounting_label_change_item`，保持 preset label、manual label 和 no-change 三类输出不变。
- 后续同批继续将 global factor change item 构造抽成 `_build_experiment_accounting_global_factor_change_item`，保持 excluded feature groups / features 输出不变。
- 后续同批继续将 per-trader scope adjustment change item 构造抽成 `_build_experiment_accounting_scope_change_item`，保持 changed_traders 顺序与 scope_ids_by_trader 映射不变。
- 后续同批继续将 feature scope preset 与 candidate feature-set change item 构造抽成 `_build_experiment_accounting_feature_scope_change_item` / `_build_experiment_accounting_feature_set_change_item`，保持 preset code、manual fallback code 与 feature_set_version 输出不变。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_collect_scope_delta_traders_keeps_sorted_delta_contract`，锁定沿用 `_scope_node_has_delta` 既有口径识别 delta 节点并按 trader 名排序。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_normalize_experiment_accounting_payloads_keep_report_inputs`，锁定 label / feature-set 输入归一化规则。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_build_experiment_accounting_label_change_item_keeps_contract`，锁定 label change item 输出契约。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_build_experiment_accounting_global_factor_change_item_keeps_contract`，锁定 global factor change item 输出契约。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_build_experiment_accounting_scope_change_item_keeps_contract`，锁定 per-trader scope adjustment 输出契约。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_build_experiment_accounting_feature_scope_change_item_keeps_contract`，锁定 feature scope preset 输出契约。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_build_experiment_accounting_feature_set_change_item_keeps_contract`，锁定 candidate feature-set preset/manual 输出契约。
- 本批不改 `experiment_accounting` 输出字段、不改 evidence_strength、不改 change_items、不改 report decision、不改 selector 训练、adopt 或正式 registry。
- 回滚方式：还原 `tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本节记录即可；不涉及 runtime 数据或模型产物回滚。

#### `stock_selector_quality_repair_flow_helpers.py` report/context 契约护栏治理结果（北京时间 2026-06-22 21:33）

- 本批 no-write 复核结论：report path、retrain fields、acceptance evidence paths、core fields 与 delivery fields 已有函数边界，继续机械拆分收益低于补契约护栏。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_selector_quality_repair_report_path_and_retrain_fields_keep_contract`，锁定 report 输入路径、trader list、retrain feature/label/paired-control 字段。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_selector_quality_repair_acceptance_evidence_paths_do_not_reuse_manifest_history`，锁定 facts-only 未重训场景不得复用 manifest 旧质量证据路径，只展示本次 refresh/retrain 明确产出的证据路径。
- 已补 `tests/unit/tools/test_run_stock_selector_quality_repair.py::test_selector_quality_repair_report_core_and_delivery_fields_keep_contract`，锁定 core/delivery 顶层字段、质量证据路径透传、weekly/factor 状态与 delivery payload。
- 本批 fallback 判断修正：只读报告也不应拿 manifest 旧证据冒充当前报告证据；当前已退役 manifest evidence path fallback。报告宁可显示本次没有质量证据，也不复用旧证据造成读板污染。
- 本批不改 selector 训练、不改 adopt、不改 registry、不改 manifest/latest/history、不改 factor matrix current production、不改 evidence/adopt 判定逻辑；仅修正 report 证据路径来源口径。
- 回滚方式：还原 `tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本节记录即可；不涉及 runtime 数据或模型产物回滚。

### 7.6 `rl_manual_compat_runtime_helpers.py`

- 当前作用：手工正式训练兼容 runtime helper。
- 不可退役原因：高预算训练、progress、activity runtime、manual compat 仍有大量测试和 guard。
- 先拆：
  - progress context；
  - terminal summary；
  - report profile；
  - preflight block report kwargs；
  - signal message 和进程清理样板。
- 暂不拆：
  - 训练命令参数；
  - registry；
  - manifest/latest/history；
  - activity task 真实写入语义。

#### `rl_manual_compat_runtime_helpers.py` progress payload 壳层治理结果（北京时间 2026-06-22 19:27）

- 本批 no-write 复核结论：该文件当前 Git 已跟踪且未脏；`_build_progress_payload` 只组装 facts-only 训练进度读板 payload，不启动训练、不选择 schedule、不写 registry、不改 manifest/latest/history。
- 已将 progress 的完成量/总量/百分比归一化抽成 `_resolve_progress_units`，保持原有规则：`total_units` 至少为 1，`completed_units` 截断到 `[0,total]`，`progress_pct` 保留两位小数。
- 已补 `tests/unit/test_run_rl_high_budget_training.py::test_resolve_progress_units_clamps_bounds_and_pct`，锁定负数、超上限和三分之一进度边界。
- 本批不改 progress 写盘路径、不改 active training task 更新、不改终态回执、不改训练参数、reward、observation、action、registry、manifest/latest/history 或正式训练入口。
- 回滚方式：还原 `tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本节记录即可；不涉及 runtime 数据或模型产物回滚。

#### `rl_manual_compat_runtime_helpers.py` trader report metrics 壳层治理结果（北京时间 2026-06-22 19:31）

- 本批 no-write 复核结论：`_build_trader_report` 仍需要读取 manifest/registry/monthly/evaluation facts，不能整体拆动；其中 `metrics` 子块只是整理已读 eval 和 monthly summary 字段，可低风险抽纯函数。
- 已将 trader report 的 `metrics` 子字典抽成 `_build_trader_report_metrics`，保持 profitability、positive_day_rate、trade_win_rate、risk_adjusted_return、max_drawdown、turnover_cost_ratio、profitability_after_fee、offline_eval_window_average_return_20d、profitable_month_ratio_20d 字段不变。
- 已补 `tests/unit/test_run_rl_high_budget_training.py::test_build_trader_report_metrics_keeps_eval_and_monthly_contract`，锁定 eval/monthly 输入到 report metrics 的字段映射。
- 本批不改模型晋级判断、不改 registry write gate、不改 bootstrap incumbent、不改 manifest/latest/history、不改训练参数、reward、observation、action 或正式训练入口。
- 回滚方式：还原 `tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本节记录即可；不涉及 runtime 数据或模型产物回滚。

#### `rl_manual_compat_runtime_helpers.py` success report identity 壳层治理结果（北京时间 2026-06-22 19:27）

- 本批 no-write 复核结论：`_build_high_budget_success_report` 是成功报告纯组装；顶层 identity 字段只描述 batch、路径、时间、trader 列表和 inner batch 指针，不决定训练成败、晋级或 registry 写入。
- 已将 success report 顶层 identity 字段抽成 `_build_high_budget_success_report_identity`，保持 `status/facts_only/batch_id/tool/mode/dry_run/started_at_utc/finished_at_utc/trader_types/base_schedule_path/generated_schedule_path/generated_schedule_paths/inner_batch_result_path/inner_batch_id/inner_batches` 字段不变。
- 已补 `tests/unit/test_run_rl_high_budget_training.py::test_build_high_budget_success_report_identity_keeps_inner_batch_pointer_contract`，锁定单 inner batch 时保留指针、多 inner batch 时顶层指针为空的原有规则。
- 本批不改 final execution、不改 pass reports、不改 acceptance summary、不改模型晋级、registry write gate、manifest/latest/history、训练参数、reward、observation、action 或正式训练入口。
- 回滚方式：还原 `tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本节记录即可；不涉及 runtime 数据或模型产物回滚。

#### `rl_manual_compat_runtime_helpers.py` success report preflight sections 壳层治理结果（北京时间 2026-06-22 19:35）

- 本批 no-write 复核结论：`_build_high_budget_success_report` 中的 preflight/readout sections 只把已经计算出的 preflight、market env、plan input consistency、selector quality quickcheck、screening、paired diagnostic 摘要写入最终报告，不改变任何阻断条件或训练行为。
- 已将这组六个 readout section 抽成 `_build_high_budget_success_report_preflight_sections`，保持字段名和 payload 来源不变。
- 已补 `tests/unit/test_run_rl_high_budget_training.py::test_build_high_budget_success_report_preflight_sections_keeps_payload_contract`，锁定六个 section 的输出字段。
- 本批不改 preflight block 条件、不改 screening/paired diagnostic 执行、不改 final execution、不改 pass reports、不改 acceptance summary、不改模型晋级、registry、manifest/latest/history、训练参数、reward、observation、action 或正式训练入口。
- 回滚方式：还原 `tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本节记录即可；不涉及 runtime 数据或模型产物回滚。

#### `rl_manual_compat_runtime_helpers.py` success report diagnostics sections 壳层治理结果（北京时间 2026-06-22 19:38）

- 本批 no-write 复核结论：`_build_high_budget_success_report` 中 execution / passes / search reuse / training-vs-live / acceptance summary 都是已完成结果的只读报告 section，不改变子报告算法和训练行为。
- 已将这些 report section 抽成 `_build_high_budget_success_report_diagnostics_sections`，保持 `execution/passes/training_schedule_profile_audit/per_trader_min_profile/search_reuse_diagnostics/training_vs_live_metric_summary/acceptance_summary` 字段不变。
- 已补 `tests/unit/test_run_rl_high_budget_training.py::test_build_high_budget_success_report_diagnostics_sections_keeps_payload_contract`，锁定关键字段映射和 acceptance summary。
- 本批不改 final execution 计算、不改 pass reports、不改 search reuse 诊断算法、不改 training-vs-live 口径、不改 acceptance summary 逻辑、不改模型晋级、registry、manifest/latest/history、训练参数、reward、observation、action 或正式训练入口。
- 回滚方式：还原 `tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本节记录即可；不涉及 runtime 数据或模型产物回滚。

#### `rl_manual_compat_runtime_helpers.py` failure/preflight base report 壳层治理结果（北京时间 2026-06-22 20:42）

- 本批 no-write 复核结论：`_build_high_budget_pass_failure_report` 与 `_build_high_budget_preflight_block_report` 共享基础 report 字段，均为 facts-only 输出组装，不改变 pass failure 判定、preflight block 条件、训练命令、schedule 或 registry 写入。
- 已将共享字段抽成 `_build_high_budget_report_base_fields`，保持 `status/facts_only/batch_id/tool/reason/trader_types/base_schedule_path/generated_schedule_path/preflight/market_env_daily_facts_preflight/plan_input_consistency_preflight` 输出不变。
- 已补 `tests/unit/test_run_rl_high_budget_training.py::test_build_high_budget_report_base_fields_keep_shared_contract`，锁定基础 report 字段契约。
- 本批不改 preflight block 条件、不改 pass failure exit kwargs、不改 receipt、progress、summary、不改模型晋级、registry、manifest/latest/history、训练参数、reward、observation、action 或正式训练入口。
- 回滚方式：还原 `tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本节记录即可；不涉及 runtime 数据或模型产物回滚。

#### `rl_manual_compat_runtime_helpers.py` exit control fields 壳层治理结果（北京时间 2026-06-22 21:22）

- 本批 no-write 复核结论：`_build_high_budget_pass_failure_exit_kwargs` 与 `_build_high_budget_preflight_block_exit_kwargs_from_args` 共享 receipt、last event、generated schedule path、emit flags 与 exit code 字段，均为返回给上层退出处理的 kwargs 片段，不执行退出、不写 receipt、不更新 progress。
- 已将共享字段抽成 `_build_high_budget_exit_control_fields`，保持 `generated_schedule_path/receipt_id/last_event/last_event_detail/exit_code/receipt_payload_extra/emit_receipt/emit_summary` 输出不变，其中 `generated_schedule_path` 仍保持 `Path` 对象。
- 已补 `tests/unit/test_run_rl_high_budget_training.py::test_build_high_budget_exit_control_fields_keep_shared_contract`，锁定 exit control 字段契约。
- 本批不改 pass failure/preflight block 判定、不改 receipt 写入、不改 progress 更新、不改 terminal summary、不改模型晋级、registry、manifest/latest/history、训练参数、reward、observation、action 或正式训练入口。
- 回滚方式：还原 `tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本节记录即可；不涉及 runtime 数据或模型产物回滚。

### 7.7 `rl_training_schedule_audit_helpers.py`

- 当前作用：训练 schedule 审计、输入一致性、prewarm、style divergence helper。
- 不可退役原因：部分 direct consumer allowlist 明确保留；已有 replay backfill 收口但 plan generation/offline eval 仍需领域复核。
- 先拆：
  - index daily preflight summary；
  - plan input consistency summary；
  - OHLVC prewarm summary；
  - style divergence report。
- 暂不拆：
  - training plan refresh；
  - offline eval 直连；
  - post-eval cloud review；
  - 正式训练调度相邻语义。

#### `rl_training_schedule_audit_helpers.py` 当前暂停壳层治理状态（北京时间 2026-06-22 19:31）

- 当前状态：暂停在本 goal 内继续做普通 report/summary 壳层治理。
- no-write 复核结论：
  - `tools/rl_training_schedule_audit_helpers.py` 当前已有较大脏改；
  - 现有改动新增 curriculum window design preflight，并把该 preflight 接入 `_build_training_preflight_bundle` 阻断链路；
  - 同一 diff 还调整了 `_build_prewarm_trader_symbol_inputs` 的默认 `window_days/window_size/min_rows_required`；
  - 这些都属于训练前置检查和预热默认窗口语义，不是单纯 report/payload 拆薄。
- 暂停原因：
  - 继续叠加大文件治理会混淆“训练课程窗口设计语义变更”和“壳层拆分”的验证边界；
  - 该文件靠近正式训练 schedule、preflight block 和训练输入准备，必须作为独立训练前置语义批次验证。
- 后续处理：
  - 先把当前 curriculum/prewarm 改动作为独立语义批次完成验证；
  - 验证通过并稳定后，再回到只读 audit summary / style divergence report 壳层治理；
  - 本 goal 内不得为了降行数改 training schedule 默认值、preflight block 条件或训练输入窗口。

## 8. 允许顺手优化的范围

仅限以下低风险改动：

- 去除重复的纯字符串拼接 helper。
- 合并重复 JSON safe read/write helper，但必须保持异常处理和返回默认值不变。
- 把重复的 report dict 组装改为纯函数。
- 补类型收窄，避免 `.get()` 后直接链式索引。
- 修复明显 unreachable dead branch，但必须有测试证明不影响现有输出。
- 删除零消费者函数或常量，并补防回流测试。

禁止“顺手优化”的范围：

- 改默认参数。
- 改返回码。
- 改输出字段名。
- 改写盘路径。
- 改异常吞吐策略。
- 改训练、selector、调度、资金、订单、仓位语义。

## 9. 验证命令

默认 Docker/app 口径：

```bash
docker compose exec -T app sh -lc "cd /app && ruff check <touched-python-files>"
docker compose exec -T app sh -lc "cd /app && pytest --no-cov <related-tests>"
docker compose exec -T app sh -lc "cd /app && lint-imports --config pyproject.toml"
docker compose exec -T app sh -lc "cd /app && python tools/checks/local_import_inventory.py --summary-only"
docker compose exec -T app sh -lc "cd /app && git diff --check -- <touched-files>"
```

最小相关测试建议：

```bash
docker compose exec -T app sh -lc "cd /app && pytest --no-cov tests/tools/test_tools_large_file_governance.py"
docker compose exec -T app sh -lc "cd /app && pytest --no-cov tests/unit/zservices/test_trading_direct_consumer_guard.py tests/unit/zservices/test_training_jobs_direct_consumer_guard.py tests/unit/zservices/test_trading_replay_canonical_consumer_guard.py"
```

按对象追加：

- `run_rl_training_from_schedule.py`：`tests/unit/test_run_rl_training_from_schedule.py`、`tests/test_rl_reward_candidate_guard.py`、`tests/unit/test_rl_formal_batch_runner.py`
- `run_raw_intent_vs_formal_long_window_compare.py`：`tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py`
- `build_selection_score_saturation_diagnostics.py`：搜索对应 `selection_score_saturation` 测试，若缺测试先补只读 report/pure function 测试。
- `run_optuna_research_once.py`：搜索对应 `optuna_research_once` 测试，优先覆盖 objective snapshot 和 CLI JSON 输出。
- `stock_selector_quality_repair_flow_helpers.py`：`tests/unit/tools/test_run_stock_selector_quality_repair.py`、`tests/unit/tools/test_run_stock_selector_quality_repair_preset_tail_tests.py`
- `rl_manual_compat_runtime_helpers.py`：`tests/unit/test_run_rl_high_budget_training.py`
- `rl_training_schedule_audit_helpers.py`：训练 schedule audit 相关测试，以及 zservices direct consumer guard。

## 10. 停止条件

出现以下任一情况，停止当前批次，转为只读评估或单独高风险任务：

- 需要改变正式训练、selector adopt/retrain、registry、manifest/latest/history。
- 需要改变 schedule 默认值、正式调度入口、训练模式语义、返回码。
- 需要迁移资金、订单、仓位、risk hard limits、正式交易裁决。
- 无法说清生产者、消费者、替代入口和回滚方式。
- 删除候选存在生产消费者。
- Docker/app 相关测试失败且失败原因无法证明与本批无关。

## 11. 完成标准

本治理真正完成时，应同时满足：

1. tools 7 个大文件和生产 8 个大文件均完成函数级存活性 inventory。
2. 可删除旧子能力已安全退役，并有防回流测试。
3. 保留 wrapper 已登记原因和删除窗口。
4. tools 至少完成一批 parser/payload/report/context 拆薄。
5. 生产大文件至少完成一批 UI/readout/report/metadata 低风险拆薄。
6. 主入口参数、默认值、返回码、输出字段、写盘路径不变。
7. Docker/app 相关 ruff、pytest、lint-imports、local import inventory、diff check 通过。
8. 文档只记录已完成状态，不继续堆空泛规划。

## 12. 下一步推荐执行

第 0 批函数级 inventory 已完成。推荐下一步先做低风险 UI/readout 批次，因为它不触碰训练、selector、模型产物、latest/history/manifest、正式调度、资金、订单或仓位，业务伤害面最低。

推荐顺序：

1. 继续治理 `zui/pages/system_overview_page.py` 与 `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py` 的 readout/render section。
2. 复核 `zservices/market_env/validation_report_service.py::_rate_for_mask` 是否可退役，或继续公开 report helper 化。
3. 治理 `zservices/preflight/formal_evidence_summary_rl_migration.py` 的巨型 summary 函数。
4. 再回到 tools parser/payload/report/context 拆薄。
