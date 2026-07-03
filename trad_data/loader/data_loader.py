import logging
import math
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Optional, Protocol, SupportsFloat, SupportsIndex, cast

import pandas as pd

from zinfra.base.base_data_loader import BaseDataLoader
from zinfra.persistence.unified_data_manager import UnifiedDataManager
from zinfra.utils.offline_mode import is_offline_mode

# 导入统一数据管理器


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) else None


def _as_object_dict(value: object) -> dict[str, object]:
    return dict(value) if isinstance(value, dict) else {}


def _forward_kwargs_without(kwargs: dict[str, object], *keys: str) -> dict[str, object]:
    forwarded = dict(kwargs)
    for key in keys:
        forwarded.pop(key, None)
    return forwarded


def _float_or_none(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return None
    try:
        resolved = float(value)
    except (TypeError, ValueError):
        return None
    return resolved if math.isfinite(resolved) else None


class _DataSourceLoaderLike(Protocol):
    def load_stock_data(self, **kwargs: object) -> pd.DataFrame | None: ...

    def load_index_data(self, **kwargs: object) -> object: ...

    def get_stock_basic(self, **kwargs: object) -> object: ...

    def get_fund_data(self, **kwargs: object) -> object: ...

    def get_market_cap(self, *args: object, **kwargs: object) -> object: ...

    def get_latest_prices(self, *args: object, **kwargs: object) -> object: ...

    def get_share_capital_data(self, **kwargs: object) -> object: ...


class _StockDataSaverLike(Protocol):
    def save_stock_data(self, symbol: str, data: pd.DataFrame) -> object: ...


def _dataframe_by_key(value: object, key: str) -> pd.DataFrame:
    if isinstance(value, dict):
        resolved = value.get(key)
        if isinstance(resolved, pd.DataFrame):
            return resolved
    return pd.DataFrame()


def _optional_str_iterable(value: object) -> Iterable[str] | None:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Iterable):
        return [str(item) for item in value]
    return None


class DataLoader(BaseDataLoader):
    """统一的数据加载器实现：
    - 单例模式（get_instance/reset_instance）
    - 根据频率委派到日线/分钟线加载
    - 通过 EnhancedDataManager 委派到具体数据源
    - 提供 get_stock_data/get_index_data 的向后兼容接口
    """

    _instance: Optional["DataLoader"] = None

    @classmethod
    def get_instance(cls) -> "DataLoader":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        cls._instance = None

    def __init__(
        self,
        source: str | None = None,
        data_sources_config: dict[str, object] | None = None,
        manager_name: str = "data_loader",
        **kwargs: object,
    ) -> None:
        """初始化DataLoader实例

        Args:
            source: 数据源类型 ('tushare', 'akshare', 'local')
            data_sources_config: 数据源配置字典，用于依赖注入，避免直接访问统一配置系统
            manager_name: 管理器名称
            **kwargs: 其他初始化参数

        """
        # BaseDataLoader 契约：name/config/logger；兼容历史调用使用 manager_name 参数。
        logger_obj = kwargs.pop("logger", None)
        logger = logger_obj if isinstance(logger_obj, logging.Logger) else None
        config = _as_object_dict(kwargs.pop("config", None))
        super().__init__(name=manager_name, config=config or {}, logger=logger)

        # 兼容旧字段命名（部分模块/测试会读取 _manager_name/logger）
        self._manager_name = manager_name
        self.logger = self._logger

        # 设置默认数据源
        self._default_source: str | None = source or _optional_str(
            self.get_config_value("default_source")
        )

        # 保存注入的配置，优先使用注入的配置
        self._data_sources_config = data_sources_config

        # 延迟初始化统一数据管理器用于数据保存
        self._data_manager: UnifiedDataManager | None = None

    def get_config_value(self, key: str, default: object = None) -> object:
        """获取配置项（最小兼容实现）。

        说明：
        - 旧实现依赖统一配置系统；safe pytest 场景下只需要可实例化与可注入。
        - 优先读取 BaseDataLoader 的 config，未命中返回 default。
        """

        try:
            return self._config.get(key, default)
        except (AttributeError, TypeError):
            return default

    def _init_data_sources(self) -> None:
        """初始化数据源相关组件（向后兼容占位）。

        说明：
        - 本 DataLoader 仍被生产链路消费（如 stock_pool / baseline service），不能视为“可随删的迁移兼容层”。
        - 当前版本的数据源初始化主要在需要时延迟完成；此处保留为兼容旧调用路径。
        """

        self.logger.debug("DataLoader._init_data_sources: no-op (backward-compat placeholder)")

    def _load_data(self, source: str | Path, **kwargs: object) -> object:
        """实现 BaseDataLoader 抽象方法，使 DataLoader 可实例化。

        约定：
        - 将 `source` 视为 symbol（股票代码）或路径字符串；
        - 通过现有 `_load_from_source` 路径加载数据。
        """

        symbol = str(source)
        start_date = _optional_str(kwargs.pop("start_date", None))
        end_date = _optional_str(kwargs.pop("end_date", None))
        return self._load_from_source(
            symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
        )

    def _validate_config_impl(self) -> None:
        """验证配置的具体实现（契约：BaseDataLoader.initialize）。"""
        validated_config = dict(self._config or {})

        # 验证数据源配置（如果提供）
        if "data_sources" in validated_config:
            data_sources = validated_config["data_sources"]
            if not isinstance(data_sources, dict):
                raise ValueError("data_sources配置必须是字典类型")

        # 将验证后的配置写回（保持 BaseDataLoader 的 self._config 为真）
        self._config = validated_config

    def _on_config_updated(self, config_updates: dict[str, object]) -> None:
        """配置更新时的回调处理（契约：BaseDataLoader.update_config）。"""
        self.logger.info("DataLoader 配置已更新: %s", self._manager_name)

        # BaseDataLoader.update_config 会先更新 self._config，然后以 keyword 调用本方法。
        # DataLoader 还维护了缓存字段 `_default_source`，必须与 config 变更保持一致，
        # 否则会出现“config 已更新但运行时仍用旧 default_source”的伪能力/静默漂移。
        old_default_source = getattr(self, "_default_source", None)

        if "default_source" in config_updates:
            new_default_source = _optional_str(config_updates.get("default_source"))
        elif "source" in config_updates:
            # legacy alias (migration only)
            new_default_source = _optional_str(config_updates.get("source"))
        else:
            return

        if old_default_source != new_default_source:
            self.logger.info(
                "default_source 从 %s 更改为 %s", old_default_source, new_default_source
            )
            self._default_source = new_default_source

    def _perform_health_check(self) -> dict[str, object]:
        """执行健康检查"""
        health_info: dict[str, object] = {"subclass_health": "ok"}

        try:
            # 检查数据管理器状态
            if hasattr(self, "data_manager") and self.data_manager:
                health_info["data_manager"] = "available"
            else:
                health_info["data_manager"] = "unavailable"
                health_info["subclass_health"] = "warning"

            # 检查数据源配置
            if hasattr(self, "source") and self.source:
                health_info["data_source"] = self.source
            else:
                health_info["data_source"] = "not_configured"
                health_info["subclass_health"] = "warning"

        except (AttributeError, TypeError) as e:
            health_info["health_check_error"] = str(e)
            health_info["subclass_health"] = "error"

        return health_info

    def _get_data_sources_config(self) -> dict[str, object]:
        """获取数据源配置

        优先使用注入的配置，如果没有则从 unified_config_v2 获取

        Returns:
            数据源配置字典

        """
        if self._data_sources_config is not None:
            return self._data_sources_config

        # 从 unified_config_v2 获取配置
        try:
            from config.unified_config_v2 import get_data_source_config

            data_source_config = get_data_source_config()
            return {
                "source_priority": data_source_config.source_priority,
                "tushare": data_source_config.tushare,
                "akshare": data_source_config.akshare,
                "baostock": data_source_config.baostock,
            }
        except (ImportError, AttributeError, TypeError, ValueError) as e:
            self.logger.error("获取数据源配置失败: %s", e)
            return {}

    def _get_data_manager(self) -> UnifiedDataManager:
        """延迟初始化数据管理器，避免循环依赖"""
        if self._data_manager is None:
            self._data_manager = UnifiedDataManager()
        return self._data_manager

    def _get_default_config(self) -> dict[str, object]:
        """获取默认配置"""
        base_config = super()._get_default_config()
        base_config.update(
            {
                "default_source": None,
                "supported_frequencies": ["daily", "1min", "5min", "15min", "30min", "60min"],
                "enable_financial_data": True,
                "enable_market_cap_data": True,
            },
        )
        return base_config

    def _initialize(self, **kwargs: object) -> None:
        """初始化数据加载器

        Args:
            source_manager: 数据源管理器
            default_source: 默认数据源
            **kwargs: 其他初始化参数

        """
        source_manager = kwargs.pop("source_manager", None)
        default_source = _optional_str(kwargs.pop("default_source", None))
        super()._initialize(**kwargs)

        self._source_manager = source_manager
        self._default_source = default_source or _optional_str(
            self.get_config_value("default_source")
        )

        if self._source_manager and hasattr(self._source_manager, "set_data_loader"):
            try:
                self._source_manager.set_data_loader(self)
            except (AttributeError, TypeError, RuntimeError, ValueError) as e:
                self.logger.warning("Failed to set data loader in source manager: %s", e)

    def _get_loader(self, source: str | None) -> _DataSourceLoaderLike:
        """获取数据源加载器"""
        try:
            if is_offline_mode() and source in {"akshare", "baostock"}:
                raise ValueError(f"offline_mode: disallow source={source}")

            if source == "tushare" or source is None:  # 默认使用tushare
                from trad_data.sources.tushare.tushare_config import TushareConfig
                from trad_data.sources.tushare.tushare_loader import TushareLoader

                # 使用统一的配置访问方法
                data_sources_config = self._get_data_sources_config()
                tushare_config = TushareConfig.from_unified_config(data_sources_config)
                return cast(_DataSourceLoaderLike, TushareLoader(tushare_config))
            if source == "akshare":
                from trad_data.sources.akshare.akshare_config import AkshareConfig
                from trad_data.sources.akshare.akshare_loader import AkshareLoader

                _ = AkshareConfig()
                return cast(_DataSourceLoaderLike, AkshareLoader())
            if source == "local":
                from trad_data.sources.local.local_loader import LocalLoader

                return cast(_DataSourceLoaderLike, LocalLoader())
            raise ValueError(f"不支持的数据源: {source}")
        except (ImportError, AttributeError, TypeError, ValueError) as e:
            self.logger.error("创建数据源加载器失败 %s: %s", source, e)
            raise

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """从数据源加载数据的具体实现

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            加载的数据DataFrame

        """
        try:
            frequency = str(kwargs.get("frequency", "daily") or "daily")
            source = _optional_str(kwargs.get("source")) or self._default_source

            if self._is_minute_freq(frequency):
                return self._load_minute_data(
                    symbol,
                    start_date,
                    end_date,
                    frequency,
                    source,
                    **kwargs,
                )
            return self._load_daily_data(symbol, start_date, end_date, source, **kwargs)
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("从数据源加载数据失败 %s: %s", symbol, e)
            return None

    def _load_daily_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """加载日线数据"""
        loader = self._get_loader(source)
        return loader.load_stock_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            with_indicators=False,
            **kwargs,
        )

    def _load_minute_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "1min",
        source: str | None = None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """加载分钟线数据"""
        loader = self._get_loader(source)
        return loader.load_stock_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
            with_indicators=False,
            **kwargs,
        )

    @staticmethod
    def _is_minute_freq(freq: str | None) -> bool:
        if not freq:
            return False
        f = str(freq).lower()
        return ("min" in f) or (f in {"1m", "5m", "15m", "30m", "60m"})

    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        source: str | None = None,
        fields: object | None = None,
        limit: object | None = None,
        **kwargs: object,
    ) -> object:
        if self._is_minute_freq(frequency):
            return self.load_stock_minute(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                frequency=frequency,
                source=source or self._default_source,
                fields=fields,
                limit=limit,
                **kwargs,
            )
        return self.load_stock_daily(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            source=source or self._default_source,
            fields=fields,
            limit=limit,
            **kwargs,
        )

    def load_stock_daily(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        fields: object | None = None,
        limit: object | None = None,
        **kwargs: object,
    ) -> object:
        loader = self._get_loader(source or self._default_source)
        data = loader.load_stock_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            with_indicators=False,
            **kwargs,
        )

        # 保存加载的股票数据到统一数据目录
        if data is not None and not data.empty:
            try:
                cast(_StockDataSaverLike, self._get_data_manager()).save_stock_data(symbol, data)
                logging.getLogger(__name__).info("股票数据已保存: %s", symbol)
            except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
                logging.getLogger(__name__).warning("保存股票数据失败 %s: %s", symbol, e)

        return data

    def load_stock_minute(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "1min",
        source: str | None = None,
        fields: object | None = None,
        limit: object | None = None,
        **kwargs: object,
    ) -> object:
        loader = self._get_loader(source or self._default_source)
        return loader.load_stock_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
            with_indicators=False,
            **kwargs,
        )

    def load_index_data(
        self,
        index: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        source: str | None = None,
        fields: object | None = None,
        limit: int | None = None,
        **kwargs: object,
    ) -> object:
        loader = self._get_loader(source or self._default_source)
        return loader.load_index_data(
            index_code=index,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
            **kwargs,
        )

    def get_stock_data(self, *args: object, **kwargs: object) -> object:
        if not args:
            raise TypeError("get_stock_data requires symbol")
        return self.load_stock_data(
            symbol=str(args[0]),
            start_date=_optional_str(kwargs.pop("start_date", None)),
            end_date=_optional_str(kwargs.pop("end_date", None)),
            frequency=str(kwargs.pop("frequency", "daily") or "daily"),
            source=_optional_str(kwargs.pop("source", None)),
            fields=_optional_str_iterable(kwargs.pop("fields", None)),
            limit=_optional_int(kwargs.pop("limit", None)),
            **kwargs,
        )

    def get_index_data(self, *args: object, **kwargs: object) -> object:
        if not args:
            raise TypeError("get_index_data requires index")
        return self.load_index_data(
            index=str(args[0]),
            start_date=_optional_str(kwargs.pop("start_date", None)),
            end_date=_optional_str(kwargs.pop("end_date", None)),
            frequency=str(kwargs.pop("frequency", "daily") or "daily"),
            source=_optional_str(kwargs.pop("source", None)),
            fields=_optional_str_iterable(kwargs.pop("fields", None)),
            limit=_optional_int(kwargs.pop("limit", None)),
            **kwargs,
        )

    def get_stock_basic(self, source: str | None = None, **kwargs: object) -> object:
        """获取股票基本信息

        Args:
            source: 数据源
            **kwargs: 其他参数

        Returns:
            股票基本信息DataFrame

        """
        if is_offline_mode():
            # 离线模式下强制走本地，避免触发 tushare stock_basic API。
            try:
                return self._get_loader("local").get_stock_basic(**kwargs)
            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                return pd.DataFrame()

        loader = self._get_loader(source or self._default_source)
        return loader.get_stock_basic(**kwargs)

    def get_financial_reports(
        self,
        symbol: str,
        years: int = 3,
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """获取财务报告数据

        Args:
            symbol: 股票代码
            years: 年数
            source: 数据源
            **kwargs: 其他参数

        Returns:
            财务报告数据

        """
        # 暂时返回空列表，避免阻塞测试
        logging.getLogger(__name__).warning("get_financial_reports not implemented for %s", symbol)
        return []

    def get_market_cap(
        self,
        symbols: list[str],
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """获取市值数据

        Args:
            symbols: 股票代码列表
            source: 数据源
            **kwargs: 其他参数

        Returns:
            市值数据DataFrame

        """
        import pandas as pd

        loader = self._get_loader(source or self._default_source)
        if hasattr(loader, "get_market_cap"):
            try:
                return loader.get_market_cap(symbols=symbols, **kwargs)
            except TypeError:
                # 兼容旧签名
                return loader.get_market_cap(symbols, **kwargs)
        logging.getLogger(__name__).warning(
            "get_market_cap not supported by loader: %s",
            type(loader).__name__,
        )
        return pd.DataFrame(columns=["symbol", "circ_mv"])

    def get_fundamental_data(
        self,
        symbol: str,
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """获取股票基本面数据

        Args:
            symbol: 股票代码
            source: 数据源
            **kwargs: 其他参数

        Returns:
            基本面数据字典或DataFrame

        """
        _ = source
        # 严格约束：禁止返回假数据；本方法仅读取本地落盘 fundamental/share_capital 文件。
        try:
            from datetime import datetime

            sym = str(symbol)
            as_of = kwargs.get("as_of_date") or kwargs.get("end_date")
            as_of_ymd: str | None = None
            if as_of is not None:
                as_of_ymd = str(as_of).replace("-", "")

            def _pick_latest_daily_csv(dataset_dir: Path, suffix: str) -> Path | None:
                if not dataset_dir.exists():
                    return None
                picked: tuple[str, Path] | None = None
                for p in dataset_dir.glob(f"*_{suffix}.csv"):
                    name = p.name
                    if len(name) < 8:
                        continue
                    ymd = name[:8]
                    if not ymd.isdigit():
                        continue
                    if as_of_ymd is not None and ymd > as_of_ymd:
                        continue
                    if picked is None or ymd > picked[0]:
                        picked = (ymd, p)
                return picked[1] if picked else None

            # 1) 优先：按 symbol 单文件（若存在）
            per_symbol_root = Path(__file__).resolve().parent.parent / "unified" / "raw" / "stock" / "fundamental"
            per_symbol_candidates = [
                per_symbol_root / f"{sym}_fundamental.csv",
                per_symbol_root / "symbol" / f"{sym}_fundamental.csv",
            ]
            fp = next((p for p in per_symbol_candidates if p.exists()), None)
            source_tag = "local_fundamental_csv"
            if fp is None:
                # 2) 回退：按日期聚合的 fundamental/daily（仓库真实落盘形态）
                daily_dir = Path("trad_data") / "unified" / "raw" / "stock" / "fundamental" / "daily"
                fp = _pick_latest_daily_csv(daily_dir, suffix="fundamental")
                source_tag = "local_fundamental_daily_csv"

            df = pd.DataFrame()
            if fp is not None and fp.exists():
                df = pd.read_csv(fp)

            # 3) 再回退：share_capital/daily（可提供市值/估值等字段，但列名不同）
            if df.empty:
                sc_dir = Path("trad_data") / "unified" / "raw" / "stock" / "share_capital" / "daily"
                fp_sc = _pick_latest_daily_csv(sc_dir, suffix="share_capital")
                if fp_sc is not None and fp_sc.exists():
                    df = pd.read_csv(fp_sc)
                    fp = fp_sc
                    source_tag = "local_share_capital_daily_csv"

            if df.empty or fp is None:
                return {}

            # 过滤 symbol
            if "ts_code" in df.columns:
                df = df[df["ts_code"].astype(str) == sym]
            elif "symbol" in df.columns:
                df = df[df["symbol"].astype(str) == sym]
            if df.empty:
                return {}

            # as_of 过滤（若存在日期列）
            date_col = None
            for c in ("trade_date", "date"):
                if c in df.columns:
                    date_col = c
                    break
            if as_of_ymd is not None and date_col is not None:
                try:
                    s = df[date_col].astype(str).str.replace("-", "", regex=False)
                    df = df[s <= as_of_ymd]
                except (TypeError, ValueError, KeyError, AttributeError):
                    pass
            if df.empty:
                return {}

            last = df.tail(1).iloc[0]
            out: dict[str, object] = {}

            # 统一输出键（优先 fundamental 原列名，其次 share_capital 映射）
            key_pairs: list[tuple[str, str]] = [
                ("pe", "pe"),
                ("pe_ttm", "pe_ttm"),
                ("pb", "pb"),
                ("ps", "ps"),
                ("ps_ttm", "ps_ttm"),
                ("dv_ratio", "dv_ratio"),
                ("dv_ttm", "dv_ttm"),
                ("turnover_rate", "turnover_rate"),
                ("volume_ratio", "volume_ratio"),
                ("total_mv", "total_mv"),
                ("circ_mv", "circ_mv"),
            ]
            for out_key, in_key in key_pairs:
                if in_key in df.columns:
                    try:
                        v = _float_or_none(last.get(in_key))
                        if v is not None:
                            out[out_key] = v
                    except (TypeError, ValueError):
                        continue

            # share_capital/daily 的字段映射（仅在基础键未命中时补齐）
            sc_map: dict[str, str] = {
                "pe": "pe_ratio",
                "pb": "pb_ratio",
                "ps": "ps_ratio",
                "dv_ratio": "dv_ratio",
                "turnover_rate": "turnover_rate",
                "volume_ratio": "volume_ratio",
                "total_mv": "total_market_value",
                "circ_mv": "float_market_value",
            }
            for out_key, sc_key in sc_map.items():
                if out_key in out:
                    continue
                if sc_key not in df.columns:
                    continue
                try:
                    v = _float_or_none(last.get(sc_key))
                    if v is not None:
                        out[out_key] = v
                except (TypeError, ValueError):
                    continue

            if date_col is not None:
                out["trade_date"] = str(last.get(date_col))
            out["symbol"] = sym
            out["source"] = source_tag
            out["path"] = str(fp)
            out["loaded_at"] = datetime.now().isoformat(timespec="seconds")
            return out
        except (
            OSError,
            UnicodeError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
        ) as e:
            logging.getLogger(__name__).error("获取%s基本面数据失败(本地): %s", symbol, e)
            return {}

    def get_news_sentiment_data(
        self,
        symbol: str,
        days_back: int = 7,
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """获取股票新闻情感数据

        Args:
            symbol: 股票代码
            days_back: 回溯天数
            source: 数据源
            **kwargs: 其他参数

        Returns:
            新闻情感数据DataFrame

        """
        # 严格约束：禁止返回模拟/随机数据。
        logging.getLogger(__name__).warning(
            "get_news_sentiment_data not implemented (no-fake policy): %s",
            symbol,
        )
        return pd.DataFrame()

    def get_all_fundamental_data(
        self,
        symbols: list[str],
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """批量获取多只股票的基本面数据

        Args:
            symbols: 股票代码列表
            source: 数据源
            **kwargs: 其他参数

        Returns:
            基本面数据DataFrame

        """
        # 严格约束：禁止返回模拟/随机数据。
        logging.getLogger(__name__).warning(
            "get_all_fundamental_data not implemented (no-fake policy): %s",
            len(symbols),
        )
        return pd.DataFrame()

    def get_daily_data(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """获取日线数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源
            **kwargs: 其他参数

        Returns:
            日线数据DataFrame

        """
        forwarded_kwargs = _forward_kwargs_without(kwargs, "fields", "limit")
        return self.load_stock_daily(
            symbol,
            start_date=start_date,
            end_date=end_date,
            source=source,
            **forwarded_kwargs,
        )

    def get_latest_prices(
        self,
        symbols: list[str],
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """获取最新价格数据

        Args:
            symbols: 股票代码列表
            source: 数据源
            **kwargs: 其他参数

        Returns:
            最新价格数据DataFrame

        """
        import pandas as pd

        loader = self._get_loader(source or self._default_source)
        if hasattr(loader, "get_latest_prices"):
            try:
                return loader.get_latest_prices(symbols=symbols, **kwargs)
            except TypeError:
                return loader.get_latest_prices(symbols, **kwargs)

        logging.getLogger(__name__).warning(
            "get_latest_prices not supported by loader: %s",
            type(loader).__name__,
        )
        return pd.DataFrame(columns=["symbol", "close"])

    def get_fund_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """获取资金数据（大单、融资融券、大宗交易、外资流向）

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源
            **kwargs: 其他参数

        Returns:
            资金数据字典，包含各类型资金数据

        """
        loader = self._get_loader(source or self._default_source)
        # 注意：底层加载器的get_fund_data方法不接受symbol参数
        # 而是获取市场整体的资金数据，然后可以根据symbol进行过滤
        return loader.get_fund_data(
            start_date=start_date,
            end_date=end_date,
            **kwargs,
        )

    def get_share_capital_data(
        self,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        data_types: list[str] | None = None,
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """获取股本数据，包括总股本、流通股本、限售股解禁等信息

        Args:
            symbols: 股票代码列表，如果为None则获取全市场数据
            start_date: 开始日期，格式YYYYMMDD
            end_date: 结束日期，格式YYYYMMDD
            data_types: 数据类型列表，支持['daily_basic', 'share_float']
            source: 数据源
            **kwargs: 其他参数

        Returns:
            Dict[str, pd.DataFrame]: 包含不同类型股本数据的字典

        """
        loader = self._get_loader(source or self._default_source)

        # 检查加载器是否支持股本数据获取
        if not hasattr(loader, "get_share_capital_data"):
            logging.getLogger(__name__).warning(
                "Data source '%s' does not support share capital data",
                source or self._default_source,
            )
            import pandas as pd

            return {"daily_basic": pd.DataFrame(), "share_float": pd.DataFrame()}

        return loader.get_share_capital_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            data_types=data_types,
            **kwargs,
        )

    def get_daily_basic_data(
        self,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """获取每日基本面数据（包含股本信息）

        这是get_share_capital_data的便捷方法，专门获取daily_basic数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期，格式YYYYMMDD
            end_date: 结束日期，格式YYYYMMDD
            source: 数据源
            **kwargs: 其他参数

        Returns:
            pd.DataFrame: 每日基本面数据，包含股本、市值、估值指标等

        """
        result = self.get_share_capital_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            data_types=["daily_basic"],
            source=source,
            **kwargs,
        )
        return _dataframe_by_key(result, "daily_basic")

    def get_share_float_data(
        self,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        **kwargs: object,
    ) -> object:
        """获取限售股解禁数据

        这是get_share_capital_data的便捷方法，专门获取share_float数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期，格式YYYYMMDD
            end_date: 结束日期，格式YYYYMMDD
            source: 数据源
            **kwargs: 其他参数

        Returns:
            pd.DataFrame: 限售股解禁数据

        """
        result = self.get_share_capital_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            data_types=["share_float"],
            source=source,
            **kwargs,
        )
        return _dataframe_by_key(result, "share_float")

    def batch_load_stock_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        source: str | None = None,
        fields: object | None = None,
        batch_size: int = 50,
        max_workers: int = 4,
        progress_callback: Callable | None = None,
        enable_resource_monitor: bool = False,
        resource_threshold: dict[str, float] | None = None,
        auto_downgrade: bool = False,
        **kwargs: object,
    ) -> dict[str, object]:
        """批量加载股票数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            source: 数据源
            fields: 字段列表
            batch_size: 批次大小
            max_workers: 最大工作线程数
            progress_callback: 进度回调函数，接收(completed_count, total_count, current_symbol)参数
            enable_resource_monitor: 是否启用资源监控（需要psutil）
            resource_threshold: 资源阈值，如 {'cpu': 70, 'memory': 80}
            auto_downgrade: 资源超限时自动降级为顺序加载
            **kwargs: 其他参数

        Returns:
            dict: 包含成功和失败统计的结果字典

        """
        import concurrent.futures
        from threading import Lock

        failed_symbols: list[dict[str, str | None]] = []
        results: dict[str, object] = {
            "success_count": 0,
            "failed_count": 0,
            "failed_symbols": failed_symbols,
            "total_symbols": len(symbols),
            "mode": "parallel",  # parallel or sequential
        }
        success_count = 0
        failed_count = 0

        # 资源监控和自动降级（任务8整合）
        if enable_resource_monitor and auto_downgrade:
            try:
                import psutil

                cpu_percent = psutil.cpu_percent(interval=0.1)
                memory_percent = psutil.virtual_memory().percent

                threshold = resource_threshold or {"cpu": 70, "memory": 80}

                if cpu_percent > threshold.get("cpu", 70) or memory_percent > threshold.get(
                    "memory", 80
                ):
                    logging.getLogger(__name__).warning(
                        "资源超限（CPU: %.1f%%, 内存: %.1f%%），自动降级为顺序加载",
                        cpu_percent,
                        memory_percent,
                    )
                    return self._batch_load_sequential(
                        symbols,
                        start_date,
                        end_date,
                        frequency,
                        source,
                        fields,
                        progress_callback,
                        **kwargs,
                    )
            except ImportError:
                logging.getLogger(__name__).warning("psutil未安装，跳过资源监控")

        lock = Lock()

        def load_single_stock(symbol: str) -> tuple[str, bool, str | None]:
            """加载单只股票数据"""
            try:
                forwarded_kwargs = _forward_kwargs_without(kwargs, "fields", "limit")
                self.load_stock_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    frequency=frequency,
                    source=source,
                    fields=fields,
                    **forwarded_kwargs,
                )
                return symbol, True, None
            except (
                OSError,
                RuntimeError,
                UnicodeError,
                TypeError,
                ValueError,
                KeyError,
                AttributeError,
                pd.errors.EmptyDataError,
                pd.errors.ParserError,
            ) as e:
                error_msg = str(e)
                logging.getLogger(__name__).warning("加载股票 %s 数据失败: %s", symbol, error_msg)
                return symbol, False, error_msg

        # 使用线程池批量处理
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            # 分批提交任务
            for i in range(0, len(symbols), batch_size):
                batch_symbols = symbols[i : i + batch_size]
                futures = [executor.submit(load_single_stock, symbol) for symbol in batch_symbols]

                # 收集批次结果
                for future in concurrent.futures.as_completed(futures):
                    symbol, success, error = future.result()
                    with lock:
                        if success:
                            success_count += 1
                            results["success_count"] = success_count
                        else:
                            failed_count += 1
                            results["failed_count"] = failed_count
                            failed_symbols.append({"symbol": symbol, "error": error})

                        # 调用进度回调函数
                        if progress_callback:
                            completed_count = success_count + failed_count
                            try:
                                progress_callback(completed_count, len(symbols), symbol)
                            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                                logging.getLogger(__name__).warning("进度回调函数执行失败: %s", e)

        logging.getLogger(__name__).info(
            "批量加载完成: 成功 %s/%s 只股票",
            results["success_count"],
            results["total_symbols"],
        )

        return results

    def _batch_load_sequential(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        source: str | None = None,
        fields: object | None = None,
        progress_callback: Callable | None = None,
        **kwargs: object,
    ) -> dict[str, object]:
        """顺序批量加载（降级方案）

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            source: 数据源
            fields: 字段列表
            progress_callback: 进度回调函数
            **kwargs: 其他参数

        Returns:
            dict: 包含成功和失败统计的结果字典

        """
        failed_symbols: list[dict[str, str | None]] = []
        results: dict[str, object] = {
            "success_count": 0,
            "failed_count": 0,
            "failed_symbols": failed_symbols,
            "total_symbols": len(symbols),
            "mode": "sequential",  # 标记为顺序模式
        }
        success_count = 0
        failed_count = 0

        for idx, symbol in enumerate(symbols, 1):
            try:
                forwarded_kwargs = _forward_kwargs_without(kwargs, "fields", "limit")
                self.load_stock_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    frequency=frequency,
                    source=source,
                    fields=fields,
                    **forwarded_kwargs,
                )
                success_count += 1
                results["success_count"] = success_count
            except (
                OSError,
                RuntimeError,
                UnicodeError,
                TypeError,
                ValueError,
                KeyError,
                AttributeError,
                pd.errors.EmptyDataError,
                pd.errors.ParserError,
            ) as e:
                error_msg = str(e)
                logging.getLogger(__name__).warning("加载股票 %s 数据失败: %s", symbol, error_msg)
                failed_count += 1
                results["failed_count"] = failed_count
                failed_symbols.append({"symbol": symbol, "error": error_msg})

            # 调用进度回调
            if progress_callback:
                try:
                    progress_callback(idx, len(symbols), symbol)
                except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                    logging.getLogger(__name__).warning("进度回调函数执行失败: %s", e)

        logging.getLogger(__name__).info(
            "顺序加载完成: 成功 %s/%s 只股票",
            results["success_count"],
            results["total_symbols"],
        )

        return results
