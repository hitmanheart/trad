"""数据加载器接口实现

基于现有的DataLoader, 提供符合接口规范的数据加载实现.
通过适配器模式包装现有实现, 确保向后兼容性.
"""

import logging
from datetime import datetime
from typing import Any

import pandas as pd

# 延迟导入避免循环依赖
# from core.di import get_service, try_get_service
from infra.int_cache.i_cache_manager import ICacheManager
from infra.int_data.i_data_manager import IDataManager
from trad_data.loader.data_loader import DataLoader


class DataLoaderImpl(IDataManager):
    """数据加载器接口实现

    通过适配器模式包装现有的DataLoader,
    提供符合IDataManager接口的统一访问方式.
    主要用于数据加载和基础数据访问功能.
    """

    def __init__(
        self,
        data_loader: DataLoader | None = None,
        cache_manager: ICacheManager | None = None,
        **kwargs,
    ):
        """初始化数据加载器实现

        Args:
            data_loader: 现有的数据加载器实例
            cache_manager: 缓存管理器实例
            **kwargs: 其他初始化参数
        """
        self._logger = logging.getLogger(self.__class__.__name__)

        # 使用现有实例或创建新实例
        if data_loader is not None:
            self._data_loader = data_loader
        else:
            self._data_loader = DataLoader(**kwargs)

        # 获取缓存管理器(可选)
        if cache_manager is not None:
            self._cache_manager = cache_manager
        else:
            # 延迟导入避免循环依赖
            try:
                from core.di import try_get_service

                self._cache_manager = try_get_service(ICacheManager)
            except ImportError:
                self._cache_manager = None

        self._logger.info("数据加载器实现已初始化")

    def get_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame:
        """获取股票数据"""
        try:
            result = self._data_loader.load_stock_data(
                symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
            )
            # 检查是否返回协程对象
            import asyncio

            if asyncio.iscoroutine(result):
                self._logger.warning(f"底层数据加载器返回协程对象，尝试同步执行: {symbol}")
                try:
                    # 尝试获取当前事件循环
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        # 如果事件循环正在运行，创建新的任务
                        import concurrent.futures

                        with concurrent.futures.ThreadPoolExecutor() as executor:
                            future = executor.submit(asyncio.run, result)
                            return future.result(timeout=30)
                    else:
                        # 如果没有运行的事件循环，直接运行
                        return asyncio.run(result)
                except Exception as async_e:
                    self._logger.error(f"异步执行失败: {async_e}")
                    return pd.DataFrame()
            return result
        except Exception as e:
            self._logger.error(f"获取股票数据失败: {symbol}, 错误: {e}")
            return pd.DataFrame()

    def get_index_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame:
        """获取指数数据"""
        try:
            return self._data_loader.load_index_data(
                symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
            )
        except Exception as e:
            self._logger.error(f"获取指数数据失败: {symbol}, 错误: {e}")
            return pd.DataFrame()

    def get_available_symbols(self, data_type: str = "stock") -> list[str]:
        """获取可用的股票/指数代码列表"""
        try:
            if hasattr(self._data_loader, "get_available_symbols"):
                return self._data_loader.get_available_symbols(data_type)
            else:
                # 返回默认的测试符号列表
                if data_type == "stock":
                    return ["000001.SZ", "000002.SZ", "600000.SH", "600036.SH"]
                elif data_type == "index":
                    return ["000001.SH", "399001.SZ", "399006.SZ"]
                else:
                    return []
        except Exception as e:
            self._logger.error(f"获取可用符号失败: {data_type}, 错误: {e}")
            return []

    def get_cache_info(self) -> dict[str, Any]:
        """获取缓存信息"""
        try:
            if self._cache_manager and hasattr(self._cache_manager, "get_info"):
                return self._cache_manager.get_info()
            else:
                return {"status": "no_cache", "size": 0, "entries": 0}
        except Exception as e:
            self._logger.error(f"获取缓存信息失败: {e}")
            return {"status": "error", "error": str(e)}

    # 为测试兼容性添加的方法
    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame:
        """加载股票数据（测试兼容方法）"""
        return self.get_stock_data(symbol, start_date, end_date, **kwargs)

    def get_data_range(self, symbol: str, data_type: str = "daily") -> tuple[str, str]:
        """获取数据时间范围"""
        try:
            if hasattr(self._data_loader, "get_data_range"):
                return self._data_loader.get_data_range(symbol, data_type)
            else:
                # 返回默认范围
                from datetime import datetime, timedelta

                end_date = datetime.now().strftime("%Y-%m-%d")
                start_date = (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")
                return start_date, end_date
        except Exception as e:
            self._logger.error(f"获取数据范围失败: {symbol}, 错误: {e}")
            from datetime import datetime

            today = datetime.now().strftime("%Y-%m-%d")
            return today, today

    def validate_data(self, data: pd.DataFrame) -> bool:
        """验证数据完整性"""
        try:
            if data.empty:
                return False

            # 检查必要的列
            required_columns = ["open", "high", "low", "close", "volume"]
            if not all(col in data.columns for col in required_columns):
                return False

            # 检查数据逻辑性
            for _, row in data.iterrows():
                if row["high"] < row["low"]:
                    return False
                if row["high"] < row["open"] or row["high"] < row["close"]:
                    return False
                if row["low"] > row["open"] or row["low"] > row["close"]:
                    return False
                if row["volume"] < 0:
                    return False

            return True
        except Exception as e:
            self._logger.error(f"数据验证失败: {e}")
            return False

    # 股票数据相关方法 - 保留同步接口
    def get_stock_data_sync(
        self, symbol: str, start_date: str | None = None, end_date: str | None = None, **kwargs
    ) -> pd.DataFrame | None:
        """获取股票数据 - 同步版本

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            股票数据DataFrame
        """
        try:
            return self._data_loader.get_stock_data(
                symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
            )
        except Exception as e:
            self._logger.error(f"获取股票数据失败 {symbol}: {e}")
            return None

    def get_index_data_sync(
        self, symbol: str, start_date: str | None = None, end_date: str | None = None, **kwargs
    ) -> pd.DataFrame | None:
        """获取指数数据 - 同步版本

        Args:
            symbol: 指数代码
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            指数数据DataFrame
        """
        try:
            return self._data_loader.get_index_data(
                symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
            )
        except Exception as e:
            self._logger.error(f"获取指数数据失败 {symbol}: {e}")
            return None

    def get_financial_data_sync(
        self, symbol: str, data_type: str = "basic", **kwargs
    ) -> pd.DataFrame | None:
        """获取财务数据 - 同步版本

        Args:
            symbol: 股票代码
            data_type: 数据类型
            **kwargs: 其他参数

        Returns:
            财务数据DataFrame
        """
        try:
            # DataLoader可能没有直接的财务数据接口
            # 尝试通过其他方式获取
            if hasattr(self._data_loader, "get_financial_data"):
                return self._data_loader.get_financial_data(
                    symbol=symbol, data_type=data_type, **kwargs
                )
            else:
                self._logger.warning(f"DataLoader不支持财务数据获取: {symbol}")
                return None
        except Exception as e:
            self._logger.error(f"获取财务数据失败 {symbol}: {e}")
            return None

    # 批量数据获取方法
    async def get_batch_stock_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> dict[str, pd.DataFrame]:
        """批量获取股票数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            股票数据字典
        """
        try:
            results = {}
            for symbol in symbols:
                data = await self.get_stock_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
                if data is not None:
                    results[symbol] = data
            return results
        except Exception as e:
            self._logger.error(f"批量获取股票数据失败: {e}")
            return {}

    async def get_batch_index_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> dict[str, pd.DataFrame]:
        """批量获取指数数据

        Args:
            symbols: 指数代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            指数数据字典
        """
        try:
            results = {}
            for symbol in symbols:
                data = await self.get_index_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
                if data is not None:
                    results[symbol] = data
            return results
        except Exception as e:
            self._logger.error(f"批量获取指数数据失败: {e}")
            return {}

    # 数据验证方法
    async def validate_data_quality(
        self, data: pd.DataFrame, data_type: str = "stock", **kwargs
    ) -> dict[str, Any]:
        """验证数据质量

        Args:
            data: 待验证的数据
            data_type: 数据类型
            **kwargs: 其他参数

        Returns:
            验证结果字典
        """
        try:
            validation_result = {"is_valid": True, "errors": [], "warnings": [], "statistics": {}}

            if data is None or data.empty:
                validation_result["is_valid"] = False
                validation_result["errors"].append("数据为空")
                return validation_result

            # 基本统计信息
            validation_result["statistics"] = {
                "row_count": len(data),
                "column_count": len(data.columns),
                "null_count": data.isnull().sum().sum(),
                "date_range": {
                    "start": str(data.index.min()) if hasattr(data.index, "min") else None,
                    "end": str(data.index.max()) if hasattr(data.index, "max") else None,
                },
            }

            # 检查必要列(根据数据类型)
            required_columns = self._get_required_columns(data_type)
            missing_columns = [col for col in required_columns if col not in data.columns]
            if missing_columns:
                validation_result["warnings"].append(f"缺少推荐列: {missing_columns}")

            # 检查数据质量
            if data_type == "stock":
                # 检查价格数据的合理性
                price_columns = [
                    col for col in ["open", "high", "low", "close"] if col in data.columns
                ]
                for col in price_columns:
                    if (data[col] <= 0).any():
                        validation_result["warnings"].append(f"{col}列存在非正值")

                # 检查高低价关系
                if "high" in data.columns and "low" in data.columns:
                    if (data["high"] < data["low"]).any():
                        validation_result["errors"].append("存在最高价低于最低价的异常数据")
                        validation_result["is_valid"] = False

            return validation_result

        except Exception as e:
            self._logger.error(f"数据验证失败: {e}")
            return {
                "is_valid": False,
                "errors": [f"验证过程出错: {str(e)}"],
                "warnings": [],
                "statistics": {},
            }

    def _get_required_columns(self, data_type: str) -> list[str]:
        """获取数据类型的必要列

        Args:
            data_type: 数据类型

        Returns:
            必要列列表
        """
        column_mapping = {
            "stock": ["open", "high", "low", "close", "volume"],
            "index": ["open", "high", "low", "close"],
            "financial": ["revenue", "profit", "assets"],
        }
        return column_mapping.get(data_type, [])

    # 缓存管理方法
    async def clear_cache(self, pattern: str | None = None, **kwargs) -> bool:
        """清除缓存

        Args:
            pattern: 缓存键模式
            **kwargs: 其他参数

        Returns:
            是否成功
        """
        try:
            # 清理DataLoader的缓存
            if hasattr(self._data_loader, "clear_cache"):
                self._data_loader.clear_cache()

            # 如果有缓存管理器, 也清理其缓存
            if self._cache_manager:
                if pattern:
                    await self._cache_manager.clear_pattern(pattern)
                else:
                    await self._cache_manager.clear_all()

            self._logger.info("缓存清理完成")
            return True

        except Exception as e:
            self._logger.error(f"缓存清理失败: {e}")
            return False

    async def get_cache_stats(self, **kwargs) -> dict[str, Any]:
        """获取缓存统计信息

        Args:
            **kwargs: 其他参数

        Returns:
            缓存统计信息
        """
        try:
            stats = {
                "data_loader_cache": {
                    "type": "DataLoader",
                    "has_cache_method": hasattr(self._data_loader, "get_cache_stats"),
                }
            }

            # 如果DataLoader有缓存统计方法, 调用它
            if hasattr(self._data_loader, "get_cache_stats"):
                loader_stats = self._data_loader.get_cache_stats()
                stats["data_loader_cache"].update(loader_stats)

            # 如果有缓存管理器, 获取其统计信息
            if self._cache_manager:
                cache_stats = await self._cache_manager.get_stats()
                stats["cache_manager"] = cache_stats

            return stats

        except Exception as e:
            self._logger.error(f"获取缓存统计失败: {e}")
            return {}

    # 健康检查方法
    async def health_check(self, **kwargs) -> dict[str, Any]:
        """健康检查

        Args:
            **kwargs: 其他参数

        Returns:
            健康检查结果
        """
        try:
            health_status = {
                "status": "healthy",
                "timestamp": datetime.now().isoformat(),
                "components": {},
            }

            # 检查数据加载器
            try:
                # 尝试调用一个简单的方法
                if hasattr(self._data_loader, "health_check"):
                    loader_health = self._data_loader.health_check()
                    health_status["components"]["data_loader"] = loader_health
                else:
                    # 简单检查实例是否存在
                    health_status["components"]["data_loader"] = {
                        "status": "healthy" if self._data_loader else "unhealthy",
                        "message": "数据加载器正常" if self._data_loader else "数据加载器不存在",
                    }
            except Exception as e:
                health_status["components"]["data_loader"] = {
                    "status": "unhealthy",
                    "message": f"数据加载器异常: {str(e)}",
                }
                health_status["status"] = "degraded"

            # 检查缓存管理器(如果存在)
            if self._cache_manager:
                try:
                    cache_health = await self._cache_manager.health_check()
                    health_status["components"]["cache_manager"] = cache_health
                    if cache_health.get("status") != "healthy":
                        health_status["status"] = "degraded"
                except Exception as e:
                    health_status["components"]["cache_manager"] = {
                        "status": "unhealthy",
                        "message": f"缓存管理器异常: {str(e)}",
                    }
                    health_status["status"] = "degraded"

            return health_status

        except Exception as e:
            self._logger.error(f"健康检查失败: {e}")
            return {"status": "unhealthy", "timestamp": datetime.now().isoformat(), "error": str(e)}

    # 获取底层实现的方法(用于向后兼容)
    def get_data_loader(self) -> DataLoader:
        """获取底层的数据加载器实例

        Returns:
            DataLoader实例
        """
        return self._data_loader

    def __repr__(self) -> str:
        """字符串表示"""
        return f"DataLoaderImpl(loader={self._data_loader})"
