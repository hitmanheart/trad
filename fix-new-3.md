<!--
文件路径：fix-new-3.md
文件名：fix-new-3.md
文件职责：作为 trad 项目“下一阶段 AI 策略生成与复盘增强”的唯一正式实施入口，统一收口业务目标、现状事实、阶段规划、工作项、测试策略、清理策略与取舍理由，后续完成后用于替代 fix-new-1.md / fix-new-2.md。
-->

# fix-new-3

## 0）文档使用说明（先读）

- 当前状态
  - 状态：`正式主方案`
  - 角色：后续实施唯一主入口
  - 目标：让任何人只看这一份文档，也能理解为什么做、先做什么、后做什么、怎么验收、哪些不要现在做

- 与 `fix-new-1.md / fix-new-2.md` 的关系
  - 当前：两者已从工作区删除，只保留 Git 历史
  - 原因：
    - `README.md` 与 `docs/architecture/PROJECT_CONTRACTS.md` 已同步
    - 本文件已覆盖后续实施所需全部关键信息
    - 不再保留旧文档误导后续实施

- 文档边界
  - 本文档负责：
    - 下一阶段总目标
    - 当前真实代码现状
    - 方案取舍
    - 分阶段实施路线
    - 工作项
    - 测试与回归保护
    - 废弃代码/脚本识别与安全清理策略
  - 本文档不负责：
    - 直接替代 `README.md` / `PROJECT_CONTRACTS.md`
    - 直接承载实现代码

## 1）结论小结

- 我们想做什么（目标）
  - 不推翻当前正式主链，而是在其上补齐“更会看盘、会生成次日作战方案、会复盘、会积累经验”的认知层。
  - 当前正式主线继续是：
    - `LGBM 选股`
    - `trader/RL 输出`
    - `交易计划生成`
    - `离线评估`
    - `晋升证据`

- 为什么要做（贴近炒股赚钱）
  - 当前系统已经能产出很多事实、证据、评估，但还没有很好地把这些东西收口成“明天怎么打”和“这次为什么对/错”。
  - 继续只在训练层加时间和复杂度，未必最直接提高赚钱能力；先把认知层做顺，更容易减少重复犯错，也更能把 AI 用在真正擅长的地方。

- 做完如何判断有没有用（可执行验收）
  - 每个交易日/每个复盘周期，系统能稳定产出：
    - `历史相似环境结果`
    - `每日策略简报`
    - `复盘案卷`
  - 这些产物都只读复用现有 SSOT（人话：正式单一事实来源），不再造第二套评估链。
  - 对人真正有用的最低标准，是系统每天能更稳定回答 4 个问题：
    - 今天市场属于什么阶段
    - 历史上与今天最像的环境里，明天哪类打法更有效
    - 明天最值得看的 1–3 只票是谁，为什么
    - 如果明天走坏了，计划边界在哪里
  - 后续 8 周窗口内，至少能更清楚回答：
    - 明天为什么这样选
    - 这次为什么对/错
    - 下轮该调哪里
    - `month_avg20 / max_drawdown / turnover / trade_count` 是否改善

## 2）Step 1：需求理解

- 业务目标
  - 把项目从“偏训练中心”继续推进到“策略生成与复盘中心”。
  - 重点不是换掉 ML/RL，而是让现有模型更好地服务于赚钱决策。

- 影响模块
  - 正式主链不动：
    - `zservices/trading/trading_plan_generation_service.py`
    - `zservices/trading/trading_plan_offline_evaluation_service.py`
    - `zservices/trading/promotion_evidence_service.py`
    - `zservices/market_env/*`
  - 新增认知层候选：
    - `zservices/market_env/regime_similarity_service.py`
    - `zservices/trading/trading_plan_briefing_service.py`
    - `zservices/review/review_case_pack_service.py`
    - `zservices/review/cloud_review_reasoning_service.py`（后置，可选）

- 输入输出
  - 输入：本地 SSOT、trading plan、offline eval、promotion evidence、market env、LGBM/RL 现有产物
  - 输出：更容易直接用于交易和复盘的结构化摘要、案卷和受控建议

- 与系统长期演化关系
  - 属于“在现有主链上加认知层”
  - 不属于“重建一套 LLM 主导的交易系统”

## 3）Step 2：方案对比与最终取舍

- 推荐方案（最省心）
  - 保留当前正式主链不动
  - 分阶段补 3 个本地层、1 个后置云端层：
    - Stage 1：`P0 历史相似环境检索`
    - Stage 1：`P1 每日策略简报（本地结构化）`
    - Stage 2：`P2 复盘案卷`
    - Stage 3：`P3 云端只读归因（可选）`

- 备选方案（更强但更复杂）
  - 直接把系统推进成“LLM 主导的交易计划生成器”，提前建设完整云端基础设施、UI、经验写回、pattern memory

- 为什么当前不推荐备选方案
  - 当前最紧要问题不是“AI 不够多”，而是“已有事实没有高效收口成人能用的认知产物”
  - 现在直接铺太多外围工程，最容易造成：
    - 项目变复杂
    - 维护成本上升
    - 真正赚钱相关改进反而被推迟

### 3.1）对 `fix-new-1.md / fix-new-2.md` 的取舍结论

- `fix-new-2.md` 更适合做主骨架
  - 优势：
    - 边界清楚
    - 更贴当前项目
    - 更贴近赚钱目标
    - 更符合“低复杂度、少脑裂”

- `fix-new-1.md` 更适合做细节备料库
  - 优势：
    - 现状事实更细
    - 路径、DAG、测试、接口写得更具体
    - 对后续真正编码的人更友好

- 最终取舍
  - 本文档采用：
    - `fix-new-2` 的方向、边界、优先级
    - `fix-new-1` 中真正高价值、且贴现状的实施细节
  - 本文档不采用：
    - `fix-new-1` 中当前阶段过早、过重、过宽的部分，例如：
      - 全量统一 LLM 基础设施先行
      - P4 经验写回 / pattern memory 直接上主线
      - 先做 UI 再做产物
      - 大范围同步清理一大片旧代码

### 3.2）技术军师结论

- 是否支持当前方案
  - **支持**

- 主要支持点
  - 当前项目并不落后，已经具备“策略生成系统”的骨架
  - 最值钱的新增，不是再开一条训练主链，而是让已有证据更能服务明日决策与复盘
  - 先做 `P0/P1/P2` 的收益/复杂度比最高

- 主要反对点
  - 反对 LLM 直接进入红线层（人话：会影响正式评估、门禁、晋升的主链）
  - 反对新建第二套评估中心
  - 反对在产物未稳定前，先投入大量时间做 UI、经验写回和大清理

- 短期风险清单
  - 如果相似环境检索做成第二套 market env 逻辑，会让同一天出现两种盘面解释
  - 如果简报层自己重算正式指标，会导致“报告和正式评估不一致”
  - 如果云端结果能反向改配置，会把系统带偏

- 长期风险清单
  - 如果文档、实现、测试脚本不同步，后续又会脑裂
  - 如果老脚本/老文档不清理，会继续误导新人

## 4）Step 3：关键确认点

- 已确认 1
  - 当前目标不是追求“更花哨的 AI”，而是更贴近赚钱的作战与复盘能力

- 已确认 2
  - 当前主链不能被推翻，必须围绕现有 `plan -> eval -> evidence` 正式事实中心扩展

- 已确认 3
  - 云端 AI 只能先做只读分析，不做自动改配置、不做自动晋级、不做自动改交易计划

- 已确认 4
  - 未来要做到：任何新人只看这一个文档，也知道先做什么、后做什么、哪些先别做

- 已确认 5
  - `opportunistic` 当前要明确区分两层命名：
    - `controlled_offensive_v2` = 角色合同（人话：这个 trader 的正式赚钱职责）
    - `asymmetric_offense_v2` = LGBM 标签族（人话：监督学习里给机会型样本打标签的规则名）
  - 两者相关，但不是同一个概念；后续文档、评审、测试、实现都禁止混写

## 5）Step 4：反脑裂调研摘要

- 使用的检索关键词
  - `trading_plan_generation_service`
  - `trading_plan_offline_evaluation_service`
  - `promotion_evidence_service`
  - `weekly_governance_review_service`
  - `market_env`
  - `learning_fields_shadow`
  - `review_case_pack`
  - `daily_brief`
  - `regime_similarity`
  - `llm`

- 关键命中摘要
  - `README.md`
    - 已明确正式主链就是 `交易计划生成 -> 离线评估 -> 晋升证据`
  - `zservices/trading/trading_plan_generation_service.py`
    - 已是 canonical 计划生成入口，且已有模块化拆分
  - `zservices/trading/trading_plan_offline_evaluation_service.py`
    - 已有统一离线回放评估中心
  - `zservices/trading/promotion_evidence_service.py`
    - 已有 facts-only 证据中心
  - `zservices/preflight/weekly_governance_review_service.py`
    - 已有周度治理汇总，不需要再造第二套周评估系统
  - `zservices/market_env/training_runtime.py`
    - 已有正式 market env 日级事实缓存与训练产物
  - `zservices/market_env/model_feature_contract.py`
    - 已有市场环境特征契约，可复用做相似环境检索
  - `zui/page_factory.py`
    - 当前页面分类固定为：`交易 / 数据 / 训练 / 系统工具`
  - `Makefile`
    - 当前 `governance / governance-quick` 仍指向 `tools/architecture/governance_runner.py`
  - 真实代码现状
    - 该路径与当前文档事实不一致；当前周治理真实入口在 `tools/diagnostics/weekly_governance_review.py`
  - `aicommit/ai_commit_generator.py`
    - 当前仍引用 `zservices/utils/ai_assistant.py`
    - 说明 `ai_assistant.py` 不能直接删除，至少要等替代方案落地后再清理
  - `share/types/governance_types.py`
    - 当前文件职责是“治理相关枚举定义”，不适合作为新 dataclass 的默认落点
  - `task_defs.py` + `scheduler_training_mixin.py`
    - 调度任务新增不是只改一处；至少要考虑 `DataUpdateTaskType`、`_TASK_TYPE_PARAMS`、thin wrapper、模块实现、handler/DAG 注册
  - `PROJECT_CONTRACTS.md`
    - 运行时正式产物普遍遵守 `*_last.json + history/` 约定；测试环境写入必须走 `runtime_data/test/*`

- 结论
  - 本方案是**扩展**
  - 不是替换
  - 不是重写

## 6）现状关键信息（防脑裂）

### 6.1 已有业务主链

- 日常主链
  - `STOCK_PRICE`
  - `MARKET_ENV_TRAINING`
  - `STOCK_POOL_UPDATE`
  - `FUNDAMENTAL_ANALYSIS`
  - `STOCK_SELECTION`
  - `OPPONENT_ANALYSIS`
  - `TRADER_PLAN_EXPORT`
  - `D1D2_EVIDENCE_CHECK`
  - `SIGNAL_GENERATION`

- 周度主链
  - RL 训练 → challenger/incumbent 对比 → 晋升
  - LGBM 训练 → 模型采纳
  - 离线评估 → 晋升证据 → 门禁对照 → 周治理评审

### 6.2 已有核心资产（不动、不重构）

- `LGBM Ranker` 选股主链
- `RL` 训练 + `learning_fields_shadow` 透传链路
- `trading_plan_generation_service.py`
- `trading_plan_offline_evaluation_service.py`
- `promotion_evidence_service.py`
- `weekly_governance_review_service.py`
- `MarketEnvJudgeService` + 日级事实缓存
- `MoE`/team arbitration/治理链
- `runtime_data` + `reports/trader_plans` 的 SSOT 纪律

### 6.3 当前真正缺的能力

- `历史相似环境检索`
  - 业务价值：把“今天模型分高”升级成“历史类似盘面下明天更适合哪种打法”

- `每日策略简报`
  - 业务价值：把复杂产物收口成每天能直接看的摘要

- `复盘案卷`
  - 业务价值：把 plan/eval/evidence 聚合成统一复盘输入

- `云端只读归因`
  - 业务价值：提升复杂归因质量
  - 注意：属于后置增强，不是第一阶段主任务

### 6.4 机会型 trader 命名约束（防脑裂）

- 角色合同层
  - `opportunistic = controlled_offensive_v2`
  - 适用范围：
    - CandidateGeneration
    - RL 训练/评审
    - 角色风格描述

- LGBM 标签层
  - `opportunistic = asymmetric_offense_v2`
  - 适用范围：
    - `label_v7`
    - LGBM 监督学习标签语义
    - LGBM 标签族测试与版本注册表

- 强约束
  - 以后若说“机会型的正式角色合同”，统一写 `controlled_offensive_v2`
  - 以后若说“机会型的 LGBM 标签族”，统一写 `asymmetric_offense_v2`
  - 禁止把 LGBM 标签族名字误写成 trader 角色合同，也禁止反过来混用

## 7）Step 5：契约优先（Contract First）

- 总原则
  - 先更新 `README.md` / `docs/architecture/PROJECT_CONTRACTS.md`
  - 再写代码
  - 新增层一律只读现有 SSOT
  - 禁止自己再算一套正式指标

- 建议新增产物契约
  - `runtime_data/market_env_regime_similarity_last.json`
    - 回答：今天像历史上哪些天、历史类似环境的次日风格偏好是什么
    - 建议同时预留：`runtime_data/market_env_regime_similarity_history/*.json`
  - `runtime_data/trading_plan_brief_last.json`
    - 回答：明天主打什么、看什么、风险边界是什么
    - 建议同时预留：`runtime_data/trading_plan_brief_history/*.json`
  - `runtime_data/review/review_case_pack_last.json`
    - 回答：这次计划、结果、评估、证据汇总后发生了什么
    - 建议同时预留：`runtime_data/review/review_case_pack_history/*.json`
  - `runtime_data/review/cloud_review_last.json`
    - 回答：云端归因建议是什么
    - 注意：不存在时不能影响主链
    - 建议同时预留：`runtime_data/review/cloud_review_history/*.json`

- 正式契约同步要求（高必要性）
  - 本文件只能作为实施主方案，不代替正式契约
  - 在真正编码前，必须先同步：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
  - 同步重点：
    - 新增产物是“只读认知层”，不是第二套交易/评估主链
    - 新增产物统一遵守 `*_last.json + history/`
    - 测试写盘统一走 `runtime_data/test/*`
    - 后续实现必须只读复用现有 SSOT（人话：正式单一事实源）

- 统一字段要求
  - 每份产物都必须写：
    - `schema_version`
    - `generated_at`
    - `as_of_date`
    - `input_sources`
    - `status`
  - 每份产物都必须有一段“人话摘要”，告诉读者这份文件在回答什么问题

- 运行时命名纪律
  - 正式运行时产物优先采用：
    - `*_last.json`
    - `*_history/*.json`
  - 不建议当前阶段新建零散日期目录风格，除非上游已有强约束必须保持一致
  - 单 trader / smoke / 排障 / partial 任务，禁止覆盖 root latest；若要保留，优先写 history/partial 类路径

- 测试写盘纪律
  - 测试环境中，所有新增写入必须遵守 `PROJECT_CONTRACTS`：
    - 写到 `runtime_data/test/*`
    - 禁止覆盖生产 `runtime_data/*_last.json`

## 8）Step 6：集成设计

### 8.1 当前结构 → 目标结构

- 当前结构
  - `选股(LGBM)` -> `trader/RL` -> `交易计划生成` -> `离线评估` -> `晋升证据`

- 目标结构
  - `选股(LGBM)` -> `trader/RL` -> `交易计划生成`
  - `market_env 相似环境检索` -> `策略简报`
  - `交易计划 + 离线评估 + 晋升证据` -> `复盘案卷`
  - `复盘案卷` -> `云端只读归因（后置可选）`

- 架构约束
  - 正式交易主链不变
  - 新增层只做：
    - 看懂
    - 总结
    - 复盘
    - 给建议
  - 不替代正式交易判断

### 8.2 新增能力落点（建议）

- `P0 历史相似环境检索`
  - 建议位置：`zservices/market_env/regime_similarity_service.py`
  - 复用：
    - `market_env` 特征契约
    - 日级事实缓存
    - 本地 SSOT
  - 不新建第二套 market env 解释体系
  - 调度接入注意：
    - 不是只改一个 service
    - 至少需要核对：
      - `share.types.business.data_types.DataUpdateTaskType`
      - `zservices/jobs/data_update_scheduler/task_defs.py`
      - `scheduler_training_mixin.py` thin wrapper
      - `scheduler_training_mixin_modules/`
      - DAG/handler 注册点

- `P1 每日策略简报`
  - 建议位置：`zservices/trading/trading_plan_briefing_service.py`
  - 复用：
    - trading plan
    - market env
    - team diagnostics
    - 选股快照
    - `P0` 输出（可选）

- `P2 复盘案卷`
  - 建议位置：`zservices/review/review_case_pack_service.py`
  - 复用：
    - trading plan
    - offline eval
    - promotion evidence
    - paper trading / governance 摘要（如有）

- `P3 云端只读归因`
  - 建议位置：`zservices/review/cloud_review_reasoning_service.py`
  - 输入只能是：
    - `review_case_pack`
  - 输出只能是：
    - 新 JSON 建议文件
  - 不允许直接写回正式配置

### 8.3 数据结构落点约束（防止再出错误建议）

- 不建议做法
  - 不要把新的 dataclass/结果对象直接塞进 `share/types/governance_types.py`

- 理由
  - 该文件当前职责是“治理相关枚举定义”
  - 如果把 dataclass 混进去，会再次破坏文件职责边界

- 推荐做法
  - 简单结果对象优先放在对应 service 所在模块或其同层 types/helper 文件
  - 只有在确实形成稳定跨模块公共类型时，再考虑升级为 `share/types` 新落点
  - 当前更推荐的最小落点：
    - `zservices/market_env/regime_similarity_types.py`
    - `zservices/trading/trading_plan_briefing_types.py`
    - `zservices/review/review_case_pack_types.py`
    - `zservices/review/cloud_review_reasoning_types.py`

### 8.4 实施防脑裂附录（已按真实代码核对）

- P0 输入事实
  - `runtime_data/market_env_daily_facts_last.json` 是 pointer 文件
  - 真正的逐指数日级事实 CSV，需要从 `files_by_index_symbol.*.path` 解引用读取
  - 若直接把 pointer 当明细数据使用，会导致相似环境检索读错输入，最终“今天像哪天”的结论失真

- P0 最小实现捷径
  - 当前 `zservices/market_env/daily_facts_runtime.py` 的 `_predict_market_env_daily_fact_row()` 内，已经调用 `market_env_service.extract_market_features(...)`
  - 也就是说，`12` 维 `market features` 其实已经算出来了，只是当前没有直接落盘
  - 推荐做法：
    - 优先把这组已算出的中间特征安全落盘
    - 不要再新写第二套特征计算逻辑
  - 这样做的直接收益：
    - 开发时间更短
    - 与现有 market env 语义保持一致
    - 避免“相似环境和正式 market env 看的是两套特征”

- P0 scaler 复用事实
  - 当前 `zcore/market_env/ml_models.py` 的模型保存/加载口径里，`scaler` 存在模型 `pkl` 的 `state[\"scaler\"]`
  - 如果相似环境检索需要与现有市场环境模型保持同一缩放口径，优先复用这里的 scaler
  - 不建议再额外手搓一套 scaler 持久化路径

- P1 输入文件真实结构
  - `trading_plan_default.json` / `trading_plan_governed_default.json` 的订单列表在：
    - `trading_plan.orders`
  - `signals` 是并列字段，不等于订单列表
  - 如果把 `signals` 当 `orders`，会直接造成“简报说要下单、但真实订单其实为空”这种误导

- P1 governed 文件存在性
  - 已核到 `reports/trader_plans/2026-01-08/trading_plan_governed_default.json`
  - 结论：
    - `governed_default` 不能假设“每一天都必有”
    - 但也不能按“不存在这类文件”去设计
  - 推荐实现：
    - 把 `governed_default` 视为“可选输入”
    - 存在就读，不存在就显式写 `missing/skipped`

- P1 选股快照真实结构
  - 正式快照文件：`runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
  - trader 级主数据在：
    - `stock_selection_by_trader`
  - 其他高价值辅助字段包括：
    - `requested_top_k_by_trader`
    - `universe_exclusions`
    - `trade_gate`
  - 不建议自己再发明 `selected_by_trader` / `trader_outputs` 这类平行字段名

## 9）工作阶段总览

### 9.1 Stage 1：最小可用认知层

- 目标
  - 先把本地认知层跑通，形成最小可用闭环

- 包含范围
  - Phase A：文档与契约收口
  - P0：历史相似环境检索
  - P1：每日策略简报（本地结构化）

- 不包含
  - 云端 AI
  - UI 新页面
  - 经验写回

### 9.2 Stage 2：统一复盘入口

- 目标
  - 让后续每次回看计划/结果，都有一份统一案卷，不再散落多份 JSON 里找

- 包含范围
  - P2：复盘案卷
  - README/契约同步补完
  - 对应测试与调度验证

### 9.3 Stage 3：后置增强（仅在 Stage 1/2 稳定后）

- 目标
  - 在本地事实层稳定后，引入云端只读增强

- 包含范围
  - P1b：LLM 自然语言简报（可选）
  - P3：云端只读归因（可选）

- 暂不进入 Stage 3 的内容
  - P4 经验写回 / pattern memory
  - 两个新 UI 页面
  - 全量统一 LLM 基础设施
  - 大规模旧代码清理

## 10）分阶段工作项

### 10.1 Phase A：文档与契约收口

- 工作项
  - A-1：更新 `README.md`
  - A-2：更新 `docs/architecture/PROJECT_CONTRACTS.md`
  - A-3：明确 3 个新增本地产物的只读定位
  - A-4：补一段“实施入口说明”，声明后续只认 `fix-new-3.md`

- 完成标准
  - 新人不看 `fix-new-1.md / fix-new-2.md` 也能知道：
    - 要做什么
    - 用哪些正式入口
    - 哪些是后置增强

### 10.2 P0：历史相似环境检索

- 目标
  - 每日收盘后，把当天市场压成“状态向量”，检索历史最相似交易日

- 关键设计
  - 复用 `MarketEnvJudgeService` 的特征体系
  - 复用 `market_env` 日级事实缓存
  - 不自建第二套盘面解释体系
  - 当前优先走“最小增量落盘”
    - 直接复用 `_predict_market_env_daily_fact_row()` 已算出的 `12` 维特征
    - 相似度缩放口径优先复用模型 `pkl` 的 `state["scaler"]`

- 关键前置
  - 若现有 `daily_facts_runtime` 已计算但未落盘全部必要特征，则只做最小增量落盘
  - 原则：优先复用已有中间结果，避免重复计算

- 工作项
  - P0-1：确认相似度输入字段与现有 `market_env` 契约一致
  - P0-2：实现 `regime_similarity_service.py`
  - P0-3：接入调度器正确 DAG 位置
  - P0-3a：补 `DataUpdateTaskType` / `task_defs` / thin wrapper / mixin module / handler 注册
  - P0-4：产出 `runtime_data/market_env_regime_similarity_last.json`
  - P0-4a：同步写 `history`
  - P0-5：补单测与容器内验证

- 业务验收
  - 能稳定回答：
    - 今天像历史哪些天
    - 历史类似环境下次日更偏哪类打法

### 10.3 P1：每日策略简报（本地结构化）

- 目标
  - 把复杂计划/诊断/环境收口成一份每天能读的简报

- 输入建议
  - `trading_plan_default.json`
  - `trading_plan_governed_default.json`（如存在）
  - `per-trader trading_plan`
  - `stock_selection_history`
  - `market_env`
  - `P0` 结果（可选）

- 简报最小字段建议
  - `market_env`
  - `team_weights`
  - `top_picks`
  - `orders_summary`
  - `governance_applied`
  - `regime_similarity_hint`
  - 推荐补充字段
    - `top_picks[*].source_traders`
    - `top_picks[*].team_score`
    - `top_picks[*].signal_strength`
    - `top_picks[*].target_position`
    - `top_picks[*].trader_intended_target_position`
    - `top_picks[*].training_evidence_ready`
  - 目标：
    - 先做“明天看什么、为什么、风险在哪”
    - 不做花哨解释，不重算正式评估指标

- 简报需要稳定回答的问题
  - 今日市场判断是什么
  - 团队当前更偏哪类打法
  - 最值得看的 1–3 只票是谁
  - 为什么今天没有下单 / 为什么今天偏保守
  - 当前最大的风险边界是什么

- 工作项
  - P1-1：定义简报数据结构
  - P1-2：实现 `trading_plan_briefing_service.py`
  - P1-3：接入调度器
  - P1-4：产出 `runtime_data/trading_plan_brief_last.json`
  - P1-4a：同步写 `history`
  - P1-5：补单测与容器内验证

- 业务验收
  - 能稳定回答：
    - 明天主打什么
    - 看哪几只票
    - 风险边界是什么

### 10.4 P2：复盘案卷

- 目标
  - 把分散的 plan/eval/evidence 收口到统一复盘案卷

- 输入建议
  - trading plan
  - offline eval
  - promotion evidence
  - paper trading / governance 摘要（如有）
  - P1 简报

- 工作项
  - P2-1：定义案卷数据结构
  - P2-2：实现 `review_case_pack_service.py`
  - P2-3：产出 `runtime_data/review/review_case_pack_last.json`
  - P2-3a：同步写 `history`
  - P2-4：补单测与容器内验证

- 案卷推荐 7 大区块
  - `case_meta`
  - `market_plan_summary`
  - `selected_targets_summary`
  - `realized_outcome_summary`
  - `execution_and_constraint_summary`
  - `governance_summary`
  - `local_hypothesis_candidates`

- `local_hypothesis_candidates` 的价值
  - 人话：先用本地规则给出几类候选原因标签
  - 作用：
    - 让后续云端归因不是从零猜
    - 让 AI / 人类先有一版“可能原因清单”
  - 注意：
    - 它只是候选，不是最终结论
    - 不得直接改正式策略行为

- 业务验收
  - 任一计划都能追溯到一份统一案卷
  - 人类不用再从多份 JSON 手工拼事实

### 10.5 Stage 3 候选：P1b / P3

- P1b：LLM 自然语言简报
  - 仅在 P1 本地简报稳定后考虑

- P3：云端只读归因
  - 仅在 P2 复盘案卷稳定后考虑
  - 云端结果只能写建议文件，不能改正式配置
  - 最小 schema/guard 草案（现在先写契约，后续再实现）
    - `primary_cause`
      - 人话：这次结果最主要是因为什么
      - 要求：只能从本地案卷证据归纳，不能凭空编故事
    - `attribution_breakdown`
      - 人话：把原因拆成几类占比
      - 要求：各项权重和必须为 `1.0`
    - `guard_grade`
      - 建议口径：`A / B / C`
      - 人话：这份归因能信到什么程度
    - `read_only = true`
      - 强约束：只出建议，不回写配置、不触发自动晋级、不改交易计划

## 11）测试与回归保护（必须执行）

### 11.1 测试原则

- 所有正式验证统一在 Docker 容器内执行
- 宿主机只用于：
  - 文档编辑
  - 静态检索
  - 辅助调研
- 不能用宿主机直跑结果替代正式验收结论

### 11.2 当前必须保留的基础验证入口

- 容器内快速验证
  - `docker compose exec -T app sh -lc "pytest -q -o addopts='' <tests>"`

- 容器内 safe 验证
  - `docker compose exec -T app sh -lc "pytest -c pytest.safe.ini --maxfail=1 --disable-warnings"`

- 长跑 / 重 I/O 验证
  - `docker compose exec -T scheduler_iofast sh -lc "<cmd>"`

### 11.3 推荐新增测试文件

- `tests/unit/test_regime_similarity_service.py`
  - 覆盖：
    - 特征构建
    - 相似度排序
    - top_k
    - 历史不足时 graceful degrade

- `tests/unit/test_trading_plan_briefing_service.py`
  - 覆盖：
    - 输入齐全时字段完整
    - 上游缺失时明确 `missing/skipped`
    - 不自己重算正式指标

- `tests/unit/test_review_case_pack_service.py`
  - 覆盖：
    - 聚合逻辑
    - schema 完整性
    - 缺失输入时 fail-closed（人话：明确说缺，不编结果）

### 11.4 防止“测试脚本把生产逻辑拉回旧实现”的要求

- 所有新测试必须遵守
  - 只验证当前正式主链语义
  - 不为旧路径补兼容，除非 README/契约明确仍需兼容
  - 不允许为了让测试通过，把生产逻辑改回旧实现

- 回归保护要求
  - 新增能力不能改已有正式服务的对外语义
  - 新增服务优先读已有 SSOT，不得建立测试专用的平行主链
  - 测试如需写文件，必须写到 `runtime_data/test/*`，不能污染正式 latest 指针

### 11.5 当前已识别的测试/脚本风险

- `Makefile` 当前风险
  - `governance` / `governance-quick` 仍指向 `tools/architecture/governance_runner.py`
  - 但当前真实入口与文档事实已偏向 `tools/diagnostics/weekly_governance_review.py`
  - 后续需要：
    - 先核对真实正式入口
    - 再修 Makefile
    - 并补对应测试/文档，避免新人继续跑错

## 12）废弃脚本/代码识别与安全清理

### 12.1 清理原则

- 不做“猜测式删除”
- 任何删除都必须先完成：
  - 引用检索
  - 文档核对
  - 容器内回归验证

- 删除必须满足
  - Git 追踪状态正确
  - 不留孤立文件
  - 不影响正式入口

### 12.2 当前已识别的清理候选

- 候选 1：`fix-new-1.md`
  - 状态：已删除
  - 说明：内容已收口到 `fix-new-3.md` 与正式契约文档

- 候选 2：`fix-new-2.md`
  - 状态：已删除
  - 说明：内容已收口到 `fix-new-3.md` 与正式契约文档

- 候选 3：`zservices/utils/ai_assistant.py`
  - 状态：当前不能删
  - 原因：
    - 仍被 `aicommit/ai_commit_generator.py` 引用
    - 若未来要删，必须先替代或迁移引用

- 候选 4：`Makefile` 中过时治理入口
  - 状态：高必要性修正项
  - 原因：
    - 容易误导后续执行错误命令
  - 注意：
    - 这是“修入口”，不是“直接大清理”
    - 建议优先级：`高`

- 候选 5：未来新增阶段里的临时脚本
  - 状态：实施时动态识别
  - 原则：
    - 若只为一次性迁移/回填服务，完成后要及时标注或删除

### 12.3 安全清理工作流

- 第 1 步
  - `rg` 检索引用

- 第 2 步
  - 核对 README / PROJECT_CONTRACTS / fix-new-3 是否仍声明该路径为正式入口

- 第 3 步
  - 删除前后各跑一次容器内最小验证

- 第 4 步
  - 在本文件记录：
    - 删了什么
    - 为什么删
    - 如何验证没删坏

## 13）哪些内容保留到后续阶段，而不是轻易抛弃

- 保留但后置 1
  - `P1b LLM 自然语言简报`
  - 理由：有真实业务价值，但依赖本地结构化简报先稳定

- 保留但后置 2
  - `P3 云端只读归因`
  - 理由：复杂归因是高价值能力，但必须建立在统一复盘案卷之上

- 保留观察，不进当前主线 3
  - `P4 经验写回 / pattern memory`
  - 理由：它对“积累式提升”是必要的，但不应在 `P0/P1/P2` 还没稳定前就直接铺大

- 保留观察，不进当前主线 4
  - 新 UI 页面
  - 理由：应先把产物做稳，再决定是否有必要单独开页面

### 13.1 后置 UI 设计摘要（保留必要价值，不提前开工）

- 结论
  - `fix-new-1` 的 UI 思路我已重新核对，里面有价值，但不应提前到当前阶段开工
  - 正确顺序仍是：
    - 先稳定产物
    - 再决定 UI 是否单独开页

- 后续若进入 UI 阶段，推荐保留的设计
  - 页面 A：`每日策略简报页`
    - 定位：只读决策入口
    - 人话：开盘前 30 秒先看今天主打什么、风险在哪，再决定要不要深入看完整计划
    - 不承载“生成计划”操作
  - 页面 B：`复盘归因页`
    - 定位：只读复盘入口
    - 人话：收盘后集中看这次为什么对/错，而不是自己翻多份 JSON
  - 页面分类建议
    - 简报页归 `交易`
    - 复盘归因页归 `系统工具`
  - 页面跳转建议
    - 简报页 → 交易计划页
    - 交易计划页 → 复盘归因页
    - 复盘归因页 → 返回简报页
    - 目标：让人自然按“简报 → 计划 → 复盘”的顺序工作
  - LLM 状态可见性
    - 若后续启用 `P1b/P3/P4`，UI 必须明确展示：
      - `LLM 可用`
      - `LLM 未配置`
      - `LLM 当前回落到本地规则`
    - 禁止静默降级

- 当前为什么不提前实现
  - 现在最重要的是先把 `P0/P1/P2` 产物做实
  - 如果现在先做 UI，最大风险是页面先长出来，但底层产物和契约还没稳定，后面反而要返工

- 后续 UI 的最低边界
  - UI 只能读正式 SSOT
  - UI 不得自己重算正式指标
  - UI 不得成为第二套任务入口
  - UI 空态必须明确写“未启用/暂无产物”，不能伪造演示数据
  - 若显示记忆/经验来源，必须显式标记：
    - `real`
    - `paper`
    - `backfill`
    - `replay`
    - 禁止把历史回放经验伪装成正式真实经验

### 13.15 长期记忆与积累式提升（高价值，但做轻量版）

- 结论
  - 你这个提醒是对的：如果只有复盘、没有可复用的长期记忆，项目很难形成“越跑越会做”的积累式提升
  - 当前 `fix-new-3` 已提到 `P4`，但之前写得还不够细；如果要让 `fix-new-1/2` 真正可删，必须把这部分补清楚

- 我们想做什么（目标）
  - 把每次复盘沉淀成可复用经验
  - 这些经验未来能在：
    - 次日简报里提醒人
    - 计划诊断里提醒 AI / 开发者
    - 历史回放/纸面交易里加速积累

- 为什么要做（贴近炒股赚钱）
  - 光看一次复盘，只能知道“这次哪里错了”
  - 有长期记忆，才能逐步回答：
    - 哪类错误在反复发生
    - 哪类市场环境下，哪种 trader 最容易犯错
    - 哪些经验值得进入长期提醒，减少重复亏同一种钱

- 做完如何判断有没有用（验收）
  - 同类 lesson 能被系统累计命中次数、最近命中日期、适用范围
  - 简报/复盘页能看到“活跃经验提醒”
  - AI / 开发者在新窗口分析时，能直接读取 memory 产物，而不是重新翻几十次历史报告

- 轻量设计（不把系统做重）
  - 第一层：`case memory`
    - 人话：每次复盘的单次经验记录
    - 来源：
      - 真实周度/真实交易复盘
      - `paper` 纸面交易复盘
      - `backfill/replay` 历史回放复盘
  - 第二层：`pattern memory`
    - 人话：重复出现、值得长期提醒的模式
    - 只从多次 case memory 累积而来，不允许单次复盘直接晋升
  - 第三层：`strategy quality tracker`
    - 人话：统计最近一段时间系统最常犯的错误，而不是只看单次 lesson

- 产物建议（保持当前项目风格）
  - `runtime_data/review/review_memory_last.json`
    - 当前生效的经验摘要快照
  - `runtime_data/review/review_memory_history/*.json`
    - 每次更新后的历史快照
  - `runtime_data/review/strategy_quality_last.json`
    - 最近滚动窗口的错误分布、主因趋势、trader 维度问题摘要
  - 说明：
    - 若后续实现时确实需要 append-only 明细，可额外加 `jsonl`
    - 但正式对外读取入口，优先还是 `*_last + history`

- 来源分层（非常关键，避免历史数据把正式系统带偏）
  - `real`
    - 人话：真实正式样本
    - 可信度最高
  - `paper`
    - 人话：纸面交易样本
    - 比纯回测更接近真实执行，可用于较强参考
  - `backfill/replay`
    - 人话：用历史数据加速跑出来的样本
    - 只适合加速积累经验，不得直接自动改正式生产行为

- 强约束
  - `backfill/replay` 产出的经验，只能进入：
    - `case memory`
    - `pattern 候选`
    - `strategy quality` 统计
  - 不能因为历史回放多，就直接自动写回正式交易配置
  - 若未来某条经验要影响正式行为，必须经过：
    - 多次证据累积
    - 人工确认
    - 发布级变更或 paper lane 先验证

- 与 `P0/P1/P2/P3` 的关系
  - `P2 review_case_pack` 是长期记忆的唯一上游输入
  - `P3 cloud_review` 可以增强 lesson 质量，但不是必须前置
  - `P1 brief` 负责把活跃经验提醒展示给人
  - 正确链路应是：
    - `P2 facts -> case memory -> pattern memory -> P1/P2 展示`

- UI 如何体现（后置，但现在先定好口径）
  - 简报页
    - 展示 `active_experience_warnings`
    - 最多显示最近/最相关的 `3` 条
    - 每条至少带：
      - `scope`
      - `source_lane(real/paper/backfill)`
      - `hit_count`
      - `last_hit_date`
  - 复盘归因页
    - 展示：
      - 本次 lesson
      - 是否进入 case memory
      - 是否进入 pattern 候选
      - 当前人工确认状态
      - `source_lane`
      - 是否来自 `real / paper / backfill / replay`
  - 进化监控页（若后续需要）
    - 展示最近窗口：
      - 主因分布
      - trader 维度高频错误
      - pattern 命中趋势

- 回测 / 纸面交易如何参与积累（明确使用方式）
  - 推荐使用顺序
    - 第 1 层：`backfill/replay`
      - 快速跑历史，尽快形成大量 `case memory`
    - 第 2 层：`paper`
      - 检查这些经验在更接近真实执行的链路里是否还成立
    - 第 3 层：`real`
      - 用真实样本最终确认哪些经验值得长期保留
  - UI 展示要求
    - 简报页 / 复盘页 / 监控页都要能按 `source_lane` 过滤
    - 默认排序优先级建议：
      - `real > paper > replay/backfill`
    - 默认展示时，若一条提醒仅来自 `backfill/replay`，必须显式标记“研究候选”，不能写成正式经验
  - AI 使用要求
    - AI 在分析项目改进时，先看：
      - `real`
      - 再看 `paper`
      - 最后把 `backfill/replay` 当加速证据
    - 若某条经验只在 `backfill/replay` 成立，AI 只能建议“进入观察/纸面验证”，不能直接建议上线

- 什么时候可以让经验真正影响系统
  - 最小推荐门槛
    - 先在 `backfill/replay` 多次出现
    - 再在 `paper` 至少有一轮确认
    - 最后在 `real` 也出现或至少不冲突
  - 正式落地方式
    - 初版只进入 `experience_warnings`
    - 不进入自动打分/自动改参
    - 真要进入正式行为，必须走人工确认或发布级收口

- AI / 新人如何使用
  - 固定先读：
    - `review_case_pack_last.json`
    - `review_memory_last.json`
    - `strategy_quality_last.json`
  - AI 在做“为什么没赚钱、下一步该调哪里”分析时，应优先引用：
    - 重复错误
    - 高频 lesson
    - 最近窗口主因趋势
  - 禁止 AI 只根据单次回测、单次归因就建议大改正式逻辑

- 对回测/纸面交易的可行性判断
  - 可行，而且应该做
  - 但正确定位不是“让历史回测直接训练出正式记忆”
  - 而是：
    - 用历史回放加速发现候选经验
    - 用 `paper` 和真实样本继续筛掉伪经验
  - 人话：历史数据负责“多跑、多看、多总结”，真实/纸面负责“确认这条经验不是幻觉”

### 13.2 AI / 新人后续接手入口（防止新开窗口后又走弯路）

- 目标
  - 让后续任何 AI 或新人，在新窗口接手时，先读对文件、用对命令、看对事实源

- 建议固定阅读顺序
  - 第 1 个：`README.md`
  - 第 2 个：`docs/architecture/PROJECT_CONTRACTS.md`
  - 第 3 个：`fix-new-3.md`
  - 第 4 个：对应阶段实现文件与测试文件

- 建议固定事实源
  - 交易计划：`reports/trader_plans/<date>/trading_plan_default.json`
  - governed 计划：`reports/trader_plans/<date>/trading_plan_governed_default.json`
  - 离线评估：`runtime_data/trading_plan_offline_eval_last.json`
  - 晋升证据：`runtime_data/promotion_evidence_last.json`
  - 选股快照：`runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
  - market env pointer：`runtime_data/market_env_daily_facts_last.json`
  - 复盘案卷：`runtime_data/review/review_case_pack_last.json`
  - 长期记忆：`runtime_data/review/review_memory_last.json`
  - 质量趋势：`runtime_data/review/strategy_quality_last.json`

- 建议固定验证口径
  - 正式验证统一走容器
  - 日常轻验证优先：
    - `docker compose exec -T app sh -lc "pytest -q -o addopts='' <tests>"`
  - 长跑/重 I/O：
    - `docker compose exec -T scheduler_iofast sh -lc "<cmd>"`

- 这样做的直接好处
  - 新人不容易从旧文档、旧脚本、旧字段名开始实现
  - AI 新开窗口也更容易先命中正式主链，而不是在历史文档里绕圈

### 13.3 后置 LLM 基础设施最小契约（保留 `fix-new-1` 的高价值部分）

- 结论
  - `fix-new-1` 里关于 LLM 基础设施的很多细节，现在不该立刻实现，但有些设计边界值得保留，避免未来重走弯路

- 最小保留点
  - 若未来做 `P1b/P3/P4`，建议统一走一套 `ILLMClient`
  - 基础设施层建议落在 `zinfra`
  - Prompt 建议统一放 `config/prompts/`
  - API key 只从环境变量读取
    - `ANTHROPIC_API_KEY`
    - `OPENAI_API_KEY`
  - 需要 fallback / null client / guard
  - 无 API key 时必须 graceful degrade，而不是报错阻断本地认知层

- 当前为什么只保留到这个粒度
  - 因为现在最关键的是先把本地产物做稳
  - 但如果连这些边界都不写，后面做 `P1b/P3/P4` 时又容易一人一套实现，重新脑裂

## 14）高必要性优化项（本轮复审新增）

- 高必要性 1：修正治理入口文档与命令
  - 我们想做什么（目标）
    - 把 `Makefile`、README、fix 文档里关于周治理入口的描述统一到真实入口
  - 为什么要做（贴近炒股赚钱）
    - 如果大家反复跑错治理命令，会直接浪费排查时间，甚至误判系统状态
  - 做完如何判断有没有用（验收）
    - 文档、命令、真实脚本三者一致；新人按文档直接执行不会跑错

- 高必要性 2：把新增产物严格纳入 `*_last + history` 约定
  - 我们想做什么（目标）
    - 让新增认知层产物和现有 runtime_data 体系保持同一风格
  - 为什么要做（贴近炒股赚钱）
    - 统一命名后，后续调度、回放、对照、排障更省心，避免“找不到正式文件”
  - 做完如何判断有没有用（验收）
    - 每个新增产物都有 latest 指针和 history，可回放、可审计、可追溯

- 高必要性 3：把测试隔离写盘规则写进实现清单
  - 我们想做什么（目标）
    - 所有新增测试默认写 `runtime_data/test/*`
  - 为什么要做（贴近炒股赚钱）
    - 避免测试污染生产 latest 快照，导致你误以为正式系统变差了
  - 做完如何判断有没有用（验收）
    - 测试运行后，正式 `runtime_data/*_last.json` 不被改动

- 高必要性 4：新增实现必须只读复用现有 SSOT
  - 我们想做什么（目标）
    - 后续相似环境、简报、案卷都只读现有正式事实源
  - 为什么要做（贴近炒股赚钱）
    - 如果再长出第二套评估/解释链，你看到的“为什么赚钱/为什么亏钱”会互相打架，最终很难稳定迭代
  - 做完如何判断有没有用（验收）
    - 新增产物的 `input_sources` 能明确指向现有正式 SSOT
    - 没有任何一个新增服务私自重算正式 `offline_eval / promotion_evidence` 指标

## 15）最终实施顺序与停止条件

- Stage 1 顺序
  - Phase A 文档与契约收口
  - P0 历史相似环境检索
  - P1 本地结构化简报

- Stage 2 顺序
  - P2 复盘案卷

- Stage 3 顺序
  - 视 Stage 1/2 实际效果决定是否做：
    - P1b
    - P3

- 停止条件
  - Stage 1 停止条件：
    - 相似环境结果和每日简报稳定产出
    - 且字段足够支持次日交易决策
  - Stage 2 停止条件：
    - 任一计划都能追溯到统一复盘案卷
- Stage 3 停止条件：
  - 云端不可用时不影响主链
  - 云端可用时只输出结构化建议，不改正式行为

## 16）后续执行纪律

- 后续任何人实施时
  - 只认 `fix-new-3.md`
  - 方向、边界、优先级以本文件为准
  - 旧方案只在 Git 历史中追溯，不再作为工作区文档入口

- 禁止做法
  - 禁止同时把 `fix-new-1.md` 和 `fix-new-2.md` 当并行实施线
  - 禁止跳过 `P0/P1/P2` 直接做 `P3/P4/UI`
  - 禁止为了测试通过，把生产逻辑改回旧实现
  - 禁止在未核对真实代码前，按建议文档想当然新建模块
