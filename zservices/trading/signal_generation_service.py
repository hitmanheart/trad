"""
文件路径：zservices/trading/signal_generation_service.py
文件名：signal_generation_service.py
主要功能/职责：将 canonical TradingPlan 导出为信号 CSV 数据框，供每日工作流、审计与回放使用。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING

from share.utils.json_mapping import as_json_dict as _json_dict

if TYPE_CHECKING:
    from pandas import DataFrame

JsonDict = dict[str, object]

RECOVERABLE_SIGNAL_GENERATION_EXCEPTIONS = (
    ImportError,
    ModuleNotFoundError,
    OSError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
)


def _float_value(raw: object, default: float = 0.0) -> float:
    if isinstance(raw, bool):
        return float(raw)
    if isinstance(raw, int | float):
        return float(raw)
    if isinstance(raw, str):
        try:
            return float(raw)
        except ValueError:
            return default
    return default


def export_signals_dataframe_from_trading_plan(
    *,
    full_plan: Mapping[str, object],
    analysis_date: str,
) -> DataFrame:
    """从已落盘 TradingPlan（plan JSON）导出 signals DataFrame。"""
    if not analysis_date:
        raise ValueError("analysis_date is required")
    if not isinstance(full_plan, dict):
        raise ValueError("full_plan must be a dict")

    try:
        import pandas as pd
    except (ImportError, ModuleNotFoundError) as exc:  # pragma: no cover
        raise RuntimeError("pandas is required for signal export") from exc

    rows: list[JsonDict] = []
    raw = full_plan.get("signals") or []
    if isinstance(raw, list):
        for item in raw:
            row = _json_dict(item)
            if not row:
                continue
            sym = str(row.get("symbol") or "")
            if not sym:
                continue
            pos = _float_value(row.get("target_position"))
            strength = _float_value(row.get("signal_strength"))
            conf = _float_value(row.get("confidence"))

            rows.append(
                {
                    "symbol": sym,
                    "position_size": float(max(0.0, pos)),
                    "signal_strength": float(max(0.0, strength)),
                    "confidence": float(min(1.0, max(0.0, conf))),
                    "strength_explanation_owner": row.get("strength_explanation_owner"),
                    "strength_explanation_owner_status": row.get("strength_explanation_owner_status"),
                    "strength_explanation_source": row.get("strength_explanation_source"),
                    "effective_scores_strength_consumer_source": row.get(
                        "effective_scores_strength_consumer_source"
                    ),
                    "effective_scores_strength_consumer_status": row.get(
                        "effective_scores_strength_consumer_status"
                    ),
                    "analysis_date": str(analysis_date),
                    "source_traders": row.get("source_traders"),
                    "owner_trader": row.get("owner_trader"),
                    "seat_id": row.get("seat_id"),
                    "supporting_traders": row.get("supporting_traders"),
                }
            )

    if rows:
        return pd.DataFrame(rows)
    return pd.DataFrame(
        columns=[
            "symbol",
            "position_size",
            "signal_strength",
            "confidence",
            "strength_explanation_owner",
            "strength_explanation_owner_status",
            "strength_explanation_source",
            "effective_scores_strength_consumer_source",
            "effective_scores_strength_consumer_status",
            "analysis_date",
            "source_traders",
            "owner_trader",
            "seat_id",
            "supporting_traders",
        ]
    )


def export_signals_dataframe_from_trading_plan_file(
    *,
    plan_path: str,
    analysis_date: str,
) -> DataFrame:
    """从 plan 文件路径读取并导出 signals DataFrame。"""
    if not plan_path:
        raise ValueError("plan_path is required")
    try:
        with open(plan_path, encoding="utf-8") as f:
            full_plan = json.load(f)
    except RECOVERABLE_SIGNAL_GENERATION_EXCEPTIONS as exc:
        raise ValueError(f"load trading plan failed: {plan_path}: {exc}") from exc
    full_plan_payload = _json_dict(full_plan)
    if not full_plan_payload:
        raise ValueError(f"invalid trading plan json: {plan_path}")
    return export_signals_dataframe_from_trading_plan(
        full_plan=full_plan_payload,
        analysis_date=str(analysis_date),
    )


__all__ = [
    "export_signals_dataframe_from_trading_plan",
    "export_signals_dataframe_from_trading_plan_file",
]
