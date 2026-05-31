# 文件路径：docs/archive/fix-jiaqiang-2-archive.md
# 文件名：fix-jiaqiang-2-archive.md
# 文件职责：归档保存非 downstream 能力线队列与历史实施记录，保留 selector / RL / posterior 等 lane 的推进证据，不再作为当前开发入口。

> 归档说明（2026-05-30）
>
> - 本文档已从仓库根目录迁入 `docs/archive/`。
> - 本文档只保留非 downstream 历史 lane、实施卡与阶段结论，不再作为当前开发入口。
> - 文中出现的“当前入口 / 当前主线 / 下一步建议”等表述，默认按写入当时的历史快照理解。

# fix-jiaqiang-2 非强相关盈利增强方案

## 结论小结（北京时间 2026-05-18 10:30）

- `fix-celue-1` 当前负责总入口与总顺序。
- `fix-jiaqiang-1` 只管 downstream 主线，不再把其它盈利模块混进同一轮正式改动。
- 当前若准备真正开工，必须先回看：
  - `fix-celue-1` 的 `0.3 / 0.6 / 0.6.1`
  - 先确认总入口是否真的允许当前 lane 进入实施
- 本文档承接另外 5 条会影响盈利、但不应与 downstream 主线同轮混改的能力线：
  1. `LGBM / selector` 正式主线
  2. `Team Gate / trader 权重仲裁`
  3. `RL` 训练主脑 `reward / algo_overrides`
  4. `RL observation / 市场事实输入质量`
  5. `Score->Return calibration / PositionSizing posterior / learned urgency` 后验链
- 本轮基于本地 runtime 证据的判断是：
  - 这些方向都可能影响项目盈利；
  - 但它们都不适合与 `fix-jiaqiang-1` 的正式仓位/止盈/预算层改动混在同一轮推进；
  - 正确做法是先用本地数据、只读 evidence 和现有测试落点把方案收口，再按 `fix-celue-1` 的总顺序分 lane 推进。

当前入口与历史区说明：

- **当前真正入口**：`0~3`、`4.1 / 4.4 / 4.5` 的职责边界、`7 工作项状态总表`、`8 配套测试与落点`
- **历史实施记录区**：`4.3.1 ~ 4.3.6` 详细 reward regression 卡片，以及 `10 下一步建议`
- 当前若只想判断“这条 lane 还要不要继续”，先看 `7 工作项状态总表`

## 0. 优先级与冲突处理

- 本文档不是正式 SSOT。
- 若本文档与以下内容冲突，优先级按顺序处理：
  1. `README.md`
  2. `docs/architecture/PROJECT_CONTRACTS.md`
  3. 当前正式代码实现
  4. 研究文档与 runtime 产物
- 本文档与 `fix-jiaqiang-1.md` 的关系：
  - `fix-celue-1` 负责当前总入口；
  - `fix-jiaqiang-1` 负责 downstream 主线；
  - 本文档负责其他盈利能力线；
  - 同一轮正式改动，不应同时跨这两份方案一起推进。
  - 本文档任一 lane 阶段完成后，必须回写 `fix-celue-1`，由总入口重新确认下一步，而不是在本文内继续扩成新总顺序。

### 0.1 当前阶段读法

- 本文档当前默认读法不是“现在就要开工这些 lane 的正式实现”。
- 当前更准确的定位是：
  - **为 `fix-celue-1` 后续阶段预先收口 lane 入口**
  - **补充只读证据、状态和实施边界**
  - **避免后面真正进入对应阶段时再临时发散**

固定要求：

1. 若 `fix-celue-1` 仍停留在“先修上游 / 再修排序 / 再做 downstream”阶段，
   - 则本文大多数 lane 只允许停留在：
     - 方案收口
     - 只读对照
     - 状态维护
2. 只有当 `fix-celue-1` 明确进入对应阶段，
   - 本文对应 lane 才能从“方案收口”升级到“实施入口”
3. 新人或新 AI 若只看本文，
   - 必须先回看 `fix-celue-1` 的 `0.3 / 0.6.1`
   - 再决定本文哪一条 lane 是否真的能开工

### 0.2 开工前最小检查

新人或新 AI 若只打开本文，开工前最少先确认 3 件事：

1. 当前 lane 是否已经在 `fix-celue-1 0.6.1` 登记
2. 本轮是否会与 `fix-jiaqiang-1` 的 downstream 正式改动混轮
3. 当前 lane 是“方案收口/只读对照”还是“正式实施入口”

若以上任一项答案不清楚，先回到 `fix-celue-1`，不要直接在本文内扩成新主线。

## 1. 目标

- 识别那些会影响项目盈利、但不应混入 downstream 主线同轮 attribution 的模块。
- 为后续 selector、Team Gate、RL、posterior 等模块给出高质量、可落地、可验证的推进顺序。
- 明确哪些 lane 值得继续做，哪些 lane 现在应保持 diagnostics-only / compare-first。
- 在方案阶段先利用本地数据和现有 runtime 证据做优化，减少后续无效开发。

## 2. 与 `fix-celue-1 / fix-jiaqiang-1` 的边界

- `fix-celue-1` 解决的是：
  - 现在最先做什么；
  - 当前总顺序怎么排。
- `fix-jiaqiang-1` 解决的是：
  - 上游已有交易能力；
  - 但 downstream 对赚钱能力压制过头。
- 本文档解决的是：
  - 上游机会质量是否够好；
  - 4 个 trader 的权重分配是否合理；
  - RL 主脑是否学得对；
  - RL 输入事实是否可靠；
  - posterior / calibration 这类后验链是否值得继续积累与未来接线。
- 因此，本文档里的 lane 不应在以下情况下与 `fix-jiaqiang-1` 同轮混改：
  - 正式仓位预算调整；
  - 正式止盈节奏调整；
  - 正式续航行为调整。

人话：

- `fix-jiaqiang-1` 管“后处理别压得太狠”；
- `fix-jiaqiang-2` 管“前面和旁边的其它能力，怎么把赚钱底子变强”。
- 当前若涉及 selector lane 的先后顺序，以 `fix-celue-1` 的 `0.*` 为准，而不是以本文单独定义另一套总顺序。

## 3. 本轮已确认的只读证据

### 3.1 项目级盈利健康度

- `runtime_data/promotion_evidence_last.json` 当前仍显示：
  - `profitability_gate.status=fail`
  - `advisory_level=critical`
  - `release_mode_guidance=manual_review_or_canary_only`
- 这说明：
  - 项目整体赚钱健康度仍偏弱；
  - 继续做盈利增强是合理方向；
  - 但也不应把任何单条 candidate 直接包装成“现在就能正式接管”的结论。

### 3.2 selector / stock selection 证据

- `promotion_evidence_last.stock_selection_quality_reference.status=ready`
- 当前正式活跃计划里的 `stock_selector_version_id` 已是：
  - `lgbm_v11_structure_stable_heat_20260515`
- 这说明：
  - selector 主线有可读、可追踪的正式证据；
  - selector lane 值得继续，但应沿当前 registry / quality reference 主链推进，不应另造第二套选股入口。

### 3.3 RL observation 现状

- 当前正式计划 metadata 已统一携带：
  - `rl_observation_schema_version=d1_observation_v10_3_raw_env_sector_facts`
- 这说明：
  - observation 主线不是空白；
  - 但后续若要继续修 observation，必须围绕当前正式 schema 与 facts 质量推进，而不是重新发明另一套正式 observation 主链。

### 3.4 posterior / calibration 现状

- `runtime_data/score_return_calibration_last.json` 当前存在，但摘要显示：
  - `status=insufficient_calibration_data`
  - `paper_status=insufficient_calibration_data`
- `runtime_data/position_sizing_posterior_last.json` 当前存在，且契约仍强调：
  - `official_like_only_for_governed=true`
  - `facts_only=true`
  - `research sandboxes stay diagnostics-only`
- 这说明：
  - posterior / calibration 有研究价值；
  - 但现在还不具备“直接正式接管仓位行为”的证据厚度。

## 4. 五条能力线

### 4.1 Lane A: `LGBM / selector` 正式主线

- 为什么它影响盈利：
  - downstream 再怎么修，如果候选股票本身不够好，最终收益上限仍会偏低。
- 当前已确认结论：
  - selector 正式主线仍应沿当前 LGBM registry 与 quality reference 推进；
  - `profitability_gate=fail` 不能单独推翻已经存在的 per-trader 选股证据，但说明整体赚钱健康度还不够强；
  - `structure` 与 `energy profile` 这批字段当前已在正式 selector 边界内，应优先继续沿当前特征主线做归因，而不是回头重造另一套 selector。
- 当前不该做的事：
  - 不新建第二套正式 selector registry；
  - 不把研究型 style-fit / structure readout 直接当正式排序主分；
  - 不在没有 compare 的情况下随意替换当前正式 selector 版本。
- 推荐推进方式：
  1. 继续围绕 `stock_selection_quality_reference` 做 per-trader 真钱层归因；
  2. 先判断“哪个 trader 的候选质量在拖后腿”，再决定是否需要修 selector；
  3. 任何 selector 正式改动，都必须先走现有 quality repair / registry / compare 证据。
- 当前状态：
  - `进行中`

#### 4.1A `style_fit shadow` formal retrain SSOT 对齐

- 目标：
  - 把这次已暴露的正式约束固化下来，避免后续再把 formal current 对应的 `style_fit shadow` 误训成单 trader shadow。
- 已确认事实：
  - 当前 formal selector current 以 `runtime_data/stock_selector_registry__global.json::current` 为准；
  - 这个 current 是 `stable / trend / opportunistic / explorer` 四个 trader 组装后的 mixed context，不等于任意一个 targeted manifest；
  - `2026-05-21` 已用真实 registry current 的 mixed context 手动完成一轮 4-trader supervised shadow refresh，并把 registry / report 对齐到同一 shadow version；
  - 若直接按 targeted manifest 走 formal shadow retrain，会退化成单 trader shadow，无法代表当前 formal current。
- 候选改动边界：
  - 只修 formal shadow retrain 的训练上下文、版本追踪与 report 对齐；
  - 不改 selector current；
  - 不改 reward / downstream / RL baseline；
  - 不把单 trader shadow candidate 结果包装成 formal current 证据。
- 成功标准：
  1. 当 formal current 是 4-trader mixed current 时，formal shadow retrain 必须一次性产出 4 个 trader 的 supervised shadow artifact；
  2. `runtime_data/stock_selector_registry__global.json::current.metadata` 与 `runtime_data/tmp/style_fit_shadow_report_last.json` 必须绑定同一 shadow version；
  3. 单 trader targeted manifest 只允许产出研究态 shadow，不允许覆盖 formal current 对应的正式 shadow；
  4. shadow retrain 失败时继续保留上一版成功 shadow，不能把 formal current 推成空白或半成品。
- 当前状态：
  - `已完成`
- 完成说明：
  1. `PROJECT_CONTRACTS.md` 与 `MODEL_VERSION_REGISTRY.md` 已明确 formal current 若为 4-trader mixed current，则 formal shadow retrain 必须按 mixed context 一次性产出 4 个 trader shadow；
  2. `style_fit_shadow_training_service.py` 已按 `previous_registry_metadata` / `selector_model_matrix_by_trader` 解析 mixed-current retrain context；
  3. 周训入口已补 Docker 单测，锁住 formal weekly training 会把 mixed-current registry context 传给 `train_style_fit_shadow_supervised`，避免再次退化成 targeted manifest 单 trader 误训；
  4. 当前剩余职责只是不定期运行观测，不再作为当前待实现卡继续扩写。

### 4.2 Lane B: `Team Gate / trader 权重仲裁`

- 为什么它影响盈利：
  - 同样的 10 万总资金，分给哪类 trader、何时放权、何时收权，都会直接影响收益路径。
- 当前已确认结论：
  - 项目已有 Team Gate / trader 权重治理与长窗 compare 基础设施；
  - 但它不应与 `fix-jiaqiang-1` 的 downstream 主线混在一轮正式行为改动里；
  - Team Gate 的好坏，必须与换手、费用、拥挤度、持仓约束一起看，不能只看单次收益。
- 当前不该做的事：
  - 不绕过现有 compare-first 纪律直接改正式权重；
  - 不把 MarketEnv 或短窗表现直接放大成正式调权依据；
  - 不把 trader 权重修复伪装成 downstream 预算层修复。
- 推荐推进方式：
  1. 继续用长窗 compare 先看权重变化是否真的改善“真钱层收益 - 成本 - 回撤”；
  2. 只在 selector / RL 主线相对稳定后，再讨论 Team Gate 正式放权；
  3. 优先利用现有 long-window compare 与 diagnostics，不新造平行仲裁链。
- 当前状态：
  - `未实施`

### 4.3 Lane C: `RL` 训练主脑 `reward / algo_overrides`

说明：

- 本节开头的职责边界仍有长期参考价值；
- 但 `4.3.1 ~ 4.3.6` 的详细卡片主要是**历史实施记录 / 非当前入口**；
- 当前若只想看结论，直接看 `7 工作项状态总表`。

- 为什么它影响盈利：
  - RL 决定 trader 原始交易行为与持仓动态，是项目 alpha 的一部分来源。
- 当前已确认结论：
  - README 已明确正式训练主线只有一套：
    - `reward_mode=log_return_net_fee`
    - 正式 runtime 以 `zservices/training/rl_training_runtime.py` 为准
  - `reward_candidate` 训练车道真实存在，但 `2026-05-12` 已跑版本仍很浅：
    - 4 个 trader 真实变化主要还是 `risk_pressure_reward_scale: 0.30 -> 0.00`
    - 还不是“分 trader 多周期收益 reward 已正式开跑”
  - 当前不应该因为 downstream 主线在修，就同时去重做 RL 默认训练主脑。
- 当前不该做的事：
  - 不把 reward candidate 直接替换正式 baseline；
  - 不在 attribution 未清楚时，同时改 reward、algo 和 downstream；
  - 不从旧训练入口恢复第二套 RL 正式主链。
- 推荐推进方式：
  1. 只有当 selector / downstream 主线阶段性稳定后，才值得重开 RL 主脑收益修复；
  2. 优先修“怎么学”，例如 `algo_overrides` 白名单内的学习参数，而不是偷换业务语义；
  3. reward candidate 先按 `fix-celue-1` 的 `18.4A / 18.4B / 18.4C` 开第一轮 regression，不直接改正式 baseline；
  4. 正式切换前，必须回到 `offline_eval + promotion_evidence + training runtime` 统一证据链。
- 当前状态：
  - `进行中`

#### 4.3.1 第一轮 reward regression：`opportunistic`

- 当前 baseline 真实参数（已从 `2026-05-17` 训练产物核对）：
  - `reward_mode=log_return_net_fee`
  - `turnover_penalty_coef=0.00018`
  - `invalid_action_penalty=0.001`
  - `preferred_holding_count_min/max = 2 / 4`
  - `holding_count_penalty_coef=0.008`
  - `risk_pressure_reward_scale=0.3`
  - `gamma=0.99`
  - `ent_coef=0.015`
  - `continue_stage1_scale=0.40`
  - `continue_stage2_scale=0.90`
  - `buy_step_ratio=0.16`
  - 当前读法：
    - baseline 已经在“偏短持仓、较强持仓数量约束、较低换手惩罚”这一层做了 trader 差异；
    - 但 reward 主体仍是统一 `log_return_net_fee + 浅层 risk_pressure/holding_count`，还没有真正表达“爆发后快兑现 vs 真续航才放行”的多周期语义。
- 目标：
  - 验证偏 `10d > 5d > 20d` 的多周期收益表达，是否比当前单步主线更贴近机会型 trader 的真实强票节奏。
- 为什么先做它：
  - 本地 oracle 研究显示，`opportunistic` 是 4 个 trader 里唯一应显著偏短节奏的角色；
  - 当前真实持仓又明显过短，说明“上游票质量 + RL 续航表达 + 下游压缩”之间至少有一处失真，最值得先验证。
- 候选改动边界：
  - `base_reward` 继续保持 `log_return_net_fee`；
  - 只在 reward candidate 内增加或增强：
    - `multi_horizon_return`，权重偏 `10d > 5d > 20d`
    - `retrace_penalty`，显著强于当前浅层版本
    - `extension_gate`，只在高置信续航时允许少一点过早兑现
    - `early_peak_decay_guard`
      - 只惩罚“短期冲高后迅速回吐却没有兑现”的路径
      - 不惩罚正常强势震荡
  - 不写固定持有天数奖励；
  - 不在这一轮同时改 selector、downstream、正式 observation 主线。
- 第一轮训练参数建议：
  - **reward 必改，algo 只做小步协同，不做大改**
  - 保持：
    - `gamma=0.99`
    - `continue_stage1_scale=0.40`
    - `continue_stage2_scale=0.90`
    - `buy_step_ratio=0.16`
  - 建议候选微调：
    - `ent_coef: 0.015 -> 0.012 ~ 0.014`
      - 目的：减少“为追探索而乱切”的副作用；
      - 不把 opportunistic 改成低探索保守风格。
    - `turnover_penalty_coef`
      - 第一轮默认先不动；
      - 因为 opportunistic 的核心问题更像“兑现节奏表达不对”，不是“换手惩罚过轻”。
    - `holding_count_penalty_coef`
      - 第一轮默认先不动；
      - 避免把“reward 改动收益”与“持仓数量压缩”混成同一结论。
- 重点观察指标：
  - `profitability_mean`
  - `profitability_after_fee_estimate.net5`
  - `buy_rate / sell_rate / executed_total`
  - 持仓行为是否仍停留在异常短切，还是更接近“抓爆发后自然兑现”
  - `20d / 60d` 真钱证据是否相对当前主线出现明显劣化
- 停止条件：
  - 收益没改善，但回撤、费用或无效动作明显变差；
  - 行为只是变成更频繁乱切，而不是更好兑现强票；
  - 明显把真正强龙头过早砍掉。

##### 4.3.1B `opportunistic` 第一张 reward regression 结果与根因复盘（2026-05-23）

- 当前状态：
  - **已完成隔离研究，不 promote 到正式 baseline**
- 本次真实执行范围：
  - 先完成单日 baseline / candidate 严格对照；
  - 再补固定输入、跨 `2024 / 2025 / 2026`、`3` 个代表日、`3` 个 seed 的矩阵验证；
  - 全部限制在 `reward_candidate / regression / offline_eval` 研究车道，不改正式 `config/training_schedule.json`。
- 关键产物：
  - `runtime_data/tmp/rl_reward_regression_last.json`
  - `runtime_data/tmp/opportunistic_reward_regression_matrix_20260523.json`
- 已由数据支持的结论：
  1. **单日严格对照能赢，不代表跨年稳定能赢**
     - `2026-05-23` 单日固定输入对照里，candidate 相对 baseline 曾出现：
       - `profitability_mean +0.0666`
       - `net0 +0.0541`
       - `net5 +0.0502`
     - 说明这张卡不是“完全无效”。
  2. **跨年多 seed 固定输入后，结论不支持正式 promote**
     - 矩阵聚合结果：
       - `mean_delta_profitability_mean ≈ -0.00010`
       - `mean_delta_net0 ≈ -0.00449`
       - `mean_delta_net5 ≈ -0.00532`
       - `mean_delta_buy_rate ≈ +0.00798`
       - `mean_delta_executed_total ≈ +524.56`
       - `positive_delta_net5_count = 5 / 9`
     - 人话：
       - 胜负并不稳定；
       - 平均收益没站稳正向；
       - 但交易更积极了。
  3. **主根因不是“市场年份碰巧不适合”，而是风格学偏了**
     - 当前第一张卡更像把 `opportunistic` 往“更活跃交易”推了一步；
     - 但没有稳定学成“少出手、只打高赔率前排机会”；
     - 这与当前正式角色合同 `controlled_offensive_v2` 的目标不完全一致。
- 当前统一读法：
  - 第一张卡的价值已经从“可能直接 promote 的候选”转成：
    - **已完成的负向筛选证据**
    - **证明当前 reward 方向容易把机会型 trader 学偏成更活跃，而不是更克制**
  - 因此后续不得再把它当成“只差补长跑就能转正”的卡。

##### 4.3.1C `opportunistic` 第二张 reward regression 设计原则（当前推荐起点）

- 当前目标改写为：
  - **不是让机会型 trader 做得更多**
  - **而是让它更少乱做、只在更高赔率机会里更敢做**
- 设计原则固定为：
  1. 更重惩罚“中等机会也去试”
  2. 更重惩罚“后排乱试、收益没更好却把回撤放大”
  3. 继续允许“命中前排强票后，少一点过早兑现”
  4. 不把 `60d` 升成主 reward，只保留 `20d/60d` 作为护栏或低权重旁证
- 推荐 horizon 读法：
  - 继续以 `5d / 10d / 20d` 为主；
  - 其中 `10d` 可略高于 `5d`；
  - `20d` 只保留低权重；
  - `60d` 当前不进入主 reward 骨架。
- 推荐参数纪律：
  - 第一优先先改 reward 组件本身；
  - `algo_overrides` 仍只允许小步协同；
  - `ent_coef` 不应再朝“鼓励更多活跃”的方向放。
- 开工前必须先满足：
  - 先把这张卡的 reward 组件、参数边界、验前指标写成独立实施卡；
  - 再决定是否开下一轮隔离 regression；
  - 不允许直接跳到正式 baseline。

##### 4.3.1D `opportunistic` 第二张 reward regression 最小实施卡（设计版）

- 这张卡要修的唯一主因：
  - **降低“本来不该做的交易”**
  - 而不是进一步提高“已经想做的交易”的活跃度。
- 固定业务读法：
  - 第一张卡更像在教：
    - “买到后怎么多动一点”
  - 第二张卡必须改成教：
    - “哪些机会根本不该轻易出手”
    - “只在更高赔率前排机会里更敢拿”

###### 1. 这张卡允许改什么

只允许改下面 4 类 reward 语义，外加 1 个小步参数协同：

1. `multi_horizon_return`
   - 第二张卡推荐初始权重：
     - `5d=0.30 / 10d=0.50 / 20d=0.20`
   - 固定含义：
     - `10d` 作为机会型 trader 的主收益观察窗；
     - `5d` 保留，防止模型完全不看爆发初段；
     - `20d` 只保留低权重，避免把角色学成 `trend`。

2. `retrace_penalty`
   - 继续保留高档；
   - 但从“单纯惩罚回吐”改成更贴近：
     - **低质量参与后的小赚大回吐**
     - **中等机会也去试，最后收益没拉开**

3. `selectivity_penalty`
   - 第二张卡新增主抓手；
   - 固定目标：
     - 惩罚“机会质量不够高却仍然参与”的路径；
     - 惩罚“做了更多，但没有形成更高净收益”的路径。
   - 人话：
     - 不是罚所有交易；
     - 是罚那些“看起来有动作，其实没赚到像样的钱”的交易。

4. `extension_gate`
   - 保留，但收紧读法：
     - 只在很像前排强票、且回吐风险没明显抬升时，
     - 允许少一点过早兑现。
   - 禁止把它写成：
     - 默认放长；
     - 只要赚钱就放长；
     - 固定多拿几天。

5. `ent_coef`
   - 这是第二张卡唯一允许一起调的小步协同参数；
   - 推荐范围：
     - `0.015 -> 0.010 ~ 0.012`
   - 固定读法：
     - 目标不是压成保守；
     - 而是减少“为了探索而多做无效参与”。

###### 2. 这张卡明确禁止改什么

- 不改：
  - `turnover_penalty_coef`
  - `holding_count_penalty_coef`
  - `preferred_holding_count_min/max`
  - `gamma`
  - `buy_step_ratio`
  - `risk_pressure_reward_scale`
- 不改：
  - selector current
  - downstream 正式规则
  - observation schema
  - execution / lot-size / seat budget / order allocation
- 原因固定为：
  - 第二张卡必须回答：
    - **仅靠 reward 选择性收紧，能不能把第一张卡的“活跃增多”副作用压回去**
  - 一旦同时改别的旋钮，就无法归因。

###### 3. 开跑前的验前检查项

开跑前必须逐条确认：

1. 角色合同仍以 `controlled_offensive_v2` 为准
   - 不得把机会型 trader 误写成长趋势主持有者。
2. `60d` 只作为护栏或旁证
   - 不得进入第二张卡主 reward 权重。
3. 第一张卡的反面结论已明确写进任务卡
   - 不允许再把“更活跃”误读成“更进攻所以更对”。
4. 对照矩阵继续复用同一批研究框架
   - 仍用固定输入 + 多日期 + 多 seed；
   - 不重新挑对自己有利的日期。

###### 4. 第二张卡的最小通过标准

第二张卡不再只看“收益有没有偶尔更高”，而要同时满足：

1. 收益稳定性
   - `mean_delta_net5 > 0`
   - `positive_delta_net5_count >= 6 / 9`
2. 活跃度约束
   - `mean_delta_buy_rate <= +0.002`
   - `mean_delta_executed_total` 不再出现第一张卡那种明显抬升
3. 风险约束
   - `mean_delta_net0 >= 0`
   - 不允许出现“平均短期净值更差，只是单日偶尔大赚”的假通过
4. 角色语义校验
   - 行为解释必须更像：
     - 少一点中等机会参与
     - 少一点后排乱试
     - 多一点命中前排后再持有 / 再兑现

###### 5. 第二张卡的直接失败标准

满足任一条就直接判失败，不进入 promote 讨论：

1. `buy_rate` 或 `executed_total` 再次明显上升
2. `net5` 仍不稳定，靠少数 seed 或少数日期撑结论
3. 20 日 / 60 日护栏明显恶化
4. 结果解释仍然是：
   - “交易更多了”
   - 而不是
   - “交易更挑了”

###### 6. 当前推荐一句话

- **第二张卡的设计目标不是“机会型 trader 更会进攻”，而是“机会型 trader 更会忍住不乱进攻”。**

##### 4.3.1E `opportunistic` 第二张卡的代码参数映射与实施顺序

这一段单独固定，避免后面把“设计上想要的组件”和“当前代码里已经接好的参数面”混成一件事。

###### 1. 当前代码里已经存在、可直接复用的 reward 参数面

根据当前训练主链代码，`reward_candidate` 现成可用的是：

1. `multi_horizon_return_weights`
2. `retrace_penalty_coef`
3. `extension_gate`
4. `early_peak_decay_guard`
5. `algo_overrides.ent_coef`

当前对应代码位置：

- pack 注入：
  - `zservices/training/rl_training_runtime_metadata.py::_REWARD_CANDIDATE_PACK_OVERRIDES`
- shaping 执行：
  - `zservices/training/rl_training_runtime.py::_build_reward_candidate_shaping`

这意味着：

- **第二张卡若想尽快开隔离 regression，必须优先复用这 5 类现成参数面**
- 当前文档里写的 `selectivity_penalty`，还只是业务设计语义，不是已接好的正式代码参数。

###### 2. 因此第二张卡固定拆成两版

1. `v2a`：**只复用现有参数面**
   - 目标：
     - 先验证“不新增 reward 组件，只靠现有参数面重新组合”，能不能把第一张卡的“活跃增多”副作用压回去。
   - 允许使用：
     - `multi_horizon_return_weights`
     - `retrace_penalty_coef`
     - `extension_gate`
     - `early_peak_decay_guard`
     - `ent_coef`
   - 不新增任何 reward shaping 新字段。

2. `v2b`：**只有在 v2a 失败且根因仍明确指向“选择性不足”时，才评估新增 reward 组件**
   - 候选新组件：
     - `selectivity_penalty`
   - 当前定位：
     - 只是后备设计方向；
     - 不是这一步默认就该上代码的内容。

###### 3. `v2a` 的推荐 pack 配置草案

- `optimization_pack_id`
  - 推荐命名：`opportunistic_reward_regression_v2a`
- 推荐参数草案：
  - `algo_overrides.ent_coef = 0.011`
  - `reward_shaping_config.enabled = true`
  - `reward_shaping_config.pack_family = opportunistic_reward_regression`
  - `reward_shaping_config.multi_horizon_return_weights`
    - `h5 = 0.30`
    - `h10 = 0.50`
    - `h20 = 0.20`
  - `reward_shaping_config.retrace_penalty_coef = 0.42`
  - `reward_shaping_config.extension_gate`
    - `min_unrealized_pnl_ratio = 0.08`
    - `min_take_profit_progress_ratio = 0.55`
    - `max_retrace_from_peak_ratio = 0.25`
    - `bonus = 0.008`
  - `reward_shaping_config.early_peak_decay_guard`
    - `min_peak_pnl_ratio = 0.06`
    - `min_drawdown_from_peak_ratio = 0.025`
    - `penalty = 0.024`

当前读法固定为：

- `h10` 提高：
  - 强化“机会型主收益窗是 10d 左右，不是越短越好”
- `retrace_penalty_coef` 提高：
  - 更重惩罚低质量参与后的回吐
- `extension_gate` 收紧：
  - 只有更像前排强票时，才放慢兑现
- `early_peak_decay_guard.penalty` 提高：
  - 更重惩罚“冲高后回吐还没兑现”的路径
- `ent_coef` 下调到 `0.011`
  - 目标是减少无效探索，不是把风格改成保守持有

###### 4. `v2a` 的隔离 schedule 草案

当前推荐直接复用第一张卡的 schedule 骨架，只替换：

1. `optimization_pack_id`
   - 从 `opportunistic_reward_regression_v1`
   - 改为 `opportunistic_reward_regression_v2a`
2. `algo_overrides.ent_coef`
   - 从 baseline 的 `0.015`
   - 改为 `0.011`
3. 其他训练量先保持第一张卡同级别：
   - `stage1_timesteps=30000`
   - `stage2_timesteps=12000`
   - `formal_repeat_runs=1`

当前固定建议：

- 先不提高训练量；
- 先保持与第一张卡相同的研究成本级别；
- 先看方向是否从“更活跃”纠正成“更挑机会”。

###### 5. `v2a` 的最小对照口径

固定继续复用第一张卡的矩阵口径：

- 日期：
  - `2024-10-23`
  - `2025-04-07`
  - `2026-05-07`
- seeds：
  - `42 / 52 / 62`
- 固定输入：
  - 继续做 fixed-selection / baseline comparable

原因固定为：

- 这 9 组已经足够回答：
  - 它是不是又把 trader 推向更活跃
  - 它有没有跨年基本稳定性
- 在第二张卡证明方向有效前，不值得扩大成长跑。

###### 6. 当前推荐的实施顺序

1. 先在文档与代码元数据里登记 `opportunistic_reward_regression_v2a`
2. 只补 pack override 和隔离 schedule 草案
3. 不改正式 baseline，不改默认训练计划
4. 跑完仍按同一矩阵评估
5. 只有当 `v2a` 仍明确卡在“选择性表达不够”，才讨论 `v2b(selectivity_penalty)`

当前一句话收口：

- **第二张卡先做 `v2a`，即“只复用现有 reward 参数面”的低风险版本；不要一上来就为了追求完美新增 reward 组件。**

###### 7. 当前实现状态（2026-05-23）

- 已完成：
  1. `tools/run_rl_training_from_schedule.py`
     - 已登记 `opportunistic_reward_regression_v2a` 的研究 pack 摘要；
  2. `zservices/training/rl_training_runtime_metadata.py`
     - 已登记 `opportunistic_reward_regression_v2a` 的 pack override：
       - `ent_coef=0.011`
       - `h5/h10/h20 = 0.30 / 0.50 / 0.20`
       - `retrace_penalty_coef = 0.42`
       - 更收紧的 `extension_gate`
       - 更强的 `early_peak_decay_guard`
  3. `runtime_data/tmp/opportunistic_reward_regression_v2a_schedule_20260523.json`
     - 已生成隔离 schedule 草案；
     - 顶层已显式标注 `draft_only=true`，防止误读成正式周训配置。
  4. Docker 定向测试已通过：
     - `tests/unit/test_run_rl_training_from_schedule.py`
     - `tests/zservices/training/test_rl_training_runtime_reward_candidate_packs.py`

- 当前仍未做：
  - 还没有实际开跑 `v2a` regression；
  - 还没有新增 `selectivity_penalty` 代码组件；
  - 还没有把 `v2a` 接进任何正式 baseline / 默认 schedule。

###### 8. `v2a` 实跑结果与当前判断（2026-05-24）

- 当前状态：
  - **已完成隔离矩阵验证，但仍不建议正式 promote**
- 本次执行口径：
  - 继续复用第一张卡的 `3` 个日期 × `3` 个 seed 固定输入矩阵；
  - 容器：`scheduler_iofast`
  - schedule：`runtime_data/tmp/opportunistic_reward_regression_v2a_schedule_20260523.json`
  - 产物：
    - `runtime_data/tmp/opportunistic_reward_regression_v2a_matrix_20260523.json`
    - `runtime_data/tmp/rl_reward_regression_last.json`
- 聚合结果：
  - `mean_delta_profitability_mean ≈ +0.00825`
  - `mean_delta_net0 ≈ +0.00476`
  - `mean_delta_net5 ≈ +0.00637`
  - `mean_delta_buy_rate ≈ -0.00492`
  - `mean_delta_executed_total ≈ -305.33`
  - `positive_delta_net5_count = 5 / 9`
  - `positive_delta_profitability_mean_count = 6 / 9`
- 与第一张卡相比，已由数据支持的改进：
  1. **方向明显修正了**
     - 第一张卡是：
       - 平均 `net5` 负
       - `buy_rate` 上升
       - `executed_total` 上升
     - `v2a` 变成：
       - 平均 `net5` 转正
       - `buy_rate` 下降
       - `executed_total` 下降
     - 人话：
       - 它确实把“更活跃交易”往回拉了；
       - 更接近“更挑机会、少乱试”的方向。
  2. **但稳定性仍不够正式 promote**
     - 当前预设最小通过线是：
       - `mean_delta_net5 > 0`
       - 且 `positive_delta_net5_count >= 6 / 9`
     - 实际只做到：
       - `mean_delta_net5 > 0`
       - 但 `positive_delta_net5_count = 5 / 9`
     - 说明：
       - 它不再像第一张卡那样明显跑偏；
       - 但仍没有稳定到“跨代表市场环境都能放心 promote”。
  3. **当前主要残差集中在 `2026-05-07 low_vol_up_2026`**
     - 该组 `3` 个 seed 中：
       - `42` 明显负向
       - `52` 负向
       - `62` 接近持平略负
     - 当前更像：
       - `v2a` 在高波动上行 / 急跌压力窗口里更有帮助；
       - 但在低波动上行窗口，可能有点过于收紧，错掉了一部分该参与的机会。
- 当前统一结论：
  - `v2a` **不是失败卡**
  - 也**还不是可 promote 卡**
  - 它的价值是：
    - 成功证明“第二张卡的方向比第一张卡更对”
    - 但还需要再做一轮小步收敛，才能判断是否值得进入正式候选

###### 9. 当前最推荐的下一步

- 不直接跳到 `v2b(selectivity_penalty)` 新增代码组件；
- 先做一张更小的 `v2a.1` 收敛卡，优先围绕：
  1. 稍微放松 `low_vol_up_2026` 这类窗口里的过度收紧
  2. 保留当前“交易更少、平均更赚钱”的大方向
  3. 继续不增加新 reward 组件，先只调现有参数面
- 当前更推荐先动的旋钮：
  - 略回调 `retrace_penalty_coef`
  - 略放松 `extension_gate`
  - `ent_coef` 暂不再继续下压
- 不推荐当前立刻做的事：
  - 不直接正式 promote
  - 不立刻新增 `selectivity_penalty` 代码组件
  - 不扩大成长窗全量长跑

###### 10. `v2a.1` 收敛卡设计（只读方案，2026-05-24）

- 当前已由数据支持的结论：
  1. `v2a` 的主问题不是“整体仍然太活跃”
     - 相反，它相对第一张卡，已经稳定地把：
       - `buy_rate` 往下拉
       - `executed_total` 往下拉
       - 同时把 `high_vol_up_2024 / sharp_down_2025` 两桶的平均 `net5` 明显拉正
  2. 当前真正拖后腿的桶，集中在 `2026-05-07 low_vol_up_2026`
     - 该桶 `3 / 3` seed 的 `delta_net5` 都不为正
     - 且相对第一张卡，平均 `delta_net5` 进一步变差约 `-0.0276`
     - 人话：
       - 第二张卡把“少乱试”这件事做对了；
       - 但在慢涨环境里，收得有点过头，错掉了一部分该参与的机会
- 因此 `v2a.1` 的目标不是重做第二张卡，而是：
  1. 保留 `v2a` 已经证明有效的方向：
     - 更少交易
     - 更少无效探索
     - 在高波动上行 / 急跌压力窗口里维持收益优势
  2. 只修一个残差：
     - 放松低波动上行窗口里的过度收紧

###### 11. `v2a.1` 推荐只调的参数面

- 推荐继续坚持：
  - **不新增 reward shaping 新字段**
  - **不新增 `selectivity_penalty`**
  - **`ent_coef` 先保持 `0.011` 不动**
    - 原因：
      - 当前问题不像“探索还太多”
      - 更像 reward 内部对“先走出一点利润、再延续持有”的奖励不够宽容
- 推荐第一优先级调整：
  1. `retrace_penalty_coef`
     - `v2a`: `0.42`
     - 推荐 `v2a.1`: `0.38` ~ `0.40`
     - 推荐首档：`0.39`
     - 原因：
       - 该项直接按 `max(0, pnl_ratio) * retrace_from_peak_ratio * coef` 扣分
       - 低波动慢涨窗口里，轻微回撤本来就更常见
       - `0.42` 相比第一张卡的 `0.35` 偏重，容易把“正常震荡中的好票”也压掉
  2. `extension_gate`
     - `v2a` 当前：
       - `min_unrealized_pnl_ratio = 0.08`
       - `min_take_profit_progress_ratio = 0.55`
       - `max_retrace_from_peak_ratio = 0.25`
       - `bonus = 0.008`
     - 推荐 `v2a.1` 首档：
       - `min_unrealized_pnl_ratio = 0.07`
       - `min_take_profit_progress_ratio = 0.50`
       - `max_retrace_from_peak_ratio = 0.30`
       - `bonus = 0.010`
     - 原因：
       - `v2a` 的延续奖励触发条件比第一张卡明显更苛刻
       - 在慢涨行情里，很多强票并不会很快达到 `8%` 未实现利润，或很快走到 `0.55` 的止盈进度
       - 如果这时候延续奖励给得太晚、太少，就容易学成“见到轻微回撤就早点收”
- 当前不建议第一轮就动的参数：
  1. `multi_horizon_return_weights`
     - 先保留 `0.30 / 0.50 / 0.20`
     - 原因：
       - 当前跨窗口方向问题更像“持有过程惩罚/奖励过紧”
       - 不是 horizon 权重本身已经被数据证明有明显主责
  2. `early_peak_decay_guard`
     - 先保持 `v2a` 不动
     - 原因：
       - 它更像防“冲高回落没兑现”的保护项
       - 目前还没有直接证据表明这一项是主责
       - 先只动 `retrace_penalty + extension_gate`，更容易读清因果

###### 12. `v2a.1` 的预期验证口径

- 推荐继续复用相同的 `3` 日期 × `3` seed 固定输入矩阵，先做最小可比验证
- 对 `v2a.1` 的通过预期，优先看：
  1. `low_vol_up_2026` 不再是 `0 / 3` 正向
  2. 全局 `positive_delta_net5_count` 至少提升到 `6 / 9`
  3. 不明显破坏当前 `v2a` 已经拿到的“交易更少”方向
- 若 `v2a.1` 做到：
  - `low_vol_up_2026` 至少转成接近持平或部分转正
  - 同时 `high_vol_up_2024 / sharp_down_2025` 不明显回吐
  - 才值得进入下一轮 promote 讨论
- 若 `v2a.1` 仍失败，再考虑：
  - 是不是需要第二层微调 `early_peak_decay_guard`
  - 或是否进入 `v2b(selectivity_penalty)` 的新增组件评估

###### 13. `v2a.1` 默认生产最小预演卡（2026-05-24）

- 当前已由数据支持的前提：
  1. `v2a.1` 不是噪音结论
     - 相对 baseline，在扩到 `2024/2025/2026` 共 `6` 日期 `18` 样本后，`mean_delta_net5` 仍保持平均正向；
     - 但这仍属于研究矩阵层证据，不等于“默认训练入口已切换成功”。
  2. 当前真正缺的不是继续拧参数，而是把“research pack -> 默认生产入口”的工程链条走通一次
     - 当前代码已注册：
       - `optimization_lane=reward_candidate`
       - `optimization_pack_id=opportunistic_reward_regression_v2a1`
     - 但 `config/training_schedule.json` 的正式默认入口，仍是 baseline 周训口径。
- 这张卡只回答一个问题：
  - **若把 `opportunistic` 的默认训练入口临时切到 `v2a.1`，正式训练链能否干净地产生 challenger、形成 compare / promotion_evidence / incumbent 候选留痕，并证明“切默认”这件事本身可行。**
- 这张卡不再重做大矩阵，也不继续开新参数分支：
  - 不再补 `v2a.2 / v2a.3`
  - 不扩大历史窗口长跑
  - 不直接改正式 current
- 最小动作边界：
  1. 只为 `opportunistic` 临时构造一份默认化 schedule
     - 把默认入口改成：
       - `optimization_lane=reward_candidate`
       - `optimization_pack_id=opportunistic_reward_regression_v2a1`
     - 其它 baseline 行为参数保持不变
  2. 只跑一次最小 formal challenger
     - 目标不是再证明 reward 思路
     - 而是验证：
       - manifest 是否带正确 optimization metadata
       - compare / promotion_decision 是否完整形成
       - challenger 是否具备进入 incumbent/current 决策链的资格
  3. 不直接写正式 current
     - 只有这张最小预演卡通过后，才允许进入“是否切默认生产”的最终决定
- 统一读法：
  - 这张卡的意义是验证“默认生产切换动作”，不是重跑一轮研究结论；
  - 若通过，即可支持把 `v2a.1` 从 research pack 提升为默认生产入口候选。

##### 4.3.1A `opportunistic` 第一张正式 reward regression 实施卡（执行版）

这一卡是当前最推荐的第一张 reward 实施卡，但仍严格限制在：

- `reward_candidate / regression / offline_eval`
- **不直接改正式 baseline**
- **不与 selector / downstream / observation / execution 其他正式改动混轮**

###### 1. 这张卡到底想修什么

- 只修一件事：
  - 当 `opportunistic` 已经命中前排强票后，
  - 当前 RL 是否没有把“短中期快速拉开收益差、该兑现时及时兑现、该防回吐时及时防回吐”表达清楚。

人话：

- 不是修“买什么票”；
- 不是修“账户给不给钱”；
- 不是修“能不能突破一手限制”；
- 只修“已经买到后，怎么更像机会型 trader 地去拿和兑现”。

###### 2. 这张卡允许改什么

只允许改下面两类：

1. reward candidate 组件
   - `multi_horizon_return`
     - 初始权重：`5d=0.40 / 10d=0.45 / 20d=0.15`
     - 固定读法：
       - `10d` 略高于 `5d`
       - `20d` 只保留低权重，不允许升为主导
   - `retrace_penalty`
     - 第一轮设为四个 trader 里最高档
     - 重点惩罚：
       - 已有明显浮盈后的大幅回吐
   - `extension_gate`
     - 只在高置信续航时允许少一点过早兑现
     - 不得写成固定持有天数门
   - `early_peak_decay_guard`
     - 惩罚“冲高后迅速回吐却没有兑现”的路径

2. 训练参数的小步协同
   - 只允许调：
     - `ent_coef`
   - 推荐第一轮候选：
     - `0.015 -> 0.013`
   - 可接受试探范围：
     - `0.012 ~ 0.014`

###### 3. 这张卡明确禁止改什么

第一轮明确禁止一起改：

- `gamma`
- `turnover_penalty_coef`
- `holding_count_penalty_coef`
- `preferred_holding_count_min/max`
- `buy_step_ratio`
- `risk_pressure_reward_scale`
- selector current
- downstream 正式规则
- observation schema
- execution / lot-size / seat budget / order allocation

原因固定为：

- 这些改动会把问题改写成别的职责；
- 一旦一起动，就无法回答“到底是 reward 变好了，还是别的环节替它赚钱了”。

###### 4. 这张卡的实现输入

实施时固定复用现有输入，不新造第二套链：

- 正式 baseline：
  - 当前 `opportunistic` incumbent / compatible parent
- reward 车道：
  - `reward_candidate`
- 对照方式：
  - baseline vs 单张 candidate
- 证据链：
  - `offline_eval`
  - `promotion_evidence`
  - training runtime compare
  - 必要时附加 held / replay 解释证据

###### 5. 这张卡的验收指标

第一轮验收只看下面这些，且必须一起解读：

1. 收益主指标
   - `profitability_after_fee_estimate.net5`
   - `profitability_mean`

2. 行为校验指标
   - `buy_rate / sell_rate / executed_total`
   - 是否仍表现为异常短切
   - 是否出现更像“先抓爆发，再自然兑现”的行为

3. 安全校验指标
   - `20d / 60d` 真钱证据不能明显劣化
   - 回撤不能显著恶化
   - 无效动作不能明显上升

###### 6. 通过标准

第一轮建议通过标准固定为：

1. `net5` 明确优于 baseline，且不是噪音级微动
2. 没有出现明显更差的回撤 / 费用 / 无效动作
3. 行为解释上更像：
   - 少一点乱切
   - 多一点抓到爆发后的自然兑现
   - 少一点冲高回吐不兑现

###### 7. 失败标准

出现下面任一条，就判这张卡失败或至少不应 promote：

1. 收益没改善，但交易更乱
2. 收益改善很小，但回撤或费用明显变差
3. 只是单纯卖得更快，却没有体现“更高质量兑现”
4. `20d / 60d` 真钱证据明显受伤
5. 行为变成“更频繁砍飞强票”

###### 8. 失败后怎么处理

若第一张卡失败，固定顺序是：

1. 先保留 reward 组件设计结论
2. 不立刻去动：
   - `gamma`
   - `turnover_penalty_coef`
   - `holding_count_penalty_coef`
3. 先复盘失败类型属于哪一类：
   - reward 方向错
   - `ent_coef` 过高或过低
   - 上游票质量仍主导
4. 只有在失败归因明确后，才允许开第二张更小的 reward candidate 卡

###### 9. 当前推荐一句话

- **`opportunistic` 第一张卡应做成“reward 主改 + ent_coef 小降”的单变量主试验，不得把它做成多参数混改包。**

#### 4.3.2 第二轮 reward regression：`explorer`

- 当前 baseline 真实参数（已从 `2026-05-17` 训练产物核对）：
  - `reward_mode=log_return_net_fee`
  - `turnover_penalty_coef=0.00009`
  - `invalid_action_penalty=0.001`
  - `preferred_holding_count_min/max = 4 / 6`
  - `holding_count_penalty_coef=0.004`
  - `risk_pressure_reward_scale=0.3`
  - `gamma=0.99`
  - `ent_coef=0.04`
  - `continue_stage1_scale=0.55`
  - `continue_stage2_scale=1.25`
  - `buy_step_ratio=0.18`
  - 当前读法：
    - baseline 已经明显允许更高探索、更长续训、更宽持仓数量带；
    - 但 reward 仍未把“修复确认后续航”单独奖励出来，当前更多只是“允许去试”，不是“学会试对后继续拿”。
- 目标：
  - 验证偏 `20d > 10d > 5d` 的多周期收益表达，是否能更好保留修复确认后的中期续航。
- 为什么第二个做它：
  - 本地 oracle 研究显示，`explorer` 的强票更像修复后继续走，而不是短打试错；
  - 它比 `stable / trend` 更容易在 reward 层单独识别“修复确认后给时间”的增益，因此适合作为第二个 trader。
- 候选改动边界：
  - `base_reward` 继续保持 `log_return_net_fee`；
  - 只在 reward candidate 内增加或增强：
    - `multi_horizon_return`，权重偏 `20d > 10d > 5d`
    - 中等强度 `retrace_penalty`
    - 更强调修复确认后的 `extension_gate`
    - `false_repair_penalty`
      - 对“修复失败后迅速转弱”的路径做轻中度惩罚
      - 避免 reward 只学会一味放长
  - 不奖励乱试错；
  - 不在这一轮同步改 observation 字段集合或 downstream。
- 第一轮训练参数建议：
  - 保持：
    - `gamma=0.99`
    - `continue_stage1_scale=0.55`
    - `continue_stage2_scale=1.25`
    - `buy_step_ratio=0.18`
  - 建议候选微调：
    - `ent_coef: 0.04 -> 0.028 ~ 0.035`
      - explorer 当前探索偏高，适合作为第二轮一起验证“少一点乱试，多一点修复确认后持有”；
      - 不建议一步砍到 `trend/stable` 水平。
    - `turnover_penalty_coef`
      - 第一轮可保持不动；
      - 若 reward regression 表现为“仍然乱试后快切”，再考虑第二批把它轻度上调。
    - `holding_count_penalty_coef`
      - 第一轮保持 `0.004`；
      - 不提前把持仓数收紧成另一种交易哲学。
- 重点观察指标：
  - 中期收益保留是否改善；
  - `profitability_after_fee_estimate.net5`
  - 动作是否从“试一下就切”变成“修复后持有更自然”
  - `20d / 60d` 真钱证据是否保持不差于当前主线
- 停止条件：
  - 收益没有增益；
  - 只是延长错误持仓，没有带来修复后续航收益；
  - 风险和回撤明显上升。

#### 4.3.3 `stable / trend` 暂缓原则

- 当前不建议先开 `stable / trend` 的 reward regression。
- 原因不是它们不重要，而是：
  - 本地 oracle 研究已经明确支持它们也需要分 trader 的多周期 reward，而不是沿用统一表达；
  - 本地 oracle 结果更像“利润保留与回吐控制”问题；
  - 这两类更容易和 upstream 票质量、downstream 止盈节奏互相缠绕；
  - 在 `opportunistic / explorer` 没先压出更清楚的 reward regression 证据前，过早并行只会降低归因质量。
- 重新进入条件：
  - 前两轮 reward regression 至少有一轮给出清晰正反结论；
  - selector / downstream 当前轮次没有继续大改；
  - 能明确区分“持有表达问题”与“候选票本身不够强”。

补充当前最新读法（北京时间 2026-05-20）：

- `stable` 的这条“暂缓”现在要更精确地理解：
  - **不是说 `stable` 的 RL / reward 不重要**；
  - 而是说 **在 `stable selector v4` 刚确认可进生产时，不应和 selector promote 同轮混改**。
- 当前本地数据已进一步支持：
  - `stable` 真实更强的票，不是最低波动防守票；
  - 而是 **中等波动、趋势转强、利润保留更好** 的稳健续航票。
- 因此 `stable` 的 reward lane 后续要跟进，但顺序应是：
  1. 先让 `stable selector v4` 作为上游正式口径落地；
  2. 再单独进入 `stable` 第三轮 reward regression；
  3. 不与本轮 selector promote 混成一次改动。

#### 4.3.4 第三轮 reward regression：`stable`

- 当前 baseline 真实参数（已从 `2026-05-17` 训练产物核对）：
  - `reward_mode=log_return_net_fee`
  - `turnover_penalty_coef=0.0005`
  - `invalid_action_penalty=0.001`
  - `preferred_holding_count_min/max = 3 / 5`
  - `holding_count_penalty_coef=0.006`
  - `risk_pressure_reward_scale=0.3`
  - `gamma=0.99`
  - `ent_coef=0.004`
  - `continue_stage1_scale=0.45`
  - `continue_stage2_scale=1.10`
  - `buy_step_ratio=0.10`
  - 当前读法：
    - baseline 已经在四者里最保守，强调较高换手惩罚、较低探索、较小买入步进；
    - 因此 `stable` 第一修题不该是“再压得更保守”，而应是让 reward 更会识别“利润保留质量好时别卖早”。
- 目标：
  - 验证偏 `20d > 10d > 5d` 的利润保留型表达，是否能减少对稳健续航票的过早止盈。
- 为什么放第三轮：
  - 本地数据已显示 `stable` 的强票核心不是短爆发，而是 `retention_20d / retention_60d` 更好、`mae_20d / retrace_20d` 更低；
  - `stable` selector 已先经历“runtime override promote -> candidate model + override off -> 第二段退役完成”的完整收口，当前 reward regression 不再和 selector promote 混轮；
  - 下一步只允许在新 selector current 稳定口径上单独验证 reward，避免把“上游已修正”和“持有表达变化”混成一个结论。
- 候选改动边界：
  - `base_reward` 继续保持 `log_return_net_fee`；
  - 只在 reward candidate 内增加或增强：
    - `multi_horizon_return`，权重偏 `20d > 10d > 5d`
    - 中高强度 `retrace_penalty`
    - 面向“利润保留质量持续良好”放行的 `extension_gate`
  - 不做短打化 reward；
  - 不把未来路径字段直接硬塞进实时 selector 主链。
- 选股风格对齐后的 reward 设计补充：
  - 当前 `stable` 已不是“越低波动越好”的防守票读法；
  - 更接近的正式业务目标应是：
    - 先选到“利润留得住、回撤更浅、续航更自然”的强票；
    - 再让 RL 少做“刚有浮盈就提前兑现”的动作；
  - 因此 reward regression 的核心不是奖励更久持有本身，而是奖励：
    - 中期利润保留；
    - 较低的中途利润回吐；
    - 在续航未破坏时不过早卖出；
  - 同时明确不奖励：
    - 单纯拖久弱票；
    - 只靠高波动制造账面波动的伪稳健票；
    - 与 `stable selector v4` 已确认风格相反的短爆发快兑现行为。
- 建议纳入 candidate reward 的最小组件：
  - `multi_horizon_return`
    - 推荐初始权重：`5d=0.15 / 10d=0.35 / 20d=0.50`
    - 目的：把主奖励重心放在“利润最终有没有留下来”，不是只看短期浮盈。
  - `retrace_penalty`
    - 优先惩罚 `mfe` 之后的大幅回吐，而不是惩罚正常震荡；
    - 目标是让模型少接受“拿到浮盈又吐回去”的路径。
  - `extension_gate`
    - 只在“利润保留质量仍好、趋势未明显破坏、回吐风险未显著上升”时放行少一点过早卖出；
    - 不允许写成统一最短持有天数。
  - `risk_guard`
    - 保留当前正式风险底线；
    - `stable` reward lane 不负责替代 risk / downstream / final target 的职责。
- 第一轮训练参数建议：
  - 保持：
    - `gamma=0.99`
    - `ent_coef=0.004`
    - `turnover_penalty_coef=0.0005`
    - `buy_step_ratio=0.10`
  - 候选微调原则：
    - `stable` 第一轮原则上**只改 reward，不改 algo 行为参数**
    - 原因：
      - 当前 baseline 已足够保守；
      - 再同时调低探索、调小步进或抬高换手惩罚，会把 reward 归因污染掉。
  - 唯一允许的轻微参数候选：
    - `gamma: 0.99 -> 0.992 ~ 0.994`
      - 只在第一轮 reward 已显著偏向中期利润保留、但训练表现仍明显短视时，才考虑第二批验证；
      - 不是当前第一轮默认动作。
- 数据支持与只读证据来源：
  - 本地 `oracle-first` 跨 2024/2025/2026 的全量研究已支持：
    - `stable` top 股票更像“利润保留型强票”；
    - 相比中位样本，`retention_20d / retention_60d` 更强；
    - `mae_20d / retrace_20d` 更低；
    - 最优持有读法更接近 `20d > 10d > 5d`，不是短打。
  - 本轮 `stable selector v4` 正式 promote 后，也进一步支持：
    - selector 上游正在向“利润保留型强票”收敛；
    - reward lane 应顺着这个风格继续放大，而不是改成另一种交易哲学。
- 实施前前置条件：
  1. `stable selector v4` 以正式 current 单独稳定一段；
  2. 不与 `stable` downstream 放权、小步 execution 调整、其他 trader reward 改动混轮；
  3. 先完成 selector/training 承接 no-write compare，再谈 reward regression；
     - 当前第一优先承接候选固定为：
       - `selector_stable_drawdown_aware_compounding_quality_v2`
     - 这一步真正要回答的是：
       - override 当前救回的“利润保留型强票”，能否先在 selector 训练层自然前移；
       - 若这一步都接不住，reward lane 继续往后推，只会把错误上游放大。
     - `2026-05-20` 这一步已完成，且结果显著为正：
       - `top10_20d: -0.0663 -> +0.1039`
       - `top10_60d: -0.1611 -> +0.2340`
       - `breadth_20d_ex: -0.0048 -> +0.0165`
       - `breadth_60d_ex: -0.0323 -> +0.0353`
       - `dd_avg: 0.1797 -> 0.1537`
     - 当前固定读法：
       - selector / training 承接方向成立；
       - 但 reward lane 仍不能立刻开工，因为 override 退役 compare 还没完成。
     - `2026-05-21` 又补了一步 `current_on / current_off / candidate(override off)` 最小 compare：
       - override 当前救回票总计 `6` 只
       - `candidate_off` 仍是 `6/6` 都能保留在 `candidate_top20`
       - 但 `0/6` 能自然进入 `selected_top12`
       - 旧版一次性 compare 的“相对 `current_off` 为 `0` 增益”已确认是技术口径错误：
         - 当时只替换了 manifest 路径字段，没有真正替换 `payload["model"]`
         - 因而 `candidate_off` 实际仍在复用 baseline 模型
       - `2026-05-21` 用正确 candidate payload 重跑后的真实结果：
         - 相对 `current_off`：
           - `5d avg_delta_mean ≈ +0.32pp`
           - `10d avg_delta_mean ≈ +0.32pp`
           - `20d avg_delta_mean ≈ +2.93pp`
         - 相对 `current_on`：
           - `5d avg_delta_mean ≈ +0.32pp`
           - `10d avg_delta_mean ≈ +0.18pp`
           - `20d avg_delta_mean ≈ +2.59pp`
     - 当前固定读法进一步收口为：
       - `stable` 现在不是“训练老师方向错了”；
       - 而是“candidate 新模型整体真钱更强，但 selector 最终前排承接仍没按 override 同职责接住那 6 只边界票”；
       - 所以 reward lane 继续后置，不能越过 override 退役 compare，也不能继续沿用旧的假 `0` 增益结论。
     - 同日补的 `rank bridge` 只读归因又进一步确认：
       - 那 `6` 只 override 边界票在 `current_off` 的 `raw_rank / final_rank` 平均约为 `56 / 67.8`
       - 到 `candidate_off` 后进一步掉到约 `111.2 / 116.3`
       - `0/6` 进入 `candidate_off final_top12`，仅 `1/6` 进入 `final_top20`
       - style-fit 仍在压分，但不是主因；主因是 candidate 新模型的 raw rank 本身就没把它们放进前排
     - 因此对 reward lane 的含义也更清楚：
       - 当前不该把问题误判成“reward 没学会多拿几天”；
       - 而应先承认是“上游新模型已经换成另一套更赚钱票型，但还没学会承接 override 同职责边界票”。
     - 同时业务目标优先级也要纠偏：
       - `stable` 的第一目标是整体更赚钱、且回撤不过度恶化；
       - 不是要求 candidate 新模型逐只复刻 override 当年救回的那几只票；
       - 那 `6` 只票更适合作为解释样本和盲区样本，而不是 reward / selector 的硬验收项。
     - `2026-05-21` 已进一步完成正式第一段切换：
       - `stable` current 已切到 `candidate model + override off`
       - `stable_selector_rerank_v4.enabled = false`
       - 因此 reward lane 当前要服从的新边界是：
         - 先观察“没有 override 的 stable formal current”是否稳定
         - 再决定是否还有必要推进第二段代码退役后的 reward 补强
  4. 因此 `stable` 当前固定顺序变成：
     - 先做 selector/training 承接 compare
     - 再做 override 退役 compare
     - 只有前两步已收口，才开第三轮 reward regression
  
### 4.3.5 `trend` reward regression 的上游进入条件补充（2026-05-20 更新）

- 当前新增只读证据：
  - [runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json)
  - [runtime_data/tmp/trend_post_schema_variant_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_post_schema_variant_probe_20260520.json)
  - [runtime_data/tmp/trend_soft_gate_promote_preflight_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_soft_gate_promote_preflight_20260520.json)
  - [runtime_data/tmp/trend_soft_gate_promote_scope_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_soft_gate_promote_scope_probe_20260520.json)
  - 同日又补了 `L2/L3/L4` 的 label-domain no-write compare。
- 当前固定读法：
  - `trend reward regression` 还不能进入正式实施；
  - 当前更高优先级的主矛盾仍在上游 selector / raw ranker mismatch，不在 reward 主脑。
- 已确认的上游边界：
  1. 旧 `strong` 窗口存在明确的 `stock_behavior` 旧 schema 缺口；
     - `2024-11-29` 之前不能公平验证 `amount_ratio_10v10 / volume_ratio_10v10 / energy_*`
     - 新 schema 完整窗口从 `2024-12-02` 开始
  2. 前段 challenger 仍有研究价值，但当前不建议继续一刀切 gate 微调；
     - post-schema 12 窗口与完整 18 窗口都支持：全局 `soft gate` 优于第一版硬 gate
     - promote preflight 也已确认：`used_fields_ready_windows = 12/12`
     - 但 `formal_current_ready` 仍未成立，主阻塞收敛到 `post-schema normal bucket` 的 `20d` 均值仍为负
  3. 当前不适合复制 `explorer v5+50` 那种“先缩池再说”的思路；
     - `trend` 的问题更像部分 `normal` 窗口里前段方向被带偏，
     - 而不是单纯第一阶段池子过宽。
- `L2/L3/L4` 当前只允许按下面口径继续读：
  - `L2 industry_neutral_off_all`
    - 是当前最干净的真钱改善候选：
      - `top10_20d: -0.0576 -> -0.0324`
      - `top10_60d: -0.1328 -> -0.0094`
      - `20d q10: -0.3113 -> -0.1016`
      - `dd_avg: 0.1659 -> 0.0965`
    - 但 breadth 仍未转正：
      - `breadth_20d_ex = -0.0154`
      - `breadth_60d_ex = -0.0057`
    - 当时只能记为“最干净候选”，还不是正式 promote 候选；
    - 但该判断已在 `2026-05-21` 的 breadth 残差归因后更新：
      - `L2` 已具备 `trend selector-scope targeted adopt` 的正式候选资格。
  - `L3 time_decay_half_life_42`
    - 当前视为无有效行为变化；
    - 不再作为 reward lane 进入条件的正向证据。
  - `L4 raw_return_plus_no_industry_neutral`
    - `60d` 很强，但混杂更大：
      - `top10_60d: -0.1328 -> +0.1246`
      - `breadth_60d_ex: -0.0015 -> +0.0441`
    - 同时：
      - `top10_20d` 仍为 `-0.0150`
      - `dd_avg: 0.1659 -> 0.1824`
      - 标签分布明显更接近 `raw_return`
    - 因此当前只保留为长周期强化反证，不直接上升为默认路线。
- `2026-05-21` 的 symbol 级 diff 又进一步确认：
  - `L2`
    - `top10` 日均重叠仅约 `0.41`
    - 换进票平均更像：
      - 更高 `avg_amount_60d / total_mv_log / circ_mv_log`
      - 更高 `return_10d / return_20d / return_60d`
      - 更低 `volatility_20d`
      - 更浅 `10d/20d/60d` 回撤
    - 当前更像把“大票真趋势续航样本”放回前排。
  - `L4`
    - `top10` 日均重叠约 `0.69`
    - 换进票平均更像：
      - 更高 `return_5d/10d/20d/60d`
      - 更高 `avg_amount_60d / total_mv_log`
      - 但也更高 `volatility_20d / crash_tail_ratio_20d`
      - `10d/20d` 平均回撤反而更深
    - 当前更像“更强 absolute trend capture + 更大混杂”的长周期进攻票。
- 进一步的前段画像归因也已指向：
  - 负拖累窗口里，challenger 新前置票相对被替票更高的是：
    - `amount_ratio_10v10`
    - `volume_ratio_10v10`
    - `energy_confirm_uptrend`
    - `turnover_spike_freq_20d`
  - 但并没有更高的：
    - `return_20d`
    - `relative_strength_20d`
  - 当前更像是把 `trend` 往“右侧强确认/强爆发”方向推得略过，而不是稳稳推向“中期趋势已站稳、后面还能延续”的票。
- 因此当前 `trend reward regression` 继续后置，固定下一步只有两件事：
  1. 默认先按更干净的 `L2` 路线继续
  2. 只补“为什么 `L2` breadth 仍未转正”的最小归因
- `2026-05-21` 已完成 `L2 breadth` 最小残差归因，当前固定结论为：
  - `17` 个可比 `20d` 窗口里，`selected_top12 20d avg_delta_mean` 仍为正，约 `+0.0070`
  - `short_risk / extreme_risk` 明显为正，`strong / normal` 仅近零小幅拖累
  - breadth 主残差已收敛为少数 `normal` 窗口：
    - `2025-08-04`
    - `2025-01-02`
    - `2026-04-02`
    - `2026-02-13`
  - 其中又分成两类：
    1. `candidate_top20` 本身也转负，说明前段在少数 `normal` 轮动里仍会右侧强确认过头；
    2. `candidate_top20` 已转正但 `selected_top12` 转负，说明还有一部分残差留在最终前排压缩层
  - 因此当前读法必须更新为：
    - `L2` 已不再是“breadth 没转正所以不能 promote”的状态；
    - 更准确的说法是：**`L2` 已经具备 `trend selector-scope targeted adopt` 的正式候选资格，只是残差代价和适用边界也已经被量化出来了。**
- 同日已完成正式落地：
  - `trend` current 已切到 `lgbm_ranker__2026-05-20__selector_quality_repair__lgbm_train_20260520_220402`
  - `trend` 当前 formal scope 已变为 `shared_scope_all_traders`
  - `trend` 当前 formal label 已变为 `label_v7_trend_retention_v2_h10`
  - 当日第一段 targeted adopt 后，第二段代码退役已完成；`stable_selector_rerank_v4` 不再属于当前正式 selector 能力
- 在这一步完成前：
  - 不得把 `trend` 主矛盾改写成 reward 主矛盾
  - 不得再新增新的前段阈值分叉

#### 4.3.6 第四轮 reward regression：`trend`

- 当前 baseline 真实参数（已从 `2026-05-17` 训练产物核对）：
  - `reward_mode=log_return_net_fee`
  - `turnover_penalty_coef=0.00035`
  - `invalid_action_penalty=0.001`
  - `preferred_holding_count_min/max = 3 / 5`
  - `holding_count_penalty_coef=0.006`
  - `risk_pressure_reward_scale=0.3`
  - `gamma=0.995`
  - `ent_coef=0.012`
  - `continue_stage1_scale=0.42`
  - `continue_stage2_scale=1.00`
  - `buy_step_ratio=0.15`
  - 当前读法：
    - baseline 已经在四者里拥有最高 `gamma`，说明训练侧本来就在偏向更长一点的趋势保留；
    - 因此 `trend` 当前更可能是“reward 与上游票型还没完全对齐”，不是简单因为训练太短视。
- 目标：
  - 验证偏 `20d ~= 10d > 5d` 的趋势保留表达，是否能更好区分“真趋势延续”与“假突破回吐”。
- 为什么放第四轮：
  - 本地 oracle 研究支持 `trend` 也需要分 trader 的多周期 reward；
  - 但它和上游候选质量、selector 传导、假突破过滤纠缠最深，归因难度最高。
- 候选改动边界：
  - `base_reward` 继续保持 `log_return_net_fee`；
  - 只在 reward candidate 内增加或增强：
    - `multi_horizon_return`，权重偏 `20d ~= 10d > 5d`
    - 高强度 `retrace_penalty`
    - 面向“趋势未破坏、回吐风险未显著上升”放行的 `extension_gate`
    - `false_breakout_penalty`
      - 对“冲高确认后迅速走坏”的路径做定向惩罚
      - 不把普通回踩一并打死
  - 不把 `trend` 误做成 `opportunistic` 式快兑现；
  - 不在这一轮同时补 selector 和 downstream 正式规则。
- 第一轮训练参数建议：
  - 保持：
    - `gamma=0.995`
    - `continue_stage1_scale=0.42`
    - `continue_stage2_scale=1.00`
    - `buy_step_ratio=0.15`
  - 建议候选微调：
    - `ent_coef: 0.012 -> 0.010 ~ 0.011`
      - 只做轻度收紧，减少“趋势未走坏却过度试探切换”；
      - 不把 trend 压成 stable。
    - `turnover_penalty_coef`
      - 第一轮保持 `0.00035`；
      - 因为 trend 当前主问题更像“假突破与真趋势区分”而非换手过高。

#### 4.3.7 当前 baseline 的统一事实与后续设计边界

这一段单独固定，避免后面再把“当前 reward candidate 已经很深入”误读成事实。

1. **当前正式 baseline 已经存在分 trader 训练风格，但主要体现在浅层参数**
   - `stable`
     - 更低探索、更高换手惩罚、更小买入步进
   - `trend`
     - 更高 `gamma`，偏向更长一点的趋势收益保留
   - `opportunistic`
     - 更紧的持仓数量带、更低换手惩罚、偏快续训节奏
   - `explorer`
     - 最高探索、最长第二阶段续训、最宽持仓数量带

2. **当前正式 baseline 尚未完成的，是分 trader reward 主体语义**
   - 现在四者虽然参数有差异，
   - 但 reward 主脑仍主要是：
     - `log_return_net_fee`
     - `turnover_penalty`
     - `invalid_action_penalty`
     - `risk_pressure_reward_scale`
     - `preferred_holding_count`
   - 还没有真正把：
     - 爆发后快兑现
     - 修复后续航
     - 利润保留
     - 假突破回吐
     这四类 trader 风格差异写进 reward 主体。

3. **因此后续最科学的做法不是“四套全部重训哲学”，而是“两层分工”**
   - 第一层：
     - 保留当前 baseline 已有的 trader 风格超参数分层
   - 第二层：
     - 在 reward candidate / regression 里，补齐真正的多周期收益、回吐惩罚、续航放行门
   - 人话：
     - 训练性格已经有一点不同；
     - 真正没写够的，是“赚哪种钱、怎么防回吐、什么时候该多给时间”。

4. **训练参数设计的总原则**
   - reward 是主变量，algo 参数只是协同小步调整；
   - 第一轮默认不同时大改：
     - `gamma`
     - `turnover_penalty_coef`
     - `holding_count_penalty_coef`
    - `buy_step_ratio`
    - 第一轮最适合跟 reward 一起轻调的，主要是：

#### 4.3.8 `RL` 模型门 / business advisory 统一治理（当前临时插入项）

#### 4.3.9 `RL formal training` early-stop 安全退役（2026-05-27 新增）

- 当前问题：
  - `2026-05-26` 的 `1000K+250K` 统一正式重训已证明，当前 `RL formal training` 的 early-stop 不再只是“节省算力的保守保险丝”，而会系统性污染训练证据：
    - `stable / opportunistic / explorer` 停在 `800007`
    - `trend` 停在 `800023`
    - `stage2_actual=0`
  - 其实际表现更像“80% 后连续补检查”，而不是“后半程稀疏抽查”。
- 当前推荐方向：
  - 不先修参数；
  - 直接退役 `RL formal training` 这条 early-stop；
  - 不外溢到 `market_env` 或其他训练系统。
- 唯一实施入口：
  - `runtime_data/tmp/rl_formal_training_early_stop_retire_card_20260527.md`
- 当前纪律：
  1. 这张卡只覆盖：
     - `zservices/training/rl_training_runtime.py`
     - `zservices/training/rl_training_runtime_progress.py`
     - `config/training_schedule.json`
     - `tools/run_rl_periodic_scratch_challenger.py`
     - 相关 RL training tests / docs / manifest 兼容壳
  2. 明确不动：
     - `market_env` 训练里的 `early_stopping_patience`
     - reward / model gate / selector / downstream / 资金逻辑
  3. 当前下一步不是直接重训，而是先实施这张退役卡，再回到统一重训判断。

- 实施收口（2026-05-27）：
  1. 已完成 `RL formal training` 主链 early-stop 退役：
     - runtime 不再读取 / 传递 early-stop 参数；
     - progress callback 不再执行 early-stop 检查；
     - 正式训练不再因 early-stop 提前截断预算。
  2. 已完成入口清理：
     - `config/training_schedule.json` 已删除 4 trader formal training 的 early-stop knobs；
     - `tools/run_rl_periodic_scratch_challenger.py` 已删除 `--disable-early-stop` 与对应 schedule 注入。
  3. 已保留 manifest 兼容壳：
     - `metadata.training_early_stop.enabled=false`
     - `metadata.training_early_stop.status=retired`
     - `metadata.training_early_stop.reason=retired_from_rl_formal_training`
  4. Docker/app 最小验证已通过：
     - `test_rl_training_runtime_writes_manifest_and_history`
     - `test_rl_training_runtime_records_retired_early_stop_metadata`
  5. 当前下一步回到统一正式重训后的只读根因拆分，不立即再开新训练。

- 当前定位：
  - 这是沿 `fix-celue-1` 主线临时插入的必要治理卡；
  - 不改 `fix-celue-1` 的总入口地位；
  - 也不新开第二套 `RL` 正式治理主线。
- 为什么现在必须插入：
  - 当前 `stable / opportunistic` 的 reward 已进入正式默认训练入口，并已完成一次统一 `400K + 120K` scratch challenger；
  - 这轮结果已明确暴露：`RL` 新模型“是否更强”和“当前业务落地最近窗口是否顺风”是两件事；
  - 若继续把两者混成一个 `promotion_decision`，会长期阻塞更强 `RL` 模型接班。
- 当前已确认结论：
  1. 正式 `current` 的替换，后续应只由**纯 `RL` 模型门**决定；
  2. `business advisory` 继续保留，但降级为：
     - 只读参考
     - 风险提示
     - 不阻断 `current` 替换
  3. `trader` 风格、`reward / 训练参数`、`model gate` 必须统一收口；
  4. 当前 `120` 交易日窗口是“最近市场阶段窗口”，不是 trader 真实持仓周期，不适合继续作为全部 trader 共用的正式接班主门。
- 当前不该做的事：
  - 不直接在 `RL_TRAINING_GOVERNANCE.md` 里边分析边改正式口径；
  - 不新开第二套正式 `promotion` 脚本；
  - 不先用主观印象拍 `4` 个 trader 的新门禁。
- 推荐推进方式：
  1. 先做 `2024 / 2025 / 2026` 多窗口只读拆解；
  2. 先分清：
     - 纯 `RL` 模型能力是否进步；
     - 业务 advisory 当前主要在提示什么；
  3. 再形成 `4 trader` 的统一 `model_gate_contract` 草案；
  4. 最后才回写正式治理文档与代码。
- 当前已完成落地（`V1`）：
  1. `docs/research/rl_model_gate_contract_plan_2026_05.md` 已完成研究设计收口；
  2. `docs/architecture/RL_TRAINING_GOVERNANCE.md` 与 `docs/architecture/PROJECT_CONTRACTS.md` 已同步正式契约：
     - `promotion_decision.promoted = model_gate_passed`
     - `business_advisory` 只做只读解释，不阻断接班
  3. `zservices/training/rl_training_runtime_promotion.py` 已正式落地 `V1` 拆分：
     - `4 trader` 独立 `model_gate_profile`
     - `model_gate_*`
     - `business_advisory_*`
     - 保留 `release_gate_* / legacy_compare_*` 兼容字段
  4. `recent_profitability_after_fee` 已按“急性塌方 hard floor”收口为：
     - 只挡 recent 明显转负且相对 incumbent 急剧恶化的情况；
     - 不再把统一 recent 窗口重新抬回主裁决中心
  5. Docker 最小验证已通过：
     - `tests/zservices/training/test_rl_training_runtime.py`
- 当前剩余未做（`V2`）：
  1. `10d / 20d / 60d` trader 主窗口指标管线对账；
  2. `offline_eval -> challenger_summary -> promotion_decision / manifest / evidence` 的窗口字段贯通；
  3. 基于主窗口的 trader 真正阈值再校准。
- 当前唯一设计入口：
  - `docs/research/rl_model_gate_contract_plan_2026_05.md`
- 当前状态：
  - `进行中`
     - `ent_coef`
   - 原因：
     - 它最直接影响“探索过多 vs 过早收敛”；
     - 且不会像步进、持仓数量、换手惩罚那样，直接把问题改写成另一条业务主线。

5. **当前最推荐的 reward + 参数实施策略**
   - `opportunistic`
     - reward 主改，`ent_coef` 小降
   - `explorer`
     - reward 主改，`ent_coef` 中等幅度回落
   - `stable`
     - 第一轮只改 reward，不碰 algo
   - `trend`
     - reward 主改，`ent_coef` 轻降
- 开工前提固定为：
  1. 先把 selector / raw ranker mismatch 的最小修题方向收口
  2. 先确认 `L2` 这条更干净路线的 breadth 残差该怎么解释
  3. 在 selector-scope 主矛盾未明显收口前，不得用 reward 去替代 selector / candidate_generation 的职责
- 当前推荐顺序：
  1. `trend` selector / raw ranker mismatch 归因与最小修题已收口，且 `L2` 已进正式 current
  2. 当前先观察 `L2` 正式效果，`L4` 继续只保留为长周期强化反证
  3. 只有在正式观察期确认没有新伤害后，才开 `trend` 第四轮 reward regression
- 重点观察指标：
  - `profitability_after_fee_estimate.net5`
  - 趋势票终点收益保留是否改善
  - 冲高回落后的无效持有是否下降
  - `20d / 60d` 真钱证据是否至少不差于当前主线
- 停止条件：
  - 没有带来更好的趋势保留；
  - 只是延长了假突破后的错误持仓；
  - 风险和回撤升幅明显大于收益增量。

### 4.4 Lane D: `RL observation / 市场事实输入质量`

- 为什么它影响盈利：
  - RL 输入如果事实质量不稳、缺口多、语义不干净，会直接拖累训练与实时决策。
- 当前已确认结论：
  - 当前正式 observation schema 已是：
    - `d1_observation_v10_3_raw_env_sector_facts`
  - 这说明 observation 主线已经接入更多 raw env / sector facts；
  - 后续重点应是“输入质量与覆盖度”，而不是 schema 名字继续膨胀。
- 当前不该做的事：
  - 不再平行发明新的正式 observation 主链；
  - 不把 market breadth / sector resonance / raw facts 直接当正式行为开关；
  - 不把 diagnostics-only 的环境事实直接写成正式交易行为。
- 推荐推进方式：
  1. 继续利用已有 daily facts、market breadth、sector resonance 与 observation 测试做输入质量审计；
  2. 优先找“哪些输入确实改善了 RL 判定”，而不是继续堆字段；
  3. observation 修复必须与训练收益证据绑定，不能只看输入覆盖率。
- 当前状态：
  - `进行中`

### 4.5 Lane E: `Score->Return calibration / PositionSizing posterior / learned urgency` 后验链

- 为什么它影响盈利：
  - 这条链决定“分数到底值多少钱、可信度多大、要不要更快执行、未来是否值得做更聪明的仓位缩放”。
- 当前已确认结论：
  - `score_return_calibration` 目前仍存在样本不足问题；
  - `position_sizing_posterior` 目前仍是 `facts-only`，且 governed 只认 `official_like`；
  - 因此这条链今天还更像“未来能力储备”，不是当前正式盈利修复主抓手。
- 当前不该做的事：
  - 不让 posterior / calibration 静默接管当前正式 `PositionSizing 30/20/15`；
  - 不把 paper / compare 桥接结果误读成正式 governed-ready；
  - 不在样本偏薄时硬接 learned urgency / posterior 到真钱行为。
- 推荐推进方式：
  1. 继续积累 official-like 样本与 calibration 数据厚度；
  2. 先让它们服务 diagnostics、switch/exit 候选解释和 research compare；
  3. 等样本厚起来后，再决定是否值得进入正式仓位或执行链。
- 当前状态：
  - `进行中`

## 5. 推荐推进顺序

- 推荐顺序不是“谁最酷先做谁”，而是按 attribution 清晰度和依赖关系推进：
  1. 先服从 `fix-celue-1` 的当前总顺序：
     - 上游 selector / candidate_generation
     - selector 排序
     - downstream
     - holding / reward
  2. 本文档内部 lane 的推荐顺序为：
     - `Lane A selector`
     - `Lane D observation`
     - `Lane C RL training`
     - `Lane B Team Gate`
     - `Lane E posterior / calibration`

人话：

- 先看“买什么”是不是弱；
- 再看“RL 看到了什么、学得对不对”；
- 最后才看“怎么在 4 个 trader 之间重新分钱、怎么做更聪明的后验缩放”。

## 6. 统一验收纪律

- 本文档所有 lane 的正式推进，都必须遵守：
  - compare-first
  - facts-only 先行
  - 不新开第二套正式主链
  - 有回退方式
- 统一证据优先级：
  1. `README.md`
  2. `PROJECT_CONTRACTS.md`
  3. 现有 runtime 正式 / compare / diagnostics 产物
  4. 本地历史数据的只读分析
- 不允许出现以下做法：
  - 把 candidate lane 直接接正式；
  - 把 diagnostics-only 结果包装成正式收益证据；
  - 同一轮同时改 selector、RL、Team Gate、downstream，导致无法归因。

## 7. 工作项状态总表

说明：

- 状态只允许使用：
  - `未实施`
  - `进行中`
  - `完成`
  - `冻结`

| 工作项 | 状态 | 当前判断 | 备注 / 证据来源 |
|---|---|---|---|
| `LGBM / selector` 正式主线收益归因与修复 | 完成 | 当前正式 `quality reference` 已就绪，四个 trader 的上游送池 / 排序主修题也已在总表完成收口。selector 这条线当前更准确的状态是“正式观察 + 周期性归因”，而不是继续作为近期主线开发 | README / `promotion_evidence_last` / `fix-celue-1 0.6.1` |
| `Team Gate / trader 权重` 长窗 compare 后再决定是否放权 | 冻结 | 影响盈利，但当前证据厚度和收益 / 复杂度比都不足，不应与 downstream 或 RL 主线争优先级 | README / Team Gate tests |
| `RL reward / algo_overrides` 正式主脑修复 | 完成 | 统一默认训练入口、`4 trader` 正式默认 pack 收口、`stable / opportunistic` 的正式默认 reward 修订，以及统一正式重训都已完成。当前主问题已不再是“主脑修复没接好线”，而是个别 trader 是否还要单独做行为对齐 | README / RL tests / `config/training_schedule.json` / `fix-celue-1` `18.4A~18.4C` |
| `opportunistic` 多周期 reward regression（第一轮） | 完成 | 已完成第一张隔离 regression：单日严格对照曾显著正向，但跨 `2024/2025/2026` 多 seed 固定输入后不支持直接正式 promote；第二张 `v2a / v2a.1` 已把方向修正到“平均更赚钱、且更接近机会型 trader 目标风格”。当前已正式收口为：`opportunistic_reward_regression_v2a1` 已并入 `config/training_schedule.json` 的正式默认训练入口，后续只等统一高预算训练产出新模型 | `runtime_data/tmp/opportunistic_reward_regression_v2a1_matrix_20260524.json` / `runtime_data/tmp/opportunistic_reward_regression_v2a1_expand3_matrix_20260524.json` / `config/training_schedule.json` |
| `explorer` 多周期 reward regression（第二轮） | 冻结 | 当前先让 `v5+50` 上游正式口径稳定；继续做这张卡的收益 / 复杂度比不足，因此不再作为近期主线推进 | 本地 oracle 研究 / `fix-celue-1` `18.4A` / `fix-celue-1 0.6.1A` |
| `stable` 多周期 reward regression（第三轮） | 完成 | `stable_reward_regression_v2` 已注册代码 pack、补齐单测与隔离 schedule，并已并入正式默认训练入口。结合最新统一重训结果与只读复盘，当前结论已收口为：暂不新开 reward / 参数卡，只保留风格一致性与真实持有节奏观察，不再作为近期主线实施项推进 | `runtime_data/tmp/stable_reward_regression_v2_draft_20260525.md` / `config/training_schedule.json` / `docs/research/rl_4trader_reward_regression_review_pack_2026_05.md` |
| `trend` 多周期 reward regression（第四轮） | 冻结 | 已有本地数据依据，但当前更高优先级主矛盾不在这条线，且继续推进的收益 / 复杂度比不高，因此不再作为近期主线推进 | 本地 oracle 研究 / `fix-celue-1` `18.4A` `18.4C` / `runtime_data/tmp/trend_selector_propagation_probe_20260520.json` |
| `RL` 模型门 / business advisory 统一治理 | 完成 | `V1 / V2-card-1 / V2-card-2 / V3-card-1` 已完成并落入正式代码；正式 promotion 已按 `model_gate_passed` 执行，`business_advisory` 退回只读解释，`profit_per_drawdown` 补偿判定与 `hard_cap` 诊断化也已完成。按当前代码 replay，`stable / opportunistic` 会通过现行 `RL-only model gate`，`trend / explorer` 也已不再属于 gate 主矛盾 | 后续只保留运行观察；若未来继续改 gate，必须另开新卡 |
| `RL observation / raw env facts` 输入质量修复 | 完成 | 当前正式 observation schema 已明确，且当前 preflight / readiness 产物健康：`d1_observation_preflight_last.json` 为 `success`，`raw_snapshot_coverage_last.json.rl_raw_env_facts_readiness.status=ready`、无 blockers。当前没有证据支持继续把它作为近期主线修题，只保留监控与出问题后的定点排查 | README / observation tests / `runtime_data/d1_observation_preflight_last.json` / `runtime_data/raw_snapshot_coverage_last.json` |
| `Score->Return calibration` 样本增厚与 readiness 复核 | 冻结 | 当前仍 `insufficient_calibration_data`，继续推进更偏证据累积而非主收益修复，不再作为近期主线推进 | `score_return_calibration_last.json` |
| `PositionSizing posterior` 保持 diagnostics-only，不静默接管正式仓位 | 冻结 | 当前 governed 仍只认 `official_like`；posterior 暂不具备高价值正式接线条件，继续保持 diagnostics-only 即可 | `position_sizing_posterior_last.json` |
| `style_fit shadow` formal retrain SSOT 对齐 | 完成 | 当前机器状态、正式契约、训练服务与周训调度护栏测试都已按 4-trader mixed current 收口；formal refresh 不再允许退化成 targeted manifest 单 trader shadow 误训 | 后续只保留运行观测；如未来语义再变，需以新任务重开 |

## 8. 配套测试与落点

- `LGBM / selector`
  - `tests/strategies/test_stock_selector_lgbm_ranker.py`
  - `tests/unit/zservices/trading/test_stock_selector_config_registry.py`
- `Team Gate / trader 权重`
  - `tests/unit/zservices/test_team_gate_long_window_compare_service.py`
  - `tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py`
- `RL 主脑 / reward / training runtime`
  - `tests/test_rl_reward_candidate_guard.py`
  - `tests/zservices/training/test_rl_training_runtime.py`
  - `tests/zservices/training/test_rl_training_runtime_runs.py`
- `RL observation / env facts`
  - `tests/zservices/training/test_rl_training_runtime_env.py`
- `posterior / calibration`
  - `tests/unit/zservices/trading/test_position_sizing_posterior_stale_guard.py`

## 9. 当前不建议做的事

- 不把这 5 条能力线和 `fix-jiaqiang-1` 同轮一起正式改。
- 不新造第二套 selector / RL / Team Gate 正式入口。
- 不把样本偏薄的 posterior / calibration 直接接真钱行为。
- 不把 diagnostics / shadow / candidate 结果包装成正式 adopt 证据。

## 10. 历史下一步建议（历史记录 / 非当前入口）

- 近期真正值得继续做的，仍是：
  - 让 `fix-celue-1` 继续维持总顺序，不要跳过上游 / 排序主线；
  - 让 `fix-jiaqiang-1` 只作为 downstream 第三阶段实施入口；
  - 让本文继续作为“后续阶段 lane 入口 + 状态维护 + 实施前收口”保留下来。
- 若下一轮要从本方案里选一条开工，推荐顺序是：
  1. `selector` 真钱层收益归因；
  2. `observation` 输入质量与收益归因；
  3. `RL reward / algo_overrides` 候选修复。
- 若下一轮明确进入 `Lane C`，推荐顺序固定为：
  1. `opportunistic` 第一轮 reward regression；
  2. `explorer` 第二轮 reward regression；
  3. `stable` 第三轮 reward regression；
  4. `trend` 第四轮 reward regression；
  5. 不并行推进 4 个 trader，保持单轮单主因归因。
- 当前固定禁止误读：
  - 不把上面这条 `Lane C` 顺序误读成“现在立刻先做 opportunistic 多周期 reward”
  - 不把本文任一 lane 误读成高于 `fix-celue-1` 总顺序
