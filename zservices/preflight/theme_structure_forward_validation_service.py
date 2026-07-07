"""
文件路径：zservices/preflight/theme_structure_forward_validation_service.py
文件名：theme_structure_forward_validation_service.py
文件职责：按主线结构 readout 状态做 research-only 历史后验验证，输出 safe 段 5/10/20 日 forward return 与 max drawdown 汇总。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import TypedDict, cast

import pandas as pd

from zservices.preflight.theme_structure_research_readout_service import (
    DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_RAW_ROOT,
    generate_theme_structure_research_readout,
)

DEFAULT_INDEX_DAILY_PATH = Path("trad_data") / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
DEFAULT_HORIZONS = (5, 10, 20)
DEFAULT_HISTORY_KEEP = 20
DEFAULT_STATUS_PAIRS = (
    ("diffusion_attempt", "risk_off_broad_decline"),
    ("emotional_repair", "risk_off_broad_decline"),
    ("localized_resilience", "mixed_rotation"),
)
SCHEMA_VERSION = "theme_structure_forward_validation_v1"
USAGE_BOUNDARY = "theme_structure_forward_validation_research_only"
OUT_LAST_RELATIVE_PATH = Path("tmp") / "theme_structure_forward_validation_last.json"
OUT_HISTORY_DIR_RELATIVE_PATH = Path("tmp") / "theme_structure_forward_validation_history"
MUST_NOT_READ_AS = [
    "formal_trading_signal",
    "trading_plan_generation",
    "orders",
    "positions",
    "team_gate_apply",
    "position_sizing_input",
    "trading_policy_input",
    "selector_registry_input",
    "rl_observation_reward_action_label_serving",
]


class ForwardMetrics(TypedDict):
    future_return: float
    future_max_drawdown: float


class ValidationRow(TypedDict):
    as_of_date: str
    theme_structure_status: str
    member_window_segment: str
    forward: dict[str, ForwardMetrics]


class StatusHorizonSummary(TypedDict):
    sample_count: int
    avg_return: float | None
    median_return: float | None
    avg_max_drawdown: float | None
    median_max_drawdown: float | None


class StatusSummary(TypedDict):
    status_sample_count: int
    by_horizon: dict[str, StatusHorizonSummary]


class BlockingPairRow(TypedDict, total=False):
    pair: str
    reason: str
    return_diff_lhs_minus_rhs: float | None
    drawdown_diff_lhs_minus_rhs: float | None
    lhs_sample_count: int
    rhs_sample_count: int
    min_required_sample_count: int
    recommended_action: str


class BlockingPairSampleRow(TypedDict):
    as_of_date: str
    status: str
    future_return: float
    future_max_drawdown: float


class BlockingPairSamplesPreview(TypedDict):
    horizon: str
    row_limit: int
    rows: list[BlockingPairSampleRow]


class FocusPairHorizonRow(TypedDict):
    lhs_status: str
    rhs_status: str
    lhs_sample_count: int
    rhs_sample_count: int
    min_required_sample_count: int
    eligible: bool
    lhs_avg_return: float | None
    rhs_avg_return: float | None
    return_diff_lhs_minus_rhs: float | None
    lhs_avg_max_drawdown: float | None
    rhs_avg_max_drawdown: float | None
    drawdown_diff_lhs_minus_rhs: float | None
    direction_not_against: bool
    evaluation_status: str
    recommended_action: str


class FocusPairSummary(TypedDict):
    by_horizon: dict[str, FocusPairHorizonRow]


class Acceptance5dSummary(TypedDict):
    required_pair_passes: int
    eligible_pairs: int
    direction_not_against_pairs: int
    insufficient_sample_pairs: int
    direction_against_pairs: int
    blocking_pairs: list[BlockingPairRow]
    blocking_pair_samples_preview: dict[str, BlockingPairSamplesPreview]
    passed: bool
    reason: str
    next_action: str


class ThemeStructureForwardValidationPayload(TypedDict, total=False):
    schema_version: str
    generated_at: str
    status: str
    reason: str
    research_only: bool
    no_behavior_change: bool
    formal_use_allowed: bool
    usage_boundary: str
    must_not_read_as: list[str]
    member_window_segment: str
    as_of_start: str | None
    as_of_end: str | None
    horizons: list[int]
    status_counts: dict[str, int]
    status_summary: dict[str, StatusSummary]
    focus_pairs: dict[str, FocusPairSummary]
    acceptance_5d: Acceptance5dSummary
    degradation_summary: dict[str, object]
    rules: dict[str, int]
    input_sources: dict[str, str]
    artifacts: dict[str, str]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _normalize_iso(value: str | None) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return s
    return None


def _safe_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, str) and value == "":
            return None
        if not isinstance(value, (str, bytes, int, float)):
            return None
        out = float(value)
        if pd.isna(out):
            return None
        return out
    except (TypeError, ValueError, OverflowError):
        return None


def _safe_dict(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return dict(cast(dict[str, object], value))
    return {}


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _read_index_daily(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        frame = pd.read_csv(path, usecols=["date", "close", "low"])
    except (
        OSError,
        UnicodeDecodeError,
        ValueError,
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
    ):
        return pd.DataFrame()
    if frame.empty:
        return pd.DataFrame()
    out = frame.copy()
    out["trade_date"] = out["date"].astype(str).map(_normalize_iso)
    out["close"] = pd.to_numeric(out["close"], errors="coerce")
    out["low"] = pd.to_numeric(out["low"], errors="coerce")
    out = out.dropna(subset=["trade_date", "close", "low"]).reset_index(drop=True)
    out = out.sort_values("trade_date").drop_duplicates("trade_date", keep="last").reset_index(drop=True)
    return out[["trade_date", "close", "low"]]


def _forward_for_index(panel: pd.DataFrame, *, idx: int, horizon: int) -> ForwardMetrics | None:
    if idx < 0 or idx >= len(panel):
        return None
    h = int(horizon)
    if h <= 0 or idx + h >= len(panel):
        return None
    anchor = panel.iloc[idx]
    future = panel.iloc[idx + 1 : idx + h + 1]
    end_row = panel.iloc[idx + h]
    anchor_close = _safe_float(anchor.get("close"))
    end_close = _safe_float(end_row.get("close"))
    min_low = _safe_float(future["low"].min()) if not future.empty else None
    if anchor_close is None or anchor_close <= 0 or end_close is None or min_low is None:
        return None
    return {
        "future_return": float(end_close / anchor_close - 1.0),
        "future_max_drawdown": float(min_low / anchor_close - 1.0),
    }


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(sum(values) / len(values))


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    return float(median(values))


def _build_status_summary(
    rows: Sequence[ValidationRow],
    *,
    horizons: list[int],
) -> tuple[dict[str, StatusSummary], dict[str, int]]:
    by_status: dict[str, StatusSummary] = {}
    status_counts: dict[str, int] = {}
    for row in rows:
        status = str(row.get("theme_structure_status") or "unknown")
        status_counts[status] = int(status_counts.get(status, 0)) + 1
    for status, status_n in sorted(status_counts.items(), key=lambda item: item[0]):
        status_rows = [r for r in rows if str(r.get("theme_structure_status") or "unknown") == status]
        by_horizon: dict[str, StatusHorizonSummary] = {}
        for horizon in horizons:
            hkey = str(int(horizon))
            returns: list[float] = []
            drawdowns: list[float] = []
            for row in status_rows:
                forward = _safe_dict(row.get("forward"))
                one = _safe_dict(forward.get(hkey))
                f_ret = _safe_float(one.get("future_return"))
                f_dd = _safe_float(one.get("future_max_drawdown"))
                if f_ret is not None and f_dd is not None:
                    returns.append(float(f_ret))
                    drawdowns.append(float(f_dd))
            by_horizon[hkey] = {
                "sample_count": int(len(returns)),
                "avg_return": _mean(returns),
                "median_return": _median(returns),
                "avg_max_drawdown": _mean(drawdowns),
                "median_max_drawdown": _median(drawdowns),
            }
        by_status[status] = {
            "status_sample_count": int(status_n),
            "by_horizon": by_horizon,
        }
    return by_status, status_counts


def _build_blocking_pair_samples_preview(
    rows: Sequence[ValidationRow],
    *,
    pair_values: list[tuple[str, str]],
    blocking_pairs: Sequence[Mapping[str, object]],
    horizon_key: str,
    row_limit: int,
) -> dict[str, BlockingPairSamplesPreview]:
    limit = int(max(0, row_limit))
    if limit <= 0:
        return {}
    blocking_pair_keys = {
        str(item.get("pair") or "").strip()
        for item in blocking_pairs
        if isinstance(item, dict) and str(item.get("pair") or "").strip()
    }
    if not blocking_pair_keys:
        return {}
    out: dict[str, BlockingPairSamplesPreview] = {}
    for lhs, rhs in pair_values:
        pair_key = f"{lhs}_vs_{rhs}"
        if pair_key not in blocking_pair_keys:
            continue
        selected_rows: list[BlockingPairSampleRow] = []
        for row in rows:
            status = str(row.get("theme_structure_status") or "")
            if status not in {lhs, rhs}:
                continue
            forward = _safe_dict(row.get("forward"))
            one = _safe_dict(forward.get(horizon_key))
            f_ret = _safe_float(one.get("future_return"))
            f_dd = _safe_float(one.get("future_max_drawdown"))
            if f_ret is None or f_dd is None:
                continue
            selected_rows.append(
                {
                    "as_of_date": str(row.get("as_of_date") or ""),
                    "status": status,
                    "future_return": f_ret,
                    "future_max_drawdown": f_dd,
                }
            )
        selected_rows = sorted(selected_rows, key=lambda x: str(x.get("as_of_date") or ""), reverse=True)[:limit]
        out[pair_key] = {
            "horizon": str(horizon_key),
            "row_limit": int(limit),
            "rows": selected_rows,
        }
    return out


def generate_theme_structure_forward_validation(
    *,
    as_of_start: str | None = None,
    as_of_end: str | None = None,
    input_root: Path = DEFAULT_INPUT_ROOT,
    raw_root: Path = DEFAULT_RAW_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    index_daily_path: Path = DEFAULT_INDEX_DAILY_PATH,
    member_window_segment: str = "safe",
    horizons: list[int] | None = None,
    status_pairs: list[tuple[str, str]] | None = None,
    min_samples_5d: int = 5,
    min_samples_10d: int = 8,
    min_samples_20d: int = 12,
    required_5d_pair_passes: int = 2,
    blocking_samples_preview_limit: int = 20,
    write: bool = False,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> ThemeStructureForwardValidationPayload:
    resolved_start = _normalize_iso(as_of_start)
    resolved_end = _normalize_iso(as_of_end)
    panel = _read_index_daily(index_daily_path)
    if panel.empty:
        return {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "missing_inputs",
            "reason": "index_daily_missing_or_invalid",
            "research_only": True,
            "no_behavior_change": True,
            "formal_use_allowed": False,
            "usage_boundary": USAGE_BOUNDARY,
            "must_not_read_as": list(MUST_NOT_READ_AS),
        }

    horizon_values = sorted({int(x) for x in (horizons or list(DEFAULT_HORIZONS)) if int(x) > 0})
    pair_values = list(status_pairs or list(DEFAULT_STATUS_PAIRS))
    row_pool: list[ValidationRow] = []
    trade_dates = [str(x) for x in list(panel["trade_date"])]
    for idx, trade_date in enumerate(trade_dates):
        if resolved_start and trade_date < resolved_start:
            continue
        if resolved_end and trade_date > resolved_end:
            continue
        readout = generate_theme_structure_research_readout(
            as_of_date=trade_date,
            input_root=input_root,
            raw_root=raw_root,
            output_root=output_root,
            write=False,
        )
        if str(readout.get("status") or "") != "ready":
            continue
        if str(readout.get("member_window_segment") or "") != str(member_window_segment or ""):
            continue
        forward: dict[str, ForwardMetrics] = {}
        for horizon in horizon_values:
            one = _forward_for_index(panel, idx=idx, horizon=horizon)
            if one is not None:
                forward[str(int(horizon))] = one
        row_pool.append(
            {
                "as_of_date": trade_date,
                "theme_structure_status": str(readout.get("theme_structure_status") or "unknown"),
                "member_window_segment": str(readout.get("member_window_segment") or ""),
                "forward": forward,
            }
        )

    if not row_pool:
        return {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "no_samples",
            "reason": "no_ready_rows_for_segment",
            "research_only": True,
            "no_behavior_change": True,
            "formal_use_allowed": False,
            "usage_boundary": USAGE_BOUNDARY,
            "must_not_read_as": list(MUST_NOT_READ_AS),
            "member_window_segment": str(member_window_segment),
            "as_of_start": resolved_start,
            "as_of_end": resolved_end,
        }

    by_status, status_counts = _build_status_summary(row_pool, horizons=horizon_values)
    focus_pairs: dict[str, FocusPairSummary] = {}
    horizon_sample_min = {"5": int(min_samples_5d), "10": int(min_samples_10d), "20": int(min_samples_20d)}
    pass_pairs_5d = 0
    eligible_pairs_5d = 0
    insufficient_pairs_5d = 0
    direction_against_pairs_5d = 0
    blocking_pairs_5d: list[BlockingPairRow] = []

    for lhs, rhs in pair_values:
        pair_key = f"{lhs}_vs_{rhs}"
        horizon_rows: dict[str, FocusPairHorizonRow] = {}
        for horizon in horizon_values:
            hkey = str(int(horizon))
            left_summary = by_status.get(lhs)
            right_summary = by_status.get(rhs)
            left = left_summary["by_horizon"].get(hkey) if left_summary else None
            right = right_summary["by_horizon"].get(hkey) if right_summary else None
            lhs_n = int(left["sample_count"]) if left else 0
            rhs_n = int(right["sample_count"]) if right else 0
            min_required = int(horizon_sample_min.get(hkey, 0))
            eligible = lhs_n >= min_required and rhs_n >= min_required
            ret_l = _safe_float(left["avg_return"]) if left else None
            ret_r = _safe_float(right["avg_return"]) if right else None
            dd_l = _safe_float(left["avg_max_drawdown"]) if left else None
            dd_r = _safe_float(right["avg_max_drawdown"]) if right else None
            return_diff = None if ret_l is None or ret_r is None else float(ret_l - ret_r)
            drawdown_diff = None if dd_l is None or dd_r is None else float(dd_l - dd_r)
            direction_not_against = bool(
                eligible
                and return_diff is not None
                and drawdown_diff is not None
                and return_diff >= 0.0
                and drawdown_diff >= 0.0
            )
            if not eligible:
                if lhs_n < min_required and rhs_n < min_required:
                    evaluation_status = "insufficient_samples_both"
                elif lhs_n < min_required:
                    evaluation_status = "insufficient_samples_lhs"
                else:
                    evaluation_status = "insufficient_samples_rhs"
                recommendation_action = "collect_more_safe_samples_before_decision"
            elif return_diff is None or drawdown_diff is None:
                evaluation_status = "incomplete_metrics"
                recommendation_action = "repair_input_data_then_rerun"
            elif direction_not_against:
                evaluation_status = "direction_not_against"
                recommendation_action = "eligible_for_next_horizon_extension"
            else:
                evaluation_status = "direction_against"
                recommendation_action = "hold_and_recheck_status_rules_or_proxy"
            if hkey == "5" and eligible:
                eligible_pairs_5d += 1
                if direction_not_against:
                    pass_pairs_5d += 1
                else:
                    direction_against_pairs_5d += 1
                    blocking_pairs_5d.append(
                        {
                            "pair": pair_key,
                            "reason": "direction_against",
                            "return_diff_lhs_minus_rhs": return_diff,
                            "drawdown_diff_lhs_minus_rhs": drawdown_diff,
                            "recommended_action": "recheck_status_definition_or_market_proxy",
                        }
                    )
            if hkey == "5" and not eligible:
                insufficient_pairs_5d += 1
                blocking_pairs_5d.append(
                    {
                        "pair": pair_key,
                        "reason": evaluation_status,
                        "lhs_sample_count": lhs_n,
                        "rhs_sample_count": rhs_n,
                        "min_required_sample_count": min_required,
                        "recommended_action": "collect_more_safe_samples_before_5d_gate",
                    }
                )
            horizon_rows[hkey] = {
                "lhs_status": lhs,
                "rhs_status": rhs,
                "lhs_sample_count": lhs_n,
                "rhs_sample_count": rhs_n,
                "min_required_sample_count": min_required,
                "eligible": bool(eligible),
                "lhs_avg_return": ret_l,
                "rhs_avg_return": ret_r,
                "return_diff_lhs_minus_rhs": return_diff,
                "lhs_avg_max_drawdown": dd_l,
                "rhs_avg_max_drawdown": dd_r,
                "drawdown_diff_lhs_minus_rhs": drawdown_diff,
                "direction_not_against": bool(direction_not_against),
                "evaluation_status": evaluation_status,
                "recommended_action": recommendation_action,
            }
        focus_pairs[pair_key] = {"by_horizon": horizon_rows}

    if pass_pairs_5d >= int(required_5d_pair_passes):
        acceptance_next_action = "can_expand_to_10d_20d"
    elif insufficient_pairs_5d > 0:
        acceptance_next_action = "collect_more_safe_samples_then_rerun"
    else:
        acceptance_next_action = "recheck_status_definition_and_market_proxy_then_rerun"
    blocking_samples_preview = _build_blocking_pair_samples_preview(
        row_pool,
        pair_values=pair_values,
        blocking_pairs=blocking_pairs_5d,
        horizon_key="5",
        row_limit=int(blocking_samples_preview_limit),
    )
    acceptance_5d: Acceptance5dSummary = {
        "required_pair_passes": int(required_5d_pair_passes),
        "eligible_pairs": int(eligible_pairs_5d),
        "direction_not_against_pairs": int(pass_pairs_5d),
        "insufficient_sample_pairs": int(insufficient_pairs_5d),
        "direction_against_pairs": int(direction_against_pairs_5d),
        "blocking_pairs": blocking_pairs_5d,
        "blocking_pair_samples_preview": blocking_samples_preview,
        "passed": bool(pass_pairs_5d >= int(required_5d_pair_passes)),
        "reason": (
            "pass"
            if pass_pairs_5d >= int(required_5d_pair_passes)
            else "insufficient_direction_not_against_pairs"
        ),
        "next_action": acceptance_next_action,
    }

    payload: ThemeStructureForwardValidationPayload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ready",
        "research_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "usage_boundary": USAGE_BOUNDARY,
        "must_not_read_as": list(MUST_NOT_READ_AS),
        "member_window_segment": str(member_window_segment),
        "as_of_start": resolved_start or str(row_pool[0].get("as_of_date") or ""),
        "as_of_end": resolved_end or str(row_pool[-1].get("as_of_date") or ""),
        "horizons": [int(x) for x in horizon_values],
        "status_counts": status_counts,
        "status_summary": by_status,
        "focus_pairs": focus_pairs,
        "acceptance_5d": acceptance_5d,
        "degradation_summary": {
            "status": "degraded" if not bool(acceptance_5d.get("passed")) else "ready",
            "insufficient_sample_pairs_5d": int(insufficient_pairs_5d),
            "direction_against_pairs_5d": int(direction_against_pairs_5d),
            "next_action": str(acceptance_5d.get("next_action") or ""),
        },
        "rules": {
            "min_samples_5d": int(min_samples_5d),
            "min_samples_10d": int(min_samples_10d),
            "min_samples_20d": int(min_samples_20d),
            "required_5d_pair_passes": int(required_5d_pair_passes),
        },
        "input_sources": {
            "index_daily": index_daily_path.as_posix(),
            "theme_structure_readout": f"{(Path('runtime_data') / OUT_LAST_RELATIVE_PATH).as_posix()} (no-write replay by as_of_date)",
        },
    }

    if write:
        out_last = output_root / OUT_LAST_RELATIVE_PATH
        history_dir = output_root / OUT_HISTORY_DIR_RELATIVE_PATH
        history_name = (
            f"{payload['as_of_end'] or datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
            "_theme_structure_forward_validation.json"
        )
        _safe_write_json(out_last, payload)
        _safe_write_json(history_dir / history_name, payload)
        _prune_history(history_dir, history_keep)
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": history_dir.as_posix(),
        }
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_HORIZONS",
    "DEFAULT_INDEX_DAILY_PATH",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_RAW_ROOT",
    "DEFAULT_STATUS_PAIRS",
    "OUT_HISTORY_DIR_RELATIVE_PATH",
    "OUT_LAST_RELATIVE_PATH",
    "SCHEMA_VERSION",
    "generate_theme_structure_forward_validation",
]
