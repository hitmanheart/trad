# 文件路径：docs/architecture/FUNDAMENTAL_BOUNDARY_ARCHIVE.md
# 文件名：FUNDAMENTAL_BOUNDARY_ARCHIVE.md
# 文件职责：归档 RL 正式主线与旧基本面研究链的边界结论、已完成收口动作与未来重开条件，替代根目录历史收口文档。

# 基本面边界归档

## 1）结论小结

- 更新注记（`2026-04-07`）
  - 文内若出现“当前正式 RL observation = `d1_observation_v5`”，仅代表当时阶段语境；
  - 当前正式主线已升级为 `d1_observation_v8_sector10`，`v5` 只保留历史兼容解释语义。

- 我们想做什么（目标）
  - 把 RL 正式主线与旧 `FundamentalAnalyzer` 研究链的边界收口成一份长期归档，避免后续 AI / 新人再把旧分析器误读成正式 RL 默认输入。
- 为什么要做（贴近炒股赚钱）
  - 如果把旧规则打分器误当成正式输入，模型学到的更可能是旧偏见和噪音，而不是真正能帮助赚钱的公司质量事实。
- 做完如何判断有没有用（验收）
  - 只看 3 件事：
    - 当前正式 RL observation 是否明确仍是 `d1_observation_v5`
    - `enable_fundamental=false` 的正式边界是否写清
    - 旧研究链是否不再被当成正式训练入口

## 2）最终结论

- 当前正式 RL 主线
  - `d1_observation_v5`
  - `enable_fundamental=false`
- 旧研究链定位
  - `FundamentalAnalyzer` 更像历史研究分析器，不是正式 RL 应直接依赖的基础事实层
- 已完成的收口
  - 旧默认值降噪
  - 历史训练骨架退役/降级
  - README / 契约文档边界补齐

## 3）应记住的正式事实

- 正式 RL 只认
  - `observation_schema_version`
  - 当前正式 observation = `d1_observation_v5`
- 历史实验版本
  - `d1_observation_v7_behavior5_market4` 只是历史实验，不是当前正式主线
- 当前业务判断
  - 基本面未来可以进入 RL
  - 但应优先走“本地落盘 facts → observation”路径，不复用旧综合打分器

## 4）未来若重开

- 只允许重开“基本面 facts 是否进入 RL”这条独立候选方向
- 必须先回答
  - 哪些字段稳定可用
  - 缺失值语义怎么定义
  - 如何与 `observation_schema_version / feature_set_id` 一起治理

## 5）证据入口

- 正式边界
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 当前 RL 主线
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
