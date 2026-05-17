# 文件路径：docs/archive/fix-jqxx-1-archive.md
# 文件名：fix-jqxx-1-archive.md
# 文件职责：归档 TradingPolicy 规则学习化方案的边界结论、阶段判断与停止事项，避免旧长文继续被当作当前活跃执行计划。

# TradingPolicy 规则学习化方案归档

## 1. 归档结论

- `fix-jqxx-1` 不是完全错误方案，但已不再是当前最高优先级主线。
- 当前更高优先级主线是：
  - `raw trader layer` 与 `formal downstream` 相对差异研究；
  - `仓位管理 / 持仓续航 / 止盈节奏` 的最小正收益改动；
  - 已正式收口的 `v3.2 strong-only take-profit slowdown` 观察、复盘与后续微调。
- 因此本方案不再保留为根目录活跃执行文档，只保留归档版，供后续需要时查阅边界与设计取舍。

## 2. 保留的核心判断

- 不建议把 `TradingPolicy` 全量交给机器学习。
- 只允许把“软参数建议”学习化，例如：
  - 目标现金比例微调；
  - 换手预算；
  - 入场阈值；
  - 闲置现金部署节奏。
- 硬安全护栏继续保留为规则化，至少包括：
  - 最低现金缓冲；
  - 总仓位上限；
  - 止损最终裁决；
  - 订单可执行性硬约束。
- advisor 不拥有独立 apply 权；即使未来存在建议产物，也只能作为现有证据链里的 facts-only / shadow 建议，不得直接改正式行为。
- `TradingPolicy` 只允许作用于 `default/team plan`，不得偷偷接管 per-trader 计划。
- 不得把 `TradingPolicy` 学成 selector、RL、Team Gate 或 PositionSizing。

## 3. 对 MarketEnv 的收口判断

- `MarketEnv` 五轴 / 状态码当前不适合直接作为 `TradingPolicy` 参数分桶依据。
- 若后续还研究 `TradingPolicy` 参数选择，默认只允许：
  - 先做不分桶、全局 baseline；
  - 只把 `MarketEnv` 作为 diagnostic-only 背景；
  - 如未来要重新引入上下文分桶，必须先证明其优于全局 baseline。

## 4. 阶段判断

### 4.1 当前仍可保留的阶段

- `Phase 0`
  - 含义：冻结职责边界、参数白名单、黑名单、advisor 无独立 apply 权。
  - 当前判断：大部分关键边界已经被 README / `docs/architecture/PROJECT_CONTRACTS.md` 吸收，不再需要把本方案当主执行文档长期推进。

- `Phase 1`
  - 含义：扩展 `facts-only` 的 `TradingPolicy` 参数评估。
  - 当前判断：只有在未来明确需要继续优化 `TradingPolicy` 软参数时，才值得作为独立小任务重开。
  - 限制：只做只读多窗口评估，不写 `paper_active`，不改正式 `apply`。

### 4.2 当前不建议推进的阶段

- `Phase 1b`
  - `Optuna / 贝叶斯优化` 候选增强。
  - 不属于当前最小闭环必需项。

- `Phase 2`
  - 参数顾问 schema / shadow 接线。
  - 当前收益不足以覆盖新增维护成本。

- `Phase 3+`
  - `paper-active` 接管、governed apply、进一步训练化。
  - 当前不建议进入。

## 5. 归档后仍可复用的未完成项

若未来重开 `TradingPolicy` 参数研究，只保留以下两类小任务有价值：

- 契约补齐复核
  - 确认 README / `PROJECT_CONTRACTS` 是否仍明确：
    - `TradingPolicy` 只能学习软参数；
    - advisor 无独立 apply 权；
    - 近期不推进训练化接管。

- `facts-only` 多窗口评估
  - 仅针对 `TradingPolicy` 的软参数候选做历史窗口对照；
  - 目的只是判断“是否值得继续研究”，不是直接接正式行为。

## 6. 不再建议做的事

- 不建议把它继续扩写成长期活跃方案。
- 不建议为它新建 UI。
- 不建议为它新开周期训练任务。
- 不建议直接训练独立 advisor 模型。
- 不建议直接改 `apply_trading_policy(...)` 正式行为。
- 不建议让 `paper_active` 覆盖新增参数。
- 不建议按 `MarketEnv` 五轴做参数分桶或正式 apply。

## 7. 与当前主线的关系

- 本归档的主要价值是保留“不要怎么做”的边界。
- 当前主线若继续推进，应优先聚焦：
  - `raw vs formal` 差异；
  - downstream 是否压缩过头；
  - 仓位管理 / 持仓续航 / 止盈节奏的最小正收益改动；
  - 已接入正式主线的 `v3.2 strong-only take-profit slowdown` 观测与复盘。

## 8. 归档说明

- 原始长文档：`fix-jqxx-1.md`
- 归档原因：
  - 核心边界已被正式契约吸收；
  - 根目录继续保留长执行文会误导后续把它当成当前主线；
  - 当前项目应回到更直接影响交易结果的仓位管理主线，而不是继续扩写 `TradingPolicy` 学习化路线。
