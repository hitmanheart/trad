<!--
文件路径：docs/architecture/STOCK_SELECTION_QUALITY_ICIR_ARCHIVE.md
文件名：STOCK_SELECTION_QUALITY_ICIR_ARCHIVE.md
文件职责：
- 归档 `fix-ICIR-gpt.md` 的阶段结论、正式落地范围、固定入口与后续增强边界；
- 供后续新人或 AI 追溯 IC/IR 为什么这样接入，而不是继续把它当根目录施工单。
-->

# 选股质量 ICIR 收口归档

- 生成时间：`2026-04-05`
- 归档时间：`2026-04-05`
- 当前状态：`已归档；Phase 1~7 当前推荐项已实施完成；factor_governance_readonly 已收口；AUC / 单因子 / 冗余治理仍保留为后续阶段`
- 最高约束：
  - `DESIGN.md > 用户指令 > AGENTS.md > 历史 fix 文档`
- 本文边界：
  - 既记录设计，也记录本轮正式落地状态与验收口径。
  - 不直接改变生产交易语义。
  - 本文不再作为根目录活跃施工文档。

- 当前活跃入口
  - `README.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `tools/readme-tools.md`
  - `zui/pages/stock_selection_quality_page.py`

## 0. 结论小结

- 我们想做什么（目标）
  - 把 `IC/IR` 做成项目正式、可回放、可被训练和复盘引用的“上游选股质量证据层”。
  - 它要回答的不是“最后赚没赚钱”，而是“这轮选股排序到底有没有真实信息含量”。

- 为什么要做（贴近炒股赚钱）
  - 现在正式主链已经能回答最终收益、回撤、换手、胜率，但还不能稳定回答“候选池本身是不是越来越会选”。
  - 如果不补这层，后面继续加因子、调标签、调 `RL`，很容易出现“训练做了很多，收益却没稳定变好”，浪费时间也拖慢赚钱能力进化。

- 做完如何判断有没有用（验收）
  - 正式主链仍固定看：`plan export -> offline_eval -> promotion_evidence / phase25`。
  - 新能力必须稳定产出：
    - `Rank IC / IR`
    - `decile spread`
    - `TopK avg return / q10 return / positive_rate / max_loss`
    - `feature_group_ic`
    - `ic_decay_summary`
  - 这些结果必须能：
    - 落盘为 `runtime_data/stock_selection_quality_last.json + history`
    - 被 `LGBM manifest / RL manifest` 轻量引用
    - 被 `evaluation_asset_manifest / context_hub / UI` 找到

## 1. Step 1：需求理解

- 业务目标
  - 不是再造一个“研究报告页面”。
  - 而是新增一套正式能力，帮助项目更科学地决定：
    - 哪些特征族值得继续保留；
    - 哪些标签/持有期更贴近当前市场；
    - `RL` 表现差时，问题到底在上游候选池还是下游执行决策。

- 影响模块
  - 训练主链：
    - `zservices/training/lgbm_training_runtime.py`
    - `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
    - `zservices/training/rl_training_runtime.py`
  - 正式索引与入口：
    - `README.md`
    - `docs/howto/evaluation_entrypoints.md`
    - `tools/readme-tools.md`
    - `zservices/preflight/evaluation_asset_manifest_service.py`
    - `zservices/preflight/context_hub_manifest_service.py`
  - UI：
    - 现有系统工具页体系：`zui/pages/system_introspection_page.py`
    - 新增或扩展的工具目录页
    - 新增 `ICIR` 结果页
  - 云 AI 相关：
    - `tools/diagnostics/build_cloud_review_payload.py`
    - `zservices/review/cloud_review_*`

- 输入输出
  - 输入：
    - 共享扫描重建的历史截面 `X / y / symbols`
    - `model.predict(X)` 的真实打分
    - 当前正式特征注册表和版本锚点
  - 输出：
    - `runtime_data/stock_selection_quality_last.json`
    - `runtime_data/stock_selection_quality_history/*.json`
    - `LGBM manifest.metadata.ic_ir_summary`
    - `RL manifest.metadata.upstream_candidate_quality_summary`

- 与长期演化的关系
  - 本能力不替代真钱验收链。
  - 本能力本期主要用于：
    - 因子/特征取舍
    - `LGBM` 排序解释
    - `RL` 失效归因
  - 本能力未来才允许扩展到：
    - 特征准入门禁
    - 更长期稳定性证据
    - 云 AI 更高质量复盘输入

## 2. Step 2：方案对比

- 推荐方案（最省心）：`方案 A：训练域内新增 selector-quality 证据层`
  - 核心做法：
    - 新能力放在 `zservices/training`
    - 复用 `stock_selection_lgbm_ranker_ssot_dataset_service.py` 的共享扫描数据口径
    - 先写 `stock_selection_quality_last.json + history`
    - 再让 `LGBM/RL manifest` 只读引用
  - 直接收益：
    - 最符合当前代码现状
    - 最不容易脑裂
    - 不碰真钱验收核心逻辑
  - 代价：
    - 本期先不做 `AUC / 单因子逐个 IC / 市场切片 / 冗余聚类`
  - 当前正式 horizon 已扩到 `5d / 10d / 20d / 60d`

- 备选方案（更强但更复杂）：`方案 B：新建独立 stock_selection 业务域`
  - 核心做法：
    - 把选股训练、选股解释、候选质量、读板统一拆成新目录
  - 优点：
    - 长期语义更完整
  - 缺点：
    - 当前任务会从“新增证据能力”升级成“跨层结构调整”
    - 风险更大、影响更广、验证更慢
    - 不符合当前 `DESIGN.md` 的“优先最小可验证闭环”

- 当前结论
  - 支持 `方案 A`
  - 不支持现在直接推进 `方案 B`

## 3. Step 3：关键确认点

- 本轮确认口径
  - `IC/IR` 不替代 `offline_eval`
  - `IC/IR` 不进入 `PerformanceMetrics`
  - `IC/IR` 本期不直接改 `RL reward / trading policy / position sizing`
  - `IC/IR` 当前正式 horizon 为 `5d / 10d / 20d / 60d`
  - `12d` 当前不推荐进入正式口径
  - `regime 切片 / AUC / redundancy cluster` 一律放后续阶段

- 本期业务裁决方式
  - 先做“证据层”
  - 不做“自动晋升 / 自动停用 / 自动改行为”
  - 当前主要用途是：
    - 你和 AI 后续讨论开发时有正式依据
    - 不是让系统自己偷偷改主链

## 4. Step 4：反脑裂调研

- 使用的检索关键词（不超过 10 个）
  - `ICIR`
  - `rank_ic`
  - `future_return_diagnostics`
  - `iter_ssot_cross_section_ranker_groups`
  - `stock_selection_history`
  - `offline_eval`
  - `promotion_evidence`
  - `manifest`
  - `training_run`
  - `feature_supply_registry`

- 关键命中摘要（不超过 10 条）
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
    - 正式赚钱验收固定只认：`formal training -> plan export -> offline_eval -> promotion_evidence / phase25`
  - `zservices/training/lgbm_training_runtime.py`
    - 已有 `ranking_metrics` 和 `future_return_diagnostics`，但缺正式 `Rank IC / IR / decile / TopK tail risk`
  - `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
    - 已能按交易日重建真实截面，并稳定提供 `future_returns(5/10/20/60)`
  - `strategies/stock_selector_lgbm_ranker.py`
    - 负责真实排序打分，v5 特征明确覆盖技术面、基本面、板块资金流、股票行为、市场环境
  - `zservices/trading/candidate_generation_service.py`
    - 候选池按 `trader` 分开，质量评估也必须按 `trader` 分开
  - `share/contracts/model_version_contracts.py`
    - 模型版本锚点已是正式 SSOT，新增能力必须同步
  - `share/contracts/stock_selection_feature_supply_registry.py`
    - 已存在正式特征供给注册表，后续 `feature_group_ic` 应优先复用它，而不是另建第二份分组表
  - `README.md`
    - 已固定 `*_last.json + *_history/ + manifest + evaluation_asset_manifest + context_hub` 为正式资产风格
  - `docs/howto/evaluation_entrypoints.md`
    - 已明确“正式赚钱结论”“训练解释资产”“认知层复盘资产”是三层不同职责
  - 全仓搜索结果
    - 当前项目几乎没有正式 `Rank IC / feature_group_ic / decile spread / ic_decay_summary` 能力，缺口真实存在

- 复用 / 替换 / 扩展结论
  - 复用：
    - `dataset service`
    - `feature supply registry`
    - `*_last.json + *_history/ + manifest`
    - `evaluation_asset_manifest`
    - `context_hub`
  - 扩展：
    - `LGBM manifest`
    - `RL manifest`
    - `evaluation_entrypoints / tools/readme-tools / README`
    - `cloud_review_payload`
    - `UI 页面`
  - 不替换：
    - `UnifiedTrainingEvaluator`
    - `offline_eval`
    - `promotion_evidence`
    - `review_case_pack -> review_memory -> strategy_quality`
    - `PerformanceMetrics`

## 5. 当前主链与问题判断

- 当前正式主链
  - `LGBM`：
    - `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
    - `zservices/training/lgbm_training_runtime.py`
  - `RL`：
    - `tools/run_rl_training_from_schedule.py`
    - `zservices/training/rl_training_runtime.py`
  - 计划导出：
    - `tools/run_trader_plan_export_once.py`
  - 正式赚钱验收：
    - `tools/run_weekend_offline_eval_once.py`
    - `zservices/trading/trading_plan_offline_evaluation_service.py`
    - `zservices/trading/promotion_evidence_service.py`

- 真实业务链路（人话）
  - `LGBM` 先决定“哪些股票更值得关注”
  - `RL` 再决定“何时买、何时减、何时退”
  - 最后回到 `offline_eval` 看扣费后收益、回撤、换手、胜率

- 这次问题是否存在
  - 存在
  - 而且属于主链里的关键解释缺口，不是边角问题

- 这次判断是否准确
  - 准确的部分：
    - 当前项目确实缺正式 `Rank IC / IR / decile / TopK tail risk / feature_group_ic`
    - 当前 `information_ratio` 是策略绩效语义，不是这次要的选股质量语义
  - 需要修正的地方：
    - 当前正式 horizon 已扩到 `5d / 10d / 20d / 60d`
    - 当前最合适的落点是 `zservices/training`

- 这次发现是否完整
  - 还差以下必须补充的点：
    - 新资产如何进 `evaluation_asset_manifest / context_hub`
    - 新工具如何进 `tools/readme-tools.md`
    - 新结果如何进 UI
    - 新结果如何进云 AI 只读输入
    - 测试脚本与安全清理怎么做

## 6. 当前错误、漏洞与高价值修订

- 已修正的明确错误
  - 文件名、文档头部、标题已统一为 `fix-ICIR-gpt.md`
  - 当前正式 horizon 已统一为 `5d / 10d / 20d / 60d`

- 需要明确防住的漏洞
  - 漏洞 1：新长出第二套特征分组表
    - 修订：`feature_group_ic` 必须优先复用 `stock_selection_feature_supply_registry.py`
  - 漏洞 2：新资产没人知道入口
    - 修订：必须进 `evaluation_asset_manifest / context_hub / tools/readme-tools / README`
  - 漏洞 3：结果只做一次性研究，不做周期沉淀
    - 修订：必须支持“周度自动 + 手工补跑”
  - 漏洞 4：解释资产反向污染正式长期记忆
    - 修订：`ICIR` 不得直接作为 `review_memory / strategy_quality` 的正式上游

- 高必要优化项
  - `ICIR` 允许复用于 research-only 因子初筛，但必须显式写清“不替代 offline_eval / RL”
  - 任何候选字段初筛，都建议同时看：
    - 数据覆盖率
    - `Rank IC / IR`
    - `decile spread`
    - `TopK q10 / max_loss`（人话：看最差那批别太伤）
    - 冗余相关性

## 6.5 research-only 因子初筛边界（新增补记）

- 当前已扩展的复用方式
  - `ICIR` 统计方法现在允许用于 `research-only` 初筛；
  - 典型场景：板块资金流候选字段研究。

- 设计边界
  - 允许复用：
    - `Rank IC / IR`
    - `decile spread`
    - `TopK avg/q10/max_loss`
    - 冗余度
  - 不允许误用：
    - 不得把初筛结果直接写成“正式晋级”
    - 不得跳过 `offline_eval / RL` 最终赚钱验收

- 当前对应入口
  - 研究工具：`tools/build_sector_moneyflow_feature_research.py`
  - 研究产物：
    - `runtime_data/sector_moneyflow_feature_research_last.json`
    - `runtime_data/sector_moneyflow_feature_research_history/`

- 为什么这样设计
  - 我们想做什么（目标）
    - 先把“明显空壳 / 明显重复 / 明显无信号”的字段尽早筛掉。
  - 为什么要做（贴近炒股赚钱）
    - 这样能减少无效训练和无效回测，把算力优先留给更可能提升收益质量的字段。
  - 做完如何判断有没有用（验收）
    - 新字段至少要在研究产物里看到“数据可用 + 有一定排序信息 + 没有严重尾部风险 + 不是老字段翻版”，才值得继续推进。
  - 优化 1：接入统一索引
    - 把 `ICIR` 资产纳入 `evaluation_asset_manifest`
  - 优化 2：接入 `context_hub`
    - 让新人和云 AI 能通过统一目录发现它
  - 优化 3：UI 正式可见
    - 至少提供“结果页 + 工具页入口”
  - 优化 4：自动执行节奏明确
    - 周度自动生成，辅以手工工具补跑
  - 优化 5：云 AI 只读输入增强
    - 后续云 AI 复盘可带上这层证据，但不允许反向裁决

## 7. Step 5：契约优先（Contract First）

- 推荐新增契约文件
  - `share/contracts/stock_selection_quality_contracts.py`

- 推荐最小稳定结构
  - `StockSelectionQualitySnapshot`
  - `TraderQualitySnapshot`
  - `HorizonICSummary`
  - `DecileSpreadSummary`
  - `TopKQualitySummary`
  - `FeatureGroupICSummary`
  - `CandidatePoolStats`

- 顶层落盘最小字段
  - `schema_version`
  - `quality_run_id`
  - `generated_at`
  - `as_of_date`
  - `window_start`
  - `window_end`
  - `design_version`
  - `feature_set_version`
  - `label_family_version`
  - `training_profile_id`
  - `canonical_horizons_days`
  - `execution_mode`
  - `source`
  - `by_trader`
  - `metadata`

- `metadata` 最小字段
  - `source = ssot_cross_section_ranker_groups`
  - `feature_group_mapping_source`
  - `quality_window_sample_days`
  - `version_change_dates`
  - `excluded_reasons_summary`
  - `asset_registration_status`
  - `ui_ready`
  - `notes`

- manifest 最小新增字段
  - `LGBM manifest.metadata.ic_ir_summary`
    - 只写轻量摘要，不写整份长表
  - `RL manifest.metadata.upstream_candidate_quality_summary`
    - 只写摘要和源路径，不重复计算

- 明确不新增
  - 不新增 `PerformanceMetrics`
  - 不新增第二套 compare 总分
  - 不新增自动交易放行分

## 8. Step 6：集成设计

- 当前结构 -> 目标结构
  - 当前结构：
    - 已有训练评估摘要
    - 已有真钱验收主链
    - 缺“选股排序质量”的正式资产层
  - 目标结构：
    - 在训练域新增 `selector-quality evidence`
    - 输出独立 SSOT
    - 由 `manifest + asset manifest + context_hub + UI + cloud payload` 消费
    - 不改变正式交易消费者

- 推荐新增文件
  - `share/contracts/stock_selection_quality_contracts.py`
  - `zservices/training/stock_selection_quality_service.py`
  - `tools/build_stock_selection_quality_snapshot.py`
  - `tests/unit/share/contracts/test_stock_selection_quality_contracts.py`
  - `tests/unit/zservices/training/test_stock_selection_quality_service.py`
  - `tests/unit/zui/test_icir_tools_and_quality_pages.py`

- 推荐轻量修改文件
  - `share/contracts/model_version_contracts.py`
  - `zservices/training/lgbm_training_runtime.py`
  - `zservices/training/rl_training_runtime.py`
  - `README.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `tools/readme-tools.md`
  - `zservices/preflight/evaluation_asset_manifest_service.py`
  - `zservices/preflight/context_hub_manifest_service.py`
  - `tools/diagnostics/build_cloud_review_payload.py`
  - `zui` 中的工具页与结果页

- 本期不建议改动
  - `share/contracts/unified_evaluator_schema.py`
  - `strategies/ai_traders/unified_training_evaluator.py`
  - `zservices/trading/trading_plan_offline_evaluation_service.py`
  - `zservices/trading/promotion_evidence_service.py`
  - `review_case_pack / review_memory / strategy_quality` 主链

- DI 与交互中心评估
  - 当前是否需要统一交互中心
    - 结论：本期 **不建议** 新做重型“统一交互中心”
  - 原因（人话）
    - 如果现在为了这一个能力去做一套新中心，改动面太大，容易把现有主链搞乱
    - 当前项目已经有两个轻量中心：
      - `evaluation_asset_manifest`（评价/解释资产地图）
      - `context_hub`（跨主题资料总目录）
    - 这两个已经足够承担“统一发现入口”的职责
  - 推荐做法
    - 本期继续走“按需交互 + 统一索引中心”
    - 也就是：
      - 业务模块按需读取 `stock_selection_quality_last.json`
      - 新人、AI、云 AI 通过 `evaluation_asset_manifest / context_hub` 找入口
  - 后续若要演进
    - Phase 2 才评估是否做更统一的“解释资产读取服务”
    - 但仍不建议做“大一统调度和消费中心”

- `feature_group_ic` 的防脑裂设计
  - 第一优先：
    - 复用 `share/contracts/stock_selection_feature_supply_registry.py`
  - 推荐分组规则：
    - `stock_daily_state / on_the_fly` -> `technical`
    - `fundamental_snapshot / fina_indicator_pit` -> `fundamental`
    - `sector_feature_provider / sector_summary_frame` -> `sector_flow`
    - `stock_behavior_daily_frame` -> `stock_behavior`
    - `market_env_daily_facts` -> `market_env`
  - 只有注册表无法覆盖时，才允许补最小映射层

## 9. 和其他业务系统的关系

### 9.1 和统一评估系统的关系

- 定位
  - `ICIR` 不是新的统一评估器
  - 它是统一评估体系旁边的一层“上游选股质量解释资产”

- 人话关系
  - `UnifiedTrainingEvaluator` 回答“评估入口怎么统一、结果结构长什么样”
  - `ICIR` 回答“上游打分排序到底稳不稳、灵不灵”

- 本期数据交互
  - 需要：
    - `ICIR -> manifest`
    - `ICIR -> evaluation_asset_manifest`
    - `ICIR -> context_hub`
  - 不需要：
    - 改 `EvaluationRequest / EvaluationResult`
    - 改 `PerformanceMetrics`
    - 强耦合进 `UnifiedTrainingEvaluator`

### 9.2 和“日积月累系统”的关系

- 定位
  - `ICIR` 属于“长期证据资产”
  - 但不是 `review_case_pack -> review_memory -> strategy_quality` 主链的直接上游

- 人话关系
  - `ICIR` 更像“选股层体检报告”
  - `review_memory` 更像“长期复盘提醒”

- 本期数据交互
  - 推荐：
    - `review_case_pack / cloud_review_payload` 以后可只读引用 `ICIR` 摘要或路径
  - 不推荐：
    - 让 `ICIR` 直接写 `review_memory / strategy_quality`

### 9.3 和云 AI 沟通业务的关系

- 定位
  - `ICIR` 很适合成为云 AI 的额外只读输入

- 本期数据交互
  - 推荐：
    - `build_cloud_review_payload.py` 后续纳入 `stock_selection_quality_last.json`
    - 云 AI 只读分析，不反向裁决
  - 不推荐：
    - 让云 AI 决定 `ICIR` 阈值
    - 让云 AI 自动晋升或停用特征

- 人话收益
  - 以后云 AI 复盘时，不只能看“这周为什么没赚钱”
  - 还能看“是不是上游候选池最近排序质量在变差”

## 10. 实施后新增能力（给非程序背景用户看）

- 新能力 1：上游候选池体检
  - 你能按 `stable / trend / opportunistic / explorer` 分开看候选池质量
  - 直接收益：更快知道“是哪一路 trader 的选股在变差”

- 新能力 2：排序能力解释
  - 你能直接看高分股票未来是不是更容易涨
  - 直接收益：更快判断当前 `LGBM` 排序有没有真用

- 新能力 3：时间结构判断
  - 你能看最近是短期信号更灵，还是中期信号更灵
  - 直接收益：后续调标签和持有期更有依据

- 新能力 4：特征族贡献观察
  - 你能看技术面、基本面、板块资金流、股票行为、市场环境这几类信息最近谁更有用
  - 直接收益：更科学地做特征保留和扩展

- 新能力 5：RL 根因定位
  - 当 `RL` 表现不好时，你能更快判断：
    - 是候选池没 alpha
    - 还是决策没学好
    - 还是两边都出问题

## 11. 自动执行、人工执行与展示口径

- 本期执行口径
  - 正式主口径：`周度自动执行`
  - 辅助口径：`人工手工执行`

- 为什么这么定
  - 选股模型本来就是周度训练节奏
  - 每天跑会：
    - 噪音更大
    - 波动更难解释
    - I/O 更重

- 周度自动执行建议
  - 触发时机：
    - 每次正式 `LGBM` 周训成功后
  - 默认行为：
    - 生成或刷新 `stock_selection_quality_last.json`
    - 写历史快照
    - 更新 `manifest` 摘要
    - 刷新 `evaluation_asset_manifest / context_hub`

- 人工手工执行建议
  - 用途：
    - 补历史
    - 回放
    - 专项因子研究
    - 调标签后即时验证
  - 工具：
    - `tools/build_stock_selection_quality_snapshot.py`

- 本期业务裁决
  - 先只作为证据层
  - 不自动晋升
  - 不自动停用
  - 不自动改参数

- UI 展示口径
  - 必须展示
  - 且至少展示：
    - 每个 trader 的 `Rank IC mean / IR`
    - `decile spread`
    - `TopK avg_return / q10_return / max_loss`
    - `ic_decay_summary`
    - `feature_group_ic`
    - `最新生成时间 / 对应模型版本 / 数据窗口`

## 12. UI 设计

### 12.1 工具总览页

- 结论
  - 建议做
  - 但更准确的说法不是“从零新做”，而是：
    - 基于当前已有的“系统工具页体系”扩展出一页专门的“工具总览页”

- 现状判断
  - 当前项目已有：
    - `zui/pages/system_introspection_page.py`
    - `zui/services/system_tools_data_service.py`
  - 它更偏：
    - 运行时环境
    - 服务状态
    - 配置与目录巡检
  - 它还不是“工具目录页”

- 推荐页面
  - 新页面名：
    - `项目工具目录`
    - 或 `工具总览`
  - 页面职责：
    - 只读展示 `tools/readme-tools.md` 的结构化信息
    - 帮你在 Web 直接看“有哪些正式工具、怎么跑、产物在哪”

- 页面展示字段
  - 工具名称
  - 工具类型：
    - 正式 / 诊断 / 运维 / 研究
  - 用途
  - 推荐容器
  - 推荐命令
  - 产物路径
  - 参考文档

- `ICIR` 是否要纳入这个页面
  - 必须纳入
  - 至少包括：
    - `tools/build_stock_selection_quality_snapshot.py`
    - 对应产物 `runtime_data/stock_selection_quality_last.json`
    - 对应结果页入口

### 12.2 ICIR 结果页

- 结论
  - 建议新增单独页面
  - 不建议把结果硬塞进“系统内省页”

- 原因（人话）
  - “系统内省页”看的是系统状态
  - `ICIR` 结果页看的是业务证据
  - 两种信息混在一起会降低可读性

- 页面名建议
  - `选股质量(ICIR)`
  - 或 `ICIR 质量看板`

- 页面主要内容
  - 顶部摘要卡：
    - 最新生成时间
    - 数据窗口
    - 关联模型版本
    - 执行模式（自动/手工）
  - trader 分栏：
    - `stable / trend / opportunistic / explorer`
  - 每栏展示：
    - `Rank IC mean / IR`
    - `positive_rate`
    - `decile spread`
    - `TopK avg_return / q10_return / max_loss`
    - `ic_decay_summary`
    - `feature_group_ic`
  - 底部展示：
    - 源文件路径
    - 对应 manifest 路径
    - 最近历史快照入口
  - 当前已补的易懂摘要：
    - `因子治理只读` 区域已增加“人话速览”
    - 直接告诉用户：哪些组值得继续观察、哪些组更像先补数据、哪些组值得优先排查

## 13. 核心算法设计

- 本期正式 horizon
  - `5d / 10d / 20d / 60d`

- `Rank IC`
  - 同一 `as_of_date`
  - 同一 `trader`
  - 同一真实候选截面
  - 使用 `Spearman(score, future_return_h)`
  - 最小样本量建议：`>= 20`

- `IC IR`
  - `mean(IC) / std(IC)`

- `decile spread`
  - 十分位平均收益差
  - 同时输出单调性

- `TopK quality`
  - 默认先做 `Top10`
  - 输出：
    - `avg_return`
    - `positive_rate`
    - `q10_return`
    - `max_loss`

- `ic_decay_summary`
  - 本期仅做轻量分类：
    - `short_term_dominant`
    - `mid_term_dominant`
    - `flat`
    - `no_signal`

- `feature_group_ic`
  - 组内先标准化/秩变换
  - 再聚合成组信号
  - 再与未来收益做 `Spearman`

- 与现有 `future_return_diagnostics` 的关系
  - `future_return_diagnostics`
    - 更像“选前 20% 后未来平均收益有没有高于等权”
  - `ICIR`
    - 更像“整个排序能力稳不稳”
  - 结论：
    - 二者互补
    - 不互相替代

## 14. 测试策略与测试脚本修订

- 测试原则
  - 一律按 Docker 正式口径验证
  - 先测最小新增能力
  - 再测接入点
  - 最后测 UI 和索引

- 新增测试
  - 契约测试
    - `tests/unit/share/contracts/test_stock_selection_quality_contracts.py`
  - 算法单测
    - `tests/unit/zservices/training/test_stock_selection_quality_service.py`
  - 共享扫描联测
    - `tests/integration/zservices/training/test_stock_selection_quality_integration.py`

- 需要修订的现有测试脚本
  - `evaluation_asset_manifest` 相关测试
    - 要确认新资产能被索引到
  - `context_hub` 相关测试
    - 要确认新资产能被索引到对应主题
  - `LGBM manifest` 相关测试
    - 要确认新增 `ic_ir_summary` 不破坏旧结构
  - `RL manifest` 相关测试
    - 要确认新增 `upstream_candidate_quality_summary` 不破坏旧结构
  - UI 页面测试
    - 工具总览页
    - `ICIR` 结果页

- 建议新增的回归防护
  - 如果以后有人删除 `stock_selection_quality_last.json` 的生成逻辑
    - 测试必须能直接报错
  - 如果以后有人把 `feature_group_ic` 改成第二套手写分组
    - 测试必须能拦住
  - 如果以后有人把 `ICIR` 结果偷偷塞进 `PerformanceMetrics`
    - 测试必须能拦住

- 推荐容器内验证命令
  - 轻量测试：
    - `docker compose exec -T app sh -lc "<pytest 命令>"`
  - 长跑 / 补历史 / 重 I/O：
    - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_snapshot.py <args>"`

## 15. 废弃脚本或代码的安全删除策略

- 本期结论
  - 本期不建议为了整洁而先删现有正式代码
  - 先新增能力并接好测试
  - 再判断是否有重复脚本或重复页面需要删除

- 必须写进实施方案的清理工作项
  - 工作项 1：排查是否出现临时研究脚本
    - 如：`tmp_icir_*.py`、一次性 notebook、重复对照脚本
  - 工作项 2：排查是否出现重复 UI 页面
    - 防止同一结果有两套入口
  - 工作项 3：排查是否出现重复资产索引
    - 防止同时登记到两个不同 topic 却语义不一致

- 安全删除前置条件
  - 已完成全局检索确认无正式引用
  - 已有替代正式入口
  - 已补测试，证明删除后主链不受影响
  - 已在本文或后续实施文档里记录：
    - 删了什么
    - 为什么删
    - 如何验收

- 本期明确不删
  - `UnifiedTrainingEvaluator`
  - `offline_eval / promotion_evidence`
  - `review_case_pack / review_memory / strategy_quality`
  - 任何当前正式训练入口

## 16. 工作阶段与工作项（含状态）

### 阶段 0：设计调研与收口

| 工作项 | 状态 | 说明 |
|---|---|---|
| 预读 `123ICIR-0/1/2/3/4.md` | 已完成 | 已提炼用户真实业务目标 |
| 核对 RL/ML 正式主链 | 已完成 | 已确认正式赚钱主链边界 |
| 对比 `fix-CIIR-claude.md` | 已完成 | 已吸收可用设计并修正不贴现状部分 |
| 形成 `fix-ICIR-gpt.md` | 已完成 | 本文即正式底稿 |

### 阶段 1：契约与版本锚点

| 工作项 | 状态 | 说明 |
|---|---|---|
| 新增 `stock_selection_quality_contracts.py` | 已完成 | 已建立正式数据契约 |
| 新增 `STOCK_SELECTION_QUALITY_SCHEMA_VERSION` | 已完成 | 已同步版本 SSOT |
| 契约测试 | 已完成 | 已锁住 schema 兼容性 |

### 阶段 2：核心质量服务

| 工作项 | 状态 | 说明 |
|---|---|---|
| 新增 `stock_selection_quality_service.py` | 已完成 | 已实现核心计算、落盘与摘要读取 |
| 实现 `5d/10d/20d` Rank IC/IR | 已完成 | 已基于共享扫描截面稳定输出 |
| 扩展 `60d` Rank IC/IR | 已完成 | 已纳入正式 ICIR 输出口径 |
| 实现 `decile spread / TopK quality` | 已完成 | 已形成核心读数 |
| 实现 `feature_group_ic` | 已完成 | 已复用特征注册表 |
| 实现 `ic_decay_summary` | 已完成 | 已提供轻量时间结构判定 |
| 核心算法单测 | 已完成 | 已补核心服务单测防回归 |

### 阶段 3：训练主链接入

| 工作项 | 状态 | 说明 |
|---|---|---|
| `LGBM manifest` 接入摘要 | 已完成 | 已写入 `ic_ir_summary` 与路径指针 |
| `RL manifest` 接入摘要 | 已完成 | 已写入 `upstream_candidate_quality_summary` |
| manifest 兼容测试 | 已完成 | 已验证旧结构不受影响 |

### 阶段 4：索引、云 AI 与自动执行

| 工作项 | 状态 | 说明 |
|---|---|---|
| 新增 `tools/build_stock_selection_quality_snapshot.py` | 已完成 | 已提供手工补跑入口，支持 `candidate_history_live / training_manifest / history-only` |
| 周度自动生成接入 | 已完成 | `LGBM` 训练成功后自动刷新质量快照；训练域深度解释保留手工补跑口径 |
| 更新 `evaluation_asset_manifest` | 已完成 | 新资产已进入统一评价索引 |
| 更新 `context_hub` | 已完成 | 新资产已进入统一资料总目录 |
| 更新 `cloud_review_payload` | 已完成 | 云 AI 只读输入已带上 `stock_selection_quality` |
| 更新 `README / evaluation_entrypoints / readme-tools` | 已完成 | 新入口已可发现 |

### 阶段 5：UI

| 工作项 | 状态 | 说明 |
|---|---|---|
| 新增“工具总览页” | 已完成 | 已展示 `tools/readme-tools.md` |
| 新增“ICIR 结果页” | 已完成 | 已展示 `stock_selection_quality_last.json` |
| UI 页面测试 | 已完成 | 已补页面与路径回归测试 |

### 阶段 6：测试与清理

| 工作项 | 状态 | 说明 |
|---|---|---|
| 修订索引测试 | 已完成 | 已覆盖 `evaluation_asset_manifest / context_hub / cloud_review_payload` |
| 修订 manifest 测试 | 已完成 | 已覆盖 `LGBM / RL` |
| 修订 UI 测试 | 已完成 | 已覆盖工具页 + 结果页 |
| 清理临时脚本排查 | 已完成 | 已核对未发现新的重复正式脚本或重复 UI 入口 |
| 安全删除候选清单 | 已完成 | 本轮未新增必须删除项；现有独立删除事项不纳入 ICIR 完成门槛 |

### 阶段 7：第二批增强（已完成前两步，其余仍为后续阶段）

| 工作项 | 状态 | 说明 |
|---|---|---|
| `60d` 扩展 | 已完成 | 已进入正式 ICIR 主链 |
| 周度 `rollup` 汇总 | 已完成 | 已提供 `real_weekly + replay_weekly` 分开展示与 `4/12/24` 周窗口汇总 |
| `promotion_evidence` 只读引用 | 已完成 | 已在 `promotion_evidence_last.json` 挂接 ICIR 只读摘要与路径，不重算正式赚钱指标 |
| `regime` 切片 | 已完成 | 已复用 `market_env_daily_facts` 生成独立 `regime_slice` SSOT，并进入 UI / 索引 / 云评审 |
| `factor_governance_readonly` | 已完成 | 已生成特征组治理只读资产，并接入 UI / 索引 / 云评审 / 训练后刷新 |
| 单因子 / 冗余治理 | 后续阶段 | 更后面的研究层 |
| `AUC` 辅助诊断 | 后续阶段 | 仅辅助，不升主 KPI |

## 17. Step 7：验证与停止条件

- 单元测试清单
  - `Rank IC`
  - `IC IR`
  - `decile spread`
  - `TopK quality`
  - `feature_group_ic`
  - 契约序列化 / 反序列化

- 关键路径测试
  - `scheduler_iofast` 容器内手工跑一次质量工具
  - `LGBM` 训练后 manifest 能追加 `ic_ir_summary`
  - `RL` 训练后 manifest 能追加 `upstream_candidate_quality_summary`
  - `evaluation_asset_manifest / context_hub / UI` 能发现新资产
  - `cloud_review_payload` 能带上新证据

- 停止条件
  - 有正式 SSOT 产物
  - 有自动更新口径
  - 有手工补跑工具
  - 有 UI 展示
  - 有资产索引
  - 有回归测试
  - 后续 AI / 新人不用再发明第二套入口

## 18. 与 `fix-CIIR-claude.md` 的整合结论

- 保留的部分
  - `IC/IR` 不替代 `offline_eval`
  - 资产风格走 `*_last.json + *_history/ + manifest`
  - 核心指标以 `Rank IC / IR / decile / TopK tail risk` 为主
  - 保留 `feature_group_ic / ic_decay_summary`

- 修正的部分
  - 落点从偏 `trading` 改为优先 `training`
  - 当前 horizon 已从初版收敛口径扩展为 `5d / 10d / 20d / 60d`
  - 本期不强上重型 DI 和大范围 compare 接入
  - 本期补上：
    - `evaluation_asset_manifest`
    - `context_hub`
    - `cloud_review_payload`
    - `UI`
    - 测试修订
    - 安全清理工作项

- 当前实施统一以本文为准

## 19. 最终建议

- 当前推荐推进顺序
  - 本轮已完成 Phase 1~6，且已补完 `60d`
  - 当前正式交付已覆盖：`manifest + asset manifest + context_hub + UI + cloud payload`
  - 后续优先顺序建议：
    - `factor_governance_readonly`
    - `auc_auxiliary`

- 当前不推荐的事
  - 不推荐现在把 `12d` 纳入正式口径
  - 不推荐现在就做自动晋升或自动停用
  - 不推荐现在就做重型统一交互中心
  - 不推荐为学术完整性一次性上 `AUC + 单因子 + regime + redundancy`

- 本文实施判断标准
  - 如果后续实现违背下面任一条，就视为偏离：
    - 没复用共享扫描数据口径
    - 新长出第二套评估主线
    - 没进统一索引
    - 没进 UI
    - 没有“周度自动 + 手工补跑”
    - 没有测试修订
    - 没有安全清理工作项
    - 把 `ICIR` 越界成自动交易裁决规则
