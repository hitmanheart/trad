"""统一的技术指标计算模块

整合并增强现有的技术指标计算功能, 提供:
1. 统一的指标计算接口
2. 智能缓存机制
3. 批量计算支持
4. 多标的并行处理
"""

import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import numpy as np
import pandas as pd

from indicators.manager import IndicatorManager

# 延迟导入以避免循环依赖
# from core.unified_data_manager import get_data_manager


class TechnicalIndicators:
    """统一的技术指标计算管理器"""

    def __init__(self, cache_dir: str = "cache/indicators", enable_cache: bool = True):
        """
        初始化技术指标管理器

        Args:
            cache_dir: 缓存目录路径
            enable_cache: 是否启用缓存
        """
        self.cache_dir = cache_dir
        self.enable_cache = enable_cache
        self.indicator_manager = IndicatorManager()
        self._data_manager = None  # 延迟初始化

        # 确保缓存目录存在
        if self.enable_cache:
            os.makedirs(self.cache_dir, exist_ok=True)

    @property
    def data_manager(self):
        """延迟获取数据管理器以避免循环导入"""
        if self._data_manager is None:
            from core.unified_data_manager import get_unified_data_manager

            self._data_manager = get_unified_data_manager()
        return self._data_manager

    def calculate_indicators(
        self,
        data: pd.DataFrame,
        indicators: list[dict[str, Any]],
        symbol: str | None = None,
        use_cache: bool = True,
    ) -> pd.DataFrame:
        """
        为单个标的计算技术指标

        Args:
            data: 股票数据DataFrame, 必须包含OHLCV字段
            indicators: 指标配置列表, 格式: [{"name": "sma", "params": {"period": 20}}]
            symbol: 股票代码（用于缓存键）
            use_cache: 是否使用缓存

        Returns:
            包含指标的DataFrame
        """
        if data.empty:
            return data.copy()

        # 验证必要字段
        required_fields = ["open", "high", "low", "close"]
        missing_fields = [f for f in required_fields if f not in data.columns]
        if missing_fields:
            raise ValueError(f"数据缺少必要字段: {missing_fields}")

        # 生成缓存键
        cache_key = None
        if self.enable_cache and use_cache and symbol:
            cache_key = self._generate_cache_key(data, indicators, symbol)
            cached_result = self._load_from_cache(cache_key)
            if cached_result is not None:
                return cached_result

        # 计算指标
        result = self._calculate_indicators_internal(data, indicators)

        # 保存到缓存
        if cache_key and self.enable_cache:
            self._save_to_cache(cache_key, result)

        return result

    def calculate_batch_indicators(
        self,
        symbols: list[str],
        indicators: list[dict[str, Any]],
        start_date: str | None = None,
        end_date: str | None = None,
        max_workers: int = 4,
        use_cache: bool = True,
    ) -> dict[str, pd.DataFrame]:
        """
        批量计算多个标的的技术指标

        Args:
            symbols: 股票代码列表
            indicators: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期
            max_workers: 最大并行工作线程数
            use_cache: 是否使用缓存

        Returns:
            {symbol: DataFrame} 字典
        """
        results = {}

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # 提交任务
            future_to_symbol = {}
            for symbol in symbols:
                future = executor.submit(
                    self._calculate_single_symbol,
                    symbol,
                    indicators,
                    start_date,
                    end_date,
                    use_cache,
                )
                future_to_symbol[future] = symbol

            # 收集结果
            for future in as_completed(future_to_symbol):
                symbol = future_to_symbol[future]
                try:
                    result = future.result()
                    if result is not None:
                        results[symbol] = result
                except Exception as e:
                    print(f"计算 {symbol} 指标时出错: {e}")

        return results

    def add_basic_indicators(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        添加基础技术指标（兼容BacktestDataManager的预处理逻辑）

        Args:
            data: 股票数据DataFrame

        Returns:
            包含基础指标的DataFrame
        """
        if data.empty or "close" not in data.columns:
            return data.copy()

        result = data.copy()

        # 收益率和波动率
        result["returns"] = result["close"].pct_change()
        result["volatility"] = result["returns"].rolling(window=20).std() * np.sqrt(252)

        # 移动平均线
        for period in [5, 10, 20, 60]:
            result[f"ma{period}"] = result["close"].rolling(window=period).mean()

        # MACD
        result["ema12"] = result["close"].ewm(span=12, adjust=False).mean()
        result["ema26"] = result["close"].ewm(span=26, adjust=False).mean()
        result["dif"] = result["ema12"] - result["ema26"]
        result["dea"] = result["dif"].ewm(span=9, adjust=False).mean()
        result["macd"] = (result["dif"] - result["dea"]) * 2

        return result

    def get_available_indicators(self) -> dict[str, Any]:
        """
        获取可用的技术指标列表

        Returns:
            指标名称到类的映射字典
        """
        return self.indicator_manager.indicators.copy()

    def clear_cache(self, symbol: str | None = None) -> None:
        """
        清除指标缓存

        Args:
            symbol: 指定清除的股票代码, None表示清除所有缓存
        """
        if not self.enable_cache or not os.path.exists(self.cache_dir):
            return

        if symbol:
            # 清除特定股票的缓存
            for filename in os.listdir(self.cache_dir):
                if filename.startswith(f"{symbol}_") and filename.endswith(".pkl"):
                    cache_file = os.path.join(self.cache_dir, filename)
                    try:
                        os.remove(cache_file)
                    except OSError:
                        pass
        else:
            # 清除所有缓存
            for filename in os.listdir(self.cache_dir):
                if filename.endswith(".pkl"):
                    cache_file = os.path.join(self.cache_dir, filename)
                    try:
                        os.remove(cache_file)
                    except OSError:
                        pass

    def _calculate_single_symbol(
        self,
        symbol: str,
        indicators: list[dict[str, Any]],
        start_date: str | None,
        end_date: str | None,
        use_cache: bool,
    ) -> pd.DataFrame | None:
        """
        计算单个标的的指标（内部方法）
        """
        try:
            # 加载数据
            data = self.data_manager.load_stock_data(
                symbol=symbol, start_date=start_date, end_date=end_date
            )

            if data is None or data.empty:
                return None

            # 计算指标
            return self.calculate_indicators(data, indicators, symbol, use_cache)

        except Exception as e:
            print(f"处理 {symbol} 时出错: {e}")
            return None

    def _calculate_indicators_internal(
        self, data: pd.DataFrame, indicators: list[dict[str, Any]]
    ) -> pd.DataFrame:
        """
        内部指标计算方法
        """
        result = data.copy()

        # 使用现有的IndicatorManager计算指标
        if indicators:
            result = self.indicator_manager.calculate(result, indicators)

        return result

    def _generate_cache_key(
        self, data: pd.DataFrame, indicators: list[dict[str, Any]], symbol: str
    ) -> str:
        """
        生成缓存键
        """
        # 数据特征: 起止日期、行数
        data_info = {
            "start_date": str(data.index.min()) if not data.empty else "",
            "end_date": str(data.index.max()) if not data.empty else "",
            "rows": len(data),
            "columns": sorted(data.columns.tolist()),
        }

        # 指标配置
        indicators_info = sorted(indicators, key=lambda x: x.get("name", ""))

        # 组合信息
        cache_info = {"symbol": symbol, "data": data_info, "indicators": indicators_info}

        # 生成哈希（使用安全的哈希函数）
        cache_str = json.dumps(cache_info, sort_keys=True, ensure_ascii=False)
        cache_hash = hashlib.sha256(cache_str.encode()).hexdigest()

        return f"{symbol}_{cache_hash}"

    def _load_from_cache(self, cache_key: str) -> pd.DataFrame | None:
        """
        从缓存加载数据
        """
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.pkl")

        if not os.path.exists(cache_file):
            return None

        try:
            # 注意: 这里使用pickle读取内部缓存文件, 确保文件来可信
            return pd.read_pickle(cache_file)  # noqa: S301 # 读取内部缓存的可信数据文件
        except Exception:
            # 缓存文件损坏, 删除它
            try:
                os.remove(cache_file)
            except OSError:
                pass
            return None

    def _save_to_cache(self, cache_key: str, data: pd.DataFrame) -> None:
        """
        保存数据到缓存
        """
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.pkl")

        try:
            data.to_pickle(cache_file)
        except Exception as e:
            print(f"保存缓存失败: {e}")


# 全局实例
_technical_indicators = None


def get_technical_indicators() -> TechnicalIndicators:
    """
    获取全局技术指标管理器实例

    Returns:
        TechnicalIndicators实例
    """
    global _technical_indicators
    if _technical_indicators is None:
        _technical_indicators = TechnicalIndicators()
    return _technical_indicators
