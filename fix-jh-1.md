# trad 引入 AI 组合决策挑战分支的改进方案

> 文档状态：实施方案，不是已上线能力
>
> 编制时间：2026-08-26
>
> 适用项目：`G:\gp\trad`
>
> 参考项目：`G:\gp\trading_system`，只借鉴职责分工和闭环方法，不形成运行时依赖
>
> 当前授权边界：本文件只规划后续工作；不改变 selector、RL registry、Team Gate、PositionSizing、正式计划、订单、仓位、账户账本或任何正式 latest/history/manifest。
>
> 当前地基状态：`fix-xu` 的 T1 selector replay 输入身份已基本完成；T2 收益回放执行身份和 F/R/A 逐轨账户身份尚待闭合。`fix-xu-1.md` 是自动 shadow 和收益比较的前置方案，本方案只复用已验收部分，不另建身份平台。

## 0. 结论小结

当前工作模式不应原样继续。按用户报告，相关工作累计超过 35 个工作日；本次 Git 量化审计窗为 2026-07-16 至 2026-08-26。问题不是工程投入不足，而是大量工作围绕相近行情反复训练、修门禁、补兼容、补读板，缺少一个能快速回答“这次改动是否让同一批交易决策更好”的单变量闭环。

截至 2026-08-26，`fix-xu` 已把最容易反复返工的 selector replay 输入身份基本收口：完整刷新 generation marker、`research_iofast` 冻结只读卷、reader lease、formal-current 内容身份、不可变 request fingerprint、staging 后发布、运行前后身份复核和旧历史 `DO_NOT_ATTRIBUTE` 边界均已落地。但这只证明 canonical selector snapshot 可以复用；production replay 的费用/执行/市场/计划身份和 F/R/A 逐轨账户仍需按 `fix-xu-1.md` 的 T2/T3 闭合。真实 AI 自动 shadow 和收益比较必须等待该验收，避免把账户或执行差异误判为 AI 增益。

推荐路线不是抛弃 `trad`，也不是把 `trading_system` 搬进来，而是：

1. 保持现行正式链不变，继续作为当前唯一正式冠军链。
2. 保留 `trad` 已有认知事实、结构化校验、历史留痕和评估能力，退役项目内 provider/HTTP/UI 外壳，建立一条由 Windows 主机 Codex CLI 承担推理、Docker 承担事实生产和最终校验的 AI 组合决策挑战分支。
3. AI 分支只有一个每日业务 producer：`trading-decision`。它一次综合市场、板块、个股、资金、事件、selector TopN、RL RAW、本轨持仓和账户事实，直接输出每席目标组合；formal 只属于 F 轨和评价 join，不进入 AI 输入。
4. 首轮只新增一个 AI 挑战轨 `A`。AI 可以否决或调整 RAW，也可以从同席 selector TopN 中提拔 RAW 未激活股票；因此一个 producer 已覆盖“选股后二次评估、RAW 后综合修订、组合终判”，不再拆成三段 AI 流水线或同时启动 no-RAW direct。
5. 首轮同日起跑 `F/R/A` 三轨：现行正式决策 `F`、无 AI 的 RAW 中性编译 `R`、AI 组合决策 `A`。`F/R` 是既有能力对照，真正新增的只有 `A`。
6. selector 质量、RAW 动作、持仓/资金分配仍保留为原因分类和损失归因维度。只有前瞻错误样本证明 RAW 锚定、候选覆盖或某一维度是瓶颈时，才在新版本和新窗口启动 no-RAW 消融、扩 longlist 或专项诊断。
7. AI 可以成为研究分支的最终业务判断者，但不能成为订单、账务和安全约束的执行者。现金、T+1、整手、停复牌、涨跌停、费用、账户连续性和订单审计永久由确定性系统负责。
8. UI 始终只并列展示“现行正式操作建议”和“AI 最终研究建议”。RAW 只进研究详情，不扩成三套面向用户的操作建议。
9. 项目级 skill 唯一来源使用 Codex 原生可发现路径 `.agents/skills/trading-decision/`；第一阶段只创建这一个 skill，禁止在非标准目录、Python、`config/prompts` 或不同 AI 适配目录维护副本。
10. 在新分支证明价值前，暂停无独立新窗口支持的 RL 长训、补 seed 和邻近参数枚举；`opportunistic` 当前没有立即重训理由。

这不是在正式链旁复制三层 AI 流水线，而是增加一个可审计的组合决策挑战者。它把传统系统擅长的事实、计算、执行和记账保留下来，把传统规则最难稳定编码的跨维度情境判断交给 AI，并用前瞻连续账户证明这种分工是否真的有用。

### 0.1 对用户原始意图的重新对照

| 原始意图 | 修订后的明确落点 |
| --- | --- |
| 不再只让 AI 开发传统脚本，而让 AI 直接参与业务 | 一个 AI 组合决策者直接输出每席目标组合，不只做解释或风险过滤 |
| 选股后结合股性、走势、板块、大盘、资金、新闻和政策复核 | 这些信息与 selector TopN 一起进入统一 Evidence Plane；AI 可保留、否决或提拔候选，不另建 selector AI 流水线 |
| RL 输出后再次综合判断，不固定 H2/H3/H5 | 同一个 AI producer 审视 RAW，并按当时状态决定目标仓位和失效条件；不固定持股日 |
| 再结合仓位、资金和组合风险给最终判断 | 组合判断就是唯一 AI producer 的本职输出，不再追加一个重复的 portfolio skill |
| 保留旧建议作对照 | UI 左栏正式、右栏一套 AI 最终研究建议；后台保留 F/R/A 可比轨道 |
| AI 有效后可删除不用的旧流程 | 可替代业务判断 producer 与不可替代安全/账户链分开治理 |
| 借鉴 `trading_system` 的早晚报、研究、记忆和闭环 | 转译成 point-in-time 事实包、主机侧 Codex runner、版本化 skills、日后验和周/月复核，不直接读取另一项目 |
| AI 分支随时可撤 | 一个开关停止调用/写入/UI，正式交易领域链对 AI 零读取；消费者清零后删除专属 skill/adapter/产物 |

用户给出的 selector 后复核、RAW 后复核和组合终判是需要覆盖的业务问题，不是必须照抄的模块边界。把它们实现成三个生产 skill，或首轮同时运行有 RAW/无 RAW 两个 AI 挑战者，都会重复取数、账户、降级和评价，并把第一次业务证据再次推迟；本方案因此收敛为一个 AI 组合决策 producer。

### 0.2 第一轮收口提醒

第一轮可见交付前不再另起整体方案，除非发现 `DESIGN.md` 或正式契约冲突。新信息优先映射到本方案的具体任务并产生可验证状态变化，不继续扩写同义评审材料；这是一条执行提醒，不是高于项目契约或用户授权的新治理锁。

### 0.3 本轮复核结论

- `fix-xu` 已完成，AI 分支直接消费其 generation/T1 receipt、canonical selector snapshot 内容身份、四席 current identity 和隔离 replay/account 语义；不得新建 AI 专用 selector replay、第二套 snapshot identity 或万能血缘平台。
- T1 足以支持首轮 AI 下游同窗比较；只有要解释 selector 内部某个特征为何改变排序时，才触发 T2 actual-read manifest。T2 缺失不得成为每日 A 轨的永久门禁。
- AI compact request 必须拥有自己的 `ai_input_fingerprint`，只引用上游内容身份摘要；不得直接复用 selector replay、production-aligned replay 或 RL training sidecar 的完整 request/fingerprint。
- `fix-jh-2.md` 关于不整体迁移 `trading_system`、单文件单写入方和到期 `go / narrow / stop` 的方向成立，但当前方案已经覆盖；其复用旧 cloud provider、`live_plan_case`、三套 advisory skill、自动 Git commit 和固定工期硬门的建议过时或违反现行规则，不采纳。
- 本轮不修改 `AGENTS.md`；现有规则足够，问题在于实施边界和顺序需要写准。

## 1. 为什么必须转向

### 1.1 用户报告累计超过 35 天的投入与业务证据不匹配

只读盘点显示：

| 观察 | 当前事实 | 含义 |
| --- | --- | --- |
| 工程活动 | 2026-07-16 至 2026-08-26 共 81 个提交，涉及 777 个唯一文件 | 技术状态变化很多 |
| RL 运行资产 | `runtime_data/training_runs` 下约 284 个 `rl_*` 目录，283 个 manifest 标记 completed | “跑完”很多，但不是独立赚钱证据 |
| 严格 trend 对照 | 205 个 trajectory 最终只有 31 组严格同根 pair，覆盖 4 个高度重叠窗口、35 个交易日 | 大量计算反复消费少量行情 |
| 当前同窗 RAW | 计划轴 2026-07-21 至 2026-08-25；评价轴 2026-07-22 至 2026-08-25，四席各 25 个有效评价日 | 截至 2026-08-25 的最新四席可比共同窗口 |
| 当前业务结果 | stable、trend、explorer 为负；opportunistic 为正 | 不能再用局部训练指标代替交易兑现 |

这说明用户报告的累计超过 35 天工作不是“毫无工作”，而是“工程正确性变化很多、可独立验证的业务增益很少”。继续同样的长训和局部修补，只会增加产物、契约和维护面，不会自动增加独立市场证据。

工程正确性和可比评价基础确实显著改善，但证据链闭合不等于策略闭合。在本轮实验账本中，唯一同时具备“单变量、同窗 Top8 与 formal25d 改善、已采纳”的业务规则变更，是 Explorer CandidateGeneration `max_volatility_20d: 0.055 -> 0.035`；该改动当时只把绝对收益改善到接近 0，不能包装成已解决 Explorer 盈利。其余大量完成项主要修复身份、血缘、回放和评价可信度，没有形成新的 RL 冠军或跨窗口盈利改进。

### 1.2 当前四席同口径事实

当前最可信的对照是 `current-selector policy RAW fair25d`：同一 selector、当前 RL registry、四席各 5 万元、同一费用/滑点、同一 T+1 执行语义。计划轴为 2026-07-21 至 2026-08-25，评价轴为 2026-07-22 至 2026-08-25，共 25 个评价日。

| Trader | RAW 费后收益 | MDD | Sharpe | 当前判断 |
| --- | ---: | ---: | ---: | --- |
| stable | -1.6624% | -5.7880% | -1.3124 | 需要检查状态化入场、连续仓位和退出路径 |
| trend | -4.4705% | -15.9613% | -0.8961 | 兑现和回撤均需优先处理 |
| opportunistic | +14.9604% | -3.8809% | 4.8127 | 当前不支持立即重训，适合作为正向控制 |
| explorer | -5.5035% | -6.9866% | -2.8041 | 机会捕获和持仓路径存在明显缺口 |

同窗的 selector 事后机会边界和 RL 可达边界均为正。RAW 相对 RL 可达边界的差值约为：stable `-4.815`、trend `-11.689`、opportunistic `+0.598`、explorer `-14.351` 个百分点。

这只支持一个有限结论：下一步应优先研究 stable、trend、explorer 如何根据当时状态做更好的入场、连续目标仓位和退出决策。它不证明 selector 没问题，也不证明 AI 一定有效，更不授权继续重训。

### 1.3 已被证伪或不应换名重跑的方向

以下方向在没有新的独立机制假设和非重叠窗口前冻结：

- 固定 H2/H3/H5 持有；固定持有只可用于损失定位，不是业务策略。
- 机械延迟退出或把后验最佳持有期直接写进 reward。
- 仅改变 selector slot 顺序、保留旧排序或相近排序权重的重复试验。
- 已关闭的 PIT 换槽、trend cap `200 -> 400`、style-fit off 等同配方重跑。
- 没有独立市场窗口时继续补 seed、邻近参数枚举或扩大 Optuna。
- 用 formal/downstream 结果代替 policy RAW 模型能力，或用不同窗口比较四个 trader。

### 1.4 当前认知层不是零起点，但没有进入交易建议闭环

`trad` 已有：

- `review_case_pack / review_memory / strategy_quality` 认知资产；
- 项目内云 provider 配置、HTTP 自动调用、结构化结果校验、history 和 UI；
- `trading_plan_brief`、MarketEnv、市场广度、板块和评估事实；
- policy RAW fair25d、formal-current downstream 和研究回放。

但当前云评审只做事后根因归因，不输出逐席、逐票、可回放的研究建议。既有 scene catalog 虽包含 `live_plan_case`，其语义仍是正式计划/执行案卷，现有 materializer 也固定校验 attribution 字段并写全局 mixed last；不能把目标组合 schema 直接塞入这个空 scene 名称。最新现场还暴露了明确问题：

- 核心 payload/provider/auto/materializer/UI/facade/CLI 共约 3,750 行；全仓排除 runtime/data/log 后仍有 69 个文件、808 行 `cloud_review` 引用，维护面明显超过其当前只读归因价值；
- `cloud_review_payload_last.json` 约 1.70 MB，实际 user prompt 约 73,502 字符；
- 2026-08-25 调用因读取超时失败；
- payload 的 `window_end=2026-08-25`，但 `as_of_date=2026-07-24`；
- `review_case_pack_last.json` 约 938 KB，生成时间仍停在 2026-07-26，且顶层 `as_of_date` 为空；
- `review_memory / strategy_quality` 的 `as_of_date` 仍为 2026-07-24。
- active profile 名为 `tokenbook_gpt56_sol`，实际模型却是 `gpt-5.6-terra`；而本机当前 Codex 配置为 `tokenbook / gpt-5.6-sol / high`，名称、实际模型和统一升级入口已经漂移。

本机 runner 当前实际可执行身份为 `codex-cli 0.150.0-alpha.8`，已验证支持显式 model/profile、`--output-schema`、`--ephemeral`、JSONL 事件和最终消息落盘。它足以替代项目自行维护的 provider/profile、HTTP transport 和凭据 UI，但不能把用户全局“最新模型”直接当实验身份；CLI 升级必须随新 `policy_version` 起窗，禁止混入旧 request。

因此不应继续修补旧 transport，也不能把目标组合 schema 塞进语义错误的旧 materializer。正确做法是只复用仍有业务价值的事实读取和确定性校验：Docker 生成紧凑不可变 request/outbox，Windows 主机用 Codex CLI 和仓库 skill 生成结构化原始响应，Docker 再校验、编译并写隔离研究账户。模型升级只在新 `policy_version` 起点发生；窗口内 provider、model、reasoning、CLI、skill 和 schema 身份冻结，漂移时拒绝混入旧窗口。

## 2. 第一性原理下的四层判断

### 2.1 业务目标

最终目标不是“让项目调用大模型”，而是提高四席交易决策的长期费后收益、控制回撤、保持风格差异，并能明确回答增益来自 selector、RL、AI 决策还是下游约束。

AI 只有在以下条件同时成立时才有业务价值：

- 使用决策时真实可见的信息，而不是后验新闻或未来价格；
- 能给出 RAW 之外的有效增量判断；
- 同窗、同账户、同费用和同执行规则下可复现；
- 失败时不伤害正式计划；
- 长期维护成本低于它带来的增益。

### 2.2 职责边界

| 层 | 继续负责什么 | AI 研究边界 |
| --- | --- | --- |
| selector | 为正式链生成四席候选和排序；为研究链提供同窗 ranked longlist | AI 可把 selector 分数当证据而非真理；首轮不回写正式分数/registry |
| RL | 为正式链和 `R/A` 轨生成每席连续 `target_position` RAW | `A` 审视 RAW，但不改 reward、observation、action、label、serving |
| Evidence Plane | 从既有正式事实和 fix-xu 内容身份做只读投影，组织市场、板块、个股、资金、事件、候选、持仓和账户事实 | 只提供决策时可见证据；不重算 selector 输入，不另建 receipt/血缘/刷新平台，不成为第二套数据主链 |
| AI trading decision | 综合 TopN、RAW 和多维事实形成每席研究目标组合 | 不直接写订单、正式仓位、正式计划、账本或模型指针 |
| 确定性安全层 | 现金、T+1、整手、停复牌、涨跌停、费用、风险边界、订单可执行性 | 不把安全职责交给自然语言模型 |
| Team Gate / PositionSizing / 下游 | 在现行正式链保持当前职责 | 研究期不得静默改变正式权重或资金分配；其启发式业务判断可在有前瞻证据后成为替代候选，确定性安全部分不可替代 |
| 评估层 | 对 F/R/A 连续研究账户做同口径后验 | 不把股票数或四席当独立样本放大显著性，不把定性解释包装成收益证明 |

AI 可以成为研究分支中难以稳定编码的业务判断终点，但不能成为订单和账户安全执行终点。换句话说，AI 可以回答“在当前事实下最终想持有什么、持多少”，确定性安全层必须继续回答“依法、按账户约束实际能不能这样做”。

### 2.3 数据口径

四个 trader 必须共享：

- 同一个 `as_of_date` 和 `decision_cutoff`；
- 同一市场、板块、资金和外部事实快照；
- 同一 selector 身份、RL incumbent 身份和账户种子；
- 同一费用、滑点、T+1、整手和涨跌停规则；
- 同一评价日轴和成熟日定义。

席位差异只能来自席位自身候选、RAW 动作、持仓和风格契约，不能来自四套不同窗口或四份互不一致的市场材料。

身份必须分三层，不能把不同业务请求绑成同一个 fingerprint：

- 上游内容身份：复用 fix-xu 已落地的 snapshot generation/T1 receipt、canonical selector snapshot digest、四席 selector/RL artifact 和执行契约内容摘要；
- AI 输入身份：由模型实际可见的 compact input、decision clock、实际引用的上游内容摘要和 input schema version 独立计算 `ai_input_fingerprint`；provider、model、reasoning、CLI、skill bundle 和 output schema 由独立 `policy_version` 绑定，不得混入输入身份；
- 研究轨身份：F/R/A 各自记录账户/state digest，允许策略结果分叉，但不得允许日期、费用、执行规则或上游版本无意分叉。

共享的是内容身份组件和纯 resolver，不是另一业务流程的完整 request 或 fingerprint。`formal_reference_eval_request` 属于 RL training run 内 challenger/incumbent sidecar，不得升级成每日 A 轨 producer。

### 2.4 必须主动验证的反例

- AI 只是把上涨后的叙事写得更合理，并没有前瞻价值。
- AI 主要通过降低仓位减少亏损，在上涨市场显著跑输。
- AI 反复否决 opportunistic 的有效进攻信号，破坏席位分工。
- AI 的新闻判断来自决策时不可见信息，回放存在未来泄漏。
- AI 自报信心很高，但证据覆盖不足或来源互相冲突。
- prompt 越写越长，延迟和失败率上升，效果并未改善。
- 多模型意见高度同质，只增加费用和维护成本。
- AI 建议有用，但收益来自正式下游，而不是 AI 本身。
- AI 在单一行情阶段有效，换市场状态后失效。

方案中的所有阶段和停止条件都围绕这些反例设计。

## 3. 两个项目应该怎样结合

### 3.1 `trading_system` 真正值得借鉴的能力

`trading_system` 的有效思想不是“没有脚本”，而是：

- 程序准备可审计事实，AI 负责情境判断、反例和综合建议；
- skill 固化稳定的分析步骤，避免每次临时拼 prompt；
- 事实按日期冻结，外部缺口显式标记，不把旧数据当当天数据；
- 原建议、实际执行和后验结果可以回填，规则按日/周/月复核；
- 不把一次盈亏直接升级成长期规则；
- 多 AI 可用于独立反方审稿，而不是共享上下文后互相附和。
- Windows 调度只负责调用现成的 Codex/Claude CLI；项目先准备本地事实，runner 记录状态、有限重试并校验产物，而不是在业务项目内重写一套云 API SDK。

它已经证明“AI 可以放在业务流程中承担判断”，但没有证明“AI 已经带来可量化收益”。现有 GPT/Claude 早报高度同质，部分外部数据仍为 partial，状态文件与已生成产物也出现过漂移；MoA-X 尚未形成该项目的正式运行闭环。

### 3.2 不得搬入 `trad` 的内容

- 个人持仓偏好、PTS 规则、关注股/持仓股语义；
- `Table*.xls` 个人券商账务流程；
- 长篇 Markdown 早报、晚报作为机器接口；
- `trading_system` 的 memory 直接成为 `trad` 正式事实；
- 实时网页搜索结果用于历史回放；
- GPT/Claude 每天生成两份大体相同的全文；
- 以个人账户定性复盘替代四席 policy RAW、MDD 和费用评价；
- 跨项目直接读取文件形成隐藏运行依赖。

### 3.3 从 `trading_system` 到 `trad` 的原生能力映射

| `trading_system` 能力 | `trad` 中的原生用途 | 不照搬的部分 |
| --- | --- | --- |
| 早报和盘前准备 | 决策时冻结的市场、板块、个股、资金和事件事实包 | 长篇 Markdown、个人持仓结论、当天网页结果回填历史 |
| 晚报和每日复盘 | 对 RAW、AI 建议、正式执行和后验结果做同窗归因 | 用定性故事替代账户、费用和收益事实 |
| 个股研究 | 股性、相对强弱、流动性、波动和事件风险证据 | 永久股票画像或无日期标签 |
| 行业研究 | 板块状态、产业传导、拥挤和资金背景 | 把政策映射直接当公司订单或买入理由 |
| 方法研究 | 形成待验证的 skill 变更假设 | 研究结论未经前瞻验证直接成为规则 |
| 周/月闭环 | 按 skill 版本复核，作保持、收窄、修订或退役决定 | 根据单日盈亏追改 prompt |
| 多 AI / MoA-X | 在同一冻结事实包上做独立反方评审 | 共享前一个模型答案后形成表面共识 |
| Codex/Claude CLI 调度 | 主机侧只读 research runner 消费 `trad` 自己的 outbox | 复制对方 PowerShell、Markdown prompt、状态文件或章节校验 |

这张表映射的是业务职责，不是文件迁移表。所有输入都必须在 `trad` 内重新生产、校验和留痕，不能把 `trading_system` 的文件、memory、个人规则或自动化变成运行时依赖。

### 3.4 结合后的原则

`trading_system` 只提供设计启发。`trad` 必须重新实现为原生、结构化、point-in-time、可回放、可关闭的研究分支。本次不新增 `trad -> trading_system` 运行时读取、共享产物或互写目录，也不把对方的 Markdown 或 memory 当接口。`trading_system` 现有对 `trad` 正式计划的单向只读对照可以继续存在，但它不是本 AI 分支的输入、消费者或反向依赖。

## 4. 目标架构

### 4.1 双链并行，而不是插入正式主链

```text
现行正式链 A
  point-in-time facts
    -> selector
    -> per-trader RL RAW
    -> Team Gate / PositionSizing / execution rules
    -> formal trading plan
    -> formal paper account

统一 Evidence Plane（既有事实的只读投影）
  同一 decision clock
    -> 复用 fix-xu generation/T1 与 canonical selector snapshot 内容身份
    -> 市场/板块/个股/资金/事件事实
    -> selector ranked longlist + 按轨账户状态生成的 RL RAW
    -> 各研究轨自身持仓/现金

AI 研究挑战链 B
  Docker scheduler/research producer
    -> immutable compact request/outbox
  Windows host research runner
    -> codex exec --output-schema --ephemeral
    -> .agents/skills/trading-decision
    -> raw response + runner receipt/inbox
  Docker deterministic validator/compiler
    -> validated target portfolio
    -> A isolated continuous paper account

同窗评价
  F formal + R RAW + A AI decision
    -> same-window attribution and feedback

UI
  formal plan + primary AI research plan + differences + lineage
```

硬边界：链 A 永远不读取链 B 的结果。Docker 正式 scheduler 仍是正式 request 的唯一消费者；主机 runner 只消费 research outbox，不能接 scheduler request、正式计划 writer、账户或模型 registry。主机输出一律先视为不可信 inbox，只有 Docker schema/cutoff/identity 校验通过后才能进入隔离研究根。AI 超时、拒答、缺数据或 schema 失败时，正式链仍正常完成并把失败计入评价；A 轨只允许回退到基于 A 轨自身账户状态生成的当日 RAW，不得复制 formal 答案或旧 AI 结果。越过现金、T+1、整手、停牌、涨跌停、费用、账户和订单安全边界的目标，必须由确定性编译器拒绝或收窄。

### 4.2 不定义新的永久“研究基线模型”

项目只保留两个业务身份：

- 当前正式冠军：现行正式链；
- 当前研究挑战者：AI trading decision 分支。

每次实验为可复现而冻结 selector、RL、账户和数据摘要，这叫“实验快照”，不是第三个长期模型身份。不得再创造类似“某日冻结 selector 研究基线”的长期入口。历史模型若无消费者，只保留复现实验所需的 hash、manifest 和最小归档证据。

### 4.3 一个主机侧 AI 入口，一个隔离决策契约

不得为 selector 审议、RAW 审议、portfolio 审议和多 AI 审稿各建一套 provider、密钥、历史目录和调用器，也不得在 `trad` 内继续维护一套与 Codex CLI 重复的 provider 控制台。

统一保留或复用：

- point-in-time 事实读取和 source digest；
- fix-xu 已落地的 generation/T1 receipt、canonical selector snapshot digest、current selector/RL identity resolver 和隔离 replay/account 语义；
- JSON schema 校验；
- 内容身份组件、调用回执、超时和降级；
- 模型/skill/schema/policy 版本留痕；
- 隔离研究账户和同口径评价。

AI producer 只复用上述内容组件，不复用 selector replay、production-aligned replay 或 RL training sidecar 的完整 request/fingerprint。A outbox 按自己的字段和生命周期计算 `ai_input_fingerprint`；Evidence Plane 不调用 replay 去证明每日事实，也不把 selector 的 T2 actual-read 归因清单复制成 AI 门禁。

不复用的旧业务语义：

- 旧 attribution-only prompt 和固定 `primary_cause / attribution_breakdown / guard_grade` schema；
- 旧 materializer 的全局 `cloud_review_last/history` 混合读法；
- promotion、system overview、training page 对旧归因字段的消费。

每日交易建议新增一个 research-only `ai_trading_decision / trading_decision_v1` 契约。A 读取 selector TopN、RL RAW 和多维事实后输出目标组合；formal 答案只属于评价 join，绝不进入模型输入。旧 `live_plan_case` 是 attribution catalog 中没有实际 latest/history 的空场景，不能因为名称相近就复用成新业务契约。

主机 runner 只使用用户现有 Codex 认证和 provider 配置，不在仓库保存密钥。每个 `policy_version` 必须显式记录并校验实际 provider、model、reasoning、Codex CLI 版本、skill bundle 和 output schema 指纹；用户配置在窗口中改变时 fail closed，或从下一交易日启动新版本，不能静默混样。模型升级在窗口之间主动进行，而不是让一个实验在运行中自动漂移。

selector 质量、RAW 动作、持仓/资金、市场/板块和事件证据只作为 `reason_codes` 的归因维度，不是五个 scene。旧 attribution-only schema、超大 payload、项目内 provider transport 和全局 mixed last 在迁移期只为已有消费者保留；消费者清零后停止生产，不与新 research runner 长期双轨运行。

## 5. AI 输入：紧凑、同窗、决策时可见

### 5.1 单一决策时钟

所有输入由一个不可分叉的决策时钟生成：

- `as_of_date`：计划依据的交易日；
- `decision_cutoff`：该计划允许看到信息的最晚时间；
- `execution_date`：预期 T+1 执行日；
- `market_data_cutoff`：行情和资金数据截止；
- `external_evidence_cutoff`：公告、新闻、政策发布时间截止。

如果任何必需资产的日期晚于 cutoff，拒绝构建 fact pack；如果资产过旧，标记 `partial` 或 `unavailable`，不得把“最新文件”静默当成“当时文件”。这从生产端消除日期错配，而不只是事后报警。

历史样本若需要重建 selector snapshot，必须走 fix-xu 已签出的 `research_iofast` 冻结卷、reader lease、formal-current request identity 和 staging 发布；日常前瞻 A 只读取已发布 canonical snapshot 及其内容身份。两种情况下都不允许 Evidence Plane 自己回放 selector。T2 actual-read manifest 只服务 selector 因果归因，不是 AI compact request 的常规前置。

### 5.2 必需事实

第一阶段每个日期只建立一个共享 Evidence Plane 只读投影；再按 A 轨自身账户状态投影成紧凑 fact pack。它只引用既有事实和内容摘要，不另建数据更新、selector replay 或血缘生产链。四席共用市场时钟和外部事实，席位差异只来自其候选、RAW、风格和账户。

| 分组 | 最小内容 | 来源原则 |
| --- | --- | --- |
| 身份 | canonical selector snapshot、四席 RL serving artifact、A 轨账户/state、费用/执行契约 digest，以及 generation/T1 引用 | 复用当前 SSOT 和 fix-xu 内容身份组件；AI 请求另算自己的 fingerprint |
| 市场 | 主要指数 OHLCV、MarketEnv 概率、breadth、波动和流动性 | 读取既有 point-in-time facts，不重算第二套市场状态 |
| 板块 | 板块涨跌、热度、广度、资金、拥挤/集中度的连续事实 | 不恢复已退役的硬状态码主链 |
| 个股 | 近期 OHLCV、收益/回撤、波动、换手、涨跌停、流动性、相对板块强弱 | 稳定数值特征，不让 AI 从长 K 线原文猜测 |
| 四席 | selector ranked TopN、A 轨 RAW target、当前持仓、动作变化、模型置信和席位风格约束 | A 可在 TopN + 当前持仓内形成目标，不读取 formal 答案 |
| 账户 | 现金、持仓、可卖数量、席位预算、预计费用 | 只供研究计划编译，AI 不负责账务计算 |
| 外部证据 | 公告、政策、新闻、资金事件的标题/摘要、来源、发布时间、抓取时间、证据级别 | 只允许决策时已发布且可追溯内容 |
| 经验提醒 | 当时已存在、来源明确的 `review_memory` 警告 | 必须按历史快照读取，禁止用今天的 memory 回填过去 |

首轮真实 AI 样本的输入就绪条件到这里为止：canonical selector snapshot 内容摘要、四席 RL serving identity、A 轨 account/state digest、cutoff 和实际 source hash 完整即可。缺少 selector 内部 T2 actual-read manifest 时可以比较 A/F/R，但结论只能是下游组合决策增量，不能宣称某个 selector 特征造成了收益。

### 5.3 外部新闻和政策的现实边界

- 日常前瞻 shadow 可以在决策时联网获取并立即冻结来源、发布时间和正文摘要。
- 历史回放不得用今天的搜索结果重建过去认知；缺少当日快照时，只能做“本地事实版”回放。
- 外部证据可以进入隔离 AI trading decision 的 point-in-time 事实包，但不得回写正式 selector 分数/registry、RL observation/reward/action/label、Team Gate、订单或正式账户。
- 保持项目现有 no-event-message / Polymarket 边界，不恢复第二个正式事件信号消费者。
- 新闻缺失表示“未知”，不表示“没有风险”。

### 5.4 分层证据和载荷瘦身

当前约 1.70 MB 的通用 payload 不适合作为逐日逐席建议输入。新载荷必须：

- 不复制完整上游 JSON，只保留决策所需字段和 source reference/hash；
- 常驻层只含市场状态、四席风格、研究轨账户摘要、selector ranked longlist 和现有持仓；
- 候选层只展开当前长名单和持仓的稳定数值特征，不把全市场 K 线塞入 prompt；
- 事件层只在候选/持仓命中有效证据时加载短摘要和反证；
- 用结构化数值摘要代替长篇说明；
- 大文本外部证据只保存短摘要和引用，不把全文塞入 prompt；
- 在首批样本上证明信息保真，同时将 payload 和 prompt 体积至少降低 60%；
- 记录 token、延迟、超时和费用，后续以实测 p95 决定硬上限，不凭空扩窗口。

A 的模型可见输入使用结构化路径正向 allowlist，只允许 selector TopN 的 point-in-time 特征/rank/score、A 轨 RAW、A 轨账户与持仓、席位风格、市场/板块/资金/事件事实、cutoff 和证据引用。formal target/order、未来 outcome 和旧 AI response 只能留在调用外 lineage；验证必须检查结构化路径，不能只做字符串搜索。

首轮不建设自由浏览器或无限工具调用。若固定样本证明紧凑 pack 经常因缺少特定证据而拒答，可在同一 Evidence Plane 上增加受限的只读 `evidence_request`：AI 只能按已登记的 symbol/sector/source id 请求结构化补页，调用次数和字节数有上限，补页同样冻结 cutoff 和 hash。它是同一输入层的按需读取，不是第二套研究主链；没有缺口证据时不得预建。

## 6. AI 输出：最小可执行契约

### 6.1 输出目标组合，不输出补丁动作

AI 的业务输出是每席归一化目标组合，不是对 RAW 逐条打补丁，也不是订单。目标仓位天然可以表达新开、增持、维持、减持和退出，避免继续维护一套不断增长的动作枚举。

- A 轨可见同席 selector TopN、RL RAW 和 A 轨持仓；非零目标只能落在 TopN + A 轨当前持仓。
- AI 可以保留、否决或调整 RAW，也可以提拔 TopN 内 RAW 未激活股票，因此首轮已能覆盖候选复核与操作复核。
- AI 不能全市场自由造票，不能读取 formal 目标/订单，也不能改 selector 或 RL 的正式产物。
- A 胜出只能证明“AI 在当前 selector + RL 证据上有增量”，不能证明 RL 可退役。
- 只有前瞻错误样本证明 RAW 锚定或候选覆盖是主要瓶颈时，才在新 `policy_version`、新窗口启动 no-RAW 消融或更宽的确定性 tradable longlist；不回写首轮窗口。

最佳持有期不预设为 H2、H3 或 H5。AI 每日重新给出目标仓位和失效条件，持有周期由连续决策、价格/股性、板块/市场、资金和事件状态共同形成，再用实际持有期分布和机会捕获评价。

### 6.2 最小字段

| 层级 | 字段 | 用途 |
| --- | --- | --- |
| 关联 | `schema_version / ai_input_fingerprint` | 将不可信模型响应关联到可信 compact request；日期、上游身份和 policy identity 由 runner receipt/validator 绑定，不让模型回显后冒充事实 |
| 状态 | `status=ready|partial|unavailable` | 显式降级 |
| 席位 | `decisions_by_trader.{stable,trend,opportunistic,explorer}` | 精确覆盖四席，style profile 和账户身份以可信输入为准 |
| 目标 | `symbol / target_position_seat_local` | 复用 RL 现有席位内目标仓位语义；当前持仓必须全部显式给目标，新增只列非零目标 |
| 证据 | `reason_codes / evidence_refs` | 每个目标只引用 `/model_input/...` 内少量高价值事实，反证也使用同一引用机制 |
| 拒答 | `abstain_reason` | 缺数或冲突时不强猜 |

不新增“看起来完整”但没有消费者的字段。AI 自报 confidence 不作为概率或下单权重；UI 更应展示证据覆盖、冲突和缺口。

上表是 `trading_decision_v1` 的最小机器边界。RAW 对照保留在输入 lineage 和差异报告，不复制为另一套输出 schema。目标组合未列出的未持仓候选视为零目标；所有当前持仓必须显式列出，避免“缺字段”被误解为退出或维持。

### 6.3 确定性研究计划编译器

AI 只输出建议，不输出订单。编译器复用现有纯函数和执行契约，负责：

- 校验股票仍在 A 轨冻结候选范围；
- 校验目标权重、单票上限、席位预算和总暴露；
- 席位拒答、partial 或语义越界时，回退到同一 A 轨账户生成的完整 RAW，不得读 F 或其他轨账户；
- 生成隔离的内存 `AI research target plan`，不把目标冒充订单或成交；
- 写明未采纳建议及原因；
- 绝不调用正式计划 writer、正式账户 ledger 或 registry writer。

次日开盘价、现金、费用、T+1、可卖数量、整手、涨跌停和停牌由后续隔离 paper 执行阶段复用现有 named-seat 执行契约处理；决策日不得猜测未来可执行事实。自然语言不能绕过这些约束。

## 7. skill、记忆和多 AI 的使用方式

### 7.1 `.agents/skills/` 是唯一项目级 skill 来源

项目新增的 AI 能力选择仓库根目录 `.agents/skills` 作为唯一来源，满足用户要求的独立目录管理，也避免另建非标准目录后再安装或链接副本。实施前必须用本机当前 Codex CLI 做一次 skill discovery 预检；若当前版本不能发现该路径，应停在预检阶段调整入口，不复制第二份 skill：

```text
G:\gp\trad\.agents\skills\
  trading-decision\
    SKILL.md
    references\
      evidence-policy.md
      output-contract.md
```

目录规则：

- 一个业务目标一个 skill，不按 selector/RAW/portfolio 或 stable/trend/opportunistic/explorer 复制；席位差异由结构化 style profile 表达；
- 第一阶段只有 `trading-decision` 和两个必要 references，不提前创建 selector critic、portfolio critic、市场/行业/个股研究或 `_shared` 空目录；
- `.agents/skills/` 只放 AI 推理流程、references、少量固定样例和必要的 skill 自测资料，不放 provider、fact builder、schema validator、研究计划编译器、scheduler、账户、评价或正式交易代码；
- 禁止在 skill 目录内形成第二套 Python 应用或第二套数据主链；确定性业务代码继续留在现有项目分层；
- `references/output-contract.md` 只解释输出语义，不能复制一份可漂移的可执行 schema；validator 和契约测试仍是机器校验唯一来源；
- `config/prompts` 只能保留 scene bootstrap、schema 绑定和加载入口，不再复制长篇 skill 正文；Python 中也不得再内嵌同义 prompt；
- 主机 runner 必须以 `G:\gp\trad` 为工作根加载这份 exact bundle，并记录 skill/reference hash；不能仅凭目录存在就宣称实际加载成功。

### 7.2 一个决策 skill，按需加载 references

第一阶段只创建 `trading-decision`，内容至少覆盖；其中当前 P0 尚未提供的板块、个股走势、资金、公告/新闻/政策事实只能作为显式 gap，不能由 skill 自行浏览或补造：

- 业务目标和禁止越权项；
- 证据优先级；
- 市场、板块、个股、资金、公告/新闻、候选/RAW/持仓的检查顺序；
- 席位风格作为输入 profile，而不是四套重复 prompt；
- 必查反例和拒答条件；
- 严格输出契约；
- 不得输出未来数据、精确收益承诺或当期候选宇宙外股票。

`SKILL.md` 只写稳定决策顺序、职责边界、反例和引用路由；证据纪律和输出语义分别放在两个短 reference 中，输出机器 schema 仍由代码 validator 唯一维护。这样不是“大总 prompt”：市场/行业/个股事实由紧凑结构化输入提供，四席 style 是输入数据而不是四段重复文本。

selector、RAW 和 portfolio 是归因维度，不是三个生产 skill。未来若同窗案例持续显示 selector 供应缺口，可以再提一个离线诊断 skill 方案；它不得接 scheduler 或生成最终建议。市场、行业、个股深研也只有在 Evidence Plane 存在可重复数据缺口且有明确消费者时才新增，不预先复制 `trading_system` 全套目录。

每次结果必须记录 `skill_name`、显式版本、整个加载 bundle 的内容指纹，以及实际加载的 references。改 provider、model、reasoning、skill、schema 或候选范围等同于改研究策略：生成新 `policy_version`，从下一决策日生效并重新开始窗口计数；不能回写历史结果，也不能把不同版本混进同一评价窗口。只有证明输入输出语义未变的纯 runner/transport 修复可以不重置。

### 7.3 记忆分两类

- Codex 本地记忆：帮助开发和人工研究，不能直接作为可比交易事实。
- 项目可审计记忆：继续复用 `facts -> review_case_pack -> review_memory / strategy_quality`，只有带日期、来源 lane 和上游证据的历史快照才能进入 AI fact pack。

AI 每日建议不能直接自动写回长期记忆。后验成熟后，先进入统一 review case，再由现有 memory 主链吸收，避免模型自己证明自己。

### 7.4 MoA-X 和多模型

- MVP 只用一个主模型，先回答“AI 是否有增量”，避免模型差异成为第二个变量。
- MoA-X 第一用途是只读反方评审：检查证据遗漏、未来泄漏、职责越界和反例，不直接生成第二套正式建议。
- 只有高影响或主模型证据冲突的少量样本，才调用异构 reviewer。
- 若以后比较模型，必须让模型在同一冻结 fact pack 上独立输出，再由确定性规则比较；不得让后一个模型看到前一个模型结论。
- 多模型是否保留由增量纠错率和成本决定，不因“模型更多”自动保留。

## 8. UI 和用户可见结果

交易计划页只增加一个并列研究区，不复制两份完整页面：

| 现行正式操作建议 | AI 最终研究建议 |
| --- | --- |
| 当前唯一正式计划，可进入既有纸面账户 | 研究挑战者，不执行，不改正式账户 |
| 展示正式 action/target/order | 展示 AI 动作、编译后研究 target、差异原因 |
| 保持现有身份和证据 | 显示 `as_of`、模型、skill、事实覆盖和降级状态 |

下方只展示差异表：`trader / symbol / RAW / formal / AI target / paper-compiled / evidence / invalidation`。

“AI 最终研究建议”表示 A 轨已校验并编译的目标组合。主页面不得并排展示 formal、RAW、AI 等三套可操作建议；RAW 只在研究详情用于解释 A 与现行链的差异。

显示规则：

- AI 不可用时，不复制正式建议伪装成 AI 成功，只显示 `unavailable`；
- 数据 partial 时明确缺哪类事实；
- AI 建议永远带“研究、不执行”的视觉状态；
- 不展示大段 prompt、长篇市场评论或两份同质早报；
- 不把 AI 自报 confidence 画成可交易概率；
- 页面只读 resolver 必须继续经 `zui.services.*` facade，不让 UI 重算业务结论。

## 9. 科学评价设计

### 9.1 F/R/A 三轨同日起跑

| 轨道 | 决策来源 | 回答的问题 |
| --- | --- | --- |
| `F formal` | 当前 selector -> RL -> Team Gate/PositionSizing 的正式计划，映射到同一研究执行口径 | 现有完整业务链表现怎样 |
| `R raw` | 当前 selector/RL RAW，不经 AI 和启发式下游，由同一确定性编译器执行 | 当前 RL 原始决策表现怎样 |
| `A AI` | `trading-decision` skill 读取 selector TopN、RAW、多维事实和 A 轨账户后给目标组合 | AI 综合决策是否优于现行完整业务链 |

主业务差值是 `A-F`，因为 AI 最终要挑战当前正式冠军。诊断差值中，`F-R` 是现有下游业务判断增量，`A-R` 是 AI 组合判断相对 RAW 的净增量。沪深 300 和 cash 只作市场环境参照，不作为四席资金权重依据。

三轨不是三个产品：`F/R` 是既有对照，真正新增的产品面只有 A。窗口结束后按席位关闭无增量的 A，长期最多保留一个 AI 研究 producer。

### 9.2 同口径硬条件

- 四席同一窗口、同一 decision clock 和同一市场/外部事实内容摘要；每个 A request 使用自己的 `ai_input_fingerprint`，但引用相同的上游 selector/RL/执行契约身份组件；
- 首日三轨每席初始 5 万元、总计 20 万元，初始现金/持仓完全一致；首日后各轨使用自身连续账户，差异是策略结果而不是口径污染；
- F 通过既有 formal-current research replay 基于 F 轨状态形成正式目标；R 基于 R 轨状态运行冻结 RL；A 基于 A 轨状态运行同一冻结 RL 后交 AI 综合决策；
- Phase 0 必须先确认 RL RAW 是否依赖持仓/前序目标：若无关，可共享同一 policy intent 并记录契约；若相关，R/A 必须分别生成 RAW 并记录 state/account digest，未确认前不得宣称闭环同口径；
- 三轨共享同一 canonical selector snapshot 内容摘要、费用、滑点、T+1、整手、涨跌停和执行编译器；各轨只允许账户/state digest 因先前策略结果而分叉；A 的 eligible output universe 固定为同席 TopN + A 轨持仓；
- A 的输入由结构化路径 allowlist 构建，调用外 lineage 证明 formal target/order 没有进入模型；
- AI 输入先于结果落盘；
- 评价只使用成熟交易日；20 日中期读板必须有 1 个计划预滚动日和 20 个成熟 outcome 日，复用 fair25d 时严格使用共同 26 个计划日/25 个评价日和逐轨连续账户；
- provider/model/reasoning/skill/schema 变更分段，不把不同版本混成一个样本；
- 历史联网信息不完整时不得冒充完整 AI 回测。

### 9.3 指标分工

主指标：

- 费后总收益差；
- 最大回撤差；
- 最差日/尾部损失；
- 费用和换手；
- 可执行率与拒单原因。

辅助指标：

- Sharpe、胜率、profit factor、平均暴露；
- 上涨参与率、错失收益、持仓连续性和实际持有期分布，用于识别 AI 是否只会降仓或机械固定持有日；
- AI `abstain` 比例、schema 成功率、数据完整率、延迟和成本；
- 四象限：AI 相对 R 改对、改错、未改且 R 正确、未改且 R 错误；
- 按市场状态、板块状态、动作类型和席位分层。

统计单位是日级组合收益，不能把股票数或四个席位当成独立样本放大显著性。paired bootstrap / permutation 只作区间辅助，不升级成 20 日硬门，也不要求所有指标每次同时变好。

### 9.4 继续、停止和正式采用

技术通过条件：

- A 至少 5 个固定样本的 schema、identity、cutoff、证据边界和编译器校验全部通过，才可生成首个前瞻研究日；
- future leakage 为 0；
- 正式计划成功率和时延不受影响；
- host runner 或云端推理失败不会写空响应，也不会用旧 AI 结果覆盖当天状态。

研究继续条件：

- 共同预滚动后首个 20 个成熟 outcome 交易日形成 F/R/A 完整同窗样本；主评价保留全部 20 日，A 至少 19/20 日有效且四席目标完整，才达到 95% 技术标准；
- 至少能定位 AI 在哪些动作/状态下改对或改错；
- 没有出现靠未来信息、错账户或不同窗口制造的假增益；
- runner/云端失败日不删除并计入 intention-to-treat 主评价；A 对失败席位退回 A 轨自身状态生成的 RAW；有效调用子样本只作辅助；
- 若 A 无可识别增量，停止扩 prompt、扩字段和扩模型，直接关闭 AI decision runner/producer。

节奏和初始研究容忍线：

- 第 10 日只看泄漏、覆盖、编译和灾难性伤害，不因普通盈亏改 skill；灾难性伤害线由 Phase 0 基于现有日收益/MDD 分布 no-write 校准后预登记，不在本方案凭经验写死；
- 第 20 日第一次 `stop/continue`：依据 Phase 0 预登记的最小有意义收益差、可接受 MDD/尾损代价和技术有效率判断，不把未经校准的 `0.5pp/2pp/5pp` 当硬阈值；
- 若收益无改善且 MDD 也未改善，或有效修改日少于 3 日导致无法识别增量，关闭 A 轨；
- 第 40 日要求同一 `policy_version` 的两个非重叠 20 日窗口相对 F 方向一致且聚合费后增量为正；达到同一版本 60 日、三个非重叠窗口后才讨论正式候选。仅优于 R、不优于 F，只能记为研究线索，不能成为 formal candidate。

这些是研究节奏，不是统计显著性或正式晋级门。Phase 0 必须用现有日收益/MDD 波动做一次 no-write 合理性校准并预登记具体容忍线；开跑后不得按结果修改。

正式采用讨论条件：

- 同一 `policy_version` 至少 60 个前瞻交易日；
- 同一版本至少 3 个互不重叠的 20 日窗口和 2 类市场状态；
- 每席独立判断，不要求四席一起采用；
- 相对 F 的聚合费后增益为正且至少 2/3 窗口同方向，或以预登记的小收益代价换取明确的 MDD/尾损改善；
- 相对 R 的净增量只用于证明 AI 能力来源，不能代替相对 F 的正式冠军挑战；
- MDD、尾损和换手未越过预先登记的容忍线；
- 成本、失败率和维护成本可接受；
- 必须再次由用户明确批准，才能讨论任何正式接线。

`opportunistic` 作为当前正向控制，AI 若持续伤害它，应保持 RAW/正式链，不因其他席位受益而强行统一采用。

## 10. 分阶段实施计划

### Phase 0：完成一致性地基并签出 AI 边界

目标：不重做已完成的 selector replay T1，先按 `fix-xu-1.md` 闭合 T2/T3，再把已验收的内容身份接到 AI 消费边界；不训练、不改正式交易行为。

1. 冻结没有独立新窗口支持的 RL 长训、补 seed 和邻近参数枚举；记录当前四席正式 identity 作为实验快照，不创建新的永久“研究基线模型”。
2. 先完成 `fix-xu-1.md` T2/T3 的逐轨账户、seed、费用/执行/市场/计划身份和反例 fixture；在此之前保留现有未接线 P0/P1 产物，但暂停扩大 scheduler、UI 和自动 shadow。
3. 局部更新现有 `docs/architecture/PROJECT_CONTRACTS.md` 和 `docs/architecture/repo_entrypoints.md`，签出 research-only 身份、F/R/A 生产者/消费者、outbox/不可信 inbox、逐轨账户状态、A 的 TopN + 持仓 universe、失败 fallback、禁止写回、`.agents/skills/` SSOT、统一开关和回滚边界；不新建同义契约。契约只按 `rg` 命中的相关小节局部编辑，不整篇重写。
4. 同步修正现有 T1a 的歧义：AI 与 replay 复用相同内容身份组件/纯 resolver，但各自计算 request fingerprint；不得让 A 依赖 production-aligned replay 或 RL training sidecar 的请求生命周期。
5. 从 A 所需的正式事实生产者建立一个 `as_of_date/decision_cutoff`，贯穿 compact request；不为维持旧 1.70 MB payload 而继续修补旧总包生成器。
6. 对 A 消费边界做一次 no-write 检查，只核对 canonical selector snapshot 日级内容摘要、四席 RL serving artifact/manifest/signature、A 轨 account/state digest、Evidence Plane cutoff/source hash 和费用/执行契约；不得重跑 selector T2 实读文件、blend、MarketEnv 或 CandidateGeneration 内部归因。
7. 从既有 facts 构建共享 Evidence Plane 只读投影和 A compact pack，不再复制完整 938 KB case pack；AI outbox 独立计算 `ai_input_fingerprint`，并用同批样本核对关键事实保真。
8. 为 A 建立结构化输入 allowlist，禁止 formal 目标/订单从嵌套摘要或引用间接泄漏。
9. 用现有日收益/MDD 序列 no-write 校准第 9.4 节研究容忍线并一次性预登记；列清旧 cloud scene、attribution-only schema、超大 payload、provider/UI 和兼容 key 的真实消费者，未证明消费者清零前不删除。
10. 定义首个 `policy_version`：显式冻结当前选定的 provider、model、reasoning、Codex CLI、skill bundle 和 schema；本机当前 `gpt-5.6-sol/high` 只是可选起点，必须经固定 fact pack 技术样本后再采用。

验收：`fix-xu-1.md` T1/T2/T3 全部通过；generation/T1 与 canonical snapshot 身份可直接引用；逐轨账户和执行身份反例全绿；新 compact request 日期一致、拥有独立 `ai_input_fingerprint`，payload/prompt 至少缩小 60% 且关键事实无丢失；未新增 selector replay/receipt/血缘入口；正式计划、账户、registry 和 latest/history/manifest 无变化。若地基或 AI 消费边界的日期、来源、生产者或消费者仍说不清，不进入真实 AI 调用和自动 shadow。不得以“再核一遍 selector 内部”无限延期。

### Phase 1：一个 skill、一个 AI 轨的垂直切片

目标：目标在 3 个工作日内产出第一份可执行但不执行的 A 研究目标组合，证明链路闭合，不宣称赚钱。

1. `P1-1a` 创建最小 `trading_decision_v1` 机器 schema 和契约测试；模型只输出业务决策，可信身份留在 request/runner receipt/validator。
2. `P1-1b` 创建 `.agents/skills/trading-decision/SKILL.md` 和第 7 节两个必要 references；不创建其他 skill 空目录或适配副本。
3. `P1-2` 复用现有纯函数和执行契约建立目标组合编译器，覆盖成功、partial、schema invalid、越界目标和拒答路径；禁止调用正式 writer、ledger 或 registry。
4. `P1-3` 在调用真实 AI 前完成两日 F/R/A fixture：首日以确定性测试目标制造合法账户分叉，第二日分别读取各轨账户/state 生成 RAW，证明轨道没有共享错误状态。
5. `P1-4` 建一个 `trad` 原生的薄主机 runner 和 Docker validator：runner 只消费 A research outbox，以仓库为工作根调用 `codex exec --output-schema --ephemeral`，只写不可信 inbox/receipt；Docker 记录 bundle、references 和实际模型身份并完成至少 5 个固定决策样本。
6. `P1-5` 用结构化路径 allowlist 证明 formal 目标/订单未进入模型，再对一个真实日期生成四席 A 目标、编译结果和 lineage；不复制 `trading_system` 的脚本、prompt、状态文件或 Markdown 章节校验。

验收：两日 fixture 先证明逐轨账户闭环；A 再使用与 F/R 相同内容身份组件、冻结 RL identity、费用和执行契约；所有当前持仓有显式目标；编译器每个接受/拒绝都有原因；关闭开关后正式链行为不变。Phase 0 + Phase 1 目标合计 6 个工作日；到期必须交付最小切片或 `narrow/stop`，不能继续扩设计，但时间目标本身不替代技术验收。

### Phase 2：F/R/A 自动 shadow 和连续账户

目标：同日起跑三轨，形成真正可比的前瞻业务证据。

1. 正式计划和 A fact pack 就绪后，由 Docker producer 原子写 research outbox；Windows Task Scheduler 只唤醒 host runner，失败不得回滚、覆盖或阻断正式计划。host runner 不能成为正式 scheduler request 消费者。
2. 初始化三轨同资金、同持仓、同费用的隔离连续研究账户；第一轮固定四席预算，不同时试验跨席资金重分配。
3. 收盘后用现有执行/评价口径回填成交、费用和 outcome；结果不直接写回 skill 或长期 memory。
4. UI 经现有 facade 只展示 formal 与 A 两栏；R 只进研究详情。
5. 共同预滚动后连续收集 20 个前瞻成熟 outcome 交易日；provider/model/reasoning/skill/schema 在窗口内冻结，只允许修不改变语义的 runner/transport bug，其他修订启动新版本。

验收：四席同窗覆盖，F/R/A 身份和账户连续，timeout/partial/unavailable 有回执；20 日读板具备共同 1 日预滚动和 20 个成熟 outcome 日，后续 fair25d 具备共同 26/25 日轴；正式计划和正式账户完全不受影响，统一开关可同时停止调用、写入和 UI 研究栏。Phase 2 接线目标 2 个工作日，从开始实施到 shadow 起跑目标 8 个工作日；到期触发收窄/停止复核，不因工期放宽账户或数据口径。

### Phase 3：去留、归因和证据驱动扩展

目标：回答 AI 组合判断是否有可识别增量，以及增量/伤害主要发生在哪类事实和动作。

1. 第 10/20/40/60 日按第 9.4 节读板，对每席分别作 `stop / narrow / continue`，不要求四席统一。
2. 主输出 A-F；诊断输出 F-R、A-R，以及费后收益、MDD、尾损、换手、费用、暴露、机会捕获、持有期和编译拒绝原因。
3. 用 `reason_codes` 分解 selector 供应、RAW 时机、持仓/资金、市场/板块、事件证据和 abstain；这些是诊断，不是新生产模块。
4. MoA-X/异构 reviewer 只读检查少量冻结争议案例，不得改写已落盘建议。
5. 若 A 胜出但反复受 TopN 覆盖限制，才单独测试更宽的确定性 tradable longlist；若反复出现 RAW 锚定错误，才在新版本/新窗口启动 no-RAW 消融。
6. 只有真实错误样本证明有必要时，才做“有/无 selector 分数”“有/无 RAW 证据”等单个消融，或提出离线 selector diagnostic；不预建完整实验矩阵。

停止规则：无前瞻增量就关闭，不扩 prompt、字段或模型；只在特定状态有效就收窄；opportunistic 被伤害则该席保留现行链；数据链不可信则回 Phase 0，不让 AI 解释数据错误。

### Phase 4：正式候选或完整退役

可能结果只有三类：

1. `stop`：AI 无稳定增量，关闭 task/UI，保留最小 manifest、identity 和结论，消费者清零后删除专属产物。
2. `research_only`：局部有效但证据不足，继续隔离 paper，不触碰正式链。
3. `formal_candidate`：同一 `policy_version` 至少 60 个前瞻日、三个非重叠窗口，逐席相对 F 达到标准后，另行提出发布和旧 producer 退役方案，并再次获得用户明确批准。首轮 A 因读取 RAW，不能据此退役 RL。

本方案不授权正式接线、删除旧业务 producer 或改变资金/订单/仓位。

## 11. 旧能力的迁移和退役

### 11.1 现在保留

| 能力 | 决定 | 原因 |
| --- | --- | --- |
| 当前正式 selector | 保留为正式 producer 和首轮共同候选供应 | A 仍依赖同一 ranked TopN；扩池或替代必须另有证据 |
| 当前四席 RL incumbent | 保留为正式冠军和 R/A 对照，不立即删除 | 当前仍是正式消费者和 A 的输入，且 opportunistic 同窗 RAW 为正 |
| Team Gate / PositionSizing / 执行 / 账户 | 作为当前正式链保留 | 研究期不能移除；其中启发式业务判断与确定性安全职责必须拆开评价，不能把整层永久绑定 |
| fair25d / replay / evaluation | 保留并复用 | 是同口径评价主链 |
| review case / memory / quality | 修正时效后保留 | 是项目已有可审计认知主链 |
| JSON 校验、identity、receipt 语义 | 保留必要部分 | 这是可审计边界，不等于保留旧 provider/HTTP 实现 |

### 11.2 旧 cloud scene 迁移/退役矩阵

| 旧 scene | 当前生产者 | 当前消费者/业务价值 | 决定与替代入口 | 退役条件和回滚 |
| --- | --- | --- | --- | --- |
| `governance_case` | scheduler `review_case_pack` 后 best-effort 调用旧 auto service | 云端设置页、system overview/promotion 等旧归因读板；不进入正式交易或晋级裁决 | 退役云调用。保留本地 `review_case_pack / review_memory / strategy_quality / promotion_evidence` 作为事实入口；需要人工深研时显式提交冻结案卷，不维持每日自动 scene | 先把 UI/文档/测试从旧 cloud 字段迁回本地事实；停 producer 后观察一个调度周期；回滚仅恢复 best-effort 调用，不回写正式链 |
| `training_post_eval` | scheduler RL batch 与 `run_rl_training_from_schedule` 批次结束后调用 | RL 训练总览读取 scene last；主要是训练后文字归因，不改变模型 registry/current/serving | 退役云调用和训练页 cloud 专区。训练页继续读取 batch result、policy RAW、offline eval、promotion evidence 和 attribution 事实；争议训练批次再由人工或 MoA-X 只读审议 | 迁移 `rl_training_data_service`、页面和相关测试后，确认训练批次无 cloud 写入仍完整；回滚不影响训练，只恢复附加读板 |
| `paper_trading_window` | trader plan export 在 paper window `ok` 后调用 | 云端设置/总览和全局 mixed last；确定性 `paper_trading_feedback`、promotion evidence 已承担业务证据 | 退役云调用。保留 paper feedback、账户连续性、费后收益/MDD/覆盖和 promotion 读板 | 先证明无其他 scene-last 消费者；移除 plan-export 附加调用和 metadata 后跑完整 paper/export focused tests；回滚仅恢复非阻断复盘 |
| `live_plan_case` | 仅 catalog/manual 工作台；当前没有 scene latest/history | 没有运行中业务消费者，只有标签、说明和测试 | 直接作为空 catalog 项退役，不拿名称复用为新 AI decision；新契约使用 `ai_trading_decision` | 清理 catalog/UI/docs/tests 引用；保留历史契约说明即可 |
| `live_trading_window` | 仅 catalog/manual 工作台；项目当前不连接真实券商下单 | 没有实际 latest/history，也不应暗示存在实盘云审议 | 直接退役空 catalog 项 | 清理 catalog/UI/docs/tests 引用；无需迁移数据 |

迁移完成后再处理共享外壳，不能先删底座让调用方悬空：

| 候选 | 退役条件 | 回滚/保留方式 |
| --- | --- | --- |
| 项目内 provider config、HTTP auto service、provider 设置 UI | 上述旧 scene producer 全部停止；新 A runner 完成 test-root 和至少一个调度周期；`rg` 只剩历史/测试迁移说明 | 迁移期保留原文件；完成后整体删除，不为“备用”保留第二套 provider；回滚通过恢复旧版本代码和原配置，不复制密钥 |
| 旧 attribution-only prompt/schema/materializer 和全局 mixed last writer | 所有旧 scene 消费者已迁移，旧字段引用清零 | 历史 JSON 只读归档；不继续生成，不让新 A 写入同路径 |
| 1.70 MB 通用 payload | A compact request 完成同批关键事实保真校验，旧 scene producer 已停止 | 保留一份脱敏 fixture、schema 和迁移说明，不再生产通用大包 |
| plain/inline key 兼容 | 随旧 provider config service 整体退役；当前 active profiles 已使用环境变量引用 | 不另造“内外统一字段”；Codex CLI 认证由用户级配置管理，仓库不保存 key |
| 无消费者的旧冻结 selector 模型 | registry/current、文档、测试、回放、研究引用清零，复现实验已有 hash/manifest | 移出当前入口；必要时只留归档 manifest，不保留“研究基线”身份 |
| 已关闭实验的大体量中间产物 | 结论、identity、关键指标和复现信息已归档，消费者为零 | 按单独清理清单安全删除，不影响当前运行 |

### 11.3 AI 有效后的职责退役边界

| 类别 | 能否替代 | 条件 |
| --- | --- | --- |
| Team Gate 中的业务判断、启发式权重 | 可以成为退役候选 | A 在同一安全层下有独立前瞻增益，且消费者完成迁移 |
| PositionSizing 中的策略性/主观分配 | 可以成为退役候选 | 与现金、整手、费用等确定性计算拆开，被目标组合完整覆盖且有同窗证据和回滚方案 |
| 其他被 AI 研究能力完整覆盖的业务 producer | 可以成为退役候选 | 输入、输出、消费者和评价职责均一一闭合，不保留同义双 producer |
| selector 候选生成 | 不能因 A 在 TopN 内有效直接删除 | AI 仍依赖候选供应；只有更宽且更简单的确定性 candidate universe 在独立窗口胜出才可讨论 |
| 四席 RL | 首轮必须保留 | A 读取 RAW；只有未来 no-RAW 挑战者在新窗口独立胜出，才可逐席成为退役候选，不能四席一起删除 |
| 现金、T+1、整手、停复牌、涨跌停、费用、账户连续性 | 永久保留确定性实现 | 这是交易安全事实，不是模型业务判断 |
| 订单、账本和审计链 | 永久保留 | AI 不得成为事实记录或安全执行者 |
| 正式同口径评价 | 永久保留 | 不能用 AI 定性复盘替代 |

研究阶段 UI 可以长期保留一套正式建议和一套 AI 研究建议作对照；一旦某个 AI producer 正式采用，同一职责只能保留一个正式计划 producer。被替代旧 producer 应在回滚观察期后退役，不能把“两套正式大脑”包装成兼容性长期维护。

所有删除继续遵守：先查 Git 追踪、生产者、消费者、文档、测试和回滚；本文件不是删除授权清单。

## 12. 代码与产物边界建议

以下是实施时的候选落点，编码前仍需按 `AGENTS.md` 做反脑裂检索，不因本文件而强制新建：

| 职责 | 优先复用/调整 | 禁止 |
| --- | --- | --- |
| AI skill SSOT | 根目录 `.agents/skills/trading-decision/SKILL.md` 及两个必要 references | 把 skill 散落进非标准目录、Python、传统脚本目录或多份 prompt JSON；按席位或三层职责复制 |
| Evidence Plane/fact pack | 复用现有正式 facts、fix-xu 内容身份组件和来源摘要纯函数，必要时从 `cloud_review_payload_service.py` 抽出小而明确的 decision builder | 继续向现有 1.7 MB 通用函数堆场景分支，另算第二套市场事实，或新建 AI 专用 selector replay/receipt |
| host runner | 新建一个 `trad` 原生薄 PowerShell runner，只做 outbox claim、Codex CLI 调用、超时/有限重试和 inbox/receipt 原子落盘 | 复制 `trading_system` runner；在仓库维护 provider/key；让 runner 写正式计划、账户或 registry |
| schema/validator | Codex CLI 使用 `--output-schema` 约束输出；Docker 仍做最终 schema/cutoff/identity/eligible-universe 校验 | 只信 CLI 退出码、文件大小、Markdown 章节或模型自报成功 |
| research compiler | 复用现有交易计划纯函数和执行契约，在 review/research 边界生成隔离计划 | 调用正式 writer 或账本 writer |
| scheduler | Docker 只原子写 research outbox；Windows Task Scheduler 唤醒 host runner；正式 `scheduler` request 消费者保持不变 | 在 Docker 内调用用户 Codex 凭据；让 host runner 消费正式 request；inline 阻塞 plan export |
| UI | 复用 `zui.services.*` facade 和 trading plan read model | 页面直接 import `zservices.*` 或重算建议 |
| evaluation | 复用 policy RAW fair25d/offline eval/replay | 新建 AI 专属收益算法 |

推荐产物只使用一个研究根，outbox/inbox/validated/account 不分散到旧 `cloud_review_*` 路径：

```text
runtime_data/research/ai_trading_decision/
  manifest.json
  outbox/<request_id>.json
  inbox/<request_id>/
    response.raw.json
    runner_receipt.json
  history/YYYY-MM-DD/<request_id>/
    response.validated.json
    target_portfolio.json
    paper_plan.json
    outcome.json
  accounts/
```

outbox 是 Docker 产生的不可变请求；inbox 是主机 runner 的不可信原始输出；只有 validated history 可以被 compiler、UI 和评价读取。research manifest 必须引用 runner receipt、实际 provider/model/reasoning/CLI、AI 自有 input/result fingerprint、上游内容身份 references 和 exact skill bundle，不复制上游大 payload，也不把另一业务 request fingerprint 冒充 A 的身份。该路径只是方案建议，正式实施前必须核对 `docs/architecture/repo_entrypoints.md`、生成物生命周期和现有 research root，避免同义目录。不得写入正式 `reports/trader_plans/*`、`runtime_data/accounting/*` 或模型 registry。

## 13. 影响面和不受影响范围

### 13.1 直接影响

- 认知层日期和 payload 生产；
- 旧 cloud provider/HTTP/UI 的迁移退役，以及主机侧 Codex runner；
- research-only `ai_trading_decision` 的 `trading_decision_v1` 产物；
- 根目录 `.agents/skills/trading-decision/` 的单一 skill 和 references；
- Docker research outbox producer 与 Windows Task Scheduler host runner；
- trading plan UI 只读并列展示；
- 研究 paper account 和评价读板；
- 相关 README、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/repo_entrypoints.md`、`docs/howto/evaluation_entrypoints.md` 和测试。

### 13.2 本方案研究实施期明确不受影响

- 正式 selector 分数、registry 和 history；
- 四席 RL reward、observation、action、label、incumbent 和 serving；
- Team Gate 正式等权口径；
- PositionSizing、订单构建、T+1 和正式账户账本；
- 正式 request 的 scheduler 消费者；
- `trading_system` 文件和自动化；
- no-event-message / Polymarket 边界。

未来正式采用和旧业务 producer 退役属于单独发布方案，不由本节授权。

### 13.3 需要先修契约再编码的内容

当前 `docs/architecture/PROJECT_CONTRACTS.md` 将云端能力定义为只读归因，且自动结果只能写现有 `cloud_review_*` 路径。新增隔离 paper decision 虽不触碰正式计划，仍属于契约扩展。实施时必须先更新：

- trading decision 的 research-only 身份和路径；
- F/R/A 生产者、消费者、证据可见性和禁止写回范围；
- `trading_decision_v1` schema、identity、cutoff 和降级；
- `.agents/skills/` 的唯一来源、运行时显式加载、版本/bundle fingerprint 和退役规则；
- outbox/inbox/validated 的信任边界、主机 runner 和正式 scheduler request 消费者隔离；
- UI 的正式/研究双栏语义；
- 各旧 scene、provider/HTTP/UI、attribution-only schema 和超大 payload 的迁移退役条件。

现有 T1a 文本还需做一处语义纠正：AI 消费身份应复用 production-aligned replay 已有的内容身份组件或共享纯 resolver，而不是复用其完整 request fingerprint。selector replay、RL training sidecar 和 AI outbox 生命周期不同，各业务请求必须独立计算 fingerprint；这项修订用于消除耦合，不新增身份平台。

不需要修改 `DESIGN.md`。当前 `AGENTS.md` 已明确要求复用优先、数据先行、反臃肿、单变量验证和反停滞；此次停滞是执行没有遵守这些原则，不是规则缺失，因此也不建议修改 `AGENTS.md`。

### 13.4 回滚和验证

完整可拔除不是“删掉一个 research 目录”，而是关闭后没有任何业务行为残留。实施时必须满足：

- 只有一个统一 feature switch；关闭后同时停止 outbox 生产、host runner 领取、新结果校验和 UI 研究栏，不依赖多处人工关开关；
- 正式 selector、RL、计划生成、执行、账户和账本领域模块对 AI decision 专属模块、skill 和 research 产物保持零 import、零读取；scheduler 编排层和 UI 组合层只能经统一开关调用可选 adapter/facade，关闭后不得调用且正式 resolver 行为不变；
- 维护一张最小所属清单，列清 AI 专属 skill、host runner、UI 区、research 产物和消费者；旧 provider/transport/history 不冒充必须永久保留的共享资产；
- 关闭前后，正式计划、正式账户、registry、正式 scheduler request 和其测试行为不变；
- 最终清理只删除已清零消费者的旧 provider/scene/UI/产物或 AI 专属 skill/runner/UI/research 产物；本地事实、确定性校验、账户和评价能力继续保留。

回滚顺序必须保持简单：

1. 关闭统一 AI decision feature switch，不再产生 outbox，host runner 不再领取新请求；
2. UI 隐藏研究栏，正式栏继续读取原 resolver；
3. 保留已落盘研究样本供复盘，不再触发新的 `ai_trading_decision`；
4. 如确认不再研究，按消费者清零后的所属清单删除专属能力和隔离产物；
5. 旧 provider 和 attribution schema 在迁移验收前保持可回退，迁移完成后不长期保留双 transport/producer。

实施验证统一在 Docker 内执行：

- `app`：Ruff、focused pytest、schema/validator、fact pack、compiler、UI read model 和正式 writer 禁止调用测试；
- `scheduler`：只验证正式 request 消费和 AI decision outbox 生产不阻断主链；host runner 在 Windows test-root 单独验证，结果仍必须回到 Docker 校验；
- `scheduler_iofast`：只有需要长回放或批量重算时使用，运行前按 `AGENTS.md` 预告范围、时长和停止条件；
- 所有 smoke 默认写 `runtime_data/test/*`，不得覆盖正式或 research 前瞻样本；
- 每阶段同时执行 `git diff --check`，并对正式计划、账户、registry 和 latest/history/manifest 做 no-change 断言。

局部实现的命令模板为：

```text
docker compose exec -T app sh -lc "cd /app && ruff check <touched-python-paths>"
docker compose exec -T app sh -lc "cd /app && pytest -q -o addopts='' <focused-tests>"
```

具体测试路径必须在反脑裂调研后确定，不能为了文档完整提前新建一套测试入口。

## 14. 风险与控制

| 风险 | 具体后果 | 最小控制 |
| --- | --- | --- |
| 未来泄漏 | AI 历史表现虚高 | 输入先落盘，cutoff 校验，历史禁用实时搜索 |
| 请求身份耦合 | AI 被另一 replay/training 请求的字段和生命周期绑死，任一侧改动引发无意义重算或误判 | 只复用内容身份组件/纯 resolver；selector、training、AI 各自计算 request fingerprint |
| AI 幻觉 | 编造新闻、原因或目标 | evidence refs 必填，缺证 abstain，确定性编译 |
| 两套正式事实 | UI/消费者误用研究建议 | 隔离根、research 标识、正式链不读、facade 明确区分 |
| host runner 越权 | 主机进程误读正式 request 或写正式产物 | 只授予 research 根读写；outbox/inbox allowlist；Docker 才能 validate/compile；正式 writer 零 import |
| 用户级模型配置漂移 | 同一窗口混入不同 provider/model/reasoning，结果不可比 | 每个 policy version 冻结并核对实际 identity；漂移 fail closed 或新开版本 |
| 重启/未登录导致漏跑 | A 样本缺失，95% 技术覆盖失败 | 借鉴有限重试和状态核对；Windows 任务是否使用 SYSTEM 由实测预检决定，显式恢复 `CODEX_HOME/USERPROFILE`，不只看进程退出码 |
| CLI 成功但产物无效 | 错 schema、旧输出或半成品进入研究账户 | `--output-schema` 仅是第一层；Docker 二次校验 request id、hash、cutoff、identity 和 universe 后才发布 validated history |
| prompt 膨胀 | 超时、费用和维护上升 | 分层 Evidence Plane、按需 references、字段消费者约束、受限补页 |
| 多模型同质 | 成本翻倍但无增益 | 单主模型，争议样本才异构审稿 |
| AI 破坏席位风格 | 四席再次同质化 | 一个 skill + 四席 style profile，逐席账户、逐席评估和采用 |
| AI 只会降仓 | 牛市长期跑输 | 直接输出对称目标组合、opportunistic 正向控制、分市场状态看机会成本 |
| RAW 锚定或候选池过窄 | A 难以纠正 RL/selector 上游损失 | 首轮先保留最小单轨；只有具体错误样本后再单独做 no-RAW 或扩 longlist |
| 后验改 prompt | 过拟合近期结果 | 版本分段，前瞻期内不按盈亏临时修改 |
| 旧链永久兼容 | 维护面继续扩大 | 每个兼容项都写消费者和退役日期/条件 |
| AI 成功后过早上线 | 资金风险和因果不清 | 至少 60 前瞻日、三窗口、逐席发布、再次人工批准 |

## 15. 新人执行顺序

新人不得从“写一个 AI 选股脚本”开始。固定顺序如下：

1. 阅读 `DESIGN.md`、`AGENTS.md`、README 快速入口、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/repo_entrypoints.md`、`docs/howto/evaluation_entrypoints.md`、RL 主线文档。
2. 确认 fix-xu generation marker/T1 receipt、`research_iofast` 只读边界、canonical selector snapshot 内容身份和四席 formal-current identity 仍可用；不重复执行 T2 selector 内部归因。
3. 核验当前四席 selector/RL/account/cost identity 和最新同窗 RAW fair25d。
4. 复核 `review_case_pack / review_memory / strategy_quality / cloud_review` 的日期、来源和消费者，并列出旧 cloud review producer、transport、validator、history、UI 和 scheduler 调用链。
5. 先局部更新现有两个架构契约，签出 research-only 边界、F/R/A、`.agents/skills/` SSOT、统一开关和回滚，并把“复用另一业务 request fingerprint”改为“复用内容身份组件、各自计算 fingerprint”；不新建同义契约。
6. 修单一决策时钟并构建紧凑 Evidence Plane 只读投影；只写 `runtime_data/test/*`，不调用第二套 selector replay。
7. 用一个真实日期生成四席 A no-write fact pack，人工核对 cutoff、上游 identity refs、A 自有 fingerprint、共享事实、TopN + 持仓 universe 和 formal 输入隔离。
8. 创建最小 `trading_decision_v1` schema、`.agents/skills/trading-decision/SKILL.md`、两个必要 references 和隔离研究计划编译器；证明无法调用正式 writer/ledger/registry。
9. 先完成首日合法分叉、次日各轨读取自身账户的两日 fixture；轨道闭环未通过前不调用真实 AI。
10. 建薄 host runner；用 `codex exec --output-schema --ephemeral` 从 repo skill SSOT 运行至少 5 个固定技术样本，验证结构化输出、实际模型身份、bundle fingerprint 和 reference 清单。
11. 对一个真实日期生成四席目标、编译结果和差异；此时只宣称“链路可用”。
12. 接 Docker research outbox producer、Windows Task Scheduler host runner 和 UI 两栏；不改变正式 scheduler request 消费者。
13. F/R/A 同日起跑并连续收集 20 个前瞻成熟日，保留共同预滚动日；窗口内不按普通盈亏改 skill/model/schema。
14. 逐席以 A-F 作主判断，以 F-R、A-R 作归因，结合收益/回撤/换手/机会捕获完成第一次 continue/narrow/stop。
15. 只有具体错误样本证明 RAW 锚定或候选覆盖损失时，才在新版本/新窗口做 no-RAW、扩 longlist 或离线 selector diagnostic；需要 selector 特征因果解释时再补 T2 actual-read manifest。
16. 达到 60 个前瞻日后才提出正式候选方案；每完成一次迁移，立即关闭对应旧 producer/入口，不长期维护同义能力。

每个阶段结束都必须产生状态变化：可运行的 pack、结构化 response、隔离 paper plan、前瞻 outcome、去留决定或旧入口关闭。若一轮工作只增加说明、字段、门禁或文档而没有这些变化，应停止并回到最小闭环。

## 16. 第一轮建议任务包

为避免方案再次停在文档，下一轮只做以下任务，不开长训：

1. `P0-2`：先局部更新两个现有架构契约，签出 research-only 身份、F/R/A 逐轨账户、outbox/inbox 信任边界、TopN + 持仓 universe/fallback、禁止写回、`.agents/skills/` SSOT、统一开关和回滚边界；同时纠正 T1a，只复用内容身份组件，不复用另一业务 request fingerprint。
2. `P0-1`：契约签出后，从正式事实生产者建立 A compact request 的统一 `as_of_date/decision_cutoff`，不继续修补旧通用 payload。
3. `P0-3`：对 A 消费边界做一次 no-write 检查，只核对 canonical selector snapshot digest、四席 RL serving identity、A 轨 account/state digest、cutoff/source hash 和费用/执行契约；T2 selector 内部归因不在本任务包。
4. `P0-4`：从现有 facts 生成 Evidence Plane 只读投影与 A compact pack，独立计算 `ai_input_fingerprint`，目标至少缩小 60%，并用结构化 allowlist 证明 formal 目标/订单未进入模型。
5. `P1-1a`：创建最小 `trading_decision_v1` schema 和契约测试；模型响应只含业务决策，不回显可信 request/runner 身份。
6. `P1-1b`：创建 `.agents/skills/trading-decision/SKILL.md` 和两个必要 references；不创建其他 skill 空目录或适配副本。
7. `P1-2`：复用现有纯函数和执行契约建立隔离目标组合编译器，证明不能调用正式 writer、ledger 或 registry。
8. `P1-3`：先完成两日 F/R/A fixture，证明首日合法分叉后第二日分别读取自身账户/state 生成 RAW；未通过前不接真实 AI。
9. `P1-4`：实现薄 host runner 和 Docker validator，从 research outbox 调用 `codex exec --output-schema --ephemeral`，只写不可信 inbox/receipt；完成至少 5 个结构化样本，覆盖成功、超时、partial、schema invalid、universe 和证据隔离。
10. `P1-5`：对一个真实交易日生成四席 A 目标组合和隔离 paper plan，不接 scheduler、不改 UI。
11. `P1-6`：输出 formal、RAW、AI、编译结果和未采纳原因的单页技术差异报告，明确不作为收益证据。

第一轮验收后再决定是否进入自动 shadow。不能先做完整平台、完整多模型、完整 UI 或历史大回测。

## 17. 最终建议

当前最优选择是“暂停无新证据的训练，切换到 AI 直接参与但严格隔离的组合决策挑战模式”。这既保留 `trad` 已经形成的数据、执行、账户和评估优势，也让 AI 真正承担传统脚本最难处理的多维情境判断，而不是只替脚本写解释或再加一层过滤器。

成功标准不是 AI 写出更像专家的分析，而是：同一事实、同一时点、同一初始账户和同一费用下，A 是否优于正式冠军 F；A-R 与 F-R 只解释增益来自哪里。失败时整条分支可以完整关闭；成功时按席位讨论替换被完整覆盖的旧业务 producer，确定性安全、执行、账务和评价链始终保留。首轮 A 读取 RAW，因此无论表现多好都不能据此退役 RL。

本方案可在当前对话内完成，不需要另写新的 `/goal` 提示词。后续若启动实施，应以 Phase 0 和“第一轮建议任务包”为唯一近期范围，禁止同时恢复 RL 长训、另建 selector/RAW/portfolio 三条 AI 流水线或复制 `trading_system` 的 skill 目录。
