"""
文件路径：zservices/preflight/raw_snapshot_coverage_audit_service.py
文件名：raw_snapshot_coverage_audit_service.py
主要功能/职责：
- 对关键"按交易日落盘"的 raw snapshot 数据做覆盖率审计（facts-only）。
- 不触发任何下载，不依赖数据库，不修改交易/训练行为；只落盘 SSOT 供治理/排障使用。

说明：
- 该服务与 `tools/diagnostics/raw_snapshot_coverage_audit.py` 共享同一份事实口径；
  tools 脚本仅作为 CLI 包装层，核心逻辑以本文件为唯一权威实现，便于 scheduler 调用。
"""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from stat import S_ISREG
from typing import NotRequired, TypedDict, cast

import pandas as pd

from config.data_download_config import STORAGE_MODE_CONFIG
from share.types import DataType
from share.utils.tradability_snapshot_loaders import (
    read_same_day_stock_symbols,
    require_stk_limit_snapshot,
    require_suspend_snapshot,
)
from zservices.data.core.cyq_perf_completeness import assess_cyq_perf_file
from zservices.data.core.ths_daily_completeness import assess_ths_daily_file

# 默认 SSOT 路径（与 tools/diagnostics/raw_snapshot_coverage_audit.py 对齐）
CALENDAR_SSOT_DEFAULT = Path("trad_data/unified/trading_calendar.csv")
OUT_LAST_DEFAULT = Path("runtime_data/raw_snapshot_coverage_last.json")


@dataclass(frozen=True)
class DatasetSpec:
    key: str
    rel_dir: str
    filename_regex: str
    required_each_open_day: bool
    note: str


class DatasetCoverageAuditRow(TypedDict):
    key: str
    dir: str
    required_each_open_day: bool
    note: str
    latest_expected_open_day: str | None
    latest_present_day: str | None
    missing_latest_expected_open_day: bool
    trailing_expected_open_days: list[str]
    missing_trailing_open_days: list[str]
    open_days_in_window: int
    present_in_window: int
    missing_in_window: int
    missing_sample: list[str]
    missing_tail_sample: list[str]
    missing_days_if_small: list[str]
    missing_days_omitted: bool
    latest_record_count: NotRequired[int]
    latest_exchange_coverage: NotRequired[list[str]]
    latest_expected_exchanges: NotRequired[list[str]]
    latest_missing_exchanges: NotRequired[list[str]]
    latest_coverage_status: NotRequired[str]
    trailing_exchange_coverage: NotRequired[dict[str, list[str]]]
    trailing_missing_exchanges: NotRequired[dict[str, list[str]]]
    trailing_coverage_status: NotRequired[dict[str, str]]


class MacroCoverageAudit(TypedDict):
    key: str
    dir: str
    note: str
    storage_layout: str
    available_years: list[str]
    current_year: str
    current_year_present: bool
    latest_year: str | None
    latest_available_period: str | None
    years_total: int
    status: str


class PeriodCoverageAudit(TypedDict):
    key: str
    dir: str
    storage_mode: str
    expected_period: str | None
    expected_deadline: str | None
    expected_file: str | None
    expected_file_exists: bool
    expected_record_count: int
    baseline_file: str | None
    baseline_record_count: int
    ratio_vs_baseline: float | None
    status: str
    note: str


class SectorGlobalSnapshotItem(TypedDict):
    dir: str
    versions_total: int
    latest_version_day: str | None
    latest_available_version_day: str | None
    future_version_days: list[str]
    lag_days_vs_end_day: int | None
    status: str
    note: str


class SectorGlobalSnapshotsAudit(TypedDict):
    status: str
    missing: list[str]
    items: dict[str, SectorGlobalSnapshotItem]


class MarketBreadthHistoryAudit(TypedDict):
    status: str
    dir: str
    last_path: str
    latest_history_day: str | None
    latest_last_as_of: str | None
    lag_days_vs_end_day: int | None
    open_days_in_window: int
    present_in_window: int
    missing_in_window: int
    coverage_ratio: float
    missing_sample: list[str]
    missing_tail_sample: list[str]
    note: str


class RlRawEnvFactsReadiness(TypedDict):
    status: str
    blockers: list[str]
    assessment_scope: str
    research_window_calendar_days: int
    research_window_start_day: str
    research_window_open_days: int
    raw_breadth_history_status: str
    raw_breadth_research_window_missing_open_days: list[str]
    sector_global_snapshot_status: str
    sector_research_window_missing_open_days: dict[str, list[str]]
    historical_limitations: list[str]
    recommendation: str
    facts_only: bool
    no_training_or_trading_behavior_change: bool
    formal_serving_or_trading_gate: bool


class AdjFactorDualStorageAudit(TypedDict, total=False):
    status: str
    end_day: str
    snapshot_path: str
    symbol_dir: str
    symbol_files_count: int
    sample_symbols: list[str]
    missing_sample_symbols: list[str]
    error: str


class RawSnapshotCoverageInputs(TypedDict):
    end_day: str
    start_day: str
    lookback_years: float
    calendar_ssot: str
    root_dir: str


class RawSnapshotCoverageSummary(TypedDict):
    missing_required_total: int
    latest_expected_open_day: str | None
    trailing_expected_open_days: list[str]
    missing_required_latest_expected_total: int
    missing_required_tail5_total: int
    datasets_missing_latest_expected: list[str]
    datasets_missing_tail5: list[str]
    datasets_total: int


class RawSnapshotDualStorageAudit(TypedDict):
    adj_factor: AdjFactorDualStorageAudit


class RegisteredDataTypeAudit(TypedDict, total=False):
    data_type: str
    storage_mode: str
    status: str
    path: str | None
    files_total: int
    nonempty_files: int
    latest_file: str | None
    as_of_valid_latest_file: str | None
    repair_supported: bool
    note: str


class RawSnapshotCoveragePayload(TypedDict, total=False):
    status: str
    error: str
    generated_at: str
    facts_only: bool
    inputs: RawSnapshotCoverageInputs
    summary: RawSnapshotCoverageSummary
    datasets: list[DatasetCoverageAuditRow]
    macro: MacroCoverageAudit
    period_based: dict[str, PeriodCoverageAudit]
    market_breadth_history: MarketBreadthHistoryAudit
    sector_global_snapshots: SectorGlobalSnapshotsAudit
    rl_raw_env_facts_readiness: RlRawEnvFactsReadiness
    dual_storage: RawSnapshotDualStorageAudit
    publication_status: str
    registered_data_types: dict[str, RegisteredDataTypeAudit]


DATASETS_DEFAULT: list[DatasetSpec] = [
    DatasetSpec(
        key="stock_daily_snapshot",
        rel_dir="trad_data/unified/raw/stock/stock_daily/daily",
        filename_regex=r"^(\d{8})_stock_daily\.csv$",
        required_each_open_day=True,
        note="Tushare daily 批量快照（交易日应有）",
    ),
    DatasetSpec(
        key="stock_fundamental_snapshot",
        rel_dir="trad_data/unified/raw/stock/fundamental/daily",
        filename_regex=r"^(\d{8})_fundamental\.csv$",
        required_each_open_day=True,
        note="Tushare daily_basic 快照（交易日应有）",
    ),
    DatasetSpec(
        key="share_capital_snapshot",
        rel_dir="trad_data/unified/raw/stock/share_capital/daily",
        filename_regex=r"^(\d{8})_share_capital\.csv$",
        required_each_open_day=True,
        note="由 fundamental snapshot 派生（交易日应有）",
    ),
    DatasetSpec(
        key="index_daily_snapshot",
        rel_dir="trad_data/unified/raw/index/daily",
        filename_regex=r"^(\d{8})_index_daily\.csv$",
        required_each_open_day=True,
        note="指数日线快照（交易日应有；按日聚合多 ts_code）",
    ),
    DatasetSpec(
        key="fund_flow_snapshot",
        rel_dir="trad_data/unified/raw/fund/flow",
        filename_regex=r"^fund_flow_(\d{8})\.csv$",
        required_each_open_day=True,
        note="资金流向 moneyflow（交易日应有）",
    ),
    DatasetSpec(
        key="enhanced_moneyflow_snapshot",
        rel_dir="trad_data/unified/raw/fund/moneyflow",
        filename_regex=r"^(\d{8})_moneyflow\.csv$",
        required_each_open_day=True,
        note="增强资金流快照（交易日应有；用于后处理派生 symbol 文件）",
    ),
    DatasetSpec(
        key="ths_daily_snapshot",
        rel_dir="trad_data/unified/raw/sector/ths_daily/daily",
        filename_regex=r"^(\d{8})_ths_daily\.csv$",
        required_each_open_day=True,
        note="同花顺板块日行情快照（交易日应有；D 阶段板块上下文基础事实）",
    ),
    DatasetSpec(
        key="ths_industry_moneyflow_snapshot",
        rel_dir="trad_data/unified/raw/sector/moneyflow_ind_ths/daily",
        filename_regex=r"^(\d{8})_moneyflow_ind_ths\.csv$",
        required_each_open_day=True,
        note="同花顺行业板块资金流（日快照；交易日应有，缺口会影响 D 阶段 observation）",
    ),
    DatasetSpec(
        key="ths_concept_moneyflow_snapshot",
        rel_dir="trad_data/unified/raw/sector/moneyflow_cnt_ths/daily",
        filename_regex=r"^(\d{8})_moneyflow_cnt_ths\.csv$",
        required_each_open_day=True,
        note="同花顺概念板块资金流（日快照；交易日应有，缺口会影响 D 阶段 observation）",
    ),
    DatasetSpec(
        key="dragon_tiger_snapshot",
        rel_dir="trad_data/unified/raw/dragon_tiger",
        filename_regex=r"^(\d{8})_dragon_tiger\.csv$",
        required_each_open_day=False,
        note="龙虎榜 top_list（成功空表表示无上榜，缺失表示数据不可用，默认日更可继续）",
    ),
    DatasetSpec(
        key="institutional_flow_snapshot",
        rel_dir="trad_data/unified/raw/fund/institutional_flow/daily",
        filename_regex=r"^(\d{8})_institutional_flow\.csv$",
        required_each_open_day=False,
        note="大宗交易 block_trade（并非每个交易日必然有记录；缺失可视作 no_data）",
    ),
    # ===== 交易可执行性/回测增强快照（先做证据，不作为强门禁） =====
    DatasetSpec(
        key="stk_limit_snapshot",
        rel_dir="trad_data/unified/raw/stock/stk_limit/daily",
        filename_regex=r"^(\d{8})_stk_limit\.csv$",
        required_each_open_day=True,
        note="涨跌停价（交易日应有；缺失时会削弱真实交易可执行性判断）",
    ),
    DatasetSpec(
        key="suspend_snapshot",
        rel_dir="trad_data/unified/raw/stock/suspend/daily",
        filename_regex=r"^(\d{8})_suspend\.csv$",
        required_each_open_day=True,
        note="停复牌（交易日应有；缺失时可能导致停牌股误入候选/撮合）",
    ),
    DatasetSpec(
        key="adj_factor_snapshot",
        rel_dir="trad_data/unified/raw/stock/adj_factor/daily",
        filename_regex=r"^(\d{8})_adj_factor\.csv$",
        required_each_open_day=True,
        note="复权因子日快照（交易日应有；缺失时会让前复权价格证据断档）",
    ),
    DatasetSpec(
        key="cyq_perf_snapshot",
        rel_dir="trad_data/unified/raw/stock/cyq_perf/daily",
        filename_regex=r"^(\d{8})_cyq_perf\.csv$",
        required_each_open_day=True,
        note="筹码表现日快照（交易日先落盘，再派生 symbol store；缺失时会阻断训练/计划所需筹码事实）",
    ),
    DatasetSpec(
        key="margin_detail_snapshot",
        rel_dir="trad_data/unified/raw/stock/margin/daily",
        filename_regex=r"^(\d{8})_margin\.csv$",
        required_each_open_day=False,
        note="融资融券（margin_detail 个股级别日快照；现役 LGBM selector 的可选特征输入，日更非阻塞；缺失时由 LightGBM 按 NaN 处理）",
    ),
]


def _utc_now_iso(now_fn: Callable[[], datetime] | None = None) -> str:
    now = now_fn() if now_fn else datetime.now(tz=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.replace(microsecond=0).isoformat()


def _publish_latest_payload(*, out_path: Path, payload: RawSnapshotCoveragePayload, end_day: str) -> None:
    """Keep the shared latest pointer from moving to an older audit window."""
    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zinfra.utils.process_lock import acquire_process_lock

    lock_path = out_path.parent / "tmp" / "locks" / f"{out_path.name}.lock"
    lock = acquire_process_lock(path=str(lock_path), timeout_seconds=5.0)
    try:
        try:
            current = json.loads(out_path.read_text(encoding="utf-8"))
            inputs = current.get("inputs") if isinstance(current, dict) else None
            current_end_day = (
                str(inputs.get("end_day") or "") if isinstance(inputs, dict) else ""
            )
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            current_end_day = ""

        if len(current_end_day) == 8 and current_end_day.isdigit() and current_end_day > end_day:
            payload["publication_status"] = "skipped_older_as_of"
            return

        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload["publication_status"] = "written"
        AtomicFileWriter.write_text(
            out_path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            backup=False,
        )
    finally:
        lock.release()


def _resolve_end_day(*, end_day: str | None, now_fn: Callable[[], datetime] | None = None) -> str:
    if end_day:
        return str(end_day).replace("-", "")[:8]
    now = now_fn() if now_fn else datetime.now()
    return (now - timedelta(days=1)).strftime("%Y%m%d")


def _read_open_days_upto(*, calendar_ssot: Path, end_day: str) -> list[str]:
    if not calendar_ssot.exists():
        return []
    raw = calendar_ssot.read_text(encoding="utf-8").splitlines()
    open_days: list[str] = []
    for line in raw:
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        day = parts[0].replace("-", "")[:8]
        try:
            is_open = int(parts[1])
        except (TypeError, ValueError, OverflowError):
            continue
        if is_open != 1:
            continue
        if day <= end_day:
            open_days.append(day)
    return sorted(set(open_days))


def _present_days_for_dataset(
    *,
    root_dir: Path,
    spec: DatasetSpec,
    cyq_expected_symbols: list[str] | None = None,
    exact_day: str | None = None,
) -> set[str]:
    root = root_dir / spec.rel_dir
    if not root.exists():
        return set()
    pat = re.compile(spec.filename_regex)
    out: set[str] = set()
    pattern = f"*{exact_day}*.csv" if exact_day else "*.csv"
    for p in root.glob(pattern):
        m = pat.match(p.name)
        if m:
            day = m.group(1)
            if exact_day is not None and day != exact_day:
                continue
            try:
                file_stat = p.stat()
            except FileNotFoundError:
                continue
            if not S_ISREG(file_stat.st_mode) or file_stat.st_size == 0:
                continue
            if exact_day is not None and spec.key == "stk_limit_snapshot":
                stock = root_dir / "trad_data/unified/raw/stock/stock_daily/daily" / f"{day}_stock_daily.csv"
                try:
                    symbols = read_same_day_stock_symbols(stock, day)
                    require_stk_limit_snapshot(pd.read_csv(p, dtype={"date": "string"}), day, symbols)
                except (OSError, ValueError):
                    continue
            if exact_day is not None and spec.key == "suspend_snapshot":
                try:
                    require_suspend_snapshot(pd.read_csv(p, dtype="string"), day)
                except (OSError, ValueError):
                    continue
            if spec.key == "ths_daily_snapshot":
                data_root = root_dir / "trad_data" / "unified" / "raw"
                completeness = assess_ths_daily_file(
                    data_root=data_root,
                    trade_date=day,
                    path=p,
                )
                if completeness["status"] in {"partial", "invalid"}:
                    continue
            if spec.key == "cyq_perf_snapshot":
                expected_count = _resolve_cyq_reference_count(root_dir=root_dir)
                cyq_completeness = assess_cyq_perf_file(
                    path=p,
                    expected_symbols=cyq_expected_symbols,
                    expected_count=expected_count,
                    trade_date=day,
                )
                if cyq_completeness["status"] in {"partial", "invalid", "reference_missing"}:
                    continue
            out.add(day)
    return out


def _missing_required_snapshot_keys(day: str) -> Iterator[str]:
    for spec in DATASETS_DEFAULT:
        if spec.required_each_open_day and day not in _present_days_for_dataset(
            root_dir=Path("."), spec=spec, exact_day=day,
        ):
            yield spec.key


def read_latest_required_snapshot_coverage(*, trade_date: str) -> tuple[str | None, list[str]]:
    """Return the calendar's latest open day and its missing required datasets."""
    day = datetime.strptime(trade_date, "%Y-%m-%d").strftime("%Y%m%d")
    open_days = _read_open_days_upto(calendar_ssot=Path(CALENDAR_SSOT_DEFAULT), end_day=day)
    if not open_days:
        return None, []
    latest_open_day = open_days[-1]
    return latest_open_day, list(_missing_required_snapshot_keys(latest_open_day))


def has_required_snapshot_coverage_for_day(*, trade_date: str) -> bool:
    """Read the existing required datasets for one exact trading day."""
    day = datetime.strptime(trade_date, "%Y-%m-%d").strftime("%Y%m%d")
    open_days = _read_open_days_upto(calendar_ssot=Path(CALENDAR_SSOT_DEFAULT), end_day=day)
    return bool(open_days and open_days[-1] == day) and next(_missing_required_snapshot_keys(day), None) is None


def _resolve_cyq_reference_count(*, root_dir: Path) -> int | None:
    """Read the latest persisted base-pool count for facts-only audit fallback."""
    for name in ("stock_pool_last.json", "stock_pool_full_last.json"):
        path = root_dir / "runtime_data" / name
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            value = payload.get("stock_count") if isinstance(payload, dict) else None
            if not isinstance(value, (str, int, float)):
                continue
            count = int(value)
            if count > 0:
                return count
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            continue
    return None


def _audit_one(
    *,
    root_dir: Path,
    spec: DatasetSpec,
    open_days: list[str],
    start_day: str,
    latest_expected_open_day: str,
    trailing_expected_open_days: list[str],
    cyq_expected_symbols: list[str] | None = None,
) -> DatasetCoverageAuditRow:
    present = _present_days_for_dataset(
        root_dir=root_dir,
        spec=spec,
        cyq_expected_symbols=cyq_expected_symbols,
    )
    window = [d for d in open_days if d >= start_day]
    missing = [d for d in window if d not in present]
    missing_set = set(missing)
    latest = max(present) if present else None
    missing_latest_expected_open_day = bool(latest_expected_open_day and latest_expected_open_day in missing_set)
    # The trailing window is independent of the requested historical lookback.
    missing_trailing_open_days = [d for d in trailing_expected_open_days if d not in present]
    result: DatasetCoverageAuditRow = {
        "key": spec.key,
        "dir": spec.rel_dir,
        "required_each_open_day": bool(spec.required_each_open_day),
        "note": spec.note,
        "latest_expected_open_day": latest_expected_open_day or None,
        "latest_present_day": latest,
        "missing_latest_expected_open_day": missing_latest_expected_open_day,
        "trailing_expected_open_days": list(trailing_expected_open_days),
        "missing_trailing_open_days": missing_trailing_open_days,
        "open_days_in_window": len(window),
        "present_in_window": len([d for d in window if d in present]),
        "missing_in_window": len(missing),
        "missing_sample": missing[:10],
        "missing_tail_sample": missing[-10:] if len(missing) > 10 else missing,
        "missing_days_if_small": missing if len(missing) <= 100 else [],
        "missing_days_omitted": bool(len(missing) > 100),
    }
    if spec.key == "margin_detail_snapshot":
        def _read_exchange_coverage(path: Path, day: str) -> tuple[int, list[str]]:
            observed: set[str] = set()
            record_count = 0
            expected_iso = f"{day[:4]}-{day[4:6]}-{day[6:]}"
            try:
                with path.open("r", encoding="utf-8", newline="") as handle:
                    for row in csv.DictReader(handle):
                        if (row.get("date") or "").strip() not in (day, expected_iso):
                            return 0, []
                        record_count += 1
                        symbol = str(row.get("symbol") or row.get("ts_code") or "").strip()
                        match = re.search(r"\.([A-Za-z]{2})$", symbol)
                        if match and match.group(1).upper() in {"SH", "SZ", "BJ"}:
                            observed.add(match.group(1).upper())
            except (OSError, UnicodeDecodeError, csv.Error, TypeError, ValueError):
                return 0, []
            return record_count, sorted(observed)

        trailing_exchange_coverage: dict[str, list[str]] = {}
        trailing_missing_exchanges: dict[str, list[str]] = {}
        trailing_coverage_status: dict[str, str] = {}
        for day in trailing_expected_open_days:
            path = root_dir / spec.rel_dir / f"{day}_margin.csv"
            if not path.exists():
                trailing_exchange_coverage[day] = []
                trailing_missing_exchanges[day] = ["SH", "SZ"] + (["BJ"] if day >= "20211115" else [])
                trailing_coverage_status[day] = "missing_file"
                continue
            _, observed = _read_exchange_coverage(path, day)
            expected = ["SH", "SZ"] + (["BJ"] if day >= "20211115" else [])
            missing = [exchange for exchange in expected if exchange not in observed]
            trailing_exchange_coverage[day] = observed
            trailing_missing_exchanges[day] = missing
            trailing_coverage_status[day] = (
                "unknown" if not observed else "partial" if missing else "complete"
            )
        result.update(
            {
                "trailing_exchange_coverage": trailing_exchange_coverage,
                "trailing_missing_exchanges": trailing_missing_exchanges,
                "trailing_coverage_status": trailing_coverage_status,
            }
        )
        if latest:
            path = root_dir / spec.rel_dir / f"{latest}_margin.csv"
            record_count_latest, observed_latest = _read_exchange_coverage(path, latest)
            expected = ["SH", "SZ"] + (["BJ"] if latest >= "20211115" else [])
            missing_exchanges = [item for item in expected if item not in observed_latest]
            result.update(
                {
                    "latest_record_count": record_count_latest,
                    "latest_exchange_coverage": observed_latest,
                    "latest_expected_exchanges": expected,
                    "latest_missing_exchanges": missing_exchanges,
                    "latest_coverage_status": (
                        "unknown" if not observed_latest else "partial" if missing_exchanges else "complete"
                    ),
                }
            )

    if spec.key == "cyq_perf_snapshot" and latest_expected_open_day:
        cyq_path = root_dir / spec.rel_dir / f"{latest_expected_open_day}_cyq_perf.csv"
        if cyq_path.exists():
            expected_count = _resolve_cyq_reference_count(root_dir=root_dir)
            completeness = assess_cyq_perf_file(
                path=cyq_path,
                expected_symbols=cyq_expected_symbols,
                expected_count=expected_count,
                trade_date=latest_expected_open_day,
            )
            result.update(
                {
                    "latest_record_count": int(completeness["observed_count"]),
                    "latest_exchange_coverage": list(completeness["observed_exchanges"]),
                    "latest_expected_exchanges": list(completeness["expected_exchanges"]),
                    "latest_missing_exchanges": list(completeness["missing_exchanges"]),
                    "latest_coverage_status": str(completeness["status"]),
                }
            )

    return result


def _audit_macro(*, root_dir: Path, end_day: str) -> MacroCoverageAudit:
    macro_dir = root_dir / "trad_data/unified/raw/macro/yearly"
    pat = re.compile(r"^(\d{4})_macro\.csv$")
    years: list[str] = []
    latest_period: str | None = None
    if macro_dir.exists():
        for p in macro_dir.glob("*.csv"):
            m = pat.match(p.name)
            if not m:
                continue
            years.append(m.group(1))
            try:
                with p.open("r", encoding="utf-8", newline="") as fh:
                    reader = csv.DictReader(fh)
                    for row in reader:
                        period = str(row.get("period") or "").strip()
                        if period and (latest_period is None or period > latest_period):
                            latest_period = period
            except (OSError, RuntimeError, TypeError, ValueError, csv.Error):
                continue
    years = sorted(set(years))
    current_year = str(end_day)[:4]
    return {
        "key": "macro_yearly",
        "dir": macro_dir.as_posix(),
        "note": "宏观事实（macro_v2）；正式长期口径为自然年分区 macro/yearly/{YYYY}_macro.csv",
        "storage_layout": "macro_yearly",
        "available_years": years,
        "current_year": current_year,
        "current_year_present": current_year in years,
        "latest_year": years[-1] if years else None,
        "latest_available_period": latest_period,
        "years_total": len(years),
        "status": "ready" if current_year in years else "missing",
    }


_REGISTERED_GLOBAL_LAYOUTS: dict[DataType, tuple[str, str]] = {
    DataType.STOCK_BASIC: ("trad_data/unified/raw/stock/basic", r"^stock_basic_(\d{8})\.csv$"),
    DataType.STOCK_NAMECHANGE: (
        "trad_data/unified/raw/stock/namechange",
        r"^stock_namechange_(\d{8})\.csv$",
    ),
    DataType.THS_INDEX: ("trad_data/unified/raw/sector/ths_index", r"^ths_index_(\d{8})\.csv$"),
    DataType.THS_MEMBER: ("trad_data/unified/raw/sector/ths_member", r"^ths_member_(\d{8})\.csv$"),
}

_REGISTERED_SYMBOL_LAYOUTS: dict[DataType, tuple[str, ...]] = {
    DataType.STOCK: ("trad_data/unified/raw/stock/stock_daily/symbol", "trad_data/unified/raw/stock/stock_daily/daily"),
    DataType.STOCK_FUNDAMENTAL: ("trad_data/unified/raw/stock/fundamental/symbol", "trad_data/unified/raw/stock/fundamental/daily"),
    DataType.STOCK_TECHNICAL: ("trad_data/unified/raw/stock/technical",),
    DataType.INDEX_DAILY: ("trad_data/unified/raw/index/daily",),
    DataType.ENHANCED_MONEY_FLOW: ("trad_data/unified/raw/fund/moneyflow",),
    DataType.SHARE_CAPITAL: ("trad_data/unified/raw/stock/share_capital/symbol", "trad_data/unified/raw/stock/share_capital/daily"),
    DataType.CYQ_PERF: ("trad_data/unified/raw/stock/cyq_perf/symbol", "trad_data/unified/raw/stock/cyq_perf/daily"),
    DataType.INSTITUTIONAL_FLOW: ("trad_data/unified/raw/fund/institutional_flow/symbol", "trad_data/unified/raw/fund/institutional_flow/daily"),
    DataType.ADJ_FACTOR: ("trad_data/unified/raw/stock/adj_factor/symbol", "trad_data/unified/raw/stock/adj_factor/daily"),
}

_REGISTERED_DATE_KEYS: dict[DataType, str] = {
    DataType.STOCK: "stock_daily_snapshot",
    DataType.STOCK_FUNDAMENTAL: "stock_fundamental_snapshot",
    DataType.SHARE_CAPITAL: "share_capital_snapshot",
    DataType.INDEX_DAILY: "index_daily_snapshot",
    DataType.FUND_DATA: "fund_flow_snapshot",
    DataType.ENHANCED_MONEY_FLOW: "enhanced_moneyflow_snapshot",
    DataType.THS_DAILY: "ths_daily_snapshot",
    DataType.MONEYFLOW_IND_THS: "ths_industry_moneyflow_snapshot",
    DataType.MONEYFLOW_CNT_THS: "ths_concept_moneyflow_snapshot",
    DataType.DRAGON_TIGER_LIST: "dragon_tiger_snapshot",
    DataType.INSTITUTIONAL_FLOW: "institutional_flow_snapshot",
    DataType.STK_LIMIT: "stk_limit_snapshot",
    DataType.SUSPEND: "suspend_snapshot",
    DataType.ADJ_FACTOR: "adj_factor_snapshot",
    # cyq_perf has dual storage; daily snapshot coverage governs whether the
    # current-session increment is usable, while symbol inventory remains an
    # implementation detail of the downstream feature provider.
    DataType.CYQ_PERF: "cyq_perf_snapshot",
    DataType.MARGIN: "margin_detail_snapshot",
}


def _audit_registered_data_types(
    *,
    root_dir: Path,
    end_day: str,
    datasets: list[DatasetCoverageAuditRow],
    period_based: dict[str, PeriodCoverageAudit],
) -> dict[str, RegisteredDataTypeAudit]:
    """Return one facts-only status row for every canonical DataType.

    This is intentionally an inventory-level audit for symbol/global layouts;
    detailed trading-day checks remain in ``datasets`` and PIT checks in
    ``period_based``. It never downloads or mutates data.
    """

    date_rows = {str(row["key"]): row for row in datasets}
    output: dict[str, RegisteredDataTypeAudit] = {}
    for data_type in DataType:
        name = data_type.value
        mode = str(STORAGE_MODE_CONFIG.get(data_type, "unmanaged"))
        if data_type in _REGISTERED_DATE_KEYS:
            row = date_rows.get(_REGISTERED_DATE_KEYS[data_type])
            if row is None:
                output[name] = {
                    "data_type": name,
                    "storage_mode": mode,
                    "status": "not_audited",
                    "path": None,
                    "files_total": 0,
                    "nonempty_files": 0,
                    "latest_file": None,
                    "repair_supported": False,
                    "note": "date_based dataset spec not supplied to this audit call",
                }
            else:
                date_status = "ready" if row["missing_in_window"] == 0 else "partial"
                if str(row.get("latest_coverage_status") or "") in {"partial", "unknown"}:
                    date_status = "partial"
                output[name] = {
                    "data_type": name,
                    "storage_mode": mode,
                    "status": date_status,
                    "path": str(row["dir"]),
                    "files_total": int(row["present_in_window"]),
                    "nonempty_files": int(row["present_in_window"]),
                    "latest_file": row.get("latest_present_day"),
                    "repair_supported": data_type in {
                        DataType.STOCK,
                        DataType.STOCK_FUNDAMENTAL,
                        DataType.SHARE_CAPITAL,
                        DataType.INDEX_DAILY,
                        DataType.FUND_DATA,
                        DataType.ENHANCED_MONEY_FLOW,
                        DataType.THS_DAILY,
                        DataType.MONEYFLOW_IND_THS,
                        DataType.MONEYFLOW_CNT_THS,
                        DataType.STK_LIMIT,
                        DataType.SUSPEND,
                        DataType.ADJ_FACTOR,
                        DataType.MARGIN,
                        DataType.CYQ_PERF,
                    },
                    "note": str(row["note"]),
                }
            continue
        if data_type is DataType.FINA_INDICATOR:
            period_row = cast(Mapping[str, object], period_based.get("fina_indicator") or {})
            expected_file = str(period_row.get("expected_file")) if period_row.get("expected_file") else None
            output[name] = {
                "data_type": name,
                "storage_mode": mode,
                "status": str(period_row.get("status") or "unknown"),
                "path": str(period_row.get("dir") or ""),
                "files_total": 1 if bool(period_row.get("expected_file_exists")) else 0,
                "nonempty_files": int(str(period_row.get("expected_record_count") or 0)),
                "latest_file": Path(expected_file).name if expected_file else None,
                "repair_supported": False,
                "note": "period_based；需显式 quarterly_repair，不由健康审计直接下载",
            }
            continue
        if data_type is DataType.MACRO:
            macro_path = root_dir / "trad_data" / "unified" / "raw" / "macro" / "yearly"
            macro_files = sorted(macro_path.glob("*_macro.csv")) if macro_path.exists() else []
            nonempty_macro_files: list[Path] = []
            for path in macro_files:
                try:
                    if path.stat().st_size > 0:
                        nonempty_macro_files.append(path)
                except OSError:
                    continue
            output[name] = {
                "data_type": name,
                "storage_mode": "global_versioned",
                "status": "ready" if nonempty_macro_files else "missing",
                "path": macro_path.as_posix(),
                "files_total": int(len(macro_files)),
                "nonempty_files": int(len(nonempty_macro_files)),
                "latest_file": nonempty_macro_files[-1].name if nonempty_macro_files else None,
                "as_of_valid_latest_file": nonempty_macro_files[-1].name if nonempty_macro_files else None,
                "repair_supported": True,
                "note": "global_versioned；年度分区由既有 macro handler 刷新",
            }
            continue
        if data_type in _REGISTERED_GLOBAL_LAYOUTS:
            relative_dir, filename_regex = _REGISTERED_GLOBAL_LAYOUTS[data_type]
            global_root = root_dir / relative_dir
            version_days = _present_version_days(root=global_root, filename_regex=filename_regex)
            # Resolve files from the regex without relying on filename templates.
            pattern = re.compile(filename_regex)
            matching_files = [
                path for path in global_root.glob("*.csv") if pattern.match(path.name)
            ] if global_root.exists() else []
            nonempty_global_files: list[Path] = []
            for path in matching_files:
                try:
                    if path.stat().st_size > 0:
                        nonempty_global_files.append(path)
                except OSError:
                    continue
            as_of_valid_file = None
            for path in sorted(nonempty_global_files, reverse=True):
                match = pattern.match(path.name)
                if match and match.group(1) <= end_day:
                    as_of_valid_file = path.name
                    break
            output[name] = {
                "data_type": name,
                "storage_mode": mode,
                "status": "ready" if as_of_valid_file else "future_only" if version_days else "missing",
                "path": global_root.as_posix(),
                "files_total": int(len(matching_files)),
                "nonempty_files": int(len(nonempty_global_files)),
                "latest_file": nonempty_global_files[-1].name if nonempty_global_files else None,
                "as_of_valid_latest_file": as_of_valid_file,
                "repair_supported": True,
                "note": "global_versioned；按 as_of 选择不晚于请求日的最新版本",
            }
            continue
        if data_type in {DataType.NEWS, DataType.POLICY}:
            path = root_dir / "trad_data" / "unified" / "raw" / "news" / ("policy" if data_type is DataType.POLICY else "general")
            output[name] = {
                "data_type": name,
                "storage_mode": "external_runtime_only",
                "status": "external_runtime_only",
                "path": path.as_posix(),
                "files_total": 0,
                "nonempty_files": 0,
                "latest_file": None,
                "repair_supported": False,
                "note": "AI 运行时通过当前明确配置的外部工具获取（日级无人值守当前为 Tushare MCP 加一次有界原生网页搜索）；本地历史文件不作为每日缺口 SSOT",
            }
            continue
        if data_type is DataType.INDEX_MINUTE_30M:
            output[name] = {
                "data_type": name,
                "storage_mode": mode,
                "status": "retired_not_auto_repair",
                "path": (root_dir / "trad_data/unified/raw/index/minute_30m").as_posix(),
                "files_total": 0,
                "nonempty_files": 0,
                "latest_file": None,
                "repair_supported": False,
                "note": "idx_mins 权限不可用，已退役",
            }
            continue
        paths = _REGISTERED_SYMBOL_LAYOUTS.get(data_type, ())
        symbol_files: list[Path] = []
        for rel in paths:
            candidate_root = root_dir / rel
            if candidate_root.exists():
                symbol_files.extend(path for path in candidate_root.glob("*.csv") if path.is_file())
        nonempty: list[Path] = []
        for path in symbol_files:
            try:
                if path.stat().st_size > 0:
                    nonempty.append(path)
            except OSError:
                continue
        latest = max(nonempty, key=lambda path: path.name).name if nonempty else None
        output[name] = {
            "data_type": name,
            "storage_mode": mode,
            "status": "ready" if nonempty else "missing",
            "path": (root_dir / paths[0]).as_posix() if paths else None,
            "files_total": int(len(symbol_files)),
            "nonempty_files": int(len(nonempty)),
            "latest_file": latest,
            "repair_supported": data_type is DataType.CYQ_PERF,
            "note": "symbol_based inventory；完整度需按现有股票池/候选池定向检查" if paths else "无本地统一存储布局映射",
        }
    return output


def _quarter_period_and_deadline(*, end_day: str) -> tuple[str | None, str | None]:
    """Return the latest quarter whose statutory disclosure deadline has passed."""

    try:
        end = datetime.strptime(str(end_day), "%Y%m%d")
    except ValueError:
        return None, None
    candidates: list[tuple[datetime, datetime]] = []
    for year in range(end.year - 2, end.year + 1):
        for month, day, deadline_month, deadline_day in (
            (3, 31, 4, 30),
            (6, 30, 8, 31),
            (9, 30, 10, 31),
            (12, 31, 4, 30),
        ):
            period = datetime(year, month, day)
            deadline_year = year + 1 if month == 12 else year
            deadline = datetime(deadline_year, deadline_month, deadline_day)
            if deadline <= end:
                candidates.append((period, deadline))
    if not candidates:
        return None, None
    period, deadline = max(candidates, key=lambda item: item[0])
    return period.strftime("%Y%m%d"), deadline.strftime("%Y-%m-%d")


def _count_csv_records(path: Path) -> int:
    if not path.exists():
        return 0
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return sum(1 for _ in csv.DictReader(handle))
    except (OSError, UnicodeDecodeError, csv.Error, TypeError, ValueError):
        return 0


def _audit_period_based(*, root_dir: Path, end_day: str) -> dict[str, PeriodCoverageAudit]:
    quarterly_dir = root_dir / "trad_data" / "unified" / "raw" / "stock" / "fina_indicator" / "quarterly"
    expected_period, deadline = _quarter_period_and_deadline(end_day=end_day)
    if expected_period is None:
        return {
            "fina_indicator": {
                "key": "fina_indicator",
                "dir": quarterly_dir.as_posix(),
                "storage_mode": "period_based",
                "expected_period": None,
                "expected_deadline": None,
                "expected_file": None,
                "expected_file_exists": False,
                "expected_record_count": 0,
                "baseline_file": None,
                "baseline_record_count": 0,
                "ratio_vs_baseline": None,
                "status": "not_due",
                "note": "季报按报告期/PIT 检查，不按交易日文件存在判断",
            }
        }

    expected_file = quarterly_dir / f"{expected_period}_fina_indicator.csv"
    expected_count = _count_csv_records(expected_file)
    candidates: list[tuple[Path, int]] = []
    for path in sorted(quarterly_dir.glob("*_fina_indicator.csv")):
        if path == expected_file:
            continue
        count = _count_csv_records(path)
        if count > 0:
            candidates.append((path, count))
    baseline_path, baseline_count = max(candidates, key=lambda item: item[1], default=(None, 0))
    ratio = float(expected_count / baseline_count) if baseline_count else None
    if not expected_file.exists():
        status = "missing"
    elif expected_count <= 0:
        status = "empty"
    elif ratio is not None and ratio < 0.2:
        status = "partial"
    else:
        status = "ready"
    return {
        "fina_indicator": {
            "key": "fina_indicator",
            "dir": quarterly_dir.as_posix(),
            "storage_mode": "period_based",
            "expected_period": expected_period,
            "expected_deadline": deadline,
            "expected_file": expected_file.as_posix(),
            "expected_file_exists": expected_file.exists(),
            "expected_record_count": int(expected_count),
            "baseline_file": baseline_path.name if baseline_path else None,
            "baseline_record_count": int(baseline_count),
            "ratio_vs_baseline": round(ratio, 4) if ratio is not None else None,
            "status": status,
            "note": "季报按报告期/PIT 检查；partial 表示文件存在但记录数显著低于历史完整期",
        }
    }


def _days_between(*, end_day: str, latest_day: str | None) -> int | None:
    if not latest_day:
        return None
    try:
        return (datetime.strptime(end_day, "%Y%m%d") - datetime.strptime(str(latest_day), "%Y%m%d")).days
    except ValueError:
        return None


def _present_version_days(*, root: Path, filename_regex: str) -> list[str]:
    if not root.exists():
        return []
    pat = re.compile(filename_regex)
    out: list[str] = []
    for p in root.glob("*.csv"):
        m = pat.match(p.name)
        if m:
            out.append(str(m.group(1)).replace("-", "")[:8])
    return sorted(set(out))


def _audit_global_versioned_sector_snapshots(*, root_dir: Path, end_day: str) -> SectorGlobalSnapshotsAudit:
    items: dict[str, SectorGlobalSnapshotItem] = {}
    specs = {
        "ths_index": (
            root_dir / "trad_data" / "unified" / "raw" / "sector" / "ths_index",
            r"^ths_index_(\d{8})\.csv$",
        ),
        "ths_member": (
            root_dir / "trad_data" / "unified" / "raw" / "sector" / "ths_member",
            r"^ths_member_(\d{8})\.csv$",
        ),
    }
    missing: list[str] = []
    for key, (root, regex) in specs.items():
        versions = _present_version_days(root=root, filename_regex=regex)
        # A global snapshot newer than end_day is not valid point-in-time input.
        # Keep it visible for diagnostics, but resolve the usable version only
        # from versions at or before the requested as-of date.
        available = [day for day in versions if day <= end_day]
        latest = available[-1] if available else None
        future_versions = [day for day in versions if day > end_day]
        status = "ready" if latest else "future_only" if future_versions else "missing"
        if latest is None:
            missing.append(key)
        items[key] = {
            "dir": root.as_posix(),
            "versions_total": int(len(versions)),
            "latest_version_day": latest,
            "latest_available_version_day": versions[-1] if versions else None,
            "future_version_days": future_versions,
            "lag_days_vs_end_day": _days_between(end_day=end_day, latest_day=latest),
            "status": status,
            "note": "global_versioned 快照；用于板块列表/成分近似 as_of，不得读作逐日真实历史成分",
        }
    return {
        "status": "ready" if not missing else "missing",
        "missing": missing,
        "items": items,
    }


def _present_market_breadth_history_days(*, history_dir: Path) -> set[str]:
    if not history_dir.exists():
        return set()
    pat = re.compile(r"^(\d{4}-\d{2}-\d{2}|\d{8})_.*market_breadth_daily\.json$")
    out: set[str] = set()
    for p in history_dir.glob("*.json"):
        m = pat.match(p.name)
        if not m:
            continue
        day = str(m.group(1)).replace("-", "")[:8]
        if len(day) == 8:
            out.add(day)
    return out


def _audit_market_breadth_history(
    *,
    root_dir: Path,
    open_days: list[str],
    start_day: str,
    end_day: str,
) -> MarketBreadthHistoryAudit:
    history_dir = root_dir / "runtime_data" / "market_breadth_daily_history"
    last_path = root_dir / "runtime_data" / "market_breadth_daily_last.json"
    present = _present_market_breadth_history_days(history_dir=history_dir)
    window = [d for d in open_days if d >= start_day]
    missing = [d for d in window if d not in present]
    latest = max(present) if present else None
    latest_last_as_of = None
    if last_path.exists():
        try:
            latest_payload = json.loads(last_path.read_text(encoding="utf-8"))
            latest_last_as_of = str(latest_payload.get("as_of_date") or latest_payload.get("source_trade_date") or "")
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            latest_last_as_of = None
    present_count = len([d for d in window if d in present])
    coverage_ratio = float(present_count / len(window)) if window else 0.0
    status = "ready" if window and coverage_ratio >= 0.95 else "sparse"
    return {
        "status": status,
        "dir": history_dir.as_posix(),
        "last_path": last_path.as_posix(),
        "latest_history_day": latest,
        "latest_last_as_of": latest_last_as_of,
        "lag_days_vs_end_day": _days_between(end_day=end_day, latest_day=latest),
        "open_days_in_window": int(len(window)),
        "present_in_window": int(present_count),
        "missing_in_window": int(len(missing)),
        "coverage_ratio": float(coverage_ratio),
        "missing_sample": missing[:10],
        "missing_tail_sample": missing[-10:] if len(missing) > 10 else missing,
        "note": "facts-only 市场广度历史；v10.1 接入前需要逐交易日覆盖，禁止用单日 latest 静默填满历史",
    }


def _build_rl_raw_env_facts_readiness(
    *,
    datasets: list[DatasetCoverageAuditRow],
    dataset_specs: list[DatasetSpec],
    market_breadth_history: MarketBreadthHistoryAudit,
    sector_global_snapshots: SectorGlobalSnapshotsAudit,
    root_dir: Path,
    open_days: list[str],
    end_day: str,
    research_window_calendar_days: int,
) -> RlRawEnvFactsReadiness:
    research_window_start_day = (
        datetime.strptime(end_day, "%Y%m%d")
        - timedelta(days=max(1, int(research_window_calendar_days)))
    ).strftime("%Y%m%d")
    dataset_map = {row["key"]: row for row in datasets}
    spec_map = {spec.key: spec for spec in dataset_specs}
    research_open_days = [day for day in open_days if day >= research_window_start_day]
    required_sector_keys = [
        "ths_daily_snapshot",
        "ths_industry_moneyflow_snapshot",
        "ths_concept_moneyflow_snapshot",
    ]
    sector_recent_missing: dict[str, list[str]] = {}
    for key in required_sector_keys:
        spec = spec_map.get(key)
        present = _present_days_for_dataset(root_dir=root_dir, spec=spec) if spec else set()
        sector_recent_missing[key] = [day for day in research_open_days if day not in present]
    breadth_present = _present_market_breadth_history_days(
        history_dir=root_dir / "runtime_data" / "market_breadth_daily_history"
    )
    breadth_recent_missing = [
        day
        for day in research_open_days
        if day not in breadth_present
    ]
    historical_limitations: list[str] = []
    if market_breadth_history["missing_in_window"] > len(breadth_recent_missing):
        historical_limitations.append("market_breadth_gaps_before_research_window")
    if any(
        int(row["missing_in_window"]) > len(sector_recent_missing.get(key, []))
        for key in required_sector_keys
        if (row := dataset_map.get(key)) is not None
    ):
        historical_limitations.append("sector_history_gaps_before_research_window")
    blockers: list[str] = []
    if breadth_recent_missing:
        blockers.append("raw_breadth_research_window_gaps")
    if sector_global_snapshots["status"] != "ready":
        blockers.append("sector_global_snapshots_missing")
    if any(sector_recent_missing.values()):
        blockers.append("sector_research_window_gaps")
    return {
        "status": "ready" if not blockers else "blocked",
        "blockers": blockers,
        "assessment_scope": "candidate_research_input_window",
        "research_window_calendar_days": int(research_window_calendar_days),
        "research_window_start_day": research_window_start_day,
        "research_window_open_days": len(research_open_days),
        "raw_breadth_history_status": market_breadth_history["status"],
        "raw_breadth_research_window_missing_open_days": breadth_recent_missing,
        "sector_global_snapshot_status": sector_global_snapshots["status"],
        "sector_research_window_missing_open_days": sector_recent_missing,
        "historical_limitations": historical_limitations,
        "recommendation": (
            "recent_raw_breadth_and_sector_facts_ready_for_candidate_research"
            if not blockers
            else "repair_research_window_gaps_before_candidate_research"
        ),
        "facts_only": True,
        "no_training_or_trading_behavior_change": True,
        "formal_serving_or_trading_gate": False,
    }


def _resolve_rl_research_window_calendar_days(*, root_dir: Path) -> int:
    """Use the current four-seat RL recipe instead of an unrelated fixed audit horizon."""
    default_days = 80
    schedule_path = root_dir / "config" / "training_schedule.json"
    try:
        payload = json.loads(schedule_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return default_days
    if not isinstance(payload, dict):
        return default_days
    window_days: list[int] = []
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        row = payload.get(trader_type)
        if not isinstance(row, dict):
            continue
        try:
            value = int(row.get("window_days", 0))
        except (TypeError, ValueError):
            continue
        if 20 <= value <= 365:
            window_days.append(value)
    return max(window_days) if window_days else default_days


def _audit_adj_factor_dual_storage(*, root_dir: Path, end_day: str) -> AdjFactorDualStorageAudit:
    """检查 adj_factor 的"日快照 -> symbol 文件"双存储是否具备基本可用性（facts-only）。"""
    symbol_dir = root_dir / "trad_data" / "unified" / "raw" / "stock" / "adj_factor" / "symbol"
    snapshot_p = (
        root_dir
        / "trad_data"
        / "unified"
        / "raw"
        / "stock"
        / "adj_factor"
        / "daily"
        / f"{end_day}_adj_factor.csv"
    )

    out: AdjFactorDualStorageAudit = {
        "status": "unknown",
        "end_day": str(end_day),
        "snapshot_path": snapshot_p.as_posix(),
        "symbol_dir": symbol_dir.as_posix(),
        "symbol_files_count": 0,
        "sample_symbols": [],
        "missing_sample_symbols": [],
    }

    try:
        if not snapshot_p.exists():
            out["status"] = "missing_snapshot"
            return out
        if not symbol_dir.exists():
            out["status"] = "missing_symbol_dir"
            return out
        if not symbol_dir.is_dir():
            out["status"] = "symbol_dir_not_dir"
            return out

        # Count current symbol files (best-effort).
        try:
            out["symbol_files_count"] = int(len(list(symbol_dir.glob("*_adj_factor.csv"))))
        except (OSError, ValueError, OverflowError):
            out["symbol_files_count"] = 0

        # Sample a few symbols from snapshot to validate conversion.
        sample: list[str] = []
        with snapshot_p.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                sym = str(row.get("symbol") or row.get("ts_code") or "").strip()
                if not sym:
                    continue
                sample.append(sym)
                if len(sample) >= 3:
                    break
        out["sample_symbols"] = list(sample)

        missing: list[str] = []
        for sym in sample:
            fp = symbol_dir / f"{sym}_adj_factor.csv"
            if not fp.exists():
                missing.append(sym)
        out["missing_sample_symbols"] = list(missing)

        if sample and not missing:
            out["status"] = "ok"
        elif sample and missing:
            out["status"] = "incomplete_symbol_store"
        else:
            out["status"] = "snapshot_empty_or_no_symbols"
        return out
    except (OSError, UnicodeDecodeError, csv.Error, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover - best effort
        out["status"] = "error"
        out["error"] = str(exc)
        return out


def generate_raw_snapshot_coverage_audit_report(
    *,
    end_day: str | None = None,
    lookback_years: float = 3.0,
    write: bool = True,
    root_dir: str | Path = ".",
    calendar_ssot: str | Path = CALENDAR_SSOT_DEFAULT,
    out_last: str | Path = OUT_LAST_DEFAULT,
    datasets: list[DatasetSpec] | None = None,
    readiness_dataset_specs: list[DatasetSpec] | None = None,
    include_related_facts: bool = True,
    cyq_expected_symbols: list[str] | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> RawSnapshotCoveragePayload:
    """Generate facts-only coverage audit report.

    - 默认 end_day=昨天：避免把"今天未收盘/未落盘"误判为缺口；
    - write=True 时写入 out_last（SSOT）。
    - include_related_facts=False 时仅输出所选日快照的覆盖结果。
    """

    root = Path(root_dir)
    cal = Path(calendar_ssot)
    out_path = Path(out_last)
    end_day_r = _resolve_end_day(end_day=end_day, now_fn=now_fn)

    open_days = _read_open_days_upto(calendar_ssot=cal, end_day=end_day_r)
    if not open_days:
        error_payload: RawSnapshotCoveragePayload = {
            "status": "error",
            "error": f"calendar SSOT unavailable: {cal.as_posix()}",
            "generated_at": _utc_now_iso(now_fn=now_fn),
            "facts_only": True,
        }
        if write:
            _publish_latest_payload(out_path=out_path, payload=error_payload, end_day=end_day_r)
        return error_payload

    start_day = (
        datetime.strptime(end_day_r, "%Y%m%d") - timedelta(days=int(float(lookback_years) * 365.25))
    ).strftime("%Y%m%d")

    specs = datasets if datasets is not None else list(DATASETS_DEFAULT)
    # A caller may intentionally audit a narrow operational subset (for
    # example, the trade-executability gate).  RL candidate readiness is a
    # separate facts view and must not interpret that subset as proof that
    # sector/breadth inputs were absent.  Callers that use a narrow `datasets`
    # list can provide the complete readiness specs explicitly; the default
    # remains backward-compatible for standalone audits and tests.
    readiness_specs = (
        list(readiness_dataset_specs)
        if readiness_dataset_specs is not None
        else list(specs)
    )
    latest_expected_open_day = str(open_days[-1]) if open_days else ""
    trailing_expected_open_days = [str(d) for d in open_days[-5:]]
    results = [
        _audit_one(
            root_dir=root,
            spec=spec,
            open_days=open_days,
            start_day=start_day,
            latest_expected_open_day=latest_expected_open_day,
            trailing_expected_open_days=trailing_expected_open_days,
            cyq_expected_symbols=cyq_expected_symbols,
        )
        for spec in specs
    ]
    missing_required_total = 0
    missing_required_latest_expected_total = 0
    missing_required_tail5_total = 0
    datasets_missing_latest_expected: list[str] = []
    datasets_missing_tail5: list[str] = []
    for r in results:
        if r["required_each_open_day"]:
            missing_required_total += r["missing_in_window"]
            if r["missing_latest_expected_open_day"]:
                missing_required_latest_expected_total += 1
                datasets_missing_latest_expected.append(r["key"])
            tail_missing_count = len(r["missing_trailing_open_days"])
            if tail_missing_count > 0:
                missing_required_tail5_total += tail_missing_count
                datasets_missing_tail5.append(r["key"])

    payload: RawSnapshotCoveragePayload = {
        "status": "success",
        "generated_at": _utc_now_iso(now_fn=now_fn),
        "facts_only": True,
        "inputs": {
            "end_day": end_day_r,
            "start_day": start_day,
            "lookback_years": float(lookback_years),
            "calendar_ssot": cal.as_posix(),
            "root_dir": root.as_posix(),
        },
        "summary": {
            "missing_required_total": int(missing_required_total),
            "latest_expected_open_day": latest_expected_open_day or None,
            "trailing_expected_open_days": list(trailing_expected_open_days),
            "missing_required_latest_expected_total": int(missing_required_latest_expected_total),
            "missing_required_tail5_total": int(missing_required_tail5_total),
            "datasets_missing_latest_expected": sorted([k for k in set(datasets_missing_latest_expected) if k]),
            "datasets_missing_tail5": sorted([k for k in set(datasets_missing_tail5) if k]),
            "datasets_total": len(results),
        },
        "datasets": results,
    }
    if include_related_facts:
        macro = _audit_macro(root_dir=root, end_day=end_day_r)
        period_based = _audit_period_based(root_dir=root, end_day=end_day_r)
        registered_data_types = _audit_registered_data_types(
            root_dir=root,
            end_day=end_day_r,
            datasets=results,
            period_based=period_based,
        )
        market_breadth_history = _audit_market_breadth_history(
            root_dir=root,
            open_days=open_days,
            start_day=start_day,
            end_day=end_day_r,
        )
        sector_global_snapshots = _audit_global_versioned_sector_snapshots(root_dir=root, end_day=end_day_r)
        rl_research_window_calendar_days = _resolve_rl_research_window_calendar_days(root_dir=root)
        payload.update(
            {
                "macro": macro,
                "period_based": period_based,
                "registered_data_types": registered_data_types,
                "market_breadth_history": market_breadth_history,
                "sector_global_snapshots": sector_global_snapshots,
                "rl_raw_env_facts_readiness": _build_rl_raw_env_facts_readiness(
                    datasets=results,
                    dataset_specs=readiness_specs,
                    market_breadth_history=market_breadth_history,
                    sector_global_snapshots=sector_global_snapshots,
                    root_dir=root,
                    open_days=open_days,
                    end_day=end_day_r,
                    research_window_calendar_days=rl_research_window_calendar_days,
                ),
                # dual_storage: 指"date snapshot -> symbol 文件"的派生链路可用性证据（facts-only）。
                "dual_storage": {
                    "adj_factor": _audit_adj_factor_dual_storage(root_dir=root, end_day=end_day_r),
                },
            }
        )
    if write:
        _publish_latest_payload(out_path=out_path, payload=payload, end_day=end_day_r)
    return payload


__all__ = [
    "CALENDAR_SSOT_DEFAULT",
    "OUT_LAST_DEFAULT",
    "AdjFactorDualStorageAudit",
    "DatasetSpec",
    "DATASETS_DEFAULT",
    "DatasetCoverageAuditRow",
    "MacroCoverageAudit",
    "PeriodCoverageAudit",
    "MarketBreadthHistoryAudit",
    "RawSnapshotCoveragePayload",
    "RawSnapshotCoverageSummary",
    "RlRawEnvFactsReadiness",
    "SectorGlobalSnapshotsAudit",
    "SectorGlobalSnapshotItem",
    "generate_raw_snapshot_coverage_audit_report",
]
