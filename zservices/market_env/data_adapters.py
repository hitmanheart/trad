#!/usr/bin/env python3
"""
数据适配器模�?- 整合现有analysis.py和datasets.py能力
将旧的市场环境组件能力适配到新架构�?"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
import torch
from torch.utils.data import Dataset

from share.types.market_environment_types import (
    ConceptHeatInfo,
    MarketEnvironment,
    MarketEnvironmentScore,
    TrendDirection,
    VolatilityState,
)

logger = logging.getLogger(__name__)


@dataclass
class ConceptAnalysisConfig:
    """概念分析配置"""
    # 热度计算参数
    price_weight: float = 0.6
    volume_weight: float = 0.4
    
    # 趋势判断参数
    short_ma_period: int = 5
    long_ma_period: int = 20
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    
    # 热度等级阈�?    high_heat_threshold: float = 5.0
    medium_heat_threshold: float = 2.0


@dataclass
class MarketAnalysisConfig:
    """市场分析配置"""
    # 趋势分析参数
    short_ma_period: int = 10
    long_ma_period: int = 30
    trend_strength_threshold: float = 0.02
    
    # 波动性分析参�?    volatility_window: int = 20
    high_vol_threshold: float = 0.3
    low_vol_threshold: float = 0.1
    
    # 成交量分析参�?    volume_ma_period: int = 20
    volume_surge_threshold: float = 2.0


class ConceptHeatAnalyzer:
    """概念板块热度分析�?- 整合analysis.py的概念分析能�?""
    
    def __init__(self, config: ConceptAnalysisConfig | None = None):
        self.config = config or ConceptAnalysisConfig()
    
    def analyze_concept_heat(
        self,
        concept_data: pd.DataFrame,
        timestamp: datetime | None = None,
    ) -> list[ConceptHeatInfo]:
        """
        分析概念板块热度
        整合原analysis.py中的analyze_concept_heat函数能力
        """
        
        if concept_data.empty:
            logger.warning("概念数据为空")
            return []
        
        results = []
        
        # 确保必要的列存在
        required_columns = ['concept_name', 'pct_chg', 'volume']
        missing_columns = [col for col in required_columns if col not in concept_data.columns]
        if missing_columns:
            logger.error(f"缺少必要�? {missing_columns}")
            return []
        
        # 计算成交量排�?        concept_data = concept_data.copy()
        concept_data['volume_rank'] = concept_data['volume'].rank(ascending=False, pct=True)
        
        for _, row in concept_data.iterrows():
            try:
                # 计算热度得分
                heat_score = self._calculate_heat_score(row)
                
                # 确定热度等级
                heat_level = self._determine_heat_level(heat_score)
                
                # 计算热度排名
                heat_rank = self._calculate_heat_rank(row, concept_data)
                
                concept_info = ConceptHeatInfo(
                    concept_name=row['concept_name'],
                    heat_score=heat_score,
                    heat_level=heat_level,
                    price_change_pct=row['pct_chg'],
                    volume_rank=heat_rank,
                    trend_signal='neutral',  # 默认中性信�?                    macd_signal=None,
                )
                
                results.append(concept_info)
                
            except Exception as e:
                logger.error(f"分析概念 {row.get('concept_name', 'unknown')} 失败: {e}")
                continue
        
        # 按热度得分排�?        results.sort(key=lambda x: x.heat_score, reverse=True)
        
        return results
    
    def predict_concept_trend(
        self,
        concept_data: pd.DataFrame,
        concept_name: str,
    ) -> dict[str, Any]:
        """
        预测概念板块趋势
        整合原analysis.py中的predict_concept_trend函数能力
        """
        
        try:
            # 筛选指定概念的数据
            concept_df = concept_data[concept_data['concept_name'] == concept_name].copy()
            
            if concept_df.empty:
                logger.warning(f"未找到概�?{concept_name} 的数�?)
                return self._get_default_trend_result()
            
            # 确保数据按时间排�?            if 'date' in concept_df.columns:
                concept_df = concept_df.sort_values('date')
            
            # 计算移动平均�?            short_ma = concept_df['close'].rolling(window=self.config.short_ma_period).mean()
            long_ma = concept_df['close'].rolling(window=self.config.long_ma_period).mean()
            
            # 计算MACD
            macd_result = self._calculate_macd(concept_df['close'])
            
            # 判断趋势方向
            trend_direction = self._determine_trend_direction(short_ma, long_ma, macd_result)
            
            # 计算趋势强度
            trend_strength = self._calculate_trend_strength(short_ma, long_ma)
            
            # 生成信号
            signal = self._generate_trend_signal(trend_direction, trend_strength, macd_result)
            
            return {
                'concept_name': concept_name,
                'trend_direction': trend_direction,
                'trend_strength': trend_strength,
                'signal': signal,
                'ma_short': short_ma.iloc[-1] if not short_ma.empty else None,
                'ma_long': long_ma.iloc[-1] if not long_ma.empty else None,
                'macd': macd_result.get('macd', 0.0),
                'dif': macd_result.get('dif', 0.0),
                'dea': macd_result.get('dea', 0.0),
            }
            
        except Exception as e:
            logger.error(f"概念趋势预测失败: {e}")
            return self._get_default_trend_result()
    
    def predict_all_concept_trends(
        self,
        concept_data: pd.DataFrame,
        lookback_period: int = 20,
    ) -> pd.DataFrame:
        """
        预测所有概念板块趋�?        完全整合原analysis.py中的predict_concept_trend函数
        """
        
        try:
            if concept_data.empty:
                logger.warning("概念数据为空")
                return pd.DataFrame()
            
            # 确保必要的列存在
            required_columns = ['concept_name', 'close', 'date']
            missing_columns = [col for col in required_columns if col not in concept_data.columns]
            if missing_columns:
                logger.error(f"缺少必要�? {missing_columns}")
                return concept_data
            
            # 按概念和日期排序
            concept_data = concept_data.sort_values(['concept_name', 'date'])
            
            # 计算移动平均�?            concept_data['ma_short'] = (
                concept_data.groupby('concept_name')['close']
                .rolling(window=5, min_periods=1)
                .mean()
                .reset_index(level=0, drop=True)
            )
            concept_data['ma_long'] = (
                concept_data.groupby('concept_name')['close']
                .rolling(window=lookback_period, min_periods=1)
                .mean()
                .reset_index(level=0, drop=True)
            )
            
            # 计算MACD
            ema12 = concept_data.groupby('concept_name')['close'].ewm(span=12, adjust=False).mean()
            ema26 = concept_data.groupby('concept_name')['close'].ewm(span=26, adjust=False).mean()
            concept_data['dif'] = (ema12 - ema26).reset_index(level=0, drop=True)
            concept_data['dea'] = (
                concept_data.groupby('concept_name')['dif']
                .ewm(span=9, adjust=False)
                .mean()
                .reset_index(level=0, drop=True)
            )
            concept_data['macd'] = (concept_data['dif'] - concept_data['dea']) * 2
            
            # 综合判断趋势
            concept_data['trend'] = 'neutral'
            concept_data.loc[
                (concept_data['ma_short'] > concept_data['ma_long']) & (concept_data['macd'] > 0),
                'trend'
            ] = 'up'
            concept_data.loc[
                (concept_data['ma_short'] < concept_data['ma_long']) & (concept_data['macd'] < 0),
                'trend'
            ] = 'down'
            
            logger.info(f"预测�?{concept_data['concept_name'].nunique()} 个概念的趋势")
            return concept_data
             
        except Exception as e:
            logger.error(f"概念趋势预测失败: {e}")
            return concept_data
    
    def _calculate_heat_score(self, concept_row: pd.Series) -> float:
        """计算热度得分"""
        
        # 价格变化得分
        price_score = concept_row['pct_chg'] * self.config.price_weight
        
        # 成交量得分（基于排名�?        volume_score = (1 - concept_row['volume_rank']) * 10 * self.config.volume_weight
        
        # 综合得分
        heat_score = price_score + volume_score
        
        return max(0.0, heat_score)
    
    def _determine_heat_level(self, heat_score: float) -> str:
        """确定热度等级"""
        if heat_score >= self.config.high_heat_threshold:
            return "high"
        elif heat_score >= self.config.medium_heat_threshold:
            return "medium"
        else:
            return "low"
    
    def _calculate_heat_rank(self, concept_row: pd.Series, all_concepts: pd.DataFrame) -> float:
        """计算热度排名"""
        # 基于涨跌幅和成交量的综合排名
        all_concepts = all_concepts.copy()
        all_concepts['heat_score'] = (
            all_concepts['pct_chg'] * self.config.price_weight +
            (1 - all_concepts['volume_rank']) * 10 * self.config.volume_weight
        )
        
        concept_heat = self._calculate_heat_score(concept_row)
        rank = (all_concepts['heat_score'] > concept_heat).sum() / len(all_concepts)
        
        return 1.0 - rank  # 转换为排名（1为最高）
    
    def _calculate_macd(self, prices: pd.Series) -> dict[str, float]:
        """计算MACD指标"""
        
        try:
            # 计算EMA
            ema_fast = prices.ewm(span=self.config.macd_fast).mean()
            ema_slow = prices.ewm(span=self.config.macd_slow).mean()
            
            # 计算MACD�?            macd_line = ema_fast - ema_slow
            
            # 计算信号�?            signal_line = macd_line.ewm(span=self.config.macd_signal).mean()
            
            # 计算柱状�?            histogram = macd_line - signal_line
            
            return {
                'macd': macd_line.iloc[-1] if not macd_line.empty else 0.0,
                'signal': signal_line.iloc[-1] if not signal_line.empty else 0.0,
                'histogram': histogram.iloc[-1] if not histogram.empty else 0.0,
            }
            
        except Exception as e:
            logger.error(f"计算MACD失败: {e}")
            return {'macd': 0.0, 'signal': 0.0, 'histogram': 0.0}
    
    def _determine_trend_direction(
        self,
        short_ma: pd.Series,
        long_ma: pd.Series,
        macd_result: dict[str, float],
    ) -> str:
        """判断趋势方向"""
        
        if short_ma.empty or long_ma.empty:
            return "neutral"
        
        # 基于移动平均�?        ma_signal = "neutral"
        if short_ma.iloc[-1] > long_ma.iloc[-1]:
            ma_signal = "up"
        elif short_ma.iloc[-1] < long_ma.iloc[-1]:
            ma_signal = "down"
        
        # 基于MACD
        macd_signal = "neutral"
        if macd_result['macd'] > macd_result['signal'] and macd_result['histogram'] > 0:
            macd_signal = "up"
        elif macd_result['macd'] < macd_result['signal'] and macd_result['histogram'] < 0:
            macd_signal = "down"
        
        # 综合判断
        if ma_signal == "up" and macd_signal == "up":
            return "up"
        elif ma_signal == "down" and macd_signal == "down":
            return "down"
        else:
            return "neutral"
    
    def _calculate_trend_strength(self, short_ma: pd.Series, long_ma: pd.Series) -> float:
        """计算趋势强度"""
        
        if short_ma.empty or long_ma.empty:
            return 0.0
        
        # 基于移动平均线的分离�?        divergence = abs(short_ma.iloc[-1] - long_ma.iloc[-1]) / long_ma.iloc[-1]
        
        return min(divergence * 10, 1.0)  # 归一化到[0, 1]
    
    def _generate_trend_signal(
        self,
        trend_direction: str,
        trend_strength: float,
        macd_result: dict[str, float],
    ) -> str:
        """生成趋势信号"""
        
        # 强趋势阈�?        strong_threshold = 0.5
        
        if trend_direction == "up" and trend_strength > strong_threshold:
            return "strong_bullish"
        elif trend_direction == "up":
            return "bullish"
        elif trend_direction == "down" and trend_strength > strong_threshold:
            return "strong_bearish"
        elif trend_direction == "down":
            return "bearish"
        else:
            return "neutral"
    
    def _get_default_trend_result(self) -> dict[str, Any]:
        """获取默认趋势结果"""
        return {
            'concept_name': '',
            'trend_direction': 'neutral',
            'trend_strength': 0.0,
            'signal': 'neutral',
            'short_ma': None,
            'long_ma': None,
            'macd': {'macd': 0.0, 'signal': 0.0, 'histogram': 0.0},
            'timestamp': datetime.now(),
        }


class MarketEnvironmentAnalyzer:
    """市场环境分析�?- 整合analysis.py的市场环境分析能�?""
    
    def __init__(self, config: MarketAnalysisConfig | None = None):
        self.config = config or MarketAnalysisConfig()
    
    def analyze_market_environment(
        self,
        index_data: pd.DataFrame,
        concept_heat_features: dict[str, float] | None = None,
    ) -> MarketEnvironmentScore:
        """
        分析市场环境类型概率分布
        整合原analysis.py中的analyze_market_environment函数能力
        """
        
        try:
            if index_data.empty:
                logger.warning("指数数据为空")
                return self._get_default_environment_score()
            
            # 分析趋势
            trend_analysis = self._analyze_trend(index_data)
            
            # 分析波动�?            volatility_analysis = self._analyze_volatility(index_data)
            
            # 分析成交�?            volume_analysis = self._analyze_volume(index_data)
            
            # 计算环境概率
            environment_probs = self._calculate_environment_probabilities(
                trend_analysis,
                volatility_analysis,
                volume_analysis,
                concept_heat_features,
            )
            
            # 确定主要环境
            main_environment = max(environment_probs, key=environment_probs.get)
            confidence = environment_probs[main_environment]
            
            # 确定波动率状�?            volatility_state = self._determine_volatility_state(volatility_analysis)
            
            # 确定趋势方向
            trend_direction = self._determine_trend_direction(trend_analysis)
            
            return MarketEnvironmentScore(
                environment=main_environment,
                confidence=confidence,
                probability_distribution=environment_probs,
                volatility_state=volatility_state,
                trend_direction=trend_direction,
                trend_strength=trend_analysis.get('strength', 0.0),
                timestamp=datetime.now()
            )
            
        except Exception as e:
            logger.error(f"市场环境分析失败: {e}")
            return self._get_default_environment_score()
    
    def _analyze_trend(self, index_data: pd.DataFrame) -> dict[str, float]:
        """分析趋势"""
        
        try:
            # 计算移动平均�?            short_ma = index_data['close'].rolling(window=self.config.short_ma_period).mean()
            long_ma = index_data['close'].rolling(window=self.config.long_ma_period).mean()
            
            # 趋势方向
            trend_direction = 0.0
            if not short_ma.empty and not long_ma.empty:
                if short_ma.iloc[-1] > long_ma.iloc[-1]:
                    trend_direction = 1.0
                elif short_ma.iloc[-1] < long_ma.iloc[-1]:
                    trend_direction = -1.0
            
            # 趋势强度
            trend_strength = 0.0
            if not short_ma.empty and not long_ma.empty and long_ma.iloc[-1] != 0:
                trend_strength = abs(short_ma.iloc[-1] - long_ma.iloc[-1]) / long_ma.iloc[-1]
            
            return {
                'direction': trend_direction,
                'strength': min(trend_strength, 1.0),
            }
            
        except Exception as e:
            logger.error(f"趋势分析失败: {e}")
            return {'direction': 0.0, 'strength': 0.0}
    
    def _analyze_volatility(self, index_data: pd.DataFrame) -> dict[str, float]:
        """分析波动�?""
        
        try:
            # 计算收益�?            returns = index_data['close'].pct_change().dropna()
            
            if returns.empty:
                return {'level': 0.0, 'state': 'medium'}
            
            # 计算历史波动�?            volatility = returns.rolling(window=self.config.volatility_window).std().iloc[-1]
            
            # 年化波动�?            annualized_vol = volatility * np.sqrt(252)
            
            # 波动性状�?            vol_state = 'medium'
            if annualized_vol > self.config.high_vol_threshold:
                vol_state = 'high'
            elif annualized_vol < self.config.low_vol_threshold:
                vol_state = 'low'
            
            return {
                'level': min(annualized_vol, 1.0),
                'state': vol_state,
            }
            
        except Exception as e:
            logger.error(f"波动性分析失�? {e}")
            return {'level': 0.0, 'state': 'medium'}
    
    def _analyze_volume(self, index_data: pd.DataFrame) -> dict[str, float]:
        """分析成交�?""
        
        try:
            if 'volume' not in index_data.columns:
                return {'surge': 0.0, 'trend': 'normal'}
            
            # 计算成交量移动平�?            volume_ma = index_data['volume'].rolling(window=self.config.volume_ma_period).mean()
            
            if volume_ma.empty:
                return {'surge': 0.0, 'trend': 'normal'}
            
            # 成交量激增程�?            current_volume = index_data['volume'].iloc[-1]
            avg_volume = volume_ma.iloc[-1]
            
            volume_surge = current_volume / avg_volume if avg_volume > 0 else 1.0
            
            # 成交量趋�?            volume_trend = 'normal'
            if volume_surge > self.config.volume_surge_threshold:
                volume_trend = 'surge'
            elif volume_surge < 0.5:
                volume_trend = 'low'
            
            return {
                'surge': min(volume_surge, 5.0),  # 限制最大�?                'trend': volume_trend,
            }
            
        except Exception as e:
            logger.error(f"成交量分析失�? {e}")
            return {'surge': 0.0, 'trend': 'normal'}
    
    def _calculate_environment_probabilities(
        self,
        trend_analysis: dict[str, float],
        volatility_analysis: dict[str, float],
        volume_analysis: dict[str, float],
        concept_heat_features: dict[str, float] | None = None,
    ) -> dict[MarketEnvironment, float]:
        """计算环境概率分布"""
        
        # 初始化概�?        probs = {env: 0.1 for env in MarketEnvironment}  # 基础概率
        
        # 基于趋势的概率调�?        trend_direction = trend_analysis['direction']
        trend_strength = trend_analysis['strength']
        
        if trend_direction > 0 and trend_strength > 0.3:
            probs[MarketEnvironment.TREND_UP] += 0.4
        elif trend_direction < 0 and trend_strength > 0.3:
            probs[MarketEnvironment.TREND_DOWN] += 0.4
        
        # 基于波动性的概率调整
        # 修复：移除未使用的vol_level变量
        # vol_level = volatility_analysis['level']
        vol_state = volatility_analysis['state']
        
        if vol_state == 'high':
            probs[MarketEnvironment.VOLATILE] += 0.3
        elif vol_state == 'low' and abs(trend_direction) < 0.3:
            probs[MarketEnvironment.RANGE_BOUND] += 0.3
        
        # 基于成交量的概率调整
        volume_surge = volume_analysis['surge']
        if volume_surge > 2.0:
            # 成交量激增，增加趋势环境概率
            if trend_direction > 0:
                probs[MarketEnvironment.TREND_UP] += 0.2
            elif trend_direction < 0:
                probs[MarketEnvironment.TREND_DOWN] += 0.2
            else:
                probs[MarketEnvironment.VOLATILE_SIDEWAYS] += 0.2
        
        # 基于概念热度的概率调�?        if concept_heat_features:
            avg_heat = concept_heat_features.get('avg_heat_score', 0.0)
            if avg_heat > 3.0:
                probs[MarketEnvironment.TREND_UP] += 0.1
            elif avg_heat < -3.0:
                probs[MarketEnvironment.TREND_DOWN] += 0.1
        
        # 归一化概�?        total_prob = sum(probs.values())
        if total_prob > 0:
            probs = {env: prob / total_prob for env, prob in probs.items()}
        
        return probs
    
    def _get_default_environment_distribution(self) -> dict[MarketEnvironment, float]:
        """获取默认环境分布"""
        return {env: 0.2 for env in MarketEnvironment}
    
    def _get_default_environment_score(self) -> MarketEnvironmentScore:
        """获取默认环境评分"""
        from share.types.market_environment_types import TrendDirection, VolatilityState
        
        default_distribution = self._get_default_environment_distribution()
        return MarketEnvironmentScore(
            environment=MarketEnvironment.NEUTRAL,
            confidence=0.2,
            probability_distribution=default_distribution,
            volatility_state=VolatilityState.MEDIUM,
            trend_direction=TrendDirection.SIDEWAYS,
            trend_strength=0.0,
            timestamp=datetime.now()
        )
    
    def _determine_volatility_state(
        self, 
        volatility_analysis: dict[str, float]
    ) -> 'VolatilityState':
        """确定波动率状�?""
        from share.types.market_environment_types import VolatilityState
        
        volatility = volatility_analysis.get('volatility', 0.0)
        if volatility > 0.03:
            return VolatilityState.HIGH
        elif volatility > 0.015:
            return VolatilityState.MEDIUM
        else:
            return VolatilityState.LOW
    
    def _determine_trend_direction(self, trend_analysis: dict[str, float]) -> 'TrendDirection':
        """确定趋势方向"""
        from share.types.market_environment_types import TrendDirection
        
        trend_direction = trend_analysis.get('direction', 0.0)
        if trend_direction > 0.1:
            return TrendDirection.UPWARD
        elif trend_direction < -0.1:
            return TrendDirection.DOWNWARD
        else:
            return TrendDirection.SIDEWAYS


class MarketDatasetAdapter:
    """市场数据集适配�?- 整合datasets.py的数据集能力"""
    
    def __init__(self, context_window: int = 30, prediction_window: int = 1):
        self.context_window = context_window
        self.prediction_window = prediction_window
    
    def create_time_series_dataset(
        self,
        data: pd.DataFrame,
        target_column: str = 'close',
        feature_columns: list[str] | None = None,
    ) -> 'TimeSeriesDataset':
        """
        创建时间序列数据�?        整合原datasets.py中的MarketDataset能力
        """
        
        return TimeSeriesDataset(
            data=data,
            target_column=target_column,
            feature_columns=feature_columns,
            context_window=self.context_window,
            prediction_window=self.prediction_window,
        )
    
    def create_minute_dataset(
        self,
        data: pd.DataFrame,
        frequency: str = '30min',
        target_column: str = 'close',
        feature_columns: list[str] | None = None,
    ) -> 'MinuteDataset':
        """
        创建分钟级数据集
        整合原datasets.py中的MarketMinuteDataset能力
        """
        
        return MinuteDataset(
            data=data,
            frequency=frequency,
            target_column=target_column,
            feature_columns=feature_columns,
            context_window=self.context_window,
            prediction_window=self.prediction_window,
        )


class TimeSeriesDataset(Dataset):
    """时间序列数据�?- 适配原MarketDataset"""
    
    def __init__(
        self,
        data: pd.DataFrame,
        target_column: str = 'close',
        feature_columns: list[str] | None = None,
        context_window: int = 30,
        prediction_window: int = 1,
    ):
        self.data = data.copy()
        self.target_column = target_column
        self.feature_columns = feature_columns or [
            col for col in data.columns if col != target_column
        ]
        self.context_window = context_window
        self.prediction_window = prediction_window
        
        # 准备数据
        self._prepare_data()
    
    def _prepare_data(self):
        """准备数据"""
        
        # 确保数据按时间排�?        if 'date' in self.data.columns:
            self.data = self.data.sort_values('date')
        
        # 提取特征和目�?        self.features = self.data[self.feature_columns].values
        self.targets = self.data[self.target_column].values
        
        # 计算有效样本数量
        self.valid_length = len(self.data) - self.context_window - self.prediction_window + 1
        
        if self.valid_length <= 0:
            min_samples = self.context_window + self.prediction_window
            raise ValueError(f"数据长度不足，需要至�?{min_samples} 个样�?)
    
    def __len__(self) -> int:
        return max(0, self.valid_length)
    
    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor]:
        if idx >= self.valid_length:
            raise IndexError(f"索引 {idx} 超出范围 {self.valid_length}")
        
        # 提取上下文窗口的特征
        context_features = self.features[idx:idx + self.context_window]
        
        # 提取预测窗口的目�?        target_start = idx + self.context_window
        target_end = target_start + self.prediction_window
        prediction_targets = self.targets[target_start:target_end]
        
        return (
            torch.FloatTensor(context_features),
            torch.FloatTensor(prediction_targets),
        )
    
    def get_feature_names(self) -> list[str]:
        """获取特征名称"""
        return self.feature_columns.copy()
    
    def get_data_info(self) -> dict[str, Any]:
        """获取数据信息"""
        return {
            'total_samples': len(self.data),
            'valid_samples': self.valid_length,
            'feature_count': len(self.feature_columns),
            'context_window': self.context_window,
            'prediction_window': self.prediction_window,
            'feature_names': self.feature_columns,
        }


class MinuteDataset(TimeSeriesDataset):
    """分钟级数据集 - 适配原MarketMinuteDataset"""
    
    def __init__(
        self,
        data: pd.DataFrame,
        frequency: str = '30min',
        target_column: str = 'close',
        feature_columns: list[str] | None = None,
        context_window: int = 30,
        prediction_window: int = 1,
    ):
        self.frequency = frequency
        
        # 重采样数据到指定频率
        if 'date' in data.columns:
            data = data.set_index('date')
        
        # 重采�?        resampled_data = self._resample_data(data, frequency)
        
        super().__init__(
            data=resampled_data,
            target_column=target_column,
            feature_columns=feature_columns,
            context_window=context_window,
            prediction_window=prediction_window,
        )
    
    def _resample_data(self, data: pd.DataFrame, frequency: str) -> pd.DataFrame:
        """重采样数�?""
        
        try:
            # 定义重采样规�?            agg_rules = {
                'open': 'first',
                'high': 'max',
                'low': 'min',
                'close': 'last',
                'volume': 'sum',
            }
            
            # 只对存在的列进行重采�?            available_rules = {col: rule for col, rule in agg_rules.items() if col in data.columns}
            
            # 对其他数值列使用平均�?            for col in data.select_dtypes(include=[np.number]).columns:
                if col not in available_rules:
                    available_rules[col] = 'mean'
            
            # 执行重采�?            resampled = data.resample(frequency).agg(available_rules)
            
            # 删除NaN�?            resampled = resampled.dropna()
            
            # 重置索引
            resampled = resampled.reset_index()
            
            return resampled
            
        except Exception as e:
            logger.error(f"数据重采样失�? {e}")
            return data.reset_index() if hasattr(data, 'index') else data
    
    def get_data_info(self) -> dict[str, Any]:
        """获取数据信息"""
        info = super().get_data_info()
        info['frequency'] = self.frequency
        return info


# 向后兼容的别�?Market15minDataset = MinuteDataset  # 兼容旧的Market15minDataset
