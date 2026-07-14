# zservices 职责收口专题索引

## 文件职责

- 文件路径：`docs/tech_debt/zservices_governance.md`
- 文件名：`zservices_governance.md`
- 文件职责：记录 zservices 过度膨胀问题的当前判断、五域职责边界、canonical 收口规则和高风险暂停区。

## 结论小结

- `zservices` 过度膨胀问题真实存在，但治理目标不是机械降行数。
- 正确目标是让消费者按 `canonical service / readout diagnostics / research sandbox / CLI-scheduler adapter` 读到明确入口，避免服务层继续变成万能桶。
- 本专题仅整理架构治理状态，不改业务代码、不迁移目录、不接入正式交易、训练、资金、订单、仓位或调度主链。

## SSOT 与验证入口

- 五域职责地图：`docs/architecture/zservices_three_layer_map.md`
- 完整历史归档：`docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`
- 主技术债入口：`docs/tech_debt_governance.md`
- import-linter：`lint-imports --config pyproject.toml`

## 当前五域读法

- `trading`：正式交易计划、Team Signals、Position Sizing、replay、只读 diagnostics 混杂，必须继续区分正式主链和 readout/research 壳。
- `preflight`：readout、offline eval compare、research replay sandbox、asset manifest、governance inventory 已有多个 canonical index 入口，是当前最适合继续做消费者收口的区域。
- `training`：训练 runtime、metadata、shadow/readout、模型产物和 registry 高度耦合，不能为降行数触碰 reward/observation/action/latest/history/manifest。
- `data`：下载 core、gap analysis、asset index、web adapter/readout 混在同域，后续只能先收只读 readout 和 canonical import surface。
- `jobs`：正式 scheduler request、handler、readout、offline eval task 混杂，不能改正式 request 消费者和调度入口。

## 已完成状态

- 已补 `docs/architecture/zservices_three_layer_map.md` 作为五域职责地图。
- preflight 已完成多批 canonical consumer 收口与防回流护栏。
- 2026-06-21 追加：`redis_readout_cache_service` 已纳入 `zservices.preflight.readout.index_service` canonical 导出；`zui/services/catalog_cache.py` 与 `tools/diagnostics/read_redis_readout_cache_status.py` 已迁移到 canonical 入口。`zui/pages/system_overview_page.py` 仍保留可选模块级降级导入，原因是页面层依赖 Redis 不可用时的 None 降级语义，后续若迁移必须单独验证 UI fallback。
- 2026-06-21 追加：`import_surface_audit_service` 已纳入 `zservices.preflight.governance_inventory.index_service` canonical 导出；`tools/checks/no_scripts_imports_gate.py` 已迁移到 canonical 入口，并由 guard 防止回流到底层 service。本批只影响只读检查工具入口。
- 2026-06-21 追加：`weekly_evidence_progress_service` 已纳入 `zservices.preflight.readout.index_service` canonical 导出；4 个周度证据进度相关工具消费者已迁移到 canonical 入口，并由 guard 防止回流到底层 service。本批只收口 facts-only 读板入口。
- data/jobs/trading replay 已完成部分 canonical import surface 收口或 guard。
- 2026-06-22 追加：`tools/rl_training_schedule_audit_helpers.py` 已将 trading-plan backfill 入口从底层 `trading_plan_backfill_service` 收口到 `zservices.trading.replay.index_service`；同文件的 plan generation / offline evaluation 直连仍保留 allowlist，避免触碰训练计划刷新相邻业务语义。
- 2026-06-22 追加：`trading`、`preflight` 与 `trading/replay` direct service consumer guard 已增加 allowlist reason 校验；保留直连必须写明原因，防止无解释的底层 service 直连回流。
- trading plan 生成链已锁定暂停区，防止为了降行数继续拆正式语义。

## Mongo / Redis 基础设施利用口径

- 当前事实：Mongo/Redis 已是 Docker 基础设施，不是空置能力。
  - Mongo 当前主要服务：`download_tasks` 任务队列、`trad_data_asset_index` 可重建数据资产索引、`context_hub_mongo` metadata-only 查询索引、模型持久化相关能力。
  - Redis 当前主要服务：`redis_readout_cache_service` 短 TTL 只读读板缓存，已被 catalog / system overview 等读板使用。
- 2026-07-05 只读缓存治理盘点：`docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/cache_governance_inventory.py"`。
  - 命中缓存入口 `412` 处；
  - `keep_local=319`：多数应保留本地/进程内缓存；
  - `connect_redis=14`：只适合短 TTL、小对象、可重建、跨进程共享缓存试点；
  - `forbid_redis=11`：训练/回测/正式事实源或历史缓存后端残留，禁止直接接 Redis；
  - `watch=68`：先登记 key/TTL/失效规则，证明收益后再接 Redis。
- 推荐利用方式：
  - Mongo 继续用于可重建索引、任务状态、metadata-only 查询，不替代 `trad_data/unified` 文件 SSOT；
  - Redis 继续用于短 TTL readout cache，不承载模型产物、训练样本、latest/history/manifest 或正式裁决输入；
  - 若要加速训练/回测/选股，只能先做只读瓶颈分析；确需缓存时必须带 `as_of_date`、`schema_version`、manifest/mtime 指纹和失败回退；
  - 新增 Mongo/Redis 消费者优先走现有 canonical 入口或统一适配层，禁止业务模块散接客户端。
- 停止条件：
  - 说不清 SSOT、key version、TTL、失效规则、回退路径、数据指纹时，不接 Redis；
  - 会改变正式交易计划、订单、仓位、模型 serving、训练样本或 latest/history/manifest 的，不按缓存治理轻量处理；
  - Mongo 若保存的是可由文件重建的索引，必须继续保留文件 fallback。

## 继续治理规则

- 每次只选一个低风险边界。
- 优先迁移 facts-only diagnostics、readout helper、artifact 组装壳、CLI report/progress helper。
- 只迁 import surface 或薄壳时，必须保持参数、返回值、输出路径、schema、写盘语义不变。
- 迁移后补消费者 guard 或 AST 防回流测试。

## 大文件规模护栏（2026-07-14）

- 目的：让大文件成为可复现、可分类的治理输入；不以缩短文件或低于固定行数作为业务门禁，更不得据此自动拆分正式链路。
- 统一口径：以 UTF-8 文本的物理行数（包括空行）计数；非空行数仅用于兼容历史盘点。当前 `zcore` 为 `0` 个超过 2,000 物理行，`zservices` 为 `25` 个，最大为 `3,157` 行；按非空行计则为 `18` 个，最大为 `2,915` 行。
- 阈值：超过 `1,500` 物理行必须在 `tests/tools/test_tools_large_file_governance.py` 的 registry 中登记分类；超过 `2,000` 行必须显式标记为 `candidate` 或 `frozen`。registry 同时保存本轮上限基线，未更新文档中的理由和 registry 不得无审计增长。
- 分类只表示治理路径：`candidate` 先完成边界复核；仅确认属于已有无写盘读板/报告边界后才可进入实施。`frozen` 属于本专题暂停区。它们不改变 scheduler、数据、模型或交易行为，也不新增 CI 流程。
- 可复现读板：`python tools/architecture/architecture_report.py --governance-only` 只输出 `large_file_governance` JSON（跳过全仓复杂度等重分析）；其中同时输出物理行、非空行、`>1,500` 与 `>2,000` 的候选清单。该字段不参与 health score 或 fail-threshold。

### 当前超过 2,000 物理行的分类

| 域 | 路径 | 状态 | 理由 |
| --- | --- | --- | --- |
| market_env | `validation_report_low_volatility.py` | candidate | 无写盘的低波动报告构建器。 |
| market_env | `validation_report_probability_confidence_migration_helpers.py` | candidate | 无写盘的候选迁移审计构建器。 |
| market_env | `validation_report_semantic.py` | candidate | 无写盘的语义读板构建器。 |
| market_env | `validation_report_service.py`、`validation_report_multi_index_axis.py` | candidate | 会写验证产物或临时指针，实施前先做完整影响面分析；前者已由 3,012 降至 2,597 行，保留 6 个语义差异 facade 覆盖定义。 |
| preflight | `formal_evidence_summary_layers.py`、`formal_evidence_summary_rl_migration.py` | candidate | 正式 evidence payload 的汇总与迁移语义。 |
| data | `data_download_web_service.py` | candidate | Web adapter 连接下载行为与运行诊断；2361 行基线包含已授权的组合根 provider 收口与 `GapAnalysisService` 注入，移除模块内缓存单例和直接创建但不改变下载语义。 |
| trading | `team_gate_long_window_compare_service.py` | candidate | offline compare 被 scheduler/evidence 链消费。 |
| data | `core/unified_download_core.py` | frozen | 下载 SSOT、schema 与写盘核心；2,819 行基线包含已授权的 `GapAnalysisService` 构造注入，移除 core 内部直接创建但不改变下载、schema 或写盘语义。 |
| jobs | `data_update_scheduler/scheduler_stock_selection.py`、`data_update_scheduler/scheduler_trader_plan_export.py` | frozen | 正式 scheduler adapter；后者当前 2,232 行基线包含已授权的 `MarketEnvJudge` scheduler 注入与交易计划透传，不改变计划导出业务语义。 |
| market_env | `training_runtime.py` | frozen | 模型产物与 latest/history/manifest 相邻；2,011 行基线包含已授权的 `MarketEnvJudgeFactory` 注入，未改变 shadow validation 的训练或产物语义。 |
| preflight | `held_action_h3_independent_override_readiness_service.py` | frozen | formal candidate 相邻且写 last/history。 |
| trading | `promotion_evidence_service.py`、`trading_plan_generation_shared.py`、`trading_plan_offline_evaluation_service.py`、`trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py`、`trading_policy_service.py` | frozen | 正式计划、晋升、策略或离线评估链；其中 `trading_plan_generation_service.py`/`..._generate.py` 当前 1,903/1,679 行基线包含已授权的 MarketEnvJudge runtime 注入和 TradeGate factory 收口，不改变计划生成或订单语义。 |
| training | `stock_selection_lgbm_ranker_ssot_dataset_service.py`、`lgbm_training_runtime.py`、`rl_training_runtime_eval_flow_helpers.py`、`rl_training_runtime_eval.py`、`rl_training_runtime_metadata.py`、`rl_training_runtime_promotion.py` | frozen | 训练、评估、模型版本与产物治理链；`rl_training_runtime.py` 当前 1,830 行基线包含已授权的 MarketEnvJudge runtime 注入，未改 reward、observation、action 或产物语义。 |

超过 1,500 但不超过 2,000 行的登记项同样由同一 registry 管理：`market_env/validation_report_probability_confidence.py`、`preflight/rl_step_c_system_review_service.py`、`preflight/structure_intent_phase1a_probe_service.py`、`trading/max_position_size_offline_compare_service.py`、`trading/position_sizing_mode_offline_compare_service.py` 为 `candidate`；`accounting/account_snapshot_service.py`、`jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py`、`trading/production_aligned_replay_service.py`、`trading/trading_plan_generation_service.py`、`trading/trading_plan_generation_service_modules/*`、`training/lgbm_training_runtime_ranker_config.py`、`training/rl_training_runtime.py`、`training/rl_training_runtime_seat_env.py` 为 `frozen`。其中账户快照当前 1,513 行基线包含已授权的组合根 provider 收口；它生成账户 SSOT 并被正式计划消费，不得按行数拆分。具体基线行数、类别和状态以测试 registry 为准，更新时必须同步本节的治理理由。

### 当前低风险批次：probability/confidence 低置信明细 helper

- 只扩展既有 `validation_report_probability_confidence_review_helpers.py`，迁入两个按指数构建低置信样本明细的 builder；它们只接收 DataFrame/Series 并返回 JSON-like readout，不读写路径、配置、模型或运行产物。跨指数合并函数留在原模块，避免同批改变两层调用组织。
- `validation_report_probability_confidence.py` 保留同名薄包装和 `SERVICE_EXPORT_NAMES`，所以 `validation_report_service.py` 与 `validation_report_multi_index_axis_consensus_helpers.py` 的现有导入路径、参数、返回值与 payload 字段不变。
- 本批不迁入概率校准、formal migration precheck、主汇总或任何写盘逻辑；若目标测试显示输出差异，立即恢复为原模块实现，不推进到消费者改线。

### `validation_report_*` facade 遗留影子实现复核（2026-07-14）

- 15 个 `validation_report_*` 文件合计 21,657 行，不是可按模板直接删除的重复代码。正式入口仍是 `validation_report_service.generate_market_env_validation_report`；诊断工具、周治理读板与训练的 formal/shadow no-write 对照均依赖其输出，latest/history 验证产物仍是既有 SSOT。
- 复核更正：`_install_service_exports()` 在第 264 行执行，而同名 facade 定义位于其后。当前有 35 个模块-函数配对属于“facade 后定义覆盖已绑定导出”，并非导出覆盖 facade；动态 `FunctionType(..., globals())` 仍使删除后的执行全局空间存在隐式依赖，不能仅因函数体相同删除 facade 定义。
- 收口预演将 35 个覆盖配对按“安装顺序最后生效的导出函数”逐一 AST 比对：19 个函数体完全一致，已在首批删除并由固定单指数事实 fixture 验证完整 no-write payload（排除 run_id、生成时间和 artifacts）、写盘 JSON、`__all__`、latest/history 路径等价；首批后留下 12 个同名但非等价定义。public facade、`ValidationConfig`、三个 artifact writer 与主编排继续保留。回滚范围仅限 `validation_report_service.py`。
- 删除后的静态契约以 `TYPE_CHECKING` 显式导入补齐：它只让 Ruff/Mypy 看见实际导出来源，不参与运行时 import，运行时仍由既有 `_install_service_exports()` 提供同名函数。不得把这些类型导入扩展成第二套执行路径或消费者入口。
- 第二批已删除 5 个仅有 `ValidationConfig`/Protocol 注解差异的定义：`_build_turn_overlap_mask`、`_detect_actual_turn_dates`、`_summarize_label_candidate`、`_turn_guard_mask`、`_turn_guarded_trailing_majority_smooth`；provider 模块自带全部运行时依赖，删除后仍与原始固定 fixture 等价。随后 `_evaluate_turn_points` 已由多命中、漏检与最近预测日期 fixture 证明与 provider 等价并收口。当前剩余 6 个语义差异定义：`_dict_or_empty`、`_list_or_empty`、`_build_turning_delta`、`_candidate_metric_delta`、`_candidate_metric_from_summary`、`_summarize_shadow_candidate_validation_window`；容器别名和缺列容错行为仍不同，继续冻结。

### 杂项卫生项复核（2026-07-14）

- 生产根目录实际有 18 个 TODO/FIXME，不是 21：`notification_service.py` 7 个、`web_performance_manager.py` 7 个、`unified_data_access_service.py` 4 个。三者未发现正式生产调用者；不得为清 TODO 接入外部通知、自动性能优化或数据刷新。
- 实际有 9 个 package `__init__.py` 通配导出，不是 8 个，全部是已有 `index_service` 的兼容导出。消费者迁移完成且 import-surface 测试覆盖前，不改为逐项重导出，避免破坏公开 import 面。
- 严格候选扫描没有证明“15 个超过三行的废弃注释代码块”；候选混有说明性注释和必要的历史兼容说明。本轮不做全局删除或新增硬门禁。后续只有在确认无消费者、可由测试证明且删除不改变运行语义时，才按单一文件小批清理。

## 高风险暂停区

- 订单、资金、仓位、risk hard limits。
- Team Signals 正常融合路径。
- Position Sizing 正常 apply 路径。
- TradingPolicy、market regime cap、posterior shrink、Bayes calibration。
- 训练 reward、observation、action、训练参数、registry、manifest/latest/history、模型产物。
- data core、schema、缓存/数据库写入。
- jobs 正式 request 消费者和调度入口。

## 当前显式暂停的 preflight 直连消费者

- `tools/diagnostics/analyze_continuation_shadow_held_windows.py` -> `structure_intent_phase1a_probe_service`：仍消费 phase1a 私有 helper，不扩大 `research_replay_sandbox` 到私有 helper 面。
- `tools/diagnostics/build_held_action_formal_candidate_evidence.py` -> `held_action_formal_candidate_evidence_service`：formal candidate 证据入口，暂不自动迁移。
- `tools/diagnostics/build_held_action_h3_independent_override_readiness.py` -> `held_action_h3_independent_override_readiness_service`：formal candidate adjacent 入口，暂不自动迁移。
- `tools/diagnostics/cognitive_review_smoke.py` 已通过 `zservices.preflight.readout.index_service` 消费交易简报 canonical 入口；仍暂停 `tools/run_distribution_t_track_adjustment_once.py`、`tools/run_trader_plan_export_once.py` -> `trading_plan_briefing_service`，原因是 T 轨 / 交易计划导出 CLI 与正式简报刷新相邻，迁移前需单独复核输出语义。
- `tools/run_distribution_t_track_adjustment_once.py` -> `distribution_t_track_plan_adjustment_service`：T 轨入口，按当前治理边界暂停。
- `tools/diagnostics/weekly_governance_review.py` -> `weekly_governance_review_service`：周治理聚合会写 `weekly_governance_review_last/history` 并触发多项治理产物，暂不纳入普通 readout 收口。
- 以上暂停项已由 `tests/unit/zservices/preflight/test_preflight_canonical_index_consumer_guard.py` 显式 allowlist 防新增；新增 `preflight.*_service` 直连消费者应优先接 canonical 子域入口，确需保留必须补原因。

## 当前显式暂停的 data 直连消费者

- `zui/components/data_status_display.py`、`zui/mixins/download_mixin.py` -> `unified_data_status_service`：UI 状态读板与下载状态混合入口，迁移前需先定义 data/status canonical 边界。
- `zui/pages/data_management_page.py`、`zui/pages/data_management_page_modules/*`、`tools/diagnostics/archive_sector_snapshot_once.py`、`tools/diagnostics/backfill_missing_date_snapshots.py` -> `data_download_web_service`：web adapter / 手动诊断入口，涉及下载 UI 行为，暂不自动迁移。
- `zui/pages/data_management_page_modules/download_business_logic.py` -> `data_operation_service` / `unified_symbol_service`：数据操作与 symbol 服务入口，迁移前需确认不会改变下载参数、schema、缓存或数据库写入。
- `zui/services/shared_resources.py`、`tools/diagnostics/date_range_smoke.py`、`tools/diagnostics/gap_analysis_smoke.py` -> `gap_analysis_service`：gap analysis UI/diagnostics 入口，后续可单独评估 readout/status canonical。
- `zui/services/shared_resources.py` -> `unified_download_service`：下载 facade 资源入口，属于下载 Core 相邻边界，暂不自动迁移。
- 以上暂停项已由 `tests/unit/zservices/data/test_data_direct_service_consumer_guard.py` 显式 allowlist 防新增；新增 `data.*_service` 直连消费者应优先接 data canonical/readout/status 子域入口，确需保留必须补原因。

## 当前显式暂停的 training/jobs 直连消费者

- `training` 直连面当前集中在 stock selection quality/factor governance、sector moneyflow research、RL/manual compat training、Optuna/LGBM/RL runtime、training activity progress、held action shadow training 与模型门禁回放工具。
- `jobs` 直连面当前集中在 scheduler 手动触发、request inbox、task defs/defaults、UI 下载/交易页提交任务与 task queue manager。
- 这些入口涉及训练运行、训练产物、模型门禁、正式 scheduler request 或 UI 任务提交；未完成模型治理 / 调度入口影响面分析前，不自动迁移。
- 以上暂停项已由 `tests/unit/zservices/test_training_jobs_direct_consumer_guard.py` 显式 allowlist 防新增；新增 `training` / `jobs` 直连消费者应优先接 metadata/progress/readout 或 CLI-scheduler adapter 子域入口，确需保留必须补原因。

## 当前显式暂停的 trading 直连消费者

- `trading` 直连面当前集中在 trading plan generation/offline evaluation、promotion evidence、calibration/posterior、position sizing policy、Team Gate compare、production replay、stock selection/candidate generation、calendar、trade gate offline compare 与研究/临时 probe 脚本。
- 这些入口涉及正式交易计划、持仓/仓位相关读法、研究 replay、promotion 证据或历史临时研究脚本；未完成正式主链影响面分析前，不自动迁移。
- 已存在的 `trading/replay/index_service.py` 继续作为 replay canonical 入口；本轮不扩大到 target_position、orders、TeamSignals、PositionSizing、ExitPolicy 或 RL serving。
- 以上暂停项已由 `tests/unit/zservices/test_trading_direct_consumer_guard.py` 显式 allowlist 防新增；新增 `trading.*_service` 直连消费者应优先接 facts-only diagnostics / metadata / artifact 或 canonical replay 子域入口，确需保留必须补原因。

## 业务不受影响边界

- 不做跨域大搬迁。
- 不做目录结构重排来追求行数下降。
- 不把 research/diagnostics 接入正式交易、训练、资金、订单、仓位或调度主链。
- 所有 canonical 收口必须先证明只是入口收口，不改变业务输出。

## 后续建议

- 优先继续 preflight/readout/research sandbox 的消费者收口。
- trading/training/jobs/data 的核心路径先冻结，只补读板、guard 和文档边界。
