<!--
文件路径：docs/howto/project_backup_key_models.md
文件名：project_backup_key_models.md
文件职责：说明 `tools/create_backup_v2.py` 如何按需把“关键训练模型”一并打包，避免仅备份代码时丢失长期训练资产。
-->

# 项目备份（代码 + 关键模型）

- 我们想做什么（目标）：在原有“只备份代码”的基础上，允许按需把当前最关键、最难重新训练出来的模型一起打包。
- 为什么要做（贴近“炒股赚钱”）：真正值钱的是已经训练出来、能直接影响交易表现的冠军模型；只备份代码，磁盘坏了以后，训练成果可能比代码更难补回来。
- 做完如何判断有没有用（验收）：备份 zip 里除了代码外，还能看到当前 4 类 trader 的正式冠军模型、当前正式 `supervised` / `LGBM ranker` 选股模型，以及当前市场环境 / 板块环境产物；同时默认不加参数时，备份体积仍保持轻量。

## 1）默认行为

- `python tools/create_backup_v2.py --mode code --auto`
- 人话：只备份 Git 跟踪的代码/配置，不带训练模型。
- 适用场景：日常 `Backup Checkpoint`（快速安全提交后的轻量代码留档）。

## 2）关键模型备份

- `python tools/create_backup_v2.py --mode code --auto --include-key-models`
- 人话：在代码包基础上，额外把“当前主线真正依赖的关键模型”一起打进去。

## 3）`--include-key-models` 当前包含什么

- RL 正式冠军（incumbent，人话：当前正式在位冠军）
  - 来源：`runtime_data/trader_rl_incumbent_registry.json`
  - 对每个 trader（`stable / trend / opportunistic / explorer`）收集：
    - `models/models/<artifact_id>.zip`
    - `models/metadata/<artifact_id>.json`
    - `runtime_data/training_runs/<run_id>/manifest.json`
- 市场环境模型
  - 来源：`runtime_data/market_env_daily_facts_last.json`
  - 收集：
    - `models/registry/models/<model_version_id>.pkl`
    - `runtime_data/market_env_daily_facts_last.json`
    - `runtime_data/market_env_trader_weight_policy_last.json`
- 板块环境产物
  - 来源：`runtime_data/sector_env_model_last.json`
  - 收集：
    - `runtime_data/sector_env_model_last.json`
    - `runtime_data/sector_env_training_runs/<job_id>/manifest.json`
- 正式 `supervised` 选股模型（人话：当前默认生产选股主链）
  - 来源：
    - `models/stock_selection_supervised/`
    - `runtime_data/stock_selection_supervised/`
  - 收集：
    - 每个 trader（`stable / trend / opportunistic / explorer`）当前最新的 `models/stock_selection_supervised/<trader>__*.pkl`
    - 对应的最近 `runtime_data/stock_selection_supervised/*_supervised_manifest__*.json`
    - `runtime_data/moe_training_history.json`（便于恢复后追溯最近一次训练成功与否）
- `LGBM ranker` 选股模型（人话：当前更有希望成为正式主链的选股候选）
  - 来源：
    - `models/stock_selection_lgbm_ranker/`
    - `runtime_data/stock_selection_lgbm_ranker/`
  - 收集：
    - 每个 trader（`stable / trend / opportunistic / explorer`）当前最新的 `models/stock_selection_lgbm_ranker/<trader>__*.pkl`
    - 对应的最近 `runtime_data/stock_selection_lgbm_ranker/*_lgbm_ranker_manifest__*.json`
    - `runtime_data/moe_training_history.json`（便于恢复后追溯最近一次训练成功与否）

## 4）当前不默认包含什么

- bootstrap 冠军（人话：临时地板冠军，不是正式主冠军）
- 历史训练全量目录
- `models/news_weights/`
- `models/policy_impact/`

- 原因：这些内容会显著放大备份体积，但不一定是“当前交易主链立即恢复必须要有”的资产。
- 若未来确认某类模型已经进入主交易链、且重新训练成本很高，再把它升级进关键模型清单。

## 5）恢复口径

- 代码仍按原方式解压恢复。
- 关键模型恢复后，应至少核对 3 件事：
  - RL 正式冠军注册表是否指向存在的 `artifact_id`
  - `models/models/` 与 `models/metadata/` 是否成对存在
  - `market_env` / `sector_env` 指针文件是否能指到实际产物
- 若恢复了 `supervised / LGBM` 选股模型，还应补核对：
  - `models/stock_selection_supervised/` 下 4 个 trader 是否都有可用 `.pkl`
  - `runtime_data/stock_selection_supervised/` 最近 manifest 里记录的 `model_path` 是否指向真实文件
  - 生产选股快照里的 `diagnostics.mode` 是否仍能落成 `supervised`（避免恢复后静默退回规则选股）
  - `models/stock_selection_lgbm_ranker/` 下 4 个 trader 是否都有可用 `.pkl`
  - `runtime_data/stock_selection_lgbm_ranker/` 最近 manifest 里记录的 `model_path` 是否指向真实文件
  - 若当前配置启用了 `LGBM ranker`，生产选股快照里的 `diagnostics.mode` 是否仍能落成 `lgbm_ranker`（避免恢复后静默退回旧基线）

## 6）设计原则

- 默认轻量：不传参时，保持原有 code-only 备份语义不变。
- 显式增强：只有传 `--include-key-models` 才增加模型产物。
- 只保关键：优先保“当前赚钱主链直接依赖、且重训成本高”的模型，而不是把所有模型目录一股脑全塞进去。
