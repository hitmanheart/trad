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

## 7. 未来维护规则

- **新增正式工具时必须补 4 件事**：
  - 在本文件登记；
  - 在对应 howto / 架构文档登记；
  - 补最小测试；
  - 给出 Docker 正式运行命令。
- **若工具退役**：
  - 必须在本文件标注“历史/冻结/退役”；
  - 不允许静默消失导致新人误判。
