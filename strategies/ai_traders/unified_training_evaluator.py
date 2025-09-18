"""统一训练评估器

整合BaseEnvTrader的predict方法与news模块的验证逻辑，
提供统一的回测验证和性能评估功能。
"""

import datetime
import logging
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any

import gymnasium as gym
import numpy as np
import pandas as pd
from stable_baselines3.common.evaluation import evaluate_policy

from .model_persistence_manager import ModelPersistenceManager
from .unified_training_engine import UnifiedTrainingEngine

# 配置日志
logger = logging.getLogger(__name__)


class EvaluationMode(Enum):
    """评估模式"""

    BACKTEST = "backtest"  # 回测评估
    FORWARD_TEST = "forward_test"  # 前向测试
    CROSS_VALIDATION = "cross_validation"  # 交叉验证
    MONTE_CARLO = "monte_carlo"  # 蒙特卡洛模拟


class MetricType(Enum):
    """指标类型"""

    RETURN = "return"  # 收益指标
    RISK = "risk"  # 风险指标
    EFFICIENCY = "efficiency"  # 效率指标
    STABILITY = "stability"  # 稳定性指标
    BEHAVIORAL = "behavioral"  # 行为指标


@dataclass
class EvaluationConfig:
    """评估配置"""

    mode: EvaluationMode = EvaluationMode.BACKTEST
    start_date: datetime.datetime = None
    end_date: datetime.datetime = None
    n_episodes: int = 10
    n_folds: int = 5  # 交叉验证折数
    n_simulations: int = 1000  # 蒙特卡洛模拟次数
    confidence_level: float = 0.95
    benchmark_symbol: str = "SPY"  # 基准指数
    risk_free_rate: float = 0.02  # 无风险利率
    enable_detailed_analysis: bool = True
    save_results: bool = True
    results_dir: str = "data_cache/evaluation_results"


@dataclass
class PerformanceMetrics:
    """性能指标"""

    # 收益指标
    total_return: float = 0.0
    annualized_return: float = 0.0
    cumulative_return: float = 0.0

    # 风险指标
    volatility: float = 0.0
    max_drawdown: float = 0.0
    var_95: float = 0.0  # 95% VaR
    cvar_95: float = 0.0  # 95% CVaR

    # 效率指标
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0
    information_ratio: float = 0.0

    # 稳定性指标
    win_rate: float = 0.0
    profit_factor: float = 0.0
    recovery_factor: float = 0.0
    stability_ratio: float = 0.0

    # 行为指标
    trade_frequency: float = 0.0
    avg_holding_period: float = 0.0
    turnover_rate: float = 0.0

    # 相对指标
    alpha: float = 0.0
    beta: float = 0.0
    tracking_error: float = 0.0

    # 其他指标
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    avg_win: float = 0.0
    avg_loss: float = 0.0


@dataclass
class EvaluationResult:
    """评估结果"""

    model_name: str
    evaluation_mode: EvaluationMode
    start_date: datetime.datetime
    end_date: datetime.datetime
    duration_days: int

    # 性能指标
    metrics: PerformanceMetrics

    # 详细数据
    portfolio_history: pd.DataFrame | None = None
    trade_history: list[dict[str, Any]] | None = None
    daily_returns: pd.Series | None = None
    benchmark_returns: pd.Series | None = None

    # 统计信息
    confidence_intervals: dict[str, tuple[float, float]] | None = None
    statistical_tests: dict[str, Any] | None = None

    # 元数据
    evaluation_timestamp: datetime.datetime = None
    evaluation_config: EvaluationConfig | None = None

    def __post_init__(self):
        if self.evaluation_timestamp is None:
            self.evaluation_timestamp = datetime.datetime.now()


class BaseEvaluator(ABC):
    """评估器基类"""

    @abstractmethod
    def evaluate(
        self,
        model_or_engine: Any | UnifiedTrainingEngine,
        test_data: Any,
        config: EvaluationConfig,
    ) -> EvaluationResult:
        """执行评估"""
        pass

    @abstractmethod
    def calculate_metrics(
        self,
        portfolio_history: pd.DataFrame,
        trade_history: list[dict[str, Any]],
        benchmark_data: pd.DataFrame | None = None,
    ) -> PerformanceMetrics:
        """计算性能指标"""
        pass


class RLEvaluator(BaseEvaluator):
    """强化学习模型评估器"""

    def evaluate(
        self,
        model_or_engine: Any | UnifiedTrainingEngine,
        test_env: gym.Env,
        config: EvaluationConfig,
    ) -> EvaluationResult:
        """评估强化学习模型"""
        logger.info(f"开始强化学习模型评估，模式: {config.mode.value}")

        if isinstance(model_or_engine, UnifiedTrainingEngine):
            # 如果是训练引擎，需要先获取模型
            model = model_or_engine.get_trained_model()
            if model is None:
                raise ValueError("训练引擎中没有可用的模型")
        else:
            model = model_or_engine

        # 执行评估
        mean_reward, std_reward = evaluate_policy(
            model, test_env, n_eval_episodes=config.n_episodes
        )

        # 收集详细数据
        portfolio_history, trade_history = self._collect_episode_data(
            model, test_env, config.n_episodes
        )

        # 计算性能指标
        metrics = self.calculate_metrics(portfolio_history, trade_history)

        # 创建评估结果
        # 处理默认时间窗口
        if not config.start_date or not config.end_date:
            try:
                from config.time_window_config import calculate_date_range

                default_start, default_end = calculate_date_range("rl_model_evaluation")
                logger.debug(
                    f"使用配置化时间窗口进行强化学习模型评估: {default_start} - {default_end}"
                )
            except Exception as e:
                # 向后兼容：配置加载失败时使用默认值
                logger.warning(f"时间窗口配置加载失败，使用默认值: {e}")
                default_start = datetime.datetime.now() - datetime.timedelta(days=30)
                default_end = datetime.datetime.now()

        result = EvaluationResult(
            model_name=getattr(model, "model_name", "unknown_rl_model"),
            evaluation_mode=config.mode,
            start_date=config.start_date or default_start,
            end_date=config.end_date or default_end,
            duration_days=(config.end_date - config.start_date).days
            if config.start_date and config.end_date
            else (default_end - default_start).days,
            metrics=metrics,
            portfolio_history=portfolio_history,
            trade_history=trade_history,
            evaluation_config=config,
        )

        logger.info(f"强化学习模型评估完成，平均奖励: {mean_reward:.4f} ± {std_reward:.4f}")
        return result

    def _collect_episode_data(
        self, model: Any, env: gym.Env, n_episodes: int
    ) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
        """收集回合数据"""
        portfolio_values = []
        trades = []

        for episode in range(n_episodes):
            obs, _ = env.reset()
            episode_portfolio = []
            episode_trades = []

            done = False
            step = 0

            while not done:
                action, _ = model.predict(obs, deterministic=True)
                obs, reward, terminated, truncated, info = env.step(action)
                done = terminated or truncated

                # 记录投资组合价值
                portfolio_value = info.get("portfolio_value", 10000)
                episode_portfolio.append(
                    {
                        "episode": episode,
                        "step": step,
                        "portfolio_value": portfolio_value,
                        "reward": reward,
                    }
                )

                # 记录交易
                if info.get("trade_executed", False):
                    episode_trades.append(
                        {
                            "episode": episode,
                            "step": step,
                            "action": action,
                            "price": info.get("current_price", 0),
                            "quantity": info.get("trade_quantity", 0),
                            "profit": info.get("trade_profit", 0),
                        }
                    )

                step += 1

            portfolio_values.extend(episode_portfolio)
            trades.extend(episode_trades)

        # 转换为DataFrame
        portfolio_df = pd.DataFrame(portfolio_values)

        return portfolio_df, trades

    def calculate_metrics(
        self,
        portfolio_history: pd.DataFrame,
        trade_history: list[dict[str, Any]],
        benchmark_data: pd.DataFrame | None = None,
    ) -> PerformanceMetrics:
        """计算强化学习模型的性能指标"""
        if portfolio_history.empty:
            return PerformanceMetrics()

        # 计算收益率
        portfolio_values = portfolio_history["portfolio_value"].values
        returns = np.diff(portfolio_values) / portfolio_values[:-1]

        # 基础指标
        total_return = (portfolio_values[-1] - portfolio_values[0]) / portfolio_values[0]
        volatility = np.std(returns) * np.sqrt(252)  # 年化波动率

        # 最大回撤
        cumulative = np.cumprod(1 + returns)
        running_max = np.maximum.accumulate(cumulative)
        drawdown = (cumulative - running_max) / running_max
        max_drawdown = np.min(drawdown)

        # 夏普比率
        excess_returns = returns - 0.02 / 252  # 假设无风险利率2%
        sharpe_ratio = (
            np.mean(excess_returns) / np.std(returns) * np.sqrt(252) if np.std(returns) > 0 else 0
        )

        # 交易统计
        total_trades = len(trade_history)
        winning_trades = len([t for t in trade_history if t.get("profit", 0) > 0])
        losing_trades = total_trades - winning_trades
        win_rate = winning_trades / total_trades if total_trades > 0 else 0

        profits = [t.get("profit", 0) for t in trade_history if t.get("profit", 0) > 0]
        losses = [t.get("profit", 0) for t in trade_history if t.get("profit", 0) < 0]

        avg_win = np.mean(profits) if profits else 0
        avg_loss = np.mean(losses) if losses else 0

        return PerformanceMetrics(
            total_return=total_return,
            annualized_return=total_return * 252 / len(returns) if len(returns) > 0 else 0,
            volatility=volatility,
            max_drawdown=abs(max_drawdown),
            sharpe_ratio=sharpe_ratio,
            win_rate=win_rate,
            total_trades=total_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            avg_win=avg_win,
            avg_loss=avg_loss,
            profit_factor=abs(avg_win / avg_loss) if avg_loss != 0 else 0,
        )


class SupervisedEvaluator(BaseEvaluator):
    """监督学习模型评估器"""

    def evaluate(
        self,
        model_or_engine: Any | UnifiedTrainingEngine,
        test_data: dict[str, Any],
        config: EvaluationConfig,
    ) -> EvaluationResult:
        """评估监督学习模型"""
        logger.info(f"开始监督学习模型评估，模式: {config.mode.value}")

        if isinstance(model_or_engine, UnifiedTrainingEngine):
            model = model_or_engine.get_trained_model()
            if model is None:
                raise ValueError("训练引擎中没有可用的模型")
        else:
            model = model_or_engine

        X_test = test_data["X"]
        y_test = test_data["y"]

        # 执行预测
        predictions = model.predict(X_test)

        # 计算预测准确性指标
        accuracy_metrics = self._calculate_prediction_accuracy(y_test, predictions)

        # 如果有价格数据，计算交易性能
        portfolio_history = None
        trade_history = []

        if "prices" in test_data:
            portfolio_history, trade_history = self._simulate_trading(
                predictions, test_data["prices"], test_data.get("dates")
            )

        # 计算性能指标
        metrics = self.calculate_metrics(portfolio_history, trade_history)

        # 添加预测准确性指标
        for key, value in accuracy_metrics.items():
            setattr(metrics, key, value)

        # 处理默认时间窗口
        if not config.start_date or not config.end_date:
            try:
                from config.time_window_config import calculate_date_range

                default_start, default_end = calculate_date_range("supervised_model_evaluation")
                logger.debug(
                    f"使用配置化时间窗口进行监督学习模型评估: {default_start} - {default_end}"
                )
            except Exception as e:
                # 向后兼容：配置加载失败时使用默认值
                logger.warning(f"时间窗口配置加载失败，使用默认值: {e}")
                default_start = datetime.datetime.now() - datetime.timedelta(days=30)
                default_end = datetime.datetime.now()

        result = EvaluationResult(
            model_name=getattr(model, "model_name", "unknown_supervised_model"),
            evaluation_mode=config.mode,
            start_date=config.start_date or default_start,
            end_date=config.end_date or default_end,
            duration_days=(config.end_date - config.start_date).days
            if config.start_date and config.end_date
            else (default_end - default_start).days,
            metrics=metrics,
            portfolio_history=portfolio_history,
            trade_history=trade_history,
            evaluation_config=config,
        )

        logger.info("监督学习模型评估完成")
        return result

    def _calculate_prediction_accuracy(
        self, y_true: np.ndarray, y_pred: np.ndarray
    ) -> dict[str, float]:
        """计算预测准确性指标"""
        from sklearn.metrics import (
            accuracy_score,
            f1_score,
            mean_squared_error,
            precision_score,
            r2_score,
            recall_score,
        )

        metrics = {}

        # 判断是分类还是回归任务
        if len(np.unique(y_true)) <= 10:  # 假设类别数<=10为分类任务
            metrics["accuracy"] = accuracy_score(y_true, y_pred)
            metrics["precision"] = precision_score(
                y_true, y_pred, average="weighted", zero_division=0
            )
            metrics["recall"] = recall_score(y_true, y_pred, average="weighted", zero_division=0)
            metrics["f1_score"] = f1_score(y_true, y_pred, average="weighted", zero_division=0)
        else:  # 回归任务
            metrics["mse"] = mean_squared_error(y_true, y_pred)
            metrics["rmse"] = np.sqrt(metrics["mse"])
            metrics["r2_score"] = r2_score(y_true, y_pred)
            metrics["mae"] = np.mean(np.abs(y_true - y_pred))

        return metrics

    def _simulate_trading(
        self, predictions: np.ndarray, prices: np.ndarray, dates: np.ndarray | None = None
    ) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
        """基于预测结果模拟交易"""
        portfolio_value = 10000  # 初始资金
        position = 0  # 当前持仓
        portfolio_history = []
        trade_history = []

        for i, (pred, price) in enumerate(zip(predictions, prices, strict=False)):
            date = dates[i] if dates is not None else i

            # 简单的交易策略：预测上涨买入，预测下跌卖出
            if pred > 0.5 and position <= 0:  # 买入信号
                shares = portfolio_value // price
                if shares > 0:
                    position += shares
                    portfolio_value -= shares * price
                    trade_history.append(
                        {
                            "date": date,
                            "action": "buy",
                            "price": price,
                            "shares": shares,
                            "portfolio_value": portfolio_value + position * price,
                        }
                    )

            elif pred < 0.5 and position > 0:  # 卖出信号
                portfolio_value += position * price
                trade_history.append(
                    {
                        "date": date,
                        "action": "sell",
                        "price": price,
                        "shares": position,
                        "portfolio_value": portfolio_value,
                    }
                )
                position = 0

            # 记录投资组合价值
            current_value = portfolio_value + position * price
            portfolio_history.append(
                {
                    "date": date,
                    "portfolio_value": current_value,
                    "cash": portfolio_value,
                    "position": position,
                    "price": price,
                }
            )

        portfolio_df = pd.DataFrame(portfolio_history)
        return portfolio_df, trade_history

    def calculate_metrics(
        self,
        portfolio_history: pd.DataFrame,
        trade_history: list[dict[str, Any]],
        benchmark_data: pd.DataFrame | None = None,
    ) -> PerformanceMetrics:
        """计算监督学习模型的性能指标"""
        if portfolio_history is None or portfolio_history.empty:
            return PerformanceMetrics()

        # 计算收益率
        portfolio_values = portfolio_history["portfolio_value"].values
        returns = np.diff(portfolio_values) / portfolio_values[:-1]

        # 基础指标
        total_return = (portfolio_values[-1] - portfolio_values[0]) / portfolio_values[0]
        volatility = np.std(returns) * np.sqrt(252)

        # 最大回撤
        cumulative = np.cumprod(1 + returns)
        running_max = np.maximum.accumulate(cumulative)
        drawdown = (cumulative - running_max) / running_max
        max_drawdown = np.min(drawdown)

        # 夏普比率
        excess_returns = returns - 0.02 / 252
        sharpe_ratio = (
            np.mean(excess_returns) / np.std(returns) * np.sqrt(252) if np.std(returns) > 0 else 0
        )

        # 交易统计
        total_trades = len(trade_history)
        buy_trades = [t for t in trade_history if t.get("action") == "buy"]
        sell_trades = [t for t in trade_history if t.get("action") == "sell"]

        # 计算每笔交易的盈亏
        profits = []
        for i in range(min(len(buy_trades), len(sell_trades))):
            buy_price = buy_trades[i]["price"]
            sell_price = sell_trades[i]["price"]
            shares = buy_trades[i]["shares"]
            profit = (sell_price - buy_price) * shares
            profits.append(profit)

        winning_trades = len([p for p in profits if p > 0])
        losing_trades = len([p for p in profits if p < 0])
        win_rate = winning_trades / len(profits) if profits else 0

        avg_win = np.mean([p for p in profits if p > 0]) if winning_trades > 0 else 0
        avg_loss = np.mean([p for p in profits if p < 0]) if losing_trades > 0 else 0

        return PerformanceMetrics(
            total_return=total_return,
            annualized_return=total_return * 252 / len(returns) if len(returns) > 0 else 0,
            volatility=volatility,
            max_drawdown=abs(max_drawdown),
            sharpe_ratio=sharpe_ratio,
            win_rate=win_rate,
            total_trades=total_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            avg_win=avg_win,
            avg_loss=avg_loss,
            profit_factor=abs(avg_win / avg_loss) if avg_loss != 0 else 0,
        )


class UnifiedTrainingEvaluator:
    """统一训练评估器

    整合不同类型模型的评估逻辑，提供统一的评估接口。
    """

    def __init__(self):
        self.rl_evaluator = RLEvaluator()
        self.supervised_evaluator = SupervisedEvaluator()
        self.model_manager = ModelPersistenceManager()

        # 评估结果缓存
        self.evaluation_cache: dict[str, EvaluationResult] = {}

        logger.info("统一训练评估器初始化完成")

    def evaluate(
        self,
        model_or_engine: Any | UnifiedTrainingEngine,
        test_data: Any,
        config: EvaluationConfig,
        model_type: str = "auto",
    ) -> EvaluationResult:
        """统一评估接口

        Args:
            model_or_engine: 模型或训练引擎
            test_data: 测试数据
            config: 评估配置
            model_type: 模型类型 ("rl", "supervised", "auto")

        Returns:
            EvaluationResult: 评估结果
        """
        # 自动检测模型类型
        if model_type == "auto":
            model_type = self._detect_model_type(model_or_engine, test_data)

        logger.info(f"开始统一评估，模型类型: {model_type}，评估模式: {config.mode.value}")

        # 根据模型类型选择评估器
        if model_type == "rl":
            result = self.rl_evaluator.evaluate(model_or_engine, test_data, config)
        elif model_type == "supervised":
            result = self.supervised_evaluator.evaluate(model_or_engine, test_data, config)
        else:
            raise ValueError(f"不支持的模型类型: {model_type}")

        # 缓存结果
        cache_key = (
            f"{result.model_name}_{config.mode.value}_{result.evaluation_timestamp.isoformat()}"
        )
        self.evaluation_cache[cache_key] = result

        # 保存结果
        if config.save_results:
            self._save_evaluation_result(result, config)

        logger.info(
            f"评估完成，总收益: {result.metrics.total_return:.4f}，"
            f"夏普比率: {result.metrics.sharpe_ratio:.4f}"
        )
        return result

    def _detect_model_type(self, model_or_engine: Any, test_data: Any) -> str:
        """自动检测模型类型"""
        # 检查是否是gym环境（强化学习）
        if hasattr(test_data, "reset") and hasattr(test_data, "step"):
            return "rl"

        # 检查是否是监督学习数据格式
        if isinstance(test_data, dict) and "X" in test_data and "y" in test_data:
            return "supervised"

        # 检查模型类型
        if hasattr(model_or_engine, "predict") and hasattr(model_or_engine, "learn"):
            return "rl"  # stable-baselines3模型

        # 默认为监督学习
        return "supervised"

    def _save_evaluation_result(self, result: EvaluationResult, config: EvaluationConfig):
        """保存评估结果"""
        import json
        import os

        # 确保结果目录存在
        os.makedirs(config.results_dir, exist_ok=True)

        # 生成文件名
        timestamp = result.evaluation_timestamp.strftime("%Y%m%d_%H%M%S")
        filename = f"{result.model_name}_{config.mode.value}_{timestamp}.json"
        filepath = os.path.join(config.results_dir, filename)

        # 准备保存数据
        save_data = {
            "model_name": result.model_name,
            "evaluation_mode": result.evaluation_mode.value,
            "start_date": result.start_date.isoformat(),
            "end_date": result.end_date.isoformat(),
            "duration_days": result.duration_days,
            "metrics": asdict(result.metrics),
            "evaluation_timestamp": result.evaluation_timestamp.isoformat(),
            "config": asdict(config) if config else None,
        }

        # 保存详细数据（如果不太大）
        if result.portfolio_history is not None and len(result.portfolio_history) < 10000:
            save_data["portfolio_history"] = result.portfolio_history.to_dict("records")

        if result.trade_history and len(result.trade_history) < 1000:
            save_data["trade_history"] = result.trade_history

        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(save_data, f, ensure_ascii=False, indent=2)
            logger.info(f"评估结果已保存到: {filepath}")
        except Exception as e:
            logger.error(f"保存评估结果失败: {e}")

    def compare_models(
        self,
        models: list[tuple[str, Any]],  # (model_name, model)
        test_data: Any,
        config: EvaluationConfig,
    ) -> dict[str, EvaluationResult]:
        """比较多个模型的性能"""
        results = {}

        for model_name, model in models:
            logger.info(f"评估模型: {model_name}")
            try:
                result = self.evaluate(model, test_data, config)
                result.model_name = model_name  # 确保使用指定的名称
                results[model_name] = result
            except Exception as e:
                logger.error(f"评估模型 {model_name} 失败: {e}")
                # 创建失败结果
                results[model_name] = EvaluationResult(
                    model_name=model_name,
                    evaluation_mode=config.mode,
                    start_date=config.start_date or datetime.datetime.now(),
                    end_date=config.end_date or datetime.datetime.now(),
                    duration_days=0,
                    metrics=PerformanceMetrics(),
                )

        return results

    def get_evaluation_summary(self, results: dict[str, EvaluationResult]) -> pd.DataFrame:
        """获取评估结果摘要"""
        summary_data = []

        for model_name, result in results.items():
            summary_data.append(
                {
                    "model_name": model_name,
                    "total_return": result.metrics.total_return,
                    "annualized_return": result.metrics.annualized_return,
                    "volatility": result.metrics.volatility,
                    "sharpe_ratio": result.metrics.sharpe_ratio,
                    "max_drawdown": result.metrics.max_drawdown,
                    "win_rate": result.metrics.win_rate,
                    "total_trades": result.metrics.total_trades,
                    "evaluation_mode": result.evaluation_mode.value,
                    "duration_days": result.duration_days,
                }
            )

        return pd.DataFrame(summary_data)

    def get_cached_results(self, model_name: str = None) -> dict[str, EvaluationResult]:
        """获取缓存的评估结果"""
        if model_name:
            return {k: v for k, v in self.evaluation_cache.items() if model_name in k}
        return self.evaluation_cache.copy()

    def clear_cache(self):
        """清空评估结果缓存"""
        self.evaluation_cache.clear()
        logger.info("评估结果缓存已清空")
