"""增强数据管理器实现
通过适配器模式包装现有的UnifiedDataManager,
提供符合IDataManager接口的统一访问方式.
确保向后兼容性和架构一致性.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Protocol, cast, runtime_checkable

import pandas as pd

from share.interfaces.i_cache_manager import ICacheManager
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.interfaces.i_data_manager import IDataManager
from zinfra.persistence.unified_data_manager import UnifiedDataManager

JsonDict = dict[str, object]


class _ConfigManagerLike(Protocol):
    def get_config(self, key: str, default: object | None = None) -> JsonDict | None:
        """Return config mapping for the requested key."""


class _ValidationResultLike(Protocol):
    is_valid: bool


@runtime_checkable
class _ValidationServiceLike(Protocol):
    def validate_dataframe(self, data: pd.DataFrame, data_type: str) -> _ValidationResultLike: ...


class _AvailableSymbolsManagerLike(Protocol):
    def get_available_symbols(self, data_type: str = "stock") -> list[str]: ...


class _DataInfoManagerLike(Protocol):
    def get_data_info(self, symbol: str) -> Mapping[str, object]: ...


class _StockDataManagerLike(Protocol):
    def load_stock_data(self, **kwargs: object) -> object: ...


class _IndexDataManagerLike(Protocol):
    def load_index_data(self, **kwargs: object) -> object: ...


class _FundDataManagerLike(Protocol):
    def get_fund_data(self, **kwargs: object) -> pd.DataFrame | dict[str, pd.DataFrame] | None: ...


class _StockPoolDataManagerLike(Protocol):
    def load_stock_pool_data(self, **kwargs: object) -> dict[str, pd.DataFrame]: ...


class _UnifiedDataManagerCtor(Protocol):
    def __call__(self, **kwargs: object) -> UnifiedDataManager: ...


@runtime_checkable
class _BasePathManagerLike(Protocol):
    base_path: str


@runtime_checkable
class _CacheClearableManagerLike(Protocol):
    def clear_cache(self) -> object: ...


@runtime_checkable
class _CacheStatsManagerLike(Protocol):
    def get_cache_stats(self) -> Mapping[str, object]: ...


@runtime_checkable
class _HealthCheckManagerLike(Protocol):
    def health_check(self) -> Mapping[str, object]: ...


@runtime_checkable
class _GenericDataManagerLike(Protocol):
    def get_data(self, symbol: str) -> object: ...


@runtime_checkable
class _DataSaveManagerLike(Protocol):
    def save_data(self, *, data: pd.DataFrame, symbol: str, data_type: str, **kwargs: object) -> object: ...


class EnhancedDataManagerImpl(UnifiedBaseManager, IDataManager):
    """增强数据管理器实现

    通过适配器模式包装现有的UnifiedDataManager,
    提供符合IDataManager接口的统一访问方式.
    使用项目统一的DI容器和配置管理.
    """

    def __init__(
        self,
        enhanced_manager: object | None = None,
        cache_manager: ICacheManager | None = None,
        validation_provider: object | None = None,
        config_manager: object | None = None,
        **kwargs: object,
    ) -> None:
        """初始化数据管理器实现

        Args:
            enhanced_manager: 现有增强数据管理器实例
            cache_manager: 缓存管理器实例
            validation_provider: 验证服务提供者
            config_manager: 统一配置管理器
            **kwargs: 其他初始化参数

        """
        config = (
            cast(_ConfigManagerLike, config_manager).get_config("enhanced_data_manager", {})
            if config_manager
            else None
        )
        super().__init__("enhanced_data_manager", config=config)

        # 迁移期兼容：保留 config_manager 引用，但不向基类透传未知参数
        self._config_manager = config_manager
        self.manager_name = self.name
        self._cache_manager: ICacheManager | None
        self._enhanced_manager: object
        unified_kwargs = self._unified_manager_kwargs(kwargs)
        unified_manager_ctor = cast(_UnifiedDataManagerCtor, UnifiedDataManager)

        # 使用现有实例或通过DI容器获取新实例
        if enhanced_manager is not None:
            self._enhanced_manager = enhanced_manager
        else:
            # 通过DI容器获取UnifiedDataManager实例
            try:
                from zinfra.di.bootstrap import get_container

                resolved = get_container().try_resolve(UnifiedDataManager)
                self._enhanced_manager = resolved or unified_manager_ctor(**unified_kwargs)
            except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                self.logger.warning("通过DI容器获取UnifiedDataManager失败: %s", e)
                self._enhanced_manager = unified_manager_ctor(**unified_kwargs)

        # 获取缓存管理器（通过DI容器）
        if cache_manager is not None:
            self._cache_manager = cache_manager
        else:
            try:
                from zinfra.di.bootstrap import get_container

                resolved_cache = get_container().try_resolve(ICacheManager)
                self._cache_manager = resolved_cache if resolved_cache is not None else None
            except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                self.logger.warning("通过DI容器获取缓存管理器失败: %s", e)
                self._cache_manager = None

        # 设置验证服务提供者
        self._validation_provider = validation_provider
        self._validation_service = None

        # 初始化审计字段
        self._init_trace_id = self._generate_trace_id()
        self._service_start_time = datetime.now()

        self.logger.info(
            "增强数据管理器初始化完成: %s",
            self.manager_name,
            extra={
                "trace_id": self._init_trace_id,
                "service_name": self.manager_name,
                "start_time": self._service_start_time.isoformat(),
            },
        )

    def _get_default_config(self) -> JsonDict:
        """获取默认配置"""
        return {
            "cache_enabled": True,
            "cache_ttl": 3600,  # 1小时
            "validation_enabled": True,
            "max_retry_attempts": 3,
            "retry_delay": 1.0,
            "timeout": 30.0,
            "batch_size": 100,
            "data_sources": ["local", "remote"],
            "fallback_enabled": True,
        }

    @staticmethod
    def _unified_manager_kwargs(kwargs: dict[str, object]) -> JsonDict:
        allowed_keys = {
            "base_path",
            "cache_dir",
            "data_loader",
            "config",
            "config_manager",
            "logger",
            "instance_key",
            "force_new",
        }
        return {key: value for key, value in kwargs.items() if key in allowed_keys}

    @staticmethod
    def _load_data_kwargs(kwargs: dict[str, object]) -> JsonDict:
        allowed_keys = {"source", "use_cache", "force_refresh", "with_indicators", "indicator_configs"}
        return {key: value for key, value in kwargs.items() if key in allowed_keys}

    @staticmethod
    def _fund_data_kwargs(kwargs: dict[str, object]) -> JsonDict:
        allowed_keys = {"source", "use_cache", "force_refresh"}
        return {key: value for key, value in kwargs.items() if key in allowed_keys}

    def _initialize(self, **kwargs: object) -> None:
        """执行子类特定的初始化"""
        # 初始化逻辑已经在__init__中完成
        # 这里只需要标记初始化成功

    def _generate_trace_id(self) -> str:
        """生成追踪ID"""
        import uuid

        return str(uuid.uuid4())

    def get_available_symbols(self, data_type: str = "stock") -> list[str]:
        """获取可用的股票/指数代码列表"""
        try:
            manager = cast(_AvailableSymbolsManagerLike, self._enhanced_manager)
            return manager.get_available_symbols(data_type)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "获取可用代码列表失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "data_type": data_type,
                    "error": str(e),
                },
            )
            # 返回默认测试符号列表
            if data_type == "stock":
                return ["000001.SZ", "000002.SZ", "600000.SH", "600036.SH"]
            if data_type == "index":
                return ["000001.SH", "399001.SZ", "399006.SZ"]
            return []

    def get_data_range(self, symbol: str) -> JsonDict:
        """获取数据时间范围"""
        try:
            manager = cast(_DataInfoManagerLike, self._enhanced_manager)
            info = manager.get_data_info(symbol)
            if not info:
                return {"status": "not_found", "symbol": symbol}
            return {"status": "ok", **info}
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "获取数据范围失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "symbol": symbol,
                    "error": str(e),
                },
            )
            return {"status": "error", "error": str(e)}

    def get_latest_trading_date(self) -> tuple[str, str]:
        """获取最新交易日期"""
        try:
            today = datetime.now().strftime("%Y-%m-%d")
            return today, today
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(
                "获取最新交易日期失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "error": str(e),
                },
            )
            return "", ""

    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs: object,
    ) -> object | None:
        """获取股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率 (daily, 1min, 5min等)
            **kwargs: 其他参数

        Returns:
            股票数据, 失败返回None

        """
        try:
            # 转换日期格式
            if isinstance(start_date, datetime):
                start_date = start_date.strftime("%Y-%m-%d")
            if isinstance(end_date, datetime):
                end_date = end_date.strftime("%Y-%m-%d")

            load_kwargs = self._load_data_kwargs(kwargs)
            manager = cast(_StockDataManagerLike, self._enhanced_manager)
            return manager.load_stock_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                **load_kwargs,
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "获取股票数据失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "symbol": symbol,
                    "start_date": start_date,
                    "end_date": end_date,
                    "frequency": frequency,
                    "error": str(e),
                },
            )
            return None

    def get_index_data(
        self,
        index_code: str,
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs: object,
    ) -> pd.DataFrame | None:
        """获取指数数据

        Args:
            index_code: 指数代码
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            **kwargs: 其他参数

        Returns:
            指数数据DataFrame, 失败返回None

        """
        try:
            # 转换日期格式
            if isinstance(start_date, datetime):
                start_date = start_date.strftime("%Y-%m-%d")
            if isinstance(end_date, datetime):
                end_date = end_date.strftime("%Y-%m-%d")

            # 统一走底层 UnifiedDataManager（避免直接访问可空 data_loader）
            load_kwargs = self._load_data_kwargs(kwargs)
            manager = cast(_IndexDataManagerLike, self._enhanced_manager)
            data = manager.load_index_data(
                symbol=index_code,
                start_date=start_date,
                end_date=end_date,
                **load_kwargs,
            )
            return data if isinstance(data, pd.DataFrame) else None
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "获取指数数据失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "index_code": index_code,
                    "start_date": start_date,
                    "end_date": end_date,
                    "frequency": frequency,
                    "error": str(e),
                },
            )
            return None

    def get_financial_data(
        self,
        symbol: str,
        report_type: str = "annual",
        **kwargs: object,
    ) -> pd.DataFrame | None:
        """获取财务数据

        Args:
            symbol: 股票代码
            report_type: 报告类型 (annual, quarterly)
            **kwargs: 其他参数

        Returns:
            财务数据DataFrame, 失败返回None

        """
        try:
            # 通过现有接口获取财务数据
            fund_kwargs = self._fund_data_kwargs(kwargs)
            manager = cast(_FundDataManagerLike, self._enhanced_manager)
            fund_data = manager.get_fund_data(symbol=symbol, **fund_kwargs)
            if fund_data is not None:
                if isinstance(fund_data, dict):
                    return fund_data.get(report_type)
                if isinstance(fund_data, pd.DataFrame):
                    return fund_data
                return None
            return None
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "获取财务数据失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "symbol": symbol,
                    "report_type": report_type,
                    "error": str(e),
                },
            )
            return None

    def get_multiple_stocks_data(
        self,
        symbols: list[str],
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs: object,
    ) -> dict[str, pd.DataFrame]:
        """批量获取多只股票数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            **kwargs: 其他参数

        Returns:
            股票代码数据DataFrame映射

        """
        try:
            # 转换日期格式
            if isinstance(start_date, datetime):
                start_date = start_date.strftime("%Y-%m-%d")
            if isinstance(end_date, datetime):
                end_date = end_date.strftime("%Y-%m-%d")

            manager = cast(_StockPoolDataManagerLike, self._enhanced_manager)
            return manager.load_stock_pool_data(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "批量获取股票数据失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "symbols_count": len(symbols),
                    "start_date": start_date,
                    "end_date": end_date,
                    "frequency": frequency,
                    "error": str(e),
                },
            )
            return {}

    async def get_batch_stock_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> dict[str, pd.DataFrame]:
        """批量获取股票数据(异步版本)

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            股票数据字典

        """
        batch_kwargs = {key: value for key, value in kwargs.items() if key != "frequency"}
        raw_frequency = kwargs.get("frequency", "daily")
        frequency = raw_frequency if isinstance(raw_frequency, str) else "daily"
        return self.get_multiple_stocks_data(
            symbols=symbols,
            start_date=start_date or "2020-01-01",
            end_date=end_date or datetime.now().strftime("%Y-%m-%d"),
            frequency=frequency,
            **batch_kwargs,
        )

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
                # 确保日期参数不为None
                actual_start_date = start_date or "2020-01-01"
                actual_end_date = end_date or datetime.now().strftime("%Y-%m-%d")

                data = self.get_index_data(
                    symbol=symbol,
                    start_date=actual_start_date,
                    end_date=actual_end_date,
                    **kwargs,
                )
                if data is not None:
                    results[symbol] = data
            return results
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "批量获取指数数据失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "symbols_count": len(symbols),
                    "start_date": start_date,
                    "end_date": end_date,
                    "error": str(e),
                },
            )
            return {}

    def validate_data(self, data: object, data_type: str = "stock") -> bool:
        """验证数据完整性和有效性（向后兼容方法）
        Args:
            data: 待验证的数据
            data_type: 数据类型 (stock, index, financial)

        Returns:
            验证是否通过

        Warning:
            此方法已弃用, 建议使用get_validation_service()获取统一验证服务实例

        """
        import warnings

        warnings.warn(
            "validate_data方法已弃用，请使用get_validation_service()",
            DeprecationWarning,
            stacklevel=2,
        )

        try:
            # 使用统一验证服务进行验证
            validation_service = self.get_validation_service()
            if isinstance(validation_service, _ValidationServiceLike) and isinstance(data, pd.DataFrame):
                result = validation_service.validate_dataframe(data, data_type)
                return result.is_valid
            # 如果没有验证服务, 进行基本验证
            return self._validate_dataframe_integrity(data if isinstance(data, pd.DataFrame) else None)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("数据验证失败: %s", e)
            return False

    def _validate_dataframe_integrity(self, data: pd.DataFrame | None) -> bool:
        """对 DataFrame 做最小完整性校验（无统一验证服务时的兜底）。"""
        try:
            if data is None:
                return False
            if hasattr(data, "empty") and data.empty:
                return False
            return True
        except (TypeError, ValueError, AttributeError):
            return False

    def get_validation_service(self) -> object | None:
        """获取验证服务实例"""
        try:
            return self._validation_service
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(
                "获取验证服务失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "error": str(e),
                },
            )
            return None

    def validate_data_integrity(self, symbol: str, data_type: str = "stock") -> JsonDict:
        """验证数据完整性"""
        try:
            if self._validation_service:
                return self._validation_service.validate_data_integrity(symbol, data_type)
            return {"status": "warning", "message": "验证服务未配置"}
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "验证数据完整性失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "symbol": symbol,
                    "data_type": data_type,
                    "error": str(e),
                },
            )
            return {"status": "error", "error": str(e)}

    def clear_cache(self, symbol: str | None = None, data_type: str | None = None) -> bool:
        """清空缓存"""
        try:
            _ = symbol
            _ = data_type
            if isinstance(self._enhanced_manager, _CacheClearableManagerLike):
                return bool(self._enhanced_manager.clear_cache())
            return True
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "清空缓存失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "error": str(e),
                },
            )
            return False

    def get_cache_stats(self) -> JsonDict:
        """获取缓存统计信息"""
        try:
            if isinstance(self._enhanced_manager, _CacheStatsManagerLike):
                return dict(self._enhanced_manager.get_cache_stats())
            return {"status": "not_supported"}
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "获取缓存统计失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "error": str(e),
                },
            )
            return {"status": "error", "error": str(e)}

    def health_check(self) -> JsonDict:
        """健康检查"""
        try:
            health_info: JsonDict = {
                "service_name": self.manager_name,
                "status": "healthy",
                "timestamp": datetime.now().isoformat(),
                "enhanced_manager_status": "unknown",
            }

            # 检查底层管理器状态
            if self._enhanced_manager:
                if isinstance(self._enhanced_manager, _HealthCheckManagerLike):
                    enhanced_health = self._enhanced_manager.health_check()
                    enhanced_status = enhanced_health.get(
                        "status",
                        "unknown",
                    )
                    health_info["enhanced_manager_status"] = (
                        enhanced_status if isinstance(enhanced_status, str) else "unknown"
                    )
                else:
                    health_info["enhanced_manager_status"] = "healthy"

            return health_info
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "健康检查失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "service_name": self.manager_name,
                    "error": str(e),
                },
            )
            return {
                "service_name": self.manager_name,
                "status": "unhealthy",
                "error": str(e),
                "timestamp": datetime.now().isoformat(),
            }

    def get_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        data_type: str = "stock",
        fields: list[str] | None = None,
    ) -> pd.DataFrame:
        """通用数据获取方法（兼容：date range / frequency）"""
        try:
            # 兼容调用：get_data(symbol, "daily") / get_data(symbol, "1min")
            if end_date is None and start_date in {
                "daily",
                "1min",
                "5min",
                "15min",
                "30min",
                "60min",
            }:
                import os

                # 优先读取 store_data/save_data 落盘的文件（parquet 优先，csv 兜底）
                base_path = (
                    self._enhanced_manager.base_path
                    if isinstance(self._enhanced_manager, _BasePathManagerLike)
                    else None
                )
                if base_path:
                    parquet_path = os.path.join(base_path, data_type, f"{symbol}.parquet")
                    csv_path = os.path.join(base_path, data_type, f"{symbol}.csv")
                    if os.path.exists(parquet_path):
                        return pd.read_parquet(parquet_path)
                    if os.path.exists(csv_path):
                        return pd.read_csv(csv_path)

                # 回退：走底层兼容接口（可能触发外部数据源）
                if isinstance(self._enhanced_manager, _GenericDataManagerLike):
                    data = self._enhanced_manager.get_data(symbol)
                    return data if isinstance(data, pd.DataFrame) else pd.DataFrame()
                return pd.DataFrame()

            actual_start_date = start_date or "2020-01-01"
            actual_end_date = end_date or datetime.now().strftime("%Y-%m-%d")

            if data_type == "stock":
                stock_data = self.get_stock_data(
                    symbol=symbol,
                    start_date=actual_start_date,
                    end_date=actual_end_date,
                    frequency="daily",
                    fields=fields,
                )
                return stock_data if isinstance(stock_data, pd.DataFrame) else pd.DataFrame()
            if data_type == "index":
                index_data = self.get_index_data(
                    index_code=symbol,
                    start_date=actual_start_date,
                    end_date=actual_end_date,
                    frequency="daily",
                    fields=fields,
                )
                return index_data if isinstance(index_data, pd.DataFrame) else pd.DataFrame()
            if data_type == "financial":
                report_type = start_date or "annual"
                financial_data = self.get_financial_data(
                    symbol=symbol,
                    report_type=report_type,
                    fields=fields,
                )
                return financial_data if isinstance(financial_data, pd.DataFrame) else pd.DataFrame()
            raise ValueError(f"不支持的数据类型: {data_type}")
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "获取数据失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "symbol": symbol,
                    "start_date": start_date,
                    "end_date": end_date,
                    "data_type": data_type,
                    "fields": fields,
                    "error": str(e),
                },
            )
            return pd.DataFrame()

    def store_data(
        self,
        symbol: str,
        data: pd.DataFrame,
        frequency: str = "daily",
        data_type: str = "stock",
        **kwargs: object,
    ) -> bool:
        """数据落盘保存（迁移期兼容）"""

        try:
            return self._store_to_backend(
                symbol=symbol,
                data=data,
                data_type=data_type,
                frequency=frequency,
                **kwargs,
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "保存数据失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "symbol": symbol,
                    "data_type": data_type,
                    "frequency": frequency,
                    "error": str(e),
                },
            )
            return False

    def _store_to_backend(
        self,
        symbol: str,
        data: pd.DataFrame,
        data_type: str = "stock",
        frequency: str | None = None,
        **kwargs: object,
    ) -> bool:
        """统一的落盘入口，便于测试/兼容 patch。"""
        if not isinstance(self._enhanced_manager, _DataSaveManagerLike):
            return False
        # 迁移期兼容：底层 save_data 不接受 frequency/未知参数，过滤后再落盘
        sanitized_kwargs: JsonDict = {
            key: value for key, value in kwargs.items() if key in {"format"}
        }
        return bool(
            self._enhanced_manager.save_data(
                data=data,
                symbol=symbol,
                data_type=data_type,
                **sanitized_kwargs,
            ),
        )

    def save_data(self, symbol: str, data: pd.DataFrame, data_type: str = "stock") -> bool:
        """保存数据"""
        try:
            return self._store_to_backend(symbol=symbol, data=data, data_type=data_type)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(
                "保存数据失败: %s",
                e,
                extra={
                    "trace_id": self._generate_trace_id(),
                    "symbol": symbol,
                    "data_type": data_type,
                    "data_shape": data.shape if data is not None else None,
                    "error": str(e),
                },
            )
            return False
