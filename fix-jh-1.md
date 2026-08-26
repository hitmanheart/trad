# trad 引入 AI 研究审议分支的改进方案

> 文档状态：实施方案，不是已上线能力
>
> 编制时间：2026-08-26
>
> 适用项目：`G:\gp\trad`
>
> 参考项目：`G:\gp\trading_system`，只借鉴职责分工和闭环方法，不形成运行时依赖
>
> 当前授权边界：本文件只规划后续工作；不改变 selector、RL registry、Team Gate、PositionSizing、正式计划、订单、仓位、账户账本或任何正式 latest/history/manifest。

## 0. 结论小结

当前工作模式不应原样继续。过去约 35 天的问题不是工程投入不足，而是大量工作围绕相近行情反复训练、修门禁、补兼容、补读板，缺少一个能快速回答“这次改动是否让同一批交易决策更好”的单变量闭环。

推荐路线不是抛弃 `trad`，也不是把 `trading_system` 搬进来，而是：

1. 保持现行正式链不变，继续作为当前唯一正式冠军链。
2. 复用 `trad` 已有认知层、云 provider、结构化校验、历史留痕和评估能力，建立一条可关闭、可回放、失败不阻断主链的 `AI research advisory` 分支。
3. 长期 AI 分支明确包含三个可独立启停和评价的业务职责：selector 候选审议、RL RAW 操作审议、结合持仓/现金/组合风险的最终研究判断。AI 可以成为研究分支的最终业务裁决者，但不能成为订单和账户安全约束的执行者。
4. 第一阶段先做 RL RAW 审议，因为当前同窗证据把主要损失定位在 stable、trend、explorer 的动态兑现；这只是实施顺序，不是把长期目标缩成一个 RAW 过滤器。
5. selector、RAW、portfolio 三个 AI 假设必须分别做单变量验证。selector 研究只需共享底座技术稳定且出现候选质量损失证据，不以 RAW AI 先证明赚钱为前提。
6. 只有保留下来的单变量能力才进入组合验证；先做 selector/RAW 2x2，再在冻结的优胜上游上单独检验 portfolio overlay，避免直接扩成难以解释的 8 臂实验。
7. UI 始终只并列展示“现行正式操作建议”和一套“AI 最终研究建议”；右栏可以展开三层依据，但不能长成四五套建议。
8. 项目根目录新增独立 `ai_skills/` 作为 AI skill 唯一来源，禁止把 skill 文本继续散落在 Python、`config/prompts` 和不同 AI 适配目录中。
9. 在新分支证明价值前，暂停无独立新窗口支持的 RL 长训、补 seed 和邻近参数枚举；`opportunistic` 当前没有立即重训理由。

这不是再增加一个交易大脑。它是一名可审计的研究挑战者：输入只来自决策时可见事实，输出必须结构化，动作由确定性安全层编译，结果与 RAW 在同一窗口、同一账户、同一费用和同一执行规则下比较。

### 0.1 对用户原始意图的重新对照

| 原始意图 | 修订后的明确落点 |
| --- | --- |
| 不再只让 AI 开发传统脚本，而让 AI 直接参与业务 | AI 作为 research advisory 参与候选、RAW 动作和组合终判 |
| 选股后结合股性、走势、板块、大盘、资金、新闻和政策复核 | 独立 `selector-advisory` skill；只在原席位候选池内审议 |
| RL 输出后再次综合判断，不固定 H2/H3/H5 | 独立 `raw-advisory` skill；根据当时状态提出持有、增减、退出研究建议 |
| 再结合仓位、资金和组合风险给最终判断 | 独立 `portfolio-advisory` skill；输出 AI 最终研究目标，由确定性安全层编译 |
| 保留旧建议作对照 | UI 左栏正式、右栏 AI 最终研究建议；评价中保留逐层差异 |
| AI 有效后可删除不用的旧流程 | 可替代业务判断 producer 与不可替代安全/账户链分开治理 |
| 借鉴 `trading_system` 的早晚报、研究、记忆和闭环 | 转译成 point-in-time 事实包、版本化 skills、日后验和周/月 skill 复核，不直接读取另一项目 |
| AI 分支随时可撤 | 一个开关停止调用/写入/UI，正式链对 AI 零读取；消费者清零后删除专属 skill/adapter/产物 |

现稿首次版本对 RAW 审议写得最完整，但没有把 selector 和组合终判的长期位置写清，也把第一阶段动作面限制得过于单向。本次修订补齐这两点，保留“先做一个可验证闭环”的实施纪律。

### 0.2 第一轮收口提醒

第一轮可见交付前不再另起整体方案，除非发现 `DESIGN.md` 或正式契约冲突。新信息优先映射到本方案的具体任务并产生可验证状态变化，不继续扩写同义评审材料；这是一条执行提醒，不是高于项目契约或用户授权的新治理锁。

## 1. 为什么必须转向

### 1.1 过去 35 天的实际产出与业务证据不匹配

只读盘点显示：

| 观察 | 当前事实 | 含义 |
| --- | --- | --- |
| 工程活动 | 2026-07-16 至 2026-08-26 约 80 个提交，涉及约 776 个唯一文件 | 技术状态变化很多 |
| RL 运行资产 | `runtime_data/training_runs` 下约 284 个 `rl_*` 目录，283 个 manifest 标记 completed | “跑完”很多，但不是独立赚钱证据 |
| 严格 trend 对照 | 205 个 trajectory 最终只有 31 组严格同根 pair，覆盖 4 个高度重叠窗口、35 个交易日 | 大量计算反复消费少量行情 |
| 当前同窗 RAW | 计划轴 2026-07-21 至 2026-08-25；评价轴 2026-07-22 至 2026-08-25，四席各 25 个有效评价日 | 首次形成当前四席真正可比的共同窗口 |
| 当前业务结果 | stable、trend、explorer 为负；opportunistic 为正 | 不能再用局部训练指标代替交易兑现 |

这说明过去 35 天不是“毫无工作”，而是“状态变化很多、可独立验证的业务增益很少”。继续同样的长训和局部修补，只会增加产物、契约和维护面，不会自动增加独立市场证据。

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
- 云 provider 配置、自动调用、结构化结果校验、history 和 UI；
- `trading_plan_brief`、MarketEnv、市场广度、板块和评估事实；
- policy RAW fair25d、formal-current downstream 和研究回放。

但当前云评审只做事后根因归因，不输出逐席、逐票、可回放的研究建议。既有 scene catalog 已包含 `live_plan_case`，但尚无对应 scene latest/history，这正是最小扩展点。最新现场还暴露了明确问题：

- `cloud_review_payload_last.json` 约 1.70 MB，实际 user prompt 约 73,502 字符；
- 2026-08-25 调用因读取超时失败；
- payload 的 `window_end=2026-08-25`，但 `as_of_date=2026-07-24`；
- `review_case_pack_last.json` 约 938 KB，生成时间仍停在 2026-07-26，且顶层 `as_of_date` 为空；
- `review_memory / strategy_quality` 的 `as_of_date` 仍为 2026-07-24。

因此不能再平行新建一套 AI 平台。正确做法是先修正现有认知/云评审基础的日期、载荷和失败边界，再在同一个 `cloud_review` scene 框架内把 `live_plan_case` 扩展为 advisory 能力。

## 2. 第一性原理下的四层判断

### 2.1 业务目标

最终目标不是“让项目调用大模型”，而是提高四席交易决策的长期费后收益、控制回撤、保持风格差异，并能明确回答增益来自 selector、RL、AI 审议还是下游约束。

AI 只有在以下条件同时成立时才有业务价值：

- 使用决策时真实可见的信息，而不是后验新闻或未来价格；
- 能给出 RAW 之外的有效增量判断；
- 同窗、同账户、同费用和同执行规则下可复现；
- 失败时不伤害正式计划；
- 长期维护成本低于它带来的增益。

### 2.2 职责边界

| 层 | 继续负责什么 | AI 研究边界 |
| --- | --- | --- |
| selector | 生成四席候选和排序事实 | `selector-advisory` 只能在原候选池内审议；不改正式分数/registry |
| RL | 生成每席连续 `target_position` RAW 意图 | `raw-advisory` 审议动态入场、持有、增减和退出；不改 reward、observation、action、label、serving |
| AI portfolio advisory | 综合候选审议、RAW 审议、持仓、现金、席位预算、集中度和市场状态，形成研究分支最终业务目标 | 不直接写订单、正式仓位、正式计划、账本或模型指针 |
| 确定性安全层 | 现金、T+1、整手、停复牌、涨跌停、费用、风险边界、订单可执行性 | 不把安全职责交给自然语言模型 |
| Team Gate / PositionSizing / 下游 | 在现行正式链保持当前职责 | 研究期不得静默改变正式权重或资金分配；其启发式业务判断可在有前瞻证据后成为替代候选，确定性安全部分不可替代 |
| 评估层 | 对 RAW、AI 研究计划和 formal-current 做同口径后验 | 不把定性解释包装成收益证明 |

AI 可以成为研究分支中难以稳定编码的业务判断终点，但不能成为订单和账户安全执行终点。换句话说，AI 可以回答“在当前事实下最终想持有什么、持多少”，确定性安全层必须继续回答“依法、按账户约束实际能不能这样做”。

### 2.3 数据口径

四个 trader 必须共享：

- 同一个 `as_of_date` 和 `decision_cutoff`；
- 同一市场、板块、资金和外部事实快照；
- 同一 selector 身份、RL incumbent 身份和账户种子；
- 同一费用、滑点、T+1、整手和涨跌停规则；
- 同一评价日轴和成熟日定义。

席位差异只能来自席位自身候选、RAW 动作、持仓和风格契约，不能来自四套不同窗口或四份互不一致的市场材料。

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

这张表映射的是业务职责，不是文件迁移表。所有输入都必须在 `trad` 内重新生产、校验和留痕，不能把 `trading_system` 的文件、memory、个人规则或自动化变成运行时依赖。

### 3.4 结合后的原则

`trading_system` 只提供设计启发。`trad` 必须重新实现为原生、结构化、point-in-time、可回放、可关闭的研究分支。两个项目不共享正式产物、不互相写目录、不把对方的 Markdown 或 memory 当接口。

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

AI 研究挑战链 B
  同一时点 facts + 同一 selector/RL/account identities
    -> compact advisory fact pack
    -> 按阶段启用 selector / RAW / portfolio advisory skill
    -> structured advisory JSON + AI 最终研究目标
    -> deterministic safety compiler
    -> isolated continuous paper account
    -> same-window attribution and feedback

UI
  formal plan + AI research plan + differences + data/model lineage
```

硬边界：链 A 永远不读取链 B 的结果。链 B 可以读取链 A 已落盘的事实，但只能写入自己的隔离研究根。AI 超时、拒答、缺数据或 schema 失败时，链 A 仍正常完成。研究分支内，AI 可做业务终判；越过现金、T+1、整手、停牌、涨跌停、费用、账户和订单安全边界的建议，必须由确定性编译器拒绝或收窄。

### 4.2 不定义新的永久“研究基线模型”

项目只保留两个业务身份：

- 当前正式冠军：现行正式链；
- 当前研究挑战者：AI advisory 分支。

每次实验为可复现而冻结 selector、RL、账户和数据摘要，这叫“实验快照”，不是第三个长期模型身份。不得再创造类似“某日冻结 selector 研究基线”的长期入口。历史模型若无消费者，只保留复现实验所需的 hash、manifest 和最小归档证据。

### 4.3 一个 AI 能力底座，多个场景契约

不得为 selector 审议、RAW 审议、复盘和多 AI 审稿各建一套 provider、密钥、历史目录和调用器。

统一复用：

- provider profile 和环境变量密钥；
- 结构化请求/响应传输；
- JSON schema 校验；
- 输入指纹、调用回执、超时和降级；
- 模型/skill/场景版本留痕；
- `runtime_data/review/cloud_review_scene_last/<scene>.json` 和既有 scene history。

场景只通过明确的 `scene`、`review_mode` 和独立最小 schema 区分。`review_mode` 只允许 `selector_advisory`、`raw_advisory`、`portfolio_advisory` 三种业务职责，并按阶段启用；它们共用 provider、transport、history 和调用回执，但不共用一个越来越长的总 prompt。`raw_advisory_v1` 是 `live_plan_case` 的 scene-specific 输出契约，不是第二套 provider、history 或 AI 平台。旧 attribution-only schema 和超大通用 payload 在迁移期继续兼容；所有有效消费者迁移后停止生产旧 schema，不与新 schema 长期双轨运行。独立的 `governance_case` 若仍有明确根因归因消费者，可以继续作为同一框架内的另一个 scene，而不是被 advisory 强行替代。

## 5. AI 输入：紧凑、同窗、决策时可见

### 5.1 单一决策时钟

所有输入由一个不可分叉的决策时钟生成：

- `as_of_date`：计划依据的交易日；
- `decision_cutoff`：该计划允许看到信息的最晚时间；
- `execution_date`：预期 T+1 执行日；
- `market_data_cutoff`：行情和资金数据截止；
- `external_evidence_cutoff`：公告、新闻、政策发布时间截止。

如果任何必需资产的日期晚于 cutoff，拒绝构建 fact pack；如果资产过旧，标记 `partial` 或 `unavailable`，不得把“最新文件”静默当成“当时文件”。这从生产端消除日期错配，而不只是事后报警。

### 5.2 必需事实

第一阶段每个日期只打一个共享事实包，四席复用：

| 分组 | 最小内容 | 来源原则 |
| --- | --- | --- |
| 身份 | selector、四席 RL artifact、账户、费用/执行契约 digest | 读取当前正式 SSOT，先落 identity 再调用 AI |
| 市场 | 主要指数 OHLCV、MarketEnv 概率、breadth、波动和流动性 | 读取既有 point-in-time facts，不重算第二套市场状态 |
| 板块 | 板块涨跌、热度、广度、资金、拥挤/集中度的连续事实 | 不恢复已退役的硬状态码主链 |
| 个股 | 近期 OHLCV、收益/回撤、波动、换手、涨跌停、流动性、相对板块强弱 | 稳定数值特征，不让 AI 从长 K 线原文猜测 |
| 四席 | 候选、RAW target、当前持仓、动作变化、模型置信和席位风格约束 | 四席同窗，差异只来自席位事实 |
| 账户 | 现金、持仓、可卖数量、席位预算、预计费用 | 只供研究计划编译，AI 不负责账务计算 |
| 外部证据 | 公告、政策、新闻、资金事件的标题/摘要、来源、发布时间、抓取时间、证据级别 | 只允许决策时已发布且可追溯内容 |
| 经验提醒 | 当时已存在、来源明确的 `review_memory` 警告 | 必须按历史快照读取，禁止用今天的 memory 回填过去 |

### 5.3 外部新闻和政策的现实边界

- 日常前瞻 shadow 可以在决策时联网获取并立即冻结来源、发布时间和正文摘要。
- 历史回放不得用今天的搜索结果重建过去认知；缺少当日快照时，只能做“本地事实版”回放。
- 外部证据可以进入隔离 AI advisory 的 point-in-time 事实包，但不得回写正式 selector 分数/registry、RL observation/reward/action/label、Team Gate、订单或正式账户。
- 保持项目现有 no-event-message / Polymarket 边界，不恢复第二个正式事件信号消费者。
- 新闻缺失表示“未知”，不表示“没有风险”。

### 5.4 载荷瘦身

当前约 1.70 MB 的通用 payload 不适合作为逐日逐席建议输入。新载荷必须：

- 不复制完整上游 JSON，只保留决策所需字段和 source reference/hash；
- 只含四席 active candidates、现有持仓和必要市场上下文；
- 用结构化数值摘要代替长篇说明；
- 大文本外部证据只保存短摘要和引用，不把全文塞入 prompt；
- 在首批样本上证明信息保真，同时将 payload 和 prompt 体积至少降低 60%；
- 记录 token、延迟、超时和费用，后续以实测 p95 决定硬上限，不凭空扩窗口。

## 6. AI 输出：最小可执行契约

### 6.1 第一阶段动作面

第一阶段必须拆成两个目的不同的小步，避免把“技术上更安全”误判成“业务上更有效”。

**Phase 1A：技术验链。** 先在 5 至 10 个决策样本上验证 schema、证据引用、编译器拒绝和失败降级。为缩小工程风险，每个符号只允许：

- `accept_raw`：接受 RAW；
- `suppress_increase`：不增加，目标不高于当前持仓；
- `reduce_target`：将 RAW 正目标按预先登记的离散比例缩小；
- `exit_if_sellable`：在 T+1 和可卖约束下退出；
- `abstain`：证据不足，不作修订，研究路径沿用 RAW。

Phase 1A 的历史或固定样本只能证明链路闭合，不能用于判断 AI 是否赚钱，也不能据此决定继续或停止 AI 业务能力。

**Phase 1B：对称业务研究。** 技术验链稳定后，前瞻 shadow 必须允许 AI 同时表达减少错误暴露和保留有效机会，否则实验天然偏向降仓。研究动作增加：

- `maintain_winner`：在 RAW 要减仓时维持当前可持仓位；
- `defer_reduction`：推迟一次减仓，并给出下一次复核条件；
- `bounded_increase`：只对该席位 selector 原候选或已持仓股票，在预先登记的单票上限和席位预算内提出有上限增仓；
- 继续允许 Phase 1A 的接受、压低、减仓、退出和拒答。

对称不是要求 AI 频繁加仓，也不是允许自由选股。AI 始终不得引入 selector 池外股票、突破席位预算或绕过确定性安全约束；所有增加风险的建议只进入隔离研究账户。最佳持有期也不预设为 H2、H3 或 H5，而由决策时状态、后验表现和失效条件共同检验。

### 6.2 最小字段

| 层级 | 字段 | 用途 |
| --- | --- | --- |
| envelope | `schema_version / branch_version / scene / review_mode` | 作为 `cloud_review/live_plan_case` 内的场景契约 |
| 时间 | `as_of_date / decision_cutoff` | 防未来泄漏 |
| 身份 | `input_fingerprint / model_id / skill_name / skill_version / skill_bundle_fingerprint` | 可复现和归因 |
| 状态 | `status=ready|partial|unavailable` | 显式降级 |
| 席位 | `trader / symbol / raw_target_position` | 对齐原始建议 |
| 建议 | `advisory_action / advisory_target_or_cap` | 交给确定性编译器 |
| 证据 | `reason_codes / evidence_refs / counterevidence_refs` | 最多保留少量高价值原因和反例 |
| 失效 | `invalidation_conditions` | 说明何时不再成立 |
| 拒答 | `abstain_reason` | 缺数或冲突时不强猜 |

不新增“看起来完整”但没有消费者的字段。AI 自报 confidence 不作为概率或下单权重；UI 更应展示证据覆盖、冲突和缺口。

上表是 `raw_advisory_v1` 的第一阶段最小字段，不是三个 review mode 共用的万能 schema。selector 或 portfolio 到对应阶段时再定义各自最小字段，不能把 `raw_target_position` 硬套到其他职责，也不能提前为未来阶段扩字段。

### 6.3 确定性研究计划编译器

AI 只输出建议，不输出订单。编译器复用现有纯函数和执行契约，负责：

- 校验股票仍在该席位允许范围；
- 应用动作枚举和目标上限；
- 应用现金、席位预算、T+1、可卖数量、整手、涨跌停、停牌和费用；
- 生成隔离 `AI research paper plan`；
- 写明未采纳建议及原因；
- 绝不调用正式计划 writer、正式账户 ledger 或 registry writer。

自然语言不能绕过这些约束。

## 7. skill、记忆和多 AI 的使用方式

### 7.1 根目录 `ai_skills/` 是唯一项目级 skill 来源

项目新增的 AI 能力必须集中放在根目录独立资产区，不能散落到传统脚本、Python 常量、多个 prompt JSON 或不同 provider 适配目录：

```text
G:\gp\trad\ai_skills\
  README.md
  raw-advisory\
    SKILL.md
    references\
      evidence-policy.md
      output-contract.md
```

到对应阶段真正启动时，才允许新增：

```text
  selector-advisory\
    SKILL.md
  portfolio-advisory\
    SKILL.md
```

目录规则：

- `ai_skills/README.md` 只维护职责索引、加载方式、所有者和退役状态，不复制各 skill 正文；
- 一个业务职责一个 skill，不按 stable、trend、opportunistic、explorer 复制四份；席位差异通过同窗 style profile 输入；
- 不提前创建 selector、portfolio 或 `_shared` 空目录；只有两处以上出现稳定、真实重复时才提取 `_shared` reference；
- `ai_skills/` 只放 AI 推理流程、references、少量固定样例和必要的 skill 自测资料，不放 provider、fact builder、schema validator、研究计划编译器、scheduler、账户、评价或正式交易代码；
- 禁止在 `ai_skills/` 内形成第二套 Python 应用或第二套数据主链；确定性业务代码继续留在现有项目分层；
- `references/output-contract.md` 只解释输出语义，不能复制一份可漂移的可执行 schema；validator 和契约测试仍是机器校验唯一来源；
- `config/prompts` 只能保留 scene bootstrap、schema 绑定和加载入口，不再复制长篇 skill 正文；Python 中也不得再内嵌同义 prompt；
- 若未来需要让 Codex 自动发现这些 skill，只能从仓库 SSOT 安装或链接，不得维护第二份可漂移副本。

### 7.2 按业务职责拆 skill，按实施阶段创建

第一阶段只创建 `raw-advisory`，内容至少覆盖：

- 业务目标和禁止越权项；
- 证据优先级；
- 市场、板块、个股、资金、公告/新闻、RAW/持仓的检查顺序；
- 席位风格作为输入 profile，而不是四套重复 prompt；
- 必查反例和拒答条件；
- 严格输出契约；
- 不得输出未来数据、精确收益承诺或 selector 外股票。

selector、RAW 和 portfolio 是三个可独立验证的业务假设，长期不能塞进一个总 skill。只有相应阶段获准启动时才创建对应 skill，并复用同一个 provider/transport/history 底座。

每次结果必须记录 `skill_name`、显式版本、整个加载 bundle 的内容指纹，以及实际加载的 references。改 skill 或 reference 等同于改研究策略：只能从下一决策日生效，不能回写历史结果，也不能把不同 bundle 混在同一评价分段中。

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

| 现行正式操作建议 | AI 研究操作建议 |
| --- | --- |
| 当前唯一正式计划，可进入既有纸面账户 | 研究挑战者，不执行，不改正式账户 |
| 展示正式 action/target/order | 展示 AI 动作、编译后研究 target、差异原因 |
| 保持现有身份和证据 | 显示 `as_of`、模型、skill、事实覆盖和降级状态 |

下方只展示差异表：`trader / symbol / RAW / formal / AI advisory / paper-compiled / evidence / invalidation`。

显示规则：

- AI 不可用时，不复制正式建议伪装成 AI 成功，只显示 `unavailable`；
- 数据 partial 时明确缺哪类事实；
- AI 建议永远带“研究、不执行”的视觉状态；
- 不展示大段 prompt、长篇市场评论或两份同质早报；
- 不把 AI 自报 confidence 画成可交易概率；
- 页面只读 resolver 必须继续经 `zui.services.*` facade，不让 UI 重算业务结论。

## 9. 科学评价设计

### 9.1 固定比较对象

每个日期、每个 trader 至少保留：

1. `policy RAW current incumbent`：当前 RL 原始能力；
2. `AI-advised paper`：唯一实验变量是当期启用的 selector、RAW 或 portfolio 审议；
3. `formal-current downstream`：说明现有下游如何改变兑现，不作为 AI/RAW 模型胜负替代品；
4. 沪深 300/cash：只作市场环境参照，不是四席资金权重依据。

每个 review mode 都必须比较“进入该层的冻结输入”和“离开该层的研究输出”。不得用 portfolio 最终结果倒推 selector 有效，也不得用 selector 机会边界替代 RAW 或 portfolio 的真实账户表现。

### 9.2 同口径硬条件

- 四席同一窗口；
- baseline RAW 与 AI 计划同一 selector/RL/account digest；
- 同一费用、滑点、T+1、涨跌停和连续账户；
- AI 输入先于结果落盘；
- 评价只使用成熟交易日；
- prompt/skill/model 变更分段，不把不同版本混成一个样本；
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
- 四象限：AI 改对、AI 改错、AI 未改但 RAW 正确、AI 未改且 RAW 错误；
- 按市场状态、板块状态、动作类型和席位分层。

paired bootstrap / permutation 只作区间辅助，不升级成 25 日硬门，也不要求所有指标每次同时变好。

### 9.4 继续、停止和正式采用

技术通过条件：

- Phase 1A 首批至少 5 个样本的 schema、identity、cutoff 和编译器校验全部通过，才可生成首个 Phase 1B 对称研究日；进入 Phase 2 自动 shadow 前累计 10 次全部通过；
- future leakage 为 0；
- 正式计划成功率和时延不受影响；
- provider 失败不会写空或旧 AI 结果覆盖当天状态。

研究继续条件：

- 首个 20 个前瞻交易日形成完整同窗样本；
- 至少能定位 AI 在哪些动作/状态下改对或改错；
- 没有出现靠未来信息、错账户或不同窗口制造的假增益；
- 若完全无增量，停止扩 prompt、扩字段和扩模型，直接关闭该场景。

正式采用讨论条件：

- 至少 60 个前瞻交易日；
- 至少 3 个互不重叠的 20 日窗口和 2 类市场状态；
- 每席独立判断，不要求四席一起采用；
- 聚合费后增益为正，且至少 2/3 窗口同方向；
- MDD、尾损和换手未越过预先登记的容忍线；
- 成本、失败率和维护成本可接受；
- 必须再次由用户明确批准，才能讨论任何正式接线。

`opportunistic` 作为当前正向控制，AI 若持续伤害它，应保持 RAW/正式链，不因其他席位受益而强行统一采用。

## 10. 分阶段实施计划

### Phase 0：止损、修事实和收口旧云评审

目标：先建立可信输入和唯一 AI 底座，不训练、不改交易行为。

工作项，按顺序执行：

1. 冻结没有独立新窗口支持的 RL 长训、补 seed 和邻近参数枚举；记录当前四席正式身份作为对照快照。
2. 追根修复 `review_case_pack -> cloud payload` 的日期传播，使一个 `as_of_date/decision_cutoff` 从生产者贯穿到 provider 请求。
3. 将云输入从“大而全通用包”改为按 scene 的紧凑事实包；不再复制完整 938 KB case pack。
4. 编码新 advisory 前，先更新现有 `PROJECT_CONTRACTS.md` 和 `repo_entrypoints.md`，只签出 research-only 身份、生产者/消费者、禁止写回、`ai_skills/` SSOT、统一开关和回滚边界；不新建第二份契约文档。
5. 扩展既有结构化 AI transport/validator 的 scene schema，让旧 attribution 和新 `live_plan_case` advisory 在迁移期复用，不复制 provider/config/key/history 实现。
6. 只在 `runtime_data/test/*` 生成 4 席 no-write 样本，验证 cutoff、identity、payload 瘦身、schema 和 provider 超时。
7. 明确旧 attribution-only schema、超大 payload 和各 scene 的消费者迁移表；没有消费者证明前不删除。

验收：

- 不再出现 `as_of_date=2026-07-24` 配 `window_end=2026-08-25` 的组合；
- payload/prompt 至少瘦身 60%，关键事实逐项对照无丢失；
- 现有 provider transport 至少完成 1 次 no-write 连通性验证；新 `raw_advisory` schema 的 5/10 次验证归 Phase 1A，不在 Phase 0 重复；
- provider 失败不阻断现有认知资产和正式计划；
- 没有新模型、registry、正式 latest/history/manifest 写入。

停止条件：日期无法从上游唯一确定、外部事实无法证明发布时间、或不能说明谁生产谁消费时，不进入 Phase 1。

### Phase 1：RL RAW 后的 AI 审议 MVP

目标：在不改 selector、RL 和正式下游的前提下，产出第一份可执行但不执行的 AI 研究计划。

工作项：

1. 构建同日四席共享 fact pack，包含候选、持仓、RAW、市场、板块、个股、资金和可用外部事实。
2. 创建根目录 `ai_skills/README.md` 和 `ai_skills/raw-advisory/SKILL.md`，按需创建其 `references/`；此时不得创建 selector/portfolio 空目录。
3. 让既有 `cloud_review/live_plan_case` 加载 repo skill SSOT，并建立 `raw_advisory_v1` 最小输出 schema；旧 prompt 配置只保留薄入口，不复制 skill 正文。
4. Phase 1A 用一个主模型在 5 至 10 个固定决策样本上验证只减风险动作、结构化输出和拒绝路径；这些样本不计入业务效果。
5. Phase 1B 在技术稳定后切换为第 6.1 节的对称研究动作，对一个真实交易日生成建议。
6. 用确定性编译器生成隔离研究计划；禁止复写正式 `reports/trader_plans/*`。
7. 初始化与 RAW 对照同资金、同持仓、同费用的连续研究账户。
8. 生成第一份差异报告和四象限后验占位结构。

首个可见交付不应等待 20 天：工程开始后 1 至 3 个工作日内，必须给出一个真实日期、四席、同一事实包下的 RAW 与 AI 研究建议差异，以及所有 lineage。它只证明链路可用，不宣称赚钱。

验收：

- AI 只能修改该席位 selector 原候选或已持仓股票；
- Phase 1A 不能增加 RAW 风险；Phase 1B 的增仓不得越过预登记单票上限、席位预算或确定性安全约束；
- 所有动作由编译器接受或明确拒绝；
- 同一日期四席的市场/外部事实 fingerprint 相同；
- 关闭 AI 分支不会影响正式链，完整可拔除验收见第 13.4 节。

### Phase 2：自动 shadow、UI 并列和前瞻采样

目标：每日稳定产出，不需要人工拼接材料。

工作项：

1. 先复用现有 scheduler 的 cloud-review scene 触发机制，在正式计划成功落盘后触发 `live_plan_case`；失败不得回滚、覆盖或阻断已落盘正式计划。
2. 不预先新增第二个常驻调度器、隐藏 worker 或新 task 类型；只有实测证明 provider timeout 持续占用 scheduler 时，才把同一 scene 调用拆入现有 task queue 的独立 best-effort task。
3. AI response、receipt 和 lineage 继续写既有 `cloud_review_scene_last/live_plan_case.json` 与 scene history；编译后 paper plan、连续研究账户和 outcome 才写隔离 research 根，并引用 scene result fingerprint。
4. 交易计划页经现有 facade 并列显示两套建议和差异。
5. 收盘后在同一连续研究账户回填成交、费用和结果；不把结果直接写入 AI prompt 或长期 memory。
6. 用 Phase 1B 的对称动作运行至少 20 个前瞻交易日，期间只修数据/契约缺陷，不按盈亏临时改 prompt。

验收：

- 20 个交易日四席同窗覆盖；
- 正式计划产出和正式账户完全不受影响；
- timeout/partial/unavailable 均有明确回执；
- UI 不误标 AI 建议为正式；
- 可一键关闭 task 和 UI 区，不留下正式消费者。

### Phase 3：RAW advisory 归因与第一次去留决策

目标：回答 AI 是否真的改善 stable/trend/explorer 的动态兑现，同时没有通过普遍降仓伤害机会捕获。

工作项：

1. 使用现有 evaluation/replay 主链读取两套连续账户，禁止新算第二套收益口径。
2. 输出每席费后收益、MDD、尾损、换手、费用和可执行率。
3. 输出四象限案例和按动作/市场/板块分层的改对改错率。
4. 让 MoA-X 或异构 reviewer 只读检查最有争议的少量案例，不能改变已落盘建议。
5. 对每个席位独立作 `continue / narrow / stop` 决定。

停止规则：

- 无前瞻增量：关闭场景，不扩 prompt、不引入第二模型、不增加字段。
- 只在一个状态有效：收窄适用条件，继续 shadow，不推广全部市场。
- opportunistic 被明显伤害：该席保持 RAW，不强求四席统一。
- 数据链不可信：回到 Phase 0，不用模型输出解释数据错误。

### Phase 4：selector 席位内 AI 审议

前置条件：共享 AI 底座、日期/事实包、结构化输出和隔离评价链已技术稳定，且同窗诊断仍有明确证据表明 selector 是候选质量损失点。RAW advisory 可以是 `continue`、`narrow` 或 `stop`；selector 假设不以 RAW AI 先证明盈利为前提。

本阶段关闭 RAW advisory，只改变 selector 侧一个变量：

1. 新建 `ai_skills/selector-advisory/SKILL.md`，不得把 selector 职责塞入 `raw-advisory`。
2. AI 只能在每席原候选池内 `accept / veto / rerank`，不能引入池外股票。
3. 先用固定的 selector-only 机会评价检查候选质量，不混入 RL。
4. 再把 original 与 AI-revised candidates 分别送入同一个冻结 RL、同一账户和同一执行语义。
5. 四席必须使用同一日期和市场事实；席位各自评价，禁止不同窗口比较。
6. 旧 rank/slot-order 已被证伪的配方不得换名重跑；新实验必须说明 AI 使用了什么额外信息。

验收：AI 在 selector-only 和冻结 RL 两层至少能说明增益或损失来自哪里。若只有后验故事、没有同窗差异，关闭该场景。

### Phase 5：2x2 组合验证

只有 selector advisory 和 RAW advisory 分别有独立增益，才运行：

| selector AI | RAW AI | 用途 |
| --- | --- | --- |
| off | off | 当前 RAW 对照 |
| on | off | selector 增量 |
| off | on | RAW 审议增量 |
| on | on | 交互和组合增量 |

该设计可以识别两层是否互补、重复或相互伤害。不得只展示组合最好的一条路径而隐藏其余三臂。

### Phase 6：portfolio 最终研究判断

前置条件：selector/RAW 单变量和 2x2 已完成，或至少已经为每席选定一条可解释的冻结上游路径；`off/off` 也可以是最优上游。只有同窗证据显示持仓、现金、集中度或启发式分配仍是独立损失点时才启动本阶段。

工作项：

1. 新建 `ai_skills/portfolio-advisory/SKILL.md`，不得把组合职责塞回 `raw-advisory`。
2. 输入冻结的每席上游建议、各自研究账户持仓/现金、席位预算、集中度、市场状态和确定性风险摘要。
3. 输出一套 AI 最终研究目标，再由确定性安全层编译；UI 右栏仍只显示这一套 AI 最终建议，并可展开 selector/RAW/portfolio 三层依据。
4. 第一轮保持四席既有资金预算，不同时试验跨席资金重分配；若未来要改变四席预算，必须作为新的单变量假设另行设计。
5. 对比“冻结上游、不加 portfolio”与“同一上游、加 portfolio”，单独归因组合终判的增益和伤害。

验收：portfolio advisory 不能用下游安全拒绝制造假收益，也不能把四席不同风格压成同一持仓；若没有独立增量，关闭本 skill，不影响 selector/RAW 已有结论。

### Phase 7：正式采用或退役

可能结果只有三类：

1. `stop`：AI 无稳定增量，关闭 task/UI，保留最小实验 manifest 和结论。
2. `research_only`：局部有效但证据不足，继续隔离 paper，不触碰正式链。
3. `formal_candidate`：达到至少 60 个前瞻日和跨窗口标准，再提出单独发布方案；仍需用户明确批准。

本方案本身不授权第三类接线。

## 11. 旧能力的迁移和退役

### 11.1 现在保留

| 能力 | 决定 | 原因 |
| --- | --- | --- |
| 当前正式 selector | 保留 | AI 仍需要候选池和席位风格输入 |
| 当前四席 RL incumbent | 冻结为当前冠军/对照，不立即删除 | Phase 1 直接审议其 RAW，且 opportunistic 当前为正 |
| Team Gate / PositionSizing / 执行 / 账户 | 作为当前正式链保留 | 研究期不能移除；其中启发式业务判断与确定性安全职责必须拆开评价，不能把整层永久绑定 |
| fair25d / replay / evaluation | 保留并复用 | 是同口径评价主链 |
| review case / memory / quality | 修正时效后保留 | 是项目已有可审计认知主链 |
| provider 配置和结构化传输 | 复用 | 避免第二套 AI 基础设施 |

### 11.2 迁移后退役候选

| 候选 | 退役条件 | 回滚/保留方式 |
| --- | --- | --- |
| 旧 attribution-only 输出 schema | 各有效 scene 已迁移到 scene-specific schema、所有消费者迁移、连续 20 日稳定、旧 schema 引用清零 | 保留只读历史和 schema 迁移说明；保留同一 `cloud_review` 基础设施 |
| 1.70 MB 通用 payload | 所有有效场景使用紧凑 pack，关键事实对照通过 | 保留一份样例和 schema 迁移说明，不再生产通用大包 |
| provider inline/plain key 兼容 | active profile 全部改用 `api_key_env`，连接/自动调用/UI 均验证，日志无明文 | 删除兼容读取，不新增内外两套同义字段 |
| 无消费者的旧冻结 selector 模型 | registry/current、文档、测试、回放、研究引用清零，复现实验已有 hash/manifest | 移出当前入口；必要时只留归档 manifest，不保留“研究基线”身份 |
| 已关闭实验的大体量中间产物 | 结论、identity、关键指标和复现信息已归档，消费者为零 | 按单独清理清单安全删除，不影响当前运行 |

### 11.3 AI 有效后的职责退役边界

| 类别 | 能否替代 | 条件 |
| --- | --- | --- |
| Team Gate 中的业务判断、启发式权重 | 可以成为退役候选 | AI portfolio 在冻结上游和同一安全层下有独立前瞻增益，消费者完成迁移 |
| PositionSizing 中的策略性/主观分配 | 可以成为退役候选 | 与现金、整手、费用等确定性计算拆开，替代部分有同窗证据和回滚方案 |
| 其他被 AI 研究能力完整覆盖的业务 producer | 可以成为退役候选 | 输入、输出、消费者和评价职责均一一闭合，不保留同义双 producer |
| selector 候选生成 | 不能因 rerank 有效直接删除 | AI 仍依赖候选池；只有更简单的新候选 producer 独立胜出才可讨论 |
| 四席 RL | 不能因 RAW 后审议有效直接删除 | AI 仍依赖 RAW；只有直接 AI policy 独立胜出才可逐席讨论，不能四席一起删除 |
| 现金、T+1、整手、停复牌、涨跌停、费用、账户连续性 | 永久保留确定性实现 | 这是交易安全事实，不是模型业务判断 |
| 订单、账本和审计链 | 永久保留 | AI 不得成为事实记录或安全执行者 |
| 正式同口径评价 | 永久保留 | 不能用 AI 定性复盘替代 |

研究阶段 UI 可以长期保留一套正式建议和一套 AI 研究建议作对照；一旦某个 AI producer 正式采用，同一职责只能保留一个正式计划 producer。被替代旧 producer 应在回滚观察期后退役，不能把“两套正式大脑”包装成兼容性长期维护。

所有删除继续遵守：先查 Git 追踪、生产者、消费者、文档、测试和回滚；本文件不是删除授权清单。

## 12. 代码与产物边界建议

以下是实施时的候选落点，编码前仍需按 `AGENTS.md` 做反脑裂检索，不因本文件而强制新建：

| 职责 | 优先复用/调整 | 禁止 |
| --- | --- | --- |
| AI skill SSOT | 根目录 `ai_skills/<business-role>/SKILL.md` 及按需 references；按职责、按阶段创建 | 把 skill 散落进 Python、传统脚本目录或多份 prompt JSON；按四席复制 |
| fact pack | 复用 `zservices/preflight/cloud_review_payload_service.py` 的读取和来源摘要能力，必要时抽出小而明确的 advisory builder | 继续向现有 1.7 MB 通用函数堆场景分支 |
| provider | 复用 `zservices/review/cloud_review_provider_config_service.py` 和 auto service 的 transport/timeout/receipt | 新建第二份 provider/key/config |
| schema/validator | 扩展 `cloud_review_reasoning_service.py` 的 scene-specific 最小 schema | 新建第二份 materializer，或让 UI/prompt 自己校验 |
| research compiler | 复用现有交易计划纯函数和执行契约，在 review/research 边界生成隔离计划 | 调用正式 writer 或账本 writer |
| scheduler | 先复用 `DataUpdateScheduler` 既有 cloud-review scene 触发和 receipt；只有实测 timeout 阻塞时，才将同一 scene 拆入现有 task queue | inline 阻塞正式 plan export，或无证据新增 task 类型/常驻消费者 |
| UI | 复用 `zui.services.*` facade 和 trading plan read model | 页面直接 import `zservices.*` 或重算建议 |
| evaluation | 复用 policy RAW fair25d/offline eval/replay | 新建 AI 专属收益算法 |

AI response 和 delivery receipt 继续使用既有入口：

```text
runtime_data/review/cloud_review_scene_last/live_plan_case.json
runtime_data/review/cloud_review_scene_history/live_plan_case/*.json
```

只有编译后的计划、连续研究账户和后验结果集中到一个可整体删除的 research 根，例如：

```text
runtime_data/research/ai_advisory/
  manifest.json
  YYYY-MM-DD/
    paper_plan.json
    outcome.json
```

research manifest 必须引用对应 `live_plan_case` 的 input/result fingerprint，不复制 response 正文。该路径只是方案建议，正式实施前必须先核对 `repo_entrypoints`、生成物生命周期和现有 research root，避免同义目录。不得写入正式 `reports/trader_plans/*`、`runtime_data/accounting/*` 或模型 registry。

## 13. 影响面和不受影响范围

### 13.1 直接影响

- 认知层日期和 payload 生产；
- 云 provider 的共享 transport/validator；
- `live_plan_case` scene-specific advisory 产物；
- 根目录 `ai_skills/` 的职责索引、按阶段启用的 skill 和 references；
- scheduler 既有 scene 触发，或有实测必要时才拆出的 best-effort 研究任务；
- trading plan UI 只读并列展示；
- 研究 paper account 和评价读板；
- 相关 README、PROJECT_CONTRACTS、evaluation entrypoints 和测试。

### 13.2 明确不受影响

- 正式 selector 分数、registry 和 history；
- 四席 RL reward、observation、action、label、incumbent 和 serving；
- Team Gate 正式等权口径；
- PositionSizing、订单构建、T+1 和正式账户账本；
- 正式 request 的 scheduler 消费者；
- `trading_system` 文件和自动化；
- no-event-message / Polymarket 边界。

### 13.3 需要先修契约再编码的内容

当前 `PROJECT_CONTRACTS.md` 将云端能力定义为只读归因，且自动结果只能写现有 `cloud_review_*` 路径。新增隔离 paper advisory 虽不触碰正式计划，仍属于契约扩展。实施时必须先更新：

- advisory 的 research-only 身份和路径；
- 生产者、消费者和禁止写回范围；
- scene schema、identity、cutoff 和降级；
- `ai_skills/` 的唯一来源、运行时加载、版本/bundle fingerprint 和退役规则；
- scheduler scene 触发（以及实测必要时才拆出的 task）与正式计划的非阻断关系；
- UI 的正式/研究双栏语义；
- 旧 attribution-only schema/超大 payload 的迁移和退役条件。

不需要修改 `DESIGN.md`。当前 `AGENTS.md` 已明确要求复用优先、数据先行、反臃肿、单变量验证和反停滞；此次停滞是执行没有遵守这些原则，不是规则缺失，因此也不建议修改 `AGENTS.md`。

### 13.4 回滚和验证

完整可拔除不是“删掉一个 research 目录”，而是关闭后没有任何业务行为残留。实施时必须满足：

- 只有一个统一 feature switch；关闭后同时停止 AI scene 调用、新结果写入和 UI 研究栏，不依赖多处人工关开关；
- 正式链对 AI advisory 专属模块、skill 和 research 产物保持零 import、零读取；
- 维护一张最小所属清单，列清 AI 专属 skill、scene adapter、UI 区、research 产物和消费者；共享 provider/transport/history 基础设施不冒充专属资产；
- 关闭前后，正式计划、正式账户、registry、正式 scheduler request 和其测试行为不变；
- 最终清理只删除已清零消费者的专属 skill、scene adapter、UI 区和 research 产物；共享 provider、history 框架以及其他有效 scene 不删除。

回滚顺序必须保持简单：

1. 关闭统一 advisory feature switch，不再触发 scene；若曾因实测阻塞拆出 task，同一开关也必须关闭它；
2. UI 隐藏研究栏，正式栏继续读取原 resolver；
3. 保留已落盘研究样本供复盘，不再触发新的 `live_plan_case`；
4. 如确认不再研究，按消费者清零后的所属清单删除专属能力和隔离产物；
5. provider 和旧 attribution schema 在迁移验收前保持可回退，迁移完成后不长期保留双 schema producer。

实施验证统一在 Docker 内执行：

- `app`：Ruff、focused pytest、schema/validator、fact pack、compiler、UI read model 和正式 writer 禁止调用测试；
- `scheduler`：只验证正式 request 消费和 advisory best-effort task 不阻断主链；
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
| AI 幻觉 | 编造新闻、原因或目标 | evidence refs 必填，缺证 abstain，确定性编译 |
| 两套正式事实 | UI/消费者误用研究建议 | 隔离根、research 标识、正式链不读、facade 明确区分 |
| prompt 膨胀 | 超时、费用和维护上升 | 紧凑 fact pack、字段消费者约束、scene schema |
| 多模型同质 | 成本翻倍但无增益 | 单主模型，争议样本才异构审稿 |
| AI 破坏席位风格 | 四席再次同质化 | 同一职责共享一个 skill + 四席 style profile，逐席评估和采用 |
| 只会降仓 | 牛市长期跑输 | Phase 1B 对称动作、opportunistic 正向控制、分市场状态看机会成本 |
| 后验改 prompt | 过拟合近期结果 | 版本分段，前瞻期内不按盈亏临时修改 |
| 旧链永久兼容 | 维护面继续扩大 | 每个兼容项都写消费者和退役日期/条件 |
| AI 成功后过早上线 | 资金风险和因果不清 | 至少 60 前瞻日、三窗口、逐席发布、再次人工批准 |

## 15. 新人执行顺序

新人不得从“写一个 AI 选股脚本”开始。固定顺序如下：

1. 阅读 `DESIGN.md`、`AGENTS.md`、README 快速入口、`PROJECT_CONTRACTS.md`、`evaluation_entrypoints.md`、RL 主线文档。
2. 核验当前四席 selector/RL/account/cost identity 和最新同窗 RAW fair25d。
3. 复核 `review_case_pack / review_memory / strategy_quality / cloud_review` 的日期、来源和消费者。
4. 列出旧 cloud review producer、transport、validator、history、UI 和 scheduler 调用链。
5. 先修单一决策时钟和紧凑 pack；只写 `runtime_data/test/*`。
6. 用一个真实日期生成四席 no-write fact pack，人工核对所有数据是否在 cutoff 前可见。
7. 创建 `ai_skills/README.md` 与 `ai_skills/raw-advisory/SKILL.md`，按需增加 references；不创建 selector/portfolio 空目录。
8. 建 `raw_advisory_v1` 最小 schema，并从 repo skill SSOT 加载；用固定 fixture 验证结构化输出和 bundle fingerprint。
9. 建隔离研究计划编译器；证明无法调用正式 writer/ledger/registry。
10. 用 Phase 1A 只减风险动作完成 5 至 10 个技术样本，再用 Phase 1B 对称动作生成一个真实日 RAW vs AI 差异；此时只宣称“链路可用”。
11. 再接既有 scheduler scene 触发和 UI，只读并列展示；没有实测阻塞前不新建 task 类型。
12. 连续收集 20 个前瞻日，不按盈亏临时改 prompt。
13. 做每席四象限和同口径收益/回撤/换手/机会捕获归因，作第一次 continue/narrow/stop。
14. 共享底座技术稳定且存在候选质量损失证据后，独立启动 selector advisory；不要求 RAW AI 先盈利，不得同时开启两个实验变量。
15. 两个单变量都有效后才做 2x2；冻结每席优胜上游后，再按独立假设评估 portfolio advisory。
16. 达到 60 个前瞻日后才提出正式候选方案；每完成一次迁移，立即关闭对应旧 producer/入口，不长期维护两套同义能力。

每个阶段结束都必须产生状态变化：可运行的 pack、结构化 response、隔离 paper plan、前瞻 outcome、去留决定或旧入口关闭。若一轮工作只增加说明、字段、门禁或文档而没有这些变化，应停止并回到最小闭环。

## 16. 第一轮建议任务包

为避免方案再次停在文档，下一轮只做以下任务，不开长训：

1. `P0-1`：修复认知/云评审 `as_of_date` 与 window 的生产端一致性。
2. `P0-2`：从最新正式计划和现有 facts 生成一个四席 compact fact pack，目标至少缩小 60%。
3. `P1-1`：创建 `ai_skills/README.md`、`ai_skills/raw-advisory/SKILL.md` 和实际需要的 references；不创建其他 skill 空目录。
4. `P1-2`：让 `cloud_review/live_plan_case` 从 repo skill SSOT 加载，并用 fixture 验证 `raw_advisory_v1` 最小输出 schema、版本和 bundle fingerprint。
5. `P1-3`：复用现有 provider 做 test-root 结构化调用，验证成功、超时、partial、schema invalid 四条路径。
6. `P1-4`：复用现有纯函数和执行契约建立隔离研究计划编译器，证明不能调用正式 writer、ledger 或 registry。
7. `P1A-1`：用 5 至 10 个固定决策样本验证只减风险动作和编译拒绝；明确不作为收益证据。
8. `P1B-1`：启用对称研究动作，对一个真实交易日生成四席 AI 建议和隔离 paper plan，不接 scheduler、不改 UI。
9. `P1B-2`：输出 RAW、AI 建议、编译结果和未采纳原因的单页差异报告。

第一轮验收后再决定是否进入自动 shadow。不能先做完整平台、完整多模型、完整 UI 或历史大回测。

## 17. 最终建议

当前最优选择是“暂停训练优先，切换到 AI 直接参与但严格隔离的研究审议模式”。这既保留 `trad` 已经形成的数据、执行、账户和评估优势，也把 AI 放到传统脚本最难处理的多维情境判断中。

成功标准不是 AI 写出更像专家的分析，而是：同一事实、同一时点、同一账户、同一费用下，AI 研究计划能否同时减少错误动作、保留有效机会，并且能说明什么时候不该使用。失败时整条分支可以完整关闭，正式链不受影响；成功后再逐席、逐职责讨论替换旧业务能力，确定性安全链始终保留。

本方案可在当前对话内完成，不需要另写新的 `/goal` 提示词。后续若启动实施，应以本文件 Phase 0 和“第一轮建议任务包”为唯一近期范围，禁止同时恢复 RL 长训或并行开发 selector AI。
