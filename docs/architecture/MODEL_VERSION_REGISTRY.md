<!--
文件路径：docs/architecture/MODEL_VERSION_REGISTRY.md
文件名：MODEL_VERSION_REGISTRY.md
文件职责：集中记录项目主要训练模型/校准模型的当前正式版本、机器状态入口、升级同步纪律与必要历史边界。
-->

# MODEL_VERSION_REGISTRY

## 0）文档目标

- 本文件是模型版本的人读总表。
- 后续开发优先用它回答：
  - 当前正式模型/特征/标签版本是什么；
  - 系统真实读取哪版模型应看哪个 registry、latest 或 manifest；
  - 升级版本时必须同步哪些文档、代码、测试和机器状态文件。
- 详细实验过程、单次训练结果、已证伪路线流水不在本文展开，统一进入对应 archive / ledger。

## 1）总原则

- 人读总表：`docs/architecture/MODEL_VERSION_REGISTRY.md`
- 代码级版本常量：`share/contracts/model_version_contracts.py`
- selector 特征供给 SSOT：`share/contracts/stock_selection_feature_supply_registry.py`
- selector 机器状态：
  - `runtime_data/stock_selector_registry__global.json`
  - `runtime_data/stock_selector_factor_matrix.json`
- RL 机器状态：
  - `runtime_data/trader_rl_incumbent_registry.json`
- 正式模型版本、正式 manifest、per-trader scope、label family 或训练 profile 变化时，必须同轮同步：
  - 对应机器状态文件；
  - 本文当前正式版本入口；
  - `README.md`、`docs/architecture/PROJECT_CONTRACTS.md` 中引用到的正式入口；
  - 相关 manifest / 契约 / 默认值测试。
- 人话：机器文件决定系统真正在读哪版；本文决定开发者怎么读懂这件事，两边不能脱节。

## 2）当前正式版本入口

### 2.1 `stock_selection_lgbm_ranker`

- 状态：`formal`
- 当前设计版本：`stock_selection_lgbm_fix_lgbm_2_v1`
- 当前特征版本：`stock_selection_features_v11_1_energy_profile_trader_specific`
- 当前训练标签族：`label_v7`
- 当前价格语义：`raw_ohlcv_v1`
- 当前训练 profile：以 `runtime_data/stock_selector_registry__global.json::current.metadata.training_profile_id` 为准。
- 当前正式 registry：`runtime_data/stock_selector_registry__global.json`
- selector registry 的 adopt、auto-promotion 与 bootstrap 修补共用现有进程锁 `runtime_data/tmp/locks/stock_selector_registry__global.lock`；锁覆盖完整读改写事务。正式写入锁竞争必须 fail-closed；bootstrap 读路径遇锁忙但现任 current 可读时只保留 current、跳过本次修补，不得回退基础配置或用旧快照覆盖新 current。
- 当前正式矩阵：`runtime_data/stock_selector_factor_matrix.json`
- 当前正式 manifest：以 `runtime_data/stock_selector_registry__global.json::current.metadata.manifest_path` 为准。
- 人工 selector adopt 必须显式指定 `runtime_data/stock_selection_lgbm_ranker/` 内已审核 manifest，禁止扫描目录或按 mtime 推断候选身份。registry 最终写门必须拒绝显式 research-only / 禁止 registry 写入、非正式 target encoding 以及启用实验研究标签族的 manifest；旧正式 manifest 缺少这些新增声明时保持兼容。
- 当前正式 runtime 配置：以 `runtime_data/stock_selector_registry__global.json::current.config` 为准。当前没有改变排序公式或特征值的行为 override；`lgbm_ranker_market_env_model_version_ids` 只固定每席 selector 训练时的 MarketEnv 输入血缘，防止 MarketEnv 周训改写旧 selector 的历史候选，不是可切换的调参开关。
- 生效说明：代码契约与下一轮正式训练默认已切到 v11.1 trader-specific；若 registry `current` 仍指向旧 manifest，则线上 serving 仍按旧 manifest 解释，必须等下一次正式训练/adopt 或 auto-promotion 写入新 manifest 后才算运行时 current 完全切换。
- 当前 runtime override 边界：
  - 当前 stock selector formal current 无已启用的行为 override；MarketEnv 版本绑定属于模型输入血缘，必须随 current 保存；
  - 若未来新增同类 override，只允许作为一次性正式 current 变更显式挂载，并必须同步 registry、factor matrix、README 与本版本契约。
- 当前 trader 边界：以 `runtime_data/stock_selector_registry__global.json::current.metadata.feature_scope_by_trader`、`label_version_by_trader`、`manifest_path_by_trader` 和 `current.config.lgbm_ranker_market_env_model_version_ids` 为准。下列逐席示例是本文件的历史快照（截至 2026-07-28），不是运行时 current；新人 / AI 必须先读 registry current，不能用本行日期或文件名判断线上生效模型。
  - `stable`：`stable_v11_1_structure_plus_market_heat_no_energy_v1`，标签 `label_v7_industry_neutral_quality_guard_v2_h12`。
  - `trend`：`trend_v11_1_structure_plus_energy_v1`，标签 `label_v7_industry_neutral_trend_retention_v2_h10`。
  - `opportunistic`：`opportunistic_v11_1_structure_plus_energy_v1`，标签 `label_v7_industry_neutral_asymmetric_offense_v2_h5`。
  - `explorer`：`explorer_v11_1_structure_plus_energy_v1`，标签 `label_v7_industry_neutral_explorer_repair_horizon_confirmation_v1_h5`。
- 矩阵同步纪律：`stock_selector_factor_matrix.json.current_production` 只读镜像 registry current，供读板和实验归因使用；两者版本、manifest、scope 或标签不一致时，不得将矩阵读数当作当前正式模型结论，须先通过既有 history rebuild 入口修复。
- MarketEnv 绑定纪律：新 selector artifact 和 manifest model row 必须写 `market_env_model_version_id`；serving/replay 按 registry 的逐席绑定读取版本化 daily facts。新模型使用 `market_env_*` 特征但缺绑定时拒绝 adopt，MarketEnv active pointer 更新不得改变旧 selector 的历史输入。
- 当前读法：
  - 看`系统现在读哪版`：先看 registry。
  - 看`4 个 trader 各吃哪些因子/标签`：看 factor matrix。
  - 看`实验过程和证伪路线`：看 `docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`。
- 红线：
  - 不得凭旧聊天、旧 manifest 文件名或旧 `models/` 文件存在状态判断当前正式版本。
  - 不得把已记录为 `not_adopt`、`research_only` 或历史证伪的 selector 路线静默恢复为正式主链。
- 隔离 candidate：`stock_selection_features_v12_adjusted_price_dual_view_candidate` 使用
  `raw_ohlc_times_same_day_adj_factor_v1` 与独立标签族
  `label_v7_adjusted_price_dual_view_v1`；它可用于只读训练/评分和同源四折 OOS，未改变
  registry current。candidate 的模型 bundle 顶层、manifest、输入身份和覆盖缺口不完整时必须拒绝 serving/adopt；定向 adopt 后按 trader 保存 feature-set、价格语义和输入身份，混合版本顶层标记 `mixed_by_trader`。
- candidate 的逐席模型 row `price_input_identity` 必须与对应 bundle 完全一致；registry 不能只检查字段存在。最终 manifest 的 `recipe_identity` 必须与 paired OOS receipt 的 `candidate_recipe` 一致，否则 auto-promotion 保留 incumbent 并生成阻断回执。
- 在 adjusted-price candidate 取得合格 OOS 证据前，正式周训不会放宽价格契约或生成 raw 替代模型；调度任务会记录 `skipped` 与 `awaiting_adjusted_price_candidate_oos`，现役 registry 保持不变。

### 2.2 `style_fit_shadow_supervised`

- 状态：`formal_blend_enabled`
- 当前训练设计版本：`style_fit_shadow_supervised_v3`。`v2` 只修复按 `as_of_date / symbol` 排序时特征、标签和样本权重的同行对齐，但仍按总行数做 80/20 切分，同一交易日可跨越两侧，且训练标签退出日可进入验证期，因此其 `validation_corr` 不得作为独立时间 OOS 或新晋级证据。`v3` 改为按完整交易日切分、按实际 `label_exit_date` 清除跨界训练行，并在内部验证后用全部成熟样本重新拟合部署模型。历史 `v1` 产物还受确定性行错位影响，不得作为可信回滚模型或新晋级证据。
- 生命周期边界：正式 registry 当前仍可能引用旧 `v1` 作为生产冠军的辅助混分组件；`v3` 当前仅是研究挑战者，必须写入 `runtime_data/research/`。完成独立同窗验证和显式采用前，不得被 LGBM 周训或自动晋级顺带替换正式 style-fit。
- 当前基础特征版本：`stock_selection_supervised_features_v1`
- 当前标签版本：`style_fit_shadow_label_trader_aligned_v1`
- 当前结构：`stable / trend / opportunistic / explorer` 各自 1 个监督式影子模型，可共享基础特征主干，也可按 trader 增减特征列。
- 当前正式用途：在监督式来源、模型、单票特征、标定信息齐全时，小权重混入 LGBM 主分；当前默认 `style_fit_formal_blend_weight=0.10`。
- 回退纪律：
  - 正式混分启用时，缺模型、缺单票特征、缺标定或来源不是 `supervised_shadow_model`，必须 fail-fast 并写明缺口，禁止回退纯 LGBM 分位排序冒充混分结果。
  - 监督式 shadow 重训失败时，必须保留上一版成功 shadow 元数据并显式写 `style_fit_shadow_status=stale_previous_version_kept`，禁止清空 registry / manifest 追踪字段。
  - 禁止回退旧启发式规则。
  - 禁止直接进入真钱裁决或 RL 真值标签。
- 训练与读板纪律：
  - 正式 `stock_selection` 成功写出完整 4-trader canonical 快照后，才允许刷新 `runtime_data/tmp/style_fit_shadow_report_last.json`；partial trader 快照必须显式跳过刷新。
  - 若当前 formal selector current 是 registry `current` 组装出的 4-trader mixed current，研究挑战者也必须按这个 mixed current 一次性产出 4 个 trader 的 shadow artifact；本次 full-scope manifest 具备完整四席 trader、label、feature scope 与 horizon 上下文时必须优先使用本次 manifest，只有 targeted/partial manifest 上下文不完整时才允许由完整 registry mixed metadata 补齐，不得退化成单席训练或拼接新 selector ID 与旧逐席上下文。
  - 若 LGBM full-scope 周训为本次新 selector 生成隔离 style-fit 候选，则候选的 selector ID、逐席标签/时域/特征上下文必须全部来自本次 full-scope manifest；incumbent registry metadata 只允许用于失败回退，禁止把旧逐席上下文与新 selector ID 拼接成伪血缘。
  - 监督式 `style_fit shadow` 的训练标签为 `style_fit_shadow_label_trader_aligned_v1`；`sample_weight_policy_by_trader / sample_weight_summary_by_trader` 必须留痕。
  - 特征、标签和样本权重必须作为同一训练行统一排序与切分；禁止只排序特征矩阵后复用原顺序标签或权重。
  - `v3` 内部验证必须按唯一 `as_of_date` 的后 20% 完整交易日切分；训练侧只允许 `as_of_date < validation_start_date` 且 `label_exit_date < validation_start_date` 的行。验证完成后部署 pipeline 用全部已成熟样本重新拟合；内部单切分 `validation_corr` 只用于诊断，不得冒充独立晋级证据。
  - research-only 候选重训必须通过现有训练服务的显式 `training_as_of_date / artifact_dir / model_dir` 写入受控研究命名空间；禁止把未登记候选写入正式模型或 `runtime_data/style_fit_shadow_supervised/` 后依赖“暂不 adopt”。registry 兼容扫描只允许发现当前训练设计版本。
  - 历史 research-only 重训必须显式留痕 `selector_as_of_date / training_as_of_date / window_start_date / label_maturity_policy`，且 model/artifact 目录都必须位于 `runtime_data/research/`；`selector_as_of_date` 只表示输入 selector manifest 的日期，`training_as_of_date` 才表示标签成熟截止日，二者不得用一个通用 `as_of_date` 互相替代。训练窗口锚定 `training_as_of_date`，只有实际交易索引中的标签退出日不晚于该日期的样本才可进入训练。candidate manifest 还必须留分 trader 成熟标签丢弃数，并在 `selection_sample_stats` 留存纳入窗口的 canonical 选股快照文件数、稳定聚合内容 SHA256 与哈希策略；`selector_manifest_path`（或兼容别名）缺失时必须 fail-closed，不得训练或写入新的 artifact；禁止用自然日粗减 horizon、写入正式模型目录、缺失输入内容身份或使用评估窗内尚未成熟的未来结果。
  - style-fit 三臂历史研究只允许复用 `replay_weekly_stock_selection_history.py` 与既有 snapshot replay，通过 `research-compare`、隔离快照目录和显式 runtime adapter 注入 style-fit manifest/权重；`production_current / research_challenger / off` 的 selector 唯一事实源都是 registry 当前 4-trader mixed current，selector manifest 只是可选的一致性证明。`production_current` 与 `research_challenger` 必须分别显式传当前生产与隔离研究 style-fit manifest，`off` 只将同一 selector 配置上的 style-fit 权重置为 0；请求身份必须包含 LGBM、style-fit manifest、四席模型的内容哈希及 blend weight。冻结 LGBM 若消费 `market_env_*` 特征，还必须逐席恢复训练时 `market_env_model_version_id`：manifest 自带绑定时直接使用；历史 manifest 缺失时只允许通过现有 replay CLI 的显式逐席 JSON 参数补齐；两者冲突、消费席位缺绑定或绑定未进入 selector config/request identity/fingerprint 时必须 fail-closed。研究覆盖不得修改 pickle、正式 registry、正式 history 或正式 style-fit latest。
  - `style_fit_shadow_report(supervised_bound)` 只读监督式模型推理结果；模型缺失、加载失败或单票特征不可用时，只能显式写 `missing_supervised_shadow_model`。
  - 缺 trader 级标定信息时，只能显式写 `missing_supervised_calibration` 并降低证据等级，不得回退固定人工归一化。
- registry metadata 必须能追踪：
  - `style_fit_source_mode`
  - `style_fit_shadow_version_id`
  - `style_fit_shadow_design_version`（新候选与后续显式采用版本必须写；历史 current 可按 artifact 留痕兼容）
  - `style_fit_shadow_label_version`
  - `style_fit_shadow_artifact_path`
  - `style_fit_shadow_status`
  - `style_fit_shadow_refreshed_at`
- formal retrain 约束：不允许默认退化成`只吃某个 targeted manifest`的单 trader shadow，并把该结果冒充 formal current 对应的正式 shadow。

### 2.3 `held_action_shadow_supervised`

- 状态：`retired`（2026-07-14）。
- 退役原因：现存 2026-04-24 sklearn `1.8.0` 产物在当前 sklearn `1.9.0` 运行环境出现兼容性告警，且四个 trader 的历史验证相关性未提供继续使用的证据。
- 当前运行边界：`held_action_score_report` 可保留“已退役、无评分”的只读状态，但不得加载监督模型、不得回退成规则评分、不得生成 `formal_candidate` 同向证据。
- 当前产物入口：仅保留 `runtime_data/tmp/held_action_shadow_training_last.json` 的退役标记；旧模型、manifest、history 与派生读板不再作为运行时资产。
- 审计留痕：已退役版本为 `held_shadow_all4_trend_exit_pressure_feature_bridge_v1`，训练时间 `2026-04-24T13:53:50.064207`；物理产物删除前的路径为 `models/held_action_shadow_supervised/{stable,trend,opportunistic,explorer}__held_shadow_all4_trend_exit_pressure_feature_bridge_v1.pkl`。
- 新模型准入：没有自动训练入口。只有用户再次明确授权，并证明训练数据、标签、版本契约和独立质量验证足以支持该只读职责时，才能新建模型；新产物不得自动进入正式持仓裁决、下单、Team Gate 或 RL label。

### 2.4 `rl_trader_training`

- 状态：`formal`；trend 的 observation 生命周期迁移仅在当前工作区定义，尚未发布到正式 `/opt/trad_release`。
- 工作区下一版正式 challenger observation：trend=`d1_observation_v14_execution_quantity_candidate`；stable、opportunistic、explorer=`d1_observation_v11_global_market_env_candidate`。
- 工作区 rollback：trend 保留 `d1_observation_v11_global_market_env_candidate`；其他席位不增加 rollback。
- Docker 当前 incumbent registry 实际仍为四席 v11；本次契约修改不改 registry、模型、latest 或账户，也不代表 v14 冠军已产生。
- 当前冠军实际 observation：
  - `stable / trend / opportunistic / explorer`：`d1_observation_v11_global_market_env_candidate`
- 上一正式历史版本：`d1_observation_v8_sector10`
- 历史兼容版本：`d1_observation_v5`、`d1_observation_v3`
- 历史实验冻结版本：`d1_observation_v7_behavior5_market4`
- 历史缺陷 probe：`d1_observation_v6_market4_probe`
- 当前正式冠军注册表：`runtime_data/trader_rl_incumbent_registry.json`
- 当前生产消费阶段：`phase2_trader_rl_incumbent_basket_serving`
- 当前正式读法：
  - 新训练、新文档、新测试必须通过 trader-aware 正式版本解析；不得把某一席版本硬套给全部四席。
  - 2026-07-30 stable、trend、explorer 的一次性 v10.3→v11 确定性迁移仍是历史事实；它不代表本次 trend v14 生命周期变更已发布。
  - trend v14 的正式版本切换只有在候选 runner 发布、现有 v11 incumbent 仍可 serving、plan export 与双 seed recent F25D 入口均通过后才算运行时闭环；schema 映射变化本身不等于冠军替换或收益改善。
  - v10.3 源 artifact 只作不可被消费者索引的历史审计副本，不在 incumbent/bootstrap registry，也不在正式 serving 白名单。即使 registry 被误指回 v10.3 也必须 fail-closed；灾难恢复需要显式修改版本契约和 registry，不存在自动或静默回退。
  - 历史 run 不追改名；回放旧产物时按 manifest 原值解释。
  - `d1_observation_v6_market4_probe` 缺少股性字段，只可解释历史 probe。
  - `d1_observation_v7_behavior5_market4` 只可解释历史实验，不得恢复为默认正式。

### 2.5 `market_env_training`

- 状态：`formal`
- 当前模型家族版本：`market_env_kmeans_transformer_v1`
- 当前特征口径版本：`market_env_feature_profile_v5_active_pointer`
- 当前 active profile：`index_core_v5`
- 当前 manifest 版本：`market_env_training_manifest_v1`
- deprecated 历史 profile：`index_core_v2 / index_core_v3 / index_core_v4`
- 当前正式入口：
  - `zservices/market_env/training_runtime.py`
  - `zservices/market_env/daily_facts_runtime.py`
- 当前治理验证入口：
  - `tools/diagnostics/build_market_env_validation.py`
- 红线：
  - 正式 latest 默认应与 `index_core_v5` 对齐。
  - 未来新 profile 必须先走候选 pointer + 只读验证，再决定是否晋级。
  - 不允许为候选 profile 另写一套私有训练/验证脚本。
  - `market_env_model_label_repair_design_review` 只允许作为只读设计草案：可提出候选 label/profile/manifest 名称，但不得改变当前正式模型家族、特征口径、active profile、manifest、latest/history 或消费者接线。
  - `market_env_shadow_training_spec_review` 只允许定义影子训练规格和隔离产物草案；在没有显式 shadow run 命令、candidate manifest、shadow validation 和回退评审前，不得改正式 active pointer。

### 2.6 `sector_env_training`

- 状态：`formal`
- 当前校准版本：`sector_env_calibration_v1`
- 当前 summary 特征版本：`sector_summary_features_v1`
- 当前 manifest 版本：`sector_env_training_manifest_v1`
- 当前正式入口：
  - `zservices/market_env/sector_env_training_runtime.py`
  - `zservices/sector/sector_validation_service.py`
  - `tools/diagnostics/build_sector_env_validation.py`
- 当前治理验证入口：
  - `runtime_data/sector_env_validation_last.json`
  - `tools/diagnostics/build_sector_env_validation.py`
- 人话：这是板块环境轻量校准，不是另一个重模型。

### 2.7 `stock_selection_supervised`

- 状态：`retired_history_only`
- 当前设计版本：`stock_selection_supervised_baseline_v1`
- 当前特征版本：`stock_selection_supervised_features_v1`
- 当前标签版本：`label_v2_open_open_h5`
- 当前用途：只解释旧产物和历史结果，不参与正式选股主链。

## 3）版本差异只读索引

- selector 特征版本：
  - `stock_selection_features_v2`：基础 OHLCV 排序特征。
  - `stock_selection_features_v3`：增加基本面、行业、融资融券。
  - `stock_selection_features_v4`：增加财务 PIT、更多正式 SSOT 特征。
  - `stock_selection_features_v5`：历史正式版本，加入市场阶段、板块热度、股性、风险收益比和旧弱板块资金流字段。
  - `stock_selection_features_v6_sector_top3`：历史正式版本，移除旧弱板块资金流字段，加入 Top3 板块资金流主干。
  - `stock_selection_features_v11_structure_stable_heat`：历史正式版本；四个 trader 共享 `structure_pullback_quality / structure_distribution_risk_score`，`stable` 额外启用 `relative_strength_20d / volume_ratio_10d`。
  - `stock_selection_features_v11_1_energy_profile_trader_specific`：当前正式版本；stable 保留 v11 边界并排除 energy profile，trend/opportunistic/explorer 在结构底座上启用 5 个 energy profile 字段。
  - `stock_selection_features_v12_adjusted_price_dual_view_candidate`：隔离候选版本；连续价格由 raw OHLC 与同日 adj_factor 精确构造，volume/amount 与交易执行尺度仍保持 raw，不能自动替代 v11.1。
- selector 标签版本：
  - `label_v6`：历史标签族，`explorer=discovery_balance_v2`。
  - `label_v7`：当前标签族继续按 trader 个性标签版本演进；`explorer_repair_horizon_confirmation_v1` 是 explorer 的待采纳强修复确认候选，历史 `structural_repair_v1` 仍是当前 registry 可见的较宽修复确认语义。
  - 2026-07-21 复核补充：registry current 仍挂 `structural_repair_v1`；最新 `baseline_shared -> explorer_label_only_delta` 运行时补证因两侧最终标签语义相同而无效，不能作为 targeted adopt 或 RL fixed-pool 的依据。下一步必须先建立有明确有效标签差异的同窗 selector A/B。
- RL observation：
  - `d1_observation_v3`：历史 artifact 兼容命名。
  - `d1_observation_v5`：旧正式主线，含股性 5 维和旧弱板块资金流。
  - `d1_observation_v8_sector10`：上一正式历史版本。
  - `d1_observation_v9_sector13`：上一正式主线，加入 Top3 板块资金流字段。
  - `d1_observation_v10_2_raw_env_sector_raw`：candidate 对照线，使用 `market21 + sector7` 连续原始事实，不读取三类 sector 状态码。
  - `d1_observation_v10_3_raw_env_sector_facts`：已退出四席正式 serving，只用于解释历史 artifact；保留 `stock_behavior` 5 维与 `sector13` 主干，并把 market_env 切到 raw facts，同时新增 `market_index_volume_ratio_20d / volume_ratio_10d / relative_strength_20d`。
  - `d1_observation_v11_global_market_env_candidate`：四席当前统一正式输入结构；字段事实与 v10.3 相同，仅把每个 slot 重复的 16 个同日 MarketEnv facts 收敛为 seat 全局一份，维度由 597 降至 485。2026-07-30 已完成三席确定性权重迁移与正式复验，迁移不创造新收益证据。迁移 artifact 的不足 8-slot 输入必须明确失败，禁止近似执行或切换旧模型。
  - `d1_observation_v6_market4_probe`、`d1_observation_v7_behavior5_market4`：历史实验版本，只用于解释旧 run。
- market_env profile：
  - `index_core_v2 / v3 / v4`：历史复盘和候选对照。
  - `index_core_v5`：当前正式 active profile。
- 详细历史：
  - selector 实验：`docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`
  - LGBM 主线：`docs/architecture/LGBM_MAINLINE_ARCHIVE.md`
  - RL 主线：`docs/architecture/RL_DIAGNOSTICS_AND_TRADER_ARCHIVE.md`
  - market / sector 主线：`docs/architecture/RL_ENV_AND_PROBE_ARCHIVE.md`

## 4）升级同步清单

- 总原则（RL observation / serving 版本升级，强约束）：
  - 优先使用统一正式版本来源，不允许在训练、serving、registry、周训 schedule、手工正式训练兼容外壳里各自硬编码一份版本号。
  - 当前 RL observation 的统一正式来源以 `share/contracts/model_version_contracts.py` 的 trader-aware 正式版本解析为准；`RL_OBSERVATION_SCHEMA_VERSION_FORMAL` 只保留 v10.3 历史常量语义，不代表可服务回退版本。
  - 人话：以后改某席 RL 正式输入版本，第一步不是`全仓库搜字符串逐个改`，而是先改统一按席位来源，再检查该席正式消费者是否一起对齐。
  - 清单不是主同步机制，只是兜底复核。真正的主同步机制应是：
    - 统一正式版本来源；
    - 训练 / serving / registry / plan export 共用同一版本契约；
    - 契约测试在漏同步时直接 fail-fast。
  - 若某 trader 的 observation 正式版本已升级，但正式 `runtime_data/trader_rl_incumbent_registry.json`、RL serving 或 `reports/trader_plans/*` 仍引用该席旧签名，必须视为`该席主链未完成迁移`，不得宣称升级完成。
  - 当前已确认的真实故障模式（必须写进排查心智）：
    - 训练默认版本已切新；
    - 但 incumbent registry / serving 仍保留旧 `observation_schema_version` 与旧 `feature_count`；
    - 结果是 `trader plan export` 或 formal 训练 preflight 在 live observation 注入时触发 `observation_contract_vector_mismatch`，随后 `plan_input_consistency` 阻断 formal 训练。
  - 验收时必须至少补三类核对：
    - 训练产物 manifest：`observation_schema_version / observation_contract.feature_count`
    - 正式 incumbent registry：4 个 trader 各自的 `signature.observation_schema_version / observation_feature_count`
    - 正式 plan / serving 链：最新 `reports/trader_plans/<date>` 不再引用旧 observation 签名，且 `trader_plan_export` 可成功走完整链路
- RL 正式版本升级完成的最小判断标准：
  - 只改 trader-aware 正式版本映射但 registry 仍是该席旧 observation，视为未完成。
  - 只改训练默认 schedule 但 serving/plan export 仍走旧签名，视为未完成。
  - 只有`训练默认值 + serving + registry + plan export + 契约测试`一起对齐，才算正式完成升级。
  - 若 observation 输入已调整并声明为新的正式版本，但尚未产出该版本的首批正式冠军，也不得宣称`最新版正式冠军已就位`。

- `stock_selection_lgbm_ranker` 变更时至少同步：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
  - `docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`
  - `share/contracts/model_version_contracts.py`
  - `share/contracts/stock_selection_feature_supply_registry.py`
  - `zservices/training/lgbm_training_runtime.py`
  - `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
  - `tools/adopt_stock_selector_lgbm_candidate.py`
  - `zservices/trading/stock_selector_config_registry.py`
  - 相关 manifest / registry / 默认值 / 契约测试。
- `style_fit_shadow_supervised` 变更时至少同步：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - selector registry metadata
  - `zservices/training/style_fit_shadow_training_service.py`
  - scheduler refresh / registry / report 相关测试。
- `held_action_shadow_supervised` 变更时至少同步：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - latest / history / manifest 说明
  - `zservices/training/held_action_shadow_training_service.py`
  - held report / formal candidate evidence / prune 回退相关测试。
- `rl_trader_training` 变更时至少同步：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - `share/contracts/model_version_contracts.py`
  - `config/training_schedule.json`
  - `zservices/training/rl_training_runtime_observation.py`
  - `zservices/training/rl_serving_runtime_observation.py`
  - `zservices/training/rl_serving_runtime.py`
  - `zservices/training/rl_training_runtime.py`
  - `tools/run_rl_training_from_schedule.py`
  - `runtime_data/trader_rl_incumbent_registry.json` 当前引用的正式签名是否仍兼容（人话：正式冠军登记若还是旧 observation，就不能跳过）
  - `reports/trader_plans/*` 最新窗口是否可成功刷新并吃到当前 serving 契约
  - 相关 RL 契约、manifest、serving、plan export、边界测试。
- `market_env_training` 变更时至少同步：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/RL_ENV_AND_PROBE_ARCHIVE.md`
  - `zservices/market_env/training_runtime.py`
  - `zservices/market_env/daily_facts_runtime.py`
  - market env validation 测试。
- `sector_env_training` 变更时至少同步：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/RL_ENV_AND_PROBE_ARCHIVE.md`
  - `zservices/market_env/sector_env_training_runtime.py`
  - `zservices/sector/sector_validation_service.py`
  - `tools/diagnostics/build_sector_env_validation.py`
  - sector env validation 测试。

## 5）测试模型目录边界

- `models/test/models` 与 `models/test/metadata` 只允许作为测试/研究产物临时落点，不是正式模型入口。
- 正式消费者只能通过正式 registry / snapshot / manifest 找模型：
  - selector：`runtime_data/stock_selector_registry__global.json`
  - RL incumbent：`runtime_data/trader_rl_incumbent_registry.json`
  - RL serving 运行时：`runtime_data/trader_rl_incumbent_registry.json` 指向的 manifest 与 artifact persistence；不得把 snapshot 当作第二个运行时读取源。
  - serving/model snapshot：`serving_model_snapshots`、`runtime_data/model_snapshots`，只作为最近两代的工作区恢复锚点与人工审计导出；当前目录受 `.gitignore` 管理，不是已提交的 Git 恢复资产。现有 metadata 中 `git_export_path` 是兼容字段名，不能解释为 Git 已持久化。
- 新生成的 RL recovery bundle 固定只包含：模型 artifact、artifact metadata、`manifest.json`、存在时的 `selection_symbols.json`、`recovery_bundle.json`（其中记录当次原始 registry entry、来源路径、文件大小与 SHA-256）。模型 artifact、metadata 和 completed `manifest.json` 是必需文件，任一缺失或 manifest 非 `completed` 时同步必须 fail-closed；已有同 artifact 的 bundle 若文件缺失、大小或 SHA-256 不一致，下一次同步必须原地重建。不得复制整棵 `training_run`，尤其不得把 `formal_reference_eval`、replay、Optuna trial 或其他 research 目录混入 recovery bundle。recovery snapshot 资格还必须按 trader_type 复核 manifest 的 observation lifecycle：已退出该席正式/回退白名单的历史版本不得继续占用 current/previous 槽位；候选 manifest、模型 artifact 和 metadata 必须在清理旧 bundle 前全部校验通过，任一失败时既有索引和恢复资产保持不变；相同 artifact_id 若切换到新的 manifest，必须重建 bundle，不能静默复用旧 manifest。
- recovery bundle 的恢复流程必须先把 artifact / metadata 恢复到 persistence，再由 bundle 内原始 registry entry 与 manifest 恢复或核验 registry；它不改变正常 serving 的读取路径。
- 既有整棵 `training_run` snapshot 是历史恢复锚点：在完成 index、registry、训练历史和文档引用的只读盘点，并获得用户单独确认前，不得自动迁移、覆盖或删除。获批迁移时，历史 bundle 必须额外记录旧 snapshot index 行与由 manifest 兼容签名重建的最小 registry 输入；后续清理只能按“先新增瘦身 bundle、再隔离恢复验证、最后分批删除”的方式进行，避免恢复锚点断链或形成两套 current。
- RL 训练产物清理必须先保护 `runtime_data/trader_rl_incumbent_registry.json` 当前引用的 `runtime_data/training_runs/*`，并保护 `runtime_data/training_history.json` 仍引用的历史 run，再按最近 formal / smoke / 时间窗口判断清理候选；不得把当前 serving / 回滚锚点或训练历史断链成普通过期 run 删除。
- RL `run_receipts` 只允许先做人工复核分类；普通训练 `rl_training_runtime__trader_rl_training__start/finish` 可用窄范围 review 单独列候选，但 `exception`、`rl_reward_regression`、`rl_training_batch` 以及命中 incumbent/history/active/high-budget/docs/stable pointer 的 receipt 不得混入第一批删除口径；本清理脚本 `--apply` 默认仍不删除 `run_receipts`。
- 测试产物不得长期堆积在 `models/test/models` 与 `models/test/metadata`。
- 若测试必须保留证据，应优先写入 `runtime_data/test/...`，并明确标注 `research_only` 或 `test_artifact`。
- `models/test/stable_exit_protection_semantics_v1*` 当前按 `research_only_do_not_delete_without_archive` 理解；删除前必须确认 README、本总表、runtime_data/test 研究证据是否仍引用。

## 6）新窗口最短阅读顺序

1. `README.md` 的`当前正式模型版本入口`
2. 本文件
3. `share/contracts/model_version_contracts.py`
4. `share/contracts/stock_selection_feature_supply_registry.py`
5. 对应训练入口、registry、manifest 或 archive

## 7）验收标准

- 文档验收：
  - README 保留本文入口。
  - 本文能说清当前正式版本、机器状态入口、升级同步点和历史红线。
- 代码验收：
  - 主要训练产物 manifest 能写出对应语义版本。
  - registry / latest / manifest 能追踪系统真实读取版本。
- 交接验收：
- 新窗口 AI 不读聊天记录，也能说对`当前正式版本 + 机器状态入口 + 哪些历史版本不得恢复为默认正式`。
