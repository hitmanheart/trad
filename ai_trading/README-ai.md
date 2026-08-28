# AI Trading Workspace

文件路径：`ai_trading/README-ai.md`

文件职责：作为 trad 项目 AI 研究分支的唯一导航，说明业务目标、职责边界、skills、运行目录、评价闭环和运维入口。

## 1. 业务目标与非目标

目标是让云端 AI 直接参与研究组合决策，同时复用 trad 已有的点时数据、四席风格、风控、执行、账户和评价能力。AI 分支必须回答两个问题：AI 是否真正改变了可执行操作，以及这些改变是否改善收益、回撤和稳定性。

本分支不是第二套正式交易系统，不替换或回写正式 F 轨，不重训 selector/RL，不新增撮合器、账户、收益算法或交易日历。AI 输出在获得成熟前瞻证据和用户再次授权前始终是 research-only。

## 2. F/R/A 人话定义

- `F`（Formal）：现行正式 selector、RL 和下游业务形成的正式计划与正式模拟账户事实。
- `R`（RAW）：复用同一 selector/RL 的完整原始策略目标，但不经过 AI 修订的隔离研究对照。
- `A`（AI）：在 R 的同日 RAW、本地事实、隔离账户和盘前外部证据上，由 AI 修订后的隔离研究组合。
- 主业务比较是 `A-F`，回答 AI 分支整体是否优于现行正式流程。
- `A-R` 只归因 AI 覆盖 RAW 的增量，`F-R` 只解释现行下游相对 RAW 做了什么；两者不是新的正式冠军口径。

## 3. 当前 skills 与关系

- `skills/market-research/`：盘前有界取证。消费冻结本地事实，按需调用 trad 自有 Tushare MCP 和 WebSearch，补充市场、板块、资金、公告、新闻、政策和隔夜传导证据；不生成仓位。
- `skills/trading-decision/`：四席研究组合裁决。只消费 compact request 和同次调用冻结的外部证据，形成 A 轨目标；不抓取数据、不写账户、不下单。
- `skills/performance-retro/`：同窗 F/R/A 后验治理。只在成熟检查点归因收益、回撤、换手、暴露、fallback 和实际修改，提出规则或 skill 修订候选；不参与每日决策，不自动发布规则。
- `system/trading_system.md`：trad AI 交易体系唯一规则 SSOT。保存经审核的候选、试用、生效、降级和退役规则；skill 只保存方法，不复制规则正文。

关系固定为：

```text
market-research -> trading-decision -> validator -> A 轨执行与记账
                                              |
F/R/A 成熟前瞻结果 -> performance-retro -> 人工审核 -> trading_system.md / skill 修订
```

当前已批准但尚未实施的能力：

- `stock-watch`：关注股、历史条件概率、观察/试错/确认/取消线和事件失效监控。价格触线只触发 AI 复核，不自动买入。
- `stock-discovery`：从 exact-date 四席宽候选中有界发现 selector Top20 外股票；每席最多 1 只、全局最多 2 只，无风格归属者只进关注池。

在对应代码、schema、validator、compiler、测试和 policy version 全部完成前，不得把这两个名称理解为已上线能力。

## 4. 每日单链

```text
正式 plan export 后冻结 selector + policy RAW + A 账户 + 本地市场/股性事实
  -> execution date 08:15-09:10 盘前窗口
  -> market-research 有界补证
  -> trading-decision 四席目标
  -> Docker validator
  -> validated 或 fallback selection
  -> 次一交易日隔离执行、账户记账和 F/R/A 前瞻评价
```

每日两个 skill 在同一个 runner 内串行协作，复用同一 request、schema、validator、研究账户和 Windows 任务。禁止为 MCP、WebSearch、新模型或新 skill 复制第二套 AI 业务链。

晚间 `decision_cutoff` 冻结本地输入；次日盘前窗口只补隔夜或盘前外部证据。validator 以 runner 实际完成时间与 `09:10` deadline 的较早者作为证据最晚时间。成功或终态失败后立即封存 validated/fallback selection，迟到结果不得改写已封存执行。

## 5. 学习闭环

- 每日：只记录点时输入、采用证据、AI 是否实际修改目标、执行和账户结果；不因单日盈亏修改规则。
- 第 5 个成熟 outcome 日：只检查调用、fallback、未来泄漏、修改覆盖和风险读板，不判断 alpha。
- 第 20 个成熟 outcome 日：第一次判断 stop、narrow、observe 或 continue。
- 第 60 个成熟 outcome 日：比较三个非重叠 20 日窗和至少两类 MarketEnv，满足覆盖后才允许进入人工规则候选评审。
- `performance-retro` 只提出最小修订候选；任何 skill 或交易体系规则变更都需要人工审核、独立修改和 Docker 验证。

历史行情可立即用于条件概率、收益/MFE/MAE/回撤分布和价格区间；未来 A 轨样本用于验证 AI 是否把历史概率、实时资金、新闻和政策证据用对了。历史统计概率与 AI 主观判断必须分开表达。

## 6. 目录职责与生命周期

- `runtime/outbox/`：可信 compact request。
- `runtime/inbox/`：不可信模型响应、runner/validator/finalizer receipt 和单次临时 workspace。
- `runtime/history/`：通过 Docker validator 的不可变响应、目标和 manifest。
- `runtime/accounts/{R,A}/`：隔离账户 epoch、事件账本和 exact-date 快照。
- `runtime/plans/R/`：R 轨完整 RAW 研究计划。
- `runtime/plans/A/{fallback,validated}/`：A 轨保底与验证后研究计划。
- `runtime/execution_selections/A/`：次日一次性 A 轨选择。
- `runtime/execution_market_snapshots/`：R/A 共同使用的不可变执行行情事实。
- `test/`：可重建的测试夹具、smoke 和任务注册审计；不得冒充连续账户或收益证据。

`runtime/` 中只有明确未完成的 staging/ephemeral 内容可按临时文件处理。validated history、账户、账本、计划、选择和执行快照不得自动清理。

`runtime/inbox/*/runner_workspace/.agents/skills/` 是按冻结 bundle 生成的单次发现映射，源码 SSOT 始终只有 `ai_trading/skills/`；历史 workspace 只用于审计。

## 7. 运维与当前状态查询

- policy、模型、盘前窗口和开关：`config/ai_trading_decision_policy.json`
- 输出机器契约：`config/schemas/trading_decision_v1.schema.json`
- Windows 注册入口：`tools/windows/register_ai_trading_decision_task.ps1`
- Windows runner：`tools/windows/run_ai_trading_decision_host.ps1`
- Docker 日级 producer/finalizer：`tools/run_ai_trading_decision_shadow.py`
- 前瞻评价：`tools/show_ai_trading_decision_forward_evaluation.py`
- 页面：交易计划页的 AI research-only 并列栏

新窗口不得根据历史回执或文件存在推断当前任务可用。必须实时查询 Windows 任务、policy、最新 runner/validator receipt、validated manifest 和前瞻评价状态。主机任务不存在、当前 policy version 没有真实 validated 样本或成熟 outcome 不足时，只能表述为对应能力尚未完成运行验收。

## 8. 数据与安全边界

- 唯一交易日历为 `trad_data/unified/trading_calendar.csv`，AI 分支不得复制第二份。
- Tushare URL/token、模型 key 和含凭据代理不得持久化到本目录、receipt 或任务 XML。
- 当前用户从 Process/User 环境读取凭据；SYSTEM 只读取注册时冻结的用户 SID 对应 HKU 环境，不回退 SYSTEM 或 Machine 凭据。
- `trading_system` 只作为设计参考和一次性配置来源，不是运行时数据源；本目录不得读取或写入其 context、docs、cache、账户、股票池或业务产物。
- 正式 F 轨、正式账户、订单、selector/RL registry/latest/history/manifest 不消费本目录的 research-only 规则或运行产物。

正式契约以 `docs/architecture/PROJECT_CONTRACTS.md` 和 `docs/architecture/repo_entrypoints.md` 为准。
