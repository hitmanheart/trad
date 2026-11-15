"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_lgbm_weekly_training.py
文件名：scheduler_training_mixin_lgbm_weekly_training.py
文件职责：
- 提供周度股性补缺任务与正式 LGBM 周训任务的调度执行薄封装；
- 复用现有 stock_behavior runtime 与 LGBM 训练 runtime，避免新增脑裂训练链路。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from contextlib import ExitStack
from datetime import datetime
from math import isclose, isfinite
from pathlib import Path
from typing import Protocol, TypedDict, cast, runtime_checkable

from config.path_manager import get_path_manager
from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS,
    STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
    STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_HORIZON_DAYS_BY_TRADER,
    STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK,
    STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
    validate_stock_selection_lgbm_formal_recipe,
)
from share.exceptions.core_exceptions import ValidationError
from share.types import TaskStatus
from zinfra.logging import get_logger
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zservices.training.lgbm_training_runtime_ranker_config import (
    build_lgbm_recipe_identity,
)

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

JsonDict = dict[str, object]
JsonList = list[object]


class _LGBMTrainingRecipe(TypedDict, total=False):
    risk_adjusted_label: bool
    risk_adjusted_epsilon: float
    industry_neutral_label: bool
    train_window_months: int
    val_window_months: int
    test_window_months: int
    feature_warmup_trading_days: int
    sample_time_decay_enabled: bool
    sample_time_decay_half_life_days: int
    sample_time_decay_weight_min: float
    sample_time_decay_weight_max: float
    market_state_weight_enabled: bool
    market_state_weight_profile: str
    training_profile_id: str | None
    excluded_feature_groups: list[str]
    excluded_features: list[str]
    feature_scope_spec_by_trader: Mapping[str, object]
    label_spec_overrides_by_trader: Mapping[str, object]
    new_feature_coverage_gate_mode: str
    allow_experimental_research_label_families: bool
    max_date_yyyymmdd_override: str | None
    feature_set_version_override: str | None
    feature_cols_override: list[str]
    lgbm_ranker_overrides: Mapping[str, object]
    lgbm_ranker_overrides_by_trader: Mapping[str, object]
    exact_split_date_ranges: Mapping[str, object]
    exact_split_date_ranges_by_trader: Mapping[str, object]
    deployment_refit_all_mature_splits: bool
    shared_dataset_cache_run_id: str | None
    shared_dataset_source_start_yyyymmdd: str | None
    stock_behavior_allow_refresh: bool


@runtime_checkable
class _Closeable(Protocol):
    def close(self) -> object: ...


class _StockSelectorRegistryReader(Protocol):
    def get_current(self, env_tag: str) -> Mapping[str, object] | None: ...


LGBM_WEEKLY_ASSET_INDEX_RECONCILE_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)
LGBM_WEEKLY_SHADOW_MANIFEST_UPDATE_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    ValidationError,
    KeyError,
    AttributeError,
    RuntimeError,
)
_STYLE_FIT_SHADOW_METADATA_KEYS = (
    "style_fit_source_mode",
    "style_fit_shadow_version_id",
    "style_fit_shadow_label_version",
    "style_fit_shadow_artifact_path",
    "style_fit_shadow_trained_at",
    "style_fit_shadow_status",
    "style_fit_shadow_refreshed_at",
)
_STYLE_FIT_SHADOW_OPTIONAL_METADATA_KEYS = ("style_fit_shadow_design_version",)
LGBM_WEEKLY_PREPARE_TASK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
LGBM_WEEKLY_TRAINING_TASK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)


def _list_stock_daily_snapshot_days(*, daily_dir: Path) -> list[str]:
    days: list[str] = []
    for path in daily_dir.glob("*_stock_daily.csv"):
        stem = path.stem
        prefix = stem.split("_", 1)[0]
        if len(prefix) == 8 and prefix.isdigit():
            days.append(prefix)
    return sorted(set(days))


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _as_str_list(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _apply_lgbm_recipe_overrides(
    recipe: _LGBMTrainingRecipe,
    raw_overrides: Mapping[str, object],
) -> None:
    """只接受 runtime 已声明的训练配方字段，避免 scheduler metadata 成为无类型旁路。"""
    if "risk_adjusted_label" in raw_overrides:
        recipe["risk_adjusted_label"] = bool(raw_overrides["risk_adjusted_label"])
    if "industry_neutral_label" in raw_overrides:
        recipe["industry_neutral_label"] = bool(raw_overrides["industry_neutral_label"])
    if "sample_time_decay_enabled" in raw_overrides:
        recipe["sample_time_decay_enabled"] = bool(raw_overrides["sample_time_decay_enabled"])
    if "market_state_weight_enabled" in raw_overrides:
        recipe["market_state_weight_enabled"] = bool(raw_overrides["market_state_weight_enabled"])
    if "allow_experimental_research_label_families" in raw_overrides:
        recipe["allow_experimental_research_label_families"] = bool(raw_overrides["allow_experimental_research_label_families"])
    if "deployment_refit_all_mature_splits" in raw_overrides:
        recipe["deployment_refit_all_mature_splits"] = bool(raw_overrides["deployment_refit_all_mature_splits"])
    if "stock_behavior_allow_refresh" in raw_overrides:
        recipe["stock_behavior_allow_refresh"] = bool(raw_overrides["stock_behavior_allow_refresh"])
    if "train_window_months" in raw_overrides:
        recipe["train_window_months"] = _int_metadata_or_default(raw_overrides["train_window_months"], 0)
    if "val_window_months" in raw_overrides:
        recipe["val_window_months"] = _int_metadata_or_default(raw_overrides["val_window_months"], 0)
    if "test_window_months" in raw_overrides:
        recipe["test_window_months"] = _int_metadata_or_default(raw_overrides["test_window_months"], 0)
    if "feature_warmup_trading_days" in raw_overrides:
        recipe["feature_warmup_trading_days"] = _int_metadata_or_default(raw_overrides["feature_warmup_trading_days"], 0)
    if "sample_time_decay_half_life_days" in raw_overrides:
        recipe["sample_time_decay_half_life_days"] = _int_metadata_or_default(raw_overrides["sample_time_decay_half_life_days"], 0)
    if "risk_adjusted_epsilon" in raw_overrides:
        recipe["risk_adjusted_epsilon"] = _float_metadata_or_default(raw_overrides["risk_adjusted_epsilon"], 0.005)
    if "sample_time_decay_weight_min" in raw_overrides:
        recipe["sample_time_decay_weight_min"] = _float_metadata_or_default(raw_overrides["sample_time_decay_weight_min"], 0.0)
    if "sample_time_decay_weight_max" in raw_overrides:
        recipe["sample_time_decay_weight_max"] = _float_metadata_or_default(raw_overrides["sample_time_decay_weight_max"], 0.0)
    if "market_state_weight_profile" in raw_overrides:
        recipe["market_state_weight_profile"] = str(raw_overrides["market_state_weight_profile"])
    if "new_feature_coverage_gate_mode" in raw_overrides:
        recipe["new_feature_coverage_gate_mode"] = str(raw_overrides["new_feature_coverage_gate_mode"])
    if "training_profile_id" in raw_overrides:
        value = raw_overrides["training_profile_id"]
        recipe["training_profile_id"] = str(value) if value is not None else None
    if "max_date_yyyymmdd_override" in raw_overrides:
        value = raw_overrides["max_date_yyyymmdd_override"]
        recipe["max_date_yyyymmdd_override"] = str(value) if value is not None else None
    if "feature_set_version_override" in raw_overrides:
        value = raw_overrides["feature_set_version_override"]
        recipe["feature_set_version_override"] = str(value) if value is not None else None
    if "shared_dataset_cache_run_id" in raw_overrides:
        value = raw_overrides["shared_dataset_cache_run_id"]
        recipe["shared_dataset_cache_run_id"] = str(value) if value is not None else None
    if "shared_dataset_source_start_yyyymmdd" in raw_overrides:
        value = raw_overrides["shared_dataset_source_start_yyyymmdd"]
        recipe["shared_dataset_source_start_yyyymmdd"] = str(value) if value is not None else None
    if "excluded_feature_groups" in raw_overrides:
        recipe["excluded_feature_groups"] = _as_str_list(raw_overrides["excluded_feature_groups"])
    if "excluded_features" in raw_overrides:
        recipe["excluded_features"] = _as_str_list(raw_overrides["excluded_features"])
    if "feature_cols_override" in raw_overrides:
        recipe["feature_cols_override"] = _as_str_list(raw_overrides["feature_cols_override"])
    if "feature_scope_spec_by_trader" in raw_overrides:
        recipe["feature_scope_spec_by_trader"] = _as_dict(raw_overrides["feature_scope_spec_by_trader"])
    if "label_spec_overrides_by_trader" in raw_overrides:
        recipe["label_spec_overrides_by_trader"] = _as_dict(raw_overrides["label_spec_overrides_by_trader"])
    if "lgbm_ranker_overrides" in raw_overrides:
        recipe["lgbm_ranker_overrides"] = _as_dict(raw_overrides["lgbm_ranker_overrides"])
    if "lgbm_ranker_overrides_by_trader" in raw_overrides:
        recipe["lgbm_ranker_overrides_by_trader"] = _as_dict(raw_overrides["lgbm_ranker_overrides_by_trader"])
    if "exact_split_date_ranges" in raw_overrides:
        recipe["exact_split_date_ranges"] = _as_dict(raw_overrides["exact_split_date_ranges"])


def _formal_lgbm_recipe_deviation(recipe: Mapping[str, object]) -> str:
    """Return a deterministic error when formal metadata tries to reopen retired windows."""

    return validate_stock_selection_lgbm_formal_recipe(recipe)


def _validated_prequential_promotion_eligible_traders(
    evidence: Mapping[str, object],
    *,
    allowed_trader_types: list[str],
    current_metadata: Mapping[str, object] | None = None,
    enforce_price_transition: bool = True,
) -> list[str]:
    """Return only explicitly eligible traders backed by the promotion validator."""

    from zservices.trading.stock_selector_auto_promotion_service import (
        validate_prequential_oos_evidence,
        validate_price_contract_transition,
    )

    allowed = {str(item).strip().lower() for item in allowed_trader_types if str(item).strip()}
    raw_eligible = [str(item).strip().lower() for item in _as_list(evidence.get("promotion_eligible_traders"))]
    eligible = {item for item in raw_eligible if item}
    if not eligible or eligible.difference(allowed) or len(raw_eligible) != len(eligible) or (str(evidence.get("status") or "") == "passed" and eligible != allowed):
        return []
    gate = validate_prequential_oos_evidence(
        evidence,
        target_trader_types=set(eligible),
    )
    if not bool(gate.get("ready")):
        return []
    if enforce_price_transition:
        price_gate = validate_price_contract_transition(
            evidence,
            current_metadata=current_metadata,
            target_trader_types=set(eligible),
        )
        if not bool(price_gate.get("ready")):
            return []
    return sorted(eligible)


def _load_reusable_prequential_oos_evidence(
    *,
    runtime_dir: Path,
    raw_path: object,
    expected_request_id: object = "",
    expected_research_run_id: object = "",
) -> JsonDict:
    """Load one completed formal OOS receipt without opening a second training path."""

    value = str(raw_path or "").strip().replace("\\", "/")
    if not value:
        return {}
    if value.startswith("/app/runtime_data/"):
        path = runtime_dir / value.removeprefix("/app/runtime_data/")
    elif value.startswith("runtime_data/"):
        path = runtime_dir.parent / value
    else:
        path = runtime_dir / value
    try:
        path.resolve().relative_to(runtime_dir.resolve())
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return {}
    evidence = _as_dict(payload)
    binding = _as_dict(evidence.get("research_oos_binding"))
    expected_request = str(expected_request_id or "").strip()
    expected_run = str(expected_research_run_id or "").strip()
    evidence_id = str(evidence.get("evidence_id") or "").strip()
    if (
        str(binding.get("schema_version") or "") != "research_only_oos_binding_v1"
        or str(binding.get("status") or "") != "bound"
        or not str(binding.get("request_id") or "").strip()
        or not str(binding.get("research_run_id") or "").strip()
        or str(binding.get("evidence_id") or "").strip() != evidence_id
        or not expected_request
        or not expected_run
        or str(binding.get("request_id") or "").strip() != expected_request
        or str(binding.get("research_run_id") or "").strip() != expected_run
    ):
        return {}
    candidate = _as_dict(evidence.get("candidate_recipe"))
    if (
        str(evidence.get("schema_version") or "") != STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION
        or str(evidence.get("scope") or "") != "selector_raw_posterior_only"
        or str(evidence.get("comparison_mode") or "") not in {"weekly_refresh_vs_prior_week_hold_v1", "recipe_delta_paired_v1"}
        or str(evidence.get("sample_weight_anchor_policy") or "") != STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY
        or str(evidence.get("maturity_partitioning") or "") != "per_trader_v1"
        or not str(evidence.get("market_env_model_version_id") or "").strip()
        or str(evidence.get("status") or "") not in {"passed", "partial_passed"}
        or _int_metadata_or_default(evidence.get("fold_count"), 0) != 4
        or _int_metadata_or_default(evidence.get("promotion_topk"), 0) != int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK)
        or _int_metadata_or_default(candidate.get("train_window_months"), 0) != int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS)
        or _int_metadata_or_default(candidate.get("val_window_months"), 0) != int(STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS)
        or _int_metadata_or_default(candidate.get("test_window_months"), 0) != int(STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS)
        or _int_metadata_or_default(candidate.get("sample_time_decay_half_life_days"), 0) != int(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS)
    ):
        return {}
    eligible_traders = _validated_prequential_promotion_eligible_traders(
        evidence,
        allowed_trader_types=list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES),
        enforce_price_transition=False,
    )
    if not eligible_traders:
        return {}
    evidence["evidence_path"] = str(path.as_posix())
    evidence["research_oos_binding"] = binding
    evidence["reuse_mode"] = "completed_formal_prequential_oos"
    evidence["promotion_eligible_traders"] = eligible_traders
    return evidence


def _resolve_trader_label_lookahead_days(
    *,
    formal_context: Mapping[str, object],
    trader_types: list[str],
) -> JsonDict:
    """Return the real per-trader maturity cutoff used by both OOS and deployment refit."""
    horizons = _as_dict(formal_context.get("trader_label_maturity_horizon_days") or formal_context.get("trader_horizon_days"))
    entry_delay_days = _int_metadata_or_default(formal_context.get("entry_delay_days"), 1)
    return {trader: int(entry_delay_days + _int_metadata_or_default(horizons.get(trader), 1)) for trader in trader_types}


def _build_per_trader_prequential_oos_evidence(
    *,
    build_evidence: object,
    runtime_dir: Path,
    model_dir: Path,
    evidence_id: str,
    trading_days: list[str],
    lookahead_by_trader: Mapping[str, object],
    candidate_recipe: Mapping[str, object],
    incumbent_recipe: Mapping[str, object],
    trader_types: list[str],
    max_date_yyyymmdd: str,
    comparison_mode: str = "recipe_delta_paired_v1",
    market_env_model_version_id: str = "",
    market_env_source_scope: str = "formal_registry",
    market_env_shadow_binding: Mapping[str, object] | None = None,
    market_env_input_binding: object | None = None,
) -> JsonDict:
    """Partition OOS only by label maturity; registry and promotion remain single-path."""
    if not callable(build_evidence):
        raise TypeError("prequential_oos_builder_not_callable")
    grouped: dict[int, list[str]] = {}
    for trader in trader_types:
        lookahead = _int_metadata_or_default(lookahead_by_trader.get(trader), 0)
        if lookahead <= 0:
            return {"status": "blocked", "reason": f"trader_label_lookahead_missing:{trader}"}
        grouped.setdefault(int(lookahead), []).append(trader)

    evidence_by_lookahead: JsonDict = {}
    promotion_eligible: set[str] = set()
    blocked_reasons: JsonDict = {}
    from zservices.training.lgbm_training_runtime import (
        prepare_prequential_oos_market_env_input_binding,
    )

    if market_env_input_binding is None:
        market_env_binding, market_env_preflight = prepare_prequential_oos_market_env_input_binding(
            trading_days=trading_days,
            label_lookahead_trading_days=sorted(grouped),
            candidate_recipe=candidate_recipe,
            incumbent_recipe=incumbent_recipe,
            comparison_mode=comparison_mode,
            market_env_source_scope=market_env_source_scope,
            market_env_shadow_binding=market_env_shadow_binding,
            evidence_id=evidence_id,
        )
    else:
        from zservices.training.lgbm_training_runtime import PrequentialMarketEnvInputBinding

        if not isinstance(market_env_input_binding, PrequentialMarketEnvInputBinding):
            return {
                "schema_version": STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
                "scope": "selector_raw_posterior_only",
                "comparison_mode": comparison_mode,
                "status": "blocked",
                "reason": "prequential_oos_market_env_binding_type_invalid",
                "evidence_id": evidence_id,
                "fold_count": 4,
                "maturity_partitioning": "per_trader_v1",
                "market_env_model_version_id": "",
                "promotion_eligible_traders": [],
                "evidence_by_lookahead": {},
            }
        market_env_binding = market_env_input_binding
        market_env_preflight = {"status": "ready", **market_env_binding.identity}
    if market_env_binding is None:
        return {
            "schema_version": STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
            "scope": "selector_raw_posterior_only",
            "comparison_mode": comparison_mode,
            "status": "blocked",
            "reason": str(market_env_preflight.get("reason") or "prequential_oos_market_env_input_unavailable"),
            "evidence_id": evidence_id,
            "fold_count": 4,
            "maturity_partitioning": "per_trader_v1",
            "market_env_model_version_id": "",
            "market_env_input_preflight": dict(market_env_preflight),
            "promotion_eligible_traders": [],
            "evidence_by_lookahead": {},
        }
    bound_market_env_model_version_id = str(
        market_env_binding.identity.get("market_env_model_version_id") or ""
    ).strip()
    for lookahead, scope in sorted(grouped.items()):
        scoped_evidence = build_evidence(
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            evidence_id=f"{evidence_id}__lookahead_{lookahead}d",
            trading_days=trading_days,
            label_lookahead_trading_days=int(lookahead),
            candidate_recipe=candidate_recipe,
            incumbent_recipe=incumbent_recipe,
            trader_types=list(scope),
            max_date_yyyymmdd=max_date_yyyymmdd,
            comparison_mode=comparison_mode,
            market_env_model_version_id=bound_market_env_model_version_id,
            market_env_input_binding=market_env_binding,
        )
        evidence = _as_dict(scoped_evidence)
        status = str(evidence.get("status") or "blocked")
        metric_contract_invalid = (
            str(evidence.get("schema_version") or "") != STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION
            or str(evidence.get("sample_weight_anchor_policy") or "") != STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY
            or _int_metadata_or_default(evidence.get("promotion_topk"), 0) != int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK)
        )
        if metric_contract_invalid and status in {"passed", "partial_passed"}:
            status = "blocked"
            evidence = {
                **evidence,
                "status": "blocked",
                "reason": "prequential_oos_promotion_metric_contract_invalid",
            }
        elif status not in {"blocked", "error"} and (
            str(evidence.get("market_env_model_version_id") or "").strip()
            != bound_market_env_model_version_id
            or _as_dict(evidence.get("market_env_input_identity")) != market_env_binding.identity
        ):
            status = "blocked"
            evidence = {
                **evidence,
                "status": "blocked",
                "reason": "market_env_model_version_invalid",
            }
        eligible = {str(item).strip().lower() for item in _as_list(evidence.get("promotion_eligible_traders")) if str(item).strip().lower() in scope}
        if status not in {"passed", "partial_passed"}:
            eligible = set()
        promotion_eligible.update(eligible)
        if status not in {"passed", "partial_passed"} or not eligible:
            blocked_reasons[str(lookahead)] = str(evidence.get("reason") or status)
        evidence_by_lookahead[str(lookahead)] = {
            "trader_types": list(scope),
            "label_lookahead_trading_days": int(lookahead),
            "evidence": evidence,
        }

    status = "passed" if promotion_eligible == set(trader_types) else ("partial_passed" if promotion_eligible else "blocked")
    return {
        "schema_version": STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
        "scope": "selector_raw_posterior_only",
        "comparison_mode": comparison_mode,
        "sample_weight_anchor_policy": STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
        "status": status,
        "reason": "" if promotion_eligible else next(iter(blocked_reasons.values()), "per_trader_prequential_oos_not_passed"),
        "evidence_id": evidence_id,
        "fold_count": 4,
        "maturity_partitioning": "per_trader_v1",
        "promotion_metric_policy": "all_tradable_raw_lgbm_trader_horizon_topk20_v2",
        "promotion_topk": int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK),
        "promotion_horizon_days_by_trader": {trader: int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_HORIZON_DAYS_BY_TRADER[trader]) for trader in trader_types},
        "label_lookahead_trading_days_by_trader": dict(lookahead_by_trader),
        "market_env_model_version_id": str(
            bound_market_env_model_version_id
        ).strip(),
        "market_env_source_scope": str(
            market_env_binding.identity.get("model_source_scope") or ""
        ),
        "market_env_input_identity": dict(market_env_binding.identity),
        "promotion_eligible_traders": sorted(promotion_eligible),
        "blocked_reasons_by_lookahead": blocked_reasons,
        "evidence_by_lookahead": evidence_by_lookahead,
        "candidate_recipe": dict(candidate_recipe),
        "incumbent_recipe": dict(incumbent_recipe),
    }


def _execute_research_only_lgbm_oos(
    *,
    task: DataUpdateTask,
    runtime_dir: Path,
    model_dir: Path,
    trace_id: str,
    build_evidence: object,
    registry: _StockSelectorRegistryReader,
    required_traders: list[str],
) -> bool:
    """Run one research OOS request against one immutable snapshot generation."""
    from zservices.data.trad_data_snapshot_runtime import hold_unified_snapshot_read_lease

    if str(task.metadata.get("execution_lane") or "").strip() != "research_iofast":
        return _execute_research_only_lgbm_oos_locked(
            task=task,
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            trace_id=trace_id,
            build_evidence=build_evidence,
            registry=registry,
            required_traders=required_traders,
        )
    with ExitStack() as stack:
        try:
            stack.enter_context(
                hold_unified_snapshot_read_lease(purpose=f"prequential_oos__{trace_id}")
            )
        except (RuntimeError, OSError, TypeError, ValueError) as exc:
            task.error_message = f"research_only_oos_snapshot_read_lease_unavailable:{exc}"
            task.max_retries = 0
            return False
        return _execute_research_only_lgbm_oos_locked(
            task=task,
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            trace_id=trace_id,
            build_evidence=build_evidence,
            registry=registry,
            required_traders=required_traders,
        )


def _execute_research_only_lgbm_oos_locked(
    *,
    task: DataUpdateTask,
    runtime_dir: Path,
    model_dir: Path,
    trace_id: str,
    build_evidence: object,
    registry: _StockSelectorRegistryReader,
    required_traders: list[str],
) -> bool:
    """Run selector OOS in an isolated lane before any formal-training code."""
    if not bool(task.metadata.get("research_only_oos")):
        return False
    if str(task.metadata.get("training_release_lane") or "").strip() != "research_only":
        task.error_message = "research_only_oos_release_lane_missing"
        return False
    if task.metadata.get("registry_write_enabled") is not False or task.metadata.get("no_promotion") is not True:
        task.error_message = "research_only_oos_formal_side_effect_guard_missing"
        return False
    as_of_date = str(task.metadata.get("frozen_as_of_date") or task.metadata.get("as_of_date") or "").strip()
    try:
        cutoff = datetime.strptime(as_of_date, "%Y-%m-%d").date()
    except ValueError:
        task.error_message = "research_only_oos_invalid_frozen_as_of_date"
        return False
    raw_trader_types = task.metadata.get("trader_types")
    trader_types = (
        [str(item).strip().lower() for item in raw_trader_types if str(item).strip()]
        if isinstance(raw_trader_types, list)
        else []
    )
    if sorted(set(trader_types)) != sorted(required_traders):
        task.error_message = "research_only_oos_trader_scope_invalid"
        return False
    candidate_recipe = _as_dict(task.metadata.get("candidate_recipe"))
    incumbent_recipe = _as_dict(task.metadata.get("incumbent_recipe"))
    lookahead = _as_dict(task.metadata.get("label_lookahead_by_trader"))
    if not candidate_recipe or not incumbent_recipe or any(_int_metadata_or_default(lookahead.get(trader), 0) <= 0 for trader in trader_types):
        task.error_message = "research_only_oos_frozen_inputs_missing"
        return False
    for recipe_role, recipe in (("candidate", candidate_recipe), ("incumbent", incumbent_recipe)):
        if bool(recipe.get("market_state_weight_enabled")):
            profile = str(recipe.get("market_state_weight_profile") or "").strip()
            if profile != STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE:
                task.error_message = (
                    f"research_only_oos_unsupported_market_state_weight_profile:{recipe_role}:{profile or 'missing'}"
                )
                return False
    daily_dir = get_path_manager().get_trad_data_root() / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    trading_days = [day for day in _list_stock_daily_snapshot_days(daily_dir=daily_dir) if day <= cutoff.strftime("%Y%m%d")]
    if not trading_days or trading_days[-1] != cutoff.strftime("%Y%m%d"):
        task.error_message = "research_only_oos_cutoff_snapshot_missing"
        return False
    evidence_id = f"{str(task.metadata.get('research_run_id') or task.task_id).strip()}__prequential_oos"
    current_registry = _as_dict(registry.get_current("global") or {})

    market_env_source_scope = str(task.metadata.get("market_env_source_scope") or "formal_registry").strip()
    market_env_shadow_binding = _as_dict(task.metadata.get("market_env_shadow_binding"))
    request_id = str(task.metadata.get("request_id") or "").strip()
    if not request_id:
        task.error_message = "research_only_oos_request_id_missing"
        task.max_retries = 0
        return False
    market_env_input_identity: JsonDict = {}
    if market_env_source_scope == "formal_registry":
        existing_binding = _as_dict(task.metadata.get("research_oos_binding"))
        existing_status = str(existing_binding.get("status") or "").strip()
        pinned_model_version_id = str(existing_binding.get("market_env_model_version_id") or "").strip()
        if existing_status == "bound" and not _as_dict(existing_binding.get("market_env_input_identity")):
            task.error_message = "research_only_oos_frozen_market_env_identity_missing"
            task.max_retries = 0
            return False
        # Resolve the same PIT facts binding used by the evidence builder before
        # persisting task identity.  The active MarketEnv pointer may be newer
        # than the frozen OOS cutoff and is not a valid evidence source.
        from zservices.training.lgbm_training_runtime import (
            prepare_prequential_oos_market_env_input_binding,
        )

        market_env_binding, market_env_preflight = prepare_prequential_oos_market_env_input_binding(
            trading_days=trading_days,
            label_lookahead_trading_days=sorted(
                {
                    _int_metadata_or_default(lookahead.get(trader), 0)
                    for trader in trader_types
                }
            ),
            candidate_recipe=candidate_recipe,
            incumbent_recipe=incumbent_recipe,
            comparison_mode=str(task.metadata.get("comparison_mode") or "recipe_delta_paired_v1"),
            market_env_source_scope=market_env_source_scope,
            market_env_shadow_binding=None,
            evidence_id=evidence_id,
            pinned_market_env_model_version_id=pinned_model_version_id,
        )
        if market_env_binding is None:
            task.error_message = (
                "research_only_oos_pit_market_env_preflight_failed:"
                f"{str(market_env_preflight.get('reason') or 'unknown')}"
            )
            task.max_retries = 0
            return False
        market_env_model_version_id = str(
            market_env_binding.identity.get("market_env_model_version_id") or ""
        ).strip()
        if not market_env_model_version_id:
            task.error_message = "research_only_oos_market_env_identity_missing"
            task.max_retries = 0
            return False
        if market_env_binding is None:
            task.error_message = "research_only_oos_market_env_binding_missing"
            task.max_retries = 0
            return False
        market_env_input_identity = dict(market_env_binding.identity)
        if existing_status == "bound":
            previous_identity = _as_dict(existing_binding.get("market_env_input_identity"))
            if previous_identity and previous_identity != market_env_binding.identity:
                task.error_message = "research_only_oos_frozen_market_env_identity_changed"
                task.max_retries = 0
                return False
        if market_env_shadow_binding:
            task.error_message = "formal_oos_shadow_binding_forbidden"
            task.max_retries = 0
            return False
    elif market_env_source_scope == "research_only_shadow":
        market_env_model_version_id = ""
        if not market_env_shadow_binding:
            task.error_message = "research_only_oos_shadow_binding_missing"
            return False
    else:
        task.error_message = "research_only_oos_market_env_source_scope_invalid"
        return False
    evidence_path = (
        Path("runtime_data")
        / "stock_selector_prequential_oos"
        / evidence_id
        / "prequential_oos_evidence.json"
    )
    binding_metadata: JsonDict = {
        "schema_version": "research_only_oos_binding_v1",
        "status": "bound",
        "request_id": request_id,
        "research_run_id": str(task.metadata.get("research_run_id") or task.task_id),
        "evidence_id": evidence_id,
        "evidence_path": evidence_path.as_posix(),
        "as_of_date": as_of_date,
        "trader_types": list(trader_types),
        "label_lookahead_by_trader": dict(lookahead),
        "candidate_recipe": dict(candidate_recipe),
        "incumbent_recipe": dict(incumbent_recipe),
        "comparison_mode": str(task.metadata.get("comparison_mode") or "recipe_delta_paired_v1"),
        "market_env_source_scope": market_env_source_scope,
        "market_env_model_version_id": market_env_model_version_id,
        "market_env_input_identity": market_env_input_identity,
        "market_env_shadow_binding": dict(market_env_shadow_binding),
        "cutoff_snapshot_last": trading_days[-1],
        "formal_registry_read_identity": str(
            current_registry.get("version_id") or current_registry.get("artifact_id") or ""
        ),
    }
    if not task.persist_metadata({"research_oos_binding": binding_metadata}):
        task.error_message = "research_only_oos_binding_persist_failed"
        task.max_retries = 0
        return False
    evidence = _build_per_trader_prequential_oos_evidence(
        build_evidence=build_evidence,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        evidence_id=evidence_id,
        trading_days=trading_days,
        lookahead_by_trader=lookahead,
        candidate_recipe=candidate_recipe,
        incumbent_recipe=incumbent_recipe,
        trader_types=trader_types,
        max_date_yyyymmdd=cutoff.strftime("%Y%m%d"),
        comparison_mode=str(task.metadata.get("comparison_mode") or "recipe_delta_paired_v1"),
        market_env_model_version_id=market_env_model_version_id,
        market_env_source_scope=market_env_source_scope,
        market_env_shadow_binding=market_env_shadow_binding or None,
        market_env_input_binding=market_env_binding if market_env_source_scope == "formal_registry" else None,
    )
    evidence["research_oos_binding"] = binding_metadata
    evidence_status = str(evidence.get("status") or "blocked").strip().lower()
    resolved_evidence_id = str(evidence.get("evidence_id") or "").strip()
    expected_evidence_id = f"{str(task.metadata.get('research_run_id') or task.task_id).strip()}__prequential_oos"
    if not resolved_evidence_id:
        task.error_message = "research_only_oos_evidence_id_missing"
        task.max_retries = 0
        return False
    if resolved_evidence_id != expected_evidence_id or any(
        part in resolved_evidence_id for part in ("/", "\\", "..")
    ):
        task.error_message = "research_only_oos_evidence_id_mismatch"
        task.max_retries = 0
        return False
    evidence_root = runtime_dir / "stock_selector_prequential_oos" / resolved_evidence_id
    evidence_path = evidence_root / "prequential_oos_evidence.json"
    evidence["evidence_path"] = evidence_path.as_posix()
    AtomicFileWriter(evidence_path).write_json_atomic(
        evidence_path.as_posix(),
        evidence,
        backup=False,
    )
    completed_negative_evidence = _is_completed_negative_prequential_oos_evidence(
        evidence,
        trader_types=trader_types,
        lookahead_by_trader=lookahead,
        expected_evidence_id=expected_evidence_id,
        expected_market_env_model_version_id=market_env_model_version_id,
    )
    task.metadata["prequential_oos_evidence_path"] = (
        evidence_path.relative_to(runtime_dir).as_posix()
    )
    research_success = evidence_status in {"passed", "partial_passed"} or completed_negative_evidence
    task.metadata["lgbm_weekly_training"] = {
        "success": research_success,
        "status": (
            "research_only_completed_no_promotion"
            if completed_negative_evidence
            else "research_only_completed"
            if research_success
            else "research_only_failed"
        ),
        "research_only": True,
        "registry_write_enabled": False,
        "no_promotion": True,
        "research_run_id": str(task.metadata.get("research_run_id") or ""),
        "as_of_date": as_of_date,
        "trader_types": trader_types,
        "market_env_source_scope": market_env_source_scope,
        "evidence": evidence,
        "trace_id": trace_id,
        "formal_registry_read_identity": str(current_registry.get("version_id") or current_registry.get("artifact_id") or ""),
    }
    task.error_message = "" if research_success else str(evidence.get("reason") or "research_only_oos_failed")
    task.max_retries = 0
    return not task.error_message


def _int_metadata_or_default(value: object, default: int) -> int:
    """保留 scheduler metadata 的既有数值转换和失败语义。"""
    candidate = value or default
    if isinstance(candidate, (int, float, str, bytes, bytearray)):
        return int(candidate)
    raise TypeError(f"metadata value cannot be converted to int: {type(candidate).__name__}")


def _is_completed_negative_prequential_oos_evidence(
    evidence: Mapping[str, object],
    *,
    trader_types: list[str],
    lookahead_by_trader: Mapping[str, object],
    expected_evidence_id: str,
    expected_market_env_model_version_id: str,
) -> bool:
    """Accept a negative result only when every canonical lookahead comparison is complete."""
    if (
        str(evidence.get("status") or "").strip().lower() != "blocked"
        or str(evidence.get("schema_version") or "") != STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION
        or str(evidence.get("scope") or "") != "selector_raw_posterior_only"
        or str(evidence.get("evidence_id") or "").strip() != expected_evidence_id
        or str(evidence.get("market_env_model_version_id") or "").strip()
        != expected_market_env_model_version_id
        or _as_list(evidence.get("promotion_eligible_traders"))
        or _int_metadata_or_default(evidence.get("fold_count"), 0) != 4
    ):
        return False

    expected_by_lookahead: dict[str, set[str]] = {}
    for trader in trader_types:
        lookahead = _int_metadata_or_default(lookahead_by_trader.get(trader), 0)
        if lookahead <= 0:
            return False
        expected_by_lookahead.setdefault(str(lookahead), set()).add(trader)
    evidence_by_lookahead = _as_dict(evidence.get("evidence_by_lookahead"))
    if set(evidence_by_lookahead) != set(expected_by_lookahead):
        return False

    root_identity = _as_dict(evidence.get("market_env_input_identity"))
    if (
        str(root_identity.get("market_env_model_version_id") or "").strip()
        != expected_market_env_model_version_id
        or not str(root_identity.get("content_sha256") or "").strip()
    ):
        return False

    for lookahead_key, expected_traders in expected_by_lookahead.items():
        node = _as_dict(evidence_by_lookahead.get(lookahead_key))
        if (
            set(str(item) for item in _as_list(node.get("trader_types"))) != expected_traders
            or _int_metadata_or_default(node.get("label_lookahead_trading_days"), 0)
            != int(lookahead_key)
        ):
            return False
        scoped = _as_dict(node.get("evidence"))
        folds = _as_list(scoped.get("folds"))
        if (
            str(scoped.get("status") or "").strip().lower() != "failed"
            or str(scoped.get("schema_version") or "") != STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION
            or _int_metadata_or_default(scoped.get("fold_count"), 0) != 4
            or len(folds) != 4
            or _as_list(scoped.get("promotion_eligible_traders"))
            or _as_dict(scoped.get("market_env_input_identity")) != root_identity
        ):
            return False
        fold_numbers: list[int] = []
        fold_metrics_by_trader: dict[str, dict[int, tuple[float, float, float, float]]] = {
            trader: {} for trader in expected_traders
        }
        for raw_fold in folds:
            fold = _as_dict(raw_fold)
            fold_number = _int_metadata_or_default(fold.get("fold_number"), 0)
            fold_numbers.append(fold_number)
            if fold.get("comparable") is not True:
                return False
            if fold.get("candidate_success") is not True or fold.get("incumbent_success") is not True:
                return False
            candidate_by_trader = _as_dict(fold.get("candidate_by_trader"))
            incumbent_by_trader = _as_dict(fold.get("incumbent_by_trader"))
            for trader in expected_traders:
                candidate_metric = _as_dict(candidate_by_trader.get(trader))
                incumbent_metric = _as_dict(incumbent_by_trader.get(trader))
                expected_horizon = int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_HORIZON_DAYS_BY_TRADER[trader])
                for metric in (candidate_metric, incumbent_metric):
                    if metric.get("horizon_days") != expected_horizon:
                        return False
                    for count_key in ("future_return_count", "valid_group_count"):
                        count = metric.get(count_key)
                        if not isinstance(count, int) or isinstance(count, bool) or count <= 0:
                            return False
                candidate_return = candidate_metric.get("future_return_mean")
                incumbent_return = incumbent_metric.get("future_return_mean")
                candidate_excess = candidate_metric.get("future_excess_return_vs_equal_weight_mean")
                incumbent_excess = incumbent_metric.get("future_excess_return_vs_equal_weight_mean")
                values = (candidate_return, incumbent_return, candidate_excess, incumbent_excess)
                if any(
                    not isinstance(value, (int, float))
                    or isinstance(value, bool)
                    or not isfinite(float(value))
                    for value in values
                ):
                    return False
                fold_metrics_by_trader[trader][fold_number] = (
                    float(cast(float, candidate_return)),
                    float(cast(float, incumbent_return)),
                    float(cast(float, candidate_excess)),
                    float(cast(float, incumbent_excess)),
                )
        if sorted(fold_numbers) != [1, 2, 3, 4]:
            return False

        summary_by_trader = _as_dict(scoped.get("summary_by_trader"))
        if set(summary_by_trader) != expected_traders:
            return False
        for trader in expected_traders:
            summary = _as_dict(summary_by_trader.get(trader))
            fold_deltas = _as_list(summary.get("fold_deltas"))
            raw_deltas = fold_metrics_by_trader[trader]
            raw_return_mean = sum(raw_deltas[index][0] for index in (1, 2, 3, 4)) / 4
            raw_incumbent_return_mean = sum(raw_deltas[index][1] for index in (1, 2, 3, 4)) / 4
            raw_excess_mean = sum(raw_deltas[index][2] for index in (1, 2, 3, 4)) / 4
            raw_incumbent_excess_mean = sum(raw_deltas[index][3] for index in (1, 2, 3, 4)) / 4
            summary_values = tuple(
                summary.get(key)
                for key in (
                    "candidate_future_return_mean",
                    "incumbent_future_return_mean",
                    "future_return_delta",
                    "candidate_future_excess_return_mean",
                    "incumbent_future_excess_return_mean",
                    "future_excess_delta",
                )
            )
            if (
                str(summary.get("status") or "").strip().lower() != "ready"
                or _int_metadata_or_default(summary.get("fold_count"), 0) != 4
                or _int_metadata_or_default(_as_dict(summary.get("latest_fold")).get("fold_number"), 0) != 4
                or len(fold_deltas) != 4
                or sorted(
                    _int_metadata_or_default(_as_dict(item).get("fold_number"), 0)
                    for item in fold_deltas
                )
                != [1, 2, 3, 4]
                or any(
                    not isinstance(value, (int, float))
                    or isinstance(value, bool)
                    or not isfinite(float(value))
                    for value in summary_values
                )
            ):
                return False
            (
                candidate_return_mean,
                incumbent_return_mean,
                return_delta,
                candidate_excess_mean,
                incumbent_excess_mean,
                excess_delta,
            ) = cast(tuple[float, float, float, float, float, float], summary_values)
            if not (
                isclose(candidate_return_mean, raw_return_mean, rel_tol=1e-9, abs_tol=1e-12)
                and isclose(incumbent_return_mean, raw_incumbent_return_mean, rel_tol=1e-9, abs_tol=1e-12)
                and isclose(return_delta, raw_return_mean - raw_incumbent_return_mean, rel_tol=1e-9, abs_tol=1e-12)
                and isclose(candidate_excess_mean, raw_excess_mean, rel_tol=1e-9, abs_tol=1e-12)
                and isclose(incumbent_excess_mean, raw_incumbent_excess_mean, rel_tol=1e-9, abs_tol=1e-12)
                and isclose(excess_delta, raw_excess_mean - raw_incumbent_excess_mean, rel_tol=1e-9, abs_tol=1e-12)
            ):
                return False
            for raw_delta in fold_deltas:
                delta = _as_dict(raw_delta)
                fold_number = _int_metadata_or_default(delta.get("fold_number"), 0)
                fold_return_delta = delta.get("future_return_delta")
                fold_excess_delta = delta.get("future_excess_delta")
                candidate_return, incumbent_return, candidate_excess, incumbent_excess = raw_deltas[fold_number]
                expected_return_delta = candidate_return - incumbent_return
                expected_excess_delta = candidate_excess - incumbent_excess
                if (
                    not isinstance(fold_return_delta, (int, float))
                    or isinstance(fold_return_delta, bool)
                    or not isfinite(float(fold_return_delta))
                    or not isinstance(fold_excess_delta, (int, float))
                    or isinstance(fold_excess_delta, bool)
                    or not isfinite(float(fold_excess_delta))
                    or not isclose(float(fold_return_delta), expected_return_delta, rel_tol=1e-9, abs_tol=1e-12)
                    or not isclose(float(fold_excess_delta), expected_excess_delta, rel_tol=1e-9, abs_tol=1e-12)
                    or delta.get("both_not_below_incumbent")
                    is not (expected_return_delta >= 0.0 and expected_excess_delta >= 0.0)
                ):
                    return False
            latest_fold = _as_dict(summary.get("latest_fold"))
            latest_candidate_return, latest_incumbent_return, latest_candidate_excess, latest_incumbent_excess = raw_deltas[4]
            latest_return_delta = latest_candidate_return - latest_incumbent_return
            latest_excess_delta = latest_candidate_excess - latest_incumbent_excess
            if (
                latest_fold.get("both_not_below_incumbent")
                is not (latest_return_delta >= 0.0 and latest_excess_delta >= 0.0)
                or (
                    return_delta >= 0.0
                    and excess_delta >= 0.0
                    and latest_return_delta >= 0.0
                    and latest_excess_delta >= 0.0
                )
            ):
                return False
    return True


def _float_metadata_or_default(value: object, default: float) -> float:
    candidate = value if value is not None else default
    if isinstance(candidate, (int, float, str, bytes, bytearray)):
        return float(candidate)
    raise TypeError(f"metadata value cannot be converted to float: {type(candidate).__name__}")


def _resolve_latest_snapshot_window(*, lookback_trading_days: int) -> tuple[str, str, list[str]]:
    pm = get_path_manager()
    daily_dir = pm.get_trad_data_root() / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    snapshot_days = _list_stock_daily_snapshot_days(daily_dir=daily_dir)
    if not snapshot_days:
        raise RuntimeError("stock_daily_snapshot_missing")
    lookback = max(int(lookback_trading_days), 1)
    selected_days = snapshot_days[-lookback:]
    return selected_days[0], selected_days[-1], selected_days


def _to_iso_date(yyyymmdd: str) -> str:
    return datetime.strptime(str(yyyymmdd), "%Y%m%d").date().isoformat()


def _resolve_runtime_manifest_path(*, runtime_dir: Path, raw_path: object) -> Path | None:
    value = str(raw_path or "").strip().replace("\\", "/")
    if not value:
        return None
    if value.startswith("/app/runtime_data/"):
        return runtime_dir / value.removeprefix("/app/runtime_data/")
    if value.startswith("runtime_data/"):
        return runtime_dir.parent / value
    candidate = Path(value)
    return candidate if candidate.is_absolute() else runtime_dir / candidate


def _load_manifest_training_recipe(*, runtime_dir: Path, raw_path: object) -> JsonDict:
    manifest_path = _resolve_runtime_manifest_path(runtime_dir=runtime_dir, raw_path=raw_path)
    if manifest_path is None:
        return {}
    try:
        with manifest_path.open("r", encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return {}
    if not isinstance(manifest, dict):
        return {}
    snapshot = manifest.get("training_parameter_snapshot")
    if not isinstance(snapshot, dict):
        return {}
    recipe: JsonDict = dict(snapshot)
    recipe["risk_adjusted_label"] = bool(manifest.get("risk_adjusted_label", False))
    recipe["risk_adjusted_epsilon"] = manifest.get("risk_adjusted_epsilon", 0.005)
    recipe["industry_neutral_label"] = bool(manifest.get("industry_neutral_label", True))
    return recipe


def _load_incumbent_training_recipe(*, runtime_dir: Path, registry_current: JsonDict) -> JsonDict:
    metadata = _as_dict(registry_current.get("metadata"))
    manifest_paths_by_trader = _as_dict(metadata.get("manifest_path_by_trader"))
    use_per_trader_manifests = bool(manifest_paths_by_trader)
    recipes_by_trader: dict[str, JsonDict] = {}
    if use_per_trader_manifests:
        for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
            trader_key = str(trader_type)
            raw_path = manifest_paths_by_trader.get(trader_key)
            if not str(raw_path or "").strip():
                return {}
            trader_recipe = _load_manifest_training_recipe(
                runtime_dir=runtime_dir,
                raw_path=raw_path,
            )
            if not trader_recipe:
                return {}
            recipes_by_trader[trader_key] = trader_recipe
    else:
        recipe = _load_manifest_training_recipe(
            runtime_dir=runtime_dir,
            raw_path=metadata.get("manifest_path"),
        )
        if not recipe:
            return {}
        recipes_by_trader = {
            str(trader_type): dict(recipe)
            for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
        }

    trader_scoped_fields = {
        "feature_scope_spec_by_trader",
        "label_spec_overrides_by_trader",
        "lgbm_ranker_overrides_by_trader",
    }
    global_recipe: JsonDict | None = None
    scoped_values: dict[str, JsonDict] = {
        field: {} for field in trader_scoped_fields
    }
    ranker_overrides_by_trader: JsonDict = {}
    for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        trader_key = str(trader_type)
        trader_recipe = recipes_by_trader[trader_key]
        identity_fields = _as_dict(
            build_lgbm_recipe_identity(trader_recipe).get("fields")
        )
        normalized_global = {
            key: value
            for key, value in identity_fields.items()
            if key not in trader_scoped_fields
        }
        if global_recipe is None:
            global_recipe = normalized_global
        elif normalized_global != global_recipe:
            return {}
        for field in (
            "feature_scope_spec_by_trader",
            "label_spec_overrides_by_trader",
        ):
            by_trader = _as_dict(identity_fields.get(field))
            if trader_key in by_trader:
                scoped_values[field][trader_key] = by_trader[trader_key]
        resolved_by_trader = _as_dict(trader_recipe.get("resolved_lgbm_ranker_params_by_trader"))
        resolved = _as_dict(resolved_by_trader.get(trader_key))
        if not resolved:
            resolved = _as_dict(trader_recipe.get("resolved_lgbm_ranker_params"))
            requested_by_trader = _as_dict(trader_recipe.get("lgbm_ranker_overrides_by_trader"))
            requested = _as_dict(requested_by_trader.get(trader_key))
            if not requested:
                requested = _as_dict(trader_recipe.get("lgbm_ranker_overrides"))
            resolved.update(requested)
        ranker_overrides_by_trader[trader_key] = resolved
    if global_recipe is None:
        return {}
    global_recipe["feature_scope_spec_by_trader"] = scoped_values[
        "feature_scope_spec_by_trader"
    ]
    global_recipe["label_spec_overrides_by_trader"] = scoped_values[
        "label_spec_overrides_by_trader"
    ]
    global_recipe["lgbm_ranker_overrides_by_trader"] = ranker_overrides_by_trader
    return global_recipe


def _load_completed_training_manifest(*, runtime_dir: Path, raw_path: str) -> JsonDict:
    """只复用同一 scheduler task 已完成训练的 manifest，避免 retry 重跑确定性工作。"""
    manifest_path = str(raw_path or "").strip()
    if manifest_path.startswith("/app/runtime_data/"):
        path = runtime_dir / manifest_path.removeprefix("/app/runtime_data/")
    else:
        candidate = Path(manifest_path)
        path = candidate if candidate.is_absolute() else runtime_dir.parent / candidate
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return {}
    return _as_dict(payload)


def _complete_style_fit_shadow_metadata(metadata: Mapping[str, object]) -> JsonDict:
    resolved: JsonDict = {key: str(metadata.get(key) or "").strip() for key in _STYLE_FIT_SHADOW_METADATA_KEYS}
    if not all(resolved.values()):
        return {}
    for key in _STYLE_FIT_SHADOW_OPTIONAL_METADATA_KEYS:
        value = str(metadata.get(key) or "").strip()
        if value:
            resolved[key] = value
    return resolved


def _replace_manifest_style_fit_shadow_metadata(
    *,
    runtime_dir: Path,
    manifest_path: str,
    shadow_metadata: Mapping[str, object],
) -> None:
    path = _resolve_runtime_manifest_path(runtime_dir=runtime_dir, raw_path=manifest_path)
    if path is None:
        raise FileNotFoundError("selector_manifest_path_missing")
    payload = _load_completed_training_manifest(
        runtime_dir=runtime_dir,
        raw_path=path.as_posix(),
    )
    if not payload:
        raise FileNotFoundError(f"selector_manifest_missing:{path.as_posix()}")
    complete_metadata = _complete_style_fit_shadow_metadata(shadow_metadata)
    if not complete_metadata:
        raise ValueError("current_style_fit_shadow_metadata_incomplete")
    payload.update(complete_metadata)
    AtomicFileWriter(path).write_json_atomic(
        path.as_posix(),
        payload,
        backup=False,
    )


def _manifest_has_required_feature_warmup(manifest: Mapping[str, object]) -> bool:
    snapshot = _as_dict(manifest.get("training_parameter_snapshot"))
    return _int_metadata_or_default(snapshot.get("feature_warmup_trading_days"), 0) >= 80


def _manifest_has_required_market_env_bindings(
    manifest: Mapping[str, object],
    *,
    expected_model_version_id: str = "",
    target_trader_types: list[str] | None = None,
) -> bool:
    expected_id = str(expected_model_version_id or "").strip()
    targets = {
        str(value).strip().lower()
        for value in list(target_trader_types or [])
        if str(value).strip()
    }
    model_rows = [model for model in _as_list(manifest.get("models")) if isinstance(model, dict)]
    if targets:
        if not expected_id:
            return False
        for trader_type in targets:
            matching_rows = [
                model
                for model in model_rows
                if str(model.get("trader_type") or "").strip().lower()
                == trader_type
            ]
            if len(matching_rows) != 1:
                return False
            model = matching_rows[0]
            if (
                not bool(model.get("success"))
                or str(model.get("market_env_model_version_id") or "").strip()
                != expected_id
            ):
                return False
        return True
    for model in model_rows:
        if not bool(model.get("success")):
            continue
        feature_cols = [str(value) for value in _as_list(model.get("effective_feature_cols"))]
        if any(value.startswith("market_env_") for value in feature_cols) and not str(model.get("market_env_model_version_id") or "").strip():
            return False
    return True


def _reconcile_trad_data_asset_index_best_effort() -> JsonDict:
    try:
        from zservices.data.trad_data_asset_index.index_service import (
            get_trad_data_asset_index_collection,
            reconcile_trad_data_asset_index,
        )

        pm = get_path_manager()
        client, collection = get_trad_data_asset_index_collection(server_selection_timeout_ms=1000)
        try:
            result = reconcile_trad_data_asset_index(
                collection=collection,
                unified_root=pm.get_trad_data_root() / "unified",
                include_raw=True,
                include_derived=True,
            )
        finally:
            if isinstance(client, _Closeable):
                client.close()
        return dict(result)
    except LGBM_WEEKLY_ASSET_INDEX_RECONCILE_EXCEPTIONS as exc:  # pragma: no cover - best-effort
        return {
            "status": "skipped",
            "error": f"{type(exc).__name__}:{exc}",
            "source_of_truth": "trad_data_unified_files",
            "formal_consumer_changed": False,
        }


def _execute_stock_behavior_weekly_prepare(self: object, task: DataUpdateTask, trace_id: str) -> bool:
    try:
        from zservices.data.stock_behavior_runtime import ensure_stock_behavior_range_ready

        lookback_trading_days = _int_metadata_or_default(task.metadata.get("lookback_trading_days"), 14)
        start_ymd, end_ymd, selected_days = _resolve_latest_snapshot_window(lookback_trading_days=lookback_trading_days)
        prep = ensure_stock_behavior_range_ready(
            start_date=str(start_ymd),
            end_date=str(end_ymd),
            allow_refresh=True,
            refresh_reason="weekly_lgbm_stock_behavior_prepare",
        )
        prep_meta: JsonDict = dict(prep)
        prep_meta.update(
            {
                "latest_trade_date": str(end_ymd),
                "latest_trade_date_iso": _to_iso_date(str(end_ymd)),
                "prepared_start_date": str(start_ymd),
                "prepared_end_date": str(end_ymd),
                "selected_trade_days": int(len(selected_days)),
                "lookback_trading_days": int(lookback_trading_days),
            }
        )
        task.metadata["stock_behavior_weekly_prepare"] = prep_meta
        if not bool(prep_meta.get("success")):
            task.error_message = f"stock_behavior_weekly_prepare_failed:status={prep_meta.get('status') or 'unknown'};missing_days={prep_meta.get('missing_days') or 0}"
            logger.error("[%s] %s", trace_id, task.error_message)
            return False
        # The refreshed stock-behavior writer already performs a targeted
        # asset-index upsert. A full unified-root reconcile is diagnostic-only
        # and can block the training DAG on slow mounted storage.
        task.metadata["trad_data_asset_index_reconcile"] = {
            "status": "skipped_not_required",
            "reason": "stock_behavior_ready_and_targeted_index_upsert_owned_by_writer",
            "source_of_truth": "stock_behavior_range_ready",
            "formal_consumer_changed": False,
        }
        logger.info(
            "[%s] stock_behavior_weekly_prepare 完成: %s~%s refreshed=%s missing=%s",
            trace_id,
            start_ymd,
            end_ymd,
            prep_meta.get("refreshed_days") or 0,
            prep_meta.get("missing_days") or 0,
        )
        return True
    except LGBM_WEEKLY_PREPARE_TASK_EXCEPTIONS as exc:  # pragma: no cover - defensive
        logger.error("[%s] stock_behavior_weekly_prepare 执行失败: %s", trace_id, exc, exc_info=True)
        task.error_message = str(exc)
        return False


def _execute_lgbm_weekly_training(self: object, task: DataUpdateTask, trace_id: str) -> bool:
    try:
        from zservices.market_env.daily_facts_runtime import (
            resolve_active_market_env_model_context,
        )
        from zservices.trading.stock_selector_auto_promotion_service import (
            REQUIRED_TRADERS,
            auto_promote_stock_selector_manifest,
            validate_price_contract_transition,
        )
        from zservices.trading.stock_selector_config_registry import get_stock_selector_config_registry
        from zservices.training.lgbm_training_runtime import (
            _build_lgbm_ranker_formal_context,
            _new_lgbm_job_id,
            _train_lgbm_ranker_models_from_ssot_daily_snapshots,
            build_post_oos_deployment_split_ranges,
            build_prequential_weekly_oos_evidence,
        )
        from zservices.training.style_fit_shadow_training_service import (
            train_style_fit_shadow_supervised,
        )

        pm = get_path_manager()
        runtime_dir = pm.get_runtime_dir()
        model_dir = pm.get_model_dir()
        if bool(task.metadata.get("research_only_oos")):
            research_registry = get_stock_selector_config_registry(bootstrap=False)
            return _execute_research_only_lgbm_oos(
                task=task,
                runtime_dir=runtime_dir,
                model_dir=model_dir,
                trace_id=trace_id,
                build_evidence=build_prequential_weekly_oos_evidence,
                registry=research_registry,
                required_traders=list(REQUIRED_TRADERS),
            )
        explicit_oos_evidence_path = str(task.metadata.get("prequential_oos_evidence_path") or "").strip()
        explicit_oos_evidence: JsonDict = {}
        if explicit_oos_evidence_path:
            explicit_oos_evidence = _load_reusable_prequential_oos_evidence(
                runtime_dir=runtime_dir,
                raw_path=explicit_oos_evidence_path,
                expected_request_id=task.metadata.get("prequential_oos_evidence_request_id"),
                expected_research_run_id=task.metadata.get("prequential_oos_evidence_research_run_id"),
            )
            if not explicit_oos_evidence:
                reason = "explicit_prequential_oos_evidence_invalid"
                task.error_message = reason
                task.metadata["lgbm_weekly_training"] = {
                    "success": False,
                    "status": "blocked_before_oos",
                    "reason": reason,
                    "prequential_oos_evidence_path": explicit_oos_evidence_path,
                }
                task.max_retries = 0
                return False
        _start_ymd, end_ymd, _selected_days = _resolve_latest_snapshot_window(lookback_trading_days=_int_metadata_or_default(task.metadata.get("lookback_trading_days"), 1))
        requested_as_of_date = str(task.metadata.get("as_of_date") or "").strip()
        as_of_date = _to_iso_date(str(end_ymd))
        previous_train_meta = _as_dict(task.metadata.get("lgbm_weekly_training"))
        previous_job_id = str(previous_train_meta.get("job_id") or "").strip()
        job_id = str(task.metadata.get("job_id") or "").strip() or previous_job_id or (f"weekly_lgbm__{task.task_id}__{_new_lgbm_job_id()}")
        research_run_id = (
            str(task.metadata.get("research_run_id") or "").strip()
            or job_id
        )
        trader_types = task.metadata.get("trader_types")
        trader_list = [str(x).strip().lower() for x in trader_types if str(x).strip()] if isinstance(trader_types, list) else None
        requested_trader_scope = sorted(trader_list) if trader_list else list(REQUIRED_TRADERS)
        is_full_formal_scope = sorted(requested_trader_scope) == sorted(REQUIRED_TRADERS)
        is_scheduled_weekly_workflow = (
            str(task.metadata.get("training_chain_source") or "").strip()
            == "stock_selection_lgbm_weekly_workflow"
        )
        oos_comparison_mode = "weekly_refresh_vs_prior_week_hold_v1"
        prequential_oos_evidence: JsonDict | None = None
        deployment_trader_scope = list(requested_trader_scope)
        daily_dir = pm.get_trad_data_root() / "unified" / "raw" / "stock" / "stock_daily" / "daily"
        available_trading_days = _list_stock_daily_snapshot_days(daily_dir=daily_dir)
        candidate_recipe: _LGBMTrainingRecipe = {
            "risk_adjusted_label": bool(task.metadata.get("risk_adjusted_label", True)),
            "industry_neutral_label": bool(task.metadata.get("industry_neutral_label", True)),
            "train_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS),
            "val_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS),
            "test_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS),
            "feature_warmup_trading_days": 80,
            "sample_time_decay_half_life_days": int(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS),
            "training_profile_id": STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
            "deployment_refit_all_mature_splits": True,
        }
        explicit_recipe = task.metadata.get("lgbm_recipe")
        has_explicit_recipe = isinstance(explicit_recipe, dict)
        if isinstance(explicit_recipe, dict):
            _apply_lgbm_recipe_overrides(candidate_recipe, explicit_recipe)
        elif is_full_formal_scope and is_scheduled_weekly_workflow and not explicit_oos_evidence:
            candidate_recipe["feature_set_version_override"] = (
                STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION
            )
        recipe_deviation = _formal_lgbm_recipe_deviation(candidate_recipe)
        if recipe_deviation:
            task.error_message = recipe_deviation
            task.metadata["lgbm_weekly_training"] = {
                "success": False,
                "status": "blocked_before_oos",
                "reason": recipe_deviation,
                "candidate_recipe": dict(candidate_recipe),
            }
            task.max_retries = 0
            return False
        registry = get_stock_selector_config_registry(bootstrap=True)
        current_registry = registry.get_current("global") or {}
        current_registry_metadata = _as_dict(_as_dict(current_registry).get("metadata"))
        if is_full_formal_scope and not explicit_oos_evidence:
            if has_explicit_recipe:
                transition_reason = "explicit_recipe_requires_completed_recipe_delta_oos_evidence"
                transition_preview: JsonDict = {
                    "ready": False,
                    "reason": transition_reason,
                }
            elif is_scheduled_weekly_workflow:
                weekly_preview = validate_price_contract_transition(
                    {
                        "comparison_mode": "weekly_refresh_vs_prior_week_hold_v1",
                        "candidate_recipe": dict(candidate_recipe),
                    },
                    current_metadata=current_registry_metadata,
                    target_trader_types=set(requested_trader_scope),
                )
                if bool(weekly_preview.get("ready")):
                    oos_comparison_mode = "weekly_refresh_vs_prior_week_hold_v1"
                    transition_preview = weekly_preview
                else:
                    oos_comparison_mode = "recipe_delta_paired_v1"
                    transition_preview = validate_price_contract_transition(
                        {
                            "comparison_mode": oos_comparison_mode,
                            "candidate_recipe": dict(candidate_recipe),
                        },
                        current_metadata=current_registry_metadata,
                        target_trader_types=set(requested_trader_scope),
                    )
            else:
                oos_comparison_mode = "weekly_refresh_vs_prior_week_hold_v1"
                transition_preview = validate_price_contract_transition(
                    {
                        "comparison_mode": oos_comparison_mode,
                        "candidate_recipe": dict(candidate_recipe),
                    },
                    current_metadata=current_registry_metadata,
                    target_trader_types=set(requested_trader_scope),
                )
            transition_reason = str(
                transition_preview.get("reason") or "price_contract_transition_not_ready"
            )
            if not bool(transition_preview.get("ready")):
                task.error_message = transition_reason
                task.metadata["lgbm_weekly_training"] = {
                    "success": False,
                    "status": "blocked_before_oos",
                    "reason": transition_reason,
                    "candidate_recipe": dict(candidate_recipe),
                    "price_contract_transition": transition_preview,
                }
                task.max_retries = 0
                if transition_reason == "adjusted_price_candidate_required":
                    # This is an intentional wait for the adjusted-price candidate
                    # OOS receipt, not an execution failure.  Keep the incumbent
                    # untouched, expose the reason in task history, and prevent
                    # any dependent deployment task from being triggered.
                    task.status = TaskStatus.SKIPPED
                    task.metadata["skip_downstream"] = True
                    task.metadata["scheduler_skip_reason"] = (
                        "awaiting_adjusted_price_candidate_oos"
                    )
                return False
        previous_manifest_path = str(
            previous_train_meta.get("manifest_path") or ""
        ).strip()
        previous_oos_evidence = _as_dict(
            previous_train_meta.get("prequential_oos_evidence")
        )
        if explicit_oos_evidence:
            market_env_model_version_id = str(
                explicit_oos_evidence.get("market_env_model_version_id") or ""
            ).strip()
        elif str(
            previous_oos_evidence.get("market_env_model_version_id") or ""
        ).strip():
            market_env_model_version_id = str(
                previous_oos_evidence.get("market_env_model_version_id") or ""
            ).strip()
        else:
            market_env_context = _as_dict(resolve_active_market_env_model_context())
            market_env_model_version_id = str(
                market_env_context.get("model_version_id") or ""
            ).strip()
            if (
                str(market_env_context.get("status") or "") != "ready"
                or not market_env_model_version_id
            ):
                reason = "active_market_env_model_not_ready"
                task.error_message = reason
                task.metadata["lgbm_weekly_training"] = {
                    "success": False,
                    "status": "blocked_before_oos",
                    "reason": reason,
                    "market_env_context": dict(market_env_context),
                }
                task.max_retries = 0
                return False
        previous_manifest = _load_completed_training_manifest(
            runtime_dir=runtime_dir,
            raw_path=previous_manifest_path,
        )
        reused_oos_evidence = bool(
            previous_manifest
            and previous_oos_evidence
            and str(previous_manifest.get("job_id") or "").strip() == str(job_id)
            and str(previous_manifest.get("as_of_date") or "").strip() == str(as_of_date)
            and str(previous_oos_evidence.get("evidence_id") or "").strip()
            == f"{research_run_id}__prequential_oos"
            and str(previous_oos_evidence.get("market_env_model_version_id") or "").strip()
            == market_env_model_version_id
            and bool(
                _validated_prequential_promotion_eligible_traders(
                    previous_oos_evidence,
                    allowed_trader_types=requested_trader_scope,
                    current_metadata=current_registry_metadata,
                )
            )
        )
        previous_successful_traders = sorted(
            {
                str(model.get("trader_type") or "").strip().lower()
                for model in _as_list(previous_manifest.get("models"))
                if (
                    isinstance(model, dict)
                    and bool(model.get("success"))
                    and str(model.get("trader_type") or "").strip().lower()
                    in requested_trader_scope
                )
            }
        )
        reused_completed_training = bool(
            reused_oos_evidence
            and previous_successful_traders
            and _manifest_has_required_feature_warmup(previous_manifest)
            and _manifest_has_required_market_env_bindings(
                previous_manifest,
                expected_model_version_id=market_env_model_version_id,
                target_trader_types=previous_successful_traders,
            )
        )
        if reused_completed_training:
            result: JsonDict = dict(previous_manifest)
            result["success"] = any(isinstance(model, dict) and bool(model.get("success")) for model in _as_list(result.get("models")))
            result["manifest_path"] = previous_manifest_path
            result["retry_reused_completed_training"] = True
            prequential_oos_evidence = dict(previous_oos_evidence)
        elif is_full_formal_scope:
            if reused_oos_evidence:
                prequential_oos_evidence = dict(previous_oos_evidence)
            else:
                incumbent_recipe = _load_incumbent_training_recipe(
                    runtime_dir=runtime_dir,
                    registry_current=_as_dict(current_registry),
                )
                prequential_oos_evidence = dict(explicit_oos_evidence)
                if prequential_oos_evidence and str(prequential_oos_evidence.get("maturity_partitioning") or "") != "per_trader_v1":
                    prequential_oos_evidence = {}
                if prequential_oos_evidence:
                    evidence_candidate_recipe = _as_dict(prequential_oos_evidence.get("candidate_recipe"))
                    _apply_lgbm_recipe_overrides(
                        candidate_recipe,
                        evidence_candidate_recipe,
                    )
                    evidence_recipe_deviation = _formal_lgbm_recipe_deviation(candidate_recipe)
                    if evidence_recipe_deviation:
                        task.error_message = evidence_recipe_deviation
                        task.max_retries = 0
                        return False
                elif not has_explicit_recipe:
                    candidate_recipe["lgbm_ranker_overrides_by_trader"] = _as_dict(incumbent_recipe.get("lgbm_ranker_overrides_by_trader"))
                incumbent_window = _int_metadata_or_default(
                    incumbent_recipe.get("train_window_months"),
                    int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS),
                )
                if not prequential_oos_evidence and incumbent_window != int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS):
                    prequential_oos_evidence = {
                        "status": "blocked",
                        "reason": "legacy_18m_incumbent_requires_completed_6m_oos_evidence",
                        "scope": "selector_raw_posterior_only",
                        "candidate_recipe": dict(candidate_recipe),
                        "incumbent_recipe": dict(incumbent_recipe),
                    }
                elif not prequential_oos_evidence:
                    formal_context = _build_lgbm_ranker_formal_context()
                    lookahead_by_trader = _resolve_trader_label_lookahead_days(
                        formal_context=formal_context,
                        trader_types=requested_trader_scope,
                    )
                    prequential_oos_evidence = _build_per_trader_prequential_oos_evidence(
                        build_evidence=build_prequential_weekly_oos_evidence,
                        runtime_dir=runtime_dir,
                        model_dir=model_dir,
                        evidence_id=f"{research_run_id}__prequential_oos",
                        trading_days=available_trading_days,
                        lookahead_by_trader=lookahead_by_trader,
                        candidate_recipe=candidate_recipe,
                        incumbent_recipe=incumbent_recipe,
                        trader_types=requested_trader_scope,
                        max_date_yyyymmdd=str(end_ymd),
                        comparison_mode=oos_comparison_mode,
                        market_env_model_version_id=market_env_model_version_id,
                    )
            eligible_traders = _validated_prequential_promotion_eligible_traders(
                prequential_oos_evidence,
                allowed_trader_types=requested_trader_scope,
                current_metadata=current_registry_metadata,
            )
            if str(prequential_oos_evidence.get("status") or "") not in {"passed", "partial_passed"} or not eligible_traders:
                task.metadata["lgbm_weekly_training"] = {
                    "success": True,
                    "job_id": str(job_id),
                    "as_of_date": str(as_of_date),
                    "prequential_oos_evidence": dict(prequential_oos_evidence),
                    "status": "completed_no_promotion",
                    "deployment_training_skipped": True,
                }
                task.error_message = ""
                task.max_retries = 0
                task.metadata["retry_policy"] = {
                    "status": "disabled",
                    "reason": "prequential_oos_evidence_not_passed",
                }
                logger.info(
                    "[%s] LGBM 周训完成但未晋级: %s",
                    trace_id,
                    str(prequential_oos_evidence.get("reason") or "prequential_oos_evidence_not_passed"),
                )
                return True
            deployment_trader_scope = sorted(set(eligible_traders))
            formal_context = _build_lgbm_ranker_formal_context()
            deployment_lookahead_by_trader = _resolve_trader_label_lookahead_days(
                formal_context=formal_context,
                trader_types=deployment_trader_scope,
            )
            candidate_recipe["exact_split_date_ranges_by_trader"] = {
                trader: build_post_oos_deployment_split_ranges(
                    trading_days=available_trading_days,
                    label_lookahead_trading_days=_int_metadata_or_default(deployment_lookahead_by_trader[trader], 0),
                    train_window_months=_int_metadata_or_default(candidate_recipe["train_window_months"], 0),
                )
                for trader in deployment_trader_scope
            }
        if not reused_completed_training:
            result = _train_lgbm_ranker_models_from_ssot_daily_snapshots(
                runtime_dir=runtime_dir,
                model_dir=model_dir,
                as_of_date=as_of_date,
                job_id=job_id,
                trader_types=deployment_trader_scope,
                market_env_model_version_id=str(
                    _as_dict(prequential_oos_evidence).get(
                        "market_env_model_version_id"
                    )
                    or market_env_model_version_id
                ).strip(),
                **candidate_recipe,
            )
        models = _as_list(result.get("models"))
        successful_deployment_traders = sorted(
            {
                str(model.get("trader_type") or "").strip().lower()
                for model in models
                if (isinstance(model, dict) and bool(model.get("success")) and str(model.get("trader_type") or "").strip().lower() in deployment_trader_scope)
            }
        )
        success_trader_count = int(len(successful_deployment_traders))
        failed_deployment_traders = sorted(set(deployment_trader_scope).difference(successful_deployment_traders))
        expected_market_env_model_version_id = str(
            _as_dict(prequential_oos_evidence).get("market_env_model_version_id")
            or market_env_model_version_id
        ).strip()
        if successful_deployment_traders and not _manifest_has_required_market_env_bindings(
            result,
            expected_model_version_id=expected_market_env_model_version_id,
            target_trader_types=successful_deployment_traders,
        ):
            reason = "deployment_market_env_model_version_mismatch"
            task.error_message = reason
            task.metadata["lgbm_weekly_training"] = {
                "success": False,
                "status": "failed_before_promotion",
                "reason": reason,
                "job_id": str(job_id),
                "as_of_date": str(as_of_date),
                "manifest_path": str(result.get("manifest_path") or ""),
                "market_env_model_version_id": expected_market_env_model_version_id,
                "deployment_trader_scope": list(deployment_trader_scope),
                "successful_deployment_traders": list(
                    successful_deployment_traders
                ),
                "prequential_oos_evidence": _as_dict(prequential_oos_evidence),
            }
            task.max_retries = 0
            return False
        train_meta: JsonDict = {
            "success": bool(result.get("success")),
            "error": str(result.get("error") or ""),
            "job_id": str(job_id),
            "market_env_model_version_id": str(
                _as_dict(prequential_oos_evidence).get(
                    "market_env_model_version_id"
                )
                or market_env_model_version_id
            ).strip(),
            "version_id": str(result.get("version_id") or ""),
            "as_of_date": str(as_of_date),
            "requested_as_of_date": str(requested_as_of_date),
            "latest_trade_date": str(end_ymd),
            "design_version": str(result.get("design_version") or ""),
            "feature_set_version": str(result.get("feature_set_version") or ""),
            "label_family_version": str(result.get("label_family_version") or ""),
            "manifest_path": str(result.get("manifest_path") or ""),
            "style_fit_source_mode": str(result.get("style_fit_source_mode") or ""),
            "style_fit_shadow_version_id": str(result.get("style_fit_shadow_version_id") or ""),
            "style_fit_shadow_label_version": str(result.get("style_fit_shadow_label_version") or ""),
            "style_fit_shadow_artifact_path": str(result.get("style_fit_shadow_artifact_path") or ""),
            "style_fit_shadow_trained_at": str(result.get("style_fit_shadow_trained_at") or ""),
            "style_fit_shadow_status": str(result.get("style_fit_shadow_status") or ""),
            "trader_count": int(len(models)),
            "success_trader_count": int(success_trader_count),
            "deployment_trader_scope": list(deployment_trader_scope),
            "successful_deployment_traders": list(successful_deployment_traders),
            "failed_deployment_traders": list(failed_deployment_traders),
            "retry_reused_completed_training": bool(reused_completed_training),
            "stock_behavior_preflight": _as_dict(result.get("stock_behavior_preflight")),
        }
        if prequential_oos_evidence is not None:
            train_meta["prequential_oos_evidence"] = prequential_oos_evidence
        # Persist the expensive deterministic stages before registry adoption.
        # A promotion-only failure can then retry without rebuilding valid OOS
        # and model artifacts; invalid lineage is rejected by the reuse guards.
        task.metadata["lgbm_weekly_training"] = train_meta
        auto_promotion_meta: JsonDict | None = None
        style_fit_shadow_maintenance: JsonDict | None = None
        style_fit_promotion_metadata_ready = True
        successful_deployment_scope_ready = int(success_trader_count) >= int(len(deployment_trader_scope))
        full_successful_traders_ready = set(deployment_trader_scope) == set(REQUIRED_TRADERS) and successful_deployment_scope_ready
        if is_full_formal_scope and full_successful_traders_ready and bool(result.get("success")) and str(train_meta.get("manifest_path") or "").strip():
            registry = get_stock_selector_config_registry(bootstrap=True)
            current_registry = registry.get_current("global") or {}
            current_meta = _as_dict(current_registry.get("metadata"))
            incumbent_shadow_metadata = _complete_style_fit_shadow_metadata(current_meta)
            style_fit_candidate_root = runtime_dir / "research" / "style_fit_weekly_candidates" / str(job_id)
            try:
                shadow_result = train_style_fit_shadow_supervised(
                    runtime_dir=runtime_dir,
                    model_dir=style_fit_candidate_root,
                    selector_manifest=dict(result),
                    selector_version_id=str(train_meta.get("version_id") or ""),
                    job_id=str(job_id),
                    # The training context must see the complete formal-current
                    # metadata so mixed-current four-seat labels, horizons and
                    # selector model identities are preserved.  The narrowed
                    # incumbent shadow metadata remains the fallback payload
                    # used below when the challenger cannot be adopted.
                    previous_registry_metadata=dict(current_meta),
                    artifact_dir=style_fit_candidate_root,
                    training_as_of_date=str(as_of_date),
                )
            except LGBM_WEEKLY_SHADOW_MANIFEST_UPDATE_EXCEPTIONS as exc:
                shadow_result = {
                    "success": False,
                    "status": "style_fit_research_training_exception",
                    "error": str(exc),
                    "resolved_shadow_metadata": {},
                    "maintenance": {
                        "status": "style_fit_research_training_exception",
                        "error": str(exc),
                        "formal_use_allowed": False,
                    },
                }
            style_fit_shadow_maintenance = _as_dict(shadow_result.get("maintenance"))
            resolved_shadow_metadata = _as_dict(shadow_result.get("resolved_shadow_metadata"))
            formal_use_allowed = bool(style_fit_shadow_maintenance.get("formal_use_allowed"))
            metadata_for_formal_manifest = resolved_shadow_metadata if formal_use_allowed else incumbent_shadow_metadata
            if metadata_for_formal_manifest:
                try:
                    _replace_manifest_style_fit_shadow_metadata(
                        runtime_dir=runtime_dir,
                        manifest_path=str(train_meta.get("manifest_path") or ""),
                        shadow_metadata=metadata_for_formal_manifest,
                    )
                    result.update(dict(metadata_for_formal_manifest))
                    train_meta.update(dict(metadata_for_formal_manifest))
                except LGBM_WEEKLY_SHADOW_MANIFEST_UPDATE_EXCEPTIONS as exc:  # pragma: no cover - defensive
                    style_fit_promotion_metadata_ready = False
                    style_fit_shadow_maintenance = {
                        **dict(style_fit_shadow_maintenance or {}),
                        "status": "supervised_shadow_manifest_update_failed",
                        "error": str(exc),
                        "formal_use_allowed": False,
                    }
            else:
                style_fit_promotion_metadata_ready = False
                style_fit_shadow_maintenance = {
                    **dict(style_fit_shadow_maintenance or {}),
                    "status": "current_style_fit_shadow_metadata_incomplete_keep_incumbent",
                    "formal_use_allowed": False,
                }
            if not formal_use_allowed:
                candidate_training_status = str(shadow_result.get("status") or style_fit_shadow_maintenance.get("status") or "")
                challenger_produced = bool(shadow_result.get("success"))
                style_fit_shadow_maintenance = {
                    **dict(style_fit_shadow_maintenance or {}),
                    "status": ("research_challenger_trained_incumbent_kept" if challenger_produced else "research_challenger_failed_incumbent_kept"),
                    "candidate_training_status": candidate_training_status,
                    "research_challenger_produced": challenger_produced,
                    "incumbent_kept": True,
                    "incumbent_metadata_ready": bool(style_fit_promotion_metadata_ready),
                    "candidate_root": style_fit_candidate_root.as_posix(),
                    "formal_use_allowed": False,
                }
        if bool(result.get("success")) and str(train_meta.get("manifest_path") or "").strip():
            if is_full_formal_scope and successful_deployment_traders and style_fit_promotion_metadata_ready:
                auto_promotion_meta = auto_promote_stock_selector_manifest(
                    manifest=dict(result),
                    manifest_path=str(train_meta.get("manifest_path") or ""),
                    runtime_dir=runtime_dir,
                    model_dir=model_dir,
                    env_tag="global",
                    recent_weeks=8,
                    prequential_oos_evidence=prequential_oos_evidence,
                    target_trader_types=successful_deployment_traders,
                )
            elif is_full_formal_scope and successful_deployment_traders:
                auto_promotion_meta = {
                    "status": "blocked",
                    "reason": "current_style_fit_shadow_metadata_not_ready_keep_incumbent",
                    "decision": {
                        "auto_adopted": False,
                        "reason": "current_style_fit_shadow_metadata_not_ready_keep_incumbent",
                    },
                }
            else:
                auto_promotion_meta = {
                    "status": "skipped",
                    "reason": "partial_trader_scope",
                    "requested_traders": requested_trader_scope,
                    "required_traders": list(REQUIRED_TRADERS),
                }
        if auto_promotion_meta is not None:
            train_meta["auto_promotion"] = auto_promotion_meta
        style_fit_source_mode = str(train_meta.get("style_fit_source_mode") or "").strip()
        if is_full_formal_scope and bool(result.get("success")) and str(train_meta.get("manifest_path") or "").strip():
            if isinstance(style_fit_shadow_maintenance, dict) and style_fit_shadow_maintenance:
                style_fit_shadow_maintenance = {
                    **style_fit_shadow_maintenance,
                    "style_fit_source_mode": style_fit_source_mode or str(style_fit_shadow_maintenance.get("style_fit_source_mode") or ""),
                    "selector_version_id": str(train_meta.get("version_id") or ""),
                    "producer_task_type": "lgbm_weekly_training",
                    "producer_trace_id": str(trace_id or ""),
                    "formal_use_allowed": False,
                }
                train_meta["style_fit_shadow_maintenance"] = style_fit_shadow_maintenance
            else:
                train_meta["style_fit_shadow_maintenance"] = {
                    "status": "supervised_shadow_pending_refresh_wait_daily_stock_selection",
                    "trigger_reason": "weekly_lgbm_training_completed",
                    "style_fit_source_mode": style_fit_source_mode or "supervised",
                    "selector_version_id": str(train_meta.get("version_id") or ""),
                    "producer_task_type": "lgbm_weekly_training",
                    "producer_trace_id": str(trace_id or ""),
                    "next_expected_trigger": "stock_selection",
                    "formal_use_allowed": False,
                }
        task.metadata["lgbm_weekly_training"] = train_meta
        if not bool(result.get("success")):
            task.error_message = str(result.get("error") or "lgbm_weekly_training_failed")
            logger.error("[%s] LGBM 周训失败: %s", trace_id, task.error_message)
            return False
        if is_full_formal_scope and isinstance(auto_promotion_meta, dict):
            decision = _as_dict(auto_promotion_meta.get("decision"))
            if not bool(decision.get("auto_adopted")):
                task.error_message = str(decision.get("reason") or auto_promotion_meta.get("reason") or "lgbm_auto_promotion_failed")
                logger.error("[%s] LGBM 周训自动晋级失败: %s", trace_id, task.error_message)
                return False
        logger.info(
            "[%s] LGBM 周训完成: as_of=%s traders=%s/%s manifest=%s",
            trace_id,
            as_of_date,
            success_trader_count,
            len(models),
            train_meta["manifest_path"],
        )
        return True
    except LGBM_WEEKLY_TRAINING_TASK_EXCEPTIONS as exc:  # pragma: no cover - defensive
        logger.error("[%s] LGBM 周训执行失败: %s", trace_id, exc, exc_info=True)
        task.error_message = str(exc)
        return False
