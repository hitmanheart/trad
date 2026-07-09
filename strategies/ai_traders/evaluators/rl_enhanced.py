"""
文件路径：strategies/ai_traders/evaluators/rl_enhanced.py
文件名：rl_enhanced.py
文件职责：提供 RL 模型增强评估能力，生成性能分析与可视化所需的研究侧评估结果。
"""

import datetime
import importlib
from collections.abc import Callable
from types import ModuleType
from typing import Protocol, TypeGuard, cast

import numpy as np
import pandas as pd

from zinfra.logging import get_logger

# 条件导入
try:
    gym: ModuleType | None = importlib.import_module("gymnasium")
    GYM_AVAILABLE = True
except ImportError:
    gym = None
    GYM_AVAILABLE = False

try:
    from stable_baselines3.common.evaluation import evaluate_policy

    SB3_AVAILABLE = True
except ImportError:
    SB3_AVAILABLE = False

from share.contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationResult,
    EvaluatorType,
)
from share.contracts.unified_evaluator_schema import PerformanceMetrics

logger = get_logger(__name__)

RL_ENHANCED_ENV_CHECK_EXCEPTIONS = (TypeError, ValueError, AttributeError)
RL_ENHANCED_EVALUATION_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    ImportError,
)
RL_ENHANCED_COLLECTION_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
RL_ENHANCED_DF_TO_DICT_EXCEPTIONS = (TypeError, ValueError, AttributeError)
RL_ENHANCED_NUMERIC_EXCEPTIONS = (TypeError, ValueError, OverflowError)


class _RLEnvLike(Protocol):
    def reset(self) -> object: ...

    def step(self, action: object) -> object: ...


class _RLModelLike(Protocol):
    def predict(self, observation: object, *, deterministic: bool = True) -> tuple[object, object]: ...


class _RLTrainingEngineLike(Protocol):
    def get_trained_model(self) -> object: ...


class _GymModuleLike(Protocol):
    Env: type[object]


def _is_env_like(value: object) -> TypeGuard[_RLEnvLike]:
    return callable(getattr(value, "reset", None)) and callable(getattr(value, "step", None))


def _is_model_like(value: object) -> TypeGuard[_RLModelLike]:
    return callable(getattr(value, "predict", None))


def _is_training_engine_like(value: object) -> TypeGuard[_RLTrainingEngineLike]:
    return callable(getattr(value, "get_trained_model", None))


def _safe_int(value: object, default: int) -> int:
    if not isinstance(value, (str, bytes, int, float, np.integer, np.floating)):
        return int(default)
    try:
        return int(value)
    except RL_ENHANCED_NUMERIC_EXCEPTIONS:
        return int(default)


def _safe_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, (str, bytes, int, float, np.integer, np.floating)):
        return float(default)
    try:
        return float(value)
    except RL_ENHANCED_NUMERIC_EXCEPTIONS:
        return float(default)


def _predict_action(model: _RLModelLike, observation: object) -> object:
    action, _state = model.predict(observation, deterministic=True)
    return action


def _extract_metric_overrides(
    config: EvaluationConfig,
    enhanced_config: dict[str, object] | None,
) -> dict[str, float]:
    merged: dict[str, object] = {}
    if isinstance(config.metadata, dict):
        meta_node = config.metadata.get("metric_overrides")
        if isinstance(meta_node, dict):
            merged.update(meta_node)
    if isinstance(enhanced_config, dict):
        node = enhanced_config.get("metric_overrides")
        if isinstance(node, dict):
            merged.update(node)
    out: dict[str, float] = {}
    for key in (
        "profitability_after_fee",
        "turnover_cost_ratio",
        "offline_eval_window_average_return_20d",
        "profitable_month_ratio_20d",
    ):
        value = merged.get(key)
        if isinstance(value, (int, float)):
            out[str(key)] = float(value)
    return out

def _is_gym_env(env: object) -> bool:
    """Best-effort check for Gymnasium env type.

    Tests may pass a lightweight Mock that only implements reset/step. In that case we
    return False and use an internal evaluation loop.
    """
    if not GYM_AVAILABLE:
        return False
    try:
        gym_module = cast(_GymModuleLike, gym)
        return isinstance(env, gym_module.Env)
    except RL_ENHANCED_ENV_CHECK_EXCEPTIONS:
        return False


def _reset_env_safe(env: _RLEnvLike) -> object:
    r = env.reset()
    if isinstance(r, tuple) and len(r) == 2:
        return r[0]
    return r


def _step_env_safe(
    env: _RLEnvLike,
    action: object,
) -> tuple[object, float, bool, bool, dict[str, object]]:
    r = env.step(action)
    if isinstance(r, tuple) and len(r) == 5:
        obs, reward, done, truncated, info = r
        return obs, float(reward), bool(done), bool(truncated), (info if isinstance(info, dict) else {})
    if isinstance(r, tuple) and len(r) == 4:
        obs, reward, done, info = r
        return obs, float(reward), bool(done), False, (info if isinstance(info, dict) else {})
    raise ValueError(
        f"env.step returned unexpected signature: {type(r)} len={len(r) if isinstance(r, tuple) else 'n/a'}"
    )


def _evaluate_policy_fallback_loop(
    model: _RLModelLike,
    env: _RLEnvLike,
    *,
    n_episodes: int,
    max_steps_per_episode: int,
) -> tuple[float, float]:
    """Internal evaluation loop that does not require stable-baselines env wrappers."""
    rewards: list[float] = []
    for _ in range(int(n_episodes)):
        obs = _reset_env_safe(env)
        done = False
        truncated = False
        ep_reward = 0.0
        steps = 0
        while not (done or truncated) and steps < int(max_steps_per_episode):
            action = _predict_action(model, obs)
            obs, reward, done, truncated, _info = _step_env_safe(env, action)
            ep_reward += float(reward)
            steps += 1
        rewards.append(ep_reward)
    mean_reward = float(np.mean(rewards)) if rewards else 0.0
    std_reward = float(np.std(rewards)) if rewards else 0.0
    return mean_reward, std_reward


def evaluate_rl_enhanced(
    model_or_engine: object,
    test_env: object,
    config: EvaluationConfig,
    enhanced_config: dict[str, object] | None = None,
) -> EvaluationResult:
    """强化学习模型增强评估

    Args:
        model_or_engine: RL模型或训练引擎
        test_env: 测试环境
        config: 评估配置
        enhanced_config: 增强配置参数

    Returns:
        EvaluationResult: 增强评估结果

    """
    logger.info("开始强化学习增强评估，模式: %s", config.evaluation_mode.value)

    # 默认增强配置
    if enhanced_config is None:
        enhanced_config = {}

    # 环境健壮性检查
    if not _is_env_like(test_env):
        logger.warning("测试环境缺失或不符合 Gym 接口，返回失败结果")
        return _create_fallback_result(config, model_or_engine, "invalid evaluation environment")

    if model_or_engine is None:
        logger.warning("模型/训练引擎为空，返回失败结果")
        return _create_fallback_result(config, model_or_engine, "invalid rl model")

    # 检查依赖
    # 依赖检查：优先走 SB3+gym 的标准评估；但对 mock env（测试）或缺依赖场景，
    # 允许退化为内部循环评估（仍基于 env.step 的真实回报/证据，不做随机兜底）。
    if not GYM_AVAILABLE:
        logger.warning("gym dependency missing; will use fallback loop if possible")
    if not SB3_AVAILABLE:
        logger.warning("stable_baselines3 dependency missing; will use fallback loop if possible")

    try:
        # 处理模型或训练引擎
        model = _extract_model(model_or_engine)
        if not _is_model_like(model):
            return _create_fallback_result(config, model_or_engine, "rl model missing predict()")

        # 执行策略评估
        n_episodes = _safe_int(
            enhanced_config.get(
            "n_episodes",
            config.evaluator_specific_config.get("n_episodes", 10),
            ),
            10,
        )
        max_steps = _safe_int(enhanced_config.get("max_steps_per_episode", 1000), 1000)
        if SB3_AVAILABLE and _is_gym_env(test_env):
            mean_reward, std_reward = _evaluate_policy_safe(model, test_env, int(n_episodes))
        else:
            mean_reward, std_reward = _evaluate_policy_fallback_loop(
                model,
                test_env,
                n_episodes=int(n_episodes),
                max_steps_per_episode=max_steps,
            )

        # 收集详细的回合数据
        portfolio_history, trade_history = _collect_episode_data_enhanced(
            model,
            test_env,
            n_episodes,
            enhanced_config,
        )

        # 计算增强性能指标
        metrics = _calculate_rl_enhanced_metrics(
            portfolio_history,
            trade_history,
            mean_reward,
            std_reward,
            enhanced_config,
            metric_overrides=_extract_metric_overrides(config, enhanced_config),
        )

        # 创建增强评估结果
        result = EvaluationResult(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=config.evaluation_mode,
            success=True,
            performance_metrics=metrics,
            portfolio_history=_safe_to_dict(portfolio_history),
            trade_history=trade_history,
            evaluation_start_time=datetime.datetime.now() - datetime.timedelta(seconds=60),
            evaluation_end_time=datetime.datetime.now(),
            evaluation_duration_seconds=60.0,
            metadata={
                "model_name": getattr(model, "model_name", "unknown_rl_model"),
                "mean_reward": mean_reward,
                "std_reward": std_reward,
                "n_episodes": n_episodes,
                "enhanced_features": list(enhanced_config.keys()),
                "evaluation_type": "rl_enhanced",
                "metric_overrides_applied": sorted(_extract_metric_overrides(config, enhanced_config).keys()),
            },
        )

        logger.info("强化学习增强评估完成，平均奖励: %.4f ± %.4f", mean_reward, std_reward)
        return result

    except RL_ENHANCED_EVALUATION_EXCEPTIONS as e:
        logger.error("RL增强评估失败: %s", e)
        return _create_fallback_result(config, model_or_engine, str(e))


def _extract_model(model_or_engine: object) -> object:
    """提取模型对象"""
    # Prefer treating inputs as a *model* when it already has predict().
    # This avoids unittest.mock.Mock (tests) being mis-detected as an "engine"
    # via dynamic attribute access.
    if _is_model_like(model_or_engine):
        return model_or_engine

    if _is_training_engine_like(model_or_engine):
        model = model_or_engine.get_trained_model()
        if model is None:
            raise ValueError("训练引擎中没有可用的模型")
        return model
    return model_or_engine


def _evaluate_policy_safe(model: _RLModelLike, test_env: _RLEnvLike, n_episodes: int) -> tuple[float, float]:
    """安全的策略评估"""
    # Hard constraint: do not fabricate "0.0,0.0" as a valid evaluation result.
    # If SB3 evaluation is unavailable, fail-fast so upstream can surface a clear
    # error/no_data state instead of silently polluting weights/fitness.
    if not SB3_AVAILABLE:
        raise RuntimeError("stable_baselines3 dependency missing")

    evaluate_policy_fn = cast(Callable[..., object], evaluate_policy)
    result = evaluate_policy_fn(model, test_env, n_eval_episodes=n_episodes)
    # evaluate_policy可能返回不同类型，确保返回tuple[float, float]
    if not (isinstance(result, tuple) and len(result) == 2):
        raise ValueError(f"evaluate_policy returned unexpected type: {type(result)}")

    mean_val = result[0]
    std_val = result[1]

    # 如果是列表，取平均值
    if isinstance(mean_val, list):
        mean_val = float(sum(mean_val) / len(mean_val)) if mean_val else 0.0
    else:
        mean_val = float(mean_val)

    if isinstance(std_val, list):
        std_val = float(sum(std_val) / len(std_val)) if std_val else 0.0
    else:
        std_val = float(std_val)

    return mean_val, std_val


def _collect_episode_data_enhanced(
    model: _RLModelLike,
    env: _RLEnvLike,
    n_episodes: int,
    enhanced_config: dict[str, object],
) -> tuple[pd.DataFrame, list[dict[str, object]]]:
    """收集增强的回合数据"""
    portfolio_values = []
    trades = []
    missing_portfolio_value_count = 0

    try:
        for episode in range(n_episodes):
            obs = _reset_env_safe(env)
            episode_portfolio = []
            episode_trades = []

            done = False
            truncated = False
            step = 0
            max_steps = _safe_int(enhanced_config.get("max_steps_per_episode", 1000), 1000)

            while not (done or truncated) and step < max_steps:
                # 获取动作
                action = _predict_action(model, obs)

                # 执行动作
                obs, reward, done, truncated, info = _step_env_safe(env, action)

                # 记录投资组合数据
                if not isinstance(info, dict) or "portfolio_value" not in info:
                    # Hard constraint: do not fabricate portfolio_value. Missing means
                    # this environment cannot provide replayable trading evidence.
                    missing_portfolio_value_count += 1
                    logger.warning(
                        "env.info missing portfolio_value (episode=%s, step=%s); "
                        "stop collecting episode data (missing_count=%s)",
                        episode,
                        step,
                        missing_portfolio_value_count,
                    )
                    raise RuntimeError("env_info_missing_portfolio_value")
                portfolio_value = info.get("portfolio_value")
                episode_portfolio.append(
                    {
                        "episode": episode,
                        "step": step,
                        "portfolio_value": portfolio_value,
                        "reward": reward,
                        "action": action,
                    },
                )

                # 记录交易数据
                if info.get("trade_executed", False):
                    # Best-effort: only record trades when fields are present; do not
                    # fabricate prices/qty/types.
                    if "price" not in info or "quantity" not in info or "trade_type" not in info:
                        step += 1
                        continue
                    episode_trades.append(
                        {
                            "episode": episode,
                            "step": step,
                            "action": action,
                            "price": info.get("price"),
                            "quantity": info.get("quantity"),
                            "trade_type": info.get("trade_type"),
                        },
                    )

                step += 1

                # 检查是否被截断
                if bool(getattr(env, "truncated", False)):
                    truncated = True

            portfolio_values.extend(episode_portfolio)
            trades.extend(episode_trades)

    except RL_ENHANCED_COLLECTION_EXCEPTIONS as e:
        raise RuntimeError(f"rl_episode_data_collection_failed:{e}") from e

    # 转换为DataFrame
    portfolio_df = pd.DataFrame(portfolio_values) if portfolio_values else pd.DataFrame()

    return portfolio_df, trades


def _calculate_rl_enhanced_metrics(
    portfolio_history: pd.DataFrame,
    trade_history: list[dict[str, object]],
    mean_reward: float,
    std_reward: float,
    enhanced_config: dict[str, object],
    metric_overrides: dict[str, float] | None = None,
) -> PerformanceMetrics:
    """计算增强的RL性能指标

    使用MetricType驱动的分类逻辑，确保指标按类型组织生成
    """
    metric_overrides = metric_overrides or {}
    # 分类初始化指标 - 按MetricType组织

    # RETURN类指标计算
    total_return = 0.0
    annualized_return = 0.0
    cumulative_return = 0.0
    alpha = 0.0

    # RISK类指标计算
    volatility = std_reward
    max_drawdown = 0.0
    var_95 = 0.0
    cvar_95 = 0.0
    downside_deviation = 0.0
    volatility_adaptation = 0.0

    # EFFICIENCY类指标计算
    sharpe_ratio = 0.0
    sortino_ratio = 0.0
    calmar_ratio = 0.0
    information_ratio = 0.0
    trade_efficiency = 0.0
    position_efficiency = 0.0

    # STABILITY类指标计算
    win_rate = 0.0
    profit_factor = 0.0
    stability_score = 0.0
    consistency_score = 0.0

    # BEHAVIORAL类指标计算
    trade_frequency = 0.0
    avg_holding_period = 0.0
    total_trades = len(trade_history)
    winning_trades = 0
    losing_trades = 0
    avg_trade_duration = 0.0
    policy_entropy = 0.0

    # 从投资组合历史计算指标
    if not portfolio_history.empty:
        # RETURN类指标
        initial_value = portfolio_history["portfolio_value"].iloc[0]
        final_value = portfolio_history["portfolio_value"].iloc[-1]
        total_return = (final_value - initial_value) / initial_value

        # 假设年化（简化）
        days = len(portfolio_history)
        annualized_return = ((1 + total_return) ** (252 / days)) - 1 if days > 0 else 0.0
        cumulative_return = total_return
        alpha = annualized_return - 0.02  # 假设无风险利率2%

        # RISK类指标
        returns = portfolio_history["portfolio_value"].pct_change().dropna()
        if len(returns) > 1:
            volatility = float(returns.std() * np.sqrt(252))

            # 计算最大回撤
            cumulative = (1 + returns).cumprod()
            running_max = cumulative.expanding().max()
            drawdown = (cumulative - running_max) / running_max
            max_drawdown = float(drawdown.min())

            # VaR和CVaR
            var_95 = float(returns.quantile(0.05))
            cvar_95 = float(returns[returns <= var_95].mean()) if (returns <= var_95).any() else 0.0

            # 下行偏差
            negative_returns = returns[returns < 0]
            downside_deviation = float(
                negative_returns.std() * np.sqrt(252) if len(negative_returns) > 0 else 0.0
            )

            # EFFICIENCY类指标
            sharpe_ratio = float(
                returns.mean() / returns.std() * np.sqrt(252) if returns.std() > 0 else 0.0
            )
            sortino_ratio = float(
                returns.mean() / downside_deviation * np.sqrt(252)
                if downside_deviation > 0
                else 0.0
            )
            calmar_ratio = annualized_return / abs(max_drawdown) if max_drawdown != 0 else 0.0
            information_ratio = sharpe_ratio  # 简化版本

    # 从交易历史计算BEHAVIORAL和STABILITY指标
    if trade_history:
        profitable_trades = [t for t in trade_history if _safe_float(t.get("profit"), 0.0) > 0]
        loss_trades = [t for t in trade_history if _safe_float(t.get("profit"), 0.0) < 0]

        # STABILITY类指标
        winning_trades = len(profitable_trades)
        losing_trades = len(loss_trades)
        win_rate = winning_trades / len(trade_history)

        if profitable_trades and loss_trades:
            avg_profit = float(np.mean([_safe_float(t.get("profit"), 0.0) for t in profitable_trades]))
            avg_loss = float(np.mean([_safe_float(t.get("profit"), 0.0) for t in loss_trades]))
            profit_factor = abs(avg_profit / avg_loss) if avg_loss != 0 else 0.0

        # BEHAVIORAL类指标
        trade_frequency = len(trade_history) / max(len(portfolio_history), 1) * 252  # 年化交易频率

        if trade_history:
            durations = [_safe_float(t.get("duration"), 1.0) for t in trade_history]
            avg_trade_duration = float(np.mean(durations))
            avg_holding_period = avg_trade_duration

    # RL特定指标
    mean_reward_value = mean_reward
    std_reward_value = std_reward

    # 稳定性评分（基于奖励一致性）
    if std_reward > 0 and mean_reward != 0:
        consistency_score = 1.0 - (std_reward / abs(mean_reward))
        consistency_score = max(0.0, min(1.0, consistency_score))
    else:
        consistency_score = 0.0

    stability_score = consistency_score

    # OVERALL指标
    overall_fitness = (
        sharpe_ratio * 0.3
        + win_rate * 0.2
        + consistency_score * 0.2
        + (1.0 - abs(max_drawdown)) * 0.3
    )

    # 按MetricType分类的日志记录
    logger.debug("RL指标按类型生成完成")
    logger.debug("RETURN类: total_return=%.4f, alpha=%.4f", total_return, alpha)
    logger.debug("RISK类: volatility=%.4f, max_drawdown=%.4f", volatility, max_drawdown)
    logger.debug(
        "EFFICIENCY类: sharpe_ratio=%.4f, calmar_ratio=%.4f",
        sharpe_ratio,
        calmar_ratio,
    )
    logger.debug(
        "STABILITY类: win_rate=%.4f, consistency_score=%.4f",
        win_rate,
        consistency_score,
    )
    logger.debug("OVERALL类: overall_fitness=%.4f", overall_fitness)

    return PerformanceMetrics(
        # RETURN类指标
        total_return=total_return,
        annualized_return=annualized_return,
        cumulative_return=cumulative_return,
        profitability_after_fee=float(metric_overrides.get("profitability_after_fee") or 0.0),
        offline_eval_window_average_return_20d=float(
            metric_overrides.get("offline_eval_window_average_return_20d") or 0.0
        ),
        alpha=alpha,
        # RISK类指标
        volatility=volatility,
        max_drawdown=max_drawdown,
        var_95=var_95,
        cvar_95=cvar_95,
        downside_deviation=downside_deviation,
        volatility_adaptation=volatility_adaptation,
        # EFFICIENCY类指标
        sharpe_ratio=sharpe_ratio,
        sortino_ratio=sortino_ratio,
        calmar_ratio=calmar_ratio,
        information_ratio=information_ratio,
        trade_efficiency=trade_efficiency,
        position_efficiency=position_efficiency,
        mean_reward=mean_reward_value,
        value_loss=0.0,  # RL特定，需要从模型获取
        policy_loss=0.0,  # RL特定，需要从模型获取
        # STABILITY类指标
        win_rate=win_rate,
        profit_factor=profit_factor,
        profitable_month_ratio_20d=float(metric_overrides.get("profitable_month_ratio_20d") or 0.0),
        stability_score=stability_score,
        consistency_score=consistency_score,
        std_reward=std_reward_value,
        # BEHAVIORAL类指标
        trade_frequency=trade_frequency,
        avg_holding_period=avg_holding_period,
        policy_entropy=policy_entropy,
        total_trades=total_trades,
        winning_trades=winning_trades,
        losing_trades=losing_trades,
        avg_trade_duration=avg_trade_duration,
        # DRAWDOWN类指标
        recovery_factor=total_return / abs(max_drawdown) if max_drawdown != 0 else 0.0,
        # CORRELATION类指标
        beta=1.0,  # 简化假设
        tracking_error=volatility,  # 简化版本
        # TIMING类指标
        trend_adaptation=0.0,  # 需要更复杂的计算
        # DIVERSIFICATION类指标
        novelty_score=0.0,
        diversity_score=0.0,
        innovation_index=0.0,
        # LIQUIDITY类指标
        turnover_rate=trade_frequency / 252 if trade_frequency > 0 else 0.0,
        turnover_cost_ratio=float(metric_overrides.get("turnover_cost_ratio") or 0.0),
        # OVERALL类指标
        overall_fitness=overall_fitness,
    )


def _safe_to_dict(df: pd.DataFrame) -> list[dict[str, object]]:
    """安全地将DataFrame转换为字典列表"""
    if df is None or df.empty:
        return []
    try:
        records = df.to_dict("records")
        # 确保返回类型为 list[dict[str, object]]
        return [{str(k): v for k, v in record.items()} for record in records]
    except RL_ENHANCED_DF_TO_DICT_EXCEPTIONS as e:
        logger.warning("DataFrame转换失败: %s", e)
        return []


def _create_fallback_result(
    config: EvaluationConfig,
    model_or_engine: object,
    error_message: str,
) -> EvaluationResult:
    """创建后备评估结果"""
    return EvaluationResult(
        evaluator_type=EvaluatorType.RL_UNIFIED,
        evaluation_mode=config.evaluation_mode,
        success=False,
        error_message=error_message,
        performance_metrics=PerformanceMetrics(),
        portfolio_history=[],
        trade_history=[],
        evaluation_start_time=datetime.datetime.now(),
        evaluation_end_time=datetime.datetime.now(),
        evaluation_duration_seconds=0.0,
        metadata={
            "model_name": getattr(model_or_engine, "model_name", "unknown"),
            "evaluation_type": "rl_enhanced_degraded_failure_result",
        },
    )
