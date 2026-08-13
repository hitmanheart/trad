# 文件路径：docs/research/rl_4trader_reward_regression_review_pack_2026_05.md
# 文件名：rl_4trader_reward_regression_review_pack_2026_05.md
# 文件职责：作为 `docs/archive/fix-celue-1-archive.md -> docs/archive/fix-jiaqiang-2-archive.md` 保留的 RL reward / 参数统一评审总包，串起目标窗口、实施卡、正式状态与统一重训记录。

# 4 Trader Reward Regression 统一评审包（2026-05）

## 结论小结（北京时间 2026-05-26 23:02）

1. 本文是 2026-05 旧 future-shaping reward pack 的历史研究评审包，仅供只读追溯；下文所有“当前”“正式默认”“已接线”均是当时状态，相关 pack 和 `reward_shaping_config` 已退役且不可执行。当前实施入口以 `README.md`、`docs/architecture/RL_MAINLINE_GUIDE.md`、`docs/architecture/RL_TRAINING_GOVERNANCE.md`、`docs/architecture/MODEL_VERSION_REGISTRY.md` 与实际代码为准。
   本文不是新的正式训练入口、参数变更入口或 gate 变更入口。
2. 当前最合理的推进方式，不是继续逐个 trader 边做边评审，而是先把 4 个 trader 的实施卡一次补齐，再统一评审、统一实施、统一重训。
3. 这 4 个 trader 当前都已接入正式默认训练入口，但收口状态不完全一样：
   - `stable / opportunistic`
     - 更偏“已接线、已统一重训、当前先冻结参数线”
   - `trend / explorer`
     - 代码已接线，但实施卡早期文字仍带有“待升格候选”历史口径，需要按代码现状收口
4. 仓库当前已经正式固定的共同口径是：
   - `4 trader` 的跨年目标持有窗口
   - `reward / 训练参数 / model gate / business advisory` 必须共用这套窗口
   - 不允许“文档一套、训练一套、门禁一套”。
5. “已接入正式周训默认配方”不等于“围绕最新目标窗口的 reward / 参数 / gate / 重训结果都已经做完”。它只表示：正式周训当前默认会读取哪套训练配方。
6. 统一评审、统一实施、统一正式重训现已全部完成；当前这份评审包的职责，已从“准备开跑”转为“记录统一重训结果，并给出下一步只读复盘入口”。
7. `2026-05-27` 的最新只读结论是：
   - `stable` 先冻结，不开新参数卡；
   - `trend / explorer` 当前也先不继续堆 reward 变体；
   - 下一步优先收清参数实际生效口径，再统一进入 `1000K+400K` 正式训练。
8. `2026-05-30` 基于 `current baseline reset` 的只读复核新增一条当前事实：
   - `stable / opportunistic` 这两条线，若拿 `runtime_data/tmp/rl_training_batch_last.json` 里的同一份 `challenger / old incumbent` 摘要，按当前代码的 `rl_model_gate_v2` 重放，都会通过现行 `RL-only model gate`；
   - 且这两条线当前 registry 已经指向最新 `2026-05-30` run；
   - 因此当前主问题已经不是“它们为什么没晋级”，而是“是否还值得继续做风格对齐型 reward / 参数微调”。

## 1. 文档关系

- 总入口：
  - `docs/archive/fix-celue-1-archive.md`
- 当前 lane：
  - `docs/archive/fix-jiaqiang-2-archive.md`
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
  - 当前正式周训默认已切到本次统一评审批准的新自定义 shaping pack

当前正式周训默认配方状态是：

| trader | 当前正式周训默认配方 | 当前读法 |
|---|---|---|
| `stable` | `reward_candidate + stable_reward_regression_v2` | 自定义 reward pack 已接入正式周训默认配方，但不等于围绕最新目标窗口的整套设计已经全部完成 |
| `trend` | `reward_candidate + trend_reward_regression_v1` | 已并入正式周训默认配方，下一步进入 4 trader 统一正式重训 |
| `opportunistic` | `reward_candidate + opportunistic_reward_regression_v2a1` | 自定义 reward pack 已接入正式周训默认配方，但不等于围绕最新目标窗口的整套设计已经全部完成 |
| `explorer` | `reward_candidate + explorer_reward_regression_v1_1` | 已并入正式周训默认配方，下一步进入 4 trader 统一正式重训 |

## 3. 当前统一目标窗口

> 注：本节最早写于 `2026-05-26`，当时还是“短窗优先”的中间判断。  
> 当前正式口径已收口到 [RL_TRAINING_GOVERNANCE.md](G:/gp/trad/docs/architecture/RL_TRAINING_GOVERNANCE.md) 与 [PROJECT_CONTRACTS.md](G:/gp/trad/docs/architecture/PROJECT_CONTRACTS.md)：  
> `stable = 20d > 10d > 5d`、`trend = 20d ~= 10d > 5d`、`opportunistic = 10d > 5d > 20d`、`explorer = 20d > 10d > 5d`。  
> 下表保留为历史研究记录，不再作为当前实施口径。

| trader | 统一跨年目标窗口 | 当前 RL-only run 偏差 | 当前读法 |
|---|---|---:|---|
| `stable` | `20d > 10d > 5d`，`60d` 只做利润保留参考 | `4.395d` | 与当前正式主窗仍明显偏短 |
| `trend` | `20d ~= 10d > 5d`，`60d` 做趋势续航参考 | `5.015d` | 与当前正式主窗仍偏短 |
| `opportunistic` | `10d > 5d > 20d` | `6.765d` | 仍偏短于 `10d` 主机会窗，但已明显长于 `5d` |
| `explorer` | `20d > 10d > 5d`，`60d` 做修复续航参考 | `4.314d` | 仍需看是否继续向 `20d` 修复窗靠拢 |

统一纪律：

- 这不是“固定持有 N 天规则”；
- 这是后续 `reward / 训练参数 / model gate / business advisory` 的共同设计目标；
- 若训练行为长期背离，优先解释为 reward/参数未对齐，不允许让 gate 反过来迁就当前偏短行为。

## 4. 4 张实施卡入口

| trader | 当前正式周训默认配方状态 | 实施卡 | 说明 |
|---|---|---|---|
| `stable` | 自定义 pack 已接入正式周训默认配方 | `runtime_data/tmp/stable_reward_regression_v2_implementation_card_20260526.md` | 当前缺的是纳入统一评审包和统一正式重训 |
| `trend` | 自定义 pack 已接入正式周训默认配方 | `runtime_data/tmp/trend_reward_regression_v1_implementation_card_20260525.md` | 当前缺的是统一正式重训与新模型晋级 |
| `opportunistic` | 自定义 pack 已接入正式周训默认配方 | `runtime_data/tmp/opportunistic_reward_regression_v2a1_implementation_card_20260526.md` | 旧 baseline_align 卡保留为工程证据，这张卡负责统一评审口径 |
| `explorer` | 自定义 pack 已接入正式周训默认配方 | `runtime_data/tmp/explorer_reward_regression_v1_1_implementation_card_20260525.md` | 当前缺的是统一正式重训与新模型晋级 |

### 4.1 已退役为历史证据，不作为当前实施入口

| 历史文件 | 当前吸收入口 |
|---|---|
| `runtime_data/tmp/stable_reward_regression_v1_draft_20260524.md` | `runtime_data/tmp/stable_reward_regression_v2_implementation_card_20260526.md` |
| `runtime_data/tmp/stable_reward_regression_v2_draft_20260525.md` | `runtime_data/tmp/stable_reward_regression_v2_implementation_card_20260526.md` |
| `runtime_data/tmp/trend_reward_regression_v1_draft_20260525.md` | `runtime_data/tmp/trend_reward_regression_v1_implementation_card_20260525.md` |
| `runtime_data/tmp/explorer_reward_regression_v1_1_draft_20260525.md` | `runtime_data/tmp/explorer_reward_regression_v1_1_implementation_card_20260525.md` |
| `runtime_data/tmp/opportunistic_reward_regression_v2a1_baseline_align_card_20260524.md` | `runtime_data/tmp/opportunistic_reward_regression_v2a1_implementation_card_20260526.md` |

## 5. 统一对齐矩阵

| trader | reward 主改动 | algo 参数改动 | 正式周训默认配方状态 | model gate 主窗口读法 | 残余风险 |
|---|---|---|---|---|---|
| `stable` | 强化 `5d` 主窗利润保留，`10d/20d` 只做续航参考；当前代码已补 `60d` 低权重 retention reference，并放松 continuation bonus / decay penalty 的剪刀差 | 第一轮仍不动 `gamma`；`2026-05-28` 起只把 turnover penalty 小幅上调到 `0.0006`，不再同时大动多项训练参数 | 自定义 pack 已接入正式周训默认配方，且已按这轮只读根因完成最小实装 | 主看 `5d`，`10d` 次之，`20d` 再次，`60d` 只做利润保留参考 | 仍需靠下一轮正式重训验证：是否从“高 rebalance、短拿”回到更像中期利润保留 |
| `trend` | `5d / 10d` 主心骨，`20d/60d` 只做趋势续航参考；增加假突破惩罚 | `ent_coef` 轻降候选，其余先不动 | 自定义 pack 已接入正式周训默认配方 | 主看 `5d/10d`，`20d` 次之，`60d` 只做趋势续航参考 | 容易被学成快兑现或过钝 |
| `opportunistic` | 从第一张卡的更激进交易，修回到 `10d` 主机会窗且更少交易；当前代码已降低 `5d` 权重、抬升 `10d` 权重，并放松“稍有回吐就过早兑现”的惩罚组合 | `2026-05-28` 起把 `ent_coef` 下调到 `0.011`，并把 turnover penalty 小幅抬到 `0.00022`，只做最小收口 | 自定义 pack 已接入正式周训默认配方，且已按这轮只读根因完成最小实装 | 主看 `10d`，`5d` 次之，`20d` 低权重 | 仍需靠下一轮正式重训验证：是否从 `1~2d` 偏短节奏回到更像 `10d` 主机会窗 |
| `explorer` | 降低误伤型假修复惩罚，恢复 `20d` 主权重与中期延持对称性 | `ent_coef=0.032`，其余先不动 | 自定义 pack 已接入正式周训默认配方 | 主看 `20d`，`10d` 次之，`60d` 做修复续航参考 | 完整 runtime 下仍需防“多动但没更会拿” |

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

- `4 trader` 整体
  - 已完成统一评审结论
  - 已完成统一实施与统一默认配方切换
  - 已完成统一正式重训，但 `4 trader` 均未晋级
  - 当前未完成的是训练后根因拆分，而不是“再补一轮统一接线/统一重训”
  - `trend / explorer` 的实施卡文字仍有早期“待升格候选”残留，需按代码现状理解
- `stable / opportunistic`
  - 截至 `2026-05-30`，这两条线不再属于“还没过现行 RL-only model gate”的状态；
  - 当前剩下的只是风格贴合度问题：
    - `stable`：目标窗口代理已回到更像 `20d > 10d > 5d`，但真实持有均值仍约 `4.45d`
    - `opportunistic`：真实赚钱路径已更强，但 `10d / 5d / 20d` 代理窗口仍弱于旧冠军
  - 因此后续若继续动它们，目标应明确写成“风格对齐微调”，而不是“补晋级修复卡”。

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
3. 当前已完成统一切换：
   - `4 trader` 已同轮收口到“最新批准的正式周训默认配方”
   - 已消除“有的 trader 已切新 pack，有的 trader 还停留 baseline”的过渡态
4. 下一步统一正式重训 4 trader
5. 用统一 `model_gate` 比较新旧模型，决定是否替换各自 `current`

硬约束补充：

- `trend / explorer` 的 `optimization_pack_id` 已与 `stable / opportunistic` 对齐到正式默认训练入口；
- 统一正式重训前，不再允许把任何一个 trader 单独切回 baseline，避免重新制造过渡态。

当前状态补充：

- 上述 `1~5` 已全部执行完成；
- 当前不再处于“准备统一重训”的阶段，而是进入“统一重训结果解释与下一步设计”的阶段。

### 不推荐顺序

- 继续逐个 trader 单独长跑
- 一边补卡一边局部 promote
- 先重训，再回来补统一口径

这些做法都会把状态弄乱。

## 9. 统一重训前置条件与执行结果

统一正式重训前，以下条件均已满足并已执行：

1. 4 张实施卡齐全
2. `4 trader` 的“最新批准正式周训默认配方”已形成统一结论
3. `model_gate` 当前主窗口和回撤门口径已固定，不再临时漂移
4. 当前使用的正式 schedule / pack 注册 / 文档口径一致
5. `score_delta_min` 已基于当前可得高预算 `RL-only` batch 完成重标定；截至 `2026-05-26`，实际可得为 `3` 个完整高预算 batch（`12` 个 manifest），并已在 `docs/research/rl_model_gate_contract_plan_2026_05.md` 的 `8.5E` 留痕
6. `trend / explorer` 的 research-only regression 证据已完成，并已在统一评审中记录本轮允许直接切换的理由
7. `trend / explorer` 的默认配方切换已与统一正式重训同轮完成

### 9.1 统一正式重训结果（2026-05-26）

本轮统一正式重训批次：

1. 高预算外壳：
   - `74fb621ba555`
2. 内层 regression：
   - `afec15090a68`
3. formal batch：
   - `70a5999e05dd`
4. 训练预算：
   - `1000K + 250K`
   - `4 trader` 并行
   - `disable_incumbent_continue=true`
   - `disable_shadow_reset=true`

统一结果：

1. `stable`
   - 未晋级
   - 原因：`max_drawdown_compensation_requirements_not_met`
2. `trend`
   - 未晋级
   - 原因：`max_drawdown_degraded_too_much`
3. `opportunistic`
   - 未晋级
   - 原因：`primary_window_profitability_after_fee_delta_negative`
4. `explorer`
   - 未晋级
   - 原因：`max_drawdown_compensation_requirements_not_met`

当前统一读法：

- 这轮结果已经足够说明，当前问题不再是“reward pack 有没有接入正式训练入口”；
- 真正需要继续拆的，是：
  - `stable` 是否模型本体仍弱；
  - `opportunistic` 的主窗口为什么仍不达标；
  - `trend / explorer` 为什么在 gate 已可放行后，训练目标层仍会学出“更赚但更抖”的 challenger。

### 9.1A 当前冻结建议（2026-05-27）

基于 `runtime_data/tmp/rl_training_batch/70a5999e05dd.json` 的只读拆解，当前先给出统一冻结建议：

1. `stable`
   - 暂不补 `gamma` 微调卡
   - 先按当前正式默认配方冻结
2. `opportunistic`
   - 维持 `v2a.1`
   - 不因为先前 `42K` 小回归负向就继续乱改
3. `trend`
   - 当前不再补新的 reward 变体
   - 先等统一大训练与回撤门复核
4. `explorer`
   - 当前不再补新的 reward 变体
   - 先等统一大训练与回撤门复核

补一条实现层风险：

- `2026-05-27` 已核实并收口：
  - 正式 training runtime 的真实生效顺序是 `reward pack -> algo_overrides_effective`；
  - `trend / explorer` 在统一正式重训 manifest 中实际生效的 `ent_coef` 分别是：
    - `trend = 0.0105`
    - `explorer = 0.032`
  - 正式 `config/training_schedule.json` 里原先重复手写的 `ent_coef` 已删除，避免口径脑裂。

## 9.2 4 trader 的 gate / 回撤门统一评审附录

统一评审时，reward / 参数不能单独看，必须和 gate / 回撤门一起看。

先说明一条很关键的实施真相：

- 当前代码已进一步前进，不再停留在旧的 `support_window_profitability_delta + RAR delta` 判法：
  - `profit_per_drawdown` 已进入正式 `model_gate` 的回撤补偿判定；
  - `RAR` 已退为辅助 floor；
  - `hard_cap` 已降为诊断留痕，不再一票否决。
- 同时，`recent_cliff_floor` 当前仍主要体现在 `business_advisory` 的 recent severe/headwind 阈值里，尚未重新接回 `model_gate` 的硬失败链。

因此，本表统一读法是：

- “当前代码已落地口径”优先；
- reward / 参数是否还要继续修，必须在“现代码 replay 已能过门”这一事实基础上再判断。

| trader | model gate 主窗口 | 回撤门读法 | 当前统一读法 |
|---|---|---|---|
| `stable` | `5d` 主窗口，`10d` 次之，`20d` 只做续航参考 | 当前代码已落地：`soft_tol=0.03`、`hard_cap=0.06`；进入补偿判定后，主看 `profit_per_drawdown`，再叠加 `5d` 主窗口增量与 `RAR floor` | reward 要服务于中期利润保留；`recent_cliff_floor` 目前仍主要停留在 advisory 阈值，不应误读成已入 model_gate 硬失败 |
| `trend` | `5d / 10d` 双核心窗口，`20d` 只做趋势续航参考 | 当前代码已落地：`soft_tol=0.03`、`hard_cap=0.08`；进入补偿判定后，主看 `profit_per_drawdown`，再叠加 `5d` 主窗口增量与 `RAR floor` | reward 不能把 trend 学成短兑现；在现代码 replay 下，最新 `trend` 样本已可通过，不再是当前主矛盾 |
| `opportunistic` | `10d` 主窗口，`5d` 次之，`20d` 低权重参考 | 当前不走回撤补偿放权；仍要求 `10d primary delta >= 0.0`，并满足自身 `score_delta_min`；回撤门只服务于“别突然大亏”，不服务于“长窗更高就翻案” | reward 主要服务于 `10d` 主机会窗；只有当 `10d` 主窗口先转正后，才讨论是否需要进入回撤补偿带 |
| `explorer` | `20d` 主窗口，`10d` 次之，`60d` 做修复续航参考 | 当前代码已落地：`soft_tol=0.04`、`hard_cap=0.08`；进入补偿判定后，主看 `profit_per_drawdown`，再叠加 `20d` 主窗口增量与 `RAR floor` | reward 要服务于“修复确认后给时间”；在现代码 replay 下，最新 `explorer` 样本已可通过，不再是当前主矛盾 |

补充只读根因收口（2026-05-27）：

- `trend`
  - 旧门下更像“部分合理保守 + 部分门偏紧”
  - 但按现代码 replay，最新样本已经可过门
- `explorer`
  - 旧门下更像“过紧误杀”
  - 但按现代码 replay，最新样本也已经可过门
- 统一新读法：
  - `trend / explorer` 当前已不再是继续修 `model_gate` 的主矛盾；
  - 当前更高性价比的顺序已经切到：
    1. 回到 reward / 训练目标；
    2. 处理 `reward / gate` 错位；
    3. 明确“最大回撤是否进入训练一阶目标”。

统一纪律：

- `recent_cliff_floor` 的设计目标仍保留，但当前代码尚未把它重新接回 `model_gate` 的硬失败链；
- 当前 recent severe/headwind 阈值，仍主要体现在 `business_advisory`；
- `opportunistic` 当前不允许靠回撤补偿绕过主窗口失败；
- 其余 3 个 trader 的补偿带，当前代码已统一改为“`profit_per_drawdown + primary delta + RAR floor`”判定；
- `hard_cap` 当前只保留为极端止损线，不应再被读成“回撤门的主要科学依据”。

## 9.3 当前训练侧结论

这一节只回答一件事：

- 当前训练侧，`max_drawdown` 到底是不是一阶目标。

基于：

- `zservices/training/rl_training_runtime_metadata.py`
- `zservices/training/rl_training_runtime.py`
- 当前正式默认 pack：`stable_reward_regression_v2 / trend_reward_regression_v1 / opportunistic_reward_regression_v2a1 / explorer_reward_regression_v1_1`

当前只读结论：

1. 不是。
   - 当前训练 reward 的主体仍是：
     - `log_return_net_fee`
     - `multi_horizon_return_weights`
   - `max_drawdown` 没有以独立一阶项直接进入 reward 主函数。
2. 当前对回撤的处理仍是间接约束，而不是主目标。
   - 现有 pack 主要通过：
     - `retrace_penalty_coef`
     - `early_peak_decay_guard`
     - `false_breakout_penalty / false_repair_penalty`
     - `risk_pressure_reward_scale`
     来侧面约束回吐、假突破、修复失败与风险释放。
3. 这解释了为什么上一轮统一正式重训会出现同一模式：
   - 长周期更赚；
   - 回撤更深；
   - 然后再被 gate 拦。

当前统一读法：

- `model_gate` 这一层已经基本修到合理；
- 下一层真正该处理的，是训练目标与晋级目标没有完全对齐；
- 后续若继续做 reward / 参数设计，`max_drawdown` 应作为正式议题进入，而不是继续只停留在旁路惩罚项。

## 9.4 下一步正式设计收口

基于当前代码、重训结果与 replay 事实，下一步不再建议继续把时间花在“再修一轮 gate”上，而是固定转入训练目标层。

当前推荐结论：

1. `trend / explorer`
   - 现代码 replay 已能过门；
   - 因此它们当前不再是 `model_gate` 主矛盾。
2. `opportunistic`
   - 仍是主窗口本身退化；
   - 重点不是回撤补偿，而是为什么训练后 `10d` 主机会窗没有学强。
3. `stable`
   - 当前更像训练目标与中期利润保留仍未完全对齐；
   - 重点不是继续放松 gate，而是解释“为什么 reward 已偏向 `20d`，实际新模型仍没有稳定体现出来”。
4. 全局
   - 下一轮只读设计要先回答：
     - `max_drawdown` 是否进入训练一阶目标；
     - 如果进入，是四个 trader 全进，还是只对 `stable / trend / explorer` 强化；
     - 应该做成独立 step reward，还是只做“收益/回撤效率”的训练导向。

统一纪律：

- 不要把业务落地噪音重新混回 `RL-only model gate`；
- 不要把 replay 已通过的旧失败原因继续当成当前主线；
- 不要直接再开新训练，先把训练目标设计收口。

## 9.5 最大回撤的简化正式设计

这一节只回答一件事：

- 在当前 RL 主线里，`max_drawdown` 应该怎么设计，既不把收益压死，也不放任风险失控。

当前基于本地真实数据的只读结论：

1. 不应继续使用“`max_drawdown` 一超过固定阈值就失败”的僵硬硬门。
   - `trend`
     - `profitability_after_fee delta ≈ +0.3436`
     - `max_drawdown delta ≈ -0.0771`
     - 收益/回撤交换比约 `4.46`
   - `explorer`
     - `profitability_after_fee delta ≈ +0.5380`
     - `max_drawdown delta ≈ -0.0531`
     - 收益/回撤交换比约 `10.12`
   - 这两类 challenger 都属于“收益明显更强，回撤也更深，但不是不值”的类型。
2. `opportunistic` 的当前失败，也不应被误读成“回撤太大”。
   - `profitability_after_fee delta ≈ +0.4065`
   - `max_drawdown delta ≈ -0.0313`
   - 收益/回撤交换比约 `13.00`
   - 但它仍不过，主因是 `10d` 主窗口没有学强。
3. `stable` 则不同。
   - `profitability_after_fee delta ≈ +0.1095`
   - `max_drawdown delta ≈ -0.0456`
   - 收益/回撤交换比约 `2.40`
   - 但 `20d` 主窗口转负，`RAR` 也明显走弱
   - 它更像训练目标与 trader 风格没有对齐，而不是简单“赚得更多，所以该放行”。

因此，当前推荐的简化正式设计固定为三层：

1. 第一层：主窗口先过
   - 先看 trader 自己的主窗口是否变强；
   - `stable / trend` 默认先看 `5d`
   - `opportunistic` 默认先看 `10d`
   - `explorer` 默认先看 `20d`
   - 人话：
     - 先确认是不是更会赚“这个 trader 本来该赚的钱”。

2. 第二层：收益优先 + 值不值
   - 只要主窗口先过，再看：
     - `profitability_after_fee delta`
     - `profit_per_drawdown`
   - `profit_per_drawdown` 继续作为回撤补偿主判据；
   - 不再回到单一 `hard_cap` 主导。

3. 第三层：灾难底线
   - 只拦真正不能接受的 challenger：
     - 主窗口没变强；
     - 同时回撤材料性恶化；
     - 或 `RAR` / 基本稳定性出现明显塌方。
   - 这层只做 safety floor，不负责选最优模型。

统一纪律：

- `max_drawdown` 不再单独决定晋级；
- 正式晋级口径固定为“收益优先，回撤回答值不值”；
- `hard_cap` 继续只保留诊断留痕与极端观察语义；
- 当前不把恢复时间、`time_under_water` 之类指标强塞进正式主门，因为仓库里还没有稳定、统一、正式可复用的恢复类统计口径。

## 9.6 各 trader 是否还需要继续调 RL reward / 参数

为了避免把所有 trader 都重新开成调参项目，这里固定分成两类。

### 9.6A 当前明确需要回到 RL reward / 参数层的

1. `stable`
   - 需要。
   - 原因：
     - `20d` 主窗口没有学强；
     - 总收益虽增，但更像“长窗抬高、主窗口走弱、回撤更深”的错位。
   - 当前读法：
     - 重点不是继续放松 gate；
     - 而是让 reward / 参数更稳定服务于“中期利润保留”。

2. `opportunistic`
   - 需要。
   - 原因：
     - 当前正式不过的主因是 `10d` 主机会窗退化；
     - 这属于训练目标没有把 trader 主风格学对。
   - 当前读法：
     - 回撤不是主矛盾；
     - 重点是 reward / 参数是否把机会窗压得过短、或把收益放大到错误窗口。

### 9.6B 当前不建议先继续加大 RL 调参动作的

1. `trend`
   - 暂不建议先继续大调。
   - 原因：
     - 当前 replay 已说明 gate 不是主矛盾；
     - 且本轮 challenger 的收益/回撤交换比并不差。
   - 当前更合理的顺序：
     - 先按新的最大回撤简化设计把晋级判法收口；
     - 再决定是否需要补一张最小 reward / 参数卡。

2. `explorer`
   - 暂不建议先继续大调。
   - 原因：
     - 当前 replay 已可过门；
     - 且收益/回撤交换比很高，像是“学到了值钱东西，但旧门没认干净”。
   - 当前更合理的顺序：
     - 先完成最大回撤口径收口；
     - 再观察是否还有必要继续深挖 reward。

当前统一推荐顺序：

1. 先把最大回撤正式职责收口成“主窗口 + 收益优先 + 值不值 + 灾难底线”
2. 再回到 `stable / opportunistic` 做最小 reward / 参数修订卡
3. `trend / explorer` 暂不抢先开新调参卡，除非新口径下仍解释不了失败

## 9.7 `opportunistic` 下一张最小修订卡建议

这一节只回答：

- `opportunistic` 既然当前明确是 `10d` 主窗口没学强，下一张最小修订卡到底该怎么改。

当前基于本地真实数据的只读结论：

1. `2026-05-25` 统一正式重训里，`opportunistic` 的问题不是回撤，也不是总收益。
   - `profitability_after_fee delta ≈ +0.4065`
   - `max_drawdown delta ≈ -0.0313`
   - `RAR delta ≈ +0.2335`
   - 当前正式不过的直接原因是：
     - `primary_window_profitability_after_fee_delta_negative`
     - 即 `10d` 主机会窗退化。
2. `v2a.1` 的跨年 reward regression 不是全坏，而是分市场窗。
   - `2024-10-23`
     - `mean_delta_net5 ≈ +0.0383`
   - `2025-04-07`
     - `mean_delta_net5 ≈ +0.0102`
   - `2026-05-07`
     - `mean_delta_net5 ≈ -0.0271`
   - 当前读法：
     - `v2a.1` 不是方向完全错；
     - 但在 `2026` 这种低波上行窗里，更像把收益拖到了不该由 `opportunistic` 主导的更后段。

因此，下一张最小修订卡不建议大改，只做一件事：

- 把 `reward` 轻微往 `10d / 5d` 拉回，减少“靠更后段长窗抬高总收益”的倾向。

推荐参数收口为：

1. `multi_horizon_return_weights`
   - `h5: 0.40 -> 0.25`
   - `h10: 0.50 -> 0.60`
   - `h20: 0.10 -> 0.15`
2. `retrace_penalty_coef`
   - `0.44 -> 0.34`
   - 人话：
     - 不再因为轻微回吐就把短机会腿压成过早兑现。
3. `extension_gate`
   - `min_unrealized_pnl_ratio: 0.08 -> 0.06`
   - `min_take_profit_progress_ratio: 0.60 -> 0.48`
   - `max_retrace_from_peak_ratio: 0.22 -> 0.30`
   - `bonus: 0.006 -> 0.012`
   - 人话：
     - 明确鼓励“快拉开后还能健康延持几天”，而不是一冒头就急着走。
4. `early_peak_decay_guard`
   - `min_drawdown_from_peak_ratio: 0.025 -> 0.05`
   - `penalty: 0.030 -> 0.020`
   - 人话：
     - 只在更明确的冲高回落时扣分，不再把正常波动也算成失败。
5. `algo_overrides.ent_coef`
   - `0.013 -> 0.011`
   - 人话：
     - 少一点无谓扰动，减少“天天重平衡”的短噪音。

当前不建议改的：

- 不改 `buy_step_ratio`
- 不改 `preferred_holding_count`
- 不新加第二类 reward 项

补充当前代码事实（北京时间 2026-05-28）：

- 上面这轮最小实装里，`turnover_penalty_coef` 已同步小幅上调到 `0.00022`；
- 因此本节旧版“`turnover_penalty_coef` 不改”的建议，现已退役，不再代表当前实现。

原因：

- 当前问题已经足够明确，不需要一次同时动太多参数；
- 先用一张小卡回答：
  - `10d` 主窗口能不能拉回；
  - 且不把 `2024 / 2025` 已经有的正向收益一起打坏。

推荐验证顺序：

1. 先做 research-only regression
2. 固定用现有跨年窗口：
   - `2024-10-23`
   - `2025-04-07`
   - `2026-05-07`
3. 重点看：
   - `delta_net5`
   - `delta_net0`
   - `delta_profitability_mean`
   - `delta_executed_total`
4. 通过标准先简化成一句话：
   - `2026` 的 `10d/5d` 相关收益不能再明显为负，同时不把 `2024 / 2025` 已有正向优势打掉。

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
  - 不立刻再开新训练
  - `RL formal training early-stop` 退役已实施完成，训练过程污染已从正式主链移除
  - 当前转入按 trader 做训练后只读根因拆分
  - 最后再决定是修 `reward / 参数`，还是修 `model gate` 的回撤判据

- `2026-05-30` 的最新收口建议：
  - `stable`
    - 暂不新开 reward / 参数卡
    - 原因：当前真实费后收益、`rolling_20d p50`、以及 `20d` 目标窗口代理都已较旧冠军更强；`mean` 现已退役，不再作为正式主收益门；主要残留只是“真实持有仍偏短”
  - `opportunistic`
    - 暂不把“10d 主窗没学强”再表述成晋级阻塞
    - 当前更准确的读法是：真实交易赚钱能力已提升并能过现行 `RL-only model gate`，但风格代理窗口仍未同步变强；是否继续调 reward，取决于后续是否把“更像 `10d` 机会腿”视为高优先级目标
  - 因此当前下一步应优先转向：
    - 对 `stable / opportunistic` 只保留风格一致性跟踪
    - 不再把它们列为“必须先补根因卡才能继续”的阻塞项

- 若后续要进一步提高成功率：
  - 仍优先用本地数据和只读分析补证据
  - 不再回到逐个 trader 边做边评审的节奏
  - 不把“统一重训已完成”误读成“下一步只能继续加训练量”
