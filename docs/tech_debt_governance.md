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
  - 不改变正式 scheduler stock selection 消费语义；本批未顺手治理 `scheduler_stock_selection.py`，其现有 mypy 问题需单独 no-write。
  - 测试只覆盖配置解析和治理服务契约，不触发真实下载、正式 scheduler request、订单、仓位、资金、训练 reward/observation/action 或模型产物。
- 当前效果
  - `candidate_generation_config/index_service.py` 显式 `dict[str, Any]` / `Any` 粗略计数：7 -> 0。
  - `zservices/trading/candidate_generation_config` 显式 `dict[str, Any]` 粗略计数：7 -> 0。
  - `zservices` 全体显式 `dict[str, Any]` 粗略计数：3385 -> 3376。
- 未治理项及原因
  - `scheduler_stock_selection.py` 仍存在 LocalHistoryClassifierDiag 与 StyleFitShadowRefreshSummary 相关类型问题，但它靠近正式 stock selection 编排，应单独 no-write 梳理，不能混入配置 registry 小批治理。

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

## 历史归档索引

- 完整快照：`docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`
- 2026-06-20/21 的 README 瘦身、manual compat 下沉、selector repair 下沉、generate.py 壳下沉、preflight canonical 收口、local import 批次等详细记录均在完整快照中。
- 已按专题迁出当前索引：
  - `docs/tech_debt/local_import_governance.md`
  - `docs/tech_debt/shim_governance.md`
  - `docs/tech_debt/zservices_governance.md`
  - `docs/tech_debt/tool_script_thinning.md`
