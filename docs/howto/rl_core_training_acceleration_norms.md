文件路径：docs/howto/rl_core_training_acceleration_norms.md
文件名：rl_core_training_acceleration_norms.md
文件职责：固化 RL 核心训练的低风险加速规范，避免白跑长训，同时不改训练业务语义。

# RL 核心训练加速规范

## 1）我们想做什么 / 为什么 / 怎么验收

- 我们想做什么（目标）
  - 把当前已经验证过、低风险、低复杂度、且不改变训练业务语义的加速方法固定下来，作为正式长跑入口的默认工程规范。

- 为什么要做（贴近炒股赚钱）
  - 训练真正贵的不是“多写几行代码”，而是白白浪费一整夜算力，却没有换来更好的赚钱模型。
  - 先把“避免白跑、减少慢 I/O、少做非核心写盘”这三件事固定住，能把更多机器时间留给真正提高赚钱能力的训练本身。

- 做完如何判断有没有用（可执行验收）
  - 至少看：
    - 长跑入口默认走 `scheduler_iofast`
    - 开跑前固定留下 `index_daily` 与 `market_env_daily_facts` 前检结果
    - 固定报告能解释“为什么这轮值得跑 / 为什么要阻断”
    - GPU 没有明确提速证据前，不进入正式主线默认口径
  - 若训练快了，但 `stock_selection_quality / position_sizing_posterior / Team Gate / profit_path_diagnostics` 没有变好，不能把“跑得更快”误判成“更会赚钱”

## 1.1）与 `fix-jiaqiang-1.md` 的边界

- 本文负责什么
  - 只负责 RL 训练外壳的工程加速规范，例如快盘、预热、缓存、报告节流。
- 本文不负责什么
  - 不负责回答“项目先改哪层最值得赚钱”，也不负责把上游选股、中游仓位、团队调权的问题重新解释成 RL 训练速度问题。
- 当前固定原则
  - 训练加速只能解决“同样训练语义下，少白跑、少慢 I/O、少无效等待”。
  - 训练加速不能替代职责边界收口，不能因为 RL 训练更快了，就默认优先继续往 RL 身上加职责。
- 人话
  - 跑得更快只是省时间，不等于赚得更多；真正能不能多赚钱，还是要回到分层证据去看。

## 2）推荐方案（最省心）

- 方案名称
  - 训练外壳加速规范 `1/2/4`

- 固定做法
  - 跑前预热缓存
    - 至少覆盖：
      - `index_daily` 前检（人话：先确认指数日线不是旧数据）
      - `market_env_daily_facts` 前检 / 预热（人话：先把市场环境特征缓存准备好）
      - `OHLCV prepared cache` 批次预热（人话：外层批次先把本轮更可能用到的股票日线解析/窗口缓存热起来，减少 4 个 trader 开跑后重复慢读盘）
      - 但有一个强护栏：如果 `prepared cache` 当前落在 `9p/drvfs` 慢文件系统，必须自动跳过 `OHLCV` 批量预热，只保留 `index_daily + market_env_daily_facts` 前检。人话：预热本来是为了提速；一旦它自己开始往慢盘狂写小文件，就应该立刻停手，不能为了“形式上做了预热”把整轮训练拖死。
  - 长跑统一放在 `scheduler_iofast`
    - 人话：重 I/O 训练统一走更快的容器，减少 9p 文件系统拖慢训练的问题。
    - 额外提醒：`scheduler_iofast` 目前只保证 `/app/trad_data/unified` 走快照快盘；`/app/cache`、`/app/runtime_data`、`/app/logs` 默认仍在 `/app` 的 `9p`。人话：它不是“全盘加速容器”，所以缓存路径本身还要单独治理。
  - `prepared cache` 默认落到容器快路径
    - `scheduler_iofast / heavy` 统一设置：`RL_TRAINING_PREPARED_CACHE_ROOT=/tmp/rl_training_prepared`
    - 人话：`prepared cache` 可删可重建，不属于正式证据，把它放到 `/tmp` 这类快盘，收益大、风险低。
  - 报告 / 交接后置
    - 人话：训练先把主要算力用在学习上，能晚一点写的汇总报告就晚一点写，避免边跑边频繁写盘。
  - GPU 暂不纳入正式默认主线
    - 当前实测：`2026-03-24`
      - CPU：`1414.28s`
      - CUDA：`1461.28s`
      - 结论：当前这条训练链没有获得 GPU 实质提速，反而略慢。
  - env 向量化当前只允许显式 opt-in（人话：手动打开）
    - 默认仍关闭；
    - 当前只服务 RL 的 stage1 / stage2 learn；
    - `eval_env` 继续走单 env；
    - 未拿到稳定提速证据前，不进入正式默认训练口径。

- 推荐命令口径
  - 常规长跑 / 高预算 / 语义重建，都优先使用：
    - `docker compose exec -T scheduler_iofast sh -lc "cd /app && <正式命令>"`

## 2.3）`fix-jiaqiang-1` 实施期固定读板顺序

- 第 1 看
  - `runtime_data/stock_selection_quality_last.json`
- 第 2 看
  - `runtime_data/position_sizing_posterior_last.json`
- 第 3 看
  - Team Gate 正式证据与 `runtime_data/profit_path_diagnostics_last.json`
- 第 4 看
  - `runtime_data/tmp/rl_training_batch_last.json`
  - `runtime_data/training_runs/<run_id>/manifest.json`
  - `runtime_data/review/cloud_review_scene_last/training_post_eval.json`
- 人话
  - 训练加速后，先看是不是别层仍在吃利润；如果别层没改善，就不要因为夜跑更快了，就误以为 RL 主线已经更值继续加码。

## 2.1）Phase 1 测速基线（正式验收口径）

- 我们想做什么（目标）
  - 给 RL 训练建立一套“看得见、可复核、能横向比较”的耗时读法，避免以后做了优化却只能靠感觉说“应该更快了”。

- 为什么要做（贴近炒股赚钱）
  - 如果不知道时间花在哪一段，就很容易把开发时间花在低收益位置；真正该优化的是最慢的训练段，而不是看起来最显眼的地方。

- 做完如何判断有没有用（可执行验收）
  - 统一从训练产物里看：
    - `manifest.metadata.runtime_timing.segments.stage1_learn`
    - `manifest.metadata.runtime_timing.segments.stage2_learn`
    - `manifest.metadata.runtime_timing.segments.eval_total`
    - `duration_sec`

- 正式读取位置
  - 单次 run：
    - `runtime_data/training_runs/<run_id>/manifest.json`
  - 最近一次高预算批次可继续结合：
    - `runtime_data/tmp/rl_high_budget_training_last.json`

- 推荐读法
  - 查看最近一次 run 的 timing：
    - `docker compose exec -T app sh -lc "cd /app && python - <<'PY'\nimport json\nfrom pathlib import Path\np=Path('runtime_data/training_runs')\nitems=sorted([x/'manifest.json' for x in p.iterdir() if x.is_dir() and (x/'manifest.json').exists()], key=lambda x: x.stat().st_mtime, reverse=True)\nobj=json.loads(items[0].read_text(encoding='utf-8'))\nmeta=obj.get('metadata') or {}\nrt=meta.get('runtime_timing') or {}\nprint(json.dumps({'manifest_path': str(items[0]), 'runtime_timing': rt, 'duration_sec': obj.get('duration_sec')}, ensure_ascii=False, indent=2))\nPY"`

- 当前 Phase 1 的对比纪律
  - 只在**同 trader、同 observation、同训练预算、同容器口径**下比较耗时
  - 不允许把：
    - CPU vs GPU
    - 不同 budget
    - 不同 observation 版本
    混成一组说“优化后更快”

## 2.2）Phase 1 当前首选优化项

- 首选项
  - `prepared cache` 走 `/tmp` 快路径 + 慢盘自动跳过 `OHLCV` 预热
  - `_write_rl_training_prepared_cache_pickle(...)` 的 prune（缓存裁剪）改为节流执行，避免每次写都全目录扫描
  - `_get_state()` 中 `market_env / market_env_probe / portfolio` 的剩余切片减负

- 人话
  - 这次排障后，最值钱的不是再堆更多“预热”，而是先确保预热和 prepared cache 不会掉进 9p 慢盘。
  - 当前技术特征的大头缓存已经有了，但状态构建里还残留了一些每步都切 DataFrame 的动作。
  - 这类优化的特点是：改动小、风险低、不改训练业务语义，最适合先拿“确定性小提速”。

- 验收方式
  - 至少同时看：
    - `_get_state()` 语义单测不变
    - `TradingEnv.step()` 行为单测不变
    - Docker 下关键测试通过
    - micro-benchmark（微基准，人话：只测热点小片段的耗时）有稳定下降
  - 还要补看：
    - `training_post_eval` 是否仍能按新分层顺序读出问题
    - `show_rl_training_batch_summary` 的结论是否没有因为工程加速而改变业务语义

## 3）备选方案（更强但更复杂）

- 备选方案
  - 抽共享 helper，把所有训练入口的前检 / 预热完全统一到一个公共模块。

- 为什么这轮不推荐
  - 直接收益
    - 长期更整洁，减少重复代码。
  - 直接代价
    - 这轮会扩大改动面，增加回归范围，不符合“低风险、低复杂度、不改变业务”的当前目标。

## 4）当前业务结论

- 支持点
  - 支持把 `1/2/4` 收口成核心训练方法的工程规范。
  - 支持给 `semantic rebase` 补前检与留痕，因为它也是正式训练外壳的一部分。

- 反对点
  - 不支持现在就把 GPU 训练写成默认加速方案。
  - 不支持为了“形式统一”立刻做大范围 helper 重构。

- 风险清单
  - 短期风险
    - 如果前检不留痕，夜跑失败后很难判断是数据旧了，还是模型本身没学到赚钱能力。
    - 如果继续混用普通容器和 `scheduler_iofast`，不同训练结果的耗时口径会变乱，后面难比较。
    - 如果把 `OHLCV prepared cache` 批量预热无脑开在 `9p/drvfs` 上，会把大量小文件写盘当成“加速动作”，直接拖穿整轮训练。
  - 长期风险
    - 如果 GPU 没证据就默认上主线，可能把“买了显卡”误当成“训练一定更快”，长期浪费时间与电费。

## 5）适用范围与边界

- 适用范围
  - `tools/run_rl_high_budget_training.py`
  - `tools/run_rl_training_from_schedule.py`
  - `zservices/training/rl_training_runtime.py` 内部 `session_ohlcv_cache`（人话：单次训练里相同股票窗口不重复读盘，但不改变样本语义）

- 不改变的东西
  - 不改 reward（奖惩，决定模型什么行为更值钱）
  - 不改 observation（输入特征，决定模型看到什么市场信息）
  - 不改 champion / incumbent 晋升逻辑（当前最佳模型如何接班）
  - 不把 `runtime_data / logs` 全局迁到新目录；这轮只处理可再生 prepared cache，避免扩大影响面
  - 不把 `stock_selection_quality / position_sizing_posterior / Team Gate / profit_path_diagnostics` 重新算进训练加速模块

- 停止条件
  - 只要前检已固定、报告可读、Docker 回归通过，这轮就停止，不继续扩成 GPU 专项或大重构。

## 5.1）实施时必须同步的最小影响面

- 如果只改工程加速参数
  - 重点验 `run_rl_high_budget_training / run_rl_training_from_schedule / rl_training_runtime`
- 如果改了报告、前检、交接输出字段
  - 还要同步检查：
    - `docs/howto/rl_high_budget_training.md`
    - `docs/howto/rl_training_workspace.md`
    - `cloud_review training_post_eval`
    - `evaluation_entrypoints`
- 推荐最小 Docker 验证
  - `docker compose exec -T app sh -lc "cd /app && pytest -q -o addopts='' tests/unit/test_run_rl_high_budget_training.py tests/unit/test_run_rl_training_from_schedule.py"`
  - 人话：训练加速类改动最怕“速度上去了，正式主线口径却变了”，所以至少要把正式入口测试护住。

## 6）当前向量环境实测结论（`2026-04-03`）

- 我们这次测了什么
  - `stable` trader
  - 真实 Docker + 真实训练数据
  - `baseline_single_env` vs `dummy_vec2_diagnostic`
  - `stage1_timesteps=12000`
  - `stage2_timesteps=5000`
  - `eval_episodes=5`
  - `seed=101/102/103`

- 为什么要把结果写进规范
  - 加速规范如果只写“可以试”，却不写“当前实测还不值推广”，后面很容易让新人和 AI 误判成“这条路已经证实能提速”。

- 当前结论
  - 当前这版 `dummy vec + 2 env` **能正常工作**，但**没有提速**。
  - 平均总耗时从：
    - `911.845157s`
    - 上升到：
    - `976.160617s`
  - 相当于**慢 `7.053%`**。
  - 真正退化点主要在：
    - `stage2_learn`
    - 从 `258.436404s` 上升到 `347.541515s`
    - 相当于**慢 `34.479%`**

- 当前规范含义
  - `vector_env` 继续只允许显式 opt-in。
  - 当前不进入默认正式训练口径。
  - 后续若还要继续研究，必须先围绕 `stage2_learn` 做定向诊断，而不是直接扩大到更多 trader / 更大 `num_envs`。
