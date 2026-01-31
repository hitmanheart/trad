#!/usr/bin/env python3
"""
进化增强功能契约测试

验证进化增强功能的接口契约正确实现，确保：
1. 接口签名一致
2. 输入输出类型契约
3. 异常处理契约
4. 配置管理契约
5. 与现有系统的集成契约
"""

import inspect
from unittest.mock import Mock

import pandas as pd
import pytest

from config.unified_config_v2 import get_evolution_enhancement_config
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
from zui.components.evolution_visualization_enhanced import EvolutionVisualizationEnhanced


class TestEvolutionVisualizationEnhancedContracts(BaseTestCase):
    """进化可视化增强组件契约测试"""

    def setup_method(self, method=None) -> None:
        """测试前设置"""
        super().setup_method(method)
        self.mock_evolution_monitor = Mock()
        self.visualization = EvolutionVisualizationEnhanced(self.mock_evolution_monitor)

    def test_class_exists_and_importable(self):
        """测试类存在性和可导入"""
        assert EvolutionVisualizationEnhanced is not None
        assert inspect.isclass(EvolutionVisualizationEnhanced)

    def test_constructor_signature_contract(self):
        """测试构造函数签名契约"""
        sig = inspect.signature(EvolutionVisualizationEnhanced.__init__)
        params = list(sig.parameters.keys())

        # 验证参数签名
        assert "self" in params
        assert "evolution_monitor" in params

        # 验证参数默认值
        evolution_monitor_param = sig.parameters["evolution_monitor"]
        assert evolution_monitor_param.default is None

    def test_required_methods_exist(self):
        """测试必需方法存在"""
        required_methods = [
            "render_fitness_trend",
            "render_tribe_performance_comparison",
            "render_convergence_analysis",
            "render_diversity_tracking",
            "render_generation_comparison",
        ]

        for method_name in required_methods:
            assert hasattr(self.visualization, method_name), (
                f"EvolutionVisualizationEnhanced缺少必需方法: {method_name}"
            )
            method = getattr(self.visualization, method_name)
            assert callable(method), f"方法 {method_name} 不可调用"

    def test_color_palette_contract(self):
        """测试颜色映射契约"""
        assert hasattr(self.visualization, "color_palette")
        color_palette = self.visualization.color_palette

        # 验证所有TraderType都有颜色映射
        for trader_type in TraderType:
            assert trader_type in color_palette, f"TraderType.{trader_type.name} 缺少颜色映射"
            assert isinstance(color_palette[trader_type], str), (
                f"TraderType.{trader_type.name} 的颜色值应该是字符串"
            )

    def test_chart_config_contract(self):
        """测试图表配置契约"""
        assert hasattr(self.visualization, "chart_config")
        chart_config = self.visualization.chart_config

        required_config_keys = ["height", "margin", "font_size", "line_width", "marker_size"]
        for key in required_config_keys:
            assert key in chart_config, f"图表配置缺少必需项 {key}"

    def test_render_methods_input_contract(self):
        """测试渲染方法输入契约"""
        # 测试fitness_trend方法
        sig = inspect.signature(self.visualization.render_fitness_trend)
        params = list(sig.parameters.keys())
        assert "time_range" in params
        assert "trader_types" in params

    def test_configuration_integration_contract(self):
        """测试配置集成契约"""
        assert hasattr(self.visualization, "config")
        assert self.visualization.config is not None


class TestMarketEnvJudgeEnhancedContracts(BaseTestCase):
    """市场环境识别器增强契约测试"""

    def setup_method(self, method=None) -> None:
        """测试前设置"""
        super().setup_method(method)
        self.judge = MarketEnvJudgeService()

    def test_enhanced_methods_exist(self):
        """测试增强方法存在"""
        # 验证现有方法仍然存在
        assert hasattr(self.judge, "identify_market_environment")
        assert hasattr(self.judge, "get_trader_environment_score")

        # 验证方法可调用
        assert callable(self.judge.identify_market_environment)
        assert callable(self.judge.get_trader_environment_score)

    def test_identify_market_environment_contract(self):
        """测试市场环境识别方法契约"""
        sig = inspect.signature(self.judge.identify_market_environment)
        params = list(sig.parameters.keys())

        assert "data" in params
        assert "window" in params

    def test_get_trader_environment_score_contract(self):
        """测试交易员环境评分方法契约"""
        sig = inspect.signature(self.judge.get_trader_environment_score)
        params = list(sig.parameters.keys())

        assert "trader_type" in params
        assert "environment" in params
        assert "timestamp" in params

    def test_output_type_contract(self):
        """测试输出类型契约"""
        # 创建测试数据
        test_data = pd.DataFrame(
            {
                "close": [100, 101, 102, 103, 104],
                "volume": [1000000, 1100000, 1200000, 1300000, 1400000],
                "high": [102, 103, 104, 105, 106],
                "low": [98, 99, 100, 101, 102],
                "open": [99, 100, 101, 102, 103],
            }
        )

        # 测试identify_market_environment返回类型
        result = self.judge.identify_market_environment(test_data)
        assert isinstance(result, MarketEnvironment), (
            f"identify_market_environment应该返回MarketEnvironment类型，实际返回{type(result)}"
        )

        # 测试get_trader_environment_score返回类型
        for trader_type in MarketEnvTraderStyle:
            for environment in (
                MarketEnvironment.BULL_MARKET,
                MarketEnvironment.BEAR_MARKET,
                MarketEnvironment.NEUTRAL,
            ):
                adaptation = self.judge.get_trader_environment_score(
                    trader_type=trader_type,
                    environment=environment,
                )
                assert isinstance(adaptation, TraderAdaptationContract), (
                    "get_trader_environment_score 应该返回 TraderAdaptationContract"
                )
                assert adaptation.trader_type == trader_type
                assert adaptation.environment == environment
                assert 0.0 <= adaptation.adaptation_score <= 1.0


class TestZonedEvolutionRunnerContracts(BaseTestCase):
    """分区进化运行器契约测试"""

    def test_class_importable(self):
        """测试类可导入"""
        try:
            from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner

            assert ZonedEvolutionRunner is not None
            assert inspect.isclass(ZonedEvolutionRunner)
        except ImportError as e:
            pytest.skip(f"ZonedEvolutionRunner不可导入: {e}")

    def test_constructor_contract(self):
        """测试构造函数契约"""
        try:
            from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner

            sig = inspect.signature(ZonedEvolutionRunner.__init__)
            params = list(sig.parameters.keys())

            # 验证基本参数存在
            assert "self" in params

        except ImportError:
            pytest.skip("ZonedEvolutionRunner不可导入")

    def test_required_methods_contract(self):
        """测试必需方法契约"""
        try:
            from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner

            required_methods = ["run_zoned_evolution"]

            for method_name in required_methods:
                assert hasattr(ZonedEvolutionRunner, method_name), (
                    f"ZonedEvolutionRunner缺少必需方法: {method_name}"
                )

        except ImportError:
            pytest.skip("ZonedEvolutionRunner不可导入")

    def test_run_zoned_evolution_contract(self):
        """测试分区进化运行方法契约"""
        try:
            from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner

            sig = inspect.signature(ZonedEvolutionRunner.run_zoned_evolution)
            params = list(sig.parameters.keys())

            assert "self" in params
            assert "trader_type" in params
            assert "data" in params
            assert "parallel_mode" in params

        except ImportError:
            pytest.skip("ZonedEvolutionRunner不可导入")

    def test_run_parallel_evolution_contract(self):
        """测试并行进化方法契约"""
        try:
            from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner

            sig = inspect.signature(ZonedEvolutionRunner.run_parallel_evolution)
            params = list(sig.parameters.keys())

            assert "self" in params
            assert "partitions" in params
            assert "trader_type" in params

        except ImportError:
            pytest.skip("ZonedEvolutionRunner不可导入")

    def test_run_serial_evolution_contract(self):
        """测试串行进化方法契约"""
        try:
            from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner

            sig = inspect.signature(ZonedEvolutionRunner.run_serial_evolution)
            params = list(sig.parameters.keys())

            assert "self" in params
            assert "partitions" in params
            assert "trader_type" in params

        except ImportError:
            pytest.skip("ZonedEvolutionRunner不可导入")


class TestParameterOptimizerContracts(BaseTestCase):
    """参数优化器契约测试"""

    def setup_method(self, method=None) -> None:
        """测试前设置"""
        super().setup_method(method)
        try:
            from zservices.autogen.parameter_optimizer import ParameterOptimizer

            self.optimizer = ParameterOptimizer()
        except ImportError:
            self.optimizer = None

    def test_class_importable(self):
        """测试类可导入"""
        try:
            from zservices.autogen.parameter_optimizer import ParameterOptimizer

            assert ParameterOptimizer is not None
            assert inspect.isclass(ParameterOptimizer)
        except ImportError as e:
            pytest.skip(f"ParameterOptimizer不可导入: {e}")

    def test_constructor_contract(self):
        """测试构造函数契约"""
        try:
            from zservices.autogen.parameter_optimizer import ParameterOptimizer

            sig = inspect.signature(ParameterOptimizer.__init__)
            params = list(sig.parameters.keys())

            # 验证基本参数存在
            assert "self" in params

        except ImportError:
            pytest.skip("ParameterOptimizer不可导入")

    def test_initialize_population_contract(self):
        """测试种群初始化方法契约"""
        if self.optimizer is None:
            pytest.skip("ParameterOptimizer不可导入")

        sig = inspect.signature(self.optimizer.initialize_population)
        params = list(sig.parameters.keys())

        assert "param_space" in params
        assert "population_size" in params

    def test_evaluate_population_contract(self):
        """测试种群评估方法契约"""
        if self.optimizer is None:
            pytest.skip("ParameterOptimizer不可导入")

        sig = inspect.signature(self.optimizer.evaluate_population)
        params = list(sig.parameters.keys())

        assert "population" in params
        assert "context" in params

    def test_run_optimization_contract(self):
        """测试优化运行方法契约"""
        if self.optimizer is None:
            pytest.skip("ParameterOptimizer不可导入")

        sig = inspect.signature(self.optimizer.run_optimization)
        params = list(sig.parameters.keys())

        assert "param_space" in params
        assert "context" in params


class TestEvolutionEnhancementConfigurationContracts(BaseTestCase):
    """进化增强配置契约测试"""

    def test_config_function_exists(self):
        """测试配置获取函数存在"""
        assert callable(get_evolution_enhancement_config)

    def test_config_function_signature(self):
        """测试配置函数签名契约"""
        sig = inspect.signature(get_evolution_enhancement_config)
        params = list(sig.parameters.keys())

        # 验证参数签名
        assert "section" in params

        # 验证默认值
        section_param = sig.parameters["section"]
        assert section_param.default is None

    def test_config_structure_contract(self):
        """测试配置结构契约"""
        config = get_evolution_enhancement_config()

        # 验证顶级配置结构
        assert isinstance(config, dict)

        # 验证必需的配置节
        required_sections = ["visualization", "zoned_evolution", "parameter_optimization"]
        for section in required_sections:
            assert section in config, f"配置缺少必需项 {section}"
            assert isinstance(config[section], dict), f"配置{section} 应该是字典类型"

    def test_visualization_config_contract(self):
        """测试可视化配置契约"""
        viz_config = get_evolution_enhancement_config("visualization")

        assert isinstance(viz_config, dict)
        assert "enabled" in viz_config
        assert isinstance(viz_config["enabled"], bool)

        if "chart_config" in viz_config:
            chart_config = viz_config["chart_config"]
            assert isinstance(chart_config, dict)

    def test_zoned_evolution_config_contract(self):
        """测试分区进化配置契约"""
        zoned_config = get_evolution_enhancement_config("zoned_evolution")

        assert isinstance(zoned_config, dict)
        assert "enabled" in zoned_config
        assert isinstance(zoned_config["enabled"], bool)

    def test_parameter_optimization_config_contract(self):
        """测试参数优化配置契约"""
        param_config = get_evolution_enhancement_config("parameter_optimization")

        assert isinstance(param_config, dict)
        assert "enabled" in param_config
        assert isinstance(param_config["enabled"], bool)


class TestEvolutionMonitoringContractsIntegration(BaseTestCase):
    """进化监控契约集成测试"""

    def test_evolution_visualization_type_enum_contract(self):
        """测试进化可视化类型枚举契约"""
        # 验证枚举值存在
        expected_types = {
            "FITNESS_TREND",
            "GENERATION_COMPARISON",
            "TRIBE_PERFORMANCE",
            "CONVERGENCE_ANALYSIS",
            "DIVERSITY_TRACKING",
        }
        actual_types = {vt.name for vt in EvolutionVisualizationType}

        assert actual_types == expected_types, (
            f"EvolutionVisualizationType枚举不匹配 期望 {expected_types}, 实际 {actual_types}"
        )

    def test_evolution_time_range_contract(self):
        """测试进化时间范围契约"""
        # 测试枚举存在
        assert hasattr(EvolutionTimeRange, "LAST_10_GENERATIONS")
        assert hasattr(EvolutionTimeRange, "LAST_50_GENERATIONS")
        assert hasattr(EvolutionTimeRange, "LAST_100_GENERATIONS")
        assert hasattr(EvolutionTimeRange, "ALL_GENERATIONS")

        # 测试枚举值类型
        assert isinstance(EvolutionTimeRange.LAST_10_GENERATIONS, EvolutionTimeRange)

    def test_evolution_summary_stats_contract(self):
        """测试进化摘要统计契约"""
        from datetime import datetime

        # 测试构造函数
        stats = EvolutionSummaryStats(
            total_generations=100,
            active_tribes=["CONSERVATIVE", "AGGRESSIVE"],
            best_overall_fitness=0.85,
            best_tribe="AGGRESSIVE",
            convergence_status="CONVERGING",
            diversity_index=0.75,
            last_update=datetime.now(),
        )

        # 验证字段存在
        assert hasattr(stats, "total_generations")
        assert hasattr(stats, "active_tribes")
        assert hasattr(stats, "best_overall_fitness")
        assert hasattr(stats, "best_tribe")
        assert hasattr(stats, "convergence_status")
        assert hasattr(stats, "diversity_index")
        assert hasattr(stats, "last_update")

        # 验证字段类型
        assert isinstance(stats.total_generations, int)
        assert isinstance(stats.active_tribes, list)
        assert isinstance(stats.best_overall_fitness, float)
        assert isinstance(stats.best_tribe, str)
        assert isinstance(stats.convergence_status, str)
        assert isinstance(stats.diversity_index, float)
        assert isinstance(stats.last_update, datetime)


class TestBackwardCompatibilityContracts(BaseTestCase):
    """向后兼容性契约测试"""

    def test_existing_trader_type_compatibility(self):
        """测试现有TraderType兼容性"""
        # 验证所有现有TraderType值仍然存在
        expected_trader_types = {"STABLE", "TREND", "OPPORTUNISTIC", "EXPLORER"}
        actual_trader_types = {tt.name for tt in TraderType}

        assert expected_trader_types.issubset(actual_trader_types), (
            f"TraderType枚举缺少必需项 {expected_trader_types - actual_trader_types}"
        )

    def test_existing_market_environment_compatibility(self):
        """测试现有MarketEnvironment兼容性"""
        # 验证所有现有MarketEnvironment值仍然存在
        actual_environments = {env.name for env in MarketEnvironment}

        # 固定主干：牛/熊 + 高/低波动必须存在。
        must_have = {"BULL_MARKET", "BEAR_MARKET", "HIGH_VOLATILITY", "LOW_VOLATILITY"}
        assert must_have.issubset(actual_environments), (
            f"MarketEnvironment枚举缺少必需项 {must_have - actual_environments}"
        )

        # 震荡市语义：历史上可能叫 SIDEWAYS_MARKET；现在拆分为 CALM/VOLATILE/RANGE_BOUND。
        has_sideways = (
            "SIDEWAYS_MARKET" in actual_environments
            or bool({"CALM_SIDEWAYS", "VOLATILE_SIDEWAYS", "RANGE_BOUND"} & actual_environments)
        )
        assert has_sideways, "MarketEnvironment 枚举缺少“震荡市/横盘”语义（SIDEWAYS/CALM/VOLATILE/RANGE_BOUND）"


class TestErrorHandlingContracts(BaseTestCase):
    """错误处理契约测试"""

    def test_invalid_config_error_contract(self):
        """测试无效配置错误契约"""
        # 测试无效配置项 - 应该返回默认值而不是抛出异常
        try:
            result = get_evolution_enhancement_config("nonexistent_section")
            # 如果没有抛出异常，验证返回值是合理的默认值
            assert result is not None
        except (KeyError, ValueError):
            # 如果抛出异常，这也是可接受的行为
            pass

    def test_visualization_error_handling_contract(self):
        """测试可视化错误处理契约"""
        visualization = EvolutionVisualizationEnhanced(None)

        # 验证在没有evolution_monitor的情况下不会崩溃
        assert visualization.evolution_monitor is None
        assert hasattr(visualization, "logger")

    def test_market_env_judge_error_contract(self):
        """测试市场环境识别器错误契约"""
        judge = MarketEnvJudgeService()

        # 测试空DataFrame
        with pytest.raises(ValueError):
            judge.identify_market_environment(pd.DataFrame())

        # 测试缺少必要列的DataFrame - 使用包含close列的数据
        valid_data = pd.DataFrame({"close": [100, 101, 102]})
        try:
            # 这应该不会抛出KeyError，因为数据包含了close列
            result = judge.identify_market_environment(valid_data)
            assert result is not None
        except Exception as e:
            # 如果抛出其他异常（如数据不足等），这也是可接受的
            assert not isinstance(e, KeyError), f"不应该抛出KeyError，因为数据包含close列 {e}"
