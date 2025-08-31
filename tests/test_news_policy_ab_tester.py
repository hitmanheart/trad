"""
新闻政策A/B测试框架的最小集成测试
验证最小依赖路径的正确性
"""

import numpy as np
import pandas as pd
import pytest

from news.ab_testing.news_policy_ab_tester import NewsPolicyABTester


class TestNewsPolicyABTester:
    """测试新闻政策A/B测试器"""

    def test_initialization(self):
        """测试初始化"""
        tester = NewsPolicyABTester()
        assert tester.experiment_config["experiment_duration_days"] == 7
        assert tester.experiment_config["min_sample_size"] == 30

    def test_custom_config(self):
        """测试自定义配置"""
        config = {"promotion_threshold": 0.90, "experiment_duration_days": 14, "min_sample_size": 50}
        tester = NewsPolicyABTester(config)
        assert tester.experiment_config["experiment_duration_days"] == 14
        assert tester.experiment_config["min_sample_size"] == 50

    def test_setup_news_experiment(self):
        """测试实验设置"""
        tester = NewsPolicyABTester()
        variants = ["baseline", "enhanced_news", "policy_weighted"]

        config = tester.setup_news_experiment(variants, "news_weight")

        assert config["type"] == "news_weight"
        assert len(config["variants"]) == 3
        assert config["status"] == "active"
        assert "experiment_id" in config

    def test_evaluate_news_impact_basic(self):
        """测试基础评估功能"""
        tester = NewsPolicyABTester()

        # 创建测试数据
        dates = pd.date_range(start="2024-01-01", periods=30, freq="D")
        champion_data = pd.DataFrame({"returns": np.random.normal(0.001, 0.02, 30), "date": dates}).set_index("date")

        challenger_data = pd.DataFrame({"returns": np.random.normal(0.002, 0.02, 30), "date": dates}).set_index("date")

        result = tester.evaluate_news_impact(champion_data, challenger_data, "news_weight")

        assert "prob_challenger_is_better" in result
        assert "expected_lift" in result
        assert "news_metrics" in result
        assert result["experiment_type"] == "news_weight"

    def test_calculate_news_metrics(self):
        """测试新闻指标计算"""
        tester = NewsPolicyABTester()

        # 创建测试数据
        champion_data = pd.DataFrame({"returns": [0.01, -0.02, 0.03, -0.01, 0.02]})

        challenger_data = pd.DataFrame({"returns": [0.02, -0.01, 0.04, 0.00, 0.03]})

        # 测试不同实验类型
        metrics_weight = tester._calculate_news_metrics(champion_data, challenger_data, "news_weight")
        assert "info_ratio_diff" in metrics_weight

        metrics_policy = tester._calculate_news_metrics(champion_data, challenger_data, "policy_impact")
        assert "event_response_diff" in metrics_policy

        metrics_sentiment = tester._calculate_news_metrics(champion_data, challenger_data, "sentiment_factor")
        assert "direction_consistency" in metrics_sentiment

    def test_integration_with_existing_system(self):
        """测试与现有系统的集成"""
        tester = NewsPolicyABTester()

        # 验证可以复用父类方法
        assert hasattr(tester, "evaluate")
        assert hasattr(tester, "decide")

        # 验证新增功能
        assert hasattr(tester, "setup_news_experiment")
        assert hasattr(tester, "evaluate_news_impact")

    def test_minimal_dependency_check(self):
        """测试最小依赖"""
        # 确保只依赖核心模块

        # 检查导入依赖
        required_imports = ["pandas", "numpy"]
        for imp in required_imports:
            try:
                __import__(imp)
            except ImportError:
                pytest.skip(f"缺少依赖: {imp}")

    def test_get_experiment_summary(self):
        """测试实验摘要"""
        tester = NewsPolicyABTester()
        summary = tester.get_experiment_summary("test_exp_123")

        assert summary["experiment_id"] == "test_exp_123"
        assert summary["framework_version"] == "1.0.0"
        assert summary["status"] == "minimal_implementation"
        assert "next_steps" in summary


if __name__ == "__main__":
    # 运行快速验证测试
    pytest.main([__file__, "-v", "-k", "test_initialization or test_setup_news_experiment"])
