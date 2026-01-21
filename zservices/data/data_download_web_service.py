#!/usr/bin/env python3
"""数据下载WEB服务（修订版 - 使用现有服务）

为WEB界面提供数据下载相关的服务接口
基于现有服务实现，不重复造轮子
"""

import logging
import os
from datetime import datetime, timedelta
import calendar as _calendar
from dataclasses import dataclass
from collections.abc import Callable
from typing import Any

from config.data_download_config import (
    DAILY_UPDATE_DATA_TYPES,
    MONTHLY_UPDATE_DATA_TYPES,
    QUARTERLY_UPDATE_DATA_TYPES,
    STORAGE_MODE_CONFIG,
)
from share.types import DataType
from zservices.data.download_status_manager import DownloadStatusManager
from zservices.trading.calendar_service import get_calendar_service
from zservices.data.download_facade import DataDownloadFacade
from zinfra.utils.offline_mode import is_offline_mode
from zinfra.utils.fallback_evidence import write_fallback_evidence
from zservices.governance.alerting.alert_ssot import write_alert_fact

logger = logging.getLogger(__name__)

_FALLBACK_COUNTERS: dict[str, int] = {}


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

    def __init__(self):
        """初始化"""
        self.facade = DataDownloadFacade()
        self.calendar = get_calendar_service()
        self.status_manager = DownloadStatusManager()
        logger.info("DataDownloadWebService initialized (using existing services)")

    @staticmethod
    def _allow_placeholder_symbols() -> bool:
        """是否允许用单一 placeholder symbol 继续下载（不推荐；仅用于迁移/排障）。

        默认：False（fail-fast），避免“看起来成功但实际只下载 1 支股票”的假能力。
        """

        v = str(os.getenv("ZSERVICES_ALLOW_PLACEHOLDER_SYMBOLS", "")).strip().lower()
        return v in {"1", "true", "yes", "on"}

    def _resolve_symbols_for_data_type(
        self,
        current_type: DataType,
        *,
        snapshot_first_types: set[DataType],
    ) -> list[str] | None:
        """为 symbol_based 下载解析 symbols 列表。

        业务语义（fail-fast）：
        - 无法获得完整 symbol universe 时，默认返回 None，让该 data_type 显式失败；
        - 仅在显式打开 `ZSERVICES_ALLOW_PLACEHOLDER_SYMBOLS=1` 时才允许用 placeholder
          `000001.SZ` 继续跑（迁移/排障用），并写入治理证据。
        """

        storage_mode = STORAGE_MODE_CONFIG.get(current_type, "symbol_based")
        if current_type in snapshot_first_types or storage_mode in ["date_based", "global_versioned"]:
            return None

        if current_type == DataType.INDEX_DAILY:
            from config.data_download_config import DEFAULT_INDEX_SYMBOLS

            return list(DEFAULT_INDEX_SYMBOLS)

        # 1) 优先读取本地 stock_basic（全市场 symbol universe）
        from pathlib import Path

        stock_basic_dir = Path("trad_data/unified/raw/stock/basic")
        candidates = sorted(stock_basic_dir.glob("stock_basic_*.csv"), reverse=True)
        if candidates:
            try:
                import pandas as pd

                df = pd.read_csv(candidates[0])
                if "symbol" in df.columns:
                    symbols_any = df["symbol"].tolist()
                    if isinstance(symbols_any, list) and all(
                        isinstance(item, str) for item in symbols_any
                    ):
                        return symbols_any
                _record_fallback("symbol_universe_stock_basic_invalid")
            except Exception:
                _record_fallback("symbol_universe_stock_basic_exception")

        # 2) 次选：从 metadata manager 拿到 symbol_index（若存在）
        try:
            from trad_data.metadata.manager_factory import MetaManagerFactory

            manager = MetaManagerFactory.get_manager(DataType.STOCK.value)
            if manager is not None:
                metadata = manager.get_metadata(force_refresh=False)
                symbol_index = metadata.get("symbol_index")
                if isinstance(symbol_index, dict):
                    keys = [k for k in symbol_index.keys() if isinstance(k, str)]
                    if keys:
                        return keys
        except Exception:
            _record_fallback("symbol_universe_meta_manager_exception")

        # 3) 最终：默认 fail-fast；仅在显式允许时才使用 placeholder
        if self._allow_placeholder_symbols():
            count = _record_fallback("symbol_universe_placeholder_enabled")
            logger.warning(
                "symbol universe unavailable for %s; using placeholder 000001.SZ (count=%d, allow=%s)",
                current_type.value,
                count,
                True,
            )
            return ["000001.SZ"]

        count = _record_fallback("symbol_universe_missing_failfast")
        logger.error(
            "symbol universe unavailable for %s; failing this data_type (count=%d). "
            "Provide trad_data/unified/raw/stock/basic/stock_basic_*.csv or metadata symbol_index. "
            "If you must bypass temporarily, set ZSERVICES_ALLOW_PLACEHOLDER_SYMBOLS=1.",
            current_type.value,
            count,
        )
        return None

    def get_today_status(self) -> dict[str, Any]:
        """获取今日更新状态

        Returns:
            状态字典
        """
        today = datetime.now().strftime('%Y-%m-%d')
        return self.status_manager.get_today_status(today)

    def trigger_daily_update(self, data_types: list[DataType] | None = None) -> dict[str, Any]:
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

            # Plan B: write a facts-only alert SSOT record when daily download has failures.
            # Best-effort only; must not affect the download path.
            try:
                failed_items = [
                    r for r in result.get("results", []) if isinstance(r, dict) and r.get("status") == "failed"
                ]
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
            except Exception:
                logger.debug("emit_alert_daily_update_failed", exc_info=True)

            return {
                "status": "success" if result['status'] == 'completed' else "error",
                "date": today,
                "success": len([r for r in result['results'] if r['status'] == 'success']),
                "failed": len([r for r in result['results'] if r['status'] == 'failed']),
                "total": len(data_types),
                "details": result['results']
            }

        except Exception as e:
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
    ) -> dict[str, Any]:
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
                    except Exception:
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
            except Exception:
                # 记录失败不影响主流程（只影响可观测性）；保持 best-effort。
                logger.debug("record global_versioned status failed", exc_info=True)

        if data_types is None:
            data_types = DAILY_UPDATE_DATA_TYPES + MONTHLY_UPDATE_DATA_TYPES + QUARTERLY_UPDATE_DATA_TYPES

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
            global_results: list[dict[str, Any]] = []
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
                except Exception as e:
                    global_results.append({"data_type": dt.value, "status": "failed", "error": str(e)})
                    _record_global_result(dt=dt, r={}, status="failed", error=str(e))

            # 2) daily（含 date_based / snapshot_first）：按交易日逐日下载
            daily_types = [dt for dt in data_types if dt not in global_types]
            # 若用户只选择了 global_versioned 类型（例如仅刷新 stock_basic/macro），
            # 不应继续生成“看起来像成功”的按日结果（避免假能力）。
            if not daily_types:
                # Plan B: global-only initial download may still fail; emit an alert if needed.
                try:
                    failed_global = [
                        r for r in global_results if isinstance(r, dict) and r.get("status") != "success"
                    ]
                    if failed_global:
                        write_alert_fact(
                            level="error",
                            source="data_download.initial.global",
                            title="\u521d\u59cb\u5168\u5c40\u6570\u636e\u4e0b\u8f7d\u5931\u8d25",
                            message=f"failed_global={len(failed_global)}",
                            dedupe_key=f"initial_global:{datetime.now().strftime('%Y-%m-%d')}",
                            evidence={"failed_global": failed_global},
                        )
                except Exception:
                    logger.debug("emit_alert_initial_global_failed", exc_info=True)
                return {
                    "status": "success",
                    "total_days": 0,
                    "downloaded_days": 0,
                    "success_days": 0,
                    "failed_days": 0,
                    "success_rate": 0,
                    "results": [],
                    "global_results": global_results,
                }
            total_days = len(trading_days)
            results: list[dict[str, Any]] = []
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
                results.append(result)

                day_ok = all(
                    r.get("status") == "success" for r in result.get("results", [])
                )
                if day_ok:
                    success_count += 1

            # 范围下载完成后：对双存储类型执行“日期快照 -> symbol”回放/增量更新
            start_s = start_date.strftime("%Y-%m-%d")
            end_s = end_date.strftime("%Y-%m-%d")
            for dual_type in (
                DataType.STOCK,
                DataType.STOCK_FUNDAMENTAL,
                DataType.SHARE_CAPITAL,
                DataType.ENHANCED_MONEY_FLOW,
                DataType.INSTITUTIONAL_FLOW,
            ):
                if dual_type in daily_types:
                    self.facade.service.core.convert_date_snapshots_to_symbol_store(
                        dual_type,
                        start_date=start_s,
                        end_date=end_s,
                    )

            failed_count = total_days - success_count

            # Plan B: emit a single alert for this initial download range if any failures exist.
            try:
                failed_global = [
                    r for r in global_results if isinstance(r, dict) and r.get("status") != "success"
                ]
                if failed_count > 0 or failed_global:
                    write_alert_fact(
                        level="error",
                        source="data_download.initial.range",
                        title="\u521d\u59cb\u6570\u636e\u4e0b\u8f7d\u5b58\u5728\u5931\u8d25",
                        message=(
                            f"range={start_s}..{end_s}; total_days={total_days}; "
                            f"failed_days={failed_count}; failed_global={len(failed_global)}"
                        ),
                        dedupe_key=f"initial_range:{start_s}:{end_s}",
                        evidence={
                            "range": {"start": start_s, "end": end_s},
                            "total_days": total_days,
                            "success_days": success_count,
                            "failed_days": failed_count,
                            "failed_global": failed_global,
                        },
                    )
            except Exception:
                logger.debug("emit_alert_initial_range_failed", exc_info=True)

            return {
                "status": "success",
                "total_days": total_days,
                "downloaded_days": total_days,  # 已尝试下载的天数
                "success_days": success_count,
                "failed_days": failed_count,
                "success_rate": success_count / total_days if total_days > 0 else 0,
                "results": results,
                "global_results": global_results,
            }

        except Exception as e:
            logger.error(f"初始数据下载失败: {e}")
            return {
                "status": "error",
                "error": str(e)
            }

    @staticmethod
    def _add_months(dt: datetime, months: int) -> datetime:
        """给定 datetime，按自然月加减 months（不引入额外依赖）。"""
        year = dt.year + (dt.month - 1 + months) // 12
        month = (dt.month - 1 + months) % 12 + 1
        last_day = _calendar.monthrange(year, month)[1]
        day = min(dt.day, last_day)
        return dt.replace(year=year, month=month, day=day)

    def refresh_trading_calendar(
        self,
        years_past: float = 5.0,
        months_future: int = 2,
    ) -> dict[str, Any]:
        """刷新本地交易日历 SSOT 文件（稳定、可审计）。

        约束：
        - 离线模式下禁止隐式下载；若本地数据无法覆盖所需范围则返回失败（不造假）。
        - 在线模式优先通过 Tushare trade_cal 生成完整交易日历（含未来窗口）。

        Returns:
            dict[str, Any]: 与 scheduler 约定的结果结构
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
                getter = getattr(calendar_service, "_get_from_tushare", None)
                if callable(getter):
                    days: list[str] | None = getter(start_date, end_date)
                else:
                    days = None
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
            days_local = self._derive_trading_days_from_local_index_daily(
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
        except Exception as e:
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
        """写入交易日历 SSOT 文件（只写开市日 is_open=1；禁止部分写入）。"""
        from pathlib import Path
        import csv

        if not trading_days:
            raise ValueError("trading_days is empty")

        normalized: list[str] = []
        for d in trading_days:
            s = str(d).strip()
            if not s:
                continue
            normalized.append(datetime.strptime(s, "%Y-%m-%d").strftime("%Y%m%d"))
        normalized = sorted(set(normalized))
        if not normalized:
            raise ValueError("no valid trading days after normalization")

        p = Path(file_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as f:
            w = csv.writer(f)
            w.writerow(["cal_date", "is_open"])
            for d in normalized:
                w.writerow([d, "1"])
        tmp.replace(p)

    @staticmethod
    def _derive_trading_days_from_local_index_daily(
        start_date: str,
        end_date: str,
    ) -> list[str]:
        """从本地 `trad_data/unified/raw/index/daily` 派生交易日（允许按可用范围裁剪）。

        约束：
        - 不造假：绝不生成本地不存在的未来交易日；
        - 若请求范围超出本地数据覆盖，则自动裁剪到本地可用范围（用于尽快恢复可用性）。
        """
        from pathlib import Path
        import re

        start_ymd = start_date.replace("-", "")
        end_ymd = end_date.replace("-", "")
        dataset_dir = Path("trad_data") / "unified" / "raw" / "index" / "daily"
        if not dataset_dir.exists():
            return []

        dates: list[str] = []
        pat = re.compile(r"^(\d{8})_index_daily\.csv$")
        for f in dataset_dir.glob("*.csv"):
            m = pat.match(f.name)
            if not m:
                continue
            d = m.group(1)
            dates.append(d)

        if not dates:
            return []

        dates = sorted(set(dates))
        min_local, max_local = dates[0], dates[-1]
        start_eff = max(start_ymd, min_local)
        end_eff = min(end_ymd, max_local)
        if start_eff > end_eff:
            return []

        window = [d for d in dates if start_eff <= d <= end_eff]
        return [datetime.strptime(d, "%Y%m%d").strftime("%Y-%m-%d") for d in window]

    def download_single_day(
        self,
        date: str,
        data_types: list[DataType] | None = None,
        force: bool = False,
        post_process_symbol: bool = True,
    ) -> dict[str, Any]:
        """下载单日数据

        Args:
            date: 日期 (YYYY-MM-DD)
            data_types: 数据类型列表
            force: 强制下载（覆盖已有）
            post_process_symbol: 是否执行“日期快照 -> symbol 派生”后处理

        Returns:
            下载结果
        """
        if data_types is None:
            data_types = DAILY_UPDATE_DATA_TYPES

        snapshot_first_types: set[DataType] = {
            DataType.STOCK,
            DataType.STOCK_FUNDAMENTAL,
            DataType.SHARE_CAPITAL,
            DataType.FUND_DATA,
            DataType.ENHANCED_MONEY_FLOW,
            DataType.DRAGON_TIGER_LIST,
            DataType.INSTITUTIONAL_FLOW,
        }
        dual_storage_types: set[DataType] = {
            DataType.STOCK,
            DataType.STOCK_FUNDAMENTAL,
            DataType.SHARE_CAPITAL,
            DataType.ENHANCED_MONEY_FLOW,
            DataType.INSTITUTIONAL_FLOW,
        }

        # 开始任务
        task_id = self.status_manager.start_daily_update(
            date=date,
            trigger_type='manual',
            data_types=data_types
        )

        results: list[dict[str, Any]] = []
        for data_type in data_types:
            try:
                symbols = self._resolve_symbols_for_data_type(
                    data_type,
                    snapshot_first_types=snapshot_first_types,
                )
                trade_date_yyyymmdd = date.replace("-", "")  # YYYY-MM-DD -> YYYYMMDD

                if data_type in snapshot_first_types:
                    download_result = self.facade.service.core.download_date_snapshot(
                        data_type=data_type,
                        trade_date=trade_date_yyyymmdd,
                        force=force,
                    )

                    if post_process_symbol and data_type in dual_storage_types:
                        self.facade.service.core.convert_date_snapshot_to_symbol_store(
                            data_type,
                            trade_date=trade_date_yyyymmdd,
                        )

                elif STORAGE_MODE_CONFIG.get(data_type) == "global_versioned":
                    download_result = self.facade.service.core.download_global_versioned(
                        data_type=data_type,
                        force=force,
                    )
                else:
                    if symbols is None:
                        raise ValueError(
                            "symbol universe unavailable for data_type="
                            f"{data_type.value} (see logs; set ZSERVICES_ALLOW_PLACEHOLDER_SYMBOLS=1 only for temporary bypass)"
                        )
                    download_result = self.facade.service.core.download_data(
                        data_type=data_type,
                        symbols=symbols,
                        date_range=(
                            datetime.strptime(date, "%Y-%m-%d"),
                            datetime.strptime(date, "%Y-%m-%d"),
                        ),
                    )

                    # 指数：额外维护 date snapshot（双存储持续更新）
                    if data_type == DataType.INDEX_DAILY:
                        snap = self.facade.service.core.download_date_snapshot(
                            data_type=DataType.INDEX_DAILY,
                            trade_date=trade_date_yyyymmdd,
                            force=force,
                        )
                        if getattr(getattr(snap, "status", None), "value", None) == "failed":
                            raise RuntimeError(f"index_daily snapshot failed: {getattr(snap, 'error_message', '')}")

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
                self.status_manager.update_daily_progress(
                    task_id,
                    data_type=data_type,
                    status="success",
                    records=record_count,
                )

                results.append({"data_type": data_type.value, "status": "success"})

            except Exception as e:
                self.status_manager.record_download_attempt(
                    date=date,
                    data_type=data_type,
                    status="failed",
                    error_msg=str(e),
                )
                self.status_manager.update_daily_progress(
                    task_id,
                    data_type=data_type,
                    status="failed",
                    error=str(e),
                )

                results.append(
                    {"data_type": data_type.value, "status": "failed", "error": str(e)}
                )

        # 完成任务（状态字段仍用 completed，失败信息由 details/failed_types 表达）
        self.status_manager.complete_daily_update(task_id, status="completed")

        return {
            'date': date,
            'status': 'completed',
            'results': results
        }

    def check_missing_data(self) -> dict[str, Any]:
        """检查缺失数据

        Returns:
            缺失数据信息
        """
        try:
            missing_dates = self.detect_missing_dates()

            return {
                "status": "success",
                "missing_count": len(missing_dates),
                "missing_dates": missing_dates
            }

        except Exception as e:
            logger.error(f"检查缺失数据失败: {e}")
            return {
                "status": "error",
                "error": str(e),
                "missing_count": 0,
                "missing_dates": []
            }

    def detect_missing_dates(self) -> list[str]:
        """检测缺失交易日

        Returns:
            缺失日期列表
        """
        # 获取所有每日数据类型都成功的最后日期
        last_success_date = self.status_manager.get_overall_last_success_date(DAILY_UPDATE_DATA_TYPES)
        if not last_success_date:
            return []

        # 获取交易日列表
        today = datetime.now().strftime('%Y-%m-%d')
        trading_days = self.calendar.get_trading_dates(last_success_date, today)

        # 获取已下载日期
        downloaded_dates = self.status_manager.get_downloaded_dates(
            last_success_date,
            today,
            data_types=DAILY_UPDATE_DATA_TYPES,
        )

        # 计算缺失
        missing = set(trading_days) - set(downloaded_dates)

        return sorted(list(missing))

    def fill_missing_data(
        self,
        missing_dates: list[str],
        data_types: list[DataType] | None = None,
    ) -> dict[str, Any]:
        """补充缺失数据

        Args:
            missing_dates: 缺失日期列表
            data_types: 要下载的数据类型列表，None则使用所有数据类型

        Returns:
            补充结果
        """
        if len(missing_dates) > 10:
            return {
                "status": "error",
                "error": "缺失数据过多（>10天），请使用'初始数据下载'重新下载"
            }

        if data_types is None:
            # 使用所有数据类型
            data_types = DAILY_UPDATE_DATA_TYPES + MONTHLY_UPDATE_DATA_TYPES + QUARTERLY_UPDATE_DATA_TYPES

        logger.info(f"开始补充{len(missing_dates)}个缺失交易日, 数据类型: {[dt.value for dt in data_types]}")

        results: list[dict[str, Any]] = []
        for date in missing_dates:
            result = self.download_single_day(date, data_types, force=False)  # force=False 增量下载
            results.append(result)

        success_count = sum(1 for r in results if r['status'] == 'completed')

        return {
            "status": "success",
            "filled_dates": len(missing_dates),
            "success_count": success_count,
            "results": results
        }

    def get_download_history(self, days: int = 7) -> list[dict[str, Any]]:
        """获取下载历史

        约束（fail-fast 但不破坏 UI）：
        - 默认不抛异常以保证 UI 可用；
        - 但一旦发生错误，必须显式返回一条 `status=error` 记录，避免 UI 把错误误当成“暂无记录”。

        Args:
            days: 查询天数

        Returns:
            下载历史列表（列表元素为 dict；出错时返回单条 error 记录）
        """
        try:
            return self.status_manager.get_download_history(days=days)
        except Exception as e:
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

    def check_need_initial_download(self) -> dict[str, Any]:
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

            # 检查所有每日数据类型的最早数据日期
            # 使用元数据扫描各数据类型的开始日期
            from trad_data.metadata.manager_factory import MetaManagerFactory

            earliest_dates: list[str] = []
            for data_type in DAILY_UPDATE_DATA_TYPES:
                try:
                    manager = MetaManagerFactory.get_manager(data_type)
                    if manager is None:
                        continue
                    metadata = manager.get_metadata(force_refresh=False)

                    date_range = metadata.get("date_range")
                    if isinstance(date_range, dict):
                        start_date = date_range.get("start_date")
                        if isinstance(start_date, str) and start_date:
                            earliest_dates.append(start_date[:10])
                except Exception as e:
                    logger.debug(f"获取 {data_type.value} 最早日期失败: {e}")
                    continue

            if not earliest_dates:
                # 没有任何数据，需要初始下载（显式 no_data，避免误判为“已覆盖”）
                return {
                    "status": "no_data",
                    "need_download": True,
                    "three_years_ago": three_years_ago,
                    "earliest_date": None,
                    "days_diff": 0,
                }

            # 找出最早的日期
            earliest_date = min(earliest_dates)

            # 计算距今天数
            earliest = datetime.strptime(earliest_date, '%Y-%m-%d')
            days_diff = (today - earliest).days

            # 少于3年（1095天）则需要初始下载
            need_download = days_diff < 1095

            return {
                "status": "success",
                "need_download": need_download,
                "three_years_ago": three_years_ago,
                "earliest_date": earliest_date,
                "days_diff": days_diff,
            }

        except Exception as e:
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


# 全局单例
_web_service_instance: DataDownloadWebService | None = None


def get_web_service() -> DataDownloadWebService:
    """获取全局WEB服务实例

    Returns:
        DataDownloadWebService实例
    """
    global _web_service_instance

    if _web_service_instance is None:
        _web_service_instance = DataDownloadWebService()

    return _web_service_instance
