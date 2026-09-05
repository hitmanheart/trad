#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/check_financial_snapshot_freshness.py
文件名：check_financial_snapshot_freshness.py
文件职责：
- 只读诊断本地财务快照（fina_indicator quarterly + PIT）对重点股票是否新鲜；
- 识别"季度原表已存在但疑似只落了披露季早期半成品"的风险；
- 识别 `fina_indicator.meta.json` 中 PIT / quarterly 共用同一 key 空间带来的可观测性噪音。

设计约束：
- 只读：不触发下载、不联网、不修复元数据；
- 面向 holdings / watchlist 的小批量核查，而不是全市场重扫。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "runtime_data"
OUT_LAST = RUNTIME_DIR / "financial_snapshot_freshness_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "financial_snapshot_freshness_history"
SYMBOL_RE = re.compile(r"\b\d{6}\.(?:SZ|SH)\b")
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _ensure_repo_on_path() -> None:
    container_repo = Path("/app")
    if container_repo.exists() and (container_repo / "config").exists():
        repo = container_repo
    else:
        repo = REPO_ROOT
    sys.path.insert(0, str(repo))


_ensure_repo_on_path()

from config.path_manager import get_path_manager  # noqa: E402
from share.types import DataType  # noqa: E402
from share.utils.fina_indicator_pit import FinaIndicatorPitProvider  # noqa: E402
from zservices.data.core.metadata_manager import MetadataManager  # noqa: E402


def _resolve_existing_path(candidates: list[Path]) -> Path:
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


@dataclass(frozen=True)
class QuarterlyExpectation:
    end_date: str
    deadline: str


def _atomic_write_json(path: Path, payload: JsonDict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="只读检查重点股票的本地财务快照新鲜度",
    )
    parser.add_argument(
        "--symbols",
        nargs="*",
        default=[],
        help="待检查股票，如 002475.SZ 000988.SZ",
    )
    parser.add_argument(
        "--stock-pool-md",
        default="",
        help="可选：从 markdown 中提取股票代码，例如 G:/gp/trading_system/docs/10_股票池.md",
    )
    parser.add_argument(
        "--as-of-date",
        default="",
        help="参考日期，格式 YYYY-MM-DD；默认今天",
    )
    return parser.parse_args()


def _normalize_symbol_list(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        sym = str(raw or "").strip().upper()
        if not sym:
            continue
        if sym not in seen:
            seen.add(sym)
            out.append(sym)
    return out


def _load_symbols_from_md(path: Path) -> list[str]:
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    return _normalize_symbol_list(SYMBOL_RE.findall(text))


def _resolve_as_of_date(raw: str) -> date:
    if str(raw or "").strip():
        return datetime.strptime(str(raw).strip(), "%Y-%m-%d").date()
    return datetime.now().date()


def _quarter_end_for_month(year: int, month: int) -> tuple[int, int]:
    if month <= 3:
        return 3, 31
    if month <= 6:
        return 6, 30
    if month <= 9:
        return 9, 30
    return 12, 31


def _quarter_deadline(end_date: date) -> date:
    if end_date.month == 3:
        return date(end_date.year, 4, 30)
    if end_date.month == 6:
        return date(end_date.year, 8, 31)
    if end_date.month == 9:
        return date(end_date.year, 10, 31)
    return date(end_date.year + 1, 4, 30)


def _iter_recent_quarter_ends(as_of: date, limit: int = 8) -> list[date]:
    out: list[date] = []
    year = as_of.year
    month = as_of.month
    q_month, q_day = _quarter_end_for_month(year, month)
    cur = date(year, q_month, q_day)
    if cur > as_of:
        if q_month == 3:
            cur = date(year - 1, 12, 31)
        else:
            prev_month = {6: 3, 9: 6, 12: 9}[q_month]
            prev_day = 31 if prev_month in {3, 12} else 30
            cur = date(year, prev_month, prev_day)
    for _ in range(max(1, int(limit))):
        out.append(cur)
        if cur.month == 3:
            cur = date(cur.year - 1, 12, 31)
        elif cur.month == 6:
            cur = date(cur.year, 3, 31)
        elif cur.month == 9:
            cur = date(cur.year, 6, 30)
        else:
            cur = date(cur.year, 9, 30)
    return out


def _latest_expected_disclosed_quarter(as_of: date) -> QuarterlyExpectation | None:
    candidates: list[QuarterlyExpectation] = []
    for end_dt in _iter_recent_quarter_ends(as_of=as_of, limit=10):
        deadline = _quarter_deadline(end_dt)
        if deadline <= as_of:
            candidates.append(
                QuarterlyExpectation(
                    end_date=end_dt.strftime("%Y%m%d"),
                    deadline=deadline.strftime("%Y-%m-%d"),
                )
            )
    if not candidates:
        return None
    return max(candidates, key=lambda x: x.end_date)


def _count_csv_rows(path: Path) -> int:
    try:
        with path.open("r", encoding="utf-8", newline="") as f:
            rows = sum(1 for _ in f)
    except OSError:
        return 0
    return max(0, rows - 1)


def _load_latest_pit_frame(pit_dir: Path) -> tuple[str, pd.DataFrame]:
    files = sorted(pit_dir.glob("*_fina_pit.csv"))
    if not files:
        return "", pd.DataFrame()
    latest = files[-1]
    try:
        df = pd.read_csv(latest, usecols=lambda c: c in {"symbol", "pit_date", "ann_date", "end_date", "roe", "gross_margin", "debt_to_assets", "ocf_to_or", "current_ratio"})
    except (OSError, ValueError, pd.errors.ParserError):
        return latest.name[:8], pd.DataFrame()
    if "symbol" in df.columns:
        df["symbol"] = df["symbol"].astype(str)
    return latest.name[:8], df


def _load_pit_frame_as_of(*, raw_root: Path, as_of: date) -> tuple[str, pd.DataFrame, str]:
    """Build a read-only PIT frame for the requested date.

    The on-disk PIT directory is an append-only cache and may lag the quarterly
    source after a data refresh.  Diagnostics must not treat its filename as
    the current source of truth, so rebuild in memory from quarterly rows.
    """

    as_of_yyyymmdd = as_of.strftime("%Y%m%d")
    try:
        provider = FinaIndicatorPitProvider(data_root=raw_root)
        frame = provider.build_snapshot_frame(as_of_date=as_of_yyyymmdd)
        if isinstance(frame, pd.DataFrame) and not frame.empty:
            return as_of_yyyymmdd, frame, "in_memory_quarterly_pit"
    except (OSError, ValueError, TypeError, RuntimeError):
        pass
    stored_date, stored_frame = _load_latest_pit_frame(raw_root / "stock" / "fina_indicator" / "pit")
    return stored_date, stored_frame, "on_disk_fallback"


def _load_quarterly_rows_for_symbols(quarterly_dir: Path, symbols: list[str]) -> dict[str, JsonRows]:
    symbol_set = set(symbols)
    out: dict[str, JsonRows] = {sym: [] for sym in symbols}
    for fp in sorted(quarterly_dir.glob("*_fina_indicator.csv")):
        try:
            df = pd.read_csv(
                fp,
                usecols=lambda c: c
                in {
                    "symbol",
                    "ts_code",
                    "ann_date",
                    "end_date",
                    "roe",
                    "gross_margin",
                    "debt_to_assets",
                    "ocf_to_or",
                    "current_ratio",
                },
            )
        except (OSError, ValueError, pd.errors.ParserError):
            continue
        if df.empty:
            continue
        if "symbol" not in df.columns and "ts_code" in df.columns:
            df = df.rename(columns={"ts_code": "symbol"})
        if "symbol" not in df.columns:
            continue
        df["symbol"] = df["symbol"].astype(str)
        hit = df[df["symbol"].isin(symbol_set)].copy()
        if hit.empty:
            continue
        hit["_source_file"] = fp.name
        for row in hit.to_dict(orient="records"):
            normalized_row = {str(key): value for key, value in row.items()}
            sym = str(normalized_row.get("symbol") or "")
            if sym in out:
                out[sym].append(normalized_row)
    return out


def _build_symbol_report(
    *,
    symbol: str,
    pit_df: pd.DataFrame,
    quarterly_rows: JsonRows,
    expected_quarter_end: str | None,
) -> JsonDict:
    pit_row: JsonDict | None = None
    if not pit_df.empty and "symbol" in pit_df.columns:
        hit = pit_df[pit_df["symbol"] == symbol]
        if not hit.empty:
            pit_row = {str(key): value for key, value in hit.iloc[-1].to_dict().items()}

    latest_quarter_row: JsonDict | None = None
    if quarterly_rows:
        latest_quarter_row = max(
            quarterly_rows,
            key=lambda x: (str(x.get("end_date") or ""), str(x.get("ann_date") or "")),
        )

    latest_pit_end = str((pit_row or {}).get("end_date") or "")
    latest_pit_ann = str((pit_row or {}).get("ann_date") or "")
    latest_quarter_end = str((latest_quarter_row or {}).get("end_date") or "")
    latest_quarter_ann = str((latest_quarter_row or {}).get("ann_date") or "")

    stale_reasons: list[str] = []
    if expected_quarter_end:
        if latest_pit_end and latest_pit_end < expected_quarter_end:
            stale_reasons.append(f"pit_end_date_behind_expected:{latest_pit_end}<{expected_quarter_end}")
        if latest_quarter_end and latest_quarter_end < expected_quarter_end:
            stale_reasons.append(f"quarterly_end_date_behind_expected:{latest_quarter_end}<{expected_quarter_end}")
        if not latest_pit_end:
            stale_reasons.append("pit_missing_symbol")
        if not latest_quarter_end:
            stale_reasons.append("quarterly_missing_symbol")

    return {
        "symbol": symbol,
        "latest_pit": {
            "pit_date": str((pit_row or {}).get("pit_date") or ""),
            "ann_date": latest_pit_ann,
            "end_date": latest_pit_end,
            "roe": (pit_row or {}).get("roe"),
            "debt_to_assets": (pit_row or {}).get("debt_to_assets"),
            "ocf_to_or": (pit_row or {}).get("ocf_to_or"),
            "current_ratio": (pit_row or {}).get("current_ratio"),
        },
        "latest_quarterly_row": {
            "source_file": str((latest_quarter_row or {}).get("_source_file") or ""),
            "ann_date": latest_quarter_ann,
            "end_date": latest_quarter_end,
            "roe": (latest_quarter_row or {}).get("roe"),
            "debt_to_assets": (latest_quarter_row or {}).get("debt_to_assets"),
            "ocf_to_or": (latest_quarter_row or {}).get("ocf_to_or"),
            "current_ratio": (latest_quarter_row or {}).get("current_ratio"),
        },
        "stale": bool(stale_reasons),
        "stale_reasons": stale_reasons,
    }


def run_check(*, symbols: list[str], as_of: date) -> JsonDict:
    pm = get_path_manager()
    raw_root = _resolve_existing_path(
        [
            REPO_ROOT / "trad_data" / "unified" / "raw",
            Path(pm.get_data_dir("raw")),
            Path(pm.get_trad_data_root()) / "unified" / "raw",
        ]
    )
    quarterly_dir = raw_root / "stock" / "fina_indicator" / "quarterly"
    metadata_root = _resolve_existing_path(
        [
            REPO_ROOT / "trad_data" / "unified" / "metadata",
            Path(pm.get_data_dir("metadata")),
            Path(pm.get_trad_data_root()) / "unified" / "metadata",
        ]
    )
    mm = MetadataManager(metadata_root=str(metadata_root))

    latest_pit_file_date, pit_df, pit_source = _load_pit_frame_as_of(raw_root=raw_root, as_of=as_of)
    quarterly_rows = _load_quarterly_rows_for_symbols(quarterly_dir=quarterly_dir, symbols=symbols)
    expected = _latest_expected_disclosed_quarter(as_of=as_of)

    expected_quarter_file = quarterly_dir / f"{expected.end_date}_fina_indicator.csv" if expected else None
    expected_quarter_row_count = _count_csv_rows(expected_quarter_file) if expected_quarter_file and expected_quarter_file.exists() else 0

    previous_quarter_row_count = 0
    previous_quarter_file = None
    baseline_row_count = 0
    baseline_file = None
    quarter_files = sorted(quarterly_dir.glob("*_fina_indicator.csv"))
    quarter_row_counts: list[tuple[Path, int]] = []
    for fp in quarter_files:
        rows = _count_csv_rows(fp)
        quarter_row_counts.append((fp, rows))
    if expected_quarter_file and expected_quarter_file in quarter_files:
        idx = quarter_files.index(expected_quarter_file)
        if idx > 0:
            previous_quarter_file = quarter_files[idx - 1]
            previous_quarter_row_count = _count_csv_rows(previous_quarter_file)
    larger_history = [(fp, rows) for fp, rows in quarter_row_counts if fp != expected_quarter_file and rows > expected_quarter_row_count]
    if larger_history:
        baseline_file, baseline_row_count = max(larger_history, key=lambda x: x[1])

    partial_quarter_warning = None
    if expected and expected_quarter_row_count > 0 and baseline_row_count > 0:
        ratio = expected_quarter_row_count / max(1, baseline_row_count)
        if ratio < 0.2:
            partial_quarter_warning = {
                "expected_quarter_end": expected.end_date,
                "expected_quarter_rows": expected_quarter_row_count,
                "previous_quarter_file": previous_quarter_file.name if previous_quarter_file else "",
                "previous_quarter_rows": previous_quarter_row_count,
                "baseline_file": baseline_file.name if baseline_file else "",
                "baseline_rows": baseline_row_count,
                "ratio_vs_baseline": round(ratio, 4),
                "reason": "expected_quarter_file_row_count_much_smaller_than_historical_full_quarter",
            }

    metadata_noise: JsonDict = {}
    if expected:
        meta_entry = mm.get_metadata(DataType.FINA_INDICATOR, expected.end_date)
        if isinstance(meta_entry, dict):
            meta_path = str(meta_entry.get("file_path") or "")
            if meta_path and "/quarterly/" not in meta_path.replace("\\", "/"):
                metadata_noise["expected_quarter_key_points_to_non_quarterly_path"] = {
                    "key": expected.end_date,
                    "file_path": meta_path,
                }
    for quarter_end in ["0331", "0630", "0930", "1231"]:
        for key in mm.get_all_keys(DataType.FINA_INDICATOR):
            key_str = str(key)
            if len(key_str) == 8 and key_str.endswith(quarter_end):
                entry = mm.get_metadata(DataType.FINA_INDICATOR, key_str)
                if isinstance(entry, dict):
                    path = str(entry.get("file_path") or "").replace("\\", "/")
                    if path and "/pit/" in path:
                        overwritten = metadata_noise.get("quarter_end_keys_overwritten_by_pit")
                        if not isinstance(overwritten, list):
                            overwritten = []
                            metadata_noise["quarter_end_keys_overwritten_by_pit"] = overwritten
                        overwritten.append({"key": key_str, "file_path": path})

    per_symbol = [
        _build_symbol_report(
            symbol=sym,
            pit_df=pit_df,
            quarterly_rows=quarterly_rows.get(sym) or [],
            expected_quarter_end=(expected.end_date if expected else None),
        )
        for sym in symbols
    ]

    stale_symbols = [row["symbol"] for row in per_symbol if bool(row.get("stale"))]

    return {
        "generated_at": datetime.now().isoformat(),
        "as_of_date": as_of.strftime("%Y-%m-%d"),
        "symbols": symbols,
        "summary": {
            "symbol_count": int(len(symbols)),
            "stale_symbol_count": int(len(stale_symbols)),
            "stale_symbols": stale_symbols,
            "latest_pit_file_date": latest_pit_file_date,
            "pit_source": pit_source,
        },
        "expected_latest_disclosed_quarter": (
            {
                "end_date": expected.end_date,
                "deadline": expected.deadline,
            }
            if expected
            else None
        ),
        "expected_quarter_file": {
            "path": str(expected_quarter_file) if expected_quarter_file else "",
            "exists": bool(expected_quarter_file and expected_quarter_file.exists()),
            "row_count": int(expected_quarter_row_count),
        },
        "partial_quarter_warning": partial_quarter_warning,
        "metadata_noise": metadata_noise,
        "per_symbol": per_symbol,
    }


def main() -> int:
    args = _parse_args()
    symbols = _normalize_symbol_list(list(args.symbols or []))
    if str(args.stock_pool_md or "").strip():
        symbols.extend(_load_symbols_from_md(Path(str(args.stock_pool_md).strip())))
        symbols = _normalize_symbol_list(symbols)
    if not symbols:
        print("ERROR: no symbols provided. Use --symbols or --stock-pool-md", file=sys.stderr)
        return 2

    payload = run_check(
        symbols=symbols,
        as_of=_resolve_as_of_date(str(args.as_of_date or "")),
    )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    hist_path = OUT_HIST_DIR / f"financial_snapshot_freshness_{stamp}.json"
    _atomic_write_json(OUT_LAST, payload)
    _atomic_write_json(hist_path, payload)

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
