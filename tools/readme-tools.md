# 文件路径：tools/readme-tools.md
# 文件名：readme-tools.md
# 文件职责：项目工具总目录（正式/诊断/运维/研究入口索引），帮助新人和 AI 快速找到正确工具，避免重复造轮子。

## 1. 我们想做什么

- 把 `tools/` 目录里长期可复用的工具，按"正式程度 + 用途类型"收口成一份统一索引。
- 让新人和 AI 先找到正确工具，再执行，而不是先写第二套脚本。

## 2. 为什么要做

- 同一个问题如果出现多套工具入口，最容易造成口径分裂。
- 对交易计划、离线评估、训练治理这种直接影响真钱判断的能力，入口越统一，越不容易把错误结论带到真实仓位决策里。

## 3. 怎么判断这份文档有没有用

- 新人只看 `README.md + tools/readme-tools.md`，就能知道：
  - 哪些工具是正式入口；
  - 哪些工具只是诊断/研究；
  - 新增工具应该登记到哪里；
  - 当前"单票仓位上限离线对照"应该用哪条命令。

## 4. 使用纪律

- **正式入口优先级**：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 对应主题 howto / 架构文档
  - `tools/readme-tools.md`
- **已收口归档入口**：
  - `docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md`：市场/板块环境输入主线收口归档，主要用于追溯边界、冻结项与历史来路。
  - `docs/architecture/COGNITIVE_LAYER_ENTRY_ARCHIVE.md`：认知层极短归档入口，主要用于新人 / AI 固定阅读顺序与边界说明。
  - `docs/architecture/RL_TRADER_MAINLINE_ARCHIVE.md`：4 个 trader 正式主脑切到 RL incumbent 的收口归档，主要用于追溯关键边界与历史来路。
  - `docs/architecture/PROFIT_PATH_DIAGNOSTICS_ARCHIVE.md`：赚钱链条诊断主线收口归档，主要用于追溯统一诊断层的关键边界、正式入口与冻结项。
  - `docs/archive/FIX_HUICE_1_ARCHIVE.md`：生产对齐回放外壳的设计来路与收口归档，主要用于追溯为什么没有把所有回测能力硬塞进同一个引擎。
- **新增正式工具**：
  - 必须先登记到本文件，再视需要补充 `README.md` 或主题 howto。
- **禁止事项**：
  - 不得为已有正式能力再新建第二套同语义工具；
  - 不得把研究脚本误写成正式入口；
  - 不得把宿主机直跑结果当作正式 Docker 验收结论。

### 4.1 工具治理前置筛选（新增）

- 在对 `tools/` 里的大文件做“瘦身 / 拆 helper / 下沉 service”之前，必须先回答一个更前置的问题：
  - 这个脚本是否仍是当前项目需要的工具？
  - 如果不是正式入口，它是否仍有明确的兼容、研究或诊断价值？
  - 如果这些价值都不成立，它是否应先进入退役候选，而不是继续投入治理成本？
- 默认治理顺序不是“看到大文件就拆”，而是：
  - 先判断是否仍需存在；
  - 再判断应保留为正式/兼容/研究诊断，还是进入退役候选；
  - 只有确认仍值得长期保留的脚本，才继续做结构治理。
- 人话：
  - 先清无用脚本，再治理有用脚本，避免把时间花在已经过时的临时探针、历史残留或零消费者脚本上。

### 4.2 `tools/` 脚本四分类口径

- **正式保留**
  - 已被 `README.md`、`docs/architecture/*`、`docs/howto/*` 或本文件明确点名为当前正式入口。
- **兼容保留**
  - 已不再是首选入口，但仍承担旧命令面、旧读板、旧调用方的兼容职责。
- **研究/诊断保留**
  - 不属于正式生产入口，但当前仍能回答研究、排查、只读诊断问题。
- **退役候选**
  - 不在 `README.md`、本文件、当前 howto / architecture 正式入口中；
  - 当前调用方接近清零；
  - 只在 `docs/archive/` 中出现，或根本没有当前入口文档；
  - 继续保留只会增加认知噪声和误用风险。

### 4.3 默认退役候选信号

- 命名为 `tmp_*.py` 的一次性探针/试验脚本；
- 文件或说明里带 `legacy / deprecated / archive / compat`，但当前文档没有写明“为什么还要保留”；
- 未登记到本文件、也未进入 `README.md` / 当前 howto / 当前架构文档的脚本；
- 只在 `docs/archive/*.md` 里作为历史证据出现的脚本。

### 4.4 退役前的最小只读审计

- 删除或正式标注退役前，至少先做 4 件事：
  - 检索 `README.md / docs/ / tools/readme-tools.md / tests/` 是否仍引用；
  - 检索是否被其他 `tools/`、UI、scheduler 或运行时产物读板消费；
  - 判断它属于正式、兼容、研究、诊断中的哪一类；
  - 写清楚“若删除，会不会损失当前正式或人工复核的回答能力”。
- 只读审计结论应优先落成：
  - `正式保留`
  - `兼容保留`
  - `研究/诊断保留`
  - `退役候选`
- 在没有完成上述只读审计前，不建议对疑似历史残留脚本继续做大规模重构。

### 4.5 `tmp_*.py` 首批退役候选清单（2026-06-18）

- 本轮只读审计范围：
  - `tools/` 下 18 个 `tmp_*.py`
  - 合计约 `5388` 行
- 审计结论：
  - 当前统一归类为 `退役候选`
  - 暂不删除；删除需单独确认
- 归类理由：
  - `README.md`、`docs/architecture/`、`docs/howto/`、本文件当前正式入口均未点名这些脚本
  - `tests/`、`zservices/`、`zui/`、`share/`、`zinfra/`、`zcore/`、其他 `tools/` 中未检出当前代码消费者
  - `runtime_data/`、`temp/` 中未检出基于脚本文件名的运行态引用
  - 其中 `15` 个脚本只在 `docs/archive/fix-celue-1-archive.md` 中作为历史研究证据出现
  - 另有 `3` 个 explorer 脚本连当前 archive 引用都没有，只剩文件自身头注释
- 当前判断：
  - 这批脚本的语义基本都是一次性 `probe / compare / shadow repair`
  - 它们不属于当前正式入口，也不是现行兼容层
  - 若后续确认 archive 已足够承接历史说明，优先进入删除确认批次，而不是继续做结构瘦身
- 首批退役候选文件：
  - `tmp_explorer_baseline_history_topk_replay_20260519.py`
  - `tmp_explorer_current_topk_formal_probe_20260519.py`
  - `tmp_explorer_topk_19d_value_probe_20260519.py`
  - `tmp_stable_candidate_generation_lite_18d_probe_20260520.py`
  - `tmp_stable_selector_boundary_feature_probe_20260520.py`
  - `tmp_stable_selector_boundary_rerank_v2_20260520.py`
  - `tmp_stable_selector_boundary_rerank_v3_20260520.py`
  - `tmp_stable_selector_shadow_repair_v1_20260520.py`
  - `tmp_stable_selector_transmission_probe_20260520.py`
  - `tmp_trend_candidate_generation_challenger_18d_probe_20260520.py`
  - `tmp_trend_normal_negative_window_profile_probe_20260520.py`
  - `tmp_trend_ranker_feature_priority_probe_20260520.py`
  - `tmp_trend_selector_propagation_probe_20260520.py`
  - `tmp_trend_selector_rank_mismatch_probe_20260520.py`
  - `tmp_trend_soft_gate_conditional_constraint_probe_20260520.py`
  - `tmp_trend_soft_gate_promote_preflight_20260520.py`
  - `tmp_trend_soft_gate_promote_scope_probe_20260520.py`
  - `tmp_trend_soft_gate_rebalance_probe_20260520.py`
- 删除前最后一问：
  - 若删除这些脚本，当前是否还会损失正式主链、当前诊断页或人工复核入口的回答能力？
  - 以本轮证据看：不会；损失的主要是历史阶段研究脚本原件，不是当前正式能力。

## 5. 工具分层

## 4.5 接口治理相关入口

- **总契约入口**
  - `docs/architecture/PROJECT_CONTRACTS.md`
    - 用途：查看四层接口当前正式口径
    - 重点小节：
      - `0.2 share/interfaces 与 share/types 当前正式口径`
      - `0.3 zservices/interfaces 当前正式口径`
      - `0.4 zinfra/interfaces 当前正式口径`
      - `0.5 zcore/interfaces 当前正式口径`
- **共享层速记**
  - `share/README-share-layer.md`
    - 用途：快速判断共享层接口/类型应该放哪、怎么复用、哪些已经退役
- **当前接口治理验证**
  - `tests/unit/test_share_interfaces_surface.py`
  - `tests/unit/test_zservices_interfaces_surface.py`
  - `tests/unit/test_zinfra_interfaces_surface.py`
  - `tests/unit/test_zcore_interfaces_surface.py`
    - 用途：防止历史空壳接口回流
- **统一导入自检**
  - `tools/pytest/testing/verify_imports_in_docker.sh`
    - 用途：在 Docker 内快速确认接口/类型收口后，正式导入链仍然正常
- **使用纪律**
  - 先看契约文档，再决定从哪层导入接口
  - 看到 `shim`（人话：只做兼容转发的小壳）时，不要把它当成新的正式标准继续扩张
  - 若准备新增接口文件，先全仓检索是否已有同语义正式入口

### 5.1 正式工具

- **定义**：
  - 会被新人、运维、AI 长期复用；
  - 直接生成正式证据、计划、训练或治理产物；
  - 应有对应 SSOT 文档或契约入口。

- **交易/评估/治理**
  - `tools/run_production_aligned_replay.py`
    - 用途：生产对齐回放统一外壳；对指定历史区间先检查计划覆盖，必要时复用正式计划主链补齐缺口，再按正式 `offline_eval` 语义做最新窗口或周度重放
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/production_aligned_replay_last.json`、`runtime_data/production_aligned_replay_history/`
    - 关键边界：
      - 默认不覆盖 `trading_plan_offline_eval_last.json`
      - `historical_artifacts_only`：只认已有历史计划工件
      - `rebuild_missing_artifacts`：只允许复用正式计划生成主链补缺口
      - `rebuild_all_with_current_incumbents`：整段区间都用今天最新正式主链重建，但会写入独立回放目录，不覆盖真实历史计划证据
      - 唯一运行态：`runtime_data/production_aligned_replay_runtime.json`
      - 互斥锁：`runtime_data/locks/production_aligned_replay.lock`
      - Web 入口：侧边栏 `生产对齐回放`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
  - `tools/refresh_bayes_evidence_closure.py`
    - 用途：Bayes 证据维护最小闭环正式入口（replay_weekly -> weekly_progress -> calibration -> posterior -> mode_policy）
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/weekly_evidence_progress_last.json`、`runtime_data/score_return_calibration_last.json`、`runtime_data/position_sizing_posterior_last.json`、`runtime_data/position_sizing_mode_policy_last.json`
    - 参考文档：`docs/howto/bayes_evidence_maintenance.md`
  - `tools/submit_position_sizing_mode_offline_compare_request.py`
    - 用途：`kelly_cap_only vs bayes_kelly` 正式离线对照请求入口
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/position_sizing_mode_offline_compare_batch_last.json`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
  - `tools/submit_max_position_size_offline_compare_request.py`
    - 用途：单票仓位上限 `0.10 / 0.15 / 0.20 / 0.25 / 0.30` 正式离线对照请求入口
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/max_position_size_offline_compare_batch_last.json`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
  - `tools/submit_exit_policy_offline_compare_request.py`
    - 用途：ExitPolicy 离线对照请求入口
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/exit_policy_offline_compare_batch_last.json`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
  - `tools/submit_phase0_offline_compare_request.py`
    - 用途：Phase0 组合持仓落地离线对照请求入口
    - 推荐容器：`scheduler_iofast`
    - 结果：对应 phase0 compare 产物
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
  - `tools/submit_trading_policy_tuning_batch_request.py`
    - 用途：交易策略调参批量证据入口
    - 推荐容器：`scheduler_iofast`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
  - `tools/submit_team_gate_long_window_compare_request.py`
    - 用途：Team Gate 长窗研究正式请求入口
    - 推荐容器：`scheduler_iofast`
    - 参考文档：`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`
  - `tools/run_light_formal_vs_raw_compare_standard.py`
    - 用途：`RAW 主脑 vs light formal 薄层` 的标准长窗 compare 包装入口；统一 sandbox 目录、compare 参数与 attribution 产物
    - 推荐容器：`scheduler_iofast`
    - 结果：
      - `temp/light_formal_vs_raw_compare/<start>_<end>_<label>/raw_intent_vs_formal_long_window_compare_last.json`
      - `temp/light_formal_vs_raw_compare/<start>_<end>_<label>/light_formal_vs_raw_compare_attribution_last.json`
    - 关键边界：
      - `--sandbox-parent` 只能写到 `temp/` 下
      - 若未显式传 `--bootstrap-current-incumbents-source`，标准入口会在本次 sandbox 启动时自动冻结一份 current incumbents 快照，避免长跑过程中继续读取 live registry
      - 自 `2026-06-11` 起，底层 `tools/run_raw_intent_vs_formal_long_window_compare.py` 省略该参数时也会自动冻结；但默认仍推荐走标准入口，减少手工参数和目录误用
      - 若旧 sandbox 续跑时缺少 `_launcher/current_incumbents_source.json` 或 `_frozen_incumbents/*`，工具会直接报错；不能再靠隐式 fallback 续跑，修复时需显式传 `--bootstrap-current-incumbents-source` 或直接新开 compare
      - 默认会打印本地冲突长跑提醒：`local_conflicts_warning scheduler_iofast_or_local_busy`
      - 若显式传 `--fail-on-local-conflicts`，发现 `run_optuna_research* / run_rl_training_from_schedule / sibling compare` 等冲突任务时会直接退出
      - 只服务隔离研究 compare，不得写回 `reports/trader_plans/`、`runtime_data/accounting/`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`

- **训练/训练验收**
  - `tools/run_rl_training_from_schedule.py`
    - 用途：RL 正式训练编排外壳
    - 推荐容器：`scheduler`
    - 当前正式版本：统一跟随 `share/contracts/model_version_contracts.py::RL_OBSERVATION_SCHEMA_VERSION_FORMAL`
    - 人话：现在正式 RL 主链默认已经是"当前统一正式版本"；具体值看版本总表，不要在这里重复背具体版本号。
    - 当前默认课程：`window_days=365`、`recent_adaptation_window_days=120`、`current_market_window_days=60`
    - 参考文档：`docs/architecture/RL_MAINLINE_GUIDE.md`
- `tools/run_rl_manual_compat_training.py`
- 兼容旧入口：`tools/run_rl_high_budget_training.py`
  - 内部运行时脚手架：`tools/rl_manual_compat_runtime_helpers.py`（只承载报告/进度/回执 helper，不是第二入口）
    - 用途：手工正式训练兼容外壳（兼容文件名仍为 `high_budget`）
    - 当前默认口径：
        - `stage1_timesteps=1000000`
        - `stage2_timesteps=400000`
        - `formal_repeat_runs=1`
        - 默认 `disable_incumbent_continue=true`（人话：默认从 0 起训，不续旧冠军）
        - 默认 `disable_shadow_reset=true`
    - 推荐容器：`scheduler_iofast`
    - 当前正式版本：统一跟随 `share/contracts/model_version_contracts.py::RL_OBSERVATION_SCHEMA_VERSION_FORMAL`
    - 当前说明：脚本名和部分汇总文件沿用 `high_budget` 只是兼容旧读板；业务语义已经收口为"手工正式训练兼容外壳"，不代表第二条正式训练主链
  - `tools/show_rl_training_batch_summary.py`
    - 用途：训练批量结果读板
    - 推荐容器：`scheduler_iofast`
  - `tools/show_stock_selection_quality_summary.py`
    - 用途：查看最新 `ICIR / 选股质量` 摘要（只读，不重算）
    - 推荐容器：`app` 或 `scheduler_iofast`
    - 结果：读取 `runtime_data/stock_selection_quality_last.json`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
  - `tools/build_stock_selection_quality_snapshot.py`
    - 用途：统一生成 `ICIR / 选股质量` 快照（live 候选历史 / 训练域全特征）
    - 推荐容器：
      - `candidate_history_live`：`scheduler_iofast`
      - `training_manifest`：先 `snapshotter` 刷快照，再 `scheduler_iofast`
    - 结果：`runtime_data/stock_selection_quality_last.json`、`runtime_data/stock_selection_quality_history/`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
  - `tools/run_stock_selector_quality_repair.py`
    - 用途：把 `profitability_gate + ICIR + factor_governance + selector 训练/adopt` 串成一条"发现弱 -> 定位弱组 -> 重训 -> adopt"的修复编排入口
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/stock_selector_quality_repair_last.json`、`runtime_data/stock_selector_quality_repair_history/`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
    - 当前新增：
      - 支持 `--retrain-exclude-feature-groups/--retrain-exclude-features`，用于 one-out / shrink 对照重训；
      - 支持 `--retrain-new-feature-coverage-gate-mode`：
        - `repair_soft_drop`：修复实验默认值；若活跃新增因子当前全空，会自动剔除并留痕，避免整个实验被正式硬门提前卡死；
        - `strict`：沿用正式硬门。
    - 使用纪律：
      - 修复实验默认走 `repair_soft_drop`；
      - 正式 adopt 前，仍必须回到正式证据判断，不能因为实验能跑就直接上真钱版本。

- **选股/模型**
  - `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
    - 用途：LGBM 正式训练入口
    - 推荐容器：`scheduler`
    - 当前正式版本：`feature_set_version=stock_selection_features_v6_sector_top3`
    - 人话：现在正式 LGBM 主链默认已经是 `v6_sector_top3`，旧 `v5` 只保留给历史模型解释/兼容，不再是正式默认训练特征。
    - 当前新增：
      - 支持 `--exclude-feature-groups/--exclude-features`，用于弱组 one-out / shrink 对照；默认不传时，仍是正式主链完整特征集。
      - 支持 `--new-feature-coverage-gate-mode`：
        - `strict`：正式默认值；
        - `repair_soft_drop`：只建议给修复实验/诊断使用，不建议直接当正式训练验收口径。
  - `tools/adopt_stock_selector_lgbm_candidate.py`
    - 用途：LGBM 候选采纳入口

- **备份/恢复**
  - `tools/create_backup_v2.py`
    - 用途：项目备份正式入口
    - 当前正式命令：`docker compose exec -T app sh -lc "cd /app && python tools/create_backup_v2.py"`
    - 轻量命令：`docker compose exec -T app sh -lc "cd /app && python tools/create_backup_v2.py --code-only"`
    - 当前正式口径：无参数默认就是"完整备份"（代码 + 关键模型 + `.env`）
    - 参考文档：`docs/backup_restore.md`

### 5.2 诊断工具

- **定义**：
  - 只读检查、可观测性、索引构建；
  - 不作为正式交易决策入口。

- **代表工具**
  - `tools/checks/check_unified_download_dry_run.py`
    - 用途：对统一数据下载入口做最小 dry-run 检查，只分析 stock / index_daily 缺口，不触发真实下载
    - 推荐容器：`scheduler_iofast`
    - 推荐命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/checks/check_unified_download_dry_run.py"`
    - 关键边界：只读检查，不写正式数据、不刷新 latest/history、不替代正式下载任务
  - `tools/diagnostics/formal_fallback_inventory.py`
    - 用途：只读生成当前正式生产链仍需关注的 fallback / 降级面清单，聚焦保护性 fail-closed、fail-fast 和当前纪元弱证据读法
    - 推荐容器：`app`
    - 结果：`runtime_data/formal_fallback_inventory_last.json`、`runtime_data/formal_fallback_inventory_history/`
    - 关键边界：只写诊断报告，不改交易计划、账户、订单、仓位、selector、RL 模型或正式 latest/manifest
  - `tools/diagnostics/build_market_env_validation.py`
    - 用途：生成 `MarketEnv` 验证闭环报告，回答"当前大盘环境判断到底准不准、哪里偏、是否存在多指数分歧"
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/market_env_validation_last.json`、`runtime_data/market_env_validation_history/`
    - 周评审聚合：`runtime_data/weekly_governance_review_last.json -> results.market_env_validation`
    - 候选验证：支持 `--pointer-path runtime_data/test/market_env_daily_facts_last__v5.json --no-write`
    - 参考文档：`docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md`、`README.md`
  - `tools/diagnostics/build_sector_env_validation.py`
    - 用途：生成 `SectorEnv` 验证闭环报告，回答"板块环境 facts 有没有基础分层价值、当前 member 快照是不是近似窗口、能不能当治理级正式引用"
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/sector_env_validation_last.json`、`runtime_data/sector_env_validation_history/`
    - 周评审聚合：`runtime_data/weekly_governance_review_last.json -> results.sector_env_validation`
    - 参考文档：`docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md`、`README.md`
  - `tools/diagnostics/build_weekly_s1_s3_readonly_probe.py`
    - 用途：临时诊断 `market_breadth_daily_last`、`sector_env_validation_last`、`trading_plan_brief_last` 与旧 weekly 是否对齐；默认继续看 `trading_plan_brief_last.json`
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/tmp/weekly_s1_s3_readonly_probe_last.json`、`runtime_data/tmp/weekly_s1_s3_readonly_probe_history/`
    - 关键边界：暂停推进为正式消费者；不接 `review_case_pack` 或 UI 长期入口；不调用 `weekly_governance_review`，不刷新 `trading_policy_tuning / position_sizing / walk_forward / alerts`，不改订单、仓位、权重、selector 或 RL
  - `tools/diagnostics/archive_sector_snapshot_once.py`
    - 用途：手工归档一次最新 `ths_index / ths_member` 快照，防止未来继续扩大板块成员历史证据缺口
    - 推荐容器：`scheduler_iofast`
    - 结果：在 `trad_data/unified/raw/sector/ths_index/`、`trad_data/unified/raw/sector/ths_member/` 新增当天版本快照
    - 重要边界：只归档"当前快照"，不伪造旧历史
  - `tools/diagnostics/build_market_env_rootcause_report.py`
    - 用途：生成 `MarketEnv V2 vs V4` 根因诊断报告，回答"为什么 V4 没赢、问题更像指标、映射、模型还是特征噪音"
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/market_env_rootcause_last.json`、`runtime_data/market_env_rootcause_history/`
    - 参考文档：`README.md`
  - `zservices/market_env/training_runtime.py::run_scheduled_market_env_training_job`
    - 用途：`MarketEnv` 正式与候选 profile 共用训练入口
    - 当前正式主线：默认 active profile 已是 `index_core_v5`
    - 正式用法：
      - 推荐命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -c \"from zservices.market_env.training_runtime import run_scheduled_market_env_training_job; import json; print(json.dumps(run_scheduled_market_env_training_job(window_days=730, index_universe=['000300.SH','000905.SH','000001.SH','000852.SH'], trigger_source='formal_index_core_v5'), ensure_ascii=False, indent=2))\""`
    - 候选用法：
      - `extra_metadata["model_feature_profile"]`：指定 `index_core_v2 / index_core_v3 / index_core_v4 / index_core_v5`
      - `extra_metadata["market_env_daily_facts_pointer_path"]`：指定候选 daily facts 独立 pointer
      - 推荐命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -c \"from zservices.market_env.training_runtime import run_scheduled_market_env_training_job; import json; print(json.dumps(run_scheduled_market_env_training_job(window_days=730, index_universe=['000300.SH','000905.SH','000001.SH','000852.SH'], trigger_source='candidate_index_core_v5', extra_metadata={'model_feature_profile':'index_core_v5','market_env_daily_facts_pointer_path':'runtime_data/test/market_env_daily_facts_last__v5.json'}), ensure_ascii=False, indent=2))\""`
    - 纪律：禁止为了候选 profile 再新写第二套训练脚本
  - `tools/diagnostics/build_evaluation_asset_manifest.py`
    - 用途：统一评价/解释/长期记忆入口地图
  - `tools/diagnostics/build_profit_path_diagnostics.py`
    - 用途：生成"赚钱链条诊断"只读快照，回答 team 是否真增益、哪一层在吃利润、seat 是否挤占 trader 机会
  - `tools/diagnostics/build_fix_jiaqiang_stage1_rootcause_review.py`
    - 用途：生成 RL 职责迁移阶段 1 根因前置复核报告；只读汇总 `stock_selection_quality / rl_training_homogeneity / offline_eval / promotion_evidence / profit_path_diagnostics / posterior / seat_budget`，不重训、不 adopt、不改正式 latest 以外的策略行为
    - 推荐容器：`app`
    - 结果：`runtime_data/profit_path_diagnostics_last.json`、`runtime_data/profit_path_diagnostics_history/`
    - 关键边界：
      - 只复用正式 `offline_eval / promotion_evidence / reports/trader_plans / production_aligned_replay / team_gate_long_window_compare`
      - `equal_weight_committee` 若没有研究对照器，只能显式显示缺失
      - 没有真实执行事实时，只能显示 `missing_execution_fact`
  - `tools/diagnostics/build_context_hub_manifest.py`
    - 用途：训练 / paper / review / 治理 / 账户 / 市场 的统一资产目录
  - `tools/diagnostics/build_cognitive_asset_manifest.py`
    - 用途：认知资产索引
  - `tools/diagnostics/build_cloud_review_payload.py`
    - 用途：云端 AI 输入打包
  - `tools/diagnostics/materialize_cloud_review_result.py`
    - 用途：云端 AI 返回结果本地落盘
  - `tools/diagnostics/build_rl_attribution.py`
    - 用途：生成 RL 归因只读摘要，先回答更像上游选股、执行、治理还是市场环境在拖累结果
  - `tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py`
    - 用途：生成 RL Step D candidate lane 隔离证据包，只读汇总 `effective_scores` Step C 复核、`effective_scores_rank_based` 替代来源、historical replay 与 `ranked_symbols` 前置阻断
    - 推荐容器：`app`
    - 结果：`runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json`、`runtime_data/tmp/rl_step_d_candidate_lane_evidence_history/`
    - 关键边界：只读证据包，不新增第二审批卡，不覆盖 formal latest，不允许删除 `effective_scores / ranked_symbols`，不允许改订单、仓位、reward、observation、action_space 或 RL training label

### 5.3 运维工具

- **定义**：
  - 用于备份、恢复、数据修补、迁移；
  - 不直接承担正式交易结论输出。

- **代表工具**
  - `tools/show_tmp_storage_summary.py`
    - 用途：只读查看容器本地 `/tmp` 快层占盘概况，按一级/二级目录输出大小和文件数
    - 推荐容器：`scheduler_iofast`
    - 典型场景：
      - 判断 selector shared build / RL prepared cache / compare off-eval cache 有没有把快层吃满
      - 快速发现"哪类临时业务正在占盘"，避免误把正式证据目录当缓存删掉
    - 推荐命令：
      - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/show_tmp_storage_summary.py --tmp-root /tmp --max-depth 2"`
  - `tools/cleanup_tmp_storage.py`
    - 用途：对白名单目录下的 `/tmp` 临时缓存做轻量清理；默认 `dry-run`，只有显式 `--apply` 才实际删除
    - 推荐容器：`scheduler_iofast`
    - 当前边界：
      - 只清理一级白名单目录下的二级子目录
      - 不碰未知目录
      - 不碰正式 `last/history/batch/manifest` 证据
    - 推荐命令：
      - 先预演：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/cleanup_tmp_storage.py --tmp-root /tmp"`
      - 再执行：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/cleanup_tmp_storage.py --tmp-root /tmp --apply"`
    - 使用纪律：
      - 先看 dry-run 回执，再决定是否 `--apply`
      - 这条工具只管"可重建临时缓存"，不是正式结果清理器
  - `tools/create_backup_v2.py`
  - `tools/backfill_trader_plans.py`
    - 用途：用正式计划主链补齐缺失 trader plan 历史工件
    - 关键边界：只补缺口，不覆盖既有历史计划
  - `tools/backfill_weekly_offline_eval_history.py`
  - `tools/replay_weekly_offline_eval_history.py`
  - `tools/replay_weekly_stock_selection_history.py`

### 5.4 研究工具

- **定义**：
  - 用于实验、低频研究、人工诊断；
  - 不能直接当正式默认入口。

- **代表工具**
  - `tools/build_sector_moneyflow_feature_research.py`
    - 用途：用 `ICIR` 同口径统计，研究板块资金流候选字段是否值得继续进入更重的离线验证
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/sector_moneyflow_feature_research_last.json`、`runtime_data/sector_moneyflow_feature_research_history/`
    - 关键边界：
      - 只做 `research-only` 初筛；
      - 不能替代 `offline_eval / RL`；
      - 主要回答"字段有没有信号、是不是空壳、是不是和已有字段高度重复"。
  - `tools/run_rl_shadow_reset_diagnostic.py`
  - `tools/run_market12_factor_probe.py`

## 6. 当前重点工具：单票仓位上限离线对照

- **工具名**：`tools/submit_max_position_size_offline_compare_request.py`
- **用途**：
  - 比较单票仓位上限从 `0.10` 提到 `0.15 / 0.20 / 0.25 / 0.30` 后，
    对收益、回撤、换手、交易次数的系统级影响。
- **推荐命令**：
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/submit_max_position_size_offline_compare_request.py --window-ends-file runtime_data/window_ends_position_sizing_52.txt --position-sizes 0.10 0.15 0.20 0.25 0.30 --position-sizing-mode-requested auto --apply-mode enforce --resume --continue-on-error"`
- **统一结果位置**：
  - `runtime_data/max_position_size_offline_compare_batch_last.json`
  - `runtime_data/max_position_size_offline_compare_batch_history/`
  - `runtime_data/max_position_size_offline_compare_history/`
- **推荐查看项**：
  - `summary.by_position_size`
  - `leaderboards`
  - `items`

## 6.5 当前重点工具：ICIR / 选股质量生成与查看

- **工具名**：`tools/build_stock_selection_quality_snapshot.py`
- **用途**：
  - 正式生成 `ICIR` 结果快照；
  - 支持两种来源：
    - `candidate_history_live`：最快，回答"线上候选排序最近有没有用"
    - `training_manifest`：更完整，回答"训练域全特征里哪组特征更有解释力"
- **推荐命令**：
  - live 快照（推荐起步）：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_snapshot.py --source candidate_history_live"`
  - 训练域全特征快照：
    - 先刷快照卷：`docker compose run --rm -T snapshotter sh -lc "cd /app && python tools/trad_data_unified_snapshot_refresh.py --force"`
    - 再生成：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_snapshot.py --source training_manifest"`
  - 若只想保留历史、不覆盖 latest：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_snapshot.py --source training_manifest --history-only"`
- **查看命令**：
  - `docker compose exec -T app sh -lc "cd /app && python tools/show_stock_selection_quality_summary.py"`
  - 只看某个 trader：`docker compose exec -T app sh -lc "cd /app && python tools/show_stock_selection_quality_summary.py --trader stable"`
- **统一结果位置**：
  - `runtime_data/stock_selection_quality_last.json`
  - `runtime_data/stock_selection_quality_history/`
  - `runtime_data/stock_selection_quality_weekly_rollup_last.json`
  - `runtime_data/stock_selection_quality_weekly_rollup_history/`
  - `runtime_data/stock_selection_quality_regime_slice_last.json`
  - `runtime_data/stock_selection_quality_regime_slice_history/`
  - `runtime_data/stock_selection_factor_governance_last.json`
  - `runtime_data/stock_selection_factor_governance_history/`
- **推荐查看项**：
  - `rank_ic_mean / ic_ir`
  - `decile spread`
  - `topk_avg_return / q10_return / max_loss`
  - 长周期补充：`60d rank_ic / decile spread / topk`
  - `feature_group_ic`（仅 training_manifest 全特征来源可用）
  - 周度补充：`real_weekly` 与 `replay_weekly` 分开展示的 `4/12/24` 周窗口汇总
- **边界提醒**：
  - 正式口径支持 `5d / 10d / 20d / 60d`，但 latest 若来自 `candidate_history_live`，最近一版可能暂时缺少 `60d`；这通常表示未来收益窗口还没走满、`sample_days` 不足，不表示 `60d` 被废弃。
  - `candidate_history_live` 主要回答"最近线上候选排序有没有用"；`training_manifest` 主要回答"训练域全特征里哪组特征更有解释力"。
  - `candidate_history_live` 没有 `feature_group_ic` 往往是正常边界，因为它通常没有完整特征矩阵；若要看特征组解释，应主动改跑 `training_manifest`。
- **什么时候应主动使用**：
  - 改了 `LGBM` 因子、标签、持有期
  - 怀疑 `RL` 表现下滑，但还不能确定问题在上游还是下游
  - 要做因子保留/删除/候选晋级判断
  - 要看"什么市场环境下上游排序更灵"
- **新人 / 新 AI 提醒**：
  - 先问自己：这次是不是在改"怎么选股"
  - 如果是，就优先先看或先跑 `ICIR`，不要直接跳到正式回测或 RL 训练

- **工具名**：`tools/build_stock_selection_quality_weekly_rollup.py`
- **用途**：
  - 基于 `stock_selection_quality_history` 生成周度汇总；
  - 区分真实周度与回放/训练周度，帮助更快积累长期稳定性证据。
- **推荐命令**：
  - `docker compose exec -T app sh -lc "cd /app && python tools/build_stock_selection_quality_weekly_rollup.py"`
- **统一结果位置**：
  - `runtime_data/stock_selection_quality_weekly_rollup_last.json`
  - `runtime_data/stock_selection_quality_weekly_rollup_history/`
- `build_stock_selection_quality_regime_slice.py`
  - 用途：生成 ICIR 市场环境切片，回答"什么盘面里上游排序更灵"
  - 推荐容器：`scheduler_iofast`
  - 推荐命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_regime_slice.py"`
  - 产物：`runtime_data/stock_selection_quality_regime_slice_last.json`

## 6.6 当前重点工具：板块资金流候选字段 ICIR 初筛

- **工具名**：`tools/build_sector_moneyflow_feature_research.py`
- **用途**：
  - 对"旧 4 个退役/弱字段"和"2 类新候选资金字段（行业/概念共 4 列 concrete 字段）"做统一研究；
  - 用 `ICIR` 同口径指标做第一层筛选，尽量少把垃圾字段送进更慢、更贵的正式回测/RL 对照。
- **当前正式主链口径**：
  - `LGBM` 当前正式特征版本：`stock_selection_features_v6_sector_top3`
  - `RL` 当前正式 observation 版本：见 `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - 旧 4 个字段 `industry_net_amount_rate / concept_net_amount_rate / industry_moneyflow_strength / concept_moneyflow_strength` 已退出正式主链，只保留在历史兼容/研究对照层。
- **推荐命令**：
  - 最新研究：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_sector_moneyflow_feature_research.py"`
  - 截止某天：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_sector_moneyflow_feature_research.py --as-of-date 2026-04-06"`
  - 只保留历史：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_sector_moneyflow_feature_research.py --history-only"`
- **统一结果位置**：
  - `runtime_data/sector_moneyflow_feature_research_last.json`
  - `runtime_data/sector_moneyflow_feature_research_history/`
- **什么时候必须跑**：
  - 新增或替换板块资金流相关字段后，必须跑一次
  - 上游板块 raw 数据补历史、修字段口径、修映射逻辑后，必须跑一次
  - 人话：只要"字段变了"或"字段背后的原始数据事实变了"，都不能直接信旧结论
- **推荐查看项**：
  - `features.*.screening.status`
  - `features.*.quality.horizons.*.rank_ic_mean / ic_ir`
  - `features.*.quality.horizons.*.decile_spread`
  - `features.*.quality.horizons.*.topk_q10_return / topk_max_loss`
  - `redundancy_spearman`
- **新人 / 新 AI 提醒**：
  - 当你准备改板块字段、替换候选字段、回填板块资金流 raw、修 moneyflow 派生逻辑时，默认要先想到这条工具
  - 若没跑这条工具，就不要直接宣称"新字段更好"或"旧字段已经修好"
- **重要边界**：
  - `ICIR` 在这里是"研究筛选器"，不是"正式赚钱结论"；
  - 通过初筛后，仍应进入后续离线对照或 RL 研究，不允许直接晋级正式主链。
- `build_stock_selection_factor_governance.py`
  - 用途：生成 ICIR 因子治理只读层，回答"哪些特征组近期更值得继续观察"
  - 推荐容器：`scheduler_iofast`
  - 推荐命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_factor_governance.py"`
  - 产物：`runtime_data/stock_selection_factor_governance_last.json`

## 7. 未来维护规则

- **新增正式工具时必须补 4 件事**：
  - 在本文件登记；
  - 在对应 howto / 架构文档登记；
  - 补最小测试；
  - 给出 Docker 正式运行命令。
- **若工具退役**：
  - 必须在本文件标注"历史/冻结/退役"；
  - 不允许静默消失导致新人误判。
  - 若只是候选退役、尚未确认删除，至少先标注为“退役候选 / 历史探针 / 冻结保留”，避免后续继续被当成当前正式能力治理。
