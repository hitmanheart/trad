---
name: independent-opportunity-research
description: Discover and evaluate opportunities beyond the trad selector universe with point-in-time local facts and bounded current external research. Produce a read-only paper plan; never write formal or A-track accounts, orders, registry, or daily decision artifacts.
---

# Independent Opportunity Research

文件路径：`ai_trading/skills/independent-opportunity-research/SKILL.md`

文件职责：作为 AI 业务线的一项独立研究能力，在不受 selector 候选池限制的前提下，利用 trad 本地事实和按需外部证据发现股票、判断市场与板块状态，并给出可审计的纸面买卖方案。该能力用于发现 selector 漏选、RL 未覆盖机会和改进交易体系；它不是新的业务 lane，也不单独进入 F/R/A 同窗归因。

## 与 F/R/A 的关系

- `F/R/A` 只比较 trad 内部同一 selector/RL、同一窗口、同一执行器下的正式、RAW 和 AI 修订结果。
- 本 skill 不是第四个正式席位或第三条业务线，也不是 F/R/A 的有效样本；不使用新的 lane 标签。
- 本 skill 可以引用 F/R/A 的公开输入作对照，但不得改写它们的候选、目标、账户或评价；其收益只能作为独立纸面研究或严格 PIT 回放的单独结果。
- 独立研究结论不能直接进入 A 轨。若未来要纳入 A，必须先经过独立 PIT/前瞻验证，再由人工审核改变相应 skill 或交易体系规则。

## 工作模式

### 当日机会扫描

1. 读取 decision cutoff 前可用的 trad 本地行情、指数、市场广度、板块、资金、股票基本资料、股性/结构和只读账户事实；不得读取其他项目运行产物。
2. 先用本地宽数据形成候选，再由 AI 从全市场或指定主题中筛出不超过 20 个深研标的。selector Top20 只是参照，不是边界；不得为了凑数强行选股。
3. 对最终不超过 8 个标的调用允许的 MCP/WebSearch，核验板块传导、资金、公告、减持/增发、订单、政策和相关新闻。每项事实必须有 HTTPS 来源、发布时间、抓取时间、时区和适用标的。
4. 独立判断市场环境、强弱板块、隔夜海外映射和风险状态，再逐股判断 `buy/add/hold/reduce/sell/observe/avoid`。
5. 输出纸面组合时给出目标动作、仓位上限或区间、参考价格区间、失效条件、证据引用和未知项；不得给出未经历史校准的主观精确概率，不得把目标写成已成交。

### 问题驱动深研

用于人工指定股票、旧持仓、selector 漏选、重大事件或交易方法验证。范围可以缩小，但必须明确截至时间、可推翻结论的反例和最小验证窗口；不得变成无目的全市场长篇扫描。

## 事实与判断纪律

输出分成五类，禁止混写：`facts`（点时事实及来源）、`inference`（由事实推导的判断）、`action`（纸面动作）、`invalidation`（失效/降级条件）、`unknowns`（缺失、冲突或无法核验）。

历史分析只能使用不晚于决策日的本地快照和已归档外部材料。当前互联网结果可用于当日决策，但不得回填历史日；没有历史外部材料时标记 `external_evidence_status=partial/unavailable`，不能把搜索不到当作利空。

## 组合和落盘约束

- 不设固定 H2/H3/H5 持有期。动作由价格结构、股性、市场/板块状态、资金、事件和组合风险共同决定，下一交易日重新评估。
- 任何单票仓位必须有最大风险、止损/失效线、退出触发和替代动作；无法给出这些条件时只允许 `observe`。
- 允许发现不在 selector 候选池的股票，但不得绕过交易日历、停牌/流动性、涨跌停、T+1、资金和组合集中度等既有确定性约束。
- 结果只写入 `ai_trading/runtime/independent_research/` 下的独立日期目录或独立 replay 根；不写 `runtime_data/accounting`、正式计划、A/R 账户、订单、selector/RL registry、latest/history/manifest。

## 最小输出契约

每次输出至少包含：`research_id`、`as_of`、`decision_cutoff`、`mode`（`daily_scan` 或 `deep_research`）；本地输入文件及 hash；外部证据清单及来源时间；市场状态和板块摘要；候选代码、动作、参考价格区间、风险上限、失效条件、证据引用和未知项；组合总风险摘要；`status`（`valid`、`partial`、`rejected`）；`formal_use_allowed=false`、`account_write=false`、`order_write=false`。

只有在同一研究身份下完成严格 PIT walk-forward、统一 T+1 执行器和独立 replay 账户后，才可评价历史收益；单次建议、网络搜索结果或 AI 自评不能证明盈利能力。

## 禁止事项

- 不读取或写入 `G:/gp/trading_system` 的任何运行数据、账户、文档或缓存。
- 不把独立候选塞入 `stock-discovery` 的 rank 21–28 边界，不修改 selector/RL，不创建第五席。
- 不创建第二个账户、撮合器、执行器、交易日历或自动规则发布链。
- 不因一次亏损自动修改 skill/规则；改进必须交给 `performance-retro` 或人工审核。
