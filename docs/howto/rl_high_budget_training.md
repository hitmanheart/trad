文件路径：docs/howto/rl_high_budget_training.md
文件名：rl_high_budget_training.md
文件职责：说明 RL 高预算长跑训练的业务目标、适用场景、正式入口、固定报告与验收口径，避免后续忘记这条能力或手工拼命令导致脑裂。

# RL 高预算长跑训练（人工触发）

## 1）我们想做什么 / 为什么 / 怎么验收

- 我们想做什么（目标）
  - 为 trader RL 提供一条独立、标准化的“高预算长跑训练”入口，用在模型刚建立、observation 大升级、连续多轮未晋升等场景。
- 为什么要做（贴近炒股赚钱）
  - 当前周常默认 `50000 + 20000` 更像“持续保养”，不够支撑连续动作、多资产席位、市场/板块环境输入下的首轮强化学习补强。高预算长跑的作用，是给模型足够多的练习量，让它更快形成可续训、可比较、可晋升的策略。
  - 截至 `2026-03-22`，高预算长跑与常规周训已开始共享同一套 repeat 编排核心。人话：以后尽量保持“同一训练方法，只调训练量和频率”，减少一边调好了、另一边忘记同步的风险。
  - 当前正式纪律补充：高预算长训默认仍只走一条正式训练主线；但 formal repeat 已收口为“第 1 轮 `new_pool`、第 2 轮起按配置决定是否 `same_pool`”，不再是“所有 repeat 都全 `new_pool`”。
  - 截至 `2026-03-24`，高预算主线也不再允许 `shadow reset` 混入默认训练语义；若真要做 reset 排障，只能单独走 `tools/run_rl_shadow_reset_diagnostic.py`。
- 做完如何判断有没有用（可执行验收）
  - 至少看：
    - `quality_gate`（质量门，意思是“这轮训练结果有没有达到最基本可用标准”）
    - `promoted`（是否晋升成当前更强模型）
    - `turnover_cost_ratio`（换手成本占比）
    - `profitability_mean / max_drawdown_mean / trade_win_rate_mean`
  - 若涉及 `opportunistic` 身份或 4-trader 分工判断，统一回看：`docs/howto/rl_role_contracts_and_style_divergence.md`
  - 若涉及“这轮训练没转成真钱改进，到底卡在 RL 还是卡在别层”，统一回看：`fix-jiaqiang-1.md`
  - 若涉及“当前输入够不够支撑这个 trader / 这轮 reward 候选到底改了什么 / 动作为什么落地后被打折”，统一看：
    - manifest 的 `metadata.role_observation_fit_audit`
    - manifest 的 `metadata.reward_candidate_pack_summary`
    - manifest 的 `metadata.execution_friction_summary`
    - `python tools/show_rl_training_batch_summary.py`
    - `python tools/write_rl_training_handoff.py`

## 1.1）和 `fix-jiaqiang-1.md` 的关系（防止又把所有责任压回 RL）

- 本文负责什么
  - 只回答“RL 高预算长训怎么跑、怎么验收、怎么避免训练工具脑裂”。
- 本文不负责什么
  - 不回答“项目以后哪些职责继续留在 RL、哪些逐步迁给监督学习 / Bayes-Kelly / Team Gate”。
- 当前固定理解
  - `training_post_eval`（训练后云端复盘，人话：训练跑完后的综合复盘）不是“只看 RL 自己表现”的单页总结。
  - 它后续要越来越多读取 `stock_selection_quality / position_sizing_posterior / Team Gate / profit_path_diagnostics / review_case_pack / review_memory`。
- 人话
  - 先承认今天正式默认仍是 RL 主脑，再按 `fix-jiaqiang-1.md` 的顺序去看：是不是票没选对、仓位没放对、团队调权没做对，最后才说 RL 没学好。

## 2）什么时候用

- 推荐用
  - 当前 observation 刚升级，模型需要重新适应新输入
  - 某个 trader 还没有足够强的 incumbent（当前冠军模型）
  - 连续多轮周常训练都没有晋升，怀疑训练量不够
  - 你准备在夜间留出 6–8 小时左右给 RL 大训练

- 不推荐用
  - 日常每周自动训练
  - 白天频繁调试阶段
  - 训练主逻辑/数据口径还在频繁变动的当天

## 3）正式入口（唯一推荐）

- 先记住这 3 句话（给新 AI / 新窗口）
  - 真正训练主链是 `zservices/training/rl_training_runtime.py`
  - `tools/run_rl_training_from_schedule.py` 是统一编排外壳，负责把 schedule/参数整理后交给 runtime
  - `tools/run_rl_high_budget_training.py` 是统一“高预算参数外壳”（人话：同一套训练方法，只调整预算、pass、并发、续训护栏）
  - 后续若要比较 `d1_observation_v5 / v6 / v7 / v8...`，默认先改 `--observation-schema-version`，不要再新造版本专用 runner

- 推荐命令
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_high_budget_training.py --trader-types stable,trend,opportunistic,explorer --observation-schema-version d1_observation_v9_sector13"`
  - 如需强制单 trader 串行：`docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_high_budget_training.py --trader-types stable --max-parallel-traders 1 --observation-schema-version d1_observation_v9_sector13"`
  - 当前正式提醒：`d1_observation_v8_sector10` 已降级为上一正式历史版本，只用于历史回放/对照解释，不再作为默认训练入口。

- 当前默认高预算口径
  - `formal_repeat_runs=1`
  - `stage1_timesteps=200000`
  - `stage2_timesteps=80000`
  - `eval_episodes=20`
  - `base_seed=42`
  - `pass_seed_stride=1000`
  - 正式 repeat 口径：
    - 第 1 轮固定 `new_pool`
    - 第 2 轮起若 `config/training_schedule.json` 配置了 `formal_repeat_selection_mode=same_pool`，则复用上一轮 `selection_symbols.json`
    - 人话：先让模型面对新题做泛化，再用同一套题拆分“真退步”与“股票池抖动”
  - 默认要求：`index_daily` ready；否则工具会直接阻断长跑，避免拿旧指数数据空跑
  - 自 `2026-04-15` 起，工具还会读取 `runtime_data/stock_selection_quality_weekly_rollup_last.json` 做 selector 快检：
    - 默认先看最近 `4` 周 / `12` 周的 `real_weekly` `20d/60d avg_topk_avg_return`
    - 若 `real_weekly` 缺样本，再退回 `replay_weekly` 做提示，但不直接拿回放结果硬拦高预算
    - 若最近 `4/12` 周里有 `2` 个及以上 trader 的 `20d` 持续为负，且可用 `60d` 也持续为负，则默认阻断高预算，提示先修 selector
    - 如确认这次仍要人工强行开跑，可显式加：`--allow-selector-quality-risk`
  - 如需“整夜长训但不要从 0 开始”：
    - `sequential_passes>=2`
    - `disable_shadow_reset=true`
    - `require_continue_source=true`
  - 自 `2026-04-15` 起，允许在高预算前先加一段“低预算多 seed 筛选”外壳：
    - 入口仍是 `run_rl_high_budget_training.py`
    - 筛选阶段底层仍调用 `run_rl_training_from_schedule.py`
    - 人话：不是第二套训练链，只是在正式长训前，先用更便宜的训练量跑几颗 seed，挑出更值得继续烧高预算的起点
  - 筛选阶段当前最小纪律：
    - 只作为高预算前置筛选，不替代正式 `offline_eval / promotion_evidence`
    - 优先看 `profitability_after_fee`（费后收益，人话：扣完真实交易成本后还剩多少）再看 `compare_score`
    - `new_pool / same_pool` 仍复用正式 repeat 纪律：第 1 轮固定 `new_pool`，后续 repeat 是否 `same_pool` 由 schedule 决定
    - 若筛选阶段没有产出可续训候选，则高预算主阶段继续按原默认续训来源执行，不得静默伪造“已筛到最佳 seed”
  - 自 `2026-04-15` 起，允许在高预算主结果后追加一轮 `paired same_pool` 诊断对照：
    - 开关：`--paired-same-pool-diagnostic`
    - 诊断阶段会复用主结果的 `run_id` 作为：
      - `reuse-selection-from-run-id`（复用同一股票池）
      - `compare-baseline-run-id`（把主结果当配对基线）
    - 同时会把 `registry_write_enabled=false` 写死在诊断 schedule 里
    - 人话：正式成绩先看 `new_pool` 主结果；如果还想知道“这次改善到底是不是股票池抖动”，再顺手补一轮 `same_pool` 控制变量对照
  - `stable` 当前默认口径：
    - 只要存在兼容冠军，就按历史冠军继续训练
    - 如真要对 `stable` 做 `shadow_reset_candidate`，必须显式走诊断/专项动作，不允许静默混进正式高预算续训

- 人话解释
  - `stage1`：在更大的股票池里做广覆盖学习
  - `stage2`：回到更贴近 trader 风格的候选池里做细化学习
  - `max_parallel_traders`：标准工具外层一次最多同时开几个 trader；默认 `2`，如果本次只跑 1 个 trader，会自动退回单 trader 串行，不需要额外换命令
  - `sequential_passes`：同一轮高预算训练连续跑几遍；后一遍优先接着前一遍 challenger 继续练，不要求前一遍必须先 promoted（晋升成正式冠军）
  - `base_seed`：本轮长训的起始随机种子
  - `pass_seed_stride`：每个 pass 的种子步长；例如 `base_seed=42`、`pass_seed_stride=1000` 时，第 1/2/3 轮分别用 `42/1042/2042`
  - `disable_shadow_reset`：本次长训禁用冷启动重置，避免“本来想续训，结果被系统改成从 0 开始”
  - `require_continue_source`：先检查每个 trader 是否已有可续训起点；找不到就直接阻断，不让冷启动混进这次长训
  - `allow_selector_quality_risk`：明知道 selector 快检提示“最近股票池持续偏弱”，仍然人工放行这次高预算；只建议在明确做诊断对照时使用
  - `screening_*`：高预算前的低预算筛选参数；人话：先花小钱试几条路，再把大钱压到更像样的那条路上
  - `paired_same_pool_diagnostic`：主结果完成后，再补一轮 same_pool 控制变量；人话：帮你判断“真钱改善”里有多少是模型本事、有多少只是股票池采样抖动
  - 截至 `2026-03-21`，同一轮 `sequential_passes` 的后续 pass 已改为优先续“当前 batch 内 best-so-far challenger”，而不是机械续上一轮最后一次结果。
  - 人话：现在多 pass 的意义不再只是“同一个老师再讲一遍”，而是“用不同随机起点去找更强版本，再把这一轮里表现最好的那个继续往上练”。
  - 截至 `2026-03-22`，常规 formal repeats 也已对齐同样的“best-so-far + 重复搜索诊断”逻辑；高预算只是把预算和 pass 数放大，不再单独拥有另一套 repeat 方法。
  - 这条工具会同步覆盖：
    - `stage1/2`
    - `cold_start_stage1/2`
    - `shadow_reset_stage1/2`
  - 目的是避免同一轮长跑里，不同训练模式吃到不同强度预算
  - 版本 compare 纪律：
    - 允许：继续走这条高预算入口，只切 observation 版本、trader 范围、pass、预算
    - 不允许：因为今晚要比 `v5`、`v6`，就额外长出 `run_rl_v5_probe.py`、`run_rl_v6_compare.py` 这类脚本
    - 验收方式：看命令是否仍是 `run_rl_high_budget_training.py -> run_rl_training_from_schedule.py -> rl_training_runtime.py` 这条链，而不是出现第三套训练主链
  - 已知历史缺陷提醒：
    - `d1_observation_v6_market4_probe` 明确**不包含** `d1_observation_v5` 的股性 5 维
    - 人话：旧 `v6` 不是“v5 再加 4 维”，历史复盘不能把它误读成更全输入

## 3.0）新增固定读板项（2026-04-15 起）

- 我们想做什么（目标）
  - 让高预算训练结束后，直接看固定出口就能回答：输入是否适配 trader、reward 候选到底想修什么、训练动作为什么落地会被打折。

- 为什么要做（贴近炒股赚钱）
  - 如果这 3 件事看不清，就很容易把“输入不够、奖励没打到、执行被卡住”混成一个问题，最后夜里烧了很多训练量也很难真正修到会赚钱。

- 做完如何判断有没有用（验收）
  - `python tools/show_rl_training_batch_summary.py` 会新增：
    - `research.<trader> obs_fit=...`
    - `research.<trader> reward_pack=...`
    - `research.<trader> exec=...`
  - `python tools/write_rl_training_handoff.py` 会新增：
    - “Observation 适配审计”表
    - “Reward 候选包”表
    - “执行摩擦摘要”表

## 3.1）隔离 compare 正式机制（保留机制，不保留一次性脚本）

- 我们想做什么（目标）
  - 在不污染正式冠军表的前提下，对 `v5 / v6 / v7...` 做公平高预算 compare。
- 为什么要做（贴近炒股赚钱）
  - 新输入版本没隔离就直接写正式冠军，容易把真钱主线误切到未验证模型；先隔离 compare，才能先拿证据再决定是否接班。
- 做完如何判断有没有用（验收）
  - 必须同时满足：
    - compare 结果不写 `runtime_data/trader_rl_incumbent_registry.json`
    - schedule 通过 `--allow-diagnostic-schedule --dry-run` 验证
    - 最终仍按正式业务指标比较：`profitability_after_fee / risk_adjusted_return_mean / max_drawdown_mean`

- 正式步骤
  - 第 1 步：用统一高预算入口生成目标版本 schedule  
    - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_high_budget_training.py --trader-types stable,trend,opportunistic,explorer --observation-schema-version <TARGET_SCHEMA> --dry-run"`
  - 第 2 步：把生成的 schedule 复制为 isolated compare schedule，并加护栏
    - 每个 trader 节点写：`registry_write_enabled=false`
    - `__schedule_meta__` 里写：
      - `diagnostic_only=true`
      - `diagnostic_kind=rl_observation_compare_isolated`
      - `do_not_use_for_regular_weekly_training=true`
      - `registry_write_enabled=false`
  - 第 3 步：正式入口先做 dry-run 验证
    - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --mode formal --schedule-path <ISOLATED_SCHEDULE> --allow-diagnostic-schedule --dry-run"`
  - 第 4 步：通过后再开跑 isolated compare
    - 允许顺序跑多个 observation 版本
    - 但不允许再提交一次性版本专用 runner 进仓库

- 治理纪律
  - 允许长期保留：compare 机制与 howto
  - 不允许长期保留：某一晚专用的硬编码时间戳脚本、receipt、临时 schedule、专用 launcher

## 4）固定报告

- 稳定指针
  - `runtime_data/tmp/rl_high_budget_training_last.json`
  - `runtime_data/tmp/rl_high_budget_training_progress_last.json`

  - 报告至少回答
  - `index_daily` 是否 ready
  - `stock_selection_quality_quickcheck` 是否提示“先修 selector 再开高预算”
  - `per_trader_min_profile`（4 个 trader 的最小差异配置集摘要，人话：现在到底哪些训练关键开关已经按角色分开，哪些还在共享）
  - `training_schedule_profile_audit`（训练日程差异审计，人话：4 个 trader 当前实际吃到的关键排班参数快照）
  - `reward_knob_influence_audit`（奖惩旋钮近似影响占比审计，人话：当前 reward 参数到底有没有真正打到交易行为上）
  - 若启用了低预算筛选：
    - 是否真的执行了筛选阶段
    - 筛选阶段每个 trader 最终选中了哪一个 `run_id / repeat_index / seed`
    - 筛选阶段选优口径是否为“费后收益优先”
  - 若启用了 `paired same_pool` 诊断：
    - 主结果对应的 `formal run_id`
    - 诊断对照对应的 `same_pool run_id`
    - 是否明确写出 `formal_result_is_official=true`
    - 是否明确写出 `same_pool_result_is_diagnostic_only=true`
    - 是否明确写出 `registry_write_enabled=false`
  - 每个 trader 是否完成
  - 是否通过 `quality_gate`
  - 是否 `promoted`
  - 是否写入正式 `incumbent registry`
  - 是否保持原 `incumbent` 或替换为新 `incumbent`
  - `observation_schema_version`
  - `feature_set_id`
  - 主要收益 / 回撤 / trade_win_rate / turnover_cost_ratio

  - 进度文件至少回答
  - 当前是否还在运行
  - 当前是第几轮 `pass`
  - 当前活跃的 trader 是谁
  - 已完成百分比（人话：整夜大训练现在大概跑到几成）
  - ETA（预计完成时间；人话：大概还要等多久）
  - 说明：这是运行期只读事实，用于盯夜跑，不替代最终固定报告
  - 截至 `2026-04-13`，父层总表会尽量实时订阅子层进度：
    - `active_training_tasks.json` 会跟随 formal 波次 / 子 trader 完成事件刷新
    - `rl_high_budget_training_progress_last.json` 会在当前 pass 运行中同步 child batch 的活跃 trader / 已完成单位 / ETA 估算
  - 人话：现在不只单 trader 进度文件会动，外层总表也会跟着更新；但真出现冲突时，仍以 `rl_training_progress/<run_id>.json` 为最细事实来源

## 4.1）`per_trader_min_profile` 当前固定口径（自 2026-04-15 起）

- 我们想做什么（目标）
  - 让高预算报告直接回答：4 个 trader 当前最小差异配置集到底是什么，后续该沿着哪些差异继续做去同质化，而不是靠人脑翻 `training_schedule.json`。

- 为什么要做（贴近炒股赚钱）
  - 如果连“现在 4 个 trader 哪些训练开关真的不同”都说不清，后面就很容易把训练差异、角色分工和真钱改善混为一谈，继续烧训练预算却说不清哪条赚钱腿真的被拉开了。

- 做完如何判断有没有用（验收）
  - 至少看高预算正式报告里：
    - `per_trader_min_profile.summary_line`
    - `per_trader_min_profile.differing_fields`
    - `per_trader_min_profile.shared_fields`
    - `traders.<trader>.training_schedule_profile`

- 当前最小差异配置集（正式定义）
  - `seed_policy=shared_batch_seed_v1`
    - 人话：当前仍共用一轮高预算的 `base_seed / pass_seed_stride`，先不在这一层再拆 4 套 trader 独立随机种子，避免把高预算外壳又扩成第二套训练语义。
  - `profile_fields`
    - `ent_coef`
    - `turnover_penalty_coef`
    - `holding_count_penalty_coef`
    - `risk_pressure_reward_scale`
    - `formal_repeat_runs`
    - `formal_repeat_selection_mode`
    - `repeat_seed_stride`
    - `fine_selection_priority_ratio`
  - `candidate_sampling_fields`
    - `formal_repeat_selection_mode`
    - `repeat_seed_stride`
    - `fine_selection_priority_ratio`
    - 人话：这 3 个字段就是当前最小“候选采样差异化”入口；如果它们长期没拉开，4 个 trader 更容易继续吃到过于相似的题目。

- 当前边界（必须守住）
  - 这是“报告与审计收口”，不是新增第二套训练主链。
  - 若未来真要引入 trader 独立 `base_seed`，必须另开专题评审，并先证明“共享 batch seed + 现有差异配置”已经不足以支撑去同质化。

## 5）读板配合

- 训练进度
  - `docker compose exec -T scheduler sh -lc "python tools/show_rl_training_progress.py --watch 60"`
  - 判断“现在是不是真的还在训练”，优先看：`runtime_data/tmp/active_training_tasks.json`
  - 人话：`runtime_data/tmp/rl_training_progress/*.json` 与 `runtime_data/tmp/rl_high_budget_training_progress_last.json` 都属于运行期快照，旧文件可能保留；它们适合盯进度，不适合单独当作“后台仍在跑”的唯一证据。
  - 截至 `2026-03-30`，`tools/show_rl_training_progress.py` 会先结合 `active_training_tasks.json` 给出事实提示：
    - 没有活跃 RL 训练时：明确提示“最近一次历史进度”或“疑似历史残留”
    - 有活跃 RL 训练时：明确提示“当前存在活跃训练，但以下为所选进度文件”

  - 系统概览工作台
  - `系统概览 -> 周期工作台`
  - 人话：现已拆成 `训练任务表` 与 `其他自动任务表`。前者专盯训练主链，后者专盯每日数据采集、选股、计划生成、周度治理等自动任务，避免训练状态和日常生产任务混在一起看不清。
  - 截至 `2026-03-22`，顶部还会额外显示 `当前运行中训练`，事实来源：`runtime_data/tmp/active_training_tasks.json`
  - 人话：现在能直接看到“后台是不是正在练、练谁、什么时候开始”；其中 formal 为了稳定训练，默认只保留开始/结束级别事实，不强求中途 ETA。
  - 高预算长训摘要里会直接带出 `turnover_cost_ratio` 均值（换手成本占比的人话读板），方便判断收益是不是靠过度换手硬刷出来的。
  - 自 `2026-04-12` 起，通过 `tools/run_rl_training_from_schedule.py` 直接发起的正式训练批次，在 batch 成功结束后也会自动尝试触发 1 次 `training_post_eval`（训练后云端复盘）。
  - 人话：以后不只 scheduler 自动训练有训练后复盘，人工正式长训也会自动补这条反馈闭环，减少“训练完了但没人总结”的信息断层。

- `fix-jiaqiang-1` 实施期固定读板顺序
  - 先看 `runtime_data/stock_selection_quality_last.json`
  - 再看 `runtime_data/position_sizing_posterior_last.json` 与 Team Gate 相关正式证据
  - 再看 `runtime_data/profit_path_diagnostics_last.json`、`runtime_data/review/review_case_pack_last.json`、`runtime_data/review/review_memory_last.json`
  - 最后再回看 `runtime_data/tmp/rl_training_batch_last.json`、`training_post_eval`
  - 人话：先分清“票池问题 / 仓位问题 / 团队调权问题 / 执行损耗问题”，最后再判断是不是 RL 模型本身该背锅。

- 批量结论
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/show_rl_training_batch_summary.py --auto-mode formal"`
  - 截至 `2026-03-21`，批量汇总也会补出：
    - `avg_monthly_return_20d`（近似月平均收益；人话：平均每个月大概赚多少）
    - `profitable_month_ratio_20d`（盈利月份占比；人话：有多少个月是赚钱的）
    - `evalp1.<trader>.baseline`（当前业务计划相对 equal_weight、本轮 challenger 相对 incumbent 的差值）
    - `evalp1.<trader>.multi_window`（多窗口稳定性；看是不是只在少数窗口碰巧好）
    - `evalp1.<trader>.cross_seed`（跨 seed 稳定性；看是不是只在某个随机起点碰巧好）
    - `reward.<trader>`（奖惩旋钮影响摘要；看换手惩罚、无效动作惩罚、持仓数惩罚、风险压力奖励大概打到多大力度）
  - 当前解释纪律（必须守住）
    - `reward_knob_influence_audit` 只是一层“近似影响占比审计”，不是逐步精确 reward 分解
    - `turnover / invalid_action` 主要基于现有 proxy 计数
    - `holding_count / risk_pressure` 当前优先回答“有没有打到行为上、量级大概多大”，不允许误读成“已经完成全量逐步归因”

- 高预算正式报告
  - `runtime_data/tmp/rl_high_budget_training_last.json`
  - 每个 trader 现在还会补：
    - `traders.<trader>.evaluation_p1.baseline_delta`
    - `traders.<trader>.evaluation_p1.multi_window_consistency`
    - `traders.<trader>.evaluation_p1.cross_seed_consistency`
  - 批次级还会补：
    - `search_reuse_diagnostics`
  - 人话：如果某一轮多 pass 其实在“同 seed + 同续训起点”反复绕圈，这里会直接提醒，避免把重复训练误判成模型天花板。
  - 人话：训练跑完后，不只看“这轮赚不赚钱”，还看“相对基线是不是更强、换几段窗口还稳不稳、换 seed 还稳不稳”。

- 交接回执
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/write_rl_training_handoff.py --auto-mode formal"`

## 6）边界（必须遵守）

- 允许做的
  - 人工按需触发高预算长跑
  - 用统一工具生成临时 schedule
  - 用固定报告验收是否值得继续续训/晋升

- 不允许做的
  - 不把这条高预算入口变成每天/每周自动任务
  - 不把 `same_pool / new_pool` 当常规高预算双跑
  - 不手工复制一份长期独立 schedule 当第二主链
  - 不绕过 `tools/run_rl_training_from_schedule.py` 直接造新的训练执行逻辑
  - 不再额外保留 `opportunistic` 的 `semantic_rebase` 旁路入口；新参数/新语义切换统一仍走这条高预算入口，并由人工决定首轮合格结果是否成为新的 `incumbent`
  - 不把 `shadow reset` 诊断混进这条高预算入口；那种场景单独走：`docs/howto/rl_self_bootstrap_shadow_reset.md`
  - 不在未更新 `docs/howto/rl_role_contracts_and_style_divergence.md` 的前提下，私自改写 `opportunistic` 的角色定位或 4-trader 去同质化口径

## 7）当前晋级分数口径（收益优先，轻放松）

- 我们想做什么（目标）
  - 让 RL 高预算长训的 challenger（挑战者模型）更容易因为“净收益更强”而完成晋级，避免训练量大量投入后却长期卡在过严的综合分门槛。

- 为什么要做（贴近炒股赚钱）
  - 对炒股来说，净收益应当是最重要的主指标；如果系统把回撤/夏普/胜率卡得过死，就容易出现“明明更赚钱，却因为不够漂亮不上岗”的情况，夜里训练量就会被浪费。
  - 但也不能完全只看收益，否则容易把“收益更高但数据口径不可靠”或“回撤/成本明显失控”的模型直接放上正式主链。

- 当前正式策略（最小入侵）
  - 不放松 `quality_gate`（质量门，意思是最基础可用标准）
  - 不放松 `evidence_gate`（证据门，意思是数据口径是否足够可信）
  - 只放松 `promotion score gate`（晋级分数门，意思是 challenger 相对 incumbent 的综合比较）
  - 晋级比较里的 `profitability` 项，自 `2026-04-12` 起优先使用 `profitability_after_fee`（费后收益）；缺失时才回退到 `profitability_mean`
  - 人话：训练本来就在学“扣掉成本后还能不能赚钱”，那晋级比较也应优先按扣费后收益来评，不该继续偏向毛收益

- 当前推荐口径
  - `stable / trend`
    - `profitability`（净收益）权重提升到 `0.45`
    - `risk_adjusted_return`（风险调整收益）权重降到 `0.25`
    - `max_drawdown`（最大回撤）权重降到 `0.15`
    - `win_rate`（胜率）权重保留 `0.10`
    - `turnover_cost`（换手成本）保留 `0.05`
    - `min_improvement_threshold` 降到 `0.006`
    - `max_drawdown_degrade_tolerance` 放宽到 `0.03`
    - `turnover_cost_degrade_tolerance` 放宽到 `0.003`
  - `opportunistic / explorer`
    - `profitability` 权重提升到 `0.55`
    - `risk_adjusted_return` 权重降到 `0.15`
    - `max_drawdown` 权重降到 `0.10`
    - `win_rate` 保留 `0.05`
    - `trade_win_rate`（单笔交易胜率）保留 `0.10`
    - `turnover_cost` 保留 `0.05`
    - `min_improvement_threshold` 降到 `0.004`
    - `max_drawdown_degrade_tolerance` 放宽到 `0.05`
    - `turnover_cost_degrade_tolerance` 放宽到 `0.004`

- 人话解释
  - 稳健型 trader 还是要兼顾稳，但不能因为“没那么漂亮”就把更赚钱的新模型挡住。
  - 激进型 trader 天生波动更大，允许一定程度的回撤恶化，只要净收益明显更强，就应该更容易上岗。

- 当前边界
  - 这套放松只作用于“challenger 是否晋级 incumbent”的比较门，不改变训练本身的 reward、数据、action、env 语义。
  - 已经启动并且已加载旧 schedule 的 child run，可能不会吃到新门槛；但后续未启动 child run 与未来新 run 必须使用这套口径。
  - 当前不建议回到“所有 repeat 都固定同池”的训练方式；那样更容易练熟悉题，不更接近真实炒股赚钱。
