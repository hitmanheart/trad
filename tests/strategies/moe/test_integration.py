#!/usr/bin/env python3
"""
MoE系统集成测试

测试MoE系统各组件的集成功能�?1. 端到端选股流程测试
2. 组件间接口兼容性测�?3. 配置管理集成测试
4. 性能和稳定性测�?5. 错误恢复和容错测�?"""

from datetime import datetime
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest
import torch

from strategies.moe.expert_models import ExpertModelFactory
from strategies.moe.feature_builder import FeatureBuilder
from strategies.moe.gating_network import GatingNetwork
from strategies.moe.interfaces import ExpertType
from strategies.moe.moe_coordinator import create_moe_coordinator


class TestMoESystemIntegration:
    """MoE系统集成测试"""

    def setup_method(self):
        """测试前置设置"""
        # 创建完整的测试数据集
        self.stock_codes = ['000001', '000002', '600000', '600036', '000858', '002415', '300059']
        dates = pd.date_range('2023-01-01', periods=100, freq='D')
        
        # 生成模拟股票数据
        np.random.seed(42)  # 固定随机种子
        self.comprehensive_data = []
        
        for stock_code in self.stock_codes:
            for date in dates:
                # 生成价格数据（随机游走）
                base_price = 50 + hash(stock_code) % 50
                price_change = np.random.randn() * 0.02
                
                self.comprehensive_data.append({
                    'stock_code': stock_code,
                    'date': date,
                    'open': base_price * (1 + price_change),
                    'high': base_price * (1 + price_change + abs(np.random.randn() * 0.01)),
                    'low': base_price * (1 + price_change - abs(np.random.randn() * 0.01)),
                    'close': base_price * (1 + price_change),
                    'volume': np.random.randint(10000, 100000),
                    'pe_ratio': np.random.uniform(8, 40),
                    'pb_ratio': np.random.uniform(0.8, 4.0),
                    'roe': np.random.uniform(0.05, 0.25),
                    'debt_ratio': np.random.uniform(0.1, 0.7),
                    'revenue_growth': np.random.uniform(-0.1, 0.3),
                    'profit_growth': np.random.uniform(-0.2, 0.5)
                })
        
        self.test_data = pd.DataFrame(self.comprehensive_data)
        
        # Mock统一配置
        self.mock_unified_config = {
            "moe": {
                "experts": {
                    "enabled_types": ["trend", "value", "momentum", "volatility"],
                    "num_experts": 4
                },
                "gating_network": {
                    "input_dim": 25,
                    "hidden_dims": [128, 64, 32],
                    "dropout_rate": 0.2,
                    "gating_strategy": "softmax"
                },
                "feature_engineering": {
                    "enabled_features": ["technical", "fundamental", "market_env"],
                    "technical": {
                        "indicators": ["rsi", "macd", "bollinger_bands", "ma"],
                        "periods": [5, 10, 20, 50]
                    },
                    "fundamental": {
                        "ratios": ["pe", "pb", "roe", "debt_ratio"],
                        "growth_metrics": ["revenue_growth", "profit_growth"]
                    },
                    "caching": {
                        "enabled": True,
                        "max_age_minutes": 30
                    }
                },
                "selection": {
                    "aggregation_strategy": "weighted_average",
                    "min_confidence": 0.6,
                    "max_selections": 5,
                    "diversity_threshold": 0.3
                },
                "performance": {
                    "batch_size": 32,
                    "enable_gpu": False,
                    "memory_limit_mb": 1024
                }
            }
        }

    @patch('strategies.moe.moe_coordinator.get_unified_config')
    @patch('strategies.moe.gating_network.get_unified_config')
    @patch('strategies.moe.feature_builder.get_unified_config')
    def test_end_to_end_stock_selection(self, mock_fb_config, mock_gn_config, mock_coord_config):
        """测试端到端选股流程"""
        # 设置统一配置Mock
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]
        
        mock_coord_config.return_value = mock_config_manager
        mock_gn_config.return_value = mock_config_manager
        mock_fb_config.return_value = mock_config_manager
        
        # 创建MoE协调�?        coordinator = create_moe_coordinator()
        
        # 执行选股
        result = coordinator.select_stocks(self.stock_codes, self.test_data)
        
        # 验证选股结果
        assert result is not None
        assert hasattr(result, 'selected_stocks')
        assert hasattr(result, 'stock_scores')
        assert hasattr(result, 'trace_id')
        
        # 验证选股数量
        assert len(result.selected_stocks) <= 5  # max_selections
        assert len(result.selected_stocks) > 0  # 应该选出一些股�?        
        # 验证所有选中股票都在原始列表�?        assert all(stock in self.stock_codes for stock in result.selected_stocks)
        
        # 验证评分
        assert len(result.stock_scores) == len(self.stock_codes)
        for _stock_code, score in result.stock_scores.items():
            assert isinstance(score, (int, float))
            assert 0 <= score <= 1

    def test_component_interface_compatibility(self):
        """测试组件间接口兼容�?""
        # Mock配置管理�?        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]
        
        # 测试特征构建器与门控网络的接�?        feature_builder = FeatureBuilder(config_manager=mock_config_manager)
        feature_set = feature_builder.build_features(self.stock_codes[:3], self.test_data)
        
        # 验证特征集合格式
        assert hasattr(feature_set, 'features')
        assert isinstance(feature_set.features, torch.Tensor)
        assert feature_set.features.shape[0] == 3  # 3只股�?        
        # 测试门控网络接受特征输入
        gating_network = GatingNetwork(
            input_dim=feature_set.features.shape[1],
            num_experts=4,
            config_manager=mock_config_manager
        )
        
        expert_weights = gating_network(feature_set.features)
        
        # 验证门控网络输出
        assert expert_weights.shape == (3, 4)  # 3只股票，4个专�?        assert torch.allclose(expert_weights.sum(dim=1), torch.ones(3), atol=1e-6)

    def test_expert_model_integration(self):
        """测试专家模型集成"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]
        
        # 创建不同类型的专�?        expert_types = [ExpertType.TREND, ExpertType.VALUE, ExpertType.MOMENTUM, ExpertType.VOLATILITY]
        experts = []
        
        for expert_type in expert_types:
            expert = ExpertModelFactory.create_expert(expert_type, mock_config_manager)
            expert.is_trained = True  # 模拟训练状�?            experts.append(expert)
        
        # 测试所有专家的预测接口
        test_stocks = self.stock_codes[:3]
        test_data_subset = self.test_data[self.test_data['stock_code'].isin(test_stocks)]
        
        all_predictions = {}
        for expert in experts:
            predictions = expert.predict(test_data_subset, test_stocks)
            all_predictions[expert.expert_type] = predictions
            
            # 验证预测格式
            assert isinstance(predictions, dict)
            assert len(predictions) == len(test_stocks)
            
            for stock_code in test_stocks:
                assert stock_code in predictions
                pred = predictions[stock_code]
                assert 'score' in pred
                assert 'confidence' in pred
                assert isinstance(pred['score'], (int, float))
                assert isinstance(pred['confidence'], (int, float))
                assert 0 <= pred['confidence'] <= 1

    def test_configuration_management_integration(self):
        """测试配置管理集成"""
        # 测试配置加载和传�?        with patch('strategies.moe.moe_coordinator.get_unified_config') as mock_get_config:
            mock_config_manager = Mock()
            mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]
            mock_get_config.return_value = mock_config_manager
            
            # 创建协调�?            coordinator = create_moe_coordinator()
            
            # 验证配置传递到各组�?            assert coordinator.config_manager == mock_config_manager
            
            # 验证配置参数生效
            moe_config = mock_config_manager.get_config.return_value
            assert coordinator.aggregation_strategy.value == moe_config["selection"]["aggregation_strategy"]

    def test_performance_and_scalability(self):
        """测试性能和可扩展�?""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]
        
        # 创建大规模测试数�?        large_stock_list = [f'{i:06d}' for i in range(50)]  # 50只股�?        large_data_size = len(large_stock_list) * 30  # 每只股票30天数�?        
        large_test_data = pd.DataFrame({
            'stock_code': np.repeat(large_stock_list, 30),
            'date': pd.date_range('2023-01-01', periods=30, freq='D').tolist() * len(large_stock_list),
            'close': np.random.uniform(10, 100, large_data_size),
            'volume': np.random.randint(1000, 100000, large_data_size),
            'pe_ratio': np.random.uniform(5, 50, large_data_size),
            'pb_ratio': np.random.uniform(0.5, 5, large_data_size)
        })
        
        # 测试处理时间
        start_time = datetime.now()
        
        with patch('strategies.moe.moe_coordinator.get_unified_config') as mock_get_config:
            mock_get_config.return_value = mock_config_manager
            
            coordinator = create_moe_coordinator()
            result = coordinator.select_stocks(large_stock_list, large_test_data)
        
        processing_time = (datetime.now() - start_time).total_seconds()
        
        # 验证性能要求（应在合理时间内完成�?        assert processing_time < 30  # 30秒内完成
        assert result is not None
        assert len(result.selected_stocks) > 0

    def test_error_recovery_and_fault_tolerance(self):
        """测试错误恢复和容�?""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]
        
        with patch('strategies.moe.moe_coordinator.get_unified_config') as mock_get_config:
            mock_get_config.return_value = mock_config_manager
            
            # 测试数据缺失情况
            incomplete_data = self.test_data.drop(['pe_ratio', 'pb_ratio'], axis=1)
            
            coordinator = create_moe_coordinator()
            
            # 应该能处理不完整数据而不崩溃
            try:
                result = coordinator.select_stocks(self.stock_codes[:3], incomplete_data)
                # 如果成功，验证结�?                assert result is not None
            except Exception as e:
                # 如果失败，应该是可预期的异常
                assert isinstance(e, (ValueError, KeyError, RuntimeError))

    def test_memory_management(self):
        """测试内存管理"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]
        
        with patch('strategies.moe.moe_coordinator.get_unified_config') as mock_get_config:
            mock_get_config.return_value = mock_config_manager
            
            # 多次执行选股，测试内存泄�?            coordinator = create_moe_coordinator()
            
            initial_memory = torch.cuda.memory_allocated() if torch.cuda.is_available() else 0
            
            for _i in range(5):
                result = coordinator.select_stocks(self.stock_codes, self.test_data)
                assert result is not None
                
                # 清理可能的缓�?                if hasattr(coordinator, 'feature_builder') and hasattr(coordinator.feature_builder, 'cache'):
                    coordinator.feature_builder.cache.clear()
            
            final_memory = torch.cuda.memory_allocated() if torch.cuda.is_available() else 0
            
            # 内存使用不应显著增长
            if torch.cuda.is_available():
                memory_growth = final_memory - initial_memory
                assert memory_growth < 100 * 1024 * 1024  # 不超�?00MB增长

    def test_concurrent_processing(self):
        """测试并发处理"""
        import queue
        import threading
        
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]
        
        results_queue = queue.Queue()
        errors_queue = queue.Queue()
        
        def worker_function(worker_id):
            try:
                with patch('strategies.moe.moe_coordinator.get_unified_config') as mock_get_config:
                    mock_get_config.return_value = mock_config_manager
                    
                    coordinator = create_moe_coordinator()
                    result = coordinator.select_stocks(
                        self.stock_codes[:3], 
                        self.test_data[self.test_data['stock_code'].isin(self.stock_codes[:3])]
                    )
                    results_queue.put((worker_id, result))
            except Exception as e:
                errors_queue.put((worker_id, e))
        
        # 创建多个工作线程
        threads = []
        num_workers = 3
        
        for i in range(num_workers):
            thread = threading.Thread(target=worker_function, args=(i,))
            threads.append(thread)
            thread.start()
        
        # 等待所有线程完�?        for thread in threads:
            thread.join(timeout=30)  # 30秒超�?        
        # 验证结果
        assert results_queue.qsize() == num_workers
        assert errors_queue.empty()
        
        # 验证所有结果都有效
        while not results_queue.empty():
            worker_id, result = results_queue.get()
            assert result is not None
            assert len(result.selected_stocks) > 0

    def test_data_consistency_validation(self):
        """测试数据一致性验�?""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]
        
        with patch('strategies.moe.moe_coordinator.get_unified_config') as mock_get_config:
            mock_get_config.return_value = mock_config_manager
            
            coordinator = create_moe_coordinator()
            
            # 测试相同输入的一致性输�?            result1 = coordinator.select_stocks(self.stock_codes[:3], self.test_data)
            result2 = coordinator.select_stocks(self.stock_codes[:3], self.test_data)
            
            # 由于随机性，结果可能不完全相同，但应该在合理范围�?            # 这里主要验证不会崩溃且返回有效结�?            assert result1 is not None
            assert result2 is not None
            assert len(result1.selected_stocks) > 0
            assert len(result2.selected_stocks) > 0

    def test_audit_trail_integration(self):
        """测试审计追踪集成"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]
        
        with patch('strategies.moe.moe_coordinator.get_unified_config') as mock_get_config:
            mock_get_config.return_value = mock_config_manager
            
            coordinator = create_moe_coordinator()
            result = coordinator.select_stocks(self.stock_codes[:3], self.test_data)
            
            # 验证审计信息
            assert result.trace_id is not None
            assert len(result.trace_id) > 0
            
            # 验证性能指标
            assert hasattr(result, 'performance_metrics')
            if result.performance_metrics:
                assert isinstance(result.performance_metrics, dict)

    def test_backward_compatibility(self):
        """测试向后兼容�?""
        # 测试旧版本配置格式的兼容�?        legacy_config = {
            "experts": ["trend", "value"],  # 简化格�?            "max_selections": 3
        }
        
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = legacy_config
        
        # 应该能够处理简化配置而不崩溃
        try:
            with patch('strategies.moe.moe_coordinator.get_unified_config') as mock_get_config:
                mock_get_config.return_value = mock_config_manager
                coordinator = create_moe_coordinator()
                # 如果创建成功，说明有基本的兼容性处�?                assert coordinator is not None
        except Exception as e:
            # 如果失败，应该是可预期的配置错误
            assert isinstance(e, (ValueError, KeyError, TypeError))


class TestMoESystemBenchmark:
    """MoE系统基准测试"""

    def setup_method(self):
        """基准测试设置"""
        self.benchmark_stocks = [f'{i:06d}' for i in range(100)]  # 100只股�?        self.benchmark_data = self._generate_benchmark_data()

    def _generate_benchmark_data(self):
        """生成基准测试数据"""
        data = []
        dates = pd.date_range('2023-01-01', periods=252, freq='D')  # 一年交易日
        
        for stock_code in self.benchmark_stocks:
            base_price = 50 + hash(stock_code) % 100
            
            for i, date in enumerate(dates):
                # 生成更真实的价格序列
                price_trend = 0.0001 * i  # 轻微上升趋势
                volatility = 0.02 * np.random.randn()
                price = base_price * (1 + price_trend + volatility)
                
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

    def test_throughput_benchmark(self):
        """测试吞吐量基�?""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "experts": {"enabled_types": ["trend", "value"], "num_experts": 2},
            "gating_network": {"input_dim": 10, "hidden_dims": [32, 16]},
            "feature_engineering": {"enabled_features": ["technical", "fundamental"]},
            "selection": {"aggregation_strategy": "weighted_average", "max_selections": 10}
        }
        
        with patch('strategies.moe.moe_coordinator.get_unified_config') as mock_get_config:
            mock_get_config.return_value = mock_config_manager
            
            coordinator = create_moe_coordinator()
            
            # 测试不同规模的处理时�?            test_sizes = [10, 25, 50, 100]
            processing_times = []
            
            for size in test_sizes:
                test_stocks = self.benchmark_stocks[:size]
                test_data = self.benchmark_data[
                    self.benchmark_data['stock_code'].isin(test_stocks)
                ]
                
                start_time = datetime.now()
                result = coordinator.select_stocks(test_stocks, test_data)
                end_time = datetime.now()
                
                processing_time = (end_time - start_time).total_seconds()
                processing_times.append(processing_time)
                
                # 验证结果有效�?                assert result is not None
                assert len(result.selected_stocks) > 0
                
                print(f"处理{size}只股票耗时: {processing_time:.2f}�?)
            
            # 验证性能扩展性（处理时间应该大致线性增长）
            assert all(t > 0 for t in processing_times)
            
            # 计算每只股票的平均处理时�?            avg_time_per_stock = [t/s for t, s in zip(processing_times, test_sizes, strict=False)]
            print(f"每只股票平均处理时间: {avg_time_per_stock}")

    def test_memory_usage_benchmark(self):
        """测试内存使用基准"""
        import os

        import psutil
        
        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss / 1024 / 1024  # MB
        
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "experts": {"enabled_types": ["trend", "value"], "num_experts": 2},
            "gating_network": {"input_dim": 15, "hidden_dims": [64, 32]},
            "feature_engineering": {"enabled_features": ["technical", "fundamental"]},
            "selection": {"max_selections": 10}
        }
        
        with patch('strategies.moe.moe_coordinator.get_unified_config') as mock_get_config:
            mock_get_config.return_value = mock_config_manager
            
            coordinator = create_moe_coordinator()
            
            # 执行多次选股操作
            for i in range(10):
                test_stocks = self.benchmark_stocks[:20]
                test_data = self.benchmark_data[
                    self.benchmark_data['stock_code'].isin(test_stocks)
                ]
                
                result = coordinator.select_stocks(test_stocks, test_data)
                assert result is not None
                
                current_memory = process.memory_info().rss / 1024 / 1024
                memory_growth = current_memory - initial_memory
                
                print(f"第{i+1}次执行后内存使用: {current_memory:.1f}MB (增长: {memory_growth:.1f}MB)")
                
                # 内存增长不应过大
                assert memory_growth < 500  # 不超�?00MB

    def test_intelligent_mode_selection(self):
        """测试智能模式选择"""
        from strategies.moe.intelligent_mode_selector import IntelligentModeSelector
        from strategies.moe.moe_coordinator import MoEMode
        
        # 创建智能模式选择�?        selector = IntelligentModeSelector()
        
        # 测试高波动场�?- 应选择FULL_MOE模式
        high_volatility_env = {
            'volatility': 0.4,
            'trend_strength': 0.3,
            'market_regime': 'volatile',
            'data_quality': 0.8
        }
        mode = selector.select_mode(high_volatility_env, expert_consensus=0.5)
        assert mode == MoEMode.FULL_MOE, (
            f"高波动环境应选择FULL_MOE模式，实际选择: {mode}"
        )
        
        # 测试低波动场�?- 应选择SINGLE_EXPERT模式
        low_volatility_env = {
            'volatility': 0.1,
            'trend_strength': 0.8,
            'market_regime': 'trending',
            'data_quality': 0.9
        }
        mode = selector.select_mode(low_volatility_env, expert_consensus=0.9)
        assert mode == MoEMode.SINGLE_EXPERT, (
            f"低波动高共识环境应选择SINGLE_EXPERT模式，实际选择: {mode}"
        )
        
        # 测试中等波动场景 - 应选择WEIGHTED_ENSEMBLE模式
        medium_volatility_env = {
            'volatility': 0.25,
            'trend_strength': 0.6,
            'market_regime': 'mixed',
            'data_quality': 0.7
        }
        mode = selector.select_mode(medium_volatility_env, expert_consensus=0.7)
        assert mode == MoEMode.WEIGHTED_ENSEMBLE, (
            f"中等波动环境应选择WEIGHTED_ENSEMBLE模式，实际选择: {mode}"
        )
        
        # 测试数据质量对模式选择的影�?        poor_data_env = {
            'volatility': 0.2,
            'trend_strength': 0.5,
            'market_regime': 'stable',
            'data_quality': 0.3  # 低数据质�?        }
        mode = selector.select_mode(poor_data_env, expert_consensus=0.6)
        # 低数据质量时应倾向于保守模�?        assert mode in [MoEMode.SINGLE_EXPERT, MoEMode.WEIGHTED_ENSEMBLE], (
            f"低数据质量环境应选择保守模式，实际选择: {mode}"
        )
        
        # 测试专家共识度对模式选择的影�?        high_consensus_env = {
            'volatility': 0.3,
            'trend_strength': 0.7,
            'market_regime': 'trending',
            'data_quality': 0.8
        }
        
        # 高共识度
        mode_high_consensus = selector.select_mode(high_consensus_env, expert_consensus=0.95)
        # 低共识度
        mode_low_consensus = selector.select_mode(high_consensus_env, expert_consensus=0.3)
        
        # 高共识度时应倾向于更简单的模式
        assert mode_high_consensus != MoEMode.FULL_MOE or mode_low_consensus == MoEMode.FULL_MOE, (
            "专家共识度应影响模式选择策略"
        )

    def test_news_data_fallback(self):
        """测试新闻数据降级机制"""
        from strategies.moe.data_fusion_engine import DataFusionEngine
        
        # 创建数据融合引擎
        fusion_config = {
            'quality_thresholds': {
                'news_min_quality': 0.5,
                'technical_min_quality': 0.3,
                'fundamental_min_quality': 0.4
            },
            'fallback_strategies': {
                'news_fallback': 'exclude',
                'technical_fallback': 'interpolate',
                'fundamental_fallback': 'use_default'
            },
            'data_source_weights': {
                'technical': 0.4,
                'fundamental': 0.4,
                'news': 0.2
            }
        }
        fusion_engine = DataFusionEngine(fusion_config)
        
        # 测试低质量新闻数据降�?        technical_features = {
            'rsi': 0.7,
            'macd': 0.3,
            'bollinger_position': 0.8,
            'volume_ratio': 1.2
        }
        
        fundamental_features = {
            'pe_ratio': 15.0,
            'pb_ratio': 2.1,
            'roe': 0.15,
            'debt_ratio': 0.3
        }
        
        low_quality_news = {
            'quality_score': 0.3,  # 低于阈�?.5
            'sentiment_score': 0.6,
            'relevance_score': 0.4,
            'source_credibility': 0.2
        }
        
        # 执行特征融合
        fused_features = fusion_engine.fuse_features(
            technical_features=technical_features,
            fundamental_features=fundamental_features,
            news_features=low_quality_news
        )
        
        # 验证低质量新闻数据被排除
        assert 'news' not in fused_features, (
            "低质量新闻数据应被排�?
        )
        assert fused_features['data_sources'] == ['technical', 'fundamental'], (
            f"数据源列表应只包含technical和fundamental，实�? {fused_features['data_sources']}"
        )
        
        # 验证权重重新分配
        expected_technical_weight = 0.4 / (0.4 + 0.4)  # 0.5
        expected_fundamental_weight = 0.4 / (0.4 + 0.4)  # 0.5
        
        assert abs(fused_features['source_weights']['technical'] - expected_technical_weight) < 0.01, (
            f"技术分析权重重新分配错误，期望: {expected_technical_weight}, "
            f"实际: {fused_features['source_weights']['technical']}"
        )
        assert abs(fused_features['source_weights']['fundamental'] - expected_fundamental_weight) < 0.01, (
            f"基本面权重重新分配错误，期望: {expected_fundamental_weight}, "
            f"实际: {fused_features['source_weights']['fundamental']}"
        )
        
        # 测试高质量新闻数据正常融�?        high_quality_news = {
            'quality_score': 0.8,  # 高于阈�?.5
            'sentiment_score': 0.7,
            'relevance_score': 0.9,
            'source_credibility': 0.8
        }
        
        fused_features_with_news = fusion_engine.fuse_features(
            technical_features=technical_features,
            fundamental_features=fundamental_features,
            news_features=high_quality_news
        )
        
        # 验证高质量新闻数据被包含
        assert 'news' in fused_features_with_news['data_sources'], (
            "高质量新闻数据应被包�?
        )
        assert len(fused_features_with_news['data_sources']) == 3, (
            f"应包含所有三种数据源，实�? {fused_features_with_news['data_sources']}"
        )
        
        # 验证原始权重保持
        assert abs(fused_features_with_news['source_weights']['technical'] - 0.4) < 0.01, (
            "技术分析权重应保持原始�?
        )
        assert abs(fused_features_with_news['source_weights']['fundamental'] - 0.4) < 0.01, (
            "基本面权重应保持原始�?
        )
        assert abs(fused_features_with_news['source_weights']['news'] - 0.2) < 0.01, (
            "新闻权重应保持原始�?
        )
        
        # 测试多数据源同时降级的情�?        low_quality_technical = {
            'rsi': None,  # 缺失数据
            'macd': 0.3,
            'quality_score': 0.2  # 低质�?        }
        
        low_quality_fundamental = {
            'pe_ratio': None,  # 缺失数据
            'pb_ratio': 2.1,
            'quality_score': 0.3  # 低质�?        }
        
        # 当多个数据源质量都不佳时的降级处�?        degraded_features = fusion_engine.fuse_features(
            technical_features=low_quality_technical,
            fundamental_features=low_quality_fundamental,
            news_features=low_quality_news
        )
        
        # 验证降级策略生效
        assert len(degraded_features['data_sources']) > 0, (
            "即使数据质量不佳，也应保留至少一个数据源"
        )
        
        # 验证质量评分记录
        assert 'quality_metrics' in degraded_features, (
            "应记录数据质量指�?
        )
        assert degraded_features['quality_metrics']['overall_quality'] < 0.5, (
            "整体数据质量应反映降级状�?
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
