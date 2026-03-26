文件路径：docs/howto/rl_opportunistic_algo_compare.md
文件名：rl_opportunistic_algo_compare.md
文件职责：说明 opportunistic 的 A2C / PPO 小样本算法对照入口、边界、固定产物与验收口径，避免把实验对照误当正式训练。

# Opportunistic A2C / PPO 小样本算法对照

## 1）我们想做什么 / 为什么 / 怎么验收

- 我们想做什么（目标）
  - 给 `opportunistic` 提供一条标准化的小样本算法对照入口，用同一股票池、同一 seed、同一 observation 口径，比较 `A2C` 和 `PPO` 哪个更适合当前机会型 trader。
- 为什么要做（贴近炒股赚钱）
  - 如果机会型 trader 长期只用一套算法，可能会把“算法天花板”误当成“市场太难赚钱”。先做小样本公平对照，能更快发现是不是该换算法方向，而不是一味加训练时长。
- 做完如何判断有没有用（可执行验收）
  - 至少看：
    - `profitability_after_fee_net5`（扣费后的收益估计；人话：扣掉更真实手续费后还剩多少）
    - `max_drawdown_mean`（最大回撤；人话：中途最多会亏多深）
    - `trade_win_rate_mean`（交易胜率）
    - `turnover_cost_ratio`（换手成本占比；人话：收益是不是靠频繁交易硬刷出来）
    - `compare_score`（统一对比分；人话：系统内部对“综合质量”的量化打分）

## 2）适用场景

- 推荐用
  - `opportunistic` 连续多轮续训后，收益和胜率长期没有明显变化
  - 你怀疑“不是训练量不够，而是算法族不适合”
  - 想先用小样本做方向筛选，再决定是否安排整夜长训

- 不推荐用
  - 直接替代正式高预算长跑
  - 拿实验结果直接覆盖正式冠军
  - 在 observation / 数据口径当天还频繁变动时马上下结论

## 3）正式实验入口（facts-only）

- 推荐命令
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_opportunistic_algo_compare.py --observation-schema-version d1_observation_v4"`

- 当前默认小样本口径
  - `stage1_timesteps=20000`
  - `stage2_timesteps=8000`
  - `eval_episodes=4`
  - `seed=42`
  - `control_algo=a2c`
  - `candidate_algo=ppo`

- 人话解释
  - `control_algo`：当前基线算法，默认用 `A2C`
  - `candidate_algo`：候选算法，默认用 `PPO`
  - `seed`：两边共享同一随机起点，减少“纯运气差异”
  - `candidate` 会复用 `control` 的 `selection_symbols`
  - `candidate` 同时会把 `control_run_id` 写成 compare baseline
  - 人话：尽量保证两边看的“同一批题目”，这样结果更公平

## 4）边界（必须遵守）

- 允许做的
  - 只作为 `opportunistic` 的实验性算法对照
  - 复用正式训练入口做小样本事实对照
  - 作为“后续高预算是否值得换算法方向”的依据

- 不允许做的
  - 不写正式 `incumbent registry`
  - 不写 `bootstrap incumbent registry`
  - 不续正式 incumbent
  - 不把这条实验入口当成日常周常训练主链

- 固定安全开关
  - `registry_write_enabled=false`
  - `disable_incumbent_continue=true`
  - `shadow_reset_enabled=false`
  - 人话：这条工具只负责看结果，不负责改正式冠军名单

## 5）固定产物

- 报告稳定指针
  - `runtime_data/tmp/rl_opportunistic_algo_compare_last.json`

- 历史报告
  - `runtime_data/tmp/rl_opportunistic_algo_compare/<batch_id>.json`

- 报告至少回答
  - control / candidate 各自使用的算法
  - 两边是否都完成
  - 是否通过 `quality_gate / evidence_gate`
  - `profitability_mean / profitability_after_fee_net5`
  - `max_drawdown_mean / trade_win_rate_mean / turnover_cost_ratio`
  - `compare_score`
  - 是否复用了同一份 `selection_symbols`

## 6）怎么用结果指导下一步

- 如果 `PPO` 明显更好
  - 先不要立刻改正式主链默认算法
  - 先给 `opportunistic` 再做一轮更高预算验证，确认不是小样本偶发

- 如果 `A2C` 仍更好
  - 说明当前问题更可能在样本覆盖、奖励参数、市场环境输入质量，而不是算法族本身

- 如果两边都很弱
  - 先别急着无限加训练时长
  - 优先回看：
    - 股票池覆盖是否过窄
    - 市场/板块环境输入是否足够新
    - `turnover_cost_ratio` 是否过高
