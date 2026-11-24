# zservices 职责收口专题索引

> **2026-07-29 当前边界**：五层职责迁移、Step C / Step D、H2/H3 阶段完成卡及其专用
> 服务、CLI、runtime 产物已经退役。本文及其历史表格中出现的旧名称只用于追溯，不是当前
> consumer、scheduler、训练、晋级或正式交易入口；继续治理只处理仍有真实消费者的代码。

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
- 统一口径：以 UTF-8 文本的物理行数（包括空行）计数；非空行数仅用于兼容历史盘点。下方数字是 2026-06-21 的历史基线，不代表当前规模；当前规模以 `tools/architecture/architecture_report.py --governance-only --no-write` 的可重建输出为准。历史基线中 `zcore` 为 `0` 个超过 2,000 物理行，`zservices` 为 `25` 个，最大为 `3,157` 行；按非空行计则为 `18` 个，最大为 `2,915` 行。
- 阈值：超过 `1,500` 物理行必须在 `tests/tools/test_tools_large_file_governance.py` 的 registry 中登记分类；超过 `2,000` 行必须显式标记为 `candidate` 或 `frozen`。registry 同时保存本轮上限基线，未更新文档中的理由和 registry 不得无审计增长。
- `scheduler_handlers_mixin.py` 当前登记为 `scheduler_adapter/frozen`：它承载正式数据下载、完整性与重试处理，并已有独立 handler/mixin 边界和定向测试；该登记是治理基线，不代表应按行数机械拆分。
- 2026-09-14 只读审计复核了 `data_download_web_service.py`、`task_request_inbox.py`、`scheduler_trader_plan_export.py`、`ai_trading_decision_request_service.py`、`ai_trading_decision_shadow_service.py`。这些文件均仍有正式消费者和定向测试；当前行数及上限只以测试 registry 和 no-write 读板为准，不在文档维护第二套易漂移数字。
- 2026-09-13 两融契约复核确认：统一下载 core 已拒绝缺交易所的 partial 快照，但 Web adapter 原先只把供应商空返回视为默认日更的非阻断失败，造成状态口径不一致。现已将 margin 的 `incomplete exchange coverage` 纳入同一非阻断/自动重试分类（定向 margin 请求仍保持失败），scheduler 回执原因同步区分空返回与覆盖不完整；补充了默认全量日更回归测试。该修复不改变写盘、覆盖拒绝、训练门禁或正式交易语义。
- 分类只表示治理路径：`candidate` 先完成边界复核；仅确认属于已有无写盘读板/报告边界后才可进入实施。`frozen` 属于本专题暂停区。它们不改变 scheduler、数据、模型或交易行为，也不新增 CI 流程。
- 可复现读板：`python tools/architecture/architecture_report.py --governance-only` 只输出 `large_file_governance` JSON（跳过全仓复杂度等重分析）；其中同时输出物理行、非空行、`>1,500` 与 `>2,000` 的候选清单。该字段不参与 health score 或 fail-threshold。

### 当前超过 2,000 物理行的分类

| 域 | 路径 | 状态 | 理由 |
| --- | --- | --- | --- |
| market_env | `validation_report_low_volatility.py` | candidate | 无写盘的低波动报告构建器。 |
| market_env | `validation_report_probability_confidence_migration_helpers.py` | candidate | 无写盘的候选迁移审计构建器。 |
| market_env | `validation_report_semantic.py` | candidate | 无写盘的语义读板构建器。 |
| market_env | `validation_report_service.py`、`validation_report_multi_index_axis.py` | candidate | 会写验证产物或临时指针，实施前先做完整影响面分析；已改为显式依赖，并保留有测试保护的语义差异 helper。 |
| data | `data_download_web_service.py` | candidate | Web adapter 连接下载行为与运行诊断；包含已授权的组合根 provider 收口与 `GapAnalysisService` 注入，不改变下载语义。 |
| data | `core/unified_download_core.py` | frozen | 下载 SSOT、schema 与写盘核心；包含已授权的 `GapAnalysisService` 构造注入，不改变下载、schema 或写盘语义。 |
| jobs | `data_update_scheduler/scheduler_stock_selection.py`、`data_update_scheduler/scheduler_trader_plan_export.py` | frozen | 正式 scheduler adapter；后者包含已授权的 `MarketEnvJudge` scheduler 注入与交易计划透传，不改变计划导出业务语义。 |
| market_env | `training_runtime.py` | frozen | 模型产物与 latest/history/manifest 相邻；包含已授权的 `MarketEnvJudgeFactory` 注入，未改变 shadow validation 的训练或产物语义。 |
| trading | `promotion_evidence_service.py`、`trading_plan_generation_shared.py`、`trading_plan_offline_evaluation_service.py`、`trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py`、`trading_policy_service.py` | frozen | 正式计划、晋升、策略或离线评估链；`trading_plan_generation_service.py`/`..._generate.py` 包含已授权的 MarketEnvJudge runtime 注入和 TradeGate factory 收口，不改变计划生成或订单语义。 |
| training | `stock_selection_lgbm_ranker_ssot_dataset_service.py`、`lgbm_training_runtime.py`、`rl_training_runtime_eval_flow_helpers.py`、`rl_training_runtime_eval.py`、`rl_training_runtime_metadata.py`、`rl_training_runtime_promotion.py` | frozen | 训练、评估、模型版本与产物治理链；`rl_training_runtime.py` 包含已授权的 MarketEnvJudge runtime 注入，未改 reward、observation、action 或产物语义。 |

超过 1,500 但不超过 2,000 行的登记项同样由同一 registry 管理：`market_env/validation_report_probability_confidence.py`、`preflight/structure_intent_phase1a_probe_service.py`、`trading/max_position_size_offline_compare_service.py`、`trading/position_sizing_mode_offline_compare_service.py` 为 `candidate`；`accounting/account_snapshot_service.py`、`jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py`、`trading/production_aligned_replay_service.py`、`trading/trading_plan_generation_service.py`、`trading/trading_plan_generation_service_modules/*`、`training/lgbm_training_runtime_ranker_config.py`、`training/rl_training_runtime.py`、`training/rl_training_runtime_seat_env.py` 为 `frozen`。其中账户快照生成账户 SSOT 并被正式计划消费，不得按行数拆分。具体基线行数、类别和状态以测试 registry 为准，更新时必须同步本节的治理理由。

### 已完成批次：probability/confidence 低置信明细 helper

- 只扩展既有 `validation_report_probability_confidence_review_helpers.py`，迁入两个按指数构建低置信样本明细的 builder；它们只接收 DataFrame/Series 并返回 JSON-like readout，不读写路径、配置、模型或运行产物。跨指数合并函数留在原模块，避免同批改变两层调用组织。
- `validation_report_probability_confidence.py` 保留同名薄包装；当前由显式 import 维持 `validation_report_service.py` 与 `validation_report_multi_index_axis_consensus_helpers.py` 的既有参数、返回值和 payload 字段，不再依赖动态导出名单。
- 本批不迁入概率校准、formal migration precheck、主汇总或任何写盘逻辑；若目标测试显示输出差异，立即恢复为原模块实现，不推进到消费者改线。

### `validation_report_*` facade 收口（2026-07-15）

- 15 个生产 `validation_report_*` 文件当前合计 20,397 个物理行。稳定入口仍是 `validation_report_service.generate_market_env_validation_report`；诊断工具、周治理读板与训练的 formal/shadow no-write 对照仍只消费既有 `market_env_validation_last.json` / history SSOT。
- 已移除 `_install_service_exports()`、`FunctionType(..., globals())` 和 14 个 `SERVICE_EXPORT_NAMES` 清单。facade 改为显式导入实际运行依赖，不再存在运行时导出覆盖或第二条执行路径。
- 已删除 10 个同时满足“完全同义、稳定入口不可达、无外部消费者”的 facade 旧副本，并将 6 组跨模块完全同义函数收敛为单一 canonical 实现。保留 `_dict_or_empty`、`_list_or_empty`、`_build_turning_delta`、`_candidate_metric_delta`、`_candidate_metric_from_summary`、`_summarize_shadow_candidate_validation_window` 六项语义差异定义：它们的容器别名或缺列容错不同，且有直接回归测试，不以去重为理由合并。
- `validation_report_semantic._candidate_metric_delta()` 显式保留历史 payload 的 `semantic_agreement_delta` 字段，替代旧动态全局空间的隐式解析；不改变 `market_env_validation_v1`、`write=True/False`、latest/history 或 facts-only 边界。
- 验证：Docker/app `ruff`、目标 `mypy` 与 validation-report 完整测试家族。回滚范围仅限报告族实现、对应护栏测试和本记录；不涉及数据、模型或交易产物。

### 杂项卫生项复核（2026-07-14）

- 生产根目录实际有 18 个 TODO/FIXME，不是 21：`notification_service.py` 7 个、`web_performance_manager.py` 7 个、`unified_data_access_service.py` 4 个。当前未确认这些 TODO 方法存在正式业务消费者，但三个类本身仍有组合根、系统自检或测试消费者（例如 `NotificationService` 由 `bootstrap_app_services.py` 注册，`UnifiedDataAccessService` 由 `system_introspector` 使用）；不得据此删除类或为清 TODO 接入外部通知、自动性能优化或数据刷新。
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
- `tools/diagnostics/cognitive_review_smoke.py` 已通过 `zservices.preflight.readout.index_service` 消费交易简报 canonical 入口；仍暂停 `tools/run_distribution_t_track_adjustment_once.py`、`tools/run_trader_plan_export_once.py` -> `trading_plan_briefing_service`，原因是 T 轨 / 交易计划导出 CLI 与正式简报刷新相邻，迁移前需单独复核输出语义。
- `tools/run_distribution_t_track_adjustment_once.py` -> `distribution_t_track_plan_adjustment_service`：T 轨入口，按当前治理边界暂停。
- `tools/diagnostics/weekly_governance_review.py` -> `weekly_governance_review_service`：周治理聚合会写 `weekly_governance_review_last/history` 并触发多项治理产物，暂不纳入普通 readout 收口。
- 以上暂停项已由 `tests/unit/zservices/preflight/test_preflight_canonical_index_consumer_guard.py` 显式 allowlist 防新增；新增 `preflight.*_service` 直连消费者应优先接 canonical 子域入口，确需保留必须补原因。

## 当前显式暂停的 data 直连消费者

- `zui/components/data_status_display.py`、`zui/mixins/download_mixin.py` -> `unified_data_status_service`：UI 状态读板与下载状态混合入口，迁移前需先定义 data/status canonical 边界。
- `zui/pages/data_management_page.py`、`zui/pages/data_management_page_modules/*` -> `data_download_web_service`：数据管理 UI 的下载入口。
- `tools/diagnostics/archive_sector_snapshot_once.py` 为 `deprecated/retained`，用于复读历史操作。
- `tools/diagnostics/backfill_missing_date_snapshots.py` 保留 `--dry-run` 供只读盘点按日快照缺口，原直写和进度文件选项已退役。按日补缺通过 `scheduler` 的 `data_download` 收件入口提交明确的日期和类型，并以该请求的回执、任务终态和同日期文件复核结果。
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

## 2026-10-04 大文件基线漂移收口

- 事实：近期 gap-repair 改动曾使 `zservices/data/data_download_web_service.py` 超过已登记基线；该文件仍保留在原 2,505 行基线内，未通过抬高阈值掩盖增长。`zservices/preflight/ai_trading_decision_request_service.py` 的候选因子缺失处理属于已验证的正式输入契约：只淘汰不完整候选，不中断其他席位，因此实际基线同步为 2,796 行。
- 处理：只压缩 data web adapter 的冗余诊断分支；不改变 offline skip、CYQ 可选股票池、下载路径、审计或修复语义。request service 仅更新治理 registry 的基线理由，不删除候选完整性逻辑。
- 验证：Docker/app 大文件治理与 request service 定向测试通过；目标文件 Ruff、mypy、compileall 和 `git diff --check` 通过。正式 `scheduler` 与 `scheduler_iofast` 已用当前镜像重建，工作区与 `/opt/trad_release` 目标模块 hash 一致，scheduler 心跳 `running`、`reload_required=false`。
- 边界：未改变账户、订单、计划、registry、模型、latest/history、数据落盘路径或调度定义；该记录只说明可复核的复杂度基线变化。
