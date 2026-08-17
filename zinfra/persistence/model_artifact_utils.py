"""模型产物查询工具函数。

提供 IModelArtifactStore 之上的便捷查询，如查找最新 RL 模型。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from share.interfaces.i_model_artifact_store import IModelArtifactStore, ModelArtifactMetadata
from share.utils.runtime_parse_utils import read_json_dict, safe_float

logger = logging.getLogger(__name__)

JsonDict = dict[str, object]


def _dict_at(row: Mapping[str, object] | None, key: str) -> JsonDict:
    if not isinstance(row, Mapping):
        return {}
    value = row.get(key)
    return dict(value) if isinstance(value, Mapping) else {}


def _safe_float_value(value: object, default: float = 0.0) -> float:
    parsed = safe_float(value, default)
    return float(default if parsed is None else parsed)


def _safe_int_value(value: object, default: int = 0) -> int:
    try:
        return int(str(value if value is not None else default).strip())
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _extract_manifest_payload(entry: Mapping[str, object]) -> JsonDict | None:
    meta = _dict_at(entry, "metadata")
    manifest_path = str(meta.get("manifest_path") or "").strip()
    if not manifest_path:
        return None
    return read_json_dict(manifest_path)


def _artifact_has_completed_finalization(entry: Mapping[str, object]) -> bool:
    meta = _dict_at(entry, "metadata")
    metadata_state = str(meta.get("metadata_state") or "").strip().lower()
    # Artifacts created before the finalization-state contract have no state
    # field.  Keep the recovery path for those only when the manifest proves
    # completed and its artifact identity is exact; any explicit non-final
    # state remains fail-closed.
    if metadata_state and metadata_state != "final":
        return False
    manifest = _extract_manifest_payload(entry)
    if not isinstance(manifest, Mapping) or str(manifest.get("status") or "").strip() != "completed":
        return False
    stages = _dict_at(manifest, "stages")
    artifact_stage = _dict_at(stages, "artifact")
    expected_artifact_id = str(entry.get("artifact_id") or entry.get("model_id") or "").strip()
    manifest_artifact_id = str(artifact_stage.get("artifact_id") or "").strip()
    return bool(expected_artifact_id and manifest_artifact_id == expected_artifact_id)


def _extract_signature(entry: Mapping[str, object]) -> JsonDict:
    meta = _dict_at(entry, "metadata")
    manifest = _extract_manifest_payload(entry)
    manifest_meta = _dict_at(manifest, "metadata")

    signature = meta.get("model_compatibility_signature")
    if isinstance(signature, Mapping) and signature:
        return dict(signature)

    signature = manifest_meta.get("model_compatibility_signature")
    if isinstance(signature, Mapping) and signature:
        return dict(signature)

    return {
        "trader_type": str(meta.get("trader_type") or manifest_meta.get("trader_type") or "").strip(),
        "observation_schema_version": str(
            meta.get("observation_schema_version") or manifest_meta.get("observation_schema_version") or ""
        ).strip(),
        "feature_set_id": str(meta.get("feature_set_id") or manifest_meta.get("feature_set_id") or "").strip(),
        "observation_feature_count": _safe_int_value(
            meta.get("observation_feature_count")
            or manifest_meta.get("observation_feature_count")
            or _dict_at(manifest_meta, "observation_contract").get("feature_count")
            or 0
        ),
        "env_family": str(meta.get("env_family_effective") or manifest_meta.get("env_family_effective") or "").strip(),
        "seat_symbol_count": _safe_int_value(
            meta.get("seat_symbol_count_effective") or manifest_meta.get("seat_symbol_count_effective") or 0
        ),
        "action_space_family": str(meta.get("action_space_family") or manifest_meta.get("action_space_family") or "").strip(),
        "action_space_version": str(meta.get("action_space_version") or manifest_meta.get("action_space_version") or "").strip(),
        "action_space_projection_mode": str(
            meta.get("action_space_projection_mode") or manifest_meta.get("action_space_projection_mode") or ""
        ).strip(),
        "policy_arch": str(meta.get("policy_arch") or manifest_meta.get("policy_arch") or "").strip(),
        "algo": str(meta.get("algo") or manifest_meta.get("algo") or "").strip(),
    }


def _extract_eval_summary(entry: Mapping[str, object]) -> JsonDict:
    meta = _dict_at(entry, "metadata")
    manifest = _extract_manifest_payload(entry)
    metrics = _dict_at(manifest, "metrics")
    eval_metrics = _dict_at(metrics, "eval")
    quality_gate = _dict_at(meta, "quality_gate")
    evidence_gate = _dict_at(meta, "evidence_gate")
    cost_diag = _dict_at(eval_metrics, "cost_diagnostics")
    fee_ratio = _dict_at(cost_diag, "estimated_fees_ratio_of_notional")
    profitability_after_fee = None
    profitability_after_fee_raw = eval_metrics.get("profitability_after_fee")
    if isinstance(profitability_after_fee_raw, (int, float)):
        profitability_after_fee = float(profitability_after_fee_raw)
    else:
        profitability_after_fee_est = (
            eval_metrics.get("profitability_after_fee_estimate")
            if isinstance(eval_metrics.get("profitability_after_fee_estimate"), Mapping)
            else {}
        )
        profitability_after_fee_est_value = (
            profitability_after_fee_est.get("realistic_with_min_commission")
            if isinstance(profitability_after_fee_est, Mapping)
            else None
        )
        if isinstance(profitability_after_fee_est_value, (int, float)):
            profitability_after_fee = float(profitability_after_fee_est_value)

    return {
        "profitability_mean": _safe_float_value(
            eval_metrics.get("profitability_mean"),
            _safe_float_value(quality_gate.get("profitability_mean"), 0.0),
        ),
        "profitability_after_fee": profitability_after_fee,
        "risk_adjusted_return_mean": _safe_float_value(eval_metrics.get("risk_adjusted_return_mean"), 0.0),
        "max_drawdown_mean": _safe_float_value(eval_metrics.get("max_drawdown_mean"), 0.0),
        "win_rate_mean": _safe_float_value(
            eval_metrics.get("win_rate_mean"),
            _safe_float_value(quality_gate.get("win_rate_mean"), 0.0),
        ),
        "turnover_cost_ratio": _safe_float_value(fee_ratio.get("realistic_with_min_commission"), 0.0),
        "quality_gate_passed": bool(quality_gate.get("passed")),
        "evidence_gate_passed": bool(evidence_gate.get("passed")),
    }


def _compute_compare_score(
    summary: Mapping[str, object],
    *,
    weights: dict[str, float] | None = None,
) -> float:
    cfg = {
        "profitability": 0.35,
        "risk_adjusted_return": 0.30,
        "max_drawdown": 0.20,
        "win_rate": 0.10,
        "turnover_cost": 0.05,
    }
    if isinstance(weights, dict):
        for key in list(cfg.keys()):
            if key in weights:
                cfg[key] = _safe_float_value(weights.get(key), cfg[key])

    profitability_value = safe_float(summary.get("profitability_after_fee"), None)
    if profitability_value is None:
        profitability_value = _safe_float_value(summary.get("profitability_mean"), 0.0)

    return (
        profitability_value * cfg["profitability"]
        + _safe_float_value(summary.get("risk_adjusted_return_mean"), 0.0) * cfg["risk_adjusted_return"]
        + _safe_float_value(summary.get("max_drawdown_mean"), 0.0) * cfg["max_drawdown"]
        + _safe_float_value(summary.get("win_rate_mean"), 0.0) * cfg["win_rate"]
        - _safe_float_value(summary.get("turnover_cost_ratio"), 0.0) * cfg["turnover_cost"]
    )


def _signature_matches(candidate: Mapping[str, object], required_signature: Mapping[str, object] | None) -> bool:
    if not isinstance(required_signature, Mapping) or not required_signature:
        return True
    for key, expected in required_signature.items():
        if expected in (None, "", [], {}):
            continue
        actual = candidate.get(key)
        if actual != expected:
            return False
    return True


def find_latest_rl_model(
    store: IModelArtifactStore,
    trader_type: str,
    *,
    require_quality_gate: bool = True,
) -> str | None:
    """查找指定 trader 类型的最新 RL 模型 artifact_id。

    Args:
        store: 模型存储实例
        trader_type: trader 类型（stable/trend/opportunistic/explorer）
        require_quality_gate: 是否要求 quality_gate.passed=True（默认 True）

    Returns:
        最新模型的 artifact_id，未找到返回 None
    """
    prefix = f"trader_rl_{trader_type}"
    models = store.list_models(prefix=prefix)
    if not models:
        logger.debug("未找到 prefix=%s 的模型", prefix)
        return None

    candidates: list[ModelArtifactMetadata] = []
    for m in models:
        if require_quality_gate:
            meta = m.get("metadata", {})
            if isinstance(meta, Mapping):
                # 兼容历史产物：早期模型可能没有 quality_gate 字段。
                # 规则：
                # - 若明确存在 quality_gate.passed=False -> 过滤掉
                # - 若缺失 quality_gate（或缺失 passed）-> 视为 legacy，允许候选进入
                qg = meta.get("quality_gate")
                if isinstance(qg, Mapping) and "passed" in qg and (not bool(qg.get("passed"))):
                    continue
        candidates.append(m)

    if not candidates:
        logger.debug("prefix=%s 的模型均未通过质量门禁", prefix)
        return None

    # 按 as_of_date 降序排列，取最新（若缺失则从 model_id/artifact_id 中尽力解析日期）
    def _sort_key(m: Mapping[str, object]) -> str:
        meta = m.get("metadata", {})
        if isinstance(meta, Mapping):
            as_of = str(meta.get("as_of_date") or "")
            if as_of:
                return as_of

        mid = str(m.get("artifact_id") or m.get("model_id") or "")
        # 典型命名：trader_rl_{type}_YYYY-MM-DD_...
        # 这里不做严格校验，只做弱解析以提升稳定性。
        parts = mid.split("_")
        for p in parts:
            if len(p) == 10 and p[4] == "-" and p[7] == "-":
                return p
        return ""

    candidates.sort(key=_sort_key, reverse=True)
    best = candidates[0]
    return str(best.get("artifact_id") or best.get("model_id", ""))


def find_best_incumbent_model(
    store: IModelArtifactStore,
    trader_type: str,
    *,
    required_signature: Mapping[str, object] | None = None,
    require_quality_gate: bool = True,
    require_evidence_gate: bool = True,
    compare_score_weights: dict[str, float] | None = None,
) -> JsonDict | None:
    """查找指定 trader 的最佳 incumbent 候选。

    语义：
    - 默认只接受 quality/evidence gate 都通过的模型；
    - 默认要求与当前训练签名兼容；
    - 优先按复合 compare score 选最佳；
    - 若 compare score 全缺失，则回退到 as_of_date 最新。
    """
    prefix = f"trader_rl_{trader_type}"
    models = store.list_models(prefix=prefix)
    if not models:
        return None

    candidates: list[JsonDict] = []
    for entry in models:
        if not _artifact_has_completed_finalization(entry):
            continue
        meta = _dict_at(entry, "metadata")
        summary = _extract_eval_summary(entry)
        signature = _extract_signature(entry)
        if str(signature.get("trader_type") or meta.get("trader_type") or "").strip().lower() not in {
            str(trader_type).strip().lower(),
            "",
        }:
            continue
        if require_quality_gate and not bool(summary.get("quality_gate_passed")):
            continue
        if require_evidence_gate and not bool(summary.get("evidence_gate_passed")):
            continue
        if not _signature_matches(signature, required_signature):
            continue

        score = _compute_compare_score(summary, weights=compare_score_weights)
        candidates.append(
            {
                "artifact_id": str(entry.get("artifact_id") or entry.get("model_id") or ""),
                "metadata": dict(meta),
                "signature": dict(signature),
                "summary": dict(summary),
                "compare_score": float(score),
                "as_of_date": str(meta.get("as_of_date") or ""),
            }
        )

    if not candidates:
        return None

    def _sort_key(item: Mapping[str, object]) -> tuple[float, str]:
        return (_safe_float_value(item.get("compare_score"), 0.0), str(item.get("as_of_date") or ""))

    candidates.sort(key=_sort_key, reverse=True)
    return dict(candidates[0])
