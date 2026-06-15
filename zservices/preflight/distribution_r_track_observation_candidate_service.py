"""
文件路径：zservices/preflight/distribution_r_track_observation_candidate_service.py
文件名：distribution_r_track_observation_candidate_service.py
文件职责：
- 为 `fix-yj-1 -> P2-R1` 生成 research-only 的 RL observation 候选特征导出；
- 读取 `distribution_risk_fact + stock_selection_history`，整理低维事实特征与最小滚动聚合；
- 只写 `runtime_data/research/distribution_r_track/` latest + history，不接正式 RL observation/reward/action/label/serving。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_r_track_observation_candidate_v1"
PRODUCER_VERSION = "distribution_r_track_observation_candidate_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_r_track"
DEFAULT_HISTORY_KEEP = 30
DEFAULT_ROLLING_DAYS = 3


def _coerce_float(value: object) -> float | None:
    try:
        if value is None or value == "":
            return None
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed != parsed:
        return None
    return float(parsed)


def _mean_or_none(values: list[float | None]) -> float | None:
    valid = [float(item) for item in values if item is not None]
    if not valid:
        return None
    return float(sum(valid) / len(valid))


def _max_or_none(values: list[float | None]) -> float | None:
    valid = [float(item) for item in values if item is not None]
    if not valid:
        return None
    return float(max(valid))


def _dedup_keep_order(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = str(raw or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _resolve_selection_snapshot(
    *,
    runtime_root: Path,
    as_of_date: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    hist_dir = runtime_root / "stock_selection_history"
    target_date = normalize_iso_date(as_of_date)
    if target_date:
        exact = hist_dir / f"{target_date}_stock_selection_by_trader.json"
        payload = try_read_json(exact)
        if isinstance(payload, dict):
            return payload, exact.as_posix()
    latest = try_read_json(runtime_root / "stock_selection_by_trader.json")
    if isinstance(latest, dict):
        return latest, (runtime_root / "stock_selection_by_trader.json").as_posix()
    if hist_dir.exists():
        candidates = sorted(hist_dir.glob("*_stock_selection_by_trader.json"))
        if candidates:
            payload = try_read_json(candidates[-1])
            if isinstance(payload, dict):
                return payload, candidates[-1].as_posix()
    return None, None


def _collect_selected_symbols_by_trader(selection_snapshot: dict[str, Any] | None) -> dict[str, list[str]]:
    root = (
        selection_snapshot.get("stock_selection_by_trader")
        if isinstance(selection_snapshot, dict) and isinstance(selection_snapshot.get("stock_selection_by_trader"), dict)
        else {}
    )
    out: dict[str, list[str]] = {}
    for trader, payload in root.items():
        if not isinstance(payload, dict):
            continue
        selected = payload.get("selected_symbols") if isinstance(payload.get("selected_symbols"), list) else []
        out[str(trader)] = _dedup_keep_order([str(item) for item in selected if str(item or "").strip()])
    return out


def _load_fact_payloads_for_window(
    *,
    runtime_root: Path,
    as_of_date: str | None,
    rolling_days: int,
) -> tuple[list[tuple[str, dict[str, Any]]], list[str]]:
    target_date = normalize_iso_date(as_of_date)
    hist_dir = runtime_root / "distribution_risk_fact_history"
    rows: list[tuple[str, dict[str, Any]]] = []
    paths: list[str] = []
    if hist_dir.exists():
        for path in sorted(hist_dir.glob("*.json")):
            prefix = normalize_iso_date(path.name.split("__", 1)[0])
            if target_date and prefix and prefix > target_date:
                continue
            payload = try_read_json(path)
            if not isinstance(payload, dict):
                continue
            payload_date = normalize_iso_date(payload.get("as_of_date") or prefix)
            rows.append((payload_date, payload))
            paths.append(path.as_posix())
    if not rows:
        latest_payload, latest_path = resolve_runtime_latest_or_history_payload(
            input_root=runtime_root,
            stem="distribution_risk_fact",
            as_of_date=target_date,
        )
        if isinstance(latest_payload, dict):
            rows.append((normalize_iso_date(latest_payload.get("as_of_date") or target_date), latest_payload))
            if latest_path:
                paths.append(str(latest_path))
    rows = sorted(rows, key=lambda item: item[0] or "")
    if int(rolling_days) > 0:
        rows = rows[-int(rolling_days) :]
        if paths:
            paths = paths[-int(rolling_days) :]
    return rows, paths


def _fact_row_by_symbol(payload: dict[str, Any], symbol: str) -> dict[str, Any]:
    fact_map = payload.get("fact_map") if isinstance(payload.get("fact_map"), dict) else {}
    fact = fact_map.get(symbol)
    return dict(fact) if isinstance(fact, dict) else {}


def _build_feature_row(
    *,
    trader: str,
    symbol: str,
    current_fact: dict[str, Any],
    rolling_fact_rows: list[dict[str, Any]],
    rolling_dates: list[str],
) -> dict[str, Any]:
    risk_values = [_coerce_float(row.get("risk_score")) for row in rolling_fact_rows]
    confidence_values = [_coerce_float(row.get("confidence_score")) for row in rolling_fact_rows]
    feature_payload = {
        "distribution_risk_score": _coerce_float(current_fact.get("risk_score")),
        "confidence_score": _coerce_float(current_fact.get("confidence_score")),
        "dragon_tiger_sell_pressure_score": _coerce_float(current_fact.get("dragon_tiger_sell_pressure_score")),
        "market_confirmation_score": _coerce_float(current_fact.get("market_confirmation_score")),
        "rolling_3d_distribution_risk_score_mean": _mean_or_none(risk_values),
        "rolling_3d_distribution_risk_score_max": _max_or_none(risk_values),
        "rolling_3d_confidence_score_mean": _mean_or_none(confidence_values),
        "rolling_3d_high_or_critical_days": int(
            sum(1 for row in rolling_fact_rows if str(row.get("risk_level") or "") in {"high", "critical"})
        ),
    }
    return {
        "trader": trader,
        "symbol": symbol,
        "risk_level": str(current_fact.get("risk_level") or "low"),
        "risk_score": _coerce_float(current_fact.get("risk_score")),
        "confidence_level": str(current_fact.get("confidence_level") or "low"),
        "confidence_score": _coerce_float(current_fact.get("confidence_score")),
        "structure_distribution_risk_score": _coerce_float(current_fact.get("structure_distribution_risk_score")),
        "dragon_tiger_sell_pressure_score": _coerce_float(current_fact.get("dragon_tiger_sell_pressure_score")),
        "market_confirmation_score": _coerce_float(current_fact.get("market_confirmation_score")),
        "rolling_window_trade_dates": list(rolling_dates),
        "rolling_window_sample_count": int(len(rolling_fact_rows)),
        "hit_reasons": [str(item) for item in list(current_fact.get("hit_reasons") or []) if str(item or "").strip()],
        "source_dates": dict(current_fact.get("source_dates") or {}) if isinstance(current_fact.get("source_dates"), dict) else {},
        "observation_candidate_features": feature_payload,
    }


def generate_distribution_r_track_observation_candidate(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    watch_list_symbols: list[str] | None = None,
    rolling_days: int = DEFAULT_ROLLING_DAYS,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_r_track_observation_candidate_last.json"
    out_hist_dir = output_root_path / "distribution_r_track_observation_candidate_history"
    target_date = normalize_iso_date(as_of_date)

    selection_snapshot, selection_path = _resolve_selection_snapshot(
        runtime_root=runtime_root_path,
        as_of_date=target_date,
    )
    selected_by_trader = _collect_selected_symbols_by_trader(selection_snapshot)
    snapshot_date = normalize_iso_date(
        (selection_snapshot or {}).get("as_of_date")
        or (selection_snapshot or {}).get("trade_date")
        or target_date
    )
    effective_date = target_date or snapshot_date
    fact_rows, fact_paths = _load_fact_payloads_for_window(
        runtime_root=runtime_root_path,
        as_of_date=effective_date,
        rolling_days=int(rolling_days),
    )

    if not effective_date or not selected_by_trader:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "producer_version": PRODUCER_VERSION,
            "generated_at": utc_now_iso(),
            "status": "missing_selection_snapshot",
            "track_id": "r_track",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only",
            "as_of_date": effective_date,
            "input_sources": {
                "stock_selection_snapshot": selection_path,
                "distribution_risk_fact_window": fact_paths,
            },
            "summary": {
                "trader_count": 0,
                "row_count_total": 0,
                "high_or_critical_row_count": 0,
            },
            "by_trader": {},
            "formal_consumers": [],
            "ready_for_runtime_profile": False,
            "ready_for_training_run": False,
            "ready_for_formal_promotion": False,
            "artifacts": {},
        }
        if write:
            payload["artifacts"] = {
                "last_path": out_last.as_posix(),
                "history_dir": out_hist_dir.as_posix(),
            }
            safe_write_json(out_last, payload)
            safe_write_json(out_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", payload)
            prune_history(out_hist_dir, int(history_keep))
        return payload

    current_payload = fact_rows[-1][1] if fact_rows else {}
    explicit_watch = _dedup_keep_order([str(item) for item in (watch_list_symbols or []) if str(item or "").strip()])
    watch_set = set(explicit_watch)
    trader_rows: dict[str, Any] = {}
    all_rows: list[dict[str, Any]] = []
    feature_non_null_count = {
        "distribution_risk_score": 0,
        "confidence_score": 0,
        "dragon_tiger_sell_pressure_score": 0,
        "market_confirmation_score": 0,
        "rolling_3d_distribution_risk_score_mean": 0,
        "rolling_3d_distribution_risk_score_max": 0,
        "rolling_3d_confidence_score_mean": 0,
    }

    for trader, symbols_raw in selected_by_trader.items():
        symbols = [item for item in symbols_raw if not explicit_watch or item in watch_set]
        if not symbols:
            continue
        feature_rows: list[dict[str, Any]] = []
        for symbol in symbols:
            current_fact = _fact_row_by_symbol(current_payload, symbol)
            if not current_fact:
                continue
            rolling_fact_rows = [_fact_row_by_symbol(payload, symbol) for _, payload in fact_rows]
            rolling_fact_rows = [row for row in rolling_fact_rows if row]
            rolling_dates = [trade_date for trade_date, payload in fact_rows if _fact_row_by_symbol(payload, symbol)]
            row = _build_feature_row(
                trader=str(trader),
                symbol=str(symbol),
                current_fact=current_fact,
                rolling_fact_rows=rolling_fact_rows,
                rolling_dates=rolling_dates,
            )
            feature_payload = (
                row.get("observation_candidate_features")
                if isinstance(row.get("observation_candidate_features"), dict)
                else {}
            )
            for key in feature_non_null_count:
                if feature_payload.get(key) is not None:
                    feature_non_null_count[key] += 1
            feature_rows.append(row)
            all_rows.append(row)
        trader_rows[str(trader)] = {
            "selected_symbols": list(symbols),
            "row_count": int(len(feature_rows)),
            "feature_rows": feature_rows,
        }

    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": "ready" if all_rows else "empty_feature_rows",
        "track_id": "r_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "as_of_date": effective_date,
        "selection_scope": {
            "watch_list_mode": "explicit_watch_list" if explicit_watch else "selection_snapshot_only",
            "watch_list_symbols": explicit_watch,
            "rolling_days": int(rolling_days),
        },
        "feature_contract": {
        "feature_names": [
                "distribution_risk_score",
                "confidence_score",
                "dragon_tiger_sell_pressure_score",
                "market_confirmation_score",
                "rolling_3d_distribution_risk_score_mean",
                "rolling_3d_distribution_risk_score_max",
                "rolling_3d_confidence_score_mean",
                "rolling_3d_high_or_critical_days",
            ],
            "source_fact_version": str(current_payload.get("schema_version") or ""),
            "claim_boundary": "research_only_observation_candidate",
        },
        "input_sources": {
            "stock_selection_snapshot": selection_path,
            "distribution_risk_fact_window": fact_paths,
        },
        "summary": {
            "trader_count": int(len(trader_rows)),
            "row_count_total": int(len(all_rows)),
            "high_or_critical_row_count": int(
                sum(1 for row in all_rows if str(row.get("risk_level") or "") in {"high", "critical"})
            ),
            "feature_non_null_count": {
                **feature_non_null_count,
                "rolling_3d_high_or_critical_days": int(len(all_rows)),
            },
        },
        "by_trader": trader_rows,
        "write_policy": {
            "default_write_allowed": False,
            "explicit_research_write_only": True,
            "formal_latest_written": False,
            "formal_history_written": False,
            "runtime_profile_registered": False,
            "training_started": False,
        },
        "formal_consumers": [],
        "ready_for_runtime_profile": False,
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_rl_observation_space",
            "formal_rl_training_dataset",
            "formal_rl_reward_change",
            "formal_rl_action_change",
            "formal_rl_label_change",
            "trading_plan_or_order_gate",
        ],
        "artifacts": {},
    }
    if write:
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        safe_write_json(out_last, payload)
        safe_write_json(out_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", payload)
        prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_ROLLING_DAYS",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_r_track_observation_candidate",
]
