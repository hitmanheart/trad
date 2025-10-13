"""TribeManager 契约测试

验证部落管理器的核心功能和接口兼容�?""


from zcore.domain.market_env_judge import MarketEnvironment
from zcore.enums import TraderType
from zcore.rules.governance.tribe_manager import TribeManager


class TestTribeManagerContract:
    """TribeManager 契约测试"""

    def setup_method(self):
        """测试前设�?""
        self.tribe_manager = TribeManager()

    def test_tribe_manager_initialization(self):
        """测试部落管理器初始化"""
        assert isinstance(self.tribe_manager, TribeManager)
        assert hasattr(self.tribe_manager, '_tribes')
        assert hasattr(self.tribe_manager, '_environment_tribes')
        assert hasattr(self.tribe_manager, '_tribe_performance')
        assert hasattr(self.tribe_manager, '_tribe_strategies')

    def test_create_environment_tribe(self):
        """测试创建环境特定部落"""
        trader_type = TraderType.TREND
        environment = MarketEnvironment.BULL_MARKET
        
        tribe_id = self.tribe_manager.create_environment_tribe(
            trader_type, environment
        )
        
        assert tribe_id is not None
        assert isinstance(tribe_id, str)
        assert (trader_type, environment) in self.tribe_manager._environment_tribes
        assert self.tribe_manager._environment_tribes[(trader_type, environment)] == tribe_id

    def test_get_environment_performance(self):
        """测试获取环境性能数据"""
        trader_type = TraderType.TREND
        
        # 先创建一个部�?        tribe_id = self.tribe_manager.create_environment_tribe(
            trader_type, MarketEnvironment.BULL_MARKET
        )
        
        # 更新性能数据
        self.tribe_manager.update_tribe_performance(
            tribe_id, [0.05, 0.03, 0.02], {"sharpe_ratio": 1.5}
        )
        
        # 获取环境性能
        performance = self.tribe_manager.get_environment_performance(trader_type)
        
        assert isinstance(performance, dict)
        assert MarketEnvironment.BULL_MARKET in performance

    def test_register_tribe_strategy(self):
        """测试注册部落策略"""
        trader_type = TraderType.TREND
        environment = MarketEnvironment.BULL_MARKET
        
        tribe_id = self.tribe_manager.create_environment_tribe(
            trader_type, environment
        )
        
        strategy = {"name": "test_strategy", "params": {"window": 20}}
        
        result = self.tribe_manager.register_tribe_strategy(tribe_id, strategy)
        
        assert result is True
        assert tribe_id in self.tribe_manager._tribe_strategies
        assert strategy in self.tribe_manager._tribe_strategies[tribe_id]

    def test_update_tribe_performance(self):
        """测试更新部落性能"""
        trader_type = TraderType.TREND
        environment = MarketEnvironment.BULL_MARKET
        
        tribe_id = self.tribe_manager.create_environment_tribe(
            trader_type, environment
        )
        
        returns = [0.05, 0.03, 0.02, -0.01, 0.04]
        metrics = {"sharpe_ratio": 1.5, "max_drawdown": 0.05}
        
        result = self.tribe_manager.update_tribe_performance(
            tribe_id, returns, metrics
        )
        
        assert result is True
        assert tribe_id in self.tribe_manager._tribe_performance
        
        performance = self.tribe_manager._tribe_performance[tribe_id]
        assert "returns" in performance
        assert "metrics" in performance
        assert performance["returns"] == returns
        assert performance["metrics"] == metrics

    def test_get_tribe_info(self):
        """测试获取部落信息"""
        trader_type = TraderType.TREND
        environment = MarketEnvironment.BULL_MARKET
        
        tribe_id = self.tribe_manager.create_environment_tribe(
            trader_type, environment
        )
        
        tribe_info = self.tribe_manager.get_tribe_info(tribe_id)
        
        assert tribe_info is not None
        assert isinstance(tribe_info, dict)
        assert "trader_type" in tribe_info
        assert "environment" in tribe_info
        assert tribe_info["trader_type"] == trader_type
        assert tribe_info["environment"] == environment

    def test_list_tribes_by_type(self):
        """测试按类型列出部�?""
        trader_type = TraderType.TREND
        
        # 创建多个环境的部�?        tribe_id1 = self.tribe_manager.create_environment_tribe(
            trader_type, MarketEnvironment.BULL_MARKET
        )
        tribe_id2 = self.tribe_manager.create_environment_tribe(
            trader_type, MarketEnvironment.BEAR_MARKET
        )
        
        tribe_ids = self.tribe_manager.list_tribes_by_type(trader_type)
        
        assert isinstance(tribe_ids, list)
        assert tribe_id1 in tribe_ids
        assert tribe_id2 in tribe_ids

    def test_get_best_performing_tribe(self):
        """测试获取表现最佳的部落"""
        trader_type = TraderType.TREND
        
        # 创建两个部落
        tribe_id1 = self.tribe_manager.create_environment_tribe(
            trader_type, MarketEnvironment.BULL_MARKET
        )
        tribe_id2 = self.tribe_manager.create_environment_tribe(
            trader_type, MarketEnvironment.BEAR_MARKET
        )
        
        # 设置不同的性能数据
        self.tribe_manager.update_tribe_performance(
            tribe_id1, [0.05, 0.03, 0.02], {"sharpe_ratio": 1.5}
        )
        self.tribe_manager.update_tribe_performance(
            tribe_id2, [0.02, 0.01, 0.03], {"sharpe_ratio": 2.0}
        )
        
        best_tribe = self.tribe_manager.get_best_performing_tribe(trader_type)
        
        assert best_tribe is not None
        assert isinstance(best_tribe, dict)
        assert "tribe_id" in best_tribe
        assert "performance_score" in best_tribe

    def test_invalid_tribe_operations(self):
        """测试无效部落操作"""
        # 测试获取不存在的部落信息
        tribe_info = self.tribe_manager.get_tribe_info("non_existent_tribe")
        assert tribe_info is None
        
        # 测试向不存在的部落注册策�?        result = self.tribe_manager.register_tribe_strategy(
            "non_existent_tribe", {"name": "test"}
        )
        assert result is False
        
        # 测试更新不存在的部落性能
        result = self.tribe_manager.update_tribe_performance(
            "non_existent_tribe", [0.01], {}
        )
        assert result is False

    def test_environment_performance_caching(self):
        """测试环境性能缓存机制"""
        trader_type = TraderType.TREND
        
        # 创建部落并更新性能
        tribe_id = self.tribe_manager.create_environment_tribe(
            trader_type, MarketEnvironment.BULL_MARKET
        )
        self.tribe_manager.update_tribe_performance(
            tribe_id, [0.05, 0.03], {"sharpe_ratio": 1.5}
        )
        
        # 第一次获取性能数据
        performance1 = self.tribe_manager.get_environment_performance(trader_type)
        
        # 第二次获取性能数据（应该使用缓存）
        performance2 = self.tribe_manager.get_environment_performance(trader_type)
        
        assert performance1 == performance2
        assert trader_type in self.tribe_manager._env_performance_cache

    def test_tribe_id_uniqueness(self):
        """测试部落ID唯一�?""
        trader_type = TraderType.TREND
        environment = MarketEnvironment.BULL_MARKET
        
        # 创建同样类型和环境的部落应该返回相同的ID
        tribe_id1 = self.tribe_manager.create_environment_tribe(
            trader_type, environment
        )
        tribe_id2 = self.tribe_manager.create_environment_tribe(
            trader_type, environment
        )
        
        assert tribe_id1 == tribe_id2

    def test_performance_history_tracking(self):
        """测试性能历史记录追踪"""
        trader_type = TraderType.TREND
        environment = MarketEnvironment.BULL_MARKET
        
        tribe_id = self.tribe_manager.create_environment_tribe(
            trader_type, environment
        )
        
        # 多次更新性能
        self.tribe_manager.update_tribe_performance(
            tribe_id, [0.05], {"sharpe_ratio": 1.5}
        )
        self.tribe_manager.update_tribe_performance(
            tribe_id, [0.03], {"sharpe_ratio": 1.6}
        )
        
        # 检查历史记�?        assert tribe_id in self.tribe_manager._performance_history
        history = self.tribe_manager._performance_history[tribe_id]
        assert len(history) == 2
        assert all("timestamp" in record for record in history)
        assert all("returns" in record for record in history)
        assert all("metrics" in record for record in history)
