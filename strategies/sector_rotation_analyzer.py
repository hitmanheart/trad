#!/usr/bin/env python3
"""行业轮动分析器模块

用于分析和预测行业轮动趋势，为投资决策提供参考
"""

import logging
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


class SectorRotationAnalyzer:
    """行业轮动分析器类"""

    def __init__(self, config: dict[str, Any] | None = None):
        """初始化行业轮动分析器

        Args:
            config: 配置参数字典，可包含:
                - lookback_period: 回看周期（天数）
                - momentum_window: 动量计算窗口
                - volatility_window: 波动率计算窗口

        """
        self.config = config or {}
        self.lookback_period = self.config.get("lookback_period", 60)
        self.momentum_window = self.config.get("momentum_window", 20)
        self.volatility_window = self.config.get("volatility_window", 20)

        logger.info(
            f"行业轮动分析器初始化完成，"
            f"回看周期: {self.lookback_period}天，动量窗口: {self.momentum_window}天",
        )

    def analyze_sector_rotation(
        self,
        returns: pd.DataFrame,
        market_returns: pd.Series,
        sector_data: dict[str, pd.DataFrame],
    ) -> dict[str, Any]:
        """分析行业轮动趋势

        Args:
            returns: 各行业收益率数据，列为行业代码，行为日期
            market_returns: 市场基准收益率序列
            sector_data: 行业基本面数据字典

        Returns:
            Dict[str, Any]: 分析结果，包含:
                - rotation_signals: 轮动信号
                - relative_strength: 相对强度
                - volatility: 波动率
                - recommendations: 投资建议

        """
        try:
            if returns.empty or market_returns.empty:
                return {
                    "status": "error",
                    "message": "输入数据为空",
                    "rotation_signals": {},
                    "relative_strength": {},
                    "volatility": {},
                    "recommendations": {},
                }

            # 计算相对强度
            relative_strength = self._calculate_relative_strength(returns, market_returns)

            # 计算波动率
            volatility = self._calculate_volatility(returns)

            # 计算行业热度
            sector_heat = self._calculate_sector_heat(sector_data)

            # 生成轮动信号
            rotation_signals = self._generate_rotation_signals(
                relative_strength,
                volatility,
                market_returns,
            )

            # 生成投资建议
            recommendations = self._generate_recommendations(
                relative_strength,
                volatility,
                sector_heat,
            )

            return {
                "status": "success",
                "rotation_signals": rotation_signals,
                "relative_strength": relative_strength.to_dict(),
                "volatility": volatility.to_dict(),
                "recommendations": recommendations,
            }

        except Exception as e:
            logger.error(f"行业轮动分析失败: {e}")
            return {
                "status": "error",
                "message": str(e),
                "rotation_signals": {},
                "relative_strength": {},
                "volatility": {},
                "recommendations": {},
            }

    def _calculate_relative_strength(
        self,
        sector_returns: pd.DataFrame,
        market_returns: pd.Series,
    ) -> pd.Series:
        """计算行业相对强度

        Args:
            sector_returns: 行业收益率数据
            market_returns: 市场基准收益率

        Returns:
            pd.Series: 各行业相对强度值

        """
        try:
            # 计算行业相对于市场的超额收益
            excess_returns = sector_returns.subtract(market_returns, axis=0)

            # 计算滚动平均超额收益作为相对强度
            relative_strength = excess_returns.rolling(window=self.momentum_window).mean().iloc[-1]

            return relative_strength
        except Exception as e:
            logger.error(f"计算相对强度失败: {e}")
            return pd.Series(dtype=float)

    def _calculate_volatility(self, sector_returns: pd.DataFrame) -> pd.Series:
        """计算行业波动率

        Args:
            sector_returns: 行业收益率数据

        Returns:
            pd.Series: 各行业波动率

        """
        try:
            # 计算滚动波动率
            volatility = sector_returns.rolling(window=self.volatility_window).std().iloc[-1]

            return volatility
        except Exception as e:
            logger.error(f"计算波动率失败: {e}")
            return pd.Series(dtype=float)

    def _calculate_sector_heat(self, sector_data: dict[str, pd.DataFrame]) -> pd.Series:
        """计算行业热度

        Args:
            sector_data: 行业基本面数据

        Returns:
            pd.Series: 各行业热度值

        """
        try:
            heat_scores = {}

            for sector, data in sector_data.items():
                if data.empty:
                    heat_scores[sector] = 0.5
                    continue

                # 简单热度计算：基于交易量和价格
                vol_col = "volume" if "volume" in data.columns else ("vol" if "vol" in data.columns else None)
                if vol_col and "close" in data.columns:
                    # 计算交易量变化
                    volume_change = data[vol_col].pct_change().mean()

                    # 计算价格变化
                    price_change = data["close"].pct_change().mean()

                    # 综合热度得分 (0-1)
                    heat_score = 0.5 + (volume_change + price_change) / 2
                    heat_scores[sector] = max(0, min(1, heat_score))
                else:
                    heat_scores[sector] = 0.5

            return pd.Series(heat_scores)
        except Exception as e:
            logger.error(f"计算行业热度失败: {e}")
            return pd.Series(dtype=float)

    def _generate_rotation_signals(
        self,
        relative_strength: pd.Series,
        volatility: pd.Series,
        market_returns: pd.Series,
    ) -> dict[str, str]:
        """生成轮动信号

        Args:
            relative_strength: 相对强度
            volatility: 波动率
            market_returns: 市场收益率

        Returns:
            Dict[str, str]: 轮动信号字典

        """
        signals = {}

        try:
            # 市场状态判断
            market_trend = "bull" if market_returns.mean() > 0 else "bear"

            for sector in relative_strength.index:
                rs = relative_strength.get(sector, 0)
                vol = volatility.get(sector, 0.5)

                # 根据相对强度和波动率生成信号
                if market_trend == "bull":
                    if rs > 0.02 and vol < 0.3:
                        signals[sector] = "strong_rotation_in"
                    elif rs > 0:
                        signals[sector] = "rotation_in"
                    else:
                        signals[sector] = "rotation_out"
                elif rs > 0.01 and vol < 0.2:
                    signals[sector] = "defensive_rotation_in"
                elif rs > 0:
                    signals[sector] = "rotation_in"
                else:
                    signals[sector] = "rotation_out"

        except Exception as e:
            logger.error(f"生成轮动信号失败: {e}")

        return signals

    def _generate_recommendations(
        self,
        relative_strength: pd.Series,
        volatility: pd.Series,
        sector_heat: pd.Series,
    ) -> dict[str, str]:
        """生成投资建议

        Args:
            relative_strength: 相对强度
            volatility: 波动率
            sector_heat: 行业热度

        Returns:
            Dict[str, str]: 投资建议字典

        """
        recommendations = {}

        try:
            if relative_strength.empty or volatility.empty or sector_heat.empty:
                return {}

            # 计算综合评分
            for sector in relative_strength.index:
                # 获取各指标值
                rs = relative_strength.get(sector, 0)
                vol = volatility.get(sector, 0.5)
                heat = sector_heat.get(sector, 0.5)

                # 综合评分：相对强度40% + 热度30% + 波动率30%（低波动加分）
                score = 0

                # 相对强度权重40%
                if rs > 0.05:
                    score += 0.4
                elif rs > 0.02:
                    score += 0.3
                elif rs < -0.05:
                    score -= 0.4
                elif rs < -0.02:
                    score -= 0.3

                # 热度权重30%
                if heat > 0.6:
                    score += 0.3
                elif heat > 0.4:
                    score += 0.2
                elif heat < 0.4:
                    score -= 0.2

                # 波动率权重30%（低波动加分）
                if vol < 0.2:
                    score += 0.3
                elif vol < 0.3:
                    score += 0.2
                elif vol > 0.5:
                    score -= 0.2

                # 根据综合评分生成建议
                if score >= 0.3:
                    recommendations[sector] = "强势买入"
                elif score >= 0.1:
                    recommendations[sector] = "买入"
                elif score <= -0.3:
                    recommendations[sector] = "强势卖出"
                elif score <= -0.1:
                    recommendations[sector] = "卖出"
                else:
                    recommendations[sector] = "观望"

        except Exception as e:
            logger.error(f"生成投资建议失败: {e}")

        return recommendations

    def update_config(self, new_config: dict[str, Any]):
        """更新配置参数

        Args:
            new_config: 新的配置参数字典

        """
        self.config.update(new_config)
        self.lookback_period = self.config.get("lookback_period", self.lookback_period)
        self.momentum_window = self.config.get("momentum_window", self.momentum_window)
        self.volatility_window = self.config.get("volatility_window", self.volatility_window)

        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """获取分析器状态

        Returns:
            Dict[str, Any]: 分析器状态信息

        """
        return {
            "analyzer_name": "SectorRotationAnalyzer",
            "config": self.config,
            "lookback_period": self.lookback_period,
            "momentum_window": self.momentum_window,
            "volatility_window": self.volatility_window,
        }


def create_sector_rotation_analyzer(config: dict[str, Any] | None = None) -> SectorRotationAnalyzer:
    """创建行业轮动分析器实例的工厂函数

    Args:
        config: 配置参数

    Returns:
        SectorRotationAnalyzer: 行业轮动分析器实例

    """
    return SectorRotationAnalyzer(config)
