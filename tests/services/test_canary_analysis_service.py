import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from unittest.mock import MagicMock, patch

from core.governance.canary_policy import SharpeRatioPolicy
from services.canary_analysis_service import CanaryAnalysisService


class TestCanaryAnalysisService(unittest.TestCase):
    """
    单元测试，用于验证 CanaryAnalysisService 的功能。
    """

    def setUp(self):
        """
        在每个测试用例开始前，设置模拟的配置和依赖。
        """
        self.config = {
            "environment": "production",
            "strategy_dir": "strategies/",
            "strategy_registry_path": "config/strategy_registry.json",
            "canary_config": {
                "policy": "SharpeRatioPolicy",
                "analysis_interval_hours": 1,
                "policy_config": {"sharpe_ratio_threshold": 1.5, "min_trades_threshold": 10},
            },
            "performance_db_config": {"host": "mock_host", "port": 27017, "db_name": "mock_db"},
        }

        # 模拟性能数据
        self.mock_champion_performance = {"sharpe_ratio": 1.8, "total_trades": 50}
        self.mock_challenger_performance = {"sharpe_ratio": 2.2, "total_trades": 60}

        # Patch 依赖
        self.patcher_retriever = patch("services.canary_analysis_service.PerformanceRetriever")
        self.mock_retriever_class = self.patcher_retriever.start()
        self.mock_retriever_instance = self.mock_retriever_class.return_value
        self.mock_retriever_instance.get_performance.side_effect = [
            self.mock_champion_performance,
            self.mock_challenger_performance,
        ]

        self.patcher_strategy_manager = patch("services.canary_analysis_service.StrategyManager")
        self.mock_strategy_manager_class = self.patcher_strategy_manager.start()
        self.mock_strategy_manager_instance = self.mock_strategy_manager_class.return_value
        self.mock_strategy_manager_instance.get_champion_strategy_id.return_value = "champion_v1"
        self.mock_strategy_manager_instance.get_challenger_strategy_ids.return_value = ["challenger_a"]

        self.patcher_logger = patch("services.canary_analysis_service.logger")
        self.mock_logger = self.patcher_logger.start()

        # 初始化服务实例
        self.service = CanaryAnalysisService(self.config)

    def tearDown(self):
        """
        在每个测试用例结束后，停止 patcher。
        """
        self.patcher_retriever.stop()
        self.patcher_strategy_manager.stop()
        self.patcher_logger.stop()

    def test_initialization(self):
        """
        测试服务是否能被正确初始化。
        """
        self.mock_strategy_manager_class.assert_called_once_with(
            strategy_dir=self.config.get("strategy_dir"), config=self.config, data_cache=None, load_strategies=False
        )
        self.assertIsNotNone(self.service.canary_manager)
        self.assertEqual(self.service.canary_manager.champion_strategy_id, "champion_v1")
        self.assertEqual(self.service.canary_manager.challenger_strategy_id, "challenger_a")
        self.assertIsInstance(self.service.canary_manager.policy, SharpeRatioPolicy)
        self.mock_retriever_class.assert_called_once_with(self.config["performance_db_config"])

    def test_run_analysis_cycle_promote(self):
        """
        测试分析周期能否正确做出 "PROMOTE" 决策并触发更新。
        """
        # 模拟决策为 PROMOTE
        mock_decision = {
            "action": "PROMOTE",
            "reason": "Challenger Sharpe Ratio (2.2) > Champion (1.8) and threshold (1.5)",
        }
        self.service.canary_manager.run_evaluation = MagicMock(return_value=mock_decision)
        mock_market_context = {"market": "bull"}
        self.service.canary_manager.get_current_market_context = MagicMock(return_value=mock_market_context)

        self.service.run_analysis_cycle()

        # 验证
        self.mock_retriever_instance.get_performance.assert_any_call("champion_v1")
        self.mock_retriever_instance.get_performance.assert_any_call("challenger_a")
        self.service.canary_manager.run_evaluation.assert_called_once_with(
            self.mock_champion_performance, self.mock_challenger_performance, market_context=mock_market_context
        )
        self.service.strategy_manager.promote_challenger_to_champion.assert_called_once_with(
            "challenger_a", "production"
        )
        challenger_id = self.service.canary_manager.challenger_strategy_id
        self.mock_logger.info.assert_any_call(
            f"评估决策: {mock_decision['action']}. 原因: {mock_decision['reason']}. 正在提升挑战者 {challenger_id}..."
        )


if __name__ == "__main__":
    unittest.main()
