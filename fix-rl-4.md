文件路径：fix-rl-4.md
文件名：fix-rl-4.md
文件职责：记录 RL 优化主线的长期统一方案，明确业务目标、当前现状、关键边界、阶段计划、工作项状态与正式验收口径，避免后续优化再次脑裂或脱离当前实现。
创建日期：2026-03-17
状态：🟨 主线已收口；Phase 0 / P1-P5 已完成，P3-4 保持冻结，P6 为后续候选登记

约束（最高优先级：`DESIGN.md`）：
- 本文档只定义“如何让 trader RL 更持续变强、更贴近赚钱”的优化主线，不恢复 AutoGen 交易指挥，不新增第二个交易大脑。
- 本文档必须建立在 `fix-rl-3.md` 已完成的连续动作 + 自举续训 + incumbent/challenger 正式闭环之上，不回头把已收口能力再拆散。
- 本文档优先解决“训练安排 / trader 分治 / 低风险算法调优 / reward 候选验证 / 正式验收闭环”，不把高风险多变量实验一次性混入主线。
- 正式赚钱验收固定只认：`formal training -> plan export -> offline_eval -> promotion_evidence / phase25`。
- reward 优化必须遵守当前正式护栏：禁止把简单交易规则伪装成 RL 学习结果；`formal` 模式下禁止运行时强 shaping 混入执行答案。

---

## 0）结论小结（先给可决策版本）

- 我们想做什么（目标）：把当前 RL 主线从“已经能持续续训”推进到“能更稳定地产生更值钱的 challenger，并通过正式赚钱证据决定是否晋升”。
- 为什么要做（贴近炒股赚钱）：`fix-rl-3` 解决了“经验不再每周清零”，但还没解决“哪些训练安排、哪些 trader、哪些优化刀法更容易真的赚到钱”。如果现在直接乱改 reward 或乱上新算法，很容易花很多训练时间，却不知道哪一刀真正改善了收益、回撤和成本。
- 做完如何判断有没有用（验收）：正式读板里要能稳定回答 3 件事——这轮优化改了什么、扣费后收益/回撤/胜率有没有更好、如果没更好为什么不晋升。若 `offline_eval`、`promotion_evidence`、`phase25` 说不清，就视为还不能进入默认主链。

---

## 1）Step 1：需求理解（把业务问题说清）

- 业务目标
  - 提升 4 个 trader 在连续动作主链上的真实赚钱能力，而不是继续堆“看起来更聪明”的局部功能。
  - 让优化动作具备明确顺序：先锁定主链和验收口径，再做低风险高价值的优化，再决定是否值得动 reward 或引入新算法。
  - 让后续任何接手人都知道：什么属于当前主线，什么只是备选研究，避免今天做 PPO、明天又无证据切 SAC，最后谁也说不清为什么更赚钱或更亏钱。

- 直接收益（贴近炒股赚钱）
  - 同样的训练时间，更聚焦在“可能真正提高收益质量”的地方，而不是把算力耗在重复试错和无对照的改动上。
  - 能优先优化当前最有提升空间的 trader，而不是 4 个 trader 一起平均发力，结果每个都改得不痛不痒。
  - 能把“训练看起来有进步”和“正式扣费后更赚钱”区分开，避免纸面提升但实盘价值不高。

- 影响模块
  - 训练主路：`zservices/training/rl_training_runtime.py`
  - 训练调度：`config/training_schedule.json`、`tools/run_rl_training_from_schedule.py`
  - 正式赚钱验收链：`tools/run_trader_plan_export_once.py`、`tools/run_weekend_offline_eval_once.py`
  - 证据读板：`runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/promotion_evidence_last.json`、`phase25_verify_summary`
  - 契约与 howto：`docs/architecture/PROJECT_CONTRACTS.md`、`README.md`、后续 howto
  - 测试：训练 runtime、artifact 契约、正式读板与脚本测试

- 输入输出
  - 输入：当前 `incumbent`、正式训练 schedule、训练窗口、candidate pool、离线评估窗口、正式读板 SSOT
  - 输出：新 challenger、优化假设留痕、正式 compare 结论、是否 promote、为什么 promote / keep incumbent

- 与系统长期演化关系
  - `fix-rl-3` 是“持续进化地基”。
  - `fix-rl-4` 是“让地基开始为赚钱服务”的优化主线。
  - 当前不做这一步，后面即使补更多 observation、更多 reward、更多算法，也仍可能只是更复杂，而不是更赚钱。

---

## 2）当前现状（代码事实，防止脑裂）

- 已经完成的地基
  - `fix-rl-3` 已完成：连续动作默认主链、`self_bootstrap_continue`、`shadow_reset_candidate`、incumbent registry、curriculum window、训练预算分治都已落地。
  - 当前 4 个 trader 默认训练入口都已经是 `continuous_target_position`。
  - 当前正式交易大脑只有 `trader RL`，AutoGen 已退出交易主链。

- 当前正式训练/验收事实
  - 正式训练入口：`tools/run_rl_training_from_schedule.py`
  - 正式计划导出：`tools/run_trader_plan_export_once.py`
  - 正式离线赚钱验收：`tools/run_weekend_offline_eval_once.py`
  - 正式赚钱读板只认：`offline_eval -> promotion_evidence -> phase25`

- 当前训练配置事实
  - `config/training_schedule.json` 中 4 个 trader 默认仍是 `stage1_timesteps=50000`、`stage2_timesteps=20000`，再叠加各自 `continue_* / shadow_reset_* / curriculum` 参数。
  - `stable / explorer` 当前 continuation 与 shadow reset 预算更积极，`trend / opportunistic` 更保守。
  - 当前 `eval_episodes=6`，说明训练完成后的正式比较样本还偏紧，后续优化必须优先考虑“怎么更稳看出真假提升”。

- 当前 reward 边界事实
  - 当前正式护栏已写死：`formal` 模式下 `risk_pressure_reward_scale` 强制为 `0.0`。
  - 人话：正式训练不允许把“风险压力下该怎么买卖”这类外部提示，偷偷当成额外奖励去牵着 RL 走，避免最后变成规则在交易。

- 当前算法边界事实
  - 当前正式主线仍是 PPO 连续动作。
  - `SAC` 只在 `docs/howto/rl_d2_2_sac_readiness_checklist.md` 里做候选登记，还不是当前默认主线。

- 当前上下文缺口
  - 当前项目里未发现用户此前提到的 `123.md` 文件；本方案只基于当前仓库中真实存在的 README / docs / config / tests / runtime 相关代码事实起草。
  - 人话：这份方案不是引用一份现在仓库里找不到的建议文，而是直接站在项目当前真实实现上写，避免抄一份已经失效的旧设想。

---

## 3）Step 2：方案对比（先比较，再确定主线）

### 方案 A：低风险主线优化（推荐）

- 方案定义
  - 先冻结当前交易主链和赚钱验收口径；
  - 先做训练安排优化、trader 分治、PPO 小步调优；
  - reward 只做“候选实验 + 正式回归 + 小步晋升”，不和算法变动一起混跑；
  - `SAC` 只登记为后续候选，不抢当前主线。

- 为什么推荐
  - 最省心：不推翻当前已完成的 `fix-rl-3` 地基。
  - 最贴近赚钱：先回答“现在同样是 PPO 连续动作，还能不能通过更好的训练节奏和 trader 分治赚更多”。
  - 最容易验收：每一刀都能回到同一条正式 `offline_eval` 主链比胜负。

- 缺点
  - 提升速度可能不如“直接大改 reward / 上新算法”那么刺激。
  - 需要更严格的实验纪律，否则容易因为改动太小而产生“感觉没变化”的误读。

### 方案 B：激进优化主线（备选）

- 方案定义
  - 尽快引入 reward 大改、`SAC`、更多训练输入或更多训练模式并行试。

- 可能收益
  - 如果碰巧方向对，单次提升可能更大。

- 主要问题
  - 变量太多，最后看不清是哪一刀提升了赚钱能力。
  - 很容易把“训练指标更好”误读成“正式扣费后更赚钱”。
  - 对当前项目最核心的业务问题帮助不稳定：你会得到很多结果文件，但不一定得到可长期复用的优化方法。

### 当前结论

- 推荐方案：`方案 A`
- 备选方案：`方案 B`
- 当前停止条件
  - 如果某项优化无法清楚回答“改了什么、为什么更贴近赚钱、正式如何验收”，就不进入当前主线。

---

## 4）Step 3：关键确认点（按当前已确认口径写死）

- 已确认边界
  - 正式交易大脑只有 trader RL。
  - 不恢复 AutoGen 交易建议，不新增第二个交易指挥层。
  - 连续动作已经是默认主链，不再回头把桶位实验当正式默认路径。
  - 分批买卖、目标仓位、组合动作，长期都应由 RL 自己学出来；外层护栏只做保护，不替 RL 直接做交易决定。
  - reward 优化必须遵守“不能把简单规则硬塞进 RL”的边界。

- 本文据此固定的主线
  - 当前先优化 PPO 连续动作主线，不把 `SAC` 提前拉进正式默认。
  - 当前先优化 trader 自身持续进化和赚钱证据，不再引入外部老师策略。
  - 当前优先做能被正式主链验证的优化，不做只在临时报表里看起来漂亮的优化。

---

## 5）Step 4：反脑裂调研（先检索，再落方案）

- 检索关键词（不超过 10 个）
  - `reward`
  - `offline_eval`
  - `stable`
  - `explorer`
  - `SAC`
  - `curriculum`
  - `incumbent`
  - `self_bootstrap`
  - `shadow_reset`
  - `training_schedule`

- 关键命中摘要（不超过 10 条）
  - `fix-rl-3.md` 已明确：`fix-rl-3` 解决持续进化地基，不等于赚钱能力已经完成。
  - `config/training_schedule.json` 已按 trader 分治，但仍是统一的基础训练步数与较短评估样本。
  - `README.md` 已写死：正式训练入口是 `tools/run_rl_training_from_schedule.py`，正式赚钱验收必须回到 `offline_eval + promotion_evidence / phase25`。
  - `tests/zservices/training/test_rl_training_runtime.py` 已覆盖：formal 下 reward shaping guardrail 强制生效。
  - `docs/howto/rl_d2_action_tuning_stable_explorer.md` 已给出方向：先冻结 reward，先看算法/学法侧还有没有空间。
  - `docs/howto/rl_d2_2_sac_readiness_checklist.md` 已确认：`SAC` 不是当前主线，只是后续候选。
  - `README.md` 已有 reward regression 入口与稳定指针：`runtime_data/tmp/rl_reward_regression_last.json`。
  - `docs/architecture/PROJECT_CONTRACTS.md` 已写明：默认训练主路是连续动作，`bucketed_target_position` 仅保留为历史对照和兼容用途。
  - 当前仓库未找到 `123.md`；因此本方案不引用一份当前仓库中不可验证的文件。

- 方案类型结论
  - 类型：`扩展 + 收口`
  - 不是：推翻 `fix-rl-3`
  - 不是：恢复旧 warm-start / AutoGen
  - 不是：今天就开新算法主链

---

## 6）Step 5：契约优先（先定最小统一语义）

### 6.1 正式优化语义

- `optimization_lane`
  - 允许值建议：
    - `baseline`
    - `algo_tune`
    - `reward_candidate`
    - `sac_candidate`
  - 人话：这轮优化属于哪一类，避免以后看到结果却不知道它到底改了算法、改了奖励，还是只是普通基线续训。

- `optimization_pack_id`
  - 作用：标记一组正式对照实验属于同一个优化包。
  - 人话：把“同一次想法”打上同一个标签，后续查结果时能知道哪些 run 是一组人。

- `compare_baseline_run_id`
  - 作用：明确当前 challenger 是跟哪个 baseline 对照出来的。
  - 人话：不允许模糊比较，必须说清“你是赢了谁”。

### 6.2 兼容性边界

- 继续复用 `fix-rl-3` 已落地的 `model_compatibility_signature`
  - 若未来 observation 输入、动作输出、关键 env 参数变化，只有签名兼容才允许续训。
  - 不兼容时必须显式降级为 `scratch` 或 `shadow_reset_candidate`，禁止把旧模型硬续上去。
  - 人话：以后维度变了，不会因为“想省时间”就把旧脑子硬塞到新身体里，避免训练表面能跑、实际学坏。

- trader 边界继续写死
  - warm-start / 续训 / 对照 都只能在同 trader 内部发生。
  - 禁止把 `stable` 的模型拿给 `explorer` 当默认起点，反之亦然。

### 6.3 正式验收契约（不另起第二套）

- 必须继续只认：
  - `runtime_data/trading_plan_offline_eval_last.json`
  - `runtime_data/promotion_evidence_last.json`
  - `phase25_verify_summary`

- 最小验收字段
  - 收益：`total_return`
  - 风险：`max_drawdown`
  - 稳定性：`win_rate`、`profit_factor`
  - 成本：`execution_diagnostics.cost.turnover`
  - 晋升结论：`promote / keep_incumbent` 及其原因

- 当前明确不新增
  - 不再新增第二套“只给优化看”的赚钱结论文件。
  - 如果需要额外诊断，只能作为 facts-only 附加信息，不能替代正式主链结论。

---

## 7）Step 6：集成设计（当前结构 → 目标结构 → 迁移动线）

- 当前结构
  - 训练：`config/training_schedule.json` + `tools/run_rl_training_from_schedule.py`
  - 运行时：`zservices/training/rl_training_runtime.py`
  - 验收：`run_trader_plan_export_once.py` + `run_weekend_offline_eval_once.py`
  - 读板：`offline_eval / promotion_evidence / phase25`

- 目标结构
  - 不新增第二训练系统；
  - 在现有训练与验收主链里，增加“优化包管理、分 trader 优化、reward 候选实验、正式 compare 留痕”；
  - 保持 default consumer 仍只读正式赚钱主链，不让测试脚本反向污染生产语义。

- 迁移动线（推荐顺序）
  - 第 1 步：先写清 `fix-rl-4.md` 与后续 howto，锁定主线与边界。
  - 第 2 步：先做 P1/P2，补基线诊断和训练安排优化。
  - 第 3 步：再做 P3，针对弱 trader 做 PPO 小步调优。
  - 第 4 步：在前面都留痕稳定后，再做 P4 的 reward 候选实验。
  - 第 5 步：最后把正式对照、晋升、文档、测试整体收口到 P5。

- 预计会修改的文件类型
  - 文档：`fix-rl-4.md`、`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、相关 howto
  - 配置：`config/training_schedule.json` 或新的专项 schedule 配置
  - 运行时：`zservices/training/rl_training_runtime.py`
  - 脚本：`tools/run_rl_training_from_schedule.py`、必要的读板/汇总脚本
  - 测试：`tests/zservices/training/*`、脚本/契约相关测试

- 清理约束
  - 若某个实验入口完成使命且不再服务正式主线，必须同步删除文档引用、脚本入口和测试兜底，避免后续测试把旧实现又带回来。
  - 人话：不是“先加再说”，而是每一刀都要考虑以后能不能长期干净地用下去。

---

## 8）Step 7：验证与提交（正式口径）

- 单元/契约测试
  - `docker compose exec -T app sh -lc "pytest -o addopts='' -p no:pytest_cov tests/zservices/training/test_rl_training_runtime.py -q"`
  - `docker compose exec -T app sh -lc "pytest -o addopts='' -p no:pytest_cov tests/zinfra/persistence/test_model_artifact_utils.py -q"`

- 正式训练入口验证
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --as-of-date <DATE> --mode smoke"`
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --as-of-date <DATE> --mode formal"`

- 正式赚钱验收链
  - `docker compose exec -T app sh -lc "python tools/run_trader_plan_export_once.py --as-of-date <DATE> --plan-mode force_regenerate"`
  - `docker compose exec -T app sh -lc "python tools/run_weekend_offline_eval_once.py"`

- reward 回归验收
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --mode regression --as-of-date <DATE>"`

- 验收通过标准
  - 能清楚看出本轮属于哪种 `optimization_lane`
  - `offline_eval` 能回答收益/回撤/成本是否更值钱
  - `promotion_evidence / phase25` 能回答是否值得晋升，以及为什么
  - 测试没有因为旧实验入口或旧文档引用造成生产回归

---

## 9）阶段计划与工作项状态（主文档，后续按此推进）

### Phase 0：主线锁定与地基确认

- 状态：`🟩 已完成`
- 目标
  - 明确当前优化建立在 `fix-rl-3` 已完成地基之上，不回头重做旧问题。
- 工作项
  - [x] 0-1：确认连续动作已是默认训练主链
  - [x] 0-2：确认 `self_bootstrap_continue / shadow_reset_candidate / incumbent registry` 已正式生效
  - [x] 0-3：确认 AutoGen 不再回交易主链
  - [x] 0-4：确认正式赚钱验收主链固定为 `offline_eval + promotion_evidence / phase25`

### Phase P1：基线诊断与优化包留痕

- 状态：`🟩 已完成`
- 目标
  - 先把“这轮到底改了什么、和谁比、为什么赢/没赢”写成稳定留痕，避免后续优化结果说不清。
- 工作项
  - [x] P1-1：把 `optimization_lane / optimization_pack_id / compare_baseline_run_id` 纳入正式 metadata/manifest 留痕
  - [x] P1-2：补最小优化读板，回答“本轮改动类型 + compare 对象 + promote/keep 原因”
  - [x] P1-3：补 howto，明确优化实验如何走正式链，不另起第二套报告
  - [x] P1-4：补测试，防止 metadata 或读板字段被未来改坏
- 验收
  - 任意一轮优化 run，都能用正式产物回答“改了什么、跟谁比、为什么没晋升”

### Phase P2：训练安排优化（先动学法，不先动 reward）

- 状态：`🟩 已完成（最小正式版本）`
- 目标
  - 优先通过训练节奏、窗口、重复轮数、预算分配提升赚钱能力，而不是一上来改奖励目标。
- 工作项
  - [x] P2-1：把 `formal_repeat_runs / smoke_repeat_runs / repeat_seed_stride` 接进 `config/training_schedule.json`
  - [x] P2-2：让 `tools/run_rl_training_from_schedule.py` 按同一配置执行多轮训练，并保留 `result` 兼容 + 新增 `repeat_results / repeat_summary`
  - [x] P2-3：让 `scheduler_training_mixin_rl_training.py` 与 runner 共享同一 repeat 语义，避免正式调度脑裂
  - [x] P2-4：更新 batch 读板，直接回答“本批重复几轮、过了几轮 quality/evidence、晋升了几轮”
  - [x] P2-5：同步补测试，覆盖 repeat plan / batch runner / scheduler 三条最小正式契约
- 验收
  - 能在正式 batch 里直接看到重复轮执行证据：`repeats / q_ok / e_ok / promo`
  - `stable / trend / opportunistic / explorer` 4 个 trader 已统一到 `formal_repeat_runs=2`，正式主链和手工 runner 口径一致
  - scheduler 任务 metadata 能稳定写出 `rl_training_repeats / rl_training_repeat_summary`，说明夜间正式训练也真正吃到这套安排

### Phase P3：trader 分治 + PPO 小步调优

- 状态：`🟨 进行中（已明确降级为“人工研究项”，非自动主链能力）`
- 目标
  - 在不改 reward 主语义的前提下，先验证 PPO 连续动作主线还有多少可挖空间。
  - 明确边界：本阶段只是“人工研究/诊断动作”，不是系统自动调优能力，不进入正式默认夜间训练主链。
- 当前定位（防止后续误读）
  - 当前 `stable / explorer` 的 `PPO 小步调优` 由人手工配置、手工触发、手工解释结果。
  - 当前系统不会自动决定“该不该调 PPO、怎么调 PPO、何时把 tune 升成默认”。
  - 人话：这一步的作用，是帮助研发判断“当前 PPO 学法侧还有没有便宜可挖的小空间”，不是让系统自己长期自动找最优参数。
- 业务价值判断
  - 必要性：`中低`
  - 业务价值：`中低`
  - 原因：它只能回答“这一小刀超参值不值”，不能替代 RL 持续进化、训练安排、reward 主目标这些更核心的赚钱问题。
- 触发规则（当前写死）
  - 仅在“明确要验证某一刀 PPO 小调是否值得保留”为目标时，才允许人工触发。
  - 默认不自动触发；冻结/跳过本阶段，不影响连续动作主链、正式默认训练、后续 reward / 自举续训主线。
- 工作项
  - [x] P3-1：优先选择当前最值得投资源的 trader（已定：先 `stable / explorer`，并把首批正式调优重复轮固定为 `2`）
  - [x] P3-2：限定小范围超参候选，如 `ent_coef / n_steps / learning_rate`，禁止同轮再改 reward（已把 `algo_overrides` 收口成正式运行时白名单，并对拒绝项留痕）
  - [x] P3-3：对每组 PPO 调优保留同一 candidate pool 或同一 compare 基线，减少“股票池变化”干扰
    - 已落地：
      - `tools/run_rl_training_from_schedule.py` 新增显式 `--compare-baseline-run-id`
      - 调优组 metadata / manifest 正式补齐 `selection_reuse_run_id / selection_reuse_required / selection_reuse_summary_line`
      - pair-run 脚本会把 tune 的 `control_run_id` 同时写进 `reuse selection + compare baseline`
      - 收口报告与 batch 读板会直接显示“是否同池同基线”
  - [ ] P3-4：跑正式 `formal -> plan export -> offline_eval` 对照，决定是否晋升默认 schedule
    - 当前处理：`已冻结，非主链硬门槛`
    - 恢复条件：只有当我们明确要回答“这刀 PPO 小调是否值得升成默认训练配置”时，才重新夜跑
  - [x] P3-5：把无价值的临时实验入口及时删除或归档，避免残留技术债
    - 当前收口结论（2026-03-18）：
      - **明确保留（人工研究入口）**
        - `config/training_schedule_d2_action_tuning_stable_explorer.json`
        - `docs/howto/rl_d2_action_tuning_stable_explorer.md`
        - `docs/howto/rl_d2_action_closure_template.md`
        - `tools/dev/run_d2_action_tuning_stable_explorer_pair.sh`
        - `tools/write_d2_action_pair_closure_report.py`
      - **已删除（历史包袱已清理）**
      - `config/training_schedule_d2_action_probe_stable.json`
      - `docs/howto/rl_d2_action_probe_stable.md`
        - 历史临时脚本 `tools/dev/run_d2_action_overnight_20260316.sh` 已不在当前仓库中；不得将其视为正式恢复入口或当前必需资产
      - 删除标准（非时间标准，避免“没人执行”）
        - 不在 `README.md / docs/architecture/PROJECT_CONTRACTS.md / 当前 howto` 里作为正式或推荐入口被引用
        - 不被 `scheduler`、默认 `training_schedule.json`、正式验证主链直接调用
      - 仅服务已冻结或已结束的历史实验，且已有保留中的等价/更干净入口可替代
      - 对应测试若仍引用，必须先去引用或改成正式保留入口，防止测试把旧实验实现带回主链
    - 当前执行策略
      - 本轮已完成“口径收口 + 文件删除 + 文档留痕”
      - 后续若继续追求更干净仓库，可再评估是否删除 `stable/explorer pair-run` 这套人工研究入口
- 验收
  - 至少有一组 trader 的 PPO 调优结果，能在正式 `offline_eval` 中表现出更好的收益质量或更低的成本/回撤
  - 首批执行口径补充：`stable / explorer` 的 control / tune 都先固定 `formal_repeat_runs=2`；若 `2` 轮里都看不出稳定改善，先否定当前调优刀法，不继续盲目加长训练
  - 若长期冻结：必须保持当前默认仍是 `baseline`，不得把未正式验证的 `tune` 当作正式默认配置

### Phase P4：reward 候选优化（谨慎、可回滚）

- 状态：`🟨 进行中（P4-1 已完成）`
- 目标
  - 只做“更贴近赚钱目标、但不直接替 RL 下交易答案”的 reward 候选实验。
- 工作项
  - [x] P4-1：定义 reward 候选白名单，只允许经济目标类项进入候选，不允许简单规则类 shaping 混入
    - 正式长期落点已补到 `docs/architecture/PROJECT_CONTRACTS.md`，避免只留在实施文档里后续被遗忘或归档后失效。
    - 当前允许优先进入候选白名单的方向只保留 3 类：
      - 多周期收益项：解决“短亏长赚”在单步奖励里被过早打压的问题。
      - 防大亏轻量代理项：只惩罚明显超出正常波动的严重水下状态，不直接把整段 `max_drawdown` 本体塞进 step reward。
      - 真实成本代理项：继续围绕换手/无效动作/执行摩擦做轻量补强，不扩成一套第二交易规则。
    - 当前明确排除的方向：
      - 固定买卖节奏奖励、固定持仓天数奖励、目标仓位桶奖励、分批买卖奖励。
      - 市场阶段奖励、选股提示奖励、显式仓位建议奖励。
      - 直接把 `win_rate / sharpe / max_drawdown` 整体统计值硬塞进单步奖励。
    - 核心边界：reward 只能回答“这一步长期看更接近赚钱还是更接近大亏/高成本”，不能回答“现在该买哪只、买多少、何时减仓”。
  - [x] P4-2：每次 reward 改动都必须先跑 `regression`，再跑正式 `formal`
    - 已在 `tools/run_rl_training_from_schedule.py` 加最小正式护栏：若选中的 schedule 条目带 `optimization_lane=reward_candidate`，真实执行时只能用 `--mode regression`，禁止直接 `smoke/formal` 实跑。
    - `dry-run` 仍允许放行，因为它只做计划预览，不会真的启动训练。
  - [x] P4-3：reward 候选实验必须单独标记 `optimization_lane=reward_candidate`
    - 当前运行时 / manifest 已支持该身份证；本轮补了测试护栏，锁住“reward_candidate 不是普通 baseline/调参实验”的正式纪律。
  - [x] P4-4：只有当 PPO 学法优化已见顶或收益有限时，才允许 reward 候选进入高优先级
    - 已收口成最小触发条件：不是“有人觉得该试 reward 了”就开跑，而是必须同时满足下面 4 条里的前 3 条，且第 4 条至少命中 1 条。
    - 前置稳定条件（必须同时满足）
      - 条件 1：当前正式默认主链已经稳定在 `baseline + continuous_target_position + formal_repeat_runs=2`，且没有准备立即切新的默认动作空间或新算法主链。
      - 条件 2：当前 `algo_tune` 已冻结或已明确“不属于当前更高优先级主线”；不能一边还在追 PPO 小调，一边又把 reward 也抬成高优先级。
      - 条件 3：reward 候选入口已具备正式纪律：白名单明确、`optimization_lane=reward_candidate` 已留痕、真实执行必须先走 `regression`。
    - 业务触发条件（命中任意 1 条即可）
      - 条件 A：正式 `offline_eval` 长期显示“收益上不去”，但动作空间、训练重复轮和持续进化地基都已稳定，继续只调学法的新增价值变弱。
      - 条件 B：正式证据持续显示“短亏长赚型行为可能被过早打压”，人话：模型有交易意图，但容易因为短期波动过早放弃可能更值钱的持有。
      - 条件 C：正式证据持续显示“大亏控制仍不理想”，但又不是执行层/成本口径/数据缺口导致，说明可以考虑引入“防大亏轻量代理项”。
    - 当前项目判断（2026-03-18）
      - 当前只完成了“允许进入高优先级前的前置纪律收口”，还没有形成必须立刻把 reward 抬到项目第一优先级的正式证据。
      - 人话：现在 reward 已经具备“可以试”的治理条件，但还没有强到“必须马上先做它、压过其他优化”的程度。
  - [x] P4-5：把“哪些 reward 候选已证伪/已放弃”写回文档，避免后续重复踩坑
    - 已建立最小“已放弃 / 不再优先”登记表；后续若有新的 reward 候选被正式证伪，继续直接补在本表，不另起新口径。
- 验收
  - reward 改动后，正式结果若更差，系统能明确回答“差在哪”；若更好，也能明确证明“不是规则在代替 RL 交易”

#### P4-5：reward 候选已放弃 / 不再优先清单（当前版）

- 作用
  - 防止后续忘记“哪些想法看起来合理，但其实会把 RL 训练带偏”，重复浪费训练时间。
- 使用规则
  - 这里先记录两类：
    - `已放弃（设计边界）`：当前长期方案下不再进入 reward 候选。
    - `当前不优先`：不是永远禁止，但在现阶段不值得先做。
  - 以后若出现新的 reward 实验失败结论，也继续直接补在这里，写清“为什么放弃 + 何时可以重开”。

- 已放弃（设计边界，当前不再进入 reward 候选）
  - `固定买卖节奏奖励`
    - 放弃原因：等于直接告诉 RL “什么时候该买卖”，容易把规则伪装成学习结果。
    - 重开条件：无；除非未来整体设计明确接受“外部交易规则指导型 RL”，否则不再考虑。
  - `固定持有天数奖励`
    - 放弃原因：会把“持有多久”硬编码成偏好，容易压制真实市场驱动的止盈/止损节奏。
    - 重开条件：无；不符合当前“让 RL 自己学持有周期”的方向。
  - `目标仓位桶奖励 / 分批买卖奖励`
    - 放弃原因：这本质是在奖励某种预设仓位路径，不是在奖励赚钱结果。
    - 重开条件：无；与连续动作主线相冲突。
  - `市场阶段奖励`
    - 放弃原因：市场阶段应该给 RL 看见，不应该直接替 RL 判断“顺风该加仓、逆风该减仓”。
    - 重开条件：无；正式归 observation，不归 reward。
  - `选股提示奖励 / 显式仓位建议奖励`
    - 放弃原因：会把外部意见直接塞进训练目标，破坏“trader RL 是唯一大脑”的边界。
    - 重开条件：无；与当前项目设计冲突。

- 当前不优先（不是永远禁止，但现阶段不先做）
  - `直接把 win_rate 写进 step reward`
    - 当前不优先原因：高胜率不等于高收益，容易把模型带向“小赚多次、偶尔大亏一次”的假稳定。
    - 何时可重开：只有在正式证据持续显示“收益不差但出手结构极不稳定”，才考虑作为辅助候选再评估。
  - `直接把 sharpe / risk_adjusted_return 写进 step reward`
    - 当前不优先原因：它更适合作为训练后评估指标，直接进 step reward 噪声较大、解释成本高。
    - 何时可重开：只有在多周期收益项和防大亏轻量代理项都跑完后，且 PPO 学法侧已基本见顶。
  - `直接把 max_drawdown 整体统计值写进 step reward`
    - 当前不优先原因：它是整段结果，不适合粗暴塞进单步反馈；更容易把模型打成“不敢交易”。
    - 何时可重开：原则上不直接重开；若要处理，优先走“防大亏轻量代理项”，而不是整体 `max_drawdown` 本体。

#### P4-4：reward 候选升优先级触发条件（当前版）

- 作用
  - 回答“什么时候才值得把 reward 提到项目更高优先级”，避免因为主观感觉而频繁切主线。
- 最小判断规则
  - 先看前置稳定条件是否都满足，再看业务触发条件是否至少命中 1 条。
- 前置稳定条件（必须全部满足）
  - `baseline` 连续动作正式主链已稳定，且近期不准备再切默认动作空间或默认算法主线。
  - `algo_tune` 已冻结、已证伪或至少已明确不是当前更高优先级主线。
  - `reward_candidate` 的正式纪律已接好：白名单明确、身份证明确、真实执行必须先走 `regression`。
- 业务触发条件（命中任意 1 条即可）
  - `学法新增价值变弱`
    - 人话：继续只调 PPO 学法，正式结果改善已经很小，投入训练时间的性价比明显下降。
  - `短亏长赚信号被过早压制`
    - 人话：正式证据提示模型可能过度怕短期回撤，导致一些更长持有后会赚钱的行为学不出来。
  - `大亏控制仍明显不足`
    - 人话：问题已经不是手续费、执行约束或数据缺口，而是模型本身仍容易吃到几次大亏。
- 当前默认结论（2026-03-18）
  - 当前 reward 候选是“已具备治理条件，可在合适时机进入高优先级”，不是“现在必须压过其他优化立刻开跑”。

### Phase P5：正式验证、晋升与文档收口

- 状态：`🟩 已完成`
- 目标
  - 把优化结果真正纳入正式长期流程，而不是停留在一次性实验。
- 工作项
  - [x] P5-1：确定每个 trader 的当前默认优化状态与推荐 next step
    - 当前状态总表（2026-03-18）
      - `stable`
        - 正式默认：`config/training_schedule.json`
        - 当前默认动作：`continuous_target_position`
        - 当前默认优化状态：`baseline`（周更正式训练，`formal_repeat_runs=2`）
        - 持续进化状态：`self_bootstrap_continue + shadow_reset_candidate` 已启用
        - 当前候选：`stable_d2_cont_tune_v1`（人工研究入口，`algo_tune`，已冻结，不是默认）
        - 当前冻结/历史项：旧 `stable probe` 已删除；桶位实验只作历史对照/回退
        - 推荐 next step：保持默认 `baseline`；不再优先做 PPO 小调，后续如要继续优化，优先进入 `P4 reward` 白名单或更高价值正式训练优化
      - `trend`
        - 正式默认：`config/training_schedule.json`
        - 当前默认动作：`continuous_target_position`
        - 当前默认优化状态：`baseline`（周更正式训练，`formal_repeat_runs=2`）
        - 持续进化状态：`self_bootstrap_continue + shadow_reset_candidate` 已启用
        - 当前候选：无 active `algo_tune`
        - 当前冻结/历史项：桶位实验仅保留作历史对照/回退，不进入当前主线
        - 推荐 next step：继续按默认主链训练，不额外开 PPO 小调；等待项目级 `P4 reward` 白名单或更关键训练安排优化
      - `opportunistic`
        - 正式默认：`config/training_schedule.json`
        - 当前默认动作：`continuous_target_position`
        - 当前默认优化状态：`baseline`（周更正式训练，`formal_repeat_runs=2`）
        - 持续进化状态：`self_bootstrap_continue + shadow_reset_candidate` 已启用
        - 当前候选：无 active `algo_tune`
        - 当前冻结/历史项：无额外 D2 人工研究入口
        - 推荐 next step：保持默认主链，不额外开新实验；等待项目级 `P4 reward` 或训练安排主线推进
      - `explorer`
        - 正式默认：`config/training_schedule.json`
        - 当前默认动作：`continuous_target_position`
        - 当前默认优化状态：`baseline`（周更正式训练，`formal_repeat_runs=2`）
        - 持续进化状态：`self_bootstrap_continue + shadow_reset_candidate` 已启用
        - 当前候选：`explorer_d2_cont_tune_v1`（人工研究入口，`algo_tune`，已冻结，不是默认）
        - 当前冻结/历史项：无额外历史探针保留；pair-run 入口仅作人工研究
        - 推荐 next step：保持默认 `baseline`；不再优先做 PPO 小调，后续如要继续优化，优先进入 `P4 reward` 白名单或更高价值正式训练优化
    - 项目级统一结论
      - 当前 4 个 trader 的正式默认训练入口已经统一：`continuous_target_position + formal_repeat_runs=2 + self_bootstrap_continue/shadow_reset_candidate`
      - 当前没有任何 `algo_tune` 候选获得正式晋升，因此默认主链统一仍是 `baseline`
      - 当前最推荐的项目级 next step：停止继续打磨人工 PPO 小调与 reward 文档，回到正式训练优化主线；后续只有在 `P4-4` 触发条件成立时，才把 reward 候选重新提到前排。
  - [x] P5-2：把已验证有效的 schedule / 超参 / reward 候选写回正式配置与 howto
    - 当前完成方式：明确写成“无新增晋升项也要显式收口”。
    - 当前正式默认主链已经稳定写回：
      - `config/training_schedule.json`：4 个 trader 默认 `baseline + continuous_target_position + formal_repeat_runs=2`
      - `README.md`：已明确默认主链、reward 候选纪律、reward 放弃清单入口
      - `docs/architecture/PROJECT_CONTRACTS.md`：已写死默认训练状态、reward 候选长期边界、`reward_candidate -> regression` 正式纪律
    - 当前没有任何 `algo_tune`、reward 候选或其他研究入口拿到“可晋升默认”的正式赚钱证据，因此本轮没有新的 schedule / 超参需要覆盖默认配置。
  - [x] P5-3：同步补测试，防止旧配置、旧脚本、旧文档引用导致生产回归
    - 已完成：
      - 新增 `tests/test_rl_mainline_boundary_guard.py`
      - 当前只做“轻锁边界”防回归：
        - 已删除历史入口保持删除
        - 活跃文档不得重新引用已删除 probe / 一次性夜跑脚本
        - 默认 `training_schedule.json` 仍保持 4 trader 连续动作主链
        - `stable/explorer` tuning schedule 仍保持 `manual` 人工研究入口
      - 不锁后续仍会变化的 reward 细节、训练收益细节和 trader 参数细节
  - [x] P5-4：清理废弃实验脚本/文档/测试入口，确保后续默认只走正式主链
    - 已完成：
      - 删除历史 `stable probe` 配置与 howto
      - 删除一次性 `D2-action` 夜跑脚本
      - 当前仓库只保留一套 `stable/explorer pair-run` 人工研究入口，且已明确不是正式默认主链
  - [x] P5-5：更新 `README.md` 与 `docs/architecture/PROJECT_CONTRACTS.md`，保证新人只看文档也知道当前正式口径
    - 已完成：
      - `README.md` 已补“当前正式默认主链 vs 人工研究入口”的总说明
      - `docs/architecture/PROJECT_CONTRACTS.md` 已写死“默认训练状态=baseline；候选研究身份不得无证据替换默认配置”
- 验收
  - 新人只看 README + contracts + howto + 本文档，就能按当前正式主线继续推进，不会再走回旧实验路径

### Phase P6：后续候选登记（不抢当前主线）

- 状态：`🟨 已登记，后置`
- 目标
  - 防遗忘，但不打断当前赚钱主线。
- 工作项
  - [ ] P6-1：继续保留 `SAC readiness` 清单，但只有当前主线证据收口后才允许启动
  - [ ] P6-2：若未来 observation / action / env 签名变化，继续复用 `model_compatibility_signature` 做安全扩展
  - [ ] P6-3：如未来要做更复杂的多候选锦标赛，只能建立在 P1-P5 全部稳定之后

---

## 10）推荐实施顺序（最省心版本）

- 第 1 推荐：先做 `P1`，把优化包留痕和读板补齐
  - 原因：不先把“改了什么、和谁比”写清楚，后面训练越多越乱
- 第 2 推荐：接着做 `P2`
  - 原因：训练安排优化通常比大改 reward 更低风险、更容易贴近赚钱
- 第 3 推荐：再做 `P3`
  - 原因：先看 PPO 连续动作本身还有没有空间，避免太早引入新变量
- 第 4 推荐：最后视证据进入 `P4`
  - 原因：reward 是高价值但也高风险的刀，必须在前面证据充足后再下

---

## 11）明确不做什么（防止范围膨胀）

- 不恢复 AutoGen 到交易主链
- 不重新把桶位实验当默认正式动作空间
- 不为了追求“看起来更高级”而直接切 `SAC` 默认主线
- 不把简单规则写成 reward shaping，再宣称这是 RL 学会的策略
- 不另起第二套赚钱报告，绕开 `offline_eval + promotion_evidence / phase25`

---

## 12）文档收口结论

- 当前结论
  - `fix-rl-3` 负责“让 RL 能持续进化”
  - `fix-rl-4` 负责“让持续进化开始更贴近赚钱”
- 当前推荐主线
  - 先做 `P1 -> P2 -> P3`
  - `P4` 谨慎进入
  - `P6` 只登记，不抢当前主线
- 与后续关系
  - 当 `fix-rl-4` 的 P1-P5 收口后，才说明当前 RL 优化主线真正进入“可长期稳定推进”的状态
