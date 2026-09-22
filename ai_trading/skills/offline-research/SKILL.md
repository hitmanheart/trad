---
name: offline-research
description: Research an industry chain or a trading method for trad using point-in-time sources and local historical falsification. Use on demand to produce research candidates, never for daily A-track targets or automatic rule publication.
---

# Offline Research

文件路径：`ai_trading/skills/offline-research/SKILL.md`

文件职责：按需研究产业链或交易方法，形成可验证候选，不进入每日交易链。

## Choose one mode

- `industry-chain`：当问题是产业传导、BOM、供需瓶颈、A 股真实业务映射或候选发现时使用。
- `trading-method`：当问题是公开交易方法、博主或游资经验、适用市场状态、反例和验证设计时使用。

一次任务只选一个模式。两种模式共用证据分级、原始材料核验、本地点时验证和候选-only 边界，因此不拆成两套重复 skill。

## Shared workflow

1. 先写清业务问题、截至时间、研究范围和可推翻结论的反例。
2. 优先使用官方文件、公司公告、财报、交易所材料或可追溯原始内容；媒体摘要、搜索摘要、互动平台和二手转述只能作线索。每项关键事实记录来源、时间和证据等级。
3. 只读取 `trad` 自有点时数据验证价格、量能、资金、市场状态和后续结果；不得读取 `trading_system` 的股票池、账户、缓存、文档、运行产物或记忆。
4. 分开写事实、行业或方法推理、标的映射、反例、数据缺口和下一步前瞻验证。没有证据时明确保留未知。
5. 输出研究候选，不修改每日 A 轨目标、正式 F 轨、selector/RL、账户、规则或 skill。

## Industry-chain mode

- 拆出需求端、关键材料/设备/制造/服务、供给约束和利润池，不用扁平概念列表替代 BOM。
- 对每个 A 股映射核验主营占比、客户/订单/产能或财报兑现；政策方向、历史合作或概念归属不能证明订单和利润。
- 同时评估产业持续性、板块资金与个股位置。产业逻辑好不等于当前可买。
- 候选发现必须给进入观察的理由、否决条件和所需补证；不得直接加入每日 eligible universe。

## Trading-method mode

- 先取得可核验的原始材料。视频或直播方法不能用标题、评论、搜索摘要代替原始内容；无法核验时停止在“线索”层。
- 把方法拆成环境、触发、动作、退出、风险和不适用条件，避免只摘口号。
- 用当时可得的本地数据做反例优先的历史检查，明确样本、成本、幸存者偏差、未来泄漏和参数敏感性。
- 只提出可前瞻验证的候选。未经 F/A 账户结果、R RAW 动作归因或独立前瞻证据，不得写入 `trading_system.md` 的 `trial` 或 `active`。

## Output

输出至少包含：研究问题、截至时间、证据表、核心结论、反例、数据缺口、候选及否决条件、最小前瞻验证方案。结论不使用看似精确但未校准的主观概率；有历史同口径统计时，可明确写为经验频率并附样本和区间。
