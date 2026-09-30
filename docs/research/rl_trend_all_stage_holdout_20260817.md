# trend 全训练阶段股票留出研究卡

## 结论小结（北京时间 2026-08-18 00:39）

本研究只改变一个训练变量：`training_symbol_holdout_scope` 从历史的
`stage1_only_v1` 改为 `all_training_stages_v1`。stage1 和 stage2 都不得读取
同一轮 broad holdout 股票；训练后 holdout 结果只作泛化诊断，不改变正式 policy
按 2026-08-17 当时口径，本报告使用 RAW fair25d 作为主裁决和双 seed 晋级契约；该候选现已关闭，不得按原配方重跑。现行规则已更新：fair25d 仅作适应性诊断，正式晋级须使用训练截止日之后的 paired policy RAW OOS。

## 实验结果

- smoke 通过接线、数量和无交集检查，未写 registry。
- seed1 `rl_trend_20260817_151259_7704` 的初始 sidecar 因完成态时序缺证，未作为收益证据；独立 recheck
  `policy_raw_compare/recheck_20260817_1754/policy_raw_compare_result.json` 在
  `2026-07-13` 至 `2026-08-14` 窗口得到 challenger `+13.6793%`、incumbent `-5.5027%`，challenger 胜出。
- seed2 `rl_trend_20260817_180549_7984` 在同一冻结 incumbent、窗口和账户口径下得到 challenger `-13.9543%`、incumbent
  `-5.5027%`，incumbent 胜出。
- seed1 与 seed2 未形成共识，因此没有 registry 写入、没有 serving 变更，不补第三 seed，不做邻近参数枚举。

结论：当前证据不支持把 all-stage holdout 作为 trend 的长期训练方向；本次只证明了接线修复有效，未证明该变量带来稳定泛化收益。

## 业务目标

验证当前 RL 的问题是否部分来自股票身份泄漏，而不是继续盲目增加 PPO
timesteps。若模型在没有见过的股票上仍能保持相对冻结 incumbent 的费后能力，说明
泛化训练方向有价值；若变差，说明排除候选造成的训练分布损失或现有 alpha 依赖股票
身份，方向关闭。

## 当前只读证据

- 输入：最新 `2026-08-14` trend candidate snapshot，200 只候选，实际可训练 198 只。
- 固定拆分：seed 42，holdout 39 只，训练保留 159 只，8 个 seat slots 仍满足。
- 仅作分布检查：holdout 25d 收益均值约 `+13.72%`、中位数 `+4.52%`；训练保留集均值约
  `+9.72%`、中位数 `-0.14%`。留出集略偏强，因此不能把它包装成无偏的市场能力证明。
- 最新 current-incumbents policy RAW fair25d（2026-07-13 至 2026-08-14）：stable
  `+5.0%`、trend `-6.0%`、opportunistic `+9.0%`、explorer `-6.0%`（展示值四舍五入；
  精确值以 canonical offline eval 为准）。

## 预注册

- trader：`trend`
- 单变量：`training_symbol_holdout_scope`
- incumbent：`stage1_only_v1`
- challenger：`all_training_stages_v1`
- 机制：减少 stage2 对 broad holdout 股票的重复暴露，检验跨股票泛化。
- 反例：有效训练股票减少、候选分布改变，导致 policy RAW 更差或回撤更大。
- 冻结输入：2026-08-14 candidate snapshot、seed 42、80 日窗口、现有 observation/action/reward、
  现有 incumbent、现有 policy RAW fair25d 账户与费用口径。
- smoke：只验接线、数量、无交集、数值稳定，不写 registry。
- seed1：完整 paired policy RAW fair25d，`registry_write=false`。
- 失败：smoke 接线失败、holdout 与 fine 仍有交集、有效 fine 少于 8 只、seed1 不严格胜出，
  或数据/manifest/serving 指纹不一致；立即关闭，不补第三 seed、不做邻近参数枚举。
- 成功：seed1 严格胜出后才运行独立 seed2；两 seed 都战胜同一冻结 incumbent 才允许原子晋级。

## 风险应对

1. 默认 scope 保持不变；新 scope 必须显式配置，且要求静态 stage1/stage2 和 scratch，禁止与
   PIT 动态候选变量混用。
2. selection artifact 保存 scope、holdout/fine 交集诊断；seed2 必须复用 seed1 artifact，
   scope 不一致时 fail-closed。
3. 兼容签名始终包含 scope，历史缺字段只解释为旧默认值；默认与 all-stage 双向不兼容，防止把不同训练数据语义当成可继续训练的同一模型。
4. 不修改 selector、formal policy RAW 评估、资金、订单、仓位、Team Gate、serving 或 schema。
   研究结果不直接改变正式消费者。
5. 完成态 sidecar 时序修复后，后续实验必须使用 `completed manifest -> final artifact -> policy RAW -> registry gate` 顺序；历史缺证 sidecar 只能在独立 recheck 目录重建，不能覆盖原结果。

## 退出条件

seed1 不严格胜出，或 seed1/seed2 不能同时战胜同一冻结 incumbent，即关闭；两 seed 成功也只说明该单变量候选通过
当前双 seed RAW 契约，不能证明长期有效。后续需要更长历史或新窗口、不同机制性假设复核，不能仅凭这一轮把 scope 永久设为默认。
