"""
文件路径：zservices/preflight/trading_plan_briefing_service.py
文件名：trading_plan_briefing_service.py
文件职责：
- 只读复用正式计划、选股快照、市场环境与相似环境产物，生成每日结构化简报；
- 输出 `runtime_data/trading_plan_brief_last.json`（+ history），供人和 AI 快速看"明天主打什么、看哪几只票、风险边界是什么"。
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from share.utils.structure_intent_runtime_resolver import load_structure_intent_live_latest
from zservices.preflight.distribution_t_track_formal_pre_review_service import (
    build_distribution_t_track_formal_pre_review_summary,
)
from zservices.preflight.formal_evidence_summary_service import (
    build_team_gate_context_summary,
)
from zservices.preflight.formal_team_snapshot_guard import filter_formal_team_snapshot_payload
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
)
from zservices.preflight.stable_env_shadow_summary import build_stable_env_shadow_summary
from zservices.preflight.trading_plan_briefing_helpers import (
    STOCK_SELECTION_HISTORY_DIR as _STOCK_SELECTION_HISTORY_DIR,
    build_active_experience_warnings as _build_active_experience_warnings,
    build_market_breadth_crosscheck_brief as _build_market_breadth_crosscheck_brief,
    build_orders_summary as _build_orders_summary,
    build_structure_intent_research_summary as _build_structure_intent_research_summary,
    build_team_weights as _build_team_weights,
    build_theme_structure_brief as _build_theme_structure_brief,
    load_runtime_artifact_snapshot as _load_runtime_artifact_snapshot,
    try_read_runtime_json as _try_read_runtime_json,
)
from zservices.trading.trading_plan_generation_shared import (
    describe_workflow_plan_file,
    resolve_current_formal_team_plan_path,
)

SCHEMA_VERSION = "trading_plan_brief_v1"
JsonDict = dict[str, object]
_RUNTIME_ROOT = Path("runtime_data")
_RUNTIME_TEST_DIR = "test"
_RUNTIME_TMP_DIR = "tmp"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _default_output_root() -> Path:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return _RUNTIME_ROOT / _RUNTIME_TEST_DIR
    return _RUNTIME_ROOT


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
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


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_dict_list(value: object) -> list[JsonDict]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, dict)]


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _resolve_as_of_date(plan_root: Path, as_of_date: str | None) -> str:
    if as_of_date:
        return str(as_of_date)
    candidates = (
        sorted(
            [
                p.name
                for p in plan_root.iterdir()
                if p.is_dir() and resolve_current_formal_team_plan_path(p) is not None
            ]
        )
        if plan_root.exists()
        else []
    )
    if not candidates:
        raise FileNotFoundError(f"trader_plan_root_empty:{plan_root}")
    return str(candidates[-1])


def _plan_path(plan_root: Path, as_of_date: str, *, governed: bool = False) -> Path:
    plan_dir = plan_root / str(as_of_date)
    if governed:
        resolved = resolve_current_formal_team_plan_path(plan_dir, governed=True)
        return resolved if resolved is not None else plan_dir / "trading_plan_governed_final.json"
    resolved = resolve_current_formal_team_plan_path(plan_dir)
    return resolved if resolved is not None else plan_dir / "trading_plan_final.json"


def _load_selection_snapshot(as_of_date: str) -> JsonDict | None:
    return _try_read_json(_RUNTIME_ROOT / _STOCK_SELECTION_HISTORY_DIR / f"{as_of_date}_stock_selection_by_trader.json")


def _load_current_fair25d_for_briefing() -> tuple[JsonDict | None, Path | None]:
    try:
        from zservices.trading.trading_plan_generation_service import (
            resolve_current_research_fair25d_evidence,
        )

        source = resolve_current_research_fair25d_evidence(
            as_of_date="9999-12-31",
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            evaluation_target_source="formal_current",
            horizon=25,
            primary_reason="trading_plan_briefing",
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        return None, None
    path = Path(str(source.get("offline_eval_report_path") or ""))
    payload = source.get("offline_eval_payload")
    if str(source.get("status") or "") != "ok" or not path.is_file() or not isinstance(payload, dict):
        return None, None
    return dict(payload), path


def generate_trading_plan_briefing_report(
    *,
    as_of_date: str | None = None,
    write: bool = False,
    plan_root: str | Path = Path("reports") / "trader_plans",
    output_root: str | Path | None = None,
) -> JsonDict:
    plan_root = Path(plan_root)
    out_root = Path(output_root) if output_root is not None else _default_output_root()
    out_last = out_root / "trading_plan_brief_last.json"
    out_hist_dir = out_root / "trading_plan_brief_history"

    resolved_as_of = _resolve_as_of_date(plan_root=plan_root, as_of_date=as_of_date)
    formal_plan_path = _plan_path(plan_root, resolved_as_of, governed=False)
    governed_plan_path = _plan_path(plan_root, resolved_as_of, governed=True)
    formal_plan = _try_read_json(formal_plan_path)
    if not isinstance(formal_plan, dict):
        raise FileNotFoundError(f"formal_team_plan_missing:{formal_plan_path}")
    governed_plan = _try_read_json(governed_plan_path)
    formal_plan_desc = describe_workflow_plan_file(formal_plan_path.name)
    governed_plan_desc = describe_workflow_plan_file(governed_plan_path.name)

    trading_plan = _as_dict(formal_plan.get("trading_plan"))
    diagnostics = _as_dict(formal_plan.get("diagnostics"))
    orders = _as_dict_list(trading_plan.get("orders"))
    selection_snapshot = _load_selection_snapshot(resolved_as_of)
    regime_hint, regime_hint_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("market_env_regime_similarity_last.json"),
        history_dir_name="market_env_regime_similarity_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    market_breadth, market_breadth_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("market_breadth_daily_last.json"),
        history_dir_name="market_breadth_daily_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    sector_env_validation, sector_env_validation_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("sector_env_validation_last.json"),
        history_dir_name="sector_env_validation_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    review_memory, review_memory_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("review") / "review_memory_last.json",
        history_dir_name=str(Path("review") / "review_memory_history"),
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    distribution_t_track_formal_pre_review, distribution_t_track_formal_pre_review_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("research") / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json",
        history_dir_name=str(Path("research") / "distribution_t_track" / "distribution_t_track_formal_pre_review_history"),
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    if out_root == _RUNTIME_ROOT:
        offline_eval, offline_eval_path = _load_current_fair25d_for_briefing()
    else:
        offline_eval = _try_read_runtime_json(
            relative_path=Path("trading_plan_offline_eval_last.json"),
            preferred_root=out_root,
            try_read_json=_try_read_json,
        )
        offline_eval_path = out_root / "trading_plan_offline_eval_last.json"
    promotion_evidence = _try_read_runtime_json(
        relative_path=Path("promotion_evidence_last.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    profit_path_diagnostics = _try_read_runtime_json(
        relative_path=Path("profit_path_diagnostics_last.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    stock_selection_quality = _try_read_runtime_json(
        relative_path=Path("stock_selection_quality_last.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    team_seat_budget = _try_read_runtime_json(
        relative_path=Path("team_seat_budget_last.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    filtered_team_seat_budget = filter_formal_team_snapshot_payload(
        key="team_seat_budget",
        payload=team_seat_budget,
        loaded_path=out_root / Path("team_seat_budget_last.json"),
    )
    team_seat_budget = dict(filtered_team_seat_budget) if isinstance(filtered_team_seat_budget, dict) else None
    structure_intent_live_latest = load_structure_intent_live_latest(input_root=out_root)
    structure_intent_report = (
        structure_intent_live_latest.get("payload")
        if isinstance(structure_intent_live_latest.get("payload"), dict) and structure_intent_live_latest.get("payload")
        else None
    )
    theme_structure_research_readout = _try_read_runtime_json(
        relative_path=Path("tmp") / "theme_structure_research_readout_last.json",
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    held_action_formal_candidate_evidence = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_action_formal_candidate_evidence_last.json",
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    held_quality_for_team_gate_shadow_raw = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_quality_for_team_gate_shadow_last.json",
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    held_quality_for_team_gate_shadow = build_held_quality_for_team_gate_shadow_summary(
        held_quality_for_team_gate_shadow_raw
    )
    team_gate_context = build_team_gate_context_summary(
        None,
        team_seat_budget,
    )
    market_breadth_crosscheck = _build_market_breadth_crosscheck_brief(
        market_breadth,
        source_path=market_breadth_path,
    )
    stable_env_shadow_summary = build_stable_env_shadow_summary(
        market_breadth_crosscheck=market_breadth_crosscheck,
        sector_resonance_shadow=(
            _as_dict(sector_env_validation.get("resonance_shadow_summary"))
            if isinstance(sector_env_validation, dict)
            and isinstance(sector_env_validation.get("resonance_shadow_summary"), dict)
            else {}
        ),
        market_breadth_source_path=market_breadth_path,
        sector_resonance_source_path=sector_env_validation_path,
    )

    out: JsonDict = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "as_of_date": resolved_as_of,
        "input_sources": {
            "formal_team_plan": formal_plan_path.as_posix(),
            "formal_team_plan_role": str(formal_plan_desc.get("role") or ""),
            "formal_team_plan_label": str(formal_plan_desc.get("display_label") or ""),
            "governed_team_plan": governed_plan_path.as_posix() if governed_plan_path.exists() else None,
            "governed_team_plan_role": (
                str(governed_plan_desc.get("role") or "")
                if governed_plan_path.exists()
                else None
            ),
            "governed_team_plan_label": (
                str(governed_plan_desc.get("display_label") or "")
                if governed_plan_path.exists()
                else None
            ),
            "trading_plan_governed_final": governed_plan_path.as_posix() if governed_plan_path.exists() else None,
            "stock_selection_by_trader": (
                (_RUNTIME_ROOT / _STOCK_SELECTION_HISTORY_DIR / f"{resolved_as_of}_stock_selection_by_trader.json").as_posix()
                if selection_snapshot is not None
                else None
            ),
            "market_env_regime_similarity": (
                str(regime_hint_path or "")
                if regime_hint is not None
                else None
            ),
            "market_breadth_daily": (
                str(market_breadth_path or "")
                if market_breadth is not None
                else None
            ),
            "sector_env_validation": (
                str(sector_env_validation_path or "")
                if sector_env_validation is not None
                else None
            ),
            "review_memory_last": (
                str(review_memory_path or "")
                if review_memory is not None
                else None
            ),
            "formal_position_sizing_diagnostics": (
                f"{formal_plan_path.as_posix()}#diagnostics.position_sizing"
                if isinstance(diagnostics.get("position_sizing"), dict)
                else None
            ),
            "formal_exit_policy_diagnostics": (
                f"{formal_plan_path.as_posix()}#diagnostics.exit_policy"
                if isinstance(diagnostics.get("exit_policy"), dict)
                else None
            ),
            "distribution_t_track_formal_pre_review": (
                str(distribution_t_track_formal_pre_review_path or "")
                if distribution_t_track_formal_pre_review is not None
                else None
            ),
            "trading_plan_offline_eval": (
                offline_eval_path.as_posix()
                if isinstance(offline_eval, dict)
                and offline_eval_path is not None
                else None
            ),
            "promotion_evidence": (
                (_RUNTIME_ROOT / "promotion_evidence_last.json").as_posix()
                if isinstance(promotion_evidence, dict)
                else None
            ),
            "profit_path_diagnostics": (
                (_RUNTIME_ROOT / "profit_path_diagnostics_last.json").as_posix()
                if isinstance(profit_path_diagnostics, dict)
                else None
            ),
            "stock_selection_quality": (
                (_RUNTIME_ROOT / "stock_selection_quality_last.json").as_posix()
                if isinstance(stock_selection_quality, dict)
                else None
            ),
            "team_seat_budget": (
                (_RUNTIME_ROOT / "team_seat_budget_last.json").as_posix()
                if isinstance(team_seat_budget, dict)
                else None
            ),
            "held_action_formal_candidate_evidence": (
                (_RUNTIME_ROOT / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_last.json").as_posix()
                if isinstance(held_action_formal_candidate_evidence, dict)
                else None
            ),
            "structure_intent_report": (
                str(structure_intent_live_latest.get("source_path") or "")
                if isinstance(structure_intent_report, dict)
                else None
            ),
            "theme_structure_research_readout": (
                (_RUNTIME_ROOT / _RUNTIME_TMP_DIR / "theme_structure_research_readout_last.json").as_posix()
                if isinstance(theme_structure_research_readout, dict)
                else None
            ),
            "held_quality_for_team_gate_shadow": (
                (
                    _RUNTIME_ROOT
                    / _RUNTIME_TMP_DIR
                    / "held_quality_for_team_gate_shadow_last.json"
                ).as_posix()
                if isinstance(held_quality_for_team_gate_shadow_raw, dict)
                else None
            ),
        },
        "market_env": diagnostics.get("market_env") if isinstance(diagnostics.get("market_env"), dict) else {"status": "missing"},
        "team_weights": _build_team_weights(formal_plan),
        "orders_summary": _build_orders_summary(orders=orders, trading_plan=trading_plan),
        "governance_applied": {
            "status": "present" if isinstance(governed_plan, dict) else "missing",
            "reason": "governed_formal_plan_available" if isinstance(governed_plan, dict) else "governed_formal_plan_missing",
            "trade_gate": formal_plan.get("trade_gate") if isinstance(formal_plan.get("trade_gate"), dict) else {},
        },
        "regime_similarity_hint": (
            {
                "status": str(regime_hint.get("status") or ""),
                "as_of_date": str(regime_hint.get("as_of_date") or ""),
                "top_similar_days": _as_list(regime_hint.get("similar_days"))[:3],
            }
            if isinstance(regime_hint, dict)
            else {"status": "missing"}
        ),
        "market_breadth_crosscheck": market_breadth_crosscheck,
        "stable_env_shadow_summary": stable_env_shadow_summary,
        "structure_intent_research_summary": _build_structure_intent_research_summary(
            structure_intent_report if isinstance(structure_intent_report, dict) else None
        ),
        "theme_structure_brief": _build_theme_structure_brief(theme_structure_research_readout),
        "distribution_t_track_formal_pre_review": build_distribution_t_track_formal_pre_review_summary(
            distribution_t_track_formal_pre_review
        ),
        "active_experience_warnings": _build_active_experience_warnings(
            review_memory, as_of_date=resolved_as_of
        ),
        "formal_position_sizing_evidence": _as_dict(diagnostics.get("position_sizing")),
        "formal_exit_policy_evidence": _as_dict(diagnostics.get("exit_policy")),
        "team_gate_context": team_gate_context if isinstance(team_gate_context, dict) else {"status": "missing"},
        "held_quality_for_team_gate_shadow": held_quality_for_team_gate_shadow,
        "risk_boundary": {
            "trade_gate": diagnostics.get("trade_gate") if isinstance(diagnostics.get("trade_gate"), dict) else {},
            "executable_orders": diagnostics.get("executable_orders") if isinstance(diagnostics.get("executable_orders"), dict) else {},
            "team_account_exposure": diagnostics.get("team_account_exposure") if isinstance(diagnostics.get("team_account_exposure"), dict) else {},
        },
    }
    if write:
        _safe_write_json(out_last, out)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{resolved_as_of}__{stamp}.json", out)
    return out


__all__ = ["generate_trading_plan_briefing_report"]
