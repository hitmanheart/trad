"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py
文件名：scheduler_training_mixin_trading_plan_offline_eval.py
文件职责：
- 从 scheduler_training_mixin.py 拆分：TradingPlan offline eval / 周治理 review / 进化监控落盘等训练/证据任务；
- 保持主文件为稳定入口（thin wrapper），避免大面积引用改动。
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Protocol, cast

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask
from ..task_defs import DataUpdateTaskType, TaskPriority

logger = get_logger(__name__)

_FORMAL_TEAM_TRADER_TYPES = ("stable", "trend", "opportunistic", "explorer")
JsonDict = dict[str, object]
_RESEARCH_FAIR25D_RUNTIME_PREFIX = "production_aligned_replay_runtime__research_current_incumbents_fair25d_"
_RESEARCH_FAIR25D_LAST_PREFIX = "production_aligned_replay_last__research_current_incumbents_fair25d_"
_RESEARCH_FAIR25D_HISTORY_PREFIX = "production_aligned_replay_history__research_current_incumbents_fair25d_"
_RESEARCH_SELECTOR_SNAPSHOT_ROOT = "research_current_selector_snapshots"
_RESEARCH_ACCOUNT_ROOT = "research_accounts"
_RESEARCH_REPLAY_PLAN_ROOT = "production_aligned_replay_generated_plans"

BEST_EFFORT_EVIDENCE_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
OFFLINE_EVAL_BACKFILL_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class _TradingPlanOfflineEvalHost(Protocol):
    def _try_record_offline_eval_to_evolution_monitor(
        self,
        *,
        trace_id: str,
        offline_eval_last_path: object,
        preferred_horizon: int,
    ) -> dict[str, object]: ...

    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority,
        metadata: dict[str, object] | None = None,
        **kwargs: object,
    ) -> str: ...


class _EvolutionMonitorRecorderLike(Protocol):
    def record_generation_performance(
        self,
        trader_type: str,
        generation: int,
        performance_record: Mapping[str, object],
    ) -> None: ...


def _dict_or_empty(value: object) -> JsonDict:
    return cast(JsonDict, value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _int_or_default(value: object, default: int = 0) -> int:
    try:
        if value is None:
            return int(default)
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return int(value)
        if isinstance(value, float):
            return int(value)
        if isinstance(value, str):
            return int(value)
        return int(default)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _task_was_timed_out(task: DataUpdateTask) -> bool:
    timeout = _dict_or_empty(_dict_or_empty(task.metadata).get("scheduler_timeout"))
    return bool(timeout.get("timed_out"))


def _float_or_default(value: object, default: float = 0.0) -> float:
    try:
        if value is None:
            return float(default)
        if isinstance(value, bool):
            return float(value)
        if isinstance(value, int | float):
            return float(value)
        if isinstance(value, str):
            return float(value)
        return float(default)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _resolve_offline_eval_horizons(*, task_metadata: Mapping[str, object]) -> list[int]:
    """Resolve scheduled offline-eval horizons from the formal fair-window SSOT."""
    horizons_set: set[int] = set()
    try:
        from zservices.trading.trading_plan_generation_service import (
            try_build_trading_plan_generation_config_from_ssot,
        )

        cfg = try_build_trading_plan_generation_config_from_ssot()
        preferred = int(getattr(cfg, "offline_eval_horizon", 25) or 25)
        if preferred > 0:
            horizons_set.add(preferred)
    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS:
        horizons_set.add(25)

    raw_h = task_metadata.get("horizons") if isinstance(task_metadata, dict) else None
    if isinstance(raw_h, list):
        for x in raw_h:
            try:
                xx = int(x)
            except (TypeError, ValueError, OverflowError):
                continue
            if xx > 0:
                horizons_set.add(xx)
    return sorted(horizons_set)


def _offline_eval_has_required_weight_evidence(
    *,
    payload: Mapping[str, object] | None,
    trader_types: list[str],
    horizons: list[int],
) -> JsonDict:
    """Check whether offline_eval latest can feed the formal fair-window weight chain."""
    results = _dict_or_empty((payload or {}).get("results"))
    missing_keys: list[str] = []
    invalid_keys: list[str] = []
    for trader_type in trader_types:
        for horizon in horizons:
            key = f"{trader_type}__{int(horizon)}"
            row = results.get(key)
            if not isinstance(row, dict):
                missing_keys.append(key)
                continue
            candidate = _dict_or_empty(row.get("candidate"))
            metrics = _dict_or_empty(candidate.get("metrics"))
            if not bool(metrics.get("success")):
                invalid_keys.append(key)
                continue
            if int(horizon) == 25:
                effective_gate = _dict_or_empty(row.get("effective_25d_evidence"))
                if (
                    str(candidate.get("replay_mode") or "").strip()
                    != "formal_current_order_based_v1"
                    or str(effective_gate.get("status") or "").strip().lower() != "ok"
                    or _int_or_default(effective_gate.get("days_total")) < 25
                    or _int_or_default(
                        effective_gate.get("days_with_valid_decision", effective_gate.get("days_with_any_signal"))
                    ) < 20
                    or _float_or_default(
                        effective_gate.get("valid_decision_ratio", effective_gate.get("effective_signal_ratio"))
                    ) < 0.80
                    or _float_or_default(
                        effective_gate.get("plan_coverage_ratio", row.get("plan_coverage_ratio", 0.0))
                    ) < 1.0
                ):
                    invalid_keys.append(key)
    return {
        "ok": not missing_keys and not invalid_keys,
        "required_trader_types": list(trader_types),
        "required_horizons": [int(x) for x in horizons],
        "missing_keys": list(missing_keys),
        "invalid_keys": list(invalid_keys),
        "facts_only": True,
    }


def _try_read_json_dict(path: object) -> JsonDict:
    try:
        import json
        from pathlib import Path

        p = Path(str(path))
        if not p.exists():
            return {}
        obj = json.loads(p.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS:
        return {}


def _maybe_force_regenerate_for_required_weight_evidence(
    *,
    precheck: Mapping[str, object],
    offline_eval_last_path: object,
    trader_types: list[str],
    horizons: list[int],
) -> tuple[JsonDict, JsonDict | None]:
    if bool(precheck.get("should_generate")):
        return dict(precheck), None
    required_weight_evidence = _offline_eval_has_required_weight_evidence(
        payload=_try_read_json_dict(offline_eval_last_path),
        trader_types=list(trader_types),
        horizons=list(horizons),
    )
    if bool(required_weight_evidence.get("ok")):
        return dict(precheck), dict(required_weight_evidence)
    return (
        {
            **dict(precheck),
            "should_generate": True,
            "reason": "offline_eval_last_missing_required_weight_evidence",
            "required_weight_evidence": dict(required_weight_evidence),
        },
        dict(required_weight_evidence),
    )


def _parse_iso_date(value: object) -> date | None:
    try:
        text = str(value or "").strip()
        if not text:
            return None
        return date.fromisoformat(text[:10])
    except (TypeError, ValueError):
        return None


def _evidence_window_lag_trading_days(
    *,
    trading_days: list[str],
    latest_completed_day: str,
    window_end: str | None,
) -> int | None:
    if not window_end:
        return None
    ordered = [str(x) for x in trading_days if str(x)]
    if latest_completed_day not in ordered:
        return None
    latest_idx = ordered.index(latest_completed_day)
    evidence_idx: int | None = None
    for idx, day in enumerate(ordered):
        if day <= str(window_end):
            evidence_idx = idx
    if evidence_idx is None:
        return None
    return int(max(0, latest_idx - evidence_idx))


def _research_fair25d_payload_has_effective_evidence(payload: Mapping[str, object]) -> bool:
    results = _dict_or_empty(payload.get("results"))
    if not results:
        return False
    for trader_type in _FORMAL_TEAM_TRADER_TYPES:
        row = _dict_or_empty(results.get(f"{trader_type}__25"))
        if not row:
            return False
        candidate = _dict_or_empty(row.get("candidate"))
        candidate_metrics = _dict_or_empty(candidate.get("metrics"))
        if not bool(candidate_metrics.get("success")):
            return False
        if str(candidate.get("replay_mode") or "").strip() != "formal_current_order_based_v1":
            return False
        gate = _dict_or_empty(row.get("effective_25d_evidence"))
        if (
            str(gate.get("status") or "").strip().lower() != "ok"
            or _int_or_default(gate.get("days_total")) < 25
            or _int_or_default(gate.get("days_with_valid_decision", gate.get("days_with_any_signal"))) < 20
            or _float_or_default(gate.get("valid_decision_ratio", gate.get("effective_signal_ratio"))) < 0.80
            or _float_or_default(gate.get("plan_coverage_ratio", row.get("plan_coverage_ratio", 0.0))) < 1.0
        ):
            return False
    return True


def _research_current_incumbents_runtime_matches_current_registry(
    *, runtime_payload: Mapping[str, object], request: Mapping[str, object]
) -> bool:
    try:
        from zservices.trading.production_aligned_replay_service import (
            _build_current_incumbents_snapshot,
            build_request_fingerprint,
        )

        actual_fingerprint = str(runtime_payload.get("request_fingerprint") or "").strip()
        if not actual_fingerprint:
            return True
        trader_types = [
            str(item)
            for item in _list_or_empty(request.get("trader_types"))
            if str(item).strip()
        ] or list(_FORMAL_TEAM_TRADER_TYPES)
        expected_fingerprint = build_request_fingerprint(
            request_payload={
                **dict(request),
                "trader_types": list(trader_types),
                "horizons": _list_or_empty(request.get("horizons")),
            },
            current_incumbents_snapshot=_build_current_incumbents_snapshot(
                trader_types=list(trader_types)
            ),
        )
        return str(expected_fingerprint or "").strip() == actual_fingerprint
    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS:
        return True


def _resolve_research_replay_owned_dir(*, runtime_root: Path, raw_path: object) -> Path | None:
    """Resolve only replay-owned roots; never accept an arbitrary runtime_data path."""
    raw = str(raw_path or "").strip().replace("\\", "/")
    if not raw.startswith("runtime_data/"):
        return None
    candidate = (runtime_root / raw.removeprefix("runtime_data/")).resolve()
    allowed_roots = (
        (runtime_root / _RESEARCH_SELECTOR_SNAPSHOT_ROOT).resolve(),
        (runtime_root / _RESEARCH_ACCOUNT_ROOT).resolve(),
        (runtime_root / _RESEARCH_REPLAY_PLAN_ROOT).resolve(),
    )
    for allowed_root in allowed_roots:
        if candidate != allowed_root and allowed_root in candidate.parents:
            return candidate
    return None


def _collect_research_replay_owned_dirs(*, runtime_root: Path, payload: Mapping[str, object]) -> set[Path]:
    """Return replay inputs that can be removed with their superseded channel."""
    request = _dict_or_empty(payload.get("request"))
    results = _dict_or_empty(payload.get("results"))
    backfill = _dict_or_empty(results.get("backfill"))
    rolling_account = _dict_or_empty(backfill.get("rolling_research_account"))
    paths = (
        request.get("snapshot_root"),
        request.get("account_snapshot_root"),
        results.get("effective_plan_root"),
        rolling_account.get("account_snapshot_root"),
    )
    return {
        resolved
        for raw_path in paths
        if (resolved := _resolve_research_replay_owned_dir(runtime_root=runtime_root, raw_path=raw_path))
        is not None
    }


def _remove_empty_research_parent_dirs(*, path: Path, runtime_root: Path) -> None:
    """Prune empty channel parents without ever walking above their dedicated roots."""
    allowed_roots = {
        (runtime_root / _RESEARCH_SELECTOR_SNAPSHOT_ROOT).resolve(),
        (runtime_root / _RESEARCH_ACCOUNT_ROOT).resolve(),
        (runtime_root / _RESEARCH_REPLAY_PLAN_ROOT).resolve(),
    }
    current = path.parent
    while current not in allowed_roots:
        try:
            current.rmdir()
        except OSError:
            return
        current = current.parent


def _purge_superseded_research_fair25d_artifacts(
    *,
    runtime_root: Path,
    keep_runtime_path: Path,
    keep_replay_last_path: Path,
) -> JsonDict:
    """Remove only superseded fair25d replay artifacts after a new one is verified."""
    outcome: JsonDict = {
        "status": "skipped",
        "reason": "",
        "removed_runtime_files": 0,
        "removed_history_dirs": 0,
        "removed_owned_input_dirs": 0,
        "kept_shared_input_dirs": 0,
        "keeper_history_present": False,
        "facts_only": True,
    }
    try:
        root = runtime_root.resolve()
        runtime_path = keep_runtime_path.resolve()
        replay_last_path = keep_replay_last_path.resolve()
        if runtime_path.parent != root or replay_last_path.parent != root:
            outcome["reason"] = "keeper_path_outside_runtime_root"
            return outcome
        runtime_name = runtime_path.name
        if not runtime_name.startswith(_RESEARCH_FAIR25D_RUNTIME_PREFIX) or not runtime_name.endswith(
            ".json"
        ):
            outcome["reason"] = "keeper_runtime_name_invalid"
            return outcome
        if not runtime_path.is_file() or not replay_last_path.is_file():
            outcome["reason"] = "keeper_artifact_missing"
            return outcome
        channel = runtime_name[len(_RESEARCH_FAIR25D_RUNTIME_PREFIX) : -len(".json")]
        expected_last = root / f"{_RESEARCH_FAIR25D_LAST_PREFIX}{channel}.json"
        if replay_last_path != expected_last:
            outcome["reason"] = "keeper_last_path_mismatch"
            return outcome
        keep_history_dir = root / f"{_RESEARCH_FAIR25D_HISTORY_PREFIX}{channel}"
        outcome["keeper_history_present"] = keep_history_dir.is_dir()

        keeper_payloads = (_try_read_json_dict(runtime_path), _try_read_json_dict(replay_last_path))
        protected_owned_dirs = {
            path
            for payload in keeper_payloads
            for path in _collect_research_replay_owned_dirs(runtime_root=root, payload=payload)
        }
        stale_owned_dirs: set[Path] = set()
        for candidate in root.glob(f"{_RESEARCH_FAIR25D_RUNTIME_PREFIX}*.json"):
            if candidate.resolve() == runtime_path:
                continue
            stale_owned_dirs.update(
                _collect_research_replay_owned_dirs(
                    runtime_root=root,
                    payload=_try_read_json_dict(candidate),
                )
            )

        removed_runtime_files = 0
        for prefix, keeper in (
            (_RESEARCH_FAIR25D_RUNTIME_PREFIX, runtime_path),
            (_RESEARCH_FAIR25D_LAST_PREFIX, replay_last_path),
        ):
            for candidate in root.glob(f"{prefix}*.json"):
                if candidate.resolve() == keeper:
                    continue
                candidate.unlink()
                removed_runtime_files += 1

        removed_history_dirs = 0
        for candidate in root.glob(f"{_RESEARCH_FAIR25D_HISTORY_PREFIX}*"):
            if not candidate.is_dir() or candidate.resolve() == keep_history_dir.resolve():
                continue
            shutil.rmtree(candidate)
            removed_history_dirs += 1

        removed_owned_input_dirs = 0
        kept_shared_input_dirs = 0
        for candidate in sorted(stale_owned_dirs, key=lambda path: len(path.parts), reverse=True):
            if candidate in protected_owned_dirs:
                kept_shared_input_dirs += 1
                continue
            if not candidate.is_dir():
                continue
            shutil.rmtree(candidate)
            _remove_empty_research_parent_dirs(path=candidate, runtime_root=root)
            removed_owned_input_dirs += 1
        outcome.update(
            {
                "status": "ok",
                "reason": "superseded_research_fair25d_artifacts_removed",
                "removed_runtime_files": removed_runtime_files,
                "removed_history_dirs": removed_history_dirs,
                "removed_owned_input_dirs": removed_owned_input_dirs,
                "kept_shared_input_dirs": kept_shared_input_dirs,
                "keeper_runtime_path": str(runtime_path).replace("\\", "/"),
                "keeper_replay_last_path": str(replay_last_path).replace("\\", "/"),
                "keeper_history_dir": (
                    str(keep_history_dir).replace("\\", "/") if keep_history_dir.is_dir() else ""
                ),
            }
        )
        return outcome
    except OSError as exc:
        outcome.update(
            {
                "status": "error",
                "reason": f"superseded_research_fair25d_artifact_cleanup_error:{type(exc).__name__}",
                "error": str(exc),
            }
        )
        return outcome


def _find_latest_research_current_incumbents_fair25d() -> JsonDict:
    try:
        from pathlib import Path

        from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_arbitration_weights import (
            has_required_rolling_account_evidence,
            validate_research_fair25d_plan_contracts,
        )

        runtime_root = Path("runtime_data")
        first_rejection: JsonDict | None = None
        candidates: list[Path] = []
        for pattern in (
            "production_aligned_replay_runtime__research_current_incumbents_fair25d_*_200kacct.json",
            "production_aligned_replay_runtime__research_current_incumbents_fair25d_*.json",
        ):
            for item in sorted(runtime_root.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True):
                if item not in candidates:
                    candidates.append(item)
        for runtime_path in candidates:
            runtime_payload = _try_read_json_dict(runtime_path)
            request = _dict_or_empty(runtime_payload.get("request"))
            if str(runtime_payload.get("status") or "").strip().lower() not in {"ok", "success"}:
                continue
            if str(runtime_payload.get("phase") or "").strip().lower() not in {"finished", "done", ""}:
                continue
            if str(runtime_payload.get("alignment_mode") or request.get("alignment_mode") or "").strip() != "formal-current":
                continue
            if str(request.get("evaluation_seat_allocation_mode") or "").strip() != "equal_seat":
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": "research_fair25d_requires_equal_seat_allocation",
                        "runtime_path": str(runtime_path).replace("\\", "/"),
                    }
                continue
            if str(request.get("replay_mode") or "").strip() != "rebuild_all_with_current_incumbents":
                continue
            if str(request.get("window_sampling") or "").strip() != "latest_only":
                continue
            snapshot_root = str(request.get("snapshot_root") or "").strip().replace("\\", "/")
            if not snapshot_root.startswith("runtime_data/research_current_selector_snapshots/"):
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": "research_fair25d_requires_isolated_current_selector_snapshots",
                        "runtime_path": str(runtime_path).replace("\\", "/"),
                        "snapshot_root": snapshot_root or None,
                    }
                continue
            from zservices.trading.team_gate_long_window_compare_service import (
                validate_stock_selection_snapshot_time_alignment,
            )

            candidate_alignment = validate_stock_selection_snapshot_time_alignment(
                snapshot_root=Path(snapshot_root)
            )
            if str(candidate_alignment.get("status") or "") != "ok":
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": str(candidate_alignment.get("reason") or "candidate_pool_time_alignment_invalid"),
                        "runtime_path": str(runtime_path).replace("\\", "/"),
                        "candidate_pool_time_alignment": dict(candidate_alignment),
                    }
                continue
            horizons = request.get("horizons")
            if isinstance(horizons, list) and 25 not in [int(x) for x in horizons if str(x).strip().isdigit()]:
                continue
            if not _research_current_incumbents_runtime_matches_current_registry(
                runtime_payload=runtime_payload,
                request=request,
            ):
                continue
            report_last_path = str(runtime_payload.get("report_last_path") or "").strip()
            if not report_last_path:
                continue
            replay_payload = _try_read_json_dict(report_last_path)
            if str(replay_payload.get("status") or "").strip().lower() not in {"ok", "success"}:
                continue
            replay_results = _dict_or_empty(replay_payload.get("results"))
            effective_plan_root = str(replay_results.get("effective_plan_root") or "").strip()
            if not effective_plan_root:
                continue
            rolling_account = _dict_or_empty(_dict_or_empty(replay_results.get("backfill")).get("rolling_research_account"))
            if not has_required_rolling_account_evidence(
                rolling_account=rolling_account,
                required_execution_days=24,
            ):
                continue
            offline_replay = _dict_or_empty(replay_results.get("offline_eval_replay"))
            items = offline_replay.get("items")
            if not isinstance(items, list):
                continue
            for item in reversed(items):
                if not isinstance(item, dict):
                    continue
                if str(item.get("status") or "").strip().lower() not in {"ok", "success"}:
                    continue
                artifacts = _dict_or_empty(item.get("artifacts"))
                history_path = str(
                    artifacts.get("history") or artifacts.get("research_snapshot") or ""
                ).strip()
                if not history_path:
                    continue
                offline_payload = _try_read_json_dict(history_path)
                if not _research_fair25d_payload_has_effective_evidence(offline_payload):
                    continue
                plan_contract = validate_research_fair25d_plan_contracts(
                    plan_root=Path(effective_plan_root),
                    trader_types=list(_FORMAL_TEAM_TRADER_TYPES),
                    horizon=25,
                    window_end=str(item.get("window_end") or offline_payload.get("window_end") or ""),
                    require_seat_position_scale=True,
                )
                if str(plan_contract.get("status") or "") != "ok":
                    if first_rejection is None:
                        first_rejection = {
                            "status": "rejected",
                            "reason": str(plan_contract.get("reason") or "research_plan_contract_invalid"),
                            "runtime_path": str(runtime_path).replace("\\", "/"),
                            "offline_eval_report_path": str(Path(history_path)).replace("\\", "/"),
                            "plan_contract": dict(plan_contract),
                        }
                    continue
                return {
                    "status": "ok",
                    "window_end": str(item.get("window_end") or offline_payload.get("window_end") or ""),
                    "runtime_path": str(runtime_path).replace("\\", "/"),
                    "replay_last_path": str(Path(report_last_path)).replace("\\", "/"),
                    "offline_eval_report_path": str(Path(history_path)).replace("\\", "/"),
                    "account_snapshot_root": str(
                        rolling_account.get("account_snapshot_root") or request.get("account_snapshot_root") or ""
                    ),
                    "replay_mode": "formal_current_order_based_v1",
                    "plan_contract": dict(plan_contract),
                }
    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS:
        return {}
    return first_rejection or {}


def _build_fair25d_generate_plan_payload(
    *,
    task: DataUpdateTask,
    latest_completed_day: str,
    selected_days: list[str],
    production_window_end: str,
    production_lag: int | None,
    production_required: Mapping[str, object],
    research: Mapping[str, object],
    research_lag: int | None,
    max_stale: int,
) -> JsonDict:
    runtime_channel = str(
        task.metadata.get("runtime_channel")
        or f"{task.metadata.get('runtime_channel_prefix') or 'research_current_incumbents_fair25d'}_"
        f"{latest_completed_day.replace('-', '')}_200kacct"
    )
    return {
        "should_generate": True,
        "reason": "fair25d_baseline_stale_or_missing",
        "latest_completed_trading_day": latest_completed_day,
        "window_start": selected_days[0],
        "window_end": selected_days[-1],
        "selected_days": list(selected_days),
        "horizons": [25],
        "runtime_channel": runtime_channel,
        "research_initial_cash": _float_or_default(task.metadata.get("research_initial_cash"), 200000.0),
        "max_stale_trading_days": int(max_stale),
        "primary_production_fair25d": {
            "status": "insufficient_or_stale",
            "window_end": production_window_end,
            "lag_trading_days": production_lag,
            "required_weight_evidence": dict(production_required),
        },
        "latest_research_current_incumbents_fair25d": dict(research),
        "latest_research_lag_trading_days": research_lag,
        "facts_only": True,
    }


def _safe_fair25d_snapshot_path_token(value: str) -> str:
    """Keep research snapshot directories traceable without accepting path syntax."""
    token = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(value))
    return token.strip("_") or "unknown"


def _rebuild_current_selector_snapshots_for_fair25d(
    *,
    selected_days: list[str],
    runtime_channel: str,
    trace_id: str,
) -> JsonDict:
    """Build isolated current-selector snapshots before a research fair25d replay."""
    try:
        from zinfra.di.bootstrap import get_container
        from zinfra.di.service_bootstrap import bootstrap_services
        from zservices.data.unified_symbol_service import get_unified_symbol_service
        from zservices.trading.team_gate_long_window_compare_service import (
            _replay_stock_selection_history_for_days,
        )

        snapshot_root = (
            Path("runtime_data")
            / "research_current_selector_snapshots"
            / _safe_fair25d_snapshot_path_token(runtime_channel)
            / _safe_fair25d_snapshot_path_token(trace_id)
        )
        bootstrap_services(get_container())
        result = _replay_stock_selection_history_for_days(
            trading_days=list(selected_days),
            trader_types=list(_FORMAL_TEAM_TRADER_TYPES),
            snapshot_out_dir=snapshot_root,
            overwrite=False,
            progress_path=None,
            symbol_service_provider=get_unified_symbol_service,
        )
        written = _dict_or_empty(result.get("written"))
        failed_days = _int_or_default(result.get("failed_days"))
        complete = (
            bool(result.get("success"))
            and failed_days == 0
            and _int_or_default(written.get("sl")) == len(selected_days)
        )
        return {
            "status": "ok" if complete else "error",
            "reason": "" if complete else "current_selector_snapshot_rebuild_incomplete",
            "snapshot_root": str(snapshot_root).replace("\\", "/"),
            "selected_days": list(selected_days),
            "written": dict(written),
            "failed_days": failed_days,
            "replay": dict(result),
            "facts_only": True,
        }
    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS as exc:
        return {
            "status": "error",
            "reason": f"current_selector_snapshot_rebuild_error:{type(exc).__name__}",
            "error": str(exc),
            "facts_only": True,
        }


def _build_fair25d_baseline_refresh_plan(*, task: DataUpdateTask) -> JsonDict:
    try:
        from zservices.trading.calendar_service import get_calendar_service
        from zservices.trading.trading_plan_offline_evaluation_service import OUT_LAST

        explicit_as_of = _parse_iso_date(task.metadata.get("as_of_date"))
        reference_day = explicit_as_of or date.today()
        upper_day = reference_day if explicit_as_of is not None else reference_day - timedelta(days=1)
        start_day = upper_day - timedelta(days=160)
        trading_days = get_calendar_service().get_trading_dates(
            start_day.isoformat(),
            upper_day.isoformat(),
        )
        # latest_only evaluates the latest fully executable plan day, one day
        # before the replay request end. Generate one extra plan day so the
        # mature fair25d window still has 25 canonical plan artifacts.
        required_generation_days = 26
        if len(trading_days) < required_generation_days:
            return {
                "should_generate": False,
                "reason": "trading_calendar_insufficient_for_fair25d_generation",
                "trading_days_count": int(len(trading_days)),
                "facts_only": True,
            }
        latest_completed_day = str(trading_days[-1])
        selected_days = list(trading_days[-required_generation_days:])
        max_stale = _int_or_default(task.metadata.get("max_stale_trading_days"), 3)

        production_payload = _try_read_json_dict(OUT_LAST)
        production_required = _offline_eval_has_required_weight_evidence(
            payload=production_payload,
            trader_types=list(_FORMAL_TEAM_TRADER_TYPES),
            horizons=[25],
        )
        production_window_end = str(production_payload.get("window_end") or "")
        production_lag = _evidence_window_lag_trading_days(
            trading_days=trading_days,
            latest_completed_day=latest_completed_day,
            window_end=production_window_end,
        )
        force_rerun = bool(task.metadata.get("force_rerun", False))
        if (
            not force_rerun
            and bool(production_required.get("ok"))
            and production_lag is not None
            and production_lag <= max_stale
        ):
            return {
                "should_generate": False,
                "reason": "production_fair25d_current_enough",
                "latest_completed_trading_day": latest_completed_day,
                "production_window_end": production_window_end,
                "production_lag_trading_days": int(production_lag),
                "max_stale_trading_days": int(max_stale),
                "facts_only": True,
            }

        research = _find_latest_research_current_incumbents_fair25d()
        research_usable = str(research.get("status") or "") == "ok"
        research_window_end = str(research.get("window_end") or "")
        research_lag = _evidence_window_lag_trading_days(
            trading_days=trading_days,
            latest_completed_day=latest_completed_day,
            window_end=research_window_end,
        )
        if not force_rerun and research_usable and research_lag is not None and research_lag <= max_stale:
            return {
                "should_generate": False,
                "reason": "research_current_incumbents_fair25d_current_enough",
                "latest_completed_trading_day": latest_completed_day,
                "research_window_end": research_window_end,
                "research_lag_trading_days": int(research_lag),
                "max_stale_trading_days": int(max_stale),
                "research": dict(research),
                "primary_production_fair25d": {
                    "status": "insufficient_or_stale",
                    "window_end": production_window_end,
                    "lag_trading_days": production_lag,
                    "required_weight_evidence": dict(production_required),
                },
                "facts_only": True,
            }

        return _build_fair25d_generate_plan_payload(
            task=task,
            latest_completed_day=latest_completed_day,
            selected_days=selected_days,
            production_window_end=production_window_end,
            production_lag=production_lag,
            production_required=production_required,
            research=research,
            research_lag=research_lag,
            max_stale=max_stale,
        )
    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS as exc:
        return {
            "should_generate": False,
            "reason": f"fair25d_baseline_refresh_precheck_error:{type(exc).__name__}",
            "error": str(exc),
            "facts_only": True,
        }


def _execute_trading_plan_fair25d_baseline_refresh(
    *, task: DataUpdateTask, trace_id: str
) -> JsonDict:
    plan = _build_fair25d_baseline_refresh_plan(task=task)
    out: JsonDict = {
        "generated": False,
        "precheck": dict(plan),
        "facts_only": True,
    }
    if not bool(plan.get("should_generate")):
        out["skipped"] = True
        out["reason"] = str(plan.get("reason") or "")
        task.metadata["trading_plan_fair25d_baseline_refresh"] = dict(out)
        return out

    try:
        from zservices.trading.max_position_size_offline_compare_service import (
            build_research_account_snapshots,
        )
        from zservices.trading.replay.index_service import generate_production_aligned_replay_report
        from zservices.trading.trading_plan_offline_evaluation_service import OUT_LAST

        selected_days = [str(x) for x in _list_or_empty(plan.get("selected_days"))]
        if len(selected_days) < 25:
            out["reason"] = "selected_days_insufficient_for_25d"
            task.metadata["trading_plan_fair25d_baseline_refresh"] = dict(out)
            return out
        window_end = str(plan.get("window_end") or selected_days[-1])
        selector_snapshots = _rebuild_current_selector_snapshots_for_fair25d(
            selected_days=selected_days,
            runtime_channel=str(plan.get("runtime_channel") or ""),
            trace_id=str(trace_id),
        )
        out["selector_snapshots"] = dict(selector_snapshots)
        selector_snapshot_root = str(selector_snapshots.get("snapshot_root") or "")
        if str(selector_snapshots.get("status") or "") != "ok" or not selector_snapshot_root:
            out["reason"] = str(
                selector_snapshots.get("reason") or "current_selector_snapshot_rebuild_incomplete"
            )
            task.metadata["trading_plan_fair25d_baseline_refresh"] = dict(out)
            return out
        account_snapshots = build_research_account_snapshots(
            days=list(selected_days),
            initial_cash=_float_or_default(plan.get("research_initial_cash"), 200000.0),
            fp_sha12=f"f25d{window_end.replace('-', '')}",
            base_dir="runtime_data/research_accounts",
        )
        account_snapshot_root = str(account_snapshots.get("account_snapshot_root") or "")
        if not account_snapshot_root:
            out["reason"] = "research_account_snapshot_root_missing"
            out["account_snapshots"] = dict(account_snapshots)
            task.metadata["trading_plan_fair25d_baseline_refresh"] = dict(out)
            return out

        replay = generate_production_aligned_replay_report(
            start_date=str(plan.get("window_start") or selected_days[0]),
            end_date=window_end,
            trader_types=list(_FORMAL_TEAM_TRADER_TYPES),
            horizons=[25],
            replay_mode="rebuild_all_with_current_incumbents",
            window_sampling="latest_only",
            snapshot_root=selector_snapshot_root,
            account_snapshot_root=account_snapshot_root,
            write_reports=True,
            write_last=False,
            write_history=True,
            cleanup_history=False,
            refresh_derived=False,
            dry_run=False,
            prepare_only=False,
            use_resume=True,
            request_source="scheduler.trading_plan_fair25d_baseline_refresh",
            runtime_channel=str(plan.get("runtime_channel") or ""),
            alignment_mode="formal-current",
            evaluation_seat_allocation_mode="equal_seat",
            trace_id=str(trace_id),
        )
        status = str(replay.get("status") or "").strip().lower()
        replay_succeeded = status in {"ok", "success"}
        out.update(
            {
                "generated": replay_succeeded,
                "status": str(replay.get("status") or ""),
                "reason": str(replay.get("reason") or ""),
                "window_end": window_end,
                "runtime_channel": str(plan.get("runtime_channel") or ""),
                "account_snapshots": dict(account_snapshots),
                "replay_report_path": str(_dict_or_empty(replay.get("artifacts")).get("last") or ""),
                "replay_summary": str(replay.get("summary") or ""),
            }
        )
        if replay_succeeded:
            verified_research = _find_latest_research_current_incumbents_fair25d()
            replay_artifacts = _dict_or_empty(replay.get("artifacts"))
            replay_runtime_path = str(replay_artifacts.get("runtime_status") or "").strip()
            if replay_runtime_path:
                expected_runtime_path = Path(replay_runtime_path)
            else:
                expected_runtime_path = (
                    Path("runtime_data")
                    / f"{_RESEARCH_FAIR25D_RUNTIME_PREFIX}{str(plan.get('runtime_channel') or '')}.json"
                )
            verified_runtime_path = str(verified_research.get("runtime_path") or "").replace("\\", "/")
            if (
                str(verified_research.get("status") or "") == "ok"
                and verified_runtime_path == str(expected_runtime_path).replace("\\", "/")
            ):
                out["artifact_cleanup"] = _purge_superseded_research_fair25d_artifacts(
                    runtime_root=Path("runtime_data"),
                    keep_runtime_path=Path(verified_runtime_path),
                    keep_replay_last_path=Path(str(verified_research.get("replay_last_path") or "")),
                )
            else:
                out["artifact_cleanup"] = {
                    "status": "skipped",
                    "reason": "new_research_fair25d_not_verified_as_current",
                    "facts_only": True,
                }
            if _task_was_timed_out(task):
                out["arbitration_weights_refresh"] = {
                    "generated": False,
                    "reason": "scheduler_timeout_before_downstream_refresh",
                    "facts_only": True,
                }
                task.metadata["trading_plan_fair25d_baseline_refresh"] = dict(out)
                return out
            _refresh_arbitration_weights_after_offline_eval(
                task=task,
                report=_try_read_json_dict(OUT_LAST),
                trace_id=trace_id,
                trader_types=list(_FORMAL_TEAM_TRADER_TYPES),
            )
        else:
            # A locked or failed replay produced no fresh fair25d evidence. Keep the
            # existing weight SSOT intact instead of triggering an equal-weight fallback.
            out["arbitration_weights_refresh"] = {
                "generated": False,
                "reason": f"replay_not_successful:{status or 'unknown'}",
                "facts_only": True,
            }
        task.metadata["trading_plan_fair25d_baseline_refresh"] = dict(out)
        return out
    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS as exc:
        out.update(
            {
                "generated": False,
                "reason": f"fair25d_baseline_refresh_error:{type(exc).__name__}",
                "error": str(exc),
            }
        )
        task.metadata["trading_plan_fair25d_baseline_refresh"] = dict(out)
        return out


def _refresh_arbitration_weights_after_offline_eval(
    *,
    task: DataUpdateTask,
    report: Mapping[str, object],
    trace_id: str,
    trader_types: list[str],
) -> JsonDict:
    """Refresh the formal arbitration-weights latest from the freshly written offline_eval SSOT."""
    diag: JsonDict = {
        "generated": False,
        "facts_only": True,
        "trader_types": list(trader_types),
    }
    try:
        from zservices.trading.trading_plan_generation_service import (
            load_trader_weights_from_offline_eval,
            try_build_trading_plan_generation_config_from_ssot,
        )

        cfg = try_build_trading_plan_generation_config_from_ssot()
        window_end = str(report.get("window_end") or "").strip()
        if not window_end:
            diag["reason"] = "offline_eval_missing_window_end"
            return diag
        weights_last_override = str(
            getattr(cfg, "arbitration_weights_last_path_override", "") or ""
        ).strip()
        weights_last_path = (
            weights_last_override
            if weights_last_override
            else "runtime_data/trading_plan_arbitration_weights_last.json"
        )
        current_weights_payload = _try_read_json_dict(weights_last_path)
        current_weights = _dict_or_empty(current_weights_payload.get("weights"))
        current_weight_keys = {str(k) for k in current_weights.keys()}
        required_weight_keys = {str(k) for k in trader_types}
        fresh_report_run_id = str(report.get("run_id") or "").strip()
        current_meta = _dict_or_empty(current_weights_payload.get("meta"))
        current_source_meta = _dict_or_empty(current_meta.get("source_meta"))
        current_report_paths = (
            str(current_meta.get("report_path") or ""),
            str(current_source_meta.get("offline_eval_report_path") or ""),
        )
        # A same-day replay may be rebuilt after the incumbent, selector, or plan contract
        # changes. Date equality alone must not preserve weights derived from its predecessor.
        current_report_identity_matches = not fresh_report_run_id or any(
            fresh_report_run_id in path for path in current_report_paths
        )
        required_weight_evidence = _offline_eval_has_required_weight_evidence(
            payload=report,
            trader_types=list(trader_types),
            horizons=[
                int(getattr(cfg, "offline_eval_horizon", 25) or 25),
            ],
        )
        if (
            str(current_weights_payload.get("window_end") or "").strip() == window_end
            and str(current_weights_payload.get("as_of_date") or "").strip() == window_end
            and str(current_weights_payload.get("mode") or "").strip() == "offline_eval_applied"
            and required_weight_keys.issubset(current_weight_keys)
            and bool(required_weight_evidence.get("ok"))
            and current_report_identity_matches
        ):
            diag.update(
                {
                    "generated": False,
                    "window_end": window_end,
                    "mode": str(current_weights_payload.get("mode") or ""),
                    "reason": "arbitration_weights_already_current",
                    "path": weights_last_path,
                }
            )
            task.metadata["trading_plan_arbitration_weights_refresh"] = dict(diag)
            return diag
        weights, weights_diag = load_trader_weights_from_offline_eval(
            cfg=cfg,
            trader_types=list(trader_types),
            as_of_date=window_end,
            market_env_trader_suggestions=None,
        )
        diag.update(
            {
                "generated": bool(str((weights_diag or {}).get("mode") or "") == "offline_eval_applied"),
                "window_end": window_end,
                "weights": dict(weights or {}),
                "mode": str((weights_diag or {}).get("mode") or ""),
                "reason": str((weights_diag or {}).get("reason") or ""),
                "artifacts": _dict_or_empty((weights_diag or {}).get("artifacts")),
            }
        )
        task.metadata["trading_plan_arbitration_weights_refresh"] = dict(diag)
        return diag
    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS as exc:
        diag.update(
            {
                "generated": False,
                "reason": f"error:{exc}",
                "trace_id": str(trace_id or ""),
            }
        )
        task.metadata["trading_plan_arbitration_weights_refresh"] = dict(diag)
        return diag


def _maybe_backfill_recent_trader_plans_for_offline_eval(
    *,
    task: DataUpdateTask,
    precheck: Mapping[str, object] | None,
) -> JsonDict:
    """在离线评估前，只补最近窗口里"已有选股快照但缺 trader plan"的缺口。"""
    diag: JsonDict = {
        "enabled": False,
        "ran": False,
        "reason": "",
        "facts_only": True,
    }
    metadata = task.metadata if isinstance(task.metadata, dict) else {}
    enabled = bool(metadata.get("auto_backfill_missing_trader_plans", True))
    diag["enabled"] = bool(enabled)
    if not enabled:
        diag["reason"] = "disabled"
        return diag

    window_end = str((precheck or {}).get("latest_plan_window_end") or "").strip()
    if not window_end:
        diag["reason"] = "missing_window_end"
        return diag

    try:
        from zservices.trading.trading_plan_backfill_service import (
            DEFAULT_BACKFILL_TRADER_TYPES,
            backfill_missing_trader_plans,
        )

        raw_traders = metadata.get("plan_backfill_trader_types")
        trader_types = [
            str(item).strip()
            for item in (raw_traders if isinstance(raw_traders, list) else list(DEFAULT_BACKFILL_TRADER_TYPES))
            if str(item).strip()
        ]
        horizon_trading_days = _int_or_default(metadata.get("plan_backfill_horizon_trading_days"), 60)
        plan_root = str(metadata.get("plan_root") or "reports/trader_plans")
        snapshot_root = str(metadata.get("snapshot_root") or "runtime_data/stock_selection_history")
        account_snapshot_root = metadata.get("account_snapshot_root")
        result = backfill_missing_trader_plans(
            plan_root=plan_root,
            snapshot_root=snapshot_root,
            account_snapshot_root=str(account_snapshot_root) if account_snapshot_root is not None else None,
            start_date=None,
            end_date=window_end,
            horizon_trading_days=horizon_trading_days,
            trader_types=trader_types,
            dry_run=False,
        )
        diag.update(
            {
                "ran": True,
                "reason": "ok",
                "plan_root": plan_root.replace("\\", "/"),
                "snapshot_root": snapshot_root.replace("\\", "/"),
                "window_end": window_end,
                "horizon_trading_days": int(horizon_trading_days),
                "trader_types": list(trader_types),
                "considered_days": int(result.considered_days),
                "days_with_missing_snapshot": int(result.days_with_missing_snapshot),
                "missing_files_total": int(result.missing_files_total),
                "missing_files_by_trader": dict(result.missing_files_by_trader),
                "files_written": int(result.files_written),
                "errors": int(result.errors),
            }
        )
        return diag
    except OFFLINE_EVAL_BACKFILL_EXCEPTIONS as exc:
        diag.update(
            {
                "ran": True,
                "reason": f"error:{exc}",
                "error": str(exc),
            }
        )
        return diag


def _refresh_fix_jiaqiang_downstream_evidence_after_offline_eval(
    *,
    task: DataUpdateTask,
    trace_id: str,
    refresh_context: str,
) -> JsonDict:
    """Refresh facts-only downstream evidence after weekly offline-eval state changes."""

    items: JsonDict = {}
    summary: JsonDict = {
        "generated": True,
        "facts_only": True,
        "refresh_context": str(refresh_context or ""),
        "trace_id": str(trace_id or ""),
        "items": items,
    }

    try:
        from zservices.preflight.profit_path_diagnostics_service import generate_profit_path_diagnostics

        profit_path = generate_profit_path_diagnostics(
            scene_type="official_offline_eval_latest",
            write=True,
        )
        artifacts = _dict_or_empty(profit_path.get("artifacts"))
        item = {
            "generated": True,
            "status": str(profit_path.get("status") or ""),
            "scene_type": str(profit_path.get("scene_type") or "official_offline_eval_latest"),
            "window_end": str(profit_path.get("window_end") or ""),
            "output_path": str(artifacts.get("last_path") or "runtime_data/profit_path_diagnostics_last.json"),
            "scene_last_path": str(
                artifacts.get("scene_last_path")
                or "runtime_data/profit_path_diagnostics_scene_last/official_offline_eval_latest.json"
            ),
        }
        task.metadata["profit_path_diagnostics"] = item
        items["profit_path_diagnostics"] = item
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - best effort
        item = {"generated": False, "error": str(exc)}
        task.metadata["profit_path_diagnostics"] = item
        items["profit_path_diagnostics"] = item

    try:
        from zservices.preflight.fix_jiaqiang_stage1_rootcause_service import (
            generate_fix_jiaqiang_stage1_rootcause_report,
        )

        rootcause = generate_fix_jiaqiang_stage1_rootcause_report(write=True)
        artifacts = _dict_or_empty(rootcause.get("artifacts"))
        homogeneity = _dict_or_empty(rootcause.get("homogeneity_section"))
        readiness = _dict_or_empty(homogeneity.get("trader_style_divergence_review_readiness"))
        stage2_split = _dict_or_empty(rootcause.get("stage2_split"))
        rl_closure_readiness = _dict_or_empty(rootcause.get("rl_closure_readiness"))
        item = {
            "generated": True,
            "status": str(rootcause.get("status") or ""),
            "output_path": str(
                artifacts.get("last_path") or "runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json"
            ),
            "stage2_split_decision": str(stage2_split.get("decision") or ""),
            "trader_style_divergence_readiness": str(readiness.get("status") or ""),
            "official_latest_symbol_count_total": _int_or_default(
                readiness.get("official_latest_symbol_count_total")
            ),
            "rl_closure_readiness_status": str(rl_closure_readiness.get("status") or ""),
        }
        task.metadata["fix_jiaqiang_stage1_rootcause"] = item
        items["fix_jiaqiang_stage1_rootcause"] = item
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - best effort
        item = {"generated": False, "error": str(exc)}
        task.metadata["fix_jiaqiang_stage1_rootcause"] = item
        items["fix_jiaqiang_stage1_rootcause"] = item

    try:
        from zservices.preflight.context_hub_manifest_service import generate_context_hub_manifest

        manifest = generate_context_hub_manifest(write=True)
        item = {
            "generated": True,
            "status": str(manifest.get("status") or ""),
            "as_of_date": str(manifest.get("as_of_date") or ""),
            "output_path": "runtime_data/context_hub/manifest/context_hub_last.json",
            "missing_required_assets": _list_or_empty(manifest.get("missing_required_assets")),
        }
        task.metadata["context_hub_manifest"] = item
        items["context_hub_manifest"] = item
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover - best effort
        item = {"generated": False, "error": str(exc)}
        task.metadata["context_hub_manifest"] = item
        items["context_hub_manifest"] = item

    task.metadata["fix_jiaqiang_downstream_evidence_refresh"] = summary
    return summary


def _record_offline_eval_skipped_metadata(
    *,
    task: DataUpdateTask,
    precheck: Mapping[str, object],
    force_rerun: bool,
) -> None:
    task.metadata["trading_plan_offline_eval"] = {
        "generated": False,
        "skipped": True,
        "reason": str(precheck.get("reason") or ""),
        "latest_plan_window_end": precheck.get("latest_plan_window_end"),
        "last_offline_eval_window_end": precheck.get("last_offline_eval_window_end"),
        "force_rerun": force_rerun,
    }


def _refresh_weekly_evidence_progress_metadata(*, task: DataUpdateTask) -> None:
    try:
        from zservices.preflight.weekly_evidence_progress_service import (
            OUT_LAST as PROGRESS_LAST,
            generate_weekly_evidence_progress_report,
        )

        progress = generate_weekly_evidence_progress_report(write=True)
        summ_p = _dict_or_empty(progress.get("summary"))
        task.metadata["weekly_evidence_progress"] = {
            "generated": True,
            "output_path": str(PROGRESS_LAST).replace("\\", "/"),
            "unique_window_ends": _int_or_default(summ_p.get("unique_window_ends")),
            "weeks_remaining": _int_or_default(summ_p.get("weeks_remaining")),
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["weekly_evidence_progress"] = {
            "generated": False,
            "error": str(exc),
        }


def _refresh_raw_snapshot_coverage_audit_metadata(*, task: DataUpdateTask) -> None:
    try:
        from zservices.preflight.raw_snapshot_coverage_audit_service import (
            OUT_LAST_DEFAULT as RAW_SNAPSHOT_COVERAGE_LAST,
            generate_raw_snapshot_coverage_audit_report,
        )

        lookback_years = _float_or_default(
            task.metadata.get("raw_snapshot_coverage_lookback_years"),
            3.0,
        )
        audit = generate_raw_snapshot_coverage_audit_report(
            lookback_years=lookback_years,
            write=True,
        )
        summ = _dict_or_empty(audit.get("summary"))
        task.metadata["raw_snapshot_coverage_audit"] = {
            "generated": True,
            "output_path": str(RAW_SNAPSHOT_COVERAGE_LAST).replace("\\", "/"),
            "status": str(audit.get("status") or ""),
            "missing_required_total": _int_or_default(summ.get("missing_required_total")),
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["raw_snapshot_coverage_audit"] = {
            "generated": False,
            "error": str(exc),
        }


def _refresh_d1d2_evidence_chain_metadata(
    *,
    task: DataUpdateTask,
    as_of_date: object,
    use_list_helper: bool,
) -> None:
    try:
        from zservices.preflight.d1d2_evidence_chain_service import (
            OUT_LAST as D1D2_LAST,
            generate_d1d2_evidence_chain_report,
            summarize_d1d2_evidence_chain_issues,
        )

        as_of = str(as_of_date or "").strip() or None
        d1d2 = generate_d1d2_evidence_chain_report(
            plan_root=str(task.metadata.get("plan_root") or "reports/trader_plans"),
            offline_eval_last="runtime_data/trading_plan_offline_eval_last.json",
            as_of_date=as_of,
            write=True,
        )
        issues = summarize_d1d2_evidence_chain_issues(d1d2 if isinstance(d1d2, dict) else {})
        hard_missing = issues.get("hard_missing")
        warnings = issues.get("warnings")
        task.metadata["d1d2_evidence_chain"] = {
            "generated": True,
            "output_path": str(D1D2_LAST).replace("\\", "/"),
            "as_of_date": issues.get("as_of_date"),
            "hard_failed": bool(issues.get("hard_failed")),
            "hard_missing": _list_or_empty(hard_missing) if use_list_helper else list(hard_missing or []),
            "warnings": _list_or_empty(warnings) if use_list_helper else list(warnings or []),
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["d1d2_evidence_chain"] = {
            "generated": False,
            "error": str(exc),
        }


def _refresh_skipped_offline_eval_evidence(
    *,
    task: DataUpdateTask,
    precheck: Mapping[str, object],
    trace_id: str,
) -> None:
    _refresh_weekly_evidence_progress_metadata(task=task)
    _refresh_raw_snapshot_coverage_audit_metadata(task=task)
    _refresh_d1d2_evidence_chain_metadata(
        task=task,
        as_of_date=precheck.get("latest_plan_window_end"),
        use_list_helper=True,
    )
    _refresh_fix_jiaqiang_downstream_evidence_after_offline_eval(
        task=task,
        trace_id=trace_id,
        refresh_context="offline_eval_skipped_same_window",
    )


def _refresh_local_data_coverage_metadata(
    *,
    task: DataUpdateTask,
    report: Mapping[str, object],
    horizons: list[int],
) -> None:
    try:
        from zservices.preflight.local_data_coverage_service import (
            OUT_LAST as COVERAGE_LAST,
            generate_local_stock_daily_coverage_report,
        )

        window_end = str(report.get("window_end") or "").strip()
        max_h = max(horizons) if horizons else 60
        cov = generate_local_stock_daily_coverage_report(
            end_date=window_end,
            lookback_trading_days=int(max_h),
            sample_limit=_int_or_default(task.metadata.get("coverage_sample_limit"), 200),
            write=True,
        )
        stock_daily = _dict_or_empty(cov.get("stock_daily"))
        inputs = _dict_or_empty(cov.get("inputs"))
        task.metadata["local_data_coverage"] = {
            "generated": True,
            "output_path": str(COVERAGE_LAST).replace("\\", "/"),
            "ok": bool(stock_daily.get("ok")),
            "end_date": str(inputs.get("end_date") or window_end),
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["local_data_coverage"] = {
            "generated": False,
            "error": str(exc),
        }


def _refresh_paper_trading_feedback_metadata(*, task: DataUpdateTask) -> None:
    try:
        from zservices.preflight.paper_trading_feedback_service import (
            OUT_LAST_DEFAULT as PAPER_FEEDBACK_LAST,
            generate_paper_trading_feedback_report,
        )

        pf = generate_paper_trading_feedback_report(write=True)
        paper = _dict_or_empty(pf.get("paper"))
        task.metadata["paper_trading_feedback"] = {
            "generated": True,
            "output_path": str(PAPER_FEEDBACK_LAST).replace("\\", "/"),
            "status": str(pf.get("status") or ""),
            "window_end": str(paper.get("window_end") or ""),
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["paper_trading_feedback"] = {
            "generated": False,
            "error": str(exc),
        }


def _refresh_invisible_mainline_scan_metadata(*, task: DataUpdateTask) -> None:
    try:
        from zservices.preflight.invisible_mainline_scan_service import (
            OUT_LAST as INVISIBLE_SCAN_LAST,
            generate_invisible_mainline_scan_report,
        )

        scan = generate_invisible_mainline_scan_report(write=True)
        summary = _dict_or_empty(scan.get("summary"))
        task.metadata["invisible_mainline_scan"] = {
            "generated": True,
            "output_path": str(INVISIBLE_SCAN_LAST).replace("\\", "/"),
            "status": str(scan.get("status") or ""),
            "suspicious_findings": _int_or_default(summary.get("suspicious_findings")),
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["invisible_mainline_scan"] = {
            "generated": False,
            "error": str(exc),
        }


def _refresh_import_surface_audit_metadata(*, task: DataUpdateTask) -> None:
    try:
        from zservices.preflight.import_surface_audit_service import (
            OUT_LAST as IMPORT_SURFACE_AUDIT_LAST,
            generate_import_surface_audit_report,
        )

        import_surface_audit = generate_import_surface_audit_report(write=True)
        summ_a = _dict_or_empty(import_surface_audit.get("summary"))
        task.metadata["import_surface_audit"] = {
            "generated": True,
            "output_path": str(IMPORT_SURFACE_AUDIT_LAST).replace("\\", "/"),
            "status": str(import_surface_audit.get("status") or ""),
            "scripts_import_findings": _int_or_default(summ_a.get("scripts_import_findings")),
            "shim_import_findings": _int_or_default(summ_a.get("shim_import_findings")),
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["import_surface_audit"] = {
            "generated": False,
            "error": str(exc),
        }


def _record_generated_offline_eval_metadata(
    *,
    self_obj: _TradingPlanOfflineEvalHost,
    task: DataUpdateTask,
    trace_id: str,
    out_last: object,
    report: Mapping[str, object],
    horizons: list[int],
) -> None:
    evo_diag = self_obj._try_record_offline_eval_to_evolution_monitor(
        trace_id=trace_id,
        offline_eval_last_path=out_last,
        preferred_horizon=_int_or_default(task.metadata.get("preferred_horizon"), 60),
    )
    task.metadata["trading_plan_offline_eval"] = {
        "generated": True,
        "output_path": str(out_last).replace("\\", "/"),
        "generated_at": report.get("generated_at"),
        "window_end": report.get("window_end"),
        "horizons": horizons,
        "summary": str(report.get("summary") or ""),
        "evolution_monitor": evo_diag,
    }


def _record_retired_maintenance_metadata(*, task: DataUpdateTask) -> None:
    task.metadata["trading_policy_tuning"] = {
        "generated": False,
        "status": "skipped",
        "reason": "trading_policy_tuning_default_refresh_retired",
        "explicit_refresh_entrypoints": [
            "tools/submit_trading_policy_tuning_batch_request.py",
            "tools/diagnostics/weekly_governance_review.py",
        ],
    }
    task.metadata["position_sizing_posterior"] = {
        "generated": False,
        "status": "skipped",
        "reason": "bayes_kelly_default_maintenance_retired",
        "explicit_refresh_entrypoints": [
            "tools/update_position_sizing_posterior_once.py",
        ],
    }
    task.metadata["market_env_trader_weight_policy"] = {
        "generated": False,
        "status": "skipped",
        "reason": "market_env_trader_policy_default_refresh_retired",
        "explicit_refresh_entrypoints": [],
    }


def _refresh_score_return_calibration_metadata(*, task: DataUpdateTask) -> None:
    try:
        from zservices.trading.score_return_calibration_service import (
            OUT_LAST as SCORE_RET_LAST,
            generate_score_return_calibration_report,
        )

        rep = generate_score_return_calibration_report(write=True)
        diag = _dict_or_empty(rep.get("diagnostics"))
        task.metadata["score_return_calibration"] = {
            "generated": True,
            "output_path": str(SCORE_RET_LAST).replace("\\", "/"),
            "status": str(diag.get("status") or ""),
            "reason": str(diag.get("reason") or ""),
            "window_end": rep.get("window_end"),
            "n_windows": _int_or_default(diag.get("n_windows")),
            "n_samples_total": _int_or_default(diag.get("n_samples_total")),
            "ready_for_governed_enforce": bool(diag.get("ready_for_governed_enforce")),
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["score_return_calibration"] = {
            "generated": False,
            "error": str(exc),
        }


def _apply_paper_auto_evolution_metadata(*, task: DataUpdateTask) -> None:
    try:
        from zservices.trading.paper_auto_evolution_service import (
            ACTIVE_POLICY_PATH,
            STATE_LAST_PATH,
            maybe_apply_paper_auto_evolution,
        )

        if str(task.metadata.get("schedule_job_id") or "") == "trading_plan_offline_eval":
            ae = maybe_apply_paper_auto_evolution(write=True)
            ae_gates = _dict_or_empty(ae.get("gates"))
            ae_decision = _dict_or_empty(ae.get("decision"))
            task.metadata["paper_auto_evolution"] = {
                "ran": True,
                "status": str(ae.get("status") or ""),
                "window_end": ae.get("window_end"),
                "active_policy_path": str(ACTIVE_POLICY_PATH).replace("\\", "/"),
                "state_last_path": str(STATE_LAST_PATH).replace("\\", "/"),
                "decision": ae_decision or None,
                "gates_ok": bool(ae_gates.get("ok")) if ae_gates else None,
            }
        else:
            task.metadata["paper_auto_evolution"] = {
                "ran": False,
                "skipped": True,
                "reason": "not_scheduled_job",
            }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["paper_auto_evolution"] = {
            "ran": False,
            "error": str(exc),
        }


def _refresh_trading_policy_chain_evidence_metadata(*, task: DataUpdateTask) -> None:
    try:
        from zservices.trading.trading_policy_chain_evidence_service import (
            OUT_LAST as TP_CHAIN_LAST,
            generate_trading_policy_chain_evidence_report,
        )

        rep = generate_trading_policy_chain_evidence_report(write=True)
        task.metadata["trading_policy_chain_evidence"] = {
            "generated": True,
            "output_path": str(TP_CHAIN_LAST).replace("\\", "/"),
            "status": str(rep.get("status") or "success"),
            "consistency": rep.get("consistency") if isinstance(rep.get("consistency"), dict) else None,
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["trading_policy_chain_evidence"] = {
            "generated": False,
            "error": str(exc),
        }


def _refresh_promotion_evidence_metadata(*, task: DataUpdateTask) -> None:
    try:
        from zservices.trading.promotion_evidence_service import (
            OUT_LAST as PROMOTION_LAST,
            generate_promotion_evidence_report,
        )

        pe = generate_promotion_evidence_report(write=True)
        rec = _dict_or_empty(pe.get("recommendation"))
        task.metadata["promotion_evidence"] = {
            "generated": True,
            "output_path": str(PROMOTION_LAST).replace("\\", "/"),
            "decision": str(rec.get("decision") or ""),
            "status": str(rec.get("status") or ""),
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["promotion_evidence"] = {
            "generated": False,
            "error": str(exc),
        }


def _apply_paper_risk_management_promotion_metadata(*, task: DataUpdateTask) -> None:
    try:
        from zservices.trading.paper_risk_management_promotion_service import (
            ACTIVE_OVERRIDE_PATH as RISK_ACTIVE_OVERRIDE_PATH,
            STATE_LAST_PATH as RISK_STATE_LAST_PATH,
            maybe_apply_paper_risk_management_promotion,
        )

        if str(task.metadata.get("schedule_job_id") or "") == "trading_plan_offline_eval":
            rp = maybe_apply_paper_risk_management_promotion(write=True)
            gates = _dict_or_empty(rp.get("gates"))
            decision = _dict_or_empty(rp.get("decision"))
            task.metadata["paper_risk_management_promotion"] = {
                "ran": True,
                "status": str(rp.get("status") or ""),
                "active_override_path": str(RISK_ACTIVE_OVERRIDE_PATH).replace("\\", "/"),
                "state_last_path": str(RISK_STATE_LAST_PATH).replace("\\", "/"),
                "tier": str(gates.get("tier") or ""),
                "reason": str(decision.get("reason") or ""),
            }
        else:
            task.metadata["paper_risk_management_promotion"] = {
                "ran": False,
                "skipped": True,
                "reason": "not_scheduled_job",
            }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["paper_risk_management_promotion"] = {
            "ran": False,
            "error": str(exc),
        }


def _refresh_generated_offline_eval_evidence(
    *,
    self_obj: _TradingPlanOfflineEvalHost,
    task: DataUpdateTask,
    trace_id: str,
    out_last: object,
    report: Mapping[str, object],
    horizons: list[int],
) -> None:
    _refresh_local_data_coverage_metadata(task=task, report=report, horizons=list(horizons))
    _refresh_raw_snapshot_coverage_audit_metadata(task=task)
    _refresh_d1d2_evidence_chain_metadata(
        task=task,
        as_of_date=report.get("window_end"),
        use_list_helper=False,
    )
    _refresh_paper_trading_feedback_metadata(task=task)
    _refresh_invisible_mainline_scan_metadata(task=task)
    _refresh_import_surface_audit_metadata(task=task)
    _record_generated_offline_eval_metadata(
        self_obj=self_obj,
        task=task,
        trace_id=trace_id,
        out_last=out_last,
        report=report,
        horizons=list(horizons),
    )
    _record_retired_maintenance_metadata(task=task)
    _refresh_score_return_calibration_metadata(task=task)
    _apply_paper_auto_evolution_metadata(task=task)
    _refresh_trading_policy_chain_evidence_metadata(task=task)
    _refresh_promotion_evidence_metadata(task=task)
    _apply_paper_risk_management_promotion_metadata(task=task)
    _refresh_weekly_evidence_progress_metadata(task=task)
    _refresh_fix_jiaqiang_downstream_evidence_after_offline_eval(
        task=task,
        trace_id=trace_id,
        refresh_context="offline_eval_generated",
    )


def _enqueue_review_case_pack_followup(
    *,
    self_obj: _TradingPlanOfflineEvalHost,
    task: DataUpdateTask,
    report: Mapping[str, object],
) -> None:
    try:
        review_case_pack_task_id = self_obj.create_task(
            DataUpdateTaskType.REVIEW_CASE_PACK,
            priority=TaskPriority.LOW,
            metadata={
                "as_of_date": str(report.get("window_end") or ""),
                "source_lane": "real",
                "trigger_source": "trading_plan_offline_eval",
                "upstream_offline_eval_task_id": str(task.task_id),
            },
        )
        task.metadata["review_case_pack_followup"] = {
            "created": True,
            "task_id": str(review_case_pack_task_id),
        }
    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["review_case_pack_followup"] = {
            "created": False,
            "error": str(exc),
        }


def _prepare_offline_eval_precheck(
    *,
    task: DataUpdateTask,
    out_last: object,
    should_generate_new_offline_eval: Callable[..., Mapping[str, object]],
) -> tuple[list[int], object, list[str], bool, JsonDict]:
    horizons = _resolve_offline_eval_horizons(task_metadata=dict(task.metadata))
    task.metadata["trading_plan_offline_eval_horizons"] = list(horizons)
    trader_types = task.metadata.get("trader_types")
    weight_trader_types = list(_FORMAL_TEAM_TRADER_TYPES)

    force_rerun = bool(task.metadata.get("force_rerun"))
    precheck = should_generate_new_offline_eval(force_rerun=force_rerun)
    precheck, required_weight_evidence = _maybe_force_regenerate_for_required_weight_evidence(
        precheck=dict(precheck),
        offline_eval_last_path=out_last,
        trader_types=list(weight_trader_types),
        horizons=list(horizons),
    )
    if required_weight_evidence is not None:
        task.metadata["trading_plan_offline_eval_required_weight_evidence"] = dict(
            required_weight_evidence
        )
    task.metadata["trading_plan_offline_eval_precheck"] = dict(precheck)
    return horizons, trader_types, weight_trader_types, force_rerun, precheck


def _execute_trading_plan_offline_eval(
    self: _TradingPlanOfflineEvalHost, task: DataUpdateTask, trace_id: str
) -> bool:
    """只承载 current-incumbents fair25d 研究基线补洞，不执行历史生产计划回放。"""
    try:
        if str(task.metadata.get("schedule_job_id") or "") == "trading_plan_fair25d_baseline_refresh":
            _execute_trading_plan_fair25d_baseline_refresh(task=task, trace_id=trace_id)
            return True
        task.metadata["retired_legacy_offline_eval"] = {
            "skipped": True,
            "reason": "historical_production_plan_replay_retired",
        }
        logger.info("[%s] 跳过已退役的历史生产计划回放", trace_id)
        return True

    except TRADING_PLAN_OFFLINE_EVAL_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["trading_plan_offline_eval"] = {
            "generated": False,
            "error": str(exc),
        }
        logger.warning(
            "[%s] TradingPlan 离线评估证据任务失败（不阻塞生产链路）: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        return True


def _execute_weekly_governance_review(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    """周评审一键治理产物（facts-only, monitoring-only；不改变交易行为）。

    说明：
    - 这是"汇总/复盘"任务，不应阻塞生产链路；失败也应返回 True（仅记录 metadata）。
    - 输出为 SSOT：runtime_data/weekly_governance_review_last.json（+history）。
    """
    try:
        from zservices.preflight.weekly_governance_review_service import (
            OUT_LAST,
            generate_weekly_governance_review_report,
        )

        # Allow small knobs via task metadata (contract-first; keep bounded).
        hz = _int_or_default(task.metadata.get("policy_tuning_horizon_trading_days"), 60)
        max_files = _int_or_default(task.metadata.get("walk_forward_max_files"), 80)
        ctx = {
            "trace_id": str(trace_id),
            "schedule_job_id": str(task.metadata.get("schedule_job_id") or ""),
        }

        rep = generate_weekly_governance_review_report(
            policy_tuning_horizon_trading_days=hz,
            walk_forward_max_files=max_files,
            write=True,
            context=ctx,
        )
        task.metadata["weekly_governance_review"] = {
            "generated": True,
            "output_path": str(OUT_LAST).replace("\\", "/"),
            "status": str(rep.get("status") or ""),
            "window_end": str(rep.get("window_end") or ""),
            "artifacts": rep.get("artifacts") if isinstance(rep.get("artifacts"), dict) else {},
        }
        logger.info(
            "[%s] 周评审治理产物生成完成: output=%s status=%s window_end=%s",
            trace_id,
            str(OUT_LAST).replace("\\", "/"),
            str(rep.get("status") or ""),
            str(rep.get("window_end") or ""),
        )
        return True

    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata["weekly_governance_review"] = {
            "generated": False,
            "error": str(exc),
        }
        logger.warning(
            "[%s] 周评审治理产物任务失败（不阻塞生产链路）: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        return True


def _load_offline_eval_monitor_report(
    *,
    offline_eval_last_path: object,
    diag: JsonDict,
) -> JsonDict | None:
    import json
    from pathlib import Path

    last_path = Path(str(offline_eval_last_path))
    if not last_path.exists():
        diag["reason"] = "offline_eval_last_missing"
        return None
    raw = last_path.read_text(encoding="utf-8").strip()
    if not raw:
        diag["reason"] = "offline_eval_last_empty"
        return None
    report = json.loads(raw)
    if not isinstance(report, dict):
        diag["reason"] = "offline_eval_last_invalid_json"
        return None
    return cast(JsonDict, report)


def _offline_eval_generation_from_window_end(window_end: str) -> int | None:
    if not (window_end and len(window_end) == 10 and window_end[4] == "-" and window_end[7] == "-"):
        return None
    try:
        return int(window_end.replace("-", ""))
    except (TypeError, ValueError, OverflowError):
        return None


def _pick_offline_eval_candidate_metrics(
    *,
    results: Mapping[str, object],
    trader_type: str,
    preferred_horizon: int,
) -> tuple[JsonDict | None, JsonDict]:
    pick_diag: JsonDict = {"picked": False, "reason": "", "horizon": None}
    for h in [preferred_horizon, 60, 20, 5]:
        key = f"{trader_type}__{int(h)}"
        per = results.get(key)
        if not isinstance(per, dict):
            continue
        cand = per.get("candidate")
        if not isinstance(cand, dict):
            continue
        metrics = cand.get("metrics")
        if not isinstance(metrics, dict):
            continue
        if not bool(metrics.get("success", False)):
            pick_diag["picked"] = False
            pick_diag["reason"] = str(metrics.get("reason") or "candidate_failed")
            pick_diag["horizon"] = int(h)
            continue
        pick_diag["picked"] = True
        pick_diag["reason"] = ""
        pick_diag["horizon"] = int(h)
        return cast(JsonDict, metrics), pick_diag
    if not pick_diag.get("reason"):
        pick_diag["reason"] = "candidate_metrics_not_found"
    return None, pick_diag


def _record_offline_eval_monitor_results(
    *,
    evo: _EvolutionMonitorRecorderLike,
    report: Mapping[str, object],
    results: Mapping[str, object],
    generation: int,
    window_end: str,
    preferred_horizon: int,
    trace_id: str,
) -> tuple[list[str], dict[str, object]]:
    from share.types.business_types import TraderType

    recorded: list[str] = []
    failures: dict[str, object] = {}
    trader_types = [TraderType.STABLE, TraderType.TREND, TraderType.OPPORTUNISTIC, TraderType.EXPLORER]
    for tt in trader_types:
        trader_key = tt.value
        metrics, pick = _pick_offline_eval_candidate_metrics(
            results=results,
            trader_type=trader_key,
            preferred_horizon=preferred_horizon,
        )
        if metrics is None:
            failures[trader_key] = pick
            continue

        fitness_val = metrics.get("sharpe_ratio")
        if fitness_val is None:
            fitness_val = metrics.get("total_return")

        record: dict[str, object] = {
            "generation": int(generation),
            "strategy_name": "trading_plan_signals",
            "trader_type": trader_key,
            "timestamp": str(report.get("generated_at") or ""),
            "fitness": fitness_val,
            "total_return": metrics.get("total_return"),
            "sharpe_ratio": metrics.get("sharpe_ratio"),
            "volatility": metrics.get("volatility"),
            "max_drawdown": metrics.get("max_drawdown"),
            "profit_factor": metrics.get("profit_factor"),
            "win_rate": metrics.get("win_rate"),
            "trade_count": metrics.get("trade_count"),
            "source": "trading_plan_offline_eval_last",
            "window_end": window_end,
            "picked": pick,
            "trace_id": trace_id,
        }
        evo.record_generation_performance(trader_key, int(generation), record)
        recorded.append(trader_key)
    return recorded, failures


def _try_record_offline_eval_to_evolution_monitor(
    self: object,
    *,
    trace_id: str,
    offline_eval_last_path: object,
    preferred_horizon: int,
) -> dict[str, object]:
    """把离线评估 SSOT 的真实指标写入 evolution_monitor（监控事实，不改变交易行为）。

    关键约束：
    - 仅从"已落盘 SSOT 文件"读取输入，避免内存对象与落盘事实不一致；
    - 不造假：candidate 指标缺失或失败时不写入（仅在 diagnostics 返回）。
    """
    diag: dict[str, object] = {
        "recorded": False,
        "reason": "",
        "preferred_horizon": int(preferred_horizon),
        "recorded_trader_types": [],
    }
    try:
        from zservices.governance.evolution_monitor_service import (
            EvolutionMonitorService,
        )

        report = _load_offline_eval_monitor_report(
            offline_eval_last_path=offline_eval_last_path,
            diag=diag,
        )
        if report is None:
            return diag

        try:
            # 关键约束：不依赖 Web/UI 进程的 DI 注册；直接基于本地 SSOT 文件写入监控事实。
            evo = EvolutionMonitorService()
        except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:
            diag["reason"] = f"evolution_monitor_init_failed: {exc}"
            return diag

        window_end = str(report.get("window_end") or "").strip()
        generation = _offline_eval_generation_from_window_end(window_end)
        if generation is None:
            diag["reason"] = "offline_eval_missing_window_end"
            return diag

        results = report.get("results")
        if not isinstance(results, dict) or not results:
            diag["reason"] = "offline_eval_missing_results"
            return diag

        recorded, failures = _record_offline_eval_monitor_results(
            evo=evo,
            report=report,
            results=cast(Mapping[str, object], results),
            generation=int(generation),
            window_end=window_end,
            preferred_horizon=int(preferred_horizon),
            trace_id=trace_id,
        )

        diag["recorded_trader_types"] = recorded
        if recorded:
            diag["recorded"] = True
            diag["generation"] = int(generation)
            diag["window_end"] = window_end
        if failures:
            diag["failures"] = failures
            if not recorded:
                diag["reason"] = "no_trader_metrics_recorded"
        return diag

    except BEST_EFFORT_EVIDENCE_EXCEPTIONS as exc:  # pragma: no cover
        diag["recorded"] = False
        diag["reason"] = f"error: {exc}"
        return diag
