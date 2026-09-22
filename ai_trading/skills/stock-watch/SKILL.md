---
name: stock-watch
description: Analyze non-held A-share watch candidates with point-in-time historical probabilities, price zones, and current external-event checks. Use for user-specified stocks, controlled AI discoveries, or stocks moved to watch after a full exit; not for holdings, orders, or automatic buys.
---

# Stock Watch

文件路径：`ai_trading/skills/stock-watch/SKILL.md`

文件职责：对非持仓关注股形成可复核的历史条件概率、价格观察线和事件有效性结论。

## Workflow

1. 先确认股票来自人工指定、已清仓关注或受控 AI discovery；持仓必须剔除，不能同时进入关注池。
2. 单次研究在 Docker `app` 中运行 `tools/show_ai_stock_watch.py`；日常批处理读取唯一 `ai_trading/runtime/watchlist/watchlist.json`，由统一 maintenance 调用 `tools/run_ai_stock_watch_maintenance.py`。使用 exact `as_of_date` 的 A 账户快照、项目交易日历、成本配置和本地股票日线；不得复制这些 SSOT。
3. 读取 H1/H5/H10/H20 的样本数、回退层级、费后收益、MFE、MAE、最大回撤及 Wilson 95% 区间。`insufficient_evidence` 就是数据结论，不得补概率。
4. 仅对会改变判断的事实，按需使用当前项目已允许的 Tushare MCP 或一次有界网页搜索核查逐票板块、资金、公告、减持、解禁、龙虎榜、新闻和政策；采用的事实必须保留 HTTPS 来源、证据时间和适用股票；未搜到不等于利空。
5. 重大利空会使既有价格线失效。把核实结果通过 `--event-state-json` 重新生成报告，不得只在叙述中覆盖确定性状态。
6. 输出观察区、试错区、右侧确认线、取消线和当日触线状态，并解释适用条件。触线只触发 AI/人工复核，始终不是买入指令。

## Boundaries

- 该 skill 是 research-only，不生成 selector、目标仓位、订单、成交、账户事件或正式交易计划，固定保持 `automatic_buy=false`。
- 不分析当前 A 账户持仓；持仓调整由 `trading-decision` 负责。
- 不读取、复制或写入 `G:/gp/trading_system` 的代码、skills、运行数据、记忆或产物。
- 默认只输出 stdout。单次留样仅写 `ai_trading/runtime/watchlist/adhoc/` 或 `ai_trading/test/`；canonical store 和 daily 只能由 maintenance 写，不得创建 latest/history/manifest。
- maintenance 每个正式交易日自动剔除当前持仓，并在前一交易日 exact A 账户快照可用时把刚完整清仓股票以 `exited` 来源加入关注池；人工或 AI discovery 只能通过显式 additions 输入加入。日期报告和 receipt 必须幂等，同日内容冲突不得覆盖。
- 自动任务省略 `--as-of-date`；入口只从正式交易日历、exact A 账户历史和日行情快照解析最新共同完整交易日。没有新就绪日期返回 `idle`，禁止按自然日猜测。
- 历史条件概率用于价格和状态研究，不是 AI alpha 证明；AI 是否改善交易仍以同窗 A-F 账户评价为准，A-R 只用于解释 AI 相对 RAW 改了哪些目标和订单。
