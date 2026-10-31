"""
文件路径：zservices/trading/stock_selector_auto_promotion_service.py
文件名：stock_selector_auto_promotion_service.py
文件职责：
- 在 LGBM 正式周训的同窗 OOS 通过后，把最终 manifest 绑定进 stock selector registry；
- 落盘可追溯的自动晋级回执；
- 保留 current、registry history 与模型资产留存索引的职责边界，绝不在周训路径直接删除旧模型。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_FORMAL_TRAINING_HORIZON_DAYS_BY_TRADER,
    STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
    STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_HORIZON_DAYS_BY_TRADER,
    STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK,
    STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR,
    STOCK_SELECTION_PRICE_ADJUSTMENT_RAW,
    get_stock_selection_price_contract,
)
from share.utils.stock_selection_supervised_features import (
    resolve_ranker_label_lookahead_trading_days,
)
from zservices.trading.stock_selector_config_registry import get_stock_selector_config_registry
from zservices.training.lgbm_training_runtime_ranker_config import (
    LGBM_TARGET_ENCODING_DEFAULT,
    build_lgbm_recipe_identity,
)

REQUIRED_TRADERS: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")
OUT_LAST = Path("runtime_data/stock_selector_auto_promotion_last.json")
OUT_HISTORY_DIR = Path("runtime_data/stock_selector_auto_promotion_history")
MAX_HISTORY_REPORTS = 52
_PREQUENTIAL_OOS_SCHEMA_VERSION = STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION
_PREQUENTIAL_OOS_SCOPE = "selector_raw_posterior_only"
_PREQUENTIAL_OOS_COMPARISON_MODES = {
    "weekly_refresh_vs_prior_week_hold_v1",
    "recipe_delta_paired_v1",
}
_PREQUENTIAL_OOS_MATURITY_PARTITIONING = "per_trader_v1"
_PREQUENTIAL_MARKET_ENV_INPUT_IDENTITY_SCHEMA = "selector_prequential_market_env_input_v2_source_scope"

JsonDict = dict[str, object]
JsonMap = dict[str, JsonDict]
_BEIJING_TIMEZONE = ZoneInfo("Asia/Shanghai")


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _activation_date_from_generated_at(generated_at: str) -> str:
    try:
        generated = datetime.fromisoformat(str(generated_at).strip())
    except ValueError as exc:
        raise ValueError("invalid_stock_selector_promotion_generated_at") from exc
    if generated.tzinfo is None:
        raise ValueError("stock_selector_promotion_generated_at_timezone_missing")
    return generated.astimezone(_BEIJING_TIMEZONE).date().isoformat()


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _targeted_recipe_identity(
    recipe: Mapping[str, object],
    *,
    trader_type: str,
) -> JsonDict:
    """Compare only the requested seat's trader-scoped recipe fields."""

    targeted: JsonDict = dict(recipe)
    if "feature_scope_spec_by_trader" not in targeted:
        targeted["feature_scope_spec_by_trader"] = _as_dict(
            targeted.get("feature_scope_by_trader")
        )
    targeted.pop("feature_scope_by_trader", None)
    for field in (
        "feature_scope_spec_by_trader",
        "label_spec_overrides_by_trader",
        "lgbm_ranker_overrides_by_trader",
    ):
        by_trader = _as_dict(targeted.get(field))
        targeted[field] = (
            {trader_type: by_trader[trader_type]}
            if trader_type in by_trader
            else {}
        )
    return build_lgbm_recipe_identity(targeted)


def _prequential_market_env_identity_valid(
    identity: Mapping[str, object],
    *,
    expected_model_version_id: str,
) -> bool:
    if (
        str(identity.get("identity_schema") or "") != _PREQUENTIAL_MARKET_ENV_INPUT_IDENTITY_SCHEMA
        or str(identity.get("model_source_scope") or "") != "formal_registry"
        or str(identity.get("market_env_model_version_id") or "").strip() != expected_model_version_id
        or str(identity.get("index_symbol") or "") != "000001.SH"
        or _int_or_zero(identity.get("facts_lookback_days")) != 120
        or _int_or_zero(identity.get("required_trading_date_count")) <= 0
        or _int_or_zero(identity.get("covered_required_trading_date_count"))
        != _int_or_zero(identity.get("required_trading_date_count"))
    ):
        return False
    digest = str(identity.get("content_sha256") or "")
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest.lower()):
        return False
    try:
        fit_end = date.fromisoformat(str(identity.get("model_fit_end_date") or ""))
        pit_cutoff = date.fromisoformat(str(identity.get("pit_training_cutoff_date") or ""))
        required_start = date.fromisoformat(str(identity.get("required_range_start_date") or ""))
        required_end = date.fromisoformat(str(identity.get("required_range_end_date") or ""))
        facts_start = date.fromisoformat(str(identity.get("facts_range_start_date") or ""))
        facts_end = date.fromisoformat(str(identity.get("facts_range_end_date") or ""))
    except (TypeError, ValueError):
        return False
    return bool(
        fit_end <= pit_cutoff
        and required_start <= required_end
        and facts_start <= required_start
        and facts_end >= required_end
    )


def _prequential_market_env_fold_identity_valid(
    fold: Mapping[str, object],
    *,
    run_identity: Mapping[str, object],
) -> bool:
    fold_identity = _as_dict(fold.get("market_env_input_identity"))
    base_fold_identity = {
        key: value
        for key, value in fold_identity.items()
        if key not in {"candidate_train_cutoff_date", "incumbent_train_cutoff_date"}
    }
    if base_fold_identity != dict(run_identity):
        return False
    candidate_ranges = _as_dict(fold.get("candidate_exact_split_date_ranges"))
    incumbent_ranges = _as_dict(fold.get("incumbent_exact_split_date_ranges"))
    split_boundaries = [
        _as_dict(ranges.get(split))
        for ranges in (candidate_ranges, incumbent_ranges)
        for split in ("train", "val", "test")
    ]
    try:
        candidate_cutoff = date.fromisoformat(
            str(_as_dict(candidate_ranges.get("train")).get("end") or "")
        )
        incumbent_cutoff = date.fromisoformat(
            str(_as_dict(incumbent_ranges.get("train")).get("end") or "")
        )
        recorded_candidate_cutoff = date.fromisoformat(
            str(fold_identity.get("candidate_train_cutoff_date") or "")
        )
        recorded_incumbent_cutoff = date.fromisoformat(
            str(fold_identity.get("incumbent_train_cutoff_date") or "")
        )
        fit_end = date.fromisoformat(str(run_identity.get("model_fit_end_date") or ""))
        required_start = date.fromisoformat(str(run_identity.get("required_range_start_date") or ""))
        required_end = date.fromisoformat(str(run_identity.get("required_range_end_date") or ""))
        facts_start = date.fromisoformat(str(run_identity.get("facts_range_start_date") or ""))
        facts_end = date.fromisoformat(str(run_identity.get("facts_range_end_date") or ""))
        starts = [date.fromisoformat(str(item.get("start") or "")) for item in split_boundaries]
        ends = [date.fromisoformat(str(item.get("end") or "")) for item in split_boundaries]
    except (TypeError, ValueError):
        return False
    return bool(
        recorded_candidate_cutoff == candidate_cutoff
        and recorded_incumbent_cutoff == incumbent_cutoff
        and fit_end <= min(candidate_cutoff, incumbent_cutoff)
        and required_start <= min(starts)
        and required_end >= max(ends)
        and facts_start <= min(starts)
        and facts_end >= max(ends)
    )


def _dict_at(row: Mapping[str, object], key: str) -> JsonDict:
    value = row.get(key)
    return _as_dict(value)


def _list_of_str(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, bytes, bytearray)):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _safe_date(value: str | None) -> date | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def _successful_models(manifest: Mapping[str, object]) -> JsonMap:
    out: JsonMap = {}
    raw_models = manifest.get("models")
    if not isinstance(raw_models, list):
        return out
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        if not bool(item.get("success")):
            continue
        trader_type = str(item.get("trader_type") or "").strip().lower()
        model_path = str(item.get("model_path") or "").strip()
        if not trader_type or not model_path:
            continue
        out[trader_type] = dict(item)
    return out


def _summarize_recent_window(*, runtime_dir: Path, end_date: str, recent_weeks: int) -> JsonDict:
    hist_dir = runtime_dir / "stock_selection_history"
    end_dt = _safe_date(end_date)
    if not hist_dir.exists() or end_dt is None:
        return {
            "recent_weeks_requested": int(recent_weeks),
            "history_files_found": 0,
            "history_days_found": 0,
            "status": "unavailable",
        }

    start_dt = end_dt - timedelta(days=max(int(recent_weeks), 1) * 7 - 1)
    matched_dates: list[str] = []
    for path in sorted(hist_dir.glob("*_stock_selection_by_trader*.json")):
        name = path.name
        if "__partial_" in name:
            continue
        as_of = name[:10]
        dt = _safe_date(as_of)
        if dt is None:
            continue
        if start_dt <= dt <= end_dt:
            matched_dates.append(as_of)

    matched_dates = sorted(set(matched_dates))
    latest = matched_dates[-1] if matched_dates else ""
    return {
        "recent_weeks_requested": int(recent_weeks),
        "history_files_found": int(len(matched_dates)),
        "history_days_found": int(len(matched_dates)),
        "window_start": start_dt.isoformat(),
        "window_end": end_dt.isoformat(),
        "latest_history_as_of_date": latest,
        "status": "ready" if latest == end_dt.isoformat() else ("stale" if matched_dates else "empty"),
    }


def _safe_event_component(value: object, *, fallback: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return fallback
    return "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in raw)


def _manifest_version_id(manifest: Mapping[str, object]) -> str:
    version_id = str(manifest.get("version_id") or "").strip()
    if version_id:
        return version_id
    as_of_date = str(manifest.get("as_of_date") or "unknown").strip() or "unknown"
    job_id = str(manifest.get("job_id") or "manual").strip() or "manual"
    return f"lgbm_ranker__{as_of_date}__{job_id}"


def _normalized_universe_policy(value: object) -> JsonDict:
    policy = _as_dict(value)
    policy_id = str(policy.get("policy_id") or "").strip() or "all_tradable_v1"
    return {
        "policy_id": policy_id,
        "thresholds": _as_dict(policy.get("thresholds")),
    }


def _feature_cols_by_trader(payload: Mapping[str, object]) -> JsonDict:
    effective = _as_dict(payload.get("effective_feature_cols_by_trader"))
    if effective:
        return {str(trader): [str(item) for item in value if str(item).strip()] for trader, value in effective.items() if isinstance(value, list)}
    details = _as_dict(payload.get("feature_scope_details_by_trader"))
    from_details: JsonDict = {}
    for trader, detail in details.items():
        cols = _as_dict(detail).get("feature_cols")
        if isinstance(cols, list):
            from_details[str(trader)] = [str(item) for item in cols if str(item).strip()]
    if from_details:
        return from_details
    cols = payload.get("feature_cols")
    if isinstance(cols, list):
        normalized = [str(item) for item in cols if str(item).strip()]
        return {str(trader): list(normalized) for trader in REQUIRED_TRADERS}
    return {}


def _fixed_recipe_semantic_contract(payload: Mapping[str, object]) -> JsonDict:
    """Extract immutable training semantics without treating rolling dates as a recipe change."""
    snapshot = _as_dict(payload.get("training_parameter_snapshot"))
    return {
        "split_protocol": str(snapshot.get("split_protocol") or payload.get("split_protocol") or "").strip(),
        "deployment_split_role": str(snapshot.get("deployment_split_role") or payload.get("deployment_split_role") or "").strip(),
    }


def _current_metadata_with_manifest_semantics(current_metadata: Mapping[str, object]) -> JsonDict:
    """Read a legacy registry manifest only when its semantic contract was not persisted yet."""
    metadata = dict(current_metadata)
    if all(_fixed_recipe_semantic_contract(metadata).values()):
        return metadata
    manifest_path = Path(str(metadata.get("manifest_path") or "").strip())
    if not manifest_path.is_file():
        return metadata
    try:
        loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return metadata
    if not isinstance(loaded, dict):
        return metadata
    semantics = _fixed_recipe_semantic_contract(loaded)
    for field, value in semantics.items():
        if value and not str(metadata.get(field) or "").strip():
            metadata[field] = value
    return metadata


def _recipe_identity_gate(
    *,
    manifest: Mapping[str, object],
    prequential_oos_evidence: Mapping[str, object] | None,
) -> JsonDict:
    """Require the deployed artifact recipe to equal the OOS candidate recipe."""
    evidence = _as_dict(prequential_oos_evidence)
    candidate_recipe = _as_dict(evidence.get("candidate_recipe"))
    manifest_identity = _as_dict(manifest.get("recipe_identity"))
    if not candidate_recipe:
        return {"ready": False, "reason": "candidate_recipe_missing"}
    if not manifest_identity:
        return {"ready": False, "reason": "manifest_recipe_identity_missing"}
    candidate_identity = build_lgbm_recipe_identity(candidate_recipe)
    ready = (
        str(manifest_identity.get("schema_version") or "") == str(candidate_identity.get("schema_version") or "")
        and str(manifest_identity.get("identity_scope") or "") == str(candidate_identity.get("identity_scope") or "")
        and str(manifest_identity.get("sha256") or "") == str(candidate_identity.get("sha256") or "")
    )
    return {
        "ready": bool(ready),
        "reason": "matched" if ready else "manifest_recipe_identity_mismatch",
        "candidate_identity": candidate_identity,
        "manifest_identity": manifest_identity,
    }


def _universe_policy_change_gate(
    *,
    manifest: Mapping[str, object],
    current_metadata: Mapping[str, object],
    prequential_oos_evidence: Mapping[str, object] | None,
) -> JsonDict:
    candidate_policy = _normalized_universe_policy(manifest.get("universe_policy"))
    incumbent_policy = _normalized_universe_policy(current_metadata.get("universe_policy"))
    changed = candidate_policy != incumbent_policy
    if not changed:
        return {
            "ready": True,
            "changed": False,
            "incumbent_policy": incumbent_policy,
            "candidate_policy": candidate_policy,
            "reason": "unchanged",
        }

    candidate_feature_set = str(manifest.get("feature_set_version") or "").strip()
    incumbent_feature_set = str(current_metadata.get("feature_set_version") or "").strip()
    feature_contract_unchanged = bool(candidate_feature_set) and (candidate_feature_set == incumbent_feature_set and _feature_cols_by_trader(manifest) == _feature_cols_by_trader(current_metadata))
    evidence = _as_dict(prequential_oos_evidence)
    isolated_evidence = str(evidence.get("change_axis") or "").strip() == "universe_policy_only"
    ready = bool(feature_contract_unchanged and isolated_evidence)
    if not feature_contract_unchanged:
        reason = "universe_policy_change_must_not_mix_feature_contract"
    elif not isolated_evidence:
        reason = "universe_policy_change_requires_isolated_prequential_oos"
    else:
        reason = "isolated_universe_policy_change_ready"
    return {
        "ready": ready,
        "changed": True,
        "incumbent_policy": incumbent_policy,
        "candidate_policy": candidate_policy,
        "feature_contract_unchanged": feature_contract_unchanged,
        "prequential_change_axis": str(evidence.get("change_axis") or "").strip(),
        "reason": reason,
    }


def _build_event_id(manifest: Mapping[str, object]) -> str:
    as_of_date = _safe_event_component(manifest.get("as_of_date"), fallback="unknown_date")
    job_id = _safe_event_component(manifest.get("job_id"), fallback="unknown_job")
    return f"selector_weekly_auto_adopt__{as_of_date}__{job_id}"


def _build_report_id(*, event_id: str) -> str:
    return f"{event_id}__receipt_{uuid4().hex[:12]}"


def _build_training_lineage(manifest: Mapping[str, object], *, manifest_path: str) -> JsonDict:
    parameter_snapshot = _as_dict(manifest.get("training_parameter_snapshot"))
    return {
        "training_job_id": str(manifest.get("job_id") or ""),
        "version_id": _manifest_version_id(manifest),
        "as_of_date": str(manifest.get("as_of_date") or ""),
        "manifest_path": str(manifest_path or ""),
        "generated_at": str(manifest.get("timestamp") or manifest.get("generated_at") or ""),
        "training_profile_id": str(manifest.get("training_profile_id") or ""),
        "design_version": str(manifest.get("design_version") or ""),
        "feature_set_version": str(manifest.get("feature_set_version") or ""),
        "label_family_version": str(manifest.get("label_family_version") or ""),
        "universe_policy": _normalized_universe_policy(manifest.get("universe_policy")),
        "train_window_months": parameter_snapshot.get("train_window_months", manifest.get("train_window_months")),
        "sample_time_decay_enabled": bool(parameter_snapshot.get("sample_time_decay_enabled", manifest.get("sample_time_decay_enabled", False))),
        "market_state_weight_enabled": bool(parameter_snapshot.get("market_state_weight_enabled", manifest.get("market_state_weight_enabled", False))),
    }


def validate_prequential_oos_evidence(
    evidence: Mapping[str, object] | None,
    *,
    target_trader_types: set[str] | None = None,
) -> JsonDict:
    payload = _as_dict(evidence)
    folds = _int_or_zero(payload.get("fold_count"))
    status = str(payload.get("status") or "missing").strip().lower()
    schema_version = str(payload.get("schema_version") or "").strip()
    scope = str(payload.get("scope") or "").strip()
    comparison_mode = str(payload.get("comparison_mode") or "").strip()
    sample_weight_anchor_policy = str(payload.get("sample_weight_anchor_policy") or "").strip()
    maturity_partitioning = str(payload.get("maturity_partitioning") or "").strip()
    market_env_model_version_id = str(
        payload.get("market_env_model_version_id") or ""
    ).strip()
    market_env_input_identity = _as_dict(payload.get("market_env_input_identity"))
    market_env_source_scope_valid = (
        str(market_env_input_identity.get("model_source_scope") or "") == "formal_registry"
    )
    market_env_input_identity_valid = _prequential_market_env_identity_valid(
        market_env_input_identity,
        expected_model_version_id=market_env_model_version_id,
    )
    resolved_promotion_topk = _int_or_zero(payload.get("promotion_topk"))
    targets = set(target_trader_types or set(REQUIRED_TRADERS))
    raw_promotion_horizons = _as_dict(payload.get("promotion_horizon_days_by_trader"))
    all_expected_promotion_horizons = {trader: int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_HORIZON_DAYS_BY_TRADER[trader]) for trader in REQUIRED_TRADERS}
    promotion_horizons_valid = bool(
        targets
        and targets.issubset(set(REQUIRED_TRADERS))
        and targets.issubset(set(raw_promotion_horizons))
        and set(raw_promotion_horizons).issubset(set(REQUIRED_TRADERS))
        and all(
            isinstance(raw_promotion_horizons.get(trader), int) and not isinstance(raw_promotion_horizons.get(trader), bool) and raw_promotion_horizons.get(trader) == expected_days
            for trader, expected_days in all_expected_promotion_horizons.items()
            if trader in targets
        )
    )
    lookahead_by_trader = _as_dict(payload.get("label_lookahead_trading_days_by_trader"))
    evidence_by_lookahead = _as_dict(payload.get("evidence_by_lookahead"))
    candidate_recipe = _as_dict(payload.get("candidate_recipe"))
    incumbent_recipe = _as_dict(payload.get("incumbent_recipe"))
    candidate_target_encoding = str(candidate_recipe.get("target_encoding") or LGBM_TARGET_ENCODING_DEFAULT).strip()
    candidate_label_overrides = _as_dict(candidate_recipe.get("label_spec_overrides_by_trader"))
    incumbent_label_overrides = _as_dict(incumbent_recipe.get("label_spec_overrides_by_trader"))
    embargo_contract_valid = True
    market_env_model_version_valid = bool(market_env_model_version_id)
    scoped_outcomes_passed = True
    for trader in targets:
        expected_raw = lookahead_by_trader.get(trader)
        receipt_lookahead = int(expected_raw) if isinstance(expected_raw, int) and not isinstance(expected_raw, bool) else 0
        horizon_days = int(STOCK_SELECTION_LGBM_FORMAL_TRAINING_HORIZON_DAYS_BY_TRADER.get(trader, 0))
        contract_lookahead = (
            max(
                resolve_ranker_label_lookahead_trading_days(
                    trader_type=trader,
                    horizon_days=horizon_days,
                    entry_delay_days=1,
                    label_spec_overrides=_as_dict(candidate_label_overrides.get(trader)),
                ),
                resolve_ranker_label_lookahead_trading_days(
                    trader_type=trader,
                    horizon_days=horizon_days,
                    entry_delay_days=1,
                    label_spec_overrides=_as_dict(incumbent_label_overrides.get(trader)),
                ),
            )
            if horizon_days > 0
            else 0
        )
        matching_nodes = [_as_dict(raw_node) for raw_node in evidence_by_lookahead.values() if trader in set(_list_of_str(_as_dict(raw_node).get("trader_types")))]
        if receipt_lookahead <= 0 or receipt_lookahead != contract_lookahead or len(matching_nodes) != 1:
            embargo_contract_valid = False
            break
        node = matching_nodes[0]
        scoped_evidence = _as_dict(node.get("evidence"))
        if (
            str(scoped_evidence.get("market_env_model_version_id") or "").strip()
            != market_env_model_version_id
        ):
            market_env_model_version_valid = False
        if _as_dict(scoped_evidence.get("market_env_input_identity")) != market_env_input_identity:
            market_env_input_identity_valid = False
        scoped_status = str(scoped_evidence.get("status") or "").strip().lower()
        raw_folds = scoped_evidence.get("folds")
        fold_rows = raw_folds if isinstance(raw_folds, list) else []
        scoped_fold_count_raw = scoped_evidence.get("fold_count")
        scoped_fold_count = int(scoped_fold_count_raw) if isinstance(scoped_fold_count_raw, int) and not isinstance(scoped_fold_count_raw, bool) else 0
        fold_numbers = sorted(_int_or_zero(_as_dict(raw_fold).get("fold_number")) for raw_fold in fold_rows)
        if not all(
            isinstance(raw_fold, dict)
            and _prequential_market_env_fold_identity_valid(
                _as_dict(raw_fold),
                run_identity=market_env_input_identity,
            )
            for raw_fold in fold_rows
        ):
            market_env_input_identity_valid = False
        trader_summary = _as_dict(_as_dict(scoped_evidence.get("summary_by_trader")).get(trader))
        raw_fold_deltas = trader_summary.get("fold_deltas")
        fold_deltas = [_as_dict(fold_delta) for fold_delta in raw_fold_deltas if isinstance(fold_delta, dict)] if isinstance(raw_fold_deltas, list) else []
        summary_fold_numbers = sorted(_int_or_zero(fold_delta.get("fold_number")) for fold_delta in fold_deltas)
        scoped_eligible = set(_list_of_str(scoped_evidence.get("promotion_eligible_traders")))
        scoped_outcomes_passed = bool(
            scoped_outcomes_passed
            and scoped_status in {"passed", "partial_passed"}
            and trader in scoped_eligible
        )
        if (
            node.get("label_lookahead_trading_days") != contract_lookahead
            or str(scoped_evidence.get("schema_version") or "") != _PREQUENTIAL_OOS_SCHEMA_VERSION
            or str(scoped_evidence.get("scope") or "") != _PREQUENTIAL_OOS_SCOPE
            or str(scoped_evidence.get("comparison_mode") or "") != comparison_mode
            or _int_or_zero(scoped_evidence.get("promotion_topk")) != int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK)
            or scoped_evidence.get("label_lookahead_trading_days") != contract_lookahead
            or str(scoped_evidence.get("sample_weight_anchor_policy") or "") != STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY
            or _targeted_recipe_identity(
                _as_dict(scoped_evidence.get("candidate_recipe")),
                trader_type=trader,
            )
            != _targeted_recipe_identity(candidate_recipe, trader_type=trader)
            or _targeted_recipe_identity(
                _as_dict(scoped_evidence.get("incumbent_recipe")),
                trader_type=trader,
            )
            != _targeted_recipe_identity(incumbent_recipe, trader_type=trader)
            or scoped_fold_count != 4
            or len(fold_rows) != 4
            or fold_numbers != [1, 2, 3, 4]
            or any(not isinstance(raw_fold, dict) or raw_fold.get("embargo_trading_days") != contract_lookahead or raw_fold.get("comparable") is not True for raw_fold in fold_rows)
            or trader_summary.get("status") != "ready"
            or _int_or_zero(trader_summary.get("fold_count")) != 4
            or _int_or_zero(_as_dict(trader_summary.get("latest_fold")).get("fold_number")) != 4
            or summary_fold_numbers != [1, 2, 3, 4]
        ):
            embargo_contract_valid = False
            break
    eligible = {str(item).strip().lower() for item in _list_of_str(payload.get("promotion_eligible_traders")) if str(item).strip()}
    contract_reason = ""
    if schema_version != _PREQUENTIAL_OOS_SCHEMA_VERSION:
        contract_reason = "schema_version_invalid"
    elif scope != _PREQUENTIAL_OOS_SCOPE:
        contract_reason = "scope_invalid"
    elif comparison_mode not in _PREQUENTIAL_OOS_COMPARISON_MODES:
        contract_reason = "comparison_mode_invalid"
    elif sample_weight_anchor_policy != STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY:
        contract_reason = "sample_weight_anchor_policy_invalid"
    elif candidate_target_encoding != LGBM_TARGET_ENCODING_DEFAULT:
        contract_reason = "research_only_target_encoding_not_promotable"
    elif maturity_partitioning != _PREQUENTIAL_OOS_MATURITY_PARTITIONING:
        contract_reason = "maturity_partitioning_invalid"
    elif resolved_promotion_topk != int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK):
        contract_reason = "promotion_topk_invalid"
    elif folds != 4:
        contract_reason = "fold_count_invalid"
    elif not promotion_horizons_valid:
        contract_reason = "promotion_horizon_days_by_trader_invalid"
    elif not market_env_model_version_valid:
        contract_reason = "market_env_model_version_invalid"
    elif not market_env_source_scope_valid:
        contract_reason = "market_env_model_source_scope_not_promotable"
    elif not embargo_contract_valid:
        contract_reason = "embargo_evidence_invalid"
    elif not market_env_input_identity_valid:
        contract_reason = "market_env_input_identity_invalid"
    outcome_passed = bool(
        targets
        and targets.issubset(eligible)
        and folds == 4
        and status in {"passed", "partial_passed"}
        and scoped_outcomes_passed
    )
    ready = bool(not contract_reason and outcome_passed)
    return {
        "ready": bool(ready),
        "status": status,
        "fold_count": int(folds),
        "schema_version": schema_version,
        "scope": scope,
        "comparison_mode": comparison_mode,
        "sample_weight_anchor_policy": sample_weight_anchor_policy,
        "maturity_partitioning": maturity_partitioning,
        "promotion_topk": int(resolved_promotion_topk),
        "market_env_model_version_id": market_env_model_version_id,
        "market_env_model_version_valid": bool(market_env_model_version_valid),
        "market_env_source_scope_valid": bool(market_env_source_scope_valid),
        "market_env_input_identity_valid": bool(market_env_input_identity_valid),
        "embargo_evidence_valid": bool(embargo_contract_valid),
        "evidence_id": str(payload.get("evidence_id") or ""),
        "target_trader_types": sorted(targets),
        "promotion_eligible_traders": sorted(eligible),
        "reason": (
            "passed"
            if ready
            else (
                "missing"
                if not payload
                else (contract_reason or "prequential_oos_evidence_not_passed")
            )
        ),
    }


def validate_price_contract_transition(
    evidence: Mapping[str, object] | None,
    *,
    current_metadata: Mapping[str, object] | None,
    target_trader_types: set[str],
) -> JsonDict:
    """Allow adjusted recipe migration first, then same-contract weekly refreshes."""

    payload = _as_dict(evidence)
    candidate_recipe = _as_dict(payload.get("candidate_recipe"))
    comparison_mode = str(payload.get("comparison_mode") or "").strip()
    candidate_feature_set = str(
        candidate_recipe.get("feature_set_version_override")
        or candidate_recipe.get("feature_set_version")
        or STOCK_SELECTION_LGBM_FEATURE_SET_VERSION
    ).strip()
    candidate_price_contract = get_stock_selection_price_contract(candidate_feature_set)
    candidate_price_semantics = str(candidate_price_contract.get("price_adjustment_semantics") or "").strip()
    explicit_candidate_price_semantics = str(candidate_recipe.get("price_adjustment_semantics") or "").strip()
    targets = {str(item).strip().lower() for item in target_trader_types if str(item).strip()}
    base: JsonDict = {
        "candidate_feature_set_version": candidate_feature_set,
        "candidate_price_adjustment_semantics": candidate_price_semantics,
        "comparison_mode": comparison_mode,
        "target_trader_types": sorted(targets),
    }
    if not targets or not targets.issubset(set(REQUIRED_TRADERS)):
        return {**base, "ready": False, "reason": "price_contract_target_traders_invalid"}
    if (
        candidate_feature_set != STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION
        or candidate_price_semantics != STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR
    ):
        return {**base, "ready": False, "reason": "adjusted_price_candidate_required"}
    if explicit_candidate_price_semantics and explicit_candidate_price_semantics != candidate_price_semantics:
        return {**base, "ready": False, "reason": "candidate_price_adjustment_semantics_conflict"}
    if comparison_mode == "recipe_delta_paired_v1":
        return {**base, "ready": True, "reason": "adjusted_price_recipe_delta_ready"}
    if comparison_mode != "weekly_refresh_vs_prior_week_hold_v1":
        return {**base, "ready": False, "reason": "price_contract_comparison_mode_invalid"}

    metadata = _as_dict(current_metadata)
    feature_set_by_trader = _as_dict(metadata.get("feature_set_version_by_trader"))
    price_semantics_by_trader = _as_dict(metadata.get("price_adjustment_semantics_by_trader"))
    price_identity_by_trader = _as_dict(metadata.get("price_input_identity_by_trader"))
    selector_matrix = _as_dict(metadata.get("selector_model_matrix_by_trader"))
    current_rows: JsonDict = {}
    invalid_traders: list[str] = []
    for trader in sorted(targets):
        matrix_row = _as_dict(selector_matrix.get(trader))
        current_feature_set = str(
            feature_set_by_trader.get(trader)
            or matrix_row.get("feature_set_version")
            or metadata.get("feature_set_version")
            or STOCK_SELECTION_LGBM_FEATURE_SET_VERSION
        ).strip()
        current_price_semantics = str(
            price_semantics_by_trader.get(trader)
            or matrix_row.get("price_adjustment_semantics")
            or metadata.get("price_adjustment_semantics")
            or STOCK_SELECTION_PRICE_ADJUSTMENT_RAW
        ).strip()
        price_identity = _as_dict(price_identity_by_trader.get(trader))
        price_identity_ready = bool(str(price_identity.get("identity_scope") or "").strip())
        row_ready = bool(
            current_feature_set == candidate_feature_set
            and current_price_semantics == candidate_price_semantics
            and price_identity_ready
        )
        current_rows[trader] = {
            "feature_set_version": current_feature_set,
            "price_adjustment_semantics": current_price_semantics,
            "price_input_identity_ready": price_identity_ready,
            "ready": row_ready,
        }
        if not row_ready:
            invalid_traders.append(trader)
    return {
        **base,
        "ready": not invalid_traders,
        "reason": "adjusted_price_weekly_refresh_ready" if not invalid_traders else "weekly_refresh_requires_adjusted_current",
        "current_by_trader": current_rows,
        "invalid_traders": invalid_traders,
    }


def _manifest_price_contract_gate(
    *,
    manifest: Mapping[str, object],
    transition_gate: Mapping[str, object],
    target_trader_types: set[str],
) -> JsonDict:
    expected_feature_set = str(transition_gate.get("candidate_feature_set_version") or "").strip()
    expected_price_semantics = str(transition_gate.get("candidate_price_adjustment_semantics") or "").strip()
    parameter_snapshot = _as_dict(manifest.get("training_parameter_snapshot"))
    manifest_feature_set = str(manifest.get("feature_set_version") or parameter_snapshot.get("feature_set_version") or "").strip()
    manifest_price_semantics = str(
        manifest.get("price_adjustment_semantics")
        or parameter_snapshot.get("price_adjustment_semantics")
        or ""
    ).strip()
    manifest_price_identity = _as_dict(manifest.get("price_input_identity"))
    raw_models = manifest.get("models")
    model_rows = raw_models if isinstance(raw_models, list) else []
    rows_by_trader = {
        str(row.get("trader_type") or "").strip().lower(): row
        for row in model_rows
        if isinstance(row, dict) and bool(row.get("success"))
    }
    invalid_traders: list[str] = []
    for trader in sorted(target_trader_types):
        row = _as_dict(rows_by_trader.get(trader))
        row_feature_set = str(row.get("feature_set_version") or manifest_feature_set).strip()
        row_price_semantics = str(row.get("price_adjustment_semantics") or manifest_price_semantics).strip()
        row_price_identity = _as_dict(row.get("price_input_identity"))
        if (
            row_feature_set != expected_feature_set
            or row_price_semantics != expected_price_semantics
            or not str(row_price_identity.get("identity_scope") or "").strip()
        ):
            invalid_traders.append(trader)
    ready = bool(
        expected_feature_set == STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION
        and expected_price_semantics == STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR
        and manifest_feature_set == expected_feature_set
        and manifest_price_semantics == expected_price_semantics
        and str(manifest_price_identity.get("identity_scope") or "").strip()
        and not invalid_traders
    )
    return {
        "ready": ready,
        "reason": "adjusted_price_manifest_ready" if ready else "adjusted_price_manifest_contract_mismatch",
        "expected_feature_set_version": expected_feature_set,
        "expected_price_adjustment_semantics": expected_price_semantics,
        "manifest_feature_set_version": manifest_feature_set,
        "manifest_price_adjustment_semantics": manifest_price_semantics,
        "manifest_price_input_identity_ready": bool(str(manifest_price_identity.get("identity_scope") or "").strip()),
        "invalid_traders": invalid_traders,
    }


def _manifest_market_env_lineage_gate(
    *,
    manifest: Mapping[str, object],
    prequential_oos_evidence: Mapping[str, object] | None,
    target_trader_types: set[str],
) -> JsonDict:
    expected_id = str(
        _as_dict(prequential_oos_evidence).get("market_env_model_version_id")
        or ""
    ).strip()
    successful = _successful_models(manifest)
    invalid_traders = sorted(
        trader
        for trader in target_trader_types
        if str(
            _as_dict(successful.get(trader)).get("market_env_model_version_id")
            or ""
        ).strip()
        != expected_id
    )
    ready = bool(expected_id and not invalid_traders)
    return {
        "ready": ready,
        "reason": (
            "matched" if ready else "market_env_model_version_lineage_invalid"
        ),
        "market_env_model_version_id": expected_id,
        "invalid_traders": invalid_traders,
    }


def _prequential_oos_gate(
    evidence: Mapping[str, object] | None,
    *,
    target_trader_types: set[str] | None = None,
) -> JsonDict:
    """Compatibility wrapper for existing diagnostics and tests."""

    return validate_prequential_oos_evidence(
        evidence,
        target_trader_types=target_trader_types,
    )


def _prune_history_reports(*, event_id: str) -> JsonDict:
    """只裁剪本服务自有回执，模型和 manifest 仍由资产留存索引治理。"""
    if not OUT_HISTORY_DIR.exists():
        return {"status": "skipped", "reason": "history_dir_missing", "kept_count": 0}
    reports = sorted(
        OUT_HISTORY_DIR.glob("*_stock_selector_auto_promotion.json"),
        key=lambda path: (path.stat().st_mtime, path.name),
        reverse=True,
    )
    retained = reports[:MAX_HISTORY_REPORTS]
    removed: list[str] = []
    failed: list[JsonDict] = []
    for path in reports[MAX_HISTORY_REPORTS:]:
        try:
            path.unlink()
            removed.append(path.as_posix())
        except (OSError, PermissionError, FileNotFoundError) as exc:
            failed.append({"path": path.as_posix(), "error": str(exc)})
    return {
        "status": "success" if not failed else "partial",
        "event_id": event_id,
        "max_history_reports": MAX_HISTORY_REPORTS,
        "kept_count": len(retained),
        "removed_report_files": removed,
        "failed_removals": failed,
    }


def auto_promote_stock_selector_manifest(
    *,
    manifest: Mapping[str, object],
    manifest_path: str,
    runtime_dir: str | Path,
    model_dir: str | Path,
    env_tag: str = "global",
    recent_weeks: int = 8,
    prequential_oos_evidence: Mapping[str, object] | None = None,
    target_trader_types: list[str] | tuple[str, ...] | None = None,
) -> JsonDict:
    runtime_root = Path(runtime_dir)
    generated_at = _utc_now_iso()
    manifest_payload: JsonDict = dict(manifest)
    event_id = _build_event_id(manifest_payload)
    report_id = _build_report_id(event_id=event_id)
    training_lineage = _build_training_lineage(manifest_payload, manifest_path=manifest_path)
    registry = get_stock_selector_config_registry(bootstrap=True)
    registry.ensure_bootstrap_defaults(env_tag=env_tag)

    current_before = _as_dict(registry.get_current(env_tag))
    successful = _successful_models(manifest_payload)
    successful_traders = sorted(successful.keys())
    target_traders = {str(item).strip().lower() for item in list(target_trader_types or []) if str(item).strip()}
    unknown_targets = sorted(target_traders.difference(set(REQUIRED_TRADERS)))
    if unknown_targets:
        raise ValueError(f"invalid_target_trader_types:{','.join(unknown_targets)}")
    required_traders = sorted(target_traders) if target_traders else list(REQUIRED_TRADERS)
    missing_traders = [x for x in required_traders if x not in successful]
    prequential_gate = validate_prequential_oos_evidence(
        prequential_oos_evidence,
        target_trader_types=target_traders or set(REQUIRED_TRADERS),
    )
    current_metadata = _current_metadata_with_manifest_semantics(_dict_at(current_before, "metadata"))
    price_contract_gate = validate_price_contract_transition(
        prequential_oos_evidence,
        current_metadata=current_metadata,
        target_trader_types=target_traders or set(REQUIRED_TRADERS),
    )
    manifest_price_contract_gate = _manifest_price_contract_gate(
        manifest=manifest_payload,
        transition_gate=price_contract_gate,
        target_trader_types=target_traders or set(REQUIRED_TRADERS),
    )
    manifest_market_env_lineage_gate = _manifest_market_env_lineage_gate(
        manifest=manifest_payload,
        prequential_oos_evidence=prequential_oos_evidence,
        target_trader_types=target_traders or set(REQUIRED_TRADERS),
    )
    universe_policy_gate = _universe_policy_change_gate(
        manifest=manifest_payload,
        current_metadata=current_metadata,
        prequential_oos_evidence=prequential_oos_evidence,
    )
    recipe_identity_gate = _recipe_identity_gate(
        manifest=manifest_payload,
        prequential_oos_evidence=prequential_oos_evidence,
    )
    gate = {
        "structural_ready": not missing_traders,
        "prequential_oos_ready": bool(prequential_gate["ready"]),
        "price_contract_ready": bool(price_contract_gate["ready"]),
        "manifest_price_contract_ready": bool(manifest_price_contract_gate["ready"]),
        "manifest_market_env_lineage_ready": bool(
            manifest_market_env_lineage_gate["ready"]
        ),
        "universe_policy_ready": bool(universe_policy_gate["ready"]),
        "recipe_identity_ready": bool(recipe_identity_gate["ready"]),
        "required_traders": list(required_traders),
        "target_trader_types": sorted(target_traders),
        "successful_traders": successful_traders,
        "missing_traders": missing_traders,
        "manifest_path_exists": bool(str(manifest_path).strip()),
    }

    recent_window = _summarize_recent_window(
        runtime_dir=runtime_root,
        end_date=str(manifest.get("as_of_date") or ""),
        recent_weeks=recent_weeks,
    )
    current_after: JsonDict | None = None
    artifact_retention: JsonDict = {
        "status": "protected",
        "policy": "model_asset_retention_index_v1",
        "weekly_auto_delete_allowed": False,
        "reason": "weekly_training_must_not_delete_current_previous_or_unreviewed_history_models",
        "model_dir_argument": str(model_dir),
    }

    if (
        not gate["structural_ready"]
        or not gate["prequential_oos_ready"]
        or not gate["price_contract_ready"]
        or not gate["manifest_price_contract_ready"]
        or not gate["manifest_market_env_lineage_ready"]
        or not gate["universe_policy_ready"]
        or not gate["recipe_identity_ready"]
    ):
        block_reason = (
            "missing_successful_traders"
            if not gate["structural_ready"]
            else (
                "prequential_oos_evidence_not_ready"
                if not gate["prequential_oos_ready"]
                else (
                    str(price_contract_gate["reason"])
                    if not gate["price_contract_ready"]
                    else (
                        str(manifest_price_contract_gate["reason"])
                        if not gate["manifest_price_contract_ready"]
                        else (
                            str(manifest_market_env_lineage_gate["reason"])
                            if not gate["manifest_market_env_lineage_ready"]
                            else (
                                str(universe_policy_gate["reason"])
                                if not gate["universe_policy_ready"]
                                else (f"recipe_identity_{recipe_identity_gate['reason']}" if not gate["recipe_identity_ready"] else "promotion_gate_not_ready")
                            )
                        )
                    )
                )
            )
        )
        decision = {
            "status": "blocked",
            "reason": block_reason,
            "promotion_compare_policy": "prequential_4fold_mean_and_latest_raw_top20_v2",
            "recent_window_diagnostic_weeks": int(recent_weeks),
            "auto_adopted": False,
            "event_id": event_id,
            "version_id_before": str(current_before.get("version_id") or ""),
            "version_id_after": str(current_before.get("version_id") or ""),
            "notice_ack_required": False,
            "notice_ack_blocks_effective": False,
        }
    else:
        current_after = registry.adopt_lgbm_ranker_manifest(
            env_tag=env_tag,
            manifest=dict(manifest_payload),
            manifest_path=str(manifest_path or ""),
            note="weekly_paired_oos_promotion",
            target_trader_types=sorted(target_traders) or None,
            activation_date=_activation_date_from_generated_at(generated_at),
        )
        current_after = dict(current_after)
        before_meta = _dict_at(current_before, "metadata")
        after_meta = _dict_at(current_after, "metadata")
        tracked_fields = (
            "design_version",
            "feature_set_version",
            "label_family_version",
            "training_profile_id",
            "universe_policy",
        )
        changed_fields = [field for field in tracked_fields if before_meta.get(field) != after_meta.get(field)]

        decision = {
            "status": "success",
            "reason": "paired_prequential_oos_auto_promotion",
            "promotion_compare_policy": "prequential_4fold_mean_and_latest_raw_top20_v2",
            "recent_window_diagnostic_weeks": int(recent_weeks),
            "auto_adopted": True,
            "event_id": event_id,
            "version_id_before": str(current_before.get("version_id") or ""),
            "version_id_after": str(current_after.get("version_id") or ""),
            "notice_ack_required": True,
            "notice_ack_blocks_effective": False,
            "changed_fields": changed_fields,
            "target_trader_types": sorted(target_traders),
        }

    after_effective = current_after or current_before
    after_meta = _dict_at(after_effective, "metadata")
    changed_fields = _list_of_str(decision.get("changed_fields"))
    version_change = {
        "version_id_before": str(current_before.get("version_id") or ""),
        "version_id_after": str(after_effective.get("version_id") or ""),
        "changed_fields": changed_fields,
        "label_version_changed": "label_family_version" in set(changed_fields),
    }
    notice = {
        "page_key": "promotion_review",
        "title": "LGBM 自动晋级通知",
        "summary": (
            f"LGBM 已自动晋级到 {str(after_effective.get('version_id') or 'unknown')}；"
            f"当前训练 profile={str(after_meta.get('training_profile_id') or '') or 'unknown'}；"
            "本通知仅要求人工已知悉，不阻塞已生效版本。"
        ),
        "ack_semantics": "已阅/已知悉，不阻塞生效",
    }
    report: JsonDict = {
        "schema_version": "stock_selector_weekly_auto_adoption_v2",
        "event_id": event_id,
        "report_id": report_id,
        "generated_at": generated_at,
        "status": str(decision.get("status") or "unknown"),
        "manifest_path": str(manifest_path or ""),
        "manifest_as_of_date": str(manifest.get("as_of_date") or ""),
        "training_lineage": training_lineage,
        "decision": decision,
        "gate": gate,
        "prequential_oos_evidence": dict(prequential_oos_evidence or {}),
        "prequential_oos_gate": prequential_gate,
        "price_contract_gate": price_contract_gate,
        "manifest_price_contract_gate": manifest_price_contract_gate,
        "manifest_market_env_lineage_gate": manifest_market_env_lineage_gate,
        "universe_policy_gate": universe_policy_gate,
        "recipe_identity_gate": recipe_identity_gate,
        "recent_window": recent_window,
        "version_change": version_change,
        "current_before": current_before,
        "current_after": after_effective,
        "artifact_retention": artifact_retention,
        "notice": notice,
    }

    _write_json(OUT_LAST, report)
    hist_name = f"{report_id}_stock_selector_auto_promotion.json"
    _write_json(OUT_HISTORY_DIR / hist_name, report)
    report["report_retention"] = _prune_history_reports(event_id=event_id)
    _write_json(OUT_LAST, report)
    _write_json(OUT_HISTORY_DIR / hist_name, report)
    return report


__all__ = [
    "OUT_HISTORY_DIR",
    "OUT_LAST",
    "REQUIRED_TRADERS",
    "auto_promote_stock_selector_manifest",
    "validate_price_contract_transition",
]
