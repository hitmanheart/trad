"""
统一评估流水线端到端测试

验证从配置创建到结果产出的完整评估流程：
1. 配置验证和标准化
2. 评估器选择和路由
3. 数据加载和预处理
4. 评估执行和结果生成
5. 结果格式化和持久化
6. 异常处理和降级策略

使用固定随机种子确保结果可重现。
"""

import json
import tempfile
from datetime import datetime
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluatorType,
)
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestUnifiedEvaluationPipeline:
    """统一评估流水线端到端测试"""

    @pytest.fixture(autouse=True)
    def setup_test_environment(self):
        """设置测试环境"""
        # 固定随机种子确保可重现性
        np.random.seed(42)

        # 创建临时目录用于测试文件
        self.temp_dir = tempfile.mkdtemp()

        # 模拟市场数据
        self.mock_market_data = self._create_mock_market_data()

        yield

        # 清理临时文件
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _create_mock_market_data(self) -> pd.DataFrame:
        """创建模拟市场数据"""
        dates = pd.date_range(start="2023-01-01", end="2023-12-31", freq="D")

        # 生成模拟价格数据（使用固定种子）
        np.random.seed(42)
        base_price = 100.0
        returns = np.random.normal(0.0005, 0.02, len(dates))  # 日收益率
        prices = [base_price]

        for ret in returns[1:]:
            prices.append(prices[-1] * (1 + ret))

        return pd.DataFrame(
            {
                "date": dates,
                "open": prices,
                "high": [p * (1 + abs(np.random.normal(0, 0.01))) for p in prices],
                "low": [p * (1 - abs(np.random.normal(0, 0.01))) for p in prices],
                "close": prices,
                "volume": np.random.randint(1000000, 10000000, len(dates)),
            }
        )

    @pytest.fixture
    def evaluator(self):
        """创建评估器实例"""
        return UnifiedTrainingEvaluator()

    @pytest.fixture
    def training_config(self):
        """创建训练配置"""
        return EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-06-30",
            initial_capital=100000.0,
            strategy_config={"lookback_period": 20, "signal_threshold": 0.02, "position_size": 0.1},
        )

    @pytest.fixture
    def validation_config(self):
        """创建验证配置"""
        return EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.VALIDATION,
            symbol="000001.SZ",
            start_date="2023-07-01",
            end_date="2023-12-31",
            initial_capital=100000.0,
            commission=0.001,
            slippage=0.001,
            save_portfolio_history=True,
            save_trade_history=True,
        )

    def test_complete_training_pipeline(self, evaluator, training_config):
        """测试完整训练流水线"""
        # 创建评估请求
        request = EvaluationRequest(config=training_config)

        # Mock SSOT评估器返回合理结果
        mock_ssot_result = {
            "fitness": 0.75,
            "total_return": 0.12,
            "sharpe_ratio": 1.1,
            "max_drawdown": 0.08,
            "win_rate": 0.62,
            "total_trades": 85,
            "winning_trades": 53,
            "losing_trades": 32,
            "profit_factor": 1.8,
            "volatility": 0.15,
            "annual_return": 0.25,
        }

        with patch.object(evaluator, "_ssot_evaluator") as mock_ssot:
            mock_ssot.evaluate.return_value = mock_ssot_result

            # 执行评估
            response = evaluator.evaluate(request)

            # 验证响应成功
            assert response.is_success(), f"评估失败: {response.result.error_message}"

            # 验证结果结构
            result = response.result
            assert result.evaluator_type == EvaluatorType.SSOT
            assert result.evaluation_mode == EvaluationMode.TRAINING
            assert result.success is True
            assert result.error_message is None

            # 验证性能指标
            assert result.overall_fitness == 0.75
            assert result.base_metrics.total_return == 0.12
            assert result.base_metrics.sharpe_ratio == 1.1
            assert result.base_metrics.max_drawdown == 0.08
            assert result.base_metrics.win_rate == 0.62
            assert result.base_metrics.total_trades == 85

            # 验证时间戳
            assert result.evaluation_start_time is not None
            assert result.evaluation_end_time is not None
            assert result.evaluation_end_time >= result.evaluation_start_time

            # 验证配置信息
            assert result.symbol == "000001.SZ"
            assert result.start_date == "2023-01-01"
            assert result.end_date == "2023-06-30"

    def test_complete_validation_pipeline(self, evaluator, validation_config):
        """测试完整验证流水线"""
        request = EvaluationRequest(config=validation_config)

        # Mock回测引擎返回详细结果
        mock_backtest_result = {
            "total_return": 0.08,
            "annual_return": 0.16,
            "max_drawdown": 0.05,
            "sharpe_ratio": 0.9,
            "volatility": 0.18,
            "calmar_ratio": 3.2,
            "total_trades": 45,
            "winning_trades": 28,
            "losing_trades": 17,
            "profit_factor": 1.6,
            "portfolio_history": [
                {"date": "2023-07-01", "value": 100000, "position": 0},
                {"date": "2023-07-02", "value": 101000, "position": 1000},
                {"date": "2023-07-03", "value": 102000, "position": 1000},
            ],
            "trade_history": [
                {"date": "2023-07-02", "action": "buy", "quantity": 1000, "price": 10.0},
                {"date": "2023-07-10", "action": "sell", "quantity": 500, "price": 10.5},
            ],
        }

        with patch.object(evaluator, "_backtest_engine") as mock_backtest:
            mock_backtest.run_backtest.return_value = mock_backtest_result

            # 执行评估
            response = evaluator.evaluate(request)

            # 验证响应成功
            assert response.is_success()

            # 验证结果结构
            result = response.result
            assert result.evaluator_type == EvaluatorType.BACKTEST
            assert result.evaluation_mode == EvaluationMode.VALIDATION

            # 验证性能指标
            assert result.base_metrics.total_return == 0.08
            assert result.base_metrics.annual_return == 0.16
            assert result.base_metrics.calmar_ratio == 3.2

            # 验证历史数据
            assert len(result.portfolio_history) == 3
            assert len(result.trade_history) == 2

            # 验证历史数据结构
            portfolio_entry = result.portfolio_history[0]
            assert "date" in portfolio_entry
            assert "value" in portfolio_entry

            trade_entry = result.trade_history[0]
            assert "date" in trade_entry
            assert "action" in trade_entry
            assert "quantity" in trade_entry

    def test_autogen_evaluation_pipeline(self, evaluator):
        """测试AutoGen评估流水线"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.AUTOGEN,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="000002.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
            evaluator_specific_config={
                "population_size": 50,
                "generations": 10,
                "mutation_rate": 0.1,
            },
        )

        request = EvaluationRequest(
            config=config,
            population_phenotypes=[
                {"param1": 0.5, "param2": 0.8, "param3": 0.3},
                {"param1": 0.7, "param2": 0.6, "param3": 0.9},
            ],
        )

        # Mock AutoGen评估器返回完整结果
        mock_autogen_result = {
            "base_performance": {
                "total_return": 0.20,
                "sharpe_ratio": 1.4,
                "max_drawdown": 0.07,
                "win_rate": 0.70,
                "total_trades": 150,
                "winning_trades": 105,
                "losing_trades": 45,
                "profit_factor": 2.1,
                "volatility": 0.14,
                "annual_return": 0.20,
            },
            "contextual_performance": {
                "alpha": 0.08,
                "beta": 0.85,
                "volatility_adaptation": 0.75,
                "trend_adaptation": 0.80,
                "trade_efficiency": 0.85,
                "position_efficiency": 0.78,
                "consistency_score": 0.72,
                "stability_score": 0.68,
            },
            "novelty_metrics": {
                "novelty_score": 0.82,
                "diversity_score": 0.75,
                "innovation_index": 0.88,
            },
        }

        with patch.object(evaluator, "_autogen_evaluator") as mock_autogen:
            mock_autogen.evaluate.return_value = mock_autogen_result

            # 执行评估
            response = evaluator.evaluate(request)

            # 验证响应成功
            assert response.is_success()

            # 验证结果结构
            result = response.result
            assert result.evaluator_type == EvaluatorType.AUTOGEN
            assert result.evaluation_mode == EvaluationMode.TESTING

            # 验证基础性能指标
            base_metrics = result.base_metrics
            assert base_metrics.total_return == 0.20
            assert base_metrics.sharpe_ratio == 1.4
            assert base_metrics.win_rate == 0.70
            assert base_metrics.total_trades == 150

            # 验证情境性能指标
            contextual_metrics = result.contextual_metrics
            assert contextual_metrics.alpha == 0.08
            assert contextual_metrics.beta == 0.85
            assert contextual_metrics.volatility_adaptation == 0.75
            assert contextual_metrics.trade_efficiency == 0.85

            # 验证新颖性指标
            novelty_metrics = result.novelty_metrics
            assert novelty_metrics.novelty_score == 0.82
            assert novelty_metrics.diversity_score == 0.75
            assert novelty_metrics.innovation_index == 0.88

    def test_error_handling_pipeline(self, evaluator, training_config):
        """测试错误处理流水线"""
        request = EvaluationRequest(config=training_config)

        # Mock评估器抛出异常
        with patch.object(evaluator, "_ssot_evaluator") as mock_ssot:
            mock_ssot.evaluate.side_effect = Exception("模拟评估失败")

            # 执行评估
            response = evaluator.evaluate(request)

            # 验证错误处理
            assert not response.is_success()
            assert response.result.success is False
            assert "SSOT评估器执行失败" in response.result.error_message
            assert "模拟评估失败" in response.result.error_message

            # 验证错误结果结构完整性
            result = response.result
            assert result.evaluator_type == EvaluatorType.SSOT
            assert result.evaluation_mode == EvaluationMode.TRAINING
            assert result.overall_fitness == 0.0
            assert result.evaluation_start_time is not None
            assert result.evaluation_end_time is not None

    def test_configuration_validation_pipeline(self, evaluator):
        """测试配置验证流水线"""
        # 测试空配置
        response = evaluator.evaluate(None)
        assert not response.is_success()
        assert "评估请求不能为空" in response.result.error_message

        # 测试无效配置
        invalid_request = EvaluationRequest(config=None)
        response = evaluator.evaluate(invalid_request)
        assert not response.is_success()
        assert "评估配置不能为空" in response.result.error_message

    def test_result_serialization_pipeline(self, evaluator, training_config):
        """测试结果序列化流水线"""
        request = EvaluationRequest(config=training_config)

        mock_result = {
            "fitness": 0.85,
            "total_return": 0.15,
            "sharpe_ratio": 1.2,
            "max_drawdown": 0.08,
        }

        with patch.object(evaluator, "_ssot_evaluator") as mock_ssot:
            mock_ssot.evaluate.return_value = mock_result

            response = evaluator.evaluate(request)

            # 验证结果可以序列化为字典
            result_dict = response.result.to_dict()

            # 验证字典结构完整性
            required_fields = [
                "evaluator_type",
                "evaluation_mode",
                "success",
                "overall_fitness",
                "base_metrics",
                "contextual_metrics",
                "novelty_metrics",
                "evaluation_start_time",
                "evaluation_end_time",
            ]

            for field in required_fields:
                assert field in result_dict, f"缺少字段: {field}"

            # 验证嵌套结构
            assert isinstance(result_dict["base_metrics"], dict)
            assert isinstance(result_dict["contextual_metrics"], dict)
            assert isinstance(result_dict["novelty_metrics"], dict)

            # 验证可以JSON序列化
            json_str = json.dumps(result_dict, ensure_ascii=False, indent=2)
            assert len(json_str) > 0

            # 验证可以反序列化
            deserialized = json.loads(json_str)
            assert deserialized["evaluator_type"] == "ssot_evaluator"
            assert deserialized["overall_fitness"] == 0.85

    def test_multi_evaluator_consistency(self, evaluator):
        """测试多评估器一致性"""
        # 使用相同配置测试不同评估器
        base_config_dict = {
            "symbol": "000001.SZ",
            "start_date": "2023-01-01",
            "end_date": "2023-06-30",
            "initial_capital": 100000.0,
            "evaluation_mode": EvaluationMode.TRAINING,
        }

        evaluator_types = [EvaluatorType.SSOT, EvaluatorType.BACKTEST, EvaluatorType.AUTOGEN]
        responses = []

        for eval_type in evaluator_types:
            config = EvaluationConfig(evaluator_type=eval_type, **base_config_dict)
            request = EvaluationRequest(config=config)

            # Mock相应的评估器
            mock_result = {
                "total_return": 0.10,
                "sharpe_ratio": 1.0,
                "max_drawdown": 0.05,
                "win_rate": 0.60,
                "total_trades": 50,
            }

            if eval_type == EvaluatorType.SSOT:
                mock_result["fitness"] = 0.70
                with patch.object(evaluator, "_ssot_evaluator") as mock:
                    mock.evaluate.return_value = mock_result
                    response = evaluator.evaluate(request)
            elif eval_type == EvaluatorType.BACKTEST:
                with patch.object(evaluator, "_backtest_engine") as mock:
                    mock.run_backtest.return_value = mock_result
                    response = evaluator.evaluate(request)
            else:  # AUTOGEN
                mock_result = {
                    "base_performance": mock_result,
                    "contextual_performance": {"alpha": 0.02, "beta": 0.9},
                    "novelty_metrics": {"novelty_score": 0.6},
                }
                with patch.object(evaluator, "_autogen_evaluator") as mock:
                    mock.evaluate.return_value = mock_result
                    response = evaluator.evaluate(request)

            responses.append(response)

        # 验证所有响应都成功
        for i, response in enumerate(responses):
            assert response.is_success(), f"评估器 {evaluator_types[i]} 失败"

        # 验证基础指标一致性
        for response in responses:
            result = response.result
            assert result.base_metrics.total_return == 0.10
            assert result.base_metrics.sharpe_ratio == 1.0
            assert result.base_metrics.max_drawdown == 0.05

    def test_performance_benchmarks(self, evaluator, training_config):
        """测试性能基准"""
        request = EvaluationRequest(config=training_config)

        mock_result = {"fitness": 0.80, "total_return": 0.12, "sharpe_ratio": 1.1}

        with patch.object(evaluator, "_ssot_evaluator") as mock_ssot:
            mock_ssot.evaluate.return_value = mock_result

            # 记录执行时间
            start_time = datetime.now()
            response = evaluator.evaluate(request)
            end_time = datetime.now()

            execution_time = (end_time - start_time).total_seconds()

            # 验证执行成功
            assert response.is_success()

            # 验证执行时间合理（应该很快，因为是Mock）
            assert execution_time < 1.0, f"执行时间过长: {execution_time}秒"

            # 验证结果时间戳准确性
            result = response.result
            eval_duration = (
                result.evaluation_end_time - result.evaluation_start_time
            ).total_seconds()
            assert eval_duration >= 0
            assert eval_duration < execution_time + 0.1  # 允许小误差
