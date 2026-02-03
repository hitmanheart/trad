"""
文件路径：zservices/preflight/raw_snapshot_coverage_audit_service.py
文件名：raw_snapshot_coverage_audit_service.py
主要功能/职责：
- 对关键“按交易日落盘”的 raw snapshot 数据做覆盖率审计（facts-only）。
- 不触发任何下载，不依赖数据库，不修改交易/训练行为；只落盘 SSOT 供治理/排障使用。

说明：
- 该服务与 `tools/diagnostics/raw_snapshot_coverage_audit.py` 共享同一份事实口径；
  tools 脚本仅作为 CLI 包装层，核心逻辑以本文件为唯一权威实现，便于 scheduler 调用。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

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
        except Exception:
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
) -> dict[str, Any]:
    present = _present_days_for_dataset(root_dir=root_dir, spec=spec)
    window = [d for d in open_days if d >= start_day]
    missing = [d for d in window if d not in present]
    latest = max(present) if present else None
    return {
        "key": spec.key,
        "dir": spec.rel_dir,
        "required_each_open_day": bool(spec.required_each_open_day),
        "note": spec.note,
        "latest_present_day": latest,
        "open_days_in_window": len(window),
        "present_in_window": len([d for d in window if d in present]),
        "missing_in_window": len(missing),
        "missing_sample": missing[:10],
        "missing_tail_sample": missing[-10:] if len(missing) > 10 else missing,
    }


def _audit_macro(*, root_dir: Path, end_day: str) -> dict[str, Any]:
    macro_dir = root_dir / "trad_data/unified/raw/macro"
    pat = re.compile(r"^(\d{8})_macro\.csv$")
    versions: list[str] = []
    if macro_dir.exists():
        for p in macro_dir.glob("*.csv"):
            m = pat.match(p.name)
            if m:
                versions.append(m.group(1))
    versions = sorted(set(versions))
    latest = versions[-1] if versions else None
    lag_days: int | None = None
    if latest:
        try:
            lag_days = (datetime.strptime(end_day, "%Y%m%d") - datetime.strptime(latest, "%Y%m%d")).days
        except Exception:
            lag_days = None
    return {
        "key": "macro_global_versioned",
        "dir": macro_dir.as_posix(),
        "note": "宏观数据（global_versioned）；关注“最近版本日期”与滞后天数",
        "latest_version_day": latest,
        "versions_total": len(versions),
        "lag_days_vs_end_day": lag_days,
    }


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
) -> dict[str, Any]:
    """Generate facts-only coverage audit report.

    - 默认 end_day=昨天：避免把“今天未收盘/未落盘”误判为缺口；
    - write=True 时写入 out_last（SSOT）。
    """

    root = Path(root_dir)
    cal = Path(calendar_ssot)
    out_path = Path(out_last)
    end_day_r = _resolve_end_day(end_day=end_day, now_fn=now_fn)

    open_days = _read_open_days_upto(calendar_ssot=cal, end_day=end_day_r)
    if not open_days:
        payload: dict[str, Any] = {
            "status": "error",
            "error": f"calendar SSOT unavailable: {cal.as_posix()}",
            "generated_at": _utc_now_iso(now_fn=now_fn),
            "facts_only": True,
        }
        if write:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return payload

    start_day = (
        datetime.strptime(end_day_r, "%Y%m%d") - timedelta(days=int(float(lookback_years) * 365.25))
    ).strftime("%Y%m%d")

    specs = datasets if datasets is not None else list(DATASETS_DEFAULT)
    results = [_audit_one(root_dir=root, spec=spec, open_days=open_days, start_day=start_day) for spec in specs]
    macro = _audit_macro(root_dir=root, end_day=end_day_r)

    missing_required_total = 0
    for r in results:
        if bool(r.get("required_each_open_day")):
            missing_required_total += int(r.get("missing_in_window", 0) or 0)

    payload = {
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
            "datasets_total": len(results),
        },
        "datasets": results,
        "macro": macro,
    }
    if write:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


__all__ = [
    "CALENDAR_SSOT_DEFAULT",
    "OUT_LAST_DEFAULT",
    "DatasetSpec",
    "DATASETS_DEFAULT",
    "generate_raw_snapshot_coverage_audit_report",
]
