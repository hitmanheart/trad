"""
文件路径：zservices/training/rl_training_runtime_feature_runtime_helpers.py
文件名：rl_training_runtime_feature_runtime_helpers.py
文件职责：承接 rl_training_runtime 中与 feature runtime 初始化、post-eval 摘要拼装相关的低风险 helper。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import deepcopy
from typing import TypedDict

from share.contracts.model_version_contracts import RL_SECTOR_CALIBRATION_BINDING_VERSION
from share.utils.runtime_parse_utils import safe_int
from zservices.sector.sector_feature_provider import resolve_training_sector_calibration_snapshot
from zservices.training.rl_training_runtime_eval import _build_eval_summary_payload
from zservices.training.rl_training_runtime_eval_diagnostics import (
    _build_post_eval_gate_and_compare_payloads as _eval_diagnostics_build_post_eval_gate_and_compare_payloads,
)
from zservices.training.rl_training_runtime_promotion import _build_eval_compare_summary, _compute_compare_score

_RL_RUNTIME_FEATURE_DIAGNOSTIC_EXCEPTIONS = (
    AttributeError,
    ImportError,
    IndexError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)

JsonDict = dict[str, object]


class SectorFeatureRuntime(TypedDict):
    enable_sector_features: bool
    enable_sector_weak_moneyflow_features: bool
    enable_sector_raw_facts: bool
    sector_provider: object | None
    sector_disabled_reason: str | None
    sector_calibration_snapshot: JsonDict | None


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _initialize_sector_feature_runtime(
    *,
    meta: JsonDict,
    observation_profile_diag: Mapping[str, object],
    training_as_of_date: str = "",
) -> SectorFeatureRuntime:
    requested_switches = _dict_or_empty(observation_profile_diag.get("requested_switches"))
    enable_sector_features_requested = bool(
        requested_switches.get("enable_sector_features", True)
    )
    enable_sector_features = bool(enable_sector_features_requested)
    enable_sector_weak_moneyflow_features_requested = bool(
        requested_switches.get("enable_sector_weak_moneyflow_features", False)
    )
    enable_sector_raw_facts_requested = bool(
        requested_switches.get("enable_sector_raw_facts", False)
    )
    enable_sector_weak_moneyflow_features = bool(enable_sector_weak_moneyflow_features_requested)
    enable_sector_raw_facts = bool(enable_sector_raw_facts_requested and enable_sector_features)
    sector_provider = None
    sector_disabled_reason: str | None = None
    sector_calibration_snapshot: JsonDict | None = None
    sector_features = _dict_or_empty(meta.get("sector_features"))
    existing_calibration = _dict_or_empty(sector_features.get("calibration"))
    calibration_values: JsonDict | None = None
    if enable_sector_features:
        from zservices.sector.sector_feature_provider import (
            SectorFeatureProvider,
            load_sector_env_calibration_snapshot,
            resolve_rl_sector_calibration_binding,
            resolve_sector_heat_thresholds,
        )

        if not enable_sector_raw_facts and "binding_version" in existing_calibration:
            sector_calibration_snapshot = deepcopy(existing_calibration)
        else:
            sector_calibration_snapshot = _dict_or_empty(load_sector_env_calibration_snapshot())
        if not enable_sector_raw_facts and training_as_of_date:
            sector_calibration_snapshot = resolve_training_sector_calibration_snapshot(
                snapshot=sector_calibration_snapshot, training_as_of_date=training_as_of_date,
                frozen="binding_version" in existing_calibration,
            )
        if "binding_version" not in existing_calibration:
            if not enable_sector_raw_facts:
                high, low = resolve_sector_heat_thresholds(_dict_or_empty(sector_calibration_snapshot.get("calibration")))
                sector_calibration_snapshot["binding_version"] = RL_SECTOR_CALIBRATION_BINDING_VERSION
                sector_calibration_snapshot["calibration"] = {"heat_strength_high": high, "heat_strength_low": low}
        if not enable_sector_raw_facts:
            binding = resolve_rl_sector_calibration_binding({"sector_features": {"calibration": sector_calibration_snapshot}})
            calibration_values = {"heat_strength_high": binding["heat_strength_high"], "heat_strength_low": binding["heat_strength_low"]}
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            sector_provider = SectorFeatureProvider(
                get_local_unified_data_manager(), calibration=calibration_values,
            )
        except _RL_RUNTIME_FEATURE_DIAGNOSTIC_EXCEPTIONS as exc:
            enable_sector_features = False
            sector_provider = None
            sector_disabled_reason = f"sector_provider_init_failed:{exc}"
            sector_calibration_snapshot = {
                "ready": False,
                "status": "error",
                "reason": f"sector_env_calibration_snapshot_load_failed:{exc}",
                "model_version_id": "",
                "artifact_path": "",
                "calibration": {},
                "source": "runtime_data/sector_env_model_last.json",
            }

    if not sector_features:
        sector_features = {
            "enabled_requested": bool(enable_sector_features_requested),
            "enabled_effective": bool(enable_sector_features),
            "disabled_reason": sector_disabled_reason,
            "coverage": {},
        }
    meta["sector_features"] = sector_features
    if sector_calibration_snapshot:
        sector_features["calibration"] = {
            "ready": bool(sector_calibration_snapshot.get("ready")),
            "status": str(sector_calibration_snapshot.get("status") or "default"),
            "reason": str(sector_calibration_snapshot.get("reason") or ""),
            "model_version_id": str(sector_calibration_snapshot.get("model_version_id") or ""),
            "artifact_path": str(sector_calibration_snapshot.get("artifact_path") or ""),
            "source": str(sector_calibration_snapshot.get("source") or ""),
        }
        if sector_calibration_snapshot.get("binding_version"):
            calibration_node = _dict_or_empty(sector_features["calibration"])
            calibration_node["binding_version"] = str(sector_calibration_snapshot["binding_version"])
            calibration_node["calibration"] = _dict_or_empty(sector_calibration_snapshot.get("calibration"))
            sector_features["calibration"] = calibration_node
        calibration_node = _dict_or_empty(sector_features["calibration"])
        for field in ("data_start_date", "data_end_date", "created_at_utc"):
            if field in sector_calibration_snapshot:
                calibration_node[field] = sector_calibration_snapshot[field]
        sector_features["calibration"] = calibration_node
        meta["sector_env_calibration_ready"] = bool(sector_calibration_snapshot.get("ready"))
        meta["sector_env_calibration_status"] = str(sector_calibration_snapshot.get("status") or "default")
        meta["sector_env_model_version_id"] = str(sector_calibration_snapshot.get("model_version_id") or "")
        meta["sector_env_calibration_source"] = str(sector_calibration_snapshot.get("source") or "")
    else:
        meta["sector_env_calibration_ready"] = False
        meta["sector_env_calibration_status"] = "default"
        meta["sector_env_model_version_id"] = ""
        meta["sector_env_calibration_source"] = "runtime_data/sector_env_model_last.json"

    return {
        "enable_sector_features": bool(enable_sector_features),
        "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
        "enable_sector_raw_facts": bool(enable_sector_raw_facts),
        "sector_provider": sector_provider,
        "sector_disabled_reason": sector_disabled_reason,
        "sector_calibration_snapshot": sector_calibration_snapshot,
    }


def _initialize_market_env_feature_runtime(
    *,
    meta: JsonDict,
    observation_profile_diag: Mapping[str, object],
    market_env_judge: object | None = None,
) -> tuple[
    bool,
    bool,
    bool,
    bool,
    bool,
    bool,
    bool,
    bool,
    object | None,
    object | None,
    str | None,
    str,
    int,
    list[str],
]:
    requested_switches = _dict_or_empty(observation_profile_diag.get("requested_switches"))
    enable_market_env_features_requested = bool(
        requested_switches.get("enable_market_env_features", False)
    )
    enable_market_env_probe_features_requested = bool(
        requested_switches.get("enable_market_env_probe_features", False)
    )
    enable_market_env_raw_facts_requested = bool(
        requested_switches.get("enable_market_env_raw_facts", False)
    )
    enable_market_env_raw_breadth_requested = bool(
        requested_switches.get("enable_market_env_raw_breadth", False)
    )
    enable_market_env_features = bool(enable_market_env_features_requested)
    enable_market_env_probe_features = bool(enable_market_env_probe_features_requested)
    enable_market_env_raw_facts = bool(
        (enable_market_env_raw_facts_requested or enable_market_env_raw_breadth_requested)
        and enable_market_env_features
    )
    enable_market_env_raw_breadth = bool(enable_market_env_raw_breadth_requested and enable_market_env_features)
    market_env_service = None
    market_env_data_manager = None
    market_env_disabled_reason: str | None = None
    market_env_index_symbol = str(meta.get("market_env_index_symbol") or "000001.SH").strip() or "000001.SH"
    market_env_lookback_days = max(20, safe_int(meta.get("market_env_lookback_days"), 120) or 120)
    if enable_market_env_features:
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            market_env_data_manager = get_local_unified_data_manager()
            if market_env_judge is None:
                raise RuntimeError("market_env_judge_not_injected")
            market_env_service = market_env_judge
        except _RL_RUNTIME_FEATURE_DIAGNOSTIC_EXCEPTIONS as exc:
            enable_market_env_features = False
            enable_market_env_probe_features = False
            enable_market_env_raw_facts = False
            enable_market_env_raw_breadth = False
            market_env_service = None
            market_env_data_manager = None
            market_env_disabled_reason = f"market_env_service_init_failed:{exc}"

    market_env_features = _dict_or_empty(meta.get("market_env_features"))
    if not market_env_features:
        market_env_features = {
            "enabled_requested": bool(enable_market_env_features_requested),
            "enabled_effective": bool(enable_market_env_features),
            "raw_facts_requested": bool(enable_market_env_raw_facts_requested),
            "raw_facts_effective": bool(enable_market_env_raw_facts),
            "raw_breadth_requested": bool(enable_market_env_raw_breadth_requested),
            "raw_breadth_effective": bool(enable_market_env_raw_breadth),
            "disabled_reason": market_env_disabled_reason,
            "index_symbol": str(market_env_index_symbol),
            "lookback_days": int(market_env_lookback_days),
            "coverage": {},
        }
    meta["market_env_features"] = market_env_features
    market_env_probe_features = _dict_or_empty(meta.get("market_env_probe_features"))
    if not market_env_probe_features:
        market_env_probe_features = {
            "enabled_requested": bool(enable_market_env_probe_features_requested),
            "enabled_effective": bool(enable_market_env_probe_features),
            "feature_names": [],
            "coverage": {},
        }
    meta["market_env_probe_features"] = market_env_probe_features
    market_env_probe_feature_names: list[str] = []
    if enable_market_env_probe_features:
        try:
            from share.contracts.market_env_contracts import get_market_env_probe_feature_names

            market_env_probe_feature_names = [
                str(x) for x in get_market_env_probe_feature_names() if str(x).strip()
            ]
        except _RL_RUNTIME_FEATURE_DIAGNOSTIC_EXCEPTIONS:
            market_env_probe_feature_names = []
        market_env_probe_features["feature_names"] = list(market_env_probe_feature_names)
    meta["market_env_model_version_id"] = str(meta.get("market_env_model_version_id") or "").strip()
    meta["market_env_daily_facts_path"] = ""
    meta["market_env_daily_facts_trade_date_max"] = ""
    meta["market_env_feature_profile"] = ""
    meta["market_env_feature_count"] = 0
    return (
        bool(enable_market_env_features_requested),
        bool(enable_market_env_probe_features_requested),
        bool(enable_market_env_raw_facts_requested),
        bool(enable_market_env_raw_breadth_requested),
        bool(enable_market_env_features),
        bool(enable_market_env_probe_features),
        bool(enable_market_env_raw_facts),
        bool(enable_market_env_raw_breadth),
        market_env_service,
        market_env_data_manager,
        market_env_disabled_reason,
        str(market_env_index_symbol),
        int(market_env_lookback_days),
        list(market_env_probe_feature_names),
    )


def _build_post_eval_gate_and_compare_payloads(
    *,
    eval_metrics: Mapping[str, object],
    recent_eval_metrics: Mapping[str, object] | None,
    trader_window_eval_metrics: Mapping[str, object] | None,
    trader_window_band_eval_metrics: Mapping[str, object] | None = None,
    trader_type: str | None,
    meta: Mapping[str, object],
    compare_cfg: Mapping[str, object],
    min_profitability: float,
    min_win_rate: float,
    build_eval_summary_payload_fn: Callable[..., JsonDict] | None = None,
    curriculum_plan: Mapping[str, object] | None = None,
) -> tuple[bool, list[str], JsonDict, JsonDict, bool, bool, JsonDict, float]:
    return _eval_diagnostics_build_post_eval_gate_and_compare_payloads(
        eval_metrics=eval_metrics,
        recent_eval_metrics=recent_eval_metrics,
        trader_window_eval_metrics=trader_window_eval_metrics,
        trader_window_band_eval_metrics=trader_window_band_eval_metrics,
        trader_type=str(trader_type or ""),
        meta=meta,
        compare_cfg=compare_cfg,
        min_profitability=float(min_profitability),
        min_win_rate=float(min_win_rate),
        build_eval_compare_summary_fn=_build_eval_compare_summary,
        compute_compare_score_fn=_compute_compare_score,
        build_eval_summary_payload_fn=(
            build_eval_summary_payload_fn if callable(build_eval_summary_payload_fn) else _build_eval_summary_payload
        ),
        curriculum_plan=curriculum_plan,
    )
