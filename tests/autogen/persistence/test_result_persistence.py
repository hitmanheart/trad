import unittest
from unittest.mock import MagicMock, patch

from autogen.persistence.result_persistence import ResultPersistence


class TestResultPersistence(unittest.TestCase):
    @patch("autogen.persistence.result_persistence.MongoPersistenceAdapter")
    def setUp(self, mock_mongo_adapter):
        """使用补丁替换 MongoPersistenceAdapter，隔离外部存储依赖。"""
        self.mock_adapter_instance = mock_mongo_adapter.return_value
        self.persistence = ResultPersistence()
        # 将默认创建的适配器替换为我们的 mock 实例
        self.persistence.adapter = self.mock_adapter_instance

    def _create_mock_strategy(self, name: str):
        """创建一个带有 to_dict 方法的策略替身，避免被识别为 DEAP Individual。"""
        strategy = MagicMock(spec_set=["to_dict"])  # 仅暴露 to_dict 方法
        strategy.to_dict.return_value = {"name": name, "params": {"p1": 1}}
        return strategy

    def test_save_generation_results_calls_adapter(self):
        """验证 save_generation_results 会调用适配器，并检查入参结构。"""
        generation = 1
        trader_key = "CONSERVATIVE"  # 使用字符串键，符合 ResultPersistence 的键转换逻辑
        best_strategies = {
            trader_key: [
                (self._create_mock_strategy("best_strat_1"), {"sharpe_ratio": 1.5}),
            ]
        }
        population = {
            trader_key: [
                self._create_mock_strategy("pop_strat_1"),
                self._create_mock_strategy("pop_strat_2"),
            ]
        }

        # 执行保存
        self.persistence.save_generation_results(generation, best_strategies, population)

        # 断言：适配器方法被调用一次
        self.mock_adapter_instance.save_generation_results.assert_called_once()

        # 断言：检查传入适配器的数据结构
        call_args, _ = self.mock_adapter_instance.save_generation_results.call_args
        saved_data = call_args[0]

        self.assertIn("generation", saved_data)
        self.assertEqual(saved_data["generation"], generation)

        self.assertIn("best_strategies_by_trader", saved_data)
        self.assertIn(trader_key, saved_data["best_strategies_by_trader"])
        self.assertEqual(len(saved_data["best_strategies_by_trader"][trader_key]), 1)
        self.assertEqual(
            saved_data["best_strategies_by_trader"][trader_key][0][0]["name"], "best_strat_1"
        )
        self.assertEqual(
            saved_data["best_strategies_by_trader"][trader_key][0][1]["sharpe_ratio"], 1.5
        )

        self.assertIn("population_by_trader", saved_data)
        self.assertIn(trader_key, saved_data["population_by_trader"])
        self.assertEqual(len(saved_data["population_by_trader"][trader_key]), 2)
        self.assertEqual(saved_data["population_by_trader"][trader_key][0]["name"], "pop_strat_1")


if __name__ == "__main__":
    unittest.main()
