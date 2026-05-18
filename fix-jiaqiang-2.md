# 文件路径：fix-jiaqiang-2.md
# 文件名：fix-jiaqiang-2.md
# 文件职责：定义“影响盈利、但不应混入 downstream 主线”的非 downstream 能力线队列，承接 selector / Team Gate / RL / posterior 等 5 条能力线，作为 `fix-celue-1.md` 的并行子方案入口。

# fix-jiaqiang-2 非强相关盈利增强方案

## 结论小结（北京时间 2026-05-18 10:30）

- `fix-celue-1` 当前负责总入口与总顺序。
- `fix-jiaqiang-1` 只管 downstream 主线，不再把其它盈利模块混进同一轮正式改动。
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
  - 当前不应该因为 downstream 主线在修，就同时去重做 RL 默认训练主脑。
- 当前不该做的事：
  - 不把 reward candidate 直接替换正式 baseline；
  - 不在 attribution 未清楚时，同时改 reward、algo 和 downstream；
  - 不从旧训练入口恢复第二套 RL 正式主链。
- 推荐推进方式：
  1. 只有当 selector / downstream 主线阶段性稳定后，才值得重开 RL 主脑收益修复；
  2. 优先修“怎么学”，例如 `algo_overrides` 白名单内的学习参数，而不是偷换业务语义；
  3. 正式切换前，必须回到 `offline_eval + promotion_evidence + training runtime` 统一证据链。
- 当前状态：
  - `未实施`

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
| `RL reward / algo_overrides` 正式主脑修复 | 未实施 | 当前不宜与 downstream 主线并行正式推进 | README / RL tests |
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
  - 让 `fix-jiaqiang-1` 先按单变量方式推进 downstream 主线；
  - 同时把本方案作为“下一阶段盈利增强”的分 lane 入口保留下来。
- 若下一轮要从本方案里选一条开工，推荐顺序是：
  1. `selector` 真钱层收益归因；
  2. `observation` 输入质量与收益归因；
  3. `RL reward / algo_overrides` 候选修复。
