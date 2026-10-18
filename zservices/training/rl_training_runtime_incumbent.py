"""
文件路径：zservices/training/rl_training_runtime_incumbent.py
文件名：rl_training_runtime_incumbent.py
文件职责：
- 承接 `rl_training_runtime.py` 中 incumbent 候选解析与 shadow reset policy helper；
- 约束 registry current 优先级，阻止 research/formal 训练静默续训 historical fallback incumbent。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol


class _ReadJsonDictFn(Protocol):
    def __call__(self, path: str | Path) -> JsonDict | None: ...


class _FindBestIncumbentModelFn(Protocol):
    def __call__(
        self,
        store: object,
        trader_type: str,
        *,
        required_signature: Mapping[str, object] | None = None,
        require_quality_gate: bool = True,
        require_evidence_gate: bool = True,
        compare_score_weights: dict[str, float] | None = None,
    ) -> JsonDict | None: ...


class _SafeStrFn(Protocol):
    def __call__(self, value: object, default: str = "") -> str: ...


class _SafeFloatFn(Protocol):
    def __call__(self, value: object, default: float | None = None) -> float | None: ...


class _SafeIntFn(Protocol):
    def __call__(self, value: object, default: int | None = None) -> int | None: ...


class _ClampUnitFloatFn(Protocol):
    def __call__(self, value: object, default: float = 0.0) -> float: ...


class _FilterHistoryByTraderFn(Protocol):
    def __call__(self, history: JsonRows, trader_type: str) -> JsonRows: ...


class _LoadHistoryEntriesFn(Protocol):
    def __call__(self, history_path: Path) -> JsonRows: ...


class _CountRecentStreakFn(Protocol):
    def __call__(
        self,
        history: JsonRows,
        *,
        predicate: Callable[[JsonDict], bool],
    ) -> int: ...


class _LoadSelectionSymbolsFromArtifactFn(Protocol):
    def __call__(self, artifact_path: str, *, key: str) -> list[str]: ...


class _ComputeSymbolSetOverlapRatioFn(Protocol):
    def __call__(self, current_symbols: list[str], incumbent_symbols: list[str]) -> float | None: ...

_DIAGNOSTIC_FALLBACK_REQUEST_PURPOSES = {
    "same_pool_paired_control",
    "diagnostic_only",
    "shadow_reset_candidate_observation_only",
    "shadow_reset_diagnostic",
}
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _safe_float_or_default(safe_float_fn: _SafeFloatFn, value: object, default: float) -> float:
    resolved = safe_float_fn(value, default)
    return float(resolved) if resolved is not None else float(default)


def _safe_int_or_default(safe_int_fn: _SafeIntFn, value: object, default: int) -> int:
    resolved = safe_int_fn(value, default)
    return int(resolved) if resolved is not None else int(default)


def _coerce_int_or_zero(value: object) -> int:
    if not isinstance(value, (int, float, str, bytes, bytearray)):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _coerce_float_or_none(value: object) -> float | None:
    if not isinstance(value, (int, float, str, bytes, bytearray)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _signature_matches(candidate: Mapping[str, object], required_signature: Mapping[str, object] | None) -> bool:
    if not isinstance(required_signature, Mapping) or not required_signature:
        return True
    for key, expected in required_signature.items():
        if expected in (None, "", [], {}):
            continue
        candidate_value = candidate.get(key)
        if key == "training_symbol_holdout_scope" and candidate_value in (None, ""):
            candidate_value = "stage1_only_v1"
        if candidate_value != expected:
            return False
    return True


def _is_training_step_timing_only_mismatch(
    candidate: Mapping[str, object],
    required_signature: Mapping[str, object],
) -> bool:
    key = "training_step_timing_semantics"
    expected = required_signature.get(key)
    if expected in (None, "") or candidate.get(key) == expected:
        return False
    required_without_timing = {
        str(name): value
        for name, value in required_signature.items()
        if str(name) != key
    }
    return _signature_matches(candidate, required_without_timing)


def _is_reward_contract_only_mismatch(
    candidate: Mapping[str, object],
    required_signature: Mapping[str, object],
) -> bool:
    key = "reward_contract_version"
    expected = required_signature.get(key)
    if expected in (None, "") or candidate.get(key) == expected:
        return False
    required_without_reward = {
        str(name): value
        for name, value in required_signature.items()
        if str(name) != key
    }
    return _signature_matches(candidate, required_without_reward)


def _is_known_execution_contract_mismatch(
    candidate: Mapping[str, object],
    required_signature: Mapping[str, object],
) -> bool:
    migration_keys = {
        "training_step_timing_semantics",
        "reward_contract_version",
        "training_calendar_semantics",
    }
    mismatched_keys = {
        key
        for key in migration_keys
        if required_signature.get(key) not in (None, "")
        and candidate.get(key) != required_signature.get(key)
    }
    if not mismatched_keys or (len(mismatched_keys) == 1 and "training_calendar_semantics" not in mismatched_keys):
        return False
    required_without_migration = {
        str(name): value
        for name, value in required_signature.items()
        if str(name) not in migration_keys
    }
    return _signature_matches(candidate, required_without_migration)


def _evaluate_fallback_incumbent_continue_guard(
    *,
    meta: Mapping[str, object],
    incumbent_source: str,
    disable_incumbent_continue: bool,
) -> JsonDict:
    schedule_mode = str(meta.get("schedule_mode") or meta.get("mode") or "").strip().lower()
    training_release_lane = str(meta.get("training_release_lane") or "").strip().lower()
    request_purpose = str(meta.get("request_purpose") or "").strip().lower()
    schedule_meta = _dict_or_empty(meta.get("__schedule_meta__"))
    diagnostic_kind = str(
        (schedule_meta or {}).get("diagnostic_kind") or meta.get("diagnostic_kind") or ""
    ).strip().lower()
    fallback_source = str(incumbent_source or "").strip()
    fallback_detected = "fallback_best_eligible" in fallback_source.lower()
    diagnostic_only = (
        bool(meta.get("diagnostic_only"))
        or bool((schedule_meta or {}).get("diagnostic_only"))
        or request_purpose in _DIAGNOSTIC_FALLBACK_REQUEST_PURPOSES
        or diagnostic_kind in _DIAGNOSTIC_FALLBACK_REQUEST_PURPOSES
    )
    out = {
        "applicable": False,
        "blocked": False,
        "status": "not_applicable",
        "reason": "",
        "fallback_source": str(fallback_source),
        "schedule_mode": str(schedule_mode),
        "training_release_lane": str(training_release_lane),
        "request_purpose": str(request_purpose),
        "diagnostic_only": bool(diagnostic_only),
        "disable_incumbent_continue": bool(disable_incumbent_continue),
    }
    if not fallback_detected:
        out["reason"] = "no_fallback_incumbent_source"
        return out

    out["applicable"] = True
    if bool(disable_incumbent_continue):
        out["status"] = "not_applicable_continue_disabled"
        out["reason"] = "incumbent_continue_disabled"
        return out

    if training_release_lane == "research_only":
        out["blocked"] = True
        out["status"] = "blocked_research_only_lane"
        out["reason"] = "research_only_lane_requires_registry_current_incumbent"
        return out

    if bool(diagnostic_only):
        out["status"] = "allowed_diagnostic_only"
        out["reason"] = "diagnostic_only_lane_allows_historical_fallback_compare"
        return out

    if schedule_mode == "formal":
        out["blocked"] = True
        out["status"] = "blocked_formal_lane"
        out["reason"] = "formal_lane_requires_registry_current_incumbent"
        return out

    out["blocked"] = True
    out["status"] = "blocked_non_diagnostic_lane"
    out["reason"] = "non_diagnostic_lanes_require_registry_current_incumbent"
    return out


def _should_exclude_fallback_incumbent_from_compare(
    *,
    meta: Mapping[str, object],
    incumbent_source: str,
) -> JsonDict:
    schedule_mode = str(meta.get("schedule_mode") or meta.get("mode") or "").strip().lower()
    training_release_lane = str(meta.get("training_release_lane") or "").strip().lower()
    request_purpose = str(meta.get("request_purpose") or "").strip().lower()
    schedule_meta = _dict_or_empty(meta.get("__schedule_meta__"))
    diagnostic_kind = str(
        (schedule_meta or {}).get("diagnostic_kind") or meta.get("diagnostic_kind") or ""
    ).strip().lower()
    fallback_source = str(incumbent_source or "").strip()
    fallback_detected = "fallback_best_eligible" in fallback_source.lower()
    diagnostic_only = (
        bool(meta.get("diagnostic_only"))
        or bool((schedule_meta or {}).get("diagnostic_only"))
        or request_purpose in _DIAGNOSTIC_FALLBACK_REQUEST_PURPOSES
        or diagnostic_kind in _DIAGNOSTIC_FALLBACK_REQUEST_PURPOSES
    )
    excluded = bool(fallback_detected and not diagnostic_only)
    reason = "no_fallback_incumbent_source"
    if excluded:
        reason = "historical_fallback_incumbent_excluded_from_compare"
    elif fallback_detected:
        reason = "diagnostic_only_lane_allows_historical_fallback_compare"
    return {
        "fallback_detected": bool(fallback_detected),
        "diagnostic_only": bool(diagnostic_only),
        "excluded": bool(excluded),
        "allowed": bool(not excluded),
        "schedule_mode": str(schedule_mode),
        "training_release_lane": str(training_release_lane),
        "request_purpose": str(request_purpose),
        "incumbent_source": str(fallback_source),
        "reason": str(reason),
    }


def _incumbent_candidate_is_formal_eligible(
    candidate: Mapping[str, object] | None,
    *,
    read_json_dict_fn: _ReadJsonDictFn,
    diagnostic_exceptions: tuple[type[BaseException], ...],
    allow_registry_current_adoption: bool = False,
) -> bool:
    if not isinstance(candidate, dict):
        return False
    if not str(candidate.get("artifact_id") or "").strip():
        return False

    metadata: JsonDict = {}
    if isinstance(candidate.get("metadata"), Mapping):
        metadata = dict(candidate.get("metadata") or {})
    else:
        manifest_path = str(candidate.get("manifest_path") or "").strip()
        manifest: object | None = None
        if manifest_path:
            try:
                manifest = read_json_dict_fn(Path(manifest_path))
            except diagnostic_exceptions:
                manifest = None
        if isinstance(manifest, Mapping) and isinstance(manifest.get("metadata"), Mapping):
            metadata = _dict_or_empty(manifest.get("metadata"))

    if not metadata:
        return True

    if metadata.get("registry_write_enabled") is False:
        if bool(allow_registry_current_adoption) and _candidate_has_registry_current_adoption_evidence(candidate):
            return True
        return False

    lifecycle = str(metadata.get("observation_schema_lifecycle") or "").strip().lower()
    if lifecycle and lifecycle != "formal":
        return False

    request_purpose = str(metadata.get("request_purpose") or "").strip().lower()
    if request_purpose in {
        "same_pool_paired_control",
        "diagnostic_only",
        "shadow_reset_candidate_observation_only",
    }:
        return False

    if bool(metadata.get("__paired_same_pool_diagnostic__")):
        return False

    schedule_meta = metadata.get("__schedule_meta__") if isinstance(metadata.get("__schedule_meta__"), dict) else {}
    if isinstance(schedule_meta, dict) and bool(schedule_meta.get("diagnostic_only")):
        return False

    return True


def _candidate_has_registry_current_adoption_evidence(candidate: Mapping[str, object]) -> bool:
    promotion = _dict_or_empty(candidate.get("promotion_decision"))
    if promotion.get("promoted") is not True:
        return False
    if promotion.get("model_gate_passed") is False:
        return False
    summary = _dict_or_empty(candidate.get("summary"))
    if summary.get("quality_gate_passed") is not True:
        return False
    if summary.get("evidence_gate_passed") is not True:
        return False
    formal_reference_eval = _dict_or_empty(candidate.get("formal_reference_eval"))
    if str(formal_reference_eval.get("alignment_mode") or "").strip() != "formal-current":
        return _candidate_has_summary_backed_formal_reference_evidence(candidate, promotion)
    plan_coverage = _coerce_float_or_none(formal_reference_eval.get("plan_coverage_ratio"))
    return bool(plan_coverage is not None and plan_coverage >= 1.0)


def _candidate_has_summary_backed_formal_reference_evidence(
    candidate: Mapping[str, object],
    promotion: Mapping[str, object],
) -> bool:
    summary = _dict_or_empty(candidate.get("summary"))
    coverage = _coerce_float_or_none(summary.get("plan_coverage_ratio"))
    if coverage is None or coverage < 1.0:
        return False
    if not str(summary.get("formal_reference_eval_report_path") or "").strip():
        return False
    if not str(summary.get("window_start") or "").strip() or not str(summary.get("window_end") or "").strip():
        return False
    challenger_summary = _dict_or_empty(promotion.get("challenger_compare_summary"))
    if str(challenger_summary.get("status") or "").strip().lower() != "ready":
        return False
    challenger_coverage = _coerce_float_or_none(challenger_summary.get("plan_coverage_ratio"))
    if challenger_coverage is None or challenger_coverage < 1.0:
        return False
    artifact_id = str(candidate.get("artifact_id") or "").strip()
    challenger_artifact_id = str(
        promotion.get("challenger_artifact_id")
        or challenger_summary.get("artifact_id")
        or ""
    ).strip()
    return bool(artifact_id and challenger_artifact_id == artifact_id)


def _merge_missing_summary_fields(base: Mapping[str, object], supplement: Mapping[str, object]) -> JsonDict:
    out = dict(base or {})
    for key, value in dict(supplement or {}).items():
        existing = out.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            out[key] = _merge_missing_summary_fields(existing, value)
            continue
        if key not in out or existing in (None, "", [], {}):
            out[key] = dict(value) if isinstance(value, dict) else value
    return out


def _extract_candidate_summary_from_manifest(manifest: Mapping[str, object]) -> JsonDict:
    if not isinstance(manifest, Mapping):
        return {}
    metrics = _dict_or_empty(manifest.get("metrics"))
    compare = _dict_or_empty(metrics.get("compare"))
    promotion_decision = _dict_or_empty(compare.get("promotion_decision"))
    metadata = _dict_or_empty(manifest.get("metadata"))
    for candidate in (
        promotion_decision.get("challenger_compare_summary"),
        metadata.get("compare_summary"),
        compare.get("challenger_summary"),
    ):
        if isinstance(candidate, dict) and candidate:
            return dict(candidate)
    return {}


def _resolve_manifest_eval_window_days(manifest: Mapping[str, object]) -> int:
    if not isinstance(manifest, Mapping):
        return 0
    metrics = _dict_or_empty(manifest.get("metrics"))
    compare = _dict_or_empty(metrics.get("compare"))
    promotion_decision = _dict_or_empty(compare.get("promotion_decision"))
    compare_window = _dict_or_empty(promotion_decision.get("compare_window"))
    curriculum = _dict_or_empty(compare_window.get("curriculum_window_plan"))
    for raw in (
        curriculum.get("long_cycle_window_days"),
        compare_window.get("window_days"),
        manifest.get("window_days"),
    ):
        value = _coerce_int_or_zero(raw)
        if value > 0:
            return value
    return 0


def _resolve_band_member_days(window_key: str) -> tuple[int, ...]:
    mapping = {
        "band_5d": (4, 5, 6),
        "band_10d": (8, 9, 10, 11, 12),
        "band_20d": (18, 19, 20, 21, 22),
        "band_60d": (55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65),
    }
    return tuple(mapping.get(str(window_key), ()))


def _build_band_summary_from_raw_windows(summary: Mapping[str, object], *, window_key: str) -> JsonDict:
    member_days = _resolve_band_member_days(window_key)
    if not member_days:
        return {}
    raw_summaries = _dict_or_empty(summary.get("trader_window_eval_summaries"))
    member_nodes: JsonRows = []
    for day in member_days:
        node = raw_summaries.get(f"window_{int(day)}d")
        if isinstance(node, dict):
            member_nodes.append(dict(node))
    if not member_nodes:
        return {}
    numeric_metric_keys = (
        "profitability_mean",
        "profitability_after_fee",
        "risk_adjusted_return_mean",
        "max_drawdown_mean",
        "win_rate_mean",
        "trade_win_rate_mean",
        "turnover_cost_ratio",
    )
    out: JsonDict = {
        "label": str(window_key),
        "window_days": int(member_days[len(member_days) // 2]),
        "min_window_days": int(member_days[0]),
        "max_window_days": int(member_days[-1]),
        "member_window_days": list(member_days),
        "status": "ready",
    }
    for metric_key in numeric_metric_keys:
        values: list[float] = []
        for node in member_nodes:
            raw_metric = node.get(metric_key)
            if isinstance(raw_metric, (int, float)):
                values.append(float(raw_metric))
        if values:
            out[metric_key] = float(sum(values) / float(len(values)))
    if isinstance(out.get("profitability_after_fee"), (int, float)):
        member_labels = [
            f"{int(day)}d"
            for day in member_days
            if isinstance(raw_summaries.get(f"window_{int(day)}d"), dict)
        ]
        out["profitability_after_fee_source"] = f"band_mean[{','.join(member_labels)}]_manifest_backfill"
    return out


def _backfill_window_profitability_fields_from_manifest(
    summary: Mapping[str, object],
    *,
    manifest: Mapping[str, object],
) -> JsonDict:
    del manifest
    out = dict(summary or {})
    raw_windows = _dict_or_empty(out.get("trader_window_eval_summaries"))
    band_windows = _dict_or_empty(out.get("trader_window_band_eval_summaries"))

    def _ensure_fee_from_mean(node: Mapping[str, object], *, source_prefix: str) -> JsonDict:
        patched = dict(node or {})
        if not isinstance(patched.get("profitability_after_fee"), (int, float)):
            profitability_mean = patched.get("profitability_mean")
            if isinstance(profitability_mean, (int, float)):
                patched["profitability_after_fee"] = float(profitability_mean)
                patched["profitability_after_fee_source"] = f"{source_prefix}.profitability_mean_manifest_backfill"
        return patched

    if raw_windows:
        patched_raw: JsonDict = {}
        for key, node in raw_windows.items():
            if not isinstance(node, dict):
                continue
            patched_raw[str(key)] = _ensure_fee_from_mean(dict(node), source_prefix=f"trader_window_eval_summaries.{key}")
        out["trader_window_eval_summaries"] = patched_raw
        raw_windows = patched_raw

    if band_windows:
        patched_band: JsonDict = {}
        for key, node in band_windows.items():
            if not isinstance(node, dict):
                continue
            patched_band[str(key)] = _ensure_fee_from_mean(
                dict(node),
                source_prefix=f"trader_window_band_eval_summaries.{key}",
            )
        out["trader_window_band_eval_summaries"] = patched_band
        band_windows = patched_band

    if raw_windows:
        patched_band = dict(band_windows or {})
        for band_key in ("band_5d", "band_10d", "band_20d", "band_60d"):
            if isinstance(patched_band.get(band_key), dict):
                continue
            band_node = _build_band_summary_from_raw_windows(out, window_key=band_key)
            if band_node:
                patched_band[band_key] = band_node
        if patched_band:
            out["trader_window_band_eval_summaries"] = patched_band
            band_windows = patched_band

    if not isinstance(out.get("approx_window_profitability_after_fee_20d"), (int, float)):
        band_20d = _dict_or_empty(band_windows.get("band_20d"))
        profitability_after_fee = band_20d.get("profitability_after_fee")
        if isinstance(profitability_after_fee, (int, float)):
            out["approx_window_profitability_after_fee_20d"] = float(profitability_after_fee)
            out["approx_window_profitability_after_fee_20d_source"] = (
                "trader_window_band_eval_summaries.band_20d.profitability_after_fee_manifest_backfill"
            )
            out.setdefault(
                "approx_window_profitability_after_fee_20d_window_min_days",
                _coerce_int_or_zero(band_20d.get("min_window_days")) or 18,
            )
            out.setdefault(
                "approx_window_profitability_after_fee_20d_window_max_days",
                _coerce_int_or_zero(band_20d.get("max_window_days")) or 22,
            )

    return out


def _hydrate_incumbent_candidate(
    candidate: Mapping[str, object] | None,
    *,
    read_json_dict_fn: _ReadJsonDictFn,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict | None:
    if not isinstance(candidate, Mapping):
        return None
    out = dict(candidate)
    manifest_path = str(out.get("manifest_path") or "").strip()
    if not manifest_path:
        return out
    try:
        manifest = read_json_dict_fn(Path(manifest_path))
    except diagnostic_exceptions:
        return out
    if not isinstance(manifest, Mapping):
        return out
    manifest_summary = _extract_candidate_summary_from_manifest(manifest)
    merged_summary = _merge_missing_summary_fields(
        _dict_or_empty(out.get("summary")),
        manifest_summary,
    )
    if merged_summary:
        merged_summary = _backfill_window_profitability_fields_from_manifest(merged_summary, manifest=manifest)
        eval_metrics = _dict_or_empty(manifest.get("metrics"))
        eval_summary = _dict_or_empty(eval_metrics.get("eval"))
        if eval_summary:
            merged_summary = _merge_missing_summary_fields(merged_summary, eval_summary)
        out["summary"] = dict(merged_summary)
    if not str(out.get("trader_type") or "").strip():
        trader_type = str(manifest.get("trader_type") or "").strip()
        if trader_type:
            out["trader_type"] = trader_type
    return out


def _resolve_incumbent_candidate(
    *,
    store: object,
    runtime_dir: Path,
    trader_type: str,
    required_signature: Mapping[str, object],
    compare_cfg: Mapping[str, object],
    allow_registry_signature_mismatch_for_compare: bool = False,
    build_incumbent_registry_path_fn: Callable[[Path], Path],
    load_incumbent_registry_fn: Callable[[Path], Mapping[str, object]],
    find_best_incumbent_model_fn: _FindBestIncumbentModelFn,
    read_json_dict_fn: _ReadJsonDictFn,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> tuple[JsonDict | None, str]:
    registry_path = build_incumbent_registry_path_fn(runtime_dir)
    registry = load_incumbent_registry_fn(registry_path)
    incumbents = _dict_or_empty(registry.get("incumbents"))
    current_raw = incumbents.get(str(trader_type))
    current = dict(current_raw) if isinstance(current_raw, dict) else None
    registry_rejection_reason = ""
    if isinstance(current, dict):
        signature = _dict_or_empty(current.get("signature"))
        signature_matches = _signature_matches(signature, required_signature)
        has_artifact_id = bool(str(current.get("artifact_id") or "").strip())
        formal_eligible = _incumbent_candidate_is_formal_eligible(
            current,
            read_json_dict_fn=read_json_dict_fn,
            diagnostic_exceptions=diagnostic_exceptions,
            allow_registry_current_adoption=True,
        )
        if signature_matches and has_artifact_id and formal_eligible:
            return (
                _hydrate_incumbent_candidate(
                    dict(current),
                    read_json_dict_fn=read_json_dict_fn,
                    diagnostic_exceptions=diagnostic_exceptions,
                ),
                "registry",
            )
        if (
            has_artifact_id
            and formal_eligible
            and _is_known_execution_contract_mismatch(signature, required_signature)
        ):
            return (
                _hydrate_incumbent_candidate(
                    dict(current),
                    read_json_dict_fn=read_json_dict_fn,
                    diagnostic_exceptions=diagnostic_exceptions,
                ),
                "registry_execution_contract_mismatch_compare_only",
            )
        if (
            has_artifact_id
            and formal_eligible
            and _is_training_step_timing_only_mismatch(signature, required_signature)
        ):
            return (
                _hydrate_incumbent_candidate(
                    dict(current),
                    read_json_dict_fn=read_json_dict_fn,
                    diagnostic_exceptions=diagnostic_exceptions,
                ),
                "registry_training_step_timing_mismatch_compare_only",
            )
        if (
            has_artifact_id
            and formal_eligible
            and _is_reward_contract_only_mismatch(signature, required_signature)
        ):
            return (
                _hydrate_incumbent_candidate(
                    dict(current),
                    read_json_dict_fn=read_json_dict_fn,
                    diagnostic_exceptions=diagnostic_exceptions,
                ),
                "registry_reward_contract_mismatch_compare_only",
            )
        if has_artifact_id and formal_eligible and bool(allow_registry_signature_mismatch_for_compare):
            # Scratch candidates may intentionally change the model contract. Keep the
            # registry champion as the paired policy RAW baseline, but never load it for continuation.
            return (
                _hydrate_incumbent_candidate(
                    dict(current),
                    read_json_dict_fn=read_json_dict_fn,
                    diagnostic_exceptions=diagnostic_exceptions,
                ),
                "registry_signature_mismatch_compare_only",
            )
        if not signature_matches:
            registry_rejection_reason = "registry_signature_mismatch"
        elif not has_artifact_id:
            registry_rejection_reason = "registry_missing_artifact_id"
        elif not formal_eligible:
            registry_rejection_reason = "registry_formal_ineligible"

    weights = _dict_or_empty(compare_cfg.get("weights"))
    compare_score_weights = {
        str(key): float(value)
        for key, value in weights.items()
        if isinstance(value, (int, float))
    } or None
    best = find_best_incumbent_model_fn(
        store,
        trader_type,
        required_signature=required_signature,
        require_quality_gate=True,
        require_evidence_gate=True,
        compare_score_weights=compare_score_weights,
    )
    if isinstance(best, Mapping) and _incumbent_candidate_is_formal_eligible(
        best,
        read_json_dict_fn=read_json_dict_fn,
        diagnostic_exceptions=diagnostic_exceptions,
    ):
        return (
            _hydrate_incumbent_candidate(
                dict(best),
                read_json_dict_fn=read_json_dict_fn,
                diagnostic_exceptions=diagnostic_exceptions,
            ),
            f"{registry_rejection_reason}_fallback_best_eligible" if registry_rejection_reason else "fallback_best_eligible",
        )
    return None, str(registry_rejection_reason or "none")


def _resolve_forced_continue_candidate(
    *,
    meta: Mapping[str, object],
    required_signature: Mapping[str, object],
    safe_str_fn: _SafeStrFn,
    read_json_dict_fn: _ReadJsonDictFn,
) -> tuple[JsonDict | None, str]:
    artifact_id = safe_str_fn(meta.get("force_continue_artifact_id"))
    if not artifact_id:
        return None, "none"
    manifest_path = safe_str_fn(meta.get("force_continue_manifest_path"))
    source = safe_str_fn(meta.get("force_continue_source")) or "forced_continue_artifact"
    manifest = read_json_dict_fn(Path(manifest_path)) if manifest_path else None
    if not isinstance(manifest, Mapping):
        return None, "forced_continue_manifest_missing"
    manifest_metadata = _dict_or_empty(manifest.get("metadata")) if isinstance(manifest, Mapping) else {}
    signature = _dict_or_empty(manifest_metadata.get("model_compatibility_signature"))
    if required_signature and not signature:
        return None, "forced_continue_signature_missing"
    if signature and not _signature_matches(signature, required_signature):
        return None, "forced_continue_incompatible"

    stages = _dict_or_empty(manifest.get("stages"))
    artifact_node = _dict_or_empty(stages.get("artifact"))
    manifest_artifact_id = safe_str_fn(artifact_node.get("artifact_id"))
    if not manifest_artifact_id:
        return None, "forced_continue_artifact_identity_missing"
    artifact_identity_values = [manifest_artifact_id]
    top_level_artifact_id = safe_str_fn(manifest.get("artifact_id"))
    if top_level_artifact_id:
        artifact_identity_values.append(top_level_artifact_id)
    metrics = _dict_or_empty(manifest.get("metrics"))
    compare = _dict_or_empty(metrics.get("compare"))
    for promotion in (
        _dict_or_empty(compare.get("promotion_decision")),
        _dict_or_empty(manifest_metadata.get("promotion_decision")),
    ):
        mirrored_artifact_id = safe_str_fn(promotion.get("challenger_artifact_id"))
        if mirrored_artifact_id:
            artifact_identity_values.append(mirrored_artifact_id)
    if any(value != artifact_id for value in artifact_identity_values):
        return None, "forced_continue_artifact_id_mismatch"

    manifest_run_id = safe_str_fn(manifest.get("run_id"))
    if not manifest_run_id:
        return None, "forced_continue_run_identity_missing"
    run_identity_values = [Path(manifest_path).parent.name]
    metadata_run_id = safe_str_fn(manifest_metadata.get("run_id"))
    if metadata_run_id:
        run_identity_values.append(metadata_run_id)
    if any(value != manifest_run_id for value in run_identity_values):
        return None, "forced_continue_run_id_mismatch"

    expected_trader_type = safe_str_fn(required_signature.get("trader_type"))
    manifest_trader_type = safe_str_fn(manifest.get("trader_type"))
    if not expected_trader_type or not manifest_trader_type:
        return None, "forced_continue_trader_identity_missing"
    trader_identity_values = [manifest_trader_type]
    for mirrored_trader_type in (
        safe_str_fn(manifest_metadata.get("trader_type")),
        safe_str_fn(signature.get("trader_type")),
    ):
        if mirrored_trader_type:
            trader_identity_values.append(mirrored_trader_type)
    if any(value != expected_trader_type for value in trader_identity_values):
        return None, "forced_continue_trader_mismatch"

    compare_meta = manifest_metadata
    challenger_summary = _extract_candidate_summary_from_manifest(manifest)
    compare_score = _coerce_float_or_none(compare_meta.get("compare_score"))
    candidate = {
        "artifact_id": str(artifact_id),
        "run_id": str(manifest_run_id),
        "trader_type": str(manifest_trader_type),
        "manifest_path": str(manifest_path),
        "signature": dict(signature or {}),
        "summary": dict(challenger_summary or {}),
        "compare_score": float(compare_score or 0.0),
    }
    hydrated = _hydrate_incumbent_candidate(
        candidate,
        read_json_dict_fn=read_json_dict_fn,
        diagnostic_exceptions=(OSError, TypeError, ValueError, AttributeError, KeyError),
    )
    return hydrated, str(source)


def _evaluate_bootstrap_incumbent_decision(
    *,
    incumbent_candidate: Mapping[str, object] | None,
    incumbent_source: str,
    promotion_decision: Mapping[str, object],
    challenger_summary: Mapping[str, object],
    evidence_gate: Mapping[str, object],
    training_mode: str,
    meta: Mapping[str, object],
    safe_float_fn: _SafeFloatFn,
) -> JsonDict:
    _ = training_mode
    floor_profitability = _safe_float_or_default(safe_float_fn, meta.get("bootstrap_min_profitability"), -0.20)
    floor_max_drawdown = _safe_float_or_default(safe_float_fn, meta.get("bootstrap_min_max_drawdown"), -0.35)
    require_evidence_gate = bool(meta.get("bootstrap_require_evidence_gate", True))
    floor = {
        "min_profitability": float(floor_profitability),
        "min_max_drawdown": float(floor_max_drawdown),
        "require_evidence_gate": bool(require_evidence_gate),
    }
    profitability_mean = _safe_float_or_default(safe_float_fn, challenger_summary.get("profitability_mean"), 0.0)
    max_drawdown_mean = _safe_float_or_default(safe_float_fn, challenger_summary.get("max_drawdown_mean"), 0.0)
    evidence_passed = bool((evidence_gate or {}).get("passed"))
    summary = {
        "profitability_mean": float(profitability_mean),
        "max_drawdown_mean": float(max_drawdown_mean),
        "evidence_gate_passed": bool(evidence_passed),
    }

    if isinstance(incumbent_candidate, dict) and str(incumbent_source or "").strip() == "registry":
        return {
            "decision": "skip_bootstrap_incumbent",
            "recorded": False,
            "reason": "formal_incumbent_already_available",
            "decision_reasons": ["formal_incumbent_already_available"],
            "bootstrap_floor": dict(floor),
            "challenger_summary": dict(summary),
        }
    if bool(promotion_decision.get("promoted")):
        return {
            "decision": "skip_bootstrap_incumbent",
            "recorded": False,
            "reason": "formal_incumbent_promoted",
            "decision_reasons": ["formal_incumbent_promoted"],
            "bootstrap_floor": dict(floor),
            "challenger_summary": dict(summary),
        }
    return {
        "decision": "skip_bootstrap_incumbent",
        "recorded": False,
        "reason": "bootstrap_registry_retired_from_mainline",
        "decision_reasons": ["bootstrap_registry_retired_from_mainline"],
        "bootstrap_floor": dict(floor),
        "challenger_summary": dict(summary),
    }


def _should_replace_bootstrap_incumbent(
    *,
    existing_bootstrap_candidate: Mapping[str, object] | None,
    required_signature: Mapping[str, object],
    challenger_compare_score: float,
) -> bool:
    if not isinstance(existing_bootstrap_candidate, dict):
        return True
    existing_signature = _dict_or_empty(existing_bootstrap_candidate.get("signature"))
    if not _signature_matches(existing_signature, required_signature):
        return True
    existing_score = _coerce_float_or_none(existing_bootstrap_candidate.get("compare_score"))
    if existing_score is None:
        return True
    return float(challenger_compare_score) >= float(existing_score)


def _resolve_shadow_reset_policy(
    *,
    history_path: Path,
    trader_type: str,
    incumbent_candidate: Mapping[str, object] | None,
    current_fine_symbols: list[str],
    meta: Mapping[str, object],
    safe_int_fn: _SafeIntFn,
    safe_float_fn: _SafeFloatFn,
    clamp_unit_float_fn: _ClampUnitFloatFn,
    filter_history_by_trader_fn: _FilterHistoryByTraderFn,
    load_history_entries_fn: _LoadHistoryEntriesFn,
    count_recent_streak_fn: _CountRecentStreakFn,
    read_json_dict_fn: _ReadJsonDictFn,
    load_selection_symbols_from_artifact_fn: _LoadSelectionSymbolsFromArtifactFn,
    compute_symbol_set_overlap_ratio_fn: _ComputeSymbolSetOverlapRatioFn,
) -> JsonDict:
    enabled = bool(meta.get("shadow_reset_enabled", False))
    forced = bool(meta.get("force_shadow_reset_candidate", False))
    min_spacing_runs = max(1, _safe_int_or_default(safe_int_fn, meta.get("shadow_reset_min_spacing_runs"), 4))
    no_promotion_threshold = max(
        1,
        _safe_int_or_default(safe_int_fn, meta.get("shadow_reset_trigger_no_promotion_streak"), 4),
    )
    regression_threshold = max(1, _safe_int_or_default(safe_int_fn, meta.get("shadow_reset_trigger_regression_streak"), 2))
    quality_fail_threshold = max(
        1,
        _safe_int_or_default(safe_int_fn, meta.get("shadow_reset_trigger_quality_fail_streak"), 2),
    )
    fine_symbol_overlap_min = clamp_unit_float_fn(meta.get("shadow_reset_trigger_fine_symbol_overlap_min"), 0.35)

    history = filter_history_by_trader_fn(load_history_entries_fn(history_path), trader_type)
    no_promotion_streak = count_recent_streak_fn(
        history,
        predicate=lambda row: not bool(
            _dict_or_empty(_dict_or_empty(row.get("metadata")).get("promotion_decision")).get("promoted")
        ),
    )
    quality_fail_streak = count_recent_streak_fn(
        history,
        predicate=lambda row: not bool(
            _dict_or_empty(_dict_or_empty(row.get("metadata")).get("compare_summary")).get("quality_gate_passed")
        ),
    )
    regression_streak = count_recent_streak_fn(
        history,
        predicate=lambda row: (
            _safe_float_or_default(
                safe_float_fn,
                _dict_or_empty(_dict_or_empty(row.get("metadata")).get("promotion_decision")).get("score_improvement"),
                0.0,
            )
            < 0.0
            or str(
                _dict_or_empty(_dict_or_empty(row.get("metadata")).get("promotion_decision")).get("reason") or ""
            ).strip()
            in {
                "challenger_quality_gate_failed",
                "challenger_evidence_gate_failed",
                "max_drawdown_degraded_too_much",
                "turnover_cost_degraded_too_much",
            }
        ),
    )

    runs_since_last_shadow = 10**9
    for idx, row in enumerate(reversed(history), start=1):
        tmode = str(_dict_or_empty(row.get("metadata")).get("training_mode") or "").strip()
        if tmode == "shadow_reset_candidate":
            runs_since_last_shadow = int(idx - 1)
            break

    incumbent_manifest_path = str(_dict_or_empty(incumbent_candidate).get("manifest_path") or "").strip()
    incumbent_manifest = read_json_dict_fn(Path(incumbent_manifest_path)) if incumbent_manifest_path else None
    incumbent_manifest_metadata = _dict_or_empty(incumbent_manifest.get("metadata")) if isinstance(incumbent_manifest, dict) else {}
    incumbent_selection_path = str(incumbent_manifest_metadata.get("selection_artifact_path") or "").strip()
    incumbent_fine_symbols = load_selection_symbols_from_artifact_fn(incumbent_selection_path, key="fine_symbols")
    fine_symbol_overlap_ratio = compute_symbol_set_overlap_ratio_fn(list(current_fine_symbols), list(incumbent_fine_symbols))

    reasons: list[str] = []
    cadence_ok = int(runs_since_last_shadow) >= int(min_spacing_runs)
    if bool(forced):
        reasons.append("forced_shadow_reset_candidate")
    if int(no_promotion_streak) >= int(no_promotion_threshold):
        reasons.append("no_promotion_streak_exceeded")
    if int(regression_streak) >= int(regression_threshold):
        reasons.append("regression_streak_exceeded")
    if int(quality_fail_streak) >= int(quality_fail_threshold):
        reasons.append("quality_fail_streak_exceeded")
    if fine_symbol_overlap_ratio is not None and float(fine_symbol_overlap_ratio) <= float(fine_symbol_overlap_min):
        reasons.append("fine_symbol_pool_overlap_below_min")

    triggered = bool(enabled and isinstance(incumbent_candidate, dict) and cadence_ok and reasons)
    return {
        "schema_version": 1,
        "enabled": bool(enabled),
        "forced": bool(forced),
        "triggered": bool(triggered),
        "cadence_ok": bool(cadence_ok),
        "runs_since_last_shadow": int(runs_since_last_shadow if runs_since_last_shadow < 10**9 else len(history)),
        "min_spacing_runs": int(min_spacing_runs),
        "no_promotion_streak": int(no_promotion_streak),
        "no_promotion_threshold": int(no_promotion_threshold),
        "regression_streak": int(regression_streak),
        "regression_threshold": int(regression_threshold),
        "quality_fail_streak": int(quality_fail_streak),
        "quality_fail_threshold": int(quality_fail_threshold),
        "fine_symbol_overlap_ratio": (float(fine_symbol_overlap_ratio) if fine_symbol_overlap_ratio is not None else None),
        "fine_symbol_overlap_min": float(fine_symbol_overlap_min),
        "current_fine_symbol_count": int(len({str(x).strip() for x in current_fine_symbols if str(x).strip()})),
        "incumbent_fine_symbol_count": int(len({str(x).strip() for x in incumbent_fine_symbols if str(x).strip()})),
        "reasons": list(reasons),
    }
