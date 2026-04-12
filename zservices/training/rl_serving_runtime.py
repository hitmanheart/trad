"""
文件路径：zservices/training/rl_serving_runtime.py
文件名：rl_serving_runtime.py
文件职责：
- 复用正式 RL runtime 的 env / observation / action contract，为 trader incumbent 提供 live serving；
- 只读取本地 registry / manifest / 模型工件；
- 输出“按席位当前状态推理后的目标仓位候选行”，不直接改 team fusion。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from zinfra.persistence.model_persistence_factory import ModelPersistenceFactory
from zservices.training.rl_serving_runtime_observation import (
    apply_live_state_to_seat_env,
    build_live_seat_runtime_state,
)
from zservices.training.rl_training_runtime import (
    _SeatPortfolioEnv,
    _assert_observation_vector_matches_contract,
    _extract_runtime_risk_meta_from_env,
    _normalize_action_ids,
    _normalize_target_position_ratios,
)
from zservices.training.rl_training_runtime_observation import (
    _DEFAULT_SEAT_SYMBOL_COUNT,
    _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    _SEAT_ENV_FAMILY_ID,
    _build_runtime_observation_contract,
    _normalize_seat_target_position_buckets,
    _resolve_action_space_family,
    _resolve_env_family,
    _resolve_observation_profile,
)


class TraderRlServingRuntimeError(RuntimeError):
    """Trader RL incumbent serving runtime error."""


_STRICT_SIGNATURE_KEYS = (
    "observation_schema_version",
    "feature_set_id",
    "env_family",
    "action_space_family",
    "seat_symbol_count",
)


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in {None, ""}:
            return float(default)
        return float(value)
    except Exception:
        return float(default)


def _clamp01(value: Any) -> float:
    return float(max(0.0, min(1.0, _safe_float(value, 0.0))))


def _derive_budget_block_reason(*, delta_target: float, approved_buying_power: float, deployable_cash: float) -> str | None:
    if float(delta_target) <= 0.0025:
        return None
    reasons: list[str] = []
    if float(approved_buying_power) <= 0.0:
        reasons.append("approved_buying_power_exhausted")
    if float(deployable_cash) <= 0.0:
        reasons.append("deployable_cash_exhausted")
    if not reasons:
        return None
    return "+".join(reasons)


def _derive_seat_action_mode(
    *,
    action_hint: str,
    has_position: bool,
    seat_budget_ok: bool,
    budget_block_reason: str | None,
    delta_target: float,
    target_position: float,
) -> str:
    action = str(action_hint or "hold").strip().lower()
    if action == "buy":
        if not seat_budget_ok or str(budget_block_reason or "").strip():
            return "blocked"
        return "active_buy"
    if action == "reduce":
        return "held_reduce"
    if action == "sell":
        return "held_exit"
    if bool(has_position) or float(delta_target) < -0.0025:
        return "held_keep"
    return "blocked"


def _derive_urgency(
    *,
    action_hint: str,
    delta_target: float,
    runtime_max_position_size: float,
    target_position: float,
    current_position: float,
    seat_budget_ok: bool,
) -> float:
    action = str(action_hint or "hold").strip().lower()
    runtime_cap = float(max(1e-6, float(runtime_max_position_size or 0.0)))
    gap_ratio = float(min(1.0, abs(float(delta_target)) / runtime_cap))
    target_ratio = float(min(1.0, max(float(target_position), float(current_position)) / runtime_cap))
    base = 0.0
    if action == "buy":
        base = 0.40 + 0.45 * gap_ratio + 0.15 * target_ratio
        if not bool(seat_budget_ok):
            base = min(base, 0.15)
    elif action in {"reduce", "sell"}:
        base = 0.35 + 0.55 * gap_ratio + 0.10 * target_ratio
    return float(_clamp01(base))


def _read_json_dict(path: Path) -> dict[str, Any]:
    try:
        if not path.exists():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
        return dict(payload) if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _resolve_host_path(path: Path) -> Path:
    if path.exists():
        return path
    raw = str(path.as_posix())
    if raw.startswith("/app/"):
        alt = Path(raw.replace("/app/", "", 1))
        if alt.exists():
            return alt
    return path


def _load_incumbent_entry(*, trader_type: str, registry_path: Path) -> dict[str, Any]:
    payload = _read_json_dict(registry_path)
    incumbents = payload.get("incumbents") if isinstance(payload.get("incumbents"), dict) else {}
    row = incumbents.get(str(trader_type)) if isinstance(incumbents, dict) else None
    if not isinstance(row, dict):
        raise TraderRlServingRuntimeError(f"missing_incumbent:{trader_type}")
    return dict(row)


def _resolve_observation_contract(*, meta: dict[str, Any], signature: dict[str, Any]) -> dict[str, Any]:
    raw_contract = meta.get("observation_contract")
    if isinstance(raw_contract, dict) and int(raw_contract.get("feature_count") or 0) > 0:
        return dict(raw_contract)
    profile = _resolve_observation_profile(meta)
    env_meta = _resolve_env_family(meta)
    seat_symbol_count = int(signature.get("seat_symbol_count") or env_meta.get("seat_symbol_count") or _DEFAULT_SEAT_SYMBOL_COUNT)
    target_buckets = _normalize_seat_target_position_buckets(meta.get("seat_target_position_buckets"))
    return _build_runtime_observation_contract(
        enable_fundamental=bool(profile.get("enable_fundamental")),
        enable_sector_features=bool(profile.get("enable_sector_features")),
        enable_sector_weak_moneyflow_features=bool(profile.get("enable_sector_weak_moneyflow_features")),
        enable_cyq_features=bool(profile.get("enable_cyq_features")),
        enable_market_env_features=bool(profile.get("enable_market_env_features")),
        enable_market_env_probe_features=bool(profile.get("enable_market_env_probe_features")),
        enable_stock_behavior_features=bool(profile.get("enable_stock_behavior_features")),
        env_family=str(env_meta.get("env_family") or _SEAT_ENV_FAMILY_ID),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(target_buckets),
    )


def _normalize_signature_value(key: str, value: Any) -> Any:
    if key == "seat_symbol_count":
        try:
            return int(value)
        except Exception:
            return None
    text = str(value or "").strip()
    return text or None


def _validate_serving_signature(*, registry_signature: dict[str, Any], meta: dict[str, Any], manifest_signature: dict[str, Any]) -> dict[str, Any]:
    registry_sig = dict(registry_signature or {})
    manifest_sig = dict(manifest_signature or {})
    summary: dict[str, Any] = {}
    for key in _STRICT_SIGNATURE_KEYS:
        registry_value = _normalize_signature_value(key, registry_sig.get(key))
        manifest_value = _normalize_signature_value(
            key,
            manifest_sig.get(key) if manifest_sig.get(key) is not None else meta.get(key),
        )
        summary[str(key)] = manifest_value
        if registry_value is None:
            continue
        if manifest_value is None:
            raise TraderRlServingRuntimeError(f"signature_missing:{key}")
        if manifest_value != registry_value:
            raise TraderRlServingRuntimeError(
                f"signature_mismatch:{key}:registry={registry_value}:manifest={manifest_value}"
            )
    for extra_key in ("action_space_version", "action_space_projection_mode", "algo", "policy_arch"):
        summary[str(extra_key)] = _normalize_signature_value(
            extra_key,
            manifest_sig.get(extra_key) if manifest_sig.get(extra_key) is not None else registry_sig.get(extra_key),
        )
    return summary


def _load_serving_bundle(*, trader_type: str, registry_path: Path) -> dict[str, Any]:
    entry = _load_incumbent_entry(trader_type=str(trader_type), registry_path=registry_path)
    manifest_raw = str(entry.get("manifest_path") or "").strip()
    if not manifest_raw:
        raise TraderRlServingRuntimeError(f"missing_manifest_path:{trader_type}")
    manifest_path = _resolve_host_path(Path(manifest_raw))
    manifest = _read_json_dict(manifest_path)
    if not manifest:
        raise TraderRlServingRuntimeError(f"manifest_not_found:{manifest_path.as_posix()}")
    meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    signature = (
        meta.get("model_compatibility_signature")
        if isinstance(meta.get("model_compatibility_signature"), dict)
        else {}
    )
    if not isinstance(signature, dict):
        signature = {}
    registry_signature = entry.get("signature") if isinstance(entry.get("signature"), dict) else {}
    if not signature and isinstance(registry_signature, dict):
        signature = dict(registry_signature)
    signature_summary = _validate_serving_signature(
        registry_signature=dict(registry_signature),
        meta=dict(meta),
        manifest_signature=dict(signature),
    )
    env_family = str(signature.get("env_family") or meta.get("env_family") or "")
    if env_family != _SEAT_ENV_FAMILY_ID:
        raise TraderRlServingRuntimeError(f"unsupported_env_family:{env_family or 'missing'}")
    action_space_family = str(
        signature.get("action_space_family")
        or meta.get("action_space_family")
        or _resolve_action_space_family(meta, env_family=env_family).get("action_space_family")
        or ""
    )
    if action_space_family not in {
        _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
        _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    }:
        raise TraderRlServingRuntimeError(f"unsupported_action_space_family:{action_space_family or 'missing'}")
    artifact_id = str(entry.get("artifact_id") or "").strip()
    if not artifact_id:
        raise TraderRlServingRuntimeError(f"missing_artifact_id:{trader_type}")
    model = ModelPersistenceFactory.get_filesystem_persistence().load_model(artifact_id)
    observation_contract = _resolve_observation_contract(meta=dict(meta), signature=dict(signature))
    if signature.get("seat_symbol_count") is not None:
        seat_symbol_count = int(signature.get("seat_symbol_count") or _DEFAULT_SEAT_SYMBOL_COUNT)
        seat_symbol_count_source = "incumbent_signature"
    elif meta.get("seat_symbol_count") is not None:
        seat_symbol_count = int(meta.get("seat_symbol_count") or _DEFAULT_SEAT_SYMBOL_COUNT)
        seat_symbol_count_source = "manifest_metadata_fallback"
    else:
        seat_symbol_count = int(_DEFAULT_SEAT_SYMBOL_COUNT)
        seat_symbol_count_source = "runtime_default_fallback"
    target_buckets = _normalize_seat_target_position_buckets(meta.get("seat_target_position_buckets"))
    return {
        "entry": dict(entry),
        "manifest_path": str(manifest_path.as_posix()),
        "manifest": dict(manifest),
        "meta": dict(meta),
        "signature": dict(signature),
        "signature_summary": dict(signature_summary),
        "observation_contract": dict(observation_contract),
        "env_family": str(env_family),
        "action_space_family": str(action_space_family),
        "seat_symbol_count": int(max(1, seat_symbol_count)),
        "seat_symbol_count_source": str(seat_symbol_count_source),
        "seat_target_position_buckets": list(target_buckets),
        "model": model,
    }


def _build_runtime_env(
    *,
    bundle: dict[str, Any],
    active_symbols: list[str],
    symbol_to_df: dict[str, pd.DataFrame],
    initial_balance: float,
) -> _SeatPortfolioEnv:
    meta = dict(bundle.get("meta") or {})
    profile = _resolve_observation_profile(meta)
    env = _SeatPortfolioEnv(
        symbol_to_df={str(sym): symbol_to_df[str(sym)] for sym in active_symbols},
        window_size=max(1, int(meta.get("window_size") or 30)),
        initial_balance=float(max(1.0, float(initial_balance or 1.0))),
        trader_id=f"{str(bundle.get('entry', {}).get('trader_type') or 'unknown')}_rl_serving",
        seed=int(meta.get("seed") or 42),
        seat_symbol_count=int(bundle.get("seat_symbol_count") or _DEFAULT_SEAT_SYMBOL_COUNT),
        action_space_family=str(bundle.get("action_space_family") or ""),
        disable_dynamic_risk_scaling=bool(meta.get("disable_dynamic_risk_scaling", False)),
        enable_fundamental=bool(profile.get("enable_fundamental")),
        enable_sector_features=bool(profile.get("enable_sector_features")),
        enable_sector_weak_moneyflow_features=bool(profile.get("enable_sector_weak_moneyflow_features")),
        enable_cyq_features=bool(profile.get("enable_cyq_features")),
        enable_market_env_features=bool(profile.get("enable_market_env_features")),
        enable_market_env_probe_features=bool(profile.get("enable_market_env_probe_features")),
        enable_stock_behavior_features=bool(profile.get("enable_stock_behavior_features")),
        reward_mode=str(meta.get("reward_mode") or "net_fee"),
        turnover_penalty_coef=float(meta.get("turnover_penalty_coef") or 0.0),
        invalid_action_penalty=float(meta.get("invalid_action_penalty") or 0.0),
        risk_pressure_reward_scale=float(meta.get("risk_pressure_reward_scale") or 0.0),
        target_position_buckets=list(bundle.get("seat_target_position_buckets") or []),
        state_standardization_mode=str(meta.get("state_standardization_mode") or "window"),
    )
    env.reset(seed=0, options={"fixed_active_symbols": list(active_symbols)})
    return env


def _predict_live_target_position_ratios(
    *,
    bundle: dict[str, Any],
    active_symbols: list[str],
    live_state: dict[str, Any],
    symbol_to_df: dict[str, pd.DataFrame],
) -> dict[str, Any]:
    env = _build_runtime_env(
        bundle=dict(bundle),
        active_symbols=list(active_symbols),
        symbol_to_df=dict(symbol_to_df),
        initial_balance=float(live_state.get("total_capital_estimate") or 1.0),
    )
    apply_live_state_to_seat_env(env=env, live_state=dict(live_state))
    obs = env._build_state()
    _assert_observation_vector_matches_contract(
        stage=f"rl_serving:{str(bundle.get('entry', {}).get('trader_type') or 'unknown')}",
        observation_contract=dict(bundle.get("observation_contract") or {}),
        observation=obs,
        source="seat_portfolio_env_live_state",
    )
    action, _ = bundle["model"].predict(obs, deterministic=True)
    action_space_family = str(bundle.get("action_space_family") or "")
    target_buckets = list(bundle.get("seat_target_position_buckets") or [])
    if action_space_family == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
        ratios_raw = _normalize_target_position_ratios(action, expected_len=int(bundle.get("seat_symbol_count") or 0))
        bucket_ids: list[int] = []
    else:
        bucket_ids = _normalize_action_ids(
            action,
            expected_len=int(bundle.get("seat_symbol_count") or 0),
            max_action_id=max(0, len(target_buckets) - 1),
        )
        ratios_raw = [
            float(target_buckets[max(0, min(int(bucket_id), len(target_buckets) - 1))]) if target_buckets else 0.0
            for bucket_id in bucket_ids
        ]
    slot_rows: list[dict[str, Any]] = []
    for slot_idx, sym in enumerate(list(active_symbols)[: int(bundle.get("seat_symbol_count") or 0)]):
        symbol_env = env._get_or_create_symbol_env(str(sym))
        risk_meta = _extract_runtime_risk_meta_from_env(symbol_env)
        runtime_max_position_size = float(max(0.0, risk_meta.get("max_position_size") or 0.0))
        target_position_ratio_raw = float(ratios_raw[slot_idx] if slot_idx < len(ratios_raw) else 0.0)
        target_position = float(max(0.0, min(1.0, runtime_max_position_size * target_position_ratio_raw)))
        slot_rows.append(
            {
                "symbol": str(sym),
                "slot_index": int(slot_idx),
                "target_position_ratio_raw": float(_clamp01(target_position_ratio_raw)),
                "target_position": float(target_position),
                "runtime_max_position_size": float(runtime_max_position_size),
                "target_bucket_id": (
                    int(bucket_ids[slot_idx]) if slot_idx < len(bucket_ids) else None
                ),
            }
        )
    return {
        "status": "ready",
        "slot_rows": list(slot_rows),
        "env": env,
        "observation_feature_count": int(len(obs)),
    }


def predict_trader_rl_target_rows(
    *,
    trader_type: str,
    as_of_date: str,
    ranked_symbols: list[str],
    effective_scores: dict[str, float],
    selection_scores_raw: dict[str, float],
    symbol_to_df: dict[str, pd.DataFrame],
    portfolio_context: dict[str, Any] | None,
    owned_symbol_positions: dict[str, dict[str, Any]] | None,
    registry_path: str | Path,
) -> dict[str, Any]:
    bundle = _load_serving_bundle(trader_type=str(trader_type), registry_path=Path(registry_path))
    live_state = build_live_seat_runtime_state(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        symbol_to_df=dict(symbol_to_df),
        ranked_symbols=list(ranked_symbols or []),
        owned_symbol_positions=dict(owned_symbol_positions or {}),
        portfolio_context=(dict(portfolio_context) if isinstance(portfolio_context, dict) else None),
        seat_symbol_count=int(bundle.get("seat_symbol_count") or _DEFAULT_SEAT_SYMBOL_COUNT),
    )
    if str(live_state.get("status") or "") != "ready":
        raise TraderRlServingRuntimeError(str(live_state.get("reason") or "live_state_not_ready"))
    active_symbols = list(live_state.get("active_symbols") or [])
    missing_frames = [str(sym) for sym in active_symbols if str(sym) not in symbol_to_df]
    if missing_frames:
        raise TraderRlServingRuntimeError(f"missing_symbol_frames:{','.join(missing_frames)}")
    prediction = _predict_live_target_position_ratios(
        bundle=dict(bundle),
        active_symbols=list(active_symbols),
        live_state=dict(live_state),
        symbol_to_df={str(sym): symbol_to_df[str(sym)] for sym in active_symbols},
    )
    projection = dict(live_state.get("projection") or {})
    dropped_ranked_symbols = [str(sym) for sym in (projection.get("dropped_ranked_symbols") or []) if str(sym).strip()]
    projection["dropped_ranked_score_sum"] = float(
        round(sum(float(effective_scores.get(str(sym), 0.0) or 0.0) for sym in dropped_ranked_symbols), 6)
    )
    projection["dropped_ranked_score_max"] = float(
        max((float(effective_scores.get(str(sym), 0.0) or 0.0) for sym in dropped_ranked_symbols), default=0.0)
    )
    projection["dropped_ranked_symbols_examples"] = [
        {
            "symbol": str(sym),
            "effective_selection_score": float(effective_scores.get(str(sym), 0.0) or 0.0),
            "selection_score_raw": float(selection_scores_raw.get(str(sym), 0.0) or 0.0),
        }
        for sym in dropped_ranked_symbols[:5]
    ]
    rows: list[dict[str, Any]] = []
    manifest_path = str(bundle.get("manifest_path") or "")
    training_run_id = str(Path(manifest_path).parent.name) if manifest_path else ""
    for slot_row in list(prediction.get("slot_rows") or []):
        sym = str(slot_row.get("symbol") or "")
        position_row = (live_state.get("position_rows") or {}).get(sym) if isinstance(live_state.get("position_rows"), dict) else {}
        current_position = float((position_row or {}).get("current_position_ratio") or 0.0)
        target_position = float(slot_row.get("target_position") or 0.0)
        delta_target = float(target_position - current_position)
        sellable_shares = float((position_row or {}).get("sellable_shares") or 0.0)
        has_position = bool((position_row or {}).get("has_position"))
        approved_buying_power = float(live_state.get("approved_buying_power") or 0.0)
        deployable_cash = float(live_state.get("deployable_cash") or 0.0)
        seat_budget_ok = bool(
            approved_buying_power > 0.0
            and deployable_cash > 0.0
        )
        if delta_target > 0.0025:
            action_hint = "buy" if seat_budget_ok else "hold"
        elif delta_target < -0.0025:
            action_hint = "reduce" if target_position > 0.0 and sellable_shares > 0.0 else ("sell" if sellable_shares > 0.0 else "hold")
        else:
            action_hint = "hold"
        runtime_cap = float(max(1e-6, float(slot_row.get("runtime_max_position_size") or 0.0)))
        target_raw = float(min(1.0, max(0.0, target_position / runtime_cap)))
        current_raw = float(min(1.0, max(0.0, current_position / runtime_cap)))
        delta_raw = float(min(1.0, abs(delta_target) / runtime_cap))
        effective_sel = float(_clamp01(effective_scores.get(sym, 0.0)))
        amplitude = float(max(target_raw, current_raw, delta_raw))
        confidence = float(_clamp01(max(0.25 + 0.75 * amplitude, 0.35 + 0.5 * effective_sel if action_hint == "buy" else 0.0)))
        raw_strength = float(max(delta_raw, 0.2 * target_raw) * max(0.35, effective_sel if action_hint == "buy" else confidence))
        budget_block_reason = _derive_budget_block_reason(
            delta_target=float(delta_target),
            approved_buying_power=float(approved_buying_power),
            deployable_cash=float(deployable_cash),
        )
        seat_action_mode = _derive_seat_action_mode(
            action_hint=str(action_hint),
            has_position=bool(has_position),
            seat_budget_ok=bool(seat_budget_ok),
            budget_block_reason=budget_block_reason,
            delta_target=float(delta_target),
            target_position=float(target_position),
        )
        urgency = _derive_urgency(
            action_hint=str(action_hint),
            delta_target=float(delta_target),
            runtime_max_position_size=float(runtime_cap),
            target_position=float(target_position),
            current_position=float(current_position),
            seat_budget_ok=bool(seat_budget_ok),
        )
        rows.append(
            {
                "symbol": str(sym),
                "slot_index": int(slot_row.get("slot_index") or 0),
                "target_position": float(target_position),
                "target_position_ratio_raw": float(slot_row.get("target_position_ratio_raw") or 0.0),
                "target_bucket_id": slot_row.get("target_bucket_id"),
                "current_position": float(current_position),
                "delta_target_position": float(delta_target),
                "action_hint": str(action_hint),
                "seat_action_mode": str(seat_action_mode),
                "seat_state_applied": True,
                "seat_budget_ok": bool(seat_budget_ok),
                "budget_block_reason": str(budget_block_reason) if budget_block_reason else None,
                "approved_buying_power": float(approved_buying_power),
                "deployable_cash": float(deployable_cash),
                "confidence": float(confidence),
                "urgency": float(urgency),
                "urgency_source": "rl_target_gap_v1",
                "raw_strength": float(raw_strength if action_hint != "hold" else 0.0),
                "selection_score_raw": float(selection_scores_raw.get(sym, 0.0) or 0.0),
                "effective_selection_score": float(effective_scores.get(sym, 0.0) or 0.0),
                "has_position": bool(has_position),
                "sellable_shares": float((position_row or {}).get("sellable_shares") or 0.0),
                "locked_shares_today": float((position_row or {}).get("locked_shares_today") or 0.0),
                "avg_cost": float((position_row or {}).get("avg_cost") or 0.0),
                "reasoning": f"rl_incumbent_target(slot={int(slot_row.get('slot_index') or 0)},delta={float(delta_target):.4f})",
                "training_run_id": str(training_run_id or ""),
                "training_manifest_path": str(manifest_path or ""),
                "decision_source": "trader_rl_incumbent_serving",
            }
        )
    return {
        "status": "ready",
        "rows": list(rows),
        "diagnostics": {
            "status": "ready",
            "decision_source": "trader_rl_incumbent_serving",
            "registry_path": str(Path(registry_path).as_posix()),
            "manifest_path": str(bundle.get("manifest_path") or ""),
            "rl_manifest_path": str(bundle.get("manifest_path") or ""),
            "artifact_id": str((bundle.get("entry") or {}).get("artifact_id") or ""),
            "rl_artifact_id": str((bundle.get("entry") or {}).get("artifact_id") or ""),
            "training_run_id": str(training_run_id or ""),
            "observation_schema_version": str((bundle.get("signature") or {}).get("observation_schema_version") or ""),
            "feature_set_id": str((bundle.get("signature") or {}).get("feature_set_id") or ""),
            "env_family": str(bundle.get("env_family") or ""),
            "action_space_family": str(bundle.get("action_space_family") or ""),
            "seat_symbol_count": int(bundle.get("seat_symbol_count") or 0),
            "seat_symbol_count_source": str(bundle.get("seat_symbol_count_source") or ""),
            "signature_summary": dict(bundle.get("signature_summary") or {}),
            "rl_signature_summary": dict(bundle.get("signature_summary") or {}),
            "projection": dict(projection),
            "active_symbols": list(active_symbols),
            "live_total_capital_estimate": float(live_state.get("total_capital_estimate") or 0.0),
            "live_balance_cash": float(live_state.get("balance_cash") or 0.0),
            "deployable_cash": float(live_state.get("deployable_cash") or 0.0),
            "approved_buying_power": float(live_state.get("approved_buying_power") or 0.0),
            "observation_feature_count": int(prediction.get("observation_feature_count") or 0),
            "action_counts": {
                "buy": int(sum(1 for row in rows if str(row.get("action_hint")) == "buy")),
                "reduce": int(sum(1 for row in rows if str(row.get("action_hint")) == "reduce")),
                "sell": int(sum(1 for row in rows if str(row.get("action_hint")) == "sell")),
                "hold": int(sum(1 for row in rows if str(row.get("action_hint")) == "hold")),
            },
            "seat_action_mode_counts": {
                "active_buy": int(sum(1 for row in rows if str(row.get("seat_action_mode")) == "active_buy")),
                "blocked": int(sum(1 for row in rows if str(row.get("seat_action_mode")) == "blocked")),
                "held_keep": int(sum(1 for row in rows if str(row.get("seat_action_mode")) == "held_keep")),
                "held_reduce": int(sum(1 for row in rows if str(row.get("seat_action_mode")) == "held_reduce")),
                "held_exit": int(sum(1 for row in rows if str(row.get("seat_action_mode")) == "held_exit")),
            },
        },
    }
