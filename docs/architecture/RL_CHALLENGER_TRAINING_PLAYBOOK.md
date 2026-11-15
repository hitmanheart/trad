# 文件路径：docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md
# 文件名：RL_CHALLENGER_TRAINING_PLAYBOOK.md
# 文件职责：沉淀 RL challenger 研究/挑战阶段的方法、规则、成功经验与更新纪律，帮助新窗口 AI 复用已验证经验，减少重复试错。
#
# 开头注释：
# - 后续每次 RL 研究，只在“方法结论真的变了”时更新本文。
# - 不要把普通 batch 日志、单次漂亮 trial 数值或还没复现的直觉继续灌进本文。
# - 只记录三类内容：稳定规则、成功配置带、稳定反模式。

# RL Challenger 训练方法手册

## 结论小结

- 2026-08-08 起，正式 reward/动作兼容合同已迁移为 `causal_daily_mtm_net_fee_cash_accounted_v4`。本文所有涉及 H5/H10/H20/H60、未来峰值、未来回撤、旧 v2/v3 causal 或旧 reward pack 的带日期记录仅用于解释历史决策、冻结 incumbent 对比和提出因果参数假设；它们不是当前配置、白名单或可执行入口，不得复制回 schedule/runtime/env。
- 下文旧记录中的“当前基线”“允许启动”“进入下一 seed”等主动语态均以当时日期为准，现已失效；当前执行资格只看现行 schedule、共享 retired-pack 契约和 runtime fail-closed。
- 2026-08-03 起，rolling20 已整体退役。本文带日期历史实验中的旧数值只说明当时判断，不得被当前代码、Optuna、门禁、双种子、晋级或 UI 重新消费。
- 当前资格、身份版本和退役顺序以 `docs/architecture/RL_TRAINING_GOVERNANCE.md` 为唯一执行口径；本文带日期记录若与该母文档冲突，只保留为历史审计，不得按历史主动语态执行。
- 本文只记录“什么方法更容易做出可晋级 challenger”。
- 本文不记录具体调试过程、单次实验过程、阶段流水或临时结论。
- 新窗口 AI 进入 RL 研究时，应先继承本文经验，再读取当前窗口事实。

## 0.1）手动训练的 F25D 冻结与节奏

- 当前不启用每日或每周自动 RL 训练。四个 trader 的训练只能在 AI 窗口中基于明确假设手动发起；`config/training_schedule.json` 的 `enabled=false` 必须保持不变。
- 每次手动训练先解析“最新完整共同数据日” `E`，再固定最近连续 25 个交易日 `[E-24, E]` 为本轮 F25D。共同数据日必须同时满足 unified 行情、同日 selector/候选快照、训练所需 MarketEnv/板块事实和身份指纹可闭合；不能只因某一个文件更新就推进 `E`。
- 训练开始后，`E`、F25D 起止日、数据快照/selector/artifact 指纹和费用/执行语义全部冻结。训练期间出现更新数据不得改写本轮输入、重启本轮或产生第二个同批次窗口；新数据只能留给下一次人工运行。活动批次由既有 batch lock 防止重复启动。
- “3 个交易日”是新鲜度阈值，不是自动调度规则：
  - 已完成的 F25D 报告距其末日不超过 3 个交易日时，可以继续作为当前只读参考，不因每天更新而重训；但每次真正启动新的训练/评估，仍必须重新解析当时最新完整共同数据日并建立新的 F25D；
  - 超过 3 个交易日时，旧报告必须标记为 stale，下一次人工训练/评估必须刷新窗口，不得把旧窗口继续称为当前窗口；
  - 正在运行的批次不受该阈值追改，完成后再决定是否启动下一批。
- 训练使用包含 F25D 的最新 `80+45` 课程时，结果标记为 `research_current_overlap`：它可以回答“是否更适应当前市场”，但由于训练与评价重叠，不得称为独立未来泛化证明。显式 `recent_fair25d` lane 在 freshness facts、单候选预注册、完整身份和双 seed 共识均通过时，可以作为首次 registry 晋级证据；训练后 OOS 改为晋级后的持续监测和回退证据。
- F25D 比较至少保留费后收益、最大回撤、风险调整收益、换手/费用、身份完整性和 PIT 状态；不能只按单一收益率替换 incumbent。
- 推荐节奏：每周只读检查最新 F25D；约每 20--25 个交易日，或连续两次 F25D 明显落后且已有明确修复假设时，才考虑为四席同步形成 challenger。单次窗口落后不自动触发长训。

### 0.2）训练后 OOS 的最小研究入口

- 已完成的 challenger run 若要补做严格训练后 OOS，只能复用现有 `policy_raw_compare` sidecar builder / replay engine；适配入口为 `build_policy_raw_oos_recheck_request(...)`，不得另建第二套回放或账户链。
- 入口必须显式传入评价结束日，并从 run manifest 固定训练截止日；评价窗固定为截止日之后的最近连续 25 个交易日，评价窗起点不晚于训练截止日时直接阻断。
- 入口写入唯一的 `training_runs/<run_id>/policy_raw_compare/oos_recheck_<date>_<identity>/`，并在 request 中同时留痕 `training_as_of_date`、`evaluation_end_date`、`promotion_metric_scope=post_training_oos`。研究账户强制使用该 sidecar 下新建的 20 万隔离账户，禁止复用全局 current fair25d 账户、正式 accounting、registry、latest 或 manifest。
- 严格 OOS 还必须复用 run manifest 中完整且可验证的 `metadata.selector_replay_identity`，其 `status` 必须为 `ready`；缺失、过期或与评价日身份不一致时，适配器必须在写入任何 OOS sidecar 之前 fail-closed，返回明确阻断原因。禁止按评价日重建 current selector 或用当前 registry 补齐历史 selector 身份。
- CLI 沿用 `tools/run_rl_training_from_schedule.py --oos-run-dir <run目录> --oos-evaluation-end-date <YYYY-MM-DD>`，默认只读预检；`--post-training-oos-monitor` 也默认只读预检，明确追加 `--execute-oos-recheck` 才生成并消费研究 request。预检不重建 selector、不创建账户，不能替代实际评价；执行和旧请求重用纪律以 `RL_TRAINING_GOVERNANCE.md` 为准。单席或单次结果不能代表四席双 seed 晋级，也不能单凭绝对收益宣称盈利提升。
- 统一 scheduler 接线使用明确的 `research_only_policy_raw_oos` request；scheduler 只编排 ResearchJobStore，`scheduler_iofast` 复用本节既有 sidecar builder/replay engine。该请求的 receipt 只证明 OOS 研究产物 ready/blocked/failed，不生成 formal 命名 RAW 产物，不写 registry/latest/account/订单/计划；输入契约失败直接收口，不能用邻日、当前 registry 或 `TRADING_PLAN_OFFLINE_EVAL` 兼容分支补齐。

## 1）定位与边界

- 本文只负责：
  - challenger 研究阶段的稳定方法规则；
  - 4 trader 共享骨架与个性参数的经验边界；
  - 已被历史结果反复支持的成功经验；
  - 已重复出现的稳定反模式。
- 本文不替代：
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md` 的正式治理；
  - `docs/architecture/RL_MAINLINE_GUIDE.md` 的正式主线入口；
  - `docs/architecture/PROJECT_CONTRACTS.md` 的正式发布契约。
- 人话：
  - 这是一份“经验手册”，不是“本轮工作纪要”。

## 2）稳定方法规则

- 规则 0：先证实 RL policy RAW 动态策略变强，再独立验证 formal 生产可用性。
  - RAW 比较固定 selector、窗口、真实行情、费用/滑点和账户约束，只比较模型原始目标仓位/动作轨迹的收益、回撤、风险调整收益、换手和持有行为。
  - paired RAW 是模型冠军晋级依据；formal 不参与模型强弱判定，只检查生产接线安全，并把 `RAW -> formal` 的变化归因给 sizing、Team Gate、risk、执行或资金映射。
  - RAW 胜、formal 收益弱时仍晋级模型；formal 只有出现资金、订单、仓位、数据契约或执行安全异常时才阻止生产接线，且不得否认 RAW 冠军身份。
  - 固定持有后验只回答“选中了什么”，本地学习意图影子只回答独立 producer 的行为；二者都不是动态 policy RAW。
  - policy RAW 回放只读取 `rl_target_position_seat_local`，按 `seat_to_account_position_scale` 转成账户目标后复用同一个 A 股订单转换与 T+1 撮合；保留现金、整手、费用和滑点，排除 sizing、仲裁、Team Gate、rebalance scheduler 与 formal risk target transform。当前持仓必须由 RL serving 显式输出目标仓位；目标不变是有效 `hold`，若席位账本持仓未出现在 RAW signals 中则证据不完整，拒绝报告但不判模型失败。
  - sidecar 请求与结果固定写在 run 内 `policy_raw_compare/`，文件名分别为 `policy_raw_compare_request.json` 与 `policy_raw_compare_result.json`；不得再生成会被误读为晋级证据的 formal 命名 RAW 产物。

- 规则 1：研究阶段先追“可晋级 challenger”，不是先追某个绝对收益数字。
  - 关键问题是：在同窗、同语义、相对 incumbent 下，是否已经出现结构性更优 challenger。
- 规则 2：所有赚钱对比必须同窗。
  - 不允许拿新模型的近期表现去对比 incumbent 的历史表现。
  - 历史冠军自己的旧窗口成绩，不得当作未来每一轮研究的永久基线。
  - 当前 challenger 是否更强，默认必须回到当前近期同窗、同语义的 paired policy RAW fairness compare 重新判断。
  - 若生产计划不足而使用研究链补证，必须在同一隔离 20 万账户、同一最近连续 25d、同一 selection 日期语义下，成对重建 incumbent 与 challenger 计划；模型能力 compare 固定 `evaluation_seat_allocation_mode=equal_seat`，即四个 seat 各占全账户 25%（每席 5 万元），消除资金倾斜噪音。sidecar 的 `trader_types` 只包含 `stable / trend / opportunistic / explorer`；团队组合 `default` 不属于独立席位，禁止混入 equal-seat RAW 请求。研究链只替代公平证据来源，不替代正式 model gate、registry write gate 与冠军登记留痕。
  - `equal_seat` 只是一致的 trader 资金条件，不是股票 `equal_weight` 基线。研究固定 20 万初始资本、四席各自独立 5 万元权益且盈亏不跨席；生产当前也固定四席等权，但按真实账户净值和共享现金计算预算。fair25d 结果不得反向参与本窗口资金分配，也不驱动当前生产资金。
  - 研究 fallback 的账户与派生产物必须留在 run / research 专属目录；不得用正式 `runtime_data/accounting` 充当研究账户，也不得刷新正式 latest。现任冠军的普通 current-incumbents fair25d 只能回答“冠军当前多强”，不能单边证明 challenger 可晋级。
  - paired policy RAW sidecar 除汇总指标外，必须为 challenger 与 incumbent 分别保留同一 replay 产生的轨迹引用：逐日组合净值、成交、订单和费用事实。轨迹只用于模型能力归因，不改变 registry write gate 或正式交易行为。
  - paired policy RAW sidecar 的 replay 必须覆盖“评价窗前 1 个真实交易日 + 最近连续 25 个评价交易日”；预滚动日只用于把首批目标仓位订单带入评价首日账户，offline eval 不得把它计入 25d 收益。双 lane 的 selector snapshot 与 20 万账户 seed 内容摘要必须非空且一致，不一致即拒绝 compare。
  - paired policy RAW 晋级及 seed2 启动都必须携带 `policy_raw_equal_seat_200k_four_50k_nav_v2`：总本金20万元、四席各自独立5万元且空仓起步。缺契约或历史四席各4.5万元的 compare 只能审计，不能触发额外训练或 registry 写入。
  - 轨迹产物必须随 training run 落在 `policy_raw_compare/trajectories/<lane>/`，并带 `run_id / trader_type / horizon / plan_root / window`；不得复用全局 `paper_trading_last`，也不得写入正式 `runtime_data/accounting/*`。
  - 研究 sidecar 中断后，原 attempt 的 request、结果和计划根目录必须保留；恢复仅可复用同一冻结输入下已经完整的计划与滚动账户快照。不得因轨迹文件尚未生成而关闭请求已声明的 `use_resume`，更不得重复追加已结算的历史成交。若滚动账户快照已损坏或无法由同一账本恢复，应显式失败并以新的、可追溯 attempt 重建，不能把残缺窗口包装成公平证据。
  - `equal_seat` 滚动研究账户的卖出必须按 `seat_id + symbol` 的该席实际持仓上限执行；不得用全账户同票总持仓替代。其他席的股票和卖出回款不得转移给发出订单的席位；席位内可卖数量不足时只允许部分成交或跳过。
  - `rebuild_all_with_current_incumbents` 任何计划生成异常都必须 fail-closed：报告写为 `status=error / reason=rebuild_all_plan_generation_errors`，不得继续生成 offline eval，或成为 current fair25d、权重、训练、晋级证据。
  - policy RAW sidecar 开始回放前必须重新核验候选 registry 指向的 manifest 为 `status=completed` 且 artifact 身份一致；普通候选要求 registry、manifest、artifact 三方严格相等，只有现有确定性迁移契约已证明等价时，才允许 registry 正式发布身份与 manifest 源 artifact 身份不同。未完成或身份不一致时只写入 blocked 结果，待同一冻结输入下重试，不生成半成品公平计划。
  - 若数值来自 training manifest 内部的 `compare_baseline_source=explicit_metadata`、`compare` 摘要或类似训练侧对照卡，只能当训练侧诊断摘要，不能直接当当前 formal-current 公平基线。
  - 当前是否可替换 incumbent，只认本轮 training run 内 challenger/incumbent 成对生成的 paired policy RAW compare；训练 manifest 的早期摘要只负责解释，不得替代最终 paired evidence。
  - 若当前问题是“现任 incumbent 自己在最近连续交易日 `25d`、`formal-current` 下表现如何”，唯一入口是 `resolve_current_research_fair25d_evidence(...)`。它从同一个指纹化 replay 根解析 replay 与 `offline_eval_reports/*.json`，并核验 `plan_root`、current selector/RL 身份、equal-seat 20 万连续账户和 25d 契约；调用方不得自行按文件名或更新时间挑报告。
    - `formal-current` 重建还必须冻结并透传 selector 版本/manifest 与每席 RL 的 `artifact_id / run_id / manifest / signature_digest`；回放身份还必须纳入逐日 selector 快照和研究账户种子的内容摘要，不能只比较路径或模型名。回放必须逐日核验计划内实际加载身份。任一缺失或不一致时，报告只可作诊断，`can_be_used_for_replace_decision=false`，不得作为训练优先级、挑战者晋级或资金权重证据。
    - research replay 为避免污染正式 history 写出的 `artifacts.research_snapshot` 与既有 `artifacts.history` 都是同一 offline-eval 的可追溯载体；权重消费者只可读取通过上述身份核验且 fair25d qualification 为 `ok` 的任一载体，禁止为了兼容旧读法复制或覆盖正式 history。
  - 开跑前最小核对项只有 3 个：
    - 训练 `as_of_date` 是否已固定
    - formal 候选池是否已显式绑定同日 canonical history 快照；候选池 / selection artifact `as_of_date` 是否与训练日一致
    - compare baseline / fairness replay 的 `as_of_date` 与 `window_end` 是否与本轮公平确认口径一致
  - 这 3 项只要有 1 项没对齐，本轮最多只能叫 discovery / wide-search 结果，不能叫“已完成同窗公平打赢 incumbent”。
- 规则 3：research objective 默认先贴真钱 after-fee 语义。
  - 默认优先 `formal_money_primary_v1`。
  - `formal_money_hold_primary_v1` 只在真钱可行性已经成立后，再用于 holding 风格专项优化。
- 规则 3.1：research 发现与冠军晋级分工明确。
  - Optuna / discovery 使用训练侧费后收益寻找方向，不得直接晋级。
  - 当前 `fair25d` 只回答近期市场适应性和动作归因；显式 `recent_fair25d` lane 在同一冻结 selector / 账户 / 费用 / 执行语义、PIT、模型身份和 freshness facts 下，通过 paired policy RAW 双 seed 共识与独立安全底线时，可支持首次冠军晋级。`research_current_overlap` 必须保留为事实标签，不得称为独立 OOS。
  - 未声明为 `recent_fair25d` 的 overlap 结果、缺 freshness facts 的结果和 `post_training_oos` 结果不能触发首次晋级；训练后 OOS 只用于晋级后的监测和回退。没有合格 recent F25D 或双 seed 时必须保留 incumbent。
  - 费后相对收益是模型强弱主目标；回撤、换手、胜率和风险调整收益用于解释和有限相对权衡，PIT、身份和数据完整性是当前明确硬底线。绝对风险、尾部损失、成本和流动性只有在已有风险预算/执行契约提供可验证上限时才可硬阻断，不能凭空补一个精确阈值；不要求所有指标同时改善。
  - rolling20 整体已退役；旧 run 中的相关字段只作历史审计，不得重新进入当前读板或判断。
- `smoke_precheck` 只验证训练输入、环境和最小 rollout 是否可运行，固定不可作为晋级或赚钱结论；它不得默认跑多窗口读板或 fair25d formal replay。smoke 未显式覆盖时 broad/fine 池仍各自限制为最多 20 只；为验证池规模假设而显式传入 `--max-broad-symbols` / `--max-fine-symbols` 时，CLI 值必须原样进入 planned meta 与 manifest，不得再被 smoke 默认上限覆盖。只有进入正式 challenger 的候选，才运行成本较高的同窗证据。
- 规则 4：quality guard 的作用是保护真钱质量，不是提前否定整条研究链。
  - 默认优先 `formal_quality_guard_v2_wide_v1`。
- 规则 5：出现系统性 execution / fill collapse 时，先改结构，不机械加预算。
- 规则 5.1：训练量升级要排在“结构已成立”之后。
  - 只有当 same-window / same-semantic / fixed-artifact 下，费后收益方向成立、fill 未塌，但只是还没稳定打赢 incumbent 时，才优先考虑把研究量升级到更高 timesteps。
  - 若当前仍表现为负费后收益、低 fill、高 blocked，第一决策应是改 `objective / reward / selection artifact / execution semantics`，不是先加 timesteps。
- 规则 6：正式晋级继续看 relative incumbent 的结构性改进。
  - 若 challenger 在同窗、同语义下已结构性打赢 incumbent，不应被绝对收益阈值机械卡死。
- 规则 7：同一个 `optimization_pack_id`，不等于同一套训练语义。
  - 若当前 base schedule / reward contract / action bucket / holding 偏好，已经和历史强冠军 manifest 不一致，本轮不得口头称为“复现历史强结构”。
  - 进入 explorer 研究前，至少应比对 4 组事实：
    - `reward_params_effective`
    - `seat_target_position_buckets_effective`
    - `fine_selection_priority_ratio`
    - 训练课程窗口（`window_days=80`、`recent_adaptation_window_days=45`）；最新 F25D 为独立 25 日比较窗，`current_market_window_days` 只作兼容字段
  - 若这些关键语义已漂移，本轮应按“新结构研究”理解，而不是把旧冠军经验机械外推。

## 3）4 Trader 的共享骨架与个性边界

### 4.1 该共享的

- observation / env / action 主骨架可以共享。
- 训练课程主框架可以共享。
- same-pool repeat 语义可以共享。
- challenger 的验收视角可以共享：
  - after-fee
  - drawdown
  - fill / blocked / friction

### 4.2 不该强行共享的

- `preferred_holding_count_*`
- `holding_count_penalty_coef`
- `turnover_penalty_coef`
- `fine_selection_priority_ratio`
- `fine_selection_min_ordered_count`
- `fine_selection_backfill_shuffle`
- `ent_coef` / continuation scales
- trader 风格目标

方法结论：

- 4 个 trader 可以共享训练骨架。
- 4 个 trader 不应被训练成同一种性格。
- 当前总体设计应继续坚持“共享骨架 + trader 个性参数分流”。

## 4）已验证的成功经验

### 5.1 共享经验

- 历史已晋级冠军普遍保留 `selection_mode=reused_artifact` 与 same-pool 语义。
  - 经验含义：固定候选池、减少票池抖动，通常更有利于公平 compare 和 challenger 判断。
- 显式人工阶段续训的 `best-so-far` 父模型只能来自 `quality_gate_passed=true` 且 `evidence_gate_passed=true` 的已确认候选；formal same-pool repeat 用于独立 seed confirm 时不得采用该续训路径，只能复用候选池身份。
  - 经验含义：失败 repeat 可以保留为诊断证据，但不能被当成下一轮续训起点继续放大；独立 confirm 也不能把前一 confirm 变成父模型。
- formal 两种子 confirm 必须原子执行：启动前冻结旧冠军身份，repeat 1 禁止 registry 写入，repeat 2 仍与同一旧冠军成对比较；只有 cross-seed consensus 通过后才允许写一次冠军登记。任何“第二个 seed 对第一个 seed”的链式比较都不是有效晋级证据。
- 当 4 个 trader 里只有 1 个 trader 明显偏弱时，优先策略通常是 weakest-trader-first。
  - 经验含义：研究资源应先打主矛盾，不要平均摊薄。
- 能稳定产出强冠军的 trader，通常不是靠“更多随机搜索”赢出来的，而是靠“共享课程正确 + 个性参数贴合 trader 风格”。
- 当近期弱 trader 的 research run 已经出现系统性负 `after_fee`、低 `fill` 或 paired policy RAW 明显落后时，优先复盘失败结构，再决定是否值得追加百万步以上训练量。
  - 经验含义：训练量是放大器，不是纠偏器；方向错了，先烧更多 budget 往往只会更稳定地失败。
- selector 周度质量快检按窗口长度判断样本是否充分：4 周窗口需要 4 个实际成熟周样本，12 周窗口需要 12 个；同一批最近 4 周不能同时证明短期和 12 周持续性。任一 20d 窗口样本不足时，状态优先为 `insufficient`，不得据此输出“持续偏弱”或暂停高预算建议。未来 replay 行按实际 `latest_as_of_date` 排除，`week_end` 只表示日历周界，可能晚于数据截止日；旧摘要缺少实际数据日时，继续按 `week_end` 保守排除。该快检只影响训练优先级人工判断，不是自动训练或正式晋级门禁。

### 5.2 stable / trend / opportunistic

- 这 3 类 trader 的历史强冠军说明：当前总体训练主线是成立的。
- 对已强 trader，更有效的经验不是频繁重写主线，而是优先判断有没有新 challenger 真正打赢 incumbent。
- 对这 3 类 trader，研究重点通常不在“重新证明主线是否成立”，而在“是否出现可替换现任冠军的新 challenger”。
- 2026-07-02 trend 复盘补充：`hold_realign` 参数带把目标推向 3-7 个持仓，但当前 25d 计划层每日信号中位约 3 个，且弱点更集中在回撤和趋势回吐，不是简单持仓数量不足。下一轮 trend 不应继续原样加大 `hold_realign` 预算，优先使用较短确认和执行可行的窄参数带，例如 `schedule_overrides_trend_hold_exec_prefix_narrow_nt54_v1`，验收看 rolling20、25d total_return、回撤和 fill 是否同步改善。
- 2026-07-02 `narrow_nt54` 4-trial 结果补充：该参数带 4/4 `quality_gate=false`，best objective 仍为负，best rolling20 after-fee 约 `-3.08%`，best after-fee total 约 `-12.02%`，trial_003 也未扭转结论（rolling20 约 `-2.74%`，after-fee total 约 `-10.98%`）。执行 fill 并非主崩点，但实际持仓 p50 约 `2.85~3.63` 天，和 trend 的 20d 风格目标明显错位；后续不应继续给 `narrow_nt54` 原样加 trial / timesteps，优先转向 trend 候选池质量、reward 持仓语义、卖点回吐与趋势确认错位诊断。
- 2026-07-02 `rl_trend_20260702_015644_47553` formal-current sidecar 复盘补充：训练与 sidecar 证据链可用，25d plan coverage=1.0，candidate total_return 约 `7.14%` 略高于 incumbent `6.67%`，但 rolling20_p50 从 incumbent 约 `10.85%` 降到 `8.73%`，max_drawdown 从约 `-5.27%` 恶化到 `-13.04%`，不得晋级。manifest 显示 stop_loss 压力下 de-risk rate 仅约 `41.65%`、adding-risk rate 约 `58.10%`，buy fill 约 `48.41%`，持仓 p50 约 `3.51` 天；下一轮优先使用 `schedule_overrides_trend_risk_exit_repair_v1` 做短确认，先修止损压力下加风险、买入过密和趋势持有节奏，不直接扩大 `narrow_nt54` 或原样长跑。
- 2026-07-03 上帝视角复盘补充：2026-05-22 至 2026-06-26 同窗内，trend selector 前排 10d/20d 后验收益有明显赚钱能力（10d p50 约 `4.60%`、20d p50 约 `11.75%`），`rl_trend_20260702_015644_47553` 计划买入票的 10d/20d 后验收益也偏强（10d p50 约 `6.60%`、20d p50 约 `14.88%`），但 RL 实际持有约 `3.51d` 且回撤恶化。若当前 `schedule_overrides_trend_risk_exit_repair_v1` 仍无法晋级，下一轮应转向 `schedule_overrides_trend_trend_capture_v1` 这类 8-16 天趋势收益捕获参数带，验证能否吃到 10d/20d 趋势肉并同时压住回撤；不要继续原样短持有参数带加 trial。
- 2026-07-08 trend 正式晋级经验补充：`trader_rl_trend_2026-07-03_rl_trend_20260707_215447_7142` 在 formal-current 同窗 `2026-05-29` 至 `2026-07-03`、20 万账户、plan coverage=1.0 下正式晋级，challenger rolling20_p50 约 `16.68%`、25d total_return 约 `17.38%`、max_drawdown 约 `-7.94%`，明显优于 incumbent rolling20_p50 约 `5.62%`、25d total_return 约 `5.18%`、max_drawdown 约 `-8.21%`。本次成功更支持以下结构：沿用 formal 80d 课程与 `same_pool`/`selection_mode=reused_artifact`，保留候选池日期、compare window、账户语义一致；当时使用的历史 pack `trend_reward_regression_v1_1` 让 reward 关注 10d/20d 趋势收益、回撤回吐和执行摩擦；关闭 incumbent warm start，用 scratch challenger 给模型跳出旧冠军局部最优。该历史 pack 现已退役且不可执行，只用于解释旧 manifest，不得作为当前训练入口。经验边界：这不代表应恢复默认周期自动 scratch 周训；周期自动入口仍按治理规则退休，后续需要从零 challenger 时应显式启动，并继续走 challenger vs incumbent 的 formal-current 晋级链。
  - 当需要验证当前日期下的窄池训练量而不是复用旧日期 selection artifact 时，正式入口可显式传 `--max-broad-symbols` / `--max-fine-symbols`。该覆盖只对本次 run 生效，必须写入 manifest；不得改默认 schedule，也不得把不同 as_of 的旧训练池拿来绕过同日 baseline 保护。
  - 可复用判断：这次不是“随机多跑出了好模型”，而是先用上帝视角确认 trend selector/计划买入票本身有 10d/20d alpha，再把 RL 从短持有/频繁切换纠偏到趋势收益捕获。后续其他 trader 也应先判断候选池是否有肉，再决定调 selector、reward、持有/卖点，还是扩大训练量。
  - 有效动作：formal 课程、same-pool、reused artifact、20 万账户和 compare window 保持不变，降低了证据漂移；reward pack 指向趋势肉、回撤回吐、执行摩擦；scratch challenger 用于跳出旧冠军局部最优。
  - 反面经验：不要把 `preferred_holding_count_min/max` 当成单笔持有天数主旋钮；不要在 after-fee/rolling20/fill 仍差时机械加 timesteps；不要把 training-side 好数值替代 formal-current 同窗晋级证据。
  - 迁移边界：stable/explorer/opportunistic 不能照抄 trend 的 8-16 天趋势捕获参数。应先按各自最新 fair25d 和候选池后验收益确认弱点来源，再决定是否采用 scratch、reward regression、selector 修复或风控/执行一致性修复。
- 2026-07-08 stable 训练等待期 no-write 复盘补充：最新有效 fair25d 同窗 `2026-06-02` 至 `2026-07-07` 中，stable current incumbent 25d total_return 约 `0.88%`、rolling20_p50 约 `4.65%`，是当前主要未达标 trader。候选池后验显示 stable current 前排存在明显排序方向问题：top10 的 5d/10d/20d 后验 p50 约 `-2.50%/-3.24%/-6.51%`，top20 的 20d p50 约 `-6.18%`；计划买入票 p50 rank 约 `78`，说明 RL 已部分绕开最弱前排，但 20d 后验仍偏负，不能只靠原样加 timesteps 解决。`runtime_data/candidate_generation_registry__global.json` 当前正式 current 仅覆盖 opportunistic/explorer，stable 仍走 `zservices/trading/trader_universe_policy.py` 默认超大市值/低波动/轻正动量语义；当前 `schedule_overrides_stable_exec_confirm_v1` reused-artifact 短确认训练也明确复用这份 2026-07-07 current candidate snapshot，并未验证新的 stable selector 方向。旧 challenger 里的 stable 预览仍保留大市值偏置，no-write 重排序并未改善。按项目真实 `rank_universe_for_trader` 复算，“降低超大市值偏置 + 提高正动量/可交易波动”的 stable 候选方向明显优于 current，但还不能直接当达标证据：`stable_candidate_anti_giant_v1` top20 的 10d/20d p50 约 `9.42%/2.94%`、top50 的 10d/20d p50 约 `8.52%/5.61%`，优于 current top20 `-3.09%/-6.18%` 和 top50 `-0.03%/-3.18%`；旧 stable challenger preview 的 top20 20d p50 仍约 `-6.18%`，不应提升为正式 current。若当前短确认训练完成后仍不可晋级，下一步优先做 stable selector / candidate_generation challenger 配置的 shadow 验证，再配套 RL 训练；不要原样继续 Optuna。
- 2026-07-09 stable 正式晋级经验补充：`trader_rl_stable_2026-07-07_rl_stable_20260708_211428_8961` 在 formal-current 同窗 `2026-06-02` 至 `2026-07-07`、20 万账户、plan coverage=1.0、effective_25d_evidence=ok 下替换旧 stable 冠军。challenger rolling20_p50 约 `14.07%`、25d total_return 约 `12.42%`、max_drawdown 约 `-4.35%`，优于 incumbent rolling20_p50 约 `4.65%`、25d total_return 约 `0.88%`、max_drawdown 约 `-7.49%`；no-write model gate 复算为 `model_gate_passed`，registry write gate 为 `promotion_and_compare_summary_ready`。本次成功的关键不是继续加训练量，而是先补齐同窗 sidecar/offline_eval，再把补证后的 challenger-vs-incumbent 事实送回晋级判断；Optuna summary 曾因 `drawdown_guard_missing` / `challenger_compare_summary_not_ready` 把强模型标成 quality failed，这类情况应先判断为“晋级链补证/回灌缺口”，不能机械转入下一轮训练。经验边界：stable 本轮仍复用既有候选池，说明 RL 可在弱前排中绕开一部分弱票，但不否定后续还要继续做 stable selector shadow；若未来 stable fair25d 再次低于阈值，仍应先拆 selector、交易计划、风控与执行摩擦，不把本次参数当永久模板。
  - 2026-07-09 启动阻断补充：若新 stable 冠军的原始 manifest 仍保留 `registry_write_enabled=false` / `research_only` 等补证前身份，但 `trader_rl_incumbent_registry.json` 已登记 promoted=true、quality/evidence ready、25d plan coverage=1.0 和 formal offline_eval 报告路径，正式续训 resolver 必须以 registry current 为准，不得退回 fallback best。否则会触发 `formal_fallback_incumbent_continue_blocked`，这属于父模型身份读取问题，不是 stable 模型能力失败。
- 历史口径阅读纪律（2026-07-28 修订）：下列 2026-07-20 至 2026-07-27 记录中的旧 `RAW/formal`、`RAW intent` 和“有效信号日”仅保留为当时排查过程，不是当前入口或当前业务定义。旧 RAW 包装已退役；`learning_intent_independent_producer_shadow_v1` 只能称为本地学习意图影子，不能等同 RL RAW 或解释正式下游损耗；旧“有效信号日”一律按“非 HOLD 活跃日”阅读，HOLD 仍是有效策略决策。任何当前结论必须以 2026-07-27 语义收口、现行 fair25d 有效决策字段和 `PROJECT_CONTRACTS.md` 为准。
- 2026-07-20 trend 下游仓位归因补充：在 `2026-06-12` 至 `2026-07-17`、同一 formal 计划和逐日单席 4.5 万账户快照下，58 次“formal target 高于有效 local intent”的 `research_local_intent_cap_v1` 截断，并未提高主指标：formal 25d 配对收益约 `-4.84%`，cap 约 `-5.24%`；cap 最大回撤约 `-8.95%` 优于 formal 约 `-11.12%`，但夏普更差、正收益日更少。此前通用 offline-eval 的 `+4.04pct` 结果因未继承该单席逐日快照口径而作废，不得引用。结论：不得据 RAW/formal 差异直接弱化止损、总敞口、单票上限、Team Gate，或把 local intent 直接升为 formal 上限；RAW 略优于 formal 的原因至少不只仓位放大，下一步应拆查 adapter 的交易表达与持仓/退出差异。
- 2026-07-21 trend 最新同窗 RAW/formal 复核：在 `2026-06-12` 至 `2026-07-17`、25 个完整快照日、冻结 current trend 冠军和隔离 20 万元 `team_equal_seat` 账户下，RAW 为 `-8.79%`、formal 为 `-12.27%`，RAW/formal 最大回撤为 `-12.57%/-16.14%`；RAW 较强日 `13`，formal 较强日 `6`。formal 平均投入反而更高（`46.9%` 对 `41.8%`），不能归因为“仓位太低”。归因中 `position_sizing_formal_boundary_keep_policy_target` 覆盖 18 日/35 行，且 13 行出现 RAW 正仓被 formal 置零；但该发现不能推翻 2026-07-20 `research_local_intent_cap_v1` 的同源反证。当前结论仍是：local intent 只作研究与诊断，正式 target owner 不变；下一轮 trend 应优先拆查 adapter 的交易表达、持仓与退出差异，不能直接放松止损、总敞口、单票上限或把 local intent 转正。
- 2026-07-21 trend 行为路径复核：同一窗口 79 条 source-formal 信号的 `local_intended_target_position_before_position_sizing` 与 `local_action_intent_before_h3_team_gate_orders` 均来自 `learning_intent_independent_producer_shadow_v1`，不是可直接等同于 RL policy action 的字段。其 46 条 local `reduce` 中，正式 seat 只有 18 条 `held_keep`、19 条转为缺失/退出链、9 条仍为 `active_buy`；formal target 高于 local 48 条、低于 local 17 条、把正 local 置零 13 条。此结果解释了 RAW/formal 差异的候选行为断点，但不证明独立 producer、RL 或任一正式约束谁应取代谁。后续任何 trend 训练诊断必须先报告 local 来源；只有在冻结冠军、同窗逐日账户和独立窗口下，对一个明确 held-action 表达做单变量 research replay 改善后，才可讨论正式契约调整。
- 2026-07-21 候选机会边界与 RAW/formal 口径补充（2026-07-30 更新为 v2.9；以下为当时历史口径）：机会边界只能读取同一 fair25d 冻结快照中的 `stock_selection_by_trader.<trader>.selected_symbols`，不得与 live/旧 candidate history 混读。当前必须分开读取 selector 事后机会边界、RL 实际 slots 可达边界和 RL 正目标选股固定持有三层；先判断候选集合是否曾包含机会，再看这些事后机会有多少进入 RL，最后判断 RL 是否选中可达机会。三层复用成熟后验、T+1 开盘、正式费用/滑点和统一 H5，并把每个 trader 归一化为独立 5 万元席位账户，保留该席正式单票上限、总敞口、最多下单数和一手约束；20 万元 equal-seat fair25d 只提供同源冻结身份，整户收益分母和历史生产动态权重不得进入机会质量。selector 池比 RL 槽位更大，上帝视角 oracle 天然更容易从中挑出少数赢家，因此两者比值只能叫“事后机会覆盖”，低值不得单独解释为投影错误、扩槽依据或训练触发；必须再看 rank IC、TopK、排名分段收益和跨窗稳定性。RL 正目标固定持有只回答选中了哪些股票，不等同 RAW 动态策略或 formal 动态执行。统一 H5 不替代各 trader 的长期风格时域。该段的“fair25d 只作诊断、晋级必须训练后 OOS”属于当时口径，当前首次晋级改按治理母文档的合格 `recent_fair25d` + 双 seed 决策表；`post_training_oos` 只用于晋级后监测和回退。不得用固定持有、正向 signal clone 或本地意图影子冒充正式动态策略。
- 2026-07-22 current-incumbent `20d` 机会边界复权修正：`2026-07-21` 的数值受紧凑 `YYYYMMDD` 复权日期解析缺陷影响，全部退休。该阶段的 `v2` 运行期输出已退役，待环境删除策略放行后物理删除；下列数值仅保留为历史判断留痕，不能再读取或用作当前证据：stable 候选 hindsight 上限 / 已选固定持有约 `+5.80% / -0.52%`，trend 约 `+32.75% / +5.47%`，explorer 约 `+15.85% / -0.97%`。旧 `formal signal clone` 的第三个数值因不携带连续账户与订单级执行，已随 v2.2 退役，不得用于动态持有、退出或正式收益结论。三席的选入捕获率均为负。结论：stable 首要检查候选/选入质量；trend 的持有与退出表达须另走 frozen fair25d RAW/formal 归因；explorer 当时的“等待短标签成熟证据”已由后续四折 prequential 补证取代，现应在同源 current-selector 输入下检查入场/选入表达。该边界只证明候选集合曾存在可捕获机会，不能放松正式风险或下游规则。
- 2026-07-22 stable 下游仓位截断双窗结论已退休：其旧 direct RAW/formal 输入未与当前 fair25d 的冻结计划、连续账户和 selector 版本同源，不能再用于 stable 的仓位、持仓或退出判断。若要重做，只能走 fair25d-reference 同源归因，并以正式 offline_eval 作 formal 基线。
- 2026-07-23 stable 当前窗口 reward 候选正式晋级：`stable_short_horizon_capture_candidate_v1` 只把 multi-horizon reward 从 stable 默认的偏 `20d` 权重改为 `h5/h10/h20/h60=20%/50%/30%/0%`，保留 gamma、回撤、extension、early-peak、候选池、费用、风险线、仓位桶和训练课程。以冻结的 `2026-07-20` selector、`2026-06-17` 至 `2026-07-22` formal-current 25d、隔离 20 万元 equal-seat 账户和 same-pool 双 seed 对冻结旧冠军完成比较：seed15401 的 25d / rolling20 p50 / RAR / MDD 为约 `-0.05% / -0.03% / -0.13 / -1.18%`，仍优于旧冠军约 `-0.38% / -0.51% / -0.86 / -1.61%`；预定 serving 的 seed15402 为约 `+0.42% / +0.45% / +1.16 / -1.01%`，费用亦更低。两轮 coverage=1.0、25 天有效决策、selector 与账户指纹一致，cross-seed consensus 通过后唯一 registry 写入新冠军 `trader_rl_stable_2026-07-22_rl_stable_20260723_171050_1175`。经验边界：这证明当前窗口的 reward 表达优于旧冠军，不把 stable 改成固定短持仓 trader；stable 的长期角色仍是稳健质量持有。2026-07-31 续训配置审计确认当前 v11 冠军仍使用该 pack，因此它已收敛为 stable 当前正式续训基线，旧 `stable_reward_regression_v2` 退出普通 formal 白名单；未来要修改这一长期风格，必须先以至少两个独立窗口的同源持有期剖面证明收益、胜率和回撤质量一致改善。
- 2026-07-24 opportunistic 仓位尺度双窗研究：在冻结 current selector、当前冠军、正式费用和隔离20万元 equal-seat 连续账户下，临时 plan root 的 `1.2x` 席位内仓位尺度在两个不重叠窗口都优于 `1.0x`，而 `1.4x` 已显示风险调整收益回落。窗口 A（`2026-06-17` 至 `2026-07-22`）的 `1.0x/1.2x/1.4x` 为收益 `+2.50%/+3.28%/+3.36%`、MDD `-0.57%/-0.70%/-0.90%`、Sharpe `5.69/6.08/5.30`；窗口 B（`2026-05-22` 至 `2026-06-25`）为收益 `+0.390%/+0.544%/+0.504%`、MDD `-0.803%/-1.057%/-1.221%`、Sharpe `0.816/0.874/0.745`。同源机会边界显示 selector 排名仍有正向信息、动态退出相对固定 H5 只少约 `0.58pct`，因此当前更强线索是未用尽风险额度下的仓位偏轻。边界：该结论只用于提出 RL 层仓位表达假设；不得新增下游 `1.2x` 放大器、不得越过 PositionSizing 的 cap/shrink 契约、不得写正式 SSOT/registry/资金或订单。若找不到只影响 RL 自身动作表达且可成对验证的单变量，状态为“已补证，等待新假设”，不得以该研究结果直接启动双 seed challenger。
- 2026-07-24 opportunistic 无效动作假设补证：小池 smoke（20 个候选）出现 `lot_size_blocked=0`、成交金额完成率约 `84.1%`，不能反证旧冠军训练的平均 `lot_size_blocked=8.52`、完成率约 `62.6%`，因为两者候选池规模不同。尝试复用冠军 `2026-07-14` 的 240/200 冻结池时，训练前检查发现该日正式计划绑定的 market-env 已过期，按契约拒绝以当前运行态伪造历史计划，未产出模型。结论：当前不修改 `invalid_action_penalty`；后续只可从当前冻结 fair25d 计划根的完整 slot/action trace 构造同源单变量研究，或等待/重建具有完整历史指纹的可复现输入，禁止绕过 stale-plan 保护。
- 2026-07-24 opportunistic 当前有效 fair25d 动作 trace：在 research-only `current_code_20260724_h3_retired/40cd96a947180a96` 的 `2026-06-17` 至 `2026-07-23` 冻结计划根，119 条正式 RL 信号的原始目标仓位均值/中位约 `67.46%/100%`，席位预预算目标约 `26.98%/40%`，预算归一化后约 `12.33%/11.68%`，最终账户信号字段约 `3.17%/3.00%`；87 条发生归一化缩小，但 `seat_budget_ok=false` 为 0。该冻结根是研究公平回放的可追溯输入，不是正式权重 SSOT。结论：当前不是 RL 因无效动作处罚而偏零仓，也不是硬预算阻断；仓位尺度现象位于既有席位到正式账户目标的落地路径。该事实不授权放松资金/风控，也不支持改 `invalid_action_penalty` 或启动该方向双 seed；若再研究 1.2x，只能先证明同一归一化路径没有越过 seat cap、单票 cap、现金与风险约束。
- 2026-07-26 opportunistic 动作空间严格单变量对照：`rl_opportunistic_20260726_202320_8405` 固定 `2026-07-24` selector 快照、seed `44`、80d 课程、`opportunistic_reward_regression_v2a1`、费用、风控与 20 万 equal-seat 账户，只将连续目标仓位改为五档 bucketed。formal-current `2026-06-22` 至 `2026-07-24` 覆盖 25/25、有效证据 `ok`；challenger 的 25d 费后收益约 `+0.35%`、RAR `0.78`、MDD `-1.22%`、费用约 `115.9` 元，优于 incumbent 的 `-0.08%`、`-0.12`、`-1.23%`、约 `136.5` 元，但主指标 rolling20 p50 从 `+0.76%` 降至 `+0.35%`。模型门因此 `keep_incumbent`，不得启动第二 seed 或晋级。随后对同一 incumbent frozen plan root 的只读 trace 显示 81/81 条 RL 正目标均进入正式正仓，不存在正目标被下游置零或 `seat_budget_ok=false` 硬阻断；但目标总和从 raw `75.85` 依次缩至 seat `30.34`、预算后 `13.84`、账户 `3.41`。同根 RAW/formal 为约 `+2.23%/-0.08%`，RAW MDD 约 `-5.35%` 对 formal `-1.23%`，故该缩放有真实风险代价，不能直接放大。当前 H5 机会边界 formal-selected capture 仅约 `9.44%`，主要未闭合损耗更早位于候选池到 RL 正信号的入场选择；这不证明应改 selector 或 reward。经验边界：此前把基础 reward 混入 bucket 研究的结果不可用于归因；在当前同窗与 v2a1 语义下，bucketed 动作未给出足以替换连续动作冠军的稳定收益证据。后续不得原样重复该配方、改正式默认动作空间、放松下游风险或新增水下惩罚；应先完成候选排名到 RL 入场的同源只读归因。
- 2026-07-29 opportunistic 新窗归因与短时域假设：current-incumbents fair25d `2026-06-24` 至 `2026-07-28` 中，formal 收益约 `-1.36%`，同源本地学习意图影子约 `-2.07%`，后者多 28 笔交易且收益更差，故不得弱化下游或直接放大仓位。最近 19 个已成熟 H5 信号日内，同一冻结候选池的 oracle / 实际入选固定 H5 约为 `+3.33%/-1.02%`，说明候选机会存在但入选捕获为负；19 日只作方向性诊断，不作晋级门禁。当前冠军 `opportunistic_reward_regression_v2a1` 的 selector 标签为 H5，但 reward 权重为 H5/H10/H20=`25%/60%/15%`。下一次只允许验证 `opportunistic_short_horizon_capture_candidate_v1`：仅对调 H5/H10 为 `60%/25%`，其余训练、风险、费用、候选池、动作空间和 v2a1 shaping 全部冻结。seed1 未结构性优于冻结冠军即停止；通过才做同池 seed2。
- 2026-07-30 opportunistic 短时域候选双 seed 结论：上述验证已完成，不得原样再跑。两轮均使用 v11、同一 25 只训练股票、同一冻结 selector、同一 `2026-06-24` 至 `2026-07-28` equal-seat 20 万账户、同一旧冠军和 H5/H10/H20=`60%/25%/15%`。seed27129 的 paired formal 25d / rolling20 p50 / RAR / MDD 约为 `+0.24% / -0.48% / +0.47 / -1.49%`，结构性优于旧冠军 `-1.36% / -1.08% / -2.36 / -2.60%`；seed27130 则为 `-2.90% / -3.51% / -4.43 / -3.95%`，明显更差。两轮 coverage、有效决策日、selector 与账户指纹均完整一致，因此差异属于模型训练方差，不是比较口径或候选池漂移。当前结论为 `cross_seed_consensus_failed`：不得晋级、不得挑选较强 seed 冒充冠军，也不得机械追加第三个 seed；后续只有出现降低方差的不同机制假设或新市场窗口，才允许重新研究。
- 2026-07-22 explorer `20d` 口径细化：旧 `+26.47%` 读取的是旧 `candidate_history`，且旧 `-0.74%` / `-4.67%` 已被复权修正替代，不得再引用。上述 v2 重放显示 explorer 平均投入约 `29.95%`、84 笔交易，故不是“无部署”；最大损耗发生在候选池到被正式信号选入的路径，动态持有/退出另有较小负贡献。当前 selector 的20日质量快照测试切片只有5个成熟日，5日排序仍为负；这不等于历史真实数据缺失，必须先用严格 prequential 历史重建补足 `5d/20d` 标签证据，再验证 RL 入场表达，不得据此放松风控。任何只引用 `reports/trader_plans` 的同窗诊断因计划根不一致不得用于当前冠军判断。
- 2026-07-21 explorer 分流补充：当前 selector 的 5 个成熟 test group 中，explorer 精确 `5d` 标签的 top20% 后验约 `-4.10%`、相对候选池约 `-4.26pct`，但同一冻结 manifest 的 `20d` 后验约 `+14.90% / +18.45pct`；这只是小样本的标签时域错位线索，必须先做 selector label 对照，不得直接 adopt。此前 `explorer_hold_exit` 的同一 schedule override 已完成两次独立 seed：一轮 after-fee / rolling20 约 `+1.20% / +0.83%`，确认轮约 `-3.36% / -2.59%`，无稳定方向；不得继续原样加 seed 或 timesteps，应转向 selector 标签时域与 RL 持有/再平衡表达的跨层归因。
- 2026-07-21 current-selector 训练输入补充：当 current LGBM selector 已更新、而同日 canonical candidate history 仍来自旧 selector 时，不得仅改版本字符串或覆盖旧 history。应从已验证的隔离 current-selector 日快照导出批次只读 `candidate_symbols_by_trader.json`，显式记录 source snapshot、`as_of_date`、selector 版本与 batch ID；formal CLI 同时传入路径和预期 selector 版本，由 runtime 同时校验日期和版本。该例外只解决训练输入与公平比较的血缘一致性，不改变正式候选历史、生产 selector、资金、风险或冠军链。
- 2026-07-22 trend `trend_reward_continuity_candidate_v1` 双 seed 反证：在冻结旧冠军 `rl_trend_20260717_023153_430`、同一 current-selector 快照、`2026-06-12` 至 `2026-07-17` formal-current 25d、隔离 20 万元账户和 same-pool 语义下，scratch seed731 (`rl_trend_20260722_004100_10331`) 的 rolling20 / 25d / RAR 为约 `+1.01% / +1.61% / 1.51`，优于冠军约 `+0.49% / +0.25% / 0.33`，但 MDD 从约 `-1.53%` 小幅变为 `-2.12%`；独立 seed732 (`rl_trend_20260722_010457_10331`) 复用 seed731 冻结候选池后为约 `-0.59% / -0.52% / -5.08`，低于冠军，虽 MDD 约 `-0.62%`、费用更低。两轮 coverage=1.0、25 天有效决策，故这是种子方差反证而非数据不足；不得晋级、不得原样追加 seed 或 timesteps，也不得把 seed731 单独包装为冠军。下一步应跨层审计 trend 的 selector/候选池时域、RL 动作分布与正式持仓-退出表达，再提出新的单变量假设。
- 2026-07-22 trend 的退出后验补证：当前窗口中部分 `held_reduce` 后 5d/10d 相对沪深300为正，但独立 `2026-05-08` 至 `2026-06-11` 完整 formal-current、20 万 equal-seat 滚动账户窗口中，11 次实际执行的 RL 主动减仓在 5d/10d 中位超额为约 `-6.54pct/-5.42pct`。结论不是“模型总该早卖”或“总该多拿”，而是卖点质量依赖市场和标的；禁止仅凭单窗后验加大 continuity reward、把持有天数升为正式 observation，或直接加 trial/timesteps。先要求至少两个独立窗口同方向，且账户级反事实不恶化，才允许形成新的单变量 challenger 假设。
- 2026-07-23 trend 最新同源 RAW/formal 复核：`2026-06-16` 至 `2026-07-22` 冻结 current selector、冻结冠军、隔离 20 万 equal-seat 账户的 25 个实际执行日中，RAW 为 `+2.60%`、formal 为 `-1.71%`，RAW/formal 平均投入为 `49.47%/8.13%`，交易数为 `99/24`，RAW 回撤则较大（`-4.56%/-2.49%`）。这是第二个支持“trend 存在下游捕获损耗”的窗口，但不等于应放开风控、照搬 RAW 或复跑已被双 seed 反证的 continuity reward：RAW 牺牲了回撤。历史失败只否定原样配方；只有当新假设明确保留风险硬线、解释本窗口的部署压低来源，并完成独立窗口的账户级验证时，才允许 research-only 再试。
- 2026-07-24 trend H5 候选到入场同源复盘：以 `2026-06-17` 至 `2026-07-15` 的 20 个成熟信号日、同一冻结 selector 快照和正式 T+1 费用口径重算，候选 H5 上界 / 已选固定持有约为 `+9.22% / +1.98%`。旧 `formal signal clone` 的 `+2.29%` 不携带连续账户与订单级执行，已随 v2.2 退役，不能当作动态 formal 结论。selector 前 `1-8` 的 H5 平均/中位约 `+0.83%/+0.77%`，优于 `9-18` 的 `+0.55%/-0.65%`；61 个可映射正式信号的 H5 平均/中位约 `+0.56%/+1.87%`、胜率约 `55.7%`。hindsight 上界的 60 个入场中只有 7 个与正式信号重合，但上界按未来收益选股，不能当作可实现目标。结论：当前证据不支持把 stable/trend 改为固定 H5 持有，也不支持仅因错过尾部机会就扩大 RL `8` 槽或原样复跑 continuity reward；rank bucket 亦不单调。下一轮只能在明确解释 RL 对 `5-8` 名候选的选择损耗、保留现有风险线并取得独立窗口改善后，提出新的单变量 challenger 假设。
- 2026-07-22 selector 配对复现纪律补充：`pair_20260722_explorer_short_horizon_v1` 在同一 `2026-07-20` 冻结窗口中，research-only explorer 短确认标签把 Top10 的 `5d/10d` 后验拉高，但 `60d` 收益及尾部回撤变差；test 仅 5 个成熟信号日，不能 adopt 或据此启动 RL。下一步不是被动等待自然新增数据，而是先完成严格 prequential 历史重建；该重建必须保持训练、验证、考试的无泄漏切分，并复用宽事实扫描后按折切片。复盘同时发现仅记录 `random_state=42` 不足以保证多线程 LightGBM 的严格复现，因此正式 ranker 训练和 deployment refit 统一固定 `deterministic=true`、`force_col_wise=true`，并在 manifest 留痕 `lgbm_execution_policy=deterministic_colwise_v1`。后续 paired-control 必须先核对 label 有效差异、冻结切分、执行策略和模型输入，再将短中长期收益、相对候选池超额与尾部回撤共同作为继续 / 停止依据；不得重复运行已无新样本的同标签实验。
- 2026-07-22 explorer 短标签 prequential 补证：上述单折结论已由 `explorer_short_confirmation_prequential_20260722_v3_wide_cache` 替代。四个无泄漏考试周共 19 个成熟信号日，candidate 对正式 current 标签的 5d/10d/20d/60d 平均后验收益均为正增量，Top10 的 60d 平均与最坏回撤均改善；因此“不启动 RL”的原因不再是短标签方向缺少历史数据，而是仍需把 selector 改动与 RL 改动拆开，并在同源 current-selector 输入下补齐独立 RL challenger 证据。该 prequential 仍不能替代 formal-current fair25d、两 seed RL compare 或生产 registry 写入。性能纪律同时成立：先构建一次跨折宽事实缓存，后续每折只做精确切片和候选标签重编码；不得恢复逐折全市场重扫。

- 2026-07-23 explorer 当前日期 selector 对照口径修复：`explorer_short_confirmation_current_20260723_r2` 的 label-only baseline/candidate 被错误强制为 `shared_scope_all_traders`，而不是 explorer 现行 v11.1 formal scope；两侧均错误纳入 stable 专用 `relative_strength_20d / volume_ratio_10d`。该轮负差值只能作历史诊断，不能否定先前四折 prequential 正向证据，也不能决定 RL 是否启动。后续 label-only A/B 的唯一变量必须是标签，baseline request 显式传 `scope_delta_base=formal_current`，candidate 与 baseline 的 manifest 必须均显示 `explorer_v11_1_structure_plus_energy_v1` 且两项 stable 专用字段被排除；任一不满足即拒绝进入同源计划或 RL 讨论。
- 2026-07-23 explorer r3 正确口径确认：`explorer_short_confirmation_current_20260723_r3` 已满足上述一致性要求，baseline/candidate 均为同一 v11.1 explorer scope、相同 68 列、相同日期切分、profile 和参数，仅标签版本不同。短确认 candidate 的加权 Top10 后验增量为 `+0.96pct`，综合分增量为 `+0.42pct`。这推翻了 r2 的负向读法，但还不是 RL 或生产晋级证据；下一步必须用两侧冻结 manifest 各自生成同源研究计划，检查候选池到正式选入/入场是否仍保留增益，再决定是否值得做最小 fixed-pool RL challenger。
- 2026-07-23 explorer r3 同源计划层结论：上述验证已完成，不能启动 RL。baseline/candidate 分别用各自冻结 selector manifest 生成 `2026-06-12` 至 `2026-07-17` 的 25 个日快照，再以同一冻结 RL registry、20 万研究账户和 `equal_seat` formal-current 回放。candidate 非 HOLD 活跃日增加 `15 -> 20`，其余 HOLD 日仍是有效策略决策；计划收益/回撤从 baseline 的 `-1.22%/-1.44%` 恶化为 `-1.53%/-1.78%`，机会边界的 oracle 上界、fixed-hold、signal clone 与 capture rate 也全弱于 baseline（`45.31%<48.79%`、`-11.41%<-6.93%`、`-7.02%<-3.83%`、`-15.49%<-7.84%`）。这不是“下游把更好的候选池压坏”，而是该短确认标签在当前窗口的候选机会本身更差。方法纪律：selector 读板正向只可作为计划层验证的前提，不能直接启动 RL；若计划层反证，停止该标签方向，不原样加 seed、trial 或 timesteps。历史负结论不是永久禁区，但重新尝试必须有新市场窗口或不同机制变量。

- 2026-07-23 explorer current-selector Optuna 口径修正：`s_8167ed35e28b5a3e` 的训练候选池已正确固定为 `2026-07-17` current selector 与 `24/48`，但 formal sidecar request 的 `snapshot_root` 为空，回退读取了旧 canonical `stock_selection_history`（实际 selector 为 `2026-05-20`）。因此三次 scratch trial 的训练方向和执行质量仍可作 research 诊断，但它们与 incumbent 的收益、rolling20、RAR 差值不满足同一 selector 的 formal-current compare，不得再作“不晋级”或参数带反证。已修复 Optuna runner：显式 current-selector 候选文件必须把其逐日快照根和 selector 版本透传到 sidecar，任一日缺失或错配即阻断，不再回退旧 history。修复后必须以同一冻结 current-selector、同一25d、同一隔离20万元 equal-seat 重跑最小 challenger 才可裁决。
- 2026-07-23 explorer current-selector 正式晋级：修复后以 `2026-07-20` selector、冻结旧冠军 `trader_rl_explorer_2026-07-16_rl_explorer_20260718_224003_2710`、`2026-06-12` 至 `2026-07-17` formal-current 25d、隔离20万元 equal-seat 账户和同一候选池，完成 scratch 两 seed 原子确认。seed14277 的 rolling20 / 25d / RAR / MDD 为约 `-3.00% / -2.50% / -1.12 / -9.19%`，优于旧冠军约 `-3.49% / -3.72% / -1.89 / -9.52%`；seed14278 为约 `-0.54% / +0.64% / +0.51 / -6.09%`，同样优于旧冠军，且两轮费用均更低。第二轮才一次性写入新冠军 `trader_rl_explorer_2026-07-17_rl_explorer_20260723_055124_15200`；其 registry、sidecar、selector 与最新 fair25d 计划根均已对齐。经验边界：这是相对 incumbent 的有效晋级，不代表 explorer 在任意新窗口都已达成绝对收益目标；最新 fair25d 若缺少完整有效决策证据，只告警并重建，不得把 HOLD 天数多误判为样本不足或新冠军失败。
- 2026-07-24 explorer 当前 fair25d 动作日分组：对 `seatfix` 有效计划根 `1ada23dcd18e7ef0` 中 `2026-06-17` 至 `2026-07-15` 的20个成熟日，以 `rl_serving_summary.action_counts` 划分全天无 buy/reduce/sell 的16个 hold 日和4个有动作日，再按冻结 selector 前10、T+1 开盘、H5 和正式往返费用重算。hold 日后验均值/中位数约 `-6.12%/-7.39%`、相对沪深300约 `-4.72pct/-5.79pct`；有动作日约 `-15.53%/-16.16%`、`-13.71pct/-14.25pct`。两组候选均弱，且有动作日更弱，故不能从少数 hindsight oracle 正例推出“全零必然错失机会”、强制 explorer 买入、设置最低仓位或直接启动 formal 双 seed。该证据只判断是否行动，不含八槽连续动作幅度；若未来要调连续动作/reward，必须先从当前有效根补取完整 serving slot trace，再提出独立单变量假设。
- 2026-07-24 explorer 当前冻结根复核：以 `current_code_20260724/eb4044b7901a36c3`、同一 current-selector 快照和 `2026-06-17` 至 `2026-07-15` 的20个成熟日重算，H5 候选机会边界约 `+2.71%`，但正式信号克隆平均投入仅约 `2.73%`，按规则为 `insufficient_formal_deployment`；正式选入固定 H5 约 `-1.42%`。20 日中有10日 `rl_serving_summary.action_counts` 为全 `hold`，且这些日子均有 oracle 正仓机会；已形成正式信号的22行中，17行对应 selector 前30，已映射 rank 的均值/中位约 `3.12/2`。因此最新根推翻“候选机会本身不足”的旧窗口外推，但不支持强制最低仓位或直接调资金/风控：下一假设只能是 explorer 的短周期行动/时域表达，且须等待 incumbent 也满足有效 fair25d 后，才可启动可晋级的单变量 challenger。
- 2026-07-24 trend `d1_observation_v11_global_market_env_candidate` 双 seed 反证：同一冻结 `2026-07-22` selector、旧冠军、`2026-06-17` 至 `2026-07-22` formal-current 25d、隔离20万元 equal-seat 账户和同一候选池下，seed15401（`rl_trend_20260723_204137_2370`）的25d / rolling20 p50 / RAR / MDD 约为 `+1.51% / +2.13% / 2.40 / -0.93%`，优于旧冠军约 `+0.55% / -1.03% / 0.84 / -1.47%`；预定确认 seed15402（`rl_trend_20260723_214526_2370`）则为 `+0.34% / -0.05% / 0.65 / -0.91%`，虽滚动收益和回撤较好，但25d收益与RAR低于旧冠军。两轮 coverage=1.0、25天有效决策、selector与冠军身份对齐，故结论是 v11 在当前窗口存在种子方差，不得晋级、不得以 seed15401 单独包装冠军、不得原样追加第三 seed 或训练量。v11 仅作为“去除每槽重复全市场字段”这一 observation 方向的研究线索；下一步须先解释特征组消融、动作分布或下游捕获损耗，形成新单变量假设后再验证。
- 2026-07-24 trend v11 动作读板补证：同一正式 compare 计划中，旧冠军 / seed15401 / seed15402 的每日目标仓位总和均值约为 `0.267 / 0.231 / 0.315`，信号数为 `104 / 107 / 123`；两 seed 在正式计划生成前已表现为轻仓与扩张两种相反强度，不是同一动作经下游统一压制后的偶然收益差。v11 的真实 observation 为 485 维，manifest 同时留存 `d1_observation_v11_global_market_env_candidate` 与 `market0...seatmarket16` 特征标识，未与 597 维 v10 混用。结论不变：冻结 v11，不增加第三 seed；只有形成与该输入重构不同的单变量行为假设，才可再次训练。
- 2026-07-24 current-incumbent fair25d 历史复核：冻结 `2026-07-24` 的当时 selector、四席冠军、20 万 equal-seat 账户和 `formal-current` 计划根 `b1a5e2938e036eb7`，stable / trend / opportunistic 的25d费后收益约为 `-0.43% / -0.18% / +2.35%`，同期沪深300约 `-8.11%`；explorer 有 `14/25` 个非 HOLD 活跃日，其余 HOLD 同样是有效策略决策，不能因此否定能力证据。该根当时的旧 RAW/formal 包装曾显示 stable 的 RAW / formal 约为 `-6.54% / -0.43%`、MDD `-7.19% / -0.83%`，trend 为 `-1.17% / -0.18%`、MDD `-7.25% / -1.19%`；该 RAW 口径现已退役，只保留为历史诊断，不得继续生成或用于下游损耗、风险放宽和晋级结论。该根不再作为当日或后续 latest fair25d SSOT：后续同日完整重建 `cdd70fbce3f6` 已切换到更新的 selector 快照，stable / trend / opportunistic 读数为 `+0.88% / +1.76% / +3.43%`，explorer 有 `17/25` 个非 HOLD 活跃日，其余 HOLD 仍为有效决策。两根 selector 身份不同，禁止混作同窗横向比较。
- 2026-07-25 独立市场窗口复核：以当前 `2026-07-24` selector、四席冠军、`2026-04-02` 至 `2026-05-12` 的25个交易日、隔离20万元 rolling equal-seat 账户重建 `formal-current` 计划，四席身份与计划覆盖均完整。同期沪深300约 `+10.47%`，按实际平均投入折算的市场收益约为 stable/trend/opportunistic/explorer `+1.32%/+1.22%/+1.52%/+0.48%`，正式收益为 `+0.72%/+0.53%/+2.29%/0.00%`。机会边界显示 stable 的 oracle 仅 `+1.40%`、正式 clone `+1.28%`、capture `91.5%`，先查 selector 而非 RL；trend oracle `+2.61%`、clone `+0.83%`、capture `31.6%`，但最新冠军刚完成双 seed 晋级，先保留为归因线索；opportunistic oracle `+5.12%`、clone `+3.53%`、capture `69.0%`，不动；explorer 虽 oracle `+15.57%`，但只有 9 个非 HOLD 活跃日，说明模型多数时间观望，不能把其余 HOLD 日记为数据不足，也不能据此强制交易。相同历史根的 trend 旧 RAW/formal 数字只说明更高风险敞口可能换取收益；该 RAW 口径已退役，不构成放松风控或改 reward 的因果证据。当前没有满足单变量、可证伪条件的 RL challenger 假设。
- 2026-07-26 fair25d 候选输入一致性修复：旧研究快照曾在相同 selector 版本下因非点时股票池/候选配置而分叉，故旧候选边界与正式计划不得直接混读。当前固定使用逐日 `candidate_pool_point_in_time_v1`、正式候选配置 `cg_fix_fengge1_explorer_opportunistic_formal_20260521` 和冻结内容摘要；`2026-06-18` 至 `2026-07-24` 的 26 份快照全部通过对齐校验后，才生成 `request_fingerprint=856f315ffacb5a1f` 的 20 万 equal-seat formal-current fair25d。结果为 stable `+0.17%`、trend `+2.30%`、opportunistic `-1.19%`；explorer 有 `18/25` 个非 HOLD 活跃日，其余 HOLD 是有效决策，能力必须按完整 25d 收益、回撤和成本评价。后续同源行为归因、候选 oracle 和 RL challenger compare 必须复用同一冻结快照根、账户种子和 request fingerprint；任何一项不一致，报告只可作历史诊断，不得推导 reward、风控、资金或晋级结论。
- 2026-07-27 opportunistic 候选排名到入场两窗反证：在上述 `pitfix` 根的 20 个 H5 成熟日，候选机会边界为 `+4.96%`，formal-selected fixed-hold 为 `+0.47%`，capture `9.44%`。RL 实际选入的 55 条当日候选 H5 平均 `-2.11%`，虽优于全候选 `-4.57%`，但 Top5 被选样本为 `-3.69%`，低于同段全体 `-2.93%`；第6-10名被选仅8条、均值 `+7.53%`。以当前统一 v2.2 口径重算独立 `2026-04-02` 至 `2026-05-12` 窗口后，capture 仅 `13.11%`（旧 clone 的 `69%` 已退休），RL 选入平均 `+5.61%` 高于全候选 `+4.80%`，Top5 被选 `+6.47%` 高于同段 `+5.59%`，但第6-10名被选 `+2.99%` 低于同段 `+3.99%`。结论：RL 选入相对全候选有弱正向筛选，但按 rank bucket 的方向跨窗不稳定，不能据此奖励/惩罚某个排名段、强制前排买入或启动 challenger；下一假设必须转向未被此反证覆盖的行为、时域或输入因果因素。
- 2026-07-28 opportunistic v11 正式迁移经验：`d1_observation_v11_global_market_env_candidate` 只把每个 symbol slot 重复的 16 个同日 MarketEnv facts 收敛为 seat 全局一份，事实字段不变，维度由 597 降至 485。两个独立 seed 在冻结 2026-07-20 selector 下均优于旧 v10.3 冠军，seed2 原子晋级；切换到 2026-07-28 当前混合 selector 后，再以同一 selector 摘要、同一 20 万 equal-seat 账户种子和同一 `2026-06-23` 至 `2026-07-27` formal-current 窗口复核，v11 / v10.3 的 25d 收益约为 `-0.53% / -2.00%`，rolling20 p50 约为 `-1.17% / -2.26%`，MDD 约为 `-2.99% / -3.63%`，两者均 74 笔交易、25/25 有效决策。结论：opportunistic 的重复全市场字段治理已跨 selector 身份保持相对改善，可继续作为该席正式主线；它不自动外推到其他三席，其他席仍须各自完成双 seed 同窗证据。
- 2026-07-29 stable v11 seed1 反证：固定当前 stable reward pack、`2026-07-22` selector、冠军 240/200 selection artifact、20 万 equal-seat 账户和 `2026-06-17` 至 `2026-07-22` formal-current 25d，只把 observation 从 v10.3 改成 485 维 v11。challenger / incumbent 的 25d、rolling20 p50、RAR、MDD 约为 `+0.395%/+0.464%`、`+0.598%/+0.654%`、`2.03/2.38`、`-0.565%/-0.545%`，费用率亦略高；双方 coverage=1.0、25/25 有效决策。seed1 已明确不优，按先筛后确认规则停止，不运行 seed2、不晋级、不改 stable 正式 v10.3；后续优先诊断 stable 的持仓/退出机会捕获，不把 opportunistic 的 v11 成功外推。
- 2026-07-29 stable 动态持有归因：复用同一 current selector/RL 指纹、20 万连续 equal-seat 账户和 `2026-06-24` 至 `2026-07-28` 的 25 个 formal-current 执行日重建动态轨迹；主轨迹为 `runtime_data/tmp/stable_dynamic_attribution_20260729/trajectories/stable__25__candidate.json`。动态正式收益约 `+0.048%`、MDD `-0.567%`、平均投入 `8.22%`、72 笔成交、周转约 `42.46 万`；同源固定 H5 对照收益约 `+0.973%`、MDD `-0.113%`、平均投入 `8.32%`、40 笔成交、周转约 `11.80 万`。动态匹配成交的持仓中位数仅 1 个交易日，23/45 个匹配批次为 1 日，逐日正仓集合相邻日 Jaccard 约 `0.217`。因此主线线索是持有/退出表达和换票过快，不是仓位不足或成交阻断；这只是一个窗口的归因，不得直接把 stable 改成固定 H5 trader，也不得直接改 reward。下一轮如继续，只允许研究“保留止损/硬风控前提下减少 1 日非风险性换票”的单变量成对 replay，并用独立窗口验证。
- 2026-07-29 stable 连续性候选双 seed 关闭：`stable_nonrisk_reduce_continuity_candidate_v1` 在 `2026-06-17` 至 `2026-07-22` 冻结同窗对冠军的 25d 收益分别为 seed1 `+0.3242%`、seed2 `-0.1102%`、incumbent `-0.0298%`；rolling20 p50 分别为 `+0.2870%/+0.0191%/+0.2861%`，MDD 为 `-0.2730%/-0.9888%/-0.5683%`。seed2 的退出和成交虽更少，收益与风险反而更差，证明“减少非风险减仓即可改善 stable”没有跨 seed 因果共识。该假设正式失败：不晋级、不补第三 seed、不机械加 timesteps、不固定 H3/H5；低投入在同源固定持有对照中也没有改善，当前不能归为 seat 缩放主因。
- 2026-08-01 stable 未来峰值惩罚候选状态更正：批次 `23859705986a` 的 seed `15402/15403` 虽在旧 paired formal-current 报告中同时优于冠军，但该报告与隔离账户共用了错误 fill 语义，把计划日收盘估价当作 T+1 成交价，未按真实 open、滑点、费用和正式 `PaperTradingVenue` 约束执行。旧数值和 cross-seed consensus 全部降级为错误口径诊断，不能证明 reward 候选更强，也不能在补 temporal OOS 后直接晋级；registry/serving 未写入，现任冠军保持冻结。必须先用 `named_seat_t1_open_paper_venue_v1` 在新隔离根重建 current fair25d，再基于修后归因决定是否重新立项；禁止第三 seed、挑选强 seed或复用旧 sidecar。
- 2026-07-30 fair25d 点时 universe 口径修正：旧 `candidate_pool_point_in_time_v1` 快照虽按日重建 StockPool，却曾先取 replay 启动时的 current symbol SSOT 再与历史池相交，存在幸存者偏差；因此缺少 `candidate_pool_time_alignment.universe_source=stock_pool_as_of_symbols` 的旧快照、计划根和收益仅保留历史诊断，不再作为 current baseline、机会边界或晋级证据。修正后 CandidateGeneration 的 universe 直接取当日点时 StockPool；必须重建同窗 fair25d 后再判断四席能力或安排 challenger。
- 2026-08-03 trend 双 seed 最终结论：旧 formal/rolling20 读板曾把 seed746/747 写成 `cross_seed_consensus_failed`，该裁决口径现已退役。对实际运行的 `trend_portfolio_exposure_reward_candidate_v1` 以同一 `2026-06-30` 至 `2026-08-03`、同一 selector digest `76b2bde3371ba602`、同一20万元 equal-seat 账户 seed digest `dbec5e6dfddc7aff` 和同一冻结旧冠军重建 paired policy RAW fair25d 后，seed746/747 分别取得约 `-11.79%/-7.39%`，均优于旧冠军 `-27.52%`。按当时契约双 seed 共识成立，seed747 的历史 registry 提交事实保留；但该窗口若与训练重叠，不能按现行契约再次作为泛化晋级证据，也不因新规则自动回滚已经运行的旧冠军。该候选生命周期已完成，未来重开必须有新窗口或新的单变量机制假设，不得原样复跑。
- 2026-07-30 trend reward 敞口机制归因：post-eval 曾显示未来收益 shaping 单步均值远高于真实账户 market-return reward，且历史 `equal_active_v1` 允许极小仓位获得完整未来收益 shaping。`trend_portfolio_exposure_reward_candidate_v1` 改为按单票市值占席位账户净值计算未来收益贡献，smoke 将 shaping/market 单步均值比从数百倍收敛到约 `16.5x`，全现金首步返回0，账户净值缺失或不一致仍 fail-closed。早期旧窗口 formal/rolling20 对该机制的否定已由上条同窗双 seed policy RAW 结果取代；保留本段只解释候选因果来源，不再作为生命周期或晋级裁决。
- 2026-07-30 explorer v11 严格同配方反证：固定当前 explorer 冠军的 seed14278、560k timesteps、`gamma=0.992`、`ent_coef=0.024`、reward 时域、并发持仓目标、最新点时 selector 快照、20 万 equal-seat 账户及 `2026-06-24` 至 `2026-07-28` formal-current 窗口，只把 observation 从 597 维 v10.3 改成 485 维 v11。challenger / incumbent 的 25d、rolling20 p50、RAR、MDD 约为 `-1.65%/+0.21%`、`-1.47%/-0.09%`、`-4.17/+0.72`、`-2.37%/-0.75%`；交易笔数为 `40/26`，平均目标投入约为 `12.34%/3.62%`。双方 selector、账户种子、coverage、窗口与指纹一致，25/25 均有有效策略决策。结论：v11 对 explorer 明显放大交易和敞口但未改善选择，不运行第二 seed、不晋级；此前 220k 短训因配方不同只保留诊断，不再用于判断 v11 对冠军的相对能力。
- 2026-07-30 explorer strict horizon maturity 候选关闭：首次 smoke 曾因临时 schedule 把原冠军持仓数量目标 `6-7` 改为 `3-5`、把 `risk_pressure_reward_scale=0` 改为 `0.3` 而产生伪改善，已在 formal 早期审计时中止，产物只作无效实验审计。纠偏后 control `rl_explorer_20260731_045144_7405` 与 candidate `rl_explorer_20260731_044643_7320` 固定 seed14278、同一26只股票、v11、原 explorer v1.2 PPO/reward/仓位参数，唯一变化为 `future_horizon_maturity_mode=strict_available_renormalized_v1`。control/candidate 的费后收益约 `+0.246%/-0.323%`，rolling20 p50 `-0.019%/-0.240%`，RAR `1.280/-0.005`，MDD `-0.860%/-0.988%`，交易胜率 `42.86%/40.91%`，strict 候选全面不优。结论：不进入 seed1 formal、不晋级、不原样重跑；当时保留的通用 maturity 实现已于 2026-08-07 随 future-shaping 执行入口一并退役。稳定经验：versioned 单变量候选必须冻结顶层 reward 参数，不能只比较嵌套 shaping 配置。
- 2026-07-31 explorer 默认续训配方反证：`rl_explorer_20260731_084419_173` 从现任冠军继续训练，但 schedule 同时把并发持仓目标、风险弱引导和候选顺序优先比例从冠军的 `6-7 / 0 / 0.3` 改成 `3-5 / 0.3 / 0.2`。同一 `2026-06-24` 至 `2026-07-28` formal-current 25d 中，challenger / incumbent 的 rolling20 p50 约 `-0.312%/-0.094%`、25d 约 `-0.327%/+0.212%`、RAR 约 `-0.87/+0.72`、MDD 约 `-0.88%/-0.75%`，费用也更高。seed1 明确失败，不启动 seed2、不晋级。方法结论：普通 continuation 必须先保持现任冠军的已验证风格控制；若要改其中一项，单独立假设，不得把三项漂移混成默认 formal。
- 2026-08-01 explorer 新执行价同源归因：`2026-06-29` 至 `2026-07-31`、fingerprint `932d0d7b2a9bbce4` 的 `named_seat_t1_open_paper_venue_v1` fair25d 中，formal 收益/MDD/rolling20 p50 约为 `-1.03%/-1.14%/-0.95%`，固定 H5 入选约 `-3.47%/-3.74%`，平均独立席位投入约 `13.90%`。19 个成熟 H5 日里，RL 正目标股票后验均值约 `-3.90%`，未选可达槽约 `-5.07%`，说明已有弱相对排序但未捕获足够正机会；不能先放大仓位或归咎订单层。随后同 seed、同 selector 冻结快照、同 broad/fine hash 的 `20k+10k` control/candidate smoke 验证了账户敞口加权 reward：shaping/market 绝对比从约 `21.79x` 收敛到 `6.36x`，但费后 `-11.47% -> -13.69%`、MDD `-15.50% -> -17.60%`、RAR `-2.13 -> -2.75`、贴0率 `72.4% -> 74.0%`，未通过预注册标准。`explorer_portfolio_exposure_reward_candidate_v1` 已关闭并退出可执行 pack，不进 seed1/formal，不得原样复跑；下一轮转查 selector 排序可学习性、动作种子方差和候选池到 RL 槽位损耗。
- 2026-07-30 opportunistic 仓位尺度 reward 假设关闭：同源动作归因显示，160 个 active slot 中 RL 正目标股票 H5 均值约 `-2.76%`、未选槽约 `-4.69%`，但 raw target 与 H5 后验 Spearman 仅约 `0.05`；后 10 个成熟日的加仓前平均已有浮盈约 `+4.13%`，加仓后 H5 约 `-9.08%`。`opportunistic_position_weighted_return_candidate_v1` 固定冠军 seed `17032`、原 25 只训练池、v11、120k+40k、v2a1 时域/PPO/费用/风控，只把多周期收益聚合改为执行后持仓市值加权。`2026-06-22` 至 `2026-07-24` paired formal-current 中，challenger/incumbent 的 25d 为约 `+3.64%/+3.23%`，但主指标 rolling20 为 `+3.32%/+3.85%`、RAR `4.64/4.94`、MDD `-1.06%/-0.67%`、费用率 `0.0706%/0.0580%`。候选仅提高窗口端点收益，稳定性、回撤和费用同时变差；不晋级、不跑 seed2、不补最新窗口，也不增加静态加仓禁令。
- 2026-07-31 opportunistic reward 时域后验与 guard-scale 关闭：对 position-weighted challenger 与同窗 incumbent 复用同一 selector 快照、paired formal 计划、5 万元独立席位和正式费用/滑点，完成 H3/H5/H10/H20 固定持有对照。challenger 的成熟日分别为 `25/23/18/8`，实际选入固定持有收益约 `+15.48%/+22.32%/+26.78%/+21.44%`，MDD 约 `-8.30%/-2.65%/-3.00%/-10.20%`；H20 仅 8 日，只作弱证据。实际已完成仓位的持有中位数仅 1 个交易日，而同一买入股票 H5/H10 后验中位数约 `+3.50%/+8.14%`。据此立项的 `opportunistic_position_weighted_guard_scale_candidate_v1` 只把 position-weighted control 的 `early_peak_decay_guard.penalty` 从 `0.020` 缩到 `0.004`。同 seed `17032`、同 v11、同 `2026-07-28` selector 和同一 `25/20/5` 股票池 smoke 中，candidate/control 的费后估算约 `+8.92%/+6.01%`、rolling20 p50 约 `+4.98%/+0.40%`、RAR 约 `3.31/2.75`，但 MDD 约 `-4.76%/-4.00%`，平均持有约 `3.91/4.29` 天，candidate 的成交与费用更多。收益改善没有伴随持有连续性改善，且回撤扩大；候选按预注册标准关闭，不进入 paired formal seed1、不写 registry、不原样枚举其他 guard 数值。
- 2026-07-30 opportunistic future-peak reward 时序审计：现任冠军 `rl_opportunistic_20260728_202559_1890` 的 eval 共 925 step，`early_peak_decay_guard` 累计惩罚约 `1.475`、单步约 `0.001595`，而真实账户 market-return reward 累计仅约 `0.302`、单步约 `0.000327`；该 guard 单项约为真实市场收益 reward 的 `4.88x`。代码时序确认动作先执行，再按 post-action 持仓计算 shaping：完整卖出会从 `symbol_views` 消失，继续持有则按未来 H5/H10/H20/H60 的峰值与尾部回落受罚。因此它表达的是“预知未来先涨后跌时奖励提前卖出”，不是“保护已经获得的浮盈”。同一 `2026-06-23` 至 `2026-07-28` 点时 fair25d 的临时 no-write H5 边界有 22 个成熟信号日：selector 事后机会约 `+45.91%`，RL 可见槽位机会约 `+22.65%`，RL 实际选中股票固定 H5 约 `-10.25%`，RL 选入捕获率约 `-45.26%`；正式动态 fair25d 约 `-0.60%`、rolling20 p50 约 `-0.89%`、MDD 约 `-2.84%`。该边界只证明当前候选池机会充足而 RL 选入方向偏弱，不是可要求模型达到的收益目标，也不授权扩大仓位或弱化风险。当时据此立项的 `opportunistic_future_peak_guard_off_candidate_v1` 只允许关闭该项，其他输入、PPO、reward、费用、风控和执行全部冻结；先以单 seed smoke/discovery 核对奖励尺度、触发诊断与动作分布，明确通过后才进入 seed1 paired formal compare。
- 2026-07-31 opportunistic future-peak guard-off 候选关闭：同 seed `17032`、同 `20k+10k` smoke、同 25 只训练池和 v11 的严格 control 表明，关闭 `early_peak_decay_guard` 后费后估算约 `+3.43%`，高于原 pack 的 `+2.29%`，RAR 约 `3.23/2.49`，MDD 基本持平，shaping/market 由约 `16.19x` 收敛到 `9.71x`，因此进入 seed1。seed1 `rl_opportunistic_20260731_021129_6614` 在旧 `2026-06-22` 至 `2026-07-24` paired 窗口主指标未胜；随后只因最新 current fair25d `2026-06-24` 至 `2026-07-28` 补证显示其 rolling20 / 25d / RAR / MDD 约为 `+0.13% / +0.47% / 0.98 / -1.21%`，结构性优于冻结冠军约 `-0.89% / -0.60% / -0.98 / -2.84%`，才按契约启动 seed2 `rl_opportunistic_20260731_153843_924`。双方复用同一训练股票、selector digest `3e0877219e4954b2`、20 万 equal-seat 账户种子 digest `726799eda40aed33` 和同一冻结冠军；seed2 同窗约为 `-1.85% / -1.71% / -3.41 / -2.25%`，显著落后冠军。两个 seed 的平均敞口、费用和交易数接近，但每日正仓目标平均 Jaccard 仅约 `53.8%`，实际交易股票集合 Jaccard 约 `46.3%`，说明主要问题是 continued PPO 的资产动作排序种子方差，不是账户或输入漂移。结论为 `cross_seed_consensus_failed`：不晋级、不挑强 seed、不追加第三 seed、不原样复跑；下一轮必须提出新的降方差或因果 reward 假设。
- 2026-07-31 时间证据审计（历史口径，已由 2026-11-03 的 RL 治理母文档覆盖）：既有 paired formal-current 只冻结了双方身份、selector、账户和同一最近 25d，并未检查 challenger 训练截止日。四席现任冠军的历史晋级 compare 均与各自训练行情有不同程度重叠，因此这些窗口只能继续解释当前行为，不能再作为未来候选写 registry 的充分证据；不能据此盲目回退现任冠军。新候选先用重叠 fair25d 筛方向，最终写 registry 必须补 `compare_window_start > challenger as_of_date` 的训练后 OOS；缺日期或重叠一律 fail-closed。当前首次晋级应以本文治理母文档的合格 `recent_fair25d` + 双 seed 决策表为准，`post_training_oos` 仅用于晋级后监测和回退。
- 2026-07-31 opportunistic 全 shaping 等比缩放关闭：现任冠军 eval 的 shaping/market 累计比约 `40.7x`，因此只把正式 v2a1 shaping 的全部幅度乘以 `0.10`，不改触发阈值、PPO、selector、v11、费用、风控或执行。同 seed `17032`、同一 `2026-07-28` selector、同一 `25/20/5` 股票池及 `20k+10k` smoke 中，candidate `rl_opportunistic_20260731_183413_2187` / control `rl_opportunistic_20260731_182833_2146` 的费后估算约 `+8.67%/+7.72%`、rolling20 p50 `+8.57%/+4.75%`，但 RAR `3.93/4.25`、MDD `-2.98%/-2.03%`、费用约 `1447/1156`、平均持有 `3.38/4.04` 天，交易胜率也下降。shaping/market 已降至约 `2.34x`，说明缩放本身生效，但收益来自更高交易和风险而非更稳决策。候选未通过预注册标准，不进入 formal、不枚举其他 scale；专属可执行 pack 立即退出代码，只保留本结论。
- 2026-07-30 trend v12 持仓年龄候选关闭：`d1_observation_v12_holding_age_candidate` 仅在 v11 每个槽位增加可信 purchase lot 的 20 日封顶持仓年龄，其他 selector、seed `42`、reward、PPO、`4096+2048` timesteps、20 只 broad/fine/holdout 股票和执行口径均冻结。严格同池 smoke 中，v12 / v11 的训练内收益约为 `-3.35%/-1.32%`，rolling20 p50 `-2.54%/-1.40%`，RAR `-5.40/-2.18`，MDD `-3.58%/-2.50%`，交易胜率 `27.1%/40.8%`，止损次数 `29/17`；平均持仓约 `3.14/3.18` 天，未出现预期的持有节奏改善。v12 的493维签名、年龄事实、缺失归零和 research-only 防护均通过，但业务表现明确未优于控制，因此不进入 seed2、paired formal compare 或 registry，不扩展到其他 trader，也不原样追加训练量。证据入口为 `runtime_data/training_runs/rl_trend_20260731_034654_6845/manifest.json` 与 v11 控制 `runtime_data/training_runs/rl_trend_20260731_034914_6887/manifest.json`；产物名中的 `20260731` 来自宿主机时钟偏到未来，双方业务 `as_of_date` 均冻结为 `2026-07-30`。
- 2026-08-01 trend PPO 大 batch 候选关闭：`batch_size=256` 的同池 smoke `rl_trend_20260801_183632_4195` 使用 scratch `20k+10k`，不能与后续 incumbent continuation formal 混作同一训练预算曲线。正式 seed1 `rl_trend_20260801_185300_4248` 只把现任 v11 冠军的 PPO batch size 改为 `256`，复用 seed `746`、同一18只股票、同一 selector、reward、费用、风控和 `2026-06-29` 至 `2026-07-31` formal-current 账户。challenger/incumbent 的 rolling20 p50 约为 `-1.08%/-0.85%`，25d 为 `-1.10%/-0.65%`，RAR 为 `-2.10/-1.12`，MDD 为 `-2.53%/-2.50%`；候选只降低少量费用，主指标与风险调整表现退化。比较窗口与训练截至日重叠，不能用于晋级；但同窗相对结果已足以否定该方向，不启动 seed2、不原样重跑大 batch，也不得用短 scratch smoke 的正数覆盖正式续训反证。
- 2026-08-02 trend 低熵候选关闭：有效 control `rl_trend_20260802_091610_5923` 与 candidate `rl_trend_20260802_092658_6082` 固定 seed `744`、同一 `2026-07-24` selector 快照、同一239只 broad/18只 fine 股票、v11、8槽、reward、换手惩罚和 `20k+10k / 5 episodes`，唯一变化为 `ent_coef=0.0105 -> 0.00525`。candidate/control 的费后估算约为 `-6.81%/-6.73%`、rolling20 p50 为 `-2.16%/-1.87%`、RAR 为 `-1.86/-1.68`、MDD 为 `-11.06%/-10.91%`，平均持有约 `3.32/3.42` 天；成交略少但收益、风险调整表现、回撤、胜率和持有连续性均未改善。因此不进入 formal、seed2 或 registry，也不原样枚举更低 `ent_coef`。无效 run `rl_trend_20260802_092025_6011` 曾把 PPO 调参误标为 `reward_candidate`，被当时的历史 pack `trend_reward_regression_v1_1` 覆盖回 `ent_coef=0.0105`，与 control 指标完全相同，只保留接线审计，禁止作为候选证据；该 pack 现已退役且不可执行。方法结论：PPO 参数单变量实验必须使用 `optimization_lane=algo_tune`；注册 reward pack 的默认参数优先级不得被误读为实验参数已生效，结果判断前必须核对 manifest 的 requested/effective 值一致。
- 2026-08-02 trend shaping 等比缩放候选关闭：最新 `2026-06-29` 至 `2026-07-31`、fingerprint `d123bddfd3c07fab` 的同源 H5 归因显示，selector 事后机会约 `+26.03%`、8槽可达机会约 `+13.62%`，但 RL 正目标固定 H5 约 `-8.67%`；19个成熟日内 selector 分数与前复权 H5 后验的日内 Spearman 均值约 `+0.113`，8槽内 RL 目标仓位与后验仅约 `+0.049`。control 的 shaping/market 累计绝对比约 `42.77x`，据此用临时 research-only schedule 将既有 trend shaping 全部幅度统一乘 `0.10`，不改触发阈值、时域比例、PPO、selector、v11、8槽、换手、风险或执行。candidate `rl_trend_20260802_095541_6290` 与 control `rl_trend_20260802_091610_5923` 固定 seed `744`，broad/fine/holdout 集合摘要一致，均为 `20k+10k / 5 episodes`；candidate/control 的费后估算约 `-4.23%/-6.73%`、rolling20 p50 `-2.26%/-1.87%`、RAR `-1.69/-1.68`、MDD `-9.20%/-10.91%`，平均持有约 `3.38/3.42` 天，费用下降约 `7%`，但主指标与 RAR 未改善，shaping/market 仍约 `11.39x`。两者 formal sidecar 均明确 `not_run: smoke_precheck_not_promotion_evidence`；registry incumbent 的历史 formal 缓存不得冒充 candidate 结果。结论：候选不进入 formal、seed2 或 registry，不枚举更低 scale；下一轮跨层审计显式 selector 分数是否进入 observation、训练时域成熟度与 formal 下游损耗，不再仅靠统一缩放 shaping。
- 2026-08-02 trend strict-horizon preserve-mass 候选关闭并物理退出执行代码：校正版 candidate `rl_trend_20260802_112307_475` 与 control `rl_trend_20260802_102424_134` 固定 seed `744`、同一 `2026-07-24` selector、同一239只 broad/18只 fine 股票及顺序、v11、PPO `ent_coef=0.0100`、8槽、费用、执行和 `20k+10k / 5 episodes`，唯一变化是未成熟 horizon 不再把剩余权重归一到 1。candidate/control 的 shaping/market 绝对比约 `10.93x/101.24x`，但费后估算约 `-5.96%/-3.25%`、rolling20 p50 `-1.90%/+0.15%`、RAR `-2.19/-0.90`、MDD `-10.08%/-8.02%`、交易胜率 `32.81%/40.01%`、平均目标仓位 `3.76%/4.51%`，贴零率也从 `55.61%` 升至 `58.58%`。尺度修正生效但业务质量全面退化，不进入 seed1、formal、seed2 或 registry，不追加 timesteps、不枚举相邻 scale；历史 manifest 只保留失败复盘。早一轮 `rl_trend_20260802_111532_434` 意外带入 `ent_coef=0.0105`，属于混杂实验，禁止作为结论。同期8槽审计显示 selector Top8 H5 均值约 `-6.69%`、rank9-18 约 `-7.60%`，日均差 `+0.91pct` 但 bootstrap 95% CI 为 `-1.82pct` 至 `+3.64pct`；生产“持仓优先+前排补槽”的实际槽位 H5 约 `-5.92%`，优于丢弃候选的 `-7.87%`。因此不把训练池固定成 Top8，也不改变8槽生产投影。
- 2026-08-02 trend strict-horizon maturity 正式候选关闭：先用 clean smoke 排除 `ent_coef` 混杂，candidate `rl_trend_20260802_114645_588` 与 control `rl_trend_20260802_091610_5923` 固定 seed `744`、同一239只 broad/18只 fine 股票、v11、8槽、PPO `ent_coef=0.0105` 和 `20k+10k / 5 episodes`，唯一变化为未成熟 horizon 返回缺失而不夹到末日；candidate/control 的费后估算约 `-1.81%/-6.73%`、rolling20 p50 `+0.14%/-1.87%`、RAR `-0.42/-1.68`、MDD `-7.02%/-10.91%`，因此进入 seed1 formal。正式 run `rl_trend_20260802_115943_659` 复用同一 selector artifact，实际续训 `168k+160k`、25 eval episodes，paired formal-current 在 `2026-06-22` 至 `2026-07-24`、20万元 equal-seat 滚动账户下 selector/account digest 一致、coverage=1.0、effective_25d_evidence=ok；challenger/incumbent 的 rolling20 p50 为 `+2.08%/+2.76%`、25d 费后收益 `+1.80%/+2.52%`、RAR `3.41/5.45`、MDD `-0.72%/-0.64%`、费用率 `0.0125%/0.0168%`。候选仅降低费用，主指标、辅助收益、RAR 和回撤均不优，且该窗口与 challenger 训练数据重叠，只能作为 `research_current_overlap` 诊断。结论：不晋级、不跑 seed2、不原样追加训练量；trend strict-maturity 单变量方向关闭，通用 maturity 实现仍仅供已有研究消费者使用。
- 2026-08-02 explorer 最新数据普通续训关闭：`rl_explorer_20260802_130849_747` 不改正式 `explorer_reward_regression_v1_2`、PPO、v11、8槽、费用、风控或持仓目标，只复用 `2026-07-31` current explorer selector 的19只冻结股票，以 seed `14278` continuation `220k+200k` 验证“旧冠军只需适应最新市场”。训练侧费后约 `-0.81%`、rolling20 p50 `-0.51%`、RAR `-1.10`、MDD `-1.42%`，quality gate 失败，因此不启动 seed2、不写 registry、不原样增加预算。formal sidecar 首次被 `formal_current_selector_snapshot_rebuild_incomplete` 阻断，根因是混合 selector registry 顶层聚合版本已随 trend 更新到7月31日，而 explorer 实际模型仍为7月20日；26日快照内 explorer `diagnostics.model_path` 始终一致。validator 已改为单 trader 优先核验既有席位模型路径、路径缺失才回退顶层版本，并保持任一日模型漂移 fail-closed；Docker 相关测试与真实26日 no-write 身份校验通过。原 run 保留当时 blocked 审计，不伪造补写 formal 结果。
- 2026-08-05 explorer 未改因果变量的 scratch 重训关闭：`rl_explorer_20260805_020437_8796` 仍使用正式 `explorer_reward_regression_v1_2`、V11、8槽与 seed `14278`，没有形成区别于现任冠军的新机制假设。旧 sidecar 生成于订单预滚动和首日资本基准修复之前，已退役；修后对完整冻结计划根的只读订单级复算使用 `2026-07-01` 至 `2026-08-04`、预滚动 `2026-06-30`、单席5万元，challenger/incumbent 费后收益约为 `-4.90%/+1.81%`，MDD 约为 `-9.74%/-6.00%`，候选明确落后。原 selector 冻结快照根已缺失，因此标准 result 保持 fail-closed、该复算只作关闭方向的诊断，不冒充 promotion-ready 证据；不启动 seed2，不再把同一默认 pack 的 scratch/continuation 当成新假设机械复训。
- 2026-08-02 explorer continuation 恢复对照补证：独立 recovery attempt 复用同一 `2026-06-29` 至 `2026-07-31` 计划窗、6月26日 preroll、20万元 equal-seat 账户、selector digest `e1e11de9f0b03cae` 与账户 digest `5e6ed3ef690249cf`，双方 coverage=1.0。恢复过程进一步发现计划身份门仍把混合 registry 顶层聚合 selector 版本当成所有席位身份，且嵌套 recovery 曾错误按输出目录反推 challenger manifest；现已统一为分席 `diagnostics.model_path` 优先、聚合版本仅作旧快照 fallback，并固定引用原训练 run manifest。真实52日计划 no-write 身份复核双方四席均通过。challenger/incumbent 的 rolling20 p50 约 `-1.98%/-0.91%`、25d 费后收益 `-2.27%/-0.77%`、RAR `-4.95/-4.30`、MDD `-2.84%/-1.02%`；候选交易更多、平均投入更高但收益和风险全面退化。身份修复不改变计划或收益，因此不为同一失败方向重复重放、不启动 seed2；“新池后仅普通 continuation”假设关闭。
- 2026-08-02 explorer 槽位敏感性诊断：同一 `2026-06-29` 至 `2026-07-31` 冻结 selector、当前冠军、20万元 equal-seat 滚动账户及同一 8 只 active symbols，仅反转槽位顺序时，约 `8.5%` 的股票日发生买入/观望翻转，原始目标仓位绝对差 P95 约 `0.664`、最大 `1.0`，证明 MLP 未充分学到排列一致性。正式端 8 个循环排列平均的 no-write 候选反而使 rolling20 p50 约从 `-0.04%` 退化到 `-0.16%`、25d 从 `-0.23%` 退化到 `-0.25%`、Sharpe 从 `-2.42` 退化到 `-5.54`，仅 MDD 从约 `-0.29%` 小幅改善到 `-0.26%`；因此 serving ensemble 方向关闭，不进入正式代码。下一单变量候选只允许训练侧 `active_symbol_permutation_policy=step_cyclic_v1`，正式 serving 仍单次推理；先做单 seed discovery，未改善即关闭。
- 2026-08-04 explorer `step_cyclic_v1` 最终同语义纠偏：旧训练 run 的两次 compare 共同使用四席各4.5万元、另留2万元无归属现金的账户种子，且一次历史复验把 `policy_raw_seat_local` 与 `formal_current` 混比，因此旧“两个 seed 均胜出”及“一胜一负”的具体数值全部失效。按 `2026-06-29` 至 `2026-07-31`、同一 selector digest `66bcba854e483174`、同一四席各5万元账户、同一 policy RAW 语义重新核验后：seed1 `14278` 为 `+16.36%`、MDD `-5.19%`；seed2 `14279` 为 `-9.06%`、MDD `-14.42%`；incumbent 为 `-2.12%`、MDD `-3.15%`。seed1 胜而 seed2 显著失败，双 seed 共识不成立；不晋级、不补第三 seed，`step_cyclic_v1` 假设关闭。历史 manifest 保持不可变审计，但缺少 `policy_raw_equal_seat_200k_four_50k_v1` 的 compare 不得再参与晋级或 registry 写入。
- 2026-08-04 opportunistic 短时域捕获候选关闭：`opportunistic_short_horizon_capture_candidate_v1` 仅把 reward 的 H5/H10/H20 权重由 `25%/60%/15%` 改为 `60%/25%/15%`，其余 V11、PPO、selector、费用和动作空间不变。同 seed `17040` smoke 中 candidate/control 费后约 `+0.06%/-3.12%`，因此进入正式续训；正式 run `rl_opportunistic_20260804_033714_7133` 在截至7月31日的 paired policy RAW 初检中 challenger/incumbent 为 `+0.40%/-5.29%`，但在最新完整窗口 `2026-06-30` 至 `2026-08-03`、selector digest `16d22f0615a53665`、账户 seed digest `dbec5e6dfddc7aff` 和 `policy_raw_equal_seat_200k_four_50k_v1` 下复验反转为 `-10.75%/-8.57%`，MDD 为 `-16.29%/-12.77%`，RAR 为 `-2.45/-1.82`。最新同窗中收益和风险均退化，seed1 失败；不启动 seed2、不写 registry、不追加训练量，该短时域假设关闭。早期7月31日结果只保留为窗口敏感性证据，不得覆盖最新同窗裁决。
- 2026-08-04 opportunistic 波动率过滤与循环槽位候选关闭：对当前 `2026-06-30` 至 `2026-08-03` policy RAW 窗口，selector 端 `volatility_20d<=6.5%` 可把收益从约 `-8.57%` 改善至 `+0.17%`，`<=8.5%` 改善至约 `-3.63%`；但在前一不重叠 `2026-05-25` 至 `2026-06-29` 窗口，`8.5%` 候选约 `-16.80%`，反而落后 control 的 `-14.42%`，120日分块亦约好坏各半。固定H5后验未显示被替换股票更差，而候选替换使日均约 `4.92` 个信号股票变化、约 `3.6` 个共同股票移动槽位，同股票同槽位目标仓位仍平均变化约 `6.6%` 至 `6.8%`，说明收益变化主要混入8槽上下文和路径依赖，不能据单窗硬编码阈值。随后固定 seed `17041`、同一候选池、V11、`20k+10k / 5 episodes`，只把训练槽位从 control 改为 `step_cyclic_v1`；candidate/control 费后约 `-2.79%/-2.07%`、RAR `-0.82/-0.45`、MDD `-5.75%/-9.92%`、交易胜率 `40.38%/30.43%`。候选虽降回撤并提高交易胜率，但主指标和RAR退化，故不进入 seed1、fair25d 或 registry。永久6.5%/8.5%硬过滤及 opportunistic 循环槽位假设一并关闭，不枚举第三阈值或其他轮换方式；历史 shadow/smoke 产物只作审计。
- 2026-08-02 最新同源可学习性与执行归因：以 `2026-06-29` 至 `2026-07-31`、fingerprint `2f96765b0bf2390f` 的冻结 selector、正式计划和各席真实标签时域重算，selector 分数与成熟后验的逐日日内 Spearman 均值为 stable H12 `+0.108`、trend H10 `+0.136`、opportunistic H5 `+0.009`、explorer H5 `-0.140`；8槽顺序对应值为 `+0.163/-0.053/-0.077/-0.066`，RL 目标仓位对应值为 `+0.180/+0.199/-0.029/-0.127`。因此事后机会边界为正不等于赢家可学习，尤其 opportunistic/explorer 不能把 oracle 差额全部归因给 RL，也不支持直接新增 selector 分数或排名 observation。对同一100份计划使用现有 evaluator `write=False` 比较 `signals_target_position_v1` 与正式订单重放，25d 收益差异仅约 stable `+0.31pct`、trend `-0.03pct`、opportunistic `+0.01pct`、explorer `0.00pct`；当前不存在四席普遍性的下游执行压制。后续不得以旧 RAW/formal 长窗结论直接弱化下游，也不得据当前 oracle 边界盲训；先形成能解释 selector 排序可学习性或 RL 种子方差的单变量机制假设。
- 2026-08-04 explorer selector 周训回执纠偏：8月3日候选曾由旧 `stock_selector_prequential_oos_v3_topk20` 回执按模型 fallback H5 聚合并定向晋级，回执缺少四席 `promotion_horizon_days_by_trader`，不得再作为新晋级或复用证据。冻结四折并未缺失预注册的 explorer 20d Top20 后验；在不重训、不改 registry 的只读重算中，candidate/incumbent 四折平均收益约为 `+4.34%/+1.22%`，平均超额约为 `+1.68%/-1.43%`，最新一折收益与超额均领先约 `+2.95pct`，按当前 v4 规则仍满足晋级条件。因此保留当前 explorer selector，不因旧 schema 机械回退；后续周训必须原生生成 `stock_selector_prequential_oos_v4_trader_horizon_topk20`，自动晋级消费者必须拒绝 v3、缺时域映射或 explorer 仍按 H5 的回执，不为该一次历史纠偏新增长期迁移入口。
  - 2026-08-22 追认边界：上述 v4 判断只描述当时采用的规则。后续确认 v4 的样本时间衰减与 MarketEnv 相似度锚点读取了 val/test 最新组，属于考试分区进入训练权重；因此 v4 及更早回执全部退出晋级和复用证据，只保留历史审计，当前必须重新生成 v5 train-only 权重锚点 OOS。
- 2026-08-04 current-incumbents 观察结论：当前 selector 定向更新后已用同一冻结 selector、四席 V11 冠军、`2026-06-30` 至 `2026-08-03`、20万元四席各5万元连续账户重建 policy RAW fair25d，stable/trend/opportunistic/explorer 费后收益约为 `+2.36%/-7.39%/-8.57%/-3.52%`，同期沪深300约 `-8.76%`。同源风格期机会边界显示 stable 动态 RAW 相对已选股票固定持有改善约 `+14.20pct`，trend/opportunistic/explorer 分别约 `-0.89/+2.64/-2.95pct`。对同一批每日 Top25 按各席真实 H12/H10/H5/H5 成熟后验重算，selector 分数日内 Spearman 均值约为 `+0.085/+0.172/+0.011/+0.047`；进入8槽的新候选相对被持仓占槽后丢弃候选的逐日后验差均值约为 `+3.12/+5.10/+0.71/+1.24pct`，bootstrap 95% 区间分别为 `[-1.48,+8.09]/[+0.61,+9.70]/[-2.00,+3.16]/[-0.26,+2.81]pct`。因此只有 trend 的排序与投影在当前窗有明确正证据；opportunistic 排序接近随机且区间跨0，下一步归 selector 层，不得继续用 reward/PPO 补救；stable/explorer 的投影差异也不足以单独立项。进一步按日比较未持仓槽位中 RL 正目标与零目标股票的后验差，四席 bootstrap 95% 区间同样均跨0，不能声称存在稳定的“低质量槽位被过度分配”机制。stable 不训练，trend 新冠军继续观察，opportunistic 已关闭的短时域/波动率过滤/循环槽位假设不重开并等待 selector 新证据，explorer 等待更多卖出重入样本；当前无满足单变量和可证伪要求的新 RL 假设，进入观察而非宣布目标完成。
- 2026-08-08 trend 离散目标仓位假设关闭：旧 v2 formal 的 5 桶候选 `rl_trend_20260806_161115_14650` 已在 paired policy RAW 中落后冻结 incumbent；迁移到无未来塑形、止损不代劳的 v3 后，又以 seed42、同一 selection 和 `4096+2048 / 5 episodes` 对照连续动作 `rl_trend_20260808_072523_1046` 与 5 桶动作 `rl_trend_20260808_084802_1143`。桶位费后均值虽由约 `-0.18%` 变为 `+0.56%`，但 MDD 从约 `-4.27%` 恶化到 `-22.50%`，blocked 从 `637` 增至 `954`，买入完成率从约 `22.0%` 降至 `16.6%`，止损压力下 adding-risk rate 从约 `37.0%` 升至 `70.7%`。结论：粗化目标仓位没有解决 5 万元账户的一手摩擦，反而放大仓位跳变和逆势风险；不进入 formal，不再把 bucketed action 当作 lot-size 修复。后续若研究无效动作，只能直接归因连续动作投影与惩罚尺度，不枚举更多桶数。
- 2026-08-02 RL serving 现金预缩放连续账户消融：复用同一 `2026-06-29` 至 `2026-07-31` selector、四席 V11 冠军、20万元 equal-seat 连续账户、正式 order builder、T+1 open、费用和滑点，只在隔离进程关闭 `_derive_seat_buy_delta_scale`，其余资金硬约束保留。正式/候选25d收益为 stable `+0.97%/+1.17%`、trend `-0.55%/-4.18%`、opportunistic `-1.01%/-3.09%`、explorer `-0.23%/-0.65%`；stable 候选虽多赚约 `0.20pct`，MDD 却从 `-0.30%` 恶化到 `-1.87%`、Sharpe 从 `4.32` 降到 `2.07`。候选连续账户最低现金约 `3.19万元`，说明结果不是透支伪收益；trend 另增至28笔拒单。结论：预缩放不是可直接删除的重复限制，它对三席收益和 stable 风险调整表现均有正价值；关闭预缩放方向冻结，不改正式逻辑。若未来研究资金压制，只允许提出不同的单变量分配机制并继续保留 seat cap、现金、order builder 和连续账户语义。
- 2026-07-27 本地意图影子语义收口：唯一入口改为 `run_fair25d_local_intent_shadow_attribution.py`，读取 `learning_intent_independent_producer_shadow_v1` 的 `local_*` 字段；当前正式计划仍由 `trader_rl_incumbent_serving` 产生，二者可出现动作方向不同。因此该对照只用于影子行为观察，禁止简称为 RAW，禁止解释为 RL 原始动作、正式下游损耗、放松风控或晋级证据。旧 RAW/formal 包装、direct 长窗、独立 smoke/analysis 入口与误导性产物均退役。后续若要归因 RL 到正式链的变化，必须从同一 RL action / target 的正式前后字段构造对照，且保持冻结席位上限。

### 5.3 explorer

- explorer 不是“天然训不出来”，而是更容易被错误研究结构带偏。
- explorer 历史强冠军更接近以下成功带：
  - `selection_mode=reused_artifact`
  - 候选池结构接近 `24 / 48 / 4`
  - `fine_selection_priority_ratio` 接近 `0.3`
  - `fine_selection_min_ordered_count` 接近 `48`
  - `turnover_penalty_coef` 接近 `0.00018`
  - `holding_count_penalty_coef` 接近 `0.006`
  - `risk_pressure_reward_scale=0.0`
- explorer 若要声称“在复现历史强冠军结构”，不能只看票池与 `priority_ratio`。
  - 还必须同时核对：
    - `seat_target_position_buckets`
    - `preferred_holding_count_*`
    - `reward_contract_version` 与因果 reward 参数
    - continuation scales
  - 人话： explorer 很容易出现“表面像旧冠军，动作语义其实已经换了”，这类半复现常会导致 buy request / fill 断崖式塌缩。
- 这类成功带的共同特征不是“holding 更长”，而是：
  - fill 更健康
  - execution friction 更低
  - after-fee 与 rolling20 更容易转正
- 经验含义：
- explorer 的进步通常先来自 execution / fill 友好的研究结构，而不是先来自 holding 修形。
- 2026-08-02 槽位轮换反证：`step_cyclic_v1` 在同一 `2026-07-31` selector、V11、seed1 和 `220k+200k` 下，paired formal-current 的 rolling20 p50、25d、MDD、费用和交易数全部弱于 incumbent。它把 selector 排名顺序当成可随意轮换的位置，实际抹掉了前排优先信息；该方向关闭，不做 seed2、不晋级、不原样增加预算，serving 保持原顺序单次推理。
- 当前数据复核补充：若 explorer 的每日候选池本身 20d 中位收益偏弱，下一轮优先修候选池 / LGBM 标签语义，而不是只加 RL timesteps；默认应从宽泛 `structural_repair_v1` 收窄到 `explorer_repair_horizon_confirmation_v1` 这类强修复确认语义。
- 2026-07-03 上帝视角复盘补充：2026-05-22 至 2026-06-26 同窗内，explorer selector 前排后验收益显著弱于 trend/opportunistic，10d p50 约 `-2.25%`、20d p50 约 `-2.90%`，且 top5 的 10d p50 约 `-4.39%`，反而弱于低排名组。该证据支持“explorer 当前主要 blocker 是候选池 / LGBM 个性标签语义或排序方向，而不是单纯 RL timesteps 不足”；正式 adopt 前仍只能用 `explorer_repair_horizon_confirmation_v1` 候选池做隔离 fixed-pool RL 验证，不得把 research selector 直接写 current。
- 2026-07-21 复核补充：当前 registry explorer current 仍可读到 `structural_repair_v1`，与强修复确认目标口径不一致。`pair_20260716_explorer_horizon_label_current_asof20260715` 的 baseline 与 candidate 最终标签语义相同，不能作为 `explorer_label_only_delta` 正向证据；后续 paired-control 必须显式核验最终 label family、industry neutral、epsilon、tail threshold 的有效差异。未形成真实标签 A/B 前，不得 adopt，也不得据此启动 explorer RL challenger。
- 2026-07-21 运行态纠正：以上“registry 仍为 `structural_repair_v1`”仅是当时历史快照，不再代表 current。现行 registry 与 `2026-07-20` 正式 manifest 一致，explorer 已 targeted adopt `label_v7_industry_neutral_explorer_repair_horizon_confirmation_v1_h5`。该标签族本身已使用 5/10/20/60d 多周期结果，版本尾缀 `h5` 不能单独证明或构成时域差异；`pair_20260716_explorer_horizon_label_current_asof20260715` 的“无有效标签差异”结论仍有效。后续若构造候选，必须显式改变多周期收益/回撤权重或风险约束，并以 research-only paired-control 验证；未经新证据不得改变正式 registry 或启动 explorer RL challenger。
- 2026-07-02 fixed-pool RL 首个结果补充：使用修后 selector 候选池后，explorer trial_000 的执行摩擦明显改善（buy fill 约 `0.736`、blocked 约 `0.086`），但收益仍未转正（after-fee total 约 `-10.22%`、rolling20 after-fee 约 `-3.28%`、quality gate false）。这说明 explorer 的弱点已不再只是候选池/买不到票；下一步应在保留修后 fixed candidate pool 的前提下，继续诊断 RL reward 持仓语义、止盈止损/卖点、仓位上限与短中期确认，而不是把 selector label delta 直接 adopt 成正式解法。
- 在 `currentcg + reused_artifact` 语义下，若把 explorer 的
  - `fine_selection_priority_ratio` 推到 `0.45+`
  - `fine_selection_min_ordered_count` 推到 `80+`
  - 并叠加更激进的 `seeded_shuffle_scan` / 非零 `risk_pressure_reward_scale`
  当前窗口里更容易出现 `fill` 继续塌、`blocked` 继续高、`rolling20` 转负的 collapse。
  - 方法含义：这类激进 execution-focus 带在 explorer 上不应默认继续加 trial / 加 timesteps；下一轮应先回到更接近旧强冠军与已验证正收益候选的温和带（约 `priority_ratio=0.3~0.35`、`min_ordered_count=48~64`）重新确认 execution 质量。
- 当前若要做 explorer challenger-first 研究，默认优先从以下最小组合起手：
  - `param_section=schedule_overrides_explorer_challenger_first_v1`
  - `objective_mode=formal_money_primary_v1`
  - `secondary_acceptance_mode=formal_quality_guard_v2_wide_v1`
  - `selection_artifact_from_candidate_order=top24top48_holdout4_currentcg_v1`
  - `candidate_file` 优先使用修后 selector 生成的隔离 `candidate_symbols_by_trader.json`；正式 registry adopt 需要用户单独确认。
  - `schedule_mode=formal` 且使用该固定池语义时，实际加载数必须为 broad `24`、fine `48`；不得因 research smoke 默认上限静默降为 `2 / 2`。不满足即拒绝本次 research，避免把极小池 smoke 误读为 explorer challenger 方向。
  - 当前 scratch-only 研究 runner 里，`continue_stage* / continue_lr_scale / seat_target_position_buckets` 不应继续当成 explorer challenger-first 的主动搜索维度；这些键在该研究路由里更接近元数据或 inert key，容易制造“看起来在搜，实际没生效”的假象。
  - 人话：先把票池固定成接近历史强冠军的 `24 / 48 / 4` 结构，再在这个稳定语义里判断当前窗口有没有 challenger，而不是继续在 sampled 票池里混着看。

## 5）稳定反模式

### 6.1 通用反模式

- 反模式 1：把单次漂亮数值当成可晋级 challenger。
  - 单点漂亮 `rolling20` 不等于 ready challenger。
- 反模式 2：不做同窗公平对比，直接宣布“新模型更强”。
- 反模式 2.1：把历史冠军旧窗口里的漂亮成绩，当作当前 incumbent 的永久基线。
  - 这样会把“历史上曾经强”误读成“当前近期市场里仍然同样强”，会直接破坏 challenger 判断。
- 反模式 2.2：训练日、候选池日、compare 基线日混着用，但口头上仍说“同窗公平”。
  - 这会把结构进步、候选池变化和市场窗口变化混在一起，最后无法判断 challenger 到底是真的更强，还是只是换了比较口径。
- 反模式 2.3：把 training manifest 里的 compare 摘要，和 formal-current replay / offline eval 的公平基线混成同一个数。
  - 这样会把“训练侧诊断摘要”误读成“当前可替换判断基线”，直接导致后续目标阈值、confirm 结论和晋级判断一起跑偏。
- 反模式 2.4：把 current-incumbent 的 `20d` 公平基线，和 challenger 的 `25d formal-current` 窗口总收益直接并排判胜负。
  - 这样会把不同窗口、不同语义的数混成一个结论；最常见后果是误把“research-only 25d 总收益诊断”说成“已经在正式主门下打赢 incumbent”。
- 反模式 3：一轮失败后只会加 trial、加 timesteps、加预算，不先判断是不是结构失配。
- 反模式 3.1：把“历史强冠军当时用了更大训练量”直接解释成“当前失败的首要原因就是训练量不够”。
  - 历史强冠军可以提示预算上限，但不能替代当前窗口的结构诊断；只有先证明当前结构真钱语义成立，训练量升级才有业务意义。
- 反模式 3.2：多资产 seat 环境把同一个整数 step 当作同一个真实交易日，却未按真实市场日历处理停牌/缺失行。
  - 正式训练准备必须在 MarketEnv 接合点统一到市场交易日历：缺失行只能前填过去已知价格作估值，且 `volume=0`，继续复用既有可交易性检查阻断成交。不得后填、伪造交易 bar、用未来信息补洞或仅靠重抽样规避。时间轴一致性未通过时，不得训练或比较 observation。

### 6.2 explorer 反模式

- 反模式 1：过早把 holding 风格放到真钱能力前面。
  - 当 after-fee、rolling20、fill、blocked 一起恶化时，优先判断为研究结构失配。
- 反模式 2：空 artifact 或明显偏离历史成功带的过宽票池设置。
  - 这类结构更容易把 explorer 推向 execution / fill collapse。
- 反模式 2.1：明明想验证 current candidate pool，却没有先固定成可复用 artifact。
  - 若研究目标是“current pool vs incumbent pool”的公平 A/B，必须先使用 fixed artifact 语义；否则结果会退回 sampled / 动态池，不具备同口径可比性。
- 反模式 3：把 repeated prune 简单解释成“训练量不够”。
  - 若中低训练量已稳定表现为负 after-fee、低 fill、高 blocked，应先改研究结构。

## 6）研究门禁与正式门禁的协调原则

- research gate 的任务：
  - 快速筛掉明显错误方向；
  - 尽快找到有希望的 challenger；
  - 不把研究阶段做成第二套正式发布门。
- formal gate 的任务：
  - 在同窗、同语义下判断是否能替换 incumbent；
  - 防止把 research-only 的漂亮数值直接误晋级。

方法结论：

- research gate 应尽量贴近 formal gate 的赚钱语义。
- formal gate 继续保留 relative incumbent 主逻辑。
- 如果研究阶段长期训不出 challenger，优先反思研究结构，不优先归因于正式门太严。

## 7）优先继承的经验顺序

- 先继承 same-window 公平 compare 语义，再谈“更强”。
- 先继承 weakest-trader-first 的资源分配思路，再决定是否全员重训。
- 先继承历史强冠军的成功结构，再决定要不要改研究方向。
- 先继承 execution / fill / friction 的真钱约束，再谈 holding 风格修形。
- 先判断当前 run 是“结构失配”还是“仅差训练量”，再决定是否上百万步预算。
- 若要研究 current candidate pool，本轮起手优先使用自动物化 fixed artifact 的方式，不再依赖手工补 JSON。

## 8）何时更新本文

- 只在以下情况更新：
  - 新冠军正式晋级，且方法判断发生变化；
  - 某个 search structure 连续多次有效，已可上升为稳定经验；
  - 某类失败连续重复，已经形成稳定反模式；
  - 共享骨架或 trader 个性边界的判断真的变了。
- 不要为了以下内容更新：
  - 普通 batch 日志；
  - 单次漂亮 trial；
  - 尚未复现的直觉；
  - 当前窗口的临时操作安排。

## 9）方法更新模板

- 适用范围：
  - `shared / stable / trend / opportunistic / explorer / gate`
- 方法结论：
  - 只写会改变下一轮设计或判断的稳定结论
- 推荐动作：
  - 下一轮应该继续什么 / 停止什么 / 优先验证什么
- 证据入口：
  - 只保留必要路径，供后续 AI 追溯
- 证据级别：
  - `formal` 或 `research-only`

不要写成：

- 某天某轮调试跑了什么
- 哪条样本看起来漂亮
- 一串阶段日志
- 只在当次调试里有意义的背景说明
