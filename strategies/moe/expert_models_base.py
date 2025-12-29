"""
文件路径：strategies/moe/expert_models_base.py
文件名：expert_models_base.py
主要职责：MoE 专家模型的公共基类与通用结构（从 expert_models.py 拆分，保持语义不变）。
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from .interfaces import ActionType, ExpertPrediction, ExpertType, IExpertModel, ModelInfo
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)

@dataclass
class ExpertPerformance:
    """专家性能指标"""

    expert_name: str
    total_predictions: int
    accuracy: float
    avg_return: float
    sharpe_ratio: float
    max_drawdown: float
    win_rate: float
    avg_confidence: float
    last_updated: datetime


class BaseExpert(ABC):
    """专家模型基类

    定义了所有专家模型的通用接口和行为
    """

    def __init__(
        self,
        expert_name: str,
        config: dict[str, Any],
        enable_audit: bool = True,
    ):
        """初始化专家模型

        Args:
            expert_name: 专家名称
            config: 专家配置
            enable_audit: 是否启用审计追踪

        """
        self.expert_name = expert_name
        self.config = config
        self.enable_audit = enable_audit

        # 性能跟踪
        self.prediction_history: list[ExpertPrediction] = []
        self.performance_metrics: ExpertPerformance | None = None

        # 模型版本
        self.model_version = config.get("version", "1.0.0")

        logger.info(f"专家模型 {expert_name} 初始化完成")

    def predict(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str | None = None,
    ) -> ExpertPrediction:
        """预测流程模板方法 - 统一的预测流程

        这是一个模板方法，定义了预测的标准流程：
        1. 生成trace_id
        2. 检查市场适合度
        3. 执行专家特定的预测逻辑（子类实现）
        4. 记录审计日志
        5. 错误处理

        子类通过实现_execute_prediction来提供专家特定的预测逻辑。

        Args:
            market_data: 市场数据
            market_env: 市场环境
            stock_features: 股票特征
            trace_id: 审计追踪ID

        Returns:
            专家预测结果

        """
        if trace_id is None:
            trace_id = str(uuid.uuid4())

        try:
            # 1. 市场适合度检查
            market_suitability = self.is_suitable_for_market(market_env)

            # 2. 执行专家特定的预测逻辑（抽象方法，子类必须实现）
            prediction = self._execute_prediction(
                market_data,
                market_env,
                stock_features,
                trace_id,
                market_suitability,
            )

            # 3. 统一的审计逻辑
            if self.enable_audit:
                self.prediction_history.append(prediction)
                self._log_prediction(prediction, market_env, stock_features)

            return prediction

        except Exception as e:
            logger.error(f"{self.expert_name}专家预测失败: {e}", exc_info=True)
            return self._create_error_prediction(trace_id, str(e))

    @abstractmethod
    def _execute_prediction(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """执行预测的核心逻辑 - 子类必须实现

        这是抽象方法，每个专家子类必须实现自己特定的预测逻辑。

        Args:
            market_data: 市场数据
            market_env: 市场环境
            stock_features: 股票特征
            trace_id: 审计追踪ID
            market_suitability: 市场适合度评分

        Returns:
            专家预测结果

        """

    @abstractmethod
    def is_suitable_for_market(
        self,
        market_env: dict[str, Any],
    ) -> float:
        """判断专家是否适合当前市场环境

        Args:
            market_env: 市场环境

        Returns:
            适合度评分 (0.0-1.0)

        """

    def _log_prediction(
        self,
        prediction: ExpertPrediction,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
    ):
        """统一的日志记录 - 基类实现

        Args:
            prediction: 预测结果
            market_env: 市场环境
            stock_features: 股票特征

        """
        logger.info(
            f"{self.expert_name}专家预测 [expert_id={prediction.expert_id}]: "
            f"动作={prediction.action}, 置信度={prediction.confidence:.3f}, "
            f"预期收益={prediction.expected_return:.3f}, 风险={prediction.risk_score:.3f}",
        )

    def _create_error_prediction(self, trace_id: str, error_msg: str) -> ExpertPrediction:
        """统一的错误预测创建 - 基类实现

        Args:
            trace_id: 审计追踪ID
            error_msg: 错误消息

        Returns:
            错误预测结果

        """
        return ExpertPrediction(
            action=ActionType.HOLD,
            confidence=0.1,
            expected_return=0.0,
            risk_score=1.0,
            reasoning=f"预测错误: {error_msg}",
            expert_id=self.expert_name,
            expert_type=getattr(self, "expert_type", ExpertType.CUSTOM),
            prediction_timestamp=datetime.now(),
            model_version=self.model_version,
            trace_id=trace_id,
            selected_stocks=[],
            feature_importance={},
        )

    def update_performance(self, actual_return: float, prediction: ExpertPrediction) -> None:
        """更新性能指标"""
        # 这里可以实现性能跟踪逻辑

    def get_performance_summary(self) -> dict[str, Any]:
        """获取性能摘要"""
        if not self.prediction_history:
            return {"expert_name": self.expert_name, "predictions": 0}

        confidences = [p.confidence for p in self.prediction_history]
        expected_returns = [p.expected_return for p in self.prediction_history]

        return {
            "expert_name": self.expert_name,
            "total_predictions": len(self.prediction_history),
            "avg_confidence": np.mean(confidences),
            "avg_expected_return": np.mean(expected_returns),
            "model_version": self.model_version,
        }
