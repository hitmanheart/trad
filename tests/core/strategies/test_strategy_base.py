"""
策略基础功能单元测试
测试策略接口、基础策略类和策略管理器的核心功能
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

# 导入测试目标
from strategies.base_trader import BaseTrader
from strategies.strategy_registry import StrategyRegistry


class TestBaseTrader:
    """测试BaseTrader基础策略类"""

    def test_base_trader_initialization(self) -> None:
        """测试基础策略初始化"""
        config = {"name": "test_strategy", "version": "1.0.0", "parameters": {"param1": 0.5}}

        # 创建Mock子类
        class MockTrader(BaseTrader):
            def __init__(self, config: Mapping[str, object] | None = None) -> None:
                super().__init__(dict(config) if config is not None else None)

            def predict(self, data: pd.DataFrame) -> dict[str, float]:
                return {"AAPL": 0.5}

            def _core_decision_logic(
                self,
                data: object,
                market_data: object = None,
                portfolio: object = None,
                custom_params: dict[str, object] | None = None,
                context: dict[str, object] | None = None,
            ) -> dict[str, object]:
                _ = (data, market_data, portfolio, custom_params, context)
                return {"action": "hold"}

            def _pre_decision_hooks(self, data: object) -> None:
                """测试用的前置钩子实现"""
                pass

            def _post_decision_hooks(self, data: object, decision: dict[str, object]) -> None:
                """测试用的后置钩子实现"""
                pass

            def _update_state(self, trade_decision: dict[str, object]) -> None:
                """测试用的状态更新实现"""
                pass

        trader = MockTrader(config)

        assert trader.name == "test_strategy"
        assert trader.version == "1.0.0"
        assert trader.parameters["param1"] == 0.5

    def test_base_trader_abstract_methods(self) -> None:
        """测试抽象方法必须实现"""
        config = {"name": "test"}

        assert "_core_decision_logic" in BaseTrader.__abstractmethods__

        class MockTrader(BaseTrader):
            def __init__(self, config: Mapping[str, object] | None = None) -> None:
                super().__init__(dict(config) if config is not None else None)

            def _core_decision_logic(
                self,
                data: object,
                market_data: object = None,
                portfolio: object = None,
                custom_params: dict[str, object] | None = None,
                context: dict[str, object] | None = None,
            ) -> dict[str, object]:
                _ = (data, market_data, portfolio, custom_params, context)
                return {"action": "hold"}

        trader = MockTrader(config)
        assert trader.name == "test"

    def test_trader_predict_interface(self) -> None:
        """测试predict方法接口"""
        config = {"name": "test_trader"}

        class MockTrader(BaseTrader):
            def __init__(self, config: Mapping[str, object] | None = None) -> None:
                super().__init__(dict(config) if config is not None else None)

            def predict(self, data: pd.DataFrame) -> dict[str, float]:
                return {"AAPL": 0.3, "MSFT": -0.2}

            def _core_decision_logic(
                self,
                data: object,
                market_data: object = None,
                portfolio: object = None,
                custom_params: dict[str, object] | None = None,
                context: dict[str, object] | None = None,
            ) -> dict[str, object]:
                _ = (data, market_data, portfolio, custom_params, context)
                return {"action": "hold"}

            def _pre_decision_hooks(self, data: object) -> None:
                """测试用的前置钩子实现"""
                pass

            def _post_decision_hooks(self, data: object, decision: dict[str, object]) -> None:
                """测试用的后置钩子实现"""
                pass

            def _update_state(self, trade_decision: dict[str, object]) -> None:
                """测试用的状态更新实现"""
                pass

        trader = MockTrader(config)

        # 创建测试数据
        test_data = pd.DataFrame(
            {"timestamp": [datetime.now()], "symbol": ["AAPL"], "close": [150.0]}
        )

        result = trader.predict(test_data)

        assert isinstance(result, dict)
        assert "AAPL" in result
        assert isinstance(result["AAPL"], int | float)


class TestStrategyRegistry:
    """测试策略注册表功能"""

    @pytest.fixture
    def registry(self, tmp_path: Path) -> StrategyRegistry:
        """创建策略注册表实例"""
        return StrategyRegistry(str(tmp_path / "strategy_registry.json"))

    def test_strategy_registration(self, registry: StrategyRegistry) -> None:
        """测试策略注册功能"""
        from datetime import datetime

        from strategies.strategy_registry import StrategyMetadata, StrategyStatus, StrategyType

        # 创建策略元数据
        metadata = StrategyMetadata(
            strategy_id="",  # 将由register_strategy生成
            name="Test Strategy",
            description="测试策略",
            type=StrategyType.EXPERIMENTAL.value,
            status=StrategyStatus.PENDING.value,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            version="1.0.0",
            tags=["test"],
            parameters={"threshold": 0.05},
        )

        # 注册策略
        strategy_id = registry.register_strategy(metadata)

        # 验证注册成功
        retrieved_strategy = registry.get_strategy(strategy_id)
        assert retrieved_strategy is not None
        assert retrieved_strategy.name == "Test Strategy"

    def test_strategy_retrieval_by_environment(self, registry: StrategyRegistry) -> None:
        """测试按环境获取策略"""
        from datetime import datetime

        from strategies.strategy_registry import StrategyMetadata, StrategyStatus, StrategyType

        # 注册多个策略
        strategy_ids = []
        for i in range(3):
            metadata = StrategyMetadata(
                strategy_id="",
                name=f"Strategy {i}",
                description=f"测试策略 {i}",
                type=StrategyType.EXPERIMENTAL.value,
                status=StrategyStatus.PENDING.value,
                created_at=datetime.now().isoformat(),
                updated_at=datetime.now().isoformat(),
                version="1.0.0",
                tags=[f"env_{i}"],
            )
            strategy_id = registry.register_strategy(metadata)
            strategy_ids.append(strategy_id)

        # 测试获取策略
        all_strategies = registry.list_strategies()
        assert len(all_strategies) >= 3

        # 验证策略存在
        for strategy_id in strategy_ids:
            strategy = registry.get_strategy(strategy_id)
            assert strategy is not None

    def test_strategy_status_management(self, registry: StrategyRegistry) -> None:
        """测试策略状态管理"""
        from datetime import datetime

        from strategies.strategy_registry import StrategyMetadata, StrategyStatus, StrategyType

        # 创建策略元数据
        metadata = StrategyMetadata(
            strategy_id="",
            name="Status Test Strategy",
            description="状态测试策略",
            type=StrategyType.EXPERIMENTAL.value,
            status=StrategyStatus.PENDING.value,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            version="1.0.0",
        )

        # 注册策略
        strategy_id = registry.register_strategy(metadata)

        # 更新状态
        success = registry.update_strategy_status(strategy_id, StrategyStatus.ACTIVE)
        assert success

        # 验证状态更新
        updated_strategy = registry.get_strategy(strategy_id)
        assert updated_strategy is not None
        assert updated_strategy.status == StrategyStatus.ACTIVE.value




class TestStrategyPerformanceMetrics:
    """测试策略性能指标计算"""

    def test_sharpe_ratio_calculation(self) -> None:
        """测试夏普比率计算"""
        # 创建模拟收益率数据
        returns = pd.Series([0.01, 0.02, -0.01, 0.03, -0.005, 0.015])

        # 计算夏普比率
        sharpe_ratio = self._calculate_sharpe_ratio(returns)

        assert isinstance(sharpe_ratio, float)
        assert not pd.isna(sharpe_ratio)

    def test_max_drawdown_calculation(self) -> None:
        """测试最大回撤计算"""
        # 创建模拟净值曲线
        nav_curve = pd.Series([1.0, 1.1, 1.05, 1.2, 0.9, 1.15, 1.3])

        # 计算最大回撤
        max_drawdown = self._calculate_max_drawdown(nav_curve)

        assert isinstance(max_drawdown, float)
        assert max_drawdown <= 0  # 回撤应为负值或零
        assert max_drawdown >= -1  # 回撤不应超过100%

    def test_win_rate_calculation(self) -> None:
        """测试胜率计算"""
        # 创建模拟交易结果
        trade_returns = pd.Series([0.02, -0.01, 0.03, -0.005, 0.01, -0.02])

        # 计算胜率
        win_rate = self._calculate_win_rate(trade_returns)

        assert isinstance(win_rate, float)
        assert 0 <= win_rate <= 1

    def _calculate_sharpe_ratio(self, returns: pd.Series, risk_free_rate: float = 0.02) -> float:
        """计算夏普比率"""
        excess_returns = returns - risk_free_rate / 252  # 日化无风险利率
        return excess_returns.mean() / excess_returns.std() * (252**0.5)

    def _calculate_max_drawdown(self, nav_curve: pd.Series) -> float:
        """计算最大回撤"""
        peak = nav_curve.expanding().max()
        drawdown = (nav_curve - peak) / peak
        return drawdown.min()

    def _calculate_win_rate(self, trade_returns: pd.Series) -> float:
        """计算胜率"""
        winning_trades = (trade_returns > 0).sum()
        total_trades = len(trade_returns)
        return winning_trades / total_trades if total_trades > 0 else 0.0


class TestStrategyDataFlow:
    """测试策略数据流处理"""

    def test_data_preprocessing(self) -> None:
        """测试数据预处理"""
        # 创建原始市场数据
        raw_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2024-01-01", periods=100, freq="D"),
                "symbol": ["AAPL"] * 100,
                "open": [150 + i * 0.1 for i in range(100)],
                "high": [151 + i * 0.1 for i in range(100)],
                "low": [149 + i * 0.1 for i in range(100)],
                "close": [150.5 + i * 0.1 for i in range(100)],
                "volume": [1000000 + i * 1000 for i in range(100)],
            }
        )

        # 执行数据预处理
        processed_data = self._preprocess_market_data(raw_data)

        # 验证预处理结果
        assert "returns" in processed_data.columns
        assert "volatility" in processed_data.columns
        assert len(processed_data) == len(raw_data)
        assert not processed_data["returns"].isna().all()

    def test_feature_engineering(self) -> None:
        """测试特征工程"""
        # 创建基础数据
        base_data = pd.DataFrame(
            {
                "close": [100, 101, 99, 102, 98, 103, 97],
                "volume": [1000, 1100, 900, 1200, 800, 1300, 700],
            }
        )

        # 执行特征工程
        features = self._engineer_features(base_data)

        # 验证特征生成
        assert "price_momentum" in features.columns
        assert "volume_ratio" in features.columns
        assert len(features) == len(base_data)

    def _preprocess_market_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """数据预处理"""
        processed = data.copy()

        # 计算收益率
        processed["returns"] = processed["close"].pct_change()

        # 计算波动率（5日滚动标准差）
        processed["volatility"] = processed["returns"].rolling(5).std()

        return processed

    def _engineer_features(self, data: pd.DataFrame) -> pd.DataFrame:
        """特征工程"""
        features = data.copy()

        # 价格动量（5日变化率）
        features["price_momentum"] = features["close"].pct_change(5)

        # 成交量比率（当前成交量/5日平均成交量）
        features["volume_ratio"] = features["volume"] / features["volume"].rolling(5).mean()

        return features
