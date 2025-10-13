#!/usr/bin/env python3
"""
MoE测试模块的pytest配置文件

提供共享的测试夹具、配置和工具函数
"""

from datetime import datetime
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest
import torch

from strategies.moe.feature_builder import FeatureMetadata, FeatureSet, FeatureType
from strategies.moe.interfaces import ExpertType


@pytest.fixture(scope="session")
def random_seed():
    """固定随机种子以确保测试可重现"""
    np.random.seed(42)
    torch.manual_seed(42)
    if torch.cuda.is_available():
        torch.cuda.manual_seed(42)
    return 42


@pytest.fixture(scope="session")
def sample_stock_codes():
    """提供测试用的股票代码列表"""
    return ['000001', '000002', '600000', '600036', '000858', '002415', '300059']


@pytest.fixture(scope="session")
def comprehensive_stock_data(sample_stock_codes, random_seed):
    """生成综合的股票测试数�?""
    dates = pd.date_range('2023-01-01', periods=100, freq='D')
    data = []
    
    for stock_code in sample_stock_codes:
        # 为每只股票生成基础价格
        base_price = 50 + hash(stock_code) % 50
        
        for i, date in enumerate(dates):
            # 生成价格序列（带趋势和波动）
            trend = 0.001 * i  # 轻微上升趋势
            volatility = np.random.randn() * 0.02
            price = base_price * (1 + trend + volatility)
            
            # 生成OHLC数据
            open_price = price * (1 + np.random.randn() * 0.005)
            high_price = price * (1 + abs(np.random.randn() * 0.01))
            low_price = price * (1 - abs(np.random.randn() * 0.01))
            close_price = price
            
            # 生成基本面数�?            pe_ratio = np.random.uniform(8, 40)
            pb_ratio = np.random.uniform(0.8, 4.0)
            roe = np.random.uniform(0.05, 0.25)
            debt_ratio = np.random.uniform(0.1, 0.7)
            
            # 生成成长性数�?            revenue_growth = np.random.uniform(-0.1, 0.3)
            profit_growth = np.random.uniform(-0.2, 0.5)
            
            # 生成成交量数�?            volume = np.random.randint(10000, 100000)
            
            data.append({
                'stock_code': stock_code,
                'date': date,
                'open': open_price,
                'high': high_price,
                'low': low_price,
                'close': close_price,
                'volume': volume,
                'pe_ratio': pe_ratio,
                'pb_ratio': pb_ratio,
                'roe': roe,
                'debt_ratio': debt_ratio,
                'revenue_growth': revenue_growth,
                'profit_growth': profit_growth,
                'market_cap': close_price * np.random.randint(1000000, 10000000),  # 市�?                'turnover_rate': np.random.uniform(0.01, 0.15),  # 换手�?                'amplitude': (high_price - low_price) / close_price,  # 振幅
            })
    
    return pd.DataFrame(data)


@pytest.fixture
def mock_unified_config():
    """提供标准的MoE配置Mock"""
    return {
        "moe": {
            "experts": {
                "enabled_types": ["trend", "value", "momentum", "volatility"],
                "num_experts": 4,
                "trend": {
                    "lookback_periods": [5, 10, 20],
                    "trend_threshold": 0.02
                },
                "value": {
                    "pe_threshold": 25,
                    "pb_threshold": 3.0,
                    "roe_threshold": 0.15
                },
                "momentum": {
                    "periods": [5, 10, 20],
                    "momentum_threshold": 0.05
                },
                "volatility": {
                    "lookback_period": 20,
                    "volatility_threshold": 0.3
                }
            },
            "gating_network": {
                "input_dim": 25,
                "hidden_dims": [128, 64, 32],
                "dropout_rate": 0.2,
                "gating_strategy": "softmax",
                "temperature": 1.0,
                "top_k": 2
            },
            "feature_engineering": {
                "enabled_features": ["technical", "fundamental", "market_env", "sentiment"],
                "technical": {
                    "indicators": ["rsi", "macd", "bollinger_bands", "ma", "ema"],
                    "periods": [5, 10, 20, 50],
                    "rsi_period": 14,
                    "macd_fast": 12,
                    "macd_slow": 26,
                    "macd_signal": 9,
                    "bb_period": 20,
                    "bb_std": 2
                },
                "fundamental": {
                    "ratios": ["pe", "pb", "roe", "debt_ratio", "current_ratio"],
                    "growth_metrics": ["revenue_growth", "profit_growth", "eps_growth"],
                    "profitability": ["gross_margin", "net_margin", "roa"]
                },
                "market_env": {
                    "market_indicators": ["market_trend", "sector_performance", "volatility_index"],
                    "correlation_period": 30
                },
                "sentiment": {
                    "sources": ["news", "social_media", "analyst_reports"],
                    "sentiment_period": 7
                },
                "normalization": {
                    "method": "z_score",
                    "clip_outliers": True,
                    "outlier_threshold": 3.0
                },
                "caching": {
                    "enabled": True,
                    "max_age_minutes": 30,
                    "max_cache_size": 1000
                }
            },
            "selection": {
                "aggregation_strategy": "weighted_average",
                "min_confidence": 0.6,
                "max_selections": 5,
                "diversity_threshold": 0.3,
                "sector_diversification": True,
                "risk_adjustment": True
            },
            "performance": {
                "batch_size": 32,
                "enable_gpu": False,
                "memory_limit_mb": 1024,
                "max_processing_time_seconds": 300
            },
            "monitoring": {
                "enable_metrics": True,
                "log_level": "INFO",
                "audit_trail": True,
                "performance_tracking": True
            }
        }
    }


@pytest.fixture
def mock_config_manager(mock_unified_config):
    """创建配置管理器Mock"""
    config_manager = Mock()
    config_manager.get_config.return_value = mock_unified_config["moe"]
    return config_manager


@pytest.fixture
def sample_feature_metadata():
    """提供样本特征元数�?""
    return [
        FeatureMetadata(
            name="rsi_14",
            feature_type=FeatureType.TECHNICAL,
            description="14期相对强弱指�?,
            data_type="float",
            valid_range=(0.0, 100.0),
            missing_value_strategy="interpolate",
            normalization_method="min_max",
            importance_score=0.8
        ),
        FeatureMetadata(
            name="pe_ratio",
            feature_type=FeatureType.FUNDAMENTAL,
            description="市盈�?,
            data_type="float",
            valid_range=(0.0, 100.0),
            missing_value_strategy="median",
            normalization_method="z_score",
            importance_score=0.7
        ),
        FeatureMetadata(
            name="market_sentiment",
            feature_type=FeatureType.SENTIMENT,
            description="市场情绪指数",
            data_type="float",
            valid_range=(-1.0, 1.0),
            missing_value_strategy="zero",
            normalization_method="none",
            importance_score=0.6
        )
    ]


@pytest.fixture
def sample_feature_set(sample_stock_codes, sample_feature_metadata):
    """创建样本特征集合"""
    num_stocks = len(sample_stock_codes)
    num_features = len(sample_feature_metadata)
    
    # 生成随机特征�?    features = torch.randn(num_stocks, num_features)
    
    return FeatureSet(
        features=features,
        metadata=sample_feature_metadata,
        timestamp=datetime.now(),
        trace_id="test_trace_001",
        quality_metrics={
            "completeness": 0.95,
            "consistency": 0.92,
            "accuracy": 0.88
        }
    )


@pytest.fixture
def mock_expert_predictions(sample_stock_codes):
    """生成模拟专家预测结果"""
    predictions = {}
    
    for expert_type in [ExpertType.TREND, ExpertType.VALUE, ExpertType.MOMENTUM, ExpertType.VOLATILITY]:
        expert_preds = {}
        for stock_code in sample_stock_codes:
            expert_preds[stock_code] = {
                'score': np.random.uniform(0.3, 0.9),
                'confidence': np.random.uniform(0.6, 0.95),
                'reasoning': f"{expert_type.value}专家对{stock_code}的分�?,
                'risk_level': np.random.choice(['low', 'medium', 'high']),
                'timestamp': datetime.now()
            }
        predictions[expert_type] = expert_preds
    
    return predictions


@pytest.fixture
def performance_test_data():
    """生成性能测试数据"""
    stock_codes = [f'{i:06d}' for i in range(100)]  # 100只股�?    dates = pd.date_range('2023-01-01', periods=252, freq='D')  # 一年数�?    
    data = []
    for stock_code in stock_codes:
        base_price = 50 + hash(stock_code) % 100
        
        for _i, date in enumerate(dates):
            price_change = np.random.randn() * 0.02
            price = base_price * (1 + 0.0001 * _i + price_change)  # 轻微趋势 + 随机波动
            
            data.append({
                'stock_code': stock_code,
                'date': date,
                'open': price * (1 + np.random.randn() * 0.005),
                'high': price * (1 + abs(np.random.randn() * 0.01)),
                'low': price * (1 - abs(np.random.randn() * 0.01)),
                'close': price,
                'volume': np.random.randint(10000, 1000000),
                'pe_ratio': np.random.uniform(5, 60),
                'pb_ratio': np.random.uniform(0.3, 8.0),
                'roe': np.random.uniform(0.01, 0.40),
                'debt_ratio': np.random.uniform(0.05, 0.90)
            })
    
    return pd.DataFrame(data)


@pytest.fixture
def minimal_config():
    """提供最小化配置用于快速测�?""
    return {
        "experts": {
            "enabled_types": ["trend", "value"],
            "num_experts": 2
        },
        "gating_network": {
            "input_dim": 10,
            "hidden_dims": [32, 16],
            "dropout_rate": 0.1
        },
        "feature_engineering": {
            "enabled_features": ["technical", "fundamental"],
            "technical": {
                "indicators": ["rsi", "ma"],
                "periods": [5, 10]
            },
            "fundamental": {
                "ratios": ["pe", "pb"]
            }
        },
        "selection": {
            "aggregation_strategy": "weighted_average",
            "max_selections": 3
        }
    }


class TestDataGenerator:
    """测试数据生成器工具类"""
    
    @staticmethod
    def generate_price_series(length: int, base_price: float = 100.0, 
                            trend: float = 0.001, volatility: float = 0.02) -> np.ndarray:
        """生成价格序列"""
        prices = [base_price]
        for _i in range(1, length):
            change = trend + np.random.randn() * volatility
            new_price = prices[-1] * (1 + change)
            prices.append(max(new_price, 0.01))  # 确保价格为正
        return np.array(prices)
    
    @staticmethod
    def generate_ohlcv_data(stock_codes: list[str], num_days: int = 100) -> pd.DataFrame:
        """生成OHLCV数据"""
        data = []
        dates = pd.date_range('2023-01-01', periods=num_days, freq='D')
        
        for stock_code in stock_codes:
            base_price = 50 + hash(stock_code) % 50
            prices = TestDataGenerator.generate_price_series(num_days, base_price)
            
            for _i, (date, close) in enumerate(zip(dates, prices, strict=False)):
                open_price = close * (1 + np.random.randn() * 0.005)
                high_price = max(open_price, close) * (1 + abs(np.random.randn() * 0.01))
                low_price = min(open_price, close) * (1 - abs(np.random.randn() * 0.01))
                volume = np.random.randint(10000, 100000)
                
                data.append({
                    'stock_code': stock_code,
                    'date': date,
                    'open': open_price,
                    'high': high_price,
                    'low': low_price,
                    'close': close,
                    'volume': volume
                })
        
        return pd.DataFrame(data)
    
    @staticmethod
    def generate_fundamental_data(stock_codes: list[str]) -> dict[str, dict[str, float]]:
        """生成基本面数�?""
        fundamental_data = {}
        
        for stock_code in stock_codes:
            fundamental_data[stock_code] = {
                'pe_ratio': np.random.uniform(8, 40),
                'pb_ratio': np.random.uniform(0.8, 4.0),
                'roe': np.random.uniform(0.05, 0.25),
                'debt_ratio': np.random.uniform(0.1, 0.7),
                'revenue_growth': np.random.uniform(-0.1, 0.3),
                'profit_growth': np.random.uniform(-0.2, 0.5),
                'gross_margin': np.random.uniform(0.1, 0.6),
                'net_margin': np.random.uniform(0.02, 0.25)
            }
        
        return fundamental_data


class MockHelper:
    """Mock辅助工具�?""
    
    @staticmethod
    def create_mock_expert(expert_type: ExpertType, is_trained: bool = True):
        """创建Mock专家模型"""
        mock_expert = Mock()
        mock_expert.expert_type = expert_type
        mock_expert.is_trained = is_trained
        mock_expert.model_version = "1.0.0"
        
        def mock_predict(data, stock_codes):
            predictions = {}
            for stock_code in stock_codes:
                predictions[stock_code] = {
                    'score': np.random.uniform(0.3, 0.9),
                    'confidence': np.random.uniform(0.6, 0.95),
                    'reasoning': f"{expert_type.value}专家预测",
                    'risk_level': np.random.choice(['low', 'medium', 'high'])
                }
            return predictions
        
        mock_expert.predict = mock_predict
        return mock_expert
    
    @staticmethod
    def create_mock_gating_network(num_experts: int = 4):
        """创建Mock门控网络"""
        mock_gating = Mock()
        
        def mock_forward(features):
            batch_size = features.shape[0]
            # 生成随机权重并归一�?            weights = torch.rand(batch_size, num_experts)
            weights = torch.softmax(weights, dim=1)
            return weights
        
        mock_gating.forward = mock_forward
        mock_gating.__call__ = mock_forward
        return mock_gating


# 性能测试相关的夹�?@pytest.fixture
def performance_benchmark():
    """性能基准测试配置"""
    return {
        'max_processing_time': 30.0,  # 最大处理时间（秒）
        'max_memory_growth': 500,     # 最大内存增长（MB�?        'min_throughput': 10,         # 最小吞吐量（股�?秒）
        'max_error_rate': 0.01        # 最大错误率
    }


@pytest.fixture(autouse=True)
def cleanup_after_test():
    """测试后清�?""
    yield
    # 清理PyTorch缓存
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    
    # 清理numpy随机状态（可选）
    # np.random.seed(None)


# 标记定义
def pytest_configure(config):
    """pytest配置"""
    config.addinivalue_line(
        "markers", "slow: 标记慢速测�?
    )
    config.addinivalue_line(
        "markers", "integration: 标记集成测试"
    )
    config.addinivalue_line(
        "markers", "performance: 标记性能测试"
    )
    config.addinivalue_line(
        "markers", "unit: 标记单元测试"
    )
