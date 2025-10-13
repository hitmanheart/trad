#!/usr/bin/env python3
"""
市场环境判断器工�?- 服务层适配�?提供向后兼容的MarketEnvJudge接口，内部使用MarketEnvJudgeService实现
"""

import logging
from datetime import datetime
from typing import Any

import pandas as pd

from share.types.market_environment_types import (
    ConceptHeatInfo,
    MarketEnvironment,
    MarketEnvironmentScore,
    MarketStateFeatures,
    TraderEnvironmentAdaptation,
    TraderType,
)
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService, ServiceConfig

logger = logging.getLogger(__name__)


class MarketEnvJudge:
    """
    市场环境判断�?- 向后兼容适配�?    
    保持与原 zcore.domain.market_env_judge.MarketEnvJudge 相同的接�?    内部使用 MarketEnvJudgeService 实现
    """
    
    def __init__(
        self,
        config_manager: Any = None,
        news_loader: Any = None,
        entity_extractor: Any = None,
        **kwargs
    ):
        """
        初始化市场环境判断器
        
        Args:
            config_manager: 配置管理器（向后兼容参数�?            news_loader: 新闻加载器（向后兼容参数�?            entity_extractor: 实体提取器（向后兼容参数�?            **kwargs: 其他参数
        """
        # 创建服务配置
        service_config = ServiceConfig()
        
        # 如果有配置管理器，尝试从中获取配�?        if config_manager:
            try:
                # 向后兼容：从旧配置管理器获取参数
                service_config.enable_cache = getattr(config_manager, 'enable_cache', True)
                service_config.cache_ttl_minutes = getattr(config_manager, 'cache_ttl_minutes', 30)
            except Exception as e:
                logger.warning(f"Failed to load config from config_manager: {e}")
        
        # 初始化内部服�?        self._service = MarketEnvJudgeService(config=service_config)
        
        # 保存向后兼容参数（如果需要的话）
        self._news_loader = news_loader
        self._entity_extractor = entity_extractor
        self.config_manager = config_manager
        
        # 向后兼容：从配置管理器获取环境配�?        if config_manager:
            try:
                self.env_config = config_manager.get_config("market_environment", {})
            except Exception as e:
                logger.warning(f"Failed to get market_environment config: {e}")
                self.env_config = {}
        else:
            self.env_config = {}
        
        # 设置日志�?        self.logger = logger
        
        logger.info("MarketEnvJudge adapter initialized with MarketEnvJudgeService backend")
    
    def identify_market_environment(
        self,
        price_data: pd.DataFrame,
        indicators: dict[str, Any] | None = None,
        **kwargs
    ) -> MarketEnvironment:
        """
        识别市场环境（向后兼容方法）
        
        Args:
            price_data: 价格数据
            indicators: 技术指�?            **kwargs: 其他参数
            
        Returns:
            市场环境类型
        """
        # 验证输入数据
        if price_data.empty:
            raise ValueError("价格数据不能为空")
        
        if 'close' not in price_data.columns:
            raise ValueError("价格数据必须包含 'close' �?)
        
        try:
            # 调用新服务的判断方法
            result = self._service.judge_market_state(
                index_data=price_data,
                concept_data=kwargs.get('concept_data'),
                macro_data=kwargs.get('macro_data'),
                industry_data=kwargs.get('industry_data'),
                timestamp=kwargs.get('timestamp')
            )
            return result.environment
        except Exception as e:
            logger.error(f"Error in identify_market_environment: {e}")
            return MarketEnvironment.NEUTRAL
    
    def judge_market_state(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
        timestamp: datetime | None = None,
    ) -> MarketEnvironmentScore:
        """
        判断市场状�?        
        Args:
            index_data: 指数数据
            concept_data: 概念板块数据
            macro_data: 宏观数据
            industry_data: 行业数据
            timestamp: 时间�?            
        Returns:
            市场环境评分结果
        """
        return self._service.judge_market_state(
            index_data=index_data,
            concept_data=concept_data,
            macro_data=macro_data,
            industry_data=industry_data,
            timestamp=timestamp
        )
    
    def get_trader_environment_score(
        self,
        trader_type: TraderType,
        environment: MarketEnvironment | None = None,
        timestamp: datetime | None = None,
        **kwargs
    ) -> TraderEnvironmentAdaptation:
        """
        获取交易员环境适应性评分（向后兼容方法�?        
        Args:
            trader_type: 交易员类�?            environment: 市场环境（可选，如果不提供会自动判断�?            timestamp: 时间�?            **kwargs: 其他参数，包括可能的市场数据
            
        Returns:
            交易员环境适应性评�?        """
        try:
            # 如果没有提供环境，需要先判断市场环境
            if environment is None:
                # 从kwargs中获取市场数据进行环境判�?                price_data = kwargs.get('price_data')
                if price_data is not None:
                    environment = self.identify_market_environment(price_data)
                else:
                    # 默认使用中性环�?                    environment = MarketEnvironment.NEUTRAL
            
            # 创建模拟的市场状态契�?            from share.contracts.market_env_judge_contracts import MarketEnvJudgeOutputContract
            mock_market_state = MarketEnvJudgeOutputContract(
                environment=environment,
                confidence=0.8,
                features={},
                timestamp=timestamp or datetime.now(),
                model_version="v1.0"
            )
            
            # 调用服务层方�?            result = self._service.get_trader_environment_score(
                trader_type=trader_type,
                market_state=mock_market_state
            )
            
            # 转换为向后兼容的返回格式
            return TraderEnvironmentAdaptation(
                trader_type=trader_type,
                environment=environment,
                adaptation_score=result.adaptation_score,
                performance_expectation=0.0,
                risk_level="medium",
                recommended_position_size=0.5
            )
            
        except Exception as e:
            logger.warning(f"获取交易员环境适应性评分失�? {e}")
            # 返回默认结果
            return TraderEnvironmentAdaptation(
                trader_type=trader_type,
                environment=environment or MarketEnvironment.NEUTRAL,
                adaptation_score=0.5,
                performance_expectation=0.0,
                risk_level="medium",
                recommended_position_size=0.5
            )
    
    def get_environment_features(
        self,
        price_data: pd.DataFrame,
        **kwargs
    ) -> dict[str, Any]:
        """
        获取环境特征（向后兼容方法）
        
        Args:
            price_data: 价格数据
            **kwargs: 其他参数
            
        Returns:
            环境特征字典
        """
        try:
            # 使用服务层的特征提取方法
            features_result = self._service.extract_market_features(
                index_data=price_data,
                concept_data=kwargs.get('concept_data'),
                macro_data=kwargs.get('macro_data'),
                industry_data=kwargs.get('industry_data')
            )
            
            # 转换为向后兼容的格式
            features = {}
            
            # 从技术指标中提取
            if (hasattr(features_result, 'technical_indicators') 
                and features_result.technical_indicators):
                tech_indicators = features_result.technical_indicators
                features['trend_return'] = tech_indicators.get('trend_return', 0.0)
                features['momentum'] = tech_indicators.get('momentum', 0.0)
            
            # 从波动性指标中提取
            if (hasattr(features_result, 'volatility_metrics') 
                and features_result.volatility_metrics):
                vol_metrics = features_result.volatility_metrics
                features['volatility'] = vol_metrics.get('volatility', 0.0)
            
            # 从成交量指标中提�?            if hasattr(features_result, 'volume_metrics') and features_result.volume_metrics:
                vol_metrics = features_result.volume_metrics
                features['volume_ratio'] = vol_metrics.get('volume_ratio', 1.0)
            
            # 确保所有必需的特征都存在
            return {
                'trend_return': features.get('trend_return', 0.0),
                'volatility': features.get('volatility', 0.0),
                'volume_ratio': features.get('volume_ratio', 1.0),
                'momentum': features.get('momentum', 0.0)
            }
            
        except Exception as e:
            logger.warning(f"获取环境特征失败: {e}")
            return {
                'trend_return': 0.0,
                'volatility': 0.0,
                'volume_ratio': 1.0,
                'momentum': 0.0
            }
    
    def partition_data_by_environment(
        self,
        data: pd.DataFrame,
        **kwargs
    ) -> dict[MarketEnvironment, pd.DataFrame]:
        """
        按市场环境对数据进行分区（向后兼容方法）
        
        Args:
            data: 输入数据
            **kwargs: 其他参数
            
        Returns:
            按环境分区的数据字典
        """
        try:
            # 简化实现：基于时间窗口判断环境并分�?            result = {}
            window_size = kwargs.get('window_size', 20)
            
            for i in range(0, len(data), window_size):
                window_data = data.iloc[i:i+window_size]
                if len(window_data) < 5:  # 数据太少跳过
                    continue
                
                # 判断该窗口的市场环境
                env = self.identify_market_environment(window_data)
                
                if env not in result:
                    result[env] = pd.DataFrame()
                
                result[env] = pd.concat([result[env], window_data])
            
            return result
        except Exception as e:
            logger.error(f"Error in partition_data_by_environment: {e}")
            return {MarketEnvironment.NEUTRAL: data}
    
    # 修复：移除重复的get_environment_features函数定义
    # 保留第一个版本，提供更完整的向后兼容功能
    
    def validate_environment_partition(
        self,
        partitioned_data: dict[MarketEnvironment, pd.DataFrame]
    ) -> bool:
        """
        验证环境分区有效性（向后兼容方法�?        
        Args:
            partitioned_data: 分区数据
            
        Returns:
            验证结果
        """
        try:
            if not partitioned_data:
                return False
            
            total_rows = sum(len(df) for df in partitioned_data.values())
            if total_rows == 0:
                return False
            
            # 检查每个分区是否有足够的数�?            for env, df in partitioned_data.items():
                if len(df) < 5:  # 最�?行数�?                    logger.warning(f"Environment {env} has insufficient data: {len(df)} rows")
            
            return True
        except Exception as e:
            logger.error(f"Error in validate_environment_partition: {e}")
            return False
    
    def get_trader_environment_affinity(
        self,
        trader_type: TraderType,
        environment: MarketEnvironment
    ) -> float:
        """
        获取交易员类型对特定环境的适应性（向后兼容方法�?        
        Args:
            trader_type: 交易员类�?            environment: 市场环境
            
        Returns:
            适应性评�?(0-1)
        """
        try:
            adaptation = self.get_trader_environment_score(
                trader_type=trader_type, 
                environment=environment
            )
            return adaptation.adaptation_score
        except Exception as e:
            logger.error(f"Error in get_trader_environment_affinity: {e}")
            return 0.5
    
    # 新增方法：直接暴露服务层的新功能
    def analyze_concept_heat(
        self,
        concept_data: pd.DataFrame,
        lookback_period: int = 20,
    ) -> list[ConceptHeatInfo]:
        """
        分析概念板块热度
        
        Args:
            concept_data: 概念板块数据
            lookback_period: 回看期间
            
        Returns:
            概念热度信息列表
        """
        return self._service.analyze_concept_heat(concept_data, lookback_period)
    
    def extract_market_features(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
    ) -> MarketStateFeatures:
        """
        提取市场状态特�?        
        Args:
            index_data: 指数数据
            concept_data: 概念板块数据
            macro_data: 宏观数据
            
        Returns:
            市场状态特�?        """
        return self._service.extract_market_features(index_data, concept_data, macro_data)
    
    def train(
        self,
        training_data: pd.DataFrame,
        features: list[str] | None = None,
        **kwargs,
    ) -> bool:
        """
        训练市场环境分类模型
        
        Args:
            training_data: 训练数据
            features: 特征列表
            **kwargs: 其他训练参数
            
        Returns:
            训练是否成功
        """
        return self._service.train(training_data, features, **kwargs)
    
    def save_model(self, model_path: str, version: str | None = None) -> bool:
        """
        保存模型
        
        Args:
            model_path: 模型保存路径
            version: 模型版本
            
        Returns:
            保存是否成功
        """
        return self._service.save_model(model_path, version)
    
    def load_model(self, model_path: str, version: str | None = None) -> bool:
        """
        加载模型
        
        Args:
            model_path: 模型路径
            version: 模型版本
            
        Returns:
            加载是否成功
        """
        return self._service.load_model(model_path, version)
    
    def get_model_info(self) -> dict[str, Any]:
        """
        获取模型信息
        
        Returns:
            模型信息字典
        """
        return self._service.get_model_info()
    
    def is_model_trained(self) -> bool:
        """
        检查模型是否已训练
        
        Returns:
            模型是否已训�?        """
        return self._service.is_model_trained()


# 工厂函数：提供便捷的创建方式
def create_market_env_judge(
    config_manager: Any = None,
    news_loader: Any = None,
    entity_extractor: Any = None,
    **kwargs
) -> MarketEnvJudge:
    """
    创建市场环境判断器实�?    
    Args:
        config_manager: 配置管理�?        news_loader: 新闻加载�?        entity_extractor: 实体提取�?        **kwargs: 其他参数
        
    Returns:
        市场环境判断器实�?    """
    return MarketEnvJudge(
        config_manager=config_manager,
        news_loader=news_loader,
        entity_extractor=entity_extractor,
        **kwargs
    )
