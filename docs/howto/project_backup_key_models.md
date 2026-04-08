<!--
文件路径：docs/howto/project_backup_key_models.md
文件名：project_backup_key_models.md
文件职责：说明 `tools/create_backup_v2.py` 如何按需把“关键训练模型”一并打包，避免仅备份代码时丢失长期训练资产。
-->

# 项目备份（代码 + 关键模型）

- 我们想做什么（目标）：在原有“只备份代码”的基础上，允许按需把当前最关键、最难重新训练出来的模型连同本地密钥环境一起打包。
- 为什么要做（贴近“炒股赚钱”）：真正值钱的不只是冠军模型，还有这些模型依赖的本地密钥配置；只备份模型不备份 `.env`，换机器后仍可能因为缺 token / key 而恢复不出完整能力。
- 做完如何判断有没有用（验收）：直接运行 `python tools/create_backup_v2.py`，备份 zip 里除了代码外，还能看到当前 4 类 trader 的正式冠军模型、当前正式 `LGBM ranker` 选股模型、当前市场环境 / 板块环境产物，以及本地 `.env`；如果想只备份代码，也能显式改成 `--code-only`。

## 0）当前默认口径（先看这个）

- 新人 / AI 若要理解当前备份边界，先记住两条：
  - 默认完整备份仍以 Git 跟踪文件为代码清单，再额外附带当前关键模型与 `.env`。
  - 若某些跟踪文件已经被 Git 明确标记为删除态（人话：这次改动就是准备删掉它），备份工具会自动跳过这些路径，不再把它们当作阻塞错误。
- 人话：
  - 正常删除的旧文件，不该再进备份。
  - 但如果文件缺失、Git 又没有明确说“这是删除”，备份工具仍会立即阻断，避免做出一份以后说不清的备份包。

## 1）默认行为

- `python tools/create_backup_v2.py`
- 人话：以后无参数就是“完整备份”——代码 + 关键模型 + `.env` 一次打包。
- 适用场景：当前项目默认推荐口径；避免因为忘记加参数，导致冠军模型或密钥没进包，换机器后恢复不出完整赚钱能力。

## 2）只备份代码（显式轻量）

- `python tools/create_backup_v2.py --code-only`
- 人话：只备份 Git 跟踪代码/配置，不带关键模型，也不自动带 `.env`。
- 适用场景：你明确只想留一个轻量代码快照，且确认关键模型与密钥不需要一起恢复。

## 3）完整备份当前包含什么

- 当前正式口径：
  - 默认就是 `--include-key-models + --auto`
  - 不再需要额外再传 `--include-dotenv`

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
- `LGBM ranker` 选股模型（人话：当前正式生产选股主链）
  - 来源：
    - `models/stock_selection_lgbm_ranker/`
    - `runtime_data/stock_selection_lgbm_ranker/`
  - 收集：
    - 每个 trader（`stable / trend / opportunistic / explorer`）当前最新的 `models/stock_selection_lgbm_ranker/<trader>__*.pkl`
    - 对应的最近 `runtime_data/stock_selection_lgbm_ranker/*_lgbm_ranker_manifest__*.json`
    - `runtime_data/moe_training_history.json`（历史命名文件；当前便于恢复后追溯最近一次 LGBM 周训成功与否）
- 本地密钥文件
  - `.env`
  - 说明：这是本地私有备份增强项；因为 `--include-key-models` 的目标已经从“只保模型”升级为“保住当前可恢复的关键能力”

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
- 若恢复了 `LGBM` 选股模型，还应补核对：
  - `models/stock_selection_lgbm_ranker/` 下 4 个 trader 是否都有可用 `.pkl`
  - `runtime_data/stock_selection_lgbm_ranker/` 最近 manifest 里记录的 `model_path` 是否指向真实文件
  - 当前正式注册表 `runtime_data/stock_selector_registry__global.json` 是否仍指向预期正式 manifest / profile
  - 生产选股快照里的 `diagnostics.mode` 是否仍能落成 `lgbm_ranker`（避免恢复后静默退回规则选股）

## 6）设计原则

- 默认完整：不传参时，直接按当前正式恢复所需口径打包。
- 显式轻量：若只想留代码快照，必须显式传 `--code-only`。
- 只保关键：优先保“当前赚钱主链直接依赖、且重训成本高”的模型，而不是把所有模型目录一股脑全塞进去。
- 删除安全：若某些 Git 跟踪文件已经明确处于 `git status` 的删除态（人话：就是本次改动里准备删掉它），备份工具会把这些路径从 code backup 清单里排除；不会因为它们已不在工作区而阻塞整次备份。
