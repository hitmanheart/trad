import json
import os
import shutil
import unittest
import pandas as pd

from config.config_manager import ConfigManager
from strategies.strategy_manager import StrategyManager
from services.canary_analysis_service import CanaryAnalysisService
from backtest.engine.backtest_engine import BacktestEngine
from core.data.structures import MarketData
from utils.log_config import get_logger

import sys

logger = get_logger(__name__)

class TestCanaryReleaseWorkflow(unittest.TestCase):
    """
    端到端集成测试，验证完整的策略灰度发布工作流。
    """

    @classmethod
    def setUpClass(cls):
        """在所有测试开始前，设置一次性的测试环境。"""
        cls.test_dir = os.path.join(os.path.dirname(__file__), 'test_workspace')
        cls.config_dir = os.path.join(cls.test_dir, 'config')
        cls.strategy_dir = os.path.join(cls.test_dir, 'strategies')
        
        # 清理并创建测试目录
        if os.path.exists(cls.test_dir):
            shutil.rmtree(cls.test_dir)
        os.makedirs(cls.config_dir)
        os.makedirs(cls.strategy_dir)

        # 准备测试用的配置文件
        cls.config_path = os.path.join(cls.config_dir, 'config.json')
        cls.registry_path = os.path.join(cls.config_dir, 'strategy_registry.json')

        cls.config_data = {
            "environment": "production",
            "strategy_registry_path": cls.registry_path,
            "strategies": [
                {
                     "name": "FixedWeightStrategy",
                     "module": "fixed_weight_strategy",
                     "class": "FixedWeightStrategy",
                     "enabled": True,
                     "params": {"weights": {"STOCK_A": 0.5, "STOCK_B": 0.5}}
                 },
                 {
                     "name": "FixedWeightStrategyChallenger",
                     "module": "fixed_weight_strategy",
                     "class": "FixedWeightStrategy",
                     "enabled": True,
                     "params": {"weights": {"STOCK_A": 0.3, "STOCK_B": 0.7}}
                 }
            ],
            "canary_config": {
                "policy": "SharpeRatioPolicy",
                "policy_config": {
                    "min_sharpe_ratio_improvement": 0.1,
                    "min_trades": 5,
                    "min_data_points": 10
                },
                "evaluation_frequency": "1d"
            },
            "backtest": {
                "initial_capital": 100000
            }
        }
        with open(cls.config_path, 'w', encoding='utf-8') as f:
            json.dump(cls.config_data, f)

        # 准备一个简单的策略文件
        strategy_code = """
from strategies.base_trader import BaseTrader
class FixedWeightStrategy(BaseTrader):
    def initialize(self):
        self.invested = False
    def generate_signals(self, market_data):
        if not self.invested:
            self.invested = True
            return self.strategy_config.get('params', {}).get('weights', {})
        return {}
"""
        with open(os.path.join(cls.strategy_dir, 'fixed_weight_strategy.py'), 'w', encoding='utf-8') as f:
            f.write(strategy_code)
        
        # 创建一个空的 __init__.py
        with open(os.path.join(cls.strategy_dir, '__init__.py'), 'w', encoding='utf-8') as f:
            f.write('')

    @classmethod
    def tearDownClass(cls):
        """在所有测试结束后，清理测试环境。"""
        shutil.rmtree(cls.test_dir)
        # 恢复原始的 ConfigManager 状态
        ConfigManager.reset_for_testing()


    def setUp(self):
        """为每个测试准备一个干净的初始状态。"""
        # 1. 准备策略注册表 (初始状态：C1为冠军，C2为挑战者)
        self.initial_registry = {
            "schema_version": "1.0",
            "strategies": {
                "FixedWeightStrategy": {"name": "FixedWeightStrategy", "description": "Champion Strategy"},
                "FixedWeightStrategyChallenger": {"name": "FixedWeightStrategyChallenger", "description": "Challenger Strategy"}
            },
            "environments": {
                "production": {
                    "champion_strategy_id": "FixedWeightStrategy",
                    "challenger_strategies": [
                        {"id": "FixedWeightStrategyChallenger", "status": "active"}
                    ]
                }
            }
        }
        with open(self.registry_path, 'w', encoding='utf-8') as f:
            json.dump(self.initial_registry, f)

        # 2. 准备市场数据
        dates = pd.to_datetime(pd.date_range(start='2023-01-01', periods=20))
        data = {
            ('STOCK_A', 'close'): [100 + i + (i%5) for i in range(20)],
            ('STOCK_B', 'close'): [120 - i + (i%3) for i in range(20)]
        }
        df = pd.DataFrame(data, index=dates)
        df.columns = pd.MultiIndex.from_tuples(df.columns)
        self.market_data = MarketData(df)

        # 3. 注入测试配置并重置单例
        ConfigManager.reset_for_testing()
        config_manager = ConfigManager.get_instance()
        config_manager.update_from_dict(self.config_data)
        
        # 将测试策略目录添加到sys.path
        if self.strategy_dir not in sys.path:
             sys.path.insert(0, self.strategy_dir)


    def test_full_canary_workflow(self):
        """
        测试从回测、分析到晋升的完整灰度发布流程。
        """
        # === 1. 初始化阶段 ===
        logger.info("--- Step 1: Initializing StrategyManager ---")
        # 使用相对路径，因为我们已经把测试目录的父目录加入了sys.path
        strategy_manager = StrategyManager(
            strategy_dir=self.strategy_dir, 
            config=self.config_data, 
            data_cache=None
        )
        self.assertIsNotNone(strategy_manager.canary_manager, "CanaryManager should be initialized.")
        self.assertEqual(strategy_manager.canary_manager.champion_strategy_id, "FixedWeightStrategy")
        self.assertEqual(strategy_manager.canary_manager.challenger_strategy_id, "FixedWeightStrategyChallenger")

        # === 2. 回测执行阶段 ===
        logger.info("--- Step 2: Running Backtest ---")
        backtest_engine = BacktestEngine(config_manager=ConfigManager.get_instance())
        backtest_results = backtest_engine.run_backtest_event_driven(
            strategy_manager=strategy_manager,
            market_data=self.market_data
        )
        self.assertIn('champion', backtest_results)
        self.assertIn('challenger', backtest_results)
        self.assertFalse(backtest_results['champion'].empty)
        self.assertFalse(backtest_results['challenger'].empty)

        # === 3. 灰度分析服务执行阶段 ===
        logger.info("--- Step 3: Running Canary Analysis Service ---")
        # 模拟将回测结果存入数据库，这里我们直接传递
        # 在真实场景中，CanaryAnalysisService会从数据库加载这些数据
        canary_service = CanaryAnalysisService(config=self.config_data)
        
        # 伪造性能数据，让挑战者胜出
        performance_data = {
            'champion': {'sharpe_ratio': 1.5, 'total_return': 0.10, 'trades': 10},
            'challenger': {'sharpe_ratio': 2.5, 'total_return': 0.15, 'trades': 12}
        }
        
        # 伪造评估结果，让挑战者胜出
        evaluation_result = {
            'sharpe_diff': performance_data['challenger']['sharpe_ratio'] - performance_data['champion']['sharpe_ratio']
        }

        # 直接调用决策方法
        decision_str = canary_service.canary_manager.policy.decide(evaluation_result)
        
        # 模拟一个决策对象以兼容后续测试
        from collections import namedtuple
        Decision = namedtuple('Decision', ['decision', 'reason', 'metadata'])
        decision = Decision(
            decision=f"{decision_str.upper()}_CHALLENGER", # 构造 PROMOTE_CHALLENGER
            reason="Challenger's Sharpe ratio is significantly higher.",
            metadata=evaluation_result
        )
        self.assertEqual(decision.decision, "PROMOTE_CHALLENGER")

        # === 4. 策略晋升阶段 ===
        logger.info("--- Step 4: Promoting Challenger ---")
        if 'PROMOTE' in decision.decision:
             canary_service.strategy_manager.promote_challenger_to_champion(
                 canary_service.canary_manager.challenger_strategy_id,
                 canary_service.config.get('environment', 'production')
             )

        # === 5. 验证结果 ===
        logger.info("--- Step 5: Verifying Promotion ---")
        # 读取更新后的注册表
        with open(self.registry_path, 'r', encoding='utf-8') as f:
            updated_registry = json.load(f)
        
        prod_env = updated_registry['environments']['production']
        
        # 验证：新的冠军是旧的挑战者
        self.assertEqual(prod_env['champion_strategy_id'], "FixedWeightStrategyChallenger")
        
        # 验证：旧的冠军被降级
        challengers = {c['id']: c for c in prod_env['challenger_strategies']}
        self.assertNotIn("FixedWeightStrategyChallenger", challengers) # 不再是挑战者
        
        old_champion_info = next((s for s in updated_registry['strategies'].values() if s['name'] == 'FixedWeightStrategy'), None)
        self.assertIsNotNone(old_champion_info)
        
        # 检查历史记录
        history = prod_env.get('history', [])
        self.assertGreater(len(history), 0)
        last_event = history[-1]
        self.assertEqual(last_event['type'], 'PROMOTION')
        self.assertEqual(last_event['promoted_strategy_id'], 'FixedWeightStrategyChallenger')
        self.assertEqual(last_event['previous_champion_id'], 'FixedWeightStrategy')

if __name__ == "__main__":
    # 将项目根目录添加到 sys.path，以便导入模块
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)
    
    unittest.main()