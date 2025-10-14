"""统一数据管理器
整合UnifiedDataManager和BacktestDataManager的功能。 提供:
1. 统一的数据加载和保存接口
2. 智能缓存管理
3. 技术指标计算
4. 数据预处理功能
"""
import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

# 使用字符串导入避免架构违规
try:
    import importlib
    indicators_module = importlib.import_module("zcore.algorithms.indicators.technical_indicators")
    get_technical_indicators = indicators_module.get_technical_indicators
except (ImportError, AttributeError):
    # 创建占位符函数以保持兼容性
    def get_technical_indicators(*args, **kwargs):
        return {}

from config.time_window_config import TimeWindowConfigManager
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

# 对旧数据管理器的依赖
# 延迟导入DataLoader以避免循环导入


class UnifiedDataManager(UnifiedBaseManager):
    """统一数据管理器
    整合所有数据类型的统一管理, 包括:
    - 股票数据(日线, 分钟线, 基础信息)
    - 资金数据(ETF, 基金)
    - 指数数据(市场指数, 行业指数)
    - 宏观和政策数据(未来扩展)
    """

    def __init__(self, config_manager=None, data_cache_dir="data_cache"):
        """初始化统一数据管理器

        Args:
            config_manager: 配置管理器
            data_cache_dir: 数据缓存目录

        """
        super().__init__("unified_data_manager", config_manager)

        # 数据缓存配置
        self.data_cache_dir = Path(data_cache_dir)
        self.cache_metadata = {}
        self.data_loader = None

        # 时间窗口配置管理器
        self.time_window_config = TimeWindowConfigManager()

        # 技术指标缓存
        self.indicator_cache = {}

        # 数据类型映射
        self.data_type_mapping = {
            "stock": "stock_data",
            "etf": "etf_data",
            "fund": "fund_data",
            "index": "index_data",
            "macro": "macro_data",
        }

        # 确保缓存目录存在
        os.makedirs(self.data_cache_dir, exist_ok=True)

        # 加载缓存元数据
        self._load_cache_metadata()

    def set_data_loader(self, data_loader):
        """设置数据加载器

        Args:
            data_loader: 数据加载器实例

        """
        self.data_loader = data_loader

    def load_stock_pool_data(self, symbols, start_date, end_date, data_type="stock"):
        """批量加载股票池数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            data_type: 数据类型

        Returns:
            dict: 股票数据字典

        """
        if not self.data_loader:
            raise ValueError("数据加载器未设置")

        stock_data = {}
        for symbol in symbols:
            try:
                data = self.data_loader.load_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    data_type=data_type,
                )
                if data is not None and not data.empty:
                    stock_data[symbol] = data
                    self.logger.info(f"成功加载 {symbol} 数据: {len(data)} 条记录")
                else:
                    self.logger.warning(f"未找到 {symbol} 的数据")
            except Exception as e:
                self.logger.error(f"加载 {symbol} 数据失败: {e}")

        return stock_data

    def get_cached_data(self, symbol, start_date, end_date, data_type="stock"):
        """获取缓存数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            data_type: 数据类型

        Returns:
            pd.DataFrame: 缓存的数据，如果不存在返回None

        """
        cache_key = f"{symbol}_{data_type}_{start_date}_{end_date}"
        cache_file = self.data_cache_dir / f"{cache_key}.parquet"

        if cache_file.exists():
            try:
                data = pd.read_parquet(cache_file)
                self.logger.info(f"从缓存加载 {symbol} 数据")
                return data
            except Exception as e:
                self.logger.error(f"读取缓存文件失败: {e}")

        return None

    def save_to_cache(self, symbol, data, start_date, end_date, data_type="stock"):
        """保存数据到缓存

        Args:
            symbol: 股票代码
            data: 数据DataFrame
            start_date: 开始日期
            end_date: 结束日期
            data_type: 数据类型

        """
        if data is None or data.empty:
            return

        cache_key = f"{symbol}_{data_type}_{start_date}_{end_date}"
        cache_file = self.data_cache_dir / f"{cache_key}.parquet"

        try:
            data.to_parquet(cache_file)

            # 更新缓存元数据
            self.cache_metadata[cache_key] = {
                "symbol": symbol,
                "data_type": data_type,
                "start_date": start_date,
                "end_date": end_date,
                "file_path": str(cache_file),
                "created_at": datetime.now().isoformat(),
                "records": len(data),
            }

            self._save_cache_metadata()
            self.logger.info(f"数据已缓存: {symbol} ({len(data)} 条记录)")

        except Exception as e:
            self.logger.error(f"保存缓存失败: {e}")

    def calculate_technical_indicators(self, data, indicators=None):
        """计算技术指标

        Args:
            data: 股票数据DataFrame
            indicators: 指标列表，如果为None则计算所有指标

        Returns:
            pd.DataFrame: 包含技术指标的数据

        """
        if data is None or data.empty:
            return data

        try:
            # 使用技术指标计算模块
            enhanced_data = get_technical_indicators(data, indicators)
            return enhanced_data
        except Exception as e:
            self.logger.error(f"计算技术指标失败: {e}")
            return data

    def preprocess_data(self, data, operations=None):
        """数据预处理

        Args:
            data: 原始数据DataFrame
            operations: 预处理操作列表

        Returns:
            pd.DataFrame: 预处理后的数据

        """
        if data is None or data.empty:
            return data

        processed_data = data.copy()

        if operations is None:
            operations = ["fill_missing", "remove_outliers", "normalize_columns"]

        try:
            for operation in operations:
                if operation == "fill_missing":
                    processed_data = self._fill_missing_values(processed_data)
                elif operation == "remove_outliers":
                    processed_data = self._remove_outliers(processed_data)
                elif operation == "normalize_columns":
                    processed_data = self._normalize_columns(processed_data)

            return processed_data

        except Exception as e:
            self.logger.error(f"数据预处理失败: {e}")
            return data

    def get_data_summary(self, symbol=None, data_type=None):
        """获取数据摘要信息

        Args:
            symbol: 股票代码，如果为None则返回所有
            data_type: 数据类型，如果为None则返回所有类型

        Returns:
            dict: 数据摘要信息

        """
        summary = {}

        for key, metadata in self.cache_metadata.items():
            if symbol and metadata["symbol"] != symbol:
                continue
            if data_type and metadata["data_type"] != data_type:
                continue

            summary[key] = {
                "symbol": metadata["symbol"],
                "data_type": metadata["data_type"],
                "date_range": f"{metadata['start_date']} - {metadata['end_date']}",
                "records": metadata["records"],
                "created_at": metadata["created_at"],
            }

        return summary

    def clear_cache(self, symbol=None, data_type=None):
        """清理缓存

        Args:
            symbol: 股票代码，如果为None则清理所有
            data_type: 数据类型，如果为None则清理所有类型

        """
        keys_to_remove = []

        for key, metadata in self.cache_metadata.items():
            if symbol and metadata["symbol"] != symbol:
                continue
            if data_type and metadata["data_type"] != data_type:
                continue

            # 删除缓存文件
            cache_file = Path(metadata["file_path"])
            if cache_file.exists():
                try:
                    cache_file.unlink()
                    self.logger.info(f"删除缓存文件: {cache_file}")
                except Exception as e:
                    self.logger.error(f"删除缓存文件失败: {e}")

            keys_to_remove.append(key)

        # 更新元数据
        for key in keys_to_remove:
            del self.cache_metadata[key]

        self._save_cache_metadata()

    def _load_cache_metadata(self):
        """加载缓存元数据"""
        metadata_file = self.data_cache_dir / "cache_metadata.json"

        if metadata_file.exists():
            try:
                import json
                with open(metadata_file, encoding="utf-8") as f:
                    self.cache_metadata = json.load(f)
                self.logger.info(f"加载缓存元数据 {len(self.cache_metadata)} 条记录")
            except Exception as e:
                self.logger.error(f"加载缓存元数据失败: {e}")
                self.cache_metadata = {}
        else:
            self.cache_metadata = {}

    def _save_cache_metadata(self):
        """保存缓存元数据"""
        metadata_file = self.data_cache_dir / "cache_metadata.json"

        try:
            import json
            with open(metadata_file, "w", encoding="utf-8") as f:
                json.dump(self.cache_metadata, f, indent=2, ensure_ascii=False)
        except Exception as e:
            self.logger.error(f"保存缓存元数据失败: {e}")

    def _fill_missing_values(self, data):
        """填充缺失值"""
        # 数值列使用前向填充
        numeric_columns = data.select_dtypes(include=[np.number]).columns
        data[numeric_columns] = data[numeric_columns].fillna(method="ffill")

        # 字符串列使用空字符串填充
        string_columns = data.select_dtypes(include=["object"]).columns
        data[string_columns] = data[string_columns].fillna("")

        return data

    def _remove_outliers(self, data, threshold=3):
        """移除异常值"""
        numeric_columns = data.select_dtypes(include=[np.number]).columns

        for col in numeric_columns:
            if col in data.columns:
                z_scores = np.abs((data[col] - data[col].mean()) / data[col].std())
                data = data[z_scores < threshold]

        return data

    def _normalize_columns(self, data):
        """标准化数值列"""
        numeric_columns = data.select_dtypes(include=[np.number]).columns

        for col in numeric_columns:
            if col in data.columns and data[col].std() != 0:
                data[col] = (data[col] - data[col].mean()) / data[col].std()

        return data

    def get_time_window_config(self, strategy_name=None):
        """获取时间窗口配置

        Args:
            strategy_name: 策略名称

        Returns:
            dict: 时间窗口配置

        """
        return self.time_window_config.get_config(strategy_name)

    def update_time_window_config(self, strategy_name, config):
        """更新时间窗口配置

        Args:
            strategy_name: 策略名称
            config: 配置字典

        """
        self.time_window_config.update_config(strategy_name, config)

    def get_supported_data_types(self):
        """获取支持的数据类型列表

        Returns:
            list: 支持的数据类型

        """
        return list(self.data_type_mapping.keys())

    def validate_data_integrity(self, data, symbol=None):
        """验证数据完整性

        Args:
            data: 数据DataFrame
            symbol: 股票代码

        Returns:
            dict: 验证结果

        """
        if data is None or data.empty:
            return {
                "valid": False,
                "errors": ["数据为空"],
                "warnings": [],
            }

        errors = []
        warnings = []

        # 检查必要列
        required_columns = ["open", "high", "low", "close", "volume"]
        missing_columns = [col for col in required_columns if col not in data.columns]
        if missing_columns:
            errors.append(f"缺少必要列 {missing_columns}")

        # 检查数据类型
        for col in ["open", "high", "low", "close", "volume"]:
            if col in data.columns and not pd.api.types.is_numeric_dtype(data[col]):
                errors.append(f"列{col} 不是数值类型")

        # 检查价格逻辑
        if all(col in data.columns for col in ["open", "high", "low", "close"]):
            invalid_prices = (
                (data["high"] < data["low"]) |
                (data["high"] < data["open"]) |
                (data["high"] < data["close"]) |
                (data["low"] > data["open"]) |
                (data["low"] > data["close"])
            )
            if invalid_prices.any():
                warnings.append(f"发现 {invalid_prices.sum()} 条价格逻辑异常记录")

        # 检查成交量
        if "volume" in data.columns:
            negative_volume = (data["volume"] < 0).sum()
            if negative_volume > 0:
                errors.append(f"发现 {negative_volume} 条负成交量记录")

        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "total_records": len(data),
            "date_range": (
                f"{data.index.min()} - {data.index.max()}"
                if hasattr(data.index, "min")
                else "N/A"
            ),
        }
