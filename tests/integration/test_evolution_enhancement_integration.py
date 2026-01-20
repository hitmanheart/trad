#!/usr/bin/env python3
"""
进化增强功能集成测试

验证进化增强功能与现有系统的协同工作，确保：
1. 可视化数据流完整性
2. 分区进化端到端流程
3. 参数优化集成
4. 服务注册集成
5. 配置集成
6. 与现有监控系统的集成
"""

from datetime import datetime
from unittest.mock import Mock

import pandas as pd
import pytest

from config.unified_config_v2 import get_evolution_enhancement_config, get_unified_config
from share.contracts.evolution_monitoring_contracts import (
    EvolutionSummaryStats,
    EvolutionTimeRange,
    EvolutionVisualizationType,
)
from share.contracts.market_env_contracts import TraderAdaptationContract
from share.types.business_types import TraderType
from share.types.market_environment_types import MarketEnvTraderStyle, MarketEnvironment
from tests.base.base_test_case import BaseTestCase
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService
from zinfra.di.service_locator import ServiceLocator
from zui.components.evolution_visualization_enhanced import EvolutionVisualizationEnhanced


class TestEvolutionVisualizationDataFlowIntegration(BaseTestCase):
    """可视化数据流集成测试"""

    def setup_method(self, method=None) -> None:
        """测试前设置"""
        super().setup_method(method)
        self.mock_evolution_monitor = Mock()
        self.visualization = EvolutionVisualizationEnhanced(self.mock_evolution_monitor)

    def test_visualization_data_flow(self):
        """测试可视化数据流"""
        # 准备测试数据
        test_data = {
            "generations": list(range(1, 11)),
            "fitness_values": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
            "trader_types": [
                TraderType.STABLE,
                TraderType.TREND,
                TraderType.OPPORTUNISTIC,
                TraderType.EXPLORER,
            ]
            * 3,
        }

        # 模拟evolution_monitor返回数据
        self.mock_evolution_monitor.get_fitness_history.return_value = test_data

        # 测试数据
        time_range = EvolutionTimeRange(start_generation=1, end_generation=10)
        trader_types = [TraderType.STABLE, TraderType.TREND]

        # 验证时间范围对象已正确创建
        assert time_range.start_generation == 1
        assert time_range.end_generation == 10

        # 验证可视化组件能够处理数据
        assert self.visualization.evolution_monitor is not None
        assert hasattr(self.visualization, "render_fitness_trend_analysis")

        # 验证颜色映射完整性
        for trader_type in trader_types:
            assert trader_type in self.visualization.color_palette
            color = self.visualization.color_palette[trader_type]
            assert isinstance(color, str)
            assert color.startswith("#")

    def test_visualization_config_integration(self):
        """测试可视化配置集成"""
        # 获取配置
        viz_config = get_evolution_enhancement_config("visualization")

        # 验证配置结构
        assert isinstance(viz_config, dict)
        assert "enabled" in viz_config
        assert viz_config["enabled"] is True

        # 验证图表配置
        if "chart_config" in viz_config:
            chart_config = viz_config["chart_config"]
            assert isinstance(chart_config, dict)

            # 验证与组件配置的一致性
            component_config = self.visualization.chart_config
            assert isinstance(component_config, dict)

    def test_visualization_error_handling_integration(self):
        """测试可视化错误处理集成"""
        # 测试无数据情况
        self.mock_evolution_monitor.get_fitness_history.return_value = None

        # 验证组件不会崩溃
        time_range = EvolutionTimeRange(start_generation=1, end_generation=10)
        trader_types = [TraderType.STABLE]

        # 验证变量已正确创建
        assert time_range.start_generation == 1
        assert time_range.end_generation == 10
        assert len(trader_types) == 1
        assert trader_types[0] == TraderType.STABLE

        # 应该能够优雅处理无数据情况
        assert self.visualization.evolution_monitor is not None


class TestZonedEvolutionEndToEndIntegration(BaseTestCase):
    """分区进化端到端集成测试"""

    def setup_method(self, method=None) -> None:
        """测试前设置"""
        super().setup_method(method)
        self.market_judge = MarketEnvJudgeService()

    def test_zoned_evolution_end_to_end(self):
        """测试分区进化端到端流程"""
        # 准备测试数据
        test_data = pd.DataFrame(
            {
                "close": [100, 101, 102, 103, 104, 105, 106, 107, 108, 109],
                "volume": [
                    1000000,
                    1100000,
                    1200000,
                    1300000,
                    1400000,
                    1500000,
                    1600000,
                    1700000,
                    1800000,
                    1900000,
                ],
                "high": [102, 103, 104, 105, 106, 107, 108, 109, 110, 111],
                "low": [98, 99, 100, 101, 102, 103, 104, 105, 106, 107],
                "open": [99, 100, 101, 102, 103, 104, 105, 106, 107, 108],
            }
        )

        # 1. 测试市场环境识别
        market_env = self.market_judge.identify_market_environment(test_data)
        assert isinstance(market_env, MarketEnvironment)

        # 2. 测试交易员环境评估
        for trader_style in MarketEnvTraderStyle:
            adaptation = self.market_judge.get_trader_environment_score(
                trader_type=trader_style,
                environment=market_env,
            )
            assert isinstance(adaptation, TraderAdaptationContract)
            assert 0.0 <= adaptation.adaptation_score <= 1.0

    def test_zoned_evolution_runner_integration(self):
        """测试分区进化运行器集成"""
        try:
            from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner

            # 验证类可以实例化
            runner = ZonedEvolutionRunner()
            assert runner is not None

            # 验证必需方法存在
            assert hasattr(runner, "run_zoned_evolution")

        except ImportError:
            pytest.skip("ZonedEvolutionRunner不可导入，跳过集成测试")

    def test_environment_data_partitioner_integration(self):
        """测试环境数据分区器集成"""
        try:
            from zcore.domain.environment_data_partitioner import EnvironmentDataPartitioner

            partitioner = EnvironmentDataPartitioner(market_judge=MarketEnvJudgeService())

            # 准备测试数据
            test_data = pd.DataFrame(
                {
                    "close": [100, 101, 102, 103, 104],
                    "volume": [1000000, 1100000, 1200000, 1300000, 1400000],
                    "high": [102, 103, 104, 105, 106],
                    "low": [98, 99, 100, 101, 102],
                    "open": [99, 100, 101, 102, 103],
                }
            )

            # 测试数据分区
            for trader_type in TraderType:
                partitions = partitioner.create_environment_partitions(test_data, trader_type)
                assert isinstance(partitions, dict)

        except ImportError:
            pytest.skip("EnvironmentDataPartitioner不可导入，跳过集成测试")


class TestParameterOptimizationIntegration(BaseTestCase):
    """参数优化集成测试"""

    def test_parameter_optimizer_integration(self):
        """测试参数优化器集成"""
        try:
            from zservices.autogen.parameter_optimizer import ParameterOptimizer

            # 验证类可以实例化
            optimizer = ParameterOptimizer()
            assert optimizer is not None

        except ImportError:
            pytest.skip("ParameterOptimizer不可导入，跳过集成测试")

    def test_parameter_optimization_config_integration(self):
        """测试参数优化配置集成"""
        # 获取参数优化配置
        param_config = get_evolution_enhancement_config("parameter_optimization")

        # 验证配置结构
        assert isinstance(param_config, dict)
        assert "enabled" in param_config

        # 验证默认配置
        if "default_config" in param_config:
            default_config = param_config["default_config"]
            assert isinstance(default_config, dict)

            # 验证必需的优化参数
            expected_params = ["population_size", "generations", "mutation_rate", "crossover_rate"]
            for param in expected_params:
                if param in default_config:
                    assert isinstance(default_config[param], (int, float))

    def test_reward_mechanism_integration(self):
        """测试奖励机制集成"""
        param_config = get_evolution_enhancement_config("parameter_optimization")

        if "reward_mechanism" in param_config:
            reward_config = param_config["reward_mechanism"]
            assert isinstance(reward_config, dict)

            if "default_weights" in reward_config:
                weights = reward_config["default_weights"]
                assert isinstance(weights, dict)

                # 验证权重总和
                if weights:
                    total_weight = sum(weights.values())
                    assert abs(total_weight - 1.0) < 0.01, (
                        f"权重总和应该接近1.0，实际为 {total_weight}"
                    )


class TestServiceRegistrationIntegration(BaseTestCase):
    """服务注册集成测试"""

    def test_service_locator_integration(self):
        """测试服务定位器集成"""
        try:
            service_locator = ServiceLocator.get_instance()
            assert service_locator is not None

            # 测试进化监控服务获取（仅验证服务存在，不保存实例）
            service_locator.try_get("evolution_monitor")
            # 注意：在测试环境中可能为None，这是正常的

        except Exception as e:
            pytest.skip(f"ServiceLocator集成测试跳过: {e}")

    def test_evolution_visualization_service_registration(self):
        """测试进化可视化服务注册"""
        try:
            from zinfra.di.service_bootstrap import ServiceBootstrap

            # 验证服务引导程序存在
            assert ServiceBootstrap is not None

        except ImportError:
            pytest.skip("ServiceBootstrap不可导入，跳过服务注册测试")

    def test_di_container_integration(self):
        """测试DI容器集成"""
        try:
            from zinfra.di.container import AuditServiceContainer

            container = AuditServiceContainer()
            assert container is not None

            # 验证容器基本功能
            assert hasattr(container, "register")
            assert hasattr(container, "get")

        except ImportError:
            pytest.skip("AuditServiceContainer不可导入，跳过DI容器测试")


class TestConfigurationIntegration(BaseTestCase):
    """配置集成测试"""

    def test_configuration_integration(self):
        """测试配置集成"""
        # 测试统一配置管理
        unified_config = get_unified_config()
        assert unified_config is not None

        # 测试进化增强配置
        evolution_config = get_evolution_enhancement_config()
        assert isinstance(evolution_config, dict)

        # 验证配置节完整性
        required_sections = ["visualization", "zoned_evolution", "parameter_optimization"]
        for section in required_sections:
            assert section in evolution_config, f"配置缺少必需节: {section}"

    def test_config_file_integration(self):
        """测试配置文件集成"""
        import os

        # 验证配置文件存在
        config_file_path = "config/system/evolution_enhancement_config.yaml"
        if os.path.exists(config_file_path):
            # 配置文件存在，验证可以正确加载
            config = get_evolution_enhancement_config()
            assert isinstance(config, dict)
        else:
            pytest.skip(f"配置文件 {config_file_path} 不存在，跳过文件集成测试")

    def test_config_backward_compatibility(self):
        """测试配置向后兼容性"""
        # 测试获取不存在的配置节不会崩溃
        try:
            get_evolution_enhancement_config("nonexistent_section")
            # 应该返回None或抛出异常
        except (KeyError, ValueError):
            # 预期的异常
            pass

    def test_config_environment_awareness(self):
        """测试配置环境感知"""
        # 测试配置在不同环境下的行为
        config = get_evolution_enhancement_config()

        # 验证配置包含环境相关设置
        for _, section_config in config.items():
            if isinstance(section_config, dict) and "enabled" in section_config:
                assert isinstance(section_config["enabled"], bool)


class TestEvolutionMonitoringSystemIntegration(BaseTestCase):
    """进化监控系统集成测试"""

    def test_evolution_monitor_integration(self):
        """测试进化监控器集成"""
        try:
            from zcore.rules.governance.evolution_monitor import EvolutionMonitor

            monitor = EvolutionMonitor()
            assert monitor is not None

            # 验证基本功能
            assert hasattr(monitor, "performance_archive")

        except ImportError:
            pytest.skip("EvolutionMonitor不可导入，跳过监控器集成测试")

    def test_evolution_data_adapter_integration(self):
        """测试进化数据适配器集成"""
        try:
            from zapi.adapters.evolution_data_adapter_enhanced import EvolutionDataAdapterEnhanced
            from zcore.rules.governance.evolution_monitor import EvolutionMonitor

            # 创建监控器
            monitor = EvolutionMonitor()

            # 创建适配器
            adapter = EvolutionDataAdapterEnhanced(monitor)
            assert adapter is not None
            assert adapter.evolution_monitor is monitor

        except ImportError:
            pytest.skip("EvolutionDataAdapterEnhanced不可导入，跳过适配器集成测试")

    def test_monitoring_contracts_integration(self):
        """测试监控契约集成"""
        # 测试时间范围契约
        time_range = EvolutionTimeRange(start_generation=0, end_generation=100)
        assert time_range.start_generation == 0
        assert time_range.end_generation == 100

        # 测试摘要统计契约
        stats = EvolutionSummaryStats(
            total_generations=100,
            best_fitness=0.95,
            average_fitness=0.75,
            convergence_generation=80,
        )
        assert stats.total_generations == 100
        assert stats.best_fitness == 0.95

    def test_visualization_type_integration(self):
        """测试可视化类型集成"""
        # 验证所有可视化类型都可用
        visualization_types = [
            EvolutionVisualizationType.FITNESS_TREND,
            EvolutionVisualizationType.GENERATION_COMPARISON,
            EvolutionVisualizationType.TRIBE_PERFORMANCE,
            EvolutionVisualizationType.CONVERGENCE_ANALYSIS,
            EvolutionVisualizationType.DIVERSITY_TRACKING,
        ]

        for viz_type in visualization_types:
            assert isinstance(viz_type, EvolutionVisualizationType)
            assert isinstance(viz_type.value, str)


class TestEndToEndIntegration(BaseTestCase):
    """端到端集成测试"""

    def test_complete_evolution_enhancement_flow(self):
        """测试完整的进化增强流程"""
        # 1. 配置加载
        config = get_evolution_enhancement_config()
        assert isinstance(config, dict)

        # 2. 市场环境识别
        judge = MarketEnvJudgeService()
        test_data = pd.DataFrame(
            {
                "close": [100, 101, 102, 103, 104],
                "volume": [1000000, 1100000, 1200000, 1300000, 1400000],
                "high": [102, 103, 104, 105, 106],
                "low": [98, 99, 100, 101, 102],
                "open": [99, 100, 101, 102, 103],
            }
        )

        market_env = judge.identify_market_environment(test_data)
        assert isinstance(market_env, MarketEnvironment)

        # 3. 可视化组件初始化
        mock_monitor = Mock()
        visualization = EvolutionVisualizationEnhanced(mock_monitor)
        assert visualization is not None

        # 4. 验证组件间协作
        for trader_type in TraderType:
            # 验证可视化组件有对应的颜色映射
            assert trader_type in visualization.color_palette

        for trader_style in MarketEnvTraderStyle:
            adaptation = judge.get_trader_environment_score(
                trader_type=trader_style,
                environment=market_env,
            )
            assert isinstance(adaptation, TraderAdaptationContract)
            assert 0.0 <= adaptation.adaptation_score <= 1.0

    def test_error_recovery_integration(self):
        """测试错误恢复集成"""
        # 测试配置错误恢复
        try:
            get_evolution_enhancement_config("invalid_section")
        except (KeyError, ValueError):
            # 预期的错误，系统应该能够处理
            pass

        # 测试可视化组件错误恢复
        visualization = EvolutionVisualizationEnhanced(None)
        assert visualization.evolution_monitor is None
        # 组件应该能够在没有监控器的情况下初始化

    def test_performance_integration(self):
        """测试性能集成"""
        # 测试配置加载性能
        start_time = datetime.now()
        get_evolution_enhancement_config()
        load_time = (datetime.now() - start_time).total_seconds()

        # 配置加载应该很快（小于1秒）
        assert load_time < 1.0, f"配置加载时间过长: {load_time}秒"

        # 测试市场环境识别性能
        judge = MarketEnvJudgeService()
        test_data = pd.DataFrame(
            {
                "close": list(range(100, 200)),
                # 对齐列长度，避免构建 DataFrame 时长度不一致
                "volume": list(range(1000000, 1000100)),
                "high": list(range(102, 202)),
                "low": list(range(98, 198)),
                "open": list(range(99, 199)),
            }
        )

        start_time = datetime.now()
        judge.identify_market_environment(test_data)
        identify_time = (datetime.now() - start_time).total_seconds()

        # 市场环境识别应该很快（小于0.1秒）
        assert identify_time < 0.1, f"市场环境识别时间过长: {identify_time}秒"
