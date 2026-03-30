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
  - 当前主线完成度：
    - `Stage 1`：已完成
    - `Stage 2`：已完成
    - `Stage 3`：后置观察区，默认不启动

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
    - `zservices/preflight/trading_plan_briefing_service.py`
    - `zservices/preflight/review_case_pack_service.py`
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
    - 当前 `governance / governance-quick` 已收口到 `tools/diagnostics/weekly_governance_review.py`
  - 真实代码现状
    - 当前文档与真实入口已一致；后续重点不再是“再修入口”，而是继续用测试保护该入口不回退到旧路径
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

### 6.3 认知资产固定存储规划（必须长期稳定）

- 我们想做什么（目标）
  - 把 `fix-new-3` 这条线沉淀出来的相似环境、简报、案卷、长期记忆、质量趋势、云端只读归因，统一放进固定目录、固定文件名里，作为长期可复用的历史财富。

- 为什么要做（贴近炒股赚钱）
  - 如果这些资产今天叫一个名字、明天换一个目录，新开窗口的 AI 很容易找不到真正该信的事实，最后又回到“重复翻文件、重复造轮子、重复误判”的老路。

- 做完如何判断有没有用（验收）
  - 新人或 AI 只看固定目录规则，就知道：
    - 正式财富放哪里
    - 测试态产物放哪里
    - 最新快照看哪个文件
    - 历史回放去哪个 history 目录

- 固定目录树（正式财富）
  - 根目录：`runtime_data/`
  - 日级认知资产：
    - `runtime_data/market_env_regime_similarity_last.json`
    - `runtime_data/trading_plan_brief_last.json`
  - 复盘资产目录：`runtime_data/review/`
    - `runtime_data/review/review_case_pack_last.json`
    - `runtime_data/review/review_case_pack_history/*.json`
    - `runtime_data/review/review_memory_last.json`
    - `runtime_data/review/review_memory_history/*.json`
    - `runtime_data/review/strategy_quality_last.json`
    - `runtime_data/review/strategy_quality_history/*.json`
    - `runtime_data/review/cloud_review_last.json`
    - `runtime_data/review/cloud_review_history/*.json`

- 固定目录树（测试态 / 临时分析）
  - 测试态镜像根目录：`runtime_data/test/`
  - 规则：目录结构尽量镜像正式财富目录
  - 示例：
    - `runtime_data/test/review/review_case_pack_last.json`
    - `runtime_data/test/review/review_memory_last.json`
    - `runtime_data/test/review/strategy_quality_last.json`
    - `runtime_data/test/review/cloud_review_payload_last.json`
    - `runtime_data/test/review/cloud_review_last.json`
    - `runtime_data/test/evaluation/evaluation_asset_manifest_last.json`
  - 强约束：
    - 这里只能做 smoke、临时验证、新窗口分析输入
    - 不能冒充正式财富

- 固定命名纪律
  - `*_last.json`
    - 人话：默认最新正式快照
  - `*_history/*.json`
    - 人话：历史快照；用来回放、追溯、比对
  - 禁止做法：
    - 禁止再发明 `final / latest_v2 / new / backup_latest` 这类歧义名字
    - 禁止把同一个业务对象分散到多个平行目录

- AI 新窗口固定访问顺序
  - 第 1 组：先看正式复盘财富
    - `runtime_data/review/review_case_pack_last.json`
    - `runtime_data/review/review_memory_last.json`
    - `runtime_data/review/strategy_quality_last.json`
    - `runtime_data/review/cloud_review_last.json`
  - 第 2 组：再补日级决策上下文
    - `runtime_data/trading_plan_brief_last.json`
    - `runtime_data/market_env_regime_similarity_last.json`
  - 第 3 组：若只是临时实验或新窗口试分析
    - 只读 `runtime_data/test/*`
    - 绝不把 `runtime_data/test/*` 当正式财富

- 统一积累治理规则（避免越做越散）
  - 我们想做什么（目标）
    - 让真实交易、纸面交易、历史回放、RL 训练、云端只读归因这些“会不断产生经验”的环节，最终都能进入同一套长期记忆治理口径。
  - 为什么要做（贴近炒股赚钱）
    - 如果每条经验都分散在不同脚本、不同目录、不同命名里，后面人和 AI 会想不起来、找不到、对不上，最后积累不成财富，反而会被错误信息误导。
  - 做完如何判断有没有用（验收）
    - 对任一条经验，都能说清：
      - 它来自哪个业务场景
      - 它的证据强弱如何
      - 它有没有真实/纸面/研究样本支撑
      - 它是正式长期提醒，还是研究候选
  - 固定原则
    - 正式长期记忆只允许落在：
      - `runtime_data/review/review_case_pack_last.json`
      - `runtime_data/review/review_memory_last.json`
      - `runtime_data/review/strategy_quality_last.json`
    - 其他运行时文件可以继续存在，但默认定位是：
      - 上游事实
      - 中间证据
      - 临时分析输入
    - 禁止任何新功能绕过 `review_case_pack` 直接长出第二套 memory 文件
  - 推荐双维标记
    - 第 1 维：`source_lane`
      - 人话：证据强弱来自哪里
      - 固定只允许：`real | paper | backfill | replay`
    - 第 2 维：`experience_origin`
      - 人话：经验最初是在什么业务环节被发现的
      - 推荐固定集合：
        - `plan_generation`
        - `offline_eval`
        - `paper_feedback`
        - `review`
        - `rl_training`
        - `cloud_review`
        - `human_review`
    - 解释规则：
      - `source_lane` 解决“这条经验能不能信”
      - `experience_origin` 解决“这条经验最先是在哪个环节冒出来的”
      - 禁止把这两个维度混成一个字段，否则后续 AI 会误解证据强弱
  - 来源分工（防止口径乱掉）
    - 真实交易 / 正式复盘
      - 负责最终确认哪些经验值得长期保留
    - 纸面交易
      - 负责验证研究候选在更接近真实执行时是否还成立
    - 历史回放 / backfill / replay
      - 负责快速发现候选模式、加速样本积累
    - RL 训练
      - 负责输出训练线索、失败模式、待验证方向
      - 不负责直接产出正式经验结论
    - 云端只读归因 / 人工复核
      - 负责补解释、补排序、补候选建议
      - 不负责改写正式事实
  - 可进入长期记忆主链的信息
    - 必须满足至少一条：
      - 已有统一 `review_case_pack`
      - 能追溯到明确上游事实文件
      - 能说明样本窗口与来源 lane
    - 不满足上述条件时：
      - 只允许留在上游事实或测试态分析，不得写入正式 `review_memory / strategy_quality`
  - 明确不建议进入正式长期记忆主链的信息
    - 没有样本窗口说明的 AI 即兴总结
    - 没有上游事实路径的临时脚本输出
    - 只在单次 RL 训练日志里出现、没有 replay/paper/real 对照的结论
    - 无日期、无来源、无样本规模的“经验文本”
  - 数据科学性最低要求
    - 任何经验若要进入长期记忆，至少要回答：
      - `as_of_date` 或时间窗口是什么
      - `source_lane` 是什么
      - 上游事实来自哪个正式文件
      - 是单次候选，还是重复命中
    - 若这些问题回答不清：
      - 允许保留原始证据
      - 不允许伪装成正式长期记忆结论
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
  - 建议位置：`zservices/preflight/trading_plan_briefing_service.py`
  - 复用：
    - trading plan
    - market env
    - team diagnostics
    - 选股快照
    - `P0` 输出（可选）

- `P2 复盘案卷`
  - 建议位置：`zservices/preflight/review_case_pack_service.py`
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

- 当前完成状态
  - 已完成
  - 说明：`P0/P1`、调度接线、`last + history`、容器内验证都已落地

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

- 当前完成状态
  - 已完成
  - 说明：`review_case_pack -> review_memory / strategy_quality` 已落地，正式 `runtime_data/review/*` 快照已补齐

- 包含范围
  - P2：复盘案卷
  - README/契约同步补完
  - 对应测试与调度验证

### 9.3 Stage 3：后置增强（默认不启动，只保留边界）

- 目标
  - 仅在 `P0/P1/P2` 已稳定、且主链已经证明有业务价值后，再按需补“更好理解”的只读增强

- 当前定位
  - 不属于本轮正式交付范围
  - 当前只保留契约、CLI、显示边界，避免后续每个人又各做一套
  - 当前状态：后置观察区；除非用户再次明确确认，否则不进入实施

- 包含范围（只有显式启动后才允许进入）
  - P1b：LLM 自然语言简报（可选）
  - P3：云端只读归因（可选）

- Stage 3 启动前置条件
  - `P0/P1/P2` 的 `last + history` 已连续稳定产出
  - `review_case_pack -> review_memory / strategy_quality` 唯一上游已经稳定，不再新增平行评估链
  - UI / CLI / 简报 已能明确区分 `history / latest / runtime_data/test/*`
  - 即使 `P1b/P3` 不可用，正式主链也不受影响
  - 用户再次明确确认，才允许进入 Stage 3

- 本轮明确不做
  - `P1b` 正式实现
  - `P3` 真正触网
  - `P4` 重型经验写回 / pattern memory 自动晋升
  - 两个新 UI 页面
  - 全量统一 LLM 基础设施
  - 大规模旧代码清理

## 10）分阶段工作项

### 10.1 Phase A：文档与契约收口

- 工作项
  - A-0：冻结 `P0/P1/P2` 最小 schema、`input_sources` 规则与 `latest/history` 命名纪律（状态：已完成）
  - A-1：更新 `README.md`（状态：已完成）
  - A-2：更新 `docs/architecture/PROJECT_CONTRACTS.md`（状态：已完成）
  - A-3：明确 3 个新增本地产物的只读定位（状态：已完成）
  - A-4：补一段“实施入口说明”，声明后续只认 `fix-new-3.md`（状态：已完成）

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
  - P0 产物必须额外冻结的口径元信息
    - `feature_profile`
    - `feature_names`
    - `model_feature_count`
    - `scaler_source`
    - `feature_source_version`
  - 人话
    - 这样后续 market env 模型即使升级，我们也知道“这次相似环境到底按哪套特征算的”，避免表面能跑、实际口径已偷偷变了

- 关键前置
  - 若现有 `daily_facts_runtime` 已计算但未落盘全部必要特征，则只做最小增量落盘
  - 原则：优先复用已有中间结果，避免重复计算
  - 先做 service + schema + unit test
  - 再接 scheduler
  - 原因：
    - 调度接线会同时改 `DataUpdateTaskType / task_defs / handler / mixin / DAG`
    - 若 service/schema 还不稳定就先接调度，回滚面会被不必要地放大

- 工作项
  - P0-1：确认相似度输入字段与现有 `market_env` 契约一致（状态：已完成）
  - P0-2：实现 `regime_similarity_service.py`（状态：已完成）
  - P0-2a：先在容器内直跑 service，稳定产出 `runtime_data/test/*` 下的样例结果（状态：已完成）
  - P0-2b：补 unit/contract test，锁定 `feature_profile / feature_names / scaler_source / model_feature_count`（状态：已完成）
  - P0-3：产出 `runtime_data/market_env_regime_similarity_last.json`（状态：已完成）
  - P0-3a：同步写 `history`（状态：已完成）
  - P0-4：接入调度器正确 DAG 位置（状态：已完成）
  - P0-4a：补 `DataUpdateTaskType` / `task_defs` / thin wrapper / mixin module / handler 注册（状态：已完成）
  - P0-5：补调度接线验证与容器内验证（状态：已完成）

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
  - P1-1：定义简报数据结构（状态：已完成）
  - P1-2：实现 `trading_plan_briefing_service.py`（状态：已完成）
  - P1-2a：先在容器内直跑 service，稳定产出 `runtime_data/test/*` 下的样例结果（状态：已完成）
  - P1-2b：补 unit/contract test，锁定“只读复用 SSOT、`signals` 不冒充 `orders`、`governed_default` 缺失时写 `missing/skipped`”（状态：已完成）
  - P1-3：产出 `runtime_data/trading_plan_brief_last.json`（状态：已完成）
  - P1-3a：同步写 `history`（状态：已完成）
  - P1-4：接入调度器（状态：已完成）
  - P1-5：补调度接线验证与容器内验证（状态：已完成）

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
  - P1 简报（可选，不作为 P2 最小闭环的前置阻断条件）

- 强约束
  - `review_case_pack` 必须是后续长期记忆 / 经验积累的唯一上游输入
  - 禁止 `real / paper / backfill / replay` 直接各自写 memory
  - 人话：
    - 不管样本来自哪里，都先沉淀成统一案卷，再进入记忆层，这样后续才能回放、对账、过滤伪经验

- 工作项
  - P2-1：定义案卷数据结构（状态：已完成）
  - P2-2：实现 `review_case_pack_service.py`（状态：已完成）
  - P2-2a：先在容器内直跑 service，稳定产出 `runtime_data/test/*` 下的样例结果（状态：已完成）
  - P2-2b：补 unit/contract test，锁定 `plan/eval/evidence` 聚合语义与 fail-closed 行为（状态：已完成）
  - P2-3：产出 `runtime_data/review/review_case_pack_last.json`（状态：已完成）
  - P2-3a：同步写 `history`（状态：已完成）
  - P2-4：如确有必要，再接入调度（状态：已完成）
  - P2-5：补调度接线验证与容器内验证（状态：已完成）
  - P2-6：产出 `runtime_data/review/review_memory_last.json` / `runtime_data/review/strategy_quality_last.json`，形成轻量长期记忆与质量趋势（状态：已完成）
  - P2-6a：在 `review_memory.pattern_memory[*]` 内补 `first_hit_date / real_hit_count / paper_hit_count / research_hit_count / evidence_strength / promotion_status`，且只读复用 `review_case_pack`（状态：已完成）
  - P2-6b：补 `runtime_data/test/review/cognitive_asset_manifest_last.json` 入口，帮助人和 AI 固定读取长期认知资产（状态：已完成）
  - P2-6c：确认云端只读 payload 自动带出增强后的 `review_memory` 字段，不重建第二套输入链（状态：已完成）
  - P2-6d：补 `runtime_data/test/evaluation/evaluation_asset_manifest_last.json`，把正式赚钱结论 / 训练解释资产 / 长期记忆入口统一索引（状态：已完成）
  - P2-6e：在 `review_case_pack.governance_summary` 下补 `analysis_appendix_references / analysis_appendix_missing`，把相关训练解释资产以只读附录方式挂到统一案卷（状态：已完成）

- 案卷推荐 7 大区块
  - `case_meta`
  - `market_plan_summary`
  - `selected_targets_summary`
  - `realized_outcome_summary`
  - `execution_and_constraint_summary`
  - `governance_summary`
  - `local_hypothesis_candidates`
  - 说明：
    - 若后续要补“训练解释资产引用附录”，只能作为 `governance_summary.analysis_appendix_references` 的嵌套字段存在
    - 不得因此新增第 8 个顶层大区块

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

### 10.5 Stage 3 候选：P1b / P3（当前只保留边界，不进入实施）

- P1b：LLM 自然语言简报
  - 仅在 `P1` 本地结构化简报稳定后考虑
  - 状态：未开始（当前只保留字段边界与展示口径，不进入实现）
  - 启动条件
    - 本地 `trading_plan_brief_last/history` 已证明对开盘前决策有用
    - 需要的是“更好读的人话解释”，不是“第二套简报事实源”
    - LLM 不可用时，系统仍完整展示本地结构化简报
  - 禁止事项
    - 禁止绕过 `P1` 本地结构化简报直接生成新结论
    - 禁止静默替换本地简报
    - 禁止把自然语言文案写回正式配置

- P3：云端只读归因
  - 仅在 `P2` 复盘案卷稳定后考虑
  - 状态：部分前置已完成（本地输入打包 + 返回结果本地验收 + CLI 人话边界保护已完成；真正触网归因仍未开始，当前不实施）
  - 当前只保留
    - `payload -> 结构化返回 -> materialize` 的本地壳层
    - `read_only` 契约
    - 正式态 / 测试态的人话边界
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
  - 新增最小前置（本轮补齐）
    - P3-0：先实现“本地云端输入打包器”，把 `review_case_pack / review_memory / strategy_quality` 收口成一份稳定载荷（状态：已完成）
    - 人话：
      - 先把“该喂给 AI 的正式事实”打包稳定，再谈真正调用云端服务
      - 这样后续就算换 AI、新开窗口、暂时没 API key，也不会重新各写一套输入拼装逻辑
    - P3-0b：实现“云端返回结果本地验收器”，把外部系统返回结果校验后再安全落盘（状态：已完成）
    - 人话：
      - 外部系统就算已经替你管好了调用，本项目仍要拦一下“返回结果格式是否靠谱”
      - 否则 AI 少字段、权重和不等于 `1.0`、或者偷偷不是只读，也会把后续分析带偏
  - 启动条件
    - `review_case_pack / review_memory / strategy_quality` 的 schema 在一段时间内稳定
    - 外部调用完全失败时，不影响 `P0/P1/P2` 主链
    - 结果只进入 `cloud_review_*` 只读产物，不复写 `review_memory / strategy_quality`
    - 用户再次明确确认，才允许真正触网
  - 禁止事项
    - 禁止把云端结果当正式 publish
    - 禁止自动改参、自动改计划、自动改 trader 配置
    - 禁止让云端层长成第二套评估链

- 重要区分（避免后续误解）
  - 当前已落地的 `review_memory / strategy_quality`，属于轻量长期记忆层，已经进入主线
  - 尚未开始的，是更重的 `pattern memory / 自动经验写回 / 自动改参`，这些仍留在后续观察区，不得抢跑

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

- 优先复用现有契约保护
  - `tests/unit/test_cognitive_layer_contracts.py`
    - 当前已在保护：
      - `Makefile` 周治理真实入口
      - `README.md / PROJECT_CONTRACTS.md` 的认知层正式契约
      - `runtime_data/test/*` 测试隔离 marker
      - `review_case_pack -> review_memory / strategy_quality` 的唯一上游 marker
    - 后续应继续扩展，而不是另起第二套同义“认知层契约测试”
    - 建议新增覆盖：
      - `P0/P1/P2` 新产物路径 marker
      - `history / latest` 来源路径 marker
      - CLI 工具“测试态不得冒充正式财富”人话 marker

- `tests/unit/test_regime_similarity_service.py`
  - 状态：已完成
  - 覆盖：
    - 特征构建
    - 相似度排序
    - top_k
    - 历史不足时 graceful degrade
    - `feature_profile / feature_names / model_feature_count / scaler_source` 固定口径
    - 缺输入时 `write=True` 仍写 `last + history`

- `tests/unit/test_trading_plan_briefing_service.py`
  - 状态：已完成
  - 覆盖：
    - 输入齐全时字段完整
    - 上游缺失时明确 `missing/skipped`
    - 不自己重算正式指标
    - `signals` 不冒充 `trading_plan.orders`
    - `as_of_date` 命中时优先读取同日 `history`
    - `history` 缺失时明确回退 `latest`，且 `input_sources` 暴露真实来源路径

- `tests/unit/test_review_case_pack_service.py`
  - 状态：已完成
  - 覆盖：
    - 聚合逻辑
    - schema 完整性
    - 缺失输入时 fail-closed（人话：明确说缺，不编结果）
    - `P1` 缺失时仍能形成最小案卷

- `tests/unit/test_scheduler_cognitive_tasks_wiring.py`
  - 状态：已完成
  - 覆盖：
    - `DataUpdateTaskType`
    - `_TASK_TYPE_PARAMS`
    - thin wrapper / mixin module / handler / DAG 注册
  - 人话：
    - 防止 service 写好了，但调度只接了一半，结果正式任务永远跑不到

- `tests/integration/test_cognitive_runtime_test_isolation.py`
  - 状态：已完成
  - 覆盖：
    - 测试态只允许写 `runtime_data/test/*`
    - 禁止覆盖正式 `runtime_data/*_last.json`
  - 人话：
    - 防止“测试一跑，把你平时看的正式 latest 快照污染了”

- `tests/unit/test_review_memory_service.py`
  - 状态：已完成
  - 覆盖：
    - 长期记忆只读取 `review_case_pack`
    - `source_lane_priority_order / research_candidate_pattern_count`
    - replay-only 样本必须标记为研究候选
    - 缺案卷时 `write=True` 仍写 `last + history`
    - 不得偷偷读取 `offline_eval / promotion_evidence / paper_feedback`

- `tests/unit/test_strategy_quality_service.py`
  - 状态：已完成
  - 覆盖：
    - 策略质量只读取 `review_case_pack`
    - `source_lane_priority_order / research_candidate_issue_count`
    - backfill-only 样本必须标记为研究候选
    - 缺案卷时 `write=True` 仍写 `last + history`
    - 不得偷偷读取 `offline_eval / promotion_evidence / paper_feedback`

- `tests/unit/test_trading_plan_page_cognitive_readout.py`
  - 状态：已完成
  - 覆盖：
    - 交易计划页 view model 按日期优先读取 `history`
    - `history` 缺失时回退 `latest`
    - 人话展示文案固定
    - 空态不拼假标题 / 假来源

- `tests/unit/test_system_overview_cognitive_readout.py`
  - 状态：已完成
  - 覆盖：
    - 系统总览页认知摘要的人话文案固定
    - `memory / quality / cloud` 路径透出稳定
    - 空态不拼假提醒 / 假建议 / 假来源

- `tests/unit/test_promotion_review_cognitive_readout.py`
  - 状态：已完成
  - 覆盖：
    - 晋升审核页按 `window_end` 优先读取同日 `history`
    - `history` 缺失时回退 `latest`
    - 案卷 / 记忆 / 质量 / 云端路径透出稳定
    - 空态不拼假案卷摘要 / 假建议 / 假来源

- `tests/unit/test_cognitive_review_smoke_cli.py`
  - 状态：已完成
  - 覆盖：
    - 默认只写 `runtime_data/test/*`
    - 固定调用顺序：`regime -> case_pack -> review_memory -> strategy_quality -> brief`
    - `backfill/replay` 必须打印“研究候选”
    - CLI 必须明确提示“测试态不得冒充正式财富”

- `tests/unit/test_build_cloud_review_payload_cli.py`
  - 状态：已完成
  - 覆盖：
    - 默认读取正式 `runtime_data`、默认写 `runtime_data/test`
    - 缺必需输入时返回非零
    - 输入根目录不是正式 `runtime_data` 时，CLI 必须明确提示“仅适合临时验证”
    - CLI 必须明确提示“输出不得冒充正式财富”

- `tests/unit/test_materialize_cloud_review_result_cli.py`
  - 状态：已完成
  - 覆盖：
    - 默认 payload / output 根目录口径
    - 非法云端返回结果时返回非零
    - CLI 必须明确提示 `read_only=true formal_publish=false`
    - CLI 必须明确提示“不能直接冒充正式云端结论”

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
  - 当前真实入口已经修正到 `tools/diagnostics/weekly_governance_review.py`
  - 当前主要风险不再是“入口还没修”，而是后续有人把文档/命令又改回旧路径
  - 后续需要：
    - 继续保留 `tests/unit/test_cognitive_layer_contracts.py` 这类边界测试
    - 新增认知层任务时，同步检查 Makefile / README / 契约是否仍与真实入口一致

- scheduler 接线风险
  - 当前新增任务接线牵涉文件多
  - 若没有独立 wiring test，最容易出现“service 能跑、调度跑不到”或“只注册了一半”的问题

- memory 写入风险
  - 若后续让 `paper/backfill/replay` 绕过 `review_case_pack` 直接写 memory，会立刻形成第二条经验链
  - 必须用契约 + 测试锁定“memory 只吃 case pack”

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

- 候选 4：治理入口相关旧认知
  - 状态：已完成修正，不再作为待清理代码项
  - 当前重点：
    - 保持 `Makefile / README / PROJECT_CONTRACTS / fix-new-3 / 测试` 的入口描述一致
  - 注意：
    - 这里后续主要是“防回退”
    - 不是“继续寻找一个已不存在的旧入口去修”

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

- 当前已经进入主线、不要误删 1
  - `review_memory / strategy_quality`
  - 理由：这是轻量长期记忆层，已经承接“复盘后能留下什么可复用经验”的核心价值，不属于后置观察项

- 保留但后置 2
  - `P1b LLM 自然语言简报`
  - 理由：有真实业务价值，但依赖本地结构化简报先稳定；当前只保留展示边界，不进实施

- 保留但后置 3
  - `P3 云端只读归因`
  - 理由：复杂归因是高价值能力，但必须建立在统一复盘案卷之上；当前只保留本地壳层与契约，不做真正触网

- 保留观察，不进当前主线 4
  - `P4 重型 pattern memory / 自动经验写回 / 自动改参`
  - 理由：它对“积累式提升”有潜在价值，但一旦抢跑，最容易长出第二套经验链和第二套调参逻辑

- 保留观察，不进当前主线 5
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

### 13.15 长期记忆与积累式提升（高价值，但当前只做轻量闭环）

- 结论
  - 你这个提醒是对的：如果只有复盘、没有可复用的长期记忆，项目很难形成“越跑越会做”的积累式提升
  - 当前主线已经落地轻量长期记忆：`review_memory / strategy_quality`，并且已锁定 `review_case_pack` 为唯一上游
  - 当前还没有开始的，是更重的 `pattern memory / 自动经验写回 / 自动改参`；这些不能因为“长期有价值”就提前抢跑
  - `P4` 的正式价值定位，是“给人和 AI 更多可复用线索与提醒”，不是“让系统自动调参”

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
    - 当前落地方式：优先通过 `review_case_pack -> review_memory_history/*` 这条链承接
    - 来源：
      - 真实周度/真实交易复盘
      - `paper` 纸面交易复盘
      - `backfill/replay` 历史回放复盘
  - 第二层：`pattern memory`
    - 人话：重复出现、值得长期提醒的模式
    - 当前定位：只保留概念边界，不进入本轮实施
    - 强约束：只允许从多次 case memory 累积，不允许单次复盘直接晋升
  - 第三层：`strategy quality tracker`
    - 人话：统计最近一段时间系统最常犯的错误，而不是只看单次 lesson
    - 当前落地方式：`strategy_quality_last/history`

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
  - `P3 cloud_review` 可以增强 lesson 质量，但不是必须前置，且当前不进实施
  - `P1 brief` 负责把活跃经验提醒展示给人
  - 当前正式链路应是：
    - `P2 facts -> review_memory / strategy_quality -> P1/P2 展示`
  - 后续若真的进入重型长期记忆，才允许扩成：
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
  - 当前允许的正式落地方式
    - 只进入 `experience_warnings`
    - 只作为人看、AI看、复盘看时的提醒
    - 不进入自动打分/自动改参/自动改计划
  - 若未来真要影响正式行为
    - 必须走人工确认或发布级收口
    - 必须先补专门契约与保护测试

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

### 13.16 P4-lite 推荐实施方案（只读增强版，和当前主链直接融合）

- 结论
  - 若后续要继续增强长期记忆，我支持只做 `P4-lite`，不做重型 `P4`
  - `P4-lite` 的推荐范围只包含：
    - 内容 1：`pattern memory` 的只读增强
    - 内容 2：经验晋升状态的只读增强
  - 不包含：
    - 内容 3：经验写回正式行为
    - 内容 4：自动调参 / 自动改计划 / 自动改 trader 配置
  - 当前完成状态：
    - 内容 1：已完成
    - 内容 2：已完成（只读提醒口径）
    - 内容 3：明确不启动
    - 内容 4：明确不启动

- 现状核对（已按真实代码确认）
  - 当前并不是“完全没有 pattern memory”
  - `review_memory_last.json` 已经稳定包含：
    - `case_memory_recent`
    - `pattern_memory`
    - `active_experience_warnings`
    - `summary.research_candidate_pattern_count`
  - 当前 `pattern_memory[*]` 已有字段：
    - `code`
    - `summary`
    - `hit_count`
    - `weighted_hit_score`
    - `source_lanes`
    - `dominant_source_lane`
    - `research_candidate`
    - `last_hit_date`
    - `scope_preview`
    - `recent_case_ids`
    - `recent_evidence_preview`
  - 当前 `strategy_quality_last.json` 已经稳定包含：
    - `summary.primary_focus_code`
    - `summary.primary_focus_summary`
    - `top_issue_codes`
    - `source_lane_quality`
    - `recent_case_digest`
  - 当前 UI / 读板层已经稳定消费：
    - `active_experience_warnings`
    - `strategy_quality.summary`
    - `history -> latest` 回退路径
  - 当前云端输入链也已经能直接拿到：
    - `review_case_pack`
    - `review_memory`
    - `strategy_quality`
  - 结论：
    - 内容 1 已有“轻量版底座”
    - 真正还没开始的，主要是内容 2：经验晋升状态的明确口径

- 推荐方案（最省心）
  - 原则：不新建第二套长期记忆 SSOT
  - 推荐做法：
    - 继续以 `review_case_pack -> review_memory / strategy_quality` 为唯一主链
    - 只增强 `review_memory_last.json` 内部字段
    - `strategy_quality_last.json` 只补最小配套统计，不承载第二套晋升逻辑
  - 人话：
    - 不是再造一个“pattern_memory 系统”
    - 而是把当前 `review_memory` 做得更适合长期复盘、AI 分析和云端只读参考

- 备选方案（更强但更复杂）
  - 单独新增 `pattern_memory_catalog_last.json` / `promotion_state_last.json`
  - 不推荐原因：
    - 很容易长出第二套正式事实链
    - UI / 云端 / AI 入口都要重新适配
    - 维护成本更高，且当前业务价值未证明值得这么重

- 推荐扩展点（内容 1：pattern memory 只读增强）
  - 继续沿用 `review_memory.pattern_memory[*]`
  - 建议后续只补以下字段：
    - `first_hit_date`
      - 人话：这类模式第一次出现是什么时候
    - `real_hit_count`
      - 人话：真实样本里命中过几次
    - `paper_hit_count`
      - 人话：纸面样本里命中过几次
    - `research_hit_count`
      - 人话：`backfill/replay` 里命中过几次
    - `evidence_strength`
      - 人话：这条模式当前证据强不强
      - 推荐口径：
        - `research_only`
        - `paper_supported`
        - `real_supported`
    - `promotion_status`
      - 人话：这条经验当前属于“观察中”还是“已可长期提醒”
  - 强约束：
    - 这些字段只能从现有 `review_case_pack_history` 聚合得到
    - 不能新增旁路输入
    - 不能直接改变 `active_experience_warnings` 的展示口径，除非补测试并再次确认

- 推荐扩展点（内容 2：经验晋升状态只读增强）
  - 目标不是“自动升级成行为规则”
  - 目标只是让人和 AI 更容易判断：
    - 哪条经验只是研究候选
    - 哪条经验已经有 `paper` 支撑
    - 哪条经验已经有 `real` 支撑
    - 哪条经验值得长期关注
  - 最小推荐状态集：
    - `candidate`
      - 人话：候选经验；目前还只是观察对象
    - `paper_validated`
      - 人话：纸面验证支持，值得继续关注
    - `real_validated`
      - 人话：已有真实样本支持，可信度更高
    - `promoted_warning`
      - 人话：已值得作为长期提醒展示给人和 AI
  - 最小推荐晋升原则（只读，不自动写回行为）
    - `research_only` -> 保持 `candidate`
    - 有 `paper` 且不与 `real` 冲突 -> 可进 `paper_validated`
    - 有 `real` 支撑 -> 可进 `real_validated`
    - 只有当证据足够稳定时，才允许标成 `promoted_warning`
  - 当前阶段禁止事项：
    - 禁止因为 `promotion_status` 变化，就自动改计划
    - 禁止自动改参数
    - 禁止自动改 trader 配置

- 为什么这套方案和当前项目最融合
  - 直接复用当前稳定服务：
    - `zservices/preflight/review_memory_service.py`
    - `zservices/preflight/strategy_quality_service.py`
    - `zservices/preflight/cloud_review_payload_service.py`
  - 直接复用当前稳定页面消费口径：
    - `trading_plan_page`
    - `system_overview_page`
    - `promotion_review_page`
  - 直接复用当前稳定测试护栏：
    - `tests/unit/test_review_memory_service.py`
    - `tests/unit/test_strategy_quality_service.py`
    - `tests/unit/test_trading_plan_page_cognitive_readout.py`
    - `tests/unit/test_system_overview_cognitive_readout.py`
    - `tests/unit/test_promotion_review_cognitive_readout.py`
    - `tests/unit/test_cognitive_layer_contracts.py`
  - 直接复用当前云端输入链：
    - `build_cloud_review_payload.py` 现在就会打包整个 `review_memory / strategy_quality`
    - 人话：只要字段长在这两个正式产物里，云端 AI 将来自然能看见，无需重做输入拼装

- 推荐实施顺序（当前真实状态）
  - 第 1 步：只增强 `review_memory.pattern_memory[*]` 字段（状态：已完成）
  - 第 2 步：补 `promotion_status / evidence_strength` 的只读口径（状态：已完成）
  - 第 3 步：补最小测试保护（状态：已完成）
  - 第 4 步：确认 `build_cloud_review_payload.py` 自动带上这些新增字段（状态：已完成）
  - 第 5 步：若业务上确有需要，再考虑 UI 追加“模式/晋升状态”小块显示（状态：未启动，不建议抢跑）
  - 停止条件：
    - 一旦设计开始要求“自动改参数 / 自动改计划 / 自动改 trader”
    - 立即停止，视为越过当前方案边界

- 推荐测试清单（当前已落地）
  - `tests/unit/test_review_memory_service.py`
    - 已新增：
      - `promotion_status`
      - `evidence_strength`
      - `real_hit_count / paper_hit_count / research_hit_count`
  - `tests/unit/test_cloud_review_payload_service.py`
    - 已新增：
      - payload 自动包含增强后的 `review_memory` 字段
  - `tests/unit/test_cognitive_layer_contracts.py`
    - 已新增：
      - README / 契约文档必须保留新增长期记忆字段与状态集合
  - `tests/unit/test_trading_plan_page_cognitive_readout.py`
    - 当前无需追加；现有回归已验证页面未被破坏
  - `tests/unit/test_system_overview_cognitive_readout.py`
    - 当前无需追加；现有回归已验证页面未被破坏
  - `tests/unit/test_promotion_review_cognitive_readout.py`
    - 当前无需追加；现有回归已验证页面未被破坏

- 复杂性 / 收益比评估
  - 内容 1：pattern memory 只读增强
    - 复杂性：中
    - 业务收益：高

### 13.17 统一评价主链与解释资产的关系（后续收口时必须遵守）

- 结论
  - 当前项目已经存在：
    - 正式业务评估主链
    - 训练 / 研究解释资产
    - 认知层长期记忆资产
  - 这三类东西彼此有关，但不能强行合并成同一套报告
  - 后续正确方向是“统一入口与索引”，不是“统一成一锅”

- 当前三层真实分工
  - 第 1 层：正式业务评估主链
    - 代表：
      - `runtime_data/trading_plan_offline_eval_last.json`
      - `runtime_data/promotion_evidence_last.json`
      - `runtime_data/weekly_governance_review_last.json`
    - 负责回答：
      - 当前计划相对基线是否更赚钱
      - 是否值得晋级 / 继续投入
  - 第 2 层：训练 / 研究解释资产
    - 代表：
      - `runtime_data/tmp/rl_training_homogeneity_last.json`
      - `runtime_data/tmp/rl_learning_fields_shadow_report_last.json`
      - `runtime_data/score_return_calibration_last.json`
      - `runtime_data/position_sizing_posterior_last.json`
      - `runtime_data/paper_trading_last.json`
      - `runtime_data/paper_trading_feedback_last.json`
    - 负责回答：
      - 为什么这个 trader 练成这样
      - 风格是否塌缩
      - 某些参数/动作/特征是否值得继续研究
  - 第 3 层：认知层复盘与长期记忆
    - 代表：
      - `runtime_data/review/review_case_pack_last.json`
      - `runtime_data/review/review_memory_last.json`
      - `runtime_data/review/strategy_quality_last.json`
      - `runtime_data/review/cloud_review_last.json`
    - 负责回答：
      - 这次到底发生了什么
      - 最近重复错什么
      - 哪类经验值得长期提醒

- 当前真实代码关系（已核对，不是猜测）
  - `review_case_pack_service.py` 当前已经直接聚合：
    - `trading_plan_default`
    - `trading_plan_brief_last`
    - `market_env_regime_similarity_last`
    - `trading_plan_offline_eval_last`
    - `promotion_evidence_last`
    - `paper_trading_feedback_last`
    - `weekly_governance_review_last`
  - `review_memory_service.py` / `strategy_quality_service.py` 当前只读取：
    - `review_case_pack_last`
    - `review_case_pack_history`
  - 这意味着：
    - `paper_feedback` 当前已经通过统一案卷进入长期记忆主链
    - `offline_eval / promotion_evidence / weekly_governance` 当前也已经通过统一案卷进入长期记忆主链
    - `review_memory / strategy_quality` 没有绕回去自己再读这些上游文件，当前主链是干净的
  - 当前尚未直接进入 `review_case_pack` 的训练解释资产：
    - `rl_training_homogeneity`
    - `rl_learning_fields_shadow_report`
    - `score_return_calibration`
    - `position_sizing_posterior`
    - `paper_trading_last`
  - 当前这些资产的正确定位是：
    - 开发调参 / AI 研究解释输入
    - 不是正式长期记忆直写入口
  - 若后续确有需要，允许它们以“只读引用附录”方式进入 `review_case_pack`
    - 允许内容：
      - 资产路径
      - 时间窗口 / as_of_date
      - 资产用途说明
    - 不允许内容：
      - 训练解释资产直接改写 `local_hypothesis_candidates`
      - 训练解释资产直接改写长期记忆结论

- 为什么它们不能简单合并
  - 正式业务评估主链，回答的是“值不值得信、值不值得放行”
  - 训练解释资产，回答的是“为什么会这样、下一步研究什么”
  - 认知层资产，回答的是“最近重复什么、什么值得长期记住”
  - 如果把三层强行揉在一个大报告里：
    - AI 更容易误把训练线索当正式结论
    - 人更容易误把复盘提醒当晋级证据
    - 后续项目会重新长出第二套平行评估链

- 当前可确认的重复风险
  - 风险 1：训练解释资产入口偏散
    - 现在分散在 `runtime_data/tmp/*`、CLI 摘要、单独 JSON
    - 后续 AI 容易漏看，或者每次靠经验自己拼
  - 风险 2：部分治理/评审类产物都在回答“是否值得继续投入”
    - `promotion_evidence`
    - `weekly_governance_review`
    - 这两者不完全重复，但若没有统一入口，容易被误读成两套平行结论
  - 风险 3：纸面交易与 RL 训练线索未来若不收口
    - 很容易各自产生“经验总结”，最后和 `review_memory` 平行生长

- 当前不应误判为“无意义重复”的关系
  - `paper_trading_feedback_last.json`
    - 当前已经是 `review_case_pack` 的合法上游之一
    - 不需要再为它单独造一套“paper_memory”
  - `paper_trading_last.json`
    - 当前更像纸面交易事实明细
    - 不应直接进入长期记忆主链
    - 更合适继续作为 `paper_feedback` 的上游事实
  - `rl_training_homogeneity / rl_learning_fields_shadow_report`
    - 当前更像训练解释器
    - 不应直接进入 `review_case_pack`
    - 否则会把“训练研究结论”误写成“复盘长期记忆结论”

- 推荐收口方式（最省心）
  - 不重算、不合并大报告
  - 只统一：
    - 入口索引
    - 阅读顺序
    - 与正式主链的关系解释
  - 推荐下一阶段新增一个轻量索引概念：
    - `evaluation_asset_manifest`
    - 作用：
      - 告诉人和 AI：
        - 正式赚钱结论看哪几份
        - 训练解释看哪几份
        - 长期记忆看哪几份
      - 不重新计算任何指标
      - 不新增第二套事实源
  - 当前完成状态：
    - `tools/diagnostics/build_evaluation_asset_manifest.py`：已完成
    - `runtime_data/test/evaluation/evaluation_asset_manifest_last.json`：已落地
    - 该入口当前定位：只读索引清单，不是正式评估结论
    - 问题卡片已支持继续指向 `review_case_pack.governance_summary.analysis_appendix_references`
    - 问题卡片已补“先看什么 / 再看什么 / 为什么这样看”的解释顺序，进一步防止把训练研究线索误判成正式赚钱结论
  - 后续若继续收口，推荐顺序：
    - 第 1 步：继续只做索引和阅读顺序统一
    - 第 2 步：若确有必要，再给 `review_case_pack` 增加“哪些训练解释资产与本案卷相关”的只读引用字段
    - 第 3 步：只有当训练解释资产具备明确时间窗口、明确上游事实、明确对照关系后，才允许评估是否进入案卷的可引用附录
  - 当前明确不建议：
    - 把 `runtime_data/tmp/*` 的训练解释文件直接并入 `review_case_pack.local_hypothesis_candidates`
    - 把 `paper_trading_last.json` 直接当长期记忆输入，而绕过 `paper_trading_feedback_last.json`

- 明确不推荐的做法
  - 把 `offline_eval / promotion_evidence / review_memory / homogeneity / learning_fields_shadow` 合并成一个大 JSON
  - 让训练解释工具直接给出“晋级/上线”正式结论
  - 让认知层服务自己重新读训练 manifest 计算另一套训练评价
  - 让 `paper_trading_feedback` 直接绕过 `review_case_pack` 写进长期记忆
    - 推荐度：高
  - 内容 2：经验晋升状态只读增强
    - 复杂性：中等偏上
    - 业务收益：中高
    - 推荐度：高（但必须轻量）
  - 内容 3：经验写回行为
    - 复杂性：高
    - 业务收益：低确定性
    - 推荐度：低，不建议
  - 内容 4：自动调参 / 自动行为闭环
    - 复杂性：极高
    - 业务收益：当前负收益风险更高
    - 推荐度：明确不建议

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
  - 云端只读归因：`runtime_data/review/cloud_review_last.json`

- 建议固定认知层 / 云端只读命令顺序
  - 第 1 步：补齐本地测试态认知层产物
    - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/cognitive_review_smoke.py --skip-regime"`
  - 第 2 步：生成认知资产固定清单，先让人或 AI 看清该读哪些正式财富
    - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_cognitive_asset_manifest.py"`
    - 输出：`runtime_data/test/review/cognitive_asset_manifest_last.json`
    - 定位：只读索引清单，不是正式交易事实
  - 第 3 步：打包给云端 AI / 新窗口的稳定输入
    - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_cloud_review_payload.py --input-root runtime_data/test"`
  - 第 4 步：外部系统返回结果后，本地验收并落盘
    - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/materialize_cloud_review_result.py --response-json /tmp/cloud_review_response.json --payload-json runtime_data/test/review/cloud_review_payload_last.json"`
  - 第 5 步：真正触网的桥接层保持项目外置
    - 桥接层实现不限定 API / CLI
    - 若未来环境证明稳定，可由外部系统选择正式 API，或选择 `codex exec` / `claude -p` 这类非交互 CLI
    - 但项目主链只认：`payload -> 结构化 JSON -> materialize`
    - 不把人工登录、CLI 续期、供应商差异写进正式 scheduler 契约

- 建议固定解释顺序
  - 先看：
    - `review_case_pack`
    - `review_memory`
    - `strategy_quality`
  - 再看：
    - `cloud_review`
  - 原因：
    - 本地正式事实先回答“发生了什么、最近在重复什么、最该修什么”
    - 云端只读归因再回答“如果让 AI 总结，最像哪个主因、建议先做什么”
  - 强约束：
    - 若云端结论和本地正式事实冲突，以本地正式事实为准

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
  - 若未来项目内直连正式 API，再从环境变量读取：
    - `ANTHROPIC_API_KEY`
    - `OPENAI_API_KEY`
  - 若未来继续走项目外桥接，则本项目不强绑任何特定 API key / CLI 登录方式
  - 需要 fallback / null client / guard
  - 无 API key 时必须 graceful degrade，而不是报错阻断本地认知层
  - 桥接层实现不限定 API / CLI，但项目主链固定只接文件契约与结构化结果契约

- 当前为什么只保留到这个粒度
  - 因为现在最关键的是先把本地产物做稳
  - 但如果连这些边界都不写，后面做 `P1b/P3/P4` 时又容易一人一套实现，重新脑裂
  - 本轮已额外落地一个“非触网前置件”：
    - `tools/diagnostics/build_cloud_review_payload.py`
    - 作用：稳定打包本地正式只读事实，供云端 AI / 新窗口复盘分析使用
    - 边界：不触网、不依赖 API key、不替代未来真正的 `ILLMClient`
  - 本轮继续补齐一个高价值前置件：
    - `config/prompts/cloud_review_reasoning_v1.json`
    - 作用：固定“怎么问云端 AI 才不会跑偏”的最小提示词契约
    - 边界：仍然只是本地模板，不等于真实云端客户端
  - 关于审计 / 费用控制
    - 当前项目内不作为实现前置
    - 边界前提：由外部系统负责；本项目只负责事实与提示词契约稳定

## 14）高必要性优化项（本轮复审新增）

- 高必要性 1：修正治理入口文档与命令
  - 我们想做什么（目标）
    - 继续保持 `Makefile`、README、fix 文档、测试里的周治理入口都统一到真实入口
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

- 高必要性 5：P0 必须冻结相似度口径元信息
  - 我们想做什么（目标）
    - 在 `market_env_regime_similarity_last.json` 中写清 `feature_profile / feature_names / model_feature_count / scaler_source / feature_source_version`
  - 为什么要做（贴近炒股赚钱）
    - 否则以后 market env 模型一升级，你看到“今天像哪天”的结果可能已经换了口径，却很难第一时间发现
  - 做完如何判断有没有用（验收）
    - 任一相似环境结果都能追溯“按哪套 12 维特征、哪份 scaler 算的”

- 高必要性 6：Stage 1 明确“service/test 先，scheduler 后”
  - 我们想做什么（目标）
    - 避免还没稳定 schema 和输出时，就提前改一大片调度接线
  - 为什么要做（贴近炒股赚钱）
    - 这样更快拿到最小可验证结果，也更不容易因为调度层改动过大而拖慢真正有业务价值的功能落地
  - 做完如何判断有没有用（验收）
    - 每个新服务都能先在容器内直跑出稳定 JSON，再进入 scheduler

- 高必要性 7：长期记忆只允许吃 `review_case_pack`
  - 我们想做什么（目标）
    - 锁死 memory 的唯一上游，防止后续 `real/paper/backfill/replay` 各自直写 memory
  - 为什么要做（贴近炒股赚钱）
    - 经验积累如果不能统一回放和对账，后续“为什么亏钱/为什么有效”的总结很快会互相打架
  - 做完如何判断有没有用（验收）
    - memory builder 只接受统一案卷 schema；任何 lane 都先转成 case pack 再进入记忆层

## 15）最终实施顺序与停止条件

- 当前阶段结论
  - `Stage 1` 停止条件：已满足
  - `Stage 2` 停止条件：已满足
  - 当前默认推进策略：
    - 不继续扩展 `Stage 3`
    - 优先进入“使用 / 复盘 / 观察真实业务价值”的稳定期

- Stage 1 顺序
  - Phase A 文档与契约收口
  - P0 service/schema/unit-test
  - P0 scheduler 接线
  - P1 service/schema/unit-test
  - P1 scheduler 接线

- Stage 2 顺序
  - P2 service/schema/unit-test
  - P2 scheduler 接线（若确有必要）
  - 轻量长期记忆与质量趋势校验
  - UI / CLI / 简报 的来源路径透明性校验

- Stage 3 顺序
  - 默认不启动
  - 只有在 Stage 1/2 真实稳定、且用户再次明确确认后，才允许按顺序评估：
    - P1b
    - P3

- Stage 3 启动红线
  - 禁止先做真正触网，再补本地契约
  - 禁止先做新 UI 页面，再回头补正式产物
  - 禁止把 `runtime_data/test/*` 的测试态结果写成正式财富
  - 禁止让 `P1b/P3/P4` 长成第二套 SSOT（人话：第二套正式事实源）

- 停止条件
  - Stage 1 停止条件：
    - 相似环境结果和每日简报稳定产出
    - 且字段足够支持次日交易决策
    - 且已完成容器内 unit/contract/wiring/isolation 最小验证
  - Stage 2 停止条件：
    - 任一计划都能追溯到统一复盘案卷
    - `review_memory / strategy_quality` 已稳定写出 `last + history`
    - memory 上游唯一入口已明确为 `review_case_pack`
    - UI / CLI / 简报 均不会把测试态或 latest 回退伪装成正式同日产物
  - Stage 3 停止条件：
    - 云端或 LLM 不可用时不影响主链
    - 云端或 LLM 可用时只输出只读建议，不改正式行为
    - 没有新增第二套事实源、第二套经验链、第二套调参链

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
  - 禁止把 `runtime_data/test/*`、`history` 回退、`backfill/replay` 候选经验冒充成正式同日产物
  - 禁止自动改参、自动改计划、自动改 trader 配置，除非未来有单独契约、单独测试、单独确认
