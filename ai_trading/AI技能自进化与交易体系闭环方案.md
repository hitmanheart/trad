# AI 技能自进化与交易体系闭环方案

文件路径：`ai_trading/AI技能自进化与交易体系闭环方案.md`

文件职责：供用户审核 trad A 轨如何自动积累经验、提出 skill 与交易规则改进并形成长期交易体系；本文件是待审方案，不是已生效规则 SSOT。

状态：`approved_boundary`（用户于 2026-08-28 批准第 10 节五项边界）。批准只允许自动运行、形成候选和做离线复验；skill 或交易规则发布仍需人工审核和独立验证。

## 1. 业务目标

目标不是让 AI 不受约束地改写自己，而是让 A 轨持续回答并改善四个问题：

1. 当时看到了什么事实，哪些事实真正影响了选择和仓位；
2. AI 相对 F 轨和 RL RAW 实际改了什么；
3. 改动在收益、回撤、换手和稳定性上是否有增量价值；
4. 哪种方法在什么市场、板块、股性和席位中有效，何时失效。

长期结果是形成 trad 自己的可审核交易体系，而不是复制其他项目规则，也不是建立第二套 selector、账户、撮合、交易日历或正式主链。

## 2. 第一性原理边界

- 可自动：冻结证据、计算历史条件分布、生成关注信号、生成 F/R/A 复盘、查找反例、提出候选、离线复验、监测已批准规则退化。
- 需人工批准：把候选改成 `trial/active`、修改每日 skill、改变候选限额、改变账户/执行/风控、接入 F 轨。
- 永远禁止：根据单日盈亏改规则、回看未来材料解释过去、自动覆盖 skill、自动修改正式交易、把另一个项目的规则或运行产物直接搬入本项目。

自进化的含义因此是“自动学习和提案，受控发布”，不是“无人监管地自我改写”。

## 3. 能力分工

每日决策链保持单向：

```text
stock-watch 日维护（关注股历史分布、价格线与事件失效）
  -> compact request（冻结同日 A 账户、RAW、候选与本地事实）
  -> stock-discovery（同日宽候选内少量主动发现）
  -> market-research（盘前市场/板块/资金/公告/政策与隔夜证据）
  -> trading-decision（四席目标组合）
  -> validator / compiler（确定性边界）
  -> A 轨隔离执行与记账
```

观察与学习链不抢每日裁决权：

```text
stock-watch 的触线和失效状态
  -> 下一次 compact request 的候选事实；不扩大 discovery universe

F/R/A 前瞻结果
  -> performance-retro（周/月归因与改进候选）
  -> 人工审核
  -> trading_system.md 或对应 skill 的独立修订

AI 业务线的独立机会研究纸面方案
  -> 独立 replay 或问题驱动复核
  -> 与 F/R/A 分开评价，形成候选
  -> 人工审核后才可修订 skill 或 trading_system.md；不直接进入 A 轨
```

产业链和交易方法研究按需执行，只形成可追溯研究结论或规则候选，不延长每日盘前关键路径。

## 4. 经验如何积累

经验分为四层，避免把事实、解释和规则混在一起：

| 层级 | 内容 | 是否可自动覆盖 |
|---|---|---|
| 点时事实 | request、采用的外部证据、价格/市场/板块/资金/公告状态 | 否，历史不可变 |
| 行为事实 | AI 修改、fallback、目标、订单、成交、账户结果 | 否，按日期和身份留痕 |
| 归因结论 | A-F、A-R、F-R，席位/市场状态/改动类型的收益与风险 | 可重复生成，但必须保留口径身份 |
| 交易规则 | 触发、允许动作、失效条件、证据和回滚 | 仅人工批准后写入唯一 SSOT |

历史条件概率是“过去同类状态发生了什么”，AI 判断是“今天证据如何修正历史分布”。两者必须分别展示，不能把模型主观看法冒充统计概率。

### 4.1 历史回测先行，但只作研究筛选

闭环的第一种 AI 回测采用严格 PIT walk-forward replay：逐个历史决策日重建当时可得的本地事实和已归档外部证据，AI 生成隔离 A 轨目标，再用现有统一执行器与独立连续账户同时计算 F/R/A。Phase 1 PIT 输入预检、Phase 2 云端模型调用、Docker validator 和连续 R/A 账户执行必须由同一 run 的 manifest 与逐日回执共同证明。此前含有“正式 scope + research epoch”错误血缘的旧 replay runs 已于 2026-09-03 物理退役；不再作为审计或收益证据。后续必须用新的不可变 `replay_id` 从预检 manifest 重新进入模型、验证和账户阶段，形成一致的 F/R/A 评价。回放的唯一工作根是 `ai_trading/runtime/replay/runs/<replay_id>/`，在 run 内复用同一可信交换协议的 `outbox/`、`inbox/<request_id>/`、`history/<date>/<request_id>/`，再按 `manifest.json`、`inputs/<date>/`、`plans/R/<date>/`、`plans/A/{fallback,validated}/<date>/`、`accounts/{R,A}/`、`execution_market_snapshots/<date>.json`、`watchlist/`、`reports/` 分层；如执行需要 F 轨本地副本，只能增加同一 run 下的 `plans/F/<date>/` 与 `accounts/F/`，不得写正式根。不创建第二个回测引擎或另一套账户，也不向日常 runtime 或正式 runtime_data 写入；缺根 manifest 或身份不一致的 run 一律无效。回放生成 R/A 计划时必须把历史正式计划中日期匹配的 MarketEnv evidence 作为 `TradingPlanGenerationConfig.market_env_evidence_override` 注入；缺失时保持 `unavailable`，禁止读取当前 `market_env_daily_facts_last.json` 补齐，防止未来数据污染。

该回测可以较快筛选“是否值得进入前瞻”的 skill/规则候选、寻找反例并计算历史条件分布，但不能绕过前瞻证据。当前 WebSearch 无法可靠还原过去新闻；缺少带发布时间的历史外部材料时只能运行本地事实模式并标记 `partial`。云端模型即使按历史 prompt 调用，也可能通过预训练记忆获得后见信息，必须标记为研究证据，不得直接宣称无偏收益或自动发布规则。

每次 replay 必须保存日期、decision cutoff、输入文件 hash、policy/model/skill bundle、request fingerprint、PIT 检查、F/R/A 账户身份和执行器版本；不得写正式账户、订单、selector/RL registry 或任何正式 latest/history/manifest。只有回放发现的候选在后续成熟前瞻窗口中仍改善 A-F 或 A-R，且代价、反例和失效条件可执行，才进入人工 `candidate -> trial` 评审。

团队暴露与席位预算是计划输入的派生 facts-only 快照，必须和账户来源同根：正式账户写 `runtime_data/team_account_exposure_*` 与 `runtime_data/team_seat_budget_*`；replay 账户写本次 run 的 `reports/team_account_exposure/` 与 `reports/team_seat_budget/`。任何研究账户不得因为默认路径而写正式 `runtime_data`；无法解析合法 replay 根时必须 fail-closed。正式快照重建或回放快照生成后，应检查 `inputs.account_source`、账户 epoch 和 `artifacts.last_path` 三者一致。

### 4.2 可直接用于 `/goal` 的回放执行口径

后续启动或续跑 AI 回测时，提示词必须明确包含以下硬要求：

1. 采用严格 PIT walk-forward；历史日 `t` 只能使用不晚于该日 decision cutoff 的事实，统一在 `t+1` 执行，禁止当前网络结果、未来版本快照和未归档新闻回填历史。
2. F/R/A 必须同窗、同费率、同滑点、同 T+1 执行器、同初始资金和独立连续账户；A 轨写入自己的业务运行根并持续维护账户、持仓和成交，不能改正式 F 轨。
3. 唯一工作目录为 `ai_trading/runtime/replay/runs/<replay_id>/`，先建并校验根 `manifest.json`，所有输入、请求、响应、计划、账户、执行行情和报告都放在该 run 内；不得在 `ai_trading/` 根、日常 `ai_trading/runtime/{inbox,history,accounts}`、`runtime_data/` 或项目根散落回放文件，也不得为同一目标新建第二套回测器/账户。
4. 每个日期必须留下输入 hash、模型/策略/skill 身份、PIT 结果、request/response/validator/finalizer 回执和选择来源；`valid`、`partial`、`rejected` 分开统计，不能以文件存在或进程退出码代替证据。
5. 回放完成后只生成只读 F/R/A 评价和候选，至少 5 个成熟 outcome 日才做技术/风险观察；10 日用于快速筛选，30 日用于确认，不默认运行超过 30 日，也不得据此自动晋级规则。

该段是工作提示词的稳定口径，不会覆盖用户当前 `/goal`；用户提出新目标时，应把它作为约束嵌入新提示词，而不是另建目录或另起回测主链。

## 5. PDCA 周期

### 每个交易日

- 盘前：完成有界研究和 A 轨决策；记录采用与拒绝的关键证据。
- 执行后：记录真实成交、拒单、fallback 和 A/R/F 差异，不用计划替代成交事实。
- 收盘后：更新关注股历史分布、价格触线和事件失效；触线只进入下一次 AI 复核。
- 当日只修数据或运行故障，不根据盈亏改交易规则。

### 每周

- 自动生成运行质量与归因报告：有效调用、fallback、实际修改覆盖、未来泄漏、数据缺口、席位和市场状态分布。
- 5 个成熟 outcome 日只用于技术与风险观察；可以提出数据/skill 表述修复，不准用短窗宣布 alpha。
- 对失败案例同时寻找相同条件下的成功反例，避免只复盘亏损。

### 每 10 个成熟 outcome 日

- 第一次评价 A-F 业务效果和 A-R 的 AI 增量。
- 同时评价净收益、最大回撤、尾部风险、换手、暴露、fallback 和实际修改样本量。
- 自动给出 `continue / observe / narrow / stop` 建议，并生成最小规则或 skill 候选；不自动发布。

### 每 30 个成熟 outcome 日

- 在最近 30 个交易日内按 AI 综合判断的市场状态分层比较收益、回撤、换手、暴露和失败模式；不要求规则在所有状态都有效。
- Python `MarketEnv` 只提供事实和可审计历史标签，不能单独裁决规则启用；AI 需记录状态依据、适用范围和不确定性。
- 只有跨窗仍成立且反例、代价、失效条件清楚的候选，才进入人工 `trial/active` 评审。
- 对已批准规则进行退化检查；失效优先降级或退役，不继续叠加例外。

周/月按“成熟 outcome 数”而不是自然日硬凑样本；自然周/月任务即使样本不足也应输出 `insufficient_evidence` 和缺口，不得静默缺报。

有效样本必须同时通过历史 manifest 和当前 validator receipt：旧 history 文件即使标记 `validated`，若对应 inbox receipt 当前为 `rejected` 或不存在，不能计入 A-F/A-R、技术覆盖或规则晋级；评价应返回 `unavailable` 并列出失效日期，等待按当前 policy 重新生成。

## 6. 规则与 skill 如何改进

每个自动候选必须只解决一个职责，并包含：

- 目标 skill 或规则 ID；
- 适用席位、市场状态和股票状态；
- 点时可判断的触发条件；
- 允许/禁止的目标变化；
- A-F/A-R 证据、样本范围和身份；
- 收益、回撤、换手、暴露与 fallback 代价；
- 反例、失效条件和回滚；
- 最小文件改动和下一窗口验收方法。

研究账户的历史成交若缺少 `source_scope / source_epoch_id / source_plan_date / source_execution_date / source_plan_path / source_plan_sha256`，只能作为不可归因的历史运行事实；不得原地补写 append-only 账本来制造 provenance。应保留旧根供审计，并在新的隔离账户根按同一 seed、计划、执行器和成本模型重建后，才重新进入 F/R/A 归因。
- 独立机会研究的候选、动作和网络证据必须保存在 `ai_trading/runtime/independent_research/` 或独立 replay 根；它们可以发现 F/R/A 漏项，但不得直接充当 A-R 增量样本或规则准入证据，也不得形成新的业务 lane。

修改优先级固定为：修正数据或语义 -> 收窄已有方法 -> 合并重复方法 -> 退役无效方法 -> 最后才新增规则或 skill。

只有同时满足以下条件才建议新建 skill：同类任务在至少三个复盘周期反复出现；输入、输出和消费者与现有 skill 明显不同；塞入现有 skill 会混淆职责；存在可独立验证和退役的方法。否则只修订现有 skill。

## 7. 交易体系的形成方式

唯一规则 SSOT 继续是 `ai_trading/system/trading_system.md`，生命周期为：

```text
candidate -> trial -> active -> degraded -> retired
```

- `candidate`：自动提案区，不进入每日决策。
- `trial`：人工批准后，仅在指定席位和市场状态中小范围使用。
- `active`：跨多个成熟窗口保持增量价值，代价可接受。
- `degraded`：近期证据冲突，暂停应用并复核。
- `retired`：失效、重复或维护收益过低，仅保留最小审计记录。

产业、政策、游资或交易方法研究不能直接成为买入规则。必须依次证明：事实可信 -> 传导成立 -> 价格/资金响应 -> 有点时历史或前瞻证据 -> 风险和失效条件可执行。

## 8. 自动化和可观测性

- 每日云端决策：唯一 Windows SYSTEM 任务消费 pending outbox；未登录也能触发。
- 关注与概率：按正式交易日历在收盘数据就绪后运行；重复运行必须幂等。
- 周/月复盘：自动运行并写报告与候选，不修改 skill/规则。
- 产业/方法研究：按需运行；只有存在明确问题、候选或事件时才执行。
- 每次任务记录 `status`、数据截止、输入身份、输出路径和失败原因；文件存在或进程退出码不能单独证明成功。

无人值守失败采用有界重试；已成功任务不得重复生成第二份结论。任何凭据不得写入任务 XML、报告、receipt 或本目录。

## 9. 判断自进化是否有用

至少同时观察：

- 主指标：A-F 成本后收益和最大回撤；
- 增量归因：A-R，且 AI 必须确实修改了可执行目标；
- 稳定性：三个非重叠窗口、不同 MarketEnv 和四席差异；
- 运行质量：有效调用率、fallback、未来泄漏、数据缺口和证据采用质量；
- 复杂度：新增规则/skill 数、退役数、重复职责和维护时间。

若长期 `A=R`，说明 AI 只有说明价值、没有交易增量；若 A-R 改善但 A-F 不改善，应检查原下游优势是否被丢失；若收益改善但回撤、换手或 fallback 代价不可接受，不得晋级。

## 10. 建议用户批准的决策

建议批准以下边界作为长期执行方式：

1. 自动运行每日、周度、10 日和 30 日复盘，并自动生成候选；
2. 允许自动对候选做离线复验、反例搜索和退化监测；
3. 保持 skill 与交易规则发布必须人工审核；
4. 新 skill 只在职责独立且反复出现时建立；
5. 在 A 轨取得成熟前瞻证据前，F 轨不退役，A 轨不接正式资金。

批准后应先观察一个完整 30 日窗口，再决定是否放宽主动发现名额或将任何候选规则推进 `trial`。超过 30 日的分析只能针对明确的跨状态问题一次性执行。

### 市场状态与事件预警的 PDCA

市场状态不再由 Python 五轴标签单独裁决。Python/MarketEnv 只提供点时趋势、广度、波动、成交和资金事实；`market-research` 结合这些事实、隔夜市场、板块、政策和新闻，由 AI 形成带依据和不确定性的状态判断。交易日历、宏观公布、解禁、融资和公告窗口也作为同一份盘前证据输入，不建立第二套预警台账。日终记录状态判断与实际市场结果；每周复盘误判、漏报、过期事件和规则适用性，只有重复且有证据的问题才提出 skill 或规则候选，人工审核后生效。
