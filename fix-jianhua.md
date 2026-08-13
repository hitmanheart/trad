# QUANT / trad 业务简化与安全迁移最终方案

> 文件职责：本轮简化工作的唯一临时实施导航，不是长期契约。基准日：2026-08-13。
> 当前状态：方案评审修订阶段，尚未通过用户评审。工作区已存在与A1、A2及部分B批次相符的候选代码修改和物理删除，但这些变化不属于本方案的已验收状态，也不得据此继续实施。当前可新批准物理删除对象为0。

### 实施前硬门禁

固定顺序为：`只读调研 -> 完成方案 -> 用户评审 -> 用户明确批准具体批次 -> 实施`。方案未通过评审前，不得继续A1a或任何代码、契约、配置、测试、runtime和删除操作；评审意见必须先回写本方案并重新验证。方案整体获批也不等于授权所有高风险批次：资金、仓位、正式主链、模型产物和物理删除仍按批次提交精确影响面与回滚方案，取得明确批准后执行。

现有未提交候选改动必须先冻结。方案通过评审后，第一步不是直接续写代码，而是逐文件确认这些改动的来源、业务语义、消费者闭包、测试结果和回滚方式；符合批准批次的才纳入实施，不符合的另行提交处置建议，未经用户确认不回退也不继续扩散。

### 本轮评审意见核验结论

评审意见总体方向准确，尤其正确识别了账户快照来源证明、多席持仓、正式成交读板、费用可复现、下载写入口、offline-eval消费者和成套退役闭包等问题；但评审材料不是删除授权，也不能用静态引用或现有测试互相保活直接推出“可删”。最终处理如下：

| 评审主题 | 最终判断 | 方案处理 |
|---|---|---|
| A1拆为freshness、现金事件、UI、费用四个小批 | 采纳 | 保留A1a-A1d独立审批、独立验证，禁止合成跨层补丁 |
| history snapshot也校验epoch/count/hash，并复用reducer口径 | 采纳 | 纳入A1a；health、UI不得复制排序或hash算法 |
| snapshot last/history写盘失败窗口与恢复 | 采纳 | 纳入故障注入、幂等恢复和双文件身份验收 |
| 每日正式成交只读当前epoch的official fill | 采纳 | 纳入A1c；paper不得成为正式成交或账户源 |
| 多席持仓不能取首席伪造owner | 采纳 | 读取顶层聚合，owner展示席位集合或拆行 |
| 现金事件append后必须物化snapshot | 采纳 | 只有snapshot成功才完成任务；重试同时验证event幂等和最终一致 |
| execution receipt可改成pending/error | 不采纳该表述 | ledger receipt保持append-only；pending/error只能属于scheduler task/request receipt |
| 执行时动态读取费用配置 | 采纳问题判断 | 计划内固化核心费用参数并fail-closed；A股完整费用模型另立契约决策 |
| UI下载旧链立即删除 | 部分采纳 | 先迁全部活动入口到scheduler并验收DB/WAL/history/receipt，再删除旧链 |
| offline-eval last/history已无消费者 | 不采纳 | 当前仍有训练和治理消费者；先定唯一resolver并逐项迁移，未闭包不删 |
| serving_model_snapshots可按错误文案迁路径或删除 | 不采纳 | 路径和metadata key已进入恢复链；只先修文案并做恢复演练 |
| registry/facade整体是无用壳 | 证据不足 | B4降为独立DI/治理专项，未证明同语义owner前不删任一侧 |
| B7是零消费者页面 | 纠正后采纳退出方向 | 它是活动但虚假的功能面，应退出导航、renderer、实现、测试和临时说明 |
| observe_trading_plan_risk可由其他脚本替代 | 不采纳 | 保留为隔离只读诊断，除非未来证明业务能力和输出完全等价 |
| 退役只删生产文件即可 | 不采纳 | 必须同时处理导出、配置、DI、测试、质量白名单、current文档和生成物producer |

评审仍不构成完整实施证明：它没有替代当前worktree审计、动态DI/配置、仓外任务、Docker运行验证、runtime/model恢复价值和每个删除对象的反向消费者闭包。本方案据此吸收可验证意见，但不把评审结论升级为自动实施或删除许可。

## 1. 背景、目标与第一性原理判断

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
- 正式成交仅来自 official current final 计划产生的 `fill`；`execution_receipt`只证明执行槽完成，不改变资金持仓。
- 回测、回放、研究、RL、compare、诊断只能只读正式事实或写隔离根，不能覆盖正式计划、账户、registry/current/serving/latest/history/manifest。
- scheduler 是正式写控制面；`scheduler_iofast`只执行scheduler创建的隔离重研究任务。
- 不新增第二个scheduler、账户reducer、交易事实源、selector或模型正式入口。
- 正式必需数据缺失必须fail-closed；可选能力失败必须显式unavailable，禁止用空结果、旧产物或fallback伪装成功。
- 账户、计划、模型、runtime清理分别审批；不得混成一次跨层重构。

## 3. 当前基线与覆盖状态

每个批次开始时必须重新读取当前HEAD、未提交worktree、compose挂载和活动任务；本文件中的文件数和引用只作2026-08-13基线，不可直接作为未来删除依据。当前worktree已有账户reset归档校验、并发阻断、研究回放epoch/seats、正式`fill + execution_receipt`等并行改动，实施前先整合审计，禁止重复修复或覆盖。

覆盖状态含义：已核对=主入口/关键消费者/契约已读；抽样核对=只支持方向判断；待补证据=禁止迁移或删除。

| 范围 | 状态 | 现状判断 |
|---|---|---|
| 根入口、Docker、bootstrap、config、scheduler | 已核对 | `app.py --web`和bootstrap seed仍在用；坏`--cli`分支另行退出；正式写只走scheduler |
| zservices、zcore、zinfra、share | 已核对 | 正式账户/执行/训练/契约保留能力；registry、event、validation等实现只能在能力簇证据闭包后简化 |
| zui、zapi | 已核对 | TradingPlan是正式读板；存在旧线程下载、重复状态层和假回测训练活动页 |
| strategies、backtest、indicators、news | 已核对 | canonical selector/backtest保留；legacy配置链和可选新闻需收敛/显式失败 |
| tools、tests、docs及根目录Markdown | 已核对 | 工具184、测试975、docs内109；另有docs外说明，必须随owner收口 |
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
- Data Integrity存在share/zinfra双接口、双类型和adapter叠层。
- legacy strategies被配置、导出、测试互相保活，但不是当前正式selector。
- registry/facade、visualization、events、UI status/cache含多层注册和测试保活；但registry两侧均有契约、facade、bootstrap或治理测试证据，B4暂不判定删除方向，必须独立完成DI/治理专项。
- stock-selection history存在双写/fallback读取风险。
- news异常返回`[]/{}`，可能把数据源失败解释为“无新闻/无风险”。
- `docs/architecture/PROJECT_CONTRACTS.md`对offline-eval last/history同时写“已退役”和“现行输入”，源码仍有calibration、posterior、promotion、weekly、cloud、训练工具消费者。
- `runtime_data/readme-runtime.md`仍把paper称为“正式纸面账户评估”并提独立席位账本，与当前统一snapshot口径漂移。

### 4.3 六分类结论

- 保留：正式账户ledger/reducer、scheduler正式入口、current formal计划、canonical selector/backtest/replay、RL/模型血缘与恢复能力。
- 合并：重复session、Data Integrity双契约等同语义owner；迁完消费者只留一个实现。
- 收敛：下载、registry/facade、visualization、UI状态层；保留真实能力但减少编排入口和层数。
- 隔离：研究回放、compare、诊断、`observe_trading_plan_risk`等只读工具；保留价值但禁止正式写盘。
- 退役候选：第8节B1-B3、B5-B10条件删除包；B4暂不进入退役批准，完成独立DI/治理专项和消费者闭包后再决定是否合并、保留或删除。
- 暂不判断：历史模型/run、深层runtime、备份、临时复现目录以及研究价值未证明的legacy strategy；证据不足不动。

## 5. 正式账户与UI优先修复

### A1a：snapshot freshness与恢复

- 现状：正式events先原子追加，snapshot后materialize；失败时账本已前进、读板可能旧。snapshot last与history也是两次写盘，存在一新一旧窗口。
- 方案：复用AccountSnapshotService的事件筛选、排序和hash算法；比较当前epoch、截至目标业务日的有效事件前缀、`source_event_count/source_events_sha256`，不得在health/UI复制算法。
- 正式执行前校验plan date历史snapshot；不一致先用现有reducer重建并复核，失败则停止成交。
- 账本内`execution_receipt`保持append-only且不可改写；pending/error只写scheduler task/request receipt。
- 验收：同日last/history身份一致；旧epoch、未来事件不误判；故障注入后幂等重试可恢复且不重复fill/receipt。

### A1b：人工现金事件

- 当前scheduler只append deposit/withdraw便返回recorded。
- 按event_time的北京时间业务日立即materialize history与eligible latest；snapshot失败时任务不得completed/recorded。
- 同request ID重试保持event幂等并最终刷新；捕获snapshot层RuntimeError但不得吞掉。

### A1c：UI持仓、账户连续性和每日成交

- 持仓只读snapshot顶层聚合`shares/sellable_shares/cost_price`；多席股票显示席位集合或拆行，不选`seat_holdings[0]`伪造单owner。
- 新增每日正式成交读板必须复用现有read model，只读当前epoch内`type=fill && source_scope=official_team_plan`事件，按execution date展示代码、方向、股数、价格、费用、席位和计划来源；不得读取paper。
- 现有按mtime/总资产判断“计划使用了新账户”的提示只能叫弱提示；如需强证明，应契约先行，让计划metadata携带snapshot epoch/count/hash再比对。
- 删除或改写基于不存在paper evidence字段的账户异常文案，正式账户页面不得重新混入paper事实。

### A1d：正式费用可复现性

- 计划生成已固化`plan_metadata.cost_model`；执行缺字段时动态读backtest配置会使同一计划不可复现。
- 正式执行要求model_id、commission、slippage存在且为有限非负值；缺失/非法fail-closed，不从研究或当前全局配置兜底。
- 上线前盘点所有尚待执行formal final；旧计划缺字段只能重新正式导出或经明确兼容审批，禁止事后补账。
- 印花税、过户费、最低佣金是否纳入正式模拟成交是独立契约决策，本批不顺手改变，避免回测、现金和RL口径漂移。

## 6. 上下游不变性与专项迁移

| 能力 | 必须保持 | 迁移验收 |
|---|---|---|
| 正式计划 | current formal final、T+1、四席预算和计划schema | 同输入计划/订单/hash等价；任何漂移停止 |
| 回测/回放 | RealDailyBacktestEngine、PIT/T+1、隔离账户根 | 正式路径不可写；同样本结果或可解释差异 |
| RL/模型 | reward/observation/action/label、registry/current/serving、manifest | 版本/产物/消费者/恢复演练均不变 |
| 数据下载 | scheduler唯一写；状态查询facade可保留 | download_status DB、raw coverage、WAL/history、global-versioned monthly和receipt一致 |
| stock-selection | runtime正式SSOT、四trader原子快照 | 双写消费者迁完才删旧根；无fallback静默成功 |
| offline-eval | 先确定唯一resolver和证据根 | calibration/posterior/promotion/weekly/cloud/训练工具逐项迁完，旧路径引用为0后才清理 |
| serving snapshots | 当前路径和metadata key保持 | 先修错误“Git恢复”文案并做备份恢复演练；改路径另立模型高风险批次 |

## 7. 按业务收益排序的实施批次

每批遵循：当前worktree基线 -> 正式契约先行 -> 失败反例测试 -> 最小代码变化 -> Docker目标测试 -> 负向搜索 -> 独立审批删除 -> receipt。A1a/A1b/A1c/A1d必须分开，不合成跨层补丁。

1. A1a：账户freshness、历史snapshot和恢复。已完成：正式执行和health复用reducer provenance校验；历史快照陈旧时仅重建派生读板后复核，失败在写账前阻断。
2. A1b：现金事件即时snapshot。已完成：现金事件仅在同业务日snapshot物化成功后标记recorded，失败保留账本事实并以pending_snapshot重试。
3. A1c：UI多席持仓与每日正式成交。已完成：持仓读取snapshot顶层聚合并展示多席集合；当日成交只读当前epoch正式fill，不读取paper。
4. A1d：正式费用fail-closed。已完成：正式执行只认计划内固化的model_id/commission/slippage，缺失或非法在写账前阻断；未改变A股费用模型范围。
5. A2：offline-eval契约脑裂、runtime账户文档、paper边界和serving恢复文案；只修清楚边界，不先搬路径。
6. B：按下列“退役包”逐包迁移和删除；每包单独审批。
7. C：Data Integrity唯一owner、下载编排、stock-selection双写、legacy strategies等能力收敛；一次只迁一个owner。
8. D：仅在代码消费者清零后单独清理runtime/model/report/cache资产及临时方案。

## 8. 实施后成套退役矩阵

> 评审修订：B4 registry 不再作为已确定的“壳”删除包。`zservices` 的接口/实现/facade 与 `zinfra` 的治理/诊断注册表均有当前契约或测试消费者，必须先做独立 DI/治理专项，确认是否同语义 owner、是否同属 DI 容器，再决定保留、合并或删除。未闭包前不得删除任一侧。

以下是“达到前置条件后整包删除”，不是当前删除授权。

| 退役包 | 保留的真实能力 | 条件删除对象 | 同批必须收口 | 前置与负向验收 |
|---|---|---|---|---|
| B1坏CLI | `app.py --web`、Dockerfile明确的Web启动命令、health | `app.py`内`start_cli_mode`、`--cli`分支及其参数/示例 | CLI说明 | `quant_cli/session_manager/start_cli_mode/--cli`零运行引用；Web smoke通过；不得把Dockerfile误列为裸镜像CMD |
| B2重复session | `zcore/domain/session.py`、TradingContext | `zservices/session.py` | 迁相关type-boundary测试/import | 旧module引用0；核心测试通过 |
| B3本地event孤岛 | unified queue/event正式能力 | cache_event_manager、data_update_notifier、event_publisher、fingerprint_manager | events导出、专属测试、quality allowlist及断言 | 先证明确无业务事件消费者；旧符号0 |
| B4 registry边界专项（暂不删除） | zservices正式接口/实现/facade与zinfra治理/诊断注册表均先保留 | 暂无获准删除对象 | DI_GOVERNANCE、PROJECT_CONTRACTS、bootstrap、治理/诊断测试与动态入口证据 | 证明两侧是否同语义owner；逐消费者迁移后再单独审批；未闭包前不得删除任一侧 |
| B5 UI小孤岛 | 当前页面和scheduler状态读板 | component_registry、page_registry、enhanced_status_cache_manager、optimized_status_service、ui_cache_manager逐小包 | 各自专属测试、DI/status断言、导出 | 每小包活动导航/动态import为0后单独删 |
| B6 UI下载旧链 | scheduler request和状态查询 | download_entry、task_dispatcher | 专属测试、lazy export、旧下载文档 | 所有活动下载迁scheduler；DB/WAL/history/receipt验收通过 |
| B7活动但虚假的回测训练页 | canonical backtest、RL和scheduler训练 | page_factory导航/元数据、`render_backtest_training`、`zui/pages/backtest_training/`六个py | 页面治理测试；目录内IO_ALIGNMENT_MATRIX、REFACTORING_SUMMARY、SUPPLEMENTARY_QUALITY_CHECK、TEST_RESULTS | 页面当前在UI导航可达，但`_start_backtest/_start_training`仅提示成功且不调用真实API；迁移/退出后导航与旧模块0 |
| B8 legacy strategies | 正式selector/evaluator/RL | `strategies.yml`旧实例、`_merge_strategies_yaml`、StrategyConfigManager及经核实旧strategy实现 | 包导出、专属测试、mypy段、文档 | 逐对象确认无研究价值；配置/module/class引用0 |
| B9 aicommit旧客户端 | aicommit CLI/generator/analyzer/executor | lightweight_gpt_client.py | 仅其专属说明/测试 | 仓内外consumer 0；aicommit集成测试通过 |
| B10旧工具 | 有独立价值的诊断工具 | baseline_check、check_type_authority、no_strategies_zservices_imports_gate、scan_broken_init_imports、scan_suspect_tests、run_catalog_tests、run_single_test逐个闭包 | README/howto/CI/计划任务、`mypy.ini`对应段落和quality引用 | 不统一假设ruff/pytest可替代；observe_trading_plan_risk改为隔离保留 |

不得误删：`zinfra/registry/service_registry.py`、`zservices/interfaces/i_unified_service_registry.py`、`zservices/services/unified_service_registry.py`、`zservices/facade/service_registry_facade.py`、unified_queue_processor、canonical backtest/RL、paper报告、offline-eval资产、serving_model_snapshots、账户reset archive及任何未完成消费者迁移的对象。

## 9. 代码、测试、配置、文档和生成物清理纪律

评审收紧项：第8节表格是退役候选登记，不是已经闭合的删除证据。每批开始必须生成逐对象消费者闭包，包含动态配置、Docker启动、bootstrap、DI、测试、mypy/ruff、质量白名单、文档和仓外任务；候选登记不能替代证据。B1仅指 `app.py` 中已证伪的坏 CLI 分支，Dockerfile 的实际 Web 启动命令保留并纳入 smoke 验收。B7是当前导航可达但仅弹成功提示、未调用真实回测/RL API的活动误导页面，不得表述为零消费者孤岛。B10收口必须同步 `mypy.ini` 对应段落；`observe_trading_plan_risk.py` 保持独立只读诊断，不以其他脚本替代。

每个退役包必须反向列出并同批处理：生产代码、`__init__`导出、DI注册、配置键、UI/CLI/scheduler入口、专属测试、mypy/ruff/quality allowlist、current文档、生成物producer和临时说明。不能只删`.py`留下假入口。

删除后必须验证：旧module/path/symbol/config key/current文档引用为0；app/scheduler import smoke；受影响contract/unit/e2e；import-linter；正式路径不可写守卫。代码退役和runtime删除分批。

生成物只能按`producer + manifest/channel + consumer + 可重建/备份`清理，不按目录名、mtime或“零静态引用”清理。删除前记录绝对路径、size/hash、备份位置、恢复命令和receipt。

实施中产生的no-write清册、临时JSON、反向patch、Docker日志和无长期消费者的批次receipt在闭环后删除。稳定owner、schema、路径和隔离红线同步到README、`docs/architecture/PROJECT_CONTRACTS.md`或对应howto；未决项只进`docs/tech_debt_governance.md`。本方案不复制到archive，所有批次闭环后安全删除或缩减。

## 10. 风险、停止条件与最终验收

- 任一批次改变正式资金、成交、计划、训练目标、模型current、路径/schema而未经独立契约批准，立即停止并反向patch。
- 任一消费者、动态入口、仓外任务或恢复用途不明，该对象降为暂不判断。
- 不允许用“测试通过”替代业务等价；必须用相同输入对照事实、路径、hash/manifest和UI读板。
- 正式验收只认Docker app；长研究任务只在scheduler_iofast并由scheduler创建。
- 全部完成标准：正式账户连续正确；UI现金/持仓/市值/每日成交一致；研究/回放/RL不能写正式根；每个退役包消费者清零且成套删除；长期文档无旧入口；runtime仅清理已备份或可重建资产；本临时方案完成退出。

## 11. 当前结论

- 方案方向可以融入现有项目，但旧版不能原样实施；本版已按当前worktree、正式契约和上下游重新排序。
- 有消费者或契约引用不代表业务实现永久保留；正确路径是保留真实能力、迁必要消费者、删除多余实现及其互相保活材料。
- 当前没有对象达到立即安全删除标准；第8节是实施完成后的条件删除矩阵。
- 下一步是提交本方案供用户评审；只有评审通过并明确批准A1a后，才实施A1a，且不同时修改现金、UI、费用、回放、RL或删除文件。
