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
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TypedDict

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


class SectorGlobalSnapshotItem(TypedDict):
    dir: str
    versions_total: int
    latest_version_day: str | None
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
    raw_breadth_history_status: str
    sector_global_snapshot_status: str
    sector_required_snapshot_missing_in_window: dict[str, int]
    recommendation: str
    facts_only: bool
    no_training_or_trading_behavior_change: bool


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


class RawSnapshotCoveragePayload(TypedDict, total=False):
    status: str
    error: str
    generated_at: str
    facts_only: bool
    inputs: RawSnapshotCoverageInputs
    summary: RawSnapshotCoverageSummary
    datasets: list[DatasetCoverageAuditRow]
    macro: MacroCoverageAudit
    market_breadth_history: MarketBreadthHistoryAudit
    sector_global_snapshots: SectorGlobalSnapshotsAudit
    rl_raw_env_facts_readiness: RlRawEnvFactsReadiness
    dual_storage: RawSnapshotDualStorageAudit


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
        note="龙虎榜 top_list（并非每个交易日必然有上榜；缺失可视作 no_data）",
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
        key="margin_detail_snapshot",
        rel_dir="trad_data/unified/raw/stock/margin/daily",
        filename_regex=r"^(\d{8})_margin\.csv$",
        required_each_open_day=False,
        note="融资融券（margin_detail 个股级别日快照；消费端特征接入需独立回测验证）",
    ),
]


def _utc_now_iso(now_fn: Callable[[], datetime] | None = None) -> str:
    now = now_fn() if now_fn else datetime.now(tz=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.replace(microsecond=0).isoformat()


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


def _present_days_for_dataset(*, root_dir: Path, spec: DatasetSpec) -> set[str]:
    root = root_dir / spec.rel_dir
    if not root.exists():
        return set()
    pat = re.compile(spec.filename_regex)
    out: set[str] = set()
    for p in root.glob("*.csv"):
        m = pat.match(p.name)
        if m:
            out.add(m.group(1))
    return out


def _audit_one(
    *,
    root_dir: Path,
    spec: DatasetSpec,
    open_days: list[str],
    start_day: str,
    latest_expected_open_day: str,
    trailing_expected_open_days: list[str],
) -> DatasetCoverageAuditRow:
    present = _present_days_for_dataset(root_dir=root_dir, spec=spec)
    window = [d for d in open_days if d >= start_day]
    missing = [d for d in window if d not in present]
    missing_set = set(missing)
    latest = max(present) if present else None
    missing_latest_expected_open_day = bool(latest_expected_open_day and latest_expected_open_day in missing_set)
    missing_trailing_open_days = [d for d in trailing_expected_open_days if d in missing_set]
    return {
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
        latest = versions[-1] if versions else None
        if latest is None:
            missing.append(key)
        items[key] = {
            "dir": root.as_posix(),
            "versions_total": int(len(versions)),
            "latest_version_day": latest,
            "lag_days_vs_end_day": _days_between(end_day=end_day, latest_day=latest),
            "status": "ready" if latest else "missing",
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
    market_breadth_history: MarketBreadthHistoryAudit,
    sector_global_snapshots: SectorGlobalSnapshotsAudit,
) -> RlRawEnvFactsReadiness:
    dataset_map = {row["key"]: row for row in datasets}
    required_sector_keys = [
        "ths_daily_snapshot",
        "ths_industry_moneyflow_snapshot",
        "ths_concept_moneyflow_snapshot",
    ]
    sector_missing = {
        key: int(row["missing_in_window"]) if (row := dataset_map.get(key)) else 0
        for key in required_sector_keys
    }
    blockers: list[str] = []
    if market_breadth_history["status"] != "ready":
        blockers.append("raw_breadth_history_sparse")
    if sector_global_snapshots["status"] != "ready":
        blockers.append("sector_global_snapshots_missing")
    if any(v > 0 for v in sector_missing.values()):
        blockers.append("sector_daily_or_moneyflow_snapshot_gaps")
    return {
        "status": "ready" if not blockers else "blocked",
        "blockers": blockers,
        "raw_breadth_history_status": market_breadth_history["status"],
        "sector_global_snapshot_status": sector_global_snapshots["status"],
        "sector_required_snapshot_missing_in_window": sector_missing,
        "recommendation": (
            "raw_breadth_and_sector_raw_facts_can_be_considered_for_v10_1"
            if not blockers
            else "keep_v10_raw_breadth_deferred_and_collect_coverage_evidence_first"
        ),
        "facts_only": True,
        "no_training_or_trading_behavior_change": True,
    }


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
    now_fn: Callable[[], datetime] | None = None,
) -> RawSnapshotCoveragePayload:
    """Generate facts-only coverage audit report.

    - 默认 end_day=昨天：避免把"今天未收盘/未落盘"误判为缺口；
    - write=True 时写入 out_last（SSOT）。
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
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(error_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return error_payload

    start_day = (
        datetime.strptime(end_day_r, "%Y%m%d") - timedelta(days=int(float(lookback_years) * 365.25))
    ).strftime("%Y%m%d")

    specs = datasets if datasets is not None else list(DATASETS_DEFAULT)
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
        )
        for spec in specs
    ]
    macro = _audit_macro(root_dir=root, end_day=end_day_r)
    market_breadth_history = _audit_market_breadth_history(
        root_dir=root,
        open_days=open_days,
        start_day=start_day,
        end_day=end_day_r,
    )
    sector_global_snapshots = _audit_global_versioned_sector_snapshots(root_dir=root, end_day=end_day_r)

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
        "macro": macro,
        "market_breadth_history": market_breadth_history,
        "sector_global_snapshots": sector_global_snapshots,
        "rl_raw_env_facts_readiness": _build_rl_raw_env_facts_readiness(
            datasets=results,
            market_breadth_history=market_breadth_history,
            sector_global_snapshots=sector_global_snapshots,
        ),
        # dual_storage: 指"date snapshot -> symbol 文件"的派生链路可用性证据（facts-only）。
        "dual_storage": {
            "adj_factor": _audit_adj_factor_dual_storage(root_dir=root, end_day=end_day_r),
        },
    }
    if write:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


__all__ = [
    "CALENDAR_SSOT_DEFAULT",
    "OUT_LAST_DEFAULT",
    "AdjFactorDualStorageAudit",
    "DatasetSpec",
    "DATASETS_DEFAULT",
    "DatasetCoverageAuditRow",
    "MacroCoverageAudit",
    "MarketBreadthHistoryAudit",
    "RawSnapshotCoveragePayload",
    "RawSnapshotCoverageSummary",
    "RlRawEnvFactsReadiness",
    "SectorGlobalSnapshotsAudit",
    "SectorGlobalSnapshotItem",
    "generate_raw_snapshot_coverage_audit_report",
]
