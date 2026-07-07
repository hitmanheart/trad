"""
文件路径：zservices/preflight/structure_intent_research_readout_service.py
文件名：structure_intent_research_readout_service.py
文件职责：汇总结构意图 research-only 当前读法与历史分层证据，评估是否值得进入更深 stock_selection/LGBM 候选研究。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

from share.utils.structure_intent_runtime_resolver import load_structure_intent_live_latest
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH

_RUNTIME_ROOT = Path("runtime_data")
_RUNTIME_TMP_DIR = "tmp"
DEFAULT_INPUT_ROOT = _RUNTIME_ROOT
DEFAULT_OUTPUT_ROOT = _RUNTIME_ROOT
DEFAULT_HISTORY_KEEP = 10
OUT_LAST_RELATIVE_PATH = Path(_RUNTIME_TMP_DIR) / "structure_intent_research_readout_last.json"
OUT_HISTORY_DIR_RELATIVE_PATH = Path(_RUNTIME_TMP_DIR) / "structure_intent_research_readout_history"

READOUT_LABELS = {
    "pullback_confirmed": "高质量回踩候选",
    "distribution_risk_warning": "派发风险警示",
    "mixed_structure": "混合结构",
    "insufficient_structure_evidence": "结构证据不足",
}

JsonObject = dict[str, object]


class StructureIntentTraderReadoutRow(TypedDict):
    trader_type: str
    top_candidate_count: int
    readout_counts: dict[str, int]


class StructureIntentCurrentCandidateReadout(TypedDict):
    status: str
    candidate_count: int
    high_signal_candidate_count: int
    readout_counts: dict[str, int]
    readout_labels: dict[str, str]
    by_trader: list[StructureIntentTraderReadoutRow]


class StructureIntentDeeperCandidateRecommendation(TypedDict):
    status: str
    pullback_quality_ready: bool
    distribution_risk_score_ready: bool
    next_step: str
    must_not_read_as: list[str]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _try_read_json(path: Path) -> JsonObject | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_write_json(path: Path, payload: JsonObject) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _safe_dict(value: object) -> JsonObject:
    if isinstance(value, dict):
        return value
    return {}


def _safe_list(value: object) -> list[object]:
    if isinstance(value, list):
        return value
    return []


def _safe_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, str) and value == "":
            return None
        if not isinstance(value, (str, bytes, int, float)):
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _score_rows_from_structure(payload: Mapping[str, object] | None) -> dict[str, JsonObject]:
    raw = _safe_dict(payload)
    results = _safe_dict(raw.get("results"))
    acceptance = _safe_dict(results.get("score_acceptance_read"))
    score_rows = _safe_dict(acceptance.get("score_rows"))
    return {str(key): dict(value) for key, value in score_rows.items() if isinstance(value, dict)}


def _current_candidate_readout(style_fit: Mapping[str, object] | None) -> StructureIntentCurrentCandidateReadout:
    raw = _safe_dict(style_fit)
    per_trader = _safe_dict(raw.get("per_trader"))
    total_counts = {key: 0 for key in READOUT_LABELS}
    trader_rows: list[StructureIntentTraderReadoutRow] = []
    for trader, row in per_trader.items():
        if not isinstance(row, dict):
            continue
        counts = row.get("structure_candidate_readout_counts")
        counts = counts if isinstance(counts, dict) else {}
        clean_counts = {key: int(counts.get(key) or 0) for key in READOUT_LABELS}
        for key, value in clean_counts.items():
            total_counts[key] += int(value)
        top_candidates = _safe_list(row.get("top_candidates"))
        trader_rows.append(
            {
                "trader_type": str(trader),
                "top_candidate_count": int(row.get("top_candidate_count") or len(top_candidates)),
                "readout_counts": clean_counts,
            }
        )
    total = sum(total_counts.values())
    high_signal_count = total_counts["pullback_confirmed"] + total_counts["distribution_risk_warning"]
    return {
        "status": "ready" if total > 0 else "missing_candidate_readout",
        "candidate_count": int(total),
        "high_signal_candidate_count": int(high_signal_count),
        "readout_counts": total_counts,
        "readout_labels": dict(READOUT_LABELS),
        "by_trader": trader_rows,
    }


def _score_value(row: Mapping[str, object], key: str) -> float | None:
    return _safe_float(row.get(key))


def _score_recommendation(
    score_rows: Mapping[str, Mapping[str, object]],
) -> StructureIntentDeeperCandidateRecommendation:
    pullback = _safe_dict(score_rows.get("pullback_quality"))
    distribution = _safe_dict(score_rows.get("distribution_risk_score"))
    pullback_conf = _score_value(pullback, "path_stat_confidence")
    distribution_conf = _score_value(distribution, "path_stat_confidence")
    pullback_spread = _score_value(pullback, "high_minus_low_return_diff")
    distribution_spread = _score_value(distribution, "high_minus_low_return_diff")
    pullback_ok = pullback_conf is not None and pullback_conf >= 0.65 and pullback_spread is not None and pullback_spread > 0
    distribution_ok = (
        distribution_conf is not None
        and distribution_conf >= 0.65
        and distribution_spread is not None
        and distribution_spread < 0
    )
    if pullback_ok and distribution_ok:
        status = "worth_lgbm_stock_selection_research_candidate"
        next_step = "evaluate_research_only_feature_candidate_for_stock_selection"
    elif pullback_ok or distribution_ok:
        status = "watch_one_score_before_deeper_candidate"
        next_step = "keep_research_readout_and_collect_more_windows"
    else:
        status = "not_ready_for_deeper_candidate"
        next_step = "do_not_expand_consumers_until_score_separation_improves"
    return {
        "status": status,
        "pullback_quality_ready": bool(pullback_ok),
        "distribution_risk_score_ready": bool(distribution_ok),
        "next_step": next_step,
        "must_not_read_as": [
            "selector_adopt_decision",
            "formal_lgbm_feature_enabled",
            "trading_signal",
            "position_sizing_input",
        ],
    }


def generate_structure_intent_research_readout(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = False,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> JsonObject:
    structure_live_latest = load_structure_intent_live_latest(input_root=input_root)
    style_fit_path = input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH
    style_fit = _try_read_json(style_fit_path)
    score_rows: dict[str, JsonObject] = {
        str(key): dict(value)
        for key, value in _safe_dict(structure_live_latest.get("score_rows")).items()
        if isinstance(value, dict)
    }
    current_readout = _current_candidate_readout(style_fit)
    recommendation = _score_recommendation(score_rows)
    payload: JsonObject = {
        "schema_version": "structure_intent_research_readout_v1",
        "generated_at": _utc_now_iso(),
        "status": "ready" if score_rows else "missing_structure_score_rows",
        "research_only": True,
        "formal_use_allowed": False,
        "inputs": {
            "structure_intent_report_last": str(structure_live_latest.get("source_path") or ""),
            "style_fit_shadow_report_last": style_fit_path.as_posix(),
        },
        "score_rows": score_rows,
        "current_candidate_readout": current_readout,
        "deeper_candidate_recommendation": recommendation,
    }
    if write:
        out_last = output_root / OUT_LAST_RELATIVE_PATH
        history_dir = output_root / OUT_HISTORY_DIR_RELATIVE_PATH
        _safe_write_json(out_last, payload)
        history_name = f"{datetime.now(timezone.utc).strftime('%Y-%m-%d')}_structure_intent_research_readout.json"
        _safe_write_json(history_dir / history_name, payload)
        _prune_history(history_dir, history_keep)
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": history_dir.as_posix(),
        }
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "OUT_HISTORY_DIR_RELATIVE_PATH",
    "OUT_LAST_RELATIVE_PATH",
    "generate_structure_intent_research_readout",
]
