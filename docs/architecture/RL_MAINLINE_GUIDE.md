# 文件路径：docs/architecture/RL_MAINLINE_GUIDE.md
# 文件名：RL_MAINLINE_GUIDE.md
# 文件职责：统一承接原 `fix-rl-3.md` 与 `fix-rl-4.md` 的当前 RL 主线说明，作为新人与 AI 的单一正式入口。

# RL 当前主线总文档

## 1）结论小结
- 目标：把 RL 当前正式主线收口成单一入口，避免在 `fix-rl-3.md / fix-rl-4.md` 间来回跳转。
- 收益：减少把历史阶段、训练治理和正式验收看混的风险，方便直接判断是否更贴近赚钱。
- 验收：`README.md`、`PROJECT_CONTRACTS.md`、howto 与归档文档都指向本文档，根目录不再保留 `fix-rl-3.md / fix-rl-4.md`。

## 2）当前正式主线
- 当前正式训练大脑：只有 `trader RL`，不恢复 AutoGen 交易指挥，不新增第二个训练大脑。
- 当前正式训练主链：`zservices/training/rl_training_runtime.py`，默认 `seat_portfolio_v1`、`continuous_target_position`、`baseline`。
- 当前正式生产接管：第二阶段默认由 `RL incumbent basket serving` 生成 4 个 trader 的正式建议；第一阶段 learning-fields 继续优先接管已持仓调仓动作。
- 当前正式赚钱验收链：`formal training -> plan export -> offline_eval -> promotion_evidence / phase25`。

## 3）当前结构与边界
- 现状：RL 已具备 self-bootstrap、shadow reset、incumbent/challenger 对照与晋升留痕。
- 目标：继续沿 `baseline + continuous_target_position + self_bootstrap_continue` 推进，并在不改变主链结构的前提下继续加固签名校验、留痕、回放与对照验证。
- 明确不做：不恢复 AutoGen 建议，不新增第二交易大脑，不把桶位动作拉回正式默认主路，不在没有正式证据时把 `algo_tune / reward_candidate` 升成默认主线。
- 与 `fix-jiaqiang-1.md` 的关系：本文档回答“今天正式 RL 主线是什么”，`fix-jiaqiang-1.md` 回答“后续如何逐步减负”。

## 4）当前正式契约（最小必记版）
- 核心语义：`incumbent`、`challenger`、`training_mode=scratch / self_bootstrap_continue / shadow_reset_candidate`。
- 硬约束：续训只允许同 trader 内部；`model_compatibility_signature` 不兼容时必须显式降级为 `scratch` 或影子候选；observation / env / action 语义变化后不允许硬续旧模型。
- 优化身份证：`optimization_lane=baseline / algo_tune / reward_candidate`，只做 facts-only 留痕与读板解释。
- 正式验收字段：`total_return / max_drawdown / win_rate / profit_factor / execution_diagnostics.cost.turnover / promote / keep_incumbent`。
- 生产接管阶段：第一阶段保留 learning-fields 优先接管持仓后的 `held_add / held_reduce / held_exit`；第二阶段默认在 `trader snapshot` 层接入 `per-trader RL incumbent basket serving`，正式路径只认冠军注册表。

## 5）reward 边界
- 可优先进入候选白名单：多周期收益项、防大亏轻量代理项、真实成本代理项。
- 明确不进 reward：固定买卖节奏、固定持有天数、目标仓位桶、分批买卖、市况阶段、选股提示/显式仓位建议、直接把整体统计值硬塞进 step reward。
- 升级条件：正式默认主链稳定、`algo_tune` 已冻结或降级、`reward_candidate` 的 regression 纪律已接好，且学法新增价值明显变弱或大亏控制问题持续存在。

## 6）当前入口与历史关系
- 当前入口：`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、本文档。
- 当前 howto：`docs/howto/rl_self_bootstrap_shadow_reset.md`、`docs/howto/rl_role_contracts_and_style_divergence.md`、`docs/howto/rl_core_training_acceleration_norms.md`。
- 正式训练与验收入口：`tools/run_rl_training_from_schedule.py`、`tools/run_trader_plan_export_once.py`、`tools/run_weekend_offline_eval_once.py`。
- 历史文档：`fix-rl-3.md / fix-rl-4.md` 已接班完成，不再作为根目录活跃主线。

## 7）停止条件
- 若 README / PROJECT_CONTRACTS / howto / 归档文档都已指向本文档，则视为接班完成。
- 若后续要重开更大 RL 方案，必须先说明改什么、为什么更贴近赚钱、正式怎么验收，再进入当前主线。
