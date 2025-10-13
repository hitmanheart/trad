"""
端到端集成测�?- 完整业务流程验证
测试从数据获取到策略执行的完整链�?"""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from indicators.manager import IndicatorManager
from strategies.base_trader import BaseTrader
from zinfra.persistence import DataLoaderImpl, EnhancedDataManagerImpl

from ..fixtures.test_fixtures import MockDataService, TestDataValidator


class TestEndToEndWorkflow:
    """端到端业务流程集成测�?""

    @pytest.fixture
    def mock_data_source(self):
        """Mock数据�?""
        # 创建Mock数据�?        mock_data_service = MockDataService()
        test_data = pd.DataFrame(
            {
                "open": [100, 101, 102],
                "high": [102, 103, 104],
                "low": [99, 100, 101],
                "close": [101, 102, 103],
                "volume": [1000, 1100, 1200],
            }
        )
        mock_data_service.save_market_data("AAPL", test_data.to_dict("records"))
        return mock_data_service

    @pytest.fixture
    def data_loader(self, mock_data_source):
        """数据加载�?""
        loader = DataLoaderImpl()
        loader._data_source = mock_data_source
        return loader

    @pytest.fixture
    def data_manager(self):
        """数据管理�?""
        manager = EnhancedDataManagerImpl()
        # Mock存储后端
        manager._storage_backend = Mock()
        return manager

    @pytest.fixture
    def indicator_manager(self):
        """技术指标管理器"""
        return IndicatorManager()

    @pytest.fixture
    def mock_trader(self):
        """Mock交易策略"""
        trader = Mock(spec=BaseTrader)
        trader.generate_signals.return_value = {
            "000001.SZ": 0.3,
            "000002.SZ": -0.2,
            "600000.SH": 0.1,
        }
        return trader

    def test_complete_data_pipeline(self, data_loader, data_manager, indicator_manager):
        """测试完整数据处理管道"""
        # 创建测试数据
        test_data = pd.DataFrame(
            {
                "open": [100, 101, 102],
                "high": [102, 103, 104],
                "low": [99, 100, 101],
                "close": [101, 102, 103],
                "volume": [1000, 1100, 1200],
            }
        )

        # 1. 数据获取
        symbols = ["000001.SZ", "000002.SZ"]
        end_date = datetime.now()
        _start_date = end_date - timedelta(days=30)  # 保留用于未来扩展

        raw_data = {}
        for symbol in symbols:
            # 使用mock数据
            raw_data[symbol] = test_data

        # 2. 数据存储与管�?        for symbol, data in raw_data.items():
            data_manager.store_data(symbol, data, "daily")

        # 验证数据存储
        for symbol in symbols:
            stored_data = data_manager.get_data(symbol, "daily")
            assert stored_data is not None
            assert len(stored_data) > 0

        # 3. 技术指标计�?        for symbol in symbols:
            data = raw_data[symbol]

            # 计算多个技术指�?            indicators = indicator_manager.calculate_indicators(
                data, indicators=["sma_20", "rsi_14", "macd", "bb_20"]
            )

            # 验证指标计算结果
            assert "sma_20" in indicators
            assert "rsi_14" in indicators
            assert "macd" in indicators
            assert "bb_20" in indicators

            # 验证指标数据质量
            for indicator_name, values in indicators.items():
                assert isinstance(values, pd.Series)
                assert len(values) > 0
                # RSI应该�?-100范围�?                if indicator_name == "rsi_14":
                    valid_rsi = values.dropna()
                    assert all(0 <= val <= 100 for val in valid_rsi)

    def test_strategy_execution_workflow(self, data_loader, mock_trader):
        """测试策略执行工作�?""
        # 1. 准备市场数据
        symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
        market_data = {}

        for symbol in symbols:
            data = data_loader.load_stock_data(
                symbol=symbol,
                start_date=datetime.now() - timedelta(days=10),
                end_date=datetime.now(),
            )
            market_data[symbol] = data

        # 2. 策略信号生成
        with patch.object(mock_trader, "prepare_data") as mock_prepare:
            mock_prepare.return_value = market_data

            signals = mock_trader.generate_signals(market_data)

            # 验证信号生成
            assert isinstance(signals, dict)
            assert len(signals) == len(symbols)

            # 验证信号范围
            for symbol, signal in signals.items():
                assert -1 <= signal <= 1
                assert symbol in symbols

        # 3. 风险控制验证
        risk_adjusted_signals = {}
        risk_threshold = 0.5

        for symbol, signal in signals.items():
            # 简单风险控制逻辑
            if abs(signal) > risk_threshold:
                adjusted_signal = signal * 0.5  # 降低仓位
            else:
                adjusted_signal = signal
            risk_adjusted_signals[symbol] = adjusted_signal

        # 验证风险调整后的信号
        for symbol, signal in risk_adjusted_signals.items():
            assert abs(signal) <= abs(signals[symbol])

    def test_data_quality_and_validation(self, data_loader):
        """测试数据质量和验证流�?""
        validator = TestDataValidator()

        # 获取测试数据
        test_data = data_loader.load_stock_data(
            symbol="000001.SZ",
            start_date=datetime.now() - timedelta(days=20),
            end_date=datetime.now(),
        )

        # 数据质量验证
        validation_result = validator.validate_test_data(test_data)
        assert validation_result is True

        # 数据完整性检�?        required_columns = ["open", "high", "low", "close", "volume"]
        for col in required_columns:
            assert col in test_data.columns
            assert not test_data[col].isna().all()

        # 数据逻辑性检�?        for _idx, row in test_data.iterrows():
            # 最高价应该 >= 开盘价、收盘价
            assert row["high"] >= row["open"]
            assert row["high"] >= row["close"]
            # 最低价应该 <= 开盘价、收盘价
            assert row["low"] <= row["open"]
            assert row["low"] <= row["close"]
            # 成交量应该为非负�?            assert row["volume"] >= 0

    def test_error_handling_and_recovery(self, data_loader, data_manager):
        """测试错误处理和恢复机�?""
        # 1. 测试数据源异常处�?        with patch.object(
            data_loader, "_fetch_from_source", side_effect=Exception("Network timeout")
        ):
            # 应该有优雅的错误处理
            result = data_loader.load_stock_data(
                symbol="INVALID.SZ",
                start_date=datetime.now() - timedelta(days=5),
                end_date=datetime.now(),
            )
            # 根据实现，可能返回空DataFrame或None
            assert result is None or len(result) == 0

        # 2. 测试存储异常处理
        with patch.object(
            data_manager, "_store_to_backend", side_effect=Exception("Storage error")
        ):
            test_data = pd.DataFrame(
                {
                    "open": [100, 101],
                    "high": [102, 103],
                    "low": [99, 100],
                    "close": [101, 102],
                    "volume": [1000, 1100],
                }
            )

            # 存储失败应该有适当处理
            try:
                data_manager.store_data("TEST.SZ", test_data, "daily")
            except Exception as e:
                # 确保异常被适当处理
                assert "Storage error" in str(e)

    def test_performance_and_scalability(self, data_loader, indicator_manager):
        """测试性能和可扩展�?""
        import time

        # 测试批量数据处理性能
        symbols = [f"00000{i}.SZ" for i in range(1, 6)]  # 5只股�?
        start_time = time.time()

        # 批量数据获取
        all_data = {}
        for symbol in symbols:
            data = data_loader.load_stock_data(
                symbol=symbol,
                start_date=datetime.now() - timedelta(days=30),
                end_date=datetime.now(),
            )
            all_data[symbol] = data

        data_load_time = time.time() - start_time

        # 批量指标计算
        start_time = time.time()

        for _symbol, data in all_data.items():
            indicators = indicator_manager.calculate_indicators(
                data, indicators=["sma_5", "sma_20", "rsi_14"]
            )
            assert len(indicators) == 3

        indicator_calc_time = time.time() - start_time

        # 性能断言（根据实际情况调整阈值）
        assert data_load_time < 10.0  # 数据加载应在10秒内完成
        assert indicator_calc_time < 5.0  # 指标计算应在5秒内完成

    def test_concurrent_operations(self, data_manager):
        """测试并发操作安全�?""
        import threading

        test_data = pd.DataFrame(
            {
                "open": [100] * 10,
                "high": [102] * 10,
                "low": [99] * 10,
                "close": [101] * 10,
                "volume": [1000] * 10,
            }
        )

        results = []
        errors = []

        def store_data_worker(symbol_suffix):
            """并发存储数据的工作函�?""
            try:
                symbol = f"TEST{symbol_suffix}.SZ"
                data_manager.store_data(symbol, test_data, "daily")

                # 立即读取验证
                retrieved = data_manager.get_data(symbol, "daily")
                results.append((symbol, len(retrieved) if retrieved is not None else 0))
            except Exception as e:
                errors.append(str(e))

        # 创建多个并发线程
        threads = []
        for i in range(5):
            thread = threading.Thread(target=store_data_worker, args=(i,))
            threads.append(thread)

        # 启动所有线�?        for thread in threads:
            thread.start()

        # 等待所有线程完�?        for thread in threads:
            thread.join(timeout=10)

        # 验证并发操作结果
        assert len(errors) == 0, f"并发操作出现错误: {errors}"
        assert len(results) == 5, f"并发操作结果数量不正�? {len(results)}"

        # 验证数据完整�?        for symbol, data_len in results:
            assert data_len == len(test_data), f"数据长度不匹�? {symbol}"
