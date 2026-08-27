# PROJECT_CONTRACTS 阅读导引

## 文件职责

- 文件路径：`docs/architecture/PROJECT_CONTRACTS_READING_GUIDE.md`
- 文件名：`PROJECT_CONTRACTS_READING_GUIDE.md`
- 文件职责：降低 `PROJECT_CONTRACTS.md` 的单次查阅负担，说明先读哪些稳定入口、哪些内容只作历史或专题追溯。

## 结论小结

- `PROJECT_CONTRACTS.md` 仍是项目级契约入口，不在本导引中替代或重写。
- 本导引只提供阅读顺序和专题索引，不改变业务规则、字段语义、测试 marker、运行入口、数据、schema、模型产物或调度行为。
- 若本文与 `README.md`、`DESIGN.md`、`AGENTS.md`、`PROJECT_CONTRACTS.md` 冲突，以后者的正式约束和代码事实为准。

## 推荐阅读顺序

1. 先读 `README.md` 顶部当前正式入口和红线。
2. 再读 `PROJECT_CONTRACTS.md` 顶部 `0.0` 系列强约束。
3. 涉及 RL / selector / held / Team Gate / Position Sizing 时，再读对应专题文档。
4. 涉及历史来路时，才进入 `docs/archive/` 或技术债归档。

## 快速定位

### 项目级强约束

- 入口：`docs/architecture/PROJECT_CONTRACTS.md`
- 重点：正式入口优先级、历史归档文档读法、`apply_path` 分级、Money Gate 关系、`PROJECT_CONTRACTS.md` 内容边界。
- 人话：这里决定“什么能改、什么不能改、什么必须先有证据”。

### RL 主线和模型产物

- 当前主线：`docs/architecture/RL_MAINLINE_GUIDE.md`
- 训练治理：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
- Challenger / Optuna / fair confirm / promotion 调试：`docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md`
- 模型版本：`docs/architecture/MODEL_VERSION_REGISTRY.md`
- 人话：不要只看 `PROJECT_CONTRACTS.md` 里的历史段落决定训练或模型动作。

### Selector / LGBM / 因子实验

- 因子实验账本：`docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`
- 特征集成：`docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
- 人话：动态实验结果、证伪路线、paired-control 细节优先看专题账本。

### 评价、回放和只读诊断

- 入口地图：`docs/howto/evaluation_entrypoints.md`
- 交易计划运行时入口矩阵：`docs/architecture/TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md`
- Bayes 维护：`docs/howto/bayes_evidence_maintenance.md`
- 人话：执行命令、隔离目录和 replay/readout 工具地图不应塞回项目总契约。

### 数据、配置、缓存和异常处理

- 配置治理：`docs/architecture/CONFIG_GOVERNANCE.md`
- 数据治理：`docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md`
- 异常处理：`docs/architecture/EXCEPTION_HANDLING_GOVERNANCE.md`
- 人话：字段级、路径级、缓存级规则优先看专题文档。

### 技术债与结构治理

- 技术债当前入口：`docs/tech_debt_governance.md`
- Local import：`docs/tech_debt/local_import_governance.md`
- Shim / legacy：`docs/tech_debt/shim_governance.md`
- zservices：`docs/tech_debt/zservices_governance.md`
- 工具脚本瘦身：`docs/tech_debt/tool_script_thinning.md`
- 人话：结构治理记录不应继续扩写进项目总契约。

## no-write 拆分盘点（2026-06-21）

本节只记录拆分判断，不迁移 `PROJECT_CONTRACTS.md` 正文。当前多个测试直接读取 `PROJECT_CONTRACTS.md` 中的稳定 marker，因此第一阶段只能补导引和专题索引；后续若要删正文，必须先迁移测试锚点并证明专题文档已承接。

| 当前章节 | 约行数 | 建议承接入口 | 当前处理 |
| --- | ---: | --- | --- |
| `2.0 认知层只读扩展产物` | 916（第 969-1884 行） | `COGNITIVE_LAYER_ENTRY_ARCHIVE.md`、`docs/howto/evaluation_entrypoints.md` | 暂不删正文；测试仍锁认知资产、旧云端归因退役边界、Stage 3、review memory 等 marker |
| `2.1 LGBM 周度自动晋级` | 380（第 589-968 行） | `MODEL_VERSION_REGISTRY.md`、`STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`、`MODEL_FEATURE_INTEGRATION_GUIDE.md` | 已完成一批 `style_fit shadow` 摘要化；主契约保留红线和 marker，版本/训练/回退细节转由模型版本总表承接 |
| `12. Strategy monitoring facts` | 373（第 2091-2463 行） | `RL_MAINLINE_GUIDE.md`、`MODEL_VERSION_REGISTRY.md`、评估 howto | 暂不删正文；保留正式/只读边界 |
| `13. 训练/优化/回测验证` | 328（第 2464-2791 行） | `RL_TRAINING_GOVERNANCE.md`、`RL_MAINLINE_GUIDE.md` | 暂不删正文；当前因果 reward、observation 与退役 future-shaping 边界仍被测试和代码引用 |
| `0.0E1 出货风险 research-only / formal-candidate 契约边界` | 72（第 159-230 行） | `DOWNSTREAM_LIGHT_FORMAL_GOVERNANCE.md`、`evaluation_entrypoints.md` | 已完成主契约摘要化；主文件保留稳定 marker、正式红线和入口摘要，`S轨` 已退役归档 |
| `2. 日常闭环的信号/计划统一入口` | 当前无同名稳定章节 | `evaluation_entrypoints.md`、`repo_entrypoints.md`、`TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md` | 保留专题入口；后续迁移或新增同名锚点前，必须先更新本导引和文档治理测试 |
| `0.0F1 INDEX_MINUTE_30M 退役契约` | 8（第 231-238 行） | `DATA_STORAGE_AND_METADATA_GOVERNANCE.md` | 已完成摘要化；主契约只保留退役 marker、专题链接和禁止恢复红线 |
| `2.2 团队席位资金分配` | 生产固定等权契约 | `TEAM_DECISION_FUSION_GUIDE.md`、`evaluation_entrypoints.md` | 保留固定四席等权、研究隔离与未来变更验证边界；不存在动态权重 SSOT 或 carry-forward 状态机 |

## 拆分优先级

1. 先拆“动态流水和一次性实验说明”：只迁到专题文档或账本，主文件保留一句稳定规则和链接。
2. 再拆“已有专题承接且测试不锁全文的段落”：例如数据退役、出货风险 readout、工具命令说明。
3. 暂缓拆“测试强锁或正式行为敏感的段落”：认知层、RL 主线、训练/优化、Team Gate、Position Sizing、TradingPolicy。

## 删除正文前置条件

- `rg` 确认 README、tests、docs、代码注释没有依赖被删 marker。
- 替代专题文档已存在，并保留相同业务语义。
- 若测试确实需要稳定 marker，应迁到专题文档或改成“主文件链接 + 专题 marker”双层检查。
- Docker/app 目标 pytest 与 `git diff --check` 通过。
- 不改变任何业务代码、运行配置、schema、模型产物、latest/history/manifest 或正式调度入口。

## 不建议继续放进 PROJECT_CONTRACTS 的内容

- 单次运行结果、窗口数、样本数、收益/回撤/交易次数。
- 临时命令和一次性验证输出。
- 已有专题文档承接的长流程说明。
- 已退役历史入口的完整来龙去脉。
- 技术债批次流水。

## 允许留在 PROJECT_CONTRACTS 的内容

- 稳定边界和禁止事项。
- 正式字段语义。
- 正式消费者边界。
- latest/history/manifest 或正式读板入口。
- 失败回退和不得静默降级规则。
- 需要由契约测试保护的关键 marker。

## 业务不受影响边界

- 本导引是 docs-only 索引，不参与运行。
- 不改变任何 Python import、CLI 参数、配置、数据路径、schema、latest/history/manifest、模型产物、资金、订单、仓位或调度入口。
- 后续若要压缩 `PROJECT_CONTRACTS.md` 正文，必须先确认测试 marker、文档引用和替代专题入口，且只删除重复流水，不删除稳定契约。
