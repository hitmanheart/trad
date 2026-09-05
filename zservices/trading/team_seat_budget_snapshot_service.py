"""
文件路径：zservices/trading/team_seat_budget_snapshot_service.py
文件名：team_seat_budget_snapshot_service.py
文件职责：Phase B v1 团队席位管理器最小预算快照服务；负责输出 facts-only 的团队席位预算快照并落盘，并基于总账户聚合暴露事实补充硬约束原因，禁止直接改写 canonical signals/orders。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zinfra.utils.process_lock import ProcessLock, ProcessLockBusy, acquire_process_lock

JsonDict = dict[str, object]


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
    research_root = _resolve_research_output_root(account_config)
    if research_root is None:
        return TeamSeatBudgetPaths.default()
    return TeamSeatBudgetPaths(base_dir=research_root / "reports" / "team_seat_budget")


def _resolve_research_output_root(account_config: object | None) -> Path | None:
    """Resolve an explicitly bound research output root; formal configs use the default root."""
    if not isinstance(account_config, Mapping):
        return None
    if not _is_isolated_research_account(account_config):
        source = str(account_config.get("source") or "").strip().replace("\\", "/")
        if source.startswith("ssot(") and source.endswith(")"):
            source = source[5:-1].strip()
        if source.strip("/").lower() in {"runtime_data/accounting", "app/runtime_data/accounting"}:
            return None
        if source:
            raise RuntimeError("unclassified_account_requires_explicit_team_snapshot_paths")
        return None
    research_root = str(account_config.get("research_root") or "").strip()
    if not research_root:
        raise RuntimeError("research_account_requires_explicit_team_snapshot_root")
    return Path(research_root)


def _resolve_replay_root_from_account_config(account_config: object | None) -> Path | None:
    """Legacy source parser retained only for read-only compatibility tests."""
    if not isinstance(account_config, Mapping):
        return None
    source = str(account_config.get("source") or "").strip().replace("\\", "/")
    if source.startswith("ssot(") and source.endswith(")"):
        source = source[5:-1].strip()
    normalized = source.strip("/").lower()
    account_marker = "/ai_trading/runtime/accounts/"
    if account_marker in f"/{normalized}/":
        account_root = Path(source)
        if account_root.name not in {"A", "R", "F"} or account_root.parent.name != "accounts":
            raise RuntimeError("research_account_root_invalid")
        return account_root
    marker = "/ai_trading/runtime/replay/runs/"
    if marker not in f"/{normalized}/":
        source_path = Path(source)
        if source_path.name == "account_snapshot_history":
            return source_path.parent
        if source_path.name == "research_accounting":
            return source_path
        if source.startswith("isolated_account_snapshot_root(") and source.endswith(")"):
            inner = Path(source[len("isolated_account_snapshot_root(") : -1].strip())
            if inner.name == "account_snapshot_history":
                return inner.parent
        return None
    account_root = Path(source)
    if account_root.name not in {"A", "R", "F"} or account_root.parent.name != "accounts":
        raise RuntimeError("research_replay_account_root_invalid")
    replay_root = account_root.parent.parent
    if replay_root.name == "" or replay_root == account_root:
        raise RuntimeError("research_replay_root_invalid")
    return replay_root


def _is_isolated_research_account(account_config: object | None) -> bool:
    if not isinstance(account_config, Mapping):
        return False
    # An explicit research output root is itself an isolation boundary.  Do
    # not require callers to also repeat research_only/identity flags: older
    # replay builders may provide only this root.
    if str(account_config.get("research_root") or "").strip():
        return True
    identity = account_config.get("research_account_identity")
    if isinstance(identity, Mapping) and identity:
        return True
    if bool(account_config.get("research_only")):
        return True
    source = str(account_config.get("source") or "").strip().replace("\\", "/").lower()
    if not source:
        return False
    unwrapped = source[5:-1].strip() if source.startswith("ssot(") and source.endswith(")") else source
    if not unwrapped.rstrip("/").endswith("/runtime_data/accounting") and unwrapped.strip("/") != "runtime_data/accounting":
        return True
    return any(
        marker in source
        for marker in ("research", "replay", "runs", "temp", "tmp", "experiments", "shadow_runs")
    )


def _assert_research_output_paths_are_isolated(
    *, account_config: object | None, paths: TeamSeatBudgetPaths
) -> None:
    """Never allow a research account to write the formal runtime snapshot path."""
    if not _is_isolated_research_account(account_config):
        return
    try:
        formal_runtime = TeamSeatBudgetPaths.default().base_dir.resolve(strict=False)
        output_base = paths.base_dir.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise RuntimeError("research_team_seat_budget_path_unresolvable") from exc
    if output_base == formal_runtime:
        raise RuntimeError("research_account_requires_isolated_team_seat_budget_paths")
    if formal_runtime in output_base.parents:
        raise RuntimeError("research_account_formal_team_seat_budget_path_forbidden")


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def _read_json_dict(path: Path | None) -> JsonDict | None:
    if path is None:
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return None
    return _as_dict(raw) if isinstance(raw, Mapping) else None


def _snapshot_as_of_date(payload: Mapping[str, object] | None) -> date | None:
    if not isinstance(payload, Mapping):
        return None
    value = str(payload.get("as_of_date") or "").strip()
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _should_update_last(*, last_path: Path, candidate: Mapping[str, object]) -> bool:
    """Keep the latest pointer monotonic while preserving every history row."""
    candidate_day = _snapshot_as_of_date(candidate)
    if candidate_day is None:
        return False
    current_day = _snapshot_as_of_date(_read_json_dict(last_path))
    return current_day is None or candidate_day >= current_day


def _acquire_snapshot_write_lock(last_path: Path) -> ProcessLock:
    """Serialize last/history writes for this snapshot root across workers."""
    lock_path = last_path.with_name(f"{last_path.name}.lock")
    try:
        return acquire_process_lock(path=str(lock_path), timeout_seconds=5.0)
    except ProcessLockBusy as exc:
        raise RuntimeError("team_seat_budget_snapshot_write_busy") from exc


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _dict_at(row: object, key: str) -> JsonDict:
    if not isinstance(row, Mapping):
        return {}
    return _as_dict(row.get(key))


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _to_float(value: object, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return float(default)
        return float(str(value).strip())
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _try_float(value: object) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(str(value).strip())
    except (TypeError, ValueError, OverflowError):
        return None


def _to_int(value: object, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return int(default)
        return int(str(value).strip())
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_account_seats(account_config: object) -> JsonDict:
    if not isinstance(account_config, Mapping):
        return {}
    return _dict_at(account_config, "seats")


def _load_offline_eval_performance_evidence(
    *,
    trader_types: list[str] | None,
    report_path: str | None = None,
    horizons: tuple[int, ...] = (25,),
) -> tuple[JsonDict, str | None]:
    target_path = Path(str(report_path or "").strip())
    if not str(report_path or "").strip():
        return {
            "status": "missing",
            "reason": "current_fair25d_report_not_supplied",
            "window_end": None,
            "generated_at": None,
            "by_trader": {},
            "horizons_requested": [int(h) for h in horizons],
        }, None
    payload = _read_json_dict(target_path)
    if not isinstance(payload, Mapping):
        return {
            "status": "missing",
            "reason": "offline_eval_missing",
            "window_end": None,
            "generated_at": None,
            "by_trader": {},
            "horizons_requested": [int(h) for h in horizons],
        }, str(target_path.as_posix())

    results = _dict_at(payload, "results")
    by_trader: JsonDict = {}
    for trader in [str(x) for x in (trader_types or []) if str(x)]:
        horizons_out: JsonDict = {}
        available: list[int] = []
        for horizon in horizons:
            item = results.get(f"{trader}__{int(horizon)}")
            if not isinstance(item, Mapping):
                continue
            if int(horizon) == 25:
                effective_gate = _dict_at(item, "effective_25d_evidence")
                effective_status = str(effective_gate.get("status") or "").strip().lower()
                if (
                    effective_status != "ok"
                    or _try_float(effective_gate.get("days_with_valid_decision")) is None
                    or _try_float(effective_gate.get("valid_decision_ratio")) is None
                ):
                    continue
            cand = _dict_at(item, "candidate")
            metrics = _dict_at(cand, "metrics")
            baselines = _dict_at(item, "baselines")
            eq_blk = _dict_at(baselines, "equal_weight")
            eq_metrics = _dict_at(eq_blk, "metrics")
            if not bool(metrics.get("success")):
                continue
            row: JsonDict = {
                "total_return": metrics.get("total_return"),
                "max_drawdown": metrics.get("max_drawdown"),
                "sharpe_ratio": metrics.get("sharpe_ratio"),
                "trade_count": metrics.get("trade_count"),
                "effective_25d_evidence_status": effective_status if int(horizon) == 25 else "not_applicable",
            }
            if int(horizon) == 25:
                row["days_with_valid_decision"] = effective_gate.get("days_with_valid_decision")
                row["valid_decision_ratio"] = effective_gate.get("valid_decision_ratio")
            metric_total_return = _try_float(metrics.get("total_return"))
            equal_weight_total_return = _try_float(eq_metrics.get("total_return"))
            if metric_total_return is not None and equal_weight_total_return is not None:
                try:
                    row["delta_vs_equal_weight"] = round(
                        float(metric_total_return) - float(equal_weight_total_return),
                        10,
                    )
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


def _normalize_weight_map(raw: object, *, seat_ids: list[str]) -> dict[str, float]:
    weights: dict[str, float] = {}
    raw_dict = _as_dict(raw)
    for seat_id in seat_ids:
        weights[str(seat_id)] = max(0.0, _to_float(raw_dict.get(str(seat_id)), 0.0))
    total = float(sum(weights.values()))
    if total <= 0.0:
        n = max(1, len(seat_ids))
        return {str(seat_id): 1.0 / float(n) for seat_id in seat_ids}
    return {str(seat_id): float(value) / total for seat_id, value in weights.items()}


def _build_fixed_equal_seat_weights(
    *,
    cfg: object,
    seat_ids: list[str],
    as_of_date: str,
) -> tuple[dict[str, float], JsonDict]:
    equal = _normalize_weight_map({}, seat_ids=seat_ids)
    if str(getattr(cfg, "evaluation_seat_allocation_mode", "production") or "production") == "equal_seat":
        return equal, {
            "mode_effective": "equal",
            "status": "ok",
            "reason": "research_fair25d_fixed_equal_seat",
            "evaluation_seat_allocation_mode": "equal_seat",
            "weights_equal": dict(equal),
            "weights_candidate": dict(equal),
            "weights_source": "research_equal_seat",
            "facts_only": True,
        }
    return equal, {
        "mode_effective": "equal",
        "status": "ok",
        "reason": "production_fixed_equal_seat",
        "as_of_date": str(as_of_date),
        "weights_equal": dict(equal),
        "weights_candidate": dict(equal),
        "weights_source": "production_equal_seat",
        "production_budget_version": "production_equal_seat_budget_v1",
        "facts_only": True,
    }


def _collect_signal_facts(
    signals_list: Sequence[Mapping[str, object]] | None,
) -> tuple[dict[str, list[str]], dict[str, list[str]], list[str], list[str]]:
    owner_symbols_by_seat: dict[str, list[str]] = {}
    shared_symbols_by_seat: dict[str, list[str]] = {}
    owners_present: list[str] = []
    shared_symbols_all: list[str] = []
    for row in signals_list or []:
        if not isinstance(row, Mapping):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        owner = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
        supporting = _as_list(row.get("supporting_traders"))
        if owner in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
            owner_symbols_by_seat.setdefault(owner, []).append(symbol)
            owners_present.append(owner)
        if supporting:
            shared_symbols_all.append(symbol)
            for seat_id in supporting:
                seat = str(seat_id or "").strip()
                if seat in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
                    shared_symbols_by_seat.setdefault(seat, []).append(symbol)
    return (
        {k: sorted(list(dict.fromkeys(v))) for k, v in owner_symbols_by_seat.items()},
        {k: sorted(list(dict.fromkeys(v))) for k, v in shared_symbols_by_seat.items()},
        sorted(list(dict.fromkeys(owners_present))),
        sorted(list(dict.fromkeys(shared_symbols_all))),
    )


def _extract_crowded_symbols(
    account_exposure: Mapping[str, object] | None,
) -> tuple[set[str], dict[str, list[str]], dict[str, list[str]]]:
    crowded_symbols: set[str] = set()
    industry_symbols: dict[str, list[str]] = {}
    theme_symbols: dict[str, list[str]] = {}
    if not isinstance(account_exposure, Mapping):
        return crowded_symbols, industry_symbols, theme_symbols

    same_symbol = _dict_at(account_exposure, "same_symbol")
    crowded_symbols |= {str(x) for x in _as_list(same_symbol.get("multi_seat_symbols")) if str(x)}
    crowded_symbols |= {str(x) for x in _as_list(same_symbol.get("shared_signal_symbols")) if str(x)}

    industry_exposure = _dict_at(account_exposure, "industry_exposure")
    industry_index = _dict_at(industry_exposure, "symbol_index")
    crowded_industries = {str(x) for x in _as_list(industry_exposure.get("crowded")) if str(x)}
    for symbol, industries in industry_index.items():
        vals = [str(x) for x in (industries if isinstance(industries, list) else [industries]) if str(x)]
        hit = [x for x in vals if x in crowded_industries]
        if hit:
            industry_symbols[str(symbol)] = hit

    theme_exposure = _dict_at(account_exposure, "theme_exposure")
    theme_index = _dict_at(theme_exposure, "symbol_index")
    crowded_themes = {str(x) for x in _as_list(theme_exposure.get("crowded")) if str(x)}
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
    signals_list: Sequence[Mapping[str, object]] | None,
    account_config: object | None,
    cfg: object,
    risk_hard_limits: Mapping[str, object] | None = None,
    account_exposure: Mapping[str, object] | None = None,
    offline_eval_report_path: str | None = None,
) -> JsonDict:
    account_seats = _load_account_seats(account_config)
    owner_symbols_by_seat, shared_symbols_by_seat, owners_present, shared_symbols_all = _collect_signal_facts(signals_list)
    crowded_symbols, crowded_industry_symbols, crowded_theme_symbols = _extract_crowded_symbols(account_exposure)
    account_exposure_row = _as_dict(account_exposure)

    named_ledger_seats = [str(k) for k in account_seats if str(k) in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES]
    named_traders = [str(x) for x in (trader_types or []) if str(x) in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES]
    seat_ids = sorted(list(dict.fromkeys(named_traders + named_ledger_seats + owners_present + list(shared_symbols_by_seat.keys()))))

    total_value = None
    available_cash = None
    account_source = None
    if isinstance(account_config, Mapping):
        account_source = str(account_config.get("source") or "").strip() or None
        try:
            total_value = _try_float(account_config.get("total_value"))
        except (TypeError, ValueError, OverflowError):
            total_value = None
        try:
            available_cash = _try_float(account_config.get("available_cash"))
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
    equal_nav_target_ratio = float(total_gross_budget) / float(seat_count) if seat_count > 0 else 0.0
    weights_by_seat, weights_diag = _build_fixed_equal_seat_weights(
        cfg=cfg,
        seat_ids=list(seat_ids),
        as_of_date=str(as_of_date),
    )
    nav_target_ratio_by_seat = {
        str(seat_id): float(total_gross_budget) * float(weights_by_seat.get(str(seat_id), 0.0))
        for seat_id in seat_ids
    }
    per_seat_gross_cap_by_seat = {
        str(seat_id): float(
            min(
                float(nav_target_ratio_by_seat.get(str(seat_id), 0.0)),
                max_position_size * float(max_orders),
            )
        )
        for seat_id in seat_ids
    }

    risk_hard_limits_row = _as_dict(risk_hard_limits)
    hard_limits_status = str(risk_hard_limits_row.get("status") or "").strip().lower()
    raw_trade_permissions = _dict_at(risk_hard_limits_row, "trade_permissions")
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

    seat_summary = _dict_at(account_config, "seat_ownership_summary")
    legacy_unassigned_symbols = [str(x) for x in _as_list(seat_summary.get("legacy_unassigned_symbols")) if str(x)]
    legacy_unassigned_ledger_present = False

    performance_report_path = str(offline_eval_report_path or "").strip() or None
    weights_payload_meta = _dict_at(weights_diag, "payload_meta")
    weights_source_meta = _dict_at(weights_payload_meta, "source_meta")
    if str(weights_payload_meta.get("evidence_source") or "") == "research_current_incumbents_fair25d":
        research_report_path = str(
            weights_source_meta.get("offline_eval_report_path")
            or weights_payload_meta.get("report_path")
            or ""
        ).strip()
        if research_report_path:
            performance_report_path = research_report_path

    performance_evidence, offline_eval_report_path = _load_offline_eval_performance_evidence(
        trader_types=list(seat_ids),
        report_path=performance_report_path,
    )

    equal_seat_evaluation = (
        str(getattr(cfg, "evaluation_seat_allocation_mode", "production") or "production")
        == "equal_seat"
    )
    position_market_value_by_seat: dict[str, float] = {}
    position_market_value_ready_by_seat: dict[str, bool] = {}
    exposure_headroom_by_seat: dict[str, float] = {}
    cash_allocation_by_seat: dict[str, float] = {}
    shared_deployable_cash = 0.0
    total_reserved_cash = 0.0
    for seat_id in seat_ids:
        seat_row = _dict_at(account_seats, str(seat_id))
        positions = _dict_at(seat_row, "positions")
        if not equal_seat_evaluation:
            total_reserved_cash += max(0.0, _to_float(seat_row.get("reserved_cash"), 0.0))
        position_market_value = 0.0
        market_value_ready = True
        for position_row in positions.values():
            position = _as_dict(position_row)
            value = _try_float(position.get("market_value"))
            if value is None or value < 0.0:
                market_value_ready = False
                break
            position_market_value += float(value)
        position_market_value_by_seat[str(seat_id)] = float(position_market_value)
        position_market_value_ready_by_seat[str(seat_id)] = bool(market_value_ready)
        if not equal_seat_evaluation:
            gross_cap_value = (
                float(total_value * per_seat_gross_cap_by_seat.get(str(seat_id), 0.0))
                if total_value is not None and market_value_ready
                else 0.0
            )
            exposure_headroom_by_seat[str(seat_id)] = float(
                max(0.0, gross_cap_value - position_market_value)
            )

    if not equal_seat_evaluation:
        shared_deployable_cash = max(
            0.0,
            float(available_cash or 0.0) - float(total_reserved_cash),
        )
        total_headroom = float(sum(exposure_headroom_by_seat.values()))
        for seat_id in seat_ids:
            headroom = float(exposure_headroom_by_seat.get(str(seat_id), 0.0))
            if total_headroom <= 0.0 or shared_deployable_cash <= 0.0:
                allocation = 0.0
            elif shared_deployable_cash >= total_headroom:
                allocation = headroom
            else:
                allocation = shared_deployable_cash * headroom / total_headroom
            cash_allocation_by_seat[str(seat_id)] = float(min(headroom, max(0.0, allocation)))

    seats_out: JsonDict = {}
    status_reason_counts: dict[str, int] = {}
    constraint_reason_counts: dict[str, int] = {}
    for seat_id in seat_ids:
        seat_row = _dict_at(account_seats, str(seat_id))
        positions = _dict_at(seat_row, "positions")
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
        seat_nav_target_ratio = float(nav_target_ratio_by_seat.get(str(seat_id), equal_nav_target_ratio))
        per_seat_gross_cap = float(per_seat_gross_cap_by_seat.get(str(seat_id), 0.0))
        max_new_risk = float(per_seat_gross_cap if (owned_symbols or shared_only_team_opportunity) else 0.0)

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

        current_cash = _to_float(seat_row.get("cash"), 0.0) if seat_row else 0.0
        current_reserved_cash = _to_float(seat_row.get("reserved_cash"), 0.0) if seat_row else 0.0
        current_deployable_cash = _to_float(seat_row.get("deployable_cash"), 0.0) if seat_row else 0.0
        seat_budget_value: float | None
        market_value_ready = bool(
            position_market_value_ready_by_seat.get(str(seat_id), False)
        )
        position_market_value = float(
            position_market_value_by_seat.get(str(seat_id), 0.0)
        )
        if equal_seat_evaluation:
            seat_budget_value = (
                float(max(0.0, current_cash + current_reserved_cash + position_market_value))
                if seat_row and market_value_ready
                else None
            )
        else:
            seat_budget_value = (
                float(total_value * seat_nav_target_ratio) if total_value is not None else None
            )
        if equal_seat_evaluation:
            if not market_value_ready:
                status = "limited" if status != "frozen" else status
                constraints.append("position_market_value_missing")
            research_gross_cap_value = (
                float(seat_budget_value * total_gross_budget)
                if seat_budget_value is not None and market_value_ready
                else 0.0
            )
            research_headroom = max(
                0.0,
                research_gross_cap_value - position_market_value,
            )
            deployable_cash_limit_value = min(
                max(0.0, current_deployable_cash),
                research_headroom,
            )
            if status == "frozen":
                deployable_cash_limit_value = 0.0
            max_new_risk = (
                float(deployable_cash_limit_value)
                if market_value_ready
                and status != "frozen"
                and (owned_symbols or shared_only_team_opportunity)
                else 0.0
            )
            exposure_headroom_by_seat[str(seat_id)] = float(research_headroom)
        else:
            if not market_value_ready:
                status = "limited" if status != "frozen" else status
                constraints.append("position_market_value_missing")
            allocated_cash = float(cash_allocation_by_seat.get(str(seat_id), 0.0))
            deployable_cash_limit_value = 0.0 if status == "frozen" else allocated_cash
            max_new_risk = (
                allocated_cash
                if market_value_ready
                and status != "frozen"
                and (owned_symbols or shared_only_team_opportunity)
                else 0.0
            )

        seat_perf = _dict_at(performance_evidence, "by_trader").get(str(seat_id))
        status_reason = str(constraints[0] if constraints else "equal_weight_hard_limits")
        status_reason_counts[status_reason] = int(status_reason_counts.get(status_reason, 0) or 0) + 1
        for reason in list(dict.fromkeys(constraints)):
            constraint_reason_counts[str(reason)] = int(constraint_reason_counts.get(str(reason), 0) or 0) + 1
        seats_out[str(seat_id)] = {
            "status": str(status),
            "status_reason": status_reason,
            "nav_target_ratio": float(seat_nav_target_ratio),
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
            "current_position_market_value": (
                None
                if not position_market_value_ready_by_seat.get(str(seat_id), False)
                else float(position_market_value_by_seat.get(str(seat_id), 0.0))
            ),
            "position_market_value_status": (
                "ok"
                if position_market_value_ready_by_seat.get(str(seat_id), False)
                else "missing_price"
            ),
            "gross_exposure_headroom_value": (
                float(exposure_headroom_by_seat.get(str(seat_id), 0.0))
            ),
            "constraints_applied": list(dict.fromkeys(constraints)),
            "performance_evidence": _as_dict(seat_perf)
            if isinstance(seat_perf, Mapping)
            else {"status": "missing", "available_horizons": [], "horizons": {}},
        }

    top_constraint_reasons = sorted(
        ({"reason": str(k), "seat_count": int(v)} for k, v in constraint_reason_counts.items()),
        key=lambda item: (-_to_int(item.get("seat_count"), 0), str(item.get("reason") or "")),
    )[:5]
    evidence_source_summary = {
        "account_snapshot": {
            "status": "ok" if account_seats else "missing",
            "path": str(_dict_at(account_config, "account_snapshot").get("path") or "") or None,
            "seat_count": int(len(named_ledger_seats)),
        },
        "account_exposure": {
            "status": str(account_exposure_row.get("status") or "missing"),
            "version": str(account_exposure_row.get("exposure_version") or "") or None,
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
        "frozen_seat_count": int(len([1 for row in seats_out.values() if isinstance(row, Mapping) and str(row.get("status") or "") == "frozen"])),
        "limited_seat_count": int(len([1 for row in seats_out.values() if isinstance(row, Mapping) and str(row.get("status") or "") == "limited"])),
        "active_seat_count": int(len([1 for row in seats_out.values() if isinstance(row, Mapping) and str(row.get("status") or "") == "active"])),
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
        "mode": (
            "research_equal_seat_budget_v1"
            if equal_seat_evaluation
            else "production_equal_seat_budget_v1"
        ),
        "as_of_date": str(as_of_date),
        "generated_at": _utc_now_iso(),
        "inputs": {
            "trader_types": list(named_traders),
            "owners_present": list(owners_present),
            "signal_count": int(len(signals_list or [])),
            "account_source": account_source,
            "account_snapshot_path": str(_dict_at(account_config, "account_snapshot").get("path") or "") or None,
            "total_value": float(total_value) if total_value is not None else None,
            "available_cash": float(available_cash) if available_cash is not None else None,
            "shared_deployable_cash": float(shared_deployable_cash)
            if not equal_seat_evaluation
            else None,
            "account_exposure_version": str(account_exposure_row.get("exposure_version") or "") or None,
            "offline_eval_report_path": str(offline_eval_report_path or "") or None,
            "performance_evidence_window_end": performance_evidence.get("window_end"),
            "performance_evidence_generated_at": performance_evidence.get("generated_at"),
        },
        "global_budget": {
            "total_gross_budget_ratio": float(total_gross_budget),
            "base_nav_target_ratio_per_seat": float(equal_nav_target_ratio),
            "per_seat_gross_exposure_cap": float(max(per_seat_gross_cap_by_seat.values()) if per_seat_gross_cap_by_seat else 0.0),
            "nav_target_ratio_by_seat": dict(nav_target_ratio_by_seat),
            "per_seat_gross_exposure_cap_by_seat": dict(per_seat_gross_cap_by_seat),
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
        "arbitration_weights": dict(weights_diag),
        "evidence_source_summary": evidence_source_summary,
        "change_reason_summary": change_reason_summary,
        "seats": seats_out,
    }
    return snapshot


def build_and_persist_team_seat_budget_snapshot(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    signals_list: Sequence[Mapping[str, object]] | None,
    account_config: object | None,
    cfg: object,
    risk_hard_limits: Mapping[str, object] | None = None,
    account_exposure: Mapping[str, object] | None = None,
    paths: TeamSeatBudgetPaths | None = None,
    offline_eval_report_path: str | None = None,
) -> JsonDict:
    budget_paths = paths or _resolve_paths_from_account_config(account_config)
    _assert_research_output_paths_are_isolated(
        account_config=account_config, paths=budget_paths
    )
    resolved_offline_eval_report_path = str(offline_eval_report_path or "").strip() or None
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
    lock = _acquire_snapshot_write_lock(budget_paths.last_path)
    try:
        if _should_update_last(last_path=budget_paths.last_path, candidate=out):
            _write_json_atomic(budget_paths.last_path, out)
        _write_json_atomic(budget_paths.history_path(as_of_date=str(as_of_date)), out)
    finally:
        lock.release()
    return out


__all__ = [
    "TeamSeatBudgetPaths",
    "build_team_seat_budget_snapshot",
    "build_and_persist_team_seat_budget_snapshot",
]
