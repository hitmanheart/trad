import json
import os

from datetime import datetime

import numpy as np
import pandas as pd

from core.governance.version_control import get_git_commit_hash
from core.logging.log_config import get_logger
from core.settings import settings
from trad_data.loader.data_loader import DataLoader


class BacktestDataManager:
    """
    回测数据管理器，负责回测数据的加载、缓存和预处理
    """

    def __init__(self, data_loader: DataLoader, data_cache_dir=None):
        self.logger = get_logger("backtest_data_manager")
        self.data_loader = data_loader
        self.data_cache_dir = data_cache_dir or settings.backtest.get(
            "data_cache_dir", os.path.join(os.path.dirname(__file__), "cache")
        )
        os.makedirs(self.data_cache_dir, exist_ok=True)
        self.cache_metadata = self._load_cache_metadata()

    def _load_cache_metadata(self):
        """加载缓存元数据"""
        metadata_path = os.path.join(self.data_cache_dir, "cache_metadata.json")
        if os.path.exists(metadata_path):
            try:
                with open(metadata_path) as f:
                    return json.load(f)
            except Exception as e:
                self.logger.error(f"加载缓存元数据失败: {e}")
        return {}

    def _save_cache_metadata(self):
        """保存缓存元数据"""
        metadata_path = os.path.join(self.data_cache_dir, "cache_metadata.json")
        try:
            with open(metadata_path, "w") as f:
                json.dump(self.cache_metadata, f, ensure_ascii=False, indent=4)
        except Exception as e:
            self.logger.error(f"保存缓存元数据失败: {e}")

    def get_data(self, symbol, start_date, end_date, use_cache=True, force_refresh=False, data_config=None):
        """
        获取回测数据

        Args:
            symbol: 标的符号
            start_date: 开始日期
            end_date: 结束日期
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新缓存
            data_config: 数据源配置

        Returns:
            处理后的DataFrame
        """
        cache_key = f"{symbol}_{start_date}_{end_date}"
        cache_path = os.path.join(self.data_cache_dir, f"{cache_key}.csv")

        if use_cache and not force_refresh and os.path.exists(cache_path):
            self.logger.info(f"从缓存加载数据: {symbol}")
            try:
                cached_data = self.cache_metadata.get(cache_key, {})
                cached_hash = cached_data.get("git_commit_hash")
                current_hash = get_git_commit_hash()
                if cached_hash != current_hash:
                    self.logger.warning(
                        f"数据版本不一致: 缓存版本 ({cached_hash[:7]}) 与当前代码版本 ({current_hash[:7]}) 不同。"
                    )

                return pd.read_csv(cache_path, index_col="date", parse_dates=["date"])
            except Exception as e:
                self.logger.error(f"加载缓存数据失败: {e}")

        # 加载新数据
        self.logger.info(f"加载新数据: {symbol}")
        data = self.data_loader.load_data(symbol, start_date, end_date, data_config)

        if data is None or data.empty:
            return None

        # 数据预处理
        data = self._preprocess_data(data)

        if use_cache:
            try:
                data.to_csv(cache_path)
                self.cache_metadata[cache_key] = {
                    "symbol": symbol,
                    "start_date": start_date,
                    "end_date": end_date,
                    "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "git_commit_hash": get_git_commit_hash(),
                }
                self._save_cache_metadata()
                self.logger.info(f"数据已缓存: {symbol}")
            except Exception as e:
                self.logger.error(f"缓存数据失败: {e}")

        return data

    def _preprocess_data(self, data):
        """
        数据预处理

        Args:
            data: 原始数据

        Returns:
            预处理后的数据
        """
        # 确保索引是日期类型
        if not pd.api.types.is_datetime64_any_dtype(data.index):
            # 检查是否有date列
            if "date" in data.columns:
                data["date"] = pd.to_datetime(data["date"])
                data.set_index("date", inplace=True)
            else:
                self.logger.warning("数据没有date列且索引不是日期类型，无法处理")
                return data

        # 排序数据
        data.sort_index(inplace=True)

        # 填充缺失值
        data.ffill(inplace=True)
        data.bfill(inplace=True)

        # 计算常用技术指标
        data["returns"] = data["close"].pct_change()
        data["volatility"] = data["returns"].rolling(window=20).std() * np.sqrt(252)
        data["ma5"] = data["close"].rolling(window=5).mean()
        data["ma10"] = data["close"].rolling(window=10).mean()
        data["ma20"] = data["close"].rolling(window=20).mean()
        data["ma60"] = data["close"].rolling(window=60).mean()

        # 计算MACD
        data["ema12"] = data["close"].ewm(span=12, adjust=False).mean()
        data["ema26"] = data["close"].ewm(span=26, adjust=False).mean()
        data["dif"] = data["ema12"] - data["ema26"]
        data["dea"] = data["dif"].ewm(span=9, adjust=False).mean()
        data["macd"] = (data["dif"] - data["dea"]) * 2

        # 计算RSI
        # (此处省略RSI计算的实现)

        return data

    def get_stock_pool_data(self, stock_pool, start_date, end_date, use_cache=True, force_refresh=False):
        """
        获取股票池数据

        Args:
            stock_pool: 股票池列表
            start_date: 开始日期
            end_date: 结束日期
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新缓存

        Returns:
            股票数据字典 {symbol: DataFrame}
        """
        result = {}
        for symbol in stock_pool:
            try:
                result[symbol] = self.get_data(symbol, start_date, end_date, use_cache, force_refresh)
            except Exception as e:
                self.logger.error(f"获取股票{symbol}数据失败: {e}")
        return result

    def clear_cache(self, symbol=None):
        """
        清除缓存

        Args:
            symbol: 股票代码，为None时清除所有缓存
        """
        if symbol:
            # 清除特定股票的缓存
            keys_to_remove = [key for key, meta in self.cache_metadata.items() if meta.get("symbol") == symbol]
            if not keys_to_remove:
                self.logger.info(f"没有找到股票 {symbol} 的缓存")
                return

            for key in keys_to_remove:
                cache_path = os.path.join(self.data_cache_dir, f"{key}.csv")
                if os.path.exists(cache_path):
                    try:
                        os.remove(cache_path)
                    except Exception as e:
                        self.logger.error(f"删除缓存文件 {cache_path} 失败: {e}")
                if key in self.cache_metadata:
                    del self.cache_metadata[key]
            self._save_cache_metadata()
            self.logger.info(f"已清除股票 {symbol} 的所有相关缓存")
        else:
            # 清除所有缓存
            for key in list(self.cache_metadata.keys()):
                cache_path = os.path.join(self.data_cache_dir, f"{key}.csv")
                if os.path.exists(cache_path):
                    try:
                        os.remove(cache_path)
                    except Exception as e:
                        self.logger.error(f"删除缓存文件 {cache_path} 失败: {e}")
            self.cache_metadata = {}
            self._save_cache_metadata()
            self.logger.info("已清除所有缓存")


if __name__ == "__main__":
    from trad_data.loader.data_loader import DataLoader

    # 使用示例
    # 初始化数据加载器
    data_loader = DataLoader()
    # 初始化数据管理器
    data_manager = BacktestDataManager(data_loader=data_loader)

    # 获取单只股票数据
    try:
        df_sh600519 = data_manager.get_data("SH.600519", "2023-01-01", "2023-12-31")
        print("贵州茅台日线数据:")
        if df_sh600519 is not None:
            print(df_sh600519.head())
        else:
            print("获取数据失败，返回值为 None。")
    except Exception as e:
        print(f"获取数据失败: {e}")

    # 获取股票池数据
    stock_pool = ["SH.600519", "SZ.000001"]
    stock_data = data_manager.get_stock_pool_data(stock_pool, "2023-01-01", "2023-01-31")
    print("\n股票池数据:")
    for symbol, df in stock_data.items():
        print(f"\n{symbol} 数据:")
        if df is not None:
            print(df.head())
        else:
            print("数据为空。")

    # 清理缓存
    # data_manager.clear_cache('SH.600519')
    # data_manager.clear_cache()
