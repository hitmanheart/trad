"""
文件路径：strategies/moe/expert_models_opportunistic.py
文件名：expert_models_opportunistic.py
主要职责：机会型专家实现（从 expert_models.py 拆分，保持语义不变）。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from .interfaces import ActionType, ExpertPrediction, ExpertType
from zinfra.logging.log_config import get_logger

from .expert_models_base import BaseExpert

logger = get_logger(__name__)

class OpportunisticExpert(BaseExpert):
    """机会型专家

    基于OpportunisticTrader，专注于高盈亏比的短期机会
    适合事件驱动和高波动率环境
    """

    def __init__(self, config: dict[str, Any]):
        super().__init__("opportunistic", config)

        # 设置专家类型
        self.expert_type = ExpertType.OPPORTUNISTIC

        # 初始化底层OpportunisticTrader
        self.trader_config = self._build_trader_config(config)
        self.opportunistic_trader = None
        self._initialize_trader()

        # 机会型专家的特定参数
        self.opportunity_threshold = config.get("opportunity_threshold", 0.8)
        self.risk_tolerance = config.get("risk_tolerance", 2.0)
        self.min_return_threshold = config.get("min_return_threshold", 0.05)

        logger.info(f"机会型专家初始化完成，机会阈值: {self.opportunity_threshold}")

    def _build_trader_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """构建OpportunisticTrader配置"""
        return {
            "trader_id": f"opportunistic_expert_{uuid.uuid4().hex[:8]}",
            "version": self.model_version,
            "model_type": config.get("model_type", "SAC"),
            "enable_fundamental": config.get("enable_fundamental", False),
            "window_size": config.get("window_size", 20),
            "total_timesteps": config.get("total_timesteps", 50000),
        }

    def _initialize_trader(self):
        """初始化底层交易员并尝试加载最新 RL 模型。

        临时方案：fix-xuangu-1 阶段 2B 会将 Expert 重构为因子截面排序，届时本方法会被替换。
        """
        try:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

            self.opportunistic_trader = OpportunisticTrader(self.trader_config)
            logger.info("OpportunisticTrader初始化成功")

            # 注入 artifact store 并加载最新 RL 模型
            try:
                if (
                    hasattr(self.opportunistic_trader, "set_model_artifact_store")
                    and hasattr(self.opportunistic_trader, "load_model")
                ):
                    from zinfra.persistence.model_artifact_store import ModelArtifactStore
                    from zinfra.persistence.model_artifact_utils import find_latest_rl_model

                    store = ModelArtifactStore()
                    self.opportunistic_trader.set_model_artifact_store(store)
                    latest_id = find_latest_rl_model(store, "opportunistic")
                    if latest_id:
                        loaded = self.opportunistic_trader.load_model(model_id=latest_id)
                        if not loaded:
                            logger.warning(
                                "OpportunisticTrader RL 模型加载失败，将使用默认 HOLD 策略",
                            )
                    else:
                        logger.warning("未找到 OpportunisticTrader RL 模型，将使用默认 HOLD 策略")
                else:
                    logger.info(
                        "OpportunisticTrader 不支持模型持久化接口（非 BaseEnvTrader），跳过 RL 模型加载",
                    )
            except Exception as e:
                logger.warning(f"OpportunisticTrader RL 模型加载跳过: {e}")

        except ImportError as e:
            logger.warning(f"无法导入OpportunisticTrader: {e}")
            self.opportunistic_trader = None
        except Exception as e:
            logger.error(f"OpportunisticTrader初始化失败: {e}")
            self.opportunistic_trader = None

    def _execute_prediction(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """机会型专家预测的核心逻辑

        重点关注高盈亏比机会和事件驱动
        """
        # 机会识别
        opportunity_analysis = self._identify_opportunities(
            market_data,
            market_env,
            stock_features,
        )

        # 生成预测
        prediction = self._generate_opportunity_prediction(
            opportunity_analysis,
            market_env,
            stock_features,
            trace_id,
            market_suitability,
        )

        return prediction

    def _identify_opportunities(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
    ) -> dict[str, Any]:
        """识别交易机会"""
        # 波动率机会
        volatility = stock_features.get("volatility", 0.2)
        volatility_opportunity = 1.0 if volatility > 0.4 else (volatility / 0.4)

        # 情绪极端机会
        market_sentiment = market_env.get("market_sentiment", 0.0)
        sentiment_opportunity = min(1.0, abs(market_sentiment))

        # 技术指标机会
        rsi = stock_features.get("rsi14", 50)
        rsi_opportunity = 1.0 if (rsi < 30 or rsi > 70) else 0.0

        # 成交量异常机会
        volume_ratio = stock_features.get("volume_ratio", 1.0)
        volume_opportunity = min(1.0, max(0, volume_ratio - 1.5) / 2.0)

        # 综合机会评分
        total_opportunity = (
            volatility_opportunity * 0.3
            + sentiment_opportunity * 0.3
            + rsi_opportunity * 0.2
            + volume_opportunity * 0.2
        )

        return {
            "total_opportunity": total_opportunity,
            "volatility_opportunity": volatility_opportunity,
            "sentiment_opportunity": sentiment_opportunity,
            "rsi_opportunity": rsi_opportunity,
            "volume_opportunity": volume_opportunity,
            "risk_reward_ratio": self._calculate_risk_reward_ratio(stock_features, market_env),
        }

    def _calculate_risk_reward_ratio(
        self,
        stock_features: dict[str, Any],
        market_env: dict[str, Any],
    ) -> float:
        """计算风险收益比"""
        volatility = stock_features.get("volatility", 0.2)
        expected_move = volatility * 0.1  # 预期价格变动

        # 简化的风险收益比计算
        potential_reward = expected_move * 2  # 假设2倍波动率为潜在收益
        potential_risk = expected_move  # 1倍波动率为潜在风险

        return potential_reward / max(potential_risk, 0.01)

    def _generate_opportunity_prediction(
        self,
        opportunity_analysis: dict[str, Any],
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """生成机会预测"""
        total_opportunity = opportunity_analysis["total_opportunity"]
        risk_reward_ratio = opportunity_analysis["risk_reward_ratio"]

        # 决策逻辑
        action = ActionType.HOLD  # 默认持有
        confidence = 0.5
        reasoning = "未发现明确机会"

        # 高机会 + 好的风险收益比 -> 买入
        if (
            total_opportunity > self.opportunity_threshold
            and risk_reward_ratio > 2.0
            and market_suitability > 0.3
        ):
            rsi = stock_features.get("rsi14", 50)
            if rsi < 40:  # 超卖机会
                action = ActionType.BUY
                confidence = min(0.9, total_opportunity + 0.1)
                reasoning = f"超卖反弹机会，机会评分={total_opportunity:.2f}"
            elif rsi > 60:  # 超买风险
                action = ActionType.SELL
                confidence = min(0.8, total_opportunity)
                reasoning = f"超买回调风险，机会评分={total_opportunity:.2f}"

        # 极端情况的反向操作
        elif total_opportunity > 0.9:
            market_sentiment = market_env.get("market_sentiment", 0.0)
            if market_sentiment < -0.8:  # 极度悲观时买入
                action = ActionType.BUY
                confidence = 0.7
                reasoning = "极度悲观情绪反转机会"
            elif market_sentiment > 0.8:  # 极度乐观时卖出
                action = ActionType.SELL
                confidence = 0.7
                reasoning = "极度乐观情绪回调风险"

        # 计算预期收益
        expected_return = self._calculate_opportunity_return(
            action,
            opportunity_analysis,
            stock_features,
        )

        # 风险评分
        risk_score = self._calculate_opportunity_risk(opportunity_analysis, market_env)

        return ExpertPrediction(
            action=action,
            confidence=confidence,
            expected_return=expected_return,
            risk_score=risk_score,
            reasoning=reasoning,
            expert_id=self.expert_name,
            expert_type=ExpertType.OPPORTUNISTIC,
            prediction_timestamp=datetime.now(),
            model_version=self.model_version,
            feature_importance=stock_features.copy(),
        )

    def _calculate_opportunity_return(
        self,
        action: ActionType | str,
        opportunity_analysis: dict[str, Any],
        stock_features: dict[str, Any],
    ) -> float:
        """计算机会预期收益"""
        action_enum = ActionType(action) if isinstance(action, str) else action
        if action_enum == ActionType.HOLD:
            return 0.0
        if action_enum == ActionType.BUY:
            # 基于机会评分和风险收益比的收益预期
            opportunity_score = opportunity_analysis["total_opportunity"]
            risk_reward_ratio = opportunity_analysis["risk_reward_ratio"]
            return min(0.20, opportunity_score * 0.15 + risk_reward_ratio * 0.02)
        # SELL
        return min(0.10, opportunity_analysis["total_opportunity"] * 0.08)

    def _calculate_opportunity_risk(
        self,
        opportunity_analysis: dict[str, Any],
        market_env: dict[str, Any],
    ) -> float:
        """计算机会风险"""
        volatility_opportunity = opportunity_analysis["volatility_opportunity"]
        market_volatility = market_env.get("volatility", 0.2)

        # 机会型策略风险较高
        base_risk = 0.6
        volatility_risk = volatility_opportunity * 0.3
        market_risk = market_volatility * 0.1

        return min(1.0, base_risk + volatility_risk + market_risk)

    def is_suitable_for_market(self, market_env: dict[str, Any]) -> float:
        """判断机会型专家是否适合当前市场

        机会型专家适合：
        - 高波动率环境
        - 极端情绪市场
        - 事件驱动时期
        """
        volatility = market_env.get("volatility", 0.2)
        market_sentiment = abs(market_env.get("market_sentiment", 0.0))
        volume_surge = market_env.get("volume_ratio", 1.0)

        # 适合度计算
        volatility_score = min(1.0, volatility * 2.5)  # 高波动率更适合
        sentiment_score = market_sentiment  # 极端情绪更适合
        volume_score = min(1.0, max(0, volume_surge - 1.0))  # 成交量放大更适合

        suitability = volatility_score * 0.4 + sentiment_score * 0.4 + volume_score * 0.2
        return min(1.0, max(0.0, suitability))
