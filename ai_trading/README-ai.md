# AI Trading Workspace

文件路径：`ai_trading/README-ai.md`

文件职责：作为 trad 项目 AI 业务分支的唯一导航，说明业务目标、职责边界、skills、运行目录、评价闭环和运维入口。

## 1. 业务目标与非目标

目标是让云端 AI 直接参与每日组合决策，同时复用 trad 已有的点时数据、四席风格、风控、执行、账户和评价能力。AI 分支必须回答两个问题：AI 是否真正改变了可执行操作，以及这些改变是否改善收益、回撤和稳定性。

本分支不是第二套正式交易系统，不替换或回写正式 F 轨，不重训 selector/RL，不新增撮合器、账户、收益算法或交易日历。A 轨是可在 UI 展示、按日独立计算资金/持仓/成交并持续跟踪的 AI 业务轨；`research_only` 只表示发布边界（当前不晋级正式 registry/资金主链），不表示“没有业务流程”或“只做静态研究”。

## 2. F/R/A 人话定义

- `F`（Formal）：现行正式 selector、RL 和下游业务形成的正式计划与正式模拟账户事实。
- `R`（RAW）：从同日正式 F 计划冻结的 selector/RL 原始策略意图，只作隔离研究对照和故障保底，不包含 F 账户持仓语义，也不在研究侧重算第二份 RAW。
- `A`（AI）：在同日 F RAW 策略意图、本地事实、隔离 A 账户和盘前外部证据上，由 AI 直接形成的独立统一账户组合；其资金、持仓、成交和 UI 读板均由 A 自己持续维护。
- A 的执行口径为一个统一组合账户：四席 AI 目标只保留为候选、风格和归因信息，不再各自切分四分之一资金。AI 顶层 `portfolio_targets` 直接给出最终账户目标；compiler 只校验，不按股票取四席最大值或机械缩放。单票上限和总敞口仍是硬约束，最终只生成一份 A 订单；R 仍保持既有四席研究口径。
- R 的 F_RAW 投影必须在文件元数据中冻结来源正式 F 计划的完整内容摘要（`source_formal_plan_sha256`）。compact request 会再次用当前 canonical F 文件摘要核对该值；正式 F 发生任何内容变化时，旧 F_RAW 不得继续进入新的 A request，必须由同一 producer 重新导出。该规则只收口来源身份，不新增评价链或第二份 RAW。
- 统一账户切换不改写旧四席 A 历史；旧 epoch 只能继续只读或无订单滚动。首次要执行统一订单时，必须先建立带明确身份的新 A unified epoch，代码会拒绝把旧四席成交与统一账户事件混写。
- 主业务比较是 `A-F`，回答 AI 分支整体是否优于现行正式流程。
- `A-R` 只归因 AI 覆盖 RAW 的增量，`F-R` 只解释现行下游相对 RAW 做了什么；两者不是新的正式冠军口径。A 的业务事实可运行、可展示、可持续记账，但在发布边界解除前仍不得写入 F 的正式账户或 registry。

对用户的主读板只需看“两条业务线”：传统 F 线与 AI A 线。R 线保留为内部根因诊断，用来区分 AI 改动和原有下游处理，不把比较页面扩展成三套或更多主业务。AI 通过 `performance-retro` 只读读取统一事实，解释收益、回撤、换手、暴露和差异原因；确定性代码只计算不可替代的原始指标和安全校验。

## 3. 当前 skills 与关系

- `skills/stock-discovery/`：每日有界额外选股。每席只比较 canonical exact-date rank `21..28`，按席位风格、流动性、波动、价格阶段、下行风险和组合重复度筛选；名额由增量证据、后续研究预算和统一账户机会成本决定，可以不提名，不设机械固定数量。它只提名，不直接生成仓位。
- `skills/market-research/`：盘前有界取证。消费冻结本地事实和 discovery 提名，按需调用 trad 自有 Tushare MCP 与一次有界原生网页搜索，补充市场、板块、资金、公告、新闻、政策和隔夜传导证据；工具失败或没有可归属来源时明确保留缺口；不生成仓位。
- `skills/trading-decision/`：A 轨业务组合裁决。先形成四席逐票候选判断，再对统一 A 账户做一次全局机会成本比较并直接输出最终目标；不抓取数据、不写账户、不下单。确定性 compiler 只验证身份、证据、覆盖、来源和暴露边界，再复用原交易计划生成与执行能力。
- `skills/stock-watch/`：非持仓关注研究。维护人工指定、受控 discovery 和完整清仓股票，生成 H1/H5/H10/H20 历史条件分布、价格区间、触线与事件失效状态；触线不自动买入。
- `skills/performance-retro/`：同窗 F/A 账户结果与 R RAW 动作归因后验治理。只在成熟检查点归因收益、回撤、换手、暴露、fallback 和实际修改，提出规则或 skill 修订候选；不参与每日决策，不自动发布规则。
- `skills/independent-opportunity-research/`：AI 业务线的独立机会研究能力。允许跳出 selector 候选池，用 trad 本地数据和按需 MCP/有界网页搜索发现股票、分析市场/板块/资金/新闻政策并形成纸面买卖方案；当前不直接进入 A 轨账户或 F/R/A 归因。
- `skills/offline-research/`：按需产业链或交易方法研究。核验原始材料并用 trad 自有历史数据找反例，只产候选，不进入每日关键路径。
- `system/trading_system.md`：trad AI 交易体系唯一规则 SSOT。保存经审核的候选、试用、生效、降级和退役规则；skill 只保存方法，不复制规则正文。

### 3.4 长期交易记忆的唯一链路

AI 业务不另建第二套“记忆库”。当前已接通的经验链为：

`F/A 点时事实 -> forward_evaluation -> 周/月 performance-retro 封存报告 -> 人工审核 -> trading_system.md -> 日级冻结 bundle`

- 当日市场、计划、执行、账户和结果由既有业务链产生；前瞻评价按连续 policy 身份段积累可比较结果。
- `runtime/retro/{weekly,monthly}/<period_key>/` 保留冻结证据、模型复盘和审核报告，作为可追溯的经验材料；规则台账仍只保存在 `system/trading_system.md`，候选经验不得直接生效。
- Web「人工审核中心」列出有候选的已验证周/月报告，不能用最新几份无候选报告覆盖较早的未处理候选。「查看详情」在本页展示提案、理由、反例、代价、失效/回滚和验收方法，并可查看对应冻结证据；报告/证据身份不匹配时显示不可用。提案中的建议状态不是实际规则状态，是否采纳仍需人工明确反馈和独立发布，不在页面自动批准或改规则。
- 新的待复盘周期同时封存 `method_bundle.json`，保存当次 skill、规则和 schema 正文及摘要；host、validator 与重试均使用该包。已完成的旧报告不补造方法版本，缺少方法包时不能用当前源码还原历史方法。
- 缺少方法包时，validator 仅兼容已存在且正文完全相同的 `review.validated.json` 的旧报告重验；尚未封存的新报告或对旧报告的改写必须拒绝，不能借当前 schema 绕过方法冻结。
- 当前无人值守复盘读取截至周期末的当前连续 policy 段，不自动合并过去周期报告或不同 policy 的结论。跨周期经验需在人工审核时核对身份、反例和适用范围，不能宣称自动长期模式归纳已经接通。
- 项目已有 `review_case_pack`、`review_memory`、`strategy_quality` 属于通用认知链，目前以正式 F 计划为输入；A 轨 retro 没有消费这些快照。不得把旧 F 案例当作 A 经验，也不为实现目录箭头再建一套记忆服务。

每日决策只读取冻结输入和当前已审核的 `trial/active` 规则；不直接读取未冻结的 runtime 记忆文件。只有经审核并写入 `trading_system.md` 的规则才进入后续每日决策。任何模型（云端或本地）都只能生成候选和解释，不能直接修改规则、账户、订单或正式模型。模型更换不会改变规则生命周期和回滚方式。

### 3.2 本地模型助手

本地模型助手只承担低成本的只读整理、契约初筛和反例提示；主 AI 负责任务信封、事实复核、复杂判断和最终修改。统一边界、输出格式、失败升级和留痕目录见 [本地模型助手运行规范](../ai_local/本地模型助手运行规范.md)。调用入口是 `ai_local/run_local_model_assistant.py`，它会自动加载规范、探测 Ollama 服务和模型、校验 JSON 回执，并在服务未启动或模型变更时给出明确提示。本地模型输出永远是 research-only，不直接进入正式账户、订单、模型 registry 或交易体系规则。

### 3.1 AI 额外选股的真实口径

当前 `stock-discovery` 不是全市场自由荐股，而是对原 selector 边界外的一小段候选做可归因挑战：

1. 每席只读取同日 canonical selector 的 rank `21..28`，不读取未来数据，不联网扩股池。
2. 先做硬否决：候选身份或字段不完整、流动性不足、波动/下行风险与席位不匹配、价格阶段过度拥挤、与现有持仓暴露高度重复时不提名。
   若某席实际候选数 `1 <= N < 28`，须先验证完整、同序且唯一的 `1..N` 股票与有限分数，仅投影现存的 `21..N`；`N <= 20` 时该席无额外候选，不清空其他席位。空池、日期或四席身份不符、候选缺行/错位/重复、应有 rank 缺失或股票来源不合法时，整份候选投影不可用；仅单票因子缺失或非有限值时，过滤该票并标记部分缺口，不连带清空其他合格候选，也不补零或扩大 rank 边界。
3. 再做同席比较：综合 selector rank/score、60 日成交额、流通市值、20 日收益与波动、席位风格、账户状态及已有股性/价格结构证据；rank 或单一分数不能直接决定买入。
4. 不设固定提名数量。只有增量证据足以覆盖后续研究成本和统一账户机会成本的候选才提名，允许 0 只或多个。提名只进入联网补证和组合裁决，最终正仓还必须通过外部事实、账户、组合和 compiler 约束。
5. 不设“第五席 AI 股票”。无法匹配四席风格的股票只有关注价值，没有明确账户、风险预算和评价口径，暂不进入可执行 A 轨。

该边界优先解决“AI 能否在可比较条件下补回 selector Top20 漏选”，尚不等于完整的 AI 自主全市场发现。只有至少 30 个成熟 outcome 日证明 discovery 有实际执行覆盖，并在 A-F 账户收益/风险或 A-R 目标与订单动作归因上体现可验证增量，才评审扩大 rank 范围或名额；否则维持或收窄。

### 3.2 AI 业务线的独立机会研究能力

`stock-discovery` 的受控 rank 21–28 增量和独立机会研究是两个不同问题：前者为了 F/R/A 可归因，后者为了让 AI 不受 selector 边界限制地寻找新机会、评估买卖动作并发现传统链路盲点。后者使用 `independent-opportunity-research` skill：先用本地宽数据筛出有限深研名单，再对不超过 8 个标的按需调用当前会话可用的 MCP 与有界网页搜索，输出市场状态、板块传导、个股事实、动作、价格区间和失效条件。结果只写 `ai_trading/runtime/independent_research/`，可供人工阅读、周度复盘和问题驱动的只读复核；当前不改变 F/A 账户、R RAW 投影、selector/RL 或正式 registry。它是 AI 业务线的能力储备，不另设业务 lane、账户或执行器；成熟后如需进入 A，必须受控扩展现有候选边界。没有明确研究问题时不做无界全市场长篇扫描，以控制成本和噪声。

### 3.3 对 trading_system 的借鉴与拒绝复制

`G:/gp/trading_system` 当前有 9 个正式业务 skill。trad 只借鉴分析维度和闭环纪律，不读取其运行数据，也不复制其个人规则：

| 参考 skill | trad 落点 | 取舍 |
|---|---|---|
| `morning-briefing` | `market-research` + `trading-decision` | 已借市场/广度、隔夜行业传导、板块、资金、政策新闻、公告和逐股位置；不复制长篇早报或双模型报告 |
| `daily-review` | A 轨日事实 + `performance-retro` | 已借计划/执行分离和点时归因；不因单日盈亏改规则 |
| `weekly-retro` / `monthly-retro` | `performance-retro` | 已借周/月 PDCA、反例和删减纪律；以 F/A 同窗账户证据与 R RAW 动作归因替代个人账户口径 |
| `stock-checkup` | `stock-watch` + `trading-decision` | 已借股性、价格区间、公告/供给风险和失效条件；持仓与关注互斥 |
| `industry-chain-research` / `research-methodology` | `offline-research` | 已借 BOM、业务映射、原始材料核验和本地证伪；按需运行，不延长盘前链 |
| `personal-trading-system` | `system/trading_system.md` | 只借规则生命周期和行为闭环；不复制个人券商行为、`PTS-*` 或阈值 |
| `18_交易事件日历` + `16_市场预警检查项` | `market-research` + `stock-watch` | 借鉴事件日期、解禁/融资/宏观窗口和风险预警；只转成当日有来源的事实与条件，不复制另一项目的日历文件或预警台账 |
| `session-start` | 现有 UI、receipt、manifest | 不复制；已有运行状态入口，新增会重复 |

跨日事件连续性已经落地在 trad 自有的 event-risk 台账与 7 天扫描回执中；当前仍需用真实盘前样本验证的是来源覆盖率、工具活动和事件采用质量，而不是再建第二套长期消息台账。每日继续检查候选相关公告、政策、新闻、供给风险及隔夜传导，stock-watch 负责把已核实事件转为个股失效条件；market-research 在盘前读取 trad 自有交易日历，并检查未来 1--10 个交易日的已知宏观、解禁、融资和公告窗口。每周 performance-retro 统计漏报、误报和过期事件，连续两次有证据的问题才修订 skill。

关系固定为：

```text
stock-watch 日维护 -> compact request
                         |
                         v
stock-discovery -> market-research -> trading-decision -> validator/compiler -> A 轨执行与记账
                                                                         |
F/A 成熟前瞻账户结果 + R RAW 动作归因 -> performance-retro -> 人工审核 -> trading_system.md / skill 修订

offline-research -> 可验证研究候选 -> 人工审核；不直接进入每日目标

本地宽数据 + 有界 MCP/WebSearch -> independent-opportunity-research -> 只读纸面方案 -> 人工审核或 performance-retro；不进入 F/R/A 主链
```

上述能力已完成代码、schema、validator/compiler、policy version 和定向测试接线；这表示“可运行”，不等于已经证明赚钱。研究账户成交在写账前必须完整保留六项 source_* provenance；迁移前 R 账本与缺少来源字段的 A 账本只能标记为历史不可归因，不能通过补写字段伪装成有效收益证据。R 当前只保留 F RAW 计划投影，不再生成账户或收益曲线；A 是否具备真实运行能力仍以当前 SYSTEM 任务、runner/validator receipt、validated manifest 和成熟前瞻结果为准。

F/A/R 比较采用“脚本产事实、AI 做解释”的分工：现有前瞻评价服务只负责从 F/A 账户快照与成交、A selection、F/A/R 计划和回执计算可审计指标；R 仅提供 RAW 目标与动作归因，不生成账户收益。AI/performance-retro 负责阅读统一结果、判断差异、分析根因和提出候选。不得为了让 AI 工作而删除收益、回撤、费用、换手或 PIT 校验等确定性事实计算。只有确认无消费者的重复叙述脚本或旁路报告，才可在迁移读板后退役；当前没有这样的已证实重复入口。

## 4. 每日单链

```text
正式 plan export 后冻结 selector + policy RAW + A 账户 + 本地市场/股性事实
  -> execution date 06:30-09:10 盘前窗口
  -> stock-discovery 有界提名
  -> market-research 有界补证
  -> trading-decision 四席目标
  -> Docker validator
  -> validated selection；若截止仍无 validated，业务状态为 no_ai_plan（本日未生成有效 AI 计划），仅封存不可执行的失败审计；账户无订单结转
  -> 次一交易日隔离执行、F/A 账户记账和 R RAW 动作归因
```

prepare 由 research root 下的进程锁串行化，锁忙时显式返回 busy 并按既有任务重试，避免 A 账户与计划半日写入。禁止为 MCP、网页搜索、新模型或新 skill 复制第二套 AI 业务链；若未来引入其他外部能力，也必须接入这一条 runner 和既有 external_evidence 契约。

执行边界补充：selection 和被选 `trading_plan_final.json` 都必须显式允许执行。授权补跑的可信 runner `finished_at` 必须早于执行日北京时间 09:30 开盘，并由同一 request 的正常 validator 确认有效；其 `validated_at` 当前继承 runner 完成时间，是验证绑定的决策时点，不是独立的校验墙钟。两个时间必须有时区、不倒序且都早于开盘；缺证或迟到不能按开盘价追溯成交。finalizer、账户推进和 UI 共用 selection 时间契约，不以落盘时间推断决策时间。任一条件不满足，账户只做前一日持仓与现金的无订单结转，不读取该计划的成交行情。已封存的 selection 和计划不改写，UI 保留只读决策并用红色提示原因。

编译器把同一股票同时来自持仓与 RAW/selector 的重复来源合并为一条目标行；只有目标权重冲突、证据不合法或暴露超限才拒绝席位。这样保持“一个股票一个决定”的业务语义，同时避免供应商的机械重复序列化把整条 A 组合误判为不可用。

正式计划经显式修订时，同一计划日可能留下多个不可变 outbox；这不是重复执行。周期性 `trading_plan_gap_repair` 只修复已经过去的交易日，不得与当天 `daily_workflow` 竞争或在 A selection 尚未封存时抢跑 prepare；当天漏跑由既有 startup recovery 接管。若合法修订导致上游计划或事实摘要变化，仍必须形成新的 request，旧 outbox 只能保留为审计证据，不能按“重复请求”删除或覆盖。只读页面在未封存 fallback 状态下只接受与当前 policy、policy SHA 及（outbox 已提供时）skill/schema bundle SHA 一致的同日 outbox；在此身份闭合后要求执行日一致，再按合法时区 `decision_cutoff` 选择最新的一份，其他请求仅列入 `same_day_outbox_audit`；执行日不一致、身份不一致或同一 cutoff 无法区分时保持不可用。host runner 仍只领取 ensure 返回的精确 request，execution selection 和 A 账户事实不受该读板选择影响。

自 v15 设计、由 v17 正式起窗的质量漏斗只收紧这条既有链：AI 先决定组合风险和现金占用，再做四席候选横向比较；不设每日增加标的数量上限。市场、股票、板块、资金、事件、账户、下行、相关性、流动性、换手和现金机会成本只是常见维度，不是封闭清单；AI 必须先盘点冻结输入与显式缺口，并按对排序、仓位、风险、流动性、换手和现金选择的实际影响使用全部相关可得证据，决定集中、分散或保持现金。任何新增或加仓都必须有舒适买入价、至少两类独立证据、反例/失效依据，并明显优于现金和被放弃的候选。v17 同时修复 Responses 严格 schema 的空值字段表达，语义仍不变；舒适价仅展示，A 轨仍按 T+1 真实开盘执行。

晚间 `decision_cutoff` 冻结本地输入；次日盘前窗口只补隔夜或盘前外部证据。validator 以 runner 实际完成时间与 `09:10` deadline 的较早者作为证据最晚时间。截止时优先封存同日 validated；仍无有效计划时，fallback 仅保留“AI 未参与”的 RAW 审计，账户无订单结转，不执行 RAW。系统故障获人工临时授权后，可对同一冻结 request 补跑一次；prepare 与 validation/compiler 故障分别以不可变 incident 绑定原事实，复核 request、response、policy 和 skill/schema bundle 身份，复用既有 runner、validator、计划目录和执行器。

领取请求前核对当前 A 纪元、seed 和精确计划日快照与冻结输入一致；finalizer 在调用 validator 或写入回执前，再复用唯一账户输入 producer 验证状态及该日事件前缀。缺失或身份漂移返回不可用，保留原请求、历史回执和封存选择，禁止用旧账户目标按新账户资金重新编译。历史 validator 与只读页面不因当前换纪元而改写旧证据。

2026-10-12 用户确认当前服务地址为 `https://www.cc366.cc/v1`。当前 policy 与客户端 provider 地址必须按此对齐；旧 request 冻结的 `https://www.tokenbook.cc/v1` 保留原样，不得改写旧 outbox 来通过身份校验。地址变化按既有完整身份摘要形成新 request 和评价段，不改变模型、skill 或交易规则。连接诊断和迟到决策样本只写 `ai_trading/test/`，不能补成今日正式计划、进入正式账户或作为无偏前瞻收益证据。

交易计划页可在 `no_ai_plan` 状态下附带已明确登记的迟到参考样本：当前登记 `late-decision-20261012-1305`，只匹配计划日 2026-10-09、执行日 2026-10-12。只读服务核对原 outbox 摘要、样本日期/请求/输入身份、完成时间和参考检查结果，页面同时说明盘前计划缺失与午后补跑完成，并提供折叠参考报告。缺失或身份不符时不宣称完成；不自动扫描或晋级其他 test 产物。此入口只增加 UI 参考信息，不改正式计划状态、订单、账户、selection 或前瞻评价；登记随该历史参考样本归档时移除。

授权补跑必须满足上述可信开盘前时间条件，且账户、行情事实与后续 request 尚未推进，才可把 fallback selection 原子切换为 validated；及时完成但落盘中断的固定计划允许幂等恢复。开盘后才完成的决策只能审计，不能用更早的开盘价记账。账户已经结转或存在后续日 request 时，不追溯改写账本和既有 AI 输入；下一交易日根据连续持仓与新 RAW 决策。补跑固定 `alpha_eligible=false`，不进入无偏前瞻样本；该标记不代替执行许可和时间校验。正式 F 账户不受影响，不新建恢复链或独立故障建议计划。

当前 Codex CLI 不使用已移除的原生 `search_tool` 参数；盘前实时外部研究通过 policy allowlist 的 Tushare MCP 工具和一次有界原生网页搜索完成。Tushare 结构化事实沿用现有 `external_evidence`，网页和 MCP 事实都必须使用可归属 HTTPS 来源，并在事实正文保留日期、指标/窗口和适用范围；工具失败或未命中只保留为 gap。policy 的 `tested_cli_version` 只记录最后验证过的 CLI 版本，不作为精确版本锁；runner 与任务注册入口在启动前分别通过 `codex --help` 核验全局 `--search`，并通过 `codex exec --help` 核验子命令参数，缺少能力时关闭式失败，并在 receipt 留存实际版本。runner receipt 只保留有界的工具事件、唯一调用及 completed/failed/incomplete 计数和摘要哈希，不保存查询参数或返回正文；这些计数用于区分工具失败、未完成和“成功调用但未采用外部事实”，不直接改变 validator 放行、交易目标或账户。v19 要求每席先把 RAW、账户、selector 和 discovery 的重叠输入按股票合并为唯一决策行；v20 取消固定新增股票数量；v21 再由 AI 顶层直接输出统一 A 账户最终组合，并要求每个账户增仓通过独立支持证据、个股专属证据、反证、失效和现金比较校验；v23 恢复有界网页搜索，v24 要求当 `event_risk.scan_due=true` 时 market-research 首先实际尝试一次白名单 MCP 或有界网页搜索；v25 明确各阶段工具作用域和优先级：stock-discovery 只读本地，market-research 在 scan_due 时必须先尝试一次白名单外部调用，trading-decision 不再调用外部工具；v26 收窄 MCP 白名单到当前服务实际提供且项目有业务用途的工具，移除不存在且无消费者的 `margin_target`；v27 将 scan_due 的工具调用明确为模型的首个动作前置条件，要求在任何结论或最终 JSON 前实际发起一次白名单 MCP 或有界网页搜索；v28 在禁用文件读取的日级 runner 中显式内联冻结的三份 skill 与四份参考/交易体系正文，确保模型实际获得与 bundle 一致的规则上下文；仍不开放浏览器自动化、shell 或 computer-use，不新增数据链。临时 Codex 配置只对该只读白名单写入 `default_tools_approval_mode = "approve"`，不放开 shell 或文件权限；runner 保持 `read-only`、plugins/remote_plugin 关闭，validator 继续核验工具活动、来源和证据时间。

Evidence capture boundary：`evidence_time` 只表示来源发布时间或来源观测时间。validated manifest 必须复用可信 runner receipt 的 `finished_at` 记录整次 response 的捕获时间上界，并标记 `capture_time_scope=response_received`；当前 receipt 不保存逐工具调用与事实的关联时间，因此 `exact_tool_capture_time=unavailable` 时不得把 response 捕获时间或模型自报时间冒充逐条抓取时间。前瞻评价只投影源 manifest 实际含有的这三个可选字段：旧 manifest 缺字段时保持缺失，显式空值保持空值，不补造历史抓取时间或额外空字段；周/月封存继续严格比较完整证据摘要，真实来源变化仍视为漂移。该边界只增加可见的证据状态，不改变 response schema、validator 放行、selection、账户或正式计划。

V27 的“首个动作”限定在 `market-research` 阶段：先完成 local-only 的 `stock-discovery`，进入 `market-research` 后若允许的外部工具可用，必须先尝试一次白名单 MCP 或有界网页搜索，再形成研究结论或 `trading-decision` 输出；两类工具均不可用或调用失败时保留 gap，不宣称扫描完成，不因工具缺口自动将所有席位标为 partial，但不得增加依赖缺失证据的暴露。工具不可用本身不构成买卖或清仓证据，不将扫描缺口机械转换为全现金，只能依据已有事实决定动作。只有冻结本地事实足以支持完整可辩护决策且满足既有覆盖、引用和风险检查时才可 ready；仍有重大不确定或缺少合法 gap pointer 时必须 partial/unavailable，不强迫 ready。这不改变三个阶段顺序、工具权限或 validator。

正常盘前启用 `code_mode_host` 作为白名单 MCP/有界搜索的工具路由，不开放文件读写、shell、统一执行、浏览器、computer-use、apps 或 hooks。授权补跑继续禁用 code-mode 和搜索。2026-10-08 隔离 CLI 0.161 探测中，同一模型/配置禁用路由时无 MCP 调用，启用后出现真实 `mcp_tool_call`；这证明当前适配方式可用，不能倒推旧 CLI 每次零调用的全部根因。

V28 修正每日方法传递：当日 outbox 的三个 skill 和四份参考/个人交易体系文件在最小 workspace 中先逐份校验 SHA，再有界注入同一次模型请求。不能把复制到磁盘等同于模型已经读到；模型仍不能自行读取本地文件。新 policy 身份把方法实际可见性的变化与旧计划分开；旧 outbox 不回写，次交易日由既有 ensure-current-outbox 生成当前身份。

## 5. 学习闭环

截止封存规则补充：截止处理先解析同日已通过 validator 的 validated 计划；只有没有可用 validated 结果时，才封存不可执行的失败审计。历史 selection_source=fallback 与内部 RAW 模板目录保留原身份，但页面主状态统一为 no_ai_plan，不展示模板订单，也不把失败解释成 AI 主动持有。同日请求摘要核验通过、该请求绑定的 F 计划通过 validator 共用的来源摘要检查，且执行日封存文件尚未出现时，页面为 prepared_unsealed（结果待封存）。F 计划来源不可验证或摘要已变时，未封存页面显示 unavailable（计划不可用），保留旧请求供审计。执行日封存文件已存在但无法验证时，页面显示 unavailable（计划不可用）。

无计划日的连续性由既有账户 reducer 和账本维护，不依赖 RAW 模板订单：现金、持股、成本和批次不因缺计划改变，不追加成交；持仓按当日有效行情更新市值，行情缺失时等待。页面精确日期快照缺失时，必须把“账本可确认的最近持股/现金”和“今日估值/成交是否就绪”分开展示：允许读取请求日前最近一份经过来源校验的 A 账户快照作为持仓连续性参考，明确标注参考快照日期；不得把其中旧市值冒充今日市值、不得显示为今日可卖数量或今日完成账户。页面按精确日期读取账户时，文件名与 JSON 内的字符串 `as_of_date` 必须同时匹配请求日期；内容日期缺失、类型非法或不一致时沿用 `invalid`，不修改快照，也不回退无日期约束的 latest。恢复后从连续账户继续，禁止补记过去成交。内部 fallback 文件仍供冻结请求输入、validated 编译模板和 RAW 对照审计使用，不是 A 轨正式交易计划。失败审计独立列出精确计划日及执行日的全部可核验请求和各自 runner/validator 结果；匿名 selection 不猜测唯一请求，回执身份不闭合或缺失时明确未知。

实现口径补充：validator 在 `09:10` 前拒绝时只记录拒绝，不封存 fallback，后续盘前触发仍可重试同一 outbox；截止处理先再次查找同日已通过 validator 的 validated 结果，只有仍无可用结果时才封存 fallback。当前盘前外部取证由 allowlisted Tushare MCP 加一次有界原生网页搜索提供，并须通过既有时间、来源和适用范围校验；没有可信来源的隔夜或新闻事实明确作为缺口，不由模型记忆补齐。

生产侧 A 轨通过现有周/月 `performance-retro` 积累经验，F/A 同窗资金、收益、回撤和仓位事实继续由已有只读评价提供。完整 AI 历史交易回放已退役，不再设回放任务或续跑入口；历史行情统计与只读反例研究仍保留，不作为完整 AI 业务的无偏业绩证明。

- 每日：只记录点时输入、四席候选、统一账户最终取舍、采用与反对证据、失效条件、现金比较、AI 是否实际修改目标、执行和账户结果；不因单日盈亏修改规则。
- 周/月：由 `performance-retro` 阅读已有事实，先看统一账户 A-F，再看 A-R 实际修改日；前瞻评价仅从摘要校验通过的 validated response、target portfolio 和封存 final plan 投影正目标、买单、舒适价、理由、引用与采用的外部事实，AI据此复核成功与失败案例、暴露、尾损、换手、现金占用、增加标的数量和弱/旧证据使用。该投影不判断理由有效性、不重算收益，也不建立第二套评价器；缺少事实时明确报告 gap。复盘周期不等于固定收益验收窗口。
- 现有前瞻读板检查点为 5/20/60 个成熟 outcome 日：5 日只观察技术与风险；20 日首次形成同窗业务效果判断；60 日复核三个非重叠 20 日窗。未成熟时明确样本不足，不能通过选择其他天数改变既有准入结论。
- 影响业务语义、安全边界或输入/输出契约的 skill bundle 变更必须升级 policy version；仅技术性 bundle 内容变化由 request 的 bundle SHA 自动形成新的身份和评价段，不强制为了避免技术阻断而同步升 policy。新 policy 起窗后原则上冻结至 20 个有效 outcome 日，除非发现事实正确性、安全或执行缺陷，避免频繁升版使评价窗口永远不成熟。v21 属于账户目标语义和 F/A 数据边界修复，必须开启独立评价段；旧版本保持只读，不与 v21 混算。
- v30 的板块内部地位动态比较和板块轮动读法属于业务方法变更，必须与 `ai_trading_decision_p1_20261018_v30_sector_peer_methods_gpt6astra` 同时生效。v29 及更早 request、selection、response、history 保持只读；旧 outbox 不得因升版被改写或重新领取。A 纪元恢复使用现有 snapshot-seed 语义：旧 `accounts/A`、旧 fallback、未完成 finalizer inbox 先归档并保留摘要，再从正式账户指定 exact-date 快照建立新的 research-only A epoch；F 账户、正式计划和历史产物不改写。新纪元首日只作预滚动，收益结论仍须从其后真实 outcome 累积。
- 恢复入口为 `tools/recover_ai_trading_decision_epoch.py` 的 `plan` 和 `apply`，仅用于已授权的一次性维护；执行前必须确认 Windows host runner 没有活动请求，prepare 锁不覆盖主机写 inbox。每次尝试使用独立恢复编号，失败归档和已完成归档均保留；新事件出现后不得覆盖新账户。
- 恢复预演的 `ready` 表示正式种子和归档源已就绪。切换纪元会使绑定旧账户的盘前请求在 finalizer 返回 `input_unavailable`，旧 outbox 保留供审计。若需要让已发请求继续有效，在其自然结转后再核对下一交接日。

市场状态由 `market-research` 综合趋势、广度、板块、资金、波动和隔夜/政策证据形成判断。Python `MarketEnv` 只提供可审计事实和历史标签，不单独决定策略是否启用；AI 必须记录状态依据、适用规则和不确定性。

`ai_trading_decision_model_input_allowlist_v10` 在同一 compact request 主链内可选投影两类本地点时事实：eligible symbol 对应的 `funding`（当日个股资金流及大/中/小单净额）和 `sector_membership`（不晚于 as-of 的 `stock_basic` 行业、`ths_member` 成员代码及按同样点时约束从 `ths_index` 映射的板块名称）。`ths_member.con_name` 是成分股票名，不能当板块名；缺少可信索引时只保留行业和 evidence gap。两类事实都必须通过文件摘要、修改时间 PIT、字段白名单和覆盖率检查；缺失、晚到、未来快照或部分覆盖只记录 evidence gap，不伪造空值，也不阻断 F/A 主链。它们是对既有 evidence plane 的增量输入，不新增 producer、账户、订单、validator 或第二套 AI 请求链。

allowlist v10 修正板块归属预览：`ths_index.type` 只取 `I` 行业与 `N` 概念；N 类仍可能混有宽基指数成分标签，名称明确以“样本股”或“成份股”结尾者不投影，其余风格或主题标签也只能当作供应商归属，不能直接当产业板块。从 I/N 两类各取最多 3 个，按指数成分数由少到多作为较具体的归属样本，不足 6 个时从另一类补足。`ths_member_count` 只计可投影的归属，预览项保留 `code/name/type`，截断标志说明尚有未展示的归属。成分数仅用于避免通用大板块占满预览，不是板块强度、当日资金、公司主营关联或买入信号；AI 仍须按 `market-research` 对当前强度及公司关联另行核实。索引缺类型或无法匹配时保留已确认的 `stock_basic.industry` 并报告 gap。此修复在 v27 首次真实盘前 request 之前完成，不改 policy、账户或旧历史。
- `performance-retro` 只提出最小修订候选；任何 skill 或交易体系规则变更都需要人工审核、独立修改和 Docker 验证。

项目现有历史行情可立即用于条件概率、收益/MFE/MAE/回撤分布和价格区间，不需要等待 A 轨积累。外网和 MCP 用于补充今天的点时条件，不能凭空增加历史同口径样本。未来 A 轨样本只用于验证 AI 是否把历史概率、实时资金、新闻和政策证据用对了；在完成校准前，AI 对今天的主观判断只给证据强弱和条件，不冒充数值概率。历史经验频率必须同时给样本数和区间。

这里不要求“等时间自然积累后才计算概率”。本地长期行情可以立即做 walk-forward 条件频率和校准；MCP/互联网可补齐今天的板块、资金、公告和政策条件。限制只针对把云端 AI 的一句主观判断直接写成精确百分比：除非该类输出已经用点时历史样本验证过校准误差，否则它只能作为对历史分布的有来源修正，不能与统计频率混写。

## 6. 目录职责与生命周期

- `runtime/outbox/`：可信 compact request。
- `runtime/inbox/`：不可信模型响应、runner/validator/finalizer receipt 和单次临时 workspace。
- `runtime/history/`：通过 Docker validator 的不可变响应、目标和 manifest。
- 历史 `validated` 计划的 JSON 与 digest 不可改写；交易计划页只读解析时会移除已知的旧 fallback 诊断字段，并按该计划实际 `trading_plan.orders` 重新显示订单计数。该投影不写回文件、不改变 selection、账户或前瞻评价事实。
- 交易计划页 A 轨摘要只读投影同日 validated manifest 的外部证据数和 runner 工具活动；本次到期扫描状态只读当前 request 的 runner receipt 并核对身份，日期级扫描回执仅用于七天周期。同日其他 request 的扫描尝试不能冒充本次尝试；未观察到事件类工具调用时提示未完成，普通行情调用不能替代扫描。零外部证据不等于未尝试扫描；旧记录缺工具名或回执时显示未知。
- `runtime/accounts/A/`：A 轨独立账户 epoch、事件账本和 exact-date 快照；R 不拥有运行时账户。迁移前 R 账户与切换前 A 四席账户已完成一次性清理，不得恢复或作为运行时账户读取。
- `runtime/accounts/A/` 的统一账户纪元从切换实施日起生效；切换前历史不得改写成统一账户历史。统一账户的机器事实仍是 JSON/账本，Markdown 仅作读板。
- 团队暴露/预算快照的路径跟随账户来源：正式 `runtime_data/accounting` 只能写正式 `runtime_data/team_*`；A 隔离账户只能写自身账户根的 `reports/team_account_exposure/` 和 `reports/team_seat_budget/`。R 为 F_RAW 只读投影，无账户预算或收益账本。无法解析合法账户根时直接失败，禁止回退正式路径或与其他 lane 共用 `last` 文件。正式 Context Hub 读板还会校验 `inputs.account_source`，非正式或来源不明的快照不能进入正式计划输入。
- runtime/plans/R/：生产 F 同日冻结的完整 RAW 研究只读投影；每份投影固定并复核正式 F 文件摘要，对 AI 只暴露策略意图字段，不暴露 F 持仓、成本、可卖数量、锁仓或派生动作。A fallback 由 ai_trading_decision_fallback_compiler.py 按股票合并四席意图，并仅在 A 独立统一账户上调用一次订单构建器；其来源摘要、编译器版本、生成配置和账户上限共同构成复用身份。fallback 是非 AI RAW 模板和失败审计，execution_allowed=false，不参与 A 账户订单执行；账户另走无订单结转。
- `runtime/plans/A/{fallback,validated}/`：A 轨内部 RAW 模板、失败审计与验证后业务计划（当前发布边界为非正式）。`fallback` 不作为页面主计划，不产生 A 账户订单或成交记账。
- 一次性 legacy 清理已于 2026-09-18 完成：固定 9 个迁移前账户、计划和选择目录已物理删除，`runtime/automation/legacy_cleanup_completed.json` 是唯一完成证据。相关路径不是当前入口，resolver、调度和评价均不得读取或恢复；一次性清理工具及其周期调用已退役，数据健康任务不再重复执行已完成迁移。
- `runtime/execution_selections/A/`：次日一次性 A 轨选择。
  旧 snapshot-seed 选择记录若仅缺少 `_snapshot_v1` 后缀，按已知迁移兼容口径只读接受；新记录始终写完整 epoch 身份，其他不匹配仍失败关闭。
- runtime/execution_market_snapshots/：A 账户推进使用的不可变执行行情事实；R 只共享冻结执行条件身份，不形成成交账户或收益曲线。
- `runtime/watchlist/`：唯一关注股 store 与 exact-date 日报告；不保存仓位、订单或自动买入状态。
- `runtime/_tmp/`：日常主机注册/运行校验等一次性运维暂存；不属于决策、账户或收益证据来源。终态文件须先核对是否承担审计价值，再按明确授权清理；不得被新消费者读取。
- `system/`：经人工审核的 AI 交易规则 SSOT。
- `skills/`：AI 方法源码；每日决策、关注研究、复盘和离线研究按职责分开。
- `test/`：可重建的测试夹具、smoke 和任务注册审计；不得冒充连续账户或收益证据。

`runtime/` 中只有明确未完成的 staging/ephemeral 内容可按临时文件处理。validated history、账户、账本、计划、选择和执行快照不得自动清理。

`runtime/inbox/*/runner_workspace/.agents/skills/` 是按冻结 bundle 生成的单次发现映射，源码 SSOT 始终只有 `ai_trading/skills/`；历史 workspace 只用于审计。

## 事件风险事实层

- `runtime/event-risk/events.jsonl` 是 AI 线唯一的跨日解禁/减持/定增/配股/停复牌等事件事实台账；它不属于账户、订单或交易计划 SSOT。尚未发现任何经 validator 核实的事件时，该空台账文件可以不存在；此时 `scan_receipts/` 仍是扫描尝试状态的事实来源，不能把文件缺失当成扫描完成。
- 事件由已通过 validator 的 `market-research` 外部证据幂等写入；同一 `event_id` 内容冲突会拒绝写入，不会静默覆盖旧事实。
- 日级 AI 请求只读取与当前持仓、候选和关注股匹配且观察日期不晚于计划日的 active 事件；事件过期、冲突或来源不足只作为证据缺口。
- 台账超过 7 天未更新时，下一次日级盘前请求将 `scan_due=true`，要求在有界范围内完成一次周度扫描；判断日期使用该请求的下一实际执行日，而不是节假日前冻结本地事实的 `as_of_date`，避免长假后仍误判为未到期。扫描范围不是全市场，优先 T-10/T-15 的持仓/候选与近期异常标的；官方/MCP 事实优先，搜索结果必须再由官方或一级来源确认。
- `scan_due=true` 时，普通行情/资金工具活动不算事件扫描；只有 runner 观察到事件类 MCP 工具或有界网页搜索的调用，才写 `scan_receipts/<date>.json` 的 `status=attempted` 并推进 7 天周期。到期计算优先使用回执的实际 `observed_at` 日期，文件名仅作兼容回退；未观察到此类调用时记 `not_observed` 并继续催办；`attempted` 仅证明尝试，不证明搜索成功、范围完整或没有风险事件。validator 仍可保留合法的零暴露/证据缺口结果，不把扫描状态升级为交易硬门禁。
- 事件事实只能影响 AI 的暂停新增、降低目标、等待确认或重新检查判断，不自动生成卖出指令，也不改变 F/R、selector、RL、正式账户和调度主链。

## 7. 运维与当前状态查询

- policy、模型、盘前窗口和开关：`config/ai_trading_decision_policy.json`
- 当前输出机器契约：`config/schemas/trading_decision_v2.schema.json`；v1 仅保留旧历史只读兼容。
- Windows 注册入口：`tools/windows/register_ai_trading_decision_task.ps1`。首次注册可直接启动该脚本；当前会话不是管理员时脚本自动请求一次 UAC，用户确认后完成 SYSTEM 任务注册，不需要手工拼写 CLI。UAC 被取消或非交互环境无法弹窗时必须明确失败；日常调度不依赖人工 CLI。
- 日级 SYSTEM 任务固定在交易日盘前 `06:30` 起按默认 20 分钟间隔尝试，并增加 `09:00`、`09:05` 恢复轮询、`09:10` 截止轮询和 `09:15` 收尾轮询（常规触发序列为 `06:30/06:50/07:10/07:30/07:50/08:10/08:30/08:50/09:00/09:05/09:10/09:15`）。`09:10` 是模型决策截止时间，`09:15` 只用于收敛已在途的截止前请求，不会延长外部证据窗口或重新生成当天执行选择；固定时刻避免下午重注册把次日首轮也推迟到下午。网络类 `retryable_failure` 和截止前 validator 拒绝会由后续触发自动重试同一冻结 request；认证失败、输入/契约错误不会伪装成可重试成功。每次普通领取前先由同一 Docker producer 按交易日历和 canonical F/selector 幂等确保当日已有当前 policy/bundle outbox，因而昨晚 prepare 失败或盘前升版不会让任务只看旧 request 后空跑；已封存、非交易日或输入错误均关闭式停止，不重跑 F。重复触发由单实例和既有 request 状态收敛，不产生第二套请求。若传统计划在早晨补跑完成，下一次尚未截止的触发会读取其实际完成时间对应的新冻结输入；`09:10` 后不再改写当天执行选择。
- Windows runner：`tools/windows/run_ai_trading_decision_host.ps1`。注册任务会显式传入项目根目录；直接用 `-File` 手工检查时若省略 `-ProjectRoot`，runner 会在参数绑定后按自身位置解析同一仓库根目录，避免手工恢复与正式任务使用不同默认值。 普通盘前任务调用 Docker 准备 outbox 时，传输异常会在既有 `automation/decision_shadow_last.json` 记录 `unavailable` 和可公开原因，任务以失败退出。 Docker 正常返回当前执行日的 `busy` 或 `input_unavailable` 时，同一回执记录对应的准备状态，任务仍以失败退出并沿现有计划重试。
- 本地模型统一入口：`ai_local/run_local_model_assistant.py`；当前默认读取 `qwen3.8-codefix:27b` 和本机 Ollama。可用 `TRAD_LOCAL_MODEL`、`TRAD_OLLAMA_ENDPOINT` 或对应 CLI 参数显式覆盖；入口先检查 `/api/tags`，不自动切换模型。模型名称只是当前配置，不是长期接口名。
- Docker 日级 producer/finalizer：`tools/run_ai_trading_decision_shadow.py`
  - 无有效 AI 计划时不执行订单。现金和持股不变，但持仓仍需按当日收盘价估值；AI 全持有和部分调仓也共用这一就绪检查，覆盖没有订单的持仓。普通当日行情缺口先等待，不写账或生成完成快照；复用现有 named-seat 行情及停牌语义与晚间导出重试，只有确认当日停牌才可沿用前收。空仓无需估值行情，买卖仍通过原执行校验；不新增任务或账户，不改冻结历史和执行行情。
- 前瞻评价：`tools/show_ai_trading_decision_forward_evaluation.py`；默认检查当前连续共同窗口，排查单段历史时可附加 `--outcome-end-date YYYY-MM-DD` 做只读截止定位。该参数只缩小观察范围，不放宽 validator、PIT、账户血缘或成熟度要求。统一 A 快照若保留旧四席空键，只按 team 账户计算，不把空键当作 named-seat 指标；只有四席在整个窗口均有正 NAV 才输出逐席指标。封存 A 计划有订单却既无合法完成回执，也无同计划 hash、计划日和执行日的对应 fill 时，该日及其后的连续账户窗口会列入 excluded evidence；已存在但非法的完成回执同样不能用对应 fill 绕过。不满足执行证据的账户窗口不进入 A-F 收益或有效 outcome 计数；A-R/F-R 仍只按可用的目标和订单事实做动作归因，不把缺失成交推算成收益。
  - 新的统一 A 前瞻执行复用同一账本的 `execution_receipt`，绑定 epoch、精确日期、final 内容、执行输入与成交/拒单计数；合法全拒单可据此证明执行完成。回执已写而快照未完成时沿原结果恢复，不再次撮合；旧历史不补造回执，旧非空零成交仍不可用。首次新事件入账后回滚必须使用兼容读取器，不能删除事件或重置 epoch。
  - fallback 日只能以无成交结转作为有效账户 outcome，不能因 RAW 审计计划含订单而要求或接受成交。若该日有任何 A fill，或 validated 日混入来源路径为 fallback 的 fill，现有执行证据返回 `fallback_fill_observed`，该日及其后的连续收益证据不可用；同一账户 epoch 内不能通过 policy、模型身份换段或授权补跑预滚动消除此前异常。不可执行的 validated 计划出现成交同样处理。保留真实 validator 调用事实，不静默过滤成交来伪造收益，也不改写账本、历史快照或已封存计划；具体执行许可和评价边界以 PROJECT_CONTRACTS.md 的“A 轨执行边界补充”为准。
- 关注股维护：`tools/run_ai_stock_watch_maintenance.py`（已并入日级 prepare，不单独注册任务）
- 周/月复盘：`tools/run_ai_trading_performance_retro.py`。如果周期最后一个交易日早于当前 A 账户的种子日，prepare 返回 `period_before_current_a_epoch`，保留既有封存证据。没有封存证据时，定时任务只写跳过回执，不生成该周期的评价材料。跳过时不调用云端复盘。其他周期继续执行原有的封存证据一致性检查。
- 周/月 Windows 任务注册：`tools/windows/register_ai_trading_performance_retro_tasks.ps1`。注册器必须像日级任务一样解析稳定 `codex.cmd`、核对 policy 冻结的 CLI 版本并在输出中记录命令和版本；禁止把 Codex Desktop 的版本化安装目录固化为长期任务 action。月度任务使用每周六触发器只是为了兼容 Windows `ScheduledTasks` 模块，实际由 `previous_complete_month` 幂等护栏保证每个完整月份只处理一次。
- 数据健康任务注册：`tools/windows/register_ai_data_health_tasks.ps1`
- 数据健康主机 runner：`tools/windows/run_ai_data_health_host.ps1`。与日级 AI runner 一样，注册任务显式传根目录，直接运行时可省略 `-ProjectRoot` 并按脚本位置解析；业务执行仍统一进入 Docker/app，不允许以宿主机结果替代正式验收。
- 数据健康 Docker 入口：`tools/run_ai_data_health_check.py`（仅复用统一 coverage audit / downloader；按存储语义检查日快照、全局快照和季报期快照，并通过 scheduler inbox 做已有规则支持的有界补缺；margin 缺文件或交易所不完整时使用 `force_download` 重拉并复验，若下一交易日 `08:45` 发布窗口尚未到达则同一 request 通过 `not_before` 延后消费，不先做注定为空的调用；当前日缺口只记录为 deferred；季报 `partial` 先报告，必须走 period-aware scheduler 补齐；不参与交易或训练）

健康任务对同一日期/季度使用确定性 request_id。`accepted` 只表示 scheduler 已接收，不是下载完成；成功或不可重试终态幂等跳过，真实失败最多使用 `retry2/retry3` 两个新 identity，达到上限后停止。这样每日与周度任务可安全重复运行，既不会永久压住可修缺口，也不会为同一缺口无限堆积任务。`--dry-run` 仅做本地覆盖事实审计，不装配下载服务、不取锁、不清理状态记录或写入任何业务产物；并发状态、供应商发布时间与可选 CYQ 股票池范围不检查，其缺口列表不是正式补缺清单预演。

数据健康的“所有类型”口径按存储语义覆盖，而不是把每种数据都伪装成按交易日文件：`date_based` 检查交易日和必要字段；`global_versioned` 检查截至 `as_of` 可用的最新版本；`symbol_based` 仅按现有基础股票池/候选池抽样或定向检查；`period_based` 复用报告期和 PIT 新鲜度；`NEWS/POLICY` 标记为 `external_runtime_only`，由 AI 运行时通过当前明确配置的 Tushare MCP 和一次有界原生网页搜索获取，不进入本地下载补缺；`INDEX_MINUTE_30M` 标记为 `retired_not_auto_repair`。自动补缺只允许已有统一 handler、日期语义明确且可有界执行的类型，健康审计本身不得直接发起长时间全量下载。

数据健康审计对 `global_versioned` 数据（如板块列表/成分、股票基本信息）严格按请求的 `as_of` 日期选取不晚于该日的最新版本；晚于 `as_of` 的文件只作为未来版本诊断，不得进入历史回放或 RL 输入。若目录只有未来版本，状态为 `future_only`，不会伪装成已就绪。

季报财务指标（`fina_indicator`）属于 `period_based`。发现过披露期半成品时，只能提交 `data_download` 的 `download_mode=quarterly_repair` 请求，携带一个合法季度末 `period`（`0331/0630/0930/1231`）；scheduler 调用事务式 repair，覆盖率不足、空结果或写盘失败均保留旧文件，合格结果才原子替换。该模式不改变 daily/initial_download，也不由审计脚本直接联网长跑。
- 页面：交易计划页按“传统业务 / AI 业务线”上下分区。传统区显示正式账户、当前持仓、正式计划订单，以及默认可见的四席当前冠军与 current-incumbents policy RAW fair25d 研究表现；AI 区用同一种账户摘要、持仓和订单样式显示隔离 A 轨。A 轨主订单表只在 selection 为 validated 时读取同计划日 `trading_plan_final.json::trading_plan.orders`；无有效 AI 计划显示 `no_ai_plan` 和独立失败审计，不展示 RAW 模板订单、不解释为 AI 主动持有；连续账户参考与本日快照分清日期。账户最终目标读取 validated target plan 顶层 `portfolio_targets`，四席候选仅在技术明细中展示其是否被账户组合采纳。两区继续明确账户隔离，股票统一显示中文名称和代码。

新窗口不得根据历史回执或文件存在推断当前任务可用。必须实时查询 Windows 任务、policy、最新 runner/validator receipt、validated manifest 和前瞻评价状态。主机任务不存在、当前 policy version 没有真实 validated 样本或成熟 outcome 不足时，只能表述为对应能力尚未完成运行验收。

前瞻评价须读取当前 `inbox/<request_id>/validator_receipt.json`，确认 `status=validated` 且回执内的 `request_id` 与封存请求一致。回执缺失、校验失败或请求身份不符时，即使历史 manifest 仍写着 `validated`，该日也标记为无效或不可用，不能进入 AI 有效样本、A-F 账户评价、A-R 动作归因或规则晋级。

`policy_version` 用于人类识别重大策略发布；每个 request 还冻结 policy 内容、transport/provider/model/reasoning 和 skill/reference/schema bundle 的完整摘要。内容变化会自然形成新 request，producer 不因忘记同步升级 `policy_version` 阻断当天调用；前瞻评价按完整身份摘要自动开始新连续段，不混算、不改写旧段。人工授权补跑只能复用同一冻结本地输入，外部证据截止仍为原执行日 `09:10`，且固定 `alpha_eligible=false`。

当前 policy 为 `ai_trading_decision_p1_20261018_v30_sector_peer_methods_gpt6astra`。v30 吸收板块内部地位动态比较和板块轮动读法；它不放宽证据要求、不改变账户或订单语义。

自动化职责保持最小：日级任务自动运行 discovery、research、decision、stock-watch 维护和 A 轨封存；周/月任务只生成归因与改进候选；`offline-research` 保持问题驱动的按需任务。没有明确研究问题时自动扫描产业和交易方法，会增加噪声、成本和追热点偏差，因此不做定时任务。

## 8. 数据与安全边界

- 唯一交易日历为 `trad_data/unified/trading_calendar.csv`，AI 分支不得复制第二份。
- Tushare URL/token、模型 key 和含凭据代理不得持久化到本目录、receipt 或任务 XML。
- 当前用户从 Process/User 环境读取凭据；SYSTEM 只读取注册时冻结的用户 SID 对应用户环境。用户 hive 未加载时，runner 临时挂载该用户 `NTUSER.DAT`，读取后立即卸载；不回退 SYSTEM/Machine，不把值写入任务 XML、回执或项目文件。
- `trading_system` 只作为设计参考和一次性配置来源，不是运行时数据源；本目录不得读取或写入其 context、docs、cache、账户、股票池或业务产物。
- 正式 F 轨、正式账户、订单、selector/RL registry/latest/history/manifest 不消费本目录的 research-only 规则或运行产物。

正式契约以 `docs/architecture/PROJECT_CONTRACTS.md` 和 `docs/architecture/repo_entrypoints.md` 为准。
