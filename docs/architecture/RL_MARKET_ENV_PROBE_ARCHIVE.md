# 文件路径：docs/architecture/RL_MARKET_ENV_PROBE_ARCHIVE.md
# 文件名：RL_MARKET_ENV_PROBE_ARCHIVE.md
# 文件职责：收口 market12 / market4_probe 在 RL 与选股侧的最终决策、证据入口与冻结边界，替代已完成的旧长文，避免后续继续沿无效路线扩张。

# RL 市场环境 probe 归档说明

## 1）结论小结

- 更新注记（`2026-04-07`）
  - 文内若出现“`d1_observation_v5` 仍是正式主线”，仅代表该阶段历史语境；
  - 当前正式主线已升级为 `d1_observation_v8_sector10`，`v5` 只保留历史兼容解释语义。

- 我们想做什么（目标）
  - 把 `market12 / market4_probe` 的历史研究与 probe 结论收口成一份短归档说明，替代旧的长实施文档。
- 为什么要做（贴近炒股赚钱）
  - 这样可以避免后续 AI 和新人继续在“已试过、当前不采纳”的路线里烧训练预算，把精力留给更可能提升赚钱能力的主线。
- 做完如何判断有没有用（验收）
  - 只看 3 件事：
    - `d1_observation_v5` 是否仍明确是正式主线
    - `market4_probe` 是否已明确冻结
    - 新人 / AI 是否能只靠本页找到研究证据与版本边界

## 2）最终决策

- `market12`
  - 不接入 RL 正式训练
  - 当前也不继续扩到选股正式主线
- `market4_probe`
  - 不接入 RL 正式训练
  - 不继续扩到选股正式主线
  - 保留为历史实验与研究证据，不再作为当前活跃待办

## 3）为什么不继续推进

- `market12`
  - 维度过多
  - 当前更像研究素材，不适合直接并入正式 RL 主线
- `market4_probe`
  - 与当前输入重叠较高
  - 历史实验未推动正式替代 `d1_observation_v5`
  - 继续推进只会增加变量，削弱后续对赚钱能力的归因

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

- 冻结，不继续实施
  - 选股上下文 probe
  - briefing / review / AI payload 的 `market4_probe` 接入
  - 新的 `market4_probe` 正式 observation 接入路线
- 若未来必须重开
  - 必须重新立项
  - 必须补新的数值化 compare 证据
  - 必须说明新增收益为什么大于训练耗时与复杂度成本

## 7）本轮收口动作

- 已完成
  - 结论迁移到长期文档
  - README 入口已改成归档入口
  - 旧长文已删除，避免继续误导
