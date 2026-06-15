# Pandera 分阶段接入设计（Trad）

## 结论小结

- 目标不是"把 Pandera 装进项目"，而是把它收口成 `trad` 现有验证体系里的 **DataFrame 契约补强层**。
- 现有仓库已经有统一验证骨架，但验证实现存在迁移期双层并存与规则执行不完整的问题；Pandera 不能再引入第三套验证主链。
- 推荐正式接线方式：
  - **共享 DataFrame 契约层**：负责定义 Pandera schema，并把校验结果转换成现有 `ValidationIssue / ValidationReport`
  - **现有统一验证出口不变**：外部仍从 `zservices.validation.*` 读取验证结果
  - **分阶段 rollout**：先只读验证和测试链，再扩到事实层，再扩到训练/评估 choke point，最后才考虑正式 fail-fast

---

## 1. 目标与边界

### 1.1 本次目标

参考前序阶段规划，并结合当前代码事实，完成 Pandera 接入的正式设计工作，明确：

- 现有验证主链是什么
- Pandera 最稳的插入点是什么
- 哪些 DataFrame 应该先接
- 每个阶段做什么、改哪些文件、怎么验收
- 如何避免形成第二套验证主链、第二套 latest/history/manifest 或第二套错误输出口径

### 1.2 非目标

- 不在本设计阶段直接把 Pandera 全仓铺到所有 DataFrame
- 不把 Pandera 引入为新的运行时元数据/产物体系
- 不绕过现有 `ValidationIssue / ValidationReport` 统一返回格式
- 不在没有只读观察和测试保护的情况下，直接把 Pandera 变成正式交易链的硬门禁

---

## 2. 现状调研（反脑裂）

### 2.1 现有验证体系的正式入口

当前能确认的统一验证出口链路：

1. `zservices/validation/data_validation_service_impl.py`
   - `DataValidationServiceImpl.validate_dataframe(...)`
   - 这是面向上层 orchestrator/调用方的兼容入口

2. `zservices/validation/validation_service_factory.py`
   - `create_default_service()` 当前返回 `zservices.validation.validation_service.UnifiedDataValidationService`
   - 说明从调用面看，**正式默认 unified validation service** 仍是 `zservices.validation.validation_service.UnifiedDataValidationService`

3. `share/interfaces/i_unified_data_validation_service.py`
   - 统一验证服务接口契约

### 2.2 现有实现的迁移期问题

当前仓库里与验证相关的实现至少有两层：

- `zservices/validation/validation_service.py`
- `zinfra/persistence/data_validation_framework.py`
- `zinfra/persistence/unified_data_validation_service_impl.py`

其中存在几类迁移期风险：

1. **入口与底层分离**
   - `zservices.validation.validation_service_factory.ValidationServiceFactory`
     当前实例化的是 `zservices.validation.validation_service.UnifiedDataValidationService`
   - 不是 `zinfra.persistence.unified_data_validation_service_impl.UnifiedDataValidationServiceImpl`

2. **规则注册与规则执行曾经未完全闭合，现已进入显式执行阶段**
   - `validation_service_factory.py` 会注册 `RequiredFieldsRule / DataTypeValidationRule / PriceConsistencyRule` 等
   - 当前 `zservices.validation.validation_service.UnifiedDataValidationService.validate_dataframe(...)`
     已支持在 Pandera 契约检查之后，通过 `apply_registered_rules=True` 显式执行已注册规则，并把结果统一并入 `ValidationReport`
   - 默认行为仍保持保守：未显式打开时，不额外执行已注册规则，避免误伤既有消费者

3. **底层完整实现未成为默认主链**
   - 历史上 `zinfra/persistence/unified_data_validation_service_impl.py` 曾具备缓存、基础结构检查、统一 report 生成
   - 但它未成为默认工厂返回值，且后续已按“零正式消费者历史实现”退役删除
   - 当前正式默认主链仍以 `zservices.validation.validation_service.UnifiedDataValidationService` 为准

### 2.3 结论：Pandera 不能怎么接

禁止这样做：

- 新建 `pandera_validation_service.py`，再让业务代码直接 import 它
- 在 `share/utils/*`、`zservices/*` 各处分散手写 `schema.validate(...)`
- 让 Pandera 直接抛出自己的 `SchemaError` 给上层消费者
- 新建 Pandera 专属 latest/history/manifest

人话：
Pandera 只能是"现有统一验证口径里的一层能力"，不能变成一套新系统。

---

## 3. 高价值 DataFrame 主链盘点

### 3.1 第一优先级：OHLCV 标准输入

核心文件：

- `share/utils/stock_selection_feature_builders.py`
- `share/utils/stock_selection_supervised_features.py`
- `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
- `zservices/market_env/daily_facts_runtime.py`

价值：

- OHLCV 是特征构建、市场事实生成、训练样本重建的共同上游
- 这类表最怕列缺失、日期错乱、`high/low/open/close` 逻辑错误、`volume` 异常值

优先原因：

- 上游一旦漂移，会同时污染 selector、market_env、部分 RL/评估读板

### 3.2 第一优先级：`fina_indicator PIT`

核心文件：

- `share/utils/fina_indicator_pit.py`
- `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
- `tests/unit/share/utils/test_fina_indicator_pit.py`

价值：

- 这里直接关系"是否出现未来函数"
- `ann_date <= pit_date` 是正式业务语义，不是普通格式检查

优先原因：

- 一旦 PIT 对齐被破坏，训练与评估结论可能继续产出，但语义已失真

### 3.3 第二优先级：`market_env_daily_facts`

核心文件：

- `zservices/market_env/daily_facts_runtime.py`
- `zservices/training/stock_selection_quality_regime_slice_service.py`
- `zservices/training/rl_training_runtime_market_env.py`

价值：

- 这是正式事实缓存层，被训练和解释层复用
- 最怕 `trade_date` 重复/乱序、概率字段越界、结构字段 silently 缺失

### 3.4 第二优先级：`stock_selection` 特征矩阵

核心文件：

- `share/utils/stock_selection_feature_builders.py`
- `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
- 相关测试：`tests/unit/share/utils/test_stock_selection_feature_builders.py`

价值：

- 这是 LGBM selector 的直接输入
- 比起单个函数返回 dict，更关键的是"进入训练前的 DataFrame 是否符合契约"

### 3.5 第三优先级：只读评估与切片

核心文件：

- `zservices/training/stock_selection_quality_regime_slice_service.py`
- `zservices/trading/trading_plan_offline_evaluation_service.py`
- 各类 `*_review_service.py`

价值：

- 这类链路不直接决定交易行为，适合更早接入更严格的 schema
- 可以先沉淀"只读 fail-fast / warning-only"经验

---

## 4. 正式设计：Pandera 放哪一层

### 4.1 推荐新增一层：共享 DataFrame 契约层

推荐新增目录：

- `share/validation/`

推荐初始文件：

- `share/validation/pandera_contracts.py`
- `share/validation/pandera_report_adapter.py`
- `share/validation/pandera_schema_registry.py`

职责划分：

1. `pandera_contracts.py`
   - 定义 DataFrame schema
   - 只表达契约，不负责业务流程

2. `pandera_report_adapter.py`
   - 把 Pandera 的错误转换成项目现有 `ValidationIssue / ValidationReport`

3. `pandera_schema_registry.py`
   - 维护 `data_type -> schema` / `contract_name -> schema`
   - 避免业务代码自己拼 schema

### 4.2 为什么放在 `share/validation/`

原因：

- `share` 层是项目共享契约和共享工具的正式边界之一
- Pandera schema 本质是"共享 DataFrame 契约"
- 放在 `zservices` 会让业务层反向拥有契约；放在 `zinfra` 则容易把它误读成纯底层工具而失去业务语义

### 4.3 外部输出口径不变

无论内部是否使用 Pandera：

- 对外仍输出 `ValidationIssue`
- 对外仍输出 `ValidationReport`
- `DataValidationServiceImpl` 的兼容字典输出格式保持不变

这样现有消费者不用知道 Pandera 存在。

---

## 5. 推荐接线方案

### 5.1 统一验证出口接线

推荐在 `zservices/validation/validation_service.py` 内增加 Pandera 契约执行能力：

- `validate_dataframe(...)` 在完成 `None / empty` 兜底后
- 按 `data_type` 查询 schema registry
- 若存在 schema，则执行 Pandera 校验
- 将错误汇总为 `ValidationReport`

这样做的收益：

- 不改变上层调用方式
- 不把 Pandera 散落到业务文件中
- 让现有 unified validation service 真正变得有"DataFrame 契约"能力

### 5.1A 运行形态：默认开启的可插拔外挂层

推荐运行形态不是"Pandera 变成流程本身"，而是：

- 默认开启
- 可按调用关闭
- 可按环境变量整体关闭
- 关闭后自动退回原有主链

当前阶段建议口径：

- 全局环境变量：`TRAD_PANDERA_VALIDATION_ENABLED=false`
- 单次调用显式关闭：`pandera_enabled=False`

人话：
Pandera 应该像一个挂在现有验证主链边上的 DataFrame 契约外挂层，而不是把现有流程全部重写成 Pandera-first。

### 5.1B 报到哪里、谁能看见

当前推荐口径：

- 统一验证入口直接调用时：
  - 返回值里可直接拿到 `ValidationReport`
- 只读 choke point（例如 `fina_indicator_pit`、`market_env daily facts`、`stock_selection` 特征矩阵）：
  - 会打 warning 日志
  - 日志里会带固定报告路径
  - 统一只读告警落点：`runtime_data/tmp/pandera_readonly_alerts.jsonl`

谁能看见：

- 开发 / AI：可直接读 `ValidationReport`、日志，或查看 `runtime_data/tmp/pandera_readonly_alerts.jsonl`
- 新人 / 新 AI 窗口：只要知道这个固定路径，就能回看最近只读告警，不需要先知道具体是哪一个模块报的

为什么用这个路径：

- 它是运行期临时诊断落点，不是新的正式 latest/history/manifest
- 能统一收口多个 choke point 的只读告警
- 追加写 jsonl，便于人工看，也便于 AI 抽样分析最近问题

### 5.2 只读 choke point 显式接线

对于第一批高价值但尚未统一通过 validation service 流过的业务 choke point，可增加 **共享 helper 的只读校验调用**，但必须满足：

- 调用的不是 Pandera 原生 API
- 调用的是 `share/validation/` 中统一封装后的 helper
- 返回仍是 `ValidationReport`
- 第一阶段仅用于测试链 / 诊断链 / debug 日志，不改变正式交易语义

适合的第一批位置：

- `share/utils/fina_indicator_pit.py`
- `zservices/market_env/daily_facts_runtime.py`

不建议第一批直接改的地方：

- `share/utils/stock_selection_feature_builders.py` 的正式返回语义
- `trading_plan_generation_service.py`
- RL serving / reward / observation 主链

### 5.3 发现问题后怎么处理

Pandera 的职责是：

- 尽早发现问题
- 用统一格式报出来
- 让问题更容易定位到具体 DataFrame / 字段 / 约束

Pandera **不负责自动修业务**。

发现问题后的处理通常分三类：

1. 上游数据脏值 / 缺列 / 口径漂移
   - 修数据源
   - 重新下载 / 重建 / 回滚坏产物

2. 业务契约本身变了
   - 开发修改 schema
   - 同步测试与文档契约

3. 现阶段只是只读观察，不该阻断正式链
   - 先保留 warning-only / 只读告警
   - 收集证据后再决定是否升级为 fail-fast

结论：
Pandera 是"发现器 + 统一报告层"，真正的修复动作仍然要由开发或数据维护链路完成。

补充：

- 如果是统一验证入口主动调用，调用方可以当场拿 `ValidationReport` 决定是提示、拦截还是降级
- 如果是只读 choke point 自动发现，优先去看：
  - 日志 warning
  - `runtime_data/tmp/pandera_readonly_alerts.jsonl`

---

## 6. 分阶段落地方案

### 阶段 0：反脑裂调研与接线设计

目标：

- 明确 Pandera 正式插入点
- 明确不形成第二套验证主链

交付物：

- 本文档

验收：

- 能明确回答"谁是正式入口、Pandera 放哪层、为什么不放别处"

### 阶段 1：最小 PoC

目标：

- 把 Pandera 接进项目，但不改变正式交易语义

范围：

- 依赖：`requirements.txt`
- 新增共享契约层：`share/validation/*`
- 接入统一验证入口：`zservices/validation/validation_service.py`
- 第一批 schema：
  - `stock_ohlcv`
  - `fina_indicator_pit`
- 第一批测试：
  - 新增 Pandera adapter/schema 测试
  - 扩充 `test_fina_indicator_pit.py`
  - 扩充 `test_stock_selection_feature_builders.py`

验收：

- 同一类错误会被统一转成 `ValidationReport`
- 无第二套报错格式
- 不改变正式交易行为

### 阶段 2：扩到正式高价值事实层

目标：

- 把最容易 silently 漂移的事实层纳入 schema 保护

范围：

- `market_env_daily_facts`
- `stock_selection` 特征矩阵输入

验收：

- `trade_date`、概率范围、数值域、唯一性等契约可被统一校验
- 仍不直接改交易决策语义

### 阶段 3：接入训练与评估 choke point

目标：

- Pandera 成为训练前、评估前的受控护栏

范围：

- `stock_selection_lgbm_ranker_ssot_dataset_service.py`
- `stock_selection_quality_weekly_rollup_service.py`
- `stock_selection_quality_regime_slice_service.py`
- `trading_plan_offline_evaluation_service.py`

验收：

- 研究链和评估链对脏输入更敏感
- 可配置 `warning-only / fail-fast`
- `quality_rollup / regime_slice / offline_eval` 都有统一可发现告警路径

### 阶段 4：正式化与运维化

目标：

- 收口为长期可维护能力

范围：

- 文档补齐
- 新增 schema checklist
- 约束未来新增 DataFrame 的接入方式

验收：

- Pandera 变成正式 DataFrame 契约层，而非一次性 PoC

### 6.1 当前 schema 目录与命名规则

- 共享 schema 统一放在：`share/validation/pandera_contracts.py`
- `data_type -> contract_name` 注册统一放在：`share/validation/pandera_schema_registry.py`
- 命名规则：
  - 原始事实表：优先用业务事实名，如 `stock_ohlcv`、`fina_indicator_pit`
  - 训练前特征矩阵：用 `<domain>_feature_matrix`
  - 评估聚合行表：用 `<artifact_name>_rows`
  - 评估窗口汇总表：用 `<artifact_name>_window_summaries`
- 禁止在业务文件里直接散落 `pandera` import；统一只允许通过 `share/validation/` helper 接入

### 6.2 当前建议必须 schema 化的表

- `stock_ohlcv`
- `fina_indicator_pit`
- `stock_selection_feature_matrix`
- `stock_selection_quality_weekly_rollup_rows`
- `stock_selection_quality_weekly_rollup_window_summaries`
- `stock_selection_quality_regime_slice_rows`
- `trading_plan_offline_eval_result_rows`

### 6.3 新增 DataFrame 接入 checklist

新增前先回答：

1. 这张表是不是训练前、评估前或正式高价值事实层的 choke point
2. 它有没有现成统一入口可复用，而不是再造一套验证主链
3. 它的消费者是谁，失败后谁会受影响

落地时必须做：

1. 在 `share/validation/pandera_contracts.py` 新增 schema
2. 在 `share/validation/pandera_schema_registry.py` 注册 `data_type`
3. 优先接到现有统一验证入口，或接到共享 helper 的只读 choke point
4. 第一阶段默认 `warning-only`
5. 统一把只读告警写到 `runtime_data/tmp/pandera_readonly_alerts.jsonl`
6. 在入口产物里带出固定查看路径，降低新人 / 新 AI 窗口的发现成本
7. 补对应单测
8. 用 Docker/app 跑最小验证

---

## 7. 风险与控制

### 7.1 风险：历史数据脏值太多，schema 一上就炸

控制：

- 第一阶段只在测试链和只读链观察
- 初始 schema 只覆盖最核心、最稳定约束

### 7.2 风险：Pandera 变成第三套验证主链

控制：

- 统一从 `share/validation/` 封装
- 统一转回 `ValidationIssue / ValidationReport`
- 统一从 `zservices.validation.*` 作为默认出口

### 7.3 风险：业务代码到处直接 import Pandera

控制：

- 约束只允许 `share/validation/` 持有 Pandera import
- 业务层只依赖项目自有 helper / report

### 7.4 风险：未授权地升级为正式硬门禁

控制：

- 阶段 1-2 固定只读 / warning-first
- 是否 fail-fast 必须按消费者边界逐步升级

---

## 8. 完成态定义

Pandera 完整落地后，完成态不是"项目里有几个 schema 文件"，而是：

- Pandera 成为 `trad` 现有验证体系中的共享 DataFrame 契约层
- 高价值 DataFrame 在训练、评估、只读聚合前有明确 schema
- 错误统一回到 `ValidationIssue / ValidationReport`
- 无第二套 latest/history/manifest
- 无第二套 unified validation service
- 有测试、有 Docker 验证、有分阶段 rollout 纪律

---

## 9. 下一步实施建议

推荐下一步直接进入阶段 1，按以下最小文件面展开：

- `requirements.txt`
- `share/validation/pandera_contracts.py`
- `share/validation/pandera_report_adapter.py`
- `share/validation/pandera_schema_registry.py`
- `zservices/validation/validation_service.py`
- `tests/unit/share/utils/test_fina_indicator_pit.py`
- `tests/unit/share/utils/test_stock_selection_feature_builders.py`

第一轮只实现：

- `stock_ohlcv`
- `fina_indicator_pit`

并保持：

- 只读验证优先
- 正式交易行为不变
