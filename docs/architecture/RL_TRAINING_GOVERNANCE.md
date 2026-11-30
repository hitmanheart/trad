# 文件路径：docs/architecture/RL_TRAINING_GOVERNANCE.md
# 文件名：RL_TRAINING_GOVERNANCE.md
# 文件职责：统一收口 RL 训练参数治理、训练加速、手工正式训练兼容外壳、shadow reset、指标扩展、角色契约与归因治理，作为 RL 训练治理的唯一母文档。

# RL 训练治理

> **当前晋级口径（2026-11-03）**：首次正式晋级允许使用带运行前冻结 freshness facts 的最新 `recent_fair25d` paired policy RAW。必须绑定同一冻结 incumbent、selector、账户 seed、费用/滑点、执行语义、PIT、模型身份和双 seed；窗口最多滞后 3 个交易日、候选规则预注册为单候选。显式 recent lane 可与训练数据相交，必须保留 `research_current_overlap` 标签；它表示近期适应性，不是独立 OOS。训练窗口预检仍按 cutoff；recent freshness 预检对同一候选 universe 验证最新共同数据日及完整 25 日窗口。recent 预检不可用时不阻断 research 训练，但不得晋级。未声明为 recent lane 的相交窗口仍只能诊断。训练后 `post_training_oos` 只用于晋级后的监测和回退，不再作为首次晋级路径。双 seed 降低随机初始化导致的偶然胜出，不能证明未来收益，不能消除同窗过拟合或重复试选偏差。

> **执行覆盖**：本文较早要求 recent F25D 严格晚于训练 cutoff 的段落为历史口径；当前首次晋级只接受满足上述条件的 `recent_fair25d`。`post_training_oos` 保留为晋级后监测/回退证据；未声明为 recent lane 的 `overlap_diagnostic` 和缺 freshness facts 的报告不得晋级。

## 当前资格决策表（唯一口径）

下表只是把现有 producer、resolver 和 registry gate 的判断集中呈现，不新增字段、门禁或证据链。调用方仍必须使用既有实现，不能按表自行重算。

| 证据范围 | 可回答的问题 | 必须具备的事实 | 对晋级的作用 | 不得替代 |
| --- | --- | --- | --- | --- |
| F/A 正式执行 | 正式账户实际执行、成交与下游兑现 | exact-date 账户/计划/订单/成交、费用和执行身份对齐 | 只作正式执行与 F/A 归因；不单独决定 RL 模型晋级 | 不替代 challenger 的 paired policy RAW |
| `formal_current` | 当前正式 selector / incumbent 的下游兑现与归因 | canonical resolver、完整身份、正式来源、窗口有效 | 只作当前基线和 F/R/A 归因 | 不替代 challenger 的 paired RAW |
| `recent_fair25d` | 最新窗口的候选与 incumbent 能力比较 | 运行前冻结 freshness facts；成熟日滞后不超过 3 个交易日；单候选预注册；同 selector、账户、费用/滑点、执行语义、PIT、模型身份；双 seed | 合格时可作为首次正式晋级依据 | 不称为独立未来 OOS；不绕过双 seed |
| `overlap_diagnostic` | 相交窗口的诊断信息 | 明确标记相交和来源身份 | 只读诊断，不启动 seed2，不写 registry | 不替代 `recent_fair25d` 或 `post_training_oos` |
| `post_training_oos` | 晋级后的持续监测与回退 | 晋级后冻结身份、独立后续窗口和完整回执 | 只用于监测、退化发现和回退 | 不作为首次正式晋级前置条件 |
| 历史 V1 | 重现对应历史执行、比较，或恢复当前 research A epoch 的历史祖先 | 原 producer scope 可确认，且原始身份、日期和摘要通过对应 reader 校验 | 可供账户连续恢复和对应历史日期审计/比较只读使用；不作为当前模型能力、当前有效资格或新晋级证据 | 不转换为 V2，不回填 current/latest，不成为新的 execution writer |
| 更早的无身份回执 | 仅确认既有账本事件是否存在 | 只有 epoch、计划、执行日和事件计数等账本事实；缺少 execution identity 或冻结行情时，只能由账户 reducer 读取 | 只保留账户事实和历史审计；不能用于冻结行情恢复、F/A exact-date 比较或 RL 晋级 | 不归入 V1，不补身份，不补造行情，不转换为 V2 |

资格判定的最短顺序是：先确认候选 scope，再核对窗口新鲜度与预注册事实，再核对 paired identity，最后读取既有双 seed / registry gate。任何一项缺失返回既有 `unavailable` 或阻断原因，不用另一个 scope 的结果补齐。

## 长期收敛与退役边界

本节是对现有 producer、reader、resolver 和 retention 入口的收敛要求，不新增一条交易链、证据链、schema 或清理脚本：

1. **V2 只写**：新的正式、研究和恢复执行回执/执行输入身份统一写 `named_seat_execution_input_sha256_v2`，同时记录完整冻结行情摘要与订单标的投影摘要。新的执行身份 writer 不得再产生 V1；V1 只能被既有历史适配器读取。V2 是执行身份校验的基础，不单独代表 F/A 可比或 RL 晋级合格；仍须通过对应的业务 resolver、窗口、paired compare 和双 seed 条件。
2. **V1 单入口只读**：历史适配器必须显式区分 V1 full 与 V1 order-projection，分别校验原始身份和可重算摘要；更早的无身份回执不属于 V1，只能保留账户 reducer 所需的事件事实。不得无上下文转换成 V2、回写历史文件、覆盖 current/latest，或把 V1/无身份回执冒充当前有效资格/新晋级证据。身份解释复用 `interpret_execution_input_identity`，而 F/A、fair25d 等证据仍由各自 canonical resolver 校验业务范围；不得把它们合并成一个承担所有职责的 resolver，也不得新建平行 resolver。
3. **当前证据与历史祖先分层**：当前模型能力、晋级和新 execution identity 只由 V2 及其 current resolver/正式 registry/serving 引用闭包决定。旧 V1、被替代的候选和可重建 replay 属于 historical audit；其中，当前 research A epoch 的账户 reducer/shadow resume 可以只读读取同一账本中的 V1 历史祖先，以保持连续账户和幂等恢复，但不得把 V1 解释为当前模型、计划、订单或晋级证据，也不得把它写成新的 current identity。
4. **退役条件**：只有在代码、任务、UI、报告、测试和 `G:\gp\trading_system` 外部引用均完成消费者闭包，且适用于该类回执的归档方式已验证可恢复后，才允许退役 V1 生成物或兼容代码。不得按任意固定天数删除；模型资产 retention index 不适用于 execution receipt。若当前没有适用的归档/清理入口，则先保持历史只读并标记未退役，不为此新增通用清理系统。退役前须完成一次恢复读取和身份校验。
5. **晋级规则不重复**：F/R/A、recent F25D、双 seed 和 post-training OOS 继续只认本文件的资格决策表；清理旧产物不能改变资格标准，研究产物也不能自动写入正式 registry/latest、账户或订单。

### 当前实现收口（2026-11-09）

三项长期收敛已经落到现有主链：

1. **资格事实只生产一次**：单次 replay 只生产 `replay_window_coverage_facts`（覆盖、selector 时间和 incumbent 对齐等原始事实），不再写入会与晋级混名的 `fairness_window_qualification`。配对 policy-RAW compare 由 `build_policy_raw_qualification_facts` 生成唯一顶层 `policy_raw_fairness_qualification`；seed2 启动、双 seed 决策、恢复和 registry gate 必须消费该节点的同一结论。否定、缺失或畸形的当前资格不能被旧嵌套 fairness 或下游重算覆盖。消费者仍复核日期、冻结 freshness facts 和 paired identity 的绑定完整性，但不另行生产资格。旧 replay 的 `fairness_window_qualification` 只经历史适配器读取；适配器保留旧状态供审计，但对当前消费者返回 `unavailable/false`，不能作为当前资格，也不能与其它副本合并。
2. **同域产物读取合并**：离线评估 scorecard 的 `research_snapshot/history` 读取统一经过 `offline_eval_history_source_policy.resolve_offline_eval_artifact_path`，读取时先校验显式 artifact identity，不再由各消费者自行按字段或文件名选择。消费者直接使用统一 reader 同次返回的 payload，不在校验后重新打开文件。
3. **活动与历史分开**：active view 只从 `research_snapshot` 路径读取，并且只能读取 `research_policy_raw_protected` 或 `research_formal_current_protected`；history view 只从 `history` 路径读取，缺身份的旧文件返回 `unavailable`，不能提升为当前方案、当前资格或晋级证据。

这三项只收敛事实生产和读取边界，不合并 F/A、recent F25D、双 seed、post-training OOS 的业务职责，也不改变 reward、selector、仓位、资金、执行或账户语义。旧历史产物继续只读，待消费者闭包和可恢复归档完成后再按类退役。

6. **异常终局收口**：scheduler 启动恢复时，沿现有 `training_activity_runtime` 识别超过宽限期、无活动任务、训练锁已释放且未被当前 registry 引用的 `running` RL manifest；将其收敛为 `failed` 中断事实并写 runtime-only exception receipt。正式训练清单按生产端的固定路径 `runtime_data/training_runs/<run_id>/manifest.json` 查找。显式配置的研究和历史目录继续递归查找。Optuna 的 study 级清单位于 `runtime_data/research/optuna/s_<study_hash>/manifest.json`，由 Optuna 入口写入和终结。scheduler 只恢复该目录内独立的 RL 试验运行清单。若 progress 仍为 `running`、对应 manifest 缺失，也仅在同样满足宽限期、无活动任务、无 registry 引用且训练锁已释放后，将 progress 收敛为 `failed/interrupted` 并写 runtime-only exception receipt；无法确认席位或仍有活动、锁占用、当前引用时保持原状。运行中若 D1 observation preflight 因数据不完整或校验失败而退出，必须沿同一 run 的现有失败终结器写入 failed manifest、progress、exception receipt 与 history；不得保留 `running/init`，也不得启动训练或改变晋级资格。该恢复不删除产物、不重建模型、不改 registry/latest、账户或订单；`SIGKILL`、断电等不可处理终止仍只能作为中断事实，不能作为 active、completed、OOS 或晋级证据。

7. **Serving 输入完整性**：当 serving observation contract 启用 `cyq4` 时，现有 serving 对齐入口必须在当前窗口内逐标的检查四个 CYQ 特征；有真实行情 bar 的日期缺列、缺值或非有限值必须 fail-closed。无真实行情 bar 的停牌/缺 bar 行继续沿既有缺失语义处理，不把缺口当作 0 的业务事实。

8. **晋级后 OOS 监测入口**：沿用同一 policy-RAW sidecar，不新增评价器。显式监测请求只接受已完成的 formal challenger repeat=2、真实 `registry_write_applied=true` 且当前 RL registry 仍指向该 artifact；输出继续隔离在该 run 的 research sidecar，标记 `post_training_oos`，不得写 registry/latest、正式账户或订单，也不得自动回退。监测结果只提供退化与回退判断所需的事实，自动回退仍需另有明确的人工/生产门禁契约。

9. **研究任务超时边界**：`tools/run_research_iofast_runner.py` 将 request 的 `task_timeout_seconds` 视为总预算；`research_only_lgbm_oos` 收件时按冻结 `label_lookahead_by_trader` 的不同组数，为每组复用现有 7200 秒 worker deadline 计算总预算下限，同时记录对应的估计分钟数。调用方可以显式给更大预算，但低于下限的 request 在创建任务前拒绝，不把明显不足的 timeout 带入长跑。超时后只收口为失败并保留 checkpoint/partial evidence，不自动创建 continuation。只有 request payload 中明确给出 JSON 布尔值 `allow_timeout_continuation=true`，且运行说明已给出总预算、停止标准和回滚方式时，才允许沿同一 research run 续跑；收件器必须把该值写入 job metadata，缺失或非布尔 true 一律按 false。显式 rerun 还必须核验原 job 与嵌套 task 均为 failed，且存在 `research_worker_timeout.timed_out=true`；该限制只适用于 OOS continuation，不改变其他 research job 的既有 rerun 行为。该预算是防止单组预算误套多组串行任务的下限，不是完成时间保证。
   - 仅当正式嵌套证据中的每个 lookahead 组都包含四个唯一、可比 fold，逐席摘要完整，MarketEnv 冻结身份一致，且候选确实未胜出时，任务才记录为 `research_only_completed_no_promotion`；叶级 `evidence.status=failed` 保留“候选未胜出”的业务结论。缺组、缺指标、不可比、身份变化、输入不足或超时均属于执行失败，不能仅凭 fold 数量收口。
   - OOS 训练阶段的 runner 抛出文件系统 `OSError` 时，现有阶段边界必须记录失败原因并尝试将 run checkpoint 收敛为 `blocked`；不得只把 scheduler job 标为失败而留下 `run_state.status=running`。若 run checkpoint 自身写入失败，保留底层写入错误，不宣称终态已持久化。

以上边界的验收是：新增产物只出现 V2；V1 full、V1 order-projection、V2 三类历史 fixture 通过同一 reader 的接受/拒绝测试；current 与 historical 反查结果不混淆；退役前能从归档恢复并重新通过身份校验。未满足这些条件时，状态保持 `retained` 或 `waiting`，不猜测、不删除。

## 结论小结

- 2026-08-03 起，rolling20 已从生产者、UI、Optuna、门禁、双种子与晋级中整体退役。本文后续带日期实验记录中的 rolling20 数字仅用于历史审计，不是当前字段、当前阈值或可执行入口。
- 目标：把 RL 怎么训、怎么留痕、怎么加速、怎么做手工正式训练兼容长训、怎么处理 shadow reset、怎么解释 trader 角色和训练归因，收口成一个治理母文档。
- 为什么要做：如果 RL 训练治理散在多篇文档里，最直接的后果就是训练参数、角色边界、加速规则和归因解释各说各话，影响训练证据和后续赚钱判断。
- 做完如何判断有没有用：后续协作者只看本文，就能知道 RL 训练的正式治理边界、允许的外壳、必须的留痕和不能越过的职责边界。
- 文档职责：`PROJECT_CONTRACTS.md` 只保留最高业务边界；本文是 RL 训练与晋级的唯一可执行细则；`RL_MAINLINE_GUIDE.md` 只做入口索引；`RL_CHALLENGER_TRAINING_PLAYBOOK.md` 只记录方法和历史实验。其他 howto 不得复制门禁，发生冲突一律以本文当前章节为准。

### 2026-09-21 当前 incumbent 只读证据审计

- `runtime_data/trader_rl_incumbent_registry.json` 当前仍是历史 incumbent 快照：`trend`、`explorer` 的最近 artifact 为 2026-08-04，`opportunistic` 为 2026-08-12，`stable` 为 2026-07-22；不能把 registry 的更新时间或旧 fair25d 数字解释为近期市场已验证。
- 四席均记录 `quality_gate_passed=true`、`evidence_gate_passed=true`、`effective_25d_evidence_status=ok`，但 `trend/explorer/opportunistic` 的 `fairness_window_qualification` 为 `research_current_overlap`，`can_be_used_for_replace_decision=false`；`stable` 的 `full_coverage_current_fair25d` 只表示覆盖完整。这些是旧 incumbent 的历史审计事实，不是当前晋级规则；当前首次晋级只接受见 3.14 所述的合格 recent F25D。
- `opportunistic` 历史 fair25d 费后收益约 `-16.48%`、最大回撤约 `-23.03%`、风险调整收益约 `-3.25`；这是旧窗口诊断事实，不足以单独证明近期应训练或替换。
- 处理决定（当次审计）：尚未形成有数据依据的单席、单职责、单因果变量训练假设，未启动长训、Optuna 或参数枚举；保留 incumbent，先补同窗、同费用、同账户 policy-RAW 证据。
- 该审计不是所有新研究训练的启动门禁。早期 `research_only` 实验在本轮真实数据、日期、输入版本与隔离产物检查通过后，可以验证明确的单变量假设；不要求先有两个不重叠盈利窗口或 `can_be_used_for_replace_decision=true`。旧 Optuna 批次的 readiness 只提供历史兼容性与资源参考，不能代替本轮数据预检。正式 seed 确认和 registry 晋级遵守 3.1 与 3.14 的 recent F25D、连续账户和双 seed 契约；本段不改变 registry、serving 或正式交易链。
- 隔离研究仍执行 D1 observation 完整性预检，并在本次 run manifest 保存结果；`training_release_lane=research_only` 不发布全局 `d1_observation_preflight_last/history`。正式训练保留既有预检报告发布行为；是否发布报告不影响缺数据时阻断训练的语义。
- 若训练实际要使用的候选池或 broad universe 因筹码历史文件全部缺失而被筛空，入口应以 `data_readiness:training_cyq_history_missing:<pool>` 结束该 run，并在既有失败产物中保留选池统计。保留空候选池和日线加载失败原有语义。筹码文件存在只用于初筛，完整日期和字段仍由现有 D1 预检验证。

## 1）当前正式范围

- RL 训练参数治理
- RL 训练归因与报告治理
- 手工正式训练兼容外壳
- 核心训练加速规范
- shadow reset 与 self-bootstrap 诊断
- 训练指标扩展与成本口径
- trader 角色契约与去同质化训练边界

## 2）正式入口

- `README.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/architecture/RL_MAINLINE_GUIDE.md`
- `docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md`
- `docs/architecture/RL_ENV_SPLIT_PLAN.md`
- `zservices/training/rl_training_runtime.py`
- `tools/run_rl_training_from_schedule.py`

## 3）固定边界

- RL manifest 的 `metadata.reward_params_effective` 必须同时记录 `reward_contract_version`、`fee_reward_model`、`fee_assumptions`（`model_name / commission / stamp_duty_rate / transfer_fee_rate / min_commission`）以及 `slippage_model / slippage_model_enabled`。这些字段只描述本次 RL reward 的有效成本假设，不等同于 formal/replay 的 `cost_model_id`、正式 commission/slippage，也不得在报告中混用。当前正式 reward 口径为 `broker_min5_v1`（佣金 0.00018、卖出印花税 0.001、沪市过户费 0.00002、最低佣金 5 元），RL 滑点固定为 `none`；旧 manifest 缺少具体假设时只能按历史身份读取，不回填或宣称可复现。

- 每个新 RL training run manifest 必须记录 `metadata.runtime_code_identity`：实际导入源码根、源码指纹算法版本、Python 源码文件数和内容 SHA-256。该身份复用 scheduler 的 `python_release_tree_content_sha256_v7` 规则，仅证明该源码根内的 Python 文件内容，不冒充容器镜像 digest、非 Python 配置或外部依赖身份。旧 manifest 按原记录的算法版本读取。字段缺失的旧 manifest 保持历史可读，但其源码身份为 `unavailable`，不回填、不据此改变晋级资格。该字段只用于运行来源复核和研究可归因性，不改变训练、比较、恢复或 registry gate。

- 不新增第二条正式训练主链。
- schedule CLI 的 `--dry-run` 只读规划/前检不得创建或获取 trader 训练锁，也不得因真实训练已持锁而跳过前检；它不保留执行资格。实际执行仍须在启动时获取原 trader 锁，保持并发互斥。
- 已完成 run 的训练后 OOS 补评沿用 `tools/run_rl_training_from_schedule.py --oos-run-dir <run目录> --oos-evaluation-end-date <YYYY-MM-DD>`，在训练初始化前独立分流。默认只读预检。`scheduler_iofast` 在创建 request 和隔离目录之前，沿原快盘凭据读口检查包含首计划日的回放窗口。目标日行情未发布时返回 `blocked`。实际执行仍按原入口绑定快盘代次并校验模型、PIT 和成交证据。
  - 在 `scheduler_iofast` 手工预检时，运行 `docker compose exec -T scheduler_iofast python -P -m tools.run_rl_training_from_schedule --oos-run-dir <容器内绝对路径> --oos-evaluation-end-date <YYYY-MM-DD> --dry-run`。该命令使用容器默认工作目录 `/app` 读取快盘日历，从 `/opt/trad_release` 加载发布代码。若手工切到 `/opt/trad_release` 后返回 0 个交易日，先按上述命令重查，确认实际窗口与阻断原因。
- 仅显式增加 `--execute-oos-recheck` 才复用已有 sidecar builder/executor 执行；request、选股快照、隔离账户、计划与轨迹写入该 run 的 `policy_raw_compare/oos_recheck_<date>_<identity>/`，使用目录内互斥锁防止重复并发。评价器仍会按既有协议写入唯一 `research_recheck_*` channel 的状态、history/last 和离线报告，属于研究产物，不是正式 latest；不得为此另建评价器或改变正式 channel。冻结 incumbent registry 必须来自 run 的已记录路径，禁止以当前正式 registry 补历史身份；旧请求重用前须复核窗口、身份、执行参数和全部输出路径。结果不自动训练、晋级或更新训练 manifest/正式 latest/正式账户；实际长评价使用 `scheduler_iofast`。
- 统一调度接线固定为 `research_only_policy_raw_oos`：scheduler 只负责请求校验、幂等 job 和 receipt 编排，iofast 只负责既有 OOS sidecar 执行。必填身份包括 `research_run_id`、`training_as_of_date`、`evaluation_end_date`、四席范围、selector/account/PIT receipts 和 output root；缺失或不一致在执行前 `blocked`。该请求不改变训练、晋级或 registry 规则；只有与原 run、fingerprint 和完整 receipt 匹配的 `ready` 结果才可供现有 resolver 读取，失败/超时保留 incumbent 且不得自动重试输入契约失败。
- 隔离选股回放复用已完成批次前仍须校验冻结输入。当前尝试因输入漂移被拒绝时，保留原完成回执和快照。输入恢复后，沿原入口重新校验再决定是否复用。
- broad/fine 行情的统一交易日轴属于训练数据基础职责，必须在任何可选 observation 特征挂接之前读取项目交易日历 SSOT 并 fail-closed 对齐；MarketEnv 只附加特征，不得再隐式决定训练日期轴或在附加失败后放行未对齐训练。
- 不把运行期外壳、研究入口、诊断 howto 再各自写成独立治理主文档。
- challenger 研究 / 挑战阶段的方法、经验教训与更新纪律，统一沉淀到 `docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md`；它只负责方法手册，不替代本文治理红线。
- RL 训练参数、归因、角色边界若未来变动，先更新本文和正式契约，再改代码。
- 当前正式并发默认值：
  - 周期性正式 RL 训练：默认 `4 trader` 并发。
  - 手工正式 RL 训练兼容外壳：默认 `4 trader` 并发。
  - 推荐执行容器：`scheduler_iofast`。
  - 容器边界：`scheduler_iofast` 负责 RL 长任务，`scheduler` 继续负责正式下载与常规写盘型调度。
  - 人话：以后 RL 正式长训 / 手工正式训练兼容长训默认都按 4 人一起跑理解，但不要把"快训练容器"和"正式下载容器"混用。

### 3.1 policy RAW 两种子确认的原子晋级

- 适用范围：`formal_repeat_runs=2` 的同一 challenger 确认；其目的仅是验证独立训练 seed，不是让第一个 challenger 成为第二个 challenger 的冠军或父模型。formal 计划层拒绝大于 2 的 repeat；发布层还必须防御性确认身份严格为 `repeat_total=2`、`repeat_index=1 -> 2`，不得让第三 seed 成为发布者。
- paired RAW 汇总从 `formal_reference_eval` 转为 `policy_raw_execution_evidence` 时，必须原样保留两 lane 的 `replay_window_coverage_facts`。首次正式替换只允许合格的 `recent_fair25d`，并通过运行前冻结的新鲜度事实和预注册单候选校验；其 temporal overlap 标签保留为事实，不单独阻断该 lane。训练后 `post_training_oos` 只供晋级后监测/回退；未声明为 recent lane 的 `temporal_overlap_diagnostic` 仅作诊断。任何身份不一致均拒绝，不用当前日期补认历史结果。
- 正式 `recent_fair25d` 使用同一组 26 个开市日，即首计划日及 25 个执行日。首轮训练前冻结日轴和 freshness。实际配对回放前校验两侧 MarketEnv 绑定。模型拟合截止日不得晚于首计划日，模型版本须在首计划日之前生成。缺少可验证版本时间时拒绝该绑定。校验不通过时沿现有资格路径收口，回放记为 `blocked`。第二轮训练前复读首轮完整日轴与 freshness。晋级仍核验同一份冻结身份和既有条件。研究准备与训练后 OOS 监测沿用各自入口。
  绑定 facts 的严格日期覆盖检查按原始行校验，要求请求窗口内每个开市日恰好一行。重复行使用现有覆盖失败结果，缺尾段与重复行并存时同样判定为覆盖失败。
- 研究回放读取固定版本的 MarketEnv facts 时，若现有文件只缺最后一段开市日，可通过现有生成器按同一版本在内存重建，再校验完整交易日覆盖并绑定内容摘要。缺开头或中间日期、重复日期、非开市日均按覆盖失败处理。既已冻结的回放输入仍须匹配原摘要。
- 配对开训预检和 policy RAW 重建共用原始指数读口。清单启用原始指数特征时，按 serving 原有预热范围校验交易日覆盖，将实际使用的收盘价和成交量纳入现有 MarketEnv 输入摘要。重建在本次回放内复用已冻结的原始行情，仍按每个计划日的原范围计算滚动特征。原始序列缺开市日时，概率事实就绪不能代替原始行情就绪。
- seed1 lineage 的 `challenger_compare_summary` 必须与此次 `policy_raw_compare` 同源，优先使用其中的 `compare_summary`；旧格式缺少该摘要时才沿用 manifest 原摘要。独立 OOS 补评不改写原训练 manifest，故不得将原 overlap 摘要拼入新 OOS prior；同一比较报告内部的日期或资格矛盾仍按原门禁拒绝。
- 通过 recent F25D 恢复 seed2 前，原 completed seed1 的 `stages.artifact.artifact_id` 必须为非空字符串，且与 request 的 `artifact_id`、结果的 `challenger_artifact_id` 完全一致；request/result 彼此相同不能替代原训练产物身份。恢复入口还必须在启动 seed2 前复读同一组 freshness facts；缺失或畸形的 artifact/facts 不从 metadata 或当前 registry 补认，须拒绝并保持原 run 不变。
- 批次启动时必须冻结当前 registry incumbent 的 `run_id / artifact_id / manifest_path / as_of_date`；两个 repeat 都必须显式对同一冻结基线做 paired policy RAW compare，并复用同日候选池、同窗、同隔离账户和同一费用/滑点语义。
- `recent_fair25d` 的实际配对回放在首轮请求中保存生效的费用、滑点和成本模型 ID。两侧的滚动账户和最终评分都使用这份输入，续跑只复用费用一致的评分。第二轮从首轮通过校验的执行条件继承，恢复使用已有请求中的值。回放前发现绑定冲突时退出，比较和晋级仍复核实际执行条件摘要。配对结果写入前核对磁盘请求与回放实际使用的请求内容。内容变化时退出并保留已有结果。晋级入口只消费本次比较返回的摘要所对应的落盘结果。
- seed1 lineage 生产者与 seed2 context 必须复用同一个有效 selection 身份构造，传递已有 `selection_identity`（实际 broad/fine 标的、候选日、观察版本、槽位和抽样语义）；不得仅在手工测试 payload 中补齐，也不得为缺字段放松晋级消费者。该身份内同时传递已有 `prepared_training_data_identity`，绑定附加特征、课程裁剪后的 stage1_broad/stage2_fine 内容摘要。formal seed2 在数据准备完成、模型学习前必须核对两阶段与 seed1 一致；缺失、非法或不一致即停止，不得把当前数据摘要补写成历史事实。最终既有 selection 身份一致性检查继续消费同一摘要。摘要不创建原始数据副本，只有重建结果一致才可恢复；不一致时原输入 unavailable，保留冠军并停止本次恢复，不自动刷新快照、重跑 seed1 或降低要求。训练前核验不限制显式 research-only/diagnostic-only 运行（含多 seed）；研究结果仍不能绕过正式晋级的一致性核验。缺少旧摘要不得成为所有后续训练的门禁，也不要求整个全局快照在训练 T 与 OOS E 之间永久不变。
- 冻结实现必须只读复制一次 `trader_rl_incumbent_registry.json`，同一批次所有 repeat 的 policy RAW sidecar 只使用该批次快照，并在各自 run 内复制留痕，不得逐轮重读实时 registry。批量 CLI 与 scheduler 的正式双 seed 单席叶子任务复用同一冻结实现；叶子任务在首轮训练前绑定既有 `frozen_incumbent_registry_path / frozen_incumbent_registry_batch_id`，同任务重试复用原快照，原快照缺失或损坏时不得改绑当前 registry。此约束只补齐基线来源，不代替 selector、PIT、recent F25D 时间资格或双 seed 晋级证据。显式 `compare_baseline_run_id` 与冻结席位 manifest 的 run_id 不一致时必须在训练前拒绝；最终发布还必须在 registry 文件锁内核对当前席位 artifact 仍等于冻结 incumbent，若中途已变化则拒绝旧批次覆盖，避免两 seed 比较不同冠军、白跑或并发回退。
- 手工恢复和定时调度进入正式第二轮训练前，使用同一登记读口核对目标席位。首轮实际对照的冠军 ID 必须匹配冻结条目，当前目标席条目也必须与冻结条目一致。缺失或变化时在特征准备前停止，其他席位变化不触发本项检查。最终发布仍在原登记锁内复核。
- `model_compatibility_signature` 只限制是否可加载旧冠军继续训练；scratch candidate 因 observation / env / execution 投影变化而不兼容时，仍必须固定 registry 当前冠军作为 paired policy RAW compare 基线，并在 manifest 标记 `registry_signature_mismatch_compare_only`。不得因不可续训而改用 smoke、历史 best 或 fallback 模型作冠军对照。
- 唯一例外是一次性、可证明行为等价的 observation 去冗余迁移：源/目标字段必须有完整名称映射，目标只能删除同日同值的重复字段，不得新增事实、改变 reward/action/env/归一化或业务参数；源模型必须是可检查的标准 MLP，且不得带独立 VecNormalize 状态。迁移必须在不训练的前提下折叠第一层权重，并对真实冻结输入逐样本验证 action、value、log-prob、正式 serving 输出、订单和同源 fair25d 等价。v10.3→v11 的权重折叠等价域固定为 8 个真实 active slot；发布证据必须证明当前同源 fair25d 每份计划均为 8 slot。迁移 artifact 若收到不足 8 slot 的 serving 输入必须明确失败并告警，不得近似执行或切旧模型。通过后只允许原子替换 artifact/manifest/signature；源 artifact 只作不可被消费者索引的历史审计副本，不在 incumbent/bootstrap registry 或正式 serving 白名单。灾难恢复必须显式修改版本契约和 registry 并留痕，禁止自动或静默 fallback；迁移产物不得宣称获得新的收益能力。
- 2026-07-30 stable、trend、explorer 的一次性 v10.3→v11 迁移已完成：模型重载等价、104 份同源计划业务字段等价、fair25d 指标等价、正式 registry/serving/隔离 smoke 均通过。一次性迁移入口已删除，不得重建成长期框架。serving 的迁移 artifact 满席保护只保留到三席均被后续原生 v11 训练冠军替代，不得扩展为通用恢复系统。
- 当 challenger 已冻结 current selector，但 canonical `stock_selection_history` 在公平窗口内仍保留旧 selector 版本时，sidecar 必须复用现有选股历史重放能力，在本 run 的 `policy_raw_compare/current_selector_snapshot_history/` 重建最近 25 个交易日的隔离快照；不得改写 canonical history、正式 selector 或正式计划。重建后必须逐日核验 `as_of_date` 与冻结 selector 身份。registry 允许四席定向晋级，因此顶层 `stock_selector_version_id` 可能只是混合 registry 的聚合版本：单 trader challenger 必须优先比较该 trader 既有 `stock_selection_by_trader.<trader>.diagnostics.model_path`，不能拿其他席位更新形成的顶层版本号误判本席模型漂移；旧快照缺少席位模型路径时才回退严格比较顶层版本。任何缺日、被评估席位模型路径不符、旧口径顶层版本不符或重放失败均 fail-closed，不得退回读取旧快照或将训练侧评估冒充 paired policy RAW evidence。
- paired policy RAW sidecar 的 challenger/incumbent 模型身份只允许来自本 run 冻结的 registry override、manifest 与 current-incumbents snapshot；不得借用 replay `research_experiment_flags` 授权 observation schema 或行为分支。schema 不属于该 trader 当前 formal/rollback 生命周期时必须在 serving 校验处 fail-closed，不得通过 replay 实验开关绕过。
- policy RAW 的 `use_resume=true` 只允许复用语义完整的计划和 25d 证据：计划文件存在但缺少完整 `policy_raw_target_rows`，或历史 replay item 为 partial/error/证据不足时，必须重新生成/重放；不得把旧缺证产物恢复成候选能力失败，也不得把普通 formal/current 回放的恢复规则扩大到 RAW。
- receipt-bound current-selector 重建的财报来源固定为 reader lease 内 unified 季度原表的单次内存 PIT provider，不读写工作区财报缓存；实际季度文件进入既有输入receipt，selector replay身份升级为v2以隔离旧缓存来源。缺财报仍保留既有缺失特征语义；同代部分恢复和seed2沿相同源输入，源内容变化须使用新研究身份，不覆盖旧产物。此项不恢复历史vintage、不改变模型/reward/正式selector，也不新增全局训练门。
- policy RAW 绑定快盘回执和跨进程恢复时，读取租约内须核对截止日的股票和指数日文件。代次覆盖上界或更晚日期的文件不能代替截止日。通过后继续使用原代次回执格式。此检查只验证截止日文件存在，窗内 PIT 和实际成交输入仍由现有消费者验证。
- iofast 上显式正式 recent F25D 配对在模型初始化前，使用原回执读口核验冻结窗口末日的发布代次和股指日文件。检查和后续回放使用既有快盘读租约。回放仍按既有路径绑定实际回执。
- iofast 的 policy RAW sidecar 在读取租约内首次执行时，须将实际 unified 根目录的 ready 快照代次保存为既有 request 的 `evaluation_snapshot_input_receipt`，并通过 replay 的 `selection_identity` 纳入计划指纹。跨进程恢复在现有批次读租约内先用同一读口复核第一轮的快照回执，再调用第二轮训练。换代、缺失或无代次证据的旧产物不得补认或混用，须保留原证据并另行生成研究 recheck。此身份依赖唯一刷新器和读取租约，只约束该 sidecar 的快照恢复；不代表 live SSOT、历史 PIT 或双 seed 全部观察输入已经冻结。formal serial repeat batch 还必须在 seed1 到最后一个 seed 的整个批次范围持有同一 reader lease，不能只在单个 run 内加锁；这样只阻止刷新，不复制快照，也不放宽 generation 校验。连续执行的正式 repeat 在同一进程内复用单次板块校准冻结。跨进程恢复继续使用原请求的板块身份校验，实际阈值不一致时拒绝继续评价。
- 新启动的配对 recent F25D 中，仍从运行态读取板块阈值的旧席位共同绑定每个计划日零点（北京时间）前已发布的板块归档，沿用现有 `sector_calibration` 身份。逐日证据包括归档版本、文件摘要、拟合截止日、任务完成时间及实际阈值。已有模型内绑定的席位继续使用模型阈值。请求按冻结的日期轴核对完整覆盖，评分结果按已有成交过渡证据复核同一日期轴。恢复沿用首轮身份，在原归档和计划来源均一致时继续。缺日、归档或完成回执不可用以及来源漂移时停止该次评价。显式正式双 seed 配对训练在首轮模型初始化前冻结板块身份，第二轮在模型初始化前复验首轮请求所绑定的原归档。两轮沿原请求和回放读口消费该身份。
- 上述 receipt 必须来自各 lane 实际 replay 报告的 request，原样进入既有 policy RAW compare；任一 lane 有证据时，两份完整 receipt 必须有效且相同。正式 repeat 预判、双 seed 共识与 registry 写入独立校验标准摘要和评价日期，并要求两个 seed 相同。seed2 在回放前沿用 seed1 已验证的 receipt，快照换代不得自动改绑。已完成模型的新 OOS 补评属于新评价组，只保留该次 request 自己的恢复绑定，不继承旧训练期 overlap prior，也不据此自动取得双 seed 资格。旧结果或 live 研究缺证仍可用于诊断，但不具备正式晋级资格；不得读取当前 marker 为旧结果补证。该摘要是输入一致性证明，不能替代原始数据 PIT、全部外部观察输入冻结或模型效果证据。
- 显式使用冻结 execution snapshot 的 RAW rolling 账户，成交与当日账户估值须消费同一份已验证行情；账户快照服务复用当次可选价格输入，不再为该次估值重读 UDM。空映射不能触发默认行情回退；持仓缺价格、价格非法或停牌无 bar 仅有撮合占位值时，须在追加成交前明确拒绝，保留原研究状态。无真实行情日期的前日估值不能延长原 30 日回看范围。默认正式 F/A 估值入口不变；该读取语义须进入现有 RAW 恢复指纹，旧估值产物不得混用。此项只证明 rolling 账户接线，不替代独立评价器、历史 PIT 或正式晋级全链证明。
- 同一 RAW 重建的最终 candidate 订单评分也须显式消费上述逐日冻结行情，复用现有 offline evaluator 的当次可选输入；有无订单均校验执行日与计划日，撮合和本次评价席位的持仓估值不得重读 live 行情/停牌数据。显式空、缺日/持仓覆盖、非法值或停牌占位明确不可用，失败不得生成成功收益轨迹。默认其他研究、正式 F/A 和诊断基准保持原调用；RAW 恢复身份锚点为 `execution_snapshot_close_source_versioned_v3`：v2 绑定最终评分冻结输入，v3 再绑定停牌/涨跌停 loader 按实际内容版本读取，阻止沿用旧来源缓存生成的评分。缓存身份与解析同源，运行中冻结仍由原 reader lease 负责。此项不提供历史 PIT、旧 sidecar 当前行为证明或真实晋级/盈利证据，不新增评分器或持久化快照。
- offline 订单评分读取研究 preroll 账户快照时，现金只取该快照席位现金，不得用外部 `initial_capital - seats.cash` 把持仓价值补为现金。团队输入须覆盖四席，其顶层 `cash`、`current_portfolio_value` 必须分别与席位现金合计、席位现金加持仓市值一致；缺失、非有限、负值或矛盾明确不可用。席位持仓与执行读取的顶层持仓须有一致数量和归属，显式空快照或错误 preroll 日期不得退为空仓。已有 `research_accounting` 路径或显式冻结执行行情的订单评分必须读取有效 preroll 快照，缺失、坏 JSON 或非对象同样不可退为空仓；完全没有研究账户路径且未传冻结行情的旧空仓调用保留。团队收益分母取同一快照权益，单席仍按该席现金加持仓市值计算并支持既有单席研究快照。复用既有 request fingerprint 的估值语义输入绑定初始化版本 `snapshot_cash_and_equity_v3`，隔离旧团队与单席评分缓存，防止恢复绕过新增的一致性核对；不改变正式账户 schema、正式 paper 空仓初态或 equal-seat 晋级边界。
- 正式状态顺序固定为：训练内静态/动态诊断 -> `provisional_fail_closed` artifact -> completed manifest -> artifact-ready policy RAW sidecar -> seed2/双 seed 条件 -> registry 原子提交 -> serving snapshot 与 post-commit observability；动态诊断永远不能替代 RAW，独立 RAW 也必须在 completed + final 可读后才可进入晋级判断。
- 第一个 repeat 必须 `registry_write_enabled=false`，只能生成候选及 paired policy RAW evidence；只有当预注册的 recent F25D freshness facts 有效，且 25d fee 后 RAW 收益高于冻结 incumbent、输入/窗口/账户/执行证据完整时，才允许启动第二个 repeat。policy RAW sidecar 的 `trader_types` 只允许四个命名席位 `stable / trend / opportunistic / explorer`；团队组合 `default` 使用生产资金分配语义，不属于四席各 5 万元的模型能力比较，禁止混入 `equal_seat` 请求。缺契约或历史四席各4.5万元的结果即使写有 `winner=challenger`，也不得触发第二个 seed。第二个 repeat 必须使用不同 seed、复用同一冻结 selector/账户/窗口与 freshness facts，并再次在同一证据上胜过同一冻结 incumbent；两种子共识通过后才写一次 registry 与 serving snapshot。recent F25D 是及时性晋级证据，不是未来收益保证；不得出现第一个 seed 已登记、第二个 seed 又以它为 incumbent 的链式晋级。
- `registry_write_enabled` 记录单次 run 的写入请求。正式双 seed 计划会在首轮写入 `false`，并在末轮重新计算该值，只有通过原晋级门才会提交。批次配置中的 `false` 无法保障整个正式批次隔离。仅研究时使用显式 `research_only`，验证完整正式发布路径时使用与正式登记物理隔离的业务目录。恢复沿用原清单的发布身份。
- 若正式 repeat 在 seed1 已完成后因运行时故障中断，不得重跑 seed1、覆盖原 sidecar 或手工改写 batch 结果。现有 `run_rl_training_from_schedule.py` 只允许通过成对的 resume 参数载入该 run 的 completed manifest 及其绑定的原 recent F25D 结果。入口先按同一读取规则校验报告，再用 manifest 中已记录的结果路径和摘要确认是首轮完成时的同一份报告。绑定缺失或结果已被替换时不可续跑。恢复时仍须重新核对 request digest、artifact/selector/账户/窗口/holdout 身份、25 日连续账户证据及当前 registry 仍等于冻结 incumbent，然后仅执行 seed2，并继续使用原 repeat group。任一核验失败即 fail-closed，不写 registry。
  恢复入口和训练入口共用交易日历解析。冻结窗口须包含首计划日和后续 25 个执行日。缺少完整日期轴或首计划日不一致时，恢复入口在派发 seed2 前退出。在发布容器里手工续跑时，沿用上文的 `python -P -m` 入口和默认工作目录 `/app`，从 `/opt/trad_release` 加载代码，从 `/app` 读取运行配置和数据。首轮报告身份在启动训练前被拒绝时，从命令错误读取原因，此次拒绝不会生成新的训练批次。
  - 恢复时必须区分训练截止日 T 和近期评价末日 E。manifest 与 request 的 `artifact_as_of_date / training_as_of_date` 绑定 T，request 的 `as_of_date / evaluation_end_date` 绑定 E。恢复入口只接受 `recent_fair25d`。若评价首日等于或早于 T，首轮 request 和结果的 freshness facts 必须一致，且都带 `research_current_overlap` 标记。独立的 `post_training_oos` 评价首日必须严格晚于 T，用于晋级后的监测与回退。seed2 保持原训练 T、训练配置、冻结 incumbent、selector 与 selection artifact，仅更换独立 seed。其 paired RAW sidecar 复用 seed1 的 E 和同一 25 交易日轴，使用独立研究账户。不得把 E 当作新训练截止日，也不得把 E 改回 T 来通过恢复校验。完整冻结的 selector 身份可用于重建隔离快照，不强制人工指定 source snapshot root。恢复时不重套当前 schedule，显式 CLI 不得改变原训练语义配置。前检同样使用原 metadata，禁止刷新正式 market facts 与计划。正式计划日期差异只作审计提示。原 run 必须为 formal challenger，research/diagnostic schedule 不得通过恢复入口扩大写权限。
- registry 写入是唯一正式提交点，manifest/runtime metadata 与完成结果中的 `registry_write_applied` 是正式提交是否真实发生的唯一事实留痕，repeat 汇总的 `promoted_runs` 只能统计该值为 `true` 的 run。manifest 必须通过同目录临时文件原子替换；提交后必须先持久化带提交事实的 manifest，再从该 manifest 构建 recovery snapshot，首次提交态 manifest 写失败时必须在 snapshot 前执行一次有界补偿重试。锁释放、bootstrap 清理、serving snapshot 元数据、history、receipt 和 progress 属于可观测记录，普通异常只能留诊断，不能把已提交 challenger 反标为 failed 或让 serving 读取 failed manifest。完成 helper 必须逐阶段记录 `stage / exception_type / error`，仅对已提交 run 以 `post_commit_observability` 返回并在 manifest 仍可写时回写；其中 `run_completion_preserved` 只表示完成态未被反标。未提交 run 的 manifest、history payload、完成计时或 result payload 失败必须按失败收口，不能用 fallback `success=true` 继续调度。manifest 也无法回写时，返回结果仍必须带该诊断，不得静默 `pass`。`KeyboardInterrupt/SystemExit` 必须继续向上抛出，但原子写后经 registry 内 trader/artifact 身份确认已提交的 run 不得反标 failed。scheduler 与手工 batch runner 必须共用 selection-only 复用 helper：seed1 的训练内 quality/evidence gate 不影响固定候选池身份传递，也不允许传递 seed1 权重。
- runtime 从近期 F25D 配对前检到首次 manifest 落盘复用同一失败收口。此前检拒绝、前检中断或首次写入失败时，记录同一 run 的失败 manifest、progress、exception receipt 和 history。
- paired policy RAW 的账户完整性还必须由每个 lane 的 replay 源报告证明：`backfill.rolling_research_account.status=ok`、原始 `execution_day_count=25`、25 个执行日与评价交易日严格一致、执行语义为 `named_seat_t1_open_paper_venue_v1`，且预滚动日加25个评价日共26份 `account_snapshot_history` 均属于同一个 research-only `account_epoch`。该证明进入 policy RAW compare、seed1 启动 seed2 的预判、双 seed 共识和 registry write gate；缺字段的旧静态 `seat_ledger`/初始资金快照证据一律 fail-closed，只作历史审计，不得补字段后追认。formal/downstream 结果仍不得否决满足连续账户契约的 RAW 胜者；首次 registry 晋级只接受 recent F25D 契约通过的证据。
- 单个 trader 的训练环境默认本金固定为 5 万元，与上述 20 万四席 equal-seat 账户中的单席尺度一致；20 万是四席合计，不得整笔赋给单个 trader。该尺度必须写入 schedule/manifest，确保最低佣金、100 股整手、现金和目标仓位误差与 paired policy RAW 评估处于同一量级。
- 若冻结基线不存在、身份不完整、日期不一致，或任一 repeat 的 paired policy RAW evidence 不完整，整组只保留 discovery / 诊断产物，不更新冠军链。不得回退成自动读取循环中已变化的 registry。
- 该规则不新增训练入口、配置开关或第二套 registry；它只是收紧已有 formal repeat 的执行时序。验收必须覆盖：repeat 1 不写 registry、repeat 2 仍读取原 incumbent、只有一致性通过时发生一次最终写入。

paired policy RAW 摘要必须记录 `promotion_metric_scope`：训练后监测窗口为 `post_training_oos`，最新近期窗口为 `recent_fair25d`，其他未声明窗口为 `overlap_diagnostic`。首次正式晋级的 repeat 评分和费后收益主目标只读取通过 freshness 校验的 `recent_fair25d`；recent 必须有预注册 freshness facts，不能用另一个 qualification 字段掩盖摘要指标实际来自未合格窗口。若 recent 与训练日期相交，必须保留 `research_current_overlap`，不得称为独立 OOS；该标签不单独阻断 recent 晋级。`post_training_oos` 保留为晋级后监测与回退证据。

### 3.1A RL 自身能力与正式链效果分层

- 训练诊断先比较 challenger 与冻结 incumbent 的 RL policy RAW 动态策略：固定同一 selector、窗口、真实行情、费用/滑点和账户约束，只读取模型原始目标仓位/动作轨迹，评价费后收益、回撤、风险调整收益、换手和持有行为，回答“模型自身是否变强”。
- paired policy RAW 是 challenger 与 incumbent 模型能力比较的唯一主证据；只有合格的 `recent_fair25d` 可形成首次晋级候选。`post_training_oos` 仅用于晋级后监测与回退，`overlap_diagnostic` 只作诊断。formal 收益不得反向否决合格的模型能力证据。
- policy RAW replay 必须消费同一次 RL serving 产生的完整 active-slot 目标仓位轨迹，包括目标为 0 的空仓观望槽位；正式计划为避免下游噪音可以不把这些 0 目标写成 actionable signals，但显式 `evaluation_target_source=policy_raw_seat_local` 的研究请求必须在计划诊断中保留该轨迹。适配器不得用正式 `signals` 列表替代完整轨迹，也不得把“8 槽均明确观望”误判为信号缺失；执行副本必须排除 formal `no_owned_signals_today` 等下游 seat 状态，但仍保留 equal-seat 每席独立5万元资本、90%最大股票敞口、真实现金、费用、一手和 T+1。RAW 目标替换后必须按同源席位目标、当前仓位和账户缩放重算 `target_position / current_position / delta_target_position`，不得沿用预算后旧差值。持仓股票仍必须与席位账本逐一核对，真正缺轨迹或漏持仓时 fail-closed。报告 replay mode 固定为 `policy_raw_order_based_v1`；`formal_current_order_based_v1` 只属于下游正式链兑现归因。
- 研究 equal-seat 的计划资本、serving 当前仓位比例和 RAW 目标金额共用当日总现金加持仓市值的净值（保留现金是总现金的子集），直接消费既有预算净值，不用持仓成本或购买额度替代；缺失、非有限及矛盾事实不可用。普通正式 F/A 分支不切换口径，90% 最大股票敞口及费用/T+1不变。现有研究账户契约版本同步区分旧证据，不自动恢复或重算旧结果。
- 之后才做 paired formal/downstream 检查，并将 `RAW -> formal` 的收益与风险变化单独归因到 sizing、Team Gate、risk、执行和资金映射。formal 只阻断资金、订单、仓位、数据契约或执行安全异常；收益较弱只形成独立下游优化债，不得把更强 RAW 模型判为失败。
- 固定持有后验只评价“RL 选中了什么”，不是动态 policy RAW；`learning_intent_independent_producer_shadow_v1` 只是本地学习意图影子，也不是 policy RAW。当前入口若无法生成同源 policy RAW，必须明确标为缺证，不得用二者替代。
- 新 run 缺少 paired policy RAW 时不得新增冠军写入；不得继续沿用 formal 收益门冒充模型能力门。

- 统一 RL 单 run 与独立 paired policy RAW sidecar 必须在既有输入读取作用域内固定 sector calibration：broad/fine、逐日计划与两条 lane 通过原 loader 使用同一份深副本快照，嵌套复用、退出恢复。当前 v11 incumbent 的既有 sector13 实际包含 `sector_heat_level_code`；“不得重新接入强状态码”不等于该兼容模型没有校准依赖，本次不得删字段或改 schema。replay 复用现有 selection identity/fingerprint 记录各 lane 真正消费的有效 high/low 阈值；启用 sector13 时阈值变化必须更换恢复身份，sector disabled/raw7 不因无关校准变化失效。缺失/坏 JSON 保持原 default/error 与默认阈值语义，不伪造 ready；该作用域不提供校准历史 PIT 或跨进程旧值恢复，也不能证明全部输入已冻结。

- serving 的日期准备独立于训练 reset：正式计划与隔离 paired RAW 共用 `predict_trader_rl_target_rows`，必须先校验日期来源一致、按 `as_of_date` 裁去未来行并保留指标预热历史，再复用 canonical 交易日历与既有无 backfill 对齐器。各 active slot 的 observation、持仓估值、风险事实和 MarketEnv 必须落在请求日；注入账户状态时显式定位到对齐帧最后一个完整窗口，禁止固定 step=0。个别缺日只允许历史已知价格结转、成交量置零，并保持非真实交易行标记；日期列也必须与对齐索引一致。这不证明缺行就是停牌。全部 active 行情均未覆盖请求日、日期冲突、日历不可用或共同窗口不足时明确不可用，不使用旧日期冒充请求日，不追加伪造 T+1 行。训练起点、schema、模型权重、reward 和晋级门槛保持既有语义；修复前的 replay 不能自动当作修复后的晋级证据。

- 正式计划与研究 paired RAW 在公共 serving 的日期对齐后、模型预测前，按 observation 开关复用训练同一 `StockBehaviorProvider` 完整装配股性，包含 `relative_strength_20d / volume_ratio_10d`，不只补五列。无基础股性列的原始行情使用只读 derived 来源，已有技术 fallback 同名列在自有副本上由 Provider 替换；已有任一基础股性列则须具备完整扩展列及 `ready_flag / missing_reason`，完整预绑定帧保留、不重读来源，部分帧拒绝以免拼接不同来源。预绑定帧还须实际覆盖 observation 窗口日期，不把本次日历对齐前填的股性或 ready 当成该日已冻结事实。最后 observation 窗口实际消费的五列、两技术列在真实交易行须 finite 且 ready=1；来源已有的 `rl_real_trading_bar=false` 非真实行允许整组及 ready 全缺，保留训练先对齐再 Provider 的缺值语义，禁止前填股性，不能据该标记断言已确认停牌。非真实行部分损坏、真实行缺日/坏值仍明确不可用，不以静默零值掩盖来源缺失。真实行完整性检查比训练现有缺值归零更严格，可能阻断含持仓的整个席位；不因此补造退出订单或修改执行。disabled 旁路，不改 Provider 全局 join 语义、模型 schema、权重、reward 或训练课程。本规则收口当前预测输入，不证明历史数据 PIT 或全部输入永久冻结。
- 既有 replay request fingerprint 对两种重建模式使用 `rl_serving_date_semantics=as_of_aligned_latest_window_v3_stock_behavior`，由当前实现决定，不接受 request 降级覆盖；v3在v2日期/行业绑定基础上包含完整股性来源修复，旧计划缓存与旧paired RAW证据不能混入新运行。纯历史产物读取保持原身份，仍只解释原产物，不冒充新 serving 运行。该值复用现有恢复身份，跨 seed 的结果身份见下条，不新建报告类型、调度或第二条回放链。

- serving 日期行为身份同时属于双 seed 证据：共享锚点为 `RL_SERVING_DATE_SEMANTICS`，只有实际完成当前 paired sidecar 的 ready 结果才记录 `rl_serving_date_semantics`。seed2 启动、sidecar 共识和最终 registry write gate 均复用现有证据读取核对该值；旧结果缺失/旧值不可启动确认或发布，双方同旧值也不可用，不能从当前常量给历史结果补身份。它只防止跨实现证据混用，不新增赚钱门槛；研究、诊断和纯历史读取继续可用。消费者为已有 schedule/共识/最终写门，验收是新新同源允许、缺失/旧新/双方旧拒绝；未来行为变化更新同一锚点，不增加平行版本来源。

- 新 RL run 在既有 `metadata.sector_features.calibration` 内记录 `binding_version=frozen_heat_thresholds_v1` 及本次实际有效 `calibration.heat_strength_high / heat_strength_low`，值来自运行冻结的同一 loader；默认阈值也须显式记录实际值，ready/status仍保留真实来源状态，不把默认冒充就绪。训练 provider、serving 和 replay 恢复身份共用热度分类公式及有效阈值解析。启用sector13时，serving只在自有行情副本上从连续 `sector_heat_strength` 重编码被模型消费的 `sector_heat_level_code`，不依赖上游latest编码，不重读sector来源或修改共享行情；缺失值保留缺失，缺连续字段或未知绑定版本明确不可用。sector disabled/raw7不消费校准、不因无关参数变化失效；该修复不改变维度、权重、reward、动作或风控公式。
- 旧模型沿用上游板块编码。所有输入行情帧都携带一致的特征生产者来源时，既有 `sector_calibration_binding` 诊断记录生产者实际使用的版本和阈值。缺少一致来源时，仅保留 `legacy_external_input` 状态。该诊断反映本次运行的来源，历史回放时点和晋级资格仍由既有证据判定。
- RL 新训练绑定拟合校准时，初始化器按真实训练截止T核验引用的completed manifest、job身份及有效阈值；拟合data_end必须不晚于T。当前latest拟合到T之后时，复用同一 `sector_env_training_runs` 中现存completed artifact，选择data_end不晚于T的最近版本，保留实际data_start/data_end/created_at于既有calibration节点，不新建索引或重算参数；缺可用版本明确不可用，不静默改用默认常量。恢复已绑定run不重新选参数，原来源无法核验或拟合晚于T时停止该恢复。原loader确实返回未拟合的内置默认值时保留default/error与ready=false，不把它说成拟合证据；disabled/raw7旁路。固定预处理可在截至T的数据上拟合后用于整个训练窗口，不能要求逐训练行重拟合；created_at晚于T只说明回顾性重建，单独不构成数据泄漏，但不证明历史T时已发布或可部署。真实原始数据vintage/PIT、legacy外源逐日可知性与最终晋级证据仍须独立核验，不能用本初始化修复代替。
- 现有sidecar OOS资格从实际candidate manifest读取新绑定的拟合截止，并复用既有temporal qualification标记；新绑定缺拟合身份/日期或拟合晚于T时不能作为替换证据，研究指标仍可留存。最终registry gate用runtime metadata再次做无I/O的相同截止核验，不能靠summary自称OOS通过。纯时间资格复用既有schedule helper；启用状态以observation_contract为先、effective switches其次、顶层请求最后，避免请求值冒充实际模型输入。固定默认常量、sector disabled/raw7保持各自语义；旧模型缺绑定只能标识legacy_unproven，不因此宣称已完成历史PIT，也不把旧字段缺失扩大为所有研究运行禁令。
- policy RAW paired OOS复用已有shared_execution_condition_identity：隔离回放撮合通过既有snapshot/provider接口消费预读取的执行行情，不重新取变动源；缺日期/股票覆盖明确不可用。sidecar同时核验实际execution alignment与共享摘要，配对双方必须相同；实际ready结果保留同一身份供seed1启动确认、双seed共识与最终registry门读取，缺失或不一致不得充作晋级证据，不能从当前数据补写历史结果。RAW在该身份内另绑定evaluation_risk_config_snapshot的完整有效配置与内容SHA256：它既影响模型观察也影响动作到仓位的缩放，属于共同环境输入，不是纯撮合事实。首次运行前保存至既有sidecar request，两lane实际serving消费同一副本；恢复沿用原值，seed2继承已验证seed1 compare中的同份配置。已有输出缺绑定或已有绑定与prior冲突时拒绝补认；旧RAW证据缺此项不得启动seed2或晋级。普通F/A与非RAW执行不注入此配置，来源诊断不参与内容身份；不新增目录、registry或比较脚本。不证明其他观察特征、跨seed训练配置或全部历史PIT已冻结。
- 风险首次绑定与request重建使用同一request旁的`.risk.lock`，复用现有进程锁保护完整读改写，原子替换request；锁只表示互斥，不是业务事实。作用域嵌套相同配置可复用，冲突拒绝，异常退出恢复原上下文；每次读取返回副本，各环境仍独立创建RiskManager。RAW实际回放返回的配置必须与request绑定相等，不能仅在摘要宣称冻结。
- 旧模型未记录实际参数时继续使用原运行冻结的外源语义，显式标识 `legacy_runtime_snapshot`，不从artifact引用推断训练全程参数、不补写历史manifest，也不把该兼容路径称为已满足历史PIT。新旧lane恢复身份分别记录真正消费的绑定语义和阈值，允许不同参数；只在paired里改变旧模型输入、正式serving却保持原输入的比较不得冒充当前incumbent证据。旧模型的固定参数迁移仍需独立验证和受控行为变更；缺新字段本身不禁止研究、诊断或永久锁死替换。现有 `rl_serving_date_semantics` 身份锚点升至 `as_of_aligned_latest_window_v2`，v2包含本次参数绑定行为，阻止与v1结果混用；复用已有字段，不另增跨seed版本来源。验收覆盖实际训练留痕、上游latest与旧code变化而新绑定输入不变、不同模型各自参数、空/缺字段/旧版本/重复及失败重试，退出条件为旧模型迁移后删除legacy分支。

训练执行事实补充：新 run 在课程裁剪后、模型构造前，按 stage1/stage2 及训练内诊断帧覆盖的日期和标的，复用正式 loader 预读取停牌和涨跌停事实。诊断范围须包含完整 holdout，覆盖 long 及窗口诊断，不能仅预读近期裁剪。相同内存内容既填充各环境独立的既有日期缓存，也在 `prepared_training_data_identity` 内记录规范化内容摘要；worker 必须显式接收可序列化副本。显式绑定后缺少执行日期必须拒绝，不能回读 live；未绑定的正式 serving 保留原入口。缺文件仍沿用现有 loader 的空集合/空映射语义，不借本修复改变缺数据交易规则。双 seed 的准备前检、共识与最终 registry 门必须核验此身份；旧 run 没有该身份时不得用当前文件补造历史输入。该补充解决训练成交事实未进入帧摘要的问题，不证明历史 PIT、盈利或完整晋级。

训练执行口径 v4 保留准备帧的 T+1 原始开盘价精度，用于涨跌停判断和模拟成交。原价格限制、收盘估值和模型结构沿用现有口径。训练兼容签名和冻结输入共用现有执行版本。兼容签名不一致时原模型只作配对比较，两轮训练必须使用相同口径。旧运行和回执保留原身份。

### 3.1B 训练历史并发写入

- `runtime_data/training_history.json` 是训练审计历史，不是 incumbent/latest 指针；多个 trader 训练可同时完成，因此追加必须使用 `runtime_data/tmp/locks/training_history.json.lock` 串行化完整的读-改-写事务，并通过 `AtomicFileWriter` 原子替换。禁止恢复无锁直接写文件的实现，否则后完成的席位可能覆盖先完成的历史记录。
- 历史修复只能依据已完成 manifest 只追加，不覆盖原记录；修复行必须带 `history_repair` 标记，且不能被读成晋级证据。plateau diagnostics 读取 training history 时按 timestamp 排序，并同时读取 manifest metadata 判断 smoke/research/promotion 身份。
- 训练解释中的跨 seed 诊断只比较同一 `repeat_group_id`、训练日期和模型兼容签名一致的已完成 manifest；候选快照日期不合规、指标缺失或非有限值的记录不进入统计。缺少可比身份或两个有效 seed 时输出 `insufficient_runs`，不得把不同批次、动作空间或无指标记录拼成稳定性证据；该诊断不提供 OOS 或晋级资格。
- 该护栏只保护训练审计写入，不改变训练、reward、observation、action、registry、serving、正式计划或账户语义；缺失历史记录不得通过改写 manifest 或 registry 补造。

### 3.2 训练期 TradingPolicy 配置快照

- 训练环境使用 `TradingPolicy.stop_loss_policy` 时，必须在一个 RL run 启动后只读取一次正式策略配置，并将同一份内存快照传给 stage1、stage2 与训练内 eval 环境的状态构造、风险压力汇总和只读执行诊断。止损事实不得裁剪模型原始目标仓位；训练成交只执行 RL 自己给出的买入、持有、减仓、卖出或观望决策。
- `manifest.metadata.training_policy_config_snapshot` 必须留痕：配置来源、读取状态、`schema_version`、`policy_version`、规范化内容哈希及完整配置快照。这样历史模型可以说明训练时实际使用了哪套止损规则，而不是依赖后来被改写的配置文件。
- 正式双 seed 确认必须复用首 seed 的完整有效策略快照：既有 `selection_identity` 仅带其 `schema_version/config/config_sha256`，不把来源路径或读取诊断作为内容身份。seed2 在环境或模型构造前验证并继承；缺失、空配置、坏版本、非有限值、错摘要或显式配置冲突均拒绝，不从当前文件补认。RAW 共识、中间共识和最终 registry 门独立复验两 seed 实际训练配置；普通研究仍可首次捕获自己的配置，不改变研究运行权限。此约束只证明训练配置同源，不能替代 paired RAW serving 的实际输入绑定。
- 正式 recent F25D 首轮的 policy RAW 两侧使用训练启动时捕获的同一份 TradingPolicy 配置，配对请求记录其内容和摘要。第二轮从已核验的首轮比较继承该配置。正式交易计划与独立 formal-current replay 继续各自读取正式运行配置。
- 若配置文件缺失或读取失败，训练沿用 TradingPolicy 既有内置默认配置的 fail-safe 语义，并把降级原因和默认快照写入 manifest；不得静默清空或跳过止损判断。
- 不允许为此新增持久化缓存目录、环境开关或第二条训练链。该措施的目标是消除同一训练中重复文件 I/O 和输入漂移，不改变 action、reward、observation、交易或风险规则语义。
- paired policy RAW 的 serving 使用当次评价配置，不能以训练快照替代。首次 lane 开始前从 serving 原有有效来源捕获完整策略，在既有 request 内保存 `evaluation_policy_config_snapshot`（schema/config/hash）；两 lane、恢复及同组 seed2 必须复用该内容。已有输出却缺快照的旧任务拒绝补认，坏快照或冲突明确失败。该字段进入既有共同执行身份及恢复指纹，现有配对、双 seed 和 registry 消费者核验内容；不新增快照文件、配置开关或晋级链。计划层 `trading_policy_override_path` 的职责不变，它可能是部分配置，不能直接作为 serving 止损配置。普通 serving 和 formal-current 不受研究绑定影响；绑定作用域在成功及异常退出时都恢复。

科创数量治理（2026-10-20，已授权分阶段接线）：买入最低申报与递增单位复用共享 `get_buy_quantity_rule`，科创最低200股、以上按1股递增，其他代码沿原100股规格；首次请求不足最低量归零，不能强抬原始目标或突破含费用现金。RL同一请求首笔满足最低量后可按递增单位再分配，不借已有仓位或其他请求满足最低量；卖出、reward、observation/schema和PPO保持原语义。3.2C旧实验输入仍表达固定100股参考尺度，不借此次修复变更它；3.2A/B两个显式research lot-floor历史实验保留原抬量语义，不适用于默认或正式路径。原训练兼容签名增加 `buy_quantity_contract_version`，消费者为续训与恢复兼容检查；旧冠军不续训混用，沿已有显式scratch/compare-only机制保留serving及同规则重评资格。已有逐日execution input、共享evaluation身份和候选摘要使用同一数量版本；新RAW、当前研究读板和双seed晋级拒绝缺失/旧版或实际逐日身份不一致的证据。新增该身份是因为原T+1执行语义和旧签名没有数量规格，单独更新测试不能防止旧结果混用；退出条件为未来将其并入统一执行身份，复用原对象而不增加registry或门禁。旧账本、报告和计划不重写，历史读取按原身份验证；F/A同日比较要求两边数量版本一致。此次不运行学习、历史回放或晋级，不以通过测试宣称盈利改善。

### 3.2A 训练端风险留现共享买入投影候选

数量修复中的现金再分配继续复用原100股调度批量；科创同一请求首笔满足200股后，每轮最多追加100个整数股，并按原目标余量及含费现金缩小尾数。合法增量1股不表示每轮必须仅追加1股，不新增调度配置；普通板块继续原100股批量。此处只分离交易数量合法性与既有执行调度尺度，不引入逐股资金仲裁策略。

- 当前默认 `buy_execution_projection_mode=training_cash_only_v1` 保持既有行为：训练环境用当步现金对全部买入请求做共享缩放；`cash_reserve_ratio` 只保留诊断含义，不改变默认训练或任何正式消费者。
- 已完成验证的候选 `risk_reserve_shared_projection_candidate_v1` 复用训练环境已计算的正式风险压力与同一步全部买入请求，将可成交现金收敛为 `pre_buy_balance * (1 - cash_reserve_ratio)`，再对正向买入请求施加同一比例缩放；卖出、单票上限、费用、滑点、候选池、资金仲裁、正式 serving 与 replay 均不变。
- 该候选仅消除“训练看见留现风险、成交却仍可花尽现金”的训练内语义差异，不把生产 `approved_buying_power`、动态 trader 权重或 Team Gate 倒灌进 RL。其身份、有效模式与共享缩放/留现诊断必须写入 manifest，默认模式缺失时一律回退既有行为。
- 验收先覆盖默认等价、候选保留现金、同一步买入同比例缩放与卖出不变；只有 smoke 显示训练/执行质量存在明确正向方向时，才允许进入同窗双 seed formal challenger。候选失败不得修改默认模式、正式服务端或 incumbent。
- 2026-08-05 trend Seed1 `rl_trend_20260805_153340_11981` 在 smoke 正向后进入冻结同窗 paired policy RAW fair25d，但 challenger/incumbent 费后收益约为 `-18.69%/-7.24%`，MDD 约为 `-23.20%/-14.40%`，Seed1 明确失败，Seed2 不启动，正式默认继续使用 `training_cash_only_v1`。初始结果曾因 incumbent 摘要漏传 `evaluation_target_source` 而错误显示 `formal_current`；只读核验确认两侧各 26 份计划均为 `policy_raw_seat_local`、RAW 适配器均为 `ok`，收益数值未混入 formal。sidecar 已改为两侧来源和执行语义任一不一致即拒绝 winner。该假设在当前窗口关闭，不得原样复跑；只有新市场窗口或不同机制性假设才可重开。

### 3.2B research-only 整手成交投影候选

- `research_lot_floor_projection_candidate_v1` 是针对 2026-10-09 opportunistic smoke 中“现金足够但正向请求低于一手”的单变量执行假设：仅对正向、可交易、请求金额低于一手且现金（含费用）足够的买入请求，把本次执行投影到一手；零目标、无效价格、停牌/涨跌停、现金不足和卖出语义不变。
- 该候选保留 `requested_buy_value` 作为 RL 原始目标金额，并额外留痕投影前后执行金额及 `buy_execution_projection_applied`；汇总中的既有 `fill_ratio_total` 继续保持 `[0,1]` 口径，投影超出原始请求的事实由 `requested_value_total / executed_value_total` 和逐单投影字段解释；不得把投影后的成交金额回写为原始目标，也不得改变 reward 公式、selector、资金仲裁、正式 serving、replay 或生产订单。
- 候选只允许 `training_release_lane=research_only` 的 smoke/diagnostic 入口使用；默认 `training_cash_only_v1` 和任何 formal 入口 fail-closed 回退默认行为。研究产物必须留在隔离 batch/run 目录，不写 registry、latest/history、账户或正式计划。
- 停止标准：若单席小批量出现零目标新增买入、现金约束失效、投影字段与原始请求混淆、或拒单原因改变但无法逐单解释，则停止候选，不进入更大窗口。成交率、有效持仓率、现金使用和拒单原因只能作为执行诊断，不构成盈利或正式晋级证据。
- 2026-10-10 单席同输入/seed/selection、同 `512/256` smoke 对照 `6b1a3c6828e8`（默认）与 `9d60f74b76b6`（投影）：买入请求/成交/整手阻塞分别为 `49/21/28` 与 `36/36/0`，但投影侧 20 笔中 3 笔的执行金额超过原始请求 10 倍，最大 22.74 倍，且成交总额高于原始请求总额。投影改变训练环境及后续动作，不能把成交率或单 episode 盈亏差解释为策略改善。该单变量假设在当前窗口已关闭，候选维持 `not_ready`；正式 schedule、request 与自动消费者均不配置此模式，显式 research-only 入口仅保留旧批次复现能力，不再据此同窗扩跑或正式晋级。隔离产物保持不可变；代码退役需另行完成消费者与历史复现边界核对。
- 2026-10-10 消费者闭包核对确认：正式 `config/training_schedule.json`、task request、receipt、自动 scheduler 和正式模型入口均未配置该候选；现存有效消费者仅为显式 research CLI、runtime 兼容路径及隔离测试。候选代码因此继续保留为旧批次复现兼容面，不得被解释为可用研究假设，也不得接入正式 selector、reward、registry、账户、订单或调度。

### 3.2B.1 research-only 预算感知一手排序候选

- 单变量假设：在复用 `research_lot_floor_projection_candidate_v1` 的一手投影和现金约束时，仅把缩放后仍低于一手的买入请求按一手金额升序处理；已经达到一手的请求继续按原始目标金额优先。目的只是减少预算被高价一手先占用后造成的可避免整手拒单，不改变 selector、reward、正式资金仲裁、订单或账户语义。
- 现有结构已足够承载该假设：沿用 `buy_execution_projection_mode`、同一 `execute_buy_requests`、既有执行诊断和隔离 batch；不新增训练链、账户、registry 或长期比较脚本。新模式为 `research_budget_lot_priority_projection_candidate_v1`，只允许 research-only smoke/diagnostic，formal 入口拒绝。
- 当前确定性反例来自 2026-10-09 stable research trace：现金 50,000 时，按目标金额先买 300502.SZ（一手约 46,501）只成交 1 笔；按一手金额升序先买 603259.SH 与 688041.SH（含手续费合计约 45,314）可成交 2 笔。该反例只证明执行排序损耗，不证明收益改善。
- 验收标准：同一冻结日期、seed、候选池和费用口径下，覆盖低于一手、已达一手、现金不足、零目标和不可交易边界；比较有效成交数、整手阻塞、拒单原因、现金不超支及原始请求/执行金额留痕。任一现金越界、优先级语义漂移、拒单原因无法逐单解释或小批量没有稳定执行改善时停止候选。
- 研究产物必须继续留在隔离 batch/run，不能写正式 registry、latest/history、账户、订单、计划或调度；即使 smoke 的收益指标变化，也不能作为盈利或正式晋级证据。
- 2026-10-19 严格 paired smoke（2026-10-09、seed=42、四席、同 selection reuse、同 64+64 budget、同费用与输入身份）确认 baseline `training_cash_only_v1` 与该候选仅执行模式不同：候选买入 lot blocking 下降，但四席 132 条买入 trace 中有 67 条应用一手投影，其中 24 条的执行金额至少达到原请求 10 倍，最大约 `147.54x`。该结果触发停止标准；候选维持 `not_ready` 并关闭扩跑，不能据此宣称成交、收益或模型能力改善。正式 schedule、request、registry、账户和订单消费者均未接入该模式。
- 已关闭候选的旧 batch 复现仍保留，但必须显式传入 `--allow-retired-research-projection-replay`；普通 research CLI 默认拒绝重新生成，formal、生产训练和晋级始终拒绝。该开关只恢复历史复现能力，不改变候选的 `not_ready` 状态，也不把旧产物变成当前证据。

### 3.2C research-only 一手尺度输入候选

- 单变量假设：以现行 v11 为基线，只增加各 active slot 的 `slot_reference_buy_lot_nav_ratio`，使相同价格形态但不同本金的空仓状态可区分。现有比例字段不表达这一共同尺度，v12 的持仓天数字段也不能改作金额；不叠加 holding_age，不改 action、reward、资金仲裁、订单下限或费用。
- v13 `d1_observation_v13_execution_lot_candidate` 是固定100股参考量的历史候选，既有 manifest、权重与 research override 永远按该语义解释；不得因现行交易规则变化而重算或复用其权重。
- 新候选 v14 `d1_observation_v14_execution_quantity_candidate` 复用同一特征位置与研究环境，但参考股数按共享 `get_buy_quantity_rule(symbol).minimum` 逐标的解析，并将 `BUY_QUANTITY_CONTRACT_VERSION` 纳入契约语义。普通股最低100股，科创板最低200股。它只表示决策日已知 raw close 下的最低申报名义金额 / 当前席位净值，不含费用，不代表次日一定可成交；不使用未来 T+1 价格。
- 2026-11-18 生命周期收敛：v13 仍为四席 research-only candidate；v14 仅对 trend 设为 formal current，并将 v11 登记为该席位的 formal rollback。stable、opportunistic、explorer 继续以 v11 为 formal current，v14 对这些席位仍是 candidate。该映射只决定 trend 后续 formal challenger 的 observation 身份，不替换当前 incumbent，也不写 registry/latest。v14 serving 必须拒绝缺失或与当前实现不一致的 `buy_quantity_contract_version`；paired policy RAW 继续走既有 formal-current 路径，不得用 replay research flag 绕过 schema gate。
- 有效 active slot 在空仓和持仓时均生成尺度；空补位槽继续全零。有效候选缺价、非有限或非正价格/净值、不能以float32表示的比值明确拒绝，不用零伪装可负担；原持仓上下文的空仓零语义保留。训练与 serving 必须调用同一构造函数和请求日价格口径。
- 八槽 observation 为493维，与v12可能同维但语义不同，必须由独立schema、特征名和feature_set_id进入既有兼容签名；不得加载v11/v12权重续训。trend 的现有 v11 incumbent 只按 formal rollback 读取，其他席位仍按各自 v11 current 读取；v13 权重仍只允许隔离研究读取。
- 既有 v14 smoke 只验证输入可辨识性和训练/serving一致性，仍是 research-only 产物，不是无学习 dry-run、paired F25D、晋级证据或收益改善结论。下一次 trend challenger 必须使用新 run identity，沿现有 formal 双 seed 与 recent F25D 链；candidate 与 incumbent 的窗口、selector、账户 seed、费用/滑点、执行语义、PIT、模型和板块参数身份必须一致。首 seed 未通过 canonical recent F25D 不启动 seed2；双 seed 未通过不写 registry/latest，当前 v11 incumbent 保持可服务。PPO 按完整 rollout 采样，实际步数可超过请求预算；以 manifest `stages.*.timesteps` 为实际步数、`timesteps_budget` 为请求预算。
- 2026-10-19 四席 research-only smoke `d1f0d6acb26a`（2026-10-09、seed=42、64+64、同 selection reuse、baseline `training_cash_only_v1`）确认 v13 输入链和研究隔离成立：按资金分配请求计的 stable/trend/opportunistic/explorer 买入成交分别为 `0/53`、`11/71`、`23/47`、`2/76`；动作层买入尝试分别为 `53/71/48/76`，其中 opportunistic 多出的 1 次是 `limit_up_block_buy`。逐单 `projected_buy_value` 均未超过原始 `requested_buy_value`，每步执行总额也未超过该步原始请求预算，投影放大问题未复现。该小批量只证明执行金额边界恢复，不能证明成交机会、收益或模型能力改善；stable 与 explorer 仍有明显整手阻塞，候选继续保持 research-only/collecting，不进入正式晋级。
- 同一批次的严格 PIT 资格目前为 `unavailable`：四席均绑定 `kmeans_transformer_20261018_034022_e8fac2d9_7cb8b028`，其 registry `sample_dates.end=2026-10-16`，晚于该 smoke 的 `as_of_date=2026-10-09`。Docker 复读确认实际逐日 facts 行可截到 10-09，但不能把一个在截止日之后拟合的模型当作历史 PIT 模型；当前 manifest 也没有记录或阻断该模型拟合截止日。因此上述成交统计只能作为执行机制/隔离的暂时诊断，不能作为严格 PIT 的执行证据、训练证据或晋级依据。
- 同一 batch 的逐单归因显示：stable `53/53`、trend `60/71`、opportunistic `25/48`、explorer `74/76` 的买入意图低于一手；opportunistic 另有 1 笔 `limit_up_block_buy`。历史 manifest 对全部标的记录一手为100股；现行共享规则为普通标的最低100股、科创板最低200股。68条科创板买入意图均不足100股，因此按现行规则仍为不足一手。按历史100股规则计算，211条 `lot_size_blocked` 中102条无一手仓位空间、109条同时有仓位空间和现金（四席后者分别14/32/24/39）；按现行规则重算，同一冻结轨迹为106条无仓位空间、105条同时有空间和现金（分别39/32/0/35、14/28/24/39）。该批各步 `allocation_scale=1`；计数使用 `max_position_size=0.4`、逐步净值和关闭动态缩放条件，不是收益证据。归因应区分单票仓位上限和原目标增量，不把现金足够等同于动作可达，也不据此修改 selector、资金、仓位或 reward；后续保持 baseline 执行器，不恢复整手金额放大投影。
- 四席共248次动作层买入尝试中，211次最终为 `lot_size_blocked`、1次为 `limit_up_block_buy`。原 trace 使用历史100股规则；按现行100/200股规则及 trace 中当时可用现金、每笔至少5元佣金重算，159次整手阻塞时现金足够覆盖一手，52次不足。`execute_buy_requests` 对 `lot_size_blocked` 不增加 `invalid_action_count`，所以该批整手阻塞没有进入既有无效动作罚项。历史边界测试和 `RL_MAINLINE_GUIDE` 确认不足一手的未成交只留执行诊断，不计作无效策略动作。将整手阻塞计入 `invalid_action_penalty=0.001` 的旧 trace no-write 反事实为四席约 `0.053/0.060/0.024/0.074`；这不构成改 reward 的依据。涨停前置拒绝已有自身语义，不重复计罚。后续只研究动作/目标仓位表达，保持 reward 和正式执行规则不变。

### 3.3 只读训练快照的本地数据缓存

- Active MarketEnv 只能由 `runtime_data/market_env_daily_facts_last.json` 中经 registry 与模型文件复核的正式 pointer 指定；pointer 缺失、损坏或引用不可用时返回 unavailable，不得以 registry 最新版本或无身份本地模型文件推断 active。历史训练仍使用下方按 `as_of_date` 解析的 PIT 版本，不受此限制。
- RL 训练入口在未显式绑定 MarketEnv 版本时，必须按 `registry.performance_metrics.sample_dates.end <= as_of_date` 选择拟合截止日不晚于运行截止日的最近可用 `market_env` 版本，并把 `pit_registry_as_of_date` 写入运行元数据；不能直接读取 active/latest 代替历史 PIT。版本缺失、模型文件缺失、拟合截止日不可解析或没有合格历史版本时，训练/研究输入明确 `market_env_pit_model_unavailable` 并停止，不使用当前模型或默认值兜底。显式冻结版本由调用方负责身份复读，不能被该解析器静默改绑。该规则只修正输入身份选择，不改变 selector、reward、订单、账户、registry/latest 或晋级门槛。
- 正式训练已绑定 MarketEnv 版本后，若该版本 facts CSV 明确不存在，或有效绑定文件的结束日期不足，可在本次训练进程中复用同一 canonical facts builder，按冻结版本和训练截止日重建内存帧；起始日期覆盖不足、空/损坏文件、版本不符或 PIT fit end 晚于截止日时不得重建，仍 fail-closed。训练输入身份必须记录版本、指数、请求日期范围与内容摘要，双 seed 复核这些身份；不读取 active，不写全局 facts CSV 或 pointer。该恢复只修复可由同一冻结模型确定性重建的派生事实，不改变模型、特征语义、selector、reward、账户、订单、registry/latest 或晋级门槛。
- 批量启动前的 MarketEnv 缓存预检按席使用训练元数据中的显式版本。未指定版本的席位仍按训练截止日解析 PIT 版本。预检分别报告各版本组的落盘覆盖，训练入口负责复核实际有效输入和允许的内存恢复。
- 用现有批次 CLI 手动准备正式近期配对时，如需固定候选席的 MarketEnv 版本，在本次 schedule 副本的席位配置中设置 `market_env_model_version_id`，并通过 `--schedule-path` 读取。批次 `--dry-run` 的缓存就绪只覆盖训练日期口径。实际配对仍以首计划日为时点边界，并核验完整冻结窗口。
- 正式第二 seed 从首轮已保存的训练输入身份读取 MarketEnv 模型版本，显式配置与首轮冲突时提前停止。实际使用的特征和执行事实仍按已有训练输入摘要复核。
- 正式候选训练和显式绑定历史 MarketEnv 版本的 `research_only` 训练，都以统一交易日历判断绑定文件是否仅缺尾段，并沿既有内存重建路径恢复。训练与研究回放复用尾段缺失判定，重建结果按统一交易日历复核请求区间后记录内容摘要。正式 serving 的读取条件保持独立。

- 训练 MarketEnv 有效范围检查复用绑定事实 loader 的原始范围证明：预检与 loader 都 ready、模型版本及请求起止一致、返回帧非空且日期落在请求内时，接受截片后的真实交易日期；不得要求周末或节假日也存在交易行。缺少证明、模型不符、空帧或原始来源首尾不足仍不可用，并输出非 ready 状态及原因；其他来源保持原覆盖规则。此项不证明窗内数据完整性或历史 PIT，不新增日历、数据或晋级例外。
- `SCHEDULER_EXECUTION_LANE=research_iofast` 的统一 RL runtime 必须在读取训练输入前复用 `hold_unified_snapshot_read_lease`，持有至本次训练及评价返回；成功、异常、中断都释放。快照刷新沿用既有 `snapshot_in_use` 返回，不清空活跃读者的数据；刷新已进行时按既有有界等待取得租约，失败不启动训练。普通 scheduler/app 不获取该快照租约，不改变其数据路由。租约只防止本次运行期间原地刷新，不是历史 generation 封存，也不替代双 seed 内容摘要核验。
- 同一 sidecar 的 incumbent/challenger 配对评价也必须在统一执行入口连续持有该租约，涵盖两次 replay 的间隙，独立 completed-run OOS 补评同样适用；不得仅依赖各次 replay 自身的租约。异常、中断或无效请求返回时均释放，不创建新锁体系或改变评价门槛；该范围不包含执行入口之前的请求准备，也不能证明跨运行恢复仍读到同一行情内容。
- RL sidecar 每条 replay lane 的既有 `selection_identity` 须携带该 lane manifest 绑定的 MarketEnv 概率及启用 probe 的帧内容身份，再进入既有 replay fingerprint；日期切片取最早计划日前 `candidate_ohlcv_lookback_days` 至最后计划日，使用实际可用行，不增加覆盖门槛。复用 serving 的版本、开关、概率派生和字段解析，不跟随 active；窗内内容变化须使用新隔离计划根，窗外追加不改变身份。冠军与候选分别绑定自己的版本，不强制两者概率相同。该身份仅修复 RL sidecar 的恢复缓存，不覆盖 raw index/breadth、sector/CYQ 或双 seed 全部评价输入；不得据此宣称完整输入封存。
- 正式 recent F25D 双 seed 在学习前，使用冻结现任 manifest 和准备完成的挑战者观测契约，沿配对回放的同一读口计算双方 MarketEnv 事实摘要。第一轮将摘要交给既有请求的 `bound_market_env`，第二轮在学习前重读并比对第一轮摘要。缺日、缺必需字段或摘要变化按原失败路径收口。
- 第二轮在学习前复用配对回放的选股快照读口，校验首轮回放报告绑定的冻结快照路径、日期、选择器身份及内容摘要。回放仍按原规则读取同一份快照。
- paired RAW sidecar 在首条 replay 前，按双方已冻结 manifest 一次性收集所需 MarketEnv 绑定完整事实帧，同一 `(index,version)` 只读一次。共享的完整事实帧覆盖双方最早需要的日期，每侧仍按自己的日期范围取摘要。仅在需要内存重建时，共享同一版本的消费者须提供同一生成回看长度，以免由读取顺序决定重建内容。摘要与后续同步 serving 共用该批内存内容，每次读取返回副本并继续按原请求检查日期覆盖。任一方预载失败或摘要与请求冲突则不运行任一 replay。首次冻结与回放之间保留摘要，实际帧仅在各自读取期间驻留。结束、异常、中断均恢复原读取范围，不写快照目录或新指针。原模型和 manifest 的身份约束继续适用。
- 双 seed 的 MarketEnv 评价输入沿用每条 replay 实际 request 的既有 `selection_identity.bound_market_env`，以 `policy_raw_compare.bound_market_env.{challenger,incumbent}` 传递；现有单 lane 恢复指纹不足以证明两次评价使用同一内容。每个角色跨 seed 独立比较绑定模型版本、日期范围及实际概率/probe 帧内容，双方角色之间允许使用不同模型；显式 disabled 身份仍须保留，空或缺失不能补认为已冻结。消费者为既有 repeat 资格、共识与最终 registry 门，不另建比较入口。正式 seed2 的 sidecar 请求继承本评价组首 seed 的该身份，重试保留本 request 已有身份；双方预载后、首条 replay 前校验，不一致立即返回，不运行任一 lane。首次研究仍可捕获身份；旧缺证结果只作诊断，不从当前文件补造，新 OOS 补评仍是新评价组。验收为真实生产者到共识的正常、内容变化、disabled、缺证、旧结果、重复和失败重试场景；此补充不证明 raw index/breadth、sector/CYQ 等全部外部观察输入冻结或历史 PIT，不改变 reward、订单和模型。退出条件为旧无身份结果不再参与正式双 seed 资格，历史结果不改写。
- `scheduler_iofast` 的统一行情快照必须保持只读；`LOCAL_UNIFIED_DATA_MANAGER_CACHE_ROOT` 仅把 UnifiedDataManager 的可重建缓存迁到容器可写临时目录。
- paired RAW 同时沿用每条 replay 实际 `selection_identity.sector_calibration`，按 `policy_raw_compare.sector_calibration.{challenger,incumbent}` 传递给既有 repeat 资格、共识与最终 registry 门。同一 lane 的实际板块阈值必须跨 seed 一致，双方 lane 可使用各自参数；显式 unused 保留，缺证、非法值或旧结果不能补认。请求恢复保留首次绑定，seed2继承seed1绑定，在首条 replay 前核对实际值；变化时停止该评价组，不自动换根重算或读取当前值为旧结果补证。该身份只证明消费参数一致，不证明旧模型的历史PIT或盈利能力。
- 该变量未设置时，保持既有 `unified/_cache/unified_data_manager` 默认路径；设置时不得改变数据根、数据读取、特征、action、reward、交易或风控语义。
- 缓存根必须进入数据管理器实例身份，避免同一进程在不同缓存根之间复用错误实例；缓存不落盘为模型或公平比较证据。

### 3.4 单环境静态 observation 取行快路径

- SeatPortfolioEnv 已为每个 symbol 构建内存市场状态矩阵时，训练期 observation 只允许直接读取同一矩阵对应行；不得在每个 environment step 重复复制 DataFrame、重跑技术扩展检查或重组特征名。
- 快路径只在预计算矩阵存在且不启用旧 FundamentalAnalyzer 兼容输入时生效；其他情形必须回退既有通用 observation 构造，避免把基本面拼接或异常降级语义偷换成缓存语义。
- 快路径的验收是与既有通用路径逐元素等价，并保持 observation 维度、action、reward、交易执行、风险规则、训练 seed、manifest/history/latest 与 formal compare 语义不变；它不新增配置、持久化缓存、环境开关或第二条训练链。

### 3.5 单环境正式止损单步结果缓存

- SeatPortfolioEnv 对同一 episode 内相同 `symbol + step + for_trade + avg_cost + current_price` 的正式止损结果只计算一次，供 observation、risk-pressure reward 和 facts-only 执行诊断共同读取；缓存必须在 `reset()` 与 serving live-state 注入时清空。缓存结果不得成为目标仓位上限或替 RL 强制减仓。
- 缓存只复用 TradingPolicy 的确定性只读结果，不缓存跨 step、跨价格、跨成本、跨 episode 或跨策略配置的结果；不得落盘、不得新增开关、不得改变止损阈值、action、reward、订单、风控或正式消费者语义。
- 验收必须证明：相同输入只调用一次正式止损计算；reset 后重新计算；risk-pressure 汇总、reward 和 observation 读取同一事实；模型原始动作、目标仓位和由其生成的订单不被止损缓存改写。

### 3.6 学习阶段最小 step 信息

- 单环境 PPO/A2C 学习阶段的非终局 `step()` 不得重复构造交易、执行摩擦、风险压力和持仓风格的完整诊断 `info`；Stable-Baselines 的 rollout 只消费 observation、reward、done 与超时语义，这些诊断不参与梯度、成交、reward 或 observation。
- `eval` 阶段可复用既有 `step()` 的 facts-only `info`，在 `metrics.eval.reward_step_decomposition` 汇总账户收益、费用、换手、无效动作、风险压力与持仓数惩罚。它只用于定位 reward/执行损耗，不进入 promotion score、不改变 reward、动作、订单、仓位或 registry；字段缺失时必须显式标注，不得以零值伪造历史精确分解。
- `reward_knob_influence_audit` 如以 `profitability_mean` 为锚点，换手和无效动作的汇总代理必须先折算为每个评估 episode 均值；总额仅作追溯，禁止与单 episode 平均收益直接比较。
- 学习环境非终局只返回空 `info`；终局保留 `episode_metrics`，保证训练汇总和早停读数完整。评估、formal-current compare、replay 和生产相关环境继续返回完整 `info`，以保留逐日轨迹、交易和风险诊断。
- 这是学习构造器的固定职责，不暴露为用户配置、调度开关或第二条环境链；不得改变市场数据、action、订单、费用、止损、reward、seed、episode 边界或模型产物。
- 验收必须证明：相同输入/seed/actions 下完整与学习最小模式的 observation、reward、done 和最终 `episode_metrics` 等价；评估路径的逐 step 完整 `info` 保持不变；正式 Docker 回归通过。

### 3.6A research-only 执行可成交性逐单留痕

- `SeatPortfolioEnv.step()` 的买入 trade row 必须保留其已计算的 `current_price`、`trade_date`、`current_position_ratio`（若 step info 提供同一 symbol 的值）、`target_position_ratio`、`requested_buy_value`、`requested_buy_shares`、`buy_lot_value`、`pre_buy_balance` 和 `available_cash_before_request`，用于解释建仓/补仓、整手阻塞、现金不足、可交易性阻塞与实际成交；`requested_buy_shares` 对应原始 `requested_buy_value / current_price`，资金缩放或 research-only 投影后的执行请求由 `projected_buy_value` 表达。尚未进入资金分配的前置拒单将 `available_cash_before_request` 留为 `null`，不得伪造为执行阶段现金；缺少当前仓位映射时保持字段缺失，不补零。这些字段不改变执行结果或 reward。
- 只有 `training_release_lane=research_only` 的 eval 才在既有 `action_diagnostics` 下写入有界 `research_execution_trace`，上限为 4096 行；新生成的 trace 使用 `schema_version=2` 表示 `requested_buy_shares` 为原始请求股数。旧 v1 产物不回写；审计旧 v1 时应从 `requested_buy_value / current_price` 重算该股数。正式 eval、registry、latest/history、账户、订单和调度不消费或写入该 trace。
- trace 缺失或达到上限必须显式标记 `unavailable`/`truncated`，不得用聚合计数补造逐单价格、现金或日期。该留痕只服务执行归因，不构成 selector、资金仲裁、reward 或正式晋级证据。


### 3.7 未来塑形历史实验边界

- 2026-08-07 起，所有 H5/H10/H20/H60、未来峰值、未来回撤及非风险减仓 future-shaping pack 均退出可执行训练入口；历史实验数字只存在于旧 manifest、Git 与带日期 playbook 中，不再由治理主文档维护可执行参数。
- 仍有价值的结论仅用于提出因果的单变量参数假设；不得恢复 `reward_shaping_config`、未来价格读取、pack registry 或 step reward 注入。
- 正式训练只保留逐日 MTM 费后账户 reward、已有因果轻量惩罚和通用 `reward_candidate` 实验身份。


### 3.8 单环境可交易性市场快照复用

- SeatPortfolioEnv 对每个已激活 symbol 复用一行、仅在当前 `step` 内传给既有 `check_tradability_from_snapshot` 的市场快照 DataFrame；每次检查仍以当前行的日期、OHLCV 覆盖该对象，不复用上一个 step 的市场事实或可交易结论。
- 该优化只消除训练环境反复创建一行 DataFrame 与索引的临时对象；停牌 / 涨跌停 SSOT loader、共享可交易性判断函数、日期对齐、订单可否成交、reward、observation 与 formal compare 语义不变，不新增开关、持久化缓存或第二条环境链。
- 验收必须证明：复用前后的快照逐元素相同，跨 step 更新后不遗留旧日期或 OHLCV；原有涨跌停、停牌和训练环境回归测试均通过。真实长训仅在 manifest 的 `steps_per_sec` 上记录收益，不承诺微基准比例直接外推。

### 3.9 formal 候选池日期绑定

- 批量 CLI 与 scheduler 单席叶子在 repeat 计划前共用训练身份构造：显式 research、diagnostic、smoke 或非正式 observation schema 优先保持 `research_only`，禁止 registry 写入和 incumbent continue，并复用既有 batch 隔离运行目录；重试保持同一任务目录，显式隔离目录不重选。正式 schema 的 formal 任务必须声明 `formal_challenger` 和严格 observation 契约，不能因入口漏字段绕过既有 OOS、双 seed 或冻结冠军检查。本约束修正生产者接线，不更改晋级规则，也不为历史 run 补造身份。
  直接调用 runtime 也必须在原 observation 解析后复用同一身份构造；缺省 schema 继续按原解析结果判断，不能自动升级历史 schema。直接调用没有父 batch 时保留原运行根，研究模型仍由既有 run 内 artifact store 隔离，禁止 registry 写入及全局 D1 报告发布；显式当前正式 schema 的 formal/default/regression 调用进入原正式检查。该接线不改写旧 manifest，不改变 observation、训练课程或晋级阈值。
- 批量 CLI 与 scheduler 单席正式叶子任务必须复用同一候选绑定构造：默认绑定训练截止日的 canonical candidate_history，selector 版本从该文件读取，不借 mutable latest 补齐。叶子任务在 repeat 计划前固定训练日期、既有 candidate 路径和 required selector 身份，再由原 runtime alignment 校验；重试沿用原日期和绑定，不因新数据到达而重选。显式候选和逐日快照根仍走既有身份字段，不新增训练入口或晋级规则。
- formal schedule run 默认必须显式绑定 `runtime_data/candidate_history/<as_of_date>_candidate_symbols_by_trader.json` 这一 canonical 历史快照；不得把可变的 `runtime_data/candidate_symbols_by_trader.json` 当作 formal 默认输入。仅当 current selector 已变更、canonical 历史快照无法代表本轮公平窗口时，允许通过 CLI 显式绑定批次只读的 current-selector 候选快照；该快照不得覆盖 canonical history，必须带来源快照、批次和 selector 版本留痕。
- 显式 current-selector 候选快照允许直接复用冻结的 `*_stock_selection_by_trader.json`：训练池只读取对应 trader 的 `selected_symbols`，并以顶层 `as_of_date / stock_selector_version_id` 作为日期和版本事实。它不是新的候选生成器，也不得把分数、Team Gate、资金或订单结果倒灌进 RL；快照缺少该 trader、日期、版本或 `selected_symbols` 时必须 fail-closed，不得静默退回 canonical `candidate_history`。该适配解决的是“训练实际看到的候选集合”与 serving selector TopK 一致性；训练策略的首次正式替换须经合格 recent F25D 和双 seed 共识，训练后 OOS 用于晋级后监测/回退。
- 显式 current-selector 绑定也允许用于 `smoke`，用途仅为验证“训练候选输入、日期和 selector 指纹”确已贯通，并将事实写入 manifest；未显式绑定时，`smoke` / research-only 入口若存在同日 canonical `candidate_history`，会自动绑定该只读快照，避免隔离运行目录为空导致接线假失败。训练内核强制 `smoke => registry_write_enabled=false`；smoke 不执行 formal-reference sidecar、不生成晋级证据、不写 registry，不能因输入校验通过而误读为 formal challenger。
- 当命令同时提供显式候选快照、预期 selector 版本和逐日冻结快照根时，正式训练 preflight 中发现的 `reports/trader_plans` 历史输入落后只能作为只读审计提示；不得为了消除提示而重写 scheduler-owned 正式历史计划，也不得因此阻止该冻结输入的 challenger。缺少任一身份字段时不适用此例外，仍按原有正式计划一致性规则处理。
- 正式 current-selector challenger 必须把显式候选快照、预期 selector 版本和逐日冻结快照根作为不可拆分的输入三元组；正式训练 preflight 必须在特征加载和训练前复用同一 formal-reference resolver，只读验证最近 25 个评价交易日及 1 个前置交易日的文件、日期、selector 身份与逐席模型路径。任一字段缺失、覆盖不完整、身份漂移或校验异常均须 fail-closed；不得在训练后才发现，也不得从其他候选目录静默猜测或重建评价 root。smoke 不执行该 RAW sidecar 门禁。
  CLI 的提前检查与训练 runtime 复用同一只读校验；scheduler 单席显式绑定也必须在特征准备前执行，不能依赖训练后 sidecar 才拒绝。默认 canonical 绑定及非 formal 研究不因本检查增加三元组要求。
- 显式候选快照包含逐 trader selector 模型路径时，formal-reference 无论直接复用还是在 run 隔离目录重建逐日快照，都必须把同一份逐 trader 路径映射带入 paired 身份门禁；不得因重建分支漏传映射而退化为聚合 selector 版本比较，避免单席 selector 更新误伤其他席位的公平证据。
- 训练 manifest 的 `selector_replay_identity` 必须同时冻结 selector 版本与完整配置、selector manifest 内容摘要、四席 LGBM 模型内容摘要，以及候选生成版本、完整配置和配置摘要；OOS sidecar 必须优先复用该 run 身份，缺任一关键内容时继续 fail-closed，不得用当前 registry、当前候选生成配置或新模型路径补齐旧 run。该身份覆盖 selector/LGBM 主路径；若未另外封存 style-fit shadow 模型内容身份，只能称为主 selector replay，不能宣称完整 style-fit 历史重放。
- paired RAW 的 lane snapshot 在既有适配边界将上述文件身份的 `relative_path / sha256` 转为 replay 消费的 `path / content_digest`，保留冻结的内容与大小，不重读 live 文件或 registry 来替换摘要；沿 canonical snapshot 同时提供一致的 `model_paths / model_path_by_trader`，让原消费者逐席核对模型。完整身份必须能被原 replay 校验消费；缺失或非法身份仍不可用。此转换不改变 selector 或模型本身，不补造旧 run 证据。
- 隔离回放请求必须先选择冻结或当前 selector 身份，再以同一份 MarketEnv 绑定生成 `runtime_inputs` 及摘要；完整冻结身份不得依赖当前 registry 可用性，也不得先按当前配置生成摘要后覆盖 selector 字段。执行入口、计划生成后和评价封存前必须复核 selector/RL 的模型、manifest 和 metadata 实际文件与冻结内容身份一致，缺失或漂移不得形成有效比较证据；检查必须覆盖 resume 和 prepare-only。实际 serving registry 的内容、模型及 metadata 路径、manifest、签名与 run 必须和冻结身份一致，并遵守 persistence factory 的环境覆盖优先级；身份失败须撤销比较资格，历史 reference reader 不得重新接受失败报告。serving bundle 缓存必须绑定实际模型、registry、manifest 和加载 metadata 内容，不能仅凭路径、大小和时间戳复用旧模型。
- 板块特征按决策日读取不晚于该日的索引及成分快照。一次准备区间时，索引与成分使用同一个已有 member_date 锚点。逐日选股回放输入回执冻结同一选版规则命中的文件及摘要，快盘租约内前后复核。无合格版本沿现有缺失语义处理。按日期选版不补造实际发布时间，历史发布证据仍按原资料认定。
- 训练 runtime 的 formal pre-training guard 必须在启动特征加载、训练或生成候选产物前核对：输入快照的内嵌 `request.as_of_date` 必须等于训练 `as_of_date`；若使用显式 current-selector 快照，其内嵌 selector 版本还必须等于命令声明的预期版本。任一条件不满足必须 fail-closed，并说明缺失或错配事实；外层 dry-run、诊断和受父进程保护的 child 不另建重复硬门。
- runtime 保留同一 formal 对齐校验作为纵深防御，防止直接调用训练内核或将来入口漏接 preflight；已有 post-training formal sidecar 日期校验继续保留，不得以此取代前置阻断。
- 本约束把 canonical 默认候选池收紧到 formal、research 和 smoke 的同日输入：只要同日 `candidate_history` 存在，入口必须绑定它；命令或 metadata 给出明确 `as_of_date` 时，实际读取的 candidate snapshot 必须与该日期严格相等。较新、较旧、缺失或无法读取的 snapshot 都必须在训练前 fail-closed，不能把 mutable latest、全市场 `universe` 或随机 sampled fallback 当作候选池；若要使用当前 selector，必须显式绑定同日快照或复用同日 selection artifact。缺少同日 canonical 快照时，research / smoke 返回 `research_candidate_snapshot_not_ready`，先补齐输入再训练。解析出 `candidate_symbols_snapshot_v1` 时，stage1 broad pool 必须在该席完整候选序列内按原顺序加载，跳过缺失、空或短于训练最低行数的标的，并向后补至 `max_broad_symbols` 上限；不得因单个短历史标的整池失败，也不得回到全市场 `universe` 随机补位。stage2 fine pool 继续按候选池和既有 fine policy 加载。research / smoke 一旦显式声明 current-selector 绑定，也必须校验同日和 selector 版本，但只用于输入真实性验证；显式 `formal_selector_snapshot_selected_symbols_v1` 和复用 selection artifact 都以已冻结的固定标的身份为准，继续保持逐标的数据完整性 fail-closed，禁止用候选后排替换，并在 formal compare 前要求其 `as_of_date` 同日。
  - research-only 的 RL 模型文件必须落在本次 study / trial 的运行目录内；其 `model_artifact_store_base_dir` 必须同时留在 run manifest 与 formal sidecar registry override。paired lane 的模型及 metadata 内容身份必须读取与隔离 serving 相同的显式 base；显式目录缺文件时保留 missing，不得借正式目录或历史快照中同名 artifact 补证。incumbent 显式 base 同样适用；未声明 base 时保留既有正式目录和历史快照定位。仅 sidecar 的隔离 serving 可读取研究路径，正式 serving / registry / latest 不得引用研究模型目录。

### 3.10 单环境可交易性结果缓存

- SeatPortfolioEnv 在同一 episode 内，对完全相同的 `symbol + step + side + for_trade` 复用既有可交易性判断结果；缓存命中返回值副本，避免消费者修改缓存事实。
- 缓存必须在 `reset()` 时清空，不得跨 episode、不同市场日期、不同方向或不同交易语义复用；它只复用已有正式可交易性 SSOT 的确定性只读结果，不得改变停牌、涨跌停、T+1、订单、reward、observation 或 formal compare 语义。
- 不新增配置、开关、持久化目录或第二条训练链。验收必须证明固定 action / seed 下缓存前后的 observation、reward、done、成交与 episode 指标等价，并用真实 run 的 `steps_per_sec` 留痕收益。

### 3.11 学习环境基础风险快照

- 仅 `_build_learning_env` 构造的训练环境在启动学习前冻结一次基础风险参数、运行状态与派生风险元数据；同一 run 内后续 symbol view 直接复用该只读快照，不再重复调用 `RiskManager.get_trader_risk_params` 或重建相同元数据。
- run 编排在构造首个环境前只读取一次 RiskManager 的有效基础配置，连同实际 paper 覆盖诊断和内容摘要留在 manifest 的 `training_risk_config_snapshot`；stage1、stage2、vector worker 和训练后诊断经原环境工厂注入该完整配置，各自创建独立 RiskManager，不再在阶段之间自动重读 paper_active。这保留首次读取的有效值和原 trader override 优先级，不把 paper 配置晋升为正式配置。显式空配置须拒绝，不能回退 live；单独 serving、未绑定的独立研究环境保留原调用。该输入快照不等于历史 PIT 或已绑定正式 paired RAW。
- formal 确认 seed 在首环境前继承 seed1 lineage 中的训练风险快照，不重新读取当前 paper_active；schema、完整有效配置和内容 SHA256 纳入既有 `selection_identity`，来源路径、时间及 paper 诊断不参与身份。双 seed 比较与最终 registry 门分别验证两份快照完整且一致；缺少旧训练快照不得用当前配置补填，也不得仅凭两份空身份相等追认。训练配置身份与 paired RAW 共同比较环境仍各自记录，不要求 incumbent 历史训练配置与新 challenger 相同。
- 正式 recent F25D 首轮从训练启动时的基础 RiskManager 快照取得两侧共同的回放配置，记录在已有配对请求中。第二轮沿已验的首轮回放身份继承。交易员专属参数仍由各自环境按原入口解析。
- 上述学习环境内的派生状态快照不包含价格、均价、持仓、日期、asset-specific risk、可交易性或 TradingPolicy 止损结论；这些仍按每一步既有路径计算。评估环境不触发学习快照，仍动态计算状态，但同 run 的基础配置使用已绑定输入；`rl_serving_runtime` 保持原读取语义。
- 不新增用户配置、调度开关、持久化目录或第二环境实现。验收必须证明固定 seed / action 下学习环境冻结前后的 observation、reward、done、成交与 episode 指标等价；serving 构造不具备该快照；真实长训只以 manifest `steps_per_sec` 记录实际收益。

### 3.12 学习环境 market-env 标签快照

- 仅 `_build_learning_env` 构造的训练环境在启动学习前，从已加载且在本 run 内只读的训练行情 DataFrame 预计算每一行的离散 `market_env` 标签；后续风险信号和风险压力仍按当前 step、原有窗口偏移与边界裁剪读取对应标签，不再重复执行 DataFrame 行访问与概率比较。
- 快照只包含由训练输入行静态推导的标签；不包含价格、均价、持仓、日期、止损结论、可交易性、订单或 reward。评估环境、formal-current replay 和 `rl_serving_runtime` 不触发该快照，继续保持既有运行时读取语义。
- 不新增用户配置、调度开关、持久化目录或第二环境实现。验收必须证明固定 seed / action 下快照前后的 observation、reward、done、info 与 episode 指标逐元素等价；真实长训只以 manifest `steps_per_sec` 记录实际收益。

### 3.13 学习环境可交易性事实快路径

- 仅 `_build_learning_env` 构造的训练环境，可将已经由本 run 的只读 OHLCV 行确定的 `symbol / bar_date / open / high / low / close / volume` 作为单行事实对象传给正式 `check_tradability_from_snapshot`。该函数必须继续是停牌、成交日对齐、涨跌停与 `volume<=0` 判断的唯一业务规则；DataFrame 消费者继续使用既有接口并收敛到同一判断核心。
- 该快路径只消除每个 step 为单个 symbol 重复构造和读取 pandas 单行 DataFrame 的临时对象；不得缓存跨 step、跨日期、跨方向或跨 episode 的可交易性结论。停牌 / 涨跌停快照仍按当前交易日读取，T+1、订单、reward、observation、风险信号与 policy RAW compare 执行语义不变。
- 不新增用户配置、调度开关、持久化目录或第二条可交易性主链。验收必须覆盖 DataFrame 与事实对象在正常、缺 bar、日期不对齐、停牌、无量、涨停买入和跌停卖出下的完全相同结果，并证明固定 seed / action 下训练环境的 observation、reward、done、info、成交与 episode 指标等价；只有真实 8 席位无写基准的 `steps_per_sec` 有可重复改善时才保留。

### 3.14 近期 F25D 晋级与晋级后监测

本节现行规则补充（2026-11-03）：用户选择 recent F25D 作为及时适应性首次晋级依据。评价窗口可与候选训练数据相交；相交必须如实记录为 `research_current_overlap`，不得称为独立 OOS。freshness 以运行开始时单独冻结的 `recent_fair25d_preflight.latest_complete_trade_date` 计算，不复用受训练 cutoff 限制的训练输入预检日期；完整 25 日窗口末日最多滞后 3 个交易日。

- challenger 训练 `as_of_date` 与 fair25d 窗口重叠时，结果继续留痕为 `research_current_overlap`。当且仅当该评价明确声明为 recent F25D 并通过独立 freshness、单候选和全部身份检查时，可用于近期适应性晋级；不能称为独立泛化证据。
- 正式 registry 首次晋级只接受同一冻结 selector、账户、费用/滑点、执行约束和模型身份下的 paired policy RAW recent F25D，并须满足三交易日 freshness、预注册单候选和双 seed 共识；训练后 OOS 用于晋级后监测与回退，不是首次晋级前置条件。折点结果一旦被用于改参数，该折降级为研究诊断，不得继续作为晋级证据。
- 两个独立 seed 用同一冻结 incumbent、selector、账户、费用和窗口作 paired RAW 比较；每个 seed 都须独立达到最小费后增量与既有安全边界。显式恢复第二 seed 时，首轮原请求与报告中的双方 MarketEnv 事实身份须一致。双 seed 用来降低随机赢家风险，但不消除同窗过拟合、重复试选风险，也不证明未来收益。缺 freshness、身份或其他证据不合格时，保留 incumbent，不写 registry。
  - 正式首轮在学习前冻结评价费用，写入该轮初始 manifest。配对请求使用同一份费用。若已存在的请求费用不同，保留原请求并停止该次比较。第二轮沿既有入口继承已验的首轮费用。
  - 请求已冻结费用时，paired RAW 比较读取两侧本次回放的评分文件，并核对其中的佣金、滑点及费用模型 ID。任一侧费用字段缺失或与请求不符，比较以 `policy_raw_scorecard_cost_model_snapshot_mismatch` 结束，保留原文件供追溯。
- 时间字段缺失、窗口、selector、账户、模型身份或 RAW 决策轨迹缺失仍必须拒绝报告。不得伪造训练后行情，也不要求每个辅助指标同时改善；主目标是费后相对收益。PIT/身份/账户/数据完整性是当前明确安全底线；绝对风险、尾部损失、成本和流动性只有在已有风险预算或执行契约提供可验证上限时才可作为硬阻断，否则只能作诊断，不能假称已实现。
- paired policy RAW 的 `turnover_cost_ratio` 只从实际回放 `execution_diagnostics.cost.fees_total / final_value` 计算；缺失或非法费用事实时该诊断为 unavailable，不得由 `turnover` 推成零成本。该字段是费用诊断，不改变 RAW 主比较使用已扣执行成本 `total_return` 的资格和赢家规则。
- `25d` 是近期配对比较长度，不是稳定盈利证明；`10d` 仅作适应性/严重反例诊断。recent F25D 描述截至冻结成熟日的近期适应性，候选可能已在同一窗口训练；因此它不能证明未见市场泛化或未来持续有效。双 seed 减少单次随机初始化赢家风险，但不能消除同窗拟合偏差。晋级后 OOS 用于发现退化并支持回退判断，当前不据此声称自动回退已经实现。

- 训练后 OOS 资格必须绑定当前模型的实际训练截止日和同一 `policy_raw_compare` 的实际起止日；recent lane 必须绑定运行开始时成功 preflight 的最新成熟日、评价末日、统一交易日历和不超过 3 个交易日 lag；任何 scope 字符串本身不能建立资格。seed1 确认资格、双 seed 共识与最终 registry 门复用同一日期解析，缺失、错接或不同嵌套资格冲突均不授予正式资格，不从当前文件补造历史。最终许可只认唯一的 `policy_raw_fairness_qualification` canonical 节点；摘要、seed1 确认、双 seed 和最终登记均保留 selector、覆盖率、PIT、身份及风险限制。两个 RAW lane 分别校验各自 scope，formal/downstream 诊断不替代独立 RAW 资格。研究指标和 overlap 诊断继续保留，不新增第二条训练或回放主链。

### 3.15 席位环境单步时间语义

- 唯一步进语义为 `observation T close -> T+1 open 成交并扣费 -> T+1 close 估值与 observation`；成交、估值、reward、持仓批次和成交后视图必须引用同一 T+1 交易日，不得把 T+1 close 当成交价、跳过首个可成交日或重复末日。T+1 开盘缺失时不得用收盘价伪造成交，已有持仓估值保守沿用最近已知收盘价。
- 新训练 manifest 的 compatibility signature 必须记录当前步进语义、有效 reward 参数摘要及实际 projection 语义；只有 bucketed action 才记录已有桶边界摘要。使用 `selector_daily_held_first_v1` 时还必须记录 `stage2_candidate_scope_semantics=pit_daily_union_v1`。旧冠军不受 serving 影响，仍可作为 paired policy RAW 对照，但缺少这些身份字段或跨语义时必须 scratch，禁止静默 continuation。
- 本修复不改变 observation/action shape、selector、reward 公式、正式交易链或 calendar ffill；验收只用确定性日期轨迹、T+1 批次和 episode 全覆盖证明状态机正确，再决定是否恢复 challenger。

### 3.16 stage2 每日候选投影

- 默认 `episode_static_v1` 保持历史训练行为。`selector_daily_held_first_v1` 只允许作为 stage2 近期适配实验：stage1 仍使用同一固定候选快照内的静态槽位；若同日 candidate snapshot 缺失，入口必须先补齐快照并 fail-closed，不得 sampled fallback。stage2 每个决策日只复用 canonical 历史中该日当时可知且已完成血缘校验的 selector 排名；已有持仓按存续 purchase lot 最早买入日、同日按 symbol 排序，其后按当日排名补满剩余槽位，与正式 serving 的候选投影职责一致。不得把 binding/as-of 终点快照的 `selected_symbols` 当成逐日历史输入或存活过滤器。
- 术语映射：这里的“静态”只指同一训练链 stage1 使用固定候选槽位；“动态”只指同一训练链 stage2 按决策日替换候选，二者不是两套模型、环境或训练入口。
- 该模式必须读取 canonical `runtime_data/stock_selection_history` 中每个决策日当时真实可得的 selector 排名，按实际市场日历和近期窗口精确推导 `required_state_dates / required_trade_dates`。逐日 selector 版本、模型和已正式签出的 `v2_float_aligned / selector_score_return_blend_v1` schema 可以随历史事实变化，但每一天都必须按快照里的 selector 版本和 trader 模型路径闭合 registry/manifest 血缘，且模型数据截止日不得晚于该决策日。缺日、血缘冲突、未来泄漏、日期轴错位、候选不足或任何已持仓股票可能被移出 active slots 时 fail-closed，不得退回随机候选或冻结 current-selector 根。
- stage2 fine 数据域必须取 required state dates 的逐日 TopK，按“日期升序、日内排名”去重形成有序并集；不得用 binding/as-of 终点快照的 `selected_symbols` 做存活过滤。复用 selection artifact 时，仍必须比较其候选快照与 binding 快照中当前 trader 的有序 `selected_symbols`，不一致即拒绝；该比较只防止两份终点候选身份混用，不得成为逐日并集过滤器。`formal_candidate_snapshot_binding.source_snapshot_root` 继续只服务冻结 current-selector 的 paired RAW，不参与 stage2 PIT 训练。最后训练信号日不等于标签已知日，禁止用它证明无未来泄漏。
- 该模式不新增环境、selector、reward pack 或持久化产物，不把 selector 分数输入 RL，也不改变 observation、reward、PPO、正式 serving、账户或 paired policy RAW。manifest 必须记录逐日输入根、版本、精确日期覆盖、内容摘要、`terminal_snapshot_pool_used=false` 及 `stage1/stage2` 的有效策略。
- `selector_daily_held_first_v1` 的训练后 eval 必须复用本 run 已验证的 stage2 `ranked_symbols_by_date` 与同一 `fine_map_effective` 候选并集，按 `fixed_zero_v1` 只执行一条任务一致历史轨迹。逐日排名日期、候选有序并集或行情 map 与 stage2 validation/data scope 不一致时必须 fail-closed，不得回退静态 holdout、随机候选或终点 current-selector。
- `selection_symbols.json` 中的 `holdout_symbols` 只表示 stage1 `broad_symbols` 的 seeded ratio split；动态 stage2 若再次使用其中股票，该字段不得解释为两阶段全局股票留出、独立泛化样本或 OOS。真正的全模型独立性只能由未进入任何训练阶段的全局股票留出或时间 OOS 另行证明，且不得静默新增第二套晋级契约。
- 该任务一致 eval 固定为训练内 `task_aligned_dynamic_single_trajectory_v1` 诊断：`authority=diagnostic_only`、`in_sample_task_aligned=true`、`is_oos=false`、`promotion_eligible=false`。这些语义必须随 `metrics.eval` 进入批次结果并由常用汇总显式展示，禁止只留在 manifest 后让读板把训练内收益误读为 OOS。requested episode 大于 1 时 effective 仍必须收敛为 1；每个 static long/recent/window 切片的 requested/effective 必须局部计算，最终 manifest 只采用主 long eval 口径，禁止后续切片覆盖。`recent` 结果只允许作为同一动态轨迹的兼容别名，旧 long/recent/window sweep 不得对同一动态轨迹重复运行或包装成独立样本、训练充分性证据、OOS 或晋级证据。
- `episode_static_v1` 及旧 symbol holdout/window sweep 保持原诊断语义和既有行为，不受上述动态模式影响。smoke 只验证接线、数值与持仓连续性；只有同一冻结 incumbent 的 seed1 paired policy RAW 胜出才运行 seed2，两 seed 均胜才允许晋级；失败后保持现有冠军，不以任何训练内 eval 替代 RAW 结果。
- 动态 stage2 的 `task_aligned_dynamic_single_trajectory_v1` 即使诊断收益或动作摘要较好，也只能作为 `diagnostic_only` 事实；它不得启动 seed2、registry write 或 serving 更新。任何诊断异常都必须沿现有 RAW/manifest 失败路径留痕，不能把训练内结果升级为正式评估证据。
- 模型保存沿用现有 artifact store，不新增发布链：初次保存必须是 `provisional_fail_closed`；policy RAW request 缺失、未执行、未 ready 或证据不完整时，`promotion_decision` 与 artifact gate 必须保持 `keep_incumbent/false`。learning-fields shadow 成功且 completed manifest 已落盘后，才可将同一 artifact 更新为 `final`。paired policy RAW sidecar 只能在 completed manifest 与 final artifact 已可供隔离候选 serving 严格读取后执行；不得通过放宽 serving 校验解决时序问题。sidecar 仍复用既有 request/executor，结果回写同一 manifest 与 artifact metadata 后，registry gate 才可运行；失败或回写异常均保持 incumbent，禁止 seed2 与 registry 发布。registry/正式 serving 发布是最后原子提交点。历史失败结果不得覆盖，同输入重检必须使用独立 recheck 目录并冻结 artifact、incumbent、selector、账户、窗口和输入摘要。失败 run 的 artifact 必须标记 `failed_run_ineligible`，fallback 优先只接受 `final + completed manifest + artifact identity match`。对契约上线前的 legacy artifact，仅当未写入非 final 状态、manifest 为 completed 且 manifest 中 artifact identity 与候选完全一致时，保留兼容恢复；显式 `failed_run_ineligible` 或其他非 final 状态仍 fail-closed。

## 4）吸收范围

- 本文已吸收并替代：
  - RL 训练参数治理
  - RL 训练归因与报告治理
  - 手工正式训练兼容外壳 howto
  - 核心训练加速规范
  - shadow reset / self-bootstrap 诊断
  - 指标扩展与成本对齐说明
  - trader 角色契约与去同质化说明
  - RL 组合级训练 backlog
  - RL 奖励函数演进归档

## 5）追溯说明

- 被吸收文档中的操作细节、单次例子和阶段说明，不再分别保留为阅读入口。
- 真要追历史，优先看 Git 历史、runtime 训练证据和正式契约，而不是回到多篇分散 howto。

## 6）RL 训练家族清单（当前正式口径）

- 目标：
  - 把当前项目里到底有哪些 RL 训练/诊断入口、各自多久跑一次、业务上为什么保留，收口成一张稳定清单。
- 为什么要做：
  - 如果正式训练、研究训练、诊断训练混着理解，最直接的后果就是误跑、撞资源、把研究入口误当正式主线。
- 做完如何判断有没有用：
  - 后续协作者只看本节，就能回答"这是不是正式训练""会不会写正式冠军链""应该放哪个容器跑""是否有固定周期"。

### 6.1 正式业务训练（长期保留）

- 1）正式 schedule 训练 `baseline`（默认自动周训已暂停）
  - 入口：`tools/run_rl_training_from_schedule.py`
  - 周期：默认不自动跑；当前 `config/training_schedule.json` 的 4 个正式 trader 保留参数配方但固定 `enabled=false`
  - 正式身份：是
  - 是否允许写正式冠军链：允许
  - 推荐容器：`scheduler_iofast`
  - 当前业务意义：
    - 保留可复用的正式训练参数基线；
    - 需要人工明确发起时，仍按统一冠军替换门决定是否刷新 incumbent（当前正式冠军）链。
  - 当前默认优化口径：四席均为 `optimization_lane=baseline`，不配置 `optimization_pack_id` 或 `reward_shaping_config`；原 pack 中仍有效的 PPO 超参数已显式写回同一 `training_schedule.json`。
  - 人话：
    - 正式训练仍只有一条主线，但默认不再每周自动训练；4 个 trader 统一使用 `causal_daily_mtm_net_fee_cash_accounted_v4`，按 T+1 开盘成交、费用进入现金、T+1 收盘计价账户净值并包含持仓浮盈浮亏，保留 RL 原始目标仓位接受 reward 与 RAW 评价，不再读取 future-shaping reward pack。A 股一手舍入导致的买入未成交只保留执行诊断，不增加无效动作惩罚；真实无效请求仍按原系数处罚。
  - 当前窗口口径：
    - `window_days=80`
    - `recent_adaptation_window_days=45`（20 行 observation warmup + 25 个真实决策步）；省略该字段时，运行时与 schedule 预检均默认取 45 行，并沿用总窗口和最小样本钳制，不能静默退回 30 行。显式研究覆盖仍按其真实窗口解释。
    - 对外简化为 `80+45+25`，三个数字的单位不同：`window_days=80` 是 OHLCV loader 截止日前 80 个自然日的取数范围；`recent_adaptation_window_days=45` 是该数据最后 45 行课程（20 行 observation warmup + 25 个决策步）；F25D 是 25 个交易日的同窗比较。实际可用行数和日历对齐仍须在本轮数据预检确认，不能把 80 自然日写成 80 个交易日。
    - `current_market_window_days=30` 仅作为旧 manifest、运行时和最小样本兼容字段保留，不再视为独立训练阶段、调度周期或晋级窗口。
    - `window_size=20`
    - `min_rows_required=30`
    - 静态篮子训练（`episode_static_v1 / step_cyclic_v1`）保留统一市场日历与各票上市前的缺失值，不再因全池最晚上市日截短其他股票历史；禁止 backward fill。每回合以活跃篮子最晚的首有效正 OHLC 行作为预热起点下界，至少保留20行观察及后续执行日，执行终点仍为共同日历末端；这只收口上市前缺失，不证明原始行情内部无坏值。短历史篮子实际不足25步时不得声称满足45行课程。随机起点只在合法区间取样；无足够预热及后续执行日时拒绝训练回合。
    - 该准备行为版本为 `market_calendar_active_basket_warmup_v2`，复用 `training_market_calendar`、有效帧摘要与模型兼容签名留痕，拒绝把旧准备行为的seed恢复或续训当作同源。正式serving仍沿用原共同起点/no-backfill语义；动态 `selector_daily_held_first_v1` 保持原严格全池对齐，不能将静态篮子合法起点套用到每日换票。观察维度、reward与T close/T+1 open执行时点均不因此改变。
    - 缺少新日历签名的旧正式冠军仅沿既有执行契约迁移分支作为paired比较基线，新候选从scratch开始；观察/动作等其他不兼容仍拒绝，不能借迁移续训。有效帧摘要契约升级也隔离旧动态模式恢复，不能回填旧身份。serving/shadow可显式以 `observation_only` 重置仅有预热的输入，该模式不允许step执行；训练不得用它绕过执行窗口要求。
  - 课程缩窗纪律：
    - 当前正式读法应统一理解为：训练课程是 `80+45` 两阶段，F25D 是单独的 25 交易日比较窗口；单位以本节 loader/课程说明为准，30 日字段只承担兼容/最小样本职责。
    - 新代码和新文档不得围绕 `current_market_window_days` 新增调度、晋级或报告逻辑；物理删除需另行完成全消费者迁移。
    - 若要缩短课程，近期适应窗口必须大于 `window_size`，且必须保留 20 行 observation warmup 与 25 个真实决策步的最低语义。
    - H5/H10/H20/H60 成熟性只属于离线后验分析；训练环境不再读取未来 horizon。后验分析必须按真实成熟日拒绝缺失，不得把片段末日夹值当作成熟结果，也不得把后验值回灌 RL 决策闭环。
  - 当前默认训练量：
    - `stage1_timesteps=400000`
    - `stage2_timesteps=160000`
    - `formal_repeat_runs=2`
    - formal repeat 的第 2 轮只允许复用第 1 轮已固定的候选池身份；不得加载第 1 轮 challenger 的模型权重。调度层只可传递 `selection_artifact_path / selection_reuse_run_id`，不得写入 `force_continue_*`。两个 seed 必须从同一个训练开始时已登记的 incumbent 起步，且不得彼此串接。
  - 训练起点默认 `fixed_zero_v1`。`seeded_random_start_v1` 只允许 stage1 research-only 诊断，至少保留 25 个剩余交易步，stage2 与训练后 eval 仍固定起点，且禁止 registry write；它是同一窗口内的起点状态增广，不是独立市场轨迹或新增数据。既有 `episode_start_sampling` 对所有策略统一记录 stage1/stage2 的实际 episode 数、环境最大轨迹长度和唯一开始步；默认固定起点也必须留痕，避免把大量 timesteps 误读为同等数量的独立市场经验。正式 manifest/history 只保存聚合事实，不复制逐 episode 起点明细；run 级 registry 请求与提交事实分别只看 `registry_write_enabled` 和 `registry_write_applied`。
  - `seed` 是 canonical run seed，继续控制 selection、数据采样、训练/评估环境，并在无研究覆盖时同时控制算法，保持既有 formal 行为不变。只有显式 research-only 拆因实验可以设置不同的 `research_algorithm_seed` 专门控制算法初始化、随机 rollout action 与 minibatch shuffle；该能力必须同时满足 `registry_write_enabled=false / disable_incumbent_continue=true / selection_mode=reused_artifact`，否则 fail-closed。stage1/stage2 环境仍分别使用 `seed` 与 `seed+7`；因 Stable-Baselines3 构造算法时会重播绑定环境 seed，runtime 必须在 learn 前恢复 canonical 环境 seed。manifest 必须在 `training_seed_contract` 留存 run、算法、环境和两阶段 seed、解耦状态与 `promotion_eligible=false`，不得把实际 seed 写入模型兼容签名。
  - 上述拆因实验必须把裁剪后的 broad/fine 实际训练 DataFrame 做全内容 digest，至少覆盖 symbol、index、columns、dtype 与 values；还必须对 stage1/stage2 每个环境实际 reset 得到的逐 episode 槽位序列做聚合 digest。每次训练后评估在 `run_eval_once` 完成真实输入选择后，复用同一 digest 方法把含 observation warmup 的完整 DataFrame 身份记录在该次返回 metrics 的 `prepared_training_data_identity`；long、recent、窗口评估各自保留自己的输入摘要，task-aligned 评估按实际完整 fine map 记录，不写全局 meta、不复制快照、不回填旧 manifest。该身份仅供只读复核，缺少旧摘要不构成后续训练门禁。两臂的 selection artifact、数据 digest、槽位 schedule digest、窗口、预算、reward、observation、动作、账户、费用与执行语义必须一致，唯一因果变量只能是算法 `seed`。任一身份不一致则实验无效；正式 manifest 只保留 digest 与聚合计数，不复制完整数据或逐 episode 明细。
  - 人话：
    - 这是正式 schedule 参数基线，不再是每周自动给冠军续训/重训的固定任务；需要训练时必须明确启动，且不能和诊断入口混用。

- 2）手工正式训练入口（显式专项训练，不是第二条训练主链）
  - 入口：`tools/run_rl_manual_compat_training.py`
  - 周期：手动临时执行
  - 正式身份：是（手工兼容外壳，不是第二条正式训练主链）
  - 是否允许写正式冠军链：允许，但仍要走正式 compare / promotion / registry gate
  - 推荐容器：`scheduler_iofast`
  - 当前业务意义：
    - observation 升级后补强；
    - 长期未晋升后的人工加练；
    - 首轮或专项强化训练。
  - 当前默认训练量与训练方式：
    - `stage1_timesteps=1000000`
    - `stage2_timesteps=400000`
    - `formal_repeat_runs=2`
    - 单 seed 仅允许显式诊断，且必须 `registry_write_enabled=false`，不得形成正式晋级证据
    - 默认 `disable_incumbent_continue=true`
    - 默认 `disable_shadow_reset=true`
    - 如需续训 incumbent，必须显式手动打开
  - 版本纪律：
    - 若 RL 输入刚完成调整，先生成新的正式 observation 版本，再训练该版本对应的首批正式冠军；
    - 旧 observation 冠军不得继续表述成"最新版正式冠军"。
  - 当前窗口口径：
    - 默认复用正式 `config/training_schedule.json`
    - 当前对外课程：`80+45` 两阶段训练（80 自然日取数、最后 45 行近期课程），最新 F25D 作为 25 交易日同窗比较。
    - 兼容字段：`current_market_window_days=30` 仍由旧 manifest/运行时读取，但不得被解释为第三阶段或新的业务窗口。
    - 当前默认观测与最小样本：`window_size=20`、`min_rows_required=30`
  - 人话：
    - 这是"给 RL 一次更大训练量"的显式手工入口，不是新的训练主链。实现内部仍有 `high_budget` 历史函数名，但不形成独立 CLI、任务身份或产物读写路径。

- 3）scratch challenger（默认周期自动入口已退休）
  - 入口：保留训练内核能力与历史产物识别；默认调度不再唤醒
  - 周期：无默认周期；如需从零训练 challenger，必须人工明确发起
  - 正式身份：是（正式发布挑战者车道）
  - 是否允许写正式冠军链：允许参与正式冠军竞争，但必须先过统一冠军替换门
  - 推荐容器：`scheduler_iofast`
  - 当前业务意义：
    - 作为人工专项训练方案，用于冠军长期高原后的明确挑战；
    - 不再作为后台定期任务占用训练资源。
  - 当前窗口口径：
    - 首版推荐继续复用正式主线窗口，先确保和 incumbent 主线可比。
    - formal challenger 不得通过 Optuna overrides 改写 `window_days / recent_adaptation_window_days`；它必须继承 formal base schedule 的课程窗口，避免把 research long-cycle 课程混进正式挑战口径。`current_market_window_days` 仅为兼容字段，不接受新的业务覆盖。
  - 当前默认训练量与训练方式：
    - `stage1_timesteps=1000000`
    - `stage2_timesteps=400000`
    - 默认沿用 base schedule 的 `formal_repeat_runs`（当前正式 schedule 为 `2`；只有 base schedule 未配时，脚本才兜底为 `1`）
    - 默认从零训练，不走 incumbent continue
  - 人话：
    - 这是"人工从零开始练一个挑战者"的能力，不是后台每 6 周自动跑；冠军制度仍由统一替换门保护。

### 6.1.1 统一冠军替换门（当前正式口径）

- 目标：
  - 所有正式 RL 候选，无论来自续训还是 scratch challenger，都按同一套冠军替换中心决定是否替换 incumbent。
- 为什么要做：
  - 如果按训练出身设置两套晋级尺度，最直接的后果就是制度偏向而不是业务最强优先。
- 做完如何判断有没有用：
  - 更优候选能稳定上位；
  - 普通噪音级小波动不会导致频繁换冠军；
  - 所有替换原因都能在 `promotion_decision` 中解释清楚。

- 统一原则：
  - `training_release_lane` 只负责说明候选来源；
  - 不再决定候选应该被更严还是更松地晋级。
  - 正式接班裁决与当前业务阶段提示必须拆开：
    - `model_gate`
      - 唯一决定是否替换 `current`
    - `business_advisory`
      - 只做只读解释，不阻断接班

- 当前冠军替换硬门：
  - policy RAW compare、冻结 incumbent、selector、账户、窗口、费用/滑点和连续账户证据必须完整且身份一致；
  - 两个预注册独立 seed 的 paired policy RAW `profitability_after_fee` 都必须高于同一冻结 incumbent，且比较 scope 是合格的 `recent_fair25d`；
  - recent lane 必须通过 preflight、最新成熟日、统一日历、窗口末日绑定和 lag 不超过 3 个交易日校验；否则保留 incumbent；
  - 只有第二个确认 seed 可以在上述条件全部成立时写 registry。
- 双 seed 共识只能替代旧的综合分/绝对分，不能绕过 PIT、身份、缺证据、数据不完整或回撤补偿失败等安全失败；formal/downstream 质量缺失若不影响同源 policy RAW 证据，只作诊断，不把“所有指标同时变好”重新变成晋级条件。
- 历史 `quality_gate / evidence_gate / compare_score / model_gate_v1-v3` 字段继续保留兼容和审计，但最终 release 语义必须跟随 paired policy RAW 双 seed 结果；回撤、胜率、RAR、费用、换手、recent、formal 与 temporal 只作解释和下游归因，不得形成第二套模型强弱硬门。

- 当前运行发布线：
  - 两个预注册独立 seed 分别在同一冻结 selector、账户和 incumbent 下取得合格 recent F25D 费后收益优势；
  - 旧绝对分、综合分和 formal/downstream 指标不得反向否决 RAW 胜者。

- 同窗双种子确认：
  - 固定绝对分不再是发布线；市场逆风时仍按同窗相对 incumbent 的 policy RAW 费后收益判断模型强弱。
  - 仅当当前 run 与一份先前 formal repeat 同属一个 `repeat_group_id`、种子不同、均未加载对方模型权重、复用同一候选池，并在同一 incumbent / selector / 账户 / 费用和合格评价窗口上成对比较时，允许这两个已确认的相对优势结果共同覆盖绝对分不足。
  - 两个 run 都必须使 paired policy RAW `profitability_after_fee` 超过同一 incumbent 的最小经济增量；该增量沿用 run 的 `compare_cfg.min_improvement_threshold`，低于阈值进入观察而不换冠军。回撤、费用、成交和暴露作为独立风险/执行事实，不再组成另一套“所有指标同时改善”的模型强弱裁决。
  - 这不是第二条 promotion pipeline，也不引入 shadow / apply 开关；它是同一个 `model_gate` 内对已确认相对优势的单一裁决语义。
  - 实现纪律：batch 只把前一独立 seed 的压缩 formal 证据传给同组第二个 repeat；第二个 repeat 仍由原有 `model_gate -> registry_write_gate -> registry` 完成唯一一次写入。证据必须逐项核对 trader、`repeat_group_id`、不同 seed、`as_of_date`、同一不可变候选快照身份、incumbent artifact、25d 起止日、隔离 20 万账户和有效证据状态；不得从训练侧总分、历史 latest 或人工摘要补齐。

- 正式裁决语义：
  - `promotion_decision.promoted = model_gate_passed`
  - `business_advisory` 不参与 `promoted` 判定
  - 历史 `compare_score / score_improvement / compare_score_formula` 继续保留，但降级为解释与兼容字段，不再作为唯一正式晋级主门。
  - 历史 `release_gate_*` 继续保留，但降级为 legacy 兼容字段，不再作为正式接班唯一依据。

### 6.1.2 `4 trader` 契约总表（当前正式治理口径）

| trader | 风格定义 | reward / 训练主目标 | `model_gate` 当前主口径 | `business_advisory` 重点 |
|---|---|---|---|---|
| `stable` | 稳健质量持有腿 | 利润保留、少乱动、票质变坏时更及时去风险 | 合格 recent F25D 费后收益 + 双 seed 共识 | 当前市场阶段是否对稳健腿逆风、执行摩擦是否放大 |
| `trend` | 强趋势延续腿 | 真趋势拿住、假突破少追、允许强趋势中途波动但趋势失效时更快去风险 | 合格 recent F25D 费后收益 + 双 seed 共识 | 当前市场是否弱趋势/高反转噪音、模型是否过早切走强趋势票 |
| `opportunistic` | 受控进攻型机会腿 | 少而精、真续航才放行、冲高回吐别硬扛 | 合格 recent F25D 费后收益 + 双 seed 共识 | 当前是否缺少高赔率机会、执行摩擦是否显著打折前排机会 |
| `explorer` | 强修复确认腿 | 只接已经出现 10d/20d 转强、成交活跃且修复延续更明确的票；弱修复和假修复尽快放弃 | 合格 recent F25D 费后收益 + 双 seed 共识 | 当前候选池是否仍混入过多弱修复票、执行摩擦是否打折修复后节奏 |

`5d / 10d / 20d / 60d` 的统一读法：

- 这些窗口描述 selector 风格标签和固定持有后验的评价时域，不是 RL 的目标持有期，也不规定 `reward / gamma / GAE / 动作参数` 的方向；历史 `20d > 10d > 5d`、`10d > 5d > 20d` 等排序只保留为当时样本的后验观察，不再作为正式设计目标。
- RL 每个交易日只根据当时可见状态输出动态目标仓位；实际持有天数是策略行为结果，不是训练输入答案或晋级门。逐日费后账户收益、风险和真实成本负责跨日信用分配，固定 H 只用于定位“候选机会存在、RL 是否选中、退出是否错失后续收益”。
- 后验窗口若提示过早退出，必须再用严格 OOS 的逐次退出反事实检验，并证明当时可见状态能够稳定区分“继续持有优于退出”；不能仅凭平均持有期短或某个 H 更高就调整 reward、惩罚、observation 或训练参数。
- 模型强弱首次正式裁决由合格 recent F25D 费后收益和双 seed 共识承担；晋级后 OOS、固定持有后验、平均持有天数及 formal/downstream 结果仅作监测或归因诊断。

当前统一纪律：

- 自 `2026-05-25` 起，正式 `model_gate` 默认口径切到 `rl_model_gate_v2`；当前晋级口径由本文件 3.14 更新：
  - 模型冠军首次晋级只消费合格 recent F25D `profitability_after_fee`；训练后 OOS 用于晋级后监测/回退。rolling20 已退役，不得生产、展示或参与 Optuna、门禁、双种子与晋级。
  - policy RAW 费后收益、完整目标仓位轨迹或公平身份缺失时必须按缺证据处理；禁止退读训练均值、formal/downstream 或不同窗口指标。
  - `2026-06-20` 曾引入的 training-side recent hard floor 已随 paired policy RAW 双 seed 契约退役；相关字段只允许解释历史 run，不得否决当前 RAW 胜者或阻止 seed2。
  - `5d / 10d / 20d / 60d` 邻域窗口只保留为 trader 风格辅助解释，不再承担赚钱硬门
  - 旧 `120d recent market window` 只保留在 `business_advisory`
  - 当前对外统一训练课程按 `80+45+25` 理解：80 自然日取数、最后 45 行近期适应、25 交易日最新 F25D 同窗比较；不足行数不能靠日期名称或合成可成交行情补齐
  - `current_market_window_days=30` 仅作为兼容字段保留，不得混写成第三段训练、调度周期或晋级窗口
  - F25D 默认取冻结时最新完整共同数据日结束的连续 25 个交易日；训练期间不因新数据到达而改写本轮窗口
  - 历史 `730d long horizon` 只保留为旧 run manifest metadata 追溯字段，不再参与正式 `model_gate` 计分或硬阻断，也不再作为当前训练页主表字段
  - 自 `2026-05-26` 起，`V3-card-1` 已进入该默认主门实现：
    - `primary / secondary / tertiary` 窗口收益改读独立 `window_score_ranges`
    - `max_drawdown / win_rate / RAR / turnover_cost` 也改按 trader `primary window` 读取，不再回退成根节点总窗口硬门
    - 回撤主门从单一 `max_drawdown_degrade_tolerance` 升级为 `soft_tol + hard_cap + compensation`
    - `compensation` 的默认读法改为：主窗口先更强、总收益明显更高、收益/回撤交换比达标、`RAR` 只做防塌地板
    - 旧 `120d recent market window` 继续只留在 `business_advisory`，不再作为 `model_gate` 硬失败
    - 只读重判入口固定为 `tools/replay_model_gate_v3.py`

- 这张表定义 trader 业务风格和统一评估边界；它不把 selector 标签时域转写成 RL 固定持有目标；
- 后续若任一方改变，必须先更新本文，再改代码。

### 6.2 研究护栏训练（必须保留，但不是日常正式训练）

- 4）reward regression
  - 入口：`tools/run_rl_training_from_schedule.py --mode regression`
  - 周期：手动 / 按 reward 变更触发
  - 正式身份：否（研究护栏）
  - 是否允许写正式冠军链：不直接允许；仍需后续正式证据链
  - 推荐容器：`scheduler_iofast`
  - 当前业务意义：
    - 验证 reward 改动是否值得进入正式主线；
    - 防止把 reward 点子直接跑成默认正式训练。
  - observation 版本纪律：
    - 默认继续受正式 observation 护栏约束；
    - 当前应继续使用"当前统一正式 observation"；
    - 不得因为是 regression 就无声漂移到其他 observation 版本。
  - 人话：
    - 这是"研究奖励函数"的专用通道，不是"顺手换输入版本"的通道。
  - 实验身份语义：
    - `optimization_pack_id` 只用于标识本轮单变量实验和产物血缘，不再承担配置注入；实际候选参数必须通过现有 schedule/CLI 白名单字段显式进入 metadata 与 manifest。
    - 旧 future-shaping pack ID 与任何 `reward_shaping_config` 在 scheduler 和 runtime 两层均 fail-closed；不得恢复 pack registry 或按 ID 注入参数。

### 6.3 诊断/验通路入口（保留，但降级理解）

- 5）shadow reset diagnostic
  - 入口：`tools/run_rl_shadow_reset_diagnostic.py`
  - 周期：手动按需
  - 正式身份：否（只读诊断）
  - 是否允许写正式冠军链：不允许
  - 推荐容器：`scheduler_iofast`
  - 当前业务意义：
    - 显式回答"是不是 incumbent 把训练锁死了"
  - 人话：
    - 这是专项诊断工具，不是常规训练家族成员。

- 6）smoke / candidate schema 试训
  - 入口：`tools/run_rl_training_from_schedule.py --mode smoke`，以及显式候选 schema / 临时 schedule 试训
  - 周期：手动按需
  - 正式身份：否（通路验证 / 候选验证）
  - 是否允许写正式冠军链：不允许，除非显式进入正式链并满足全部门禁
  - 推荐容器：`scheduler_iofast`
  - 当前业务意义：
    - 验通路；
    - 验 observation candidate；
    - 验最小训练闭环。
  - 人话：
    - 这是"冒烟和候选输入验证"，不是业务训练。

- 7）Optuna research-only 窄试点
  - 入口：`tools/run_optuna_research_once.py`
  - 周期：手动按需
  - 正式身份：否（研究态参数搜索）
  - 是否允许写正式冠军链：不允许
  - 推荐容器：
    - 最小验证：`app`
    - 后续较重 research smoke：`scheduler_iofast`
  - 当前业务意义：
    - 复用现有 RL smoke 训练入口做最小 research-only 参数搜索；
    - 只产出候选参数包、trial 摘要和研究态留痕；
    - 不复活旧 `--generate-strategy / --hpo-config` 断链入口。
    - 同一 Optuna study 的所有 trial 固定同一个 discovery seed，只比较参数；独立 seed 方差只在后续 formal 双 seed challenger 中验证，避免把随机性误读为参数收益。
    - 当 `schedule_mode=formal` 时，即使 trial 是 `research_only`，仍必须经现有 DI 注入正式 `MarketEnvJudge`，并强制 observation 契约完整；`research_only` 只限制 registry / serving 发布权限，不允许将 v10.3 静默降级为不含 MarketEnv 的输入。依赖不可用时必须 fail-closed 留下失败证据。
  - 当前第一试点边界：
    - 只允许读取 `config/optuna_research_config.json::param_space.ppo_train_config`
    - 默认只开放 `learning_rate / batch_size / n_epochs`
    - 当前默认目标与二级验收：
      - 默认主线已切到：`objective_mode=formal_money_primary_v1`
      - 宽覆盖阶段默认二级验收已切到：`secondary_acceptance_mode=formal_quality_guard_v2_wide_v1`
      - 主目标默认先按 `profitability_after_fee` 排序，再参考 `recent / RAR / drawdown / execution_friction`；`formal_model_gate_margin_v1` 改为显式可选研究模式
      - 若本轮明确还要把 holding 风格对齐前置进排序，可显式改用 `formal_money_hold_primary_v1`
  - 人话：当前 research-only Optuna 默认先找费后收益更可能转正且风险、成交质量可解释的方向；正式首次晋级使用合格 recent F25D 并要求双 seed，晋级后 OOS 用于监测/回退。
    - 默认研究隔离元数据固定包含：
      - `schedule_mode=smoke`
      - `registry_write_enabled=False`
      - `disable_incumbent_resolution=True`
      - `disable_incumbent_continue=True`
      - `training_release_lane=research_only`
  - 当前产物路径：
    - `runtime_data/research/optuna/s_<study_hash>/...`
    - `reports/research/optuna/...`
  - 当前最小产物契约：
    - study 级目录固定按 `runtime_data/research/optuna/s_<study_hash>/` 隔离；`s_<study_hash>` 是完整 `study_id` 的确定性短标识。完整 `study_id` 必须继续写入 manifest / summary / trials，且继续带 `trader + study_tag + 时间戳`，避免不同批次研究互相污染。
    - trial runtime 固定按 `tNNN/` 隔离，禁止恢复 `experiments/optuna/<长 study_id>/trial_runtime/trial_NNN/` 的旧布局；新旧路径不做双兼容读取。
    - 历史 `runtime_data/experiments/optuna/` 属于已退役 research 运行态：在清掉 training history 的无消费者路径引用后整体删除，不保留同内容副本或路径兼容层；正式 serving recovery 只依赖已验证的 slim recovery bundle。
    - trial 级运行目录固定落在对应 `study_id` 目录内。
    - batch 级目录固定按 `runtime_data/experiments/optuna_batch/<batch_id>/` 隔离；`batch_id` 必须继续作为目录名的一部分，避免不同批次研究互相污染。
    - `optuna/` 与 `optuna_batch/` 都属于 research-only 研究根；二者都不得写入正式 `training_runs/` 冠军链。
    - 每个 study / trial / batch 都必须继续带 `artifact_namespace`，最少说明 `scope / as_of_date / study_id 或 batch_id / trader_type 或 trial_number`。
    - 每个 study / trial / batch 都必须继续带 `compare_contract`，但只记录最小可执行身份：`evaluation_target_source=policy_raw_seat_local`、`fairness_window_days=25`、冻结 incumbent/selector、账户 seed digest、费用/滑点和双 seed 要求。formal 只作下游归因；rolling20 不再生成。
    - 每个 trial 至少要写 `failure_breakdown`；study / batch 至少要写聚合后的失败归因摘要，供 AI 直接基于现有 JSON 做“失败拆原因”分析，不再额外造一套长期 dashboard。
    - study / batch 汇总应直接给出 dominant failure primary reason / bucket，避免后续还要人工翻每条 trial 或 child study 才知道本批次最主要的失败类型。
  - 人话：
    - 这是"研究态自动找候选训练参数"的外挂，不是正式周训，也不是新的 RL 正式训练家族。

### 6.3A 当前推荐的 RL 训练主流程

- 目标：
  - 把“找方向 / 公平确认 / 正式挑战”拆成 3 个阶段，避免把 research-only 单 trial 结果误读成已经公平超过当前冠军。

- 第 0 步：先定义本轮目的
  - 只允许 3 类：
    - `wide_search`：更宽覆盖找真钱方向
    - `fair_confirm`：固定同日 baseline + 固定 selection artifact 做公平确认
    - `formal_challenger`：正式挑战当前冠军
  - 未说明本轮属于哪一类前，不得直接开重预算长跑。
  - 未说明本轮属于哪一类前，不得直接开较重长跑；这里的“较重”是预算与证据要求更高，不是另一套训练主链。

- 第 1 阶段：`wide_search`
  - 默认入口：`Optuna research-only`
  - 当前推荐口径：
    - `objective_mode=formal_money_primary_v1`
    - `secondary_acceptance_mode=formal_quality_guard_v2_wide_v1`
  - 当前推荐职责：
    - 更宽覆盖找真钱 after-fee 更可能转正的方向
    - 提前淘汰执行摩擦太重、扣费后明显差、近窗明显差的组合
    - 不回答“是否已公平超过 incumbent”
  - 当前推荐训练量：
    - 优先 `4 trader` 并行
    - 每个 trader 先做 `8-12` trials
    - 单 trial 继续用轻量预算（当前主线可从 `120000 + 40000` 起步）
  - 停止条件：
    - 若 `>=3` 个 trader 在前 `1-2` 个 trial 就出现 formal quality / compare-ready 预检连续失败
      - 不得机械扩 trial；必须先回到 `objective / reward / observation / selection artifact / data reliability` 复盘

- 第 2 阶段：`fair_confirm`
  - 默认入口：复用 formal challenger 的同池双 seed 训练内核
  - 当前硬前提：
    - `selection_artifact_path` 明确固定
    - `compare_baseline_run_id` 明确固定
    - `compare_baseline_as_of_date` 与 challenger `as_of_date` 一致
    - 第 2 轮 repeat 若是 confirm，必须明确说明 `same_pool` / artifact reuse 身份
  - 当前推荐职责：
    - 回答“同一批票、同一日 baseline、同一 policy RAW compare 口径下，候选是否仍更优”
    - 拆开 objective 改善与 fairness 假改善
   - 当前禁止误读：
     - 内部 repeat 的 `same_pool`，不等于已经对齐外部固定 selection artifact
     - compare baseline 不是同日 current，不得写正式冠军链
   - 股票身份泛化诊断：
     - 默认 `training_symbol_holdout_scope=stage1_only_v1` 保持 broad 内部考试集语义。
     - 若有明确单变量因果假设，可在现有同一训练主链中显式使用 `all_training_stages_v1`，将同一 holdout 从 stage2 fine pool 排除；必须静态 stage1/stage2、scratch、scope 与 seed1 artifact 一致，不能与 PIT 动态候选 scope 混用。
     - 该范围只用于检验跨股票泛化，训练内 holdout 结果不得启动 seed2、替代合格的 paired policy RAW 晋级证据、否决 RAW 胜者或改变正式下游；正式候选仍须在同一冻结 incumbent 下通过 recent F25D 双 seed 契约。

- 第 3 阶段：`formal_challenger`
  - 唯一正式入口：`tools/run_rl_training_from_schedule.py --mode formal --frozen-optuna-summary-path <summary.json>`。
  - `--frozen-optuna-summary-path` 只接受已完成、单 trader 的 Optuna summary；入口必须冻结并核验 `trader_type / as_of_date / selector version / candidate pool fingerprint / selection artifact / best trial overrides / incumbent baseline`。任一项缺失、日期错配或候选池不一致即拒绝启动。
  - 旧 `run_rl_periodic_scratch_challenger.py` 与其 watcher 已退役；历史 manifest 中的 `periodic_scratch_challenger` 仅供读取旧证据，禁止作为新训练、晋级或 UI 优先级来源。
  - 当前职责：
    - 只在已经有方向证据、且 fairness confirm 不反对时，正式挑战当前冠军
    - 以 run 内 paired policy RAW compare 和双 seed 共识进入统一 registry write gate
  - 当前入口边界：
    - formal challenger 只允许挑战当前 registry incumbent
    - same-day fair confirm / evidence baseline 默认不得通过 `--compare-baseline-run-id-by-trader` 从这条入口进入
    - 当前唯一受控例外：
      - 若显式 baseline run 已完成；
      - 且 manifest 明确标记 `request_purpose=*_same_day_current_formal_baseline_evidence`；
      - 且其 `as_of_date` 与本轮 formal challenger 同日；
      - 则允许把该 run 作为当前 formal challenger 的显式 same-day baseline。
    - 人话：formal challenger 仍然默认只挑战 current registry incumbent；只有当 same-day evidence run 已先把“同日公平对照身份证”补齐，才允许拿这份补证结果进入正式 challenger，而不是让 evidence 和 challenger 两条链互相卡死。
  - 当前默认训练量：
    - 继续用接近正式预算：`1000000 + 400000`
    - repeat 沿 base schedule；若正式配方要求 repeat，不得为省时直接砍掉 confirm 证据

  - 当前统一纪律：
  - Optuna 负责“更宽覆盖找方向”
  - fairness confirm 负责“把 compare 公平性钉死”
  - formal challenger 负责“正式接班裁决”
  - 三层问题不得混成一层
  - 训练 `as_of_date` 的默认解析纪律：
    - 显式 `--as-of-date` / metadata `as_of_date` 永远优先。
  - 批量 schedule/CLI 未显式指定时，先从复制结果为 ready_after_refresh 的真实 unified snapshot 回执取得候选日期，再读取 `runtime_data/stock_selection_history/*_stock_selection_by_trader.json` 中最新可用日期；带 `unit_test_refresh` 或 `pytest` 路径的测试回执不得参与自动日期解析。两者都缺失时必须 `fail-closed`，不得退回系统自然日。
  - 直接调用单席 runtime 必须由调用方明确提供 `as_of_date`，或能读取最新 `stock_selection_history`；两者都缺失时直接抛出 `training_as_of_date_unresolved`。不得用系统自然日补齐缺失的训练截止日。所有入口都必须在回执或 manifest 留痕日期来源。
    - 最近可用日期可以是前一完整交易日或更早的最近完整交易日；不等待当天未完整落盘数据。公平性的要求是 challenger 与 incumbent 使用同一冻结 `as_of_date`、候选池和窗口，不是该日期必须等于执行当天。
    - 人话：避免凌晨、非交易日或数据尚未产出时，把训练日期打到一个没有候选池和公平 compare 证据的自然日，导致后续同窗判断漂移。
    - fair_confirm / formal_challenger 仍推荐显式固定 `as_of_date`，并同时核对候选池日期与 compare `window_end`。
  - 历史冠军 run 自带的历史成绩，只能用于解释“它当时为何晋级”或“历史成功结构是什么”。
  - 当前是否允许替换 incumbent，必须看同语义 paired policy RAW 和双 seed 共识：只接受候选 run 内有 freshness facts 的 recent F25D；训练后 OOS、当前冠军旧窗口、未声明 overlap 和单边冠军读板不能冒充首次晋级的 challenger 成对证据。
  - 当前冠军近期能力读板仍只允许通过 `resolve_current_research_fair25d_evidence(..., evaluation_target_source="policy_raw_seat_local")` 读取指纹化 current-incumbents policy RAW replay；已退役的 global `trading_plan_offline_eval_last/history` 不得恢复。该读板是 incumbent 基线，不是 challenger 晋级证据；challenger 首次晋级必须由本 run 冻结 incumbent 与自身成对 RAW、recent freshness、双 seed 和完整身份共同支撑。
  - challenger 未进入生产计划时，直接用 run 内 policy RAW sidecar 成对重放 incumbent/challenger；两侧固定连续 25 个交易日、同一 selector 快照、同一隔离 20 万账户 seed、费用和滑点，只允许模型 artifact 与隔离输出目录不同。recent F25D 评价截止日取训练启动时冻结的最新完整共同数据日，且须距离 latest mature day 不超过 3 个交易日；训练截止日与评价截止日分开留痕，不能把新评价日期伪装成训练日期。post-training OOS 可作晋级后监测/回退；current-incumbents 单边读板不能替代成对证据。
  - policy RAW 双 seed repeat 可以各自在 run 专属目录保存隔离账户副本，目录路径不同不代表账户输入不同。共识检查必须比较规范化 `account_seed_content_digest`；统一 snapshot 内的现金、持仓、四席分配或任一真实账户内容变化都必须改变摘要并阻断。selector 同理比较 `selector_snapshot_content_digest`。旧产物缺少内容摘要时才允许按完全相同路径兼容判断，不得把输出目录差异误报为账户事实漂移。
  - 冻结成对回放输入时，登记的现任 artifact 必须与已完成训练清单中声明的 artifact 身份一致。写入配对请求前和读入原请求时都拒绝显式冲突，已有确定性观察迁移沿用原身份校验。
  - 训练后 policy RAW sidecar 必须在该 training run 内生成或复用完整的隔离 20 万账户，不得回退到 `runtime_data/accounting` 补研究证据，也不得刷新正式账户或 Team Gate 运行态。
  - 训练 `as_of_date` 与候选池 / selection artifact 的 `as_of_date` 不一致时，该 run 只能保留为 discovery，不执行 policy RAW sidecar，不得进入模型替换判断。
  - challenger 的冻结候选绑定必须带可读逐日快照根、候选日期和席位 selector 身份；缺任一项时 policy RAW sidecar 必须 fail-closed，不得静默回退 canonical history。具体字段与路径只由第 3.1 节和代码契约维护，本段不再复制。
  - Team Gate 资金始终执行 `production_equal_seat_budget_v1`，不采用 RL/fair25d 证据优先级，也不存在“证据不足才等权”的 fallback。`research_current_incumbents_policy_raw_fair25d` 只衡量四席模型能力，`formal_current` downstream fair25d 只衡量下游兑现；两者都不改变未来资金或机会分配。
  - `research_current_incumbents_policy_raw_fair25d` baseline 是否仍可复用，必须同时检查窗口新鲜度与 current incumbent fingerprint；selector 变化时必须用当前 selector 对窗口内每个交易日生成隔离候选快照，不得覆盖正式历史快照。`formal_current` downstream fair25d 另按自身 target source 和 fingerprint 校验。
  - 若当前要回答“现任 incumbent 在最近连续交易日 25d 的模型策略到底多强”，唯一入口是 `resolve_current_research_fair25d_evidence(..., evaluation_target_source="policy_raw_seat_local")`。它必须从指纹化 `research_current_incumbents_policy_raw_fair25d_*` 根解析 replay 与 `offline_eval_reports/*.json`，并核验 `plan_root`、current selector/RL fingerprint、equal-seat 20 万连续账户、完整目标仓位轨迹和 25d 契约。`evaluation_target_source="formal_current"` 只回答生产权重与下游兑现，禁止作为模型能力展示。
    - 若该次 current-incumbents formal fair25d 的覆盖或有效证据不足，只能读成数据不足告警；它本身无论完整与否都不承担 challenger 替换裁决。challenger 首次替换还必须使用 run 内显式 `recent_fair25d` paired policy RAW 和双 seed 共识；训练后 OOS 只用于替换后监测与回退。
    - UI 只能通过 canonical resolver 展示能力证据；不得读取已退役 arbitration weights latest/history，也不得仅凭文件名、更新时间挑选报告。resolver 校验不通过时只能告警数据不足。
  - 上述 current-incumbent formal `25d` 只用于 UI 和下游效果读板，不得包装成资金权重、challenger 晋级证据或未来永久基线。
  - 同窗公平 compare 不是只看“都叫 recent”就算成立；至少要同时对齐 3 个时间语义：
    - challenger 训练使用的 `as_of_date`
    - challenger 候选池 / selection artifact 对应的 `as_of_date`
    - compare baseline / fairness replay 对应的 `as_of_date` 与 `window_end`
  - 上述 3 个时间语义若未显式对齐，只能按 `wide_search` 或 discovery 研究结论理解，不得表述成“已完成当前可替换性判断”。
  - 训练 preflight 检查计划输入版本时，计划窗口只能选择 `plan_window_end <= training as_of_date` 的最近交易日；不得拿训练日之后才生成的计划，或计划生成后才发布的新 selector registry，反向判定历史计划 stale 并重写历史正式计划。
  - 当前公平 compare 产物必须能回答 3 个问题：比的是哪一天的 incumbent、用的是哪一天的候选池、对应的是哪一个 `window_start/window_end`；若答不清，默认按未完成公平确认处理。

<a id="6-3-1-new-standard-precheck"></a>

### 6.3.1 new standard precheck

- 当前正式来源：`tools/run_rl_training_from_schedule.py` 的 `new_standard_precheck` metadata。
- 当前语义：只验证角色语义、读板链路和最小训练行为是否装反；不作为正式赚钱结论。
- 当前角色契约来源：本文统一承接 4 个 trader 的角色契约、利润风格卡、去同质化训练边界与训练归因口径。
- 禁止事项：
  - 不得把 `new_standard_precheck=true` 解释成正式收益改善。
  - 不得把 smoke / candidate schema 试训写成正式冠军链。
  - 不得恢复已被本文吸收的分散 howto 作为第二套治理入口。

### 6.4 当前不建议新增的 RL 训练家族

- 不新增第四条正式 RL 训练主链。
- 不把 `shadow_reset_candidate` 恢复成默认周训分支。
- 不把 `reward_candidate` 当成默认正式训练模式；该 lane 仅保留为实验身份，不再拥有配置式 pack 注入能力。旧 future-shaping pack、`reward_shaping_config` 及未来价格读取入口均已退役；历史 manifest 只作审计，不能复现执行。
- 不把 `smoke` 当成正式业务训练。
- smoke 的同质化/行为重叠只记录 facts-only 事实；由于 smoke 可能复用共同 holdout 轨迹且通常只有一条有效轨迹，重合不得解释为模型塌缩或独立 alpha 证据。报告可保留高重合原因，但研究 gate 必须按 `insufficient_sample` 处理；不得据此启动 seed1、改变正式评估契约或修改角色参数。
- 不把 `seeded_random_start_v1` 恢复为正式默认或四席通用优化方向。现有历史审计未形成“随机起点增加独立轨迹并普遍提升收益”的稳定证据，因此该方向保持 research-only；不得补第三 seed、重复同一方向或把混合结果包装成正式证据。具体窗口、样本数和 trader 结果只读对应研究产物，不写入长期治理契约。
- 持有时域和入场时域只允许从离线成熟后验生成参数假设；若要调整 `gamma / gae_lambda / 惩罚 / trader 风格`，必须分别作为单变量 causal challenger 验证，不得恢复 horizon reward。

## 7）时间排班与资源冲突（当前正式口径）

- 目标：
  - 明确哪些 RL 训练有固定周期，哪些必须手动避让，避免周日正式链与其他长任务抢 `scheduler_iofast`。

### 7.1 当前固定周期链

- 周六 `01:30`
  - `stock_selection_lgbm_weekly_workflow`

- 周日固定链路
  - `market_env_training`：`03:40`
  - `sector_env_training`：`03:55`（若 `market_env_training` 已创建 weekly env workflow，独立入口会跳过）
  - `weekly_governance_review`：默认 cron 已停止；需要时人工/研究显式触发。

- 交易日后凌晨轻量检查
  - `trading_plan_fair25d_baseline_refresh`：`03:05 tue-sat`
  - 当 current-incumbents policy RAW fair25d 落后最新完成交易日超过阈值，或冠军指纹已变化时，补一份 `20万账户 + equal-seat + policy_raw_seat_local + latest_only + horizons=[25]` 的隔离研究基线；检查仍由 `scheduler` 创建 canonical task，重建必须交由既有 `scheduler_iofast` runner 执行；不训练 RL、不读取生产账户资金、不覆盖 formal/downstream 报告、不重算历史模型。formal-current 仅由独立下游归因任务显式生成。

### 7.2 RL 训练时间建议

- 正式 schedule 训练 `baseline`
  - 默认自动周训已暂停；需要训练时人工明确启动

- 手工正式训练兼容外壳（兼容旧称呼 `高预算训练`）
  - 人话：这里说的是旧称呼兼容，不代表系统里仍存在名为“高预算训练”的独立正式方法。
  - 手动执行
  - 不建议与周日正式链同天抢资源

- scratch challenger
  - 默认周期自动入口已退休；需要从零 challenger 时人工明确启动
  - 不建议与周日证据链或其他 RL 长任务同天抢资源

- reward regression / shadow reset diagnostic / smoke
  - 继续手动按需
  - 不进固定 cron

### 7.3 容器纪律

- `scheduler_iofast`
  - 负责 RL 长任务：手工正式训练兼容外壳、人工 schedule 训练、scratch challenger、reward regression、shadow reset、smoke

- `scheduler`
  - 继续负责正式下载与常规写盘型调度

- 禁止事项
  - 不要把 RL challenger / 手工正式训练兼容外壳 / regression 塞进周日正式链最拥挤时段
  - 不要把 RL 长任务迁回 `scheduler` 和正式下载混跑

## 8）Observation 输入治理（当前正式口径）

- 目标：
  - 收口当前正式 RL observation 的输入边界、候选扩展优先级和高加工风险红线。
- 当前正式判断：
  - 当前正式 observation 整体方向继续以"原始事实 + 简单统计事实"为主；
  - 后续若扩 observation，优先补"高价值、低歧义、可靠本地源现成可得"的候选，不追求一次加很多。

### 8.1 当前正式输入覆盖结论

- 当前正式 observation 已覆盖的核心诉求包括：
  - 大盘/指数 `5d`、`20d` 收益；
  - 市场上涨/下跌家数广度；
  - 板块热度强弱、持续性、同步率代理；
  - 个股活跃度/波动习性的部分代理。
- 当前仍未精确接入、但后续可候选补充的类型包括：
  - 大盘 ATR、成交量变化；
  - 市场涨停数、跌停数、中位数收益；
  - 个股精确量比、相对强度、精确换手。

### 8.2 候选扩展优先级

- 当前最省心优先级：
  1. 市场 `涨停数 / 跌停数 / 中位数收益`
  2. 大盘 `成交量变化`
  3. 个股 `量比`
  4. 个股 `相对强度`
- 当前不建议本阶段直接做：
  - 连板高度
  - 龙头持续性
  - 强语义板块阶段/龙头答案类字段

### 8.3 高加工风险与保留边界

- 当前正式 observation 中需要继续谨慎但暂不直接删除的部分：
  - `stock_behavior` 5维
  - `market_env` 概率/轴分压缩层
- 当前明确红线：
  - 不恢复旧 `market_environment / risk / trend` 强标签答案字段；
  - 不把 `sector_heat_*_code` 这类强语义答案重新接回正式 RL；
  - 不因为"想更全"继续堆很多同主题重复特征。
- 当前新增提醒：
  - 对 RL 输入项，不能只看“接没接入”，还要看是否对目标有正贡献。
  - `CYQ` 当前只可理解为“默认开启、但有效性尚未完成正式验证”。
  - 后续优先级应是：
    - 先补更可靠的 eval 多样本/confirm 证据；
    - 再做 feature importance / IC / ablation 一类只读分析；
    - 用数据决定 `CYQ` 与其他输入是有效信号还是维度噪音；
    - 在这之前，不建议继续无约束新增同类输入字段。

## 9）训练治理与代码边界（当前正式口径）

- 目标：
  - 收口训练 runtime 当前剩余真实问题、已完成治理和后续允许继续治理的边界。

### 9.1 收敛判停

- 当前正式状态：
  - RL formal training 的 `early stop / convergence stop` 已从正式训练主链退役；
  - 当前 metadata 仅保留兼容壳：`training_early_stop.enabled=false / status=retired / reason=retired_from_rl_formal_training / triggered=false`；
  - 正式训练预算按 `stage1_timesteps / stage2_timesteps` 执行，不再因 early-stop knobs 提前截断。
  - 上述预算是传给算法的请求步数；PPO 等按完整 rollout 采样时可能超过请求。manifest 的既有 `stages.*.timesteps` 和吞吐率必须记录本阶段真实采样步数，`timesteps_budget` 保留请求值，不能把界面进度的截断值当作实际值。每次 learn 开始后固定该阶段计数起点；第二阶段不以第一阶段预算代替实际起点。界面按各阶段预算计算进度并限制在100%，阶段切换从0开始；本规则不改变采样、优化、早停或晋级条件，也不补写旧报告的未知实际步数。
- 当前业务解释：
  - 当前优先保证正式训练证据可比和预算语义稳定；
  - 如未来重新研究收敛判停，必须先走 research-only / diagnostic 证据链，再决定是否恢复正式默认。
- 当前额外提醒：
  - 训练量不是越大越好，也不是越小越快越好；必须跟“本轮要回答什么问题”一起设计。
  - 当前推荐读法：
    - `wide_search`：轻量、重覆盖
    - `fair_confirm`：中等预算、重公平可比
    - `formal_challenger`：重预算、重正式证据
  - 不得继续把“Optuna 太轻、formal 太重、中间没有 confirm 层”的结构性问题，误当成单纯 PPO 参数问题。

### 9.2 风险塑形

- 当前正式状态：
  - `risk_pressure_reward_scale` 继续保留在正式 reward 主语义内；
  - 当前正式默认口径已统一到 `0.30`；
  - 当前隔离短档与 regression 结论已收口，正式主线继续保留 `0.30`。
- 当前纪律：
  - 允许小步调优；
  - 不新增第二套正式 reward 主线；
  - 不让塑形信号压过主收益信号；
  - 后续若要调整，应先走隔离 `reward regression` 或诊断训练，再决定是否进入正式默认。

### 9.2A algo_overrides 白名单纪律

- 当前正式口径：
  - training runtime 若显式传入 `algo_overrides`，正式允许的最小超参覆盖范围为：
    - `gamma`
    - `ent_coef`
    - `learning_rate`
    - `gae_lambda`
    - `vf_coef`
    - `max_grad_norm`
    - `n_epochs`
    - `n_steps`
    - `batch_size`
    - `clip_range`（PPO 专属）
- 当前新增事实：
  - 自当前 `Optuna research-only` 窄试点起，`n_epochs` 已进入受控 allowlist。
- 当前纪律：
  - 允许 research-only runner 或 training schedule 在白名单内做小步 override；
  - 仍必须继续稳定留痕 `metadata.algo_override_contract / algo_overrides_requested / algo_overrides_effective / algo_cfg_effective`；
  - 不允许把 research-only override 静默抬成正式默认训练配置。
- 人话：
  - 现在 research-only 参数搜索可以合法调 `n_epochs`，但仍只允许在白名单里小步调，不能借这个入口偷改正式主链默认值。

### 9.3 RL runtime 大文件治理边界

- 当前正式状态：
  - `rl_training_runtime.py` 已完成多批外围 helper 渐进拆分，当前存在数据、env、observation、state、reset、step、symbol view、progress、schedule、metadata、eval、registry、incumbent、finalization、risk / reward shaping 等 helper 模块。
  - 文档不再逐条维护 helper 迁移流水；代码事实以当前 `zservices/training/rl_training_runtime*.py` 文件面和测试为准。
  - 主 runtime 可继续保留旧名薄包装和必要 monkeypatch 面，用于保护既有测试、serving patch 面和历史读板兼容。
  - 已拆 helper 的职责是降低文件复杂度，不是改变训练语义。
- 当前停止边界：
  - 不借 helper 迁移改变 env 构造参数、eval seed、episode 数、action 选择、reward、observation、action space、训练参数、incumbent 选择顺序、registry write gate、serving snapshot、manifest/history/latest 路径或失败回退语义。
  - 不把拆文件当成新训练主链，也不恢复已退役 early-stop 正式行为。
- 后续准入规则：
  - 只有"高频改动、重复两次以上、局部可验证、不牵动核心状态机"的片段，才允许进入下一轮治理。
  - 文件整理不改变对外入口：训练调用方优先使用 `rl_training_runtime.py`、`lgbm_training_runtime.py` 或 schedule CLI；`rl_training_runtime_*` 保持同一 runtime 的内部领域实现。不得为减少认知负担而合并回单体，也不得新建平行 runtime facade。

## 10）候选研究方向边界（当前正式口径）

- 目标：
  - 收口哪些更强能力方向值得研究，哪些只允许走候选实验，哪些当前不应推进。

### 10.1 市场状态感知

- 当前判断：
  - 可借鉴，但只能走 `facts-only / 概率型 / 可回放` 路线。
- 当前阶段允许：
  - 允许字段/禁止字段/只读旁证字段三层边界；
  - 候选 observation / diagnostics 增强；
  - 隔离训练验证。
- 当前阶段不允许：
  - 恢复旧标签答案化市场状态；
  - 直接做训练分段；
  - 直接做 serving 分流。

### 10.2 时序模型候选

- 当前判断：
  - 值得研究，但只允许候选实验，不得直接替换正式 PPO+MLP 主线。
- 当前推荐顺序：
  1. 先补更强时序派生特征；
  2. 再做轻量时序编码候选；
  3. 最后才考虑更重模型。

### 10.3 reward 更贴近持有收益

- 当前判断：
  - 值得研究，但必须走 reward regression，不得直接改正式默认 reward。
- 当前推荐顺序：
  1. 先做事实对照；
  2. 再做轻量 reward regression；
  3. 只有证据明确正向，才讨论正式 adopt。

## 11）RL 长训练阶段入口纪律

- 当前正式纪律：
  - 进入 RL 长训练阶段后，基础入口只从本治理文档、版本治理文档和正式训练入口脚本开始；
  - 若本轮涉及 challenger / Optuna / fair_confirm / formal_challenger / promotion 调试，必须同步读取 `docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md`；它只提供方法经验，治理红线仍以本文、`docs/architecture/PROJECT_CONTRACTS.md` 与 `docs/architecture/MODEL_VERSION_REGISTRY.md` 为准。
  - 不再使用任何 `123-*` 工作单作为执行入口。
- 历史追溯入口：
  - `docs/architecture/RL_123_SERIES_ARCHIVE.md`

## 12）UI 展示口径（当前正式建议）

- 当前已有展示入口：
  - `训练 -> RL训练总览`
  - `系统概览 -> 周期工作台`

- 当前推荐展示最关键信息：
  - 是否按期触发
  - 当前是否运行中
  - 最后一次开始时间
  - 最后一次完成时间
  - 最后一次状态
  - 当前训练类型
  - 关键报告路径

- `RL训练总览`
  - 主看训练证据与训练家族状态；
  - 适合展示：
    - 正式 schedule 训练（默认自动周训已暂停）
    - 手工正式训练入口（内部历史函数名为 `high_budget`）
    - reward regression 最近一次状态
    - 研究/诊断入口最近一次摘要

- `周期工作台`
  - 主看"有没有按计划跑"；
  - 适合展示：
    - 正式 schedule 训练（仅人工/显式任务）
    - 手工正式训练入口（内部历史函数名为 `high_budget`）
    - scratch challenger（默认周期自动入口已退休）

- 当前结论：
  - 不需要新开 UI 页面；
  - 当前只需要补一个最小状态位即可，不需要再扩成独立 RL 调度页面。

## 13）RL observation 版本升级治理（当前正式口径）

- 目标：
  - 把 RL 输入版本升级时，训练、serving、registry、plan export 为什么必须一起同步，说成一条明确规则。
- 为什么要做：
  - 如果只改训练默认版本，不改正式 serving / incumbent registry，最直接的后果不是"文档有点旧"，而是正式 `trader plan export` 会在 live observation 注入时直接报 `feature_count` 不匹配，随后 formal 训练 preflight 被拦住。
- 做完如何判断有没有用：
  - 后续协作者只看本节，就能知道"统一版本来源在哪里、哪些点必须一起同步、漏同步会怎么炸"。

- 当前正式原则：
  - RL observation 正式版本的统一来源，以 `share/contracts/model_version_contracts.py` 的 trader-aware 正式版本解析为准；`RL_OBSERVATION_SCHEMA_VERSION_FORMAL` 只保留 v10.3 历史常量语义，不再表示可服务回退。
  - 正式训练入口、正式 serving、正式 schedule、手工正式训练兼容外壳和正式文档，都应围绕这一按席位来源折算；不得在多个入口各自保留一份映射。
  - 当前四席正式训练、registry 与 serving 统一使用 v11；v10.3 只解释历史 artifact，正式消费者必须拒绝。
  - 人话：以后升级某席 RL 输入版本，先改统一按席位来源，再检查该席正式消费者，不再靠全仓库搜字符串碰运气。

- 当前正式消费者（升级时必须一起核对）：
  - `tools/run_rl_training_from_schedule.py`
  - `tools/run_rl_manual_compat_training.py`
  - `zservices/training/rl_training_runtime.py`
  - `zservices/training/rl_serving_runtime.py`
  - `runtime_data/trader_rl_incumbent_registry.json`
  - `reports/trader_plans/<latest_window_end>/trading_plan_*.json`

- 当前真实故障模式（必须记住）：
  - 训练默认值已切到新 observation；
  - 但 incumbent registry / RL serving 仍保留旧 `observation_schema_version` 与旧 `feature_count`；
  - 正式 `trader plan export` 刷新时，live observation 向量长度和 incumbent 合同不一致；
  - 最终报 `observation_contract_vector_mismatch`，并连带触发 `plan_input_consistency` 阻断 formal 训练。

- 完成升级的最小验收：
  - 训练 manifest 的 `observation_schema_version / observation_contract.feature_count` 正确；
  - 4 个 trader 的 incumbent registry 签名分别与其 trader-aware 正式契约一致；
  - `trader plan export` 可成功刷新最新窗口；
  - formal preflight 不再因 stale plan inputs 或 observation 向量合同不匹配而阻断。
  - 若输入已调整并生成新 observation 正式版本，但还没训练出该版本首批正式冠军，也不得宣称升级完成。

## 14）RL 动作与止盈止损职责边界（当前正式口径）

- 目标：
  - 把 RL 输出什么、风控层输出什么、冲突时谁优先，固定成一套正式边界。
- 为什么要做：
  - 如果 RL 自己学买卖，同时又让另一套止盈止损规则半路改动作，最直接的后果就是模型训练目标和正式执行语义打架，最后伤的是收益、回撤和可解释性。
- 做完如何判断有没有用：
  - 后续协作者只看本节，就能回答"RL 会不会直接输出阈值""动作和风控冲突时谁拍板""日志里该看哪类证据"。

- 当前正式分工：
  - RL 负责输出交易动作语义：
    - 买入 / 卖出 / 持有倾向
    - 目标仓位或目标持仓比例
  - 风控层负责提供止盈止损阈值与强制减风险判断：
    - 正式止损推荐口径：`TradingPolicy.stop_loss_policy` 对应的只读单票评估，训练侧以 `risk_pressure_semantics=formal_trading_policy_v1` 留痕。
    - 已退役历史口径：`RiskManager.check_stop_loss_take_profit(...)` 固定阈值止盈止损接口已退役删除，训练侧若读到 `risk_pressure_semantics=risk_manager_fixed_threshold_v1` 必须 fail-fast；不得再用于 legacy 对照、历史研究链兼容、显式回滚或 RL 训练 / research 主线。隔离研究链需要复盘时应按当前正式口径重建，不保留旧固定止盈业务兼容。
    - 单票或全局风控参数
  - RL 当前不会把"新的正式止盈止损阈值"当成主输出产物写回正式配置。
  - 人话：RL 主要回答"我想怎么持仓"，风控主要回答"现在是不是已经到了该保命或锁利润的线"。

- 当前正式冲突处理：
  - 正式生产计划和订单层若 RL 动作与止盈止损风控信号冲突，仍由下游风控优先；该优先级不得反向改写训练环境中的 policy RAW 模型动作。
  - `risk_pressure` 保留为 observation + 轻量 reward shaping + facts-only 诊断证据；正式 StopLoss 事实触发时，训练仍执行并评价 RL 原始目标仓位，用于暴露模型是主动降仓、硬扛还是逆势加仓，不得由环境预先裁剪后冒充模型能力。
  - 当 `risk_pressure_semantics=formal_trading_policy_v1` 时，训练环境只复用 TradingPolicy 的只读单票 `evaluate_stop_loss_signal(...)` 作为当时可得风险事实。该事实可进入 observation、轻量 reward 和诊断，但不得限制或改写 RL 目标仓位；涨跌停、停牌、T+1、现金和整手等真实执行约束保持不变。
  - `risk_response_summary` 必须基于模型原始目标仓位判断主动降仓、持有风险或逆势加仓。训练环境不得替模型减仓后再把结果记成模型的止损能力；正式下游风控仍可独立裁决，但不参与 policy RAW 晋级主证据。
  - 不得把 TradingPolicy 的完整计划裁剪、订单、仓位发布或 latest 写盘逻辑搬进训练环境，也不得新增另一套阈值、开关或 legacy 止盈语义。
  - 人话：训练考试要看模型原本会怎么做；真钱执行到了风控线，最终订单仍由正式下游先保命。

- 当前不允许的做法：
  - 不允许让 RL 一边输出动作，一边再把自己学出来的阈值静默写回正式风控配置。
  - 不允许在 trader 计划主链里出现"RL 建议继续加仓，但另一套隐藏止损逻辑替它悄悄卖出且无留痕"。
  - 不允许把 `risk_pressure_reward_scale` 开大到"基本替 RL 下答案"。

- 当前推荐的解释口径：
  - `risk_pressure_summary / risk_response_summary / sell_execution_summary`
    - 用于回答模型在风险面前是主动降仓、硬扛，还是逆势加仓；
    - 不用于反向修改正式动作语义。
  - 若后续要研究"per-trader 独立止盈止损阈值"：
    - 先作为显式治理配置进入；
    - 再验证是否真的减少 trader 风格打架；
    - 未验证前，不直接挂成默认正式行为。

## 15）RL runtime 内部依赖边界（2026-07-13）

- 正式入口仍固定为 `zservices/training/rl_training_runtime.py`、`lgbm_training_runtime.py` 与 `tools/run_rl_training_from_schedule.py`；不得为“减少文件数”新建平行 facade，也不得把领域模块合并回单体。
- `rl_training_runtime_*` 是同一 runtime 的内部实现。scheduler、计划生成和少量 preflight 的既有直连消费者已被白名单登记；任何新增生产消费者必须先说明它为何不能通过正式入口或既有服务边界访问。
- `tests/unit/zservices/test_training_jobs_direct_consumer_guard.py` 同时保护 tools/UI 和 `zservices` 外部消费者清单，防止内部 helper 再扩散到新的服务层。
- 该治理不改变 reward、observation、训练调度、模型晋级、产物目录或 latest/history/manifest；它只冻结依赖方向。是否合并某个 helper，必须以重复联改和稳定领域边界为证据，单靠文件数量不得推进。

## 16）执行身份解释边界（2026-11-06）

- `zservices.trading.named_seat_order_execution.interpret_execution_input_identity` 是当前执行身份公共解释入口，统一校验 scope、内部摘要、日期、执行语义以及 V2 `order_daily_digest`。
- 该入口只解释已有身份，不改写 V1、不把 V1 转换为 V2，也不创建新的摘要算法或 registry。
- V1 的 `daily_digest` 是否代表完整冻结行情或订单标的投影，必须在调用方提供实际冻结行情和订单集合后判定；缺少上下文时返回 `daily_scope=unknown`，调用方继续按原 fail-closed 语义处理。
- replay comparability、A receipt reader 和 F/A exact-date reader 已使用该入口完成公共校验迁移；三者仍保持各自历史语义和业务边界。
- 正式 `runtime_data/accounting/account_events.jsonl` 与 research A 的 append-only 账本都是账户事实源；账户快照、shadow resume 和恢复会读取其中的历史事件，其中的 V1 回执因此仍可能是当前账户连续恢复的历史祖先输入。V1 适配器不得按日期删除，只有未来存在经验证的不可变账本归档迁移且恢复复读通过时，才可重新评估退役。
- 完成所有消费者闭包、适用的可恢复归档验证和恢复复读前，不得删除 V1 reader 或历史生成物；不得把模型资产 retention index 当作回执归档索引。

## 17）recent F25D 双 seed 恢复边界（2026-11-06）

- `recent_fair25d` 允许与训练窗口相交；`research_current_overlap` 是必须保留的事实标签，不得在 seed2 恢复时再次要求评价窗口晚于训练截止日。
- seed2 只复用 seed1 已冻结的 25 个交易日、freshness facts、selector、PIT、账户 seed、费用/滑点、执行语义和 incumbent；仍拒绝缺失、日期不一致、滞后超过 3 个交易日、未预注册或 `post_training_oos` 口径。
  - 手工恢复 seed2 时，先核对 seed1 请求中的佣金、滑点和费用模型 ID 与回放报告实际执行身份一致。缺失或冲突时停止恢复，保留原请求和报告。
- request/result 的 freshness 核对只比较上述核心契约字段；报告允许追加明确的派生别名（例如 `evaluation_start`、`training_cutoff`），不得因派生字段差异误拒合法证据。
- 该修复只解除合法 seed1 的 seed2 准备阻塞，不启动学习、不写 registry/latest，也不代表模型能力提升；实际 seed2 仍沿现有 formal schedule 和双 seed gate 执行。
