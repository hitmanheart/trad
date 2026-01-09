import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_squared_error
from sklearn.model_selection import train_test_split

from strategies.hyperparameter_optimizer import HyperparameterOptimizer
from zinfra.logging.log_config import get_logger
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService

from .base_trader import BaseTrader

logger = get_logger(__name__)


class AdaptiveThresholdSystem:
    """轻量ML自适应阈值系统
    结合市场环境判断和机器学习模型，动态调整风险阈值
    """

    def __init__(
        self,
        market_judge: MarketEnvJudgeService,
        config: dict | None = None,
        backtest_engine=None,
        evaluator=None,
    ):
        """初始化自适应阈值系统
        :param market_judge: 市场环境判断器
        :param config: 配置字典
        :param backtest_engine: 回测引擎实例，用于HPO
        :param evaluator: 评估器实例，用于HPO
        """
        self.config = config or {
            "model_type": "ridge",
            "train_ratio": 0.8,
            "hyperopt_trials": 50,
            "update_frequency": 20,  # 每20个交易日更新一次模型
        }

        self.market_judge = market_judge
        self.model = self._initialize_model()
        self.optimizer = None
        self.trained_market_states = set()
        self.update_count = 0
        self.backtest_engine = backtest_engine
        self.evaluator = evaluator
        self.param_space = None

        self.threshold_cache = {
            "trend_up": {},
            "trend_down": {},
            "volatile": {},
            "range_bound": {},
            "unknown": {},
        }
        logger.info(f"Configuration: {self.config}")

    def _initialize_model(self):
        """初始化阈值预测模型"""
        if self.config["model_type"] == "ridge":
            return Ridge(alpha=1.0)
        logger.warning(
            f"Unsupported model type: {self.config['model_type']}. Defaulting to Ridge.",
        )
        return Ridge(alpha=1.0)

    def setup_optimizer(self, param_space: dict, results_path: str):
        """设置超参数优化器
        :param param_space: 参数空间
        :param results_path: HPO 结果的保存路径
        """
        if not self.backtest_engine or not self.evaluator:
            logger.error("BacktestEngine and SSOTEvaluator must be provided for HPO.")
            self.optimizer = None
            return

        self.param_space = param_space
        self.optimizer = HyperparameterOptimizer(
            strategy_creator=self._create_mock_trader,
            param_space=self.param_space,
            evaluator=self.evaluator,
            backtest_engine=self.backtest_engine,
            results_path=results_path,
        )
        logger.info("Hyperparameter optimizer setup complete")

    def _create_mock_trader(self, params: dict) -> BaseTrader:
        """创建一个用于优化的模拟交易器"""
        class MockTrader(BaseTrader):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.params = params

            def generate_trading_signals(self, data):
                signals = pd.DataFrame(index=data.index)
                if "close" not in data.columns:
                    raise ValueError(
                        "close column is required for deterministic mock trader"
                    )
                rets = data["close"].pct_change().fillna(0.0)
                signals["signal"] = np.where(
                    rets > 0,
                    1,
                    np.where(rets < 0, -1, 0),
                )
                signals["target_position"] = signals["signal"].astype(float)
                return signals

        return MockTrader(**self.config.get("trader_config", {}))

    def run_hyperparameter_optimization(self, data: pd.DataFrame, n_trials: int) -> dict | None:
        """运行超参数优化
        :param data: 训练数据
        :param n_trials: 优化试验次数
        :return: 最佳参数
        """
        if self.optimizer is None:
            logger.error("Optimizer not set up. Call setup_optimizer first.")
            return None

        logger.info(f"Starting hyperparameter optimization with {n_trials} trials...")
        best_params, study = self.optimizer.run_optimization(data=data, n_trials=n_trials)

        if best_params:
            logger.info(f"Hyperparameter optimization finished. Best params: {best_params}")
        else:
            logger.warning("Hyperparameter optimization did not find best parameters.")

        return best_params

    def train_model(
        self,
        market_data: pd.DataFrame,
        risk_metrics: pd.DataFrame,
        threshold_data: pd.DataFrame,
    ) -> bool:
        """训练自适应阈值模型
        :param market_data: 市场数据
        :param risk_metrics: 风险指标
        :param threshold_data: 阈值数据
        """
        try:
            merged_data = pd.concat([market_data, risk_metrics, threshold_data], axis=1).dropna()

            market_states = []
            for i in range(len(merged_data)):
                daily_data = merged_data.iloc[i : i + 1]
                state_result = self.market_judge.judge_market_state(daily_data)
                state = state_result.environment.value
                market_states.append(state)

            merged_data["market_state"] = market_states
            self.trained_market_states = set(market_states)
            logger.info(f"Market states identified: {self.trained_market_states}")

            for state in self.trained_market_states:
                state_data = merged_data[merged_data["market_state"] == state]
                if len(state_data) < 20:
                    logger.warning(
                        f"Not enough data for state {state} "
                        f"(found {len(state_data)} samples), skipping training.",
                    )
                    continue

                features = [col for col in risk_metrics.columns if col in state_data.columns]
                target = "threshold"  # Assuming 'threshold' is the column name in threshold_data

                if target not in state_data.columns:
                    logger.error(f"Target column '{target}' not found in data for state {state}.")
                    continue

                X = state_data[features]
                y = state_data[target]

                X_train, X_test, y_train, y_test = train_test_split(
                    X,
                    y,
                    test_size=1 - self.config["train_ratio"],
                    random_state=42,
                )

                model = self._initialize_model()
                model.fit(X_train, y_train)

                y_pred = model.predict(X_test)
                mse = mean_squared_error(y_test, y_pred)
                logger.info(f"Model for state '{state}' trained. MSE: {mse:.4f}")

                self.threshold_cache[state]["model"] = model
                self.threshold_cache[state]["features"] = features

            self.update_count = 0
            return True

        except Exception as e:
            logger.error(f"Failed to train adaptive threshold models: {e}", exc_info=True)
            return False

    def get_adaptive_threshold(
        self,
        market_data: pd.DataFrame,
        risk_metrics: pd.DataFrame,
    ) -> tuple[float, dict]:
        """获取自适应阈值
        :param market_data: 当前市场数据
        :param risk_metrics: 当前风险指标
        :return: 自适应阈值和详细信息
        """
        try:
            market_state_result = self.market_judge.judge_market_state(market_data)
            market_state = market_state_result.environment.value
            confidence = market_state_result.confidence
            state_probs = {
                k.value: v for k, v in market_state_result.probability_distribution.items()
            }
            logger.info(f"Current market state: {market_state} (confidence: {confidence:.2f})")

            if (
                market_state not in self.threshold_cache
                or "model" not in self.threshold_cache[market_state]
            ):
                logger.warning(
                    f"No model found for market state {market_state}, using default threshold.",
                )
                return 0.05, {
                    "market_state": market_state,
                    "confidence": confidence,
                    "state_probs": state_probs,
                    "source": "default",
                }

            model_info = self.threshold_cache[market_state]
            model = model_info["model"]
            features = model_info["features"]

            input_features = pd.DataFrame([risk_metrics.iloc[-1]], columns=risk_metrics.columns)[
                features
            ]

            threshold = model.predict(input_features)[0]
            logger.info(f"Predicted threshold: {threshold:.4f} for market state {market_state}")

            return threshold, {
                "market_state": market_state,
                "confidence": confidence,
                "state_probs": state_probs,
                "source": "model",
                "model_type": self.config["model_type"],
            }

        except Exception as e:
            logger.error(f"Failed to get adaptive threshold: {e}", exc_info=True)
            return 0.05, {
                "market_state": "unknown",
                "confidence": 0.0,
                "state_probs": {"unknown": 1.0},
                "source": "error",
                "error": str(e),
            }

    def update_models_if_needed(
        self,
        market_data: pd.DataFrame,
        risk_metrics: pd.DataFrame,
        threshold_data: pd.DataFrame,
    ):
        """根据更新频率判断是否需要更新模型
        :param market_data: 市场数据
        :param risk_metrics: 风险指标
        :param threshold_data: 阈值数据
        """
        self.update_count += 1
        if self.update_count >= self.config["update_frequency"]:
            logger.info("Update frequency reached, retraining models...")
            self.train_model(market_data, risk_metrics, threshold_data)
        else:
            logger.info(
                f"No update needed. Current count: "
                f"{self.update_count}/{self.config['update_frequency']}",
            )
