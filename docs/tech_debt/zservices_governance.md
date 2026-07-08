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
