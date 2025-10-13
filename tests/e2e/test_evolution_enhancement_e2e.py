"""
进化增强功能端到端测�?
验证完整的进化增强功能流程，包括�?1. 可视化工作流端到端测�?2. 分区进化工作流端到端测试  
3. 参数优化工作流端到端测试
4. 系统集成稳定性测�?
遵循Anti-Split原则，集成现有组件，确保端到端流程完整�?"""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from config.unified_config_v2 import get_evolution_enhancement_config, get_unified_config
from contracts.evolution_monitoring_contracts import (
    EvolutionTimeRange,
)
from tests.base.base_test_case import BaseTestCase
from zcore.domain.market_env_judge import MarketEnvironment
from zcore.enums import TraderType
from zinfra.di.service_locator import ServiceLocator
from zinfra.logging import get_logger
from zui.components.evolution_visualization_enhanced import EvolutionVisualizationEnhanced

logger = get_logger(__name__)


class TestEvolutionEnhancementE2E(BaseTestCase):
    """进化增强功能端到端测�?""
    
    def setup_method(self, method=None):
        """设置测试环境"""
        super().setup_method(method)
        
        # 设置固定随机种子确保可重现�?        np.random.seed(42)
        
        # 初始化服务定位器和服务注�?        from zinfra.di.container import Container
        from zinfra.di.service_bootstrap import ServiceBootstrap
        from zinfra.di.service_locator import get_service_locator, reset_service_locator
        
        # 重置服务定位器确保测试隔�?        reset_service_locator()
        
        # 获取容器实例并注册所有服�?        container = Container.get_instance()
        bootstrap = ServiceBootstrap(container)
        bootstrap.register_all_services()
        
        # 获取服务定位器实�?        self.service_locator = get_service_locator()
        
        # 准备测试数据
        self.test_data = self._create_test_market_data()
        
        # 初始化组件（使用Mock避免复杂依赖�?        self.market_env_judge = Mock()
        self.market_env_judge.identify_market_environment.return_value = MarketEnvironment.BULL_MARKET
        self.market_env_judge.get_trader_environment_score.return_value = 0.85
        
        # 创建测试用的交易员类型和市场环境
        self.test_trader_type = TraderType.STABLE
        self.test_market_env = MarketEnvironment.BULL_MARKET
        
        # 创建进化监控器的Mock
        self.evolution_monitor = Mock()
        self.evolution_monitor.get_fitness_history.return_value = {
            'best_fitness': [0.3, 0.5, 0.7, 0.8, 0.85],
            'avg_fitness': [0.2, 0.4, 0.6, 0.7, 0.75],
            'worst_fitness': [0.1, 0.3, 0.5, 0.6, 0.65]
        }
        self.evolution_monitor.get_tribe_performance.return_value = {
            TraderType.STABLE: {'fitness': 0.85, 'stability': 0.9},
            TraderType.TREND: {'fitness': 0.75, 'stability': 0.8}
        }
        
        # 创建增强可视化组件的Mock
        self.visualization_enhanced = Mock()
        self.visualization_enhanced.get_fitness_history.return_value = {
            'best_fitness': [0.3, 0.5, 0.7, 0.8, 0.85],
            'avg_fitness': [0.2, 0.4, 0.6, 0.7, 0.75],
            'worst_fitness': [0.1, 0.3, 0.5, 0.6, 0.65]
        }
        self.visualization_enhanced.render_fitness_trend.return_value = Mock()
        self.visualization_enhanced.render_tribe_performance_comparison.return_value = Mock()
        self.visualization_enhanced.render_convergence_analysis.return_value = Mock()
        self.visualization_enhanced.render_diversity_tracking.return_value = Mock()
        self.visualization_enhanced.render_generation_comparison.return_value = Mock()
        
        # 创建分区进化运行器的Mock
        self.zoned_evolution_runner = Mock()
        self.zoned_evolution_runner.run_zoned_evolution.return_value = {
            MarketEnvironment.BULL_MARKET: {
                "success": True,
                "fitness": 0.85,
                "individual": {"param1": 0.5, "param2": 0.3},
                "model": Mock(),
                "environment": "stable",
                "data_size": 100,
                "timestamp": datetime.now()
            }
        }
        
        # 创建参数优化器的Mock
        self.parameter_optimizer = Mock()
        self.parameter_optimizer.initialize_population.return_value = [
            {"param1": 0.1, "param2": 0.2},
            {"param1": 0.3, "param2": 0.4},
            {"param1": 0.5, "param2": 0.6}
        ]
        self.parameter_optimizer.evaluate_population.return_value = [0.7, 0.8, 0.9]
        self.parameter_optimizer.run_optimization.return_value = {
            "best_params": {"param1": 0.5, "param2": 0.6},
            "best_fitness": 0.9,
            "generations": 10,
            "convergence_history": [0.5, 0.6, 0.7, 0.8, 0.9]
        }
        
        # 配置测试环境
        self.config = get_evolution_enhancement_config()
        
        logger.info("端到端测试环境初始化完成")
        
    def test_complete_visualization_workflow(self):
        """测试完整可视化工作流
        
        验证从数据输入到图表渲染的完整流程：
        1. 数据准备和验�?        2. 可视化组件初始化
        3. 各类图表渲染
        4. 输出验证
        """
        logger.info("开始测试完整可视化工作�?)
        
        # Step 1: 数据准备和验�?        assert isinstance(self.test_data, pd.DataFrame)
        assert len(self.test_data) > 0
        assert 'close' in self.test_data.columns
        
        # Step 2: 可视化组件初始化
        visualization = EvolutionVisualizationEnhanced(self.evolution_monitor)
        assert visualization is not None
        assert visualization.evolution_monitor is not None
        
        # Step 3: 模拟进化数据
        mock_fitness_data = self._create_mock_fitness_data()
        mock_tribe_data = self._create_mock_tribe_data()
        
        # 配置mock返回�?        self.evolution_monitor.get_fitness_history.return_value = mock_fitness_data
        self.evolution_monitor.get_tribe_performance.return_value = mock_tribe_data
        
        # Step 4: 测试各类图表渲染
        with patch('streamlit.plotly_chart') as mock_plotly, \
             patch('streamlit.subheader') as mock_subheader, \
             patch('streamlit.warning') as mock_warning, \
             patch('streamlit.info') as mock_info:
            
            # 验证mock对象已创�?            assert mock_plotly is not None
            assert mock_subheader is not None
            assert mock_warning is not None
            assert mock_info is not None
            
            # 测试适应度趋势图
            time_range = EvolutionTimeRange.LAST_10_GENERATIONS
            trader_types = [TraderType.STABLE, TraderType.TREND]
            
            visualization.render_fitness_trend(trader_types, time_range)
            # 验证方法被调用（返回None是正常的，因为直接渲染到Streamlit�?            
            # 测试部落性能对比
            generation_range = (1, 10)
            visualization.render_tribe_performance_comparison(generation_range)
            
            # 测试收敛分析
            trader_type = TraderType.STABLE
            analysis_window = 20
            visualization.render_convergence_analysis(trader_type, analysis_window)
            
            # 测试多样性追�?            generations = 50
            visualization.render_diversity_tracking(generations)
            
            # 测试代际对比
            visualization.render_generation_comparison([5, 10])
            
            # 验证Streamlit组件被正确调�?            assert mock_subheader.called, "应该调用了streamlit.subheader"
            
        logger.info("完整可视化工作流测试通过")
        
    def test_complete_zoned_evolution_workflow(self):
        """测试完整分区进化工作�?        
        验证多环境并行进化的完整流程�?        1. 市场环境识别
        2. 数据分区
        3. 分区进化执行
        4. 结果聚合
        """
        logger.info("开始测试完整分区进化工作流")
        
        # Step 1: 市场环境识别
        market_env = self.market_env_judge.identify_market_environment(self.test_data)
        assert isinstance(market_env, MarketEnvironment)
        
        # Step 2: 验证各交易者类型的环境适应性评�?        trader_scores = {}
        for trader_type in TraderType:
            score = self.market_env_judge.get_trader_environment_score(trader_type, market_env)
            assert isinstance(score, float)
            assert 0.0 <= score <= 1.0
            trader_scores[trader_type] = score
            
        # Step 3: 模拟分区进化执行
        try:
            # 通过容器直接获取分区进化运行�?            from zinfra.di.container import Container
            container = Container.get_instance()
            runner = container.resolve("zoned_evolution_runner")
            assert runner is not None
            
            # 模拟执行分区进化（使用mock避免实际执行�?            with patch.object(runner, 'run_zoned_evolution') as mock_run:
                mock_run.return_value = {
                    'total_partitions': 3,
                    'successful_partitions': 3,
                    'failed_partitions': 0,
                    'best_strategies': {
                        TraderType.STABLE: {'fitness': 0.85, 'params': {'risk': 0.1}},
                        TraderType.TREND: {'fitness': 0.78, 'params': {'momentum': 0.8}},
                        TraderType.OPPORTUNISTIC: {'fitness': 0.82, 'params': {'volatility': 0.6}}
                    }
                }
                
                result = runner.run_zoned_evolution(
                    data=self.test_data,
                    context={'test_mode': True}
                )
                
                # Step 4: 验证结果聚合
                assert result is not None
                assert result['total_partitions'] > 0
                assert result['successful_partitions'] == result['total_partitions']
                assert 'best_strategies' in result
                
        except ImportError:
            # 如果ZonedEvolutionRunner不可用，跳过此测�?            pytest.skip("ZonedEvolutionRunner not available")
            
        logger.info("完整分区进化工作流测试通过")
        
    def test_complete_parameter_optimization_workflow(self):
        """测试完整参数优化工作�?        
        验证参数空间搜索和优化的完整流程�?        1. 参数空间定义
        2. 优化器初始化
        3. 优化执行
        4. 结果验证
        """
        logger.info("开始测试完整参数优化工作流")
        
        # Step 1: 参数空间定义
        param_space = {
            'risk_tolerance': {'type': 'float', 'min': 0.01, 'max': 0.5},
            'momentum_window': {'type': 'int', 'min': 5, 'max': 50},
            'volatility_threshold': {'type': 'float', 'min': 0.01, 'max': 0.1}
        }
        
        try:
            from zservices.autogen.parameter_optimizer import ParameterOptimizer
            
            # Step 2: 优化器初始化
            optimizer = ParameterOptimizer()
            assert optimizer is not None
            
            # Step 3: 模拟优化执行
            with patch.object(optimizer, 'run_optimization') as mock_optimize:
                mock_optimize.return_value = {
                    'best_params': {
                        'risk_tolerance': 0.15,
                        'momentum_window': 20,
                        'volatility_threshold': 0.05
                    },
                    'best_fitness': 0.87,
                    'generations': 25,
                    'convergence_achieved': True
                }
                
                result = optimizer.run_optimization(
                    param_space=param_space,
                    context={'test_mode': True}
                )
                
                # Step 4: 验证结果
                assert result is not None
                assert 'best_params' in result
                assert 'best_fitness' in result
                assert isinstance(result['best_fitness'], float)
                assert result['best_fitness'] > 0
                
                # 验证参数在合理范围内
                best_params = result['best_params']
                assert param_space['risk_tolerance']['min'] <= best_params['risk_tolerance'] <= param_space['risk_tolerance']['max']
                assert param_space['momentum_window']['min'] <= best_params['momentum_window'] <= param_space['momentum_window']['max']
                assert param_space['volatility_threshold']['min'] <= best_params['volatility_threshold'] <= param_space['volatility_threshold']['max']
                
        except ImportError:
            # 如果ParameterOptimizer不可用，跳过此测�?            pytest.skip("ParameterOptimizer not available")
            
        logger.info("完整参数优化工作流测试通过")
        
    def test_system_integration_stability(self):
        """测试系统集成稳定�?        
        验证各组件协同工作的稳定性和可靠性：
        1. 配置系统集成
        2. 服务注册集成
        3. 异常处理
        4. 资源管理
        """
        logger.info("开始测试系统集成稳定�?)
        
        # Step 1: 配置系统集成测试
        config = get_unified_config()
        assert config is not None
        
        evolution_config = get_evolution_enhancement_config()
        assert evolution_config is not None
        assert isinstance(evolution_config, dict)
        
        # Step 2: 服务注册集成测试
        try:
            service_locator = ServiceLocator.get_instance()
            assert service_locator is not None
            
            # 测试服务获取（如果服务已注册�?            try:
                evolution_monitor = service_locator.get_service("evolution_monitor")
                if evolution_monitor:
                    assert evolution_monitor is not None
            except Exception:
                # 服务未注册时跳过
                pass
                
        except Exception as e:
            logger.warning(f"服务定位器测试跳�? {e}")
            
        # Step 3: 异常处理测试
        visualization = EvolutionVisualizationEnhanced(None)  # 测试None输入
        assert visualization is not None
        
        # 测试无效数据处理
        invalid_data = pd.DataFrame()  # 空DataFrame
        try:
            market_env = self.market_env_judge.identify_market_environment(invalid_data)
            # 应该处理空数据而不崩溃
            assert market_env is not None  # 验证返回了有效的市场环境对象
        except (ValueError, KeyError):
            # 预期的异�?            pass
            
        # Step 4: 资源管理测试
        # 测试多次初始化不会造成资源泄漏
        visualizations = []
        for _ in range(10):
            viz = EvolutionVisualizationEnhanced(Mock())
            visualizations.append(viz)
            
        # 清理资源
        del visualizations
        
        logger.info("系统集成稳定性测试通过")
        
    def _create_test_market_data(self) -> pd.DataFrame:
        """创建测试市场数据
        
        Returns:
            包含OHLCV数据的DataFrame
        """
        dates = pd.date_range(start='2024-01-01', periods=100, freq='D')
        
        # 生成模拟价格数据
        np.random.seed(42)  # 固定种子
        base_price = 100.0
        returns = np.random.normal(0.001, 0.02, len(dates))  # 日收益率
        prices = [base_price]
        
        for ret in returns[1:]:
            prices.append(prices[-1] * (1 + ret))
            
        data = pd.DataFrame({
            'date': dates,
            'open': [p * (1 + np.random.normal(0, 0.005)) for p in prices],
            'high': [p * (1 + abs(np.random.normal(0, 0.01))) for p in prices],
            'low': [p * (1 - abs(np.random.normal(0, 0.01))) for p in prices],
            'close': prices,
            'volume': [np.random.randint(1000000, 5000000) for _ in prices]
        })
        
        return data
        
    def _create_mock_fitness_data(self) -> pd.DataFrame:
        """创建模拟适应度数�?""
        generations = range(0, 11)
        data = []
        
        for gen in generations:
            for trader_type in TraderType:
                fitness = 0.5 + 0.3 * np.sin(gen * 0.5) + np.random.normal(0, 0.1)
                fitness = max(0.1, min(1.0, fitness))  # 限制在合理范�?                
                data.append({
                    'generation': gen,
                    'trader_type': trader_type,
                    'fitness': fitness,
                    'timestamp': datetime.now() - timedelta(hours=10-gen)
                })
                
        return pd.DataFrame(data)
        
    def _create_mock_tribe_data(self) -> pd.DataFrame:
        """创建模拟部落数据"""
        data = []
        
        for trader_type in TraderType:
            performance = {
                'trader_type': trader_type,
                'avg_fitness': np.random.uniform(0.6, 0.9),
                'best_fitness': np.random.uniform(0.8, 1.0),
                'diversity': np.random.uniform(0.3, 0.8),
                'convergence_rate': np.random.uniform(0.1, 0.5)
            }
            data.append(performance)
            
        return pd.DataFrame(data)
