# 文件路径：docs/architecture/RL_MARKET_ENV_PROBE_ARCHIVE.md
# 文件名：RL_MARKET_ENV_PROBE_ARCHIVE.md
# 文件职责：收口 market12 / market4_probe 在 RL 与选股侧的最终决策、证据入口与冻结边界，替代已完成的旧长文，避免后续继续沿无效路线扩张。

# RL 市场环境 probe 归档说明

## 1）结论小结

更新注记（`2026-04-07`）：文内若出现“`d1_observation_v5` 仍是正式主线”，仅代表该阶段历史语境；当前正式主线已升级为 `d1_observation_v8_sector10`，`v5` 只保留历史兼容解释语义。

- 当前正式结论：`market12 / market4_probe` 不接入 RL 正式训练，也不继续扩到选股正式主线。
- 历史背景：本文只保留研究证据、版本边界和冻结原因。

## 2）最终决策

- `market12`
  - 不接入 RL 正式训练
  - 当前也不继续扩到选股正式主线
- `market4_probe`
  - 不接入 RL 正式训练
  - 不继续扩到选股正式主线
  - 保留为历史实验与研究证据，不再作为当前活跃待办

## 3）冻结原因

- `market12` 维度过多，当前只适合研究素材，不适合直接并入正式 RL 主线。
- `market4_probe` 与当前输入重叠较高，历史实验未证明值得替代正式 observation；继续推进会增加变量并削弱赚钱能力归因。

## 4）正式版本边界

- 当前正式主线
  - `d1_observation_v5`
- 历史缺陷版本
  - `d1_observation_v6_market4_probe`
  - 人话：这是少了 `behavior5`（股性 5 维，人话：个股近期波动/跳空/尾部风险这类行为特征）的旧 probe，不能当正式候选
- 历史实验冻结版本
  - `d1_observation_v7_behavior5_market4`
  - 人话：这是“`v5 + market4`”的历史实验回放版本，当前冻结，不再继续推进

## 5）证据入口

- 版本与正式边界
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 因子研究报告
  - `docs/research/market12_probe/market12_factor_probe_last.md`
- 研究机器产物
  - `runtime_data/market12_probe/market12_factor_probe_last.json`

## 6）冻结清单

- 冻结项：选股上下文 probe、briefing / review / AI payload 的 `market4_probe` 接入、新的 `market4_probe` 正式 observation 接入路线。
- 若未来必须重开，必须重新立项、补新的数值化 compare 证据，并说明新增收益大于训练耗时与复杂度成本。
