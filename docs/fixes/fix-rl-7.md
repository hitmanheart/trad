文件路径：docs/fixes/fix-rl-7.md
文件名：fix-rl-7.md
文件职责：fix-rl-7 的已关闭归档文档，用于保留 RL 训练 env 向量化加速方案、验证结论与不采纳原因，避免后续重复探索。

# fix-rl-7：RL 训练 env 向量化加速修订方案（已关闭归档）

## 状态说明（当前有效）

- 状态
  - 已关闭，不作为当前继续实施的活跃 fix。

- 当前结论
  - 阶段 A / 阶段 B 已完成评估。
  - 当前项目结论是不采纳 `fix-rl-7` 作为正式 RL 提速方案。
  - 原因不是“完全跑不起来”，而是“综合复杂度、工作量与真实收益后，性价比不高”。

- 保留原因
  - 保留这份文档，不是为了继续推进，而是为了让新人和 AI 明确知道：
    - 这条路线已经做过验证；
    - 关键阶段已证明不值得继续作为正式提速主线；
    - 后续不要在同一方向上重复投入。

- 后续使用方式
  - 这份文档只作为历史决策与证据归档。
  - 若未来重新评估 RL 训练加速，必须以新的 fix / 新的验证结论为准，不能默认沿用本文继续实施。

## 0）结论小结

- 我们想做什么（目标）
  - 把 `fix-rl-7` 修订为一条**只服务 RL 训练**的 env 向量化加速路线，先做最小入侵版本验证“能否稳定提速且不改训练语义”，再决定是否做长期重构版本。

- 为什么要做（贴近炒股赚钱）
  - RL 训练更快，不是为了追求工程好看，而是为了更快完成“训练 → 评估 → 复盘 → 再训练”闭环。
  - 如果训练速度提升了，但训练语义偷偷变了，最后会把“模型真的更会赚钱”和“只是训练口径变了”混在一起，后续调参会被误导。

- 做完如何判断有没有用（可执行验收）
  - 必须同时看 3 组指标：
    - 训练墙钟时间（人话：整轮真实耗时）是否明显下降；
    - 样本吞吐（人话：每秒推进多少训练步数）是否明显上升；
    - 训练后正式评估结果，至少不能系统性差于当前单 env 基线。

## 1）Step 1：需求理解

- 业务目标
  - 目标不是“为了向量化而向量化”，而是验证当前 RL 训练主链能否在**不改赚钱语义**的前提下获得更高训练效率。

- 影响模块
  - 主要影响：
    - `zservices/training/rl_training_runtime.py`
    - `config/training_schedule.json`（若后续需要显式开关）
    - RL 训练相关 Docker 验证命令与 howto
  - 当前**不纳入**：
    - `backtest/engine/real_daily_backtest.py`
    - `strategies/ai_traders/unified_training_evaluator.py`
    - 纸面交易 / Trading Plan / 正式生产交易主链

- 输入输出
  - 输入：
    - 本地 SSOT（单一事实源，人话：项目内部认可的正式本地数据口径）训练数据；
    - 当前正式训练 schedule；
    - trader / observation / action space / env family 等现有配置。
  - 输出：
    - 新的向量化训练诊断留痕；
    - 可开关的训练入口能力；
    - Docker 内可重复复核的性能对比报告。

- 与系统长期演化的关系
  - 这次只解决“RL 训练如何更快验证想法”。
  - 不把它包装成“全项目统一仿真加速层”，避免范围膨胀。

## 2）Step 2：方案对比

### 2.1 推荐方案：方案 A（最小入侵，先做）

- 核心定义
  - 只在 `zservices/training/rl_training_runtime.py` 内部新增**可选向量化训练路径**。
  - 默认关闭。
  - 先支持 `diagnostic_only`（人话：先做测速、一致性验证和留痕，不直接替换正式默认训练主链）。

- 适用边界
  - 只服务 RL 训练。
  - 只围绕当前正式 `seat_portfolio_v1` 主链做实验。
  - 不要求一开始就支持全部 env family / 全部研究入口。

- 预期好处
  - 改动面小，回滚简单。
  - 能最快拿到“当前厚 env 到底能不能吃到向量化红利”的真实证据。
  - 即使最后证明收益有限，也不会把整个训练架构推翻。

- 明确缺点
  - 架构不够漂亮，训练 runtime 会继续偏厚。
  - 若后续想做更大范围治理，还需要第二阶段整理 env factory / diagnostics / executor。

### 2.2 备选方案：方案 B（长期最优，后看结果）

- 核心定义
  - 先拆出更清晰的训练运行层：
    - env factory（人话：统一负责造训练环境）
    - rollout executor（人话：统一负责跑训练）
    - timing diagnostics（人话：统一负责测速和留痕）
  - 再把单 env / 向量 env 放到同一契约下切换。

- 预期好处
  - 长期最干净，后续 AI / 新人更容易判断哪里该改、哪里不能动。
  - 以后若继续做 observation 实验、动作空间实验、不同算法对比，结构更稳。

- 明确缺点
  - 一次性工作量明显更大。
  - 当前 env 很厚，先拆层再引入向量化，短期内更容易引发兼容问题。
  - 在没拿到“确实有提速收益”前就做大整理，性价比偏低。

### 2.3 结论

- 当前推荐
  - **先做方案 A**，把它当成“可控验证实验”。

- 当前不推荐
  - 不推荐现在直接做方案 B。
  - 不推荐把回测 / 纸面交易顺手纳入“通用加速”。

## 3）Step 3：关键确认点

- 当前已确认的事项
  - 先落方案文档，再实施。
  - 先实施方案 A，再根据结果决定是否推进方案 B。

- 本文固定的期内边界
  - 本期只做 RL 训练向量化加速评估与实施准备。
  - 本期不把回测 / 纸面交易做成统一向量化能力。
  - 本期不默认开启向量化。
  - 本期不以“必须通用化”为目标。

## 4）Step 4：反脑裂调研

### 4.1 使用的检索关键词

- `fix-rl-7`
- `rl_training_runtime`
- `seat_portfolio_v1`
- `DummyVecEnv`
- `SubprocVecEnv`
- `_detach_env`
- `diagnostic_only`
- `UnifiedTrainingEvaluator`
- `real_daily_backtest`
- `VecNormalize`

### 4.2 关键命中摘要

- `zservices/training/rl_training_runtime.py`
  - 正式 schedule 驱动训练禁止静默退回 legacy env，默认主链已固定为 `seat_portfolio_v1`。

- `zservices/training/rl_training_runtime.py`
  - `_SeatPortfolioEnv` 很厚，内部直接持有 `symbol_to_df`、`_env_cache`、风险与诊断逻辑。

- `zservices/training/rl_training_runtime.py`
  - 当前存在 `_detach_env()`，还会清理 `_vec_normalize_env`，说明历史上已考虑过向量环境兼容，但**当前并未形成正式向量化训练主链**。

- `zservices/training/rl_training_runtime.py`
  - `buy_side_risk_controls.mode` 当前只留 `diagnostic_only`，说明当前工程上已经接受“先诊断、再推广”的治理节奏。

- `docs/architecture/PROJECT_CONTRACTS.md`
  - 正式训练 env family 已写死包含 `seat_portfolio_v1` 与 legacy `single_symbol_episode_v1`，且前者是正式默认训练语义。

- `docs/architecture/PROJECT_CONTRACTS.md`
  - 当前正式默认动作空间已是 `continuous_target_position`，桶位动作主要作为历史对照 / 回退辅助。

- `strategies/ai_traders/unified_training_evaluator.py`
  - 统一评估器是训练域内评估路由，不是 SB3（Stable-Baselines3，人话：当前 RL 训练库）式训练环境。

- `backtest/engine/real_daily_backtest.py`
  - 回测主链是 T+1 open 顺序回放，不是训练 env 的多实例采样模型。

- `docs/howto/rl_core_training_acceleration_norms.md`
  - 当前已落地的加速规范，重点是训练外壳、I/O 和留痕，不是 env 向量化本身。

### 4.3 调研结论

- 这是**扩展**，不是替换。
- 具体说：
  - 复用当前正式 RL 训练主链；
  - 扩展一个可开关的向量化实验路径；
  - 不替换回测 / 评估 / 纸面交易主链。

## 5）Step 5：契约优先（Contract First）

### 5.1 本期建议新增的最小配置契约

- 训练 metadata / schedule 建议新增下列字段：
  - `vector_env_enabled: bool`
    - 人话：是否启用向量环境。
  - `vector_env_backend: str`
    - 建议允许：`dummy` / `subproc`
    - 人话：同进程多环境，还是多进程多环境。
  - `vector_env_num_envs: int`
    - 人话：同时开几个训练环境。
  - `vector_env_mode: str`
    - 建议允许：`disabled` / `diagnostic_only` / `active`
    - 人话：关闭、只做诊断验证、真正参与训练。

### 5.2 本期建议新增的最小留痕契约

- `manifest.metadata.vector_env`
  - 至少包含：
    - `enabled_requested`
    - `enabled_effective`
    - `backend_requested`
    - `backend_effective`
    - `num_envs_requested`
    - `num_envs_effective`
    - `mode`
    - `fallback_reason`
    - `compatibility_status`

- `manifest.metadata.runtime_timing.vector_env`
  - 至少包含：
    - `env_build_sec`
    - `learn_wall_time_sec`
    - `steps_per_sec`
    - `eval_wall_time_sec`
    - `baseline_compare_run_id`（若有）

- `manifest.metadata.vector_env_consistency`
  - 至少包含：
    - `observation_contract_check_passed`
    - `action_space_contract_check_passed`
    - `env_family`
    - `action_space_family`
    - `diagnostic_notes`

### 5.3 调用方与被调用方对齐说明

- 调用方
  - `scheduler_training_mixin_rl_training.py`
  - 高预算 / schedule 相关 RL 训练入口

- 被调用方
  - `zservices/training/rl_training_runtime.py`

- 对齐原则
  - 调用方只传“是否启用、启用几份、什么模式”。
  - 是否真的启用，必须由 runtime 根据当前 env 兼容性做最终裁决并写 manifest。
  - 禁止调用方自己拼出第二套训练语义。

## 6）Step 6：集成设计

### 6.1 方案 A（最小入侵）工作项清单

- A1：补充 fix 文档与实施边界
  - 目标：先把“做什么 / 不做什么 / 怎么验收”写死。
  - 复杂度：低
  - 工作量：小
  - 收益：避免后续范围膨胀

- A2：在 runtime 增加向量化配置解析与护栏
  - 目标：允许训练请求表达向量化意图，但默认仍关闭。
  - 复杂度：中
  - 工作量：中
  - 收益：可以以最小入侵打开实验开关

- A3：在 runtime 内实现最小 env builder 适配层
  - 目标：把当前单 env 构造逻辑包装成可被 `DummyVecEnv` / `SubprocVecEnv` 使用的工厂函数。
  - 复杂度：中
  - 工作量：中
  - 收益：不重写主训练逻辑，先验证“能不能跑、值不值做”

- A4：只对 RL learn 阶段接入向量 env 诊断路径
  - 目标：优先覆盖最值钱的训练阶段，不先动评估与晋升逻辑。
  - 复杂度：中
  - 工作量：中
  - 收益：把风险集中在一个最容易量化收益的环节

- A5：补齐 manifest / timing / fallback 留痕
  - 目标：让新人和 AI 能看懂“这次到底有没有真的启用向量化，以及有没有提速”。
  - 复杂度：低
  - 工作量：中
  - 收益：方便后续证据驱动决策

- A6：补一致性测试与 Docker 验收命令
  - 目标：确认 observation、action space、主训练产物格式未脑裂。
  - 复杂度：中
  - 工作量：中
  - 收益：避免提速后训练证据不可比

### 6.2 方案 B（长期最优）工作项清单

- B1：拆出独立 env factory 契约
  - 目标：统一单 env / 向量 env 构造方式。
  - 复杂度：中高
  - 工作量：中高
  - 收益：减少 runtime 厚度

- B2：拆出 rollout executor
  - 目标：让训练执行逻辑与 env 构造解耦。
  - 复杂度：高
  - 工作量：高
  - 收益：后续更容易接更多训练实验

- B3：拆出 timing diagnostics / vector env diagnostics
  - 目标：让测速、fallback、兼容性留痕有单独职责层。
  - 复杂度：中
  - 工作量：中
  - 收益：后续分析更稳、更统一

- B4：把向量化能力收口为正式可选训练规范
  - 目标：在 A 已证明确实有收益后，再考虑是否把它纳入长期训练规范。
  - 复杂度：中
  - 工作量：中
  - 收益：让训练主链更干净、更稳

### 6.3 本期明确不纳入

- 不纳入回测向量化
  - 原因：回测是顺序、可解释、T+1 约束驱动，目标和 SB3 训练 env 不同。

- 不纳入纸面交易 / 统一评估器通用向量化
  - 原因：它们更看重正式业务语义、报告可解释性和结果一致性，而不是采样吞吐。

- 不纳入“默认开启”
  - 原因：在没拿到收益证据前，默认开启会放大隐藏回归风险。

## 7）Step 7：验证、风险、收益与停止条件

### 7.1 方案 A 的实施难点

- 难点 1：当前 `_SeatPortfolioEnv` 很厚
  - 具体后果：即使把多个 env 并排跑起来，也可能因为每份 env 都持有大量 DataFrame / 缓存，导致 CPU 和内存开销过大，提速不明显甚至更慢。
  - 验证方式：看 `env_build_sec`、`learn_wall_time_sec`、内存占用是否明显上升。

- 难点 2：`SubprocVecEnv` 可能受 pickling 约束
  - 具体后果：如果 env 工厂闭包或内部对象不适合序列化，多进程版本可能直接起不来，或者隐藏地复制大量数据。
  - 验证方式：优先用 `DummyVecEnv` 起基线，再单独验证 `subproc`。

- 难点 3：当前训练分 stage1 / stage2 / eval
  - 具体后果：如果三个阶段混着改，很容易提速口径混乱，不知道收益来自哪里。
  - 验证方式：先只对 learn 主阶段做向量化诊断，并单独留 timing。

### 7.2 方案 A 的风险点与规避设计

- 风险 1：训练语义漂移
  - 后果：训练结果看起来不同，但不知道是模型变化，还是环境执行语义变了。
  - 规避设计：
    - 默认 `diagnostic_only`
    - observation / action space 契约校验必须留痕
    - 保留单 env 回退路径

- 风险 2：提速不明显甚至更慢
  - 后果：工程投入增加，但训练周转反而更慢。
  - 规避设计：
    - 先用小规模 Docker 基准对比
    - 先验证 `dummy`，再验证 `subproc`
    - 明确停止条件，不强推进入默认主线

- 风险 3：评估链路和训练链路口径混淆
  - 后果：后面会把“训练阶段加速”误扩成“回测 / paper 也该一起改”。
  - 规避设计：
    - fix 文档中明确写死本期不通用化
    - 验收指标只围绕 RL 训练 runtime

### 7.3 预计收益

- 方案 A 可能收益
  - 短期最现实收益：
    - 更快拿到 RL 训练结果；
    - 更快试 observation / reward / algo 小改；
    - 更快知道一个训练想法值不值得继续。
  - 预计幅度：
    - 当前不承诺固定倍数；
    - 只有在 Docker 基线对比中出现稳定下降的训练耗时，才认定它有价值。

- 方案 B 可能收益
  - 中长期收益：
    - 训练结构更清晰；
    - 未来 AI 更容易做局部优化；
    - 多类训练实验更不容易互相污染。
  - 前提：
    - 必须先证明 A 有真实收益，否则 B 容易变成“为整洁而整洁”。

### 7.4 Docker 验证清单

- 单元测试
  - env builder / config parser / fallback / manifest 留痕测试

- 关键路径测试
  - 单 env 与 vector env 的最小训练 smoke test
  - `diagnostic_only` 开关验证
  - fallback 到单 env 的验证

- 正式验证口径
  - 一律使用：
    - `docker compose exec -T app sh -lc "<cmd>"`
  - 长跑 / 重 I/O 基准若执行：
    - 优先使用 `scheduler_iofast`

### 7.5 停止条件

- 满足以下任一项，就停止在方案 A，不推进方案 B：
  - 向量化无法稳定跑通；
  - 训练耗时没有明显下降；
  - 评估结果明显劣化；
  - 兼容性留痕复杂度明显高于收益。

- 满足以下全部条件，才允许考虑方案 B：
  - A 已跑通；
  - A 有稳定提速证据；
  - A 未引入明显训练语义漂移；
  - 后续确实需要更清晰的长期治理结构。

### 7.6 真实 Docker 对比测试结果（`2026-04-03` 已完成）

- 这次我们实际测了什么
  - trader：
    - `stable`
  - 容器口径：
    - `docker compose exec -T scheduler_iofast sh -lc "<正式命令>"`
  - 数据口径：
    - 当前正式本地训练数据
  - 预算：
    - `stage1_timesteps=12000`
    - `stage2_timesteps=5000`
    - `eval_episodes=5`
  - 对比分组：
    - 基线组：`baseline_single_env`
    - 实验组：`dummy_vec2_diagnostic`
  - 随机种子：
    - `101 / 102 / 103`
  - 隔离护栏：
    - `disable_incumbent_resolution=true`
    - `registry_write_enabled=false`

- 为什么这轮结果重要
  - 这次不是 mock（人话：假数据演练），而是真实 Docker、真实训练链、真实 timing 留痕下的正式对比。
  - 它直接回答“当前这版向量化值不值得继续往 4 个 trader 推”，避免把工程时间花在错误方向。

- 结果总表（平均值）
  - 基线组：
    - `avg_total_runtime=911.845157s`
    - `avg_stage1_learn=538.262688s`
    - `avg_stage2_learn=258.436404s`
    - `avg_selection_and_data_prep_total=83.153206s`
    - `avg_eval_total=14.897063s`
    - `avg_eval_profitability_mean=0.017183`
    - `quality_gate_passed=3/3`
  - 实验组：
    - `avg_total_runtime=976.160617s`
    - `avg_stage1_learn=527.828739s`
    - `avg_stage2_learn=347.541515s`
    - `avg_selection_and_data_prep_total=69.349746s`
    - `avg_eval_total=15.901008s`
    - `avg_eval_profitability_mean=-0.010024`
    - `quality_gate_passed=1/3`

- 关键业务结论
  - 当前这版 `dummy vec + 2 env + diagnostic_only` **能正常工作**：
    - `3/3` run 成功完成；
    - `3/3` 都收齐 `5` 集评估；
    - `observation / action space` 契约检查都通过。
  - 但当前这版 **不值得推广**：
    - `avg_total_runtime` 比基线**更慢 `64.315460s`**；
    - 相当于**慢 `7.053%`**；
    - `avg_eval_profitability_mean` 还从正收益变成负收益。

- 真正耗时在哪里
  - 基线组耗时占比大致为：
    - `stage1_learn ≈ 59.03%`
    - `stage2_learn ≈ 28.34%`
    - `selection_and_data_prep_total ≈ 9.12%`
  - 实验组耗时占比大致为：
    - `stage1_learn ≈ 54.07%`
    - `stage2_learn ≈ 35.60%`
    - `selection_and_data_prep_total ≈ 7.10%`
  - 人话结论：
    - 真正最值钱的优化位点仍然是 `learn` 阶段；
    - 这次向量化没有把训练主耗时打下来，反而把 `stage2_learn` 明显拖慢了。

- 逐 seed 对比结论
  - `seed=101`
    - 总耗时：`+54.861000s`
    - `stage2_learn`：`+89.224011s`
    - 质量门禁：`true -> false`
  - `seed=102`
    - 总耗时：`+83.999678s`
    - `stage2_learn`：`+88.809148s`
    - 质量门禁：`true -> true`
  - `seed=103`
    - 总耗时：`+54.085702s`
    - `stage2_learn`：`+89.282174s`
    - 质量门禁：`true -> false`

- 当前正式治理结论
  - 支持保留当前方案 A 代码与留痕能力，作为隔离实验入口。
  - 不支持把它推进为默认训练口径。
  - 不支持现在就向另外 3 个 trader 复制推广。

- 结果产物位置
  - 汇总报告：
    - `runtime_data/tmp/vector_env_compare_full_20260403/compare_summary.json`
  - 历史执行脚本：
    - 原一次性 runner `runtime_data/tmp/vector_env_compare_full_20260403/run_compare.py` 已在 `2026-04-27` ignored 临时脚本清理中删除；复盘和后续判断以 `compare_summary.json` 为准。

### 7.7 下一轮定向诊断清单（只查真正拖慢的位置）

- 我们下一轮想做什么
  - 不是继续“扩大试点范围”，而是只查清一件事：
    - 为什么当前向量化主要拖慢了 `stage2_learn`。

- 为什么这样做
  - 如果不先把拖慢原因查清楚，就算把 4 个 trader 都接上，也只是把更慢的训练复制 4 份，直接拖慢后面赚钱能力迭代。

- 做完怎么判断有没有用
  - 至少要能回答：
    - `stage2` 变慢主要来自 env 自身、SB3 rollout、回调/留痕、还是阶段切换；
    - 在同预算下，是否存在一个更合理的向量化组合能稳定下降 `stage2_learn`。

- 推荐诊断顺序（最省心）
  - D1：只做 `stable`，不扩到其他 trader
    - 原因：先把单一主链查透，避免把问题复制到更多 trader。
  - D2：先保留 `DummyVecEnv`，补 `stage2` 更细 timing
    - 重点：
      - `stage2 env_build`
      - `stage2 learn_wall_time`
      - `stage2 steps_per_sec`
      - `stage2 callback/diagnostic write`（若能再细分）
    - 原因：先在当前可复现口径下拆清慢点，不急着换后端。
  - D3：做 `stage1-only vec` vs `stage2-only vec` 对比
    - 原因：确认是不是只有 `stage2` 不适合当前向量化。
  - D4：如果 `DummyVecEnv` 已证实结构性变慢，再单独验证 `subproc`
    - 原因：`subproc` 复杂度更高，必须在“当前慢点已知”的前提下再测，避免一次引入两种变量。

- 建议新增的最小诊断问题
  - Q1：`stage2` 使用的近期窗口 / 样本组织方式，是否让多 env 额外放大了切换与同步成本？
  - Q2：`stage2` 是否比 `stage1` 更频繁触发 callback / report / shadow 留痕，从而吞掉了向量化收益？
  - Q3：当前 `DummyVecEnv` 下，env 很厚（大量 DataFrame / cache）的事实，是否让“多开 env”只是复制更多 Python 开销？
  - Q4：当前 `eval_env` 继续单 env 是对的，但 train -> eval 切换之间是否存在额外清理 / 重新构建成本？

- 当前不建议做的事
  - 不建议现在就做方案 B 大重构。
  - 不建议把回测 / 纸面交易纳入同一轮加速试验。
  - 不建议在没有新证据前把 `vector_env_num_envs` 直接继续加到 `4`。

## 8）最终业务判断

- 是否支持当前修订方向
  - 支持。

- 主要支持点
  - 贴合当前正式训练主链；
  - 范围可控；
  - 先验证收益，再决定是否重构，最省心。

- 主要反对点
  - 反对本期顺手把回测 / 纸面交易一起做成通用向量化；
  - 反对在没拿到收益证据前默认开启。

- 推荐执行顺序
  - `fix 文档 -> 方案 A 实施 -> Docker 验证 -> 复盘收益 -> 再决定方案 B`

## 9）历史评估补充（从根目录旧稿收口）

- 这部分想做什么
  - 把旧版 `fix-rl-7.md` 里仍有价值的历史判断并入当前正式文档，避免仓库里长期保留两份同主题文档。

- 为什么要做
  - 如果旧稿和新稿并存，后面最容易出现“有人拿旧评估、有人拿新方案”，导致 RL 加速路线再次脑裂，直接影响后续训练效率优化是否真的服务赚钱主线。

- 如何判断有没有用
  - 删除根目录旧稿后，项目里只保留 `docs/fixes/fix-rl-7.md` 作为唯一正式入口；后续 AI / 新人只需看这一份，就能同时知道“历史为什么这么定”和“现在准备怎么做”。

### 9.1 已完成但不属于本期向量化实施的历史事实

- 已完成的 Phase 1 低风险优化
  - `strategies/ai_traders/trader_stable.py`
    - `_get_state()` 已去掉部分逐步 `DataFrame` 切片；
    - `market_env / market_env_probe / portfolio / current_price / current_date` 已有一轮预缓存减负。

- 已完成的配套文档与测试
  - `docs/howto/rl_core_training_acceleration_norms.md`
    - 已固化训练 timing 读法与 Phase 1 首选优化项。
  - 已有 Docker 回归记录
    - 旧稿记录的相关测试当时已通过，可作为“Phase 1 优化已落地”的历史证据。

- 对当前 fix-rl-7 的含义
  - 本期 `fix-rl-7` 不再重复做这批 `_get_state()` 微优化；
  - 本期只聚焦 env 向量化是否值得进入 RL 训练主链。

### 9.2 对外部建议文档的历史结论

- 对 `112233.md` / `11223344.md` 的历史评估结论
  - `CPU 优先 / GPU 不默认`
    - 已基本被项目正式规范吸收，不再作为新工作项。
  - `log_return 替换 legacy_sharpe_like`
    - 当前正式主链已完成，不再作为 fix-rl-7 待办。
  - `观测预计算`
    - 已做过一轮，仍有价值，但属于已完成的上一阶段低风险优化，不是本期向量化主目标。
  - `SubprocVecEnv 可小改直接 4x~8x 提速`
    - 历史评估已明确：方向可研究，但不能把这个数字当作当前项目承诺值。
  - `pandas -> numpy`
    - 历史评估已明确：当前阶段不建议。

### 9.3 旧稿里仍然有效的收益 / 风险参考

- 向量化收益预期
  - 当前只接受“先验证是否有明显提速”；
  - 不接受直接承诺 `4x~8x`。
  - 更稳妥的工程预期仍是：
    - 先看是否存在大约 `15%~50%` 的稳定提速证据。

- 向量化实施风险
  - 训练语义漂移；
  - 多层并发叠加后 CPU 抢占，反而变慢；
  - `SubprocVecEnv` 的序列化、seed 可复现、stage 切换与 timing 留痕可能失真。

- 当前治理结论
  - 支持把向量化作为隔离验证项；
  - 不支持在没证据前直接进入正式默认主链。
