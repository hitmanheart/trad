import unittest
from unittest.mock import MagicMock, patch

from news.analyzers.news_policy_baseloader import BaseNewsLoader
from news.entity_relation_extractor import EntityRelationExtractor
from strategies.training_evaluator_selector import TrainingEvaluatorSelector
from strategies.training_manager import TrainingManager


class TestTrainingEvaluatorSelector(unittest.TestCase):
    """测试训练评估选择器"""

    def setUp(self):
        """测试前的准备工作"""
        # 模拟配置管理器
        self.mock_config_manager = MagicMock()
        self.mock_config_manager.load_config = MagicMock()

        # 模拟数据加载器
        self.mock_data_loader = MagicMock()

        # 模拟股票池管理器
        self.mock_stock_pool_manager = MagicMock()
        self.mock_stock_pool_manager.get_stock_pool.return_value = [
            "000001.SZ",
            "000002.SZ",
            "000003.SZ",
        ]

        # 模拟新闻加载器和实体提取器
        self.mock_news_loader = MagicMock(spec=BaseNewsLoader)
        self.mock_entity_extractor = MagicMock(spec=EntityRelationExtractor)

        # 初始化训练管理器
        self.training_manager = TrainingManager()
        self.training_manager.setup(
            self.mock_data_loader,
            self.mock_stock_pool_manager,
            self.mock_news_loader,
            self.mock_entity_extractor,
        )

        # 初始化评估选择器
        self.evaluator_selector = TrainingEvaluatorSelector(self.training_manager)

    def test_initialization(self):
        """测试初始化"""
        self.assertIsNotNone(self.evaluator_selector)
        self.assertEqual(self.evaluator_selector.training_manager, self.training_manager)
        self.assertEqual(self.evaluator_selector.data_loader, self.mock_data_loader)
        self.assertEqual(self.evaluator_selector.stock_pool_manager, self.mock_stock_pool_manager)

    def test_evaluate_training_results(self):
        """测试训练结果评估"""
        # 模拟股票数据
        self.mock_data_loader.load_stock_data.return_value = MagicMock()

        # 执行评估
        test_start = "2023-01-01"
        test_end = "2023-03-31"
        results = self.evaluator_selector.evaluate_training_results(test_start, test_end)

        # 验证结果
        self.assertIsInstance(results, dict)
        self.mock_data_loader.load_stock_data.assert_called()
        self.mock_stock_pool_manager.get_stock_pool.assert_called_once()

    def test_select_best_models(self):
        """测试最佳模型选择"""
        # 模拟评估结果
        mock_evaluation_results = {
            "model1": {
                "returns": [0.1, 0.2, -0.1],
                "max_drawdown": 0.15,
                "win_trades": 7,
                "total_trades": 10,
                "total_profit": 1000,
                "total_loss": 500,
            },
            "model2": {
                "returns": [0.15, 0.25, -0.05],
                "max_drawdown": 0.1,
                "win_trades": 8,
                "total_trades": 10,
                "total_profit": 1200,
                "total_loss": 400,
            },
        }

        # 执行模型选择
        best_models = self.evaluator_selector.select_best_models(mock_evaluation_results)

        # 验证结果
        self.assertIsInstance(best_models, dict)
        self.assertIn("overall", best_models)
        self.assertIn("performance", best_models)
        self.assertIn("ranking", best_models)

    def test_automated_evaluation_selection(self):
        """测试自动化评估和选择流程"""
        # 模拟评估结果
        mock_evaluation_results = {
            "model1": {
                "returns": [0.1, 0.2, -0.1],
                "max_drawdown": 0.15,
                "win_trades": 7,
                "total_trades": 10,
                "total_profit": 1000,
                "total_loss": 500,
            }
        }

        # 模拟评估方法
        with patch.object(
            self.evaluator_selector,
            "evaluate_training_results",
            return_value=mock_evaluation_results,
        ):
            # 执行自动化评估和选择
            test_start = "2023-01-01"
            test_end = "2023-03-31"
            result = self.evaluator_selector.automated_evaluation_selection(test_start, test_end)

            # 验证结果
            self.assertIsInstance(result, dict)
            self.assertIn("overall", result)
            self.assertIn("performance", result)
            self.assertIn("ranking", result)
