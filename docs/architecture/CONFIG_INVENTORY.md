# 文件路径：docs/architecture/CONFIG_INVENTORY.md
# 文件名：CONFIG_INVENTORY.md
# 文件职责：登记 `config/` 目录当前文件清单、分层分类、主要消费者证据与治理动作，避免后续误删、误读、误把实验配置当正式主链。

# 配置清单登记（Config Inventory）

## 结论小结

- 目标：把 `config/` 目录里“哪些必须保留、哪些只是专项支线、哪些是实验、哪些是模板、哪些只是待核候选”一次讲清楚。
- 为什么要做：如果正式训练、交易计划、数据下载、UI 配置和历史试验文件继续混在一起，后面最容易出现“改错配置入口、误把旧实验当正式口径”，直接拖慢回测、训练和交易验证速度。
- 做完如何判断有没有用：后续新增配置时，团队能先定位所属分层；盘点弱引用文件时，能直接回答“谁在用、是否正式、能不能动”。

## 1）盘点范围与方法

- 本次盘点对象：
- `config/` 下当前共 `36` 个源码/配置文件
  - 不包含 `__pycache__/` 下 `24` 个 `.pyc` 缓存文件
- 本次证据来源：
  - 代码检索：`config.unified_config_v2`、`training_schedule.json`、`trading_policy_config.json`、`path_manager.py`、`data_download_config.py` 等关键词
  - 消费者检索：优先看 `zservices/`、`zinfra/`、`zui/`、`tools/`、`tests/`
  - 文件本体核对：对 0 命中或弱命中的文件直接看内容
  - 特别规则：若文件通过默认路径或统一配置 loader 被隐式加载，即使检索命中少，也不能直接判定“没用”

## 2）分类口径

- A 类：正式主链 SSOT / 公开入口
  - 直接影响正式训练、交易计划、数据下载、统一配置读取
- B 类：正式专项配置 / 系统活跃支线
  - 不一定是赚钱主链入口，但当前系统确有正式消费者
- C 类：实验 / 研究活跃配置
  - 当前仍值得保留，但不能冒充默认正式入口
- D 类：模板 / 示例
  - 用来示范或辅助人工配置，不是正式运行默认值
- E 类：测试专用 / 弱引用候选
  - 暂不删除；先核对消费者，再决定保留、归档或合并

## 3）A 类：正式主链 SSOT / 公开入口（9）

| 路径 | 当前角色 | 主要消费者证据 | 治理动作 |
|---|---|---|---|
| `config/__init__.py` | `config` 包公共入口 | 对外 re-export `unified_config_v2` typed getter | 保留；继续作为兼容入口 |
| `config/config.json` | 主配置 SSOT | `unified_config_v2` 主配置、交易/评估/UI/服务广泛读取 | 保留；后续继续把散落键收口到这里或其正式 overlay |
| `config/data_download_config.py` | 数据下载正式配置入口 | `zservices/data/*`、scheduler、UI 下载页直接使用 | 保留；新增下载类配置优先归这里 |
| `config/data_validation_config.py` | 数据状态/校验配置 | `zservices/data/unified_data_status_service.py` 使用 | 保留；后续不要再分裂新一套数据校验配置 |
| `config/path_manager.py` | 路径 SSOT | 数据层、训练、scheduler、回测、工具大量直接依赖 | 强保留；禁止再并行发展第二套路由中心 |
| `config/strategies.yml` | 策略配置 overlay | `zservices/utils/strategy_config_manager.py` 使用，且被 `unified_config_v2` merge | 保留；策略键新增优先走这里或统一配置主链 |
| `config/training_schedule.json` | RL 正式训练计划 | scheduler、runtime、训练工具、契约测试直接依赖 | 强保留；正式训练只认这条主链 |
| `config/unified_config_v2.py` | 统一配置正式入口 | 全项目大量 import，当前配置主链核心 | 强保留；未来只做内部拆责，不改外部入口 |
| `config/system/trading_policy_config.json` | 交易政策正式配置 | `trading_policy_service`、计划生成、UI/审计服务使用 | 强保留；影响交易计划读板与风险约束 |

## 4）B 类：正式专项配置 / 系统活跃支线（20）

| 路径 | 当前角色 | 主要消费者证据 | 治理动作 |
|---|---|---|---|
| `config/ai_assistant_config.json` | AI 助手配置 | `zservices/utils/ai_assistant.py`、`aicommit/ai_commit_generator.py` | 保留；归入“开发辅助专项配置”口径 |
| `config/ai_commit_prompts.json` | AI commit prompt 配置 | `aicommit/ai_commit_generator.py` | 保留；与 AI 辅助配置并列管理 |
| `config/config_utils.py` | 配置辅助工具 | `zservices/utils/ai_assistant.py`、密钥治理测试使用 | 保留；后续可与 secret/config helper 一并整理 |
| `config/config_validator.py` | 通用配置验证入口 | `backtest/configs/backtest_config_loader.py` 使用 | 保留；后续可并入更清晰的 validation 层 |
| `config/config_validation/__init__.py` | 配置验证子包入口 | 被 `config_validator.py` 通过包入口导入 | 保留；它不是弱引用，而是现有验证链的一部分 |
| `config/config_validation/backtest_config_validator.py` | 回测配置验证器 | 被 `config_validator.py` 间接调用 | 保留；属于 validation 支线活跃代码 |
| `config/config_validation/date_validators.py` | 日期验证器 | 被 `backtest_config_validator.py` 调用 | 保留；与验证链成组管理 |
| `config/config_validation/field_validators.py` | 字段验证器 | 被 `backtest_config_validator.py` 调用 | 保留；与验证链成组管理 |
| `config/mapping/mapping_config.json` | 映射专项配置 | `zcore/mapping/config_manager.py` 使用 | 保留；归入专项配置子目录口径 |
| `config/news/entity_relation_config_schema.yaml` | 新闻实体关系 schema | `entity_relation_validator.py` 默认路径隐式加载 | 保留；与新闻配置/验证器成组管理 |
| `config/news/entity_relation_config.yaml` | 新闻实体关系正式配置 | `news/entity_relation_extractor.py` 使用 | 保留；属于新闻专项正式配置 |
| `config/news/entity_relation_validator.py` | 新闻配置验证器 | 新闻验证测试直接覆盖 | 保留；与 news 配置成组管理 |
| `config/performance.json` | Web 性能配置 | `zinfra/web_performance/*` 使用 | 保留；归入系统专项配置 |
| `config/prompts/cloud_review_reasoning_v1.json` | 云审查 prompt 配置 | `cloud_review_payload_service` 与对应工具/测试使用 | 保留；属于外部 AI 支线正式配置 |
| `config/time_window_config.json` | 时间窗口 JSON 配置 | `time_window_config.py` 默认从该路径读写，`calculate_date_range/get_lookback_years` 当前仍有消费者 | 保留；它不是孤立文件，而是时间窗口管理器的默认载体 |
| `config/time_window_config.py` | 时间窗口代码配置 | `fund_behavior_analyzer`、`unified_data_manager` 等使用 | 保留；未来若收口，优先保留模块名不变 |
| `config/system/evolution_enhancement_config.yaml` | 进化增强专项配置 | 被 `unified_config_v2` merge，并有 typed getter/validator | 保留；后续不单独散落默认值 |
| `config/system/paper_auto_evolution_config.json` | paper 自动演进配置 | `paper_auto_evolution_service.py` 使用 | 保留；属于 paper 支线正式配置 |
| `config/system/paper_feedback_gate_config.json` | paper 反馈门禁配置 | `paper_trading_feedback_service.py` 使用 | 保留；属于 paper 支线正式配置 |
| `config/system/paper_risk_management_promotion_config.json` | paper 风控晋升配置 | `paper_risk_management_promotion_service.py` 使用 | 保留；属于 paper 支线正式配置 |
| `config/system/visualization_config.yaml` | 可视化专项配置 | 被 `unified_config_v2` merge，服务于可视化/进化读板 | 保留；归入 system 专项配置 |

## 5）C 类：实验 / 研究活跃配置（4）

| 路径 | 当前角色 | 主要消费者证据 | 治理动作 |
|---|---|---|---|
| `config/training_schedule_bucket_experiment_stable.json` | bucket 实验训练计划 | 当前未见正式主链消费者，命名明确为 experiment | 保留；在文档中明确“非默认正式入口” |
| `config/training_schedule_bucket_experiment_trend.json` | bucket 实验训练计划 | 当前未见正式主链消费者，命名明确为 experiment | 保留；与上项成组管理 |
| `config/training_schedule_d2_action_tuning_stable_explorer.json` | D2 action 调优计划 | 仅实验脚本/边界测试引用 | 保留；继续按实验配置理解 |
| `config/hpo_config.json` | HPO 研究专项配置 | 被统一配置 merge，但当前更像研究入口而非正式周训入口 | 保留；后续若长期停用，再下调到 E 类候选 |

## 6）D 类：模板 / 示例（2）

| 路径 | 当前角色 | 主要消费者证据 | 治理动作 |
|---|---|---|---|
| `config/training_config_examples.json` | 示例配置集合 | 当前未见正式代码直接消费 | 保留；未来适合移动到 `examples/` 语义 |
| `config/training_config_template.yaml` | 训练模板配置 | 当前未见正式代码直接消费 | 保留；未来适合移动到 `templates/` 语义 |

## 7）E 类：测试专用 / 弱引用候选（0）

### E1）测试锁定样本 / 测试专用

| 路径 | 当前角色 | 主要消费者证据 | 治理动作 |
|---|---|---|---|

- 当前已清空
  - 第一批测试样本与无消费者测试配置已完成迁移/删除

### E2）弱引用候选 / 历史遗留待核

| 路径 | 当前角色判断 | 主要证据 | 治理动作 |
|---|---|---|---|

- 当前已清空
  - 第一批旧研究支线已完成删除
  - `config_version_history.json` 已迁为运行时文件：`data_cache/config_version_history.json`

## 8）第一批建议名单

- 已执行（2026-04-04）
  - `config/daily_workflow_config.json` → 已迁到 `tests/fixtures/moe_boundary_samples.py`
  - `config/feature_flags.json` → 已迁到 `tests/fixtures/moe_boundary_samples.py`
  - `config/integration_test_config.json` → 已删除（未发现真实消费者）
  - `config/test_config.json` → 已删除（未发现真实消费者）
  - `config/data_update_schedule.json` → 已删除（正式调度改由 `zservices/jobs/data_update_scheduler/defaults.py` 管理）
  - `config/cache_strategies.json` → 已删除（同类语义已收口到 `config/config.json -> redis_sizing.cache_strategies`）
  - `config/minute_data_config.json` → 已删除（同类语义已收口到 `config/config.json -> minute_data`）
  - `config/redis_sizing.py` → 已删除（同类语义已收口到 `config/config.json -> redis_sizing`）
  - `config/data_config.py` → 已删除（未发现真实消费者，主链已由 `path_manager.py + unified_config_v2` 承担）
  - `config/environment_config.py` → 已删除（仅剩测试重置痕迹，无正式消费者）
  - `config/path_config.py` → 已删除（路径 SSOT 已收口到 `config/path_manager.py`）
  - `config/service_governance_config.py` → 已删除（治理主链已走 `zservices.governance/*`）
  - `config/service_governance_validator.py` → 已删除（未发现真实消费者）
  - `config/adjustment_rules.json` → 已删除（旧 `DynamicParameterAdjuster` / `OptimizationLoop` 研究支线已退役删除，未见正式主链消费者）
  - `config/gating_rules.json` → 已删除（旧 `DynamicParameterAdjuster` / `OptimizationLoop` 研究支线已退役删除，未见正式主链消费者）
  - `config/monitor_config.json` → 已删除（未发现真实消费者）
  - `config/news_source_weights.json` → 已删除（新闻正式读取已转为局部 yaml / 运行时权重文件）
  - `config/training_coordinator_config.json` → 已删除（正式训练协调配置来自统一配置键 `training_coordinator`）
  - `config/config_version_history.json` → 已迁到运行时 `data_cache/config_version_history.json`

- 第一批“可迁移到测试目录 / fixture”的项
  - 当前这批已处理完成
- 第一批“重复来源，优先归档”的项
  - 当前这批已处理完成
- 第一批“旧 Python 管理器，优先核删”的项
  - 当前这批已处理完成
- 第一批“旧研究支线，优先归档”的项
  - 当前这批已处理完成
- 第一批“特殊处理，不建议直接删”的项
  - 当前这批已处理完成
    - `config/config_version_history.json` 已改为运行时生成文件 `data_cache/config_version_history.json`

## 9）当前结构判断

- 当前这批 E 类已清空
  - 当前 `config/` 根目录已不再保留已确认无正式消费者的测试样本、重复来源、旧 Python 管理器和旧研究支线
- 但也不应继续让 E 类无限留在根目录
  - 原因：后续新增配置如果继续往根目录堆，会让正式主链和历史草稿越来越难分
- 当前最该执行的动作不是“大删”
  - 而是守住“新增配置准入规则”，避免旧问题再次回潮

## 9.1）配置入口收口进展（2026-04-04）

- 已完成收口：
  - `zservices/services/background_service_manager.py`
    - 原先问题：使用 `zinfra.config.get_config("services", {})` + 私有 `_config_cache`
    - 真实后果：长期读不到 `config/config.json` 中的正式 `background_services` 结构，默认后台服务注册口径与正式配置脱节
    - 当前状态：已改为优先读取 `config.unified_config_v2 -> background_services`
    - 当前结果：Docker 下可正确注册
      - `data_scheduler`
      - `training_scheduler`
      - `catalog_refresh_service`
- 当前继续保留为专项例外：
  - `config/time_window_config.py`
    - 原因：专用时间窗口配置管理器，带独立 JSON 载体与计算/审计语义
  - `zcore/mapping/config_manager.py`
    - 原因：映射专项配置 SSOT，不属于主系统配置的低价值旁路
- 当前治理结论：
  - 后续优先防新增散落配置缓存
  - 不把专项配置管理器为了“表面统一”硬塞回主配置主链

## 10）新增配置准入规则（建议立即执行）

- 正式训练/交易/数据下载配置
  - 优先进入 `config/config.json`、`config/training_schedule.json`、`config/system/*.json|yaml` 或正式 Python 配置入口
- 专项系统配置
  - 统一进入对应子目录，如 `config/system/`、`config/news/`、`config/prompts/`、`config/mapping/`
- 实验配置
  - 命名必须显式带 `experiment`、`candidate`、`probe`、`template`、`example`
- 测试专用配置
  - 不再继续留在 `config/` 根目录；优先迁往测试专用目录
- 弱引用配置
  - 未查清消费者前，不得再作为新功能默认入口

## 11）后续治理顺序

- 任务 1：先处理测试锁定样本
  - 已完成：
    - `daily_workflow_config.json`
    - `feature_flags.json`
    - `integration_test_config.json`
    - `test_config.json`
- 任务 2：再处理重复来源文件
  - 已完成：
    - `cache_strategies.json`
    - `minute_data_config.json`
    - `redis_sizing.py`
    - `data_update_schedule.json`
- 任务 3：再处理旧 Python 管理器
  - 已完成：
    - `data_config.py`
    - `environment_config.py`
    - `path_config.py`
    - `service_governance_config.py`
    - `service_governance_validator.py`
- 任务 4：最后处理研究旧支线与特殊文件
  - 已完成：
    - `adjustment_rules.json`
    - `gating_rules.json`
    - `monitor_config.json`
    - `news_source_weights.json`
    - `training_coordinator_config.json`
    - `config_version_history.json`（已迁运行时）

## 12）非 `config/` 配置 / 注册入口只读清单（2026-04-29）

- 本节目标
  - 补齐 DS-006 提到的 `news/config`、`models/registry`、`strategies/strategy_registry.json`、`trad_data/unified` 等非 `config/` 配置样入口。
  - 当前只登记生产者 / 消费者 / 风险边界，不迁移、不删除、不改加载默认路径。
- 为什么要做
  - 对炒股赚钱来说，最怕“哪个配置才是正式入口”说不清，导致训练、选股、市场环境模型、新闻信号、数据索引读错来源。
  - 先把外部入口登记清楚，可以减少后续误删 registry、误迁数据索引、误把旧策略注册表当默认正式主链的风险。
- 做完如何判断有没有用
  - 后续看到这些目录或文件时，能直接判断：正式入口、专项入口、历史/弱引用候选，还是需要单独审计。

| 路径 | 当前角色判断 | 主要消费者证据 | 治理动作 |
|---|---|---|---|
| `news/config/signal_caps.json` | 新闻信号融合专项活跃配置 | `news/signal_fuser.py` 默认路径；`tests/news/test_news_smoke_imports.py` 显式读取；Docker 只读探针确认 `SignalFuser(config_path="news/config/signal_caps.json")` 可加载 `news/policy/nda/nbs/default_cap_pct` | 保留；归入新闻专项配置，不迁到主 `config/`；若要改权重或 cap，按新闻信号融合默认值影响面审计 |
| `news/config/news_source_weights.json` | 新闻旧权重配置 / 历史文档残留候选 | 当前代码未见直接消费者；`docs/news/*` 仍有历史说明；本文件第 8 节记录 `config/news_source_weights.json` 已删除且新闻正式读取转为局部 yaml / 运行时权重 | 保留并标记 `historical_news_config_candidate`；不作为正式默认入口；后续若要清理需先核对新闻链是否仍有人工复盘价值 |
| `news/analyzers/news_analyzer_config.yaml` | 新闻分析器专项配置 | `news/analyzers/news_policy_analyzer.py` 默认从自身目录读取；用于 `NewsPolicyAnalyzer` 的 `news_topics/source_weights/decay` 等只读分析参数；`NewsFeatureProvider` 通过 analyzer 间接消费 | 保留；这是新闻分析器当前专项配置入口，不是主 `config/` 配置；不得把它理解成正式训练默认接线 |
| `news/config/news_topics.json` | 新闻主题词库 / 历史支线候选 | 当前代码未见直接消费者；`news/analyzers/news_policy_analyzer.py` 从自身目录下 `news_analyzer_config.yaml` 读取 `news_topics`，不是直接读本 JSON；`docs/news/*` 有历史说明 | 保留并标记 `historical_news_lexicon_candidate`；先按历史/研究词库和人工复盘参考理解，不直接删除 tracked 文件 |
| `news/config/news_entity_mapping.json` | 新闻实体映射历史候选 | 当前代码未见直接消费者；正式实体关系提取默认读 `config/news/entity_relation_config.yaml`；Docker 只读探针确认 `EntityRelationExtractor.config_path=config/news/entity_relation_config.yaml`；文件仍 Git tracked | 保留并标记 `historical_entity_mapping_candidate`；不得在未确认人工映射价值前删除 tracked 配置 |
| `models/registry/versions.json`、`models/registry/evaluations.json`、`models/registry/models/*.pkl` | MarketEnv / KMeansTransformer 正式模型 registry 与产物根 | `zservices/market_env/model_management.py` 默认读写 `versions.json/evaluations.json`；`daily_facts_runtime.py`、`training_runtime.py`、`rl_training_runtime_market_env.py` 使用 `ModelRegistry("models/registry")`；备份工具也点名 | 强保留；这是模型 registry，不是普通配置文件；任何迁移/清理必须升级为模型治理影响面审计 |
| `strategies/strategy_registry.json` | 策略注册表本地运行期文件；当前事实 SSOT 为 `strategies/strategy_registry.json`；旧 `StrategyManager` challenger 写入缺失 `config/strategy_registry.json` 的路径已 fail-fast 退役 | `strategies/strategy_registry.py` 默认读写 `strategies/strategy_registry.json`；`zservices/training/rl_training_runtime.py` 通过 `get_registry()` 只读采集 active/pending 策略快照；Docker 只读探针确认 `StrategyRegistry.default_path=/app/strategies/strategy_registry.json`、`total_strategies=1095`；`strategies/strategy_manager.py` 的 `add_challenger_strategy/_update_registry` 已改为直接 `RuntimeError`，并由 `tests/strategies/test_strategy_manager_retired_rl_guard.py` 保护不写 registry；文件当前被 `*.json` 忽略、未 tracked | 已完成单对象审计与最小退役护栏；标记 `strategy_registry_path_mismatch_candidate / formal_snapshot_read_consumer_exists / legacy_manager_write_path_retired`；保留，不迁移、不删除、不改 `StrategyRegistry` 加载默认路径；若要改 registry SSOT，必须升级为完整影响面审计 |
| `trad_data/unified/field_mapper.py` | 旧字段映射工具代码 | 文件 Git tracked；当前仅见自身测试代码，未见正式消费者 | 保留并候选观察；若未来清理，需先确认 `trad_data` 旧映射链是否已退役 |
| `trad_data/unified/field_mapping.json` | 旧字段映射配置 | 文件 Git tracked；当前未见直接消费者 | 保留并候选观察；不得在未确认旧映射链前删除 tracked 配置 |
| `trad_data/unified/index.json` | 数据目录索引运行期文件 | `trad_data/index_manager.py` 默认路径 `/app/trad_data/unified/index.json` | 保留；这是数据索引入口，不属于可随意迁移的配置文件 |

- 当前治理结论
  - `models/registry` 与 `trad_data/unified/index.json` 是高影响正式 / 准正式入口，不能按配置清理对象处理。
  - `news/config` 已完成四个文件只读审计：`signal_caps.json` 是活跃新闻信号融合配置；`news_source_weights.json / news_topics.json / news_entity_mapping.json` 当前未见直接代码消费者，更接近历史文档残留、研究词库或人工映射候选。
  - `news/analyzers/news_analyzer_config.yaml` 是 `NewsPolicyAnalyzer` 的专项配置入口；它只修复新闻分析器自身配置缺失，不代表新闻/政策训练已重新接入正式训练后端。
  - 新闻/政策模块当前冻结为研究 / 历史 / 可选桥接口径：不得接入正式训练、选股、计划生成、资金、订单或仓位链路；若未来要正式接入，必须另开完整影响面审计，覆盖训练输入字段、`feature_set_id`、schema、latest/history/manifest、回退和收益证据。
  - `strategies/strategy_registry.json` 已完成单对象审计：当前事实 SSOT 是 `strategies/strategy_registry.json`，并且 `rl_training_runtime.py` 存在正式训练 runtime 的只读快照消费者；`config/strategy_registry.json` 当前不存在，旧 `StrategyManager` challenger 写入路径已改为 fail-fast 退役，避免未来误生成第二份 registry。
  - `trad_data/unified/field_mapper.py` 与 `field_mapping.json` 是 tracked 旧映射入口，当前消费者弱，但不能直接删除。

- 下一步建议
  - 推荐方案：DS-006 当前配置样入口阶段性收口；新闻/政策模块暂不接入项目，后续只允许做历史/研究口径维护和文档事实收口。
  - 备选方案：若用户要继续收口策略 registry，先做 `StrategyRegistry` 测试隔离或 registry SSOT 完整影响面审计；不得直接把 `config/strategy_registry.json` 补成新入口。
  - 停止条件：只要涉及模型 registry、数据索引、正式策略加载、新闻/政策正式接入、新闻信号融合默认值、策略 registry SSOT、挑战者写入路径或 tracked 新闻配置删除，就不得直接迁移或删除。
