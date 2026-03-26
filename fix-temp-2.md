# 文件路径：fix-temp-2.md
# 文件名：fix-temp-2.md
# 文件职责：临时收口“4 个 trader 风格分化”主线的当前事实、边界、实施顺序与验收口径，避免在已有候选池差异化基础上重复开发或脑裂开发。

创建日期：2026-03-19
状态：🟩 P2-P4 已实施并进入正式主链

---

## 0）结论小结

- 我们想做什么（目标）
  - 让 `stable / trend / opportunistic / explorer` 这 4 个 trader 在 RL 训练后形成更清晰的自然风格分化，而不是名字不同、行为却越来越像。

- 为什么要做（贴近炒股赚钱）
  - 如果 4 个 trader 最后学得都差不多，就等于花了 4 份训练成本，却没有换来 4 种不同的赚钱机会来源；组合层的分散化能力会变弱，回撤也更容易一起放大。

- 做完如何判断有没有用（验收）
  - 不能只看 `win_rate`（胜率），要同时看：
    - 收益 / 最大回撤 / 换手
    - 平均持仓天数
    - 选股池重合度
    - 动作分布（是否总贴边、是否总满仓/空仓）
    - 不同市场阶段下的 trader 表现差异

---

## 1）当前现状（防止脑裂）

- 当前已经实现的部分
  - 选股 / 候选池链路已经按 trader 分开生成：
    - 正式落盘文件：`runtime_data/candidate_symbols_by_trader.json`
    - 当前实际 key：`stable / trend / opportunistic / explorer`
  - RL 训练运行时已经正式消费这个分 trader 候选池：
    - 读取位置：`zservices/training/rl_training_runtime.py::_load_candidate_pool(...)`
    - 输入来源：`candidate_symbols_by_trader.json`

- 当前还没有完全做完的部分
  - `stage1`（broad 训练）当前仍主要来自公共大池：
    - 代码位置：`zservices/training/rl_training_runtime.py`
    - 变量语义：`universe_symbols`
  - `stage2`（fine 训练）才会优先吃按 trader 分开的候选池：
    - 变量语义：`candidate_symbols_full -> fine_symbols`
  - 如果按 trader 的候选池为空，或者数据不够，`stage2` 会回退到 `broad_symbols`

- 人话解释
  - 这说明“训练数据差异化”不是没做，而是已经做了一半：
    - 前半段 `stage1` 还是公共教材
    - 后半段 `stage2` 才更像 trader 专属教材
  - 所以现在最合理的做法不是“重新做一套第二主链”，而是在当前主链上继续补全差异化。

---

## 2）对用户问题的直接回答

- 问题 1：`stage1` 继续用大的更多的股票池是否合理
  - 结论：✅ 合理
  - 原因：
    - `stage1` 的职责本来就更接近“先学公共交易常识与泛化能力”
    - 如果一开始就只喂很窄的 trader 专属池，模型容易过早学偏、泛化差

- 问题 2：`stage2` 目前是否使用选股模块推送的适应不同 trader 风格的股票池
  - 结论：✅ 是的，当前常规 `sampled` 模式下，`stage2` 会优先使用选股模块按 trader 推送的候选池
  - 正式链路：
    - 候选池生成：`scheduler_stock_selection.py`
    - 候选池落盘：`runtime_data/candidate_symbols_by_trader.json`
    - RL 读取：`rl_training_runtime.py::_load_candidate_pool(...)`
    - `stage2` 使用：当 `candidate_symbols_full` 非空时，`fine_symbols` 从这里抽取
  - 例外情况：
    - 如果设置了 `selection_reuse_run_id / selection_artifact_path`，则 `stage2` 会复用历史 `selection_symbols.json`
    - 如果当前 trader 候选池为空或数据不足，则 `stage2` 会回退到 `broad_symbols`

- 问题 3：这个方案是直接执行，还是先落文档
  - 结论：✅ 推荐先落一个临时文档，再按文档直接实施
  - 原因：
    - 当前系统已经有“部分差异化实现”，最容易出现“误以为没做过”或“误以为已经做完”
    - 先把“当前已有能力 / 还差哪几刀 / 明确禁止项 / 验收指标”写清，后面实施更稳

---

## 3）关键边界（必须遵守）

- 允许做的
  - 继续增强 `stage2` 的 trader 专属训练池语义
  - 补轻度 reward / exploration 差异
  - 补风格分化验收指标

- 不允许做的
  - 不新增第二套 RL 训练主链
  - 不用硬规则限定行为（例如“stable 禁止持仓少于 10 天”）
  - 不把“持仓天数奖励”直接做成强风格约束
  - 不让外部模块直接替 trader RL 决定买卖和仓位

---

## 4）推荐实施顺序

### P1：先承认并复用当前已有实现

- 内容
  - 正式把“当前已经有按 trader 候选池”写成共识，不再重复发明新入口

- 状态
  - ✅ 已完成调研

### P2：补齐训练数据差异化，而不是重做

- 内容
  - 保持 `stage1` 继续使用公共大池
  - 强化 `stage2` 的 trader 专属池语义和稳定性
  - 明确回退条件与回退留痕

- 状态
  - ✅ 已完成

- 已落地事实
  - `zservices/training/rl_training_runtime.py`
    - `stage2` 现在支持 `fine_selection_priority_mode`
    - 正式默认模式：`candidate_order_prefix_then_seeded_backfill`
    - 含义（人话）：先尽量尊重 trader 专属候选池前排顺序，再用带 seed 的补位扫描补足样本，避免完全随机打散
  - 正式落盘留痕：
    - `manifest.selection.fine_selection_policy`
    - `manifest.selection.fine_data_stats.priority_mode / ordered_prefix_loaded / backfill_used`
    - `selection_symbols.json.fine_selection_policy`
  - `config/training_schedule.json`
    - 4 个 trader 已有正式 `fine_selection_priority_ratio / fine_selection_min_ordered_count`

### P3：只做轻度风格差异化参数

- 内容
  - `stable`：更重视低换手、低回撤
  - `trend`：不加“趋势奖励”口号型 shaping，而是更多依赖趋势型教材与评估窗口
  - `opportunistic`：允许更高波动，但重点看阶段收益质量
  - `explorer`：更宽松探索参数

- 状态
  - ✅ 已完成

- 已落地事实
  - `config/training_schedule.json`
    - 4 个 trader 已明确轻度 `algo_overrides.ent_coef`
    - 这是轻度探索强弱差异，不是硬规则限制
  - `zservices/training/rl_training_runtime.py`
    - 每次训练 manifest 都会写入 `metadata.trader_style_profile`
    - 里面明确记录：
      - 当前 trader 想学什么风格
      - 当前探索强弱
      - 当前换手倾向
      - 当前 `stage2` 专属候选池优先策略

### P4：补风格分化验收板

- 内容
  - 固定要看的指标：
    - 收益 / 回撤 / 换手
    - 平均持仓天数
    - 选股池重合度
    - 动作分布
    - 不同市场阶段下表现差异

- 状态
  - ✅ 已完成

- 已落地事实
  - `tools/run_rl_training_from_schedule.py`
    - 已把原 `homogeneity_report` 扩成更完整的 `style_divergence` 报告
  - 当前固定会看：
    - `action_rates_cosine`（动作分布相似度）
    - `symbols_traded_jaccard`（实际交易股票重合度）
    - `fine_symbols_jaccard`（训练精调股票池重合度）
    - `profitability_diff`
    - `max_drawdown_diff`
    - `turnover_cost_ratio_diff`
    - `trade_win_rate_diff`
    - `avg_target_position_ratio_diff`
  - 每个 manifest 会同步写入：
    - `metadata.homogeneity_report`
    - `metadata.style_divergence_report`

---

## 5）当前最重要的业务判断

- 当前不是“没有训练数据差异化”
  - 而是“差异化已经进入正式链路，但主要体现在 `stage2`”

- 当前也不是“已经足够分化”
  - 因为 `stage1` 仍然高度公共，reward 也仍较相似

- 因此后续推荐主线
  - 不是推翻重做
  - 而是：
    - 保留 `stage1` 公共大池
    - 强化 `stage2` trader 专属池
    - 再补轻度参数差异与统一验收板

---

## 6）下一步动作

- 推荐方案（最省心）
  - 直接按本文档进入实施：
    - 先做 `P2`，再做 `P3`，最后做 `P4`

- 备选方案（更保守）
  - 先只补“风格分化验收板”，暂不改训练参数

- 当前建议
  - 走推荐方案
  - 原因：当前最值钱的是把“已有候选池差异化”真正转化成更稳定的 trader 风格分化
