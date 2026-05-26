# 文件路径：docs/research/rl_4trader_reward_regression_review_pack_2026_05.md
# 文件名：rl_4trader_reward_regression_review_pack_2026_05.md
# 文件职责：作为 `fix-celue-1 -> fix-jiaqiang-2` 当前 RL reward / 参数统一推进的 4 trader 评审总入口，统一串起目标窗口、实施卡、正式状态、统一实施顺序与统一重训前提。

# 4 Trader Reward Regression 统一评审包（2026-05）

## 结论小结（北京时间 2026-05-26 13:55）

1. 当前最合理的推进方式，不是继续逐个 trader 边做边评审，而是先把 4 个 trader 的实施卡一次补齐，再统一评审、统一实施、统一重训。
2. 这 4 个 trader 当前不在同一状态：
   - `stable / opportunistic`
     - 最新自定义 reward pack 已接入正式周训默认配方
     - 当前缺的不是再补一条训练入口，而是纳入统一评审包后参加统一正式重训
   - `trend / explorer`
     - 最新 reward 方案已成稿
     - 当前缺的是统一评审后再接入正式周训默认配方
3. 仓库当前已经正式固定的共同口径是：
   - `4 trader` 的跨年目标持有窗口
   - `reward / 训练参数 / model gate / business advisory` 必须共用这套窗口
   - 不允许“文档一套、训练一套、门禁一套”。
4. “已接入正式周训默认配方”不等于“围绕最新目标窗口的 reward / 参数 / gate / 重训结果都已经做完”。它只表示：正式周训当前默认会读取哪套训练配方。
5. 因此，这份评审包的职责不是再跑一次零散实验，而是先把 4 张卡变成一个统一可执行包，随后再统一实施与统一重训。

## 1. 文档关系

- 总入口：
  - `fix-celue-1.md`
- 当前 lane：
  - `fix-jiaqiang-2`
- 契约母文档：
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
- 模型门 / advisory 子文档：
  - `docs/research/rl_model_gate_contract_plan_2026_05.md`

## 2. 为什么要改成 4 trader 统一评审

- 逐个 trader 边做边评审的问题是：
  - 容易让不同 trader 使用不同口径
  - 容易把“默认接线状态”“是否统一重训”“门禁主窗口”看混
  - 最后会形成 reward 一套、训练参数一套、gate 又一套的脑裂

当前更稳的做法是：

1. 先补齐 4 张实施卡
2. 用同一张总览检查它们是否对齐
3. 统一评审后，再统一实施
4. 最后统一正式重训产出新模型

## 2.1 这里说的“接线”到底是什么意思

先把 3 件事分开，不然很容易看混：

1. `4 trader` 一直都有 RL 训练奖励设计
   - 最基础的正式奖励就是：
     - `reward_mode = log_return_net_fee`
   - 所以 `trend / explorer` 并不是“没有 RL reward”
   - 但这只是奖励底座，不等于当前有效奖励的全部语义

2. 这里说的“接线”，只是在回答：
   - 正式周训默认到底读取哪套训练配方
   - 人话：
     - 每周正式训练时，系统默认用哪张菜谱

3. 这里不等于：
   - 已经按最新跨年目标窗口把 reward / 参数 / gate 全部收口完
   - 也不等于已经用这套最新口径重训出新的正式冠军模型

补一条关键读法：

- `stable / opportunistic`
  - 当前不是“只有 `log_return_net_fee`”
  - 而是：
    - `log_return_net_fee` 作为基础底座
    - 再叠加各自 pack 内的 `reward_shaping_config`
- `trend / explorer`
  - 当前正式周训默认仍主要是 baseline 配方
  - 还没有切到这次统一评审要确认的新自定义 shaping pack

当前正式周训默认配方状态是：

| trader | 当前正式周训默认配方 | 当前读法 |
|---|---|---|
| `stable` | `reward_candidate + stable_reward_regression_v2` | 自定义 reward pack 已接入正式周训默认配方，但不等于围绕最新目标窗口的整套设计已经全部完成 |
| `trend` | `baseline` | 仍用正式 baseline 配方，待统一评审后再决定是否切到新自定义 pack |
| `opportunistic` | `reward_candidate + opportunistic_reward_regression_v2a1` | 自定义 reward pack 已接入正式周训默认配方，但不等于围绕最新目标窗口的整套设计已经全部完成 |
| `explorer` | `baseline` | 仍用正式 baseline 配方，待统一评审后再决定是否切到新自定义 pack |

## 3. 当前统一目标窗口

| trader | 统一跨年目标窗口 | 当前 RL-only run 偏差 | 当前读法 |
|---|---|---:|---|
| `stable` | `20d > 10d > 5d`，`60d` 只做利润保留参考 | `1.364d` | 明显过短，后续 reward/参数/gate 应继续服务于中期利润保留 |
| `trend` | `20d ~= 10d > 5d`，`60d` 做趋势续航参考 | `1.070d` | 明显过短，不应被 gate 或训练反写成快兑现 |
| `opportunistic` | `10d > 5d > 20d` | `1.061d` | 方向最接近偏短，但仍短于 `10d` 主机会窗 |
| `explorer` | `20d > 10d > 5d`，`60d` 做修复续航参考 | `1.654d` | 明显过短，不符合“修复确认后给时间” |

统一纪律：

- 这不是“固定持有 N 天规则”；
- 这是后续 `reward / 训练参数 / model gate / business advisory` 的共同设计目标；
- 若训练行为长期背离，优先解释为 reward/参数未对齐，不允许让 gate 反过来迁就当前偏短行为。

## 4. 4 张实施卡入口

| trader | 当前正式周训默认配方状态 | 实施卡 | 说明 |
|---|---|---|---|
| `stable` | 自定义 pack 已接入正式周训默认配方 | `runtime_data/tmp/stable_reward_regression_v2_implementation_card_20260526.md` | 当前缺的是纳入统一评审包和统一正式重训 |
| `trend` | 仍使用正式 baseline 配方 | `runtime_data/tmp/trend_reward_regression_v1_implementation_card_20260525.md` | 当前缺的是统一评审后再决定是否切到新自定义 pack |
| `opportunistic` | 自定义 pack 已接入正式周训默认配方 | `runtime_data/tmp/opportunistic_reward_regression_v2a1_implementation_card_20260526.md` | 旧 baseline_align 卡保留为工程证据，这张卡负责统一评审口径 |
| `explorer` | 仍使用正式 baseline 配方 | `runtime_data/tmp/explorer_reward_regression_v1_1_implementation_card_20260525.md` | 当前缺的是统一评审后再决定是否切到新自定义 pack |

## 5. 统一对齐矩阵

| trader | reward 主改动 | algo 参数改动 | 正式周训默认配方状态 | model gate 主窗口读法 | 残余风险 |
|---|---|---|---|---|---|
| `stable` | 强化 `20d` 利润保留，收紧高点回吐惩罚 | 第一轮不动，只保留 `gamma` 微调候选 | 自定义 pack 已接入正式周训默认配方 | 主看 `20d`，`10d` 次之，`60d` 只做利润保留参考 | RL-only run 仍明显偏短 |
| `trend` | `20d` 主心骨，兼顾 `10d/60d`；增加假突破惩罚 | `ent_coef` 轻降候选，其余先不动 | 仍用正式 baseline 配方，待评审 | 主看 `20d/10d`，`60d` 只做趋势续航参考 | 容易被学成快兑现或过钝 |
| `opportunistic` | 从第一张卡的更激进交易，修回到 `10d` 主机会窗且更少交易 | 当前按已接入正式周训默认配方的参数 | 自定义 pack 已接入正式周训默认配方 | 主看 `10d`，`5d` 次之，`20d` 低权重 | 当前 RL-only run 仍短到 `1~2d` |
| `explorer` | 降低误伤型假修复惩罚，恢复 `20d` 主权重与中期延持对称性 | `ent_coef=0.032`，其余先不动 | 仍用正式 baseline 配方，待评审 | 主看 `20d`，`10d` 次之，`60d` 做修复续航参考 | 完整 runtime 下仍需防“多动但没更会拿” |

## 6. 当前正式状态，哪些已经做完，哪些还没做

### 6.1 已经做完

- `stable`
  - `stable_reward_regression_v2` 已注册进代码
  - 自定义 pack 已接入正式周训默认配方
- `opportunistic`
  - `opportunistic_reward_regression_v2a1` 已注册进代码
  - 自定义 pack 已接入正式周训默认配方
  - wrapper baseline 对齐证据已补齐
- 全局
  - 4 trader 跨年目标窗口已写入：
    - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
    - `docs/research/rl_model_gate_contract_plan_2026_05.md`
    - 4 个 trader 兼容壳注释

### 6.2 还没做完

- `trend / explorer`
  - 还没从正式 baseline 配方切到新自定义 pack
- `4 trader` 整体
  - 还没做统一评审结论
  - 还没按统一评审结果统一实施
  - 还没按统一口径统一正式重训

## 7. 统一评审到底评什么

统一评审不再重复讨论“这个 trader 有没有单次正向结果”，而只评 5 件事：

1. 4 张卡是否都遵守统一目标窗口
2. reward / 参数 / model gate 是否同向
3. 哪些 trader 已接入正式周训默认配方，哪些还待切换
4. 统一实施时，是否会引入第二条训练主线
5. 统一重训后，是否能用同一套 RL-only model gate 口径比较新旧模型

## 8. 统一实施顺序

### 推荐顺序（最省心）

1. 先完成本评审包
2. 统一评审
3. 按评审结果做一次统一切换：
   - `4 trader` 同轮收口到“最新批准的正式周训默认配方”
   - 不再长期保留“有的 trader 已切新 pack，有的 trader 还停留 baseline”的过渡态
4. 统一正式重训 4 trader
5. 用统一 `model_gate` 比较新旧模型，决定是否替换各自 `current`

### 不推荐顺序

- 继续逐个 trader 单独长跑
- 一边补卡一边局部 promote
- 先重训，再回来补统一口径

这些做法都会把状态弄乱。

## 9. 统一重训前置条件

统一正式重训前，至少满足：

1. 4 张实施卡齐全
2. `4 trader` 的“最新批准正式周训默认配方”已形成统一结论
3. `model_gate` 当前主窗口和回撤门口径已固定，不再临时漂移
4. 当前使用的正式 schedule / pack 注册 / 文档口径一致

## 9.1 4 trader 的 gate / 回撤门统一评审附录

统一评审时，reward / 参数不能单独看，必须和 gate / 回撤门一起看。

| trader | model gate 主窗口 | 回撤门读法 | 当前统一读法 |
|---|---|---|---|
| `stable` | `20d` 主窗口，`10d` 次之，`60d` 只做利润保留参考 | 正式主读法是“补偿带内看收益/回撤交换比”，不是单看 `hard_cap`：`soft_tol=0.03`，`hard_cap=0.06` 只保留为极端止损线；当回撤恶化落在补偿带内，要求：`fee后总收益增量>=+0.12`、`20d主窗口增量>=+0.03`、`profit_per_drawdown>=2.0`、`RAR delta>=-0.02`；同时仍受 `recent_cliff_floor` 约束 | reward 要服务于中期利润保留；gate 允许“收益明显更高但回撤小幅放大”的 challenger 进入比较，但不允许近期塌方 |
| `trend` | `20d / 10d` 双核心窗口，`60d` 只做趋势续航参考 | 正式主读法是“补偿带内看收益/回撤交换比”，不是单看 `hard_cap`：`soft_tol=0.03`，`hard_cap=0.07` 只保留为极端止损线；补偿带要求：`fee后总收益增量>=+0.18`、`20d主窗口增量>=+0.06`、`profit_per_drawdown>=2.2`、`RAR delta>=-0.015`；仍受 `recent_cliff_floor` 约束 | reward 不能把 trend 学成短兑现；gate 也不能只因长窗更高就放过主窗口不强的 challenger |
| `opportunistic` | `10d` 主窗口，`5d` 次之，`20d` 低权重参考 | 当前不走回撤补偿放权；仍要求 `10d primary delta >= 0.0`，并满足自身 `score_delta_min`；回撤门只服务于“别突然大亏”，不服务于“长窗更高就翻案” | reward 主要服务于 `10d` 主机会窗；只有当 `10d` 主窗口先转正后，才讨论是否需要进入回撤补偿带 |
| `explorer` | `20d` 主窗口，`10d` 次之，`60d` 做修复续航参考 | 正式主读法是“补偿带内看收益/回撤交换比”，不是单看 `hard_cap`：`soft_tol=0.04`，`hard_cap=0.08` 只保留为极端止损线；补偿带要求：`fee后总收益增量>=+0.18`、`20d主窗口增量>=+0.08`、`profit_per_drawdown>=2.0`、`RAR delta>=-0.03`；仍受 `recent_cliff_floor` 约束 | reward 要服务于“修复确认后给时间”；gate 允许“收益明显更强、回撤略深但仍可接受”的 challenger 参与晋级竞争 |

统一纪律：

- `recent_cliff_floor` 仍是 4 trader 共用的急性塌方底线；
- `opportunistic` 当前不允许靠回撤补偿绕过主窗口失败；
- 其余 3 个 trader 的补偿带，也必须先满足主窗口更强，再谈收益/回撤交换比；
- `hard_cap` 当前只保留为极端止损线，不应再被读成“回撤门的主要科学依据”。

## 10. 与 model gate 的关系

这份评审包只负责：

- 让 4 个 trader 的 reward/参数实施卡一次收齐
- 让它们在统一目标窗口下可比

这份评审包不负责：

- 直接用业务落地噪音决定模型谁晋级
- 直接替代 `docs/research/rl_model_gate_contract_plan_2026_05.md`

统一读法：

- reward / 参数先按这份包收口；
- 新模型是否替换 `current`，仍由统一 `RL-only model gate` 决定；
- `business advisory` 只做只读参考。

## 11. 当前建议

- 当前最合理的下一步已经固定：
  - 先按本评审包完成统一评审
  - 再统一实施
  - 最后统一正式重训 4 trader

- 若后续要进一步提高成功率：
  - 仍优先用本地数据和只读分析补证据
  - 不再回到逐个 trader 边做边评审的节奏
