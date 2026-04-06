# 文件路径：tools/readme-tools.md
# 文件名：readme-tools.md
# 文件职责：项目工具总目录（正式/诊断/运维/研究入口索引），帮助新人和 AI 快速找到正确工具，避免重复造轮子。

## 1. 我们想做什么

- 把 `tools/` 目录里长期可复用的工具，按“正式程度 + 用途类型”收口成一份统一索引。
- 让新人和 AI 先找到正确工具，再执行，而不是先写第二套脚本。

## 2. 为什么要做

- 同一个问题如果出现多套工具入口，最容易造成口径分裂。
- 对交易计划、离线评估、训练治理这种直接影响真钱判断的能力，入口越统一，越不容易把错误结论带到真实仓位决策里。

## 3. 怎么判断这份文档有没有用

- 新人只看 `README.md + tools/readme-tools.md`，就能知道：
  - 哪些工具是正式入口；
  - 哪些工具只是诊断/研究；
  - 新增工具应该登记到哪里；
  - 当前“单票仓位上限离线对照”应该用哪条命令。

## 4. 使用纪律

- **正式入口优先级**：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 对应主题 howto / 架构文档
  - `tools/readme-tools.md`
- **已收口归档入口**：
  - `docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md`：市场/板块环境输入主线收口归档，主要用于追溯边界、冻结项与历史来路。
  - `docs/architecture/COGNITIVE_LAYER_ENTRY_ARCHIVE.md`：认知层极短归档入口，主要用于新人 / AI 固定阅读顺序与边界说明。
- **新增正式工具**：
  - 必须先登记到本文件，再视需要补充 `README.md` 或主题 howto。
- **禁止事项**：
  - 不得为已有正式能力再新建第二套同语义工具；
  - 不得把研究脚本误写成正式入口；
  - 不得把宿主机直跑结果当作正式 Docker 验收结论。

## 5. 工具分层

### 5.1 正式工具

- **定义**：
  - 会被新人、运维、AI 长期复用；
  - 直接生成正式证据、计划、训练或治理产物；
  - 应有对应 SSOT 文档或契约入口。

- **交易/评估/治理**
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

- **训练/训练验收**
  - `tools/run_rl_training_from_schedule.py`
    - 用途：RL 正式训练编排外壳
    - 推荐容器：`scheduler`
    - 参考文档：`docs/architecture/RL_MAINLINE_GUIDE.md`
  - `tools/run_rl_high_budget_training.py`
    - 用途：高预算 RL 正式训练/验证入口
    - 推荐容器：`scheduler_iofast`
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

- **选股/模型**
  - `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
    - 用途：LGBM 正式训练入口
    - 推荐容器：`scheduler`
  - `tools/adopt_stock_selector_lgbm_candidate.py`
    - 用途：LGBM 候选采纳入口

- **备份/恢复**
  - `tools/create_backup_v2.py`
    - 用途：项目备份正式入口
    - 参考文档：`docs/backup_restore.md`

### 5.2 诊断工具

- **定义**：
  - 只读检查、可观测性、索引构建；
  - 不作为正式交易决策入口。

- **代表工具**
  - `tools/diagnostics/build_market_env_validation.py`
    - 用途：生成 `MarketEnv` 验证闭环报告，回答“当前大盘环境判断到底准不准、哪里偏、是否存在多指数分歧”
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/market_env_validation_last.json`、`runtime_data/market_env_validation_history/`
    - 周评审聚合：`runtime_data/weekly_governance_review_last.json -> results.market_env_validation`
    - 候选验证：支持 `--pointer-path runtime_data/test/market_env_daily_facts_last__v5.json --no-write`
    - 参考文档：`fix-marketenv-gpt.md`、`README.md`
  - `tools/diagnostics/build_market_env_rootcause_report.py`
    - 用途：生成 `MarketEnv V2 vs V4` 根因诊断报告，回答“为什么 V4 没赢、问题更像指标、映射、模型还是特征噪音”
    - 推荐容器：`scheduler_iofast`
    - 结果：`runtime_data/market_env_rootcause_last.json`、`runtime_data/market_env_rootcause_history/`
    - 参考文档：`fix-huanjing.md`、`README.md`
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

### 5.3 运维工具

- **定义**：
  - 用于备份、恢复、数据修补、迁移；
  - 不直接承担正式交易结论输出。

- **代表工具**
  - `tools/create_backup_v2.py`
  - `tools/backfill_weekly_offline_eval_history.py`
  - `tools/replay_weekly_offline_eval_history.py`
  - `tools/replay_weekly_stock_selection_history.py`

### 5.4 研究工具

- **定义**：
  - 用于实验、低频研究、人工诊断；
  - 不能直接当正式默认入口。

- **代表工具**
  - `tools/run_rl_shadow_reset_diagnostic.py`
  - `tools/run_market12_factor_probe.py`
  - `tools/experimental/*`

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
    - `candidate_history_live`：最快，回答“线上候选排序最近有没有用”
    - `training_manifest`：更完整，回答“训练域全特征里哪组特征更有解释力”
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
  - 用途：生成 ICIR 市场环境切片，回答“什么盘面里上游排序更灵”
  - 推荐容器：`scheduler_iofast`
  - 推荐命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_regime_slice.py"`
  - 产物：`runtime_data/stock_selection_quality_regime_slice_last.json`
- `build_stock_selection_factor_governance.py`
  - 用途：生成 ICIR 因子治理只读层，回答“哪些特征组近期更值得继续观察”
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
  - 必须在本文件标注“历史/冻结/退役”；
  - 不允许静默消失导致新人误判。
