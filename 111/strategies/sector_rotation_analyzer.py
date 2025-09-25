from typing import Dict, Optional

import numpy as np
import pandas as pd

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class SectorRotationAnalyzer:
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.sector_data: Optional[pd.DataFrame] = None
        self.analysis_results: Dict = {}

    def load_sector_data(self, data: pd.DataFrame) -> None:
        """加载板块数据"""
        self.sector_data = data
        logger.info(f"Loaded sector data with {len(data)} records.")

    def analyze(self) -> Dict:
        """执行板块轮动分析"""
        if self.sector_data is None:
            logger.error("Sector data not loaded, cannot analyze.")
            return {}

        sector_returns = self._calculate_sector_returns()
        sector_volatility = self._calculate_sector_volatility(sector_returns)
        relative_strength = self._calculate_relative_strength(sector_returns)
        sector_heat = self._calculate_sector_heat(sector_returns)
        momentum_score = self._calculate_momentum_score(sector_returns)
        recommendations = self._generate_recommendations(
            sector_returns, sector_volatility, relative_strength, sector_heat
        )

        self.analysis_results = {
            "sector_returns": (
                sector_returns.to_dict() 
                if hasattr(sector_returns, 'to_dict') 
                else sector_returns
            ),
            "sector_volatility": (sector_volatility.to_dict() 
                                if hasattr(sector_volatility, 'to_dict') else sector_volatility),
            "relative_strength": (relative_strength.to_dict() 
                                if hasattr(relative_strength, 'to_dict') else relative_strength),
            "sector_heat": (sector_heat.to_dict() 
                          if hasattr(sector_heat, 'to_dict') else sector_heat),
            "momentum_score": (momentum_score.to_dict() 
                              if hasattr(momentum_score, 'to_dict') else momentum_score),
            "recommendations": recommendations,
        }
        logger.info("Sector rotation analysis completed.")
        return self.analysis_results

    def _calculate_sector_returns(self) -> pd.DataFrame:
        """计算板块收益率"""
        if self.sector_data is None:
            return pd.DataFrame()
        # Assuming sector_data has 'date', 'sector', and 'close' columns
        # This is a simplified example. Real implementation would be more complex.
        return self.sector_data.pivot(index="date", columns="sector", values="close").pct_change().fillna(0)

    def _calculate_sector_volatility(self, returns: pd.DataFrame) -> pd.Series:
        """计算板块波动率"""
        # Example: annualized volatility
        return returns.std() * (252**0.5)

    def _calculate_relative_strength(self, returns: pd.DataFrame) -> pd.Series:
        """计算板块相对强度"""
        # Example: cumulative returns over the period
        return (1 + returns).prod() - 1

    def _calculate_sector_heat(self, returns: pd.DataFrame) -> pd.Series:
        """计算板块热度（基于收益率和波动性的综合指标）"""
        if returns.empty:
            return pd.Series()
        
        # 计算最近收益率的标准化分数
        recent_returns = returns.iloc[-1] if len(returns) > 0 else returns.mean()
        mean_return = recent_returns.mean()
        std_return = recent_returns.std() if len(recent_returns) > 1 else 1.0
        
        # 热度 = 标准化收益率通过sigmoid函数映射到0-1区间
        normalized_returns = (recent_returns - mean_return) / std_return if std_return > 0 else recent_returns * 0
        heat_scores = 1 / (1 + np.exp(-normalized_returns))
        
        return heat_scores

    def _calculate_momentum_score(self, returns: pd.DataFrame) -> pd.Series:
        """计算动量评分（基于短期和中期收益率趋势）"""
        if returns.empty:
            return pd.Series()
        
        # 简化实现：基于最近收益率计算动量评分
        recent_returns = returns.iloc[-1] if len(returns) > 0 else returns.mean()
        
        # 计算分位数
        if len(recent_returns) > 1:
            q75 = recent_returns.quantile(0.75)
            q25 = recent_returns.quantile(0.25)
            
            momentum_scores = pd.Series(index=recent_returns.index, dtype=float)
            momentum_scores[recent_returns >= q75] = 1.0  # 强势
            momentum_scores[recent_returns <= q25] = -1.0  # 弱势
            momentum_scores[(recent_returns > q25) & (recent_returns < q75)] = 0.0  # 中性
        else:
            momentum_scores = pd.Series(0.0, index=recent_returns.index)
        
        return momentum_scores

    def _generate_recommendations(
        self,
        returns: pd.DataFrame,
        volatility: pd.Series,
        relative_strength: pd.Series,
        sector_heat: pd.Series,
    ) -> Dict[str, str]:
        """生成投资建议"""
        recommendations = {}
        
        if relative_strength.empty or volatility.empty or sector_heat.empty:
            return {}
        
        # 获取最近收益率
        recent_returns = returns.iloc[-1] if len(returns) > 0 else pd.Series()
        
        for sector in relative_strength.index:
            ret = recent_returns.get(sector, 0) if not recent_returns.empty else 0
            vol = volatility.get(sector, 0.5)
            rs = relative_strength.get(sector, 0)
            heat = sector_heat.get(sector, 0.5)

            # 综合决策逻辑：考虑收益率、相对强度、热度和波动性
            score = 0
            
            # 收益率权重 40%
            if ret > 0.05:
                score += 0.4
            elif ret < -0.05:
                score -= 0.4
            
            # 相对强度权重 30%
            if rs > 0.02:
                score += 0.3
            elif rs < -0.02:
                score -= 0.3
            
            # 热度权重 20%
            if heat > 0.6:
                score += 0.2
            elif heat < 0.4:
                score -= 0.2
            
            # 波动性权重 10%（低波动性加分）
            if vol < 0.2:
                score += 0.1
            elif vol > 0.4:
                score -= 0.1

            # 根据综合评分生成建议
            if score >= 0.3:
                recommendations[sector] = "强烈买入"
            elif score >= 0.1:
                recommendations[sector] = "买入"
            elif score <= -0.3:
                recommendations[sector] = "强烈卖出"
            elif score <= -0.1:
                recommendations[sector] = "卖出"
            else:
                recommendations[sector] = "持有"

        return recommendations
