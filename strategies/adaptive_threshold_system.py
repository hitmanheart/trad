from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd

from sklearn.linear_model import Ridge
from sklearn.metrics import mean_squared_error
from sklearn.model_selection import train_test_split

from strategies.hyperparameter_optimizer import HyperparameterOptimizer
from strategies.market_env_judge import MarketEnvJudge
from utils.log_config import get_logger

# 配置日志
logger = get_logger("AdaptiveThresholdSystem")


class AdaptiveThresholdSystem:
    """
    轻量ML自适应阈值系统
    结合市场环境判断和机器学习模型，动态调整风险阈值
    """

    def __init__(self, config: Optional[Dict] = None):
        """
        初始化自适应阈值系统
        :param config: 配置字典
        """
        self.config = config or {
            "model_type": "ridge",
            "train_ratio": 0.8,
            "hyperopt_trials": 50,
            "update_frequency": 20,  # 每20个交易日更新一次模型
        }

        # 初始化组件
        self.market_judge = MarketEnvJudge()
        self.model = self._initialize_model()
        self.optimizer = None
        self.trained_market_states = set()
        self.update_count = 0

        # 阈值缓存 - 按市场状态分类
        self.threshold_cache = {"trend_up": {}, "trend_down": {}, "volatile": {}, "range_bound": {}, "unknown": {}}

        logger.info("AdaptiveThresholdSystem initialized")
        logger.info(f"Configuration: {self.config}")

    def _initialize_model(self):
        """
        初始化阈值预测模型
        """
        if self.config["model_type"] == "ridge":
            return Ridge(alpha=1.0)
        else:
            # 可扩展其他模型类型
            logger.warning(f"Unsupported model type: {self.config['model_type']}, using Ridge instead")
            return Ridge(alpha=1.0)

    def setup_optimizer(self, param_space: Dict):
        """
        设置超参数优化器
        :param param_space: 参数空间
        """

        def env_creator():
            # 创建模拟环境用于超参数优化
            class MockEnv:
                def __init__(self):
                    self.market_data = pd.DataFrame(
                        np.random.randn(100, 5), columns=["open", "high", "low", "close", "volume"]
                    )
                    # 增加环境步数计数，避免无限循环
                    self.step_count = 0  # 已执行的步数
                    self.max_steps = 10  # 每个episode的最大步数

                def get_market_data(self):
                    return self.market_data

                def reset(self):
                    # 重置步数计数，并返回一个观测向量
                    self.step_count = 0
                    return np.random.randn(10)

                def step(self, action):
                    # 递增步数，达到最大步数后结束episode
                    self.step_count += 1
                    done = self.step_count >= self.max_steps
                    # 返回下一个观测、即时奖励、是否结束以及info
                    return np.random.randn(10), np.random.randn(), done, {}

            return MockEnv()

        def strategy_creator(params):
            # 创建模拟策略用于超参数优化
            class MockStrategy:
                def __init__(self, params):
                    self.params = params

                def make_decision(self, obs):
                    return np.random.choice([0, 1], p=[0.5, 0.5])

            return MockStrategy(params)

        # 初始化优化器
        self.optimizer = HyperparameterOptimizer(
            env_creator=env_creator,
            strategy_creator=strategy_creator,
            param_space=param_space,
            market_judge=self.market_judge,
        )

        # 设置优化配置
        self.optimizer.setup_hyperparameter_optimization(
            objective_type="sharpe", direction="maximize", pruner_type="asha", sampler_type="tpe", market_adaptive=True
        )

        logger.info("Hyperparameter optimizer setup complete")

    def optimize_hyperparameters(self, n_trials: Optional[int] = None):
        """
        优化模型超参数
        :param n_trials: 试验次数
        """
        if not self.optimizer:
            logger.error("Optimizer not setup. Call setup_optimizer first.")
            return None

        n_trials = n_trials or self.config["hyperopt_trials"]
        logger.info(f"Starting hyperparameter optimization with {n_trials} trials")

        # 运行优化
        self.optimizer.study.optimize(self.optimizer.objective, n_trials=n_trials)

        # 获取最佳参数
        best_params = self.optimizer.study.best_params
        best_score = self.optimizer.study.best_value

        logger.info(f"Hyperparameter optimization complete. Best score: {best_score:.4f}")
        logger.info(f"Best parameters: {best_params}")

        # 更新模型参数
        if hasattr(self.model, "set_params"):
            try:
                self.model.set_params(**best_params)
                logger.info("Model parameters updated with best hyperparameters")
            except Exception as e:
                logger.error(f"Failed to update model parameters: {e}")

        return best_params

    def train_model(self, market_data: pd.DataFrame, risk_metrics: pd.DataFrame, threshold_data: pd.DataFrame):
        """
        训练自适应阈值模型
        :param market_data: 市场数据
        :param risk_metrics: 风险指标数据
        :param threshold_data: 阈值数据
        """
        try:
            # 合并数据
            merged_data = pd.merge(market_data, risk_metrics, on="trade_date", how="inner")
            merged_data = pd.merge(merged_data, threshold_data, on="trade_date", how="inner")

            # 判断每个交易日的市场状态
            market_states = []
            for _, row in merged_data.iterrows():
                # 提取当日市场数据
                daily_market_data = pd.DataFrame([row])
                # 判断市场状态
                state, _, _ = self.market_judge.judge_market_state(daily_market_data)
                market_states.append(state)

            merged_data["market_state"] = market_states
            self.trained_market_states = set(market_states)

            logger.info(f"Market states identified: {self.trained_market_states}")

            # 按市场状态分组训练模型
            for state in self.trained_market_states:
                state_data = merged_data[merged_data["market_state"] == state]
                if len(state_data) < 10:
                    logger.warning(f"Not enough data for state {state}, skipping")
                    continue

                # 准备特征和目标
                X = state_data.drop(["trade_date", "market_state", "target_threshold"], axis=1)
                y = state_data["target_threshold"]

                # 划分训练集和测试集
                X_train, X_test, y_train, y_test = train_test_split(
                    X, y, train_size=self.config["train_ratio"], random_state=42
                )

                # 训练模型
                model = self._initialize_model()
                model.fit(X_train, y_train)

                # 评估模型
                y_pred = model.predict(X_test)
                mse = mean_squared_error(y_test, y_pred)
                logger.info(f"Model for state {state} - MSE: {mse:.4f}")

                # 保存模型和特征列
                self.threshold_cache[state] = {"model": model, "feature_columns": X.columns.tolist()}

            self.update_count += 1
            logger.info("Adaptive threshold models trained successfully")
            return True

        except Exception as e:
            logger.error(f"Failed to train adaptive threshold models: {e}")
            return False

    def get_adaptive_threshold(self, market_data: pd.DataFrame, risk_metrics: pd.DataFrame) -> Tuple[float, Dict]:
        """
        获取自适应阈值
        :param market_data: 当前市场数据
        :param risk_metrics: 当前风险指标
        :return: 自适应阈值和详细信息
        """
        try:
            # 判断当前市场状态
            market_state, confidence, state_probs = self.market_judge.judge_market_state(market_data)
            logger.info(f"Current market state: {market_state} (confidence: {confidence:.2f})")

            # 检查是否有对应状态的模型
            if market_state not in self.threshold_cache or "model" not in self.threshold_cache[market_state]:
                logger.warning(f"No model found for market state {market_state}, using default threshold")
                return 0.05, {
                    "market_state": market_state,
                    "confidence": confidence,
                    "state_probs": state_probs,
                    "source": "default",
                }

            # 准备输入特征
            model_data = pd.merge(market_data, risk_metrics, on="trade_date", how="inner")
            feature_columns = self.threshold_cache[market_state]["feature_columns"]
            X = model_data[feature_columns].fillna(0)

            # 预测阈值
            model = self.threshold_cache[market_state]["model"]
            threshold = model.predict(X)[0]

            # 确保阈值在合理范围内
            threshold = max(0.01, min(0.2, threshold))

            logger.info(f"Predicted threshold: {threshold:.4f} for market state {market_state}")

            return threshold, {
                "market_state": market_state,
                "confidence": confidence,
                "state_probs": state_probs,
                "source": "model",
                "model_type": self.config["model_type"],
            }

        except Exception as e:
            logger.error(f"Failed to get adaptive threshold: {e}")
            return 0.05, {
                "market_state": "unknown",
                "confidence": 0.5,
                "state_probs": {"unknown": 1.0},
                "source": "error",
                "error": str(e),
            }

    def update_models_if_needed(
        self, market_data: pd.DataFrame, risk_metrics: pd.DataFrame, threshold_data: pd.DataFrame
    ):
        """
        根据更新频率判断是否需要更新模型
        :param market_data: 市场数据
        :param risk_metrics: 风险指标
        :param threshold_data: 阈值数据
        """
        if self.update_count >= self.config["update_frequency"]:
            logger.info("Update frequency reached, retraining models...")
            self.train_model(market_data, risk_metrics, threshold_data)
        else:
            logger.info(
                f"No update needed. Current count: {self.update_count}/{self.config['update_frequency']}"
            )


if __name__ == "__main__":
    # 示例运行
    dates = pd.date_range(start="2023-01-01", end="2023-12-31", freq="B")
    n_days = len(dates)

    market_data = pd.DataFrame(
        {
            "trade_date": dates,
            "open": np.random.rand(n_days) * 100 + 1000,
            "high": np.random.rand(n_days) * 100 + 1050,
            "low": np.random.rand(n_days) * 100 + 950,
            "close": np.random.rand(n_days) * 100 + 1000,
            "volume": np.random.rand(n_days) * 1000000 + 500000,
        }
    )

    risk_metrics = pd.DataFrame(
        {
            "trade_date": dates,
            "volatility": np.random.rand(n_days) * 0.05 + 0.01,
            "skewness": np.random.rand(n_days) * 2 - 1,
            "kurtosis": np.random.rand(n_days) * 3 + 2,
            "var_95": np.random.rand(n_days) * 0.03 + 0.01,
        }
    )

    threshold_data = pd.DataFrame({"trade_date": dates, "target_threshold": np.random.rand(n_days) * 0.1 + 0.02})

    config = {"model_type": "ridge", "train_ratio": 0.7, "hyperopt_trials": 30, "update_frequency": 10}
    system = AdaptiveThresholdSystem(config)

    param_space = {
        "alpha": {"type": "float", "low": 0.1, "high": 10.0},
        "fit_intercept": {"type": "categorical", "choices": [True, False]},
    }
    system.setup_optimizer(param_space)

    # 运行示例优化与训练
    system.optimize_hyperparameters(20)

    system.train_model(market_data, risk_metrics, threshold_data)

    current_market_data = market_data.tail(1)
    current_risk_metrics = risk_metrics.tail(1)
    threshold, info = system.get_adaptive_threshold(current_market_data, current_risk_metrics)

    print(f"Current threshold: {threshold:.4f}")
    print(f"Threshold info: {info}")
