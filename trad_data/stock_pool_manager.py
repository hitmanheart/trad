import json
import os
import threading
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol, TypedDict, runtime_checkable

import pandas as pd
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from trad_data.loader.data_loader import DataLoader
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class StockPoolErrorStatus(TypedDict):
    has_error: bool
    last_error: str | None
    last_error_time: str | None
    error_count: int
    consecutive_error_days: int
    last_success_time: str | None
    status_level: str


class StockPoolRetryStatus(TypedDict):
    auto_retry_enabled: bool
    retry_scheduler_running: bool
    daily_retry_count: int
    max_daily_retries: int
    retry_interval_minutes: int
    last_retry_date: str | None
    should_retry: bool


class StockPoolFallbackStatus(TypedDict):
    fallback_usage_days: int
    last_fallback_date: str | None
    cached_data_count: int
    cached_dates: list[str]
    retention_days: int
    alert_level: str


@runtime_checkable
class _StockPoolCache(Protocol):
    def get(self, key: str, default: object | None = None) -> object | None: ...

    def set(self, key: str, value: object, ttl: int | None = None) -> None: ...


def _as_object_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _int_or_default(value: object, default: int = 0) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        return int(value)
    raise TypeError(f"cannot convert {type(value).__name__} to int")


def _float_or_default(value: object, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        return float(value)
    raise TypeError(f"cannot convert {type(value).__name__} to float")


def _numeric_or_none(value: object) -> float | None:
    if value is None:
        return None
    numeric = pd.to_numeric([value], errors="coerce")
    result = numeric[0]
    try:
        if pd.isna(result):
            return None
        return float(result)
    except (TypeError, ValueError):
        return None


def resolve_structure_intent_window(
    *,
    root: Path,
    trade_date: str,
    require_dated_history: bool = False,
) -> tuple[Path | None, JsonDict | None]:
    """Resolve the same structure-intent file and window used by the stock pool.

    Strict replay callers may require an immutable report whose filename is
    dated with the requested trade date.  Live callers retain the historical
    fallback behavior when that exact report is not available.
    """
    if not root.exists():
        return None, None
    candidate_paths: list[Path] = []
    history_dir = root / "structure_intent_report_history"
    dated_history: list[Path] = []
    other_history: list[Path] = []
    if history_dir.exists():
        # Historical replay must prefer the immutable, date-stamped report.
        # `report_last` is a mutable live pointer and may later be regenerated
        # with a different set of windows.
        dated_history = sorted(
            history_dir.glob(f"{str(trade_date or '').strip()}_*.json"),
            reverse=True,
        )
        other_history = sorted(
            (
                path
                for path in history_dir.glob("*.json")
                if path not in set(dated_history)
            ),
            reverse=True,
        )
    candidate_paths.extend(dated_history)
    if not require_dated_history:
        candidate_paths.extend(other_history)
        report_last = root / "structure_intent_report_last.json"
        if report_last.exists():
            candidate_paths.append(report_last)

    target_trade_date = str(trade_date or "").strip()
    for path in candidate_paths:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS:
            continue
        results = _as_object_dict(payload.get("results")) if isinstance(payload, dict) else {}
        windows = results.get("windows")
        if not isinstance(windows, list):
            continue
        for window in windows:
            if not isinstance(window, dict):
                continue
            window_payload = _as_object_dict(window)
            if (
                str(window_payload.get("status") or "") == "ready"
                and str(window_payload.get("trade_date") or "")
                == target_trade_date
            ):
                return path, window_payload
    return None, None


class StockPoolManager(UnifiedBaseManager):
    """股票池管理器，负责筛选非垃圾股并维护股票池
    继承BaseManager以统一配置管理和初始化模式
    """

    def __init__(
        self,
        config_manager: object | None = None,
        data_cache: object | None = None,
    ) -> None:
        """初始化股票池管理器"""
        super().__init__(name="StockPoolManager", config=_as_object_dict(config_manager))
        # data_cache将在_initialize中使用
        self._init_data_cache = data_cache

    def _initialize_impl(self) -> None:
        """UnifiedBaseManager要求的初始化实现"""
        # 调用原有的初始化逻辑
        self._initialize()

    def _start_impl(self) -> None:
        """UnifiedBaseManager要求的启动实现"""
        # StockPoolManager 不需要特殊的启动逻辑
        pass

    def _stop_impl(self) -> None:
        """UnifiedBaseManager要求的停止实现"""
        # 停止自动重试调度器（仅在已初始化时）
        if hasattr(self, "_retry_lock"):
            self.stop_auto_retry()

    def _initialize(self, data_cache: object | None = None, **kwargs: object) -> None:
        """股票池管理器特定的初始化逻辑

        Args:
            data_cache: 数据缓存实例
            **kwargs: 其他初始化参数

        """
        # 保持向后兼容的属性名（使用父类的_config）
        self.cm = self._config
        # 使用__init__中传入的data_cache或参数中的data_cache
        self.data_cache = data_cache or getattr(self, "_init_data_cache", None)
        # 只在data_loader未设置时才初始化为None（保留工厂注入的DataLoader）
        if not hasattr(self, "data_loader") or self.data_loader is None:
            self.data_loader: DataLoader | None = None

        # 获取股票池特定配置，如果不存在则使用默认值
        stock_pool_config = self._config.get(
            "stock_pool",
            {
                # 垃圾股筛选参数
                "st_threshold": True,  # 排除ST/*ST股票
                "loss_threshold": 2,  # 排除连续亏损年数
                "float_cap_threshold": 12,  # 流通市值阈值(亿)
                "avg_volume_threshold": 5000,  # 日均成交额阈值(万元)
                "price_threshold": 1,  # 股价阈值(元)
                "delisting_risk": True,  # 排除有退市风险的股票
                # 股票池更新频率(天)
                "update_frequency": 30,
            },
        )

        # 更新配置以包含股票池配置
        self.update_config({"stock_pool": stock_pool_config})

        # 初始化数据缓存（统一配置）
        self.cache: _StockPoolCache | None
        if isinstance(self.data_cache, _StockPoolCache):
            self.cache = self.data_cache
        else:
            from trad_data.data_cache import get_data_cache

            # 使用父类的config属性
            full_config = self.config if self._config else {}
            self.cache = get_data_cache(config=full_config)

        # 单一 Universe：只维护一个过滤后的股票池；缺字段则跳过并在报告/元数据中可观测。
        self.stock_pool = pd.DataFrame()
        self.last_update_date: str | None = None

        # 本地派生特征缓存（full 模式使用：避免每次重复读多个 CSV）
        # key: as_of_yyyymmdd -> features df
        self._local_market_features_cache: dict[str, pd.DataFrame] = {}

        # 错误状态管理
        self._last_error: str | None = None
        self._last_error_time: datetime | None = None
        self._error_count = 0
        self._consecutive_error_days = 0
        self._last_success_time: datetime | None = None

        # 重试机制相关
        self._retry_scheduler: BackgroundScheduler | None = None
        self._retry_lock = threading.Lock()
        self._daily_retry_count = 0
        self._last_retry_date: date | None = None
        self._max_daily_retries = 3
        self._retry_interval_minutes = 60
        self._auto_retry_enabled = True

        # 历史数据缓存策略相关
        self._fallback_data_cache: dict[str, pd.DataFrame] = {}  # 历史数据缓存
        self._fallback_usage_days = 0  # 连续使用历史数据的天数
        self._last_fallback_date: date | None = None  # 最后一次使用历史数据的日期
        self._fallback_data_retention_days = 30  # 历史数据保留天数

        # 启动自动重试机制
        if self._auto_retry_enabled:
            self.start_auto_retry()

    def _get_default_config(self) -> JsonDict:
        """获取股票池管理器的默认配置

        Returns:
            默认配置字典

        """
        return {
            "stock_pool": {
                # 垃圾股筛选参数
                "st_threshold": True,  # 排除ST/*ST股票
                "loss_threshold": 2,  # 排除连续亏损年数
                "float_cap_threshold": 12,  # 流通市值阈值(亿)
                "avg_volume_threshold": 5000,  # 日均成交额阈值(万元)
                "price_threshold": 1,  # 股价阈值(元)
                "delisting_risk": True,  # 排除有退市风险的股票
                # 股票池更新频率(天)
                "update_frequency": 30,
            },
            "data_cache": {
                "enabled": True,
                "ttl": 3600,  # 缓存过期时间(秒)
            },
            "retry": {
                "max_daily_retries": 3,
                "retry_interval_minutes": 60,
                "auto_retry_enabled": True,
            },
            "fallback": {
                "data_retention_days": 30,
                "max_fallback_usage_days": 7,
            },
        }

    def __del__(self) -> None:
        """析构函数，确保调度器正确关闭"""
        try:
            self.stop_auto_retry()
        except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.warning("析构时发生异常: %s", e)  # 记录析构时的异常

    def set_data_loader(self, data_loader: "DataLoader") -> None:
        """注入 DataLoader 实例
        :param data_loader: DataLoader实例
        """
        self.data_loader = data_loader

    def get_all_stocks(self, *, as_of_date: str | None = None) -> pd.DataFrame:
        """获取所有A股股票基本信息
        优先使用DataLoader，失败时尝试LocalLoader作为备用方案
        当天3次失败后自动使用历史数据
        :return: 股票基本信息DataFrame
        """
        # 允许被“直接构造后调用”使用：确保初始化逻辑已执行，避免访问未初始化的重试/缓存字段。
        if not getattr(self, "_initialized", False):
            self.initialize()

        self.logger.info("🔍 [StockPoolManager] get_all_stocks() 被调用")

        if as_of_date:
            from share.utils.stock_basic_snapshot import load_latest_stock_basic_snapshot

            as_of_yyyymmdd = "".join(ch for ch in str(as_of_date) if ch.isdigit())[:8]
            historical, diagnostics = load_latest_stock_basic_snapshot(
                as_of_yyyymmdd=as_of_yyyymmdd,
            )
            if historical.empty:
                self.logger.warning(
                    "历史 StockPool 缺少不晚于 %s 的 stock_basic 快照，拒绝使用未来资料: %s",
                    str(as_of_date),
                    diagnostics,
                )
                return pd.DataFrame()
            historical = historical.copy()
            if "symbol" not in historical.columns and "ts_code" in historical.columns:
                historical["symbol"] = historical["ts_code"].astype(str)
            self.logger.info(
                "历史 StockPool 使用点时 stock_basic=%s（as_of=%s，%s 只）",
                diagnostics.get("snapshot_yyyymmdd"),
                str(as_of_date),
                len(historical),
            )
            return historical

        # 离线优先：本地已有 stock_basic 落盘时，优先使用 LocalLoader，避免业务模块
        # 隐式触发外部请求。
        try:
            from trad_data.sources.local.local_loader import LocalLoader

            local_loader = LocalLoader()
            stock_basic_local = local_loader.get_stock_basic()
            if (
                stock_basic_local is not None
                and isinstance(stock_basic_local, pd.DataFrame)
                and not stock_basic_local.empty
            ):
                self.logger.info("优先使用本地 stock_basic（LocalLoader），%s 只", len(stock_basic_local))
                self._cache_current_data(stock_basic_local)
                self._record_success(is_fallback=True)
                return stock_basic_local
        except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS:
            # 本地读取失败不阻断：继续走既有 data_loader 逻辑
            pass

        # 检查是否应该直接使用历史数据（当天已达到最大重试次数）
        if self._should_use_fallback_data():
            self.logger.info("🔍 [StockPoolManager] 使用历史数据（达到最大重试次数）")
            return self._get_fallback_data()

        self.logger.info("🔍 [StockPoolManager] data_loader 状态: %s", self.data_loader is not None)
        if not self.data_loader:
            error_msg = "DataLoader未初始化，无法获取股票基本信息"
            self.logger.error(error_msg)
            self.logger.info("🔍 [StockPoolManager] 调用 _try_local_fallback()")
            self._record_error(error_msg)
            return self._try_local_fallback()

        try:
            self.logger.info("🔍 [StockPoolManager] 使用 DataLoader 获取股票基本信息")
            self.logger.info("获取所有A股股票基本信息")
            stock_basic = self.data_loader.get_stock_basic()
            stock_basic_empty = (
                stock_basic.empty if isinstance(stock_basic, pd.DataFrame) else "N/A"
            )
            self.logger.info(
                "🔍 [StockPoolManager] DataLoader 返回结果: %s, empty=%s",
                stock_basic is not None,
                stock_basic_empty,
            )

            # 检查返回结果是否有效
            if not isinstance(stock_basic, pd.DataFrame) or stock_basic.empty:
                error_msg = "DataLoader返回空数据"
                self.logger.warning("%s，尝试使用本地文件备用方案", error_msg)
                self.logger.info(
                    "🔍 [StockPoolManager] DataLoader 失败，调用 _try_local_fallback()"
                )
                self._record_error(error_msg)
                return self._try_local_fallback()

            # 成功获取数据，缓存当前数据并记录成功状态
            self.logger.info(
                "🔍 [StockPoolManager] DataLoader 成功，返回 %s 只股票",
                len(stock_basic),
            )
            self._cache_current_data(stock_basic)
            self._record_success()
            return stock_basic
        except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            error_msg = f"获取股票基本信息失败: {e}"
            self.logger.error("%s，尝试使用本地文件备用方案", error_msg)
            self.logger.info(
                "🔍 [StockPoolManager] DataLoader 异常: %s，调用 _try_local_fallback()",
                e,
            )
            self._record_error(error_msg)
            return self._try_local_fallback()

    def _try_local_fallback(self) -> pd.DataFrame:
        """尝试使用LocalLoader作为备用方案获取股票基本信息
        如果本地方案也失败，则尝试使用历史数据
        :return: 股票基本信息DataFrame
        """
        self.logger.info("🔍 [StockPoolManager] _try_local_fallback() 被调用")
        try:
            from trad_data.sources.local.local_loader import LocalLoader

            self.logger.info("🔍 [StockPoolManager] 导入 LocalLoader 成功")
            self.logger.info("尝试使用LocalLoader获取股票基本信息")
            local_loader = LocalLoader()
            self.logger.info("🔍 [StockPoolManager] LocalLoader 实例创建成功: %s", local_loader)

            stock_basic = local_loader.get_stock_basic()
            self.logger.info(
                "🔍 [StockPoolManager] LocalLoader 返回结果: %s, empty=%s",
                stock_basic is not None,
                stock_basic.empty if stock_basic is not None else "N/A",
            )

            if stock_basic is not None and not stock_basic.empty:
                self.logger.info("LocalLoader成功获取%s只股票信息", len(stock_basic))
                # 备用方案成功，缓存数据并记录为部分成功
                self._cache_current_data(stock_basic)
                self._record_success(is_fallback=True)
                return stock_basic
            error_msg = "LocalLoader也无法获取股票基本信息"
            self.logger.warning(error_msg)
            self._record_error(error_msg)
            # 尝试使用历史数据作为最后的降级方案
            self.logger.info("🔍 [StockPoolManager] LocalLoader 失败，调用 _get_fallback_data()")
            return self._get_fallback_data()

        except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            error_msg = f"LocalLoader备用方案失败: {e}"
            self.logger.error(error_msg)
            self.logger.error("🔍 [StockPoolManager] LocalLoader 异常: %s", e)
            import traceback

            self.logger.error("🔍 [StockPoolManager] 异常堆栈:\n%s", traceback.format_exc())
            self._record_error(error_msg)
            # 尝试使用历史数据作为最后的降级方案
            self.logger.info("🔍 [StockPoolManager] 调用 _get_fallback_data()")
            return self._get_fallback_data()

    def _is_test_env(self) -> bool:
        return bool(os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("UNITTEST_RUNNING"))

    def _persist_last_built_stock_pool_meta(
        self,
        *,
        stock_pool: pd.DataFrame,
        filter_report: JsonRows | None = None,
    ) -> None:
        # 运行态事实（runtime_data），供 Web 只读展示；不改变 unified/raw 的 SSOT。
        # 约束：pytest 环境跳过，避免污染宿主机挂载目录。
        if self._is_test_env():
            return

        try:
            runtime_dir = Path("runtime_data")
            runtime_dir.mkdir(parents=True, exist_ok=True)

            meta_path = runtime_dir / "stock_pool_last.json"

            stock_pool_cfg = _as_object_dict(self._config.get("stock_pool"))
            cfg_keys = [
                "st_threshold",
                "loss_threshold",
                "float_cap_threshold",
                "avg_volume_threshold",
                "price_threshold",
                "delisting_risk",
                "update_frequency",
            ]
            cfg_view = {k: stock_pool_cfg.get(k) for k in cfg_keys if k in stock_pool_cfg}

            meta: JsonDict = {
                "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "stock_count": int(len(stock_pool)) if isinstance(stock_pool, pd.DataFrame) else 0,
                "config": cfg_view,
            }

            if filter_report:
                removed_counts: dict[str, int] = {}
                skipped: dict[str, str] = {}
                for step in filter_report:
                    step_name = str(step.get("step") or "")
                    if not step_name:
                        continue
                    if bool(step.get("executed")):
                        removed_counts[step_name] = _int_or_default(step.get("removed_count"))
                    elif bool(step.get("enabled")) and str(step.get("skip_reason") or ""):
                        skipped[step_name] = str(step.get("skip_reason") or "")

                if removed_counts:
                    meta["filter_removed_counts"] = removed_counts
                if skipped:
                    meta["filter_skipped"] = skipped

                for step in filter_report:
                    if str(step.get("step") or "") == "local_market_features":
                        details = step.get("details") or {}
                        if isinstance(details, dict) and details.get("coverage_ratio"):
                            meta["local_feature_coverage_ratio"] = details.get("coverage_ratio")
                        break

            latest_daily = self._pick_latest_snapshot_file(
                directory=self._get_unified_stock_daily_dir(),
                suffix="stock_daily",
            )
            if latest_daily is not None:
                meta["local_stock_daily_snapshot_yyyymmdd"] = latest_daily[0]

            latest_sc = self._pick_latest_snapshot_file(
                directory=self._get_unified_share_capital_daily_dir(),
                suffix="share_capital",
            )
            if latest_sc is not None:
                meta["local_share_capital_snapshot_yyyymmdd"] = latest_sc[0]

            payload = json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
            tmp = meta_path.with_suffix(meta_path.suffix + ".tmp")
            tmp.write_text(payload, encoding="utf-8", newline="\n")
            tmp.replace(meta_path)
        except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS as exc:
            try:
                self.logger.warning("写入股票池元数据失败（将忽略）: %s", exc)
            except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS:
                pass

    def _get_unified_stock_daily_dir(self) -> Path:
        return Path("trad_data") / "unified" / "raw" / "stock" / "stock_daily" / "daily"

    def _get_unified_share_capital_daily_dir(self) -> Path:
        return Path("trad_data") / "unified" / "raw" / "stock" / "share_capital" / "daily"

    def _get_structure_intent_fullscope_dir(self) -> Path:
        return Path("runtime_data") / "tmp" / "structure_intent_fullscope"

    def _load_structure_intent_features_for_trade_date(
        self,
        *,
        trade_date: str,
    ) -> tuple[pd.DataFrame, JsonDict]:
        diag: JsonDict = {
            "trade_date": str(trade_date or ""),
            "status": "missing",
            "source_path": "",
            "symbol_count": 0,
        }
        root = self._get_structure_intent_fullscope_dir()
        path, matched_window = resolve_structure_intent_window(
            root=root,
            trade_date=str(trade_date),
        )
        if path is None or matched_window is None:
            diag["status"] = "trade_date_not_found"
            return pd.DataFrame(), diag

        symbol_readout_map = _as_object_dict(matched_window.get("symbol_readout_map"))
        rows: JsonRows = []
        for symbol, row in symbol_readout_map.items():
            if not isinstance(row, dict):
                continue
            scores = _as_object_dict(row.get("structure_scores"))
            rows.append(
                {
                    "symbol": str(symbol),
                    "structure_pullback_quality": _numeric_or_none(
                        scores.get("pullback_quality")
                    ),
                    "structure_distribution_risk_score": _numeric_or_none(
                        scores.get("distribution_risk_score")
                    ),
                }
            )
        if not rows:
            diag.update(
                {
                    "status": "matched_window_empty",
                    "source_path": str(path).replace("\\", "/"),
                }
            )
            return pd.DataFrame(), diag

        frame = pd.DataFrame(rows)
        frame["symbol"] = frame["symbol"].astype(str)
        diag.update(
            {
                "status": "ok",
                "source_path": str(path).replace("\\", "/"),
                "symbol_count": int(len(frame)),
            }
        )
        return frame, diag

    def _list_snapshot_files(
        self,
        *,
        directory: Path,
        suffix: str,
        end_yyyymmdd: str | None = None,
    ) -> list[Path]:
        if not directory.exists():
            return []
        files: list[Path] = []
        for p in directory.glob(f"*_{suffix}.csv"):
            name = p.name
            if len(name) < 8 or not name[:8].isdigit():
                continue
            ymd = name[:8]
            if end_yyyymmdd is not None and ymd > end_yyyymmdd:
                continue
            files.append(p)
        return sorted(files, key=lambda x: x.name)

    def _pick_latest_snapshot_file(
        self,
        *,
        directory: Path,
        suffix: str,
        end_yyyymmdd: str | None = None,
    ) -> tuple[str, Path] | None:
        files = self._list_snapshot_files(directory=directory, suffix=suffix, end_yyyymmdd=end_yyyymmdd)
        if not files:
            return None
        p = files[-1]
        return p.name[:8], p

    def _compute_local_market_features(
        self,
        *,
        symbols: list[str],
        as_of_yyyymmdd: str | None = None,
        window_trade_days: int = 60,
        return_trade_days: int = 20,
        vol_trade_days: int = 20,
    ) -> pd.DataFrame:
        """从本地 date snapshot（SSOT）派生完整模式所需关键字段。

        字段集合（本地派生）：
        - `avg_amount_60d`：近 60 个交易日成交额均值
        - `close_latest`：最近交易日收盘价
        - `return_20d`：近 20 个交易日收益率
        - `volatility_20d`：近 20 个交易日收益波动率（pct_change std）
        - `float_mv_wan` / `float_mv_billion`：来自 share_capital 最新快照

        设计原则：
        - full 模式默认不再触发逐 symbol 外部请求；
        - 阈值过滤对缺失值采取“未知不剔除”的保守策略，避免数据缺失导致过度收缩。
        """
        if not symbols:
            return pd.DataFrame()

        end = as_of_yyyymmdd
        if end is None:
            latest = self._pick_latest_snapshot_file(
                directory=self._get_unified_stock_daily_dir(),
                suffix="stock_daily",
            )
            end = latest[0] if latest else None

        if end is None:
            return pd.DataFrame()

        is_point_in_time_replay = as_of_yyyymmdd is not None
        if not is_point_in_time_replay:
            cached = self._local_market_features_cache.get(end)
            if cached is not None and not cached.empty:
                # 缓存为“全市场特征”；此处再按 symbols 过滤。
                sym_set = {str(s) for s in symbols}
                return cached[cached["symbol"].astype(str).isin(sym_set)].copy()

        daily_dir = self._get_unified_stock_daily_dir()
        files = self._list_snapshot_files(directory=daily_dir, suffix="stock_daily", end_yyyymmdd=end)
        if not files:
            return pd.DataFrame()
        files = files[-max(1, int(window_trade_days)) :]

        frames: list[pd.DataFrame] = []
        for p in files:
            try:
                df = pd.read_csv(p, usecols=["symbol", "close", "amount"])
            except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS:
                try:
                    df = pd.read_csv(p)
                    keep = [c for c in ["symbol", "close", "amount"] if c in df.columns]
                    df = df.loc[:, keep]
                except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS:
                    continue
            if df is None or df.empty:
                continue
            df = df.copy()
            df["trade_date_yyyymmdd"] = int(p.name[:8])
            frames.append(df)

        if not frames:
            return pd.DataFrame()

        panel = pd.concat(frames, ignore_index=True)
        panel["symbol"] = panel["symbol"].astype(str)
        panel["close"] = pd.to_numeric(panel["close"], errors="coerce")
        panel["amount"] = pd.to_numeric(panel["amount"], errors="coerce")
        panel = panel.sort_values(by=["symbol", "trade_date_yyyymmdd"], kind="mergesort")

        def _calc_one(grp: pd.DataFrame) -> pd.Series:
            close_s = grp["close"].dropna()
            amt_s = grp["amount"]

            close_latest = float(close_s.iloc[-1]) if not close_s.empty else None
            avg_amount_60d = float(amt_s.mean()) if not amt_s.empty else None

            ret_20d = None
            if len(close_s) >= int(return_trade_days) + 1 and close_latest is not None:
                base = close_s.iloc[-(int(return_trade_days) + 1)]
                if base and base == base:
                    ret_20d = float(close_latest / float(base) - 1.0)

            vol_20d = None
            if len(close_s) >= int(vol_trade_days) + 2:
                r = close_s.pct_change().dropna()
                if len(r) >= int(vol_trade_days):
                    vol_20d = float(r.tail(int(vol_trade_days)).std())

            trend_persistence_10d = None
            recent_ret = close_s.pct_change().dropna()
            if len(recent_ret) >= 10:
                trend_persistence_10d = float((recent_ret.tail(10) > 0.0).mean())

            pullback_from_20d_high = None
            if len(close_s) >= 20 and close_latest is not None:
                high_20d = pd.to_numeric(close_s.tail(20), errors="coerce").max()
                if high_20d is not None and high_20d == high_20d and float(high_20d) > 0.0:
                    pullback_from_20d_high = float(close_latest / float(high_20d) - 1.0)

            return pd.Series(
                {
                    "avg_amount_60d": avg_amount_60d,
                    "close_latest": close_latest,
                    "return_20d": ret_20d,
                    "volatility_20d": vol_20d,
                    "trend_persistence_10d": trend_persistence_10d,
                    "pullback_from_20d_high": pullback_from_20d_high,
                }
            )

        try:
            feats = (
                panel.groupby("symbol", sort=False)
                .apply(_calc_one)
                .reset_index()
            )
        except TypeError:
            # pandas<2.2 fallback
            feats = panel.groupby("symbol", sort=False).apply(_calc_one).reset_index()
        feats["symbol"] = feats["symbol"].astype(str)

        # 合并 share_capital 最新快照（float_mv）
        sc_latest = self._pick_latest_snapshot_file(
            directory=self._get_unified_share_capital_daily_dir(),
            suffix="share_capital",
            end_yyyymmdd=end,
        )
        if sc_latest is not None:
            _, sc_path = sc_latest
            try:
                sc = pd.read_csv(sc_path, usecols=["symbol", "float_market_value"])
                sc = sc.copy()
                sc["symbol"] = sc["symbol"].astype(str)
                sc["float_mv_wan"] = pd.to_numeric(sc["float_market_value"], errors="coerce")
                sc["float_mv_billion"] = sc["float_mv_wan"] / 10000.0
                sc = sc.loc[:, ["symbol", "float_mv_wan", "float_mv_billion"]]
                feats = feats.merge(sc, on="symbol", how="left")
            except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS:
                pass

        # 合并正式 stock_behavior 日级派生层，供 candidate_generation / selector 前段直接消费。
        # 这里仅做只读 merge，不触发隐式刷新；缺列时保守跳过并保持已有字段不变。
        try:
            from zservices.data.stock_behavior_runtime import (
                STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
                load_stock_behavior_daily_frame,
            )

            behavior_frame, behavior_diag = load_stock_behavior_daily_frame(trade_date=end)
            if isinstance(behavior_frame, pd.DataFrame) and not behavior_frame.empty:
                behavior = behavior_frame.copy()
                if "symbol" in behavior.columns:
                    behavior["symbol"] = behavior["symbol"].astype(str)
                    keep_cols = [
                        c
                        for c in ("symbol", *STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS)
                        if c in behavior.columns
                    ]
                    behavior = behavior.loc[:, keep_cols]
                    feats = feats.merge(behavior, on="symbol", how="left")
                    self.logger.info(
                        "stock_behavior特征已合并进核心股票池，trade_date=%s, ready=%s, rows=%s",
                        end,
                        behavior_diag.get("ready_ratio"),
                        len(behavior),
                    )
        except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS as exc:
            self.logger.warning("stock_behavior特征合并失败，将继续使用基础股票池字段: %s", exc)

        # 合并 structure_intent fullscope 中已经 formal 化的两个结构字段。
        # 只读消费当前/指定 trade_date 对应 ready window；缺窗口时保守跳过，不阻断股票池主链。
        try:
            trade_date_iso = f"{str(end)[:4]}-{str(end)[4:6]}-{str(end)[6:8]}"
            structure_frame, structure_diag = self._load_structure_intent_features_for_trade_date(
                trade_date=trade_date_iso,
            )
            if isinstance(structure_frame, pd.DataFrame) and not structure_frame.empty:
                feats = feats.merge(structure_frame, on="symbol", how="left")
                self.logger.info(
                    "structure_intent特征已合并进核心股票池，trade_date=%s, status=%s, rows=%s",
                    trade_date_iso,
                    structure_diag.get("status"),
                    len(structure_frame),
                )
            else:
                self.logger.info(
                    "structure_intent特征当前未合并进核心股票池，trade_date=%s, status=%s",
                    trade_date_iso,
                    structure_diag.get("status"),
                )
        except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS as exc:
            self.logger.warning("structure_intent特征合并失败，将继续使用已有股票池字段: %s", exc)

        # 历史 replay 的每日期间池只会由当天四席共享；不把 25+ 个全市场
        # 特征帧长期堆入 manager 缓存。未指定日期的正式日常路径保持原缓存。
        if not is_point_in_time_replay:
            self._local_market_features_cache[end] = feats.copy()

        sym_set = {str(s) for s in symbols}
        return feats[feats["symbol"].astype(str).isin(sym_set)].copy()

    def filter_junk_stocks(
        self,
        stocks: pd.DataFrame,
        *,
        as_of_date: str | None = None,
    ) -> pd.DataFrame:
        # 核心股票池 Universe 的单一实现
        filtered, _ = self.filter_junk_stocks_with_report(stocks, as_of_date=as_of_date)
        return filtered

    def filter_junk_stocks_with_report(
        self,
        stocks: pd.DataFrame,
        *,
        as_of_date: str | None = None,
    ) -> tuple[pd.DataFrame, JsonRows]:
        # 单一 Universe：不再区分轻量/完整模式。
        # 完全离线：不触发外部请求，缺失字段则跳过并在报告中记录原因。
        report: JsonRows = []
        normalized_as_of = "".join(
            ch for ch in str(as_of_date or "") if ch.isdigit()
        )[:8]
        as_of_yyyymmdd: str | None = (
            normalized_as_of if len(normalized_as_of) == 8 else None
        )

        def _add_step(
            *,
            step: str,
            enabled: bool,
            executed: bool,
            before_count: int,
            after_count: int,
            skip_reason: str = "",
            depends_on: list[str] | None = None,
            details: Mapping[str, object] | None = None,
            error: str = "",
        ) -> None:
            report.append(
                {
                    "step": step,
                    "enabled": bool(enabled),
                    "executed": bool(executed),
                    "before_count": int(before_count),
                    "after_count": int(after_count),
                    "removed_count": int(max(0, before_count - after_count)),
                    "skip_reason": str(skip_reason or ""),
                    "depends_on": list(depends_on or []),
                    "details": dict(details or {}),
                    "error": str(error or ""),
                }
            )

        if stocks.empty:
            self.logger.warning("没有股票数据可供筛选")
            _add_step(
                step="input_empty",
                enabled=False,
                executed=False,
                before_count=0,
                after_count=0,
                skip_reason="input stocks is empty",
            )
            return pd.DataFrame(), report

        self.logger.info("开始构建核心股票池（Universe），初始股票数量: %s", len(stocks))
        filtered_stocks = stocks.copy()

        stock_pool_config = _as_object_dict(self._config.get("stock_pool"))

        # 1) ST/*ST
        st_enabled = bool(stock_pool_config.get("st_threshold"))
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details: JsonDict = {}
        if st_enabled:
            executed = True
            if "is_st" in filtered_stocks.columns:
                filtered_stocks = filtered_stocks[filtered_stocks["is_st"] == 0]
            elif "name" in filtered_stocks.columns:
                st_count = filtered_stocks[
                    filtered_stocks["name"].astype(str).str.contains(r"ST|\*ST")
                ].shape[0]
                filtered_stocks = filtered_stocks[
                    ~filtered_stocks["name"].astype(str).str.contains(r"ST|\*ST")
                ]
                details["st_count_by_name"] = int(st_count)
            else:
                executed = False
                skip_reason = "missing both is_st and name"
        else:
            skip_reason = "disabled by config (st_threshold=False)"
        _add_step(
            step="st_filter",
            enabled=st_enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            details=details,
        )

        # 2) 本地派生特征
        enabled = True
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {}
        error = ""
        depends_on = ["local_stock_daily_snapshot", "local_share_capital_snapshot"]
        if filtered_stocks.empty:
            skip_reason = "empty after st_filter"
        elif "symbol" not in filtered_stocks.columns:
            skip_reason = "missing symbol column"
        else:
            try:
                feats = self._compute_local_market_features(
                    symbols=filtered_stocks["symbol"].astype(str).tolist(),
                    as_of_yyyymmdd=as_of_yyyymmdd,
                )
                if feats is None or feats.empty:
                    skip_reason = "local features empty (no snapshots?)"
                else:
                    executed = True
                    filtered_stocks = filtered_stocks.merge(feats, on="symbol", how="left")
                    cols = [
                        "avg_amount_60d",
                        "close_latest",
                        "return_20d",
                        "volatility_20d",
                        "float_mv_billion",
                        "trend_persistence_10d",
                        "pullback_from_20d_high",
                        "structure_pullback_quality",
                        "structure_distribution_risk_score",
                    ]
                    coverage = {}
                    for c in cols:
                        if c in filtered_stocks.columns:
                            coverage[c] = float(filtered_stocks[c].notna().mean())
                    details = {
                        "feature_columns": [c for c in cols if c in filtered_stocks.columns],
                        "coverage_ratio": coverage,
                        "as_of_date": str(as_of_date or ""),
                    }
            except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS as exc:
                error = str(exc)
        _add_step(
            step="local_market_features",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            depends_on=depends_on,
            details=details,
            error=error,
        )

        # 3) 连续亏损（离线跳过）
        loss_threshold = _int_or_default(stock_pool_config.get("loss_threshold"))
        enabled = loss_threshold > 0
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {"loss_threshold_years": int(loss_threshold)}
        depends_on = ["local_financial_reports_snapshot (not_available)"]
        if not enabled:
            skip_reason = "disabled by config (loss_threshold<=0)"
        else:
            skip_reason = "missing local SSOT for financial reports (skip to avoid online requests)"
        _add_step(
            step="loss_filter",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            depends_on=depends_on,
            details=details,
        )

        # 4) 流通市值
        float_cap_threshold = _float_or_default(stock_pool_config.get("float_cap_threshold"))
        enabled = float_cap_threshold > 0
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {"float_cap_threshold_yi": float(float_cap_threshold)}
        depends_on = ["local_share_capital_snapshot"]
        if not enabled:
            skip_reason = "disabled by config (float_cap_threshold<=0)"
        elif "float_mv_billion" in filtered_stocks.columns:
            executed = True
            mv = pd.to_numeric(filtered_stocks["float_mv_billion"], errors="coerce")
            filtered_stocks = filtered_stocks[(mv.isna()) | (mv >= float_cap_threshold)]
            details["used_column"] = "float_mv_billion"
        else:
            skip_reason = "missing local feature column float_mv_billion"
        _add_step(
            step="float_cap_filter",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            depends_on=depends_on,
            details=details,
        )

        # 5) 日均成交额
        avg_volume_threshold = _float_or_default(stock_pool_config.get("avg_volume_threshold"))
        enabled = avg_volume_threshold > 0
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {"avg_volume_threshold_wan": float(avg_volume_threshold)}
        depends_on = ["local_stock_daily_snapshot"]
        if not enabled:
            skip_reason = "disabled by config (avg_volume_threshold<=0)"
        elif "avg_amount_60d" in filtered_stocks.columns:
            executed = True
            avg_amt = pd.to_numeric(filtered_stocks["avg_amount_60d"], errors="coerce")
            filtered_stocks = filtered_stocks[(avg_amt.isna()) | (avg_amt >= avg_volume_threshold)]
            details["used_column"] = "avg_amount_60d"
        else:
            skip_reason = "missing local feature column avg_amount_60d"
        _add_step(
            step="avg_amount_filter",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            depends_on=depends_on,
            details=details,
        )

        # 6) 股价
        price_threshold = _float_or_default(stock_pool_config.get("price_threshold"))
        enabled = price_threshold > 0
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {"price_threshold_yuan": float(price_threshold)}
        depends_on = ["local_stock_daily_snapshot"]
        if not enabled:
            skip_reason = "disabled by config (price_threshold<=0)"
        elif "close_latest" in filtered_stocks.columns:
            executed = True
            close_latest = pd.to_numeric(filtered_stocks["close_latest"], errors="coerce")
            filtered_stocks = filtered_stocks[(close_latest.isna()) | (close_latest >= price_threshold)]
            details["used_column"] = "close_latest"
        else:
            skip_reason = "missing local feature column close_latest"
        _add_step(
            step="price_filter",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            depends_on=depends_on,
            details=details,
        )

        # 7) 退市/暂停上市
        enabled = bool(stock_pool_config.get("delisting_risk"))
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {}
        if not enabled:
            skip_reason = "disabled by config (delisting_risk=False)"
        else:
            if "list_status" in filtered_stocks.columns:
                executed = True
                raw_ls = filtered_stocks["list_status"]
                ls = raw_ls.astype(str).str.upper().str.strip()
                # 仅剔除明确非 L 的标的；缺失/无法解析的口径视为“未知”，按降级规则保留并可观测
                unknown = raw_ls.isna() | ls.isin(["", "NAN", "NONE", "NAT"])
                filtered_stocks = filtered_stocks[(ls == "L") | unknown]
                details["used_column"] = "list_status"
                details["kept_status"] = ["L"]
            elif "delist_date" in filtered_stocks.columns:
                executed = True
                raw_dd = filtered_stocks["delist_date"]
                dd = raw_dd.astype(str).str.strip().str.lower()
                unknown = raw_dd.isna() | dd.isin(["", "nan", "none", "nat"])
                filtered_stocks = filtered_stocks[unknown]
                details["used_column"] = "delist_date"
            else:
                skip_reason = "missing both list_status and delist_date"
        _add_step(
            step="delisting_risk_filter",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            details=details,
        )

        self.logger.info("核心股票池构建完成，最终股票池数量: %s", len(filtered_stocks))
        return filtered_stocks, report

    def get_all_stocks_full(self) -> pd.DataFrame:
        """获取全量A股股票数据（不进行垃圾股过滤）
        用于新的下载逻辑，支持全量数据下载
        :return: 全量股票DataFrame
        """
        if not getattr(self, "_initialized", False):
            self.initialize()

        self.logger.info("获取全量A股股票数据")
        all_stocks = self.get_all_stocks()
        if all_stocks.empty:
            self.logger.error("无法获取股票基本信息")
            return pd.DataFrame()

        self.logger.info("获取到%s只A股股票", len(all_stocks))
        return all_stocks

    def apply_junk_filter(self, stocks: pd.DataFrame) -> pd.DataFrame:
        """对股票列表应用垃圾股过滤
        这是一个独立的过滤方法，可以在任何阶段调用
        :param stocks: 待过滤的股票DataFrame
        :return: 过滤后的股票DataFrame
        """
        if stocks.empty:
            return stocks

        self.logger.info("开始对%s只股票应用垃圾股过滤", len(stocks))
        filtered_stocks = self.filter_junk_stocks(stocks)
        self.logger.info("垃圾股过滤完成，剩余%s只股票", len(filtered_stocks))
        return filtered_stocks

    def build_stock_pool(
        self,
        *,
        as_of_date: str | None = None,
        persist_runtime_meta: bool = True,
    ) -> pd.DataFrame:
        """Build the current pool, optionally without shared runtime metadata."""
        self.logger.info("开始构建核心股票池（Universe）")
        all_stocks = self.get_all_stocks(as_of_date=as_of_date)
        if all_stocks.empty:
            self.logger.error("无法获取股票基本信息，股票池构建失败")
            return pd.DataFrame()

        stock_pool, filter_report = self.filter_junk_stocks_with_report(
            all_stocks,
            as_of_date=as_of_date,
        )

        # Historical replay must never replace the live pool or its cache with a
        # point-in-time view. The caller owns the isolated replay-day cache.
        if as_of_date:
            return stock_pool

        self.stock_pool = stock_pool
        self.last_update_date = datetime.now().strftime("%Y-%m-%d")

        if persist_runtime_meta:
            self._persist_last_built_stock_pool_meta(
                stock_pool=self.stock_pool,
                filter_report=filter_report,
            )

        if self.cache:
            self.cache.set("stock_pool", self.stock_pool)

        self.logger.info("核心股票池构建完成，包含%s只股票", len(self.stock_pool))
        return self.stock_pool

    def update_stock_pool(self, *, persist_runtime_meta: bool = True) -> pd.DataFrame:
        last_update_date = getattr(self, "last_update_date", None)
        current_pool = self.stock_pool if isinstance(self.stock_pool, pd.DataFrame) else pd.DataFrame()

        if last_update_date:
            last_update = datetime.strptime(last_update_date, "%Y-%m-%d")
            days_since_update = (datetime.now() - last_update).days
            update_frequency = _int_or_default(
                _as_object_dict(self._config.get("stock_pool")).get("update_frequency"),
                default=30,
            )
            if days_since_update < update_frequency:
                self.logger.info("核心股票池无需更新，距离上次更新仅%s天", days_since_update)
                if not current_pool.empty:
                    return current_pool
                return self.build_stock_pool(persist_runtime_meta=persist_runtime_meta)

        self.logger.info("开始更新核心股票池（Universe）")
        return self.build_stock_pool(persist_runtime_meta=persist_runtime_meta)

    def get_stock_pool(self, *, persist_runtime_meta: bool = True) -> pd.DataFrame:
        pool = self.stock_pool if isinstance(self.stock_pool, pd.DataFrame) else pd.DataFrame()
        if not pool.empty:
            return self.update_stock_pool(persist_runtime_meta=persist_runtime_meta)

        if self.cache:
            try:
                cached_pool = self.cache.get("stock_pool")
                if cached_pool is not None and isinstance(cached_pool, pd.DataFrame) and not cached_pool.empty:
                    pool = cached_pool

                    if "close_latest" not in pool.columns:
                        try:
                            if ("close_latest_x" in pool.columns) or ("close_latest_y" in pool.columns):
                                pool = pool.copy()
                                x = pool["close_latest_x"] if "close_latest_x" in pool.columns else None
                                y = pool["close_latest_y"] if "close_latest_y" in pool.columns else None
                                if x is not None and y is not None:
                                    pool["close_latest"] = y.combine_first(x)
                                elif y is not None:
                                    pool["close_latest"] = y
                                elif x is not None:
                                    pool["close_latest"] = x
                                pool = pool.drop(
                                    columns=[c for c in ("close_latest_x", "close_latest_y") if c in pool.columns],
                                )
                        except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS:
                            pass

                    self.stock_pool = pool
                    self.logger.info("从缓存加载核心股票池，包含%s只股票", len(pool))
                    return self.update_stock_pool(persist_runtime_meta=persist_runtime_meta)
            except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("从缓存加载股票池失败: %s", e)

        return self.build_stock_pool(persist_runtime_meta=persist_runtime_meta)

    def load_all_stocks_data(
        self,
        start_date: str,
        end_date: str,
        apply_filter: bool = False,
    ) -> dict[str, pd.DataFrame]:
        """加载全量或过滤后的股票数据
        :param start_date: 开始日期
        :param end_date: 结束日期
        :param apply_filter: 是否应用垃圾股过滤
        :return: 股票数据字典 {股票代码: 数据DataFrame}
        """
        # 获取股票列表
        if apply_filter:
            stocks = self.get_stock_pool()  # 使用过滤后的股票池
            self.logger.info("加载过滤后的股票池数据，共%s只股票", len(stocks))
        else:
            stocks = self.get_all_stocks_full()  # 使用全量股票
            self.logger.info("加载全量股票数据，共%s只股票", len(stocks))

        if stocks.empty:
            self.logger.warning("股票列表为空，无法加载数据")
            return {}

        if not self.data_loader:
            self.logger.error("DataLoader未初始化，无法加载股票数据")
            return {}

        stock_data: dict[str, pd.DataFrame] = {}
        for _, row in stocks.iterrows():
            symbol = str(row["symbol"])
            try:
                self.logger.info("加载股票数据: %s (%s)", symbol, row.get("name", ""))
                df = self.data_loader.get_daily_data(symbol, start_date, end_date)
                if isinstance(df, pd.DataFrame) and not df.empty:
                    stock_data[symbol] = df
            except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("加载股票%s数据失败: %s", symbol, e)

        self.logger.info("成功加载%s/%s只股票的数据", len(stock_data), len(stocks))
        return stock_data

    def load_stock_pool_data(self, start_date: str, end_date: str) -> dict[str, pd.DataFrame]:
        """加载股票池中的所有股票数据（保持向后兼容）
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 股票数据字典 {股票代码: 数据DataFrame}
        """
        return self.load_all_stocks_data(start_date, end_date, apply_filter=True)

    def _record_error(self, error_message: str) -> None:
        """记录错误状态
        :param error_message: 错误信息
        """
        current_time = datetime.now()
        self._last_error = error_message
        self._last_error_time = current_time
        self._error_count += 1

        # 检查是否是连续错误天数
        if self._last_success_time is None or (
            current_time.date() != self._last_success_time.date()
        ):
            # 如果今天还没有成功记录，增加连续错误天数
            today = current_time.date()
            if self._last_error_time and self._last_error_time.date() == today:
                # 同一天的错误不重复计算连续天数
                pass
            else:
                self._consecutive_error_days += 1

    def _record_success(self, is_fallback: bool = False) -> None:
        """记录成功状态
        :param is_fallback: 是否为备用方案成功
        """
        current_time = datetime.now()
        self._last_success_time = current_time

        # 成功后重置连续错误天数
        if not is_fallback:
            # 主要数据源成功，完全重置错误状态
            self._consecutive_error_days = 0
            self._last_error = None
        # 备用方案成功时，不完全重置错误状态，但记录成功时间

    def get_error_status(self) -> StockPoolErrorStatus:
        """获取当前错误状态信息
        :return: 错误状态字典
        """
        return {
            "has_error": self._last_error is not None,
            "last_error": self._last_error,
            "last_error_time": self._last_error_time.isoformat() if self._last_error_time else None,
            "error_count": self._error_count,
            "consecutive_error_days": self._consecutive_error_days,
            "last_success_time": self._last_success_time.isoformat()
            if self._last_success_time
            else None,
            "status_level": self._get_status_level(),
        }

    def _get_status_level(self) -> str:
        """根据错误状态确定状态级别
        :return: 状态级别 ("OK", "WARNING", "ERROR", "CRITICAL")
        """
        if self._consecutive_error_days == 0:
            return "OK"
        if self._consecutive_error_days <= 3:
            return "WARNING"
        if self._consecutive_error_days == 4:
            return "CRITICAL"
        return "ERROR"

    def should_stop_analysis(self) -> bool:
        """判断是否应该停止数据分析
        :return: True表示应该停止分析
        """
        return self._consecutive_error_days >= 4

    def start_auto_retry(self) -> None:
        """启动自动重试调度器"""
        if not self._auto_retry_enabled:
            self.logger.info("自动重试功能已禁用")
            return

        with self._retry_lock:
            # 如果调度器已存在且正在运行，先停止
            if self._retry_scheduler is not None:
                if self._retry_scheduler.running:
                    self.logger.info("停止现有的自动重试调度器")
                    self._retry_scheduler.shutdown()
                self._retry_scheduler = None

            # 创建新的调度器
            self._retry_scheduler = BackgroundScheduler()

            # 添加重试任务
            self._retry_scheduler.add_job(
                self._auto_retry_task,
                IntervalTrigger(minutes=self._retry_interval_minutes),
                id="stock_pool_auto_retry",
                replace_existing=True,
            )

            self._retry_scheduler.start()
            self.logger.info(
                "股票池自动重试调度器已启动，间隔: %s分钟",
                self._retry_interval_minutes,
            )

    def stop_auto_retry(self) -> None:
        """停止自动重试调度器"""
        with self._retry_lock:
            if self._retry_scheduler is not None:
                self._retry_scheduler.shutdown()
                self._retry_scheduler = None
                self.logger.info("股票池自动重试调度器已停止")

    def _auto_retry_task(self) -> None:
        """自动重试任务的核心逻辑"""
        try:
            # 检查是否需要重试
            if not self._should_retry():
                return

            # 检查今日重试次数
            today = datetime.now().date()
            if self._last_retry_date != today:
                # 新的一天，重置重试计数
                self._daily_retry_count = 0
                self._last_retry_date = today

            if self._daily_retry_count >= self._max_daily_retries:
                self.logger.warning(
                    "今日重试次数已达上限(%s次)，跳过本次重试",
                    self._max_daily_retries,
                )
                return

            # 先增加重试计数
            self._daily_retry_count += 1

            self.logger.info("开始自动重试获取基础股票信息 (今日第%s次)", self._daily_retry_count)

            # 执行重试
            result = self.get_all_stocks()

            # 检查重试结果
            if result is not None and not result.empty:
                self.logger.info("自动重试成功，获取到%s只股票信息", len(result))
                # 重试成功后可以选择停止调度器或继续监控
                # 这里选择继续监控以防后续出现问题
            else:
                self.logger.warning("自动重试失败，未获取到有效数据")

        except STOCK_POOL_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("自动重试任务执行失败: %s", e)
            # 异常情况下不需要再次增加计数，因为已经在开始时增加了

    def _should_retry(self) -> bool:
        """判断是否应该进行重试
        :return: True表示应该重试
        """
        # 如果没有错误，不需要重试
        if self._last_error is None:
            return False

        # 如果连续错误天数超过4天，停止重试
        if self._consecutive_error_days >= 4:
            self.logger.warning("连续错误天数超过4天，停止自动重试")
            return False

        # 如果最近有成功记录且在今天，不需要重试
        if self._last_success_time:
            today = datetime.now().date()
            if self._last_success_time.date() == today:
                return False

        return True

    def get_retry_status(self) -> StockPoolRetryStatus:
        """获取重试机制状态信息
        :return: 重试状态字典
        """
        return {
            "auto_retry_enabled": self._auto_retry_enabled,
            "retry_scheduler_running": self._retry_scheduler is not None
            and self._retry_scheduler.running
            if self._retry_scheduler
            else False,
            "daily_retry_count": self._daily_retry_count,
            "max_daily_retries": self._max_daily_retries,
            "retry_interval_minutes": self._retry_interval_minutes,
            "last_retry_date": self._last_retry_date.isoformat() if self._last_retry_date else None,
            "should_retry": self._should_retry(),
        }

    def set_retry_config(
        self,
        max_daily_retries: int | None = None,
        retry_interval_minutes: int | None = None,
        auto_retry_enabled: bool | None = None,
    ) -> None:
        """设置重试配置
        :param max_daily_retries: 每日最大重试次数
        :param retry_interval_minutes: 重试间隔(分钟)
        :param auto_retry_enabled: 是否启用自动重试
        """
        if max_daily_retries is not None:
            self._max_daily_retries = max_daily_retries
            self.logger.info("设置每日最大重试次数: %s", max_daily_retries)

        if retry_interval_minutes is not None:
            self._retry_interval_minutes = retry_interval_minutes
            self.logger.info("设置重试间隔: %s分钟", retry_interval_minutes)

            # 如果调度器正在运行，需要重新配置
            if self._retry_scheduler and self._retry_scheduler.running:
                self.stop_auto_retry()
                self.start_auto_retry()

    def _should_use_fallback_data(self) -> bool:
        """判断是否应该使用历史数据
        当天重试次数达到上限时使用历史数据
        :return: 是否使用历史数据
        """
        today = datetime.now().date()

        # 重置每日重试计数
        if self._last_retry_date != today:
            self._daily_retry_count = 0
            self._last_retry_date = today

        # 当天重试次数已达上限，且存在历史数据
        if self._daily_retry_count >= self._max_daily_retries:
            if self._has_valid_fallback_data():
                self.logger.warning(
                    "当天重试次数已达上限(%s)，使用历史数据",
                    self._max_daily_retries,
                )
                return True

        return False

    def _has_valid_fallback_data(self) -> bool:
        """检查是否有有效的历史数据
        :return: 是否有有效历史数据
        """
        if not self._fallback_data_cache:
            return False

        # 检查历史数据是否在有效期内
        today = datetime.now().date()
        for date_key in list(self._fallback_data_cache.keys()):
            cache_date = datetime.strptime(date_key, "%Y-%m-%d").date()
            if (today - cache_date).days > self._fallback_data_retention_days:
                # 清理过期数据
                del self._fallback_data_cache[date_key]
                self.logger.info("清理过期历史数据: %s", date_key)

        return len(self._fallback_data_cache) > 0

    def _get_fallback_data(self) -> pd.DataFrame:
        """获取历史数据作为降级方案
        优先使用前1天的数据
        :return: 历史股票数据DataFrame
        """
        if not self._fallback_data_cache:
            self.logger.error("没有可用的历史数据")
            return pd.DataFrame()

        today = datetime.now().date()

        # 优先使用前1天的数据
        for days_back in range(1, self._fallback_data_retention_days + 1):
            target_date = today - timedelta(days=days_back)
            date_key = target_date.strftime("%Y-%m-%d")

            if date_key in self._fallback_data_cache:
                fallback_data = self._fallback_data_cache[date_key]

                # 更新降级使用统计
                self._update_fallback_usage_stats(target_date)

                self.logger.warning(
                    "使用%s天前(%s)的历史数据，连续使用历史数据%s天",
                    days_back,
                    date_key,
                    self._fallback_usage_days,
                )

                # 检查告警条件
                self._check_fallback_alerts()

                return fallback_data

        self.logger.error("没有找到可用的历史数据")
        return pd.DataFrame()

    def _cache_current_data(self, data: pd.DataFrame) -> None:
        """缓存当前成功获取的数据
        :param data: 当前股票数据
        """
        if data.empty:
            return

        today = datetime.now().date()
        date_key = today.strftime("%Y-%m-%d")

        # 缓存当前数据
        self._fallback_data_cache[date_key] = data.copy()

        # 重置降级使用统计（成功获取新数据）
        self._fallback_usage_days = 0
        self._last_fallback_date = None

        # 清理过期数据
        self._cleanup_expired_cache()

        self.logger.info("缓存当前数据: %s, 数据量: %s", date_key, len(data))

    def _update_fallback_usage_stats(self, fallback_date: date) -> None:
        """更新降级使用统计
        :param fallback_date: 使用的历史数据日期
        """
        today = datetime.now().date()

        # 如果是连续使用历史数据
        if self._last_fallback_date and (today - self._last_fallback_date).days == 1:
            self._fallback_usage_days += 1
        else:
            # 重新开始计算连续天数
            self._fallback_usage_days = 1

        self._last_fallback_date = today

    def _check_fallback_alerts(self) -> None:
        """检查降级使用告警条件
        连用3天告警，第4天严重告警并停止数据差异分析
        """
        if self._fallback_usage_days >= 4:
            # 第4天严重告警
            self.logger.error(
                "严重告警：连续使用历史数据%s天，数据差异分析功能已停止",
                self._fallback_usage_days,
            )
            # 这里可以添加停止数据差异分析的逻辑
            # 由于用户确认其他功能继续，所以只记录日志
        elif self._fallback_usage_days >= 3:
            # 连用3天告警
            self.logger.warning(
                "告警：连续使用历史数据%s天，请检查数据源状态",
                self._fallback_usage_days,
            )

    def _cleanup_expired_cache(self) -> None:
        """清理过期的历史数据缓存"""
        today = datetime.now().date()
        expired_keys = []

        for date_key in self._fallback_data_cache.keys():
            cache_date = datetime.strptime(date_key, "%Y-%m-%d").date()
            if (today - cache_date).days > self._fallback_data_retention_days:
                expired_keys.append(date_key)

        for key in expired_keys:
            del self._fallback_data_cache[key]
            self.logger.info("清理过期历史数据: %s", key)

    def get_fallback_status(self) -> StockPoolFallbackStatus:
        """获取历史数据降级状态
        :return: 降级状态信息
        """
        return {
            "fallback_usage_days": self._fallback_usage_days,
            "last_fallback_date": self._last_fallback_date.strftime("%Y-%m-%d")
            if self._last_fallback_date
            else None,
            "cached_data_count": len(self._fallback_data_cache),
            "cached_dates": list(self._fallback_data_cache.keys()),
            "retention_days": self._fallback_data_retention_days,
            "alert_level": self._get_fallback_alert_level(),
        }

    def _get_fallback_alert_level(self) -> str:
        """获取降级告警级别
        :return: 告警级别
        """
        if self._fallback_usage_days >= 4:
            return "CRITICAL"  # 严重告警
        if self._fallback_usage_days >= 3:
            return "WARNING"  # 告警
        if self._fallback_usage_days > 0:
            return "INFO"  # 信息
        return "NORMAL"  # 正常
