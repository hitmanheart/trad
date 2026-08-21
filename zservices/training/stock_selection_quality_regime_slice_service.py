"""
文件路径：zservices/training/stock_selection_quality_regime_slice_service.py
文件名：stock_selection_quality_regime_slice_service.py
文件职责：
- 只读聚合 `runtime_data/stock_selection_quality_history/*.json` 与 `market_env_daily_facts` 正式事实；
- 生成 ICIR 的市场环境切片 SSOT，回答"什么市场环境下排序质量更强/更弱"；
- 输出 `runtime_data/stock_selection_quality_regime_slice_last.json`（+ history）。
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

import pandas as pd

from share.contracts.market_env_contracts import build_market_env_axis_probability_read
from share.validation import (
    append_pandera_readonly_alert,
    get_pandera_readonly_alerts_path,
    validate_dataframe_contract,
)
from zinfra.logging import get_logger
from zservices.training.stock_selection_quality_service import (
    FORWARD_ADJUSTED_PRICE_SEMANTICS,
    FORWARD_ADJUSTED_QUALITY_DESIGN_VERSION,
)

SCHEMA_VERSION = "stock_selection_quality_regime_slice_v2_probability_market"
SLICE_KIND_ORDER = (
    "market_env_probability_top1",
    "market_env_direction_axis_top1",
    "market_env_volatility_axis_top1",
    "market_env_axis_combined_state",
    "market_env_probability_confidence_bucket",
)
SLICE_KIND_LABELS = {
    "market_env_probability_top1": "兼容概率Top1（跨轴）",
    "market_env_direction_axis_top1": "方向轴Top1",
    "market_env_volatility_axis_top1": "波动轴Top1",
    "market_env_axis_combined_state": "方向+波动组合",
    "market_env_probability_confidence_bucket": "兼容跨轴Top2差距桶",
}
DEFAULT_INDEX_SYMBOL_ORDER = ("000001.SH", "000300.SH", "000905.SH", "000852.SH")
_PANDERA_WARNING_ONLY = "warning-only"
_PANDERA_FAIL_FAST = "fail-fast"
logger = get_logger(__name__)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _mean(values: list[float]) -> float:
    return float(sum(values) / len(values)) if values else 0.0


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _set_or_empty(value: object) -> set[object]:
    return set(value) if isinstance(value, set) else set()


def _float_or_default(value: object, default: float = 0.0) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _int_or_default(value: object, default: int = 0) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return int(default)
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _float_list(value: object) -> list[float]:
    return [_float_or_default(item, 0.0) for item in _list_or_empty(value)]


def _mean_float_list(value: object) -> float:
    return _mean(_float_list(value))


def _append_float_metric(payload: JsonDict, key: str, value: object) -> None:
    values = payload.get(key)
    if not isinstance(values, list):
        values = []
        payload[key] = values
    values.append(_float_or_default(value, 0.0))


def _add_resolved_trade_date(payload: JsonDict, value: object) -> None:
    values = payload.get("resolved_trade_dates")
    if not isinstance(values, set):
        values = set()
        payload["resolved_trade_dates"] = values
    values.add(str(value or ""))


def _weighted_mean(rows: JsonRows, key: str, weight_key: str = "sample_days_total") -> float:
    weighted_values: list[tuple[float, float]] = []
    for row in rows:
        value = _float_or_default(row.get(key), 0.0)
        weight = _float_or_default(row.get(weight_key), 0.0)
        if weight > 0.0:
            weighted_values.append((value, weight))
    if weighted_values:
        total_weight = sum(weight for _value, weight in weighted_values)
        if total_weight > 0.0:
            return float(sum(value * weight for value, weight in weighted_values) / total_weight)
    plain_values: list[float] = []
    for row in rows:
        plain_values.append(_float_or_default(row.get(key), 0.0))
    return float(sum(plain_values) / len(plain_values)) if plain_values else 0.0


def _pick_index_symbol(files_by_symbol: JsonDict) -> tuple[str, JsonDict]:
    for symbol in DEFAULT_INDEX_SYMBOL_ORDER:
        payload = files_by_symbol.get(symbol)
        if isinstance(payload, dict):
            return str(symbol), payload
    for symbol, payload in files_by_symbol.items():
        if isinstance(payload, dict):
            return str(symbol), payload
    return "", {}


def _load_market_env_frame(runtime_root: Path) -> tuple[pd.DataFrame, JsonDict]:
    pointer_path = runtime_root / "market_env_daily_facts_last.json"
    pointer = _try_read_json(pointer_path)
    if not isinstance(pointer, dict):
        return pd.DataFrame(), {
            "status": "missing_market_env_daily_facts_pointer",
            "pointer_path": pointer_path.as_posix(),
        }
    files_by_symbol = _dict_or_empty(pointer.get("files_by_index_symbol"))
    index_symbol, csv_meta = _pick_index_symbol(files_by_symbol)
    csv_path = Path(str((csv_meta or {}).get("path") or ""))
    if not index_symbol or not csv_path.exists():
        return pd.DataFrame(), {
            "status": "missing_market_env_daily_facts_csv",
            "pointer_path": pointer_path.as_posix(),
            "facts_csv_path": csv_path.as_posix() if str(csv_path) else "",
        }
    frame = pd.read_csv(csv_path)
    if "trade_date" not in frame.columns:
        return pd.DataFrame(), {
            "status": "market_env_daily_facts_missing_trade_date",
            "pointer_path": pointer_path.as_posix(),
            "facts_csv_path": csv_path.as_posix(),
        }
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last").sort_values("trade_date").reset_index(drop=True)
    if frame.empty:
        return pd.DataFrame(), {
            "status": "market_env_daily_facts_empty",
            "pointer_path": pointer_path.as_posix(),
            "facts_csv_path": csv_path.as_posix(),
        }
    return frame, {
        "status": "ok",
        "pointer_path": pointer_path.as_posix(),
        "facts_csv_path": csv_path.as_posix(),
        "index_symbol": str(index_symbol),
        "trade_date_min": pd.Timestamp(frame["trade_date"].min()).date().isoformat(),
        "trade_date_max": pd.Timestamp(frame["trade_date"].max()).date().isoformat(),
        "row_count": int(len(frame)),
    }


def _resolve_anchor_date(payload: JsonDict) -> pd.Timestamp | None:
    for key in ("window_end", "as_of_date"):
        raw = str(payload.get(key) or "").strip()
        if not raw:
            continue
        ts = pd.Timestamp(raw, tz=None)
        if pd.isna(ts):
            continue
        return ts.normalize()
    return None


def _snapshot_dedupe_key(payload: JsonDict) -> tuple[str, ...]:
    return (
        str(payload.get("source") or ""),
        str(payload.get("execution_mode") or ""),
        str(payload.get("as_of_date") or ""),
        str(payload.get("window_start") or ""),
        str(payload.get("window_end") or ""),
        str(payload.get("feature_set_version") or ""),
        str(payload.get("label_family_version") or ""),
        str(payload.get("training_profile_id") or ""),
    )


def _is_derived_readout_eligible(payload: JsonDict) -> bool:
    metadata = _dict_or_empty(payload.get("metadata"))
    source = str(payload.get("source") or "").strip()
    if source in {"candidate_history_live_scores", "candidate_generation_policy_score_quality"}:
        return False
    value = metadata.get("derived_readout_eligible")
    if value is not True:
        return False
    if source == "stock_selection_history_live_scores" and str(metadata.get("score_semantics") or "").strip() != "formal_selector_final_score":
        return False
    return (
        str(payload.get("design_version") or "").strip() == FORWARD_ADJUSTED_QUALITY_DESIGN_VERSION
        and str(metadata.get("price_adjustment_semantics") or "").strip() == FORWARD_ADJUSTED_PRICE_SEMANTICS
    )


def _build_deduped_snapshots(files: list[Path]) -> tuple[JsonRows, int]:
    latest_by_key: dict[tuple[str, ...], tuple[str, JsonDict]] = {}
    invalid_count = 0
    for path in files:
        payload = _try_read_json(path)
        if not isinstance(payload, dict):
            invalid_count += 1
            continue
        if not _is_derived_readout_eligible(payload):
            continue
        dedupe_key = _snapshot_dedupe_key(payload)
        generated_at = str(payload.get("generated_at") or "")
        prev = latest_by_key.get(dedupe_key)
        if prev is None or generated_at >= prev[0]:
            latest_by_key[dedupe_key] = (generated_at, payload)
    return [item[1] for item in latest_by_key.values()], int(invalid_count)


def _parse_probability_distribution(value: object) -> dict[str, float]:
    raw = value
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (json.JSONDecodeError, TypeError, ValueError):
            raw = None
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for key, item in raw.items():
        try:
            val = float(item)
        except (TypeError, ValueError, OverflowError):
            continue
        if pd.notna(val):
            out[str(key)] = float(max(0.0, min(1.0, val)))
    return out


def _probability_top1_and_margin(row: pd.Series) -> tuple[str, float]:
    distribution = _parse_probability_distribution(
        row.get("market_env_probability_distribution_json")
        or row.get("market_env_probability_distribution")
        or row.get("probability_distribution")
    )
    if not distribution:
        return "probability_distribution_missing", 0.0
    read = build_market_env_axis_probability_read(distribution)
    return str(read.get("probability_market_top1") or ""), _float_or_default(
        read.get("probability_market_top2_margin"), 0.0
    )


def _confidence_bucket(margin: float) -> str:
    if margin >= 0.30:
        return "high_confidence"
    if margin >= 0.10:
        return "medium_confidence"
    return "low_confidence"


def _slice_values_from_env_row(row: pd.Series) -> dict[str, str]:
    distribution = _parse_probability_distribution(
        row.get("market_env_probability_distribution_json")
        or row.get("market_env_probability_distribution")
        or row.get("probability_distribution")
    )
    top1, margin = _probability_top1_and_margin(row)
    read = build_market_env_axis_probability_read(distribution)
    direction = str(read.get("probability_direction_top1") or "")
    volatility = str(read.get("probability_volatility_top1") or "")
    combined = str(read.get("probability_combined_state") or "")
    missing = top1 == "probability_distribution_missing" or not distribution
    return {
        "market_env_probability_top1": top1,
        "market_env_direction_axis_top1": direction if not missing else "probability_distribution_missing",
        "market_env_volatility_axis_top1": volatility if not missing else "probability_distribution_missing",
        "market_env_axis_combined_state": combined if not missing else "probability_distribution_missing",
        "market_env_probability_confidence_bucket": (
            "probability_distribution_missing" if missing else _confidence_bucket(margin)
        ),
    }


def _normalize_pandera_strictness(strictness: str | None) -> str:
    raw = str(strictness or _PANDERA_WARNING_ONLY).strip().lower()
    if raw in {"fail-fast", "fail_fast", "error", "raise"}:
        return _PANDERA_FAIL_FAST
    return _PANDERA_WARNING_ONLY


def _emit_regime_slice_pandera_alert(
    *,
    runtime_root: Path,
    as_of_date: str,
    slice_rows: JsonRows,
    enabled: bool | None = None,
    strictness: str = _PANDERA_WARNING_ONLY,
) -> str | None:
    if not slice_rows:
        return None
    report = validate_dataframe_contract(
        pd.DataFrame(slice_rows),
        "stock_selection_quality_regime_slice_rows",
        enabled=enabled,
    )
    if report is None or report.is_valid:
        return None
    report_path = append_pandera_readonly_alert(
        source="zservices.training.stock_selection_quality_regime_slice_service",
        data_type="stock_selection_quality_regime_slice_rows",
        contract_name="stock_selection_quality_regime_slice_rows",
        report=report,
        extra={
            "module": "stock_selection_quality_regime_slice_service",
            "as_of_date": str(as_of_date or ""),
            "slice_row_count": int(len(slice_rows)),
            "strictness": str(strictness),
        },
        runtime_root=runtime_root,
    )
    report_issues = _list_or_empty(getattr(report, "issues", []))
    messages = [str(getattr(issue, "message", "")).strip() for issue in report_issues[:5]]
    preview = "; ".join(msg for msg in messages if msg) or "unknown validation error"
    if strictness == _PANDERA_FAIL_FAST:
        raise ValueError(
            "stock_selection_quality_regime_slice Pandera 契约校验失败并按 fail-fast 中止 "
            f"[as_of_date={as_of_date}, errors={_int_or_default(getattr(report, 'error_files', 0))}, preview={preview}, report_path={report_path or ''}]"
        )
    logger.warning(
        "stock_selection quality regime slice Pandera 契约校验发现问题，但当前保持只读告警 "
        "[as_of_date=%s, errors=%s, preview=%s, report_path=%s]",
        str(as_of_date or ""),
        _int_or_default(getattr(report, "error_files", 0)),
        preview,
        str(report_path or ""),
    )
    return str(report_path or "")


def generate_stock_selection_quality_regime_slice(
    *,
    runtime_dir: str | Path = Path("runtime_data"),
    write: bool = False,
    pandera_enabled: bool | None = None,
    pandera_strictness: str = _PANDERA_WARNING_ONLY,
) -> JsonDict:
    runtime_root = Path(runtime_dir)
    history_dir = runtime_root / "stock_selection_quality_history"
    out_last = runtime_root / "stock_selection_quality_regime_slice_last.json"
    out_hist_dir = runtime_root / "stock_selection_quality_regime_slice_history"
    pandera_mode = _normalize_pandera_strictness(pandera_strictness)
    pandera_alerts_path = str(get_pandera_readonly_alerts_path(runtime_root=runtime_root)).replace("\\", "/")

    files = sorted(history_dir.glob("*.json")) if history_dir.exists() else []
    if not files:
        missing_payload: JsonDict = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "missing_stock_selection_quality_history",
            "input_root": runtime_root.as_posix(),
            "as_of_date": "",
            "input_sources": {"stock_selection_quality_history_dir": history_dir.as_posix()},
            "slice_kind_order": list(SLICE_KIND_ORDER),
            "summary": {
                "history_file_count": 0,
                "deduped_snapshot_count": 0,
                "included_snapshot_count": 0,
                "slice_row_count": 0,
                "pandera_readonly_alerts_path": pandera_alerts_path,
                "pandera_validation_strictness": pandera_mode,
            },
            "slice_rows": [],
            "resolved_snapshots": [],
        }
        if write:
            _safe_write_json(out_last, missing_payload)
            stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            _safe_write_json(out_hist_dir / f"unknown__{stamp}.json", missing_payload)
        return missing_payload

    market_env_frame, market_env_meta = _load_market_env_frame(runtime_root)
    if market_env_frame.empty:
        missing_market_env_payload: JsonDict = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": str(market_env_meta.get("status") or "missing_market_env_daily_facts"),
            "input_root": runtime_root.as_posix(),
            "as_of_date": "",
            "input_sources": {
                "stock_selection_quality_history_dir": history_dir.as_posix(),
                "market_env_daily_facts_pointer": str(market_env_meta.get("pointer_path") or ""),
                "market_env_daily_facts_csv": str(market_env_meta.get("facts_csv_path") or ""),
            },
            "slice_kind_order": list(SLICE_KIND_ORDER),
            "summary": {
                "history_file_count": int(len(files)),
                "deduped_snapshot_count": 0,
                "included_snapshot_count": 0,
                "slice_row_count": 0,
                "pandera_readonly_alerts_path": pandera_alerts_path,
                "pandera_validation_strictness": pandera_mode,
            },
            "slice_rows": [],
            "resolved_snapshots": [],
        }
        if write:
            _safe_write_json(out_last, missing_market_env_payload)
            stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            _safe_write_json(out_hist_dir / f"unknown__{stamp}.json", missing_market_env_payload)
        return missing_market_env_payload

    snapshots, invalid_file_count = _build_deduped_snapshots(files)
    latest_as_of_date = ""
    aggregates: dict[tuple[str, str, str, str], JsonDict] = {}
    resolved_snapshots: JsonRows = []
    included_snapshot_count = 0
    unresolved_snapshot_count = 0

    env_index = market_env_frame.set_index("trade_date", drop=False).sort_index()
    env_dates = env_index.index

    for snapshot_payload in snapshots:
        anchor_date = _resolve_anchor_date(snapshot_payload)
        if anchor_date is None:
            unresolved_snapshot_count += 1
            continue
        eligible = env_dates[env_dates <= anchor_date]
        if len(eligible) <= 0:
            unresolved_snapshot_count += 1
            continue
        resolved_trade_date = pd.Timestamp(eligible[-1]).normalize()
        env_row = env_index.loc[resolved_trade_date]
        if isinstance(env_row, pd.DataFrame):
            env_row = env_row.iloc[-1]
        slice_values = _slice_values_from_env_row(env_row)
        latest_as_of_date = max(latest_as_of_date, str(snapshot_payload.get("as_of_date") or ""))
        included_snapshot_count += 1
        resolved_snapshots.append(
            {
                "quality_run_id": str(snapshot_payload.get("quality_run_id") or ""),
                "source": str(snapshot_payload.get("source") or ""),
                "execution_mode": str(snapshot_payload.get("execution_mode") or ""),
                "as_of_date": str(snapshot_payload.get("as_of_date") or ""),
                "window_end": str(snapshot_payload.get("window_end") or ""),
                "resolved_trade_date": resolved_trade_date.date().isoformat(),
                **slice_values,
            }
        )
        by_trader = _dict_or_empty(snapshot_payload.get("by_trader"))
        for trader_type, trader_payload in by_trader.items():
            if not isinstance(trader_payload, dict):
                continue
            rank_map = _dict_or_empty(trader_payload.get("rank_ic_by_horizon"))
            decile_map = _dict_or_empty(trader_payload.get("decile_spread_by_horizon"))
            topk_map = _dict_or_empty(trader_payload.get("topk_quality_by_horizon"))
            for horizon_key, rank_payload in rank_map.items():
                if not isinstance(rank_payload, dict):
                    continue
                decile_payload = _dict_or_empty(decile_map.get(horizon_key))
                topk_payload = _dict_or_empty(topk_map.get(horizon_key))
                for slice_kind, slice_value in slice_values.items():
                    group_key = (str(slice_kind), str(slice_value), str(trader_type), str(horizon_key))
                    current = aggregates.setdefault(
                        group_key,
                        {
                            "slice_kind": str(slice_kind),
                            "slice_kind_label": str(SLICE_KIND_LABELS.get(slice_kind) or slice_kind),
                            "slice_value": str(slice_value),
                            "trader_type": str(trader_type),
                            "horizon": str(horizon_key),
                            "snapshot_count": 0,
                            "sample_days_total": 0,
                            "rank_ic_values": [],
                            "ic_ir_values": [],
                            "positive_rate_values": [],
                            "coverage_values": [],
                            "decile_spread_values": [],
                            "topk_avg_return_values": [],
                            "topk_q10_return_values": [],
                            "topk_max_loss_values": [],
                            "resolved_trade_dates": set(),
                            "latest_as_of_date": "",
                        },
                    )
                    current["snapshot_count"] = _int_or_default(current.get("snapshot_count"), 0) + 1
                    current["sample_days_total"] = _int_or_default(current.get("sample_days_total"), 0) + _int_or_default(rank_payload.get("sample_days"), 0)
                    _append_float_metric(current, "rank_ic_values", rank_payload.get("rank_ic_mean"))
                    _append_float_metric(current, "ic_ir_values", rank_payload.get("ic_ir"))
                    _append_float_metric(current, "positive_rate_values", rank_payload.get("positive_rate"))
                    _append_float_metric(current, "coverage_values", rank_payload.get("coverage"))
                    _append_float_metric(current, "decile_spread_values", decile_payload.get("spread"))
                    _append_float_metric(current, "topk_avg_return_values", topk_payload.get("avg_return"))
                    _append_float_metric(current, "topk_q10_return_values", topk_payload.get("q10_return"))
                    _append_float_metric(current, "topk_max_loss_values", topk_payload.get("max_loss"))
                    _add_resolved_trade_date(current, resolved_trade_date.date().isoformat())
                    current["latest_as_of_date"] = max(
                        str(current["latest_as_of_date"] or ""),
                        str(snapshot_payload.get("as_of_date") or ""),
                    )

    slice_rows: JsonRows = []
    for current in aggregates.values():
        slice_rows.append(
            {
                "slice_kind": str(current["slice_kind"]),
                "slice_kind_label": str(current["slice_kind_label"]),
                "slice_value": str(current["slice_value"]),
                "trader_type": str(current["trader_type"]),
                "horizon": str(current["horizon"]),
                "snapshot_count": _int_or_default(current.get("snapshot_count"), 0),
                "sample_days_total": _int_or_default(current.get("sample_days_total"), 0),
                "resolved_trade_day_count": int(len(_set_or_empty(current.get("resolved_trade_dates")))),
                "rank_ic_mean": _mean_float_list(current.get("rank_ic_values")),
                "ic_ir": _mean_float_list(current.get("ic_ir_values")),
                "positive_rate": _mean_float_list(current.get("positive_rate_values")),
                "coverage": _mean_float_list(current.get("coverage_values")),
                "decile_spread": _mean_float_list(current.get("decile_spread_values")),
                "topk_avg_return": _mean_float_list(current.get("topk_avg_return_values")),
                "topk_q10_return": _mean_float_list(current.get("topk_q10_return_values")),
                "worst_topk_max_loss": float(min(_float_list(current.get("topk_max_loss_values")), default=0.0)),
                "latest_as_of_date": str(current["latest_as_of_date"]),
            }
        )
    slice_rows.sort(
        key=lambda item: (
            SLICE_KIND_ORDER.index(str(item.get("slice_kind") or "")) if str(item.get("slice_kind") or "") in SLICE_KIND_ORDER else 99,
            str(item.get("slice_value") or ""),
            str(item.get("trader_type") or ""),
            str(item.get("horizon") or ""),
        )
    )

    kind_summaries: JsonRows = []
    grouped_kind_rows: dict[str, JsonRows] = defaultdict(list)
    for row in slice_rows:
        grouped_kind_rows[str(row.get("slice_kind") or "")].append(row)
    for slice_kind, rows in grouped_kind_rows.items():
        value_names = sorted({str(item.get("slice_value") or "") for item in rows})
        kind_summaries.append(
            {
                "slice_kind": str(slice_kind),
                "slice_kind_label": str(SLICE_KIND_LABELS.get(slice_kind) or slice_kind),
                "slice_value_count": int(len(value_names)),
                "slice_values": value_names,
                "row_count": int(len(rows)),
                "avg_rank_ic_mean": _weighted_mean(rows, "rank_ic_mean"),
                "avg_ic_ir": _weighted_mean(rows, "ic_ir"),
            }
        )
    kind_summaries.sort(
        key=lambda item: SLICE_KIND_ORDER.index(str(item.get("slice_kind") or "")) if str(item.get("slice_kind") or "") in SLICE_KIND_ORDER else 99
    )
    _emit_regime_slice_pandera_alert(
        runtime_root=runtime_root,
        as_of_date=str(latest_as_of_date or ""),
        slice_rows=slice_rows,
        enabled=pandera_enabled,
        strictness=pandera_mode,
    )

    payload: JsonDict = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "input_root": runtime_root.as_posix(),
        "as_of_date": str(latest_as_of_date or ""),
        "input_sources": {
            "stock_selection_quality_history_dir": history_dir.as_posix(),
            "market_env_daily_facts_pointer": str(market_env_meta.get("pointer_path") or ""),
            "market_env_daily_facts_csv": str(market_env_meta.get("facts_csv_path") or ""),
            "market_env_index_symbol": str(market_env_meta.get("index_symbol") or ""),
        },
        "slice_kind_order": list(SLICE_KIND_ORDER),
        "summary": {
            "history_file_count": int(len(files)),
            "invalid_file_count": int(invalid_file_count),
            "deduped_snapshot_count": int(len(snapshots)),
            "included_snapshot_count": int(included_snapshot_count),
            "unresolved_snapshot_count": int(unresolved_snapshot_count),
            "slice_row_count": int(len(slice_rows)),
            "kind_summary_count": int(len(kind_summaries)),
            "dedupe_rule": "source+execution_mode+as_of_date+window_start+window_end+feature_set_version+label_family_version+training_profile_id -> keep latest generated_at",
            "pandera_readonly_alerts_path": pandera_alerts_path,
            "pandera_validation_strictness": pandera_mode,
        },
        "kind_summaries": kind_summaries,
        "slice_rows": slice_rows,
        "resolved_snapshots": resolved_snapshots,
    }
    if write:
        _safe_write_json(out_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{latest_as_of_date or 'unknown'}__{stamp}.json", payload)
    return payload


__all__ = ["generate_stock_selection_quality_regime_slice", "SCHEMA_VERSION", "SLICE_KIND_ORDER"]
