<!--
文件路径：docs/architecture/COGNITIVE_LAYER_ENTRY_ARCHIVE.md
文件名：COGNITIVE_LAYER_ENTRY_ARCHIVE.md
文件职责：作为 trad 项目认知层增强的极短归档入口，统一说明当前正式主线、固定阅读顺序、关键产物入口与冻结边界。
-->

# 认知层总入口归档

## 0）结论小结

- 我们想做什么（目标）
  - 把认知层相关主线压成一份极短总入口，让新人和新 AI 先知道当前正式主线已经做到哪、固定先看什么、哪些边界不能越。

- 为什么要做（贴近炒股赚钱）
  - 如果总入口太长、又混着大量已完成或低价值后续想法，后面的人很容易把注意力从“今天该先看什么证据、该先修什么”带偏，直接拖慢赚钱能力改进。

- 做完如何判断有没有用（验收）
  - 新人只看 `README.md -> PROJECT_CONTRACTS.md -> 本文`，就能说清：
    - 当前认知层正式主线是什么
    - 固定先看哪几份事实
    - 云端只读归因当前属于什么边界
    - 后续若要扩展，应该去哪个专项归档，而不是在这里继续堆待办

## 1）当前定位

- 当前状态
  - `Stage 1 / Stage 2`：已完成
  - `Stage 3`：默认不启动，只保留边界
  - 本文不再记录未完成工作项清单

- 当前角色
  - 认知层总入口
  - 新人 / 新 AI 固定先读第 3 份文档
  - 不替代 `README.md` 与 `docs/architecture/PROJECT_CONTRACTS.md`

## 2）固定阅读顺序

- 固定先读
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/COGNITIVE_LAYER_ENTRY_ARCHIVE.md`

- 固定先看 6 份事实
  - `runtime_data/market_env_regime_similarity_last.json`
  - `runtime_data/trading_plan_brief_last.json`
  - `runtime_data/review/review_case_pack_last.json`
  - `runtime_data/review/review_memory_last.json`
  - `runtime_data/review/strategy_quality_last.json`
  - `runtime_data/review/cloud_review_last.json`

- 固定理解顺序
  - 先看相似环境与简报，理解“明天怎么打”
  - 再看案卷、长期记忆、质量趋势，理解“这次为什么对/错”
  - 最后再看云端只读归因，补“如果让外部 AI 总结，最像哪个主因”

## 3）当前正式主线

- 已完成能力
  - `P0`：历史相似环境检索
  - `P1`：每日策略简报（本地结构化）
  - `P2`：复盘案卷 + 轻量长期记忆 + 质量趋势

- 正式边界
  - 认知层只读复用现有 SSOT（单一事实源，人话：正式事实只认一套）
  - 不重算正式收益结论
  - 不自动改正式交易计划 / 参数 / 晋级结果
  - 不允许长出第二套评估中心

## 4）专项入口

- 云端只读归因
  - 当前专项归档：`docs/architecture/CLOUD_REVIEW_AUTOMATION_ARCHIVE.md`
  - 当前边界：只读、可补充解释、不自动改主链
  - 历史 `P3` 相关实现与决策，统一按该归档理解，不再回到本文继续展开待办

- ICIR / 选股质量证据层
  - 当前专项归档：`docs/architecture/STOCK_SELECTION_QUALITY_ICIR_ARCHIVE.md`
  - 当前边界：解释上游选股质量，不替代 `offline_eval`

- 工具总入口
  - `tools/readme-tools.md`

## 5）冻结边界

- 默认不在本文继续推进
  - `P1b` 自然语言简报
  - 更重的经验写回
  - 自动调参 / 自动行为闭环
  - 新建第二套 LLM / 认知 / 评估基础设施

- 若未来要重开
  - 必须先更新 `README.md / PROJECT_CONTRACTS.md`
  - 必须明确只读边界、输入来源、输出落盘位置
  - 必须单独立项，不在本文继续追加长待办
