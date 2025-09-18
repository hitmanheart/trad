"""带缓存的技术指标计算器实现

在基础技术指标计算器的基础上，增加智能缓存机制，提高重复计算的性能。
支持多级缓存策略、缓存失效管理、缓存统计等功能。
"""

import hashlib
import json
import os
import pickle
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from core.interfaces.i_cache_manager import ICacheManager
from core.interfaces.i_data_manager import IDataManager
from core.interfaces.i_indicator_calculator import IIndicatorCalculator

from .technical_indicator_calculator import TechnicalIndicatorCalculator


class CachedIndicatorCalculator(IIndicatorCalculator):
    """带缓存的技术指标计算器

    通过装饰器模式包装基础计算器，增加智能缓存功能：
    - 基于数据内容和参数的智能缓存键生成
    - 支持TTL（生存时间）的缓存失效机制
    - 缓存命中率统计和性能监控
    - 支持外部缓存管理器注入
    """

    def __init__(
        self,
        base_calculator: IIndicatorCalculator | None = None,
        cache_manager: ICacheManager | None = None,
        cache_ttl: int = 3600,  # 缓存1小时
        enable_cache: bool = True,
    ):
        """初始化带缓存的技术指标计算器

        Args:
            base_calculator: 基础计算器实例
            cache_manager: 缓存管理器实例
            cache_ttl: 缓存生存时间（秒）
            enable_cache: 是否启用缓存
        """
        self._base_calculator = base_calculator or TechnicalIndicatorCalculator()
        self._cache_manager = cache_manager
        self.cache_ttl = cache_ttl
        self.enable_cache = enable_cache

        # 缓存统计
        self._cache_stats = {"hits": 0, "misses": 0, "errors": 0, "total_requests": 0}

        # 如果没有外部缓存管理器，使用简单的文件缓存
        if self.enable_cache and not self._cache_manager:
            self._init_file_cache()

    def _init_file_cache(self) -> None:
        """初始化文件缓存"""
        self.cache_dir = "cache/indicators"
        os.makedirs(self.cache_dir, exist_ok=True)

    @property
    def data_manager(self) -> IDataManager | None:
        """获取数据管理器实例"""
        return getattr(self._base_calculator, "data_manager", None)

    def set_data_manager(self, data_manager: IDataManager) -> None:
        """设置数据管理器实例"""
        if hasattr(self._base_calculator, "set_data_manager"):
            self._base_calculator.set_data_manager(data_manager)

    def calculate_single_indicator(
        self, data: pd.DataFrame, config: dict[str, Any]
    ) -> pd.DataFrame:
        """计算单个技术指标（带缓存）

        Args:
            data: 股票数据DataFrame
            config: 指标配置

        Returns:
            指标计算结果
        """
        self._cache_stats["total_requests"] += 1

        if not self.enable_cache:
            return self._base_calculator.calculate_single_indicator(data, config)

        # 生成缓存键
        cache_key = self._generate_cache_key(data, config)

        # 尝试从缓存获取
        cached_result = self._get_from_cache(cache_key)
        if cached_result is not None:
            self._cache_stats["hits"] += 1
            return cached_result

        # 缓存未命中，执行计算
        self._cache_stats["misses"] += 1
        try:
            result = self._base_calculator.calculate_single_indicator(data, config)

            # 保存到缓存
            self._save_to_cache(cache_key, result)

            return result

        except Exception:
            self._cache_stats["errors"] += 1
            raise

    def calculate_multiple_indicators(
        self, data: pd.DataFrame, configs: list[dict[str, Any]]
    ) -> dict[str, pd.DataFrame]:
        """计算多个技术指标（带缓存）

        Args:
            data: 股票数据DataFrame
            configs: 指标配置列表

        Returns:
            指标名称到计算结果的映射
        """
        results = {}

        for config in configs:
            try:
                result = self.calculate_single_indicator(data, config)
                results[config["name"]] = result
            except Exception:
                # 记录错误但继续处理其他指标
                results[config["name"]] = pd.DataFrame()

        return results

    def calculate_batch_indicators(
        self,
        symbols: list[str],
        configs: list[dict[str, Any]],
        start_date: str | None = None,
        end_date: str | None = None,
        max_workers: int = 4,
    ) -> dict[str, dict[str, pd.DataFrame]]:
        """批量计算多个标的的技术指标（带缓存）

        Args:
            symbols: 股票代码列表
            configs: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期
            max_workers: 最大并行工作线程数

        Returns:
            {symbol: {indicator_name: IndicatorResult}} 嵌套字典
        """
        return self._base_calculator.calculate_batch_indicators(
            symbols, configs, start_date, end_date, max_workers
        )

    def get_available_indicators(self) -> list[str]:
        """获取可用的技术指标列表

        Returns:
            可用指标名称列表
        """
        return self._base_calculator.get_available_indicators()

    def validate_indicator_config(self, config: dict[str, Any]) -> bool:
        """验证指标配置是否有效

        Args:
            config: 指标配置

        Returns:
            配置是否有效
        """
        return self._base_calculator.validate_indicator_config(config)

    def clear_cache(self, symbol: str | None = None) -> None:
        """清除指标缓存

        Args:
            symbol: 指定清除的股票代码，None表示清除所有缓存
        """
        if self._cache_manager:
            if symbol:
                # 清除特定股票的缓存
                pattern = f"indicator:{symbol}:*"
                self._cache_manager.delete_by_pattern(pattern)
            else:
                # 清除所有指标缓存
                pattern = "indicator:*"
                self._cache_manager.delete_by_pattern(pattern)
        else:
            # 使用文件缓存的清理逻辑
            self._clear_file_cache(symbol)

        # 重置统计信息
        self._cache_stats = {"hits": 0, "misses": 0, "errors": 0, "total_requests": 0}

    def calculate_indicator(
        self, data: pd.DataFrame, indicator_name: str, **params
    ) -> pd.DataFrame:
        """计算单一技术指标

        Args:
            data: 输入数据DataFrame
            indicator_name: 指标名称
            **params: 指标参数

        Returns:
            包含指标列的DataFrame
        """
        config = {"name": indicator_name, "parameters": params}
        return self.calculate_single_indicator(data, config)

    def calculate_indicators(
        self, data: pd.DataFrame, indicators: dict[str, dict[str, Any]]
    ) -> pd.DataFrame:
        """批量计算多个技术指标

        Args:
            data: 输入数据DataFrame
            indicators: 指标配置字典 {指标名: {参数字典}}

        Returns:
            包含所有指标列的DataFrame
        """
        result_data = data.copy()

        for indicator_name, params in indicators.items():
            try:
                indicator_result = self.calculate_indicator(data, indicator_name, **params)
                # 合并指标结果到主DataFrame
                for col in indicator_result.columns:
                    if col not in data.columns:  # 避免覆盖原始数据列
                        result_data[col] = indicator_result[col]
            except Exception as e:
                print(f"计算指标 {indicator_name} 失败: {e}")

        return result_data

    def get_indicator_info(self, indicator_name: str) -> dict[str, Any]:
        """获取指标详细信息

        Args:
            indicator_name: 指标名称

        Returns:
            指标信息字典
        """
        return self._base_calculator.get_indicator_info(indicator_name)

    def register_indicator(
        self,
        name: str,
        calculator_func: callable,
        description: str = "",
        default_params: dict[str, Any] | None = None,
    ) -> bool:
        """注册自定义技术指标

        Args:
            name: 指标名称
            calculator_func: 计算函数
            description: 指标描述
            default_params: 默认参数

        Returns:
            注册是否成功
        """
        return self._base_calculator.register_indicator(
            name, calculator_func, description, default_params
        )

    def validate_indicator_params(self, indicator_name: str, params: dict[str, Any]) -> bool:
        """验证指标参数有效性

        Args:
            indicator_name: 指标名称
            params: 参数字典

        Returns:
            参数是否有效
        """
        return self._base_calculator.validate_indicator_params(indicator_name, params)

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息

        Returns:
            缓存统计信息字典
        """
        stats = self._cache_stats.copy()

        # 计算命中率
        total = stats["total_requests"]
        if total > 0:
            stats["hit_rate"] = stats["hits"] / total
            stats["miss_rate"] = stats["misses"] / total
            stats["error_rate"] = stats["errors"] / total
        else:
            stats["hit_rate"] = 0.0
            stats["miss_rate"] = 0.0
            stats["error_rate"] = 0.0

        # 添加缓存管理器统计信息
        if self._cache_manager:
            cache_stats = self._cache_manager.get_stats()
            stats.update(cache_stats)

        return stats

    def _generate_cache_key(self, data: pd.DataFrame, config: dict[str, Any]) -> str:
        """生成缓存键

        Args:
            data: 股票数据DataFrame
            config: 指标配置

        Returns:
            缓存键字符串
        """
        # 使用数据的哈希值和配置参数生成缓存键
        data_hash = hashlib.sha256(pd.util.hash_pandas_object(data, index=True).values).hexdigest()[
            :16
        ]

        config_str = json.dumps(
            {"name": config["name"], "parameters": config.get("parameters", {})}, sort_keys=True
        )

        config_hash = hashlib.sha256(config_str.encode()).hexdigest()[:16]

        return f"indicator:{config['name']}:{data_hash}:{config_hash}"

    def _get_from_cache(self, cache_key: str) -> pd.DataFrame | None:
        """从缓存获取结果

        Args:
            cache_key: 缓存键

        Returns:
            缓存的结果，不存在或过期时返回None
        """
        try:
            if self._cache_manager:
                cached_data = self._cache_manager.get(cache_key)
                if cached_data:
                    return pickle.loads(cached_data)
            else:
                return self._get_from_file_cache(cache_key)
        except Exception as e:
            print(f"从缓存获取数据失败: {e}")

        return None

    def _save_to_cache(self, cache_key: str, result: pd.DataFrame) -> None:
        """保存结果到缓存

        Args:
            cache_key: 缓存键
            result: 计算结果
        """
        try:
            if self._cache_manager:
                serialized_data = pickle.dumps(result)
                self._cache_manager.set(cache_key, serialized_data, ttl=self.cache_ttl)
            else:
                self._save_to_file_cache(cache_key, result)
        except Exception as e:
            print(f"保存到缓存失败: {e}")

    def _get_from_file_cache(self, cache_key: str) -> pd.DataFrame | None:
        """从文件缓存获取结果"""
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.pkl")

        if not os.path.exists(cache_file):
            return None

        # 检查文件是否过期
        file_time = datetime.fromtimestamp(os.path.getmtime(cache_file))
        if datetime.now() - file_time > timedelta(seconds=self.cache_ttl):
            try:
                os.remove(cache_file)
            except OSError:
                pass
            return None

        try:
            with open(cache_file, "rb") as f:
                return pickle.load(f)
        except Exception:
            # 缓存文件损坏，删除它
            try:
                os.remove(cache_file)
            except OSError:
                pass
            return None

    def _save_to_file_cache(self, cache_key: str, result: pd.DataFrame) -> None:
        """保存结果到文件缓存"""
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.pkl")

        try:
            with open(cache_file, "wb") as f:
                pickle.dump(result, f)
        except Exception as e:
            print(f"保存文件缓存失败: {e}")

    def _clear_file_cache(self, symbol: str | None = None) -> None:
        """清除文件缓存"""
        if not os.path.exists(self.cache_dir):
            return

        for filename in os.listdir(self.cache_dir):
            if filename.endswith(".pkl"):
                if symbol is None or filename.startswith(f"indicator:{symbol}:"):
                    cache_file = os.path.join(self.cache_dir, filename)
                    try:
                        os.remove(cache_file)
                    except OSError:
                        pass

    def health_check(self) -> dict[str, Any]:
        """健康检查

        Returns:
            健康检查结果字典
        """
        health_status = {
            "status": "healthy",
            "cache_enabled": self.enable_cache,
            "cache_manager_available": self._cache_manager is not None,
            "base_calculator_available": self._base_calculator is not None,
            "cache_stats": self.get_cache_stats(),
            "available_indicators": len(self.get_available_indicators()),
            "timestamp": datetime.now().isoformat(),
        }

        # 检查基础计算器健康状态
        if hasattr(self._base_calculator, "health_check"):
            base_health = self._base_calculator.health_check()
            health_status["base_calculator_health"] = base_health
            if base_health.get("status") != "healthy":
                health_status["status"] = "degraded"

        # 检查缓存管理器健康状态
        if self._cache_manager and hasattr(self._cache_manager, "health_check"):
            cache_health = self._cache_manager.health_check()
            health_status["cache_manager_health"] = cache_health
            if cache_health.get("status") != "healthy":
                health_status["status"] = "degraded"

        return health_status

    def warm_cache(
        self,
        symbols: list[str],
        configs: list[dict[str, Any]],
        start_date: str | None = None,
        end_date: str | None = None,
        batch_size: int = 10,  # 新增批量处理大小
    ) -> None:
        """预热缓存（优化版本）

        Args:
            symbols: 股票代码列表
            configs: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期
            batch_size: 批量处理大小，避免内存过载
        """
        if not self.data_manager:
            self.logger.warning("预热缓存需要设置数据管理器")
            return

        self.logger.info(
            f"开始预热缓存: {len(symbols)} 个标的, {len(configs)} 个指标, 批量大小: {batch_size}"
        )

        # 分批处理，避免内存过载
        for i in range(0, len(symbols), batch_size):
            batch_symbols = symbols[i : i + batch_size]
            self.logger.debug(f"处理批次 {i // batch_size + 1}: {len(batch_symbols)} 个标的")

            for symbol in batch_symbols:
                try:
                    data = self.data_manager.get_stock_data(
                        symbol=symbol, start_date=start_date, end_date=end_date
                    )

                    if data is not None and not data.empty:
                        for config in configs:
                            self.calculate_single_indicator(data, config)

                except Exception as e:
                    self.logger.error(f"预热 {symbol} 缓存失败: {e}")

        self.logger.info("缓存预热完成")
