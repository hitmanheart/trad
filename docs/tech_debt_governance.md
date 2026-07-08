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
- 已退役兼容薄 shim：`zinfra.persistence.structures` 不再 re-export `OrderSide / Signal / OrderRequest`；正式消费者统一改用 `share/contracts/trading_signal_contracts.py`，由 `tests/unit/share/contracts/test_trading_signal_contracts.py` 防回流。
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
- 2026-07-06 已完成多批 zservices 低风险 readout / compact / metadata 边界治理，重点覆盖 `held_action_shadow_training_service.py`、`held_action_score_report_service.py`、`held_quality_for_team_gate_shadow_service.py`、`formal_evidence_summary_profit.py`、`formal_evidence_summary_team_gate.py`、`evidence_chain_freshness_service.py`、`formal_evidence_summary_core_compacts.py`、`formal_evidence_summary_layers.py`、`formal_evidence_summary_step_c.py`、`formal_evidence_summary_rl_migration.py`、`held_action_h3_independent_override_readiness_service.py`、`held_action_same_direction_assist_apply_candidate_compare_service.py`、`rl_step_c_system_review_service.py`、`rl_attribution_service.py`、`cloud_review_payload_service.py`、`evaluation_asset_manifest_service.py`、`cognitive_asset_manifest_service.py`、`cache_governance_inventory_service.py`、`structure_intent_research_readout_service.py`、`theme_structure_research_readout_service.py`、`theme_structure_forward_validation_service.py`、`redis_readout_cache_service.py`、`formal_fallback_inventory_service.py`、`context_hub_manifest_service.py`、`context_hub_mongo/index_service.py`、`raw_snapshot_coverage_audit_service.py`、`local_data_coverage_service.py`、`distribution_risk_fact_service.py`、`d1d2_evidence_chain_service.py`、`import_surface_audit_service.py`、`stable_env_shadow_summary.py`、`distribution_t_track_formal_pre_review_service.py`、`invisible_mainline_scan_service.py`、`weekly_evidence_progress_service.py` 与 `paper_trading_feedback_service.py`。
- 本轮追加收窄 `formal_evidence_summary_rl_migration.py`、`held_action_same_direction_assist_apply_candidate_compare_service.py`、`theme_structure_forward_validation_service.py`、`style_fit_shadow_report_service.py` 四个只读/研究读板边界；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 727 降至 658，未改变正式交易、scheduler、训练或模型产物语义。
- 本轮继续收窄 `profit_path_diagnostics_result_builders.py` 赚钱链诊断结果 builder：将稳定 readout 输出补为 `TypedDict`，动态 JSON 输入边界收敛到 `Mapping[str, object]` / `dict[str, object]`，`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 658 降至 629；不改变损耗判断、输出字段、执行事实读取或正式交易语义。
- 本轮继续收窄 `held_action_score_report_service.py` 外围报告契约：补齐 held action score report / trader report / summary / artifacts 的 `TypedDict`，将 JSON helper 与 supervised label/calibration payload 收敛到 `dict[str, object]`，并用最小 `predict()` Protocol 表达 shadow pipeline 边界；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 629 降至 619，不改变 held-action bridge、模型预测规则、formal_candidate 或正式持仓/下单语义。
- 本轮继续收窄 `weekly_s1_s3_readonly_probe_service.py` 只读探针契约：将 JSON helper、S1/S3 probe report、results/write_scope/artifacts 边界收敛到 `dict[str, object]` / `TypedDict`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 619 降至 610，不触发完整 weekly 治理写入链，不改变订单、仓位、selector registry、RL artifact 或正式消费者。
- 本轮继续收窄 `distribution_t_track_backfill_service.py` research-only 回填报告契约：将 plan context、run row、summary、artifacts 和回填 report 补为 `TypedDict`，将下游 research payload 边界收敛到 `dict[str, object]`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 610 降至 601，不改变 snapshot/fact/adjustment/long-window/phase5/formal-pre-review 的调用顺序、写入路径或 history keep 语义。
- 本轮继续收窄 `d1_observation_preflight_service.py` 训练 observation preflight 报告契约：将 fail-closed 报告、sector mapping diag、auto repair hints 和 JSON 写盘边界收敛到 `TypedDict` / `dict[str, object]`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 601 降至 592，不改变 latest_complete_trade_date 选择、CYQ/板块对齐检查、阻断原因或 D1 训练前置语义。
- 本轮继续收窄 `formal_evidence_summary_payload.py` / `formal_evidence_summary_utils.py` formal evidence 聚合与读盘工具壳契约：将 RL closure readiness compact、raw input 汇总边界、JSON helper 和 section filter 收敛到 `TypedDict` / `Mapping[str, object]` / `dict[str, object]`，并兼容旧 `formal_evidence_summary_service.py` 统一导出命名空间；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 592 降至 580，不改变 section 名称、过滤规则、读盘路径或 formal evidence summary 消费语义。
- 本轮继续收窄 `structure_intent_research_readout_service.py` / `theme_structure_research_readout_service.py` 两个 research-only 结构读板契约：将 JSON 读写、safe dict、score rows、brief preview 和输出 payload 边界收敛到 `dict[str, object]`，并保留 `research_only/formal_use_allowed/must_not_read_as` 防误用语义；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 580 降至 569，不改变默认 no-write/显式 write、历史保留、主题状态判断或正式交易/RL 非消费者边界。
- 本轮继续收窄 `formal_fallback_inventory_service.py` fallback 治理库存契约：将 runtime evidence、safe dict、JSON 写盘和 facts-only inventory 输出收敛到 `dict[str, object]`，并补显式 JSON int 收窄；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 569 降至 563，不改变 fallback surface pattern、runtime 扫描路径、保护性 fail-closed 判断或默认写盘语义。
- 本轮继续收窄 `cognitive_asset_manifest_service.py` 认知资产清单契约：将 JSON 读取、测试态 manifest 写盘和输出 payload 收敛到 `dict[str, object]`，并拆开输入资产 payload 与最终 manifest 变量边界；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 563 降至 560，不改变默认 `runtime_data/test` 输出、不污染正式 latest 的约束或 read-only 资产索引语义。
- 本轮继续收窄 `evidence_chain_freshness_service.py` 赚钱证据链新鲜度报告契约：将 JSON 读取、safe dict、测试态报告写盘和输出 payload 收敛到 `dict[str, object]`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 560 降至 556，不改变 stale/window/blocker 判断、post-adopt freshness 读法、默认 `runtime_data/test/evaluation` 输出或禁止覆盖正式 latest 的边界。
- 本轮继续收窄 `data_readiness_service.py` 回测/对照数据就绪 fail-fast 接口：将 `DataReadinessIssue.details` 与 calendar/market-data `context` 从 `dict[str, Any]` 收敛为 `dict[str, object]` / `Mapping[str, object]`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 556 降至 553，不改变交易日历检查、行情缺失 fail-fast、calendar alignment 或正式 offline eval 消费语义。
- 本轮继续收窄 `evaluation_asset_manifest_service.py` / `formal_evidence_summary_profit.py` 评价资产入口地图与 formal profit compact 边界：将 question guide、appendix refs、JSON 读写、manifest 输出、profit aggregate 与 loss layer summary 收敛到 `TypedDict` / `dict[str, object]`，并补显式 JSON int 收窄；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 553 降至 542，不改变 manifest 读取顺序、默认 `runtime_data/test/evaluation` 输出、profit path 字段或 formal summary 旧导出机制。
- 本轮继续收窄 `distribution_risk_shared_loader.py` 出货风险四轨共享加载 helper：将 JSON latest/history 读取返回值和 stock daily future return cache key 从 `Any` 收敛到 `dict[str, object]` / `tuple[object, ...]`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 542 降至 540，不改变 latest/history 优先级、交易日解析、stock daily 缓存失效或 future return 计算语义。
- 本轮继续收窄 `asset_manifest/index_service.py`、`governance_inventory/index_service.py`、`offline_eval_compare/index_service.py`、`research_replay_sandbox/index_service.py` 四个 canonical facade 返回边界：将返回口径从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，保留 `**kwargs: Any` 作为动态 dispatcher 的必要兼容面；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 540 降至 536，不改变 kind 分发、旧 shim guard、输出路径或 schema。
- 本轮继续收窄 `weekly_evidence_progress_service.py` / `paper_trading_feedback_service.py` 两个 facts-only SSOT 读板边界：将 JSON 读取 helper 和 list helper 收敛到 `dict[str, object]` / `list[object]`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 536 降至 534，不改变 weekly evidence mode 统计、paper feedback gate 配置、promotion/paper-only 消费语义或默认写盘路径。
- 本轮继续收窄 `context_hub_manifest_service.py`、`held_quality_for_team_gate_shadow_service.py`、`rl_attribution_service.py` 三个只读 manifest / shadow / attribution 边界：将 context hub 总 manifest 补为 `TypedDict`，并将两个 JSON helper 从 `dict[str, Any]` 收敛为 `dict[str, object]`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 534 降至 531，不改变资料目录写盘、Team Gate shadow 聚合、RL attribution 归因导航或正式交易/RL 消费语义。
- 本轮继续收窄 `formal_evidence_summary_rl_mainline_io.py` RL 主线 I/O 删除可行性只读摘要边界：将动态 context 从 `dict[str, Any]` 收敛为 `Mapping[str, object]`，并显式校验 downstream coordination fields 后再展开；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 531 降至 530，不改变 reward、observation、action_space、training_label、orders、positions 或正式主线变更冻结语义。
- 本轮继续收窄 `context_hub_mongo/index_service.py` context hub Mongo metadata-only 查询索引边界：将 manifest / asset / topic index 输入从 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，并用显式 helper 处理数字和字符串列表；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 530 降至 525，不改变 Mongo collection、metadata-only 文档字段、诊断 CLI、UI 只读查询或文件 SSOT 语义。
- 本轮继续收窄 `trading_plan_briefing_service.py` / `trading_plan_briefing_helpers.py` 正式计划只读简报边界：将 JSON 读写、runtime artifact helper、订单/仓位/市场读板摘要从 `dict[str, Any]` 收敛为 `dict[str, object]`，并显式处理 list / int / float 动态值；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 525 降至 518，不改变正式计划路径解析、current final 读取、T 轨刷新、订单/仓位事实或简报写盘路径。
- 本轮继续收窄 `distribution_phase5_gate_review_service.py` research-only 分轨门槛摘要边界：将 Phase 5 payload、T 轨 review、summary helper 从 `dict[str, Any]` 收敛为 `dict[str, object]` / `Mapping[str, object]`，并显式处理 int / float 动态值；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 518 降至 511，不改变 T 轨活跃门槛、S/R/D retired-candidate 读法、history 写盘、review_case_pack 消费或“不得解释成正式放行”的契约。
- 本轮继续收窄 `distribution_risk_daily_snapshot_service.py` research-only 上游快照边界：将 structure_intent fullscope 窗口、symbol rows、snapshot payload 和 batch payload 从 `dict[str, Any]` 收敛为 `dict[str, object]` / `Mapping[str, object]`，并显式处理 source_rank / 分数 / 列表动态值；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 511 降至 493，不改变 fullscope-only source policy、latest/history 写盘、`distribution_risk_fact` 下游消费字段或 research-only 使用边界。
- 本轮继续收窄 `held_action_formal_candidate_evidence_service.py` formal candidate 只读证据边界：将 reports root context、trader row、same-direction readiness、consumer summary 和输出 payload 从 `dict[str, Any]` 收敛为 `dict[str, object]` / `Mapping[str, object]`，并显式处理计数累加和 readiness 统计；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 493 降至 475，不改变 held_action_score formal_candidate 读法、scheduler plan export best-effort 刷新、正式持仓裁决、订单、Team Gate 权重或 RL 标签边界。
- 本轮继续收窄 `review_memory_service.py` 长期记忆只读产物边界：将 review case pack JSON 读取、长期记忆 payload、active warning 输出与内部 pattern accumulator 从 `dict[str, Any]` 收敛为 `dict[str, object]` / `Mapping[str, object]` / 局部 `TypedDict`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 475 降至 456，不改变 `review_memory_last.json` 字段、history 写盘、pattern 排序、认知提醒消费者或正式交易语义。
- 本轮继续收窄 `distribution_t_track_long_window_eval_service.py` T 轨 research-only 长窗评估边界：将计划 JSON、调整历史、窗口行、trader style 摘要与内部窗口统计从 `dict[str, Any]` 收敛为 `dict[str, object]` / `Mapping[str, object]` / 局部 `TypedDict`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 456 降至 435，不改变 5/10/20/60 日后验代理收益算法、latest/history 写盘、research-only 使用边界或正式 plan adjustment/final plan 语义。
- 本轮继续收窄 `cloud_review_payload_service.py` 云端/新窗口只读输入打包边界：将 artifact JSON、scene artifacts、formal evidence compact、prompt bundle 与训练 batch 选择从 `dict[str, Any]` 收敛为 `dict[str, object]` / `Mapping[str, object]`；`zservices/preflight` 的 `dict[str, Any]` 粗略计数从 435 降至 410，不改变 `cloud_review_payload_last.json` 字段、prompt 模板填充、scene 推断、mainline batch 优先级、云端分析只读边界或正式训练/交易决策语义。
- 后续完成 `held_action_h3_independent_override_readiness_service.py` H3 readiness 只读准入研究卡边界收窄；`zservices/preflight` 显式 `dict[str, Any]` 当前已清零，`zservices` 全体粗略计数降至 3926。后续不建议为了数字追逐必要动态边界，仍按真实消费者、字段稳定性和可验证性小批治理。
- 本轮继续收窄 `buy_path_compression_trace_service.py` 只读追踪工具边界：将 formal plan JSON 读取、signals/rebalance/orders 索引、trace rows 和输出 report 收敛为 `JsonDict` / `JsonRows`；`zservices/review` 的 `dict[str, Any]` 粗略计数从 51 降至 33，`zservices` 全体降至 3908，不改变 buy path compression 分层判断、formal plan 解析入口、写盘路径或正式交易语义。
- 本轮继续收窄 `zservices/monitoring` 只读状态/性能报告边界：将 DataStatusChecker 状态 payload 和 performance report 返回值收敛到 `JsonDict` / `dict[str, object]`；`zservices/monitoring` 的 `dict[str, Any]` 粗略计数从 5 降至 0，`zservices` 全体降至 3903，不改变本地数据目录探测、metadata 读取、过期判断或性能指标算法。
- 本轮继续收窄 `cloud_review_reasoning_service.py` 本地云评审结果物化边界：将 response/payload JSON、primary cause、attribution breakdown、scene/model context 和输出 result 收敛为 `JsonDict` / `JsonRows`；`zservices/review` 的 `dict[str, Any]` 粗略计数从 33 降至 24，`zservices` 全体降至 3894，不改变 schema 校验、fail-closed、scene last/history 写盘或 cloud review auto 消费语义。
- 本轮继续收窄 `cloud_review_provider_config_service.py` provider 配置边界：将 config/profile map、active profile、summary 和 save/load payload 收敛为 `JsonObject = dict[str, object]`；`zservices/review` 的 `dict[str, Any]` 粗略计数从 24 降至 20，`zservices` 全体降至 3890，不改变配置 SSOT、密钥遮蔽、legacy inline key 读取或 save 时剥离真实 `api_key` 的安全契约。
- 本轮继续收窄 `cloud_review_auto_service.py` 自动云评审本地编排边界：将外部 provider 响应、JSON 文本解析、delivery status、scene receipt、request body 和输出 result 收敛为 `JsonDict`；`zservices/review` 显式 `dict[str, Any]` 已清零，`zservices` 全体降至 3870，不改变真实请求路径、provider fail-closed、自动发送开关、receipt 去重或 scheduler best-effort 消费语义。
- 本轮继续收窄 `zservices/sector` facts-only 板块边界：将 `sector_resonance_daily_service.py`、`sector_feature_provider.py`、`sector_validation_service.py` 中的 report/cache/calibration/diagnostics/validation payload 收敛为 `JsonDict` / `JsonRows`；`zservices/sector` 显式 `dict[str, Any]` 已清零，`zservices` 全体降至 3855，不改变 sector_resonance latest/history/manifest、SectorEnv validation 判定、member snapshot policy 或 scheduler refresh 消费语义。
- 本轮继续收窄 `exit_policy_offline_compare_service.py` ExitPolicy 离线对照 facts-only 边界：将 usage contract、正式根校验、offline eval cache、单窗口/批量 report、batch items 与 JSON helper 从 `dict[str, Any]` 收敛为 `JsonDict` / `Mapping[str, object]`，并补只读数值提取 helper；`zservices/trading/exit_policy_offline_compare_service.py` 显式 `dict[str, Any]` 已清零，`zservices` 全体粗略计数从 3232 降至 3214。不改变正式根护栏、plan_root 批量指纹、off-branch cache、offline eval write=False、scheduler metadata 或报告字段语义；本批 Docker/app 验证为 targeted `ruff`、`mypy`、16 个相关 `pytest` 通过。
- 本轮继续收窄 `trade_gate_offline_compare_service.py` TradeGate 离线对照 facts-only 边界：将 usage contract、JSON 读写、信号行、ReplaySignalsStrategy adapter、join stats、报告 payload、候选 metrics 与推荐 payload 从 `dict[str, Any]` 收敛为 `JsonDict` / `SignalRows` / `Mapping[str, object]`，并把嵌套 JSON 与数值读取显式收窄；该文件显式 `dict[str, Any]` 已清零，`zservices` 全体粗略计数从 3214 降至 3182。不改变 workflow 精确配对、date-only/prefix fallback 退役、UnifiedTrainingEvaluator(BACKTEST) 路由、hard constraints、runtime_data last/history 写盘路径或 scheduler/人工审核消费语义；本批 Docker/app 验证为 targeted `ruff`、`mypy`、17 个相关 `pytest` 通过。
- 本轮继续收窄 `phase0_offline_compare_service.py` Phase0 离线对照 facts-only 边界：将 usage contract、JSON 读写、账户快照 context、正式根校验、metrics/effects/compare quality、计划生成成本和最终报告 payload 从 `dict[str, Any]` 收敛为 `JsonDict` / `Mapping[str, object]`，并复用现有数值收窄 helper 处理坏值；该文件显式 `dict[str, Any]` 已清零，`zservices` 全体粗略计数从 3182 降至 3157。不改变正式根护栏、空账户快照拒绝、Phase0 off/on 默认、计划重建长跑护栏、offline_eval write=False、runtime_data last/history 写盘路径或 scheduler metadata 语义；本批 Docker/app 验证为 targeted `ruff`、`mypy`、49 个相关 `pytest` 通过。
- 本轮继续收窄 `max_position_size_offline_compare_service.py` 单票仓位上限离线对照 facts-only 边界：将 usage contract、JSON 读写、账户快照 context、research account snapshot、正式根校验、metrics/effective sample、plan effects、offline eval cache、run_one report 与 batch summary 从 `dict[str, Any]` 收敛为 `JsonDict` / `Mapping[str, object]` / `Sequence[object]`，并显式处理 notes、preflight 和数值读取；该文件显式 `dict[str, Any]` 已清零，`zservices` 全体粗略计数从 3157 降至 3115。不改变 plan_root_prefix 正式根护栏、research_initial_cash 隔离账户、position_sizes 档位、offline_eval cache key、batch/resume、runtime_data last/history 写盘路径或 scheduler metadata 语义；本批 Docker/app 验证为 targeted `ruff`、`mypy`、55 个相关 `pytest` 通过。
- 本轮继续收窄 `position_sizing_mode_offline_compare_service.py` 仓位模式离线对照 facts-only 边界：将 usage contract、JSON 读写、账户快照 context、offline eval cache、校准证据桥、正式根校验、metrics/effects/preflight、fair replay helper 入参、resume/batch item、run_one report 与批量入口从 `dict[str, Any]` 收敛为 `JsonDict` / `Mapping[str, object]` / `Sequence[object]`，并显式处理 notes、preflight 和数值读取；该文件显式 `dict[str, Any]` 已清零，`zservices` 全体粗略计数从 3115 降至 3066。不改变 A/B 同源信号 fair replay、plan_root_a/b 正式根护栏、offline_eval cache key、batch/resume、runtime_data last/history 写盘路径、weekly/policy 消费或 scheduler metadata 语义；本批 Docker/app 验证为 targeted `ruff`、`mypy`、60 个相关 `pytest` 通过。
- 本轮继续收窄 `team_gate_long_window_compare_service.py` Team Gate 长窗研究 sandbox/report 边界：将 JSON 读写、stage progress、snapshot replay payload、per-trader/default plan 进度、summary_only/decision_fast/readout、invalid policy / insufficient trade evidence summary 与主入口返回从 `dict[str, Any]` / `Any` 收敛为 `JsonDict` / `JsonList` / 最小 `Protocol`，并显式处理 int/float/list/dict 动态读取；该文件显式 `dict[str, Any]`、`list[Any]` 与 `Any` 已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 3066 降至 2987。不改变 Team Gate 长窗研究模式、sandbox root 护栏、full_research/decision_fast/summary_only 分支、offline_eval write=False、final_summary/progress 写盘路径、scheduler metadata 或 request inbox 语义；本批还同步收紧 `test_trading_direct_consumer_guard.py` 中两个已不存在的 weekly offline eval direct-import 许可。Docker/app 验证为 targeted `ruff`、`mypy`、68 个相关 `pytest` 通过。
- 本轮继续收窄 `team_gate_long_window_compare_summary/index_service.py` Team Gate 长窗 summary/readout helper 边界：将 compare usage contract、paper replay summary、plan trade lists、order/signature sensitivity、compare scorecard、results diff 与 full research summary 从 `dict[str, Any]` / `list[Any]` / `Any` 收敛为 `JsonDict` / `JsonList` / `JsonRows`，并在调用方 `team_gate_long_window_compare_service.py` 对 `summary.results` 先显式收窄再写 compare readout；该 helper 显式动态类型已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 2987 降至 2958。不改变 Team Gate 长窗主编排、订单敏感性判定、apply-off diff 公式、summary 字段、旧 summary shim guard 或 quality gate 口径；Docker/app 验证为 targeted `ruff`、`mypy`、36 个相关 `pytest` 通过。
- 本轮继续收窄 `training_activity_runtime.py` facts-only 训练运行态状态边界：将 `active_training_tasks.json` 读写、任务清理结果、批量子任务 runtime status、upsert payload 和 list rows 从 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为 `JsonDict` / `JsonRows`，并对 `targets` 等动态列表先显式收窄再遍历；该文件显式动态类型已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 2958 降至 2936。不改变 stale running 清理规则、RL batch lock 检测、runtime_data/tmp 写盘路径、训练 reward/observation/action、模型 latest/history/manifest 或 scheduler request 语义；Docker/app 验证为 targeted `ruff`、`mypy`、64 个相关 `pytest` 通过。
- 本轮继续收窄 `stock_selection_quality_weekly_rollup_service.py` 选股质量周度 rollup 读板边界：将 JSON 读写、weekly rows、window summaries、Pandera readonly alert 输入、聚合临时 payload 与最终报告从 `dict[str, Any]` / `list[dict[str, Any]]` / `list[Any]` 收敛为 `JsonDict` / `JsonRows`，并用 `_int_or_default()`、`_float_list()`、`_mean_float_list()` 显式处理动态数值数组；该文件显式动态类型已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 2936 降至 2920。不改变 ICIR/coverage/topK/decile spread 计算、real/replay lane 判定、Pandera warning/fail-fast 口径、`stock_selection_quality_weekly_rollup_last.json` / history 写盘路径或 LGBM 训练调用语义；Docker/app 验证为 targeted `ruff`、`mypy`、17 个相关 `pytest` 通过。
- 本轮继续收窄 `stock_selection_quality_regime_slice_service.py` 选股质量市场环境切片读板边界：将 JSON 读写、market-env metadata、deduped snapshots、slice rows、kind summaries、Pandera readonly alert 输入、聚合临时 payload 与最终报告从 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为 `JsonDict` / `JsonRows`，并用 `_int_or_default()`、`_float_list()`、`_mean_float_list()`、`_set_or_empty()` 显式处理动态数值数组与交易日集合；该文件显式动态类型已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 2920 降至 2899。不改变 market_env_daily_facts 指针读取、概率轴切片分类、dedupe 规则、ICIR/coverage/topK/decile spread 计算、Pandera warning/fail-fast 口径、`stock_selection_quality_regime_slice_last.json` / history 写盘路径或 LGBM 训练调用语义；Docker/app 验证为 targeted `ruff`、`mypy`、16 个相关 `pytest` 通过。
- 本轮继续收窄 `stock_selection_factor_governance_service.py` 特征组治理只读证据边界：将 JSON 读写、deduped snapshots、registry/group/detail/rollup 聚合与 market context 输出从 `dict[str, Any]` 收敛为 `JsonDict` / `JsonRows` / 局部 dataclass 聚合，并用 `_int_or_default()`、`_float_or_default()`、`_int_dict_or_empty()` 显式处理动态计数与数值字段；该文件显式动态类型已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 2899 降至 2880。不改变特征组治理只读口径、dedupe key、治理建议阈值、`stock_selection_factor_governance_last.json` / history 写盘路径、LGBM 训练后置调用或质量快照消费语义；Docker/app 验证为 targeted `ruff`、`mypy`、14 个相关 `pytest` 通过。
- 本轮继续收窄 `sector_moneyflow_feature_research_service.py` 板块资金流 research-only 初筛边界：将 feature quality、screening、features payload、metadata、dataset parts adapter 与 persist snapshot 从 `dict[str, Any]` 收敛为 `JsonDict` 和显式 typed parts helper，并用 `_int_or_default()`、`_float_or_default()` 处理动态指标读取；该文件显式动态类型已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 2880 降至 2872。不改变 IC/IR、decile/topK、冗余相关性、筛选阈值、`sector_moneyflow_feature_research_last.json` / history 写盘路径或 research-only 禁止接入正式 LGBM/RL/sector_env 主链的契约；Docker/app 验证为 targeted `ruff`、`mypy`、14 个相关 `pytest` 通过。
- 本轮继续收窄 `serving_model_snapshots.py` RL serving 模型快照索引外壳边界：将 JSON 读写、index/trader rows、registry candidate、snapshot entry 与同步返回值从 `dict[str, Any]` 收敛为 `JsonDict` / `JsonRows`，并对 incumbent/bootstrap registry、manifest metadata 与 summary 字段先显式收窄再读取；该文件显式动态类型已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 2872 降至 2859。不改变最近 2 代保留规则、本地/runtime 与 Git export 双写路径、artifact/training_run 复制逻辑、stale row 清理逻辑或 RL latest/manifest/training reward/observation/action 语义；Docker/app 验证为 targeted `ruff`、`mypy`、10 个相关 `pytest` 通过。
- 本轮继续收窄 `scheduler_task_state_service.py` scheduler 任务状态 owner 外壳边界：将 create/list/status/task_to_dict/history JSON 边界从 `dict[str, Any]` 收敛为 `JsonDict` / `JsonRows`，兼容 task field override 改为先构造 `DataUpdateTask` 再显式 `setattr`，避免把宽泛 `object` 继续透传进 dataclass 构造器；该文件显式动态类型已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 2859 降至 2853。不改变任务排队、取消、pending workflow、metadata 合并、历史落盘字段、scheduler boot metadata 或正式 scheduler 消费语义；Docker/app 验证为 targeted `ruff`、`mypy`、13 个相关 `pytest` 通过。
- 本轮继续收窄 `rl_training_runtime_progress.py` RL 训练进度/timing 外壳边界：将 progress payload、runtime_timing/meta、timing summary 与 helper 返回值从 `dict[str, Any]` 收敛为 `JsonDict` / `TypedDict` / Protocol，并对 vector-env timing 的嵌套 dict/list 节点先显式收窄再写入；该文件显式动态类型已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 2853 降至 2848。不改变训练阶段步数、progress 写入频率、progress JSON 字段、timing segment 名称、SB3 callback 运行对象、reward/observation/action 或模型 latest/manifest 语义；Docker/app 验证为 targeted `ruff`、相邻 3 文件 `mypy`、9 个 quality gate `pytest` 通过。
- 本轮继续收窄 `rl_training_runtime_run_context_helpers.py` RL run context 初始化外壳边界：将 meta、runtime_timing、vector_env_config、progress helper factory、initial progress payload 与返回 run context 从 `dict[str, Any]` / `Any` 收敛为 `JsonDict` / `TypedDict` / Protocol，并复用 `rl_training_runtime_progress.py` 的 helper 类型，避免 progress/run-context 两套 callable 契约漂移；该文件显式动态类型已清零，`zservices` 全体 `dict[str, Any]` 粗略计数从 2848 降至 2842。不改变 receipt_id 生成、progress/manifest 路径、run receipt start payload、initial progress payload、训练阶段调用、reward/observation/action 或模型 latest/manifest 语义；Docker/app 验证为 targeted `ruff`、相邻 3 文件 `mypy`、9 个 quality gate `pytest` 通过。
- 本轮继续收窄 `scheduler_workflow_factory.py` scheduler workflow DAG 组装外壳边界：将 host create_task metadata、training schedule base metadata、schedule config 与 per-task metadata 从 `dict[str, Any]` 收敛为 `JsonDict`，清除该文件显式动态类型；`zservices` 全体 `dict[str, Any]` 粗略计数从 2842 降至 2838。不改变 daily/weekly/LGBM workflow 的任务类型、依赖链、优先级、重试次数、metadata 字段、training_schedule 读取逻辑或正式 scheduler 消费语义；Docker/app 验证为 targeted `ruff`、`mypy`、22 个 workflow/schedule/quality gate `pytest` 通过。
- 本轮继续收窄 `trading_plan_generation_service_trader_signals_snapshot.py` 训练证据 summary/readout 外壳边界：将 JSON helper、manifest/shadow 路径解析、required-open-day repair 对齐摘要与 `_summarize_training_evidence` 缓存/返回契约从 `dict[str, Any]` / `list[Any]` 收敛为 `JsonDict` / `Mapping[str, object]` / `list[object]`，并用 `_int_or_zero()` 显式处理报告计数与 timesteps 字段；`zservices` 全体 `dict[str, Any]` 粗略计数从 1244 降至 1235。不改变 learning-fields ready 判定、blocked_reasons、训练 manifest/shadow 读取路径、required-open-day repair 对齐状态、主信号生成、held/reduce 路由、订单、仓位、资金、训练 reward/observation/action 或模型 latest/manifest 语义；Docker/app 验证为 targeted `ruff`、`mypy`、14 个 training evidence summary pytest 与 8 个 held/reduce 路由 pytest 通过。
- 本轮继续收窄 `trading_plan_generation_service_trader_signals_snapshot.py` 的 zero learned-fields summary 与 shadow RL serving summary 附加壳：将 `_zero_learned_fields_summary()`、`shadow_rl_serving_summary` 和 `_attach_shadow_rl_serving_summary()` 从显式动态 dict 收敛为 `JsonDict` / `Mapping[str, object]`；`zservices` 全体 `dict[str, Any]` 粗略计数从 1235 降至 1232。不改变 learning-fields 统计字段、shadow RL serving 诊断字段、主信号生成、held/reduce 路由、订单、仓位、资金、训练 reward/observation/action 或模型 latest/manifest 语义；Docker/app 验证为 targeted `ruff`、`mypy`、14 个 training evidence summary pytest 与 8 个 held/reduce 路由 pytest 通过。
- 本轮继续收窄 `trading_plan_generation_service_trader_signals_snapshot.py` 的 required-open-day repair alignment 只读摘要：将 `_summarize_required_open_day_repair_alignment()` 固定输出容器从显式 `dict[str, Any]` 收敛为 `JsonDict`；本文件显式 `dict[str, Any]` 从 8 降至 7，`zservices` 全体从 759 降至 758。没有改变 repair evidence 读取路径、状态判定、training evidence 主摘要、正式 trader signal builder、held/reduce 路由、订单、仓位、资金、训练 reward/observation/action 或模型 latest/manifest；Docker/app 验证为 targeted `mypy`、`ruff`、21 个 trader signals snapshot 相关 pytest 通过。
- 本轮继续收窄 `trading_plan_generation_service_rebalance_scheduler.py` learning-intent candidate contract / readonly sample / independent producer shadow sample / readonly trace 诊断壳：新增局部 `JsonDict`，将 `_as_dict()`、`_lookup_nested_float()`、`_resolve_learning_intent_trader_style()`、`_learning_intent_independent_shadow_trace_from_signal()`、`_strength_explanation_contract_from_signal()`、`_learning_intent_candidate_readonly_trace_from_signal()`、`build_rebalance_scheduler_intent_adapter_candidate_contract()`、`build_rebalance_scheduler_intent_adapter_candidate_readonly_sample()` 与 `build_learning_intent_independent_producer_shadow_sample()` 的 JSON-like 边界从显式 `dict[str, Any]` / `Any` 收敛为 `JsonDict` / `Mapping[str, object]`；`zservices` 全体 `dict[str, Any]` 粗略计数从 1232 降至 1219。不改变 `apply_rebalance_scheduler()`、static urgency、learning-intent successor enforce/shadow 行为、scheduled target 计算、订单、仓位、资金、训练 reward/observation/action 或模型 latest/manifest 语义；Docker/app 验证为 targeted `ruff`、`mypy`、56 个 rebalance scheduler / formal boundary pytest 与 28 个 position sizing / held action / RL serving switch pytest 通过。
- 本轮继续收窄 `trading_plan_generation_service_team_signals.py` verify/readout 代理壳、learned-fields rollup 计数与 held-add preview 只读展示边界：新增局部 `JsonDict` / `JsonRows`，将顶部代理壳返回、JSON rows、动态计数字段与 evidence snapshot 合并点从显式 `dict[str, Any]` / 直接 `int(object)` 收敛为 JSON-like helper；`zservices` 全体 `dict[str, Any]` 粗略计数从 1219 降至 1204，Team Signals 文件从 53 降至 38。不改变 `_build_team_signals_from_trader_models()`、owner/supporting trader、arbitration weights、seat ownership、buy/sell/reduce/keep 融合、订单、仓位、资金、训练 reward/observation/action 或模型 latest/manifest 语义；Docker/app 验证为 targeted `ruff`、`mypy`、32 个 Team Signals boundary / offline eval verify / held-reduce routing pytest 通过。
- 本轮回到目标点名的核心契约文件 `share/contracts/evaluation_contracts.py`：确认 `EvaluationResult.performance_metrics` 已是 `PerformanceMetrics | None`，继续将 EvaluationConfig/EvaluationResult/EvaluationRequest/EvaluationResponse/EnhancedIndividualConfig 的 JSON-like 配置、metadata、history rows、I/O alias 从显式 `dict[str, Any]` 收敛为 `JsonDict` / `JsonRows`，该文件显式 `dict[str, Any]` 从 18 降至 0；保留 `strategy_instance: Any | None` 作为真实策略对象注入边界，不伪装成 JSON。不改变 PerformanceMetrics 强类型兼容、to_dict 输出字段、评估器入口、回测指标、训练 reward/observation/action、模型 latest/manifest 或正式交易语义；Docker/app 验证为 targeted `ruff`、`mypy`、33 个 evaluation contract / unified evaluator / business integration pytest 通过。
- 本轮继续收窄 `lgbm_training_runtime.py` LGBM 训练 runtime 的配置/诊断 JSON 壳：新增局部 `JsonDict` / `JsonRows`，将 ranker future-return diagnostics、label distribution、market-state slice diagnostics、ranker hyperparams、label spec override、formal context、prepared-input 读取与 shared dataset 结果转交边界从显式 `dict[str, Any]` / 直接 `dict(object)` / `list(object)` / `float(object)` 收敛为 JSON-like helper；`zservices` 全体 `dict[str, Any]` 粗略计数从 1204 降至 1179，LGBM runtime 文件从 53 降至 28。不改变 LightGBM fit、训练样本、label、feature contract、训练参数默认值、模型产物、history/manifest/latest 或 scheduler 消费语义；Docker/app 验证为 targeted `ruff`、`mypy`、6 个 LGBM runtime hyperparams / training profile / paired-control shared dataset pytest 通过。
- 本轮继续收窄 `trading_plan_generation_service_generate_plan_inputs.py` plan-input / seat-state snapshot helper 边界：新增局部 `JsonDict`，将 JSON helper、seat ownership summary、seat_state_snapshot 构造、plan_inputs enrichment、local market data preflight context 与 live/preseed seat budget helper 的内部读取从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict`；`zservices` 全体 `dict[str, Any]` 粗略计数从 1179 降至 1143，文件从 45 降至 9。保留 9 个对外返回面的 `dict[str, Any]`，因为它们仍被正式 `generate.py` 主编排当作动态 payload 继续组装；不改变 plan_inputs 字段、seat_state_snapshot 字段、auto exclusions、local preflight error 语义、订单、仓位、资金、scheduler 消费或模型 latest/manifest；Docker/app 验证为 targeted `ruff`、`mypy`、72 个 generate_plan_inputs pytest 通过。
- 本轮继续收窄 `share/utils/stock_selection_feature_builders.py` 选股特征共享入口的事实行边界：新增局部 `JsonDict` / `_dict_or_empty()`，将 fundamental/fina/market_env/stock_behavior/sector_resonance/fund_flow/structure_intent 等外部事实行输入从显式 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，并将 `_safe_float()` 改为先按数值协议收窄再转换；该文件显式 `dict[str, Any]` 从 46 降至 0，`share` 全体粗略计数降至 232。不改变 v2-v11 特征公式、字段名、缺失值 NaN 语义、feature set registry、LGBM 样本构造、训练 label、模型产物或 latest/manifest；Docker/app 验证为 targeted `ruff`、`mypy`、12 个 feature builder pytest、9 个 feature supply registry pytest、19 个 LGBM dataset/Pandera pytest 通过。
- 本轮继续收窄 `task_request_inbox.py` 的 JSON/readout 外壳边界：新增局部 `JsonDict` / `JsonRows` / `_dict_or_empty()`，将 submit payload、active data-download snapshot readout、JSON 读盘、stable JSON hash、receipt 写盘与 request normalize 的内部容器从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict`；`zservices` 全体 `dict[str, Any]` 粗略计数从 1143 降至 1134，文件从 30 降至 21。保留 `_TaskRequestScheduler.create_task(metadata: dict[str, Any])`、正式 request/receipt 返回面和各 task metadata builder 的动态 dict，因为它们是 scheduler 正式消费契约；不改变 request_type、payload_hash、dedupe、not_before、active download conflict、receipt 字段、create_task 调用或 scheduler 消费语义；Docker/app 验证为 targeted `ruff`、`mypy`、24 个 task_request_inbox pytest 与 1 个 active download readout pytest 通过。
- 本轮继续收窄 `task_request_inbox.py` 的 request summary / task metadata builder 外壳：将 `process_task_request_inbox()` summary、active conflict rows 和各 request_type 局部 metadata 容器从显式 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为已有 `JsonDict` / `JsonRows`；本文件显式 `dict[str, Any]` 从 15 降至 1，`zservices` 全体从 788 降至 774。唯一剩余 `_TaskRequestScheduler.create_task(metadata: dict[str, Any], **kwargs: Any)` 是正式 scheduler 适配 Protocol，不在轻量批次里改；不改变任务类型、优先级、metadata 字段、request/receipt 写盘或 scheduler 消费语义；Docker/app 验证为 targeted `mypy`、`ruff`、24 个 task_request_inbox pytest 通过。
- 本轮继续收窄 `scheduler_handlers_mixin.py` 的 stock-price scheduler JSON/metadata 边界：新增局部 `JsonDict` / `JsonRows` / `_as_rows()` / 数值与集合收窄 helper，将 stock behavior/snapshot sync/asset index refresh 返回、failed rows、weekly redownload rows、raw snapshot evidence、gap repair 诊断读取从显式 `dict[str, Any]` 收敛为 JSON-like mapping；本文件 `dict[str, Any]` 粗略计数从 20 降至 0，`zservices` 全体从 1134 降至 1114。只修复既有 8 个 mypy 类型边界错误，不改变 stock price 日更、prev-day retry、auto weekly redownload、margin delayed retry、raw snapshot coverage、required open-day repair、quarterly refresh、snapshot sync 或 asset index refresh 行为；Docker/app 验证为 targeted `mypy`、`ruff`、17 个 scheduler stock-price/snapshot/gap-repair pytest 通过。
- 本轮继续收窄 `scheduler_core_mixin.py` 的启动 snapshot reconcile / startup gap repair 读板边界：新增局部 `JsonDict` / `JsonRows` / `_as_dict()`，将 recent plan gap rows、snapshot reconcile 输入、startup reconcile 返回和 evidence refresh payload 从显式 `dict[str, Any]` 收敛为 JSON-like mapping；本文件 `dict[str, Any]` 粗略计数从 15 降至 9，`zservices` 全体从 1114 降至 1107。保留 `create_task(metadata)`、task status/snapshot/list、`_task_to_dict()`、training schedule base metadata 等正式 scheduler task metadata/readout surface 的动态 dict；不改变启动任务修复、workflow 创建、任务队列、scheduler job 或正式消费者语义；Docker/app 验证为 targeted `mypy`、`ruff`、12 个 startup gap / snapshot hook pytest 通过。
- 本轮继续收窄 `scheduler_selection_mixin.py` 的 completed-task metadata 回填边界：新增局部 `JsonDict` / `_as_dict()`，将 completed task host 类型从 `Any` 收敛为 `CompletedTaskLike` Protocol，并让 downstream stock selection metadata 回填先显式收窄；本文件 `dict[str, Any]` 粗略计数从 10 降至 7，`zservices` 全体命中行数从 1107 降至 1105。只修复既有 3 个 mypy 类型边界错误，不改变 stock selection 执行、信号 CSV 导出、TradeGate preview、计划文件读取或正式消费者语义；Docker/app 验证为 targeted `mypy`、`ruff`、38 个 scheduler signal/helper/context pytest 通过。
- 本轮继续收窄 `account_snapshot_service.py` 的账户快照 JSON/epoch/evidence 外壳边界：新增局部 `JsonDict`，将 account epoch 读盘、空 dict helper、reset formal seat cash seed evidence、epoch seed evidence、formal seat cash carry-forward snapshot 外壳收敛为 JSON-like mapping，并将从 JSON payload 读取 cash/portfolio value/position qty/deposit/withdraw/fill 金额统一走既有 `_to_float()`；`zservices` 全体命中行数当前复查为 1098。没有改变账户快照 SSOT 路径、现金/持仓/费用/seat cash 计算公式、account_config 字段、formal seat cash carry-forward/repair/rebalance 语义或计划链路消费；Docker/app 验证为 targeted `mypy`、`ruff`、18 个 account snapshot pytest 通过。
- 本轮继续收窄 `production_aligned_replay_service.py` 的 current incumbents / derived reports 读板外壳边界：新增局部 `JsonDict`，将 derived refresh、backfill summary、stock selector snapshot、RL incumbents snapshot、current incumbents override、trader RL registry override 和 current incumbents validation 从显式 `dict[str, Any]` 收敛为 JSON-like mapping，并修复 profit diagnostics artifacts 读取处的 `object.get` 类型逃逸；本文件 `dict[str, Any]` 粗略计数从 52 降至 41，`zservices` 全体命中行数当前复查为 1087。没有改变 replay mode、window sampling、plan backfill、offline eval、交易计划生成、runtime/last/history 写盘、research channel 隔离或正式消费者语义；Docker/app 验证为 targeted `mypy`、`ruff`、30 个 production aligned replay pytest 通过。
- 本轮继续收窄 `production_aligned_replay_service.py` 的 resume / report artifacts 读写外壳边界：将 JSON 读写 helper、resume history item、runtime state 写入、report artifacts 回写、seat ledger summary 读取和 resumed item artifacts 复制收敛为 `JsonDict` / `Mapping` / `MutableMapping`；本文件 `dict[str, Any]` 粗略计数从 41 降至 34，`zservices` 全体命中行数当前复查为 1080。没有改变 resume 命中规则、request fingerprint、report latest/history 路径、runtime state 字段、offline eval replay item 语义、plan backfill 或正式消费者语义；Docker/app 验证为 targeted `mypy`、`ruff`、30 个 production aligned replay pytest 通过。
- 本轮继续收窄 `production_aligned_replay_service.py` 的 request fingerprint 外壳边界：将 request payload 和 current incumbents snapshot 输入从显式 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，并用 `_list_or_empty()` 显式收窄 trader_types / horizons；本文件 `dict[str, Any]` 粗略计数从 34 降至 32，`zservices` 全体命中行数从 1080 降至 1078。没有改变 fingerprint 字段、hash 算法、resume 命中语义、account context、plan generation、report 写盘或正式消费者语义；Docker/app 验证为 targeted `mypy`、`ruff`、30 个 production aligned replay pytest 通过。
- 本轮继续收窄 `production_aligned_replay_service.py` 的 research override / plan-input helper 外壳边界：将 research trading policy override、offline eval seed、research flags、account snapshot 有效性检查、kwargs dict wrapper 等输入从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict`；本文件 `dict[str, Any]` 粗略计数从 32 降至 19，`zservices` 全体命中行数从 1078 降至 1065。没有改变 research override 字段、offline eval seed 写盘路径、plan_inputs 字段、账户快照有效性判定、kwargs 兼容入口或正式消费者语义；Docker/app 验证为 targeted `mypy`、`ruff`、30 个 production aligned replay pytest 通过。
- 本轮继续收窄 `production_aligned_replay_service.py` 的 override loader / plan coverage 只读诊断外壳边界：将两个 research override loader 返回、plan coverage report、fairness qualification 输入输出收敛为 `JsonDict` / `Mapping[str, object]`，并新增 `_int_or_zero()` 显式处理 coverage 计数字段；本文件 `dict[str, Any]` 粗略计数从 19 降至 13，`zservices` 全体命中行数从 1065 降至 1059。没有改变 override 读取、coverage 统计、fair25d replace 判定、historical-only 缺口阻断或 replay 主流程语义；Docker/app 验证为 targeted `mypy`、`ruff`、30 个 production aligned replay pytest 通过。
- 本轮继续收窄 `trading_plan_offline_evaluation_service_report_generators.py` 的 paper trading report 外壳边界：将 initial account snapshot 输入、calendar metadata、initial snapshot payload、signals/raw signals/execution metadata rows、cash-only portfolio history、dropped rows、portfolio/trade/order history 与 execution diagnostics source 收敛为 `Mapping[str, object]` / `JsonDict` / `JsonRows`，并将 initial capital 动态读取改为显式 float helper；本文件 `dict[str, Any]` 粗略计数当前复查为 14，`zservices` 全体命中行数从 1059 降至 1043。没有改变 paper trading replay、zero-target 展开、official order replay、cash-only 账户 SSOT、Pandera 只读告警、offline eval 主报告或 policy tuning 算法语义；Docker/app 验证为 targeted `mypy`、`ruff`、19 个相关 pytest 通过。
- 本轮继续收窄 `trading_plan_offline_evaluation_service_report_generators.py` 的 25d evidence gate / replay row 外壳：将 `_build_effective_fair25d_evidence_gate()` 返回、offline-eval replay 的 `signals_by_date*`、held-add preview、cash/equal-weight baseline 日序列和 `_run_safe()` 返回从显式 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为 `JsonDict` / `JsonRows`；本文件显式 `dict[str, Any]` 从 14 降至 4，`zservices` 全体从 769 降至 759。保留公开 report 返回和主 report/per-horizon 容器的动态 dict，因为它们承载 offline-eval 主报告 schema 和嵌套 result 读写；不改变 offline-eval 主报告字段、paper trading replay、baseline/candidate 评估、Pandera 只读告警、订单、仓位、资金、scheduler、训练 reward/observation/action 或模型 latest/manifest；Docker/app 验证为 targeted `mypy`、`ruff`、19 个相关 pytest 通过。
- 本轮继续收窄 `stock_selector_config_registry.py` 的 selector registry metadata 外壳边界：新增局部 `JsonDict` / `_as_list()`，将 JSON 读写、style-fit shadow metadata、selector model matrix metadata、selector explanation metadata 和 manifest metadata helper 输入从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict`；本文件 `dict[str, Any]` 粗略计数从 39 降至 11，`zservices` 全体命中行数从 1043 降至 1015。没有改变 registry current/history/adopt 主契约、bootstrap 默认、manifest 路径解析、LGBM model path 选择、targeted adopt、scheduler stock selection、auto promotion 或 production replay 消费语义；Docker/app 验证为 targeted `mypy`、`ruff`、9 个相关 pytest 通过。
- 本轮继续收窄 `scheduler_training_mixin_trading_plan_offline_eval.py` 的 offline-eval required-weight precheck / fair25d baseline plan / facts-only readout 壳：新增局部 `JsonDict`、`Mapping` 输入和显式数值 helper，将 JSON 读取、required evidence、research fair25d payload、baseline refresh plan 与若干 best-effort readout 子块从动态 `Any` 读取收敛为 JSON-like mapping；本文件 `dict[str, Any]` 粗略计数从 23 降至 11，`zservices` 全体命中行数从 1015 降至 1004。没有改变 task 创建、scheduler 正式消费、offline_eval 写盘、arbitration weights 刷新、paper auto evolution、订单、仓位、资金、训练 reward/observation/action 或模型 latest/manifest 语义；Docker/app 验证为 targeted `mypy`、`ruff`、9 个 scheduler offline eval pytest 通过。
- 本轮继续收窄 `trading_policy_service.py` 的 TradingPolicy helper/config/readout 外壳：新增局部 `JsonDict`，将 JSON helper、默认配置、policy config 读取、score picker、purchase-lot/carry-forward age readout、market-regime risk readout、market fact shadow v1/v2/v3 诊断、structure-intent/breadth loader 与 idle-cash 子配置读取从显式 `dict[str, Any]` / `Any` `.get()` 收敛为 `Mapping[str, object]` / `JsonDict`；本文件 `dict[str, Any]` 粗略计数从 63 降至 32，`zservices` 全体命中行数从 1004 降至 973。没有改变 `apply_trading_policy()` 主入口、目标现金/换手/止损/现金部署公式、market fact 诊断条件、信号输出、订单、仓位、资金、scheduler 消费、训练 reward/observation/action 或模型 latest/manifest 语义；Docker/app 验证为 targeted `mypy`、`ruff`、74 个 TradingPolicy pytest 通过。
- 本轮继续收窄 `scheduler_stock_selection.py` 的 scheduler stock-selection metadata/top-k/readout 外壳，并补齐 `style_fit_shadow_report_service.py::StyleFitShadowRefreshSummary` 的实际写入字段：将 `_dict_or_empty()`、trader/max-candidate/top-k 归一化、candidate limit guardrail diag、local-history classifier diag 读取从显式 `dict[str, Any]` / TypedDict 误用收敛为 `JsonDict` / `Mapping[str, object]`；本文件 `dict[str, Any]` 粗略计数从 37 降至 24，`zservices` 全体命中行数从 973 降至 960。没有改变候选池生成、stock selection 执行、top-k 业务规则、short-history 过滤语义、snapshot 写盘路径、style-fit shadow 刷新行为、订单、仓位、资金、训练 reward/observation/action 或模型 latest/manifest；Docker/app 验证为 targeted `mypy`、`ruff`、40 个 scheduler helper/style-fit pytest 通过。
- 本轮继续收窄 `scheduler_trader_plan_export.py` 的 trader-plan-export gate/readout 外壳，并补齐 `held_action_score_report_service.py::HeldActionScoreRefreshSummary` 的实际写入字段：将 `JsonDict/JsonList` 从 `Any` 口径改为 `object` 口径，收窄 gate version、tradability snapshot gate summary、accounting health gate summary、distribution T usage boundary 等 helper，并用 `_list_or_empty()` / `_safe_int()` 修复原 baseline mypy 红灯；本文件 `dict[str, Any]` 粗略计数从 45 降至 29，`zservices` 全体命中行数从 960 降至 944。没有改变 plan file 收集、订单汇总、正式导出、accounting health fail-fast、tradability gate 判定、distribution T signoff 语义、订单、仓位、资金、训练 reward/observation/action 或模型 latest/manifest；Docker/app 验证为 targeted `mypy`、`ruff`、17 个 trader-plan-export pytest 通过。
- 本轮继续收窄 `scheduler_trader_plan_export.py` 的 pre-review / refresh metadata / generation config 外壳：将 distribution T formal pre-review JSON、refresh metadata、`generation_cfg` 与 `governance_by_trader` 调用态变量从显式 `dict[str, Any]` 收敛为 `JsonDict` / `Mapping[str, Mapping[str, object]]`；本文件显式 `dict[str, Any]` 从 6 降至 1，`zservices` 全体从 774 降至 769。唯一剩余 `_GenerateTradingPlanForDateFn.plan_inputs` 是正式计划生成 callable 适配协议，不在 scheduler 壳层轻量批次里改；不改变 plan_generation.mode、distribution T signoff、计划生成调用、计划文件、订单、仓位、资金、scheduler、训练 reward/observation/action 或模型 latest/manifest；Docker/app 验证为 targeted `mypy`、`ruff`、38 个 trader-plan-export pytest 通过。
- `distribution_risk_fact_service.py` 本轮不新建第二套事实口径；已复用并扩展 `share/contracts/distribution_risk_contracts.py::DistributionRiskFactDict`，覆盖 producer 当前真实字段，并由 T 轨、provider、UI research 相关消费者测试保护。
- `formal_evidence_summary_core_compacts.py` 本轮将 offline eval、promotion evidence、execution sanity、stock selection quality、style fit shadow 等只读 compact 块补为局部 `TypedDict` 契约；后续已把 `_as_dict/_as_list/_as_int` 统一收窄为 JSON-like helper，并保持旧动态导出兼容。
- 验证口径：每批均按影响面执行 Docker/app targeted `ruff`、`mypy` 与对应消费者 `pytest`；后续继续治理仍必须按消费者、字段稳定性和测试覆盖小批推进。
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
  - 基础 JSON / type helper：
    - `_dict_or_empty`
    - `_optional_dict`
    - `_string_or_empty`
    - `_int_or_zero`
    - `_safe_float`
    - `_json_rows`
    - 暂停原因：这些只负责代理壳、readout 计数和 preview rows 的 JSON-like 类型收窄；不是新增业务 helper，不参与 owner/supporting trader、信号融合、target_position 或订单/仓位/资金决策。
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

### `weekly_governance_review_service.py` JSON helper/readout/top-level 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变周治理编排、写盘路径和 facts-only 输出字段的前提下，把 JSON helper、market breadth 摘要、PositionSizing/ExitPolicy/trader style 只读摘要的 `dict[str, Any]` 收窄到 `JsonDict = dict[str, object]` / `Mapping[str, object]`。
- 为什么要做
  - `weekly_governance_review_service.py` 是 scheduler 周治理任务、UI、review case pack、production aligned replay 与 asset manifest 的共同消费者入口；随意重构风险高。但其中一部分 helper 只是 JSON 读取、写入和只读摘要组装，字段稳定且已有契约测试保护，适合小步治理类型逃逸。
- 治理内容
  - `_safe_write_json`、`_try_read_json`、`_safe_dict` 改为明确 JSON mapping 边界。
  - market breadth、PositionSizing compare/policy alert、ExitPolicy compare、trader style snapshot 等只读摘要 helper 改为 `Mapping[str, object]` 输入与 `JsonDict` 输出。
  - 新增 JSON 标量转换 helper，避免把 JSON 读取出的 `object` 直接传给 `int()` / `float()`。
  - 后续补充将 `generate_weekly_governance_review_report()` 的 `context/out/snap` 顶层边界收窄为 `Mapping[str, object]` / `JsonDict`，并显式拆出 `results`、`artifacts`、`action_items` 三个局部 JSON 容器，避免顶层聚合继续依赖 `dict[str, Any]`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/weekly_governance_review_service.py` passed。
  - Docker/app：`pytest -q tests/services/test_weekly_governance_review_service.py --no-cov` passed。
- 未治理项及原因
  - 当前本文件已无 `dict[str, Any]`；未继续拆分周治理主编排函数。
  - 暂停原因：这是周治理主编排聚合出口，连接 MarketEnv validation、sector validation、walk-forward、TradingPolicy tuning、PositionSizing compare/policy/alert、ExitPolicy compare 与 trader style snapshot；拆函数会改变维护边界和测试面，不属于本批类型边界收窄的必要动作。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：25 -> 0。
  - `zservices/preflight` 粗略计数：410 -> 385；本轮补充后当前总剩余为 101。

### Formal summary 常量与小 helper 类型边界补充（2026-07-07，北京时间）

- 我们想做什么
  - 对 formal evidence summary 里已经只剩少量逃逸的小边界做补充收窄，避免后续 Step C/compact 读板继续扩散 `Any`。
- 治理内容
  - `formal_evidence_summary_step_c_contracts.py`：将 `_SELECTOR_REPAIR_NEXT_HYPOTHESIS_TEMPLATES` 从 `dict[str, dict[str, Any]]` 收窄为 `dict[str, dict[str, object]]`，不改变任何模板字段。
  - `formal_evidence_summary_core_compacts.py`：将 `_build_compact_by_trader(rows)` 入参从 `Any` 收窄为 `object`。
  - 后续补充将 `formal_evidence_summary_core_compacts.py::_as_dict/_as_list/_as_float` 收窄为 `object` / `JsonDict` / `list[object]`，新增 `_as_int` 并纳入 `SERVICE_EXPORT_NAMES`，保持 `formal_evidence_summary_service.py` 旧动态命名空间兼容。
  - 同批将 `formal_evidence_summary_layers.py::_as_dict/_as_list` 收窄为 `object` / `JsonDict` / `list[object]`，并补显式 JSON int/list 收窄。
  - 同批将 `formal_evidence_summary_step_c.py::_as_dict` 和 `_add_rl_step_c_formal_summary_fields(summary)` 收窄为 `JsonDict` 边界，并用 `Sequence[Mapping[str, object]]` 表达只读列表参数，避免可变 list 类型扩散。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy` passed。
  - Docker/app：`pytest -q tests/unit/test_formal_evidence_summary_service.py --no-cov`，37 passed。
  - Docker/app：补充 `pytest -q tests/unit/test_formal_evidence_summary_service.py tests/unit/test_formal_evidence_summary_service_layer_tests.py tests/unit/test_formal_evidence_summary_service_overview_tail_tests.py tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，57 passed。
- 未治理项及原因
  - 当前 formal summary 三个拆分模块已无 `dict[str, Any]`。
  - 暂停原因：未继续把完整 formal evidence summary 顶层输出改成大型 `TypedDict`；该顶层跨 offline eval、promotion、execution、selector、H2/H3、Step C、RL migration 多个读板，完整 TypedDict 会显著增加维护成本，当前 `JsonDict`/局部 `TypedDict` 已满足接口边界收窄目标。
- 当前效果
  - `zservices/preflight` 粗略计数：389 -> 384；本轮补充后当前总剩余为 96。

### `distribution_risk_fact_service.py` research-only fact producer 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `distribution_risk_fact_last/history`、T 轨读取路径、`research_only/formal_use_allowed` 语义和事实字段的前提下，收窄 research-only fact producer 内部 JSON payload 与 component helper 的类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，并将 L2 second-stage evidence、runtime payload resolver、selection snapshot、market/dragon-tiger/intraday component、fact row 输入从 `dict[str, Any]` 收窄为 `JsonDict` / `Mapping[str, object]`。
  - `_safe_dict` 改为返回字符串 key 的 `JsonDict`。
  - component 分数合成处改为先用 `_coerce_float` / `isinstance(list)` 收窄，再读取 confidence 与 hit reasons，避免 JSON `object` 直接进入 `float()` 或 `list()`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/distribution_risk_fact_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_distribution_risk_fact_service.py --no-cov`，7 passed。
  - Docker/app：下游契约 `test_distribution_t_track_plan_adjustment_service.py` + `test_distribution_risk_feature_provider.py`，11 passed。
- 影响面确认
  - 不改变 `DistributionRiskFactReport` 的返回语义，不新增第二套 fact 口径。
  - 不改变 T 轨 final plan adjustment、fact snapshot freeze、provider 读取、UI research 读法。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：21 -> 0。
  - `zservices/preflight` 粗略计数：388 -> 367。

### `formal_evidence_summary_layers.py` 五层职责读板类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 formal evidence 五层职责 completion / handoff / overview 字段、不改变 Step C/H3/Team Gate/RL retention 读法的前提下，收窄只读 layer summary 的输入输出类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 layer 1-5 completion、layer 1 capability handoff、五层 overview 的返回类型从 `dict[str, Any]` 收窄为 `JsonDict`。
  - 将公开 summary 函数输入从 `dict[str, Any]` 收窄为 `Mapping[str, object]`。
  - `_add_responsibility_layer_formal_summary_fields` 在调用公开 summary 前显式用 `_as_dict` 收窄 `summary/raw_inputs` 的动态值。
  - 补 `_json_int_or_raise` 处理 posterior JSON 数字字段，并纳入 `SERVICE_EXPORT_NAMES`，保持 `formal_evidence_summary_service.py` 的旧命名空间动态绑定兼容。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/formal_evidence_summary_layers.py` passed。
  - Docker/app：`pytest -q tests/unit/test_formal_evidence_summary_service.py --no-cov`，37 passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，3 passed。
- 未治理项及原因
  - 当前本文件已无 `dict[str, Any]`。
  - 暂停原因：未继续重写完整五层职责 overview `TypedDict`；现有 `JsonDict` 与局部 `TypedDict` 已覆盖本轮接口边界风险，继续强拆会增加维护成本。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：20 -> 0。
  - `zservices/preflight` 粗略计数：367 -> 347；本轮补充后当前总剩余为 96。

### `formal_evidence_summary_held_action.py` H2/H3 held action 读板类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 H2 same-direction assist gate、H3 frozen/readiness、profitability advisory、formal held 主裁决边界的前提下，收窄 held action formal evidence 摘要的类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 held action score compact、formal candidate compact、apply candidate compare summary、H2 apply request、H3 stage completion、H2 gate summary 等返回边界从 `dict[str, Any]` 收窄为 `JsonDict`。
  - 将相关输入从 `dict[str, Any]` 收窄为 `Mapping[str, object]`。
  - `_add_held_action_formal_summary_fields` 在调用 H2/H3 summary 前显式 `_as_dict` 收窄动态 `summary` 值。
  - 补 `_json_int_or_raise` 处理 held action JSON 数字字段，并纳入 `SERVICE_EXPORT_NAMES`，保持 `formal_evidence_summary_service.py` 旧命名空间动态绑定兼容。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/formal_evidence_summary_held_action.py` passed。
  - Docker/app：`pytest -q tests/unit/test_formal_evidence_summary_service.py --no-cov`，37 passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，3 passed。
- 影响面确认
  - 不改变 `formal_apply_candidate_allowed`、`formal_capital_action_allowed`、`auto_apply_enabled`、`behavior_changed=false`、`formal_holding_decision_override=false` 等语义。
  - 不改变 H2/H3 读板输出字段，不接入订单、仓位、RL reward/observation/action 或正式 held 主裁决。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：31 -> 0。
  - `zservices/preflight` 粗略计数：348 -> 317。

### `review_case_pack_service.py` 案卷外围 helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `runtime_data/review/review_case_pack_last.json` / history、长期记忆上游、cloud review、strategy quality 或正式复盘案卷字段语义的前提下，收窄 review case pack 的外围 JSON/helper 类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 JSON 读写、`_as_dict`、责任拆分静态摘要、focus targets、upstream selection repair priority、RL Step C review 小摘要、analysis appendix references、governance market env summary、offline eval 小摘要、hypotheses builder 等边界从 `dict[str, Any]` 收窄为 `Mapping[str, object]` / `JsonDict`。
  - 补 `_json_int_or_raise` / `_json_float_or_raise`，显式处理 focus 排序、held action 计数和 offline eval 负收益判断中的动态 JSON 标量。
  - 后续补充将 `generate_review_case_pack_report()` 顶层返回注解收窄为 `JsonDict`，并显式标注顶层 `out: JsonDict`；不重写完整案卷 `TypedDict`，不改变任何输出字段。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/review_case_pack_service.py` passed。
  - Docker/app：`pytest -q tests/unit/test_review_case_pack_service.py tests/integration/test_cognitive_runtime_test_isolation.py --no-cov`，6 passed。
- 影响面确认
  - 不改变案卷 latest/history 路径，不改变测试态 `runtime_data/test/review` 隔离，不改变长期记忆主链 `facts -> review_case_pack -> review_memory / strategy_quality`。
  - 不改变正式交易、订单、仓位、RL reward/observation/action、模型 latest/history/manifest 或 scheduler 消费语义。
- 未治理项及原因
  - 当前本文件已无 `dict[str, Any]`。
  - 暂停原因：未继续重写完整案卷 `TypedDict`；该顶层案卷字段横跨 plan/eval/evidence/paper/governance/cognitive/focus/hypotheses/artifacts，完整 TypedDict 会显著增加维护成本，当前 `JsonDict` 已满足本轮接口边界收窄目标。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：32 -> 0。
  - `zservices/preflight` 粗略计数：317 -> 285；本轮补充后当前总剩余为 100。

### `formal_evidence_summary_step_c.py` Step C readout/compact 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 Step C formal evidence 输出字段、五层职责 overview、selector pair review 读法、RL reward/observation/action 或正式交易语义的前提下，收窄 Step C 只读摘要和 compact helper 的类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]` / `JsonDictByField`，将 Step C system review compact、next apply candidate summary、selector pair review row、production candidates、next hypotheses、field matrix overview 等只读 payload 从 `dict[str, Any]` 收窄为明确 JSON-like 摘要字典。
  - 将相关输入改为 `Mapping[str, object]`，并用 `_json_dict_copy` / `_json_dict_list` / `_clean_string_list` / `_as_int_legacy` 显式收窄动态 JSON 值，避免从 `object` 直接迭代、`dict()` 或 `int()`。
  - 将新增 helper 与 `Mapping` 纳入 `SERVICE_EXPORT_NAMES`，保持 `formal_evidence_summary_service.py` 旧命名空间动态绑定兼容。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/formal_evidence_summary_step_c.py` passed。
  - Docker/app：`pytest -q tests/unit/test_formal_evidence_summary_service.py tests/unit/test_formal_evidence_summary_service_layer_tests.py tests/unit/test_formal_evidence_summary_service_overview_tail_tests.py tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，57 passed。
- 影响面确认
  - 不改变 formal evidence summary 的字段名、Step C apply path/status 语义、selector pair adoption recommendation、五层 overview 读法或动态 service 绑定机制。
  - 不接入订单、仓位、资金、RL reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 未治理项及原因
  - 当前本文件已无 `dict[str, Any]`。
  - 暂停原因：未继续重写完整 Step C formal summary 顶层 `TypedDict`；现有 `JsonDictByField`、局部 `TypedDict` 与动态导出测试已覆盖本轮风险。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：50 -> 0。
  - `zservices/preflight` 粗略计数：286 -> 236；本轮补充后当前总剩余为 96。

### `rl_step_c_system_review_service.py` Step C system review payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 Step C 系统复核 latest/history 写入路径、apply path/status 判定、formal deletion safety contract、订单仓位或 RL reward/observation/action 语义的前提下，收窄系统复核 JSON/helper/readout payload 的类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]` / `JsonDictByTrader`，将 JSON 读写、local shadow summary、replacement source shadow、historical candidate replay evidence、system review gate、supplier/candidate lane review、bounded transfer review、ranked_symbols blocking review、decision payload 与 `generate_rl_step_c_system_review()` 输出从 `dict[str, Any]` 收窄为 `JsonDict` / `Mapping[str, object]`。
  - 新增 `_safe_int`，并将动态 JSON 数字与列表读取改为 `_safe_int` / `_safe_list`，避免从 `object` 直接 `int()`、`list()` 或迭代。
  - 保持 `SCHEMA_VERSION`、latest/history 文件名、payload 字段名、`formal_behavior_apply_allowed=false` / `ready_for_formal_deletion` 等安全语义不变。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/rl_step_c_system_review_service.py` passed。
  - Docker/app：`pytest -q tests/unit/test_rl_step_c_system_review_service.py --no-cov`，8 passed。
  - Docker/app：`pytest -q tests/unit/test_formal_evidence_summary_service.py tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，40 passed。
- 影响面确认
  - 不改变 `runtime_data/tmp/rl_step_c_*_system_review_last.json` / history 的写入契约，不改变 formal evidence summary 对 Step C system review 的读取。
  - 不接入订单、仓位、资金、RL reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：39 -> 0。
  - `zservices/preflight` 粗略计数：238 -> 199。

### `structure_intent_phase1a_probe_service.py` research-only fullscope 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 structure intent fullscope 输出根、legacy runtime 根禁写、`symbol_scope=stock_daily_symbols` 默认、research-only 禁止正式使用语义的前提下，收窄结构意图探针报告、统计 row、manifest 和 scheduler metadata summary 的类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows` / `JsonDictBySymbol`，将 JSON helper、label/score row、future path、window report、forward stats、score bucket stats、baseline bucket stats、manifest、refresh summary、顶层 report 输出从 `dict[str, Any]` 收窄到 JSON-like mapping。
  - 新增 `_safe_int`，并将动态 JSON 数字、列表和嵌套统计读取改为 `_safe_int` / `_safe_float` / `_safe_list` / `_safe_dict`。
  - 补 `_forward_horizon_stats` / `_score_bucket_horizon_stats`，集中处理 forward stats 与 score bucket stats 的嵌套 JSON 读取，避免继续散落 `.get(...).get(...)` 式 Any 逃逸。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/structure_intent_phase1a_probe_service.py` passed。
  - Docker/app：`pytest -q tests/unit/test_structure_intent_phase1a_probe_service.py tests/tools/test_build_structure_intent_phase1a_probe.py --no-cov`，13 passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_research_replay_sandbox_index_service.py tests/unit/zservices/jobs/test_scheduler_stock_selection_style_fit_refresh.py --no-cov`，13 passed。
- 影响面确认
  - 不改变 `runtime_data/tmp/structure_intent_fullscope` report/manifest 写盘契约，不恢复 legacy `runtime_data/tmp` 根写盘。
  - 不改变 `FORBIDDEN_USES`、`formal_use_allowed=False`、`research_only=True`、scheduler metadata 只读 summary 或 research sandbox public 入口。
  - 不接入订单、仓位、资金、正式 selector registry、LGBM 正式训练、RL reward/observation/action 或正式交易消费语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：40 -> 0。
  - `zservices/preflight` 粗略计数：199 -> 159。

### `fix_jiaqiang_stage1_rootcause_service.py` RL 阶段 1 根因复核只读报告类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `fix_jiaqiang_stage1_rootcause_last.json` / history 写盘路径、阶段 2 分流口径、`rl_closure_readiness` 判定字段或正式 RL 主脑冻结语义的前提下，收窄阶段 1 根因复核报告的 JSON/helper/readout 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows` / `JsonDictBySymbol` / `JsonDictByTrader`，将 JSON 读取、写入、signal homogeneity 重建、selector money-first 摘要、quality/homogeneity/downstream/boundary/stage2/closure/deferred sections 和顶层 report 输出从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 新增 `_safe_float`，并将动态 JSON 数字、列表、嵌套 dict 读取改为 `_safe_int` / `_safe_float_or_none` / `_safe_float` / `_safe_list` / `_safe_dict`，避免从 JSON `object` 直接 `int()` / `float()` / `.get()`。
  - 对 `compute_team_signal_homogeneity()` 保留显式 `cast(Any, ...)` 兼容旧交易计划生成签名；本批不顺手改交易主链类型签名，避免跨层扩散。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/fix_jiaqiang_stage1_rootcause_service.py` passed。
  - Docker/app：`pytest -q tests/unit/test_fix_jiaqiang_stage1_rootcause_service.py --no-cov`，6 passed。
  - Docker/app：`pytest -q tests/unit/test_rl_step_c_system_review_service.py tests/unit/test_formal_evidence_summary_service.py --no-cov`，45 passed。
- 影响面确认
  - 不改变 `runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json` / history 的写盘契约、artifact 字段或 `history_keep` 行为。
  - 不改变 `formal_mainline_change_allowed=false`、`step_c_review_ready`、`rl_feedback_policy=readonly_shadow_only`、`current_evidence` 字段语义。
  - 不接入订单、仓位、资金、RL reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：54 -> 0。
  - `zservices/preflight` 粗略计数：159 -> 105。
- 未治理项及原因
  - 当时剩余集中在 `held_action_h3_independent_override_readiness_service.py`、`profit_path_diagnostics_service.py`、`distribution_t_track_plan_adjustment_service.py`。
  - 暂停原因：这些分别靠近 H3 formal apply readiness、赚钱链核心诊断和 T 轨 final plan/target_position 调整；继续治理需要单独设计顶层 payload/scene 契约，不能为清数字机械推进。后续已按专项分别完成，见下文。

### `profit_path_diagnostics_service.py` 赚钱链只读诊断 JSON 边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `profit_path_diagnostics_last.json`、scene latest/history 写盘路径、loss layer 判断、五类诊断字段和正式消费者读法的前提下，收窄赚钱链只读诊断主服务的 JSON/helper/readback 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows` / `JsonDictByTrader`，将 JSON 读取、写入、formal/replay plan readback、paper execution facts、held action shadow watch、scene input 和顶层 payload 输出从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 新增 `_i()`，将动态 JSON 计数字段读取改为显式 int 收窄，避免从 `object` 直接 `int()`。
  - 保留 `profit_path_diagnostics_result_builders.py` 既有 builder 契约，不改 `team_value_add`、`buy_path_dilution`、`seat_capacity_pressure`、`behavior_quality_watch`、`loss_layer_summary` 的输出字段和判断逻辑。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/profit_path_diagnostics_service.py` passed。
  - Docker/app：`pytest -q tests/unit/test_profit_path_diagnostics_service.py --no-cov`，11 passed。
  - Docker/app：`pytest -q tests/unit/test_review_case_pack_service.py tests/unit/test_trading_plan_briefing_service.py tests/unit/test_rl_step_c_system_review_service.py --no-cov`，16 passed。
  - Docker/app：`pytest -q tests/unit/zui/test_icir_tools_and_quality_pages.py tests/unit/zservices/preflight/test_offline_eval_compare_index_service.py --no-cov`，17 passed。
- 影响面确认
  - 不改变 `runtime_data/profit_path_diagnostics_last.json`、`runtime_data/profit_path_diagnostics_scene_last/*.json`、`runtime_data/profit_path_diagnostics_history/*.json` 的路径和字段口径。
  - 不新建第二套 `offline_eval / promotion_evidence / profit_path_diagnostics`，不改变 formal evidence、review case、trading briefing、RL Step C、scheduler metadata、UI 和 production aligned replay 的消费语义。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler request 消费。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：33 -> 0。
  - `zservices/preflight` 粗略计数：96 -> 63。
- 未治理项及原因
  - 当时仍需单独专项处理的是 `held_action_h3_independent_override_readiness_service.py`（42）和 `distribution_t_track_plan_adjustment_service.py`（21）。
  - 暂停原因：前者靠近 H3 formal apply readiness，后者靠近 T 轨 final plan / target_position 调整；继续治理需要单独设计和更宽消费者验证，不能为清数字机械推进。后续已优先处理 T 轨类型边界，见下一节。

### `distribution_t_track_plan_adjustment_service.py` T 轨盘前修订 JSON 边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `baseline -> final` 两层正式读法、`formal_active` 写 final 条件、出货风险调整公式、scheduler/request 显式入口和 fail-closed 语义的前提下，收窄 T 轨盘前修订服务的 plan/fact/report JSON 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows` / `JsonDictBySymbol`，将 plan 读取、龙虎榜就绪快照、distribution risk fact map、冻结输入快照、调整 summary 和顶层 payload 从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 新增 `_as_list()` 并复用 `_as_dict()`，将 `summary.get(...)` 后的列表、行对象、risk snapshot 和 no-adjustment diagnostics 改为显式收窄。
  - 保留 `_apply_signal_adjustments()` 的 target_position 调整规则、订单移除规则、metadata 写入和 contract validation 调用顺序。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/distribution_t_track_plan_adjustment_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_distribution_t_track_plan_adjustment_service.py --no-cov`，9 passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_scheduler_trader_plan_export_distribution_adjustment.py tests/zservices/jobs/test_scheduler_signal_export.py --no-cov`，8 passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_distribution_t_track_formal_pre_review_service.py tests/unit/trading_plan_briefing_service_tail_tests.py --no-cov`，6 passed。
- 影响面确认
  - 不改变 `reports/trader_plans/{date}/trading_plan_baseline.json`、`trading_plan_final.json`、`runtime_data/distribution_plan_adjustment_last.json` 或 history 写盘语义。
  - 不改变 `distribution_t_track_pre_open_adjustment` 自动入口、`TRADER_PLAN_EXPORT` 显式 request 入口、`usage_boundary` 三档含义或 formal pre-review/briefing 消费口径。
  - 不接入订单、仓位、资金、RL reward/observation/action、模型 latest/history/manifest 以外的新路径；本批只是类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：21 -> 0。
  - `zservices/preflight` 粗略计数：63 -> 42。
- 未治理项及原因
  - 当时仅剩 `held_action_h3_independent_override_readiness_service.py`（42）。
  - 暂停原因：该文件横跨 H3 dry-run / small-scope formal apply / real plan cache probe / manual release decision / readiness summary，靠近 formal apply readiness；继续治理需要单独 no-write 设计和更宽 H3 消费者验证。后续已完成专项治理，见下一节。

### `held_action_h3_independent_override_readiness_service.py` H3 readiness JSON 边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 H3 dry-run、小范围 formal apply 只读准入研究卡、真实 plan cache probe、manual release decision 和 readiness summary 消费语义的前提下，收窄 H3 readiness 服务的 JSON/helper/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 JSON 读取、fixture diff、plan cache scan、summary 组装和 `generate_held_action_h3_independent_override_readiness()` 顶层输出从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - `_extract_plan_signals()` 保留原 plan row 引用，确保 probe 对 `candidate_plan` 的保护性标记仍写回原对象；没有用复制后的 dict 掩盖真实行为。
  - 保留订单、仓位、target position、action hint、signal action、projection、seat action mode 等保护字段的 blocked / forbidden 语义。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/preflight/held_action_h3_independent_override_readiness_service.py` passed。
  - Docker/app：`pytest -q tests/unit/test_held_action_h3_independent_override_readiness_service.py --no-cov`，19 passed。
  - Docker/app：`pytest -q tests/unit/test_build_held_action_h3_independent_override_readiness_cli.py tests/unit/test_formal_evidence_summary_service.py tests/unit/test_formal_evidence_summary_service_overview_tail_tests.py tests/unit/test_review_case_pack_service.py tests/unit/test_trading_plan_briefing_service.py --no-cov`，50 passed。
- 影响面确认
  - 不改变 `runtime_data/tmp/held_action_h3_independent_override_readiness_last.json` 或 history 写盘路径。
  - 固定保留 `formal_apply_allowed=false`，不改变正式持仓裁决、订单、Team Gate 正式权重、RL 标签、训练 reward/observation/action 或正式 scheduler 消费语义。
  - 不改变 formal evidence summary、trading plan brief、review case pack、cloud review/manual diagnosis 的消费字段。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：42 -> 0。
  - `zservices/preflight` 粗略计数：42 -> 0。
  - `zservices` 全体粗略计数：3968 -> 3926。
- 未治理项及原因
  - `zservices/preflight` 显式 `dict[str, Any]` 当前已清零；后续不建议为了数字追逐必要动态边界。
  - 全 `zservices` 仍有较多 `dict[str, Any]`，热点集中在 `trading`、`training`、`data`、`jobs`。后续必须先 no-write 评估真实消费者和回滚方式，避免误碰正式交易、训练、调度和资金主链。

### `validation_report_utils.py` MarketEnv validation 工具壳类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `market_env_validation_last.json` / history 写盘路径、MarketEnv 只读验证口径、动态 service export 列表或 daily facts / 指数日线读取语义的前提下，收窄 MarketEnv validation 通用工具壳的 JSON/metric row 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 JSON 读写、pointer payload、market breadth snapshot、sector env validation snapshot、future-by-label summary、shadow candidate summary 和 candidate metric helper 从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 新增 `_safe_int()`，用于 shadow candidate metric row 的 `sample_count` 排序，避免从 JSON `object` 直接 `int()`。
  - 修复动态绑定约束：导出函数内部不引用仅存在于 utils 模块 globals 的 `cast()`，避免 `validation_report_service.py` 重新绑定后运行时 `NameError`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_utils.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service.py tests/unit/zservices/market_env/test_validation_report_market_breadth.py --no-cov`，4 passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，3 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service_summary_tail_tests.py::test_generate_market_env_validation_report_writes_artifacts_and_summary --no-cov`，1 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_retired_validation_report_zero_consumer_helpers_stay_removed tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_handles_single_index_mode tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_reads_custom_pointer_path --no-cov`，3 passed。
- 影响面确认
  - 不改变 MarketEnv validation 的输出字段、概率/标签解释口径、`market_env_daily_facts` 读取、指数日线读取或 `SERVICE_EXPORT_NAMES`。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate 或正式 MarketEnv latest pointer。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：14 -> 0。
  - `zservices/market_env` 粗略计数：619 -> 605。
  - `zservices` 全体粗略计数：4587 -> 4573。
- 未治理项及原因
  - MarketEnv 剩余主要集中在 `validation_report_service.py`、`validation_report_multi_index_axis.py`、`validation_report_low_volatility.py` 等大报告/评价口径文件。
  - 暂停原因：这些文件包含 MarketEnv 五轴评价、弱监督候选、概率/标签对照等只读但高语义报告；后续应按单个 review helper 小批治理，不应为降数字整体重写。

### `validation_report_probability_boundary_helpers.py` MarketEnv 概率边界 helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv 概率边界样本筛选、flatness 小修复只读候选设计、`SERVICE_EXPORT_NAMES` 动态导出或 validation report 写盘语义的前提下，收窄概率边界 helper 的 JSON row / candidate payload 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_probability_boundary_rows_for_frame()` 输出行和 `_build_probability_flatness_confidence_small_repair_candidate()` 返回 payload 从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将 flatness / transition boundary / four-axis scope / shadow read 输入从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`。
  - 避免新增未导出的 runtime helper；`boundary_count` 复用已导出的 `_safe_float()` 做显式数值收窄，防止 `validation_report_service.py` 动态绑定后出现运行时缺名。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_probability_boundary_helpers.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_probability_distribution_shape_review_flags_flat_model_probabilities tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_handles_single_index_mode tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_reads_custom_pointer_path --no-cov`，3 passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，3 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service.py tests/unit/zservices/market_env/test_validation_report_market_breadth.py --no-cov`，4 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service_summary_tail_tests.py::test_generate_market_env_validation_report_writes_artifacts_and_summary --no-cov`，1 passed。
- 影响面确认
  - 不改变 probability boundary rows 的筛选条件、字段名、flatness candidate 口径、MarketEnv validation 输出路径或动态导出名单。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、MarketEnv active pointer 或正式交易消费者。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：9 -> 0。
  - `zservices/market_env` 粗略计数：605 -> 596。
  - `zservices` 全体粗略计数：4573 -> 4564。
- 未治理项及原因
  - MarketEnv 剩余仍主要集中在大报告/评价口径文件；下一批应继续选择单一 helper 或单一 review 函数，避免整体改写 `validation_report_service.py`。

### `validation_report_multi_index_axis_location_helpers.py` MarketEnv 位置轴 helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变位置轴 bucket 规则、跨指数/年度稳定性判断、五轴优先级排序、`SERVICE_EXPORT_NAMES` 动态导出或 validation report 写盘语义的前提下，收窄位置轴 helper 的 JSON row / review payload 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将位置轴 bucket summary、target-vs-rest row、stability read、standalone validation review 和 axis priority review 返回值从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将 `_safe_float_values()` 输入收窄为 `Sequence[Mapping[str, object]]`，避免 list 不变性导致的类型逃逸。
  - 将 `sample_count` 动态 JSON 读取改为 `_safe_float()` 后显式转 int，避免直接 `int(object)`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_multi_index_axis_location_helpers.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_location_axis_standalone_validation_summarizes_position_buckets tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_location_axis_stability_read_requires_cross_index_and_year_support --no-cov`，2 passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，3 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service_summary_tail_tests.py::test_generate_market_env_validation_report_writes_artifacts_and_summary --no-cov`，1 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service.py tests/unit/zservices/market_env/test_validation_report_market_breadth.py --no-cov`，4 passed。
- 影响面确认
  - 不改变位置轴 `drawdown_from_60d_high / rally_from_60d_low` 分桶规则、stability blocker、axis priority gap score 或正式输出字段。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、MarketEnv active pointer 或正式交易消费者。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：8 -> 0。
  - `zservices/market_env` 粗略计数：596 -> 588。
  - `zservices` 全体粗略计数：4564 -> 4556。
- 未治理项及原因
  - `validation_report_multi_index_axis_contract_helpers.py` 虽然也有小批类型边界，但包含 RL observation 预检和 contract draft，下一批治理前需单独 no-write 复核消费者与验证矩阵。

### `validation_report_multi_index_axis_contract_helpers.py` MarketEnv observation contract 预检 helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变五轴 observation 候选字段、位置轴 RL observation 预检 blocker、转折轴漏报误报画像、`SERVICE_EXPORT_NAMES` 动态导出或 validation report 写盘语义的前提下，收窄 observation contract 预检 helper 的 JSON/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 axis observation candidate spec、location axis RL observation precheck、transition miss/false-positive profile review 返回值从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将三个 review 函数入参从可变 `dict[str, Any]` 收窄为 `Mapping[str, object]`。
  - 将 `_as_dict()` / `_as_list()` 收窄为 `JsonDict` / `list[object]`，并用 `_safe_float()` 显式处理 missed count 数字读取。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_multi_index_axis_contract_helpers.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_location_axis_rl_observation_contract_precheck_stays_readonly --no-cov`，1 passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，3 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service_summary_tail_tests.py::test_generate_market_env_validation_report_writes_artifacts_and_summary --no-cov`，1 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service.py tests/unit/zservices/market_env/test_validation_report_market_breadth.py --no-cov`，4 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_handles_single_index_mode tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_reads_custom_pointer_path --no-cov`，2 passed。
- 影响面确认
  - 不改变 `candidate_observation_fields`、`proposed_contract_draft`、`offline_ablation_plan`、promotion blockers、transition miss/false-positive 业务读法或 `must_not_read_as`。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、MarketEnv active pointer 或正式交易消费者；本批只是只读 report 类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：7 -> 0。
  - `zservices/market_env` 粗略计数：588 -> 581。
  - `zservices` 全体粗略计数：4556 -> 4549。
- 未治理项及原因
  - MarketEnv 剩余仍集中在大报告/评价口径和训练 runtime 文件；后续继续优先单一 helper 小批治理，避免整体改写主报告入口或训练链路。

### `validation_report_multi_index_axis_review_helpers.py` MarketEnv 五轴验收 review helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变五轴验收、四弱轴评价方法、趋势/转折主线 review 口径、`SERVICE_EXPORT_NAMES` 动态导出或 validation report 写盘语义的前提下，收窄 review helper 的 JSON/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_as_dict()` / `_as_list()`、三个 `_build_*_review()` 入口和返回 payload 从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将 axis rows 聚合改为显式 `_as_dict()` 收窄；`_rank_for_summary` 使用已导出的 `_safe_float()` 显式转 int，避免动态 JSON 值直接 `int(object)`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_multi_index_axis_review_helpers.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，3 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service_summary_tail_tests.py::test_generate_market_env_validation_report_writes_artifacts_and_summary --no-cov`，1 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service.py tests/unit/zservices/market_env/test_validation_report_market_breadth.py --no-cov`，4 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_handles_single_index_mode tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_reads_custom_pointer_path --no-cov`，2 passed。
- 影响面确认
  - 不改变 `acceptance_status`、`ready_for_rl_observation`、`ready_for_trading_or_position_signal`、`formal_consumers`、`must_not_read_as`、四弱轴评价读法或趋势/转折主线 blocker。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、MarketEnv active pointer 或正式交易消费者；本批只是只读 report 类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：5 -> 0。
  - `zservices/market_env` 粗略计数：581 -> 576。
  - `zservices` 全体粗略计数：4549 -> 4544。
- 未治理项及原因
  - MarketEnv 剩余仍集中在概率置信 review、语义/低波大报告、训练 runtime 和模型管理文件；后续继续优先单一 helper 小批治理，不整体改写主报告入口、训练链路或正式模型产物链路。

### `validation_report_probability_confidence_review_helpers.py` MarketEnv 置信/概率 review helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变置信稳定漏斗、修复路线、trace gate、flatness calibration、概率边界归因、`SERVICE_EXPORT_NAMES` 动态导出或 validation report 写盘语义的前提下，收窄置信/概率 review helper 的 JSON/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_as_dict()` / `_as_list()`、共识 pair rows、四个 `_build_*_review()` 入口和返回 payload 从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将 `sample_count`、`index_count`、trace missing count、probability driver count 等动态 JSON 数字读取统一经 `_safe_float()` 显式转 int/float。
  - 将 driver / trace row 聚合改为显式 `_as_dict()` 收窄，避免在 `object` JSON 值上直接 `.get()` 或 `int()`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_probability_confidence_review_helpers.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service_summary_tail_tests.py::test_generate_market_env_validation_report_writes_artifacts_and_summary --no-cov`，1 passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，3 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service.py tests/unit/zservices/market_env/test_validation_report_market_breadth.py --no-cov`，4 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_handles_single_index_mode tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_reads_custom_pointer_path --no-cov`，2 passed。
- 影响面确认
  - 不改变 `driver_rate` 排序、repair route、trace completeness 判定、非模型预测来源策略、flatness status、transition false-positive probability boundary read 或 `must_not_read_as`。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、MarketEnv active pointer、模型参数或正式交易消费者；本批只是只读 report 类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：11 -> 0。
  - `zservices/market_env` 粗略计数：576 -> 565。
  - `zservices` 全体粗略计数：4544 -> 4533。
- 未治理项及原因
  - MarketEnv 剩余仍集中在语义/低波大报告、训练 runtime、模型管理、market index risk facts 等文件；后续应按真实消费者分批，不为数字清零整体重写报告主链或训练/模型产物链路。

### `validation_report_multi_index_axis_boundary_helpers.py` MarketEnv 四轴边界 helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变四轴修复聚焦、minimal candidate rule、shadow replay、boundary exclusion/split 只读判定、`SERVICE_EXPORT_NAMES` 动态导出或 validation report 写盘语义的前提下，收窄四轴边界 helper 的 JSON/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_as_dict()` / `_as_list()`、profile、rule row、rule draft、shadow replay、exclusion/split review 等边界从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将 `sample_count`、medium volatility count、rule sample count 等动态 JSON 数字读取统一经 `_safe_float()` 显式转 int/float。
  - 将 axis rows、top pair rows、rule rows、decision specs 聚合改为显式 `_as_dict()` / `_as_list()` 收窄，避免直接在 `object` JSON 值上 `.get()`、迭代或 `int()`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_multi_index_axis_boundary_helpers.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service_summary_tail_tests.py::test_generate_market_env_validation_report_writes_artifacts_and_summary --no-cov`，1 passed。
  - Docker/app：`pytest -q tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py --no-cov`，3 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_handles_single_index_mode tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_generate_market_env_validation_report_reads_custom_pointer_path tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_write_market_env_boundary_candidate_pointer_artifact_is_tmp_only tests/unit/zservices/market_env/validation_report_service_extracted_tests.py::test_write_market_env_boundary_candidate_pointer_narrows_downward_split_rows --no-cov`，4 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service.py tests/unit/zservices/market_env/test_validation_report_market_breadth.py --no-cov`，4 passed。
- 影响面确认
  - 不改变 candidate rule 筛选条件、boundary pair 归一化、shadow replay metric 方向、exclusion/split decision、训练 blocker、`formal_consumers`、`ready_for_formal_promotion` 或 `must_not_read_as`。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、MarketEnv active pointer、模型参数、candidate artifact 或正式交易消费者；本批只是只读 report 类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：27 -> 0。
  - `zservices/market_env` 粗略计数：565 -> 538。
  - `zservices` 全体粗略计数：4533 -> 4506。
- 未治理项及原因
  - MarketEnv 剩余仍集中在 `validation_report_service.py`、`validation_report_multi_index_axis.py`、`validation_report_low_volatility.py`、`training_runtime.py`、`market_env_rootcause_report_service.py`、`validation_report_semantic.py` 等大入口或高语义链路。
  - 后续继续优先拆出的只读 helper；训练 runtime、模型管理、主报告大入口和正式消费者相关链路必须单独 no-write 设计，不应为计数清零整体改写。

### `market_breadth_service.py` MarketEnv 市场广度 facts-only 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变市场广度快照数据源、last/history 写盘路径、三源 crosscheck、consumers allowed/forbidden 或 MarketEnv 只读消费语义的前提下，收窄 market breadth facts-only JSON payload 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 JSON 写盘、daily counts、MarketEnv direction、sector breadth、crosscheck、error payload、最终 report payload 从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将 `symbol_count`、涨跌平家数、invalid count 等动态 DataFrame/JSON 数字读取统一经 `_safe_float()` 显式转 int。
  - 将 crosscheck 输入改为只读 `Mapping[str, object]`，避免函数签名表达可变动态 payload。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/market_breadth_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_market_breadth_service.py --no-cov`，3 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_market_breadth.py --no-cov`，1 passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_validation_report_service.py tests/unit/zservices/market_env/test_validation_report_market_breadth.py --no-cov`，4 passed。
- 影响面确认
  - 不改变 stock daily / sector daily / market_env_daily_facts pointer 读取、rolling window、health_state、crosscheck signal、错误 payload、latest/history artifact 路径或默认 write 行为。
  - 不接入交易计划、选股、LGBM、RL reward/observation/action/label、订单、仓位、Team Gate 或资金行为；市场广度仍只是 facts-only 只读旁证。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：11 -> 0。
  - `zservices/market_env` 粗略计数：538 -> 527。
  - `zservices` 全体粗略计数：4506 -> 4495。
- 未治理项及原因
  - MarketEnv 剩余热点仍集中在主报告、大语义报告、训练 runtime、模型管理和指数风险 facts；后续继续按消费者和风险分层治理，不把 facts-only 旁证治理扩大成正式数据链路改造。

### `regime_similarity_service.py` MarketEnv 相似环境 facts-only 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `market_env_daily_facts` 指针读取、12 维模型特征/scaler 复用、相似度算法、测试态输出根、last/history 写盘路径或 scheduler 任务语义的前提下，收窄 MarketEnv 相似环境 facts-only JSON payload 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 JSON 写盘、pointer 读取、safe dict、概率摘要、最终 report payload 和 similar days 从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 新增局部 `_safe_float()`，显式处理 pointer feature count、历史距离等动态 JSON / DataFrame 数字值。
  - 拆分 missing-feature fail-closed payload 与正常 report payload 变量，避免同一 `out` 变量跨分支承载不同契约。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/regime_similarity_service.py` passed。
  - Docker/app：`pytest -q tests/unit/test_regime_similarity_service.py --no-cov`，2 passed。
  - Docker/app：`pytest -q tests/integration/test_cognitive_runtime_test_isolation.py --no-cov`，1 passed。
  - Docker/app：`pytest -q tests/unit/test_cognitive_layer_contracts.py tests/unit/test_scheduler_cognitive_tasks_wiring.py --no-cov`，4 passed。
- 影响面确认
  - 不改变 daily facts CSV 选择、feature profile、feature_names、scaler 加载/transform、top_k 相似日排序、probability summary、测试态 runtime_data/test 隔离或 scheduler cognitive task 接线。
  - 不接入 RL observation/reward/action、模型 latest/history/manifest、MarketEnv active pointer、交易计划、订单、仓位、Team Gate 或资金行为；本批仍是 facts-only 相似环境提示。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：9 -> 0。
  - `zservices/market_env` 粗略计数：527 -> 518。
  - `zservices` 全体粗略计数：4495 -> 4486。
- 未治理项及原因
  - MarketEnv 剩余热点继续集中在主报告、大语义报告、训练 runtime、模型管理和指数风险 facts；后续需要按消费者与写盘/模型风险分层，不应把相似环境提示治理扩大成模型训练或正式决策链路改造。

### `validation_report_multi_index_axis_consensus_helpers.py` MarketEnv 多指数共识 helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变多窗口轴驱动汇总、多指数共识排序、语义错配统计、边界事实分类、`SERVICE_EXPORT_NAMES` 动态导出或 validation report 写盘语义的前提下，收窄多指数共识 helper 的 JSON/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 top mismatch、轴驱动 breakdown、多窗口 summary、多指数 consensus、neutral boundary fact classification 等返回和局部 rows 从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将动态 JSON 数字读取统一改为 `_safe_float()` 后再转整数，避免 `object` 直接进入 `int()`；保留原有非数字按 0 处理的容错口径。
  - 调整 axis driver / mismatch pair / fact profile 的 list item 读取，先收窄为 dict 再访问字段，避免动态 payload 类型逃逸。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_multi_index_axis_consensus_helpers.py` passed。
  - Docker/app：summary 写盘场景 1 passed。
  - Docker/app：dynamic exec install guard 3 passed。
  - Docker/app：extracted/single-index/custom pointer 场景 3 passed。
  - Docker/app：MarketEnv validation 基础入口 3 passed，market breadth validation 1 passed。
- 影响面确认
  - 不改变 driver rate/severity 计算、top axis 选择、semantic mismatch pair 聚合、neutral boundary fact classification 合并、输出字段或写盘路径。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、MarketEnv active pointer、模型参数、latest/history/manifest 或正式交易消费者；本批只是只读 validation report 类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：22 -> 0。
  - `zservices/market_env` 粗略计数：518 -> 496。
  - `zservices` 全体粗略计数：4486 -> 4464。
- 未治理项及原因
  - MarketEnv 剩余热点仍集中在 `validation_report_service.py`、`validation_report_multi_index_axis.py`、`validation_report_low_volatility.py`、`training_runtime.py` 等更靠近主报告编排或训练 runtime 的文件；后续必须继续按消费者、写盘和模型风险分层小批推进，不能为了清数字强拆正式主链。

### `validation_report_market_env_core.py` MarketEnv validation core helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变当前 MarketEnv validation core 计算、label candidate 评审、shadow training spec 只读口径、`SERVICE_EXPORT_NAMES` 动态导出或 validation report 写盘语义的前提下，收窄核心 helper 的 JSON/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_as_dict()` / `_as_list()`、turning delta、run length、turn guard、label candidate、weak label rootcause、model label repair design review、shadow training spec review、shadow run preflight readiness 等返回和局部 rows 从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将动态 JSON 计数差值、sample count 读取统一改为 `_safe_float()` 后再转整数；将 manifest fields、primary metrics、safety metrics、training blockers 读取统一改为 `_as_list()`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_market_env_core.py` passed。
  - Docker/app：dynamic exec install guard 3 passed。
  - Docker/app：MarketEnv validation 基础入口 3 passed。
  - Docker/app：summary 写盘场景 1 passed，single-index/custom pointer 场景 2 passed。
- 影响面确认
  - 不改变 current label series、turn point 评估、run length、turn guard、label candidate delta、weak label rootcause、shadow spec readiness 的字段和值语义。
  - 不启动训练、不写 candidate artifact、不改 active pointer、不写 formal latest/history/manifest、不接入 RL observation/reward/action、订单、仓位、Team Gate、资金或正式交易消费者；shadow training 相关内容仍是只读 spec/review。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：18 -> 0。
  - `zservices/market_env` 粗略计数：496 -> 478。
  - `zservices` 全体粗略计数：4464 -> 4446。
- 未治理项及原因
  - MarketEnv 剩余热点仍集中在 `validation_report_service.py`、`validation_report_multi_index_axis.py`、`validation_report_low_volatility.py`、`training_runtime.py`、`market_env_rootcause_report_service.py` 等主报告/训练/写盘相关文件；后续继续按只读 helper 优先，训练 runtime 和正式数据链路需单独设计验证。

### `validation_archived_low_volatility_reviews.py` 低波 shadow 归档研究读板类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变低波 shadow 候选归档研究读板、tmp-only 写盘路径、年度稳定性/失效根因/边界修复上下文读法的前提下，收窄研究 payload 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 JSON helper、shadow rows、年度代表案例、年度失效根因、boundary uncertain repair context、research payload 和 tmp-only writer 返回从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将动态样本数和 reason_code_distribution 读取统一改为 `_safe_int()` / `_dict_or_empty()`，保留缺失或非数字按 0 处理的既有容错语义。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_archived_low_volatility_reviews.py` passed。
  - Docker/app：MarketEnv validation 基础入口 3 passed。
  - Docker/app：dynamic exec install guard 3 passed。
  - Docker/app：低波 shadow research tmp-only 写盘 1 passed，daily/history 前置用例 2 passed。
- 影响面确认
  - 不改变 representative row 选择、年度 failure scenario 判定、rootcause 统计、repair context 分类、artifact 字段或 `runtime_data/tmp` 写盘语义。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、正式 latest/history/manifest 或正式交易消费者；本批仍是归档研究读板类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：25 -> 0。
  - `zservices/market_env` 粗略计数：478 -> 453。
  - `zservices` 全体粗略计数：4446 -> 4421。
- 未治理项及原因
  - `validation_report_probability_confidence_migration_helpers.py` 虽然也属于 helper，但涉及 RL observation 迁移、schema、manifest、rollback 等正式契约文案；后续若治理，需要单独 no-write 复核，不能和普通 report helper 混在一批。

### `validation_report_semantic.py` MarketEnv semantic validation helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变语义代理、错配画像、弱标签转折漏报根因、label quality candidate、transition axis review、趋势轴窗口 review、语义边界候选和中波/低置信边界设计只读口径的前提下，收窄 semantic validation helper 的 JSON/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_dict_or_empty()` / `_list_or_empty()`、candidate delta、comparison rows、semantic mismatch fact profile、weak label rootcause、label quality review、transition axis 内部 readout、trend axis semantic mismatch window review、probability top1 semantic boundary candidate review、medium volatility semantic mismatch boundary design review 等边界从 `dict[str, Any]` 收窄为 JSON-like mapping。
  - 将动态 sample count、lookback_trade_days、分布计数、weighted mean 权重读取统一改为 `_safe_float()` 后再转整数，保留缺失/非数字按 0 的既有容错语义。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_semantic.py` passed。
  - Docker/app：semantic mismatch fact profile 1 passed。
  - Docker/app：MarketEnv validation 基础入口 3 passed。
  - Docker/app：dynamic exec install guard 3 passed。
  - Docker/app：summary 写盘场景 1 passed。
- 影响面确认
  - 不改变 semantic proxy 规则、candidate 排序、错配 pair 聚合、turn/rootcause 判断、transition policy、边界候选设计、输出字段或 `SERVICE_EXPORT_NAMES` 动态导出语义。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、模型参数、正式 latest/history/manifest 或正式交易消费者；本批仍是 validation-only semantic report 类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：38 -> 0。
  - `zservices/market_env` 粗略计数：453 -> 415。
  - `zservices` 全体粗略计数：4421 -> 4383。
- 未治理项及原因
  - 剩余 MarketEnv 热点继续集中在 `validation_report_service.py`、`validation_report_multi_index_axis.py`、`validation_report_low_volatility.py`、`training_runtime.py`、`market_env_rootcause_report_service.py`、`validation_report_probability_confidence.py` 等文件；下一批仍建议优先只读 helper/report，训练 runtime、daily facts、market index risk facts 和 rootcause 写盘链路需更宽影响面验证。

### `validation_report_probability_confidence.py` MarketEnv probability/confidence helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变概率分布、置信校准、flatness、axis probability、formal migration precheck 等只读验证口径的前提下，收窄 probability/confidence report helper 的 JSON/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将低置信边界、概率分布摘要、置信校准 bins、bucket rows、traceability review、probability shape rows、axis probability review、formal migration precheck、multi-index confidence review 等返回边界从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 动态 JSON/list 读取先做类型判断，sample count、margin、entropy、class count 等数值字段统一经 `_safe_float()` 收窄后再计算，保留缺失/非数字按 0 或空集合处理的既有容错语义。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_probability_confidence.py` passed。
  - Docker/app：confidence traceability / probability distribution shape 2 passed。
  - Docker/app：axis probability formal migration precheck / confidence improvement feasibility 2 passed。
  - Docker/app：MarketEnv validation 基础入口 3 passed。
  - Docker/app：dynamic exec install guard 3 passed。
  - Docker/app：summary 写盘场景 1 passed。
- 影响面确认
  - 不改变概率 label 顺序、置信阈值、flat probability 判定、axis two-gate 迁移预检、输出字段或 `SERVICE_EXPORT_NAMES` 动态导出语义。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、模型参数、正式 latest/history/manifest 或正式交易消费者；本批仍是 validation-only probability/confidence report 类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：36 -> 0。
  - `zservices/market_env` 粗略计数：415 -> 379。
  - `zservices` 全体粗略计数：4383 -> 4347。
- 未治理项及原因
  - `validation_report_probability_confidence_migration_helpers.py` 涉及 RL observation 迁移、schema、manifest、rollback 等正式契约文案；后续若治理，需要单独 no-write 复核，不能和普通 report helper 混在一批。
  - `training_runtime.py`、daily facts、model management、market index risk facts、rootcause 写盘链路风险更高，后续必须先明确生产者、消费者、验证面和回滚方式。

### `validation_report_low_volatility.py` MarketEnv low-volatility validation helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 low_volatility 标签治理建议、低波边界候选、shadow daily rows/history validation 和 multi-index consensus 只读口径的前提下，收窄低波验证 helper 的 JSON/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 taxonomy、boundary confidence、mapping、trend-down/neutral boundary、feature expression、repair plan、shadow replay、annual reversal rootcause、multi-index consensus、label governance、rebuild candidate spec、shadow daily rows/history validation 等边界从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 新增 `_json_int()`、`_json_float_list()`、`_append_json_float()`、`_mean_json_float_list()`，把 JSON object 中的 sample count 和聚合均值先显式收窄后再计算，避免继续依赖 `Any`。
  - 将新增 helper 纳入 `SERVICE_EXPORT_NAMES`，保持 `validation_report_service.py` 旧动态导出机制下的完整报告入口可用。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_low_volatility.py` passed。
  - Docker/app：low-volatility 专项行为测试 8 passed。
  - Docker/app：MarketEnv validation 基础入口 3 passed。
  - Docker/app：dynamic exec install guard 3 passed。
  - Docker/app：summary 写盘场景 1 passed。
- 影响面确认
  - 不改变 low_volatility 分类规则、低置信/medium volatility/semantic mismatch/turn overlap 判定、shadow candidate label、future 字段 validation-only 读法、输出字段或历史报告聚合口径。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、模型参数、正式 latest/history/manifest 或正式交易消费者；本批仍是 validation-only low-volatility report 类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：59 -> 0。
  - `zservices/market_env` 粗略计数：379 -> 320。
  - `zservices` 全体粗略计数：4347 -> 4288。
- 未治理项及原因
  - `validation_report_multi_index_axis.py` 仍是 MarketEnv 大型主报告 helper，包含 axis/window/boundary/shadow candidate 多段职责；后续若治理，应先按函数簇 no-write 分段，不能整文件强拆。
  - `validation_report_probability_confidence_migration_helpers.py`、`training_runtime.py`、daily facts、model management、market index risk facts、rootcause 写盘链路仍需更高风险影响面复核。

### `validation_report_multi_index_axis.py` MarketEnv multi-index axis validation 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变多指数轴读板、四轴边界候选、transition axis 聚合、direction axis shadow candidate 和 confidence feasibility 只读语义的前提下，收窄 multi-index axis report 的 JSON/report 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 multi-index divergence、weak supervision、label candidate paired、transition axis、trend mismatch sample、four-axis boundary candidate、boundary fact profile、direction axis readout、confidence feasibility、boundary shadow frame summary 等边界从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 新增 `_json_int()` / `_mean_json_metric()`，统一处理 JSON object 中的计数和 `_mean_metric()` 聚合入参。
  - 修正 `_float_list_bucket()` / `_int_list_bucket()`：已有 list 会先规范化并写回 bucket，避免后续 `.append()` 落在临时副本上导致聚合值丢失。
  - 将新增 helper 纳入 `SERVICE_EXPORT_NAMES`，保持 `validation_report_service.py` 动态导出机制下的完整报告入口可用。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_multi_index_axis.py` passed。
  - Docker/app：MarketEnv validation 基础入口 3 passed。
  - Docker/app：dynamic exec install guard 3 passed。
  - Docker/app：direction axis shadow candidate / axis probability combination 2 passed。
  - Docker/app：summary 写盘场景 1 passed。
- 影响面确认
  - 不改变 boundary candidate 写盘路径、candidate_id 支持范围、四轴 required axes、transition policy 推荐、direction axis candidate 定义、confidence-only feasibility 判定、输出字段或 validation report 聚合口径。
  - 不接入训练 target、RL observation/reward/action、订单、仓位、Team Gate、模型参数、正式 latest/history/manifest 或正式交易消费者；本批仍是 validation-only multi-index axis report 类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：72 -> 0。
  - `zservices/market_env` 粗略计数：320 -> 248。
  - `zservices` 全体粗略计数：4288 -> 4216。
- 未治理项及原因
  - `validation_report_service.py` 仍是 MarketEnv validation 主编排入口，剩余 `dict[str, Any]` 多数在服务总装、动态导出兼容和 report 组装处；后续治理应先分离只读输出壳，不能直接强拆主入口。
  - `training_runtime.py`、`validation_report_probability_confidence_migration_helpers.py`、daily facts、model management、market index risk facts、rootcause 写盘链路仍涉及训练、schema、manifest、facts 或写盘消费者，需要单独高风险 no-write 复核。

### `validation_report_service.py` MarketEnv validation service facade 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `generate_market_env_validation_report()` 主编排、正式 last/history 写盘、RL observation candidate tmp-only 导出、shadow training manifest tmp-only 导出的前提下，收窄 service facade 中剩余 JSON/report payload 的 `dict[str, Any]` 接口边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 market breadth confirmation、feature contract、turning delta、run length summary、turn guard summary、candidate comparison、source traceability、shadow training manifest payload、RL observation probability candidate export payload、report summary 等边界从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 新增 `_json_int()` 和 `_list_or_empty()`，把 JSON object 中的计数、list 字段和 summary 统计读取先显式收窄后再计算。
  - 将 `generate_market_env_validation_report()` 内部 `summary` 与 `ok_reports` 拆成局部 `JsonDict` / `JsonRows`，避免大 `report` 容器里的 `object` 被反复链式读写。
  - 保留 `_install_service_exports(*modules: Any)` 和 `_consensus_pair_rows(rows: list[Any])` 的必要动态输入面：前者服务旧动态导出机制，后者是兼容任意来源 row list 的防御型解析，不再属于 `dict[str, Any]` 接口逃逸。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_service.py` passed。
  - Docker/app：facade / dynamic guard 6 passed。
  - Docker/app：summary 写盘场景 1 passed。
  - Docker/app：RL observation candidate tmp-only、shadow training manifest tmp-only、多种 validation 生成入口 6 passed。
- 影响面确认
  - 不改变 service facade 公共导出名、动态 `_bind_service_export()` 行为、report 输出字段、正式 validation last/history 写盘路径、RL candidate tmp-only 写盘策略或 shadow training manifest tmp-only 策略。
  - 不接入训练 target、RL reward/action、订单、仓位、Team Gate、模型参数、正式模型 latest/history/manifest 或正式交易消费者；本批是 service facade 类型边界收窄，不是语义迁移。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：77 -> 0。
  - `zservices/market_env` 粗略计数：248 -> 171。
  - `zservices` 全体粗略计数：4216 -> 4139。
- 未治理项及原因
  - `training_runtime.py` 与 `validation_report_probability_confidence_migration_helpers.py` 明确涉及训练运行、RL observation、schema、manifest 或 rollback，需要单独高风险 no-write 复核。
  - `market_env_rootcause_report_service.py`、`market_index_risk_facts_service.py`、daily facts、model management 等仍有写盘/事实/模型管理消费者，后续应按生产者和消费者逐个专项治理。

### `market_index_risk_facts_service.py` MarketEnv 多指数风险 facts-only 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变多指数风险 facts-only 输出、兼容 3 档 risk floor、30m 分钟事实 retired 状态、正式消费者空列表、latest/history/manifest 不写入约束的前提下，收窄市场指数风险事实服务中的 JSON payload 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 CSV 行、诊断 diag、指数事实、分钟事实、risk floor read、multi-index read 等返回边界从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 新增 `_json_int()` / `_increment_json_int()` / `_dict_or_empty()` / `_float_dict_or_empty()` / `_nested_float()`，把 JSON object 中的计数、嵌套 returns/drawdowns/volatility/amount 和 compat returns 先显式收窄后再计算。
  - 将原先 `float(row["close"])`、`row.get("returns", {}).get(...)`、`dict(compat_source.get("returns") or {})` 等隐式动态读取改为 `_safe_float()` / `_nested_float()` / `_float_dict_or_empty()`，保留原有缺数据时降级为 `None` 或 `unknown` 的行为。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/market_index_risk_facts_service.py` passed。
  - Docker/app：`tests/unit/zservices/market_env/test_market_index_risk_facts_service.py` 10 passed。
- 影响面确认
  - 不改变风险阈值、bucket 判定、compat split-only floor、strong/normal/short/extreme 读法、shadow fact fields、30m retired 输出或测试数据构造。
  - 不写 formal latest/history/manifest，不接入 scheduler、PositionSizing 正式 cap、订单、仓位、资金、RL reward/observation/action、训练或选股；本批仍是 facts-only payload 类型边界收窄。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：29 -> 0。
  - `zservices/market_env` 粗略计数：171 -> 142。
  - `zservices` 全体粗略计数：4139 -> 4110。
- 未治理项及原因
  - `market_env_rootcause_report_service.py` 读取模型 registry / artifact 并写 rootcause last/history，风险高于 facts-only risk facts，需要单独 no-write 复核。
  - `training_runtime.py` 与 `validation_report_probability_confidence_migration_helpers.py` 涉及训练运行、RL observation、schema、manifest 或 rollback，不能并入普通类型清理批次。
  - daily facts、model management、judge service 等仍有生产者/消费者或模型管理边界，后续应按正式影响面分专项治理。

### `model_feature_contract.py` MarketEnv feature inventory 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变训练/推理共享特征名、active profile、feature vector 构造和 manifest 消费字段的前提下，收窄 feature inventory 的只读清单返回类型。
- 治理内容
  - 移除不再需要的 `typing.Any` 导入。
  - 将 `build_market_env_feature_inventory()` 返回值从 `list[dict[str, Any]]` 收窄为 `list[dict[str, object]]`。
  - 保持输出字段不变：仍只输出 `feature_name` 与 `in_active_model`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/model_feature_contract.py` passed。
  - Docker/app：MarketEnv training runtime 相关测试 27 passed。
- 影响面确认
  - 不改变 active feature profile、feature name tuple、向量维度、训练 manifest 中 `feature_inventory` 的字段或训练/推理特征对齐逻辑。
  - 不写 latest/history/manifest，不改变模型训练、RL reward/observation/action、正式交易或 scheduler 消费语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：2 -> 0。
  - `zservices/market_env` 粗略计数：142 -> 140。
  - `zservices` 全体粗略计数：4110 -> 4108。
- 未治理项及原因
  - `sector_env_training_runtime.py` 后续已按模型产物写盘链路做受控类型收窄，见下方专项记录。
  - `daily_facts_runtime.py` 后续已按正式 daily facts 产物入口做受控类型收窄，见下方专项记录。
  - `model_management.py` 后续已按模型 registry JSON-like 边界做受控类型收窄，见下方专项记录。
  - `training_runtime.py` 等仍涉及训练边界，继续治理需按消费者和回滚方式分专项推进。

### `market_env_judge_service.py` MarketEnv 推理输出壳类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv 模型加载、预测、fallback 规则、缓存、特征工程、交易计划消费者或 RL 训练消费者的前提下，收窄推理服务中几个稳定输出 payload 的 `dict[str, Any]` 边界。
- 治理内容
  - 将 `get_model_info()`、`_fallback_prediction()`、`_features_to_dict()` 从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - 新增 `_MarketEnvDefaultOutput` TypedDict，让 heavy mixin 中 `_default_market_env_output()` 读取默认输出时保留字段类型，不再经 `dict(...)` 洗成 `object`。
  - 将 `_get_default_output()` 返回契约对齐到 `_MarketEnvDefaultOutput`。
  - 修正 heavy mixin 中 `DatetimeIndex.strftime()` 的静态类型窄口，用 `pd.DatetimeIndex(index_data.index).strftime(...)` 表达真实前置判断。
  - 保留 `Mapping[Any, Any]` 概率分布动态输入面：该边界接收模型/枚举概率键，不属于 `dict[str, Any]` 输出逃逸；强行改成 `Mapping[object, object]` 会和 `dict[MarketEnvironment, float]` 产生 mypy key 类型冲突。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/market_env_judge_service.py zservices/market_env/market_env_judge_service_heavy_mixin.py` passed。
  - Docker/app：MarketEnv judge 与 fallback evidence 测试 31 passed。
- 影响面确认
  - 不改变 `_normalize_probability_distribution()` 归一化逻辑、模型预测结果解析、axis probability read、fallback 输出字段、默认 NEUTRAL 输出、缓存 key、模型版本或服务注册入口。
  - 不写 latest/history/manifest，不改变训练、RL reward/observation/action、正式交易计划、订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `market_env_judge_service.py` 本轮 `dict[str, Any]` 粗略计数：4 -> 0。
  - `market_env_judge_service_heavy_mixin.py` 维持 0 个 `dict[str, Any]`，并补齐 default output TypedDict。
  - `zservices/market_env` 粗略计数：140 -> 136。
  - `zservices` 全体粗略计数：4108 -> 4104。
- 未治理项及原因
  - `Mapping[Any, Any]` 概率分布仍保留为必要动态边界，消费者会传入模型/枚举键，不建议为了数字把它改窄。
  - `sector_env_training_runtime.py` 后续已按模型产物写盘链路做受控类型收窄，见下方专项记录。
  - `daily_facts_runtime.py` 后续已按正式 daily facts 产物入口做受控类型收窄，见下方专项记录。
  - `model_management.py` 后续已按模型 registry JSON-like 边界做受控类型收窄，见下方专项记录。
  - `training_runtime.py`、`market_env_rootcause_report_service.py` 等仍涉及训练、写盘或模型 artifact，继续治理需要单独专项和更完整影响面。

### `sector_env_training_runtime.py` SectorEnv 轻量校准产物写盘类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 sector env manifest、last pointer、history 写盘路径、字段、保留 100 条策略或 scheduler training 调用入口的前提下，收窄 sector env 轻量校准产物写盘链路的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `extra_metadata`、函数返回值、manifest payload、history rows 从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 将 `calibration` 标为 `dict[str, float]`，表达实际输出的四个阈值字段均为浮点数。
  - 读取 `sector_env_training_history.json` 时先校验 list，再将历史 row 的 key 显式转为 `str`，避免 `json.loads()` 动态值直接扩散到 history 写回。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/sector_env_training_runtime.py` passed。
  - Docker/app：`test_sector_env_training_runtime_writes_artifacts` 1 passed。
- 影响面确认
  - 不改变 `runtime_data/sector_env_training_runs/<id>/manifest.json`、`runtime_data/sector_env_model_last.json`、`runtime_data/sector_env_training_history.json` 的写盘位置、字段名或保留策略。
  - 不改变 `SECTOR_ENV_CALIBRATION_VERSION`、manifest schema version、summary feature set version、quantile 算法、Scheduler training 调用入口、RL sector summary facts 消费语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：3 -> 0。
  - `zservices/market_env` 粗略计数：136 -> 133。
  - `zservices` 全体粗略计数：4104 -> 4101。
- 未治理项及原因
  - `daily_facts_runtime.py` 后续已按正式 daily facts 产物入口做受控类型收窄，见下方专项记录。
  - `model_management.py` 后续已按模型 registry JSON-like 边界做受控类型收窄，见下方专项记录。
  - `training_runtime.py`、`market_env_rootcause_report_service.py` 等仍涉及训练、模型 artifact 或 history 写盘边界，需要单独 no-write 复核和更完整测试面。

### `daily_facts_runtime.py` MarketEnv 正式 daily facts 产物入口类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv daily facts CSV、latest pointer、refresh/incremental 逻辑、Pandera 只读告警、RL/交易消费者读取语义的前提下，收窄 daily facts 入口和诊断 payload 的 `dict[str, Any]` 边界。
- 治理内容
  - 将 `refresh_market_env_daily_facts_for_model()`、`ensure_active_market_env_daily_facts_ready()`、`write_market_env_daily_facts_artifacts()` 的返回值从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - 将 `load_active_market_env_daily_fact()` 返回的 row/diag 从 `dict[str, Any]` 收窄为 `dict[str, object]`，并将 pandas row 转换显式标注为 JSON-like payload。
  - 将 `load_market_env_daily_facts_frame()` 的 diag 从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - 保留 `_MarketEnvDailyFactsServiceProtocol._normalize_probability_distribution()` 的 `Mapping[Any, Any]`：该输入来自模型/枚举概率键，是必要动态边界，不属于 `dict[str, Any]` 接口逃逸。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/daily_facts_runtime.py` passed。
  - Docker/app：daily facts refresh/pointer/Pandera 相关测试 16 passed。
- 影响面确认
  - 不改变 `runtime_data/market_env_daily_facts_last.json`、`runtime_data/market_env_daily_facts/market_env_daily_facts__*.csv` 的写盘路径、字段、ready/attention 语义、增量复用逻辑、feature/provenance column 检查或刷新触发条件。
  - 不改变 RL 训练、正式交易计划、LGBM ranker adapter、scheduler workflow、MarketEnv validation 对 daily facts 的消费语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：6 -> 0。
  - `zservices/market_env` 粗略计数：133 -> 127。
  - `zservices` 全体粗略计数：4101 -> 4095。
- 未治理项及原因
  - `model_management.py` 后续已按模型 registry JSON-like 边界做受控类型收窄，见下方专项记录。
  - `training_runtime.py`、`market_env_rootcause_report_service.py` 等仍涉及训练、模型 artifact 或 history 写盘，需要单独专项和更完整测试面。

### `model_management.py` MarketEnv model registry JSON-like 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变模型注册、训练任务更新、模型加载、评估、导入/导出或 lineage 字段的前提下，收窄 model registry 中稳定 JSON-like payload 的 `dict[str, Any]` 边界。
- 治理内容
  - 将 `ModelVersion.performance_metrics` / `metadata` 从 `dict[str, Any]` 收窄为 `dict[str, object]`，保留“核心指标 + 配置快照”的 JSON-like 语义。
  - 将 `TrainingJob.config` 与 `ModelRegistry.update_training_job()` 的 updates 从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - 将 `ModelManager.get_model_lineage()` 返回值从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - 将 `load_model()` 内部 `config_data` 从 `Any` 收窄为 `object`，并继续通过 `isinstance(config_data, dict)` 判断后再构造 `ModelConfig`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/model_management.py` passed。
  - Docker/app：active MarketEnv model context registry/pointer 测试 2 passed。
  - Docker/app：RL training market env 消费测试 6 passed。
- 影响面确认
  - 不改变 `models/registry/versions.json`、`training_jobs.json`、`evaluations.json` 的读写路径、字段、排序、删除、导入/导出或模型文件位置。
  - 不改变 `ModelRegistry.get_current_version()`、MarketEnv daily facts active model context、RL market-env runtime 对 registry 的读取语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：5 -> 0。
  - `zservices/market_env` 粗略计数：127 -> 122。
  - `zservices` 全体粗略计数：4095 -> 4090。
- 未治理项及原因
  - `validation_report_probability_confidence_migration_helpers.py` 后续已按 validation-only probability/RL observation candidate 读板做受控类型收窄，见下方专项记录。
  - `training_runtime.py`、`market_env_rootcause_report_service.py` 仍有 `dict[str, Any]`：前者涉及训练/manifest/shadow readout，后者涉及模型 registry/artifact 与 rootcause last/history，继续治理需单独高风险专项。

### `validation_report_probability_confidence_migration_helpers.py` MarketEnv probability/RL observation validation-only 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 validation report facade、RL observation probability candidate tmp-only 读板、offline ablation design/readout、migration audit 字段或旧动态导出命名空间的前提下，收窄 probability migration helper 的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 probability candidate rows、input consistency、axis probability contract、offline ablation design/readout、RL observation schema precheck、candidate feature row、migration audit 等返回边界从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 将 `_as_dict()` / `_as_list()` 改为返回 `JsonDict` / `list[object]`，并新增 `_json_int()` / `_string_list()`，避免 JSON object 直接传给 `int()` / `list()`。
  - 将 `sample_rows`、`by_index`、`rows_for_sampling`、`formal_consumers` 等稳定 row list 改为 `JsonRows`。
  - 保持 `SERVICE_EXPORT_NAMES`、review_version、status/reason 字段、validation-only / tmp-only / rollback 文案不变。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/validation_report_probability_confidence_migration_helpers.py` passed。
  - Docker/app：RL probability candidate export / ablation design / ablation readout 测试 3 passed。
  - Docker/app：dynamic exec install guard 3 passed。
- 影响面确认
  - 不改变 validation report 主编排接线、RL observation candidate export 写盘路径、formal latest/history/manifest、训练 reward/observation/action、订单、仓位、资金或 scheduler 消费语义。
  - 本批仍是 validation-only 读板和迁移审计 payload 类型收窄，不代表 RL observation probability candidate 已接入正式训练。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：35 -> 0。
  - `zservices/market_env` 粗略计数：122 -> 87。
  - `zservices` 全体粗略计数：4090 -> 4055。
- 未治理项及原因
  - `training_runtime.py` 仍涉及训练运行、manifest、shadow readout、history 与模型 registry 写入，必须单独高风险 no-write 复核。
  - `market_env_rootcause_report_service.py` 仍读取模型 registry/artifact 并写 rootcause last/history，也必须单独专项治理。

### `market_env_rootcause_report_service.py` MarketEnv rootcause 写盘报告类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv `V2 vs V4` 根因诊断报告、validation history/model registry/本地指数日线读取、rootcause last/history 写盘路径或 `history_keep` 保留语义的前提下，收窄 rootcause 报告 JSON/readout 的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 JSON 读取、history 写入、profile 解析、分指数对照、未来收益分层、cluster quality、特征消融、recommendations 和顶层 report 输出从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 将 `_dict_or_empty()` 改为返回 `JsonDict`，对动态 JSON key 做字符串化，避免 `json.loads()` 的动态 dict 直接扩散。
  - 新增 `_json_int()` 并复用 `_to_float()`，让 `daily_facts_lookback_days`、sanitization 汇总、leaderboard 排序和 ablation 排序先显式收窄再计算。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/market_env_rootcause_report_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/market_env/test_rootcause_report_service.py tests/tools/test_build_market_env_rootcause_report.py --no-cov`，3 passed。
- 影响面确认
  - 不改变 `runtime_data/market_env_rootcause_last.json`、`runtime_data/market_env_rootcause_history/*_market_env_rootcause.json`、`runtime_data/market_env_validation_last.json`、`runtime_data/market_env_validation_history/*.json` 或 `models/registry/versions.json` 的路径、字段或读取顺序。
  - 不改变特征消融方法、模型 artifact 加载、semantic proxy、推荐规则、CLI 参数传递、训练 reward/observation/action、正式交易计划、订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：43 -> 0。
  - `zservices/market_env` 粗略计数：87 -> 44。
  - `zservices` 全体粗略计数：4055 -> 4012。
- 未治理项及原因
  - `training_runtime.py` 是当前 MarketEnv 剩余唯一热点，涉及训练运行、manifest、shadow validation readout、history 与模型 registry 写入，继续治理必须先做高风险 no-write 复核，并优先只处理稳定 JSON/readout/helper 边界。

### `training_runtime.py` MarketEnv 训练运行时 JSON/readout 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变正式 MarketEnv 训练目标、采样逻辑、label mapping 策略、模型 registry 写入、daily facts 正式刷新、shadow tmp-only 边界或 validation no-write 对照语义的前提下，收窄训练运行时 manifest/history/readout/report 的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 manifest metadata、cluster stats、metrics、history entry、matrix sanitization、shadow candidate readiness、shadow validation metric rows、result record、rootcause review 和 confidence split diagnosis 收敛为 JSON-like payload。
  - 将 `_dict_or_empty()` 改为返回字符串 key 的 `JsonDict`，将 `_list_or_empty()` 改为 `list[object]`，避免动态 JSON 值直接扩散。
  - 新增 `_int_or_default()`，用于 seed、epoch、daily facts lookback、candidate repeat 等配置读取；可解析值保持原值，不可解析才回默认，避免把合法 `0` 误改成默认值。
  - 对 `model_feature_contract`、daily facts pointer path、confidence by-index rows 做显式类型收窄，保留原字段、路径和写盘行为。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/market_env/training_runtime.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_market_env_training_runtime.py tests/unit/zservices/market_env_training_runtime_tail_tests.py tests/tools/test_train_market_env_shadow_dry_run.py tests/tools/test_build_market_env_shadow_validation.py tests/tools/test_read_market_env_shadow_training.py --no-cov`，32 passed。
- 影响面确认
  - 不改变 `runtime_data/market_env_training_runs/*/manifest.json`、`runtime_data/market_env_training_history.json`、`models/registry/versions.json`、`models/registry/models/*.pkl`、`runtime_data/market_env_daily_facts_last.json`、`runtime_data/tmp/market_env_shadow_training/*` 的路径、字段或写入时机。
  - 不改变正式训练 reward/observation/action、正式交易计划、订单、仓位、资金、scheduler 消费语义或 shadow 候选晋级规则。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：44 -> 0。
  - `zservices/market_env` 粗略计数：44 -> 0。
  - `zservices` 全体粗略计数：4012 -> 3968。
- 未治理项及原因
  - 当前 MarketEnv 包内显式 `dict[str, Any]` 已清零；后续不建议继续为了数字在 MarketEnv 内追逐 `Mapping[Any, Any]` 或测试 helper 的动态边界，除非出现真实消费者契约风险。

### `buy_path_compression_trace_service.py` buy path 只读追踪类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变当前 formal team plan 解析入口、buy path compression 分层判断、只读诊断产物路径或工具 CLI 消费语义的前提下，收窄 buy path compression trace 的 JSON/readout 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_load_json_dict()`、`_dict_value()`、signals/rebalance/orders 索引、order preview、symbol trace rows 和 `generate_buy_path_compression_trace()` 输出从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 新增 `_i()`，让订单数量等动态 JSON 数字先显式收窄再进入输出，避免从 `object` 直接 `int()`。
  - 保留 `resolve_current_formal_team_plan_path()` 读取当前 formal plan 的既有入口，不新建第二套 plan 解析链。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/review/buy_path_compression_trace_service.py` passed。
  - Docker/app：`pytest -q tests/tools/test_buy_path_compression_trace.py tests/unit/zservices/test_current_formal_consumer_no_default_fallback_guard.py --no-cov`，5 passed。
- 影响面确认
  - 不改变 `runtime_data/test/review/buy_path_compression_trace_last.json` 写盘路径、`schema_id=buy_path_compression_trace_v1`、`facts_only/read_only` 和 `usage_contract` 字段。
  - 不改变 signal、rebalance、orders 的读取字段，不改变 dominant layer 判断规则。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：18 -> 0。
  - `zservices/review` 粗略计数：51 -> 33。
  - `zservices` 全体粗略计数：3926 -> 3908。
- 未治理项及原因
  - 当时 `zservices/review` 剩余主要在 `cloud_review_auto_service.py`、`cloud_review_reasoning_service.py`、`cloud_review_provider_config_service.py`。后续已按专项完成这三处，`zservices/review` 当前已清零。

### `zservices/monitoring` 数据状态与性能报告类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变本地数据状态只读检查、UI shared resource、data operation adapter 消费语义或性能指标算法的前提下，收窄 monitoring 包内剩余 `dict[str, Any]` 边界。
- 治理内容
  - `data_status_checker.py` 新增 `JsonDict` / `_dict_or_empty()`，将 `check_data_status()`、`get_recommended_action_text()`、`check()` 的状态 payload 从 `dict[str, Any]` 收窄为 JSON-like payload。
  - metadata JSON 读取后先显式校验 dict 和日期字段，再参与 latest_date 判断，避免 `json.load()` 动态对象直接扩散。
  - `performance_utils.py` 将 `create_performance_report()` 返回值和内部 report 从 `dict[str, Any]` 收窄为 `dict[str, object]`，不改变 strategy/benchmark/relative/periods 输出结构。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/monitoring/data_status_checker.py zservices/monitoring/performance/performance_utils.py` passed。
  - Docker/app：`pytest -q tests/ui/services/test_shared_resources.py tests/zservices/governance/test_data_operation_service_adapter.py tests/unit/zservices/governance/test_data_operation_service_adapter_contract.py --no-cov`，15 passed。
- 影响面确认
  - 不改变 `TRAD_DATA_ROOT` / `zinfra.config.path_settings` 数据目录口径、canonical/兼容股票数据目录探测、metadata 路径、状态文案或 fail-fast 行为。
  - 不改变 `calculate_performance_metrics()`、beta、information ratio、period analysis 或图表函数算法。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `zservices/monitoring` 显式 `dict[str, Any]` 粗略计数：5 -> 0。
  - `zservices` 全体粗略计数：3908 -> 3903。
- 未治理项及原因
  - 后续仍应优先选择外围、只读、有测试保护的模块；`trading` / `training` / `jobs` / `data` 的大热点多贴近正式主链，继续治理前必须单独 no-write 评估生产者、消费者、回滚方式和 targeted tests。

### `cloud_review_reasoning_service.py` 云评审本地结果物化类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变云评审结果 schema 校验、fail-closed 规则、默认 test 输出路径、scene last/history 写盘或 `cloud_review_auto_service.py` 消费语义的前提下，收窄本地 JSON 物化服务的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_safe_write_json()`、`_try_read_json()`、primary cause、attribution breakdown、scene/model context 和 `materialize_cloud_review_reasoning()` 输出从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 新增 `_dict_value()` / `_list_value()` / `_float_or_none()`，让 `json.loads()` 结果、breakdown 权重和 evidence refs 先显式收窄再参与校验。
  - 保留 attribution breakdown 字典输入的原有 code 覆盖顺序，不借类型治理改变外部响应兼容口径。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/review/cloud_review_reasoning_service.py` passed。
  - Docker/app：`pytest -q tests/unit/test_cloud_review_reasoning_service.py tests/unit/test_materialize_cloud_review_result_cli.py --no-cov`，6 passed。
  - Docker/app：`pytest -q tests/unit/test_cloud_review_auto_service.py tests/unit/zservices/jobs/data_update_scheduler/test_scheduler_training_mixin_cognitive_cloud_review.py tests/unit/zservices/test_scheduler_trader_plan_export_cloud_review.py --no-cov`，10 passed。
- 影响面确认
  - 不改变 `runtime_data/test/review/cloud_review_last.json`、`cloud_review_history/`、`cloud_review_scene_last/`、`cloud_review_scene_history/` 写盘路径或字段。
  - 不改变 `guard_grade`、`read_only`、primary cause、attribution breakdown sum 校验、recommendations/missing_facts 归一化或 invalid response fail-closed 状态。
  - 不触网，不调用外部 AI；不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：9 -> 0。
  - `zservices/review` 粗略计数：33 -> 24。
  - `zservices` 全体粗略计数：3903 -> 3894。
- 未治理项及原因
  - 当时 `zservices/review` 剩余主要在 `cloud_review_auto_service.py` 和 `cloud_review_provider_config_service.py`。后续已按专项完成这两处，`zservices/review` 当前已清零。

### `cloud_review_provider_config_service.py` provider 配置/密钥摘要类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变云评审 provider 配置 SSOT、密钥引用/遮蔽、legacy inline key 读取兼容或 UI read-model facade 消费语义的前提下，收窄 provider config 服务的 `dict[str, Any]` 边界。
- 治理内容
  - 将 `JsonObject` 从 `dict[str, Any]` 收窄为 `dict[str, object]`，并将 `ProfileMap` 建立在该 JSON-like payload 上。
  - 新增 `_dict_value()`，让 `json.loads()`、profile map 读取和配置对象统一转为字符串 key 的 JSON-like dict，避免动态 dict 继续扩散。
  - 将 `save_cloud_review_provider_config()` 的 profiles、`resolve_active_cloud_review_profile()` / `build_cloud_review_provider_config_summary()` 的 config 入参收窄到 `ProfileMap` / `JsonObject`。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/review/cloud_review_provider_config_service.py` passed。
  - Docker/app：`pytest -q tests/unit/test_cloud_review_provider_config_service.py tests/unit/test_cloud_review_auto_service.py tests/unit/zui/test_ui_read_model_facades.py --no-cov`，20 passed。
- 影响面确认
  - 不改变 `runtime_data/system/cloud_review_provider_config.json` 路径、默认 profiles、active profile 选择、history keep limit clamp、profile create/delete/set active 语义。
  - 不改变运行时配置文件只允许保存 `api_key_env`、save 时剥离真实 `api_key`、summary 遮蔽密钥或 legacy inline key 只读兼容口径。
  - 不触网，不调用外部 AI；不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：4 -> 0。
  - `zservices/review` 粗略计数：24 -> 20。
  - `zservices` 全体粗略计数：3894 -> 3890。
- 未治理项及原因
  - 当时 `zservices/review` 剩余集中在 `cloud_review_auto_service.py`，涉及外部 API 响应解析、delivery status、receipt 去重和 scheduler best-effort 自动云评审；后续已按受控专项完成，见下一节。

### `cloud_review_auto_service.py` 自动云评审本地编排类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变真实 provider 请求路径、自动发送开关、fail-closed、receipt 去重、delivery status 写盘或 scheduler best-effort 消费语义的前提下，收窄自动云评审本地编排的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_safe_write_json()`、provider response payload、JSON 文本解析结果、delivery payload、scene receipt、request body 和 `run_cloud_review_auto*()` 输出收窄为 JSON-like payload。
  - 新增 `_dict_value()` / `_list_value()` / `_int_or_default()`，让外部响应、prompt bundle、source meta、history keep 和 timeout 等动态值先显式收窄再参与编排。
  - 保留 `_post_openai_responses()` 的真实 URL、proxy bypass、timeout、HTTPError body 读取和 provider failure 返回口径；测试仍通过 monkeypatch，不触发真实外部请求。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/review/cloud_review_auto_service.py` passed。
  - Docker/app：`pytest -q tests/unit/test_cloud_review_auto_service.py tests/unit/test_cloud_review_provider_config_service.py tests/unit/test_cloud_review_reasoning_service.py tests/unit/test_materialize_cloud_review_result_cli.py tests/unit/zservices/jobs/data_update_scheduler/test_scheduler_training_mixin_cognitive_cloud_review.py tests/unit/zservices/test_scheduler_trader_plan_export_cloud_review.py tests/unit/zui/test_ui_read_model_facades.py --no-cov`，28 passed。
- 影响面确认
  - 不改变 `runtime_data/review/cloud_review_delivery_last.json`、`cloud_review_delivery_history/`、`tmp/cloud_review_response_auto_last.json`、scene receipt 的写盘路径或字段。
  - 不改变 `auto_send_enabled=false` / profile disabled / missing inputs / missing provider config / unsupported provider / provider request failed / parse failed / invalid response 的 fail-closed 状态。
  - 不改变 `generate_cloud_review_payload()`、`materialize_cloud_review_reasoning()`、provider config 或 scheduler training / trader plan export 的 best-effort 调用语义。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler request 消费。
- 当前效果
  - 本文件 `dict[str, Any]` 粗略计数：20 -> 0。
  - `zservices/review` 显式 `dict[str, Any]` 粗略计数：20 -> 0。
  - `zservices` 全体粗略计数：3890 -> 3870。
- 未治理项及原因
  - `zservices/review` 当前已清零；后续不建议为了数字继续追逐必要动态边界。
  - 下一批建议回到 no-write 选择外围、有测试保护的 `governance` / `validation` / `sector` 小模块；`trading`、`training`、`jobs`、`data` 大热点仍需单独影响面评估。

### `zservices/sector` facts-only 板块报告与验证类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变板块 facts-only 产物、SectorEnv validation 判定、member snapshot 边界、scheduler refresh 或 research-only 使用语义的前提下，收窄 `zservices/sector` 包内剩余 `dict[str, Any]` 边界。
- 治理内容
  - `sector_resonance_daily_service.py`：新增 `JsonDict`，将 report、manifest、artifacts 写盘 payload 从 `dict[str, Any]` 收窄为 JSON-like payload，并避免从 `manifest.get()` 动态取回 artifacts。
  - `sector_feature_provider.py`：新增 `JsonDict` / `_dict_value()`，将 cache key payload、`load_sector_env_calibration_snapshot()` 和 `diagnostics()` 返回值收窄；校准 JSON 读取后统一转为字符串 key dict。
  - `sector_validation_service.py`：新增 `JsonDict` / `JsonRows`，将 member history audit、resonance shadow summary、feature check、recommendations、顶层 validation report 和写盘 payload 收窄；新增 `_float_or_default()` 显式处理校准阈值。
- 验证结果
  - Docker/app：`ruff` passed。
  - Docker/app：`mypy zservices/sector/sector_feature_provider.py zservices/sector/sector_resonance_daily_service.py zservices/sector/sector_validation_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/sector/test_sector_feature_provider.py tests/unit/zservices/sector/test_sector_resonance_daily_service.py tests/unit/zservices/sector/test_sector_validation_service.py tests/tools/test_replay_sector_resonance_daily_history.py tests/tools/test_build_sector_env_validation.py tests/unit/zservices/jobs/test_scheduler_market_env_breadth_refresh.py --no-cov`，19 passed。
- 影响面确认
  - 不改变 `runtime_data/sector_resonance_daily_last.json`、`sector_resonance_daily_history/`、`sector_resonance_daily_manifest_last.json`、`sector_env_validation_last.json`、`sector_env_validation_history/` 路径和字段。
  - 不改变 `research_only/facts_only/formal_use_allowed=false`、must-not-read-as、member snapshot missing / proxy / governed reference 判定、resonance shadow summary、SectorEnv calibration 读取或 scheduler market env breadth refresh 消费语义。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler request 消费。
- 当前效果
  - `sector_resonance_daily_service.py` 粗略计数：3 -> 0。
  - `sector_feature_provider.py` 粗略计数：3 -> 0。
  - `sector_validation_service.py` 粗略计数：9 -> 0。
  - `zservices/sector` 显式 `dict[str, Any]` 粗略计数：15 -> 0。
  - `zservices` 全体粗略计数：3870 -> 3855。
- 未治理项及原因
  - `zservices/sector` 当前已清零；后续不建议为了数字继续追逐 DataFrame / pandas 动态边界。
  - 下一批建议继续 no-write 评估 `validation` 或小型 `governance` 只读状态/ID helper；`trading` / `training` / `jobs` / `data` 仍需专项影响面分析。

### `zservices/validation` 统一验证服务类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 Pandera 契约校验、已注册规则默认显式 opt-in、验证规则可选导入、DataType 历史兼容映射或 `IDataValidationService` 包装口径的前提下，收窄统一验证服务的 `dict[str, Any]` 边界。
- 治理内容
  - `validation_service.py`：新增 `JsonDict` / `JsonRows`，将 health check、规则执行 record、规则 issue context、registered rules、cache stats、performance metrics 收窄为稳定 JSON-like payload；同时对 DataFrame/dict/list 输入统一转为字符串 key 记录。
  - `data_validation_service_impl.py`：将旧接口返回 payload、`ValidationReport` 转换 context、performance metrics 收窄为 `JsonDict`；集中封装迁移期动态 `**kwargs` 透传，保留 Pandera 和 registered rule 扩展参数。
  - `validation_service_factory.py`：将动态配置输入先解析为字符串 key 的 `JsonDict`，收窄规则类 registry、rules config、rule params；保留可选规则类动态导入、抽象类过滤和 `rule_class(**params)` 构造语义。
- 验证结果
  - Docker/app：`ruff check zservices/validation/validation_service.py zservices/validation/data_validation_service_impl.py zservices/validation/validation_service_factory.py` passed。
  - Docker/app：`mypy zservices/validation/validation_service.py zservices/validation/data_validation_service_impl.py zservices/validation/validation_service_factory.py` passed。
  - Docker/app：`pytest -q tests/unit/share/validation/test_pandera_report_adapter.py tests/unit/test_validation_service_factory_lazy_imports.py tests/tools/test_quality_governance_gate.py --no-cov`，29 passed。
- 影响面确认
  - 不改变 `UnifiedDataValidationService.validate_dataframe()` 的 None/empty 兜底、Pandera 开关、未注册 data_type legacy pass path、registered rules 默认不执行、显式开启后合并 issues 的语义。
  - 不改变 `validation_service_factory.create_default_service()` 默认服务 owner、可选规则模块缺失记录、抽象规则跳过、RequiredFieldsRule / DataTypeValidationRule / PriceConsistencyRule 等可用规则注册行为。
  - 不改变 `DataValidationServiceImpl.validate_data()` 的文件/目录分流、异常返回 payload、DataType `fund_data/index_daily/stock_basic/stock_fundamental/stock_technical` 历史兼容映射。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `zservices/validation` 显式 `dict[str, Any]` 粗略计数：13 -> 0。
  - `zservices` 全体粗略计数：3855 -> 3837。
- 未治理项及原因
  - `share/interfaces/i_unified_data_validation_service.py` 仍保留接口层 `dict[str, Any]`，这是跨实现抽象契约，后续若要治理应单独评估所有实现、测试替身和下游消费者，不应混在本批实现层治理中。
  - 后续建议继续 no-write 选择外围、小型、有 targeted tests 的 `governance` / `visualization` / readout helper；`trading`、`training`、`jobs`、`data` 的热点仍需独立影响面分析。

### `manual_review_item_ids.py` 人工复核 item_id helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变人工复核 item_id 生成规则、ack 口径或 UI/services 共享契约的前提下，收窄纯函数 helper 的 payload 类型边界。
- 治理内容
  - 新增 `JsonDict` 和 `_dict_value()`，将 `promotion_evidence_item_id()`、`stock_selector_auto_promotion_item_id()`、`stock_selector_quality_repair_item_id()`、`rl_step_c_bounded_transfer_item_id()`、`distribution_t_track_formal_pre_review_item_id()`、`distribution_phase5_track_manual_review_item_id()` 的 payload 从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - 对 `decision` / `current_after` 嵌套 payload 先显式收窄再读取 `version_id_after` / `version_id`，保留原有 fallback 顺序。
- 验证结果
  - Docker/app：`ruff check zservices/governance/manual_review_item_ids.py` passed。
  - Docker/app：`mypy zservices/governance/manual_review_item_ids.py` passed。
  - Docker/app：`pytest -q tests/unit/test_ssot_schema_smoke.py tests/unit/test_rl_step_c_system_review_service.py tests/zservices/trading/test_paper_risk_management_promotion_service.py tests/tools/test_quality_governance_gate.py --no-cov`，28 passed。
- 影响面确认
  - 不改变 `promotion_evidence:*`、`stock_selector_auto_promotion:*`、`stock_selector_quality_repair:*`、`paper_auto_evolution:*`、`paper_risk_management_promotion:*`、`rl_step_c_bounded_transfer:*`、`distribution_t_track_formal_pre_review:*`、`distribution_phase5_track_manual_review:*` 的字符串规则。
  - 不触发 I/O，不依赖 zui，不改变 manual review ack 写盘或正式交易、资金、订单、仓位、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `zservices/governance/manual_review_item_ids.py` 显式 `dict[str, Any]` 粗略计数：7 -> 0。
  - `zservices/governance` 粗略计数：106 -> 99。
  - `zservices` 全体粗略计数：3837 -> 3830。
- 未治理项及原因
  - governance 剩余热点主要在 service factory、adapter、orchestrator、health monitor 等运行时编排/状态模块，继续治理前需要逐个确认是否影响服务生命周期、审计事件、调度动作或数据更新入口。

### `service_registry_facade.py` DI 注册门面状态 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变主 DI 容器作为服务注册 SSOT、注册/注销/查找/health check 行为或 legacy observable 结构的前提下，收窄 facade 状态 payload 的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict`，将 `properties` 读取 helper、`health_check()`、`get_legacy_registry()` 返回 payload 收窄为 `dict[str, object]`。
  - `_dict_or_none()` 对输入 properties 显式转换为字符串 key，保持返回空 dict 时仍降为 `None` 的既有语义。
- 验证结果
  - Docker/app：`ruff check zservices/facade/service_registry_facade.py` passed。
  - Docker/app：`mypy zservices/facade/service_registry_facade.py` passed。
  - Docker/app：`pytest -q tests/tools/test_quality_governance_gate.py --no-cov`，9 passed。
- 影响面确认
  - 不改变 registry key 前缀、`Container.get_instance()`、`UnifiedServiceRegistry` 创建/复用、`register_service()` 元数据字段、`health_check_all()` 聚合或 `clear_all()` 行为。
  - 保留 `ServiceRegistration[Any]` 泛型注册表口径；这是现有抽象注册表的服务实例泛型，不在本批机械治理范围内。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `zservices/facade` 显式 `dict[str, Any]` 粗略计数：3 -> 0。
  - `zservices` 全体粗略计数：3830 -> 3827。
- 未治理项及原因
  - 本文件剩余 `Any` 只在 `ServiceRegistration[Any]` 泛型服务实例注册口径中出现；若要继续治理，应先调整 `IServiceRegistryFacade` 和 `UnifiedServiceRegistry` 泛型契约，不应在 facade 局部硬改。

### `manual_review_ack_service.py` / `alert_ssot.py` facts-only SSOT payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变人工复核 ack SSOT、append-only history、promotion 兼容 history、alert SSOT 写盘路径或 dedupe 语义的前提下，收窄 governance facts-only JSON payload 的 `dict[str, Any]` 边界。
- 治理内容
  - `manual_review_ack_service.py`：新增 `JsonDict` / `_dict_value()`，将 `_safe_read_json_dict()`、`_atomic_write_json()`、`_append_jsonl()`、`_load_ack_payload()` 收窄为 JSON-like payload；ack map 读取后显式收窄，再写入 `ack_at/note`。
  - `alerting/alert_ssot.py`：新增 `JsonDict`，将 `AlertFact.evidence`、`AlertFact.to_dict()`、`write_alert_fact(evidence=...)` 从 `dict[str, Any]` 收窄为 `dict[str, object]`。
- 验证结果
  - Docker/app：`ruff check zservices/governance/manual_review_ack_service.py zservices/governance/alerting/alert_ssot.py` passed。
  - Docker/app：`mypy zservices/governance/manual_review_ack_service.py zservices/governance/alerting/alert_ssot.py` passed。
  - Docker/app：`pytest -q tests/unit/test_alert_ssot.py tests/unit/test_manual_review_ack_copy.py tests/unit/zservices/test_promotion_evidence_service.py tests/zservices/trading/test_paper_risk_management_promotion_service.py tests/zservices/trading/test_paper_auto_evolution_service.py --no-cov`，49 passed。
- 影响面确认
  - 不改变 `runtime_data/manual_review_ack.json`、`runtime_data/manual_review_ack_history.jsonl`、`runtime_data/promotion_ack_history.jsonl`、`runtime_data/alerts/YYYY-MM-DD/*.json` 路径和字段口径。
  - 不改变 ack 只表示“已阅/已知悉”、不触发自动切换/晋升/拦截的契约；不改变 alert fingerprint/dedupe、source 文件名清洗、retention purge 行为。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `manual_review_ack_service.py` 显式 `dict[str, Any]` 粗略计数：4 -> 0。
  - `alert_ssot.py` 显式 `dict[str, Any]` 粗略计数：4 -> 0。
  - `zservices/governance` 粗略计数：99 -> 91。
  - `zservices` 全体粗略计数：3827 -> 3819。
- 未治理项及原因
  - governance 剩余主要在 service factory、service base、orchestrator、health monitor 和 data operation adapters；这些会影响服务生命周期、审计事件或数据操作编排，继续治理需逐个 no-write 分析。

### `ServiceOrchestrator` 编排任务状态 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变服务编排任务创建、队列执行、启动/停止/重启、审计事件或状态 readout 字段的前提下，收窄编排任务 metadata 和状态 payload 的 `dict[str, Any]` 边界。
- 治理内容
  - `service_orchestrator_types.py`：新增 `JsonDict` / `JsonRows`，将 `OrchestrationTask.metadata` 收窄为 `dict[str, object]`。
  - `interfaces/i_service_orchestrator.py`：将 `get_task_status()`、`get_orchestration_status()`、`list_pending_tasks()`、`list_running_tasks()` 的返回口径收窄为 `JsonDict` / `JsonRows`。
  - `service_orchestrator_heavy_mixin.py`：将 `_enqueue_task(extra_metadata=...)`、任务 metadata、审计 data 收窄为 `JsonDict`；读取 `force` 时显式判断 bool 后再传给停止服务实现。
  - `service_orchestrator.py`：将 `_task_to_dict()` 和编排状态 readout 返回收窄为 `JsonDict` / `JsonRows`。
- 验证结果
  - Docker/app：`ruff check zservices/governance/service_orchestrator_types.py zservices/governance/interfaces/i_service_orchestrator.py zservices/governance/service_orchestrator_heavy_mixin.py zservices/governance/service_orchestrator.py` passed。
  - Docker/app：`mypy zservices/governance/service_orchestrator_types.py zservices/governance/interfaces/i_service_orchestrator.py zservices/governance/service_orchestrator_heavy_mixin.py zservices/governance/service_orchestrator.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/governance/test_service_orchestrator_contract.py tests/tools/test_quality_governance_gate.py --no-cov`，11 passed。
- 影响面确认
  - 不改变任务 ID 生成、依赖图、任务队列、超时处理、metrics 累计、audit event 名称或 readout 字段名。
  - 不改变 `start_service()` / `stop_service()` / `restart_service()` 行为；仅将 metadata 中的 `force` 从动态 object 显式收窄为 bool 后传入停止实现。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - 本专项 4 个文件显式 `dict[str, Any]` 粗略计数：13 -> 0。
  - `zservices/governance` 粗略计数：91 -> 78。
  - `zservices` 全体粗略计数：3819 -> 3806。
- 未治理项及原因
  - governance 剩余热点仍主要在 `data_operation_service_adapter.py`、`service_factory.py`、`evolution_monitor_service.py`、`data_orchestrator_adapter.py`、`service_base.py`、`health_monitor.py` 等运行时治理/适配层。后续应继续按专项确认生产者、消费者和 targeted tests。

### `health_monitor.py` 健康监控 readout payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变健康检查线程、自动恢复、告警、审计事件或历史保留逻辑的前提下，收窄健康检查结果和只读 summary/history payload 的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `HealthCheckResult.details`、`HealthCheckResult.metrics`、`get_health_summary()`、`get_service_health_history()` 收窄为 JSON-like payload。
  - 新增 `_dict_value()`，对 service `check_health()` / `get_metrics()` 返回的动态 details/metrics 先转为字符串 key dict；`error_message` 保持无值为 `None` 的既有语义。
- 验证结果
  - Docker/app：`ruff check zservices/governance/health_monitor.py` passed。
  - Docker/app：`mypy zservices/governance/health_monitor.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/governance/test_health_monitor_contract.py tests/unit/zservices/governance/test_service_orchestrator_contract.py tests/tools/test_quality_governance_gate.py --no-cov`，13 passed。
- 影响面确认
  - 不改变 `HealthCheckStrategy`、`RecoveryAction`、失败计数、恢复冷却、custom recovery、monitor metrics 累计、audit resource/event 或历史清理逻辑。
  - 不启动长跑监控线程，不改变服务生命周期、不触发真实恢复动作。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `health_monitor.py` 显式 `dict[str, Any]` 粗略计数：4 -> 0。
  - `zservices/governance` 粗略计数：78 -> 74。
  - `zservices` 全体粗略计数：3806 -> 3802。
- 未治理项及原因
  - governance 剩余热点仍在 data operation / data orchestrator / unified downloader adapters、service factory、service base、evolution monitor。它们比本批更贴近运行时治理和数据操作编排，下一轮需要独立 no-write 后再小步治理。

### `unified_data_downloader_adapter.py` 下载治理适配器 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `DataDownloadFacade` 延迟初始化、股票下载、缺口分析、数据状态检查、审计事件或 metrics 累计语义的前提下，收窄统一下载治理适配器的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict`，将 `_perform_health_check()`、`download_stock_data()`、`analyze_data_gaps()`、`get_data_status()`、`get_metrics()` 返回 payload 收窄为 `dict[str, object]`。
  - 对 `download_stock_data()` 的 `success`、`analyze_data_gaps()` 的 `diagnosis.status` 先显式收窄再用于 metrics 和审计。
  - 移除 `cast(dict[str, Any], ...)`，`_DownloadMetrics` copy 直接作为 JSON-like metrics readout 返回。
- 验证结果
  - Docker/app：`ruff check zservices/governance/adapters/unified_data_downloader_adapter.py` passed。
  - Docker/app：`mypy zservices/governance/adapters/unified_data_downloader_adapter.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/governance/test_unified_data_downloader_adapter_contract.py tests/core/di/test_service_factory.py tests/tools/test_quality_governance_gate.py --no-cov`，20 passed。
- 影响面确认
  - 不改变 `DataDownloadFacade` 创建、初始化失败缓存、`download_stock_data()` dry-run/trace_id 传参、date-range unsupported fail-fast、data type mapping 或 `DataStatusChecker.check()` 使用。
  - 不触发真实下载，不改变统一下载管道、metadata、latest/history/manifest、正式 scheduler 或资金/订单/仓位语义。
- 当前效果
  - `unified_data_downloader_adapter.py` 显式 `dict[str, Any]` 粗略计数：5 -> 0。
  - `zservices/governance` 粗略计数：74 -> 69。
  - `zservices` 全体粗略计数：3802 -> 3797。
- 未治理项及原因
  - `service_base.py` 是治理服务基类，影响所有继承者；若继续治理应单独确认 `_perform_health_check()` 抽象契约、`audit_operation()` / `audit_exception()` 数据参数和各 adapter override 的兼容范围。

### `service_base.py` 治理服务基类 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变治理服务生命周期、审计事件、监控装饰器、健康检查调用或初始化/关闭语义的前提下，收窄治理服务基类的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `check_health()`、`_perform_health_check()`、`get_service_info()` 返回 payload 收窄为 JSON-like dict。
  - `audit_operation()`、`audit_exception()`、`_audit_service_lifecycle()` 的外部 data 入参改为 `Mapping[str, object] | None`，内部仍汇总到 `JsonDict`，避免调用方 `dict[str, float]` 等只读 payload 因 dict 不变性被误拒。
  - `check_health()` 对 `_perform_health_check()` 返回的 `status` 显式判断为 `ServiceHealthStatus` 后再更新 `_health_status`；异常分支保持 `UNHEALTHY` 和原有 error/check_time 字段。
- 验证结果
  - Docker/app：`ruff check zservices/governance/service_base.py zservices/governance/adapters/unified_data_downloader_adapter.py` passed。
  - Docker/app：`mypy zservices/governance/service_base.py zservices/governance/adapters/unified_data_downloader_adapter.py zservices/governance/adapters/data_orchestrator_adapter.py zservices/governance/adapters/data_operation_service_adapter.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_service_base_logging.py tests/unit/zservices/governance/test_unified_data_downloader_adapter_contract.py tests/unit/zservices/governance/test_data_orchestrator_adapter_contract.py tests/unit/zservices/governance/test_data_operation_service_adapter_contract.py tests/unit/zservices/governance/test_service_factory_contract.py tests/core/di/test_service_factory.py tests/tools/test_quality_governance_gate.py --no-cov`，30 passed。
- 影响面确认
  - 不改变 `get_config_value()` fallback、audit stage/event 名称、`with_monitoring()` 返回值透传、`initialize()` / `shutdown()` 状态切换或 `_perform_shutdown()` 抽象契约。
  - 不改变各 adapter 的真实业务行为；本批只收窄基类 payload 类型，并用继承者 mypy/合同测试确认兼容。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `service_base.py` 显式 `dict[str, Any]` 粗略计数：6 -> 0。
  - `zservices/governance` 粗略计数：69 -> 63。
  - `zservices` 全体粗略计数：3797 -> 3791。
- 未治理项及原因
  - governance 剩余热点集中在 `data_operation_service_adapter.py`、`service_factory.py`、`evolution_monitor_service.py`、`data_orchestrator_adapter.py`。其中 data operation adapter 贴近数据任务编排，后续要单独 no-write 后分批治理。

### `data_orchestrator_adapter.py` 数据编排治理适配器 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 DataOrchestrator 依赖缺失时的默认空实现、自动初始化、健康检查、编排下载或停止行为的前提下，收窄数据编排治理适配器的 `dict[str, Any]` 边界。
- 治理内容
  - 复用 `service_base.JsonDict`，将 `_DataOrchestratorLike` 协议、`service_config`、`_service_config`、`_config`、`_perform_health_check()`、`orchestrate_data_download()`、`get_orchestrator_status()` 收窄为 JSON-like payload。
  - 对真实 orchestrator 返回的结果统一转字符串 key dict；审计 `errors_count` / `download_results_count` 前先判断 list/dict 类型。
  - 保留当前“DataOrchestrator 模块不存在，`_orchestrator=None`”的默认未初始化行为。
- 验证结果
  - Docker/app：`ruff check zservices/governance/adapters/data_orchestrator_adapter.py` passed。
  - Docker/app：`mypy zservices/governance/adapters/data_orchestrator_adapter.py zservices/governance/service_base.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/governance/test_data_orchestrator_adapter_contract.py tests/unit/zservices/governance/test_service_factory_contract.py tests/tools/test_quality_governance_gate.py --no-cov`，13 passed。
- 影响面确认
  - 不改变 `get_orchestrator()` 懒初始化、`get_supported_data_types()` fallback、`reload_config()`、`stop()` 或 `_perform_shutdown()` 行为。
  - 不触发真实下载，不新增 DataOrchestrator 实现，不改变数据源、metadata、latest/history/manifest、正式 scheduler 或资金/订单/仓位语义。
- 当前效果
  - `data_orchestrator_adapter.py` 显式 `dict[str, Any]` 粗略计数：8 -> 0。
  - `zservices/governance` 粗略计数：63 -> 55。
  - `zservices` 全体粗略计数：3791 -> 3783。
- 未治理项及原因
  - governance 剩余集中在 `data_operation_service_adapter.py`、`service_factory.py`、`evolution_monitor_service.py`。其中 `data_operation_service_adapter.py` 是数据操作编排适配层，虽然治理收益高，但影响面更接近数据任务动作，下一轮应单独 no-write 后再拆小批。

### `evolution_monitor_service.py` 进化监控 SSOT/readout 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `runtime_data/evolution_monitor_history.json` SSOT、UI 只读展示、离线评估写入或 DataFrame 输出字段的前提下，收窄进化监控服务的 `dict[str, Any]` 边界。
- 治理内容
  - 复用 `share.utils.runtime_parse_utils.JsonDict`，新增 `JsonRows` / `_dict_value()`，将 paper feedback summary、performance archive、record 输入、fitness/KPI rows、summary readout、disk load payload 收窄为 JSON-like dict/list。
  - `record_generation_performance()` 输入改为 `Mapping[str, object]`；写入前仍复制为 dict 并保留 generation/trader_type/timestamp fallback。
  - `_safe_float()` 接受 object 后先显式判断可转换类型，保持异常值回退默认值的原语义。
  - 移除 `cast(dict[str, Any], ...)`，从磁盘恢复记录时统一转字符串 key dict。
- 验证结果
  - Docker/app：`ruff check zservices/governance/evolution_monitor_service.py` passed。
  - Docker/app：`mypy zservices/governance/evolution_monitor_service.py zservices/adapters/evolution_data_adapter.py` passed。
  - Docker/app：`pytest -q tests/unit/test_evolution_monitor_service.py tests/unit/test_evolution_data_adapter.py tests/unit/zservices/test_evolution_monitor_di_registration.py tests/ui/pages/test_evolution_monitoring_page.py tests/contracts/test_evolution_monitoring_contracts.py --no-cov`，46 passed。
- 影响面确认
  - 不改变 `get_fitness_history()`、`get_fitness_trend()`、`get_kpi_report()`、`get_evolution_summary()` 的字段口径、排序、聚合指标或 convergence/diversity 监控算法。
  - 不改变 persist/load 路径、schema_version、updated_at、current_generation、performance_archive 落盘结构。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `evolution_monitor_service.py` 显式 `dict[str, Any]` 粗略计数：12 -> 0。
  - `zservices/governance` 粗略计数：55 -> 43。
  - `zservices` 全体粗略计数：3783 -> 3771。
- 未治理项及原因
  - governance 剩余集中在 `service_factory.py` 和 `data_operation_service_adapter.py`。`service_factory.py` 可作为下一批配置/注册 readout 专项；`data_operation_service_adapter.py` 贴近数据操作任务动作，应继续拆分处理。

### `service_factory.py` 服务治理工厂配置/健康摘要类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变服务实例创建、注册、健康检查、关闭或全局工厂 holder 行为的前提下，收窄服务治理工厂的配置和健康摘要 `dict[str, Any]` 边界。
- 治理内容
  - 复用 `service_base.JsonDict`，将 `_ConfigManagerLike.get_config()` 返回放宽为 `object`，由 `_merge_service_config()` 显式判断 mapping 后收窄。
  - `ServiceHealthSummary.services`、`ServiceRegistry._service_configs`、`register_service()`、`create_service()`、`get_service_instance()`、`create_*_adapter()` 的服务配置口径收窄为 `JsonDict` / `Mapping[str, object]`。
  - `_merge_service_config()` 返回 `JsonDict`，保留全局配置 + 服务专用配置后者优先的合并顺序。
- 验证结果
  - Docker/app：`ruff check zservices/governance/service_factory.py` passed。
  - Docker/app：`mypy zservices/governance/service_factory.py zservices/governance/service_base.py zservices/governance/adapters/unified_data_downloader_adapter.py zservices/governance/adapters/data_orchestrator_adapter.py zservices/governance/adapters/data_operation_service_adapter.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/governance/test_service_factory_contract.py tests/core/di/test_service_factory.py tests/unit/zservices/governance/test_health_monitor_contract.py tests/unit/zservices/governance/test_service_orchestrator_contract.py tests/tools/test_quality_governance_gate.py --no-cov`，24 passed。
- 影响面确认
  - 不改变 `ServiceRegistry.register_service()` 替换策略、`get_service_health_summary()` 计数逻辑、`shutdown_all_services()`、`ServiceGovernanceFactory.create_service()` 或全局 `get_service_factory()` / `reset_service_factory()` 行为。
  - 不改变各 adapter 的构造路径，不触发真实下载/编排/数据操作。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `service_factory.py` 显式 `dict[str, Any]` 粗略计数：13 -> 0。
  - `zservices/governance` 粗略计数：43 -> 30。
  - `zservices` 全体粗略计数：3771 -> 3758。
- 未治理项及原因
  - governance 当前只剩 `data_operation_service_adapter.py`。该文件贴近数据操作服务、任务状态、全量/增量/统一下载触发，继续治理必须单独 no-write 拆分，避免误改数据任务动作语义。

### `data_operation_service_adapter.py` 数据操作治理适配器 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 DataOperationService 延迟初始化、全量加载、增量更新、统一下载、任务状态检查、审计事件或 metrics 累计语义的前提下，收窄数据操作治理适配器的 `dict[str, Any]` 边界。
- 治理内容
  - 复用 `service_base.JsonDict`，将 `_DataOperationServiceLike` 协议、治理执行 helper、健康检查 payload、数据/任务状态 readout、统一下载返回和 metrics readout 收窄为 JSON-like payload。
  - 新增 `_json_dict()`，对底层服务返回的数据状态和任务状态统一转为字符串 key dict，避免动态 payload 继续向健康检查、审计和 readout 扩散。
  - 将异常审计补充数据放宽为 `Mapping[str, object]`，保留调用方传入小型只读 payload 的兼容性。
- 验证结果
  - Docker/app：`ruff check zservices/governance/adapters/data_operation_service_adapter.py` passed。
  - Docker/app：`mypy zservices/governance/adapters/data_operation_service_adapter.py zservices/governance/service_base.py zservices/governance/service_factory.py` passed。
  - Docker/app：`pytest -q tests/zservices/governance/test_data_operation_service_adapter.py tests/unit/zservices/governance/test_data_operation_service_adapter_contract.py tests/tools/test_quality_governance_gate.py --no-cov`，20 passed。
- 影响面确认
  - 不改变 `_get_service()` 对 `is_initialized: bool` 属性的 fail-fast 口径，不改变 `trigger_full_load_async()`、`trigger_incremental_update_async()`、`trigger_unified_download()` 参数传递和审计 operation 名称。
  - 不触发真实下载，不改变数据源、metadata、latest/history/manifest、正式 scheduler 或资金/订单/仓位语义。
- 当前效果
  - `data_operation_service_adapter.py` 显式 `dict[str, Any]` 粗略计数：30 -> 0。
  - `zservices/governance` 显式 `dict[str, Any]` 粗略计数：30 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3758 -> 3728。
- 未治理项及原因
  - governance 当前按显式 `dict[str, Any]` 口径已清零；后续不应继续在 governance 内机械找数字，应转回 zservices 全局 no-write 盘点，优先选择 readout/report/helper/config 等低风险边界。
  - `trading`、`training`、`data`、`jobs` 等剩余热点更贴近正式交易、训练、数据和调度主链，继续治理前必须单独确认生产者、消费者、验证方式和回滚方式。

### `zservices/services` 服务管理状态/readout 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变后台服务启动/停止/重启、监控线程、统一服务注册、事件通知或健康检查语义的前提下，收窄服务管理配置/status/stats readout 的 `dict[str, Any]` 边界。
- 治理内容
  - `background_service_manager.py` 新增 `JsonDict` / `JsonRows` 和小型收窄 helper，将配置读取、默认服务配置归一、`ServiceConfig.config`、单服务状态、全服务状态输出收窄为 JSON-like payload。
  - `unified_service_registry.py` 将 `get_stats()` 返回收窄为 `JsonDict`，保留注册表名称、服务总数、类型计数、health checker 和 listener 计数字段不变。
  - 对配置中的数值和列表显式收窄后再使用，避免用 `Any` 掩盖配置异常；异常值仍走既有默认值口径。
- 验证结果
  - Docker/app：`ruff check zservices/services/background_service_manager.py zservices/services/unified_service_registry.py` passed。
  - Docker/app：`mypy zservices/services/background_service_manager.py zservices/services/unified_service_registry.py zservices/interfaces/i_unified_service_registry.py` passed。
  - Docker/app：`pytest -q tests/zservices/services/test_background_service_manager.py tests/zservices/services/test_unified_service_registry.py tests/tools/test_quality_governance_gate.py --no-cov`，44 passed。
- 影响面确认
  - 不改变 singleton、默认服务注册、依赖检查、service thread、stop event、restart policy、`get_service_status()` 字段或 `get_stats()` 字段。
  - 不启动正式调度任务，不改变订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `zservices/services` 显式 `dict[str, Any]` 粗略计数：13 -> 6。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3728 -> 3721。
- 未治理项及原因
  - `zservices/services` 剩余主要在统一下载服务等下载参数/结果契约，贴近真实下载服务入口；继续治理前需要单独确认消费者和 targeted tests。
  - 下一批仍建议优先看 visualization/status readout 或 adapters 小型契约，暂不直接碰 trading/training/accounting/jobs 主链热点。

### `zservices/visualization` factory 配置/readout 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 VisualizationService / VisualizationManager 创建、单例缓存、配置合并、验证规则或对外便捷函数语义的前提下，收窄两个 visualization factory 的配置和只读信息 `dict[str, Any]` 边界。
- 治理内容
  - `visualization_service_factory.py` 新增 `JsonDict` 和 `_dict_value()`，将服务工厂配置、增量配置、深度合并、服务配置别名、服务信息 readout 收窄为 `Mapping[str, object]` / `dict[str, object]`。
  - `visualization_manager_factory.py` 新增 `JsonDict` 和 `_dict_value()`，将管理器工厂配置、配置中心加载结果、默认配置、管理器配置校验和便捷函数入参收窄为 JSON-like payload。
  - 保留历史 hybrid `get_instance()` descriptor、singleton factory 行为和默认配置字段；只在配置读入处统一字符串 key dict，避免动态配置继续扩散。
- 验证结果
  - Docker/app：`ruff check zservices/visualization/visualization_service_factory.py zservices/visualization/visualization_manager_factory.py` passed。
  - Docker/app：`mypy zservices/visualization/visualization_service_factory.py zservices/visualization/visualization_manager_factory.py zservices/visualization/visualization_service.py zservices/visualization/visualization_manager.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/visualization/test_visualization_service_factory.py tests/unit/zservices/visualization/test_visualization_manager_factory.py tests/contracts/test_visualization_service_contract.py tests/zservices/visualization/test_visualization_service.py tests/tools/test_quality_governance_gate.py --no-cov`，87 passed。
- 影响面确认
  - 不改变真实图表渲染、dashboard 生成、cache、export、manager component status 或 service health 行为。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `visualization_service_factory.py` 显式 `dict[str, Any]` 粗略计数：12 -> 0。
  - `visualization_manager_factory.py` 显式 `dict[str, Any]` 粗略计数：6 -> 0。
  - `zservices/visualization` 显式 `dict[str, Any]` 粗略计数：44 -> 26。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3721 -> 3703。
- 未治理项及原因
  - `visualization_service.py` 和 `visualization_manager.py` 仍有服务状态、主题配置、图表配置、dashboard 配置等动态边界；这些更贴近渲染/缓存/health 行为，建议下一批单独 no-write 后治理。
  - 不建议把 visualization 剩余 26 处一口气机械清完，避免把 chart data / dashboard config 这类自然动态输入误收窄过度。

### `visualization_manager.py` 管理器状态/config 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 VisualizationManager 初始化、服务委托、组件状态、性能指标或服务不可用空态语义的前提下，收窄管理器配置和状态 readout 的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict` 和 `_dict_value()`，将默认配置、外部配置合并、服务状态协议、管理器状态输出和便捷函数入参收窄为 `Mapping[str, object]` / `dict[str, object]`。
  - 对传入 `VisualizationService` 的 `service_config` 做 JSON-like dict 归一，避免配置中心动态 payload 继续向服务初始化扩散。
  - 保留服务不可用时 `not_available` 状态、`service_status` 聚合、`component_status` 和 `performance_metrics` 字段不变。
- 验证结果
  - Docker/app：`ruff check zservices/visualization/visualization_manager.py` passed。
  - Docker/app：`mypy zservices/visualization/visualization_manager.py zservices/visualization/visualization_service.py zservices/visualization/visualization_manager_factory.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/visualization/test_visualization_manager.py tests/contracts/test_visualization_service_contract.py tests/zservices/visualization/test_visualization_manager.py tests/tools/test_quality_governance_gate.py --no-cov`，66 passed。
- 影响面确认
  - 不改变 `render_chart()`、`render_evolution_chart()`、`render_system_dashboard()`、`export_chart()`、`clear_cache()` 的委托行为。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `visualization_manager.py` 显式 `dict[str, Any]` 粗略计数：11 -> 0。
  - `zservices/visualization` 显式 `dict[str, Any]` 粗略计数：26 -> 15。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3703 -> 3692。
- 未治理项及原因
  - `visualization_service.py` 剩余 15 处，涉及主题校验、chart data、dashboard config、health/status payload 和便捷函数配置；下一批应单独治理，尤其避免把 chart data 这种自然动态输入过度收窄。

### `visualization_service.py` 服务配置/status/health 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 VisualizationService 图表渲染、cache、export、dashboard、主题校验或服务状态字段语义的前提下，收窄服务配置和 status/health/readout 的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict`、`_dict_value()`、`_float_value()` 和 `_config_section()`，将配置中心读取、默认配置、theme、chart config、cache config、performance/chart_types/rendering section 读取收窄为 JSON-like payload。
  - `health_check()`、`get_service_status()`、`_perform_health_check()` 返回收窄为 `JsonDict`，保留 `healthy`、`service_name`、`is_initialized`、`component_count`、`cache_enabled`、`status` 等字段。
  - `generate_dashboard()` / `_generate_dashboard_impl()` 的 dashboard config 从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`，输出仍复制为普通 dict，避免调用方对象被服务内部持有。
  - 保留 chart data 的对象动态性；只将 `_validate_chart_data()` 输入表达为 `Mapping[str, object]`，不改变 x/y/labels 长度校验逻辑。
- 验证结果
  - Docker/app：`ruff check zservices/visualization/visualization_service.py` passed。
  - Docker/app：`mypy zservices/visualization/visualization_service.py zservices/visualization/visualization_manager.py zservices/visualization/visualization_service_factory.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/visualization/test_visualization_service.py tests/zservices/visualization/test_visualization_service.py tests/contracts/test_visualization_service_contract.py tests/unit/zservices/visualization/test_visualization_service_factory.py tests/tools/test_quality_governance_gate.py --no-cov`，90 passed。
- 影响面确认
  - 不改变 `render_chart()`、`render_evolution_chart()`、`render_system_dashboard()`、`generate_dashboard()`、`export_chart()`、`clear_cache()` 的行为。
  - 不改变配置默认值、缓存 TTL 默认值、禁用 chart type 的 warning 行为、theme fallback 或 service status 字段。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `visualization_service.py` 显式 `dict[str, Any]` 粗略计数：15 -> 0。
  - `zservices/visualization` 显式 `dict[str, Any]` 粗略计数：15 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3692 -> 3677。
- 未治理项及原因
  - visualization 包当前按显式 `dict[str, Any]` 口径已清零；后续不应继续在 visualization 内机械治理。
  - 下一批建议回到 zservices 全局 no-write，优先选择 adapters/providers/utils 这类边界小、测试明确的模块；暂不直接碰 trading/training/accounting/jobs 主链热点。

### `strategy_config_manager.py` / `data_integrity_service_impl.py` 配置与完整性适配器类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变策略 YAML 配置读写、DataIntegrityServiceImpl 规则注册、schema fail-fast 校验或底层 zinfra DataIntegrityService 委托语义的前提下，收窄两个小型基础设施模块的 `dict[str, Any]` 边界。
- 治理内容
  - `strategy_config_manager.py` 新增 `JsonDict`，将 YAML 读取返回和配置更新入参收窄为 `dict[str, object]` / `Mapping[str, object]`；读取时统一字符串 key，写入时复制为普通 dict。
  - `data_integrity_service_impl.py` 新增 `JsonDict`、`_dict_value()`、`_int_value()`，将 integrity config、schema、rule config、metadata、summary 转换边界收窄为 `Mapping[str, object]` / JSON-like payload。
  - 保留 `check_integrity()` 对 `symbols: list[str]` 的 fail-fast 行为、底层 zinfra `check_integrity()` 参数传递、report 转换字段和 repair 未实现的显式失败口径。
  - 新增 `tests/unit/zservices/test_config_and_integrity_type_boundaries.py`，直接覆盖 YAML key 归一、rule config 存取和 schema metadata 输出，避免只靠静态检查。
- 验证结果
  - Docker/app：`ruff check zservices/utils/strategy_config_manager.py zservices/adapters/data_integrity_service_impl.py tests/unit/zservices/test_config_and_integrity_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/utils/strategy_config_manager.py zservices/adapters/data_integrity_service_impl.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_config_and_integrity_type_boundaries.py tests/tools/test_quality_governance_gate.py --no-cov`，11 passed。
  - Docker/app：补充 `pytest -q tests/tools/test_quality_governance_gate.py tests/unit/test_imports.py tests/unit/test_service_bootstrap_injection_debt_governance.py --no-cov`，31 passed。
- 影响面确认
  - 不触发真实数据完整性扫描，不改变 bootstrap 注册、share `IDataIntegrityService` 稳定接口或底层 zinfra 数据检查逻辑。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `strategy_config_manager.py` 显式 `dict[str, Any]` 粗略计数：2 -> 0。
  - `data_integrity_service_impl.py` 显式 `dict[str, Any]` 粗略计数：6 -> 0。
  - `zservices/adapters` 显式 `dict[str, Any]` 粗略计数：16 -> 10。
  - `zservices/utils` 显式 `dict[str, Any]` 粗略计数：5 -> 3。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3677 -> 3669。
- 未治理项及原因
  - `evolution_data_adapter.py`、`validation_cache_manager_impl.py`、`market_data_provider_impl.py`、`distribution_risk_feature_provider.py` 等仍有少量边界；其中 distribution risk provider 会进入 RL runtime 特征链，后续治理前需要单独 no-write 影响面确认。
  - 下一批建议优先看 `evolution_data_adapter.py` 或 `validation_cache_manager_impl.py` 这类已有测试/质量门禁覆盖的小型 adapter。

### `evolution_data_adapter.py` evolution monitoring adapter 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 EvolutionMonitorService canonical vB archive 读取、历史 vA archive fallback、summary stats、fitness trend、refresh 或 cache 语义的前提下，收窄 evolution monitoring adapter 的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict` / `GenerationData` 和 JSON scalar helper，将 `get_evolution_summary()` 协议、cache 容器、summary payload、generation data、metadata 和历史 archive 转换收窄为 JSON-like payload。
  - cache 命中按调用点显式收窄：generation records 返回 list，performance/fitness trend 返回 DataFrame；类型不匹配时走既有空态。
  - `EvolutionGenerationRecord` 构造前显式转换 strategy/trader 字段和 float 指标，避免动态 JSON object 直接进入契约 dataclass。
  - 保留 `_get_generation_data()` 对 vA/vB 两种 archive 的兼容读取，不改变 record key、generation/trader_type fallback 或 refresh 清缓存行为。
- 验证结果
  - Docker/app：`ruff check zservices/adapters/evolution_data_adapter.py` passed。
  - Docker/app：`mypy zservices/adapters/evolution_data_adapter.py` passed。
  - Docker/app：`pytest -q tests/unit/test_evolution_data_adapter.py tests/tools/test_quality_governance_gate.py --no-cov`，29 passed。
- 影响面确认
  - 不改变 EvolutionMonitorService 的 SSOT、`get_kpi_report()`、`get_fitness_trend()`、`get_evolution_summary()` 消费语义。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `evolution_data_adapter.py` 显式 `dict[str, Any]` 粗略计数：6 -> 0。
  - `zservices/adapters` 显式 `dict[str, Any]` 粗略计数：10 -> 4。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3669 -> 3663。
- 未治理项及原因
  - `validation_cache_manager_impl.py`、`market_data_provider_impl.py` 仍有少量 adapter 边界，可继续小步治理。
  - `distribution_risk_feature_provider.py` 会被 RL runtime 消费，虽然数量少，但涉及训练特征链，后续需要单独 no-write 影响面确认。

### `validation_cache_manager_impl.py` / `market_data_provider_impl.py` adapter readout 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 validation cache 委托、缓存统计字段、market data provider 空态 readout 或 share 接口契约的前提下，清理 adapters 包最后的 `dict[str, Any]` 边界。
- 治理内容
  - `validation_cache_manager_impl.py` 新增 `JsonDict`、`_dict_value()`、`_int_value()`、`_float_value()`，将 backend `get_cache_stats()` payload 和 `update_cache_metadata()` 入参收窄为 JSON-like payload / `Mapping[str, object]`。
  - `market_data_provider_impl.py` 新增 `JsonNestedDict`，将当前空态 `get_symbol_info()` 和 `check_data_availability()` 返回边界收窄为 `dict[str, dict[str, object]]`。
  - 新增 `tests/unit/zservices/test_validation_cache_manager_type_boundaries.py`，覆盖 stats 动态 payload 数值收窄和 metadata mapping 入参。
  - 新增 `tests/unit/zservices/test_market_data_provider_type_boundaries.py`，覆盖 symbol info / availability 空态 readout 契约。
- 验证结果
  - Docker/app：`ruff check zservices/adapters/validation_cache_manager_impl.py zservices/adapters/market_data_provider_impl.py tests/unit/zservices/test_validation_cache_manager_type_boundaries.py tests/unit/zservices/test_market_data_provider_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/adapters/validation_cache_manager_impl.py zservices/adapters/market_data_provider_impl.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_validation_cache_manager_type_boundaries.py tests/unit/zservices/test_market_data_provider_type_boundaries.py tests/tools/test_quality_governance_gate.py --no-cov`，12 passed。
- 影响面确认
  - 不触发真实缓存清理、不触发真实行情下载，不改变 bootstrap 注册、share `IValidationCacheManager` / `IMarketDataProvider` 接口或底层 zinfra provider/cache manager 行为。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `validation_cache_manager_impl.py` 显式 `dict[str, Any]` 粗略计数：2 -> 0。
  - `market_data_provider_impl.py` 显式 `dict[str, Any]` 粗略计数：2 -> 0。
  - `zservices/adapters` 显式 `dict[str, Any]` 粗略计数：4 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3663 -> 3659。
- 未治理项及原因
  - `zservices/adapters` 当前按显式 `dict[str, Any]` 口径已清零；后续不应继续在 adapters 内机械治理。
  - 下一批建议看 `zservices/providers` / `zservices/utils` 剩余小边界；其中 `distribution_risk_feature_provider.py` 涉及 RL runtime 特征链，需先做 no-write 影响面确认。

### `stock_basic_info_service.py` 内存缓存类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变股票基础信息读取、UnifiedDataManager 缓存优先、内存缓存 TTL、外部数据源回退或空 DataFrame 降级语义的前提下，收窄 StockBasicInfoService 内存缓存的 `dict[str, Any]` 边界。
- 治理内容
  - 将 `_memory_cache` 从 `dict[str, Any]` 收窄为 `dict[str, pd.DataFrame]`。
  - 保留 `_save_to_cache()` 写入 `data.copy()`、`_get_from_cache()` TTL 判断和 DataFrame 返回语义。
- 验证结果
  - Docker/app：`ruff check zservices/services/stock_basic_info_service.py tests/zservices/services/test_stock_basic_info_service.py` passed。
  - Docker/app：`mypy zservices/services/stock_basic_info_service.py` passed。
  - Docker/app：`pytest -q tests/zservices/services/test_stock_basic_info_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不触发真实外部下载，不改变 `get_all_stocks()`、`get_stock_info()`、`refresh_cache()`、`clear_cache()`、`get_cache_metrics()` 的调用口径。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `stock_basic_info_service.py` 显式 `dict[str, Any]` 粗略计数：1 -> 0。
  - `zservices/services` 当前小模块显式 `dict[str, Any]` 粗略计数减少 1。
- 未治理项及原因
  - `unified_data_downloader.py` 是真实下载入口，暂不为清类型数字直接治理，需要单独评估数据源/下载副作用。
  - `distribution_risk_feature_provider.py` 进入 RL runtime 特征链，需单独 no-write 影响面分析。
  - `ai_assistant.py`、`i_data_orchestrator.py`、`i_unified_service_registry.py` 可作为下一批候选，但应先确认消费者和接口契约。

### `ai_assistant.py` 辅助工具输入类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 GPTAssistant 初始化、OpenAI 可用性 fail-fast、prompt 拼接、`json.dumps()` 序列化或 API 调用重试语义的前提下，收窄辅助分析入口的 `dict[str, Any]` 入参边界。
- 治理内容
  - 将 `stock_analysis()` 的 `stock_data`、`strategy_optimization()` 的 `performance_data`、`market_trend_analysis()` 的 `market_data` 从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`。
  - 移除该文件对 `Any` 的依赖，保留 conversation history、config 读取和 mock_mode/fail-fast 行为。
- 验证结果
  - Docker/app：`ruff check zservices/utils/ai_assistant.py` passed。
  - Docker/app：`mypy zservices/utils/ai_assistant.py` passed。
  - Docker/app：`pytest -q tests/unit/test_imports.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 当前直接消费者主要是辅助提交工具，且其调用集中在 `code_completion()` / 历史 chat completion 入口；本批不改变这些入口。
  - 不触发真实 OpenAI 调用，不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `ai_assistant.py` 显式 `dict[str, Any]` 粗略计数：3 -> 0。
  - `zservices/utils` 显式 `dict[str, Any]` 粗略计数：3 -> 0。
- 未治理项及原因
  - `i_data_orchestrator.py` / `i_unified_service_registry.py` 是接口契约文件，下一批若治理需先确认实现与消费者。
  - `unified_data_downloader.py` 和 `distribution_risk_feature_provider.py` 分别涉及真实下载入口与 RL 特征链，继续暂缓到独立影响面分析。

### `zservices/interfaces` 最小接口 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不扩大 zservices/interfaces 接口面、不恢复历史数据编排空壳、不改变统一验证服务或服务注册表运行语义的前提下，将接口层 JSON-like payload 与已有实现对齐。
- 治理内容
  - `i_data_orchestrator.py` 新增 `JsonDict`，将 `IDataValidationService.validate_data()` 返回值从 `dict[str, Any]` 收窄为 `dict[str, object]`，对齐 `DataValidationServiceImpl.validate_data()` 既有返回口径。
  - `i_unified_service_registry.py` 新增 `JsonDict`，将 `ServiceRegistration.properties` 从 `dict[str, Any] | None` 收窄为 `dict[str, object] | None`，对齐 `ServiceRegistryFacade._dict_or_none()` 的字符串 key metadata payload。
  - 保留 `ServiceRegistration[Any]` 和 `IUnifiedServiceRegistry[Any]` 泛型服务实例注册口径；这表达“可注册任意服务实例”，不是本批 JSON payload 边界。
- 验证结果
  - Docker/app：`ruff check zservices/interfaces/i_data_orchestrator.py zservices/interfaces/i_unified_service_registry.py zservices/validation/data_validation_service_impl.py zservices/facade/service_registry_facade.py zservices/services/unified_service_registry.py` passed。
  - Docker/app：`mypy zservices/interfaces/i_data_orchestrator.py zservices/interfaces/i_unified_service_registry.py zservices/validation/data_validation_service_impl.py zservices/facade/service_registry_facade.py zservices/services/unified_service_registry.py` passed。
  - Docker/app：`pytest -q tests/unit/test_zservices_interfaces_surface.py tests/zservices/services/test_unified_service_registry.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 `zservices/interfaces` 当前最小正式面：`IDataService`、`IDataValidationService`、`IUnifiedServiceRegistry`、`ServiceRegistration` 等仍为现有入口。
  - 不改变注册表 key、DI 容器 SSOT、注册/注销/list/health check 行为，也不改变验证服务文件/目录分流或异常返回字段。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `i_data_orchestrator.py` 显式 `dict[str, Any]` 粗略计数：1 -> 0。
  - `i_unified_service_registry.py` 显式 `dict[str, Any]` 粗略计数：1 -> 0。
  - `zservices/interfaces` 显式 `dict[str, Any]` 粗略计数：2 -> 0。
- 未治理项及原因
  - `i_unified_service_registry.py` 中 `ServiceRegistration[Any]` 仍保留，原因是服务实例泛型，不是 JSON payload；若要进一步收窄需整体调整 registry/facade 泛型契约，不建议为数字治理。
  - `unified_data_downloader.py` 和 `distribution_risk_feature_provider.py` 仍需独立影响面分析。

### `unified_data_downloader.py` legacy 下载器 JSON payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不触发外部 HTTP、不改变正式 A 股数据下载主链、不改变 legacy news/finance downloader 分发语义的前提下，收窄旧下载器的动态参数和响应 payload 边界。
- 治理内容
  - 新增 `JsonDict`、`JsonRows`、`DownloadParams` 和 JSON/参数收窄 helper。
  - 将 `DataSource.download_data()`、`NewsDataSource.download_data()`、`FinancialDataSource.download_data()`、`UnifiedDataDownloader.download()`、`download_multiple()` 的 `params` 从 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`。
  - 将 HTTP JSON 响应通过 `_rows_from_payload()` 显式过滤为字符串 key 的 JSON-like rows；保留 200 返回数据、非 200 返回空列表、异常返回空列表的原有降级口径。
  - 新增 `tests/unit/zservices/test_unified_data_downloader_type_boundaries.py`，用内存假数据源验证 `download_multiple()`，并验证新闻 `source.name` 嵌套读取，不触发外部网络。
- 验证结果
  - Docker/app：`ruff check zservices/services/unified_data_downloader.py tests/unit/zservices/test_unified_data_downloader_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/services/unified_data_downloader.py tests/unit/zservices/test_unified_data_downloader_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_unified_data_downloader_type_boundaries.py tests/unit/zservices/governance/test_unified_data_downloader_adapter_contract.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 当前正式数据下载契约主要走 `zservices/data/*`、scheduler request 和 `DataDownloadFacade`；本 legacy 文件不作为正式 A 股下载主链。
  - 不改变 `create_unified_data_downloader()`、`add_data_source()`、`remove_data_source()`、`download()`、`download_multiple()` 的外部调用形态。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `unified_data_downloader.py` 显式 `dict[str, Any]` 粗略计数：5 -> 0。
  - `zservices/services` 当前剩余小模块显式 `dict[str, Any]` 粗略计数减少 5。
- 未治理项及原因
  - `distribution_risk_feature_provider.py` 仍进入 RL observation 特征链，不能为数字清零直接治理；需要单独确认历史 facts 读取、空态填充、特征列契约和 RL runtime 测试。

### `distribution_risk_feature_provider.py` RL observation facts attach 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 distribution risk 历史 facts 读取、`DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS`、rolling 3 日特征、空态补列或 RL observation attach 语义的前提下，收窄 provider 内部 JSON facts payload 的 `dict[str, Any]` 边界。
- 治理内容
  - 新增 `JsonDict` 与 `_json_dict()`，将 JSON 读取结果、`fact_map` 行、日缓存和 DataFrame rows 从动态 `dict[str, Any]` 收窄为字符串 key 的 JSON-like payload。
  - 保留 history 文件优先、`distribution_risk_fact_last.json` fallback、`as_of_date` 匹配、`risk_score/confidence_score/risk_level` 读取、可选 `dragon_tiger_sell_pressure_score / market_confirmation_score` 字段和 NaN 空态填充语义。
- 验证结果
  - Docker/app：`ruff check zservices/providers/distribution_risk_feature_provider.py tests/unit/zservices/providers/test_distribution_risk_feature_provider.py` passed。
  - Docker/app：`mypy zservices/providers/distribution_risk_feature_provider.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/providers/test_distribution_risk_feature_provider.py tests/unit/share/contracts/test_distribution_risk_contracts.py tests/unit/zservices/test_rl_serving_runtime.py::test_predict_trader_rl_target_rows_attaches_distribution_risk_candidate_features tests/zservices/training/test_rl_training_runtime_runs.py::test_rl_training_runtime_persists_distribution_risk_candidate_contract tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 provider 对 `runtime_data/distribution_risk_fact_history/` 与 `runtime_data/distribution_risk_fact_last.json` 的只读读取路径。
  - 不改变 RL serving/training 的 `enable_distribution_risk_candidate_features` 开关、feature group counts 或 observation feature columns。
  - 不接入订单、仓位、资金、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `distribution_risk_feature_provider.py` 显式 `dict[str, Any]` 粗略计数：4 -> 0。
  - `zservices/providers` 当前显式 `dict[str, Any]` 粗略计数：4 -> 0。
- 未治理项及原因
  - 本批只治理 JSON facts 容器，不继续扩展到 RL attach helper 中的 provider `Any` 协议；后者需要单独设计 Protocol，避免误改训练/serving 调用契约。

### `zservices/settings.py` / `zservices/session.py` 配置与会话 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 ConfigManager 作为配置 SSOT、Pydantic 校验、懒加载单例、会话字段或 session lifecycle 语义的前提下，收窄配置和会话 JSON-like payload 的 `dict[str, Any]` 边界。
- 治理内容
  - `settings.py` 新增 `JsonDict`，将一级配置块、`UnifiedSettings.as_dict()`、`_config_dict_or_empty()`、`get_config()` 返回口径从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - 保留 `extra="allow"`、校验失败 fallback、`settings = get_settings()` 兼容入口和 ConfigManager 读取路径。
  - `session.py` 新增 `JsonDict`，将 `TradingSession.results` 与 `to_dict()` 返回口径收窄为 JSON-like payload。
  - 新增 `tests/unit/zservices/test_settings_and_session_type_boundaries.py`，覆盖 settings 导出与 session 序列化。
- 验证结果
  - Docker/app：`ruff check zservices/settings.py zservices/session.py tests/unit/zservices/test_settings_and_session_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/settings.py zservices/session.py tests/unit/zservices/test_settings_and_session_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_settings_and_session_type_boundaries.py tests/unit/test_imports.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变配置来源、默认配置块、懒加载时机或 `get_settings()` / `get_config()` 兼容入口。
  - 不改变 `TradingSession` 的 `session_id/start_time/end_time/status/parameters/results/logs` 字段。
  - 不接入订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `zservices/settings.py` 显式 `dict[str, Any]` 粗略计数：11 -> 0。
  - `zservices/session.py` 显式 `dict[str, Any]` 粗略计数：2 -> 0。
- 未治理项及原因
  - 下一批不再有外围小模块可直接扫尾；剩余主要集中在 `trading`、`training`、`data`、`jobs`、`accounting`，应按正式链路/只读 readout/helper 专项分别 no-write 影响面分析。

### `data_baseline_service.py` baseline summary/cache stats 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变数据基准计算、股票池缓存、交易日历读取、缺口分析消费或 baseline result cache 语义的前提下，收窄 DataBaselineService 的 summary/cache stats JSON-like 输出边界。
- 治理内容
  - 新增 `JsonDict` 与 `_json_dict()`，将 `DataBaseline.stock_details`、`DataBaseline.to_dict()`、`get_stock_pool_cache_stats()`、`get_baseline_summary()`、`get_baseline_cache_stats()` 从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - `_normalize_date()` 入参收窄为 `object`，移除本文件对 `Any` 的依赖。
  - 保留缓存命中恢复 `DataBaseline`、股票 lifecycle 计算、交易日历 fail-closed、审计日志和 baseline cache 写入语义。
  - 在 `tests/zservices/data/test_data_baseline_service.py` 补充 baseline payload/summary/cache stats 类型边界测试，避免触发真实股票池或交易日历。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/data_baseline_service.py tests/zservices/data/test_data_baseline_service.py` passed（项目 ruff 配置会过滤该路径，故本批用 isolated 做目标文件静态复核）。
  - Docker/app：`mypy zservices/data/data_baseline_service.py tests/zservices/data/test_data_baseline_service.py` passed。
  - Docker/app：`pytest -q tests/zservices/data/test_data_baseline_service.py tests/zservices/services/test_gap_analysis_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 `calculate_baseline()`、`get_baseline()`、`clear_cache()`、股票池文件缓存、baseline result cache 或 gap analysis mixin 调用入口。
  - 不触发真实下载，不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `data_baseline_service.py` 显式 `dict[str, Any]` 粗略计数：5 -> 0。
- 未治理项及原因
  - `zservices/data` 剩余热点主要在 data download web/status/index/job 相关链路，涉及 UI/正式 request/下载状态，后续应按单文件消费者和写盘副作用逐项评估。

### `market_data_loader.py` scheduler snapshot helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 scheduler 行情快照 helper 的 fail-fast、逐 symbol 读取、空结果报错或输出 DataFrame 语义的前提下，收窄 data manager 与 rows payload 边界。
- 治理内容
  - 新增 `_MarketDataManager` Protocol，表达 helper 只依赖 `get_stock_data()`，不再把 `data_manager` 标成 `Any`。
  - 将 `load_equity_market_snapshot()` 返回值标为 `pd.DataFrame`，将内部 rows 从 `list[dict[str, Any]]` 收窄为 `list[dict[str, object]]`。
  - 新增 `_json_dict()`，对 `df.iloc[-1].to_dict()` 的动态结果先转为字符串 key payload 再补 `symbol`。
  - 新增 `tests/unit/zservices/data/test_market_data_loader_type_boundaries.py`，用内存 fake data manager 覆盖成功与空 universe fail-fast。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/market_data_loader.py tests/unit/zservices/data/test_market_data_loader_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/market_data_loader.py tests/unit/zservices/data/test_market_data_loader_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_market_data_loader_type_boundaries.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 `DataUpdateScheduler` 上层调用时的异常处理边界；仍由上层决定是否兜底。
  - 不触发真实下载，不改变正式 request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `market_data_loader.py` 显式 `dict[str, Any]` 粗略计数：1 -> 0。
- 未治理项及原因
  - 后续可评估 `task_management.py` / `async_download.py` 这类扩展层 metadata，但下载 core/web/status 相关文件需单独看写盘和 UI 消费。

### `extensions/task_management.py` 下载任务 metadata 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 TaskManagementExtension 内存任务管理、任务 ID 生成、状态流转或 UnifiedDataDownloadService 可选扩展语义的前提下，收窄任务 metadata payload。
- 治理内容
  - 新增 `JsonDict`，将 `TaskInfo.metadata` 从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - `create_task()` 的动态 `**params` 显式标为 `object`，写入 metadata 前统一字符串 key。
  - 为 `update_progress()` 补返回注解。
  - 新增 `tests/unit/zservices/data/test_task_management_type_boundaries.py`，覆盖 metadata 保存、状态流转和 list 查询。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/extensions/task_management.py tests/unit/zservices/data/test_task_management_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/extensions/task_management.py tests/unit/zservices/data/test_task_management_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_task_management_type_boundaries.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变任务存储仍为内存版 `_tasks`，不改变 `start_task()`、`pause_task()`、`cancel_task()`、`get_task_status()` 或 `list_tasks()` 行为。
  - 不触发真实下载，不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `extensions/task_management.py` 显式 `dict[str, Any]` 粗略计数：1 -> 0。
- 未治理项及原因
  - `async_download.py` 还有 params/batch result 边界，但会进入异步下载执行封装，后续应单独验证 core downloader 调用语义。

### `extensions/async_download.py` 异步下载扩展 params/batch result 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 AsyncDownloadExtension 可选扩展、线程池委托、batch 聚合、retry 或 core downloader 调用形态的前提下，收窄异步下载请求参数和批次结果 payload。
- 治理内容
  - 新增 `JsonDict`、`_CoreDownloader` Protocol、`_BatchDownloadResult` TypedDict 和 `_int_param()`。
  - 将 `DownloadRequest.params` 从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - 将 `_download_batch()` 返回值从 `dict[str, Any]` 收窄为 `_BatchDownloadResult`，并将动态 failed symbols 统一转成 `list[str]`。
  - 为 `AsyncDownloadExtension.__init__()`、`set_core_downloader()`、`async_download()`、`_download_batch()`、`download_with_retry()` 补充真实边界注解。
  - 新增 `tests/unit/zservices/data/test_async_download_type_boundaries.py`，用 fake core downloader 验证 params 透传、批次聚合和 batch download request 传参。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/extensions/async_download.py tests/unit/zservices/data/test_async_download_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/extensions/async_download.py tests/unit/zservices/data/test_async_download_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_async_download_type_boundaries.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 `UnifiedDataDownloadService(enable_async=True)` 的扩展初始化路径，不改变 `async_download()` / `batch_download()` 对 core downloader 的委托方式。
  - 不触发真实下载，不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `extensions/async_download.py` 显式 `dict[str, Any]` 粗略计数：2 -> 0。
- 未治理项及原因
  - `zservices/data/core/download_types.py` 仍有核心 dataclass metadata/diagnosis 动态字段；这是跨 download core 的共享结果契约，后续需单独评估所有消费者，不应混入扩展层治理。

### `gap_analysis/mixins/cache_mixin.py` 元数据完整性诊断 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 gap analysis 缓存键、metadata integrity 状态判断、短 TTL 缓存或缺口分析主流程的前提下，收窄元数据完整性诊断返回 payload。
- 治理内容
  - 新增 `JsonDict` 与 `_json_dict()`，将 `check_metadata_integrity()` 返回值从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - 缓存命中路径先统一字符串 key，再补 `cache_used=True`。
  - 新增 `tests/unit/zservices/data/test_gap_analysis_cache_mixin_type_boundaries.py`，覆盖缓存命中和 metadata manager 计算/写缓存路径。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/gap_analysis/mixins/cache_mixin.py tests/unit/zservices/data/test_gap_analysis_cache_mixin_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/gap_analysis/mixins/cache_mixin.py tests/unit/zservices/data/test_gap_analysis_cache_mixin_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_gap_analysis_cache_mixin_type_boundaries.py tests/zservices/services/test_gap_analysis_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 `_generate_metadata_integrity_cache_key()`、`force_refresh`、metadata manager 读取、`cache_manager.set(..., ttl=600)` 或状态字段。
  - 不触发真实下载，不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `gap_analysis/mixins/cache_mixin.py` 显式 `dict[str, Any]` 粗略计数：1 -> 0。
- 未治理项及原因
  - gap analysis 其他 mixin 仍有 gate/api/detection 动态 payload；其中部分可能影响缺口诊断与 UI/API 输出，后续需逐个小批验证。

### `extensions/progress_tracking.py` 下载进度 metadata 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变下载进度百分比、统计计算、回调触发、tracker 生命周期或 ProgressTrackingExtension 可选扩展语义的前提下，收窄进度 metadata payload。
- 治理内容
  - 新增 `JsonDict`，将 `ProgressInfo.metadata`、`DownloadStatistics.metadata` 和 `ProgressTracker.metadata` 从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - `set_metadata()` 的 value 从 `Any` 收窄为 `object`，并补充 `__post_init__()`、`ProgressTracker.__init__()`、`update_progress()` 返回注解。
  - 新增 `tests/unit/zservices/data/test_progress_tracking_type_boundaries.py`，覆盖 metadata、callback、statistics、active task 和 remove tracker。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/extensions/progress_tracking.py tests/unit/zservices/data/test_progress_tracking_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/extensions/progress_tracking.py tests/unit/zservices/data/test_progress_tracking_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_progress_tracking_type_boundaries.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 `track_progress()`、`get_progress()`、`get_statistics()`、`remove_tracker()` 或 `get_all_progress()` 的行为。
  - 不触发真实下载，不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `extensions/progress_tracking.py` 显式 `dict[str, Any]` 粗略计数：3 -> 0。
- 未治理项及原因
  - `gap_analysis/types.py` / `core/download_types.py` 是共享结果 dataclass 契约，后续可单独治理，但必须覆盖 gap analysis、download core、validation report 等消费者。

### `gap_analysis/types.py` 缺口分析领域模型类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 GapAnalysisResult / GapInfo 字段、gate decision 枚举、`to_dict()` 公共输出格式或 gap analysis 消费语义的前提下，收窄缺口分析领域模型的 metadata/diagnosis payload。
- 治理内容
  - 新增 `JsonDict`，将 `GapInfo.metadata`、`GapAnalysisResult.diagnosis` 和 `GapAnalysisResult.to_dict()` 返回值从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - `to_dict()` 改为显式构造稳定 public shape，保留 `gaps[].date_range`、`gate_decision.value`、`cache_hit` 等原字段。
  - 新增 `tests/unit/zservices/data/test_gap_analysis_types_type_boundaries.py`，锁住 `to_dict()` 对外格式。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/gap_analysis/types.py tests/unit/zservices/data/test_gap_analysis_types_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/gap_analysis/types.py tests/unit/zservices/data/test_gap_analysis_types_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_gap_analysis_types_type_boundaries.py tests/zservices/services/test_gap_analysis_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 `zservices.data.gap_analysis` exports、`GapAnalysisCacheMixin._cache_result()` 使用 `result.to_dict()` 的语义或 gap analysis service 的 gate decision 行为。
  - 不触发真实下载，不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `gap_analysis/types.py` 显式 `dict[str, Any]` 粗略计数：3 -> 0。
- 未治理项及原因
  - `core/download_types.py` 仍是更底层共享 download/gap/validation result 契约，后续需要覆盖 core/download service/async extension/validation report 消费。

### `core/download_types.py` 下载核心结果 dataclass 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 DownloadStatus、GapInfo、GapAnalysisResult、DownloadResult、ValidationReport 字段名、默认值或构造语义的前提下，收窄下载核心结果 dataclass 的 JSON-like payload。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `GapInfo.metadata`、`GapAnalysisResult.diagnosis`、`DownloadResult.metadata`、`ValidationReport.validation_errors`、`ValidationReport.metadata` 从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 JSON-like payload。
  - 新增 `tests/unit/zservices/data/test_core_download_types_type_boundaries.py`，覆盖四个核心 dataclass 的 metadata / diagnosis / validation error rows。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/core/download_types.py tests/unit/zservices/data/test_core_download_types_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/core/download_types.py tests/unit/zservices/data/test_core_download_types_type_boundaries.py zservices/data/extensions/async_download.py tests/unit/zservices/data/test_async_download_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_core_download_types_type_boundaries.py tests/unit/zservices/data/test_async_download_type_boundaries.py tests/zservices/data/test_unified_download_core_index_minute_30m.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 download core 返回对象字段、async extension 使用 `DownloadResult` 的语义、ValidationReport 基本字段或 GapAnalysisResult 构造。
  - 不触发真实下载，不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `core/download_types.py` 显式 `dict[str, Any]` 粗略计数：5 -> 0。
- 未治理项及原因
  - `unified_download_core.py`、`data_download_web_service.py`、`download_status_manager.py` 等仍有大量动态 payload；这些涉及真实下载、UI 状态或调度消费，后续需单独影响面分析。

### `extensions/breakpoint_resume.py` checkpoint payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变断点续传 backend 选择、file/Mongo 存储行为、checkpoint 字段或恢复信息语义的前提下，收窄 checkpoint JSON payload。
- 治理内容
  - 新增 `JsonDict`、`_json_dict()`、`_str_list()`，将 `Checkpoint.metadata`、`Checkpoint.to_dict()`、`Checkpoint.from_dict()`、`save_checkpoint(metadata=...)`、`get_resume_info()` 从 `dict[str, Any]` 收窄为 JSON-like payload。
  - `Checkpoint.to_dict()` 改为显式构造字段，保留 status value 与 created/updated ISO 字符串。
  - `Checkpoint.from_dict()` 不再原地修改输入 dict，而是复制/转换后构造 dataclass。
  - 新增 `tests/unit/zservices/data/test_breakpoint_resume_type_boundaries.py`，覆盖 checkpoint round-trip、文件存储 save/load 和 resume info。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/extensions/breakpoint_resume.py tests/unit/zservices/data/test_breakpoint_resume_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/extensions/breakpoint_resume.py tests/unit/zservices/data/test_breakpoint_resume_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_breakpoint_resume_type_boundaries.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 `BreakpointResumeExtension(backend="file"|"mongodb")`、`save_checkpoint()`、`load_checkpoint()`、`delete_checkpoint()`、`can_resume()` 或 `get_resume_info()` 的外部语义。
  - 测试只用临时目录 file backend，不触发 MongoDB 或真实下载。
  - 不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `extensions/breakpoint_resume.py` 显式 `dict[str, Any]` 粗略计数：5 -> 0。
- 未治理项及原因
  - `unified_download_service.py` 仍有异构 `extensions` 注册表 `Any`；后续可用 Protocol/Union 单独治理，但需覆盖 task/breakpoint/async/progress 四类扩展委托。

### `gap_analysis/mixins/gate_mixin.py` 门控配置与诊断 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变缺口分析门控阈值、BLOCK/WARN/PASS 判定、估算公式、诊断字段或 GapAnalysisService 消费语义的前提下，收窄 gate mixin 的配置读取和诊断 payload 类型边界。
- 治理内容
  - 清理迁移期未使用导入，移除对原大文件残留依赖的表象，避免后续误判消费者。
  - 将 `estimation_params` 收窄为现有 `_EstimationParams` 契约，将 `gate_thresholds` 收窄为 `dict[str, int]`。
  - 将 `_generate_diagnosis()`、`_diagnose_empty_stock_pool()`、`_get_default_config()` 返回值从 `dict[str, Any]` 收窄为已有 `JsonDict`。
  - 将 gate 日志从 f-string 改为惰性格式化，不改变日志文案和分支行为。
  - 新增 `tests/unit/zservices/data/test_gap_analysis_gate_mixin_type_boundaries.py`，覆盖估算参数读取、BLOCK/WARN/PASS、空标的池诊断、缺口优先级分布和默认配置 section。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/gap_analysis/mixins/gate_mixin.py tests/unit/zservices/data/test_gap_analysis_gate_mixin_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/gap_analysis/mixins/gate_mixin.py tests/unit/zservices/data/test_gap_analysis_gate_mixin_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_gap_analysis_gate_mixin_type_boundaries.py tests/zservices/services/test_gap_analysis_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed，51 passed。
- 影响面确认
  - 不改变 `_estimate_download_requirements()`、`_make_gate_decision()`、`_generate_diagnosis()` 的字段、阈值、返回文案或 GateDecision。
  - 不触发真实下载，不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `gap_analysis/mixins/gate_mixin.py` 显式 `dict[str, Any]` / `Any` 粗略计数：8 -> 0。
- 未治理项及原因
  - `unified_download_service.py` 的异构 extension registry 仍可治理，但需要单独设计 typed registry/getter 并覆盖四类扩展委托，避免把异构对象草率改成 `object` 后依赖 cast。

### `unified_download_service.py` 可选扩展注册表类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 UnifiedDataDownloadService core 初始化、扩展开关、任务/进度/异步委托、DataDownloadFacade 消费语义或真实下载路径的前提下，收窄异构 `extensions` 注册表。
- 治理内容
  - 新增 `_DataDownloadExtension` Union 类型，覆盖 TaskManagement、BreakpointResume、AsyncDownload、ProgressTracking 四类可选扩展。
  - 将 `self.extensions` 从 `dict[str, Any]` 收窄为 `dict[str, _DataDownloadExtension]`。
  - 新增四个 typed getter：`_task_management_extension()`、`_breakpoint_resume_extension()`、`_async_download_extension()`、`_progress_tracking_extension()`，公开委托方法统一通过 getter 调用。
  - 将 `create_task()` params、`save_checkpoint()` checkpoint 参数、`async_download()` batch_size、`batch_download()` requests、progress callback 和各类返回值补为真实扩展契约。
  - 新增 `tests/unit/zservices/data/test_unified_download_service_extension_types.py`，覆盖 task/progress facade 委托、空 symbol async 委托、缺失扩展 fail-fast 和 string-based 扩展 introspection。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/unified_download_service.py tests/unit/zservices/data/test_unified_download_service_extension_types.py` passed。
  - Docker/app：`mypy zservices/data/unified_download_service.py tests/unit/zservices/data/test_unified_download_service_extension_types.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_unified_download_service_extension_types.py tests/unit/zservices/data/test_async_download_type_boundaries.py tests/unit/zservices/data/test_task_management_type_boundaries.py tests/unit/zservices/data/test_progress_tracking_type_boundaries.py tests/contracts/test_data_download_facade_contract.py tests/tools/test_quality_governance_gate.py --no-cov` passed，22 passed。
- 影响面确认
  - 不改变扩展名字符串、`has_extension()`、`list_extensions()`、`_require_extension()` 的 public 行为。
  - 异步测试使用空 symbol 列表，不进入真实 core 单标的下载；本批不触发真实下载、checkpoint 写盘、MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `unified_download_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：2 -> 0。
- 未治理项及原因
  - `zservices/data` 后续剩余热点主要在 web/status/core 下载状态，涉及 UI 状态、真实下载或调度消费，下一批仍需按单文件消费者和副作用边界 no-write 评估。

### `error_status_handler.py` ERROR 诊断 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 ERROR 状态识别、metadata SSOT 读取、统计口径、修复建议文案或诊断服务消费者边界的前提下，收窄错误行、摘要和修复建议 payload。
- 治理内容
  - 新增 `JsonDict`、`ErrorRecord`、`RepairSuggestion`，将错误诊断行和修复建议从 `dict[str, Any]` 收窄为稳定 `TypedDict`。
  - 将 `analyze_error_status()`、`get_error_summary()`、`_collect_errors_for_data_type()`、`_generate_error_statistics()`、`_generate_repair_suggestions()`、`_get_default_config()` 的动态返回边界收窄。
  - `get_error_summary()` 对 `statistics` 增加 `ErrorStatistics` 类型守卫，避免动态 payload 被误当统计对象使用。
  - 将本文件触达的 logger f-string 改为惰性格式化，不改变日志内容。
  - 新增 `tests/unit/zservices/data/test_error_status_handler_type_boundaries.py`，覆盖错误统计、修复建议、metadata 缺失错误行和摘要返回。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/error_status_handler.py tests/unit/zservices/data/test_error_status_handler_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/error_status_handler.py tests/unit/zservices/data/test_error_status_handler_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_error_status_handler_type_boundaries.py tests/tools/test_quality_governance_gate.py --no-cov` passed，13 passed。
- 影响面确认
  - 当前检索未发现正式业务消费者直接调用 `ErrorStatusHandler`；本批保护的是诊断服务自身边界。
  - 测试只使用临时 metadata root 和 stub，不触发真实下载、真实 metadata 写盘、MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `error_status_handler.py` 显式 `dict[str, Any]` / `Any` 粗略计数：7 -> 0。
- 未治理项及原因
  - `data_download_web_service.py`、`unified_data_status_service.py`、`download_status_manager.py` 仍是 `zservices/data` 热点，但它们涉及 UI/status/readout 和下载状态消费，后续应继续 no-write 评估消费者后小步治理。

### `core/metadata_manager.py` metadata JSON payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 metadata root、atomic save、storage_mode 纠偏、索引字段、统计口径或 UnifiedDownloadCore / data_download_web_service 消费语义的前提下，收窄 metadata JSON payload。
- 治理内容
  - 新增 `JsonDict`、`_json_dict()`、`_int_value()`、`_float_value()`，将 `MetadataEntry` / `MetadataPayload` 从 `dict[str, Any]` 收窄为 JSON-like `dict[str, object]`。
  - 将 `get_statistics()`、`update_metadata(**kwargs)`、`_create_empty_metadata()`、`_ensure_metadata_index_shape()` 的动态边界收窄。
  - 在 `get_file_count()`、`get_latest_data_date()`、`_update_statistics()` 中补显式 dict / numeric 收窄，避免直接把 JSON object 当成 dict/list/int 使用。
  - 新增 `tests/unit/zservices/data/test_metadata_manager_type_boundaries.py`，直接覆盖 statistics payload 字符串 key 归一、`total_files` 数字收窄和 `_update_statistics()` 数值聚合。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/core/metadata_manager.py tests/unit/zservices/data/test_metadata_manager_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/core/metadata_manager.py tests/unit/zservices/data/test_metadata_manager_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_metadata_manager_type_boundaries.py tests/zservices/data/test_unified_download_core_index_minute_30m.py tests/zservices/data/test_unified_download_core_dual_storage_date_normalization.py tests/zservices/data/test_data_download_web_service_symbol_universe_contract.py tests/tools/test_quality_governance_gate.py --no-cov` passed，40 passed。
- 影响面确认
  - 不改变 `.meta.json` 文件路径、save/load 逻辑、storage mode SSOT、macro yearly 特判、索引字段名或统计字段名。
  - 测试只使用临时 metadata root，不触发真实下载、正式 metadata 文件写入、MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `core/metadata_manager.py` 显式 `dict[str, Any]` / `Any` 粗略计数：7 -> 0。
- 未治理项及原因
  - `gap_analysis/mixins/api_mixin.py` 仍有迁移期宽泛 TYPE_CHECKING 和抽样外推 payload；该文件连接 gap analysis public API，后续需要单独整理导入、协议和抽样结果测试，不应混入 metadata 写盘治理。

### `unified_symbol_service.py` symbol service 状态与 ST 过滤边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 StockPoolManager / UniverseResolver 获取入口、股票符号规范化、ST 过滤规则、`name=` 兼容入口或正式调度消费语义的前提下，收窄 symbol service 的状态/健康 payload 和 stock pool 输入边界。
- 治理内容
  - 新增 `JsonDict`，将 `config`、`get_service_status()`、`health_check()` 从 `dict[str, Any]` 收窄到 JSON-like payload。
  - 将 `config_manager` 和初始化 hook 动态参数从 `Any` 收窄为 `object`，移除无限 `**kwargs` 参数袋，同时保留 `name`/`manager_name` 兼容入口。
  - 将 `_is_st_stock()`、`_filter_st_stocks()` 的 `stock_pool` 从 `Any` 收窄为 `pd.DataFrame`。
  - 新增 `tests/unit/zservices/data/test_unified_symbol_service_type_boundaries.py`，覆盖 `name` 兼容入口、status/health payload shape 和 DataFrame ST 过滤边界。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/unified_symbol_service.py tests/unit/zservices/data/test_unified_symbol_service_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/unified_symbol_service.py tests/unit/zservices/data/test_unified_symbol_service_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_unified_symbol_service_type_boundaries.py tests/zservices/data/test_unified_symbol_service.py tests/contracts/test_symbol_service_contracts.py tests/tools/test_quality_governance_gate.py --no-cov` passed，36 passed。
- 影响面确认
  - 不改变 `get_stock_symbols()`、`get_index_symbols()`、`get_all_symbols()` 返回的 `SymbolResult` 字段，不改变错误时不返回占位符股票的 fail-closed 语义。
  - 测试使用 mock/fake DataFrame，不触发真实下载、真实股票池刷新、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `unified_symbol_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：7 -> 0。
- 未治理项及原因
  - `gap_analysis/mixins/api_mixin.py`、`core/gap_detector.py`、`core/unified_download_core.py` 仍有少量边界债；其中 `api_mixin.py` 还含大量迁移期未用导入，建议单独治理并覆盖抽样外推结果。

### `core/gap_detector.py` 缺口行与 metadata index 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 symbol-based 缺口检测、GateDecision 判定、交易日粗估、metadata index 复用或下载建议文案的前提下，收窄缺口行 JSON 输出和 metadata index 输入边界。
- 治理内容
  - 清理未使用的 `timedelta` / `Optional` 迁移残留导入，替换旧 `typing.List`。
  - 新增 `JsonDict`，将 `DataGap.to_dict()` 从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 复用 `MetadataIndex`，将 `_detect_symbol_based_gaps()` / `_detect_gaps_for_symbol()` 的 metadata index 从 `dict[str, dict[str, Any]]` 收窄。
  - 在比较 metadata 日期前显式转成字符串，保持缺失/非法值走“元数据不完整”分支。
  - 新增 `tests/unit/zservices/data/test_gap_detector_type_boundaries.py`，覆盖 `DataGap.to_dict()` 输出和非字符串 metadata 日期的边界。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/core/gap_detector.py tests/unit/zservices/data/test_gap_detector_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/core/gap_detector.py tests/unit/zservices/data/test_gap_detector_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_gap_detector_type_boundaries.py tests/unit/zservices/data/test_gap_detector_metadata_index.py tests/simple_architecture_test.py tests/tools/test_quality_governance_gate.py --no-cov` passed，15 passed。
- 影响面确认
  - 不改变 `detect_gaps()`、`_count_trading_days()`、`_estimate_volume()`、`_estimate_time()`、`_make_gate_decision()` 的算法和返回字段。
  - 测试使用 stub metadata manager，不触发真实下载、真实 metadata 写盘、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `core/gap_detector.py` 显式 `dict[str, Any]` / `Any` 粗略计数：4 -> 0。
- 未治理项及原因
  - `gap_analysis/mixins/api_mixin.py` 仍是下一个小热点，但它连接 public gap analysis API、缓存、抽样外推和较多 TYPE_CHECKING 协议，应单独治理并覆盖抽样结果 shape。

### `gap_analysis/mixins/api_mixin.py` public API 与抽样结果类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 gap analysis public API、缓存读取/写入、目标标的解析、缺口检测、门控、诊断或抽样外推算法的前提下，收窄 api mixin 的内部协议和 coverage/sampling payload 类型边界。
- 治理内容
  - 清理原大文件迁移残留的未使用导入，保留 api mixin 实际依赖。
  - 将 TYPE_CHECKING 内部 mixin 协议从 `*args/**kwargs -> Any` 收窄为现有真实方法契约，包括缓存、目标标的解析、日期范围、缺口检测、下载估算、门控、诊断和 baseline 类型映射。
  - 将 `_convert_accurate_coverage_to_legacy_format()` 入参从 `Any` 收窄为 `object`，返回值收窄为已有 `JsonDict`，并将 `covered_ranges` 收窄为 `list[JsonDict]`。
  - 将 `_parse_actual_coverage_dates()` 输入从 `dict[str, Any]` 收窄为 `JsonDict`，对 `covered_ranges` / `coverage_ranges` 增加 list/tuple 与 dict 行守卫，坏行直接忽略。
  - 将 `analyze_gaps_with_sampling()` 返回值收窄为 `JsonDict`，保留 `sample_result` 中包含 `GapAnalysisResult` 对象的既有行为。
  - 新增 `tests/unit/zservices/data/test_gap_analysis_api_mixin_type_boundaries.py`，覆盖 coverage contract/legacy range 转换、坏 coverage 行忽略、抽样无可确认缺口时的 none confidence 返回。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/gap_analysis/mixins/api_mixin.py tests/unit/zservices/data/test_gap_analysis_api_mixin_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/gap_analysis/mixins/api_mixin.py tests/unit/zservices/data/test_gap_analysis_api_mixin_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_gap_analysis_api_mixin_type_boundaries.py tests/zservices/services/test_coverage_field_consistency.py tests/zservices/services/test_gap_analysis_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed，50 passed。
- 影响面确认
  - 不改变 `analyze_gaps()` / `analyze_gaps_with_sampling()` 对外字段、抽样盐、外推公式、缓存 key、GateDecision 或 GapAnalysisResult 构造。
  - 测试使用 harness/stub，不触发真实下载、真实 metadata 写盘、MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `gap_analysis/mixins/api_mixin.py` 显式 `dict[str, Any]` / `Any` 粗略计数：15 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：188 -> 183。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3581 -> 3576。
- 未治理项及原因
  - `gap_analysis/mixins/init_config_mixin.py` / `detection_mixin.py` 仍有少量边界债，但分别涉及 service 初始化配置、baseline/metadata 缺口检测，应先单独 no-write 后治理。
  - `data_download_web_service.py`、`unified_data_status_service.py`、`download_status_manager.py`、`data_operation_service.py` 仍是 `zservices/data` 热点，涉及 UI/status/readout、真实下载或调度消费，下一批需要消费者和副作用边界复查后再小步治理。

### `gap_analysis/mixins/init_config_mixin.py` 初始化默认配置类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 GapAnalysisService 初始化流程、PathManager/MetadataManager/UniverseResolver/DataBaselineService/CacheManager 接线、gate 阈值、估算参数或默认配置字段的前提下，收窄初始化配置 payload。
- 治理内容
  - 清理原大文件迁移残留的未使用导入，避免误判该 mixin 仍依赖已下沉的检测/门控/结果模型符号。
  - 将 `__init__(config=...)` 和 `_get_default_config()` 从 `dict[str, Any]` 收窄为 gap analysis 领域已有 `JsonDict`。
  - 保留 data consistency/cache/metadata/meta_factory 等动态 manager 属性的 `Any | None`，原因是它们代表外部服务对象，不属于本批 JSON payload 边界；强行收窄容易引入假协议。
  - 新增 `tests/unit/zservices/data/test_gap_analysis_init_config_mixin_type_boundaries.py`，锁住默认配置的 cache、gate、estimation、diagnosis section。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/gap_analysis/mixins/init_config_mixin.py tests/unit/zservices/data/test_gap_analysis_init_config_mixin_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/gap_analysis/mixins/init_config_mixin.py tests/unit/zservices/data/test_gap_analysis_init_config_mixin_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_gap_analysis_init_config_mixin_type_boundaries.py tests/zservices/services/test_gap_analysis_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed，46 passed。
- 影响面确认
  - 不改变 `_initialize_impl()`、`_load_gate_config()`、`_load_estimation_params()`、`_ensure_dependency_health()`、`_get_trading_days()` 或 `_preload_metadata()` 的行为。
  - 测试不触发真实初始化、不连接 PathManager/MetadataManager/CacheManager，不触发真实下载、真实 metadata 写盘、MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `gap_analysis/mixins/init_config_mixin.py` 显式 `dict[str, Any]` 粗略计数：2 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：183 -> 181。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3576 -> 3574。
- 未治理项及原因
  - `gap_analysis/mixins/detection_mixin.py` 还剩 legacy 文件查找 helper 的 `dict[str, Any]`；该 helper 涉及旧 metadata shape 和路径解析，下一批应单独治理，不能混入初始化配置边界。
  - `data_download_web_service.py`、`unified_data_status_service.py`、`download_status_manager.py` 等仍是较大热点，触及 UI/status/readout 和下载状态消费，需要单独消费者复查。

### `gap_analysis/mixins/detection_mixin.py` legacy metadata helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 SSOT 优先读取、元数据不可用处理、交易日历 fail-fast、缺口合并、缺口优先级或路径提取规则的前提下，收窄 legacy metadata 文件查找 helper 的输入输出边界。
- 治理内容
  - 清理原大文件迁移残留的未使用导入，保留 detection mixin 实际依赖。
  - 将 `_get_symbol_files_legacy()` 的 metadata 输入和返回文件行从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为已有 `JsonDict` / `list[JsonDict]`。
  - 对 legacy `files` payload 增加 list/tuple 守卫，对单行增加 dict 与字符串 path 守卫；坏行忽略，不改变可识别路径的匹配规则。
  - 新增 `tests/unit/zservices/data/test_gap_analysis_detection_mixin_type_boundaries.py`，覆盖坏文件行过滤和非 list files payload。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/gap_analysis/mixins/detection_mixin.py tests/unit/zservices/data/test_gap_analysis_detection_mixin_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/gap_analysis/mixins/detection_mixin.py tests/unit/zservices/data/test_gap_analysis_detection_mixin_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_gap_analysis_detection_mixin_type_boundaries.py tests/unit/zservices/data/test_gap_analysis_ssot_priority.py tests/zservices/services/test_gap_analysis_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed，51 passed。
- 影响面确认
  - 不改变 `_detect_gaps()`、`_detect_symbol_gaps()`、`get_existing_dates()`、`get_expected_dates()`、`_merge_consecutive_dates()` 或 `_calculate_gap_priority()` 的算法。
  - 测试使用 legacy helper 输入和既有 SSOT priority 测试，不触发真实下载、真实 metadata 写盘、MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `gap_analysis/mixins/detection_mixin.py` 显式 `dict[str, Any]` / `Any` 粗略计数：4 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：181 -> 179。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3574 -> 3572。
- 未治理项及原因
  - gap analysis mixins 当前按显式 `dict[str, Any]` 口径已基本清理；后续不建议继续在该子包机械扫数字，应回到 `zservices/data` 全局 no-write。
  - `data_download_web_service.py`、`unified_data_status_service.py`、`download_status_manager.py`、`data_operation_service.py`、`data_type_specific_handler.py` 是后续真实热点，但涉及 UI/status/readout、真实下载、调度消费或数据类型校验，必须逐个专项评估。

### `download_facade.py` 门面格式化结果类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 DataDownloadFacade 简化入口、dry-run 行为、底层 UnifiedDataDownloadService 委托、返回字段或真实下载触发条件的前提下，收窄 facade readout payload 类型边界。
- 治理内容
  - 引入 core download_types 的 `DownloadResult`、`GapAnalysisResult`、`JsonDict`，将 `download_stock_data()`、`download_fund_data()`、`download_index_data()`、`download_technical_data()`、`analyze_data_gaps()`、`dry_run_analysis()` 以及三个 `_format_*()` helper 返回值从 `dict[str, Any]` 收窄为 `JsonDict`。
  - 将 `_format_download_result()` / `_format_dry_run_result()` / `_format_gap_result()` 的参数收窄为真实 core dataclass 契约。
  - 将向后兼容方法的 `**kwargs` 从任意 object 收窄到下游当前实际支持的 `str | None`，对齐 `UnifiedDataDownloadService.analyze_gaps(trace_id=...)`。
  - 将本文件触达的 logger f-string 改为惰性格式化，不改变日志文案。
  - 新增 `tests/unit/zservices/data/test_download_facade_type_boundaries.py`，直接用 core dataclass 覆盖 download/dry-run/gap 三种格式化结果 shape。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/download_facade.py tests/unit/zservices/data/test_download_facade_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/download_facade.py tests/unit/zservices/data/test_download_facade_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_download_facade_type_boundaries.py tests/contracts/test_data_download_facade_contract.py tests/unit/zservices/data/test_unified_download_service_extension_types.py tests/tools/test_quality_governance_gate.py --no-cov` passed，20 passed。
- 影响面确认
  - 不改变 facade 对 `service.analyze_gaps()`、`service.download_data()` 的调用顺序，不改变 `status`、`gaps`、`diagnosis`、`trace_id` 等 public 字段。
  - 测试只使用 dataclass / mock，不触发真实下载、真实 metadata 写盘、MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `download_facade.py` 显式 `dict[str, Any]` / `Any` 粗略计数：10 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：179 -> 170。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3572 -> 3563。
- 未治理项及原因
  - `data_download_web_service.py`、`unified_data_status_service.py`、`download_status_manager.py`、`data_operation_service.py`、`data_type_specific_handler.py` 仍是 `zservices/data` 主要热点；它们更贴近 UI/status/readout、真实下载、调度消费或数据类型校验，后续仍需按消费者与副作用边界逐个治理。

### `data_type_specific_handler.py` 数据类型校验与报告 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 stock/fund/index 专属校验规则、生命周期调整、优先级计算、gate 策略、处理估算或审计日志语义的前提下，收窄数据类型专属 handler 的输入和报告 payload 类型边界。
- 治理内容
  - 新增 `JsonDict` 与 `PriorityRules`，将 `EnhancedGapInfo.metadata` 从 `dict[str, Any]` 收窄为 JSON-like payload，将 `DataTypeConfig.priority_adjustment_rules` 收窄为数值 multiplier 规则。
  - 将 `add_metadata()` / `get_metadata()` 从 `Any` 收窄为 `object` 边界。
  - 将 stock/fund/index 的 `validate_data_specific()` 和内部校验 helper 输入从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`。
  - 将 `DataTypeSpecificHandler.validate_data_with_specific_rules()` 输入收窄为只读 Mapping，将 `generate_processing_report()` 返回值收窄为 `JsonDict`，并显式标注 `status_statistics` shape。
  - 新增 `tests/unit/zservices/data/test_data_type_specific_handler_type_boundaries.py`，覆盖 metadata JSON-like payload、processing report shape 和 audit 调用。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/data_type_specific_handler.py tests/unit/zservices/data/test_data_type_specific_handler_type_boundaries.py` passed。
  - Docker/app：`mypy zservices/data/data_type_specific_handler.py tests/unit/zservices/data/test_data_type_specific_handler_type_boundaries.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_data_type_specific_handler_type_boundaries.py tests/zservices/services/test_data_type_specific_handler.py tests/tools/test_quality_governance_gate.py --no-cov` passed，59 passed。
- 影响面确认
  - 不改变 `validate_data_specific()` 返回错误文案、不改变 `calculate_priority_score()` multiplier、不改变 `apply_gate_strategy()` 判定阈值、不改变 `generate_processing_report()` public 字段。
  - 测试只用本地 handler/dataclass 和 monkeypatch audit logger，不触发真实下载、真实 metadata 写盘、MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `data_type_specific_handler.py` 显式 `dict[str, Any]` / `Any` 粗略计数：22 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：170 -> 152。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3563 -> 3545。
- 未治理项及原因
  - `data_download_web_service.py`、`unified_data_status_service.py`、`download_status_manager.py`、`data_operation_service.py` 仍是高频热点，分别触及 UI/status/readout、真实下载编排或调度消费，后续必须按单文件消费者与副作用边界治理。

### `trad_data_snapshot_runtime.py` 快照状态 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 host/snapshot 对账、交易日历同步判断、快照刷新、目录清理、状态落盘、run receipt 或 scheduler hook 消费语义的前提下，收窄快照状态 JSON payload。
- 治理内容
  - 新增 `JsonDict` 与 `_json_dict()`，将 `_write_json()`、`_collect_trading_calendar_diag()`、`collect_unified_data_latest_dates()`、`build_snapshot_status()`、`_wipe_dir_contents()`、`refresh_unified_snapshot()`、`ensure_snapshot_ready()` 的 payload 边界从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 将 `_resolve_required_end_ymd()`、`_is_ready_for_end_ymd()`、`_is_trading_calendar_ready()`、`_is_trading_calendar_in_sync()` 的输入从动态 dict 收窄为 `JsonDict`。
  - 用 `_json_dict()` 替代链式 `(obj or {}).get(...)`，避免 JSON object 被直接当 dict 使用。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/trad_data_snapshot_runtime.py` passed。
  - Docker/app：`mypy zservices/data/trad_data_snapshot_runtime.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_trad_data_snapshot_runtime.py tests/unit/zservices/jobs/test_scheduler_snapshot_sync_hooks.py tests/zservices/jobs/test_scheduler_stock_price_daily_integrity.py tests/tools/test_quality_governance_gate.py --no-cov` passed，28 passed。
- 影响面确认
  - 不改变 `refresh_unified_snapshot()` 的复制命令、`_wipe_dir_contents()` 的清理行为、lock 等待、状态字段、receipt 字段或 scheduler metadata 消费字段。
  - 测试使用临时目录和 monkeypatch，不触发真实 `/app/trad_data/unified` 到 `/snapshot_unified` 的刷新，不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `trad_data_snapshot_runtime.py` 显式 `dict[str, Any]` / `Any` 粗略计数：13 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：152 -> 140。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3545 -> 3533。
- 未治理项及原因
  - 剩余热点继续集中在 `data_download_web_service.py`、`unified_data_status_service.py`、`download_status_manager.py`、`data_operation_service.py`、`trad_data_asset_index/index_service.py`、`stock_behavior_runtime.py`；其中 web/status/operation 更接近 UI、下载和调度，建议下一批继续先 no-write 消费者评估。

### `trad_data_asset_index/index_service.py` 可重建资产索引类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 trad_data 文件系统 SSOT、Mongo 可重建索引角色、dry-run、upsert、reconcile、query、summary 或 scheduler/UI/diagnostics 消费字段的前提下，收窄资产索引文档与 Mongo 协议类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `TradDataAssetIndexResult.to_dict()`、文档构建、单路径文档构建、upsert/rebuild/reconcile/query/summary 返回值从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 JSON-like payload。
  - 将 `_MongoCollection` 的 filter/replacement/projection 从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`，并将返回值收窄为 `object` / `Iterable[object]`。
  - 新增 `_json_dict()`，对 Mongo 返回行做字符串 key 归一和类型守卫，避免动态 row 直接参与排序/摘要。
  - 新增 `_MongoClientLike` / `_MongoDatabase` 最小协议，避免把具体 pymongo 类型扩散到业务函数。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/trad_data_asset_index/index_service.py` passed。
  - Docker/app：`mypy zservices/data/trad_data_asset_index/index_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_trad_data_asset_index_service.py tests/unit/test_query_trad_data_asset_index_cli.py tests/unit/test_rebuild_trad_data_asset_index_cli.py tests/unit/zservices/jobs/test_scheduler_lgbm_weekly_asset_index_reconcile.py tests/tools/test_quality_governance_gate.py --no-cov` passed，30 passed。
- 影响面确认
  - 不改变 `_id`、`schema_version`、`kind`、`path`、`relative_path`、`trade_date`、`symbol`、`source_of_truth`、`mongo_role`、`formal_consumer_changed` 等 public 字段。
  - 不改变 `replace_one()`、`find()`、`count_documents()` 调用语义，不触发真实 Mongo；测试使用 fake collection/临时文件。
  - 不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `trad_data_asset_index/index_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：24 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：140 -> 120。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3533 -> 3513。
- 未治理项及原因
  - `data_download_web_service.py`、`unified_data_status_service.py`、`download_status_manager.py`、`data_operation_service.py` 仍是主要热点；它们触及 UI/status/readout、真实下载编排或正式调度 metadata，后续仍需单文件 no-write 后小步治理。

### `stock_behavior_runtime.py` 股性派生层 manifest/report 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `stock_behavior` 特征列、计算公式、daily/manifest/last pointer 写盘路径、range ready/backfill 行为、LGBM/RL 消费语义或 asset index best-effort 刷新语义的前提下，收窄股性派生层的 manifest/report payload。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_refresh_stock_behavior_asset_index_best_effort()`、`_compute_symbol_behavior()`、`build_stock_behavior_frame_for_date()`、`refresh_stock_behavior_for_date()`、`load_stock_behavior_daily_frame()`、`ensure_stock_behavior_ready()`、`ensure_stock_behavior_range_ready()`、`backfill_stock_behavior_range()` 的返回 payload 从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 新增 `_json_dict()`、`_int_value()`、`_float_value()`，对 manifest 数字字段和 asset index refresh 结果做显式收窄。
  - 新增 `_Closable` 协议，只描述 Mongo client best-effort 分支所需的 `close()`，避免把具体 pymongo 类型扩散到股性运行时。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/stock_behavior_runtime.py` passed。
  - Docker/app：`mypy zservices/data/stock_behavior_runtime.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_stock_behavior_runtime.py tests/unit/zservices/data/test_trad_data_asset_index_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed，29 passed。
- 影响面确认
  - 不改变 `STOCK_BEHAVIOR_FEATURE_COLUMNS` / `STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS`，不改变公式、ready/stale 判定、写盘文件名或 last pointer 字段。
  - 测试使用临时数据目录和 fake asset index，不触发真实 Mongo，不改变正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `stock_behavior_runtime.py` 显式 `dict[str, Any]` / `Any` 粗略计数：11 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：120 -> 110。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3513 -> 3503。
- 未治理项及原因
  - 剩余热点主要在 `data_download_web_service.py`、`unified_data_status_service.py`、`download_status_manager.py`、`data_operation_service.py`、`data_operation_service_orchestration_mixin.py`；这些更接近 UI/status/readout、真实下载编排或调度 metadata，下一批仍需先 no-write。

### `download_status_manager.py` 下载状态 readout 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 SQLite schema、状态记录、purge、每日更新进度、RAW snapshot audit 覆盖判断、data web 或正式 scheduler handler 消费语义的前提下，收窄下载状态 readout payload。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 RAW audit status、effective status、download history、download summary、batch summary、recent batch summary、today status 的返回边界从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 JSON-like payload。
  - 将 `_as_dict()` 改为字符串 key 归一；新增 `_json_rows()`、`_int_value()`，避免动态 JSON/SQLite row 直接参与数值和分组逻辑。
  - 将 `_string_values()`、`_attach_effective_status()`、`get_download_history_window()`、`get_download_batch_summary()` 内部 row/bucket 类型收窄。
  - 保留 SQLite 参数、状态值、字段名和排序逻辑不变。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/download_status_manager.py` passed。
  - Docker/app：`mypy zservices/data/download_status_manager.py` passed。
  - Docker/app：`pytest -q tests/unit/test_download_status_manager_batch_summary.py tests/zservices/jobs/test_scheduler_stock_price_daily_integrity.py tests/unit/zservices/jobs/test_daily_workflow_stock_price_gap_repair_hook.py tests/unit/zservices/jobs/test_scheduler_snapshot_sync_hooks.py tests/tools/test_quality_governance_gate.py --no-cov` passed，30 passed。
- 影响面确认
  - 不改变 `download_history` / `daily_update_status` 表结构，不改变 `record_download_attempt()`、`start_daily_update()`、`update_daily_progress()`、`complete_daily_update()` 写入语义。
  - 不改变 `effective_data_status`、`raw_snapshot_coverage`、`db_status_overridden_by_raw_coverage`、`failed_types` 等 scheduler/data web 消费字段。
  - 测试使用临时 SQLite DB 与 monkeypatch，不触发真实下载、真实 metadata 写盘、MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `download_status_manager.py` 显式 `dict[str, Any]` / `Any` 粗略计数：16 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：110 -> 96。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3503 -> 3489。
- 未治理项及原因
  - 剩余热点主要在 `data_download_web_service.py`、`unified_data_status_service.py`、`data_operation_service.py`、`data_operation_service_orchestration_mixin.py`、`core/unified_download_core.py`；下一批建议优先治理 `unified_data_status_service.py` 的 dataclass/readout 边界，暂不直接碰真实下载编排。

### `unified_data_status_service.py` 状态读板类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变缺口分析调用、metadata SSOT 路径、状态等级判定、股票池停机判断或 UI/data web/data operation 消费字段的前提下，收窄统一数据状态服务的 readout payload。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `DataGapInfo.to_dict()`、`DataStatusInfo.to_dict()`、`GapBucketStats.to_dict()`、`GapAnalysisResult.to_dict()`、metadata summary、coverage validation、stock pool status、cache stats 返回边界从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 JSON-like payload。
  - 新增 `_json_dict()`、`_str_value()`、`_int_value()`，对 legacy gap 对象、`gap_days`/`missing_days`、metadata 和 cache 动态值做显式收窄。
  - 保留 `convert_gaps_to_ui_format()` 对 dict、`DataGapInfo`、legacy gap 对象的兼容行为，继续把旧 `gap_days` 规范到 `missing_days`。
  - 补充单测锁定 UI gap row 转换、`DataStatusInfo.to_dict()` 接受 UI row、bucket stats 处理字符串缺失天数。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/unified_data_status_service.py tests/unit/zservices/data/test_unified_data_status_service_index_minute_30m.py` passed。
  - Docker/app：`mypy zservices/data/unified_data_status_service.py tests/unit/zservices/data/test_unified_data_status_service_index_minute_30m.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/data/test_unified_data_status_service_index_minute_30m.py tests/tools/test_quality_governance_gate.py --no-cov` passed，19 passed。
- 影响面确认
  - 不改变 `get_metadata_status_summary()` 的 INDEX_MINUTE_30M facts-only 展示字段，不改变 import surface guard：仍只允许 data web / data operation / UI readout 消费。
  - 不改变 `analyze_data_status_and_gaps()` 对 GapAnalysisService 的调用参数、状态阈值、cache key 或审计 extra 字段。
  - 测试使用临时 metadata 目录和现有 guard，不触发真实下载、真实 MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `unified_data_status_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：21 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：96 -> 75。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3489 -> 3468。
- 未治理项及原因
  - 剩余热点主要在 `data_download_web_service.py`、`data_operation_service.py`、`data_operation_service_orchestration_mixin.py`、`core/unified_download_core.py`；其中 `data_download_web_service.py` 更接近真实下载编排，后续应先 no-write 消费者与副作用复查，再只治理稳定 readout/diagnostic payload。

### `data_operation_service.py` 数据操作外层 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 DataOperationService 初始化、全量加载、增量更新、统一下载委托、任务队列写入或治理 adapter 消费语义的前提下，收窄数据操作服务外层 JSON-like payload。
- 治理内容
  - 新增 `JsonDict`、`_json_dict()`、`_int_value()`，将配置、运行任务记录、数据状态、下载薄别名、任务状态、接口包装、参数校验、配置更新、健康检查和单例入口从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 用 `ServiceOrchestrator` 最小 `Protocol` 替代运行时 `Any`，仅描述本文件实际调用的 `stop()`。
  - 清理未使用的 `UnifiedDataManager` 与 Mongo 配置 import，并把 mixin import 放回顶层 import 区，避免 import surface 继续松散。
  - 对 `check_task_status()` 的任务和 counts 做字符串 key 归一，对 running/pending 计数做显式 int 收窄。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/data_operation_service.py` passed。
  - Docker/app：`mypy zservices/data/data_operation_service.py` passed。
  - Docker/app：`pytest -q tests/integration/test_data_operation_service_unified.py tests/zservices/governance/test_data_operation_service_adapter.py tests/unit/zservices/governance/test_data_operation_service_adapter_contract.py tests/tools/test_quality_governance_gate.py --no-cov` passed，22 passed。
- 影响面确认
  - 不改变 `trigger_full_load_async()` / `trigger_incremental_update_async()` 的 task_manager `add_task()` 参数、时间窗口计算、股票列表获取或返回布尔语义。
  - 不改变 `trigger_unified_download()` 的实际实现来源：仍由 `DataOperationServiceOrchestrationMixin` 提供；本批只收窄本文件薄别名和接口包装返回类型。
  - 测试使用 fake facade / fake adapter service，不触发真实下载、真实 MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `data_operation_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：16 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：75 -> 59。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3468 -> 3452。
- 未治理项及原因
  - 剩余热点主要在 `data_download_web_service.py`、`data_operation_service_orchestration_mixin.py`、`core/unified_download_core.py`；它们更靠近真实下载编排和 unified download core，后续必须先 no-write 拆分 readout/diagnostic 与动作路径。

### `data_operation_service_orchestration_mixin.py` 编排 mixin readout 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 DataOperationService 组合入口、统一下载触发、multi-type gap analysis 调用、审计历史查询字段或推荐文案触发条件的前提下，收窄编排 mixin 的 readout/diagnostic payload。
- 治理内容
  - 新增 `JsonDict` / `JsonRows` 与 `_json_dict()`，将 gap metadata 协议、multi-type summary、`trigger_unified_download()`、`orchestrate_multi_type_data_download()`、`orchestrate_unified_data_analysis_and_download()`、`get_operation_history()` 返回边界从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 JSON-like payload。
  - 将 `_generate_recommendations()` 与推荐输入收窄为 `Mapping[str, object]`，保留 GapAnalysisResult type guard，不改变 metadata_unavailable/high_gap/gate/volume/time 推荐规则。
  - 将 Mongo audit history 查询条件和日期过滤器收窄为 `JsonDict`，对返回 record 做字符串 key 归一，并显式处理 timestamp 的 `str` / `datetime` / `date` / 其他值。
  - 清理本文件未使用 import 和无占位 f-string，避免 mixin 继续携带旧拆分残留。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/data_operation_service_orchestration_mixin.py` passed。
  - Docker/app：`mypy zservices/data/data_operation_service.py zservices/data/data_operation_service_orchestration_mixin.py` passed。
  - Docker/app：`pytest -q tests/zservices/data/test_data_operation_service_orchestration_mixin_recommendations.py tests/integration/test_data_operation_service_unified.py tests/zservices/governance/test_data_operation_service_adapter.py tests/unit/zservices/governance/test_data_operation_service_adapter_contract.py tests/tools/test_quality_governance_gate.py --no-cov` passed，25 passed。
- 影响面确认
  - 不改变 mixin import surface guard：仍只允许 `DataOperationService` 内部组合，外部消费者应走 `DataOperationService`。
  - 不改变 `facade.download_stock_data()` / `download_fund_data()` / `download_index_data()` 调用参数，不改变 GapAnalysisService `analyze_gaps()` 调用参数、gate_counts 统计、summary 字段或 recommendation 文案条件。
  - 测试使用 fake facade、patched GapAnalysisResult 和 adapter fake service，不触发真实下载、真实 MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `data_operation_service_orchestration_mixin.py` 显式 `dict[str, Any]` / `Any` 粗略计数：11 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：59 -> 48。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3452 -> 3441。
- 未治理项及原因
  - 剩余热点主要在 `data_download_web_service.py` 与 `core/unified_download_core.py`；二者更接近真实下载动作和 unified download core，后续只建议先治理稳定 diagnostic/readout payload，不直接碰下载参数、写盘路径、latest/history/manifest 或调度消费语义。

### `core/unified_download_core.py` dual-storage/validation payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 unified download core 的下载参数、文件写入、metadata 更新、dual-storage 日期覆盖语义或配置兼容面的前提下，收窄少量稳定 JSON-like payload。
- 治理内容
  - 复用 `zservices.data.core.download_types.JsonDict/JsonRows`，将 `convert_date_snapshot_to_symbol_store()`、`convert_date_snapshots_to_symbol_store()` 返回边界从 `dict[str, Any]` 收窄为 `JsonDict`。
  - 新增 `_DualStorageSpec` TypedDict，表达 dual-storage spec 中的 path builder、symbol/date 字段、date value 转换、可选 `snapshot_date_col`、可选 `prepare_symbol_rows`、可选 `symbol_store_date_format`。
  - 将 validation framework issue 转换出来的 `validation_errors` 收窄为 `JsonRows`。
  - 新增 `_int_or_zero()`，对宏观年度写入统计 `record_count` 做显式数字收窄。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/core/unified_download_core.py` passed。
  - Docker/app：`mypy zservices/data/core/unified_download_core.py` passed。
  - Docker/app：`pytest -q tests/zservices/data/test_unified_download_core_dual_storage_date_normalization.py tests/unit/zservices/data/test_d_stage_registered_data_types_contracts.py tests/unit/zservices/data/test_core_download_types_type_boundaries.py tests/tools/test_quality_governance_gate.py --no-cov` passed，20 passed。
- 影响面确认
  - 不改变 `_get_snapshot_rel_path()`、symbol file path、date normalization、同日覆盖去重、metadata save、ValidationReport 字段或错误兜底行为。
  - 不改变 `download_data()`、真实 provider 下载、latest/history/manifest、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
  - `get_config_value(key, default) -> Any` 保留：这是 UnifiedManager 配置兼容面，不属于本批 JSON payload；强行清理容易影响动态配置读取。
- 当前效果
  - `core/unified_download_core.py` 显式 `dict[str, Any]` 粗略计数：4 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：48 -> 44。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3441 -> 3437。
- 未治理项及原因
  - `zservices/data` 当前显式 `dict[str, Any]` 只剩 `data_download_web_service.py`；该文件直接承载 data web、daily update、missing tail repair、asset index refresh 等动作入口，后续必须拆 readout/diagnostic 小批治理，不能一次性全文件硬改。

### `data_download_web_service.py` data web/status/repair payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 DataDownloadWebService 作为 data web 主入口、daily update、single-day/range download、missing tail repair、asset index refresh 或 scheduler hook 消费语义的前提下，收窄 data web 的 JSON-like payload。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`、`_json_dict()`、`_json_rows()`、`_int_value()`、`_float_value()`，将 status/readout/diagnostic/repair/history 等边界从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 JSON-like payload。
  - 将 `_build_focus_delay_alert()`、`get_today_status()`、`get_metadata_status_summary()`、`get_focus_data_alerts()`、`get_active_data_download_runtime_status()`、`get_download_history()`、`check_need_initial_download()` 等 UI/readout 返回口径收窄。
  - 将 `_refresh_trad_data_asset_index_for_trade_date()` client 收窄为最小 `_Closable` 协议，只表达 best-effort `close()` 行为。
  - 将 raw snapshot coverage / unified metadata consistency / required open-day repair 的 audit summary、per_type、attempted repairs、repair errors、warnings、ssot_write 改为局部 typed list/dict 承载，避免直接在动态 dict 字段上 append/index。
  - 保留所有下载动作调用参数、force 语义、post_process_symbol、alert 写入、SSOT 文件路径和 scheduler hook 字段不变。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/data/data_download_web_service.py` passed。
  - Docker/app：`mypy zservices/data/data_download_web_service.py` passed。
  - Docker/app：`pytest -q tests/zservices/data/test_data_download_web_service_symbol_universe_contract.py tests/zservices/data/test_data_download_web_service_failfast_contract.py tests/unit/zservices/data/test_required_open_day_gap_repair_recent.py tests/unit/zservices/data/test_stock_daily_gap_repair_recent.py tests/zservices/jobs/test_scheduler_stock_price_daily_integrity.py tests/unit/zservices/jobs/test_scheduler_snapshot_sync_hooks.py tests/tools/test_quality_governance_gate.py --no-cov` passed，53 passed。
- 影响面确认
  - 不改变 `download_single_day()`、`download_period_data()`、`download_initial_data()`、`trigger_daily_update()` 的正式返回字段、下载 data_types、force、日期范围、asset index refresh 或 metadata consistency best-effort 调用顺序。
  - 不改变 raw snapshot coverage audit、required open-day repair、stock daily recent repair 的 SSOT 写盘路径和 alert 事实字段。
  - 测试使用 fake facade、fake scheduler task、patched audit/core 路径，不触发真实下载、真实 MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `data_download_web_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：44 -> 0。
  - `zservices/data` 显式 `dict[str, Any]` 粗略计数：44 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3437 -> 3393。
- 未治理项及原因
  - `zservices/data` 仍有少量显式 `Any`，但不是本批 JSON payload：lazy import `__getattr__`、core `get_config_value()` 动态配置兼容面、data web helper callable seam、gap analysis mixin 外部 manager 协议等。继续治理需要单独判断真实协议，不应为了清零数字把动态插件/配置入口伪装成静态结构。

### `task_queue_manager.py` Mongo 任务 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 MongoDB 任务队列集合、索引、任务状态、DataOperationService 消费方式或 Mongo 配置解析优先级的前提下，收窄任务队列 JSON-like payload。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 Mongo 配置、任务 metadata、任务结果、pending/task/recent/running task 返回行从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 JSON-like payload。
  - 新增 `_MongoClientLike` / `_MongoDatabase` / `_MongoCollection` / `_MongoCursor` 最小协议，只描述本文件实际使用的 pymongo 方法，避免 `client/db/tasks: Any` 扩散。
  - 新增 `_json_dict()`、`_task_payload()`，对 Mongo 返回文档做字符串 key 归一，并统一把 `_id` 转成字符串。
  - 保留 `create_task()`、`update_task_status()`、`update_task_result()`、`cleanup_old_tasks()` 的 query/update 字段与状态值不变。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/jobs/task_queue_manager.py` passed。
  - Docker/app：`mypy zservices/jobs/task_queue_manager.py` passed。
  - Docker/app：`pytest -q tests/zservices/jobs/test_task_queue_manager_config.py tests/integration/test_data_operation_service_unified.py tests/zservices/governance/test_data_operation_service_adapter.py tests/unit/zservices/governance/test_data_operation_service_adapter_contract.py tests/tools/test_quality_governance_gate.py --no-cov` passed，26 passed。
- 影响面确认
  - 不改变 Mongo URI / DB 解析优先级，不改变 `download_tasks` collection，不改变任务状态集合 `pending/running/completed/failed`。
  - 不改变 DataOperationService 对 `add_task()`、`get_task_counts()`、`get_running_tasks()`、`update_task_status()` 的调用语义。
  - 测试使用 fake MongoClient / fake config，不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `task_queue_manager.py` 显式 `dict[str, Any]` / `Any` 粗略计数：8 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3393 -> 3385。
- 未治理项及原因
  - `zservices/jobs` 仍有 scheduler training / trader plan export 等热点，但它们靠近训练、计划导出或正式调度元数据；后续需按单模块 no-write 拆分，优先治理只读 report/diagnostic payload，不直接碰训练参数、计划产物、request/receipt 或 latest/history/manifest。

### `candidate_generation_config/index_service.py` 候选生成配置 registry 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 candidate generation registry 文件路径、bootstrap 默认值、current/challenger 字段或 per-trader merge 语义的前提下，收窄候选生成配置 JSON-like payload。
- 治理内容
  - 新增 `JsonDict` 与 `_json_dict()`，将 registry load/save、`CandidateGenerationConfigVersion.config`、`get_current()`、`get_challenger()`、`load_effective_candidate_generation_config()`、`resolve_candidate_generation_config_for_trader()` 从 `dict[str, Any]` 收窄为 `Mapping[str, object]` / `dict[str, object]`。
  - 对 registry JSON 读取和 per-trader default/trader override 做字符串 key 归一，避免动态 JSON 字段继续向外扩散为 `Any`。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/candidate_generation_config/index_service.py` passed。
  - Docker/app：`mypy zservices/trading/candidate_generation_config/index_service.py zservices/trading/candidate_generation_governance_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_candidate_generation_config_per_trader.py tests/zservices/trading/test_candidate_generation_governance_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed，16 passed。
- 影响面确认
  - 不改变 candidate generation config registry 的 env_tag 文件命名、默认 version id、current/challenger 初始化内容或配置合并顺序。
  - 不改变正式 scheduler stock selection 消费语义；本批未顺手治理 `scheduler_stock_selection.py`，其当时 mypy 问题后续已在 2026-07-08 metadata/top-k/readout 专项处理。
  - 测试只覆盖配置解析和治理服务契约，不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `candidate_generation_config/index_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：7 -> 0。
  - `zservices/trading/candidate_generation_config` 显式 `dict[str, Any]` 粗略计数：7 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3385 -> 3376。
- 未治理项及原因
  - `scheduler_stock_selection.py` 当时仍存在 LocalHistoryClassifierDiag 与 StyleFitShadowRefreshSummary 相关类型问题；后续已单独 no-write 梳理并在 2026-07-08 metadata/top-k/readout 专项中治理。

### `unified_data_download_job.py` 统一下载 job wrapper payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变每日数据更新入口、近 3 年窗口、缺口分析参数、核心下载调用、Mongo 状态字段或 metadata SSOT noop 审计语义的前提下，收窄统一下载 job 的外层 JSON-like payload。
- 治理内容
  - 新增 `JsonDict`、`_json_dict()`、`_int_value()`、`_float_value()` 和最小 `_GapResultLike` 协议，将 Mongo 状态更新、gap analysis 返回、download details、`execute_daily_data_update()` 返回边界从 `dict[str, Any]` 收窄。
  - 将 `analysis_result["summary"]` / `analysis_result["analysis_results"]` 的裸索引改为先做 JSON-like 收窄，再读取 `total_gaps` / `total_estimated_time_minutes` 等稳定字段。
  - 将 Mongo `update_task_status()` 从动态 `**payload` 改成强签名命名参数调用，避免 JSON payload 类型污染强契约函数。
  - 对非 dict 错误结果和非 gap result 对象增加跳过记录，不改变正常 gap result 下载路径。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/jobs/unified_data_download_job.py` passed。
  - Docker/app：`mypy zservices/jobs/unified_data_download_job.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/jobs/test_unified_data_download_job_contract.py tests/unit/zservices/test_training_jobs_direct_consumer_guard.py tests/tools/test_quality_governance_gate.py --no-cov` passed，12 passed。
- 影响面确认
  - 不改变 `DataOperationService.orchestrate_multi_type_data_download()` 调用参数，不改变 `UnifiedDataDownloadCore.download_data()` 的 data_type、symbols、date_range 参数。
  - 不改变 MongoDB 任务状态字段 `running/completed/failed`、progress、current_step、error。
  - 不改变 audit resource、event、download_details、metadata SSOT-only noop 说明。
  - 新增单测只模拟 no-gap 返回路径，不触发真实下载、真实 MongoDB、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `unified_data_download_job.py` 显式 `dict[str, Any]` / `Any` 粗略计数：4 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3376 -> 3372。
- 未治理项及原因
  - `zservices/jobs/data_update_scheduler/*`、training mixin、trader plan export、task request inbox 仍是 `dict[str, Any]` 热点，但多数贴近正式调度、训练、计划产物或 request/receipt 契约，后续必须按专项 no-write，优先找只读 report/diagnostic 或明确 JSON helper，不做机械清零。

### `offline_eval_history_source_policy.py` offline eval 历史来源策略 helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 official/test/replay/reset archive 历史来源分类规则、formal_like 过滤语义或下游 promotion/posterior 消费字段的前提下，收窄 offline eval history source policy 的只读 JSON-like 边界。
- 治理内容
  - 新增 `JsonDict` 与 `_json_dict()`，将 `get_offline_eval_plan_root()`、`classify_offline_eval_history_source()`、`summarize_offline_eval_history_sources()`、`filter_official_like_offline_eval_reports()` 的输入从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]` / `Sequence[Mapping[str, object]]`。
  - 将输出 summary、classification、ignored samples、official-like 过滤结果收敛为 `dict[str, object]` / `list[dict[str, object]]`，保留 `plan_root`、`source_lane`、`formal_like`、`reason`、counts 和 policy 字段。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/offline_eval_history_source_policy.py` passed。
  - Docker/app：`mypy zservices/trading/offline_eval_history_source_policy.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_promotion_evidence_service.py tests/unit/zservices/trading/test_position_sizing_posterior_stale_guard.py tests/tools/test_quality_governance_gate.py --no-cov` passed，53 passed。
- 影响面确认
  - 不改变 promotion evidence 对 official-like 历史报告的过滤，不改变 position sizing posterior 的 source policy 标记，不改变 RL Step D 诊断脚本的报告来源摘要。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `offline_eval_history_source_policy.py` 显式 `dict[str, Any]` / `Any` 粗略计数：6 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3372 -> 3366。
- 未治理项及原因
  - `promotion_evidence_service.py`、`position_sizing_posterior_service.py` 自身仍是高频热点，但它们包含正式晋级证据、posterior SSOT、历史选择和产物写入契约，后续要按文件内职责拆分专项，不能在来源策略 helper 批次中顺手清理。

### `candidate_generation_governance_service.py` 候选生成治理决策 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变候选生成治理的默认 HOLD、样本不足 fail-fast、force_promote 显式晋升、registry 路径或历史快照读取规则的前提下，收窄治理决策 metrics/evidence 的 JSON-like 边界。
- 治理内容
  - 新增 `JsonDict`、`_json_dict()`、`_float_or_none()`，将 `CandidateGenerationGovernanceDecision.metrics/evidence`、`to_dict()`、history payload、return eval payload、per-day metrics 从 `dict[str, Any]` 收窄到 `dict[str, object]`。
  - 对历史 JSON 和 `by_trader` 指标读取做字符串 key 归一；对 `avg_jaccard` 聚合改为显式 float 收窄后再计算。
  - 保留 `_evaluate_candidate_returns()` 的行情读取、drop 计数、top_k、horizon、p50/p90/avg_return/hit_rate 算法不变。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/candidate_generation_governance_service.py` passed。
  - Docker/app：`mypy zservices/trading/candidate_generation_governance_service.py` passed。
  - Docker/app：`pytest -q tests/zservices/trading/test_candidate_generation_governance_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed，13 passed。
- 影响面确认
  - 不改变 scheduler candidate generation governance thin wrapper 的调用入口，不改变 `HOLD / insufficient_samples / PROMOTE` 行为，不改变 registry current/challenger swap 条件。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `candidate_generation_governance_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：12 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3366 -> 3355。
- 未治理项及原因
  - 候选生成治理的 scheduler wrapper 仍有任务 metadata 动态字段，但属于正式调度任务状态写入面；后续需单独 no-write，不应混入治理服务决策 payload 批次。

### `market_env_behavior_gate.py` MarketEnv 正式行为 gate 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv 行为 gate 阈值、allowed/reason 规则、保守回退或 trading policy/trading plan 消费字段的前提下，收窄“市场环境证据是否允许影响正式交易行为”的接口边界。
- 治理内容
  - 新增 `JsonDict` 与 `_json_dict()`，将 `evaluate_market_env_behavior_gate()` / `is_market_env_behavior_allowed()` 输入从 `dict[str, Any] | None` 收窄为只读 `Mapping[str, object] | None`，输出收敛为 `dict[str, object]`。
  - 将 `axis_read` 从动态 `dict[str, Any]` 收窄为 JSON-like payload，并保留 `probability_axis_read`、`confidence`、`probability_top2_margin`、`min_confidence`、`min_probability_top2_margin` 等字段。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/market_env_behavior_gate.py` passed。
  - Docker/app：`mypy zservices/trading/market_env_behavior_gate.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_trading_plan_market_env_daily_facts.py tests/zservices/trading/test_trading_policy_service.py tests/unit/zservices/test_trading_plan_generation_reentry_governance.py tests/unit/zservices/test_trading_plan_generation_effective_limits.py tests/tools/test_quality_governance_gate.py --no-cov` passed。
- 影响面确认
  - 不改变 `MIN_BEHAVIOR_CONFIDENCE=0.65`、`MIN_BEHAVIOR_TOP2_MARGIN=0.10`、status 非 success 阻断、低置信/低 margin noop、字段缺失兼容 allow 的行为。
  - 不改变 TradingPolicy 的 `market_env_behavior_gate_conservative_default` 回退语义，也不改变 trading plan reentry/effective limits 对 gate 诊断字段的读取。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `market_env_behavior_gate.py` 显式 `dict[str, Any]` / `Any` 粗略计数：4 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3355 -> 3351。
- 未治理项及原因
  - `trading_policy_service.py` 与 trading plan generation 相关模块仍有大量动态 payload，但它们直接承载正式策略、计划生成、订单/仓位事实或风险限制；后续必须按更小专项拆读板/诊断边界，不做一轮大扫。

### `position_sizing_mode_governance_contract.py` Bayes/Kelly 仓位治理默认契约类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 Bayes/Kelly 仓位治理默认契约字段、阈值、周度节奏或消费者读取路径的前提下，收窄单一默认契约来源的返回类型。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `get_position_sizing_mode_governance_contract()` 从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 复用 `weekly_governance_review_service.py` 已有 `_safe_dict()` / `_safe_list()`，修正 contract 返回收窄后暴露的裸 `dict(...)` / `list(...)` 读取点。
  - 新增契约稳定性单测，固定 `mode_a/mode_b`、窗口数、节奏、`apply_mode`、`overwrite_plans` 和 UI notification source。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/position_sizing_mode_governance_contract.py zservices/preflight/weekly_governance_review_service.py tests/unit/zservices/trading/test_position_sizing_mode_governance_contract.py` passed。
  - Docker/app：`mypy zservices/trading/position_sizing_mode_governance_contract.py zservices/trading/position_sizing_mode_policy_service.py zservices/preflight/weekly_governance_review_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/trading/test_position_sizing_mode_governance_contract.py tests/tools/test_quality_governance_gate.py --no-cov` passed，10 passed。
- 影响面确认
  - 不改变 `kelly_cap_only` / `bayes_kelly` 模式、`min_valid_windows=8`、`max_age_days=21`、`max_windows=52`、`eval_horizon_trading_days=60`、`apply_mode=enforce`、`overwrite_plans=False`。
  - 不改变 `position_sizing_mode_policy_service.py` 或 `weekly_governance_review_service.py` 的业务判断、写盘路径、事实字段或 UI 通知 source。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `position_sizing_mode_governance_contract.py` 显式 `dict[str, Any]` / `Any` 粗略计数：1 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3351 -> 3350。
- 未治理项及原因
  - `position_sizing_mode_policy_service.py` 仍有动态 report payload，但它会生成可落盘 policy SSOT；后续需要单独 no-write 拆分输入 JSON、decision/evidence/report 边界，不与默认契约小批混改。

### `trader_universe_policy.py` CandidateGeneration trader universe policy 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 CandidateGeneration 的 trader_type 排序策略、权重、阈值过滤、万元别名、contextual zero-weight gate 或降级规则的前提下，收窄 policy config 输入边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `_apply_contextual_zero_weight_gates()` 和 `rank_universe_for_trader()` 的 `policy_config/cfg` 从 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`。
  - 对阈值过滤配置读取复用已有 `_safe_float()`，避免 JSON object 直接 `float()`；非法阈值继续按旧语义跳过。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/trader_universe_policy.py` passed。
  - Docker/app：`mypy zservices/trading/trader_universe_policy.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_trader_universe_policy_thresholds.py tests/tools/test_quality_governance_gate.py --no-cov` passed，19 passed。
- 影响面确认
  - 不改变 stable/trend/opportunistic/explorer 的打分公式、默认权重、阈值字段、排序字段或缺字段降级结果。
  - 不改变 CandidateGeneration 对 `rank_universe_for_trader()` 的调用方式；本批只收窄配置读取类型。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `trader_universe_policy.py` 显式 `dict[str, Any]` / `Any` 粗略计数：2 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3350 -> 3348。
- 未治理项及原因
  - `candidate_generation_service.py` 仍有少量动态配置与诊断 payload，但它是 Layer-1 候选生成服务入口；后续可单独 no-write 评估，不应混入 trader universe policy 小批。

### `universe_resolver.py` 全市场标的解析 metadata 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 UniverseResolver 的股票池读取、指数常量、资产返回顺序、交易所别名或生命周期裁剪逻辑的前提下，收窄 AssetInfo metadata 与 stock pool provider 协议边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `AssetInfo.metadata` 从 `dict[str, Any] | None` 收窄为 JSON-like payload。
  - 新增最小 `_StockPoolFrameLike` / `_StockRowLike` 协议，只表达本文件实际使用的 `empty`、`iterrows()`、`row.get()`、`key in row`，移除 provider 返回 `Any`。
  - 对 stock pool 行里的 `symbol/name/list_date/delist_date` 做显式字符串归一，避免动态行对象直接参与 `endswith()` 或传入 dataclass。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/universe_resolver.py` passed。
  - Docker/app：`mypy zservices/trading/universe_resolver.py` passed。
  - Docker/app：`pytest -q tests/zservices/handlers/test_universe_resolver.py tests/zservices/services/test_universe_resolver.py tests/contracts/test_data_migration_contract.py tests/tools/test_quality_governance_gate.py --no-cov` passed，43 passed。
- 影响面确认
  - 不改变 `MAJOR_INDICES` 常量、`get_all_stocks()` 的 stock pool 调用优先级、`get_major_indices()` 输出、`get_symbols_by_type()`、`get_stocks_by_exchange()` 或 `clip_time_window_by_asset_lifecycle()` 行为。
  - 不改变 unified symbol service、gap analysis mapping 或 UI/data diagnostics 的调用入口。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `universe_resolver.py` 显式 `dict[str, Any]` / `Any` 粗略计数：4 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3348 -> 3347。
- 未治理项及原因
  - `unified_symbol_service.py` 当前已无显式 `dict[str, Any]`；gap analysis 相关消费者如需继续收窄，应按数据映射/缺口分析专项单独 no-write。

### `signal_generation_service.py` signals export JSON 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 canonical signals 入口、等权 long-only baseline、TradingPlan signals 导出列或 scheduler 落盘消费语义的前提下，收窄 plan JSON 读取边界。
- 治理内容
  - 新增 `JsonDict`、`_json_dict()`、`_float_value()`，将 `export_signals_dataframe_from_trading_plan()` 的 `full_plan` 输入从 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`，将导出 rows 从 `list[dict[str, Any]]` 收窄为 `list[JsonDict]`。
  - 对 plan file JSON 读取后先做字符串 key 归一，再委托导出；对 `target_position/signal_strength/confidence` 继续按坏值 0.0 的旧语义显式收窄。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/signal_generation_service.py` passed。
  - Docker/app：`mypy zservices/trading/signal_generation_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_signal_generation_service_export.py tests/tools/test_quality_governance_gate.py --no-cov` passed，11 passed。
- 影响面确认
  - 不改变 `generate_signals_dataframe()` 的 selected_symbols 去重、position_size 计算、输出列或异常条件。
  - 不改变 TradingPlan signals 导出的 `position_size/signal_strength/confidence` clamp 规则、解释字段、seat/source/supporting trader 字段或空 DataFrame 列集合。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `signal_generation_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：3 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3347 -> 3345。
- 未治理项及原因
  - scheduler selection mixin 仍有 signals/plan export 动态 payload，但它属于正式调度编排；后续需单独 no-write，不能混入 canonical signals service 小批。

### `candidate_generation_service.py` Layer-1 候选生成配置/诊断类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 CandidateGeneration 的 universe 过滤、排序、per-trader policy 调用、TopN 限制或 snapshot 写盘语义的前提下，收窄候选生成入口配置与诊断 payload。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `generate_candidates_by_trader(config=...)` 从 `dict[str, Any] | None` 收窄为只读 `Mapping[str, object] | None`。
  - 将 `_RankUniverseForTraderFn.policy_config` 同步收窄为 `Mapping[str, object] | None`，对齐 `trader_universe_policy.py` 的治理后签名。
  - 将 `per_trader_diagnostics` 从 `dict[str, Any]` 收敛为 JSON-like payload。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/candidate_generation_service.py` passed。
  - Docker/app：`mypy zservices/trading/candidate_generation_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_candidate_generation_config_per_trader.py tests/tools/test_quality_governance_gate.py --no-cov` passed，12 passed。
- 影响面确认
  - 不改变 `request.universe_symbols` 交集过滤、`score_field` fallback、`rank_universe_for_trader()` 调用、`candidate_symbols_by_trader`、`candidate_scores_by_trader` 或 diagnostics 字段名。
  - 不改变 scheduler stock selection 对 candidate generation 的调用入口和 snapshot 写盘接口。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `candidate_generation_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：3 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3345 -> 3342。
- 未治理项及原因
  - `share/contracts/candidate_generation_contracts.py` 仍有 `Any`，但它是跨模块契约文件；后续若治理，需要单独检查 request/result dict 兼容面和所有消费者，不混入 zservices service 小批。

### `trading_policy_chain_evidence_service.py` TradingPolicy facts-only 链路证据类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 offline_eval / policy_tuning / paper_auto_evolution / paper_active policy 链路证据读取、consistency 判定或 facts-only 写盘路径的前提下，收窄 TradingPolicy chain evidence report 的 JSON-like 边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `_safe_read_json_dict()`、`_safe_write_json()`、`generate_trading_policy_chain_evidence_report()` 从 `dict[str, Any]` 收窄为 JSON-like payload / `Mapping[str, object]`。
  - 对 `best`、`best.candidate`、`manual_ack.acked_items` 做显式类型收窄，保留缺失或类型不符时输出 `None` / `0` 的旧语义。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/trading_policy_chain_evidence_service.py` passed。
  - Docker/app：`mypy zservices/trading/trading_policy_chain_evidence_service.py` passed。
  - Docker/app：`pytest -q tests/zservices/trading/test_trading_policy_chain_evidence_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed，11 passed。
- 影响面确认
  - 不改变 `OUT_LAST`、`OUT_HIST_DIR`、offline/policy/evolution/active/ack 输入路径、sha256 计算、history 文件命名或 `facts_only=True` 语义。
  - 不改变 scheduler trading plan offline eval mixin 的 best-effort 调用入口；本服务仍只生成治理/排障证据，不修改交易、训练、订单、仓位或资金状态。
- 当前效果
  - `trading_policy_chain_evidence_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：4 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3342 -> 3338。
- 未治理项及原因
  - `trading_policy_tuning_batch_service.py` 与 `paper_auto_evolution_service.py` 仍有动态 payload，但它们会生成或消费治理/演化 SSOT；后续需要单独 no-write，不能混入只读 chain evidence 报告批次。

### `trade_gate_service.py` TradeGate 决策事实类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `gate_v0` facts-only、`gate_v1_preview` recommendation 或 `gate_v1_enforce` block 条件的前提下，收窄 TradeGate 决策事实输出的 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `TradeGateDecision.evidence`、`to_dict()`、`TradeGateService.decide()` 返回值从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 将 `signals_summary` / `plan_summary` 输入从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`，运行时保留旧版 dict 校验，写入 evidence 前统一做字符串 key 归一。
  - 新增 `_int_value()`，显式处理 `risk_blocked_count` 的缺失/空值按 0、不可转换值抛错的旧语义。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/trade_gate_service.py` passed。
  - Docker/app：`mypy zservices/trading/trade_gate_service.py` passed。
  - Docker/app：`pytest -q tests/zservices/trading/test_trade_gate_service.py tests/tools/test_quality_governance_gate.py --no-cov` passed，13 passed。
- 影响面确认
  - 不改变 `as_of_date`、`trader_type`、`selected_symbols` 的必填校验，不改变 evidence 字段名、recommendation 字段名、preview 只建议不阻断的语义，或 enforce 显式阻断规则。
  - 本服务文件头已明确只输出可回放门禁决策事实，不直接改变生产交易行为；本批不触发正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `trade_gate_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：6 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3338 -> 3332。
- 未治理项及原因
  - `trade_gate_offline_compare_service.py` 仍需单独 no-write 评估；它涉及 offline compare 报告和历史回放口径，不能混入 TradeGate 决策事实服务小批。

### `trading_policy_tuning_batch_service.py` TradingPolicy tuning batch facts-only 报告类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 TradingPolicy 调参网格、窗口循环、resume/continue-on-error、SSOT 写盘路径或 scheduler handler 消费语义的前提下，收窄 facts-only batch/one report 的 JSON-like 边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows` 与 `_json_dict()`，将 JSON 读写 helper、`_dict_or_empty()`、`_dict_list_or_empty()`、`_pick_baseline()`、`_extract_candidate_metrics()` 和 `generate_trading_policy_tuning_batch_report()` 返回值从 `dict[str, Any]` 收窄为 JSON-like payload / 只读 `Mapping`。
  - 将 `_try_float()` 的动态 `hasattr()` 数值协议改为 `SupportsFloat` / `SupportsIndex` 显式收窄，保留空值返回 `None`、不可转换值返回 `None` 的旧语义。
  - 将 batch `items`、单窗口 `one`、最终 `batch` 明确标注为 JSON-like payload，不改变字段名、summary 指标或 stdout 摘要。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/trading_policy_tuning_batch_service.py` passed。
  - Docker/app：`mypy zservices/trading/trading_policy_tuning_batch_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_trading_policy_tuning_batch_service.py tests/tools/test_trading_policy_tuning_batch_service.py tests/unit/zservices/jobs/test_scheduler_trading_policy_tuning_batch_task.py tests/tools/test_quality_governance_gate.py --no-cov` passed，13 passed。
- 影响面确认
  - 不改变 `TradingPolicyTuningConfig` 构造、`generate_trading_policy_tuning_report(write=False)` 调用、baseline `(0,1,0)` 识别、best-vs-baseline delta 计算、history/last/one_history 写盘路径或 CLI 参数。
  - 不改变 scheduler `TRADING_POLICY_TUNING_BATCH` handler 的 metadata 消费字段；本批仍是 facts-only 证据汇总，不写 paper_active，不修改生产参数、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `trading_policy_tuning_batch_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：8 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3332 -> 3324。
- 后续状态
  - `market_env_trader_weight_calibration_service.py` 已在后续删除；MarketEnv->Trader policy 不再生产、不再作为当前证据输入。

### `market_env_trader_weight_calibration_service.py` MarketEnv->Trader 权重 policy SSOT 类型边界专项（历史记录，后续已删除；2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv->Trader 权重 policy 的质量契约、样本统计、multipliers 算法、history/last 写盘路径、retention 或历史兼容消费口径的前提下，收窄 policy producer 的 JSON-like 类型边界；正式 Team Gate 默认不再消费该 policy 改权重。
- 后续状态
  - producer 已删除；本节仅作为历史治理记录，不再代表当前活代码。
- 治理内容
  - 新增 `JsonDict = dict[str, object]` 与 `_json_dict()`，将 `_safe_write_json()`、`_load_json()`、`_safe_dict()`、`_get_market_env_key_for_date()`、`generate_market_env_trader_weight_policy_report()` 返回值从 `dict[str, Any]` 收窄为 JSON-like payload / 只读 `Mapping`。
  - 将 `env_evidence_by_window_end`、`policy_by_env`、`out`、`quality`、`policy`、`artifacts` 显式收窄，避免直接对 `object` 链式索引或继续依赖 `cast(dict[str, Any])`。
  - 对对应单测去掉 `cast(dict[str, Any])`，改为 `isinstance(dict)` 断言后读取 multipliers，测试口径不再传播动态 `Any`。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/market_env_trader_weight_calibration_service.py tests/unit/zservices/test_market_env_trader_weight_policy_report.py` passed。
  - Docker/app：`mypy zservices/trading/market_env_trader_weight_calibration_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_market_env_trader_weight_policy_report.py tests/tools/test_weekly_offline_eval_refresh_derived.py tests/services/test_weekly_governance_review_service.py tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py tests/tools/test_quality_governance_gate.py --no-cov` passed，23 passed。
- 影响面确认
  - 不改变 `quality.producer_contract=market_env_trader_weight_policy_quality_v1`、`source_type=governed_safe_offline_eval_history`、`sample_count_*`、`all_expected_traders_have_samples`、`no_future_data_policy`、`noop_meaning` 或 `policy.by_environment` 字段。
  - 不改变 `try_get_market_env_evidence()` 调用、`window_end_latest`、`market_env_latest`、trader/horizon 默认集合、candidate-vs-equal-weight delta 算法、confidence 与 multiplier 计算。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物；policy 仅保留显式研究消费，正式 Team Gate 默认 no-op。
- 当前效果
  - `market_env_trader_weight_calibration_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：9 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3324 -> 3315。
- 未治理项及原因
  - `stock_selection_service.py` 后续已按单独 no-write 小批治理 wrapper 内部边界；`share/contracts/stock_selection_contracts.py` 仍是正式跨模块契约，未在本批联动迁移。

### `lgbm_ranker_runtime_adapters.py` LGBM 运行时事实服务适配器类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 LGBMRanker 特征构造、style-fit shadow 读取、MarketEnv daily facts 读取、stock behavior/structure intent 事实来源、正式选股排序或 `stock_selection_service.py` 注入时机的前提下，收窄 zservices 适配器壳的 JSON-like 返回边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `_safe_dict()`、`ZServicesStyleFitShadowAdapter.load_current()/predict()/predict_from_ohlcv()`、sector summary row、MarketEnv daily facts、stock behavior row、structure intent row 从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 对底层 TypedDict / dict 返回统一经 `_safe_dict()` 字符串 key 归一；对 `shadow_models` 入参收窄为只读 `Mapping[str, object]`。
  - 本批不迁移 `strategies/stock_selector_lgbm_ranker.py` 的跨层 Protocol；策略层仍保留原兼容口径，避免把小批适配器治理扩大成正式策略契约迁移。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/lgbm_ranker_runtime_adapters.py` passed。
  - Docker/app：`mypy zservices/trading/lgbm_ranker_runtime_adapters.py` passed。
  - Docker/app：`pytest -q tests/zservices/trading/test_stock_selection_tradability_filter.py tests/strategies/test_stock_selector_lgbm_ranker.py tests/tools/test_quality_governance_gate.py --no-cov` passed，37 passed。
- 影响面确认
  - 不改变 `create_zservices_lgbm_ranker_runtime_adapters()` 返回结构，不改变 `run_stock_selection()` 在 selector 缺少 adapter 时安装 zservices adapter 的行为。
  - 不改变 supervised style-fit score 字段、sector feature provider 调用、MarketEnv daily facts 参数、stock behavior provider 调用或 structure intent OHLCV 计算。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `lgbm_ranker_runtime_adapters.py` 显式 `dict[str, Any]` / `Any` 粗略计数：10 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3315 -> 3305。
- 未治理项及原因
  - `strategies/stock_selector_lgbm_ranker.py` 仍有策略层 Protocol 的 `dict[str, Any]`，它是跨层正式策略契约；后续若治理，需要单独设计 strategies/zservices 双侧迁移，不混入 zservices adapter 壳治理。

### `stock_selection_service.py` Layer-2 选股 wrapper diagnostics/readout 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变正式 selector 调用、LGBM adapter 注入、market snapshot 归一、tradability 判定、`StockSelectionRequest/Result` 契约对象或 scheduler/训练消费者语义的前提下，收窄 zservices wrapper 内部 diagnostics/readout JSON-like 边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]` 与 `_json_dict()`，将 `build_stock_selection_request()` 的 `market_context/symbol_config` 输入从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`。
  - 将 selector `get_last_selection_payload()` 协议、`diagnostics`、fallback `selection_history` payload、market snapshot rows、`filter_universe_tradable_as_of_snapshot()` 返回 diag 从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 本批不迁移 `share/contracts/stock_selection_contracts.py`；该文件是 Layer-2 正式输入/输出契约，后续若治理需要单独检查 scheduler、训练、回放消费者。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/stock_selection_service.py` passed。
  - Docker/app：`mypy zservices/trading/stock_selection_service.py` passed。
  - Docker/app：`pytest -q tests/zservices/trading/test_stock_selection_tradability_filter.py tests/unit/strategies/test_stock_selector_explorer.py tests/tools/test_quality_governance_gate.py --no-cov` passed，20 passed。
- 影响面确认
  - 不改变 `set_stock_pool()`、`set_as_of_date()`、`select_stocks()` 调用，不改变缺少 LGBM adapter 时安装 zservices adapter 的行为。
  - 不改变 selected symbols、score 映射、`used_moe` 兼容读取、market snapshot `bar_date` 补充、缺列 skip、limit-up/limit-down/stale bar/missing bar 判定。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `stock_selection_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：8 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3305 -> 3297。
- 未治理项及原因
  - `share/contracts/stock_selection_contracts.py` 与 `strategies/stock_selector_lgbm_ranker.py` 仍有正式契约 / 策略层 Protocol 动态类型；后续必须按跨层契约专项迁移，不能混入 zservices wrapper 内部治理。

### `trading_plan_offline_evaluation_service_policy_tuning_support.py` policy tuning support 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 TradingPolicy tuning 默认网格、`avg_nav()` 计算、trading policy config SSOT 读取路径或 deterministic fallback 字段的前提下，收窄离线评估调参小工具的 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `avg_nav()` 输入从 `list[dict[str, Any]]` 收窄为只读 `Sequence[Mapping[str, object]]`。
  - 将 `try_load_trading_policy_config_ssot()` 的 `read_json_dict` 返回和函数返回值从 `dict[str, Any]` 收窄为 `Mapping[str, object] | None` / `JsonDict`。
  - 保留 fallback 配置中的 `schema_version`、`policy_version`、turnover 定义、risk level defaults 和 take profit ladder 字段不变。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_policy_tuning_support.py` passed。
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_policy_tuning_support.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_trading_policy_tuning_batch_service.py tests/tools/test_trading_policy_tuning_batch_service.py tests/tools/test_trading_policy_tuning_gate_preview.py tests/tools/test_quality_governance_gate.py --no-cov` passed，13 passed。
- 影响面确认
  - 不改变 `TradingPolicyTuningConfig` 默认参数、policy tuning candidate 搜索空间、收益/回撤/换手评价逻辑或主 offline evaluation service 的稳定入口。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `trading_plan_offline_evaluation_service_policy_tuning_support.py` 显式 `dict[str, Any]` / `Any` 粗略计数：3 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3297 -> 3294。
- 未治理项及原因
  - `trading_plan_offline_evaluation_service_report_generators.py` 与主 offline evaluation service 仍有大量动态 payload，但它们承载正式离线评估报告与 trading plan 对照，后续必须按 report generator 子边界单独 no-write。

### `trading_plan_backfill_service.py` missing-only 计划补缺类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 trading plan backfill 只补缺、不覆盖既有历史计划、dry-run、calendar 扫描、snapshot 缺失跳过或正式计划生成调用参数的前提下，收窄两个 production-aligned replay wrapper 的 JSON-like 返回边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]` 与 `_json_dict()`，将 `build_historical_account_config_for_backfill_day()` 返回从 `dict[str, Any] | None` 收窄为 `JsonDict | None`。
  - 将 `build_plan_inputs_for_backfill_snapshot()` 返回从 `dict[str, Any]` 收窄为 `JsonDict`，并对底层 replay helper 返回做字符串 key 归一。
  - 不改 `backfill_missing_trader_plans()` 对已存在 plan 文件的跳过逻辑，也不恢复已废弃的 `rewrite_no_signals_reason` 重写能力。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/trading_plan_backfill_service.py` passed。
  - Docker/app：`mypy zservices/trading/trading_plan_backfill_service.py` passed。
  - Docker/app：`pytest -q tests/unit/zservices/test_trading_plan_backfill_service.py tests/unit/zservices/test_trading_replay_canonical_consumer_guard.py tests/tools/test_quality_governance_gate.py --no-cov` passed，14 passed。
- 影响面确认
  - 不改变 `plan_path_for()`、`snapshot_path_for()`、`DEFAULT_BACKFILL_TRADER_TYPES`、missing trader 识别、`generate_trading_plan_for_date()` 调用或 `prefer_governed_output=False`。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物；只改类型边界。
- 当前效果
  - `trading_plan_backfill_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：2 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3294 -> 3292。
- 未治理项及原因
  - `production_aligned_replay_service.py` 仍有大量动态 payload，且是 backfill/replay 上游事实构造入口；后续必须按 replay report 子边界单独 no-write，不应混入 missing-only backfill wrapper 小批。

### `trading_plan_generation_service_volatility_evidence.py` 本地波动率证据类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变本地 OHLCV 波动率计算、annualization 交易日估算、字段名、缺失/不足样本统计或 position sizing 消费语义的前提下，收窄正式计划生成链路里的 facts-only volatility evidence JSON 边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `_estimate_trading_days_per_year()` 的诊断返回和 `_compute_local_volatility_evidence()` 的输出从 `dict[str, Any]` 收窄为 JSON-like payload。
  - 将 `data_manager` 入参从 `Any | None` 收窄为 `object | None`；实际本地行情读取仍委托 canonical service 的 `try_load_local_ohlcv()`，不新增数据源。
  - 将 `annualization` 子字典拆成明确局部 `JsonDict` 后再写入 blocked 状态，避免 JSON object 后续继续以动态类型链式修改。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_volatility_evidence.py` passed。
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_volatility_evidence.py` passed。
  - Docker/app：volatility evidence 与 position sizing targeted pytest passed，覆盖 annualization 成功/缺失分支和仓位 sizing 消费路径。
- 影响面确认
  - 不改变 `annualized_volatility_by_symbol`、`daily_volatility_by_symbol`、`return_obs_by_symbol`、`missing_symbols`、`insufficient_symbols`、`covered_count` 等输出字段。
  - 不改变 `date_minus_days`、calendar service、local OHLCV 加载、`pct_change().std(ddof=0)`、`min_return_obs` 或 annualized volatility 算法。
  - 本批不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物；只改 facts-only helper 类型边界。
- 当前效果
  - `trading_plan_generation_service_volatility_evidence.py` 显式 `dict[str, Any]` / `Any` 粗略计数：4 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3292 -> 3288。
- 未治理项及原因
  - `trading_plan_generation_service_position_sizing.py` 仍有大量动态 payload，但它是正式仓位主入口，会在 enforce 模式改写 `target_position`；后续只能按 readout/helper 子边界单独 no-write，不能为了降数字触碰正式仓位行为。

### `trading_plan_generation_service_trader_evidence_snapshot.py` per-trader evidence snapshot 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 per-trader evidence snapshot 字段、seat_state 摘要、offline eval / promotion evidence 只读消费口径或正式计划生成行为的前提下，收窄 `trader_evidence` 快照 builder 的 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `_dict_or_empty()`、`_pick_keys()`、seat_state shrink helper、`_build_trader_evidence_snapshot()` 入参与返回值从 `dict[str, Any]` 收窄为 `Mapping[str, object]` / `Sequence[Mapping[str, object]]` / JSON-like payload。
  - 新增局部 `_int_value()`，对快照里的计数字段做显式 int 收窄，避免 JSON object 直接传入 `int()` 后继续依赖动态 `Any`。
  - 保留 `facts_only=True`、`version=v1`、`candidate_pool`、`signals.count`、`plan_summary`、`diagnostics`、`governance`、`seat_state_snapshot_summary`、`held_action_same_direction_assist` 等字段不变。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_evidence_snapshot.py` passed。
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_evidence_snapshot.py` passed。
  - Docker/app：trader evidence / extracted evidence / seat budget / runtime targeted pytest passed，62 passed。
  - Docker/app：`git diff --check` passed，仅有既有 CRLF warning。
- 影响面确认
  - 不改变 `extract_stock_selection_snapshot_path()`、`build_plan_summary()`、plan_inputs 中 trader/default 选择、seat preview 上限、source_versions 字段或 held-action same-direction assist 摘要字段。
  - 不改变订单、仓位、资金、scheduler request、训练 reward/observation/action、模型 latest/history/manifest 或正式交易决策；本批只治理 evidence snapshot 的只读类型边界。
- 当前效果
  - `trading_plan_generation_service_trader_evidence_snapshot.py` 显式 `dict[str, Any]` 粗略计数：13 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3288 -> 3275。
- 未治理项及原因
  - `trading_plan_generation_service_team_signals.py`、`trading_plan_generation_service_position_sizing.py`、`trading_plan_generation_service_generate.py` 仍是热点，但分别连接 Team Signals 融合、正式仓位行为和计划主编排；后续必须继续挑只读 helper/report 子边界，不能一轮大扫。

### `trading_plan_generation_service_market_env.py` MarketEnv evidence/suggestions 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv daily facts 优先、runtime judge fallback、低置信 behavior gate、cap_factor 默认 1.0 或 trader suggestion 公式的前提下，收窄计划生成链路中 MarketEnv facts-only helper 的 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 JSON 读取、market env plan metadata、`_try_get_market_env_evidence()`、`_suggest_cap_factor_from_market_env_evidence()`、`_derive_market_env_trader_suggestions_from_evidence()` 从 `dict[str, Any]` 收窄为 `Mapping[str, object]` / JSON-like payload。
  - 将 `_dict_or_empty()` 改为显式字符串 key 归一，并用 `_float_or_default()` 收窄 probability distribution 数值读取。
  - 将 `cache_diag`、pointer metadata、suggestions 和 warnings 的局部变量改成明确 JSON-like / list 边界。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py` passed。
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py zservices/trading/trading_plan_generation_service.py` passed。
  - Docker/app：MarketEnv daily facts / effective limits / runtime / Team Gate policy modes / quality guard targeted pytest passed，27 passed。
  - Docker/app：`git diff --check` passed，仅有既有 CRLF warning。
- 影响面确认
  - 不改变 `load_active_market_env_daily_fact()` 优先路径、index OHLCV fallback、`build_market_env_axis_probability_read()` 字段、低置信 gate 阻断后的 cap_factor=1.0、或 stable/trend/opportunistic/explorer preference weights。
  - 不改变订单、仓位、资金、scheduler request、训练 reward/observation/action、模型 latest/history/manifest 或正式交易决策；本批只治理 MarketEnv facts-only 证据/建议 payload 类型边界。
- 当前效果
  - `trading_plan_generation_service_market_env.py` 显式 `dict[str, Any]` 粗略计数：11 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3275 -> 3264。
- 未治理项及原因
  - MarketEnv 进入正式交易行为仍必须通过 `market_env_behavior_gate.py` 和计划生成既有消费者；后续不得把更多 MarketEnv 判断直接接入订单/仓位行为，类型治理也不能扩大成策略语义调整。

### `trading_plan_generation_service_team_signals_verify.py` Team Signals verify/readout 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 Team Signals 融合、owner/supporting trader 归属、训练充分性读法、P2.5 shadow/offline/promotion 验收文案或旧私有代理入口的前提下，收窄已下沉 verify/readout helper 的 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 JSON 读取、训练充分性 readout、promotion readout、P2.5 组合 readout、observation note 注入、seat ownership summary、learned-fields shadow summary 从 `dict[str, Any]` 收窄为 `Mapping[str, object]` / JSON-like payload。
  - 新增 `_int_value()` / `_float_value()` / `_list_or_empty()`，把 ready run、episodes、symbol count、stop-loss adding risk rate、blockers 等动态 JSON 值先显式收窄后再使用。
  - 保留 `team_signals.py` 中旧下划线代理壳，不删除 monkeypatch/import surface；调用旧 offline-eval verify helper 时仅做 `dict(per_trader_diag)` 兼容转换。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals_verify.py` passed。
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals_verify.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py` passed。
  - Docker/app：team default / Team Signals boundary / Phase 2.5 offline eval verify / quality guard targeted pytest passed，33 passed。
  - Docker/app：`git diff --check` passed，仅有既有 CRLF warning。
- 影响面确认
  - 不改变 `_load_team_phase25_verify_summary()`、`_load_team_learned_fields_verify_summary()`、training sufficiency、promotion evidence、offline eval verify summary 的字段名和业务文案。
  - 不改变 Team Signals 融合、trader signals、arbitration weights、订单、仓位、资金、scheduler request、训练 reward/observation/action 或模型 latest/history/manifest；本批只治理 verify/readout 类型边界。
- 当前效果
  - `trading_plan_generation_service_team_signals_verify.py` 显式 `dict[str, Any]` / `Any` 粗略计数：18 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3264 -> 3246。
- 未治理项及原因
  - `trading_plan_generation_service_team_signals.py` 主体仍有大量动态 signal row / diagnostics payload，但它连接正式 Team Signals 融合、RL metadata 透传和 buy/sell/reduce/keep 聚合；后续只能继续挑读板/兼容壳小边界，不应直接重塑主融合契约。

### `held_action_replay_sandbox_service.py` held-action replay sandbox 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 held-action replay sandbox 的隔离目录、formal root 防护、round1/round2 replay 编排、paper diagnostics 或账户快照写盘语义的前提下，收窄研究沙盒服务的 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `_safe_write_json()`、`_safe_dict()`、`_dict_rows()`、paper diagnostics、formal named seat cash evidence、purchase lots、isolated account snapshot 和 `run_held_action_replay_sandbox()` 返回值从 `dict[str, Any]` 收窄为 `Mapping[str, object]` / JSON-like payload。
  - 新增 `_safe_int()`，把 plan days、signals day count、last-day signal count 等动态 JSON 数字读取显式收窄；已有 `_safe_float()` 继续用于 cash ratio、shares、lots 等数值。
  - 保留 sandbox root validation、`runtime_data/held_action_replay_sandboxes/**` 输出路径、paper payload、account snapshot/seat ledger 写入和 held evidence 生成调用不变。
- 验证结果
  - Docker/app：`ruff check --isolated zservices/trading/held_action_replay_sandbox_service.py` passed。
  - Docker/app：`mypy zservices/trading/held_action_replay_sandbox_service.py` passed。
  - Docker/app：held-action replay sandbox service / CLI / replay canonical consumer / quality guard targeted pytest passed，19 passed。
  - Docker/app：`git diff --check -- zservices/trading/held_action_replay_sandbox_service.py docs/tech_debt_governance.md` passed。
- 影响面确认
  - 不改变 `held_action_replay_sandbox_root_points_to_formal_root` 防护，不改变 `paper_trader_type` 禁止 default 的约束，不改变 `round1_replay_mode` 允许集合。
  - 不改变订单、仓位、资金、正式 scheduler request、训练 reward/observation/action、模型 latest/history/manifest 或正式持仓裁决；本批仅治理研究隔离 sandbox 的类型边界。
- 当前效果
  - `held_action_replay_sandbox_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：14 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3246 -> 3232。
- 未治理项及原因
  - `production_aligned_replay_service.py`、offline compare 和 plan generation 主链仍是热点，但它们连接 replay 产物、计划生成和研究/正式边界；后续应继续按 sandbox/readout/helper 子边界小批治理，不能为了降数字改写 replay 语义。

### `scheduler_training_mixin_team_gate_long_window_compare.py` Team Gate 长窗 scheduler wrapper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 Team Gate 长窗 apply/off 对照任务参数、metadata 字段、sandbox-only 语义或 scheduler 失败兜底的前提下，收窄 scheduler wrapper 的 JSON-like helper 类型边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]`，将 `_as_dict()` 返回值从 `dict[str, Any]` 收窄为 JSON-like payload，并移除该文件对 `Any` 的依赖。
  - 保留 `sandbox_root`、`months`、`start_date/end_date`、`mode`、`resume`、`reuse_existing_artifacts`、`stop_after_stage`、request metadata 与 `team_gate_long_window_compare` 写回字段不变。
- 验证结果
  - Docker/app：targeted `ruff`、`mypy`、Team Gate long window scheduler wrapper 与 quality gate targeted `pytest` 通过。
  - Docker/app：`git diff --check` 通过。
- 影响面确认
  - 不改变 `DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE`、request inbox、workflow DAG、主 compare service、final summary/progress 写盘路径或正式 scheduler 消费语义。
  - 不触发真实下载、订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest 或正式交易决策；本批只治理 scheduler wrapper 的类型边界。
- 当前效果
  - `scheduler_training_mixin_team_gate_long_window_compare.py` 显式 `dict[str, Any]` / `Any` 粗略计数：1 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2838 -> 2837。
- 未治理项及原因
  - `scheduler_trading_account_reset.py`、`scheduler_training_mixin_market_env_training.py`、`stock_selection_quality_service.py`、`promotion_evidence_service.py` 与 RL metadata/eval 相关文件仍需单独专项；它们分别涉及账户维护、数据写入、正式证据或训练/模型边界，不适合混入本批轻量 wrapper 治理。

### `scheduler_training_mixin_lgbm_weekly_training.py` LGBM weekly scheduler wrapper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 stock behavior weekly prepare、LGBM 周训调用、style-fit shadow 维护、auto-promotion 决策或 scheduler 失败阻断条件的前提下，收窄该 scheduler wrapper 的 metadata/readout 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonList`，将 `_as_dict()`、`_as_list()`、`_reconcile_trad_data_asset_index_best_effort()`、prepare/training metadata、`auto_promotion_meta` 与 `style_fit_shadow_maintenance` 从 `dict[str, Any]` / `list[Any]` 收窄为 JSON-like payload。
  - 新增最小 `_Closeable` Protocol 表达 asset-index reconcile 返回 client 的 `close()` 能力，修掉之前被 `Any` 遮住的 `close()` 边界。
  - 保留 `ensure_stock_behavior_range_ready()`、`_train_lgbm_ranker_models_from_ssot_daily_snapshots()`、`train_style_fit_shadow_supervised()`、`update_selector_manifest_style_fit_shadow_metadata()` 与 `auto_promote_stock_selector_manifest()` 的调用顺序和参数不变。
- 验证结果
  - Docker/app：targeted `ruff`、`mypy` 通过。
  - Docker/app：LGBM weekly scheduler、asset-index reconcile、training schedule 与 quality gate targeted `pytest` 通过，25 passed。
- 影响面确认
  - 不改变 `stock_behavior_weekly_prepare`、`trad_data_asset_index_reconcile`、`lgbm_weekly_training`、`auto_promotion`、`style_fit_shadow_maintenance` 等 metadata 字段。
  - 不改变 LGBM 模型训练、manifest/latest/history、style-fit shadow 产物更新、auto-promotion 采用/失败规则、scheduler request 或正式交易语义；本批只治理 scheduler wrapper 的类型边界。
- 当前效果
  - `scheduler_training_mixin_lgbm_weekly_training.py` 显式 `dict[str, Any]` / `list[Any]` / `Any` 粗略计数：4 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2837 -> 2833。
- 未治理项及原因
  - `lgbm_training_runtime.py`、`lgbm_training_runtime_ranker_config.py`、`lgbm_training_runtime_output_helpers.py` 仍是高密度热点，但它们直接承载训练参数、训练输出和质量证据；后续应按 output helper / shared dataset helper / ranker config 子专项逐个 no-write，不应一轮大扫。

### `lgbm_training_runtime_output_helpers.py` LGBM 训练输出/manifest helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 LGBM 训练、训练参数、质量快照生成、manifest 字段、result 字段或模型产物路径的前提下，收窄训练输出 helper 的 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows` 与 `_as_dict()`、`_as_list()`、`_int_value()`，将 `_write_json_payload()`、`finalize_ssot_ranker_training_outputs()`、`_build_horizon_days_by_trader()` 的显式 `dict[str, Any]` / `list[Any]` / `Any` 清零。
  - 将 quality snapshot builder、weekly/regime/factor governance、quality summary、merge、shared dataset integrity 等 callable 边界从 `Any` 收窄到 `object` / JSON-like 返回值。
  - 对 `feature_scope_tracking`、`window_cfg`、`future_return_diagnostics`、`effective_feature_cols`、`horizon_days` 等动态 JSON 节点先显式收窄后写入 manifest/result。
- 验证结果
  - Docker/app：targeted `ruff`、目标文件 `mypy`、调用方 `lgbm_training_runtime.py` + output helper `mypy` 通过。
  - Docker/app：LGBM runtime 与 quality gate targeted `pytest` 通过，45 passed。
- 影响面确认
  - 不改变 `stock_selection_lgbm_ranker` manifest 文件名、写盘路径、`training_parameter_snapshot`、`feature_scope_*`、`train_window_bounds`、`models`、`dataset_stats_by_trader`、quality artifact path 或 result payload 字段。
  - 不改变 LGBM 训练算法、训练样本、模型 latest/history/manifest 指针、quality snapshot 生成顺序、auto-promotion 或正式 scheduler 消费语义；本批只治理训练输出 JSON/manifest helper 的类型边界。
- 当前效果
  - `lgbm_training_runtime_output_helpers.py` 显式 `dict[str, Any]` / `list[Any]` / `Any` 粗略计数：21 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2833 -> 2812。
- 未治理项及原因
  - `lgbm_training_runtime.py` 与 `lgbm_training_runtime_ranker_config.py` 仍有训练参数、数据集构建、模型对象和 sklearn/lightgbm 动态边界；后续应继续按 shared dataset helper、ranker config 输出块、质量诊断块分别治理，不能一次性重塑训练主链。

### `lgbm_training_runtime_shared_dataset_helpers.py` shared dataset cache/report 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 paired-control shared dataset cache、numpy/pickle cache parts、训练样本重编码、multi-horizon label 或 cache reuse 语义的前提下，收窄 shared dataset helper 中 JSON/cache key/quality merge/integrity report 的类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows` 与 `_as_dict()`、`_as_list()`、`_int_or_zero()`，将 stable payload hash、JSON 读取、baseline bundle、quality snapshot merge、cache group key、label distribution、cache compatibility 与 integrity report 的 `dict[str, Any]` 边界收窄到 JSON-like payload。
  - 调用方 `lgbm_training_runtime.py` 对 baseline bundle 的 `manifest/quality_payload` 与 integrity `by_trader` 先显式收窄，再继续按原字段读取。
  - 保留 `_reencode_cached_shared_dataset_for_request()`、`_persist_paired_control_shared_dataset_cache()`、`_try_load_paired_control_shared_dataset_cache()` 等 numpy/pickle/cache parts 动态边界不动，避免为了数字改写训练数据主链。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`lgbm_training_runtime_shared_dataset_helpers.py` + `lgbm_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：LGBM runtime shared dataset/cache 与 quality gate targeted `pytest` 通过，45 passed。
- 影响面确认
  - 不改变 `paired_control_shared_dataset_build_v2` cache schema、cache key 字段、request signature、baseline quality merge 字段、`shared_dataset_build_incomplete` 错误码、integrity `by_trader` 字段或 cache recovery 行为。
  - 不改变训练样本生成、训练数据内容、模型 latest/history/manifest、reward/observation/action、正式 scheduler 或 auto-promotion 语义；本批只治理 JSON/cache/report 外壳类型边界。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2812 -> 2786。
- 未治理项及原因
  - 该文件剩余动态类型集中在 `request` 动态协议、numpy arrays parts、pickle cache payload、cache merge 和 cleanup result；这些直接承载训练数据复用和缓存恢复，应继续按单独小专项治理，不能在本批中一口气改完。

### `lgbm_training_runtime_shared_dataset_helpers.py` shared dataset cache resolve/persist 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 shared dataset cache 命中、feature projection、multi-horizon reencode、pickle payload 内容或 cache capacity recovery 行为的前提下，继续收窄 cache resolve/load/persist 外壳的类型边界。
- 治理内容
  - 将 `_try_resolve_paired_control_shared_dataset_cache_payload()`、`_try_load_paired_control_shared_dataset_cache()`、`_recover_paired_control_shared_dataset_cache_capacity()`、`_persist_paired_control_shared_dataset_cache()` 的事件/结果返回收窄为 `JsonDict` 或 `dict[str, object]` 外层。
  - 对 `cache_group_key_payload`、`request_signatures_by_trader`、`parts_by_trader`、`stats_by_trader`、existing cache payload 与 feature cols 读取先显式收窄，再进行原有比较和 merge。
  - 调用方 `lgbm_training_runtime.py` 对 integrity failure 时的 group stats 节点使用既有 `_dict_or_empty()` 收窄，避免 `object` 直接 `dict()`。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`lgbm_training_runtime_shared_dataset_helpers.py` + `lgbm_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：LGBM runtime shared dataset/cache 与 quality gate targeted `pytest` 通过，45 passed。
- 影响面确认
  - 不改变 `paired_control_shared_dataset_build_v2` cache schema、exact hit、projected feature view、reencoded hit、requested cache key/path、capacity recovery 或 cache write retry 行为。
  - 不改变 numpy arrays parts、pickle 序列化内容、训练样本重编码、模型 latest/history/manifest、reward/observation/action、正式 scheduler 或 auto-promotion 语义；本批只治理 cache 外壳类型边界。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2786 -> 2773。
- 未治理项及原因
  - 该文件剩余动态类型主要在 `_try_reencode_cached_multi_horizon_dataset_parts()` 的 numpy arrays parts、multi-horizon label 重算和 `request` 动态协议；后续若继续治理，需要先定义最小 Protocol/TypedDict，不应直接改写训练数据结构。

### `lgbm_training_runtime_shared_dataset_helpers.py` shared dataset reencode 外层类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 multi-horizon label 重算、numpy array 切片、样本过滤、industry neutralization 或 cache hit/reencode 行为的前提下，收窄 shared dataset reencode 函数的外层容器类型边界。
- 治理内容
  - 将 `_try_reencode_cached_multi_horizon_dataset_parts()` 的 `cached_parts`、`cached_stats` 和返回值从 `dict[str, Any]` 收窄为 `JsonDict`。
  - 将 `parts_X`、`group_symbols`、`group_as_of_dates`、future return/drawdown parts 的读取统一经过 `_as_dict()` / `_as_list()`，并把输出 accumulator 拆成明确的本地 typed dict/list 容器。
  - 将 `industry_by_symbol` 显式收窄为 `dict[str, str]`，匹配 `neutralize_labels_by_industry()` 的真实契约；不改变行业中性化启用条件。
  - 同步 `tests/tools/test_quality_governance_gate.py` 的 production true strict 计数基线：625 -> 624。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`lgbm_training_runtime_shared_dataset_helpers.py` + `lgbm_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：LGBM runtime shared dataset/cache 与 quality gate targeted `pytest` 通过，45 passed。
- 影响面确认
  - 不改变 `build_ranker_label_from_multi_horizon_outcomes()`、`neutralize_labels_by_industry()`、`request.encode_relevance()`、feature projection、reencoded hit、dropped rows/groups 计数或 cache payload 字段。
  - 不改变训练样本内容、模型 latest/history/manifest、reward/observation/action、正式 scheduler 或 auto-promotion 语义；本批只治理 reencode 函数的外层类型边界。
- 当前效果
  - `lgbm_training_runtime_shared_dataset_helpers.py` 已无显式 `dict[str, Any]` / `list[Any]`，仅保留 `request` 动态协议相关 `Any`。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2773 -> 2763。
- 未治理项及原因
  - 该文件剩余 `Any` 是 request/cfg 动态协议；后续如果治理，应先抽最小 Protocol 表达 `cfg` 与 `encode_relevance()`，并确认不会破坏 runtime 中现有 `_SharedDatasetRequestLike` 兼容面。

### `lgbm_training_runtime_shared_dataset_helpers.py` shared dataset request/cfg Protocol 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 shared dataset cache key、request signature、feature projection、dummy cfg 兼容或正式 `SSOTRankerDatasetConfig` 字段语义的前提下，清理 shared dataset helper 最后残留的 request/cfg 动态协议 `Any`。
- 治理内容
  - 新增本地 `_SharedDatasetRequestLike` Protocol，表达 `trader_type`、`cfg`、`encode_relevance`、`include_splits` 的只读调用契约，避免从 runtime 反向导入造成循环。
  - 将 request 列表参数从 `list[Any]` 收窄为只读 `Sequence[_SharedDatasetRequestLike]`，适配实际 `list[SharedTraderDatasetRequest]` 调用。
  - 将 cache request signature 的 cfg payload 恢复为“dataclass 有哪些字段就签哪些字段”的旧语义，并保持 `feature_cols` 对 list/tuple 都转 list，避免破坏 dummy cfg、wide/narrow feature projection 与 cache reuse。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`lgbm_training_runtime_shared_dataset_helpers.py` + `lgbm_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：LGBM runtime shared dataset/cache 与 quality gate targeted `pytest` 通过，45 passed。
- 影响面确认
  - 不改变 cache schema、cache key 必需字段、request signature hash、feature projection、reencoded hit、capacity recovery 或 shared dataset reuse 行为。
  - 不改变训练样本内容、multi-horizon label 重算、模型 latest/history/manifest、reward/observation/action、正式 scheduler 或 auto-promotion 语义；本批只治理 request/cfg 协议类型边界。
- 当前效果
  - `lgbm_training_runtime_shared_dataset_helpers.py` 已无显式 `Any` / `dict[str, Any]` / `list[Any]`。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数保持 2763；本批收益体现在清理剩余 `Any` 协议逃逸。
- 未治理项及原因
  - LGBM 训练主 runtime 和 ranker config 仍有较多动态类型，涉及模型对象、训练参数和质量诊断；后续继续按 output/report/config 小块治理，不应一次性重塑训练主链。

### `held_action_shadow_training_service.py` held-action shadow training 输出边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 held-action supervised shadow 训练、标签、样本权重、target shaping、旧 artifact 保留或消费者只读语义的前提下，收窄 shadow training service 的 JSON-like 输出边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `HeldActionTrainingSampleRow.action_row`、`_dict_or_empty()`、`_list_or_empty()`、`_write_training_summary()` 和 `train_held_action_shadow_supervised()` 返回值从显式 `Any` / `dict[str, Any]` 收窄为 JSON-like payload。
  - 将 `trained_models`、`feature_rows`、`label_spec`、artifact payload、训练 summary payload 和成功/失败 result 明确标注为 JSON-like 边界。
  - 对 `feature_cols`、`label_spec`、`sample_weight_summary` 等从 trained model payload 读取的字段先显式收窄再写入 manifest。
- 验证结果
  - Docker/app：targeted `ruff`、`mypy` 通过。
  - Docker/app：held-action shadow training service、CLI 与 quality gate targeted `pytest` 通过，30 passed。
- 影响面确认
  - 不改变 `Ridge` 训练、`StandardScaler`、标签构造、formal action hint target shaping、sample weight policy、模型 pkl 写入、manifest 字段、history 保留或 stale previous artifact 语义。
  - 不改变正式持仓裁决、订单、仓位、资金、RL reward/observation/action 或正式 scheduler 消费语义；该模型仍是 supervised shadow / readout-only。
- 当前效果
  - `held_action_shadow_training_service.py` 已无显式 `Any` / `dict[str, Any]` / `list[Any]`。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2763 -> 2756。
- 未治理项及原因
  - `held_action_shadow_shared.py` 仍有共享标签、特征、样本权重和 calibration 动态边界；它影响 training service 与 scoring/report 共享契约，后续应按 feature row / label meta / sample weight 三个子块治理。

### `held_action_shadow_shared.py` held-action shadow shared helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 held-action supervised shadow 的特征公式、标签公式、样本权重策略、score calibration 算法、artifact 写入路径或读板消费语义的前提下，收窄共享 helper 的 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `safe_write_json()`、`build_score_calibration()`、`normalise_shadow_score_with_calibration()`、`default_feature_cols_for_trader()`、`compute_held_action_sample_weight()`、`build_held_action_feature_row()`、`build_held_action_shadow_label()`、`apply_formal_action_hint_target_shaping()`、`summarise_sample_weights()` 从显式 `Any` / `dict[str, Any]` 收窄为 JSON-like payload。
  - 将 `_dict_or_empty()` 明确为字符串 key 的 JSON-like 字典读取；新增 `_float_list_or_raise()`，保持 calibration 中 quantiles/raw_scores 任一非法值即整体降级的旧语义。
  - 在 `held_action_shadow_training_service.py` 中对 target shaping 诊断里的 `weight_multiplier` 使用既有 `_safe_value()` 先收窄再参与样本权重计算，避免从共享 helper 返回的 `JsonDict` 继续外溢为动态数值。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`held_action_shadow_shared.py`、`held_action_shadow_training_service.py` 与 `held_action_score_report_service.py` targeted `mypy` 通过。
  - Docker/app：held-action shadow training service、CLI、held-action score report 与 quality gate targeted `pytest` 通过，43 passed。
- 影响面确认
  - 不改变 `Ridge` 训练、特征列选择、未来收益/回撤标签、formal action hint target shaping 阈值、sample weight policy、score calibration quantiles、模型 pkl、manifest 字段、history 保留或 stale previous artifact 语义。
  - 不改变正式持仓裁决、订单、仓位、资金、RL reward/observation/action 或正式 scheduler 消费语义；该链路仍是 supervised shadow / readout-only。
- 当前效果
  - `held_action_shadow_shared.py` 与 `held_action_shadow_training_service.py` 已无显式 `Any` / `dict[str, Any]` / `list[Any]`。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2756 -> 2744。
- 未治理项及原因
  - held-action shadow 当前低风险 JSON 外壳已收口；剩余 `zservices` 类型债主要分散在其他 training/preflight/report 文件，后续应继续按真实消费者与边界职责分批治理，避免一次性重塑训练或正式交易主链。

### `style_fit_shadow_training_service.py` style-fit shadow training 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 style-fit supervised shadow 训练、标签构造、样本截断、样本权重、模型 pickle、selector manifest 更新字段或周训调度调用顺序的前提下，收窄该 shadow 训练服务的 JSON-like 与样本对象类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows` 与 `_SelectionSampleLike` Protocol，将 `_safe_write_json()`、`_resolve_style_fit_training_context()`、`_build_score_calibration()`、`_summarise_sample_weights()`、`_compute_style_fit_sample_weight()`、`_read_json_dict()`、`_build_style_fit_features_and_label()`、`_resolve_previous_shadow_metadata()`、`_apply_style_fit_sample_cap()`、`update_selector_manifest_style_fit_shadow_metadata()`、`train_style_fit_shadow_supervised()` 从显式 `Any` / `dict[str, Any]` / `list[Any]` 收窄为 JSON-like payload 或只读样本协议。
  - 新增 `_dict_or_empty()` / `_safe_int_value()`，对 manifest、training context、sample stats、artifact payload 中的动态读取先收窄再使用。
  - 将 trained model rows、feature rows、label spec、sample cap meta、score calibration 与 sample weight summary 的外壳统一为 JSON-like 边界。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`style_fit_shadow_training_service.py` 与周训调度 mixin targeted `mypy` 通过。
  - Docker/app：style-fit shadow training service、scheduler LGBM weekly training 与 quality gate targeted `pytest` 通过，21 passed。
- 影响面确认
  - 不改变 `Ridge` 训练、`StandardScaler`、`build_ranker_label_from_window()`、feature cols、horizon 推断、explorer daily cap、sample weight policy、score calibration quantiles、模型 pkl 内容、artifact 路径或 selector manifest 字段名。
  - 不改变正式交易裁决、订单、仓位、资金、RL reward/observation/action 或正式 scheduler 消费语义；该链路仍是 LGBM 周训后的 supervised shadow 维护与只读 style-fit 解释支撑。
- 当前效果
  - `style_fit_shadow_training_service.py` 已无显式 `Any` / `dict[str, Any]` / `list[Any]`。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2744 -> 2725。
- 未治理项及原因
  - style-fit shadow training 当前低风险 JSON 外壳已收口；剩余高频类型债仍集中在 RL runtime、正式 trading plan generation、promotion evidence、LGBM dataset/config 等更靠近正式主链或训练主链的文件，后续应继续先挑 readout/helper/metadata 边界，避免直接重塑正式交易或训练语义。

### `rl_training_runtime_diagnostics_helpers.py` RL diagnostics helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 SeatPortfolioEnv reward、observation、action space、交易执行、风险响应或 episode metrics 字段语义的前提下，收窄 RL 训练环境诊断 helper 的 summary payload 与注入函数类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonList`、`BuildEmptySummaryFn` / `BuildEmptyBucketSummaryFn`，将 buy/sell/risk/cash/bucket diagnostics helper 从显式 `Any` / `dict[str, Any]` / `list[Any]` 收窄为 JSON-like payload 与明确 callable。
  - 新增 `_safe_int()` / `_safe_float()`，对诊断字典中的动态累计字段先收窄再累加，避免继续依赖 `Any` 掩盖 `int(object)` / `float(object)`。
  - `_as_dict()` 改为返回字符串 key 的 JSON-like 拷贝；对 `bucket_action_counts` 等嵌套统计在修改后显式写回，保持原有 info/episode_metrics 输出行为。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_diagnostics_helpers.py` 与 `rl_training_runtime_seat_env.py` targeted `mypy` 通过。
  - Docker/app：RL SeatPortfolioEnv diagnostics、runtime summary 与 quality gate targeted `pytest` 通过，65 passed。
- 影响面确认
  - 不改变 bucket action counts/rates、buy request rows、sell execution counters、risk response counters、cash reserve summary 的字段名、累计公式或展示口径。
  - 不改变正式交易裁决、订单、仓位、资金、RL reward/observation/action 或正式 scheduler 消费语义；本批只治理训练环境诊断信息的类型边界。
- 当前效果
  - `rl_training_runtime_diagnostics_helpers.py` 已无显式 `Any` / `dict[str, Any]` / `list[Any]`。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2725 -> 2714。
- 未治理项及原因
  - RL runtime 主文件、seat env 主链、eval/promotion/serving 仍有较多动态类型，涉及训练状态、模型推理和运行时契约；后续应继续优先治理 diagnostics/readout/metadata helper，不应直接改 reward、observation、action、模型产物或正式调度语义。

### `rl_training_runtime_seat_env_support.py` RL seat env summary payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `_SeatPortfolioEnv` 状态推进、reward、observation、action space、交易执行或 episode metrics 字段语义的前提下，收窄 RL seat env 周边 summary payload 构造 helper 的 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict` / `JsonList`，将 empty summary、risk response、cash reserve、buy/sell execution、bucket action、live risk pressure、holding style summary payload 从显式 `Any` / `dict[str, Any]` / `list[Any]` 收窄为 JSON-like payload。
  - 新增 `_safe_int()` / `_safe_float()`，对 summary 输入中的动态数值先收窄再计算均值、rate、count 与 ratio。
  - 将 symbol view 输入收窄为 `Sequence[Mapping[str, object]]`，并对 `per_symbol` 嵌套 payload 显式写回，避免因 `_json_object()` 返回拷贝造成字段丢失。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_seat_env_support.py`、`rl_training_runtime_seat_env.py` 与 `rl_training_runtime_diagnostics_helpers.py` targeted `mypy` 通过。
  - Docker/app：RL SeatPortfolioEnv diagnostics、runtime summary 与 quality gate targeted `pytest` 通过，65 passed。
- 影响面确认
  - 不改变 buy/sell/risk/cash/bucket/live risk/holding style summary 的字段名、累计公式、rate/mean 口径或 episode metrics 暴露口径。
  - 不改变正式交易裁决、订单、仓位、资金、RL reward/observation/action 或正式 scheduler 消费语义；本批只治理训练环境 summary 构造层类型边界。
- 当前效果
  - `rl_training_runtime_seat_env_support.py` 已无显式 `Any` / `dict[str, Any]` / `list[Any]`。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2714 -> 2697。
- 未治理项及原因
  - RL seat env 主类、reset/shadow helpers、metadata/eval/promotion/serving 仍有动态类型；后续仍应优先拆治理 diagnostics/readout/metadata/helper 边界，避免直接改 reward、observation、action 或模型产物契约。

### `rl_training_runtime_reset_helpers.py` RL reset helper Protocol 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 `_SeatPortfolioEnv.reset()` 的状态重置、runtime observation cache 清理、episode diagnostics 初始化或 RL reward/observation/action 语义的前提下，清理 reset helper 的 `Any` 逃逸。
- 治理内容
  - 新增 `ClearableCache` Protocol，表达 cache 参数真实只依赖 `.clear()`，替代 `dict[Any, Any]`。
  - 新增 `ResettableSeatEnv` Protocol，显式列出 reset helper 会写入的 `_SeatPortfolioEnv` 私有状态字段，替代 `env: Any`。
  - 新增 `BuildEmptySummaryFn`，将 buy/bucket/sell/risk/cash summary 初始化函数从 `Any` 收窄为返回 JSON-like payload 的 callable。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_reset_helpers.py` 与 `rl_training_runtime_seat_env.py` targeted `mypy` 通过。
  - Docker/app：RL SeatPortfolioEnv diagnostics、runtime summary 与 quality gate targeted `pytest` 通过，65 passed。
- 影响面确认
  - 不改变 reset 中 `_balance`、`_positions`、`_avg_costs`、`_purchase_dates`、episode diagnostics、last summary 或 reward adjustment 字段的赋值内容。
  - 不改变正式交易裁决、订单、仓位、资金、RL reward/observation/action 或正式 scheduler 消费语义；本批只治理 reset helper 的类型契约。
- 当前效果
  - `rl_training_runtime_reset_helpers.py` 已无显式 `Any` / `dict[Any, Any]`。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数为 2699；本批不影响该计数，收益体现在清理 `Any` / `dict[Any, Any]` 和明确 reset helper Protocol 边界。
- 未治理项及原因
  - RL shadow helpers、metadata/eval/promotion/serving 和 seat env 主类仍有动态类型；后续继续优先治理 helper/metadata/readout 层，不应直接改 reward、observation、action 或模型产物契约。

### `rl_training_runtime_shadow_helpers.py` RL shadow helper callable/JSON 边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 seat shadow observation 构建、learning-fields shadow artifact 字段、模型预测、observation contract 或 RL reward/observation/action 语义的前提下，收窄 shadow helper 的 callable 与 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict`、`SeatShadowEnv` Protocol 与 `SeatShadowEnvFactory`，将 seat env 构造与 `build_latest_observation_sample()` 的最小依赖从 `type[Any]` / `Any` 收窄为明确协议。
  - 新增 `BuildLearningFieldsShadowArtifactFn`、normalize/predict/assert/utc callable 类型别名，将 learning-fields shadow artifact wrapper 的注入函数从 `Any` 收窄为明确 callable。
  - 将 `risk_params_override`、`fundamental_config` 与 wrapper 返回值从显式 `dict[str, Any]` 收窄为 JSON-like payload；最终返回时统一字符串 key。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_shadow_helpers.py`、`rl_training_runtime.py` 与 `rl_training_runtime_eval_diagnostics.py` targeted `mypy` 通过。
  - Docker/app：learning-fields shadow artifact、fundamental shadow 与 quality gate targeted `pytest` 通过，24 passed。
- 影响面确认
  - 不改变 `_build_latest_seat_shadow_observation()` 的 env 初始化参数、fixed active symbols、runtime meta、active symbols 或异常降级行为。
  - 不改变 `_build_learning_fields_shadow_artifact()` 的委托参数、artifact 字段、模型预测函数、observation contract 校验或落盘语义。
  - 不改变正式交易裁决、订单、仓位、资金、RL reward/observation/action 或正式 scheduler 消费语义；本批只治理 shadow wrapper 的类型契约。
- 当前效果
  - `rl_training_runtime_shadow_helpers.py` 已无显式 `Any` / `dict[str, Any]` / `type[Any]`。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2699 -> 2694。
- 未治理项及原因
  - RL metadata/eval/promotion/serving 与 seat env 主类仍有较多动态类型，涉及模型状态、评估流和运行时契约；后续继续优先治理 helper/metadata/readout 层，不应直接改 reward、observation、action 或模型产物契约。

### `rl_training_runtime_eval_diagnostics.py` post-eval 低风险 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 RL post-eval quality gate 阈值、sector evidence 判定、promotion compare window 字段、learning-fields shadow readiness 或 compare score/reward/manifest 语义的前提下，收窄 eval diagnostics helper 的低风险 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict`、`_json_dict()`、`_json_list()`，对动态 JSON-like 输入先做局部类型收窄，再读取字段。
  - 将 `_resolve_window_profitability_proxy()`、`_resolve_band_profitability_proxy()`、`_build_quality_gate_payload()`、`_build_sector_evidence_gate_payload()`、`_log_post_eval_gate_warnings()`、`_build_promotion_compare_window_payload()`、`_resolve_learning_fields_shadow_readiness()`、`_build_learning_fields_shadow_error_summary()` 的低风险外壳从显式 `dict[str, Any]` 收窄为 `Mapping[str, object]` / `JsonDict`。
  - 日志数值读取改为复用 `_float_or_default()`；evidence reasons 读取改为显式 list/tuple 收窄，避免类型检查继续依赖 `Any`。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_eval_diagnostics.py`、`rl_training_runtime_feature_runtime_helpers.py` 与 `rl_training_runtime_eval_flow_helpers.py` targeted `mypy` 通过。
  - Docker/app：quality gate、eval alignment bridge 与 quality governance gate targeted `pytest` 通过。
- 影响面确认
  - 不改变 `profitability_mean` / `win_rate_mean` 门禁阈值、positive day rate fallback、sector member snapshot evidence reasons、promotion compare window 字段或 learning-fields shadow error summary 字段。
  - 不改变 `_build_post_eval_gate_and_compare_payloads()` 的 compare summary/score 主体，不改变 reward diagnostic payload、manifest metadata 写入、正式交易裁决、订单、仓位、资金、RL reward/observation/action 或正式 scheduler 消费语义。
- 当前效果
  - 本批低风险函数已不再暴露显式 `dict[str, Any]` 返回/输入边界。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：2694 -> 2684。
- 未治理项及原因
  - `_build_post_eval_gate_and_compare_payloads()` 主体仍有动态类型，但该函数同时拼装 compare summary、近 20D 盈利代理、rolling payload、position holding payload 与 compare score 输入；后续应单独小步治理，不能把类型治理扩展成 compare 语义重写。
  - `_build_learning_fields_shadow_artifact()`、reward diagnostics、manifest metadata 相关函数仍保留动态类型；这些区域涉及 artifact 写入、reward 解释口径和 manifest metadata，应继续按专项治理，不在本批混改。

### `rl_training_runtime_eval_diagnostics.py` learning-fields shadow helper/artifact 外壳类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 learning-fields shadow artifact 写入、模型预测、observation contract 校验、ready/error 字段或 manifest 主流程语义的前提下，继续收窄 eval diagnostics 中 learning-fields shadow helper 与 artifact 外壳的 JSON-like 类型边界。
- 治理内容
  - 将 `_ManifestWithMetadata.metadata` Protocol 从 `dict[str, Any]` 收窄为 `JsonDict`，表达本 helper 只写入 JSON-like metadata。
  - 将 `_raise_if_learning_fields_shadow_failed()` 的 `meta` / `learning_fields_shadow_summary` 边界收窄为 `JsonDict` / `Mapping[str, object]`，并通过 `_json_dict()` 显式收窄后再判断 `status` 与写回错误摘要。
  - 将 `_build_learning_fields_shadow_symbol_payload()` 的 `risk_meta`、`observation_contract` 与返回 payload 从显式 `dict[str, Any]` 收窄为 `Mapping[str, object]` / `JsonDict`，并复用 `_float_or_default()` 读取风险参数。
  - 将 `_build_learning_fields_shadow_artifact()` 的 `symbol_to_df`、`risk_params_override`、`fundamental_config`、observation contract builder、seat shadow observation builder、action id normalizer 与返回 payload 外壳收窄为 `Mapping[str, object]` / `JsonDict` / `object` callable 边界。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_eval_diagnostics.py`、`rl_training_runtime.py`、`rl_training_runtime_eval_flow_helpers.py` 与 `rl_training_runtime_shadow_helpers.py` targeted `mypy` 通过。
  - Docker/app：quality gate、eval alignment bridge、learning-fields shadow runtime risk metadata 与 v10.2 sector raw profile targeted `pytest` 通过，20 passed。
- 影响面确认
  - 不改变 learning-fields shadow summary 的 `status`、`path`、`symbol_count`、`ready_for_learned_fields`、`error` 字段。
  - 不改变 symbol payload 的 intended target、urgency、action name、action probs、bucket probs、observation contract 字段或 shadow context symbols 口径。
  - 不改变 artifact JSON 的 `schema_version`、`facts_only`、`mode`、`generated_at_utc`、`trader_type`、`run_id`、`as_of_date`、`manifest_path`、`model_artifact_id`、`ready_for_learned_fields`、`blocked_reasons`、`observation_contract`、`symbols` 字段。
  - 不改变正式交易裁决、订单、仓位、资金、RL reward/observation/action、模型产物 latest/history/manifest 或正式 scheduler 消费语义；本批只治理 helper 类型契约。
- 当前效果
  - learning-fields shadow 失败处理、单 symbol payload helper 与 artifact 外壳已不再暴露本批治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2677；相对上一条治理记录的 2684 继续下降。
- 未治理项及原因
  - `_build_learning_fields_shadow_artifact()` 主体内部仍有模型预测、observation contract 与 artifact 写入编排；本批只治理外壳类型，不重塑写盘链路或拆函数。
  - reward diagnostics、post-eval compare 主体和 manifest metadata 仍有动态类型；这些区域靠近 reward 解释、compare 分数和产物元数据，应继续分专项小步治理。

### `rl_training_runtime_metadata.py` metadata helper JSON 边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变训练预算留痕、fundamental runtime 兼容口径、selection reuse 路径解析、runtime risk view 或 nonnull coverage 计算口径的前提下，收窄 metadata helper 的 JSON-like 类型边界。
- 治理内容
  - 新增 `JsonDict` 与 `_json_dict()`，将 `_read_json_dict()` 返回值收窄为字符串 key 的 JSON-like payload。
  - 将 `_resolve_selection_reuse_manifest_path()`、`_build_runtime_risk_metadata_view()`、`_build_nonnull_coverage_payload()` 的只读输入从显式 `dict[str, Any]` 收窄为 `Mapping[str, object]` / `Mapping[str, pd.DataFrame]`。
  - 将 `_build_training_budget_effective_metadata()`、`_build_runtime_risk_metadata_view()`、`_build_nonnull_coverage_payload()` 返回值收窄为 `JsonDict`。
  - 将 `_OptionalFundamentalAnalyzerResolver` 与 `_resolve_optional_fundamental_analyzer()` 的 `fundamental_config` 契约统一为只读 `Mapping[str, object] | None`；该配置仍只作为历史兼容边界传递，不触发 runtime auto-init。
  - 新增 `test_nonnull_coverage_payload_preserves_ratio_contract()`，补齐 nonnull coverage helper 的最小行为验收。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime_helpers.py` 与 `rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：training budget metadata、nonnull coverage、fundamental resolver、runtime risk metadata targeted `pytest` 通过，6 passed。
- 影响面确认
  - 不改变 training budget metadata 的 `training_mode`、`scratch`、`self_bootstrap_continue`、`shadow_reset_candidate` 字段。
  - 不改变 runtime risk view 的 `max_position_size`、`buy_step_ratio`、`runtime_state_status`、`runtime_state_error` 字段。
  - 不改变 nonnull coverage 的 `rows_total` 与非空率计算公式。
  - 不改变 fundamental analyzer 的默认关闭策略、legacy injected analyzer 兼容、runtime auto-init disabled 口径。
  - 不改变正式交易裁决、订单、仓位、资金、RL reward/observation/action、模型产物 latest/history/manifest 或正式 scheduler 消费语义；本批只治理 metadata/readout helper 类型契约。
- 当前效果
  - 本批 metadata helper 已不再暴露所治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2668；相对上一条治理记录的 2677 继续下降。
- 未治理项及原因
  - `rl_training_runtime_metadata.py` 中 reward candidate overrides、algo overrides、completed manifest metadata、artifact save metadata、registry entry payload 等仍有动态类型；这些区域更靠近 reward/训练参数、manifest metadata 与 registry 写入，应继续按专项小步治理，不在本批混改。

### `rl_training_runtime_metadata.py` readout/receipt/progress payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 model compatibility、vector env consistency、warm start、run receipt、training progress payload 字段和 key 顺序的前提下，继续收窄 `rl_training_runtime_metadata.py` 中纯 readout/payload helper 的 JSON-like 类型边界。
- 治理内容
  - 将 `_build_model_compatibility_signature()` 的 `observation_contract` / `action_space_identity` 输入收窄为 `Mapping[str, object]`，返回值收窄为 `JsonDict`；`feature_count` 与 `seat_symbol_count` 读取改为既有 `_safe_int()`。
  - 将 `_update_observation_and_vector_env_consistency()` 的一致性输入收窄为只读 `Mapping[str, object]`。
  - 将 `_build_run_receipt_start_payload()`、`_build_run_receipt_finish_payload()`、`_build_run_receipt_exception_payload()`、`_build_initial_progress_payload()`、`_build_training_progress_reset_payload()`、`_build_training_progress_finish_payload()`、`_build_training_progress_exception_payload()` 的返回值收窄为 `JsonDict`，并将 evidence/eval/promotion/vector env 等只读输入收窄为 `Mapping[str, object]`。
  - 新增 `test_model_compatibility_signature_preserves_contract_shape()`，验证字符串数值输入仍按原合同转为整数。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py` 与 `rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：warm start、model compatibility、run receipt、training progress targeted `pytest` 通过，4 passed。
- 影响面确认
  - 不改变 model compatibility signature 的字段名、默认 policy arch、algo 留痕或整数转换口径。
  - 不改变 run receipt / training progress payload 的字段名、key 顺序、状态值、path 格式、stage/overall/stage_progress 结构。
  - 不改变 warm start 的默认 disabled 兼容留痕。
  - 不改变 completed manifest metadata、artifact save metadata、registry entry payload、正式交易裁决、订单、仓位、资金、RL reward/observation/action、模型产物 latest/history/manifest 或正式 scheduler 消费语义；本批只治理 readout/receipt/progress payload 外壳。
- 当前效果
  - 本批 readout/receipt/progress payload helper 已不再暴露所治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2647；相对上一条治理记录的 2668 继续下降。
- 未治理项及原因
  - `rl_training_runtime_metadata.py` 中 completed manifest metadata、artifact save metadata、failed history/result、registry entry payload 仍有动态类型；这些区域涉及 manifest/registry/history 写入或失败产物记录，应继续按专项小步治理，不在本批混改。

### `rl_training_runtime_metadata.py` failed readout payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变失败训练 history entry、失败 result payload 字段和路径格式的前提下，收窄失败产物 readout helper 的 JSON-like 类型边界。
- 治理内容
  - 将 `_build_failed_training_history_entry()` 的 `selection_fact`、`metadata` 输入从显式 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`，返回值收窄为 `JsonDict`。
  - 将 `_build_failed_training_result_payload()` 返回值收窄为 `JsonDict`。
  - 新增 `test_failed_training_payloads_preserve_contract_shape()`，验证失败 history/result payload 字段、key 顺序、路径格式与 selection/metadata 拷贝行为。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime.py` 与 `rl_training_runtime_finalization.py` targeted `mypy` 通过。
  - Docker/app：failed training payload targeted `pytest` 通过，1 passed。
- 影响面确认
  - 不改变失败 history entry 的 `timestamp`、`status`、`trainer`、`trader_type`、`window_days`、`as_of_date`、`run_id`、`run_dir`、`manifest_path`、`error`、`selection`、`metadata` 字段。
  - 不改变失败 result payload 的 `success`、`error`、`run_id`、`trader_type`、`manifest_path`、`history_path` 字段。
  - 不改变 completed manifest metadata、artifact save metadata、registry entry payload、正式交易裁决、订单、仓位、资金、RL reward/observation/action、模型产物 latest/history/manifest 或正式 scheduler 消费语义；本批只治理失败 readout 外壳。
- 当前效果
  - failed history/result payload helper 已不再暴露本批治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2644；相对上一条治理记录的 2647 继续下降。
- 未治理项及原因
  - `rl_training_runtime_metadata.py` 中 registry entry payload、completed manifest metadata、artifact save metadata 仍有动态类型；registry entry 会进入 incumbent registry 写入链路，后续应单独评估消费者与回滚方式后再治理。

### `rl_training_runtime_metadata.py` incumbent registry entry payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 incumbent registry 写入 gate、锁、load/write、字段名或消费者读取口径的前提下，收窄 registry entry payload helper 的 JSON-like 类型边界。
- 治理内容
  - no-write 复查确认 `_build_incumbent_registry_entry_payload()` 由 `_publish_completed_incumbent_and_serving_snapshots()` 调用，产物写入 `incumbents[trader_type]`，下游读取依赖 `artifact_id`、`trader_type`、`as_of_date`、`manifest_path`、`signature`、`summary`、`compare_score`、`promotion_decision`、`updated_at_utc`。
  - 将 `_build_incumbent_registry_entry_payload()` 的 `signature`、`summary`、`promotion_decision` 输入从显式 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`，返回值收窄为 `JsonDict`。
  - 新增 `test_incumbent_registry_entry_payload_preserves_contract_shape()`，验证 registry entry 字段、key 顺序、path 格式和嵌套 payload 拷贝行为。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime_registry.py` 与 `rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：incumbent registry entry payload 合同测试与实际 registry 写入 targeted `pytest` 通过，2 passed。
- 影响面确认
  - 不改变 registry write gate、process lock、load/write registry、bootstrap incumbent 清理、serving snapshot 同步或 registry skip 行为。
  - 不改变 incumbent registry entry 的字段名、key 顺序、compare_score float 转换、manifest path 格式或 promotion_decision 嵌套 payload。
  - 不改变正式交易裁决、订单、仓位、资金、RL reward/observation/action、模型产物 latest/history/manifest 或正式 scheduler 消费语义；本批只治理 registry entry payload 外壳。
- 当前效果
  - incumbent registry entry payload helper 已不再暴露本批治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2640；相对上一条治理记录的 2644 继续下降。
- 未治理项及原因
  - `rl_training_runtime_metadata.py` 中 completed manifest metadata、artifact save metadata、serving snapshot metadata apply 等仍有动态类型；这些区域涉及 manifest metadata 与 artifact save metadata 写入，应继续单独评估消费者后再治理。

### `rl_training_runtime_metadata.py` serving snapshot metadata apply 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 serving snapshot 同步动作、registry write gate、manifest/runtime metadata 字段或空 payload 跳过行为的前提下，收窄 serving snapshot metadata apply helper 的可变映射类型边界。
- 治理内容
  - no-write 复查确认 `_apply_serving_model_snapshots_metadata()` 只负责把 snapshot 同步结果镜像到 `manifest_metadata["serving_model_snapshots"]` 与 `runtime_metadata["serving_model_snapshots"]`，不触发同步动作或 registry 写入。
  - 将 `manifest_metadata`、`runtime_metadata` 从显式 `dict[str, Any]` 收窄为 `MutableMapping[str, object]`。
  - 将 `snapshot_sync_result` 从 `ServingModelSnapshotsMetadata | dict[str, Any] | None` 收窄为 `ServingModelSnapshotsMetadata | Mapping[str, object] | None`，返回值同步收窄为可变映射 tuple。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime_registry.py` 与 `rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：serving model snapshots metadata 合同测试 targeted `pytest` 通过，3 passed。
- 影响面确认
  - 不改变 `_build_serving_model_snapshots_metadata()` 的 `status`、`reason`、`trader_type` 字段。
  - 不改变 `_apply_serving_model_snapshots_metadata()` 对非空 snapshot payload 的双写行为，也不改变空 payload 不写入的行为。
  - 不改变 serving snapshot 同步动作、registry write gate、process lock、load/write registry、正式交易裁决、订单、仓位、资金、RL reward/observation/action、模型产物 latest/history/manifest 或正式 scheduler 消费语义；本批只治理 metadata apply 外壳。
- 当前效果
  - serving snapshot metadata apply helper 已不再暴露本批治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2636；相对上一条治理记录的 2640 继续下降。
- 未治理项及原因
  - `rl_training_runtime_metadata.py` 中 completed manifest metadata、artifact save metadata、reward/algo override 等仍有动态类型；这些区域涉及 manifest metadata、artifact metadata 或训练参数，应继续单独评估消费者后再治理。

### `rl_training_runtime_metadata.py` artifact save metadata payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 artifact_store.save_model 的调用、artifact metadata 字段、evaluation alignment 留痕或 training release context 字段的前提下，收窄 artifact save metadata payload helper 的 JSON-like 类型边界。
- 治理内容
  - no-write 复查确认 `_build_artifact_save_metadata_payload()` 由训练后 artifact 保存链路调用，现有测试覆盖字段 key 顺序、compare/evaluation alignment 字段与 training release context 镜像。
  - 将 `algo_cfg`、`broad_stats`、`fine_stats`、`optimization_context`、`compatibility_signature`、`shadow_reset_policy`、`training_budget_effective`、`curriculum_window_plan`、`challenger_compare_summary`、`compare_score_formula`、`promotion_decision`、`quality_gate`、`evidence_gate`、`warm_start` 输入从显式 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`。
  - 将 `_build_artifact_save_metadata_payload()` 返回值收窄为 `JsonDict`；内部字段拷贝、evaluation alignment 提取与 training release context 追加逻辑保持原样。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime_eval_flow_helpers.py` 与 `rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：artifact save metadata contract 与 evaluation alignment targeted `pytest` 通过，2 passed。
- 影响面确认
  - 不改变 artifact metadata 的 key 顺序、字段名、path 格式、compare summary/score、quality/evidence gate、warm start 或 training release context 镜像字段。
  - 不改变 artifact_store.save_model 调用、模型对象、artifact 路径、latest/history/manifest、registry 写入、正式交易裁决、订单、仓位、资金、RL reward/observation/action 或正式 scheduler 消费语义；本批只治理 artifact metadata payload 外壳。
- 当前效果
  - artifact save metadata payload helper 已不再暴露本批治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2623；相对上一条治理记录的 2636 继续下降。
- 未治理项及原因
  - `rl_training_runtime_metadata.py` 中 completed manifest metadata、completed manifest metrics/history entry、reward/algo override 等仍有动态类型；这些区域涉及 manifest metadata 或训练参数，应继续单独评估消费者后再治理。

### `rl_training_runtime_metadata.py` completed manifest stages/metrics/history/result payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 completed run manifest、training history entry、training result payload 字段语义的前提下，继续收窄训练完成后 JSON-like payload helper 的类型边界。
- 治理内容
  - no-write 复查确认 `_build_completed_manifest_stages()`、`_build_completed_manifest_metrics()`、`_build_completed_training_history_entry()`、`_build_completed_training_result_payload()` 只负责训练完成后的 manifest/history/result payload 组装，不决定 reward、observation、action、训练预算或晋级策略。
  - 将 stages 的 `broad_stats` / `fine_stats`、metrics 的 `eval_metrics` / `quality_gate_payload` / `evidence_gate` / `challenger_compare_summary` / `incumbent_candidate` / `optimization_context` / `promotion_decision`、history/result 的 `selection_fact` / `metadata` 等输入从显式 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`。
  - 将四个 completed payload helper 返回值收窄为 `JsonDict`；对外部 mapping 输入做浅拷贝，避免 helper 返回 payload 持有外部可变引用。
  - 补充 completed manifest stages/metrics 与 completed history/result 的合同测试，锁住字段顺序、路径字符串、metrics/selection/metadata/promotion/evidence payload 形状。
- 验证结果
  - Docker/app：`rl_training_runtime_metadata.py` 与 `rl_training_runtime_runs_extracted_tests.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime_finalize_helpers.py`、`rl_training_runtime_eval_flow_helpers.py` 与 `rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：completed manifest metadata/artifact/stages/metrics/history/result targeted `pytest` 通过，5 passed。
- 影响面确认
  - 不改变 completed manifest/history/result 的字段名、key 顺序、path 格式、metrics/evidence/promotion/bootstrap payload 或 artifact_id/run_id 口径。
  - 不改变模型 latest/history/manifest 指针、不改 artifact_store 写入策略、不改 registry 晋级、不改正式 scheduler/交易消费者、不改订单、仓位、资金、RL reward/observation/action。
- 当前效果
  - completed manifest stages/metrics/history/result payload helper 已不再暴露本批治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2602；`rl_training_runtime_metadata.py` 当前复查计数：52。
- 未治理项及原因
  - `_apply_completed_manifest_metadata()`、reward candidate overrides、algo overrides、训练 meta 入参等仍有显式动态类型；这些区域更靠近 manifest metadata 原地写入或训练参数覆盖，应继续按独立专项评估消费者与回滚方式后再治理。

### `rl_training_runtime_metadata.py` completed manifest metadata apply 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 completed manifest/runtime metadata 双写字段、evaluation alignment 镜像、training release context 镜像或 observation runtime consistency 修正语义的前提下，收窄 completed metadata apply helper 的类型边界。
- 治理内容
  - no-write 复查确认 `_apply_completed_manifest_metadata()` 只负责把训练完成态 metadata 写入 manifest/runtime 两个 payload，不触发 artifact 保存、registry 晋级、latest 指针切换、scheduler 消费或交易动作。
  - 将 `_apply_optimization_context_metadata()` 的 `target` 从 `dict[str, Any]` 收窄为 `MutableMapping[str, object]`，`optimization_context` 收窄为 `Mapping[str, object]`。
  - 将 `_apply_completed_manifest_metadata()` 的 `manifest_metadata` / `runtime_metadata` 收窄为 `MutableMapping[str, object]`，将 learning-fields、optimization、compatibility、compare、promotion、bootstrap decision 等输入收窄为只读 `Mapping[str, object]`。
  - 保持原有字段写入、浅拷贝、字符串化、bool/float 归一与返回同一 mapping 对象的行为。
- 验证结果
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime_runs_extracted_tests.py` 与 eval alignment bridge targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime_eval_flow_helpers.py`、`rl_training_runtime_finalize_helpers.py` 与 `rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：completed metadata 镜像、artifact 共享字段、periodic scratch challenger、eval alignment bridge、trader/window eval summary targeted `pytest` 通过，5 passed。
- 影响面确认
  - 不改变 `learned_fields_artifact_path`、`learning_fields_shadow`、`training_mode`、parent/incumbent artifact、optimization context、compatibility signature、compare summary/score、evaluation alignment、promotion/bootstrap decision 或 disable incumbent resolution 字段。
  - 不改变模型 latest/history/manifest 指针、不改 artifact_store 写入策略、不改 registry 晋级、不改正式 scheduler/交易消费者、不改订单、仓位、资金、RL reward/observation/action。
- 当前效果
  - completed manifest metadata apply helper 已不再暴露本批治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2590；`rl_training_runtime_metadata.py` 当前复查计数：40。
- 未治理项及原因
  - reward candidate overrides、algo overrides、训练 `meta` 入参、observation profile diag、fine selection policy 等仍有显式动态类型；其中 reward/algo override 靠近训练参数解析，后续应按独立专项治理，避免把类型收窄误变成参数语义变更。

### `rl_training_runtime_metadata.py` runtime contract / feature metadata / vector timing 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 observation profile 解析、env/action family 选择、fundamental/CYQ/stock behavior 开关、as_of_date fallback 或 completed vector timing 字段语义的前提下，继续收窄训练 runtime metadata 初始化边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_initialize_training_runtime_contract_metadata()`、`_resolve_trader_rl_training_runtime_paths()`、`_resolve_default_training_as_of_date()`、`_initialize_fundamental_runtime()`、`_initialize_cyq_feature_runtime()`、`_initialize_stock_behavior_feature_runtime()`、`_apply_observation_profile_effective_metadata()`、`_apply_completed_vector_runtime_timing_metadata()` 等 metadata/path/timing 外壳，不触碰 reward/algo 参数解析。
  - 将只读 `meta` / observation profile diag 输入收窄为 `Mapping[str, object]`，将会原地写入的 `meta` / `runtime_timing` / `runtime_metadata` 收窄为 `MutableMapping[str, object]`。
  - 对 nested `requested_switches`、`expected_switches`、override key list 做显式 JSON-like / string-list 收窄，避免 `.get()` 后直接链式读取。
  - 在 `rl_training_runtime.py` 的 distribution-risk requested switch 调用点补局部字典收窄，保持 runtime 调用语义不变。
  - 补充 runtime contract / feature metadata initializer 与 completed vector timing 合同测试；既有 as_of_date basic params 测试复用验证日期 fallback/explicit 语义。
- 验证结果
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime.py`、`rl_training_runtime_runs_extracted_tests.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime.py`、`rl_training_runtime_finalize_helpers.py` targeted `mypy` 通过。
  - Docker/app：runtime contract/feature metadata、completed vector timing、run receipt、as_of_date fallback/explicit targeted `pytest` 通过，5 passed。
- 影响面确认
  - 不改变 observation profile 规范化结果、env/action family 解析、fundamental/CYQ/stock behavior enable/disable 留痕、as_of_date source、runtime path、vector timing `baseline_compare_run_id` / `steps_per_sec` 字段。
  - 不改变模型 latest/history/manifest 指针、不改 artifact_store 写入策略、不改 registry 晋级、不改正式 scheduler/交易消费者、不改订单、仓位、资金、RL reward/observation/action。
- 当前效果
  - 本批 metadata/path/feature runtime/timing helper 已不再暴露本批治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2574；`rl_training_runtime_metadata.py` 当前复查计数：24。
- 未治理项及原因
  - 剩余 `rl_training_runtime_metadata.py` 动态类型主要集中在 reward candidate pack、reward/algo overrides、训练 basic params、fine selection policy、trader style profile、optimization context 等更靠近训练参数/风格/优化语义的区域；后续需要继续按独立专项治理，先看消费者和合同测试，不能为了计数直接改参数语义。

### `rl_training_runtime_metadata.py` basic params / fine selection / optimization payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 basic training params、fine selection policy、trader style profile、optimization context、vector consistency 字段语义的前提下，继续收窄非 reward/algo 的训练 metadata payload 边界。
- 治理内容
  - no-write 复查确认本批覆盖 `_resolve_trader_rl_training_basic_params()`、`_resolve_fine_selection_policy()`、`_build_trader_style_profile()`、`_resolve_optimization_context()`、`_remove_optimization_context_compare_baseline()`、`_update_observation_and_vector_env_consistency()` 等 payload/helper，不修改 reward candidate pack 或 algo override 校验逻辑。
  - 新增 `TraderTrainingBasicParams` 与 `FineSelectionPolicy` 两个 `TypedDict`，表达稳定字段结构。
  - 将 fine selection、style profile、optimization context 等只读输入收窄为 `Mapping[str, object]`，返回值收窄为 `TypedDict` 或 `JsonDict`。
  - 将 sector feature fallback 日期读取改为显式 JSON-like nested dict 收窄，避免 `.get()` 后直接链式读取。
  - 将 vector consistency metadata 默认 payload 转为普通 mutable dict 后写入，保持原地更新行为。
  - 补充 basic params/fine selection/style profile、optimization context/vector consistency 合同测试，并复用既有 optimization context 与 training schedule fine-selection 测试。
- 验证结果
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime.py`、`rl_training_runtime_training_flow_helpers.py`、相关测试 targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime.py`、`rl_training_runtime_training_flow_helpers.py` targeted `mypy` 通过。
  - Docker/app：basic params/fine selection/style profile、optimization context/vector consistency、remove baseline、baseline date backfill、training schedule fine-selection targeted `pytest` 通过，5 passed。
- 影响面确认
  - 不改变 window/seed/as_of_date/min_rows/device 默认值，不改变 fine selection ordered prefix 计算，不改变 style profile 字段口径，不改变 optimization context baseline 读取条件，不改变 vector consistency pass/fail 累积逻辑。
  - 不改变模型 latest/history/manifest 指针、不改 artifact_store 写入策略、不改 registry 晋级、不改正式 scheduler/交易消费者、不改订单、仓位、资金、RL reward/observation/action。
- 当前效果
  - 本批 basic params / fine selection / style profile / optimization context / vector consistency helper 已不再暴露本批治理范围内的显式 `dict[str, Any]` 边界。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2560；`rl_training_runtime_metadata.py` 当前复查计数：10。
- 未治理项及原因
  - `rl_training_runtime_metadata.py` 剩余动态类型集中在 `_REWARD_CANDIDATE_PACK_OVERRIDES`、`_apply_reward_candidate_pack_overrides()`、`_build_algo_override_contract()`、`_apply_algo_overrides()`；这些直接解释 reward/algo 参数，后续应单独专项治理，先补参数合同测试，再考虑收窄类型。

### `rl_training_runtime_metadata.py` reward/algo override 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 reward candidate pack 注入规则、reward effective 参数计算、algo override 白名单、接受/拒绝原因或正式训练默认值的前提下，收窄剩余 reward/algo 参数解释区的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_REWARD_CANDIDATE_PACK_OVERRIDES`、`_apply_reward_candidate_pack_overrides()`、`_initialize_reward_and_state_effective_metadata()`、`_build_algo_override_contract()`、`_apply_algo_overrides()` 的 payload/type 外壳。
  - 新增 `RewardCandidatePack`、`RewardCandidatePackApplication`、`RewardStateEffectiveMetadata`、`AlgoOverrideContract` 等 `TypedDict`，表达 pack、应用结果、reward effective state 和 override 留痕结构。
  - 将原地写入的 `meta` 收窄为 `MutableMapping[str, object]`，只读 algo/reward 输入收窄为 `Mapping[str, object]`，返回值收窄为 `TypedDict` 或 `JsonDict`。
  - 对 `reward_shaping_config`、float/int override 读取补显式类型判断，避免 `.get()` 后直接用动态对象转换，同时保持原有数值边界、白名单和拒绝原因不变。
- 验证结果
  - Docker/app：`rl_training_runtime_metadata.py` 与相关 reward/algo 测试 targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_metadata.py`、`rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：reward candidate pack、baseline reward shaping disabled、minimal algo overrides、forced-continue/algo override 合同 targeted `pytest` 通过。
  - `git diff --check` 通过。
- 影响面确认
  - 不改变 `optimization_lane`、`optimization_pack_id`、`target_trader` mismatch、`reward_shaping_config` 注入、`algo_overrides` 白名单、`accepted_overrides`、`rejected_overrides`、`summary_line` 或 reward effective 参数字段。
  - 不改变模型 latest/history/manifest 指针、不改 artifact_store 写入策略、不改 registry 晋级、不改正式 scheduler/交易消费者、不改订单、仓位、资金、RL reward/observation/action。
- 当前效果
  - `rl_training_runtime_metadata.py` 显式 `dict[str, Any]` 已降为 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2556。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`；`zservices` 其他文件仍有大量动态边界，后续应继续按正式交易关键链路优先、消费者清楚、测试可验证的专项节奏治理。

### `stock_selection_lgbm_ranker_ssot_dataset_service.py` feature coverage gate 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 SSOT ranker 样本生成、特征计算、label、split 或 LGBM 训练语义的前提下，收窄新增特征覆盖率门禁的报告 payload 类型边界。
- 治理内容
  - no-write 复查确认 `evaluate_new_feature_coverage_gate()` 只负责统计新增特征 non-NaN 覆盖率、区分 gated/skipped/unregistered/failing 特征，并把结果写入训练数据质量报告。
  - 新增 `FeatureCoverageGateResult`、`SkippedNewFeaturePayload`、`FailingNewFeaturePayload` 等 `TypedDict`，表达门禁报告结构。
  - 将 `feature_supply_registry` 从嵌套 `dict[str, Any]` 收窄为只读 `Mapping[str, Mapping[str, object]]`。
  - 将 `_dict_str_any()` 收窄为 `JsonDict`，将未消费的动态 list helper 返回收窄为 `list[object]`。
- 验证结果
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service.py` 与 feature coverage gate 测试 targeted `ruff` 通过。
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service.py`、`lgbm_training_runtime_ranker_config.py` targeted `mypy` 通过。
  - Docker/app：`tests/unit/zservices/training/test_feature_coverage_gate.py` targeted `pytest` 通过，3 passed。
- 影响面确认
  - 不改变 `calc_feature_non_nan_ratio_by_col()` 计算方式、不改变 `min_non_nan_ratio` 边界、不改变 active/candidate feature skip 规则、不改变 failing feature 输出字段。
  - 不改变模型 latest/history/manifest 指针、不改 LGBM 训练参数、不改样本构造主循环、不改正式 scheduler/交易消费者、不改订单、仓位、资金。
- 当前效果
  - `stock_selection_lgbm_ranker_ssot_dataset_service.py` 显式 `dict[str, Any]` 当前复查计数：103。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2551。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 SSOT 样本扫描主循环、feature row、stats 累积与多版本特征构造函数；这些直接影响训练样本形状，后续应继续按更小的 payload/helper 专项推进，不为计数直接重写主循环。

### `trading_plan_generation_shared.py` training evidence summary 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变正式交易计划生成、仓位、订单、风控、governance 或 artifact 路径语义的前提下，收窄训练证据摘要 helper 的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `summarize_bucket_action_usage()`、`summarize_bucket_contract()`、`summarize_action_space_identity()`、`summarize_registry_write_gate()`、`summarize_risk_response_diagnostics()`、`summarize_buy_execution_diagnostics()`、`summarize_cash_reserve_diagnostics()`、`summarize_sell_execution_diagnostics()` 等 facts-only summary helper。
  - 新增本文件局部 `JsonDict`，将只读输入从 `dict[str, Any]` 收窄为 `Mapping[str, object]`，将 summary 返回收窄为 `JsonDict`。
  - 将 `dict_or_empty()` / `list_or_empty()` 的返回类型收窄为 `JsonDict` / `list[object]`，保持原来对真实 `dict` / `list` 的返回行为。
  - 对受影响的 `int()` / `float()` 读取点改用已有 `safe_int()` / `try_float_or_none()`，保留坏值回退行为。
- 验证结果
  - Docker/app：`trading_plan_generation_shared.py`、`trading_plan_generation_service_trader_signals_snapshot.py` 与 summary 测试 targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_shared.py`、`trading_plan_generation_service_trader_signals_snapshot.py` targeted `mypy` 通过。
  - Docker/app：D1 observation summary、registry stale baseline、registry missing baseline targeted `pytest` 通过。
- 影响面确认
  - 不改变 action-space、bucket、registry gate、risk response、buy/cash/sell execution 摘要字段名和取值口径。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_shared.py` 显式 `dict[str, Any]` 当前复查计数：91。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2535。
- 未治理项及原因
  - 本文件剩余动态类型集中在正式计划 artifact、plan metadata、account recovery evidence、sector reentry evidence、governed/full plan payload 等更靠近正式交易计划主链的区域；后续仍应优先选只读 evidence/payload helper 小专项，避免为计数重写正式计划主链。

### `trading_plan_generation_shared.py` reentry/governance evidence 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 reentry governance 判断阈值、账户恢复证据、板块再入场证据、市场恢复证据或 governed plan cap factor 语义的前提下，继续收窄正式计划共享层的只读 evidence helper 类型边界。
- 治理内容
  - no-write 复查确认本批覆盖 `snapshot_positions_symbol_count()`、`extract_cost_price_by_symbol_from_account_config()`、`load_recent_account_recovery_evidence()`、`load_sector_reentry_evidence_from_snapshot()`、`evaluate_market_recovery_evidence()`、`resolve_governance_cap_factor()`、`should_build_governed_plan_artifact()`。
  - 将只读输入从 `dict[str, Any]` 收窄为 `Mapping[str, object]`，将 evidence payload 返回收窄为 `JsonDict`。
  - 对 `positions_symbol_count`、`trailing_flat_days`、`selection_count`、`cap_factor` 等读取点使用显式安全转换；保留旧语义中数字 `0` cap factor 回退为 `1.0`、字符串 `"0"` 可解析为 `0.0` 的兼容行为。
- 验证结果
  - Docker/app：`trading_plan_generation_shared.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_shared.py` targeted `mypy` 通过。
  - Docker/app：account recovery、sector reentry、market recovery、numeric helpers、governance cap factor targeted `pytest` 通过，5 passed。
- 影响面确认
  - 不改变 account snapshot history 读取路径、不改变 reentry evidence tier/reason 阈值、不改变 market behavior gate 接入、不改变 governed plan artifact 判断。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_shared.py` 显式 `dict[str, Any]` 当前复查计数：78。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2522。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 plan metadata/full plan artifact 构造、write output、stock selector/rl metadata 读取、signals/plan summary 等正式计划 payload 区域；后续仍应按 artifact/readout/helper 小专项推进，避免直接重写正式计划主链。

### `trading_plan_generation_shared.py` plan shell/readout helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变正式计划生成算法、订单裁决、仓位、资金、artifact 写盘路径或 scheduler 消费语义的前提下，收窄计划外壳与只读 readout/helper 的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `build_trading_plan_result()`、`build_success_trading_plan_result()`、`describe_workflow_plan_file()`、`try_read_json_dict()`、`try_load_json()`、`find_stock_selector_registry_entry()`、`load_stock_selection_plan_metadata()`、`build_signals_summary()`、`build_plan_summary()`、`extract_stock_selection_snapshot_path()`、`extract_excluded_symbols_from_plan_inputs_payload()`、`attach_snapshot_universe_exclusions_to_plan_diagnostics()` 等外壳/readout/helper。
  - 将只读输入从 `dict[str, Any]` 收窄为 `Mapping[str, object]` / `Sequence[Mapping[str, object]]`，将 JSON-like 返回值收窄为 `JsonDict`。
  - 对订单金额、signal target position 等动态数值读取改用已有 `safe_float()`，保留坏值回退为 0 的原行为。
  - 保留 `attach_contract_validation()` 等原地写入正式 plan artifact 的可变边界不动，避免为计数触碰正式 artifact 主链。
- 验证结果
  - Docker/app：`trading_plan_generation_shared.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_shared.py` targeted `mypy` 通过。
  - Docker/app：plan file semantics、universe exclusions attach、plan shell/facade targeted `pytest` 通过，20 passed。
- 影响面确认
  - 不改变 workflow plan file role/sort/display 口径、不改变空/坏 JSON 读取回退、不改变 stock selector registry entry 匹配、不改变 signals/plan summary 字段、不改变 excluded symbols 解析和 universe exclusions attach 的不覆盖语义。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_shared.py` 显式 `dict[str, Any]` 当前复查计数：60。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2504。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 `build_plan_metadata()`、`load_plan_artifact_metadata()`、`build_official_full_plan()`、`build_governed_full_plan()`、`write_plan_json()`、`attach_contract_validation()`、RL runtime metadata 和 snapshot filtering 等更贴近正式 plan artifact 构造/写入/校验的区域；后续仍应按独立 artifact/payload/helper 专项治理，不为数字直接重写正式主链。

### `rl_training_runtime_eval.py` eval readout payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 eval episode 运行、env reset/step、model predict、reward、observation、action、promotion/registry gate 或模型产物写入语义的前提下，收窄 RL eval 只读汇总 payload 的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_mean_eval_metric()`、`_quantile_eval_metric()`、`_build_rolling_20d_profitability_after_fee_payload()`、`_normalize_rolling_20d_profitability_after_fee_summary()`、`_build_position_holding_days_payload()`、`_estimate_executed_trade_fees_rate_only()`、`_estimate_executed_trade_fees_reward()`、`_extract_eval_info_symbols_and_trades()`、`_extract_eval_info_trades_and_update_symbols()`、`_record_eval_episode_completion()`、`_build_eval_action_rate_summary()`、`_build_eval_symbol_maps()`、`_build_eval_summary_payload()`、`_build_empty_eval_risk_response_diagnostics()`、`_build_empty_eval_result_payload()` 等 facts-only/readout helper。
  - 新增本文件局部 `JsonDict` / `JsonRows`，将 eval metrics、trade rows、info payload、action count、symbol map 输入从 `list[dict[str, Any]]` / `dict[str, Any]` 收窄为 `Sequence[Mapping[str, object]]` / `Mapping[str, object]`，将 JSON-like 返回值收窄为 `JsonDict` / `JsonRows`。
  - 对均值/分位数读取复用 `_float_or_none()`，对 `errors` / `notes` 增加 `_list_or_empty()`，保留坏值跳过和空列表回退语义。
  - 保留 trade fee、step diagnostics、action usage、runtime timing metadata 等更靠近训练运行状态或原地写入的动态边界不动，避免为计数触碰训练主链。
- 验证结果
  - Docker/app：`rl_training_runtime_eval.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_eval.py` targeted `mypy` 通过。
  - Docker/app：eval compare summary、rolling 20d payload、rolling summary normalize targeted `pytest` 通过，5 passed。
  - `git diff --check` 通过。
- 影响面确认
  - 不改变 rolling 20d 计算窗口、daily profitability path 读取、profitability-after-fee fallback、turnover cost fallback、holding-days 分位数、fee estimate 费率假设、trade/info 提取、action-rate summary、symbol-map fallback、空 eval result 字段或风险响应空 payload 字段。
  - 不改变模型 latest/history/manifest 指针、不改训练 reward/observation/action、不改 env 执行、不改正式 scheduler/交易消费者、不改订单、仓位、资金。
- 当前效果
  - `rl_training_runtime_eval.py` 显式 `dict[str, Any]` 当前复查计数：83。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2481。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 fee diagnostics、trade diagnostics、action usage、step info diagnostics、eval result context、cost diagnostics 与最终 summary 组装；这些区域更靠近训练运行过程和诊断状态累计，后续应继续按独立专项治理，先补或复用 targeted tests，不为计数直接重写 eval 主链。

### `rl_training_runtime_eval.py` risk/action usage diagnostics 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 RL eval episode 运行、env reset/step、model predict、reward、observation、action、registry/manifest 或模型产物写入语义的前提下，继续收窄 risk response 与 action usage 只读诊断 helper 的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_build_eval_risk_response_diagnostics()`、`_build_bucket_action_usage_summary()`、`_build_continuous_action_usage_summary()` 三个只读诊断汇总 helper。
  - 将 `metrics_list`、`bucket_action_counts` 等动态输入从 `list[dict[str, Any]]` / `dict[str, Any]` 收窄为 `Sequence[Mapping[str, object]]` / `Mapping[str, object]`，将 JSON-like 返回值收窄为 `JsonDict` / `JsonDict | None`。
  - 对 seen/de-risk/holding/adding 计数与 bucket count 读取改用 `_int_or_default()`，对 `avg_de_risk_ratio` 改用 `_float_or_none()`，保留坏值按 0 或跳过的原有防御语义。
  - 保留 eval action diagnostics 主组装、step diagnostics、trade diagnostics、fee diagnostics、cost diagnostics 与最终 summary payload 等更贴近训练运行状态的动态边界不动。
- 验证结果
  - Docker/app：`rl_training_runtime_eval.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_eval.py` targeted `mypy` 通过。
  - Docker/app：eval compare summary、rolling 20d payload、rolling summary normalize targeted `pytest` 通过，4 passed。
  - 曾尝试包含 `test_rl_training_runtime_runs.py` 的更宽 RL runtime targeted pytest；该路径触发训练 fixture / StockPoolManager / APScheduler 重路径并超时，本批未将该超时作为代码失败处理，改用直接覆盖本批 helper 消费链的窄测试验证。
- 影响面确认
  - 不改变 risk response by-signal 输出字段、不改变 bucket action count/rate/edge saturation 计算口径、不改变 continuous action boundary rate 与 average target position 计算口径。
  - 不改变模型 latest/history/manifest 指针、不改训练 reward/observation/action、不改 env 执行、不改正式 scheduler/交易消费者、不改订单、仓位、资金。
- 当前效果
  - `rl_training_runtime_eval.py` 显式 `dict[str, Any]` 当前复查计数：78。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2340。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 fee diagnostics、trade diagnostics、step info diagnostics、eval action diagnostics 主组装、cost diagnostics、eval result context 与最终 summary 组装；这些区域更靠近训练运行过程和状态累计，后续仍应按独立 helper/diagnostics 小专项推进，不建议一次性重写 eval 主链。

### `trading_plan_offline_evaluation_service.py` JSON/readout helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变离线评估执行、撮合模拟、portfolio/trade history 主循环、正式交易计划语义或 scheduler 消费语义的前提下，收窄 offline eval JSON 壳层与只读 readout/helper 的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_dict_or_empty()`、`_list_or_empty()`、`_extract_engine_facts()`、`_build_rolling_20d_profitability_from_daily_returns()`、`_load_account_epoch()`、`_resolve_epoch_reset_day()`、`_safe_write_json()`、`_try_read_json_dict()`、`_build_execution_snapshot()`、`_signals_summary_for_day()`、`_signals_summary_for_window()`、`_extract_signals_list()`、`_extract_orders_list()` 等 JSON/readout/helper。
  - 新增本文件局部 `JsonDict` / `JsonRows`，将只读输入从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 `Mapping[str, object]` / `Sequence[Mapping[str, object]]`，将 JSON-like 返回值收窄为 `JsonDict` / `JsonRows`。
  - 对 cash event、seat cash guard、signal target position 等动态数值读取复用 `_float_or_none()`，保留坏值回退为 0 或跳过的原行为。
  - 保留离线评估执行循环、订单/交易/组合历史构造、execution meta、policy tuning、ledger 写入等更靠近业务执行状态的动态边界不动，避免为计数触碰主链。
- 验证结果
  - Docker/app：`trading_plan_offline_evaluation_service.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_offline_evaluation_service.py` targeted `mypy` 通过。
  - Docker/app：offline evaluation pandera 与 offline evaluation service targeted `pytest` 通过，18 passed。
  - `git diff --check` 通过。
- 影响面确认
  - 不改变 rolling 20d profitability 计算、account epoch 读取字段、JSON 读写路径、execution snapshot 字段、signal concentration summary、signals/orders 提取字段或 cash event/seat cash guard 的数值语义。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_offline_evaluation_service.py` 显式 `dict[str, Any]` 当前复查计数：78。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2466。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在窗口计划诊断、plan payload 解析、execution owner snapshots、portfolio/trade/order history、ledger append、policy tuning 和离线评估主结果组装；这些区域更靠近回放评估业务状态，后续应继续按独立 helper/report 专项推进，不为数字直接重写离线评估主链。

### `trading_plan_offline_evaluation_service.py` window diagnostics/precheck 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变离线评估执行、纸面回放、订单/成交/组合历史、正式交易计划语义或 scheduler 消费语义的前提下，收窄窗口诊断、计划覆盖诊断、生成预检查、owner/readout 和 cost/context helper 的 JSON-like 类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_load_cash_events_by_date()`、`_build_window_end_plan_diagnostics_snapshot()`、`_build_window_end_plan_input_consistency_snapshot()`、`_resolve_window_end_day_from_plan_dirs()`、`should_generate_new_offline_eval()`、`_build_plan_fs_diagnostics()`、`_build_trader_plan_export_history_diagnostics()`、`_build_execution_day_owner_snapshots()`、`_extract_trader_evidence()`、`_signals_to_engine_format()`、`_build_signal_owner_snapshots()`、`_extract_cost_model_from_plan_payload()`、`_build_paper_fill_source_context()` 等 facts-only/readout/precheck/helper。
  - 将 cash events、window_end plan diagnostics、plan input consistency、window_end resolution diag、offline eval precheck、plan filesystem diagnostics、trader_plan_export history diagnostics、owner snapshots、trader evidence fallback、signals-to-engine 转换、cost model 读取、paper fill source context 返回从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 `JsonDict` / `JsonRows` / `Mapping[...]` / `Sequence[...]`。
  - 对 `executable_orders` 的 h3 attribution 补字段先用 `_dict_or_empty()` 收窄，再写回 `kept_diag`，避免在 `object` 上做嵌套写入。
  - 复查时发现 `_build_official_order_based_paper_replay()` 更靠近纸面回放主流程，已主动撤回该签名收窄，保持本批不触碰主链。
- 验证结果
  - Docker/app：`trading_plan_offline_evaluation_service.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_offline_evaluation_service.py` targeted `mypy` 通过。
  - Docker/app：window-end plan diagnostics、weekly dedupe、offline evaluation service targeted `pytest` 通过，31 passed。
  - Docker/app：plan coverage diagnostics、window-end plan diagnostics、offline evaluation service targeted `pytest` 通过，24 passed。
  - Docker/app：offline eval execution diagnostics orders、offline evaluation service、execution diagnostics targeted `pytest` 通过，23 passed。
  - Docker/app：offline eval cost model、paper trading fill ingest、offline evaluation service targeted `pytest` 通过，24 passed。
- 影响面确认
  - 不改变 cash event 读取金额、不改变窗口末日计划诊断字段、不改变 plan input stale/missing 判定、不改变最新交易日选择、不改变是否生成新 offline eval 的判断、不改变 plan coverage bucket 口径、trader_plan_export history 状态统计、owner attribution、signals-to-engine 权重过滤、trader evidence fallback 字段、cost model 优先级或 paper fill source block reason。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_offline_evaluation_service.py` 显式 `dict[str, Any]` 当前复查计数：47。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2345。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 trade fill extraction、paper replay、ledger append、policy tuning、plan payload 解析和主报告组装；这些区域更靠近回放执行状态，后续仍应按 helper/report 小专项推进，不建议一次性重写主链。

### `trading_plan_offline_evaluation_service_report_generators.py` report gate/Pandera rows 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变离线评估执行、纸面回放、交易政策调参、订单/成交/组合历史或正式 scheduler 消费语义的前提下，收窄 report generator 前段只读 helper 的 JSON-like 类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_dict_or_empty()`、`_build_effective_fair25d_evidence_gate()`、`_apply_effective_fair25d_evidence_gate()`、`_build_insufficient_25d_metrics()`、`_block_25d_section_when_effective_evidence_insufficient()`、`_snapshot_has_positive_positions()`、`_resolve_initial_snapshot_ignore_reason()`、`_build_offline_eval_result_rows()`、`_emit_offline_eval_pandera_alert()` 以及少量因 `_dict_or_empty()` 返回收窄暴露出的安全数值读取点。
  - 新增本文件局部 `JsonDict` / `JsonRows`，将 25d evidence gate、初始账户快照判断、Pandera result rows 的输入从 `dict[str, Any]` 收窄为 `Mapping[str, object]`，将 JSON-like 返回值收窄为 `JsonDict` / `JsonRows`。
  - 对 Pandera row、plan coverage hints、arbitration weight delta、policy tuning score 中的动态数字读取改用已有 `_int_or_zero()` / `_safe_float_for_snapshot_seed()`，保留坏值回退为 0 的防御语义。
  - 保留 paper replay 主循环、portfolio/trade/order history、policy tuning 回放主体和最终报告大 payload 动态边界不动，避免为计数重写 offline eval 主链。
- 验证结果
  - Docker/app：`trading_plan_offline_evaluation_service_report_generators.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_offline_evaluation_service_report_generators.py` targeted `mypy` 通过。
  - Docker/app：offline eval Pandera、paper trading initial account snapshot、Team Gate policy effective-25d targeted `pytest` 通过，11 passed。
- 影响面确认
  - 不改变 effective 25d evidence status/reason/threshold 字段，不改变 initial account snapshot ignore reason，不改变 Pandera warning-only/fail-fast 接线，不改变 policy tuning 正常数值输入下的 score 公式。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_offline_evaluation_service_report_generators.py` 显式 `dict[str, Any]` 当前复查计数：39。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2326。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 paper replay 主循环、signals_by_date/execution_meta_by_date、portfolio/trade/order history、policy tuning 批量回放、final report payload 和 best_row/result rows；这些区域更靠近回放执行状态和正式评估报告主体，后续仍应按独立 helper/report 小专项推进，不建议一次性大改。

### `trading_plan_offline_evaluation_service_execution_diagnostics.py` shrink/readout helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变离线评估执行、订单/成交历史、资金、仓位或正式 scheduler 消费语义的前提下，收窄 execution diagnostics 的 facts-only shrink/readout helper 类型边界。
- 治理内容
  - no-write 复查确认本批覆盖 `_as_dict()`、`_as_list()`、`shrink_candidate_pool_exclusions()`、`shrink_executable_orders()`、`shrink_position_sizing_preview()`、`shrink_trade_gate_fact()`、`build_reduce_summary_from_plan_payload()`、`build_explicit_sell_summary_from_plan_payload()`、`build_h3_order_attribution_summary_from_plan_payload()`、`build_order_change_attribution_summary_from_plan_payload()`、`shrink_seat_state_action_summary()`、`build_order_policy_scope_summary_from_plan_payload()`、`shrink_team_seat_budget()`、`shrink_team_account_exposure()`、`_compute_cash_utilization()`、`_build_backtest_validity()`、`_build_hints()` 等 facts-only helper。
  - 新增本文件局部 `JsonDict` 与 `_int_or_zero()`，将 shrink/readout/helper 返回从 `dict[str, Any]` 收窄为 `JsonDict`，动态输入按 `Mapping[str, object]` 读取。
  - 将 reduce/explicit sell/H3/order policy、shared/crowded/performance horizon、same-symbol/crowded exposure、delisting/adjustment 计数等旧的 `int(object)` / `float(object)` 改为 `_int_or_zero()` / `_try_float()` 显式收窄，保留坏值回退为 0 的原有防御语义。
  - 保留 `extract_execution_diagnostics()` 主入口、`signals_by_date`、`order_history` rejected sample 等更贴近订单/成交/信号窗口主组装的动态边界不动。
- 验证结果
  - Docker/app：`trading_plan_offline_evaluation_service_execution_diagnostics.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_offline_evaluation_service_execution_diagnostics.py` targeted `mypy` 通过。
  - Docker/app：offline eval window diagnostics 与 offline evaluation service targeted `pytest` 通过，11 passed。
- 影响面确认
  - 不改变 candidate pool exclusions、executable orders、position sizing preview、trade gate fact、reduce/explicit sell/H3 attribution、order change attribution、seat state action、order policy scope、seat budget、team exposure、cash utilization、backtest validity/hints 的输出字段和计数口径；只把动态 JSON 读取显式收窄。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_offline_evaluation_service_execution_diagnostics.py` 显式 `dict[str, Any]` 当前复查计数：4。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2294。
- 未治理项及原因
  - 本文件剩余动态类型只集中在 `extract_execution_diagnostics()` 主入口、`signals_by_date` 入参、返回主 payload 和 rejected order sample；这些区域是执行诊断主体，后续应单独设计主入口 TypedDict/Protocol，不建议在本批为清零直接改完整执行诊断主链。

### `stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py` scan support context 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 LGBM ranker 数据集构建、特征列、样本过滤、tradability filter、训练产物或模型 latest/history/manifest 的前提下，收窄 stock-selection LGBM scan helper 的 JSON/row-map/support-context 类型边界。
- 治理内容
  - no-write 复查确认本批覆盖 `_read_structure_intent_report()`、`_load_structure_intent_symbol_readout_by_date()`、`_series_to_str_key_dict()`、`_frame_row_map_by_date()`、`_dataframe_index_map()`、`_load_dataset_support_context()`、`_load_daily_auxiliary_context()` 这些准备/读取 helper。
  - 新增本文件局部 `JsonDict` / `JsonRowMap` / `StructureIntentReadoutMap`，将 JSON 读取、DataFrame row map、market/sector/structure-intent support context、daily auxiliary context 从显式 `dict[str, Any]` 收窄为 JSON-like 类型。
  - 将动态输入读取从 `dict` 判断扩展为 `Mapping`，读取后复制成普通 `dict`，保持后续调用方仍收到可变 JSON-like payload。
  - 保留主服务里的特征解析、样本构建、label 构造、scan 主循环和模型训练相关边界不动。
- 验证结果
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py` targeted `ruff` 通过。
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py` targeted `mypy` 通过。
  - Docker/app：structure-intent readout 与 dynamic exec guard targeted `pytest` 通过，5 passed。
- 影响面确认
  - 不改变 structure-intent research-only/formal_use_allowed 过滤，不改变 row map key 生成，不改变 support context 字段，不改变 daily auxiliary context 返回字段，不改变 LGBM 数据集构建语义。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2272。
- 未治理项及原因
  - 本 helper 文件已无显式 `dict[str, Any]`。stock-selection LGBM 主服务仍有大量动态类型，主要集中在特征解析、样本构建、snapshot read diagnostics 和训练数据主循环；后续应继续按“读取/诊断 helper”和“特征解析 helper”分批治理，不建议一次性重写 dataset 主链。

### `stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py` support context TypedDict/Protocol 契约专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 LGBM ranker 数据集构建、feature version、样本过滤、label、split、训练产物或模型 latest/history/manifest 的前提下，把 scan helper 生产的 support context / daily auxiliary context 从“JsonDict 里装 object”明确为 producer-consumer TypedDict 契约。
- 治理内容
  - no-write 复查确认上一轮直接在主服务里收窄会把 mypy 问题牵到训练样本主循环；因此本批先治理生产者契约，不在主循环里批量 cast。
  - 新增 `_DatasetSupportContext` / `_DailyAuxiliaryContext` 两个内部 `TypedDict`，明确 `sector_provider`、`stock_behavior_provider`、`fina_provider`、market/sector row map、structure-intent readout、daily maps、sector feature map、tradability kept set 等字段类型。
  - 新增 `_SectorFeatureLike`、扩展 `_SectorProviderLike`，把主服务实际只读的 sector feature 属性和 provider 方法写成 Protocol 契约。
  - 保持 `_load_dataset_support_context()`、`_load_daily_auxiliary_context()` 的字段名、返回字段和调用点不变，只让类型系统理解这些字段。
- 验证结果
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py` + `stock_selection_lgbm_ranker_ssot_dataset_service.py` targeted `ruff` 通过。
  - Docker/app：上述两个文件 targeted `mypy` 通过。
  - Docker/app：shared scan / sector batch lookup / snapshot retry targeted `pytest` 通过，3 passed。
- 影响面确认
  - 不改变 support context 字段、不改变 daily auxiliary context 字段、不改变 sector feature batch lookup、不改变 snapshot retry、不改变 tradability filter、不改变 feature 公式或训练数据主循环。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - 本批属于契约补强，显式 `dict[str, Any]` 数量不下降；`zservices` 全体显式 `dict[str, Any]` 当前复查计数仍为 2257。
  - 新增 2 个和本接口直接相关的 `TypedDict`，并使主 dataset 服务在 support context / daily auxiliary context 消费链上通过 targeted mypy。
- 未治理项及原因
  - `stock_selection_lgbm_ranker_ssot_dataset_service.py` 仍有 103 处显式 `dict[str, Any]`，主要集中在特征计算函数签名、stats/progress payload、主扫描 group rows。下一批可在本契约基础上治理前段 snapshot/read diagnostics 或 stats/profile helper；不建议直接机械改训练样本主循环。

### `promotion_evidence_service.py` JSON/gate helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变晋升/切换建议、paper feedback gate、raw snapshot coverage gate、execution sanity、profitability gate 或正式交易行为的前提下，收窄 promotion evidence 的 JSON 壳层、前置 gate helper 和只读统计 helper 类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_safe_write_json()`、`_try_read_json_dict()`、`_dict_or_empty()`、`_list_or_empty()`、`_batch_request_purposes()`、`_formal_batch_priority()`、`_read_raw_snapshot_coverage_gate()`、`_read_required_open_day_gap_repair_gate()`、`_read_paper_trading_feedback_gate()`、`_sorted_top_counts()`、`_aggregate_rejection_reason_categories()` 及少量调用点。
  - 将 JSON-like helper 从显式 `dict[str, Any]` 收窄为 `Mapping[str, object]` / `JsonDict` / `JsonRows`，并对拒单原因计数增加 `_int_counts_from_mapping()`，先把动态 JSON 计数转换成 `dict[str, int]` 再统计。
  - 将 profitability gate 的 `weeks` 动态 payload 先过滤成 `JsonRows`，并用 `_safe_float()` / `_safe_int()` 读取尾部均值、交易次数和 paper/raw gate 数值，保留坏值跳过或回退语义。
  - 保留主报告 payload、history reports、recommendation、weekly evidence sources 等更大范围动态 JSON 组装边界不动，避免为了计数重写晋升证据主报告。
- 验证结果
  - Docker/app：`promotion_evidence_service.py` targeted `ruff` 通过。
  - Docker/app：`promotion_evidence_service.py` targeted `mypy` 通过。
  - Docker/app：promotion evidence service targeted `pytest` 通过，35 passed。
- 影响面确认
  - 不改变 promotion evidence latest/history 写盘路径、不改变 blocker/recommendation 字段、不改变拒单原因分类、不改变 paper feedback / raw snapshot / required open day gap 读取口径、不改变 profitability gate 阈值或 advisory 语义。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `promotion_evidence_service.py` 显式 `dict[str, Any]` 当前复查计数：79。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2455。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在主报告 payload、history report 聚合、recommendation、weekly evidence sources、trader evidence window 和大块结果组装；这些区域字段多、消费者明确，后续应继续按 readout/helper 小专项治理，不建议一次性大改晋升证据主报告。

### `promotion_evidence_service.py` offline-eval report/readout helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 promotion evidence 晋升/切换建议、offline-eval 结果读取、execution sanity 判断、held-add 多窗口摘要或 profitability gate 业务语义的前提下，继续收窄历史报告与只读 readout helper 的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_pick_metrics()`、`_extract_metrics()`、`_extract_eq_metrics()`、`_extract_execution_diagnostics()`、`_compute_execution_sanity()`、`_select_latest_reports_by_window_end()`、`_summarize_held_add_compare_windows()`、`_compute_execution_sanity_calibration()` 等 offline-eval report/readout helper。
  - 将 results/report 输入从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 `Mapping[str, object]` / `Sequence[Mapping[str, object]]`，将 helper 返回收窄为 `JsonDict` / `JsonRows`。
  - 对历史报告去重、held-add 多窗口摘要、execution sanity calibration 统一先把 report 行复制成 JSON-like dict，再继续沿用原排序、字段读取和统计逻辑。
  - 保留主报告输出、trader gate 组装、recommendation、weekly evidence sources 和最终 write payload 等大块动态边界不动，避免为了计数重写晋升证据主报告。
- 验证结果
  - Docker/app：`promotion_evidence_service.py` targeted `ruff` 通过。
  - Docker/app：`promotion_evidence_service.py` targeted `mypy` 通过。
  - Docker/app：promotion evidence service targeted `pytest` 通过，35 passed。
- 影响面确认
  - 不改变 metrics 选择顺序、不改变 latest window 去重规则、不改变 held-add 多窗口 ready/positive 计数、不改变 execution sanity status/reason 阈值、不改变拒单原因聚合、不改变 profitability gate 输出字段。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `promotion_evidence_service.py` 显式 `dict[str, Any]` 当前复查计数：59。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2435。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 stock-selection quality reference、trader gate 输出、main report/final recommendation、history reports 与最终 payload 组装；后续仍可继续按“一个 helper 群一批”的方式推进，不建议跨到正式计划/训练主链做大范围重写。

### `promotion_evidence_service.py` stock-selection/RL gate readout 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 promotion evidence 晋升/切换建议、stock-selection quality 参考读法、paper-equivalent release gate、RL registry gate 或正式交易行为的前提下，继续收窄只读证据 helper 的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_read_paper_equivalent_release_evidence_gate()`、`_load_optional_json_dict()`、`_build_stock_selection_quality_reference()`、`_extract_stock_selection_window_summary()`、`_weighted_metric_from_map()`、`_build_stock_selection_adopt_priority_reference()`、`_build_registry_write_gate_summary_line()`、`_read_rl_registry_gate_facts()` 等 readout/helper。
  - 将 JSON 读取、stock-selection quality reference、加权指标、RL registry gate facts 的入参/返回从 `dict[str, Any]` 收窄为 `Mapping[str, object]` / `Sequence[str]` / `JsonDict` / `JsonRows`。
  - 对 weighted top10 排序、paper-equivalent days/coverage 和 stock-selection path 展示使用 `_safe_float()` / `_safe_int()` / `_dict_or_empty()` 显式收窄，保留坏值回退语义。
  - 保留 trader gate 输出、main report/final recommendation、history reports 和最终 payload 组装不动，避免为了计数重写晋升证据主报告。
- 验证结果
  - Docker/app：`promotion_evidence_service.py` targeted `ruff` 通过。
  - Docker/app：`promotion_evidence_service.py` targeted `mypy` 通过。
  - Docker/app：promotion evidence service targeted `pytest` 通过，35 passed。
- 影响面确认
  - 不改变 stock-selection quality 读取路径、不改变 preferred horizon 选择、不改变 adopt priority 排序语义、不改变 paper-equivalent gate 放行条件、不改变 RL registry gate 日期/stale/allowed/blocked 读法。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `promotion_evidence_service.py` 显式 `dict[str, Any]` 当前复查计数：44。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2420。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 trader held-add gate facade、weekly evidence source/profitability gate、main report/final recommendation 与最终 payload 组装；仍可继续按小专项治理，但不建议一次性改动最终主报告结构。

### `promotion_evidence_service.py` held-add gate facade 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 explorer/trend/opportunistic held-add gate 的分支判断、风险阈值、样本门槛、project compare 或输出字段的前提下，收窄 held-add gate facade/readout 的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_build_trader_held_add_gate()`、`_build_explorer_held_add_gate()`、`_build_trend_held_add_gate()`、`_build_opportunistic_held_add_gate()` 这组 facts-only gate facade。
  - 将 results、weekly evidence sources、recommendation、execution sanity、trader evidence、history reports 的入参从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 `Mapping[str, object]` / `Sequence[Mapping[str, object]]`，返回值收窄为 `JsonDict`。
  - 对 weekly evidence 计数字段使用 `_safe_int()` 显式收窄，保留坏值按 0 处理的原行为。
- 验证结果
  - Docker/app：`promotion_evidence_service.py` targeted `ruff` 通过。
  - Docker/app：`promotion_evidence_service.py` targeted `mypy` 通过。
  - Docker/app：promotion evidence service targeted `pytest` 通过，35 passed。
- 影响面确认
  - 不改变 held-add gate 的 `defer` / `fail` / `pass` 分支、不改变 risk/business compare 判断、不改变 sample gate、不改变输出字段或下游 UI/readout 消费。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `promotion_evidence_service.py` 显式 `dict[str, Any]` 当前复查计数：16。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2392。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 `_iter_offline_eval_history_reports()`、`_evidence_mode_of_offline_eval_report()`、`_summarize_weekly_evidence_sources()`、`_compute_profitability_gate()` 以及 `generate_promotion_evidence_report()` 最终 report payload；前四者可继续小批治理，最终主报告 payload 不建议一次性重写。

### `promotion_evidence_service.py` history/profitability/main payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 promotion evidence 主报告字段、history 去重、weekly evidence source 统计、profitability soft gate 或写盘路径的前提下，收窄本文件最后一批 JSON-like 类型边界。
- 治理内容
  - no-write 复查确认本批覆盖 `_iter_offline_eval_history_reports()`、`_evidence_mode_of_offline_eval_report()`、`_summarize_weekly_evidence_sources()`、`_compute_profitability_gate()` 以及 `generate_promotion_evidence_report()` 主返回 payload 的类型标注。
  - 将 history reports、weekly evidence source、profitability gate、主报告返回值从 `dict[str, Any]` / `list[dict[str, Any]]` 收窄为 `Mapping[str, object]` / `Sequence[Mapping[str, object]]` / `JsonDict` / `JsonRows`。
  - 对 weakest trader 排序、publish readiness 计数、weekly evidence 计数字段等动态值使用 `_safe_float()` / `_safe_int()` 显式收窄，保留坏值回退语义。
  - 删除已不再使用的 `typing.Any` import。
- 验证结果
  - Docker/app：`promotion_evidence_service.py` targeted `ruff` 通过。
  - Docker/app：`promotion_evidence_service.py` targeted `mypy` 通过。
  - Docker/app：promotion evidence service targeted `pytest` 通过，35 passed。
- 影响面确认
  - 不改变 offline-eval history dedupe 规则、不改变 evidence_mode 统计口径、不改变 profitability gate 的 soft advisory 语义、不改变 generated report 字段、不改变 latest/history 写盘路径。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `promotion_evidence_service.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2376。
- 未治理项及原因
  - 本文件本轮已无显式 `dict[str, Any]`。后续不建议继续在该文件为数字治理；下一批应回到全局热点，优先选择 `trading_plan_offline_evaluation_service.py` 报告 helper、`rl_training_runtime_eval.py` 只读诊断 helper，或 `stock_selection_lgbm_ranker_ssot_dataset_service.py` 的非主循环读板/统计 helper。

### `stock_selection_quality_service.py` quality readout/manifest 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 IC/IR、decile、top-k、candidate scoring、future return、latest/history/manifest 或训练主链语义的前提下，收窄 stock-selection quality 外壳/readout/manifest payload 的类型边界。
- 治理内容
  - no-write 复查确认本批覆盖 JSON helper、readiness helper、manifest replay readout、quality summary、persist/load summary、candidate-history/trader payload containers。
  - 新增本文件局部 `JsonDict` / `JsonRows` 与 candidate-history 内部 `TypedDict`，将动态 JSON helper、候选历史 payload、manifest replay trader payload 和 summary 入口从显式 `dict[str, Any]` 收窄到 JSON-like / 明确内部结构。
  - candidate-history 文件读取后先校验为 `Mapping` 再进入后续字段读取，避免非对象 JSON 直接流入质量快照构建。
  - 保留 IC/IR、decile spread、top-k return、future return、feature group proxy IC 等核心计算公式不动。
- 验证结果
  - Docker/app：`stock_selection_quality_service.py` targeted `ruff` 通过。
  - Docker/app：`stock_selection_quality_service.py` targeted `mypy` 通过。
  - Docker/app：stock-selection quality service targeted `pytest` 通过，4 passed。
- 影响面确认
  - 不改变 stock-selection quality last/history 写盘路径、不改变 quality snapshot 字段、不改变 LGBM manifest replay 选择逻辑、不改变 candidate history 文件匹配、不改变模型 latest/history/manifest。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、训练 reward/observation/action。
- 当前效果
  - `stock_selection_quality_service.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2257。
- 未治理项及原因
  - 本文件已无显式 `dict[str, Any]`。后续不建议继续在该文件做数字型治理；下一批应回到全局热点，优先选择 `stock_selection_lgbm_ranker_ssot_dataset_service.py` 的非主循环读板/统计 helper、`rl_training_runtime_eval.py` 只读诊断 helper，或 `trading_plan_generation_shared.py` 中已有消费者清楚的 helper 群。

### `stock_selection_lgbm_ranker_ssot_dataset_service.py` snapshot/profile diagnostics 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 LGBM ranker 样本构建、feature 公式、label、split、purge/embargo、训练产物或模型 latest/history/manifest 的前提下，继续收窄 dataset 服务前段只读诊断与 profile 输出边界。
- 治理内容
  - no-write 复查确认 `_init_ranker_dataset_stats()` 和 `_finalize_future_return_diag_stats()` 直接收窄会牵到大量嵌套 stats 累加与主扫描循环，本批暂不碰。
  - 将 `_read_daily_snapshot_csv_with_retry()` 的失败诊断、`_record_snapshot_read_success()` / `_record_snapshot_read_failure()` 的 stats 读写边界、`_load_latest_stock_basic_snapshot()` 诊断 payload、`_finalize_build_profile()` 输出从显式 `dict[str, Any]` 收窄为 `JsonDict` / `Mapping[str, object]`。
  - 新增 `_int_or_zero()` / `_float_or_zero()`，对 snapshot retry attempts、profile total seconds、hotspot rows 做显式数值/列表收窄，避免在 `object` 上直接 `int()` / `float()` / `list()`。
  - 保留训练样本主循环、feature row、group rows、future return diagnostics、label distribution accumulator 和最终 stats 主 payload 不动。
- 验证结果
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service.py` targeted `ruff` 通过。
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service.py` targeted `mypy` 通过。
  - Docker/app：shared scan profile 与 snapshot retry targeted `pytest` 通过，2 passed。
- 影响面确认
  - 不改变 daily snapshot CSV 读取列、不改变 retry 次数、不改变 failure sample 字段、不改变 stock_basic snapshot 选择、不改变 shared build profile 字段和排序语义。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `stock_selection_lgbm_ranker_ssot_dataset_service.py` 显式 `dict[str, Any]` 当前复查计数：96。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2250。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 feature 计算函数签名、future return / label distribution stats 主累加、shared scan 返回主 payload、progress callback、group rows 和 iterator 返回值。后续应继续按“stats accumulator helper”或“feature row helper”独立专项推进，不建议直接机械改训练主循环。

### `stock_selection_lgbm_ranker_ssot_dataset_service.py` feature-row helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 LGBM ranker feature 公式、样本构建、label、split、purge/embargo、训练产物或模型 latest/history/manifest 的前提下，收窄 dataset 服务中只读 feature row helper 的输入/返回类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_sector_feature_to_ranker_row()`、`_merge_sector_summary_row()`、`_resolve_market_env_feature_row()`、`_resolve_large_order_flow_features()`、`_resolve_structure_intent_features()` 这些只读 helper。
  - 将 sector feature row 返回收窄为 `JsonDict`，sector summary 合并输入从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`。
  - 将 market-env / large-order-flow / structure-intent feature helper 入参从 `dict[str, Any] | None` 收窄为 `Mapping[str, object] | None`，并对嵌套概率分布、structure scores 使用 `Mapping` 判断后复制成普通 dict。
  - 保留 `_calc_features_from_state_v*()` 主 feature 公式签名、group rows 和扫描主循环不动。
- 验证结果
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service.py` targeted `ruff` 通过。
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service.py` targeted `mypy` 通过。
  - Docker/app：shared scan v5/v8/v10 targeted `pytest` 通过，3 passed。
- 影响面确认
  - 不改变 sector row 字段、不改变 market-env probability fallback、不改变 large-order-flow 计算、不改变 structure-intent 分数读取、不改变 feature 公式输出字段。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `stock_selection_lgbm_ranker_ssot_dataset_service.py` 显式 `dict[str, Any]` 当前复查计数：89。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2243。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 `_calc_features_from_state_v*()` 的 feature 输入签名、future return / label distribution stats 主累加、shared scan 返回主 payload、progress callback、group rows 和 iterator 返回值。下一批可继续治理 stats accumulator helper，或单独设计 feature input `Mapping` 迁移；不建议机械改完整训练主循环。

### `stock_selection_lgbm_ranker_ssot_dataset_service.py` stats accumulator helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 LGBM ranker 样本构建、future return、label、split、feature 公式、训练产物或模型 latest/history/manifest 的前提下，收窄 future-return / label-distribution 统计 accumulator 的 JSON-like 边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_update_future_return_diag_acc()`、`_update_label_distribution_acc()`、`_finalize_future_return_diag_stats()` 三个 stats helper。
  - 将 stats 入参/返回从显式 `dict[str, Any]` 收窄为 `JsonDict`，内部 accumulator 读取从 `dict` 判断改为 `Mapping` 判断。
  - 对 `future_return_sum/count`、neutral variance sum/count 等动态数值统一使用 `_float_or_zero()` / `_int_or_zero()` 显式收窄，避免在 `object` 上直接 `float()` / `int()`。
  - 保留 `_init_ranker_dataset_stats()` 主 stats payload、shared scan 返回主 payload、progress callback、group rows、训练样本主循环不动。
- 验证结果
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service.py` targeted `ruff` 通过。
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service.py` targeted `mypy` 通过。
  - Docker/app：shared scan profile / snapshot retry / shared-load targeted `pytest` 通过，3 passed。
- 影响面确认
  - 不改变 future return mean/count 输出字段，不改变 label distribution percentiles、positive_rate、tail share、neutral variance ratio 的计算公式。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `stock_selection_lgbm_ranker_ssot_dataset_service.py` 显式 `dict[str, Any]` 当前复查计数：83。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2237。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 `_calc_features_from_state_v*()` 的 feature 输入签名、`_init_ranker_dataset_stats()` 主 stats payload、shared scan 返回主 payload、progress callback、group rows 和 iterator 返回值。后续可继续做 feature input `Mapping` 迁移或 shared scan 返回契约设计；不建议机械改完整训练主循环。

### `trading_plan_generation_service.py` stock-selection snapshot extractor 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变正式交易计划生成、订单、仓位、资金、scheduler 消费语义的前提下，收窄 stock-selection snapshot 只读提取 helper 的输入边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `extract_candidate_symbols_from_stock_selection_snapshot()` 与 `extract_scores_from_stock_selection_snapshot()`。
  - 将 snapshot / payload 输入从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`，默认 trader 合并、单 trader 提取、旧 scores dict schema 拒读语义保持不变。
  - 没有改 `build_team_signals_from_trader_models()`、`generate_trading_plan_for_date()`、订单构建、仓位 sizing、资金或正式 scheduler 入口。
- 验证结果
  - Docker/app：`trading_plan_generation_service.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service.py` targeted `mypy` 通过。
  - Docker/app：candidate extraction / negative scores / market-env shadow targeted `pytest` 通过，3 passed。
- 影响面确认
  - 不改变 selected_symbols 合并顺序、不改变 scores 按 symbol 合并取 max、不改变旧 schema 拒读、不改变自动排除与候选保留行为。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_service.py` 显式 `dict[str, Any]` 当前复查计数：95。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2234。
- 未治理项及原因
  - 本文件仍是当前最大热点，剩余动态类型主要在正式计划生成 wrapper、position sizing、market-env evidence、portfolio/order builder facade 和 team signals facade。后续应继续按只读 helper/薄 wrapper 分批治理；不建议一次性改正式计划生成主链。

### `trading_plan_generation_service.py` team diagnostics wrapper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变正式交易计划生成、team 信号计算、订单、仓位、资金、scheduler 消费语义的前提下，收窄 team diagnostics / verify summary 薄 wrapper 的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `compute_team_signal_homogeneity()`、`compute_team_contribution_summary()`、`load_team_offline_eval_verify_summary()`、`load_team_promotion_verify_summary()`。
  - 将只读外部输入从可变 `dict[str, Any]` 收窄为 `Mapping[str, object]` 或明确嵌套 `Mapping`，wrapper 内复制成旧实现需要的普通 `dict`。
  - 对内部模块返回值增加 `Mapping` 判断后再复制为普通 `dict`，避免 wrapper 对动态返回直接信任。
  - 没有改 `_compute_team_signal_homogeneity()`、`_compute_team_contribution_summary()`、team signals 主编排、`generate_trading_plan_for_date()`、订单构建、仓位 sizing、资金或正式 scheduler 入口。
- 验证结果
  - Docker/app：`trading_plan_generation_service.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service.py` targeted `mypy` 通过。
  - Docker/app：phase25 offline eval summary、team signals boundary、trading plan evidence / exclusions / market-env shadow targeted `pytest --no-cov` 通过，21 passed。
- 影响面确认
  - 不改变 signal homogeneity、team contribution、offline eval verify summary、promotion verify summary 的字段含义、计算公式或 fallback 语义。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_service.py` 显式 `dict[str, Any]` 当前复查计数：89。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2228。
- 未治理项及原因
  - 本文件剩余动态类型主要在正式计划生成 wrapper、position sizing、market-env evidence、portfolio/order builder facade、team signals facade 和类方法兼容 facade。后续仍应按只读 helper/薄 wrapper 小批推进；不建议一次性改正式计划生成主链或订单/仓位语义。

### `trading_plan_generation_service.py` trader evidence snapshot wrapper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 per-trader evidence snapshot 字段、正式交易计划生成、订单、仓位、资金或 scheduler 消费语义的前提下，对齐主入口 wrapper 与已下沉实现模块的只读类型契约。
- 治理内容
  - no-write 复查确认本批只覆盖 `build_trader_evidence_snapshot()` canonical wrapper。
  - 实现模块 `trading_plan_generation_service_trader_evidence_snapshot.py` 已经使用 `Mapping` / `Sequence` 契约，本批将主入口 wrapper 从 `dict[str, Any]` / `list[dict[str, Any]]` 对齐为 `Mapping[str, object]` / `Sequence[Mapping[str, object]]`。
  - wrapper 内继续复制输入为普通 `dict` / `list` 后交给下沉实现，返回值增加 `Mapping` 判断后再复制为普通 `dict`。
  - 没有改 evidence snapshot 字段、stock-selection snapshot path 读取、plan summary 构造、seat snapshot 缩略逻辑、生成主链、订单构建或仓位 sizing。
- 验证结果
  - Docker/app：`trading_plan_generation_service.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service.py` targeted `mypy` 通过。
  - Docker/app：trading plan evidence、runtime 装配、module boundary guard targeted `pytest --no-cov` 通过，11 passed。
- 影响面确认
  - 不改变 trader evidence snapshot 的生产时机、字段口径或下游 offline evaluation / promotion evidence 消费语义。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_service.py` 显式 `dict[str, Any]` 当前复查计数：83。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2222。
- 未治理项及原因
  - 本文件剩余动态类型主要在 trade gate / seat snapshot / order builder / position sizing 等更靠近正式交易执行语义的 facade，以及 market-env evidence、portfolio、team signals 主链。后续需要继续先做 no-write 分层，不应把订单、仓位和 scheduler 语义混在同一批治理。

### `trading_plan_generation_service.py` auto-exclusions/SSOT shadow/paper-active wrapper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变候选池本地 preflight、auto-exclusions、RL serving readonly shadow 配置、paper-active policy override 读取、正式交易计划生成、订单、仓位、资金或 scheduler 消费语义的前提下，继续收窄只读 wrapper / 配置诊断边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `resolve_rl_serving_readonly_candidate_shadow_field_from_ssot()`、`compute_auto_exclusions_for_snapshot()`、`try_load_paper_active_trading_policy_override()`。
  - 将 RL serving readonly candidate shadow 字段 resolver 的诊断返回从 `dict[str, Any]` 收窄为 `dict[str, object]`。
  - 将 auto-exclusions wrapper 的 snapshot 输入从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`，并在调用下沉实现前复制为普通 `dict`。
  - 对 auto-exclusions 下沉实现返回的 excluded set / diagnostics 做 wrapper 级防护复制，返回 `set[str]` 与 `dict[str, object]`。
  - 将 paper-active policy override wrapper 的返回 payload 从 `dict[str, Any] | None` 收窄为 `dict[str, object] | None`，并保留下沉实现读取 `runtime_data/paper_active/trading_policy_config.json` 的路径与字段。
  - 没有改 local market data preflight 阈值、短历史/落后数据剔除、as-of 不可交易剔除、候选评分排序、paper-active override 读取路径、生成主链、订单构建或仓位 sizing。
- 验证结果
  - Docker/app：`trading_plan_generation_service.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service.py` targeted `mypy` 通过。
  - Docker/app：trading plan config SSOT、exclusions/staleness、generate plan inputs、runtime 装配、module boundary guard targeted `pytest --no-cov` 通过，24 passed。
  - Docker/app：paper-active policy、runtime 装配、module boundary guard targeted `pytest --no-cov` 通过，12 passed。
- 影响面确认
  - 不改变 shadow 字段解析优先级，不改变 legacy compat 标记，不改变 auto-exclusions status/reason/preflight/excluded 诊断字段，不改变候选过滤语义，不改变 paper-active policy override 的加载来源或后续 effective limits 消费语义。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_service.py` 显式 `dict[str, Any]` 当前复查计数：79。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2218。
- 未治理项及原因
  - 本文件剩余动态类型主要在 trade gate / seat snapshot / order builder / position sizing、market-env evidence、portfolio、team signals 主链和少量兼容 facade。后续应继续先做 no-write 分层；更靠近订单、仓位、资金或正式 scheduler 的接口需要独立设计，不能混在只读 wrapper 批次里治理。

### `trading_plan_generation_shared.py` plan metadata/runtime context/snapshot filter shell 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变正式 plan artifact 字段、contract validation、写盘路径、候选过滤语义、订单、仓位、资金或 scheduler 消费语义的前提下，收窄 plan metadata、artifact runtime context、RL metadata 与 snapshot filter 壳层 helper 的 JSON-like 类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `build_plan_metadata()`、`load_plan_artifact_metadata()`、`build_plan_artifact_context()`、`build_plan_artifact_runtime_context()`、`unpack_plan_artifact_runtime_context()`、`build_plan_artifact_runtime_fields()`、`load_rl_runtime_plan_metadata()`、`filter_stock_selection_snapshot_excluding_symbols()`。
  - 将 `market_env_metadata`、`stock_selection_metadata`、`rl_runtime_metadata` 输入从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`。
  - 将 `build_plan_metadata()` 返回从 `dict[str, Any]` 收窄为本文件既有 `JsonDict`。
  - 将 `load_plan_artifact_metadata()` 的 evidence/snapshot 输入和 loader callable 返回从 `dict[str, Any]` 收窄为 `Mapping[str, object]`，并在壳层统一复制为普通 `dict`。
  - 将 artifact context / runtime fields 的返回从 `dict[str, Any]` 收窄为 `JsonDict`，context 解包输入从可变 dict 收窄为只读 `Mapping[str, object]`。
  - 将 RL runtime plan metadata 返回收窄为 `JsonDict`。
  - 将 stock-selection snapshot filter 的输入从可变 dict 收窄为只读 `Mapping[str, object]`，返回收窄为 `JsonDict`，保留 selected_symbols 与 scores 对齐过滤逻辑。
  - 没有改 official/governed full plan 装配字段、`to_jsonable`、contract validation、plan 写盘、正式 request 消费入口或任何交易执行语义。
- 验证结果
  - Docker/app：`trading_plan_generation_shared.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_shared.py` targeted `mypy` 通过。
  - Docker/app：official/governed full plan shell、plan metadata loaders、trading plan evidence、governed plan targeted `pytest --no-cov` 通过，6 passed。
  - Docker/app：artifact runtime context、runtime fields、official/governed full plan shell、trading plan evidence targeted `pytest --no-cov` 通过，6 passed。
  - Docker/app：plan metadata loaders、artifact runtime context/fields、snapshot filtering、stock-selection metadata exposure、trading plan evidence targeted `pytest --no-cov` 通过，8 passed。
- 影响面确认
  - 不改变 `plan_metadata.as_of_date`、`trader_type`、`generated_at`、`plan_type`、`generator_id`、`cost_model`、`market_env`、`stock_selection`、`rl_runtime`、`governed`、`held_add_experiment` 字段口径。
  - 不改变 canonical/governed/formal baseline path 生成，不改变 artifact runtime context 字段。
  - 不改变 RL incumbent registry 读取路径，不改变 snapshot filter 的 top-level / per-trader selected_symbols 与 scores 对齐过滤语义。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_shared.py` 显式 `dict[str, Any]` 当前复查计数：31。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2189。
- 未治理项及原因
  - 本文件剩余动态类型主要在 official/governed full plan 主装配、artifact persistence、write helpers、contract validation callable 和正式 plan payload 容器。后续可继续先 no-write 拆分 persistence / contract validation 是否能独立治理；不建议一次性重写 full plan 主 payload 或正式写盘路径。

### `trading_plan_generation_service_team_diagnostics.py` JSON/error/freshness/homogeneity diagnostics helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 team signals、候选池过滤、订单、仓位、资金、seat budget、account exposure、local data freshness 或 scheduler 消费语义的前提下，收窄 team diagnostics 顶层 JSON/error/freshness helper 的类型边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `_dict_or_empty()`、`_list_or_empty()`、`_dict_payload_or_raise()`、`_risk_trade_permissions()`、`_build_team_account_exposure_error_diagnostic()`、`_build_team_seat_budget_error_diagnostic()`、`_build_market_env_error_diagnostics()`、`_build_data_freshness_error_diagnostic()`、`_attach_data_freshness_diagnostic()`、`_build_position_sizing_preview_error_diagnostic()`、`_attach_position_sizing_preview_diagnostic()` 以及风险建议诊断中的 `max_position_size` 安全数值读取。
  - 新增本文件局部 `JsonDict`，将通用 JSON helper 和错误诊断 payload 返回从 `dict[str, Any]` 收窄为 `JsonDict`。
  - 新增 `_float_or_zero()`，把 `risk_hard_limits.evidence.thresholds.max_position_size` 的动态读取显式收窄，保留坏值按 0 的原有防御语义。
  - 将 data freshness 与 position sizing preview 的 facts-only 附加诊断返回收窄为 `JsonDict`。
  - 后续小批继续收窄 signal homogeneity 与 team contribution 两个 facts-only 读板 helper：新增 pairwise jaccard、consensus stats、contribution row/summary 的局部 `TypedDict`，并将 per-trader signals 输入收敛为只读 `Mapping`。
  - 后续小批继续收窄 per-trader fail-fast、risk recommendations、generation context、executable orders、base plan diagnostics 等 facts-only 壳：将返回值从显式 `dict[str, Any]` 收窄为 `JsonDict`，将只读 plan diagnostics 输入收敛为 `Mapping[str, object]`。
  - 后续小批继续收窄 rebalance scheduler surfaced diagnostics 与 mainline execution diagnostics：将只读输入收敛为 `Mapping[str, object]`，返回值收窄为 `JsonDict`，并显式收窄 `degradation_events` list 追加边界。
  - 后续小批继续收窄 held-action summary、seat ownership summary、governed artifact facts-only diagnostics：将 governed signals / diagnostics 输入收敛为只读 `Mapping`，返回值收窄为 `JsonDict`。
  - 后续小批继续收窄 team account exposure / team seat budget 诊断调用壳：只在外部服务返回边界用 `_dict_or_empty()` 复制成 JSON-like payload，不改变 `build_and_persist_*` 的调用参数、写盘和字段。
  - 后续小批继续收窄 apply-mode、risk context 与 post-plan facts-only 聚合壳：将只读输入收敛为 `Mapping[str, object]` / `JsonDict`，返回值收窄为 `JsonDict`，并保留原地诊断追加语义。
  - 没有改 team exposure/seat budget 生产调用，没有改 risk permissions 计算，没有改 candidate_pool_exclusions、signal homogeneity/team contribution 的计算公式或正式 plan 生成主链。
- 验证结果
  - Docker/app：`trading_plan_generation_service_team_diagnostics.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service_team_diagnostics.py` targeted `mypy` 通过。
  - Docker/app：risk permission helpers、candidate pool exclusions shell、local market data preflight team diagnostics、module boundary、reentry governance targeted `pytest --no-cov` 通过，18 passed。
  - Docker/app：data freshness、position sizing preview、generation context targeted `pytest --no-cov` 通过，8 passed。
  - Docker/app：signal homogeneity 与 team contribution readout contract targeted `pytest --no-cov` 通过，1 passed。
  - Docker/app：per-trader fail-fast、risk recommendations、generation context、executable orders、base diagnostics targeted `pytest --no-cov` 通过，8 passed。
  - Docker/app：mainline execution diagnostics 与 rebalance scheduler diagnostics targeted `pytest --no-cov` 通过，2 passed。
  - Docker/app：seat ownership / governed artifact diagnostics targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：team account exposure / team seat budget diagnostics targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：apply-mode diagnostics targeted `pytest --no-cov` 通过，1 passed。
  - Docker/app：risk context helpers targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：post-plan facts-only diagnostics targeted `pytest --no-cov` 通过，1 passed。
- 影响面确认
  - 不改变 team account exposure error、team seat budget error、market-env error diagnostics、risk recommendations、data freshness、position sizing preview 的字段口径。
  - 不改变 signal homogeneity 的 pairwise jaccard / consensus stats 字段口径，不改变 team contribution 的排序、得分、占比或空 chosen fallback 语义。
  - 不改变 per-trader fail-fast、generation context、executable orders summary、base diagnostics 的字段、fallback 或附加顺序。
  - 不改变 rebalance scheduler surfaced diagnostics、degradation event 文案、mainline behavior pipeline 或 execution constraint layer 字段口径。
  - 不改变 held-action summary、seat ownership summary、governed artifact diagnostics、team account exposure / team seat budget 诊断字段或 post-plan facts-only 聚合顺序。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_service_team_diagnostics.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2137。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留若干 `Callable[..., Any]`，原因是它们是从主生成服务注入的动态回调边界；后续若治理，应单独设计 Protocol，不建议在本批为了清 `Any` 同时改 team signals、订单、仓位或 scheduler 正式消费路径。
  - `zservices` 全体仍有大量显式 `dict[str, Any]`，后续应回到全局热点，优先选择有真实消费者、字段稳定、测试覆盖明确的 readout/metadata/helper 专项。

### `trading_plan_generation_service.py` local freshness / trade diagnostics facade 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变正式计划生成、订单、仓位、资金、scheduler 消费、trade gate 决策或 volatility evidence 计算语义的前提下，收窄 canonical facade 上本地数据新鲜度、波动率证据、trade diagnostics helper 的 JSON-like 边界。
- 治理内容
  - no-write 复查确认本批只覆盖 `compute_local_ohlcv_freshness()`、`estimate_trading_days_per_year()`、`compute_local_volatility_evidence()`、`redistribute_target_positions()`、`build_trade_gate_fact()`、`build_executable_orders_summary()`、`try_get_market_env_evidence()`、`load_active_market_env_daily_fact()`、`suggest_cap_factor_from_market_env_evidence()`、`_compute_effective_generation_config_for_day()`、`derive_market_env_trader_suggestions_from_evidence()` 这些 facts-only / thin facade 入口。
  - 新增本文件局部 `JsonDict`，将 local OHLCV freshness、trading-days annualization diagnostic、local volatility evidence 返回从显式 `dict[str, Any]` 收窄为 `JsonDict`。
  - `estimate_trading_days_per_year()` 的下沉实现已返回 `JsonDict`；本批只是同步 facade 签名，避免 canonical import surface 保留旧动态口径。
  - 将 `redistribute_target_positions()` 的诊断返回收窄为 `JsonDict`，并将 weights 输入收敛为只读 `Mapping[str, float]`；算法、cap、迭代和分配结果不变。
  - 将 `build_trade_gate_fact()` 的 summary 输入收敛为只读 `Mapping[str, object]`，返回收窄为 `JsonDict | None`；`TradeGateService.decide()` 本身已是 `JsonDict`。
  - 将 `build_executable_orders_summary()` 的输入收敛为只读 `Mapping[str, object]`，保留下沉 order builder summary 语义。
  - 将 MarketEnv evidence / daily facts / cap factor / trader suggestions / effective generation config facade 对齐下沉实现的 `JsonDict` / `Mapping` 口径；下沉 MarketEnv 模块此前已是 JSON-like 契约。
  - 没有改本地 OHLCV 读取、交易日历查询、annualization、volatility 计算、missing/insufficient symbol 统计、MarketEnv 证据生成、trade gate 决策、redistribution 分配算法或任何正式计划消费路径。
- 验证结果
  - Docker/app：`trading_plan_generation_service.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service.py` targeted `mypy` 通过。
  - Docker/app：data freshness、position sizing preview、runtime dependency targeted `pytest --no-cov` 通过，6 passed。
  - Docker/app：facade facts helpers 与 executable orders summary targeted `pytest --no-cov` 通过，2 passed。
  - Docker/app：MarketEnv evidence / metadata / generation context targeted `pytest --no-cov` 通过，4 passed。
- 影响面确认
  - 不改变 `data_freshness`、`position_sizing_preview`、annualization diagnostics、volatility evidence 的字段口径。
  - 不改变 target position redistribution 结果、trade gate evidence 字段、executable orders summary 字段口径。
  - 不改变 MarketEnv evidence、MarketEnv trader suggestions、effective generation config 的字段口径或调用顺序。
  - 不改变正式计划生成、正式 scheduler 消费、订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_service.py` 显式 `dict[str, Any]` 当前复查计数：61。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2119。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在正式 facade wrapper、seat state snapshot、portfolio/order builder、position sizing、team signals、RL serving 和正式计划生成主接线。后续仍应优先选择纯 readout/helper；涉及订单、仓位、risk_hard_limits、Team Signals 正常融合或正式计划 payload 时必须升级为高风险设计。

### `trading_plan_generation_service.py` canonical wrapper JSON-like 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变正式交易计划生成、seat state snapshot 生成、离线评估权重、inverse-vol governed artifact 或 effective generation config 业务语义的前提下，继续收窄 canonical facade 的只读 wrapper 类型边界。
- 治理内容
  - 将 `with_plan_input_seat_state_snapshot()` / `build_order_builder_seat_state_snapshot()` 的外部入参从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，facade 内复制成普通 dict 后再调用下沉实现。
  - 为 `load_json` 增加 facade 内部 JSON-like 适配器，避免下沉模块旧 `dict[str, Any]` callable 口径继续暴露到 canonical import surface。
  - 将 `load_trader_weights_from_offline_eval()` 的 MarketEnv trader suggestions 输入收敛为只读 `Mapping[str, object]`，诊断返回收窄为 `JsonDict`。
  - 将 `apply_inverse_vol_governance_to_signals()` 的 governed artifact 输入/诊断壳层收敛为 `Mapping` / `JsonDict`；下沉 inverse-vol 分配算法、cap 规则和字段口径不变。
  - 补充 facade 契约测试，使用 `MappingProxyType` 验证只读 Mapping 入参可被 canonical wrapper 接收并复制到下沉实现。
- 验证结果
  - Docker/app：targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service.py` targeted `mypy` 通过。
  - Docker/app：facade facts helpers、runtime dependency、executable orders summary targeted `pytest --no-cov` 通过，6 passed。
- 影响面确认
  - 不改变 seat state snapshot 字段、订单层读取、离线评估权重 fallback、inverse-vol governed artifact、effective generation config 字段或正式 scheduler 消费语义。
  - 不改变订单、仓位、资金、模型 latest/history/manifest、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_service.py` 显式 `dict[str, Any]` 当前复查计数：45。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2103。
- 未治理项及原因
  - 本文件剩余 `dict[str, Any]` 主要集中在 portfolio/order builder、position sizing、trader/team signals、RL serving、正式计划 payload 和 `generate_trading_plan_for_date()` 主接线。继续治理会触及正式交易主链，应单独做高风险设计；本轮停止在低风险 wrapper 边界。

### `rl_training_runtime_eval.py` action diagnostics payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 RL eval episode 运行、Env、model.predict、reward、observation/action、promotion/registry gate、模型产物或 latest/history/manifest 的前提下，收窄 eval action diagnostics 纯组装层的 JSON-like 类型边界。
- 治理内容
  - 将 `_build_eval_action_diagnostics_payload()`、`_safe_build_eval_action_diagnostics_payload()`、`_build_eval_action_diagnostics_from_state()`、`_build_eval_action_diagnostics_from_rate_summary()` 的输入从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，返回收窄为 `JsonDict`。
  - 将空 eval result 的 action diagnostics 壳层入参收敛为 `Mapping`，保留原字段：`bucket_action_usage`、`continuous_action_usage`、`action_space_summary`、`trade_execution`、`diagnostics_state`。
  - 对 `Mapping[str, object]` 读取补显式 `_list_or_empty()`、`_int_or_default()`、`_float_or_none()` 收窄，避免继续依赖 Any 链式读取。
  - 没有改 action 统计累计、bucket/continuous 使用率计算、action_space identity 生成、fee/cost 估算、promotion/registry gate 或训练产物写入。
- 验证结果
  - Docker/app：`rl_training_runtime_eval.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_eval.py` targeted `mypy` 通过。
  - Docker/app：action diagnostics / eval compare targeted `pytest --no-cov` 通过，3 passed。
- 影响面确认
  - 数据源：仅使用 eval 过程已产生的内存态 `action_counts`、bucket/continuous state、trade diagnostics、metrics list。
  - 生产者：RL eval runtime 的诊断上下文。
  - 消费者：训练 manifest / eval metrics / summary readout 的只读诊断字段。
  - 不改变训练 reward、observation、action、模型产物、registry gate、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_eval.py` 显式 `dict[str, Any]` 当前复查计数：47。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2072。
- 未治理项及原因
  - 本文件剩余动态类型主要集中在 eval 上下文初始化、fee/trade diagnostics、metrics result payload 和训练评估主返回值。后续仍可继续治理 fee/cost/result 纯 payload，但不得触碰 Env step、model prediction、reward/observation/action 或 registry/promotion gate 语义。

### `rl_training_runtime_eval.py` fee/result payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 RL eval 运行、Env、model.predict、reward、observation/action、promotion/registry gate、模型产物或 latest/history/manifest 的前提下，继续收窄 fee impact 与 eval result 纯 payload 汇总边界。
- 治理内容
  - 将 `_apply_eval_fee_impact_diagnostics()` / `_safe_apply_eval_fee_impact_diagnostics()` 的 `fee_diag` 输入收敛为只读 `Mapping[str, object]`，返回收窄为 `JsonDict`。
  - 将 `_build_eval_result_payload_from_state()` / `_build_eval_result_payload_from_context()` / `_build_eval_result_payload()` 的 metrics、fee、action diagnostics、risk/cost/result payload 输入收敛为 `Sequence[Mapping[str, object]]` / `Mapping[str, object]`，返回收窄为 `JsonDict`。
  - 对 fee/cost 动态读取补显式 `_float_or_none()` 与 `Mapping` 判断，保留原字段：`estimated_fees_ratio_of_notional`、`estimated_fee_impact_on_profitability`、`profitability_after_fee_estimate`、`cost_diagnostics`、`action_diagnostics`。
  - 没有改 fee 公式、profitability after fee 估算公式、metrics 均值字段、risk response/action diagnostics 字段或 env close best-effort 语义。
- 验证结果
  - Docker/app：`rl_training_runtime_eval.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_eval.py` targeted `mypy` 通过。
  - Docker/app：action diagnostics / eval result targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：action diagnostics keyword targeted `pytest --no-cov` 通过，2 passed。
- 影响面确认
  - 数据源：仅使用 eval 后已有的 metrics list、fee diagnostics、action diagnostics、trade diagnostics。
  - 生产者：RL eval runtime 的诊断上下文。
  - 消费者：训练 manifest / eval metrics / summary readout 的只读诊断字段。
  - 不改变训练 reward、observation、action、模型产物、registry gate、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_eval.py` 显式 `dict[str, Any]` 当前复查计数：21。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2046。
- 未治理项及原因
  - 本文件剩余 `dict[str, Any]` 主要集中在 fee/trade diagnostics 初始化、step info 累计、eval diagnostics context 初始化和 runtime timing metadata 原地写入。这些仍可继续按“初始化容器”和“step info 纯诊断累计”分批治理，但不得改 Env step、model prediction、reward/observation/action 或 promotion/registry gate 语义。

### `rl_training_runtime_eval.py` diagnostics context / step accumulator 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 RL eval step 行为、Env、model.predict、reward、observation/action、promotion/registry gate、模型产物或 latest/history/manifest 的前提下，收窄 eval diagnostics 初始化容器与 step info 纯诊断累计边界。
- 治理内容
  - 将 fee diagnostics context、action diagnostics context、runtime timing metadata、bucket/continuous action usage accumulator、trade/fee diagnostics accumulator 收敛为 `JsonDict` / `dict[object, int]`。
  - 将 step info 诊断入口的 `info` / trade payload 从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，只在需要原地累计的 diagnostics 容器上保留可变 `JsonDict`。
  - 对 fee assumptions、trade shares/price/value、bucket/continuous counters 增加显式 `_float_or_none()` / `_int_or_default()` 收窄。
  - 没有改 Env step 输入、action 选择、action 统计规则、fee 公式、bucket/continuous 使用率累计规则、promotion/registry gate 或训练产物写入。
- 验证结果
  - Docker/app：`rl_training_runtime_eval.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_eval.py` targeted `mypy` 通过。
  - Docker/app：action diagnostics / eval result targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：action diagnostics / training summary targeted `pytest --no-cov` 通过，2 passed。
- 影响面确认
  - 数据源：仅使用 eval step info、metrics list、fee diagnostics、action diagnostics、trade diagnostics 的内存态。
  - 生产者：RL eval runtime 诊断上下文。
  - 消费者：训练 manifest / eval metrics / training summary readout 的只读诊断字段。
  - 不改变训练 reward、observation、action、模型产物、registry gate、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_eval.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2025。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如外部 class/import 返回的 fee model、order/trade factory、以及少量 callback/Protocol 边界；这些不是本轮 `dict[str, Any]` 逃逸问题，不建议为了数字继续改动。
  - 后续应回到全局热点，优先选择有真实消费者、字段稳定、测试覆盖明确的 readout/metadata/helper 专项。

### `stock_selection_lgbm_ranker_ssot_dataset_service.py` feature-row/stats payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 LGBM ranker 样本构建、特征公式、label、split、purge/embargo、训练产物、模型 latest/history/manifest 的前提下，收窄 dataset 主服务中 feature-row helper、stats/progress/readout payload 的类型边界。
- 治理内容
  - 将 v3-v11 feature helper 的 `fund_row` / `margin_row` / `fina_row` / `sector_row` / `market_env_row` / `stock_behavior_row` / `structure_intent_row` / `fund_flow_row` 输入从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 将 `_dict_str_any()` 扩展为接受 `Mapping`，保留原有复制成普通 JSON-like dict 的行为。
  - 将 `_init_ranker_dataset_stats()`、shared scan stats/parts 容器、progress callback、iterator group payload、feature matrix row 输入收敛为 `JsonDict` / `dict[str, JsonDict]` / `Iterator[JsonDict]`。
  - 新增 `_increment_stats_counter()`、`_append_split_payload()`、`_append_nested_split_payload()` 等局部 helper，替代散落的嵌套 `stats["..."]["..."] += 1` 与 parts append；字段名、计数语义和输出结构保持不变。
  - 没有改 stock daily / fundamental / margin / fund-flow / sector / market-env / structure-intent 数据读取，没有改样本过滤、特征公式、label neutralization、future return diagnostics 或 Pandera 只读校验。
- 验证结果
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service.py` targeted `ruff` 通过。
  - Docker/app：`stock_selection_lgbm_ranker_ssot_dataset_service.py` targeted `mypy` 通过。
  - Docker/app：feature coverage gate + Pandera targeted `pytest --no-cov` 通过，7 passed。
  - Docker/app：v3/v5 iter/shared-scan targeted `pytest --no-cov` 通过，3 passed。
- 影响面确认
  - 数据源：仍只读本地 SSOT 与既有辅助 provider。
  - 生产者：LGBM ranker dataset builder。
  - 消费者：LGBM ranker training runtime、feature coverage gate、Pandera readonly alerts、shared scan stats readout。
  - 不改变训练 label、feature set、split、样本过滤、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `stock_selection_lgbm_ranker_ssot_dataset_service.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1942。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 DataFrame/NumPy、provider 返回对象、callback 与外部 service import surface；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - 后续应继续回到全局热点，优先选择字段稳定、消费者明确、验证成本低的 report/metadata/helper 专项，不建议为了数字机械重写训练主循环或正式交易/模型产物链路。

### `lgbm_training_runtime_ranker_config.py` report/payload helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 LGBM ranker 训练窗口、特征契约、样本权重、data quality gate、模型产物、latest/history/manifest 的前提下，收窄 ranker runtime config 中报告/诊断/payload helper 的动态类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`、`_mapping_or_empty()`、`_json_dict()`、`_list_or_empty()`、`_int_or_zero()`，让动态 JSON-like 读取先显式收窄再复制。
  - 将 `_emit_lgbm_ranker_progress()`、`_build_lgbm_ranker_failure_payload()`、`_build_lgbm_training_parameter_snapshot()`、`_run_lgbm_stock_behavior_preflight_if_needed()`、`_compute_lgbm_ranker_post_fit_diagnostics()`、`_build_lgbm_ranker_model_artifact_payload()`、`_build_lgbm_ranker_model_result_payload()` 的只读 payload 边界从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict`。
  - post-fit 诊断中将 `score_parts` 独立成明确 `JsonDict` 容器，避免对 `object` 继续链式索引。
  - 没有改 progress 字段、failure payload 字段、training parameter snapshot 字段、stock behavior preflight 字段、ranking metrics、future return diagnostics、artifact/result payload 字段或 pickle 写入内容。
- 验证结果
  - Docker/app：`lgbm_training_runtime_ranker_config.py` targeted `ruff` 通过。
  - Docker/app：`lgbm_training_runtime_ranker_config.py` targeted `mypy` 通过。
  - Docker/app：LGBM ranker runtime targeted `pytest` 通过，5 passed。
- 影响面确认
  - 数据源：仅使用训练编排内存态的 feature scope tracking、stock behavior preflight 回执、post-fit diagnostics、training parameter snapshot、model result/artifact payload。
  - 生产者：LGBM ranker training runtime config helper。
  - 消费者：`zservices/training/lgbm_training_runtime.py` 内部训练编排、训练 manifest/artifact/result 只读字段。
  - 不改变训练窗口、feature set、sample weighting、data quality gate、label、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `lgbm_training_runtime_ranker_config.py` 显式 `dict[str, Any]` 当前复查计数：28。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1909。
- 未治理项及原因
  - 本文件剩余 `dict[str, Any]` 主要集中在训练窗口/特征契约返回、market-state sample weighting、feature scope spec、feature supply registry、data quality gate 和 `_prepare_lgbm_ranker_training_inputs()` 训练输入主链。这些更靠近训练语义与模型产物，后续若治理应单独做 no-write 分层，不建议和本批 report/payload helper 混改。
  - 下一批可继续选择字段稳定、消费者清楚的 readout/metadata/helper 热点；不建议为了计数继续硬改 LGBM ranker 核心训练参数、样本构建或正式模型产物链路。

### `rl_training_runtime_eval_diagnostics.py` post-eval compare payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 RL reward、observation/action、promotion decision、compare score 算法、registry/manifest 写入或模型产物的前提下，继续收窄 post-eval compare payload helper 的动态类型边界。
- 治理内容
  - 为本文件补 `_int_or_default()`，将 `_build_post_eval_gate_and_compare_payloads()` 的 eval metrics、recent metrics、trader window metrics、band metrics、meta、compare config 与 curriculum plan 输入从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 将 compare summary / summary payload callback 返回与函数返回值收窄为 `JsonDict`，动态 metrics、window_days、member_window_days、episode metrics、position holding days、errors/notes 均先通过本地 helper 显式收窄。
  - 没有改 quality gate 判断、sector evidence gate、recent compare 降级规则、rolling20 / holding-days fallback、band summary 字段、compare score 调用顺序或任何晋升/写盘语义。
- 验证结果
  - Docker/app：`rl_training_runtime_eval_diagnostics.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_eval_diagnostics.py` targeted `mypy` 通过。
  - Docker/app：post-eval compare / alignment bridge targeted `pytest` 通过，21 passed。
- 影响面确认
  - 数据源：仅使用 eval 后内存态 metrics、window summaries、band summaries、episode metrics、sector evidence meta。
  - 生产者：RL training runtime post-eval diagnostics helper。
  - 消费者：`rl_training_runtime_eval_flow_helpers.py`、`rl_training_runtime_feature_runtime_helpers.py`、旧 `rl_training_runtime.py` import surface 与相关测试。
  - 不改变 reward、observation/action、promotion decision、registry/manifest、模型产物、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_eval_diagnostics.py` 显式 `dict[str, Any]` 当前复查计数：16。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1896。
- 未治理项及原因
  - 本文件剩余 `dict[str, Any]` 主要集中在 reward decomposition、reward knob influence audit、post-eval reward diagnostics metadata 这组三个 reward 解释/审计 payload。它们虽偏诊断，但与 reward 参数含义更近，后续应单独作为 reward diagnostics payload 专项治理，不能和 compare payload 批次混改。
  - 下一批可选择 `rl_training_runtime_eval_diagnostics.py` 的 reward diagnostics 纯报告块，或回到其他 readout/report helper 热点；不建议为了数字触碰 promotion decision、reward 主计算或 registry/manifest 写入。

### `rl_training_runtime_eval_diagnostics.py` reward diagnostics payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 RL reward 主计算、reward 参数含义、promotion decision、registry/manifest 写入路径或模型产物的前提下，收窄 reward decomposition 与 reward knob influence audit 的 facts-only 报告边界。
- 治理内容
  - 将 `_build_reward_decomposition_report_payload()`、`_build_reward_knob_influence_audit_payload()`、`_build_post_eval_reward_diagnostic_payloads()`、`_apply_post_eval_reward_diagnostics_metadata()` 的输入/返回从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict`。
  - 复用本文件既有 `_json_dict()` / `_float_or_default()`，并用 `_int_or_default()` 显式收窄 trade execution、episode count、collected、reward knob 参数等动态字段。
  - 保留原字段：`reward_decomposition_report`、`reward_knob_influence_audit`、`cost_proxy`、`eval_summary`、`gate_aligned_metrics`、`knob_snapshot`、`influence_estimates`、`relative_ratio_vs_profitability_abs`、`limitations`。
  - 没有改 reward 公式、turnover/invalid/risk pressure 近似影响估算、error fallback、metadata 字段名或 registry gate 语义。
- 验证结果
  - Docker/app：`rl_training_runtime_eval_diagnostics.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_eval_diagnostics.py` targeted `mypy` 通过。
  - Docker/app：reward diagnostics / registry gate targeted `pytest` 通过，2 passed。
- 影响面确认
  - 数据源：仅使用 eval 后内存态 metrics、action diagnostics、cost diagnostics、episode metrics、reward params、algo config。
  - 生产者：RL training runtime post-eval diagnostics helper。
  - 消费者：训练 manifest metadata、RL training run readout、registry gate 审计测试。
  - 不改变 reward、observation/action、promotion decision、registry/manifest 写入路径、模型产物、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_eval_diagnostics.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1880。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如模型 predict 返回、外部 callback、manifest-like metadata 和 NumPy 统计中间值；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - 后续应继续回到全局热点，优先选择字段稳定、消费者明确、验证成本低的 readout/metadata/helper 专项；不建议为了计数直接扫正式交易、scheduler、资金/仓位或 RL serving/promotion 主链。

### `trading_plan_offline_evaluation_service_execution_diagnostics.py` facts-only execution diagnostics 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 offline evaluation execution diagnostics 的成本、成交、信号窗口、data quality、hints 和 formal smoke 读法的前提下，清理该 facts-only 小模块剩余显式 `dict[str, Any]`。
- 治理内容
  - 将 `extract_execution_diagnostics()` 的 `result`、`signals_by_date` 入参从可变 `dict[str, Any]` / 嵌套 list-dict 收敛为只读 `Mapping[str, object]`。
  - 将返回值收窄为本文件既有 `JsonDict`，将 `rejected_sample` 容器收窄为 `list[JsonDict]`。
  - 将 order/trade/signal row 判断从 `dict` 放宽为 `Mapping`，保持原字段读取与计数逻辑不变。
  - 没有改 portfolio_days、cash utilization、orders summary、cost、signals_window、signals_last_day、data_quality、backtest_validity、hints 或 facts_only 字段。
- 验证结果
  - Docker/app：`trading_plan_offline_evaluation_service_execution_diagnostics.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_offline_evaluation_service_execution_diagnostics.py` targeted `mypy` 通过。
  - Docker/app：execution diagnostics unit + formal critical path targeted `pytest` 通过，9 passed。
- 影响面确认
  - 数据源：仅使用 offline eval engine 输出的 portfolio/trade/order history、signals_by_date、engine_facts。
  - 生产者：offline evaluation execution diagnostics facts-only helper。
  - 消费者：`trading_plan_offline_evaluation_service.py` 稳定 monkeypatch 入口、offline eval report、formal trading critical-path smoke、相关 unit tests。
  - 不改变正式交易、订单生成、仓位、资金、scheduler 消费、模型产物或 latest/history/manifest。
- 当前效果
  - `trading_plan_offline_evaluation_service_execution_diagnostics.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1876。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如外部 engine 输出 payload、helper 返回的 JSON-like 对象和 Mapping 读取边界；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - `trading_plan_offline_evaluation_service_report_generators.py` 虽然也是报告模块，但内部混有 paper trading replay、信号聚合、账户快照、portfolio/trade/order history 等更重逻辑；后续若治理，应按子区域单独 no-write，不建议一轮大扫。

### `rl_training_runtime_observation_helpers.py` symbol view observation helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 RL observation/action/reward、portfolio state、market state cache、runtime risk meta 来源或 SeatPortfolioEnv 调用面的前提下，收窄 symbol view 观察构建 helper 的动态类型边界。
- 治理内容
  - 将 `build_slot_position_context_features_from_view()` 和 `build_symbol_block()` 的 `symbol_view` 入参从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 新增本文件局部 `_float_or_zero()` 和 `_mapping_or_empty()`，对 `shares`、`current_price`、`sellable_shares`、`locked_shares`、`pnl_ratio`、stop/take-profit progress 与 `runtime_risk_meta` 做显式类型收窄。
  - 保留原数值默认口径：缺失/空值继续按 `0.0` 或既有默认值处理；不改变 stop-loss / take-profit 信号、runtime max position size、portfolio observation 拼接或 market observation cache。
- 验证结果
  - Docker/app：`rl_training_runtime_observation_helpers.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_observation_helpers.py` targeted `mypy` 通过。
  - Docker/app：SeatPortfolioEnv observation helper targeted `pytest` 通过，4 passed。
- 影响面确认
  - 数据源：仅使用 SeatPortfolioEnv 内存态 `symbol_view`、positions、runtime risk meta、market observation helper 与 price lookup。
  - 生产者：`zservices/training/rl_training_runtime_seat_env.py` 的 `_build_symbol_block()` / `_build_slot_position_context_features_from_view()` 包装入口。
  - 消费者：SeatPortfolioEnv observation 构建、RL runtime env 相关单测。
  - 不改变 RL reward、observation/action 主语义、训练 manifest、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_observation_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1874。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 callback、legacy runtime public attr、外部 env 对象和 NumPy/Pandas 边界；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - `rl_training_runtime_seat_env.py` 仍有 class 方法包装层使用 `dict[str, Any]`，但它更贴近 SeatPortfolioEnv 正式 observation 主链与 legacy public surface；如后续治理，应单独做调用面兼容性评估，不和本批 helper 混改。

### `rl_training_runtime_symbol_view_helpers.py` seat symbol runtime view 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 SeatPortfolioEnv symbol runtime view、fundamental feature 数值、risk params 赋值或缓存语义的前提下，收窄小型 symbol view helper 的动态 dict 边界。
- 治理内容
  - 新增本文件局部 `JsonDict = dict[str, object]`，将 `_as_dict()` 返回值从 `dict[str, Any]` 收敛为 `JsonDict`，并接受只读 `Mapping` 输入后复制。
  - 将 `_SeatSymbolRuntimeView.risk_params` 收窄为 `JsonDict`。
  - 将 `_get_fundamental_analysis_for_trade_date()` 返回值从 `dict[str, Any] | None` 收敛为 `Mapping[str, object] | None`，继续只读取 `raw_daily_basic`、`comprehensive_score` / `overall_score`。
  - 没有改 fundamental analyzer 调用、fundamental cache key、feature 顺序、risk manager 状态字段或 env 对外属性名。
- 验证结果
  - Docker/app：`rl_training_runtime_symbol_view_helpers.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_symbol_view_helpers.py` targeted `mypy` 通过。
  - Docker/app：SeatPortfolioEnv symbol block / runtime risk meta targeted `pytest` 通过，4 passed。
- 影响面确认
  - 数据源：仅使用 symbol DataFrame、fundamental analyzer 返回 payload、risk params 内存态字段。
  - 生产者：SeatPortfolioEnv 创建的 `_SeatSymbolRuntimeView`。
  - 消费者：SeatPortfolioEnv market observation、runtime risk meta、基本面特征读取。
  - 不改变 RL reward、observation/action 主语义、训练 manifest、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_symbol_view_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1871。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 analyzer/logger/env-like runtime 对象、trade_date 输入和 NumPy/Pandas 边界；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - `rl_training_runtime_seat_env.py` 的 class 方法包装层仍有 legacy public surface 类型，后续若治理应单独确认外部调用兼容性，不和 symbol view helper 混改。

### `rl_training_runtime_state_helpers.py` symbol views state helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 SeatPortfolioEnv symbol view 字段、step cache key、state vector 拼接、seat summary 公式或风险压力读法的前提下，收窄 state helper 内部 JSON-like payload 边界。
- 治理内容
  - 新增本文件局部 `JsonDict`、`_dict_or_empty()`、`_float_or_zero()`，让 symbol view / runtime risk meta / holding summary / live risk pressure summary 的动态字段读取先显式收窄。
  - 将 `collect_state_symbol_views()` 的 cache 与返回值、`build_state_vector()` 的 `symbol_views`、`build_holding_style_summary_from_symbol_views()` 的输入/返回、`build_live_risk_pressure_summary()` 的返回值从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `resolved_signal` 从只接受 `dict` 放宽为只读 `Mapping`，保持字段读取与默认值不变。
  - 没有改 `symbol`、`env`、`current_step`、`for_trade`、`total_portfolio_value`、`current_price`、`shares`、`runtime_risk_meta`、`formal_stop_loss` 等 symbol view 字段名或含义。
- 验证结果
  - Docker/app：`rl_training_runtime_state_helpers.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_state_helpers.py` targeted `mypy` 通过。
  - Docker/app：SeatPortfolioEnv state/risk pressure targeted `pytest` 通过，8 passed。
- 影响面确认
  - 数据源：仅使用 SeatPortfolioEnv 内存态 positions、avg costs、runtime risk meta、sellable shares、risk signal 与 step symbol views cache。
  - 生产者：SeatPortfolioEnv `_collect_state_symbol_views()` 包装入口。
  - 消费者：SeatPortfolioEnv `_build_state()`、live risk pressure summary、holding style summary、相关 RL runtime env tests。
  - 不改变 RL reward、observation/action 主语义、训练 manifest、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_state_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1863。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 callback、env runtime 对象、NumPy/Pandas 边界和外部 payload builder；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - `rl_training_runtime_seat_env.py` 仍作为 class 包装层保留较多 legacy public surface 类型。它更贴近正式 SeatPortfolioEnv 对外方法签名；后续若治理，应单独做 wrapper contract 专项，不建议和 helper payload 批次混改。

### `rl_training_runtime_risk_pressure_helpers.py` risk pressure summary 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 formal stop-loss 计数、response_quality、de-risk ratio 或 reward_adjustment 公式的前提下，收窄 risk pressure 汇总 helper 的动态 payload 边界。
- 治理内容
  - 新增本文件局部 `JsonDict`、`_dict_or_empty()`、`_float_or_zero()`。
  - 将 `slot_action_plans` 输入从 `list[dict[str, Any]]` 收敛为只读 `Sequence[Mapping[str, object]]`，将函数返回值收敛为 `tuple[JsonDict, float]`。
  - 将 `per_symbol`、`formal_stop_loss` 和单 symbol summary 收窄为 `JsonDict`，并先构造明确 `symbol_summary` 后再写入 `per_symbol`。
  - 没有改 `stop_loss_count`、`take_profit_count`、`per_symbol` 字段、`risk_pressure_semantics`、`de_risking` / `holding_risk` / `adding_risk` 判定或奖励调整数值。
- 验证结果
  - Docker/app：`rl_training_runtime_risk_pressure_helpers.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_risk_pressure_helpers.py` targeted `mypy` 通过。
  - Docker/app：SeatPortfolioEnv risk pressure targeted `pytest` 通过，6 passed。
- 影响面确认
  - 数据源：仅使用 SeatPortfolioEnv active symbols、positions、avg costs、slot action plans、formal stop-loss evaluator 与 market env label。
  - 生产者：SeatPortfolioEnv step/action 逻辑生成的 slot action plans。
  - 消费者：SeatPortfolioEnv risk pressure summary、reward candidate shaping、episode metrics 相关测试。
  - 不改变 RL reward 主公式以外的业务语义、observation/action 主语义、训练 manifest、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_risk_pressure_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1859。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 callback、env runtime 对象、close series 与 market env label provider；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - `rl_training_runtime_step_helpers.py` 仍包含 buy/sell request、trade、episode info 等更贴近 action 执行与 reward info 的动态结构，后续若治理应单独做 action/step info contract 专项。

### `rl_training_runtime_tradability_helpers.py` tradability snapshot/check 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变停牌、涨跌停、bar date match、买卖阻断或 tradability snapshot cache 语义的前提下，收窄 SeatPortfolioEnv tradability helper 的 JSON-like 返回边界。
- 治理内容
  - 新增本文件局部 `JsonDict = dict[str, object]`。
  - 将 `get_tradability_snapshot_bundle()` 的 cache 类型和返回值从 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `check_symbol_tradability()` 返回值从 `dict[str, Any]` 收敛为 `JsonDict`。
  - 没有改 market snapshot 字段、snapshot cache key、`check_tradability_from_snapshot()` 调用参数、`is_tradable`、`reasons` 或 `details` 字段。
- 验证结果
  - Docker/app：`rl_training_runtime_tradability_helpers.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_tradability_helpers.py` targeted `mypy` 通过。
  - Docker/app：SeatPortfolioEnv tradability targeted `pytest` 通过，3 passed。
- 影响面确认
  - 数据源：仅使用 SeatPortfolioEnv market snapshot、停牌快照、涨跌停快照和 tradability check 返回对象。
  - 生产者：SeatPortfolioEnv `_get_tradability_snapshot_bundle()` / `_check_symbol_tradability()` 包装入口。
  - 消费者：SeatPortfolioEnv 买入/卖出动作阻断逻辑、tradability snapshot cache 相关测试。
  - 不改变 RL reward、observation/action 主语义、训练 manifest、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_tradability_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1856。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 callback、tradability result 对象和 Pandas market snapshot 边界；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - `rl_training_runtime_seat_env.py` 的 tradability cache 包装层仍保留 legacy public surface 类型，后续若治理应纳入 SeatPortfolioEnv wrapper contract 专项。

### `rl_training_runtime_reward_shaping_helpers.py` reward candidate shaping 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 reward candidate shaping 的 horizon return、retrace penalty、extension bonus、early peak decay penalty、false reversal penalty 或最终 `reward_adjustment` 公式的前提下，收窄纯计算 helper 的配置和 payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`、`_dict_or_empty()`、`_float_or_zero()`。
  - 将 `reward_shaping_config` 从可变 `dict[str, Any] | None` 收敛为只读 `Mapping[str, object] | None`，将 `symbol_views` 从 `list[dict[str, Any]]` 收敛为只读 `Sequence[Mapping[str, object]]`，返回值收敛为 `JsonDict`。
  - 将 nested config：`multi_horizon_return_weights`、`extension_gate`、`early_peak_decay_guard`、`false_repair_penalty`、`false_breakout_penalty` 显式收窄后读取。
  - 将 `per_symbol` rows 收窄为 `list[JsonDict]`。
  - 没有改字段名、缺失值默认、future price lookup 次数、各项 penalty/bonus 触发条件或最终公式。
- 验证结果
  - Docker/app：`rl_training_runtime_reward_shaping_helpers.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_reward_shaping_helpers.py` targeted `mypy` 通过。
  - Docker/app：SeatPortfolioEnv reward candidate shaping targeted `pytest` 通过，2 passed。
- 影响面确认
  - 数据源：仅使用 SeatPortfolioEnv symbol views、reward shaping config 和 future price lookup。
  - 生产者：SeatPortfolioEnv `_build_reward_candidate_shaping()` 包装入口。
  - 消费者：SeatPortfolioEnv reward candidate shaping summary、episode reward diagnostics 相关测试。
  - 不改变 RL reward 主公式、observation/action 主语义、训练 manifest、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_reward_shaping_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1852。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 future price callback；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - reward shaping 配置的上游生成仍在 metadata/schedule 层，后续若治理应以配置契约为专项，不和 runtime helper 混改。

### `rl_training_runtime_risk_helpers.py` runtime risk params 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 runtime risk params 获取、asset-specific risk params、阈值默认回退、缺失阈值 fail-closed 或 runtime risk metadata 字段的前提下，收窄风险参数 helper 的动态 payload 边界。
- 治理内容
  - 新增本文件局部 `JsonDict`、`_dict_or_empty()`、`_float_or_default()`。
  - 将 `resolve_runtime_risk_params()` 返回值从 `tuple[dict[str, Any], dict[str, Any]]` 收敛为 `tuple[JsonDict, JsonDict]`。
  - 将 `get_symbol_asset_risk_params()` 返回值收敛为 `JsonDict`。
  - 将 `resolve_symbol_risk_threshold()` 的 `env_risk_params`、`refresh_symbol_env_runtime_state()` 的 `risk_params_override` 从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 没有改 `status` / `error` 字段、`missing_required_risk_thresholds` 错误拼接、`stop_loss_threshold` / `take_profit_threshold` 默认逻辑或 `_seat_runtime_risk_meta` 写入。
- 验证结果
  - Docker/app：`rl_training_runtime_risk_helpers.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_risk_helpers.py` + `rl_training_runtime_seat_env.py` targeted `mypy` 通过。
  - Docker/app：SeatPortfolioEnv runtime risk meta targeted `pytest` 通过，4 passed。
- 影响面确认
  - 数据源：仅使用 risk manager 的 `get_trader_risk_params()`、`asset_specific_risk`、`config` 与 SeatPortfolioEnv risk params override。
  - 生产者：SeatPortfolioEnv `_refresh_symbol_env_runtime_state()` 包装入口。
  - 消费者：SeatPortfolioEnv runtime risk meta、stop-loss/take-profit threshold 读取、runtime risk meta summary 相关测试。
  - 不改变 RL reward、observation/action 主语义、训练 manifest、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_risk_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1848。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 risk manager runtime 对象、metadata builder callback 和 env runtime 对象；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - `rl_training_runtime_seat_env.py` 仍作为 class 包装层保留较多 legacy public surface 类型，后续若治理应做 wrapper contract 专项。

### `rl_training_runtime_helpers.py` broad split / runtime risk meta 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 broad/holdout split 算法、holdout ratio、seed、fallback 逻辑或 runtime risk metadata 字段的前提下，收窄通用 helper 中两个 JSON-like 返回边界。
- 治理内容
  - 新增本文件局部 `JsonDict = dict[str, object]`。
  - 将 `_split_broad_symbols_for_training()` 返回值从 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `_extract_runtime_risk_meta_from_env()` 返回值从 `dict[str, Any]` 收敛为 `JsonDict`。
  - 在 `rl_training_runtime_seat_env.py` 中同步调用方读取：`build_latest_observation_sample()` 的 risk meta 返回契约改为 `JsonDict`，`max_position_size` 用既有 `_safe_float_default()` 显式收窄。
  - 没有改 `broad_train_symbols`、`holdout_symbols`、`holdout_map`、`holdout_strategy`、`max_position_size`、`buy_step_ratio`、`runtime_state_status` 或 `runtime_state_error` 字段。
- 验证结果
  - Docker/app：`rl_training_runtime_helpers.py` + `rl_training_runtime_seat_env.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_helpers.py`、`rl_training_runtime_seat_env.py`、`rl_serving_runtime.py` targeted `mypy` 通过。
  - Docker/app：runtime risk meta targeted `pytest` 通过，5 passed。
  - Docker/app：broad split targeted `pytest` 通过，1 passed。
- 影响面确认
  - 数据源：仅使用训练内存态 broad symbol map、symbol env runtime risk meta 与 existing metadata builder。
  - 生产者：RL training runtime helper。
  - 消费者：RL training runtime split 逻辑、SeatPortfolioEnv latest observation sample、RL serving runtime risk meta 对齐测试。
  - 不改变 RL reward、observation/action 主语义、训练 manifest、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1846。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 provider 初始化、process lock、env runtime 对象和 DataFrame map 边界；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - `rl_serving_runtime.py` 仍是高频热点，但它属于 serving 决策入口，后续若治理必须单独做 serving input/output contract 分层，不建议机械扫。

### `rl_training_runtime_training_setup_helpers.py` training setup context 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 selection 后训练前置上下文拼装字段、curriculum window、observation/action contract、effective symbol maps 或训练输入对象的前提下，收窄 setup context 的固定返回契约。
- 治理内容
  - 新增本文件局部 `JsonDict`、`TrainingSetupContext(TypedDict)`、`_dict_or_empty()`、`_list_or_empty()`、`_int_or_default()`。
  - 将 `meta`、`candidate_snapshot_facts`、`fine_selection_policy`、`broad/fine stats`、`strategy_snapshot` 等 JSON-like 入参从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 将 `build_training_setup_context()` 返回值从宽泛 `dict[str, Any]` 收敛为固定 key 的 `TrainingSetupContext`，明确区分 `meta` / `selection_fact` / `curriculum_plan` / `observation_contract` / `action_space_identity` 与 three effective maps。
  - `broad_train_map_effective`、`fine_map_effective`、`holdout_map_effective` 仍按原对象透传；没有改训练 DataFrame map 内容、裁剪窗口、fallback 逻辑或 selection fact 字段。
- 验证结果
  - Docker/app：`rl_training_runtime_training_setup_helpers.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_training_setup_helpers.py` + `rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：training setup / holdout / selection fact targeted `pytest` 通过，4 passed。
- 影响面确认
  - 数据源：仅使用 selection 后内存态 symbol maps、candidate snapshot facts、stats、curriculum/observation/action contract builders。
  - 生产者：RL training runtime selection 后 setup helper。
  - 消费者：`rl_training_runtime.py` 训练前置上下文拆包、后续 training/eval flow 的 effective maps。
  - 不改变 RL reward、observation/action 主语义、训练 manifest、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_training_setup_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1836。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 builder callbacks 和 map values 中的 DataFrame/runtime 对象；这些不是本轮 `dict[str, Any]` 逃逸问题。
  - `rl_training_runtime_training_flow_helpers.py` 仍包含训练 env 构建与 PPO learn flow 相关动态结构，后续若治理应单独做 training flow context 专项，不和 setup context 混改。

### `rl_training_runtime_feature_runtime_helpers.py` sector/market feature runtime 初始化类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 observation profile switches、sector provider / market env service 初始化、calibration metadata、probe feature names 或 post-eval gate 行为的前提下，收窄 feature runtime 初始化 payload 的类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`、`SectorFeatureRuntime(TypedDict)`、`_dict_or_empty()`。
  - 将 `_initialize_sector_feature_runtime()` 的 `meta` 收敛为可写 `JsonDict`，`observation_profile_diag` 收敛为只读 `Mapping[str, object]`，返回值收敛为固定 key 的 `SectorFeatureRuntime`。
  - 将 `_initialize_market_env_feature_runtime()` 的 `meta` / `observation_profile_diag` 同步收窄，并对 `requested_switches`、`sector_features`、`market_env_features`、`market_env_probe_features` 先显式收窄后读取或写回。
  - 保持原有缺省开关、异常降级、disabled reason、calibration 字段、market env metadata 字段和 probe feature names 写入语义；没有改 observation/action、reward、模型产物、manifest 或 scheduler 消费。
- 验证结果
  - Docker/app：`rl_training_runtime_feature_runtime_helpers.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_feature_runtime_helpers.py` + `rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：feature metadata initializer targeted `pytest` 通过，1 passed。
- 影响面确认
  - 数据源：仅使用 observation profile diagnostic payload、sector calibration snapshot、market env probe feature contracts。
  - 生产者：RL training runtime feature initialization helpers。
  - 消费者：`rl_training_runtime.py` feature runtime 初始化拆包、feature metadata contract 测试。
  - 不改变 RL reward、observation/action 主语义、训练 manifest、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_feature_runtime_helpers.py` 显式 `dict[str, Any]` 当前复查计数：9。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1830。
- 未治理项及原因
  - `_build_post_eval_gate_and_compare_payloads()` 仍保留 9 行显式 `dict[str, Any]`。该 wrapper 直接连接 eval diagnostics、promotion compare score 和 post-eval gate payload，继续收窄会进入 `rl_training_runtime_eval_flow_helpers.py` / promotion 评估主链，必须单独做 eval flow contract 专项，不能混在 feature runtime 初始化批次里机械治理。

### `lgbm_training_runtime_ranker_config.py` ranker config 固定 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 LGBM ranker feature contract、训练窗口、market-state sample weight、feature scope plan、训练样本、标签、模型产物或 manifest 字段的前提下，收窄 ranker config/helper 的固定 payload 类型边界。
- 治理内容
  - 在 `lgbm_training_runtime_ranker_config.py` 新增 `LgbmFeatureContract`、`LgbmTrainWindow`、`MarketState`、`FeatureScopeSpecNormalized`、`FeatureScopeResolved`、`FeatureScopeTracking` 等局部 `TypedDict`。
  - 将 feature contract、train window、market state、feature scope spec/plan/resolved scope 等固定结构从宽泛 `dict[str, Any]` 收敛为明确契约。
  - 将 sample weight summary、failure payload、training parameter snapshot、post-fit diagnostics、model artifact/result payload 的只读输入继续用 `Mapping[str, object]` / `JsonDict` 收窄。
  - 在 `lgbm_training_runtime.py` 仅做调用方类型适配：显式标注 effective feature-scope spec、收窄 `feature_cols` 列表读取、对 paired-control cache persist 参数做类型 cast、用既有 `_dict_or_empty()` 读取 diagnostics 子 payload。
- 验证结果
  - Docker/app：`lgbm_training_runtime_ranker_config.py` + `lgbm_training_runtime.py` targeted `ruff` 通过。
  - Docker/app：`lgbm_training_runtime_ranker_config.py` + `lgbm_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：LGBM train window / sample weights / feature contract targeted `pytest` 通过，10 passed。
  - Docker/app：LGBM feature-scope training-entry targeted `pytest` 通过，2 passed。
- 影响面确认
  - 数据源：仅使用 LGBM ranker 配置、feature supply registry、market-state feature columns、feature-scope spec 和训练入口内存态 payload。
  - 生产者：LGBM ranker config/helper 与训练入口。
  - 消费者：LGBM weekly/manual training runtime、manifest/result payload、feature-scope tests。
  - 不改变训练标签、样本构建、LightGBM 参数取值、模型产物、latest/history/manifest 指针、scheduler 消费或正式交易链路。
- 当前效果
  - `lgbm_training_runtime_ranker_config.py` 显式 `dict[str, Any]` 当前复查计数：5。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1809。
- 未治理项及原因
  - `lgbm_training_runtime_ranker_config.py` 剩余 5 行集中在 `_prepare_lgbm_ranker_training_inputs()` 的训练输入主流程参数和 data quality 临时 payload；继续治理会进入模型训练输入/质量门禁主链，需单独做 LGBM training input contract 专项。
  - `lgbm_training_runtime.py` 仍是 LGBM 训练 canonical 入口，保留大量动态 payload；后续若治理必须以训练入口分层为专项，不建议为了数字继续硬扫。

### `trading_plan_offline_evaluation_service_report_generators.py` team arbitration compare 报告契约专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变离线评估计算、回放、paper trading、Team Gate 权重、订单、仓位或资金语义的前提下，收窄 offline eval 报告中 team/default arbitration weight policy compare 的固定 payload 边界。
- 治理内容
  - 在 report generator 中新增 `TeamArbitrationMarketEnvBiasPayload` 与 `TeamArbitrationWeightPolicyComparePayload` 两个局部 `TypedDict`。
  - 将 `_build_team_arbitration_weight_policy_compare()` 的输入从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，返回值收敛为固定 compare payload。
  - 在 `trading_plan_offline_evaluation_service.py` 增加 `_int_or_zero()`，修正 `h3_order_attributed_count` 从 `object` 直接 `int()` 的类型逃逸。
- 验证结果
  - Docker/app：offline eval report generator + main wrapper targeted `ruff` 通过。
  - Docker/app：offline eval report generator + main wrapper targeted `mypy` 通过。
  - Docker/app：offline eval smoke、H3 attribution、performance_metrics contract targeted `pytest` 通过，5 passed。
- 影响面确认
  - 数据源：只读取已生成 team/default plan 的 `diagnostics.arbitration_weights` 与 H3 order attribution summary。
  - 生产者：offline evaluation report generator 与主 wrapper 的窗口诊断快照。
  - 消费者：offline eval report `inputs.team_arbitration_weight_policy_compare`、H3 attribution snapshot 测试、performance_metrics contract 测试。
  - 不改变 UnifiedTrainingEvaluator、EvaluationResult/PerformanceMetrics、回放引擎、收益指标、订单执行、Team Gate 权重应用、scheduler、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_offline_evaluation_service_report_generators.py` 显式 `dict[str, Any]` 当前复查计数：37。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1807。
- 未治理项及原因
  - report generator 仍有大量 `dict[str, Any]` 分布在 paper trading replay、portfolio/trade/order history、policy tuning、market env by date 等主报告流程；这些字段直接承载回放事实和正式评估报告，不应一次性机械 TypedDict 化。
  - 后续若继续治理，应优先选择单个固定 report section 或 facts-only summary，而不是整文件重塑。

### `rl_training_runtime_schedule.py` repeat schedule payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 RL repeat 训练编排、selection mode、seed 生成、best repeat 选择、continue override、模型产物或 scheduler 正式消费语义的前提下，收窄 repeat plan / repeat summary / repeat search / continue override 的外围 payload 类型边界。
- 治理内容
  - 在 `rl_training_runtime_schedule.py` 新增本文件局部 `JsonDict` / `JsonRows`，将 repeat plan、repeat candidate report、repeat summary、canonical repeat result、best candidate merge、continue override、repeat search signature/reuse diagnostics 等返回值从显式 `dict[str, Any]` 收敛为固定 JSON-like 边界。
  - 将 metadata、result、repeat plan/results、candidate reports、continue overrides 等输入从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]` / `Sequence[Mapping[str, object]]`。
  - 将动态整数读取统一改为 `_safe_int_value()` 或 scheduler mixin 局部 `_int_or_zero()`，避免从 `object` 直接 `int()`。
  - 在 `scheduler_training_mixin_rl_training.py` 仅做调用方适配：对 `extra_metadata`、`repeat_index`、`seed`、`repeat_total`、`repeat_seed_offset`、`repeat_seed_stride` 先显式收窄再消费。
  - 没有改 repeat_runs 上限、repeat_seed_stride、same_pool/new_pool 选择逻辑、candidate 排名规则、manifest rehydrate 路径、训练执行参数或 scheduler task 入口。
- 验证结果
  - Docker/app：`rl_training_runtime_schedule.py`、`rl_training_runtime.py`、`scheduler_training_mixin_rl_training.py` targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_schedule.py`、`rl_training_runtime.py`、`scheduler_training_mixin_rl_training.py` targeted `mypy` 通过。
  - Docker/app：repeat plan / repeat summary / scheduler repeat consumption targeted `pytest` 通过，13 passed + 2 passed。
- 影响面确认
  - 数据源：仅使用训练编排内存态 metadata、repeat plan/results、manifest path 只读 rehydrate 与 candidate report payload。
  - 生产者：RL training repeat schedule helper 与 scheduler training mixin。
  - 消费者：RL training runtime repeat 编排、scheduler RL training task repeat 消费、repeat plan/summary 契约测试。
  - 不改变 RL reward、observation/action、训练样本、模型产物、latest/history/manifest、scheduler 正式 request 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_schedule.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1768。
- 未治理项及原因
  - 本文件显式 `dict[str, Any]` 已清零。仍保留必要动态类型，例如 manifest JSON 读取后的 `object` 边界、外部训练结果 payload 和 scheduler mixin 内部 legacy `dict[str, Any]` 调用面；这些不是本轮 repeat schedule 契约逃逸问题。
  - `scheduler_training_mixin_rl_training.py` 仍有较多动态 payload，但它贴近正式调度编排入口；后续若治理必须单独做 scheduler task contract 专项，不建议和 repeat schedule helper 混扫。

### RL training attach / selection helper 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 RL 训练 broad/fine feature attach 顺序、provider 调用、selection artifact 复用、formal universe 限制、候选顺序策略或训练数据内容的前提下，收窄三个外围 helper 的 metadata / return payload 类型边界。
- 治理内容
  - `rl_training_runtime_broad_attach_helpers.py`：新增 `JsonDict`、`BroadAttachResult(TypedDict)` 与 `_json_bucket()`，将 `meta` 和返回 payload 从显式 `dict[str, Any]` 收敛为固定 JSON-like / TypedDict 边界。
  - `rl_training_runtime_fine_attach_helpers.py`：新增 `JsonDict` 与 `_json_bucket()`，将 fine attach metadata bucket 从显式 `dict[str, Any]` 收敛为 JSON-like 边界。
  - `rl_training_runtime_selection_helpers.py`：新增 `SelectionAndBroadLoadResult(TypedDict)`、`JsonDict`、`_json_dict()`、`_list_value()`，将 selection artifact、pool filter、返回 payload 从显式 `dict[str, Any]` 收敛为固定结构。
  - `rl_training_runtime.py` 仅做调用方类型适配：`ordered_prefix_target` 改用既有 `_safe_int()` 读取，默认仍为 0。
  - 没有改 symbol 选择、OHLCV 加载、feature attach、market-env frame 复用、candidate order prefix、fallback/backfill 或任何训练 reward/observation/action 语义。
- 验证结果
  - Docker/app：三个 helper + `rl_training_runtime.py` targeted `ruff` 通过。
  - Docker/app：三个 helper + `rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：selection/feature attach targeted `pytest` 通过，6 passed。
- 影响面确认
  - 数据源：仅使用训练编排内存态 meta、selection artifact JSON、formal stock pool、broad/fine symbol map 和 feature provider 返回。
  - 生产者：RL training runtime selection / broad attach / fine attach helper。
  - 消费者：`rl_training_runtime.py` 训练入口、selection artifact 复用、market-env feature attach 测试、candidate order policy 测试。
  - 不改变训练样本来源、训练标签、reward、observation/action、模型产物、latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_broad_attach_helpers.py`、`rl_training_runtime_fine_attach_helpers.py`、`rl_training_runtime_selection_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1761。
- 未治理项及原因
  - 三个 helper 内仍保留 provider/callback 的必要 `Any`，因为这些函数接收外部服务对象和注入函数；本批只治理 JSON-like payload，不把 DI 调用面伪装成稳定数据契约。
  - `rl_training_runtime_training_flow_helpers.py`、`rl_training_runtime.py`、`lgbm_training_runtime.py` 等训练入口仍有动态 payload，但更接近训练主流程和模型产物，后续应单独 no-write 分层后再决定是否治理。

### `scheduler_training_mixin_market_env_training.py` facts-only refresh payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv 训练任务入口、daily facts 刷新、market breadth / sector resonance facts-only 刷新、失败跳过策略或模型产物写入的前提下，收窄 scheduler MarketEnv 任务中的 JSON-like payload 边界。
- 治理内容
  - 新增本文件局部 `JsonDict`、`_int_or_default()`、`_str_or_none()`、`_string_list()`。
  - 将 `_as_dict()`、`_refresh_market_breadth_daily_facts()`、`_refresh_sector_resonance_daily_facts()` 返回值从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `meta` / `extra_meta` 从显式 `dict[str, Any]` 收敛为 `JsonDict`，并对 `index_universe`、`market_env_lookback_days`、`cadence_weeks`、`window_days`、`as_of_date`、`sampling_strategy` 先显式收窄再传给训练/刷新函数。
  - 没有改 `facts_refresh_only` 分支、`ensure_active_market_env_daily_facts_ready()` 调用、`generate_market_breadth_daily_report()` / `generate_sector_resonance_daily_report()` 写盘参数、cadence gate 或训练 runtime 调用。
- 验证结果
  - Docker/app：`scheduler_training_mixin_market_env_training.py` + `scheduler_training_mixin.py` targeted `ruff` 通过。
  - Docker/app：`scheduler_training_mixin_market_env_training.py` + `scheduler_training_mixin.py` targeted `mypy` 通过。
  - Docker/app：MarketEnv scheduler refresh / task registry targeted `pytest` 通过，5 passed。
- 影响面确认
  - 数据源：仅使用 scheduler task metadata、MarketEnv daily facts runtime 返回、market breadth / sector resonance facts-only report 返回。
  - 生产者：scheduler MarketEnv training/facts refresh mixin。
  - 消费者：scheduler training wrapper、daily workflow MarketEnv facts refresh、task registry。
  - 不改变 MarketEnv 训练目标、模型产物、latest/history/manifest 指针、RL reward/observation/action、正式 request 消费、订单、仓位或资金语义。
- 当前效果
  - `scheduler_training_mixin_market_env_training.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1756。
- 未治理项及原因
  - `state_store.py` 的 `DataUpdateTask.metadata` 仍保留 `dict[str, Any]`。它是 scheduler 全局任务契约，被 docs 标为高风险调度契约；不应在本批为了清 1 个计数而改全局 metadata 语义。
  - scheduler 其它 mixin 仍有动态 payload，后续只能按单个 facts-only / readout task 专项治理，不能一次性扫 scheduler 主链。

### `score_return_calibration_service.py` facts-only calibration report 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 Score->Return 校准公式、governed/paper readiness、样本过滤、窗口选择、history/last 写盘路径或正式消费者读法的前提下，收窄 calibration report 的 JSON-like payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` / `JsonRows` / `_json_bucket()`，将 JSON 读写、plan payload、signals、bucket summary、主 report、写盘 payload 从显式 `dict[str, Any]` 收敛为 JSON-like 边界。
  - 将 `_load_json_dict()`、`_safe_dict()`、`_extract_signals()`、`_pick_score_from_signal()`、`_is_policy_hold_carry_forward_without_score()`、`_summarize_bucket()`、`generate_score_return_calibration_report()`、`write_score_return_calibration_ssot()` 的输入/返回边界收窄。
  - 将内部 `_load_plan_payload_for_window()`、`_bucketize_and_summarize()`、`_count_insufficient_buckets()`、`_compute_ready()` 的 payload 容器收窄为 `JsonDict` / `JsonRows`。
  - 补 `_int_or_zero()`，并将 `policy_original_target_position` 与 `overall.n_samples` 的动态读取改为显式收窄。
  - 顶层 `out` 改为 `JsonDict` 后，用 `inputs_payload` / `diagnostics_payload` 明确深层写入，保持原字段名和输出结构不变。
- 验证结果
  - Docker/app：`score_return_calibration_service.py` targeted `ruff` 通过。
  - Docker/app：`score_return_calibration_service.py` targeted `mypy` 通过。
  - Docker/app：score-return calibration unit tests 通过，10 passed。
  - Docker/app：exit policy / position sizing / three-case consumer tests 通过，22 passed。
- 影响面确认
  - 数据源：仍只读 `runtime_data/trading_plan_offline_eval_history`、governed-safe plan root、交易日历、本地行情与配置中的 backtest 成本假设。
  - 生产者：Score->Return calibration facts-only 服务。
  - 消费者：`exit_policy_offline_compare_service.py`、`position_sizing_mode_offline_compare_service.py`、`max_position_size_offline_compare_service.py`、exit policy / position sizing 计划生成模块、工具脚本和只读诊断。
  - 不改变 `score_return_calibration_last.json` / history 路径、`ready_for_governed_enforce` / `ready_for_paper_enforce` 语义、bucket 规则、样本门槛、selector score policy、正式交易计划、订单、仓位、资金或 scheduler 主循环。
- 当前效果
  - `score_return_calibration_service.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1737。
- 未治理项及原因
  - 下游 `exit_policy`、`position_sizing`、`offline_compare` 仍有各自动态 payload；它们直接消费 calibration readiness 并可能影响计划诊断或 sizing 对照，后续只能按各自专项治理。
  - 不迁移历史 `score_return_calibration_last.json` / history 文件；本批只收窄代码边界，不改历史产物 schema。

### `trading_plan_generation_service_inverse_vol_governance.py` governed artifacts 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 inverse-vol 公式、cap、missing-vol 阻断、target_position 写法、正式 canonical 输出或订单/仓位/资金语义的前提下，收窄 governed artifacts 生成 helper 的 signals / diagnostics payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` / `SignalMap`，将 `_dict_or_empty()`、`signals`、`vol_evidence`、`diag`、`out_signals` 从显式 `dict[str, Any]` 收敛为固定 JSON-like 边界。
  - 将 `target_position` 读取改为 `_float_or_none()` 显式收窄，避免从动态 object 直接 `float()` 或链式读取。
  - 没有改 inverse-vol 权重归一、min/max position cap、missing volatility fail-closed、诊断字段、governed output 位置或 canonical plan 输出。
- 验证结果
  - Docker/app：`trading_plan_generation_service_inverse_vol_governance.py`、`trading_plan_generation_service.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service_inverse_vol_governance.py`、`trading_plan_generation_service.py` targeted `mypy` 通过。
  - Docker/app：inverse-vol missing-vol guard、trading plan module boundary、trading plan runtime targeted `pytest` 通过，10 passed。
- 影响面确认
  - 数据源：仅使用 plan generation 内存态 signals、vol evidence 与 inverse-vol config。
  - 生产者：trading plan generation 的 governed inverse-vol helper。
  - 消费者：governed artifacts 生成路径、module boundary guard 与 runtime 测试。
  - 不改变正式 canonical plan、订单、仓位、资金、scheduler 消费、模型产物、latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_inverse_vol_governance.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1730。
- 未治理项及原因
  - trading plan generation 其它模块仍有动态 payload，但它们更贴近正式计划生成、候选过滤、账户/组合快照或 Team Gate 信号。后续只能按单个固定 helper / readout 专项治理，不建议为了计数机械扫正式计划生成主链。

### `trading_plan_generation_service_portfolio_snapshot.py` account snapshot payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变账户持仓 schema、股数/权重口径、现金/总资产读取、成本价、purchase lots、行情取价或正式计划生成语义的前提下，收窄 portfolio snapshot helper 的 JSON-like payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` / `JsonRows`，将 `_dict_or_empty()`、`_load_json_dict()`、purchase lots 收集、`portfolio_snapshot`、`diag`、`position_details_by_symbol` 从显式 `dict[str, Any]` 收敛为 JSON-like 边界。
  - 将 `account_config` 入参从 `Any | None` 收敛为 `object | None`，进入函数后只在 `dict` 分支复制成 `JsonDict` 再读取。
  - 将 `total_value`、`cash`、`shares`、`cost_price` 的动态读取统一经过既有 `_safe_float()`，保留“无效值回退默认值/0”的原语义。
  - 没有改 `account_positions_v1`、legacy float share count 兼容读法、持仓权重计算、`market_data` 字段、`position_details` 字段或 seat ledger purchase lots 合并逻辑。
- 验证结果
  - Docker/app：`trading_plan_generation_service_portfolio_snapshot.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service_portfolio_snapshot.py` targeted `mypy` 通过。
  - Docker/app：account positions schema、trading plan module boundary、trading plan runtime targeted `pytest` 通过，13 passed。
- 影响面确认
  - 数据源：仅使用 `account_config` 内存态、可选 seat ledger JSON、UnifiedDataManager last close helper。
  - 生产者：trading plan generation portfolio snapshot helper。
  - 消费者：trading plan generation runtime、account positions schema 测试、module boundary guard。
  - 不改变正式订单、仓位、资金、scheduler 消费、模型产物、latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_portfolio_snapshot.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1723。
- 未治理项及原因
  - portfolio snapshot 的 legacy float positions 兼容读法仍保留，因为现有测试明确保护其作为“可观测股数兼容”而非权重读取；删除兼容会改变历史 account_config 消费语义，需单独确认。
  - trading plan generation 主流程仍有大量动态 payload，直接影响候选、signals、orders、diagnostics；后续应继续只挑固定 helper/readout 小批治理，不建议整条主链机械 TypedDict 化。

### `trading_plan_generation_service_auto_exclusions.py` 本地数据剔除 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变本地数据 preflight、候选池剔除、短历史/落后数据 fail-fast、停牌/零成交量剔除或正式计划生成消费语义的前提下，收窄 auto-exclusions 的输入/诊断 payload 类型边界。
- 治理内容
  - 新增 `JsonDict`、`_DataManagerLike`、pandas-like volume frame Protocol、`_dict_or_empty()`、`_list_or_empty()`、`_float_or_none()`、`_last_volume_or_none()`。
  - 将 `snapshot` / `context` 入参从显式 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，将 `diag` / preflight summary / preflight error 返回收敛为 `JsonDict`。
  - 将 `data_manager` 入参从 `Any | None` 收敛为 `object | None`，只在非空分支按 `_DataManagerLike` Protocol 调用 `get_stock_data()`。
  - 将成交量读取集中到 `_last_volume_or_none()`，保持 “缺 bar => 剔除；volume<=0 => 剔除；无 volume 字段不额外剔除” 的原行为。
  - 没有改候选排序、`max_candidate_eval_per_trader`、manual/auto exclusions 合并、短历史/落后数据阈值、preflight 写报告参数或正式计划输出字段。
- 测试补充
  - 新增 `tests/unit/zservices/test_trading_plan_generation_auto_exclusions.py`，覆盖 data_manager 缺失、空 snapshot、snapshot 零成交量剔除、symbol list 缺 bar 剔除与 context 保留。
- 验证结果
  - Docker/app：`trading_plan_generation_service_auto_exclusions.py` + 新增测试 targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service_auto_exclusions.py` + 新增测试 targeted `mypy` 通过。
  - Docker/app：auto-exclusions targeted `pytest` 通过，4 passed。
- 影响面确认
  - 数据源：仅使用 stock-selection snapshot、plain symbol list、local market data preflight 返回、data manager 单日行情。
  - 生产者：trading plan generation auto-exclusions helper。
  - 消费者：plan inputs snapshot context、manual/auto exclusions 合并、module boundary/runtime tests。
  - 不改变订单、仓位、资金、scheduler 消费、模型产物、latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_auto_exclusions.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1717。
- 未治理项及原因
  - trading plan generation 剩余热点主要集中在正式主流程、Team signals、held-action helpers、orders/portfolio/report payload；它们直接影响候选、signals、订单诊断或账户语义，后续应继续按单个固定 helper 或只读 report 小批治理。
  - 本批不迁移或删除任何历史 exclusions 产物；只收窄代码边界并补行为测试。

### `account_ledger.py` 账户事件账本 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变账户事件 JSONL 写盘路径、append-only 行为、deposit/withdraw/fill 校验、费用校验、seat 字段保留或上游显式写账本授权语义的前提下，收窄账户事件账本的输入/输出 payload 类型边界。
- 治理内容
  - 在 `account_ledger.py` 新增 `JsonDict = dict[str, object]`，将 `append_event()` 入参从显式 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 将 `load_events()` / `_normalize_event()` 返回值从 `dict[str, Any]` 收敛为 `JsonDict`，并用独立 `payload_out` 承载规范化后的可写 payload。
  - 保留原有字段规范化：`amount`、`symbol`、`side`、`quantity`、`price`、`fees_total`、`owner_trader`、`seat_id`、`policy_scope`、`override_reason`。
  - 在 `account_snapshot_service.py` 仅做消费者类型适配：ledger event 的 `payload` 先通过既有 `_dict_or_empty()` 收窄再读取；没有改现金、仓位、fees、seat cash 或 snapshot 构建逻辑。
- 验证结果
  - Docker/app：`account_ledger.py` targeted `ruff` / `mypy` 通过。
  - Docker/app：`account_ledger.py`、`account_snapshot_service.py`、`account_reconciliation_service.py`、`trading_plan_offline_evaluation_service.py` targeted `mypy` 通过。
  - Docker/app：账户快照、账户对账、offline eval paper fills、paper trading fill ingest targeted `pytest` 通过，31 passed。
- 影响面确认
  - 数据源：只读/写 `runtime_data/accounting/account_events.jsonl` 或测试传入的临时 ledger path。
  - 生产者：显式授权的 paper fill ingest、人工/正式入口 append event。
  - 消费者：`AccountSnapshotService`、`AccountReconciliationService`、paper trading fill ingest 相关报告。
  - 不改变正式订单生成、交易计划、scheduler 消费、模型产物、latest/history/manifest。
- 当前效果
  - `account_ledger.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1712。
- 未治理项及原因
  - `account_snapshot_service.py` 仍有较多动态 payload，涉及现金、持仓、seat ledger、账户快照修复和正式计划消费；后续若治理必须按账户快照专项设计，不能和账本事件 normalization 混改。
  - 本批不迁移或重写历史 `account_events.jsonl`；只收窄代码契约和消费者读取边界。

### `paper_auto_evolution_service.py` paper-only 自动进化 payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 paper-only 自动进化 gates、manual ack、paper_active 写盘路径、history 写盘、TradingPolicy override 构建或 scheduler metadata 消费语义的前提下，收窄 paper auto evolution 的 JSON-like payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict = dict[str, object]`，将 JSON 读取、配置、required-open-day gap gate、gate diagnostics、decision evidence、主返回 summary 从显式 `dict[str, Any]` 收敛为 `JsonDict` / `Mapping[str, object]`。
  - 将 `_find_baseline_row()`、`_extract_gate_inputs()`、`_passes_gates()`、`_build_decision_evidence()`、`_format_reason_human()` 的输入/返回边界收窄为只读 `Mapping` 或 JSON-like 固定容器。
  - 将 `out["inputs"]` 的嵌套写入拆为局部 `inputs: JsonDict`，避免对 `object` 链式写入；阈值/覆盖率/展示格式均通过既有 `_safe_int()`、`_safe_float()`、`_float_or_none()`、`_safe_list()` 显式收窄。
  - 没有改 `enabled` 默认值、manual ack item_id、gates 阈值、raw snapshot / paper feedback / gap repair 阻断逻辑、`paper_active/trading_policy_config.json` 写入条件或 history 命名。
- 验证结果
  - Docker/app：`paper_auto_evolution_service.py` targeted `ruff` 通过。
  - Docker/app：`paper_auto_evolution_service.py` targeted `mypy` 通过。
  - Docker/app：paper auto evolution targeted `pytest` 通过，4 passed。
- 影响面确认
  - 数据源：只读 `trading_policy_tuning_last.json`、paper feedback、raw snapshot coverage、required-open-day gap repair、manual review ack；写入仅限 paper lane 的 `runtime_data/paper_active` last/history。
  - 生产者：TradingPolicy tuning/offline-eval 证据链。
  - 消费者：scheduler offline eval mixin metadata、trading policy chain evidence、cloud review payload、system overview 读板。
  - 不改变正式订单、资金、仓位、scheduler 正式 request 消费、模型产物、latest/history/manifest。
- 当前效果
  - `paper_auto_evolution_service.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1697。
- 未治理项及原因
  - 本批不迁移历史 `paper_auto_evolution_last/history` 文件；只收窄代码边界和既有测试覆盖。

### paper / LGBM promotion evidence payload 类型边界专项（2026-07-07，北京时间）

- 我们想做什么
  - 在不改变 paper 风控 promotion 生效规则、manual ack、paper_active 写盘路径、LGBM registry 自动晋级、旧模型清理或 scheduler metadata 消费语义的前提下，收窄 promotion evidence 服务的 JSON-like payload 类型边界。
- 治理内容
  - `paper_risk_management_promotion_service.py` 新增 `JsonDict`，将 JSON 读取、配置、paper metrics、主返回 summary、active override payload、history payload 从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `dict[str, object]`。
  - `paper_risk_management_promotion_service.py` 新增 `_safe_float()` / `_safe_int()`，将 drawdown、sharpe、return、portfolio days、schema version、max position cap 等动态读取改为先收窄再转换。
  - `paper_risk_management_promotion_service.py` 将 `inputs`、`artifacts`、`decision` 拆为局部 `JsonDict`，避免 `out["..."]` 深层 object 链式写入。
  - `stock_selector_auto_promotion_service.py` 新增 `JsonDict` / `JsonMap`，将 manifest、registry current/history、decision、gate、recent window、artifact cleanup、notice report 从显式 `dict[str, Any]` 收敛为 JSON-like 边界。
  - 没有改 paper 风控阈值、`paper_risk_management_promotion:{window_end}` ack item_id、active override / last / history 路径、LGBM required traders、registry adopt 行为、旧模型保留/删除规则、通知文案或 scheduler 失败判定。
- 验证结果
  - Docker/app：两个 promotion 服务和对应测试 targeted `ruff` 通过。
  - Docker/app：两个 promotion 服务 targeted `mypy` 通过。
  - Docker/app：paper risk management promotion、stock selector auto promotion、LGBM weekly scheduler consumer targeted `pytest --no-cov` 通过，12 passed。
- 影响面确认
  - 数据源：`runtime_data/paper_trading_last.json`、manual review ack、paper_active override/last/history、LGBM manifest、stock selector registry、stock_selection_history、models/stock_selection_lgbm_ranker。
  - 生产者：paper trading/offline eval 证据链、LGBM 周训 manifest。
  - 消费者：scheduler offline eval mixin、scheduler LGBM weekly training mixin、promotion review / manual review / context hub 读板。
  - 不改变正式订单、资金、仓位、RL reward/observation/action、模型 latest/history/manifest 指针结构或 scheduler 正式 request 消费入口。
- 当前效果
  - `paper_risk_management_promotion_service.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `stock_selector_auto_promotion_service.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1675。
- 未治理项及原因
  - `stock_selector_config_registry.py` 自身仍有动态 manifest/metadata payload，属于正式 selector registry 契约核心；后续若治理，需要单独 registry schema 专项，不能夹在 promotion report 中顺手改。
  - 本批不迁移历史 `paper_risk_management_promotion_last/history`、`stock_selector_auto_promotion_last/history` 或 registry 文件；只收窄代码边界和既有消费者测试。

### `trading_account_reset_service.py` reset manifest payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变纸面账户 reset 归档目标、删除安全检查、新 epoch 写入、空仓 seed、account config 生成、非账户证据清理或 scheduler reset 消费语义的前提下，收窄 reset 服务的 manifest / seed / archive payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`，将 `_safe_read_json_dict()`、`_copy_to_archive()`、`_build_seed_paper_trading_payload()`、`_archive_targets()`、`execute_trading_account_reset()`、`execute_non_account_artifact_cleanup()` 的返回从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 将 `_write_json()` 入参从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 新增 `_dict_or_empty()`，将 postcheck 中 `positions_count` 与 `seat_summary` 的动态读取改为先收窄再读取。
  - 没有改 `_CORE_RESET_ARCHIVE_TARGETS` / `_NON_ACCOUNT_ARTIFACT_TARGETS`、`_remove_path()` 安全检查、archive 路径、epoch payload 字段、seed paper trading 字段、account config 写盘或 cleanup manifest 字段。
- 验证结果
  - Docker/app：`trading_account_reset_service.py` targeted `ruff` 通过。
  - Docker/app：`trading_account_reset_service.py` targeted `mypy` 通过。
  - Docker/app：account reset service + scheduler reset targeted `pytest --no-cov` 通过，7 passed。
- 影响面确认
  - 数据源：测试中只使用 `tmp_path` 下的 reports/runtime_data；生产路径仍是 `runtime_data/reset_archives`、`runtime_data/accounting`、`runtime_data/paper_trading_last.json` 等既有路径。
  - 生产者：scheduler 正式 `TRADING_ACCOUNT_RESET` 任务调用的 accounting reset 服务。
  - 消费者：scheduler reset 入口、account snapshot seed、reset archive manifest、howto 文档和 reset 单测。
  - 不改变正式订单、仓位、资金交易执行、模型产物、latest/history/manifest、scheduler 正式 request 消费入口；本批没有执行真实 reset，只运行测试临时目录验证。
- 当前效果
  - `trading_account_reset_service.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1667。
- 未治理项及原因
  - `scheduler_trading_account_reset.py` 和 `state_store.py` 仍各有少量动态 metadata，但它们属于 scheduler 调度契约 / 高危维护任务编排边界；后续若治理，需要单独 scheduler metadata contract 专项，不建议为了清 1 个计数顺手改。
  - 本批不迁移任何 reset archive 历史文件，不改真实运行时数据，只收窄代码边界和既有测试覆盖。

### `team_account_exposure_service.py` facts-only exposure payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变团队账户暴露快照的 same-symbol / industry / theme 计算、facts-only 语义、last/history 写盘路径或交易计划 diagnostics 消费语义的前提下，收窄 team account exposure 的 JSON-like payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`，将 `_safe_dict()`、`_read_json_dict()`、`_load_seat_ledger()`、`_load_latest_stock_basic_snapshot()`、`_load_theme_membership_snapshot()`、`_build_same_symbol_exposure()`、`_aggregate_category_exposure()`、`build_team_account_exposure_snapshot()`、`build_and_persist_team_account_exposure_snapshot()` 的返回从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 将 `signals_list` 相关入参从可变 `list[dict[str, Any]]` 收敛为只读 `Sequence[Mapping[str, object]]`。
  - 新增 `_int_or_zero()` 与 `_append_str_list_value()`，将 category 聚合中的动态计数和列表追加改为显式收窄。
  - 没有改 `TeamAccountExposurePaths`、`runtime_data/team_account_exposure_last.json` / history 路径、行业/主题数据源、同票多席位统计、summary 字段或 plan diagnostics 字段。
- 验证结果
  - Docker/app：`team_account_exposure_service.py` targeted `ruff` 通过。
  - Docker/app：`team_account_exposure_service.py` targeted `mypy` 通过。
  - Docker/app：plan inputs + trading plan artifact contract targeted `pytest --no-cov` 通过，14 passed。
  - Docker/app：PhaseB/team budget broader pytest 中有 2 个失败，失败原因是 `team_seat_budget_snapshot_service.py` 当前要求 25d offline eval report 提供 `effective_25d_evidence.status=ok`，而测试 fixture 仍是旧格式；失败字段为 `performance_evidence.available_horizons`，不是本批 team account exposure 输出字段。本批不在 exposure 类型治理里修改该预算证据口径。
- 影响面确认
  - 数据源：seat ledger JSON、stock basic snapshot、本地 sector/theme member snapshot、signals list。
  - 生产者：team account exposure facts-only 服务。
  - 消费者：trading plan diagnostics、team seat budget snapshot、offline eval shrink/readout、artifact contract tests。
  - 不改变正式订单、仓位、资金、scheduler 消费、模型产物、latest/history/manifest。
- 当前效果
  - `team_account_exposure_service.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1651。
- 未治理项及原因
  - `team_seat_budget_snapshot_service.py` 仍有动态 payload，且当前存在旧测试 fixture 与 `effective_25d_evidence` 新口径不一致的问题；后续应作为独立 team seat budget evidence 专项治理，不能夹在 exposure facts-only 类型收窄中顺手改。
  - `seat_ledger_service.py` 仍有少量动态 payload，但它是账户席位账本 SSOT，涉及正式账户事实；后续若治理，需单独 seat ledger contract 专项。

### `team_seat_budget_snapshot_service.py` evidence/budget payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变团队席位预算计算、facts-only 语义、Team Gate 权重证据要求、last/history 写盘路径或交易计划 diagnostics 消费语义的前提下，解决上一批遗留的 25d performance evidence 测试口径不一致，并收窄 team seat budget 的 JSON-like payload 类型边界。
- 治理内容
  - 将 `_read_json_dict()`、`_as_dict()`、`_dict_at()`、`_load_seat_ledger()`、`_load_offline_eval_performance_evidence()`、`_load_team_budget_arbitration_weights()`、`build_team_seat_budget_snapshot()`、`build_and_persist_team_seat_budget_snapshot()` 的返回从显式 `dict[str, Any]` 收敛为本文件局部 `JsonDict`。
  - 将 signals、risk hard limits、account exposure 等输入从可变 `list[dict[str, Any]]` / `dict[str, Any]` 收敛为只读 `Sequence[Mapping[str, object]]` / `Mapping[str, object]`。
  - 将 arbitration weights、crowded symbol/category、seat performance evidence 等动态读取改为先经 `_as_dict()` / `_as_list()` / `_to_float()` 显式收窄，再参与计算或输出。
  - 将两个生产式 offline eval fixture 补齐 `effective_25d_evidence.status=ok`，保持 25d 正式证据必须显式通过 fair25d/effective gate 的契约；research fallback 测试继续保留旧 coverage 分支，验证降级只在 research arbitration source 下生效。
  - 将 `test_build_and_persist_team_seat_budget_snapshot_consumes_account_exposure` 的 arbitration weights 路径显式隔离到 `tmp_path`，避免单测误读仓库真实 `runtime_data/trading_plan_arbitration_weights_last.json`。
  - 没有放宽 `effective_25d_evidence` 要求，没有改预算权重算法、席位状态/约束原因、same-symbol/industry/theme crowding、风险硬限制、写盘路径或交易计划 diagnostics 字段。
- 验证结果
  - Docker/app：`team_seat_budget_snapshot_service.py` 与 PhaseB/team budget 测试 targeted `ruff` 通过。
  - Docker/app：`team_seat_budget_snapshot_service.py` targeted `mypy` 通过。
  - Docker/app：PhaseB/team budget targeted `pytest --no-cov` 通过，17 passed。
  - Docker/app：plan inputs + trading plan artifact contract targeted `pytest --no-cov` 通过，14 passed。
- 影响面确认
  - 数据源：seat ledger JSON、offline eval last/history report、arbitration weights last report、risk hard limits、team account exposure、signals list。
  - 生产者：team seat budget facts-only 服务。
  - 消费者：trading plan diagnostics、seat state snapshot、PhaseB/team budget tests、trading plan artifact contract tests。
  - 不改变正式订单、仓位、资金、scheduler 消费、模型产物、latest/history/manifest。
- 当前效果
  - `team_seat_budget_snapshot_service.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1629。
- 未治理项及原因
  - `seat_ledger_service.py` 仍有少量动态 payload，但它是账户席位账本 SSOT，涉及正式账户事实；后续如治理，应单独做 seat ledger contract 专项。
  - `team_seat_budget_snapshot_service.py` 仍保留必要 JSON-like `object` 动态边界，因为该服务读取多个运行态报告；本批只消除 `Any` 逃逸，不将运行态 JSON 强行 TypedDict 化。

### `position_sizing_mode_policy_service.py` policy SSOT payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 position sizing auto policy 的 fail-closed 规则、阈值、mode_a/mode_b 选择逻辑、last/history 写盘路径或当前正式默认仓位模式的前提下，收窄 policy SSOT 的 JSON-like payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`，将 `_default_compare_usage_contract()`、`_policy_usage_contract()`、`_try_read_json()`、`get_position_sizing_mode_policy_defaults()`、`generate_position_sizing_mode_policy_report()` 的返回从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 将 `_safe_write_json()` 与 `context` 输入收敛为只读 `Mapping[str, object]`，将 `_as_dict()` / `_dict_at()` 改为统一复制 `Mapping` 的 JSON-like helper。
  - 将主函数中的 `inputs`、`evidence`、`decision`、`diagnostics`、`artifacts` 拆成明确局部 `JsonDict` 容器，避免深层 JSON 对象通过 `Any` 链式写入。
  - 新增 `_float_or_default()` / `_int_or_default()`，将 governance contract 默认阈值和用户 override 参数先显式收窄再参与计算。
  - 没有改 compare batch mode mismatch 的 degraded/fail-closed 行为、stale guard、valid window 计数、收益/回撤约束、reason_human 文案语义、`OUT_LAST` / `OUT_HIST_DIR` 写盘路径或当前正式默认 `market_regime_position_overlay_v1` 口径。
- 验证结果
  - Docker/app：`position_sizing_mode_policy_service.py` targeted `ruff` 通过。
  - Docker/app：`position_sizing_mode_policy_service.py` targeted `mypy` 通过。
  - Docker/app：position sizing mode policy + weekly governance review targeted `pytest --no-cov` 通过，5 passed。
- 影响面确认
  - 数据源：`position_sizing_mode_offline_compare_batch_last.json`、position sizing mode governance contract。
  - 生产者：position sizing mode policy SSOT 服务。
  - 消费者：weekly governance review、`refresh_bayes_evidence_closure.py`、治理/证据读板、显式 `mode_requested=auto` 的 position sizing 证据读取。
  - 不改变正式订单、仓位执行、资金、scheduler 消费、模型产物、latest/history/manifest；当前正式默认仓位模式仍不因本批变更而切到 auto。
- 当前效果
  - `position_sizing_mode_policy_service.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1618。
- 未治理项及原因
  - `position_sizing_mode_policy_service.py` 仍保留必要 JSON-like `object` 动态边界，因为其上游 compare batch 是运行态 JSON；本批只消除 `Any` 逃逸，不新增正式 schema 或第二套 policy 链。
  - `position_sizing_posterior_service.py`、`trading_plan_generation_service_position_sizing.py` 等更靠近正式仓位计算与计划生成，后续若治理需单独做仓位消费者影响面分析，不能顺手扫。

### `scheduler_trading_account_reset.py` initial export preflight payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变纸面账户 reset、首批正式计划导出、scheduler task metadata 字段或任何真实账户/计划状态的前提下，收窄 reset 后首批导出 preflight snapshot 的 JSON-like 返回边界。
- 治理内容
  - 新增本文件局部 `JsonDict` 与 `_json_dict()`，将 `_resolve_initial_export_snapshot()` 返回从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 将 `resolve_effective_as_of_date_from_snapshot_paths()` 返回的动态 `diag` 先复制为 `JsonDict`，再写入 `snapshot_resolution`。
  - 移除本文件对 `Any` 的直接依赖。
  - 没有改 `execute_trading_account_reset()` 的 reset 调用、首批 `TRADER_PLAN_EXPORT` 任务 metadata、等待真实选股快照的 fail-closed 行为、错误处理或 scheduler 调度入口。
- 验证结果
  - Docker/app：`scheduler_trading_account_reset.py` 与对应测试 targeted `ruff` 通过。
  - Docker/app：`scheduler_trading_account_reset.py` targeted `mypy` 通过。
  - Docker/app：scheduler trading account reset targeted `pytest --no-cov` 通过，2 passed。
- 影响面确认
  - 数据源：`runtime_data/stock_selection_history/*_stock_selection_by_trader.json` 与 reset 任务 metadata。
  - 生产者：纸面账户 reset scheduler 入口。
  - 消费者：scheduler reset 任务、首批 trader plan export 任务、reset howto 口径。
  - 不改变正式订单、仓位执行、资金、模型产物、latest/history/manifest；本批未执行真实 reset，只运行测试临时目录验证。
- 当前效果
  - `scheduler_trading_account_reset.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1617。
- 未治理项及原因
  - `state_store.py` 的 `DataUpdateTask.metadata: dict[str, Any]` 仍保留。它是 scheduler 全局任务 metadata 契约，影响所有任务类型，不应为了清 1 个计数顺手改。
  - `scheduler_selection_mixin.py` 等 scheduler mixin 剩余动态 payload 涉及正式调度编排，后续如治理应单独做 scheduler metadata contract 专项。

### `trading_plan_generation_service_effective_limits.py` effective limits payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变当日有效生成限制、TradingPolicy 参数来源、风险权限默认值、订单构建阻断判断或 plan generation 调用壳兼容面的前提下，收窄 effective limits facts-only payload 的类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`，将 `_read_generation_limits_override()`、`_dict_or_empty()`、`_try_load_paper_active_trading_policy_override()`、`_compute_effective_generation_config_for_day()`、`_risk_trade_permissions()` 的返回从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 将 `market_env_evidence`、`policy_config_override`、`risk_hard_limits` 输入从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 保留传给 `derive_policy_params()` 的普通 `dict` 副本：有非空 override 时仍按 override，缺失时仍传 `None`，不改变 TradingPolicy 参数来源判断。
  - 移除本文件对 `Any` / `cast` 的依赖。
  - 没有改 `target_gross_exposure_effective`、`max_orders_per_trader_effective`、`freeze_max_orders_at_base`、风险权限默认值、`_risk_blocks_all_order_building()` 语义或 `trading_plan_generation_service_generate.py` 旧 monkeypatch surface。
- 验证结果
  - Docker/app：`trading_plan_generation_service_effective_limits.py` 与相关 plan generation 测试 targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service_effective_limits.py` targeted `mypy` 通过。
  - Docker/app：risk permission helpers + downstream module inventory guard targeted `pytest --no-cov` 通过，28 passed。
- 影响面确认
  - 数据源：TradingPlanGenerationConfig、MarketEnv evidence、paper-active TradingPolicy override、TradingPolicy SSOT、risk hard limits。
  - 生产者：plan generation effective limits facts-only 模块。
  - 消费者：`trading_plan_generation_service_generate.py`、team diagnostics risk permission helper、downstream guard tests。
  - 不改变正式订单、仓位执行、资金、scheduler 消费、模型产物、latest/history/manifest；本批只收窄读取/输出 payload 类型。
- 当前效果
  - `trading_plan_generation_service_effective_limits.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1606。
- 未治理项及原因
  - `trading_plan_generation_service_exit_policy.py` 仍有 10 处显式 `dict[str, Any]`，但它直接修改信号目标仓位（cap-down），后续治理需单独评估 exit/reduce 语义与正式计划消费者，不应夹在 limits helper 批次中顺手改。
  - `trading_plan_generation_service_order_builder.py` 与 position sizing 相关模块更靠近订单/仓位生成主链，后续应单独做正式交易影响面分析。

### `trading_plan_generation_service_exit_policy.py` cap-down diagnostics payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 ExitPolicy 的 cap-down 行为、ack gate、shadow/enforce 模式、校准桶阈值、目标仓位计算或正式 plan generation 调用语义的前提下，收窄 ExitPolicy 信号输入与 diagnostics payload 的类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` / `SignalMap`，将 `_load_json_dict()`、`apply_exit_policy_to_signals()`、`generate_exit_policy_diagnostics()` 的返回从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 将 `signals` 输入从可变 `dict[str, dict[str, Any]]` 收敛为只读 `Mapping[str, Mapping[str, object]]`，并通过 `_copy_signal_map()` 在函数内部复制为可写普通 dict。
  - 将校准 JSON、bucket rows、`per_symbol`、`out_diag` 等动态 payload 改为 `Mapping` / `JsonDict` 边界。
  - 移除本文件对 `Any` 的直接依赖。
  - 没有改 `EXIT_P10_THRESHOLD`、`REDUCE_TO_FRACTION`、`MIN_BUCKET_SAMPLES_*`、ack item id、manual ack fallback、`shadow`/`enforce` 分支、`target_position` cap-down 计算、`exit_policy_applied/action/reason` 字段或正式生成入口调用方式。
- 验证结果
  - Docker/app：`trading_plan_generation_service_exit_policy.py` targeted `ruff` 通过。
  - Docker/app：`trading_plan_generation_service_exit_policy.py` targeted `mypy` 通过。
  - Docker/app：ExitPolicy diagnostics/enforce targeted `pytest --no-cov` 通过，5 passed。
  - Docker/app：plan generation helper surface + downstream module inventory guard targeted `pytest --no-cov` 通过，26 passed。
- 影响面确认
  - 数据源：`runtime_data/score_return_calibration_last.json` 或显式 calibration path、signals map、manual review ack。
  - 生产者：ExitPolicy cap-down helper。
  - 消费者：`trading_plan_generation_service_generate.py::_apply_position_sizing_and_exit_policy_to_canonical_default_team_signals`、ExitPolicy diagnostics、offline compare 与相关 tests。
  - 不改变正式订单、资金、scheduler 消费、模型产物、latest/history/manifest；本批只收窄读取/输出 payload 类型。
- 当前效果
  - `trading_plan_generation_service_exit_policy.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1596。
- 未治理项及原因
  - `trading_plan_generation_service_order_builder.py`、`trading_plan_generation_service_position_sizing.py`、`trading_plan_contracts.py` 更靠近订单/仓位和正式 artifact contract；后续如治理需单独做正式交易影响面分析。
  - `state_store.py` 的 scheduler 全局 metadata 与 `rl_serving_runtime*` / LGBM training 输入仍属于高风险契约或训练主链，不能为了计数顺手改。

### `rl_serving_runtime_observation.py` live-state observation payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL incumbent serving 模型加载、预测、candidate row 输出、active symbols 选择、T+1 purchase lots 复原或 SeatPortfolioEnv runtime state 注入语义的前提下，收窄 live seat state -> observation helper 的 payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` 与 `_LiveStateSeatEnv` Protocol，将 live-state JSON 输出、position row、projection diagnostics 和 env 注入边界从显式 `dict[str, Any]` / `Any` 收敛为 `Mapping[str, object]` / JSON-like 固定容器。
  - 将 `symbol_to_df` 收敛为 `Mapping[str, pd.DataFrame]`，将 `owned_symbol_positions` / `portfolio_context` 收敛为只读 Mapping 输入。
  - 用本文件局部 `_extract_named_seat_state()` 读取 `seat_state_snapshot.seats`，避免继续依赖旧 helper 的 `dict[str, Any]` 入参。
  - 将 positions、avg_costs、purchase_dates 等 object 动态读取统一走 `_safe_float()` / `_as_dict()` 显式收窄。
  - 没有改 active symbol projection、held-symbol capacity fail-closed、last_price 读取、cash/capital 估算、T+1 lots fallback、`apply_live_runtime_state()` 参数或 serving/training env 对齐语义。
- 验证结果
  - Docker/app：`rl_serving_runtime_observation.py` targeted `ruff` 通过。
  - Docker/app：`rl_serving_runtime_observation.py` targeted `mypy` 通过。
  - Docker/app：RL serving live-state / env snapshot targeted `pytest --no-cov` 通过，6 passed。
- 影响面确认
  - 数据源：portfolio context seat_state_snapshot、owned symbol positions、symbol OHLCV DataFrame、ranked symbols。
  - 生产者：RL serving runtime observation helper。
  - 消费者：`rl_serving_runtime.py` incumbent serving 流程、SeatPortfolioEnv live state 注入、RL serving runtime tests。
  - 不改变正式订单、资金、scheduler 消费、模型产物、latest/history/manifest；本批只收窄 serving observation 输入/输出 payload 类型。
- 当前效果
  - `rl_serving_runtime_observation.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1586。
- 未治理项及原因
  - `rl_serving_runtime.py` 主 serving 编排仍有大量动态 payload，涉及模型加载、bundle/signature、candidate row 和 fail-closed 输出；后续如治理需单独做 RL serving contract 专项。
  - `rl_training_runtime_feature_runtime_helpers.py` 剩余 9 处集中在 post-eval gate/compare wrapper，仍需和 eval flow / promotion compare 契约一起专项治理。

### `rl_training_runtime_feature_runtime_helpers.py` post-eval gate/compare wrapper 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL post-eval quality gate、sector evidence gate、promotion compare summary/score、rolling20/holding-days 诊断、reward/observation/action 或 registry/manifest 写入语义的前提下，收窄 feature runtime helper 暴露给 eval diagnostics 的 wrapper 类型边界。
- 治理内容
  - 将 `_build_post_eval_gate_and_compare_payloads()` 的 eval metrics、recent metrics、trader window metrics、band metrics、meta、compare config 与 curriculum plan 输入从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 将 `build_eval_summary_payload_fn` 收敛为 `Callable[..., JsonDict] | None`，返回值收敛为 `JsonDict` 元组，和 `rl_training_runtime_eval_diagnostics.py` 的真实 helper 契约对齐。
  - 将 `_initialize_market_env_feature_runtime()` 返回中的外部 service/data manager 动态边界从 `Any | None` 收敛为 `object | None`，不强行给 MarketEnv 服务对象新建协议。
  - 为 `rl_training_runtime_eval.py::_build_eval_diagnostics_contexts()` 补 `_EvalDiagnosticsContexts` / `_EvalStepDiagnosticsContext` TypedDict 返回契约，解决 eval flow 调用面对 `dict[str, object]` key 读取不明确的问题。
  - 没有改 compare score 算法、quality/evidence gate 阈值、promotion decision、formal reference bridge、eval episode 执行、reward 计算、observation/action 语义、模型产物或 latest/history/manifest。
- 验证结果
  - Docker/app：feature runtime helper、eval helper、eval flow helper 与相关测试 targeted `ruff` 通过。
  - Docker/app：`rl_training_runtime_feature_runtime_helpers.py`、`rl_training_runtime_eval.py`、`rl_training_runtime_eval_flow_helpers.py`、`rl_training_runtime.py` targeted `mypy` 通过。
  - Docker/app：post-eval gate wrapper 与 eval alignment bridge targeted `pytest --no-cov` 通过，21 passed，1 warning。
- 影响面确认
  - 数据源：本批不读取或迁移真实 runtime_data，只收窄训练后评估 helper 的内存 payload 类型。
  - 生产者：RL eval diagnostics context、post-eval gate/compare wrapper。
  - 消费者：`rl_training_runtime_eval_flow_helpers.py`、旧 `rl_training_runtime.py` import surface、post-eval compare summary / eval alignment bridge 测试。
  - 不改变正式交易订单、仓位、资金、scheduler 消费、模型产物、registry、latest/history/manifest；不改变 RL reward/observation/action。
- 当前效果
  - `rl_training_runtime_feature_runtime_helpers.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1577。
- 未治理项及原因
  - `rl_training_runtime_eval.py` 仍保留部分必要 `Any`，主要来自外部模型/env/fee model 动态对象与既有 legacy helper 兼容面；后续如治理，应继续以 eval diagnostics contract 专项小步推进，不能为了清数改 eval 执行或模型预测语义。
  - `rl_serving_runtime.py`、scheduler mixin、LGBM training input、trading plan order/position sizing 等剩余热点仍涉及正式消费者或训练主链；后续必须单独做影响面分析和 targeted 验证。

### `lgbm_training_runtime_ranker_config.py` training input/data quality payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 LGBMRanker 训练窗口、样本权重、feature scope、stock behavior preflight、new feature coverage gate、repair soft-drop 或 LightGBM fit 语义的前提下，收窄 ranker config helper 的训练输入与质量 payload 类型边界。
- 治理内容
  - 将 `_run_lgbm_stock_behavior_preflight_if_needed()` 的 `trader_runtime_specs` 从 `dict[str, dict[str, Any]]` 收敛为只读 `Mapping[str, Mapping[str, object]]`，读取 cfg 日期时改为显式 `getattr()`。
  - 将 `_prepare_lgbm_ranker_training_inputs()` 的 `ds_stats`、`feature_supply_registry`、返回值与 `data_quality` 从显式 `dict[str, Any]` 收敛为 `Mapping` / `JsonDict`。
  - 将 data quality gate 的 `train` 节点读取改为先 `_json_dict()` 收窄，再解析 `failing_new_features`，避免通过 `Any` 直接链式读取。
  - 没有改 coverage gate 阈值、`repair_soft_drop` 决策、soft-dropped feature 选择、样本权重、market-state multiplier、训练数据切分、模型 fit 参数、产物字段或 manifest/latest/history。
- 验证结果
  - Docker/app：`lgbm_training_runtime_ranker_config.py` 与相关 LGBM tests targeted `ruff` 通过。
  - Docker/app：`lgbm_training_runtime_ranker_config.py` targeted `mypy` 通过。
  - Docker/app：feature coverage gate、sample weights、stock behavior repair scope、repair soft-drop、per-trader feature scope targeted `pytest --no-cov` 通过，7 passed，1 warning。
- 影响面确认
  - 数据源：本批不下载、不重算、不写真实模型产物；只收窄 LGBM 训练 helper 的内存 payload 类型。
  - 生产者：LGBM ranker config / training input helper。
  - 消费者：`lgbm_training_runtime.py` 训练流程、feature coverage gate、repair soft-drop、per-trader feature scope 测试。
  - 不改变正式交易订单、仓位、资金、scheduler 消费、模型产物、registry、latest/history/manifest。
- 当前效果
  - `lgbm_training_runtime_ranker_config.py` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1572。
- 未治理项及原因
  - `lgbm_training_runtime.py` 主训练编排仍有动态 payload 与 LightGBM/model object 边界，涉及真实训练、模型 fit、产物保存和数据质量告警汇总；后续若治理，需要单独做 LGBM training runtime contract 专项。
  - 本批不触碰训练参数、标签族、模型产物、registry/manifest 或周期训练调度，避免把类型治理扩大成训练语义变更。

### MarketEnv probability distribution 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv 判断、fallback、概率归一化、daily facts 写盘、probability distribution JSON 字段或验证报告消费语义的前提下，收窄市场环境概率分布的动态类型边界。
- 治理内容
  - 将 `market_env_judge_service_heavy_mixin.py`、`market_env_judge_service.py`、`daily_facts_runtime.py` 中的 `Mapping[Any, Any]` 概率分布契约收敛为 `Mapping[MarketEnvironment, object]` / `Mapping[ShareMarketEnvironment, object]`。
  - 移除上述三个文件中仅为概率分布注解存在的 `Any` import。
  - 没有改 `_normalize_probability_distribution()` 的归一化算法、fallback 到 NEUTRAL 的行为、daily facts CSV / pointer 路径、`market_env_probability_distribution_json` 字段或训练刷新逻辑。
- 验证结果
  - Docker/app：三个 MarketEnv 文件与相关测试 targeted `ruff` 通过。
  - Docker/app：三个 MarketEnv 文件 targeted `mypy` 通过。
  - Docker/app：MarketEnv fallback evidence、daily facts fail-closed、custom pointer、provenance rebuild targeted `pytest --no-cov` 通过，4 passed，1 warning。
- 影响面确认
  - 数据源：本批不读取或写入真实 runtime_data，只通过测试临时目录验证 daily facts 行为。
  - 生产者：MarketEnvJudgeService、daily facts runtime。
  - 消费者：MarketEnv daily facts、RL/LGBM 特征消费、validation report、trading plan MarketEnv evidence。
  - 不改变正式交易订单、仓位、资金、scheduler 消费、模型产物、registry、latest/history/manifest。
- 当前效果
  - `market_env_judge_service_heavy_mixin.py`、`market_env_judge_service.py`、`daily_facts_runtime.py` 显式 `Any` / `Mapping[Any, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1572。本批治理 `Any` 概率分布契约，不降低 `dict[str, Any]` 计数。
- 未治理项及原因
  - `validation_report_service.py` 仍有少量 `Any`，主要在动态 facade 安装与 consensus row helper；后续如治理，应单独做 validation report facade/row contract 专项，避免影响既有导出面。
  - MarketEnv 训练 runtime 和模型管理仍有模型对象、scaler、版本 payload 等动态边界，涉及模型产物和 latest 指针，不应在本批顺手改。

### `validation_report_service.py` facade/consensus row 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv validation report 生成、公共 facade 导出、probability distribution review、latest/history 写盘或只读报告语义的前提下，收窄 validation report service 外围动态类型边界。
- 治理内容
  - 将 `_install_service_exports()` 的模块参数从 `Any` 收敛为 `_ServiceExportModule` Protocol，明确只依赖 `SERVICE_EXPORT_NAMES`。
  - 将 `_consensus_pair_rows()` 的输入从 `list[Any]` 收敛为 `Sequence[object]`，保留内部逐行 `dict` 判断和 sample_count 过滤逻辑。
  - 移除本文件对 `Any` 的直接依赖。
  - 没有改任何 validation report 计算、source label 读取、probability distribution shape review、history/latest 写盘、public facade 导出名称或正式/影子消费者语义。
- 验证结果
  - Docker/app：`validation_report_service.py` 与相关测试 targeted `ruff` 通过。
  - Docker/app：`validation_report_service.py` targeted `mypy` 通过。
  - Docker/app：public facade、probability source label、probability distribution shape review targeted `pytest --no-cov` 通过，3 passed，1 warning。
- 影响面确认
  - 数据源：本批不读取或写入真实 runtime_data，只验证 facade 和只读报告 helper。
  - 生产者：MarketEnv validation report service。
  - 消费者：validation report public facade、MarketEnv validation report tests、只读诊断/研究读板。
  - 不改变正式交易订单、仓位、资金、scheduler 消费、模型产物、registry、latest/history/manifest。
- 当前效果
  - `validation_report_service.py` 显式 `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1572。本批治理外围 `Any`，不降低 `dict[str, Any]` 计数。
- 未治理项及原因
  - `validation_report_utils.py` 的 `config: Any` 已在下一批治理为最小配置 Protocol。
  - `regime_similarity_service.py` 的 scaler 返回仍是模型对象动态边界，涉及模型反序列化，不建议在 validation facade 批次中顺手改。

### `validation_report_utils.py` validation config Protocol 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv validation report 转折点检测、turn overlap 容忍窗口、指数日线读取、daily facts 读取或动态 service export 语义的前提下，清理 `validation_report_utils.py` 剩余的 `config: Any`。
- 治理内容
  - 新增本文件局部 `_TurnOverlapConfigLike` / `_TurnDetectionConfigLike` Protocol，按函数真实读取字段拆分配置契约。
  - `_build_turn_overlap_mask()` 只依赖 `turn_tolerance_days`，不要求调用方额外声明 MA 字段。
  - `_detect_actual_turn_dates()` 只依赖 `trend_short_ma` / `trend_mid_ma`，不反向导入 `validation_report_service.ValidationConfig`，避免拆分模块重新耦合。
  - 移除本文件对 `Any` 的直接依赖；没有改转折点识别算法、容忍天数、报告字段、写盘路径或 public facade 导出名称。
- 验证结果
  - Docker/app：`validation_report_utils.py`、`validation_report_service.py` 与相关 tests targeted `ruff` 通过。
  - Docker/app：`validation_report_utils.py`、`validation_report_service.py`、`validation_report_market_env_core.py`、`validation_report_semantic.py`、`validation_report_probability_confidence.py` targeted `mypy` 通过。
  - Docker/app：validation report service、market breadth、single index、custom pointer、summary artifact targeted `pytest --no-cov` 通过，8 passed。
- 影响面确认
  - 数据源：本批不下载、不重算、不写真实 runtime_data，只验证只读报告 helper 和测试临时目录。
  - 生产者：MarketEnv validation report 工具函数。
  - 消费者：`validation_report_service.py`、`validation_report_market_env_core.py`、`validation_report_semantic.py`、`validation_report_probability_confidence.py`、MarketEnv validation report tests。
  - 不改变正式交易订单、仓位、资金、scheduler 消费、模型产物、registry、latest/history/manifest；不改变 RL reward/observation/action。
- 当前效果
  - `validation_report_utils.py` 显式 `Any` / `dict[str, Any]` 当前复查计数：0。
  - `zservices/market_env` 显式 `dict[str, Any]` 当前复查计数：0。
  - `zservices/market_env` 显式 `Any` / `Mapping[Any, Any]` / `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1572。本批治理剩余 `Any`，不降低 `dict[str, Any]` 计数。
- 未治理项及原因
  - `regime_similarity_service.py::_load_scaler()` 的 scaler 对象边界已在下一批用最小 Protocol 治理。
  - `zservices` 剩余 `dict[str, Any]` 热点仍集中在 trading / training / scheduler 主链或模型产物边界；后续必须继续按真实消费者做小专项，不机械清零。

### `regime_similarity_service.py` scaler 对象 Protocol 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv 相似环境报告、scaler 加载路径、transform 失败降级、测试态写盘隔离或 scheduler cognitive task 接线的前提下，清理 MarketEnv 包内最后的显式 `Any`。
- 治理内容
  - 新增 `_ScalerLike` Protocol，只表达本服务真实依赖的 `transform()` 能力。
  - 新增 `_is_scaler_like()` TypeGuard，pickle 读取后先确认对象具备 transform 能力，再作为 scaler 使用。
  - `_load_scaler()` 返回从 `tuple[Any | None, str]` 收敛为 `tuple[_ScalerLike | None, str]`。
  - 将 target/history 特征矩阵显式收敛为 `FloatArray`，不改变 `np.clip(scaler.transform(...), -5, 5)`、missing scaler、transform failed 或 report 输出字段。
- 验证结果
  - Docker/app：`regime_similarity_service.py` 与相关 tests targeted `ruff` 通过。
  - Docker/app：`mypy zservices/market_env/regime_similarity_service.py` 通过。
  - Docker/app：regime similarity、cognitive runtime test isolation、scheduler cognitive task wiring targeted `pytest --no-cov` 通过，5 passed。
- 影响面确认
  - 数据源：本批不读取真实模型、不迁移模型产物、不改 latest/history/manifest；只保留原 pickle scaler 读取与失败降级路径。
  - 生产者：MarketEnv regime similarity facts-only 报告。
  - 消费者：scheduler cognitive task、cognitive runtime test isolation、trading plan brief/cloud review 等只读读板消费者。
  - 不改变正式交易订单、仓位、资金、scheduler request 消费、RL reward/observation/action 或 MarketEnv active pointer。
- 当前效果
  - `regime_similarity_service.py` 显式 `Any` / `dict[str, Any]` 当前复查计数：0。
  - `zservices/market_env` 显式 `Any` / `Mapping[Any, Any]` / `dict[str, Any]` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1572。本批治理 scaler 对象边界，不降低 `dict[str, Any]` 计数。
- 未治理项及原因
  - MarketEnv 包内本轮 no-write 口径下已无显式 `Any` / `dict[str, Any]` / `Mapping[Any, Any]`。
  - 全 `zservices` 剩余热点集中在 trading、training、scheduler 等更高风险主链；后续继续按正式消费者和回滚方式分批治理。

### `rl_training_runtime_market_env.py` market-env 训练 helper 诊断 payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL 训练 market-env observation 特征列、daily facts 缓存读取、runtime fallback、raw market/breadth 特征挂接或 active model 调用语义的前提下，收窄训练侧 market-env helper 的诊断/JSON payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` / `JsonRows`，将 preflight summary、effective state、raw breadth diagnostics、feature frame diagnostics、attach diagnostics 等返回值从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 将 `_parse_market_env_probability_distribution()` 入参从 `Any` 收敛为 `object`，将 `_parse_market_breadth_history_day()` payload 收敛为只读 `Mapping[str, object] | None`。
  - 将 market-env service cache 从 `dict[str, Any]` 收敛为 `dict[str, object]`，不改变 service 实例复用、load_model fallback、`_predict_market_env_feature_row()` 或特征矩阵生成。
  - 保留 `data_manager` / `market_env_service` 的必要动态对象边界；这些对象来自训练运行时注入，后续若治理应单独定义最小 Protocol，不在本批伪装成稳定数据契约。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_market_env.py` 通过。
  - Docker/app：`rl_training_runtime_market_env.py` 与相关 tests targeted `ruff` 通过。
  - Docker/app：`pytest -q tests/unit/zservices/training/test_rl_training_runtime_market_env.py --no-cov` 通过，6 passed。
- 影响面确认
  - 数据源：本批不下载、不重算、不写模型产物，不改 `runtime_data/market_env_daily_facts_last.json` 或 daily facts CSV 读取规则。
  - 生产者：RL 训练 market-env feature helper。
  - 消费者：`rl_training_runtime.py`、`rl_training_runtime_feature_runtime_helpers.py`、训练 market-env 单测。
  - 不改变 RL reward/observation/action 定义，不改变训练标签、模型产物、registry、latest/history/manifest，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `rl_training_runtime_market_env.py` 显式 `dict[str, Any]` 当前复查计数：16 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1572 -> 1556。
- 未治理项及原因
  - 本文件仍保留少量 `Any`，集中在 `data_manager` / `market_env_service` 动态注入对象。它们涉及训练运行时服务协议和 MarketEnv 服务私有预测方法，后续如治理需单独做 Protocol 专项并验证训练调用面。
  - 训练主链剩余热点仍在 eval flow、serving、promotion、seat env、LGBM 主训练编排等高影响文件；继续治理前必须逐项确认不改 reward/observation/action、模型产物和 manifest/latest 语义。

### `seat_ledger_service.py` accounting seat ledger JSON 契约类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 seat ledger 账本计算、T+1 可卖/锁定、同票多席位分账、formal trader 空席位补齐、last/history 写盘策略或 account snapshot 消费语义的前提下，收窄 accounting seat ledger 的 JSON 容器类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` / `JsonRows`，将 `load_last()`、`build_from_snapshot()`、`build_and_persist_from_snapshot()`、`build_summary()`、holding row normalization 等返回值从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 将输入账本/snapshot/holding row 改为只读 `Mapping[str, object]`，避免调用方可变 dict 成为隐式契约。
  - `_as_list()` 收敛为 `list[object]`，保留 purchase lots 原有复制行为。
  - 验证过程中发现 `_as_dict()` 若改成复制 dict，会破坏 `_ensure_seat()` 返回原 seat row 引用，导致 cash/positions 写不回 `seats`；已恢复为返回原 dict 引用，保持旧账本语义。
- 验证结果
  - Docker/app：`mypy zservices/accounting/seat_ledger_service.py` 通过。
  - Docker/app：`seat_ledger_service.py`、账本测试、account snapshot 测试 targeted `ruff` 通过。
  - Docker/app：`pytest -q tests/unit/zservices/accounting/test_seat_ledger_service.py --no-cov` 通过，3 passed。
  - Docker/app：account snapshot seat ledger / account config targeted `pytest --no-cov` 通过，4 passed。
- 影响面确认
  - 数据源：本批不读写真实 `runtime_data/accounting`，只通过测试临时目录验证 last/history 行为。
  - 生产者：`SeatLedgerService`。
  - 消费者：`AccountSnapshotService`、account config、team seat budget / exposure / trading plan 只读消费者。
  - 不改变正式交易订单、仓位、资金动作、scheduler 消费、模型产物、registry、latest/history/manifest；本批只收窄 seat ledger JSON typing。
- 当前效果
  - `seat_ledger_service.py` 显式 `Any` / `dict[str, Any]` 当前复查计数：0。
  - `zservices/accounting` 显式 `dict[str, Any]` 当前复查计数：40。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1556 -> 1543。
- 未治理项及原因
  - `account_snapshot_service.py` 仍有较多 `dict[str, Any]`，但它直接生成 account config、seat ledger、cash repair 和正式账户事实，后续治理必须按单个 helper 小批推进，不能一次性大扫。
  - `scheduler` 的 `DataUpdateTask.metadata: dict[str, Any]` 仍保留；这是全局调度任务 metadata 契约，不应作为低风险数字项顺手改。

### `rl_training_runtime_finalization.py` training finalization payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变训练收尾 manifest 写入、completed/failed history entry 构造、失败状态记录、finish timing 或回退语义的前提下，收窄 RL training finalization helper 的 history/metadata payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`，将 `_TrainingManifest.metadata`、completed/failed history entry builder 协议、finalize context helper、failed manifest state helper 的显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 移除本文件对 `Any` 的直接依赖。
  - 没有改 `_write_training_run_manifest()` 的 `vars(manifest)` 写法、manifest status/error/finished_at 赋值、history entry 字段、training reward/observation/action、promotion decision 或模型产物写入。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_finalization.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：`rl_training_runtime_finalization.py`、`rl_training_runtime.py` 与相关 tests targeted `ruff` 通过。
  - Docker/app：finished_at / terminal progress / high budget success report focused `pytest --no-cov` 通过，3 passed。
- 影响面确认
  - 数据源：本批不读取、不下载、不写真实 runtime_data；只验证训练收尾相关测试临时输出。
  - 生产者：RL training finalization helper。
  - 消费者：`rl_training_runtime.py`、训练 schedule / high-budget tool 的 finished_at/terminal progress 相关测试。
  - 不改变 RL reward/observation/action、训练步数、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `rl_training_runtime_finalization.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices/training` 显式 `dict[str, Any]` 当前复查计数：570。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1543 -> 1524。
- 未治理项及原因
  - `rl_training_runtime_training_flow_helpers.py` 仍有较少显式 `dict[str, Any]`，但它是两阶段 learn 主编排，涉及 env 构建、warm start、manifest 写入与训练步数；后续治理需单独做影响面分析，不应作为低风险清数项。
  - 训练剩余热点集中在 eval flow、serving、promotion、seat env、LGBM 主训练编排等高影响链路，必须继续小批推进。

### `rl_training_runtime_observation.py` observation/action-space contract 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL observation schema、profile 开关默认值、seat env feature expansion、action-space identity、runtime mismatch 抛错或 serving/training 对齐语义的前提下，收窄 observation/action-space 契约 helper 的接口边界。
- 治理内容
  - 新增本文件局部 `JsonDict`，将 `_build_action_space_identity()`、observation runtime consistency、action-space runtime consistency、runtime observation contract、env family/profile resolver 等返回值从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 将 observation contract、action-space identity、metadata 输入从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 新增 `_int_or_default()` 和 `_tuple_from_shape_payload()`，只用于 `feature_count` / 错误消息 shape payload 的显式收窄；不改变 mismatch 判断或错误码。
  - 移除本文件对 `Any` 的直接依赖；没有改任何 schema 常量、feature_count 计算、profile alias、fundamental 默认关闭、seat slot 展开或 action-space family 归一化。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_observation.py zservices/training/rl_training_runtime.py zservices/training/rl_training_runtime_training_flow_helpers.py zservices/training/rl_training_runtime_eval_flow_helpers.py` 通过。
  - Docker/app：observation/runtime/serving 相关 targeted `ruff` 通过。
  - Docker/app：D1 observation contract freeze、manifest observation contract preference、seat-native market state vector、training/serving seat env snapshot 对齐 focused `pytest --no-cov` 通过，5 passed。
- 影响面确认
  - 数据源：本批不读取、不下载、不写 runtime_data 或模型产物。
  - 生产者：RL training observation/action-space contract helper。
  - 消费者：`rl_training_runtime.py`、`rl_training_runtime_training_flow_helpers.py`、`rl_training_runtime_eval_flow_helpers.py`、`rl_serving_runtime.py`。
  - 不改变 RL reward/observation/action 实际内容，不改变训练步数、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `rl_training_runtime_observation.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1524 -> 1505。
- 未治理项及原因
  - `rl_training_runtime_training_flow_helpers.py` 仍保留显式动态边界；它是两阶段 learn 主编排，不在本批顺手改。
  - `rl_training_runtime_eval_flow_helpers.py`、`rl_serving_runtime.py`、`rl_training_runtime_promotion.py`、`rl_training_runtime_seat_env.py` 仍是训练/serving 高影响热点，后续需要单独专项和更完整 targeted tests。

### `rl_training_runtime_data.py` training data/candidate payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL 训练 OHLCV 读取、prepared cache key、candidate pool 顺序、selection artifact 字段、训练窗口或抽样策略的前提下，收窄训练数据 helper 的 JSON/history/candidate/cache payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` / `JsonRows` 和 `_TrainingSelectionPools` TypedDict，明确 `_resolve_training_selection_pools()` 返回给主 runtime 的固定字段类型。
  - 将 history、candidate snapshot facts、curriculum window plan、formal universe/local D1 filter diagnostics、symbol picking stats 等返回值从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 对 metadata、`trader_types`、`universe_symbols`、`candidate_snapshot_path`、`removed_count` 做显式类型收窄，避免从 `object` 直接当 dict/list/path/int 使用。
  - 主 runtime 仅对 `candidate_snapshot_requested_traders` / `candidate_snapshot_trader_counts` 做局部 list/dict 收窄，保持 selection artifact 字段名和写盘语义不变。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_data.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：`rl_training_runtime_data.py`、`rl_training_runtime.py` 与相关 tests targeted `ruff` 通过。
  - Docker/app：daily csv loading targeted `pytest --no-cov` 通过，12 passed。
  - Docker/app：training schedule contract targeted `pytest --no-cov` 通过，2 passed。
  - Docker/app：candidate snapshot facts / reused selection artifact targeted `pytest --no-cov` 通过，2 passed。
- 影响面确认
  - 数据源：本批不下载、不重算、不写真实 runtime_data；只验证测试临时目录与 selection artifact 读写口径。
  - 生产者：RL training data helper、candidate snapshot facts loader、selection pool resolver。
  - 消费者：`rl_training_runtime.py`、candidate snapshot facts manifest/selection artifact tests、daily csv loading tests、training schedule contract tests。
  - 不改变 RL reward/observation/action、训练步数、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `rl_training_runtime_data.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1505 -> 1480。
- 未治理项及原因
  - `rl_training_runtime.py` 仍保留大量训练主编排动态边界，包括 env factory、算法配置、metadata、manifest/eval/promotion payload；这些涉及训练主流程和模型产物，应按子专项继续治理，不能为清数一次性重构。
  - `rl_training_runtime_training_flow_helpers.py`、`rl_training_runtime_eval_flow_helpers.py`、`rl_serving_runtime.py`、`rl_training_runtime_promotion.py`、`rl_training_runtime_seat_env.py` 仍是高影响训练/serving 热点，后续需要逐项确认消费者、回滚和 targeted tests。

### `rl_training_runtime_training_setup_helpers.py` setup helper Callable 协议类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 selection 后训练前置 context 拼装、curriculum window、observation contract、action-space identity 或 selection fact 字段的前提下，治理 setup helper 的函数注入点 `Any`。
- 治理内容
  - 为 curriculum plan、DataFrame window clip、runtime observation contract、action-space identity 四类注入函数补局部 Protocol，`hash_symbols_fn` 收敛为明确 Callable。
  - 将训练数据窗口 map 明确为 `dict[str, pd.DataFrame]`，避免把 OHLCV DataFrame map 伪装成普通 JSON dict。
  - 将 candidate snapshot list/dict、curriculum window int、seat target bucket list 做显式收窄；bucket 仍按原 action-space helper 能力进行 float 转换。
  - 没有改 selection fact / metadata 字段名、candidate snapshot 字段、curriculum fallback、observation/action-space 版本或训练主流程。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_training_setup_helpers.py zservices/training/rl_training_runtime.py zservices/training/rl_training_runtime_data.py zservices/training/rl_training_runtime_observation.py` 通过。
  - Docker/app：training setup/data/runtime/observation 与相关 tests targeted `ruff` 通过。
  - Docker/app：candidate snapshot facts / reused selection artifact targeted `pytest --no-cov` 通过，2 passed。
  - Docker/app：daily csv loading targeted `pytest --no-cov` 通过，12 passed。
  - Docker/app：training schedule contract targeted `pytest --no-cov` 通过，2 passed。
- 影响面确认
  - 数据源：本批不读写真实 runtime_data，不下载、不重算、不改模型产物。
  - 生产者：RL training setup helper。
  - 消费者：`rl_training_runtime.py` 的 selection 后 context 拼装、selection fact、metadata、observation/action-space contract 记录。
  - 不改变 RL reward/observation/action、训练步数、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `rl_training_runtime_training_setup_helpers.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1480。本批治理 Callable/Protocol `Any`，不降低 `dict[str, Any]` 计数。
- 未治理项及原因
  - `rl_training_runtime_training_flow_helpers.py` 仍有显式动态边界，但属于两阶段 learn 主编排，涉及 env、model、manifest 和训练步数，后续应单独治理。
  - `rl_training_runtime.py` 主文件仍有 env factory、algorithm、metadata、promotion/eval payload 动态边界，后续只能按真实消费者分块收窄。

### `rl_training_runtime_broad_attach_helpers.py` / `rl_training_runtime_fine_attach_helpers.py` feature attach Callable/Provider 协议类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 broad/fine feature attach 顺序、coverage 字段、provider 初始化、MarketEnv feature frame 复用或异常降级路径的前提下，治理训练特征挂接 helper 的 provider / Callable `Any`。
- 治理内容
  - 为 sector、CYQ、stock behavior、distribution risk provider 定义本文件局部最小 Protocol，只表达 helper 实际调用的方法。
  - 为 coverage payload、MarketEnv preflight、MarketEnv feature frame 构建、feature frame attach、preflight reconcile、record timing 等函数注入点定义局部 Protocol。
  - provider 入参保留为 `object | None`，在 helper 内按原运行时路径 `cast` 为最小 Protocol；这样不改变动态初始化链路，也不把 provider 校验提前成新门禁。
  - 将 nested metadata bucket 写入统一经过 `_json_bucket()`，并对 `rows_total`、`probe_nonnull_ratio`、`feature_count` 等诊断 payload 做显式 int/float 收窄。
  - 没有改 broad/fine map 内容、特征列、coverage 字段名、MarketEnv daily facts 读取、provider 失败降级、训练步数或模型产物写入。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_broad_attach_helpers.py zservices/training/rl_training_runtime_fine_attach_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：broad/fine attach helper、runtime 与相关 tests targeted `ruff` 通过。
  - Docker/app：distribution risk candidate contract / sector env calibration snapshot targeted `pytest --no-cov` 通过，2 passed。
  - Docker/app：RL training MarketEnv helper targeted `pytest --no-cov` 通过，6 passed。
- 影响面确认
  - 数据源：本批不下载、不重算、不写真实 runtime_data，只验证测试临时训练产物。
  - 生产者：RL training broad/fine feature attach helpers。
  - 消费者：`rl_training_runtime.py` 的 broad/fine feature layer attach、selection/manifest metadata、MarketEnv feature frame 复用、sector/CYQ/stock behavior/distribution risk coverage 记录。
  - 不改变 RL reward/observation/action、训练步数、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `rl_training_runtime_broad_attach_helpers.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `rl_training_runtime_fine_attach_helpers.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1480。本批治理 provider/Callable `Any`，不降低 `dict[str, Any]` 计数。
- 未治理项及原因
  - `rl_training_runtime_training_flow_helpers.py` 仍是下一批相对可控候选，但它进入两阶段 learn 编排，涉及 env/model/manifest/warm start，需要单独 scoped mypy 与训练 runtime 测试。
  - `rl_training_runtime_eval_flow_helpers.py`、`rl_serving_runtime.py`、`rl_training_runtime_promotion.py`、`rl_training_runtime_seat_env.py` 仍为高影响热点，后续必须按子专项治理，不能为了数字一次性扫。

### `rl_training_runtime_training_flow_helpers.py` two-stage training flow 接口类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变两阶段 learn 顺序、warm start 失败语义、env 构建、progress/timing 写入、manifest 写入顺序或训练步数的前提下，收窄 training flow helper 的接口类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`、`TrainingFlowResult` TypedDict、manifest/store/write-manifest Protocol，明确 training flow 返回给主 runtime 的固定字段。
  - 将 risk params、metadata、reward shaping、fine selection policy、self bootstrap、early stop 等 JSON payload 从显式 `dict[str, Any]` 收敛为 JSON-like 容器或只读 Mapping。
  - 将 broad/fine effective map 明确为 `dict[str, pd.DataFrame]`；主 runtime 调用处用零行为变化的 `cast` 标明 setup helper 返回值在此处是 DataFrame map。
  - 对 SB3 algo constructor、Gym/VecEnv observation/action-space check、progress env_obj 这类框架动态边界使用局部 `cast`，不新增校验门禁、不改变运行时异常路径。
  - 将 `buy_step_ratio` 读取从直接 `float(object)` 改为 `_float_or_default()`，避免 JSON payload 动态值直接进入数值边界。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_training_flow_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：training flow helper、runtime 与相关 tests targeted `ruff` 通过。
  - Docker/app：distribution risk candidate contract / sector env calibration / formal risk pressure reward scale targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：dummy vector env manifest targeted `pytest --no-cov` 通过，1 passed。
- 影响面确认
  - 数据源：本批不下载、不重算、不写真实 runtime_data；只通过测试临时目录验证训练 manifest/progress 行为。
  - 生产者：RL training two-stage flow helper。
  - 消费者：`rl_training_runtime.py` 的两阶段训练编排、manifest metadata、warm start、progress/timing、vector env stage 记录。
  - 不改变 RL reward/observation/action 实际内容，不改变模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `rl_training_runtime_training_flow_helpers.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1480 -> 1464。
- 未治理项及原因
  - `rl_training_runtime_eval_flow_helpers.py`、`rl_serving_runtime.py`、`rl_training_runtime_promotion.py`、`rl_training_runtime_seat_env.py` 仍为训练/serving 高影响热点，后续必须继续按独立专项治理。
  - `rl_training_runtime.py` 主文件仍保留 env factory、algo config、metadata、promotion/eval payload 动态边界；后续治理要沿消费者边界切分，不能一次性把主文件大改。

### `rl_training_runtime_eval_flow_helpers.py` formal reference sidecar / replay JSON payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 post-training eval 主编排、promotion 决策、模型保存、formal reference replay 执行语义或 registry/latest 指针的前提下，收窄 formal reference sidecar / replay report 相关 JSON payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`、`_dict_value()`、`_list_value()`、`_int_or_default()`，统一处理 report/request/registry JSON 中的 dict/list/int 读取。
  - 将 `_read_json_dict()`、`_write_json()`、formal reference sidecar contract、formal reference compare summary、compare candidate、sidecar execution 等 helper 从显式 `dict[str, Any]` 收敛为 JSON-like 容器或只读 Mapping。
  - 将 `request.trader_types`、`request.horizons`、`retention_days`、`registry.schema_version`、`report.results`、`offline_eval_replay.items`、`artifacts.history` 等动态读取显式收窄。
  - 没有改 formal reference request 字段、replay 参数默认值、window mismatch 判定、fairness qualification 语义、compare summary 字段或 promotion 使用方式。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_eval_flow_helpers.py` 通过。
  - Docker/app：`rl_training_runtime_eval_flow_helpers.py` 与相关 tests targeted `ruff` 通过。
  - Docker/app：`tests/unit/zservices/training/test_rl_training_eval_alignment_bridge.py --no-cov` 通过，17 passed。
- 影响面确认
  - 数据源：本批不下载、不重算、不写真实 runtime_data；测试只使用临时目录和 monkeypatch replay。
  - 生产者：RL post-training eval formal reference sidecar helper。
  - 消费者：post-training eval flow 的 formal reference sidecar contract、research-only production aligned replay compare、evaluation alignment review。
  - 不改变 RL reward/observation/action、训练步数、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1464 -> 1445。
  - `rl_training_runtime_eval_flow_helpers.py` 剩余显式 `dict[str, Any]` 当前复查集中在 `run_eval_once()`、trader-window band aggregation、`run_post_training_eval_flow()` 主编排和 `runtime_context` 入口。
- 未治理项及原因
  - `run_eval_once()` 涉及真实 eval env 构建、episode rollout、observation/action consistency 和 reward fee 诊断，后续应单独做 eval rollout payload 专项。
  - `run_post_training_eval_flow()` 主编排涉及 promotion、artifact_store.save_model、shadow artifact、manifest completed payload、bootstrap incumbent decision，不应在 sidecar JSON 批次中顺手改。

### `rl_training_runtime_eval_flow_helpers.py` trader-window band aggregation payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 trader-window band 定义、member window days、mean 聚合算法或 compare summary 消费语义的前提下，收窄 `trader_window_band_eval_metrics` 聚合 payload 的类型边界。
- 治理内容
  - 将 `_build_trader_window_band_eval_metrics()` 输入从 `dict[str, dict[str, Any]]` 收敛为 `Mapping[str, Mapping[str, object]]`。
  - 将输出从 `dict[str, dict[str, Any]]` 收敛为 `dict[str, JsonDict]`，内部 `member_summaries` / `aggregated_metrics` 使用 JSON-like 容器。
  - 没有改 `band_5d / band_10d / band_20d / band_60d` 成员窗口、数值字段集合、mean 聚合逻辑、notes 字段或下游 compare summary 读取口径。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_eval_flow_helpers.py` 通过。
  - Docker/app：`rl_training_runtime_eval_flow_helpers.py` 与相关 tests targeted `ruff` 通过。
  - Docker/app：formal reference eval alignment bridge targeted `pytest --no-cov` 通过，17 passed。
  - Docker/app：post-eval compare payload band/recent fee fallback targeted `pytest --no-cov` 通过，3 passed。
- 影响面确认
  - 数据源：本批不读写真实 runtime_data，不下载、不重算、不改模型产物。
  - 生产者：post-training eval trader-window band aggregation helper。
  - 消费者：post-eval compare payload、promotion compare summary、eval diagnostics 对 `trader_window_band_eval_summaries` 的只读消费。
  - 不改变 RL reward/observation/action、训练步数、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1445 -> 1440。
- 未治理项及原因
  - `run_eval_once()` 仍涉及真实 eval rollout，应作为 eval rollout payload 专项继续。
  - `run_post_training_eval_flow()` 主编排仍涉及 promotion、artifact save、shadow artifact、manifest completed payload，不在本批顺手治理。

### `rl_training_runtime_eval_flow_helpers.py` eval rollout payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 eval env reset/step 循环、model.predict 调用顺序、done 判定、reward/observation/action 语义或 eval result payload 字段的前提下，收窄 `run_eval_once()` 的接口类型边界。
- 治理内容
  - 新增本文件局部 `_BuildTrainingEnvFn`、`_EvalEnvLike`、`_NormalizeActionIdsFn` Protocol，明确 eval env builder、gymnasium eval env、action id normalizer 的最小接口。
  - 将 `run_eval_once()` 的 eval/holdout/fine map、training kwargs、observation/action contract、metadata 输入从显式 `dict[str, Any]` 收敛为 Mapping / `JsonDict`。
  - 将 eval symbol map 在 env builder 边界显式标注为 `dict[str, pd.DataFrame]`，将 env consistency check 边界标注为 observation/action env Protocol。
  - 将 `model.predict()` 输入做局部 numpy ndarray cast，表达 SB3 框架动态边界；不改变实际 `obs` 对象、action 选择或 rollout 循环。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_eval_flow_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：eval flow helper、runtime 与相关 tests targeted `ruff` 通过。
  - Docker/app：seat env manifest/shadow 与 distribution risk candidate contract targeted `pytest --no-cov` 通过，2 passed。
  - Docker/app：seat env sell/buy execution summary targeted `pytest --no-cov` 通过，2 passed。
- 影响面确认
  - 数据源：本批不读写真实 runtime_data，不下载、不重算、不改模型产物。
  - 生产者：post-training eval rollout helper。
  - 消费者：`run_post_training_eval_flow()` 的 eval/recent/window metrics、manifest eval metrics、quality/evidence gate payload。
  - 不改变 RL reward/observation/action、训练步数、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1440 -> 1432。
  - `rl_training_runtime_eval_flow_helpers.py` 剩余显式 `dict[str, Any]` 当前复查集中在 `run_post_training_eval_flow()` 主编排和 `runtime_context` 入口。
- 未治理项及原因
  - `run_post_training_eval_flow()` 仍涉及 promotion、artifact_store.save_model、shadow artifact、manifest completed payload、bootstrap incumbent decision，需要单独 post-training orchestration 专项。
  - `runtime_context` 入口是跨模块组装边界，后续治理需与主 runtime context TypedDict 一起处理，不能在 eval rollout 批次顺手改。

### `rl_training_runtime_eval_flow_helpers.py` post-training orchestration payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 post-training eval 主编排顺序、promotion 判定、artifact save、shadow artifact、completed manifest payload 或 latest/history/manifest 指针语义的前提下，收窄 `run_post_training_eval_flow()` 的入参、回调和返回 payload 类型边界。
- 治理内容
  - 新增本文件局部 `_TrainingManifest`、`_ClipSymbolMapToRecentWindowFn`、`_WarningLogger`、`_ArtifactStore`、`_AlgoClassLike` Protocol，以及 `PostTrainingEvalFlowResult` TypedDict。
  - 将 DataFrame map 入参标为 `FrameMap`，将 meta、compare、optimization、manifest completed、shadow summary 等固定 JSON payload 标为 `JsonDict` / Mapping。
  - 将原 `eval_once_kwargs` 动态 `**dict[str, object]` 改为局部 `_run_eval_with_common()` 显式传参，避免参数名和参数类型在 post-eval 主编排中逃逸。
  - 将 `reward_params_effective`、`algo_cfg_effective`、`training_budget_effective` 的嵌套 JSON 读取统一走 `_dict_value()`。
  - 主 runtime 调用方只补一处 `compare_incumbent_candidate` 局部窄化，保持原 fallback 行为不变。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_eval_flow_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：eval flow helper、runtime 与相关 tests targeted `ruff` 通过。
  - Docker/app：formal reference eval alignment bridge targeted `pytest --no-cov` 通过，17 passed。
  - Docker/app：post-eval compare payload band/recent fee fallback targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：seat env manifest/shadow、distribution risk candidate contract、seat env sell/buy execution summary targeted `pytest --no-cov` 通过，4 passed。
- 影响面确认
  - 数据源：本批不读写真实 runtime_data，不下载、不重算、不改模型产物。
  - 生产者：post-training eval 主编排 helper。
  - 消费者：`rl_training_runtime.py` 的训练后评估、promotion evidence、artifact save metadata、learning fields shadow、completed manifest staging payload。
  - 不改变 RL reward/observation/action、训练步数、promotion 规则、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1432 -> 1406。
  - `rl_training_runtime_eval_flow_helpers.py` 剩余显式 `dict[str, Any]` 当前复查只剩 `run_post_training_eval_flow_from_runtime_context()` 的 `runtime_context` 入口。
- 未治理项及原因
  - `runtime_context` 是 `rl_training_runtime.py` 通过 `{**globals(), **locals()}` 组装的跨模块边界，仍需单独 runtime-context TypedDict 专项治理，不能在 post-training orchestration 批次中顺手改。
  - `rl_serving_runtime.py`、`lgbm_training_runtime.py`、`rl_training_runtime_promotion.py`、`rl_training_runtime_seat_env.py` 仍为训练/serving 类型热点；其中 seat env 靠近 reward/action/trading simulation，不建议作为低风险数字项机械清理。

### `rl_training_runtime_eval_flow_helpers.py` runtime_context adapter 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变主 runtime `{**globals(), **locals()}` 组装方式、不改变 post-training eval 字段和值、不改变训练/评估/promotion/manifest 语义的前提下，收窄 `run_post_training_eval_flow_from_runtime_context()` 的动态入口。
- 治理内容
  - 将 `runtime_context` 入参从 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 新增 `_runtime_mapping()`、`_runtime_frame_map()`、`_runtime_path()`、`_runtime_int()`、`_runtime_float()`、`_runtime_float_list()` 等薄 helper，把动态 runtime 字段解析集中在 adapter 层。
  - 必需 mapping 字段保持 fail-fast：字段类型错接时仍会暴露错误，不静默降级为 `{}`；可选字段才允许缺省为 `None`。
  - 将 env builder、window clipper、logger、artifact store、回调函数、manifest、model 等动态对象用局部 Protocol/Callable/cast 表达最小接口。
  - 修复治理过程中暴露的风险：`seat_target_position_buckets_eff` 是目标仓位比例 bucket，应保留 float；已将错误的 int list 收窄修正为 float list，并用 seat env manifest 测试验证。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_eval_flow_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：eval flow helper、runtime 与相关 tests targeted `ruff` 通过。
  - Docker/app：formal reference eval alignment bridge targeted `pytest --no-cov` 通过，17 passed。
  - Docker/app：post-eval compare payload band/recent fee fallback targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：seat env manifest/shadow、distribution risk candidate contract、seat env sell/buy execution summary targeted `pytest --no-cov` 通过，4 passed。
- 影响面确认
  - 数据源：本批不读写真实 runtime_data，不下载、不重算、不改模型产物。
  - 生产者：`rl_training_runtime.py` 运行时上下文。
  - 消费者：`run_post_training_eval_flow_from_runtime_context()` adapter 和 post-training eval 主编排。
  - 不改变 RL reward/observation/action、训练步数、promotion 规则、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1406 -> 1405。
  - `rl_training_runtime_eval_flow_helpers.py` 显式 `Any` / `dict[str, Any]` 当前复查计数：0。
- 未治理项及原因
  - 主 runtime 仍通过 `{**globals(), **locals()}` 传递上下文；是否进一步改成显式 context builder 需要单独设计，因为它会触及 training/finalize 多个 helper 的共享入口。
  - 下一批更适合转向 `rl_training_runtime_finalize_helpers.py` 或 `rl_training_runtime_incumbent_runtime_helpers.py` 这类外围 payload，暂避 `rl_training_runtime_seat_env.py` 的 reward/action/trading simulation 主语义。

### `rl_training_runtime_incumbent_runtime_helpers.py` incumbent wrapper payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 incumbent 选择优先级、forced-continue 兼容检查、bootstrap incumbent 判定、shadow-reset policy、训练模式或训练预算语义的前提下，收窄 incumbent runtime wrapper 前半段的 payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`、`_dict_value()`、`_optional_json_dict()`，集中处理 manifest / metrics / compare / promotion 等 JSON-like 读取。
  - 将 `_resolve_explicit_compare_baseline_candidate()` 的 `meta` / `optimization_context` 从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，返回收窄为 `JsonDict | None`。
  - 将 `_resolve_incumbent_candidate()`、`_resolve_forced_continue_candidate()`、`_evaluate_bootstrap_incumbent_decision()`、`_should_replace_bootstrap_incumbent()`、`_resolve_shadow_reset_policy()` 的外层 wrapper 入参从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]`；进入底层 incumbent helper 前显式复制为普通 `dict`，保持原实现语义。
  - 对 `find_best_incumbent_model_fn` 使用底层 `_FindBestIncumbentModelFn` 协议并在 adapter 内局部 cast，避免把 callable 动态边界扩散到调用方。
  - 没有改 registry current 优先级、fallback best 过滤、forced continue manifest signature 读取、shadow reset 触发条件、bootstrap 写入判定或训练预算/模式切换。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_incumbent_runtime_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：incumbent runtime helper、主 runtime 与相关 tests targeted `ruff` 通过。
  - Docker/app：explicit compare baseline / training mode lineage targeted `pytest --no-cov` 通过，2 passed。
  - Docker/app：forced continue / shadow reset policy targeted `pytest --no-cov` 通过，4 passed。
  - Docker/app：bootstrap incumbent decision / replacement targeted `pytest --no-cov` 通过，4 passed。
  - Docker/app：incumbent candidate registry/fallback/hydration targeted `pytest --no-cov` 通过，5 passed。
- 影响面确认
  - 数据源：只读 manifest、registry、history、selection symbols artifact；本批不写 registry、不写 manifest、不改模型产物。
  - 生产者：incumbent runtime wrapper。
  - 消费者：`rl_training_runtime.py` 的 incumbent 解析、forced-continue、bootstrap incumbent decision、shadow reset policy 与相关 tests。
  - 不改变 RL reward/observation/action、训练步数、训练模式/预算、promotion 规则、模型产物、registry、latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1405 -> 1385。
  - `rl_training_runtime_incumbent_runtime_helpers.py` 剩余显式 `dict[str, Any]` / `Any` 当前复查集中在 `resolve_training_mode_and_budget()` 主决策函数。
- 未治理项及原因
  - `resolve_training_mode_and_budget()` 同时承担训练模式选择、self-bootstrap lineage、shadow reset guard、训练预算缩放、manifest 早写失败路径等职责，靠近训练主语义；后续若治理，应单独做 training-mode/budget payload 专项，并保持训练步数、warm-start lineage、失败路径完全不变。
  - 下一批更稳妥的候选仍是外围 helper：`rl_training_runtime_finalize_helpers.py` 的 completed/failed manifest/history/result payload，或 `rl_training_runtime_registry.py` 的 registry JSON payload；不建议为了数字直接扫 `rl_training_runtime_seat_env.py`。

### `rl_training_runtime_registry.py` registry JSON payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 registry 路径、JSON 读写、lock 重试、registry write gate、audit、serving snapshot sync 或 incumbent 发布语义的前提下，清理 registry helper 的显式 `dict[str, Any]` / `Any`。
- 治理内容
  - 新增本文件局部 `JsonDict = dict[str, object]`，将 `_CompletedManifest.metadata`、registry load/write payload、gate/audit payload、snapshot sync payload 收敛到 `JsonDict` / `Mapping[str, object]`。
  - 将 `_empty_incumbent_registry_payload()`、`_safe_dict()`、`_load_incumbent_registry_payload()`、`_load_incumbent_registry()`、`_load_bootstrap_incumbent_registry()` 返回值收窄为 `JsonDict`。
  - 将 `_write_registry_json_atomic()`、`_write_incumbent_registry()`、`_write_bootstrap_incumbent_registry()` 入参收窄为只读 `Mapping[str, object]`，保持原 JSON 写盘内容和原子替换流程不变。
  - 将 `_emit_registry_write_gate_audit()` 和 `_publish_completed_incumbent_and_serving_snapshots()` 的 promotion / challenger / gate / compatibility / runtime metadata / callable payload 边界收窄为 `Mapping`、`JsonDict` 或对应 callable 返回类型。
  - 没有改 `registry_write_gate.allowed` 判定、registry current 写入、bootstrap registry 清理、skip reason、audit details、snapshot sync error/skip fallback 或 lock release best-effort 行为。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_registry.py zservices/training/rl_training_runtime_finalize_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：registry / finalize / runtime 与相关 tests targeted `ruff` 通过。
  - Docker/app：registry write gate unit targeted `pytest --no-cov` 通过，6 passed。
  - Docker/app：formal current fair registry gate targeted `pytest --no-cov` 通过，2 passed。
  - Docker/app：registry write / gate audit / disabled write / research-only block targeted `pytest --no-cov` 通过，4 passed。
- 影响面确认
  - 数据源：只读/写既有 `trader_rl_incumbent_registry.json` 与 `trader_rl_bootstrap_incumbent_registry.json` payload；本批不迁移文件、不改路径、不改 schema 字段。
  - 生产者：completed RL training registry publish helper。
  - 消费者：`rl_training_runtime_finalize_helpers.py` completed publish flow、serving snapshot sync metadata、registry write gate audit、相关 unit/integration tests。
  - 不改变 RL reward/observation/action、训练步数、训练模式/预算、promotion 规则、模型产物、registry/latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1385 -> 1360。
  - `rl_training_runtime_registry.py` 显式 `Any` / `dict[str, Any]` 当前复查计数：0。
- 未治理项及原因
  - `rl_training_runtime_finalize_helpers.py` 仍是下一批合适候选，但它牵涉 completed/failed 收口、history、receipt、progress 与 registry publish 调用链，应按 completed payload / failed payload / runtime_context adapter 分批治理。
  - 仍不建议为了数字直接扫 `rl_training_runtime_seat_env.py`、`rl_training_runtime_promotion.py` 或正式交易主链，因为它们靠近 reward/action/trading simulation、promotion gate 或正式资金/订单语义。

### `rl_training_runtime_finalize_helpers.py` completed finalize payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 completed run 的 manifest 写入、history append、run receipt、progress finish、registry publish、serving snapshot sync 或 result payload 字段的前提下，收窄 completed finalize path 的类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` 与 `_CompletedManifest` Protocol，明确 completed manifest 需要的最小字段：`status`、`finished_at_utc`、`metadata`、`stages`、`metrics`。
  - 将 `_finalize_completed_training_run()` 的 runtime metadata、eval/evidence/promotion/bootstrap/selection payload 从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict`，并将 completed history/result/progress/receipt builder callable 返回收窄为 `JsonDict`。
  - 将 `apply_completed_run_artifacts_and_publish()` 的 completed manifest/runtime timing/stats/eval/quality/evidence/compare/optimization/promotion/bootstrap/learning-fields/compatibility payload 收敛为 `Mapping[str, object]` / `JsonDict`。
  - 将 registry publish、registry load/write、serving snapshot sync/apply、completed manifest stages/metrics 等 callable 边界收窄为对应 `JsonDict` 或 `None` 返回类型。
  - 没有改 `manifest.status = "completed"`、`finished_at_utc` 设置、stages/metrics 构造、vector runtime timing best-effort、completed metadata apply、registry publish 分支、history append、receipt/progress/result payload 字段或调用顺序。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_finalize_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：finalize helper、runtime 与 related tests targeted `ruff` 通过。
  - Docker/app：completed history/result payload 与 serving snapshot metadata targeted `pytest --no-cov` 通过，4 passed。
  - Docker/app：registry write / gate audit / disabled write / research-only block targeted `pytest --no-cov` 通过，4 passed。
  - Docker/app：registry write gate smoke targeted `pytest --no-cov` 通过，2 passed。
- 影响面确认
  - 数据源：只使用 completed run 内存态 manifest/runtime metadata/eval/promotion/registry publish payload；本批不迁移文件、不改路径、不改 schema 字段。
  - 生产者：completed RL training finalize helper。
  - 消费者：`rl_training_runtime.py` completed finalize flow、history/readout、run receipt、progress、registry publish、serving snapshot metadata 与相关 tests。
  - 不改变 RL reward/observation/action、训练步数、训练模式/预算、promotion 规则、模型产物、registry/latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1360 -> 1329。
  - `rl_training_runtime_finalize_helpers.py` 剩余显式 `dict[str, Any]` / `Any` 当前复查集中在 prepared-cache 兼容面、failed finalize path、close env 动态对象和 runtime_context adapter。
- 未治理项及原因
  - failed finalize path 仍可作为下一批治理，但必须单独处理，因为它涉及 exception manifest state、failed history、exception receipt、progress exception 和失败回退写盘。
  - `finalize_completed_run_from_runtime_context()` / `finalize_failed_run_from_runtime_context()` 仍是跨主 runtime `{**globals(), **locals()}` 的 adapter，后续应单独做 runtime_context adapter 专项，不能和 completed/failed payload 混改。
  - prepared-cache compat 与 `close_training_envs()` 是历史 patch surface / 动态 env 对象，不建议为了数字机械强类型化。

### `rl_training_runtime_finalize_helpers.py` failed finalize payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 failed run 的失败 manifest state、manifest 写入、failed history best-effort append、exception receipt、progress exception 或 failed result payload 字段的前提下，收窄 failed finalize path 的类型边界。
- 治理内容
  - 新增本文件局部 `_FailedManifest` Protocol，明确 failed manifest 需要的最小字段：`status`、`finished_at_utc`、`error`、`metadata`。
  - 将 `_finalize_failed_training_run()` 的 `manifest`、`runtime_metadata`、`runtime_timing`、`selection_fact` 和 failed history/result/progress/receipt builder callable 返回从显式 `Any` / `dict[str, Any]` 收敛为 `_FailedManifest`、`JsonDict`、`Mapping[str, object]` 或 `Callable[..., JsonDict]`。
  - 没有改 `_apply_failed_manifest_state()` 调用、`write_manifest` 调用、history append 失败吞吐范围、finish timing 解析、exception receipt/progress/result 字段或调用顺序。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_finalize_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：finalize helper、runtime 与 failed finalize 相关 tests targeted `ruff` 通过。
  - Docker/app：run receipt exception、training progress exception、failed history/result payload targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：runtime failed/exception path targeted `pytest --no-cov` 通过，1 passed。
- 影响面确认
  - 数据源：只使用 failed run 内存态 manifest/runtime metadata/timing 与既有 history/receipt/progress/result payload builder；本批不读写真实 runtime_data，不迁移文件、不改路径、不改 schema 字段。
  - 生产者：failed RL training finalize helper。
  - 消费者：`rl_training_runtime.py` failed finalize flow、failed history/readout、exception run receipt、progress exception 与相关 tests。
  - 不改变 RL reward/observation/action、训练步数、训练模式/预算、promotion 规则、模型产物、registry/latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1329 -> 1320。
  - `rl_training_runtime_finalize_helpers.py` 的 failed finalize path 已无显式 `dict[str, Any]` / `Any`，剩余动态类型集中在 prepared-cache 兼容面、runtime_context adapter 和 close env 动态对象。
- 未治理项及原因
  - `finalize_completed_run_from_runtime_context()` / `finalize_failed_run_from_runtime_context()` 仍是跨主 runtime `{**globals(), **locals()}` 的 adapter，后续如治理应单独做 runtime_context adapter 专项。
  - prepared-cache compat 与 `close_training_envs()` 分别服务历史 patch surface 和动态 env 对象，不建议为了数字机械强类型化。

### `rl_training_runtime_finalize_helpers.py` runtime_context adapter 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变主 runtime `{**globals(), **locals()}` 组装方式、不改变 completed/failed 收尾字段和值、不改变训练/评估/promotion/manifest/registry 语义的前提下，收窄 finalize runtime_context adapter 的动态入口。
- 治理内容
  - 将 `finalize_completed_run_from_runtime_context()` / `finalize_failed_run_from_runtime_context()` 的 `runtime_context` 入参从 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，返回值收窄为 `JsonDict`。
  - 新增 `_runtime_value()`、`_runtime_callable()`、`_runtime_json_dict()`、`_runtime_mutable_json_dict()`、`_runtime_mapping()`、`_runtime_path()`、`_runtime_int()`、`_runtime_float()`、`_runtime_exception_types()` 等薄 helper，把动态字段解析集中在 adapter 层。
  - `meta` 与 `runtime_timing` 保留原始可变 dict，不做复制，避免破坏 completed/failed 收尾阶段对 metadata/timing 的原地留痕。
  - 必需字段保持 fail-fast：字段类型错接时仍会抛出错误，不静默降级为 `{}`；只有本来可空的 selection、progress path、learning-fields shadow summary 等保持可空/空 dict 行为。
  - 没有改 completed publish、registry write gate、serving snapshot sync、failed manifest state、history/receipt/progress/result payload 字段或调用顺序。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_finalize_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：finalize helper、runtime 与相关 tests targeted `ruff` 通过。
  - Docker/app：completed history/result、serving snapshot、run receipt、progress、failed payload targeted `pytest --no-cov` 通过，8 passed。
  - Docker/app：registry write / failed / exception runtime path targeted `pytest --no-cov` 通过，3 passed。
- 影响面确认
  - 数据源：只使用 `rl_training_runtime.py` 顶层训练运行时内存态 context；本批不读写真实 runtime_data，不迁移文件、不改路径、不改 schema 字段。
  - 生产者：`rl_training_runtime.py` 的 `{**globals(), **locals()}` runtime context。
  - 消费者：completed finalize adapter、failed finalize adapter、completed/failed 收尾 helper 与相关 tests。
  - 不改变 RL reward/observation/action、训练步数、训练模式/预算、promotion 规则、模型产物、registry/latest/history/manifest 指针语义，不改变正式交易订单、仓位、资金或 scheduler 消费语义。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1320 -> 1317。
  - `rl_training_runtime_finalize_helpers.py` 显式 `dict[str, Any]` 当前复查计数：0；剩余 `Any` 只在 prepared-cache 兼容面和 close env 动态对象。
- 未治理项及原因
  - prepared-cache compat 仍服务历史 patch surface，`close_training_envs()` 处理第三方 env 动态对象；两者不属于稳定 JSON/接口契约，不建议为了数字机械强类型化。
  - 主 runtime 仍通过 `{**globals(), **locals()}` 传递上下文；若要进一步治理成显式 context builder，会触及训练主编排多个阶段，应单独设计，不应混入本批 adapter 收窄。

### `trading_plan_offline_evaluation_service_report_generators.py` trading policy tuning report 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TradingPolicy tuning 的候选网格、评分公式、backtest 调用、数据缺口 fail-fast、last/history 写盘路径或 facts-only 语义的前提下，收窄 report-only 调参报告输出边界。
- 治理内容
  - 将 `generate_trading_policy_tuning_report()` 返回值从显式 `dict[str, Any]` 收窄为本文件既有 `JsonDict`。
  - 将 report 输出、`inputs`、`results`、`universe_filter`、候选结果行、`best` 行从散落的 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为 `JsonDict` / `JsonRows`。
  - 用局部 `inputs` / `results` / `universe_filter` 变量保持写入点类型稳定，避免对 `out["inputs"]`、`out["results"]` 这类 `object` 值继续链式索引。
  - 将 `target_position` 和 dropped symbol 计数读取改用既有 `_safe_float_for_snapshot_seed()` / `_int_or_zero()`，保持原有负 target position 归零、drop ratio 判定和字段输出不变。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py zservices/trading/trading_plan_offline_evaluation_service.py` 通过。
  - Docker/app：report generator、thin wrapper、tuning report tests、batch service tests targeted `ruff` 通过。
  - Docker/app：`tests/zservices/trading/test_trading_policy_tuning_report.py` targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：trading policy tuning batch service targeted `pytest --no-cov` 通过，3 passed。
- 影响面确认
  - 数据源：只读 trading plan SSOT、calendar/market-data readiness helper、成本模型默认值和 backtest 结果；本批不下载、不重算生产数据、不改正式交易计划。
  - 生产者：facts-only TradingPolicy tuning report generator。
  - 消费者：`trading_plan_offline_evaluation_service.py` thin wrapper、weekly governance review、trading policy tuning batch service、diagnostic tools 与相关 tests。
  - 不改变订单、仓位、资金、正式 scheduler 消费、TradingPolicy 生产参数、模型产物、registry/latest/history/manifest 指针或 RL reward/observation/action。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1317 -> 1310。
  - `trading_plan_offline_evaluation_service_report_generators.py` 显式 `dict[str, Any]` 当前复查计数：37 -> 30；剩余集中在 paper trading / offline eval 主报告与 heavier replay 区域。
- 未治理项及原因
  - 同文件剩余 `dict[str, Any]` 多在 paper trading replay、formal offline eval 主报告、execution histories、signals_by_date 和 `_run_safe()` backtest wrapper，靠近订单/仓位/资金模拟和正式报告口径；后续必须按子区域单独 no-write，不建议在 tuning report 批次继续扫。
  - `stock_selector_config_registry.py` 已被项目文档标记为 selector registry/version 边界，直接影响 scheduler stock selection、正式 replay、auto promotion 和训练数据构造；暂不作为低风险自动治理目标。

### `trading_plan_generation_shared.py` contract validation callable 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式计划生成、订单、仓位、资金、Team Gate、governance 或 scheduler 消费语义的前提下，收窄 TradingPlan artifact 的 contract validation 诊断附加入口。
- 治理内容
  - 新增共享 `AttachContractValidation = Callable[[JsonDict], object]`，让 official / governed / held-add experiment 三条 full plan 构造链复用同一 callable 契约。
  - 将 `attach_contract_validation()` 入参从显式 `dict[str, Any]` 收敛为 `JsonDict`，内部只把已存在的 `diagnostics` / `governance` dict 显式收窄成可变 `MutableMapping[str, object]` 后附加 `contract_validation`。
  - held-action 实验 full plan helper 仅跟随 callable 类型，不改 held-add experiment 触发条件、信号、订单预览、计划 artifact 字段或写盘路径。
  - 没有改 `TradingPlanArtifact.from_dict()` 校验规则、contract_validation 输出字段、plan artifact builder 的字段组装、`to_jsonable()` 调用或 full plan 返回结构。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_shared.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_held_action_helpers.py zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：shared/generate/held-action helper 与相关 tests targeted `ruff` 通过。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` targeted `pytest` 通过。
  - Docker/app：shared properties / plan file semantics targeted `pytest` 通过，39 passed。
  - Docker/app：正式交易关键链路 artifact contract smoke targeted `pytest` 通过，1 passed。
- 影响面确认
  - 数据源：只使用内存态 full plan payload；本批不读写真实 runtime_data、不迁移文件、不改 latest/history/manifest、不改 schema 字段。
  - 生产者：official full plan、governed full plan、held-add experiment full plan 构造 helper。
  - 消费者：计划诊断里的 `contract_validation` facts-only 字段、相关生成测试、正式 artifact contract smoke。
  - 不改变正式交易订单、仓位、资金、正式 scheduler 消费、Team Gate 权重、TradingPolicy 参数、模型产物、registry/latest/history/manifest 指针或 RL reward/observation/action。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1310 -> 1304。
  - `trading_plan_generation_shared.py` 显式 `dict[str, Any]` 当前复查计数：31 -> 26。
- 未治理项及原因
  - `trading_plan_generation_shared.py` 剩余 `dict[str, Any]` 集中在 full plan artifact construction、write plan JSON、formal/governed/held-add plan payload 与 orders/signals/governance 边界，靠近正式计划 artifact，不建议在本批继续顺手改。
  - `trading_plan_generation_service_held_action_helpers.py` 仍有大量 held-action / H3 handoff 动态 payload；其中多处直接改信号字段、实验计划和正式 handoff 读法，后续必须按 held-action 专项单独 no-write，不做机械清数。

### `trading_plan_contracts.py` TradingPlanArtifact 最小契约类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TradingPlanArtifact 最小校验字段、contract_validation 结果、正式计划 artifact schema 或正式交易链路的前提下，收窄最小契约文件里的动态 payload 边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，将 `TradingPlanArtifact` dataclass 字段、`from_dict()`、`to_dict()` 和内部最小校验 helper 从显式 `dict[str, Any]` 收敛到 JSON-like 容器与只读 `Mapping` / `Sequence`。
  - `from_dict()` 仍保持原行为：非 dict-like 节点降级为空容器，signals 只保留 dict-like 行，并复制为普通 dict；`to_dict()` 仍返回复制后的普通 dict/list。
  - 校验规则未变：仍只检查 plan metadata、orders/status、signals target_position、seat/owner、RL incumbent、rebalance scheduler、team budget/exposure、learned-fields summary、Phase 2.5 summary、seat state snapshot 等既有字段。
  - 没有新增业务规则、门禁规则、网络取数、订单/仓位/资金逻辑，也没有改 plan artifact 写盘路径或 contract import surface。
- 验证结果
  - Docker/app：`mypy zservices/trading/contracts/trading_plan_contracts.py zservices/trading/trading_plan_generation_shared.py` 通过。
  - Docker/app：TradingPlan artifact contracts、正式关键链路 smoke targeted `ruff` 通过。
  - Docker/app：`tests/unit/zservices/trading/test_trading_plan_artifact_contracts.py` targeted `pytest` 通过，10 passed。
  - Docker/app：正式交易关键链路 artifact contract smoke targeted `pytest` 通过，1 passed。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_evidence.py` targeted `pytest` 通过。
- 影响面确认
  - 数据源：只处理内存态 TradingPlan artifact payload；本批不读写 runtime_data、不改 latest/history/manifest、不改 schema 字段。
  - 生产者：TradingPlanArtifact `from_dict()` / `to_dict()` 和最小校验 helper。
  - 消费者：`attach_contract_validation()`、正式 artifact contract smoke、TradingPlan artifact contract tests、交易计划 evidence tests。
  - 不改变正式交易订单、仓位、资金、scheduler 消费、Team Gate、TradingPolicy 参数、模型产物、registry/latest/history/manifest 指针或 RL reward/observation/action。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1304 -> 1280。
  - `trading_plan_contracts.py` 显式 `Any` / `dict[str, Any]` 当前复查计数：24 -> 0。
- 未治理项及原因
  - TradingPlan artifact 只做最小稳定契约校验，不在本批新增更严格业务规则；继续加字段门禁会扩大正式交易验收口径，必须单独设计。
  - 剩余高频 `dict[str, Any]` 仍集中在 TradingPolicy、RL serving/promotion、LGBM runtime、Team Signals、production replay、scheduler inbox、account snapshot 等正式主链或模型/资金边界；后续只能按单个低风险 helper 小批推进，不应机械清零。

### `position_sizing_posterior_service.py` facts-only posterior payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 Bayes/Kelly posterior 计算、offline eval history 证据筛选、stale fail-closed、governed-safe source policy、last/history 写盘路径或正式仓位行为的前提下，收窄 posterior facts-only 报告 payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict`，将 `_load_json_dict()`、`_as_dict()`、`_dict_at()`、`_nested_dict_at()`、posterior/report builder、`generate_position_sizing_posterior_report()`、`write_position_sizing_posterior_ssot()` 等从显式 `dict[str, Any]` 收敛为 JSON-like 容器或只读 `Mapping`。
  - 新增 `_float_or_none()` / `_int_or_zero()`，把 offline eval history 中动态数值读取显式收窄，保持原有无效值返回 `None` / `0` 的保守语义。
  - 保留原有 `edge_definition` 口径、`excess_vs_equal_weight` 默认、formal-like evidence mode 筛选、result-key 级样本合并、regime conditional credibility、rebalance evidence thresholds、ready/stale 诊断字段与 SSOT 写盘位置。
  - 没有改 posterior 公式、min windows、max age、retention、source policy、governed/paper 双输出、正式 position sizing 消费边界或任何下单/仓位/资金语义。
- 验证结果
  - Docker/app：`mypy zservices/trading/position_sizing_posterior_service.py` 通过。
  - Docker/app：posterior service 与 stale guard tests targeted `ruff` 通过。
  - Docker/app：`tests/unit/zservices/trading/test_position_sizing_posterior_stale_guard.py` targeted `pytest` 通过，9 passed。
- 影响面确认
  - 数据源：只读 `runtime_data/trading_plan_offline_eval_history` 中的 offline eval history；本批不下载、不重算、不迁移历史文件。
  - 生产者：position sizing posterior facts-only report generator 与 SSOT writer。
  - 消费者：显式研究/人工复核 posterior 证据、position sizing posterior stale guard tests、Bayes evidence closure 工具链。
  - 当前默认生产链已不自动启用 Bayes/Kelly 仓位缩放；本批不改变正式交易订单、仓位、资金、scheduler 消费、Team Gate、TradingPolicy 参数、模型产物、registry/latest/history/manifest 指针或 RL reward/observation/action。
- 当前效果
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1280 -> 1244。
  - `position_sizing_posterior_service.py` 显式 `Any` / `dict[str, Any]` 当前复查计数：36 -> 0。
- 未治理项及原因
  - `trading_plan_generation_service_position_sizing.py` 和正式 order builder 仍靠近正式仓位生成与订单构建，后续如果治理必须按 position sizing 正式消费者专项单独 no-write，不应和 facts-only posterior 报告混改。
  - `trading_policy_service.py`、`rl_serving_runtime.py`、`rl_training_runtime_promotion.py`、`lgbm_training_runtime.py`、Team Signals、production replay、scheduler inbox、account snapshot 等仍是高频热点，但都靠近正式主链、模型产物或资金事实，后续只能继续挑低风险 helper 小批推进。

### `trading_plan_generation_service_team_signals.py` verify/readout 代理壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 Team Signals 正式融合、owner/supporting trader、arbitration weights、seat ownership、buy/sell/reduce/keep 路由、订单、仓位、资金、scheduler 消费、训练 reward/observation/action 或模型 latest/manifest 的前提下，收窄 verify/readout 代理壳和只读计数字段的动态类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` / `JsonRows`，将顶部 verify/readout 代理函数返回值从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器。
  - 新增 `_int_or_zero()` / `_json_rows()`，让 learned-fields rollup、C2 样本展示、promotion evidence held-add preview 和 evidence snapshot 合并点先显式收窄再使用。
  - 同步 Team Signals 顶层函数边界测试与暂停区文档，把 `_int_or_zero()` / `_json_rows()` 标记为基础 JSON/type helper，避免误读成新增业务 helper。
  - 没有改 `_build_team_signals_from_trader_models()`、信号分数、席位归属、RL metadata 透传、target_position、订单生成、仓位或资金语义。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py` 通过。
  - Docker/app：Team Signals boundary / team default / offline eval verify / C1-C2 held-reduce routing targeted `pytest --no-cov` 通过，32 passed。
- 影响面确认
  - 数据源：只使用内存态 per-trader diagnostics、promotion evidence readout、offline eval verify readout 与 Team Signals diagnostics；本批不读取/写入生产数据，不迁移路径，不改 latest/history/manifest。
  - 生产者：Team Signals verify/readout 代理壳与只读 diagnostics 聚合。
  - 消费者：Team Signals boundary tests、team default tests、offline eval verify summary、held/reduce routing tests 与人工读板。
  - 不改变正式交易订单、仓位、资金、Team Gate 权重、TradingPolicy 参数、scheduler 消费、模型产物、registry/latest/history/manifest 指针或 RL reward/observation/action。
- 当前效果
  - `trading_plan_generation_service_team_signals.py` 显式 `dict[str, Any]` 当前复查计数：53 -> 38。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1219 -> 1204。
- 未治理项及原因
  - 本文件剩余动态类型集中在 Team Signals 主融合、owner/supporting trader、seat ownership、RL metadata 透传、signal rows、target_position 与正式路由 diagnostics；这些直接靠近正式计划语义，不能为了计数机械清理。
  - 后续如继续治理，应优先选择单个 facts-only readout/helper 子边界；涉及 `_build_team_signals_from_trader_models()`、signal_action、target_position、orders、positions 或 owner/supporting trader 时必须单独高风险设计。

### `share/contracts/evaluation_contracts.py` 核心评估契约 JSON 边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 回到本轮长期目标点名的核心契约文件，确认 `EvaluationResult.performance_metrics` 已不再是 `Any | None`，并继续收窄评估配置、结果、请求/响应和 EnhancedIndividualConfig 的 JSON-like payload 边界。
- 治理内容
  - 新增 `JsonDict = dict[str, object]` 与 `JsonRows = list[JsonDict]`，把 `EvaluationConfig.strategy_config`、`evaluator_specific_config`、`metadata` 收敛为 JSON-like 契约。
  - 将 `EvaluationResult.portfolio_history`、`trade_history`、`metadata`、`debug_info` 与 `to_dict()` 返回值收敛为 `JsonRows` / `JsonDict`。
  - 将 `EvaluationRequest.population_phenotypes`、`EvaluationResponse.metadata`、`EvaluationInput` / `EvaluationOutput` alias 从显式 `dict[str, Any]` 收敛为 JSON-like 契约。
  - 将 `EnhancedIndividualConfig` 的 `policy_kwargs`、`algorithm_kwargs`、`network_arch`、`hyperparams`、`to_dict()` 和 `from_dict()` 收敛为 `JsonDict` / `Mapping[str, object]`，并用 `_json_dict()`、`_str_or_default()`、`_float_or_default()`、`_int_or_default()` 显式处理旧 dict 输入。
  - 保留 `strategy_instance: Any | None`，因为它是真实策略对象注入边界，不是 JSON payload；本批不为了数字把对象边界伪装成结构化 dict。
- 验证结果
  - Docker/app：`mypy share/contracts/evaluation_contracts.py` 通过。
  - Docker/app：`ruff check share/contracts/evaluation_contracts.py` 通过。
  - Docker/app：evaluation contract / unified evaluator / business integration / metrics convergence targeted `pytest --no-cov` 通过，33 passed。
- 影响面确认
  - 数据源：无数据读取；只调整 Python 契约类型注解与旧 dict 输入收窄 helper。
  - 生产者：统一评估契约、统一训练评估器返回对象、EnhancedIndividualConfig 反序列化入口。
  - 消费者：统一训练评估器、业务集成测试、SSOT adapter、offline eval / trade gate / evidence metrics 等读取 `EvaluationResult.performance_metrics` 的消费者。
  - 不改变 `PerformanceMetrics` 强类型兼容、`to_dict()` 输出字段、评估器入口语义、回测指标计算、训练 reward/observation/action、模型 latest/manifest 或正式交易链路。
- 当前效果
  - `share/contracts/evaluation_contracts.py` 的 `EvaluationResult.performance_metrics` 当前为 `PerformanceMetrics | None`，旧 dict 输入通过 `_coerce_performance_metrics()` 兼容。
  - `share/contracts/evaluation_contracts.py` 显式 `dict[str, Any]` 当前复查计数：18 -> 0。
  - 该文件当前仅保留 `strategy_instance: Any | None` 作为真实对象注入边界。
- 未治理项及原因
  - `strategy_instance` 和 `RLEvaluationConfig.callback` 都是对象/回调边界，不是 JSON 契约；后续如要治理，应引入 Protocol，并先确认所有 evaluator 调用形态，不建议在本批做。
  - `share/contracts/unified_evaluator_schema.py` 仍存在同名历史 schema/示例契约，项目已有 `test_no_schema_evaluation_config_imports.py` 防止业务误导入；后续若继续治理，应单独做 schema SSOT 收敛评估，而不是在本批顺手改。

### `lgbm_training_runtime.py` 配置/诊断 JSON 壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 LightGBM fit、训练样本、label、feature contract、训练参数默认值、模型产物、history/manifest/latest 或 scheduler 消费语义的前提下，收窄 LGBM 训练 runtime 中配置、诊断、prepared-input 读取和 shared dataset 转交边界。
- 治理内容
  - 新增本文件局部 `JsonDict` / `JsonRows`，并补 `_dict_or_empty()`、`_list_or_empty()`、`_float_or_default()`、`_int_or_default()`，让动态 JSON-like 读取先显式收窄再使用。
  - 将 ranker future-return diagnostics、label distribution、market-state slice diagnostics、ranker hyperparams、label spec override、formal context 与 `_train_one()` 返回值从显式 `dict[str, Any]` 收敛为 JSON-like 固定容器或只读 `Mapping` / `Sequence`。
  - 对 baseline manifest/quality payload、prepared inputs 的 `g_train` / `g_val` / `effective_feature_cols` / `effective_parts_X`、dataset weight summary、data quality、shared dataset cache 读写结果做显式类型收窄。
  - 对 `LGBMRanker(**kwargs)` 保留一次受控 `cast(Any, ...)`，因为 LightGBM 构造器参数是第三方动态 kwargs 边界；本批不把第三方模型对象接口伪装成静态 JSON 契约。
  - 没有改 LGBM 拟合调用、样本构造、标签生成、特征列表、默认超参值、data quality 判定、paired-control 行为、pickle artifact、manifest/history/latest 指针或 scheduler 入口。
- 验证结果
  - Docker/app：`mypy zservices/training/lgbm_training_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/lgbm_training_runtime.py` 通过。
  - Docker/app：LGBM runtime hyperparams / training profile / sample weights / paired-control shared dataset targeted `pytest --no-cov` 通过，6 passed。
- 影响面确认
  - 数据源：只处理训练流程中已有的内存态 config、diagnostics、prepared inputs、baseline manifest/quality payload 和 shared dataset 返回值；本批不下载、不重算、不迁移历史数据。
  - 生产者：LGBM ranker training runtime、ranker config helper、shared dataset cache helper、post-fit diagnostics helper。
  - 消费者：LGBM ranker training runtime 的训练结果 payload、模型 artifact payload、finalize SSOT training outputs、paired-control 训练测试与人工读板。
  - 不改变正式交易订单、仓位、资金、scheduler 消费、训练 reward/observation/action、模型产物、registry/latest/history/manifest 指针或 LightGBM 训练语义。
- 当前效果
  - `lgbm_training_runtime.py` 显式 `dict[str, Any]` 当前复查计数：53 -> 28。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1204 -> 1179。
- 未治理项及原因
  - 本文件剩余动态类型集中在 LGBM 训练主编排入口、feature/label override 入参、shared progress callback、selection sample 加载/训练、模型输出 rows 与 selection diagnostics 等区域。
  - 这些区域更靠近真实训练样本、模型产物、callback surface、selection history 和 artifact 输出；后续如果继续治理，必须按单个子边界单独 no-write 与 targeted 验证，不建议在本批为了数字继续清理。

### `trading_plan_generation_service_generate_plan_inputs.py` plan-input / seat-state snapshot 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式计划生成、plan_inputs 字段、seat_state_snapshot 字段、local market data preflight、auto exclusions、订单、仓位、资金或 scheduler 消费语义的前提下，收窄 plan-input helper 内部 JSON-like 读取边界。
- 治理内容
  - 新增本文件局部 `JsonDict`，将 `_dict_or_empty()`、`_list_or_empty()`、`_jsonable_dict()` 从显式动态 dict/list 收敛为 JSON-like helper，并支持只读 `Mapping` 输入。
  - 将 seat ownership summary、seat_state_snapshot 构造、plan_inputs enrichment、held-add flag 移除、generation payload merge、snapshot context、local market data preflight diagnostics、live/preseed seat budget helper 的输入读取收窄为 `Mapping[str, object]` / `JsonDict`。
  - 对 `compute_auto_exclusions_for_snapshot()` 与 snapshot filter 这类动态回调返回先做 tuple / Mapping 判断，再写入 context，避免继续对 `object` 链式取值。
  - 保留对外返回面的 `dict[str, Any]`：这些 helper 仍被正式 `generate.py` 主编排当作动态 payload 接着组装，强行改成 `JsonDict` 会把治理范围扩大到正式 generate 主链，不符合本批小步边界。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 通过。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 全量 targeted `pytest --no-cov` 通过，72 passed。
- 影响面确认
  - 数据源：只处理内存态 plan_inputs、account_config、diagnostics、seat ledger JSON、stock selection snapshot 和 local preflight diagnostics；本批不下载、不重算、不迁移历史数据。
  - 生产者：plan-input helper、seat_state_snapshot helper、local market data preflight context helper。
  - 消费者：正式 `generate.py` 主编排、`trading_plan_generation_service` facade、generate_plan_inputs unit tests 与人工读板。
  - 不改变正式交易订单、仓位、资金、Team Gate、TradingPolicy 参数、scheduler 消费、模型产物、registry/latest/history/manifest 指针或 RL reward/observation/action。
- 当前效果
  - `trading_plan_generation_service_generate_plan_inputs.py` 显式 `dict[str, Any]` 当前复查计数：45 -> 9。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1179 -> 1143。
- 未治理项及原因
  - 剩余 9 处 `dict[str, Any]` 是被正式 `generate.py` 动态主编排继续消费的对外返回面；治理它们需要同时收窄 generate 主链里的 `payload`、`payload_context`、`plan_inputs_effective`、seat snapshot 与订单计划组装变量，应单独作为正式生成主编排类型契约专项。
  - 本批曾做过扩大 mypy 试探，`generate.py` 当前会暴露大量主编排动态对象边界；这些不是本批 plan-input helper 能独立、安全完成的低风险项，不应夹带治理。

### `share/utils/stock_selection_feature_builders.py` 选股特征事实行类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 v2-v11 选股特征公式、字段名、缺失值 NaN 语义、feature set registry、LGBM 样本构造或训练产物的前提下，收窄选股特征共享入口的外部事实行输入边界。
- 治理内容
  - 新增局部 `JsonDict` / `_dict_or_empty()`，把 fundamental、fina_indicator、market_env、stock_behavior、sector_resonance、fund_flow、structure_intent 等输入从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 将 `_safe_get()` / `_safe_float()` 调整为先按 `SupportsFloat` / `SupportsIndex` 等数值协议收窄，再转换为 float，保持无效值返回默认值或 NaN 的原语义。
  - 对 market-env probability distribution 和 structure scores 这类嵌套 payload 先判断 `Mapping` 再复制成普通 dict，避免对 `object` 继续链式读取。
  - 没有改任一特征字段、窗口、公式、feature set 常量、`__all__` 导出、registry 路由或数据读取来源。
- 验证结果
  - Docker/app：`mypy share/utils/stock_selection_feature_builders.py` 通过。
  - Docker/app：`ruff check share/utils/stock_selection_feature_builders.py tests/unit/share/utils/test_stock_selection_feature_builders.py ...` 通过。
  - Docker/app：`tests/unit/share/utils/test_stock_selection_feature_builders.py` 通过，12 passed。
  - Docker/app：feature supply registry targeted pytest 通过，9 passed。
  - Docker/app：LGBM SSOT dataset v3/v5 + Pandera targeted pytest 通过，19 passed。
- 影响面确认
  - 数据源：只处理调用方已传入的内存态行情辅助事实行；本批不下载、不重算、不迁移任何数据。
  - 生产者：`stock_selection_feature_builders.py` v2-v11 特征构造函数。
  - 消费者：feature supply registry、LGBM ranker SSOT dataset service、Pandera feature matrix 校验、相关单元测试与训练样本构造链路。
  - 不改变训练 label、feature set 版本、模型产物、registry/latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `share/utils/stock_selection_feature_builders.py` 显式 `dict[str, Any]` 当前复查计数：46 -> 0。
  - `share` 全体显式 `dict[str, Any]` 当前复查计数：278 -> 232。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数仍为 1143；本批治理的是 zservices 训练数据消费者依赖的 share 层共享入口。
- 未治理项及原因
  - `build_stock_selection_features_v11_1_energy_profile_trader_specific(**kwargs: Any)` 保留，因为这是当前 feature scope / registry 使用的动态透传入口，不是 JSON fact row 契约；如要治理，需要单独确认 registry 对各 feature builder 的调用协议。
  - `share/utils/stock_selection_feature_builders_archive.py` 是历史归档文件，本批不治理；若未来确认无正式消费者，可按归档/删除或 archive typing 专项单独处理，不应和正式实现混改。

### `task_request_inbox.py` JSON/readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 UI/CLI -> scheduler request inbox 正式契约、request_type、payload_hash、dedupe、not_before、active download conflict、receipt 字段或 create_task 调用语义的前提下，收窄 JSON/readout 外壳边界。
- 治理内容
  - 新增局部 `JsonDict` / `JsonRows` / `_dict_or_empty()`，统一把 JSON-like 输入先收窄为普通 dict，再参与 hash、receipt、active snapshot readout 和 normalize request。
  - `submit_task_request()` 的 `payload` 入参从可变 `dict[str, Any]` 收窄为只读 `Mapping[str, object]`，写盘结构和返回字段保持原样。
  - `list_active_data_download_tasks()` 返回内部收窄为 `JsonRows`，metadata 节点先用 `_dict_or_empty()` 处理，再附加 `snapshot_file`，不改变活跃任务过滤规则。
  - `_safe_read_json_dict()`、`_json_dumps_stable()`、`_compute_payload_hash()`、`_write_receipt()`、`_normalize_request()` 的内部 JSON 容器收窄为 `Mapping[str, object]` / `JsonDict`。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/task_request_inbox.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/task_request_inbox.py tests/unit/zservices/test_task_request_inbox.py tests/zservices/data/test_data_download_web_service_symbol_universe_contract.py` 通过。
  - Docker/app：`tests/unit/zservices/test_task_request_inbox.py` 通过，24 passed。
  - Docker/app：active download readout targeted pytest 通过，1 passed。
- 影响面确认
  - 数据源：只读/写既有 `runtime_data/task_requests` inbox/receipts/processed/failed JSON，以及 scheduler history 中的数据下载 task snapshot；本批不迁移目录、不改 schema 字段。
  - 生产者：UI/CLI submit request、scheduler inbox processor、active download readout。
  - 消费者：scheduler 主循环、data download web service active task readout、offline compare / trader plan / account reset request 工具和相关 tests。
  - 不改变正式 scheduler 消费、任务类型、优先级、metadata 字段、订单、仓位、资金、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `task_request_inbox.py` 显式 `dict[str, Any]` 当前复查计数：30 -> 21。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1143 -> 1134。
- 未治理项及原因
  - `_TaskRequestScheduler.create_task(metadata: dict[str, Any])`、正式 receipt/summary 返回面、各 request_type 的 task metadata builder 仍保留动态 dict；这些是 scheduler 正式消费契约，继续治理需要逐个 request_type 做 contract/consumer 专项，不能为了计数一次性替换。
  - `scheduler_trader_plan_export.py`、`scheduler_stock_selection.py` 等 downstream scheduler 文件当时仍是热点；后续已分别按 readout/helper 小批推进，剩余正式 metadata 主契约仍需继续按专项治理。

### `scheduler_handlers_mixin.py` stock-price scheduler JSON/metadata 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 stock price 日更、补数、margin retry、snapshot sync、asset index refresh 或正式 scheduler 消费语义的前提下，收窄 scheduler handler 中动态 JSON/readout/metadata 读取边界。
- 治理内容
  - 新增局部 `JsonDict` / `JsonRows`、`_as_dict()`、`_as_rows()`、`_int_or_default()`、`_float_or_default()`、`_string_set()`、`_string_list()` 和 `_download_day_completed()`，让外部服务返回与 task metadata 先显式收窄再读取。
  - 将 stock behavior refresh、trad data snapshot sync、asset index refresh、raw snapshot coverage evidence、failed result rows、weekly redownload rows、auto weekly retry rows、prev-day retry result、gap repair diagnostics 的类型边界从显式 `dict[str, Any]` 收敛为 JSON-like mapping。
  - 用 `_Closeable` Protocol 约束 Mongo asset index client 的 `close()`，修复原文件基线中 `object.close()` 的类型逃逸。
  - 没有改下载模式、DataType 选择、daily/weekly redownload 判定、margin retry 延迟策略、raw snapshot coverage override、stock daily gap repair、required open-day repair、quarterly refresh、snapshot sync dispatch 或 asset index 写入语义。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py tests/zservices/jobs/test_scheduler_stock_price_daily_integrity.py tests/unit/zservices/jobs/test_scheduler_snapshot_sync_hooks.py tests/unit/zservices/jobs/test_daily_workflow_stock_price_gap_repair_hook.py` 通过。
  - Docker/app：scheduler stock-price / snapshot sync / gap repair targeted `pytest --no-cov` 通过，17 passed。
- 影响面确认
  - 数据源：只处理调度执行时已有的内存态 task metadata、DataDownloadWebService 返回、DownloadStatusManager 状态、raw snapshot coverage audit readout 和 gap repair diagnostics；本批不下载、不重算、不迁移数据。
  - 生产者：`DataUpdateSchedulerHandlersMixin` 的 stock price / trading calendar handler 和 post-stock-price side-effect helper。
  - 消费者：scheduler task execution、stock price daily integrity tests、snapshot sync hook tests、gap repair hook tests 和人工读板。
  - 不改变订单、仓位、资金、正式 scheduler request 消费、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_handlers_mixin.py` 显式 `dict[str, Any]` 当前复查计数：20 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1134 -> 1114。
  - 原文件 targeted mypy 基线 8 个类型边界错误已清零。
- 未治理项及原因
  - scheduler 目录当时仍有 `scheduler_core_mixin.py`、`scheduler_stock_selection.py`、`scheduler_trader_plan_export.py` 等动态 metadata/readout 热点；后续已完成 core、stock-selection 与 trader-plan-export 的部分外壳治理，剩余正式 metadata/readout 主契约继续按专项推进。
  - 暂停原因：这些文件多处直接承接正式 task metadata、request type、plan export 或 stock selection 调度语义；后续应按单个 readout/helper 或单个 request_type 做 no-write 与 targeted 验证，不能为清数字整体替换。

### `scheduler_core_mixin.py` 启动 reconcile / gap repair 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 scheduler 启动、定时任务、任务队列、startup gap repair 或正式 task metadata/readout surface 的前提下，收窄启动 snapshot reconcile 和 recent plan gap repair 的 JSON/readout 类型边界。
- 治理内容
  - 新增局部 `JsonDict` / `JsonRows` / `_as_dict()`，将 `ensure_snapshot_ready()` 启动对账返回先收窄，再读取 `host.latest_common_trade_date` 与 `snapshot.latest_common_trade_date`。
  - 将 recent formal plan gap rows、`snapshot_reconcile` 输入、startup reconcile 返回、`evidence_refresh` payload 和 trading plan gap repair cycle 返回收窄为 JSON-like mapping。
  - 保留 `create_task(metadata)`、`get_task_status()`、`get_task_snapshot()`、`list_tasks()`、`_task_to_dict()`、training schedule `base_metadata` 等正式 scheduler task metadata/readout surface 的 `dict[str, Any]`；这些是 UI/调试端/任务状态服务继续消费的动态契约，不能在本批强改。
  - 没有改 workflow 创建、任务执行、startup gap scan 条件、account epoch reset 过滤、stock selection / trader plan export 修复调用、evidence refresh 写入或 scheduler job 触发语义。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_core_mixin.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_core_mixin.py tests/unit/zservices/jobs/test_scheduler_snapshot_sync_hooks.py` 通过。
  - Docker/app：startup gap / snapshot hook targeted `pytest --no-cov` 通过，12 passed。
- 影响面确认
  - 数据源：只处理内存态 startup reconcile readout、recent plan gap scan rows 和 gap repair cycle readout；本批不下载、不重算、不迁移数据。
  - 生产者：`DataUpdateSchedulerCoreMixin` 的 startup snapshot reconcile、startup plan gap scan/repair 和 periodic trading plan gap repair cycle。
  - 消费者：scheduler initialize、scheduled trading plan gap repair、task state service readout、startup gap reconcile tests、snapshot hook tests 和人工读板。
  - 不改变订单、仓位、资金、正式 scheduler task metadata surface、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_core_mixin.py` 显式 `dict[str, Any]` 当前复查计数：15 -> 9。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：1114 -> 1107。
  - 原文件 targeted mypy 基线 2 个启动 reconcile `.get()` 类型边界错误已清零。
- 未治理项及原因
  - 本文件剩余 9 处集中在正式 task metadata、task status/snapshot/list、`_task_to_dict()` 和 training schedule `base_metadata` surface。
  - 暂停原因：这些是 scheduler 与 task state service / UI / workflow factory 的动态契约面；继续治理需要先统一 task snapshot TypedDict 或 dataclass 契约，并同步消费者，不应在本批顺手替换。

### `scheduler_selection_mixin.py` completed-task metadata 回填类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 stock selection 执行、信号导出、TradeGate preview 或正式计划文件读取语义的前提下，收窄 scheduler selection mixin 中 completed-task metadata 回填边界。
- 治理内容
  - 新增局部 `JsonDict` / `_as_dict()`，将 `_resolve_stock_selection_for_downstream_tasks()` 返回的 `stock_selection` 与 `stock_selection_by_trader` 先显式收窄为 JSON-like mapping。
  - 将 TYPE_CHECKING 下的 `completed_tasks` 从 `dict[str, Any]` 收敛为 `dict[object, CompletedTaskLike]`，对齐 `context_utils.find_completed_task_metadata()` 的真实协议。
  - 保留 `persist_stock_selection_snapshot()` payload、signal generation metadata、per-trader signal export metadata、TradeGate preview summary 等动态 dict；这些仍是 scheduler/UI/审计读板和正式信号导出 surface，不能在本批顺手替换。
  - 没有改 stock selection 任务执行、上游 completed task 匹配规则、as_of_date 对齐规则、信号 CSV 写盘、history 写盘、TradeGateService 调用或 task metadata 字段。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py tests/zservices/jobs/test_scheduler_signal_export.py tests/zservices/jobs/test_scheduler_helpers.py tests/unit/zservices/jobs/test_scheduler_context_utils.py` 通过。
  - Docker/app：scheduler signal export / helper / context utils targeted `pytest --no-cov` 通过，38 passed。
- 影响面确认
  - 数据源：只处理内存态 task metadata 和 completed task metadata；本批不下载、不重算、不迁移数据，不改 CSV/JSON 写盘路径。
  - 生产者：`DataUpdateSchedulerSelectionMixin` 的 downstream stock selection metadata resolver。
  - 消费者：daily workflow 下游任务、signal export tests、scheduler helper tests、context utils tests 和人工读板。
  - 不改变订单、仓位、资金、正式 plan 文件选择、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_selection_mixin.py` 显式 `dict[str, Any]` 当前复查计数：10 -> 7。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1107 -> 1105。
  - 原文件 targeted mypy 基线 3 个 completed-task metadata 类型边界错误已清零。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 snapshot persistence payload、signal CSV/per-trader export metadata、TradeGate preview summary 与正式计划 JSON 读取。
  - 暂停原因：这些边界直接服务 UI/审计读板、信号导出和 formal plan artifacts；继续治理需要先定义 signal export metadata / TradeGate preview TypedDict，并同步相关消费者，不应在本批为计数继续替换。

### `account_snapshot_service.py` account snapshot JSON/epoch 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变账户快照 SSOT、现金/持仓/费用/seat cash 计算、account_config 字段或计划链路消费语义的前提下，收窄账户快照服务外围 JSON/epoch/evidence 类型边界。
- 治理内容
  - 新增局部 `JsonDict`，将 `_load_account_epoch()`、`_dict_or_empty()`、`_build_reset_formal_seat_cash_seed()` evidence、`_resolve_epoch_seed_for_events()` evidence、`_extract_formal_seat_cash_seed_from_ledger()` 输入和 `_carry_forward_formal_seat_cash_for_empty_snapshot()` 外壳收敛为 JSON-like mapping。
  - 将从 JSON payload 读取的 cash、portfolio value、position qty、deposit/withdraw amount、fill quantity/price/fees 统一走既有 `_to_float()`，保持无效值按 `0.0` 的原语义，同时避免更严格 `JsonDict` 后继续直接 `float(object)`。
  - 保留 lot/event/snapshot/account_config 等核心资金契约面的动态 dict；这些直接承载正式账户快照、seat holdings、现金、持仓和计划输入，后续如要治理必须单独设计 TypedDict/dataclass 契约并做更宽回归。
  - 没有改 `runtime_data/accounting/*` 路径、snapshot latest/history 写盘、fees 缺失 fail-fast、seat cash seed/carry-forward/repair/rebalance 逻辑、account_config 输出字段或 formal trader 类型。
- 验证结果
  - Docker/app：`mypy zservices/accounting/account_snapshot_service.py` 通过。
  - Docker/app：`ruff check zservices/accounting/account_snapshot_service.py tests/unit/zservices/accounting/test_account_snapshot_service.py` 通过。
  - Docker/app：account snapshot targeted `pytest --no-cov` 通过，18 passed。
- 影响面确认
  - 数据源：只处理既有 `runtime_data/accounting/account_epoch.json`、账户快照 JSON、paper trading portfolio history payload 和 ledger event payload 的内存态读取；本批不迁移、不删除、不重算数据。
  - 生产者：`AccountSnapshotService` 的 epoch seed、formal seat cash seed/carry-forward 和 paper trading fallback snapshot helper。
  - 消费者：account snapshot unit tests、account_config 构建、scheduler trader plan export account snapshot priority tests 的下游读法。
  - 不改变订单、仓位、资金真实数值规则、正式 scheduler task metadata、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `account_snapshot_service.py` 显式 `dict[str, Any]` 当前复查计数：33。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1098。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 ledger events、seat lots、snapshot/account_config 输出、paper trading fallback、formal seat cash repair/rebalance 等资金主链。
  - 暂停原因：这些边界直接影响账户现金、持仓、席位资金和计划输入；继续治理需要先设计账户快照/seat lots/account_config 的强类型契约，并跑更宽的 formal trading critical path 验证，不应在本批为数字继续替换。

### `production_aligned_replay_service.py` current incumbents / derived reports 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 production-aligned replay 的模式、窗口、backfill、offline eval、计划生成或 runtime 写盘语义的前提下，收窄 current incumbents 与 derived report 读板外壳类型边界。
- 治理内容
  - 新增局部 `JsonDict`，将 `_summarize_backfill_result()`、`_refresh_derived_reports()`、`_build_stock_selector_snapshot()`、`_build_rl_incumbents_snapshot()`、`_build_current_incumbents_snapshot()`、`_load_current_incumbents_snapshot_override()`、`_resolve_trader_rl_serving_registry_path()` 和 `_validate_current_incumbents()` 的外壳收敛为 JSON-like mapping。
  - 将 `_dict_value_or_empty()` 调整为只读 `Mapping[str, object]` 输入，并新增 `_list_or_empty()`，避免 validation helper 对 `object` 直接 `list()`。
  - 修复 `profit_path_diagnostics` artifacts 读取处的 `object.get` 类型逃逸：先用 `_dict_or_empty()` 收窄，再读取 `scene_last_path`。
  - 没有改 replay mode、alignment guard、window sampling、plan backfill、offline eval 调用、trading plan generation、current incumbent 校验规则、runtime channel 隔离、report latest/history 写盘或 process lock。
- 验证结果
  - Docker/app：`mypy zservices/trading/production_aligned_replay_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/production_aligned_replay_service.py tests/unit/zservices/test_production_aligned_replay_service.py tests/unit/zservices/production_aligned_replay_service_tail_tests.py` 通过。
  - Docker/app：production aligned replay targeted `pytest --no-cov` 通过，30 passed。
- 影响面确认
  - 数据源：只处理内存态 current incumbents snapshot、RL incumbents registry readout、stock selector config registry readout、derived reports readout 和 profit diagnostics artifacts readout；本批不重算、不迁移、不删除任何 runtime 数据。
  - 生产者：production aligned replay 外壳的 current incumbents / derived report / validation helper。
  - 消费者：production aligned replay service tests、tail tests、UI runtime/report detail 和 downstream evidence services。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `production_aligned_replay_service.py` 显式 `dict[str, Any]` 当前复查计数：52 -> 41。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1087。
  - 原文件 targeted mypy 基线 1 个 `object.get` 类型边界错误已清零。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 request/runtime/report 顶层 payload、plan inputs、historical account config、offline eval report override、resume items、replay item rows 和 final output。
  - 暂停原因：这些边界直接承载 replay 报告主契约、计划生成输入、account context 和 offline eval 结果；继续治理需要按 report schema / replay item / account context 单独设计 TypedDict，不应在本批为计数继续替换。

### `production_aligned_replay_service.py` resume / report artifacts 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 production-aligned replay 的 resume 命中、report latest/history 写盘、runtime state、offline eval replay item 或正式 replay 语义的前提下，继续收窄 report/resume 外壳类型边界。
- 治理内容
  - 将 `_safe_write_json()`、`_read_json_dict()`、`_dict_or_empty()`、`_write_runtime_state()`、`_load_resume_items()` 和 `_write_report_artifacts()` 的外壳收敛为 `Mapping[str, object]` / `MutableMapping[str, object]` / `JsonDict`。
  - `_load_resume_items()` 读取历史报告时先收窄 `results` 与 `offline_eval_replay`，再读取 `items`，避免链式 `dict[str, Any]` 逃逸。
  - `_write_report_artifacts()` 写 last/history 后先收窄既有 `artifacts`，再回写路径字段，保持原有 artifact 字段兼容。
  - `build_historical_account_config_for_replay_day()` 中 seat ledger summary 和 resumed item artifacts 复制改为 `_dict_or_empty()`，避免直接 `dict(object)`。
  - 没有改 request fingerprint、resume 跳过 error item 的规则、runtime_status/last/history 路径、report file 命名、offline eval replay item 字段、plan generation、backfill 或 derived report refresh。
- 验证结果
  - Docker/app：`mypy zservices/trading/production_aligned_replay_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/production_aligned_replay_service.py tests/unit/zservices/test_production_aligned_replay_service.py tests/unit/zservices/production_aligned_replay_service_tail_tests.py` 通过。
  - Docker/app：production aligned replay targeted `pytest --no-cov` 通过，30 passed。
- 影响面确认
  - 数据源：只处理既有 replay history JSON、runtime state JSON、report artifact 字段和 seat ledger summary 的内存态读写；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：production aligned replay 外壳的 resume loader、runtime state writer、report artifact writer 和 historical account config readout。
  - 消费者：production aligned replay service tests、tail tests、UI runtime/report detail 和 downstream evidence services。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `production_aligned_replay_service.py` 显式 `dict[str, Any]` 当前复查计数：41 -> 34。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1080。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 request payload、plan inputs、historical account config 主体、offline eval report override、replay item rows、runtime_state 主体和最终 report 输出。
  - 暂停原因：这些边界承载 replay 主契约、计划生成输入、account context 和 offline eval 结果；继续治理需要拆成 report schema / replay item / account context / request payload 等专项，并同步更多 UI 与 evidence 消费者。

### `production_aligned_replay_service.py` request fingerprint 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 request fingerprint 内容、hash 算法、resume 命中或 replay 主流程语义的前提下，继续收窄 fingerprint 外壳输入边界。
- 治理内容
  - 将 `build_request_fingerprint()` 的 `request_payload` 与 `current_incumbents_snapshot` 输入从显式 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 复用 `_dict_value_or_empty()` 读取 current incumbents 子节点，并用 `_list_or_empty()` 显式收窄 `trader_types`、`horizons` 和 RL missing traders，避免对 `object` 直接 `list()`。
  - 没有改 fingerprint 字段集合、JSON 排序方式、hash 算法、current incumbents digest 取值、resume 命中规则、account context、plan generation、report latest/history 写盘或正式消费者语义。
- 验证结果
  - Docker/app：`mypy zservices/trading/production_aligned_replay_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/production_aligned_replay_service.py tests/unit/zservices/test_production_aligned_replay_service.py tests/unit/zservices/production_aligned_replay_service_tail_tests.py` 通过。
  - Docker/app：production aligned replay targeted `pytest --no-cov` 通过，30 passed。
- 影响面确认
  - 数据源：只处理调用方传入的 request payload、current incumbents snapshot 内存态读取；本批不读写、不迁移、不删除 runtime 数据。
  - 生产者：production aligned replay 外壳的 request fingerprint helper。
  - 消费者：resume loader、report writer、production aligned replay service tests 和 tail tests。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `production_aligned_replay_service.py` 显式 `dict[str, Any]` 当前复查计数：34 -> 32。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1080 -> 1078。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 plan inputs、historical account config 主体、offline eval report override、replay item rows、runtime_state 主体、kwargs 兼容入口和最终 report 输出。
  - 暂停原因：这些边界承载 replay 主契约、计划生成输入、account context、offline eval 结果或历史 kwargs 兼容面；继续治理需要按 report schema / replay item / account context / request wrapper 等专项推进，并同步更宽消费者验证。

### `production_aligned_replay_service.py` research override / plan-input helper 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 research override、offline eval seed、plan input 字段、账户快照有效性判定或 kwargs wrapper 兼容语义的前提下，继续收窄 replay 外围 helper 的动态类型边界。
- 治理内容
  - 将 `_extract_research_max_orders_override()`、`_build_replay_plan_generation_config()`、`_seed_replay_offline_eval_report()`、`build_plan_inputs_for_snapshot()`、`_snapshot_has_effective_account_context()` 和 `_kwargs_optional_dict()` 的输入/返回外壳收敛为 `Mapping[str, object]` / `JsonDict`。
  - `_extract_research_max_orders_override()` 对 `max_orders_per_trader_override` 先显式收窄为字符串或数值后再 `int()`，保持原有非法值返回 `None` 的语义。
  - `_rebuild_all_plans_with_current_incumbents()` 的 research flags、trading policy override、offline eval override 入参同步收窄为只读 `Mapping`，避免 helper 之间继续传播 `dict[str, Any]`。
  - `ProductionAlignedReplayRequest.research_experiment_flags` 和 kwargs dict wrapper 收敛为 `JsonDict | None`，但 `generate_production_aligned_replay_report()` 最终返回主 report 契约保持不动。
  - 没有改 research override 字段、offline eval seed 写盘路径、plan_inputs 字段、账户快照有效性判定、kwargs 允许 key、replay item、runtime_state 或最终 report schema。
- 验证结果
  - Docker/app：`mypy zservices/trading/production_aligned_replay_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/production_aligned_replay_service.py tests/unit/zservices/test_production_aligned_replay_service.py tests/unit/zservices/production_aligned_replay_service_tail_tests.py` 通过。
  - Docker/app：production aligned replay targeted `pytest --no-cov` 通过，30 passed。
- 影响面确认
  - 数据源：只处理调用方传入的 research flags、override payload、account snapshot 内存态读取和 kwargs wrapper；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：production aligned replay 外壳 helper 和 request wrapper。
  - 消费者：production aligned replay service tests、tail tests、research runtime/report detail 与 plan generation 调用壳。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `production_aligned_replay_service.py` 显式 `dict[str, Any]` 当前复查计数：32 -> 19。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1078 -> 1065。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 trading policy/offline eval override loader 返回面、plan coverage report、historical account config 主体、runtime_state 主体、rebuild summary、replay item rows、current incumbents snapshot 局部变量和最终 report 输出。
  - 暂停原因：这些边界分别承载文件读取诊断、账户/仓位配置、正式 replay 主报告或计划生成结果聚合；继续治理需要按 report schema / account context / replay summary 单独设计，不应在本批为数字继续替换。

### `production_aligned_replay_service.py` override loader / plan coverage 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 override 读取、coverage 统计、fair25d replace 判定或 historical-only 缺口阻断语义的前提下，继续收窄 replay 只读诊断外壳。
- 治理内容
  - 将 `_load_research_trading_policy_override()` 和 `_load_research_offline_eval_override()` 返回收敛为 `JsonDict | None, JsonDict`，保持 official channel 禁用 override、路径校验、content digest 与诊断字段不变。
  - 将 `_inspect_plan_coverage()` 返回和 `_build_fairness_window_qualification()` 输入输出收敛为 `JsonDict` / `Mapping[str, object]`。
  - 新增 `_int_or_zero()`，让 coverage 计数字段在 fairness qualification 和 replay 缺口阻断处先显式收窄，再参与整数比较。
  - 没有改 coverage 字段名、missing days 统计、fair25d replace 必须全覆盖的判定、historical-only 缺口阻断、rebuild-all 流程或最终 report schema。
- 验证结果
  - Docker/app：`mypy zservices/trading/production_aligned_replay_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/production_aligned_replay_service.py tests/unit/zservices/test_production_aligned_replay_service.py tests/unit/zservices/production_aligned_replay_service_tail_tests.py` 通过。
  - Docker/app：production aligned replay targeted `pytest --no-cov` 通过，30 passed。
- 影响面确认
  - 数据源：只读取 override JSON 与 plan coverage 文件存在性；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：production aligned replay 的 override loader、plan coverage helper 和 fairness qualification helper。
  - 消费者：production aligned replay 主流程、service tests、tail tests 与 report detail 只读展示。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `production_aligned_replay_service.py` 显式 `dict[str, Any]` 当前复查计数：19 -> 13。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1065 -> 1059。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 historical account config 主体、runtime_state 主体、rebuild summary、replay item rows、current incumbents snapshot 局部变量和最终 report/kwargs 返回主契约。
  - 暂停原因：这些边界直接承载账户/仓位配置、replay 主报告或正式计划生成结果聚合；继续治理需要先设计 report schema / account context / replay summary 的稳定契约，不能为计数继续替换。

### `trading_plan_offline_evaluation_service_report_generators.py` paper trading report 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 paper trading replay、cash-only 账户 SSOT、official order replay、zero-target 展开或离线评估算法语义的前提下，收窄 paper trading report 外围 JSON 容器。
- 治理内容
  - 将 `generate_paper_trading_last_report()` 的 `initial_account_snapshot` 输入收敛为只读 `Mapping[str, object] | None`。
  - 将 `calendar_meta`、`initial_snapshot_payload`、signals/raw signals/execution metadata rows、cash-only portfolio history、dropped rows、portfolio/trade/order history、`result_raw` 与 `execution_diagnostics_source` 收敛为 `JsonDict` / `JsonRows`。
  - 将 initial capital 的动态读取从直接 `float(object)` 改为已有 `_safe_float_for_snapshot_seed()`，避免 JSON payload 读值继续逃逸。
  - 抽出 `inputs: JsonDict` 作为稳定报告子容器，避免 report 构造过程中反复通过 `out["inputs"]` 做动态链式写入。
  - 没有改 plan-day/window 选择、epoch reset、initial snapshot 忽略规则、信号 carry-forward、zero-target 展开、market-data drop、official order replay、cash-only report、Pandera 只读告警、offline eval 主报告或 policy tuning 算法。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py tests/zservices/trading/test_trading_plan_offline_evaluation_service.py tests/zservices/trading/test_trading_plan_offline_eval_zero_target_replay.py tests/unit/zservices/test_trading_plan_offline_evaluation_pandera.py` 通过。
  - Docker/app：相关 targeted `pytest --no-cov` 通过，19 passed。
- 影响面确认
  - 数据源：只读取既有 plan report、calendar、account snapshot、market data 和 paper replay 内存态结果；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：paper trading last report generator 的报告外壳。
  - 消费者：trading plan offline evaluation wrapper、paper trading UI/readout、Pandera 只读告警测试、zero-target replay 测试。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `trading_plan_offline_evaluation_service_report_generators.py` 显式 `dict[str, Any]` 当前复查计数：14。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1043。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 offline eval 主报告输出、per-trader/per-horizon 评估 payload、cash/equity replay runner 回调、policy tuning 已有主输出兼容面等区域。
  - 暂停原因：这些边界承载正式 offline eval report schema、回测结果聚合或既有 wrapper 返回主契约；继续治理需要按 offline eval 主报告 schema 单独设计，不应在 paper trading 外壳批次里扩大范围。

### `trading_plan_offline_evaluation_service_report_generators.py` 25d gate / replay row 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 offline-eval 主报告、paper trading replay、baseline/candidate 评估、Pandera 只读告警或写盘路径的前提下，收窄固定 25d evidence gate 与 replay 日序列 row 外壳。
- 治理内容
  - 将 `_build_effective_fair25d_evidence_gate()` 返回从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 offline-eval replay 中的 `signals_by_date`、`signals_by_date_governed`、`signals_by_date_held_add_experiment` 收敛为 `dict[str, JsonRows]`。
  - 将 held-add preview、cash baseline 日序列、equal-weight baseline 日序列与 `_run_safe()` 返回收敛为 `JsonRows` / `JsonDict`。
  - 试探收窄公开 report 返回和 `per` 主容器后，`mypy` 暴露其内部仍依赖动态嵌套读写；该部分已撤回，未留下半治理状态。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py tests/zservices/trading/test_trading_plan_offline_evaluation_service.py tests/zservices/trading/test_trading_plan_offline_eval_zero_target_replay.py tests/unit/zservices/test_trading_plan_offline_evaluation_pandera.py` 通过。
  - Docker/app：offline-eval report generator targeted `pytest --no-cov` 通过，19 passed。
- 影响面确认
  - 数据源：仍只读计划 JSON、calendar、market data、account snapshot 和 paper/offline replay 内存态结果；本批不下载、不重算、不迁移 runtime 数据。
  - 生产者：offline-eval report generator 的 25d evidence gate 与 replay row 组装。
  - 消费者：offline-eval report tests、zero-target replay tests、Pandera 只读告警 tests、scheduler offline-eval 下游读法。
  - 不改变订单、仓位、资金、正式交易计划生成、scheduler task、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_offline_evaluation_service_report_generators.py` 显式 `dict[str, Any]` 当前复查计数：14 -> 4。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：769 -> 759。
- 未治理项及原因
  - 剩余 4 处集中在公开 report 返回、paper trading report 主输出、offline-eval 主输出和 per-horizon report 主容器。
  - 暂停原因：这些位置承载 report schema 与嵌套 result 读写；继续治理需要单独设计 report TypedDict / builder 分层，不能在 replay row 小批次里强改。

### `stock_selector_config_registry.py` selector registry metadata 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式 selector registry current/history/adopt 主契约的前提下，收窄 manifest/metadata helper 外壳的动态类型边界。
- 治理内容
  - 新增局部 `JsonDict` 与 `_as_list()`，将 `_read_json_dict()`、`_as_dict()`、`_safe_write_json()`、style-fit shadow metadata helper、selector model matrix metadata helper、selector explanation metadata helper 的输入/返回外壳收敛为 `Mapping[str, object]` / `JsonDict`。
  - 对 model path、feature cols、excluded feature groups/features、matrix/explanation metadata 子节点先显式收窄再读取，避免 `list(object)` / `dict(object)` 继续逃逸。
  - 没有改 registry 文件路径、current/history 保存格式、bootstrap 默认、manifest adopt 规则、targeted adopt 校验、LGBM model path 选择、feature scope 继承、style-fit shadow fallback 或 public API 返回契约。
- 验证结果
  - Docker/app：`mypy zservices/trading/stock_selector_config_registry.py` 通过。
  - Docker/app：`ruff check zservices/trading/stock_selector_config_registry.py tests/unit/zservices/trading/test_stock_selector_config_registry.py tests/unit/zservices/trading/test_stock_selector_auto_promotion_service.py` 通过。
  - Docker/app：相关 targeted `pytest --no-cov` 通过，9 passed。
- 影响面确认
  - 数据源：只处理 registry JSON、manifest JSON、style-fit shadow manifest 和 model pickle feature_cols 读取；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：stock selector config registry 的 metadata helper 与 manifest adopt 外壳。
  - 消费者：scheduler stock selection、LGBM weekly training adopt、stock selector auto promotion、production aligned replay current incumbents snapshot、style-fit shadow readout。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、模型产物内容、registry latest/history/manifest 指针语义或 RL reward/observation/action。
- 当前效果
  - `stock_selector_config_registry.py` 显式 `dict[str, Any]` 当前复查计数：39 -> 11。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1043 -> 1015。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 `get_current()` / `get_history()` / `set_current()` / `adopt_lgbm_ranker_manifest()` / `load_effective_stock_selector_config()` 的 public registry 主契约。
  - 暂停原因：这些接口是正式 selector registry current/history/adopt 消费面，直接服务 scheduler stock selection、auto promotion 与 replay；继续治理需要设计 registry schema TypedDict 或 dataclass 迁移方案，不能在 metadata helper 批次里顺手改。

### `scheduler_training_mixin_trading_plan_offline_eval.py` offline-eval precheck/readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 scheduler 正式任务编排、offline_eval 写盘、fair25d baseline 刷新触发条件或 arbitration weights 刷新语义的前提下，收窄 offline-eval 证据预检查和 facts-only readout 壳层。
- 治理内容
  - 新增局部 `JsonDict`，将 `_dict_or_empty()`、`_try_read_json_dict()`、`_offline_eval_has_required_weight_evidence()`、`_maybe_force_regenerate_for_required_weight_evidence()`、`_research_fair25d_payload_has_effective_evidence()`、`_find_latest_research_current_incumbents_fair25d()` 与 `_build_fair25d_baseline_refresh_plan()` 收敛为 `Mapping[str, object]` / `JsonDict`。
  - 新增 `_int_or_default()` / `_float_or_default()`，把 readout 计数、coverage、现金默认值、summary 统计等 JSON 标量读取从 `Any` 直接转换改成显式收窄。
  - 修复本文件原有 targeted mypy 红灯：`weights_diag.artifacts`、paper feedback paper 子块、raw/import audit 变量复用、paper auto evolution gates 子块。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py` 通过。
  - Docker/app：`pytest --no-cov tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py` 通过，9 passed。
- 影响面确认
  - 数据源：只读取 offline_eval last、research replay runtime/report、facts-only readout report 和内存态 task metadata；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：scheduler training mixin 的 offline-eval precheck/readout helper。
  - 消费者：scheduled trading_plan_offline_eval、trading_plan_fair25d_baseline_refresh、arbitration weights refresh 前置 evidence check，以及相关单测。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_training_mixin_trading_plan_offline_eval.py` 显式 `dict[str, Any]` 当前复查计数：23 -> 11。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1015 -> 1004。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 `_TradingPlanOfflineEvalHost.create_task(metadata)`、`_execute_trading_plan_fair25d_baseline_refresh()` 返回、`_refresh_arbitration_weights_after_offline_eval()` 入参/诊断、`_maybe_backfill_recent_trader_plans_for_offline_eval()` 诊断、`_refresh_fix_jiaqiang_downstream_evidence_after_offline_eval()` summary 等正式 scheduler task metadata/readout surface。
  - 暂停原因：这些接口承载正式调度 task metadata、权重刷新诊断或下游 facts-only evidence refresh 汇总；继续治理需要单独设计 scheduler metadata/readout TypedDict，而不能在 precheck 壳层批次里顺手改。

### `trading_policy_service.py` helper/config/readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TradingPolicy 正式策略公式、信号调整结果、现金/换手/止损/现金部署行为的前提下，收窄顶部 helper、配置读取和只读诊断子块的动态类型边界。
- 治理内容
  - 新增局部 `JsonDict`，将 `_safe_dict()`、`_summarize_int_distribution()`、`_collect_purchase_lots_from_position_detail()`、`_build_carry_forward_age_detail()`、`_try_read_json()`、score picker、默认 policy config、policy config loader 和 risk-level readout 输入/返回收敛为 `Mapping[str, object]` / `JsonDict`。
  - 将 market fact shadow advice v1/v2/v3、structure-intent fullscope loader 与 market breadth loader 收敛为 `Mapping[str, object]` / `JsonDict`，并对 missing_fields、input_facts、multi-index readout 子块先显式收窄再读取。
  - 对 `idle_cash_deployment`、`max_gross_exposure_by_risk`、`reserve_release_extra_gross_exposure_by_risk`、`max_daily_turnover_buy_cap_by_risk` 等嵌套配置先 `_safe_dict()` 再读取，避免靠 `Any` 链式 `.get()`。
  - 没有改 `apply_trading_policy()` 主入口参数、返回主契约、风险等级默认、market fact 诊断条件、现金部署阈值、止损阶梯、信号过滤或现金/仓位计算公式。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_policy_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_policy_service.py tests/zservices/trading/test_trading_policy_service.py tests/unit/zservices/test_trading_policy_cash_deployment.py tests/unit/zservices/test_light_formal_boundary_guard.py tests/unit/zservices/test_raw_intent_preservation.py` 通过。
  - Docker/app：TradingPolicy targeted `pytest --no-cov` 通过，74 passed。
- 影响面确认
  - 数据源：只读取 policy config JSON、market-regime evidence、portfolio/readout 内存态 payload；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：TradingPolicy helper/config/readout 外壳。
  - 消费者：`apply_trading_policy()`、trading plan generation、offline eval、light formal boundary、cash deployment 与 raw intent preservation tests。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、scheduler 消费、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `trading_policy_service.py` 显式 `dict[str, Any]` 当前复查计数：63 -> 32。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：1004 -> 973。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 continuation policy、正式 `derive_policy_params()` / `apply_trading_policy()` 输出、信号列表、仓位/现金部署诊断、carry-forward age details 和最终 adjusted signals。
  - 暂停原因：这些接口承载 TradingPolicy 正式输出契约、信号/仓位/资金诊断和下游交易计划消费；继续治理需要按 TradingPolicy output schema、signal row schema、cash deployment diag schema 分批设计，不能为数字继续替换。

### `scheduler_stock_selection.py` metadata/top-k/readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 stock selection 执行、候选池生成、top-k 业务规则或快照落盘语义的前提下，修复 scheduler stock-selection 外壳的类型红灯，并收窄 metadata/top-k/readout 边界。
- 治理内容
  - 新增局部 `JsonDict`、`_safe_int()`、`_safe_list()`，将 `_dict_or_empty()`、`_normalize_trader_types()`、`_normalize_max_candidates_by_trader()`、`_compute_requested_top_k_by_trader()`、`_adjust_max_candidates_by_trader_for_top_k()` 收敛为 `Mapping[str, object]` / `JsonDict`。
  - local-history classifier 诊断结果先 `_dict_or_empty()` 再读取 `excluded_symbols`，修复 baseline mypy 中 TypedDict 与 `dict[str, Any] | None` 混用导致的 8 个红灯。
  - `StyleFitShadowRefreshSummary` 补齐 scheduler 真实写入的 `trigger_reason` 与 `selector_version_id` 字段，修复 style-fit refresh summary TypedDict 2 个红灯。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_stock_selection.py zservices/preflight/style_fit_shadow_report_service.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_stock_selection.py zservices/preflight/style_fit_shadow_report_service.py tests/zservices/jobs/test_scheduler_helpers.py tests/unit/zservices/jobs/test_scheduler_stock_selection_style_fit_refresh.py` 通过。
  - Docker/app：scheduler helper/style-fit targeted `pytest --no-cov` 通过，40 passed。
- 影响面确认
  - 数据源：只处理 task metadata、candidate-generation config readout、local history classifier diag、style-fit refresh summary 内存态 payload；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：scheduler stock selection 的 metadata/top-k/readout helper，以及 style-fit refresh summary TypedDict 契约。
  - 消费者：scheduled stock_selection、candidate generation limit guardrail、stock selection snapshot persist、style-fit shadow refresh、相关 scheduler helper/style-fit 测试。
  - 不改变候选池生成、selector run、top-k 选择、short-history 过滤业务语义、快照路径、订单、仓位、资金、scheduler 正式任务消费、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_stock_selection.py` 显式 `dict[str, Any]` 当前复查计数：37 -> 24。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：973 -> 960。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 selector/candidate generation Protocol 兼容面、candidate outputs、stock selection by-trader payload、snapshot persist 主输出、正式 scheduler metadata 和 partial/canonical snapshot v2 兼容转换。
  - 暂停原因：这些接口承载正式 stock selection 快照 schema、候选生成结果和 scheduler 消费契约；继续治理需要按 snapshot schema / candidate result schema 单独设计，不能在 metadata helper 批次里继续替换。

### `scheduler_trader_plan_export.py` gate/readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 trader plan export 的 plan file 收集、订单汇总、正式导出、accounting health gate 或 tradability snapshot gate 行为的前提下，修复 export 外壳类型红灯并收窄 gate/readout helper。
- 治理内容
  - 将 `JsonDict` / `JsonList` 从 `dict[str, Any]` / `list[Any]` 改为 `dict[str, object]` / `list[object]`。
  - 将 `_resolve_gate_version_id()`、`_summarize_trade_executability_snapshot_gate_report()`、`_resolve_prefer_governed_output()`、`_resolve_accounting_health_gate_enabled()`、`_summarize_accounting_health_report()`、`_run_accounting_health_gate()`、distribution T usage boundary 相关 metadata helper 收敛为 `Mapping[str, object]` / `JsonDict`。
  - 对 tradability gate summary、accounting health failures/warnings、held-action formal candidate evidence totals、local market data preflight hint 条件使用 `_list_or_empty()` / `_safe_int()` 显式收窄。
  - `HeldActionScoreRefreshSummary` 补齐 scheduler 真实写入的 `trigger_reason`、`plan_files`、`reports_root` 字段。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py zservices/preflight/held_action_score_report_service.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py zservices/preflight/held_action_score_report_service.py tests/unit/zservices/test_scheduler_trader_plan_export_defaults.py tests/zservices/jobs/test_tradability_snapshot_gate_config.py tests/unit/zservices/test_scheduler_trader_plan_export_distribution_adjustment.py tests/unit/zservices/test_scheduler_trader_plan_export_account_snapshot_priority.py` 通过。
  - Docker/app：trader-plan-export targeted `pytest --no-cov` 通过，17 passed。
- 影响面确认
  - 数据源：只处理 task metadata、raw snapshot coverage audit readout、accounting health report、held-action refresh summary 和 distribution T pre-review JSON readout；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：scheduler trader plan export 的 gate/readout helper 与 held-action score refresh summary TypedDict。
  - 消费者：trader_plan_export scheduler task、tradability snapshot gate、accounting health gate、distribution T adjustment tests、account snapshot priority tests。
  - 不改变 plan file 收集、订单汇总、正式计划导出、accounting health fail-fast 条件、tradability gate 判定、distribution T signoff 语义、订单、仓位、资金、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_trader_plan_export.py` 显式 `dict[str, Any]` 当前复查计数：45 -> 29。
  - `zservices` 全体显式 `dict[str, Any]` 命中行数当前复查：960 -> 944。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 plan inputs payload、distribution adjustment runtime payload、candidate pool、plan file/order rows、summary snapshot、正式 export metadata 和 order grouping 结果。
  - 暂停原因：这些接口承载正式 trader plan export 主输出、订单聚合和计划读回契约；继续治理需要按 plan summary schema / order row schema / distribution adjustment payload 分批设计，不能在 gate/readout 批次里继续替换。

### `trading_plan_generation_service_team_signals.py` readout/context 类型边界续治专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 Team Signals 正式融合、arbitration weights、owner/supporting trader 分配、sell/reduce/keep/buy 路由、seat ownership 语义、订单、仓位、资金、scheduler 消费、训练 reward/observation/action 或模型 latest/manifest 的前提下，继续收窄只读 readout/context 外壳。
- 治理内容
  - 将 raw strength stats、rank-based score helper、team learned-fields summary、offline-eval verify readout、C2 gate snapshot/readout、bucket/action-space/optimization context、D1-V2 gate context、team offline/phase25 verify summary、seat ownership summary 与 trader RL serving summary 的输入/返回边界从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict`。
  - 用既有 `_safe_float()`、`_int_or_zero()`、`_dict_or_empty()` 先收窄 JSON 动态值，再参与 float/int/dict 转换，修复本批 mypy 暴露的 `object -> float` 与 `dict(object)` 红灯。
  - 没有新增顶层业务 helper，没有改变 Team Signals boundary allowlist，也没有改主融合函数的正式输入输出契约。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py tests/unit/zservices/trading/test_trading_plan_generation_team_signals_boundary.py tests/zservices/trading/test_trading_plan_generation_service_team_default.py tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py` 通过。
  - Docker/app：Team Signals boundary / team default / RL serving switch targeted `pytest --no-cov` 通过，22 passed。
- 当前效果
  - `trading_plan_generation_service_team_signals.py` 显式 `dict[str, Any]` 当前复查计数：38 -> 13。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：944 -> 919。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 `_build_team_signals_from_trader_models()` 的正式输入/输出、`history_cache`、`per_trader_signals`、sell/reduce/keep meta 行、allocation diagnostics 和最终 signal rows。
  - 暂停原因：这些区域直接承载正式 Team Signals 主融合与计划信号输出；继续治理需要单独设计 signal row / diagnostics schema，不能在 readout/context 批次里为数字继续替换。

### `scheduler_training_mixin_rl_training.py` schedule/readout JSON 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL 训练任务执行、repeat/continue 编排、periodic scratch challenger 触发条件、模型产物或 scheduler 正式消费语义的前提下，收窄 training schedule runner 的 schedule/readout JSON 外壳。
- 治理内容
  - 新增局部 `JsonDict`、`_as_dict()`、`_int_or_zero()`，将 schedule date 解析、JSON 读盘、periodic scratch due readout、report/batch payload 外壳从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict`。
  - repeat 记录的 seed/stride/repeat index/total 读取改为显式整数收窄，避免 JSON 动态值直接进入 `int(...)`。
  - 同步修正旧测试口径：当前默认配置已停止自动 RL cron，`weekly_env_training_workflow` 只串行 market env -> sector env，不再隐含创建 `TRAINING_SCHEDULE_RUNNER` pending task。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py` 通过。
  - Docker/app：`pytest --no-cov tests/unit/test_scheduler_training_schedule_runner.py` 通过，5 passed。
  - 初次扩展验证曾暴露 `tests/unit/test_scheduler_training_schedule_tasks.py::test_create_weekly_env_training_workflow_is_serialized` 的旧断言：它仍期待 workflow 里自动创建 `TRAINING_SCHEDULE_RUNNER`；已按当前正式口径修正测试，不改生产 DAG。
- 影响面确认
  - 数据源：只读取 schedule JSON、runner stdout JSON、scratch challenger report/batch JSON 和 task metadata 内存态 payload；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：scheduler training mixin 的 RL training runner / periodic scratch challenger readout helper。
  - 消费者：`TRAINING_SCHEDULE_RUNNER` task handler、periodic scratch challenger task、training schedule runner 单测、weekly env workflow 序列化测试。
  - 不改变 RL_TRAINING 创建条件、repeat plan、continue override、scratch challenger cadence、订单、仓位、资金、训练 reward/observation/action、模型 registry/latest/history/manifest 或正式 scheduler 消费语义。
- 当前效果
  - `scheduler_training_mixin_rl_training.py` 显式 `dict[str, Any]` 当前复查计数：12 -> 7。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：919 -> 914。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 repeat/continue runtime 输出、candidate report 聚合、primary/failed repeat record 与 `continue_overrides`。
  - 暂停原因：这些边界贴近 RL 训练 repeat 选择、continue 候选读取和调度编排结果，应按 repeat/continue 输出契约单独设计，不能在 schedule/readout 壳层批次里继续替换。

### `production_aligned_replay_service.py` historical account/rebuild summary 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 production-aligned replay 的账户快照读取、历史 account_config 字段、回放生成、报告写盘或研究通道隔离语义的前提下，收窄历史账户配置与 rebuild summary JSON 外壳。
- 治理内容
  - 将 `build_historical_account_config_for_replay_day()` 返回、positions 容器、account_config 容器从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `_rebuild_all_plans_with_current_incumbents()` 的 runtime state 入参收敛为 `MutableMapping[str, object]`，返回 summary 与 `error_samples` 收敛为 `JsonDict` / `JsonRows`。
  - 没有改变 `cash`、`available_cash`、`total_value`、`positions`、`risk_inputs`、`seat_ledger`、`seat_ownership_summary` 字段，也没有改变缺失账户快照时的跳过逻辑。
- 验证结果
  - Docker/app：`mypy zservices/trading/production_aligned_replay_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/production_aligned_replay_service.py tests/unit/zservices/test_production_aligned_replay_service.py tests/unit/zservices/production_aligned_replay_service_tail_tests.py tests/unit/zservices/test_team_gate_long_window_compare_service.py` 通过。
  - Docker/app：production-aligned replay / TeamGate targeted `pytest --no-cov` 通过，52 passed。
- 影响面确认
  - 数据源：只读取既有 account snapshot history、seat ledger history、stock-selection snapshot 与 replay 内存态 runtime state；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：production-aligned replay 的历史账户配置 helper 与 rebuild-all summary helper。
  - 消费者：production-aligned replay research/formal-current 对照、TeamGate long-window compare、相关 replay 单测。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、scheduler 消费、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `production_aligned_replay_service.py` 显式 `dict[str, Any]` 当前复查计数：13 -> 7。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：914 -> 908。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 public `run_production_aligned_replay()` / `generate_production_aligned_replay_report()` 输出、current incumbents snapshot、runtime_state 主报告、backfill summary 与 replay items。
  - 暂停原因：这些接口是 production-aligned replay 的主报告 schema 或跨模块公开入口，继续治理需要按 report schema / runtime state schema 单独设计，不能在 historical account helper 批次里继续替换。

### `rl_training_runtime_env.py` vector-env runtime config 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL 训练环境创建、动作归一化、reward 参数、vector env 启停判断或模型产物的前提下，收窄 vector-env runtime config 的 JSON-like 外壳边界。
- 治理内容
  - 新增局部 `JsonDict`，将 `_resolve_vector_env_runtime_config()` 的 `meta` 入参从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`，返回与内部 `cfg` 容器收敛为 `JsonDict`。
  - 保留原字段：`enabled_requested`、`enabled_effective`、`backend_requested`、`backend_effective`、`num_envs_requested`、`num_envs_effective`、`mode`、`fallback_reason`、`compatibility_status`。
  - 没有改 `_build_training_env_kwargs()`、`_build_training_env_factory_config()`、`_build_learning_env()`、action normalization、reward mode normalization 或 env class 本体。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_env.py zservices/training/rl_training_runtime.py zservices/training/rl_training_runtime_training_flow_helpers.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_env.py zservices/training/rl_training_runtime.py zservices/training/rl_training_runtime_training_flow_helpers.py tests/zservices/training/test_rl_training_runtime_env.py tests/zservices/training/test_rl_training_runtime.py` 通过。
  - Docker/app：RL training env/runtime targeted `pytest --no-cov` 通过，128 passed。
- 影响面确认
  - 数据源：只使用训练 runtime 内存态 `meta` 中的 vector-env 配置字段；本批不读写 runtime_data，不迁移、不删除、不重算模型产物。
  - 生产者：RL training runtime 的 vector-env runtime config helper。
  - 消费者：`rl_training_runtime.py`、run context helper、training flow helper、RL training env/runtime tests。
  - 不改变训练 reward、observation、action、env 创建行为、模型产物、registry/latest/history/manifest、scheduler 消费或正式交易链路。
- 当前效果
  - `rl_training_runtime_env.py` 显式 `dict[str, Any]` 当前复查计数：22 -> 19。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：908 -> 905。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 training env kwargs、factory config、learning env factory callable、risk params、fundamental/reward shaping config 与 `symbol_to_df`。
  - 暂停原因：这些边界直接进入 env 构造、risk/reward 参数、feature 数据帧和 vector env factory callable；继续治理需要单独设计 env kwargs / factory config 契约，不能在 vector-env readout 批次里为数字继续替换。

### `task_request_inbox.py` request/receipt JSON 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变跨进程 task request SSOT、scheduler 唯一执行者、正式 `create_task(metadata=...)` 消费契约或任何任务业务规则的前提下，收窄请求/回执 JSON 外壳和请求 payload 标量读取边界。
- 治理内容
  - 将 `submit_task_request()` 返回、`try_read_task_request_receipt()` 返回、`payload` 读取、`resolved` 与 data-download conflict rows 从显式 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为 `JsonDict` / `JsonRows`。
  - 新增 `_int_or_default()`、`_float_or_default()`、`_int_or_none()`，只替换原本从 request payload 读取数值后写入 task metadata 的位置；缺失/空值继续使用原默认值，非法类型/非法数值仍按原语义抛错或跳过可选字段。
  - 没有改变 request type、payload hash、dedupe、not_before、active data-download conflict、receipt 字段、文件路径、任务类型或各正式 task metadata builder 的字段名。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/task_request_inbox.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/task_request_inbox.py tests/unit/zservices/test_task_request_inbox.py tests/tools/test_submit_offline_compare_request_common.py tests/unit/zservices/test_training_jobs_direct_consumer_guard.py` 通过。
  - Docker/app：task request inbox targeted `pytest --no-cov` 通过，27 passed。
- 影响面确认
  - 数据源：只读/写 `runtime_data/task_requests/{inbox,receipts,processed,failed}` 请求事实和回执事实；本批不执行任务、不下载数据、不写正式计划、不改 runtime_data 业务产物。
  - 生产者：UI/app 容器与工具脚本提交 task request 的 facts-only 入口。
  - 消费者：scheduler 容器的 `process_task_request_inbox()`、UI 回执读取、offline compare request tools、相关单测。
  - 不改变订单、仓位、资金、正式 scheduler 消费、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `task_request_inbox.py` 显式 `dict[str, Any]` 当前复查计数：21 -> 15。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：905 -> 899。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 `_TaskRequestScheduler.create_task(metadata)` Protocol、`process_task_request_inbox()` summary 返回、各 request type 的正式 task metadata builder。
  - 暂停原因：这些接口是 scheduler 正式任务创建和 request summary 主契约；继续治理需要单独设计 scheduler request/metadata TypedDict，不应在 request/receipt JSON 外壳批次里顺手替换。

### `task_request_inbox.py` request summary / metadata builder 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变跨进程 task request SSOT、scheduler 唯一执行者、任务类型、优先级、metadata 字段或 receipt 写盘语义的前提下，继续收窄 request summary 和各 request type 局部 metadata builder 的 JSON-like 外壳。
- 治理内容
  - 将 `process_task_request_inbox()` 返回从显式 `dict[str, Any]` 收敛为已有 `JsonDict`。
  - 将 data-download / daily workflow / trader plan export / offline compare / account reset 等分支的局部 metadata 容器从显式 `dict[str, Any]` 收敛为 `JsonDict`，将 active conflict rows 收敛为 `JsonRows`。
  - 保留 `_TaskRequestScheduler.create_task(metadata: dict[str, Any], **kwargs: Any)` Protocol；这是对现有 scheduler / fake scheduler 的正式适配面，不能在轻量批次里改成第二套任务契约。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/task_request_inbox.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/task_request_inbox.py tests/unit/zservices/test_task_request_inbox.py` 通过。
  - Docker/app：task request inbox targeted `pytest --no-cov` 通过，24 passed。
- 影响面确认
  - 数据源：仍只读/写 `runtime_data/task_requests/{inbox,receipts,processed,failed}` 请求事实和回执事实；本批不执行任务、不下载数据、不写正式计划、不改 runtime_data 业务产物。
  - 生产者：`process_task_request_inbox()` 的 request summary 与各 request type 的 scheduler metadata builder。
  - 消费者：scheduler 容器 task 创建、UI 回执读取、request inbox 单测和工具脚本。
  - 不改变订单、仓位、资金、正式 scheduler 消费、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `task_request_inbox.py` 显式 `dict[str, Any]` 当前复查计数：15 -> 1。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：788 -> 774。
- 未治理项及原因
  - 本文件唯一剩余动态 dict 是 `_TaskRequestScheduler.create_task(metadata: dict[str, Any] | None = None, **kwargs: Any)`。
  - 暂停原因：这是 scheduler 正式任务创建适配 Protocol；继续治理需要统一 `DataUpdateScheduler.create_task()`、测试 fake scheduler 和 request metadata TypedDict，不应在 request summary / metadata builder 小批次里顺手改。

### `scheduler_training_mixin_trading_plan_offline_eval.py` offline-eval readout/refresh 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TradingPlan offline eval 调度、fair25d baseline refresh、arbitration weights refresh、weekly facts-only 下游证据刷新或正式 `create_task(metadata=...)` 消费契约的前提下，继续收窄 scheduler offline-eval 壳层的动态 JSON/readout 边界。
- 治理内容
  - 将 `_execute_trading_plan_fair25d_baseline_refresh()`、`_refresh_arbitration_weights_after_offline_eval()`、`_maybe_backfill_recent_trader_plans_for_offline_eval()`、`_refresh_fix_jiaqiang_downstream_evidence_after_offline_eval()` 的返回/输入外壳从显式 `dict[str, Any]` 收敛为 `JsonDict` / `Mapping[str, object]`。
  - 为 downstream evidence refresh 的 `items` 增加局部明确 `JsonDict` 承接，避免通过 `summary["items"]` 继续传播动态 `Any`。
  - 没有改变 offline_eval 是否生成、跳过原因、窗口选择、研究账户快照、arbitration weights 刷新、weekly evidence progress、review case pack follow-up 或任何 task metadata 字段名。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py` 通过。
  - Docker/app：scheduler offline-eval targeted `pytest --no-cov` 通过，18 passed。
- 影响面确认
  - 数据源：仍只读/写既有 `runtime_data/trading_plan_offline_eval_last.json`、offline_eval history、weekly facts-only evidence last 文件和 scheduler task metadata；本批不下载、不重算、不迁移历史数据。
  - 生产者：scheduler offline-eval mixin 的 precheck/readout/refresh helper。
  - 消费者：scheduler training mixin、weekly evidence progress、arbitration weights refresh、review case pack follow-up、相关 unit tests。
  - 不改变订单、仓位、资金、正式 trading plan artifacts、scheduler task 创建契约、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_training_mixin_trading_plan_offline_eval.py` 显式 `dict[str, Any]` 当前复查计数：11 -> 1。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：899 -> 889。
- 未治理项及原因
  - 唯一剩余 `dict[str, Any]` 是 `_TradingPlanOfflineEvalHost.create_task(metadata)` Protocol。
  - 暂停原因：这是 scheduler 正式任务创建 metadata 消费面；继续治理需要统一设计 scheduler task metadata 契约，不能在 offline-eval readout/refresh 外壳批次里单点替换。

### `scheduler_selection_mixin.py` signal export / selection snapshot 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 stock selection snapshot 双写、signal CSV 导出、per-trader signal artifacts、TradeGate post-signal preview 或 downstream task metadata 读取语义的前提下，清理 scheduler selection mixin 内部固定 JSON payload 的动态类型逃逸。
- 治理内容
  - 将 `_persist_stock_selection_snapshot()` / `persist_stock_selection_snapshot()` 的 `payload` 入参从可变 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 将 `_signals_df_from_plan()` 入参收敛为 `Mapping[str, object]`，对齐 `signal_generation_service.export_signals_dataframe_from_trading_plan()` 现有契约。
  - 将 `signal_by_trader`、`per_meta`、`meta`、`signals_summary` 收敛为本文件局部 `JsonDict`，并用 `_as_dict()` 明确处理可选 governance 子块。
  - 没有改变输出路径、CSV 字段、history 写盘、TradeGate preview payload 字段、scheduler metadata 字段或 fail-fast 条件。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py tests/zservices/jobs/test_scheduler_helpers.py tests/zservices/jobs/test_scheduler_signal_export.py tests/unit/zservices/jobs/test_scheduler_stock_selection_style_fit_refresh.py` 通过。
  - Docker/app：scheduler selection/signal export targeted `pytest --no-cov` 通过，44 passed。
- 影响面确认
  - 数据源：仍只读既有 trader plan JSON，写既有 signal CSV/history、stock selection snapshot/history 和 TradeGate post-signal preview；本批不下载、不生成交易计划、不改正式计划 artifacts。
  - 生产者：scheduler selection mixin 的 stock-selection snapshot 持久化与 signal generation metadata/readout。
  - 消费者：scheduler helper、signal export tests、stock-selection style-fit refresh、UI/审计读取的 signal artifacts。
  - 不改变订单、仓位、资金、正式 trading plan 生成、scheduler task 创建契约、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_selection_mixin.py` 显式 `dict[str, Any]` 当前复查计数：7 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：889 -> 882。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。后续不建议在本文件继续为数字治理；下一批应回到全局 no-write，优先挑选低风险 readout/helper 边界。

### `scheduler_training_mixin_rl_training.py` RL repeat scheduler metadata 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL 训练 runtime、reward、observation、action、模型产物、registry/latest/history/manifest 或 training schedule 实际执行语义的前提下，清理 scheduler 侧 repeat 训练 metadata/readout 的动态类型逃逸。
- 治理内容
  - 新增局部 `JsonRows`，将 `schedule_cfg`、`extra_meta`、`repeat_results`、`best_repeat_candidate_reports`、`primary_result`、`failed_repeat`、`continue_overrides`、`repeat_record` 从显式 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为 `JsonDict` / `JsonRows`。
  - 扩展 `_int_or_zero(value, default=0)`，保留旧默认语义：`seed` 缺失仍默认 42，失败信息里的 `repeat_total` 缺失仍默认 `len(repeat_plan)`。
  - 没有改变 `_build_training_repeat_plan()`、`run_scheduled_trader_rl_training_job()`、repeat selection、continue override、search signature、失败降级或 skip alert 语义。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py tests/unit/zservices/test_scheduler_rl_training_repeat.py tests/unit/test_rl_training_runtime_schedule.py` 通过。
  - Docker/app：RL repeat scheduler targeted `pytest --no-cov` 通过，11 passed。
- 影响面确认
  - 数据源：只读 `config/training_schedule.json` 和训练 runtime 返回的内存结果；本批不读写模型产物、不改训练产物路径、不改 latest/history/manifest。
  - 生产者：scheduler training mixin 的 RL repeat 任务 metadata/readout。
  - 消费者：scheduler task metadata、RL repeat summary/reuse diagnostics、相关 repeat contract tests。
  - 不改变订单、仓位、资金、正式交易计划、scheduler task 创建契约、RL reward/observation/action 或模型生命周期。
- 当前效果
  - `scheduler_training_mixin_rl_training.py` 显式 `dict[str, Any]` 当前复查计数：7 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：882 -> 875。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。后续不建议继续在本文件扩散治理；RL runtime 主链仍有大量动态边界，必须按训练产物、reward/observation/action、promotion 或 serving 专项单独设计。

### `trading_plan_generation_service_generate_plan_inputs.py` plan-input helper 返回边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式 `generate_trading_plan_for_date` 主编排、订单构建、仓位、资金、risk hard limits 或 plan artifact 字段的前提下，收窄 plan-input helper 文件内部已稳定的返回类型外壳。
- 治理内容
  - 将 `with_plan_input_seat_state_snapshot()`、`without_held_add_experiment_flag_for_trader()`、`_build_generation_payload_for_target()`、`_prepare_payload_snapshot_context()`、`_build_local_market_data_preflight_team_diagnostics()`、`_extract_plan_input_seat_state_snapshot()`、`_build_order_builder_seat_state_snapshot()`、`_build_default_order_builder_plan_inputs_with_live_team_budget()`、`_maybe_preseed_plan_inputs_with_preview_seat_state_snapshot()` 的返回标注从显式 `dict[str, Any]` 收敛为 `JsonDict` / `JsonDict | None`。
  - 没有改变 seat_state_snapshot、portfolio_context、local market preflight、auto exclusions、live team budget 或 held-add flag 的字段生成逻辑。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py tests/unit/zservices/test_trading_plan_generate_plan_inputs.py` 通过。
  - Docker/app：plan-input helper targeted `pytest --no-cov` 通过，76 passed。
- 影响面确认
  - 数据源：仍只读既有 plan_inputs payload、account_config、diagnostics、stock selection snapshot 和 team budget/account exposure helper 返回；本批不写正式 plan、不改订单、不改资金/仓位。
  - 生产者：plan-input helper 文件内部的 JSON-like helper 返回。
  - 消费者：`trading_plan_generation_service_generate.py` 主编排和相关 helper tests。
  - 不改变正式交易计划生成语义、scheduler、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `trading_plan_generation_service_generate_plan_inputs.py` 显式 `dict[str, Any]` 当前复查计数：9 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：875 -> 866。
- 未治理项及原因
  - 将 `trading_plan_generation_service_generate.py` 一并纳入 mypy 会暴露大量正式 plan 主编排动态类型问题，涉及 `cfg_effective`、`portfolio_snapshot`、`orders`、`shares_by_symbol`、`plan_inputs_effective`、held-add experiment plan 与 governed plan 等正式生成主链变量。
  - 暂停原因：这已经是正式交易计划生成主链类型契约专项，不应在 plan-input helper 返回标注批次里顺手治理；后续若推进，必须单独做正式 plan generation 主编排 no-write、消费者/回滚/验收设计。

### `scheduler_trader_plan_export.py` plan-input / summary readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TraderPlan 生成、正式计划文件路径、订单内容、account snapshot 优先级、TradeGate 预执行事实或调度语义的前提下，收窄 scheduler trader plan export 壳层的 plan_inputs 与 summary/readout 动态类型边界。
- 治理内容
  - 新增 `JsonRows` / `_json_rows()` / `_safe_float()`，将 JSON 计划文件中的 orders 读取先收窄后汇总。
  - 将 `_load_default_plan_inputs_payload()`、`_build_plan_inputs_for_trader()`、`_build_plan_inputs_default()` 返回从显式 `dict[str, Any]` 收敛为 `JsonDict` / `JsonDict | None`。
  - 将 `_resolve_trader_type_label()`、`_load_orders_from_plan_files()`、`_aggregate_orders()`、`_write_summary_csv()`、`_extract_signal_governance_from_completed_tasks()`、`_build_trade_gate_pre_execution_paths()`、`_build_plan_summary_for_gate()`、`_persist_trader_plan_summary_snapshot()` 的读写外壳收窄为 `Mapping` / `JsonDict` / `JsonRows` / `Path`。
  - 没有改变 `generate_trading_plan_for_date()` 调用、`plan_generation.mode`、candidate_pool 字段、stock_selection_snapshot_paths、governance cap、订单聚合口径或 TradeGate pre-execution 写盘路径。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py tests/zservices/jobs/test_scheduler_helpers.py tests/unit/zservices/test_scheduler_trader_plan_export_plan_inputs.py tests/unit/zservices/test_scheduler_trader_plan_export_snapshot_priority.py tests/unit/zservices/test_scheduler_trader_plan_export_account_snapshot_priority.py` 通过。
  - Docker/app：scheduler trader plan export targeted `pytest --no-cov` 通过，38 passed。
- 影响面确认
  - 数据源：仍只读 completed_tasks metadata、已落盘 trader plan JSON、stock-selection snapshot paths；仍写原有 summary CSV、trader_plan_summary snapshot 和 TradeGate pre-execution facts。
  - 生产者：scheduler trader plan export 壳层 helper。
  - 消费者：daily workflow trader plan export、scheduler helper tests、plan_inputs tests、snapshot/account snapshot priority tests。
  - 不改变订单、仓位、资金、正式交易计划生成主逻辑、scheduler task 创建契约、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_trader_plan_export.py` 显式 `dict[str, Any]` 当前复查计数：29 -> 6。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：866 -> 843。
- 未治理项及原因
  - 本文件剩余 6 处集中在 `_GenerateTradingPlanForDateFn.plan_inputs`、pre-review/refresh metadata、`_collect_plan_files()` 的 `governance_by_trader` 入参、`execute_trader_plan_export()` 的 `generation_cfg` / `governance_by_trader` 调用态变量。
  - 暂停原因：这些位置直接贴近正式 `generate_trading_plan_for_date()` 调用契约、distribution T track pre-review 和计划生成任务 metadata；继续治理应作为 trader plan export 正式调用契约专项单独设计，不在本批 summary/readout 壳层里继续替换。

### `scheduler_trader_plan_export.py` pre-review / generation config 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TraderPlan 导出、正式计划生成 callable、distribution T formal-active signoff、计划文件路径、订单内容或 scheduler 任务语义的前提下，继续收窄剩余 pre-review / refresh metadata / generation config 外壳。
- 治理内容
  - 将 distribution T formal pre-review JSON 读取容器从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 distribution T refresh metadata 从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `_collect_plan_files()` 的 `governance_by_trader` 入参收敛为只读 `Mapping[str, Mapping[str, object]]`，对齐其下游 plan input builder 的既有契约。
  - 将 `execute_trader_plan_export()` 内的 `generation_cfg` 和 `governance_by_trader` 调用态变量收敛为 `JsonDict` / `dict[str, JsonDict]`。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py tests/zservices/jobs/test_scheduler_helpers.py tests/unit/zservices/test_scheduler_trader_plan_export_distribution_adjustment.py tests/unit/zservices/test_scheduler_trader_plan_export_plan_inputs.py tests/unit/zservices/test_scheduler_trader_plan_export_snapshot_priority.py` 通过。
  - Docker/app：scheduler trader plan export targeted `pytest --no-cov` 通过，38 passed。
- 影响面确认
  - 数据源：仍只读 task metadata、distribution T formal pre-review last JSON、completed task metadata 和已落盘计划文件；仍写既有 refresh metadata、summary CSV 和 plan summary snapshot。
  - 生产者：scheduler trader plan export 壳层 helper 和 execute 调用态配置。
  - 消费者：daily workflow trader plan export、distribution T adjustment tests、plan input tests、snapshot priority tests、scheduler helper tests。
  - 不改变订单、仓位、资金、正式交易计划生成主逻辑、scheduler task 创建契约、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_trader_plan_export.py` 显式 `dict[str, Any]` 当前复查计数：6 -> 1。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：774 -> 769。
- 未治理项及原因
  - 本文件唯一剩余动态 dict 是 `_GenerateTradingPlanForDateFn.plan_inputs: dict[str, Any] | None`。
  - 暂停原因：这是正式 `generate_trading_plan_for_date()` callable 适配协议；继续治理需要同步正式计划生成入口契约和消费者，不应在 scheduler 壳层批次里顺手改。
  - 2026-07-08 no-write/试探验证：将该 Protocol 局部改成 `Mapping[str, object] | None` 会导致正式 `generate_trading_plan_for_date(plan_inputs: dict[str, Any] | None)` 不再满足注入协议，并同时暴露本文件多处历史 JSON `object` 读取的 mypy 红灯；已撤回试探改动。后续若治理，应作为 `PlanInputs` 正式契约专项，先统一 thin wrapper、生成实现、scheduler 注入 fake 与单测契约。

### `scheduler_stock_selection.py` stock-selection snapshot/readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式选股、candidate generation、`stock_selection_by_trader` 快照字段、latest/history 写盘策略、TradeGate 调用或 style-fit/structure-intent 刷新语义的前提下，收窄 scheduler stock-selection 壳层的 JSON/readout 动态类型边界。
- 治理内容
  - 新增局部 `JsonRows`，复用 `JsonDict`，将 score-return blend summary、latest policy、local market data date diagnostics、CandidateGenerationOutputs result/challenger_result、`_run_selection_for_traders()` 返回、`_persist_stock_selection_snapshots()` 入参与 `_normalize_by_trader_v2()` 输出从显式 `dict[str, Any]` 收敛为 `JsonDict` / `Mapping[str, object]`。
  - 将 score-return blend 的 `summary["by_trader"]` 动态索引拆成明确 `summary_by_trader` 容器，避免 `Any` 从 summary 外壳继续扩散。
  - 对 `primary` 与 TradeGate 的 `selected_symbols` 读取补充 `_safe_int()` / `_safe_list()` / `_dict_or_empty()` 收窄，保持原字段与默认语义。
  - 没有改变 `selected_symbols`、`scores`、`diagnostics`、`execution_history_gate`、score-return blend fail-fast、canonical latest 判断、partial snapshot suffix、shadow snapshot 或 refresh metadata 字段。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_stock_selection.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_stock_selection.py tests/unit/zservices/jobs/test_scheduler_stock_selection_style_fit_refresh.py tests/zservices/jobs/test_scheduler_helpers.py tests/unit/zservices/jobs/test_scheduler_stock_selection_short_history_fill.py` 通过。
  - Docker/app：scheduler stock-selection targeted `pytest --no-cov` 通过，41 passed。
- 影响面确认
  - 数据源：仍只读既有 task metadata、本地 stock daily/daily_basic SSOT、candidate generation registry/config 与 selector report；仍写原有 stock-selection status、history/latest、shadow history 和 refresh metadata。
  - 生产者：scheduler stock-selection 执行壳层、score-return blend helper、candidate generation helper、snapshot persist helper。
  - 消费者：daily workflow stock selection、TradeGate facts、style-fit/structure-intent refresh、scheduler helper tests、short-history fill tests、stock-selection style-fit refresh tests。
  - 不改变订单、仓位、资金、正式交易计划生成、candidate/latest/history 文件名与字段、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `scheduler_stock_selection.py` 显式 `dict[str, Any]` 当前复查计数：24 -> 6。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：843 -> 826。
- 未治理项及原因
  - 本文件剩余 6 处集中在 `_SelectorLike.get_performance_report()`、candidate generation callable/config loader、stock selection request builder 的 `market_context` / `symbol_config`，以及 candidate generation result/config `to_dict()` Protocol。
  - 暂停原因：这些是 selector、candidate generation config registry、request builder 与外部 result object 的公开适配协议面；继续治理需要统一设计 candidate generation / selector Protocol 契约，不能在 stock-selection snapshot/readout 壳层批次里为数字继续替换。

### `production_aligned_replay_service.py` runtime/report 入口外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 production-aligned replay 的 replay mode、plan root、resume、offline eval、正式计划重建、research channel 隔离或 runtime/last/history 产物语义的前提下，补齐运行态与公开入口返回的 JSON-like 类型边界。
- 治理内容
  - 将 `run_production_aligned_replay()`、`generate_production_aligned_replay_report()` 返回从显式 `dict[str, Any]` 收敛为本文件既有 `JsonDict`。
  - 将 `current_incumbents_snapshot`、`runtime_state`、`backfill_summary`、`replay_items` 从显式 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为 `JsonDict` / `JsonRows`。
  - 没有改变 request fingerprint、runtime status、resume items、offline_eval replay items、backfill summary、report artifacts 或任何写盘路径。
- 验证结果
  - Docker/app：`mypy zservices/trading/production_aligned_replay_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/production_aligned_replay_service.py tests/unit/zservices/test_production_aligned_replay_service.py tests/unit/zservices/production_aligned_replay_service_tail_tests.py tests/tools/test_run_production_aligned_replay.py` 通过。
  - Docker/app：production-aligned replay targeted `pytest --no-cov` 通过，32 passed。
- 影响面确认
  - 数据源：仍只读/写既有 production-aligned replay runtime、last/history、generated plans、stock selection snapshots、account snapshots、offline eval reports；本批不重算、不迁移、不删除历史产物。
  - 生产者：production-aligned replay 服务入口与运行态/report 外壳。
  - 消费者：CLI 工具、UI/工具读取 replay last/history、resume 逻辑、production aligned replay 单测与 tail tests。
  - 不改变订单、仓位、资金、正式交易计划生成语义、scheduler、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `production_aligned_replay_service.py` 显式 `dict[str, Any]` 当前复查计数：7 -> 1。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：826 -> 820。
- 未治理项及原因
  - 本文件唯一剩余 `dict[str, Any]` 是 `run_production_aligned_replay()` 内部公开主报告 `out` schema。
  - 暂停原因：`out` 同时承载 request/artifacts/results/runtime/report 主 schema，继续治理需要先设计 production-aligned replay report TypedDict 或分层 report builder；不应在 runtime/report 入口外壳小批次里强拆。

### `trading_plan_generation_service_arbitration_weights.py` arbitration weights JSON helper 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 Team Gate arbitration weights 的权重计算、evidence gate、equal-weight fallback、SSOT last/history 写盘或正式计划消费语义的前提下，收窄 JSON helper / config proxy 这类边缘接口边界。
- 治理内容
  - 新增局部 `JsonDict`，将 `_dict_or_empty()`、`_safe_read_json_dict()`、`_load_last_weights()`、`_find_research_current_incumbents_fair25d_report()` 等 JSON helper 返回从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `_source_meta`、`_atomic_write_json()` payload、`_normalize_weights_for_traders()` 输入、retired MarketEnv policy 输入、`_persist_weights()` meta 与局部 `_f()` 输入收敛为只读 `Mapping[str, object]`。
  - 修复本文件 targeted mypy 基线红点：为 `_ConfigProxy` 显式声明 `offline_eval_report_path: str`，避免动态 setattr 掩盖配置代理契约。
  - 对 `_normalize_weights_for_traders()` 的 raw weight 读取补充 `str/int/float` 类型判断，保持非法值按原逻辑归零。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py tests/unit/zservices/test_phaseB_team_seat_budget.py tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py` 通过。
  - Docker/app：arbitration weights targeted `pytest --no-cov` 通过，39 passed。
- 影响面确认
  - 数据源：仍只读 offline-eval report、trading calendar 与既有 arbitration weights last/history；仍按原路径写 arbitration weights SSOT。
  - 生产者：Team Gate arbitration weights helper 的 JSON 读写、fallback/readout 和 config proxy 边界。
  - 消费者：正式 trading plan generation 的 team arbitration weights、team seat budget、offline-eval refresh、UI/治理读板。
  - 不改变订单、仓位、资金、正式计划权重计算公式、evidence quality gate、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `trading_plan_generation_service_arbitration_weights.py` 显式 `dict[str, Any]` 当前复查计数：19 -> 8。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：820 -> 809。
- 未治理项及原因
  - 剩余 8 处集中在 `_load_trader_weights_from_offline_eval()` 的 money-facing 输入参数、`out_diag`、retired MarketEnv policy `diag`、equal fallback 返回、`raw_meta`、`per_horizon` 与 evidence-quality `_f()` 调用周边。
  - 暂停原因：这些位置是 arbitration weights 诊断主 schema 与正式权重入口契约；继续治理需要设计 `ArbitrationWeightsDiagnostics` / `TraderEvidenceMeta` 等 TypedDict，不能在 JSON helper 小批次里为数字继续替换。

### `trading_plan_generation_service_arbitration_weights.py` retired MarketEnv policy 诊断壳续治专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 fair25d 权重公式、equal fallback、arbitration weights SSOT last/history 写盘或 Team Gate 权重消费语义的前提下，继续收窄 retired MarketEnv policy 只读诊断壳。
- 治理内容
  - 将 `market_env_trader_suggestions` 输入从可变 `dict[str, Any] | None` 收敛为只读 `Mapping[str, object] | None`。
  - 将 `_apply_market_env_weight_policy()` 的 retired 诊断返回从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 试探收窄 `raw_meta/per_horizon` 后，`mypy` 暴露它们后续仍需动态嵌套补写；该部分已撤回，未留下半治理状态。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py tests/unit/zservices/test_phaseB_team_seat_budget.py tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py` 通过。
  - Docker/app：arbitration weights targeted `pytest --no-cov` 通过，39 passed。
- 影响面确认
  - 数据源：仍只读 offline-eval report、trading calendar 与既有 arbitration weights last/history；仍按原路径写 arbitration weights SSOT。
  - 生产者：Team Gate arbitration weights helper 的 retired MarketEnv policy 诊断壳。
  - 消费者：正式 trading plan generation 的 team arbitration weights、team seat budget、offline-eval refresh、相关单测。
  - 不改变订单、仓位、资金、正式计划权重计算公式、evidence quality gate、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `trading_plan_generation_service_arbitration_weights.py` 显式 `dict[str, Any]` 当前复查计数：8 -> 5。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：758 -> 755。
- 未治理项及原因
  - 剩余 5 处集中在 `_load_trader_weights_from_offline_eval()` 主返回诊断、`out_diag`、equal fallback 返回、`raw_meta` 与 `per_horizon`。
  - 暂停原因：这些位置是 arbitration weights 诊断主 schema 与正式权重入口契约；继续治理需要设计 `ArbitrationWeightsDiagnostics` / `TraderEvidenceMeta` 等 TypedDict，不应在 retired policy 诊断壳批次里继续替换。

### `trading_plan_generation_service_trader_signals_snapshot.py` held-learning / signal snapshot helper 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式 per-trader signals、target_position、route、score、held/reduce 路由、RL serving 或交易计划生成语义的前提下，收窄 held-learning 只读输入和 owned-position readout 的类型边界。
- 治理内容
  - 将 `_held_learning_fields_current_position_ratio()`、`_build_held_learning_fields_override()` 的 `portfolio_context`、`symbol_position`、`held_reasoning_snapshot`、`training_evidence`、`raw_payload` 从显式 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 对 current_position_ratio、sellable_shares、locked_shares_today、avg_cost 等数值读取改为走既有 `_try_float_or_none()`，避免 `float(object)` 继续逃逸。
  - 将 held-learning override snapshot 返回收敛为 `JsonDict | None`，并将 `_load_owned_symbol_positions()` 内部返回收敛为 `dict[str, JsonDict]`。
  - 试探收窄 `_summarize_training_evidence()` 主 readout 后，mypy 暴露其内部 list/readout schema 需要完整 TypedDict；该处已撤回，没有留下半治理状态。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py tests/unit/zservices/test_phaseC1_stable_reduce_signal_routing.py tests/unit/zservices/test_phaseC2_trend_reduce_signal_routing.py tests/unit/zservices/test_phaseC2_opportunistic_reduce_signal_routing.py tests/unit/zservices/test_trader_held_position_routing_alignment.py tests/zservices/training/test_rl_training_runtime_summary.py` 通过。
  - Docker/app：trader signals snapshot targeted `pytest --no-cov` 通过，21 passed。
- 影响面确认
  - 数据源：仍只读 stock-selection snapshot、portfolio/account context、seat ledger、training manifest 与 learning-fields shadow artifact；本批不写正式计划、不生成订单、不改模型产物。
  - 生产者：trader signals snapshot helper 的 held-learning 覆盖与 owned-position readout。
  - 消费者：正式 trading plan generation 的 per-trader signals、held/reduce routing、RL training summary/evidence tests。
  - 不改变订单、仓位、资金、正式交易计划主编排、scheduler、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `trading_plan_generation_service_trader_signals_snapshot.py` 显式 `dict[str, Any]` 当前复查计数：18 -> 8。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：809 -> 799。
- 未治理项及原因
  - 剩余 8 处集中在 required-open-day repair readout、training evidence 主 readout、正式 `_build_trader_signals_from_stock_selection_snapshot()` 入口/返回、history_cache、plan_inputs/account_config 和 RL symbol dataframe cache。
  - 暂停原因：这些位置分别是训练证据 readout 主 schema、正式 signal builder 主契约或 RL dataframe cache；继续治理需要单独设计 `TrainingEvidenceSummary` / `TraderSignalsSnapshotResult` 等 TypedDict，不能在 held-learning helper 小批次里继续替换。

### `trading_plan_generation_service_trader_signals_snapshot.py` required-open-day repair alignment 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 training evidence 主摘要、正式 trader signal builder、held/reduce 路由或 RL dataframe cache 的前提下，收窄 required-open-day repair alignment 只读摘要边界。
- 治理内容
  - 将 `_summarize_required_open_day_repair_alignment()` 的固定输出容器从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 没有改变 `runtime_data/required_open_day_snapshot_gap_repair_last.json` 读取路径、target day 对齐、pending/covered 状态判定或返回字段。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py` 通过。
  - Docker/app：相关 targeted `ruff` 通过。
  - Docker/app：trader signals snapshot targeted `pytest --no-cov` 通过，21 passed。
- 影响面确认
  - 数据源：只读 required-open-day repair last JSON 和 observation preflight 内存态 hints；本批不写正式计划、不改训练产物、不改模型指针。
  - 生产者：trader signals snapshot helper 的 repair alignment 只读摘要。
  - 消费者：training evidence summary、trader signals snapshot 相关路由测试和人工诊断读法。
  - 不改变订单、仓位、资金、正式交易计划主编排、scheduler、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `trading_plan_generation_service_trader_signals_snapshot.py` 显式 `dict[str, Any]` 当前复查计数：8 -> 7。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：759 -> 758。
- 未治理项及原因
  - 剩余 7 处集中在 training evidence 主 readout、正式 `_build_trader_signals_from_stock_selection_snapshot()` 入口/返回、history_cache、plan_inputs/account_config 和 RL symbol dataframe cache。
  - 暂停原因：这些位置分别是训练证据主 schema、正式 signal builder 主契约或 RL dataframe cache；继续治理需要单独 TypedDict / Protocol 设计，不能在 repair alignment 小批次里强改。

### `stock_selector_config_registry.py` registry JSON 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 StockSelector registry 的 current/history/adopt、bootstrap 默认值、模型路径固定、style-fit shadow metadata 回填或正式 selector 消费语义的前提下，清理 registry JSON 读写与公开返回外壳的动态类型逃逸。
- 治理内容
  - 将 `_load()`、`get_current()`、`get_history()`、`set_current()`、`adopt_lgbm_ranker_manifest()`、`load_effective_stock_selector_config()` 的返回从显式 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为 `JsonDict` / `list[JsonDict]` / `tuple[JsonDict, str | None]`。
  - 将 `_save()`、`set_current(config/metadata)`、`adopt_lgbm_ranker_manifest(manifest)`、`load_effective_stock_selector_config(base_config)` 改为只读 `Mapping[str, object]` 输入。
  - 将 current/history 读取处显式过滤为 dict 行，并把 `_resolve_current_style_fit_shadow_metadata(history)` 改为只读 `Sequence[Mapping[str, object]]`，解决 list invariance 的 mypy 回压。
  - 移除本文件不再需要的 `Any` import。
- 验证结果
  - Docker/app：`mypy zservices/trading/stock_selector_config_registry.py` 通过。
  - Docker/app：`ruff check zservices/trading/stock_selector_config_registry.py tests/unit/zservices/trading/test_stock_selector_config_registry.py tests/unit/zservices/trading/test_stock_selector_auto_promotion_service.py` 通过。
  - Docker/app：stock selector registry targeted `pytest --no-cov` 通过，9 passed。
  - `git diff --check` 通过。
- 影响面确认
  - 数据源：仍只读/写既有 `runtime_data/stock_selector_registry__{env}.json`、manifest 与 style-fit shadow metadata；不迁移、不删除、不重算历史 registry。
  - 生产者：StockSelectorConfigRegistry 的 registry JSON 读写、bootstrap、manual adopt 和 effective config loader。
  - 消费者：stock selection、auto promotion、scheduler stock selection、UI/治理读板、registry 单测。
  - 不改变订单、仓位、资金、正式交易计划生成、selector current/history 字段、模型产物、registry/latest/history/manifest 语义或 RL reward/observation/action。
- 当前效果
  - `stock_selector_config_registry.py` 显式 `dict[str, Any]` 当前复查计数：11 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：799 -> 788。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。后续不建议在本文件继续为数字治理；若要进一步提高类型强度，应单独设计 StockSelector registry current/history/adopt 的 TypedDict 契约，并同步所有正式消费者。

### `scheduler_core_mixin.py` startup gap repair readout 类型边界续治专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 scheduler 启动缺口修复、stock selection/trader plan export 任务执行、evidence refresh 写盘路径或正式任务队列语义的前提下，继续收窄 startup gap repair 的只读结果外壳。
- 治理内容
  - 将 `_repair_recent_trading_plan_chain_gaps_on_startup()` 返回从显式 `dict[str, Any]` 收敛为本文件既有 `JsonDict`。
  - 将 `gap_days`、`skipped_before_account_reset`、`repaired_days`、`failed_days`、`evidence_refresh` 拆成明确局部容器，避免在 `JsonDict` 上通过动态 `Any` 追加列表项。
  - 将 `_run_trading_plan_gap_repair_cycle()` 日志读取的 `repaired_days` / `failed_days` 显式收窄为 list 后再格式化，避免调用方继续依赖 `Any` 迭代。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_core_mixin.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_core_mixin.py tests/unit/zservices/jobs/test_scheduler_startup_plan_gap_reconcile.py tests/unit/zservices/jobs/test_scheduler_misfire_defaults.py` 通过。
  - Docker/app：startup gap repair targeted `pytest --no-cov` 通过，8 passed。
- 影响面确认
  - 数据源：仍按原逻辑读取 snapshot reconcile、recent formal plan gap、account epoch reset day，并按原路径刷新 trading plan brief/offline eval/promotion evidence/profit diagnostics。
  - 生产者：scheduler core startup gap repair 的只读结果 payload。
  - 消费者：scheduler startup/cron gap repair 日志、startup gap repair 单测和人工诊断读法。
  - 不改变订单、仓位、资金、正式 scheduler task state、任务创建、计划生成、训练 reward/observation/action、模型产物、registry/latest/history/manifest。
- 当前效果
  - `scheduler_core_mixin.py` 显式 `dict[str, Any]` 当前复查计数：8 -> 7。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：755 -> 753。
- 未治理项及原因
  - 剩余 7 处集中在 distribution T pre-open metadata、`create_task(metadata)`、task status/snapshot/list、`_task_to_dict()` 和 training schedule base metadata。
  - 暂停原因：这些位置是正式 scheduler task metadata/readout surface 或 workflow factory 兼容壳；继续治理需要统一设计 scheduler task snapshot / metadata TypedDict 或 Protocol，不能在 startup gap repair readout 批次里为数字继续替换。

### `rl_training_runtime_incumbent_runtime_helpers.py` incumbent runtime wrapper 类型上下文专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL incumbent 解析、fallback continue guard、shadow reset、训练预算计算、manifest 写入或 registry/latest/history 语义的前提下，收窄 incumbent runtime wrapper 的 JSON-like 上下文边界。
- 治理内容
  - 为 `resolve_training_mode_and_budget()` 返回补充 `TrainingModeContext` TypedDict，明确 meta、optimization context、compare incumbent candidate、self-bootstrap、algo config 和 early-stop readout 的返回形状。
  - 将 wrapper 输入中的 `meta`、`algo_cfg`、`incumbent_candidate`、`shadow_reset_policy`、`compare_cfg`、`optimization_context` 从显式 `dict[str, Any]` 收敛为 `JsonDict` / `Mapping[str, object]`。
  - 将 `self_bootstrap`、`stable_shadow_reset_guard`、`early_stop_state` 改为 `JsonDict`，并用 `_list_value()` / `_runtime_safe_float()` 显式收窄 shadow reset reasons、learning rate 与 incumbent compare score。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_incumbent_runtime_helpers.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_incumbent_runtime_helpers.py zservices/training/rl_training_runtime.py tests/unit/zservices/training/test_rl_training_eval_alignment_bridge.py tests/zservices/training/test_rl_training_runtime_summary.py` 通过。
  - Docker/app：RL incumbent/eval alignment targeted `pytest --no-cov` 通过，24 passed。
- 影响面确认
  - 数据源：仍只读 incumbent registry、manifest、selection artifact、history entries 和 optimization context；本批不新增、不迁移、不删除模型产物。
  - 生产者：RL training incumbent runtime wrapper 的训练模式上下文。
  - 消费者：`rl_training_runtime.py` 训练主流程、eval alignment bridge、training runtime summary 测试。
  - 不改变训练 reward/observation/action、incumbent 选择优先级、fallback 阻断规则、shadow reset opt-in、registry write gate、模型产物、latest/history/manifest。
- 当前效果
  - `rl_training_runtime_incumbent_runtime_helpers.py` 显式 `dict[str, Any]` 当前复查计数：9 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：753 -> 744。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续若继续治理 RL training 类型边界，应优先按训练子契约专项拆分 `rl_training_runtime.py`、promotion、seat env、serving runtime 等主文件；不得为了降数改 reward、observation、action、registry/latest/history/manifest 或训练预算语义。

### `trading_plan_generation_service_order_builder.py` 订单构建诊断输入类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式订单构建、价格读取、现金模拟、seat budget 约束、risk hard limits、rebalance scheduler 或订单 attribution 字段语义的前提下，收窄 order builder 的只读诊断输入边界。
- 治理内容
  - 新增局部 `JsonDict` / `_list_value()`，将 `_dict_or_empty()` 从显式 `dict[str, Any]` 收敛为 JSON-like mapping。
  - 将 seat budget snapshot、signal meta、risk trade permissions、executable orders summary 的输入从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]`。
  - 将 risk hard limits evidence/thresholds、H3 order attribution 嵌套块读取改为复用 `_dict_or_empty()`，避免靠 `Any` 对嵌套 object 直接 `.get()`。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py zservices/trading/trading_plan_generation_service.py tests/unit/zservices/test_trading_plan_order_builder.py tests/zservices/trading/test_trading_plan_rebalance_orders.py tests/zservices/trading/test_executable_orders_summary_always_present.py` 通过。
  - Docker/app：order builder targeted `pytest --no-cov` 通过，14 passed。
- 影响面确认
  - 数据源：仍只读 signals、portfolio、seat_state_snapshot、risk_hard_limits、latest market data 和既有配置。
  - 生产者：order builder 的可执行订单诊断、seat budget guard 诊断、H3 attribution order row。
  - 消费者：正式交易计划生成、offline compare、rebalance order tests、executable orders summary UI/readout。
  - 不改变订单数量、买卖方向、价格、现金、手续费、seat budget 扣减、risk hard limits 阻断、rebalance scheduler 应用模式、订单/仓位/资金语义。
- 当前效果
  - `trading_plan_generation_service_order_builder.py` 显式 `dict[str, Any]` 当前复查计数：14 -> 7。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：744 -> 737。
- 未治理项及原因
  - 剩余 7 处集中在 `_build_executable_orders_from_signals()` 正式主入口参数、主诊断 `diag`、`signals_for_orders` 和 `capped_for_sched`。
  - 暂停原因：这些位置直接承载 signals -> orders 的正式订单构建 schema 和 rebalance scheduler 交接数据；继续治理需要单独设计 `OrderBuilderInput` / `OrderBuilderDiagnostics` / scheduled signal TypedDict，并扩大订单链路验证，不应在诊断输入小批次里继续替换。

### `trading_plan_offline_evaluation_service_report_generators.py` paper trading report 外壳续治专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 paper trading replay、official order replay、账户 epoch reset、cash-only cold start、fill ingest、写盘路径或 offline-eval 主报告 schema 的前提下，收窄 paper trading report 的固定输出外壳。
- 治理内容
  - 将 `generate_paper_trading_last_report()` 的主 `out` 从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `inputs`、`reasons`、`result_payload`、`accounting_payload` 拆成明确局部容器，避免在 `JsonDict` 上对 `object` 直接 append 或索引写入。
  - 将 `plan_coverage_ratio` 读取改为既有 `_safe_float_for_snapshot_seed()`，保持非法/缺失值按原逻辑归零。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py tests/unit/zservices/test_paper_trading_initial_account_snapshot_report.py tests/unit/zservices/test_paper_trading_fill_ingest_report.py tests/unit/zservices/test_trading_plan_offline_evaluation_pandera.py` 通过。
  - Docker/app：paper/offline-eval report targeted `pytest --no-cov` 通过，18 passed。
- 影响面确认
  - 数据源：仍只读 plan files、trading calendar、account epoch、initial account snapshot、market data readiness、official order execution meta 和 paper replay facts。
  - 生产者：paper trading last/history report 的 JSON 外壳。
  - 消费者：paper risk management、paper feedback、promotion evidence、account snapshot、scheduler trader-plan-export、UI overview、相关 paper/offline-eval tests。
  - 不改变 paper replay 计算、订单/成交回放、账户 ledger 写入开关、epoch reset、cash-only 报告、runtime_data/paper_trading_last.json 与 history 写盘路径、offline-eval 主报告、训练 reward/observation/action 或模型产物。
- 当前效果
  - `trading_plan_offline_evaluation_service_report_generators.py` 显式 `dict[str, Any]` 当前复查计数：4 -> 3。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：737 -> 736。
- 未治理项及原因
  - 剩余 3 处集中在 `generate_trading_plan_offline_evaluation_report()` 公开返回、offline-eval 主 `out` 和 per-horizon `per` 容器。
  - 暂停原因：这些位置是 offline-eval 主报告 schema 与 per-horizon 嵌套结果容器；继续治理需要单独设计 `TradingPlanOfflineEvaluationReport` / `OfflineEvaluationPerHorizonResult` TypedDict，并覆盖 arbitration weights、baseline/candidate、governed/held-add、Pandera alert、artifacts 写盘等消费者，不应在 paper trading report 外壳批次里继续改。

### `production_aligned_replay_service.py` replay report 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 production-aligned replay mode、resume、plan backfill、offline-eval replay、derived refresh、runtime/last/history 写盘或 research/official channel 隔离语义的前提下，清理主 report 外壳最后一处动态类型逃逸。
- 治理内容
  - 将 `run_production_aligned_replay()` 返回和主 `out` 从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `request`、`artifacts`、`results` 拆为 `request_payload`、`artifacts_payload`、`results_payload` 三个局部容器，后续 report 写入统一写局部容器，避免 `out["results"]` / `out["request"]` 依赖 `Any`。
  - 移除本文件最后的 `Any` import；保留现有 replay/backfill/offline-eval/derived refresh 字段与写盘路径。
- 验证结果
  - Docker/app：`mypy zservices/trading/production_aligned_replay_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/production_aligned_replay_service.py tests/unit/zservices/test_production_aligned_replay_service.py tests/unit/zservices/production_aligned_replay_service_tail_tests.py tests/tools/test_run_production_aligned_replay.py` 通过。
  - Docker/app：production-aligned replay targeted `pytest --no-cov` 通过，32 passed。
- 影响面确认
  - 数据源：仍只读/写既有 production-aligned replay runtime/last/history、plan root、snapshot/accounting root、incumbent registry、offline-eval report 与 derived reports。
  - 生产者：production-aligned replay 的运行报告外壳。
  - 消费者：CLI、UI/治理读板、offline-eval replay、profit path diagnostics、production-aligned replay 单测。
  - 不改变 replay mode、window sampling、request fingerprint、resume 命中、plan backfill、offline-eval 调用、derived refresh、runtime channel、模型产物、registry/latest/history/manifest、订单/仓位/资金语义。
- 当前效果
  - `production_aligned_replay_service.py` 显式 `dict[str, Any]` 当前复查计数：1 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：736 -> 735。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议在本文件继续为数字治理；若要提高类型强度，应单独为 replay report results 子块设计 TypedDict，但必须同步 CLI/UI/offline-eval/profit diagnostics 消费者。

### `trading_plan_offline_evaluation_service_report_generators.py` offline-eval 主报告公开返回边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 offline-eval 主报告字段、per-horizon 嵌套结果、baseline/candidate/governed/held-add replay、Pandera 只读告警或写盘路径的前提下，先收窄公开报告函数的返回边界。
- 治理内容
  - 将 `generate_trading_plan_offline_evaluation_report()` 的公开返回从显式 `dict[str, Any]` 收敛为本文件既有 `JsonDict`。
  - 保留内部主 `out` 与 per-horizon `per` 动态容器，避免在未设计完整主 schema 前强拆复杂嵌套读写。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py zservices/trading/trading_plan_offline_evaluation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py zservices/trading/trading_plan_offline_evaluation_service.py tests/unit/zservices/test_trading_plan_offline_evaluation_pandera.py tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py` 通过。
  - Docker/app：offline-eval targeted `pytest --no-cov` 通过，25 passed。
- 影响面确认
  - 数据源：仍只读 trading plan SSOT、calendar、market data、offline-eval artifacts、governed/held-add artifacts 和 Pandera readout。
  - 生产者：offline-eval 主报告公开函数。
  - 消费者：scheduler offline eval、arbitration weights、Team Gate policy modes、Pandera readout、production-aligned replay。
  - 不改变 offline-eval 计算、报告字段、artifacts 写盘、订单/仓位/资金、scheduler 消费、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_offline_evaluation_service_report_generators.py` 显式 `dict[str, Any]` 当前复查计数：3 -> 2。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：735 -> 734。
- 未治理项及原因
  - 剩余 2 处集中在 offline-eval 主 `out` 和 per-horizon `per` 容器。
  - 暂停原因：这两处承载完整 offline-eval 主 schema 和每个 trader/horizon 的嵌套 baseline/candidate/governed/held-add/result/artifacts；继续治理需要先设计 `TradingPlanOfflineEvaluationReport` / `OfflineEvaluationPerHorizonResult` 等 TypedDict，并同步所有主报告消费者，不应只为降数继续替换。

### `trading_plan_offline_evaluation_service_report_generators.py` offline-eval 主报告外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 offline-eval 主报告字段、per-horizon 嵌套结果、Pandera 只读告警、last/history 写盘路径或正式 scheduler 消费语义的前提下，继续收窄主报告 `out` 的固定外壳。
- 治理内容
  - 将 `generate_trading_plan_offline_evaluation_report()` 内部主 `out` 从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `inputs`、`config_payload`、`results_payload`、`artifacts_payload` 拆成局部稳定容器，后续写入统一写局部容器，避免对 `out["inputs"]` / `out["results"]` / `out["artifacts"]` 的动态索引依赖。
  - 保留 per-horizon `per` 动态容器，避免在未完整设计 `OfflineEvaluationPerHorizonResult` 前机械拆复杂嵌套 schema。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py zservices/trading/trading_plan_offline_evaluation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py zservices/trading/trading_plan_offline_evaluation_service.py tests/unit/zservices/test_trading_plan_offline_evaluation_pandera.py tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py` 通过。
  - Docker/app：offline-eval targeted `pytest --no-cov` 通过，25 passed。
- 影响面确认
  - 数据源：仍只读 trading plan SSOT、calendar、market data、offline-eval artifacts、governed/held-add artifacts 和 Pandera readout。
  - 生产者：offline-eval 主报告生成器。
  - 消费者：scheduler offline eval、arbitration weights、Team Gate policy modes、Pandera readout、production-aligned replay。
  - 不改变 offline-eval 计算、报告字段、artifacts 写盘顺序、订单、仓位、资金、scheduler 消费、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_offline_evaluation_service_report_generators.py` 显式 `dict[str, Any]` 当前复查计数：2 -> 1。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：734 -> 733。
- 未治理项及原因
  - 本文件唯一剩余 `dict[str, Any]` 是 per-horizon `per` 容器。
  - 暂停原因：`per` 承载每个 trader/horizon 的完整结果 schema，包含 baseline、candidate、governed、held-add、coverage、universe filter、effective 25d gate 和可选 index baseline；继续治理应作为独立 `OfflineEvaluationPerHorizonResult` schema 专项，并同步主报告消费者，不在本批机械替换。

### `trading_plan_generation_service_arbitration_weights.py` arbitration weights 诊断外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 fair25d-only 权重算法、equal-weight fallback、MarketEnv retired noop、arbitration weights SSOT 写盘路径或正式计划生成消费语义的前提下，清理权重诊断外壳的最后显式动态类型。
- 治理内容
  - 将 `_load_trader_weights_from_offline_eval()` 和 `_equal_weight_fallback()` 的诊断返回从显式 `dict[str, Any]` 收敛为本文件既有 `JsonDict`。
  - 将 `out_diag`、`raw_meta`、`per_horizon` 收敛为 `JsonDict` / `dict[str, JsonDict]`，保留字段和值不变。
  - 不改变权重计算、证据质量门禁、平滑上限、research fair25d fallback 或 last/history 写盘。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py zservices/trading/trading_plan_generation_service.py tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py tests/unit/zservices/test_phaseB_team_seat_budget.py tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py` 通过。
  - Docker/app：Team Gate / seat budget / scheduler arbitration weights targeted `pytest --no-cov` 通过，39 passed。
- 影响面确认
  - 数据源：仍只读 offline-eval report、calendar、market data 与既有 arbitration weights last/history。
  - 生产者：正式计划生成的 team arbitration weights 诊断与权重 SSOT。
  - 消费者：Team Signals、Team Gate seat budget、scheduler offline-eval refresh、UI/治理读板、相关单测。
  - 不改变订单、仓位、资金、scheduler task metadata、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_arbitration_weights.py` 显式 `dict[str, Any]` 当前复查计数：5 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：733 -> 728。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议在本文件继续为数字治理；若要进一步强化，应单独设计 arbitration weights report TypedDict，并同步 Team Signals / seat budget / scheduler refresh 消费者。

### `trading_plan_generation_service_trader_signals_snapshot.py` training evidence summary 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 trader signal 生成、held/reduce 路由、RL serving、训练 manifest/shadow 读取或正式计划生成消费语义的前提下，只收窄 `_summarize_training_evidence()` 的只读 summary 外壳。
- 治理内容
  - 将 `_summarize_training_evidence()` 内部 summary `out` 从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `blocked_reasons` 拆成局部 `list[str]` 后写回 `out`，避免在 `JsonDict` 上直接 append。
  - 将 eval episodes / episode metrics / stage timesteps 判断改用既有 `_int_or_zero()`，保持缺失或坏值按 0 处理。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py zservices/trading/trading_plan_generation_service.py tests/zservices/training/test_rl_training_runtime_summary.py tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py tests/unit/zservices/test_phaseC1_stable_reduce_signal_routing.py tests/unit/zservices/test_phaseC2_trend_reduce_signal_routing.py tests/unit/zservices/test_phaseC2_opportunistic_reduce_signal_routing.py` 通过。
  - Docker/app：training summary / RL serving switch / held-reduce routing targeted `pytest --no-cov` 通过，28 passed。
- 影响面确认
  - 数据源：仍只读训练 manifest、shadow artifact、observation preflight metadata、bucket/action-space/registry gate summary。
  - 生产者：trader signals snapshot 的训练证据只读 summary。
  - 消费者：Team Signals、RL serving switch、held/reduce routing、训练证据相关单测。
  - 不改变信号生成、目标仓位、订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_trader_signals_snapshot.py` 显式 `dict[str, Any]` 当前复查计数：7 -> 6。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：728 -> 727。
- 未治理项及原因
  - 剩余 6 处集中在 `_build_trader_signals_from_stock_selection_snapshot()` 正式生成入口、plan_inputs/account_config 动态 payload、函数返回 signal/diag 契约，以及 `rl_symbol_to_df` 的真实 DataFrame cache。
  - 暂停原因：这些是正式计划生成边界或非 JSON 的真实 DataFrame 容器，继续治理需要单独设计 trader signal snapshot 返回契约，不能在 summary 外壳批次里为数字替换。

### `trading_plan_generation_service_rebalance_scheduler.py` 只读 signal helper 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 static urgency、learning-intent successor、scheduled target 计算、正式 `apply_rebalance_scheduler()` 入口或 order builder 消费语义的前提下，收窄 signal row 只读 helper 的动态类型。
- 治理内容
  - 将 `_learning_intent_successor_outputs_from_signal()` 的输入/返回从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict`。
  - 将 `_is_team_plan_signals()`、`_static_urgency_from_signal()`、`_policy_entry_strength_read_source()` 的只读输入从显式动态 dict 收敛为 `Mapping[str, object]`。
  - 将 policy entry score 读取改为既有 `_try_float()` 显式收窄，保持非法值仍按 `policy_entry_score_invalid_blocked` 处理。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py zservices/trading/trading_plan_generation_service.py tests/unit/zservices/test_phase0_position_sizing_and_rebalance_scheduler.py tests/unit/zservices/test_raw_intent_preservation.py tests/unit/zservices/test_light_formal_boundary_guard.py` 通过。
  - Docker/app：rebalance scheduler / raw intent / formal boundary targeted `pytest --no-cov` 通过，61 passed。
- 影响面确认
  - 数据源：仍只读上游 signal row、current position 和 rebalance scheduler 配置。
  - 生产者：rebalance scheduler 的只读 helper 与诊断行。
  - 消费者：OrderBuilder 内的 rebalance scheduler 调用、position sizing / raw intent / formal boundary 单测。
  - 不改变 target_position、scheduled_target_today、mode/apply 语义、订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_rebalance_scheduler.py` 显式 `dict[str, Any]` 当前复查计数：16 -> 12。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：727 -> 723。
- 未治理项及原因
  - 剩余 12 处集中在 `apply_rebalance_scheduler()` 公开入口/返回、静态/learning-intent 两个正式调度分支、`_build_scheduled_output()` 的 signal map 与 per-symbol 主诊断容器。
  - 暂停原因：这些是正式调度契约和 order builder 消费面；继续治理需要单独设计 `SignalRow` / `RebalanceSchedulerDiag` 契约并同步正式消费者，不在只读 helper 批次里继续替换。

### `trading_plan_generation_service_team_signals.py` 局部诊断容器类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 Team Signals 正式融合、owner/supporting trader 选择、buy/sell/reduce/keep 路由、arbitration weights 或 seat budget 消费语义的前提下，收窄局部诊断/中间 JSON 容器。
- 治理内容
  - 将 `per_trader_diag` 从显式 `dict[str, Any]` 收敛为 `dict[str, JsonDict]`，并用 `_dict_or_empty()` 接收 trader 子诊断。
  - 将 sell/reduce/keep meta rows 从 `list[dict[str, Any]]` 收敛为 `JsonRows`，新增 `_string_list()` / `_meta_matches_trader()` 统一处理 `source_traders` 读取。
  - 将 `alloc_diag` 收敛为 `JsonDict`，并把 meta row 数值字段读取统一走 `_safe_float()`。
  - 同步 Team Signals 顶层函数 allowlist 测试，标明新增 helper 是类型收窄 helper，不是新业务分支。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py zservices/trading/trading_plan_generation_service.py tests/zservices/trading/test_trading_plan_generation_service_team_default.py tests/unit/zservices/trading/test_trading_plan_generation_team_signals_boundary.py tests/unit/zservices/test_phaseC1_stable_reduce_signal_routing.py tests/unit/zservices/test_phaseC2_trend_reduce_signal_routing.py tests/unit/zservices/test_phaseC2_opportunistic_reduce_signal_routing.py` 通过。
  - Docker/app：Team Signals / boundary / held-reduce routing targeted `pytest --no-cov` 通过，17 passed。
- 影响面确认
  - 数据源：仍只读 trader signals、offline-eval arbitration weights、seat/account context 与上游 diagnostics。
  - 生产者：Team Signals 融合诊断和中间 meta rows。
  - 消费者：正式 Team Signals 融合、Team Gate/seat budget 读板、held/reduce 路由、相关边界测试。
  - 不改变融合排序、目标仓位、owner/supporting trader、订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_team_signals.py` 显式 `dict[str, Any]` 当前复查计数：13 -> 8。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：723 -> 718。
- 未治理项及原因
  - 剩余 8 处集中在 `_build_team_signals_from_trader_models()` 正式函数签名、`history_cache` 真实 DataFrame/对象缓存、`per_trader_signals` / `signals` 正式 signal map 主契约。
  - 暂停原因：这些是 Team Signals 正式融合边界；继续治理需要单独设计 `TeamSignalRow` / `TeamSignalsDiagnostics` 契约并同步 order builder、plan artifact、UI/读板消费者，不在局部诊断容器批次里继续替换。

### `trading_plan_generation_service_trader_rl_serving.py` RL serving 诊断 payload 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL incumbent serving、信号生成、learning-intent local fields、rank-based formal wiring 或正式 Team Signals 消费语义的前提下，收窄只读诊断/check payload 类型边界。
- 治理内容
  - 新增本文件局部 `JsonDict` / `JsonRows` 类型别名。
  - 将 `_build_empty_learned_fields_summary()`、`_build_candidate_payload_signal_pollution_check()`、`_apply_effective_scores_rank_based_formal_wiring()` 的返回从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `_compute_policy_entry_score()` 的只读 row 输入收敛为 `JsonDict`。
  - 将 `shadow_summary`、`candidate_preview_payload`、`candidate_payload_signal_pollution_check`、`formal_wiring_apply_result` 等诊断 payload 变量收敛为 `JsonDict | None`。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py zservices/trading/trading_plan_generation_service.py tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py tests/unit/zservices/trading_plan_generation_rl_serving_switch_tail_tests.py tests/unit/zservices/test_rl_serving_runtime.py` 通过。
  - Docker/app：RL serving switch / runtime targeted `pytest --no-cov` 通过，45 passed。
- 影响面确认
  - 数据源：仍只读 RL registry/manifest、ranked symbols、effective scores、portfolio context、owned positions 与 runtime serving diagnostics。
  - 生产者：trader RL serving 诊断 payload 与 formal wiring check payload。
  - 消费者：Team Signals、RL serving switch、RL serving runtime tests、后续 plan artifact/readout。
  - 不改变 serving 预测、target_position、local_intent 字段、rank-based apply、订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_trader_rl_serving.py` 显式 `dict[str, Any]` 当前复查计数：28 -> 20。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：718 -> 710。
- 未治理项及原因
  - 剩余 20 处集中在正式 serving 函数签名、`symbol_to_df` 真实 DataFrame cache、runtime rows 分类、signals 主 map、learning-intent sample map 和对外返回契约。
  - 暂停原因：这些直接承载 RL serving 到正式 trader signal 的主契约；继续治理需要单独设计 `TraderRlServingSignalRow` / `RlServingDiagnostics`，并同步 Team Signals、artifact contract 与 UI/读板消费者。

### `rl_training_runtime_env.py` env factory / vector config 类型边界续治专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL 训练 reward、observation、action、模型产物、manifest/latest/history 或正式 scheduler 消费语义的前提下，收窄训练环境构造器的配置 payload 边界。
- 治理内容
  - 在 `rl_training_runtime_env.py` 中新增 `EnvKwargs` / `EnvFactoryConfig` 类型别名，将 common kwargs、env kwargs、factory config、vector env config 从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `dict[str, object]`。
  - 将 vector env 的 `num_envs_effective` / `seed` 读取改为复用 `_safe_int()`，避免在 `object` 收窄后继续直接 `int()` 动态值。
  - 同步 `rl_training_runtime.py` 外层 wrapper 的 env factory / vector config 签名，保持外层入口与 helper 契约一致。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_env.py zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_env.py zservices/training/rl_training_runtime.py tests/zservices/training/test_rl_training_runtime.py tests/zservices/training/rl_training_runtime_runs_extracted_tests.py` 通过。
  - Docker/app：RL training runtime targeted `pytest --no-cov` 通过，88 passed。
- 影响面确认
  - 数据源：仍只读本地训练输入、metadata 中的 vector env 配置和训练环境构造参数。
  - 生产者：`rl_training_runtime.py` 训练入口组装 env kwargs / factory config。
  - 消费者：`rl_training_runtime_env.py` helper、`_SeatPortfolioEnv` 实例化、training/eval flow helper 间接调用与相关训练测试。
  - 不改变 `symbol_to_df` 中真实 DataFrame/对象映射，不改变 reward shaping、observation schema、action space、训练步骤、模型产物写入或 promotion 语义。
- 当前效果
  - `rl_training_runtime_env.py` 显式 `dict[str, Any]` 当前复查计数：19 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：710 -> 677。
- 未治理项及原因
  - `rl_training_runtime.py` 仍有显式 `dict[str, Any]`，主要集中在 run manifest、promotion/eval payload、algo cfg、外部 metadata 与训练主流程返回。
  - 暂停原因：这些已经进入模型评估、promotion、manifest 或训练主流程契约；继续治理需要按单独专项拆分，不能在 env factory 小批次里机械替换。

### `trading_plan_generation_service_trader_signals_snapshot.py` snapshot builder 外围契约续治专项（2026-07-08，北京时间）

- 我们想做什么
  - 回到前序暂停的 6 处，在不改变正式 trader signal 主字段、held/reduce 路由、RL serving 调用、订单、仓位或资金语义的前提下，收窄 snapshot builder 的外围 JSON-like 契约。
- 治理内容
  - 新增 `SignalRows` / `ObjectCache` 别名，明确区分 JSON-like signal rows 与真实 DataFrame/对象缓存。
  - 将 `_build_trader_signals_from_stock_selection_snapshot()` 的 `snapshot`、`plan_inputs`、`account_config` 输入收敛为 `Mapping[str, object] | None`，将返回诊断收敛为 `JsonDict`。
  - 将 `history_cache` / `rl_symbol_to_df` 保留为对象缓存 `dict[str, object]`，避免把 DataFrame 容器误治理成 JSON。
  - 同步确认目标点名的 `share/contracts/evaluation_contracts.py::EvaluationResult.performance_metrics` 当前已是 `PerformanceMetrics | None`，不是当前未治理逃逸点。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py zservices/trading/trading_plan_generation_service.py tests/unit/zservices/test_trading_plan_generation_evidence.py tests/unit/zservices/trading_plan_generation_evidence_extracted_tests.py tests/zservices/training/test_rl_training_runtime_summary.py` 通过。
  - Docker/app：trading plan evidence / extracted evidence / RL training runtime summary targeted `pytest --no-cov` 通过，64 passed。
- 影响面确认
  - 数据源：仍只读 stock selection snapshot、本地 OHLCV、seat ledger/account config、plan_inputs 与 RL serving runtime。
  - 生产者：trader signals snapshot builder 的信号行和诊断。
  - 消费者：`trading_plan_generation_service.py` thin wrapper、Team Signals、交易计划生成 evidence 测试、held/reduce 路由与 RL training summary 测试。
  - 不改变 `target_position`、`signal_action`、learning-fields 字段、RL serving fallback、order builder 输入、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_trader_signals_snapshot.py` 显式 `dict[str, Any]` 当前复查计数：6 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：677 -> 671。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续如果要继续增强，应优先在更高层统一设计正式 `TraderSignalRow` / `TraderSignalDiagnostics` 契约，而不是在本文件局部继续改字段。

### scheduler task metadata 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 scheduler 任务创建、状态流转、retry、依赖 DAG、任务请求 inbox 或任务执行语义的前提下，收窄 scheduler task metadata 的动态边界。
- 治理内容
  - 将 `DataUpdateTask.metadata` 从 `dict[str, Any]` 收敛为 `dict[str, object]`，并移除不再需要的 `Any` import。
  - 将 `task_request_inbox.py::_TaskRequestScheduler.create_task()` Protocol 中的 `metadata` 从 `dict[str, Any] | None` 收敛为 `dict[str, object] | None`。
  - 将 `scheduler_training_mixin_trading_plan_offline_eval.py::_TradingPlanOfflineEvalHost.create_task()` Protocol 中的 `metadata` 同步收敛为 `dict[str, object] | None`。
  - 将 offline eval scheduler 中直接 `int()` / `float()` 读取 task metadata 的位置改为复用 `_int_or_default()` / `_float_or_default()`，保持默认值不变。
  - 保留 metadata 作为任务事实容器，不新增 schema、不改变任务类型、不改变正式 scheduler 消费入口或 request/receipt 落盘语义。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py zservices/jobs/data_update_scheduler/scheduler_core_mixin.py zservices/jobs/data_update_scheduler/task_request_inbox.py zservices/jobs/data_update_scheduler/state_store.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py zservices/jobs/data_update_scheduler/task_request_inbox.py zservices/jobs/data_update_scheduler/state_store.py tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py tests/unit/zservices/test_task_request_inbox.py tests/unit/zservices/jobs/test_scheduler_workflow_factory.py` 通过。
  - Docker/app：offline eval horizons / task inbox / scheduler workflow factory targeted `pytest --no-cov` 通过，37 passed。
- 影响面确认
  - 数据源：无外部数据源变化；仅任务对象内存 metadata 类型边界。
  - 生产者：scheduler / task request inbox 创建 `DataUpdateTask` 时写入 metadata。
  - 消费者：scheduler task state service、workflow factory、task request inbox tests 与各类任务 handler。
  - 不改变任务落盘、正式 scheduler 消费、订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `state_store.py` 显式 `dict[str, Any]` 当前复查计数：1 -> 0。
  - `task_request_inbox.py` 显式 `dict[str, Any]` 当前复查计数：1 -> 0。
  - `scheduler_training_mixin_trading_plan_offline_eval.py` 显式 `dict[str, Any]` 当前复查计数：1 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：671；当前工作区存在其他已修改文件影响全局口径，本批以 scheduler metadata 边界清零为准。
- 未治理项及原因
  - `trading_plan_offline_evaluation_service_report_generators.py` 剩余 1 处 `per: dict[str, Any]` 已 no-write 试探，直接改为 `JsonDict` 会暴露 23 个 mypy 红点；该容器同时承担 per-horizon 多层报告、候选 metrics、section、列表和计数字段，不能为了数字清零机械替换。
  - 后续若治理 offline eval `per`，应先设计单独 `TypedDict` / 分层 dataclass 契约，并同步 offline eval 报告测试，而不是一行替换。

### `scheduler_core_mixin.py` task-state wrapper 类型边界续治专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 scheduler 任务创建、排队、状态查询、历史落盘、workflow factory 或 training schedule 语义的前提下，把 core mixin 的 thin wrapper 类型边界对齐到底层 `SchedulerTaskStateService` 既有契约。
- 治理内容
  - 将 distribution T pre-open scheduled task metadata 局部容器从显式 `dict[str, Any]` 收敛为本文件既有 `JsonDict`。
  - 将 `create_task(metadata)`、`get_task_status()`、`get_task_snapshot()`、`list_tasks()`、`_task_to_dict()` 与 `_create_training_schedule_tasks(base_metadata)` 的壳层标注对齐为 `JsonDict` / `JsonRows`。
  - 复用已有 `SchedulerTaskStateService` 的 `JsonDict = dict[str, object]` 契约，不新增第二套 scheduler 状态 schema。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_core_mixin.py zservices/jobs/data_update_scheduler/scheduler_task_state_service.py zservices/jobs/data_update_scheduler/scheduler_workflow_factory.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_core_mixin.py zservices/jobs/data_update_scheduler/scheduler_task_state_service.py zservices/jobs/data_update_scheduler/scheduler_workflow_factory.py tests/unit/zservices/jobs/test_scheduler_task_state_service.py tests/unit/zservices/jobs/test_scheduler_workflow_factory.py tests/unit/test_scheduler_training_schedule_tasks.py` 通过。
  - Docker/app：scheduler task state / workflow factory / training schedule targeted `pytest --no-cov` 通过，17 passed。
  - `git diff --check` 通过。
- 影响面确认
  - 数据源：无外部数据源变化；仍只读 scheduler config / training schedule config，并按既有任务历史路径落盘。
  - 生产者：scheduler core thin wrapper、task-state service、workflow factory。
  - 消费者：UI/调试端任务状态读取、task request inbox、workflow factory、training schedule tests。
  - 不改变任务队列、任务状态、retry、依赖 DAG、正式 scheduler 消费、订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `scheduler_core_mixin.py` 显式 `dict[str, Any]` 当前复查计数：7 -> 0。
  - `zservices/jobs/data_update_scheduler` 当前剩余显式 `dict[str, Any]` 只在 `scheduler_stock_selection.py` 的外部 Protocol/adapter 边界与 `scheduler_trader_plan_export.py` 的正式 `PlanInputs` callable 适配点。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：664；当前工作区存在其他已修改文件影响全局口径，本批以 core wrapper 清零为准。
- 未治理项及原因
  - `scheduler_trader_plan_export.py::_GenerateTradingPlanForDateFn.plan_inputs` 已试探确认不能局部改，需要正式 `PlanInputs` 契约专项。
  - `scheduler_stock_selection.py` 当时剩余多处是外部服务 Protocol / DTO adapter 边界，已在下一批对齐到真实 `Mapping[str, object]` / `JsonDict` 契约；继续治理不应改 candidate generation / TradeGate 正式语义。

### `scheduler_stock_selection.py` external adapter Protocol 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式选股、CandidateGeneration 预收敛、TradeGate、stock selection 快照、latest/history 写盘或 selector 配置 registry 语义的前提下，把 scheduler stock-selection 的外部 adapter Protocol 对齐到真实服务签名。
- 治理内容
  - 将 `_SelectorLike.get_performance_report()` 从显式 `dict[str, Any]` 收敛为只读 `Mapping[str, object]`。
  - 将 `_GenerateCandidatesByTraderFn(config)`、`_LoadEffectiveCandidateGenerationConfigFn(base_config)` 与 `_BuildStockSelectionRequestFn(market_context/symbol_config)` 对齐真实 `Mapping[str, object]` / `JsonDict` 契约。
  - 将 CandidateGeneration result/config DTO 的 `to_dict()` Protocol 返回收敛为 `Mapping[str, object]`。
  - 因收窄后 mypy 暴露旧动态读取，同步将 candidate buffer multiplier、`env_tag`、`stock_selector_config`、`as_of_date`、`risk_profile`、`max_selections` / `max_selections_by_trader` 改为显式 `_safe_int()` / `_dict_or_empty()` / `str()` 收窄。
  - 修正 `candidate_generation_config/index_service.py` import 排序；不改变配置 registry 行为。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_stock_selection.py zservices/trading/candidate_generation_service.py zservices/trading/candidate_generation_config/index_service.py zservices/trading/stock_selection_service.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_stock_selection.py zservices/trading/candidate_generation_service.py zservices/trading/candidate_generation_config/index_service.py zservices/trading/stock_selection_service.py tests/unit/zservices/jobs/test_scheduler_stock_selection_style_fit_refresh.py tests/zservices/jobs/test_scheduler_helpers.py tests/unit/zservices/jobs/test_scheduler_stock_selection_short_history_fill.py` 通过。
  - Docker/app：scheduler stock-selection targeted `pytest --no-cov` 通过，41 passed。
  - `git diff --check` 通过。
- 影响面确认
  - 数据源：仍只读本地 SSOT universe、本地行情、CandidateGeneration registry、StockSelector config registry 与 task metadata。
  - 生产者：scheduler stock-selection 壳层、CandidateGeneration snapshot、stock selection snapshot。
  - 消费者：daily workflow stock selection、trader plan export 上游快照、scheduler helper/style-fit/short-history tests。
  - 不改变候选排序、选股 top-k、TradeGate、正式计划消费、订单、仓位、资金、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `scheduler_stock_selection.py` 显式 `dict[str, Any]` 当前复查计数：7 -> 0。
  - `zservices/jobs/data_update_scheduler` 当前剩余显式 `dict[str, Any]` 只在 `scheduler_trader_plan_export.py::_GenerateTradingPlanForDateFn.plan_inputs`。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：657；当前工作区存在其他已修改文件影响全局口径，本批以 stock-selection adapter Protocol 清零为准。
- 未治理项及原因
  - scheduler 目录当时唯一剩余 `scheduler_trader_plan_export.py::_GenerateTradingPlanForDateFn.plan_inputs` 已在下一批按 canonical wrapper + scheduler 注入协议同步治理。
  - 训练/RL、promotion、serving、order builder、Team Signals、offline eval `per` 等剩余动态边界贴近主契约或模型产物，不应为数字清零机械替换。

### `PlanInputs` canonical wrapper / scheduler 注入协议专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式交易计划生成主编排、plan artifact 字段、订单、仓位或资金语义的前提下，治理 scheduler 目录最后一个 `dict[str, Any]`：`_GenerateTradingPlanForDateFn.plan_inputs`。
- 治理内容
  - 将 `scheduler_trader_plan_export.py::_GenerateTradingPlanForDateFn.plan_inputs` 从可变 `dict[str, Any] | None` 收敛为只读 `Mapping[str, object] | None`。
  - 将 canonical thin wrapper `trading_plan_generation_service.generate_trading_plan_for_date(plan_inputs)` 同步收敛为 `Mapping[str, object] | None`，并在进入现有 `_generate.py` 主实现前继续复制为普通 `dict`。
  - 同步 trader plan export plan-input 单测 fake 的签名，保持测试注入协议与生产 callable 一致。
  - 因 `DataUpdateTask.metadata` 已收窄为 `dict[str, object]`，补齐 `scheduler_trader_plan_export.py` 中旧动态读取的显式收窄：日期、trader_types、preflight 数值、held evidence 扫描数量、Trade Executability gate 状态。
- 验证结果
  - Docker/app：`mypy zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：`ruff check zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py zservices/trading/trading_plan_generation_service.py tests/unit/zservices/test_scheduler_trader_plan_export_plan_inputs.py tests/unit/zservices/test_scheduler_trader_plan_export_account_snapshot_priority.py` 通过。
  - Docker/app：trader plan export plan-input / account snapshot / distribution adjustment / snapshot priority targeted `pytest --no-cov` 通过，11 passed。
  - `git diff --check` 通过。
- 影响面确认
  - 数据源：仍只读 task metadata、plan_inputs payload、stock selection snapshot、本地 preflight/gate 诊断和既有 plan files。
  - 生产者：scheduler trader plan export、canonical `generate_trading_plan_for_date()` wrapper。
  - 消费者：daily workflow trader plan export、trader plan export 单测、正式交易计划生成 thin wrapper。
  - 不改变 `_generate.py` 主编排输入复制后的 dict 语义，不改变 plan artifact 字段、订单、仓位、资金、正式 scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `scheduler_trader_plan_export.py` 显式 `dict[str, Any]` 当前复查计数：1 -> 0。
  - `zservices/jobs/data_update_scheduler` 当前已无显式 `dict[str, Any]`。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：655；当前工作区存在其他已修改文件影响全局口径，本批以 scheduler 目录清零为准。
- 未治理项及原因
  - `trading_plan_generation_service.py` 仍有显式 `dict[str, Any]`，主要集中在 Team Signals、order builder、position sizing、RL serving 和正式 signal map 主契约，不在 PlanInputs wrapper 小批次里继续替换。
  - `_generate.py` 内部仍按既有 dict 主编排消费复制后的 plan_inputs；若后续继续治理，应作为正式交易计划生成主编排契约专项，先设计 `PlanInputsPayload` / `SignalRow` / artifact contract，再同步所有消费者。

### `trading_plan_generation_shared.py` plan JSON 写盘壳层类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式 plan artifact 构造、字段、路径选择、governed/adopted 输出语义或订单内容的前提下，收窄 shared plan JSON 写盘 helper 的只读 payload 边界。
- 治理内容
  - 将 `write_plan_json(payload)` 从可变 `dict[str, Any]` 收敛为 `Mapping[str, object]`。
  - 将 `write_official_plan_outputs()` / `write_generated_plan_artifacts()` 的 `full_plan`、`governed_full_plan`、`held_add_experiment_full_plan` 入参同步收敛为只读 `Mapping[str, object]`。
  - 不修改 `build_official_full_plan()` / `build_governed_full_plan()` 的正式 artifact 构造契约；本批只治理写盘壳层。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_shared.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_shared.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 通过。
  - Docker/app：shared plan artifact write/build targeted `pytest --no-cov` 通过，3 passed。
  - `git diff --check` 通过。
- 影响面确认
  - 数据源：无外部数据源变化；仍只消费已构造的 full plan / governed plan / held-add experiment plan payload。
  - 生产者：`trading_plan_generation_shared.py` 写盘 helper。
  - 消费者：`trading_plan_generation_service_generate.py` 通过 shared helper 写入 official/governed/held-add artifacts。
  - 不改变 artifact 字段、adopted plan 选择、写盘路径、订单、仓位、资金、正式 scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_shared.py` 显式 `dict[str, Any]` 当前复查计数：26 -> 20。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：655 -> 649。
- 未治理项及原因
  - `trading_plan_generation_shared.py` 当时剩余 20 处集中在 `build_official_full_plan()` / `build_governed_full_plan()` 的正式 artifact 构造输入输出，已在下一批按只读输入边界专项治理。
  - no-write 验证发现 `mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py` 当前暴露大量既有主编排类型红灯，位置集中在正式生成主流程；这些不是本批写盘 helper 改动引起，后续应作为正式生成主编排契约专项单独治理。

### `trading_plan_generation_shared.py` official/governed artifact 输入边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 official/governed full plan artifact 字段、contract validation、TradeGate fact、trader evidence、订单、仓位或资金语义的前提下，收窄 shared artifact 构造函数的只读输入边界。
- 治理内容
  - 将 `build_official_full_plan()` 的 metadata、trading_plan、signals_list、plan_inputs、diagnostics、trade_gate、governance 输入从显式 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为 `Mapping[str, object]` / `Sequence[Mapping[str, object]]`。
  - 将 `build_governed_full_plan()` 的 metadata、gov_plan、gov_signals、gov_signals_list、diagnostics、plan_inputs、governance 输入同步收敛为只读 `Mapping` / `Sequence`。
  - 返回值从显式 `dict[str, Any]` 收敛为本文件既有 `JsonDict`。
  - 在写入 full plan payload 与调用 trader evidence 前显式复制 `dict(...)`，保持输出字段与原结构一致。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_shared.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_shared.py tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 通过。
  - Docker/app：official/governed/write artifact shell targeted `pytest --no-cov` 通过，5 passed。
  - `git diff --check` 通过。
- 影响面确认
  - 数据源：无外部数据源变化；仍只消费已构造的 metadata、plan、signals、plan_inputs、diagnostics、governance payload。
  - 生产者：`trading_plan_generation_shared.py` official/governed artifact 构造 helper。
  - 消费者：`trading_plan_generation_service_generate.py` 通过 shared helper 构造 official/governed artifacts，相关 shell-contract 单测覆盖字段不漂移。
  - 不改变 artifact 字段、contract validation、governed selected_symbols、TradeGate fact、trader evidence、写盘路径、订单、仓位、资金、正式 scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_shared.py` 显式 `dict[str, Any]` 当前复查计数：20 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：649 -> 629。
- 未治理项及原因
  - `trading_plan_generation_shared.py` 当前已无显式 `dict[str, Any]`。
  - `trading_plan_generation_service_generate.py` 正式生成主编排仍有显式动态边界和既有 mypy 红灯；后续要按主编排契约专项设计，不能在 shared artifact 壳层批次里顺手改。

### `trading_policy_service.py` stop-loss fact 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TradingPolicy 正式策略、止损 ladder 阈值、趋势降级逻辑、RL risk-pressure 消费字段或 trading plan 行为的前提下，收窄单标的 stop-loss 只读 fact 的类型边界。
- 治理内容
  - 将 `_compute_trend_evidence()` 返回从显式 `dict[str, Any]` 收敛为既有 `JsonDict`。
  - 将 `evaluate_stop_loss_signal()` 的 `policy_config_override` 从可变 `dict[str, Any] | None` 收敛为只读 `Mapping[str, object] | None`，进入既有 `derive_policy_params()` 前复制为普通 `dict`。
  - 将 stop-loss severity ladder 中间列表从 `list[dict[str, Any]]` 收敛为 `list[JsonDict]`，并用既有 `_safe_float()` 读取 `loss_pct` / `sell_fraction`，避免靠 `Any` 链式读取。
  - 没有改 `derive_policy_params()` / `apply_trading_policy()` 主入口、正式策略参数、现金/仓位/资金计算、订单、scheduler 消费或训练 reward/observation/action 语义。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_policy_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_policy_service.py tests/zservices/trading/test_trading_policy_service.py` 通过。
  - Docker/app：stop-loss 单测通过，1 passed。
  - Docker/app：RL formal risk-pressure stop-loss 消费者单测通过，1 passed。
  - Docker/app：TradingPolicy / cash deployment / light formal boundary / raw intent preservation targeted `pytest --no-cov` 通过，74 passed。
- 影响面确认
  - 数据源：只读取 policy config 内存副本、单标的价格、close series 与 market env label；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：`evaluate_stop_loss_signal()` 单标的只读 fact。
  - 消费者：TradingPolicy 单测、RL SeatPortfolioEnv formal risk-pressure wrapper、risk-pressure summary helper。
  - 不改变正式 trading plan artifacts、订单、仓位、资金、scheduler 消费、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `trading_policy_service.py` 显式 `dict[str, Any]` 当前复查计数：32 -> 27。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：629 -> 624；当前工作区存在其他已修改文件影响全局口径，本批以 stop-loss fact 外壳收窄为准。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在 continuation policy、正式 `derive_policy_params()` / `apply_trading_policy()` 输出、信号列表、现金部署诊断、carry-forward age details 和最终 adjusted signals。
  - 暂停原因：这些接口承载 TradingPolicy 正式输出契约、信号/仓位/资金诊断、下游交易计划消费或历史 readback 兼容；继续治理需要按 TradingPolicy output schema、signal row schema、cash deployment diag schema 单独设计，不能为数字清零机械替换。

### `trading_policy_service.py` continuation diagnostics 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 `continuation_policy_v1` 字段、历史 readback 兼容、旧 shadow 单票字段、正式调仓边界或 trading plan 行为的前提下，收窄 continuation diagnostics helper 的类型边界。
- 治理内容
  - 将 `_build_continuation_policy_v1()` 的 `signals`、`shares_by_symbol`、`market_regime_evidence` 入参从显式可变 `dict[str, Any]` 边界收敛为只读 `Mapping[...]`。
  - 将返回值从显式 `dict[str, Any]` 收敛为既有 `JsonDict`。
  - 将 `per_symbol` 拆成局部 `JsonDict` 后再挂入输出 payload，避免对 `out["per_symbol"]` 这种动态 key 做二次索引。
  - 使用既有 `_safe_dict()` 读取 `position_cap_4_state_read`，并直接把 signal row 作为 `Mapping` 传给 `_pick_score()`。
  - 没有恢复旧顶层 `continuation_shadow_v1`，没有改变 `history_read_compatibility`、`used_for_behavior=False`、`formal_use_allowed=False` 或 candidate formal behavior readback 字段。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_policy_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_policy_service.py tests/zservices/trading/test_trading_policy_service.py tests/unit/zservices/test_downstream_module_inventory_guard.py` 通过。
  - Docker/app：continuation policy targeted `pytest --no-cov` 通过，2 passed。
  - Docker/app：legacy alias history-read-only guard 通过，1 passed。
  - Docker/app：TradingPolicy / cash deployment / light formal boundary / raw intent preservation targeted `pytest --no-cov` 通过，74 passed。
- 影响面确认
  - 数据源：只读 structure-intent fullscope last、market breadth last、market-regime evidence 与内存态 signals / shares；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：`_build_continuation_policy_v1()` diagnostics/readback payload。
  - 消费者：`apply_trading_policy()` diagnostics、trading plan readback/UI/research consumers、continuation policy 单测与 downstream inventory guard。
  - 不改变正式调仓、订单、仓位、资金、scheduler 消费、模型产物、registry/latest/history/manifest 或 RL reward/observation/action。
- 当前效果
  - `trading_policy_service.py` 显式 `dict[str, Any]` 当前复查计数：27 -> 23。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：624 -> 620；当前工作区存在其他已修改文件影响全局口径，本批以 continuation diagnostics 外壳收窄为准。
- 未治理项及原因
  - 本文件剩余动态 dict 集中在正式 `derive_policy_params()` / `apply_trading_policy()` 输出、信号列表、stop-loss 在正式 apply 内的诊断、现金部署诊断、carry-forward age details 和最终 adjusted signals。
  - 暂停原因：这些接口直接承载 TradingPolicy 正式输出契约、信号/仓位/资金诊断和下游交易计划消费；继续治理需要按 TradingPolicy output schema、signal row schema、cash deployment diag schema 分批设计，不能为数字清零机械替换。

### `trading_plan_offline_evaluation_service_report_generators.py` per-horizon 报告容器类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 offline-eval 主报告字段、fair25d evidence gate、baseline/candidate replay、held-add experiment preview、Pandera 只读告警或写盘路径的前提下，清理本 report generator 最后一处显式 `dict[str, Any]`。
- 治理内容
  - 将 `generate_trading_plan_offline_evaluation_report()` 内部 per-horizon `per` 容器从显式 `dict[str, Any]` 收敛为本文件既有 `JsonDict`。
  - 将 `missing_days`、`baselines_payload`、`governed_days_present`、`held_add_experiment_days_present`、`universe_original`、`universe_dropped_count` 拆成局部强类型变量，再挂回 `per` payload，避免从 JSON 容器里读回自己刚写入的动态值。
  - 将 candidate metrics 写入改为先确认 `metrics` 是 dict 后 `cast(JsonDict, ...)`，并保持 `_apply_effective_fair25d_evidence_gate()` 调用位置与原语义一致。
  - 修复治理中暴露的 held-add experiment preview 写入对象问题：`target_position_compare_preview` 现在写入最终 `_block_25d_section_when_effective_evidence_insufficient()` 返回的 section。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py tests/zservices/trading/test_trading_plan_offline_evaluation_service.py tests/zservices/trading/test_trading_plan_offline_eval_zero_target_replay.py tests/unit/zservices/test_trading_plan_offline_evaluation_pandera.py` 通过。
  - Docker/app：offline-eval 主报告 / zero-target replay / Pandera targeted `pytest --no-cov` 通过，19 passed。
  - Docker/app：scheduler offline-eval horizons / Team Gate policy modes targeted `pytest --no-cov` 通过，22 passed。
  - `git diff --check` 通过；仅有既有 CRLF/LF warning，无 whitespace error。
- 影响面确认
  - 数据源：只读 plan_root 下既有 plan artifacts、governed/held-add experiment artifacts、calendar service、本地 index baseline；本批不迁移、不删除、不重算 runtime 数据。
  - 生产者：`generate_trading_plan_offline_evaluation_report()` 的 per-horizon report payload。
  - 消费者：offline-eval last/history、scheduler offline eval refresh、Team Gate policy modes、Pandera 只读告警、zero-target replay 和 held-add experiment 报告测试。
  - 不改变 baseline/candidate 评估算法、fair25d evidence gate 口径、held-add preview 字段、订单、仓位、资金、scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_offline_evaluation_service_report_generators.py` 显式 `dict[str, Any]` 当前复查计数：1 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：620 -> 619；当前工作区存在其他已修改文件影响全局口径，本批以 report generator 文件清零为准。
- 未治理项及原因
  - 该 report generator 文件当前已无显式 `dict[str, Any]`。
  - `trading_plan_offline_evaluation_service.py` 主文件仍有大量动态 payload，承载正式 offline eval 主入口、服务 facade 和历史兼容面；后续应按主服务入口/历史 report readback/调度刷新 readout 分批治理，不能混入本 report generator 容器专项。

### `lgbm_training_runtime.py` 只读采样 / supervised baseline 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 LightGBM fit、训练样本选择、label、feature contract、训练参数、模型产物、manifest/history/latest 或 scheduler 消费语义的前提下，继续收窄 LGBM runtime 中低风险 helper 的动态类型边界。
- 治理内容
  - 新增 `_FutureReturnSliceBucket` `TypedDict`，将 ranker future-return diagnostics 的 market-env slice accumulator 从三层 `dict[str, Any]` 收敛为明确的 `future_returns / future_excess_returns / valid_group_count` 桶结构。
  - 将 `_load_selection_samples()` 的 stats 返回从显式 `dict[str, Any]` 收敛为既有 `JsonDict`。
  - 将旧 supervised baseline helper `_train_supervised_baseline_models()` 的返回、`trained` 列表、临时 feature rows 从显式 `dict[str, Any]` / `list[dict[str, Any]]` 收敛为 `JsonDict` / `JsonRows`。
  - 没有改 `_train_lgbm_ranker_models_from_selection_history()` 主训练输出、shared dataset/progress callback、feature/label override 入参或正式 SSOT ranker 训练主入口。
- 验证结果
  - Docker/app：`mypy zservices/training/lgbm_training_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/lgbm_training_runtime.py` 通过。
  - Docker/app：LGBM logging / rank label targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：LGBM future-return / shared dataset integrity / rank label / training profile / hyperparams targeted `pytest --no-cov` 通过，4 passed。
  - Docker/app：`tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py --no-cov` 通过，36 passed。
- 影响面确认
  - 数据源：只读已有 stock_selection_history、market-state slice lookup、内存态 future-return arrays 和旧 supervised baseline feature rows；本批不下载、不重算、不迁移历史数据。
  - 生产者：LGBM runtime 的 future-return diagnostics、selection sample stats、旧 supervised baseline helper report。
  - 消费者：LGBM runtime tests、训练读板和旧 supervised baseline manifest payload。
  - 不改变 LightGBM / Ridge 拟合调用、训练样本过滤、label 编码、feature cols、模型文件路径、manifest 字段、latest/history 指针、scheduler 消费、订单、仓位、资金或 RL reward/observation/action。
- 当前效果
  - `lgbm_training_runtime.py` 显式 `dict[str, Any]` 当前复查计数：28 -> 22。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：619 -> 613；当前工作区存在其他已修改文件影响全局口径，本批以 LGBM runtime 低风险 helper 收窄为准。
- 未治理项及原因
  - `lgbm_training_runtime.py` 剩余动态类型集中在 LGBM 训练主入口参数、feature/label override、shared dataset build/reuse、progress callback、ranker 主训练输出 rows 和模型 result payload。
  - 暂停原因：这些接口直接承载训练主链、模型产物、manifest/latest/history 或 shared dataset cache 协议；继续治理需要单独做 LGBM runtime schema / progress event / ranker output contract 专项，不能为数字清零机械替换。

### `trading_plan_offline_evaluation_service.py` replay/report helper 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 offline-eval 主报告算法、paper replay、zero-target 展开、universe filter、equal-weight baseline、index baseline、periodic return summary、Pandera 只读告警或写盘路径的前提下，收窄主服务中一组 report/replay helper 的接口边界。
- 治理内容
  - 将 `_extract_execution_diagnostics()` 的 `signals_by_date` 入参从可变 `dict[str, list[dict[str, Any]]]` 收敛为只读 `Mapping[str, Sequence[Mapping[str, object]]]`，进入拆分模块前复制为普通 list/dict，并将返回收敛为 `JsonDict`。
  - 将 `_build_execution_day_trade_fills_from_orders()` 的 execution metadata 入参收敛为只读 `Mapping`，返回收敛为 `JsonRows`。
  - 将 `_expand_replay_signals_with_zero_targets()` 的 signal rows 入参收敛为只读 `Sequence[Mapping[str, object]]`，返回收敛为 `JsonRows`，继续保持 dropped symbols 补 `target_position=0.0` 的原行为。
  - 将 `_filter_universe_for_calendar_alignment()` 的 context 入参收敛为 `Mapping[str, object]`，dropped rows 返回收敛为 `JsonRows`。
  - 将 `_build_equal_weight_signals()`、`_compute_index_baseline_metrics()`、`_compute_periodic_return_summaries_from_portfolio_history()` 的返回/输入收敛为 `JsonRows` / `JsonDict` / 只读 `Sequence[Mapping[str, object]]`。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_offline_evaluation_service.py` 通过。
  - Docker/app：offline-eval 主报告 / zero-target replay / Pandera targeted `pytest --no-cov` 通过，19 passed。
  - Docker/app：paper trading fill ingest / universe filter targeted `pytest --no-cov` 通过，10 passed。
  - Docker/app：paper replay expansion / initial account snapshot / trading policy tuning report targeted `pytest --no-cov` 通过，12 passed。
- 影响面确认
  - 数据源：只读已有 plan artifacts、execution diagnostics payload、calendar/market data、index CSV、portfolio history；本批不下载、不重算、不迁移历史数据。
  - 生产者：offline-eval 主服务中的 replay/report helper。
  - 消费者：offline-eval report generator、paper trading report、Pandera 只读告警、zero-target replay、policy tuning report 与相关单测。
  - 不改变 baseline/candidate 评估算法、zero-target 展开语义、universe filter 缺失记录、index baseline 指标、periodic return 计算、订单、仓位、资金、scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_offline_evaluation_service.py` 显式 `dict[str, Any]` 当前复查计数：50 -> 34。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：613 -> 597；当前工作区存在其他已修改文件影响全局口径，本批以 offline-eval 主服务 helper 外壳收窄为准。
- 未治理项及原因
  - 本文件剩余动态类型集中在 official-order paper replay、account ledger fill ingest、initial snapshot / account config、trading-policy tuning shadow compare 和正式 report facade。
  - 暂停原因：这些接口直接承载资金/订单回放、账户事件账本、策略参数对照或正式 offline-eval facade；继续治理需要单独做 paper replay fill payload / account snapshot payload / trading-policy tuning compare contract 专项，不能为数字清零机械替换。

### `account_snapshot_service.py` seat lot / holding 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变账户快照、seat cash、T+1 锁仓、资金、仓位、account_config、snapshot 路径或正式 scheduler 消费语义的前提下，收窄 seat lot / holding helper 的动态类型边界。
- 治理内容
  - 新增 `JsonRows`、`SeatLotsBySymbol`、`SeatHoldingsBySymbol` 局部别名，表达 seat lot 与 seat holding 的稳定内部容器结构。
  - 将 `_resolve_fill_seat_fields()`、`_append_seat_buy_lot()`、`_consume_seat_sell_lots()`、`_build_seat_holdings_from_lots()`、`_build_seat_holdings_from_events()`、`_extract_snapshot_as_of_day()` 的入参/返回从显式 `dict[str, Any]` 收敛为 `Mapping` / `Sequence` / 局部别名。
  - 没有修改 buy lot 追加、sell lot FIFO 消耗、手续费缺失记录、T+1 locked shares、seat cash seed、account_config 或 snapshot 生成公式。
- 验证结果
  - Docker/app：`mypy zservices/accounting/account_snapshot_service.py` 通过。
  - Docker/app：`ruff check zservices/accounting/account_snapshot_service.py` 通过。
  - Docker/app：account snapshot targeted `pytest --no-cov` 通过，18 passed。
  - Docker/app：account reconciliation / scheduler account snapshot priority targeted `pytest --no-cov` 通过，5 passed。
  - Docker/app：`git diff --check` 通过；仅有既有 CRLF/LF warning，无 whitespace error。
- 影响面确认
  - 数据源：只读 account ledger events、seat ledger、latest snapshot/account config；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：account snapshot service 内部 seat lot / holding helper。
  - 消费者：account snapshot、account reconciliation、scheduler trader plan export 的 account snapshot priority 测试覆盖入口。
  - 不改变订单、仓位、资金、seat cash、正式 scheduler 消费、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `account_snapshot_service.py` 显式 `dict[str, Any]` 当前复查计数：33 -> 23。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：587；当前工作区存在其他已修改文件影响全局口径，本批以 seat lot / holding helper 收窄为准。
- 未治理项及原因
  - `account_snapshot_service.py` 剩余动态类型集中在 snapshot/account_config 返回、seat cash required/missing、paper trading snapshot、positions/evidence payload。
  - 暂停原因：这些接口直接承载资金、仓位、账户快照和正式交易计划依赖的账户配置；继续治理需要单独做 account snapshot payload / account config contract 专项，不能为数字清零机械替换。

### `trading_plan_generation_service_rebalance_scheduler.py` 调度输出壳层类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式交易计划调度算法、`static_urgency_v1` 默认行为、`learning_intent_successor_v1` 候选释放规则、目标仓位、订单、仓位或资金语义的前提下，清理 rebalance scheduler 文件内显式 `Any` / `dict[str, Any]` 壳层。
- 治理内容
  - 新增 `SignalPayload`、`SignalsBySymbol`、`UrgencyResolver` 局部契约，表达调度输入信号、输出信号和 urgency resolver callable。
  - 将 `_base_diag()`、`_build_scheduled_output()`、`_apply_rebalance_scheduler_static_urgency_v1()`、`_apply_rebalance_scheduler_learning_intent_successor_v1()`、`apply_rebalance_scheduler()` 的入参/返回从显式 `dict[str, Any]` 收敛为本文件 JSON 契约。
  - 将原 `urgency_resolver(**kw: Any)` 改为明确 callable 参数：`symbol / signal / current_pos / final_target`，避免内部 helper 继续靠任意 kwargs 传递正式调度事实。
  - 增加 `_diag_max_trade_fraction()` 和 `_as_str_list()`，把从 diagnostics JSON 容器读回 `constraints`、`degradation_events` 的位置改成显式类型收窄。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py` 通过。
  - Docker/app：rebalance scheduler / light formal boundary / raw intent preservation targeted `pytest --no-cov` 通过。
- 影响面确认
  - 数据源：仅内存态 trading plan signals、current positions 和 diagnostics payload；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：rebalance scheduler 的 scheduled signals 与 facts-only diagnostics。
  - 消费者：OrderBuilder 内唯一正式调用点、phase0 position sizing / rebalance scheduler 单测、light formal boundary guard、raw intent preservation。
  - 不改变 `max_trade_fraction_per_day` 计算、policy entry score 读取语义、explicit sell bypass、successor urgency fallback、目标仓位归属、订单、仓位、资金、scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_rebalance_scheduler.py` 显式 `Any` / `dict[str, Any]` 当前复查计数：12 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：587 -> 575；当前工作区存在其他已修改文件影响全局口径，本批以 rebalance scheduler 文件清零为准。
- 未治理项及原因
  - 本文件当前已无显式 `Any` / `dict[str, Any]`。
  - 继续治理交易计划生成模块时，应转向 `trader_rl_serving`、`generate`、`held_action_helpers` 或 `position_sizing` 的独立专项；这些文件更靠近 RL serving、正式生成主编排或仓位语义，不能并入本批。

### `trading_plan_generation_service_trader_rl_serving.py` 候选污染检查 / strength wiring 辅助壳层类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL serving 预测调用、候选分数、ranked symbols、learning intent、manifest 字段、正式 signals 字段值或 downstream 消费语义的前提下，收窄两个辅助 helper 的类型边界。
- 治理内容
  - 新增 `JsonDict`、`JsonRows`、`SignalsBySymbol` 局部别名，用于表达本文件内稳定 JSON payload 和 signals 容器。
  - 将 `_build_empty_learned_fields_summary()`、`_compute_policy_entry_score()`、`_build_candidate_payload_signal_pollution_check()`、`_apply_effective_scores_rank_based_formal_wiring()` 的返回/入参收敛到 `JsonDict` / `Mapping` / `SignalsBySymbol`。
  - 将 `shadow_summary`、`candidate_preview_payload`、`candidate_payload_signal_pollution_check`、`formal_wiring_apply_result` 四个只读诊断 payload 从显式 `dict[str, Any] | None` 收敛为 `JsonDict | None`。
  - `team_behavior_strength` 读取改用既有 `_float_or_default()`，避免 helper 内继续从 JSON 容器直接 `float(object)`。
  - 主函数 `build_trader_signals_from_rl_serving()` / `try_build_trader_signals_from_rl_serving()` 的正式 I/O 宽契约保持原状，避免把 RL serving 主流程扩成一次高风险治理。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py` 通过。
  - Docker/app：RL serving runtime、team default/governed、phase C reduce routing targeted `pytest --no-cov` 通过。
- 影响面确认
  - 数据源：仅内存态 RL serving result、signals、candidate preview 和 diagnostics payload；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：trader RL serving 的 formal signal helper 与 diagnostics helper。
  - 消费者：team default/governed 交易计划生成、RL serving runtime 单测、phase C reduce routing、downstream formal evidence/readout。
  - 不改变 RL 预测输入、模型 registry、manifest/latest/history、ranked symbols、candidate effective scores、learning intent 行为源、目标仓位、订单、仓位、资金、训练 reward/observation/action。
- 当前效果
  - `trading_plan_generation_service_trader_rl_serving.py` 显式 `dict[str, Any]` 当前复查计数：20 -> 18。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：575 -> 573；当前工作区存在其他已修改文件影响全局口径，本批以候选污染检查 / strength wiring 辅助壳层收窄为准。
- 未治理项及原因
  - 本文件剩余动态类型集中在 `predict_trader_rl_target_rows()`、`build_trader_signals_from_rl_serving()` / `try_build_trader_signals_from_rl_serving()` 主 I/O、selected row 列表、formal signals 主构造、learning intent sample map。
  - 暂停原因：这些接口直接承载 RL serving 正式 signals、manifest 字段、candidate behavior 和 downstream formal 消费；继续治理需要单独做 RL serving signal contract / runtime result row contract 专项，不能为数字清零机械替换。

### `trading_plan_generation_service_team_signals.py` 正式 team fusion 壳层类型边界清零专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 Team plan 融合权重、owner/supporting trader 选择、sell/reduce/hold/buy 语义、目标仓位、订单、仓位或资金语义的前提下，清理 Team Signals 主文件剩余显式 `Any` / `dict[str, Any]`。
- 治理内容
  - 新增 `SignalsBySymbol` / `SignalsByTrader` 局部别名，表达正式 team signal map 与 per-trader signal map。
  - 将 `_build_team_signals_from_trader_models()` 的 snapshot、market-env suggestions、plan_inputs、account_config、返回值、history cache、per-trader signals、最终 signals 从显式 `dict[str, Any]` 收敛为 `JsonDict` / 局部别名。
  - 移除 `Any` import，复用既有 `_safe_float()` 处理 fallback confidence、sellable shares、avg cost、selection score 等 JSON 数值读取。
  - 保留 `_string_list()` / `_meta_matches_trader()` 作为 source_traders / owner_trader 匹配 helper，避免在 sell/reduce/keep 分支重复手写动态 list 解析。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py` 通过。
  - Docker/app：Team Signals boundary、team default、phase C stable/trend/opportunistic reduce routing targeted `pytest --no-cov` 通过，17 passed。
- 影响面确认
  - 数据源：仅内存态 stock-selection snapshot、per-trader signals、offline-eval weights、plan_inputs/account_config、diagnostics payload；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：Team Signals 主融合函数 `_build_team_signals_from_trader_models()`。
  - 消费者：team/default 交易计划生成、Team Signals boundary guard、phase C held/reduce routing、Team Gate/readout 下游。
  - 不改变 trader signal 构造、arbitration weights、redistribute target positions、team contribution summary、homogeneity 诊断、订单、仓位、资金、scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_team_signals.py` 显式 `Any` / `dict[str, Any]` 当前复查计数：8 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：573 -> 565；当前工作区存在其他已修改文件影响全局口径，本批以 Team Signals 主文件清零为准。
- 未治理项及原因
  - 本文件当前已无显式 `Any` / `dict[str, Any]`。
  - 历史暂停区说明仍保留用于解释 2026-06-20 当时的暂停原因；当前最新状态以本节为准。

### `account_snapshot_service.py` snapshot / account_config JSON 外壳类型边界清零专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变账户快照资金公式、seat cash、仓位估值、account_config 字段、snapshot last/history 写盘路径或正式交易计划消费语义的前提下，清理 account snapshot 文件剩余显式 `Any` / `dict[str, Any]`。
- 治理内容
  - 将 latest snapshot carry-forward、cash-only snapshot、paper trading reset seed、正式 `_try_build_snapshot()`、`try_build_account_config()` 的返回/局部 payload 从显式 `dict[str, Any]` 收敛为既有 `JsonDict`。
  - 将 `_missing_formal_seat_cash_ids()`、`_formal_seat_cash_required()`、`_should_update_snapshot_last()` 等只读 helper 输入收敛为 `Mapping[str, object] | None`。
  - 将 `reasons`、`evidence`、`positions` 等可变 JSON 子容器拆成局部强类型变量后再挂入 `out`，避免继续靠 `Any` 对 `out["reasons"]` / `out["evidence"]` 链式写入。
  - `seat_ledger.summary` 读取统一走 `_dict_or_empty()`，保持字段不变。
  - 没有修改 cash、portfolio value、fees、T+1 locked shares、formal seat cash repair/rebalance、prices_used、account_config、snapshot last/history 路径或写盘顺序。
- 验证结果
  - Docker/app：`mypy zservices/accounting/account_snapshot_service.py` 通过。
  - Docker/app：`ruff check zservices/accounting/account_snapshot_service.py` 通过。
  - Docker/app：account snapshot / accounting health targeted `pytest --no-cov` 通过，23 passed。
- 影响面确认
  - 数据源：account ledger events、seat ledger、paper_trading_last reset seed、latest/history account snapshot、本地行情 close；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：account snapshot service 的 snapshot 与 account_config JSON payload。
  - 消费者：account snapshot tests、accounting health check、scheduler trader plan export 的 account_config/account snapshot 依赖。
  - 不改变订单、仓位、资金、formal seat cash、scheduler 消费、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `account_snapshot_service.py` 显式 `Any` / `dict[str, Any]` 当前复查计数：23 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：565 -> 542；当前工作区存在其他已修改文件影响全局口径，本批以 account snapshot 文件清零为准。
- 未治理项及原因
  - 本文件当前已无显式 `Any` / `dict[str, Any]`。
  - 资金/仓位/account_config 语义仍应视为高风险正式边界；后续若要改字段或公式，必须单独设计并做 before/after 数据对照。

### `trading_plan_generation_service_held_action_helpers.py` held-action readout / held-add 壳层类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 H3 formal owner handoff、held-add experiment、target_position、action_hint、signal_action、seat_action_mode、projection、订单、仓位或资金语义的前提下，收窄 held-action 只读 readout / diagnostics / runtime summary 壳层的动态 JSON 读取。
- 治理内容
  - 新增 `JsonRows`、`SignalsBySymbol` 局部别名，表达 signals JSON 行列表和 symbol-indexed signal map。
  - 将 `_try_read_json_dict()`、same-direction assist runtime summary、same-direction assist attach summary、held-add compare/context/diagnostics/full-plan 壳层从显式 `dict[str, Any]` 收敛为 `JsonDict` / `JsonRows` / `Mapping` / `Sequence`。
  - 新增 `_string_items()`、`_int_or_zero()`，把从 promotion evidence、gate summary、runtime summary、H3 readiness precheck 中读取 list/int 的位置统一做类型收窄，避免 JSON `object` 直接参与 `list()`、`dict()`、`int()` 或 `join()`。
  - 保留 H3 formal apply / owner handoff 行为逻辑，不改 formal apply blockers、allowed fields、protected fields、runtime apply mode、dry-run 口径。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_held_action_helpers.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_held_action_helpers.py` 通过。
  - Docker/app：held-add experiment / held-action summary targeted `pytest --no-cov` 通过，8 passed。
  - Docker/app：held-action same-direction assist / H3 formal owner handoff / H3 behavior delta targeted `pytest --no-cov` 通过，18 passed。
- 影响面确认
  - 数据源：promotion evidence last、held-action formal candidate evidence last、same-direction assist compare last、H3 independent override readiness last、内存态 signals / diagnostics payload；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：held-action same-direction assist summary、held-add experiment diagnostics、H3 handoff readiness summary。
  - 消费者：交易计划生成 held-action helper、held-add experiment 测试、H3 formal owner handoff / behavior delta 证据测试。
  - 不改变正式交易输出字段含义、订单、仓位、资金、scheduler 消费、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_held_action_helpers.py` 显式 `dict[str, Any]` 当前复查计数：47 -> 15。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：542 -> 510；当前工作区存在其他已修改文件影响全局口径，本批以 held-action readout / held-add 壳层收窄为准。
- 未治理项及原因
  - 剩余动态类型集中在 H3 formal owner handoff 主行为壳层、formal apply contract、auto candidate、learning intent successor 输出等位置。
  - 暂停原因：这些接口更靠近正式 held 行为迁移、target/action/projection 字段和 H3 handoff 责任归属；继续清理应作为单独 H3 formal behavior contract 专项，不能为数字清零机械替换。

### `lgbm_training_runtime.py` shared dataset 留痕 / progress callback 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 LGBM 训练数据、label / feature scope、LightGBM 参数、模型写盘、manifest/latest/history 或训练结果语义的前提下，收窄 shared dataset 复用留痕和 progress callback 的动态 JSON 边界。
- 治理内容
  - 将 `normalized_label_spec_overrides_by_trader` 从嵌套显式动态 dict 收敛为 `dict[str, JsonDict]`。
  - 将 `shared_dataset_build_reuse` 收敛为 `JsonDict`，并把 `group_hits` / `group_misses` / `group_writes` 拆成局部 `JsonRows` 后再挂入留痕 payload，避免对 `object` 直接 `.append()`。
  - 将 `_failure_payload()` 的 `stock_behavior_preflight` / `extra` / 返回值收敛为 `JsonDict`。
  - 将 `_shared_progress_cb()` 和 `_make_group_progress_cb()` 的事件输入从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]`，数值读取改用既有 `_float_or_default()` / `_int_or_default()`。
  - shared dataset scan/cache 返回值在接收点显式复制为本地 `dict`，`_train_one()` 中 `ds_stats` 先收窄为 `JsonDict` 后再读取。
- 验证结果
  - Docker/app：`mypy zservices/training/lgbm_training_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/lgbm_training_runtime.py` 通过。
  - Docker/app：LGBM training runtime logging / rank label encoding targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：LGBM fix runtime targeted `pytest --no-cov` 通过，36 passed。
- 影响面确认
  - 数据源：仅内存态 shared dataset stats/parts、label override 留痕、progress event 和 training failure payload；本批不下载、不长训、不写模型产物、不迁移 runtime 数据。
  - 生产者：LGBM training runtime 的 shared dataset reuse 留痕、progress callback、failure payload。
  - 消费者：LGBM training runtime logging、rank label encoding、LGBM fix runtime 测试，以及 finalize training outputs 的既有 JSON payload。
  - 不改变训练样本、label、feature scope、LightGBM hyperparams、模型产物、manifest/latest/history、训练 reward/observation/action 或正式交易消费。
- 当前效果
  - `lgbm_training_runtime.py` 显式 `dict[str, Any]` 当前复查计数：22 -> 10。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：510 -> 498；当前工作区存在其他已修改文件影响全局口径，本批以 LGBM shared dataset 留痕 / progress callback 收窄为准。
- 未治理项及原因
  - 剩余动态类型集中在主训练函数公开签名、`trader_runtime_specs`、`shared_request_groups`、第三方 LightGBM kwargs、旧 selection history 训练路径和 DataFrame row 构造。
  - 暂停原因：这些位置分别涉及正式训练入口契约、dataset config 对象、第三方参数边界或旧训练路径；继续治理需要单独设计 runtime spec / request group 契约，不能为数字清零机械替换。

### `lgbm_training_runtime.py` 主入口配置 / selection-history 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 LGBM 训练数据、label、feature contract、LightGBM fit、模型产物、manifest/history/latest 或 scheduler 消费语义的前提下，继续收敛上一批剩余的主入口配置外壳与旧 selection-history fallback 行类型。
- 治理内容
  - 将 `_train_lgbm_ranker_models_from_ssot_daily_snapshots()` 的 `feature_scope_spec_by_trader`、`label_spec_overrides_by_trader`、`lgbm_ranker_overrides` 从显式 `dict[str, Any]` 收敛为 `Mapping[str, object] | None`。
  - 将该训练入口返回值收敛为既有 `JsonDict`，保持输出字段和 finalize 交付语义不变。
  - 将 `trader_runtime_specs`、`shared_request_groups` 收敛为 `dict[str, JsonDict]` / `dict[tuple[str, ...], JsonDict]`，并在 `requests` 写入/读取前显式确认 list，避免对 `object` 直接 `.append()`。
  - 将旧 `_train_lgbm_ranker_models_from_selection_history()` 返回值和样本 rows 收敛为 `JsonDict` / `JsonRows`，不改变旧路径的样本选择、label 计算或 split 逻辑。
- 验证结果
  - Docker/app：`mypy zservices/training/lgbm_training_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/lgbm_training_runtime.py` 通过。
  - Docker/app：LGBM fix runtime、logging、rank label、scheduler weekly training targeted `pytest --no-cov` 通过，45 passed。
- 影响面确认
  - 数据源：仅内存态配置 payload、runtime spec、shared request group、旧 selection-history rows；本批不下载、不长训、不写模型产物、不迁移 runtime 数据。
  - 生产者：LGBM ranker runtime、feature scope / label override config、shared dataset request group、旧 selection-history fallback。
  - 消费者：LGBM runtime tests、scheduler weekly training tests、rank label tests、logging tests，以及 finalize SSOT training outputs 既有 JSON payload。
  - 不改变训练样本、label、feature scope、LightGBM hyperparams、模型产物、manifest/latest/history、训练 reward/observation/action 或正式交易消费。
- 当前效果
  - `lgbm_training_runtime.py` 显式 `dict[str, Any]` 当前复查计数：10 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：358 -> 348。
- 未治理项及原因
  - `lgbm_training_runtime.py` 当前已无显式 `dict[str, Any]`；后续不建议为统计数字继续改 LGBM 训练主流程。
  - 仍保留 `Any` import 与 LightGBM kwargs 的受控 `cast(Any, ...)`，因为这是第三方模型构造器动态边界，不应伪装成项目 JSON 契约。

### `rl_training_runtime_promotion.py` 模型门禁只读 helper 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 promotion decision、模型门禁阈值、registry write gate、训练 release lane 或模型 latest/history/manifest 的前提下，收窄 promotion helper 中已由 `_as_dict()` 显式读取的只读 JSON 边界。
- 治理内容
  - 将 `_compute_compare_score()`、`_is_registry_write_diagnostic_only()`、`_evaluate_max_drawdown_gate()`、`_evaluate_summary_max_drawdown_gate()`、`_resolve_model_gate_profile()`、`_build_model_gate_metric_breakdown()` 的入参从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]`。
  - 将上述 helper 的返回壳收敛为 `JsonDict` 或 `dict[str, JsonDict]`；其中 model gate breakdown 明确表达为“指标名 -> JSON 子块”，避免把嵌套结构伪装成单层 payload。
  - 将 model gate profile 子字段读取统一改用既有 `_as_dict()`，避免对 `object` 直接 `dict()`。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_promotion.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_promotion.py` 通过。
  - Docker/app：RL training runtime、model gate extracted、eval alignment bridge targeted `pytest --no-cov` 通过。
- 影响面确认
  - 数据源：仅内存态 compare summary、gate profile、promotion diagnostics、registry write gate input；本批不读取/写入 registry，不切 latest，不写模型产物。
  - 生产者：RL promotion helper、model gate helper、registry write gate helper。
  - 消费者：RL training runtime tests、model gate extracted tests、eval alignment bridge tests。
  - 不改变 promotion decision、score 公式、drawdown compensation、registry write allowed/blocked 原因、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `rl_training_runtime_promotion.py` 显式 `dict[str, Any]` 当前复查计数：38 -> 21。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：348 -> 331。
- 未治理项及原因
  - 剩余动态类型集中在 `_apply_training_model_gate()`、`_evaluate_promotion_decision()`、`_apply_observation_schema_lifecycle_promotion_guard()`、`_evaluate_registry_write_gate()`、`_apply_training_release_gate()` 等正式 promotion/registry gate 决策入口。
  - 暂停原因：这些函数直接承载晋级决策与 registry write gate 语义；继续治理需要单独做 promotion decision / registry gate contract 专项，不能为数字清零机械替换。

### `rl_training_runtime_incumbent.py` manifest summary / fallback guard 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 incumbent registry 选择、forced continue、bootstrap、shadow reset、模型 latest/history/manifest 或训练 reward/observation/action 的前提下，收窄 incumbent helper 中 manifest summary backfill 与 fallback guard 的只读 JSON 边界。
- 治理内容
  - 新增局部 `JsonDict` / `JsonRows`，并将 `_dict_or_empty()` 从仅接受 `dict` 扩展为接受只读 `Mapping` 后复制为普通 `dict`。
  - 将 `_signature_matches()`、`_evaluate_fallback_incumbent_continue_guard()`、`_should_exclude_fallback_incumbent_from_compare()` 的输入边界收敛到 `Mapping[str, object]`，返回收敛为 `JsonDict`。
  - 将 manifest summary helper、band window summary helper、window profitability backfill helper 的输入/输出收敛为 `Mapping[str, object]` / `JsonDict`，并用 `_coerce_int_or_zero()` / `_coerce_float_or_none()` 显式处理动态数字字段。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_incumbent.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_incumbent.py` 通过。
  - Docker/app：RL training runtime、training runtime runs、eval alignment bridge targeted `pytest --no-cov` 通过。
- 影响面确认
  - 数据源：仅内存态 incumbent candidate metadata、manifest summary、window eval summaries、fallback guard metadata；本批不读取/写入 registry，不切 latest，不写模型产物。
  - 生产者：incumbent manifest 读取 helper、fallback incumbent guard、window profitability backfill。
  - 消费者：RL training runtime tests、training runtime runs tests、eval alignment bridge tests。
  - 不改变 incumbent candidate 选择优先级、registry current 优先级、forced continue、bootstrap incumbent、shadow reset policy、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `rl_training_runtime_incumbent.py` 显式 `dict[str, Any]` 当前复查计数：47 -> 25。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：331 -> 313。
- 未治理项及原因
  - 剩余动态类型集中在 Protocol 边界、正式 incumbent candidate 解析、`_resolve_incumbent_candidate()`、`_resolve_forced_continue_candidate()`、bootstrap incumbent decision、shadow reset policy 等入口。
  - 暂停原因：这些函数直接承载 incumbent registry/模型候选/训练状态机语义；继续治理需要单独做 incumbent candidate / registry contract 专项，不能作为低风险 JSON 壳层批次顺手改。

### `trading_plan_generation_service_position_sizing.py` learning-intent readout trace 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 position sizing 主流程、target_position、overlay、market regime cap、Bayes/posterior、订单、仓位或资金语义的前提下，收窄 learning-intent 只读 trace / strength contract 的动态类型边界。
- 治理内容
  - 新增局部 `JsonDict` 别名。
  - 将 `_strength_explanation_contract_from_signal()`、`_learning_intent_candidate_readonly_trace_from_signal()`、`_learning_intent_independent_shadow_trace_from_signal()` 的输入从显式动态 dict 收敛为 `Mapping[str, object]`，返回收敛为 `JsonDict`。
  - mypy 连带暴露 `_resolve_market_regime_position_cap()` 中对 `market_index_facts` 子 payload 的重复 `.get()` 读取不够收窄；已改为既有 `_dict_or_empty()` 读取，不改变 cap 计算字段或降级口径。
  - 未修改 `_apply_position_sizing_to_signals()`、`_apply_sizing_overlay_v0()`、`_learning_intent_governed_apply_guard()`、market regime public helper、Bayes/posterior/calibration 路径。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py` 通过。
  - Docker/app：position sizing boundary / phase0 rebalance / light formal boundary targeted `pytest --no-cov` 通过，58 passed。
  - Docker/app：posterior stale guard / order builder / raw intent preservation targeted `pytest --no-cov` 通过，24 passed。
- 影响面确认
  - 数据源：仅内存态 signal row、learning-intent readonly/shadow sample、market index risk facts 子 payload；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：position sizing 的 learning-intent readout trace、strength explanation contract、market regime cap read helper。
  - 消费者：position sizing diagnostics、formal boundary guard、order builder / raw intent preservation 相关测试。
  - 不改变正式仓位 sizing、target_position、orders、positions、cash、scheduler 消费、训练 reward/observation/action、模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_position_sizing.py` 显式 `dict[str, Any]` 当前复查计数：35 -> 32。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：498 -> 495；本批收益较小，后续应优先治理更高收益的 readout/facade 文件。
- 未治理项及原因
  - 剩余动态类型集中在 overlay facts、market regime cap public helper、Bayes/posterior/calibration、主 `_apply_position_sizing_to_signals()` 和正式信号输出容器。
  - 暂停原因：这些位置直接影响仓位目标、风险 cap、Bayes shrink、正式 signals 和订单下游；继续治理需要单独 position sizing contract 专项，不能为数字清零机械替换。

### `trading_plan_offline_evaluation_service.py` facade / precheck readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 offline-eval 生成判断、paper replay、账户 ledger 写入、TradingPolicy adapter、正式评估口径或 history/latest 写盘语义的前提下，收窄 facade / precheck / 小 read helper 的动态类型边界。
- 治理内容
  - 将 `should_generate_new_offline_eval()` 返回值从显式 `dict[str, Any]` 收敛为既有 `JsonDict`。
  - 将 `generate_paper_trading_last_report()` 的 `initial_account_snapshot` facade 入参对齐下沉实现模块的 `Mapping[str, object] | None`，返回值收敛为 `JsonDict`。
  - 将 `generate_trading_plan_offline_evaluation_report()`、`generate_trading_policy_tuning_report()` thin wrapper 返回值收敛为 `JsonDict`，与下沉 report generator 实现保持一致。
  - 将 `_avg_nav()` 入参从 `list[dict[str, Any]]` 收敛为 `Sequence[Mapping[str, object]]`，保持只读均值 helper 语义。
  - 将 `_try_load_trading_policy_config_ssot()` 返回值收敛为 `JsonDict`。
  - 未修改 `_build_official_order_based_paper_replay()`、`_append_paper_trade_fills_to_account_ledger()`、`ReplaySignalsWithTradingPolicyStrategy` 或 `_build_policy_override_from_base()`。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service.py zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_policy_tuning_support.py` 通过。
  - Docker/app：对应 `ruff check` 通过。
  - Docker/app：weekly dedupe / offline evaluation service targeted `pytest --no-cov` 通过，24 passed。
  - Docker/app：trading policy tuning / initial account snapshot report targeted `pytest --no-cov` 通过，11 passed。
- 影响面确认
  - 数据源：仅 local report precheck、facade 参数、report generator 返回 payload、TradingPolicy config SSOT 读取 helper；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：offline-eval facade/precheck/readout helper。
  - 消费者：scheduler offline-eval precheck、paper trading last report、offline evaluation report、policy tuning report 和相关单测。
  - 不改变 official replay、account ledger、seat cash/position guard、TradingPolicy adapter、评估指标口径、模型晋级/门禁、history/latest/manifest、订单、仓位、资金或训练 reward/observation/action。
- 当前效果
  - `trading_plan_offline_evaluation_service.py` 显式 `dict[str, Any]` 当前复查计数：34 -> 27。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：495 -> 488。
- 未治理项及原因
  - 剩余动态类型集中在 official order-based paper replay、account ledger fill append、TradingPolicy adapter、policy override candidate config、外部 backtest engine 兼容边界和 replay records。
  - 暂停原因：这些位置直接影响 official replay、账本写入、seat 现金/持仓护栏、TradingPolicy 调参路径或外部 engine payload；继续治理需要单独契约设计，不能为数字清零机械替换。

### `rl_serving_runtime.py` shadow/read-only summary 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 serving bundle、registry/manifest、observation contract、model predict、正式 target rows 或 trading-plan 正式消费语义的前提下，收窄 RL serving 的 shadow/read-only summary 类型边界。
- 治理内容
  - 新增局部 `JsonDict`、`_list_or_empty()`、`_safe_int_or_default()`、`_nested_mapping_dict()`，用于 JSON 读回的显式收窄。
  - 将 `_as_dict()` 从只认 `dict` 扩展为 `Mapping`，用于只读 JSON payload 复制。
  - 将 `build_portfolio_context_guard_summary()`、`_normalize_step_c_shadow_row()`、`_normalize_step_c_shadow_projection()`、`_diff_step_c_shadow_row_fields()` 的只读输入从显式动态 dict 收敛为 `Mapping[str, object] | None`，返回收敛为 `JsonDict`。
  - 将 `_derive_ranked_symbols_shadow_order()` / `derive_ranked_symbols_candidate_order()` 的 `symbol_to_df` 只读输入收敛为 `Mapping[str, object] | None`。
  - 将 `build_readonly_candidate_shadow_summary()` 及 selection/effective/rank-based/ranked-symbol wrapper 的 `portfolio_context`、`owned_symbol_positions`、`baseline_result` 收敛为只读 `Mapping`，返回收敛为 `JsonDict`。
  - mypy 连带暴露正式预测函数内部分 JSON 读值不够收窄；已用 `_safe_float()`、`_safe_int_or_default()`、`_list_or_empty()`、`_as_dict()` 替换裸 `float/int/list/dict` 读取，不改变字段、阈值、预测调用或输出语义。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_serving_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_serving_runtime.py` 通过。
  - Docker/app：RL serving runtime shadow/candidate targeted `pytest --no-cov` 通过，7 passed。
  - Docker/app：trading plan RL serving switch shadow/ranked-symbol targeted `pytest --no-cov` 通过，5 passed。
- 影响面确认
  - 数据源：仅内存态 RL serving baseline/shadow result、portfolio context guard、projection/action count diagnostics、candidate shadow summary；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：RL serving readonly shadow summary、portfolio context guard、candidate order/effective score shadow helper。
  - 消费者：RL serving runtime tests、trading plan RL serving switch/tail tests 和下游只读 diagnostics。
  - 不改变 serving bundle cache、model registry、manifest/latest/history、observation vector、model predict、formal rows、target_position、订单、仓位、资金、scheduler 消费或训练 reward/observation/action。
- 当前效果
  - `rl_serving_runtime.py` 显式 `dict[str, Any]` 当前复查计数：58 -> 27。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：488 -> 457。
- 未治理项及原因
  - 剩余动态类型集中在 serving bundle/cache、manifest/registry、observation/signature、formal predict rows、正式 `predict_trader_rl_target_rows()` I/O、model/env/pandas 边界。
  - 暂停原因：这些位置直接影响 RL serving 正式契约、模型加载、observation schema、predict 输出和 trading-plan 正式消费；继续治理需要单独 RL serving formal contract 专项，不能为数字清零机械替换。

### `rl_training_runtime_promotion.py` compare/window/advisory readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 promotion decision、model gate、registry write gate、latest/history/manifest、训练产物或正式晋级语义的前提下，收窄 compare formula、eval compare summary、window payload 和 business advisory 的 readout/helper 类型边界。
- 治理内容
  - 新增局部 `JsonDict`、`_list_or_empty()`，并将 `_as_dict()` 从只认 `dict` 扩展为 `Mapping` 复制。
  - 将 `_resolve_compare_config()` 返回值收敛为 `JsonDict`。
  - 将 `_build_compare_formula_payload()` 输入从显式动态 dict 收敛为 `Mapping[str, object]`，返回收敛为 `JsonDict`，并用 `_safe_float()` / `_as_dict()` 替代裸 `float()` / `dict()` 读取。
  - 将 `_build_eval_compare_summary()` 的 `eval_metrics` / `evidence_gate` 输入收敛为 `Mapping[str, object]`，返回收敛为 `JsonDict`；cost/action errors 读取改为 `_list_or_empty()`。
  - 将 `_resolve_window_eval_summary()`、`_resolve_window_eval_metric()`、`_build_band_summary_from_raw_windows()` 的 window payload 返回收敛为 `JsonDict`。
  - 将 `_resolve_business_advisory_profile()`、`_build_business_advisory_payload()` 的解释性 advisory payload 收敛为 `JsonDict` / `Mapping`。
  - mypy 连带暴露 model gate breakdown 内 summary fallback payload 推断过窄；仅补充局部 `JsonDict` 注解，不改打分公式、阈值、gate pass/fail 或 promotion 字段。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_promotion.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_promotion.py` 通过。
  - Docker/app：RL training runtime / gate extracted targeted `pytest --no-cov` 通过，101 passed。
  - Docker/app：RL training eval alignment bridge targeted `pytest --no-cov` 通过，18 passed。
- 影响面确认
  - 数据源：仅内存态 eval metrics、compare config、window summaries、business advisory payload；本批不读取、不写入 runtime_data，不迁移、不删除、不重算模型产物。
  - 生产者：promotion compare summary、compare formula、window readout、business advisory payload。
  - 消费者：RL training runtime promotion helper、gate extracted tests、eval alignment bridge tests。
  - 不改变 `_apply_training_model_gate()`、`_evaluate_promotion_decision()`、`_evaluate_registry_write_gate()`、promotion decision 正式字段、registry/latest/history/manifest、训练 reward/observation/action 或正式交易消费。
- 当前效果
  - `rl_training_runtime_promotion.py` 显式 `dict[str, Any]` 当前复查计数：53 -> 38。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：457 -> 442。
- 未治理项及原因
  - 剩余动态类型集中在 model gate metric breakdown、training model gate、promotion decision、registry write gate、incumbent/challenger compare summary 和正式 promotion payload。
  - 暂停原因：这些位置直接决定模型晋级、registry 写入、rollback/promotion 留痕或 latest/history/manifest 追踪；继续治理需要单独 promotion formal contract 专项，不能为数字清零机械替换。

### `trading_policy_service.py` diagnostics-only 局部容器类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TradingPolicy 正式 `target_position`、`out_signals`、stop-loss、gross exposure、cash deployment、订单、仓位或资金语义的前提下，收窄三个 diagnostics-only 局部容器的动态类型边界。
- 治理内容
  - 将 `pre_policy_signals` 从 `list[dict[str, Any]]` 收敛为 `list[JsonDict]`，只影响 `out_diag["pre_policy_signals"]` 读板快照。
  - 将 `reserve_release_diag` 从显式动态 dict 收敛为 `JsonDict`，保留 `budgets["reserve_release"] = dict(reserve_release_diag)` 边界测试锁定语句。
  - 将 `carry_forward_age_details` 从 `list[dict[str, Any]]` 收敛为 `list[JsonDict]`，只用于 carry-forward aging diagnostics。
  - mypy 连带暴露 carry-forward aging 统计中 `object` 直接 `int()` 的读取问题；已改为既有 `_safe_int()`，不改变字段、计数或诊断含义。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_policy_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_policy_service.py` 通过。
  - Docker/app：TradingPolicy service / cash deployment targeted `pytest --no-cov` 通过，56 passed。
  - Docker/app：light formal boundary / raw intent preservation / downstream inventory targeted `pytest --no-cov` 通过，43 passed。
- 影响面确认
  - 数据源：仅内存态 policy diagnostics、pre-policy signal readout、reserve release diagnostics、carry-forward age diagnostics；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：TradingPolicy diagnostics-only readout。
  - 消费者：TradingPolicy tests、cash deployment tests、light formal boundary guard、raw intent preservation、downstream inventory guard。
  - 不改变 `apply_trading_policy()` 主入口、`signals` 入参、`out_signals` 返回、`target_position` 写入、stop-loss、gross exposure cap、cash deployment、订单、仓位、资金、scheduler 消费或训练 reward/observation/action。
- 当前效果
  - `trading_policy_service.py` 显式 `dict[str, Any]` 当前复查计数：23 -> 20。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：442 -> 439。
- 未治理项及原因
  - 剩余动态类型集中在 `derive_policy_params()` 公开入口、`apply_trading_policy()` 正式主入口、stop-loss 正式路径、gross exposure/cash deployment helper、最终 adjusted signals 和 policy diagnostics 主契约。
  - 暂停原因：这些位置直接影响正式 TradingPolicy 决策、目标仓位、订单下游或公开消费者；继续治理需要单独 TradingPolicy formal contract 专项，不能为数字清零机械替换。

### `trading_policy_service.py` diagnostics helper / budget preview 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TradingPolicy 正式输入输出、target_position、stop-loss、gross exposure、cash deployment、订单、仓位、资金或 scheduler 消费语义的前提下，继续收窄 diagnostics helper 和预算 preview 的 JSON 外壳。
- 治理内容
  - 将 `derive_policy_params()` 的 diagnostics/config 返回壳收敛为 `JsonDict`，并将 market fact shadow advice 改为局部变量传递，避免从 `diag.get()` 反读为 `object`。
  - 将 stop-loss severity ladder 的局部列表收敛为 `list[JsonDict]`，并用 `_safe_float()` 读取动态数值字段。
  - 将 `_apply_hard_gross_exposure_cap()`、`_apply_exposure_entry_score_curve()` 的 diagnostics 返回壳收敛为 `JsonDict`。
  - 将 `cash_deployment_diag` 从显式动态 dict 收敛为 `JsonDict`。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_policy_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_policy_service.py` 通过。
  - Docker/app：TradingPolicy service、light formal boundary、raw intent preservation、cash deployment targeted `pytest --no-cov` 通过。
- 影响面确认
  - 数据源：仅内存态 policy diagnostics、market fact shadow advice、gross exposure cap diagnostics、score curve diagnostics、cash deployment diagnostics；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：TradingPolicy diagnostics helper / budget preview helper。
  - 消费者：TradingPolicy tests、light formal boundary guard、raw intent preservation、cash deployment tests。
  - 不改变 `apply_trading_policy()` 主入口、signals 入参、out_signals 返回、target_position 写入、stop-loss 行为、gross exposure cap 行为、cash deployment 行为、订单、仓位、资金、scheduler 消费或训练 reward/observation/action。
- 当前效果
  - `trading_policy_service.py` 显式 `dict[str, Any]` 当前复查计数：20 -> 11。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：313 -> 305。
- 未治理项及原因
  - 剩余动态类型集中在 `derive_policy_params()` 的公开输入、`apply_trading_policy()` 正式主入口签名、`out_diag` 主诊断契约、`stop_loss_diag` 主行为诊断容器和 `out_signals` 正式返回。
  - 暂停原因：这些位置直接构成 TradingPolicy 正式消费者契约和 adjusted signals 输出；继续治理需要单独 TradingPolicy formal input/output contract 专项，不能作为低风险 diagnostics 壳层批次顺手改。

### `rl_serving_runtime.py` registry / manifest bundle 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL serving 模型预测、observation 构造、action 解析、target rows、正式 incumbent registry 消费或模型 latest/history/manifest 语义的前提下，收窄 registry / manifest / serving bundle 的 JSON 外壳。
- 治理内容
  - 将 serving bundle cache、JSON 读取、incumbent entry、observation contract、signature validation summary、portfolio context sanitize 等边界收敛为 `JsonDict` / `Mapping[str, object]`。
  - 将 serving bundle clone 改为使用 `_as_dict()` / `_list_or_empty()` 显式复制子 payload，避免对 `object` 直接 `dict()` / `list()`。
  - 将 observation `feature_group_counts` 的读取改为 `_safe_int_or_default()`，保持既有开关推断语义。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_serving_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_serving_runtime.py` 通过。
  - Docker/app：RL serving runtime / serving switch / serving switch tail targeted `pytest --no-cov` 通过，45 passed。
- 影响面确认
  - 数据源：仅本地 registry / manifest 读取后的内存态 bundle 副本、signature summary、portfolio context guard；本批不写 registry，不切 latest，不写模型产物。
  - 生产者：RL serving runtime 的 bundle loader、signature validator、portfolio context guard。
  - 消费者：RL serving runtime tests、trading plan RL serving switch tests、tail tests。
  - 不改变 model predict、observation vector、action space、target_position 行生成、formal incumbent 读取、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `rl_serving_runtime.py` 显式 `dict[str, Any]` 当前复查计数：27 -> 16。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：305 -> 294。
- 未治理项及原因
  - 剩余动态类型集中在 DataFrame 输入克隆、distribution risk feature attach、formal schema validation、`_load_serving_bundle()` 主返回、runtime env/predict 主链、`predict_trader_rl_target_rows()` 正式输入输出和 rows。
  - 暂停原因：这些位置直接连接模型预测、env live state、target rows 与正式 trading plan RL serving 消费；继续治理需要单独 RL serving formal input/output contract 专项，不能作为低风险 bundle 壳层批次顺手改。

### `trader_rl_serving.py` / `rl_training_runtime_seat_env.py` readout 合批类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 按“并行只读盘点 + 主线程单点写入 + Docker/app 合批验证”的加速模式，继续治理两个低风险 readout / summary 类型边界。
- 治理内容
  - `trading_plan_generation_service_trader_rl_serving.py`：将 learning-intent readonly / shadow sample map 从显式 `dict[str, Any]` 收敛为既有 `JsonDict`，不改 RL serving 正式 signals、row bucket、manifest、positions 或 research flags。
  - `rl_training_runtime_seat_env.py`：将 episode buy/sell/bucket/risk/cash summary helper、`get_performance_metrics()` 和 runtime risk manager state summary 收敛为 `JsonDict`。
  - 新增 `_safe_int_default()`，只用于 performance metrics JSON 读取时的显式整数收窄，避免在 `JsonDict` 的 `object` 上直接 `int()`；不改变指标字段、公式或默认值。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py zservices/training/rl_training_runtime_seat_env.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py zservices/training/rl_training_runtime_seat_env.py` 通过。
  - Docker/app：RL serving switch / tail / runtime targeted `pytest --no-cov` 通过，45 passed。
  - Docker/app：SeatPortfolioEnv targeted `pytest --no-cov` 通过，49 passed。
- 影响面确认
  - 数据源：仅内存态 learning-intent sample readout、episode performance metrics、risk manager runtime summary；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：trader RL serving diagnostics、SeatPortfolioEnv episode metrics readout。
  - 消费者：RL serving switch/tail/runtime tests、SeatPortfolioEnv 环境测试和下游只读 metrics readout。
  - 不改变 trading plan 正式 signals、target_position、订单、仓位、资金、scheduler 消费，也不改变 RL `step/reset/observation/action/reward`、model latest/history/manifest 或 registry 写入。
- 当前效果
  - `trading_plan_generation_service_trader_rl_serving.py` 显式 `dict[str, Any]` 当前复查计数：18 -> 16。
  - `rl_training_runtime_seat_env.py` 显式 `dict[str, Any]` 当前复查计数：53 -> 37。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：439 -> 421。
- 未治理项及原因
  - `trader_rl_serving.py` 剩余动态类型集中在正式 `predict_trader_rl_target_rows()` / `build_trader_signals_from_rl_serving()` I/O、selected row buckets、formal signals 主构造和正式消费者边界。
  - `rl_training_runtime_seat_env.py` 剩余动态类型集中在 env 初始化配置、risk params、symbol views、reset/step info、trade request/action plan 与训练状态机边界。
  - 暂停原因：这些位置直接影响正式 trading-plan RL serving 消费或 RL env 状态机；继续治理需要单独 formal contract / env step contract 专项，不能为数字清零机械替换。

### `order_builder.py` / `held_action_helpers.py` 订单诊断与 H3 handoff 尾部类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变下单公式、seat budget、risk hard limits、rebalance scheduler、H3 formal apply 条件或正式交易计划语义的前提下，继续收窄两个交易计划辅助模块的尾部 JSON 类型边界。
- 治理内容
  - `trading_plan_generation_service_order_builder.py`：将内部 `diag`、`signals_for_orders`、`capped_for_sched` 从显式 `dict[str, Any]` 收敛为 `JsonDict` / `dict[str, JsonDict]`。
  - `trading_plan_generation_service_order_builder.py`：mypy 连带暴露多个 JSON `object` 直接 `int()` / `float()` / 下标写入位置；已改用既有 `_safe_int_default()`、`_safe_float_default()`、`_dict_or_empty()` 显式收窄。
  - `trading_plan_generation_service_held_action_helpers.py`：将 H3 formal owner handoff runtime summary、H3 candidate infer/helper、auto candidate、formal apply contract、attached rows 和 summary 收敛为 `JsonDict` / `JsonRows` / `Mapping[str, object]`。
  - `trading_plan_generation_service_held_action_helpers.py`：将 H3 summary 中 `source_refs`、`open_items`、`closed_item_count` 等 JSON 读取改为既有 helper 显式收窄。
  - `trading_plan_generation_service_held_action_helpers.py`：将 held-add experiment full plan 的 `market_env_metadata`、`stock_selection_metadata`、`rl_runtime_metadata` 入参从显式动态 dict 收敛为只读 `Mapping[str, object]`，与 `build_plan_metadata()` 既有契约对齐。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_held_action_helpers.py` 通过。
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_held_action_helpers.py zservices/trading/trading_plan_generation_shared.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_held_action_helpers.py` 通过。
  - Docker/app：order builder / H3 evidence targeted `pytest --no-cov` 通过，51 passed。
  - Docker/app：downstream inventory / raw intent / light formal boundary targeted `pytest --no-cov` 通过，43 passed。
  - Docker/app：generate plan inputs / held-add full plan targeted `pytest --no-cov` 通过，72 passed。
- 影响面确认
  - 数据源：仅内存态订单构建 diagnostics、rebalance scheduler facts-only diag、H3 formal owner handoff runtime summary 与 signal row JSON 副本；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：OrderBuilder diagnostics、H3 handoff summary / signal row readout。
  - 消费者：订单构建测试、H3 evidence 测试、downstream inventory guard、raw intent preservation、light formal boundary guard。
  - 不改变订单生成、lot size、seat budget、risk permission、rebalance scheduler 生效条件、H3 formal apply 条件、target_position、资金、仓位、scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_order_builder.py` 显式 `dict[str, Any]` 当前复查计数：7 -> 4。
  - `trading_plan_generation_service_held_action_helpers.py` 显式 `dict[str, Any]` 当前复查计数：15 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：421 -> 403。
- 未治理项及原因
  - `order_builder.py` 剩余动态类型集中在正式公开入参 `portfolio/signals/seat_state_snapshot/risk_hard_limits`，直接承载订单、仓位、资金和风控输入；继续治理需要单独设计正式 OrderBuilder input contract。
  - `held_action_helpers.py` 当前已无显式 `dict[str, Any]`；后续不建议继续为统计数字改 H3 / held-add 行为字段。
  - 试探性将 `trading_plan_generation_service_generate.py` 纳入 mypy 时暴露大量该主编排文件自身历史动态契约问题；已不混入本批，后续需要单独做 `generate.py` 主编排接口契约专项。

### `generate.py` 主编排 JSON 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式计划生成、订单、仓位、资金、scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest 的前提下，收窄 `generate.py` 主编排里仍属于本地 JSON/readout 外壳的显式动态类型。
- 治理内容
  - 新增并复用局部 `JsonDict = dict[str, object]` 与 `SignalsBySymbol = dict[str, JsonDict]`。
  - 将 reentry governance、TradingPolicy、Position Sizing / ExitPolicy、canonical order-builder plan inputs 的 helper 壳层入参与返回从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `JsonDict` / `SignalsBySymbol`。
  - 将主循环中的 `payload`、`team_signals`、`team_diagnostics`、`governance`、`excluded_info`、`snapshot`、`snapshot_universe_exclusions`、local preflight diag、per-trader diagnostics/history cache、held-add/governed artifact 本地变量收敛为 JSON-like 类型别名。
- 验证结果
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py` 通过。
  - Docker/app：generate plan inputs、position sizing / rebalance scheduler、raw intent、light formal boundary、trading plan evidence targeted `pytest` 通过。
  - Docker/app：`git diff --check` 通过；仅出现仓库既有 CRLF/LF 提示。
- 影响面确认
  - 数据源：仅内存态 generation payload、diagnostics、artifact JSON 壳变量；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：`generate_trading_plan_for_date()` 主编排及其既有 shared/helper 返回。
  - 消费者：正式 `trading_plan_generation_service` facade、generate plan inputs tests、position sizing / rebalance scheduler tests、raw intent / light formal boundary / evidence tests。
  - 不改变正式计划 artifact 字段、订单生成、risk hard limits、Team Signals 正常路径、Position Sizing 正常路径、held-add/governed artifact 生成条件、scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_generate.py` 显式 `dict[str, Any]` 当前复查计数：47 -> 2。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：403 -> 358。
- 未治理项及原因
  - 剩余 2 处是正式入口参数 `plan_inputs` 与 `policy_config_override`；它们连接正式计划输入契约和策略覆盖契约，不在轻量 JSON 外壳批次里顺手改。
  - 本批不把 `generate.py` 全文件 mypy 作为通过口径；此前 no-write 试探已确认该文件仍有主编排历史动态类型红灯，后续要按正式生成主编排契约专项单独设计。

### `trading_plan_offline_evaluation_service.py` paper replay / tuning adapter 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变离线评估、paper replay 订单执行、账户 ledger 写入条件、现金/持仓计算、TradingPolicy 调参公式或正式 scheduler 消费语义的前提下，收窄 offline-eval 的 JSON 外壳类型边界。
- 治理内容
  - 将 official order based paper replay 的 `execution_meta_by_date`、portfolio/trade/order/blocked order history 从显式动态 dict 收敛为 `Mapping[str, object]` / `JsonDict` / `JsonRows`。
  - 将 `_append_paper_trade_fills_to_account_ledger()` 的 trade history、owner snapshot、epoch、ledger fill payload、guard preview 与返回 readout 收敛为 `Sequence[Mapping[str, object]]` / `JsonDict` / `JsonRows`。
  - 将 trading policy tuning override helper 与 `ReplaySignalsWithTradingPolicyStrategy` 离线回放适配器的输入、内部 signals/market map、输出 rows 收敛为 `Mapping[str, object]` / `JsonDict` / `JsonRows`。
  - 将 mypy 暴露的 `object` 直接 `float()` 读取改为既有 `_float_or_none()` 显式收窄；默认值、上下限和计算公式保持不变。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_offline_evaluation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_offline_evaluation_service.py` 通过。
  - Docker/app：paper fill / offline eval / tuning report / cost model / zero target replay targeted `pytest --no-cov` 通过，30 passed。
  - Docker/app：`git diff --check` 通过；仅出现仓库既有 CRLF/LF 提示。
- 影响面确认
  - 数据源：仅内存态 replay/report/tuning adapter JSON payload；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：offline-eval paper replay、account ledger fill append readout、TradingPolicy tuning adapter。
  - 消费者：paper trading fill ingest tests、offline eval service tests、trading policy tuning report tests、cost model tests、zero target replay tests。
  - 不改变订单执行公式、ledger 事件 ID 生成、seat cash/position guard、TradingPolicy apply 调用条件、调参参数公式、正式交易计划、scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_offline_evaluation_service.py` 显式 `dict[str, Any]` 当前复查计数：27 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：294 -> 267。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`；后续不建议为了统计数字继续重写离线评估的业务字段或交易回放公式。
  - zservices 剩余动态类型集中在 RL step/env 状态机、正式 TradingPolicy 输入输出、trading plan generation facade、position sizing / order builder 正式输入、RL serving formal I/O 等边界；这些需要继续按专项评估，不能机械替换。

### `position_sizing.py` facts-only overlay/readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 `_apply_position_sizing_to_signals()` 正式仓位主函数签名、signals 输出、仓位上限、Bayes/Kelly 行为、market-regime cap 行为或正式交易计划语义的前提下，收窄 Position Sizing 顶部 facts-only helper 的 JSON 类型边界。
- 治理内容
  - 增加 `JsonRows` 别名，并将 `_dict_or_empty()`、market breadth / price overlay facts、price overlay flags、learning-intent successor readonly outputs、learning-intent guard readout、JSON loader、market-regime cap readout、Bayes horizon selector 等边界收敛为 `JsonDict` / `JsonRows` / `Mapping[str, object]`。
  - 将 market-index risk facts、ready horizons、max-age、bucket edges、blocked reasons 等 JSON 子字段读取改为先 `_dict_or_empty()` / `_list_or_empty()` / `_try_float()` 显式收窄，再转换为 `dict/list/int/float`。
  - 保持原阈值、原默认值、原分支和原输出字段不变；本批只是让只读 facts/readout payload 不再继续扩散 `Any`。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py` 通过。
  - Docker/app：position sizing boundary / posterior stale guard / order builder / generate plan inputs targeted `pytest --no-cov` 通过，93 passed。
  - Docker/app：`git diff --check` 通过；仅出现仓库既有 CRLF/LF 提示。
- 影响面确认
  - 数据源：仅本地 facts/readout JSON 的内存态读取与复制；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：Position Sizing market breadth/price overlay helper、learning-intent readonly helper、market-regime cap facts helper。
  - 消费者：Position Sizing boundary tests、posterior stale guard tests、order builder tests、generate plan inputs tests。
  - 不改变正式 `_apply_position_sizing_to_signals()` 输入输出契约、target_position、仓位 cap、Bayes/Kelly 生效条件、market-regime cap 生效条件、订单、资金、仓位、scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service_position_sizing.py` 显式 `dict[str, Any]` 当前复查计数：32 -> 17。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：267 -> 252。
- 未治理项及原因
  - 剩余 17 处集中在 `_apply_position_sizing_to_signals()` 正式主函数的 `signals/vol_evidence/calibration/posterior/mode_policy` 输入、`diag/out_signals/per_symbol` 输出和 Bayes overlay 中间态。
  - 暂停原因：这些位置直接承载正式仓位调整和交易计划 signals 输出；继续治理需要单独 Position Sizing formal input/output contract 专项，不能作为 facts-only helper 批次顺手改。

### `trading_plan_generation_service.py` facade wrapper 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式交易计划生成、runtime 依赖绑定、订单构建、Position Sizing、Team Signals、RL serving switch、scheduler 消费或 monkeypatch surface 的前提下，收窄 canonical facade wrapper 的 JSON 外壳类型。
- 治理内容
  - 新增 `SignalsBySymbol = dict[str, JsonDict]`，并将 RL serving 预测 wrapper、portfolio snapshot wrapper、order builder wrapper、trader signal wrapper、team signal wrapper、public `generate_trading_plan_for_date()`、`TeamDecisionCoordinator.build_team_signals()` 的边界收敛为 `JsonDict` / `SignalsBySymbol` / `Mapping[str, object]`。
  - 对下沉模块调用保持显式 `dict(...)` / `{symbol: dict(row)}` 复制，确保模块实现仍收到普通 dict，不改变运行时行为和 monkeypatch 兼容。
  - 保留 `_apply_position_sizing_to_signals()` 私有 wrapper 的正式仓位动态类型，不把仓位主链混入 facade wrapper 批次。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service.py` 通过。
  - Docker/app：runtime / order builder / rebalance orders / RL serving switch / RL serving tail targeted `pytest --no-cov` 通过，34 passed。
  - Docker/app：paper active policy / team default / Phase C reduce routing targeted `pytest --no-cov` 通过，18 passed。
- 影响面确认
  - 数据源：仅内存态 facade wrapper 入参/返回 payload；本批不下载、不迁移、不删除、不重算 runtime 数据。
  - 生产者：canonical `trading_plan_generation_service.py` facade。
  - 消费者：TradingPlanGenerationRuntime、订单构建测试、paper active policy、team default、RL serving switch/tail、Phase C reduce routing。
  - 不改变下沉模块实现、正式 trading plan artifact、target_position、订单、仓位、资金、scheduler 消费、训练 reward/observation/action 或模型 latest/history/manifest。
- 当前效果
  - `trading_plan_generation_service.py` 显式 `dict[str, Any]` 当前复查计数：44 -> 6。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：252 -> 214。
- 未治理项及原因
  - 剩余 6 行集中在 `_apply_position_sizing_to_signals()` 私有 wrapper 的正式仓位输入输出。
  - 暂停原因：该 wrapper 直接连接 Position Sizing 正式主函数；继续治理需要和 Position Sizing formal input/output contract 一起设计，不能作为 facade 外壳批次顺手改。

### `rl_training_runtime_incumbent.py` incumbent helper 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 incumbent 选择优先级、formal eligibility、forced continue、bootstrap decision、shadow reset policy、registry/current 优先级或模型 latest/history/manifest 语义的前提下，收窄 incumbent helper 的 JSON 类型边界。
- 治理内容
  - 将 incumbent 相关 Protocol、fallback compare guard、candidate formal eligibility、summary merge / manifest extraction、candidate hydration、incumbent resolution、forced continue、bootstrap decision、bootstrap replace guard、shadow reset policy 的外壳收敛为 `JsonDict` / `JsonRows` / `Mapping[str, object]`。
  - 将 metadata、manifest summary、compare weights、forced signature 等 JSON 子字段读取改为 `_dict_or_empty()` / `_coerce_float_or_none()` 显式收窄，避免在 `object` 上直接 `dict()` 或把动态 object 传入 compare weights。
  - 保持 registry current 优先、fallback best eligibility、signature match、diagnostic-only fallback、shadow reset trigger 和 bootstrap retired 语义不变。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_incumbent.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_incumbent.py` 通过。
  - Docker/app：RL runtime / runtime runs / eval alignment bridge targeted `pytest --no-cov` 通过，180 passed。
  - Docker/app：`git diff --check` 通过；仅出现仓库既有 CRLF/LF 提示。
- 影响面确认
  - 数据源：仅内存态 registry/manifest/candidate/history JSON 读取与复制；本批不写 registry，不切 latest，不写模型产物，不迁移 runtime 数据。
  - 生产者：RL incumbent helper、runtime incumbent runtime helpers。
  - 消费者：RL runtime tests、runtime runs tests、eval alignment bridge tests、replay model gate 工具只读入口。
  - 不改变训练 reward/observation/action、模型训练、promotion decision、registry write gate、model latest/history/manifest、scheduler 消费、订单、仓位或资金。
- 当前效果
  - `rl_training_runtime_incumbent.py` 显式 `dict[str, Any]` 当前复查计数：29 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：214 -> 185。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`；后续不建议继续为统计数字改 incumbent 选择规则或 shadow reset 行为。
  - 剩余热点集中在 `rl_training_runtime_seat_env.py`、`rl_training_runtime.py`、`rl_training_runtime_step_helpers.py`、`rl_training_runtime_promotion.py`、RL serving formal I/O 和 Position Sizing formal I/O；这些需要逐个专项区分 readout/helper 与正式状态机。

### `rl_training_runtime_promotion.py` promotion gate 外壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 promotion decision、model gate、drawdown compensation、business advisory、observation schema lifecycle guard、registry write gate 或 legacy release gate alias 语义的前提下，收窄 promotion helper 的 JSON 外壳类型。
- 治理内容
  - 将 promotion/model-gate 相关 helper 的外壳收敛为 `JsonDict` / `Mapping[str, object]`，包括 compare config/formula、eval compare summary、drawdown gate、model gate profile/breakdown、business advisory、training model gate、promotion decision、schema lifecycle guard、registry write gate 和 legacy release gate alias。
  - 将 `drawdown_gate` 局部容器收敛为 `JsonDict`。
  - 将原先对动态 object 的 `float()`、`dict()`、`list()` 读取改为既有 `_safe_float()` / `_as_dict()` / `_list_or_empty()`。
  - 保持 promoted 判断、hard failure reasons、diagnostic flags、registry write allowed/blocked 条件、drawdown compensation 公式和阈值不变。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_promotion.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_promotion.py` 通过。
  - Docker/app：RL runtime / model gate extracted / eval alignment bridge targeted `pytest --no-cov` 通过，119 passed。
  - Docker/app：`git diff --check` 通过；仅出现仓库既有 CRLF/LF 提示。
- 影响面确认
  - 数据源：仅内存态 promotion / model gate / registry gate JSON 读取与复制；本批不写 registry，不切 latest，不写模型产物，不迁移 runtime 数据。
  - 生产者：RL promotion helper、model gate helper、registry write gate helper。
  - 消费者：RL runtime tests、model gate extracted tests、eval alignment bridge tests、replay model gate 工具只读入口。
  - 不改变训练 reward/observation/action、模型训练、promotion decision 业务规则、registry write gate 规则、model latest/history/manifest、scheduler 消费、订单、仓位或资金。
- 当前效果
  - `rl_training_runtime_promotion.py` 显式 `dict[str, Any]` 当前复查计数：21 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：185 -> 164。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`；后续不建议继续为统计数字改 promotion gate、registry gate 或 drawdown compensation 业务规则。
  - 剩余热点集中在 RL env / step 状态机、正式 runtime metadata、RL serving formal I/O、Position Sizing formal I/O 和 TradingPolicy formal I/O；后续仍需按专项先做 no-write 风险分层。

### `rl_training_runtime_step_helpers.py` step info / buy execution result 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 `SeatPortfolioEnv.step()` 动作解释、买卖执行、手续费、reward、observation 或 reset 语义的前提下，收窄 step helper 的结果/readout 类型边界。
- 治理内容
  - 新增局部 `JsonDict` 和 `BuyExecutionResult`，将 `execute_buy_requests()` 的固定返回 payload 从泛化 `dict[str, Any]` 收敛为明确字段类型。
  - 将 `build_step_info_payload()` 的返回值与局部 `info` 容器收敛为 `JsonDict`。
  - 保持 `buy_requests`、`sell_requests`、`slot_action_plans`、`trades`、risk pressure、reward candidate shaping 等正式训练输入/状态结构不变。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_step_helpers.py zservices/training/rl_training_runtime_seat_env.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_step_helpers.py zservices/training/rl_training_runtime_seat_env.py` 通过。
  - Docker/app：`tests/zservices/training/test_rl_training_runtime_env.py` targeted `pytest --no-cov` 通过，8 passed。
  - Docker/app：`git diff --check` 通过；仅出现仓库既有 CRLF/LF 提示。
- 影响面确认
  - 数据源：无外部数据源变化；仅 step helper 内存返回 payload 类型标注收窄。
  - 生产者：`rl_training_runtime_step_helpers.py`。
  - 消费者：`rl_training_runtime_seat_env.py` 的 `step()` 编排与训练环境测试。
  - 不改变训练 reward/observation/action、买卖执行顺序、成交数量、费用、episode metrics、模型 latest/history/manifest、scheduler 消费、订单、仓位或资金。
- 当前效果
  - `rl_training_runtime_step_helpers.py` 显式 `dict[str, Any]` 当前复查计数：25 -> 22。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：150。
- 未治理项及原因
  - 剩余显式 `dict[str, Any]` 多位于动作请求、交易记录、risk pressure、reward candidate shaping 和正式 step 输入/状态结构。
  - 暂停原因：这些结构会影响训练动作、模拟成交、reward 或 env 状态机；后续若治理，应单独做 env step/info contract 专项，不能按数字清零机械改。

### `rl_training_runtime.py` seat shadow facade 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 seat shadow observation、learning-fields shadow artifact、env 构造、observation contract、模型预测或 artifact 字段语义的前提下，对齐 `rl_training_runtime.py` 外层 facade 与底层 shadow helper 的既有类型契约。
- 治理内容
  - 将 `_build_latest_seat_shadow_observation()` 的 `risk_params_override`、`fundamental_config` 从 `dict[str, Any] | None` 收敛为既有 `JsonDict | None`。
  - 将 `_build_learning_fields_shadow_artifact()` 的 `risk_params_override`、`fundamental_config` 收敛为 `JsonDict | None`，返回值收敛为 `JsonDict`。
  - 保持底层 `rl_training_runtime_shadow_helpers.py` 已有 `JsonDict` 契约、payload 字段、artifact 写盘路径和 shadow observation 构建逻辑不变。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime.py zservices/training/rl_training_runtime_shadow_helpers.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime.py zservices/training/rl_training_runtime_shadow_helpers.py` 通过。
  - Docker/app：seat shadow / learning-fields shadow targeted `pytest --no-cov` 通过，3 passed。
  - Docker/app：`git diff --check` 通过；仅出现仓库既有 CRLF/LF 提示。
- 影响面确认
  - 数据源：无外部数据源变化；仅外层 wrapper 类型口径对齐到底层 shadow helper。
  - 生产者：`rl_training_runtime.py` shadow facade、`rl_training_runtime_shadow_helpers.py`。
  - 消费者：seat shadow observation 测试、learning-fields shadow artifact 测试、RL training runtime runs shadow manifest 测试。
  - 不改变训练 reward/observation/action、模型训练、incumbent/registry、promotion decision、model latest/history/manifest、scheduler 消费、订单、仓位或资金。
- 当前效果
  - `rl_training_runtime.py` 显式 `dict[str, Any]` 当前复查计数：18 -> 13。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：145。
- 未治理项及原因
  - 剩余 13 行集中在 `_resolve_incumbent_candidate()`、`_select_algo()`、`TraderRLTrainingRunManifest` 和 `run_scheduled_trader_rl_training_job()`。
  - 暂停原因：这些分别涉及 incumbent/registry fallback、训练算法与 override、正式 run manifest schema、训练主入口返回；继续治理必须单独做 manifest/algo/runtime contract 专项，不能并入 shadow facade 批次。

### `rl_training_runtime_seat_env.py` cash/risk response diagnostics 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 `SeatPortfolioEnv` 动作解释、风险压力生成、reward、买卖执行、reset/step 返回契约或 episode metrics 的前提下，继续收窄 cash/risk response 诊断记录入口类型边界。
- 治理内容
  - 将 `_record_cash_reserve_diagnostic()` 的 `controls` 从 `dict[str, Any] | None` 收敛为本文件既有 `JsonDict | None`。
  - 将 `_record_risk_response_from_pressure_summary()` 的 `risk_pressure_summary` 从 `dict[str, Any]` 收敛为 `JsonDict`。
  - 保持底层 diagnostics helper 既有 `Mapping[str, object]` 契约、诊断统计字段和 risk response 汇总口径不变。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_seat_env.py zservices/training/rl_training_runtime_step_helpers.py zservices/training/rl_training_runtime_diagnostics_helpers.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_seat_env.py zservices/training/rl_training_runtime_step_helpers.py zservices/training/rl_training_runtime_diagnostics_helpers.py` 通过。
  - Docker/app：cash reserve / buy/sell/bucket diagnostics targeted `pytest --no-cov` 通过，5 passed。
- 影响面确认
  - 数据源：无外部数据源变化；仅 env 内存诊断记录入口类型标注收窄。
  - 生产者：`rl_training_runtime_seat_env.py`。
  - 消费者：`rl_training_runtime_step_helpers.py` 触发的 cash/risk diagnostics、训练环境 diagnostics 测试。
  - 不改变训练 reward/observation/action、risk pressure 计算、买卖执行、episode metrics、模型 latest/history/manifest、scheduler 消费、订单、仓位或资金。
- 当前效果
  - `rl_training_runtime_seat_env.py` 显式 `dict[str, Any]` 当前复查计数：37 -> 35。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：143。
- 未治理项及原因
  - 剩余命中集中在 env 初始化配置、symbol view、tradability snapshot、risk params、reset/step、trade/action request 和 risk pressure 状态机。
  - 暂停原因：这些结构会影响训练状态机、动作解释、交易模拟、风险信号或正式 reset/step 契约；后续必须单独做 env contract 专项，不能按统计数字清零。

### `trading_plan_generation_service_trader_rl_serving.py` RL serving signals/readout 返回别名专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL incumbent serving、正式 per-trader signals 字段、rank-based effective score wiring、candidate pollution check 或 trading plan 消费语义的前提下，对齐本模块已有 `SignalsBySymbol` / `JsonDict` 类型别名。
- 治理内容
  - 将 `build_trader_signals_from_rl_serving()` 和 `try_build_trader_signals_from_rl_serving()` 的返回值从泛化 `tuple[dict[str, dict[str, Any]], dict[str, Any]]` 收敛为 `tuple[SignalsBySymbol, JsonDict]`。
  - 将局部 `signals` 标注对齐为 `SignalsBySymbol`，将 `out_diag` 标注为 `JsonDict`。
  - 保持 `predict_trader_rl_target_rows()`、runtime rows、正式 signals 输入、portfolio context、owned positions 和 research flags 的动态边界不变。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py` 通过。
  - Docker/app：RL serving switch targeted `pytest --no-cov` 通过，17 passed。
- 影响面确认
  - 数据源：无外部数据源变化；仅 RL serving plan adapter 的返回类型标注对齐既有别名。
  - 生产者：`trading_plan_generation_service_trader_rl_serving.py`。
  - 消费者：trading plan generation RL serving switch tests、tail tests、team signals downstream diagnostics。
  - 不改变正式 target_position、action_hint、signal_action、orders、positions、reward、observation、action_space、训练 label、模型 latest/history/manifest、scheduler 消费、订单、仓位或资金。
- 当前效果
  - `trading_plan_generation_service_trader_rl_serving.py` 显式 `dict[str, Any]` 当前复查计数：16 -> 13。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：140。
- 未治理项及原因
  - 剩余命中集中在 `predict_trader_rl_target_rows()` wrapper、正式 serving 输入、runtime rows 分类、formal signals 输入输出兼容边界。
  - no-write 试探确认：把 runtime row / symbol_to_df / formal signal 输入直接收窄为 `object` 会牵出大量字段读取类型错误，说明它们不是 diagnostics-only；后续若治理，应单独做 RL serving formal row/signal contract 专项。

### `position_sizing.py` diagnostics 返回壳 no-write 复核（2026-07-08，北京时间）

- 我们想做什么
  - 复核 `trading_plan_generation_service_position_sizing.py` 剩余 `dict[str, Any]` 是否还有可作为轻量壳治理的 facts-only diagnostics/readout 边界。
- 复核结论
  - `_apply_position_sizing_to_signals()` 的 diagnostics 返回看起来像可收窄为 `JsonDict`，但 no-write/临时 mypy 试探显示，内部大量嵌套 diagnostics 子块仍以可变 `dict[str, Any]` 方式被写入。
  - 直接把顶层 `diag` 改为 `JsonDict` 会牵出多处嵌套 object 索引/赋值问题；继续修需要逐个定义 diagnostics 子契约。
- 验证结果
  - 临时试探已撤回，代码保持原状态。
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py` 通过。
- 暂停原因
  - 本文件连接正式 Position Sizing 主函数，影响 target_position、Bayes/Kelly、market-regime cap、posterior/calibration 和正式交易计划行为。
  - 后续若治理，应单独做 Position Sizing diagnostics contract 专项，先定义 `diag["inputs"]`、`diag["constraints"]`、`diag["per_symbol"]`、overlay/posterior 子块契约并配套 targeted tests；不能作为轻量数字清零项推进。

### `rl_serving_runtime.py` observation schema / live prediction readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 serving bundle、registry/manifest 读取、模型加载、模型 predict、target rows、正式 trading-plan 消费语义的前提下，收窄 observation schema 校验与 live prediction readout 的类型边界。
- 治理内容
  - 新增局部 `JsonRows`，将 `_predict_live_target_position_ratios()` 的返回值收敛为 `JsonDict`，局部 `slot_rows` 收敛为 `JsonRows`。
  - 将 `_validate_formal_serving_observation_schema()` 的 `signature_summary` 对齐为既有 `JsonDict`。
  - 将 diagnostics 中 `observation_feature_count` 的读取从直接 `int(object)` 改为既有 `_safe_int_or_default()` 显式收窄。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_serving_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_serving_runtime.py` 通过。
  - Docker/app：RL serving / trading-plan RL serving switch targeted `pytest --no-cov` 通过，45 passed。
- 影响面确认
  - 数据源：无外部数据源变化；仅 serving runtime 内部 readout/schema helper 类型标注和诊断数值读取收窄。
  - 生产者：`rl_serving_runtime.py`。
  - 消费者：RL serving runtime tests、trading-plan RL serving switch tests、tail tests。
  - 不改变 serving bundle cache、registry current、manifest、模型 artifact、observation vector、predict action、target rows、正式 trading plan signals、订单、仓位或资金。
- 当前效果
  - `rl_serving_runtime.py` 显式 `dict[str, Any]` 当前复查计数：16 -> 12。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：137。
- 未治理项及原因
  - 剩余命中集中在 symbol dataframe clone / distribution-risk feature attach、serving bundle、runtime env、model prediction、formal target rows 输入输出。
  - 暂停原因：这些直接连接 registry/manifest/model predict/target rows 正式 serving 边界；后续应单独做 RL serving bundle / target row contract 专项，不能作为 readout 壳批次继续推进。

### `trading_policy_service.py` derive policy evidence 入参类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TradingPolicy 正式现金部署、止损、gross exposure、target/out_signals、订单、仓位或资金语义的前提下，收窄 `derive_policy_params()` 的只读 market evidence 入参边界。
- 治理内容
  - 将 `derive_policy_params()` 的 `market_env_evidence`、`market_regime_evidence` 从显式 `dict[str, Any] | None` 收敛为 `Mapping[str, object] | None`。
  - 保持 `policy_config_override`、`apply_trading_policy()` 正式入口、`out_diag`、`stop_loss_diag`、`out_signals` 等正式交易策略主链边界不变。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_policy_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_policy_service.py` 通过。
  - Docker/app：TradingPolicy targeted `pytest --no-cov` 通过，56 passed，1 warning。
- 当前效果
  - `trading_policy_service.py` 显式 `dict[str, Any]` 当前复查计数：12 -> 10。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：135。
- 未治理项及原因
  - 剩余 10 处集中在 `apply_trading_policy()` 正式入口、`policy_config_override`、`out_diag`、`stop_loss_diag`、`out_signals`。
  - 暂停原因：这些直接承载正式 TradingPolicy 输入输出、止损诊断和信号返回；后续若治理，应单独做 TradingPolicy formal contract 专项，不能作为轻量数字清零项推进。

### `trading_plan_generation_service.py` / `order_builder.py` wrapper 输入边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 按“并行只读盘点 + 主线程单点写入 + Docker/app 合批验证”的加速模式，收窄交易计划 facade wrapper 与 order builder 内部输入边界。
- 治理内容
  - `trading_plan_generation_service.py`：将 `_apply_position_sizing_to_signals()` 的 `signals`、`vol_evidence`、calibration/posterior/mode-policy evidence 入参从显式 `dict[str, Any]` 收敛为只读 `Mapping[str, object]` / `Mapping[str, Mapping[str, object]]`，返回收敛为既有 `SignalsBySymbol` / `JsonDict`。
  - `trading_plan_generation_service_order_builder.py`：将 `_build_executable_orders_from_signals()` 的 `portfolio`、`signals`、`seat_state_snapshot`、`risk_hard_limits` 从显式 `dict[str, Any]` 收敛为只读 `Mapping[str, object]` 边界。
  - order builder 中由类型收窄暴露的数值读取改用既有 `_safe_float_default()`，`risk_hard_limits.reasons` 改用既有 `_list_value()`，保持原默认值和诊断含义不变。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py` 通过。
  - Docker/app：order builder / rebalance / position sizing targeted `pytest --no-cov` 通过，56 passed，1 warning。
- 当前效果
  - `trading_plan_generation_service.py` 显式 `dict[str, Any]` 当前复查计数：6 -> 0。
  - `trading_plan_generation_service_order_builder.py` 显式 `dict[str, Any]` 当前复查计数：4 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：135 -> 125。
- 未治理项及原因
  - `trading_plan_generation_service_generate.py` 剩余 2 处入口参数看似轻量，但纳入 mypy 会暴露该主编排文件既有 120 个动态契约错误；已撤回试探，不混入本批。
  - 后续若治理 `generate.py`，应作为正式计划生成主编排 contract 专项，先定义 helper/runtime protocol，再逐段迁移；不能只为清掉 2 个计数改签名。

### `trading_plan_generation_service_trader_rl_serving.py` adapter JSON/readout 清零专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL incumbent serving、runtime target rows、正式 per-trader signals、rank-based effective score wiring、模型 registry/manifest 或正式 trading plan 消费语义的前提下，清理 RL serving adapter 外壳剩余显式 `dict[str, Any]`。
- 治理内容
  - 将 `predict_trader_rl_target_rows()` wrapper 返回值收敛为 `JsonDict`，并对非 Mapping 返回做空 payload 保底。
  - 将 `build_trader_signals_from_rl_serving()` / `try_build_trader_signals_from_rl_serving()` 的 `symbol_to_df`、`portfolio_context`、`owned_symbol_positions`、`research_experiment_flags` 入参收敛为只读 `Mapping` 边界。
  - 将 sells / held_keeps / held_buys / new_buys 分类 readout 列表收敛为 `JsonRows`，并用 `_float_or_default()` / `_as_json_dict()` 显式读取 runtime row 数值和嵌套快照。
  - 对 shadow summary builder 标注 `Callable[..., JsonDict]`，避免把 DataFrame 映射误收敛成 JSON。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py` 通过。
  - Docker/app：RL serving switch targeted `pytest --no-cov` 通过，17 passed，1 warning。
- 当前效果
  - `trading_plan_generation_service_trader_rl_serving.py` 显式 `dict[str, Any]` 当前复查计数：13 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：125 -> 112。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议为统计数字继续改正式 `target_position`、`action_hint`、`signal_action`、rank-based formal wiring 或 RL serving runtime target row 行为。

### `rl_serving_runtime.py` serving rows / diagnostics 返回壳类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 serving bundle、模型加载、env 构造、model.predict、observation contract、formal target rows 或 trading-plan 正式消费语义的前提下，收窄 `predict_trader_rl_target_rows()` 的公开返回/readout 壳。
- 治理内容
  - 将 `predict_trader_rl_target_rows()` 的 `portfolio_context`、`owned_symbol_positions`、`research_experiment_flags` 入参从显式 `dict[str, Any]` 收敛为只读 `Mapping`。
  - 将返回值从显式 `dict[str, Any]` 收敛为 `JsonDict`，将内部 `rows` 收敛为 `JsonRows`。
  - `owned_symbol_positions` 进入 live state 前复用既有 `_nested_mapping_dict()`，保持 nested JSON row 复制语义。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_serving_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_serving_runtime.py` 通过。
  - Docker/app：RL serving runtime / RL serving switch targeted `pytest --no-cov` 通过，45 passed，1 warning。
- 当前效果
  - `rl_serving_runtime.py` 显式 `dict[str, Any]` 当前复查计数：13 -> 8。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：112 -> 107。
- 未治理项及原因
  - 剩余 8 处集中在 `_clone_symbol_to_df_frames()`、distribution-risk candidate feature attach、serving bundle、runtime env、live state / model predict 输入。
  - 暂停原因：这些包含 pandas DataFrame、模型对象、env 对象和 formal serving bundle，不是纯 JSON/readout 边界；后续若治理，应单独做 RL serving bundle / DataFrame frames protocol 专项。

### `rl_training_runtime.py` incumbent / algo / manifest 外壳类型边界清零专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 incumbent 选择优先级、fallback 规则、算法默认参数、algo override 规则、manifest 写盘字段、训练主入口返回字段或模型 latest/history/manifest 语义的前提下，清理 `rl_training_runtime.py` 剩余显式 `dict[str, Any]`。
- 治理内容
  - 将 `_resolve_incumbent_candidate()` facade 入参从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]`，返回对齐底层 helper 的 `JsonDict | None`。
  - 将 `_select_algo()` 的 `meta` 收敛为 `MutableMapping[str, object] | None`，返回 algo config 收敛为 `JsonDict`；保留对 `meta` 的原地写入语义。
  - 将 `TraderRLTrainingRunManifest` 中 `stages`、`selection`、`strategy_registry_snapshot`、`metrics`、`metadata`、`warm_start` 对齐为 `JsonDict`，与 finalization helper protocol 保持一致。
  - 将 `run_scheduled_trader_rl_training_job()` 的 `extra_metadata` 收敛为只读 `Mapping[str, object] | None`，返回值收敛为 `JsonDict`。
  - 将 `reward_shaping_config` 读取改为先判断 `Mapping` 再复制，避免 `dict(object)` 逃逸。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime.py` 通过。
  - Docker/app：incumbent fallback / algo override / training schedule contract targeted `pytest --no-cov` 通过，22 passed，1 warning。
- 当前效果
  - `rl_training_runtime.py` 显式 `dict[str, Any]` 当前复查计数：13 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：107 -> 94。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议继续为统计数字改训练 reward、observation、action、registry write、promotion decision、latest/history/manifest 或训练调度行为。

### `trading_policy_service.py` formal input/output contract 类型边界清零专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TradingPolicy 正式现金部署、止损、gross exposure、target/out_signals、订单、仓位或资金语义的前提下，清理 `apply_trading_policy()` 正式输入输出壳层剩余显式 `dict[str, Any]`。
- 治理内容
  - 将 `policy_config_override`、`apply_trading_policy()` 的 `signals`、`market_env_evidence`、`market_regime_evidence`、`portfolio` 从显式 `dict[str, Any]` 收敛为只读 `Mapping` 边界。
  - 新增 `SignalsBySymbol = dict[str, JsonDict]`，将 `apply_trading_policy()` 返回值收敛为 `tuple[SignalsBySymbol, JsonDict]`，并用 `_copy_signals()` 保持 fail-closed 早返回复制语义。
  - 将 `out_diag` 的 `thresholds` / `effects` / `budgets` 嵌套块提为明确 `JsonDict` 局部变量，避免在动态 JSON key 后继续链式写入 `object`。
  - 将 stop-loss diagnostics 的 `applied_symbols` / `per_symbol` / `data_warnings` 提为显式局部容器，保持 stop-loss 应用、强制卖出集合和 diagnostics 字段不变。
  - 同步 `test_downstream_module_inventory_guard.py` 的源码库存 guard 片段，使其继续锁定 light-formal 行为边界，而不是依赖旧的 `out_diag["..."]["..."]` 写法。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_policy_service.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_policy_service.py tests/unit/zservices/test_downstream_module_inventory_guard.py` 通过。
  - Docker/app：TradingPolicy / light formal boundary / raw intent / downstream inventory targeted `pytest --no-cov` 通过，99 passed，1 warning。
- 影响面确认
  - 数据源：无外部数据源变化；无 latest/history/manifest、runtime_data 写入路径、调度入口或模型产物变化。
  - 生产者：`trading_policy_service.py`。
  - 消费者：TradingPolicy 单元测试、cash deployment 测试、light formal boundary guard、raw intent preservation、downstream inventory guard。
  - 不改变 TradingPolicy 公式、entry/take-profit diagnostics-only 语义、stop-loss 行为、cash deployment、gross exposure cap、turnover pacing、`target_position`、`out_signals`、订单、仓位或资金。
- 当前效果
  - `trading_policy_service.py` 显式 `dict[str, Any]` 当前复查计数：10 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：94 -> 84。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议继续为统计数字改 TradingPolicy 业务公式、正式 target/out_signals、止损、资金或订单相关语义。

### `rl_serving_runtime.py` serving bundle / DataFrame protocol 类型边界清零专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 serving registry/manifest 读取、模型加载、env 构造、model.predict、observation contract、formal target rows 或 trading-plan 正式消费语义的前提下，清理 `rl_serving_runtime.py` 剩余显式 `dict[str, Any]`。
- 治理内容
  - 新增局部 `SymbolDataFrames = dict[str, pd.DataFrame]`，将 `_clone_symbol_to_df_frames()` 和 `_attach_distribution_risk_candidate_features_for_serving()` 的 DataFrame 映射边界从泛化 `dict[str, Any]` 收敛为 `Mapping[str, pd.DataFrame]` / `SymbolDataFrames`。
  - 将 `_load_serving_bundle()` 返回值从泛化 `dict[str, Any]` 收敛为既有 `JsonDict`；`_build_runtime_env()` / `_predict_live_target_position_ratios()` 的 bundle/live_state 入参收敛为 `Mapping[str, object]`。
  - 新增最小 `_PredictModel` Protocol，只表达 serving 模型必须支持 `predict(observation, deterministic=True)`；缺失 predict 时显式 fail-closed 为 `TraderRlServingRuntimeError("serving_model_missing_predict")`。
  - 将 bundle 内部 `entry` / `meta` / `signature` / `signature_summary` / `observation_contract` / `seat_symbol_count` 读取改为局部 `_as_dict()` / `_safe_int_or_default()` / `_safe_float()` 收窄。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_serving_runtime.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_serving_runtime.py` 通过。
  - Docker/app：RL serving runtime / RL serving switch targeted `pytest --no-cov` 通过，45 passed，1 warning。
- 影响面确认
  - 数据源：无外部数据源变化；无 latest/history/manifest、模型 artifact、registry current 或 runtime_data 写入路径变化。
  - 生产者：`rl_serving_runtime.py`。
  - 消费者：RL serving runtime tests、trading-plan RL serving switch tests。
  - 不改变模型加载路径、observation vector、action normalize、target row 字段、rank-based effective score、正式 trading-plan signals、订单、仓位或资金。
- 当前效果
  - `rl_serving_runtime.py` 显式 `dict[str, Any]` 当前复查计数：8 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：84 -> 76。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议继续为统计数字改 serving registry/manifest、模型 predict、observation/action contract 或 formal target row 业务语义。

### `position_sizing.py` Bayes / overlay diagnostics 容器类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 `_apply_position_sizing_to_signals()` 正式仓位主函数行为、target_position、volatility cap、Bayes shrink、market-regime cap、overlay 决策或正式交易计划语义的前提下，继续收窄 Position Sizing 的 diagnostics/readout 容器边界。
- 治理内容
  - 新增局部 `SignalsBySymbol = dict[str, JsonDict]`，用于函数内部输出信号容器标注。
  - 将 learning-intent / market-regime 分支的 `out_signals`、`per_symbol_out`、`market_regime` 从显式 `dict[str, Any]` 收敛为 `SignalsBySymbol` / `JsonDict`。
  - 将 vol evidence 缺失降级分支的 `per_symbol` 收敛为 `JsonDict`。
  - 将 Bayes / overlay 分支的 `calib_buckets_by_id`、`post_by_trader`、`overlay_breadth_fact`、`overlay_price_facts`、`bayes_edge`、`overlay_price_fact` 收敛为 `JsonDict` 相关容器。
  - 将 `n_samples` 读取改为既有 `_try_float()` 显式收窄后转 int，保持缺失/坏值按 0 处理的原语义。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py` 通过。
  - Docker/app：Position Sizing / Phase0 rebalance / posterior stale targeted `pytest --no-cov` 通过，62 passed，1 warning。
- 影响面确认
  - 数据源：无外部数据源变化；无 latest/history/manifest、runtime_data 写入路径、调度入口或模型产物变化。
  - 生产者：`trading_plan_generation_service_position_sizing.py`。
  - 消费者：Position Sizing targeted tests、Phase0/rebalance scheduler tests、posterior stale guard tests。
  - 不改变 volatility cap、Bayes posterior shrink、overlay v0、market-regime cap、target/out_signals、订单、仓位或资金。
- 当前效果
  - `trading_plan_generation_service_position_sizing.py` 显式 `dict[str, Any]` 当前复查计数：17 -> 7。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：76 -> 66。
- 未治理项及原因
  - 本批当时剩余 7 处集中在 `_apply_position_sizing_to_signals()` 公开入参/返回签名和顶层 `diag` 初始化。
  - 后续已按正式仓位主函数 contract 专项继续治理，见下方 `position_sizing.py` formal diagnostics contract 类型边界清零专项。

### `rl_training_runtime_step_helpers.py` step request / info payload 类型边界清零专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL `step()`、reset、observation、action、reward、买入/卖出执行公式、risk pressure 计算或 episode metrics 语义的前提下，清理 step helper 内部 request/trade/readout 容器的显式 `dict[str, Any]`。
- 治理内容
  - 新增 `JsonRows = list[JsonDict]`，将买入请求、卖出请求、slot action plan、trade rows、candidate rows 和 step info payload 边界从显式动态 dict 收敛为 JSON row contract。
  - 将 `_as_dict()` / `_as_list()` 返回值从 `Any` 容器收敛为 `JsonDict` / `list[object]`。
  - 新增 `_float_or_default()` / `_int_or_default()`，只用于原本 `float(row.get(...) or 0.0)` / `int(row.get(...) or 0)` 的读取边界收窄，不改变排序键、买卖金额、lot-size guard、reallocation、cash reserve 或 diagnostics 字段。
  - 将 `build_buy_side_risk_controls()` 的 `risk_pressure_summary` 入参收敛为只读 `Mapping[str, object]`。
  - 将 `build_step_info_payload()` 的 diagnostics/readout 入参收敛为 `JsonRows` / `JsonDict` / `Mapping[str, object]`。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_step_helpers.py zservices/training/rl_training_runtime_seat_env.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_step_helpers.py` 通过。
  - Docker/app：RL env targeted `pytest --no-cov tests/zservices/training/test_rl_training_runtime_env.py` 通过，49 passed，1 warning。
- 影响面确认
  - 数据源：无外部数据源变化；无 latest/history/manifest、模型产物、runtime_data 写入路径或调度入口变化。
  - 生产者：`rl_training_runtime_step_helpers.py`。
  - 消费者：`rl_training_runtime_seat_env.py` 的 step 买卖执行、risk pressure summary、step info payload。
  - 不改变正式训练 reward、observation、action、reset/step 控制流、买卖执行公式、订单/仓位/资金语义。
- 当前效果
  - `rl_training_runtime_step_helpers.py` 显式 `dict[str, Any]` 当前复查计数：22 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：66 -> 44。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议继续为统计数字修改 RL reward、observation、action、step/reset 主状态机或买卖执行公式。

### `rl_training_runtime_seat_env.py` env state / step payload 类型边界清零专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL env reset/step、observation、action、reward、买卖执行控制流、risk pressure 计算或 serving observation sample 语义的前提下，清理 seat env 内剩余显式 `dict[str, Any]`。
- 治理内容
  - 新增本地 `JsonRows = list[JsonDict]`，将 tradability cache、step symbol view cache、trade rows、slot action plans、buy/sell requests 等 JSON row 容器收敛为明确 contract。
  - 将 `risk_params_override`、`fundamental_config`、`reward_shaping_config`、reset options、tradability snapshot、risk signal、reward candidate shaping、holding style summary、risk pressure summary 等 JSON payload 边界收敛为 `JsonDict`。
  - 新增 `_list_or_empty()`，与既有 `_dict_or_empty()` 对齐；只用于 tradability reasons / priority key 等 readout 读取边界。
  - 将 buy execution result、reward candidate adjustment、holding count penalty 等读取改为既有 `_safe_float_default()` / `_dict_or_empty()`，保持缺失值默认口径不变。
- 验证结果
  - Docker/app：`mypy zservices/training/rl_training_runtime_step_helpers.py zservices/training/rl_training_runtime_seat_env.py` 通过。
  - Docker/app：`ruff check zservices/training/rl_training_runtime_seat_env.py zservices/training/rl_training_runtime_step_helpers.py` 通过。
  - Docker/app：RL env targeted `pytest --no-cov tests/zservices/training/test_rl_training_runtime_env.py` 通过，49 passed，1 warning。
- 影响面确认
  - 数据源：无外部数据源变化；无 latest/history/manifest、模型产物、runtime_data 写入路径或调度入口变化。
  - 生产者：`rl_training_runtime_seat_env.py`。
  - 消费者：RL training env tests、RL serving observation sample、step helper。
  - 不改变 reward、observation、action、reset/step 主状态机、买卖执行公式、订单、仓位或资金语义。
- 当前效果
  - `rl_training_runtime_seat_env.py` 显式 `dict[str, Any]` 当前复查计数：35 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：44 -> 9。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议继续为统计数字修改 RL env 主训练语义；若要继续强化，应转为 Protocol/TypedDict 化 env helper contract 的独立专项。

### `position_sizing.py` formal diagnostics contract 类型边界清零专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 `_apply_position_sizing_to_signals()` 正式 target_position、volatility cap、Bayes posterior shrink、market-regime cap、overlay 决策或正式交易计划语义的前提下，清理公开主函数签名和顶层 diagnostics contract 的剩余显式 `dict[str, Any]`。
- 治理内容
  - 将 `_apply_position_sizing_to_signals()` 的 `signals`、`vol_evidence`、`calibration_evidence`、`posterior_evidence`、`mode_policy_evidence` 和返回值收敛为 `SignalsBySymbol` / `JsonDict`。
  - 将顶层 `diag["inputs"]`、`diag["constraints"]`、`diag["formal_boundary"]`、`diag["auto_mode_resolution"]`、`diag["bayes_gate"]` 提成明确 `JsonDict` 局部容器，再写回原 diagnostics 字段。
  - 将 `diag["inputs"]["..."]`、`diag["constraints"]["..."]`、`diag["sizing_overlay_v0"]["..."]` 的穿透写入改为命名局部容器写入，避免动态 object 链式写入。
  - 将少量 `target_position` / `trader_weights` 读取改为既有 `_try_float()` / `_dict_or_empty()`，保持坏值按 0 或空 dict 降级的既有口径。
- 验证结果
  - Docker/app：`mypy zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py` 通过。
  - Docker/app：`ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py` 通过。
  - Docker/app：Position Sizing / posterior stale / trading plan generate plan inputs targeted `pytest --no-cov` 通过，91 passed，1 warning。
  - Docker/app：position sizing boundary / RL serving switch tail targeted `pytest --no-cov` 通过，6 passed，1 warning。
- 影响面确认
  - 数据源：无外部数据源变化；无 latest/history/manifest、runtime_data 写入路径、调度入口或模型产物变化。
  - 生产者：`trading_plan_generation_service_position_sizing.py`。
  - 消费者：交易计划生成、order builder、posterior stale guard、position sizing boundary tests。
  - 不改变 volatility cap、Bayes posterior shrink、overlay v0、market-regime cap、target/out_signals、订单、仓位或资金。
- 当前效果
  - `trading_plan_generation_service_position_sizing.py` 显式 `dict[str, Any]` 当前复查计数：7 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：9 -> 2。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议继续为统计数字修改正式仓位计算公式或 overlay 行为；如要进一步强化，应拆为 `TypedDict` diagnostics schema 专项。

### `trading_plan_generation_service_generate.py` 主编排 runtime dependency contract 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式交易计划生成编排、scheduler 消费、订单生成、artifact 写入、plan_inputs 选择、governed artifact、policy override、订单/仓位/资金语义的前提下，清理 `generate.py` 主编排的动态 runtime dependency 类型边界。
- 治理内容
  - 将 `generate_trading_plan_for_date()` 的 `plan_inputs`、`policy_config_override` 入参从显式动态 dict 收敛为既有 `JsonDict | None`。
  - 新增本地 `_TradingPlanGenerationConfigLike` Protocol，覆盖主编排实际读取的配置字段，避免 runtime config helper 返回 `object` 后在正式编排中继续扩散。
  - 在 `trading_plan_generation_shared.py` 下沉 `json_dict_or_none()`、`signals_by_symbol()`、`string_list()`、`json_rows()`、`orders_result()`、`trading_plan_from_result()`、`exec_diag_from_result()` 等边界 helper，`generate.py` 只做本地 alias，避免新增顶层函数破坏主编排 allowlist。
  - 将 portfolio snapshot、effective generation config、market env evidence、plan artifact fields、held-add experiment context、order-builder result、governed inverse-vol diagnostics 等局部边界显式收窄。
  - 保留函数内部既有分支顺序和所有正式编排逻辑，不重写主链。
- 验证结果
  - Docker/app：`ruff check` 覆盖 `trading_plan_generation_shared.py`、`trading_plan_generation_service_generate.py` 等 5 个相关源文件，通过。
  - Docker/app：`mypy` 覆盖 `trading_plan_generation_shared.py`、`trading_plan_generation_service_generate.py` 等 5 个相关源文件，通过。
  - Docker/app：Position Sizing / posterior stale / trading plan generate plan inputs targeted `pytest --no-cov` 通过，91 passed，1 warning。
  - Docker/app：position sizing boundary / RL serving switch tail targeted `pytest --no-cov` 通过，6 passed，1 warning。
- 影响面确认
  - 数据源：无外部数据源变化；无 latest/history/manifest、runtime_data 写入路径、调度入口或模型产物变化。
  - 生产者：`trading_plan_generation_service_generate.py`。
  - 消费者：正式交易计划生成入口、scheduler trader plan export、交易计划 targeted tests。
  - 不改变正式 scheduler 消费、订单、仓位、资金、artifact 写入或 plan_inputs 业务语义。
- 当前效果
  - `trading_plan_generation_service_generate.py` 显式 `dict[str, Any]` 当前复查计数：2 -> 0。
  - `trading_plan_generation_service_generate.py` 单文件 mypy：120 个历史动态契约错误 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 当前复查计数：2 -> 0。
- 未治理项及原因
  - zservices 显式 `dict[str, Any]` 当前已清零。
  - 本批只治理 `generate.py` 主编排 runtime dependency contract，不代表全仓动态类型债已完成；仓库其他层和 tests 仍有大量必要或待评估的 `dict[str, Any]`。

### `trading_plan_page_evidence_renderers.py` UI-only 证据展示 JSON 边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变正式交易、训练、scheduler、订单、仓位、资金、模型产物或 `latest/history/manifest` 的前提下，收窄交易计划证据页只读展示 helper 的 JSON 边界。
- 治理内容
  - 新增本地 `JsonDict` / `JsonRows` 类型别名，用于 UI-only facts-only 展示 payload。
  - 将顶部 seat-state/readout facade 入参从显式 `dict[str, Any]` 收敛为 `Mapping[str, object]` / `Sequence[Mapping[str, object]]`。
  - 将 `_as_dict()`、`_as_list()`、`_dict_child_value()`、`_list_child_value()`、`_dict_child()` 等 JSON 读取 helper 收敛为 `JsonDict` / `list[object]`。
  - 将 render 入口的 `signals` / `orders` 先收窄为 `JsonRows`，再传给显式卖出、减仓和订单动作归因只读 readout。
  - 修正 position sizing / rebalance scheduler / exit policy 三个 `per_symbol` UI 循环的局部行变量类型，避免不同 JSON 行类型在同一变量名下混淆。
  - 继续收窄预算证据、team-seat feedback、structure intent summary loader、RL position reason、portfolio context guard、Step-C shadow、position sizing reason sheet、seat-state snapshot、显式卖出/减仓/observation 文案 helper 等 UI-only 边界。
- 验证结果
  - Docker/app：`ruff check zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py` 通过。
  - Docker/app：`mypy zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_trading_plan_page_evidence_renderers.py` 通过，6 passed，1 warning。
- 影响面确认
  - 数据源：无外部数据源变化；无 runtime_data 写入路径、调度入口、模型产物或 manifest 变化。
  - 生产者：交易计划 UI 证据展示 helper。
  - 消费者：`zui.pages.trading_plan_page` 与 `tests/unit/zui/test_trading_plan_page_evidence_renderers.py`。
  - 不改变 UI 文案语义、正式 plan 读取路径、订单、仓位、资金或训练语义。
- 当前效果
  - `trading_plan_page_evidence_renderers.py` 显式 `dict[str, Any]` 当前复查计数：80 -> 0。
  - 该 UI evidence renderer 单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议为了统计数字继续重写该 UI 页面；若继续治理，应转向仍有真实消费者和稳定字段的其他文件。

### `system_tools_data_service.py` UI-only 系统工具数据服务 JSON 边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变工具执行、生产回放、正式交易、训练、scheduler、订单、仓位、资金、模型产物或 `latest/history/manifest` 的前提下，收窄系统工具页只读数据服务的固定 JSON/view-model 边界。
- 治理内容
  - 新增 `JsonDict` / `JsonRows`，并补 `RuntimeInfo`、`ToolsReadmeSnapshot`、`DateBounds`、`ReplayDateRange` 等稳定 `TypedDict`。
  - 将 `get_runtime_info()`、`get_data_update_history_entries()`、`_read_json_file()`、`get_tools_readme_snapshot()`、日期边界与默认回放日期范围 helper 收窄为明确返回契约。
  - 将 production-aligned replay 的 history rows、window rows、compare payload、report detail、view model 等 UI-only readout 收敛为 `JsonDict` / `JsonRows`。
  - 补 `_safe_int()`，并把生产回放 readout 中的 `float/int/list/dict` 动态读取改成 `_safe_float()` / `_safe_int()` / `_as_dict()` / `_as_list()`。
  - 继续将 stock selection quality / profit path diagnostics 等大型 UI view-model 的动态 JSON 读取收敛到 `JsonDict` / `JsonRows` 与安全数值/list helper。
- 验证结果
  - Docker/app：`ruff check zui/services/system_tools_data_service.py` 通过。
  - Docker/app：`mypy zui/services/system_tools_data_service.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_system_tools_data_service_import_boundary.py tests/unit/zui/test_icir_tools_and_quality_pages.py` 通过，16 passed，1 warning。
- 影响面确认
  - 数据源：无外部数据源变化；无 runtime_data 写入路径、调度入口、模型产物或 manifest 变化。
  - 生产者：系统工具页 UI-only 数据服务。
  - 消费者：background service page、tools catalog、production replay page、stock selection quality page、profit path diagnostics page、system overview/introspection 相关 UI，以及对应 unit tests。
  - 不改变工具执行、生产回放生成逻辑、正式计划、订单、仓位、资金或训练语义。
- 当前效果
  - `system_tools_data_service.py` 显式 `dict[str, Any]` 当前复查计数：49 -> 0。
  - 该 UI service 单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议为了统计数字继续重写系统工具页 UI view model；若继续治理，应转向仍有真实消费者和稳定字段的其他文件。

### `catalog_ui_data_service.py` UI Catalog view-model 边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 Catalog 快照读取、缓存策略、force refresh 行为或 UI 空态语义的前提下，收窄 Catalog UI 数据模型适配器的返回与缓存边界。
- 治理内容
  - 新增本地 `JsonDict` 与 `CacheMeta`，将 UI 返回模型、缓存内容和缓存 metadata 从显式 `dict[str, Any]` 收敛为明确契约。
  - 将 `get_catalog_data()`、`get_ui_data_model()`、`_build_catalog_model()`、`_get_from_cache()`、`_set_cache()` 的返回/入参收窄到 `JsonDict`。
  - 保留 `path_settings` 顶层导入边界和“不主动扫描目录，force_refresh 才生成快照”的现有行为。
- 验证结果
  - Docker/app：`ruff check zui/services/catalog_ui_data_service.py` 通过。
  - Docker/app：`mypy zui/services/catalog_ui_data_service.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/ui/services/test_catalog_ui_data_service.py tests/unit/zui/test_catalog_ui_data_service_import_boundary.py` 通过，2 passed，1 warning。
- 影响面确认
  - 数据源：无数据源、runtime_data、调度入口、模型产物或 manifest 变化。
  - 生产者：Catalog UI 数据模型适配器。
  - 消费者：catalog status display、data management statistics、shared resources，以及对应 unit tests。
  - 不改变 CatalogService 快照消费、缓存 TTL、UI 空态或异常日志语义。
- 当前效果
  - `catalog_ui_data_service.py` 显式 `dict[str, Any]` 当前复查计数：6 -> 0。
  - 该 UI service 单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议继续改该文件；若继续治理，应转向更高收益的 UI readout/service 文件。

### `alert_ssot_data_service.py` UI Alert SSOT 只读快照边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 alert SSOT 读取路径、窗口过滤、排序规则、limit 行为或页面消费语义的前提下，收窄 UI alert facts 快照边界。
- 治理内容
  - 新增本地 `JsonDict` / `JsonRows`，将 `load_alert_facts()` 返回值和内部 facts rows 从显式 `dict[str, Any]` 收敛为明确 JSON payload。
  - JSON 文件读取后复制为 `JsonDict` 再补 `_ssot_path`，避免直接把动态解析对象作为泛化 `Any` 传播。
- 验证结果
  - Docker/app：`ruff check zui/services/alert_ssot_data_service.py` 通过。
  - Docker/app：`mypy zui/services/alert_ssot_data_service.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/test_alert_ssot.py` 通过，4 passed，1 warning。
- 影响面确认
  - 数据源：只读 `runtime_data/alerts/YYYY-MM-DD/*.json`；无写盘、调度入口、模型产物或 manifest 变化。
  - 生产者：统一 alert SSOT。
  - 消费者：`AlertCenterPageV2` 与 alert SSOT unit tests。
  - 不改变 alert 级别排序、时间窗口过滤、mtime fallback 或 summary counts 语义。
- 当前效果
  - `alert_ssot_data_service.py` 显式 `dict[str, Any]` 当前复查计数：2 -> 0。
  - 该 UI service 单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。

### `rl_research_data_service.py` RL研究专项 view-model 边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL 研究页白名单、formal-only 排除、研究/影子边界或任何正式 RL/交易消费语义的前提下，收窄 RL研究专项页面 view-model 的 JSON 边界。
- 治理内容
  - 新增本地 `JsonDict` / `JsonRows`，将 whitelisted payload map、Step C rows、offline compare cards、distribution cards、T-track pre-review cards 和主 view model 返回从显式 `dict[str, Any]` 收敛为明确 JSON payload。
  - `_read_json_dict()` 在 JSON 读取后复制为 `JsonDict`，`_safe_dict()` 明确只返回 `JsonDict`，避免动态 JSON 继续向页面层扩散。
  - 保留 `_WHITELIST_SOURCES` 与 `_FORMAL_ONLY_EXCLUSIONS` 既有边界，不新增来源、不改变研究页主指标展示范围。
- 验证结果
  - Docker/app：`ruff check zui/services/rl_research_data_service.py` 通过。
  - Docker/app：`mypy zui/services/rl_research_data_service.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_rl_research_data_service.py` 通过，1 passed，1 warning。
  - Docker/app：`pytest --no-cov tests/ui/pages/test_rl_research_page.py` 通过，3 passed，1 warning。
- 影响面确认
  - 数据源：只读 runtime_data 下白名单研究/shadow/system-review 产物；无写盘、调度入口、模型产物、latest/history/manifest 变化。
  - 生产者：RL 研究链白名单产物。
  - 消费者：`RlResearchPage` 与对应 unit/UI tests。
  - 不改变 formal-only 来源排除、Step C 读法、distribution Phase 5/T-track pre-review 展示语义或正式 RL 训练/交易语义。
- 当前效果
  - `rl_research_data_service.py` 显式 `dict[str, Any]` 当前复查计数：11 -> 0。
  - 该 UI service 单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议继续改该文件；如继续治理，应转向其他 UI service 或 contract 边界。

### `rl_training_data_service.py` RL训练总览 view-model 边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 RL 训练状态判断、incumbent/training_history/batch/offline_eval/promotion/attribution 读取口径、模型产物或 latest/history/manifest 的前提下，收窄 RL训练总览页面只读 view-model 的 JSON 边界。
- 治理内容
  - 新增本地 `JsonDict` / `JsonRows`，将 JSON 读取 helper、training history rows、incumbent rows、offline eval rows、attribution rows、active training rows、training post-eval summary 和主 view model 返回从显式 `dict[str, Any]` 收敛为明确 JSON payload。
  - 新增 `_safe_int()` 并显式收窄 observation schema version，避免 `int(object)` / schema `object` 隐式流入核心 helper。
  - 保留 formal batch 优先级、stale running 判断、active task 查询、training post-eval 云复盘摘要和页面展示字段语义。
- 验证结果
  - Docker/app：`ruff check zui/services/rl_training_data_service.py` 通过。
  - Docker/app：`mypy zui/services/rl_training_data_service.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_rl_training_data_service.py` 通过，8 passed，1 warning。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_page_factory_ui_governance.py tests/unit/zservices/test_training_jobs_direct_consumer_guard.py tests/unit/zservices/test_training_activity_runtime.py` 通过，19 passed，1 warning。
  - Docker/app：`pytest --no-cov tests/ui/pages/test_rl_training_page_copy.py` 通过，2 passed，1 warning。
- 影响面确认
  - 数据源：只读 runtime_data 下 incumbent registry、training history、training batch、offline eval、promotion evidence、RL attribution、training post-eval cloud review；无写盘、调度入口、模型产物、latest/history/manifest 变化。
  - 生产者：RL 训练/评估/归因既有产物。
  - 消费者：`RlTrainingPage`、system overview RL 引导、training direct-consumer guard、对应 unit/UI tests。
  - 不改变训练 reward、observation、action、模型晋级、正式赚钱证据或训练任务执行语义。
- 当前效果
  - `rl_training_data_service.py` 显式 `dict[str, Any]` 当前复查计数：31 -> 0。
  - 该 UI service 单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 后续不建议继续改该文件；如继续治理，应转向其他 UI readout/service 或稳定 contract 边界。

### `stock_selection_info_page.py` 选股信息页只读 JSON/UI 行类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变选股信息页展示文案、runtime_data 读取路径、结构意图研究态边界、StockSelector 配置读法或正式选股/交易语义的前提下，收窄只读 UI 页面里的 JSON 与表格行类型边界。
- 治理内容
  - 新增本地 `JsonDict` / `JsonRows`，将运行态 JSON helper、style_fit artifact 摘要、structure_intent 摘要、候选结构解释行和页面表格行从显式 `dict[str, Any]` 收敛为明确 JSON/UI payload。
  - 将 `_as_str_any_dict()` 收口为 `_as_json_dict()`，并新增 `_safe_int()`，避免 JSON `object` 值直接进入 `int()`。
  - 避免同一 render 函数内复用 `rows` 承载不同表格结构，降低后续 UI 维护时的类型串台风险。
- 验证结果
  - Docker/app：`ruff check zui/pages/stock_selection_info_page.py` 通过。
  - Docker/app：`mypy zui/pages/stock_selection_info_page.py --show-error-codes --no-error-summary` 通过。
- 影响面确认
  - 数据源：只读 `runtime_data/stock_pool_last.json`、stock selection history、StockSelector registry、style_fit shadow report、structure_intent latest；无写盘、调度入口、模型产物、latest/history/manifest 变化。
  - 消费者：`StockSelectionInfoPage` 与对应 unit/UI tests。
  - 不改变正式选股、正式交易、结构意图研究态只读边界、训练或模型晋级语义。
- 当前效果
  - `stock_selection_info_page.py` 显式 `dict[str, Any]` 当前复查计数：8 -> 0。
  - 该 UI page 单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 相邻 loader 已按独立专项完成治理，见下方 `stock_selection_info_loaders.py` 记录。

### `stock_selection_info_loaders.py` 选股信息页只读 loader 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 StockSelector base/config overlay 读取、stock selection history 最新文件选择、坏 JSON fail-soft 或系统概览/选股信息页消费语义的前提下，收窄选股信息页相邻 loader 的 JSON 返回契约。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]`，将 `try_read_json_dict()`、`load_latest_stock_selection_snapshot()`、`load_stock_selector_base_config()`、`load_stock_selector_registry()`、`resolve_effective_stock_selector_config()` 返回值从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 新增 `_as_json_dict()`，JSON 读入后复制为字符串 key 的普通 dict；保留非 dict 返回 `None` / `{}`、文件缺失返回 `None`、坏 JSON fail-soft 的既有语义。
  - 保留 `_snapshot_path`、`_env_tag`、`_version_id` 补充字段和 overlay 覆盖顺序。
- 验证结果
  - Docker/app：`ruff check zui/pages/stock_selection_info_loaders.py zui/pages/stock_selection_info_page.py zui/pages/system_overview_page.py` 通过。
  - Docker/app：`mypy zui/pages/stock_selection_info_loaders.py zui/pages/stock_selection_info_page.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_stock_selection_info_page.py tests/unit/zui/test_page_factory_ui_governance.py tests/unit/test_system_overview_periodic_rows.py` 通过，13 passed，1 warning。
- 影响面确认
  - 数据源：只读 `config/config.json`、`runtime_data/stock_selector_registry__*.json`、`runtime_data/stock_selection_history/*_stock_selection_by_trader.json`；无写盘、调度入口、模型产物、latest/history/manifest 变化。
  - 消费者：`StockSelectionInfoPage`、`system_overview_page` 的选股摘要兼容 wrapper、对应 unit tests。
  - 不改变正式选股、正式交易、训练、模型晋级或 scheduler 消费语义。
- 当前效果
  - `stock_selection_info_loaders.py` 显式 `dict[str, Any]` 当前复查计数：4 -> 0。
  - 该 loader 与页面单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 系统概览页自身仍有大量历史动态 UI readout 边界；不建议并入本批，后续应按 system overview 独立专项治理。

### `optional_capabilities_data_service.py` 外挂能力看板 view-model 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 Pandera / RL Optuna / LGBM Optuna / QuantStats 只读产物读取、能力状态汇总、页面展示字段或任何正式模型 latest/history/manifest 的前提下，收窄外挂能力看板 view-model 的 JSON 类型边界。
- 治理内容
  - 将本地 `JsonDict` / `JsonList` 从 `Any` 容器收敛为 `dict[str, object]` / `list[object]`，新增 `JsonRows = list[JsonDict]`。
  - 将 JSON 读取、training manifest、RL incumbent registry、signature alignment、Optuna/Batch/LGBM/QuantStats/readiness summary、主 view-model 返回值从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 新增 `_safe_int()`，把原本 `int(payload.get(...) or 0)` 的动态 JSON 数字读取改为显式收窄，保持缺失/坏值按 0 的既有展示口径。
  - 外部工具返回的 `build_capability_status()` / `summarize_pandera_alerts()` 在进入页面 view-model 前统一复制为 `JsonDict`，避免第三方/工具层动态类型继续向 UI service 扩散。
- 验证结果
  - Docker/app：`ruff check zui/services/optional_capabilities_data_service.py` 通过。
  - Docker/app：`mypy zui/services/optional_capabilities_data_service.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_optional_capabilities_data_service.py tests/ui/pages/test_optional_capabilities_page.py tests/tools/test_check_rl_optuna_batch_readiness.py` 通过，10 passed，1 warning。
- 影响面确认
  - 数据源：只读 runtime_data 下 Pandera alerts、Optuna/Optuna batch/LGBM Optuna/QuantStats/readiness 产物，以及能力状态诊断输出；无写盘、调度入口、模型产物、latest/history/manifest 变化。
  - 消费者：`OptionalCapabilitiesPage`、`check_rl_optuna_batch_readiness` 工具测试、对应 unit/UI tests。
  - 不改变 research-only 边界、不启动研究任务、不改变 RL 训练、模型晋级、正式交易或 scheduler 消费语义。
- 当前效果
  - `optional_capabilities_data_service.py` 显式 `dict[str, Any]` 当前复查计数：17 -> 0。
  - 该 UI service 单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 上游工具 `tools.diagnostics.show_capability_status` / `show_pandera_alert_summary` 仍属于工具层动态 JSON 输出边界，未并入本批；后续如治理，应按 tools diagnostics 独立专项处理。

### `market_env_review_page.py` MarketEnv 审批详情页 JSON reader 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 MarketEnv 回滚审批详情页展示、人工 ack 写入按钮、审批文件路径或任何生产切换语义的前提下，收窄页面只读 JSON reader 的返回契约。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]` 与 `_as_json_dict()`，将 `_read_json()` 返回值从显式 `dict[str, Any] | None` 收敛为 `JsonDict | None`。
  - 保留文件缺失/空文件/坏 JSON 返回 `None` 的既有 fail-soft 语义。
- 验证结果
  - Docker/app：`ruff check zui/pages/market_env_review_page.py` 通过。
  - Docker/app：`mypy zui/pages/market_env_review_page.py --show-error-codes --no-error-summary` 通过。
- 影响面确认
  - 数据源：只读 `MARKET_ENV_ROLLBACK_APPROVAL_LAST` 审批请求文件；本批不触碰 `acknowledge()` 写入逻辑。
  - 消费者：`MarketEnvReviewPage`。
  - 不改变 MarketEnv rollback、人工确认、正式调度、模型产物、latest/history/manifest 或生产切换语义。
- 当前效果
  - `market_env_review_page.py` 显式 `dict[str, Any]` 当前复查计数：1 -> 0。
  - 该页面单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 该页面缺少专门 unit/UI 测试；本批未新增测试，因为改动只限类型注解与 JSON dict 复制，未改变 UI 行为或 ack 逻辑。

### `trade_switches_page.py` 交易固定策略状态页 JSON/UI 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变交易固定策略状态页只读定位、SSOT 配置读取、正式团队计划选择、开关说明文案或任何交易开关语义的前提下，收窄页面 JSON/UI payload 类型边界。
- 治理内容
  - 新增本地 `JsonDict` / `JsonList` / `JsonRows`，将 `_try_read_json_dict()`、`_get_raw_config()`、`_load_latest_default_plan()`、`_dict_or_empty()`、运行时事实行、正式计划 readable snapshot 从显式 `dict[str, Any]` 收敛为明确 JSON/UI payload。
  - 新增 `_as_json_dict()`，JSON 与 raw config 读入后复制为字符串 key 的普通 dict；保留坏 JSON/空文件返回 `None`、raw config 失败返回 `{}` 的既有 fail-soft 语义。
  - 页面 DataFrame 展示前显式收窄 `summary_rows` / `order_rows`，避免 `JsonDict` 取值后的 `object` 继续向 UI 表格扩散。
- 验证结果
  - Docker/app：`ruff check zui/pages/trade_switches_page.py` 通过。
  - Docker/app：`mypy zui/pages/trade_switches_page.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/test_trade_switches_page_copy.py tests/unit/zui/test_config_ui_import_boundary.py tests/unit/zservices/test_current_formal_consumer_no_default_fallback_guard.py` 通过，11 passed，1 warning。
- 影响面确认
  - 数据源：只读 `config.unified_config_v2` raw config、`runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/trading_plan_arbitration_weights_last.json`、`reports/trader_plans/<day>` 正式团队计划、股票基础 CSV 名称映射。
  - 消费者：`TradeSwitchesPage`、交易开关文案测试、UI import boundary、正式消费者 no-default fallback guard。
  - 不新增开关、不写配置、不改变 local market preflight、Team Gate、Trade Gate、MarketEnv no-op、正式团队计划解析或 scheduler 消费语义。
- 当前效果
  - `trade_switches_page.py` 显式 `dict[str, Any]` 当前复查计数：12 -> 0。
  - 该页面单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 交易计划页主页面和 workflow readout 模块仍有较多历史动态 UI payload；不建议并入本批，后续应按 trading plan readout 独立专项治理。

### `data_statistics.py` 数据管理统计子组件类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变数据管理页统计子组件、catalog_ui_service 依赖注入、fallback catalog 数据读取、图表字段或 UI 文案的前提下，收窄数据统计展示的 JSON/UI payload 类型边界。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]` / `JsonList = list[object]`，将 `_dict_or_empty()`、`_list_or_empty()` 和 `data_model` 相关入参从显式 `dict[str, Any]` 收敛为明确 JSON/UI payload。
  - 注入服务和 fallback `get_catalog_ui_model()` 返回后统一复制为 `JsonDict`，避免动态对象继续向组件内部扩散。
  - 新增 `_metric_text()`，将 `st.metric()` 的动态 JSON 值先转为稳定文本；`coverage_rate` 继续按 `_number_or_zero()` 显示百分比，保留缺失/坏值按 0 的既有展示口径。
- 验证结果
  - Docker/app：`ruff check zui/components/data_management/data_statistics.py` 通过。
  - Docker/app：`mypy zui/components/data_management/data_statistics.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/contracts/test_ui_component_unified_architecture.py tests/contracts/test_subpage_component_dependency_injection.py tests/unit/zui/test_data_management_ui_governance.py` 通过，42 passed，1 warning。
- 影响面确认
  - 数据源：只读 `catalog_ui_service` / `get_catalog_ui_model(include_detailed=True)` 返回的 UI 数据模型；无写盘、调度入口、模型产物、latest/history/manifest 变化。
  - 消费者：`DataStatisticsComponent`、数据管理 UI 组件合同测试、子页面依赖注入测试、数据管理 UI governance 测试。
  - 不改变数据覆盖、类型分布、基金类型、时间范围分析的字段选择、图表展示或依赖注入语义。
- 当前效果
  - `data_statistics.py` 显式 `dict[str, Any]` 当前复查计数：6 -> 0。
  - 该 UI 子组件单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 数据管理页其他模块仍可能存在历史动态 UI payload；不建议并入本批，后续应按 data-management 子模块独立专项治理。

### `production_replay_page.py` 生产对齐回放页展示类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变生产对齐回放页后台启动入口、回放参数、正式账本隔离提示或 view-model 服务语义的前提下，收窄页面展示层读取的 JSON/UI payload 类型边界。
- 治理内容
  - 新增本地 `JsonDict` / `JsonList` / `JsonRows`，将 `_dict_or_empty()`、`_list_or_empty()`、`_select_options()`、history/window/detail/compare/curve rows 从显式 `Any` 容器收敛为明确 UI payload。
  - 新增 `_safe_int()` / `_json_rows()`，把 runtime progress、PID、ETA、compare horizon 等动态 JSON 数字和 DataFrame rows 显式收窄。
  - `build_production_aligned_replay_view_model()` / `build_production_aligned_replay_report_detail()` 返回进入页面后复制为 `JsonDict`，避免服务层动态对象在页面中继续扩散。
  - 保留 `start_production_replay_background()` 调用参数、表单字段、dry-run、trader_types/horizons 转换、后台任务启动行为和正式账本隔离文案。
- 验证结果
  - Docker/app：`ruff check zui/pages/production_replay_page.py` 通过。
  - Docker/app：`mypy zui/pages/production_replay_page.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/test_production_replay_page_service.py tests/unit/zui/test_icir_tools_and_quality_pages.py` 通过，15 passed，1 warning。
- 影响面确认
  - 数据源：只读生产对齐回放 view-model / report detail；本批不触发回放、不写 runtime_data、不改正式 `reports/trader_plans/*`、`runtime_data/accounting/*` 或正式账户摘要。
  - 消费者：`ProductionReplayPage`、生产回放 page service tests、ICIR/system-tools/page factory 相关测试。
  - 不改变后台启动入口、正式主链回放参数、训练、模型 latest/history/manifest、scheduler 或正式交易语义。
- 当前效果
  - `production_replay_page.py` 显式 `dict[str, Any]` / `Any` 页面 helper 当前复查计数：4 -> 0。
  - 该页面单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]` / `Any` helper。
  - 相邻后台启动 service 已按独立专项完成外壳治理，见下方 `production_replay_page_service.py` 记录。

### `production_replay_page_service.py` 生产对齐回放后台启动结果类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变生产对齐回放后台启动命令、日志路径、运行态检查、日期范围校验或回放参数的前提下，收窄页面 service 的启动结果和 view-model 读取外壳类型。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]` 与 `_dict_or_empty()`，将 `start_production_replay_background()` 返回值从显式 `dict[str, Any]` 收敛为 `JsonDict`。
  - 将 `build_production_aligned_replay_view_model()` 返回进入 service 后复制为 `JsonDict`，并显式收窄 `runtime`、`snapshot_bounds`、`plan_bounds`。
  - 同步页面错误展示分支，将 `result["issues"]` 从动态 `object` 改为 `_list_or_empty()` 读取，避免 service 返回收窄后页面再扩散 `object -> list(...)`。
  - 保留 `subprocess.Popen()` command、cwd、stdout/stderr、`start_new_session=True`、dry-run 参数、trader_types/horizons 参数拼接和 log path 语义。
- 验证结果
  - Docker/app：`ruff check zui/services/production_replay_page_service.py zui/pages/production_replay_page.py` 通过。
  - Docker/app：`mypy zui/services/production_replay_page_service.py zui/pages/production_replay_page.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/test_production_replay_page_service.py tests/unit/zui/test_icir_tools_and_quality_pages.py` 通过，15 passed，1 warning。
- 影响面确认
  - 数据源：只读生产对齐回放 view-model；本批只在用户点击启动时沿用既有 `Popen` 启动行为，未新增写入路径或调度入口。
  - 消费者：`ProductionReplayPage` 与生产回放 page service tests。
  - 不改变后台启动命令、正式主链回放参数、训练、模型 latest/history/manifest、scheduler 或正式交易语义。
- 当前效果
  - `production_replay_page_service.py` 显式 `dict[str, Any]` 当前复查计数：2 -> 0。
  - 该 service 与页面组合 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]`。
  - 测试桩中仍有 `Any` 用于 monkeypatch/Popen kwargs；属于测试动态桩边界，本批不机械治理。

### `simplified_download_tab.py` 数据下载页 UI JSON 边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变数据下载按钮提交、task request/receipt 路径、scheduler 消费语义、下载状态判断或 UI 文案的前提下，收窄简化下载页的本地 JSON/UI payload 类型边界。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]` / `JsonRows = list[JsonDict]`，将 active runtime status、receipt、focus alerts、下载详情、批量摘要等展示层边界从显式 `dict[str, Any]` 收敛为明确 UI JSON payload。
  - 新增 `_dict_or_empty()` / `_dict_or_none()` / `_json_rows()` / `_int_or_zero()`，在 `.get()`、list/dict 读取和数字转换前完成类型收窄，避免动态对象继续向页面内部扩散。
  - 保留 `submit_task_request()` payload 字段、`try_read_task_request_receipt()` 读取路径、按钮锁定状态机、退休数据类型过滤口径和下载历史展示语义。
- 验证结果
  - Docker/app：`ruff check zui/pages/data_management_page_modules/simplified_download_tab.py` 通过。
  - Docker/app：`mypy zui/pages/data_management_page_modules/simplified_download_tab.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_simplified_download_tab_state.py tests/unit/zui/test_data_management_page_import_boundary.py` 通过，16 passed，1 warning。
- 影响面确认
  - 数据源：只读 WebService 返回的今日状态、活跃下载 runtime status、focus alerts、download_status.db 聚合摘要和 task request receipt；本批不触发下载、不改写 runtime_data、不改 scheduler inbox/receipt 格式。
  - 消费者：数据管理页的简化下载 tab、对应状态机测试和数据管理页导入边界测试。
  - 不改变正式交易、训练、模型 latest/history/manifest、资金、订单、仓位或正式 scheduler 消费语义。
- 当前效果
  - `simplified_download_tab.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：8 -> 0。
  - 该页面模块单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]` / `Any`。
  - 数据管理页其他 tab/service 若仍有动态 UI payload，应按独立页面或服务专项继续治理，避免把下载状态机和其他数据管理功能混在一批。

### `catalog_data_status_display.py` Catalog 状态组件类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 Catalog 数据状态组件展示内容、服务注入方式、真实数据优先口径或 shared resources 入口的前提下，收窄组件返回状态与 view-model 展示边界。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]`，将 `render()`、`_render_with_context()`、`_render_legacy()`、`_render_catalog_status()` 和 `_render_model_summary()` 从显式 `dict[str, Any]` 收敛为组件本地 JSON payload。
  - 新增 `_CatalogDataProvider` / `_CatalogUiModelProvider` 最小 `Protocol`，替代 `hasattr()` 后直接调用动态方法的隐式 `Any` 扩散。
  - 新增 `_dict_or_empty()`，将 catalog service 返回模型、`catalog`、`snapshot_summary`、`time_range` 在展示前复制成明确 `JsonDict`。
- 验证结果
  - Docker/app：`ruff check zui/components/catalog_data_status_display.py` 通过。
  - Docker/app：`mypy zui/components/catalog_data_status_display.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/contracts/test_ui_component_unified_architecture.py tests/ui/services/test_shared_resources.py` 通过，32 passed，1 warning。
- 影响面确认
  - 数据源：只读 `catalog_ui_service.get_catalog_data()` / `get_ui_data_model()` 返回的 Catalog UI 模型；本批不改 Catalog 数据生产、缓存、下载、raw/metadata 路径或数据刷新行为。
  - 消费者：`CatalogDataStatusDisplay`、UI component contract tests、shared resources tests。
  - 不改变正式交易、训练、模型 latest/history/manifest、scheduler、资金、订单或仓位语义。
- 当前效果
  - `catalog_data_status_display.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：6 -> 0。
  - 该组件单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]` / `Any`。
  - `BaseUIComponent`、`RenderContext` 等基础 UI 合同仍有历史动态 state 类型；不并入本批，后续如治理应按 UI base contract 独立专项评估。

### `structure_intent_display.py` 结构意图研究态展示类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 structure intent 运行时产物读取、研究态说明、正式使用禁止口径或下游页面展示内容的前提下，收窄结构意图展示 helper 的 JSON 边界。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]` / `JsonRows = list[JsonDict]`，将 `build_structure_score_rows()` 和 `render_structure_intent_summary()` 从显式 `dict[str, Any]` 收敛为展示层 JSON payload。
  - 新增 `_dict_or_empty()` / `_list_or_empty()` / `_int_or_zero()`，将 score rows、窗口计数、缺失字段列表在使用前显式收窄。
  - 保留结构意图中文解释、Phase 1B/1C 文案、分数字段排序、DataFrame 展示列和 source path caption 语义。
- 验证结果
  - Docker/app：`ruff check zui/pages/structure_intent_display.py` 通过。
  - Docker/app：`mypy zui/pages/structure_intent_display.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_stock_selection_info_page.py tests/unit/zui/test_trading_plan_page_evidence_renderers.py` 通过，8 passed，1 warning。
- 影响面确认
  - 数据源：只读调用方传入的 structure intent summary / score_rows；本批不改 `share/utils/structure_intent_runtime_resolver.py`、runtime_data 读取路径、结构意图产物 schema 或训练/正式消费。
  - 消费者：stock selection 信息页、stock selection quality 页、trading plan evidence renderer。
  - 不改变正式排序、仓位、订单、训练 reward/observation/action、模型 latest/history/manifest 或 scheduler 语义。
- 当前效果
  - `structure_intent_display.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：5 -> 0。
  - 该展示 helper 单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]` / `Any`。
  - `share/utils/structure_intent_runtime_resolver.py` 仍是 JSON 读取边界，后续若治理应作为 runtime resolver contract 独立专项，先确认历史 fullscope 产物样本。

### `stock_pool_stats_page.py` 基础股票池只读页面类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 Universe 生成、stock pool 过滤口径、CandidateGeneration 产物读取路径或页面只读语义的前提下，收窄基础股票池页面的 JSON/UI payload 类型边界。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]` / `JsonRows = list[JsonDict]`，将页面 metadata、默认配置、健康检查、stock pool context、运行态 meta、CandidateGeneration 快照和展示 rows 从显式 `dict[str, Any]` 收敛为本地 UI JSON payload。
  - 新增 `_int_or_zero()`，将 stock count、过滤剔除数等动态 JSON 数字在展示前显式收窄。
  - 将 `config.unified_config_v2` 与 `trad_data.stock_pool_factory` 的模块能力改为 `runtime_checkable Protocol` 判断，移除 `cast` 型逃逸。
  - 保留 `runtime_data/stock_pool_last.json`、`runtime_data/candidate_symbols_by_trader.json`、`runtime_data/candidate_shadow/candidate_symbols_by_trader.json` 的只读读取路径与页面业务文案。
- 验证结果
  - Docker/app：`ruff check zui/pages/stock_pool_stats_page.py` 通过。
  - Docker/app：`mypy zui/pages/stock_pool_stats_page.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/ui/test_stock_pool_stats_page.py tests/unit/zui/test_config_ui_import_boundary.py` 通过，4 passed，1 warning。
- 影响面确认
  - 数据源：只读 stock pool cache、`runtime_data/stock_pool_last.json`、CandidateGeneration 生产/Shadow 快照；本批不触发构建、不写 runtime_data、不新增刷新按钮。
  - 消费者：`StockPoolStatsPage`、stock pool UI 回归测试、配置 UI import boundary 测试。
  - 不改变正式选股、正式交易、训练、模型 latest/history/manifest、scheduler、资金、订单或仓位语义。
- 当前效果
  - `stock_pool_stats_page.py` 显式 `dict[str, Any]` / `Any` / `cast` 当前复查计数：15 -> 0。
  - 该页面单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]` / `Any`。
  - stock pool 生成链路和 CandidateGeneration 产物 schema 若要进一步 TypedDict 化，应作为正式选股数据契约专项，先做生产者/消费者和历史产物样本分析。

### `trade_gate_review_page.py` TradeGate 只读审核页 JSON 边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变 TradeGate 离线对照报告读取、正式 baseline/final 入口展示、人工 ack 写入或任何生产 gate 行为的前提下，收窄审核页 JSON 读取边界。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]`，将 `_read_json()` 与 `_read_workflow_plan()` 从显式 `dict[str, Any]` 收敛为 `JsonDict | None`。
  - 新增 `_dict_or_none()` / `_dict_or_empty()`，将 report payload、workflow plan 和 `plan_metadata` 在读取后显式收窄。
  - 保留 `TRADE_GATE_OFFLINE_COMPARE_LAST`、`resolve_current_formal_team_plan_path()`、正式 baseline 文件名和 ack 行为。
- 验证结果
  - Docker/app：`ruff check zui/pages/trade_gate_review_page.py` 通过。
  - Docker/app：`mypy zui/pages/trade_gate_review_page.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/test_trade_gate_review_page.py tests/unit/zservices/test_current_formal_consumer_no_default_fallback_guard.py` 通过，3 passed，1 warning。
- 影响面确认
  - 数据源：只读 TradeGate 离线对照报告和 reports/trader_plans 下的 workflow plan；本批不生成报告、不切换 gate、不改 formal latest/final/baseline 消费语义。
  - 消费者：`TradeGateReviewPage`、TradeGate 审核页测试、正式消费者 no-default-fallback guard。
  - 不改变正式交易、训练、模型 latest/history/manifest、scheduler、资金、订单或仓位语义。
- 当前效果
  - `trade_gate_review_page.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：2 -> 0。
  - 该页面单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]` / `Any`。
  - TradeGate 报告 schema 若要进一步 TypedDict 化，应作为 TradeGate offline compare report contract 独立专项，先确认报告生产者与历史样本。

### 小型 UI 入口类型边界合批：`alert_center_page_v2.py` / `background_service_page.py` / `tools_catalog_page.py`（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变告警中心、后台服务页、工具目录页的展示内容、页面跳转、只读状态或工具目录读取语义的前提下，清理小型 UI 入口残留的显式 `dict[str, Any]` / `Any`。
- 治理内容
  - `alert_center_page_v2.py`：新增本地 `JsonDict` / `JsonRows` 与 `_dict_or_empty()` / `_json_rows()`，将 metadata、默认配置、健康检查、alert snapshot、alert rows 从显式 `dict[str, Any]` 收敛为 UI JSON payload。
  - `background_service_page.py`：将页面 metadata 从 `dict[str, Any]` 收敛为本地 `JsonDict`，不改变后台服务状态读取、磁盘快照和日志读取。
  - `tools_catalog_page.py`：新增本地 `JsonDict` 与 `_int_or_zero()`，将工具页生产对齐回放 readout 的动态 dict 和 `resume_hits` 数字展示先收窄再使用。
- 验证结果
  - Docker/app：`ruff check zui/pages/alert_center_page_v2.py zui/pages/background_service_page.py zui/pages/tools_catalog_page.py` 通过。
  - Docker/app：`mypy zui/pages/alert_center_page_v2.py zui/pages/background_service_page.py zui/pages/tools_catalog_page.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/ui/pages/test_background_service_page.py tests/unit/test_lazy_import_entrypoints_governance.py` 通过，9 passed，1 warning。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_icir_tools_and_quality_pages.py::test_page_factory_registers_tools_catalog_icir_and_production_replay_pages tests/unit/zui/test_page_factory_ui_governance.py` 通过，10 passed，1 warning。
  - Docker/app：`python -m py_compile zui/pages/alert_center_page_v2.py zui/pages/background_service_page.py zui/pages/tools_catalog_page.py` 通过。
- 影响面确认
  - 数据源：告警 SSOT snapshot、后台服务状态/资源快照、tools/readme-tools.md、生产对齐回放只读 view-model；本批不写 runtime_data、不启动/停止后台服务、不触发回放、不改页面路由注册。
  - 消费者：AlertCenterPageV2、BackgroundServicePage、ToolsCatalogPage、page factory / UI governance tests。
  - 不改变正式交易、训练、模型 latest/history/manifest、scheduler、资金、订单或仓位语义。
- 当前效果
  - `alert_center_page_v2.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：4 -> 0。
  - `background_service_page.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：1 -> 0。
  - `tools_catalog_page.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：1 -> 0。
  - 三个页面单文件 mypy 当前通过。
- 未治理项及原因
  - 三个文件当前已无显式 `dict[str, Any]` / `Any`。
  - 告警事实 schema、后台服务状态 schema、生产对齐回放 view-model 若要进一步 TypedDict 化，应分别作为服务契约专项处理，不并入小型 UI 入口批次。

### `download_entry.py` 下载入口进度状态类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变下载按钮、后台任务提交、线程下载、进度状态字段、重试逻辑或历史记录语义的前提下，收窄下载入口组件的进度 JSON 状态边界。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]`，将 `download_config`、`initialize_progress_state()` 返回值、`initial_state`、`update_download_history()` record 和 `get_download_progress()` 返回值从显式 `dict[str, Any]` 收敛为下载组件本地 JSON payload。
  - 新增 `_string_list()`，将 retry `errors` 字段在 `.append()` 前显式收窄为 `list[str]`，避免 `JsonDict` 读取后直接对 `object` 调方法。
  - `Callable[..., Any]` / `Callable[[], Any]` 保留：这是 Streamlit live callable、外部下载函数和第三方动态回调的真实动态边界，不为数字清零硬改。
- 验证结果
  - Docker/app：`ruff check zui/components/download_entry.py` 通过。
  - Docker/app：`mypy zui/components/download_entry.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/contracts/test_download_entry_contract.py tests/unit/test_lazy_import_entrypoints_governance.py` 通过，16 passed，1 warning。
- 影响面确认
  - 数据源：Streamlit session_state 中的下载进度状态；本批不提交新后台任务、不改变 `submit_background_task()`、不改下载任务执行函数和线程启动行为。
  - 消费者：`DownloadEntry`、下载入口 contract tests、lazy import entrypoint governance。
  - 不改变正式交易、训练、模型 latest/history/manifest、scheduler、资金、订单或仓位语义。
- 当前效果
  - `download_entry.py` 显式 `dict[str, Any]` 当前复查计数：5 -> 0。
  - 该组件单文件 mypy 当前通过。
- 未治理项及原因
  - 文件内仍保留 4 处 `Any`，均为真实动态 Callable 边界：Streamlit live callable 与外部下载函数返回值。按 `AGENTS.md 14.1A` 口径，这类第三方/调用方动态边界不应为了清零而伪造类型。
  - 若后续要进一步收窄下载任务返回值，应先按具体下载消费者定义 Protocol 或 Result dataclass，不能在通用入口组件里猜测返回 schema。

### `enhanced_status_cache_manager.py` 缓存统计 readout 类型边界专项（2026-07-08，北京时间）

- 我们想做什么
  - 在不改变缓存读写、磁盘缓存路径、TTL、清理策略、异步 worker 或便捷函数语义的前提下，收窄增强状态缓存管理器的统计 readout 返回类型。
- 治理内容
  - 新增本地 `JsonDict = dict[str, object]`，将 `get_stats()` 返回值从显式 `dict[str, Any]` 收敛为缓存统计 JSON payload。
  - 移除未再需要的 `Any` import。
- 验证结果
  - Docker/app：`ruff check zui/services/enhanced_status_cache_manager.py` 通过。
  - Docker/app：`mypy zui/services/enhanced_status_cache_manager.py --show-error-codes --no-error-summary` 通过。
  - Docker/app：`pytest --no-cov tests/unit/zui/test_status_service_import_boundaries.py` 通过，2 passed，1 warning。
- 影响面确认
  - 数据源：内存缓存统计计数与缓存条目数量；本批不改缓存内容、不读写额外文件、不清理缓存。
  - 消费者：`EnhancedStatusCacheManager.get_stats()` 与状态服务 import boundary 测试。
  - 不改变正式交易、训练、模型 latest/history/manifest、scheduler、资金、订单或仓位语义。
- 当前效果
  - `enhanced_status_cache_manager.py` 显式 `dict[str, Any]` / `Any` 当前复查计数：1 -> 0。
  - 该服务单文件 mypy 当前通过。
- 未治理项及原因
  - 本文件当前已无显式 `dict[str, Any]` / `Any`。
  - 缓存 `value: object` 保留，因为缓存管理器本身需要承载任意对象；这是职责内动态值，不应伪造 JSON schema。

### 剩余热点 no-write 复查（2026-07-08，北京时间）

- 当前剩余热点
  - `rl_training_runtime_seat_env.py`：已清零，env state / step payload 已对齐为 `JsonDict` / `JsonRows`。
  - `rl_training_runtime_step_helpers.py`：已清零，step request / trade rows / info payload 已对齐为 `JsonRows` / `JsonDict` / `Mapping`。
  - `trading_plan_generation_service_position_sizing.py`：已清零，公开主函数签名与 diagnostics contract 已对齐为 `SignalsBySymbol` / `JsonDict`。
  - `rl_serving_runtime.py`：已清零，serving bundle / DataFrame protocol / model predict minimum Protocol 已对齐为 `JsonDict` / `SymbolDataFrames` / `Mapping`。
  - `trading_policy_service.py`：已清零，formal input/output contract 与 diagnostics 嵌套容器已对齐为 `Mapping` / `SignalsBySymbol` / `JsonDict`。
  - `trading_plan_generation_service_generate.py`：显式 `dict[str, Any]` 已清零；单文件 mypy 已通过，主编排 runtime dependency contract 已完成一轮低入侵收窄。
  - `trading_plan_page_evidence_renderers.py`：UI-only 证据展示 JSON 边界已完成收窄，显式 `dict[str, Any]` 80 -> 0，单文件 mypy 已通过。
  - `system_tools_data_service.py`：UI-only 系统工具数据服务已完成收窄，显式 `dict[str, Any]` 49 -> 0，单文件 mypy 已通过。
  - `catalog_ui_data_service.py`：UI Catalog view-model 边界已完成收窄，显式 `dict[str, Any]` 6 -> 0，单文件 mypy 已通过。
  - `alert_ssot_data_service.py`：UI Alert SSOT 只读快照边界已完成收窄，显式 `dict[str, Any]` 2 -> 0，单文件 mypy 已通过。
  - `rl_research_data_service.py`：RL研究专项 view-model 边界已完成收窄，显式 `dict[str, Any]` 11 -> 0，单文件 mypy 已通过。
  - `rl_training_data_service.py`：RL训练总览 view-model 边界已完成收窄，显式 `dict[str, Any]` 31 -> 0，单文件 mypy 已通过。
- 复查结论
  - `rg -n "dict\\[str, Any\\]" zservices -g "*.py"` 当前无命中。
  - 本轮已完成 zservices 显式 `dict[str, Any]` 清零，并完成 `generate.py` 单文件 mypy 收敛；但这不代表全仓动态类型债已经治理完成，仓库其他层仍存在大量 `dict[str, Any]`。
  - 后续若继续，应优先按真实消费者分专项推进：config/news/UI 非正式链路分层治理、测试 helper 类型收窄、核心 contract TypedDict/Protocol 化；禁止为了全仓数字清零机械改动。

### 4 路只读盘点结论（2026-07-08，北京时间）

- 本轮按“4 路只读盘点 + 主线程单点写入 + 批量验证”加速模式执行，子代理只做只读分析，主线程统一写入。
- 已采纳并落地：
  - `rl_training_runtime_promotion.py`：先做 compare/window/advisory readout/helper 类型收窄。
  - `trading_policy_service.py`：已做 `pre_policy_signals`、`reserve_release_diag`、`carry_forward_age_details` 三个 diagnostics-only 局部容器收窄。
  - `trading_plan_generation_service_trader_rl_serving.py` / `rl_training_runtime_seat_env.py`：已做 learning-intent sample map 与 episode summary/readout 合批类型收窄。
  - `trading_plan_generation_service_order_builder.py` / `trading_plan_generation_service_held_action_helpers.py`：已做订单 diagnostics 与 H3 handoff 尾部 JSON 类型边界合批收窄。
- 暂缓但可作为后续低风险候选：
  - `trading_plan_generation_service_trader_rl_serving.py`：剩余部分需要单独做 RL serving formal signal contract，不得并入低风险 readout 批次。
  - `rl_training_runtime_seat_env.py`：剩余部分需要单独做 env step/info contract，不得碰 `step/reset/observation/action/reward` 主训练语义。
- 后续继续治理时仍按 no-write 复查后小批推进，不以数字清零为目标。

## 历史归档索引

- 完整快照：`docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`
- 2026-06-20/21 的 README 瘦身、manual compat 下沉、selector repair 下沉、generate.py 壳下沉、preflight canonical 收口、local import 批次等详细记录均在完整快照中。
- 已按专题迁出当前索引：
  - `docs/tech_debt/local_import_governance.md`
  - `docs/tech_debt/shim_governance.md`
  - `docs/tech_debt/zservices_governance.md`
  - `docs/tech_debt/tool_script_thinning.md`
