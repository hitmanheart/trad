"""
文件路径：zservices/training/stock_selection_quality_weekly_rollup_service.py
文件名：stock_selection_quality_weekly_rollup_service.py
文件职责：
- 只读聚合 `runtime_data/stock_selection_quality_history/*.json`；
- 生成 ICIR 周度汇总 SSOT，区分 `real_weekly` 与 `replay_weekly`；
- 输出 `runtime_data/stock_selection_quality_weekly_rollup_last.json`（+ history）。
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

import pandas as pd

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

SCHEMA_VERSION = "stock_selection_quality_weekly_rollup_v1"
WINDOW_WEEKS = (4, 12, 24)
LANE_ORDER = ("real_weekly", "replay_weekly")
LANE_LABELS = {
    "real_weekly": "真实周度",
    "replay_weekly": "回放/训练周度",
}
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
    values = _float_list(value)
    return float(sum(values) / len(values)) if values else 0.0


def _append_float_metric(payload: JsonDict, key: str, value: object) -> None:
    values = payload.get(key)
    if not isinstance(values, list):
        values = []
        payload[key] = values
    values.append(_float_or_default(value, 0.0))


def _add_source(payload: JsonDict, source: object) -> None:
    values = payload.get("sources")
    if not isinstance(values, set):
        values = set()
        payload["sources"] = values
    values.add(str(source or ""))


def _parse_iso_date(text: str) -> date | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except (TypeError, ValueError):
        return None


def _resolve_lane(payload: JsonDict) -> str:
    source = str(payload.get("source") or "").strip()
    execution_mode = str(payload.get("execution_mode") or "").strip()
    if source == "stock_selection_history_live_scores":
        return "real_weekly"
    if source in {"training_manifest_full_features", "ssot_cross_section_ranker_groups"}:
        return "replay_weekly"
    if execution_mode in {"training_manifest_replay", "training_runtime"}:
        return "replay_weekly"
    return ""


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


def _week_meta(as_of_date: str) -> JsonDict | None:
    parsed = _parse_iso_date(as_of_date)
    if parsed is None:
        return None
    iso = parsed.isocalendar()
    week_start = parsed - timedelta(days=parsed.weekday())
    week_end = week_start + timedelta(days=6)
    return {
        "iso_year": int(iso.year),
        "iso_week": int(iso.week),
        "week_key": f"{int(iso.year)}-W{int(iso.week):02d}",
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
    }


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


def _build_window_summaries(weekly_rows: JsonRows) -> JsonRows:
    grouped: dict[tuple[str, str, str], JsonRows] = defaultdict(list)
    for row in weekly_rows:
        grouped[(str(row.get("lane") or ""), str(row.get("trader_type") or ""), str(row.get("horizon") or ""))].append(row)

    out: JsonRows = []
    for (lane, trader_type, horizon), rows in grouped.items():
        ordered = sorted(rows, key=lambda item: (str(item.get("week_end") or ""), str(item.get("latest_as_of_date") or "")))
        for weeks_requested in WINDOW_WEEKS:
            chosen = ordered[-int(weeks_requested) :]
            if not chosen:
                continue
            out.append(
                {
                    "lane": lane,
                    "lane_label": str(LANE_LABELS.get(lane) or lane),
                    "trader_type": trader_type,
                    "horizon": horizon,
                    "weeks_requested": int(weeks_requested),
                    "weeks_used": int(len(chosen)),
                    "latest_week_end": str(chosen[-1].get("week_end") or ""),
                    "latest_as_of_date": str(chosen[-1].get("latest_as_of_date") or ""),
                    "avg_rank_ic_mean": _weighted_mean(chosen, "rank_ic_mean"),
                    "avg_ic_ir": _weighted_mean(chosen, "ic_ir"),
                    "avg_positive_rate": _weighted_mean(chosen, "positive_rate"),
                    "avg_coverage": _weighted_mean(chosen, "coverage"),
                    "avg_decile_spread": _weighted_mean(chosen, "decile_spread"),
                    "avg_topk_avg_return": _weighted_mean(chosen, "topk_avg_return"),
                    "avg_topk_q10_return": _weighted_mean(chosen, "topk_q10_return"),
                    "worst_topk_max_loss": float(min(_float_or_default(item.get("worst_topk_max_loss"), 0.0) for item in chosen)),
                    "total_sample_days": int(sum(_int_or_default(item.get("sample_days_total"), 0) for item in chosen)),
                }
            )
    return sorted(
        out,
        key=lambda item: (
            LANE_ORDER.index(str(item.get("lane") or "")) if str(item.get("lane") or "") in LANE_ORDER else 99,
            str(item.get("trader_type") or ""),
            str(item.get("horizon") or ""),
            _int_or_default(item.get("weeks_requested"), 0),
        ),
    )


def _normalize_pandera_strictness(strictness: str | None) -> str:
    raw = str(strictness or _PANDERA_WARNING_ONLY).strip().lower()
    if raw in {"fail-fast", "fail_fast", "error", "raise"}:
        return _PANDERA_FAIL_FAST
    return _PANDERA_WARNING_ONLY


def _emit_weekly_rollup_pandera_alert(
    *,
    runtime_root: Path,
    as_of_date: str,
    weekly_rows: JsonRows,
    window_summaries: JsonRows,
    enabled: bool | None = None,
    strictness: str = _PANDERA_WARNING_ONLY,
) -> str | None:
    contracts = [
        ("stock_selection_quality_weekly_rollup_rows", weekly_rows),
        ("stock_selection_quality_weekly_rollup_window_summaries", window_summaries),
    ]
    report_paths: list[str] = []
    failures: list[tuple[str, object]] = []
    for contract_name, rows in contracts:
        if not rows:
            continue
        report = validate_dataframe_contract(
            pd.DataFrame(rows),
            contract_name,
            enabled=enabled,
        )
        if report is None or report.is_valid:
            continue
        failures.append((contract_name, report))
        report_path = append_pandera_readonly_alert(
            source="zservices.training.stock_selection_quality_weekly_rollup_service",
            data_type=contract_name,
            contract_name=contract_name,
            report=report,
            extra={
                "module": "stock_selection_quality_weekly_rollup_service",
                "as_of_date": str(as_of_date or ""),
                "row_count": int(len(rows)),
                "strictness": str(strictness),
            },
            runtime_root=runtime_root,
        )
        if report_path:
            report_paths.append(str(report_path))
    if not failures:
        return None
    first_contract, first_report = failures[0]
    report_issues = _list_or_empty(getattr(first_report, "issues", []))
    messages = [str(getattr(issue, "message", "")).strip() for issue in report_issues[:5]]
    preview = "; ".join(msg for msg in messages if msg) or "unknown validation error"
    resolved_report_path = report_paths[0] if report_paths else ""
    if strictness == _PANDERA_FAIL_FAST:
        raise ValueError(
            "stock_selection_quality_weekly_rollup Pandera 契约校验失败并按 fail-fast 中止 "
            f"[as_of_date={as_of_date}, contract={first_contract}, errors={_int_or_default(getattr(first_report, 'error_files', 0))}, preview={preview}, report_path={resolved_report_path}]"
        )
    logger.warning(
        "stock_selection quality weekly rollup Pandera 契约校验发现问题，但当前保持只读告警 "
        "[as_of_date=%s, contracts=%s, preview=%s, report_path=%s]",
        str(as_of_date or ""),
        ",".join(contract_name for contract_name, _report in failures),
        preview,
        resolved_report_path,
    )
    return resolved_report_path or None


def generate_stock_selection_quality_weekly_rollup(
    *,
    runtime_dir: str | Path = Path("runtime_data"),
    write: bool = False,
    pandera_enabled: bool | None = None,
    pandera_strictness: str = _PANDERA_WARNING_ONLY,
) -> JsonDict:
    runtime_root = Path(runtime_dir)
    history_dir = runtime_root / "stock_selection_quality_history"
    out_last = runtime_root / "stock_selection_quality_weekly_rollup_last.json"
    out_hist_dir = runtime_root / "stock_selection_quality_weekly_rollup_history"
    pandera_mode = _normalize_pandera_strictness(pandera_strictness)
    pandera_alerts_path = str(get_pandera_readonly_alerts_path(runtime_root=runtime_root)).replace("\\", "/")

    files = sorted(history_dir.glob("*.json")) if history_dir.exists() else []
    if not files:
        payload: JsonDict = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "missing_stock_selection_quality_history",
            "input_root": runtime_root.as_posix(),
            "as_of_date": "",
            "input_sources": {"stock_selection_quality_history_dir": history_dir.as_posix()},
            "weekly_windows": [int(x) for x in WINDOW_WEEKS],
            "lane_order": list(LANE_ORDER),
            "summary": {
                "history_file_count": 0,
                "included_snapshot_count": 0,
                "lane_snapshot_counts": {},
                "pandera_readonly_alerts_path": pandera_alerts_path,
                "pandera_validation_strictness": pandera_mode,
            },
            "weekly_rows": [],
            "window_summaries": [],
        }
        if write:
            _safe_write_json(out_last, payload)
            stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            _safe_write_json(out_hist_dir / f"unknown__{stamp}.json", payload)
        return payload

    aggregates: dict[tuple[str, int, int, str, str], JsonDict] = {}
    latest_as_of_date = ""
    lane_snapshot_counts: dict[str, int] = defaultdict(int)
    included_snapshot_count = 0
    skipped_files = 0

    for path in files:
        snapshot_payload = _try_read_json(path)
        if not isinstance(snapshot_payload, dict):
            skipped_files += 1
            continue
        if not _is_derived_readout_eligible(snapshot_payload):
            skipped_files += 1
            continue
        lane = _resolve_lane(snapshot_payload)
        week_info = _week_meta(str(snapshot_payload.get("as_of_date") or ""))
        if not lane or week_info is None:
            skipped_files += 1
            continue
        latest_as_of_date = max(latest_as_of_date, str(snapshot_payload.get("as_of_date") or ""))
        lane_snapshot_counts[lane] += 1
        included_snapshot_count += 1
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
                iso_year = _int_or_default(week_info.get("iso_year"), 0)
                iso_week = _int_or_default(week_info.get("iso_week"), 0)
                group_key = (lane, iso_year, iso_week, str(trader_type), str(horizon_key))
                current = aggregates.setdefault(
                    group_key,
                    {
                        "lane": lane,
                        "lane_label": str(LANE_LABELS.get(lane) or lane),
                        "iso_year": int(iso_year),
                        "iso_week": int(iso_week),
                        "week_key": str(week_info["week_key"]),
                        "week_start": str(week_info["week_start"]),
                        "week_end": str(week_info["week_end"]),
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
                        "latest_as_of_date": "",
                        "sources": set(),
                    },
                )
                current["snapshot_count"] = _int_or_default(current.get("snapshot_count"), 0) + 1
                current["sample_days_total"] = _int_or_default(current.get("sample_days_total"), 0) + _int_or_default(rank_payload.get("sample_days"), 0)
                _append_float_metric(current, "rank_ic_values", rank_payload.get("rank_ic_mean"))
                _append_float_metric(current, "ic_ir_values", rank_payload.get("ic_ir"))
                _append_float_metric(current, "positive_rate_values", rank_payload.get("positive_rate"))
                _append_float_metric(current, "coverage_values", rank_payload.get("coverage"))
                decile_payload = _dict_or_empty(decile_map.get(horizon_key))
                topk_payload = _dict_or_empty(topk_map.get(horizon_key))
                _append_float_metric(current, "decile_spread_values", decile_payload.get("spread"))
                _append_float_metric(current, "topk_avg_return_values", topk_payload.get("avg_return"))
                _append_float_metric(current, "topk_q10_return_values", topk_payload.get("q10_return"))
                _append_float_metric(current, "topk_max_loss_values", topk_payload.get("max_loss"))
                current["latest_as_of_date"] = max(str(current["latest_as_of_date"] or ""), str(snapshot_payload.get("as_of_date") or ""))
                _add_source(current, snapshot_payload.get("source"))

    weekly_rows: JsonRows = []
    for current in aggregates.values():
        weekly_rows.append(
            {
                "lane": str(current["lane"]),
                "lane_label": str(current["lane_label"]),
                "iso_year": _int_or_default(current.get("iso_year"), 0),
                "iso_week": _int_or_default(current.get("iso_week"), 0),
                "week_key": str(current["week_key"]),
                "week_start": str(current["week_start"]),
                "week_end": str(current["week_end"]),
                "trader_type": str(current["trader_type"]),
                "horizon": str(current["horizon"]),
                "snapshot_count": _int_or_default(current.get("snapshot_count"), 0),
                "sample_days_total": _int_or_default(current.get("sample_days_total"), 0),
                "rank_ic_mean": _mean_float_list(current.get("rank_ic_values")),
                "ic_ir": _mean_float_list(current.get("ic_ir_values")),
                "positive_rate": _mean_float_list(current.get("positive_rate_values")),
                "coverage": _mean_float_list(current.get("coverage_values")),
                "decile_spread": _mean_float_list(current.get("decile_spread_values")),
                "topk_avg_return": _mean_float_list(current.get("topk_avg_return_values")),
                "topk_q10_return": _mean_float_list(current.get("topk_q10_return_values")),
                "worst_topk_max_loss": float(min(_float_list(current.get("topk_max_loss_values")), default=0.0)),
                "latest_as_of_date": str(current["latest_as_of_date"]),
                "sources": sorted(str(x) for x in _set_or_empty(current.get("sources")) if str(x)),
            }
        )
    weekly_rows.sort(
        key=lambda item: (
            LANE_ORDER.index(str(item.get("lane") or "")) if str(item.get("lane") or "") in LANE_ORDER else 99,
            str(item.get("week_end") or ""),
            str(item.get("trader_type") or ""),
            str(item.get("horizon") or ""),
        )
    )
    window_summaries = _build_window_summaries(weekly_rows)
    _emit_weekly_rollup_pandera_alert(
        runtime_root=runtime_root,
        as_of_date=str(latest_as_of_date or ""),
        weekly_rows=weekly_rows,
        window_summaries=window_summaries,
        enabled=pandera_enabled,
        strictness=pandera_mode,
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "input_root": runtime_root.as_posix(),
        "as_of_date": str(latest_as_of_date or ""),
        "input_sources": {"stock_selection_quality_history_dir": history_dir.as_posix()},
        "weekly_windows": [int(x) for x in WINDOW_WEEKS],
        "lane_order": list(LANE_ORDER),
        "summary": {
            "history_file_count": int(len(files)),
            "included_snapshot_count": int(included_snapshot_count),
            "skipped_file_count": int(skipped_files),
            "lane_snapshot_counts": {str(k): int(v) for k, v in lane_snapshot_counts.items()},
            "lane_week_counts": {
                lane: int(len({(_int_or_default(row.get("iso_year"), 0), _int_or_default(row.get("iso_week"), 0)) for row in weekly_rows if str(row.get("lane") or "") == lane}))
                for lane in LANE_ORDER
            },
            "pandera_readonly_alerts_path": pandera_alerts_path,
            "pandera_validation_strictness": pandera_mode,
        },
        "weekly_rows": weekly_rows,
        "window_summaries": window_summaries,
    }
    if write:
        _safe_write_json(out_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{latest_as_of_date or 'unknown'}__{stamp}.json", payload)
    return payload


__all__ = ["generate_stock_selection_quality_weekly_rollup", "LANE_ORDER", "WINDOW_WEEKS", "SCHEMA_VERSION"]
