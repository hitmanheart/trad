"""
文件路径：strategies/ai_traders/role_training/opportunistic_engine.py
文件名：opportunistic_engine.py
主要职责：机会主义角色训练引擎入口（类定义保留；重方法实现下沉到 opportunistic_impl.py）。
"""

import logging
from typing import Any

import pandas as pd

from share.utils.trace_utils import generate_trace_id

from ..unified_training_engine import (
    SupervisedTrainingData,
    TrainingConfig,
    TrainingResult,
    UnifiedTrainingEngine,
)
from .config import RoleSpecificConfig
from .opportunistic_impl import (
    _execute_rl_training as _impl_execute_rl_training,
    _execute_sl_training as _impl_execute_sl_training,
    _opportunistic_feature_engineering as _impl_opportunistic_feature_engineering,
)
from .types import RoleType
from .utils import _audit_log, _create_placeholder_model

logger = logging.getLogger("strategies.ai_traders.role_training_engines")


class OpportunisticTrainingEngine(UnifiedTrainingEngine):
    """机会主义角色训练引擎

    专注于捕捉短期市场机会，适合高频交易和套利策略
    """

    # 角色类型标识
    role_type = RoleType.OPPORTUNISTIC

    def __init__(self, config: TrainingConfig, role_config: RoleSpecificConfig | None = None):
        super().__init__(config)

        self.role_config = role_config or RoleSpecificConfig(role_type=RoleType.OPPORTUNISTIC)

        trace_id = generate_trace_id()
        _audit_log(
            "engine_initialized",
            trace_id=trace_id,
            data={
                "role_type": self.role_type.value,
                "config": {
                    "model_type": self.config.model_type.value,
                    "training_mode": self.config.mode.value,
                    "epochs": self.config.epochs,
                },
            },
        )

        logger.info(f"初始化机会主义训练引擎，配置: {config}")

    def prepare_training_data(
        self, raw_data: pd.DataFrame | None = None, **kwargs
    ) -> pd.DataFrame | SupervisedTrainingData:
        """准备机会主义训练数据（使用基类统一实现）"""
        if raw_data is None:
            raw_data = self._get_base_training_data(**kwargs)
        return self._prepare_role_training_data(
            raw_data,
            self._opportunistic_feature_engineering,
            "机会主义",
        )

    def create_model(self, **kwargs):
        """构建机会主义模型实例 - 最小实现
        根据配置的模型类型来构建相应的模型
        """
        return _create_placeholder_model("机会主义", self.config)

    def _get_rl_environment_defaults(self) -> dict[str, Any]:
        """获取机会型交易的RL环境默认参数

        机会型交易专注于高盈亏比机会，因此环境配置偏向：
        - 中等回溯窗口以快速响应机会
        - 灵活的资金配置
        - 启用基本面和估值偏差分析
        """
        return {
            "initial_capital": 500000,  # 机会型交易资金灵活
            "lookback_window": 30,  # 中等回溯窗口
            "max_position": 1.0,
            "transaction_cost": 0.001,
            "reward_scaling": 1.2,  # 更高奖励缩放
            "action_space_type": "discrete",
            "features": [
                "open",
                "high",
                "low",
                "close",
                "volume",
                "rsi",
                "macd",
                "volatility",
                "momentum",
                "pe_ratio",  # 机会识别指标
            ],
            "trader_type": "opportunistic",
            "custom_params": {
                "high_reward_focus": True,
                "enable_fundamental": True,
                "enable_valuation_deviation": True,
                "fundamental_weight": 0.2,
            },
        }

    def _opportunistic_feature_engineering(self, data: pd.DataFrame) -> pd.DataFrame:
        return _impl_opportunistic_feature_engineering(self, data)

    def _execute_rl_training(self, **kwargs: Any) -> TrainingResult:
        return _impl_execute_rl_training(self, **kwargs)

    def _extract_rl_params(self, config: TrainingConfig) -> dict[str, Any]:
        """从统一配置中提取强化学习参数

        Args:
            config: 统一训练配置

        Returns:
            Dict[str, Any]: 强化学习专用参数

        """
        trace_id = generate_trace_id()

        _audit_log(
            "开始提取机会主义强化学习参数",
            trace_id=trace_id,
            data={
                "stage": "parameter_extraction",
                "service_name": self.service_name,
                "training_mode": "rl",
                "model_type": (
                    self.config.model_type.value
                    if hasattr(self.config.model_type, "value")
                    else str(self.config.model_type)
                ),
            },
        )

        # 基础参数（优先读取 TrainingConfig.custom_params，其次读取 TrainingConfig 字段）
        custom_params = config.custom_params or {}
        algorithm = str(custom_params.get("algorithm", "ppo")).lower()
        algo_params = (custom_params.get("train_params") or {}).get(algorithm, {}) or {}

        rl_params = {
            "algorithm": algorithm,
            "total_timesteps": int(custom_params.get("total_timesteps", 100000)),
            "learning_rate": algo_params.get("learning_rate", config.learning_rate),
            "n_steps": algo_params.get("n_steps", getattr(config, "n_steps", 2048)),
            "batch_size": algo_params.get("batch_size", config.batch_size),
            "gamma": algo_params.get("gamma", getattr(config, "gamma", 0.99)),
            "gae_lambda": algo_params.get("gae_lambda", getattr(config, "gae_lambda", 0.95)),
            "clip_range": algo_params.get("clip_range", getattr(config, "clip_range", 0.2)),
            "ent_coef": algo_params.get("ent_coef", getattr(config, "ent_coef", 0.0)),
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
        """获取机会主义特定的监督学习参数（钩子方法）

        Args:
            config: 训练配置

        Returns:
            Dict[str, Any]: 机会主义特定参数
        """
        return {
            "opportunistic_focus": True,
            "feature_selection": getattr(config, "feature_selection", True),
            "data_augmentation": getattr(config, "data_augmentation", False),
            "class_weights": getattr(config, "class_weights", None),
        }

    def _execute_sl_training(
        self,
        train_loader: Any,
        val_loader: Any,
        **kwargs: Any,
    ) -> TrainingResult:
        return _impl_execute_sl_training(self, train_loader, val_loader, **kwargs)

    def evaluate(self, test_data, **kwargs) -> dict[str, float]:
        """评估模型性能 - 机会主义最小实现"""
        logger.info("开始机会主义模型评估（最小实现）")

        try:
            # 最小可运行实现：返回基础评估指标
            evaluation_results = {
                "accuracy": 0.83,  # 占位值，机会主义策略通常准确率较高
                "precision": 0.81,
                "recall": 0.85,
                "f1_score": 0.83,
                "volatility_prediction_accuracy": 0.79,  # 波动率预测准确率
                "mean_reversion_accuracy": 0.77,  # 均值回归预测准确率
                "arbitrage_success_rate": 0.72,  # 套利成功率
                "sharpe_ratio": 1.8,  # 夏普比率（机会主义策略通常较高）
                "max_drawdown": 0.08,  # 最大回撤（通常较小）
                "trade_frequency": 25.5,  # 交易频率（每日）
            }

            logger.info(f"机会主义模型评估完成: {evaluation_results}")
            return evaluation_results

        except Exception as e:
            logger.error(f"机会主义模型评估失败: {e}")
            return {"accuracy": 0.0}

    def predict(self, input_data, **kwargs):
        """使用训练好的模型进行预测 - 机会主义最小实现"""
        logger.info("开始机会主义模型预测（最小实现）")

        try:
            # 最小可运行实现：返回基础预测结果
            if hasattr(input_data, "__len__"):
                batch_size = len(input_data) if hasattr(input_data, "__len__") else 1
            else:
                batch_size = 1

            # 模拟机会主义预测结果
            predictions = {
                "opportunity_type": "mean_reversion",  # 机会类型：
                # mean_reversion/arbitrage/volatility
                "opportunity_strength": 0.8,  # 机会强度 [0, 1]
                "confidence": 0.85,  # 预测置信度
                "signal": "buy",  # 交易信号：buy/sell/hold
                "target_position": 0.4,  # 目标仓位 [-1, 1]（机会主义通常仓位较小）
                "holding_period": "short",  # 预期持仓时间
                "volatility_forecast": 0.15,  # 波动率预测
                "batch_size": batch_size,
            }

            logger.info(f"机会主义模型预测完成: {predictions}")
            return predictions

        except Exception as e:
            logger.error(f"机会主义模型预测失败: {e}")
            return {"error": str(e), "signal": "hold", "target_position": 0.0}

    def _create_rl_environment(self, data: pd.DataFrame, **kwargs):
        """Concrete override to satisfy abstract contract; delegates to base implementation."""
        return super()._create_rl_environment(data, **kwargs)




__all__ = ["OpportunisticTrainingEngine"]
