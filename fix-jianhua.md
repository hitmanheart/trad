# QUANT / trad 业务简化与安全迁移最终方案

> 文件职责：本轮简化工作的唯一临时实施导航，不是长期契约。基准日：2026-08-13。
> 当前状态：用户已授权按本方案分阶段实施。A0、A1、B/C与三项已识别生成物清理已经完成阶段验收；A2代码边界已完成，但现行长期文档和关键代码注释仍有旧权重、旧全局offline-eval或“正式赚钱证据”口径，尚未完成契约收口。当前只允许完成A2文档/注释一致性、Docker全仓质量、scheduler实时状态、Web读板和本临时方案退出验收，不得继续扩大实施范围。

### 实施前硬门禁

固定顺序为：`只读调研 -> 完成方案 -> 用户评审 -> 用户明确授权具体实施范围 -> 分阶段实施`。当前已进入分阶段实施；每阶段仍须先核对当前worktree、业务语义、消费者闭包、测试结果和回滚方式。新增范围、改变资金/仓位业务语义或改模型产物时必须暂停并重新确认。

现有未提交候选改动必须先冻结。方案通过评审后，只审计本方案准备触及的文件及其直接消费者，不把全仓无关脏文件纳入本迁移；无关并行改动记录为排除项并保持不动。范围内文件逐项确认来源、业务语义、消费者闭包、测试结果和回滚方式；符合批准阶段的才纳入实施，不符合的另行提交处置建议，未经用户确认不回退也不继续扩散。

### 本轮评审意见核验结论

> 证据边界：截至 2026-08-13，本轮复核时 `fix-222.md` 已不存在，Git 索引和 Git 历史也无该文件。本节只能复核已经写入本方案的评审摘要，并用当前代码、契约、测试和消费者独立验证；无法从原文确认的措辞不作为实施依据。`fix-222.md` 当前已满足退出状态，无需再次执行删除。

已嵌入的评审摘要总体方向与当前审计相符，尤其正确识别了账户快照来源证明、多席持仓、正式成交读板、费用可复现、下载写入口、offline-eval消费者和成套退役闭包等问题；但摘要不是删除授权，也不能用静态引用或现有测试互相保活直接推出“可删”。最终处理如下：

| 评审主题 | 最终判断 | 方案处理 |
|---|---|---|
| A1拆为freshness、现金事件、UI、费用四个小批 | 采纳 | 保留A1a-A1d独立阶段、独立验证，禁止合成跨层补丁 |
| history snapshot也校验epoch/count/hash，并复用reducer口径 | 采纳 | 纳入A1a；health、UI不得复制排序或hash算法 |
| snapshot last/history写盘失败窗口与恢复 | 采纳 | 纳入故障注入、幂等恢复和双文件身份验收 |
| 每日正式成交只读当前epoch的official fill | 采纳 | 纳入A1c；paper不得成为正式成交或账户源 |
| 多席持仓不能取首席伪造owner | 采纳 | 读取顶层聚合，owner展示席位集合或拆行 |
| 现金事件append后必须物化snapshot | 采纳 | 只有snapshot成功才完成任务；重试同时验证event幂等和最终一致 |
| 历史现金补记只重建事件日 | 不按原方向扩展 | 当前无已证明的日常历史补记需求；UI只允许当前北京时间业务日，写前验证epoch和提款余额。历史纠错未来另立受控流程，避免引入多日快照前滚复杂度 |
| execution receipt可改成pending/error | 不采纳该表述 | ledger receipt保持append-only；pending/error只能属于scheduler task/request receipt |
| 执行时动态读取费用配置 | 采纳问题判断 | 计划内固化核心费用参数并fail-closed；A股完整费用模型另立契约决策 |
| UI下载旧链立即删除 | 纠正后采纳 | 当前未发现活动消费者，不新增迁移链；复核动态入口、导出、配置和仓外任务为0后，连同专属测试/白名单成套退役 |
| offline-eval last/history已无消费者 | 结论不完整 | 旧全局writer已退役；多项消费者已有迁移候选，但仍有legacy常量、开发脚本和现行契约残留。先分类验收，只修残留；隔离根中的同名资产保留 |
| serving_model_snapshots可按错误文案迁路径或删除 | 不采纳 | 路径和metadata key已进入恢复链；本轮不改路径、不删资产，文案问题不阻塞账户主线，移出实施范围 |
| UI账户重置只需验证服务层 | 补充纠正 | 必须覆盖按钮禁用、资金校验、无明文口令、scheduler request/receipt和归档恢复；epoch缺失不得回退10万元 |
| registry/facade整体是无用壳 | 证据不足 | 未证明同语义owner和消费者迁移前不删；该独立治理议题不纳入本轮实施 |
| B7是零消费者页面 | 纠正后采纳退出方向 | 它是活动但虚假的功能面，应退出导航、renderer、实现、测试和临时说明 |
| observe_trading_plan_risk可由其他脚本替代 | 不采纳 | 保留为隔离只读诊断，除非未来证明业务能力和输出完全等价 |
| 退役只删生产文件即可 | 不采纳 | 必须同时处理导出、配置、DI、测试、质量白名单、current文档和生成物producer |

该摘要仍不构成完整实施证明：它不能替代当前worktree审计、动态DI/配置、仓外任务、Docker运行验证、runtime/model恢复价值和每个删除对象的反向消费者闭包。本方案只吸收能够被当前证据支持的意见，不把评审结论升级为自动实施或删除许可。

## 1. 背景、目标与第一性原理判断

本方案按“业务目标、职责边界、数据口径、反例”四层判断：业务目标是让交易计划驱动的模拟成交能唯一、连续地派生资金、持仓和市值；职责边界是正式账户只由epoch、正式事件账本和统一reducer派生，paper/replay/research/RL只能使用隔离根；数据口径是`signals/targets`仅为候选意图，而`trading_plan_final.json::trading_plan.orders`是项目内正式模拟交易指令，必须在下一交易日数据就绪的正式主链节点自动撮合，成功fill连续写入当前epoch账本；反例至少覆盖epoch缺失、重置切断旧纪元、重复请求、超额提款、跨日现金事件、多席同股、研究路径同名、明确执行拒单和snapshot写盘中断。任何改动若不能在这四层同时成立，不进入实施。

真实目标不是“让文件更少”，而是用最少、清晰、可恢复的模块稳定完成：

`本地数据 -> 正式选股 -> trader/team与账户预算 -> 正式T+1计划 -> 正式模拟执行 -> account_events -> account_snapshot -> UI现金/持仓/市值/每日成交`

判断任何现有模块时依次回答：

1. 真实业务是否需要这项能力；
2. 现实现是否是最小合理设计；
3. 当前消费者是否必要，还是历史设计互相保活；
4. 能否迁到更简单的唯一 owner，再成套删除旧实现、旧契约和旧测试。

“当前被调用、被测试或写进契约”不等于永久保留；它只说明不能先删代码。需要保留的是业务能力，不一定是当前实现。

## 2. 不可破坏边界

- 正式账户唯一事实链：`account_epoch.json + account_events.jsonl -> account_snapshot_last.json`。
- `paper_trading_last.json` 是正式计划的执行监控/研究读板，不是正式现金、成交、持仓或恢复源。
- official current final 的`orders`是项目内正式模拟交易指令，不是等待券商确认的建议单；下一交易日数据就绪后必须由正式执行入口自动撮合。成功`fill`连续更新资金持仓，空计划、市场/风控拒单或重置边界也必须以`execution_receipt`明确闭合，禁止无状态地丢单。
- 回测、回放、研究、RL、compare、诊断只能只读正式事实或写隔离根，不能覆盖正式计划、账户、registry/current/serving/latest/history/manifest。
- scheduler 是正式写控制面；`scheduler_iofast`只执行scheduler创建的隔离重研究任务。
- 不新增第二个scheduler、账户reducer、交易事实源、selector或模型正式入口。
- 正式必需数据缺失必须fail-closed；可选能力失败必须显式unavailable，禁止用空结果、旧产物或fallback伪装成功。
- 账户、计划、模型、runtime清理分别审批；不得混成一次跨层重构。

## 3. 当前基线与覆盖状态

每个批次开始时必须重新读取当前HEAD、未提交worktree、compose挂载和活动任务；本文件中的文件数和引用只作2026-08-13基线，不可直接作为未来删除依据。当前worktree包含账户、研究/RL、配置、UI和质量治理等并行改动；本轮仅按A0冻结清单验收A1、A2、B/C和D，不把并行改动扩张解释为本迁移成果。

覆盖状态含义：已核对=主入口/关键消费者/契约已读；抽样核对=只支持方向判断；待补证据=禁止迁移或删除。

| 范围 | 状态 | 现状判断 |
|---|---|---|
| 根入口、Docker、bootstrap、config、scheduler | 已核对 | `app.py --web`和bootstrap seed仍在用；坏`--cli`分支另行退出；正式写只走scheduler |
| zservices、zcore、zinfra、share | 已核对 | 正式账户/执行/训练/契约保留能力；registry、event、validation等实现只能在能力簇证据闭包后简化 |
| zui、zapi | 已核对 | TradingPlan是正式读板；存在旧线程下载、重复状态层和假回测训练活动页 |
| strategies、backtest、indicators、news | 已核对 | canonical selector/backtest保留；legacy配置链和可选新闻需收敛/显式失败 |
| tools、tests、docs及根目录Markdown | 已核对 | 数量是易漂移盘点值，不写入长期判断；代码owner退役时必须同步专属工具、测试、current文档及根目录说明 |
| models、serving_model_snapshots | 抽样核对 | 路径和metadata key已进入训练恢复链，暂不改名、不清理 |
| runtime_data、reports、results | 抽样核对 | accounting/plan/selection保留；research按channel隔离；资产逐producer/manifest清理 |
| cache、data_cache、docker_data、logs | 抽样核对 | 派生资产，需核对挂载、WAL、下载历史和消费者 |
| backups、temp、test_models、hpo_results、Codex复现目录、异常名目录 | 待补证据 | 所有权/恢复价值不清，禁止删除 |

## 4. 当前架构判断与已确认问题

### 4.1 必要复杂度

账户append-only事件、幂等event ID、epoch/reset archive、T+1执行、canonical replay、RL reward/observation/action、训练血缘、registry/manifest和模型恢复闭包必须保留。简化只能减少重复owner和外围入口，不能削弱这些安全语义。

### 4.2 历史需求累计造成的过度设计

- 下载由scheduler request、Facade、WebService、UI business logic、Core多处编排；正式写owner不唯一。
- UI同时有scheduler request、thread dispatcher、replay Popen、research runner；部分职责重叠。
- `zcore/domain/session.py`与`zservices/session.py`内容相同。
- Data Integrity存在`share`契约、`zservices`适配器和`zinfra`实现的活动组合根；层数是否多余需按真实职责判断，不能先预设“合并”或“整栈删除”。
- legacy strategies被配置、导出、测试互相保活，但不是当前正式selector。
- registry/facade、visualization、events、UI status/cache含多层注册和测试保活；但registry两侧均有契约、facade、bootstrap或治理测试证据，当前不足以证明可合并或删除，本轮保持现状。
- stock-selection history存在双写/fallback读取风险。
- news异常返回`[]/{}`，可能把数据源失败解释为“无新闻/无风险”。
- `docs/architecture/PROJECT_CONTRACTS.md`对offline-eval last/history同时写“已退役”和“现行输入”，源码仍有calibration、posterior、promotion、weekly、cloud、训练工具消费者。
- `runtime_data/readme-runtime.md`仍把paper称为“正式纸面账户评估”并提独立席位账本，与当前统一snapshot口径漂移。

### 4.3 六分类结论

- 保留：正式账户ledger/reducer、scheduler正式入口、current formal计划、canonical selector/backtest/replay、RL/模型血缘与恢复能力。
- 合并：仅限已经证明同语义、同生命周期的重复owner，例如内容完全相同的重复session；Data Integrity在职责等价证据完成前不进入合并结论。
- 收敛：下载、registry/facade、visualization、UI状态层；保留真实能力但减少编排入口和层数。
- 隔离：研究回放、compare、诊断、`observe_trading_plan_risk`等只读工具；保留价值但禁止正式写盘。
- 退役候选：仅保留当前worktree真实存在候选闭包或仍有代码对象的独立小包；基线前已不存在的模块不重复列为待退役，B4/B10b等独立治理议题不并入本轮。
- C 调研结论（2026-08-13）：Git基线中的正式scheduler曾双写`runtime_data/stock_selection_history`和`cache/runtime_data/stock_selection_history`，LGBM也读取两处；当前worktree已有收敛到runtime SSOT的候选改动，但在方案获批和Docker验收前不得写成正式现状。Data Integrity仍是活动组合根，本方案不预设删除或合并方向。
- 暂不判断：历史模型/run、深层runtime、备份、临时复现目录以及研究价值未证明的legacy strategy；证据不足不动。

## 5. 正式账户与UI优先修复

### A1a：snapshot freshness与恢复

- 现状：正式events先原子追加，snapshot后materialize；失败时账本已前进、读板可能旧。snapshot last与history也是两次写盘，存在一新一旧窗口。
- 方案：复用AccountSnapshotService的事件筛选、排序和hash算法；比较当前epoch、截至目标业务日的有效事件前缀、`source_event_count/source_events_sha256`，不得在health/UI复制算法。
- `require_provenance=True`时，当前`account_epoch.json`必须存在，且`epoch_id/reset_at/initial_capital`有效；epoch缺失或非法不得跳过epoch比对。补“保留status=ok旧snapshot但删除/损坏epoch”的反例，UI汇总、持仓和正式执行均须fail-closed。
- 正式执行前校验plan date历史snapshot；不一致先用现有reducer重建并复核，失败则停止成交。
- 账本内`execution_receipt`保持append-only且不可改写；pending/error只写scheduler task/request receipt。
- 验收：同日last/history身份一致；旧epoch、未来事件不误判；故障注入后幂等重试可恢复且不重复fill/receipt。

### A1b：人工现金事件

- 真实业务是UI当天人工入金/出金，不是任意历史账本编辑。日常入口只接受当前北京时间业务日；拒绝未来日、旧日和早于当前`epoch.reset_at`的事件。历史纠错没有已证明需求，本轮不实现多日补记和快照前滚；未来确有审计需求时另立受控、可审核流程。
- 任何事件必须在append前用当前有效epoch和统一reducer做prospective校验：epoch缺失/非法、日期越界、非有限正金额、提款超过事件前可用现金均拒绝，账本不得留下“先写入、后发现无效”的永久事件。
- append成功后物化当日snapshot；只有snapshot成功才标记recorded。失败保持`pending_snapshot`，同request ID重试从已存在的同内容event继续物化，必须幂等且不得重复入账。

### A1c：UI持仓、账户连续性和每日成交

- 持仓只读snapshot顶层聚合`shares/sellable_shares/cost_price`；多席股票显示席位集合或拆行，不选`seat_holdings[0]`伪造单owner。
- 新增每日正式成交读板必须复用现有read model，只读当前epoch内`type=fill && source_scope=official_team_plan`事件，按execution date展示代码、方向、股数、价格、费用、席位和计划来源；不得读取paper。
- 现有按mtime/总资产判断“计划使用了新账户”的提示只能叫弱提示。正式执行已有写账前provenance校验；当前没有消费者证明需要为UI提示扩展计划schema，本轮不新增snapshot epoch/count/hash metadata。
- 删除或改写基于不存在paper evidence字段的账户异常文案，正式账户页面不得重新混入paper事实。
- UI正式账户重置必须fail-closed：`account_epoch`缺失或初始资金非法时禁用提交，不得静默回退10万元；初始资金必须为有限正数。目标测试覆盖确认词、scheduler ready、口令不进入payload、request/receipt、`archive_root`展示和归档失败恢复。
- 同步修正`docs/howto/trading_account_reset.md`：当前reset服务不归档/删除旧全局`trading_plan_offline_eval_last.json`，说明不得继续把它列为自动reset对象；以服务归档清单、测试和A2隔离边界为准。

### A1d：正式费用代理参数可复现性

- 计划生成已固化`plan_metadata.cost_model`；执行缺字段时动态读backtest配置会使同一计划不可复现。
- 正式执行要求model_id、commission、slippage存在且为有限非负值；缺失/非法fail-closed，不从研究或当前全局配置兜底。
- 上线前盘点所有尚待执行formal final；旧计划缺字段只能重新正式导出或经明确兼容审批，禁止事后补账。
- 本批只保证计划绑定的commission/slippage代理参数可复现，不宣称完整A股费用准确。印花税、过户费、最低佣金是否纳入正式模拟成交是独立契约决策和现金准确性残余，本批不顺手改变，避免回测、现金和RL口径漂移。

## 6. 上下游不变性与专项迁移

| 能力 | 必须保持 | 迁移验收 |
|---|---|---|
| 正式计划 | current formal final、T+1、四席预算和计划schema | 同输入计划/订单/hash等价；任何漂移停止 |
| 回测/回放 | RealDailyBacktestEngine、PIT/T+1、隔离账户根 | 正式路径不可写；同样本结果或可解释差异 |
| RL/模型 | reward/observation/action/label、registry/current/serving、manifest | 版本/产物/消费者/恢复演练均不变 |
| 数据下载 | scheduler唯一写；状态查询facade可保留 | download_status DB、raw coverage、WAL/history、global-versioned monthly和receipt一致 |
| stock-selection | runtime正式SSOT、四trader原子快照 | scheduler已停止双写selection cache，LGBM已停止回读副本；无fallback静默成功 |
| offline-eval | current resolver与显式隔离history根 | 旧全局writer/默认读取已退役；合法隔离同名资产保留 |
| serving snapshots | 当前路径和metadata key保持 | 本轮不改代码、路径、metadata、latest/history/manifest或恢复链 |

### A2实施边界：paper、offline-eval与研究资产

- A2a paper正式现金边界：只有精确命中official team plan root与正式trader口径的scheduler监控，才可显式读取正式`deposit/withdraw`；研究、compare、回放和临时plan root默认不得读取或写入正式accounting。路径判定使用规范化后的精确根比较，禁止字符串前缀或同名目录误判。
- A2a已覆盖：official lane读取并验证当前epoch；epoch缺失/非法时fail-closed。事件时间转为`Asia/Shanghai`后归属业务日，只纳入`reset_at`起当前epoch事件；不得用原始ISO时间的`.date()`跨时区归日，也不得混入旧epoch现金。研究通道默认空对象不改变。
- A2b offline-eval迁移收口：先建立逐消费者的`已迁移 / 仍残留 / 合法隔离同名资产`清单，只修残留，不重复改造已经显式隔离或已使用resolver的消费者。
- `offline-eval`：旧全局`runtime_data/trading_plan_offline_eval_last.json`与`runtime_data/trading_plan_offline_eval_history`的writer保持退役，禁止为兼容消费者恢复。工作区候选实现已把current正式/治理消费者迁到现有current evidence resolver，并让calibration、posterior、walk-forward及部分研究工具显式接收隔离history/evidence root；实施阶段必须逐消费者复核并补齐Docker验收，缺失配置须显式失败，不得默认回读旧全局根。
- 对跨边界的current evidence resolver，`evaluation_target_source`由调用方显式传入：当前冠军能力读板使用`policy_raw_seat_local`，正式组合执行效果与profit-path归因使用`formal_current`。工作区候选实现已覆盖cloud、review、weekly、briefing、promotion等调用方，但仍须按业务语义和目标测试逐项验收。底层 evaluator 的既有默认值是否保留由其兼容消费者决定，本批不做全局签名重构。
- calibration、position posterior、walk-forward、ExitPolicy、evaluation/context manifests及治理消费者已经使用显式隔离根或current evidence resolver；`promotion_evidence_service`旧全局常量和活动开发脚本残留已经收口。历史RFC/归档只需明确历史状态，不机械改写。
- `run_production_aligned_replay.py`公共CLI/request删除已失效的`write-last/no-write-history/cleanup-history`字段、参数和“覆盖全局last”文案；内部 evaluator 仍可固定传`write=False`作为防污染护栏，不属于公共双写能力。工作区已有候选修改，须以request拒绝旧字段、正式根不可写和隔离报告仍可生成为验收。
- 合法隔离资产：研究沙盒在自身`generated_plan_root`或compare专属输出根内产生的同名`trading_plan_offline_eval_last/history`继续保留；文件名相同不等于正式全局资产，清理时按绝对根、producer、channel和consumer判定。
- A2c RL旧history读板：只删除把旧全局20日offline-eval均值伪称为live表现的字段和读取；保留run内model20、paired/formal-current fair25、model gate及计划一致性。完成生产符号负向搜索和目标Docker测试，不改变训练、晋级或正式模型接线。
- A2b/A2c同步README、`PROJECT_CONTRACTS`、runtime/tools说明和直接测试。负向搜索必须证明旧全局路径只剩唯一retirement guard或明确历史说明；合法研究根内同名last/history按绝对root、channel、producer和consumer保留。
- serving snapshot路径、恢复文案和恢复演练不属于本轮账户简化的必要闭环，本轮保持现状。A2不修改RL reward/observation/action/label，不迁模型registry/current/serving，不改变canonical replay计算；若发现候选改动触及这些契约，立即停止并从本轮剥离。

### A2长期文档与代码注释收口清单

本清单只修正现行语义，不新增模块、脚本、字段、产物或门禁；`docs/archive/`、`docs/tech_debt/`及已明确标记历史/退役的RFC只保留历史证据，不机械改写。完成标准是以下现行文档和文件头与README、`PROJECT_CONTRACTS`及实际调用边界一致：

| 范围 | 当前误导 | 收口要求 |
|---|---|---|
| `docs/architecture/RL_TRAINING_GOVERNANCE.md` | 仍把production/research fair25d写成Team Gate生产权重来源，并保留等权fallback表述 | 明确生产四席使用固定`production_equal_seat_budget_v1`；fair25d只用于能力读板、兑现归因或晋级证据，不回写生产资金权重 |
| `docs/architecture/TRADING_PLAN_CONFIG_GOVERNANCE.md` | 把`offline_eval_min_*`、权重EMA/delta写成当前或未来正式SSOT候选 | 标为历史退役参数，不再作为正式配置迁移候选；禁止恢复旧全局writer或动态资金权重 |
| `docs/howto/rl_d2_action_tuning_stable_explorer.md`、`docs/howto/evaluation_entrypoints.md` | 使用“正式plan export -> offline_eval”“正式offline_eval”等泛称 | 统一为run-scoped paired policy RAW compare、current fair25d resolver和显式隔离根；明确旧全局last/history已退役 |
| `tools/run_production_aligned_replay.py`、`zservices/trading/trading_plan_offline_evaluation_service.py` | 文件头仍把旧全局last称为生产可见证据，或暗示evaluator默认刷新current | 明确公共replay不恢复或写入旧全局资产；evaluator是共享no-write计算，持久化只由显式隔离caller负责 |
| `zservices/preflight/weekly_governance_review_service.py`、`zservices/trading/offline_eval_history_source_policy.py` | 泛称`trading_plan_offline_eval_history`，容易误读为旧全局目录 | 明确仅处理调用方显式传入的隔离history及其来源资格 |
| `zservices/preflight/evaluation_asset_manifest_service.py`及相关preflight注释 | 把formal-current fair25d泛称为“正式赚钱证据/结论” | 区分policy RAW能力读板、formal-current正式链兑现归因、paired policy RAW晋级证据；三者不得互相替代 |
| `zservices/governance/evolution_monitor_service.py`、`zservices/jobs/data_update_scheduler/scheduler_d1d2_evidence_check.py` | 把paper反馈或监控产物称为SSOT | 改为paper feedback/monitoring evidence；明确不是正式账户或正式成交事实源 |

收口后执行两类负向验收：第一，现行文档和生产注释中不得再把fair25d作为正式四席资金权重来源，不得把paper称为账户SSOT；第二，旧全局`runtime_data/trading_plan_offline_eval_last.json/history`只允许出现在retirement guard或明确历史说明中，显式隔离根内同名资产不计为残留。纯文档/文件头修改至少执行Docker/app的ruff或相应文档契约测试；若修改可执行逻辑，则退出本收口范围并重新评审。

## 7. 按业务收益排序的实施批次与当前状态

每批遵循：当前worktree基线 -> 正式契约先行 -> 失败反例测试 -> 最小代码变化 -> Docker目标测试 -> 负向搜索 -> 回滚核验。验证结果直接更新本方案当前状态，不新增独立批次receipt或长期流程材料。A1a/A1b/A1c/A1d按职责边界分阶段验收；删除对象在消费者闭包完成后提交精确清单并取得授权，方案中列为候选不等于删除已获批。

状态口径：`候选改动已出现`只描述当前worktree事实，不代表用户批准、业务正确或批次验收。只有方案通过评审、用户明确授权按方案实施，并完成对应阶段的Docker验证、负向搜索、文档/测试同步和回滚记录后，才能标记`已验收`。

1. A0：已完成。冻结本轮范围并明确排除registry/Data Integrity、serving snapshot恢复链、RL训练主体、正式模型current/latest/history/manifest及`trade_gate_pre_execution` cache资产。
2. A1a：已完成。当前epoch缺失/非法时fail-closed，双文件中断恢复、event幂等、epoch/日期/provenance目标测试已在Docker/app通过。
3. A1b：已完成。当日现金事件在append前校验epoch、业务日、有限正金额和可用余额；snapshot失败保持`pending_snapshot`并支持同request幂等恢复。本轮不支持历史补记。
4. A1c：已完成。UI使用顶层聚合持仓和当前epoch official fills；重置入口对epoch/初始资金fail-closed，无10万元fallback，reset说明已同步。
5. A1d：已完成。正式执行只认计划绑定的model_id、commission和slippage，缺失或非法在追加fill/receipt前阻断；完整A股费用模型仍不在本批。
   - A1动态状态不固化在本临时方案：测试数量、实时余额、持仓和health结果必须在实施验收时重新读取并写入当次回复，不作为长期设计事实。
   - 非阻塞补测：通过完整执行入口覆盖“未来latest无匹配receipt则阻断”和“有匹配receipt则返回槽位已完成”；补测不得改变已确认业务语义。
6. A2：代码边界已完成、契约收口待完成。paper正式现金按当前epoch和北京时间归日；旧global offline-eval writer/default reader及RL伪live history读板已退役；合法隔离同名资产、run内model20、fair25和model gate保留。完成上节现行文档/注释清单及负向验收后，A2才能标记全部完成。
7. B：已完成。B6、B8a、B8b、B8c、B8d、B10a已按消费者闭包成套退役；B8d保留`StrategyConfig`、`config_dir`和`get_strategy_config()`；B4、B10b及其他对象未纳入。
8. C：已完成。stock-selection已收敛到`runtime_data/stock_selection_history`唯一SSOT；scheduler不再双写selection cache，LGBM不再回读副本。`trade_gate_pre_execution`的cache资产和Data Integrity未改。
9. D：已完成既定三项清理。`runtime_data/audit_random_usage_last.json`、`reports/config_content_analysis.json`和`zui/pages/backtest_training/__pycache__`均不存在且未被Git跟踪；未扩大到runtime/model/account/plan/latest/history/manifest。最终全仓测试后仅按实际消费者判断测试缓存，不为整洁而删除有效coverage资产。

## 8. 本轮退役与收口矩阵

只保留本轮真实对象。B1、B2、B3、B5、B7、B9对应源码在当前HEAD已不存在，不再作为待实施包；B7只剩可重建`__pycache__`，归入D清理。B4 registry与B10b治理工具尚无业务等价迁移结论，明确不在本轮；Data Integrity同样保持现状。这样避免为历史退役项重复制造审批和测试工作。

下表记录本轮已完成的退役包。每包均已核对删除对象、消费者闭包、文档测试同步和Docker目标结果；表外对象不在本轮范围。

| 退役包 | 保留的真实能力 | 条件删除对象 | 同批必须收口 | 前置与负向验收 |
|---|---|---|---|---|
| B6已完成：UI下载旧链 | scheduler request和状态查询 | download_entry、task_dispatcher | 专属测试、lazy export、mypy/quality段和旧下载说明 | 动态入口、配置和仓外任务为0；scheduler下载回归通过；未新增迁移层 |
| B8a已完成：strategies死配置链 | 正式selector/evaluator/RL、`StrategyConfig` | `strategies.yml`、`_merge_strategies_yaml`、`strategies.definitions`、StrategyConfigManager | 配置测试、专属测试、quality/mypy段和治理文档 | 无业务读取、动态配置和仓外消费者；仅保留退役说明 |
| B8b已完成：legacy trader | 正式selector/evaluator/RL | `moving_average_trader.py`、`hook_trader.py` | 专属测试和历史文档退役标记 | 无生产/研究消费者；旧符号为0；未改变质量清单数量 |
| B8c已完成：legacy optimizer | 正式RL evaluator | `evolutionary_optimizer.py`及两份专属测试 | 包导出、random usage特例、mypy共享段、历史文档退役标记 | 无生产/研究消费者；正式`rl_enhanced.evaluate_policy`保留；未改变质量清单数量 |
| B8d已完成：strategies目录overlay | typed `StrategyConfig.available/default`契约 | `_merge_strategy_directory`、`strategies.configs` overlay管理前缀、无用`load_json`回调及专属测试语义 | CONFIG_GOVERNANCE | `config/strategies/`不存在且无业务消费者；`StrategyConfig`、`config_dir`和`get_strategy_config`保留 |
| B10a已完成：旧测试工具 | pytest/ruff/import-linter及正式诊断 | baseline_check、run_catalog_tests、run_single_test | README/howto/CI/计划任务、mypy/quality引用 | 旧目录或硬编码测试失效且仓外消费者为0；目标质量入口通过 |

B/C阶段验收已在Docker/app完成：ruff、目标pytest、目标mypy、公开import smoke和Import Linter均通过。测试数量不写入长期契约；最终仍以本轮收口后的全仓验证为准。

不得误删：`zinfra/registry/service_registry.py`、`zservices/interfaces/i_unified_service_registry.py`、`zservices/services/unified_service_registry.py`、`zservices/facade/service_registry_facade.py`、`strategy_registry.py`、unified_queue_processor、canonical backtest/RL、paper报告、offline-eval资产、serving_model_snapshots、账户reset archive、仍有内部依赖的legacy strategy模块及任何未完成消费者迁移的对象。

## 9. 代码、测试、配置、文档和生成物清理纪律

第8节表格不是最终删除证明。每包验收必须核对动态配置、Docker启动、bootstrap、DI、测试、mypy/ruff、质量白名单、current文档和仓外任务；只输出一份本轮范围清单，不为每个小包新增长期材料。`observe_trading_plan_risk.py`保持独立只读诊断，不以其他脚本替代。

每个退役包必须反向列出并同批处理：生产代码、`__init__`导出、DI注册、配置键、UI/CLI/scheduler入口、专属测试、mypy/ruff/quality allowlist、current文档、生成物producer和临时说明。不能只删`.py`留下假入口。

删除后必须验证：旧module/path/symbol/config key/current文档引用为0；app/scheduler import smoke；受影响contract/unit/e2e；import-linter；正式路径不可写守卫。代码退役和runtime删除分批。

生成物按风险分级清理，不按目录名、mtime或“零静态引用”直接删除。正式账户、计划、模型、manifest/latest/history等事实或恢复资产，必须核对`producer + channel + consumer`并在删除前备份、记录hash和恢复方式；测试缓存、coverage、临时no-write输出等明确可重建资产，只需确认不被正式消费者使用并记录重建命令，不为它们新增备份或receipt。

已识别的三项陈旧可重建生成物已经收口：`runtime_data/audit_random_usage_last.json`、`reports/config_content_analysis.json`和`zui/pages/backtest_training/__pycache__`均不存在且未被Git跟踪。`.pytest_cache`只在最终测试后按需判断；仓库根`.coverage`不是当前正式CI的coverage SSOT，CI使用`reports/coverage/.coverage`，但仍只在确认无读板消费者后处理。已不存在的`reports/config_usage_analysis.json`和`runtime_data/legacy_keyword_scan_last.json`不再列为待办。日期化`reports/technical_debt/*.json`作为历史证据保留。生成物处理不与生产/runtime事实资产混批。

质量基线数量属于易漂移状态，不在本方案固化具体数字。任何生产文件退役必须同步显式清单、README、`docs/quality/quality_gates.md`和质量测试，并在实施时重新验证count、unique、missing paths；不在清单中的文件不得机械改变计数。

实施中产生的no-write清册、临时JSON、反向patch和Docker日志在闭环后删除。稳定owner、schema、路径和隔离红线同步到README、`docs/architecture/PROJECT_CONTRACTS.md`或对应howto；只有确有长期跟踪价值的未决项才进入既有技术债文档。本方案不复制到archive，所有批次闭环后安全删除或缩减。

## 10. 风险、停止条件与最终验收

- 任一阶段意外改变正式资金、成交、计划、训练目标、模型current、路径/schema，立即停止；先确认改动归属和可恢复证据，再对本阶段自有改动执行精确回滚。禁止用全文件反向补丁覆盖用户或并行修改。
- 任一消费者、动态入口、仓外任务或恢复用途不明，该对象降为暂不判断。
- 不允许用“测试通过”替代业务等价；必须用相同输入对照事实、路径、hash/manifest和UI读板。
- 正式验收只认Docker app；长研究任务只在scheduler_iofast并由scheduler创建。
- 全部完成标准：正式账户连续正确；UI现金/持仓/市值/每日成交一致；研究/回放/RL不能写正式根；每个退役包消费者清零且成套删除；长期文档无旧入口；runtime仅清理已备份或可重建资产；本临时方案完成退出。

## 11. 当前结论

- A0、A1、B/C与既定D清理已经按当前worktree、正式契约和上下游完成阶段实施；A2代码边界已完成，但长期文档/注释契约仍待收口。完成A2清单、最终全仓质量和实时运行验收后才能宣称全部闭环。
- 有消费者或契约引用不代表业务实现永久保留；正确路径是保留真实能力、迁必要消费者、删除多余实现及其互相保活材料。
- `fix-222.md`在本轮复核开始时已不存在，且从未被Git跟踪，故无法逐字复核；本版只采纳能够由当前代码、契约、测试和消费者独立证明的评审摘要。该文件已满足退出状态，当前不新增物理删除对象；第8节只保留本轮真实候选闭包和唯一未实施小包。
- 2026-08-12账户重置发生于14:35，12日晚20:14生成的正式计划晚于重置，属于新epoch有效指令；截至2026-08-13 13:42的no-write审计为`pending_market_data=1, blocked=0, mismatch=0`。该动态事实只用于本轮验收，不能写成长期契约；17:30正式调度后必须重新核对receipt、events、snapshot和UI。
- 下一步按顺序完成A2长期文档/注释收口及负向搜索、Docker全仓质量、账户健康、scheduler日志和Web实时读板验收；稳定信息确认进入README/PROJECT_CONTRACTS/howto后，本临时方案按退出条款删除或大幅缩减。
