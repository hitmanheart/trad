"""标准化测试模拟框架

提供统一的模拟对象和数据生成器，确保测试的一致性和可靠性。
"""

from typing import Any
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import talib

from config.path_manager import get_path_manager
from core.logging.log_config import get_logger

logger = get_logger(__name__)


class MockDataGenerator:
    """模拟数据生成器

    生成用于测试的标准化模拟数据。
    """

    @staticmethod
    def generate_stock_data(
        symbol: str = "000001.SZ",
        start_date: str = "2020-01-01",
        end_date: str = "2023-12-31",
        freq: str = "D",
        include_volume: bool = True,
        seed: int | None = 42,
    ) -> pd.DataFrame:
        """生成模拟股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            freq: 频率（D=日，H=小时等）
            include_volume: 是否包含成交量
            seed: 随机种子

        Returns:
            包含OHLCV数据的DataFrame
        """
        if seed is not None:
            np.random.seed(seed)

        # 生成日期索引
        date_range = pd.date_range(start=start_date, end=end_date, freq=freq)
        n_periods = len(date_range)

        # 生成基础价格数据（使用随机游走模拟真实价格走势）
        base_price = 10.0
        returns = np.random.normal(0.001, 0.02, n_periods)  # 日收益率
        prices = base_price * np.exp(np.cumsum(returns))

        # 生成OHLC数据
        high_factor = np.random.uniform(1.0, 1.05, n_periods)
        low_factor = np.random.uniform(0.95, 1.0, n_periods)
        open_factor = np.random.uniform(0.98, 1.02, n_periods)

        data = {
            "open": prices * open_factor,
            "high": prices * high_factor,
            "low": prices * low_factor,
            "close": prices,
        }

        if include_volume:
            # 生成成交量数据（与价格变化相关）
            base_volume = 1000000
            volume_factor = 1 + np.abs(returns) * 10  # 价格波动大时成交量增加
            data["volume"] = (base_volume * volume_factor).astype(int)

        df = pd.DataFrame(data, index=date_range)
        df.index.name = "date"

        # 确保OHLC逻辑正确
        df["high"] = df[["open", "high", "low", "close"]].max(axis=1)
        df["low"] = df[["open", "high", "low", "close"]].min(axis=1)

        return df

    @staticmethod
    def generate_technical_indicators(
        df: pd.DataFrame,
        include_ma: bool = True,
        include_macd: bool = True,
        include_rsi: bool = True,
        include_bollinger: bool = True,
    ) -> pd.DataFrame:
        """为股票数据生成技术指标

        Args:
            df: 包含OHLCV数据的DataFrame
            include_ma: 是否包含移动平均线
            include_macd: 是否包含MACD
            include_rsi: 是否包含RSI
            include_bollinger: 是否包含布林带

        Returns:
            包含技术指标的DataFrame
        """
        result_df = df.copy()
        close_prices = df["close"].values

        if include_ma:
            result_df["ma_5"] = talib.SMA(close_prices, timeperiod=5)
            result_df["ma_10"] = talib.SMA(close_prices, timeperiod=10)
            result_df["ma_20"] = talib.SMA(close_prices, timeperiod=20)

        if include_macd:
            macd, macd_signal, macd_hist = talib.MACD(close_prices)
            result_df["macd"] = macd
            result_df["macd_signal"] = macd_signal
            result_df["macd_hist"] = macd_hist

        if include_rsi:
            result_df["rsi"] = talib.RSI(close_prices, timeperiod=14)

        if include_bollinger:
            bb_upper, bb_middle, bb_lower = talib.BBANDS(close_prices)
            result_df["bb_upper"] = bb_upper
            result_df["bb_middle"] = bb_middle
            result_df["bb_lower"] = bb_lower

        return result_df


class MockTalibFunctions:
    """模拟talib函数

    提供与真实talib函数兼容的模拟实现，确保测试数据的一致性。
    """

    @staticmethod
    def mock_sma(close_prices: np.ndarray, timeperiod: int = 30) -> np.ndarray:
        """模拟简单移动平均线

        Args:
            close_prices: 收盘价数组
            timeperiod: 时间周期

        Returns:
            SMA值数组，长度与输入相同
        """
        result = np.full_like(close_prices, np.nan, dtype=np.float64)

        # 计算真实的SMA值
        for i in range(timeperiod - 1, len(close_prices)):
            result[i] = np.mean(close_prices[i - timeperiod + 1 : i + 1])

        return result

    @staticmethod
    def mock_macd(
        close_prices: np.ndarray, fastperiod: int = 12, slowperiod: int = 26, signalperiod: int = 9
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """模拟MACD指标

        Args:
            close_prices: 收盘价数组
            fastperiod: 快线周期
            slowperiod: 慢线周期
            signalperiod: 信号线周期

        Returns:
            (MACD线, 信号线, 柱状图)的元组，每个数组长度与输入相同
        """
        n = len(close_prices)
        macd = np.full(n, np.nan, dtype=np.float64)
        signal = np.full(n, np.nan, dtype=np.float64)
        histogram = np.full(n, np.nan, dtype=np.float64)

        # 简化的MACD计算（使用SMA代替EMA）
        if n >= slowperiod:
            fast_ma = MockTalibFunctions.mock_sma(close_prices, fastperiod)
            slow_ma = MockTalibFunctions.mock_sma(close_prices, slowperiod)

            # MACD线 = 快线 - 慢线
            macd = fast_ma - slow_ma

            # 信号线 = MACD的移动平均
            signal = MockTalibFunctions.mock_sma(macd, signalperiod)

            # 柱状图 = MACD - 信号线
            histogram = macd - signal

        return macd, signal, histogram

    @staticmethod
    def mock_rsi(close_prices: np.ndarray, timeperiod: int = 14) -> np.ndarray:
        """模拟RSI指标

        Args:
            close_prices: 收盘价数组
            timeperiod: 时间周期

        Returns:
            RSI值数组，长度与输入相同
        """
        result = np.full_like(close_prices, np.nan, dtype=np.float64)

        if len(close_prices) < timeperiod + 1:
            return result

        # 计算价格变化
        deltas = np.diff(close_prices)
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)

        # 计算RSI
        for i in range(timeperiod, len(close_prices)):
            avg_gain = np.mean(gains[i - timeperiod : i])
            avg_loss = np.mean(losses[i - timeperiod : i])

            if avg_loss == 0:
                result[i] = 100.0
            else:
                rs = avg_gain / avg_loss
                result[i] = 100.0 - (100.0 / (1.0 + rs))

        return result

    @staticmethod
    def mock_bbands(
        close_prices: np.ndarray, timeperiod: int = 20, nbdevup: float = 2.0, nbdevdn: float = 2.0
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """模拟布林带指标

        Args:
            close_prices: 收盘价数组
            timeperiod: 时间周期
            nbdevup: 上轨标准差倍数
            nbdevdn: 下轨标准差倍数

        Returns:
            (上轨, 中轨, 下轨)的元组，每个数组长度与输入相同
        """
        n = len(close_prices)
        upper = np.full(n, np.nan, dtype=np.float64)
        middle = np.full(n, np.nan, dtype=np.float64)
        lower = np.full(n, np.nan, dtype=np.float64)

        # 计算移动平均和标准差
        for i in range(timeperiod - 1, n):
            window = close_prices[i - timeperiod + 1 : i + 1]
            mean_val = np.mean(window)
            std_val = np.std(window, ddof=0)

            middle[i] = mean_val
            upper[i] = mean_val + nbdevup * std_val
            lower[i] = mean_val - nbdevdn * std_val

        return upper, middle, lower


class MockPatchManager:
    """模拟补丁管理器

    统一管理测试中的模拟对象和补丁。
    """

    def __init__(self):
        self.patches = []
        self.mock_data_cache = {}

    def create_talib_patches(self) -> list[patch]:
        """创建talib函数的模拟补丁

        Returns:
            补丁对象列表
        """
        talib_patches = [
            patch("talib.SMA", side_effect=MockTalibFunctions.mock_sma),
            patch("talib.MACD", side_effect=MockTalibFunctions.mock_macd),
            patch("talib.RSI", side_effect=MockTalibFunctions.mock_rsi),
            patch("talib.BBANDS", side_effect=MockTalibFunctions.mock_bbands),
        ]

        self.patches.extend(talib_patches)
        return talib_patches

    def create_data_loader_patch(self, mock_data: pd.DataFrame | None = None) -> patch:
        """创建数据加载器的模拟补丁

        Args:
            mock_data: 模拟数据，如果为None则生成默认数据

        Returns:
            数据加载器补丁对象
        """
        if mock_data is None:
            mock_data = MockDataGenerator.generate_stock_data()
        # 配置模拟数据加载器
        mock_loader = MagicMock()
        mock_loader.load_stock_data.return_value = mock_data

        # 模拟DataLoader类和get_instance方法
        mock_data_loader_class = MagicMock()
        mock_data_loader_class.get_instance.return_value = mock_loader

        data_loader_patch = patch("trad_data.loader.data_loader.DataLoader", mock_data_loader_class)
        self.patches.append(data_loader_patch)

        # 也模拟strategies模块中的DataLoader引用
        strategies_data_loader_patch = patch(
            "strategies.ai_traders.trader_trend.DataLoader", mock_data_loader_class
        )
        self.patches.append(strategies_data_loader_patch)

        return data_loader_patch

    def create_config_patches(self) -> list[patch]:
        """创建配置相关的模拟补丁

        Returns:
            配置补丁对象列表
        """
        _ = get_path_manager()  # path_manager创建但未使用

        config_patches = [
            patch("builtins.open", create=True),
            patch("json.dump"),
            patch("json.load", return_value={}),
            patch(
                "core.governance.version_control.get_git_commit_hash", return_value="test_commit"
            ),
        ]

        self.patches.extend(config_patches)
        return config_patches

    def start_all_patches(self) -> dict[str, Any]:
        """启动所有补丁

        Returns:
            启动的模拟对象字典
        """
        mocks = {}
        for i, patch_obj in enumerate(self.patches):
            mock_obj = patch_obj.start()
            mocks[f"mock_{i}"] = mock_obj

        logger.debug(f"已启动 {len(self.patches)} 个模拟补丁")
        return mocks

    def stop_all_patches(self) -> None:
        """停止所有补丁"""
        for patch_obj in self.patches:
            try:
                patch_obj.stop()
            except Exception as e:
                logger.warning(f"停止补丁时出错: {e}")

        self.patches.clear()
        logger.debug("所有模拟补丁已停止")

    def __enter__(self):
        """上下文管理器入口"""
        return self.start_all_patches()

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.stop_all_patches()


def create_standard_test_environment(
    include_talib: bool = True,
    include_data_loader: bool = True,
    include_config: bool = True,
    mock_data: pd.DataFrame | None = None,
) -> MockPatchManager:
    """创建标准测试环境

    Args:
        include_talib: 是否包含talib模拟
        include_data_loader: 是否包含数据加载器模拟
        include_config: 是否包含配置模拟
        mock_data: 自定义模拟数据

    Returns:
        配置好的模拟补丁管理器
    """
    patch_manager = MockPatchManager()

    if include_talib:
        patch_manager.create_talib_patches()

    if include_data_loader:
        patch_manager.create_data_loader_patch(mock_data)

    if include_config:
        patch_manager.create_config_patches()

    return patch_manager
