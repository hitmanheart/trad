import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

import numpy as np
import optuna

from strategies.market_env_judge import MarketEnvJudge

logger = logging.getLogger(__name__)


class HyperparameterOptimizer:
    """超参数优化器基类"""

    def __init__(
        self,
        env_creator: Callable[[], any],
        strategy_creator: Callable[[any], any],
        param_space: dict[str, Any],
        market_judge: MarketEnvJudge = None,
        objective_type: str = "sharpe",
    ):
        self.env_creator = env_creator
        self.strategy_creator = strategy_creator
        self.param_space = param_space
        self.market_judge = market_judge
        self.objective_type = objective_type
        self.study = None
        self.optimization_history = []

    def _objective(self, trial: optuna.Trial) -> float:
        """默认目标函数"""
        params = self._sample_params(trial)
        try:
            score = self._evaluate_params(params)
            self._save_trial_history(trial, params, score)
            return score
        except Exception as e:
            logger.error(f"Error evaluating params {params}: {e}")
            return -np.inf

    def _sample_params(self, trial: optuna.Trial) -> dict[str, Any]:
        """从参数空间中采样"""
        params = {}
        for name, config in self.param_space.items():
            if config["type"] == "float":
                params[name] = trial.suggest_float(name, config["low"], config["high"])
            elif config["type"] == "int":
                params[name] = trial.suggest_int(name, config["low"], config["high"])
            elif config["type"] == "categorical":
                params[name] = trial.suggest_categorical(name, config["choices"])
        return params

    def _evaluate_params(self, params: dict[str, Any]) -> float:
        """评估单组参数的表现"""
        env = self.env_creator()
        strategy = self.strategy_creator(env, **params)

        # 假设 env 有一个 run 方法来执行回测
        # 实际需要根据项目结构调整
        if hasattr(env, "run"):
            env.run(strategy)
        else:
            raise NotImplementedError("Evaluation without env.run() is not implemented.")

        # 如果env.run()直接返回性能指标
        if self.objective_type == "sharpe":
            return env.sharpe_ratio
        return env.total_return

    def _save_trial_history(self, trial: optuna.Trial, params: dict[str, Any], score: float):
        """保存单次试验的记录"""
        trial.set_user_attr("params", params)
        self.optimization_history.append(
            {
                "trial_number": trial.number,
                "params": params,
                "score": score,
                "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )

    def optimize(self, n_trials: int, direction: str = "maximize") -> dict[str, Any]:
        """执行超参数优化"""
        self.study = optuna.create_study(direction=direction)
        self.study.optimize(self._objective, n_trials=n_trials, timeout=600)

        logger.info("Optimization finished.")
        logger.info(f"Best trial: {self.study.best_trial.value}")
        logger.info(f"Best params: {self.study.best_trial.params}")

        return self.study.best_trial.params


class MarketAwareHyperparameterOptimizer(HyperparameterOptimizer):
    """
    市场感知的超参数优化器，考虑不同市场状态下的参数表现
    """

    def __init__(
        self,
        env_creator: Callable[[], any],
        strategy_creator: Callable[[any], any],
        param_space: dict,
        market_judge: MarketEnvJudge,
    ):
        super().__init__(env_creator, strategy_creator, param_space, market_judge)
        if market_judge is None:
            raise ValueError("市场感知优化器需要提供 market_judge")

    def _objective(self, trial: optuna.Trial) -> float:
        """
        考虑市场状态的目标函数
        """
        params = self._sample_params(trial)

        try:
            # 获取市场数据（这里需要一个方法从环境中获取）
            # 假设 self.market_judge 有一个 get_market_data 方法
            market_data = self.market_judge.get_market_data()

            # 分析市场环境
            state_probs = self.market_judge.get_state_probabilities(market_data)
            dominant_env = max(state_probs, key=state_probs.get)

            scores = {}
            total_weighted_score = 0.0

            for env_type, prob in state_probs.items():
                if prob == 0:
                    continue

                # 创建并设置特定市场状态的环境
                env = self.env_creator()
                if hasattr(env, "set_market_state"):
                    env.set_market_state(env_type)
                else:
                    logger.warning(
                        f"Env does not support set_market_state. Running with default state for env_type {env_type}"
                    )

                # 评估策略
                score = self._evaluate_params_for_state(env, params)
                scores[env_type] = score
                total_weighted_score += score * prob

            # 记录结果
            self._save_market_aware_trial_history(
                trial, params, scores, total_weighted_score, dominant_env
            )

            return total_weighted_score

        except Exception as e:
            logger.error(f"评估参数失败: {params}, 错误: {e}", exc_info=True)
            return -np.inf if self.study.direction == "maximize" else np.inf

    def _evaluate_params_for_state(self, env: Any, params: dict[str, Any]) -> float:
        """在特定市场状态下评估参数"""
        strategy = self.strategy_creator(env, **params)

        # 同样，假设有 run 方法或标准评估流程
        if hasattr(env, "run"):
            env.run(strategy)
            if self.objective_type == "sharpe":
                return getattr(env, "sharpe_ratio", 0.0)
            return getattr(env, "total_return", 0.0)
        else:
            # 使用标准评估流程
            # 此处简化，实际应传入特定市场状态的数据
            return self._evaluate_params(params)

    def _save_market_aware_trial_history(
        self,
        trial: optuna.Trial,
        params: dict,
        scores: dict,
        weighted_score: float,
        dominant_env: str,
    ):
        """保存市场感知试验的记录"""
        trial.set_user_attr("params", params)
        trial.set_user_attr("scores", scores)
        self.optimization_history.append(
            {
                "trial_number": trial.number,
                "params": params,
                "scores": scores,
                "weighted_score": weighted_score,
                "dominant_env": dominant_env,
                "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
