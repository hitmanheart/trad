<!--
文件路径：docs/howto/project_backup_key_models.md
文件名：project_backup_key_models.md
文件职责：说明 `tools/create_backup_v2.py` 如何按需把`关键训练模型`一并打包，避免仅备份代码时丢失长期训练资产。
-->

# 项目备份（代码 + 关键模型）

- 当前正式语义：`tools/create_backup_v2.py` 默认在一个 ZIP 中打包四层恢复材料：代码重建材料、正式账户与计划、registry current 指向的关键模型及 manifest、本地 `.env`；只备份代码必须显式传 `--code-only`。
- 业务收益：冠军模型、选股模型、市场/板块环境产物和本地密钥共同决定恢复能力；漏备份会让换机器后恢复不出完整交易能力。
- 固定验收：备份 zip 中能看到 Dockerfile/Compose/依赖与 README 等重建材料、`runtime_data/accounting/**`、当前正式计划及账本引用计划、4 类 trader 正式冠军、registry current 对应的 LGBM/style-fit/MarketEnv 模型与 manifest，以及本地 `.env`。

## 0）当前默认口径（先看这个）

- 新人 / AI 若要理解当前备份边界，先记住两条：
  - 默认完整备份仍以 Git 跟踪文件为代码清单，再额外附带当前关键模型与 `.env`。
  - 若某些跟踪文件已经被 Git 明确标记为删除态（人话：这次改动就是准备删掉它），备份工具会自动跳过这些路径，不再把它们当作阻塞错误。
- 人话：
  - 正常删除的旧文件，不该再进备份。
  - 但如果文件缺失、Git 又没有明确说`这是删除`，备份工具仍会立即阻断，避免做出一份以后说不清的备份包。

## 1）默认行为

- `python tools/create_backup_v2.py`
- 人话：以后无参数就是`完整备份`：代码 + 关键模型 + `.env` 一次打包。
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
- 正式账户与交易计划
  - 收集 `runtime_data/accounting/**`，包括账本、账户 epoch 与正式审计状态。
  - 收集 `reports/trader_plans/*/trading_plan_final.json` 中当前最新计划，以及 `account_events.jsonl` 引用的历史正式计划。
  - 账本中若引用的计划已缺失，会写入 `BACKUP_MANIFEST.json` 的 `missing_referenced_plans`，不能把缺口当作已恢复。
- 市场环境模型
  - 来源：`runtime_data/market_env_daily_facts_last.json`
  - 收集：
    - `models/registry/models/<model_version_id>.pkl`
    - `runtime_data/market_env_daily_facts_last.json`
    - `runtime_data/stock_selector_registry__global.json` 中 `market_env_model_version_id_by_trader` 绑定的 4 个模型，以及 `models/registry/versions.json` 身份索引
- 板块环境产物
  - 来源：`runtime_data/sector_env_model_last.json`
  - 收集：
    - `runtime_data/sector_env_model_last.json`
    - `runtime_data/sector_env_training_runs/<job_id>/manifest.json`
- `LGBM ranker` 选股模型（人话：当前正式生产选股主链）
  - 收集：
    - 从 `runtime_data/stock_selector_registry__global.json` 的 `current.metadata.selector_model_matrix_by_trader` 精确读取每个 trader 的 model/manifest 路径，不再按文件修改时间猜测。
    - 读取 current metadata 中的 style-fit manifest，并收集其 `models[*].model_path` 指向的四个 style-fit 模型。
    - 收集 current metadata 中 `market_env_model_version_id_by_trader` 指向的各 trader MarketEnv 模型。
  - style-fit 产物标记为 `shadow_research_only`，恢复时不得自动接入正式裁决。
- 本地密钥文件
  - `.env`
  - 说明：这是本地私有备份增强项；因为 `--include-key-models` 的目标已经从`只保模型`升级为`保住当前可恢复的关键能力`

## 4）当前不默认包含什么

- bootstrap 冠军（人话：临时地板冠军，不是正式主冠军）
- 历史训练全量目录
- `models/news_weights/`
- `models/policy_impact/`

- 原因：这些内容会显著放大备份体积，但不一定是`当前交易主链立即恢复必须要有`的资产。
- 若未来确认某类模型已经进入主交易链、且重新训练成本很高，再把它升级进关键模型清单。

## 5）恢复口径

- 代码仍按原方式解压恢复。
- 新电脑上解压后按项目文件中的 `Dockerfile` / `docker-compose.yml` 重建并启动：`docker compose build`、`docker compose up -d`；`.env` 仅在受控环境恢复，不能外传。
- `BACKUP_MANIFEST.json` 的 `file_checksums` 可用于恢复前后逐文件 SHA-256 校验；账本引用的计划缺失项见 `key_model_groups.formal_state.missing_referenced_plans`。
- 行情 CSV、Docker 镜像、named volume 和研究缓存不在本包内；行情按项目采集流程重新下载。
- 完整项目备份与 RL serving snapshot 是两类东西：前者保留当前 registry 指向的 artifact / metadata / manifest，用于整项目迁移或灾难恢复；后者只保留最近两代的瘦身 recovery bundle，用于短期 serving 恢复锚点与人工审计。两者都不能成为正常 serving 的第二个读取路径，也不能互相替代。
- recovery bundle 固定只含模型 artifact、artifact metadata、`manifest.json`、存在时的 `selection_symbols.json`，以及记录来源、文件大小和 SHA-256 的 `recovery_bundle.json`；不复制整棵 `training_run`、回放、Optuna trial 或其他研究目录。同步入口只接受 `completed` 且 artifact identity 与 registry 一致的 manifest；历史 deterministic observation migration 仅按 registry 中 `applied + source_artifact_id` 的精确映射兼容，不接受其他 artifact 别名。同一 artifact 再同步时会重新构建并替换两处 bundle，避免 index 已更新而 bundle 仍保留旧 manifest。同步失败时 registry 仍是唯一正式事实源，snapshot 只允许重建，不得反向回滚或覆盖其他席位的 registry。
- 使用 recovery bundle 前，先在隔离目录按 `recovery_bundle.json` 核验文件名、大小和 SHA-256，再把 artifact / metadata 恢复到 persistence，并用 bundle 内原始 registry entry 与 manifest 恢复或核验 registry。恢复演练不得让 serving 从 bundle 直接读取，也不得覆盖当前 registry。
- 索引、旧 fat snapshot 的清理前提和分批删除纪律，以 `docs/architecture/MODEL_VERSION_REGISTRY.md` 的 recovery bundle 条款为准；本文件只保留日常备份与恢复入口，避免两份文档维护两套操作流程。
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
- 只保关键：优先保`当前赚钱主链直接依赖、且重训成本高`的模型，而不是把所有模型目录一股脑全塞进去。
- 删除安全：若某些 Git 跟踪文件已经明确处于 `git status` 的删除态（人话：就是本次改动里准备删掉它），备份工具会把这些路径从 code backup 清单里排除；不会因为它们已不在工作区而阻塞整次备份。
