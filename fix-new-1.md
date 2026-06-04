# 文件路径：fix-new-1.md
# 文件名：fix-new-1.md
# 文件职责：记录 Pandera / RL Optuna / LGBM Optuna / QuantStats 可插拔能力在 trad 项目中的评审结论、现状事实、边界约束、阶段计划与 `/goal` 执行规约，供后续连续实施与交接。

# Pandera / RL Optuna / LGBM Optuna / QuantStats 可插拔能力治理与实施方案

## 0. 文档边界

- 本文档只负责：
  - 评审 `1-1.txt`、`1-2.txt` 的事实与建议是否可借鉴；
  - 收口 `Pandera / Optuna / QuantStats` 在本项目中的业务边界、职责边界、消费者边界；
  - 规定这三类能力如何以“可插拔外挂”方式融入项目；
  - 提供可供 `/goal` 连续执行的阶段计划、输入/输出、验收、测试与回滚口径。
- 本文档不替代：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `docs/howto/optional_capabilities_entrypoints.md`
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - `docs/architecture/PANDERA_ROLLOUT_DESIGN.md`
- 未通过本方案正式收口前：
  - 不得把 `Optuna` 直接接入正式交易计划生成主链；
  - 不得让 `QuantStats` 成为新的正式收益评估口径；
  - 不得新建第二套能力管理平台、第二套 backtest/offline_eval/promotion 主链；
  - 不得让研究产物静默覆盖正式 `latest/history/manifest`。

## 1. 对 `1-1.txt` 与 `1-2.txt` 的最终评审

### 1.1 属实且应采纳的判断

- 旧 HPO 审计必须前移，不能等最后再看。
- “统一外挂能力入口”不能做成新平台，应该压成最小能力索引。
- `Optuna` 应先收口为 `research-only` 参数搜索外挂。
- `QuantStats` 应先收口为“只读增强报告”，不能回写正式评估口径。
- 文档若要给新人或新 AI 直接执行，必须补齐：
  - 每阶段输入；
  - 每阶段输出；
  - 验收命令；
  - 产物路径；
  - 禁止项；
  - 回滚方式；
  - 下一步动作。

### 1.2 评审后调整表达、但仍保留核心提醒的判断

- `1-1.txt` 对“不要新建统一能力平台”的提醒是对的；
  - 但当前仓库已经落了一个**最小能力索引面**：
    - `README.md`
    - `docs/howto/optional_capabilities_entrypoints.md`
    - `tools/diagnostics/show_capability_status.py`
  - 这层实现目前仍然足够薄，没有演变成新的运行时平台，因此不需要回退。
- `1-2.txt` 对“旧 HPO 不只是残留，而是断链风险面”的提醒是对的；
    - 现在仓库中的真实结论应表述为：
      - 旧入口的 `app.py` CLI 壳子已删除；
      - 配置合并残留仍在，但已收口到 Optuna research-only 最小参数空间；
    - 当前状态应按 `legacy_hpo_audit.status = retired_entrypoint` 理解；
    - 因而旧入口不能被当成可复用主线。

### 1.3 不直接照搬的判断

- 不直接把“统一能力层 runtime 抽象”作为下一步目标。
- 不把“所有外挂能力统一全局开关优先级”写成硬规则。
- 不把“研究产物不能有 latest/history/manifest”写成绝对禁令；
  - 研究产物可以有自己的 `latest/history/manifest`；
  - 但只能写到 `runtime_data/experiments/...`、`runtime_data/tmp/...`、`reports/research/...`；
  - 不得写正式主链。

### 1.4 综合评审结论

- `1-1.txt` 的价值在于：防脑裂、前移旧 HPO 审计、压薄能力入口。
- `1-2.txt` 的价值在于：把“旧 HPO 需要按退役历史入口审计”“Optuna 试点参数域要钉死”“QuantStats 必须吃逐日事实序列”说得更具体。
- 两份内容都值得借鉴，但都不能原样照抄。
- 本文档以下口径，已经把两份评审意见与当前仓库真实状态合并收口。
- 后续 `/goal` 执行默认不再要求反复打开 `1-1.txt` 与 `1-2.txt`；
  - 除非要复核评审历史；
  - 否则以本文档作为连续执行 SSOT。

## 2. 当前仓库事实（2026-06-02 复核后）

### 2.1 旧 HPO / Optuna 相关事实

- `requirements.txt` 已声明 `optuna>=3.0.0`。
- `config/hpo_config.json` 存在，且仍会被 `config/unified_config_v2.py` 合并进统一配置。
- `app.py` 旧 `--generate-strategy` 与 `--hpo-config` CLI 暴露已删除。
- 旧入口当前的只读审计结论已经由 `tools/diagnostics/show_capability_status.py` 固定输出为：
  - `legacy_hpo_audit.status = retired_entrypoint`
- 已核实的关键断链事实：
  - 当前仓库已完成 `app.py::start_strategy_generation()` 的物理清理，不再保留旧 `IStrategyService` 历史入口壳子
  - `zinfra/interfaces/__init__.py` 当前并未导出 `IStrategyService`
  - `tests/unit/zservices/test_production_import_surface_guard.py` 已不再保留 `strategies.hyperparameter_optimizer` 历史 guard，占位保护已清理
  - `zcore/interfaces/i_strategy_service.py` 中零消费者历史参数 `hpo_trials_per_individual` 已移除
  - 当前仓库没有真实 `import optuna` 主线接线代码
- 结论：
  - 旧 `--generate-strategy + --hpo-config` 入口当前应视为**已显式退役的历史入口**；
  - 新 `Optuna` 试点必须走 `tools/run_optuna_research_once.py`，不能复活旧 CLI 主线。

### 2.2 `Optuna research-only` 当前已落地事实

- 已有最小 runner：
  - `tools/run_optuna_research_once.py`
- 已有对应测试：
  - `tests/tools/test_run_optuna_research_once.py`
  - `tests/zservices/training/test_rl_training_runtime.py::test_select_algo_supports_minimal_algo_overrides`
- 当前第一试点参数域已钉死为：
  - `config/hpo_config.json::param_space.ppo_train_config`
  - 默认允许：
    - `learning_rate`
    - `batch_size`
    - `n_epochs`
- 当前 research 隔离产物路径已固定为：
  - `runtime_data/experiments/optuna/...`
  - `reports/research/optuna/...`
- 当前 research 隔离元数据已固定包含：
  - `schedule_mode=smoke`
  - `registry_write_enabled=False`
  - `disable_incumbent_continue=True`
  - `training_release_lane=research_only`
- 当前真实 smoke 已复核通过：
  - `study_id=optuna_stable_20260602_123410`
  - `completed_trial_count=1`
  - `failed_trial_count=0`
  - `training_mode=smoke_precheck`
  - `quality_gate_passed=false`
  - `evidence_gate_passed=true`
- 当前真实 smoke 的 research 产物已确认写入：
  - `runtime_data/experiments/optuna/optuna_stable_20260602_123410/...`
  - `runtime_data/experiments/optuna/history/optuna_stable_20260602_123410.json`
  - `runtime_data/experiments/optuna/optuna_research_last.json`
  - `reports/research/optuna/optuna_stable_20260602_123410/summary.json`
- 当前真实 smoke 的共享训练内核还会留下：
  - `models/models/trader_rl_stable_2026-06-02_rl_stable_20260602_203413_5990.zip`
  - `models/metadata/trader_rl_stable_2026-06-02_rl_stable_20260602_203413_5990.json`
  - 但该训练 manifest 已确认：
    - `training_release_lane=research_only`
    - `registry_write_enabled=false`
    - `quality_gate_passed=false`
  - 当前证据支持的结论是：
    - 它会留下“研究态 staging 存档”；
    - 但不会把本次 smoke 当成正式 current/冠军链。

### 2.3 `QuantStats` 当前已落地事实

- `requirements.txt` 已声明 `quantstats>=0.0.77`。
- 已有只读 renderer：
  - `tools/render_quantstats_report.py`
- 已有对应测试：
  - `tests/tools/test_render_quantstats_report.py`
- 当前输入口径已固定为：
  - 优先 `raw.daily_returns`
  - 缺失时回退 `portfolio_history`
  - 不从 `offline_eval` 摘要标量重算正式指标
- 当前 research 产物路径已固定为：
  - `runtime_data/experiments/quantstats/...`
  - `reports/research/quantstats/...`

### 2.4 Pandera 与统一发现入口相关事实

- Pandera 当前仍是最成熟的“外挂能力样板”：
  - 默认开启；
  - 可显式关闭；
  - 负责发现并统一报出；
  - 不负责自动修复。
- Pandera 的“已接入”与“运行时依赖一定可用”不是同一件事：
  - 代码层已经有统一开关、adapter、schema registry 与告警落点；
  - 实际运行环境是否装好 `pandera`，必须以 `show_capability_status.py` 的 `dependency_available` 为准；
  - 2026-06-02 的 Docker/app 复核曾发现：`pandera_dataframe_validation.dependency_available = false`
  - 2026-06-03 已完成运行时闭环：
    - 已重建 `trad-app` / `trad-scheduler` 镜像并强制重建 `app / scheduler / scheduler_iofast` 容器；
    - 三个容器内均已确认 `import pandera` 成功，版本为 `0.31.1`；
    - Docker/app 最新复核结果已变为：
      - `pandera_dataframe_validation.dependency_available = true`
      - `pandera_dataframe_validation.current_effective_enabled = true`
  - 当前实现即使依赖缺失也会优雅降级为 no-op，不会因此污染正式主链；但按当前最新状态，正式 Docker 运行时已不再处于降级态。
- 项目当前已经形成**最小能力发现入口**，但尚未形成新的 runtime 平台：
  - `README.md`
  - `docs/howto/optional_capabilities_entrypoints.md`
  - `tools/diagnostics/show_capability_status.py`
- 当前不需要再新建 `share/capabilities/` 之类的统一 runtime 框架。

### 2.5 Docker/app 已复核的真实状态

- `python tools/diagnostics/show_capability_status.py --json` 当前已确认：
  - `legacy_hpo_audit.status = retired_entrypoint`
  - `pandera_dataframe_validation.dependency_available = true`
  - `pandera_dataframe_validation.current_effective_enabled = true`
  - `optuna_research_hpo.dependency_available = true`
  - `quantstats_readonly_report.dependency_available = true`
- 已通过 Docker/app 的测试回归：
  - `pytest --no-cov -q tests/test_app_strategy_generation_entrypoint.py tests/tools/test_show_capability_status.py tests/tools/test_run_optuna_research_once.py tests/tools/test_render_quantstats_report.py tests/unit/zservices/test_production_import_surface_guard.py tests/unit/test_zcore_interfaces_surface.py tests/zservices/training/test_rl_training_runtime.py::test_select_algo_supports_minimal_algo_overrides`
- 已通过 Docker/app 的 Pandera 运行时闭环回归：
  - `pytest --no-cov -ra tests/unit/share/validation/test_pandera_report_adapter.py tests/tools/test_show_pandera_alert_summary.py tests/unit/zservices/test_trading_plan_offline_evaluation_pandera.py tests/unit/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_pandera.py`
  - 结果：`23 passed`
- 已通过 Docker/app 的真实 QuantStats 临时 smoke：
  - 使用 `/tmp/quantstats_demo_offline_eval.json`
  - 成功生成：
    - `/tmp/quantstats_runtime/experiments/quantstats/...`
    - `/tmp/quantstats_repo/reports/research/quantstats/.../tear_sheet.html`
- 2026-06-04 RL Optuna / 正式冠军链对齐复核已补充：
  - `tools/run_optuna_research_once.py` 当前默认会从 `config/training_schedule.json` seed 正式训练元数据，再叠加 research-only overrides
  - 之前真实暴露出的 `stable drisk6 / 645` 分叉已确认不是“正式冠军落后”，而是 `training_schedule` 漂进了 `enable_distribution_risk_candidate_features=true`
  - 结合 `docs/research/distribution_risk_r_track_implementation_card_2026_05.md` 当前冻结结论，`R轨 / drisk6` 仍是 `research-only`，不应作为正式 `stable` 默认 observation 配方
  - 因此已把 `config/training_schedule.json::stable.enable_distribution_risk_candidate_features` 回收为 `false`
  - 已重新完成一轮真实 4-trader 对齐 smoke：
    - `batch_id=optuna_batch_schedule_seed_4t_smoke_realign_20260604_024358`
    - `stable / trend / opportunistic / explorer` 已全部 `aligned_to_registry`
  - 当前 readiness 真实结果已收口为：
    - `runtime_data/tmp/rl_optuna_batch_readiness.json`
    - 唯一 blocker：`scheduler_iofast_busy_with_conflicting_tasks`
  - 结论：
    - 当前 RL Optuna 与正式冠军链的技术口径问题已收口
    - 尚未启动高预算 4-trader batch 的原因只剩容器资源冲突，不再是 observation / action-space / incumbent signature 脑裂
  - 额外边界复核（2026-06-04）：
    - `research-only` RL Optuna 仍只是“候选参数搜索链”，不等于“正式可替换当前冠军的训练链”
    - 若要真正挑战 / 替换 current，后续仍必须走正式训练或 `periodic_scratch_challenger`
    - 当前 formal / promotion-oriented 训练链已补显式护栏：若 runtime 发现自己不是接着 registry current，而是试图偷偷从 `fallback_best_eligible` 续训，会直接失败并在 manifest 留痕 `fallback_incumbent_guard`
- 当前阶段计划已继续扩展并收口到 `LGBM Optuna research-only` 第一试点：
  - `app.py` 中旧 `--generate-strategy / --hpo-config` CLI 兼容面已完成物理删除；
  - `config/hpo_config.json` 继续保留，但只保留为 RL Optuna research-only 参数空间来源；
  - `config/lgbm_optuna_research_config.json` 已新增，作为 LGBM Optuna research-only 参数空间来源；
  - 2026-06-03 真实 smoke 已补齐闭环：
    - 普通 runner 直接放到 `scheduler_iofast` 会失败，因为 `stock_behavior` 预检会尝试写 `trad_data/unified/derived/stock_behavior/daily/...`；
    - `readonly_minimal` smoke profile 已补上，能力边界是：
      - 自动排除 `stock_behavior_daily_frame`
      - 自动把过小窗口抬到已验真的 `7/2/1`（训练 7 个月 / 验证 2 个月 / 测试 1 个月）
    - 已用真实命令完成一次 `scheduler_iofast` smoke：
      - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_optuna_lgbm_research_once.py --as-of-date 2026-06-03 --trader-types stable --n-trials 1 --train-window-months 4 --val-window-months 1 --test-window-months 1 --smoke-profile readonly_minimal --json"`
      - `study_id=optuna_lgbm_stable_20260603_035606`
      - `status=completed`
      - `train_group_count=6`
      - `val_group_count=13`
  - Pandera 运行时环境可用性闭环也已完成，不再属于挂起事项。

## 3. 最终目标

- 目标不是“把 Pandera / Optuna / QuantStats 装进项目”。
- 目标是：
  - 让三类可插拔能力有统一发现入口，但不造新平台；
  - 让 `Pandera` 负责只读发现与统一报出；
  - 让 `Optuna (RL)` 负责 research-only 候选参数搜索；
  - 让 `Optuna (LGBM)` 负责 research-only 选股 Ranker 参数搜索；
  - 让 `QuantStats` 负责只读增强报告渲染；
  - 让三者都可开可关、可用可不用；
  - 让新人 / 新 AI 能立刻知道：
    - 什么时候该用；
    - 什么时候不能用；
    - 去哪里看；
    - 失败后怎么判断；
    - 是否影响正式主链。

## 4. 业务边界与职责边界

### 4.1 Pandera

- 负责：
  - DataFrame 契约发现；
  - 统一告警报出；
  - 只读质量排障。
- 不负责：
  - 自动修业务逻辑；
  - 回写正式 latest/history/manifest；
  - 替代正式评估主链。

### 4.2 Optuna（RL）

- 负责：
  - research-only 参数搜索；
  - trial 留痕；
  - best params 候选输出；
  - 预算、失败、候选摘要留痕。
- 不负责：
  - 正式配置改写；
  - 正式 latest/history/manifest 改写；
  - 正式交易计划、资金、订单、仓位、晋级裁决。

### 4.3 Optuna（LGBM）

- 负责：
  - 基于现有 `zservices/training/lgbm_training_runtime.py` 复用正式训练/质量证据主链；
  - 在 research-only 隔离目录里跑 `learning_rate / num_leaves / max_depth / min_child_samples / feature_fraction` 参数搜索；
  - 输出 `summary / trials / manifest / history / last`，方便新人和新 AI 发现最近一次研究结果。
- 不负责：
  - 自动改正式 selector registry/current；
  - 自动 adopt 候选参数；
  - 替代 `stock_selection_quality / paired-control / adopt` 正式证据链。

### 4.4 QuantStats

- 负责：
  - 读取已有评估事实；
  - 生成 tear sheet / 只读增强报告；
  - 提供研究态可视化。
- 不负责：
  - 定义正式指标；
  - 替代 `offline_eval / UnifiedTrainingEvaluator`；
  - 回写正式评估 JSON；
  - 产出“第二套更权威”的正式结论。

## 5. `/goal` 连续执行规约

### 5.1 推荐 `/goal` 目标文案

- 推荐直接使用下面这句作为 `/goal` 目标：
  - `按 fix-new-1.md 持续完成 Pandera / Optuna / QuantStats 三类可插拔能力的最小发现入口、research-only/readonly 边界、测试与旧 HPO 收口，禁止污染正式 trading_plan_generation / offline_eval / promotion 主链。`

### 5.2 `/goal` 开工前必须先读的文件

1. `fix-new-1.md`
2. `README.md`
3. `docs/howto/optional_capabilities_entrypoints.md`
4. `docs/architecture/PROJECT_CONTRACTS.md`
5. `docs/architecture/RL_TRAINING_GOVERNANCE.md`
6. `tools/diagnostics/show_capability_status.py`
7. `tools/run_optuna_research_once.py`
8. `tools/render_quantstats_report.py`

补充说明：

- `1-1.txt`、`1-2.txt` 的可采纳判断已被本文吸收；
- 后续 `/goal` 连续执行默认不再把它们当必读输入；
- 若它们与代码事实冲突，以代码、测试、Docker/app 诊断结果优先，并先回填本文档。

### 5.3 `/goal` 执行纪律

- 同一时刻只允许 1 个阶段处于 `in_progress`。
- 若发现代码事实与本文档冲突：
  - 先修本文档；
  - 再继续实现；
  - 不允许跳过状态修订直接推进。
- 每完成一个阶段，必须回填：
  - 阶段状态；
  - 实际修改文件；
  - 实际新增测试；
  - 实际验证命令；
  - 实际产物路径；
  - 未完成项与阻塞原因。
- 不得新增：
  - 第二套能力平台；
  - 第二套正式评估口径；
  - 第二套正式训练入口；
  - 第二套正式 latest/history/manifest。

### 5.4 `/goal` 总体验收口径

- 新人 / 新 AI 能通过 README、howto、状态 CLI 找到三类能力入口。
- `Optuna` 能以 research-only 方式独立运行。
- `Optuna (LGBM)` 能以 research-only 方式独立运行。
- `QuantStats` 能以 readonly 方式独立渲染 HTML 报告。
- `Pandera / RL Optuna / LGBM Optuna / QuantStats` 都不会污染正式主链。
- 旧 HPO 已形成“保留 / 降级 / 删除候选”清单。
- 文档、测试、能力状态入口与代码状态一致。

## 6. 当前阶段状态快照

- 阶段 0：`completed`
- 阶段 0.5：`completed`
- 阶段 1：`completed`
- 阶段 2：`completed`
- 阶段 2B：`completed`
- 阶段 3：`completed`
- 阶段 4：`completed`
- 阶段 5：`completed`

说明：

- 阶段 2 已在 Docker/app 中完成真实 smoke、真实 research 写盘与训练 manifest 复核。
- 阶段 2B 已完成 `LGBM Optuna research-only` 第一试点的 runner、能力状态接线、看板入口、文档入口与聚焦测试收口。
- 阶段 4 已通过 README / howto / 能力状态 CLI 的再复核，并补上了 Optuna staging 存档边界说明。
- 当前五个实施阶段与收口阶段均已完成；后续如继续推进，属于新目标或后续增强，不再属于本方案的未完成项。

## 7. 分阶段实施卡

### 阶段 0：现状审计与方案收口

- 状态：`completed`
- 输出：
  - 本文档
  - `1-1 / 1-2` 评审结论
- 完成标准：
  - 明确三类能力值不值得用；
  - 明确为什么不能平台化；
  - 明确为什么旧 HPO 不能直接复活。

### 阶段 0.5：旧 HPO 断链与消费者审计

- 状态：`completed`
- 关键输入：
  - `app.py`
  - `config/hpo_config.json`
  - `config/unified_config_v2.py`
  - `zcore/interfaces/i_strategy_service.py`
  - `zinfra/interfaces/__init__.py`
- 当前结论：
  - 旧入口当前应按 `retired_entrypoint` 理解；
  - `config/hpo_config.json` 可被参数空间复用；
  - 旧 CLI 主线不得复活成正式能力。
- 产物：
  - `tools/diagnostics/show_capability_status.py` 中的 `legacy_hpo_audit`
- 回滚：
  - 本阶段默认只读，无代码删除。

### 阶段 1：最小能力索引

- 状态：`completed`
- 目标：
  - 建立统一发现入口，但不建立新平台。
- 已落地文件：
  - `README.md`
  - `docs/howto/optional_capabilities_entrypoints.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - `tools/diagnostics/show_capability_status.py`
  - `tests/tools/test_show_capability_status.py`
- 完成标准：
  - 新人 / 新 AI 能在 1 次 CLI + 2 份文档内找到入口；
  - 没有新建 runtime 平台；
  - 没有改正式主链。

### 阶段 2：Optuna 窄试点（research-only）

- 状态：`completed`
- 目标：
  - 用最小 runner 跑通 research-only 参数搜索；
  - 证明它只写 research 命名空间，不写正式主链。
- 已落地文件：
  - `tools/run_optuna_research_once.py`
  - `tests/tools/test_run_optuna_research_once.py`
  - `zservices/training/rl_training_runtime.py`
  - `tests/zservices/training/test_rl_training_runtime.py::test_select_algo_supports_minimal_algo_overrides`
- 已通过验证：
  - Docker/app：`pytest --no-cov -q tests/tools/test_run_optuna_research_once.py`
  - Docker/app：`pytest --no-cov -q tests/zservices/training/test_rl_training_runtime.py::test_select_algo_supports_minimal_algo_overrides`
  - Docker/app：`python tools/diagnostics/show_capability_status.py --capability optuna_research_hpo --json`
- 真实 smoke 额外验证：
  - Docker/app：`python tools/run_optuna_research_once.py --trader-type stable --symbols 000001.SZ,000002.SZ --n-trials 1 --stage1-timesteps 8 --stage2-timesteps 4 --eval-episodes 1 --window-days 90 --schedule-mode smoke --data-root /app/trad_data/unified/raw/stock/stock_daily/symbol --json`
  - 已确认：
    - 首轮真实 smoke 暴露并修复了 `experiment_root` 未提前创建导致 `study.sqlite3` 无法打开的问题；
    - 同时修正了 CLI 默认 `data_root` 口径，应指向 `stock_daily/symbol`；
    - 修复后真实 trial 成功完成，产物落到 `runtime_data/experiments/optuna/...` 与 `reports/research/optuna/...`；
    - training manifest 明确 `training_release_lane=research_only`、`registry_write_enabled=false`、`quality_gate_passed=false`。
- 完成标准：
  - 真实 runner 成功产出 research-only artifacts；
  - 能人工确认未污染正式主链；
  - 阶段状态已回填为 `completed`。
- 回滚：
  - 删除本次研究产物；
  - 保留代码与测试；
  - 不影响正式主链。

### 阶段 3：QuantStats 只读报告渲染层

- 状态：`completed`
- 目标：
  - 在不改正式评估口径前提下，补只读增强报告。
- 已落地文件：
  - `tools/render_quantstats_report.py`
  - `tests/tools/test_render_quantstats_report.py`
  - `tools/diagnostics/show_capability_status.py`
  - `docs/howto/optional_capabilities_entrypoints.md`
  - `requirements.txt`
- 已通过验证：
  - Docker/app：`pytest --no-cov -q tests/tools/test_render_quantstats_report.py tests/tools/test_show_capability_status.py`
  - Docker/app：`python -m py_compile tools/render_quantstats_report.py`
  - Docker/app：`python tools/diagnostics/show_capability_status.py --capability quantstats_readonly_report --json`
  - Docker/app：临时 `/tmp` smoke 成功生成：
    - `runtime/experiments/quantstats/...`
    - `reports/research/quantstats/.../tear_sheet.html`
- 当前残留提醒：
  - 容器里有 `findfont: Font family 'Arial' not found.` 警告；
  - 当前不阻塞 HTML 生成，也不影响“readonly 能力已可用”的结论；
  - 若后续要优化视觉一致性，可单独处理字体环境，不在本轮扩大范围。
- 完成标准：
  - 只读报告可真实生成；
  - 输入优先 `daily_returns`，回退 `portfolio_history`；
  - 不改正式评估 JSON；
  - 不生成第二套正式收益口径。
- 回滚：
  - 删除 renderer 与 research 产物；
  - 不影响正式主链。

### 阶段 4：README / howto / 新人接手治理

- 状态：`completed`
- 目标：
  - 在不新增重复入口的前提下，做最后一轮新人接手复核。
- 当前范围必须压缩：
  - 只补缺口；
  - 不新增第二份说明书；
  - 不新增 UI 平台。
- 必须复核的入口：
  - `README.md`
  - `docs/howto/optional_capabilities_entrypoints.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `tools/diagnostics/show_capability_status.py`
- 本轮实际收口：
  - 在 `docs/howto/optional_capabilities_entrypoints.md` 里补充了：
    - Optuna 真实 smoke 已验证；
    - research 产物路径；
    - 共享训练内核会留下 `models/models/*.zip` 与 `models/metadata/*.json`；
    - 但其语义仍是 `research_only + 非 current`。
- 完成标准：
  - 新人只看这几处就知道：
    - 三类能力在哪；
    - 谁能看；
    - 谁不能用；
    - 哪些是正式主链，哪些是 research/readonly。
- 当前结论：
  - 阶段 4 已满足完成标准，可标记为 `completed`。
- 回滚：
  - 文档回滚即可。

### 阶段 5：旧 HPO 残留降级与安全清理

- 状态：`completed`
- 目标：
  - 在消费者确认后，清理旧 HPO 残留。
- 本阶段必须先回答：
  - 谁还在消费；
  - 哪些只剩历史占位；
  - 哪些可降级；
  - 哪些可删除；
  - 删除后如何回滚。
- 预期输出：
  - `保留` 清单
  - `降级` 清单
  - `删除候选` 清单
  - 对应测试 / 文档同步修订
- 当前已钉实的残留命中面：
  - `app.py`
    - `--generate-strategy`
    - `--hpo-config`
      - 当前已从默认入口移除
  - `config/unified_config_v2.py`
    - `config/hpo_config.json` 仍被合并
  - `tests/unit/zservices/test_production_import_surface_guard.py`
    - 当前已改为只防 `optuna / quantstats` 误接正式主链
- 本轮已完成的阶段 5 子动作：
  - `app.py::start_strategy_generation` 已完成物理删除；
  - `tools/diagnostics/show_capability_status.py` 已能把旧入口识别为 `retired_entrypoint`；
  - `tests/unit/zservices/test_production_import_surface_guard.py` 已补 `optuna / quantstats` 主链防误接保护；
  - `tests/test_app_strategy_generation_entrypoint.py` 已新增旧入口退役测试。
  - `zcore/interfaces/i_strategy_service.py` 已移除零消费者历史参数 `hpo_trials_per_individual`；
  - `tests/unit/zservices/test_production_import_surface_guard.py` 已移除 `strategies.hyperparameter_optimizer` 历史 guard 占位。
- 当前最终决定：
  - `保留`
    - `config/hpo_config.json`：继续保留，当前只作为 Optuna research 参数空间来源
    - `已完成清理`
      - `app.py --generate-strategy / --hpo-config`：已从默认入口物理删除，不再保留退役兼容面
  - `删除候选`
    - 暂无；当前证据不足以支持继续删除
- 本阶段完成证据：
  - 已再次审计 `--generate-strategy`、`--hpo-config`、`config/hpo_config.json` 的当前命中面；
  - 已确认 `config/hpo_config.json` 的现实消费者只剩：
    - `config/unified_config_v2.py` 的统一配置合并面
    - `tools/run_optuna_research_once.py` 的 research-only 参数空间读取
  - 已完成配置侧低风险清理：
    - 项目默认 `config/hpo_config.json` 已删除 `strategy_to_optimize`、`env_config`、`action_discretization`、历史 `hpo_settings` 噪音字段，以及 `ppo_train_config.n_steps`
    - 当前默认只保留 `hpo_settings.direction` 与 `ppo_train_config.learning_rate / batch_size / n_epochs`
  - 已确认 `README.md`、`docs/howto/optional_capabilities_entrypoints.md`、`tools/diagnostics/show_capability_status.py`、`fix-new-1.md` 对旧 HPO 的最终读法一致；
  - 已通过 Docker/app 聚焦验证，证明状态工具与聚焦测试仍成立。
- 本阶段完成标准：
  - `show_capability_status.py`、`README.md`、`docs/howto/optional_capabilities_entrypoints.md`、`fix-new-1.md` 对旧 HPO 的描述一致；
  - 已明确记录旧 CLI 兼容面已从 `app.py` 删除；
  - 已明确记录 `config/hpo_config.json` 继续保留为 Optuna research 参数空间来源；
  - Docker/app 聚焦验证再次通过；
  - 以上条件当前均已满足，因此阶段 5 标记为 `completed`。
- 禁止项：
  - 未审计完直接删；
  - 只删代码不删文档；
  - 只删文档不删测试。
- 回滚：
  - 恢复被删除或降级文件；
  - 恢复对应测试与文档引用。

## 8. 当前推荐执行顺序

1. 本方案范围内的阶段工作已全部完成。
2. 若后续继续推进，优先考虑的是新目标，而不是回头重开阶段 5。
3. 最自然的后续方向：
   - 若要进一步清理旧 HPO，必须先发现新的真实消费者证据；
   - 若要增强 Pandera / Optuna / QuantStats，则应作为新阶段或新方案单独立项。

不建议再做的事：

- 不再新建 `share/capabilities/` runtime 平台；
- 不再新建独立大 UI；
- 不再为三类能力再写第二份总方案；
- 不把 research-only / readonly 能力包装成正式主链能力。

## 9. 当前残留风险

- 旧 HPO 当前仍保留的只剩：
  - 配置合并；
  - 当前已完成阶段 5 收口，并明确：
    - `app.py` CLI 暴露已删除；
    - 配置合并只保留为 Optuna research 参数空间来源；
    - 若未来没有新的真实消费者证据，不建议继续删除。
- `Pandera`、`Optuna`、`QuantStats` 的统一发现入口已经有了，但它只是**最小能力索引**，不能被误解为新的控制面或调度平台。
- Pandera 的运行时可用性仍是环境相关事实：
  - 当前 Docker/app 里 `dependency_available=true`；
  - 代码仍保留 no-op 降级保护，用于未来环境异常时避免误伤正式主链；
  - 新人或新 AI 仍不能只看 README 猜环境状态，必须优先跑 `show_capability_status.py` 复核。
- `Optuna` 当前虽已完成真实 smoke，但共享训练内核仍会留下全局 `models/models/*.zip` 与 `models/metadata/*.json` staging 存档；当前证据表明它们不会改 formal current，但阶段 5 之后仍值得继续评估是否要进一步隔离。

## 10. 一句话收口

- `Pandera` 负责“发现并统一报出来”；
- `Optuna` 负责“研究态自动找候选训练参数”；
- `QuantStats` 负责“只读增强报告”；
- 三者都必须保持：
  - 可插拔；
  - 可关闭；
  - 研究隔离或只读隔离；
  - 不污染正式主链。
- 当前 `/goal` 继续推进时，下一步应直接做：
  - **按当前证据，本方案已扩展纳入 LGBM Optuna 第一试点；后续若继续推进，应切换到新的增强目标。**
