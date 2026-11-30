<!--
文件路径：docs/howto/project_backup_key_models.md
文件名：project_backup_key_models.md
文件职责：说明 `tools/create_backup_v2.py` 如何按需把`关键训练模型`一并打包，避免仅备份代码时丢失长期训练资产。
-->

# 项目备份（代码 + 关键模型）

- `tools/create_backup_v2.py` 默认在一个 ZIP 中打包代码、F 正式账户与计划、已建立的 A 研究账户恢复材料、registry current 指向的关键模型及 manifest 和本地 `.env`。只备份代码时使用 `--code-only`。
- 业务收益：冠军模型、选股模型、市场/板块环境产物和本地密钥共同决定恢复能力；漏备份会让换机器后恢复不出完整交易能力。
- 固定验收：备份 zip 中能看到 Dockerfile/Compose/依赖与 README 等重建材料、`runtime_data/accounting/**`、当前正式计划及账本引用计划、4 类 trader 正式冠军、registry current 对应的 LGBM/style-fit/MarketEnv 模型与 manifest，以及本地 `.env`。

## 0）当前默认口径（先看这个）

- 新人 / AI 若要理解当前备份边界，先记住两条：
  - 默认完整备份仍以 Git 跟踪文件为代码清单，再额外附带当前关键模型与本地存在的 `.env`。恢复时以归档清单中的 `.env` 条目为准，缺失时从受控来源另行提供。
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
  - 对启用 MarketEnv 的冠军，按训练 manifest 的版本和指数收集正式 serving 使用的 facts CSV，以及对应的 MarketEnv 模型文件。共享文件在 ZIP 中只保存一次。
- 正式账户、交易计划与交易日历
  - 收集 `runtime_data/accounting/**`，包括账本、账户 epoch 与正式审计状态。
  - 收集 `reports/trader_plans/*/trading_plan_final.json` 中当前最新计划，以及 `account_events.jsonl` 引用的历史正式计划。
  - 账本中若引用的计划已缺失，会写入 `BACKUP_MANIFEST.json` 的 `missing_referenced_plans`，不能把缺口当作已恢复。
  - 按原路径保存 `trad_data/unified/trading_calendar.csv`，用于在恢复时按原有交易日口径复核计划和模型所需数据。日历缺失会记入 `key_model_groups.formal_state.missing_required_files`，并将备份标记为 `incomplete`。
- Runner 镜像选择文件
  - 本机存在 `runtime_data/trad_scheduler_release.compose.yml` 时，完整备份将它和现有文件校验摘要一并保存。用它可以查到备份时两个角色选用的镜像摘要。
- 市场环境模型
  - 来源：`runtime_data/market_env_daily_facts_last.json`
  - 收集：
    - `models/registry/models/<model_version_id>.pkl`
    - `runtime_data/market_env_daily_facts_last.json`
    - `runtime_data/stock_selector_registry__global.json` 中 `market_env_model_version_id_by_trader` 绑定的 4 个模型，以及 `models/registry/versions.json` 身份索引
    - 各正式选股席位实际绑定版本的默认指数日级 facts，供恢复后的原选股读口按计划日读取。缺对应模型或 facts 时，清单在 `key_model_groups.market_env.missing_selector_bound_files` 列出路径，并标记为 `incomplete`。
- 板块环境产物
  - 来源：`runtime_data/sector_env_model_last.json`
  - 收集：
    - `runtime_data/sector_env_model_last.json`
    - `runtime_data/sector_env_training_runs/<job_id>/manifest.json`
- `LGBM ranker` 选股模型（人话：当前正式生产选股主链）
  - 收集：
    - 从 `runtime_data/stock_selector_registry__global.json` 的 `current.metadata.selector_model_matrix_by_trader` 精确读取四席的模型与训练清单。注册表、席位绑定或对应文件缺失时，完整备份标记为 `incomplete`，缺项见 `key_model_groups.stock_selection_lgbm_ranker.missing_required_files`。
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

- 迁移或重建环境时，先解压到独立目录。校验备份清单后，按项目的 `Dockerfile` 和 `docker-compose.yml` 重建。Web 服务可单独用 `docker compose up -d app` 启动。`.env` 仅在受控环境恢复。
- 原主机的 runner 容器停止或丢失时，按容器路由规范启动原容器，或用已验收的镜像恢复对应服务。迁移时若从备份取回镜像选择文件，先核对其是否为要恢复的发布版本，再用 Compose 预演目标角色。需要恢复原版本且本地镜像已丢失时，先找回发布镜像并核对摘要。见[容器路由规范](../architecture/TRAINING_CONTAINER_ROUTING.md)。
- `BACKUP_MANIFEST.json` 的 `file_checksums` 可用于恢复前后逐文件 SHA-256 校验；账本引用的计划缺失项见 `key_model_groups.formal_state.missing_referenced_plans`。
- 当前 `Dockerfile` 引用了 `constraints-reference.txt`。两者应随同一次 Git 变更交付。工作区备份若打包了引用此约束的 `Dockerfile` 却缺少约束文件，清单在 `missing_code_rebuild_files` 标出缺项并报告 `incomplete`。
- CLI 退出码 0 表示按所选范围完成备份，1 表示备份失败，2 表示已保存可读的 ZIP，但清单标记 `incomplete`。对退出码 2 保留 ZIP，并按清单缺项补齐恢复材料。手动取消仍返回 0。
- 备份写入临时文件，确认 ZIP 内各文件与清单摘要一致后发布。归档期间源文件内容发生变化时，此次备份失败，源文件稳定后可重试。同名旧备份保留。
- 完整备份缺少 RL 冠军注册表、少了任一正式席位的在位冠军，或已登记席位缺模型、模型元数据、训练 manifest、所绑定的 MarketEnv 模型或 facts 时，清单的 `backup_status` 为 `incomplete`。ZIP 仍保存已收集的材料，按 `key_model_groups.rl_incumbents` 核对登记与各席文件。恢复后按目标计划日用既有 serving 读口核对绑定 facts 覆盖。
- 恢复时按清单校验交易日历并放回原路径。旧包若没有日历，需另行取得可靠的日历副本，并核对目标窗口的交易日。
- 行情 CSV 需按项目采集流程重新下载。Docker 镜像、named volume 和研究缓存需另行恢复。
- 新版完整 ZIP 在 `key_model_groups.ai_a_recovery` 记录已建立的 A 当前纪元恢复材料。恢复时按原路径放回账户、成交或回执引用的计划、本纪元封存选择及其计划、校验回执、历史清单和已有冻结行情。封存选择引用的 outbox 原件，以及 validated 选择对应的已验证回复、目标组合和同日 fallback 计划，一并收录供前瞻评价复读。缺必需原件的 ZIP 标为 `incomplete`。隔离 Docker 中将恢复副本放在原容器路径 `/app`，使快照引用的绝对账本路径指向副本，再用原 A 读口核验目标日和回执及待办结转。尚未冻结行情的执行日需要同期行情数据。旧版 ZIP 缺少的 A 原件需从受控副本另行取得，10 月的纪元迁移归档保存切换前原件。
- A 轨例行 ZIP 只收录封存选择引用的盘前请求。要在故障恢复后继续处理尚未封存的原请求，需恢复其绑定的 A 账户状态，并从在线盘或其受控副本找回请求及已产生的原回执。盘前截止封存还会复核原计划日的正式 F final、R 投影和 A fallback 的来源摘要，恢复时须保留这三组原件及原路径。`complete` 表示备份时点的既定收集范围齐备，F/A 实际可恢复的日期以包内账户快照和账本为准。
- Mongo 的 `trad_data_asset_index` 可从已恢复的统一行情目录重建。目录就绪后，用 `python -P -m tools.diagnostics.query_trad_data_asset_index --file-only --trade-date <交易日>` 核对目标日文件，再按需用现有的 `rebuild_trad_data_asset_index` 工具预演和重建。需要找回 `download_tasks` 的历史任务状态时，从原卷或独立归档恢复，并先用隔离库读回验证。例行 ZIP 不包含这两个集合。
- Redis 的 `trad:readout_cache_v1:*` 保存可重建的界面摘要。恢复时可从空 Redis 实例开始。系统总览和数据目录读取原始来源后会按现有有效期回填缓存。
- 完整项目备份与 RL serving snapshot 是两类东西：前者保留当前 registry 指向的 artifact / metadata / manifest，用于整项目迁移或灾难恢复；后者只保留最近两代的瘦身 recovery bundle，用于短期 serving 恢复锚点与人工审计。两者都不能成为正常 serving 的第二个读取路径，也不能互相替代。
- 近期 F25D 如果需要从合格首轮续跑第二轮，须单独保留原轮次的 manifest、selection、成对 request/result、冻结的 incumbent registry，以及这些文件引用的模型、回放输入和同代快盘数据。例行 ZIP 和 serving bundle 的验收范围不包含该续跑。恢复时将原件放回引用路径，由原续跑入口核对现任冠军与冻结记录、快盘数据与原回执是否一致。测试归档中的 registry 副本只供隔离核对，恢复生产时以实际现任 registry 为准。
- 恢复 `formal_current` F25D 报告时，另取该报告的保留归档，在隔离目录按 `RETENTION_MANIFEST.json` 校验并恢复原引用路径，再用原读口核对窗口末日、请求指纹和报告摘要。2026-11-13 的 r10 归档为 `backups/p6_retained_formal_current_fair25d_20261113_r10.zip`，包括报告引用的 `temp/` 计划目录。清理该目录前，先确认原读口已采用新报告，并复核旧报告的剩余消费者。
- 恢复截至 2026-11-26 的报告 773c3f34558b58b1 时，使用该报告 ZIP 和保有匹配登记、模型清单、交易日历的完整项目备份，同时恢复 p6_retained_formal_current_fair25d_20261126_stock_basic.zip 中的 22 份股票基础资料。有些计划日共用同一份历史快照。按各 ZIP 的清单校验并放回原相对路径，再从原评估和交易政策证据入口核对报告。11 月 27 日例行完整备份已按此组合完成隔离读回。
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
