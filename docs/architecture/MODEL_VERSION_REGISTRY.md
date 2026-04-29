<!--
文件路径：docs/architecture/MODEL_VERSION_REGISTRY.md
文件名：MODEL_VERSION_REGISTRY.md
文件职责：集中记录项目内主要训练模型/校准模型的正式版本、候选版本、版本差异、升级同步清单与历史命名漂移说明。
-->

# MODEL_VERSION_REGISTRY

## 0）文档目标

- 我们想做什么（目标）
  - 给 `LGBM / RL / market_env / sector_env / supervised baseline` 建立统一版本总表。
- 为什么要做（贴近赚钱）
  - 版本号如果散落在 README、脚本、测试、manifest 各处，新窗口 AI 很容易拿错模型、看错训练结果，直接影响“这版到底更会不会赚钱”的判断。
- 做完如何判断有没有用（可执行验收）
  - 新开窗口只看 `README.md` + 本文档，就能回答：当前正式版本是什么、候选版本是什么、改版本必须同步哪些文件。

## 1）总原则

- 版本治理三层结构（强约束）
  - `README.md`
    - 只放“当前正式版本入口 + 本文档链接 + 升级同步提醒”
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
    - 负责完整演进史、版本差异、同步清单
  - `share/contracts/model_version_contracts.py`
    - 负责代码级 SSOT 常量
  - `share/contracts/stock_selection_feature_supply_registry.py`
    - 负责特征供给方式与就绪状态 SSOT（人话：告诉新 AI 某个特征是提前派生、共享历史，还是只能临时算）

- 升级版本时必须同步的内容
  - 文档：`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、当前 fix 文档
  - 配置：正式 `config/*.json`
  - 代码：训练入口 / manifest 落盘 / adopt
  - 测试：契约测试 / 默认值测试 / manifest 留痕测试

- 统一总表 + 各模型机器状态文件（强约束）
  - 统一人读总表继续固定为：`docs/architecture/MODEL_VERSION_REGISTRY.md`
  - 各模型机器状态文件继续各自维护，不强行合并成一个大 JSON
    - selector：`runtime_data/stock_selector_registry__global.json`、`runtime_data/stock_selector_factor_matrix.json`
    - RL：`runtime_data/trader_rl_incumbent_registry.json`
  - 同步纪律：只要正式模型版本、正式 manifest、per-trader scope、label family 或训练 profile 发生变化，必须在同一次改动里同时更新：
    - 对应机器状态文件
    - 本总表当前正式版本入口
    - `README.md` / `PROJECT_CONTRACTS.md` 中引用到的正式入口
  - 人话：机器文件负责“系统真正在读哪一版”，总表负责“人一眼看懂现在是哪一版”；两边必须一起改，避免一边已经换版、另一边还停留在旧说法。

- `models/test` 测试模型目录边界（2026-04-29，DS-003M）
  - `models/test/models` 与 `models/test/metadata` 只允许作为测试/研究产物临时落点，不是正式模型入口。
  - 正式消费者只能通过正式 registry / snapshot / manifest 找模型：
    - selector：`runtime_data/stock_selector_registry__global.json`
    - RL incumbent：`runtime_data/trader_rl_incumbent_registry.json`
    - serving/model snapshot：`serving_model_snapshots`、`runtime_data/model_snapshots`
  - 测试产物不得长期堆积在 `models/test/models` 与 `models/test/metadata`；若测试必须保留证据，应优先写入 `runtime_data/test/...`，并明确标注 `research_only` 或 `test_artifact`。
  - 若确认对象无正式消费者、无 current registry / snapshot / 当前文档引用、无活动进程读取、且不承担回滚或复盘职责，可以按小批安全删除；是否备份由对象价值决定，不默认升级成第二套永久 registry。
  - `models/test/stable_exit_protection_semantics_v1*` 当前仍按 `research_only_do_not_delete_without_archive` 理解；它们被 README / 本总表 / runtime_data/test 研究证据引用，不得套用普通测试残留清理结论。
  - 人话：看到 `models/test` 先当“测试垃圾桶/研究证据区”，不要当赚钱主模型；真正决定系统用哪版模型，看 registry 和 snapshot。

## 2）当前正式版本入口

- `stock_selection_lgbm_ranker`
  - 状态：`formal`
  - 当前设计版本：`stock_selection_lgbm_fix_lgbm_2_v1`
  - 当前特征版本：`stock_selection_features_v6_sector_top3`
  - 当前训练标签族版本：`label_v7`
  - 当前训练 profile：以 `runtime_data/stock_selector_registry__global.json::current.metadata.training_profile_id` 为准；当前为 `stock_selection_lgbm_fix_lgbm_2_v1__tw18_vw4_te4__tdon_84_0.35_2.00__mswon_market_state_soft_v1__stable:shared_scope_all_traders__trend:fx_gap_up_freq_20d_long_upper_shadow_freq_20d_long_lower_shadow_freq_20d_turnover_spike_freq_20d_return_skew_20d__opportunistic:shared_scope_all_traders__explorer:shared_scope_all_traders`
  - 当前正式训练参数：
    - `train_window_months=18`
    - `val_window_months=4`
    - `test_window_months=4`
    - `sample_time_decay=enabled(half_life_days=84, weight_min=0.35, weight_max=2.0)`
    - `market_state_weight=enabled(profile=market_state_soft_v1)`
  - 人话：这是原 `fix-lgbm-2` 收口后继续演进出的当前训练主线设计；以后先认 `design_version + feature_set_version + label_family_version + registry current.training_profile_id`，当前默认正式口径仍是 `18m`，但 profile 已同时绑定验证窗口、时间衰减、市场状态软加权和 per-trader feature scope。
  - 运行时提醒（2026-03-27）
    - 训练契约已经升级到 `label_v7`
    - 但当前运行时已 adopted 的 selector 是否已经吃到 `label_v7`，仍要看 `runtime_data/stock_selector_registry__global.json`
    - 当前 registry 已切到 `2026-04-23` 这批 LGBM manifest；若未来回滚到 `2026-03-26` 那批 manifest，对应的就是旧 `feature_set_version=stock_selection_features_v5 / label_family_version=label_v6` 产物
    - 正式周训成功后，应自动更新 `runtime_data/stock_selector_registry__global.json`
    - 同时会生成 `runtime_data/stock_selector_auto_promotion_last.json`，用于 UI “已知悉”通知，不阻塞已生效版本
  - `label_v7` 的新增语义
    - `explorer` 默认标签族从 `discovery_balance_v2` 升级为 `structural_repair_v1`
    - 这次只改 explorer 标签语义，不改共享历史扫描机制
    - 自 `2026-04-06` 起，正式特征口径升级到 `stock_selection_features_v6_sector_top3`
    - 人话：这轮是“学什么更像修复赚钱”，不是“多接一堆新数据”
  - 当前供给状态提醒（2026-03-26）
    - `stock_behavior`：业务上属正式主链，但当前本地派生层需先补物化
    - `sector` 热度/资金流：当前先按 `candidate/partial` 管理，不直接作为 formal gate 硬依赖
  - `per-trader feature_scope_by_trader` 治理提醒（2026-04-13 起纳入正式规划，2026-04-16 起已有第一条正式个性 scope）
    - 当前正式状态：同一 `design_version / feature_set_version / label_family_version` 主干继续共用，但 registry 已允许并记录 trader 个性 scope。
    - 当前正式 registry：`runtime_data/stock_selector_registry__global.json`
    - 当前正式版本：`lgbm_ranker__2026-04-23__selector_explorer_repair_horizon_confirmation_v1_targeted_adopt_20260424_091051`
    - 当前正式 `feature_scope_by_trader`：`trend=trend_minus_legacy_noise_keep_core_v1`，`stable / opportunistic / explorer=shared_scope_all_traders`
    - 当前正式 `label_version_by_trader`：`stable=label_v7_industry_neutral_stable_return_first_compounding_v1_h12`，`trend=label_v7_industry_neutral_trend_retention_v2_h10`，`opportunistic=label_v7_industry_neutral_opportunistic_style_horizon_weighting_v1_h5`，`explorer=label_v7_industry_neutral_explorer_repair_horizon_confirmation_v1_h5`
    - 当前证据结论：`stock_behavior` 恢复回来的 3 个股性因子（`amplitude_mean_20d / limit_up_like_freq_60d / crash_tail_ratio_20d`）都没有表现出“全局删除后 4 个 trader 最终赚钱同步变好”的证据
    - 下一阶段方向：继续保持主干共用，但按账本小步增加已验证的 shared scope 或 per-trader scope。
    - 人话：同一版 selector 可以还是同一家族版本，但必须明确写清楚：`stable / trend / opportunistic / explorer` 实际各自吃了哪些因子，不能再默认“四个人同吃一套题”
    - 强制留痕（实现时必须补齐）
      - 训练 manifest：`feature_scope_by_trader / feature_scope_signature_by_trader / scope_evidence_run_ids / scope_decision_note`
      - 公平配对实验：`paired_control_run_id / paired_control_role / stock_selection_quality_frozen_snapshot_path`
      - registry / adopt：至少能查到当前正式 selector 的 `feature_scope_by_trader`
      - 计划侧 `plan_metadata.stock_selection`：至少能看到当前计划依赖的 `feature_scope_by_trader`
      - `style_fit shadow`：registry metadata 还必须能查到 `style_fit_source_mode / style_fit_shadow_version_id / style_fit_shadow_label_version / style_fit_shadow_artifact_path / style_fit_shadow_status / style_fit_shadow_refreshed_at`
    - 兼容期默认值
      - 若尚未切到真正的 per-trader 输入，必须显式写 `feature_scope_by_trader=shared_scope_all_traders`
      - 禁止留空；否则新窗口 AI 容易误判为“系统已经做了分 trader 输入”
      - `style_fit shadow` 当前只允许监督式元数据；历史旧值或缺字段必须在 registry bootstrap / adopt 时规范化为 `style_fit_source_mode=supervised` 与对应 `supervised_shadow::*` 追踪字段
  - `selector` 第 1 层统一矩阵（2026-04-24 收口）
    - 我们想做什么（目标）
      - 用一张统一人读表说清楚：当前 selector 共享底座是什么、4 个 trader 各自挂了什么个性覆盖、哪些旧路线已正式证伪。
    - 为什么要做（贴近赚钱）
      - 如果连“谁吃共享题、谁吃个性题、哪些坏题已经证伪”都说不清，后面就容易重复把坏路线推回前排，浪费训练时间，也会拖慢真钱层修复。
    - 做完如何判断有没有用（可执行验收）
      - 新窗口只看本节，就能回答：当前第 1 层 selector 已交接到什么程度、当前生产里每个 trader 实际吃哪一版、回滚时看哪里。
    - 共享底座
      - `shared_selector_base.selector_engine=lgbm_ranker`
      - `shared_selector_base.feature_scope_id=shared_scope_all_traders`
      - `shared_selector_base.training_profile_id=stock_selection_lgbm_profile_18m_td84_msw_soft_v1`
      - `shared_selector_base.feature_set_version=stock_selection_features_v6_sector_top3`
      - `shared_selector_base.label_family_version=label_v7`
      - `shared_selector_base.traders_using_shared_feature_scope=stable / opportunistic / explorer`
      - 人话：当前还是“一套正式底座”为主，只对已经证明有用的 trader 做小步个性覆盖。
    - 当前生产矩阵
      - `stable`
        - 当前职责：偏复利、偏中长稳收益的 selector 个性标签覆盖。
        - 共享/个性：继承共享 feature scope，个性覆盖 `label_version=label_v7_industry_neutral_stable_return_first_compounding_v1_h12`
        - 当前生产模型：`/app/models/stock_selection_lgbm_ranker/stable__selector_quality_repair__lgbm_train_20260426_023300.pkl`
        - 当前 override：`label_version`
        - 当前证据状态：已 adopt 进入生产
      - `trend`
        - 当前职责：偏趋势延续、降低旧高噪声股性因子干扰。
        - 共享/个性：个性覆盖 `feature_scope_id=trend_minus_legacy_noise_keep_core_v1`，并沿用 `label_v7_industry_neutral_trend_retention_v2_h10`
        - 当前生产模型：`/app/models/stock_selection_lgbm_ranker/trend__selector_quality_repair__moe_train_20260416_210150.pkl`
        - 当前 override：`feature_scope + label_version`
        - 当前证据状态：已 adopt 进入生产
      - `opportunistic`
        - 当前职责：偏短中周期弹性机会、但抑制 20d/60d 深回撤坏票。
        - 共享/个性：继承共享 feature scope，个性覆盖 `label_version=label_v7_industry_neutral_opportunistic_style_horizon_weighting_v1_h5`
        - 当前生产模型：`/app/models/stock_selection_lgbm_ranker/opportunistic__selector_quality_repair__moe_train_20260423_133348.pkl`
        - 当前 override：`label_version`
        - 当前证据状态：已 adopt 进入生产
      - `explorer`
        - 当前职责：偏“错杀后修复、且后续还能跟随”的修复探索题。
        - 共享/个性：继承共享 feature scope，个性覆盖 `label_version=label_v7_industry_neutral_explorer_repair_horizon_confirmation_v1_h5`
        - 当前生产模型：`/app/models/stock_selection_lgbm_ranker/explorer__selector_quality_repair__moe_train_20260424_081520.pkl`
        - 当前 override：`label_version + targeted_adopt`
        - 当前证据状态：已 adopt 进入生产
      - 人话：现在不是 4 套乱模型，而是 `1` 套共享底座 + `4` 条 trader 各自已验证过的个性覆盖。
    - 当前回滚与定位入口
      - 正式 registry：`runtime_data/stock_selector_registry__global.json`
      - 机器矩阵：`runtime_data/stock_selector_factor_matrix.json`
      - 人读实验账本：`docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`
      - 第 1 层主线说明：`fix-jiaqiang-1.md`
      - 当前正式 manifest：`runtime_data/stock_selection_lgbm_ranker/2026-04-23_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260424_081520.json`
      - 人话：要看“系统现在真正在读哪版”看 registry；要看“这版为什么会变成这样”看机器矩阵和实验账本。
    - 当前已证伪 / 不再重复路线
      - 详细实验历史统一看：`docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`
      - 当前摘要：`explorer` 旧 `FScope-E`、`opportunistic` 旧 `FScope-O / label_o_tail_guard_007 / selector_opportunistic_front_row_drawdown_guard_v1`、`stable` 多条 S3-S6 近似标签路线均已记录为不 adopt 或不得默认重复。
      - `stable` 最新摘要：S5 `selector_stable_high_certainty_trade_quality_v1` 与 S6 `selector_stable_positive_rate_return_floor_v1` 都已完成 paired-control 且材料性负向；2026-04-26 S7 `selector_stable_return_first_compounding_v1` paired-control 材料性正向，并已人工显式 targeted adopt 到正式 stable，registry 当前 stable 模型为 `/app/models/stock_selection_lgbm_ranker/stable__selector_quality_repair__lgbm_train_20260426_023300.pkl`；S8 小幅/噪音带正向仅作备选，S9 工程未完成不计业务结论。
      - 加速摘要：S6 paired-control 已证明 candidate 可命中 `hit_reencoded`、换票解释可命中 `paired_control_shared_dataset_cache`；该结论只代表工程加速有效，不代表 S6 可 adopt。
      - 人话：版本登记只写“当前版本和关键红线”；不要在这里继续追加每轮选股流水，详细历史进 selector 实验账本。
    - 第 1 层当前业务结论
      - 当前第 1 层已经能稳定表达“共享底座 + trader 个性覆盖 + 已证伪路线 + 生产入口”。
      - 当前第 1 层还不等于“selector 彻底修完”；后续仍应优先继续找 `trend / stable / opportunistic / explorer` 中剩余弱项的下一条正向新假设。
      - 后续凡是单 trader adopt，必须同步更新：
        - `runtime_data/stock_selector_registry__global.json`
        - `runtime_data/stock_selector_factor_matrix.json`
        - `docs/architecture/MODEL_VERSION_REGISTRY.md`
        - `README.md` 与主线 fix 文档中引用到的当前生产入口
      - 人话：以后别再靠聊天记忆当前状态，统一以这张总表 + 两个机器文件为准。

- `stock_selection_supervised`
  - 状态：`retired_history_only`
  - 当前设计版本：`stock_selection_supervised_baseline_v1`
  - 当前特征版本：`stock_selection_supervised_features_v1`
  - 当前标签版本：`label_v2_open_open_h5`
  - 人话：这是历史基线，只保留解释旧结果，不再参与正式选股主链。

- `style_fit_shadow_supervised`
  - 状态：`formal_blend_enabled`
  - 当前设计版本：`style_fit_shadow_supervised_v1`
  - 当前特征版本：`stock_selection_supervised_features_v1`
  - 当前标签版本：`style_fit_shadow_label_trader_aligned_v1`
  - 迁移说明：历史 `style_fit_shadow_label_open_open_return_v1` 只代表普通 open->open 收益影子标签；自 `2026-04-18` 起，新训练的监督式 `style_fit shadow` 必须按 trader 角色对齐标签，尤其 `opportunistic=asymmetric_offense_v2`、`explorer=structural_repair_v1`。
  - 当前结构说明：这是 `stable / trend / opportunistic / explorer` 各自 1 个影子模型的集合，不是一个共享单模型；允许共享基础特征主干，但可按 trader 增减特征列。
  - 当前训练权重说明（2026-04-19 下午 adopt）：监督式 `style_fit shadow` 继续复用同一条训练链，但允许按 trader 记录 `sample_weight_policy_by_trader / sample_weight_summary_by_trader`；当前默认 `stable / trend / opportunistic=uniform_v1`，`explorer=explorer_repair_focus_v1`。人话：修复探索型现在会更重点学习“错杀后修复”的历史样本，而不是和其他 trader 永远吃同一份训练样本权重。
  - 当前读板标定说明：监督式读板优先使用各 trader 自己 artifact 内的分数分布标定，再生成 `fit / neutral / mismatch`；缺少标定信息时才允许回退固定 sigmoid。
  - 当前绑定纪律：正式排序允许在监督式来源门禁下按小权重混入 LGBM 主分；缺监督式模型、缺单票特征、缺标定或来源不是 `supervised_shadow_model` 时，必须回退纯 LGBM 分位排序，禁止回退旧启发式规则，也不得直接进入真钱裁决或 RL 真值标签。
  - 人话：它现在已经能小权重帮助正式选股，但仍不是新的下单主脑；证据缺了就退回纯 LGBM。

- `held_action_shadow_supervised`
  - 状态：`shadow_candidate`
  - 当前设计版本：`held_action_shadow_supervised_v1`
  - 当前特征版本：`held_action_shadow_features_v2`
  - 当前代码研究标签版本：`held_action_shadow_label_hold_quality_v3`
  - 当前正式 latest 标签版本：`held_action_shadow_label_hold_quality_v1`
  - 当前实现范围：4 个 trader 统一进入同一套监督学习 shadow 外壳；当前正式 latest 成熟度为 `stable / trend / opportunistic / explorer=trained`，样本不足时允许显式回退 `rule_shadow_baseline`，但不得长期演变为第二套平行方案
  - 当前训练结构：共享基础 held 特征主干 + per-trader 个性特征列 + per-trader 分数标定
  - 当前标签方向：
    - `trend`：正式 latest 仍读取 `trend_hold_quality_v1`；代码研究侧新增 `trend_hold_quality_frontloaded_risk_v2`，会把 `3d / 5d / 10d / 20d` 收益与对应风险惩罚一起计入，并额外惩罚前排回撤与短期连续走弱
    - `stable`：代码研究侧新增 `stable_exit_protection_semantics_v1`，会把 `5d / 10d / 20d` 的中期复利质量与回撤破坏一起计入，并在 `formal_plan_action_hint in {reduce, exit}` 且未来中期路径确实走弱时，有限下调 `hold_quality` 目标并提高样本权重；它当前只服务第 2 层 `research-only` 验证
    - `explorer`：以 `3d / 5d / 10d` 收益与对应风险惩罚构成 `hold_quality_score`
  - 当前产物纪律：
    - latest：`runtime_data/tmp/held_action_shadow_training_last.json`
    - history：`runtime_data/tmp/held_action_shadow_training_history/`
    - manifest：`runtime_data/held_action_shadow_supervised/*_held_action_shadow_manifest__*.json`
    - model：`models/held_action_shadow_supervised/*.pkl`
  - 当前正式 latest 指针：
    - `runtime_data/tmp/held_action_shadow_training_last.json -> runtime_data/held_action_shadow_supervised/2026-04-21_held_action_shadow_manifest__held_shadow_all4_replay_patch4_20260421.json`
  - 当前研究结论（2026-04-24，北京时间）：
    - `trend_held_exit_alignment_v1` 四阶段已完成，replay 有正样本，但 official latest 仍未修掉 `2026-04-23 / 603687.SH / formal=exit / model=keep`
    - 研究重训后系统级 `same_direction_count` 从 `5` 降到 `2`
    - 因此 `held_action_shadow_label_hold_quality_v2` 当前结论为 `research_only / not_adopt / do_not_point_latest`
    - `stable_exit_protection_semantics_v1` 已从 `code_prepared / evidence_pending` 推进到 `research_positive / evidence_chain_blocked_upstream / research_only`
    - 当前最新隔离 research 证据：
      - `runtime_data/test/stable_exit_protection_semantics_v1_rerun2_20260424T162313/tmp/held_action_formal_candidate_evidence_last.json`
      - `stable=held_action_count 67 / same_direction_count 21 / formal_candidate_allowed_count 21`
      - `runtime_data/test/stable_exit_protection_semantics_v1_rerun2_20260424T162313/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json`
      - 首页阻断原因固定为 `promotion_recommendation_blocked`，同时仍有 `profit_path_has_dominant_loss_layers` 与 `compare_new_dominant_loss_layers`
    - 结论：这条方向当前不是“先被证伪”，也不是“可正式 adopt”；它已经拿到研究正向，但仍被上游系统证据链阻断，不得指向正式 latest
  - 当前读板纪律：
    - 正式 held 解释报告优先读取监督式 shadow；缺模型、缺 manifest、缺特征或预测失败时，只允许回退 `rule_shadow_baseline`
    - 报告必须显式留痕：`held_action_source_mode / held_action_shadow_version_id / held_action_shadow_label_version / held_action_shadow_artifact_path / held_action_shadow_status / held_action_shadow_model_load_status`
  - 当前失败回退纪律：
    - 某次训练失败时必须保留上一版成功 artifact，并显式写 `stale_previous_version_kept`
    - 禁止因为本轮没训好就把消费者打回空白状态
    - 自 `2026-04-24` 起，成功训练后的 artifact 裁剪还必须保护“上一版成功 manifest”，避免刚跑完研究负向版本就发现上一版已被历史裁剪删掉、无法一键回退
  - 当前消费者边界：
    - 可读：held 读板、review case pack、AI 解释、只读诊断
    - 不可读：正式持仓裁决、最终下单、Team Gate 正式权重、RL 训练 label
  - 人话：它现在能帮系统更像“懂得该继续拿还是该减/退”，但还只是解释层助手，不是新的卖出主脑。

- 训练入口命名收口（2026-03-31）
  - 正式 `LGBM / supervised baseline` 训练实现已统一迁到 `zservices/training/lgbm_training_runtime.py`
  - 旧 `MOE` 命名训练入口已删除，后续所有正式说明、脚本、测试都只能使用新路径
  - 人话：以后看到旧 `MOE` 训练入口名称，只能把它当历史痕迹，不能再当可用代码入口

- `rl_trader_training`
  - 状态：`formal_plus_candidate`
  - 历史兼容版本：`d1_observation_v3`
  - 当前正式版本：`d1_observation_v9_sector13`
  - 历史实验冻结版本：`d1_observation_v7_behavior5_market4`
  - 当前缺陷历史 probe：`d1_observation_v6_market4_probe`
  - 当前正式冠军注册表：`runtime_data/trader_rl_incumbent_registry.json`
  - 当前生产消费阶段：`phase2_trader_rl_incumbent_basket_serving`
  - 第一阶段保留能力：`phase1_held_positions_learning_fields_priority`
  - 当前迁移纪律：允许显式迁移总闸用于离线对照/迁移排查；但正式默认已切到 `incumbent`，不允许因模型错误再自动回退到规则主脑
  - 人话：`v9_sector13` 现在是正式主线；它在 `v8_sector10` 基础上正式追加 Top3 板块资金流字段。`v8` 退回上一正式历史版本；`v5` 继续只做历史兼容；`v7` 保留给“股性 5 维 + market4 4 维”的历史实验回放；旧 `v6` 明确缺少 `v5` 的股性字段，只保留给历史回顾。

- `market_env_training`
  - 状态：`formal`
  - 当前模型家族版本：`market_env_kmeans_transformer_v1`
  - 当前特征口径版本：`market_env_feature_profile_v5_active_pointer`
  - 当前 manifest 版本：`market_env_training_manifest_v1`
  - 当前 active profile：`index_core_v5`
  - deprecated 历史 profile：`index_core_v2 / index_core_v3 / index_core_v4`
  - 人话：动态的 `model_version_id` 表示“这一轮具体产物”，这里的 family/version 表示“训练语义族”；自 `2026-04-07` 起，正式 active profile 已切换到 `index_core_v5`，旧 profile 只保留历史复盘，不再默认指导正式链路。

- `sector_env_training`
  - 状态：`formal`
  - 当前校准版本：`sector_env_calibration_v1`
  - 当前 summary 特征版本：`sector_summary_features_v1`
  - 当前 manifest 版本：`sector_env_training_manifest_v1`
  - 人话：这是板块环境轻量校准，不是另一个重模型。
  - 当前治理验证入口：`runtime_data/sector_env_validation_last.json`、`tools/diagnostics/build_sector_env_validation.py`

## 3）版本差异一览

### 3.1 `stock_selection_lgbm_ranker`

- `stock_selection_features_v2`
  - 以基础 OHLCV 排序特征为主
- `stock_selection_features_v3`
  - 增加基本面 / 行业 / 融资融券
- `stock_selection_features_v4`
  - 增加财务 PIT、更多正式 SSOT 特征
- `stock_selection_features_v5`
  - 在 `v4` 基础上增加：
    - 市场阶段
    - 板块热度
    - 股性
    - 风险收益比
    - 旧 4 个弱板块资金流字段
  - 人话：这是历史正式版本，现仅用于解释旧模型。
- `stock_selection_features_v6_sector_top3`
  - 在 `v5` 基础上：
    - 删除 `industry_net_amount_rate / concept_net_amount_rate / industry_moneyflow_strength / concept_moneyflow_strength`
    - 增加 `industry_flow_balance_ratio / concept_flow_balance_ratio / industry_net_amount_per_company`
  - 人话：保留真钱流向主干，去掉空壳和常数字段。

- `label_v6`
  - `stable=quality_guard_v2`
  - `trend=trend_retention_v2`
  - `opportunistic=asymmetric_offense_v2`
  - `explorer=discovery_balance_v2`
  - 人话：这是 explorer 仍偏“泛探索平衡”的旧一版。

- `label_v7`
  - `stable=quality_guard_v2`
  - `trend=trend_retention_v2`
  - `opportunistic=asymmetric_offense_v2`
  - `explorer=structural_repair_v1`
  - 人话：只有 explorer 从“探索发现”收口到“结构修复”，其余 3 个 trader 标签族保持不变。

### 3.2 `rl_trader_training`

- `d1_observation_v1`
  - `technical + sector + cyq`
  - 不含市场环境
- `d1_observation_v2`
  - 在历史阶段引入市场环境，但当时板块口径仍较早期
- `d1_observation_v3`
  - 历史兼容命名，旧正式主线名称
  - 现保留为“历史 artifact 兼容”用，不再作为新默认版本号
- `d1_observation_v4`
  - 历史基础主线（旧正式）
  - 固定包含：
    - `technical=21`
    - `sector=14`
    - `cyq=4`
    - `market_env=6`
    - `portfolio=5`
    - `seat_position_context=7`
    - `seat_summary=13`
- `d1_observation_v5`
  - `v4 + stock_behavior=5 + sector_weak_moneyflow4`
  - 新增：
    - `amplitude_mean_20d`
    - `turnover_spike_freq_20d`
    - `return_skew_20d`
    - `crash_tail_ratio_20d`
    - `gap_up_freq_20d`
    - `industry_net_amount_rate`
    - `concept_net_amount_rate`
    - `industry_moneyflow_strength`
    - `concept_moneyflow_strength`
  - 人话：这是旧正式主线，现退回历史兼容版本。
- `d1_observation_v8_sector10`
  - `v5 - sector_weak_moneyflow4`
  - 人话：这是上一正式历史版本。
  - `d1_observation_v9_sector13`
  - `v8 + sector_top3`
  - 固定包含：
    - `technical=21`
    - `sector=13`
    - `cyq=4`

### 3.3 `market_env_training`

- `index_core_v2`
  - 状态：`deprecated_history_only`
  - 价值：保留旧计划/旧验证结果复盘
  - 禁止：再被当成当前 active 主链或默认 pointer
- `index_core_v3`
  - 状态：`deprecated_history_only`
  - 价值：保留历史候选对照
  - 禁止：再被当成当前 active 主链或默认 pointer
- `index_core_v4`
  - 状态：`deprecated_history_only`
  - 价值：保留历史重特征方案对照
  - 禁止：再被当成当前 active 主链或默认 pointer
- `index_core_v5`
  - 状态：`formal_active`
  - 特征：`16` 维
  - 退出旧主链机制：
    - 只通过 active pointer 切换
    - 不要求物理删除旧 profile 常量/历史文件
    - 若未来 `v6` 转正，`v5` 自动退为 `deprecated_history_only`
  - 人话：以后谁是正式主线，不靠“文件在不在”，只看 active pointer。
    - `market_env=6`
    - `stock_behavior=5`
    - `portfolio=5`
    - `seat_position_context=7`
    - `seat_summary=13`
  - 人话：这是当前正式主线，先把没有真实数据支撑的 4 个弱板块资金流字段移出正式赚钱 observation。
- `d1_observation_v6_market4_probe`
  - `v4 + marketprobe4`
  - 新增：
    - `market_env_probe=4`
  - 明确缺陷：
    - **不包含** `v5` 的 `stock_behavior=5`
  - 人话：这是历史隔离实验版本，不是 `v5` 再加 4 维，复盘时不能误读。
- `d1_observation_v7_behavior5_market4`
  - `v5 + marketprobe4`
  - 固定包含：
    - `technical=21`
    - `sector=14`
    - `cyq=4`
    - `market_env=6`
    - `market_env_probe=4`
    - `stock_behavior=5`
    - `portfolio=5`
    - `seat_position_context=7`
    - `seat_summary=13`
  - 当前结论：
    - 冻结，不继续推进为当前正式 observation
    - 不再继续扩到 RL / 选股正式主线
  - 人话：这是历史实验 observation 版本，保留给已存在 run 的解释、回放和回归对照，不再是当前正式主线。

### 3.3 `stock_selection_supervised`（历史）

- `stock_selection_supervised_features_v1`
  - 当前 4 个基础特征：
    - `avg_amount_60d`
    - `avg_volume_60d`
    - `volatility_20d`
    - `return_20d`
  - 人话：只用于解释旧产物，不再用于正式主链。

### 3.4 `market_env_training`

- `market_env_kmeans_transformer_v1`
  - 本地指数 OHLCV → 特征工程 → 聚类标签映射
- `market_env_feature_profile_v4`
  - 当前正式特征画像口径
  - 当前正式运行 profile：`index_core_v5`
  - 历史稳定基线 profile：`index_core_v2`
  - 历史候选 profile：`index_core_v3 / index_core_v4`
  - 当前正式特征数：`16`
  - 相比历史 `index_core_v2`，首轮候选 `index_core_v3` 新增：
    - `ma20_ma60_cross`
    - `ma60_slope_20d`
    - `drawdown_from_60d_high`
    - `rally_from_60d_low`
    - `rsi_5d_change`
  - `index_core_v4` 在 `index_core_v3` 基础上继续新增：
    - `ma20_ma60_persistence_days`
    - `ma20_ma60_cross_recency`
  - `index_core_v5`（当前正式主线）：
    - 保留：
      - `index_core_v2`
      - `ma20_ma60_cross`
      - `drawdown_from_60d_high`
      - `rally_from_60d_low`
      - `rsi_5d_change`
    - 正式撤出：
      - `ma60_slope_20d`
      - `ma20_ma60_persistence_days`
      - `ma20_ma60_cross_recency`
    - 转正原因：
      - `semantic_agreement_rate_mean` 明显优于 `V2`
      - `turn_capture_rate_mean` 明显优于 `V2`
      - 校准后 `calibrated_low_confidence_rate_mean` 显著低于 `V2`
      - `confidence_overconfidence_rate_mean` 显著低于 `V2`
    - 历史撤出原因：
      - `ma20_ma60_cross_recency`：与交叉方向/持续性重复表达嫌疑最高
      - `ma20_ma60_persistence_days`：在当前聚类语义里可能过度细分趋势，放大噪音
      - `ma60_slope_20d`：可能有价值，但当前与其余长期结构特征耦合过强，先从 challenger 拆出单独复核
    - 未来恢复条件：
      - 输入质量长期稳定：根因报告持续无非有限值
      - 验证口径升级：语义代理、标签映射、聚类骨架任一关键版本升级后重新做 challenger
      - 候选验证明确有增益：至少在 `semantic_agreement / low_confidence / turn_capture / future stratification` 之一上出现稳定改善
    - 人话：不是说这 3 个指标永远没价值，而是先把最可疑部分拿掉；以后若数据更干净、裁判更合理、实验真证明有用，再恢复。
  - 候选 / 历史 profile 使用机制（重要，避免脑裂）：
    - 正式训练入口已支持：`extra_metadata["model_feature_profile"]`
    - 候选 daily facts 隔离已支持：`extra_metadata["market_env_daily_facts_pointer_path"]`
    - 候选只读验证已支持：`tools/diagnostics/build_market_env_validation.py --pointer-path ... --no-write`
    - 纪律：同一套训练/验证框架复用，不允许为 `V3 / V4 / V5` 再各写一套私有脚本
  - 当前治理纪律：
    - 正式 latest 默认应与 `index_core_v5` 对齐；若未来再试新 profile，必须先走候选 pointer + 只读验证，再决定是否晋级
- `market_env_training_manifest_v1`
  - 当前训练 manifest 稳定字段口径

### 3.5 `sector_env_training`

- `sector_env_calibration_v1`
  - 基于本地板块 summary facts 做轻量校准
- `sector_summary_features_v1`
  - 当前板块 summary 输入口径
- `sector_env_training_manifest_v1`
  - 当前 manifest 稳定字段口径

## 4）历史命名漂移说明（必须读）

- `RL` 当前最容易脑裂
  - 旧产物里大量仍写 `d1_observation_v3`
  - 但从 `2026-03-25` 起，项目新规范把旧正式主线重命名为 `d1_observation_v4`
  - 同时把“加入股性 5 维”的最全 observation 命名为 `d1_observation_v5`
  - 人话：历史 run 不追改名，但新训练/新文档/新测试必须按 `v4/v5` 新规范。

## 5）升级同步清单（必须全部完成）

- `stock_selection_lgbm_ranker`
  - `README.md`
  - `docs/architecture/LGBM_FORMAL_MAINLINE_ARCHIVE.md`
  - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
  - `zservices/training/lgbm_training_runtime.py`
  - `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
  - `tools/adopt_stock_selector_lgbm_candidate.py`
  - `share/contracts/stock_selection_feature_supply_registry.py`
  - `zservices/trading/stock_selector_config_registry.py`
  - 相关测试

- `rl_trader_training`
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `config/training_schedule.json`
  - `zservices/training/rl_training_runtime_observation.py`
  - `strategies/ai_traders/trader_stable_observation.py`
  - `tools/run_rl_training_from_schedule.py`
  - 相关 RL howto 文档
  - 相关测试

- `stock_selection_supervised`
  - `README.md`
  - `zservices/training/lgbm_training_runtime.py`
  - 相关备份与 manifest 说明

- `market_env_training`
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `zservices/market_env/training_runtime.py`
  - `zservices/market_env/daily_facts_runtime.py`

- `sector_env_training`
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `zservices/market_env/sector_env_training_runtime.py`
  - `zservices/sector/sector_validation_service.py`
  - `tools/diagnostics/build_sector_env_validation.py`

## 6）建议给新窗口 AI 的最短阅读顺序

- 第一步：看 `README.md` 的“当前正式模型版本入口”
- 第二步：看本文件 `MODEL_VERSION_REGISTRY.md`
- 第三步：看 `share/contracts/model_version_contracts.py`
- 第四步：看 `share/contracts/stock_selection_feature_supply_registry.py`
- 第五步：再去看对应训练入口

## 7）验收标准

- 文档验收
  - `README.md` 有入口
  - 本文档能列清当前正式/候选版本
- 代码验收
  - 主要训练产物 manifest 能写出对应语义版本
- 交接验收
  - 新窗口 AI 只看入口文档，就能说对“当前正式版本 + 最新候选版本 + 升级同步点”
