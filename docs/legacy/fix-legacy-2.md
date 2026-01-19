# fix-legacy-2.md

- 生成日期：2026-01-14
- 归档日期：2026-01-15（本文持续补充“清债过程记录”，并不代表已完全收口）
- 归档位置：docs/legacy/fix-legacy-2.md
- 阶段性收口提交（as-of 2026-01-17）：b71a52b73（风控SSOT基线 max_position_size=0.4 + diagnostics 对照补齐）、88972e3e7（成本口径回落 SSOT + 清零向后兼容 shim：stock_selector/error_types）、c27baadaf（风险观测闭环：risk_hard_limits 证据化 + tools/checks 观测脚本 + 现金-only 快照快路径）、8a40a902d（Batch-32：RiskManager 日内口径拆分记录）
- 说明：本文保留历史过程；若与当前代码冲突，以 git log（最新提交）为准。
- 目标：通过关键字扫描（兼容/旧/legacy/adapter/薄层/向后）定位迁移痕迹，
  - 前提：不影响业务能力（语义正确优先）。
  - 方向：统一设计 + 单一入口（SSOT/canonical）+ 最终零 legacy。
  - 方法：证据闭环（任务/线上/脚本/测试）达成后再删除。

- 最新决策（as-of 2026-01-17）
  - 时区 SSOT：`Asia/Shanghai`（用于 day_start 边界，以及 `max_daily_drawdown` / `daily_loss` 的日内口径）
  - 账户状态来源：UI 仅输入初始资金 + 出入金 + 手工录入成交回执；仓位/可用现金/权益由成交回执回放自动计算（避免手填仓位导致脑裂）
  - 仲裁迁移：`DoubleLayerArbitrator`（legacy）已删除；仲裁/融合角色以 `TeamDecisionCoordinator`（canonical team pipeline）为准


## 结论小结

- 当前仓库内“adapter”是架构常用命名（命中面极大），**不能将所有 adapter 一概视为技术债**；真正的技术债主要集中在“迁移期兼容包/向后兼容别名/旧接口兜底/签名兼容/静默吞错”这类“兼容语义”上。
- 最显著的“可统一、可干净收敛”的技术债面：
  - `api/*` + `zapi/endpoints/*` 的 **patch 点双入口**（`api.endpoints.get_db_adapter` vs `zapi.endpoints.evolution.get_db_adapter`）；
  - `autogen/*` 中针对 legacy scripts 的 **Backward-compatible alias / wrapper**；
  - `autogen/persistence/result_persistence.py` 的 **legacy 便利方法 + print 调试输出**；
  - `zinfra/cache_compatibility_adapter.py` 的 **旧/新缓存签名兼容分支**（可长期保留，但应收敛调用口径与移除窗口）；
  - ✅ config/config_manager.py 旧版配置管理器已清零删除（提交 1641c7761）。
- 发现至少一处“兼容层不够薄”的实现风险：`trad_data/data_mapper_legacy.py` 曾以 raw string 保留整段旧源码（即使不执行，也造成文件规模与维护噪音）；已在确认无引用后删除（走 Git 闭环）。
- `tools/checks/track_legacy_code.py` 已补齐为最小可用扫描器，并可再生生成 `docs/legacy_code_progress.json`（避免“findings 与 progress 不一致”的假治理）。

## 本轮范围（写死，as-of 2026-01-13）

- P0-1（口径漂移/双入口）：仅处理 `api/*` vs `zapi/*` 的 DB adapter patch 点漂移风险
  - 目标：`api.endpoints.get_db_adapter` **动态委托**到 `zapi.endpoints.evolution.get_db_adapter`，避免“patch 了 zapi 但 api 仍指向旧函数对象”的漂移。
  - 治理：`api.endpoints.get_db_adapter` 首次调用发出 `DeprecationWarning`（不在 import 时告警；不改变运行语义）。
  - 验收：新增/更新测试覆盖“patch zapi → api 生效”。

- P0-2（静默降级/跳过）：仅治理训练/指标适配器内的“吞错/跳过”
  - 范围：`indicators/training_adapter.py`、`indicators/training_utils_adapter.py`
  - 目标：在保持现有兼容语义的前提下，做到 **warning + 计数 + 计数可落盘证据**（best-effort）。
  - 证据落盘：原子写入 `runtime_data/legacy_fallback_counters.json`（SSOT：运行态证据；不提交 Git）。
  - 可选 strict：提供 `strict=True` 的 fail-fast（由调用方显式选择）。

- 非目标（本轮不做）：autogen/* 兼容别名清零、config/config_manager.py 迁移（后续已完成并删除，见提交 1641c7761）、以及任何生成代码重写。

## 本轮完成情况（Done，as-of 2026-01-13）

- ✅ P0-1（口径漂移/双入口）已完成
  - 实施文件：
    - `(已删除) api/endpoints.py`：`get_db_adapter()` 动态委托到 canonical，并在首次调用发出 `DeprecationWarning`
    - `zapi/endpoints/evolution.py`：作为 canonical/SSOT patch 点保留不变
  - 测试条目：
    - `tests/api/test_endpoints.py::test_api_endpoints_get_db_adapter_delegates_to_zapi`

- ✅ P0-2（静默降级/跳过）已完成
  - 实施文件：
    - `indicators/training_adapter.py`：fallback warning + 计数 + best-effort 原子写入证据；新增 `strict=True` 可选 fail-fast
    - `indicators/training_utils_adapter.py`：跳过/不支持路径升级为 warning + 计数，并支持 `strict=True`
  - 运行态证据（不提交 Git）：
    - `runtime_data/legacy_fallback_counters.json`（按模块分桶计数）
  - 测试条目（领域子集）：
    - `tests/unit/test_training_utils.py`
    - `tests/indicators/test_trend_consistency.py`

## 下一轮范围（写死，as-of 2026-01-13）

- P1-HV-1（高价值子集：输入口径错误证据化）：autogen Mongo 持久化的 invalid ObjectId 静默返回
  - 范围：`autogen/persistence/mongo_adapter.py`
  - 现状风险：上游传入非法 `generation_id` 时，会静默返回 `[]/None`，导致 UI/脚本误以为“无数据”而不是“输入口径错”，属于高概率亏钱风险（误判回测/训练/交易计划产物）。
  - 治理目标：保持返回值不变，但做到 **warning（首次）+ 计数 + 可落盘证据**（best-effort）。
  - 证据落盘：沿用 `runtime_data/legacy_fallback_counters.json`（不提交 Git）。
  - 验收：新增/更新测试覆盖“invalid id 返回不变 + 证据写入函数被调用”。

- P1-CLEAN-1（低风险清理：去重复/让代码更干净）：统一 legacy_fallback_counters 的证据写入实现
  - 范围：`indicators/training_adapter.py`、`indicators/training_utils_adapter.py`、新增一个共享工具模块（用于写入 schema_version=1 的 JSON）
  - 目标：不改业务语义，只把重复的“读取旧 JSON → 合并 modules → 原子写入”逻辑收敛为单一实现，降低未来维护噪音与不一致风险。
  - 验收：mypy/ruff 全绿；领域子集测试仍全绿；写入 JSON schema 不变（schema_version=1 + modules 分桶）。

## 下一轮完成情况（Done，as-of 2026-01-13）

- ✅ P1-HV-1 已完成：autogen invalid ObjectId 静默返回证据化
  - 实施文件：
    - `autogen/persistence/mongo_adapter.py`：非法 `generation_id` 输入的降级路径新增 warning（首次）+ 计数 + best-effort 证据落盘
  - 证据落盘（不提交 Git）：
    - `runtime_data/legacy_fallback_counters.json`（module_key=`zservices.autogen.persistence.mongo_adapter.invalid_object_id_fallbacks`）
  - 测试条目：
    - `tests/zservices/autogen/persistence/test_mongo_adapter_compatibility.py::test_invalid_generation_id_returns_empty_and_records_evidence`

- ✅ P1-CLEAN-1 已完成：legacy_fallback_counters 写入逻辑去重复
  - 新增共享模块：
    - `zinfra/utils/legacy_fallback_evidence.py`
  - 收敛重复实现：
    - `indicators/training_adapter.py`
    - `indicators/training_utils_adapter.py`
  - 验证清单（本轮已跑通）：
    - 语法闸门 + `ruff` + `mypy --strict`
    - `pytest -q tests/unit/test_training_utils.py tests/indicators/test_trend_consistency.py`

## 后续扩展范围流程（强制，避免无底洞/脑裂）


### 关键字候选集扫描（facts-only/SSOT）

- 目的：用“文件名/注释/脚本名中的关键词”生成候选集，作为调研输入；**不得仅凭关键词判定技术债**。
- 产物（不入库）：`runtime_data/legacy_keyword_scan_last.json`
  - 说明：该文件位于 `runtime_data/`（已被 `.gitignore` 忽略），每次扫描覆盖写，不会在 Git 里累积；需要清理时可手动删除。
- 生成命令（可复制即用）：
  - `docker compose exec -T app sh -lc "python tools/checks/track_legacy_code.py --write-keyword-scan-json runtime_data/legacy_keyword_scan_last.json"`
  - 默认只输出高信号分桶（会丢弃 `bucket_hint=unknown`）；如需全量候选集，追加 `--keyword-scan-include-unknown`。
- 候选关键词（可按需扩展，但必须写入本节）：
  - `legacy/compatibility/Backward-compatible/deprecate/deprecated`
  - `向后兼容/迁移期/旧版/旧入口/旧接口/薄层/shim/wrapper/alias/re-export`
  - 注意：`旧` 过于宽泛，默认扫描器不包含；如需可临时手工检索并在本节记录。
  - `fallback/skip/静默/吞错/双入口/patch/canonical/SSOT`
- 分桶规则（仅用于“提示优先级”，不是判决）：
  - `dual_entry`：双入口/SSOT/patch 点漂移风险
  - `silent_fallback`：吞错/跳过/返回空（但不中断）
  - `compat_shim`：迁移期薄层（alias/wrapper/shim/deprecate）
  - `arch_adapter`：架构适配器命名（默认非债，除非同时出现兼容语义）
  - `docs_only`：仅文档描述/治理说明
- 从候选集到工作项（必须闭环写入本文件）：
  - 先调研：找到真实调用链/引用点/契约（禁止拍脑袋）。
  - 再写死范围：新增 as-of 日期 + 目标/非目标 + 验收标准。
  - 再实施：优先“薄层委托 + deprecation + 可观测（warning+计数+证据）”，不改业务语义。
  - 最后验收：跑必跑验证清单 + 相关领域子集测试。

- 规则：任何新增治理项，必须按“先证据→再范围→再实施”的顺序推进；否则一律视为未评估、不得擅自推进。
- 流程（每次扩展都要完整走一遍）：
  - 重新调研：多关键字检索（git/rg）+ 找到真实引用点与调用链（禁止拍脑袋）
  - 写死范围：在本文件新增 as-of 日期 + 目标/非目标 + 验收标准（防止 scope creep）
  - 实施闭环：deprecation/委托/告警+计数优先；必要时提供 strict 并由调用方显式选择
  - 验证记录：跑“必跑验证清单”并再生 `docs/legacy_code_progress.json`

## 当前清债状态（2026-01-13，口径：以“零 legacy”为终局）

- 说明：本文件的“处理”分两层口径：
  - “已治理”：已把兼容点收敛为薄层（re-export/委托）+ 可观测（warning+计数）+ 契约测试/最小验证。
  - “已清零”：兼容层/旧入口/legacy 别名已满足证据闭环并删除（仓库内不再存在 legacy 内容）。
- 本文件显式条目涉及文件数：19
  - ✅ 已清零（证据闭环）：6（trad_data/data_mapper_legacy.py，autogen/evolution_zoned.py，autogen/monitor.py，autogen/persistence/__init__.py，api/*，config/config_manager.py）
  - 🟡 良性兼容壳（不引入 legacy 语义，建议最后处理）：1（`backtest/engine/backtest_engine.py`）
  - 🟥 未启动治理（仍保留较强“向后兼容/两形态兼容”语义，且缺少收敛证据）：0
  - 🟠 已治理但未清零（仍处迁移期：存在 shim/alias/wrapper/fallback；需“调用方清零 + 外部证据闭环 + 必跑验证”后删除）：13

## 共同目标与决策（2026-01-02）

- 终极目标：仓库内不再存在兼容层/薄层/向后适配/legacy 内容。
- 删除策略（外部证据强约束）：删除前必须同时满足：
  - 运行任务清单已迁移（若存在 Job/调度入口）。
  - 线上入口已迁移（服务/接口/装配点不再依赖旧入口）。
  - 脚本入口已迁移（scripts/*、scripts/ai/*、run_*.py 等）。
  - 仓内引用点清零（git grep 证据）。
  - 必跑验证清单全绿（见下节）。
- 时间目标：无硬截止，尽早；但以证据闭环为前置，不为清零牺牲业务。
- 工作准则：兼容层不得新增业务规则；不确定先补证据与契约测试。
- canonical 选择（as-of 2026-01-14）：`zservices.autogen` 为唯一业务实现（SSOT）；`autogen` 仅保留迁移期薄 façade/re-export（不得新增业务规则），在引用清零与必跑验证全绿后删除。

## 风险与规避（强制）

- 风险：误删旧入口导致线上/脚本崩溃；SSOT 漂移；静默降级。
- 规避：证据闭环 + 契约测试 + 迁移期首次告警/计数 + git revert 回滚。

## 必跑验证清单（目标：不影响业务能力）

- 基础闸门（每次 Checkpoint 必跑）：
  - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
- 全量质量闸门（Quality Checkpoint 必跑）：
  - `docker compose exec -T app sh -lc "ruff check --select E,F,B,I,UP ."`
  - `docker compose exec -T app sh -lc "mypy --strict ."`
- 领域子集（按改动域至少选 1 个）：
  - API/导入面：`docker compose exec -T app sh -lc "pytest -q tests/api/test_endpoints.py"`
  - indicators/training：`docker compose exec -T app sh -lc "pytest -q tests/unit/test_training_utils.py tests/indicators/test_trend_consistency.py"`
  - legacy 扫描器：`docker compose exec -T app sh -lc "python tools/checks/track_legacy_code.py --write-progress-json docs/legacy_code_progress.json"`
## 复核记录（2026-01-14）

- 目的：电脑重启后对齐“文档声明 vs 代码状态 vs 验证结果”，避免口径漂移。
- 复核结果：语法闸门/ruff/mypy/领域子集测试全绿；并已再生生成 `docs/legacy_code_progress.json` 对齐扫描器输出。
- 命令（可复现）：
  - `docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"`
  - `docker compose exec -T app sh -lc "cd /app && ruff check --select E,F,B,I,UP ."`
  - `docker compose exec -T app sh -lc "cd /app && mypy --strict ."`
  - `docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/api/test_endpoints.py::test_api_endpoints_get_db_adapter_delegates_to_zapi tests/unit/test_training_utils.py tests/indicators/test_trend_consistency.py tests/zservices/autogen/persistence/test_mongo_adapter_compatibility.py tests/tools/test_track_legacy_code.py"`
  - `docker compose exec -T app sh -lc "cd /app && python tools/checks/track_legacy_code.py --write-progress-json docs/legacy_code_progress.json"`


## 清债批次（2026-01-14 Batch-1）

- ✅ P2-ZI-1（zinfra 配置降级证据化）：DataSourceHelper 配置读取失败落盘证据
  - 范围：`zinfra/config/data_source_helper.py`
  - 现状风险：配置读取异常时直接降级返回默认值，仅日志可见，缺少可回放证据；容易长期漂移且难以量化。
  - 治理目标：保持返回值不变；补齐 **计数 + best-effort 落盘证据** 到 `runtime_data/legacy_fallback_counters.json`。
  - 实施：新增 `_record_fallback()` 计数并调用 `zinfra.utils.legacy_fallback_evidence.write_legacy_fallback_evidence`。
  - 测试：`tests/zinfra/test_data_source_helper_fallback_evidence.py`
- ✅ P2-ZS-1（zservices 断点续跑降级证据化）：BreakpointResumeManager in-memory fallback 证据化
  - 范围：`zservices/data/breakpoint_resume_manager.py`
  - 现状风险：Mongo 不可用时大量方法直接返回默认值（True/[]/None/0）且缺少可回放证据；容易长期漂移且排障成本高。
  - 治理目标：保持返回值不变；补齐 **warning（首个）+ 计数 + best-effort 落盘证据** 到 `runtime_data/legacy_fallback_counters.json`。
  - 测试：`tests/zservices/data/test_breakpoint_resume_manager_fallback_evidence.py`


## 清债批次（2026-01-14 Batch-2）

- ✅ P2-TD-1（trad_data 索引管理降级证据化）：IndexManager 索引/别名 JSON 读取失败证据化
  - 范围：`trad_data/index_manager.py`
  - 现状风险：索引/别名文件损坏或解析失败时会回退为空（或忽略别名）且缺少可回放证据，排障成本高。
  - 治理目标：保持回退语义不变；补齐 **warning（首个）+ 计数 + best-effort 落盘证据** 到 `runtime_data/legacy_fallback_counters.json`。
  - 测试：`tests/trad_data/test_index_manager_fallback_evidence.py`

## 清债批次（2026-01-14 Batch-3）

- ✅ P2-ZI-2（zinfra SILENT 策略证据化）：exception_handler(SILENT) 异常降级计数落盘
  - 范围：`zinfra/exception_handlers.py`
  - 现状风险：SILENT 策略在异常时直接返回 fallback_value 且不记录日志，容易形成“静默吞错”。
  - 治理目标：保持返回值语义不变、保持“无日志”语义不变；增加 **计数 + best-effort 落盘证据** 到 `runtime_data/legacy_fallback_counters.json`。
  - 频率治理：为避免异常风暴下频繁 I/O，采用 2 的幂采样写入（1/2/4/8/... 次写一次）。
  - 测试：`tests/zinfra/test_exception_handlers_silent_evidence.py`

## 清债批次（2026-01-14 Batch-4）

- ✅ P2-ZI-3（zinfra config_manager 兼容分支证据化）：UnifiedManager 旧 get_config 签名兼容路径可观测化
  - 范围：`zinfra/base/unified_base_manager.py`
  - 现状风险：迁移期支持 `config_manager.get_config(key)` 的旧签名，属于“隐式兼容”技术债，长期会拖慢清零与排障。
  - 治理目标：保持构造/配置合并语义不变；补齐 **计数 + best-effort 证据落盘** 到 `runtime_data/legacy_fallback_counters.json`。
  - 频率治理：为避免高频构造场景下写入抖动，采用 2 的幂采样写入（1/2/4/8/... 次写一次）。
  - 测试：`tests/zinfra/test_unified_base_manager_config_compat_evidence.py`
## 清债批次（2026-01-14 Batch-5）

- ✅ P3-AU-1：移除 autogen ResultPersistence.save_generation_results_legacy（仓库内已清零引用）

## 清债批次（2026-01-14 Batch-6）

- ✅ P3-AU-2：移除 autogen.generator.EvolutionGenerator 兼容别名（只保留 StrategyGenerator）

## 清债批次（2026-01-14 Batch-7）

- ✅ P3-ZS-1：移除 zservices 的 migration shim 模块（rl_training_scheduler / training_schedule_status_service）

## 清债批次（2026-01-14 Batch-8）

- ✅ P3-AU-3：移除 autogen.persistence 的 MongoAdapter 迁移期别名（只保留 MongoPersistenceAdapter）

## 清债批次（2026-01-14 Batch-9）

- ✅ P3-ZI-4: CacheCompatibilityAdapter 收敛兼容面（ttl keyword + 移除动态映射）

## 清债批次（2026-01-14 Batch-10）

- ✅ P3-ZI-5: ServiceLocator 移除未使用 cache shim（去掉动态导入与 _cache_manager）

## 清债批次（2026-01-14 Batch-11）

- ✅ P3-ZI-6: 移除 zinfra.config DataTypeCompatibility 向后兼容别名导出

## 清债批次（2026-01-14 Batch-12）

- ✅ P3-ZI-7: 移除 zinfra.base UnifiedBaseManager 向后兼容别名导出

## 清债批次（2026-01-14 Batch-13）

- ✅ P3-AU-4: 清零 autogen/evolution_zoned 迁移期别名（env_type/strategies/execute_zoned_evolution）

## 清债批次（2026-01-14 Batch-14）

- ✅ P3-AU-5: 清零 autogen/monitor 迁移期包装类（EvolutionMonitor）

## 清债批次（2026-01-14 Batch-15）

- ✅ P0-DOC-1: fix-legacy-2 文档口径纠偏（编号冲突/条目漂移/计数同步）

## 清债批次（2026-01-14 Batch-16）

- ✅ P2-AU-1: autogen/autogen_service.py 移除 print/DEBUG，统一 logger

## 清债批次（2026-01-14 Batch-17）

- ✅ P2-ZS-1: zservices/autogen/run_autogen.py 移除 print，统一 logging.debug
- ✅ P2-AU-2: autogen/run_autogen.py 降级为薄 façade（委托 canonical：zservices.autogen.run_autogen）
- ✅ P2-TST-1: 新增回归测试：tests/unit/test_autogen_run_autogen_facade.py

## 清债批次（2026-01-14 Batch-18）

- ✅ P2-SCR-1: scripts/ai/run_autogen.py 降级为薄 façade（委托 canonical：zservices.autogen.run_autogen）（已在 Batch-23 删除）
- ✅ P2-TST-2: 新增回归测试：tests/unit/test_scripts_ai_run_autogen_facade.py

## 清债批次（2026-01-14 Batch-19）

- ✅ P2-AU-3：tests/autogen 全量切到 canonical（zservices.autogen）
  - 范围：`tests/zservices/autogen/*`、`tests/zservices/autogen/persistence/*`
  - 目标：测试口径与唯一实现（SSOT）对齐，避免再出现“两套实现对照/漂移”。

- ✅ P2-AU-4：根目录 autogen 实现面清零，仅保留迁移期 shim/facade
  - 删除：`autogen/analysis/*`、`autogen/persistence/*`、`autogen/generator.py`、`autogen/monitor.py`、`autogen/search_space.py` 等重复实现
  - 保留（迁移期）：
    - `autogen/__init__.py`（声明 shim-only，禁止新增业务实现）
    - `autogen/run_autogen.py`（此前已降级为薄 façade）
    - `autogen/generated_strategy.py`（shim → `zservices.autogen.generated_strategy.GeneratedStrategy`）

- ✅ P2-ZS-2：补齐 zservices.autogen 业务能力与兼容接口（避免因清理导致能力丢失）
  - `zservices/autogen/persistence/mongo_adapter.py`：恢复/迁移为真实实现（支持 db_name 旧参数、非法 ObjectId 输入证据化）
  - `zservices/autogen/persistence/result_persistence.py`：恢复/迁移为真实实现（ResultPersistence 作为 BaseAdapter，支持 connection_string/database_name 等）
  - `zservices/autogen/generated_strategy.py`：补齐 `execute()` / `apply_decision_logic()` 兼容接口

- ✅ P2-TST-3：新增 shim 回归保护
  - `tests/unit/test_autogen_generated_strategy_shim.py`：断言 autogen shim 指向 canonical（同一类对象）

- 移除窗口（强制记录）
  - 说明：旧 class path `autogen.generated_strategy.GeneratedStrategy` 已在 Batch-20 完成迁移与兼容处理（生成端改为 zservices.* + 加载端兼容映射）。
  - 验证命令（本批次已跑通）：
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "ruff check --select E,F,B,I,UP ."`
    - `docker compose exec -T app sh -lc "mypy --strict ."`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/zservices/autogen/test_generator.py tests/zservices/autogen/test_generated_strategy.py tests/zservices/autogen/test_generator_seed_reproducibility.py tests/zservices/autogen/persistence/test_persistence_adapter_contracts.py tests/zservices/autogen/persistence/test_monitoring_persistence_integration.py tests/zservices/autogen/persistence/test_mongo_adapter_compatibility.py tests/unit/test_autogen_generated_strategy_shim.py"`
## 清债批次（2026-01-14 Batch-20）

- ✅ P2-AU-5：generator 输出 class path 迁移到 canonical（zservices.*）
  - 范围：`zservices/autogen/generator.py`
  - 目标：新生成的策略配置不再引用 `autogen.*`，从源头消除脑裂入口。

- ✅ P2-AU-6：StrategyManager 增加显式迁移映射（兼容历史 class path）
  - 范围：`strategies/strategy_manager.py`
  - 行为：当读取到 `autogen.generated_strategy.GeneratedStrategy` 时，自动映射到 `zservices.autogen.generated_strategy.GeneratedStrategy`（并 warning 一次提示更新落盘配置）。

- ✅ P2-AU-7：删除根目录 `autogen/` 目录（彻底消除脑裂入口）
  - 说明：此前 `autogen/` 已退化为 shim-only；本批次在具备“生成端迁移 + 加载端兼容映射”后，将目录清零删除。

- ✅ P2-TST-4：新增回归测试覆盖迁移映射
  - `tests/unit/test_strategy_manager_class_path_migration.py`

- 验证命令（本批次建议复跑）：
  - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
  - `docker compose exec -T app sh -lc "ruff check --select E,F,B,I,UP ."`
  - `docker compose exec -T app sh -lc "mypy --strict ."`
  - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/unit/test_strategy_manager_class_path_migration.py"`
## 清债批次（2026-01-14 Batch-21）

- ✅ P2-AU-8：移除 StrategyManager 的 class path 兼容映射（清零向后兼容语义）
  - 前置证据：已扫描 `config/` + `runtime_data/` + 常见产物目录未发现 `autogen.generated_strategy.GeneratedStrategy` 仍被引用。
  - 范围：`strategies/strategy_manager.py`
  - 说明：若未来发现外部/历史落盘文件仍引用旧 class path，应先迁移落盘内容，再恢复兼容（不建议长期保留）。

- 🧪 验证命令（本批次建议复跑）：
  - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
  - `docker compose exec -T app sh -lc "ruff check --select E,F,B,I,UP ."`
  - `docker compose exec -T app sh -lc "mypy --strict ."`
## 清债批次（2026-01-14 Batch-22）

- ✅ P2-AU-9：tests 目录命名收敛（去 autogen 噪音，减少脑裂误导）
  - 背景：autogen 已收敛到 canonical `zservices.autogen`，但测试仍位于 `tests/autogen/*`，存在命名误导。
  - 变更：将测试目录迁移为 `tests/zservices/autogen/*`（仅路径变化，测试内容与 import 语义不变）。
  - 同步：更新本文件中的可复制验证命令与测试文件头部路径声明。

- 🧪 验证命令（本批次建议复跑）：
  - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
  - `docker compose exec -T app sh -lc "ruff check --select E,F,B,I,UP ."`
  - `docker compose exec -T app sh -lc "mypy --strict ."`
  - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/zservices/autogen/test_generator.py tests/zservices/autogen/test_generated_strategy.py tests/zservices/autogen/test_generator_seed_reproducibility.py tests/zservices/autogen/persistence/test_persistence_adapter_contracts.py tests/zservices/autogen/persistence/test_monitoring_persistence_integration.py tests/zservices/autogen/persistence/test_mongo_adapter_compatibility.py"`
## 清债批次（2026-01-14 Batch-23）

- ✅ P2-SCR-2：删除 scripts/ai/run_autogen.py 迁移期 façade（清零 shim/双入口）
  - 前置证据：仓内无生产/测试代码引用该模块（仅 fix 文档与回归测试曾引用）。
  - canonical 入口：`python -m zservices.autogen.run_autogen`
  - 同步：删除 `tests/unit/test_scripts_ai_run_autogen_facade.py`（该测试仅用于保护 façade 存在）。

- 🧪 验证命令（本批次建议复跑）：
  - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
  - `docker compose exec -T app sh -lc "ruff check --select E,F,B,I,UP ."`
  - `docker compose exec -T app sh -lc "mypy --strict ."`
  - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/zservices/autogen/test_generator.py tests/zservices/autogen/test_generated_strategy.py"`
## 清债批次（2026-01-14 Batch-24）

- ✅ P0-API-REMOVE：完成 `api/*` 迁移期兼容包移除里程碑（清零双入口）
  - 删除：`api/__init__.py`、`(已删除) api/endpoints.py`
  - 说明：仓内已无 `import api` / `from api ...` 引用；迁移期测试已移除（不再维持旧 import surface）。
  - canonical：`zapi.endpoints.evolution.get_db_adapter`
  - 验证命令（本批次已跑通）：
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "ruff check --select E,F,B,I,UP ."`
    - `docker compose exec -T app sh -lc "mypy --strict ."`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/api/test_endpoints.py tests/zapi/test_endpoints.py"`

## Debt Batch (2026-01-14 Batch-25)

- P0-CONFIG-1: MoE role config SSOT + unified_config_v2 write-back (no strategies.* reverse import)
  - SSOT: `config/config.json` -> `moe.role_configs`
  - DI: inject `config.unified_config_v2.config_manager` as `"IConfigManager"` (SSOT; no facade)
  - API: `get_config/set_config/get_moe_config/update_moe_role_config(persist=...)`
  - Verified:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "ruff check --select E,F,B,I,UP ."`
    - `docker compose exec -T app sh -lc "mypy --strict ."`
    - `docker compose exec -T app sh -lc "pytest -q tests/unit/test_moe_role_config.py"`
    - `docker compose exec -T app sh -lc "pytest -q tests/contracts/test_moe_enhancement_contracts.py -k configuration_validation"`

## Debt Batch (2026-01-14 Batch-26)

- P0-CONFIG-2: remove legacy `config/config_manager.py` (repo-internal import surface cleared)
  - Status: deleted tracked file via `git rm` after clearing all in-repo imports
  - Note: `config/__init__.py` no longer exports the legacy `ConfigManager` entry; use `config.unified_config_v2` as SSOT.
## 扫描方法（可复现）

- 扫描入口（容器内执行，可复制即用）：
  - `docker compose exec -T app sh -lc "git ls-files | grep -E '(兼容|旧|legacy|adapter|薄层|向后)'"`（文件名命中）
  - `docker compose exec -T app sh -lc "git ls-files '*.py' | xargs grep -nH -E '(兼容|旧|legacy|adapter|薄层|向后|Backward)'"`（代码注释/字符串命中）

- 现实约束（必须说明）：
  - 由于 “adapter” 广泛用于架构分层/边界适配命名，导致命中数量极大；本文件采用 **“先判定是否为兼容语义，再判定是否为技术债”** 的筛选原则：
    - **优先分析**：文件名包含 `legacy`/`compatibility`/`_legacy`，或注释/文档串明确写明 `迁移期` / `Backward-compatible` / `向后兼容` / `旧版` / `薄层` 的条目；
    - **仅归类不逐行展开**：纯粹因为叫 `*adapter*` 而命中的常规适配器（属于架构模式，默认非技术债）。

## 条目分析（逐条：证据 → 技术债判定 → 统一/干净方向）

### A. 明确的迁移期兼容入口（技术债：是，建议收敛）

- `api/__init__.py`
  - 证据：注释明确“迁移期 `api.*` 兼容包入口，供测试与旧导入路径使用”
  - 技术债判定：是（迁移 shim / 旧 import surface）
  - 统一、干净方向：
    - **收敛 patch 点**到 canonical：`zapi.endpoints.evolution.get_db_adapter`
    - `api.*` 仅保留“薄层 re-export/委托”，并设定移除窗口（见本节末）
  - 停止条件：若发现生产/测试仍大量 patch `api.endpoints.*`，先迁移测试再删
  - 验证命令：
    - `git grep -nE 'from api\\b|import api\\b' -- '*.py'`

- `(已删除) api/endpoints.py`
  - 证据：`api.endpoints.get_db_adapter` 被设计为旧 patch 路径
  - 技术债判定：是（迁移 shim）
  - 风险点：patch 入口越多，越难保证“唯一事实源/唯一依赖入口”
  - 统一、干净方向：
    - 让所有测试/调用方只 patch `zapi.endpoints.evolution.get_db_adapter`
    - `api.endpoints.get_db_adapter` 退化为简单委托：`return zapi...get_db_adapter()`
  - 处理进度（as-of 2026-01-13）：
    - ✅ `api.endpoints.get_db_adapter` 改为动态委托（避免 import-time 绑定导致 patch 漂移）
    - ✅ 首次调用发出 DeprecationWarning（不在 import 时告警；不改变运行语义）
    - ✅ 新增测试覆盖：patch `zapi.endpoints.evolution.get_db_adapter` → `api.endpoints.get_db_adapter` 生效

- `zapi/endpoints/__init__.py`
  - 证据：仅 re-export evolution/get_db_adapter
  - 技术债判定：是（为兼容引入额外导入边）
  - 统一、干净方向：
    - 分阶段移除该 import（前置：所有 patch/导入迁移完毕）
    - 删除前必须跑 import-linter（分层合约）与关键测试子集

  - 处理进度（本轮已对齐实施）：
    - ✅ 不再导入 api.*
    - ✅ 仅导出 canonical 符号
- `zapi/endpoints/evolution.py`
  - 证据：get_db_adapter 只使用本地单例
  - 技术债判定：是（双入口兼容逻辑，且引入运行期动态导入分支）
  - 统一、干净方向：
    - 第一阶段：保留兼容，但在测试侧新增“只 patch 新入口”的契约测试
    - 第二阶段：删除 `import_module("api.endpoints")` 逻辑（移除动态分支），只保留本地单例/DI 覆盖
  - 处理进度（本轮已对齐实施）：
    - ✅ 已移除 api.endpoints 动态导入分支
    - ✅ 避免双入口/运行期分岔

- 移除窗口（已确认）
  - 里程碑：2026-02-01 前完成迁移并移除 `api/*` 兼容包（到期前需完成测试迁移与验证闭环）
  - ✅ 已完成：2026-01-14 已删除 `api/*` 兼容包（仓内引用清零 + 必跑验证全绿）
  - 当前进度：已将 `tests/api/test_endpoints.py` 的 patch 点迁移到 `zapi.endpoints.evolution.get_db_adapter`
  - 最小验证：
    - `git grep -nE 'api\\.endpoints' -- '*.py'`
    - `docker compose exec -T app sh -lc "cd /app && lint-imports --config pyproject.toml"`

### B. legacy scripts / backward-compatible 别名（技术债：是，建议集中治理）

- `autogen/evolution_zoned.py`
  - 证据（历史）：曾存在 `Backward-compatible` 迁移期别名（`env_type` / `strategies` / `execute_zoned_evolution`），用于旧脚本/旧调用口径。
  - 技术债判定：是（迁移期别名/旧入口）
  - 清零策略：先清零仓内调用点（scripts/tests），再删除别名入口与计数器（避免“删入口但调用方仍在用”导致崩溃）。
  - 处理进度（已清零，as-of 2026-01-14 Batch-13）：
    - ✅ 删除别名：`ZonedEvolutionResult.env_type` / `ZonedEvolutionResult.strategies` / `ZonedEvolutionRunner.execute_zoned_evolution`
    - ✅ 迁移调用方：`scripts/ai/run_autogen.py`（已删除，入口收敛到 canonical）
    - ✅ 删除兼容契约测试：`tests/zservices/autogen/test_evolution_zoned_compatibility.py`
- `autogen/generator.py`（存在 legacy alias 注释）
  - 技术债判定：是（旧 import surface）
  - 统一、干净方向：与上条一致，要求“薄层 re-export/委托 + 可检索移除窗口”

  - 处理进度（本轮已做治理增强）：
    - ✅ EvolutionGenerator 改为按需解析：访问旧名时输出 DeprecationWarning（导入模块不告警）
    - ✅ 测试覆盖：`tests/zservices/autogen/test_generator_seed_reproducibility.py`（导入面/可复现性）+ `tests/zservices/autogen/test_generator.py`（功能回归）
- `autogen/monitor.py`
  - 证据（历史）：曾存在 `Backward-compatible wrapper for legacy scripts.`（`EvolutionMonitor` 兼容包装类）。
  - 技术债判定：是（legacy wrapper / 迁移期旧入口）
  - 清零策略：先清零仓内引用点，再删除包装类与兼容测试（避免外部脚本误用时“静默继续跑”）。
  - 处理进度（已清零，as-of 2026-01-14 Batch-14）：
    - ✅ 删除 `EvolutionMonitor` 兼容包装类与 `_legacy_evolution_monitor_init_calls`
    - ✅ 迁移内部引用：`autogen/autogen_service.py` 改用 `StrategyEvolutionMonitor`
    - ✅ 删除兼容契约测试：`tests/zservices/autogen/test_monitor_compatibility.py`

### C. autogen 持久化兼容（技术债：是，建议收敛并去除 print）

- `autogen/persistence/__init__.py`
  - 证据（现状）：仅导出 `MongoPersistenceAdapter` / `FileSystemAdapter` / `ResultPersistence` 等 canonical 符号；不再导出 `MongoAdapter`。
  - 技术债判定：否（历史 `MongoAdapter` 迁移期别名已清零）
  - 处理进度（已清零，as-of 2026-01-14 Batch-8 / P3-AU-3）：✅ 已移除 `MongoAdapter` 兼容别名

- `autogen/persistence/mongo_adapter.py`
  - 证据：对 `db_name`（legacy）参数名做兼容映射；对非法 ObjectId 输入按兼容语义降级为“无数据”。
  - 技术债判定：是（参数/输入口径兼容）
  - 统一、干净方向：
    - 将兼容参数名映射收敛到“最靠近入口”的位置（建议只在 `__init__` / factory 做一次），避免散落到多处
    - 为兼容参数名增加契约测试（避免“映射错但不崩”）
  - 处理进度（本轮已做治理增强）：
    - ✅ `db_name` 覆盖 `database_name` 时输出 warning（不改变默认选择）
    - ✅ 契约测试覆盖：`tests/zservices/autogen/persistence/test_mongo_adapter_compatibility.py`

- `autogen/persistence/result_persistence.py`
  - 证据：`save_generation_results_legacy`；且存在 `print(...)` 调试输出
  - 技术债判定：是（legacy 便利方法 + 禁用的打印日志模式）
  - 处理进度（已完成一部分）：
    - ✅ 已将 `print` 替换为统一 logger（不改变返回值与落盘结构）
    - ✅ 修复该模块的历史缩进问题，确保测试可导入与可收集
    - ✅ `save_generation_results_legacy` 首次调用输出 warning + 计数（避免静默继续用旧口径）
    - ✅ 集成测试断言该 warning 存在：`tests/zservices/autogen/persistence/test_monitoring_persistence_integration.py`
    - ⏳ `*_legacy` 方法是否删除：暂不删除（避免影响外部脚本/测试），后续以“调用方清零”为前置条件再移除
  - 后续统一方向：
    - 将调用方逐步迁移到 canonical 方法（例如 `save_generation_results` 接收统一结构）
    - 当 `save_generation_results_legacy` 无引用后再删除，并以契约测试确保下游期望的数据结构仍被满足
  - 验证命令：
    - `git grep -n 'save_generation_results_legacy' -- '*.py'`

### D. 回测兼容入口（技术债：低；属于“良性兼容”，建议保留但监控）

- `backtest/engine/backtest_engine.py`
  - 证据：明确写明“唯一真实实现委托给 RealDailyBacktestEngine”“fail-fast 禁止假数据”
  - 技术债判定：弱（更像“兼容壳”，但语义清晰、单一真实实现、fail-fast）
  - 统一、干净方向：
    - 继续保持：旧类名只是入口壳；核心语义/实现只存在于 `RealDailyBacktestEngine`
    - 任何新能力只加在真实实现，不在壳里加业务规则

### E. 训练域兼容（技术债：中；重点关注“静默吞错/跳过”）

- `indicators/training_utils_adapter.py`
  - 证据：`未支持的 func：跳过（保持兼容，不抛异常）`；异常捕获后返回原数据副本
  - 技术债判定：是（静默降级风险：算错但不崩）
  - 统一、干净方向（两阶段）：
    - 最小入侵：对“未支持 func”至少 `logger.warning + 计数`，并在训练评估报告中落盘（便于治理）
    - 长期最优：拆分为
  - 处理进度（本轮已对齐实施）：
    - ✅ 默认 warning+计数；可 strict=True fail-fast
    - ✅ 测试：tests/unit/test_training_utils.py
      - `*_legacy_*`：只服务旧调用形态（Series 模式），允许有限默认值，但必须记录 evidence；
      - `*_strict_*`：新口径严格校验 functions 列表，未支持即 fail-fast（由调用方显式选择）
  - 停止条件：如果训练域依赖“跳过不抛”的行为（业务上需要确认），先固化契约再改

- `indicators/training_adapter.py` / `indicators/manager.py`
  - 证据：多处“保持向后兼容性”“兼容两种调用形态/旧行为”
  - 技术债判定：中（若仅做参数别名/形态兼容可接受；若包含 silent fallback 则为高风险）
  - 统一、干净方向：
    - 把“兼容形态”收敛为 1 个明确入口（推荐在 service 层），并用契约测试锁定 I/O
    - 对空仓库/空数据等场景坚持 fail-fast 或显式返回 `no_data` 状态，禁止“看起来像真的”
  - 处理进度（本轮已做治理增强）：
    - ✅ `indicators/manager.py`：移除 `print()`，统一改为 `logger.warning(...)`（避免静默/非结构化输出）
    - ✅ `indicators/training_adapter.py`：对 RSI/MACD/BB 的“异常降级为空结果”增加 warning+计数（仍保持返回空结果以不破坏现有链路）
  - 后续清零路径（外部证据闭环后执行删除）：
    - 迁移所有调用方：从 `indicators.training_adapter` / `indicators.manager` 收敛到单一 canonical 入口
    - `git grep` 引用清零 + 必跑验证全绿后，删除上述兼容实现/导出面

### F. 配置系统旧入口（技术债：高；建议分阶段退场）

- `config/__init__.py`
  - 证据：同时导出 `unified_config_v2` 与 `ConfigManager`（旧入口）
  - 技术债判定：是（双入口长期并存会造成 SSOT 漂移）
  - 统一、干净方向：
    - 明确 SSOT：以 `zinfra.config.*_settings` / `UnifiedConfigManagerV2` 为唯一事实源
    - `config/*` 逐步降级为只读 façade（必要时仅 re-export），最终移除旧 `ConfigManager`
  - 处理进度（本轮已做治理增强）：
    - ✅ 补充 SSOT/迁移期约束声明（明确薄层边界）
    - ✅ 旧入口导入失败时输出 warning 并回退到新入口（不改变默认行为）

- ✅ config/config_manager.py（已删除，提交 1641c7761）
  - 说明：SSOT 已收敛到 config.unified_config_v2；MoE role_configs 写回由 UnifiedConfigManagerV2.update_moe_role_config(..., persist=True) 提供。

### G. 数据映射 legacy shim（技术债：是；已删除闭环）

- `trad_data/data_mapper_legacy.py`
  - 证据：文件头写明 `Legacy compatibility shim`，真实实现位于 `trad_data.data_mapper.DataSourceMapper`；但同时保留大段 `_LEGACY_SOURCE` raw string
  - 技术债判定：是（兼容层不够薄 + 文件规模噪音）
  - 现状证据：未发现 python 引用点（`git grep -n data_mapper_legacy` 为空）
  - 统一、干净方向：
    - 已执行：删除该文件（走 Git 闭环）
    - 若外部生态仍引用：保留为薄层 `from .data_mapper import DataSourceMapper` + `__all__`，并设移除窗口

### H. 缓存兼容适配器（技术债：中；可长期保留但需治理）

- `zinfra/cache_compatibility_adapter.py`
  - 证据：对 legacy `set(key, value)` vs unified `set(key, value, ttl)` 做 TypeError fallback
  - 技术债判定：是（签名兼容分支）
  - 统一、干净方向：
    - 明确“统一缓存接口”契约（只允许一种签名），兼容逻辑仅在单点保留
    - 给出移除窗口：当所有 cache manager 实现都支持统一签名后，删除 fallback
  - 证据链：生产代码与大量测试在用（不能直接删）
  - 处理进度（本轮已做治理增强）：
    - ✅ 增加 fallback 使用计数（可观测），避免“兼容分支使用量未知”导致长期漂移

### I. legacy 治理工具（技术债：是；影响清理闭环可信度）

- `tools/checks/track_legacy_code.py`
  - 证据：已实现最小可用扫描器（可再生 JSON）
  - 技术债判定：是（治理工具不工作/无产出）
  - 风险点：无法提供“遗留项清单/阶段进度/回归守门”，会导致 legacy 清理缺少证据闭环
  - 统一、干净方向：
    - 要么补齐实现（输出稳定 JSON/Markdown 报告，并与 `docs/legacy_code_progress.json` 对齐）
    - 要么删除该工具与对应文档（避免“看起来有治理但实际上没有”）

  - 处理进度（本轮已对齐实施）：
    - ✅ build_legacy_report/collect_legacy_files 可用
    - ✅ 测试：tests/tools/test_track_legacy_code.py
- `docs/legacy_code_progress.json`
  - 证据：2026-01-14 已再生生成并对齐 schema（total_findings 以该 JSON 为准）
  - 约束：每次 `tools/checks/track_legacy_code.py` 规则更新后，必须重新再生生成该 JSON（避免进度口径漂移）
  - 技术债判定：是（治理度量不可用/不一致）

## “统一、干净”的优化设计建议（不写代码版）

- 设计目标（与 `DESIGN.md` 对齐）：
  - 单一事实源（SSOT）：配置/门禁/计划产物等必须从 canonical 入口产生，兼容层只做薄委托
  - 兼容层必须“薄”：只允许 re-export / alias / 简单委托；禁止新业务规则、禁止静默吞错
  - 分层合约优先：任何收敛/迁移必须不破坏 import-linter 分层方向；跨层装配只在 `bootstrap_app_services.py`

- 统一策略（建议作为后续任务的“工作条款”）：
  - **兼容入口收敛**：每个领域只允许 1 个 canonical 入口；旧入口必须声明“移除窗口 + 验证命令”
  - **兼容行为显式化**：把“兼容形态/旧参数名/旧返回格式”写成 contract（最小字段/状态枚举），并用测试锁定
  - **禁止静默降级**：凡遇到“旧行为跳过/吞异常”，必须至少记录日志+计数；关键链路要 fail-fast 或产出明确 `status=no_data/error`

## 已确认（决策记录）

- ✅ 接受将 `api.*` 定义为迁移期薄层，并设定里程碑：2026-02-01 前完成迁移并移除。
- ✅ `indicators/training_utils_adapter.py`：未支持 func 从静默跳过升级为告警+计数，并提供 `strict=True` 的 fail-fast。
- ✅ 允许删除 `trad_data/data_mapper_legacy.py`（已走 Git 闭环删除）。
- 🔄 其余技术债：按“单任务单层 + 最小验证 + Checkpoint 提交”持续推进。
  - 处理进度（本轮已对齐实施）：
    - ✅ summary/progress 不再出现 total_findings vs 0
    - ⚠️ 该 JSON 是扫描度量，不代表清零完成

## 清债批次（2026-01-16 Batch-27）

- ✅ P2-MOE-1（MoE 配置口径收敛 + 清零死配置）：gating_network/config drift 清理
    - 目标：MoE 门控网络配置以 moe.gating_network_params 为唯一 SSOT；特征工程以 moe_detailed.feature_engineering 为 SSOT；删除已无消费方的 moe_detailed.gating_network。
    - 实施：
    - strategies/moe/gating_network.py：create/_load_config 改为优先读取 moe.gating_network_params，并保留 moe.gating_network 作为迁移期 legacy fallback（薄映射，无新业务规则）。
    - strategies/moe/feature_builder.py：config_manager 读取点改为 moe_detailed.feature_engineering，并将 cache_ttl_hours 映射为 FeatureBuilder 的 cache_ttl（秒）；保持默认行为不变。
    - config/config.json：删除 moe_detailed.gating_network（无引用死配置），避免双口径。
    - 验证：
    - docker compose exec -T app sh -lc cd /app && python tools/checks/no_pyc_syntax_gate.py
    - docker compose exec -T app sh -lc cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/contracts/test_moe_enhancement_contracts.py tests/strategies/moe/test_gating_network.py
  - 备注：此批次不改变交易决策语义；只修复写了配置但不生效/读错 key类漂移风险。
## Debt Batch (2026-01-16 Batch-28)

- DONE P2-SCR-2: remove obsolete debug scripts (import/path probes)
  - Deleted: scripts/debug_import.py, scripts/debug_data_processor_import.py
  - Evidence: git grep -n "debug_import" -- "*.py" is empty
  - Evidence: git grep -n "debug_data_processor_import" -- "*.py" is empty
  - Verify: docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"

## 清债批次（2026-01-16 Batch-29）

- ✅ P3-ACC-1: 新增账户对账证据 SSOT（AccountReconciliationService）
  - 提交：`7ef096e9e`
  - 说明：对账报告仅用于“证据闭环/发现真实问题”，不参与交易计划生成（避免脑裂）。
  - 验证（已跑）：
    - docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"
    - docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/unit/zservices/accounting/test_account_reconciliation_service.py"

## 清债批次（2026-01-16 Batch-30）

- ✅ P3-RISK-1: 风控配置去兼容别名（get_risk_config/base_*）+ RiskManager 使用 canonical SSOT
  - 提交：`39d43fd0d`
  - 变更点：删除 `config.get_risk_config()` 兼容入口；RiskManagementConfig 只解析 canonical `max_*`；避免长期携带 legacy alias。
  - 验证（已跑）：
    - docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"
    - docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/strategies/test_risk_manager_hard_limits.py tests/contracts/test_unified_config_v2_contract.py"

## 清债批次 (2026-01-16 Batch-31)

- DONE P3-ACC-2: 账户快照 SSOT 补齐 intraday_peak_portfolio_value (为"日内最大回撤"口径做准备)
  - 提交: `1b6eb3b93`
  - 变更点: `account_snapshot_last.json`/history 与 `account_config.risk_inputs` 增加 `intraday_peak_portfolio_value`
  - 说明: 本批次只补齐 SSOT 字段与测试, 不改变 RiskManager 的消费口径与交易计划行为
  - 验证(已跑):
    - docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"
    - docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/unit/zservices/accounting/test_account_snapshot_service.py"

## 清债批次 (2026-01-16 Batch-32)

- DONE P3-RISK-2: RiskManager 区分 daily_drawdown vs daily_loss (intraday_peak 优先)
  - 提交: `858e4ed09`
  - 语义:
    - daily_loss = day_start -> current (权益口径, 含浮盈浮亏)
    - daily_drawdown = intraday_peak -> current (若提供 intraday_peak; 否则回退 day_start)
  - 影响: 当 intraday_peak > day_start 且回撤发生时, daily_drawdown 可能显著大于 daily_loss, 从而更早触发 `max_daily_drawdown` 硬限制
  - 验证(已跑):
    - docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"
    - docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/strategies/test_risk_manager_hard_limits.py"

## 清债批次 (2026-01-17 Batch-33)

- DONE P3-RISK-OBS-1: 风险观测闭环（facts-first），补齐“可回放证据”但不改变默认下单语义
  - 提交: `c27baadaf`
  - 目标:
    - 能从本地 SSOT/手工账本派生 account_config，使 trading_plan 产物稳定携带 `diagnostics.*.risk_hard_limits`
    - 通过只读脚本统计 risk_blocked 的原因分布/阈值配置轮廓，支撑后续“阈值治理”与市场环境自适应（facts-only）
  - 实施:
    - `zservices/accounting/account_snapshot_service.py`: cash-only 快路径（无持仓时不依赖 UnifiedDataManager 行情，也能产出 snapshot/account_config），确保 UI/手工账本流程可用
    - `zservices/trading/trading_plan_generation_service.py`: `diagnostics.executable_orders.risk_hard_limits` 增补 evidence/thresholds；新增 `diagnostics.risk_recommendations`（facts-only，建议缩放 exposure 类阈值，不触碰 drawdown 护栏）
    - `tools/checks/run_trading_plan_risk_obs.py`: 隔离生成观测 plan（写入 `runtime_data/test_unified/*` 与 `reports/trader_plans_risk_obs/*`）
    - `tools/checks/observe_trading_plan_risk.py`: 只读扫描 trading_plan 产物，汇总 risk_status/reasons/threshold_profiles
  - 验证(已跑):
    - docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"
    - docker compose exec -T app sh -lc "cd /app && pytest -q tests/unit/zservices/accounting/test_account_snapshot_service.py::test_cash_only_snapshot_does_not_require_data_manager"
    - docker compose exec -T app sh -lc "cd /app && python tools/checks/run_trading_plan_risk_obs.py --as-of-date 2026-01-16"
    - docker compose exec -T app sh -lc "cd /app && python tools/checks/observe_trading_plan_risk.py --root reports/trader_plans_risk_obs --json"

## 清债批次 (2026-01-17 Batch-34)

- DONE P3-COST-SSOT-1 + P3-SHIM-0: 成本口径回落 SSOT + 清零两处向后兼容 shim
  - 提交: `88972e3e7`
  - 目标:
    - 避免工具/脚本的旧默认值覆盖用户已确认的 SSOT（佣金万分之 1.2 = 0.00012）
    - 以删除为完成标准，移除无人引用的向后兼容入口，降低同名文件/导入面脑裂风险
  - 实施:
    - `tools/trade_gate/offline_compare.py`: `--commission/--slippage` 默认改为 None -> 回落到 `config.backtest` SSOT（不再隐式默认 0.001）
    - `strategies/stock_selector.py`: 向后兼容 shim 已清零删除（canonical: `strategies/stock_selector_moe.py`）
    - `share/exceptions/error_types.py`: 向后兼容 shim 已清零删除（canonical: `share/types/error_types.py`）
    - 同步引用: `strategies/ai_role_registry.py`、`share/exceptions/__init__.py`、`share/exceptions/error_response.py`、`docs/ai_roles/ai_collaboration_guide.md`
  - 验证(已跑):
    - docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"
    - docker compose exec -T app sh -lc "cd /app && pytest -q tests/contracts/test_share_exceptions.py tests/test_import_paths.py tests/unit/zservices/test_trade_gate_offline_compare_service.py"

## 清债批次 (2026-01-17 Batch-35)

- DONE P3-RISK-BASE-1: 风控 SSOT 基线 max_position_size=0.4（集中风格基线）+ diagnostics 对照补齐
  - 提交: `b71a52b73`
  - 目标:
    - 将集中风格的单票仓位上限基线明确落入 SSOT（默认 0.4），避免口径漂移
    - 仅影响 exposure：通过 diagnostics 给出 base vs cap 后 effective 的对照证据，为 B→A 晋升做准备
  - 实施:
    - `config/config.json` + `config/unified_config_v2.py`: `risk_management.max_position_size` 0.3 → 0.4
    - `zservices/trading/trading_plan_generation_service.py`: `diagnostics.risk_recommendations` 增加 base/effective 字段；无 `risk_hard_limits` 时回落到 SSOT 阈值
    - `tools/checks/run_trading_plan_risk_obs.py`: 引入 run_id 避免多次运行导致账本状态串跑；summary 输出 risk_recommendations
    - `tools/checks/observe_trading_plan_risk.py`: 汇总 cap/base/effective 分布（便于后续调参观测）
  - 验证(已跑):
    - docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"
    - docker compose exec -T app sh -lc "cd /app && pytest -q tests/contracts/test_unified_config_v2_contract.py tests/strategies/test_risk_manager_hard_limits.py tests/unit/zservices/test_trading_plan_generation_evidence.py tests/unit/zservices/test_trade_gate_offline_compare_service.py"
    - docker compose exec -T app sh -lc "cd /app && python tools/checks/run_trading_plan_risk_obs.py --as-of-date 2026-01-16"

## 清债批次 (2026-01-17 Batch-36)

- DONE P3-SPLIT-1: 清理未引用的同名实现，降低“同名文件/导入面脑裂”风险
  - 目标:
    - 删除仓库内未被任何业务逻辑消费的重复实现文件，避免后续误导与重复治理
  - 实施:
    - 删除未引用实现: `zservices/registry/unified_service_registry.py`
  - 说明:
    - 当前实际使用路径仍以 `zservices/services/unified_service_registry.py` 为准；本批次仅做“死文件清零”，不改变生产语义

## 清债批次 (2026-01-17 Batch-37)

- DONE P3-SPLIT-2: 清零 zservices/data 的“文档稳定入口”薄 façade，统一到 core 路径
  - 目标:
    - 避免 `zservices/data/*` 出现“看似 canonical 但实际只是转发”的薄入口，减少同名文件误导与脑裂风险
  - 实施:
    - 删除薄 façade:
      - `zservices/data/unified_download_core.py`
      - `zservices/data/gap_detector.py`
      - `zservices/data/metadata_manager.py`
    - 同步文档引用到 canonical:
      - `docs/DATA_TYPE_CLASSIFICATION_AND_DOWNLOAD_STRATEGY.md`
      - `docs/architecture/completeness_validation_vs_gap_detection_20251104.md`
      - `docs/implementation/COMPLETE_REPORT.md`
  - 说明:
    - 若未来确需“稳定入口”，应优先通过 `zservices.data.core.__init__` 的显式导出实现（而非散落多个同名转发模块）

## 清债批次 (2026-01-17 Batch-38)

- DONE P3-SHIM-1: 清零 strategies.moe.evaluators 的 legacy patch-path shim
  - 目标:
    - 删除纯 re-export 的迁移期 shim，统一到 canonical import surface，避免长期保留“旧 patch 点”
  - 实施:
    - 删除 shim 包: `strategies/moe/evaluators/*`
    - 更新测试 patch 点: `tests/unit/test_enhanced_evaluators_new.py` 改为 patch canonical `strategies.ai_traders.evaluators.rl_enhanced.*`
  - 说明:
    - 本批次只调整测试 patch 路径 + 删除 shim；不改变 evaluator 的业务实现与行为

## 清债批次 (2026-01-17 Batch-39)

- DONE P3-DOC-2: readme2 清零删除（避免“向后兼容叙事”长期误导）
  - 目标:
    - 删除历史长文档入口，统一文档入口到 `README.md` / `DESIGN.md` / `docs/*`，减少脑裂来源
  - 实施:
    - 删除：`readme2.md`
    - 删除维护脚本：`tools/dev/update_readme2.py`、`tools/dev/update_readme2.bat`
    - 同步引用：
      - `README.md`
      - `docs/system_investigation_report.md`
  - 说明:
    - 若未来确需“操作指南索引”，建议在 `docs/` 下新增小而准的 guide（而非单一巨型 readme2）

## 清债批次 (2026-01-17 Batch-40)

- DONE P3-SPLIT-3: 删除未引用的 service_registry_adapters 重复实现（消除同名文件误导）
  - 目标:
    - 清理 `zservices/registry/*` 内未被任何业务逻辑消费的重复实现，减少后续误用/脑裂
  - 实施:
    - 删除未引用实现: `zservices/registry/service_registry_adapters.py`
  - 说明:
    - canonical 仍以 `zservices/services/service_registry_adapters.py` 为准（本批次不改行为，仅清零死文件）

## 清债批次 (2026-01-17 Batch-41)

- DONE P3-SPLIT-4: 收敛 mapping SSOT：删除 zservices.utils.mapping 重复实现（统一到 zcore.mapping）
  - 目标:
    - 消除 zservices 与 zcore 两套 UnifiedMapper/MarketEnv 的并行实现，降低同名模块误导与口径漂移风险
  - 实施:
    - 更新：`zservices/autogen/data_partitioner.py` 改用 canonical：`zcore.mapping.unified_mapper.MarketEnv`
    - 更新：`tools/dev/import_mapping.py` 将旧 mapping 导向 `zcore.mapping.*`
    - 删除重复实现目录：`zservices/utils/mapping/*`（含 mapping_config.json）
  - 说明:
    - canonical UnifiedMapper/MarketEnv 以 `zcore/mapping/unified_mapper.py` 为准；本批次不引入新业务规则，仅做入口收敛与死代码清零

## 清债批次 (2026-01-17 Batch-42)

- DONE P3-SPLIT-5: IndexDataHandler 清零双入口（统一到 zservices.data.handlers）
  - 目标:
    - 删除仅被测试引用的 `zservices.handlers.*` 入口，避免与 `zservices.data.handlers.*` 并行导致导入面脑裂
  - 实施:
    - 更新测试引用到 canonical：`zservices.data.handlers.index_data_handler.IndexDataHandler`
      - `tests/zservices/handlers/test_index_handler.py`
      - `tests/integration/test_async_download_handlers.py`
    - 删除迁移期入口包：`zservices/handlers/*`
  - 验证:
    - 语法闸门 + 相关测试用例（见本批次提交）

- DONE P3-CLEAN-2: 删除未引用的 NewsDataDownloader 重复实现（zservices/services）
  - 目标:
    - 移除仓内无引用的并行实现，降低后续误用与“舱外网络”误导风险
  - 实施:
    - 删除：`zservices/services/news_data_downloader.py`（仓内无 import 引用）


- 补充修复（同批次）
  - `zservices/data/data_download_service_impl.py`: start_download 调用 handler.download_data 前剔除 metadata 中的 internal_call，避免重复传参 TypeError
  - `zservices/data/handlers/index_data_handler.py`: 增加 internal_call 防递归保护，并补齐 result 的 status/success 最小契约

## 清债批次 (2026-01-17 Batch-43)

- DONE P3-SPLIT-6: ErrorStatusHandler 清零双入口（统一到 zservices.data.error_status_handler）
  - 目标:
    - 删除 zservices 顶层 re-export 入口，避免与 data 模块并行导致导入面脑裂
  - 实施:
    - 更新测试引用：	ests/conftest.py 改为 import zservices.data.error_status_handler.ErrorStatusHandler
    - 更新单例重置路径：	ests/base/test_mixins.py
    - 删除：zservices/error_status_handler.py

## 清债批次 (2026-01-17 Batch-44)

- DONE P3-CLEAN-3: 删除未引用的 performance_utils 重复实现（消除同名文件误导）
  - 目标:
    - 清理 `zservices/performance/*` 内未被任何业务逻辑消费的重复实现，减少后续误用/脑裂
  - 实施:
    - 删除未引用实现：`zservices/performance/performance_utils.py`
  - 说明:
    - 本仓库内未发现对 `zservices.performance.*` 的 import 引用（排除缓存目录）
    - 如未来确需该能力，建议以更库化的 `zservices/monitoring/performance/performance_utils.py`
      为候选入口（本批次不做行为迁移，仅清零死文件）
## 清债批次 (2026-01-17 Batch-45)

- DONE P3-SPLIT-7: DataStatusChecker 清零双入口（统一到 zservices.monitoring）
  - 目标:
    - 消除 `zservices.utils.*` 与 `zservices.monitoring.*` 并行实现导致的“同名文件/导入面脑裂”
    - 修复 utils 版本 `check_data_status()` 伪造 exists=True 的问题（不符合 fail-fast 与真实业务语义）
  - 实施:
    - 统一 import 到 canonical：`zservices/monitoring/data_status_checker.py`
    - 更新引用点：
      - `zservices/data/data_operation_service.py`
      - `zservices/data/data_operation_service_orchestration_mixin.py`
      - `zservices/governance/adapters/unified_data_downloader_adapter.py`
      - `zui/services/shared_resources.py`
      - `tests/ui/services/test_shared_resources.py`
    - canonical 入口对齐“路径 SSOT”：
      - 默认 data_dir 改为 `zinfra.config.path_settings.resolve_data_dir(DEFAULT_DATA_DIR)`
      - 元数据读取对齐 DataMetaManager：`<TRAD_DATA_ROOT>/metadata/stock/metadata.json`
      - 股票文件检查覆盖 unified/raw/stock + daily + 极旧 stocks 目录（优先 canonical）
    - 删除旧入口实现：`zservices/utils/data_status_checker.py`
  - 验证:
    - 语法闸门 + UI shared_resources 相关单测（见本批次提交）
## 清债批次 (2026-01-17 Batch-46)

- DONE P3-CLEAN-4: 删除未引用的 DataGapAnalyzer 占位实现（清零 mock_data）
  - 目标:
    - 移除 `zservices/data/unified_downloader/data_gap_analysis.py` 的占位/伪实现（返回 mock_data），避免误用与测试/生产语义漂移
  - 实施:
    - 删除：`zservices/data/unified_downloader/data_gap_analysis.py`
    - 更新导出：`zservices/data/unified_downloader/__init__.py` 移除 DataGapAnalyzer
  - 说明:
    - 本仓库内未发现对 DataGapAnalyzer 的引用（排除缓存目录）；删除不影响现有下载管线
## 清债批次 (2026-01-17 Batch-47)

- DONE P3-CLEAN-5: 删除未引用的 service_health 死代码（含舱外/网络健康检查占位）
  - 目标:
    - 清理 `zservices/data/service_health.py`：包含 requests/HTTP 探测与占位 health server，且仓内无 import 引用，易误导为“生产健康检查入口”
    - 对齐“仓库无舱外脚本访问”原则：避免遗留网络探测/依赖检查脚本被误接入生产链路
  - 实施:
    - 删除：`zservices/data/service_health.py`
  - 说明:
    - 本批次不改任何业务逻辑，仅清零死文件；健康检查以 governance/health_monitor 等 canonical 机制为准
## 清债批次 (2026-01-17 Batch-48)

- DONE P3-CLEAN-6: 删除未引用的 EnvPolicy 伪实现（避免固定阈值误导风控/仓位）
  - 目标:
    - 清理 `zcore/position_sizing/env_policy.py`：当前实现返回固定波动率/固定阈值，若被误用会产生“看起来智能但实际硬编码”的风险敞口偏差
    - 在未完成真实数据链路与业务契约前，宁可缺失并 fail-fast，也不保留伪实现入口
  - 实施:
    - 删除：`zcore/position_sizing/env_policy.py`（仓内无 import 引用）
## 清债批次 (2026-01-17 Batch-49)

- DONE P3-SPLIT-8: SSOTEvaluator 双实现收敛（canonical = zcore.evaluation）
  - 目标:
    - 消除 zcore.evaluation vs zcore.algorithms.evaluation 的重复实现漂移，避免同名类在不同路径下行为不一致
    - 移除 zcore.evaluation.ssot_evaluator 中的字符串动态导入/占位 analyzer（避免静默返回空指标）
  - 实施:
    - canonical 保留：`zcore/evaluation/ssot_evaluator.py`（仅依赖注入 analyzer；不再 string-import zservices）
    - legacy 路径降级为薄 re-export：`zcore/algorithms/evaluation/ssot_evaluator.py`
    - 兼容点：支持 analyzer.run_analysis()；对旧 analyzer 提供 get_analysis_results() 兜底（迁移期）
  - 验证:
    - 语法闸门 + SSOT adapter 集成测试（见本批次提交）
## 清债批次 (2026-01-17 Batch-50)

- DONE P3-SPLIT-9: DynamicParameterAdjuster 收敛 + 移除 zcore->zservices 动态导入
  - 目标:
    - 消除 zcore.evaluation vs zcore.algorithms.evaluation 的重复实现漂移（同名类多入口）
    - 纠正分层违规：zcore 不应动态导入 zservices 作为 logger（不影响业务能力，仅影响日志路径）
  - 实施:
    - canonical 保留：`zcore/evaluation/dynamic_parameter_adjuster.py`
      - 删除 importlib + zservices.monitoring.logging.log_config 的动态导入；回退为标准 logging.getLogger
    - legacy 路径降级为薄 re-export：`zcore/algorithms/evaluation/dynamic_parameter_adjuster.py`
  - 验证:
    - 语法闸门 + import smoke（见本批次提交）
## 清债批次 (2026-01-17 Batch-51)

- DONE P3-SPLIT-10: zcore.algorithms.evaluation 奖励栈收敛（降级为薄 facade）
  - 目标:
    - 收敛 zcore.evaluation vs zcore.algorithms.evaluation 的重复实现（奖励函数/注册表/工厂），避免两套口径并行漂移
    - 让 algorithms.evaluation 成为可删除窗口内的薄 re-export，而非真实实现
  - 实施:
    - 将以下模块降级为 re-export（canonical = zcore.evaluation）：
      - `zcore/algorithms/evaluation/__init__.py`
      - `zcore/algorithms/evaluation/enhanced_reward_mechanism.py`
      - `zcore/algorithms/evaluation/reward_registry.py`
      - `zcore/algorithms/evaluation/reward_factory.py`
      - `zcore/algorithms/evaluation/reward_functions.py`
    - 内部引用同步：`zcore/algorithms/evaluation/rl_model_manager.py` 改为导入 canonical `zcore.evaluation.rl_feature_extractors`
  - 验证:
    - 语法闸门 + 契约/单测（见本批次提交）
## 清债批次 (2026-01-17 Batch-52)

- DONE P3-CLEAN-7: 删除未引用的 algorithms.evaluation 重复实现（ModelComparator / OptimizationLoop）
  - 目标:
    - 继续清除 zcore.evaluation vs zcore.algorithms.evaluation 的同名文件漂移风险
    - 这两份 algorithms 版本与 canonical 语义不同或更弱，且仓内无引用；保留只会误导未来接入
  - 实施:
    - 删除（仓内无 import 引用）：
      - `zcore/algorithms/evaluation/model_comparator.py`
      - `zcore/algorithms/evaluation/optimization_loop.py`
  - 说明:
    - canonical 以 `zcore/evaluation/model_comparator.py` 与 `zcore/evaluation/optimization_loop.py` 为准
    - 如未来需要 RL/HPO 的优化循环能力，应优先复用现有 `strategies/hyperparameter_optimizer.py` 等链路，避免再造同名模块
  - 验证:
    - 语法闸门（见本批次提交）
## 清债批次 (2026-01-17 Batch-53)

- DONE P3-SPLIT-11: 删除 zcore.algorithms.evaluation 整包（避免长期双入口/同名漂移）
  - 目标:
    - 将“评估栈”的唯一 canonical 收敛到 `zcore/evaluation/*`，彻底移除 `zcore/algorithms/evaluation/*` 这套并行实现，避免未来脑裂/误用
  - 实施:
    - 删除整包：`zcore/algorithms/evaluation/*`（仓内无 import 引用；此前已完成 SSOTEvaluator / DynamicParameterAdjuster / reward 栈的收敛）
  - 说明:
    - 若未来需要算法侧的“评价/优化”能力，请直接复用 `zcore/evaluation/*` 或 `strategies/hyperparameter_optimizer.py` 等既有链路，避免再引入同名包
  - 验证:
    - 语法闸门 + 评估相关单测（见本批次提交）
## 清债批次 (2026-01-17 Batch-54)

- DONE P3-SPLIT-12: 指标计算入口收敛（canonical = zcore.indicators）
  - 目标:
    - 清除 `zcore/algorithms/indicators/*` 与 `zcore/indicators/*` 两套并行实现，避免同名文件/导入面脑裂
    - 修复隐患：旧 algorithms 版本引用 `zcore.interfaces.i_data_manager`（仓内不存在）导致注册链路可能被 try/except 静默跳过
  - 实施:
    - 组合根入口切换到 canonical：`bootstrap_app_services.py` 改为 import `zcore.indicators`
    - 迁移工具修订：`tools/dev/import_mapping.py` 将旧路径映射到 `zcore.indicators.*`
    - 清理误导注释：`zinfra/config/application_config.py` 注释导入路径改为 `zcore.indicators`
    - 删除旧实现整包：`zcore/algorithms/indicators/*`
  - 验证:
    - 语法闸门 + 指标相关契约/单测（见本批次提交）

## 清债批次 (2026-01-17 Batch-55)

- DONE P3-SPLIT-13: 清零删除 zcore.rules.market_state（canonical = zcore.market_state）
  - 目标:
    - 消除 `zcore.market_state/*` 与 `zcore.rules.market_state/*` 的同名文件/双入口风险（state_provider.py / unified_interface.py）
    - 避免未来误用/脑裂：两套实现风格与依赖不同，且 rules 版本存在“导入目标文件缺失”的风险
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `zcore.market_state`, `zcore.rules.market_state`, `state_provider`, `unified_interface`, `MarketStateProvider`
    - 关键命中:
      - `news/signal_fuser.py` → `from zcore.market_state.state_provider import MarketStateProvider`
      - `zcore/adapters/market_env_trader_adapter.py` → `from zcore.market_state import MarketStateProvider`
      - `tools/dev/import_mapping.py` → 仍有 `zcore.rules.market_state` 映射条目（需同步收敛）
  - 实施:
    - 删除整包（仓内无业务引用，仅残留映射/旧脚本引用）:
      - `zcore/rules/market_state/__init__.py`
      - `zcore/rules/market_state/state_provider.py`
      - `zcore/rules/market_state/unified_interface.py`
    - 迁移工具映射收敛：`tools/dev/import_mapping.py`
      - `from zcore.rules.market_state.*` → `from zcore.market_state.*`
      - `from zcore.rules.market_state.market_env_judge` → `from zcore.domain.market_env_judge`

- DONE P3-CLEAN-10: 删除 zservices.autogen/data_partitioner.py（重复且默认退化为 NEUTRAL）
  - 目标:
    - 清除重复实现：本仓已存在 canonical `zcore/domain/environment_data_partitioner.py`（并被 tests 直接消费）
    - 避免“看起来在分区、实际 env_judge=None 退化为全 NEUTRAL”的假能力
  - Anti-Split 调研（关键命中）:
    - `zservices/autogen/zoned_evolution_runner.py` 使用的是 `zcore.domain.environment_data_partitioner.EnvironmentDataPartitioner`
    - `zservices/autogen/data_partitioner.py` 仅自引用且依赖 `zcore.rules.market_state.market_env_judge`（该文件不存在）
  - 实施:
    - 删除：`zservices/autogen/data_partitioner.py`

- DONE P3-CLEAN-11: 删除过期示例 `news/examples/market_state_integration_demo.py`
  - 目标:
    - 清除已知过期/无法运行的示例（导入不存在模块与旧 API），避免误导与静默腐化
  - 实施:
    - 删除：`news/examples/market_state_integration_demo.py`

## 清债批次 (2026-01-17 Batch-56)

- DONE P3-SPLIT-14: InsufficientPositionError 异常 SSOT 收敛（canonical = share.exceptions）
  - 目标:
    - 消除同名异常在不同层/不同模块的重复定义漂移风险（zcore.domain.kernel / zinfra.persistence）
    - 让“持仓不足”异常成为零依赖可跨层复用的稳定契约（Share 层）
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `InsufficientPositionError`, `zcore.domain.kernel.exceptions`, `zinfra.persistence.structures`
    - 关键命中:
      - `zinfra/persistence/structures.py`：本地定义并在持仓操作处 raise
      - `zcore/domain/kernel/exceptions.py`：迁移期占位定义（仅测试引用）
      - `tests/unit/test_imports.py`：仅用于 import smoke
  - 实施:
    - 新增 SSOT：`share/exceptions/core_exceptions.py` 增加 `InsufficientPositionError`
    - 对外导出：`share/exceptions/__init__.py` 增加 `InsufficientPositionError`
    - infra 收敛：`zinfra/persistence/structures.py` 改为 `from share.exceptions import InsufficientPositionError`
    - 测试收敛：`tests/unit/test_imports.py` 改为从 `share.exceptions` 导入

- DONE P3-SPLIT-15: zcore.kernel.exceptions 导出收敛到 Share SSOT（保持 import surface）
  - 目标:
    - 避免 `zcore/kernel/exceptions.py` 与 `share/exceptions/core_exceptions.py` 的同名重复实现长期漂移
  - 实施:
    - `zcore/kernel/exceptions.py` 在模块末尾强制 re-export `share.exceptions.core_exceptions`（不改变 import surface）

- DONE P3-CLEAN-12: 删除无引用且已破损的架构监控脚本
  - 目标:
    - 清除无人消费且导入链路已破损（引用不存在模块）的脚本，避免“看起来可用”的技术债
  - 实施:
    - 删除：`tools/architecture/architecture_monitor.py`

- DONE P3-CLEAN-13: 清零删除 zcore.domain.kernel（迁移期占位包）
  - 目标:
    - 该包仅剩占位 exceptions 且已与真实 SSOT 漂移（工具/适配器依赖导致动态导入、占位异常等）
    - 收敛到真实入口：异常以 `share.exceptions` / `zcore.kernel.exceptions` 为准；其余 kernel 能力以 `zcore.kernel.*` 为准
  - 实施:
    - 删除：`zcore/domain/kernel/__init__.py`
    - 删除：`zcore/domain/kernel/exceptions.py`

## 清债批次 (2026-01-17 Batch-57)

- DONE P3-SSOT-5: Mapping 配置 SSOT 收敛到 config/（canonical = config/mapping/mapping_config.json）
  - 目标:
    - 消除“配置散落在代码默认 dict + JSON 两套来源”的漂移风险（长期高成本技术债）
    - 收敛到单一落盘 SSOT：便于审计/回放/迁移；也便于后续清零 legacy/shim 分支
    - fail-fast：缺配置不再静默回退生成“看起来可用”的假映射
  - Anti-Split 调研（关键命中）:
    - `zcore/mapping/config_manager.py`：唯一 MappingConfigManager，且被 unified_mapper / market_state_mapper 等消费
    - `zcore/mapping/config/mapping_config.json`：历史配置文件（已迁移）
  - 实施:
    - 配置文件迁移：`zcore/mapping/config/mapping_config.json` → `config/mapping/mapping_config.json`
    - 读取逻辑收敛：`zcore/mapping/config_manager.py`
      - 默认读取 canonical：`<repo_root>/config/mapping/mapping_config.json`
      - 迁移窗口保留 legacy fallback（仅当 canonical 缺失时）
      - 移除代码内置大段默认 dict，改为要求 JSON 必含 `data_sources/tushare_special/market_state/thresholds`
  - 验证:
    - 语法闸门 + MappingConfigManager import/初始化 smoke（见本批次提交）

## 清债批次 (2026-01-17 Batch-58)

- DONE P3-SSOT-6: MappingConfigManager 清零移除 legacy fallback（只认 canonical）
  - 目标:
    - 完成 Batch-57 的“删除里程碑”：移除 legacy fallback，保证 mapping 配置只有一个入口
    - 避免未来误把旧路径当作有效入口导致脑裂
  - 实施:
    - `zcore/mapping/config_manager.py`：移除对 `zcore/mapping/config/mapping_config.json` 的 fallback 读取逻辑
    - 缺配置直接抛 `ConfigurationError`（fail-fast）

- DONE P3-CLEAN-14: zcore.interfaces 指标接口导入面收敛（canonical = zcore.kernel.interfaces）
  - 目标:
    - 移除 `try/except ImportError -> None` 的静默降级（会导致 NoneType 继续向下游扩散）
    - 统一指标/技术指标接口的 import surface，避免“接口存在但为 None”的假能力
  - 实施:
    - `zcore/interfaces/__init__.py`：改为直接从 `zcore.kernel.interfaces` 导入 IIndicator* / ITechnical* 接口
    - 同步策略接口导入为 direct import（不再静默降级）
  - 验证:
    - 语法闸门 + import smoke（MappingConfigManager / zcore.interfaces）

## 清债批次 (2026-01-17 Batch-59)

- DONE P3-CLEAN-15: 删除重复且未被引用的 coverage_format_service_adapter
  - 目标:
    - 消除同名类（CoverageFormatAdapter）在不同文件中的重复实现漂移风险
    - 清除未被引用的 legacy adapter（避免未来误用）
  - Anti-Split 调研（关键命中）:
    - `zinfra/external/adapters/__init__.py` 仅导出 canonical `coverage_format_adapter.py`
    - 全仓无 `coverage_format_service_adapter` 导入引用
  - 实施:
    - 删除：`zinfra/external/adapters/coverage_format_service_adapter.py`

## 清债批次 (2026-01-17 Batch-60)

- DONE P3-CLEAN-16: 清理仓库根目录的误入跟踪垃圾文件（避免误导/脏入口）
  - 目标:
    - 根目录存在无语义的小文件且被 Git 跟踪（`Found` / `file``），容易误导与污染项目
    - 清零删除，保持仓库干净统一
  - Anti-Split 调研:
    - 全仓无业务代码引用该两文件（仅存在同名英文单词的无关文档命中，不构成引用）
  - 实施:
    - 删除：`Found`
    - 删除：`file``
  - 验证:
    - 语法闸门（见本批次提交）

## 清债批次 (2026-01-17 Batch-61)

- DONE P3-CLEAN-17: 清理包内 sys.path 注入（去 shim，环境问题交由环境修复）
  - 目标:
    - 移除在包模块中 `sys.path.insert(0, "/app")` 的“自救式”环境注入（shim）
    - 保持导入面干净统一：依赖应由容器/入口脚本/环境变量负责，而非业务模块内硬编码
  - Anti-Split 调研（关键命中）:
    - `zinfra/external/adapters/coverage_format_adapter.py`
    - `zservices/data/data_type_specific_handler.py`
    - `zservices/data/news_data_downloader.py`
    - `trad_data/metadata/typed_data_meta_managers.py`
    - `trad_data/metadata/unified_data_meta_manager.py`
  - 实施:
    - 删除上述文件中的 `import sys` 与 `sys.path.insert(0, "/app")`
  - 验证:
    - 语法闸门 + import smoke（见本批次提交）


## 清债批次 (2026-01-17 Batch-62)

- DONE P3-CLEAN-18: 清零删除 NEWS 下载伪实现入口（避免假能力 / 更彻底收敛）
  - 结论：本仓库当前阶段不提供默认可用的 NEWS 下载链路；宁可缺失并 fail-fast，也不保留占位/伪实现入口。
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `NewsDataDownloader`, `news_data_downloader`, `NewsDataProcessor`, `DataType.NEWS`, `download_news_data`
    - 关键命中:
      - `zservices/data/data_download_service_impl.py`：曾在 DataTypeRegistry 默认注册 NEWS handler（但实现不完整）
      - `zservices/data/handlers/news_data_processor.py`：调用 `download_news_data(...)`，但 downloader 未实现该方法（高风险假能力）
      - `zservices/data/breakpoint_resume_manager.py`：仅需要 `TaskStatus`，不应依赖 NEWS downloader 模块
      - `scripts/healthcheck/quick_import_check.py`：仅做 import smoke，可随能力清零同步更新
  - 实施:
    - 删除 tracked 文件：`zservices/data/news_data_downloader.py`
    - 删除 tracked 文件：`zservices/data/handlers/news_data_processor.py`
    - `zservices/data/data_download_service_impl.py`：不再默认注册 DataType.NEWS handler（避免对外宣称支持但不可用）
    - `zservices/data/breakpoint_resume_manager.py`：`TaskStatus` 统一从 `share.types` 导入
    - `scripts/healthcheck/quick_import_check.py`：移除 NEWS import smoke（避免 healthcheck 依赖已清零能力）
  - 验证:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "pytest -q tests/unit/test_imports.py tests/test_import_paths.py"`


## 清债批次 (2026-01-17 Batch-63)

- DONE P3-SPLIT-16: AppConfig 入口收敛（消除重复实现/脑裂风险）
  - 结论：`zinfra.config.application_config` 在仓内仅被契约测试引用；生产链路使用 `zinfra.app_config`。
  - 治理：将 `zinfra/config/application_config.py` 改为 thin facade / re-export（canonical = `zinfra.app_config`），并保留 `ApplicationConfig = AppConfig` 兼容别名。
  - 目标：避免两套 AppConfig 长期并存导致漂移、循环导入“自救式 try/except”与维护噪音。
  - 验证：
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "pytest -q tests/contracts/test_indicator_service_contract.py"`
    - `docker compose exec -T app sh -lc "pytest -q tests/core/test_app_config.py"`


## 清债批次 (2026-01-17 Batch-64)

- DONE P3-ZI-8: DataSourceHelper 降级路径收敛（证据化 + 可选 strict fail-fast）
  - 目标：避免配置读取失败时静默回退造成“看起来可用”的假数据源选择；默认保持兼容行为，但提供长期可控的 fail-fast 开关。
  - 实施：
    - `zinfra/config/data_source_helper.py`：fallback 证据写入降频（1/2/4/8...），新增 `strict` 参数与 env 开关 `ZINFRA_STRICT_DATA_SOURCE_CONFIG=1`。

- DONE P3-ZI-9: exception_handler(SILENT) 迁移期去静默（证据化 + 可选 strict fail-fast）
  - 目标：SILENT 默认仍保持返回值语义，但新增可控 fail-fast，用于逐步清零“静默吞错”技术债。
  - 实施：
    - `zinfra/exception_handlers.py`：新增 `silent_strict` 参数与 env 开关 `ZINFRA_SILENT_STRICT=1`；默认不改变现有测试/生产语义。

  - 验证：
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "pytest -q tests/zinfra/test_data_source_helper_fallback_evidence.py tests/zinfra/test_exception_handlers_silent_evidence.py tests/core/test_exception_handlers.py"`


## 清债批次 (2026-01-17 Batch-65)

- DONE P3-ZI-10: ErrorHandler 去“延迟导入自救”分支（更彻底收敛循环依赖风险）
  - 目标：移除 `try/except ImportError -> False` 的静默降级，避免隐藏真实导入问题。
  - 实施：
    - `zinfra/utils/error_handler.py`：直接导入 `share.exceptions.{DataError, ServiceError}`，并简化 `_is_data_error/_is_service_error`。
  - 验证：
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "pytest -q tests/core/test_error_handler.py"`


## 清债批次 (2026-01-17 Batch-66)

- DONE P3-DATA-WEB-1: DataDownloadWebService 去“错误=空列表”静默降级（UI fail-fast 显式化）
  - 目标:
    - 避免 UI 将“真实错误”误判为“暂无记录/无需下载”，导致数据链路问题被掩盖（高概率亏钱风险）
    - 默认不破坏 UI 可用性，但让错误显式可见（status=error/no_data）
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `DataDownloadWebService`, `get_download_history`, `check_need_initial_download`, `simplified_download_tab`
    - 关键命中:
      - `zui/pages/data_management_page_modules/simplified_download_tab.py`: 唯一消费 `get_download_history/check_need_initial_download`
      - `zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py`: 仅消费 `refresh_trading_calendar`（不受本批次影响）
  - 实施:
    - `zservices/data/data_download_web_service.py`:
      - `get_download_history(...)`：异常时返回单条 `status=error` 记录（不再返回 `[]`）
      - `check_need_initial_download(...)`：补齐 `status=success/no_data/error`，并在 error/no_data 时显式说明
    - `zui/pages/data_management_page_modules/simplified_download_tab.py`:
      - 初始下载检查失败时显式提示 error/no_data（避免 UI 静默吞错）
      - 下载历史 error 记录显式提示
    - 新增单测：`tests/zservices/data/test_data_download_web_service_failfast_contract.py`
  - 验证（建议最小回归）:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "pytest -q tests/zservices/data/test_data_download_web_service_failfast_contract.py"`


## 清债批次 (2026-01-17 Batch-67)

- DONE P3-SHIM-2: 移除 market_environment_types.TraderType 迁移别名（避免与系统 TraderType 混淆）
  - 目标:
    - `share.types.market_environment_types` 的历史别名 `TraderType` 与系统角色 `share.types.business_types.TraderType` 同名但语义不同，容易造成“导入没错、业务语义错”的亏钱风险
    - 以删除为完成标准：先完成全仓引用迁移，再清零删除（减少长期兼容债）
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `market_environment_types`, `TraderType`, `MarketEnvTraderStyle`
    - 关键命中:
      - `share/interfaces/i_market_env_judge.py`：接口层曾导入 `TraderType`（现已迁移为 `MarketEnvTraderStyle`）
      - `share/contracts/market_env_contracts.py`：契约层曾导入 `TraderType`（现已迁移为 `MarketEnvTraderStyle`）
      - `zservices/market_env/*`：市场环境服务内部使用 `TraderType.*`（现已迁移为 `MarketEnvTraderStyle.*`）
      - `zinfra/di/market_env_factory.py`：DI 适配器参数类型已迁移为 `MarketEnvTraderStyle`
  - 实施:
    - `share/types/market_environment_types.py`: 删除 `TraderType` 迁移别名，并将内部类型引用统一为 `MarketEnvTraderStyle`
    - `share/contracts/market_env_contracts.py` / `share/interfaces/i_market_env_judge.py` / `zservices/market_env/*` / `zinfra/di/market_env_factory.py`: 统一将 `TraderType`（MarketEnv 风格画像）迁移为 `MarketEnvTraderStyle`
    - `zservices/market_env/market_env_judge_service_heavy_mixin.py`: 对 `index_data=None/empty/缺列` 与“特征无产出”场景回退默认输出（NEUTRAL, confidence=0.5），避免“无数据 => 假预测高置信度”
    - 新增单测：`tests/core/test_market_environment_types_no_tradertype_shim.py`
  - 验证（建议最小回归）:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "pytest -q tests/core/test_market_environment_types_no_tradertype_shim.py"`
    - `docker compose exec -T app sh -lc "pytest -q tests/unit/test_market_env_judge.py"`


## 清债批次 (2026-01-17 Batch-68)

- DONE P3-DATA-SYMBOLS-1: DataDownloadWebService 清零“symbol_universe 缺失 => 000001.SZ”假能力（默认 fail-fast）
  - 目标:
    - 避免 symbol_based 下载在无法获得完整 symbol universe 时，偷偷用单一 placeholder `000001.SZ` 继续跑，导致“看起来成功但数据严重不完整”的亏钱风险
    - 默认 fail-fast：无法解析 symbols 时显式失败该 data_type；仅允许通过 env 临时绕过（排障用）
    - 证据化：降级路径计数落盘到 `runtime_data/legacy_fallback_counters.json`
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `_get_symbols_for_data_type`, `000001.SZ`, `download_single_day`, `STORAGE_MODE_CONFIG`
    - 关键命中:
      - `zservices/data/data_download_web_service.py`: 原实现多处 `except: return ["000001.SZ"]` 静默兜底
  - 实施:
    - `zservices/data/data_download_web_service.py`:
      - 抽取 `_resolve_symbols_for_data_type(...)` 并默认 fail-fast（返回 None -> 该 data_type 标记 failed）
      - 增加 env `ZSERVICES_ALLOW_PLACEHOLDER_SYMBOLS=1` 作为临时绕过（明确不推荐）
      - 降级/异常路径写入治理证据（2 的幂节流写入）
    - 新增单测：`tests/zservices/data/test_data_download_web_service_symbol_universe_contract.py`
  - 验证（建议最小回归）:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "pytest -q tests/zservices/data/test_data_download_web_service_symbol_universe_contract.py"`


## 清债批次 (2026-01-17 Batch-69)

- DONE P3-CLEAN-19: 清零删除未被业务消费的 zinfra.di.market_env_factory（去“延迟导入自救”噪音）
  - 结论:
    - `zinfra/di/market_env_factory.py` 在仓内仅被 `zinfra/di/service_factory.py` 的 `get_market_env_judge`（便捷入口）引用；且该入口无其他调用方。
    - 该模块内部依赖 `share.di.get_global_registry()` 试图取回 `"market_env_judge_service"`，但仓内不存在对应注册点，属于“看起来可用但实际不可用”的技术债噪音。
  - 目标:
    - 以删除为完成标准：清理无人消费且语义不可靠的 DI 工厂模块，降低维护成本与循环依赖误报
    - 避免继续用“延迟导入/registry 自救”掩盖缺失的 composition root 注册事实
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `MarketEnvFactory`, `get_market_env_judge`, `zinfra.di.market_env_factory`, `check_circular_deps`
    - 关键命中:
      - `zinfra/di/service_factory.py`: 唯一引用 `MarketEnvFactory`（已移除该入口）
      - `tools/analysis/check_circular_deps.py`: 将该模块列为待检测项（已同步移除）
  - 实施:
    - 删除：`zinfra/di/market_env_factory.py`（走 Git 闭环）
    - `zinfra/di/service_factory.py`: 移除 `get_market_env_judge` 便捷入口（避免返回 None 的静默失败）
    - `tools/analysis/check_circular_deps.py`: 移除已删除模块的检测条目
  - 验证（建议最小回归）:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`


## 清债批次 (2026-01-17 Batch-70)

- DONE P3-CLEAN-20: 清零删除三处“空壳/无人消费”遗留模块（避免假能力与维护噪音）
  - 目标:
    - 以删除为完成标准：移除仓内无人消费的空壳模块，避免误导与技术债堆积
    - 不影响真实业务能力：仓内无 import 消费方；若未来需要，应以 canonical 模块重建而非保留空壳
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `EnvironmentThresholdMapper`, `env_threshold_mapper`, `IncrementalUpdateService`, `incremental_update_service`, `gbk_loader`
    - 关键命中:
      - `strategies/env_threshold_mapper.py`: 全仓仅文件内自引用（无 import 消费方）
      - `zservices/data/incremental_update_service.py`: 全仓无引用（纯 pass 空壳）
      - `zservices/data/gbk_loader.py`: 全仓无引用（空文件）
      - `zcore/mapping/threshold_mapper.py` / `zcore/mapping/adapters.py`: 已存在 canonical 替代（EnvThresholdMapperAdapter / UnifiedThresholdMapper），不依赖 strategies/env_threshold_mapper.py
  - 实施:
    - 删除：`strategies/env_threshold_mapper.py`
    - 删除：`zservices/data/incremental_update_service.py`
    - 删除：`zservices/data/gbk_loader.py`
  - 验证（建议最小回归）:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`


## 清债批次 (2026-01-17 Batch-71)

- DONE P3-ZI-SHIM-1: 清零删除 `zinfra.config.application_config` 迁移期薄 façade（避免“测试专用 shim”长期滞留）
  - 结论:
    - `zinfra/config/application_config.py` 仅做 re-export（thin facade），且仓内真实消费者仅剩契约测试引用；
    - 该 shim 属于“迁移期 import surface”，长期保留会扩大脑裂面与维护噪音，符合“删除才算完成”的清零标准。
  - 目标:
    - 收敛 canonical：以 `zinfra.app_config` 为唯一入口（SSOT）
    - 删除迁移入口：清零 `zinfra.config.application_config` 并同步移除 `zinfra.config.__init__` 的导出
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `zinfra.config.application_config`, `ApplicationConfig`, `AppConfig`, `zinfra.app_config`
    - 关键命中:
      - `tests/contracts/test_indicator_service_contract.py`: 仅此处两处导入 `zinfra.config.application_config.AppConfig`
      - `zinfra/config/__init__.py`: 仅此处 re-export `ApplicationConfig`
      - `zinfra/config/application_config.py`: shim-only（re-export）
  - 实施:
    - 删除：`zinfra/config/application_config.py`（走 Git 闭环）
    - `zinfra/config/__init__.py`: 移除 `ApplicationConfig` re-export（避免形成多入口）
    - `tests/contracts/test_indicator_service_contract.py`: 将契约测试改为直接导入 canonical `zinfra.app_config.AppConfig`
  - 验证（本批次已执行）:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/contracts/test_indicator_service_contract.py"`


## 清债批次 (2026-01-17 Batch-72)

- DONE P3-TD-FAKE-1: 修复 DataLoader 的 BaseDataLoader hook 契约不一致（避免“可初始化/可热更新配置”的伪能力）
  - 结论:
    - `trad_data.loader.data_loader.DataLoader` 同时存在两处 hook 签名与基类契约不一致：
      - `_validate_config_impl(self, config)`（应为无参），导致 `BaseDataLoader.initialize()` 直接报错；
      - `_on_config_updated(self, old_config, new_config)`（应为 `config_updates`），导致 `update_config()` 静默吞错且 `_default_source` 不会随 config 更新。
    - 这属于“看起来有初始化/配置热更新能力，但实际不可用”的高风险伪能力。
  - 目标:
    - 让 DataLoader 按 BaseDataLoader 契约可初始化（initialize 可用）
    - 让 `update_config({...})` 真正生效：同步更新 `_default_source`，避免静默漂移
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `BaseDataLoader.initialize`, `_validate_config_impl`, `_on_config_updated`, `update_config`, `default_source`
    - 关键命中:
      - `zinfra/base/base_data_loader.py`: `initialize()` 调用 `_validate_config_impl()`；`update_config()` 以 keyword 调用 `_on_config_updated(config_updates=...)`
      - `trad_data/loader/data_loader.py`: DataLoader 两处 hook 签名与基类不一致（本批次已修复）
  - 实施:
    - `trad_data/loader/data_loader.py`:
      - `_validate_config_impl(self)`：改为无参并写回 `self._config`
      - `_on_config_updated(self, config_updates)`：按契约接收更新，并同步 `_default_source`（保留 `source` 作为迁移期别名）
    - 新增回归测试：`tests/trad_data/test_data_loader_config_update_contract.py`
  - 验证（本批次已执行）:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/trad_data/test_data_loader_config_update_contract.py"`


## 清债批次 (2026-01-17 Batch-73)

- DONE P3-CONFIG-SHIM-1: 清零删除两处“向后兼容便捷函数”并迁移真实消费者到 SSOT（减少双入口）
  - 结论:
    - `config.unified_config_v2.get_tushare_config` / `get_mongodb_config` 属于“面向历史调用口径的 dict 便捷函数”，会扩大兼容面与双入口风险；
    - 仓内真实消费者可收敛为直接使用 SSOT（`get_data_source_config` / `get_database_config`），因此可安全删除。
  - 目标:
    - 收敛 SSOT：消费者直接读取强类型配置（DataSourceConfig / DatabaseConfig）
    - 删除迁移入口：移除 `get_tushare_config` / `get_mongodb_config`（以及 `config/__init__.py` 的 re-export）
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `get_tushare_config`, `get_mongodb_config`, `get_data_source_config`, `get_database_config`, `stock_basic_info_service`, `task_queue_manager`
    - 关键命中:
      - `zservices/services/stock_basic_info_service.py`: 仅此处消费 `get_tushare_config`（已迁移）
      - `zservices/jobs/task_queue_manager.py` + `tests/zservices/jobs/test_task_queue_manager_config.py`: 仅此处消费/patch `get_mongodb_config`（已迁移）
      - `config/__init__.py`: re-export 形成额外入口（已同步清零）
  - 实施:
    - `config/unified_config_v2.py`: 删除 `get_tushare_config` / `get_mongodb_config`
    - `config/__init__.py`: 移除上述函数的导入与 __all__ 导出
    - `zservices/services/stock_basic_info_service.py`: 改为直接使用 `get_data_source_config().tushare`
    - `zservices/jobs/task_queue_manager.py`: 改为使用 `get_database_config()` 并构造 Mongo 连接参数
    - `tests/zservices/jobs/test_task_queue_manager_config.py`: 改为 patch `get_database_config`
  - 验证（本批次已执行）:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/zservices/jobs/test_task_queue_manager_config.py tests/zservices/services/test_stock_basic_info_service.py tests/unit/test_imports.py"`


## 清债批次 (2026-01-17 Batch-74)

- DONE P3-CONFIG-SHIM-2: 清零删除未被业务消费的 config 便捷兼容函数（减少噪音与误用入口）
  - 结论:
    - `config.unified_config_v2.get_cache_config` / `get_data_source_priority` 仅被 `config/__init__.py` re-export，仓内无真实消费者；
    - 这类“无人消费的兼容函数”长期保留会制造假入口与脑裂风险，应直接清零删除。
  - 目标:
    - 删除迁移入口：移除两个未消费的便捷函数及其 `config/__init__.py` 导出
    - 保持业务能力不变：无调用方，因此删除不应影响运行链路
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `get_cache_config`, `get_data_source_priority`, `config/__init__.py`, `unified_config_v2`
    - 关键命中:
      - `config/unified_config_v2.py`: 两个便捷函数定义（本批次已删除）
      - `config/__init__.py`: 唯一 re-export（本批次已清零）
      - `zinfra/config/data_source_helper.py`: 自身已有 `get_data_source_priority`（与 config 便捷函数重复，删除后更不易误用）
  - 实施:
    - `config/unified_config_v2.py`: 删除 `get_cache_config` / `get_data_source_priority`
    - `config/__init__.py`: 移除上述函数的导入与 __all__ 导出
  - 验证（本批次已执行）:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/unit/test_imports.py tests/zinfra/test_data_source_helper_fallback_evidence.py tests/core/test_app_config.py"`


## 清债批次 (2026-01-17 Batch-75)

- DONE P3-CONFIG-CLEAN-1: 清零删除无人消费的 `config/cache_config.py`（避免重复/假入口）
  - 结论:
    - `config/cache_config.py` 在仓内无 import 消费方（且与 `config.unified_config_v2` 的配置 SSOT 方向冲突）；
    - 删除可减少误用入口与维护噪音，符合“删除才算完成”的清零标准。
  - 目标:
    - 删除死文件：以删除为完成标准，避免未来被误接回形成脑裂
  - Anti-Split 调研（关键字 + 关键命中）:
    - 关键词: `cache_config`, `get_cache_config`, `config/cache_config.py`
    - 关键命中:
      - `git grep 'config.cache_config'` / `git grep 'from config.cache_config'`：仓内无引用（仅文件自身定义）
  - 实施:
    - 删除：`config/cache_config.py`（走 Git 闭环）
  - 验证（本批次已执行）:
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/unit/test_imports.py"`


## 清债批次 (2026-01-17 Batch-76)

- DONE P3-TEST-CLEAN-1: Remove "diagnostic scripts disguised as tests" from pytest collection (reduce fake tests)
  - Findings:
    - `tests/core/data/test_data_loader.py` executed code at import-time and used prints with no assertions.
    - `tests/core/data/test_tushare_connection.py` was a manual live-check script (tushare import + prints) that could silently pass and/or slow CI.
  - Actions:
    - Replace `tests/core/data/test_data_loader.py` with real pytest smoke tests (explicit assertions, no import-time side effects).
    - Delete `tests/core/data/test_tushare_connection.py` from test suite; keep an explicit manual tool at `tools/diagnostics/tushare_connection_check.py` (offline-safe by default; `--live` required for network calls).
  - Verification (executed):
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/core/data/test_data_loader.py"`


## 清债批次 (2026-01-17 Batch-77)

- DONE P3-TEST-CLEAN-2: Remove more diagnostic-style tests from backtest test suite
  - Findings:
    - `tests/backtest/test_backtest.py` and `tests/backtest/test_backtest_simple.py` were mostly prints/filesystem probes and did not truly test imports/behavior.
    - `tests/backtest/test_backtest_simple.py` used `py_compile`, which can create `__pycache__` artifacts during tests.
  - Actions:
    - Replace `tests/backtest/test_backtest.py` with minimal import smoke tests for:
      - `backtest.engine.backtest_engine.BacktestEngine`
      - `backtest.engine.real_daily_backtest.RealDailyBacktestEngine`
    - Delete `tests/backtest/test_backtest_simple.py` (redundant + non-test behaviors).
  - Verification (executed):
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/backtest/test_backtest.py"`


## 清债批次 (2026-01-17 Batch-78)

- DONE P3-TEST-CLEAN-3: Delete empty placeholder test files (reduce noise / fake test surfaces)
  - Findings:
    - Several files under `tests/` were placeholders only (a docstring + `if __name__ == "__main__"`), with no actual pytest tests.
    - Keeping them in `tests/` increases maintenance noise and can mislead about coverage.
  - Actions (git rm):
    - `tests/core/data/test_data_update_scheduler.py`
    - `tests/core/di/test_service_container.py`
    - `tests/core/test_integration.py`
    - `tests/services/test_calendar_service.py`
    - `tests/trad_data/test_stock_pool_factory.py`
  - Verification (executed):
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`


## 清债批次 (2026-01-17 Batch-79)

- DONE P3-TEST-CLEAN-4: Replace NEWS placeholder tests with real smoke tests
  - Findings:
    - `tests/news/test_*.py` were pure placeholders (`assert True`) and did not validate any behavior or imports.
    - `tests/news/test_analyzer_config.yaml` had no in-repo consumer.
  - Actions:
    - Delete placeholder NEWS tests and unused YAML fixture:
      - `tests/news/test_akshare_news_loader.py`
      - `tests/news/test_authoritative_news.py`
      - `tests/news/test_baidu_economic_loader.py`
      - `tests/news/test_data_sources.py`
      - `tests/news/test_eastmoney_loader.py`
      - `tests/news/test_feature_bus.py`
      - `tests/news/test_news_policy_analyzer.py`
      - `tests/news/test_news_system.py`
      - `tests/news/test_signal_fuser.py`
      - `tests/news/test_structured_news.py`
      - `tests/news/test_analyzer_config.yaml`
    - Add minimal smoke tests:
      - `tests/news/test_news_smoke_imports.py`
  - Verification (executed):
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/news/test_news_smoke_imports.py"`


## 清债批次 (2026-01-17 Batch-80)

- DONE P3-SHIM-CLEAN-1: Delete unused/broken compatibility wrappers (SSOT: remove dead import surfaces)
  - Findings:
    - `strategies/ai_traders/training_utils.py` was a pure re-export shim to `indicators` and had no in-repo consumers.
    - `zinfra/web_performance/adapters/__init__.py` imported a missing module (`web_performance_manager_adapter`) and had no in-repo consumers; keeping it is a "broken fake surface".
  - Actions (git rm):
    - `strategies/ai_traders/training_utils.py`
    - `zinfra/web_performance/adapters/__init__.py`
  - Verification (executed):
    - `docker compose exec -T app sh -lc "python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/unit/test_imports.py"`

## 清债批次 (2026-01-17 Batch-81)

- DONE P3-TEST-CLEAN-5: Remove fake/diagnostic scripts mistakenly placed under tests/
  - Findings:
    - 	ests/data/test_catalog_path_debug.py was a manual path debugging script (print + __main__), not a repeatable pytest test.
    - 	ests/core/test_import.py, 	ests/utils/test_path_matching.py, 	ests/core/test_exception_context.py were not real tests (no pytest assertions / only print / only find_spec).
  - Actions (git rm):
    - 	ests/data/test_catalog_path_debug.py
    - 	ests/core/test_import.py
    - 	ests/utils/test_path_matching.py
    - 	ests/core/test_exception_context.py
  - Replacement manual tool (not under pytest discovery):
    - 	ools/diagnostics/catalog_path_debug.py

- DONE P3-SHIM-CLEAN-2: Fix/remove broken import surfaces (fail-fast)
  - Findings:
    - zservices/commands/__init__.py imported missing modules (base_command, command_registry), which would break importing zservices.commands.*.
    - zservices/providers/__init__.py and zservices/strategy/__init__.py were broken placeholder packages (imported missing modules) and had no in-repo consumers.
    - 	ools/migration/__init__.py imported missing modules (call_converter, migration_tracker); in-repo usage only imports concrete submodules.
  - Actions:
    - Update: zservices/commands/__init__.py to keep only real exports from data_download_commands.
    - Delete (git rm):
      - zservices/providers/__init__.py
      - zservices/strategy/__init__.py
      - 	ools/migration/__init__.py

- Test clean-up (make it real):
  - Replace 	ests/core/test_circular_import.py with a minimal pytest import-smoke that does real imports (not find_spec).

## 清债批次 (2026-01-17 Batch-82)

- DONE P3-TEST-CLEAN-6: Delete fake import-path tests (prefer canonical import-smoke)
  - Findings:
    - 	ests/test_import_paths.py and 	ests/core/test_domain_import.py were unittest/print placeholders and did not validate real imports.
    - We already have canonical import-smoke coverage: 	ests/unit/test_imports.py + 	ests/core/test_circular_import.py.
  - Actions (git rm):
    - 	ests/test_import_paths.py
    - 	ests/core/test_domain_import.py

- DONE P3-TEST-CLEAN-7: Remove flaky performance assertions from pytest discovery
  - Findings:
    - 	ests/performance/test_cache_performance.py is a micro-benchmark with wall-clock thresholds; this is typically flaky under CI/containers.
  - Actions:
    - Move to manual benchmark tool:
      - Add 	ools/benchmarks/cache_performance.py
    - Delete pytest-discovered benchmark:
      - 	ests/performance/test_cache_performance.py

- DONE P3-DOC-CLEAN-1: Remove tool-generated legacy doc artifact
  - Findings:
    - .qoder/quests/unknown-task.md is an auto-generated design narrative and is not referenced by in-repo code/docs; it adds noise and can drift from SSOT.
  - Actions (git rm):
    - .qoder/quests/unknown-task.md

## 清债批次 (2026-01-17 Batch-83)

- DONE P3-TEST-CLEAN-8: Move network/integration script out of pytest discovery (offline-by-default)
  - Findings:
    - 	ests/integration/test_sentiment_integration.py mixed random data + print + __main__ runner + optional network calls, which is not suitable for repeatable pytest.
  - Actions:
    - Delete (git rm):
      - 	ests/integration/test_sentiment_integration.py
    - Add manual diagnostic tool (offline deterministic by default, --live is explicit):
      - 	ools/diagnostics/sentiment_feature_integration_check.py

## 清债批次 (2026-01-17 Batch-84)

- DONE P3-CONFIG-COLLISION-1: Fix config import collision caused by third-party sys.path mutation (cv2)
  - Findings:
    - Importing strategies.moe.expert_models_factory could fail with NameError: LOADER_DIR because sys.path was mutated to include .../site-packages/cv2 ahead of /app, causing import config.* to resolve to cv2/config.py.
    - This is a real business risk: MoE import surface breaks even without explicit cv2 usage.
  - Actions:
    - Add startup import stabilizer:
      - sitecustomize.py (ensure repo root on sys.path; pre-import in-repo config SSOT)
    - Add regression smoke:
      - 	ests/unit/test_imports.py::test_moe_expert_models_factory_import
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\

## 清债批次 (2026-01-17 Batch-85)

- DONE P3-TEST-CLEAN-9: Delete dead/unused pytest perf plugin module
  - Findings:
    - 	ests/conftest_performance.py was not auto-loaded by pytest (only conftest.py is special) and had no in-repo imports; it was effectively dead code under tests/.
  - Actions (git rm):
    - 	ests/conftest_performance.py

- DONE P3-TEST-CLEAN-10: Remove fake ConfigManager tests (module already deleted)
  - Findings:
    - 	ests/core/test_config_manager.py depended on zinfra.config_manager (missing) and silently fell back to local fake implementations inside tests.
  - Actions (git rm):
    - 	ests/core/test_config_manager.py

- DONE P3-TEST-CLEAN-11: Replace config validator tests with real fail-fast coverage
  - Findings:
    - 	ests/core/config/test_config_validator.py used try/except ImportError and local fallback validators, masking real regressions.
  - Actions:
    - Rebuild the test file to directly test zinfra.config.config_validator without fallbacks.
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/core/config/test_config_validator.py tests/unit/test_imports.py\

## 清债批次 (2026-01-17 Batch-86)

- DONE P3-TEST-CLEAN-12: Remove __main__ runners from real pytest tests
  - Findings:
    - Some real pytest modules still had script-style runners at the bottom.
  - Actions:
    - Remove __main__ blocks:
      - tests/unit/test_reward_system_consolidated.py
      - tests/contracts/test_expert_model_contracts.py
      - tests/strategies/moe/test_integration.py
      - tests/strategies/moe/test_moe_canary_integration.py
  - Evidence:
    - tools/checks/scan_suspect_tests.py now reports candidates: 0
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/unit/test_reward_system_consolidated.py::TestRewardSystemIntegration::test_reward_system_initialization tests/contracts/test_expert_model_contracts.py::TestExpertModelContracts::test_expert_interface_compliance\

## 清债批次 (2026-01-17 Batch-87)

- DONE P3-DOC-PROGRESS-1: Regenerate docs/legacy_code_progress.json (facts-only)
  - Purpose:
    - Keep governance progress doc consistent with current code after multi-batch cleanup.
  - Actions:
    - Run: docker compose exec -T app sh -lc  python tools/checks/track_legacy_code.py --write-progress-json docs/legacy_code_progress.json

## 清债批次 (2026-01-17 Batch-88)

- DONE P3-ZI-DS-API-1: 清零删除 DataSourceHelper 的 module-level 向后兼容函数入口（减少多入口/脑裂）
  - Findings:
    - `zinfra/config/data_source_helper.py` 仍保留一组 `get_*` module-level wrapper（标注“向后兼容接口”），导致同一能力存在“类方法 + module 函数”双入口。
    - 仓内真实生产引用面很小（仅 2 处），可安全收口为单入口（DataSourceHelper）。
  - Actions:
    - Delete (single entrypoint):
      - `zinfra/config/data_source_helper.py`: 删除 module-level wrappers（`get_preferred_data_source`/`get_data_source_priority`/`validate_data_source_config`/`get_all_data_types`/`is_data_source_available`/`get_fallback_data_source`）
    - Update call sites:
      - `strategies/training_manager.py`: 改为 `DataSourceHelper.get_preferred_data_source(...)`
      - `zinfra/persistence/unified_data_manager_config_mixin.py`: 改为 `DataSourceHelper.get_preferred_data_source(...)`
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/zinfra/test_data_source_helper_fallback_evidence.py tests/unit/test_imports.py tests/core/test_circular_import.py\

## 清债批次 (2026-01-18 Batch-89)

- DONE P3-UDM-SSOT-1: UnifiedDataManager patch 点收敛（canonical = zinfra.persistence.unified_data_manager.get_unified_data_manager）
  - Findings:
    - `zinfra.persistence.unified_data_manager.get_unified_data_manager` 与 `zinfra.persistence.unified_data_manager_factory.get_unified_data_manager` 同时存在，形成双入口/双 patch 点，存在“patch 漂移”与长期治理噪音风险。
    - 仓内 consumers 可闭环修订：契约测试 patch 点 + OpportunisticTrader fallback 路径。
  - Actions:
    - Delete legacy alias (single entrypoint):
      - `zinfra/persistence/unified_data_manager_factory.py`: 删除 `get_unified_data_manager`（仅保留 `get_unified_data_manager_factory`）
    - Update call sites / patch targets:
      - `zcore/strategies/ai_traders/trader_opportunistic.py`: 统一改为 import `zinfra.persistence.unified_data_manager.get_unified_data_manager`
      - `tests/contracts/test_data_migration_contract.py`: patch 路径从 `...unified_data_manager_factory.get_unified_data_manager` 改为 `...unified_data_manager.get_unified_data_manager`
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/contracts/test_data_migration_contract.py tests/unit/test_imports.py tests/core/test_circular_import.py\

## 清债批次 (2026-01-18 Batch-90)

- DONE P3-TRAIN-ORCH-ALIAS-1: 清零删除 TrainingOrchestrator.training_engines 迁移期别名（避免测试专用双入口）
  - Findings:
    - `strategies/training_orchestrator.py` 为满足测试 patch 点，暴露 `training_engines = registry._engines`，属于“内部结构外泄”的 legacy/contract alias。
    - 仓内真实消费者仅为契约测试，可安全改为走 canonical `registry.get_engine()`。
  - Actions:
    - Delete legacy alias:
      - `strategies/training_orchestrator.py`: 移除 `training_engines` 字段
    - Update tests:
      - `tests/contracts/test_unified_training_orchestrator_contracts.py`: patch 点改为 `orchestrator.registry.get_engine(...)` 返回的 engine 实例
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/contracts/test_unified_training_orchestrator_contracts.py\

## 清债批次 (2026-01-18 Batch-91)

- DONE P3-TPG-UDM-PATCH-1: trading_plan_generation_service UDM patch 点收敛（canonical = zinfra.persistence.unified_data_manager.get_unified_data_manager）
  - Findings:
    - `zservices/trading/trading_plan_generation_service.py` 提供 `get_unified_data_manager()` 作为“测试 patch wrapper”，形成额外双入口/双 patch 点。
    - 仓内多个测试通过 monkeypatch 该 wrapper，存在“patch 漂移”的长期风险（与 Batch-89 的 UDM SSOT 决策冲突）。
  - Actions:
    - Delete wrapper export:
      - `zservices/trading/trading_plan_generation_service.py`: 删除 `get_unified_data_manager`（改为私有 `_get_unified_data_manager` 且通过 module attribute 调用 canonical）
    - Update tests patch target:
      - `tests/zservices/trading/test_trading_plan_generation_service_team_default.py`: monkeypatch 目标改为 `zinfra.persistence.unified_data_manager.get_unified_data_manager`
      - `tests/unit/zservices/test_trading_plan_generation_evidence.py`: 同上
      - `tests/unit/zservices/test_trading_plan_generation_missing_inputs.py`: 同上
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/zservices/trading/test_trading_plan_generation_service_team_default.py tests/unit/zservices/test_trading_plan_generation_evidence.py tests/unit/zservices/test_trading_plan_generation_missing_inputs.py\

## 清债批次 (2026-01-18 Batch-92 ~ Batch-104)

- DONE P3-TOOLS-PYTEST-CLEAN-1: 清理 tools/pytest 下的“误导性 test_*/smoke_* 脚本命名与路径”（统一迁移到 tools/diagnostics）
  - Goal:
    - 这些脚本本质是“手工诊断/回归工具”，不应以 `test_*.py` 的形式长期滞留在 `tools/pytest/*` 下，避免误导（被当作 pytest 用例/或被错误发现执行）。
  - Actions:
    - Move (git mv): `tools/pytest/test_*.py` -> `tools/diagnostics/*_check.py`
      - parallel_data_loading_check.py / business_modules_check.py / button_integration_check.py
      - metadata_and_storage_check.py / datatype_fix_check.py / mode_b_data_types_check.py
      - real_download_all_types_check.py / data_types_download_10_check.py / data_types_download_all_10_check.py
      - opponent_price_analysis_check.py（并同步修订 `docs/OPPONENT_ANALYZER_BASIC_FUNCTIONS_IMPLEMENTATION_REPORT.md` 引用）
    - Remove redundant tool:
      - 删除 `tools/pytest/testing/validate_syntax.py`（改为统一使用 canonical 的 `tools/checks/no_pyc_syntax_gate.py`）
      - 同步修订 `docs/lifecycle_hooks_migration_report.md` 内引用路径
    - Move (git mv): `tools/pytest/testing/{smoke_*,test_*}.py` -> `tools/diagnostics/*.py`
      - daily_workflow_smoke.py / date_range_smoke.py / gap_analysis_smoke.py
      - mongodb_connection_smoke.py / task_queue_smoke.py
      - app_startup_check.py / mongo_perf_check.py / page_load_performance_check.py / startup_comparison_check.py
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\

## 清债批次 (2026-01-18 Batch-106)

- DONE P3-ZS-DATA-BRM-DELETE-1: 清零删除未被业务链路消费的 BreakpointResumeManager 旧实现（同名风险治理）
  - Findings:
    - `zservices/data/breakpoint_resume_manager.py` 仅被其回归测试引用（仓内无真实业务消费者），属于“看起来有能力但实际未接入”的 legacy 模块。
    - 仓内真实下载链路使用 `zservices/data/data_download_service_impl.py` 内部的 `BreakpointResumeManager`（MongoClient 直连实现）。
  - Actions:
    - Delete:
      - `zservices/data/breakpoint_resume_manager.py`
      - `tests/zservices/data/test_breakpoint_resume_manager_fallback_evidence.py`
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/unit/test_imports.py tests/core/test_circular_import.py\

## 清债批次 (2026-01-18 Batch-107)

- DONE P3-TD-INDEX-SSOT-1: 修正 trad_data/unified/index.json 的 SSOT 字段名与 IndexManager 读取口径一致
  - Findings:
    - `trad_data/index_manager.py` 读取 top-level key 为 `index`，但仓库内 `trad_data/unified/index.json` 使用 `index_data`，导致默认路径下 IndexManager 会“静默加载空索引”（业务能力被动失效且无证据）。
  - Actions:
    - Update:
      - `trad_data/unified/index.json`: `index_data` -> `index`；`last_update` -> `last_updated`
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\

## 清债批次 (2026-01-18 Batch-108)

- DONE P3-STRAT-EXPORT-CLEAN-1: 清理 strategies 包中失效的 MarketEnvJudge 懒加载导出（避免“假能力/导入面断裂”）
  - Findings:
    - `strategies/__init__.py` 的 `_module_mapping` 指向不存在的 `strategies/market_env_judge`，属于失效导出；这会在外部使用 `from strategies import MarketEnvJudge` 时触发 import 错误，造成“看起来支持但实际不可用”的假能力风险。
  - Actions:
    - Update:
      - `strategies/__init__.py`: 移除 `MarketEnvJudge` 从 `__all__` 与 `_module_mapping`
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/unit/test_imports.py tests/core/test_circular_import.py\
## 清债批次 (2026-01-18 Batch-109)

- DONE P3-ZS-MARKETENV-FALLBACK-EVIDENCE-1: MarketEnvJudgeService 默认回退路径证据化（不改输出语义）
  - Findings:
    - `MarketEnvJudgeService` 对无效/缺失输入采用 `NEUTRAL + confidence=0.5` 默认回退，符合“不产出假高置信度预测”的底线，但此前缺少可回放的“回退次数/原因”证据，容易在生产链路里长期漂移且难以量化。
  - Actions:
    - Update:
      - `zservices/market_env/market_env_judge_service_heavy_mixin.py`: 对关键回退分支（空输入/缺列/特征空/模型预测异常/兜底异常）增加计数，并 best-effort 写入 `runtime_data/legacy_fallback_counters.json`（2 的幂采样避免 I/O 风暴）。
    - Add:
      - `tests/zservices/market_env/test_market_env_judge_service_fallback_evidence.py`: 回归测试（空输入回退语义不变 + 证据写入）
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/zservices/market_env/test_market_env_judge_service_fallback_evidence.py\

## 清债批次 (2026-01-18 Batch-110)

- DONE P3-ZUI-MARKETENV-ENUM-1: TradingPlanPage 兼容两套 MarketEnvironment 枚举值（避免注入 market_env_judge 后 UI 恒为“未知”）
  - Findings:
    - UI 页 `TradingPlanPage._get_market_environment_for_symbol()` 依赖 `zcore.domain.market_env_judge.MarketEnvironment` 做映射；但 DI 注入的 `market_env_judge` 可能来自 `zservices.market_env.market_env_factory`（其枚举值来自 `share.types.market_environment_types`），导致 env_map 匹配失败、环境恒为“未知”。
  - Actions:
    - Update:
      - `zui/pages/trading_plan_page.py`: 优先使用 `judge_market_state()`（若存在）并以 `.value` 字符串做归一化映射；否则回退 `identify_market_environment()`（zcore legacy judge）。
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/ui/pages/test_trading_plan_page.py::test_trading_plan_page_market_env_multi_uses_local_index_data\

## 清债批次 (2026-01-18 Batch-111)

- DONE P3-SHARE-DI-MARKETENV-SSOT-1: 为 share.di 补齐 market_env_judge_service 注册点（消除“看起来可用但实际不可用”的假能力）
  - Findings:
    - 多处下游（`zcore/domain/environment_data_partitioner.py`、`zcore/market_state/*`、`zinfra/persistence/market_data_provider.py`）尝试从 `share.di.get_global_registry()` 获取 `"market_env_judge_service"`，但仓内缺少对应注册点，导致只能回退 legacy judge（隐性退化且难以治理）。
  - Actions:
    - Add:
      - `bootstrap_app_services.py`: 新增 `register_market_env_judge_service()`，以 lazy singleton factory 的方式注册到 share.di
      - `tests/unit/test_bootstrap_market_env_judge_service_registry.py`: 回归测试（注册点存在且可取回实例）
    - Update:
      - `zinfra/app_config.py`: 在 initialize 阶段 best-effort 调用 `register_market_env_judge_service()`，确保生产初始化路径可用
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/unit/test_bootstrap_market_env_judge_service_registry.py\

## 清债批次 (2026-01-18 Batch-112)

- DONE P3-DOC-PROGRESS-2: 刷新 docs/legacy_code_progress.json（facts-only）
  - Actions:
    - Run:
      - docker compose exec -T app sh -lc \ python tools/checks/track_legacy_code.py --write-progress-json docs/legacy_code_progress.json

## 清债批次 (2026-01-18 Batch-136 ~ Batch-137)

- DONE P3-ZS-VALIDATION-FACTORY-SSOT-1: ValidationServiceFactory 清零删除多余 compat factory 方法（单入口：create_default_service）
  - Findings:
    - `ValidationServiceFactory` 暴露 `create_generic_service/create_stock_service/create_fund_service/create_index_service` 多个等价入口，属于“迁移期多入口”噪音与 patch 漂移风险。
    - 仓内消费者全部在 `zservices/data/handlers/*`，可闭环收敛为 `create_default_service()`。
  - Actions:
    - Delete:
      - `zservices/validation/validation_service_factory.py`: 删除上述 4 个兼容方法
    - Update call sites:
      - `zservices/data/handlers/*_handler.py`: 统一改为 `validation_service_factory.create_default_service()`

- DONE P3-ZS-DOWNLOAD-DRYRUN-1: UnifiedDataDownloadService.dry_run 语义补齐（避免 dry_run 触发目录全量扫描导致超时）
  - Findings:
    - `download_data(..., dry_run=True)` 之前仅作为 metadata 透传，仍会创建任务/进入 start_download/触发 validate_directory 扫描；测试与预演场景会超时。
  - Actions:
    - Update:
      - `zservices/data/data_download_service_impl.py`: dry_run 提前返回（不创建任务、不下载、不做验证扫描），并显式标记 `status=dry_run, success=True, dry_run=True`（避免“像真的”下载结果）

- Verification (executed):
  - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
  - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/integration/test_async_download_handlers.py tests/unit/test_imports.py tests/core/test_circular_import.py\

## 清债批次 (2026-01-18 Batch-139)

- DONE P3-ZS-FUND-DATATYPE-SSOT-1: fund 下载任务口径修正（避免 moneyflow 被误当作 DataType）
  - Findings:
    - `UnifiedDataDownloadService.download_fund_data` 之前把 `fund_types[0]` 直接当作 DataType 传入，导致 `moneyflow` 这类 fund subtype 触发 DataType 枚举解析失败并产生误导性错误日志。
  - Actions:
    - Update:
      - `zservices/data/data_download_service_impl.py`: fund 任务类型统一为 `DataType.FUND_DATA`，并把 `fund_types` 作为 metadata 透传给 handler
      - `zservices/data/handlers/fund_data_handler.py`: `fund_types` 从 kwargs 中 `pop`，避免重复传参导致潜在 TypeError
      - `zservices/data/data_download_service_impl.py`: dry_run 提前返回路径保持“不强制 DataType 枚举解析”，避免预演阶段噪音
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/integration/test_async_download_handlers.py\

## 清债批次 (2026-01-18 Batch-125 ~ Batch-134)

- DONE P3-JOBS-FAKE-SVC-1: 清零删除未实现的 DataUpdateService（避免“假能力”）
  - Delete (git rm):
    - `zservices/jobs/data_update_service.py`
  - Update:
    - `zservices/jobs/__init__.py`: 移除对外导出（对外入口以 `DataUpdateScheduler` 为准）

- DONE P3-ZINFRA-CONFIG-NAME-CLASH-1: 清零删除 zinfra.config.market_env_config（同名风险治理）
  - Findings:
    - `MarketEnvConfig` 同名实现同时存在于 `zinfra.config.*` 与 `zcore.market_state.*`，属于长期脑裂风险。
  - Actions:
    - Delete (git rm): `zinfra/config/market_env_config.py`
    - Update: `zinfra/config/__init__.py` 移除 `MarketEnvConfig` 导出（canonical 以 `zcore.market_state.MarketEnvConfig` 为准）

- DONE P3-UDM-API-CLEAN-1: UnifiedDataManager 去除无人消费的迁移期 API/全局变量（减少噪音与误用）
  - Update:
    - `zinfra/persistence/unified_data_manager.py`: 删除无人消费函数 `reset_unified_data_manager` / `get_enhanced_data_manager` 与 module-level `get_technical_indicators`
    - `zinfra/persistence/unified_data_manager*.py`: 删除未被引用的 `_unified_data_manager_instance` 旧单例变量
    - `zinfra/persistence/unified_data_manager_load_stock_mixin.py`: 统一 StockDataLoader 的 patch 点（runtime import `zinfra.persistence.unified_data_manager.StockDataLoader`）

- DONE P3-ZINFRA-REGISTRY-API-CLEAN-1: 清零删除模块级 create_service_registry 兼容入口（只保留 classmethod）
  - Update:
    - `zinfra/registry/service_registry.py`: 删除 module-level `create_service_registry`
    - `zinfra/registry/__init__.py`: 移除 export

- DONE P3-TD-META-API-CLEAN-1: 清零删除 DataMetaManager `_initialize_with_data_type` 兼容入口（无人消费）
  - Update:
    - `trad_data/metadata/data_meta_manager.py`: 删除 `_initialize_with_data_type`

- DONE P3-ZS-MARKET-ENV-DEAD-MOD-1: 清零删除未被任何业务链路消费的 MarketEnv backtest_adapter（死文件）
  - Delete (git rm):
    - `zservices/market_env/backtest_adapter.py`

- DONE P3-MOE-PERSISTENCE-SSOT-1: MoE 持久化获取入口收敛（删除 compat alias）
  - Update:
    - `strategies/moe/moe_model_persistence_extension.py`: 删除 `get_moe_persistence`（canonical= `get_moe_persistence_extension`）
    - `strategies/moe/moe_training_engine_build_mixin.py`: 调用点改为 canonical
    - `tests/integration/test_moe_training_integration.py`: patch 点改为 canonical

- Verification (executed):
  - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
  - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/integration/test_moe_training_integration.py tests/core/test_unified_data_manager.py tests/core/test_unified_data_manager_factory.py tests/unit/test_imports.py tests/core/test_circular_import.py\

## 清债批次 (2026-01-18 Batch-117)

- DONE P3-CONFIG-RELOAD-SHIM-REMOVE-1: 清零删除 unified_config_v2.reload_config 迁移期 shim
  - Findings:
    - `reload_config()` 仅作为 module-level 便利入口存在；真实 SSOT 管理器为 `config.unified_config_v2.config_manager`。
  - Actions:
    - Delete:
      - `config/unified_config_v2.py`: 移除 module-level `reload_config()`
    - Update:
      - tests: 改为调用 `config_manager.reload_config()`
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/contracts/test_moe_enhancement_contracts.py tests/unit/test_moe_role_config.py tests/unit/test_imports.py tests/core/test_circular_import.py\

## 清债批次 (2026-01-18 Batch-118)

- DONE P3-ZCORE-ENV-DM-FACTORY-SSOT-1: 清零删除 EnvironmentDataPartitioner 的 UDM factory shim（patch 点收敛到 canonical）
  - Findings:
    - `zcore/domain/environment_data_partitioner.py` 内存在 wrapper `get_unified_data_manager_factory()` 仅用于测试 patch surface，形成额外 patch 点。
  - Actions:
    - Delete:
      - `zcore/domain/environment_data_partitioner.py`: 移除 wrapper
    - Update:
      - `EnvironmentDataPartitioner.__init__`: 直接从 `zinfra.persistence.unified_data_manager_factory` import 并调用 canonical 函数
      - `tests/unit/test_environment_data_partitioner.py`: patch 目标改为 `zinfra.persistence.unified_data_manager_factory.get_unified_data_manager_factory`
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/unit/test_environment_data_partitioner.py tests/unit/test_imports.py tests/core/test_circular_import.py\

## 清债批次 (2026-01-18 Batch-119)

- DONE P3-DOC-PROGRESS-4: 再次刷新 docs/legacy_code_progress.json（反映 Batch-117/118 的清零状态）
  - Actions:
    - Run:
      - docker compose exec -T app sh -lc \ python tools/checks/track_legacy_code.py --write-progress-json docs/legacy_code_progress.json

## 清债批次 (2026-01-18 Batch-113)

- DONE P3-CONFIG-ENTRYPOINT-SSOT-1: 清零删除 legacy `config.get_config` 入口（单入口：get_config_value / get_raw_config_data）
  - Findings:
    - `config/__init__.py` 暴露 `get_config` 作为整包 dict 入口；仓内存在多处调用点，且 import 烟雾测试依赖该入口。
    - 该入口语义模糊（既可能被当作“typed config”，也可能被当作“原始 dict SSOT”），导致迁移期长期噪音与 patch 漂移风险。
  - Actions:
    - Add:
      - `config.unified_config_v2.get_raw_config_data()`（deepcopy，避免调用方意外修改 SSOT）
    - Update:
      - `config/__init__.py`: 移除 `get_config` 导出，改为导出 `get_raw_config_data`
      - `trad_data/data_processor.py` / `docker_data/data/data_processor.py`: 改为使用 `get_raw_config_data`（并保留迁移期对外部 config_manager.get_config 的兼容）
      - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`: 读取 `stock_selector` 改为 `get_config_value("stock_selector", {})`
      - `strategies/*`: `get_config()` 替换为 `get_config_value` 或 `get_raw_config_data`
      - `zcore/domain/*`: 读取配置统一改为 `UnifiedConfigManagerV2.get_value(...)`（移除 `get_config` 双入口）
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/unit/test_imports.py tests/core/test_circular_import.py\

## 清债批次 (2026-01-18 Batch-114)

- DONE P3-ZI-APP-CONFIG-INDICATOR-1: 清理 zinfra.app_config 的 indicator shim（测试改 patch composition root）
  - Findings:
    - `zinfra/app_config.py` 存在 `_register_indicator_services` 旧方法名与 module-level placeholder（仅为测试 patch surface 提供），属于“兼容壳”技术债。
    - 实际注册路径已收敛到 composition root：`bootstrap_app_services.register_indicator_calculator(...)`。
  - Actions:
    - Update:
      - `tests/core/test_app_config.py`: patch 目标改为 `bootstrap_app_services.register_indicator_calculator`
    - Delete:
      - `zinfra/app_config.py`: 删除 `_register_indicator_services` 与 indicator placeholder
  - Verification (executed):
    - docker compose exec -T app sh -lc \ python tools/checks/no_pyc_syntax_gate.py\
    - docker compose exec -T app sh -lc \TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly -q tests/core/test_app_config.py tests/unit/test_imports.py tests/core/test_circular_import.py\

## 清债批次 (2026-01-18 Batch-115)

- DONE P3-DOC-PROGRESS-3: 再次刷新 docs/legacy_code_progress.json（用于反映 config 入口清零后的现状）
  - Actions:
    - Run:
      - docker compose exec -T app sh -lc \ python tools/checks/track_legacy_code.py --write-progress-json docs/legacy_code_progress.json

## 清债批次 (2026-01-18 Batch-140~148)

- DONE P3-TOOLS-AUTOGEN-1 (Batch-140, e2712478a): 删除失效脚本 `tools/analysis/detect_encoding.py`（引用已清零删除的 /app/autogen 路径）
- DONE P3-TOOLS-RANDOM-1 (Batch-141, 9053b2a7a): `tools/checks/random_usage_report.py` 移除已不存在的 `autogen/` 分桶（避免暗示“根目录 autogen”仍是有效入口）
- DONE P3-CONFIG-TOOLS-1 (Batch-142, a0e01796c): 重写 `config/config_consolidator.py`（UTF-8/LF + logger 输出 + fail-fast），清理乱码/print 技术债
- DONE P3-CONFIG-PRINT-1 (Batch-143, 8070d3784): `config/unified_config_v2.py` 将 print 警告改为 logger.warning（减少噪音、统一日志口径）
- DONE P3-EVAL-DOC-1 (Batch-144, 3415c0741): `share/contracts/evaluation_contracts.py` 文档口径更新为 canonical `zservices/autogen`（避免 autogen 旧入口叙事）
- DONE P3-BACKTEST-PRINT-1 (Batch-145, 95ef5f4b9): `backtest/configs/backtest_config_loader.py` CLI demo 移除 print（改为 logger）
- DONE P3-TOOLS-ANALYSIS-1 (Batch-146, fa08261fd): `tools/analysis/analyze_complexity.py` 改为 report-driven（不再硬编码 2025 报告路径；找不到报告则 fail-fast）
- DONE P3-TOOLS-ANALYSIS-2 (Batch-147, 035c84ddc): `tools/analysis/analyze_duplicates.py` 改为 report-driven（同上）
- DONE P3-CONFIG-DOTENV-1 (Batch-148, 2ac55323d): `config/unified_config_v2.py` 将 python-dotenv 变为可选依赖（避免 import-time 失败影响 hooks/工具链）

- Verify (最小闭环):
  - docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"
  - docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/contracts/test_unified_config_v2_contract.py"

## Guardrails: 配置高成本线标签澄清（防误导）

- ✅ `config/config_manager.py` 已在 Batch-26 清零删除（提交 `1641c7761`），后续禁止再将其作为“待治理项”。
- 当前“配置高成本线”仅指：
  - 以 `config/unified_config_v2.py` 为核心的 SSOT、写回能力、导入边界与循环依赖治理；
  - 并以“最终删除迁移面”为目标逐步清零 `UnifiedConfigManagerV2/config_manager`（避免长期保留 shim）。
- 备注：my/ 目录为个人笔记目录；已通过 .gitignore 统一忽略，当前无任何 tracked 文件（git ls-files my 为 0）。

## 清债批次 (2026-01-18 Batch-150~158)

- DONE P3-ZS-FACADE-REMOVE-1 (Batch-150, 0d2fc4f7c): 删除未引用的 `zservices/facade/*`（避免“看似稳定入口”的脑裂误导），并移除 `tools/dev/import_mapping.py` 中对应映射。
- DONE P0-CONFIG-GUARD-1 (Batch-151, 602f7863c): 补充“配置高成本线标签澄清”Guardrails，明确 `config/config_manager.py` 已删除，后续聚焦 `unified_config_v2` 与迁移面清零。
- DONE P3-MARKETENV-ROLLBACK-BOUNDARY-1 (Batch-152, 7a76c75d9): 将 `RollbackManager` 从 `tools/*` 迁移到 `zservices.market_env.rollback_manager`，消除生产链路对 tools 的依赖。
- DONE P3-TOOLS-MIGRATION-REMOVE-1 (Batch-153, bbb20f184): 删除未被仓内生产代码引用的 `tools/migration/*`（迁移/兼容工具包），避免长期误用。
- DONE P3-SCRIPTS-COMPAT-REMOVE-1 (Batch-154, d9f651066): 删除 `scripts/dependency_upgrade_plan.py`（兼容/升级路线脚本，仓内无引用）。
- DONE P3-SCRIPTS-COMPAT-REMOVE-2 (Batch-155, d61143b6b): 删除 `scripts/phase1_environment_stabilization.py`（兼容工具脚本，仓内无引用）。
- DONE P3-COVERAGE-COMPAT-REMOVE-1 (Batch-156, d1db148e8): 删除 `.coveragerc.compatible`（旧兼容覆盖率配置，已无引用）。
- DONE P3-DATA-ACCESS-FACADE-REMOVE-1 (Batch-157, 986d4de37): 删除未被任何调用方消费的 `DataAccessFacadeImpl`（死门面实现）。
- DONE P3-SHARE-INTERFACE-REMOVE-1 (Batch-158, 31656985f): 删除未被任何调用方消费的 `IDataAccessFacade` 接口，并同步移除 `zinfra/di/service_bootstrap.py` 中的占位符注册。

- Verify (最小闭环):
  - docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"
  - docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/core/test_circular_import.py"


## Debt Batch (2026-01-18 Batch-161)

- P0-CONFIG-3: remove UnifiedConfigFacade shim; make UnifiedConfigManagerV2 the single SSOT + IConfigManager-compatible surface
  - Outcome: `config.unified_config_v2.config_manager` now points to `_unified_config_manager` (no facade).
  - Migration: removed all `UnifiedConfigFacade` imports/annotations; updated call sites from `get()/set()` aliases to `get_config()/set_config()`.
  - Safety: DI registrations that used `_unified_config_manager` now work because the manager exposes `get_config(key, default)` / `set_config` / `save_config` / `reload_config`.
  - Verified:
    - `docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/core/test_circular_import.py tests/contracts/test_unified_config_v2_contract.py"`
    - `docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/contracts/test_moe_enhancement_contracts.py -k configuration_validation"`

## Debt Batch (2026-01-18 Batch-162)

- P0-QUALITY-1: make ruff+mypy quality gates green (tools/benchmarks + tools/diagnostics)
  - Outcome: scripts now satisfy E402/F401/F841/F541/UP015 (import order + unused cleanups).
  - Also cleared dead migration surfaces:
    - deleted `zcore/mapping/adapters.py` (unused mapping compat adapters; no in-repo imports)
    - deleted `zcore/market_state/unified_interface.py` (unused legacy interface; removed noisy print)
  - Verified:
    - `docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "cd /app && ruff check --select E,F,B,I,UP ."`
    - `docker compose exec -T app sh -lc "cd /app && mypy --strict ."`

## Debt Batch (2026-01-18 Batch-163)

- P0-DEBT-10: continue legacy/shim/backward-compat cleanup (low-risk, evidence-based)
  - Removed unused backward-compat aliases / entry points:
    - `config/data_config.py`: drop unused `get_config` alias
    - `config/time_window_config.py`: remove unused legacy convenience wrappers (kept canonical calculate_* APIs)
    - `share/contracts/evaluation_enums.py`: drop unused enum alias members
    - `share/contracts/evaluation_contracts.py`: drop unused TrainingEvaluation* aliases
    - `zinfra/interfaces/i_data_integrity_service.py`: drop unused IntegrityCheck* aliases; migrate tests to IntegrityLevel
    - `zcore/kernel/exceptions.py`: drop redundant local alias classes (SSOT is share.exceptions.core_exceptions)
    - `zcore/kernel/performance_config.py`: drop unused backward-compat global getters
    - `strategies/ai_traders/unified_training_evaluator.py`: drop unused deprecated factory `create_unified_evaluator`
  - Verified:
    - `docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "cd /app && ruff check --select E,F,B,I,UP ."`
    - `docker compose exec -T app sh -lc "cd /app && mypy --strict ."`


## Debt Batch (2026-01-18 Batch-164)

- P0-SSOT-ENUM-1: remove EvaluatorType alias members from call sites (canonical only)
  - Replaced `EvaluatorType.*_EVALUATOR`/`*_ENGINE` legacy alias usages with canonical members: BACKTEST/AUTOGEN/UNIFIED/RL_UNIFIED.
  - BacktestEngine: drop unused `self.config` legacy attribute; keep only an internal default config snapshot.
  - Verified:
    - `docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"`
    - `docker compose exec -T app sh -lc "cd /app && ruff check --select E,F,B,I,UP ."`
    - `docker compose exec -T app sh -lc "cd /app && mypy --strict ."`
    - `docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/contracts/test_evaluation_contracts.py tests/backtest/test_real_daily_backtest_engine.py tests/unit/test_enhanced_evaluators_new.py"`

## Debt Batch (2026-01-18 Batch-165)

- P0-DEBT-META-LEGACY-1: remove unused _extract_date_from_content_legacy helpers from metadata managers (reduce legacy surface)
  - Files:
    - trad_data/metadata/stock_daily_data_meta_manager.py
    - trad_data/metadata/stock_fundamental_data_meta_manager.py
    - trad_data/metadata/stock_minute_data_meta_manager.py
  - Rationale:
    - Private legacy helper had no in-repo consumers; keeping it increases confusion surface.
    - Prefer deterministic metadata extraction; avoid hidden content-scan fallbacks.
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-18 Batch-166)

- P3-SCRIPTS-LEGACY-REMOVE-1: delete unused batch refactor script (legacy regex patcher)
  - Delete: scripts/batch_refactor_handlers.py
  - Evidence: no in-repo references (git grep batch_refactor_handlers.py -> empty)
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-18 Batch-167)

- P3-CODEX-PROBE-REMOVE-1: delete tracked Codex patch probe artifact directory
  - Delete: __codex_patch_probe__/README.txt
  - Why: probe artifacts are not part of business capability; keeping them in git increases repo noise and misleads maintainers.
  - Evidence: only self-references (git grep __codex_patch_probe__ -> itself).
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-18 Batch-168)

- P3-ADAPTER-DEAD-REMOVE-1: delete unused validation/ui data adapter modules (reduce adapter/shim surface)
  - Delete:
    - zservices/validation/validation_service_adapter.py (no in-repo imports; not exported by zservices.validation.__init__)
    - zservices/utils/data_adapter.py (no in-repo imports; not exported by zservices.utils.__init__)
  - Evidence:
    - git grep ValidationServiceAdapter -> only self
    - git grep zservices.utils.data_adapter -> empty
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-18 Batch-169)

- P3-SCRIPTS-MAINT-REMOVE-1: delete hard-coded local-path maintenance scripts (legacy/noise)
  - Delete (hard-coded path g:/gp/trad + print-based, not reusable in container/CI):
    - scripts/maintenance/check_encoding.py
    - scripts/maintenance/check_all_encoding.py
    - scripts/maintenance/check_fffd.py
    - scripts/maintenance/check_all_fffd.py
  - Replacement:
    - Prefer tools/checks/* for repo-wide checks; these scripts were effectively non-functional outside the author machine.
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-18 Batch-170)

- P0-EXC-ALIAS-REMOVE-1: remove unused share.exceptions backward-compat alias exceptions (reduce legacy surface + naming conflicts)
  - Delete (no in-repo consumers):
    - share.exceptions.DataProcessingError
    - share.exceptions.ExternalServiceError
  - Keep:
    - share.exceptions.TradingSystemError (still actively consumed by error_response/convert_exception)
  - Evidence:
    - git grep DataProcessingError -> empty after change
    - share ExternalServiceError had no consumers and conflicted in naming with zinfra.exceptions.ExternalServiceError
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-18 Batch-171)

- P3-ZS-ADAPTER-REMOVE-1: delete unused legacy CatalogServiceAdapter (reduce adapter/shim surface)
  - Delete: zservices/adapters/catalog_service_adapter.py
  - Update: zservices/adapters/__init__.py remove re-export
  - Evidence:
    - git grep CatalogServiceAdapter -> only zservices/adapters/__init__.py + the module itself (no consumers)
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-18 Batch-172)

- P3-SCRIPTS-NOISE-REMOVE-1: delete tracked environment snapshot / upgrade plan artifacts (legacy noise)
  - Delete:
    - scripts/environment_snapshot.txt
    - scripts/upgrade_plan.json
  - Evidence:
    - no in-repo references (git grep environment_snapshot.txt / upgrade_plan.json -> empty)
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-18 Batch-173)

- P3-SCRIPTS-MIGRATION-REMOVE-1: delete one-off migration/patcher scripts (reduce legacy surface; avoid accidental repo-wide rewrites)
  - Delete (no in-repo references; dangerous as mass rewrite tools):
    - scripts/fix_data_types_imports.py
    - scripts/update_data_baseline_service_imports.py
    - scripts/data/update_perf_test_fields.py
    - scripts/data/update_perf_test_func.py
    - scripts/run_optimization.py (incomplete placeholder/TODO-heavy)
  - Replacement:
    - Prefer canonical refactors in code + tests; keep tools/checks for reusable, container-safe verification only.
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-174)

- P3-SCRIPTS-DANGEROUS-REMOVE-1: delete dangerous/unportable maintenance scripts (legacy noise)
  - Delete (no in-repo references; high risk of accidental repo-wide rewrites / env mutation / container misuse):
    - scripts/maintenance/complete_rebuild.py (regex mass rewrite of zinfra/persistence)
    - scripts/prevent_backup_files.py (.env overwrite; env mutation side effects)
    - scripts/monitor_download_progress.py (calls docker-compose from inside container + print-based)
    - scripts/run_opponent_backtest.py (importlib + hardcoded /app paths; print-based)
    - scripts/archive/check_actual_data.py (print-only, ad-hoc data inspection)
  - Replacement:
    - Prefer tools/checks/* for reusable container-safe verification (e.g. verify_metadata_and_storage.py / verify_opponent_accuracy.py).
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-175)

- P3-SCRIPTS-LEGACY-REMOVE-2: delete unreferenced AI/data download scripts that are inconsistent with canonical SSOT pipeline
  - Delete (no in-repo references; config hard-coded; print-based; bypasses canonical zservices entrypoints):
    - scripts/ai/run_ai_framework.py
    - scripts/ai/train_ai_traders.py
    - scripts/ai/replay_stock_selection_history.py
    - scripts/data/create_stock_basic.py
    - scripts/data/run_data_validation.py
    - scripts/download_initial_3month_data.py
    - scripts/download_real_data_single_mode.py
  - Note (business safety):
    - These scripts were not part of the production chain; removal does not change trading behavior.
    - If we still want these capabilities, we should re-introduce them via canonical zservices/jobs + SSOT artifacts (contract-first) instead of keeping legacy scripts.
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-176)

- P3-SCRIPTS-LEGACY-REMOVE-3: delete legacy/one-off scripts referenced only by historical docs (reduce shim surface + avoid fake entrypoints)
  - Delete:
    - scripts/cli/quant_cli.py (mock CLI; not wired to real system)
    - scripts/maintenance/batch_update_ui_pages.py
    - scripts/maintenance/batch_update_services.py
    - scripts/maintenance/batch_update_metadata.py
    - scripts/fix_date_format.py
    - scripts/fix_metadata_dates.py
    - scripts/download_3month_data_sample.py
    - scripts/healthcheck/quick_import_check.py
  - Docs sync:
    - docs/lifecycle_hooks_migration_report.md (add NOTE)
    - docs/DATE_FORMAT_FIX_REPORT.md (add NOTE)
    - docs/METADATA_FIX_SUMMARY.md (add NOTE)
    - docs/reports/alias_followup_20251109.md (add NOTE)
    - docs/WORK_SUMMARY_20251019.md (add NOTE)
    - .smart_syntax_check.toml (drop quant_cli.py from critical_files)
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-177)

- P3-SCRIPTS-TASKMON-REMOVE-1: delete legacy task monitor/ops scripts under scripts/ (reduce shim surface; avoid drift)
  - Delete (no in-repo references; only mentioned by historical docs):
    - scripts/execute_mongodb_task.py
    - scripts/monitor_simple.py
    - scripts/cleanup_zombie_tasks.py
  - Replacement:
    - Use tools/checks/check_recent_tasks.py + tools/checks/check_task_detail.py for monitoring/inspection.
  - Evidence:
    - git grep scripts/execute_mongodb_task.py -> docs/implementation/CRITICAL_PLAN_REVIEW_FINDINGS.md only
    - git grep scripts/monitor_simple.py -> docs/implementation/CRITICAL_PLAN_REVIEW_FINDINGS.md only
    - git grep scripts/cleanup_zombie_tasks.py -> docs/implementation/CRITICAL_PLAN_REVIEW_FINDINGS.md only
  - Docs sync:
    - docs/implementation/CRITICAL_PLAN_REVIEW_FINDINGS.md update "使用位置3" to point to tools/checks and mark scripts as removed
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-178)

- P1-SCRIPTS-ENTRYPOINT-REMOVE-1: move DataUpdateScheduler container entrypoint into canonical package (remove scripts/ drift risk)
  - Add:
    - zservices/jobs/data_update_scheduler/__main__.py (new stable entrypoint: `python -m zservices.jobs.data_update_scheduler`)
  - Update:
    - docker-compose.yml: switch command from scripts/start_data_update_scheduler.py to module entrypoint
  - Delete:
    - scripts/start_data_update_scheduler.py
  - Evidence:
    - git grep scripts/start_data_update_scheduler.py -> docker-compose.yml only
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-179)

- P2-SCRIPTS-AICOMMIT-REMOVE-1: move AI commit CLI to canonical package entrypoint (remove scripts/ drift risk)
  - Add:
    - aicommit/cli.py
    - aicommit/__main__.py (entrypoint: `python -m aicommit`)
  - Update:
    - tools/dev/commit.ps1
    - tools/dev/commit.sh
  - Delete:
    - scripts/ai/aicommit.py
  - Evidence:
    - git grep scripts/ai/aicommit.py -> tools/dev/commit.ps1 + tools/dev/commit.sh only
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-180)

- P2-SCRIPTS-DEVTOOLS-MOVE-1: move dev/ops scripts from scripts/ to tools/dev/ (reduce scripts/ surface; prep for scripts/ directory removal)
  - Move:
    - scripts/rebuild_metadata.py -> tools/dev/rebuild_metadata.py
    - scripts/prod_start.sh -> tools/dev/prod_start.sh
  - Update:
    - docs/数据存储和元数据管理分析报告.md: update command to python tools/dev/rebuild_metadata.py
    - docs/DOCKER_UPDATE_GUIDE.md: update path to tools/dev/prod_start.sh
    - docs/STOCK_BASIC_INFO_FIX_SUMMARY.md: update path to tools/dev/prod_start.sh
  - Note:
    - tools/dev/rebuild_metadata.py keeps explicit sys.path root insertion for direct execution.
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-181)

- P1-NO-SCRIPTS-REFS-1: remove stale scripts/ references after scripts/ directory removal (reduce confusion + avoid broken tooling)
  - Update:
    - .gitignore: drop explicit unignore of scripts/
    - .pre-commit-config-safe.yaml: point UTF-8 check hook to tools/checks/check_utf8_readonly.py
    - tools/architecture/architecture_ci_integration.py: use tools/checks/complexity_analyzer.py
    - tools/architecture/architecture_dashboard.py: point report command to tools/architecture/architecture_report.py
    - tools/checks/*.py: update help text/examples to tools/checks paths
    - tools/dev/dev.sh: update docker exec hint to tools/dev/dev.sh
    - tools/pytest/testing/*.sh: update header/usage paths; use tools/checks/verify_import_fixes.py instead of scripts/*
    - tools/diagnostics/*.py: fix header file path/name from scripts/testing/* to tools/diagnostics/*
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-182)

- P1-DOCS-NO-SCRIPTS-REFS-2: remove stale scripts/ references in active docs/tools after scripts directory removal (fail-fast docs)
  - Update:
    - .coveragerc: drop stale omit entries under scripts/ (files deleted)
    - docs/implementation/CRITICAL_PLAN_REVIEW_FINDINGS.md: replace scripts/ops/query_download_progress.py with canonical UI/service + tools/checks monitoring
    - docs/implementation/redis_task_queue_implementation_checklist.md: mark scripts/ops items as removed; avoid creating new scripts/ops monitors
  - Replacement:
    - UI/service: zui/services/unified_status_query_service.query_download_progress
    - Task monitor: tools/checks/check_recent_tasks.py + tools/checks/check_task_detail.py
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-183)

- P1-DOCS-NO-SCRIPTS-REFS-3: update active docs to use canonical download/diagnostics entrypoints (no scripts/)
  - Update:
    - docs/DATA_TYPE_CLASSIFICATION_AND_DOWNLOAD_STRATEGY.md: replace deleted initial download script with canonical unified_data_download_job.execute_daily_data_update; mark weekly job as not present
    - docs/WORK_SUMMARY_20251019.md: mark scripts/download_3month_data_sample.py as removed; point to canonical DataOperationService / scheduler
    - docs/fixes/fix-download-integrity-checks.md: point extensions/tools to tools/* instead of scripts/
    - docs/OPPONENT_ANALYZER_BASIC_FUNCTIONS_IMPLEMENTATION_REPORT.md: replace deleted scripts/backtest_opponent_analyzer.py with tools/diagnostics/opponent_price_analysis_check.py
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-184)

- P1-DOCS-NO-SCRIPTS-REFS-4: fix stale scripts-based instructions and remove fake capabilities from active docs
  - Update:
    - docs/DATE_FORMAT_FIX_REPORT.md: remove scripts-based run commands; point to tools/dev/rebuild_metadata.py (canonical rebuild)
    - docs/METADATA_FIX_SUMMARY.md: replace deleted scripts/* commands with tools/* and canonical job entrypoint notes
    - docs/symbol_writer_operations.md: rewrite to match current code (unified_download_core writes/merges; no SymbolMerger/snapshot replay scripts)
    - trad_data/tools/analyze_and_merge_stock_files.py: fix stale usage path (trad_data/tools/*)
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-185)

- P2-BACKTEST-API-CLEANUP-1: remove BacktestEngine dict-based shim; require contract objects only (reduce backward-compat debt)
  - Update:
    - backtest/engine/backtest_engine.py: drop _coerce_eval_config + config_manager/default dict; accept EvaluationRequest/EvaluationConfig only
    - strategies/ai_traders/unified_training_evaluator.py: adjust comment wording (wrapper not shim)
  - Delete:
    - tests/unit/test_backtest_engine_shim.py (obsolete: verified dict coerce)
  - Evidence:
    - in-repo BacktestEngine callers pass EvaluationRequest (no dict callers)
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD

## Debt Batch (2026-01-19 Batch-186)

- P3-DOCS-REMOVE-LITERAL-SCRIPTS-1: remove lingering literal scripts/ path mentions from active docs/comments (keep only DESIGN.md + legacy archive)
  - Update:
    - .pre-commit-config.yaml: adjust commented example path
    - docker-compose.yml: neutralize comment wording
    - aicommit/cli.py and zservices/jobs/data_update_scheduler/__main__.py: remove literal scripts paths in docstrings
    - docs/*: replace removed script paths with neutral "历史脚本入口已删除" wording
  - Verified:
    - docker compose exec -T app sh -lc (cd /app && python tools/checks/no_pyc_syntax_gate.py)
    - docker compose exec -T app sh -lc (cd /app && ruff check --select E,F,B,I,UP .)
    - docker compose exec -T app sh -lc (cd /app && mypy --strict .)
  - Rollback:
    - git revert HEAD
