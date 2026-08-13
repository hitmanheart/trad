# 文件路径：docs/architecture/CONFIG_GOVERNANCE.md
# 文件名：CONFIG_GOVERNANCE.md
# 文件职责：定义项目配置层的治理边界、分层口径、弱引用盘点方法与 `config/unified_config_v2.py` 的最小拆分路线，避免未来配置继续散落和脑裂。

# 配置治理（Config Governance）

## 结论小结

- 目标：把项目配置层从"能跑但越来越难看懂"收口成"谁是正式主链、谁是实验入口、谁只是模板或历史候选"一眼能分清的结构。
- 为什么要做：如果配置层长期混装，最直接的后果不是"代码不好看"，而是以后改训练计划、数据源、风控、UI 开关时，容易改错位置、读错来源，最后影响数据下载、训练口径和交易计划，拖慢验证赚钱链路的速度。
- 做完如何判断有没有用：看 3 件事--新人能否快速找到正式配置入口、未来新增配置是否知道该放哪一层、弱引用/历史配置是否不再混在正式主链里误导人。
- 配置缓存治理与配置清单登记已并入本文，不再单独维护第二篇入口文档。

## 1）当前事实（基于本地代码事实）

- `config/unified_config_v2.py`
  - 主管理器为 `UnifiedConfigManagerV2`
  - 同时承担 schema、读取、环境覆盖、writeback 与兼容入口；是否拆分按职责和消费者判断，不以行数作为治理目标
- `config/` 根目录
  - 同时包含正式配置、研究配置、配置访问代码和验证器
  - 文件数量与格式分布属于当次 no-write 盘点，不写入长期契约，避免安全退役后留下陈旧数字
- 当前统一配置主链（明确由 `UnifiedConfigManagerV2` merge / 管理）主要包括：
  - `config/config.json`
  - `config/system/visualization_config.yaml`
  - `config/system/evolution_enhancement_config.yaml`
- `config/strategies.yml -> strategies.definitions` 与不存在的 `config/strategies/*.json -> strategies.configs` 目录 overlay 已于 2026-08-13 退役：没有业务消费者，且与当前 trader/selector/strategy registry 入口并行造成误导。不得恢复这些 overlay 或 `StrategyConfigManager`；typed `StrategyConfig`、`config_dir` 和 `get_strategy_config()` 继续保留，正式策略入口以项目契约、当前四个 trader、selector 和 `strategies/strategy_registry.py` 为准。
- 当前 research-only 直读配置（不再并入统一配置主链）：
  - `config/optuna_research_config.json`
- 当前大量调用方直接依赖：
  - `config.unified_config_v2.get_system_config`
  - `config.unified_config_v2.get_training_config`
  - `config.unified_config_v2.get_backtest_config`
  - `config.unified_config_v2.get_risk_management_config`
  - `config.unified_config_v2.get_config_value`
  - `config.unified_config_v2.config_manager`

## 2）问题判断

- 问题 1：`unified_config_v2.py` 值不值得治理
  - 结论：值得
  - 原因：问题不在"行数大"，而在"一个文件同时承担 schema、加载、overlay merge、环境变量覆盖、writeback、兼容 dict API、诊断、特例默认值"
- 问题 2：根目录 `config/` 是否值得治理
  - 结论：值得
  - 原因：当前目录里同时混放了：
    - 正式 SSOT 配置
    - 实验训练 schedule
    - 模板/示例
    - 配置访问代码
    - 配置验证器
    - 疑似弱引用/历史候选文件
- 问题 3：是否应该立即大拆/大删
  - 结论：不建议
  - 原因：`config.unified_config_v2` 已是正式主链入口；大拆容易影响大量调用方，直接把"看起来更整洁"换成"主链读歪了"

## 3）当前结构 -> 目标结构

- 当前结构
  - `config/unified_config_v2.py`：统一入口 + 多职责实现
  - `config/` 根目录：正式配置、实验 schedule、模板、验证器、历史候选混放
- 目标结构
  - 对外入口保持不变：
    - 继续保留 `config.unified_config_v2`
  - 内部职责收口：
    - schema / loader / env override / writeback / diagnostics / 特例配置访问分层
  - 配置目录分层可读：
    - 正式 SSOT
    - 系统专项配置
    - 实验/研究配置
    - 模板/示例
    - 测试专用配置
    - 候选归档清单

## 4）推荐方案（最省心）

- 方案 A：保住正式入口，先做内部拆责 + 目录分层治理
- 为什么推荐：
  - 不破坏已有 import 面
  - 对正式训练、交易、UI 风险最低
  - 最适合在不影响赚钱主链的前提下长期填坑
- 具体步骤：
  - 第一步：先把配置层治理规则写成本文件
  - 第二步：把 `config/` 文件按"正式 / 实验 / 模板 / 测试 / 弱引用候选"登记
  - 第三步：对 `unified_config_v2.py` 做"对外不变、内部拆责"
  - 第四步：只对确认无正式消费者的弱引用文件做归档候选处理

## 5）备选方案（更强但更复杂）

- 方案 B：直接物理重排 `config/` 目录
  - 例如拆成：
    - `config/core/`
    - `config/system/`
    - `config/experiments/`
    - `config/templates/`
    - `config/tests/`
    - `config/archive_candidates/`
- 不优先推荐原因：
  - 路径改动面大
  - 需要同步改文档、测试、脚本、调用路径
  - 当前收益不一定大过迁移成本

## 6）`unified_config_v2.py` 最小拆分路线

- 当前职责切片
  - 数据结构：
    - 多个 dataclass（如 `DataSourceConfig / TrainingConfig / BacktestConfig / UnifiedConfig`）
  - 加载与 merge：
    - `_load_config`
    - `_load_json_config`
    - `_merge_additional_configs`
  - 环境变量覆盖：
    - `_apply_env_overrides`
    - `_convert_env_value`
    - `_set_nested_value`
  - 对象构造：
    - `_create_config_object`
    - `_get_default_config`
  - 兼容访问：
    - `get_config / get_value / get_config_value / get_raw_config_data`
  - 写回/持久化：
    - `set_config / delete_config / save_config / save_main_config / save_value`
  - 特例配置：
    - `get_evolution_enhancement_config`
    - `validate_evolution_enhancement_config`
  - 诊断与 reload：
    - `get_config_diagnostics`
    - `reload_config`

- 推荐拆分目标（保持 `config.unified_config_v2` 对外不变）
  - `config/unified_schema.py`
    - 放 dataclass / typed schema
  - `config/unified_loader.py`
    - 放主配置加载、JSON/YAML merge、默认值
  - `config/unified_env_override.py`
    - 放环境变量覆盖与类型转换
  - `config/unified_writeback.py`
    - 放持久化、writeback、dirty path 规则
  - `config/unified_special_configs.py`
    - 放 `evolution_enhancement` 这类专项特例访问

- 强约束
  - 禁止第一刀就改调用方 import 面
  - 禁止把 writeback 语义、overlay 语义、环境变量语义同时大改
  - 禁止为了让测试过而改变真实配置读写语义

## 7）`config/` 目录治理分层

- A 类：正式主链 SSOT / 正式活跃配置
  - 示例：
    - `config/config.json`
    - `config/training_schedule.json`
    - `config/system/trading_policy_config.json`
    - `config/unified_config_v2.py`
    - `config/data_download_config.py`
    - `config/time_window_config.py`
  - 规则：
    - 保留
    - 变更需走 Docker 正式验证

- B 类：正式专项配置 / 系统级配置
  - 示例：
    - `config/system/evolution_enhancement_config.yaml`
    - `config/system/visualization_config.yaml`
    - `config/news/entity_relation_config.yaml`
  - 规则：
    - 可保留
    - 应逐步收口到更明确的子目录口径

- C 类：实验 / 研究活跃配置
  - 示例：
    - `config/training_schedule_bucket_experiment_stable.json`
    - `config/training_schedule_bucket_experiment_trend.json`
    - `config/training_schedule_d2_action_tuning_stable_explorer.json`
  - 规则：
    - 不删除
    - 应在 README / howto 中明确"这是实验入口，不是正式默认入口"

- D 类：模板 / 示例
  - 示例：
    - `config/training_config_template.yaml`
    - `config/training_config_examples.json`
  - 规则：
    - 应与正式运行配置分开理解
    - 后续适合往 `templates/` 或 `examples/` 语义收口

- E 类：测试专用 / 弱引用候选
  - 当前这批已清空
- 后续若再出现弱引用/测试专用/历史支线配置，必须先登记到本文配置清单章节
  - 规则：
    - 先确认消费者
    - 若无正式消费者，再列入归档候选

## 8）治理顺序（强约束）

- 第一阶段：只做盘点和文档
  - 建立配置清单
  - 标记 A/B/C/D/E 类
  - 不改路径、不删文件

- 第二阶段：只拆 `unified_config_v2.py` 内部职责
  - 保持对外入口不变
  - 增加 Docker 验证和 import 契约测试

- 第三阶段：只处理弱引用候选
  - 逐个核对消费者
  - 先移到候选归档清单，再考虑物理迁移/删除

## 9）当前不建议做的事

- 不建议直接把 `config/` 全量挪目录
- 不建议直接批量删除"看起来没用"的 `.json`
- 不建议先改 `config/__init__.py` 的公共入口
- 不建议让 `unified_config_v2.py` 第一刀就失去 `config_manager / get_*_config / get_config_value` 这些兼容面

## 10）可执行验收

- 验收 1：README 能找到本文件入口
- 验收 2：团队能说清 `config/` 中哪些是正式、哪些是实验、哪些是模板、哪些是候选归档
- 验收 3：未来拆 `unified_config_v2.py` 时，对外 import 面不变
- 验收 4：任何候选删除项都能明确回答"谁还在用 / 谁不再用 / 用 Docker 怎么验证"

## 11）后续任务建议

- 任务 1：持续维护本文中的配置清单与 A/B/C/D/E 分类（逐文件补充消费者证据）
- 任务 2：对 `unified_config_v2.py` 做内部职责拆分设计与第一刀实施
- 任务 3：对 E 类弱引用候选逐个做消费者核对，再决定归档或保留

## 12）并入的附属治理内容

- 已并入：
  - 配置缓存治理（已并入）
  - 配置清单登记（已并入）
- 以后若要看：
  - 主配置缓存语义
  - `reload_config()` 边界
  - 私有 `_config_cache` 白名单
  - `config/` 目录逐文件 A/B/C/D/E 分类
  - 非 `config/` 配置 / 注册入口只读清单
  统一只看本文。

## 13）正式配置最小校验链（2026-07-13）

- `config/config.json` 仍是正式主配置 SSOT；不按文件行数拆分，也不新增平行配置入口。
- `config.config_validator.validate_config_document()` 是主配置的最小文档契约：校验 JSON 根节点、已出现的关键对象段、路径字符串、日志级别及 Redis/Mongo 端口范围。
- 两条加载链必须使用同一校验：兼容 `config.config_utils.load_config()` 通过 `ConfigValidator.validate_all_configs()` 调用；正式 `UnifiedConfigManagerV2` 在 overlay 与环境变量覆盖完成后直接调用纯校验函数。
- 唯一正式边界是 `config.config_validator`。`zinfra.config.config_validator` 仅保留为通用规则校验和 DI 兼容面；未传入 `rules` 时它只做基础结构检查，不得被解释为主配置验收，也不得被生产配置加载链新增导入。
- 无消费者的 `ConfigValidator` 版本保存占位与 `data_cache/config_version_history.json` 已删除；正式验证器只负责校验，不得创建版本历史文件。未来若要引入配置版本治理，必须先定义产物路径、消费者、回退语义和拒绝测试。
- 本校验刻意允许最小生成配置，避免把配置重构升级为一次全局 schema 迁移；未来新增关键字段时，先在这里补局部契约和拒绝测试，再扩展消费者。
- 验收：正式配置可通过，错误段类型或端口必须 fail-fast，且生产代码不得导入遗留同名验证器；测试入口为 `tests/unit/config/test_formal_config_validation.py`。

## 14）内部拆责第一刀：环境变量覆盖

- `config/unified_env_override.py` 只承接 legacy 环境变量拒绝、正式环境变量映射、嵌套赋值和标量转换；不读取文件、不持有缓存、不写回配置。
- `UnifiedConfigManagerV2` 保留 `_apply_env_overrides`、`_set_nested_value`、`_convert_env_value` 作为兼容薄委托，所有公开 import 与正式配置语义保持不变。
- 本阶段不拆 schema、overlay merge、writeback、默认值或专项配置访问，避免把内部整理扩大为正式配置迁移。

## 15）内部拆责第二刀：schema

- `config/unified_schema.py` 只承接 `UnifiedConfig` 及其子 dataclass 默认值；不得读取环境变量、文件或运行时状态。
- `config.unified_config_v2` 继续重导出相同 schema 类，`config/__init__.py` 和既有调用方无需改 import。
- schema 迁移必须验证类身份、默认值和正式加载后的类型，禁止借此调整风险、训练、回测或数据库默认值。

## 16）内部拆责第三刀：loader 与 overlay

- `config/unified_loader.py` 只承接 JSON 读取回退、策略 YAML、可视化 YAML、进化增强 YAML 和策略目录 JSON 的合并。
- `UnifiedConfigManagerV2` 保留 `_load_json_config` 与 `_merge_additional_configs` 薄委托，并继续负责主配置、环境覆盖、校验和 typed config 的既有顺序。
- overlay 所有权、异常回退与路径不变；不得让 loader 写回任何配置文件。

## 17）内部拆责第四刀：writeback

- `config/unified_writeback.py` 只承接主 SSOT 键可持久化判定和原子 JSON 写入；不得读取 overlay 或修改有效配置。
- `UnifiedConfigManagerV2` 继续持有 dirty path、overlay fail-fast 与 `save_config` / `save_main_config` 的公开兼容语义。
- writeback 只能写主 `config.json`，不得将 merged overlay、环境覆盖或运行时有效配置写回磁盘。
