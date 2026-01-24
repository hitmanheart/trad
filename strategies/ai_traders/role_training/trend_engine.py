"""
文件路径：strategies/ai_traders/role_training/trend_engine.py
文件名：trend_engine.py
主要职责：趋势型角色训练引擎实现（从 strategies/ai_traders/role_training_engines.py 拆分）。
"""

import logging
from typing import Any, cast

import pandas as pd
from torch.utils.data import DataLoader

from indicators import (
    DataPreprocessing,
    FeatureEngineering,
    RiskMetrics,
    TechnicalIndicators,
    safe_divide,
)
from share.utils.trace_utils import generate_trace_id

from ..unified_training_engine import (
    TrainingConfig,
    TrainingResult,
    UnifiedTrainingEngine,
)
from .config import RoleSpecificConfig
from .types import RoleType
from .utils import _audit_log, _create_placeholder_model

logger = logging.getLogger("strategies.ai_traders.role_training_engines")


class TrendTrainingEngine(UnifiedTrainingEngine):
    """趋势型角色训练引擎

    专注于捕捉长期趋势，适合趋势跟踪策略
    """

    # 角色类型标识
    role_type = RoleType.TREND

    def __init__(self, config: TrainingConfig, role_config: RoleSpecificConfig | None = None):
        super().__init__(config)
        self.role_config = role_config or RoleSpecificConfig()
        self.service_name = self.__class__.__name__
        logger.info(f"初始化趋势型训练引擎，配置: {config}")

    def prepare_training_data(
        self, raw_data: pd.DataFrame | None = None, **kwargs: Any
    ) -> pd.DataFrame | tuple[DataLoader[Any], DataLoader[Any]] | tuple[pd.DataFrame, pd.DataFrame]:
        """准备趋势型训练数据（使用基类统一实现）"""
        if raw_data is None:
            raw_data = kwargs.get("raw_data")
        if raw_data is None:
            raw_data = self._get_base_training_data(**kwargs)
        features, labels = cast(
            tuple[pd.DataFrame, pd.DataFrame],
            self._prepare_role_training_data(
                raw_data,
                self._trend_feature_engineering,
                "趋势型",
            ),
        )
        return features, labels

    def create_model(self, **kwargs) -> Any:
        """构建趋势型模型实例 - 最小实现
        根据配置的模型类型来构建相应的模型
        """
        return _create_placeholder_model("趋势型", self.config)

    def _get_rl_environment_defaults(self) -> dict[str, Any]:
        """获取趋势型交易的RL环境默认参数

        趋势型交易专注于捕捉中长期趋势，因此环境配置偏向：
        - 较长的回溯窗口以识别趋势
        - 适中的初始资金配置
        - 启用技术指标分析
        """
        return {
            "initial_capital": 1000000,  # 趋势交易需要较大资金
            "lookback_window": 60,  # 较长回溯窗口捕捉趋势
            "max_position": 1.0,
            "transaction_cost": 0.001,
            "reward_scaling": 1.0,
            "action_space_type": "discrete",
            "features": [
                "open",
                "high",
                "low",
                "close",
                "volume",
                "ma_20",
                "ma_60",
                "rsi",
                "macd",
                "bollinger_bands",  # 趋势指标
            ],
            "trader_type": "trend",
            "custom_params": {
                "focus_on_momentum": True,
                "trend_following": True,
            },
        }

    def _trend_feature_engineering(self, data: pd.DataFrame) -> pd.DataFrame:
        """趋势型特征工程
        专注于趋势识别和动量指标
        """
        logger.info("开始趋势型特征工程")

        # 确保数据副本，避免修改原始数据
        data = data.copy()

        # 1. 趋势指标 - 使用共享工具函数
        if "close" in data.columns:
            # 移动平均线
            data["ma_20"] = TechnicalIndicators.calculate_sma(data["close"], period=20)
            data["ma_50"] = TechnicalIndicators.calculate_sma(data["close"], period=50)
            data["ma_200"] = TechnicalIndicators.calculate_sma(data["close"], period=200)

            # 趋势强度
            data["trend_strength"] = TechnicalIndicators.calculate_trend_strength(
                data["close"],
                period=20,
            )

            # 动量指标
            data["momentum"] = TechnicalIndicators.calculate_momentum(data["close"], period=14)
            data["roc"] = TechnicalIndicators.calculate_roc(data["close"], period=12)

        # 2. 价格相对位置
        if "close" in data.columns and "ma_20" in data.columns:
            data["price_vs_ma20"] = safe_divide(data["close"] - data["ma_20"], data["ma_20"])

            if "ma_50" in data.columns:
                data["price_vs_ma50"] = safe_divide(data["close"] - data["ma_50"], data["ma_50"])

            if "ma_200" in data.columns:
                data["price_vs_ma200"] = safe_divide(data["close"] - data["ma_200"], data["ma_200"])

            # 趋势一致性
            data["trend_consistency"] = TechnicalIndicators.calculate_trend_consistency(
                data["close"],
                window=60,
            )

        # 3. 成交量趋势 - 使用共享工具函数
        if "volume" in data.columns:
            # 成交量移动平均
            data["volume_ma"] = TechnicalIndicators.calculate_sma(data["volume"], period=20)

            # 成交量相对强度
            data["volume_ratio"] = safe_divide(data["volume"], data["volume_ma"])

            # 价量配合度
            if "close" in data.columns:
                data["price_volume_correlation"] = FeatureEngineering.create_rolling_correlation(
                    data["close"].pct_change(),
                    data["volume"].pct_change(),
                    window=20,
                )

        # 4. 波动率指标 - 使用共享工具函数
        if "close" in data.columns:
            # ATR (平均真实波幅)
            if "high" in data.columns and "low" in data.columns:
                data["atr"] = TechnicalIndicators.calculate_atr(
                    data["high"],
                    data["low"],
                    data["close"],
                    period=14,
                )

            # 历史波动率
            data["volatility"] = RiskMetrics.calculate_historical_volatility(
                data["close"],
                window=20,
            )

        # 5. 数据预处理 - 使用共享工具函数
        data = DataPreprocessing.handle_missing_values(data, method="forward_fill")

        logger.info(f"趋势型特征工程完成，特征维度: {data.shape[1]}")
        return data

    def _execute_rl_training(self, **kwargs: Any) -> TrainingResult:
        """执行强化学习训练 - 禁止占位/模拟实现。

        训练引擎属于证据链路：未接入真实 RL 训练/模型产物落盘前，必须 fail-fast，
        防止返回"看起来训练成功"的假指标/假历史。
        """
        _ = kwargs
        raise NotImplementedError(
            "TrendTrainingEngine RL training is not implemented. "
            "Simulated/placeholder training is not allowed."
        )


    def _execute_sl_training(self, train_loader, val_loader, **kwargs) -> TrainingResult:
        """执行监督学习训练 - 禁止占位/模拟实现。

        未接入真实训练与模型产物落盘前，必须 fail-fast，避免假指标污染后续评估/晋升逻辑。
        """
        _ = (train_loader, val_loader, kwargs)
        raise NotImplementedError(
            "TrendTrainingEngine SL training is not implemented. "
            "Simulated/placeholder training is not allowed."
        )


    def _extract_rl_params(self, config: TrainingConfig) -> dict[str, Any]:
        """从统一配置中提取强化学习参数

        Args:
            config: 统一训练配置

        Returns:
            Dict[str, Any]: 强化学习专用参数

        """
        trace_id = generate_trace_id()

        algorithm = str(config.custom_params.get("algorithm", "ppo")).lower()
        _audit_log(
            "开始提取机会主义强化学习参数",
            trace_id=trace_id,
            data={
                "service_name": self.service_name,
                "stage": "parameter_extraction",
                "training_mode": "rl",
                "algorithm": algorithm,
            },
        )

        # 基础参数
        rl_params = {
            "algorithm": algorithm,
            "total_timesteps": getattr(config, "total_timesteps", 1_000_000),
            "learning_rate": config.learning_rate,
            "n_steps": getattr(config, "n_steps", 2048),
            "batch_size": getattr(config, "batch_size", 64),
            "gamma": getattr(config, "gamma", 0.99),
            "gae_lambda": getattr(config, "gae_lambda", 0.95),
            "clip_range": getattr(config, "clip_range", 0.2),
            "ent_coef": getattr(config, "ent_coef", 0.0),
            "vf_coef": getattr(config, "vf_coef", 0.5),
            "max_grad_norm": getattr(config, "max_grad_norm", 0.5),
        }

        # 从 rl_params 字段中提取额外参数
        if hasattr(config, "rl_params") and config.rl_params:
            rl_params.update(config.rl_params)

        # 算法特定参数
        if rl_params["algorithm"] == "ppo":
            rl_params.setdefault("n_epochs", 10)
            rl_params.setdefault("target_kl", None)
        elif rl_params["algorithm"] == "sac":
            rl_params.setdefault("buffer_size", 1000000)
            rl_params.setdefault("tau", 0.005)
            rl_params.setdefault("target_update_interval", 1)
            rl_params.setdefault("gradient_steps", 1)
            rl_params.setdefault("train_freq", 1)

        # 机会主义策略特定参数
        rl_params.update(
            {
                "opportunistic_focus": True,
                "volatility_threshold": getattr(config, "volatility_threshold", 0.02),
                "opportunity_window": getattr(config, "opportunity_window", 10),
                "risk_adjustment": getattr(config, "risk_adjustment", 0.1),
            }
        )

        _audit_log(
            "机会主义强化学习参数提取完成",
            trace_id=trace_id,
            data={
                "stage": "parameter_extraction",
                "service_name": self.service_name,
                "training_mode": "rl",
                "extracted_params_count": len(rl_params),
                "algorithm": rl_params["algorithm"],
                "total_timesteps": rl_params["total_timesteps"],
            },
        )

        logger.debug(f"提取的强化学习参数: {rl_params}")
        return rl_params

    def _get_role_specific_sl_params(self, config: TrainingConfig) -> dict[str, Any]:
        """获取趋势型特定的监督学习参数（钩子方法）

        Args:
            config: 训练配置

        Returns:
            Dict[str, Any]: 趋势型特定参数
        """
        return {
            "trend_focus": True,
            "feature_selection": getattr(config, "feature_selection", True),
            "data_augmentation": getattr(config, "data_augmentation", False),
            "class_weights": getattr(config, "class_weights", None),
        }

    def evaluate(self, test_data, **kwargs) -> dict[str, float]:
        # Hard constraint: do not return simulated evaluation metrics.
        _ = (test_data, kwargs)
        raise NotImplementedError(
            "TrendTrainingEngine.evaluate is not implemented. "
            "Real evaluation must be backed by replayable inputs and a validated scoring pipeline."
        )


    def predict(self, input_data, **kwargs) -> dict[str, Any]:
        # Hard constraint: do not return simulated predictions.
        _ = (input_data, kwargs)
        raise NotImplementedError(
            "TrendTrainingEngine.predict is not implemented. "
            "Real inference must be wired to a trained model artifact."
        )


    def _create_rl_environment(self, data: pd.DataFrame, **kwargs):
        """Concrete override to satisfy abstract contract; delegates to base implementation."""
        return super()._create_rl_environment(data, **kwargs)




__all__ = ["TrendTrainingEngine"]
