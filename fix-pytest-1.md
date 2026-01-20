# fix-pytest-1：Pytest 覆盖率与告警治理规划（SSOT）

## 结论小结
- 全量 pytest 现状：TS_OFFLINE=1 口径 2714 passed / 3 skipped / 0 warnings / 55 subtests（已清零 warning）。
- 覆盖率现状：share+zinfra+zcore 基线 41%（32522 行，19169 未覆盖，xml=/tmp/coverage.core.xml）；新增 Stage ZS（zservices）覆盖率 21%（21846 行，17223 未覆盖，xml=/tmp/coverage.zservices.xml）。
- 工作策略：沿用分阶段计划并行推进，优先补高 ROI 模块（服务管理/可视化/符号服务），避免与 fix-jiagou-2 / fix-mypy-1 / fix-ui-1 的接口改动冲突。

## 最新进展（2025-12-29 Stage ZS 覆盖率）
- 命令：`docker compose exec -T app sh -lc "cd /app && TS_OFFLINE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q tests/zservices --cov=zservices --cov-report=term-missing --cov-report=xml:/tmp/coverage.zservices.xml"`。
- 结果：243 passed / 1 skipped / 1 warning，覆盖率 21%，报告 `/tmp/coverage.zservices.xml`。
- 新增补测：背景服务依赖检查（依赖缺失/未运行）、可视化配置合并与 IConfigManager（SSOT: config.unified_config_v2.config_manager）路径、符号服务缺字段回退与 ST 过滤；gap_analysis fallback 测试改为直 patch mixin 的 get_calendar_service。（注：仓库内不存在 `config/config_manager.py`）
- Top 未覆盖（高 ROI，可优先补最小测试）：
  - `zservices/services/background_service_manager.py`：service start/stop/restart 异常/状态分支。
  - `zservices/visualization/visualization_manager.py`：默认配置合并、健康检查、缓存分支。
  - `zservices/data/unified_symbol_service.py`：light/full 模式异常、索引/ts_code 过滤兜底。
- 低优先级（体量大、待架构）：orchestrator/scheduler/adapters 大型文件，如 fix-jiagou-2 有改动需先对齐再补测。

## 1) 覆盖率提升：基线顺序、优先级、停机条件

### 1.1 覆盖率基线采集顺序（推荐）
- P0-0（已完成）：share+zinfra+zcore 覆盖率基线 41%，产物 `/tmp/coverage.core.xml`（耗时约 7m27s）。
- P0-1：core + share + zinfra（先锁定底座契约/工厂/异常链路）
  - 命令：`docker compose exec -T app sh -lc "cd /app && pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q --cov=share --cov=zinfra --cov=zcore --cov-report=term-missing --cov-report=xml:/tmp/coverage.core.xml"`
  - 产物：`/tmp/coverage.core.xml` + 终端 term-missing。
- P0-2：zservices（数据下载/缺口分析/服务注册/符号服务）
  - 命令：`docker compose exec -T app sh -lc "cd /app && pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q --cov=zservices --cov-report=term-missing --cov-report=xml:/tmp/coverage.zservices.xml"`
- P0-3：strategies（训练引擎/仲裁/评估）
  - 命令：`docker compose exec -T app sh -lc "cd /app && pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q --cov=strategies --cov-report=term-missing --cov-report=xml:/tmp/coverage.strategies.xml"`
- P0-4：zui（UI 层，最后做）
  - 命令：`docker compose exec -T app sh -lc "cd /app && pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q --cov=zui --cov-report=term-missing --cov-report=xml:/tmp/coverage.zui.xml"`
- P0-5：全量汇总（可选，耗时较长）
  - 命令：`docker compose exec -T app sh -lc "cd /app && pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q --cov=. --cov-report=term-missing --cov-report=xml:/tmp/coverage.all.xml"`

### 1.2 覆盖率提升优先级（按 ROI）
- P1：核心链路必须覆盖（优先到 80%+）
  - 工厂/单例/DI：ServiceLocator/Container/Factory、get_instance/get_*_service 的入口与异常路径。
  - 数据链路：缺口分析（gate/交易日历 fail-fast/基线失败）、下载管道（dry-run/execute/结果 DTO）。
  - 契约与 DTO：对外返回结构（SymbolResult/AllSymbolsResult/Evaluation contracts/TrainingResult）。
- P2：高风险分支补齐
  - 典型：异常转换、降级路径、空数据路径、边界日期、缓存命中/失效分支。
- P3：外围/UI
  - 只做 smoke 与关键渲染契约；不追求把 UI 细节覆盖到很高。

### 1.3 停机条件（避免“追覆盖率而乱修”）
- 覆盖率采集停机
  - 单模块 coverage 跑超过 20 分钟或出现明显资源瓶颈：立即拆分 testpaths/模块，不强跑全量。
  - coverage 结果波动过大（>5%）且无代码改动：先排查并发/随机性（确保 `-p no:randomly`），不继续推进。
- 补测停机
  - 单个工作项触达 80/60/90 目标即停，不为了数字继续加测试。
  - 若需要修改公共接口/大范围重构才能提高覆盖率：先写入设计说明与回滚方案，再决定是否做。

## 覆盖率工作计划（执行版）
- 阶段顺序（按 ROI）
  - Stage ZS：zservices 高杠杆路径（handlers/gap_analysis/unified_symbol_service/data_type_specific_handler）。命令示例：`pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q tests/zservices --cov=zservices --cov-report=term-missing`.
  - Stage ST：strategies（training_manager/evaluators）。命令示例：`pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q tests/strategies tests/unit/test_unified_training_evaluator.py --cov=strategies --cov-report=term-missing`.
  - Stage ZU：zui 最小烟囱（contract/ui/page 渲染 smoke，不追高覆盖）。命令示例：`pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q tests/ui tests/contracts/test_ui_component_unified_architecture.py --cov=zui --cov-report=term-missing`.
  - Stage ALL（可选）：全量汇总一轮，验证回归面并产出 /tmp/coverage.all.xml。
- 每阶段输出
  - 覆盖率 xml + term-missing；记录到 SSOT（本文件）含：命令、耗时、覆盖率%、主要未覆盖路径（≤5 条）。
  - 如果需要新增/补测：先列最小用例清单（≤5 条），聚焦异常分支/空数据/降级路径。
- 停机/回滚规则
  - 单阶段 >20 分钟或明显阻塞，拆分 testpaths 或降级为抽样套件。
  - 若发现需要修改公共接口/大范围重构，先在本文件写明设计+回滚方案，再执行。
  - 保持 fail-fast 口径不变：每阶段结束跑 `pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q -ra` 校验。

## 1.4 业务优先级与 E2E 纳管
- 指标定位：覆盖率是辅助指标，不为数字补无业务价值的测试；核心链路达 80% 左右、外围 60% 左右即停。UI/legacy 不追高覆盖，能跑通烟囱即可。
- 补测准则：只补真实业务路径（数据下载/缺口分析/符号/训练评估/DI 契约）及降级/异常分支；不为已弃用模块补测，优先删除或隔离。
- E2E 套件（保持运行）：`tests/e2e/test_unified_symbol_integration.py`、`tests/e2e/test_data_source_symbol_unification.py`、`tests/e2e/test_minimal_pipeline.py`（需 E2E_PIPELINE_ENTRY 环境变量）。作为端到端健康信号，纳入每阶段全量回归。
- 选择性补测：若 term-missing Top5 为低价值路径（UI 细节/legacy），记录但不补；若为核心数据/训练/评估/异常路径，则按“小清单（≤5 条用例）”补齐。

## 2) 当前 skips：聚类名单与处理策略（3 skipped）

### 2.1 Skip 聚类（来自全量 `-ra` 输出）
- 1：`专家预测全部失败`（tests/contracts/test_expert_model_contracts.py::201），需确定模型/样本是否应支持。
- 1：`E2E_PIPELINE_ENTRY not set`（tests/e2e/test_minimal_pipeline.py），按需配置环境变量后可启用。
- 1：`Skip network dependency test`（tests/zservices/data/test_data_baseline_service.py），网络依赖待确认。

### 2.2 Skip 工作安排（不追求完美）
- Sprint-1（高 ROI）：确定专家预测是否仍为需求；如确认废弃则归档测试，否则补最小占位能力。
- Sprint-2（中 ROI）：视需要开启 E2E_PIPELINE_ENTRY；网络依赖测试按真实业务决定启用或长期记录为外部依赖。
- Sprint-3（低 ROI）：若新增 skip/xfail，必须留证据与移除窗口，避免造绿。

## 3) 当前 warnings：Top 聚类名单与处理策略（64 warnings）

### 3.1 Top warnings 聚类（计数来自最新 fail-fast）
- 28：`strategies.moe.moe_coordinator` / 28：`strategies.moe.expert_models` → `_config_data` 缺失，配置回退默认。
- 23：`strategies.moe.gating_network`（两条同类）→ `UnifiedConfigManagerV2.get_config` 签名不兼容。
- 20：`visualization_manager: 配置验证失败，使用默认配置`（含 cache_management/service_config 缺失）。
- 18：`zservices.market_env.market_env_judge_service: 使用回退预测策略`。
- 14：`trad_data.sources.tushare.tushare_loader: token not set; offline/mock mode`（预期内）。
- 8：`strategies.ai_traders.evaluators.rl_enhanced` 简化评估/Mock 环境告警（可接受降级）。
- 6：`DataBaselineService: 获取股票池版本号失败: get_cache_stats 缺失`（网络依赖相关）。

### 3.2 Warnings 治理工作安排（高性价比）
- Sprint-1（降噪优先）：
  - MarketEnvJudge 服务注册/降级逻辑收口（已去除异常 WARN，后续可考虑注册默认实现）。
  - NEWS SystemStatus 未定义：已补占位，观察是否清零 WARN；若仍有噪声继续收敛。
- Sprint-2（修真实缺口）：
  - MoE 配置读取：补 `_config_data` 初始化、统一 get_config 签名。
- Sprint-3（降低 ERROR 噪声）：
  - DataBaselineService 与网络依赖：补 get_cache_stats 或调整日志级别/隔离网络路径。
  - visualization_manager 配置缺失：提供默认配置或单次提示。

## 4) 复现与证据（可再生成）
- 全量稳定口径（含 skip 列表）：`docker compose exec -T app sh -lc "cd /app && pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q -ra"`
- warnings/error 聚类：对上述输出做 grep 聚类（建议在容器内重跑并采样 Top）。
