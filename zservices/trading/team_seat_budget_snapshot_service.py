"""
文件路径：zservices/trading/team_seat_budget_snapshot_service.py
文件名：team_seat_budget_snapshot_service.py
文件职责：Phase B v1 团队席位管理器最小预算快照服务；负责输出 facts-only 的团队席位预算快照并落盘，并基于总账户聚合暴露事实补充硬约束原因，禁止直接改写 canonical signals/orders。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.accounting.seat_ledger_service import LEGACY_UNASSIGNED_SEAT


@dataclass(frozen=True)
class TeamSeatBudgetPaths:
    base_dir: Path

    @staticmethod
    def default() -> TeamSeatBudgetPaths:
        return TeamSeatBudgetPaths(base_dir=Path("runtime_data"))

    @property
    def last_path(self) -> Path:
        return self.base_dir / "team_seat_budget_last.json"

    @property
    def history_dir(self) -> Path:
        return self.base_dir / "team_seat_budget_history"

    def history_path(self, *, as_of_date: str) -> Path:
        return self.history_dir / f"{as_of_date}_team_seat_budget.json"


def _resolve_paths_from_account_config(account_config: object | None) -> TeamSeatBudgetPaths:
    if not isinstance(account_config, dict):
        return TeamSeatBudgetPaths.default()
    seat_ledger_meta = account_config.get("seat_ledger") if isinstance(account_config.get("seat_ledger"), dict) else {}
    raw_path = str(seat_ledger_meta.get("path") or "").strip()
    if not raw_path:
        return TeamSeatBudgetPaths.default()
    try:
        seat_ledger_path = Path(raw_path)
    except (TypeError, ValueError, OSError):
        return TeamSeatBudgetPaths.default()

    normalized_parts = {str(part).replace("\\", "/") for part in seat_ledger_path.parts}
    if "runtime_data" in normalized_parts and "accounting" in normalized_parts:
        return TeamSeatBudgetPaths.default()

    parent = seat_ledger_path.parent
    if parent.name == "seat_ledger_history":
        return TeamSeatBudgetPaths(base_dir=parent.parent)
    return TeamSeatBudgetPaths(base_dir=parent)


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def _read_json_dict(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return None
    return dict(raw) if isinstance(raw, dict) else None


def _to_float(value: object, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_seat_ledger(account_config: object) -> tuple[dict[str, Any], str | None]:
    if not isinstance(account_config, dict):
        return {}, None
    seat_ledger_meta = account_config.get("seat_ledger") if isinstance(account_config.get("seat_ledger"), dict) else {}
    seat_ledger_path_raw = str(seat_ledger_meta.get("path") or "").strip()
    if not seat_ledger_path_raw:
        return {}, None
    payload = _read_json_dict(Path(seat_ledger_path_raw))
    return (dict(payload) if isinstance(payload, dict) else {}), seat_ledger_path_raw


def _load_offline_eval_performance_evidence(
    *,
    trader_types: list[str] | None,
    report_path: str | None = None,
    horizons: tuple[int, ...] = (5, 20, 60, 120),
) -> tuple[dict[str, Any], str | None]:
    target_path = Path(str(report_path or "").strip() or "runtime_data/trading_plan_offline_eval_last.json")
    payload = _read_json_dict(target_path)
    if not isinstance(payload, dict):
        return {
            "status": "missing",
            "reason": "offline_eval_missing",
            "window_end": None,
            "generated_at": None,
            "by_trader": {},
            "horizons_requested": [int(h) for h in horizons],
        }, str(target_path.as_posix())

    results = payload.get("results") if isinstance(payload.get("results"), dict) else {}
    by_trader: dict[str, Any] = {}
    for trader in [str(x) for x in (trader_types or []) if str(x)]:
        horizons_out: dict[str, Any] = {}
        available: list[int] = []
        for horizon in horizons:
            item = results.get(f"{trader}__{int(horizon)}") if isinstance(results, dict) else None
            if not isinstance(item, dict):
                continue
            cand = item.get("candidate") if isinstance(item.get("candidate"), dict) else {}
            metrics = cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {}
            eq_blk = (item.get("baselines") if isinstance(item.get("baselines"), dict) else {}).get("equal_weight")
            eq_metrics = eq_blk.get("metrics") if isinstance(eq_blk, dict) and isinstance(eq_blk.get("metrics"), dict) else {}
            if not bool(metrics.get("success")):
                continue
            row: dict[str, Any] = {
                "total_return": metrics.get("total_return"),
                "max_drawdown": metrics.get("max_drawdown"),
                "sharpe_ratio": metrics.get("sharpe_ratio"),
                "trade_count": metrics.get("trade_count"),
            }
            try:
                if metrics.get("total_return") is not None and eq_metrics.get("total_return") is not None:
                    row["delta_vs_equal_weight"] = round(float(metrics.get("total_return")) - float(eq_metrics.get("total_return")), 10)
            except (TypeError, ValueError, OverflowError):
                pass
            horizons_out[str(horizon)] = row
            available.append(int(horizon))
        by_trader[trader] = {
            "status": "ok" if horizons_out else "missing",
            "available_horizons": available,
            "horizons": horizons_out,
        }

    return {
        "status": "ok",
        "reason": "offline_eval_loaded",
        "window_end": payload.get("window_end"),
        "generated_at": payload.get("generated_at"),
        "by_trader": by_trader,
        "horizons_requested": [int(h) for h in horizons],
    }, str(target_path.as_posix())


def _collect_signal_facts(signals_list: list[dict[str, Any]] | None) -> tuple[dict[str, list[str]], dict[str, list[str]], list[str], list[str]]:
    owner_symbols_by_seat: dict[str, list[str]] = {}
    shared_symbols_by_seat: dict[str, list[str]] = {}
    owners_present: list[str] = []
    shared_symbols_all: list[str] = []
    for row in signals_list or []:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        owner = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
        supporting = row.get("supporting_traders") if isinstance(row.get("supporting_traders"), list) else []
        if owner and owner != LEGACY_UNASSIGNED_SEAT:
            owner_symbols_by_seat.setdefault(owner, []).append(symbol)
            owners_present.append(owner)
        if supporting:
            shared_symbols_all.append(symbol)
            for seat_id in supporting:
                seat = str(seat_id or "").strip()
                if seat and seat != LEGACY_UNASSIGNED_SEAT:
                    shared_symbols_by_seat.setdefault(seat, []).append(symbol)
    return (
        {k: sorted(list(dict.fromkeys(v))) for k, v in owner_symbols_by_seat.items()},
        {k: sorted(list(dict.fromkeys(v))) for k, v in shared_symbols_by_seat.items()},
        sorted(list(dict.fromkeys(owners_present))),
        sorted(list(dict.fromkeys(shared_symbols_all))),
    )


def _extract_crowded_symbols(account_exposure: dict[str, Any] | None) -> tuple[set[str], dict[str, list[str]], dict[str, list[str]]]:
    crowded_symbols: set[str] = set()
    industry_symbols: dict[str, list[str]] = {}
    theme_symbols: dict[str, list[str]] = {}
    if not isinstance(account_exposure, dict):
        return crowded_symbols, industry_symbols, theme_symbols

    same_symbol = account_exposure.get("same_symbol") if isinstance(account_exposure.get("same_symbol"), dict) else {}
    crowded_symbols |= {str(x) for x in (same_symbol.get("multi_seat_symbols") or []) if str(x)}
    crowded_symbols |= {str(x) for x in (same_symbol.get("shared_signal_symbols") or []) if str(x)}

    industry_exposure = account_exposure.get("industry_exposure") if isinstance(account_exposure.get("industry_exposure"), dict) else {}
    industry_index = industry_exposure.get("symbol_index") if isinstance(industry_exposure.get("symbol_index"), dict) else {}
    crowded_industries = {str(x) for x in (industry_exposure.get("crowded") or []) if str(x)}
    for symbol, industries in industry_index.items():
        vals = [str(x) for x in (industries if isinstance(industries, list) else [industries]) if str(x)]
        hit = [x for x in vals if x in crowded_industries]
        if hit:
            industry_symbols[str(symbol)] = hit

    theme_exposure = account_exposure.get("theme_exposure") if isinstance(account_exposure.get("theme_exposure"), dict) else {}
    theme_index = theme_exposure.get("symbol_index") if isinstance(theme_exposure.get("symbol_index"), dict) else {}
    crowded_themes = {str(x) for x in (theme_exposure.get("crowded") or []) if str(x)}
    for symbol, themes in theme_index.items():
        vals = [str(x) for x in (themes if isinstance(themes, list) else [themes]) if str(x)]
        hit = [x for x in vals if x in crowded_themes]
        if hit:
            theme_symbols[str(symbol)] = hit

    return crowded_symbols, industry_symbols, theme_symbols


def _has_team_shared_signal_without_owned_symbols(
    *,
    seat_id: str,
    owned_symbols: list[str] | None,
    shared_symbols: list[str] | None,
) -> bool:
    owned = [str(x) for x in (owned_symbols or []) if str(x)]
    shared = [str(x) for x in (shared_symbols or []) if str(x)]
    if not str(seat_id).strip():
        return False
    if owned:
        return False
    return bool(shared)


def build_team_seat_budget_snapshot(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    signals_list: list[dict[str, Any]] | None,
    account_config: object | None,
    cfg: object,
    risk_hard_limits: dict[str, Any] | None = None,
    account_exposure: dict[str, Any] | None = None,
    offline_eval_report_path: str | None = None,
) -> dict[str, Any]:
    seat_ledger, seat_ledger_path = _load_seat_ledger(account_config)
    owner_symbols_by_seat, shared_symbols_by_seat, owners_present, shared_symbols_all = _collect_signal_facts(signals_list)
    crowded_symbols, crowded_industry_symbols, crowded_theme_symbols = _extract_crowded_symbols(account_exposure)

    ledger_seats = seat_ledger.get("seats") if isinstance(seat_ledger.get("seats"), dict) else {}
    named_ledger_seats = [str(k) for k in ledger_seats.keys() if str(k) and str(k) != LEGACY_UNASSIGNED_SEAT]
    named_traders = [str(x) for x in (trader_types or []) if str(x) and str(x) != LEGACY_UNASSIGNED_SEAT]
    seat_ids = sorted(list(dict.fromkeys(named_traders + named_ledger_seats + owners_present + list(shared_symbols_by_seat.keys()))))

    total_value = None
    available_cash = None
    account_source = None
    if isinstance(account_config, dict):
        account_source = str(account_config.get("source") or "").strip() or None
        try:
            total_value = float(account_config.get("total_value")) if account_config.get("total_value") is not None else None
        except (TypeError, ValueError, OverflowError):
            total_value = None
        try:
            available_cash = float(account_config.get("available_cash")) if account_config.get("available_cash") is not None else None
        except (TypeError, ValueError, OverflowError):
            available_cash = None

    try:
        total_gross_budget = min(
            max(0.0, float(getattr(cfg, "target_gross_exposure", 1.0) or 0.0)),
            max(0.0, float(getattr(cfg, "exposure_cap", 1.0) or 0.0)),
        )
    except (TypeError, ValueError, OverflowError):
        total_gross_budget = 0.0
    try:
        max_orders = max(1, int(getattr(cfg, "max_orders_per_trader", 1) or 1))
    except (TypeError, ValueError, OverflowError):
        max_orders = 1
    try:
        max_position_size = max(0.0, float(getattr(cfg, "max_position_size", 0.0) or 0.0))
    except (TypeError, ValueError, OverflowError):
        max_position_size = 0.0

    seat_count = max(1, len(seat_ids))
    base_nav_target_ratio = float(total_gross_budget) / float(seat_count) if seat_count > 0 else 0.0
    per_seat_gross_cap = float(min(base_nav_target_ratio, max_position_size * float(max_orders)))

    hard_limits_status = str((risk_hard_limits or {}).get("status") or "").strip().lower()
    raw_trade_permissions = (
        risk_hard_limits.get("trade_permissions")
        if isinstance(risk_hard_limits, dict) and isinstance(risk_hard_limits.get("trade_permissions"), dict)
        else {}
    )
    allow_new_buy = raw_trade_permissions.get("allow_new_buy")
    permission_mode = str(raw_trade_permissions.get("permission_mode") or "").strip().lower()
    if allow_new_buy is None:
        allow_new_buy = hard_limits_status in {"", "ok", "risk_capped"}
    if not permission_mode:
        if hard_limits_status == "":
            permission_mode = "normal"
        elif hard_limits_status == "risk_blocked":
            permission_mode = "sell_only"
        elif hard_limits_status == "risk_capped":
            permission_mode = "capped_reentry"
        elif hard_limits_status == "ok":
            permission_mode = "normal"
        else:
            permission_mode = "halted"
    global_risk_blocked = not bool(allow_new_buy)

    legacy_unassigned_symbols = []
    seat_summary = account_config.get("seat_ownership_summary") if isinstance(account_config, dict) and isinstance(account_config.get("seat_ownership_summary"), dict) else {}
    if isinstance(seat_summary, dict):
        legacy_unassigned_symbols = [str(x) for x in (seat_summary.get("legacy_unassigned_symbols") or []) if str(x)]
    legacy_unassigned_ledger_present = bool(
        isinstance(ledger_seats.get(LEGACY_UNASSIGNED_SEAT), dict)
        and (
            _to_float((ledger_seats.get(LEGACY_UNASSIGNED_SEAT) or {}).get("cash"), 0.0) > 0.0
            or _to_float((ledger_seats.get(LEGACY_UNASSIGNED_SEAT) or {}).get("deployable_cash"), 0.0) > 0.0
            or bool((ledger_seats.get(LEGACY_UNASSIGNED_SEAT) or {}).get("positions") or {})
        )
    )

    performance_evidence, offline_eval_report_path = _load_offline_eval_performance_evidence(
        trader_types=list(seat_ids),
        report_path=offline_eval_report_path,
    )

    seats_out: dict[str, Any] = {}
    status_reason_counts: dict[str, int] = {}
    constraint_reason_counts: dict[str, int] = {}
    for seat_id in seat_ids:
        seat_row = ledger_seats.get(str(seat_id)) if isinstance(ledger_seats.get(str(seat_id)), dict) else {}
        positions = seat_row.get("positions") if isinstance(seat_row.get("positions"), dict) else {}
        current_position_symbols = [str(x) for x in positions.keys() if str(x)]
        owned_symbols = owner_symbols_by_seat.get(str(seat_id), [])
        shared_symbols = shared_symbols_by_seat.get(str(seat_id), [])
        shared_only_team_opportunity = _has_team_shared_signal_without_owned_symbols(
            seat_id=str(seat_id),
            owned_symbols=owned_symbols,
            shared_symbols=shared_symbols,
        )

        constraints: list[str] = []
        status = "active" if owned_symbols else "limited"
        max_new_risk = float(
            per_seat_gross_cap if (owned_symbols or shared_only_team_opportunity) else 0.0
        )

        if global_risk_blocked:
            status = "frozen"
            max_new_risk = 0.0
            constraints.append("global_risk_blocked")
        if legacy_unassigned_symbols:
            constraints.append("legacy_unassigned_present")
        if shared_symbols:
            constraints.append("shared_symbol_crowding")
        if not owned_symbols:
            constraints.append("no_owned_signals_today")
        if shared_only_team_opportunity:
            constraints.append("shared_only_team_opportunity")
        if positions and not owned_symbols:
            constraints.append("holdings_without_new_signal")

        seat_symbol_union = sorted(list(dict.fromkeys(list(owned_symbols) + list(current_position_symbols))))
        if any(str(sym) in crowded_symbols for sym in seat_symbol_union):
            constraints.append("same_symbol_multi_seat_crowding")
        if any(str(sym) in crowded_industry_symbols for sym in seat_symbol_union):
            constraints.append("industry_crowding")
        if any(str(sym) in crowded_theme_symbols for sym in seat_symbol_union):
            constraints.append("theme_crowding")

        seat_budget_value = float(total_value * base_nav_target_ratio) if total_value is not None else None
        deployable_cash_limit_value = 0.0 if status == "frozen" else (seat_budget_value if seat_budget_value is not None else None)
        current_cash = _to_float(seat_row.get("cash"), 0.0) if seat_row else 0.0
        current_reserved_cash = _to_float(seat_row.get("reserved_cash"), 0.0) if seat_row else 0.0
        current_deployable_cash = _to_float(seat_row.get("deployable_cash"), 0.0) if seat_row else 0.0

        seat_perf = (performance_evidence.get("by_trader") if isinstance(performance_evidence.get("by_trader"), dict) else {}).get(str(seat_id))
        status_reason = str(constraints[0] if constraints else "equal_weight_hard_limits")
        status_reason_counts[status_reason] = int(status_reason_counts.get(status_reason, 0) or 0) + 1
        for reason in list(dict.fromkeys(constraints)):
            constraint_reason_counts[str(reason)] = int(constraint_reason_counts.get(str(reason), 0) or 0) + 1
        seats_out[str(seat_id)] = {
            "status": str(status),
            "status_reason": status_reason,
            "nav_target_ratio": float(base_nav_target_ratio),
            "max_gross_exposure": float(per_seat_gross_cap),
            "max_new_risk_this_cycle": float(max_new_risk),
            "reserved_cash_cap_value": float(seat_budget_value) if seat_budget_value is not None else None,
            "deployable_cash_limit_value": float(deployable_cash_limit_value) if deployable_cash_limit_value is not None else None,
            "owned_signal_count": int(len(owned_symbols)),
            "owned_signals_preview": list(owned_symbols[:10]),
            "shared_signal_count": int(len(shared_symbols)),
            "shared_signals_preview": list(shared_symbols[:10]),
            "current_position_count": int(len(list(positions.keys()))),
            "current_position_symbols": [str(x) for x in list(positions.keys())[:10]],
            "seat_cash": float(current_cash),
            "reserved_cash": float(current_reserved_cash),
            "deployable_cash": float(current_deployable_cash),
            "constraints_applied": list(dict.fromkeys(constraints)),
            "performance_evidence": dict(seat_perf) if isinstance(seat_perf, dict) else {"status": "missing", "available_horizons": [], "horizons": {}},
        }

    top_constraint_reasons = sorted(
        ({"reason": str(k), "seat_count": int(v)} for k, v in constraint_reason_counts.items()),
        key=lambda item: (-int(item.get("seat_count") or 0), str(item.get("reason") or "")),
    )[:5]
    evidence_source_summary = {
        "seat_ledger": {
            "status": "ok" if seat_ledger_path else "missing",
            "path": str(seat_ledger_path or "") or None,
            "seat_count": int(len(named_ledger_seats)),
        },
        "account_exposure": {
            "status": str((account_exposure or {}).get("status") or "missing"),
            "version": str((account_exposure or {}).get("exposure_version") or "") or None,
        },
        "performance_evidence": {
            "status": str(performance_evidence.get("status") or "missing"),
            "window_end": performance_evidence.get("window_end"),
            "generated_at": performance_evidence.get("generated_at"),
            "report_path": str(offline_eval_report_path or "") or None,
        },
        "risk_hard_limits": {
            "status": str(hard_limits_status or "unknown"),
            "global_risk_blocked": bool(global_risk_blocked),
            "allow_new_buy": bool(allow_new_buy),
            "permission_mode": permission_mode or "unknown",
        },
    }
    change_reason_summary = {
        "frozen_seat_count": int(len([1 for row in seats_out.values() if isinstance(row, dict) and str(row.get("status") or "") == "frozen"])),
        "limited_seat_count": int(len([1 for row in seats_out.values() if isinstance(row, dict) and str(row.get("status") or "") == "limited"])),
        "active_seat_count": int(len([1 for row in seats_out.values() if isinstance(row, dict) and str(row.get("status") or "") == "active"])),
        "status_reason_counts": dict(status_reason_counts),
        "top_constraint_reasons": top_constraint_reasons,
        "legacy_unassigned_present": bool(legacy_unassigned_symbols) or bool(legacy_unassigned_ledger_present),
        "same_symbol_multi_seat_count": int(len(crowded_symbols)),
        "crowded_industry_symbol_count": int(len(crowded_industry_symbols)),
        "crowded_theme_symbol_count": int(len(crowded_theme_symbols)),
    }

    snapshot = {
        "schema_version": 1,
        "budget_version": "team_seat_budget_v1",
        "facts_only": True,
        "status": "success" if seat_ids else "skipped",
        "reason": "ok" if seat_ids else "no_named_seats",
        "apply_mode_requested": "preview",
        "apply_mode_effective": "preview",
        "mode": "equal_weight_hard_limits_v1",
        "as_of_date": str(as_of_date),
        "generated_at": _utc_now_iso(),
        "inputs": {
            "trader_types": list(named_traders),
            "owners_present": list(owners_present),
            "signal_count": int(len(signals_list or [])),
            "account_source": account_source,
            "seat_ledger_path": seat_ledger_path,
            "total_value": float(total_value) if total_value is not None else None,
            "available_cash": float(available_cash) if available_cash is not None else None,
            "account_exposure_version": str((account_exposure or {}).get("exposure_version") or "") or None,
            "offline_eval_report_path": str(offline_eval_report_path or "") or None,
            "performance_evidence_window_end": performance_evidence.get("window_end"),
            "performance_evidence_generated_at": performance_evidence.get("generated_at"),
        },
        "global_budget": {
            "total_gross_budget_ratio": float(total_gross_budget),
            "base_nav_target_ratio_per_seat": float(base_nav_target_ratio),
            "per_seat_gross_exposure_cap": float(per_seat_gross_cap),
            "active_named_seat_count": int(len(seat_ids)),
            "shared_symbol_count": int(len(shared_symbols_all)),
            "shared_symbols_preview": list(shared_symbols_all[:10]),
            "legacy_unassigned_symbol_count": int(len(legacy_unassigned_symbols)),
            "legacy_unassigned_symbols_preview": list(legacy_unassigned_symbols[:10]),
            "risk_hard_limits_status": str(hard_limits_status or "unknown"),
            "same_symbol_multi_seat_count": int(len(crowded_symbols)),
            "crowded_industry_symbol_count": int(len(crowded_industry_symbols)),
            "crowded_theme_symbol_count": int(len(crowded_theme_symbols)),
        },
        "performance_evidence": dict(performance_evidence),
        "evidence_source_summary": evidence_source_summary,
        "change_reason_summary": change_reason_summary,
        "seats": seats_out,
    }
    return snapshot


def build_and_persist_team_seat_budget_snapshot(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    signals_list: list[dict[str, Any]] | None,
    account_config: object | None,
    cfg: object,
    risk_hard_limits: dict[str, Any] | None = None,
    account_exposure: dict[str, Any] | None = None,
    paths: TeamSeatBudgetPaths | None = None,
    offline_eval_report_path: str | None = None,
) -> dict[str, Any]:
    budget_paths = paths or _resolve_paths_from_account_config(account_config)
    resolved_offline_eval_report_path = str(offline_eval_report_path or "").strip() or str((budget_paths.base_dir / "trading_plan_offline_eval_last.json").as_posix())
    out = build_team_seat_budget_snapshot(
        as_of_date=str(as_of_date),
        trader_types=list(trader_types) if isinstance(trader_types, list) else None,
        signals_list=list(signals_list) if isinstance(signals_list, list) else None,
        account_config=account_config,
        cfg=cfg,
        risk_hard_limits=dict(risk_hard_limits or {}),
        account_exposure=dict(account_exposure or {}),
        offline_eval_report_path=resolved_offline_eval_report_path,
    )
    out = dict(out)
    out["artifacts"] = {
        "last_path": str(budget_paths.last_path.as_posix()),
        "history_path": str(budget_paths.history_path(as_of_date=str(as_of_date)).as_posix()),
    }
    _write_json_atomic(budget_paths.last_path, out)
    _write_json_atomic(budget_paths.history_path(as_of_date=str(as_of_date)), out)
    return out


__all__ = [
    "TeamSeatBudgetPaths",
    "build_team_seat_budget_snapshot",
    "build_and_persist_team_seat_budget_snapshot",
]
