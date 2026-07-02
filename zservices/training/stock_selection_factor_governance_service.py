"""
文件路径：zservices/training/stock_selection_factor_governance_service.py
文件名：stock_selection_factor_governance_service.py
文件职责：
- 只读聚合 `stock_selection_quality_history` 中的 `feature_group_ic` 结果与特征注册表 SSOT；
- 生成"特征组治理只读证据层"，帮助判断哪些特征组最近更值得保留观察；
- 输出 `runtime_data/stock_selection_factor_governance_last.json`（+ history）。
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, SupportsFloat, SupportsIndex

from share.contracts.stock_selection_feature_supply_registry import (
    get_stock_selection_feature_supply_specs,
)

SCHEMA_VERSION = "stock_selection_factor_governance_v1"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _mean(values: list[float]) -> float:
    return float(sum(values) / len(values)) if values else 0.0


def _dict_or_empty(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _float_or_default(value: object, default: float = 0.0) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _append_float_metric(payload: dict[str, Any], key: str, value: object) -> None:
    values = payload.get(key)
    if not isinstance(values, list):
        values = []
        payload[key] = values
    values.append(_float_or_default(value, 0.0))


def _add_source(payload: dict[str, Any], source: object) -> None:
    values = payload.get("feature_set_versions")
    if not isinstance(values, set):
        values = set()
        payload["feature_set_versions"] = values
    values.add(str(source or ""))


def _snapshot_dedupe_key(payload: dict[str, Any]) -> tuple[str, ...]:
    return (
        str(payload.get("source") or ""),
        str(payload.get("execution_mode") or ""),
        str(payload.get("as_of_date") or ""),
        str(payload.get("window_start") or ""),
        str(payload.get("window_end") or ""),
        str(payload.get("feature_set_version") or ""),
        str(payload.get("label_family_version") or ""),
        str(payload.get("training_profile_id") or ""),
    )


def _build_deduped_snapshots(files: list[Path]) -> tuple[list[dict[str, Any]], int]:
    latest_by_key: dict[tuple[str, ...], tuple[str, dict[str, Any]]] = {}
    invalid_file_count = 0
    for path in files:
        payload = _try_read_json(path)
        if not isinstance(payload, dict):
            invalid_file_count += 1
            continue
        key = _snapshot_dedupe_key(payload)
        generated_at = str(payload.get("generated_at") or "")
        prev = latest_by_key.get(key)
        if prev is None or generated_at >= prev[0]:
            latest_by_key[key] = (generated_at, payload)
    return [item[1] for item in latest_by_key.values()], int(invalid_file_count)


def _registry_by_group(feature_set_version: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for spec in get_stock_selection_feature_supply_specs(feature_set_version=str(feature_set_version or "")):
        group_name = str(spec.source_provider or "ungrouped")
        current = out.setdefault(
            group_name,
            {
                "group_name": group_name,
                "feature_count_total": 0,
                "enabled_by_default_count": 0,
                "status_counts": defaultdict(int),
                "readiness_counts": defaultdict(int),
                "supply_mode_counts": defaultdict(int),
                "feature_names": [],
            },
        )
        current["feature_count_total"] = int(current["feature_count_total"]) + 1
        current["enabled_by_default_count"] = int(current["enabled_by_default_count"]) + int(bool(spec.enabled_by_default))
        current["status_counts"][str(spec.status or "")] += 1
        current["readiness_counts"][str(spec.readiness_status or "")] += 1
        current["supply_mode_counts"][str(spec.supply_mode or "")] += 1
        current["feature_names"].append(str(spec.feature_name))
    for item in out.values():
        item["status_counts"] = dict(item["status_counts"])
        item["readiness_counts"] = dict(item["readiness_counts"])
        item["supply_mode_counts"] = dict(item["supply_mode_counts"])
        item["feature_names"] = sorted(item["feature_names"])
    return out


def _build_governance_hint(
    *,
    registry_feature_count: int,
    enabled_by_default_count: int,
    readiness_counts: dict[str, int],
    status_counts: dict[str, int],
    observation_count: int,
    avg_rank_ic_mean: float,
    avg_ic_ir: float,
    latest_rank_ic_mean: float,
) -> tuple[str, str]:
    ready_count = int((readiness_counts or {}).get("ready") or 0)
    active_count = int((status_counts or {}).get("active") or 0)
    candidate_count = int((status_counts or {}).get("candidate") or 0)

    if observation_count <= 0:
        return "no_observation", "当前没有足够的组级观测，先补训练样本，不建议据此删组。"
    if registry_feature_count > 0 and ready_count < registry_feature_count:
        return "data_readiness_attention", "该特征组数据就绪度还不完整，先补齐数据，再判断是否真的无效。"
    if active_count <= 0 and candidate_count > 0:
        if avg_rank_ic_mean > 0.0:
            return "candidate_positive_research", "候选组最近信号偏正，可继续研究，但暂时不要直接升成默认。"
        return "candidate_watch", "候选组还缺稳定正证据，先继续观察。"
    if enabled_by_default_count <= 0:
        return "non_default_group", "该组当前不是默认启用组，只保留只读观察，不建议直接纳入主链。"
    if avg_rank_ic_mean > 0.02 and avg_ic_ir > 0.1 and latest_rank_ic_mean > 0.0:
        return "keep_observe", "该组最近整体偏正，建议继续保留并观察是否能稳定转化成正式赚钱证据。"
    if avg_rank_ic_mean < -0.02 and latest_rank_ic_mean <= 0.0:
        return "degrade_watch", "该组最近整体偏弱，建议优先排查是否在拖累排序质量。"
    return "mixed_observe", "该组信号目前偏混合，先继续观察，不建议仅凭这份只读报告做删除。"


def generate_stock_selection_factor_governance(
    *,
    runtime_dir: str | Path = Path("runtime_data"),
    write: bool = False,
) -> dict[str, Any]:
    runtime_root = Path(runtime_dir)
    history_dir = runtime_root / "stock_selection_quality_history"
    out_last = runtime_root / "stock_selection_factor_governance_last.json"
    out_hist_dir = runtime_root / "stock_selection_factor_governance_history"

    files = sorted(history_dir.glob("*.json")) if history_dir.exists() else []
    if not files:
        missing_payload: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "missing_stock_selection_quality_history",
            "input_root": runtime_root.as_posix(),
            "as_of_date": "",
            "summary": {
                "history_file_count": 0,
                "deduped_snapshot_count": 0,
                "feature_group_snapshot_count": 0,
                "detail_row_count": 0,
                "group_rollup_count": 0,
            },
            "group_rollups": [],
            "detail_rows": [],
        }
        if write:
            _safe_write_json(out_last, missing_payload)
            stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            _safe_write_json(out_hist_dir / f"unknown__{stamp}.json", missing_payload)
        return missing_payload

    snapshots, invalid_file_count = _build_deduped_snapshots(files)
    latest_as_of_date = ""
    detail_aggregates: dict[tuple[str, str, str], dict[str, Any]] = {}
    registry_cache: dict[str, dict[str, dict[str, Any]]] = {}
    feature_group_snapshot_count = 0

    for snapshot_payload in snapshots:
        feature_set_version = str(snapshot_payload.get("feature_set_version") or "")
        if feature_set_version and feature_set_version not in registry_cache:
            registry_cache[feature_set_version] = _registry_by_group(feature_set_version)
        by_trader = _dict_or_empty(snapshot_payload.get("by_trader"))
        snapshot_has_feature_groups = False
        for trader_type, trader_payload in by_trader.items():
            if not isinstance(trader_payload, dict):
                continue
            feature_group_map = _dict_or_empty(trader_payload.get("feature_group_ic_by_horizon"))
            for horizon_key, group_payload in feature_group_map.items():
                if not isinstance(group_payload, dict) or not group_payload:
                    continue
                snapshot_has_feature_groups = True
                latest_as_of_date = max(latest_as_of_date, str(snapshot_payload.get("as_of_date") or ""))
                for group_name, summary in _dict_or_empty(group_payload).items():
                    if not isinstance(summary, dict):
                        continue
                    detail_key = (str(group_name), str(trader_type), str(horizon_key))
                    current = detail_aggregates.setdefault(
                        detail_key,
                        {
                            "group_name": str(group_name),
                            "trader_type": str(trader_type),
                            "horizon": str(horizon_key),
                            "snapshot_count": 0,
                            "rank_ic_values": [],
                            "ic_ir_values": [],
                            "positive_rate_values": [],
                            "feature_count_values": [],
                            "latest_as_of_date": "",
                            "latest_rank_ic_mean": 0.0,
                            "latest_ic_ir": 0.0,
                            "latest_positive_rate": 0.0,
                            "latest_feature_count": 0,
                            "feature_set_versions": set(),
                        },
                    )
                    current["snapshot_count"] = int(current["snapshot_count"]) + 1
                    _append_float_metric(current, "rank_ic_values", summary.get("rank_ic_mean"))
                    _append_float_metric(current, "ic_ir_values", summary.get("ic_ir"))
                    _append_float_metric(current, "positive_rate_values", summary.get("positive_rate"))
                    current["feature_count_values"].append(int(summary.get("feature_count") or 0))
                    as_of_date = str(snapshot_payload.get("as_of_date") or "")
                    if as_of_date >= str(current["latest_as_of_date"] or ""):
                        current["latest_as_of_date"] = as_of_date
                        current["latest_rank_ic_mean"] = _float_or_default(summary.get("rank_ic_mean"), 0.0)
                        current["latest_ic_ir"] = _float_or_default(summary.get("ic_ir"), 0.0)
                        current["latest_positive_rate"] = _float_or_default(summary.get("positive_rate"), 0.0)
                        current["latest_feature_count"] = int(summary.get("feature_count") or 0)
                    _add_source(current, feature_set_version)
        if snapshot_has_feature_groups:
            feature_group_snapshot_count += 1

    detail_rows: list[dict[str, Any]] = []
    rollup_aggregates: dict[str, dict[str, Any]] = {}
    for detail in detail_aggregates.values():
        feature_set_versions = sorted(str(x) for x in detail["feature_set_versions"] if str(x))
        registry = registry_cache.get(feature_set_versions[0], {}) if feature_set_versions else {}
        registry_info = dict(registry.get(str(detail["group_name"])) or {})
        avg_rank_ic_mean = _mean(list(detail["rank_ic_values"]))
        avg_ic_ir = _mean(list(detail["ic_ir_values"]))
        avg_positive_rate = _mean(list(detail["positive_rate_values"]))
        avg_feature_count = int(round(_mean([float(x) for x in detail["feature_count_values"]])))
        status_code, advice = _build_governance_hint(
            registry_feature_count=int(registry_info.get("feature_count_total") or 0),
            enabled_by_default_count=int(registry_info.get("enabled_by_default_count") or 0),
            readiness_counts=dict(registry_info.get("readiness_counts") or {}),
            status_counts=dict(registry_info.get("status_counts") or {}),
            observation_count=int(detail["snapshot_count"]),
            avg_rank_ic_mean=float(avg_rank_ic_mean),
            avg_ic_ir=float(avg_ic_ir),
            latest_rank_ic_mean=float(detail["latest_rank_ic_mean"]),
        )
        row = {
            "group_name": str(detail["group_name"]),
            "trader_type": str(detail["trader_type"]),
            "horizon": str(detail["horizon"]),
            "snapshot_count": int(detail["snapshot_count"]),
            "latest_as_of_date": str(detail["latest_as_of_date"]),
            "avg_rank_ic_mean": float(avg_rank_ic_mean),
            "avg_ic_ir": float(avg_ic_ir),
            "avg_positive_rate": float(avg_positive_rate),
            "avg_feature_count": int(avg_feature_count),
            "latest_rank_ic_mean": float(detail["latest_rank_ic_mean"]),
            "latest_ic_ir": float(detail["latest_ic_ir"]),
            "latest_positive_rate": float(detail["latest_positive_rate"]),
            "latest_feature_count": int(detail["latest_feature_count"]),
            "registry_feature_count_total": int(registry_info.get("feature_count_total") or 0),
            "registry_enabled_by_default_count": int(registry_info.get("enabled_by_default_count") or 0),
            "registry_status_counts": dict(registry_info.get("status_counts") or {}),
            "registry_readiness_counts": dict(registry_info.get("readiness_counts") or {}),
            "registry_supply_mode_counts": dict(registry_info.get("supply_mode_counts") or {}),
            "readonly_governance_code": str(status_code),
            "readonly_governance_advice": str(advice),
        }
        detail_rows.append(row)
        rollup = rollup_aggregates.setdefault(
            str(detail["group_name"]),
            {
                "group_name": str(detail["group_name"]),
                "detail_row_count": 0,
                "avg_rank_ic_values": [],
                "avg_ic_ir_values": [],
                "latest_rank_ic_values": [],
                "latest_as_of_date": "",
                "advice_codes": defaultdict(int),
                "advice_examples": [],
                "registry_info": registry_info,
                "trader_horizon_pairs": [],
            },
        )
        rollup["detail_row_count"] = int(rollup["detail_row_count"]) + 1
        rollup["avg_rank_ic_values"].append(float(avg_rank_ic_mean))
        rollup["avg_ic_ir_values"].append(float(avg_ic_ir))
        rollup["latest_rank_ic_values"].append(float(detail["latest_rank_ic_mean"]))
        rollup["latest_as_of_date"] = max(str(rollup["latest_as_of_date"] or ""), str(detail["latest_as_of_date"] or ""))
        rollup["advice_codes"][str(status_code)] += 1
        if len(rollup["advice_examples"]) < 3:
            rollup["advice_examples"].append(
                {
                    "trader_type": str(detail["trader_type"]),
                    "horizon": str(detail["horizon"]),
                    "code": str(status_code),
                    "advice": str(advice),
                }
            )
        rollup["trader_horizon_pairs"].append(f"{detail['trader_type']}:{detail['horizon']}")

    detail_rows.sort(
        key=lambda item: (
            str(item.get("group_name") or ""),
            str(item.get("trader_type") or ""),
            str(item.get("horizon") or ""),
        )
    )

    group_rollups: list[dict[str, Any]] = []
    for rollup in rollup_aggregates.values():
        registry_info = dict(rollup.get("registry_info") or {})
        dominant_code = ""
        dominant_count = -1
        for code, count in dict(rollup.get("advice_codes") or {}).items():
            if int(count) > dominant_count:
                dominant_code = str(code)
                dominant_count = int(count)
        group_rollups.append(
            {
                "group_name": str(rollup["group_name"]),
                "detail_row_count": int(rollup["detail_row_count"]),
                "latest_as_of_date": str(rollup["latest_as_of_date"]),
                "avg_rank_ic_mean": _mean(list(rollup["avg_rank_ic_values"])),
                "avg_ic_ir": _mean(list(rollup["avg_ic_ir_values"])),
                "avg_latest_rank_ic_mean": _mean(list(rollup["latest_rank_ic_values"])),
                "registry_feature_count_total": int(registry_info.get("feature_count_total") or 0),
                "registry_enabled_by_default_count": int(registry_info.get("enabled_by_default_count") or 0),
                "registry_status_counts": dict(registry_info.get("status_counts") or {}),
                "registry_readiness_counts": dict(registry_info.get("readiness_counts") or {}),
                "registry_supply_mode_counts": dict(registry_info.get("supply_mode_counts") or {}),
                "readonly_governance_code": dominant_code,
                "readonly_governance_examples": list(rollup["advice_examples"]),
                "observed_pairs": sorted(set(rollup["trader_horizon_pairs"])),
            }
        )
    group_rollups.sort(key=lambda item: str(item.get("group_name") or ""))

    regime_hint = _try_read_json(runtime_root / "market_env_regime_similarity_last.json")
    target_regime: dict[str, Any] = {}
    if isinstance(regime_hint, dict):
        raw_target_regime = regime_hint.get("target_regime")
        if isinstance(raw_target_regime, dict):
            target_regime = raw_target_regime
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok" if detail_rows else "no_feature_group_observations",
        "input_root": runtime_root.as_posix(),
        "as_of_date": str(latest_as_of_date or ""),
        "summary": {
            "history_file_count": int(len(files)),
            "invalid_file_count": int(invalid_file_count),
            "deduped_snapshot_count": int(len(snapshots)),
            "feature_group_snapshot_count": int(feature_group_snapshot_count),
            "detail_row_count": int(len(detail_rows)),
            "group_rollup_count": int(len(group_rollups)),
            "claim_boundary": "这是特征组治理只读证据层，不是自动删因子或自动切换配置的裁决器。",
        },
        "current_market_context": (
            {
                "as_of_date": str(regime_hint.get("as_of_date") or ""),
                "probability_market_top1": str(target_regime.get("probability_market_top1") or ""),
                "probability_market_top1_probability": float(
                    target_regime.get("probability_market_top1_probability") or 0.0
                ),
                "probability_market_top2_margin": float(target_regime.get("probability_market_top2_margin") or 0.0),
                "probability_market_top2_margin_scope": str(
                    target_regime.get("probability_market_top2_margin_scope") or ""
                ),
                "probability_direction_top1": str(target_regime.get("probability_direction_top1") or ""),
                "probability_direction_top2_margin": float(
                    target_regime.get("probability_direction_top2_margin") or 0.0
                ),
                "probability_volatility_top1": str(target_regime.get("probability_volatility_top1") or ""),
                "probability_volatility_top2_margin": float(
                    target_regime.get("probability_volatility_top2_margin") or 0.0
                ),
                "probability_combined_state": str(target_regime.get("probability_combined_state") or ""),
            }
            if isinstance(regime_hint, dict)
            else {}
        ),
        "group_rollups": group_rollups,
        "detail_rows": detail_rows,
    }
    if write:
        _safe_write_json(out_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{latest_as_of_date or 'unknown'}__{stamp}.json", payload)
    return payload


__all__ = ["generate_stock_selection_factor_governance", "SCHEMA_VERSION"]
