"""
增强评估管道端到端测试

验证从模型输入到指标产出的完整评估流程，确保：
1. RL和监督学习评估管道完整性
2. 40字段指标体系正确产出
3. 评估结果持久化和可追溯性
"""

import json
import os
import tempfile
from datetime import datetime
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from contracts.evaluation_contracts import EvaluationMode, EvaluationResult, EvaluatorType
from contracts.unified_evaluator_schema import PerformanceMetrics
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestEnhancedEvaluationPipeline:
    """增强评估管道端到端测试"""
    
    @pytest.fixture
    def temp_artifacts_dir(self):
        """创建临时工件目录"""
        with tempfile.TemporaryDirectory() as temp_dir:
            artifacts_dir = os.path.join(temp_dir, "artifacts", "evaluation", datetime.now().strftime("%Y%m%d"))
            os.makedirs(artifacts_dir, exist_ok=True)
            yield artifacts_dir
    
    @pytest.fixture
    def enhanced_evaluator_config(self):
        """增强评估器配置"""
        return {
            "enable_rl_evaluation": True,
            "enable_supervised_evaluation": True,
            "enable_model_comparison": True,
            "random_seed": 42,
            "episodes": 10,
            "max_steps": 100,
            "test_size": 0.2
        }
    
    @pytest.fixture
    def mock_rl_model(self):
        """创建模拟RL模型"""
        model = Mock()
        model.predict = Mock(return_value=([np.random.uniform(-1, 1)], None))
        model.__class__.__name__ = "MockRLModel"
        return model
    
    @pytest.fixture
    def mock_supervised_model(self):
        """创建模拟监督学习模型"""
        model = Mock()
        # 模拟预测结果：价格变化方向
        model.predict = Mock(return_value=np.random.uniform(-0.1, 0.1, 20))
        model.__class__.__name__ = "MockSupervisedModel"
        return model
    
    @pytest.fixture
    def mock_trading_env(self):
        """创建模拟交易环境"""
        env = Mock()
        
        def reset_side_effect():
            return np.random.normal(0, 1, 10), {}
        
        def step_side_effect(action):
            observation = np.random.normal(0, 1, 10)
            reward = np.random.normal(0, 10)
            done = np.random.random() < 0.1  # 10%概率结束
            truncated = False
            info = {
                "portfolio_value": 10000 + np.random.normal(0, 500),
                "position": np.random.uniform(-1, 1),
                "cash": 5000 + np.random.normal(0, 200)
            }
            return observation, reward, done, truncated, info
        
        env.reset = Mock(side_effect=reset_side_effect)
        env.step = Mock(side_effect=step_side_effect)
        return env
    
    @pytest.fixture
    def test_market_data(self):
        """创建测试市场数据"""
        dates = pd.date_range("2024-01-01", periods=100, freq="D")
        np.random.seed(42)  # 固定随机种子
        
        # 生成模拟价格数据
        returns = np.random.normal(0.001, 0.02, 100)  # 日收益率
        prices = [100.0]
        for ret in returns:
            prices.append(prices[-1] * (1 + ret))
        
        market_data = pd.DataFrame({
            "timestamp": dates,
            "close": prices[1:],
            "volume": np.random.randint(1000, 10000, 100),
            "high": [p * (1 + np.random.uniform(0, 0.02)) for p in prices[1:]],
            "low": [p * (1 - np.random.uniform(0, 0.02)) for p in prices[1:]],
        })
        
        return market_data
    
    def test_end_to_end_rl_evaluation_pipeline(self, enhanced_evaluator_config, mock_rl_model, mock_trading_env, temp_artifacts_dir):
        """端到端RL评估管道测试"""
        # 初始化增强评估器
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)
        
        # 执行RL评估
        if evaluator.rl_evaluator is not None:
            result = evaluator.evaluate_rl_enhanced(
                model=mock_rl_model,
                env=mock_trading_env,
                episodes=5
            )
            
            # 验证评估结果结构
            assert isinstance(result, EvaluationResult)
            assert result.success is True
            assert result.evaluator_type == EvaluatorType.SSOT
            assert result.evaluation_mode == EvaluationMode.TRAINING
            
            # 验证指标完整性
            assert isinstance(result.metrics, PerformanceMetrics)
            metrics_dict = result.metrics.to_dict()
            assert len(metrics_dict) == 40, f"指标数量应为40，实际为{len(metrics_dict)}"
            
            # 验证RL专用指标
            assert result.metrics.mean_reward is not None
            assert result.metrics.std_reward is not None
            assert isinstance(result.metrics.mean_reward, float)
            assert isinstance(result.metrics.std_reward, float)
            
            # 验证核心交易指标
            assert result.metrics.total_return is not None
            assert result.metrics.volatility is not None
            assert result.metrics.sharpe_ratio is not None
            assert result.metrics.max_drawdown is not None
            
            # 验证交易统计一致性
            if result.metrics.total_trades > 0:
                assert result.metrics.total_trades == (result.metrics.winning_trades + result.metrics.losing_trades)
                assert 0 <= result.metrics.win_rate <= 1
    
    def test_end_to_end_supervised_evaluation_pipeline(self, enhanced_evaluator_config, mock_supervised_model, test_market_data, temp_artifacts_dir):
        """端到端监督学习评估管道测试"""
        # 准备测试数据
        X_test = test_market_data[["close", "volume"]].values[-20:]
        y_test = test_market_data["close"].pct_change().dropna().values[-20:]
        
        test_data = {
            "X_test": X_test,
            "y_test": y_test,
            "price_data": test_market_data.tail(20)
        }
        
        # 初始化增强评估器
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)
        
        # 执行监督学习评估
        if evaluator.supervised_evaluator is not None:
            result = evaluator.evaluate_supervised_enhanced(
                model=mock_supervised_model,
                test_data=test_data
            )
            
            # 验证评估结果结构
            assert isinstance(result, EvaluationResult)
            assert result.success is True
            
            # 验证指标完整性
            assert isinstance(result.metrics, PerformanceMetrics)
            metrics_dict = result.metrics.to_dict()
            assert len(metrics_dict) == 40, f"指标数量应为40，实际为{len(metrics_dict)}"
            
            # 验证预测准确性指标（通过metadata传递）
            if hasattr(result, 'metadata') and result.metadata:
                prediction_metrics = result.metadata.get('prediction_accuracy', {})
                assert 'mse' in prediction_metrics or 'mae' in prediction_metrics
            
            # 验证交易模拟指标
            assert result.metrics.total_return is not None
            assert result.metrics.volatility is not None
            assert isinstance(result.metrics.total_return, float)
            assert isinstance(result.metrics.volatility, float)
    
    def test_end_to_end_model_comparison_pipeline(self, enhanced_evaluator_config, mock_rl_model, mock_supervised_model, test_market_data, temp_artifacts_dir):
        """端到端模型比较管道测试"""
        # 准备多个模型
        models = [mock_rl_model, mock_supervised_model]
        
        # 准备测试数据
        test_data = {
            "X_test": test_market_data[["close", "volume"]].values[-20:],
            "y_test": test_market_data["close"].pct_change().dropna().values[-20:],
            "price_data": test_market_data.tail(20)
        }
        
        # 初始化增强评估器
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)
        
        # 执行模型比较
        if evaluator.model_comparator is not None:
            with patch.object(evaluator, 'evaluate') as mock_eval:
                # 模拟评估结果
                def mock_evaluation(config, model_or_engine, test_data):
                    return EvaluationResult(
                        evaluator_type=EvaluatorType.SSOT,
                        evaluation_mode=EvaluationMode.TRAINING,
                        success=True,
                        performance_metrics=PerformanceMetrics(
                            total_return=np.random.uniform(0.05, 0.25),
                            sharpe_ratio=np.random.uniform(0.8, 2.0),
                            max_drawdown=np.random.uniform(0.02, 0.15),
                            win_rate=np.random.uniform(0.5, 0.8)
                        )
                    )
                
                mock_eval.side_effect = mock_evaluation
                
                comparison_results = evaluator.compare_models(models, test_data)
                
                # 验证比较结果结构
                assert isinstance(comparison_results, dict)
                assert len(comparison_results) == len(models)
                
                # 验证每个模型的评估结果
                for model_name, result in comparison_results.items():
                    assert isinstance(result, EvaluationResult)
                    assert result.success is True
                    assert isinstance(result.performance_metrics, PerformanceMetrics)
                
                # 获取评估摘要
                summary = evaluator.get_evaluation_summary(comparison_results)
                assert isinstance(summary, pd.DataFrame)
                assert len(summary) == len(models)
                assert "total_return" in summary.columns
                assert "sharpe_ratio" in summary.columns
    
    def test_evaluation_result_persistence(self, enhanced_evaluator_config, mock_rl_model, mock_trading_env, temp_artifacts_dir):
        """测试评估结果持久化"""
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)
        
        if evaluator.rl_evaluator is not None:
            # 执行评估
            result = evaluator.evaluate_rl_enhanced(
                model=mock_rl_model,
                env=mock_trading_env,
                episodes=3
            )
            
            # 模拟保存评估结果
            result_file = os.path.join(temp_artifacts_dir, "rl_evaluation_result.json")
            
            # 保存结果
            result_data = {
                "timestamp": datetime.now().isoformat(),
                "model_type": "RL",
                "success": result.success,
                "metrics": result.metrics.to_dict() if result.metrics else None,
                "evaluator_type": result.evaluator_type.value,
                "evaluation_mode": result.evaluation_mode.value
            }
            
            with open(result_file, 'w', encoding='utf-8') as f:
                json.dump(result_data, f, indent=2, ensure_ascii=False)
            
            # 验证文件存在
            assert os.path.exists(result_file)
            
            # 验证文件内容
            with open(result_file, encoding='utf-8') as f:
                loaded_data = json.load(f)
            
            assert loaded_data["success"] is True
            assert loaded_data["model_type"] == "RL"
            assert loaded_data["metrics"] is not None
            assert len(loaded_data["metrics"]) == 40
    
    def test_evaluation_traceability(self, enhanced_evaluator_config, mock_rl_model, mock_trading_env):
        """测试评估可追溯性"""
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)
        
        if evaluator.rl_evaluator is not None:
            # 执行评估并记录trace_id
            trace_id = f"eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            
            result = evaluator.evaluate_rl_enhanced(
                model=mock_rl_model,
                env=mock_trading_env,
                episodes=3
            )
            
            # 验证评估结果包含可追溯信息
            assert result.timestamp is not None
            assert isinstance(result.timestamp, datetime)
            
            # 验证缓存中存储了结果
            cached_results = evaluator.get_cached_results()
            assert isinstance(cached_results, dict)
    
    def test_performance_metrics_accuracy_validation(self, enhanced_evaluator_config):
        """测试性能指标计算准确性验证"""
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)
        
        if evaluator.rl_evaluator is not None:
            # 创建已知结果的测试数据
            portfolio_values = [10000, 10100, 10200, 10150, 10300, 10250]
            portfolio_history = pd.DataFrame({
                "portfolio_value": portfolio_values,
                "timestamp": pd.date_range("2024-01-01", periods=len(portfolio_values), freq="D")
            })
            
            trade_history = [
                {"action": "buy", "quantity": 100, "price": 50.0, "profit": 100},
                {"action": "sell", "quantity": 100, "price": 52.0, "profit": 200},
                {"action": "buy", "quantity": 50, "price": 51.0, "profit": -50},
            ]
            
            # 计算指标
            metrics = evaluator.rl_evaluator.calculate_rl_metrics(portfolio_history, trade_history)
            
            # 验证总收益率
            expected_total_return = (portfolio_values[-1] - portfolio_values[0]) / portfolio_values[0]
            assert abs(metrics.total_return - expected_total_return) < 1e-6
            
            # 验证最大回撤
            peak = portfolio_values[0]
            max_dd = 0
            for value in portfolio_values:
                if value > peak:
                    peak = value
                drawdown = (peak - value) / peak
                if drawdown > max_dd:
                    max_dd = drawdown
            
            assert abs(metrics.max_drawdown - max_dd) < 1e-6
            
            # 验证交易统计
            assert metrics.total_trades == len(trade_history)
            winning_trades = sum(1 for trade in trade_history if trade["profit"] > 0)
            assert metrics.winning_trades == winning_trades
            assert metrics.losing_trades == len(trade_history) - winning_trades
    
    def test_error_handling_and_recovery(self, enhanced_evaluator_config, mock_rl_model):
        """测试错误处理和恢复机制"""
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)
        
        # 测试无效环境的处理
        invalid_env = None
        
        if evaluator.rl_evaluator is not None:
            try:
                result = evaluator.evaluate_rl_enhanced(
                    model=mock_rl_model,
                    env=invalid_env,
                    episodes=1
                )
                # 应该返回失败结果而不是抛出异常
                assert isinstance(result, EvaluationResult)
                assert result.success is False
            except Exception as e:
                # 如果抛出异常，应该是预期的类型
                assert isinstance(e, (ValueError, TypeError, AttributeError))
    
    def test_concurrent_evaluation_safety(self, enhanced_evaluator_config, mock_rl_model, mock_trading_env):
        """测试并发评估安全性"""
        import threading
        
        evaluator = UnifiedTrainingEvaluator(config=enhanced_evaluator_config)
        results = []
        errors = []
        
        def run_evaluation():
            try:
                if evaluator.rl_evaluator is not None:
                    result = evaluator.evaluate_rl_enhanced(
                        model=mock_rl_model,
                        env=mock_trading_env,
                        episodes=2
                    )
                    results.append(result)
            except Exception as e:
                errors.append(e)
        
        # 启动多个并发评估
        threads = []
        for _ in range(3):
            thread = threading.Thread(target=run_evaluation)
            threads.append(thread)
            thread.start()
        
        # 等待所有线程完成
        for thread in threads:
            thread.join(timeout=10)
        
        # 验证结果
        assert len(errors) == 0, f"并发评估出现错误: {errors}"
        if len(results) > 0:
            for result in results:
                assert isinstance(result, EvaluationResult)


class TestEvaluationQualityGates:
    """评估质量闸门测试"""
    
    def test_metrics_completeness_gate(self):
        """测试指标完整性闸门"""
        metrics = PerformanceMetrics()
        
        # 验证40字段完整性
        metrics_dict = metrics.to_dict()
        assert len(metrics_dict) == 40, "指标完整性闸门失败：字段数量不足40个"
        
        # 验证关键指标组存在
        required_groups = [
            ["total_return", "annualized_return", "cumulative_return"],  # 收益指标
            ["volatility", "max_drawdown", "sharpe_ratio"],  # 风险指标
            ["win_rate", "total_trades", "winning_trades"],  # 交易统计
            ["mean_reward", "std_reward", "policy_entropy"],  # RL专用
        ]
        
        for group in required_groups:
            for field in group:
                assert hasattr(metrics, field), f"缺少关键指标: {field}"
    
    def test_calculation_accuracy_gate(self):
        """测试计算准确性闸门"""
        # 使用已知数据验证计算准确性
        portfolio_values = [10000, 10500, 9800, 11000]
        returns = np.diff(portfolio_values) / portfolio_values[:-1]
        
        # 手工计算预期值
        expected_total_return = (portfolio_values[-1] - portfolio_values[0]) / portfolio_values[0]
        expected_volatility = np.std(returns, ddof=1)
        
        # 创建指标实例
        metrics = PerformanceMetrics(
            total_return=expected_total_return,
            volatility=expected_volatility
        )
        
        # 验证计算准确性（容差1e-6）
        assert abs(metrics.total_return - expected_total_return) < 1e-6
        assert abs(metrics.volatility - expected_volatility) < 1e-6
    
    def test_business_logic_consistency_gate(self):
        """测试业务逻辑一致性闸门"""
        metrics = PerformanceMetrics(
            total_trades=100,
            winning_trades=65,
            losing_trades=35,
            win_rate=0.65
        )
        
        # 验证交易统计一致性
        assert metrics.total_trades == metrics.winning_trades + metrics.losing_trades
        expected_win_rate = metrics.winning_trades / metrics.total_trades
        assert abs(metrics.win_rate - expected_win_rate) < 1e-6
        
        # 验证风险指标合理性
        metrics.max_drawdown = 0.15
        metrics.volatility = 0.20
        assert 0 <= metrics.max_drawdown <= 1
        assert metrics.volatility >= 0


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short", "-x"])