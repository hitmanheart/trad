"""
文件路径：zservices/preflight/distribution_r_track_isolated_training_result_readout_service.py
文件名：distribution_r_track_isolated_training_result_readout_service.py
文件职责：
- 为 `fix-yj-1 -> P2-R1` 生成 `R轨` research-only 隔离训练结果读板；
- 读取 `distribution_r_track_isolated_training_spec_review + distribution_r_track_isolated_training_run` 与隔离 manifest，
  只回答"首轮 stable+trend 隔离训练是否已完成、是否仍保持隔离边界、当前是否值得进入人工结果复核/扩圈讨论"；
- 不改正式 RL observation/reward/action/label/serving，不写正式 latest/history/manifest/incumbent registry。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zservices.preflight.distribution_r_track_isolated_training_runtime_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_ISOLATED_OUTPUT_ROOT,
)
from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_r_track_isolated_training_result_readout_v1"
PRODUCER_VERSION = "distribution_r_track_isolated_training_result_readout_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_r_track"
DEFAULT_HISTORY_KEEP = 30
_EXPECTED_FIRST_PASS_TRADERS = ("stable", "trend")


def _safe_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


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


def _resolve_payload(
    *,
    input_root: Path,
    stem: str,
    as_of_date: str | None,
) -> tuple[dict[str, Any], str]:
    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=input_root,
        stem=stem,
        as_of_date=as_of_date,
    )
    return _safe_dict(payload), str(path or "")


def _coerce_int(value: object) -> int | None:
    try:
        if value is None or value == "":
            return None
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed


def _resolve_completed_run_payload(
    *,
    isolated_output_root: Path,
    as_of_date: str | None,
) -> tuple[dict[str, Any], str]:
    target_date = normalize_iso_date(as_of_date)
    stem = "distribution_r_track_isolated_training_run"
    completed_items: list[tuple[str, dict[str, Any]]] = []
    seen_run_ids: set[str] = set()

    def _maybe_add(path: Path) -> None:
        payload = _safe_dict(try_read_json(path))
        if not payload or str(payload.get("status") or "") != "completed":
            return
        payload_date = normalize_iso_date(payload.get("as_of_date"))
        if target_date and payload_date != target_date:
            return
        run_id = str(payload.get("run_id") or "").strip()
        key = run_id or path.as_posix()
        if key in seen_run_ids:
            return
        seen_run_ids.add(key)
        completed_items.append((path.as_posix(), payload))

    history_dirs: list[Path] = []
    for path in [isolated_output_root / f"{stem}_history", *isolated_output_root.rglob(f"{stem}_history")]:
        if path.exists() and path.is_dir() and path not in history_dirs:
            history_dirs.append(path)
    for history_dir in history_dirs:
        for path in sorted(history_dir.glob("*.json")):
            _maybe_add(path)
    last_paths: list[Path] = []
    for path in [isolated_output_root / f"{stem}_last.json", *isolated_output_root.rglob(f"{stem}_last.json")]:
        if path.exists() and path not in last_paths:
            last_paths.append(path)
    for last_path in last_paths:
        _maybe_add(last_path)

    if not completed_items:
        payload, path = _resolve_payload(
            input_root=isolated_output_root,
            stem=stem,
            as_of_date=as_of_date,
        )
        return payload, path

    if len(completed_items) == 1:
        return completed_items[0][1], completed_items[0][0]

    merged_paths = [item[0] for item in completed_items]
    merged_payload = dict(completed_items[-1][1])
    merged_results_by_trader: dict[str, list[dict[str, Any]]] = {}
    requested_traders: list[str] = []

    def _append_requested(trader: str) -> None:
        trader_name = str(trader or "").strip()
        if trader_name and trader_name not in requested_traders:
            requested_traders.append(trader_name)

    for _, payload in completed_items:
        for trader in _safe_list(payload.get("requested_traders")):
            _append_requested(str(trader))
        for trader, trader_node_raw in _safe_dict(payload.get("results_by_trader")).items():
            trader_name = str(trader or "").strip()
            if not trader_name:
                continue
            _append_requested(trader_name)
            trader_nodes = merged_results_by_trader.setdefault(trader_name, [])
            trader_node = _safe_dict(trader_node_raw)
            repeat_nodes = _safe_list(trader_node.get("runs"))
            nodes = repeat_nodes if repeat_nodes else [trader_node]
            dedupe_index = {
                (
                    _coerce_int(item.get("seed"))
                    if _coerce_int(item.get("seed")) is not None
                    else str(item.get("run_id") or item.get("manifest_path") or "")
                ): idx
                for idx, item in enumerate(trader_nodes)
            }
            for node_raw in nodes:
                node = _safe_dict(node_raw)
                dedupe_key = (
                    _coerce_int(node.get("seed"))
                    if _coerce_int(node.get("seed")) is not None
                    else str(node.get("run_id") or node.get("manifest_path") or "")
                )
                existing_idx = dedupe_index.get(dedupe_key)
                if existing_idx is None:
                    dedupe_index[dedupe_key] = len(trader_nodes)
                    trader_nodes.append(node)
                else:
                    trader_nodes[existing_idx] = node

    merged_payload["requested_traders"] = requested_traders
    merged_payload["results_by_trader"] = {}
    for trader in requested_traders:
        nodes = list(merged_results_by_trader.get(trader) or [])
        nodes.sort(
            key=lambda item: (
                _coerce_int(item.get("seed")) is None,
                _coerce_int(item.get("seed")) or 0,
                str(item.get("run_id") or ""),
            )
        )
        if not nodes:
            continue
        if len(nodes) == 1:
            merged_payload["results_by_trader"][trader] = dict(nodes[0])
            continue
        latest = dict(nodes[-1])
        latest["repeat_runs_planned"] = int(len(nodes))
        latest["seed_list"] = [
            int(seed)
            for seed in (_coerce_int(item.get("seed")) for item in nodes)
            if seed is not None
        ]
        latest["runs"] = nodes
        merged_payload["results_by_trader"][trader] = latest
    return merged_payload, "|".join(merged_paths)


def _normalize_path(path: object) -> str:
    return str(path or "").strip().replace("\\", "/")


def _path_under_root(path: object, root: Path) -> bool:
    normalized_path = _normalize_path(path)
    normalized_root = _normalize_path(root.as_posix()).rstrip("/")
    if not normalized_path or not normalized_root:
        return False
    return normalized_path == normalized_root or normalized_path.startswith(f"{normalized_root}/")


def _extract_profitability_after_fee(eval_metrics: dict[str, Any]) -> float | None:
    direct = _coerce_float(eval_metrics.get("profitability_after_fee"))
    if direct is not None:
        return direct
    estimate = _safe_dict(eval_metrics.get("profitability_after_fee_estimate"))
    return _coerce_float(estimate.get("realistic_with_min_commission"))


def _extract_turnover_cost_ratio(eval_metrics: dict[str, Any]) -> float | None:
    direct = _coerce_float(eval_metrics.get("turnover_cost_ratio"))
    if direct is not None:
        return direct
    cost_diagnostics = _safe_dict(eval_metrics.get("cost_diagnostics"))
    return _coerce_float(cost_diagnostics.get("turnover_cost_ratio"))


def _extract_win_rate_mean(
    *,
    eval_metrics: dict[str, Any],
    compare_summary: dict[str, Any],
) -> float | None:
    direct = _coerce_float(eval_metrics.get("win_rate_mean"))
    if direct is not None:
        return direct
    return _coerce_float(compare_summary.get("win_rate_mean"))


def _extract_recent_horizon_window_days(compare_summary: dict[str, Any]) -> int | None:
    raw = compare_summary.get("recent_horizon_window_days")
    try:
        if raw is None or raw == "":
            return None
        parsed = int(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if parsed > 0 else None


def _extract_manifest_feature_set_id(manifest_payload: dict[str, Any]) -> str:
    metadata = _safe_dict(manifest_payload.get("metadata"))
    candidates = (
        manifest_payload.get("feature_set_id"),
        metadata.get("feature_set_id"),
        _safe_dict(manifest_payload.get("observation_contract")).get("feature_set_id"),
        _safe_dict(metadata.get("observation_contract")).get("feature_set_id"),
        _safe_dict(metadata.get("compatibility_signature")).get("feature_set_id"),
    )
    for item in candidates:
        value = str(item or "").strip()
        if value:
            return value
    return ""


def _extract_distribution_risk_candidate_enabled(manifest_payload: dict[str, Any]) -> bool:
    metadata = _safe_dict(manifest_payload.get("metadata"))
    distribution_risk_meta = _safe_dict(metadata.get("distribution_risk_candidate_features"))
    observation_contract = _safe_dict(manifest_payload.get("observation_contract"))
    metadata_observation_contract = _safe_dict(metadata.get("observation_contract"))
    for value in (
        distribution_risk_meta.get("enabled_effective"),
        distribution_risk_meta.get("enabled_requested"),
        manifest_payload.get("enable_distribution_risk_candidate_features"),
        metadata.get("enable_distribution_risk_candidate_features"),
        observation_contract.get("enable_distribution_risk_candidate_features"),
        metadata_observation_contract.get("enable_distribution_risk_candidate_features"),
    ):
        if value is not None:
            return bool(value)
    return False


def _build_isolation_checks(
    *,
    isolated_output_root: Path,
    run_payload: dict[str, Any],
    trader_node: dict[str, Any],
    manifest_payload: dict[str, Any],
) -> dict[str, Any]:
    metadata = _safe_dict(manifest_payload.get("metadata"))
    serving_model_snapshots = _safe_dict(metadata.get("serving_model_snapshots"))
    return {
        "report_history_under_isolated_root": _path_under_root(trader_node.get("history_path"), isolated_output_root),
        "manifest_under_isolated_root": _path_under_root(trader_node.get("manifest_path"), isolated_output_root),
        "model_artifact_root_under_isolated_root": _path_under_root(run_payload.get("model_artifact_root"), isolated_output_root),
        "run_receipt_root_under_isolated_root": _path_under_root(run_payload.get("run_receipt_root"), isolated_output_root),
        "registry_write_enabled_false": bool(
            _safe_dict(run_payload.get("formal_boundary")).get("registry_write_enabled") is False
        ),
        "disable_incumbent_resolution_true": bool(
            _safe_dict(run_payload.get("formal_boundary")).get("disable_incumbent_resolution") is True
        ),
        "registry_write_skipped": bool(metadata.get("registry_write_skipped") is True),
        "registry_write_skip_reason_disabled": (
            str(metadata.get("registry_write_skip_reason") or "") == "registry_write_disabled"
        ),
        "formal_incumbent_registry_not_written": not str(metadata.get("incumbent_registry_path") or "").strip(),
        "serving_snapshot_skipped": str(serving_model_snapshots.get("status") or "") == "skipped",
        "serving_snapshot_skip_reason_disabled": (
            str(serving_model_snapshots.get("reason") or "") == "registry_write_disabled"
        ),
    }


def _all_isolation_checks_passed(checks: dict[str, Any]) -> bool:
    return all(bool(value) for value in checks.values())


def _build_candidate_application_checks(manifest_payload: dict[str, Any]) -> dict[str, Any]:
    feature_set_id = _extract_manifest_feature_set_id(manifest_payload)
    distribution_risk_candidate_enabled = _extract_distribution_risk_candidate_enabled(manifest_payload)
    return {
        "distribution_risk_candidate_enabled_effective": bool(distribution_risk_candidate_enabled),
        "feature_set_id_contains_drisk6": "__drisk6__" in str(feature_set_id),
    }


def _all_candidate_application_checks_passed(checks: dict[str, Any]) -> bool:
    return all(bool(value) for value in checks.values())


def _build_trader_result_card(
    *,
    trader_type: str,
    isolated_output_root: Path,
    run_payload: dict[str, Any],
    trader_node: dict[str, Any],
) -> dict[str, Any]:
    repeat_runs = _safe_list(trader_node.get("runs"))
    if repeat_runs:
        run_cards = [
            _build_trader_result_card(
                trader_type=str(trader_type),
                isolated_output_root=isolated_output_root,
                run_payload=run_payload,
                trader_node=_safe_dict(item),
            )
            for item in repeat_runs
        ]
        latest_card = dict(run_cards[-1]) if run_cards else {}
        successful_cards = [item for item in run_cards if bool(_safe_dict(item).get("success"))]
        profitability_values = [
            _coerce_float(_safe_dict(_safe_dict(item).get("metrics")).get("profitability_after_fee"))
            for item in successful_cards
        ]
        drawdown_values = [
            _coerce_float(_safe_dict(_safe_dict(item).get("metrics")).get("max_drawdown_mean"))
            for item in successful_cards
        ]
        win_rate_values = [
            _coerce_float(_safe_dict(_safe_dict(item).get("metrics")).get("win_rate_mean"))
            for item in successful_cards
        ]
        turnover_values = [
            _coerce_float(_safe_dict(_safe_dict(item).get("metrics")).get("turnover_cost_ratio"))
            for item in successful_cards
        ]
        latest_card["repeat_runs_planned"] = int(trader_node.get("repeat_runs_planned") or len(repeat_runs))
        latest_card["seed_list"] = [
            int(item.get("seed") or 0)
            for item in repeat_runs
            if int(item.get("seed") or 0) != 0
        ]
        latest_card["repeat_run_cards"] = run_cards
        latest_card["successful_run_count"] = int(len(successful_cards))
        latest_card["success"] = bool(len(successful_cards) == len(run_cards) and len(run_cards) > 0)
        latest_card["cross_seed_summary"] = {
            "completed_run_count": int(len(run_cards)),
            "successful_run_count": int(len(successful_cards)),
            "all_runs_success": bool(len(successful_cards) == len(run_cards) and len(run_cards) > 0),
            "profitability_after_fee_mean": _mean_or_none(profitability_values),
            "profitability_after_fee_min": min([item for item in profitability_values if item is not None], default=None),
            "profitability_after_fee_max": max([item for item in profitability_values if item is not None], default=None),
            "max_drawdown_mean": _mean_or_none(drawdown_values),
            "win_rate_mean": _mean_or_none(win_rate_values),
            "turnover_cost_ratio_mean": _mean_or_none(turnover_values),
        }
        latest_card["minimum_pass_conditions_met"] = bool(
            run_cards and all(bool(_safe_dict(item).get("minimum_pass_conditions_met")) for item in run_cards)
        )
        latest_card["isolation_boundary_preserved"] = bool(
            run_cards and all(bool(_safe_dict(item).get("isolation_boundary_preserved")) for item in run_cards)
        )
        return latest_card

    manifest_path_raw = str(trader_node.get("manifest_path") or "").strip()
    manifest = try_read_json(Path(manifest_path_raw)) if manifest_path_raw else None
    manifest_payload = _safe_dict(manifest)
    metadata = _safe_dict(manifest_payload.get("metadata"))
    metrics = _safe_dict(manifest_payload.get("metrics"))
    eval_metrics = _safe_dict(metrics.get("eval"))
    quality_gate = _safe_dict(metrics.get("quality_gate"))
    compare_metrics = _safe_dict(metrics.get("compare"))
    compare_summary = _safe_dict(metadata.get("compare_summary")) or _safe_dict(compare_metrics.get("challenger_summary"))
    promotion_decision = (
        _safe_dict(metadata.get("promotion_decision"))
        or _safe_dict(compare_metrics.get("promotion_decision"))
        or _safe_dict(trader_node.get("promotion_decision"))
    )
    serving_model_snapshots = _safe_dict(metadata.get("serving_model_snapshots"))
    isolation_checks = _build_isolation_checks(
        isolated_output_root=isolated_output_root,
        run_payload=run_payload,
        trader_node=trader_node,
        manifest_payload=manifest_payload,
    )
    candidate_application_checks = _build_candidate_application_checks(manifest_payload)
    feature_set_id = _extract_manifest_feature_set_id(manifest_payload)
    compare_quality_gate_passed = (
        bool(compare_summary.get("quality_gate_passed"))
        if compare_summary.get("quality_gate_passed") is not None
        else None
    )
    quality_gate_passed = (
        bool(quality_gate.get("passed"))
        if quality_gate.get("passed") is not None
        else None
    )
    minimum_pass_conditions_met = bool(
        trader_node.get("success")
        and str(manifest_payload.get("status") or "") == "completed"
        and _all_isolation_checks_passed(isolation_checks)
        and _all_candidate_application_checks_passed(candidate_application_checks)
        and compare_quality_gate_passed is True
    )
    return {
        "trader_type": str(trader_type),
        "success": bool(trader_node.get("success")),
        "manifest_status": str(manifest_payload.get("status") or "missing_manifest"),
        "run_id": str(trader_node.get("run_id") or ""),
        "manifest_path": manifest_path_raw,
        "history_path": str(trader_node.get("history_path") or ""),
        "training_mode": str(metadata.get("training_mode") or trader_node.get("training_mode") or ""),
        "quality_gate_passed": quality_gate_passed,
        "compare_quality_gate_passed": compare_quality_gate_passed,
        "promotion_decision": {
            "decision": str(promotion_decision.get("decision") or ""),
            "reason": str(promotion_decision.get("reason") or ""),
            "promoted": (
                bool(promotion_decision.get("promoted"))
                if promotion_decision.get("promoted") is not None
                else None
            ),
        },
        "metrics": {
            "profitability_after_fee": _extract_profitability_after_fee(eval_metrics),
            "risk_adjusted_return_mean": _coerce_float(eval_metrics.get("risk_adjusted_return_mean")),
            "max_drawdown_mean": _coerce_float(eval_metrics.get("max_drawdown_mean")),
            "win_rate_mean": _extract_win_rate_mean(
                eval_metrics=eval_metrics,
                compare_summary=compare_summary,
            ),
            "turnover_cost_ratio": _extract_turnover_cost_ratio(eval_metrics),
            "compare_score": _coerce_float(metadata.get("compare_score")),
            "recent_horizon_window_days": _extract_recent_horizon_window_days(compare_summary),
        },
        "registry_write_skip_reason": str(metadata.get("registry_write_skip_reason") or ""),
        "serving_model_snapshots": {
            "status": str(serving_model_snapshots.get("status") or ""),
            "reason": str(serving_model_snapshots.get("reason") or ""),
        },
        "candidate_application": {
            "feature_set_id": feature_set_id,
            "distribution_risk_candidate_enabled_effective": bool(
                candidate_application_checks.get("distribution_risk_candidate_enabled_effective")
            ),
            "candidate_application_checks": candidate_application_checks,
            "candidate_applied_as_expected": _all_candidate_application_checks_passed(
                candidate_application_checks
            ),
        },
        "isolation_checks": isolation_checks,
        "isolation_boundary_preserved": _all_isolation_checks_passed(isolation_checks),
        "minimum_pass_conditions_met": minimum_pass_conditions_met,
        "error": str(trader_node.get("error") or ""),
    }


def generate_distribution_r_track_isolated_training_result_readout(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    isolated_output_root: str | Path = DEFAULT_ISOLATED_OUTPUT_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    isolated_output_root_path = Path(isolated_output_root)
    out_last = output_root_path / "distribution_r_track_isolated_training_result_readout_last.json"
    out_hist_dir = output_root_path / "distribution_r_track_isolated_training_result_readout_history"
    target_date = normalize_iso_date(as_of_date)

    spec_review_payload, spec_review_path = _resolve_payload(
        input_root=runtime_root_path / "research" / "distribution_r_track",
        stem="distribution_r_track_isolated_training_spec_review",
        as_of_date=target_date,
    )
    run_payload, run_path = _resolve_completed_run_payload(
        isolated_output_root=isolated_output_root_path,
        as_of_date=target_date,
    )
    preflight = _safe_dict(spec_review_payload.get("shadow_run_preflight_readiness"))
    spec = _safe_dict(spec_review_payload.get("isolated_training_spec"))
    compare_scope = _safe_dict(spec.get("compare_scope"))
    run_results = _safe_dict(run_payload.get("results_by_trader"))
    requested_traders = [
        str(item)
        for item in _safe_list(run_payload.get("requested_traders"))
        if str(item or "").strip()
    ]
    first_pass_traders = [
        str(item)
        for item in _safe_list(compare_scope.get("first_pass_traders"))
        if str(item or "").strip()
    ] or list(_EXPECTED_FIRST_PASS_TRADERS)
    expansion_traders = [
        str(item)
        for item in _safe_list(compare_scope.get("expand_only_if_first_pass_not_clearly_negative"))
        if str(item or "").strip()
    ]
    allowed_scope = list(first_pass_traders)
    for trader in expansion_traders:
        if trader not in allowed_scope:
            allowed_scope.append(trader)
    if not requested_traders:
        requested_traders = list(first_pass_traders)

    by_trader: dict[str, Any] = {}
    for trader in requested_traders:
        by_trader[str(trader)] = _build_trader_result_card(
            trader_type=str(trader),
            isolated_output_root=isolated_output_root_path,
            run_payload=run_payload,
            trader_node=_safe_dict(run_results.get(str(trader))),
        )

    blocking_reasons: list[str] = []
    if not spec_review_payload:
        blocking_reasons.append("isolated_training_spec_review_missing")
    elif str(preflight.get("status") or "") != "manual_isolated_run_approval_prereqs_ready":
        blocking_reasons.append("isolated_training_spec_review_not_ready_for_manual_run")
    if not run_payload:
        blocking_reasons.append("isolated_training_run_missing")
    if any(str(trader) not in allowed_scope for trader in requested_traders):
        blocking_reasons.append("isolated_training_run_scope_mismatch")

    completed_traders: list[str] = []
    failed_traders: list[str] = []
    minimum_pass_traders: list[str] = []
    isolation_breach_traders: list[str] = []
    candidate_not_applied_traders: list[str] = []
    for trader, card_raw in by_trader.items():
        card = _safe_dict(card_raw)
        if bool(card.get("success")) and str(card.get("manifest_status") or "") == "completed":
            completed_traders.append(str(trader))
        else:
            failed_traders.append(str(trader))
        if bool(card.get("minimum_pass_conditions_met")):
            minimum_pass_traders.append(str(trader))
        if not bool(card.get("isolation_boundary_preserved")):
            isolation_breach_traders.append(str(trader))
        candidate_application = _safe_dict(card.get("candidate_application"))
        if candidate_application and not bool(candidate_application.get("candidate_applied_as_expected")):
            candidate_not_applied_traders.append(str(trader))

    if failed_traders and "isolated_training_run_missing" not in blocking_reasons:
        blocking_reasons.append("isolated_training_run_incomplete_or_failed")
    if isolation_breach_traders:
        blocking_reasons.append("isolated_training_isolation_boundary_breached")
    if candidate_not_applied_traders:
        blocking_reasons.append("isolated_training_candidate_not_applied_as_expected")

    ready_for_manual_result_review = bool(
        spec_review_payload
        and run_payload
        and not failed_traders
        and not isolation_breach_traders
        and not candidate_not_applied_traders
        and all(str(trader) in allowed_scope for trader in requested_traders)
    )
    ready_for_expansion_discussion = bool(
        ready_for_manual_result_review
        and sorted(requested_traders) == sorted(first_pass_traders)
        and sorted(minimum_pass_traders) == sorted(first_pass_traders)
    )

    if not run_payload:
        status = "waiting_isolated_training_run"
        summary_line = "R轨结果读板已具备，但首轮 stable+trend 隔离训练尚未启动或尚未留下 run 报告。"
    elif ready_for_expansion_discussion:
        status = "ready_for_manual_expansion_discussion"
        summary_line = "R轨首轮 stable+trend 隔离训练已完成且保持隔离边界；当前可进入人工结果复核，并讨论是否值得扩圈。"
    elif ready_for_manual_result_review and len(requested_traders) > len(first_pass_traders):
        status = "ready_for_manual_multi_trader_review"
        summary_line = "R轨扩圈隔离训练已完成且保持隔离边界；当前应进入人工多 trader 结果复核。"
    elif ready_for_manual_result_review:
        status = "ready_for_manual_result_review"
        summary_line = "R轨首轮 stable+trend 隔离训练已完成且保持隔离边界；当前可进入人工结果复核，但暂不建议直接扩圈。"
    else:
        status = "isolated_training_run_blocked_or_incomplete"
        summary_line = "R轨首轮隔离训练结果仍未形成可用读板：要么 run 不完整，要么隔离边界未能证明。"

    effective_date = normalize_iso_date(
        run_payload.get("as_of_date")
        or spec_review_payload.get("as_of_date")
        or target_date
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": status,
        "track_id": "r_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only/result_readout",
        "claim_boundary": "isolated_training_result_readout_only",
        "as_of_date": effective_date,
        "review_summary": {
            "review_status": status,
            "ready_for_manual_result_review": ready_for_manual_result_review,
            "ready_for_expansion_discussion": ready_for_expansion_discussion,
            "ready_for_formal_promotion": False,
            "summary_line": summary_line,
            "blocking_reasons": blocking_reasons,
        },
        "first_pass_result_summary": {
            "requested_traders": list(requested_traders),
            "completed_traders": completed_traders,
            "failed_traders": failed_traders,
            "minimum_pass_traders": minimum_pass_traders,
            "isolation_breach_traders": isolation_breach_traders,
            "candidate_not_applied_traders": candidate_not_applied_traders,
            "completed_trader_count": int(len(completed_traders)),
            "failed_trader_count": int(len(failed_traders)),
            "minimum_pass_trader_count": int(len(minimum_pass_traders)),
        },
        "by_trader": by_trader,
        "input_sources": {
            "distribution_r_track_isolated_training_spec_review": spec_review_path,
            "distribution_r_track_isolated_training_run": run_path,
        },
        "formal_consumers": [],
        "ready_for_training_run": False,
        "ready_for_runtime_profile": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_rl_promotion_decision",
            "formal_rl_cutover",
            "formal_incumbent_registry_write",
            "formal_serving_snapshot_publish",
            "formal_ablation_result",
        ],
        "next_actions": (
            [
                "若用户继续显式批准，先用手动隔离训练入口跑首轮 stable+trend，再刷新本读板。"
            ]
            if not run_payload
            else (
                [
                    "当前只允许人工复核 stable+trend 隔离结果；不得把本读板直接解释成正式 RL 放行。",
                    "若人工复核确认 stable+trend 没有明显负向方向，再讨论 opportunistic/explorer 扩圈；否则继续停留在 stable+trend 首轮研究。",
                ]
                if ready_for_expansion_discussion
                else (
                    [
                        "当前只允许把扩圈 / 多 seed 结果读成 research-only 多样本证据，不得直接解释成正式 RL 放行。",
                        "下一步应人工复核跨 trader、跨 seed 是否方向一致，再决定是否需要继续加样本或收缩候选特征。",
                    ]
                    if ready_for_manual_result_review
                    else [
                        "先排查 failed trader、候选未真正接入或 isolation boundary breach，再决定是否需要重跑首轮 stable+trend。",
                        "在问题查清前，不要把本轮结果读成可扩圈或可正式接线。",
                    ]
                )
            )
        ),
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
    "DEFAULT_ISOLATED_OUTPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_r_track_isolated_training_result_readout",
]
