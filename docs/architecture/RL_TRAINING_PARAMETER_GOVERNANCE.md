文件路径：docs/architecture/RL_TRAINING_PARAMETER_GOVERNANCE.md
文件名：RL_TRAINING_PARAMETER_GOVERNANCE.md
文件职责：定义 RL 正式训练参数的治理分级，明确哪些参数必须做硬校验、哪些只做留痕、哪些暂不纳入机制化治理，避免后续 AI 在训练治理上继续脑裂。

# RL 训练参数治理清单

## 1）我们想做什么 / 为什么 / 怎么验收

- 我们想做什么（目标）
  - 给 RL 正式训练参数建立一张统一治理清单，后续任何 observation / env / action / reward 相关变更，都先按清单判断“必须硬拦、只要留痕、还是暂时不动”。

- 为什么要做（贴近炒股赚钱）
  - 如果训练参数变了，但系统既不阻断也不留证据，最容易出现“看起来是同一版模型，实际上训练配方已经变了”的情况。这样会直接误导你对收益、回撤、晋升结果的判断。

- 做完如何判断有没有用（验收）
  - 以后新 AI 接手 RL 训练治理任务时，必须先按本清单分类，不再临时拍脑袋决定要不要加护栏。
  - 正式训练 manifest 能明确回答：这一轮训练的 observation / env / action / reward 主语义到底是什么。

## 2）治理原则

- 正式训练主链固定在：
  - `zservices/training/rl_training_runtime.py`
  - `tools/run_rl_training_from_schedule.py` 只作为周期性正式训练编排外壳

- 任何参数治理改动，优先遵守：
  - 不新增第二训练主链
  - 不为了测试变绿而扭曲生产语义
  - 不把 legacy trader 训练骨架重新接回正式 scheduler / CLI

- 当前推荐策略：
  - 先保护“会改变训练主语义”的参数
  - 再留痕“会影响结果解释”的参数
  - 不把所有小参数都拖进硬阻断

## 3）A 类：必须硬校验（Fail-Fast）

- 定义
  - 一旦这类参数与真实训练输入不一致，就可能导致模型“学了另一套东西”，必须直接阻断 run。

- 当前范围
  - `observation_schema_version`
  - `feature_set_id`
  - `observation_contract.feature_count`
  - `env_family`
  - `seat_symbol_count`
  - `action_space_family`
  - `action_space_version`
  - `action_space_projection_mode`
  - `seat_target_position_buckets`
  - `seat_target_bucket_count_effective`

- 当前已落地
  - `observation_contract.feature_count` vs
    - `env1.observation_space.shape`
    - `env2.observation_space.shape`
    - `env_eval.observation_space.shape`
    - `learning_fields_shadow` 的 observation shape
  - mismatch 时：
    - run 直接 failed
    - manifest 写入 `metadata.observation_runtime_consistency`

## 4）B 类：必须留痕（Facts-Only）

- 定义
  - 这类参数会影响训练结果解释，但未必需要在 runtime 当场阻断。

- 当前范围
  - `reward_mode_effective`
  - `turnover_penalty_coef`
  - `invalid_action_penalty`
  - `risk_pressure_reward_scale`
  - `state_standardization_mode_effective`
  - `vector_env.enabled_effective`
  - `vector_env.backend_effective`
  - `vector_env.num_envs_effective`
  - `vector_env.mode`
  - `vector_env.fallback_reason`
  - `disable_dynamic_risk_scaling`
  - `training_mode`
  - `parent_artifact_id`
  - `incumbent_artifact_id_before_run`

- 当前要求
  - manifest 必须能回答“这一轮实际按什么奖励 / 惩罚 / 风控冻结方式训练”
  - manifest 还必须能回答“这一轮 learn 阶段是否真的启用了向量环境、开了几份、为何回退”
  - 不允许只在临时 schedule / 显式 metadata 里声明，不在 manifest 里落有效值

## 5）C 类：暂不纳入机制化治理

- 定义
  - 这类参数变化频繁、业务主语义影响较小，当前不值得拉进统一护栏。

- 当前范围
  - 纯预算型参数：
    - `stage1_timesteps`
    - `stage2_timesteps`
    - `eval_episodes`
    - `formal_repeat_runs`
    - `vector_env_num_envs`（只允许显式实验 / 诊断注入，不再放进正式默认 schedule）
  - 纯运行调度参数：
    - `device`
    - `max_parallel_traders`
    - `base_seed`
    - `pass_seed_stride`

- 当前要求
  - 继续在显式实验入口 / report / manifest 中留有效值
  - 但不要求现在为它们建立额外硬阻断框架

## 5.1）晋级分数门参数（当前按 B 类治理）

- 定义
  - 这类参数不改变模型学什么，但会直接影响“训练完的新 challenger 能不能成为正式 incumbent”。

- 当前范围
  - `compare_score_weights`
  - `min_improvement_threshold`
  - `max_drawdown_degrade_tolerance`
  - `turnover_cost_degrade_tolerance`

- 当前治理口径
  - 允许按 trader 风格在 `config/training_schedule.json` 中做差异化配置
  - 必须在 manifest / report / promotion_decision 中保留有效值
  - 优先遵守“收益优先、证据门不放松”的业务原则

- 当前正式默认
  - `stable / trend`：收益优先但仍保留中等稳健约束
  - `opportunistic / explorer`：进一步提高收益权重，并放宽回撤/成本容忍度，避免高波动 trader 因统一门槛而长期不上岗

## 6）执行顺序（后续 AI 必须遵守）

- 第 1 步
  - 先判断改动涉及 A / B / C 哪一类参数

- 第 2 步
  - 若涉及 A 类：
    - 先补 contract/runtime 对齐点
    - 再补 fail-fast 测试

- 第 3 步
  - 若涉及 B 类：
    - 先补 manifest 有效值留痕
    - 再补 facts-only 读板 / 报告测试

- 第 4 步
  - 若只涉及 C 类：
    - 不要借机扩张训练治理框架

## 7）当前不建议做的事

- 不建议现在新建统一“全参数审计中心”
- 不建议把所有训练参数都升级成 fail-fast
- 不建议为了治理参数，再造 training adapter / forwarding shell

## 8）当前最小推荐路线

- 已完成
  - observation 维度一致性硬护栏

- 下一步若继续补
  - 优先顺序：
    1. `action_space_identity` 运行时对账
    2. `env_family / seat_symbol_count / target_buckets` 对账
    3. `reward_mode_effective` 强化留痕校验

- 停止条件
  - 只要正式训练 manifest 已能稳定回答“模型到底吃了什么 observation、处在什么 env、输出什么 action 空间、按什么 reward 学”，就先停止扩张，不继续做复杂框架。
