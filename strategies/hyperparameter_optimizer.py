#!/usr/bin/env python3
"""
超参数优化器模块
"""

import logging
from collections.abc import Callable
from typing import Any

import numpy as np
import optuna
from optuna.pruners import MedianPruner
from optuna.samplers import TPESampler

logger = logging.getLogger(__name__)


class HyperparameterOptimizer:
    """超参数优化器类"""

    def __init__(
        self,
        strategy_creator: Callable,
        env_creator: Callable | None = None,
        n_trials: int = 100,
        n_jobs: int = 1,
        timeout: int | None = None,
        sampler: optuna.samplers.BaseSampler | None = None,
        pruner: optuna.pruners.BasePruner | None = None,
    ):
        """
        初始化超参数优化器

        Args:
            strategy_creator: 策略创建函数
            env_creator: 环境创建函数
            n_trials: 试验次数
            n_jobs: 并行作业数
            timeout: 超时时间
            sampler: 采样器
            pruner: 剪枝器
        """
        self.strategy_creator = strategy_creator
        self.env_creator = env_creator
        self.n_trials = n_trials
        self.n_jobs = n_jobs
        self.timeout = timeout

        # 设置默认采样器和剪枝器
        self.sampler = sampler or TPESampler(seed=42)
        self.pruner = pruner or MedianPruner(n_startup_trials=5, n_warmup_steps=10)

        # 优化历史
        self.study = None
        self.best_params = None
        self.best_value = None

    def suggest_parameters(self, trial: optuna.Trial) -> dict[str, Any]:
        """
        建议参数配置

        Args:
            trial: Optuna试验对象

        Returns:
            参数字典
        """
        # 这里定义参数搜索空间
        # 具体参数需要根据策略类型调整
        params = {
            "learning_rate": trial.suggest_float("learning_rate", 1e-5, 1e-1, log=True),
            "batch_size": trial.suggest_categorical("batch_size", [16, 32, 64, 128]),
            "hidden_size": trial.suggest_int("hidden_size", 32, 512),
            "dropout_rate": trial.suggest_float("dropout_rate", 0.0, 0.5),
            "lookback_window": trial.suggest_int("lookback_window", 10, 100),
            "risk_threshold": trial.suggest_float("risk_threshold", 0.01, 0.1),
        }

        return params

    def objective(self, trial: optuna.Trial) -> float:
        """
        优化目标函数

        Args:
            trial: Optuna试验对象

        Returns:
            目标值（需要最大化的指标）
        """
        try:
            # 获取建议的参数
            params = self.suggest_parameters(trial)

            # 评估参数
            if self.env_creator:
                performance = self._evaluate_with_env(params)
            else:
                performance = self._evaluate_without_env(params)

            # 返回需要最大化的指标
            return performance.get("sharpe_ratio", 0.0)

        except Exception as e:
            logger.error(f"评估参数时发生错误: {e}")
            return -np.inf

    def _evaluate_with_env(self, params: dict[str, Any]) -> dict[str, float]:
        """使用传统env_creator模式评估参数"""
        try:
            env = self.env_creator()
            strategy = self.strategy_creator(env, **params)

            # 假设 env 有一个 run 方法来执行回测
            # 实际需要根据项目结构调整
            if hasattr(env, "run"):
                env.run(strategy)
            else:
                raise NotImplementedError("Evaluation without env.run() is not implemented.")

            # 如果env.run()直接返回性能指标
            if hasattr(env, "get_performance_metrics"):
                return env.get_performance_metrics()
            else:
                # 默认返回基础指标
                return {
                    "total_return": 0.0,
                    "sharpe_ratio": 0.0,
                    "max_drawdown": 0.0,
                    "volatility": 0.0,
                }

        except Exception as e:
            logger.error(f"使用env_creator评估参数时发生错误: {e}")
            return {"sharpe_ratio": -np.inf}

    def _evaluate_without_env(self, params: dict[str, Any]) -> dict[str, float]:
        """不使用env_creator的评估模式"""
        try:
            # 直接创建策略并评估
            # strategy = self.strategy_creator(**params)  # 移除未使用的变量

            # 这里需要实现具体的评估逻辑
            # 可能需要加载历史数据进行回测

            # 临时返回随机值用于测试
            return {
                "total_return": np.random.normal(0.1, 0.05),
                "sharpe_ratio": np.random.normal(1.0, 0.3),
                "max_drawdown": np.random.uniform(0.05, 0.2),
                "volatility": np.random.uniform(0.1, 0.3),
            }

        except Exception as e:
            logger.error(f"评估参数时发生错误: {e}")
            return {"sharpe_ratio": -np.inf}

    def optimize(self, study_name: str = "hyperparameter_optimization") -> dict[str, Any]:
        """
        执行超参数优化

        Args:
            study_name: 研究名称

        Returns:
            最佳参数和结果
        """
        logger.info(f"开始超参数优化，试验次数: {self.n_trials}")

        # 创建研究
        self.study = optuna.create_study(
            direction="maximize", sampler=self.sampler, pruner=self.pruner, study_name=study_name
        )

        # 执行优化
        self.study.optimize(
            self.objective,
            n_trials=self.n_trials,
            n_jobs=self.n_jobs,
            timeout=self.timeout,
            show_progress_bar=True,
        )

        # 保存最佳结果
        self.best_params = self.study.best_params
        self.best_value = self.study.best_value

        logger.info(f"优化完成，最佳Sharpe比率: {self.best_value:.4f}")
        logger.info(f"最佳参数: {self.best_params}")

        return {
            "best_params": self.best_params,
            "best_value": self.best_value,
            "n_trials": len(self.study.trials),
            "study": self.study,
        }

    def get_optimization_history(self) -> list[dict[str, Any]]:
        """
        获取优化历史

        Returns:
            优化历史列表
        """
        if not self.study:
            return []

        history = []
        for trial in self.study.trials:
            history.append(
                {
                    "trial_number": trial.number,
                    "value": trial.value,
                    "params": trial.params,
                    "state": trial.state.name,
                    "datetime_start": trial.datetime_start,
                    "datetime_complete": trial.datetime_complete,
                }
            )

        return history

    def get_parameter_importance(self) -> dict[str, float]:
        """
        获取参数重要性

        Returns:
            参数重要性字典
        """
        if not self.study:
            return {}

        try:
            importance = optuna.importance.get_param_importances(self.study)
            return importance
        except Exception as e:
            logger.error(f"计算参数重要性时发生错误: {e}")
            return {}

    def save_study(self, filepath: str):
        """
        保存研究结果

        Args:
            filepath: 保存路径
        """
        if not self.study:
            logger.warning("没有可保存的研究结果")
            return

        try:
            import pickle

            with open(filepath, "wb") as f:
                pickle.dump(self.study, f)
            logger.info(f"研究结果已保存到: {filepath}")
        except Exception as e:
            logger.error(f"保存研究结果时发生错误: {e}")

    def load_study(self, filepath: str):
        """
        加载研究结果

        Args:
            filepath: 文件路径
        """
        try:
            import pickle

            with open(filepath, "rb") as f:
                self.study = pickle.load(f)

            if self.study.best_trial:
                self.best_params = self.study.best_params
                self.best_value = self.study.best_value

            logger.info(f"研究结果已从 {filepath} 加载")
        except Exception as e:
            logger.error(f"加载研究结果时发生错误: {e}")


def create_default_optimizer(
    strategy_creator: Callable, env_creator: Callable | None = None, **kwargs
) -> HyperparameterOptimizer:
    """
    创建默认的超参数优化器

    Args:
        strategy_creator: 策略创建函数
        env_creator: 环境创建函数
        **kwargs: 其他参数

    Returns:
        超参数优化器实例
    """
    return HyperparameterOptimizer(
        strategy_creator=strategy_creator,
        env_creator=env_creator,
        n_trials=kwargs.get("n_trials", 50),
        n_jobs=kwargs.get("n_jobs", 1),
        timeout=kwargs.get("timeout", 3600),  # 1小时超时
    )
