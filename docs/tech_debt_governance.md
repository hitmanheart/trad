# 技术债清债治理说明（SSOT）

## 结论小结

- 本文件只保留当前技术债治理的入口、规则、当前状态和仍被测试依赖的暂停区说明。
- 2026-06-21 已将原 7,086 行流水完整归档到 `docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`；需要追溯单批治理细节、验证命令、回滚说明时先查归档。
- 后续不得继续把每一批流水直接追加到本文件；新记录优先写入专题文件或归档文件，本文件只更新摘要和入口。

## SSOT（事实来源）

- 扫描器（可复现）：`tools/checks/track_debt_code.py`
- Local import inventory：`tools/checks/local_import_inventory.py --summary-only`
- 导入面审计（运行态/不提交）：`runtime_data/import_surface_audit_last.json`
- 关键词扫描（运行态/不提交）：`runtime_data/legacy_keyword_scan_last.json`
- zservices 职责地图：`docs/architecture/zservices_three_layer_map.md`
- 完整治理流水归档：`docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`

## 专题索引

- Local import 治理：`docs/tech_debt/local_import_governance.md`
- Shim / legacy 治理：`docs/tech_debt/shim_governance.md`
- zservices 职责收口：`docs/tech_debt/zservices_governance.md`
- 工具脚本瘦身：`docs/tech_debt/tool_script_thinning.md`
- DI 字符串 key 治理：本文件 `当前治理规则` 与 `当前状态摘要` 中的 DI 条目

## 当前治理规则

- adapter 是常见架构命名，不能一概视为技术债。
- legacy / shim / compat 候选必须先确认消费者、替代入口、测试覆盖和回滚方式；不能只按文件名删除。
- 清债优先级：删除无消费者迁移入口 > 收口 canonical 消费者 > 补防回流护栏 > 压缩文档入口。
- 只读治理不得改 schema、正式调度入口、模型产物、latest/history/manifest、资金、订单、仓位、risk_hard_limits。
- 技术债文档只记录当前有效结论和索引；历史过程、批次验证和长命令进入归档。
- DI 字符串 key 允许作为历史兼容和跨层组合根别名存在，但不得继续无登记扩散；新增生产字符串 DI key 必须先说明消费者、替代类型 key、保留原因和迁移/删除条件，并同步测试 allowlist。

## 当前状态摘要

### shim / legacy 入口

- 顶层 index shim 本批已按 runtime 零消费者证据删除，并由 AST 测试禁止回流。
- 当前保留兼容薄 shim：`zinfra.persistence.structures` 对 `OrderSide / Signal / OrderRequest` 保留 re-export，服务迁移期旧 import；正式新增消费者必须改用 `share/contracts/trading_signal_contracts.py`，由 `tests/unit/share/contracts/test_trading_signal_contracts.py` 防回流。
- 当前待迁移 implementation 类 legacy 文件：无本批新增。
- 2026-06-30 追加收口：`trading_plan_governed_default.json` 已从 `reports/**` 与 `runtime_data/**` 的可再生产物中删除；当前仓内只允许两类残留：
  - 项目契约中的“已退役”说明；
  - 测试中的负向护栏，确认它不再生成、不再暴露、不再被读取。
- `trading_plan_governed_default.json` 不再属于 shim/compat surface；若后续再次出现生产代码读取或写入该文件，应直接按回归缺陷处理，不应新增兼容层。
- 详细删除清单、消费者复核和回滚说明见完整归档的 `index shim 三分类验收快照`。

### DI 字符串 key

- 问题存在：`zinfra.di.Container` 同时支持类型 key 与字符串 key；字符串 key 无法做工厂返回类型校验，容易绕过类型契约。
- 当前治理目标不是删除字符串 key，而是防止继续扩散，并把可低风险替换的调用逐步迁到 `share.interfaces` 等类型 key。
- 当前允许保留的字符串 key 仅限已有兼容别名、跨层组合根适配、旧 UI/配置消费者和测试契约覆盖的历史入口；新增项必须进入测试 allowlist 并写明原因。
- 低风险迁移顺序：先注册类型 key，再保留字符串 alias 指向类型 key，最后在消费者迁完且测试证明无依赖后再考虑删除 alias。
- 2026-06-24 已迁移一处低风险消费者：`zinfra/persistence/data_integrity_service.py` 从字符串 `IGapAnalysisService` 解析改为 `share.interfaces.IGapAnalysisService` 类型 key；数据检查语义不变。
- 2026-06-24 已将 UDM 技术指标三处消费改为优先解析 `share.interfaces.IIndicatorCalculator` 类型 key；`ServiceBootstrap.register_all_services` 同步补齐类型 key 注册调用，并由测试保护类型解析异常时仍保留原始数据可用性保护。
- 2026-06-24 已退役一处低风险消费者：`UnifiedDataManagerTransformMixin.get_available_indicators()` 不再查询字符串 `technical_indicators_service`，类型 key 不可用或返回空列表时直接返回既有默认指标列表；该入口只返回能力名称，不参与行情指标计算。
- 2026-06-24 实测发现并修复 `ServiceBootstrap` 路径的类型 key 解析问题：`IIndicatorCalculator` 工厂不再硬依赖历史字符串 `IDataManager` / `ICacheManager`，缺失可选依赖时仍返回基础指标计算器；完整依赖存在时仍可返回缓存包装实现。
- 2026-06-24 已补组合根输出测试：`IIndicatorCalculator` 类型 key 在同一 DataFrame/configs 下必须生成稳定指标列；早期等价证据不代表指标新增能力充分，因为默认 `IndicatorManager(auto_load=False)` 下部分常用 configs 曾原样返回数据。
- 2026-06-24 已修复类型指标路径的默认配置有效性：`TechnicalIndicatorCalculator` 显式加载内置指标，兼容 `ma.periods` 与 `macd fast/slow/signal` 旧配置；`IndicatorManager` 合并结果时只保留新增列，避免 RSI/MACD 等返回全量 DataFrame 时重复 OHLCV 列。
- 2026-06-24 已退役第二处消费者：`UnifiedDataManagerIndicatorsMixin.add_technical_indicators()` 不再查询字符串 `technical_indicators_service`；类型 key 不可用时仍保留本地训练适配器和原始数据返回保护。
- 2026-06-24 已退役第三处消费者：`UnifiedDataManagerConfigMixin._init_technical_indicators()` 不再查询字符串 `technical_indicators_service`；类型 key 不可用时仍使用 Dummy adapter 返回原始数据。
- 2026-06-24 已删除 `technical_indicators_service` 组合根注册 alias；技术指标正式入口统一为 `share.interfaces.IIndicatorCalculator` 类型 key，仓库内不再保留该字符串 key 的生产注册或消费者。

### local import inventory

- 当前治理结论：不建议继续机械降数。
- 必须保留运行边界主要集中在 bootstrap/DI、optional heavy dependency、UI 懒加载工厂、交易/训练/调度/风控边界。
- 低风险 UI/tools 批次已完成多轮顶层化并补 AST 防回流；剩余项需按领域测试单独复核。
- 最新数量以 `python tools/checks/local_import_inventory.py --summary-only` 为准；历史批次细节见完整归档。

### 类型边界治理

- 当前治理目标不是机械消灭所有 `dict[str, Any]`，而是优先收窄有真实消费者、字段稳定、可测试的核心契约和只读读板 payload。
- 2026-07-06 已收窄 `share/contracts/evaluation_contracts.py::EvaluationResult.performance_metrics`，避免核心评估结果继续用 `Any | None` 承载性能指标。
- 2026-07-06 已完成多批 zservices 低风险 readout / compact / metadata 边界治理，重点覆盖 `held_action_shadow_training_service.py`、`held_action_score_report_service.py`、`formal_evidence_summary_profit.py`、`formal_evidence_summary_team_gate.py`、`evidence_chain_freshness_service.py`、`formal_evidence_summary_core_compacts.py`、`formal_evidence_summary_layers.py`、`formal_evidence_summary_step_c.py`、`held_action_h3_independent_override_readiness_service.py`、`rl_step_c_system_review_service.py`、`cloud_review_payload_service.py`、`evaluation_asset_manifest_service.py`、`cognitive_asset_manifest_service.py`、`cache_governance_inventory_service.py`、`structure_intent_research_readout_service.py`、`theme_structure_research_readout_service.py`、`redis_readout_cache_service.py`、`formal_fallback_inventory_service.py`、`context_hub_manifest_service.py`、`import_surface_audit_service.py`、`stable_env_shadow_summary.py`、`distribution_t_track_formal_pre_review_service.py`、`invisible_mainline_scan_service.py`、`weekly_evidence_progress_service.py` 与 `paper_trading_feedback_service.py`。
- `formal_evidence_summary_core_compacts.py` 本轮将 offline eval、promotion evidence、execution sanity、stock selection quality、style fit shadow 等只读 compact 块补为局部 `TypedDict` 契约；保留 `_as_dict` 的通用安全转换，不强行约束整份 formal summary 输出。
- 验证口径：Docker/app targeted `ruff`、`mypy` 与 `tests/unit/test_formal_evidence_summary_service.py` 已通过；后续继续治理仍必须按消费者、字段稳定性和测试覆盖小批推进。
- 暂停边界：不得为了降数字把正式交易计划、订单、仓位、资金、scheduler 正式消费、训练 reward/observation/action、模型 latest/history/manifest 的动态 payload 强行改成窄类型。

### UI 页面依赖治理

- 当前治理目标不是禁止 UI 读取服务层事实，而是避免页面直接拼装正式服务 helper，逐步收敛到 `zui.services` 读模型/facade。
- 2026-07-06 已建立首个只读试点：`zui.services.trading_plan_read_model` 薄转发正式计划文件语义 helper，页面层不再直接导入 `zservices.trading.trading_plan_generation_shared`。
- 2026-07-06 第二批只读试点：`zui.services.cloud_review_read_model` 和 `zui.services.promotion_review_read_model` 分别收口云端复盘场景展示 helper、promotion 证据展示 helper；人工审核 item_id 统一从已有 `zui.services.manual_review_data_service` 暴露。
- 2026-07-06 第三批操作 facade 试点：`zui.services.cloud_review_operations` 收口云端归因 provider 配置/测试连接/人工触发入口，`zui.services.data_download_operations` 收口数据下载 Web UI 服务入口；这两个模块只做薄转发，不改变 scheduler request、下载、云端归因、正式计划、订单、仓位或 latest/history/manifest 语义。
- 2026-07-06 第四批页面直连清零：`zui.services.background_service_operations`、`zui.services.data_management_operations`、`zui.services.system_overview_operations`、`zui.services.trading_plan_operations` 收口剩余后台服务、数据管理、索引刷新、训练活动、任务请求、账本、交易日和策略参数入口；操作 facade 使用懒加载薄转发，避免把原来的局部失败降级语义耦合成全局导入失败。
- 防回流护栏：`tests/unit/zui/test_ui_read_model_facades.py` 会阻止 `zui/pages` 直接导入任意 `zservices.*`。
- facade 容错边界：只读展示可以由页面局部降级并提示；操作 facade 不得捕获/吞异常、不得渲染 Streamlit UI、不得把失败伪装成空数据或成功状态，相关 AST 护栏同样在 `tests/unit/zui/test_ui_read_model_facades.py`。
- 当前 `zui/pages -> zservices` 直接 import 已清零；后续不得为方便在页面层恢复直连。若某个入口需要更强权限、回执、错误处理或测试复用，先扩展对应 `zui.services.*` facade，再改页面。
- 暂停边界：本轮只治理 UI 依赖边界，不改变会提交任务、写入 SSOT、生成计划、改订单/仓位/调度的真实业务语义。

### zservices 五域职责地图

- 问题仍存在：`trading / preflight / training / data / jobs` 仍承担大量正式服务、只读诊断、研究回放、CLI/scheduler adapter 职责。
- 治理目标不是机械降行数，而是按 `canonical service / readout diagnostics / research sandbox / cli-scheduler adapter` 收口入口和消费者。
- 暂停区：不碰订单、资金、仓位、risk_hard_limits、Team Signals 正常路径、Position Sizing 正常路径、训练 reward/observation/action、模型产物、正式调度入口、data core/schema/缓存写入。
- 详细分层地图见 `docs/architecture/zservices_three_layer_map.md`。

### 大文件 / 文档治理

- `README.md` 已从动态流水压缩为入口、事实和红线；不得把一次性命令、字段流水、实验结果写回 README。
- `PROJECT_CONTRACTS.md` 仍是项目契约入口，后续只能专题化拆分并在原位置保留摘要和链接。
- `docs/tech_debt_governance.md` 本轮已压缩为当前状态索引，完整历史迁入归档。
- `tools/` 治理已先走“是否仍需存在”的前置筛选；首批 18 个 `tmp_*.py` 一次性研究探针与 5 个旧检查脚本已按零正式消费者证据删除，后续再治理仍有当前价值的大工具脚本。

### 测试 fixture / mock 治理

- 2026-06-22 只读盘点确认：`tests/conftest.py` 只有 1 个，fixture 已有 `tests/fixtures/common.py` 等模块化雏形，但 mock/patch/monkeypatch 使用量仍显著高于 fixture 定义。
- 当前治理目标不是机械减少 mock，而是把重复、稳定、低风险的测试样板沉淀为 fixture/helper；已新增通用 JSON 测试写盘 helper，并补 fixture plugin 暴露护栏，避免新增 fixture 模块不可用。
- 已完成多批 UI/readout/tools 低风险 JSON 写盘收口；剩余集中在 Optuna 主测试、RL reward regression、长窗口交易比较等高语义测试，后续不得为了降低 `json.dumps` 数量机械迁移。
- 训练、交易主链、调度、资金、订单、仓位相关测试的 monkeypatch 暂不机械治理，只在有明确重复样板和领域测试覆盖时小批次迁移。

## 当前暂停区（测试依赖，保留在主文件）

### `generate.py` 剩余暂停区只读复核（2026-06-20，北京时间）

- 我们想做什么
  - 对 `trading_plan_generation_service_generate.py` 现存剩余块做只读边界复核，明确哪些对象已经不再属于低风险壳逻辑，后续不得为了降行数继续机械下沉。
- 为什么要做
  - 当前 `_generate.py` 已从三千行级别降到 `1446` 行；剩余顶层函数已收敛到 10 个，分别连接 risk hard limits、reentry governance、TradingPolicy、Position Sizing、ExitPolicy、order builder 与主生成流程。继续拆这些块会从“解释壳整理”进入“正式交易行为改动”，必须升级为高风险任务。
- 当前暂停区
  - reentry governance 裁决本体：
    - `_apply_reentry_governance_to_risk_hard_limits`
    - 暂停原因：会改变买入权限、分层 cap 与 `risk_hard_limits.evidence` 解释，可能影响正式是否允许重入。
    - 已处理例外：`_load_recent_account_recovery_evidence`、`_load_sector_reentry_evidence_from_snapshot`、`_evaluate_market_recovery_evidence` 已作为 facts-only evidence helper 下沉到 shared；不改变 reentry 阶段判断。
  - risk hard limits / trade permissions / risk context：
    - `_get_shared_risk_manager`
    - `_resolve_base_risk_hard_limits`
    - `_resolve_per_name_cap_from_risk_hard_limits`
    - 暂停原因：直接关系正式风控裁决、RiskManager 实例、是否阻断全部订单、单名仓位上限和诊断一致性。
  - trading policy / market regime / policy closes：
    - `_resolve_market_regime_evidence_for_trading_policy`
    - `_try_build_policy_closes_by_symbol`
    - `_apply_trading_policy_to_canonical_default_team_signals`
    - 暂停原因：会影响持仓 close、买卖动作过滤、市场状态输入和默认团队计划的策略执行。
  - position sizing / exit policy：
    - `_apply_position_sizing_and_exit_policy_to_canonical_default_team_signals`
    - 暂停原因：连接仓位大小、exit policy、apply mode、position sizing diagnostics；任何拆分都要证明仓位输出完全等价。
  - canonical order builder / executable orders：
    - `_build_canonical_order_builder_plan_inputs`
    - `generate_trading_plan_for_date` 内 canonical order builder、governed order builder、held_add experiment order builder 调用段。
    - 暂停原因：连接 seat state、risk hard limits、订单一手规则、订单为空时的正式 reason；不属于低风险壳。
  - 主函数主体：
    - `generate_trading_plan_for_date`
    - 暂停原因：当前仍承担正式计划分支编排、artifact 写盘顺序、diagnostics 聚合、governed/held_add 分支；若拆，需要先做生产者/消费者/产物路径/回滚方式完整影响面分析。
- 后续若要继续治理的前置条件
  - 必须先列清生产者、消费者、正式 artifact 路径、latest/history/manifest 是否受影响；
  - 必须准备 before/after plan artifact 对比样本，至少覆盖 default、per-trader、risk-blocked、no-orders、governed、held_add 分支；
  - 若候选会改变订单、资金、仓位、`risk_hard_limits`、governance cap、Team Signals 正常路径或 Position Sizing 正常路径，停止本轮低风险治理，改为高风险设计任务。

### `team_signals.py` 剩余暂停区只读复核（2026-06-20，北京时间）

- 我们想做什么
  - 对 `trading_plan_generation_service_team_signals.py` 做只读边界复核，明确哪些函数已经进入 Team Signals 正常融合路径，后续不得为了降行数继续机械下沉。
- 为什么要做
  - 当前文件已经把训练充分性、shadow 验收、promotion 与 offline eval 读板类 helper 下沉到 `trading_plan_generation_service_team_signals_verify.py`，主文件顶部保留旧下划线代理壳以维持测试与私有 import surface。剩余主体仍连接 trader signals、arbitration weights、owner/supporting traders、seat ownership、RL metadata 透传、sell/reduce/keep/buy 融合和最终 team signals 输出；继续拆这些块会进入正式 Team Signals 决策语义。
- 当前暂停区
  - verify/readout 代理壳：
    - `_verify_module`
    - `_load_team_learned_fields_verify_summary`
    - `_attach_phase25_observation_context`
    - `_extract_phase25_observation_note`
    - `_append_business_note`
    - `_build_phase25_verify_business_readout`
    - `_load_team_promotion_verify_summary`
    - `_build_promotion_verify_readout`
    - `_load_team_training_sufficiency_summary`
    - `_build_training_sufficiency_readout`
    - `_build_verify_business_readout_from_counts`
    - `_read_json_dict`
    - 暂停原因：真实实现已在 `team_signals_verify.py`；这些函数只是兼容代理壳。后续可删除或改名前必须先确认无测试/旧私有 import surface 依赖。
  - facts-only 统计 / readout 组装：
    - `_quantile_nearest_rank`
    - `_raw_strength_stats_from_signals`
    - `_aggregate_team_learned_fields_summary`
    - `_build_offline_eval_verify_readout`
    - `_trader_held_add_label`
    - `_load_trader_c2_gate_snapshot`
    - `_resolve_promotion_evidence_path_from_offline_eval`
    - `_resolve_trader_c2_gate_readout`
    - `_build_trader_held_add_compare_note`
    - `_build_offline_eval_trader_verify_readout`
    - `_extract_trader_bucket_contract_context`
    - `_extract_trader_action_space_context`
    - `_extract_trader_optimization_context`
    - `_build_d1_v2_gate_context`
    - `_load_team_offline_eval_verify_summary`
    - `_load_team_phase25_verify_summary`
    - `_extract_trader_rl_serving_context`
    - `_build_trader_rl_serving_summary`
    - 暂停原因：这些函数大多 facts-only，但多处与 P2.5 / offline eval / promotion / D1-V2 读板契约相连；若继续迁移，必须先确认 `team_signals_verify.py` 是否能承接且不破坏旧 monkeypatch/import surface。
  - Team Signals 正常融合路径：
    - `_is_rank_based_effective_score_signal`
    - `_resolve_team_behavior_strength`
    - `_resolve_team_policy_entry_score`
    - `_pick_owner_and_supporting_traders`
    - `_build_seat_ownership_summary`
    - `_copy_rl_owner_metadata`
    - `_ensure_team_local_intent_for_owner_action`
    - `_build_team_signals_from_trader_models`
    - 暂停原因：这些函数直接影响 owner/supporting trader、raw_strength/effective score、sell/reduce/keep/buy 融合、目标仓位意图、RL metadata 透传和最终 team signals 输出；不属于低风险壳。
- 后续若要继续治理，应优先从 readout/verify 代理壳做消费者迁移评估；涉及 `_build_team_signals_from_trader_models`、owner/supporting trader、signal_action、target_position 或 local intent 字段时，必须升级为高风险任务。

### `position_sizing.py` 剩余暂停区只读复核（2026-06-20，北京时间）

- 我们想做什么
  - 对 `trading_plan_generation_service_position_sizing.py` 做只读边界复核，明确哪些函数已经进入正式仓位 cap / shrink / fail-closed 语义，后续不得为了降行数继续机械下沉。
- 为什么要做
  - 当前文件直接承接 `TradingPlanGenerationService` 的 Position Sizing wrapper 与 `position_sizing_mode_offline_compare_service`，并被大量仓位语义测试覆盖。主函数 `_apply_position_sizing_to_signals` 会读 volatility evidence、mode policy、score-return calibration、posterior、market regime cap、learning intent shadow trace，并在 enforce 模式改写 `target_position`。这些都不是普通 readout 壳。
- 当前暂停区
  - 基础数值 / 读取工具：
    - `_median`
    - `_try_float`
    - `_dict_or_empty`
    - `_list_or_empty`
    - `_clamp01`
    - `_load_json_dict`
    - 暂停原因：这些是仓位计算链共用基础函数；若迁移，必须先确认 monkeypatch/import surface 与异常降级语义不变。
  - market breadth / stock price overlay evidence：
    - `_score_threshold_for_overlay_exposure`
    - `_load_market_breadth_overlay_fact`
    - `_stock_daily_paths_until`
    - `_load_price_overlay_facts`
    - `_price_overlay_flags`
    - `_apply_sizing_overlay_v0`
    - 暂停原因：虽然带有 facts/readout 字段，但会参与 `bayes_kelly_sizing_overlay_v0` 的 cap/scale/cash_cap 决策；不能按普通 diagnostics helper 低风险拆。
  - learning intent 只读 trace / governed apply guard：
    - `_strength_explanation_contract_from_signal`
    - `_learning_intent_candidate_readonly_trace_from_signal`
    - `_learning_intent_independent_shadow_trace_from_signal`
    - `_learning_intent_successor_outputs_from_signal`
    - `_learning_intent_governed_apply_guard`
    - `_should_allow_scoped_new_buy_entry_guard_relaxation`
    - 暂停原因：这些函数既输出 diagnostics，也承担“不让 shadow / successor intent 接管正式 target_position”的硬边界；继续迁移必须先确认正式字段、legacy 字段删除、guard reason 和 no-behavior-change 语义不变。
  - market regime cap：
    - `_load_index_close_rows`
    - `_market_regime_return_before_asof`
    - `_resolve_market_regime_position_cap`
    - `resolve_market_regime_position_cap_for_trading_policy`
    - 暂停原因：这组函数给 Position Sizing 与 TradingPolicy 共用同一份 market-regime cap 事实；改动会影响正式单票 cap、TradingPolicy 早期风险读法和缺失数据 fail-closed 行为。
  - Bayes / calibration / posterior 分桶：
    - `_bucket_id`
    - `_find_bucket`
    - `_bucket_shrink_from_expected_p10`
    - `_select_bayes_edge_horizon`
    - 暂停原因：这些函数决定 calibration bucket、posterior horizon 和 shrink 因子；迁移错误会直接改变仓位收缩和 diagnostics 解释。
  - Position Sizing 正常 apply 路径：
    - `_apply_position_sizing_to_signals`
    - 暂停原因：这是正式仓位主入口，会在 enforce 模式改写 `target_position`，并处理 auto policy、candidate mode block、market regime overlay、Bayes degrade、volatility cap 和 per-symbol diagnostics；不属于低风险壳。
- 后续若要继续治理，应优先找不参与 `target_position`、cap、posterior shrink、market regime cap、mode policy 或 learning-intent guard 的纯 readout 壳；涉及上述任一项必须升级为高风险任务。

## 历史归档索引

- 完整快照：`docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`
- 2026-06-20/21 的 README 瘦身、manual compat 下沉、selector repair 下沉、generate.py 壳下沉、preflight canonical 收口、local import 批次等详细记录均在完整快照中。
- 已按专题迁出当前索引：
  - `docs/tech_debt/local_import_governance.md`
  - `docs/tech_debt/shim_governance.md`
  - `docs/tech_debt/zservices_governance.md`
  - `docs/tech_debt/tool_script_thinning.md`
