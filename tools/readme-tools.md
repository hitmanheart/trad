# 文件路径：tools/readme-tools.md
# 文件名：readme-tools.md
# 文件职责：项目工具总目录（正式/诊断/运维/研究入口索引），帮助新人和 AI 快速找到正确工具，避免重复造轮子。

## 1. 我们想做什么

- 把 `tools/` 目录里长期可复用的工具，按"正式程度 + 用途类型"收口成一份统一索引。
- 让新人和 AI 先找到正确工具，再执行，而不是先写第二套脚本。
- 机器可验证的 canonical 入口、阅读顺序和正式/研究根目录见 `tools/repo_governance_index.json`；只读检查使用 `tools/check_repo_governance.py`。
  - 检查器会拒绝不存在的入口、绝对路径、路径越界（含 `..`）以及指向仓库外的符号链接；`invalid_paths` 表示索引路径本身不安全。

## 1.1 新人先看这一页

日常不需要浏览整个 `tools/` 目录，只按任务选择下面一条主入口：

| 任务 | 首选入口 | 结果边界 |
| --- | --- | --- |
| 启动正式服务 | `docker compose`、`zservices/jobs/data_update_scheduler/__main__.py` | 正式运行链 |
| 生成/查看 AI 业务轨计划 | `tools/run_ai_trading_decision_shadow.py`、`tools/run_ai_trading_decision_exchange.py` | `ai_trading/runtime/`；当前发布边界为 research-only，R 轨是生产 F_RAW 只读投影，A 轨独立维护账户/持仓事实 |
| 选股质量或 RL 研究 | `tools/build_stock_selection_quality_snapshot.py`、`tools/run_rl_manual_compat_training.py` | registry/manifest 约束的研究或正式训练 |
| 只读诊断与治理 | `tools/diagnostics/show_capability_status.py`、`tools/diagnostics/weekly_governance_review.py` | 只读报告，不改变正式状态 |

`run_ai_trading_decision_shadow.py` 是 Windows host runner 的机器接口：stdout 只保留一份 JSON 结果，初始化和业务诊断写入 stderr；不要在 CLI 中把日志重新输出到 stdout。

其余脚本只有在上述入口明确指向时才使用；文件名含 `legacy`、`compat`、`once` 或 `manual` 不代表可以删除，必须先核对消费者。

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
- **新增正式工具**：
  - 必须先登记到本文件，再视需要补充 `README.md` 或主题 howto。
- **禁止事项**：
  - 不得为已有正式能力再新建第二套同语义工具；
  - 不得把研究脚本误写成正式入口；
  - 不得把宿主机直跑结果当作正式 Docker 验收结论。

### 4.1 工具治理前置筛选

- 治理大脚本前先判断“是否仍需存在”，再决定保留为正式、兼容、研究/诊断，还是进入退役候选。
- 只有确认仍值得长期保留的脚本，才继续做瘦身、拆 helper 或下沉 service。
- 退役前必须完成只读审计：引用方、当前消费者、分类、删除后是否损失当前回答能力。

### 4.2 `tools/` 脚本四分类口径

- **正式保留**：当前正式入口或长期复用工具。
- **兼容保留**：旧命令面、旧读板或旧调用方仍需要。
- **研究/诊断保留**：只读研究、排查、诊断仍有当前价值。
- **退役候选**：无当前入口、无当前消费者，或只剩历史证据价值。

### 4.3 退役治理状态

- 一次性探针/试验脚本和旧检查脚本的删除、复核证据、防回流测试与回滚说明，统一看 `docs/tech_debt/tool_script_thinning.md`。
- 本文件只保留工具目录当前读法，不展开删除流水和脚本清单，避免工具索引重新变成长审计报告。

## 5. 工具分层

### 5.0 接口治理相关入口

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
  - `tools/pytest/testing/verify_all_fixes.sh` 已弃用，运行时退出 2。导入契约沿用 CI 的 `lint-imports --config pyproject.toml`。
- **本地开发检查**
  - `tools/dev/dev.sh` 已停用并保留原路径，运行时退出 2，并打印现行 Docker 检查命令。完整质量检查步骤见 `.github/workflows/ci.yml`。
  - `tools/pytest/testing/run_pytest.py` 已停用并保留原路径，运行时退出 2。定向测试请在仓库根目录运行 `docker compose exec -T app python -m pytest <测试路径>`。
- **核心类型权威检查**
  - `tools/checks/check_type_authority.py`
    - 用途：确认核心类型的正式权威路径，并显式列出不得扩展的历史兼容定义
    - 当前权威：`ValidationResult` → `share/types/validation_types.py`；`DataContract` → `zcore/kernel/contracts.py`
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
      - 旧全局 offline-eval writer 已退役；只写本次 runtime channel 的隔离报告。服务内部显式 `write_last=False / write_history=False` 是防止共享 evaluator 写回旧全局根的安全边界，不是待删除兼容开关
      - `historical_artifacts_only`：只认已有历史计划工件
      - `rebuild_missing_artifacts`：只允许复用正式计划生成主链补缺口
      - `rebuild_all_with_current_incumbents`：整段区间都用今天最新正式主链重建，但会写入独立回放目录，不覆盖真实历史计划证据
      - 唯一运行态：`runtime_data/production_aligned_replay_runtime.json`
      - 互斥锁：`runtime_data/locks/production_aligned_replay.lock`
      - Web 入口：侧边栏 `生产对齐回放`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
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
    - 必填：`--offline-eval-history-dir`，必须指向显式隔离 replay history；旧全局、正式计划和正式 accounting 根会被拒绝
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
  - `tools/run_fair25d_local_intent_shadow_attribution.py`
    - 用途：基于一份已经完成的 fair25d replay，生成独立本地学习意图影子与 `formal` 的同源行为观察。
    - 推荐容器：`app`；它不重新训练、不重放 formal 计划，也不读取 live registry。
    - 结果：用户指定的 `temp/<run_id>/fair25d_local_intent_shadow_attribution_last.json`
    - 关键边界：
      - 必须显式传 `--fair25d-replay-report`；缺少 25 个冻结计划日、20 万连续账户 seed、selector/RL 指纹或有效 offline_eval 时拒绝生成。
      - formal 指标直接引用该 fair25d offline_eval，必须可与交易计划页逐项核对。
      - `local_intent_shadow` 不是 RL RAW，也不是下游损耗证据，不能用于冠军晋级、资金权重或正式收益结论。
      - `--sandbox-root` 只能写到 `temp/` 下；不得写回 `reports/trader_plans/`、`runtime_data/accounting/`。
    - 参考文档：`docs/howto/evaluation_entrypoints.md`

- **训练/训练验收**
  - `tools/build_model_asset_retention_index.py`
    - 用途：只读建立模型与研究资产保留分类，是物理清理的唯一分类 SSOT。索引读取训练 manifest、MarketEnv/sector 训练历史及配对 RAW 请求。配对请求引用的研究账户种子和选股快照属于历史依赖，恢复时沿原路径核对。
  - `tools/cleanup_model_assets.py`
    - 默认 dry-run。`--apply` 现场重建索引，发现原候选已被重新分类或不再是候选时，整批拒绝。
    - 复扫和删除之间仍可能新增引用。执行 `--apply` 时应选模型登记、训练和回放均不会写入引用的维护时段。清理仅处理逐项确认并已验证可恢复的资产。
    - 完成后重新生成索引，核对已批准的对象与实际删除回执。级联出现的新候选重新评估，已有保留决定的对象继续保留。
  - `tools/run_rl_training_from_schedule.py`
    - 用途：RL 正式训练编排外壳
    - 已完成 run 的 OOS 补评也复用本入口：`--oos-run-dir <run目录> --oos-evaluation-end-date <YYYY-MM-DD>` 默认只读预检，追加 `--execute-oos-recheck` 才写 run 内隔离 sidecar 并执行；不触发训练或晋级。详见 `RL_TRAINING_GOVERNANCE.md`。
    - 推荐容器：`scheduler_iofast`
    - 当前正式版本：按 trader-aware 规则跟随 `share/contracts/model_version_contracts.py` 的正式版本解析；不得在此入口硬编码一个统一 observation 版本。
    - 人话：不同席位可以有不同正式输入版本，训练、serving、registry 必须使用同一个按席位版本。
    - 当前对外课程：`80+45+25`；`current_market_window_days=30` 仅为旧 manifest/运行时兼容字段，不是独立业务窗口
    - 当前默认观测与最小样本：`window_size=20`、`min_rows_required=30`
    - 参考文档：`docs/architecture/RL_MAINLINE_GUIDE.md`
- `tools/run_rl_manual_compat_training.py`
  - 内部运行时脚手架：`tools/rl_manual_compat_runtime_helpers.py`（只承载报告/进度/回执 helper，不是第二入口）
    - 用途：手工正式训练入口；内部 `high_budget` 函数名是待后续独立重构的历史实现命名，不是运行时身份
    - 当前默认口径：
        - `stage1_timesteps=1000000`
        - `stage2_timesteps=400000`
        - `formal_repeat_runs=2`
        - 单 seed 诊断必须显式禁用 registry 写入，不得作为正式晋级证据
        - 默认 `disable_incumbent_continue=true`（人话：默认从 0 起训，不续旧冠军）
        - 默认 `disable_shadow_reset=true`
    - 当前对外课程：`80+45+25`；`current_market_window_days=30` 仅为旧 manifest/运行时兼容字段，不是独立业务窗口
    - 当前默认观测与最小样本：`window_size=20`、`min_rows_required=30`
    - 口径提醒：`25d` 同窗公平确认继续只属于 compare / formal reference，不等于训练课程窗
    - 推荐容器：`scheduler_iofast`
    - 当前正式版本：按 trader-aware 规则跟随 `share/contracts/model_version_contracts.py` 的正式版本解析
    - 当前说明：运行时只认 `rl_manual_compat_training` canonical 身份；`high_budget` 仅存在于当前实现内部，不代表第二条正式训练主链
  - `tools/show_rl_training_batch_summary.py`
    - 用途：训练批量结果读板
    - 证据边界：默认读板只展示训练 run 内 `model20`、paired / formal-current fair25、model gate 和计划一致性；不再读取已退役的全局 `trading_plan_offline_eval_history`，也不把历史 20 日均值称为 live 表现。
    - `context` 的 `train_pool` 只展示实际 run manifest 的 `candidate_snapshot_path`；缺失或无效时为 `unavailable`，不推测训练池或生产池路径。
    - 推荐容器：`scheduler_iofast`
  - `tools/show_stock_selection_quality_summary.py`
    - 用途：查看最新 `ICIR / 选股质量` 摘要（只读，不重算）
    - 推荐容器：`app` 或 `scheduler_iofast`
    - 结果：读取 `runtime_data/stock_selection_quality_last.json`
    - 参考文档：`docs/howto/evaluation_entrypoints.md`
  - `tools/build_stock_selection_quality_snapshot.py`
    - 用途：统一生成 `ICIR / 选股质量` 快照（live 候选历史 / 训练域全特征）
    - 推荐容器：
      - `stock_selection_history_live`：`scheduler_iofast`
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
    - 训练配方：固定为 `6m/1m/1m + 42d + 80d warmup`；命令行传入旧 `18m/4m/4m/84d` 会在训练前拒绝。
    - 当前正式版本：`feature_set_version=stock_selection_features_v11_1_energy_profile_trader_specific`
    - 人话：现在正式 LGBM 主链默认已经是 `v11.1`；`v6` 及更早版本只保留给训练研究、历史解释和兼容测试，不再是当前评分 serving 特征。
    - 当前新增：
      - 支持 `--exclude-feature-groups/--exclude-features`，用于弱组 one-out / shrink 对照；默认不传时，仍是正式主链完整特征集。
      - 支持 `--new-feature-coverage-gate-mode`：
        - `strict`：正式默认值；
        - `repair_soft_drop`：只建议给修复实验/诊断使用，不建议直接当正式训练验收口径。
  - `tools/adopt_stock_selector_lgbm_candidate.py`
    - 用途：LGBM 候选采纳入口
    - 必须显式传入 `--manifest-path`，路径只能位于 `runtime_data/stock_selection_lgbm_ranker/`；工具不再扫描目录或按 mtime 自动选择。registry 最终写门会拒绝 research-only、非正式 target encoding 与实验标签候选。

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
  - `tools/diagnostics/archive_sector_snapshot_once.py`
    - 已包含退役改动的版本运行时提示正式入口并以退出码 2 结束。旧镜像中的命令仍会直接调用下载服务，维护时统一从下列调度入口操作。历史实现保留在 Git 中。
    - 定时归档沿用正式 scheduler 的 `weekly_sector_snapshot_update`。获准手工刷新时，在数据管理的初始下载中仅选 `ths_index` 和 `ths_member`，由正式 scheduler 受理并下载当前版本的两类全量快照。
    - 数据管理页的收件回执可用于定位调度任务。以任务终态中 `data_collection.global_results` 列表里两类数据各自成功、对应日期的版本文件可读为准。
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
  - 旧职责迁移 / Step C / H3 阶段卡工具已退役。首次晋级按 [RL 训练治理](../docs/architecture/RL_TRAINING_GOVERNANCE.md) 使用合格的双 seed `recent_fair25d` paired policy RAW。训练后 OOS 用于晋级后监测和回退。formal profit-path 看下游效果，current-incumbents 基线和 selector quality 各用于自身诊断。
  - `tools/diagnostics/build_context_hub_manifest.py`
    - 用途：训练 / paper / review / 治理 / 账户 / 市场 的统一资产目录
  - `tools/diagnostics/build_cognitive_asset_manifest.py`
    - 用途：认知资产索引
    - 用途：云端 AI 输入打包
    - 用途：云端 AI 返回结果本地落盘
  - `tools/diagnostics/build_rl_attribution.py`
    - 用途：生成 RL 归因只读摘要，先回答更像上游选股、执行、治理还是市场环境在拖累结果
    - 证据口径：分别记录 `formal_current` 与显式 `policy_raw_seat_local` 研究通道；研究 fair25d 只用于归因和训练假设，不得冒充正式晋级或替换证据
    - 执行质量直接读取 resolver 选中的 formal-current 同窗 `candidate.execution_diagnostics`；旧 promotion 不得继续作为当前 RL 根因。选股质量只在 selector 身份一致、派生读板合格、四席标签成熟且存在可读 ICIR 时参与归因；标签成熟日无需追平 fair25d 末日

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
      - 对 `run_receipts` 这类一级目录下直接堆放的回执，必须显式传 `--allow-direct-files`；按文件修改时间和 `--file-retention-days` 保留近期回执，不使用“每目录保留两项”的目录规则；文件名含 `__exception__`、`__rl_training_batch__` 或 `__rl_reward_regression__` 的回执始终保留
      - 不碰未知目录
      - 不碰正式 `last/history/batch/manifest` 证据
    - 推荐命令：
      - 先预演：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/cleanup_tmp_storage.py --tmp-root /tmp"`
      - 再执行：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/cleanup_tmp_storage.py --tmp-root /tmp --apply"`
      - 回执专项预演：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/cleanup_tmp_storage.py --tmp-root /tmp --allowed-dir run_receipts --allow-direct-files --file-retention-days 90"`
    - 使用纪律：
      - 先看 dry-run 回执，再决定是否 `--apply`
      - 这条工具只管"可重建临时缓存"，不是正式结果清理器
    - 退役记录：2026-08-31 已物理移除一批无消费者的空旧日志/失败尝试目录，以及超过 90 天的普通回执；受保护回执、正式结构特征和活动运行入口未纳入。旧路径不再是兼容入口，不应手工恢复。
  - `tools/create_backup_v2.py`
  - `tools/backfill_trader_plans.py`
    - 用途：复用计划生成器补齐隔离研究目录的历史计划，只补缺口，保留原件
    - 写入时用 `--plan-root` 指定隔离目录。正式计划目录仅供 `--dry-run` 盘点，正式缺口由 scheduler 的现有补洞入口处理
    - 账户上下文：需要时必须显式传 `--account-snapshot-root`，不再默认回落到 `runtime_data/accounting`
  - `tools/replay_weekly_stock_selection_history.py`
    - style-fit `production_current / research_challenger / off` 三臂只允许 `research-compare` 写入隔离目录；三臂统一使用正式 selector registry 当前 4-trader mixed 快照，可选 LGBM manifest 只做与 registry current 严格一致的证明。
    - `production_current` 与 `research_challenger` 必须分别显式传入当前生产与隔离研究 style-fit manifest；`off` 只把同一 selector 配置的 style-fit 权重置为 0。三臂请求会留存 LGBM/style-fit manifest、四席模型、权重与配置哈希；不得写正式 `stock_selection_history`、registry 或模型 latest。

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
    - `stock_selection_history_live`：最快，回答"正式 selector 实际 TopK 最近后验如何"
    - `training_manifest`：更完整，回答"训练域全特征里哪组特征更有解释力"
  - live 正式快照固定覆盖 stable/trend/opportunistic/explorer 四席；`--trader-types` 仅用于 training_manifest 或 history-only 的冻结快照诊断，不能用子集刷新 live latest。
  - shared latest 若不是四席完整快照或 `derived_readout_eligible` 不为真，weekly/regime 派生读取器会返回 `ineligible`，不得冒充四席完整质量；RL 归因按席位复用同目录 history 中已有的成熟、完整排名快照，不能因 explorer 未成熟而阻断其他席位，也不能因此放宽正式训练或 registry 门禁。
- **推荐命令**：
  - live 快照（推荐起步）：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_snapshot.py --source stock_selection_history_live"`
  - 训练域全特征快照：
    - 先按 [快照运行指南](../docs/howto/trad_data_snapshot_runner.md) 核对目标日期和已发布代次，再决定是否刷新。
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
  - 正式口径支持 `5d / 10d / 20d / 60d`，但 latest 若来自 `stock_selection_history_live`，最近一版可能暂时缺少部分席位或 horizon；这通常表示当前版本的未来收益窗口还没走满，不表示能力被废弃。
  - `stock_selection_history_live` 主要回答"最近正式 selector 实际 TopK 后验如何"；`training_manifest` 主要回答"训练域全特征里哪组特征更有解释力"。`candidate_history` 的分数属于 CandidateGeneration，不得评价 LGBM selector。
  - `stock_selection_history_live` 没有完整候选池和特征矩阵，因此 Rank IC/IR、分位 spread 与 `feature_group_ic` 不可用；若要看完整排序或特征组解释，应主动改看同窗 OOS 或 `training_manifest`。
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
  - `LGBM` 当前正式特征版本：`stock_selection_features_v11_1_energy_profile_trader_specific`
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

### 7.0 AI-first 维护原则

- 日常入口判断由 AI 依据 `docs/architecture/repo_entrypoints.md`、`PROJECT_CONTRACTS.md` 和实际消费者完成；本清单不要求逐项阅读。
- 新增工具前必须先证明现有 canonical 入口不能复用；一次性排查优先使用 AI 的只读分析，不新增长期脚本或产物。
- 历史文件没有 registry / manifest / resolver 引用时，只能诊断使用，禁止作为当前归因依据；删除候选由 AI 先给出事实和消费者证据，再按授权执行。
- 仅保留会阻止正式账户、订单、registry 或 latest 被研究链污染的机器护栏；其余治理不扩展为脚本系统。

- **新增正式工具时必须补 4 件事**：
  - 在本文件登记；
  - 在对应 howto / 架构文档登记；
  - 补最小测试；
  - 给出 Docker 正式运行命令。
- **若工具退役**：
  - 必须在本文件标注"历史/冻结/退役"；
  - 不允许静默消失导致新人误判。
  - 若只是候选退役、尚未确认删除，至少先标注为“退役候选 / 历史探针 / 冻结保留”，避免后续继续被当成当前正式能力治理。
