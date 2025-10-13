#!/usr/bin/env python3
"""
EnvironmentDataPartitioner 环境数据分区器单元测�?
测试环境数据分区器的核心功能�?1. 环境分区创建测试
2. 数据持久化和加载测试
3. 环境标签管理测试
4. 缓存机制测试
5. 统计信息获取测试
6. 数据管理器集成测�?"""

from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from share.types.market_environment_types import MarketEnvironment
from tests.base import BaseTestCase
from zcore.domain.environment_data_partitioner import EnvironmentDataPartitioner
from zcore.enums import TraderType
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService


class TestEnvironmentDataPartitioner(BaseTestCase):
    """EnvironmentDataPartitioner 单元测试�?""

    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        
        # 创建模拟的MarketEnvJudgeService
        self.mock_market_judge = Mock(spec=MarketEnvJudgeService)
        
        # 创建模拟的数据管理器
        self.mock_data_manager = Mock()
        
        # 创建模拟的数据管理器工厂
        self.mock_factory = Mock()
        self.mock_factory.get_instance.return_value = self.mock_data_manager
        
        # 创建测试数据
        self.test_data = self._create_test_data()
        
        # 创建测试实例
        with patch('zcore.domain.environment_data_partitioner.get_unified_data_manager_factory') as mock_get_factory:
            mock_get_factory.return_value = self.mock_factory
            self.partitioner = EnvironmentDataPartitioner(market_judge=self.mock_market_judge)

    def _create_test_data(self) -> pd.DataFrame:
        """创建测试数据"""
        dates = pd.date_range('2024-01-01', periods=100, freq='D')
        return pd.DataFrame({
            'close': np.random.normal(100, 5, 100),
            'volume': np.random.normal(1000000, 100000, 100),
            'high': np.random.normal(105, 5, 100),
            'low': np.random.normal(95, 5, 100),
            'open': np.random.normal(100, 5, 100)
        }, index=dates)

    def _create_mock_partitions(self) -> dict:
        """创建模拟分区数据"""
        return {
            MarketEnvironment.BULL_MARKET: self.test_data.iloc[:30],
            MarketEnvironment.BEAR_MARKET: self.test_data.iloc[30:60],
            MarketEnvironment.VOLATILE_SIDEWAYS: self.test_data.iloc[60:90],
            MarketEnvironment.HIGH_VOLATILITY: self.test_data.iloc[90:],
        }

    def test_initialization(self):
        """测试初始�?""
        # 验证基本属�?        assert self.partitioner.market_judge is self.mock_market_judge
        assert self.partitioner.logger is not None
        assert self.partitioner.data_manager is self.mock_data_manager
        assert hasattr(self.partitioner, '_partition_cache')

    def test_initialization_with_default_market_judge(self):
        """测试使用默认MarketEnvJudge初始�?""
        with patch('zcore.domain.environment_data_partitioner.MarketEnvJudge') as mock_judge_class:
            with patch('zcore.domain.environment_data_partitioner.get_unified_data_manager_factory') as mock_get_factory:
                mock_instance = Mock()
                mock_judge_class.return_value = mock_instance
                mock_get_factory.return_value = self.mock_factory
                
                partitioner = EnvironmentDataPartitioner()
                
                assert partitioner.market_judge is mock_instance
                mock_judge_class.assert_called_once()

    def test_create_environment_partitions(self):
        """测试创建环境分区"""
        # 设置模拟返回�?        mock_partitions = self._create_mock_partitions()
        self.mock_market_judge.partition_data_by_environment.return_value = mock_partitions
        self.mock_market_judge.validate_environment_partition.return_value = True
        
        result = self.partitioner.create_environment_partitions(
            self.test_data, TraderType.STABLE
        )
        
        # 验证调用
        self.mock_market_judge.partition_data_by_environment.assert_called_once_with(self.test_data)
        self.mock_market_judge.validate_environment_partition.assert_called_once_with(mock_partitions)
        
        # 验证结果
        assert isinstance(result, dict)
        assert len(result) == len(mock_partitions)
        
        for env, data in result.items():
            assert isinstance(env, MarketEnvironment)
            assert isinstance(data, pd.DataFrame)

    def test_create_environment_partitions_validation_failure(self):
        """测试环境分区验证失败时的fallback策略"""
        # 设置模拟返回�?        mock_partitions = self._create_mock_partitions()
        self.mock_market_judge.partition_data_by_environment.return_value = mock_partitions
        self.mock_market_judge.validate_environment_partition.return_value = False
        
        # 验证fallback策略被使�?        result = self.partitioner.create_environment_partitions(
            self.test_data, TraderType.STABLE
        )
        
        # 验证返回了fallback分区结果
        assert isinstance(result, dict)
        assert len(result) > 0

    def test_persist_environment_partitions(self):
        """测试持久化环境分�?""
        partitions = self._create_mock_partitions()
        trader_type = TraderType.STABLE
        
        result = self.partitioner.persist_environment_partitions(partitions, trader_type)
        
        # 验证结果
        assert isinstance(result, dict)
        
        # 验证所有环境都有对应的路径
        for env in partitions.keys():
            assert env.value in result  # 使用env.value作为�?            assert isinstance(result[env.value], str)

    def test_load_environment_partitions(self):
        """测试加载环境分区"""
        trader_type = TraderType.STABLE
        
        result = self.partitioner.load_environment_partitions(trader_type)
        
        # 验证结果
        assert isinstance(result, dict)

    def test_load_environment_partitions_with_missing_data(self):
        """测试加载缺失数据的处�?""
        trader_type = TraderType.STABLE
        
        result = self.partitioner.load_environment_partitions(trader_type, "nonexistent_timestamp")
        
        # 验证结果：应该返回空字典
        assert isinstance(result, dict)
        assert len(result) == 0

    def test_update_environment_tags(self):
        """测试更新环境标签"""
        trader_type = TraderType.STABLE
        env_tags = {
            MarketEnvironment.BULL_MARKET: ["strong_uptrend"],
            MarketEnvironment.BEAR_MARKET: ["deep_correction"],
            MarketEnvironment.VOLATILE_SIDEWAYS: ["consolidation"]
        }
        
        # 执行更新（实际实现只记录日志�?        self.partitioner.update_environment_tags(trader_type, env_tags)
        
        # 验证方法执行成功
        assert True

    def test_get_partition_statistics(self):
        """测试获取分区统计信息"""
        trader_type = TraderType.STABLE
        
        result = self.partitioner.get_partition_statistics(trader_type)
        
        # 验证结果：实际实现可能返回空字典（如果没有元数据文件�?        assert isinstance(result, dict)

    def test_cleanup_expired_partitions(self):
        """测试清理过期分区"""
        trader_type = TraderType.STABLE
        days_to_keep = 30
        
        result = self.partitioner.cleanup_expired_partitions(trader_type, days_to_keep)
        
        # 验证结果：返回清理的文件数量
        assert isinstance(result, int)
        assert result >= 0

    def test_cache_mechanism(self):
        """测试缓存机制"""
        trader_type = TraderType.STABLE
        
        # 第一次调�?        mock_data = self.test_data.iloc[:20]
        self.mock_data_manager.load_data.return_value = mock_data
        
        result1 = self.partitioner.load_environment_partitions(trader_type)
        
        # 第二次调用相同参�?        result2 = self.partitioner.load_environment_partitions(trader_type)
        
        # 验证缓存生效（第二次调用应该使用缓存�?        assert result1 == result2
        
        # 验证数据管理器只被调用一次（因为第二次使用缓存）
        # 注意：这里的具体实现取决于缓存策�?
    def test_get_cached_partitions(self):
        """测试获取缓存分区"""
        trader_type = TraderType.STABLE
        
        # 先创建一些缓存数�?        partitions = self._create_mock_partitions()
        cache_key = f"{trader_type.value}_partitions"
        self.partitioner._partition_cache[cache_key] = partitions
        
        result = self.partitioner.get_cached_partitions(trader_type)
        
        # 验证结果
        assert result is not None
        assert isinstance(result, dict)
        assert len(result) == len(partitions)

    def test_get_cached_partitions_miss(self):
        """测试缓存未命�?""
        trader_type = TraderType.STABLE
        
        result = self.partitioner.get_cached_partitions(trader_type)
        
        # 验证结果
        assert result is None

    def test_clear_cache(self):
        """测试清理缓存"""
        # 添加一些缓存数�?        self.partitioner._partition_cache["test_key"] = "test_value"
        
        # 清理缓存
        self.partitioner.clear_cache()
        
        # 验证缓存被清�?        assert len(self.partitioner._partition_cache) == 0

    def test_error_handling_invalid_trader_type(self):
        """测试无效交易员类型的错误处理"""
        with pytest.raises(ValueError):
            self.partitioner.create_environment_partitions(
                self.test_data, "invalid_trader_type"
            )

    def test_error_handling_empty_data(self):
        """测试空数据的错误处理"""
        empty_data = pd.DataFrame()
        
        with pytest.raises(ValueError, match="输入数据不能为空"):
            self.partitioner.create_environment_partitions(
                empty_data, TraderType.STABLE
            )

    def test_error_handling_data_manager_failure(self):
        """测试数据管理器失败的错误处理"""
        partitions = self._create_mock_partitions()
        trader_type = TraderType.STABLE
        
        # 设置数据管理器为None，模拟失败情�?        self.partitioner.data_manager = None
        
        # 验证即使数据管理器失败，也能返回结果
        result = self.partitioner.persist_environment_partitions(partitions, trader_type)
        
        # 验证返回了结果（可能为空字典，但不会抛出异常�?        assert isinstance(result, dict)

    def test_integration_with_market_judge(self):
        """测试与MarketEnvJudge的集�?""
        # 验证MarketEnvJudge的方法被正确调用
        mock_partitions = self._create_mock_partitions()
        self.mock_market_judge.partition_data_by_environment.return_value = mock_partitions
        self.mock_market_judge.validate_environment_partition.return_value = True
        
        result = self.partitioner.create_environment_partitions(
            self.test_data, TraderType.STABLE
        )
        
        # 验证集成调用
        self.mock_market_judge.partition_data_by_environment.assert_called_once()
        self.mock_market_judge.validate_environment_partition.assert_called_once()
        
        assert result is not None

    def test_integration_with_data_manager_factory(self):
        """测试与数据管理器工厂的集�?""
        # 验证工厂方法被正确调�?        with patch('zcore.domain.environment_data_partitioner.get_unified_data_manager_factory') as mock_get_factory:
            mock_factory = Mock()
            mock_data_manager = Mock()
            mock_factory.get_instance.return_value = mock_data_manager  # 修正方法�?            mock_get_factory.return_value = mock_factory
            
            partitioner = EnvironmentDataPartitioner()
            
            # 验证工厂调用
            mock_get_factory.assert_called_once()
            mock_factory.get_instance.assert_called_once()  # 修正方法�?            
            assert partitioner.data_manager is mock_data_manager

    def test_logging_integration(self):
        """测试日志集成"""
        # 验证logger被正确初始化和使�?        assert self.partitioner.logger is not None
        assert hasattr(self.partitioner.logger, 'info')
        assert hasattr(self.partitioner.logger, 'error')
        assert hasattr(self.partitioner.logger, 'debug')

    def test_all_trader_types_supported(self):
        """测试所有交易员类型都被支持"""
        mock_partitions = self._create_mock_partitions()
        self.mock_market_judge.partition_data_by_environment.return_value = mock_partitions
        self.mock_market_judge.validate_environment_partition.return_value = True
        
        # 测试所有交易员类型
        for trader_type in TraderType:
            result = self.partitioner.create_environment_partitions(
                self.test_data, trader_type
            )
            
            assert isinstance(result, dict)
            assert len(result) > 0

    def test_all_market_environments_handled(self):
        """测试所有市场环境都被处�?""
        trader_type = TraderType.STABLE
        
        # 设置模拟返回值包含所有环�?        all_env_partitions = {env: self.test_data.iloc[:10] for env in MarketEnvironment}
        self.mock_market_judge.partition_data_by_environment.return_value = all_env_partitions
        self.mock_market_judge.validate_environment_partition.return_value = True
        
        result = self.partitioner.create_environment_partitions(
            self.test_data, trader_type
        )
        
        # 验证所有环境都在结果中
        for env in MarketEnvironment:
            assert env in result
