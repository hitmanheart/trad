# 文件路径：docs/architecture/RL_MAINLINE_GUIDE.md
# 文件名：RL_MAINLINE_GUIDE.md
# 文件职责：统一承接原 `fix-rl-3.md` 与 `fix-rl-4.md` 的当前 RL 主线说明，作为新人与 AI 的单一正式入口。

# RL 当前主线总文档

## 1）结论小结

- 我们想做什么（目标）
  - 把 RL 当前正式主线收口成 1 份总文档，让未来 AI 和新人不再需要在 `fix-rl-3.md` 与 `fix-rl-4.md` 之间来回跳转，直接看清“当前正式在做什么、哪些已经完成、哪些已经冻结、怎么判断对赚钱有没有用”。
- 为什么要做（贴近炒股赚钱）
  - 如果 RL 主线说明分散在多份阶段文档里，后面很容易把训练地基、优化主线、reward 边界和正式验收链看混，结果就是浪费调参与训练时间，拖慢真正能提升赚钱能力的迭代。
- 做完如何判断有没有用（验收）
  - README、PROJECT_CONTRACTS、howto 与归档文档都改指向本文件
  - 根目录不再保留 `fix-rl-3.md`、`fix-rl-4.md`
  - 新人只看 `README + PROJECT_CONTRACTS + 本文档`，就能知道当前 RL 正式主线

## 2）当前正式主线是什么

- 当前正式训练大脑
  - 只有 `trader RL`
  - 不恢复 AutoGen 交易指挥
  - 不新增第二个训练大脑

- 当前生产 trader 决策现状
  - 当前正式已落地的是：第二阶段默认由 `RL incumbent basket serving` 生成 4 个 trader 的正式建议
  - 第一阶段 learning-fields 优先接管已持仓调仓动作继续保留，作为已持仓调仓证据与解释层
  - 当前不再是“RL 只接管已持仓调仓、开仓仍主要靠规则”的阶段

- 当前正式训练主链
  - 训练 runtime：`zservices/training/rl_training_runtime.py`
  - 默认环境家族：`seat_portfolio_v1`
  - 默认动作语义：`continuous_target_position`
  - 默认训练优化状态：`baseline`

- 当前正式持续进化闭环
  - 已完成 `self_bootstrap_continue`
  - 已完成 `shadow_reset_candidate`
  - 已完成 `incumbent / challenger` 对照与晋升留痕
  - 已完成同 trader 内续训、兼容签名校验、失败 challenger 不覆盖 incumbent

- 当前正式赚钱验收链
  - 固定只认：`formal training -> plan export -> offline_eval -> promotion_evidence / phase25`
  - 人话：训练日志好看不算数，只有正式扣费后收益、回撤、胜率、换手一起过关，才算更接近赚钱
  - 自 `2026-04-07` 起，第一阶段生产接管口径固定为：**先接管已持仓后的调仓动作**。人话：先让 RL 更优先决定“减一点 / 清掉 / 再加一点”，开仓规则壳暂时仍保留最小保护，不做一次性大跳跃。
  - 自 `2026-04-08` 起，第二阶段默认也已正式切换：在不改变 `trader -> team fusion -> final plan` 主链结构的前提下，4 个 trader 的正式交易主脑默认切到各自 `RL incumbent basket serving`。人话：现在 trader 的正式决策脑子已经换成 RL，不是还停留在规划阶段。

## 3）当前结构 → 目标结构

- 当前结构
  - RL 已完成“不会每周从零开始”的地基能力
  - RL 也已完成“优化动作必须走正式赚钱证据链”的主线治理
  - 但旧阶段文档还留在根目录，容易让人误以为存在两套并行主说明书

- 目标结构
  - `README.md`：项目总入口
  - `docs/architecture/PROJECT_CONTRACTS.md`：最小稳定契约
  - `docs/architecture/RL_MAINLINE_GUIDE.md`：当前 RL 单一正式主线
  - 其他 RL 文档：只保留为 howto、归档、backlog
  - `fix-jiaqiang-1.md`：当前增强主线施工图，负责写清“后续谁逐步接 RL 的哪些职责”，但不改写本文档对“当前正式默认口径”的说明

- 迁移动线
  - 先提炼 `fix-rl-3` 的“持续进化地基”
  - 再提炼 `fix-rl-4` 的“优化主线 + reward 边界”
  - 最后统一迁引用并删除原根目录文档

## 4）当前正式边界（必须写死）

- 允许做什么
  - 继续沿 `baseline + continuous_target_position + self_bootstrap_continue` 正式主线推进
  - 继续通过正式证据链判断是否晋升 challenger
  - 在同一条正式训练与验收链上做低风险优化
  - 允许逐步把生产 trader 的已持仓调仓语义，从“规则直接定动作”推进到“RL learning-fields 优先、规则只做 fail-closed 兜底”
  - 允许围绕当前正式 `per-trader RL incumbent basket serving` 主链继续加固签名校验、留痕、对照验证与回放能力

- 明确不做什么
  - 不恢复 AutoGen 交易建议
  - 不新增第二交易大脑
  - 不把桶位动作重新拉回正式默认主路
  - 不把 reward 当成外部交易规则注入器
  - 不在没有正式证据时把 `algo_tune / reward_candidate` 升成默认主线
  - 不允许在“已正式切到 RL 主脑”之后，因为模型错误或签名不兼容，再偷偷回退到规则 `generate_signals(...)`
  - 不允许把“后续给 RL 减负”的长期方向，误解成“现在就把 RL 从正式默认主脑降回候选能力”

- 与 `fix-jiaqiang-1` 的关系（当前必须记住）
  - 本文档负责回答“今天正式 RL 主线是什么”
  - `fix-jiaqiang-1.md` 负责回答“后续要怎么逐步把上游选股、中游可信度、团队调权从 RL 身上迁走”
  - `docs/architecture/PROJECT_CONTRACTS.md` 负责写死“哪些结果项目直接用、哪些只给 RL 只读参考、哪些禁止回灌”
  - 人话：先承认“今天正式默认还是 RL 主脑”，再按长期方案逐步减负，不能把两件事混成一句话

## 5）当前正式契约（最小必记版）

- 持续进化核心语义
  - `incumbent`：当前正式最佳模型
  - `challenger`：本轮新训练出的挑战者模型
  - `training_mode`：至少区分 `scratch / self_bootstrap_continue / shadow_reset_candidate`

- 兼容性硬约束
  - 续训只允许发生在同 trader 内部
  - `model_compatibility_signature` 不兼容时，必须显式降级为 `scratch` 或影子候选
  - 不允许 observation / env / action 语义变化后硬续旧模型

- 正式优化身份证
  - `optimization_lane`
    - `baseline`
    - `algo_tune`
    - `reward_candidate`
  - 作用：明确这轮到底改了什么，防止把不同实验混成一团

- 正式赚钱验收字段
  - 收益：`total_return`
  - 风险：`max_drawdown`
  - 稳定性：`win_rate`、`profit_factor`
  - 成本：`execution_diagnostics.cost.turnover`
  - 晋升结论：`promote / keep_incumbent`

- 生产接管阶段语义（新增，当前必须记住）
  - 第一阶段（历史已落地阶段）
    - 只允许 learning-fields 在“当前 symbol 已持仓 + 训练证据 ready”时，优先决定 `held_add / held_reduce / held_exit`
    - 这层能力继续保留，但不再代表 trader 正式主脑仍以规则为主
  - 第二阶段（当前正式）
    - 默认在 `trader snapshot` 层接入 `per-trader RL incumbent basket serving`
    - 保留 `team fusion` 与 `order builder` 职责不变
    - 正式路径只认冠军注册表，不认 latest run / 手工 candidate / shadow best-effort
    - 交易计划主链已删除 `learning_fields_only / shadow` 这类 trader 模式；需要比较时统一回到训练晋级、历史回放或生产对齐回放
  - 迁移总闸纪律
    - 允许存在显式迁移开关，表示“是否已正式切到 RL trader 主脑”
    - 一旦开关开启，运行期只允许 `rl_incumbent` 或显式 `rl_error + fallback_blocked=true`
    - 不允许无留痕规则回退

## 6）原 `fix-rl-3` 已收口的内容

- 已完成事项
  - `incumbent registry`
  - `challenger vs incumbent` 正式 compare
  - 失败 challenger 不覆盖 incumbent
  - `shadow_reset_candidate`
  - 按 trader 分治的训练预算与课程窗口
  - runtime / artifact / promotion decision / registry 相关测试

- 当前业务意义
  - 解决了“经验每周清零”的问题
  - 让 RL 能站在自己历史最好结果上继续变强
  - 把“继续训练”从感觉动作，变成正式可回滚、可比较、可解释的流程

## 7）原 `fix-rl-4` 已收口的内容

- 已完成事项
  - 当前默认优化状态锁定为 `baseline`
  - `P1/P2/P3` 的低风险主线优化已完成并收口
  - `P4` reward 候选治理边界已建立
  - `P5` 正式验证、晋升、文档收口已完成
  - `P6` 只作为后续候选登记，不抢当前主线

- 当前业务意义
  - 解决了“哪些优化值得优先做、哪些不能乱做”的问题
  - 让训练优化能统一回到正式赚钱证据链判断
  - 避免因为看起来聪明的局部优化，偏离真正更赚钱的主线

## 8）reward 当前正式边界

- 当前允许优先进入候选白名单的方向
  - 多周期收益项
  - 防大亏轻量代理项
  - 真实成本代理项

- 当前明确不进入 reward 的方向
  - 固定买卖节奏奖励
  - 固定持有天数奖励
  - 目标仓位桶奖励 / 分批买卖奖励
  - 市场阶段奖励
  - 选股提示奖励 / 显式仓位建议奖励
  - 直接把 `win_rate / sharpe / max_drawdown` 整体统计值硬塞进 step reward

- 当前不优先的方向
  - 直接把 `win_rate` 写进 step reward
  - 直接把 `sharpe / risk_adjusted_return` 写进 step reward
  - 直接把整体 `max_drawdown` 写进 step reward

- 什么时候 reward 才值得升优先级
  - 前置稳定条件必须同时满足：
    - 正式默认主链稳定
    - `algo_tune` 已冻结或降级
    - `reward_candidate` 的 regression 纪律已接好
  - 业务触发条件至少命中 1 条：
    - 学法新增价值明显变弱
    - 短亏长赚信号被持续压制
    - 大亏控制问题持续存在且已排除执行/数据层原因

## 9）当前入口与证据路径

- 当前 RL 主线入口
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/RL_MAINLINE_GUIDE.md`

- 当前 RL 相关 howto
  - `docs/howto/rl_self_bootstrap_shadow_reset.md`
  - `docs/howto/rl_role_contracts_and_style_divergence.md`
  - `docs/howto/rl_core_training_acceleration_norms.md`

- 当前正式训练与验收入口
  - 训练：`tools/run_rl_training_from_schedule.py`
  - 计划导出：`tools/run_trader_plan_export_once.py`
  - 离线验收：`tools/run_weekend_offline_eval_once.py`

## 10）与历史文档的关系

- 已被本文件接班的文档
  - `fix-rl-3.md`
  - `fix-rl-4.md`

- 历史文档的新定位
  - 不再作为根目录活跃主线
  - 其核心长期有效内容已收口到本文档与 `PROJECT_CONTRACTS`
  - 后续如要重开更大 RL 方案，应基于当前正式主线重新立项

## 11）停止条件

- 若 README / PROJECT_CONTRACTS / howto / 归档文档都已指向本文档
  - 视为接班完成

- 若后续还要重开新的 RL 大方案
  - 必须先说明：
    - 改什么
    - 为什么更贴近赚钱
    - 正式怎么验收
  - 否则不进入当前主线
