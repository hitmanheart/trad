"""
文件路径：zinfra/persistence/unified_data_manager_load_fund_index_mixin.py
文件名：unified_data_manager_load_fund_index_mixin.py
主要职责：UnifiedDataManager 的 fund/index 相关加载与保存能力（从 unified_data_manager.py 超大文件拆分，保持语义不变）。
"""

import logging
import os
import re
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast, runtime_checkable

import pandas as pd

from share.types import DataType
from zinfra.persistence.unified_data_manager_config_mixin import IndicatorBatchAdapter

# 全局实例变量（单例模式）
FundDataMap = dict[str, object]
FundDataBatch = dict[str, FundDataMap | None]
JsonRows = list[Mapping[str, object]]

if TYPE_CHECKING:
    from zinfra.persistence.unified_data_manager import UnifiedDataManager


def resolve_global_versioned_file(
    dir_path: Path,
    *,
    prefix: str,
    date_upper: str | None = None,
) -> Path | None:
    """Resolve the canonical prefix_YYYYMMDD.csv file used by THS loaders."""
    if not dir_path.exists():
        return None
    pattern = re.compile(rf"^{re.escape(prefix)}_(\d{{8}})\.csv$")
    best: tuple[str, Path] | None = None
    for path in dir_path.iterdir():
        if not path.is_file():
            continue
        match = pattern.match(path.name)
        if match is None:
            continue
        trade_date = match.group(1)
        if date_upper and trade_date > date_upper:
            continue
        if best is None or trade_date > best[0]:
            best = (trade_date, path)
    return best[1] if best else None


def _normalize_date_arg(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    return value


_FUND_DATA_EXPECTED_KEYS: tuple[str, ...] = (
    "margin",
    "block_trade",
    "moneyflow",
    "hsgt_flow",
)


@runtime_checkable
class _FundDataLoaderLike(Protocol):
    def get_fund_data(self, **kwargs: object) -> object: ...


class UnifiedDataManagerLoadFundIndexMixin:
    if TYPE_CHECKING:
        base_path: str
        data_loader: object | None
        logger: logging.Logger

        @property
        def technical_indicators(self) -> IndicatorBatchAdapter: ...

        def _load_from_source(
            self,
            symbol: str,
            start_date: str | None = ...,
            end_date: str | None = ...,
            data_type: str = ...,
            **kwargs: object,
        ) -> pd.DataFrame | None: ...
        def _get_cache(self, key: str) -> object | None: ...
        def _set_cache(self, key: str, data: object) -> None: ...
        def _create_tushare_loader(self) -> object | None: ...
        def _preprocess_data(self, data: pd.DataFrame) -> pd.DataFrame: ...

    @staticmethod
    def _as_dataframe(data: object) -> pd.DataFrame | None:
        return data if isinstance(data, pd.DataFrame) else None

    @staticmethod
    def _as_fund_data(data: object) -> FundDataMap | None:
        if not isinstance(data, Mapping):
            return None
        return {str(key): value for key, value in data.items()}

    def _resolve_fund_data_date_range(
        self,
        start_date: str | datetime | None,
        end_date: str | datetime | None,
    ) -> tuple[str, str]:
        from config.time_window_config import (
            DataTypeCategory,
            TimeWindowType,
            calculate_date_range,
            get_lookback_years,
        )

        end_date_str = _normalize_date_arg(end_date) or datetime.now().strftime("%Y-%m-%d")
        start_date_str = _normalize_date_arg(start_date)
        if start_date_str is not None:
            return start_date_str, end_date_str

        try:
            start_date_str, _ = calculate_date_range(
                window_type=TimeWindowType.DATA_DOWNLOAD,
                data_type=DataTypeCategory.FUND_DATA,
                end_date=end_date_str,
            )
            self.logger.debug("使用配置化时间窗口 %s - %s", start_date_str, end_date_str)
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.warning("时间窗口配置加载失败, 使用默认 %s", e)
            end_dt = datetime.strptime(end_date_str, "%Y-%m-%d")
            years = get_lookback_years("fund_behavior")
            start_dt = end_dt - timedelta(days=years * 365)
            start_date_str = start_dt.strftime("%Y-%m-%d")
        return start_date_str, end_date_str

    def _load_fund_data_from_tushare(
        self,
        *,
        start_date: str,
        end_date: str,
        kwargs: dict[str, object],
    ) -> object | None:
        try:
            tushare_loader = self._create_tushare_loader()
            if not isinstance(tushare_loader, _FundDataLoaderLike):
                self.logger.error("无法创建 Tushare 加载器")
                return None
            return tushare_loader.get_fund_data(
                start_date=start_date.replace("-", ""),
                end_date=end_date.replace("-", ""),
                **kwargs,
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as loader_error:
            self.logger.error("创建Tushare加载器失败 %s", loader_error)
            return None

    def _log_fund_data_summary(self, symbol: str, fund_data_map: Mapping[str, object]) -> bool:
        available_keys = self._get_available_fund_data_keys(fund_data_map)
        if not available_keys:
            self.logger.warning("资金数据为空或格式不正确: %s", symbol)
            return False

        self.logger.info("成功获取资金数据: %s, 包含数据类型: %s", symbol, available_keys)
        for key in available_keys:
            df = fund_data_map[key]
            if isinstance(df, pd.DataFrame) and not df.empty:
                self.logger.info("%s数据: %s行 %s列", key, len(df), len(df.columns))
            else:
                self.logger.info("%s数据: 空数据框", key)
        return True

    def load_fund_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame | None:
        """加载资金数据（向后兼容：返回 DataFrame）
        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            资金数据 DataFrame，失败时返回 None

        """
        try:
            data = self._load_from_source(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                data_type="fund",
            )
            data_frame = self._as_dataframe(data)
            if data_frame is None or data_frame.empty:
                # 兼容旧逻辑：当 _load_from_source 不可用/不可返回 DataFrame 时回退
                from zinfra.persistence.unified_data_manager import (
                    FundDataLoader as LegacyFundDataLoader,
                )

                loader = LegacyFundDataLoader(cast("UnifiedDataManager", self))
                data_frame = loader.load_data(symbol=symbol, start_date=start_date, end_date=end_date)
            if data_frame is None or data_frame.empty:
                return None
            return data_frame

        except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("加载资金数据失败 %s: %s", symbol, e)
            return None

    def get_fund_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        **kwargs: object,
    ) -> FundDataMap | None:
        """获取资金数据（融资融券、大宗交易、大单净流入、北向资金等）
        Args:
            symbol: 股票代码
            start_date: 开始日期, 默认为当前日期往前推3年
            end_date: 结束日期, 默认为当前日期
            source: 数据, 默认使用配置的源
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新缓存
            **kwargs: 其他参数

        Returns:
            资金数据字典, 包含各类型资金数据, 失败时返回None

        """
        try:
            start_date_str, end_date_str = self._resolve_fund_data_date_range(
                start_date,
                end_date,
            )

            cache_key = f"fund_data_{symbol}_{start_date_str}_{end_date_str}_{source or 'default'}"

            if use_cache and not force_refresh:
                cached_data = self._get_cache(cache_key)
                if cached_data is not None:
                    self.logger.debug("从缓存获取资金数据 %s", symbol)
                    return self._as_fund_data(cached_data)

            fund_data = self._load_fund_data_from_tushare(
                start_date=start_date_str,
                end_date=end_date_str,
                kwargs=kwargs,
            )
            if fund_data is None:
                self.logger.warning("未能获取资金数据: %s", symbol)
                return None

            fund_data_map = self._as_fund_data(fund_data)
            if fund_data_map is None or not self._log_fund_data_summary(symbol, fund_data_map):
                return None

            if use_cache:
                self._set_cache(cache_key, fund_data_map)

            return fund_data_map

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取资金数据失败 %s: %s", symbol, e)
            return None

    def _get_available_fund_data_keys(self, fund_data: Mapping[str, object]) -> list[str]:
        available_keys: list[str] = []
        for key in _FUND_DATA_EXPECTED_KEYS:
            df = fund_data.get(key)
            if df is None:
                continue
            if isinstance(df, pd.DataFrame) and not getattr(df, "empty", True):
                available_keys.append(key)
        return available_keys

    def get_fund_data_batch(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        **kwargs: object,
    ) -> FundDataBatch:
        """批量获取资金数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期, 默认为当前日期往前推3年
            end_date: 结束日期, 默认为当前日期
            source: 数据, 默认使用配置的源
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新缓存
            **kwargs: 其他参数

        Returns:
            资金数据字典, 键为股票代码, 值为对应的资金数据

        """
        results: FundDataBatch = {}

        for symbol in symbols:
            try:
                fund_data = self.get_fund_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    source=source,
                    use_cache=use_cache,
                    force_refresh=force_refresh,
                    **kwargs,
                )
                results[symbol] = fund_data

            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                self.logger.error("批量获取资金数据失败 %s: %s", symbol, e)
                results[symbol] = None

        return results

    def load_fund_pool_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        data_types: list[str] | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        max_workers: int = 4,
        **kwargs: object,
    ) -> FundDataBatch:
        """批量加载资金池数据（统一接口风格）
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            data_types: 要加载的数据类型列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新
            max_workers: 最大并行工作线程数
            **kwargs: 其他参数

        Returns:
            资金数据字典, 键为股票代码, 值为对应的资金数据字典

        """
        results: FundDataBatch = {}

        # 目前使用串行处理, 未来可以考虑并行处理
        for symbol in symbols:
            try:
                get_fund_data = cast(Callable[..., FundDataMap | None], self.get_fund_data)
                fund_data = get_fund_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    use_cache=use_cache,
                    force_refresh=force_refresh,
                    **kwargs,
                )

                if fund_data is not None and data_types is not None:
                    filtered = {k: v for k, v in fund_data.items() if k in data_types}
                    fund_data = filtered or None
                results[symbol] = fund_data

            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                self.logger.error("批量加载资金数据失败 %s: %s", symbol, e)
                results[symbol] = None

        return results

    def load_index_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        indicator_configs: JsonRows | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> pd.DataFrame | None:
        """加载指数数据

        Args:
            symbol: 指数代码
            start_date: 开始日期
            end_date: 结束日期
            with_indicators: 是否包含技术指标
            indicator_configs: 指标配置列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新

        Returns:
            指数数据DataFrame，若无数据则返回None

        """
        try:
            data = None

            try:
                from zinfra.persistence.unified_data_manager import (
                    IndexDataLoader as LegacyIndexDataLoader,
                )

                loader = (
                    LegacyIndexDataLoader(self.data_loader)
                    if self.data_loader is not None
                    else LegacyIndexDataLoader(None)
                )
                data = loader.load_data(symbol=symbol, start_date=start_date, end_date=end_date)
            except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
                data = None

            data_frame = self._as_dataframe(data)
            if data_frame is None or data_frame.empty:
                data = self._load_from_source(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    data_type="index",
                )
                data_frame = self._as_dataframe(data)

            if data_frame is None or data_frame.empty:
                self.logger.warning("指数数据为空, 跳过保存: %s", symbol)
                return None

            # 数据预处理
            preprocessed = self._preprocess_data(data_frame)
            data_frame = preprocessed if isinstance(preprocessed, pd.DataFrame) else data_frame

            # 添加技术指标
            if with_indicators:
                if indicator_configs:
                    # 使用指定的指标配置
                    data_frame = self.technical_indicators.calculate_indicators(
                        data_frame,
                        indicator_configs,
                        symbol,
                        use_cache and not force_refresh,
                    )
                else:
                    # 添加基础指标
                    data_frame = self.technical_indicators.add_basic_indicators(data_frame)

            return data_frame

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("加载指数数据失败 %s: %s", symbol, e)
            return None

    def load_index_pool_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        indicator_configs: JsonRows | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        max_workers: int = 4,
    ) -> dict[str, pd.DataFrame]:
        """批量加载指数池数据
        Args:
            symbols: 指数代码列表
            start_date: 开始日期
            end_date: 结束日期
            with_indicators: 是否包含技术指标
            indicator_configs: 指标配置列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新
            max_workers: 最大并行工作线程数

        Returns:
            {symbol: DataFrame} 字典

        """
        results = {}
        for symbol in symbols:
            data = self.load_index_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                with_indicators=with_indicators,
                indicator_configs=indicator_configs,
                use_cache=use_cache,
                force_refresh=force_refresh,
            )
            if data is not None:
                results[symbol] = data
        return results

    def save_data(
        self,
        data: pd.DataFrame,
        symbol: str,
        data_type: str = "stock",
        format: str = "parquet",
        **kwargs: object,
    ) -> bool:
        """保存数据到文件
        Args:
            data: 要保存的数据
            symbol: 股票代码
            data_type: 数据类型
            format: 保存格式
            **kwargs: 其他参数

        Returns:
            是否保存成功

        """
        try:
            # 构建保存路径
            save_dir = os.path.join(self.base_path, data_type)
            os.makedirs(save_dir, exist_ok=True)

            if format == "parquet":
                file_path = os.path.join(save_dir, f"{symbol}.parquet")
                to_parquet = cast(Callable[..., object], data.to_parquet)
                to_parquet(file_path, **kwargs)
            elif format == "csv":
                file_path = os.path.join(save_dir, f"{symbol}.csv")
                to_csv = cast(Callable[..., object], data.to_csv)
                to_csv(file_path, **kwargs)
            else:
                raise ValueError(f"不支持的保存格式: {format}")

            self.logger.info("数据保存成功: %s", file_path)
            return True

        except (OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("保存数据失败 %s: %s", symbol, e)
            return False

    def export_to_csv(self, data: pd.DataFrame, file_path: str, **kwargs: object) -> bool:
        """导出数据到 CSV（兼容测试口径）"""
        try:
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            to_csv = cast(Callable[..., object], data.to_csv)
            to_csv(file_path, index=False, **kwargs)
            return True
        except (OSError, UnicodeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("导出 CSV 失败 %s: %s", file_path, e)
            return False

    def import_from_csv(self, file_path: str, **kwargs: object) -> pd.DataFrame:
        """从 CSV 导入数据（兼容测试口径）"""
        try:
            read_csv = cast(Callable[..., pd.DataFrame], pd.read_csv)
            return read_csv(file_path, **kwargs)
        except (OSError, UnicodeDecodeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("导入 CSV 失败 %s: %s", file_path, e)
            return pd.DataFrame()

    # ==================== THS Sector (同花顺板块，SSOT) ====================

    @staticmethod
    def _normalize_yyyymmdd(value: str | None) -> str | None:
        if value is None:
            return None
        s = str(value).strip()
        if not s:
            return None
        # Allow YYYY-MM-DD
        if len(s) == 10 and s[4] == "-" and s[7] == "-":
            return s.replace("-", "")
        # Allow YYYYMMDD
        if len(s) == 8 and s.isdigit():
            return s
        return None

    @staticmethod
    def _pick_global_versioned_file(dir_path: Path, *, prefix: str, date_upper: str | None = None) -> Path | None:
        """Pick latest prefix_YYYYMMDD.csv within optional date_upper (inclusive)."""
        return resolve_global_versioned_file(
            dir_path,
            prefix=prefix,
            date_upper=date_upper,
        )

    def load_sector_index(self, date: str | None = None) -> pd.DataFrame:
        """Load the latest THS sector index snapshot at or before date, if supplied."""
        upper = self._normalize_yyyymmdd(date)
        if date is not None:
            if upper is None:
                return pd.DataFrame()
            try:
                datetime.strptime(upper, "%Y%m%d")
            except ValueError:
                return pd.DataFrame()
        from config.path_manager import PathManager
        from share.contracts.unified_storage_layout import get_raw_subdir
        from share.types import DataType

        pm = PathManager()
        raw_root = pm.get_data_dir("raw")
        subdir = get_raw_subdir(DataType.THS_INDEX)
        dir_path = raw_root / subdir
        fp = self._pick_global_versioned_file(dir_path, prefix=DataType.THS_INDEX.value, date_upper=upper)
        if fp is None:
            return pd.DataFrame()
        try:
            return pd.read_csv(fp)
        except (OSError, UnicodeDecodeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("load_sector_index failed: %s: %s", fp, e)
            return pd.DataFrame()

    def load_sector_member(self, date: str | None = None) -> pd.DataFrame:
        """Load THS sector member snapshot (ths_member, global_versioned).

        date: optional YYYYMMDD or YYYY-MM-DD; selects the latest snapshot whose version <= date.
        """
        from config.path_manager import PathManager
        from share.contracts.unified_storage_layout import get_raw_subdir
        from share.types import DataType

        pm = PathManager()
        raw_root = pm.get_data_dir("raw")
        subdir = get_raw_subdir(DataType.THS_MEMBER)
        dir_path = raw_root / subdir
        upper = self._normalize_yyyymmdd(date)
        fp = self._pick_global_versioned_file(dir_path, prefix=DataType.THS_MEMBER.value, date_upper=upper)
        if fp is None:
            return pd.DataFrame()
        try:
            return pd.read_csv(fp)
        except (OSError, UnicodeDecodeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("load_sector_member failed: %s: %s", fp, e)
            return pd.DataFrame()

    def get_sector_member_snapshot_dates(self) -> list[str]:
        """Return available local THS member snapshot dates (ascending)."""
        from config.path_manager import PathManager
        from share.contracts.unified_storage_layout import get_raw_subdir
        from share.types import DataType

        pm = PathManager()
        raw_root = pm.get_data_dir("raw")
        subdir = get_raw_subdir(DataType.THS_MEMBER)
        dir_path = raw_root / subdir
        if not dir_path.exists():
            return []

        dates: list[str] = []
        prefix = f"{DataType.THS_MEMBER.value}_"
        suffix = ".csv"
        for p in sorted(dir_path.iterdir()):
            if not p.is_file():
                continue
            name = p.name
            if not name.startswith(prefix) or not name.endswith(suffix):
                continue
            day = name[len(prefix) : -len(suffix)]
            if len(day) == 8 and day.isdigit():
                dates.append(day)
        return sorted(set(dates))

    def load_sector_member_earliest(self) -> pd.DataFrame:
        """Load earliest local THS sector member snapshot."""
        dates = self.get_sector_member_snapshot_dates()
        if not dates:
            return pd.DataFrame()
        return self.load_sector_member(date=str(dates[0]))

    def load_sector_daily(
        self,
        *,
        ts_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """Load THS sector daily snapshots (ths_daily, date_based).

        - start_date/end_date: YYYYMMDD or YYYY-MM-DD; inclusive.
        - If start/end omitted, returns empty DF (caller must be explicit to avoid accidental large scans).
        """
        from config.path_manager import PathManager
        from share.contracts.unified_storage_layout import get_raw_subdir
        from share.types import DataType

        s = self._normalize_yyyymmdd(start_date)
        e = self._normalize_yyyymmdd(end_date)
        if not s or not e:
            return pd.DataFrame()
        if s > e:
            return pd.DataFrame()

        pm = PathManager()
        raw_root = pm.get_data_dir("raw")
        subdir = get_raw_subdir(DataType.THS_DAILY)
        dir_path = raw_root / subdir
        if not dir_path.exists():
            return pd.DataFrame()

        parts: list[pd.DataFrame] = []
        # Iterate only existing files, avoid generating trading calendar here.
        for p in sorted(dir_path.iterdir()):
            if not p.is_file():
                continue
            name = p.name
            if not name.endswith("_ths_daily.csv"):
                continue
            day = name[:8]
            if len(day) != 8 or not day.isdigit():
                continue
            if day < s or day > e:
                continue
            try:
                df = pd.read_csv(p)
                if isinstance(df, pd.DataFrame) and not df.empty:
                    parts.append(df)
            except (OSError, UnicodeDecodeError, TypeError, ValueError, AttributeError) as exc:
                self.logger.warning("load_sector_daily skip unreadable file: %s: %s", p, exc)
                continue

        if not parts:
            return pd.DataFrame()
        out = pd.concat(parts, ignore_index=True)
        if ts_code and "ts_code" in out.columns:
            out = out[out["ts_code"] == ts_code]
        return out.reset_index(drop=True)

    def _load_sector_date_based_snapshots(
        self,
        *,
        data_type: DataType,
        suffix: str,
        ts_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        from config.path_manager import PathManager
        from share.contracts.unified_storage_layout import get_raw_subdir

        s = self._normalize_yyyymmdd(start_date)
        e = self._normalize_yyyymmdd(end_date)
        if not s or not e:
            return pd.DataFrame()
        if s > e:
            return pd.DataFrame()

        pm = PathManager()
        raw_root = pm.get_data_dir("raw")
        subdir = get_raw_subdir(data_type)
        dir_path = raw_root / subdir
        if not dir_path.exists():
            return pd.DataFrame()

        parts: list[pd.DataFrame] = []
        expected_tail = f"_{suffix}.csv"
        for p in sorted(dir_path.iterdir()):
            if not p.is_file():
                continue
            name = p.name
            if not name.endswith(expected_tail):
                continue
            day = name[:8]
            if len(day) != 8 or not day.isdigit():
                continue
            if day < s or day > e:
                continue
            try:
                df = pd.read_csv(p)
                if isinstance(df, pd.DataFrame) and not df.empty:
                    parts.append(df)
            except (OSError, UnicodeDecodeError, TypeError, ValueError, AttributeError) as exc:
                self.logger.warning(
                    "_load_sector_date_based_snapshots skip unreadable file: %s: %s",
                    p,
                    exc,
                )
                continue

        if not parts:
            return pd.DataFrame()
        out = pd.concat(parts, ignore_index=True)
        if ts_code and "ts_code" in out.columns:
            out = out[out["ts_code"] == ts_code]
        return out.reset_index(drop=True)

    def load_sector_moneyflow_ind(
        self,
        *,
        ts_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """Load THS industry sector moneyflow snapshots (moneyflow_ind_ths, date_based)."""
        from share.types import DataType

        return self._load_sector_date_based_snapshots(
            data_type=DataType.MONEYFLOW_IND_THS,
            suffix="moneyflow_ind_ths",
            ts_code=ts_code,
            start_date=start_date,
            end_date=end_date,
        )

    def load_sector_moneyflow_cnt(
        self,
        *,
        ts_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """Load THS concept sector moneyflow snapshots (moneyflow_cnt_ths, date_based)."""
        from share.types import DataType

        return self._load_sector_date_based_snapshots(
            data_type=DataType.MONEYFLOW_CNT_THS,
            suffix="moneyflow_cnt_ths",
            ts_code=ts_code,
            start_date=start_date,
            end_date=end_date,
        )

    def get_stock_sectors(self, con_code: str, date: str | None = None) -> list[str]:
        """Reverse lookup: for a stock code (e.g., 000001.SZ), return sector ts_codes."""
        if not str(con_code or "").strip():
            return []
        df = self.load_sector_member(date)
        if df.empty or "con_code" not in df.columns or "ts_code" not in df.columns:
            return []
        try:
            sub = df[df["con_code"].astype(str) == str(con_code)]
            codes = [str(x).strip() for x in sub["ts_code"].tolist() if str(x).strip()]
            # Stable order for callers/tests.
            return sorted(set(codes))
        except (KeyError, TypeError, ValueError, AttributeError):
            return []
