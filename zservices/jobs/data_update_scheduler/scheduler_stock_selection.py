from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from share.utils.runtime_parse_utils import _TRADER_CANONICAL

from .context_utils import dedup_keep_order, find_completed_task_metadata
from .snapshot_utils import get_runtime_dir, write_json
from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType

if TYPE_CHECKING:
    pass


def _normalize_trader_types(metadata: dict[str, Any]) -> tuple[list[str], str]:
    trader_types: list[str] | None = metadata.get("trader_types")
    if trader_types:
        normalized = [str(t).lower() for t in trader_types if str(t).strip()]
    else:
        normalized = [str(metadata.get("trader_type", "stable")).lower()]
    primary = "stable" if "stable" in normalized else normalized[0]
    return normalized, primary


def _should_refresh_canonical_latest(
    *,
    requested_trader_types: list[str] | tuple[str, ...] | None,
    produced_by_trader: dict[str, Any] | None,
) -> tuple[bool, dict[str, Any]]:
    canonical = {str(x).lower() for x in _TRADER_CANONICAL}
    requested = {str(x).lower() for x in (requested_trader_types or []) if str(x).strip()}
    produced = {
        str(k).lower()
        for k, v in (produced_by_trader or {}).items()
        if str(k).strip() and v is not None
    }
    requested_complete = canonical.issubset(requested)
    produced_complete = canonical.issubset(produced)
    allow = bool(requested_complete and produced_complete)
    return allow, {
        "canonical_traders": sorted(canonical),
        "requested_trader_types": sorted(requested),
        "produced_trader_types": sorted(produced),
        "requested_complete": requested_complete,
        "produced_complete": produced_complete,
        "latest_update_allowed": allow,
    }


def _build_partial_snapshot_suffix(
    *,
    requested_trader_types: list[str] | tuple[str, ...] | None,
    trace_id: str | None,
) -> str:
    trader_part = "_".join(
        sorted({str(x).lower() for x in (requested_trader_types or []) if str(x).strip()})
    ) or "unknown"
    raw_trace = str(trace_id or "run")
    safe_trace = "".join(ch if ch.isalnum() else "_" for ch in raw_trace).strip("_") or "run"
    return f"partial_{trader_part}__{safe_trace}"


def _resolve_effective_as_of_date_for_local_market_data(
    *,
    requested_as_of_date: str,
    universe_sample: list[str],
    data_manager: Any,
    trace_id: str,
    logger: Any,
) -> tuple[str, dict[str, Any]]:
    """Resolve an effective as_of_date that actually exists in local SSOT.

    Background:
    - Daily workflow tasks were historically stamped with `date.today()` as_of_date.
    - Local SSOT snapshots (daily_basic / OHLCV) may lag (e.g. intraday run).
    - If we pass a date that has no local rows, `load_equity_market_data` returns
      empty/None and selection degenerates to empty.

    Contract:
    - Never fabricate dates.
    - Prefer <= requested date.
    - Make the resolution observable via returned diagnostics.
    """
    req = str(requested_as_of_date or "").strip()
    diagnostics: dict[str, Any] = {"requested_as_of_date": req}
    if not req:
        return req, diagnostics

    def _iso_to_yyyymmdd(s: str) -> int | None:
        t = s.replace("-", "").strip()
        if len(t) >= 8 and t[:8].isdigit():
            try:
                return int(t[:8])
            except Exception:
                return None
        return None

    def _yyyymmdd_to_iso(n: int) -> str:
        s = f"{n:08d}"
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"

    req_ymd = _iso_to_yyyymmdd(req)
    candidates: list[str] = [req]

    # Prefer dates that exist in local daily_basic snapshots as the authoritative
    # source of "latest close date" for selection (SSOT).
    if req_ymd is not None:
        daily_dir = (
            Path("trad_data")
            / "unified"
            / "raw"
            / "stock"
            / "fundamental"
            / "daily"
        )
        if daily_dir.exists():
            available: list[int] = []
            for p in daily_dir.glob("*_fundamental.csv"):
                name = p.name
                if len(name) < 8 or not name[:8].isdigit():
                    continue
                ymd = int(name[:8])
                if ymd <= req_ymd:
                    available.append(ymd)
            available = sorted(set(available), reverse=True)
            for ymd in available:
                iso = _yyyymmdd_to_iso(ymd)
                if iso != req:
                    candidates.append(iso)
        else:
            diagnostics["daily_basic_dir_missing"] = True

    def _market_data_non_empty(market_data: Any) -> bool:
        try:
            import pandas as pd  # local import to avoid module import side-effects
        except Exception:
            pd = None  # type: ignore[assignment]

        if pd is not None and isinstance(market_data, pd.DataFrame):
            return bool(not market_data.empty)
        if isinstance(market_data, dict):
            for v in market_data.values():
                if pd is not None and isinstance(v, pd.DataFrame) and not v.empty:
                    return True
                # tolerate duck-typing if pandas is not importable (should not happen)
                if hasattr(v, "empty") and hasattr(v, "columns"):
                    try:
                        if not bool(v.empty):
                            return True
                    except Exception:
                        continue
        return False

    # Verify candidates against local market_data availability.
    sample = [str(s) for s in (universe_sample or []) if str(s).strip()][:3]
    if not sample:
        diagnostics["universe_sample_empty"] = True
        return req, diagnostics

    checked: list[str] = []
    for cand in candidates[:10]:
        checked.append(cand)
        try:
            md = data_manager.load_equity_market_data(as_of_date=str(cand), universe=sample)
        except Exception as exc:  # pragma: no cover
            logger.warning("[%s] as_of_date=%s load_equity_market_data failed: %s", trace_id, cand, exc)
            continue
        if _market_data_non_empty(md):
            eff = str(cand)
            diagnostics["effective_as_of_date"] = eff
            diagnostics["candidates_checked"] = checked
            if eff != req:
                diagnostics["resolution"] = "fallback_to_local_ssot_date"
            else:
                diagnostics["resolution"] = "requested_date_ok"
            return eff, diagnostics

    # If we couldn't validate any candidate, keep requested and let downstream
    # error paths surface the issue (fail-fast, not silent).
    diagnostics["effective_as_of_date"] = req
    diagnostics["candidates_checked"] = checked
    diagnostics["resolution"] = "unresolved_keep_requested"
    return req, diagnostics


def _extract_ranked_symbols_from_completed_tasks(
    completed_tasks: dict[Any, Any],
    workflow_id: str,
) -> list[str]:
    candidate_symbols: list[str] = []
    meta = find_completed_task_metadata(
        completed_tasks,
        workflow_id=workflow_id,
        task_type=DataUpdateTaskType.FUNDAMENTAL_ANALYSIS,
    )
    if not meta:
        return candidate_symbols

    summary = meta.get("fundamental_summary", {}) or {}
    ranked = summary.get("ranked_symbols") or []
    for item in ranked:
        sym = (item or {}).get("symbol")
        if sym:
            candidate_symbols.append(str(sym))
    return candidate_symbols


def _build_market_data_universe(
    default_universe: list[str],
    candidate_universe_by_trader: dict[str, list[str]] | None,
    challenger_candidate_universe_by_trader: dict[str, list[str]] | None,
) -> list[str]:
    if not candidate_universe_by_trader:
        return default_universe

    ordered = ["stable", "trend", "opportunistic", "explorer"]
    all_syms: list[str] = []
    for key in ordered:
        all_syms.extend(candidate_universe_by_trader.get(key) or [])
    for key in sorted([x for x in candidate_universe_by_trader.keys() if x not in ordered]):
        all_syms.extend(candidate_universe_by_trader.get(key) or [])

    if challenger_candidate_universe_by_trader:
        for key in ordered:
            all_syms.extend(challenger_candidate_universe_by_trader.get(key) or [])
        for key in sorted(
            [x for x in challenger_candidate_universe_by_trader.keys() if x not in ordered]
        ):
            all_syms.extend(challenger_candidate_universe_by_trader.get(key) or [])

    dedup = dedup_keep_order(all_syms)
    return dedup or default_universe


def _resolve_top_k(
    trader_type: str,
    max_by_trader: Any,
    default_top_k: int,
) -> int:
    top_k = default_top_k
    if isinstance(max_by_trader, dict) and trader_type in max_by_trader:
        try:
            top_k = int(max_by_trader[trader_type])
        except Exception:  # pragma: no cover
            top_k = default_top_k
    return max(0, top_k)


@dataclass(frozen=True)
class CandidateGenerationOutputs:
    universe_by_trader: dict[str, list[str]] | None = None
    result: dict[str, Any] | None = None
    version_id: str | None = None

    challenger_universe_by_trader: dict[str, list[str]] | None = None
    challenger_result: dict[str, Any] | None = None
    challenger_version_id: str | None = None


def _normalize_max_candidates_by_trader(metadata: dict[str, Any]) -> dict[str, int]:
    max_candidates_by_trader = metadata.get("max_candidates_by_trader")
    if not isinstance(max_candidates_by_trader, dict):
        max_candidates_by_trader = {}

    default_max = int(metadata.get("max_candidate_symbols", 200) or 200)
    normalized: dict[str, int] = {
        str(k).lower(): int(v) for k, v in max_candidates_by_trader.items()
    }
    normalized.setdefault("stable", default_max)
    normalized.setdefault("trend", default_max)
    normalized.setdefault("opportunistic", default_max)
    normalized.setdefault("explorer", default_max)
    return normalized


def _compute_requested_top_k_by_trader(
    *,
    trader_types: list[str],
    metadata: dict[str, Any],
) -> dict[str, int]:
    """
    Resolve per-trader selection quota (`top_k`) from task metadata.

    Business semantics:
    - `top_k` is a selection quota target (upper bound), not a guarantee.
    - Explorer has a backward-compatible default (60) when not explicitly configured.
    """

    max_by_trader_raw = metadata.get("max_selections_by_trader") or {}
    max_by_trader: dict[str, Any] = {}
    if isinstance(max_by_trader_raw, dict):
        # normalize key casing for consistent lookups
        max_by_trader = {str(k).lower(): v for k, v in max_by_trader_raw.items()}

    default_top_k = int(metadata.get("max_selections", 20) or 20)
    res: dict[str, int] = {}
    for tt in trader_types:
        res[str(tt).lower()] = _resolve_top_k(
            str(tt).lower(),
            max_by_trader=max_by_trader,
            default_top_k=default_top_k,
        )
    return res


def _adjust_max_candidates_by_trader_for_top_k(
    *,
    max_candidates_by_trader: dict[str, int],
    requested_top_k_by_trader: dict[str, int],
    buffer_multiplier: int = 3,
    cap: int = 1200,
) -> tuple[dict[str, int], dict[str, Any]]:
    """
    Contract guardrail (facts-only):
    Ensure per-trader candidate limits are not obviously smaller than the selection quota.

    - We *do not* fabricate symbols; we only widen the pre-converged candidate pool request.
    - We keep an upper cap to avoid loading/scanning too much in a single run.
    """

    before = {str(k).lower(): int(v) for k, v in (max_candidates_by_trader or {}).items()}
    after = dict(before)

    changes: dict[str, Any] = {}
    for tt, top_k in (requested_top_k_by_trader or {}).items():
        t = str(tt).lower()
        k = int(top_k or 0)
        if k <= 0:
            continue
        min_required = int(max(k, k * int(buffer_multiplier)))
        min_required = int(min(int(cap), int(min_required)))
        cur = int(after.get(t, 0) or 0)
        if cur < min_required:
            after[t] = int(min_required)
            changes[t] = {
                "before": int(cur),
                "after": int(min_required),
                "top_k": int(k),
                "buffer_multiplier": int(buffer_multiplier),
                "cap": int(cap),
            }

    diag: dict[str, Any] = {
        "facts_only": True,
        "source": "zservices.jobs.data_update_scheduler.scheduler_stock_selection",
        "buffer_multiplier": int(buffer_multiplier),
        "cap": int(cap),
        "max_candidates_by_trader_before": before,
        "max_candidates_by_trader_after": after,
        "changes": changes,
        "status": "changed" if changes else "ok",
    }
    return after, diag


def _persist_candidate_generation_snapshots(
    *,
    runtime_dir: Path,
    as_of_date: str,
    version_id: str | None,
    candidate_generation_result: Any,
    write_candidate_generation_snapshot: Any,
    write_root_latest: bool = True,
    history_suffix: str | None = None,
) -> None:
    root_snapshot_path = runtime_dir / "candidate_symbols_by_trader.json"
    if write_root_latest:
        root_snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        write_candidate_generation_snapshot(candidate_generation_result, str(root_snapshot_path))

    history_dir = runtime_dir / "candidate_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    history_filename = f"{as_of_date}_candidate_symbols_by_trader.json"
    if history_suffix:
        history_filename = f"{as_of_date}_candidate_symbols_by_trader__{history_suffix}.json"
    dated = history_dir / history_filename
    write_candidate_generation_snapshot(candidate_generation_result, str(dated))
    if version_id:
        versioned_filename = f"{as_of_date}_candidate_symbols_by_trader__{version_id}.json"
        if history_suffix:
            versioned_filename = (
                f"{as_of_date}_candidate_symbols_by_trader__{history_suffix}__{version_id}.json"
            )
        versioned = history_dir / versioned_filename
        write_candidate_generation_snapshot(candidate_generation_result, str(versioned))


def _persist_candidate_generation_shadow_snapshots(
    *,
    runtime_dir: Path,
    as_of_date: str,
    version_id: str,
    challenger_result: Any,
    write_candidate_generation_snapshot: Any,
) -> None:
    shadow_dir = runtime_dir / "candidate_shadow"
    shadow_dir.mkdir(parents=True, exist_ok=True)
    shadow_path = shadow_dir / "candidate_symbols_by_trader.json"
    write_candidate_generation_snapshot(challenger_result, str(shadow_path))

    history_dir = runtime_dir / "candidate_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    dated_shadow = (
        history_dir / f"{as_of_date}_candidate_symbols_by_trader__shadow_{version_id}.json"
    )
    write_candidate_generation_snapshot(challenger_result, str(dated_shadow))


def _try_run_candidate_generation(
    *,
    scheduler: Any,
    task: DataUpdateTask,
    trace_id: str,
    logger: Any,
    as_of_date: str,
    universe: list[str],
    normalized_trader_types: list[str],
    generate_candidates_by_trader: Any,
    write_candidate_generation_snapshot: Any,
    get_candidate_generation_config_registry: Any,
    load_effective_candidate_generation_config: Any,
) -> CandidateGenerationOutputs:
    try:
        from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
        from trad_data.stock_pool_factory import StockPoolManagerFactory

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager(config_manager=None)
        if not spm.is_initialized:
            spm.initialize()
        stock_pool = spm.get_stock_pool()

        env_tag = task.metadata.get("stock_selector_env_tag") or "global"
        cg_registry = get_candidate_generation_config_registry(bootstrap=True)
        cg_registry.ensure_bootstrap_defaults(env_tag=str(env_tag))
        cg_cfg, cg_version_id = load_effective_candidate_generation_config({}, env_tag=str(env_tag))
        version_id = str(cg_version_id) if cg_version_id else None
        if cg_version_id:
            cg_cfg = dict(cg_cfg)
            cg_cfg["config_version_id"] = cg_version_id

        max_candidates_by_trader = _normalize_max_candidates_by_trader(task.metadata)

        requested_top_k_by_trader = _compute_requested_top_k_by_trader(
            trader_types=normalized_trader_types,
            metadata=task.metadata,
        )
        max_candidates_by_trader, contract_diag = _adjust_max_candidates_by_trader_for_top_k(
            max_candidates_by_trader=max_candidates_by_trader,
            requested_top_k_by_trader=requested_top_k_by_trader,
        )
        contract_checks = task.metadata.get("stock_selection_contract_checks")
        if not isinstance(contract_checks, dict):
            contract_checks = {}
        contract_checks["candidate_generation_limits"] = contract_diag
        task.metadata["stock_selection_contract_checks"] = contract_checks
        if contract_diag.get("status") == "changed":
            for tt, ch in (contract_diag.get("changes") or {}).items():
                logger.warning(
                    "[%s] contract: raised max_candidates_by_trader[%s] %s -> %s (top_k=%s, buffer=%s, cap=%s)",
                    trace_id,
                    str(tt),
                    ch.get("before"),
                    ch.get("after"),
                    ch.get("top_k"),
                    ch.get("buffer_multiplier"),
                    ch.get("cap"),
                )

        cg_req = CandidateGenerationRequest(
            as_of_date=as_of_date,
            universe_symbols=universe,
            trader_types=normalized_trader_types,
            max_candidates_by_trader=max_candidates_by_trader,
            market_env=None,
            trace_id=trace_id,
        )
        cg_res = generate_candidates_by_trader(cg_req, stock_pool=stock_pool, config=cg_cfg)
        universe_by_trader = cg_res.candidate_symbols_by_trader
        result = cg_res.to_dict()

        runtime_dir = get_runtime_dir(scheduler.config.history_dir)
        if universe_by_trader:
            write_root_latest, latest_policy = _should_refresh_canonical_latest(
                requested_trader_types=normalized_trader_types,
                produced_by_trader=universe_by_trader,
            )
            history_suffix = None
            if not write_root_latest:
                history_suffix = _build_partial_snapshot_suffix(
                    requested_trader_types=normalized_trader_types,
                    trace_id=trace_id,
                )
            latest_policy["history_suffix"] = str(history_suffix or "")
            task.metadata["candidate_generation_latest_policy"] = latest_policy
            _persist_candidate_generation_snapshots(
                runtime_dir=runtime_dir,
                as_of_date=as_of_date,
                version_id=version_id,
                candidate_generation_result=cg_res,
                write_candidate_generation_snapshot=write_candidate_generation_snapshot,
                write_root_latest=write_root_latest,
                history_suffix=history_suffix,
            )

        challenger_universe_by_trader = None
        challenger_result = None
        challenger_version_id = None

        challenger = cg_registry.get_challenger(str(env_tag))
        if challenger and isinstance(challenger.get("config"), dict):
            challenger_cfg = dict(challenger["config"])
            challenger_version_id = str(challenger.get("version_id"))
            challenger_cfg["config_version_id"] = challenger_version_id
            challenger_req = CandidateGenerationRequest(
                as_of_date=as_of_date,
                universe_symbols=universe,
                trader_types=normalized_trader_types,
                max_candidates_by_trader=max_candidates_by_trader,
                market_env=None,
                trace_id=trace_id,
            )
            challenger_res = generate_candidates_by_trader(
                challenger_req,
                stock_pool=stock_pool,
                config=challenger_cfg,
            )
            challenger_universe_by_trader = challenger_res.candidate_symbols_by_trader
            challenger_result = challenger_res.to_dict()
            if challenger_universe_by_trader and challenger_version_id:
                _persist_candidate_generation_shadow_snapshots(
                    runtime_dir=runtime_dir,
                    as_of_date=as_of_date,
                    version_id=challenger_version_id,
                    challenger_result=challenger_res,
                    write_candidate_generation_snapshot=write_candidate_generation_snapshot,
                )

        return CandidateGenerationOutputs(
            universe_by_trader=universe_by_trader,
            result=result,
            version_id=version_id,
            challenger_universe_by_trader=challenger_universe_by_trader,
            challenger_result=challenger_result,
            challenger_version_id=challenger_version_id,
        )
    except Exception as exc:  # pragma: no cover - 观测增强兜底
        logger.warning(
            "[%s] CandidateGeneration 失败，将回退到原有候选预收敛逻辑: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        return CandidateGenerationOutputs()


def _run_selection_for_traders(
    *,
    normalized_trader_types: list[str],
    primary_trader_type: str,
    universe: list[str],
    universe_source: str,
    candidate_universe_by_trader: dict[str, list[str]] | None,
    challenger_candidate_universe_by_trader: dict[str, list[str]] | None,
    selector: Any,
    build_stock_selection_request: Any,
    run_stock_selection: Any,
    as_of_date: str,
    risk_profile: str,
    trace_id: str,
    market_data: Any,
    max_by_trader: Any,
    default_top_k: int,
    tradable_symbols: set[str] | None = None,
    execution_short_history_calendar_lookback_days: int | None = None,
    enable_execution_short_history_filter: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    by_trader: dict[str, Any] = {}
    shadow_by_trader: dict[str, Any] = {}

    # Execution candidate filter (facts-only): exclude newly listed / short-history symbols early,
    # so they never enter the plan generation chain.
    history_gate_enabled = bool(enable_execution_short_history_filter) and bool(
        execution_short_history_calendar_lookback_days
    )
    history_gate_days = int(execution_short_history_calendar_lookback_days or 0)

    for tt in normalized_trader_types:
        tt_universe = universe
        tt_universe_source = universe_source
        if candidate_universe_by_trader and candidate_universe_by_trader.get(tt):
            tt_universe = candidate_universe_by_trader[tt]
            tt_universe_source = "candidate_generation"
        raw_universe_size = int(len(tt_universe))
        excluded_not_tradable = 0
        if tradable_symbols is not None and tt_universe:
            filtered = [s for s in tt_universe if str(s) in tradable_symbols]
            excluded_not_tradable = int(raw_universe_size - len(filtered))
            tt_universe = filtered
        top_k = _resolve_top_k(tt, max_by_trader=max_by_trader, default_top_k=default_top_k)

        history_gate_diag_universe: dict[str, Any] | None = None
        excluded_short_history_universe = 0
        # Only apply universe-level filtering when the list is bounded (avoid scanning the whole stock pool).
        if history_gate_enabled and tt_universe and len(tt_universe) <= 1200:
            from zservices.preflight.local_data_coverage_service import (
                classify_symbols_by_local_stock_daily_history_window,
            )

            history_gate_diag_universe = classify_symbols_by_local_stock_daily_history_window(
                symbols=[str(s) for s in tt_universe if str(s)],
                window_end=str(as_of_date),
                calendar_lookback_days=int(history_gate_days),
            )
            excluded = set(
                str(x)
                for x in (history_gate_diag_universe.get("excluded_symbols") or [])
                if str(x)
            )
            if excluded:
                before = int(len(tt_universe))
                tt_universe = [s for s in tt_universe if str(s) not in excluded]
                excluded_short_history_universe = int(before - len(tt_universe))

        request = build_stock_selection_request(
            trader_type=tt,
            as_of_date=as_of_date,
            risk_profile=risk_profile,
            market_context=None,
            symbol_config=None,
            universe=tt_universe,
            trace_id=trace_id,
        )
        result = run_stock_selection(selector, request, market_data)

        ranked_symbols = list(getattr(result, "selected_symbols", None) or [])
        ranked_scores = list(getattr(result, "scores", None) or [])

        fill_target = int(top_k)
        fill_multiplier = 3
        fill_max_scan = 1200
        fill_scanned = min(
            len(ranked_symbols),
            max(fill_target, int(fill_target * fill_multiplier)),
        )
        fill_iterations = 0

        selected: list[str] = []
        scores: list[float] = []
        diag = result.diagnostics if isinstance(getattr(result, "diagnostics", None), dict) else {}
        mode = diag.get("mode")
        selection_mode = str(mode) if isinstance(mode, str) and mode else "unknown"

        # Final enforcement: even if universe-level filter was skipped, never allow short-history symbols
        # into the execution snapshot. If filtering would shrink selection_count, fill from deeper ranks.
        history_gate_diag_selected: dict[str, Any] | None = None
        excluded_short_history_selected = 0
        excluded2: set[str] = set()

        if history_gate_enabled and ranked_symbols:
            from zservices.preflight.local_data_coverage_service import (
                classify_symbols_by_local_stock_daily_history_window,
            )

            while True:
                fill_iterations += 1

                candidate_symbols = [str(s) for s in ranked_symbols[:fill_scanned] if str(s)]
                candidate_scores = (
                    ranked_scores[: len(candidate_symbols)] if ranked_scores else []
                )

                history_gate_diag_selected = classify_symbols_by_local_stock_daily_history_window(
                    symbols=candidate_symbols,
                    window_end=str(as_of_date),
                    calendar_lookback_days=int(history_gate_days),
                )
                excluded2 = set(
                    str(x)
                    for x in (history_gate_diag_selected.get("excluded_symbols") or [])
                    if str(x)
                )

                kept_syms: list[str] = []
                kept_scores: list[float] = []
                if excluded2:
                    for i, sym in enumerate(candidate_symbols):
                        if sym in excluded2:
                            continue
                        kept_syms.append(sym)
                        if candidate_scores and i < len(candidate_scores):
                            kept_scores.append(float(candidate_scores[i]))
                else:
                    kept_syms = candidate_symbols
                    if candidate_scores:
                        kept_scores = [
                            float(x) for x in candidate_scores[: len(kept_syms)]
                        ]

                if fill_target <= 0:
                    selected, scores = [], []
                    break

                if len(kept_syms) >= fill_target:
                    selected = kept_syms[:fill_target]
                    scores = kept_scores[:fill_target] if kept_scores else []
                    break

                # Not enough kept symbols: expand scan window (bounded), then retry.
                cap = min(len(ranked_symbols), int(fill_max_scan))
                if fill_scanned >= cap:
                    selected = kept_syms
                    scores = kept_scores if kept_scores else []
                    break
                fill_scanned = min(
                    cap, max(int(fill_scanned * 2), int(fill_target))
                )

            # Backward-friendly: count how many in the initial top_k were replaced due to short-history.
            excluded_short_history_selected = int(
                sum(1 for s in ranked_symbols[:fill_target] if str(s) in excluded2)
            )
        else:
            selected = [str(s) for s in ranked_symbols[:fill_target] if str(s)]
            if ranked_scores:
                scores = [float(x) for x in ranked_scores[: len(selected)]]

        by_trader[tt] = {
            "trader_type": tt,
            "universe_size": len(tt_universe),
            "universe_size_raw": raw_universe_size,
            "universe_excluded_not_tradable": int(excluded_not_tradable),
            "universe_excluded_short_history": int(excluded_short_history_universe),
            "universe_source": tt_universe_source,
            "selection_count": len(selected),
            "selected_symbols": selected,
            "scores": scores,
            "used_moe": bool(result.used_moe),
            "selection_mode": selection_mode,
            "diagnostics": diag,
            "execution_history_gate": {
                "enabled": bool(history_gate_enabled),
                "calendar_lookback_days": int(history_gate_days) if history_gate_enabled else 0,
                "fill_target_top_k": int(fill_target),
                "fill_multiplier": int(fill_multiplier),
                "fill_scanned": int(fill_scanned),
                "fill_max_scan": int(fill_max_scan),
                "fill_iterations": int(fill_iterations),
                "fill_status": "full"
                if fill_target > 0 and len(selected) >= fill_target
                else "shortfall",
                "universe": history_gate_diag_universe
                if isinstance(history_gate_diag_universe, dict)
                else None,
                "selected": history_gate_diag_selected
                if isinstance(history_gate_diag_selected, dict)
                else None,
                "selected_excluded_short_history": int(excluded_short_history_selected),
            },
            "trace_id": result.trace_id,
        }

        if challenger_candidate_universe_by_trader and challenger_candidate_universe_by_trader.get(
            tt
        ):
            shadow_universe = challenger_candidate_universe_by_trader.get(tt) or []
            shadow_raw_universe_size = int(len(shadow_universe))
            shadow_excluded_not_tradable = 0
            if tradable_symbols is not None and shadow_universe:
                filtered_shadow = [s for s in shadow_universe if str(s) in tradable_symbols]
                shadow_excluded_not_tradable = int(shadow_raw_universe_size - len(filtered_shadow))
                shadow_universe = filtered_shadow

            shadow_excluded_short_history_universe = 0
            shadow_history_gate_diag_universe: dict[str, Any] | None = None
            if history_gate_enabled and shadow_universe and len(shadow_universe) <= 1200:
                from zservices.preflight.local_data_coverage_service import (
                    classify_symbols_by_local_stock_daily_history_window,
                )

                shadow_history_gate_diag_universe = (
                    classify_symbols_by_local_stock_daily_history_window(
                        symbols=[str(s) for s in shadow_universe if str(s)],
                        window_end=str(as_of_date),
                        calendar_lookback_days=int(history_gate_days),
                    )
                )
                excluded = set(
                    str(x)
                    for x in (shadow_history_gate_diag_universe.get("excluded_symbols") or [])
                    if str(x)
                )
                if excluded:
                    before = int(len(shadow_universe))
                    shadow_universe = [s for s in shadow_universe if str(s) not in excluded]
                    shadow_excluded_short_history_universe = int(before - len(shadow_universe))

            shadow_req = build_stock_selection_request(
                trader_type=tt,
                as_of_date=as_of_date,
                risk_profile=risk_profile,
                market_context=None,
                symbol_config=None,
                universe=shadow_universe,
                trace_id=trace_id,
            )
            shadow_res = run_stock_selection(selector, shadow_req, market_data)
            shadow_ranked_symbols = list(getattr(shadow_res, "selected_symbols", None) or [])
            shadow_ranked_scores = list(getattr(shadow_res, "scores", None) or [])

            shadow_fill_target = int(top_k)
            shadow_fill_multiplier = 3
            shadow_fill_max_scan = 1200
            shadow_fill_scanned = min(
                len(shadow_ranked_symbols),
                max(shadow_fill_target, int(shadow_fill_target * shadow_fill_multiplier)),
            )
            shadow_fill_iterations = 0

            shadow_selected: list[str] = []
            shadow_scores: list[float] = []

            shadow_history_gate_diag_selected: dict[str, Any] | None = None
            shadow_excluded_short_history_selected = 0
            shadow_excluded2: set[str] = set()
            if history_gate_enabled and shadow_ranked_symbols:
                from zservices.preflight.local_data_coverage_service import (
                    classify_symbols_by_local_stock_daily_history_window,
                )

                while True:
                    shadow_fill_iterations += 1

                    candidate_symbols = [
                        str(s)
                        for s in shadow_ranked_symbols[:shadow_fill_scanned]
                        if str(s)
                    ]
                    candidate_scores = (
                        shadow_ranked_scores[: len(candidate_symbols)]
                        if shadow_ranked_scores
                        else []
                    )

                    shadow_history_gate_diag_selected = (
                        classify_symbols_by_local_stock_daily_history_window(
                            symbols=candidate_symbols,
                            window_end=str(as_of_date),
                            calendar_lookback_days=int(history_gate_days),
                        )
                    )
                    shadow_excluded2 = set(
                        str(x)
                        for x in (
                            shadow_history_gate_diag_selected.get("excluded_symbols") or []
                        )
                        if str(x)
                    )

                    kept_syms: list[str] = []
                    kept_scores: list[float] = []
                    if shadow_excluded2:
                        for i, sym in enumerate(candidate_symbols):
                            if sym in shadow_excluded2:
                                continue
                            kept_syms.append(sym)
                            if candidate_scores and i < len(candidate_scores):
                                kept_scores.append(float(candidate_scores[i]))
                    else:
                        kept_syms = candidate_symbols
                        if candidate_scores:
                            kept_scores = [
                                float(x)
                                for x in candidate_scores[: len(kept_syms)]
                            ]

                    if shadow_fill_target <= 0:
                        shadow_selected, shadow_scores = [], []
                        break

                    if len(kept_syms) >= shadow_fill_target:
                        shadow_selected = kept_syms[:shadow_fill_target]
                        shadow_scores = (
                            kept_scores[:shadow_fill_target] if kept_scores else []
                        )
                        break

                    cap = min(len(shadow_ranked_symbols), int(shadow_fill_max_scan))
                    if shadow_fill_scanned >= cap:
                        shadow_selected = kept_syms
                        shadow_scores = kept_scores if kept_scores else []
                        break
                    shadow_fill_scanned = min(
                        cap,
                        max(int(shadow_fill_scanned * 2), int(shadow_fill_target)),
                    )

                shadow_excluded_short_history_selected = int(
                    sum(
                        1
                        for s in shadow_ranked_symbols[:shadow_fill_target]
                        if str(s) in shadow_excluded2
                    )
                )
            else:
                shadow_selected = [
                    str(s) for s in shadow_ranked_symbols[:shadow_fill_target] if str(s)
                ]
                if shadow_ranked_scores:
                    shadow_scores = [
                        float(x) for x in shadow_ranked_scores[: len(shadow_selected)]
                    ]
            shadow_diag = (
                shadow_res.diagnostics
                if isinstance(getattr(shadow_res, "diagnostics", None), dict)
                else {}
            )
            shadow_mode = shadow_diag.get("mode")
            shadow_selection_mode = (
                str(shadow_mode) if isinstance(shadow_mode, str) and shadow_mode else "unknown"
            )
            shadow_by_trader[tt] = {
                "trader_type": tt,
                "universe_size": len(shadow_universe),
                "universe_size_raw": shadow_raw_universe_size,
                "universe_excluded_not_tradable": int(shadow_excluded_not_tradable),
                "universe_excluded_short_history": int(shadow_excluded_short_history_universe),
                "universe_source": "candidate_generation_shadow",
                "selection_count": len(shadow_selected),
                "selected_symbols": shadow_selected,
                "scores": shadow_scores,
                "used_moe": bool(shadow_res.used_moe),
                "selection_mode": shadow_selection_mode,
                "diagnostics": shadow_diag,
                "execution_history_gate": {
                    "enabled": bool(history_gate_enabled),
                    "calendar_lookback_days": int(history_gate_days) if history_gate_enabled else 0,
                    "fill_target_top_k": int(shadow_fill_target),
                    "fill_multiplier": int(shadow_fill_multiplier),
                    "fill_scanned": int(shadow_fill_scanned),
                    "fill_max_scan": int(shadow_fill_max_scan),
                    "fill_iterations": int(shadow_fill_iterations),
                    "fill_status": "full"
                    if shadow_fill_target > 0 and len(shadow_selected) >= shadow_fill_target
                    else "shortfall",
                    "universe": shadow_history_gate_diag_universe
                    if isinstance(shadow_history_gate_diag_universe, dict)
                    else None,
                    "selected": shadow_history_gate_diag_selected
                    if isinstance(shadow_history_gate_diag_selected, dict)
                    else None,
                    "selected_excluded_short_history": int(
                        shadow_excluded_short_history_selected
                    ),
                },
                "trace_id": shadow_res.trace_id,
            }

    primary = by_trader.get(primary_trader_type) or next(iter(by_trader.values()))
    return by_trader, shadow_by_trader, primary


def _persist_stock_selection_snapshots(
    scheduler: Any,
    *,
    task: DataUpdateTask,
    trace_id: str,
    as_of_date: str,
    universe_source: str,
    candidate_generation_version_id: str | None,
    selector_version_id: str | None,
    selector: Any,
    by_trader: dict[str, Any],
    shadow_by_trader: dict[str, Any],
    challenger_candidate_generation_version_id: str | None,
    requested_trader_types: list[str],
) -> None:
    report = selector.get_performance_report()
    status_snapshot = {
        "as_of_date": as_of_date,
        "env_tag": task.metadata.get("stock_selector_env_tag") or "global",
        "selector_version_id": selector_version_id,
        "moe_enabled": bool(report.get("moe_enabled", False)),
        "performance_stats": report.get("performance_stats", {}),
    }

    runtime_dir = get_runtime_dir(scheduler.config.history_dir)
    write_json(runtime_dir / "stock_selector_status.json", status_snapshot)

    selection_payload = {
        "as_of_date": as_of_date,
        "universe_source": universe_source,
        "candidate_generation_version_id": candidate_generation_version_id,
        "stock_selector_version_id": selector_version_id,
        # Facts-only: candidate universe used to load market snapshot (for ranker training / replay).
        "candidate_universe": task.metadata.get("stock_selection_candidate_universe"),
        "candidate_universe_tradable": task.metadata.get("stock_selection_candidate_universe_tradable"),
        "stock_selection_by_trader": by_trader,
        # Contract evidence (facts-only): keep quota/limit consistency checks replayable from SSOT.
        "requested_top_k_by_trader": task.metadata.get("requested_top_k_by_trader"),
        "stock_selection_contract_checks": task.metadata.get("stock_selection_contract_checks"),
        "universe_exclusions": task.metadata.get("stock_selection_universe_exclusions"),
        "trade_gate": task.metadata.get("trade_gate"),
        "trace_id": trace_id,
    }

    update_latest, latest_policy = _should_refresh_canonical_latest(
        requested_trader_types=requested_trader_types,
        produced_by_trader=by_trader,
    )
    history_suffix = None
    if not update_latest:
        history_suffix = _build_partial_snapshot_suffix(
            requested_trader_types=requested_trader_types,
            trace_id=trace_id,
        )
    latest_policy["history_suffix"] = str(history_suffix or "")
    selection_payload["latest_policy"] = latest_policy
    snapshot_paths = scheduler._persist_stock_selection_snapshot(
        runtime_dir=runtime_dir,
        as_of_date=as_of_date,
        payload=selection_payload,
        update_latest=update_latest,
        history_suffix=history_suffix,
    )
    task.metadata["stock_selection_snapshot_paths"] = snapshot_paths
    task.metadata["stock_selection_latest_policy"] = latest_policy

    if shadow_by_trader:
        shadow_payload = {
            "as_of_date": as_of_date,
            "universe_source": "candidate_generation_shadow",
            "candidate_generation_version_id": challenger_candidate_generation_version_id,
            "stock_selector_version_id": selector_version_id,
            "stock_selection_by_trader": shadow_by_trader,
            "requested_top_k_by_trader": task.metadata.get("requested_top_k_by_trader"),
            "stock_selection_contract_checks": task.metadata.get("stock_selection_contract_checks"),
            "trace_id": trace_id,
        }
        shadow_path = (
            runtime_dir
            / "stock_selection_shadow_history"
            / f"{as_of_date}_stock_selection_by_trader.json"
        )
        write_json(shadow_path, shadow_payload)


def execute_stock_selection(scheduler, task: DataUpdateTask, trace_id: str) -> bool:
    """执行智能选股任务（每日工作流中唯一的生产选股调度入口）。

    当前版本：
    - 通过选股服务组件构造 StockSelectionRequest（基于股票池 SSOT）；
    - 使用 `zservices.trading.stock_selection_service.run_stock_selection` 执行选股（selector 为策略层实现）；
    - 将选股结果摘要写入 task.metadata['stock_selection']。

    生产约束（见 fix-shuli-11）：
    - 本方法只允许通过 StockPoolManager → UnifiedSymbolService → StockSelectionService
      获取股票 universe，不得在此处手写 symbol 列表或绕过选股官；
    - 如需在特定任务中覆盖 universe，必须通过上游配置/contract 显式传入。
    """
    logger = scheduler.logger
    try:
        from datetime import datetime as _dt

        from config import get_config_value
        from strategies.stock_selector_moe import create_stock_selector
        from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
        from zservices.trading.candidate_generation_config_registry import (
            get_candidate_generation_config_registry,
            load_effective_candidate_generation_config,
        )
        from zservices.trading.candidate_generation_service import (
            generate_candidates_by_trader,
            write_candidate_generation_snapshot,
        )
        from zservices.trading.stock_selection_service import (
            build_stock_selection_request,
            run_stock_selection,
        )

        logger.info(f"[{trace_id}] 开始智能选股任务...")

        selector_cfg = get_config_value("stock_selector", {})
        if not isinstance(selector_cfg, dict):
            selector_cfg = {}
        selector_version_id: str | None = None

        # 如配置版本注册表中存在“当前生产版本”，在基础配置上叠加该版本配置。
        try:
            from zservices.trading.stock_selector_config_registry import (
                load_effective_stock_selector_config,
            )

            selector_cfg, selector_version_id = load_effective_stock_selector_config(
                selector_cfg,
                env_tag=task.metadata.get("stock_selector_env_tag"),
            )
            if selector_version_id:
                task.metadata.setdefault("stock_selector_config", {})
                task.metadata["stock_selector_config"]["version_id"] = selector_version_id
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[%s] 加载 StockSelector 配置版本失败，将继续使用基础配置: %s",
                trace_id,
                exc,
            )

        # Local-only (SSOT) data manager: MUST NOT trigger implicit downloads.
        data_manager = get_local_unified_data_manager()
        selector = create_stock_selector(selector_cfg, data_manager=data_manager)

        # 构造选股请求：日期取当前日期（允许上游覆盖），universe 默认来自股票池 SSOT
        as_of_date = task.metadata.get("as_of_date") or _dt.now().strftime("%Y-%m-%d")
        risk_profile = task.metadata.get("risk_profile", "neutral")

        normalized_trader_types, primary_trader_type = _normalize_trader_types(task.metadata)

        # Resolve selection quota early for contract checks / diagnostics.
        requested_top_k_by_trader = _compute_requested_top_k_by_trader(
            trader_types=normalized_trader_types,
            metadata=task.metadata,
        )
        task.metadata["requested_top_k_by_trader"] = dict(requested_top_k_by_trader)

        # SSOT universe：通过 UnifiedSymbolService 获取股票池符号。
        # 生产约束：禁止使用 fallback 假数据（若触发则 fail-fast）。
        from share.contracts.symbol_service_contracts import SymbolServiceConfig, SymbolSource
        from zservices.data.unified_symbol_service import UnifiedSymbolService

        symbol_service = UnifiedSymbolService()
        if hasattr(symbol_service, "is_initialized") and not symbol_service.is_initialized:
            symbol_service.initialize()

        cfg = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=True,
            config_manager=None,
        )
        res = symbol_service.get_stock_symbols(cfg)
        universe = list(res.symbols or [])
        universe_source = "stock_pool"

        if not universe:
            msg = "SSOT 股票池为空，无法执行智能选股"
            task.error_message = msg
            logger.error(f"[{trace_id}] {msg}")
            return False

        if str(res.source or "").lower() == "fallback":
            msg = "SSOT 股票池返回 fallback（疑似假数据），已拒绝继续执行"
            task.error_message = msg
            logger.error(f"[{trace_id}] {msg}")
            return False

        # Resolve as_of_date to a local-SSOT-available date to avoid producing
        # empty selection/plans when data lags (intraday run or download failure).
        requested_as_of_date = str(as_of_date)
        effective_as_of_date, as_of_diag = _resolve_effective_as_of_date_for_local_market_data(
            requested_as_of_date=requested_as_of_date,
            universe_sample=universe,
            data_manager=data_manager,
            trace_id=trace_id,
            logger=logger,
        )
        if effective_as_of_date and effective_as_of_date != requested_as_of_date:
            logger.warning(
                "[%s] as_of_date resolved: requested=%s -> effective=%s",
                trace_id,
                requested_as_of_date,
                effective_as_of_date,
            )
        task.metadata["as_of_date_requested"] = requested_as_of_date
        task.metadata["as_of_date_effective"] = str(effective_as_of_date)
        task.metadata["as_of_date_resolution"] = as_of_diag
        as_of_date = str(effective_as_of_date)
        task.metadata["as_of_date"] = str(as_of_date)

        # 记录 SSOT universe 快照：后续候选预收敛/交集过滤可能把 universe 收缩为 0，
        # 此时应回退到 SSOT universe（而不是引用不存在的 base_request）。
        ssot_universe = list(universe)

        task.metadata["universe_source"] = universe_source
        task.metadata["universe_count"] = int(len(universe))

        # Layer-1：候选预收敛（Candidate Generation，按 trader_type 产出候选集合）
        cg_outputs = _try_run_candidate_generation(
            scheduler=scheduler,
            task=task,
            trace_id=trace_id,
            logger=logger,
            as_of_date=as_of_date,
            universe=universe,
            normalized_trader_types=normalized_trader_types,
            generate_candidates_by_trader=generate_candidates_by_trader,
            write_candidate_generation_snapshot=write_candidate_generation_snapshot,
            get_candidate_generation_config_registry=get_candidate_generation_config_registry,
            load_effective_candidate_generation_config=load_effective_candidate_generation_config,
        )
        candidate_universe_by_trader = cg_outputs.universe_by_trader
        candidate_generation_result = cg_outputs.result
        candidate_generation_version_id = cg_outputs.version_id
        challenger_candidate_universe_by_trader = cg_outputs.challenger_universe_by_trader
        challenger_candidate_generation_result = cg_outputs.challenger_result
        challenger_candidate_generation_version_id = cg_outputs.challenger_version_id

        if candidate_universe_by_trader:
            universe_source = "candidate_generation"

        # 候选预收敛（可选）：若同一 workflow 已执行
        # fundamental_analysis，则优先使用其 ranked_symbols
        workflow_id = task.metadata.get("workflow_id")
        candidate_symbols: list[str] = []
        if workflow_id:
            try:
                candidate_symbols = _extract_ranked_symbols_from_completed_tasks(
                    scheduler.completed_tasks,
                    str(workflow_id),
                )
            except Exception as exc:  # pragma: no cover - 防御性兜底
                logger.warning(
                    "[%s] 读取 fundamental_summary.ranked_symbols 失败，将回退到 SSOT universe: %s",
                    trace_id,
                    exc,
                )

        if candidate_symbols:
            # 交集约束：确保候选必须属于当前 SSOT universe
            base_set = set(universe)
            candidate_symbols = [s for s in candidate_symbols if s in base_set]
            max_candidates = int(task.metadata.get("max_candidate_symbols", 200) or 200)
            # Contract guardrail: if we are about to shrink universe using fundamental_ranked,
            # ensure the cap is not obviously smaller than the largest requested top_k.
            try:
                required = 0
                if requested_top_k_by_trader:
                    required = int(max(requested_top_k_by_trader.values()) * 3)
                required = int(min(1200, max(0, required)))
                if required and max_candidates < required:
                    contract_checks = task.metadata.get("stock_selection_contract_checks")
                    if not isinstance(contract_checks, dict):
                        contract_checks = {}
                    contract_checks["fundamental_ranked_universe_cap"] = {
                        "facts_only": True,
                        "source": "zservices.jobs.data_update_scheduler.scheduler_stock_selection",
                        "max_candidate_symbols_before": int(max_candidates),
                        "max_candidate_symbols_after": int(required),
                        "required_by_top_k": int(required),
                        "requested_top_k_by_trader": dict(requested_top_k_by_trader),
                        "status": "changed",
                    }
                    task.metadata["stock_selection_contract_checks"] = contract_checks
                    logger.warning(
                        "[%s] contract: raised max_candidate_symbols %s -> %s to cover requested top_k (fundamental_ranked path)",
                        trace_id,
                        int(max_candidates),
                        int(required),
                    )
                    max_candidates = int(required)
            except Exception:  # pragma: no cover
                pass
            # 仅在未启用 CandidateGeneration 的情况下使用 fundamental_ranked
            if not candidate_universe_by_trader:
                universe = candidate_symbols[: max(0, max_candidates)]
                if universe:
                    universe_source = "fundamental_ranked"

        if not universe:
            # 理论上不应发生（SSOT universe 非空），但候选过滤可能导致空集：回退到 SSOT
            universe = list(ssot_universe)
            universe_source = "ssot_fallback"

        market_data_universe = _build_market_data_universe(
            default_universe=universe,
            candidate_universe_by_trader=candidate_universe_by_trader,
            challenger_candidate_universe_by_trader=challenger_candidate_universe_by_trader,
        )
        # Facts-only evidence: keep the actual loaded candidate universe replayable for training/debugging.
        # (This is not a trading decision; it only records what upstream already chose.)
        task.metadata["stock_selection_candidate_universe"] = list(market_data_universe)

        # 基于统一数据管理器 + universe 加载真实行情快照
        try:
            # 使用数据管理器加载行情数据
            market_data = data_manager.load_equity_market_data(
                as_of_date=as_of_date,
                universe=market_data_universe,
            )
        except Exception as exc:  # noqa: BLE001
            msg = f"加载统一行情数据失败: {exc}"
            logger.error(f"[{trace_id}] {msg}", exc_info=True)
            task.error_message = msg
            return False

        # 上移：在生成 stock_selection 快照之前，先用本地行情快照剔除“停牌/不可交易”标的，
        # 以减少后续无效分析，并把剔除统计写入 facts-only 证据。
        tradable_symbols: set[str] | None = None
        try:
            from zservices.trading.stock_selection_service import (
                coerce_market_snapshot_df,
                filter_universe_tradable_as_of_snapshot,
            )
            from share.utils.tradability_snapshot_loaders import (
                load_stk_limit_snapshot,
                load_suspend_snapshot,
            )

            snap = coerce_market_snapshot_df(market_data)
            yyyymmdd = str(as_of_date).replace("-", "")
            stk_limit = load_stk_limit_snapshot(yyyymmdd)
            suspended = load_suspend_snapshot(yyyymmdd)
            kept, excl_diag = filter_universe_tradable_as_of_snapshot(
                as_of_date=str(as_of_date),
                universe=list(market_data_universe),
                market_snapshot=snap,
                stk_limit=stk_limit,
                suspended=suspended,
                side="buy",
                price_field="open",
            )
            task.metadata["stock_selection_universe_exclusions"] = dict(excl_diag)
            tradable_symbols = set(str(s) for s in kept)
            task.metadata["stock_selection_candidate_universe_tradable"] = list(kept)
        except Exception as exc:  # pragma: no cover - best effort; must not block selection
            task.metadata["stock_selection_universe_exclusions"] = {
                "status": "error",
                "as_of_date": str(as_of_date),
                "reason": f"tradability_filter_error:{exc}",
                "facts_only": True,
                "source": "zservices.jobs.data_update_scheduler.scheduler_stock_selection",
            }
            tradable_symbols = None

        # 每个 trader_type 运行一次选股并截断到对应配额
        max_by_trader = task.metadata.get("max_selections_by_trader") or {}
        default_top_k = int(task.metadata.get("max_selections", 20) or 20)

        # Execution candidate history gate: exclude short-history/newly-listed symbols early.
        # Default: enabled (can be disabled per task metadata for controlled experiments).
        from zservices.trading.trading_plan_generation_service import (
            TradingPlanGenerationConfig,
        )

        execution_short_history_days = int(
            TradingPlanGenerationConfig().candidate_ohlcv_lookback_days
        )
        enable_execution_short_history_filter = bool(
            task.metadata.get("enable_execution_short_history_filter", True)
        )

        by_trader, shadow_by_trader, primary = _run_selection_for_traders(
            normalized_trader_types=normalized_trader_types,
            primary_trader_type=primary_trader_type,
            universe=universe,
            universe_source=universe_source,
            candidate_universe_by_trader=candidate_universe_by_trader,
            challenger_candidate_universe_by_trader=challenger_candidate_universe_by_trader,
            selector=selector,
            build_stock_selection_request=build_stock_selection_request,
            run_stock_selection=run_stock_selection,
            as_of_date=as_of_date,
            risk_profile=risk_profile,
            trace_id=trace_id,
            market_data=market_data,
            max_by_trader=max_by_trader,
            default_top_k=default_top_k,
            tradable_symbols=tradable_symbols,
            execution_short_history_calendar_lookback_days=execution_short_history_days,
            enable_execution_short_history_filter=enable_execution_short_history_filter,
        )

        # MoE shadow（不影响生产结果）：仅用于观测与离线评估对照。
        moe_shadow_by_trader: dict[str, Any] = {}
        enable_moe_shadow = bool(task.metadata.get("enable_moe_shadow", False)) or bool(
            (selector_cfg or {}).get("enable_moe_shadow", False)
        )
        if enable_moe_shadow:
            try:
                moe_cfg = dict(selector_cfg or {})
                moe_cfg.update(
                    {
                        "use_moe": True,
                        "moe_rollout_percentage": 100.0,
                        # shadow 仅观测 MoE，不与监督学习路径混淆
                        "supervised_enabled": False,
                    }
                )
                moe_selector = create_stock_selector(moe_cfg, data_manager=data_manager)
                moe_by_trader, _unused_shadow, _unused_primary = _run_selection_for_traders(
                    normalized_trader_types=normalized_trader_types,
                    primary_trader_type=primary_trader_type,
                    universe=universe,
                    universe_source=universe_source,
                    candidate_universe_by_trader=candidate_universe_by_trader,
                    challenger_candidate_universe_by_trader=None,
                    selector=moe_selector,
                    build_stock_selection_request=build_stock_selection_request,
                    run_stock_selection=run_stock_selection,
                    as_of_date=as_of_date,
                    risk_profile=risk_profile,
                    trace_id=trace_id,
                    market_data=market_data,
                    max_by_trader=max_by_trader,
                    default_top_k=default_top_k,
                    tradable_symbols=tradable_symbols,
                    execution_short_history_calendar_lookback_days=execution_short_history_days,
                    enable_execution_short_history_filter=enable_execution_short_history_filter,
                )
                moe_shadow_by_trader = moe_by_trader
                task.metadata["stock_selection_moe_shadow_by_trader"] = moe_shadow_by_trader
            except Exception as exc:  # pragma: no cover - 观测增强兜底
                logger.warning(f"[{trace_id}] MoE shadow 生成失败: {exc}", exc_info=True)

        task.metadata["stock_selection"] = {
            "workflow_id": task.metadata.get("workflow_id"),
            "trader_type": primary.get("trader_type"),
            "universe_size": int(primary.get("universe_size", 0) or 0),
            "universe_source": universe_source,
            "selection_count": primary.get("selection_count", 0),
            "selected_symbols": primary.get("selected_symbols", []),
            "scores": primary.get("scores", []),
            "used_moe": primary.get("used_moe", False),
            "trace_id": primary.get("trace_id"),
        }

        task.metadata["stock_selection_by_trader"] = by_trader
        if candidate_generation_result:
            task.metadata["candidate_generation"] = candidate_generation_result
        if shadow_by_trader and challenger_candidate_generation_result:
            task.metadata["candidate_generation_shadow"] = challenger_candidate_generation_result
            task.metadata["stock_selection_shadow_by_trader"] = shadow_by_trader

        # TradeGate：只输出“可回放的门禁决策事实”，不改变任何现有交易行为（WB-1/W10 前置）
        from zservices.trading.trade_gate_service import TradeGateService

        gate_service = TradeGateService()
        trade_gate_by_trader = {
            trader_type: gate_service.decide(
                as_of_date=as_of_date,
                trader_type=trader_type,
                selected_symbols=(by_trader.get(trader_type, {}) or {}).get("selected_symbols", []),
            )
            for trader_type in normalized_trader_types
        }
        task.metadata["trade_gate"] = {
            "gate_version_id": gate_service.gate_version_id,
            "by_trader": trade_gate_by_trader,
        }

        logger.info(
            "[%s] 智能选股完成: universe_size=%d, universe_source=%s, traders=%s",
            trace_id,
            int(primary.get("universe_size", 0) or 0),
            universe_source,
            ",".join(normalized_trader_types),
        )

        # 记录选股器性能统计的快照，供 System Introspection 消费
        try:
            _persist_stock_selection_snapshots(
                scheduler,
                task=task,
                trace_id=trace_id,
                as_of_date=as_of_date,
                universe_source=universe_source,
                candidate_generation_version_id=candidate_generation_version_id,
                selector_version_id=selector_version_id,
                selector=selector,
                by_trader=by_trader,
                shadow_by_trader=shadow_by_trader,
                challenger_candidate_generation_version_id=challenger_candidate_generation_version_id,
                requested_trader_types=normalized_trader_types,
            )
        except Exception as exc:  # pragma: no cover - 观测增强兜底
            logger.warning(f"[{trace_id}] 写入 StockSelector 状态快照失败: {exc}", exc_info=True)

        # 独立落盘 MoE shadow（避免与 candidate_generation_shadow 混淆）
        if moe_shadow_by_trader:
            try:
                runtime_dir = get_runtime_dir(scheduler.config.history_dir)
                moe_payload = {
                    "as_of_date": as_of_date,
                    "universe_source": universe_source,
                    "candidate_generation_version_id": candidate_generation_version_id,
                    "stock_selector_version_id": selector_version_id,
                    "stock_selection_by_trader": moe_shadow_by_trader,
                    "trace_id": trace_id,
                    "shadow_kind": "moe",
                }
                moe_path = (
                    runtime_dir
                    / "stock_selection_moe_shadow_history"
                    / f"{as_of_date}_stock_selection_by_trader.json"
                )
                write_json(moe_path, moe_payload)
                task.metadata["stock_selection_moe_shadow_snapshot_path"] = str(moe_path.as_posix())
            except Exception as exc:  # pragma: no cover - 观测增强兜底
                logger.warning(f"[{trace_id}] 写入 MoE shadow 快照失败: {exc}", exc_info=True)

        return True

    except Exception as e:  # pragma: no cover
        logger.error(f"[{trace_id}] 智能选股任务执行失败: {e}", exc_info=True)
        task.error_message = str(e)
        return False
