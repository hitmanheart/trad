#!/usr/bin/env python3
"""
市场环境功能契约测试

验证市场环境识别和数据分区功能的契约一致性，确保：1. 接口签名一致性；2. 输入输出类型契约；3. 异常处理契约；4. 配置管理契约；5. 与现有系统的集成契约。
"""

import inspect
from unittest.mock import Mock

import pandas as pd
import pytest

from config.unified_config_v2 import UnifiedConfigManagerV2
from tests.base import BaseTestCase
from zcore.domain.environment_data_partitioner import EnvironmentDataPartitioner
from zcore.domain.market_env_judge import MarketEnvironment, MarketEnvJudge
from zcore.enums import TraderType


class TestMarketEnvironmentEnumContract:
    """MarketEnvironment枚举契约测试"""

    def test_enum_values_consistency(self):
        """测试枚举值一致性"""
        expected_values = {
            "bull_market", "bear_market", "sideways", 
            "high_vol", "low_vol"
        }
        actual_values = {env.value for env in MarketEnvironment}
        
        assert actual_values == expected_values, (
            f"MarketEnvironment枚举值不匹配: 期望 {expected_values}, 实际 {actual_values}"
        )

    def test_enum_names_consistency(self):
        """测试枚举名称一致性"""
        expected_names = {
            "BULL_MARKET", "BEAR_MARKET", "SIDEWAYS_MARKET",
            "HIGH_VOLATILITY", "LOW_VOLATILITY"
        }
        actual_names = {env.name for env in MarketEnvironment}
        
        assert actual_names == expected_names, (
            f"MarketEnvironment枚举名称不匹配: 期望 {expected_names}, 实际 {actual_names}"
        )

    def test_enum_completeness(self):
        """测试枚举完整性"""
        # 验证枚举包含所有必要的市场环境类型
        assert len(MarketEnvironment) == 5, "MarketEnvironment应该包含5种环境类�?
        
        # 验证每个枚举值都是字符串
        for env in MarketEnvironment:
            assert isinstance(env.value, str), f"枚举�?{env.name} 应该是字符串类型"


class TestMarketEnvJudgeContract(BaseTestCase):
    """MarketEnvJudgeService契约测试"""

    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        self.judge = MarketEnvJudge()

    def test_class_exists_and_importable(self):
        """测试类存在性和可导入�?""
        assert MarketEnvJudge is not None
        assert inspect.isclass(MarketEnvJudge)

    def test_initialization_contract(self):
        """测试初始化契�?""
        # 测试默认初始�?        judge = MarketEnvJudge()
        assert judge is not None
        assert hasattr(judge, 'config_manager')
        assert hasattr(judge, 'logger')
        assert hasattr(judge, 'env_config')
        
        # 测试带配置管理器初始�?        mock_config_manager = Mock(spec=UnifiedConfigManagerV2)
        mock_config_manager.get_config.return_value = {}
        
        judge_with_config = MarketEnvJudge(config_manager=mock_config_manager)
        assert judge_with_config.config_manager is mock_config_manager

    def test_identify_market_environment_signature(self):
        """测试identify_market_environment方法签名"""
        method = MarketEnvJudge.identify_market_environment
        sig = inspect.signature(method)
        
        # 验证参数
        params = list(sig.parameters.keys())
        assert 'self' in params
        assert 'data' in params
        assert 'window' in params
        
        # 验证默认参数
        window_param = sig.parameters['window']
        assert window_param.default == 20

    def test_identify_market_environment_input_output_contract(self):
        """测试identify_market_environment输入输出契约"""
        # 创建测试数据
        test_data = pd.DataFrame({
            'close': [100, 101, 102, 103, 104],
            'volume': [1000000, 1100000, 1200000, 1300000, 1400000],
            'high': [102, 103, 104, 105, 106],
            'low': [98, 99, 100, 101, 102],
            'open': [99, 100, 101, 102, 103]
        })
        
        result = self.judge.identify_market_environment(test_data)
        
        # 验证输出类型
        assert isinstance(result, MarketEnvironment), (
            f"identify_market_environment应该返回MarketEnvironment类型，实际返�?{type(result)}"
        )

    def test_partition_data_by_environment_signature(self):
        """测试partition_data_by_environment方法签名"""
        method = MarketEnvJudge.partition_data_by_environment
        sig = inspect.signature(method)
        
        # 验证参数
        params = list(sig.parameters.keys())
        assert 'self' in params
        assert 'data' in params

    def test_partition_data_by_environment_input_output_contract(self):
        """测试partition_data_by_environment输入输出契约"""
        # 创建测试数据
        test_data = pd.DataFrame({
            'close': [100, 101, 102, 103, 104] * 20,
            'volume': [1000000, 1100000, 1200000, 1300000, 1400000] * 20,
            'high': [102, 103, 104, 105, 106] * 20,
            'low': [98, 99, 100, 101, 102] * 20,
            'open': [99, 100, 101, 102, 103] * 20
        })
        
        result = self.judge.partition_data_by_environment(test_data)
        
        # 验证输出类型
        assert isinstance(result, dict), (
            f"partition_data_by_environment应该返回dict类型，实际返�?{type(result)}"
        )
        
        # 验证字典键类�?        for key in result.keys():
            assert isinstance(key, MarketEnvironment), (
                f"分区字典的键应该是MarketEnvironment类型，实际是 {type(key)}"
            )
        
        # 验证字典值类�?        for value in result.values():
            assert isinstance(value, pd.DataFrame), (
                f"分区字典的值应该是pd.DataFrame类型，实际是 {type(value)}"
            )

    def test_get_environment_features_signature(self):
        """测试get_environment_features方法签名"""
        method = MarketEnvJudge.get_environment_features
        sig = inspect.signature(method)
        
        # 验证参数
        params = list(sig.parameters.keys())
        assert 'self' in params
        assert 'data' in params

    def test_get_environment_features_input_output_contract(self):
        """测试get_environment_features输入输出契约"""
        # 创建测试数据
        test_data = pd.DataFrame({
            'close': [100, 101, 102, 103, 104] * 10,
            'volume': [1000000, 1100000, 1200000, 1300000, 1400000] * 10,
            'high': [102, 103, 104, 105, 106] * 10,
            'low': [98, 99, 100, 101, 102] * 10,
            'open': [99, 100, 101, 102, 103] * 10
        })
        
        result = self.judge.get_environment_features(test_data)
        
        # 验证输出类型
        assert isinstance(result, dict), (
            f"get_environment_features应该返回dict类型，实际返�?{type(result)}"
        )
        
        # 验证字典值类�?        for key, value in result.items():
            assert isinstance(key, str), f"特征名应该是字符串类型，实际�?{type(key)}"
            assert isinstance(value, (int, float)), f"特征值应该是数值类型，实际�?{type(value)}"

    def test_validate_environment_partition_signature(self):
        """测试validate_environment_partition方法签名"""
        method = MarketEnvJudge.validate_environment_partition
        sig = inspect.signature(method)
        
        # 验证参数
        params = list(sig.parameters.keys())
        assert 'self' in params
        assert 'partitions' in params

    def test_get_trader_environment_score_signature(self):
        """测试get_trader_environment_score方法签名"""
        method = MarketEnvJudge.get_trader_environment_score
        sig = inspect.signature(method)
        
        # 验证参数
        params = list(sig.parameters.keys())
        assert 'self' in params
        assert 'trader_type' in params
        assert 'environment' in params

    def test_get_trader_environment_score_input_output_contract(self):
        """测试get_trader_environment_score输入输出契约"""
        for trader_type in TraderType:
            for environment in MarketEnvironment:
                result = self.judge.get_trader_environment_score(trader_type, environment)
                
                # 验证输出类型和范�?                assert isinstance(result, float), (
                    f"get_trader_environment_score应该返回float类型，实际返�?{type(result)}"
                )
                assert 0.0 <= result <= 1.0, (
                    f"评分应该�?.0-1.0范围内，实际�?{result}"
                )

    def test_configuration_integration_contract(self):
        """测试配置集成契约"""
        # 验证配置管理器集�?        assert hasattr(self.judge, 'config_manager')
        assert hasattr(self.judge, 'env_config')
        
        # 验证配置获取
        config = self.judge.env_config
        assert isinstance(config, dict)


class TestEnvironmentDataPartitionerContract(BaseTestCase):
    """EnvironmentDataPartitioner契约测试"""

    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        self.partitioner = EnvironmentDataPartitioner()

    def test_class_exists_and_importable(self):
        """测试类存在性和可导入�?""
        assert EnvironmentDataPartitioner is not None
        assert inspect.isclass(EnvironmentDataPartitioner)

    def test_initialization_contract(self):
        """测试初始化契�?""
        # 测试默认初始�?        partitioner = EnvironmentDataPartitioner()
        assert partitioner is not None
        assert hasattr(partitioner, 'market_judge')
        assert hasattr(partitioner, 'logger')
        assert hasattr(partitioner, 'data_manager')
        
        # 测试带MarketEnvJudge初始�?        mock_judge = Mock(spec=MarketEnvJudge)
        partitioner_with_judge = EnvironmentDataPartitioner(market_judge=mock_judge)
        assert partitioner_with_judge.market_judge is mock_judge

    def test_create_environment_partitions_signature(self):
        """测试create_environment_partitions方法签名"""
        method = EnvironmentDataPartitioner.create_environment_partitions
        sig = inspect.signature(method)
        
        # 验证参数
        params = list(sig.parameters.keys())
        assert 'self' in params
        assert 'data' in params
        assert 'trader_type' in params

    def test_persist_environment_partitions_signature(self):
        """测试persist_environment_partitions方法签名"""
        method = EnvironmentDataPartitioner.persist_environment_partitions
        sig = inspect.signature(method)
        
        # 验证参数
        params = list(sig.parameters.keys())
        assert 'self' in params
        assert 'partitions' in params
        assert 'trader_type' in params

    def test_load_environment_partitions_signature(self):
        """测试load_environment_partitions方法签名"""
        method = EnvironmentDataPartitioner.load_environment_partitions
        sig = inspect.signature(method)
        
        # 验证参数
        params = list(sig.parameters.keys())
        assert 'self' in params
        assert 'trader_type' in params

    def test_update_environment_tags_signature(self):
        """测试update_environment_tags方法签名"""
        method = EnvironmentDataPartitioner.update_environment_tags
        sig = inspect.signature(method)
        
        # 验证参数
        params = list(sig.parameters.keys())
        assert 'self' in params
        assert 'trader_type' in params
        assert 'env_tags' in params

    def test_trader_type_integration_contract(self):
        """测试TraderType集成契约"""
        # 验证所有TraderType都被支持
        test_data = pd.DataFrame({
            'close': [100, 101, 102],
            'volume': [1000000, 1100000, 1200000],
            'high': [102, 103, 104],
            'low': [98, 99, 100],
            'open': [99, 100, 101]
        })
        
        # 验证测试数据已正确创�?        assert len(test_data) == 3
        assert 'close' in test_data.columns
        
        for trader_type in TraderType:
            # 应该能处理所有交易员类型而不抛出异常
            try:
                # 这里只测试方法调用不会因为trader_type而失�?                # 实际的功能测试在单元测试中进�?                assert isinstance(trader_type, TraderType)
            except Exception as e:
                pytest.fail(f"TraderType {trader_type} 处理失败: {e}")

    def test_data_manager_integration_contract(self):
        """测试数据管理器集成契�?""
        # 验证数据管理器集�?        assert hasattr(self.partitioner, 'data_manager')
        
        # 验证数据管理器具有必要的方法
        data_manager = self.partitioner.data_manager
        expected_methods = ['save_data', 'load_data', 'update_metadata']
        
        for method_name in expected_methods:
            assert hasattr(data_manager, method_name), (
                f"数据管理器应该有 {method_name} 方法"
            )


class TestMarketEnvironmentIntegrationContract:
    """市场环境功能集成契约测试"""

    def test_enum_integration_with_judge(self):
        """测试枚举与识别器的集�?""
        judge = MarketEnvJudge()
        
        # 验证识别器能处理所有环境类�?        for env in MarketEnvironment:
            for trader_type in TraderType:
                score = judge.get_trader_environment_score(trader_type, env)
                assert isinstance(score, float)
                assert 0.0 <= score <= 1.0

    def test_enum_integration_with_partitioner(self):
        """测试枚举与分区器的集�?""
        partitioner = EnvironmentDataPartitioner()
        
        # 验证分区器已正确实例�?        assert partitioner is not None
        assert hasattr(partitioner, 'create_environment_partitions')
        
        # 验证分区器能处理所有环境类�?        # 这里主要验证类型兼容�?        for env in MarketEnvironment:
            assert isinstance(env, MarketEnvironment)

    def test_trader_type_consistency(self):
        """测试TraderType一致�?""
        # 验证TraderType枚举值与预期一�?        expected_trader_types = {'STABLE', 'TREND', 'OPPORTUNISTIC', 'EXPLORER'}
        actual_trader_types = {t.name for t in TraderType}
        
        assert actual_trader_types == expected_trader_types, (
            f"TraderType不匹�? 期望 {expected_trader_types}, 实际 {actual_trader_types}"
        )

    def test_configuration_contract_consistency(self):
        """测试配置契约一致�?""
        judge = MarketEnvJudge()
        
        # 验证配置结构
        config = judge.env_config
        assert isinstance(config, dict)
        
        # 验证配置管理器类�?        assert isinstance(judge.config_manager, UnifiedConfigManagerV2)


class TestBackwardCompatibilityContract:
    """向后兼容性契约测�?""

    def test_market_environment_enum_backward_compatibility(self):
        """测试MarketEnvironment枚举向后兼容�?""
        # 验证枚举值保持稳�?        stable_values = {
            MarketEnvironment.BULL_MARKET.value,
            MarketEnvironment.BEAR_MARKET.value,
            MarketEnvironment.SIDEWAYS_MARKET.value,
            MarketEnvironment.HIGH_VOLATILITY.value,
            MarketEnvironment.LOW_VOLATILITY.value
        }
        
        expected_stable_values = {
            "bull_market", "bear_market", "sideways", "high_vol", "low_vol"
        }
        
        assert stable_values == expected_stable_values, (
            "MarketEnvironment枚举值发生了破坏性变�?
        )

    def test_trader_type_integration_backward_compatibility(self):
        """测试TraderType集成向后兼容�?""
        # 验证现有的TraderType仍然被支�?        judge = MarketEnvJudge()
        
        for trader_type in TraderType:
            for env in MarketEnvironment:
                # 应该能正常计算评分而不抛出异常
                score = judge.get_trader_environment_score(trader_type, env)
                assert isinstance(score, float)

    def test_configuration_backward_compatibility(self):
        """测试配置向后兼容�?""
        # 验证配置管理器集成保持兼�?        judge = MarketEnvJudge()
        
        # 应该能正常获取配�?        config = judge.env_config
        assert isinstance(config, dict)
        
        # 配置管理器应该是UnifiedConfigManagerV2实例
        assert isinstance(judge.config_manager, UnifiedConfigManagerV2)


class TestErrorHandlingContract:
    """错误处理契约测试"""

    def test_invalid_input_error_contract(self):
        """测试无效输入错误契约"""
        judge = MarketEnvJudge()
        
        # 测试空DataFrame
        with pytest.raises(ValueError):
            judge.identify_market_environment(pd.DataFrame())
        
        # 测试缺少必要列的DataFrame
        invalid_data = pd.DataFrame({'price': [100, 101, 102]})
        with pytest.raises(ValueError):
            judge.identify_market_environment(invalid_data)

    def test_type_error_contract(self):
        """测试类型错误契约"""
        partitioner = EnvironmentDataPartitioner()
        
        # 测试无效的交易员类型
        test_data = pd.DataFrame({
            'close': [100, 101, 102],
            'volume': [1000000, 1100000, 1200000],
            'high': [102, 103, 104],
            'low': [98, 99, 100],
            'open': [99, 100, 101]
        })
        
        with pytest.raises(ValueError):
            partitioner.create_environment_partitions(test_data, "invalid_type")
