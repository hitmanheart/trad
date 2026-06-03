# 文件路径：docs/howto/optional_capabilities_entrypoints.md
# 文件名：optional_capabilities_entrypoints.md
# 文件职责：为 Pandera / Optuna / QuantStats 三类可插拔能力提供统一发现入口、旧 HPO 审计结论、使用边界与查看命令，避免新人或新 AI 再造第二套入口。

## 0. 先看结论

- 当前项目的“可插拔外挂能力”只收口这三类：
  - `Pandera`：已接入，默认开启，负责 DataFrame 契约只读发现与统一报出。
  - `Optuna`：已接入 `research-only` runner，默认关闭，只允许显式触发。
  - `QuantStats`：已接入只读 renderer，默认关闭，只允许显式触发。
- 固定查看命令：
  - `python tools/diagnostics/show_capability_status.py --json`
- 若想把当前摘要写成只读产物：
  - `python tools/diagnostics/show_capability_status.py --json --write-json`
  - 产物路径：`runtime_data/tmp/capability_status_overview.json`
- 这份入口文档只负责“发现、边界、查看命令、产物路径”。
  - 它不是新的运行时平台；
  - 不是调度中心；
  - 不是新的正式 latest/history/manifest。

## 1. 旧 HPO 审计结论（阶段 0.5 当前口径）

- 当前结论：旧 `--generate-strategy + --hpo-config` 应按**已显式退役的历史入口**理解，不要当成现行可复用能力。
- 2026-06-02 当前补充口径：
  - `app.py::start_strategy_generation` 已改成 fail-fast 退役提示；
  - CLI flag 仍保留，只是为了避免旧调用静默失效。
- 阶段 5 当前收口决定：
  - `--generate-strategy / --hpo-config`：继续保留，但只保留 fail-fast 退役提示面；
  - `config/hpo_config.json`：继续保留，但只保留为 Optuna research-only 参数空间来源；
  - 当前不建议为了“看起来更干净”继续盲删。
- 已核实事实：
  - `app.py` 仍暴露 `--generate-strategy` 与 `--hpo-config`
  - `app.py::start_strategy_generation()` 当前不会再尝试走旧 `IStrategyService` 断链
  - `zinfra/interfaces/__init__.py` 当前未导出 `IStrategyService`
  - `config/hpo_config.json` 仍会被 `config/unified_config_v2.py` 合并
  - `requirements.txt` 虽声明 `optuna`，但当前仓库没有真实 `import optuna` 接线
- 当前分类：
  - `仍有消费者`
    - `app.py` CLI 暴露
    - `config/unified_config_v2.py` 的 `hpo` 合并
  - `断链但保留`
    - 历史 `app.py::start_strategy_generation` 入口已改成显式退役提示
  - `可降级候选`
    - `config/hpo_config.json` 仍是统一配置中的历史 HPO 面，但当前只应被 Optuna research-only runner 复用
  - `当前不直接删除`
    - `config/hpo_config.json`
    - `--generate-strategy / --hpo-config` CLI 暴露
- 人话：
  - 旧 HPO 不是“完全没痕迹了”，而是“痕迹还在，但正式入口已经退役”。
  - 所以后续若接 `Optuna`，必须走新的 `research-only` runner，不能去修旧 CLI 入口继续当正式能力。

## 2. 能力索引

### 2.1 Pandera

- `capability_id`：`pandera_dataframe_validation`
- 当前状态：`available`
- 默认是否启用：`是`
- 开关来源：
  - 环境变量：`TRAD_PANDERA_VALIDATION_ENABLED`
  - 部分入口可显式传 `pandera_enabled=False`
- 什么时候该用：
  - 怀疑 DataFrame 字段、类型、空值、覆盖率有问题时
  - 想统一看最近哪些入口在报 DataFrame 契约问题时
- 什么时候不能把它当成什么：
  - 不能把 Pandera 当“自动修复器”
  - 不能把 Pandera 当第二套正式评估主链
- 产物路径：
  - `runtime_data/tmp/pandera_readonly_alerts.jsonl`
- 查看命令：
  - `python tools/diagnostics/show_pandera_alert_summary.py --json`
  - `python tools/diagnostics/show_capability_status.py --capability pandera_dataframe_validation --json`
- 运行时闭环确认（正式口径用 Docker/app）：
  - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/show_capability_status.py --capability pandera_dataframe_validation --json"`
  - `docker compose exec -T app sh -lc "python - <<'PY'\nimport importlib.util\nprint(bool(importlib.util.find_spec('pandera')))\nPY"`
  - 期望信号：
    - `dependency_available=true`
    - `current_effective_enabled=true`（若你没主动关闭）
    - `import pandera` 可成功
- 正式消费者：
  - 统一 validation 入口与已接入的 DataFrame choke points
- 研究 / 诊断消费者：
  - DataFrame 契约排障
  - 研究入口的只读脏数据复核
- 新人提示：
  - 如果你只记一个入口，就先记 `pandera_readonly_alerts.jsonl` 和 `show_pandera_alert_summary.py`

### 2.2 Optuna

- `capability_id`：`optuna_research_hpo`
- 当前状态：`available_research_only`
- 默认是否启用：`否`
- 开关来源：
  - 当前只允许显式 CLI / research-only runner 触发
- 什么时候该用：
  - `research-only` 参数搜索
  - 第一试点只看 `config/hpo_config.json::param_space.ppo_train_config`
  - 当前默认只开放 `learning_rate / batch_size / n_epochs`
- 什么时候不能用：
  - 不能直接改正式交易计划阈值
  - 不能直接影响资金、订单、仓位、晋级裁决
  - 不能写正式 `latest/history/manifest`
- 当前 runner：
  - `python tools/run_optuna_research_once.py --trader-type stable --symbols 000001.SZ,000002.SZ --n-trials 2 --json`
  - 默认研究隔离元数据：
    - `schedule_mode=smoke`
    - `registry_write_enabled=False`
    - `disable_incumbent_continue=True`
    - `training_release_lane=research_only`
- 当前产物路径：
  - `runtime_data/experiments/optuna/...`
  - `reports/research/optuna/...`
  - 典型产物包括：
    - `runtime_data/experiments/optuna/<study_id>/manifest.json`
    - `runtime_data/experiments/optuna/<study_id>/summary.json`
    - `runtime_data/experiments/optuna/<study_id>/trials.json`
    - `runtime_data/experiments/optuna/history/<study_id>.json`
    - `runtime_data/experiments/optuna/optuna_research_last.json`
- 当前真实 smoke 结论（2026-06-02 复核口径）：
  - `app` 容器里已完成一次 `1 trial` 的 research-only smoke；
  - trial 产物已确认写入 `runtime_data/experiments/optuna/...` 与 `reports/research/optuna/...`；
  - 共享训练内核会额外留下：
    - `models/models/trader_rl_*.zip`
    - `models/metadata/trader_rl_*.json`
  - 但本次真实 smoke 的训练 manifest 已固定：
    - `training_release_lane=research_only`
    - `registry_write_enabled=false`
    - `quality_gate_passed=false`
  - 人话：会有“研究态训练存档”，但不会自动改正式 current，也不会把这次试跑当成正式冠军。
- 查看命令：
  - `python tools/diagnostics/show_capability_status.py --capability optuna_research_hpo --json`
  - `python tools/run_optuna_research_once.py --trader-type stable --symbols 000001.SZ,000002.SZ --n-trials 2 --json`
- 正式消费者：
  - 当前无
- 研究 / 诊断消费者：
  - `tools/run_optuna_research_once.py`
  - 人工复核候选参数包
- 新人提示：
  - 若你看到 `--generate-strategy / --hpo-config`，不要直接沿旧入口继续做；先回到本页“旧 HPO 审计结论”。
  - 当前 Optuna 已有 research runner，但仍不是正式训练主链，也不会写正式 `latest/history/manifest`。

### 2.3 QuantStats

- `capability_id`：`quantstats_readonly_report`
- 当前状态：`available_readonly_only`
- 默认是否启用：`否`
- 开关来源：
  - 当前只允许显式 CLI / readonly renderer 调用
- 什么时候该用：
  - 只读增强报告
  - 基于 `daily_returns / portfolio_history` 渲染 tear sheet
- 什么时候不能用：
  - 不能改写 `offline_eval` 正式口径
  - 不能回写正式评估 JSON
  - 不能产出“第二套更权威”的正式收益结论
- 当前 renderer：
  - `python tools/render_quantstats_report.py --report-path runtime_data/trading_plan_offline_eval_last.json --result-key default__60 --section candidate --json`
- 当前产物路径：
  - `runtime_data/experiments/quantstats/...`
  - `reports/research/quantstats/...`
  - 典型产物包括：
    - `runtime_data/experiments/quantstats/<report_id>/manifest.json`
    - `runtime_data/experiments/quantstats/<report_id>/summary.json`
    - `runtime_data/experiments/quantstats/history/<report_id>.json`
    - `runtime_data/experiments/quantstats/quantstats_readonly_last.json`
    - `reports/research/quantstats/<report_id>/tear_sheet.html`
- 查看命令：
  - `python tools/diagnostics/show_capability_status.py --capability quantstats_readonly_report --json`
  - `python tools/render_quantstats_report.py --report-path runtime_data/trading_plan_offline_eval_last.json --result-key default__60 --section candidate --json`
- 正式消费者：
  - 当前无
- 研究 / 诊断消费者：
  - `tools/render_quantstats_report.py`
  - 人工复核回测可视化
- 新人提示：
  - 当前优先读取 `daily_returns`，缺失时才回退 `portfolio_history`。
  - 不要从 `offline_eval` 摘要标量重算一套正式指标。

## 3. 固定查看顺序

1. 先跑 `python tools/diagnostics/show_capability_status.py --json`
2. 若看 `Pandera`：
   - 再跑 `python tools/diagnostics/show_pandera_alert_summary.py --json`
3. 若看 `Optuna`：
   - 先确认旧 HPO 审计结论；
   - 再看 `show_capability_status.py` 里的 runner 入口；
   - 需要研究态试跑时，使用 `run_optuna_research_once.py`
4. 若看 `QuantStats`：
   - 先确认输入是不是 `daily_returns / portfolio_history`
   - 再跑 `render_quantstats_report.py`
   - 再确认它只是只读增强，不会改正式评估口径

## 4. 强约束

- 不得把这份索引文档误读成新的能力平台。
- 不得因为这里有 `Optuna / QuantStats` 条目，就当成“已经正式接入完成”。
- 任何后续实现都必须继续满足：
  - 默认关闭；
  - 显式启用；
  - 研究产物与正式产物隔离；
  - 不影响正式主链。
