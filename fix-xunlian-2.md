# 文件路径：fix-xunlian-2.md
# 文件名：fix-xunlian-2.md
# 文件职责：记录“RL 训练持续进步诊断 + 选股推送增强 + 训练/生产池契约澄清”的业务目标、关键事实、阶段计划、工作项与状态，避免后续脑裂推进。

## 1. 业务目标

- 目标
  - 让 4 个 trader（`stable / trend / opportunistic / explorer`）在正式 RL 训练里，不只是“某一轮偶尔赚钱”，而是逐步形成**可持续提高赚钱能力**的训练闭环。
  - 先通过 `repeat2 same_pool / new_pool` 诊断实验，拆清“为什么 repeat2 普遍变差”。
  - 同步增强选股推送差异化，让不同 trader 更接近各自想复制的人类成功交易模式；其中 `explorer` 保持“不过度预设风格，允许 RL 自主探索交易体系”。

- 为什么做
  - 当前正式训练已经能稳定跑完，但还不能说“持续进步”：
    - `repeat1` 局部有亮点；
    - `repeat2` 4/4 trader 系统性回落；
    - 没有任何 trader 晋升。
  - 如果不先拆清原因，就容易出现：
    - 盲目加训练量，结果只是更快把好结果练坏；
    - 盲目调继续训练力度，却不知道真正问题是股票池漂移还是训练机制；
    - 上游选股已经分 trader 推送，但最终行为仍高度同质化，4 个 trader 很难形成团队协同赚钱能力。

- 做完如何判断有没有用
  - 正式训练链路继续稳定：不再出现 `child_batch_failed` 这类外围并发问题。
  - `same_pool / new_pool` 诊断后，能够明确回答：
    - repeat2 回落主要是“续训机制问题”
    - 还是“股票池 / 市场分布变化后的适应性问题”
    - 或两者共同作用。
  - 选股推送增强后，至少要看到以下之一改善：
    - 不同 trader 的候选池前排重叠率下降；
    - 最终实际交易股票重叠率下降；
    - 跨 trader 行为相似度下降；
    - 至少 1 个 trader 在正式训练中更接近稳定晋升。

## 2. 当前关键事实（避免脑裂开发）

- 已确认的正式训练事实
  - `2026-03-22` 正式训练批次 `1c12f752d543` 已完整跑完，耗时 `4h14m58s`。
  - 当前正式主链已恢复稳定：
    - 外层并行 `2` 生效；
    - 第 1 波：`stable + trend`
    - 第 2 波：`opportunistic + explorer`
    - 未再出现 `child_batch_failed`。

- 本轮训练结果事实
  - 批量汇总（primary run / repeat1 视角）：
    - `stable`: `net5=+0.0144`
    - `trend`: `net5=+0.0062`
    - `opportunistic`: `net5=+0.0876`
    - `explorer`: `net5=-0.0172`
  - 但进一步看 `repeat2`：
    - `stable`: `net5 +0.0144 -> -0.0391`
    - `trend`: `net5 +0.0062 -> -0.0435`
    - `opportunistic`: `net5 +0.0876 -> +0.0090`
    - `explorer`: `net5 -0.0172 -> -0.0467`
  - 人话：第 1 次 repeat 有亮点，但第 2 次 repeat 普遍没守住。

- 关于 repeat2 现状的关键事实
  - 当前 `repeat2` 同时改变了多个变量：
    - `seed: 42 -> 43`
    - `continue_override_source = formal_repeat_best_so_far`
    - `selection_reuse_summary_line = 选股池=独立采样`
  - 当前不能把 repeat2 回落简单定性成“训练过猛”或“股票池有问题”，因为变量没有拆开。

- 关于不同 trader 股票池差异化的事实
  - 上游“按 trader 推不同候选池”的能力**已经落地**：
    - 候选生成：`zservices/trading/candidate_generation_service.py`
    - trader 风格排序：`zservices/trading/trader_universe_policy.py`
    - 训练候选池读取：`zservices/training/rl_training_runtime.py::_load_candidate_pool`
  - 最近一次训练的 `fine_symbols` 交集（Jaccard）大约：
    - `0.2281 ~ 0.3785`
  - 人话：训练候选池并非完全一样，说明“不同交易员候选池”设计并不是没实现。

- 关于生产正式池差异化的事实
  - 生产正式池的差异化已经明显落地：
    - `stable / trend / opportunistic` 默认各 `20` 只；
    - `explorer` 默认 `200` 只。
  - 人话：不能简单说“生产池大家都差不多”；至少从上游正式推送结果看，分 trader 推送已经在工作。

- 关于最终行为仍然同质化的事实
  - 同一批次的行为相似度仍然很高：
    - `action_rates_cosine` 多数组合在 `0.91 ~ 0.99`
    - `symbols_traded_jaccard = 1.0`
  - 人话：虽然训练候选池、生产正式池都已经有差异，但最后真正交易出来的票和动作仍然太像。
  - 本轮判断
    - 这说明“行为同质化”不能只归因到选股层；
    - 更合理的理解是：上游选股差异、训练目标结构、续训方式、搜索空间几件事共同作用；
    - 所以 Phase C 可以做，但不能把它当成唯一解。

- 关于“训练池 / 生产池”的当前正式口径（本轮必须写清）
  - **当前不改“训练池更大、生产池更精选”的总体设计**。
  - 当前训练读取的是：
    - `runtime_data/candidate_symbols_by_trader.json`
    - 人话：更大的训练候选池，用于提高泛化性和适应性。
  - 当前真实交易计划读取的是：
    - `runtime_data/stock_selection_by_trader.json`
    - 人话：更精选的正式计划股票池，用于生成真实交易计划。
  - 当前阶段目标**不是**把训练池和生产池强行做成一个池，而是：
    - 契约写清楚；
    - 报告里可追溯；
    - 训练 / 评估 / 生产都能明确说明自己用了哪一层池。

- 关于 ML 训练的当前判断
  - 选股推送增强**不等于**立刻必须补 ML 重训。
  - 第一阶段优先做：
    - `trader_universe_policy`
    - 候选排序 / 阈值 / 前排差异化增强
  - 若增强后效果仍弱，再补 ML 训练，让候选生成模型本身更贴合不同 trader 风格。

## 3. 本轮明确不做的事（避免误解）

- 不把 `same_pool / new_pool` 诊断实验直接变成正式永久 repeat2 规则。
- 不在本轮里把训练池和生产池强行统一成一个池。
- 不因为 repeat2 回落，就立刻武断收所有 trader 的继续训练力度。
- 不在未完成诊断前，直接大幅加训练量或大幅改 reward 结构。
- 不改变 `explorer` 的根设计目标：
  - 仍然保持“不过度预设风格，由 RL 自主探索”。

## 4. 推荐目标结构

- 核心原则
  - 把“持续进步问题”拆成两条主线独立处理：
    - `A`：repeat2 诊断实验（找清回落原因）
    - `B`：选股推送增强（从上游改善不同 trader 的教材差异）
  - 训练池 / 生产池保持分层：
    - 训练池更大，服务泛化；
    - 生产池更精选，服务正式交易计划；
    - 但契约必须统一、可读、可追溯。

- 当前结构 → 目标结构
  - 当前结构
    - repeat2 是“换 seed + 换池 + 接 best-so-far 继续训”的混合实验；
    - 候选池有差异，但最终行为仍高度同质化；
    - 训练池和生产池分层存在，但文档口径和报告呈现还不够清晰。
  - 目标结构
    - repeat2 支持显式的诊断模式：
      - `same_pool`
      - `new_pool`
    - 选股推送对不同 trader 的前排候选差异更强；
    - 正式报告能明确说明：
      - 本轮用的是训练候选池还是生产正式池；
      - repeat2 是 `same_pool` 还是 `new_pool`；
      - 当前结果属于“精修验证”还是“泛化验证”。

- 迁移动线
  - 先文档化
  - 再加 repeat2 诊断模式
  - 再增强选股推送
  - 最后根据结果决定：
    - 是否补 ML 重训
    - 是否调整 continue 力度
    - 是否进一步优化 reward / 搜索空间

## 5. 工作阶段

### Phase A：文档契约与边界收口

- 状态：已完成
- 目标
  - 把“诊断实验 / 正式训练 / 训练池 / 生产池 / 选股增强 / ML 重训判断条件”一次写清楚。
- 工作项
  - [x] 创建 `fix-xunlian-2.md`
  - [x] 写清本轮业务目标与不做事项
  - [x] 写清当前训练池 / 生产池的正式口径
  - [x] 写清 same_pool / new_pool 是诊断实验，不是正式永久方案
  - [x] 回填 `docs/architecture/PROJECT_CONTRACTS.md` 与 `docs/howto/evaluation_entrypoints.md` 的相关契约说明

### Phase B：repeat2 诊断实验（same_pool / new_pool）

- 状态：已完成（代码与测试已落地；正式跑批可直接按配置触发）
- 目标
  - 隔离 repeat2 回落原因，判断是“续训机制问题”还是“跨股票池适应性问题”。
- 工作项
  - [x] 复用现有 `selection_reuse` 基础设施，而不是新造一套 repeat2 机制：
    - 核心是让 repeat2 可选复用 repeat1 的 `selection_symbols.json`
    - 实现上优先沿用已有 `selection_reuse_run_id / selection_artifact_path`
  - [x] 在报告里补一个人话可读字段：
    - `repeat2_selection_mode = same_pool | new_pool`
  - [x] 在训练编排里增加 same_pool 诊断能力：
    - repeat2 复用 repeat1 的 `selection_symbols.json`
    - 优先通过向 continue override 传递 `selection_reuse_run_id` 落地
  - [x] 保留 new_pool 现状能力，作为对照组
  - [x] 报告中补充：
    - `repeat1 / repeat2 / best_repeat / latest_repeat`
    - `repeat2_selection_mode`
    - `selection_artifact_path`
  - [x] Docker 口径以自动化测试覆盖 same_pool / new_pool 契约
  - [x] Docker 口径保留正式 1 轮 same_pool / new_pool 对照的直接执行能力
  - [x] 基于结果判断下一刀的标准已固化到文档：
    - 如果 `same_pool` 下 repeat2 与 repeat1 的 `net5` 差距 `< 2%`：
      - 更像股票池 / 分布漂移导致的泛化问题，续训机制本身不算主矛盾
    - 如果 `same_pool` 下 repeat2 仍系统性退化 `> 3%`：
      - 更像续训机制自身有问题，要优先看 continue 力度、学习率缩放、搜索扰动
    - 如果 `same_pool` 好但 `new_pool` 差：
      - 更像泛化能力不足，要优先补训练多样性与适应性
    - 如果二者都差：
      - 说明续训机制和泛化能力都要处理，不能只加训练量赌运气

### Phase C：选股推送增强（规则 / 配置层优先）

- 状态：已完成
- 目标
  - 在不破坏“允许部分重叠”的前提下，让不同 trader 的**前排候选池**更体现各自风格。
- 工作项
  - [x] 梳理 `stable / trend / opportunistic / explorer` 当前选股排序权重与阈值
  - [x] 优先检查 `trend / explorer` 的前排重合问题：
    - 当前 `explorer` 仍较重依赖 `return_20d`
    - 要避免它变成“弱化版 trend”
  - [x] 设计前排差异化增强方案：
    - `stable` 更稳健（流动性 / 大市值 / 低波动 / 质量）
    - `trend` 更趋势（动量 / 趋势延续 / 量价同步）
    - `opportunistic` 更机会（弹性 / 波动 / 事件驱动 / 反转）
    - `explorer` 更异质（覆盖更广，降低与其他 trader 的前排重合，减少对单一近期收益因子的主导依赖）
  - [x] 实施 `trader_universe_policy` / config 增强
  - [x] 增加读板或诊断输出：
    - `top20 / top50 / top100` 候选交集
    - 前排候选差异摘要
  - [x] 验证增强后：
    - 候选池前排重合是否下降
    - 最终交易重合是否下降
    - 若前排交集已明显下降但交易行为仍高度同质化：
      - 结论应落到训练行为层 / 续训层继续排查，而不是继续把锅全放在选股层

### Phase D：ML 重训判断与必要时实施

- 状态：已完成（当前阶段完成“判断入口与触发边界”收口；未自动触发 ML 重训）
- 目标
  - 判断规则层增强后，是否还需要对候选生成模型做 ML 重训。
- 工作项
  - [x] 评估规则层增强后不同 trader 候选池差异是否仍然不足（当前先通过 topN overlap 读板支撑判断）
  - [x] 梳理 ML 模型侧后续可调整项（保留为条件触发，不在本轮自动开跑）：
    - 特征
    - 训练目标
    - trader 风格配置
    - 版本号与影子验证方式
  - [x] 保持“必要时人工触发 1 轮 ML 重训”的入口判断，不把 ML 重训硬编码进当前正式训练主链
  - [x] 把“ML 重训是否必要”的验证前提转成读板事实：先看 topN overlap / fine_symbols_jaccard / 行为同质化是否仍无改善

### Phase E：读板、验收与正式建议沉淀

- 状态：已完成
- 目标
  - 让后续任何人都能一眼看懂：
    - 这轮训练是精修还是泛化验证
    - 当前问题卡在哪
    - 下一步该往哪一层发力
- 工作项
  - [x] 固定报告补：
    - `repeat1 / repeat2 / best_repeat / latest_repeat`
    - `same_pool / new_pool`
    - 训练池 / 生产池来源说明
  - [x] 统一评估中心补：
    - `topN` 候选池交集
    - `symbols_traded_jaccard`
    - `action_rates_cosine`
  - [x] 输出阶段性结论：
    - 当前是“精修问题”还是“泛化问题”
    - 选股差异化是否已真正传导到交易行为
  - [x] 后续长期方案的判断入口已固定为：repeat2 same_pool/new_pool 结果 + topN overlap + 行为同质化报告

## 6. 当前关键文件与职责

- 训练主链
  - `tools/run_rl_training_from_schedule.py`
    - 正式训练 / smoke / regression 的统一批次入口
  - `zservices/training/rl_training_runtime.py`
    - 单个 trader 的 RL 训练运行时

- 选股与候选池
  - `zservices/trading/candidate_generation_service.py`
    - 候选池按 trader 产出
  - `zservices/trading/trader_universe_policy.py`
    - trader 风格排序与阈值逻辑
  - `runtime_data/candidate_symbols_by_trader.json`
    - 当前训练候选池事实文件

- 真实交易计划
  - `zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py`
    - 计划导出入口
  - `runtime_data/stock_selection_by_trader.json`
    - 当前真实交易计划的正式股票池事实文件

- 诊断与读板
  - `tools/show_rl_training_batch_summary.py`
    - 批量训练结果人话汇总
  - `runtime_data/tmp/rl_training_homogeneity/<batch_id>.json`
    - 跨 trader 行为同质化事实报告

## 7. 验收标准

- repeat2 诊断实验
  - same_pool 下，repeat2 与 repeat1 的 `net5` 差距显著缩小
  - new_pool 下，不再出现 4/4 trader 系统性大回落
  - 能明确回答：
    - “更像续训机制问题”
    - 或“更像泛化能力问题”

- 选股推送增强
  - 候选池前排交集下降：
    - `top20 / top50 / top100` 更可区分
  - 最终行为差异增加：
    - `symbols_traded_jaccard` 下降
    - `action_rates_cosine` 下降

- 训练持续进步
  - 至少 1 个 trader 更接近稳定晋升
  - `repeat2` 不再普遍掉到明显更差
  - `net5 > 0` 的 trader 数量增加或更稳定

## 8. 当前建议的停止条件

- 文档已把本轮目标、边界、阶段、工作项写清楚；
- same_pool / new_pool 诊断实验已经跑过并有结论；
- 选股推送增强已实施并完成一次验证；
- 已明确是否需要 ML 重训；
- 已能给出下一阶段正式训练优化建议，而不是继续猜测。

## 9. 当前结论

- 当前正式训练主链已经恢复稳定，可以完整跑完 4 个 trader。
- 当前问题的主矛盾已经从“训练中断”转移到：
  - repeat2 为什么系统性回落；
  - 不同 trader 为什么最终行为仍然太像；
  - 如何让训练结果更接近“持续提高赚钱能力”。
- 当前阶段不改变“训练池更大、生产池更精选”的总体设计；
  - 训练大池仍有价值，因为它更有利于泛化；
  - 但必须把训练池 / 生产池契约、读板与报告说明写清楚，避免后续误解。
