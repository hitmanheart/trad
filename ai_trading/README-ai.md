# AI Trading Workspace

文件路径：`ai_trading/README-ai.md`

文件职责：作为 trad 项目 AI 业务分支的唯一导航，说明业务目标、职责边界、skills、运行目录、评价闭环和运维入口。

## 1. 业务目标与非目标

目标是让云端 AI 直接参与每日组合决策，同时复用 trad 已有的点时数据、四席风格、风控、执行、账户和评价能力。AI 分支必须回答两个问题：AI 是否真正改变了可执行操作，以及这些改变是否改善收益、回撤和稳定性。

本分支不是第二套正式交易系统，不替换或回写正式 F 轨，不重训 selector/RL，不新增撮合器、账户、收益算法或交易日历。A 轨是可在 UI 展示、按日独立计算资金/持仓/成交并持续跟踪的 AI 业务轨；`research_only` 只表示发布边界（当前不晋级正式 registry/资金主链），不表示“没有业务流程”或“只做静态研究”。

## 2. F/R/A 人话定义

- `F`（Formal）：现行正式 selector、RL 和下游业务形成的正式计划与正式模拟账户事实。
- `R`（RAW）：复用同一 selector/RL 的完整原始策略目标，但不经过 AI 修订的隔离研究对照。
- `A`（AI）：在 R 的同日 RAW、本地事实、隔离账户和盘前外部证据上，由 AI 修订后的独立业务组合；其账户、资金、持仓、成交和 UI 读板均由 A 自己持续维护。
- 主业务比较是 `A-F`，回答 AI 分支整体是否优于现行正式流程。
- `A-R` 只归因 AI 覆盖 RAW 的增量，`F-R` 只解释现行下游相对 RAW 做了什么；两者不是新的正式冠军口径。A 的业务事实可运行、可展示、可持续记账，但在发布边界解除前仍不得写入 F 的正式账户或 registry。

对用户的主读板只需看“两条业务线”：传统 F 线与 AI A 线。R 线保留为内部根因诊断，用来区分 AI 改动和原有下游处理，不把比较页面扩展成三套或更多主业务。AI 通过 `performance-retro` 只读读取统一事实，解释收益、回撤、换手、暴露和差异原因；确定性代码只计算不可替代的原始指标和安全校验。

## 3. 当前 skills 与关系

- `skills/stock-discovery/`：每日有界额外选股。每席只比较 canonical exact-date rank `21..28`，按席位风格、流动性、波动、价格阶段、下行风险和组合重复度筛选；每席最多 1 只、四席合计最多 2 只，允许全不选。它只提名，不直接生成仓位。
- `skills/market-research/`：盘前有界取证。消费冻结本地事实和 discovery 提名，按需调用 trad 自有 Tushare MCP 和 WebSearch，补充市场、板块、资金、公告、新闻、政策和隔夜传导证据；不生成仓位。
- `skills/trading-decision/`：四席 A 轨业务组合裁决。只消费 compact request 和同次调用冻结的外部证据，形成 A 轨目标；不抓取数据、不写账户、不下单。A 轨目标经确定性 compiler 复用原交易计划生成与执行能力。
- `skills/stock-watch/`：非持仓关注研究。维护人工指定、受控 discovery 和完整清仓股票，生成 H1/H5/H10/H20 历史条件分布、价格区间、触线与事件失效状态；触线不自动买入。
- `skills/performance-retro/`：同窗 F/R/A 后验治理。只在成熟检查点归因收益、回撤、换手、暴露、fallback 和实际修改，提出规则或 skill 修订候选；不参与每日决策，不自动发布规则。
- `skills/independent-opportunity-research/`：AI 业务线的独立机会研究能力。允许跳出 selector 候选池，用 trad 本地数据和按需 MCP/WebSearch 发现股票、分析市场/板块/资金/新闻政策并形成纸面买卖方案；当前不直接进入 A 轨账户或 F/R/A 归因。
- `skills/offline-research/`：按需产业链或交易方法研究。核验原始材料并用 trad 自有历史数据找反例，只产候选，不进入每日关键路径。
- `system/trading_system.md`：trad AI 交易体系唯一规则 SSOT。保存经审核的候选、试用、生效、降级和退役规则；skill 只保存方法，不复制规则正文。

### 3.4 长期交易记忆的唯一链路

AI 业务不另建第二套“记忆库”。长期积累统一沿用项目已有认知链：

`facts -> review_case_pack -> review_memory / strategy_quality -> trading_system.md`

- `facts`：当日点时市场、计划、执行、账户和结果事实，只能由确定性业务链生成。
- `review_case_pack`：把事实整理成可复核案例，是记忆层唯一上游。
- `review_memory`：累计重复模式、失败类型和适用条件，属于经验记忆。
- `strategy_quality`：记录当前最需要修复的问题和证据强度，不直接改交易规则。
- `trading_system.md`：唯一保存经人工审核、已验证的交易规则；候选经验不得直接生效。

每日决策读取当前规则和相关历史案例；日终只写事实与复盘材料；周/月复盘提出候选。任何模型（云端或本地）都只能生成候选和解释，不能直接修改规则、账户、订单或正式模型。模型更换不会改变记忆格式、生命周期和回滚方式。

### 3.2 本地模型助手

本地模型助手只承担低成本的只读整理、契约初筛和反例提示；主 AI 负责任务信封、事实复核、复杂判断和最终修改。统一边界、输出格式、失败升级和留痕目录见 [本地模型助手运行规范](../ai_local/本地模型助手运行规范.md)。调用入口是 `ai_local/run_local_model_assistant.py`，它会自动加载规范、探测 Ollama 服务和模型、校验 JSON 回执，并在服务未启动或模型变更时给出明确提示。本地模型输出永远是 research-only，不直接进入正式账户、订单、模型 registry 或交易体系规则。

### 3.1 AI 额外选股的真实口径

当前 `stock-discovery` 不是全市场自由荐股，而是对原 selector 边界外的一小段候选做可归因挑战：

1. 每席只读取同日 canonical selector 的 rank `21..28`，不读取未来数据，不联网扩股池。
2. 先做硬否决：候选身份或字段不完整、流动性不足、波动/下行风险与席位不匹配、价格阶段过度拥挤、与现有持仓暴露高度重复时不提名。
3. 再做同席比较：综合 selector rank/score、60 日成交额、流通市值、20 日收益与波动、席位风格、账户状态及已有股性/价格结构证据；rank 或单一分数不能直接决定买入。
4. 每席最多提名 1 只，四席合计最多 2 个“席位-股票”提名，允许 0 只。提名只进入联网补证和组合裁决，最终正仓还必须通过外部事实、账户、组合和 compiler 约束。
5. 不设“第五席 AI 股票”。无法匹配四席风格的股票只有关注价值，没有明确账户、风险预算和评价口径，暂不进入可执行 A 轨。

该边界优先解决“AI 能否在可比较条件下补回 selector Top20 漏选”，尚不等于完整的 AI 自主全市场发现。只有至少 30 个成熟 outcome 日证明 discovery 有实际执行覆盖且 A-R/A-F 的收益或风险有增量价值，才评审扩大 rank 范围或名额；否则维持或收窄。

### 3.2 AI 业务线的独立机会研究能力

`stock-discovery` 的受控 rank 21–28 增量和独立机会研究是两个不同问题：前者为了 F/R/A 可归因，后者为了让 AI 不受 selector 边界限制地寻找新机会、评估买卖动作并发现传统链路盲点。后者使用 `independent-opportunity-research` skill：先用本地宽数据筛出有限深研名单，再对不超过 8 个标的按需调用 MCP/WebSearch，输出市场状态、板块传导、个股事实、动作、价格区间和失效条件。结果只写 `ai_trading/runtime/independent_research/`，可供人工阅读、周度复盘和严格 PIT replay；当前不改变 A 轨、F/R 账户、selector/RL 或正式 registry。它是 AI 业务线的能力储备，不另设业务 lane、账户或执行器；成熟后如需进入 A，必须受控扩展现有候选边界。没有明确研究问题时不做无界全市场长篇扫描，以控制成本和噪声。

### 3.3 对 trading_system 的借鉴与拒绝复制

`G:/gp/trading_system` 当前有 9 个正式业务 skill。trad 只借鉴分析维度和闭环纪律，不读取其运行数据，也不复制其个人规则：

| 参考 skill | trad 落点 | 取舍 |
|---|---|---|
| `morning-briefing` | `market-research` + `trading-decision` | 已借市场/广度、隔夜行业传导、板块、资金、政策新闻、公告和逐股位置；不复制长篇早报或双模型报告 |
| `daily-review` | A 轨日事实 + `performance-retro` | 已借计划/执行分离和点时归因；不因单日盈亏改规则 |
| `weekly-retro` / `monthly-retro` | `performance-retro` | 已借周/月 PDCA、反例和删减纪律；以 F/R/A 同窗证据替代个人账户口径 |
| `stock-checkup` | `stock-watch` + `trading-decision` | 已借股性、价格区间、公告/供给风险和失效条件；持仓与关注互斥 |
| `industry-chain-research` / `research-methodology` | `offline-research` | 已借 BOM、业务映射、原始材料核验和本地证伪；按需运行，不延长盘前链 |
| `personal-trading-system` | `system/trading_system.md` | 只借规则生命周期和行为闭环；不复制个人券商行为、`PTS-*` 或阈值 |
| `18_交易事件日历` + `16_市场预警检查项` | `market-research` + `stock-watch` | 借鉴事件日期、解禁/融资/宏观窗口和风险预警；只转成当日有来源的事实与条件，不复制另一项目的日历文件或预警台账 |
| `session-start` | 现有 UI、receipt、manifest | 不复制；已有运行状态入口，新增会重复 |

尚未完整借入的是跨日活跃事件连续性和固定热点源主动覆盖。当前每日会检查候选相关公告、政策、新闻、供给风险及隔夜传导，`stock-watch` 也能让已核实事件使价格线失效，但没有复制另一项目的长期消息台账。交易日历和风险预警采用轻量落地：`market-research` 在盘前读取 trad 自有交易日历，并检查未来 1--10 个交易日的已知宏观/解禁/融资/公告窗口；只把有来源、日期明确、与候选或市场相关的事件写入当次证据，`stock-watch` 负责把事件转为个股失效条件。每周 `performance-retro` 统计漏报、误报和过期事件，连续两次有证据的问题才修订 skill；不新建第二套日历或永久预警脚本。

关系固定为：

```text
stock-watch 日维护 -> compact request
                         |
                         v
stock-discovery -> market-research -> trading-decision -> validator/compiler -> A 轨执行与记账
                                                                         |
F/R/A 成熟前瞻结果 -> performance-retro -> 人工审核 -> trading_system.md / skill 修订

offline-research -> 可验证研究候选 -> 人工审核；不直接进入每日目标

本地宽数据 + 按需 MCP/WebSearch -> independent-opportunity-research -> 只读纸面方案/独立 replay -> 人工审核或 performance-retro；不进入 F/R/A 主链
```

上述能力已完成代码、schema、validator/compiler、policy version 和定向测试接线；这表示“可运行”，不等于已经证明赚钱。研究账户成交在写账前必须完整保留六项 `source_*` provenance；历史上缺字段的 R/A 账本只能标记为不可归因，不能通过补写字段伪装成有效收益证据，必须在新的隔离账户重建后再使用。是否具备真实运行能力仍以当前 SYSTEM 任务、runner/validator receipt、validated manifest 和成熟前瞻结果为准。

F/R/A 比较采用“脚本产事实、AI 做解释”的分工：现有前瞻评价服务只负责从账户快照、成交、计划和回执计算可审计指标；AI/`performance-retro` 负责阅读统一结果、判断差异、分析根因和提出候选。不得为了让 AI 工作而删除收益、回撤、费用、换手或 PIT 校验等确定性事实计算。只有确认无消费者的重复叙述脚本或旁路报告，才可在迁移读板后退役；当前没有这样的已证实重复入口。

## 4. 每日单链

```text
正式 plan export 后冻结 selector + policy RAW + A 账户 + 本地市场/股性事实
  -> execution date 06:30-09:10 盘前窗口
  -> stock-discovery 有界提名
  -> market-research 有界补证
  -> trading-decision 四席目标
  -> Docker validator
  -> validated 或 fallback selection
  -> 次一交易日隔离执行、账户记账和 F/R/A 前瞻评价
```

每日三个决策 skill 在同一个 runner 内串行协作，固定顺序为 `stock-discovery -> market-research -> trading-decision`，复用同一 request、schema、validator、研究账户和 Windows 任务。stock-watch 由同一个日级 shadow prepare 在 A exact-date 账户形成后、request 冻结前 best-effort 维护；失败只形成 warning/gap，不注册独立任务。prepare 由 research root 下的进程锁串行化，锁忙时显式返回 busy 并按既有任务重试，避免 R/A 账户半日写入。禁止为 MCP、WebSearch、新模型或新 skill 复制第二套 AI 业务链。

晚间 `decision_cutoff` 冻结本地输入；次日盘前窗口只补隔夜或盘前外部证据。validator 以 runner 实际完成时间与 `09:10` deadline 的较早者作为证据最晚时间。成功或终态失败后立即封存 validated/fallback selection，迟到结果不得改写已封存执行。

## 5. 学习闭环

### 当前历史回放任务（新窗口续跑入口）

当前 research-only 回放根为 `ai_trading/runtime/replay/runs/ai_business_pit_20260906_10eligible_v1/`，窗口为 10 个 PIT 合格决策日（2026-08-12、08-13、08-17、08-18、08-19、08-20、08-21、08-24、08-25、08-26）。先读根 `manifest.json`：`mode`、`status`、`model_call_performed` 和各日 `inbox/*/runner_receipt.json` / `shadow_finalize_receipt.json` 是唯一状态依据。续跑入口为 `tools/run_ai_trading_decision_historical_replay_orchestrator.py`；逐日调用使用 `tools/run_ai_trading_decision_shadow.py` 和 `tools/windows/run_ai_trading_decision_host.ps1 -HistoricalReplay`。只有 10 日均 materialized 后，才可运行前瞻评价和生成规则候选；不得把 `pit_preflight` 或 partial 当成收益结论。

- 每日：只记录点时输入、采用证据、AI 是否实际修改目标、执行和账户结果；不因单日盈亏修改规则。
- 第 5 个成熟 outcome 日：只检查调用、fallback、未来泄漏、修改覆盖和风险读板，不判断 alpha。
- 第 10 个成熟 outcome 日：快速判断 stop、narrow、observe 或 continue。
- 第 30 个成熟 outcome 日：在不超过 30 日的滚动窗口内，按 AI 综合判断的市场状态分层复核收益、回撤、换手和失败模式；不要求规则在所有状态都有效。
- 不默认运行超过 30 日的窗口；只有明确要验证跨状态迁移时，才做一次性定向扩展，并说明问题和停止条件。

市场状态由 `market-research` 综合趋势、广度、板块、资金、波动和隔夜/政策证据形成判断。Python `MarketEnv` 只提供可审计事实和历史标签，不单独决定策略是否启用；AI 必须记录状态依据、适用规则和不确定性。
- `performance-retro` 只提出最小修订候选；任何 skill 或交易体系规则变更都需要人工审核、独立修改和 Docker 验证。

项目现有历史行情可立即用于条件概率、收益/MFE/MAE/回撤分布和价格区间，不需要等待 A 轨积累。外网和 MCP 用于补充今天的点时条件，不能凭空增加历史同口径样本。未来 A 轨样本只用于验证 AI 是否把历史概率、实时资金、新闻和政策证据用对了；在完成校准前，AI 对今天的主观判断只给证据强弱和条件，不冒充数值概率。历史经验频率必须同时给样本数和区间。

这里不要求“等时间自然积累后才计算概率”。本地长期行情可以立即做 walk-forward 条件频率和校准；MCP/互联网可补齐今天的板块、资金、公告和政策条件。限制只针对把云端 AI 的一句主观判断直接写成精确百分比：除非该类输出已经用点时历史样本验证过校准误差，否则它只能作为对历史分布的有来源修正，不能与统计频率混写。

### 5.1 第一种 AI 回测方式：严格 PIT walk-forward replay

这是 AI 分支的首个历史验证方式，状态为 `research-only`。严格 PIT 输入预检、云端调用、Docker validator 和连续 R/A 账户执行是分阶段能力，必须由同一 run 的 manifest 与逐日回执共同证明。预检根 manifest 初始为 `mode=pit_preflight`；只有同一 replay 根内的 validator 成功发布逐日 validated history 后，才会单向推进为 `mode=pit_model_replay_v1` 并记录 `model_call_performed=true`。只有该阶段、所有计划交易日均有有效逐日回执时，回放审计才会判定完整有效。此前含有“正式 scope + research epoch”错误血缘的旧 replay runs 已于 2026-09-03 物理退役，不再作为审计或收益证据；它们不能修补后继续使用。后续必须在新的不可变 `replay_id` 下从预检 manifest 重新进入模型、验证和账户阶段，逐阶段更新 manifest/receipt 后才可形成 F/R/A 评价。

- 日 `t` 的 compact request 只允许读取不晚于该日 `decision_cutoff` 的本地点时快照、selector/RL 身份、账户状态和已归档外部证据；动作最早在 `t+1` 执行。
- 回放生成 R/A RAW 计划时，必须通过 `TradingPlanGenerationConfig.market_env_evidence_override` 绑定该历史日正式计划中已记录且日期匹配的 MarketEnv evidence；一旦绑定，生成器不得读取 `runtime_data/market_env_daily_facts_last.json` 当前指针。历史计划没有可用 evidence 时只写 `external_evidence_status=unavailable`，不以当前指针补齐。
- 外部新闻、政策、板块和资金证据只有在带发布时间、内容 hash、来源和归档时间的历史材料存在时才可进入回放。当前 WebSearch 不能重建过去页面，因此不能用今天的搜索结果替代历史证据。
- 当前 Codex CLI 已移除原生 `search_tool` 与 `--search` 参数；live 盘前 runner 不再传递失效开关，实时外部研究统一通过 policy allowlist 的 Tushare MCP 工具完成。临时 Codex 配置对该只读白名单写入 `default_tools_approval_mode = "approve"`，使无人值守调用不等待人工审批；这不等于放开 shell 或文件权限，runner 仍为 `read-only`、plugins/remote_plugin 关闭，且 validator 继续校验工具活动与证据。历史 PIT 回放仍从能力层禁用 MCP/WebSearch，validator 按 `historical_replay` 校验回执，禁止用提示词约束替代能力隔离。
- 云端模型回放要记录模型、请求指纹、技能 bundle 和响应 hash，并标记 `cloud_historical_unblinded=true`；模型可能凭预训练记忆知道后续事件，这类结果只能筛选方法和发现反例，不能单独证明无偏 alpha。
- 唯一 F/R/A 评价器直接投影已验证 manifest 的 `research_evidence`、工具活动和 `cloud_historical_unblinded`。历史 PIT 回放的 `local_only` 表示只使用冻结的决策日前本地事实，不表示联网失败，也不得读成完整新闻/政策研究。
- 没有合格外部证据时，回放仍可运行本地事实模式，但必须写明 `external_evidence_status=unavailable/partial`，不得把缺证据伪装成负面事实或完整研究。
- F、R、A 使用同一历史日期、同一成本、同一 T+1 执行器、同一初始资金和独立连续账户；回放计划、订单和账户只写入本次 replay 根，不写正式 `reports/trader_plans`、`runtime_data/accounting`、selector/RL registry、latest/history/manifest。
- 回放结果用于快速筛选 skill/规则候选、查找反例和估计收益/MFE/MAE/回撤分布；候选仍须经过后续真实前瞻 F/R/A 才能进入 `trading_system.md` 的 `trial/active`。历史回放必须逐日按 `prepare -> 模型 runner -> validator/finalizer -> 下一日 prepare` 推进；若上一日 AI 计划未完成四席 validated materialization，prepare 会拒绝推进账户，不能先封存 fallback 再补跑模型。
- `success=true` 只表示逐日快照生成没有运行错误，不等于可以归因。若某日模型特征所依赖的点时资料缺失（例如 `industry_code` 没有不晚于决策日的 `stock_basic` 快照），该日仍可保留为 research-only 诊断，但回放资格必须为 `do_not_attribute`，并在 `attribution_qualification.pit_feature_input_issues` 留下日期、席位和缺口原因。

当前阶段边界：`tools/run_ai_trading_decision_historical_replay.py` 负责冻结输入身份和 hash，并写入 `manifest.json` 与逐日 `input_manifest.json`；后续模型、validator、compiler 和统一 T+1 执行器必须在同一 replay 根内留下阶段状态与回执。validator 成功后负责把根 manifest 从 `pit_preflight` 单向推进为 `pit_model_replay_v1`；若仍为 `pit_preflight`、`model_call_performed=false`，或缺少完整的逐日 T+1 与 F/R/A 报告，只能称为“AI 回放准备/单日响应验证”，不能宣称已完成收益回测。任何混合或未完成 run 都不能用目录文件数量或旧 history 标记替代阶段证明。

回放验收至少包括：重复同一 `replay_id` 输入可重建相同 request/response fingerprint；每个决策日有 PIT 和 T+1 证明；F/R/A 同窗、同费率且账户未串线；未来文件、未来版本 global snapshot 和未归档当前网络结果被拒绝；报告明确区分 `valid`、`partial`、`rejected`，不以“有文件”或进程退出码代替成功。

## 6. 目录职责与生命周期

- `runtime/outbox/`：可信 compact request。
- `runtime/inbox/`：不可信模型响应、runner/validator/finalizer receipt 和单次临时 workspace。
- `runtime/history/`：通过 Docker validator 的不可变响应、目标和 manifest。
- `runtime/accounts/{R,A}/`：隔离账户 epoch、事件账本和 exact-date 快照。
- 团队暴露/预算快照的路径跟随账户来源：正式 `runtime_data/accounting` 只能写正式 `runtime_data/team_*`；replay 账户只能写同一 replay 根下对应账户目录的 `accounts/<lane>/reports/team_account_exposure/` 和 `accounts/<lane>/reports/team_seat_budget/`。研究账户无法解析到合法 replay 根时直接失败，禁止回退正式路径或与其他 lane 共用 `last` 文件。正式 Context Hub 读板还会校验 `inputs.account_source`，研究、回放或来源不明的快照按不可用处理，不能进入正式计划输入。
- `runtime/plans/R/`：R 轨完整 RAW 研究计划。
- `runtime/plans/A/{fallback,validated}/`：A 轨保底与验证后业务计划（当前发布边界为非正式），不是静态研究报告。
- `runtime/execution_selections/A/`：次日一次性 A 轨选择。
- `runtime/execution_market_snapshots/`：R/A 共同使用的不可变执行行情事实。
- `runtime/watchlist/`：唯一关注股 store 与 exact-date 日报告；不保存仓位、订单或自动买入状态。
- `runtime/replay/`：AI 历史回放唯一工作根；每次运行使用 `runs/<replay_id>/`，在 run 内复用同一可信交换协议的 `outbox/`、`inbox/<request_id>/`、`history/<date>/<request_id>/`，再加上分轨计划目录、`accounts/` 和 `reports/`。这些目录只属于该 run，不与日常 `ai_trading/runtime` 共用；该根不设跨运行 `latest`，也不向正式 `runtime_data` 或项目根目录散落文件。
- `runtime/replay/runs/<replay_id>/`：一次回放的不可变工作区。固定目录树为：
  ```text
  manifest.json
  inputs/<date>/input_manifest.json
  outbox/<request_id>.json
  inbox/<request_id>/{runner_workspace/,response.raw.json,runner_receipt.json,validator_receipt.json}
  history/<date>/<request_id>/{response.validated.json,target_portfolio.json,manifest.json}
  plans/R/<date>/...
  plans/A/fallback/<date>/...
  plans/A/validated/<date>/<request_id>/...
  accounts/R/
  accounts/A/
  execution_market_snapshots/<date>.json
  watchlist/...
  reports/
  ```
  Phase 1 只产生 `manifest.json` 和 `inputs/<date>/input_manifest.json`；后续阶段按需填充其余目录。F 轨是被引用的正式基线；只有在回放执行确实需要本地不可变副本时，才可在本 run 下增加 `plans/F/<date>/...` 和 `accounts/F/`，不得把它写回正式根。任何没有根 `manifest.json`、或 manifest 与目录身份不一致的 run 都是无效运行，不得进入收益比较。禁止在 `ai_trading/` 根、`runtime_data/`、`runtime/inbox/`、`runtime/history/` 或 `runtime/accounts/` 写回放产物。
- 回放 run 的 `manifest.mode` 只能是 `pit_preflight` 或后续明确登记的 PIT 模型回放模式；账户 provenance 重建、数据修复、诊断 smoke 等辅助 run 不得放入该目录，已有历史遗留目录只作审计且不计入回放证据。若确需新增辅助 run，必须先定义独立的隔离根和 manifest 语义，不能借用回放目录名义。
- `runtime/replay/_tmp/<replay_id>/`：仅存未完成的临时文件；成功或终态失败后由回放入口清理或按 manifest 移入该 replay 根，不能成为新的事实源。
- `runtime/_tmp/`：日常主机注册/运行校验等一次性运维暂存；不属于决策、账户或收益证据来源。终态文件须先核对是否承担审计价值，再按明确授权清理；不得被新消费者读取。
- `system/`：经人工审核的 AI 交易规则 SSOT。
- `skills/`：AI 方法源码；每日决策、关注研究、复盘和离线研究按职责分开。
- `test/`：可重建的测试夹具、smoke 和任务注册审计；不得冒充连续账户或收益证据。

`runtime/` 中只有明确未完成的 staging/ephemeral 内容可按临时文件处理。validated history、账户、账本、计划、选择和执行快照不得自动清理。

`runtime/inbox/*/runner_workspace/.agents/skills/` 是按冻结 bundle 生成的单次发现映射，源码 SSOT 始终只有 `ai_trading/skills/`；历史 workspace 只用于审计。

历史回放不得复用日常 `runtime/inbox`、`runtime/history` 或 `runtime/accounts` 作为写入目标；实现时应通过现有 request、validator/compiler、统一回测执行器和账户时间线注入本次 replay 根。这样既保持业务语义一致，也不会产生第二套账户、回测或 latest/history 主链。

## 7. 运维与当前状态查询

- policy、模型、盘前窗口和开关：`config/ai_trading_decision_policy.json`
- 输出机器契约：`config/schemas/trading_decision_v1.schema.json`
- Windows 注册入口：`tools/windows/register_ai_trading_decision_task.ps1`
- 日级 SYSTEM 任务固定在交易日盘前 `06:30` 起按默认 20 分钟间隔尝试（`06:30/06:50/07:10/07:30/07:50/08:10/08:30/08:50/09:00`），截止仍为 `09:10`；固定时刻避免下午重注册把次日首轮也推迟到下午。重复触发由单实例和既有 request 状态收敛，不产生第二套请求。若传统计划在早晨补跑完成，下一次尚未截止的触发会读取其实际完成时间对应的新冻结输入；`09:10` 后不再改写当天执行选择。
- Windows runner：`tools/windows/run_ai_trading_decision_host.ps1`
- 本地模型统一入口：`ai_local/run_local_model_assistant.py`；当前默认读取 `qwen3.8-codefix:27b` 和本机 Ollama。可用 `TRAD_LOCAL_MODEL`、`TRAD_OLLAMA_ENDPOINT` 或对应 CLI 参数显式覆盖；入口先检查 `/api/tags`，不自动切换模型。模型名称只是当前配置，不是长期接口名。
- Docker 日级 producer/finalizer：`tools/run_ai_trading_decision_shadow.py`
- 历史 AI 回放 PIT 预检：`tools/run_ai_trading_decision_historical_replay.py`；当前只冻结历史输入身份/hash 并写隔离 manifest，不调用模型、不推进账户。后续模型回放必须以该 manifest 为输入，不能把预检状态当作收益证据。该入口的 `--audit` 模式只读检查 replay 根 manifest、逐日 history、当前 validator/runner 回执和阶段一致性；若发现“预检根 + 后续子产物”混合状态，返回 `partial/mixed_stage_or_incomplete`，不把它计入收益证据。
- 前瞻评价：`tools/show_ai_trading_decision_forward_evaluation.py`；默认检查当前连续共同窗口，排查单段历史时可附加 `--outcome-end-date YYYY-MM-DD` 做只读截止定位。该参数只缩小观察范围，不放宽 validator、PIT、账户血缘或成熟度要求。
  若 F 轨不是正式账户而是同窗隔离回放，应通过 `--formal-account-root` 指向 `ai_trading/runtime/replay/runs/<f-run>/.../research_accounting`；该路径仅在 replay 命名空间内被接受，且必须与 R/A 使用相同 `seed_state_digest`。没有同种子 F 账户时，评价必须返回不可用，不得用正式账户替代。
- 关注股维护：`tools/run_ai_stock_watch_maintenance.py`（已并入日级 prepare，不单独注册任务）
- 周/月复盘：`tools/run_ai_trading_performance_retro.py`
- 数据健康任务注册：`tools/windows/register_ai_data_health_tasks.ps1`
- 数据健康主机 runner：`tools/windows/run_ai_data_health_host.ps1`
- 数据健康 Docker 入口：`tools/run_ai_data_health_check.py`（仅复用统一 coverage audit / downloader；按存储语义检查日快照、全局快照和季报期快照，并通过 scheduler inbox 做已有规则支持的有界补缺；margin 缺文件或交易所不完整时使用 `force_download` 重拉并复验；季报 `partial` 先报告，必须走 period-aware scheduler 补齐；不参与交易或训练）

健康任务对同一日期/季度使用确定性 request_id，并在 receipt/processed/failed 终态存在时跳过重复投递；因此每日与周度任务可安全重复运行，不会为同一缺口堆积下载任务。

数据健康的“所有类型”口径按存储语义覆盖，而不是把每种数据都伪装成按交易日文件：`date_based` 检查交易日和必要字段；`global_versioned` 检查截至 `as_of` 可用的最新版本；`symbol_based` 仅按现有基础股票池/候选池抽样或定向检查；`period_based` 复用报告期和 PIT 新鲜度；`NEWS/POLICY` 标记为 `external_runtime_only`，由 AI 运行时通过已配置的 MCP/Web 来源获取，不进入本地下载补缺；`INDEX_MINUTE_30M` 标记为 `retired_not_auto_repair`。自动补缺只允许已有统一 handler、日期语义明确且可有界执行的类型，健康审计本身不得直接发起长时间全量下载。

数据健康审计对 `global_versioned` 数据（如板块列表/成分、股票基本信息）严格按请求的 `as_of` 日期选取不晚于该日的最新版本；晚于 `as_of` 的文件只作为未来版本诊断，不得进入历史回放或 RL 输入。若目录只有未来版本，状态为 `future_only`，不会伪装成已就绪。

季报财务指标（`fina_indicator`）属于 `period_based`。发现过披露期半成品时，只能提交 `data_download` 的 `download_mode=quarterly_repair` 请求，携带一个合法季度末 `period`（`0331/0630/0930/1231`）；scheduler 调用事务式 repair，覆盖率不足、空结果或写盘失败均保留旧文件，合格结果才原子替换。该模式不改变 daily/initial_download，也不由审计脚本直接联网长跑。
- 页面：交易计划页的 AI 业务轨并列栏（明确显示“非正式 F 轨”发布边界）

新窗口不得根据历史回执或文件存在推断当前任务可用。必须实时查询 Windows 任务、policy、最新 runner/validator receipt、validated manifest 和前瞻评价状态。主机任务不存在、当前 policy version 没有真实 validated 样本或成熟 outcome 不足时，只能表述为对应能力尚未完成运行验收。

前瞻评价中，`inbox/<request_id>/validator_receipt.json` 的 `status` 是当前有效性的权威依据；即使旧 `history/<date>/<request_id>/manifest.json` 仍写着 `validated`，只要当前 validator receipt 为 `rejected` 或缺失，该日只能标记为无效/不可用，不能进入 AI 有效样本、A-F/A-R 归因或规则晋级。

自动化职责保持最小：日级任务自动运行 discovery、research、decision、stock-watch 维护和 A 轨封存；周/月任务只生成归因与改进候选；`offline-research` 保持问题驱动的按需任务。没有明确研究问题时自动扫描产业和交易方法，会增加噪声、成本和追热点偏差，因此不做定时任务。

## 8. 数据与安全边界

- 唯一交易日历为 `trad_data/unified/trading_calendar.csv`，AI 分支不得复制第二份。
- Tushare URL/token、模型 key 和含凭据代理不得持久化到本目录、receipt 或任务 XML。
- 当前用户从 Process/User 环境读取凭据；SYSTEM 只读取注册时冻结的用户 SID 对应用户环境。用户 hive 未加载时，runner 临时挂载该用户 `NTUSER.DAT`，读取后立即卸载；不回退 SYSTEM/Machine，不把值写入任务 XML、回执或项目文件。
- `trading_system` 只作为设计参考和一次性配置来源，不是运行时数据源；本目录不得读取或写入其 context、docs、cache、账户、股票池或业务产物。
- 正式 F 轨、正式账户、订单、selector/RL registry/latest/history/manifest 不消费本目录的 research-only 规则或运行产物。

正式契约以 `docs/architecture/PROJECT_CONTRACTS.md` 和 `docs/architecture/repo_entrypoints.md` 为准。
