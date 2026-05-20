# 文件路径：fix-jiaqiang-2.md
# 文件名：fix-jiaqiang-2.md
# 文件职责：定义“影响盈利、但不应混入 downstream 主线”的非 downstream 能力线队列，承接 selector / Team Gate / RL / posterior 等 5 条能力线，作为 `fix-celue-1.md` 的并行子方案入口。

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
  - 不写固定持有天数奖励；
  - 不在这一轮同时改 selector、downstream、正式 observation 主线。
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

#### 4.3.2 第二轮 reward regression：`explorer`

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
  - 不奖励乱试错；
  - 不在这一轮同步改 observation 字段集合或 downstream。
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

- 目标：
  - 验证偏 `20d > 10d > 5d` 的利润保留型表达，是否能减少对稳健续航票的过早止盈。
- 为什么放第三轮：
  - 本地数据已显示 `stable` 的强票核心不是短爆发，而是 `retention_20d / retention_60d` 更好、`mae_20d / retrace_20d` 更低；
  - `stable selector v4` 已于 `2026-05-20` 作为正式 runtime override promote 进 selector current，当前 reward regression 不再和 selector promote 混轮；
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
  - 该 probe 基于跨 `2024/2025/2026` 的 18 个分散窗口，本地历史 compare 已显示：
    - `trend` 最小 challenger 会真实改变候选与 `selected_top12`
    - `20d avg_delta_mean = +0.0062`
    - 但 `strong` 档仍偏弱，且量能画像字段并非每个历史窗口都稳定进入 `used_fields`
- 因此当前对 `trend reward regression` 的固定读法更新为：
  - 这条 lane 还不能进入正式实施；
  - 上游主矛盾已经从“完全没有前置修题”缩小为：
    1. `strong` 档读法未收口
    2. 历史窗口量能画像字段的数据就绪不稳定
  - 其中 `2026-05-20` 第二轮只读归因已经进一步确认：
    - 旧 `strong` 窗口里存在明确的 `stock_behavior` 旧 schema 缺口，`2024-11-29` 之前不能公平验证 `amount_ratio_10v10 / volume_ratio_10v10 / energy_*`；
    - 新 schema 完整窗口从 `2024-12-02` 开始；
    - 新 `strong` / post-schema 窗口里，第一版 gate 对追强有过压风险；
    - post-schema 12 窗口 compare 显示：全局软 gate 比第一版硬 gate 更优；
    - 完整 18 窗口第二轮主 probe 也已支持这一点：`soft gate` 的 `20d avg_delta_mean = +0.0070`、`10d avg_delta_mean = -0.0023`，整体优于第一版硬 gate；
    - 进一步按 schema 分层后，post-schema 新窗口的均值已是：
      - `10d avg_delta_mean = +0.0017`
      - `20d avg_delta_mean = +0.0099`
    - 进一步做 promote preflight 后，post-schema `12` 窗口已达到：
      - `used_fields_ready_windows = 12/12`
      - `post_schema_ready = true`
      - `readiness_note = post-schema soft gate has promote-preflight value`
    - 进一步做 promote scope probe 后，当前已能更精确地区分：
      - `selector_scope_shadow_ready = true`
      - `formal_current_ready = false`
      - 当前 formal current 的主要阻塞，已经收敛为 `post-schema normal bucket` 的 `20d` 均值仍为负
    - 进一步做 `normal` 负拖累窗口只读拆分后，当前不建议再做一刀切 gate 微调：
      - `2025-08-04 / 2026-04-02` 更像前段候选池已经变差；
      - `2025-01-02 / 2026-02-13` 更像前段候选池略好但 selector 传导后变差；
      - 因此下一步优先级应是：
        1. 先按窗口类型区分“前段修题”与“selector 传导 mismatch”
        2. 不把所有 `normal` 负窗口都粗暴归因成同一个 gate 问题
    - 同时，结合 `explorer v5+50` 的已知成功经验，当前也已补充一个反例判断：
      - `trend` 现在不像 `explorer` 那样，主问题可以先读成“第一阶段池子太宽太杂，缩池即可改善”；
      - `post-schema normal` 的均值拆分反而显示：
        - 第一阶段候选质量变化约 `-0.0348`
        - 第二阶段传导变化约 `+0.0285`
      - 因此当前高性价比动作不是先复制 `topk 50` 式收窄，而是优先解释“哪些 normal 窗口里前段方向被带偏了”。
    - 进一步做前段画像归因后，这个“被带偏”的具体方向也已更清楚：
      - 负拖累窗口里，challenger 新前置的票相对被替票，显著更高的是：
        - `amount_ratio_10v10`
        - `volume_ratio_10v10`
        - `energy_confirm_uptrend`
        - `turnover_spike_freq_20d`
      - 但并没有更高的：
        - `return_20d`
        - `relative_strength_20d`
      - 当前读法：
        - 这版 `soft gate` 在部分 `normal` 窗口里，把 `trend` 往“右侧强确认/强爆发”的票推得略过了，
        - 不够像“中期趋势已经站稳、后面还能延续”的票。
      - 补完 `normal` 正窗口完整画像后，当前更高置信的分界不是 `return_20d / relative_strength_20d`，
        而更像：
        - 更高的 `trend_persistence_10d`
        - 更低的 `volatility_20d`
        - 更浅的 `pullback_from_20d_high`
      - 因此下一步不建议继续单纯加大量能确认，也不再优先做 `return_20d / relative_strength_20d` 回补，
        而应优先考虑更窄的“高确认 + 低持续性 + 高波动”约束。
    - 该窄约束已完成只读 replay：
      - 静态命中率层面，能明显多命中 `normal` 负窗口新增票，且几乎不打到 `normal` 正窗口新增票；
      - 但 selector-scope replay 后，
        - `candidate_top20` 的 `normal` 20d 均值虽有回升，
        - `selected_top12` 最终并未净改善，且 `2026-01-05` 正窗口被压坏。
      - 因此当前结论固定为：
        1. 这版 conditional constraint 不进入 adopt；
        2. `trend` 下一轮不再继续拍前段阈值；
        3. 优先转向 `candidate_top20 -> selected_top12` 的 selected 传导归因。
    - 该传导归因现已完成：
      - 前段新增票平均每窗约 `10` 只；
      - 其中平均只有 `0.5` 只 raw rank 能进 selector `top12`，
        最终平均只有 `0.67` 只真正进 `selected_top12`；
      - 没被选中的新增票，`future_20d` 均值反而高于被选中的那批。
      - 方法口径纠偏补充：
        - 旧 probe 在 `style-fit / final_rank` 细项上复用了 `stable` detail helper，
          因此只能用来确认 raw rank 传导失败，不能把其中 `style-fit` 负号直接当正式主因。
      - trader-specific 纠偏 probe 已完成：
        - [tools/tmp_trend_selector_rank_mismatch_probe_20260520.py](/G:/gp/trad/tools/tmp_trend_selector_rank_mismatch_probe_20260520.py)
        - [runtime_data/tmp/trend_selector_rank_mismatch_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_selector_rank_mismatch_probe_20260520.json)
        - 纠偏后：
          - missed-good 样本 `20` 只，`future_20d_mean ≈ +0.3005`
          - 但 `raw_rank_mean ≈ 122.9`
          - `final_rank_mean ≈ 124.5`
          - `raw_rank <= 12` 仍为 `0`
          - 同时 `score_delta_from_style_fit_mean ≈ +0.0169`
      - 纠偏后读法：
        - `trend` 当前高置信主因仍是 raw ranker mismatch；
        - `style-fit` 不再读成“稳定压坏这批票”的主因，
          - 它对这批 missed-good 样本平均反而是小幅加分；
          - 最多只保留为第二层局部残差核查对象。
      - ranker 本体优先级 probe 已完成：
        - [tools/tmp_trend_ranker_feature_priority_probe_20260520.py](/G:/gp/trad/tools/tmp_trend_ranker_feature_priority_probe_20260520.py)
        - [runtime_data/tmp/trend_ranker_feature_priority_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_ranker_feature_priority_probe_20260520.json)
      - 新增读法：
        - 当前模型前排重要性更重的是：
          - `pb / ma_spread_20_60 / atr_20d / total_mv_log / avg_amount_60d`
        - 而 missed-good 样本更高的，却是：
          - `trend_persistence_10d`
          - `amount_ratio_10v10 / volume_ratio_10v10`
          - `energy_confirm_uptrend`
          - `turnover_spike_freq_20d`
        - 同时，当前 `trend` payload `feature_cols` 里并不包含
          - `relative_strength_20d`
          - `volume_ratio_10d`
        - 这与正式文档口径一致，但与 current registry 的 `feature_scope_signature_by_trader` 字面说明不一致；
          后续解释和 compare 必须以 payload 与正式文档为准，不能再按 stale signature 误判。
      - 当前读法：
        - 主因不是 tradable 过滤；
        - 也不是 style-fit 单独把一批“本来能进 top12”的票压坏；
        - 更像 `trend` 当前 raw ranker 本体就不认这批前段更强的新票。
      - 因此后续顺序再收口为：
        1. 先修 selector / raw ranker 风格 mismatch；
        2. 先查训练表达 / sample-weight / label 是否把趋势续航信号学弱了；
        3. `style-fit` 只作为第二层局部核查；
        4. 在此之前，不再继续拍新的前段阈值。
    - 因此当前不建议优先投入旧 schema 大回填；更高性价比的动作，是先解释为什么候选改善没有稳定传导到 selected 端。
    - 同时，当前 `candidate_generation` 没有按正式市场状态分流 gate 的现成机制，因此不建议为了 `trend` 第二轮新增机制。
    - 因此下一步不再继续拍新的前段阈值，应先修 selector / raw ranker 风格 mismatch；在此之前，不应提前切去 reward lane。
- 进入 `trend reward regression` 的前置条件补充为：
  1. `trend challenger` 先完成 `candidate_top20 -> selected_top12` 的 selected 传导归因；
  2. 证明问题不再主要卡在 selector-scope selected 端后，才允许继续前推 reward lane；
  3. `used_fields` 在大多数目标窗口里稳定包含 `trend_persistence_10d + amount_ratio_10v10 / volume_ratio_10v10 / energy_*`；
  4. 在此之前，不得把 `trend` 的问题提前包装成 reward / 持有期主矛盾。
  5. replay / compare 口径固定使用新的 `stable` selector current，避免把旧上游噪音带回 reward 归因。
- 最小验证设计：
  - 验证对象：
    - `stable` 单 trader reward candidate
  - 对照基线：
    - 当前正式 `reward_mode=log_return_net_fee`
  - 重点看：
    - `profitability_mean`
    - `profitability_after_fee_estimate.net5`
    - `20d / 60d` 真钱层是否改善
    - 卖出分布是否减少“刚有小浮盈就走”
    - 弱票持有拖长是否显著增多
  - 通过读法：
    - 允许轻度压缩短期兑现；
    - 但必须换来更好的中期利润保留，且不能明显放大无效持有。
- 本轮先不实施的明确边界：
  - 不改正式 reward baseline；
  - 不改 `stable` selector current；
  - 不改 downstream / Team Gate / final target；
  - 不写统一最短持有天数规则；
  - 不把这轮方案外溢成 `trend / explorer / opportunistic` 的通用模板。
- 重点观察指标：
  - `profitability_after_fee_estimate.net5`
  - 中期收益保留是否改善
  - 动作是否从“拿到小利润就走”变成“对稳健强票更自然续航”
  - `20d / 60d` 真钱证据是否优于统一单步主线
- 停止条件：
  - 收益没有改善；
  - 只是把弱票拖久了；
  - 回撤明显加深且没有对应收益补偿。

#### 4.3.5 第四轮 reward regression：`trend`

- 目标：
  - 验证偏 `20d ~= 10d > 5d` 的趋势保留表达，是否能更好区分“真趋势延续”与“假突破回吐”。
- 为什么放第四轮：
  - 本地 oracle 研究支持 `trend` 也需要分 trader 的多周期 reward；
  - 但 `trend` 当前同时受上游漏送池、排序偏差、假突破过滤不足影响，reward 层单独推进的归因难度最高。
- 候选改动边界：
  - `base_reward` 继续保持 `log_return_net_fee`；
  - 只在 reward candidate 内增加或增强：
    - `multi_horizon_return`，权重偏 `20d ~= 10d > 5d`
    - 高强度 `retrace_penalty`
    - 面向“趋势未破坏、回吐风险未显著上升”放行的 `extension_gate`
  - 不把 `trend` 误做成 `opportunistic` 式快兑现；
  - 不在这一轮同时补 selector 和 downstream 正式规则。
- 上游前置条件补充（2026-05-20）：
  - 当前 `trend` 的前段只读验证已经完成到足以收口主矛盾：
    - `soft gate` 已是唯一保留的 challenger 研究口径；
    - `candidate_top20 -> selected_top12` 传导归因也已完成；
    - 当前更高优先级问题已经收口到 selector / raw ranker 风格 mismatch，而不是继续扩前段阈值。
  - 因此 `trend reward regression` 的开工前提更新为：
    - 先完成 selector-scope 的 mismatch 归因与最小修题收口；
    - 在 selector selected 端主矛盾未收口前，不得用 reward 去替代 selector / candidate_generation 的职责。
- 当前推荐顺序：
  1. 先完成 `trend` selector / raw ranker mismatch 归因与最小修题
  2. 优先做训练表达 / sample-weight / label 的最小 no-write compare，而不是先加字段
     - 具体顺序固定为：
       - `L2 industry_neutral_off_all`
       - `L3 time_decay_half_life_42`
       - `L4 raw_return_plus_no_industry_neutral`
     - `L1 raw_return_all` 只保留为补充反证，不列主顺序
     - 当前 `trend` 默认标签族本来就是 `trend_retention_v2`；
       所以这一步真正要判断的，不是“要不要给 trend 一个趋势标签”，而是：
       - 当前 `trend_retention_v2 + industry_neutral + td84`
       - 是否把板块趋势续航、量能确认和近期有效样本学弱了
  3. 再看 style-fit 是否还保留局部残差，而不是先把它读成统一压制主因
  4. 只有在 selector-scope 主矛盾已明显收口后，再开 `trend` 第四轮 reward regression
- 当前 no-write compare 的统一验收口径：
  - 主看 `stock_selection_quality_summary_by_trader.trend`
    - `20d / 60d topk avg_return / positive_rate / q10_return / max_loss`
    - `mean_cand_minus_eq_ret`
  - 辅看 `label_distribution_by_trader.trend`
    - 防止标签分布被做躁
  - 再看 `market_state_slice_diagnostics_by_trader.trend`
    - 防止改善只集中在单一市场切片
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
| `LGBM / selector` 正式主线收益归因与修复 | 进行中 | 当前有正式 quality reference，可继续沿正式 registry 主线推进 | README / `promotion_evidence_last` |
| `Team Gate / trader 权重` 长窗 compare 后再决定是否放权 | 未实施 | 影响盈利，但不应与 downstream 主线同轮混改 | README / Team Gate tests |
| `RL reward / algo_overrides` 正式主脑修复 | 进行中 | 当前先不动正式 baseline，且仍停留在方案收口与进入条件明确阶段 | README / RL tests / `fix-celue-1` `18.4A~18.4C` |
| `opportunistic` 多周期 reward regression（第一轮） | 未实施 | 已明确为未来第一轮 reward regression 入口，但当前尚未满足正式开工条件 | 本地 oracle 研究 / `runtime_data/tmp/rl_reward_regression_last.json` |
| `explorer` 多周期 reward regression（第二轮） | 未实施 | 当前先让 `fix-celue-1` 已 formal 的 `v5+50` 上游口径单独稳定；待第一轮结论更清楚后，再验证修复后续航表达。该项已同步登记到 `fix-celue-1 0.6.1 / 0.6.1A`，后续状态变化必须双向回写 | 本地 oracle 研究 / `fix-celue-1` `18.4A` / `fix-celue-1 0.6.1A` |
| `stable` 多周期 reward regression（第三轮） | 未实施 | 已有本地数据依据，且 `stable selector v4` 已进一步支持“利润保留型稳健续航票”读法；当前不与 selector promote 同轮混改，待 `stable v4` 正式口径稳定后，作为下一条独立能力线进入 | 本地 oracle 研究 / `fix-celue-1` `18.4A` `18.4C` / `fix-celue-1 0.6` |
| `trend` 多周期 reward regression（第四轮） | 未实施 | 已有本地数据依据，但当前更高优先级主矛盾已收口到 selector / raw ranker mismatch；`soft gate` 仍保留为已验证的前段研究口径，但不再继续拍新阈值，reward lane 继续后置 | 本地 oracle 研究 / `fix-celue-1` `18.4A` `18.4C` / `runtime_data/tmp/trend_selector_propagation_probe_20260520.json` |
| `RL observation / raw env facts` 输入质量修复 | 进行中 | 当前正式 schema 已明确，应先做质量与收益归因 | README / observation tests |
| `Score->Return calibration` 样本增厚与 readiness 复核 | 进行中 | 当前仍 `insufficient_calibration_data`，先累证据 | `score_return_calibration_last.json` |
| `PositionSizing posterior` 保持 diagnostics-only，不静默接管正式仓位 | 进行中 | 当前 governed 仍只认 `official_like` | `position_sizing_posterior_last.json` |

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

## 10. 下一步建议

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
