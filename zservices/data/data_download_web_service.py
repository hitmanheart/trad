#!/usr/bin/env python3
"""数据下载WEB服务（修订版 - 使用现有服务）

为WEB界面提供数据下载相关的服务接口
基于现有服务实现，不重复造轮子
"""

import json
import math
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from json import JSONDecodeError
from pathlib import Path
from threading import RLock
from typing import Protocol, TypedDict, cast

try:
    from pymongo.errors import PyMongoError as _PyMongoError
except ImportError:  # pragma: no cover - pymongo is available in docker/app
    _PYMONGO_REFRESH_EXCEPTIONS: tuple[type[BaseException], ...] = (RuntimeError,)
else:
    _PYMONGO_REFRESH_EXCEPTIONS = (_PyMongoError,)

from config.data_download_config import (
    DAILY_UPDATE_DATA_TYPES,
    DAILY_UPDATE_NON_BLOCKING_DATA_TYPES,
    D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES,
    D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES,
    MONTHLY_UPDATE_DATA_TYPES,
    QUARTERLY_UPDATE_DATA_TYPES,
    STORAGE_MODE_CONFIG,
    is_full_daily_download_scope,
)
from share.types import DataType
from share.utils.json_mapping import as_json_dict as _json_dict
from zinfra.logging import get_logger
from zinfra.utils.offline_mode import is_offline_mode
from zinfra.utils.fallback_evidence import write_fallback_evidence
from zservices.data import data_download_web_service_helpers as _helpers
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.download_facade import DataDownloadFacade
from zservices.data.download_status_manager import DownloadStatusManager
from zservices.data.unified_data_status_service import UnifiedDataStatusService
from zservices.governance.alerting.alert_ssot import AlertLevel, write_alert_fact
from zservices.trading.calendar_service import get_calendar_service

logger = get_logger(__name__)

_WEB_SERVICE_LOCK = RLock()
_configured_web_service_provider: "Callable[[], DataDownloadWebService] | None" = None

_FALLBACK_COUNTERS: dict[str, int] = {}
DOWNLOAD_STATUS_REPORT_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
DOWNLOAD_SINGLE_TYPE_EXCEPTIONS = DOWNLOAD_STATUS_REPORT_EXCEPTIONS + (Exception,)
DOWNLOAD_BEST_EFFORT_EXCEPTIONS = DOWNLOAD_STATUS_REPORT_EXCEPTIONS + (ImportError,)
DOWNLOAD_ASSET_INDEX_REFRESH_EXCEPTIONS = DOWNLOAD_BEST_EFFORT_EXCEPTIONS + _PYMONGO_REFRESH_EXCEPTIONS

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _Closable(Protocol):
    def close(self) -> None: ...


class _CancellationOptions(TypedDict, total=False):
    check_cancelled: Callable[[], None]


def _json_rows(raw: object) -> JsonRows:
    if not isinstance(raw, list):
        return []
    return [_json_dict(item) for item in raw if isinstance(item, Mapping)]


def _int_value(value: object, default: int = 0) -> int:
    try:
        if isinstance(value, (str, bytes, bytearray, int, float)):
            return int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default


def _float_value(value: object, default: float = 0.0) -> float:
    try:
        if isinstance(value, (str, bytes, bytearray, int, float)):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default


def _normalize_day_token(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if "T" in text:
        text = text.split("T", 1)[0]
    if " " in text:
        text = text.split(" ", 1)[0]
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits[:8] if len(digits) >= 8 else ""


def _ensure_formal_write_lane() -> None:
    """Reject direct formal-data writes from the immutable research runner."""

    lane = str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "formal").strip().lower()
    if lane == "research_iofast":
        raise RuntimeError(
            "data_download_write_requires_scheduler_lane: "
            "research_iofast uses a read-only unified snapshot; submit the existing "
            "data_download request to scheduler"
        )


def _display_day_token(day: str) -> str:
    token = _normalize_day_token(day)
    if len(token) != 8:
        return "-"
    return f"{token[:4]}-{token[4:6]}-{token[6:]}"


def _is_empty_provider_failure(row: JsonDict) -> bool:
    error = str(row.get("error") or "").strip().lower()
    return "empty provider result" in error or "returned empty" in error


def _is_non_blocking_margin_failure(row: JsonDict) -> bool:
    """Classify supplier-lag margin failures without hiding other data errors."""
    if str(row.get("data_type") or "").strip().lower() != DataType.MARGIN.value:
        return False
    error = str(row.get("error") or "").strip().lower()
    return (
        _is_empty_provider_failure(row)
        or "incomplete exchange coverage" in error
        or "margin_snapshot_trade_date_mismatch:" in error
    )


def is_non_blocking_daily_download_failure(row: JsonDict, *, non_blocking_values: set[str]) -> bool:
    """Classify a failed source within the caller's permitted daily scope."""
    data_type = str(row.get("data_type") or "").strip().lower()
    return data_type in non_blocking_values and (
        data_type == DataType.DRAGON_TIGER_LIST.value or _is_non_blocking_margin_failure(row)
    )


def _normalize_alert_level(value: object) -> AlertLevel:
    if value == "error":
        return "error"
    if value == "info":
        return "info"
    return "warning"


def _read_recent_open_days(*, end_day: str | None = None, limit: int = 5) -> list[str]:
    calendar_path = Path("trad_data") / "unified" / "trading_calendar.csv"
    if not calendar_path.exists():
        return []

    rows: list[str] = []
    try:
        for line in calendar_path.read_text(encoding="utf-8").splitlines():
            token = _normalize_day_token(line.split(",", 1)[0])
            if not token:
                continue
            if end_day and token > end_day:
                continue
            rows.append(token)
    except (OSError, UnicodeDecodeError):
        return []

    out = sorted(set(rows))
    return out[-limit:] if limit > 0 else out


def _build_focus_delay_alert(
    *,
    data_type: str,
    title: str,
    expected_day: str,
    latest_day: str,
    recent_open_days: list[str],
    missing_reason: str | None = None,
    readonly: bool = False,
) -> JsonDict | None:
    expected = _normalize_day_token(expected_day)
    latest = _normalize_day_token(latest_day)
    recent = [_normalize_day_token(day) for day in recent_open_days if _normalize_day_token(day)]
    if not expected:
        return None

    if latest:
        missing_days = [day for day in recent if day > latest]
    else:
        missing_days = list(recent)
    consecutive_missing = len(missing_days)

    if consecutive_missing <= 0 and not missing_reason:
        return None

    level = "error" if consecutive_missing >= 2 else "warning"
    if missing_reason and not latest:
        level = "error"

    if latest:
        message = (
            f"{title} 最新只到 {_display_day_token(latest)}，"
            f"相对预期交易日 {_display_day_token(expected)} 已连续缺 {consecutive_missing} 个交易日"
        )
    else:
        message = (
            f"{title} 当前没有可用最新日，"
            f"相对预期交易日 {_display_day_token(expected)} 已连续缺 {consecutive_missing} 个交易日"
        )
    if missing_days:
        message += f"（缺失：{', '.join(_display_day_token(day) for day in missing_days)}）"
    if readonly:
        message += "；只读提醒，不改变主交易链结果。"
    if missing_reason:
        message += f" 原因：{missing_reason}。"

    return {
        "data_type": data_type,
        "title": title,
        "level": level,
        "expected_day": expected,
        "latest_day": latest or None,
        "missing_open_days": missing_days,
        "consecutive_missing_open_days": consecutive_missing,
        "readonly": bool(readonly),
        "message": message,
    }


def _record_fallback(counter_name: str) -> int:
    """记录一次降级/异常路径使用次数，并 best-effort 落盘证据。

    约束：证据写入只用于治理闭环，不得成为业务语义依赖。
    """

    count = _FALLBACK_COUNTERS.get(counter_name, 0) + 1
    _FALLBACK_COUNTERS[counter_name] = count

    # 降低写入频率：仅在 count 为 2 的幂时写入（1/2/4/8/...），避免异常风暴下频繁 I/O。
    if count & (count - 1) == 0:
        write_fallback_evidence(
            module_key="zservices.data.data_download_web_service",
            counters=_FALLBACK_COUNTERS,
        )

    return count


@dataclass(frozen=True)
class TradingCalendarRefreshResult:
    status: str
    row_count: int
    version_date: str
    time_range: str
    file_path: str
    source: str
    error: str | None = None


class DataDownloadWebService:
    """数据下载WEB服务"""

    _CYQ_HISTORY_BOOTSTRAP_YEARS_DEFAULT = 2.0

    def __init__(self):
        """初始化"""
        self.facade = DataDownloadFacade()
        self.calendar = get_calendar_service()
        self.status_manager = DownloadStatusManager()
        # Read-side SSOT for metadata（B2：不再支持 legacy 扫描器）。
        self.metadata_manager = MetadataManager(metadata_root="trad_data/unified/metadata")
        logger.info("DataDownloadWebService initialized (using existing services)")

    def resolve_symbols_for_data_type(
        self,
        current_type: DataType,
        *,
        snapshot_first_types: set[DataType],
    ) -> list[str] | None:
        """Resolve symbol universe for symbol-based download types.

        This is a read-only adapter entry. The lower-level helper remains private
        to DataDownloadWebService and must not become a separate consumer surface.
        """
        return _helpers.resolve_symbols_for_data_type(
            service=self,
            current_type=current_type,
            snapshot_first_types=snapshot_first_types,
            record_fallback=_record_fallback,
        )

    def load_base_stock_pool_symbols(self) -> list[str]:
        """Return the formal base stock-pool universe through this facade."""

        return self._load_base_stock_pool_symbols()

    @staticmethod
    def _load_base_stock_pool_symbols() -> list[str]:
        return _helpers.load_base_stock_pool_symbols()

    @classmethod
    def _get_cyq_history_bootstrap_years(cls) -> float:
        raw = str(os.getenv("ZSERVICES_CYQ_HISTORY_BOOTSTRAP_YEARS", "")).strip()
        try:
            years = float(raw) if raw else float(cls._CYQ_HISTORY_BOOTSTRAP_YEARS_DEFAULT)
        except (TypeError, ValueError):
            years = float(cls._CYQ_HISTORY_BOOTSTRAP_YEARS_DEFAULT)
        return max(0.25, min(5.0, years))

    def _plan_cyq_history_bootstrap_symbols(self, symbols: list[str]) -> list[str]:
        """挑出基础池里本地尚未建立 cyq 文件的标的。

        业务语义：
        - 只服务"新进基础股票池"的补历史，不重扫全部老股票；
        - 只要本地已有 symbol 文件，就视为已经建档，不在 daily 主链里重复补全历史。
        """
        if not isinstance(symbols, list) or not symbols:
            return []

        mm = getattr(self, "metadata_manager", None)
        core = getattr(getattr(getattr(self, "facade", None), "service", None), "core", None)
        data_root = getattr(core, "data_root", None)
        from pathlib import Path
        if not isinstance(data_root, Path):
            data_root = Path("trad_data") / "unified" / "raw"

        metadata_index: JsonDict = {}
        if mm is not None:
            try:
                metadata_index = mm.get_index_mapping(DataType.CYQ_PERF)
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                metadata_index = {}

        conventional_dir = data_root / "stock" / "cyq_perf" / "symbol"
        conventional_files: set[str] = set()
        try:
            if conventional_dir.exists():
                for fp in conventional_dir.glob("*_cyq_perf.csv"):
                    name = str(fp.name)
                    if not name.endswith("_cyq_perf.csv"):
                        continue
                    conventional_files.add(name[: -len("_cyq_perf.csv")])
        except OSError:
            conventional_files = set()

        planned: list[str] = []
        for symbol in symbols:
            symbol_s = str(symbol)
            if symbol_s in conventional_files:
                continue

            meta = metadata_index.get(symbol_s) if isinstance(metadata_index, dict) else None
            rel_path = None
            if isinstance(meta, dict):
                rel_path = meta.get("file_path")

            has_local_file = False
            if isinstance(rel_path, str) and rel_path.strip():
                try:
                    has_local_file = (data_root / rel_path).exists()
                except OSError:
                    has_local_file = False
            if not has_local_file:
                # 历史 raw 文件可能仍在，但 metadata 曾被当日空返回回写成 file_path=None。
                # 对 bootstrap 来说，本地已有 symbol 文件就应视为已建档，避免重复补多年历史。
                try:
                    has_local_file = symbol_s in conventional_files
                except OSError:
                    has_local_file = False

            if has_local_file:
                continue
            planned.append(symbol_s)

        return planned

    def _bootstrap_cyq_history_for_new_pool_symbols(
        self,
        *,
        trade_date: str,
        symbols: list[str],
        force: bool = False,
        check_cancelled: Callable[[], None] | None = None,
    ) -> JsonDict:
        """对基础池里本地尚未建档的 cyq 标的做一次历史补齐。"""
        diag: JsonDict = {
            "status": "skipped",
            "trade_date": str(trade_date),
            "scope": "base_stock_pool_missing_local_files",
            "bootstrap_years": float(self._get_cyq_history_bootstrap_years()),
            "planned_symbols": [],
            "planned_symbol_count": 0,
            "completed_symbols": 0,
            "failed_symbols": 0,
            "error": None,
        }

        plan_symbols = self._plan_cyq_history_bootstrap_symbols(symbols)
        diag["planned_symbols"] = list(plan_symbols[:20])
        diag["planned_symbol_count"] = int(len(plan_symbols))
        if not plan_symbols:
            diag["status"] = "skipped"
            return diag

        trade_dt = datetime.strptime(str(trade_date), "%Y-%m-%d")
        lookback_days = max(30, int(math.ceil(365 * _float_value(diag["bootstrap_years"]))))
        start_dt = trade_dt - timedelta(days=lookback_days)

        try:
            result = self.facade.service.core.download_data(
                data_type=DataType.CYQ_PERF,
                symbols=list(plan_symbols),
                date_range=(start_dt, trade_dt),
                force=force,
                check_cancelled=check_cancelled,
            )
            raw_status = getattr(getattr(result, "status", None), "value", getattr(result, "status", None))
            diag["status"] = "success" if str(raw_status) == "completed" else "failed"
            diag["completed_symbols"] = int(getattr(result, "completed_symbols", 0) or 0)
            diag["failed_symbols"] = int(len(getattr(result, "failed_symbols", []) or []))
            diag["error"] = getattr(result, "error_message", None)
            diag["start_date"] = start_dt.strftime("%Y-%m-%d")
            diag["end_date"] = trade_dt.strftime("%Y-%m-%d")
            return diag
        except DOWNLOAD_STATUS_REPORT_EXCEPTIONS as exc:
            diag["status"] = "failed"
            diag["error"] = str(exc)
            diag["start_date"] = start_dt.strftime("%Y-%m-%d")
            diag["end_date"] = trade_dt.strftime("%Y-%m-%d")
            return diag

    def get_today_status(self) -> JsonDict:
        """获取今日更新状态

        Returns:
            状态字典
        """
        today = datetime.now().strftime('%Y-%m-%d')
        return self.status_manager.get_today_status(today, include_raw_audit=True)

    def get_metadata_status_summary(
        self,
        data_types: list[DataType | str] | None = None,
    ) -> JsonRows:
        """为页面层提供 unified metadata 只读状态摘要；不触发下载。"""
        status_service = UnifiedDataStatusService(gap_analysis_service=None)
        status_service.metadata_manager = self.metadata_manager
        return status_service.get_metadata_status_summary(data_types=data_types)

    def get_focus_data_alerts(self) -> JsonRows:
        """构建下载监控重点提醒：把 margin 的滞后单独抬出来。"""
        raw_cov_path = Path("runtime_data") / "raw_snapshot_coverage_last.json"
        raw_cov: JsonDict = {}
        if raw_cov_path.exists():
            try:
                raw_cov = _json_dict(json.loads(raw_cov_path.read_text(encoding="utf-8")))
            except (OSError, UnicodeDecodeError, JSONDecodeError, TypeError, ValueError):
                raw_cov = {}
        summary = _json_dict(raw_cov.get("summary"))
        expected_day = _normalize_day_token(summary.get("latest_expected_open_day"))
        raw_recent_open_days = summary.get("trailing_expected_open_days")
        recent_open_days = (
            [str(day) for day in raw_recent_open_days if str(day).strip()]
            if isinstance(raw_recent_open_days, list)
            else []
        )
        if not recent_open_days:
            recent_open_days = _read_recent_open_days(end_day=expected_day or None, limit=5)
        if not expected_day and recent_open_days:
            expected_day = _normalize_day_token(recent_open_days[-1])

        rows = self.get_metadata_status_summary([DataType.MARGIN])
        by_type = {
            str(row.get("data_type") or "").strip().lower(): row
            for row in rows
            if isinstance(row, dict)
        }
        alerts: JsonRows = []

        margin_row = by_type.get(DataType.MARGIN.value)
        if isinstance(margin_row, dict):
            margin_alert = _build_focus_delay_alert(
                data_type=DataType.MARGIN.value,
                title="margin 融资融券",
                expected_day=expected_day,
                latest_day=str(margin_row.get("latest_date") or ""),
                recent_open_days=recent_open_days,
                missing_reason=str(margin_row.get("missing_reason") or "").strip() or None,
                readonly=False,
            )
            if margin_alert is not None:
                write_alert_fact(
                    level=_normalize_alert_level(margin_alert.get("level")),
                    source="data_download_focus_margin",
                    title="margin 连续缺交易日",
                    message=str(margin_alert["message"]),
                    dedupe_key=f"data_download_focus_margin:{expected_day}",
                    evidence=margin_alert,
                    event_time_utc=f"{_display_day_token(expected_day)}T00:00:00+00:00" if expected_day else None,
                )
                alerts.append(margin_alert)

        return alerts

    def get_active_data_download_runtime_status(self) -> JsonDict:
        """读取当前正式 scheduler 的活跃下载状态（供 UI 置灰/提示使用）。"""
        try:
            from zservices.jobs.data_update_scheduler.task_request_inbox import (
                list_active_data_download_tasks,
            )

            active_tasks = list_active_data_download_tasks(limit=50)
            if not active_tasks:
                return {
                    "status": "idle",
                    "has_active_download": False,
                    "task_count": 0,
                    "modes": [],
                    "data_types": [],
                    "tasks": [],
                }

            modes: set[str] = set()
            data_types: set[str] = set()
            task_rows: JsonRows = []
            for task in active_tasks:
                metadata = task.get("metadata")
                if not isinstance(metadata, dict):
                    metadata = {}
                mode = str(metadata.get("download_mode") or "").strip()
                if mode:
                    modes.add(mode)
                raw_types = metadata.get("data_types")
                if isinstance(raw_types, list) and raw_types:
                    normalized_types = sorted(
                        {
                            str(item).strip()
                            for item in raw_types
                            if isinstance(item, str) and str(item).strip()
                        }
                    )
                    data_types.update(normalized_types)
                else:
                    normalized_types = None

                task_rows.append(
                    {
                        "task_id": str(task.get("task_id") or ""),
                        "status": str(task.get("status") or ""),
                        "download_mode": mode,
                        "data_types": normalized_types,
                        "request_id": str(metadata.get("request_id") or ""),
                        "created_at": str(task.get("created_at") or ""),
                        "started_at": str(task.get("started_at") or ""),
                    }
                )

            return {
                "status": "running",
                "has_active_download": True,
                "task_count": len(task_rows),
                "modes": sorted(modes),
                "data_types": sorted(data_types),
                "tasks": task_rows,
            }
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.warning("读取活跃下载状态失败: %s", e)
            return {
                "status": "error",
                "has_active_download": False,
                "task_count": 0,
                "modes": [],
                "data_types": [],
                "tasks": [],
                "error": str(e),
            }

    def trigger_daily_update(self, data_types: list[DataType] | None = None) -> JsonDict:
        """手动触发当日数据更新

        Args:
            data_types: 要下载的数据类型列表，None则使用默认的每日更新类型

        Returns:
            更新结果
        """
        if data_types is None:
            data_types = DAILY_UPDATE_DATA_TYPES

        today = datetime.now().strftime('%Y-%m-%d')
        logger.info(f"手动触发当日更新: {today}, 数据类型: {[dt.value for dt in data_types]}")

        try:
            # 使用download_single_day下载当日数据
            result = self.download_single_day(
                date=today,
                data_types=data_types,
                force=False
            )

            # 非交易日跳过
            if result.get("status") == "skipped":
                return {
                    "status": "skipped",
                    "date": today,
                    "reason": result.get("reason", "non_trading_day"),
                }

            # Plan B: write a facts-only alert SSOT record when daily download has failures.
            # Best-effort only; must not affect the download path.
            try:
                result_rows = _json_rows(result.get("results"))
                failed_items = [r for r in result_rows if r.get("status") == "failed"]
                if failed_items:
                    failed_types = sorted(
                        {
                            str(it.get("data_type") or it.get("type") or "").strip()
                            for it in failed_items
                        }
                    )
                    write_alert_fact(
                        level="error",
                        source="data_download.daily_update",
                        title="\u5f53\u65e5\u6570\u636e\u4e0b\u8f7d\u5931\u8d25",
                        message=(
                            f"date={today}; failed={len(failed_items)}; "
                            f"failed_types={failed_types}"
                        ),
                        dedupe_key=f"daily_update:{today}",
                        evidence={"date": today, "failed_items": failed_items},
                    )
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                logger.debug("emit_alert_daily_update_failed", exc_info=True)

            result_rows = _json_rows(result.get("results"))
            return {
                "status": "success" if result['status'] == 'completed' else "error",
                "date": today,
                "success": len([r for r in result_rows if r.get("status") == "success"]),
                "failed": len([r for r in result_rows if r.get("status") == "failed"]),
                "total": len(data_types),
                "details": result_rows
            }

        except DOWNLOAD_STATUS_REPORT_EXCEPTIONS as e:
            logger.error(f"当日更新失败: {e}")
            return {
                "status": "error",
                "error": str(e)
            }

    def download_initial_data(
        self,
        years: float = 3.0,
        data_types: list[DataType] | None = None,
        progress_callback: Callable[[int, int, str], None] | None = None,
    ) -> JsonDict:
        """下载初始数据（近N年）

        Args:
            years: 年数
            data_types: 要下载的数据类型列表，None则使用所有数据类型
            progress_callback: 进度回调

        Returns:
            下载结果
        """
        def _format_ymd_dash(yyyymmdd: str) -> str | None:
            s = str(yyyymmdd).strip()
            if len(s) != 8 or not s.isdigit():
                return None
            return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"

        def _extract_global_version_date_from_rel_path(rel_path: str) -> str | None:
            """从 global_versioned 相对路径提取版本日期（用于写入 download_status.db）。"""
            import re

            p = str(rel_path).strip()
            m = re.search(r"stock_basic_(\d{8})\.csv$", p)
            if m:
                return _format_ymd_dash(m.group(1))
            m = re.search(r"/(\d{8})_macro\.csv$", p)
            if m:
                return _format_ymd_dash(m.group(1))
            return None

        def _record_global_result(
            *,
            dt: DataType,
            r: object,
            status: str,
            error: str | None = None,
        ) -> None:
            """把 global_versioned 的结果写入 download_status.db（解决 UI 看不见 macro/stock_basic）。"""
            try:
                from pathlib import Path

                meta = getattr(r, "metadata", None) or {}
                if not isinstance(meta, dict):
                    meta = {}
                rel_path = str(meta.get("relative_path") or "")
                date_s = (
                    _extract_global_version_date_from_rel_path(rel_path)
                    or datetime.now().strftime("%Y-%m-%d")
                )
                file_path = meta.get("file_path")
                file_size_kb = None
                if isinstance(file_path, str) and file_path:
                    try:
                        p = Path(file_path)
                        if p.exists():
                            file_size_kb = p.stat().st_size / 1024.0
                    except OSError:
                        file_size_kb = None
                record_count = meta.get("record_count")
                if not isinstance(record_count, int):
                    record_count = None

                self.status_manager.record_download_attempt(
                    date=date_s,
                    data_type=dt,
                    status=status,
                    error_msg=error,
                    record_count=record_count,
                    file_size_kb=file_size_kb,
                    download_duration=getattr(r, "duration_seconds", None),
                )
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                # 记录失败不影响主流程（只影响可观测性）；保持 best-effort。
                logger.debug("record global_versioned status failed", exc_info=True)

        def _record_symbol_range_result(
            *,
            dt: DataType,
            status: str,
            symbol_count: int,
            completed_symbols: int | None = None,
            failed_symbols: int | None = None,
            duration_seconds: float | None = None,
            error: str | None = None,
        ) -> None:
            """把 symbol-based 范围补齐结果写入 download_status.db（摘要级，可观测）。"""
            try:
                self.status_manager.record_download_attempt(
                    date=end_date.strftime("%Y-%m-%d"),
                    data_type=dt,
                    status=status,
                    error_msg=error,
                    record_count=int(completed_symbols if completed_symbols is not None else symbol_count),
                    file_size_kb=None,
                    download_duration=duration_seconds,
                )
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                logger.debug("record symbol_range status failed", exc_info=True)

        if data_types is None:
            data_types = list(
                dict.fromkeys(
                    (
                DAILY_UPDATE_DATA_TYPES
                + MONTHLY_UPDATE_DATA_TYPES
                + QUARTERLY_UPDATE_DATA_TYPES
                + D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES
                    )
                )
            )

        logger.info(f"开始下载近{years}年初始数据, 数据类型: {[dt.value for dt in data_types]}")

        try:
            # 计算日期范围
            end_date = datetime.now()
            start_date = end_date - timedelta(days=int(years * 365))

            # 获取交易日列表
            trading_days = self.calendar.get_trading_dates(
                start_date.strftime('%Y-%m-%d'),
                end_date.strftime('%Y-%m-%d')
            )

            # 1) global_versioned：只需下载一次（避免按日循环重复请求/覆盖）
            global_results: JsonRows = []
            global_types = [
                dt for dt in data_types if STORAGE_MODE_CONFIG.get(dt) == "global_versioned"
            ]
            for dt in global_types:
                try:
                    r = self.facade.service.core.download_global_versioned(
                        data_type=dt,
                        force=True,
                    )
                    raw_status = getattr(getattr(r, "status", None), "value", "completed")
                    norm_status = "success" if str(raw_status) == "completed" else "failed"
                    err = getattr(r, "error_message", None)
                    if norm_status != "success" and not err:
                        err = f"global_versioned failed: {dt.value}"
                    global_results.append({"data_type": dt.value, "status": norm_status, "error": err})
                    _record_global_result(
                        dt=dt,
                        r=r,
                        status=norm_status,
                        error=err if norm_status != "success" else None,
                    )
                except DOWNLOAD_STATUS_REPORT_EXCEPTIONS as e:
                    global_results.append({"data_type": dt.value, "status": "failed", "error": str(e)})
                    _record_global_result(dt=dt, r={}, status="failed", error=str(e))

            # 2) period_based：按报告期下载（例如季报财务指标），不允许按交易日循环误用
            period_results: JsonRows = []
            period_types = [dt for dt in data_types if STORAGE_MODE_CONFIG.get(dt) == "period_based"]

            def _quarter_periods_between(start_dt: datetime, end_dt: datetime) -> list[str]:
                """生成 [start_dt, end_dt] 覆盖的季度报告期列表（YYYYMMDD，取季末）。"""
                ends: list[str] = []
                for y in range(start_dt.year, end_dt.year + 1):
                    for m, d in ((3, 31), (6, 30), (9, 30), (12, 31)):
                        dt = datetime(y, m, d)
                        if dt < start_dt or dt > end_dt:
                            continue
                        ends.append(dt.strftime("%Y%m%d"))
                return ends

            if period_types:
                periods = _quarter_periods_between(start_date, end_date)
                for dt in period_types:
                    for p in periods:
                        date_s = _format_ymd_dash(p) or datetime.now().strftime("%Y-%m-%d")
                        try:
                            r = self.facade.service.core.download_period_snapshot(
                                data_type=dt,
                                period=p,
                                force=True,
                            )
                            raw_status = getattr(getattr(r, "status", None), "value", "completed")
                            norm_status = "success" if str(raw_status) == "completed" else "failed"
                            err = getattr(r, "error_message", None)
                            if norm_status != "success" and not err:
                                err = f"period_based failed: {dt.value}/{p}"
                            period_results.append(
                                {"data_type": dt.value, "period": p, "status": norm_status, "error": err}
                            )
                            self.status_manager.record_download_attempt(
                                date=date_s,
                                data_type=dt,
                                status=norm_status,
                                error_msg=err if norm_status != "success" else None,
                                record_count=getattr(getattr(r, "metadata", None), "get", lambda *_: None)(
                                    "record_count"
                                )
                                if isinstance(getattr(r, "metadata", None), dict)
                                else None,
                                file_size_kb=None,
                                download_duration=getattr(r, "duration_seconds", None),
                            )
                        except DOWNLOAD_STATUS_REPORT_EXCEPTIONS as e:
                            period_results.append(
                                {"data_type": dt.value, "period": p, "status": "failed", "error": str(e)}
                            )
                            self.status_manager.record_download_attempt(
                                date=date_s,
                                data_type=dt,
                                status="failed",
                                error_msg=str(e),
                            )

            # 2.5) symbol-based 范围补齐：当前用于 cyq_perf 的"基础股票池初始化下载"。
            symbol_range_results: JsonRows = []
            symbol_range_types = [
                dt
                for dt in data_types
                if dt not in global_types
                and dt not in period_types
                and dt in set(D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES)
            ]
            for dt in symbol_range_types:
                if dt != DataType.CYQ_PERF:
                    continue
                symbols = self._load_base_stock_pool_symbols()
                if not symbols:
                    err = "base_stock_pool_empty"
                    symbol_range_results.append(
                        {
                            "data_type": dt.value,
                            "status": "failed",
                            "scope": "stock_pool",
                            "symbol_count": 0,
                            "error": err,
                        }
                    )
                    _record_symbol_range_result(
                        dt=dt,
                        status="failed",
                        symbol_count=0,
                        completed_symbols=0,
                        failed_symbols=0,
                        error=err,
                    )
                    continue
                try:
                    r = self.facade.service.core.download_data(
                        data_type=dt,
                        symbols=list(symbols),
                        date_range=(start_date, end_date),
                    )
                    raw_status = getattr(getattr(r, "status", None), "value", "completed")
                    norm_status = "success" if str(raw_status) == "completed" else "failed"
                    err = getattr(r, "error_message", None)
                    if norm_status != "success" and not err:
                        err = f"symbol_range failed: {dt.value}"
                    completed_symbols = getattr(r, "completed_symbols", None)
                    failed_symbols = getattr(r, "failed_symbols", None)
                    symbol_range_results.append(
                        {
                            "data_type": dt.value,
                            "status": norm_status,
                            "scope": "stock_pool",
                            "symbol_count": int(len(symbols)),
                            "completed_symbols": int(completed_symbols or 0),
                            "failed_symbols": int(len(failed_symbols or [])),
                            "error": err,
                        }
                    )
                    _record_symbol_range_result(
                        dt=dt,
                        status=norm_status,
                        symbol_count=int(len(symbols)),
                        completed_symbols=int(completed_symbols or 0),
                        failed_symbols=int(len(failed_symbols or [])),
                        duration_seconds=getattr(r, "duration_seconds", None),
                        error=err if norm_status != "success" else None,
                    )
                except DOWNLOAD_STATUS_REPORT_EXCEPTIONS as e:
                    symbol_range_results.append(
                        {
                            "data_type": dt.value,
                            "status": "failed",
                            "scope": "stock_pool",
                            "symbol_count": int(len(symbols)),
                            "error": str(e),
                        }
                    )
                    _record_symbol_range_result(
                        dt=dt,
                        status="failed",
                        symbol_count=int(len(symbols)),
                        completed_symbols=0,
                        failed_symbols=int(len(symbols)),
                        error=str(e),
                    )

            # 3) daily（含 date_based / snapshot_first）：按交易日逐日下载
            daily_types = [
                dt
                for dt in data_types
                if dt not in global_types and dt not in period_types and dt not in symbol_range_types
            ]
            # 若用户只选择了 global_versioned 类型（例如仅刷新 stock_basic/macro），
            # 不应继续生成"看起来像成功"的按日结果（避免假能力）。
            if not daily_types:
                # Plan B: global-only initial download may still fail; emit an alert if needed.
                try:
                    failed_global = [
                        r for r in global_results if isinstance(r, dict) and r.get("status") != "success"
                    ]
                    failed_symbol_range = [
                        r for r in symbol_range_results if isinstance(r, dict) and r.get("status") != "success"
                    ]
                    if failed_global or failed_symbol_range:
                        write_alert_fact(
                            level="error",
                            source="data_download.initial.global",
                            title="\u521d\u59cb\u5168\u5c40\u6570\u636e\u4e0b\u8f7d\u5931\u8d25",
                            message=(
                                f"failed_global={len(failed_global)}; "
                                f"failed_symbol_range={len(failed_symbol_range)}"
                            ),
                            dedupe_key=f"initial_global:{datetime.now().strftime('%Y-%m-%d')}",
                            evidence={
                                "failed_global": failed_global,
                                "failed_symbol_range": failed_symbol_range,
                            },
                        )
                except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                    logger.debug("emit_alert_initial_global_failed", exc_info=True)
                global_only_success = not failed_global and not failed_symbol_range
                return {
                    "status": "success" if global_only_success else "failed",
                    "error": None
                    if global_only_success
                    else (
                        "initial_download_incomplete:"
                        f" failed_global={len(failed_global)};"
                        f" failed_symbol_range={len(failed_symbol_range)}"
                    ),
                    "total_days": 0,
                    "downloaded_days": 0,
                    "success_days": 0,
                    "failed_days": 0,
                    "success_rate": 0,
                    "results": [],
                    "global_results": global_results,
                    "period_results": period_results,
                    "symbol_range_results": symbol_range_results,
                }
            total_days = len(trading_days)
            results: JsonRows = []
            success_count = 0

            for i, date in enumerate(trading_days):
                if progress_callback:
                    progress_callback(i + 1, total_days, date)

                result = self.download_single_day(
                    date,
                    daily_types,
                    force=True,  # 覆盖日期快照（SSOT）
                    post_process_symbol=False,  # 范围完成后统一派生 symbol
                )
                results.append(_json_dict(result))

                day_rows = _json_rows(result.get("results"))
                day_ok = (
                    result.get("status") == "completed"
                    and bool(day_rows)
                    and all(row.get("status") == "success" for row in day_rows)
                )
                if day_ok:
                    success_count += 1

            failed_count = total_days - success_count
            daily_range_complete = total_days > 0 and failed_count == 0

            # A failed day must not feed the derived symbol store. Waiting for
            # a complete range keeps a stale snapshot from looking like a fresh
            # symbol-level success; the next retry can convert the whole range.
            start_s = start_date.strftime("%Y-%m-%d")
            end_s = end_date.strftime("%Y-%m-%d")
            if daily_range_complete:
                for dual_type in (
                    DataType.STOCK,
                    DataType.STOCK_FUNDAMENTAL,
                    DataType.SHARE_CAPITAL,
                    DataType.ENHANCED_MONEY_FLOW,
                    DataType.INSTITUTIONAL_FLOW,
                    DataType.ADJ_FACTOR,
                ):
                    if dual_type in daily_types:
                        self.facade.service.core.convert_date_snapshots_to_symbol_store(
                            dual_type,
                            start_date=start_s,
                            end_date=end_s,
                            trade_dates=trading_days,
                        )

            # Plan B: emit a single alert for this initial download range if any failures exist.
            try:
                failed_global = [
                    r for r in global_results if isinstance(r, dict) and r.get("status") != "success"
                ]
                failed_symbol_range = [
                    r for r in symbol_range_results if isinstance(r, dict) and r.get("status") != "success"
                ]
                if not daily_range_complete or failed_global or failed_symbol_range:
                    write_alert_fact(
                        level="error",
                        source="data_download.initial.range",
                        title="\u521d\u59cb\u6570\u636e\u4e0b\u8f7d\u5b58\u5728\u5931\u8d25",
                        message=(
                            f"range={start_s}..{end_s}; total_days={total_days}; "
                            f"no_trading_days={total_days == 0}; failed_days={failed_count}; failed_global={len(failed_global)}; "
                            f"failed_symbol_range={len(failed_symbol_range)}"
                        ),
                        dedupe_key=f"initial_range:{start_s}:{end_s}",
                        evidence={
                            "range": {"start": start_s, "end": end_s},
                            "total_days": total_days,
                            "success_days": success_count,
                            "failed_days": failed_count,
                            "failed_global": failed_global,
                            "failed_symbol_range": failed_symbol_range,
                        },
                    )
            except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                logger.debug("emit_alert_initial_range_failed", exc_info=True)

            failed_period = [
                r for r in period_results if isinstance(r, dict) and r.get("status") != "success"
            ]
            failed_global = [
                r for r in global_results if isinstance(r, dict) and r.get("status") != "success"
            ]
            failed_symbol_range = [
                r for r in symbol_range_results if isinstance(r, dict) and r.get("status") != "success"
            ]
            initial_success = not (
                not daily_range_complete or failed_global or failed_period or failed_symbol_range
            )
            return {
                "status": "success" if initial_success else "failed",
                "error": None
                if initial_success
                else (
                    "initial_download_incomplete:"
                        f" no_trading_days={total_days == 0};"
                    f" failed_days={failed_count};"
                    f" failed_global={len(failed_global)};"
                    f" failed_period={len(failed_period)};"
                    f" failed_symbol_range={len(failed_symbol_range)}"
                ),
                "total_days": total_days,
                "downloaded_days": total_days,  # 已尝试下载的天数
                "success_days": success_count,
                "failed_days": failed_count,
                "success_rate": success_count / total_days if total_days > 0 else 0,
                "results": results,
                "global_results": global_results,
                "period_results": period_results,
                "symbol_range_results": symbol_range_results,
            }

        except DOWNLOAD_STATUS_REPORT_EXCEPTIONS as e:
            logger.error(f"初始数据下载失败: {e}")
            return {
                "status": "error",
                "error": str(e)
            }

    @staticmethod
    def _add_months(dt: datetime, months: int) -> datetime:
        return _helpers.add_months(dt, months)

    def refresh_trading_calendar(
        self,
        years_past: float = 5.0,
        months_future: int = 2,
    ) -> JsonDict:
        """刷新本地交易日历 SSOT 文件（稳定、可审计）。

        约束：
        - 离线模式下禁止隐式下载；若本地数据无法覆盖所需范围则返回失败（不造假）。
        - 在线模式优先通过 Tushare trade_cal 生成完整交易日历（含未来窗口）。

        Returns:
            JsonDict: 与 scheduler 约定的结果结构
        """
        file_path = "trad_data/unified/trading_calendar.csv"
        version_date = datetime.now().strftime("%Y-%m-%d")

        try:
            if years_past <= 0:
                raise ValueError("years_past must be positive")
            if months_future < 0:
                raise ValueError("months_future must be >= 0")

            end_dt = self._add_months(datetime.now(), months_future)
            start_dt = datetime.now() - timedelta(days=int(years_past * 365.25))
            start_date = start_dt.strftime("%Y-%m-%d")
            end_date = end_dt.strftime("%Y-%m-%d")
            time_range = f"{start_date}~{end_date}"

            calendar_service = get_calendar_service()

            # 1) 在线优先：用 Tushare 生成完整交易日历（包含未来窗口）
            if not is_offline_mode():
                days = calendar_service.get_from_tushare(start_date, end_date)
                if days:
                    self._write_trading_calendar_csv(file_path=file_path, trading_days=days)
                    result = TradingCalendarRefreshResult(
                        status="success",
                        row_count=len(days),
                        version_date=version_date,
                        time_range=time_range,
                        file_path=file_path,
                        source="tushare.trade_cal",
                        error=None,
                    )
                    return result.__dict__

            # 2) 离线/无 token：使用本地 index_daily 文件名派生交易日（仅在覆盖完整范围时允许）
            days_local = self.derive_trading_days_from_local_index_daily(
                start_date=start_date,
                end_date=end_date,
            )
            if days_local:
                time_range = f"{days_local[0]}~{days_local[-1]}"
                self._write_trading_calendar_csv(file_path=file_path, trading_days=days_local)
                result = TradingCalendarRefreshResult(
                    status="success",
                    row_count=len(days_local),
                    version_date=version_date,
                    time_range=time_range,
                    file_path=file_path,
                    source="local.index_daily",
                    error=None,
                )
                return result.__dict__

            msg = (
                "无法刷新交易日历："
                "离线模式或缺少 Tushare token，且本地 index_daily 不足以覆盖所需时间范围"
            )
            result = TradingCalendarRefreshResult(
                status="error",
                row_count=0,
                version_date=version_date,
                time_range=time_range,
                file_path=file_path,
                source="unavailable",
                error=msg,
            )
            return result.__dict__
        except DOWNLOAD_STATUS_REPORT_EXCEPTIONS as e:
            result = TradingCalendarRefreshResult(
                status="error",
                row_count=0,
                version_date=version_date,
                time_range="unknown",
                file_path=file_path,
                source="error",
                error=str(e),
            )
            return result.__dict__

    @staticmethod
    def _write_trading_calendar_csv(file_path: str, trading_days: list[str]) -> None:
        _helpers.write_trading_calendar_csv(file_path=file_path, trading_days=trading_days)

    @staticmethod
    def _refresh_trad_data_asset_index_for_trade_date(*, date: str) -> JsonDict:
        trade_date = str(date).replace("-", "")[:8]
        client: _Closable | None = None
        try:
            from zservices.data.trad_data_asset_index.index_service import (
                get_trad_data_asset_index_collection,
                upsert_trad_data_asset_index_for_trade_date,
            )

            raw_client, collection = get_trad_data_asset_index_collection(server_selection_timeout_ms=1000)
            client = cast(_Closable, raw_client)
            result = upsert_trad_data_asset_index_for_trade_date(
                collection=collection,
                trade_date=trade_date,
                unified_root="trad_data/unified",
                include_raw=True,
                include_derived=True,
            )
            return dict(result)
        except DOWNLOAD_ASSET_INDEX_REFRESH_EXCEPTIONS as exc:  # pragma: no cover - best effort
            return {
                "status": "skipped",
                "trade_date": trade_date,
                "upserted_count": 0,
                "indexed_files": 0,
                "error": f"{type(exc).__name__}:{exc}",
                "formal_consumer_changed": False,
            }
        finally:
            if client is not None:
                client.close()

    @staticmethod
    def _run_unified_metadata_recent_consistency_check(
        *,
        recent_days: int = 7,
        sample_symbols: int = 50,
        seed: int = 7,
        write_alerts: bool = True,
    ) -> JsonDict:
        """Run post-download raw/meta consistency diagnostics without blocking daily update."""
        try:
            from config.path_manager import get_path_manager
            from tools.diagnostics import unified_metadata_recent_consistency_check as consistency

            pm = get_path_manager()
            raw_root = pm.get_trad_data_root() / "unified" / "raw"
            metadata_root = Path(str(pm.get_data_dir("metadata"))).resolve()
            data_types = list(dict.fromkeys(STORAGE_MODE_CONFIG.keys()))

            report = consistency.run_recent_consistency_check(
                raw_root=raw_root,
                metadata_root=metadata_root,
                data_types=data_types,
                recent_days=int(recent_days),
                sample_symbols=int(sample_symbols),
                seed=int(seed),
            )

            consistency.RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
            consistency.OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
            consistency._atomic_write_json(consistency.OUT_LAST, report)
            consistency._atomic_write_json(
                consistency.OUT_HIST_DIR / f"{report['run_id']}.json",
                report,
            )

            raw_summary = report.get("summary")
            summary = _json_dict(raw_summary)
            findings_total = _int_value(summary.get("findings_total", 0))
            types_with_findings = _int_value(summary.get("types_with_findings", 0))
            status = "findings" if findings_total > 0 or types_with_findings > 0 else "ok"
            diag = {
                "generated": True,
                "status": status,
                "run_id": str(report.get("run_id") or ""),
                "output_path": str(consistency.OUT_LAST).replace("\\", "/"),
                "summary": {
                    "types_ok": _int_value(summary.get("types_ok", 0)),
                    "types_with_findings": types_with_findings,
                    "findings_total": findings_total,
                },
                "hard_gate": False,
            }

            if write_alerts and status == "findings":
                raw_per_type = report.get("per_type")
                per_type = _json_dict(raw_per_type)
                finding_types = [
                    key
                    for key, item in per_type.items()
                    if isinstance(item, dict) and str(item.get("status") or "") not in {"ok", ""}
                ]
                write_alert_fact(
                    level="warning",
                    source="data_download.metadata_consistency",
                    title="unified metadata 与 raw 文件近期不一致",
                    message=(
                        f"types_with_findings={types_with_findings}; "
                        f"findings_total={findings_total}"
                    ),
                    dedupe_key=f"unified_metadata_recent_consistency:{datetime.now().strftime('%Y-%m-%d')}",
                    evidence={
                        "summary": diag["summary"],
                        "finding_types": finding_types[:30],
                        "output_path": diag["output_path"],
                        "hard_gate": False,
                    },
                )

            return diag
        except DOWNLOAD_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - best effort
            diag = {
                "generated": False,
                "status": "error",
                "error": f"{type(exc).__name__}:{exc}",
                "hard_gate": False,
            }
            if write_alerts:
                try:
                    write_alert_fact(
                        level="warning",
                        source="data_download.metadata_consistency",
                        title="unified metadata 近期一致性检查执行失败",
                        message=str(diag["error"]),
                        dedupe_key=f"unified_metadata_recent_consistency_error:{datetime.now().strftime('%Y-%m-%d')}",
                        evidence=diag,
                    )
                except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                    logger.debug("emit_alert_metadata_consistency_failed", exc_info=True)
            return diag

    @staticmethod
    def derive_trading_days_from_local_index_daily(
        start_date: str,
        end_date: str,
    ) -> list[str]:
        return _helpers.derive_trading_days_from_local_index_daily(
            start_date=start_date,
            end_date=end_date,
        )

    def download_single_day(
        self,
        date: str,
        data_types: list[DataType] | None = None,
        force: bool = False,
        post_process_symbol: bool = True,
        *,
        post_process_daily: bool = True,
        retry_original_data_types: list[DataType] | None = None,
        check_cancelled: Callable[[], None] | None = None,
    ) -> JsonDict:
        """下载单日数据

        Args:
            date: 日期 (YYYY-MM-DD)
            data_types: 数据类型列表
            force: 强制下载（覆盖已有）
            post_process_symbol: 是否执行"日期快照 -> symbol 派生"后处理
            post_process_daily: 是否运行整日汇总、历史准备和全局收尾。独立定向请求关闭。
            retry_original_data_types: 日更缩窄重试前的完整范围，仅用于整日汇总。
            check_cancelled: 由调度任务提供的中断检查，超时后抛出异常。

        Returns:
            下载结果
        """
        _ensure_formal_write_lane()
        requested_data_types = data_types
        cancellation_options: _CancellationOptions = {}
        if check_cancelled is not None:
            cancellation_options["check_cancelled"] = check_cancelled
        if data_types is None:
            data_types = DAILY_UPDATE_DATA_TYPES

        # 非交易日直接跳过，不写入 DB（避免产生虚假 failed 记录）
        if not self.calendar.is_trading_day(date):
            logger.info(f"跳过非交易日: {date}")
            return {
                "status": "skipped",
                "date": date,
                "reason": "non_trading_day",
                "results": [],
            }

        snapshot_first_types: set[DataType] = {
            DataType.STOCK,
            DataType.STOCK_FUNDAMENTAL,
            DataType.SHARE_CAPITAL,
            DataType.FUND_DATA,
            DataType.ENHANCED_MONEY_FLOW,
            DataType.DRAGON_TIGER_LIST,
            DataType.INSTITUTIONAL_FLOW,
            DataType.STK_LIMIT,
            DataType.SUSPEND,
            DataType.ADJ_FACTOR,
            DataType.MARGIN,
            DataType.THS_DAILY,
            DataType.MONEYFLOW_IND_THS,
            DataType.MONEYFLOW_CNT_THS,
        }
        dual_storage_types: set[DataType] = {
            DataType.STOCK,
            DataType.STOCK_FUNDAMENTAL,
            DataType.SHARE_CAPITAL,
            DataType.ENHANCED_MONEY_FLOW,
            DataType.INSTITUTIONAL_FLOW,
            DataType.ADJ_FACTOR,
        }

        # 整日汇总按日期唯一，由日更流程维护。
        daily_update_id = None
        if post_process_daily and retry_original_data_types:
            daily_update_id = self.status_manager.start_daily_update(
                date=date,
                trigger_type="manual",
                data_types=retry_original_data_types,
                retrying_types=data_types,
            )
        elif post_process_daily:
            daily_update_id = self.status_manager.start_daily_update(
                date=date,
                trigger_type="manual",
                data_types=data_types,
            )

        results: JsonRows = []
        current_data_type: DataType | None = None
        daily_update_completed = False
        try:
            for data_type in data_types:
                if check_cancelled is not None:
                    check_cancelled()
                current_data_type = data_type
                history_bootstrap_diag: JsonDict | None = None
                try:
                    trade_date_yyyymmdd = date.replace("-", "")  # YYYY-MM-DD -> YYYYMMDD
                    effective_trade_date_yyyymmdd = trade_date_yyyymmdd
                    if data_type == DataType.INDEX_MINUTE_30M:
                        results.append(
                            {
                                "data_type": data_type.value,
                                "status": "skipped",
                                "reason": "idx_mins_permission_unavailable_retired",
                            }
                        )
                        current_data_type = None
                        continue

                    if data_type == DataType.CYQ_PERF:
                        cyq_symbols = self._load_base_stock_pool_symbols()
                        if not cyq_symbols:
                            raise ValueError(
                                "base stock pool unavailable for data_type="
                                f"{data_type.value} (formal daily cyq update requires stock_pool_manager output)"
                            )
                        if post_process_daily:
                            try:
                                history_bootstrap_diag = self._bootstrap_cyq_history_for_new_pool_symbols(
                                    trade_date=str(date),
                                    symbols=list(cyq_symbols),
                                    force=force,
                                    **cancellation_options,
                                )
                            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:  # pragma: no cover - best effort
                                history_bootstrap_diag = {
                                    "status": "failed",
                                    "trade_date": str(date),
                                    "error": str(exc),
                                }
                            if check_cancelled is not None:
                                check_cancelled()

                        download_result = self.facade.service.core.download_date_snapshot(
                            data_type=DataType.CYQ_PERF,
                            trade_date=trade_date_yyyymmdd,
                            force=force,
                            expected_symbols=list(cyq_symbols),
                            **cancellation_options,
                        )
                        if check_cancelled is not None:
                            check_cancelled()
                        download_status = getattr(
                            getattr(download_result, "status", None),
                            "value",
                            getattr(download_result, "status", None),
                        )
                        if post_process_symbol and str(download_status) == "completed":
                            self.facade.service.core.convert_date_snapshot_to_symbol_store(
                                DataType.CYQ_PERF,
                                trade_date=trade_date_yyyymmdd,
                                **cancellation_options,
                            )
                    else:
                        resolved_symbols = self.resolve_symbols_for_data_type(
                            data_type,
                            snapshot_first_types=snapshot_first_types,
                        )

                        if data_type in snapshot_first_types:
                            download_result = self.facade.service.core.download_date_snapshot(
                                data_type=data_type,
                                trade_date=effective_trade_date_yyyymmdd,
                                force=force,
                                **cancellation_options,
                            )
                            if check_cancelled is not None:
                                check_cancelled()

                        elif STORAGE_MODE_CONFIG.get(data_type) == "global_versioned":
                            download_result = self.facade.service.core.download_global_versioned(
                                data_type=data_type,
                                force=force,
                                **cancellation_options,
                            )
                            if check_cancelled is not None:
                                check_cancelled()
                        else:
                            if resolved_symbols is None:
                                raise ValueError(
                                    "symbol universe unavailable for data_type="
                                    f"{data_type.value} (see logs; placeholder symbols are retired on the formal path)"
                                )
                            range_start = datetime.strptime(date, "%Y-%m-%d")
                            if data_type == DataType.STOCK_TECHNICAL:
                                # 技术指标消费者需要约 252 个交易日；按有界
                                # symbol scope 重拉最近一年并增量合并，既能
                                # 修复历史缺口，范围仍限定为已有标的池。
                                range_start -= timedelta(days=365)
                            download_result = self.facade.service.core.download_data(
                                data_type=data_type,
                                symbols=resolved_symbols,
                                date_range=(
                                    range_start,
                                    datetime.strptime(date, "%Y-%m-%d"),
                                ),
                                **cancellation_options,
                            )
                            if check_cancelled is not None:
                                check_cancelled()

                            # 指数：额外维护 date snapshot（双存储持续更新）
                            if data_type == DataType.INDEX_DAILY:
                                snap = self.facade.service.core.download_date_snapshot(
                                    data_type=DataType.INDEX_DAILY,
                                    trade_date=trade_date_yyyymmdd,
                                    force=force,
                                    **cancellation_options,
                                )
                                if check_cancelled is not None:
                                    check_cancelled()
                                if getattr(getattr(snap, "status", None), "value", None) == "failed":
                                    raise RuntimeError(f"index_daily snapshot failed: {getattr(snap, 'error_message', '')}")
                                self.facade.service.core.convert_date_snapshot_to_symbol_store(
                                    DataType.INDEX_DAILY,
                                    trade_date=trade_date_yyyymmdd,
                                    **cancellation_options,
                                )

                    # IMPORTANT: UnifiedDataDownloadCore returns a DownloadResult object.
                    # Do NOT mark success if the core reports FAILED (even if no exception was thrown).
                    dr_status = getattr(download_result, "status", None)
                    dr_status_value = getattr(dr_status, "value", dr_status)
                    if str(dr_status_value) == "failed":
                        raise RuntimeError(
                            f"download_result.failed: data_type={data_type.value} date={date} "
                            f"error={getattr(download_result, 'error_message', '')}"
                        )

                    if post_process_symbol and data_type in dual_storage_types and str(dr_status_value) == "completed":
                        self.facade.service.core.convert_date_snapshot_to_symbol_store(
                            data_type,
                            trade_date=effective_trade_date_yyyymmdd,
                            **cancellation_options,
                        )

                    record_count = 0
                    meta = getattr(download_result, "metadata", None)
                    if isinstance(meta, dict):
                        record_count = int(meta.get("record_count", 0) or 0)

                    self.status_manager.record_download_attempt(
                        date=date,
                        data_type=data_type,
                        status="success",
                        record_count=record_count,
                    )
                    if daily_update_id is not None:
                        self.status_manager.update_daily_progress(
                            daily_update_id,
                            data_type=data_type,
                            status="success",
                            records=record_count,
                        )

                    row: JsonDict = {"data_type": data_type.value, "status": "success"}
                    if data_type == DataType.MARGIN:
                        row["requested_trade_date"] = str(date)
                        row["effective_trade_date"] = effective_trade_date_yyyymmdd
                    if data_type == DataType.CYQ_PERF and isinstance(history_bootstrap_diag, dict):
                        row["history_bootstrap"] = history_bootstrap_diag
                    results.append(row)
                    current_data_type = None

                except DOWNLOAD_SINGLE_TYPE_EXCEPTIONS as e:
                    if check_cancelled is not None:
                        check_cancelled()
                    self.status_manager.record_download_attempt(
                        date=date,
                        data_type=data_type,
                        status="failed",
                        error_msg=str(e),
                    )
                    if daily_update_id is not None:
                        self.status_manager.update_daily_progress(
                            daily_update_id,
                            data_type=data_type,
                            status="failed",
                            error=str(e),
                        )

                    fail_row: JsonDict = {
                        "data_type": data_type.value,
                        "status": "failed",
                        "error": str(e),
                    }
                    if data_type == DataType.MARGIN:
                        fail_row["requested_trade_date"] = str(date)
                        fail_row["effective_trade_date"] = effective_trade_date_yyyymmdd
                    if data_type == DataType.CYQ_PERF and history_bootstrap_diag is not None:
                        fail_row["history_bootstrap"] = history_bootstrap_diag
                    results.append(fail_row)
                    current_data_type = None

            if check_cancelled is not None:
                check_cancelled()
            failed_rows = [
                row
                for row in results
                if isinstance(row, dict) and row.get("status") == "failed"
            ]
            non_blocking_values = {dt.value for dt in DAILY_UPDATE_NON_BLOCKING_DATA_TYPES}
            default_daily_values = {dt.value for dt in DAILY_UPDATE_DATA_TYPES}
            selected_values = {dt.value for dt in data_types}
            default_daily_request = requested_data_types is None or is_full_daily_download_scope(
                selected_values, default_daily_values,
            )
            original_values = {dt.value for dt in retry_original_data_types or []}
            narrowed_retry = is_full_daily_download_scope(
                original_values, default_daily_values,
            ) and selected_values < original_values
            if not default_daily_request or narrowed_retry:
                non_blocking_values.discard(DataType.DRAGON_TIGER_LIST.value)
            non_blocking_failed_rows = [
                row
                for row in failed_rows
                if is_non_blocking_daily_download_failure(row, non_blocking_values=non_blocking_values)
            ]
            blocking_failed_rows = [
                row for row in failed_rows if row not in non_blocking_failed_rows
            ]
            final_status = (
                "completed"
                if not blocking_failed_rows
                and (not failed_rows or default_daily_request)
                else "failed"
            )
            if daily_update_id is not None:
                self.status_manager.complete_daily_update(daily_update_id, status=final_status)
            daily_update_completed = True
        # Cancellation-class signals must reach the caller. This boundary records
        # an interrupted terminal state only, then re-raises the original signal.
        except BaseException as exc:
            if not daily_update_completed:
                if current_data_type is not None:
                    try:
                        self.status_manager.record_download_attempt(
                            date=date,
                            data_type=current_data_type,
                            status="failed",
                            error_msg=f"interrupted:{type(exc).__name__}:{exc}",
                        )
                        if daily_update_id is not None:
                            self.status_manager.update_daily_progress(
                                daily_update_id,
                                data_type=current_data_type,
                                status="failed",
                                error=f"interrupted:{type(exc).__name__}:{exc}",
                            )
                    except DOWNLOAD_STATUS_REPORT_EXCEPTIONS:
                        _record_fallback(
                            "daily_update_interruption_progress_status_write_failed"
                        )
                        logger.warning(
                            "failed to record interrupted daily progress",
                            exc_info=True,
                        )
                if daily_update_id is not None:
                    try:
                        self.status_manager.complete_daily_update(daily_update_id, status="failed")
                        daily_update_completed = True
                    except DOWNLOAD_STATUS_REPORT_EXCEPTIONS:
                        _record_fallback(
                            "daily_update_interruption_completion_status_write_failed"
                        )
                        logger.warning(
                            "failed to mark interrupted daily update failed",
                            exc_info=True,
                        )
            raise

        if not post_process_daily:
            return {
                "date": date,
                "status": final_status,
                "results": results,
                "non_blocking_failed_types": [str(row.get("data_type") or "") for row in non_blocking_failed_rows],
                "blocking_failed_types": [str(row.get("data_type") or "") for row in blocking_failed_rows],
                "raw_snapshot_coverage_audit": {
                    "generated": False, "skipped": True, "reason": "standalone_targeted_request",
                },
                "unified_metadata_recent_consistency": {
                    "generated": False, "skipped": True, "reason": "standalone_targeted_request",
                },
                "trad_data_asset_index_refresh": {
                    "status": "skipped", "reason": "standalone_targeted_request",
                    "formal_consumer_changed": False,
                },
            }

        # Facts-only: raw snapshot coverage audit (daily, light lookback) for early detection of missing datasets.
        # Must not block the download flow.
        raw_cov: JsonDict = {"generated": False}
        try:
            from zservices.preflight.raw_snapshot_coverage_audit_service import (
                OUT_LAST_DEFAULT as RAW_SNAPSHOT_COVERAGE_LAST,
                generate_raw_snapshot_coverage_audit_report,
            )

            # A historical one-day repair must not overwrite the global
            # "latest" coverage SSOT.  The daily download entrypoint is also
            # used for backfills, and blindly writing with that date can make
            # a 2023 audit look current in runtime_data.  Generate the
            # facts-only report first, then publish it globally only when the
            # requested day is not older than the latest stock_daily snapshot.
            date_day = date.replace("-", "")[:8]
            rep = generate_raw_snapshot_coverage_audit_report(
                end_day=date_day,
                lookback_years=0.2,  # ~2-3 months window (cheap) for daily health checks
                write=False,
                cyq_expected_symbols=self._load_base_stock_pool_symbols(),
            )
            raw_summ = rep.get("summary")
            summ = _json_dict(raw_summ)
            latest_present_day = ""
            datasets = rep.get("datasets")
            if isinstance(datasets, list):
                for item in datasets:
                    row = _json_dict(item)
                    if str(row.get("key") or "") == "stock_daily_snapshot":
                        latest_present_day = str(row.get("latest_present_day") or "")
                        break
            # Missing identity is not permission to overwrite a valid latest
            # artifact: fail closed when the audit payload cannot establish
            # the current stock_daily frontier.
            publish_global = bool(latest_present_day) and date_day >= latest_present_day
            if publish_global:
                rep = generate_raw_snapshot_coverage_audit_report(
                    end_day=date_day,
                    lookback_years=0.2,
                    write=True,
                    cyq_expected_symbols=self._load_base_stock_pool_symbols(),
                )
                raw_summ = rep.get("summary")
                summ = _json_dict(raw_summ)
            raw_cov = {
                "generated": True,
                "status": str(rep.get("status") or ""),
                "output_path": (
                    str(RAW_SNAPSHOT_COVERAGE_LAST).replace("\\", "/")
                    if publish_global
                    else None
                ),
                "global_published": publish_global,
                "latest_present_day": latest_present_day or None,
                "missing_required_total": _int_value(summ.get("missing_required_total", 0)),
            }
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:  # pragma: no cover - best effort
            raw_cov = {"generated": False, "error": str(exc)}

        metadata_consistency: JsonDict = {"generated": False, "skipped": True}
        if post_process_symbol:
            metadata_consistency = self._run_unified_metadata_recent_consistency_check()

        if final_status == "completed":
            asset_index_refresh = self._refresh_trad_data_asset_index_for_trade_date(date=date)
        else:
            # A failed day may still have old files on disk. Do not publish
            # those files as a fresh date index after an incomplete download.
            asset_index_refresh = {
                "status": "skipped",
                "trade_date": str(date).replace("-", "")[:8],
                "upserted_count": 0,
                "indexed_files": 0,
                "reason": "download_failed",
                "formal_consumer_changed": False,
            }

        return {
            'date': date,
            'status': final_status,
            'results': results,
            "non_blocking_failed_types": [
                str(row.get("data_type") or "") for row in non_blocking_failed_rows
            ],
            "blocking_failed_types": [
                str(row.get("data_type") or "") for row in blocking_failed_rows
            ],
            "raw_snapshot_coverage_audit": raw_cov,
            "unified_metadata_recent_consistency": metadata_consistency,
            "trad_data_asset_index_refresh": asset_index_refresh,
        }

    def repair_recent_stock_daily_snapshot_gaps(
        self,
        *,
        end_date: str,
        lookback_trading_days: int = 10,
        max_repair_days: int = 5,
        force: bool = False,
        trace_id: str | None = None,
        write_alerts: bool = True,
        check_cancelled: Callable[[], None] | None = None,
    ) -> JsonDict:
        """Best-effort: 补齐最近 N 个交易日缺失的 STOCK 日线 date snapshot（不改变落盘口径）。

        业务语义（不造假）：
        - "缺口日"的判定只依赖交易日历：只有交易日才要求存在本地快照；
        - 补齐动作复用 UnifiedDataDownloadCore.download_date_snapshot()（核心下载入口），
          写入路径保持不变：stock/stock_daily/daily/{YYYYMMDD}_stock_daily.csv；
        - 默认不覆盖已有文件（force=False），确保历史数据格式/排序不受影响；
        - 若处于 offline mode，则只输出诊断，不做任何写盘/下载。

        说明：
        - 该能力用于"近期缺口"修复（例如某个交易日当天下载链路失败 / 任务没跑），
          避免 autogen/eval/backtest 因为单日缺口被迫 clamp end_date；
        - 不等价于"全量历史回填"，也不引入第二套下载语义（仍走核心下载器）。
        """
        from datetime import datetime as _dt
        from datetime import timedelta as _timedelta
        from pathlib import Path

        from zinfra.utils.atomic_file_writer import AtomicFileWriter

        diag: JsonDict = {
            "status": "skipped",
            "end_date": str(end_date),
            "lookback_trading_days": int(lookback_trading_days or 0),
            "max_repair_days": int(max_repair_days or 0),
            "force": bool(force),
            "offline_mode": bool(is_offline_mode()),
            "trading_days_checked": [],
            "missing_before": [],
            "attempted_days": [],
            "repaired_days": [],
            "still_missing_after": [],
            "error": None,
            "trace_id": str(trace_id) if trace_id else None,
            "facts_only": True,
            "source": "zservices.data.data_download_web_service",
        }

        # Guardrails: avoid huge loops.
        lb = int(lookback_trading_days or 0)
        lb = max(0, min(60, lb))
        mr = int(max_repair_days or 0)
        mr = max(0, min(60, mr))
        if lb <= 0:
            diag["status"] = "skipped"
            return diag

        try:
            end_iso = str(end_date).strip()
            end_dt = _dt.strptime(end_iso, "%Y-%m-%d")
        except ValueError as exc:
            diag["status"] = "failed"
            diag["error"] = f"invalid end_date: {exc}"
            return diag

        # To get the last N trading days, we need a reasonable calendar lookback window.
        # 90 calendar days is enough for N<=60 even across long holidays.
        start_iso = (end_dt - _timedelta(days=90)).strftime("%Y-%m-%d")
        trading_days: list[str] = []
        try:
            trading_days = self.calendar.get_trading_dates(start_iso, end_iso)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
            trading_days = []
            diag["calendar_error"] = str(exc)
        if not trading_days:
            diag["status"] = "failed"
            diag["error"] = "trading_days_unavailable:calendar_empty_or_unavailable"
            return diag

        last_days = trading_days[-lb:] if len(trading_days) >= lb else list(trading_days)
        diag["trading_days_checked"] = list(last_days)

        # Identify missing snapshot files.
        core = getattr(getattr(getattr(self, "facade", None), "service", None), "core", None)
        data_root = getattr(core, "data_root", None)
        if not isinstance(data_root, Path):
            data_root = Path("trad_data") / "unified" / "raw"

        def _yyyymmdd(iso: str) -> str:
            s = str(iso).replace("-", "")
            return s[:8]

        def _snap_path(iso: str) -> Path:
            td = _yyyymmdd(iso)
            return Path(data_root) / "stock" / "stock_daily" / "daily" / f"{td}_stock_daily.csv"

        missing = [d for d in last_days if self.calendar.is_trading_day(d) and not _snap_path(d).exists()]
        diag["missing_before"] = list(missing)

        if not missing:
            diag["status"] = "success"
            return diag

        if write_alerts:
            try:
                write_alert_fact(
                    level="warning",
                    source="data_gap_repair.stock_daily_snapshot",
                    title="发现 stock_daily 快照缺口（最近交易日）",
                    message=f"end_date={end_iso} missing_days={len(missing)} (lookback={lb})",
                    dedupe_key=f"stock_daily_missing_{end_iso}_{lb}",
                    evidence={"missing_days": missing[:10], "missing_days_count": len(missing)},
                )
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):  # pragma: no cover - best effort
                pass

        if bool(diag["offline_mode"]):
            diag["status"] = "skipped"
            diag["skip_reason"] = "offline_mode"
            diag["still_missing_after"] = list(missing)
            return diag

        if mr <= 0:
            # Detect-only mode (no repair attempts). Keep diagnostics explicit and avoid
            # writing a misleading "repair_failed" error alert.
            diag["status"] = "detected"
            diag["still_missing_after"] = list(missing)
            return diag

        # Attempt repair for up to max_repair_days missing days.
        # Prefer repairing the most recent missing days first (end_date-adjacent gaps are the most harmful).
        attempted = missing[-mr:] if mr > 0 else []
        diag["attempted_days"] = list(attempted)

        repaired: list[str] = []
        for d in attempted:
            if check_cancelled is not None:
                check_cancelled()
            try:
                td = _yyyymmdd(d)
                if core is None:
                    raise RuntimeError("unified_download_core unavailable")

                dr = core.download_date_snapshot(
                    data_type=DataType.STOCK,
                    trade_date=td,
                    force=bool(force),
                    **({"check_cancelled": check_cancelled} if check_cancelled is not None else {}),
                )
                if check_cancelled is not None:
                    check_cancelled()
                st = getattr(getattr(dr, "status", None), "value", getattr(dr, "status", None))
                if str(st) == "failed":
                    raise RuntimeError(getattr(dr, "error_message", "") or "download_date_snapshot failed")

                # Keep symbol-store derived data aligned with snapshot store.
                core.convert_date_snapshot_to_symbol_store(
                    DataType.STOCK,
                    trade_date=td,
                    **({"check_cancelled": check_cancelled} if check_cancelled is not None else {}),
                )

                if _snap_path(d).exists():
                    repaired.append(d)
            except DOWNLOAD_STATUS_REPORT_EXCEPTIONS as exc:
                # Best-effort: record and continue; do not hide failures.
                repair_errors_raw = diag.setdefault("repair_errors", [])
                if isinstance(repair_errors_raw, list):
                    repair_errors_raw.append({"date": d, "error": str(exc)})

        if check_cancelled is not None:
            check_cancelled()
        diag["repaired_days"] = list(repaired)

        still_missing = [d for d in missing if not _snap_path(d).exists()]
        diag["still_missing_after"] = list(still_missing)
        diag["status"] = "success" if not still_missing else "partial"

        # Best-effort: write one last SSOT file for audit/debug (not a dependency for business logic).
        try:
            import json

            out = Path("runtime_data") / "stock_daily_snapshot_gap_repair_last.json"
            AtomicFileWriter.write_text(
                out,
                json.dumps(diag, ensure_ascii=False, indent=2),
                encoding="utf-8",
                backup=False,
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):  # pragma: no cover - best effort
            pass

        if write_alerts and still_missing:
            try:
                repair_errors_for_alert = diag.get("repair_errors")
                write_alert_fact(
                    level="error",
                    source="data_gap_repair.stock_daily_snapshot",
                    title="stock_daily 快照缺口未能自动补齐",
                    message=f"end_date={end_iso} still_missing={len(still_missing)}",
                    dedupe_key=f"stock_daily_repair_failed_{end_iso}_{lb}",
                    evidence={
                        "still_missing_days": still_missing[:10],
                        "still_missing_days_count": len(still_missing),
                        "repair_errors": repair_errors_for_alert[:5]
                        if isinstance(repair_errors_for_alert, list)
                        else [],
                    },
                )
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):  # pragma: no cover - best effort
                pass

        return diag

    def repair_recent_required_open_day_snapshot_gaps(
        self,
        *,
        end_date: str,
        lookback_years: float = 0.2,
        max_repair_days: int = 5,
        force: bool = False,
        trace_id: str | None = None,
        write_alerts: bool = True,
        check_cancelled: Callable[[], None] | None = None,
        end_day_only: bool = False,
        resume_plan: JsonRows | None = None,
        record_plan: Callable[[JsonRows], None] | None = None,
    ) -> JsonDict:
        """Best-effort: 基于 raw_snapshot_coverage_audit 修复"required_each_open_day"数据集的近期缺口。

        业务语义（不造假、尽量不引入第二套口径）：
        - 缺口判定不自己扫盘推断，而是复用 `raw_snapshot_coverage_audit_service` 的事实审计结果；
        - 修复动作复用 UnifiedDataDownloadCore.download_date_snapshot（核心下载入口），不改落盘路径/格式；
        - 默认 force=False：只补齐缺口，不覆盖已有历史文件；
        - offline mode：只输出诊断，不做下载/写盘。

        为什么需要：
        - promotion_evidence / paper promotion 的 gates 依赖 `raw_snapshot_coverage_last.json`；
        - 当 required 数据集尾端缺口存在时（例如某天 fundamental/index/moneyflow 缺失），
          系统应优先自愈，而不是让上游"停在 propose_pause_and_investigate"且没人知道如何修。
        """
        import json
        from pathlib import Path

        from share.types import DataType
        from zinfra.utils.atomic_file_writer import AtomicFileWriter

        diag: JsonDict = {
            "status": "skipped",
            "end_date": str(end_date),
            "end_day": str(end_date).replace("-", "")[:8],
            "lookback_years": float(lookback_years or 0.0),
            "max_repair_days": int(max_repair_days or 0),
            "force": bool(force),
            "offline_mode": bool(is_offline_mode()),
            "trace_id": str(trace_id) if trace_id else None,
            "facts_only": True,
            "source": "zservices.data.data_download_web_service",
            "audit_before": None,
            "audit_after": None,
            "missing_required_total_before": None,
            "missing_required_total_after": None,
            "missing_required_end_day_keys": [],
            "planned_repairs": [],
            "attempted_repairs": [],
            "repair_errors": [],
        }
        missing_required_end_day_keys: list[str] = []
        planned_repairs: JsonRows = []
        attempted_repairs: JsonRows = []
        repair_errors: JsonRows = []
        warnings: list[str] = []
        diag["missing_required_end_day_keys"] = missing_required_end_day_keys
        diag["planned_repairs"] = planned_repairs
        diag["attempted_repairs"] = attempted_repairs
        diag["repair_errors"] = repair_errors

        # Guardrails: avoid huge loops.
        mr = int(max_repair_days or 0)
        mr = max(0, min(20, mr))
        if mr <= 0:
            diag["status"] = "skipped"
            return diag

        end_day = str(diag["end_day"])
        if len(end_day) != 8 or not end_day.isdigit():
            diag["status"] = "failed"
            diag["error"] = f"invalid end_date/end_day: {end_date!r}"
            return diag

        if is_offline_mode():
            diag.update(status="skipped", skip_reason="offline_mode")
            return diag

        # Optional CYQ universe; other repairs remain independent of it.
        expected_symbols = self._load_base_stock_pool_symbols()

        # Required dataset-key -> DataType mapping (SSOT: raw_snapshot_coverage_audit_service keys).
        key_to_dt: dict[str, DataType] = {
            "stock_daily_snapshot": DataType.STOCK,
            "stock_fundamental_snapshot": DataType.STOCK_FUNDAMENTAL,
            "share_capital_snapshot": DataType.SHARE_CAPITAL,
            "fund_flow_snapshot": DataType.FUND_DATA,
            "enhanced_moneyflow_snapshot": DataType.ENHANCED_MONEY_FLOW,
            "index_daily_snapshot": DataType.INDEX_DAILY,
            "ths_daily_snapshot": DataType.THS_DAILY,
            "ths_industry_moneyflow_snapshot": DataType.MONEYFLOW_IND_THS,
            "ths_concept_moneyflow_snapshot": DataType.MONEYFLOW_CNT_THS,
            "stk_limit_snapshot": DataType.STK_LIMIT,
            "suspend_snapshot": DataType.SUSPEND,
            "adj_factor_snapshot": DataType.ADJ_FACTOR,
            "cyq_perf_snapshot": DataType.CYQ_PERF,
        }

        def _summarize_audit(a: JsonDict | None) -> JsonDict | None:
            if not isinstance(a, dict) or not a:
                return None
            raw_summary = a.get("summary")
            summ: JsonDict = raw_summary if isinstance(raw_summary, dict) else {}
            return {
                "status": str(a.get("status") or ""),
                "generated_at": a.get("generated_at"),
                "missing_required_total": summ.get("missing_required_total"),
            }

        def _extract_required_missing_tail_days(a: JsonDict) -> dict[str, list[str]]:
            """Return dataset_key -> missing_tail_sample (only for required_each_open_day)."""
            out: dict[str, list[str]] = {}
            ds = a.get("datasets")
            if not isinstance(ds, list):
                return out
            for item in ds:
                if not isinstance(item, dict):
                    continue
                if item.get("required_each_open_day") is not True:
                    continue
                key = str(item.get("key") or "")
                if not key:
                    continue
                tail = item.get("missing_tail_sample")
                if isinstance(tail, list) and tail:
                    out[key] = [str(x) for x in tail if str(x)]
            return out

        # Step-1: refresh audit (facts-only SSOT).
        audit: JsonDict | None = None
        try:
            from zservices.preflight.raw_snapshot_coverage_audit_service import generate_raw_snapshot_coverage_audit_report

            audit = _json_dict(
                generate_raw_snapshot_coverage_audit_report(
                    end_day=end_day,
                    lookback_years=float(lookback_years or 0.2),
                    write=True,
                    cyq_expected_symbols=expected_symbols,
                )
            )
        except DOWNLOAD_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - best effort
            diag["status"] = "failed"
            diag["error"] = f"audit_generation_failed:{exc}"
            return diag

        diag["audit_before"] = _summarize_audit(audit)
        try:
            diag["missing_required_total_before"] = _int_value(
                _json_dict((audit or {}).get("summary")).get("missing_required_total", 0)
            )
        except (TypeError, ValueError):
            diag["missing_required_total_before"] = None

        if audit is None or audit.get("status") != "success":
            diag["status"] = "failed"
            audit_error = audit.get("error") if audit is not None else None
            diag["error"] = f"audit_before_unavailable:{audit_error or 'coverage_audit_failed'}"
            return diag

        missing_by_key = _extract_required_missing_tail_days(audit)
        # Bound distinct days, keeping all mapped gaps on each selected day.
        repair_pairs = {
            (key, day)
            for key, days in missing_by_key.items()
            if key in key_to_dt
            for day in days
            if len(day) == 8 and day.isdigit() and (not end_day_only or day == end_day)
        }
        if resume_plan is not None:
            repair_pairs = set()
            for row in resume_plan:
                key = str(row.get("dataset_key") or "")
                day = str(row.get("day") or "")
                if (
                    key not in key_to_dt
                    or row.get("data_type") != key_to_dt[key].value
                    or len(day) != 8 or not day.isdigit() or day > end_day
                ):
                    raise ValueError("invalid_required_snapshot_resume_plan")
                repair_pairs.add((key, day))
            if len({day for _, day in repair_pairs}) > mr:
                raise ValueError("required_snapshot_resume_plan_exceeds_budget")
        repair_days = set(sorted({day for _, day in repair_pairs})[-mr:])

        # Dependency ordering: share_capital snapshot is derived from stock_fundamental snapshot,
        # so always attempt fundamental first for the same trade day when both are planned.
        def _prio(dataset_key: str) -> int:
            if dataset_key == "stock_fundamental_snapshot":
                return 0
            if dataset_key == "share_capital_snapshot":
                return 1
            return 2

        repair_plan = sorted(
            ((key, day) for key, day in repair_pairs if day in repair_days),
            key=lambda pair: (pair[1], _prio(pair[0]), pair[0]),
        )
        planned_repairs[:] = [
            {"dataset_key": k, "day": d, "data_type": key_to_dt[k].value} for k, d in repair_plan
        ]

        remaining_repairs = planned_repairs.copy()
        if record_plan is not None:
            record_plan(remaining_repairs.copy())

        # Step-2: attempt repairs via the core downloader.
        from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
        from zservices.data.gap_analysis_service import get_gap_analysis_service

        core = UnifiedDataDownloadCore(gap_analysis_service=get_gap_analysis_service())
        for position, (key, d) in enumerate(repair_plan):
            if check_cancelled is not None:
                check_cancelled()
            dt = key_to_dt[key]
            try:
                if dt == DataType.CYQ_PERF:
                    res = core.download_date_snapshot(
                        dt,
                        trade_date=str(d),
                        force=bool(force),
                        expected_symbols=expected_symbols,
                        **({"check_cancelled": check_cancelled} if check_cancelled is not None else {}),
                    )
                else:
                    res = core.download_date_snapshot(
                        dt,
                        trade_date=str(d),
                        force=bool(force),
                        expected_symbols=None,
                        **({"check_cancelled": check_cancelled} if check_cancelled is not None else {}),
                    )
                if check_cancelled is not None:
                    check_cancelled()
                meta = getattr(res, "metadata", None) or {}
                attempt: JsonDict = {
                    "dataset_key": str(key),
                    "day": str(d),
                    "data_type": dt.value,
                    "status": getattr(getattr(res, "status", None), "value", None),
                    "error": getattr(res, "error_message", None),
                    "relative_path": meta.get("relative_path") if isinstance(meta, dict) else None,
                }

                # Keep dual storages consistent when available (same-day overwrite; does not drop history).
                # This only runs on the rare path when a missing snapshot day is detected.
                try:
                    status = str(attempt.get("status") or "")
                    if status == "completed":
                        conv = core.convert_date_snapshot_to_symbol_store(
                            dt,
                            trade_date=str(d),
                            **({"check_cancelled": check_cancelled} if check_cancelled is not None else {}),
                        )
                        attempt["symbol_store_update"] = conv if isinstance(conv, dict) else {"status": "unknown"}
                    else:
                        attempt["symbol_store_update"] = {"status": "skipped", "reason": "snapshot_not_completed"}
                except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:  # pragma: no cover - best effort
                    attempt["symbol_store_update"] = {"status": "failed", "error": str(exc)}

                attempted_repairs.append(
                    {
                        **attempt,
                    }
                )
            except DOWNLOAD_STATUS_REPORT_EXCEPTIONS as exc:
                repair_errors.append(
                    {"dataset_key": str(key), "day": str(d), "data_type": dt.value, "error": str(exc)}
                )
                continue

            if check_cancelled is not None:
                check_cancelled()
            if (
                record_plan is not None
                and attempt["status"] == "completed"
                and _json_dict(attempt.get("symbol_store_update")).get("status") in {"success", "skipped"}
            ):
                # Persist only after the raw snapshot and its symbol projection finish.
                remaining_repairs.remove(planned_repairs[position])
                record_plan(remaining_repairs.copy())

        if check_cancelled is not None:
            check_cancelled()
        # Step-3: re-audit to determine if end_day is still missing (hard signal).
        audit2: JsonDict | None = None
        try:
            from zservices.preflight.raw_snapshot_coverage_audit_service import generate_raw_snapshot_coverage_audit_report

            audit2 = _json_dict(
                generate_raw_snapshot_coverage_audit_report(
                    end_day=end_day,
                    lookback_years=float(lookback_years or 0.2),
                    write=True,
                    cyq_expected_symbols=expected_symbols,
                )
            )
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:  # pragma: no cover - best effort
            audit2 = None
            warnings.append(f"audit_after_failed:{exc}")
            diag["warnings"] = warnings

        if check_cancelled is not None:
            check_cancelled()
        diag["audit_after"] = _summarize_audit(audit2)
        if audit2 is None or audit2.get("status") != "success":
            # Keep the last verified repair receipt on disk when the new audit fails.
            diag["status"] = "failed"
            audit_error = audit2.get("error") if audit2 is not None else None
            diag["error"] = f"audit_after_unavailable:{audit_error or 'coverage_audit_failed'}"
            return diag

        try:
            diag["missing_required_total_after"] = _int_value(
                _json_dict(audit2.get("summary")).get("missing_required_total", 0)
            )
        except (TypeError, ValueError):
            diag["missing_required_total_after"] = None

        missing_after = _extract_required_missing_tail_days(audit2)
        missing_required_end_day_keys[:] = sorted(key for key, days in missing_after.items() if end_day in days)
        diag["status"] = "partial" if missing_required_end_day_keys else "success"
        # A queued health repair owns the entire frozen plan, including the
        # symbol-store writes. Raw coverage alone cannot prove it completed.
        if record_plan is not None and (repair_errors or any(
            row.get("status") != "completed"
            or _json_dict(row.get("symbol_store_update")).get("status") not in {"success", "skipped"}
            for row in attempted_repairs
        )):
            diag["status"] = "partial"
            diag["error"] = "required_snapshot_repair_attempt_failed"


        # Serialize the check and replace so a queued older run cannot rewind latest.
        out = Path("runtime_data") / "required_open_day_snapshot_gap_repair_last.json"
        ssot_write: JsonDict = {"attempted": False, "path": out.as_posix(), "ok": False, "error": None}
        diag["ssot_write"] = ssot_write
        try:
            from zinfra.utils.process_lock import acquire_process_lock

            lock_path = out.parent / "tmp" / "locks" / f"{out.name}.lock"
            lock = acquire_process_lock(path=str(lock_path), timeout_seconds=5.0)
            try:
                if check_cancelled is not None:
                    check_cancelled()
                try:
                    current = _json_dict(json.loads(out.read_text(encoding="utf-8")))
                except (FileNotFoundError, UnicodeDecodeError, json.JSONDecodeError):
                    current = {}
                current_end = _normalize_day_token(current.get("end_day") or current.get("end_date"))
                if current_end and current_end > end_day:
                    ssot_write.update(status="skipped_older_as_of", retained_end_day=current_end)
                else:
                    ssot_write.update(attempted=True, ok=True, status="written")
                    payload = json.dumps(diag, ensure_ascii=False, indent=2, default=str) + "\n"
                    AtomicFileWriter.write_text(out, payload, encoding="utf-8", backup=False)
            finally:
                lock.release()
        except TimeoutError:
            raise
        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
            ssot_write.update(ok=False, status="failed", error=str(exc))

        if write_alerts and missing_required_end_day_keys:
            try:
                write_alert_fact(
                    level="error",
                    source="data_gap_repair.required_open_day",
                    title="required open-day 快照缺口仍存在（尾端）",
                    message=f"end_day={end_day} missing_keys={len(missing_required_end_day_keys)}",
                    dedupe_key=f"required_open_day_missing_{end_day}",
                    evidence={
                        "missing_required_end_day_keys": missing_required_end_day_keys,
                        "missing_required_total_after": diag.get("missing_required_total_after"),
                    },
                )
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):  # pragma: no cover
                pass

        return diag

    # NOTE: 旧的"检测/补充缺失数据（<=10天）"通用入口已删除（避免第二套缺口语义）。
    # 新增的 repair_recent_stock_daily_snapshot_gaps 只针对 stock_daily 快照的"近期缺口"
    # 做 best-effort 修复，且始终复用核心下载器（同一路真相源）。

    def get_download_history(self, days: int = 7) -> JsonRows:
        """获取下载历史

        约束（fail-fast 但不破坏 UI）：
        - 默认不抛异常以保证 UI 可用；
        - 但一旦发生错误，必须显式返回一条 `status=error` 记录，避免 UI 把错误误当成"暂无记录"。

        Args:
            days: 查询天数

        Returns:
            下载历史列表（列表元素为 dict；出错时返回单条 error 记录）
        """
        try:
            return self.status_manager.get_download_history(days=days, include_raw_audit=True)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"获取下载历史失败: {e}", exc_info=True)
            now = datetime.now()
            return [
                {
                    "date": now.strftime("%Y-%m-%d"),
                    "status": "error",
                    "updated": False,
                    "trigger_type": "error",
                    "update_time": now.strftime("%Y-%m-%d %H:%M:%S"),
                    "details": [
                        {
                            "type": "download_history",
                            "status": "failed",
                            "records": 0,
                            "error": str(e),
                        }
                    ],
                    "error": str(e),
                }
            ]

    def check_need_initial_download(self) -> JsonDict:
        """检查是否需要初始数据下载

        通过检查每日数据类型是否有至少3年历史数据

        Returns:
            dict: {
                "status": str,  # success/no_data/error（用于 UI 显式展示）
                "need_download": bool,  # 是否需要下载
                "three_years_ago": str,  # 3年前的日期
                "earliest_date": str | None,  # 最早的数据日期
                "days_diff": int  # 距今天数
            }
        """
        try:
            # 计算3年前的日期
            today = datetime.now()
            three_years_ago = (today - timedelta(days=1095)).strftime('%Y-%m-%d')

            # Align the readiness hint with the UI's default initial-download set.
            # Optional bounded data (for example cyq_perf) must not keep this
            # default readiness hint permanently red.
            required_types = [
                data_type
                for data_type in DAILY_UPDATE_DATA_TYPES
                if data_type not in D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES
            ]
            earliest_dates: list[str] = []
            ssot_missing_types: list[str] = []
            invalid_metadata_types: list[str] = []
            types_needing_download: list[str] = []
            earliest_date_by_type: dict[str, str | None] = {}
            for data_type in required_types:
                try:
                    # SSOT-first：从 unified metadata 索引推断最早日期（避免 legacy 扫描器依赖）
                    try:
                        dt = DataType.from_string(str(getattr(data_type, "value", data_type)))
                    except (TypeError, ValueError):
                        dt = data_type

                    meta_path = self.metadata_manager.metadata_root / f"{dt.value.lower()}.meta.json"
                    if meta_path.exists():
                        import json

                        md = json.loads(meta_path.read_text(encoding="utf-8"))
                        mode = str(md.get("storage_mode") or "")

                        def _iso_from_yyyymmdd(v: str | None) -> str | None:
                            s = str(v or "").strip().replace("-", "")
                            if len(s) >= 8 and s[:8].isdigit():
                                s = s[:8]
                                return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
                            return None

                        earliest: str | None = None
                        if mode in {"symbol_based", "event_based"}:
                            idx = md.get("symbol_index") or {}
                            if isinstance(idx, dict):
                                start_date_values = [
                                    _iso_from_yyyymmdd(v.get("start_date"))
                                    for v in idx.values()
                                    if isinstance(v, dict)
                                ]
                                start_date_strings = [
                                    value for value in start_date_values if isinstance(value, str)
                                ]
                                if start_date_strings:
                                    earliest = min(start_date_strings)
                        elif mode in {"date_based", "period_based"}:
                            idx = md.get("date_index") or {}
                            if isinstance(idx, dict) and idx:
                                date_keys = [k for k in idx.keys() if isinstance(k, str)]
                                if date_keys:
                                    earliest = _iso_from_yyyymmdd(min(date_keys))
                        elif mode == "global_versioned":
                            idx = md.get("version_index") or {}
                            if isinstance(idx, dict) and idx:
                                version_keys = [k for k in idx.keys() if isinstance(k, str)]
                                if version_keys:
                                    earliest = _iso_from_yyyymmdd(min(version_keys))

                        data_type_value = str(dt.value)
                        earliest_date_by_type[data_type_value] = earliest
                        if earliest:
                            earliest_dates.append(earliest)
                            earliest_dt = datetime.strptime(earliest, '%Y-%m-%d')
                            if (today - earliest_dt).days < 1095:
                                types_needing_download.append(data_type_value)
                        else:
                            invalid_metadata_types.append(data_type_value)
                            types_needing_download.append(data_type_value)
                        continue

                    # B2：不再 fallback legacy。记录缺失类型，供 UI 显式展示/排障。
                    data_type_value = str(dt.value)
                    earliest_date_by_type[data_type_value] = None
                    ssot_missing_types.append(data_type_value)
                    types_needing_download.append(data_type_value)
                except (OSError, JSONDecodeError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                    logger.debug(f"获取 {getattr(data_type, 'value', data_type)} 最早日期失败: {e}")
                    data_type_value = str(getattr(data_type, "value", data_type))
                    earliest_date_by_type[data_type_value] = None
                    invalid_metadata_types.append(data_type_value)
                    types_needing_download.append(data_type_value)
                    continue

            if not earliest_dates:
                # 没有任何数据，需要初始下载（显式 no_data，避免误判为"已覆盖"）
                return {
                    "status": "error" if ssot_missing_types else "no_data",
                    "need_download": True,
                    "three_years_ago": three_years_ago,
                    "earliest_date": None,
                    "days_diff": 0,
                    "ssot_missing_types": ssot_missing_types,
                    "invalid_metadata_types": sorted(set(invalid_metadata_types)),
                    "types_needing_download": sorted(set(types_needing_download)),
                    "earliest_date_by_type": earliest_date_by_type,
                }

            # 找出最早的日期
            earliest_date = min(earliest_dates)

            # 计算距今天数
            earliest_dt = datetime.strptime(earliest_date, '%Y-%m-%d')
            days_diff = (today - earliest_dt).days

            # Every required type must independently reach the requested start
            # boundary. A global minimum lets one old dataset hide all newer ones.
            types_needing_download = sorted(set(types_needing_download))
            need_download = bool(types_needing_download)

            return {
                "status": "success",
                "need_download": need_download,
                "three_years_ago": three_years_ago,
                "earliest_date": earliest_date,
                "days_diff": days_diff,
                "ssot_missing_types": ssot_missing_types,
                "invalid_metadata_types": sorted(set(invalid_metadata_types)),
                "types_needing_download": types_needing_download,
                "earliest_date_by_type": earliest_date_by_type,
            }

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"检查初始下载需求失败: {e}", exc_info=True)
            # 出错时保守返回需要下载，但必须显式标记 error（避免 UI 静默当作 no_data）
            three_years_ago = (datetime.now() - timedelta(days=1095)).strftime("%Y-%m-%d")
            return {
                "status": "error",
                "need_download": True,
                "three_years_ago": three_years_ago,
                "earliest_date": None,
                "days_diff": 0,
                "error": str(e),
            }


def configure_web_service(provider: Callable[[], DataDownloadWebService]) -> None:
    """由组合根注入唯一的 DataDownloadWebService provider。"""
    global _configured_web_service_provider

    with _WEB_SERVICE_LOCK:
        _configured_web_service_provider = provider


def clear_configured_web_service_for_tests() -> None:
    """仅供测试隔离组合根注入的下载 Web facade。"""
    global _configured_web_service_provider

    with _WEB_SERVICE_LOCK:
        _configured_web_service_provider = None


def get_web_service() -> DataDownloadWebService:
    """返回组合根配置的下载 Web singleton，不在模块内构造或缓存。"""
    with _WEB_SERVICE_LOCK:
        provider = _configured_web_service_provider
    if provider is not None:
        return provider()
    raise RuntimeError(
        "DataDownloadWebService 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )
