"""
Path: zservices/training/rl_training_runtime.py
File: rl_training_runtime.py
Role: Trader RL training runtime (Phase C1)
Notes:
- Local SSOT only; no network I/O.
- Randomness allowed but must be reproducible (seed recorded).
- Produces facts-only artifacts; does not change production trading behavior.

中文说明：
- 主要功能/职责：Trader RL 训练 runtime（Phase C1，二级火箭落地）
- 约束（DESIGN.md）：
  - 严禁触网取数；训练/评估只允许读取本地 SSOT（最小：本地 OHLCV + 交易日历）。
  - 允许训练算法内部随机性，但必须可复现：seed/超参/数据窗口/采样策略必须写入 run manifest（SSOT）。
  - 训练默认不改变生产交易行为：仅产出可回放事实与模型工件指针，后续按 governed artifacts/enforce 推进。
- 训练思想（参考 README 两级火箭）：
  - 二级火箭本批先落地：broad（多股票泛化训练）→ fine（按 trader 候选池/风格适配微调）。
  - 一级火箭（历史 AutoGen 策略孵化链）已退出当前正式主链，不再耦合进 RL 训练语义。
"""

from __future__ import annotations

import copy
import hashlib
import inspect
import json
import logging
import os
import time
import subprocess
import uuid
from dataclasses import asdict, dataclass
from datetime import date, datetime
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

try:
    import gymnasium as gym
    from gymnasium import spaces
except Exception as exc:  # pragma: no cover
    raise RuntimeError("gymnasium is required for rl_training_runtime") from exc

from stable_baselines3 import A2C, PPO
from stable_baselines3.common.base_class import BaseAlgorithm
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv

from config.path_manager import get_path_manager
from share.contracts.cost_assumptions_contract import (
    build_a_share_rate_only_fee_assumptions,
    build_a_share_reward_fee_assumptions,
    build_env_cost_proxy_snapshot,
    estimate_a_share_trade_fee_reward,
    estimate_a_share_trade_fee_rate_only,
)
from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_REWARD_MODE_FORMAL,
    RL_REWARD_MODE_LEGACY,
    RL_REWARD_MODE_LOG_RETURN,
    RL_REWARD_MODE_NET_FEE,
    get_rl_observation_schema_lifecycle,
)
from share.types.core.base_enums import AuditLevel
from share.utils.runtime_parse_utils import normalize_trader_type, read_json_dict, safe_float, safe_int, safe_str
from share.utils.tradability_checks import check_tradability_from_snapshot
from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot
from zinfra.base.audit import AuditAction, audit_logger, generate_trace_id
from zinfra.persistence.model_artifact_store import ModelArtifactStore
from zinfra.persistence.model_artifact_utils import find_best_incumbent_model
from zinfra.utils.process_lock import ProcessLockBusy, try_acquire_process_lock
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.training.rl_training_runtime_observation import (
    _ACTION_SPACE_VERSION_V1,
    _CONTINUOUS_ACTION_EDGE_EPSILON,
    _DEFAULT_SEAT_SYMBOL_COUNT,
    _LEGACY_ACTION_SPACE_FAMILY_ID,
    _LEGACY_ENV_FAMILY_ID,
    _OBS_BUILDER_ID,
    _SEAT_ACTION_SPACE_PROJECTION_MODE,
    _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    _SEAT_ENV_FAMILY_ID,
    _SEAT_OBS_BUILDER_ID,
    _SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES,
    _SEAT_SUMMARY_FEATURE_NAMES,
    _SEAT_TARGET_POSITION_BUCKETS,
    _build_action_space_identity,
    _build_observation_profile_effective_id,
    _build_runtime_observation_contract,
    _normalize_action_space_family_id,
    _normalize_env_family_id,
    _normalize_seat_target_position_buckets,
    _resolve_action_space_family,
    _resolve_env_family,
    _resolve_observation_profile,
)
from zservices.training.serving_model_snapshots import sync_rl_serving_model_snapshots_for_trader
from zservices.training.rl_training_runtime_market_env import (
    _attach_market_env_feature_frame_to_symbol_map,
    _build_market_env_feature_frame_for_symbol_map,
)
from zservices.training.rl_training_runtime_schedule import (
    build_repeat_candidate_report_from_training_result as _build_repeat_candidate_report_from_training_result,
    build_training_schedule_arrangement_summary as _build_training_schedule_arrangement_summary,
    normalize_repeat_selection_mode as _normalize_repeat_selection_mode,
    normalize_training_schedule_mode as _normalize_training_schedule_mode,
    resolve_training_repeat_selection_mode as _resolve_training_repeat_selection_mode,
    resolve_training_repeat_runs as _resolve_training_repeat_runs,
    resolve_training_repeat_seed_stride as _resolve_training_repeat_seed_stride,
)

logger = logging.getLogger(__name__)

_RL_TRAINING_PREPARED_CACHE_MAX_SIZE_MB = {
    "ohlcv_parsed": 256,
    "ohlcv_window": 512,
}
_RL_TRAINING_PREPARED_CACHE_KEEP_TARGET_RATIO = 0.8
_RL_TRAINING_PREPARED_CACHE_PRUNE_INTERVAL_SECONDS = 120.0
_RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT: dict[str, float] = {}


_OPTIMIZATION_LANE_LABELS = {
    "baseline": "基线续训",
    "algo_tune": "算法调优",
    "reward_candidate": "奖励候选",
}
_FORMAL_RISK_PRESSURE_REWARD_SCALE_CAP = 0.25
_ALGO_OVERRIDE_ALLOWED_KEYS = (
    "gamma",
    "ent_coef",
    "learning_rate",
    "gae_lambda",
    "vf_coef",
    "max_grad_norm",
    "n_steps",
    "batch_size",
    "clip_range",
)
_VECTOR_ENV_ALLOWED_BACKENDS = ("dummy", "subproc")
_VECTOR_ENV_ALLOWED_MODES = ("disabled", "diagnostic_only", "active")
_BROAD_HOLDOUT_RATIO = 0.2
_BROAD_HOLDOUT_STRATEGY = "seeded_ratio_split_v1"
_FORMAL_HOLDING_COUNT_PENALTY_COEF_CAP = 0.01


def _normalize_reward_mode(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return RL_REWARD_MODE_FORMAL
    low = raw.lower()
    if low in ("log_return", "logreturn", "a1"):
        return RL_REWARD_MODE_LOG_RETURN
    if low in ("log_return_net_fee", "logreturn_net_fee", "net_fee", "net_of_fee", "net-of-fee", "a2"):
        return RL_REWARD_MODE_NET_FEE
    if low in ("legacy_sharpe_like", "legacy", "sharpe_like", "sharpe"):
        return RL_REWARD_MODE_LEGACY
    raise ValueError(f"unsupported_reward_mode:{raw}")


def _reward_mode_uses_rate_only_fee_reward(reward_mode: str) -> bool:
    return _normalize_reward_mode(reward_mode) == RL_REWARD_MODE_NET_FEE


def _estimate_executed_trade_fees_rate_only(trades: list[dict[str, Any]]) -> float:
    assumptions = build_a_share_rate_only_fee_assumptions()
    fee_total = 0.0
    for trade in list(trades or []):
        if not isinstance(trade, dict) or not bool(trade.get("executed")):
            continue
        fee_total += float(
            estimate_a_share_trade_fee_rate_only(
                symbol=str(trade.get("symbol") or ""),
                side=str(trade.get("action") or ""),
                trade_value=float(trade.get("value") or 0.0),
                assumptions=assumptions,
            )
        )
    return float(round(fee_total, 4))


def _estimate_executed_trade_fees_reward(trades: list[dict[str, Any]]) -> float:
    assumptions = build_a_share_reward_fee_assumptions()
    fee_total = 0.0
    for trade in list(trades or []):
        if not isinstance(trade, dict) or not bool(trade.get("executed")):
            continue
        fee_total += float(
            estimate_a_share_trade_fee_reward(
                symbol=str(trade.get("symbol") or ""),
                side=str(trade.get("action") or ""),
                trade_value=float(trade.get("value") or 0.0),
                assumptions=assumptions,
            )
        )
    return float(round(fee_total, 4))


def _build_env_cost_proxy_notes(*, reward_mode: str) -> str:
    mode = _normalize_reward_mode(reward_mode)
    if mode == RL_REWARD_MODE_NET_FEE:
        return (
            "RL env uses fee-aware reward (broker_min5_v1) plus turnover/invalid_action proxy; "
            "slippage remains disabled in formal baseline"
        )
    return "RL env uses proxy costs (turnover/invalid_action); realistic fee model below is diagnostics-only"


def _resolve_optional_fundamental_analyzer(
    *,
    enable_requested: bool,
    fundamental_analyzer: Any | None = None,
    fundamental_config: dict[str, Any] | None = None,
) -> tuple[bool, Any | None, str | None, str]:
    """统一解析训练域可选 FundamentalAnalyzer。

    约束：
    - 正式 RL 训练入口仍由本 runtime 负责决定是否启用历史残留基本面分析器；
    - 初始化失败时必须显式回退到 `enable_fundamental=False`，避免 observation 维度与训练证据漂移；
    - 这里只做训练域兼容解析，不改变正式主链“默认不通过 FundamentalAnalyzer 接入基本面”的结论；
    - 保留这个 helper 的目的，是把历史残留 opt-in 解析集中在 runtime 一处，避免散落多点后再次误接正式主链；
    - 当前已不再保留“runtime 自动初始化旧 analyzer”的任何兼容入口；
    - 返回的 `resolution_mode` 仍保留 `legacy_*` 命名，只为兼容既有测试与历史 manifest 字段。
    """
    enabled = bool(enable_requested)
    analyzer = fundamental_analyzer
    disabled_reason: str | None = None
    if not enabled:
        return False, analyzer, None, "disabled_by_request"
    if analyzer is not None:
        return True, analyzer, None, "legacy_injected_analyzer"
    _ = fundamental_config
    disabled_reason = "fundamental_analyzer_runtime_auto_init_disabled"
    return False, None, disabled_reason, "legacy_runtime_auto_init_disabled"


def _build_fundamental_runtime_metadata(
    *,
    enabled_requested: bool,
    enabled_effective: bool,
    disabled_reason: str | None,
    resolution_mode: str | None,
) -> dict[str, Any]:
    """构建训练 runtime 的基本面留痕摘要。

    说明：
    - 不改变任何训练行为，只把“正式主链默认关闭、这里只是历史残留可选兼容”的事实写清楚；
    - 这些字段首先服务 manifest / handoff / shadow report 的可解释性，不是第二套训练控制入口；
    - `mode` 继续保留旧 `legacy_*` 命名，避免打断既有 manifest / 测试 / 报表读取。
    """
    mode = str(resolution_mode or "disabled_by_request")
    analyzer_source = "disabled"
    if mode == "legacy_injected_analyzer":
        analyzer_source = "historical_injected_analyzer"
    elif mode == "legacy_runtime_auto_init_disabled":
        analyzer_source = "historical_runtime_auto_init_disabled"

    return {
        "enabled_requested": bool(enabled_requested),
        "enabled_effective": bool(enabled_effective),
        "disabled_reason": disabled_reason,
        "mode": mode,
        "mode_note": "legacy_mode_name_retained_for_manifest_compatibility",
        "analyzer_source": analyzer_source,
        "compatibility_boundary": "historical_optional_only",
        "formal_mainline_dependency": "not_required",
        "formal_mainline_default": "disabled",
        "mainline_policy": "default_off_legacy_opt_in",
    }


def _safe_int(v: Any, default: int) -> int:
    return int(safe_int(v, default))


def _instantiate_with_supported_kwargs(factory: Any, /, **kwargs: Any) -> Any:
    """兼容旧 stub/轻量替身：仅传入目标构造器明确支持的 kwargs。"""
    try:
        sig = inspect.signature(factory)
    except Exception:
        return factory(**kwargs)
    params = sig.parameters
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return factory(**kwargs)
    supported = {
        key: value
        for key, value in kwargs.items()
        if key in params and params[key].kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    }
    return factory(**supported)


def _safe_float(v: Any, default: float) -> float:
    return float(safe_float(v, default))


def _normalize_preferred_holding_count_band(
    *,
    seat_symbol_count: int,
    preferred_min: Any,
    preferred_max: Any,
) -> tuple[int | None, int | None]:
    seat_slots = max(1, int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT))
    min_eff = None if preferred_min is None else max(0, min(seat_slots, _safe_int(preferred_min, 0)))
    max_eff = None if preferred_max is None else max(0, min(seat_slots, _safe_int(preferred_max, seat_slots)))
    if min_eff is None and max_eff is None:
        return None, None
    if min_eff is None:
        min_eff = 0
    if max_eff is None:
        max_eff = seat_slots
    if max_eff < min_eff:
        max_eff = int(min_eff)
    return int(min_eff), int(max_eff)


def _split_broad_symbols_for_training(
    *,
    broad_symbols: list[str],
    broad_map: dict[str, pd.DataFrame],
    seed: int,
    holdout_ratio: float = _BROAD_HOLDOUT_RATIO,
) -> dict[str, Any]:
    symbols = [str(sym) for sym in list(broad_symbols or []) if str(sym).strip()]
    ratio_eff = float(max(0.0, min(0.5, float(holdout_ratio or 0.0))))
    if not symbols:
        return {
            "broad_train_symbols": [],
            "broad_train_map": {},
            "holdout_symbols": [],
            "holdout_map": {},
            "holdout_ratio": float(ratio_eff),
            "holdout_strategy": _BROAD_HOLDOUT_STRATEGY,
        }
    holdout_n = max(1, int(len(symbols) * ratio_eff))
    rng = np.random.default_rng(int(seed) + 42)
    holdout_indices = set(rng.choice(len(symbols), size=holdout_n, replace=False))
    holdout_symbols = [sym for idx, sym in enumerate(symbols) if idx in holdout_indices]
    broad_train_symbols = [sym for idx, sym in enumerate(symbols) if idx not in holdout_indices]
    holdout_map = {sym: broad_map[sym] for sym in holdout_symbols if sym in broad_map}
    broad_train_map = {sym: broad_map[sym] for sym in broad_train_symbols if sym in broad_map}
    if not broad_train_map:
        broad_train_symbols = list(symbols)
        holdout_symbols = list(symbols)
        broad_train_map = {sym: broad_map[sym] for sym in broad_train_symbols if sym in broad_map}
        holdout_map = {sym: broad_map[sym] for sym in holdout_symbols if sym in broad_map}
    return {
        "broad_train_symbols": list(broad_train_symbols),
        "broad_train_map": dict(broad_train_map),
        "holdout_symbols": list(holdout_symbols),
        "holdout_map": dict(holdout_map),
        "holdout_ratio": float(ratio_eff),
        "holdout_strategy": _BROAD_HOLDOUT_STRATEGY,
    }


def _safe_str(v: Any) -> str:
    return str(safe_str(v))


def _extract_runtime_risk_meta_from_env(env: Any) -> dict[str, Any]:
    risk_params = getattr(env, "risk_params", {})
    risk_params = risk_params if isinstance(risk_params, dict) else {}
    return {
        "max_position_size": float(max(0.0, min(1.0, _safe_float(risk_params.get("max_position_size"), 0.8)))),
        "buy_step_ratio": float(max(0.0, min(1.0, _safe_float(risk_params.get("buy_step_ratio"), 0.1)))),
        "runtime_state_status": str(getattr(env, "risk_manager_runtime_state_status", "") or "unknown"),
        "runtime_state_error": getattr(env, "risk_manager_runtime_state_error", None),
    }


def _normalize_trader_type(raw: Any, default: str = "stable") -> str:
    return normalize_trader_type(raw, default=default)


def _utc_now_iso() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _git_head() -> str | None:
    try:
        out = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(Path.cwd()))
        return out.decode("utf-8").strip()
    except Exception:
        return None


def _hash_symbols(symbols: list[str]) -> str:
    h = hashlib.md5()
    for s in symbols:
        h.update(str(s).encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    return read_json_dict(path)


def _build_market_env_preflight_summary(
    *,
    symbol_map: dict[str, pd.DataFrame],
    index_symbol: str,
    lookback_days: int,
) -> dict[str, Any]:
    from zservices.market_env.daily_facts_runtime import (
        MARKET_ENV_DAILY_FACTS_LAST_PATH,
        load_market_env_daily_facts_frame,
        resolve_active_market_env_model_context,
    )

    pointer_path = str(MARKET_ENV_DAILY_FACTS_LAST_PATH).replace("\\", "/")
    summary = {
        "ready": False,
        "status": "symbol_map_empty",
        "reason": "symbol_map_empty",
        "index_symbol": str(index_symbol),
        "lookback_days": int(lookback_days),
        "pointer_path": str(pointer_path),
        "data_path": "",
        "schema_version": "",
        "model_version_id": "",
        "feature_profile": "",
        "feature_count": 0,
        "cache_trade_date_max": "",
        "required_range_start": "",
        "required_range_end": "",
    }
    valid_frames = [
        df for df in (symbol_map or {}).values() if isinstance(df, pd.DataFrame) and not df.empty
    ]
    if not valid_frames:
        return summary

    min_dt = min(pd.Timestamp(df.index.min()) for df in valid_frames if isinstance(df.index, pd.DatetimeIndex))
    max_dt = max(pd.Timestamp(df.index.max()) for df in valid_frames if isinstance(df.index, pd.DatetimeIndex))
    start_date = (
        pd.Timestamp(min_dt).normalize() - pd.Timedelta(days=max(90, int(lookback_days) * 2))
    ).strftime("%Y-%m-%d")
    end_date = pd.Timestamp(max_dt).normalize().strftime("%Y-%m-%d")
    summary["required_range_start"] = str(start_date)
    summary["required_range_end"] = str(end_date)

    ctx = resolve_active_market_env_model_context()
    summary["status"] = str(ctx.get("status") or "missing_active_model")
    summary["reason"] = str(ctx.get("reason") or summary["status"])
    summary["model_version_id"] = str(ctx.get("model_version_id") or "")
    summary["feature_profile"] = str(ctx.get("model_feature_profile") or "")
    summary["feature_count"] = int(ctx.get("model_feature_count") or 0)
    if str(ctx.get("status") or "") != "ready":
        return summary

    _, diag = load_market_env_daily_facts_frame(
        index_symbol=str(index_symbol),
        model_version_id=str(ctx.get("model_version_id") or ""),
        lookback_days=int(lookback_days),
        required_start_date=str(start_date),
        required_end_date=str(end_date),
    )
    status = str(diag.get("status") or "missing_cache")
    summary.update(
        {
            "ready": bool(status == "ready"),
            "status": str(status),
            "reason": str(diag.get("reason") or ("" if status == "ready" else status)),
            "schema_version": str(diag.get("schema_version") or ""),
            "pointer_path": str(diag.get("pointer_path") or pointer_path),
            "data_path": str(diag.get("path") or ""),
            "cache_trade_date_max": str(diag.get("trade_date_max") or ""),
        }
    )
    return summary


def _reconcile_market_env_preflight_effective_state(
    *,
    preflight: dict[str, Any] | None,
    frame_diag: dict[str, Any] | None,
) -> dict[str, Any]:
    out = dict(preflight or {})
    diag = frame_diag if isinstance(frame_diag, dict) else {}

    cache_ready = bool(out.get("ready"))
    cache_status = str(out.get("status") or "")
    cache_reason = str(out.get("reason") or "")
    out["cache_ready"] = bool(cache_ready)
    out["cache_status"] = str(cache_status)
    out["cache_reason"] = str(cache_reason)

    effective_source = str(diag.get("cache_source") or "").strip()
    effective_trade_date_min = str(diag.get("feature_trade_date_min") or "").strip()
    effective_trade_date_max = str(diag.get("feature_trade_date_max") or "").strip()
    required_range_start = str(out.get("required_range_start") or "").strip()
    required_range_end = str(out.get("required_range_end") or "").strip()

    def _covers(lower: str, upper: str, req_lower: str, req_upper: str) -> bool:
        if not lower or not upper or not req_lower or not req_upper:
            return False
        return bool(lower <= req_lower and upper >= req_upper)

    effective_ready = bool(
        effective_source
        and _covers(
            effective_trade_date_min,
            effective_trade_date_max,
            required_range_start,
            required_range_end,
        )
    )
    out["effective_source"] = str(effective_source)
    out["effective_trade_date_min"] = str(effective_trade_date_min)
    out["effective_trade_date_max"] = str(effective_trade_date_max)
    out["effective_ready"] = bool(effective_ready)
    out["effective_status"] = "ready" if effective_ready else str(cache_status or "attention")
    out["effective_reason"] = "" if effective_ready else str(cache_reason or out.get("reason") or "")
    return out


def _build_training_repeat_plan(
    *,
    trader_type: str,
    mode: str,
    base_seed: int,
    metadata: dict[str, Any] | None,
    repeat_group_id: str,
) -> list[dict[str, Any]]:
    meta = dict(metadata or {})
    normalized_mode = _normalize_training_schedule_mode(mode or meta.get("schedule_mode") or meta.get("mode"))
    repeat_runs = _resolve_training_repeat_runs(metadata=meta, mode=normalized_mode)
    repeat_seed_stride = _resolve_training_repeat_seed_stride(meta)
    goal_summary = _safe_str(meta.get("schedule_goal_summary") or meta.get("training_arrangement_goal"))
    arrangement_summary = _build_training_schedule_arrangement_summary(
        trader_type=trader_type,
        mode=normalized_mode,
        repeat_runs=repeat_runs,
        repeat_seed_stride=repeat_seed_stride,
        goal_summary=goal_summary,
    )
    plan: list[dict[str, Any]] = []
    for index in range(repeat_runs):
        seed_offset = int(index * repeat_seed_stride)
        seed = int(base_seed + seed_offset)
        run_meta = dict(meta)
        repeat_selection_mode = _resolve_training_repeat_selection_mode(
            metadata=meta,
            mode=normalized_mode,
            repeat_index=int(index + 1),
        )
        run_meta["seed"] = int(seed)
        run_meta["schedule_mode"] = str(normalized_mode)
        run_meta["mode"] = str(normalized_mode)
        run_meta["repeat_index"] = int(index + 1)
        run_meta["repeat_total"] = int(repeat_runs)
        run_meta["repeat_seed_offset"] = int(seed_offset)
        run_meta["repeat_seed_stride"] = int(repeat_seed_stride)
        run_meta["repeat_selection_mode"] = str(repeat_selection_mode)
        run_meta["repeat_group_id"] = str(repeat_group_id)
        run_meta["schedule_execution_context"] = f"{normalized_mode}_repeat_{index + 1}_of_{repeat_runs}"
        run_meta["training_schedule_arrangement"] = {
            "mode": str(normalized_mode),
            "trader_type": str(_normalize_trader_type(trader_type)),
            "repeat_runs": int(repeat_runs),
            "repeat_seed_stride": int(repeat_seed_stride),
            "repeat_selection_mode": str(repeat_selection_mode),
            "repeat_group_id": str(repeat_group_id),
            "base_seed": int(base_seed),
            "goal_summary": str(goal_summary),
            "summary_line": str(arrangement_summary),
        }
        run_meta["training_schedule_arrangement_summary"] = str(arrangement_summary)
        plan.append(
            {
                "repeat_index": int(index + 1),
                "repeat_total": int(repeat_runs),
                "repeat_seed_offset": int(seed_offset),
                "repeat_seed_stride": int(repeat_seed_stride),
                "seed": int(seed),
                "repeat_selection_mode": str(repeat_selection_mode),
                "repeat_group_id": str(repeat_group_id),
                "schedule_execution_context": str(run_meta["schedule_execution_context"]),
                "extra_metadata": run_meta,
            }
        )
    return plan


def _assert_formal_schedule_does_not_use_legacy_env_family(
    *,
    meta: dict[str, Any],
    trigger: str,
) -> None:
    """正式 training_schedule 调度禁止回退到 legacy 单票环境。

    说明：
    - 当前正式默认训练主链已经固定为 `seat_portfolio_v1`；
    - `single_symbol_episode_v1` 只允许继续承担历史兼容/回归/旧研究职责；
    - 因此只要是正式 schedule 驱动的训练任务，就不能静默掉回 legacy env family。
    """
    env_family = _normalize_env_family_id(meta.get("env_family"))
    if str(env_family) != _LEGACY_ENV_FAMILY_ID:
        return

    schedule_source = str(meta.get("schedule_source") or "").strip().lower()
    schedule_trigger = str(meta.get("training_schedule_trigger_source") or "").strip().lower()
    trigger_effective = str(trigger or "").strip().lower()
    formal_schedule_triggers = {
        "training_schedule_runner",
        "weekly_env_training_workflow",
    }
    is_formal_schedule = bool(
        schedule_source == "training_schedule.json"
        or schedule_trigger in formal_schedule_triggers
        or trigger_effective in formal_schedule_triggers
    )
    if not is_formal_schedule:
        return

    raise ValueError(
        "legacy_env_family_not_allowed_for_formal_schedule:"
        f"{env_family}"
    )


def _extract_repeat_quality_gate_passed(result: dict[str, Any] | None) -> bool | None:
    if not isinstance(result, dict):
        return None
    compare = (result.get("metrics") or {}).get("compare") if isinstance(result.get("metrics"), dict) else {}
    compare = compare if isinstance(compare, dict) else {}
    challenger = compare.get("challenger_summary") if isinstance(compare.get("challenger_summary"), dict) else {}
    if isinstance(challenger.get("quality_gate_passed"), bool):
        return bool(challenger.get("quality_gate_passed"))
    promotion = result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}
    promotion_challenger = (
        promotion.get("challenger_compare_summary")
        if isinstance(promotion.get("challenger_compare_summary"), dict)
        else {}
    )
    if isinstance(promotion_challenger.get("quality_gate_passed"), bool):
        return bool(promotion_challenger.get("quality_gate_passed"))
    return None


def _extract_repeat_evidence_gate_passed(result: dict[str, Any] | None) -> bool | None:
    if not isinstance(result, dict):
        return None
    evidence = result.get("evidence_gate") if isinstance(result.get("evidence_gate"), dict) else {}
    if isinstance(evidence.get("passed"), bool):
        return bool(evidence.get("passed"))
    compare = (result.get("metrics") or {}).get("compare") if isinstance(result.get("metrics"), dict) else {}
    compare = compare if isinstance(compare, dict) else {}
    challenger = compare.get("challenger_summary") if isinstance(compare.get("challenger_summary"), dict) else {}
    if isinstance(challenger.get("evidence_gate_passed"), bool):
        return bool(challenger.get("evidence_gate_passed"))
    return None


def _summarize_training_repeat_results(
    *,
    repeat_plan: list[dict[str, Any]] | None,
    repeat_results: list[dict[str, Any]] | None,
    primary_repeat_index: int = 1,
) -> dict[str, Any]:
    plan = [item for item in list(repeat_plan or []) if isinstance(item, dict)]
    results = [item for item in list(repeat_results or []) if isinstance(item, dict)]
    planned = int(len(plan))
    completed = int(len(results))
    first_plan = plan[0] if plan else {}
    latest = results[-1] if results else {}
    primary = next(
        (
            item
            for item in results
            if int(item.get("repeat_index") or 0) == int(primary_repeat_index)
        ),
        (results[0] if results else {}),
    )
    success_count = 0
    quality_count = 0
    evidence_count = 0
    promoted_count = 0
    run_ids: list[str] = []
    best_repeat_index = 0
    best_repeat_run_id = ""
    best_repeat_net5: float | None = None
    best_rank: tuple[int, int, int, float, float, float] | None = None
    repeat_selection_modes: list[str] = []
    for item in results:
        result = item.get("result") if isinstance(item.get("result"), dict) else {}
        if bool(result.get("success")):
            success_count += 1
        if _extract_repeat_quality_gate_passed(result) is True:
            quality_count += 1
        if _extract_repeat_evidence_gate_passed(result) is True:
            evidence_count += 1
        promotion = result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}
        if str(promotion.get("decision") or "") == "promote":
            promoted_count += 1
        run_id = _safe_str(result.get("run_id"))
        if run_id:
            run_ids.append(run_id)
        selection_mode = _normalize_repeat_selection_mode(item.get("repeat_selection_mode"))
        if selection_mode not in repeat_selection_modes:
            repeat_selection_modes.append(selection_mode)
        candidate = _build_repeat_candidate_report_from_training_result(
            trader_type=str(result.get("trader_type") or ""),
            result=result,
        )
        metrics = candidate.get("metrics") if isinstance(candidate.get("metrics"), dict) else {}
        compare_score = candidate.get("compare_score")
        profitability_after_fee = metrics.get("profitability_after_fee")
        profitability = metrics.get("profitability_mean")
        rank = (
            1 if bool(candidate.get("artifact_id")) and bool(candidate.get("manifest_path")) else 0,
            1 if candidate.get("quality_gate_passed") is True else 0,
            1 if candidate.get("evidence_gate_passed") is True else 0,
            float(compare_score if isinstance(compare_score, (int, float)) else float("-inf")),
            float(profitability_after_fee if isinstance(profitability_after_fee, (int, float)) else float("-inf")),
            float(profitability if isinstance(profitability, (int, float)) else float("-inf")),
        )
        if best_rank is None or rank >= best_rank:
            best_rank = rank
            best_repeat_index = int(item.get("repeat_index") or 0)
            best_repeat_run_id = str(run_id or "")
            best_repeat_net5 = (
                float(profitability_after_fee) if isinstance(profitability_after_fee, (int, float)) else None
            )
    return {
        "repeat_runs_planned": int(planned),
        "repeat_runs_completed": int(completed),
        "repeat_seed_stride": int(first_plan.get("repeat_seed_stride") or 0),
        "repeat_group_id": str(first_plan.get("repeat_group_id") or ""),
        "base_seed": int(first_plan.get("seed") or 0) if first_plan else None,
        "primary_repeat_index": int(primary.get("repeat_index") or (1 if results else primary_repeat_index)),
        "primary_run_id": str(((primary.get("result") or {}).get("run_id") or "")) if primary else "",
        "primary_repeat_selection_mode": _normalize_repeat_selection_mode(primary.get("repeat_selection_mode")),
        "latest_run_id": str(((latest.get("result") or {}).get("run_id") or "")) if latest else "",
        "latest_repeat_index": int(latest.get("repeat_index") or 0) if latest else 0,
        "latest_repeat_selection_mode": _normalize_repeat_selection_mode(latest.get("repeat_selection_mode")),
        "best_repeat_index": int(best_repeat_index),
        "best_repeat_run_id": str(best_repeat_run_id),
        "best_repeat_net5": float(best_repeat_net5) if best_repeat_net5 is not None else None,
        "repeat_selection_modes": list(repeat_selection_modes),
        "successful_runs": int(success_count),
        "quality_gate_passed_runs": int(quality_count),
        "evidence_gate_passed_runs": int(evidence_count),
        "promoted_runs": int(promoted_count),
        "run_ids": list(run_ids),
    }


def _default_algo_learning_rate(algo_cls: type[BaseAlgorithm]) -> float:
    if algo_cls is A2C:
        return 7e-4
    return 3e-4


def _build_algo_override_contract(
    *,
    trader_type: str,
    algo_cls: type[BaseAlgorithm],
    overrides: dict[str, Any] | None,
) -> dict[str, Any]:
    requested = dict(overrides or {})
    return {
        "trader_type": str(_normalize_trader_type(trader_type)),
        "algo_name": str(getattr(algo_cls, "__name__", "") or ""),
        "allowed_keys": list(_ALGO_OVERRIDE_ALLOWED_KEYS),
        "requested_keys": sorted(str(k) for k in requested.keys()),
        "accepted_keys": [],
        "accepted_overrides": {},
        "rejected_overrides": {},
        "status": "no_overrides" if not requested else "pending",
    }


def _build_model_compatibility_signature(
    *,
    trader_type: str,
    observation_contract: dict[str, Any],
    action_space_identity: dict[str, Any],
    algo_cls: type[BaseAlgorithm],
    policy_arch: str = "MlpPolicy",
) -> dict[str, Any]:
    return {
        "trader_type": str(trader_type),
        "observation_schema_version": str(observation_contract.get("schema_version") or ""),
        "feature_set_id": str(observation_contract.get("feature_set_id") or ""),
        "observation_feature_count": int(observation_contract.get("feature_count") or 0),
        "env_family": str(observation_contract.get("env_family") or ""),
        "seat_symbol_count": int(observation_contract.get("seat_symbol_count") or 0),
        "action_space_family": str(action_space_identity.get("family") or ""),
        "action_space_version": str(action_space_identity.get("version") or ""),
        "action_space_projection_mode": str(action_space_identity.get("projection_mode") or ""),
        "policy_arch": str(policy_arch),
        "algo": str(getattr(algo_cls, "__name__", "")),
    }


def _build_observation_runtime_consistency_entry(
    *,
    stage: str,
    observation_contract: dict[str, Any],
    observation_shape: Any,
    source: str,
) -> dict[str, Any]:
    expected_feature_count = int(observation_contract.get("feature_count") or 0)
    shape_tuple = tuple(int(x) for x in (tuple(observation_shape) if observation_shape is not None else ()))
    actual_feature_count = int(shape_tuple[0]) if len(shape_tuple) == 1 else None
    status = "ok" if expected_feature_count > 0 and actual_feature_count == expected_feature_count else "mismatch"
    return {
        "stage": str(stage),
        "source": str(source),
        "status": str(status),
        "expected_feature_count": int(expected_feature_count),
        "actual_feature_count": int(actual_feature_count) if actual_feature_count is not None else None,
        "actual_observation_shape": list(shape_tuple),
    }


def _assert_env_matches_observation_contract(
    *,
    stage: str,
    observation_contract: dict[str, Any],
    env: Any,
) -> dict[str, Any]:
    observation_space = getattr(env, "observation_space", None)
    observation_shape = tuple(getattr(observation_space, "shape", ()) or ())
    diag = _build_observation_runtime_consistency_entry(
        stage=str(stage),
        observation_contract=observation_contract,
        observation_shape=observation_shape,
        source="env.observation_space",
    )
    if str(diag.get("status") or "") != "ok":
        raise RuntimeError(
            "observation_contract_env_mismatch:"
            f"stage={stage}:"
            f"expected_feature_count={diag.get('expected_feature_count')}:"
            f"actual_observation_shape={tuple(diag.get('actual_observation_shape') or [])}"
        )
    return diag


def _assert_observation_vector_matches_contract(
    *,
    stage: str,
    observation_contract: dict[str, Any],
    observation: Any,
    source: str,
) -> dict[str, Any]:
    arr = np.asarray(observation)
    observation_shape = tuple(int(x) for x in tuple(arr.shape))
    expected_feature_count = int(observation_contract.get("feature_count") or 0)
    actual_feature_count = int(observation_shape[-1]) if len(observation_shape) >= 1 else None
    status = "ok" if expected_feature_count > 0 and actual_feature_count == expected_feature_count else "mismatch"
    diag = {
        "stage": str(stage),
        "source": str(source),
        "status": str(status),
        "expected_feature_count": int(expected_feature_count),
        "actual_feature_count": int(actual_feature_count) if actual_feature_count is not None else None,
        "actual_observation_shape": list(observation_shape),
    }
    if str(status) != "ok":
        raise RuntimeError(
            "observation_contract_vector_mismatch:"
            f"stage={stage}:"
            f"expected_feature_count={expected_feature_count}:"
            f"actual_observation_shape={observation_shape}"
        )
    return diag


def _build_incumbent_registry_path(runtime_dir: Path) -> Path:
    return runtime_dir / "trader_rl_incumbent_registry.json"


def _build_bootstrap_incumbent_registry_path(runtime_dir: Path) -> Path:
    return runtime_dir / "trader_rl_bootstrap_incumbent_registry.json"


def _load_incumbent_registry(path: Path) -> dict[str, Any]:
    payload = _read_json_dict(path)
    if isinstance(payload, dict):
        payload.setdefault("schema_version", 1)
        payload.setdefault("incumbents", {})
        return payload
    return {"schema_version": 1, "updated_at_utc": None, "incumbents": {}}


def _load_bootstrap_incumbent_registry(path: Path) -> dict[str, Any]:
    payload = _read_json_dict(path)
    if isinstance(payload, dict):
        payload.setdefault("schema_version", 1)
        payload.setdefault("incumbents", {})
        return payload
    return {"schema_version": 1, "updated_at_utc": None, "incumbents": {}}


def _write_incumbent_registry(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _write_bootstrap_incumbent_registry(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _build_incumbent_registry_lock_path(runtime_dir: Path) -> Path:
    return runtime_dir / "tmp" / "locks" / "trader_rl_incumbent_registry.lock"


def _build_bootstrap_incumbent_registry_lock_path(runtime_dir: Path) -> Path:
    return runtime_dir / "tmp" / "locks" / "trader_rl_bootstrap_incumbent_registry.lock"


def _acquire_runtime_process_lock_with_retry(
    *,
    path: Path,
    timeout_seconds: float = 30.0,
    poll_seconds: float = 0.1,
) -> Any:
    deadline = time.monotonic() + max(float(timeout_seconds), 0.0)
    last_path = str(path.as_posix())
    while True:
        lock = try_acquire_process_lock(path=last_path)
        if lock is not None:
            return lock
        if time.monotonic() >= deadline:
            raise ProcessLockBusy(f"process_lock_busy:{last_path}")
        time.sleep(max(float(poll_seconds), 0.01))


def _signature_matches(candidate: dict[str, Any], required_signature: dict[str, Any] | None) -> bool:
    if not isinstance(required_signature, dict) or not required_signature:
        return True
    for key, expected in required_signature.items():
        if expected in (None, "", [], {}):
            continue
        if candidate.get(key) != expected:
            return False
    return True


def _resolve_compare_config(meta: dict[str, Any]) -> dict[str, Any]:
    weights_raw = meta.get("compare_score_weights") if isinstance(meta.get("compare_score_weights"), dict) else {}
    weights = {
        "profitability": _safe_float(weights_raw.get("profitability"), 0.35),
        "risk_adjusted_return": _safe_float(weights_raw.get("risk_adjusted_return"), 0.30),
        "max_drawdown": _safe_float(weights_raw.get("max_drawdown"), 0.20),
        "win_rate": _safe_float(weights_raw.get("win_rate"), 0.10),
        "trade_win_rate": _safe_float(weights_raw.get("trade_win_rate"), 0.0),
        "turnover_cost": _safe_float(weights_raw.get("turnover_cost"), 0.05),
    }
    return {
        "weights": weights,
        "min_improvement_threshold": _safe_float(meta.get("min_improvement_threshold"), 0.02),
        "max_drawdown_degrade_tolerance": _safe_float(meta.get("max_drawdown_degrade_tolerance"), 0.02),
        "turnover_cost_degrade_tolerance": _safe_float(meta.get("turnover_cost_degrade_tolerance"), 0.002),
    }


def _build_compare_formula_payload(compare_cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "weighted_score_v1",
        "weights": dict(compare_cfg.get("weights") or {}),
        "win_rate_metric_name": "positive_day_rate",
        "trade_win_rate_metric_name": "trade_win_rate",
        "min_improvement_threshold": float(compare_cfg.get("min_improvement_threshold") or 0.0),
        "max_drawdown_degrade_tolerance": float(compare_cfg.get("max_drawdown_degrade_tolerance") or 0.0),
        "turnover_cost_degrade_tolerance": float(compare_cfg.get("turnover_cost_degrade_tolerance") or 0.0),
    }


def _normalize_optimization_lane(raw: Any) -> str:
    lane = _safe_str(raw).lower()
    if lane in _OPTIMIZATION_LANE_LABELS:
        return lane
    return "baseline"


def _build_optimization_summary_line(
    *,
    lane: str,
    pack_id: str,
    compare_baseline_run_id: str | None,
    compare_baseline_artifact_id: str | None,
) -> str:
    label = str(_OPTIMIZATION_LANE_LABELS.get(str(lane), "基线续训"))
    parts = [f"优化类型={label}", f"优化包={str(pack_id)}"]
    baseline_run_id = _safe_str(compare_baseline_run_id)
    baseline_artifact_id = _safe_str(compare_baseline_artifact_id)
    if baseline_run_id:
        parts.append(f"对照基线={baseline_run_id}")
    elif baseline_artifact_id:
        parts.append(f"对照基线工件={baseline_artifact_id}")
    else:
        parts.append("对照基线=无 incumbent（首轮冷启动）")
    return "｜".join(parts)


def _build_selection_reuse_summary_line(
    *,
    selection_reuse_run_id: str | None,
    selection_reuse_required: bool,
) -> str:
    run_id = _safe_str(selection_reuse_run_id)
    if run_id:
        return f"选股池=复用 run_id={run_id}"
    if selection_reuse_required:
        return "选股池=要求复用，但未提供 run_id"
    return "选股池=独立采样"


def _resolve_optimization_context(
    *,
    meta: dict[str, Any],
    trader_type: str,
    as_of_date: str | None,
    incumbent_candidate: dict[str, Any] | None,
    incumbent_source: str,
) -> dict[str, Any]:
    lane = _normalize_optimization_lane(meta.get("optimization_lane"))
    pack_id = _safe_str(meta.get("optimization_pack_id")) or f"{lane}__{str(trader_type)}__{str(as_of_date or 'unknown')}"
    explicit_baseline_run_id = _safe_str(meta.get("compare_baseline_run_id"))
    explicit_baseline_artifact_id = _safe_str(meta.get("compare_baseline_artifact_id"))
    baseline_manifest_path = _safe_str(meta.get("compare_baseline_manifest_path"))
    selection_reuse_run_id = _safe_str(meta.get("selection_reuse_run_id"))
    selection_reuse_required = bool(meta.get("selection_reuse_required"))
    baseline_source = "none"
    baseline_run_id = explicit_baseline_run_id
    baseline_artifact_id = explicit_baseline_artifact_id
    if baseline_run_id or baseline_artifact_id:
        baseline_source = "explicit_metadata"
        if (
            selection_reuse_required
            and selection_reuse_run_id
            and baseline_run_id
            and selection_reuse_run_id == baseline_run_id
        ):
            baseline_source = "selection_reuse_control"
    else:
        incumbent = dict(incumbent_candidate or {}) if isinstance(incumbent_candidate, dict) else {}
        baseline_artifact_id = _safe_str(incumbent.get("artifact_id"))
        baseline_manifest_path = _safe_str(incumbent.get("manifest_path"))
        incumbent_manifest = _read_json_dict(Path(baseline_manifest_path)) if baseline_manifest_path else None
        baseline_run_id = _safe_str((incumbent_manifest or {}).get("run_id"))
        baseline_source = str(incumbent_source or "none")
    summary_line = _build_optimization_summary_line(
        lane=str(lane),
        pack_id=str(pack_id),
        compare_baseline_run_id=(baseline_run_id or None),
        compare_baseline_artifact_id=(baseline_artifact_id or None),
    )
    selection_reuse_summary_line = _build_selection_reuse_summary_line(
        selection_reuse_run_id=(selection_reuse_run_id or None),
        selection_reuse_required=bool(selection_reuse_required),
    )
    return {
        "facts_only": True,
        "optimization_lane": str(lane),
        "optimization_lane_label": str(_OPTIMIZATION_LANE_LABELS.get(str(lane), "基线续训")),
        "optimization_pack_id": str(pack_id),
        "compare_baseline_run_id": (str(baseline_run_id) if baseline_run_id else None),
        "compare_baseline_artifact_id": (str(baseline_artifact_id) if baseline_artifact_id else None),
        "compare_baseline_manifest_path": (str(baseline_manifest_path) if baseline_manifest_path else None),
        "compare_baseline_source": str(baseline_source or "none"),
        "optimization_summary_line": str(summary_line),
        "selection_reuse_run_id": (str(selection_reuse_run_id) if selection_reuse_run_id else None),
        "selection_reuse_required": bool(selection_reuse_required),
        "selection_reuse_summary_line": str(selection_reuse_summary_line),
    }


def _build_eval_compare_summary(
    *,
    eval_metrics: dict[str, Any],
    quality_passed: bool,
    evidence_gate: dict[str, Any],
) -> dict[str, Any]:
    eval_metrics = eval_metrics if isinstance(eval_metrics, dict) else {}
    cost_diag = eval_metrics.get("cost_diagnostics") if isinstance(eval_metrics.get("cost_diagnostics"), dict) else {}
    action_diag = eval_metrics.get("action_diagnostics") if isinstance(eval_metrics.get("action_diagnostics"), dict) else {}
    fee_ratio = (
        cost_diag.get("estimated_fees_ratio_of_notional")
        if isinstance(cost_diag.get("estimated_fees_ratio_of_notional"), dict)
        else {}
    )
    errors: list[str] = []
    notes: list[str] = []
    turnover_cost_ratio = 0.0
    turnover_cost_ratio_source = "default_zero_missing_cost_diagnostics"
    try:
        fee_ratio_value = fee_ratio.get("realistic_with_min_commission") if isinstance(fee_ratio, dict) else None
        if fee_ratio_value is None:
            errors.append("turnover_cost_ratio_missing_from_cost_diagnostics")
        else:
            turnover_cost_ratio = float(fee_ratio_value)
            turnover_cost_ratio_source = (
                "cost_diagnostics.estimated_fees_ratio_of_notional.realistic_with_min_commission"
            )
    except Exception as exc:
        errors.append(f"turnover_cost_ratio_parse_failed:{exc}")
    cost_diag_status = str(cost_diag.get("status") or ("missing" if not cost_diag else "ready"))
    cost_diag_errors = [str(x) for x in list(cost_diag.get("errors") or []) if str(x)]
    action_diag_state = (
        action_diag.get("diagnostics_state")
        if isinstance(action_diag.get("diagnostics_state"), dict)
        else {}
    )
    action_diag_status = str(
        action_diag_state.get("status")
        or action_diag.get("status")
        or ("missing" if not action_diag else "ready")
    )
    action_diag_errors = [str(x) for x in list(action_diag.get("errors") or []) if str(x)]
    if cost_diag_status not in {"ready", "not_applicable"}:
        notes.append(f"cost_diagnostics_status={cost_diag_status}")
    if action_diag_status not in {"ready", "not_applicable"}:
        notes.append(f"action_diagnostics_status={action_diag_status}")
    profitability_after_fee = None
    profitability_after_fee_source = "missing"
    try:
        profitability_after_fee_raw = eval_metrics.get("profitability_after_fee")
        if isinstance(profitability_after_fee_raw, (int, float)):
            profitability_after_fee = float(profitability_after_fee_raw)
            profitability_after_fee_source = "eval_metrics.profitability_after_fee"
        else:
            profitability_after_fee_estimate = (
                eval_metrics.get("profitability_after_fee_estimate")
                if isinstance(eval_metrics.get("profitability_after_fee_estimate"), dict)
                else {}
            )
            profitability_after_fee_est = (
                profitability_after_fee_estimate.get("realistic_with_min_commission")
                if isinstance(profitability_after_fee_estimate, dict)
                else None
            )
            if isinstance(profitability_after_fee_est, (int, float)):
                profitability_after_fee = float(profitability_after_fee_est)
                profitability_after_fee_source = (
                    "eval_metrics.profitability_after_fee_estimate.realistic_with_min_commission"
                )
    except Exception as exc:
        errors.append(f"profitability_after_fee_parse_failed:{exc}")
    status = (
        "degraded"
        if (
            errors
            or cost_diag_status not in {"ready", "not_applicable"}
            or action_diag_status not in {"ready", "not_applicable"}
        )
        else "ready"
    )
    return {
        "profitability_mean": float(eval_metrics.get("profitability_mean") or 0.0),
        "profitability_after_fee": (
            float(profitability_after_fee) if isinstance(profitability_after_fee, (int, float)) else None
        ),
        "profitability_after_fee_source": str(profitability_after_fee_source),
        "risk_adjusted_return_mean": float(eval_metrics.get("risk_adjusted_return_mean") or 0.0),
        "max_drawdown_mean": float(eval_metrics.get("max_drawdown_mean") or 0.0),
        "win_rate_mean": float(eval_metrics.get("win_rate_mean") or 0.0),
        "positive_day_rate_mean": float(
            eval_metrics.get("positive_day_rate_mean")
            if eval_metrics.get("positive_day_rate_mean") is not None
            else (eval_metrics.get("win_rate_mean") or 0.0)
        ),
        "trade_win_rate_mean": float(eval_metrics.get("trade_win_rate_mean") or 0.0),
        "turnover_cost_ratio": float(turnover_cost_ratio),
        "turnover_cost_ratio_source": str(turnover_cost_ratio_source),
        "quality_gate_passed": bool(quality_passed),
        "evidence_gate_passed": bool((evidence_gate or {}).get("passed")),
        "status": str(status),
        "errors": list(errors),
        "notes": list(notes),
        "diagnostics_state": {
            "status": str(status),
            "cost_diagnostics": {
                "status": str(cost_diag_status),
                "errors": list(cost_diag_errors),
            },
            "action_diagnostics": {
                "status": str(action_diag_status),
                "errors": list(action_diag_errors),
            },
            "turnover_cost_ratio_source": str(turnover_cost_ratio_source),
        },
    }


def _resolve_compare_profitability_metric(summary: dict[str, Any]) -> tuple[float, str]:
    profitability_after_fee = summary.get("profitability_after_fee")
    if isinstance(profitability_after_fee, (int, float)):
        return float(profitability_after_fee), "profitability_after_fee"
    return _safe_float(summary.get("profitability_mean"), 0.0), "profitability_mean"


def _compute_compare_score_with_details(summary: dict[str, Any], compare_cfg: dict[str, Any]) -> tuple[float, str]:
    weights = compare_cfg.get("weights") if isinstance(compare_cfg.get("weights"), dict) else {}
    profitability_value, profitability_metric_used = _resolve_compare_profitability_metric(summary)
    return (
        profitability_value * _safe_float(weights.get("profitability"), 0.35)
        + _safe_float(summary.get("risk_adjusted_return_mean"), 0.0)
        * _safe_float(weights.get("risk_adjusted_return"), 0.30)
        + _safe_float(summary.get("max_drawdown_mean"), 0.0) * _safe_float(weights.get("max_drawdown"), 0.20)
        + _safe_float(summary.get("win_rate_mean"), 0.0) * _safe_float(weights.get("win_rate"), 0.10)
        + _safe_float(summary.get("trade_win_rate_mean"), 0.0) * _safe_float(weights.get("trade_win_rate"), 0.0)
        - _safe_float(summary.get("turnover_cost_ratio"), 0.0) * _safe_float(weights.get("turnover_cost"), 0.05),
        str(profitability_metric_used),
    )


def _compute_compare_score(summary: dict[str, Any], compare_cfg: dict[str, Any]) -> float:
    score, _ = _compute_compare_score_with_details(summary, compare_cfg)
    return float(score)


def _evaluate_promotion_decision(
    *,
    challenger_artifact_id: str,
    challenger_summary: dict[str, Any],
    incumbent_candidate: dict[str, Any] | None,
    compare_cfg: dict[str, Any],
) -> dict[str, Any]:
    compare_formula = _build_compare_formula_payload(compare_cfg)
    challenger_score, challenger_profitability_metric_used = _compute_compare_score_with_details(
        challenger_summary, compare_cfg
    )
    challenger_compare_status = str(challenger_summary.get("status") or "ready").strip().lower()

    if challenger_compare_status != "ready":
        return {
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_compare_summary_not_ready",
            "decision_reasons": ["challenger_compare_summary_not_ready"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "incumbent_artifact_id": (
                str(incumbent_candidate.get("artifact_id") or "")
                if isinstance(incumbent_candidate, dict)
                else ""
            ),
            "challenger_compare_summary": dict(challenger_summary),
            "challenger_compare_score": float(challenger_score),
            "challenger_profitability_metric_used": str(challenger_profitability_metric_used),
            "compare_score_formula": compare_formula,
            "rollback_ready": True,
        }

    if not isinstance(incumbent_candidate, dict):
        return {
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "no_incumbent_available",
            "decision_reasons": ["no_incumbent_available"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "challenger_compare_summary": dict(challenger_summary),
            "challenger_compare_score": float(challenger_score),
            "challenger_profitability_metric_used": str(challenger_profitability_metric_used),
            "compare_score_formula": compare_formula,
            "rollback_ready": True,
        }

    if not bool(challenger_summary.get("quality_gate_passed")):
        return {
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_quality_gate_failed",
            "decision_reasons": ["challenger_quality_gate_failed"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "challenger_compare_summary": dict(challenger_summary),
            "challenger_compare_score": float(challenger_score),
            "challenger_profitability_metric_used": str(challenger_profitability_metric_used),
            "compare_score_formula": compare_formula,
            "rollback_ready": True,
        }
    if not bool(challenger_summary.get("evidence_gate_passed")):
        return {
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_evidence_gate_failed",
            "decision_reasons": ["challenger_evidence_gate_failed"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "challenger_compare_summary": dict(challenger_summary),
            "challenger_compare_score": float(challenger_score),
            "challenger_profitability_metric_used": str(challenger_profitability_metric_used),
            "compare_score_formula": compare_formula,
            "rollback_ready": True,
        }

    incumbent_summary = (
        incumbent_candidate.get("summary") if isinstance(incumbent_candidate.get("summary"), dict) else {}
    )
    incumbent_score_fallback, incumbent_profitability_metric_used = _compute_compare_score_with_details(
        incumbent_summary, compare_cfg
    )
    incumbent_score = float(incumbent_candidate.get("compare_score") or incumbent_score_fallback)
    decision_reasons: list[str] = []

    max_dd_tol = float(compare_cfg.get("max_drawdown_degrade_tolerance") or 0.0)
    if _safe_float(challenger_summary.get("max_drawdown_mean"), 0.0) < (
        _safe_float(incumbent_summary.get("max_drawdown_mean"), 0.0) - max_dd_tol
    ):
        decision_reasons.append("max_drawdown_degraded_too_much")

    cost_tol = float(compare_cfg.get("turnover_cost_degrade_tolerance") or 0.0)
    if _safe_float(challenger_summary.get("turnover_cost_ratio"), 0.0) > (
        _safe_float(incumbent_summary.get("turnover_cost_ratio"), 0.0) + cost_tol
    ):
        decision_reasons.append("turnover_cost_degraded_too_much")

    improvement = float(challenger_score - incumbent_score)
    min_improvement = float(compare_cfg.get("min_improvement_threshold") or 0.0)
    promoted = (not decision_reasons) and improvement >= min_improvement
    if not promoted and not decision_reasons:
        decision_reasons.append("score_improvement_below_threshold")

    return {
        "decision": "promote" if promoted else "keep_incumbent",
        "promoted": bool(promoted),
        "reason": "challenger_outperforms_incumbent" if promoted else str(decision_reasons[0]),
        "decision_reasons": list(decision_reasons or ["challenger_outperforms_incumbent"]),
        "challenger_artifact_id": str(challenger_artifact_id),
        "incumbent_artifact_id": str(incumbent_candidate.get("artifact_id") or ""),
        "challenger_compare_summary": dict(challenger_summary),
        "incumbent_compare_summary": dict(incumbent_summary),
        "challenger_compare_score": float(challenger_score),
        "challenger_profitability_metric_used": str(challenger_profitability_metric_used),
        "incumbent_compare_score": float(incumbent_score),
        "incumbent_profitability_metric_used": str(incumbent_profitability_metric_used),
        "score_improvement": float(improvement),
        "compare_score_formula": compare_formula,
        "rollback_ready": True,
    }


def _evaluate_registry_write_gate(
    *,
    promotion_decision: dict[str, Any] | None,
    challenger_summary: dict[str, Any] | None,
) -> dict[str, Any]:
    promotion_decision = promotion_decision if isinstance(promotion_decision, dict) else {}
    challenger_summary = challenger_summary if isinstance(challenger_summary, dict) else {}
    compare_status = str(challenger_summary.get("status") or "ready").strip().lower()
    promotion_reason = str(promotion_decision.get("reason") or "").strip().lower()
    if compare_status != "ready" or promotion_reason == "challenger_compare_summary_not_ready":
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "compare_summary_not_ready",
            "compare_summary_status": str(compare_status or "unknown"),
        }
    if not bool(promotion_decision.get("promoted")):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "promotion_decision_not_promoted",
            "compare_summary_status": str(compare_status or "ready"),
        }
    return {
        "allowed": True,
        "status": "allowed",
        "reason": "promotion_and_compare_summary_ready",
        "compare_summary_status": str(compare_status),
    }


def _emit_registry_write_gate_audit(
    *,
    trader_type: str,
    artifact_id: str,
    promotion_decision: dict[str, Any] | None,
    challenger_summary: dict[str, Any] | None,
    registry_write_gate: dict[str, Any] | None,
) -> None:
    gate = registry_write_gate if isinstance(registry_write_gate, dict) else {}
    if str(gate.get("reason") or "") != "compare_summary_not_ready":
        return
    promotion_decision = promotion_decision if isinstance(promotion_decision, dict) else {}
    challenger_summary = challenger_summary if isinstance(challenger_summary, dict) else {}
    try:
        audit_logger.log(
            action=AuditAction.EXECUTE,
            resource="rl_training_registry_write_gate",
            level=AuditLevel.WARNING,
            details={
                "trace_id": generate_trace_id(),
                "event": "registry_write_gate_blocked",
                "trader_type": str(trader_type),
                "artifact_id": str(artifact_id),
                "gate": dict(gate),
                "promotion_decision_reason": str(promotion_decision.get("reason") or ""),
                "promotion_decision": str(promotion_decision.get("decision") or ""),
                "compare_summary_status": str(challenger_summary.get("status") or ""),
                "compare_summary_errors": [
                    str(x) for x in list(challenger_summary.get("errors") or []) if str(x)
                ],
            },
        )
    except Exception:
        return


def _copy_policy_state(src_model: BaseAlgorithm, dst_model: BaseAlgorithm) -> None:
    if not hasattr(src_model, "policy") or not hasattr(dst_model, "policy"):
        raise RuntimeError("policy_state_copy_not_supported")
    dst_model.policy.load_state_dict(src_model.policy.state_dict())


def _resolve_incumbent_candidate(
    *,
    store: ModelArtifactStore,
    runtime_dir: Path,
    trader_type: str,
    required_signature: dict[str, Any],
    compare_cfg: dict[str, Any],
) -> tuple[dict[str, Any] | None, str]:
    registry_path = _build_incumbent_registry_path(runtime_dir)
    registry = _load_incumbent_registry(registry_path)
    incumbents = registry.get("incumbents") if isinstance(registry.get("incumbents"), dict) else {}
    current = incumbents.get(str(trader_type)) if isinstance(incumbents.get(str(trader_type)), dict) else None
    if isinstance(current, dict):
        signature = current.get("signature") if isinstance(current.get("signature"), dict) else {}
        if _signature_matches(signature, required_signature) and str(current.get("artifact_id") or "").strip():
            return dict(current), "registry"

    best = find_best_incumbent_model(
        store,
        trader_type,
        required_signature=required_signature,
        require_quality_gate=True,
        require_evidence_gate=True,
        compare_score_weights=(compare_cfg.get("weights") if isinstance(compare_cfg.get("weights"), dict) else None),
    )
    if isinstance(best, dict):
        return dict(best), "fallback_best_eligible"
    return None, "none"


def _resolve_forced_continue_candidate(
    *,
    meta: dict[str, Any],
    required_signature: dict[str, Any],
) -> tuple[dict[str, Any] | None, str]:
    artifact_id = _safe_str(meta.get("force_continue_artifact_id"))
    if not artifact_id:
        return None, "none"
    manifest_path = _safe_str(meta.get("force_continue_manifest_path"))
    source = _safe_str(meta.get("force_continue_source")) or "forced_continue_artifact"
    manifest = _read_json_dict(Path(manifest_path)) if manifest_path else None
    signature = meta.get("force_continue_signature") if isinstance(meta.get("force_continue_signature"), dict) else {}
    if not signature and isinstance(manifest, dict):
        signature = (
            ((manifest.get("metadata") or {}).get("model_compatibility_signature"))
            if isinstance((manifest.get("metadata") or {}).get("model_compatibility_signature"), dict)
            else {}
        )
    if signature and not _signature_matches(dict(signature), required_signature):
        return None, "forced_continue_incompatible"
    compare_meta = (manifest.get("metadata") or {}) if isinstance(manifest, dict) else {}
    compare_metrics = (manifest.get("metrics") or {}) if isinstance(manifest, dict) else {}
    challenger_summary = (
        ((compare_metrics.get("compare") or {}).get("challenger_summary"))
        if isinstance(((compare_metrics.get("compare") or {})).get("challenger_summary"), dict)
        else {}
    )
    compare_score = compare_meta.get("compare_score") if compare_meta.get("compare_score") is not None else None
    return (
        {
            "artifact_id": str(artifact_id),
            "manifest_path": str(manifest_path),
            "signature": dict(signature or {}),
            "summary": dict(challenger_summary or {}),
            "compare_score": float(compare_score or 0.0),
        },
        str(source),
    )


def _evaluate_bootstrap_incumbent_decision(
    *,
    incumbent_candidate: dict[str, Any] | None,
    incumbent_source: str,
    promotion_decision: dict[str, Any],
    challenger_summary: dict[str, Any],
    evidence_gate: dict[str, Any],
    training_mode: str,
    meta: dict[str, Any],
) -> dict[str, Any]:
    floor_profitability = _safe_float(meta.get("bootstrap_min_profitability"), -0.20)
    floor_max_drawdown = _safe_float(meta.get("bootstrap_min_max_drawdown"), -0.35)
    require_evidence_gate = bool(meta.get("bootstrap_require_evidence_gate", True))
    floor = {
        "min_profitability": float(floor_profitability),
        "min_max_drawdown": float(floor_max_drawdown),
        "require_evidence_gate": bool(require_evidence_gate),
    }
    profitability_mean = _safe_float(challenger_summary.get("profitability_mean"), 0.0)
    max_drawdown_mean = _safe_float(challenger_summary.get("max_drawdown_mean"), 0.0)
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
    existing_bootstrap_candidate: dict[str, Any] | None,
    required_signature: dict[str, Any],
    challenger_compare_score: float,
) -> bool:
    if not isinstance(existing_bootstrap_candidate, dict):
        return True
    existing_signature = (
        existing_bootstrap_candidate.get("signature")
        if isinstance(existing_bootstrap_candidate.get("signature"), dict)
        else {}
    )
    if not _signature_matches(existing_signature, required_signature):
        return True
    try:
        existing_score = float(existing_bootstrap_candidate.get("compare_score"))
    except Exception:
        return True
    return float(challenger_compare_score) >= float(existing_score)


def _get_rl_training_prepared_cache_dir(kind: str) -> Path:
    override_root = str(os.getenv("RL_TRAINING_PREPARED_CACHE_ROOT", "") or "").strip()
    root = Path(override_root) if override_root else get_path_manager().get_cache_dir("rl_training_prepared")
    out = root / str(kind or "default").strip().replace("\\", "/").strip("/")
    out.mkdir(parents=True, exist_ok=True)
    return out


def _detect_filesystem_type_for_path(path: Path) -> str:
    target = path.resolve()
    mounts: list[tuple[Path, str]] = []
    try:
        with open("/proc/mounts", "r", encoding="utf-8") as fh:
            for raw in fh:
                parts = raw.strip().split()
                if len(parts) < 3:
                    continue
                mount_point = Path(parts[1])
                fs_type = str(parts[2] or "").strip().lower()
                mounts.append((mount_point, fs_type))
    except Exception:
        return ""
    best = ""
    best_len = -1
    target_s = str(target)
    for mount_point, fs_type in mounts:
        mount_s = str(mount_point)
        if target_s == mount_s or target_s.startswith(mount_s.rstrip("/") + "/"):
            if len(mount_s) > best_len:
                best = fs_type
                best_len = len(mount_s)
    return best


def _is_rl_training_prepared_cache_on_slow_filesystem() -> tuple[bool, str]:
    cache_dir = _get_rl_training_prepared_cache_dir("ohlcv_parsed")
    fs_type = _detect_filesystem_type_for_path(cache_dir)
    return bool(fs_type in {"9p", "drvfs"}), fs_type


def _get_rl_training_prepared_cache_max_size_mb(kind: str) -> int:
    try:
        out = int(_RL_TRAINING_PREPARED_CACHE_MAX_SIZE_MB.get(str(kind or "").strip(), 256))
    except Exception:
        out = 256
    return max(out, 1)


def _prune_rl_training_prepared_cache_dir(
    kind: str,
    *,
    keep_target_ratio: float = _RL_TRAINING_PREPARED_CACHE_KEEP_TARGET_RATIO,
) -> dict[str, int]:
    cache_dir = _get_rl_training_prepared_cache_dir(kind)
    max_bytes = int(_get_rl_training_prepared_cache_max_size_mb(kind) * 1024 * 1024)
    try:
        keep_ratio = float(keep_target_ratio)
    except Exception:
        keep_ratio = _RL_TRAINING_PREPARED_CACHE_KEEP_TARGET_RATIO
    keep_ratio = min(max(keep_ratio, 0.1), 1.0)
    target_bytes = max(int(max_bytes * keep_ratio), 1)

    entries: list[tuple[Path, int, float]] = []
    total_bytes = 0
    for path in cache_dir.glob("*.pkl"):
        try:
            if not path.is_file():
                continue
            stat = path.stat()
            size = int(getattr(stat, "st_size", 0) or 0)
            mtime = float(getattr(stat, "st_mtime", 0) or 0)
        except Exception:
            continue
        entries.append((path, size, mtime))
        total_bytes += size

    if total_bytes <= max_bytes or len(entries) <= 1:
        return {
            "removed_files": 0,
            "removed_bytes": 0,
            "remaining_files": len(entries),
            "remaining_bytes": total_bytes,
        }

    removed_files = 0
    removed_bytes = 0
    for path, size, _mtime in sorted(entries, key=lambda item: item[2]):
        if total_bytes <= target_bytes:
            break
        if len(entries) - removed_files <= 1:
            break
        try:
            path.unlink(missing_ok=True)
            total_bytes -= size
            removed_bytes += size
            removed_files += 1
        except Exception:
            continue

    if removed_files > 0:
        logger.info(
            "Pruned rl_training_prepared cache: kind=%s removed_files=%s removed_mb=%.2f remaining_mb=%.2f",
            kind,
            removed_files,
            float(removed_bytes) / (1024 * 1024),
            float(total_bytes) / (1024 * 1024),
        )

    return {
        "removed_files": removed_files,
        "removed_bytes": removed_bytes,
        "remaining_files": max(len(entries) - removed_files, 0),
        "remaining_bytes": max(total_bytes, 0),
    }


def _write_rl_training_prepared_cache_pickle(
    *,
    cache_path: Path,
    payload: pd.DataFrame,
    kind: str,
) -> None:
    tmp_path = cache_path.with_suffix(".tmp")
    payload.to_pickle(tmp_path)
    tmp_path.replace(cache_path)
    now = time.monotonic()
    last_prune_at = float(_RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT.get(str(kind), 0.0) or 0.0)
    if now - last_prune_at >= float(_RL_TRAINING_PREPARED_CACHE_PRUNE_INTERVAL_SECONDS):
        _prune_rl_training_prepared_cache_dir(kind)
        _RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT[str(kind)] = now


def _build_source_file_signature(path: Path) -> str | None:
    try:
        st = path.stat()
    except Exception:
        return None
    payload = {
        "path": str(path.resolve()),
        "size": int(getattr(st, "st_size", 0) or 0),
        "mtime_ns": int(getattr(st, "st_mtime_ns", 0) or 0),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _build_ohlcv_parsed_cache_path(source_path: Path) -> Path | None:
    sig = _build_source_file_signature(source_path)
    if not sig:
        return None
    key = hashlib.md5(sig.encode("utf-8")).hexdigest()
    return _get_rl_training_prepared_cache_dir("ohlcv_parsed") / f"{key}.pkl"


def _build_ohlcv_window_cache_path(
    *,
    source_path: Path,
    window_days: int,
    as_of_date: str | None,
    min_rows_required: int,
) -> Path | None:
    sig = _build_source_file_signature(source_path)
    if not sig:
        return None
    payload = {
        "source_sig": str(sig),
        "window_days": int(window_days),
        "as_of_date": str(as_of_date or ""),
        "min_rows_required": int(min_rows_required),
    }
    key = hashlib.md5(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return _get_rl_training_prepared_cache_dir("ohlcv_window") / f"{key}.pkl"


def _build_ohlcv_session_cache_key(
    *,
    data_root: Path,
    symbol: str,
    window_days: int,
    as_of_date: str | None,
    min_rows_required: int,
) -> tuple[str, str, int, str, int]:
    return (
        str(data_root.resolve()) if data_root.exists() else str(data_root),
        str(symbol or "").strip(),
        int(window_days),
        str(as_of_date or ""),
        int(min_rows_required),
    )


def _normalize_symbol_daily_frame(df: pd.DataFrame) -> pd.DataFrame | None:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return None
    out = df.copy()
    if "date" not in out.columns and "trade_date" in out.columns:
        out = out.rename(columns={"trade_date": "date"})
    if "volume" not in out.columns and "vol" in out.columns:
        out = out.rename(columns={"vol": "volume"})
    if "date" not in out.columns:
        return None
    out["date"] = pd.to_datetime(out["date"], errors="coerce")
    out = out.dropna(subset=["date"])
    if out.empty:
        return None
    out = out.sort_values("date").reset_index(drop=True)
    return out


def _load_or_parse_symbol_daily_df(path: Path) -> pd.DataFrame | None:
    cache_path = _build_ohlcv_parsed_cache_path(path)
    if cache_path is not None and cache_path.exists():
        try:
            cached = pd.read_pickle(cache_path)
            cached = _normalize_symbol_daily_frame(cached)
            if isinstance(cached, pd.DataFrame) and not cached.empty:
                return cached
        except Exception:
            pass

    try:
        raw = pd.read_csv(path)
    except Exception:
        return None
    parsed = _normalize_symbol_daily_frame(raw)
    if parsed is None or parsed.empty:
        return None

    if cache_path is not None:
        try:
            _write_rl_training_prepared_cache_pickle(
                cache_path=cache_path,
                payload=parsed,
                kind="ohlcv_parsed",
            )
        except Exception:
            pass
    return parsed


def _normalize_window_ready_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame | None:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return None
    out = df.copy()
    if not isinstance(out.index, pd.DatetimeIndex):
        try:
            out.index = pd.to_datetime(out.index, errors="coerce")
        except Exception:
            return None
    out = out[~out.index.isna()].sort_index()
    if out.empty:
        return None
    for col in ("open", "high", "low", "close", "volume"):
        if col not in out.columns:
            return None
    return out


_ACTION_STR_TO_ID = {"hold": 0, "buy": 1, "sell": 2}
_A_SHARE_BUY_LOT_SIZE = 100
def _append_history(*, history_path: Path, entry: dict[str, Any], max_keep: int = 200) -> None:
    history: list[dict[str, Any]] = []
    if history_path.exists():
        try:
            obj = json.loads(history_path.read_text(encoding="utf-8"))
            if isinstance(obj, list):
                history = [x for x in obj if isinstance(x, dict)]
        except Exception:
            history = []
    # Migration cleanup:
    # - Older code/tests may have written "scheduled" placeholders without `trainer`.
    #   They are not replayable and confuse UI, so drop them on the next real append.
    history = [
        x
        for x in history
        if str(x.get("trainer") or "").strip() or str(x.get("run_id") or "").strip()
    ]
    history.append(entry)
    if len(history) > int(max_keep):
        history = history[-int(max_keep) :]
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_history_entries(history_path: Path) -> list[dict[str, Any]]:
    if not history_path.exists():
        return []
    try:
        obj = json.loads(history_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(obj, list):
        return []
    return [x for x in obj if isinstance(x, dict)]


def _filter_history_by_trader(history: list[dict[str, Any]], trader_type: str) -> list[dict[str, Any]]:
    tt = str(trader_type or "").strip().lower()
    out: list[dict[str, Any]] = []
    for row in history:
        row_tt = str(row.get("trader_type") or ((row.get("metadata") or {}).get("trader_type") if isinstance(row.get("metadata"), dict) else "") or "").strip().lower()
        if row_tt == tt:
            out.append(dict(row))
    return out


def _load_selection_symbols_from_artifact(path: str | Path | None, *, key: str = "fine_symbols") -> list[str]:
    payload = _read_json_dict(Path(path) if path is not None else Path(""))
    if not isinstance(payload, dict):
        return []
    raw = payload.get(str(key))
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for value in raw:
        sym = str(value or "").strip()
        if sym:
            out.append(sym)
    return out


def _compute_symbol_set_overlap_ratio(left: list[str], right: list[str]) -> float | None:
    lset = {str(x).strip() for x in left if str(x).strip()}
    rset = {str(x).strip() for x in right if str(x).strip()}
    if not lset or not rset:
        return None
    union = lset | rset
    if not union:
        return None
    return float(len(lset & rset)) / float(len(union))


def _count_recent_streak(
    history: list[dict[str, Any]],
    *,
    predicate: Any,
) -> int:
    streak = 0
    for row in reversed(history):
        try:
            matched = bool(predicate(row))
        except Exception:
            matched = False
        if not matched:
            break
        streak += 1
    return int(streak)


def _build_curriculum_window_plan(
    *,
    meta: dict[str, Any],
    window_days: int,
    min_rows_required: int,
) -> dict[str, Any]:
    total_window = max(int(min_rows_required), int(window_days))
    recent_default = min(int(total_window), 365)
    current_default = min(int(total_window), 120)
    recent_days = max(int(min_rows_required), min(int(total_window), _safe_int(meta.get("recent_adaptation_window_days"), recent_default)))
    current_days = max(int(min_rows_required), min(int(recent_days), _safe_int(meta.get("current_market_window_days"), current_default)))
    return {
        "schema_version": 1,
        "long_cycle_window_days": int(total_window),
        "recent_adaptation_window_days": int(recent_days),
        "current_market_window_days": int(current_days),
        "notes": "broad uses long-cycle base window; stage2 fine uses recent adaptation window; eval uses current market window",
    }


def _clip_df_to_recent_window(
    df: pd.DataFrame,
    *,
    keep_days: int,
    min_rows_required: int,
) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return df
    if int(keep_days) <= 0 or len(df) <= int(keep_days):
        return df
    clipped = df.iloc[-int(keep_days) :].copy()
    if len(clipped) < int(min_rows_required):
        return df
    return clipped


def _clip_symbol_map_to_recent_window(
    symbol_to_df: dict[str, pd.DataFrame],
    *,
    keep_days: int,
    min_rows_required: int,
) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    out: dict[str, pd.DataFrame] = {}
    total_before = 0
    total_after = 0
    shortened = 0
    for sym, df in (symbol_to_df or {}).items():
        if not isinstance(df, pd.DataFrame):
            continue
        total_before += int(len(df))
        clipped = _clip_df_to_recent_window(df, keep_days=int(keep_days), min_rows_required=int(min_rows_required))
        total_after += int(len(clipped))
        if len(clipped) < len(df):
            shortened += 1
        out[str(sym)] = clipped
    return out, {
        "symbols": int(len(out)),
        "rows_before": int(total_before),
        "rows_after": int(total_after),
        "shortened_symbol_count": int(shortened),
        "keep_days": int(keep_days),
    }


def _resolve_shadow_reset_policy(
    *,
    history_path: Path,
    trader_type: str,
    incumbent_candidate: dict[str, Any] | None,
    current_fine_symbols: list[str],
    meta: dict[str, Any],
) -> dict[str, Any]:
    enabled = bool(meta.get("shadow_reset_enabled", False))
    forced = bool(meta.get("force_shadow_reset_candidate", False))
    min_spacing_runs = max(1, _safe_int(meta.get("shadow_reset_min_spacing_runs"), 4))
    no_promotion_threshold = max(1, _safe_int(meta.get("shadow_reset_trigger_no_promotion_streak"), 4))
    regression_threshold = max(1, _safe_int(meta.get("shadow_reset_trigger_regression_streak"), 2))
    quality_fail_threshold = max(1, _safe_int(meta.get("shadow_reset_trigger_quality_fail_streak"), 2))
    fine_symbol_overlap_min = max(0.0, min(1.0, _safe_float(meta.get("shadow_reset_trigger_fine_symbol_overlap_min"), 0.35)))

    history = _filter_history_by_trader(_load_history_entries(history_path), trader_type)
    no_promotion_streak = _count_recent_streak(
        history,
        predicate=lambda row: not bool((((row.get("metadata") or {}).get("promotion_decision") or {}).get("promoted"))),
    )
    quality_fail_streak = _count_recent_streak(
        history,
        predicate=lambda row: not bool((((row.get("metadata") or {}).get("compare_summary") or {}).get("quality_gate_passed"))),
    )
    regression_streak = _count_recent_streak(
        history,
        predicate=lambda row: (
            _safe_float((((row.get("metadata") or {}).get("promotion_decision") or {}).get("score_improvement")), 0.0) < 0.0
            or str((((row.get("metadata") or {}).get("promotion_decision") or {}).get("reason")) or "").strip()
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
        tmode = str((((row.get("metadata") or {}).get("training_mode")) or "")).strip()
        if tmode == "shadow_reset_candidate":
            runs_since_last_shadow = int(idx - 1)
            break

    incumbent_manifest_path = str((incumbent_candidate or {}).get("manifest_path") or "").strip()
    incumbent_manifest = _read_json_dict(Path(incumbent_manifest_path)) if incumbent_manifest_path else None
    incumbent_selection_path = (
        str(((incumbent_manifest or {}).get("metadata") or {}).get("selection_artifact_path") or "").strip()
        if isinstance(incumbent_manifest, dict)
        else ""
    )
    incumbent_fine_symbols = _load_selection_symbols_from_artifact(incumbent_selection_path, key="fine_symbols")
    fine_symbol_overlap_ratio = _compute_symbol_set_overlap_ratio(list(current_fine_symbols), list(incumbent_fine_symbols))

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


def _load_candidate_pool(
    *,
    runtime_dir: Path,
    trader_type: str,
    explicit_path: str | Path | None = None,
) -> list[str]:
    path = Path(explicit_path) if explicit_path is not None else (runtime_dir / "candidate_symbols_by_trader.json")
    payload = _read_json_dict(path) or {}
    by_trader = payload.get("candidate_symbols_by_trader") if isinstance(payload, dict) else None
    if not isinstance(by_trader, dict):
        return []
    raw_syms = by_trader.get(trader_type)
    if not isinstance(raw_syms, list):
        return []
    out: list[str] = []
    for s in raw_syms:
        sym = str(s).strip()
        if sym:
            out.append(sym)
    seen: set[str] = set()
    uniq: list[str] = []
    for s in out:
        if s in seen:
            continue
        seen.add(s)
        uniq.append(s)
    return uniq


def _load_candidate_snapshot_facts(
    *,
    runtime_dir: Path,
    explicit_path: str | Path | None = None,
) -> dict[str, Any]:
    path = Path(explicit_path) if explicit_path is not None else (runtime_dir / "candidate_symbols_by_trader.json")
    payload = _read_json_dict(path) or {}
    request = payload.get("request") if isinstance(payload.get("request"), dict) else {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    by_trader = (
        payload.get("candidate_symbols_by_trader")
        if isinstance(payload.get("candidate_symbols_by_trader"), dict)
        else {}
    )
    per_trader_diag = (
        diagnostics.get("per_trader") if isinstance(diagnostics.get("per_trader"), dict) else {}
    )

    candidate_generation_version_id = safe_str(payload.get("candidate_generation_version_id"))
    if not candidate_generation_version_id:
        candidate_generation_version_id = safe_str(
            ((diagnostics.get("config") or {}).get("config_version_id") if isinstance(diagnostics, dict) else "")
        )
    if not candidate_generation_version_id and isinstance(per_trader_diag, dict):
        versions: set[str] = set()
        for trader_diag in per_trader_diag.values():
            if not isinstance(trader_diag, dict):
                continue
            effective = (
                trader_diag.get("effective_config")
                if isinstance(trader_diag.get("effective_config"), dict)
                else {}
            )
            version = safe_str(effective.get("config_version_id"))
            if version:
                versions.add(version)
        if len(versions) == 1:
            candidate_generation_version_id = next(iter(versions))

    trader_counts: dict[str, int] = {}
    for trader, symbols in by_trader.items():
        if isinstance(symbols, list):
            trader_counts[str(trader)] = int(
                len([str(symbol).strip() for symbol in symbols if str(symbol).strip()])
            )

    path_name = str(path.name)
    history_suffix = ""
    marker = "_candidate_symbols_by_trader__"
    direct_marker = "candidate_symbols_by_trader__"
    if marker in path_name:
        history_suffix = path_name.split(marker, 1)[1].rsplit(".json", 1)[0]
    elif path_name.startswith(direct_marker):
        history_suffix = path_name[len(direct_marker) :].rsplit(".json", 1)[0]
    is_partial = bool(history_suffix.startswith("partial_"))

    return {
        "candidate_snapshot_path": str(path.as_posix()),
        "candidate_snapshot_name": str(path.name),
        "candidate_snapshot_as_of_date": safe_str(request.get("as_of_date")),
        "candidate_snapshot_requested_traders": list(request.get("trader_types") or [])
        if isinstance(request.get("trader_types"), list)
        else [],
        "candidate_snapshot_trader_counts": trader_counts,
        "candidate_generation_version_id": candidate_generation_version_id,
        "candidate_snapshot_history_suffix": history_suffix,
        "candidate_snapshot_is_partial": bool(is_partial),
    }


def _load_universe_symbols_from_stock_pool() -> list[str]:
    # Reuse existing Universe generation to avoid brainsplit.
    try:
        from trad_data.stock_pool_factory import StockPoolManagerFactory

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager(config_manager=None)
        if not spm.is_initialized:
            spm.initialize()
        df = spm.get_stock_pool()
        if df is None or getattr(df, "empty", True):
            return []
        if "symbol" in df.columns:
            syms = df["symbol"].astype(str).tolist()
        else:
            syms = [str(s) for s in list(df.index)]
        out = [s.strip() for s in syms if isinstance(s, str) and s.strip()]
        seen: set[str] = set()
        uniq: list[str] = []
        for s in out:
            if s in seen:
                continue
            seen.add(s)
            uniq.append(s)
        return uniq
    except Exception:
        return []


def _restrict_symbols_to_formal_universe(
    *,
    symbols: list[str],
    allowed_symbols: list[str],
    label: str,
) -> tuple[list[str], dict[str, Any]]:
    ordered: list[str] = []
    seen: set[str] = set()
    for item in symbols or []:
        sym = str(item or "").strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        ordered.append(sym)

    allowed_set = {str(s).strip() for s in allowed_symbols or [] if str(s).strip()}
    kept = [sym for sym in ordered if sym in allowed_set] if allowed_set else list(ordered)
    removed = [sym for sym in ordered if sym not in set(kept)]
    diag: dict[str, Any] = {
        "label": str(label),
        "input_count": int(len(ordered)),
        "allowed_count": int(len(allowed_set)),
        "output_count": int(len(kept)),
        "removed_count": int(len(removed)),
        "removed_sample": list(removed[:10]),
    }
    return kept, diag


def _load_universe_symbols_from_local_daily_dir(*, data_root: Path) -> list[str]:
    """Fallback: derive universe from locally available per-symbol OHLCV files (local SSOT).

    Supported filename suffixes (facts-only):
    - {SYMBOL}_stock_daily.csv  (canonical in this repo: raw/stock/stock_daily/symbol/)
    - {SYMBOL}_daily.csv        (legacy compatibility)
    """
    if not data_root.exists():
        return []
    symbols: list[str] = []
    for p in sorted(data_root.glob("*.csv")):
        name = p.name
        sym: str | None = None
        if name.endswith("_stock_daily.csv"):
            sym = name[: -len("_stock_daily.csv")].strip()
        elif name.endswith("_daily.csv"):
            sym = name[: -len("_daily.csv")].strip()
        if sym:
            symbols.append(sym)
    # de-dup
    seen: set[str] = set()
    uniq: list[str] = []
    for s in symbols:
        if s in seen:
            continue
        seen.add(s)
        uniq.append(s)
    return uniq


def _filter_symbols_for_local_d1_features(
    *,
    symbols: list[str],
    raw_root: Path,
    enable_cyq_features: bool,
    label: str,
) -> tuple[list[str], dict[str, Any]]:
    ordered: list[str] = []
    seen: set[str] = set()
    for item in symbols or []:
        sym = str(item or "").strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        ordered.append(sym)

    diag: dict[str, Any] = {
        "label": str(label),
        "input_count": int(len(ordered)),
        "output_count": int(len(ordered)),
        "removed_count": 0,
        "removed_missing_cyq_count": 0,
        "removed_missing_cyq_sample": [],
    }
    if not ordered or not bool(enable_cyq_features):
        return ordered, diag

    cyq_dir = raw_root / "stock" / "cyq_perf" / "symbol"
    ready: list[str] = []
    missing_cyq: list[str] = []
    for sym in ordered:
        if (cyq_dir / f"{sym}_cyq_perf.csv").exists():
            ready.append(sym)
        else:
            missing_cyq.append(sym)

    diag["output_count"] = int(len(ready))
    diag["removed_count"] = int(len(missing_cyq))
    diag["removed_missing_cyq_count"] = int(len(missing_cyq))
    diag["removed_missing_cyq_sample"] = list(missing_cyq[:10])
    return ready, diag


def _resolve_symbol_daily_dir(*, raw_or_symbol_dir: Path) -> Path:
    """Resolve to the directory that contains per-symbol daily CSV files.

    Why:
    - Autogen/backtest uses PathManager raw root with canonical:
        raw/stock/stock_daily/symbol/{SYMBOL}_stock_daily.csv
    - Some callers may pass the raw root or a legacy daily dir; we normalize here.
    """
    p = raw_or_symbol_dir if isinstance(raw_or_symbol_dir, Path) else Path(str(raw_or_symbol_dir))
    if not p.exists():
        return p

    # If it already looks like a symbol dir (has per-symbol files), keep it.
    if any(p.glob("*_stock_daily.csv")) or any(p.glob("*_daily.csv")):
        return p

    # If it's a raw root, look for canonical symbol dir beneath it.
    cand = p / "stock" / "stock_daily" / "symbol"
    if cand.exists():
        return cand

    # Legacy fallback: raw/stock/daily (per-symbol {SYMBOL}_daily.csv)
    legacy = p / "stock" / "daily"
    if legacy.exists():
        return legacy

    return p


def _deterministic_sample_symbols(*, symbols: list[str], seed: int, max_count: int) -> list[str]:
    if max_count <= 0:
        return []
    if len(symbols) <= max_count:
        return list(symbols)
    rng = np.random.default_rng(int(seed))
    idx = rng.choice(len(symbols), size=int(max_count), replace=False)
    picked = [symbols[int(i)] for i in idx]
    return sorted(set(picked))


def _load_ohlcv_df(
    *,
    data_root: Path,
    symbol: str,
    window_days: int,
    as_of_date: str | None,
    min_rows_required: int,
) -> pd.DataFrame | None:
    path = data_root / f"{symbol}_stock_daily.csv"
    if not path.exists():
        path = data_root / f"{symbol}_daily.csv"
        if not path.exists():
            return None
    window_cache_path = _build_ohlcv_window_cache_path(
        source_path=path,
        window_days=window_days,
        as_of_date=as_of_date,
        min_rows_required=min_rows_required,
    )
    if window_cache_path is not None and window_cache_path.exists():
        try:
            cached = pd.read_pickle(window_cache_path)
            cached = _normalize_window_ready_ohlcv_df(cached)
            if isinstance(cached, pd.DataFrame) and not cached.empty:
                return cached
        except Exception:
            pass
    df = _load_or_parse_symbol_daily_df(path)
    if df is None or df.empty:
        return None
    if as_of_date is not None:
        try:
            aod = pd.to_datetime(as_of_date)
            df = df[df["date"] <= aod]
        except Exception:
            pass
    if df.empty:
        return None
    # 默认按“日历天数”切片；若结果不足以支撑训练（指标 warmup/window_size），则自动扩窗到至少 min_rows_required 行，
    # 并由上游把 requested window_days / 实际行数写入 manifest（避免 silently 失败）。
    end = df["date"].max()
    start = end - pd.Timedelta(days=int(window_days))
    df_slice = df[df["date"] >= start].copy()
    if df_slice.empty:
        return None
    if len(df_slice) < int(min_rows_required) and len(df) >= int(min_rows_required):
        df_slice = df.tail(int(min_rows_required)).copy()
    df = df_slice
    df = df.set_index("date", drop=True)
    for col in ("open", "high", "low", "close", "volume"):
        if col not in df.columns:
            return None
    if window_cache_path is not None:
        try:
            _write_rl_training_prepared_cache_pickle(
                cache_path=window_cache_path,
                payload=df,
                kind="ohlcv_window",
            )
        except Exception:
            pass
    return df


def _load_ohlcv_df_via_session_cache(
    *,
    session_cache: dict[tuple[str, str, int, str, int], pd.DataFrame | None],
    data_root: Path,
    symbol: str,
    window_days: int,
    as_of_date: str | None,
    min_rows_required: int,
) -> pd.DataFrame | None:
    key = _build_ohlcv_session_cache_key(
        data_root=data_root,
        symbol=str(symbol),
        window_days=int(window_days),
        as_of_date=as_of_date,
        min_rows_required=int(min_rows_required),
    )
    if key in session_cache:
        cached = session_cache.get(key)
        return None if cached is None else cached.copy()

    loaded = _load_ohlcv_df(
        data_root=data_root,
        symbol=str(symbol),
        window_days=int(window_days),
        as_of_date=as_of_date,
        min_rows_required=int(min_rows_required),
    )
    session_cache[key] = None if loaded is None else loaded.copy()
    return None if loaded is None else loaded.copy()


def _normalize_predicted_action_id(action: Any) -> int:
    try:
        if isinstance(action, (list, tuple)) and action:
            a0 = action[0]
        else:
            a0 = action
        if hasattr(a0, "item"):
            a0 = a0.item()
        a_int = int(a0)
    except Exception:
        a_int = 0
    return a_int if a_int in (0, 1, 2) else 0


def _normalize_predicted_action_id_for_slot(
    action: Any,
    *,
    slot_index: int = 0,
    max_action_id: int = 2,
) -> int:
    try:
        arr = np.asarray(action).reshape(-1)
        if int(arr.size) <= int(slot_index):
            return 0
        a_int = int(arr[int(slot_index)])
    except Exception:
        return _normalize_predicted_action_id(action)
    return a_int if 0 <= int(a_int) <= int(max_action_id) else 0


def _normalize_action_ids(
    action: Any,
    *,
    expected_len: int | None = None,
    max_action_id: int = 2,
) -> list[int]:
    try:
        arr = np.asarray(action).reshape(-1)
        out = [int(x) if 0 <= int(x) <= int(max_action_id) else 0 for x in arr.tolist()]
    except Exception:
        out = [_normalize_predicted_action_id(action)]
    if expected_len is not None and expected_len > 0:
        out = list(out[: int(expected_len)])
        if len(out) < int(expected_len):
            out.extend([0] * (int(expected_len) - len(out)))
    return out


def _normalize_target_position_ratios(
    action: Any,
    *,
    expected_len: int | None = None,
) -> list[float]:
    try:
        arr = np.asarray(action, dtype=np.float32).reshape(-1)
        out = [float(max(0.0, min(1.0, float(x)))) for x in arr.tolist()]
    except Exception:
        out = [0.0]
    if expected_len is not None and expected_len > 0:
        out = list(out[: int(expected_len)])
        if len(out) < int(expected_len):
            out.extend([0.0] * (int(expected_len) - len(out)))
    return out


def _normalize_predicted_target_position_ratio_for_slot(
    action: Any,
    *,
    slot_index: int = 0,
) -> float:
    ratios = _normalize_target_position_ratios(action, expected_len=int(slot_index) + 1)
    if int(slot_index) >= len(ratios):
        return 0.0
    return float(max(0.0, min(1.0, float(ratios[int(slot_index)] or 0.0))))


def _try_predict_action_probs(*, model: BaseAlgorithm, obs: np.ndarray) -> list[float] | None:
    try:
        import torch

        device = getattr(model, "device", "cpu")
        x = torch.as_tensor(np.asarray(obs, dtype=np.float32).reshape(1, -1), dtype=torch.float32, device=device)
        dist = model.policy.get_distribution(x)  # type: ignore[attr-defined]
        raw_dist = getattr(dist, "distribution", None)
        probs = getattr(raw_dist, "probs", None)
        if probs is not None:
            arr = probs.detach().cpu().numpy().reshape(-1).tolist()
            if len(arr) >= 3:
                return [float(arr[0]), float(arr[1]), float(arr[2])]
        logits = getattr(raw_dist, "logits", None)
        if logits is not None:
            arr = torch.softmax(logits, dim=1).detach().cpu().numpy().reshape(-1).tolist()
            if len(arr) >= 3:
                return [float(arr[0]), float(arr[1]), float(arr[2])]
    except Exception:
        return None
    return None


def _try_predict_action_probs_for_slot(
    *,
    model: BaseAlgorithm,
    obs: np.ndarray,
    slot_index: int = 0,
) -> list[float] | None:
    try:
        import torch

        device = getattr(model, "device", "cpu")
        x = torch.as_tensor(np.asarray(obs, dtype=np.float32).reshape(1, -1), dtype=torch.float32, device=device)
        dist = model.policy.get_distribution(x)  # type: ignore[attr-defined]
        raw_dist = getattr(dist, "distribution", None)
        if isinstance(raw_dist, (list, tuple)) and len(raw_dist) > int(slot_index):
            raw_slot = raw_dist[int(slot_index)]
            probs = getattr(raw_slot, "probs", None)
            if probs is not None:
                arr = probs.detach().cpu().numpy().reshape(-1).tolist()
                if len(arr) >= 3:
                    return [float(arr[0]), float(arr[1]), float(arr[2])]
            logits = getattr(raw_slot, "logits", None)
            if logits is not None:
                arr = torch.softmax(logits, dim=1).detach().cpu().numpy().reshape(-1).tolist()
                if len(arr) >= 3:
                    return [float(arr[0]), float(arr[1]), float(arr[2])]
    except Exception:
        return _try_predict_action_probs(model=model, obs=obs)
    return _try_predict_action_probs(model=model, obs=obs)


def _build_latest_shadow_observation(
    *,
    df: pd.DataFrame,
    window_size: int,
    initial_balance: float,
    trader_id: str,
    risk_params_override: dict[str, Any] | None,
    disable_dynamic_risk_scaling: bool,
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_stock_behavior_features: bool,
    fundamental_analyzer: Any | None,
    state_standardization_mode: str,
) -> tuple[np.ndarray | None, dict[str, float]]:
    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    env = _instantiate_with_supported_kwargs(
        TradingEnv,
        data=df,
        window_size=int(window_size),
        initial_balance=float(initial_balance),
        trader_id=str(trader_id),
        risk_manager=None,
        enable_dynamic_risk_scaling=not bool(disable_dynamic_risk_scaling),
        enable_fundamental=bool(enable_fundamental),
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        fundamental_analyzer=fundamental_analyzer if bool(enable_fundamental) else None,
        state_standardization_mode=str(state_standardization_mode or "window"),
    )
    if isinstance(risk_params_override, dict) and risk_params_override:
        try:
            env.risk_params.update(dict(risk_params_override))
        except Exception:
            pass
    env.reset(seed=0)
    try:
        latest_start = max(0, int(len(env.data)) - int(env.window_size))
        env.current_step = int(latest_start)
        obs = np.asarray(env._get_state(), dtype=np.float32)
    except Exception:
        return None, {}
    return obs, dict(_extract_runtime_risk_meta_from_env(env))


def _build_latest_seat_shadow_observation(
    *,
    symbol_to_df: dict[str, pd.DataFrame],
    target_symbol: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    target_position_buckets: list[float] | tuple[float, ...] | None,
    window_size: int,
    initial_balance: float,
    trader_id: str,
    risk_params_override: dict[str, Any] | None,
    disable_dynamic_risk_scaling: bool,
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_stock_behavior_features: bool,
    fundamental_analyzer: Any | None,
    fundamental_config: dict[str, Any] | None,
    state_standardization_mode: str,
) -> tuple[np.ndarray | None, dict[str, float], list[str]]:
    peers = [str(x) for x in sorted(symbol_to_df.keys()) if str(x) != str(target_symbol)]
    active_symbols = [str(target_symbol), *peers[: max(0, int(seat_symbol_count) - 1)]]
    env = _SeatPortfolioEnv(
        symbol_to_df=dict(symbol_to_df or {}),
        window_size=int(window_size),
        initial_balance=float(initial_balance),
        trader_id=str(trader_id),
        seed=0,
        seat_symbol_count=max(1, int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT)),
        action_space_family=action_space_family,
        target_position_buckets=target_position_buckets,
        risk_params_override=dict(risk_params_override or {}),
        disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
        enable_fundamental=bool(enable_fundamental),
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        fundamental_analyzer=fundamental_analyzer,
        fundamental_config=fundamental_config,
        state_standardization_mode=str(state_standardization_mode or "window"),
    )
    env.reset(seed=0, options={"fixed_active_symbols": active_symbols})
    try:
        latest_start = min(
            max(0, int(len(env._get_or_create_symbol_env(sym).data)) - int(env._window_size))
            for sym in env._active_symbols
        )
        env._current_step = int(latest_start)
        obs = np.asarray(env._build_state(), dtype=np.float32)
    except Exception:
        return None, {}, []
    sample_env = env._get_or_create_symbol_env(str(target_symbol))
    return obs, dict(_extract_runtime_risk_meta_from_env(sample_env)), list(active_symbols)


def _build_learning_fields_shadow_artifact(
    *,
    model: BaseAlgorithm,
    symbol_to_df: dict[str, pd.DataFrame],
    trader_type: str,
    run_id: str,
    as_of_date: str | None,
    manifest_path: Path,
    out_path: Path,
    artifact_id: str,
    initial_balance: float,
    window_size: int,
    risk_params_override: dict[str, Any] | None,
    disable_dynamic_risk_scaling: bool,
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_stock_behavior_features: bool,
    fundamental_analyzer: Any | None,
    fundamental_config: dict[str, Any] | None,
    state_standardization_mode: str,
    ready_for_learned_fields: bool,
    blocked_reasons: list[str],
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    seat_target_position_buckets: list[float] | tuple[float, ...] | None,
) -> dict[str, Any]:
    target_buckets = _normalize_seat_target_position_buckets(seat_target_position_buckets)
    observation_contract = _build_runtime_observation_contract(
        enable_fundamental=bool(enable_fundamental),
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(target_buckets),
    )
    symbols_payload: dict[str, Any] = {}
    env_family_effective = _normalize_env_family_id(env_family)
    action_space_family_effective = _normalize_action_space_family_id(
        action_space_family,
        env_family=env_family_effective,
    )
    for symbol, df in sorted((symbol_to_df or {}).items()):
        if df is None or getattr(df, "empty", True):
            continue
        active_symbols: list[str] = [str(symbol)]
        if env_family_effective == _SEAT_ENV_FAMILY_ID:
            obs, risk_meta, active_symbols = _build_latest_seat_shadow_observation(
                symbol_to_df=dict(symbol_to_df or {}),
                target_symbol=str(symbol),
                seat_symbol_count=int(seat_symbol_count),
                action_space_family=str(action_space_family_effective),
                target_position_buckets=list(target_buckets),
                window_size=int(window_size),
                initial_balance=float(initial_balance),
                trader_id=f"{str(trader_type)}_rl_shadow_reader",
                risk_params_override=dict(risk_params_override or {}),
                disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
                enable_fundamental=bool(enable_fundamental),
                enable_sector_features=bool(enable_sector_features),
                enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
                enable_cyq_features=bool(enable_cyq_features),
                enable_market_env_features=bool(enable_market_env_features),
                enable_market_env_probe_features=bool(enable_market_env_probe_features),
                enable_stock_behavior_features=bool(enable_stock_behavior_features),
                fundamental_analyzer=fundamental_analyzer,
                fundamental_config=fundamental_config,
                state_standardization_mode=str(state_standardization_mode or "window"),
            )
        else:
            obs, risk_meta = _build_latest_shadow_observation(
                df=df,
                window_size=int(window_size),
                initial_balance=float(initial_balance),
                trader_id=f"{str(trader_type)}_rl_shadow_reader",
                risk_params_override=dict(risk_params_override or {}),
                disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
                enable_fundamental=bool(enable_fundamental),
                enable_sector_features=bool(enable_sector_features),
                enable_cyq_features=bool(enable_cyq_features),
                enable_market_env_features=bool(enable_market_env_features),
                enable_market_env_probe_features=bool(enable_market_env_probe_features),
                enable_stock_behavior_features=bool(enable_stock_behavior_features),
                fundamental_analyzer=fundamental_analyzer,
                state_standardization_mode=str(state_standardization_mode or "window"),
            )
        if obs is None:
            continue
        _assert_observation_vector_matches_contract(
            stage=f"learning_fields_shadow:{str(symbol)}",
            observation_contract=observation_contract,
            observation=obs,
            source="shadow_observation_builder",
        )
        action, _ = model.predict(obs, deterministic=True)
        if env_family_effective == _SEAT_ENV_FAMILY_ID:
            if action_space_family_effective == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
                target_position_ratio_raw = _normalize_predicted_target_position_ratio_for_slot(
                    action,
                    slot_index=0,
                )
                action_id = None
                probs = None
            else:
                action_id = _normalize_predicted_action_id_for_slot(
                    action,
                    slot_index=0,
                    max_action_id=int(len(target_buckets) - 1),
                )
                probs = _try_predict_action_probs_for_slot(model=model, obs=obs, slot_index=0) or [
                    0.0
                ] * int(len(target_buckets))
        else:
            action_id = _normalize_predicted_action_id(action)
            probs = _try_predict_action_probs(model=model, obs=obs) or [0.0, 0.0, 0.0]
        max_pos = float(risk_meta.get("max_position_size") or 0.8)
        buy_step = float(risk_meta.get("buy_step_ratio") or 0.1)
        action_probs_payload: dict[str, float] | None = None
        if env_family_effective == _SEAT_ENV_FAMILY_ID:
            if action_space_family_effective == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
                intended_target = float(max(0.0, min(1.0, max_pos * float(target_position_ratio_raw))))
                bucket_probs = None
            else:
                bucket_ratio = float(target_buckets[max(0, min(int(action_id or 0), len(target_buckets) - 1))])
                intended_target = float(max(0.0, min(1.0, max_pos * bucket_ratio)))
                bucket_probs = {
                    f"bucket_{idx}": float(probs[idx]) if idx < len(probs) else 0.0
                    for idx in range(len(target_buckets))
                }
            current_ratio = 0.0
            urgency = float(max(0.0, min(1.0, abs(intended_target - current_ratio) / max(1e-6, max_pos))))
            if intended_target > current_ratio + 1e-6:
                action_name = "buy"
            elif intended_target < current_ratio - 1e-6:
                action_name = "sell"
            else:
                action_name = "hold"
            if action_space_family_effective == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
                action_probs_payload = None
            else:
                buy_prob = float(
                    sum(
                        bucket_probs.get(f"bucket_{idx}", 0.0)
                        for idx, r in enumerate(target_buckets)
                        if float(r) > 0.0
                    )
                )
                hold_prob = float(bucket_probs.get("bucket_0", 0.0))
                sell_prob = 0.0
                action_probs_payload = {
                    "hold": float(hold_prob),
                    "buy": float(buy_prob),
                    "sell": float(sell_prob),
                }
        else:
            p_hold = float(probs[0]) if len(probs) > 0 else 0.0
            p_buy = float(probs[1]) if len(probs) > 1 else 0.0
            p_sell = float(probs[2]) if len(probs) > 2 else 0.0
            if action_id == 1:
                intended_target = float(min(max_pos, max(buy_step, max_pos * max(0.0, p_buy))))
                urgency = float(min(1.0, max(0.0, p_buy)))
                action_name = "buy"
            elif action_id == 2:
                intended_target = 0.0
                urgency = float(min(1.0, max(0.0, p_sell)))
                action_name = "sell"
            else:
                intended_target = 0.0
                urgency = 0.0
                action_name = "hold"
            hold_prob = float(p_hold)
            buy_prob = float(p_buy)
            sell_prob = float(p_sell)
            bucket_probs = None
            action_probs_payload = {"hold": float(hold_prob), "buy": float(buy_prob), "sell": float(sell_prob)}

        symbols_payload[str(symbol)] = {
            "trader_intended_target_position": float(max(0.0, min(1.0, intended_target))),
            "urgency": float(max(0.0, min(1.0, urgency))),
            "action_name": str(action_name),
            "max_position_size": float(max_pos),
            "buy_step_ratio": float(buy_step),
            "observation_builder_id": str(observation_contract.get("observation_builder_id") or _OBS_BUILDER_ID),
            "observation_schema_version": str(observation_contract.get("schema_version") or ""),
            "feature_set_id": str(observation_contract.get("feature_set_id") or ""),
            "env_family": str(env_family_effective),
            "shadow_context_symbols": list(active_symbols),
        }
        if action_probs_payload is not None:
            symbols_payload[str(symbol)]["action_probs"] = dict(action_probs_payload)
        if action_id is not None:
            symbols_payload[str(symbol)]["action_id"] = int(action_id)
        if bucket_probs is not None:
            symbols_payload[str(symbol)]["action_bucket_probs"] = dict(bucket_probs)
            symbols_payload[str(symbol)]["target_bucket_id"] = int(action_id)
            symbols_payload[str(symbol)]["target_bucket_ratio"] = float(
                target_buckets[max(0, min(action_id, len(target_buckets) - 1))]
            )
        elif env_family_effective == _SEAT_ENV_FAMILY_ID and action_space_family_effective == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
            symbols_payload[str(symbol)]["target_position_ratio_raw"] = float(
                max(0.0, min(1.0, float(target_position_ratio_raw)))
            )

    payload = {
        "schema_version": 1,
        "facts_only": True,
        "mode": "shadow",
        "generated_at_utc": _utc_now_iso(),
        "trader_type": str(trader_type),
        "run_id": str(run_id),
        "as_of_date": str(as_of_date or ""),
        "manifest_path": str(manifest_path.as_posix()),
        "model_artifact_id": str(artifact_id),
        "ready_for_learned_fields": bool(ready_for_learned_fields),
        "blocked_reasons": [str(x) for x in list(blocked_reasons or []) if str(x)],
        "observation_contract": dict(observation_contract),
        "symbols": symbols_payload,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "status": "success",
        "path": str(out_path.as_posix()),
        "symbol_count": int(len(symbols_payload)),
        "ready_for_learned_fields": bool(ready_for_learned_fields),
    }


class _SeatPortfolioEnv(gym.Env):
    """席位级多资产训练环境（D1-1 最小版）。"""

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        *,
        symbol_to_df: dict[str, pd.DataFrame],
        window_size: int,
        initial_balance: float,
        trader_id: str,
        seed: int,
        seat_symbol_count: int = _DEFAULT_SEAT_SYMBOL_COUNT,
        action_space_family: str | None = None,
        risk_params_override: dict[str, Any] | None = None,
        disable_dynamic_risk_scaling: bool = False,
        risk_manager: Any | None = None,
        enable_fundamental: bool = False,
        enable_sector_features: bool = False,
        enable_sector_weak_moneyflow_features: bool = False,
        enable_cyq_features: bool = False,
        enable_market_env_features: bool = False,
        enable_market_env_probe_features: bool = False,
        enable_stock_behavior_features: bool = False,
        fundamental_analyzer: Any | None = None,
        fundamental_config: dict[str, Any] | None = None,
        reward_mode: str = RL_REWARD_MODE_FORMAL,
        turnover_penalty_coef: float = 0.0,
        invalid_action_penalty: float = 0.0,
        risk_pressure_reward_scale: float = 0.0,
        preferred_holding_count_min: int | None = None,
        preferred_holding_count_max: int | None = None,
        holding_count_penalty_coef: float = 0.0,
        target_position_buckets: list[float] | tuple[float, ...] | None = None,
        state_standardization_mode: str = "window",
    ) -> None:
        super().__init__()
        if not symbol_to_df:
            raise ValueError("symbol_to_df is empty")

        from strategies.ai_traders.trader_stable import (
            PORTFOLIO_FEATURE_NAMES,
            TradingEnv,
            build_portfolio_observation_features,
        )
        from strategies.risk.risk_manager import RiskManager

        self._portfolio_feature_count = int(len(PORTFOLIO_FEATURE_NAMES))
        self._build_portfolio_observation_features = build_portfolio_observation_features
        self._symbols = sorted(symbol_to_df.keys())
        self._symbol_to_df = dict(symbol_to_df)
        self._window_size = int(window_size)
        self._initial_balance = float(initial_balance)
        self._trader_id = str(trader_id)
        self._seat_symbol_count = max(1, int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT))
        self._action_space_family = _normalize_action_space_family_id(
            action_space_family,
            env_family=_SEAT_ENV_FAMILY_ID,
        )
        self._rng = np.random.default_rng(int(seed))
        self._risk_params_override = dict(risk_params_override or {})
        self._risk_manager = risk_manager or RiskManager()
        self._disable_dynamic_risk_scaling = bool(disable_dynamic_risk_scaling)
        self._reward_mode = _normalize_reward_mode(reward_mode)
        self._turnover_penalty_coef = float(turnover_penalty_coef or 0.0)
        self._invalid_action_penalty = float(invalid_action_penalty or 0.0)
        self._risk_pressure_reward_scale = float(max(0.0, float(risk_pressure_reward_scale or 0.0)))
        (
            self._preferred_holding_count_min,
            self._preferred_holding_count_max,
        ) = _normalize_preferred_holding_count_band(
            seat_symbol_count=int(self._seat_symbol_count),
            preferred_min=preferred_holding_count_min,
            preferred_max=preferred_holding_count_max,
        )
        self._holding_count_penalty_coef = float(max(0.0, float(holding_count_penalty_coef or 0.0)))
        self._state_standardization_mode = str(state_standardization_mode or "window").strip() or "window"
        self._target_buckets = _normalize_seat_target_position_buckets(target_position_buckets)
        self._enable_fundamental = bool(enable_fundamental)
        self._enable_sector_features = bool(enable_sector_features)
        self._enable_sector_weak_moneyflow_features = bool(enable_sector_weak_moneyflow_features)
        self._enable_cyq_features = bool(enable_cyq_features)
        self._enable_market_env_features = bool(enable_market_env_features)
        self._enable_market_env_probe_features = bool(enable_market_env_probe_features)
        self._enable_stock_behavior_features = bool(enable_stock_behavior_features)
        (
            self._enable_fundamental,
            self._fundamental_analyzer,
            _disabled_reason,
            _resolution_mode,
        ) = _resolve_optional_fundamental_analyzer(
            enable_requested=bool(self._enable_fundamental),
            fundamental_analyzer=fundamental_analyzer,
            fundamental_config=fundamental_config,
        )

        self._trading_env_cls = TradingEnv
        self._env_cache: dict[str, Any] = {}
        self._active_symbols: list[str] = []
        self._balance = float(self._initial_balance)
        self._positions: dict[str, float] = {}
        self._avg_costs: dict[str, float] = {}
        self._purchase_dates: dict[str, list[tuple[pd.Timestamp, float]]] = {}
        self._current_step = 0
        self._episode_count = 0
        self._episode_max_steps = 0
        self._performance_history: list[float] = []
        self._episode_buy_diagnostics = self._new_buy_execution_summary()
        self._episode_bucket_diagnostics = self._new_bucket_action_summary()
        self._episode_sell_diagnostics = self._new_sell_execution_summary()
        self._episode_risk_response_diagnostics = self._new_risk_response_summary()
        self._episode_cash_reserve_diagnostics = self._new_cash_reserve_summary()
        self._last_holding_style_summary: dict[str, Any] = {}
        self._last_risk_pressure_summary: dict[str, Any] = {}
        self._last_risk_pressure_reward_adjustment_raw = 0.0
        self._last_risk_pressure_reward_adjustment = 0.0
        self._last_active_symbols_snapshot: list[str] = []
        self._market_state_cache: dict[tuple[str, int], np.ndarray] = {}
        self._step_price_cache: dict[tuple[int, int, bool], float] = {}
        self._step_date_cache: dict[tuple[int, int, bool], pd.Timestamp | None] = {}

        sample_symbol = str(self._symbols[0])
        sample_env = self._get_or_create_symbol_env(sample_symbol)
        sample_obs = self._build_symbol_block(
            symbol=sample_symbol,
            env=sample_env,
            current_step=0,
            cash=float(self._initial_balance),
            total_portfolio_value=float(self._initial_balance),
        )
        self._per_symbol_obs_dim = int(len(sample_obs))
        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(int(self._per_symbol_obs_dim * self._seat_symbol_count + len(_SEAT_SUMMARY_FEATURE_NAMES)),),
            dtype=np.float32,
        )
        if self._action_space_family == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
            self.action_space = spaces.Box(
                low=0.0,
                high=1.0,
                shape=(int(self._seat_symbol_count),),
                dtype=np.float32,
            )
        else:
            self.action_space = spaces.MultiDiscrete(
                np.asarray([len(self._target_buckets)] * int(self._seat_symbol_count), dtype=np.int64)
            )

    def _get_sellable_shares(self, *, symbol: str, current_date: pd.Timestamp | None) -> float:
        shares = float(self._positions.get(str(symbol), 0.0) or 0.0)
        if shares <= 0.0:
            return 0.0
        lots = list(self._purchase_dates.get(str(symbol)) or [])
        if not lots:
            return float(shares)
        if current_date is None:
            return float(shares)
        current_ts = pd.Timestamp(current_date)
        sellable = 0.0
        for raw_lot_date, raw_lot_shares in lots:
            try:
                lot_ts = pd.Timestamp(raw_lot_date)
            except Exception:
                continue
            lot_shares = float(raw_lot_shares or 0.0)
            if lot_shares <= 0.0:
                continue
            if (current_ts - lot_ts).days >= 1:
                sellable += float(lot_shares)
        return float(max(0.0, min(float(shares), float(sellable))))

    def _consume_sellable_lots(
        self,
        *,
        symbol: str,
        shares_to_sell: float,
        current_date: pd.Timestamp | None,
    ) -> float:
        sell_qty = float(max(0.0, float(shares_to_sell or 0.0)))
        if sell_qty <= 0.0:
            return 0.0
        sym = str(symbol)
        lots = list(self._purchase_dates.get(sym) or [])
        if not lots:
            return float(min(float(self._positions.get(sym, 0.0) or 0.0), sell_qty))
        if current_date is None:
            return 0.0
        current_ts = pd.Timestamp(current_date)
        remaining = float(sell_qty)
        consumed = 0.0
        updated_lots: list[tuple[pd.Timestamp, float]] = []
        for raw_lot_date, raw_lot_shares in lots:
            try:
                lot_ts = pd.Timestamp(raw_lot_date)
            except Exception:
                continue
            lot_shares = float(raw_lot_shares or 0.0)
            if lot_shares <= 0.0:
                continue
            lot_sellable = bool((current_ts - lot_ts).days >= 1)
            if lot_sellable and remaining > 0.0:
                used = float(min(lot_shares, remaining))
                lot_shares -= float(used)
                remaining -= float(used)
                consumed += float(used)
            if lot_shares > 1e-12:
                updated_lots.append((lot_ts, float(lot_shares)))
        self._purchase_dates[sym] = list(updated_lots)
        return float(consumed)

    def _refresh_symbol_env_runtime_state(self, env: Any) -> Any:
        env.risk_manager = self._risk_manager
        current_risk_params = dict(getattr(env, "risk_params", {}) or {})
        latest_risk_params, runtime_diag = self._resolve_runtime_risk_params(fallback=current_risk_params)
        env.risk_params = dict(latest_risk_params)
        env.risk_params.update(self._risk_params_override)
        env.risk_manager_runtime_state_status = str(runtime_diag.get("status") or "unknown")
        env.risk_manager_runtime_state_error = runtime_diag.get("error")
        return env

    def _resolve_runtime_risk_params(
        self,
        *,
        fallback: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        getter = getattr(self._risk_manager, "get_trader_risk_params", None)
        if not callable(getter):
            return dict(fallback), {
                "status": "error",
                "error": "missing_get_trader_risk_params",
            }
        try:
            latest_risk_params = getter(self._trader_id)
        except Exception as exc:
            return dict(fallback), {
                "status": "error",
                "error": str(exc),
            }
        if not isinstance(latest_risk_params, dict):
            return dict(fallback), {
                "status": "error",
                "error": "invalid_risk_params_payload",
            }
        return dict(latest_risk_params), {"status": "updated", "error": None}

    def _get_symbol_asset_risk_params(self, symbol: str) -> dict[str, Any]:
        raw_asset_specific_risk = getattr(self._risk_manager, "asset_specific_risk", {})
        if not isinstance(raw_asset_specific_risk, dict):
            return {}
        raw_entry = raw_asset_specific_risk.get(str(symbol), {})
        return dict(raw_entry) if isinstance(raw_entry, dict) else {}

    def _resolve_symbol_risk_threshold(
        self,
        *,
        symbol: str,
        env_risk_params: dict[str, Any],
        key: str,
        default: float,
    ) -> float:
        asset_risk_params = self._get_symbol_asset_risk_params(symbol)
        raw_config = getattr(self._risk_manager, "config", {})
        config_map = raw_config if isinstance(raw_config, dict) else {}
        raw_value = asset_risk_params.get(
            key,
            config_map.get(key, env_risk_params.get(key, default)),
        )
        try:
            value = float(raw_value or default)
        except Exception:
            value = float(default)
        return float(value if value > 0.0 else default)

    def _new_sell_execution_summary(self) -> dict[str, Any]:
        return {
            "sell_trade_count": 0,
            "sell_stop_loss_count": 0,
            "sell_take_profit_count": 0,
            "sell_rebalance_count": 0,
            "sell_profit_trade_count": 0,
            "sell_loss_trade_count": 0,
            "sell_flat_trade_count": 0,
            "sell_realized_pnl_ratio_sum": 0.0,
            "sell_realized_pnl_ratio_count": 0,
            "sell_stop_loss_realized_pnl_ratio_sum": 0.0,
            "sell_stop_loss_realized_pnl_ratio_count": 0,
            "sell_take_profit_realized_pnl_ratio_sum": 0.0,
            "sell_take_profit_realized_pnl_ratio_count": 0,
            "sell_rebalance_realized_pnl_ratio_sum": 0.0,
            "sell_rebalance_realized_pnl_ratio_count": 0,
        }

    def _new_buy_execution_summary(self) -> dict[str, Any]:
        return {
            "requests": [],
        }

    def _uses_bucket_action_space(self) -> bool:
        return bool(self._action_space_family == _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID)

    def _new_bucket_action_summary(self) -> dict[str, Any]:
        if not self._uses_bucket_action_space():
            return {}
        return {
            "bucket_action_counts": {
                f"bucket_{idx}": 0
                for idx in range(int(len(self._target_buckets)))
            },
            "bucket_action_total": 0,
            "target_bucket_id_sum": 0.0,
            "target_position_ratio_sum": 0.0,
        }

    def _new_risk_response_summary(self) -> dict[str, Any]:
        return {
            "stop_loss": {
                "seen_count": 0,
                "de_risking_count": 0,
                "holding_risk_count": 0,
                "adding_risk_count": 0,
                "de_risk_ratio_sum": 0.0,
                "de_risk_ratio_count": 0,
            },
            "take_profit": {
                "seen_count": 0,
                "de_risking_count": 0,
                "holding_risk_count": 0,
                "adding_risk_count": 0,
                "de_risk_ratio_sum": 0.0,
                "de_risk_ratio_count": 0,
            },
        }

    def _new_cash_reserve_summary(self) -> dict[str, Any]:
        return {
            "step_count": 0,
            "pressured_step_count": 0,
            "cash_reserve_ratio_sum": 0.0,
            "reserved_cash_target_sum": 0.0,
            "deployable_cash_target_hint_sum": 0.0,
        }

    def _record_cash_reserve_diagnostic(self, controls: dict[str, Any] | None) -> None:
        raw = controls if isinstance(controls, dict) else {}
        stats = self._episode_cash_reserve_diagnostics if isinstance(self._episode_cash_reserve_diagnostics, dict) else {}
        if not stats:
            stats = self._new_cash_reserve_summary()
            self._episode_cash_reserve_diagnostics = stats
        cash_reserve_ratio = float(max(0.0, float(raw.get("cash_reserve_ratio") or 0.0)))
        reserved_cash_target = float(max(0.0, float(raw.get("reserved_cash_target") or 0.0)))
        deployable_cash_target_hint = float(max(0.0, float(raw.get("deployable_cash_target_hint") or 0.0)))
        stop_loss_count = int(raw.get("stop_loss_count") or 0)
        take_profit_count = int(raw.get("take_profit_count") or 0)
        stats["step_count"] = int(stats.get("step_count") or 0) + 1
        if cash_reserve_ratio > 0.0 or stop_loss_count > 0 or take_profit_count > 0:
            stats["pressured_step_count"] = int(stats.get("pressured_step_count") or 0) + 1
            stats["cash_reserve_ratio_sum"] = float(stats.get("cash_reserve_ratio_sum") or 0.0) + float(cash_reserve_ratio)
            stats["reserved_cash_target_sum"] = float(stats.get("reserved_cash_target_sum") or 0.0) + float(reserved_cash_target)
            stats["deployable_cash_target_hint_sum"] = float(stats.get("deployable_cash_target_hint_sum") or 0.0) + float(deployable_cash_target_hint)

    def _record_risk_response_diagnostic(
        self,
        *,
        signal: str,
        response_quality: str,
        de_risk_ratio: float,
    ) -> None:
        stats = self._episode_risk_response_diagnostics if isinstance(self._episode_risk_response_diagnostics, dict) else {}
        if not stats:
            stats = self._new_risk_response_summary()
            self._episode_risk_response_diagnostics = stats
        signal0 = str(signal or "").strip().lower()
        if signal0 not in {"stop_loss", "take_profit"}:
            return
        node = stats.get(signal0) if isinstance(stats.get(signal0), dict) else {}
        if not node:
            node = self._new_risk_response_summary().get(signal0) or {}
        node["seen_count"] = int(node.get("seen_count") or 0) + 1
        response0 = str(response_quality or "").strip().lower()
        if response0 == "de_risking":
            node["de_risking_count"] = int(node.get("de_risking_count") or 0) + 1
        elif response0 == "adding_risk":
            node["adding_risk_count"] = int(node.get("adding_risk_count") or 0) + 1
        else:
            node["holding_risk_count"] = int(node.get("holding_risk_count") or 0) + 1
        ratio = float(max(0.0, min(1.0, float(de_risk_ratio or 0.0))))
        node["de_risk_ratio_sum"] = float(node.get("de_risk_ratio_sum") or 0.0) + float(ratio)
        node["de_risk_ratio_count"] = int(node.get("de_risk_ratio_count") or 0) + 1
        stats[signal0] = dict(node)

    def _record_risk_response_from_pressure_summary(self, risk_pressure_summary: dict[str, Any]) -> None:
        payload = risk_pressure_summary if isinstance(risk_pressure_summary, dict) else {}
        per_symbol = payload.get("per_symbol") if isinstance(payload.get("per_symbol"), dict) else {}
        for row in per_symbol.values():
            item = row if isinstance(row, dict) else {}
            self._record_risk_response_diagnostic(
                signal=str(item.get("signal") or ""),
                response_quality=str(item.get("response_quality") or ""),
                de_risk_ratio=float(item.get("de_risk_ratio") or 0.0),
            )

    def _build_risk_response_summary(self) -> dict[str, Any]:
        stats = self._episode_risk_response_diagnostics if isinstance(self._episode_risk_response_diagnostics, dict) else {}

        def _build_node(signal: str) -> dict[str, Any]:
            raw = stats.get(signal) if isinstance(stats.get(signal), dict) else {}
            seen = int(raw.get("seen_count") or 0)
            de_risking = int(raw.get("de_risking_count") or 0)
            holding_risk = int(raw.get("holding_risk_count") or 0)
            adding_risk = int(raw.get("adding_risk_count") or 0)
            ratio_count = int(raw.get("de_risk_ratio_count") or 0)
            avg_ratio = (
                float(float(raw.get("de_risk_ratio_sum") or 0.0) / float(ratio_count))
                if ratio_count > 0
                else None
            )
            return {
                "seen_count": int(seen),
                "de_risking_count": int(de_risking),
                "holding_risk_count": int(holding_risk),
                "adding_risk_count": int(adding_risk),
                "de_risk_rate": (float(de_risking) / float(seen) if seen > 0 else None),
                "adding_risk_rate": (float(adding_risk) / float(seen) if seen > 0 else None),
                "avg_de_risk_ratio": avg_ratio,
            }

        return {
            "by_signal": {
                "stop_loss": _build_node("stop_loss"),
                "take_profit": _build_node("take_profit"),
            }
        }

    def _build_cash_reserve_summary(self) -> dict[str, Any]:
        stats = self._episode_cash_reserve_diagnostics if isinstance(self._episode_cash_reserve_diagnostics, dict) else {}
        step_count = int(stats.get("step_count") or 0)
        pressured_step_count = int(stats.get("pressured_step_count") or 0)

        def _mean(sum_key: str) -> float | None:
            if pressured_step_count <= 0:
                return None
            return float(float(stats.get(sum_key) or 0.0) / float(pressured_step_count))

        return {
            "step_count": int(step_count),
            "pressured_step_count": int(pressured_step_count),
            "cash_reserve_ratio_mean": _mean("cash_reserve_ratio_sum"),
            "reserved_cash_target_mean": _mean("reserved_cash_target_sum"),
            "deployable_cash_target_hint_mean": _mean("deployable_cash_target_hint_sum"),
        }

    def _build_buy_execution_summary(self) -> dict[str, Any]:
        stats = dict(self._episode_buy_diagnostics or {})
        rows = stats.get("requests") if isinstance(stats.get("requests"), list) else []
        requested = 0.0
        executed = 0.0
        buy_trade_count = 0
        buy_partial_fill_count = 0
        buy_zero_fill_count = 0
        buy_lot_size_adjusted_count = 0
        buy_lot_size_blocked_count = 0
        buy_reallocation_fill_count = 0
        buy_reallocated_value_total = 0.0
        for row in rows:
            item = row if isinstance(row, dict) else {}
            requested_value = float(item.get("requested_value") or 0.0)
            executed_value = float(item.get("executed_value") or 0.0)
            requested += float(requested_value)
            executed += float(executed_value)
            if executed_value > 0.0:
                buy_trade_count += 1
            else:
                buy_zero_fill_count += 1
            if executed_value > 0.0 and executed_value + 1e-9 < requested_value:
                buy_partial_fill_count += 1
            if bool(item.get("lot_size_adjusted")):
                buy_lot_size_adjusted_count += 1
            if bool(item.get("lot_size_blocked")) and executed_value <= 1e-9:
                buy_lot_size_blocked_count += 1
            buy_reallocation_fill_count += int(item.get("reallocation_fill_count") or 0)
            buy_reallocated_value_total += float(item.get("reallocated_value") or 0.0)
        fill_ratio = float(executed / requested) if requested > 0.0 else None
        return {
            "buy_request_count": int(len(rows)),
            "buy_trade_count": int(buy_trade_count),
            "buy_partial_fill_count": int(buy_partial_fill_count),
            "buy_zero_fill_count": int(buy_zero_fill_count),
            "buy_lot_size_adjusted_count": int(buy_lot_size_adjusted_count),
            "buy_lot_size_blocked_count": int(buy_lot_size_blocked_count),
            "buy_reallocation_fill_count": int(buy_reallocation_fill_count),
            "buy_reallocated_value_total": float(buy_reallocated_value_total),
            "requested_value_total": float(requested),
            "executed_value_total": float(executed),
            "fill_ratio_total": fill_ratio,
            "buy_lot_size": int(_A_SHARE_BUY_LOT_SIZE),
        }

    def _build_bucket_action_summary(self) -> dict[str, Any]:
        if not self._uses_bucket_action_space():
            return {}
        stats = dict(self._episode_bucket_diagnostics or {})
        counts_raw = stats.get("bucket_action_counts") if isinstance(stats.get("bucket_action_counts"), dict) else {}
        counts = {
            f"bucket_{idx}": int(counts_raw.get(f"bucket_{idx}", 0) or 0)
            for idx in range(int(len(self._target_buckets)))
        }
        total = int(stats.get("bucket_action_total") or 0)
        if total <= 0:
            total = int(sum(int(v or 0) for v in counts.values()))
        rates = {
            key: (float(value) / float(total) if total > 0 else 0.0)
            for key, value in counts.items()
        }
        last_bucket_key = f"bucket_{max(0, int(len(self._target_buckets)) - 1)}"
        zero_bucket_count = int(counts.get("bucket_0", 0) or 0)
        top_bucket_count = int(counts.get(last_bucket_key, 0) or 0)
        edge_bucket_count = int(zero_bucket_count + (top_bucket_count if last_bucket_key != "bucket_0" else 0))
        edge_bucket_rate = float(edge_bucket_count / total) if total > 0 else None
        non_edge_bucket_rate = float(max(0.0, 1.0 - float(edge_bucket_rate or 0.0))) if total > 0 else None
        distinct_bucket_count = int(sum(1 for value in counts.values() if int(value or 0) > 0))
        avg_target_bucket_id = (
            float(stats.get("target_bucket_id_sum") or 0.0) / float(total)
            if total > 0
            else None
        )
        avg_target_position_ratio = (
            float(stats.get("target_position_ratio_sum") or 0.0) / float(total)
            if total > 0
            else None
        )
        saturation_min_total = int(max(8, len(self._target_buckets)))
        bucket_saturation_suspected = bool(
            total >= saturation_min_total
            and float(edge_bucket_rate or 0.0) >= 0.85
            and int(distinct_bucket_count) <= 2
        )
        return {
            "configured_bucket_count": int(len(self._target_buckets)),
            "configured_target_position_buckets": [float(x) for x in self._target_buckets],
            "bucket_action_counts": dict(counts),
            "bucket_action_rates": dict(rates),
            "bucket_action_total": int(total),
            "zero_bucket_rate": float(rates.get("bucket_0", 0.0) or 0.0) if total > 0 else None,
            "top_bucket_rate": float(rates.get(last_bucket_key, 0.0) or 0.0) if total > 0 else None,
            "edge_bucket_rate": edge_bucket_rate,
            "non_edge_bucket_rate": non_edge_bucket_rate,
            "distinct_bucket_count": int(distinct_bucket_count),
            "avg_target_bucket_id": avg_target_bucket_id,
            "avg_target_position_ratio": avg_target_position_ratio,
            "bucket_saturation_suspected": bool(bucket_saturation_suspected),
        }

    def _record_buy_execution_request(self, *, requested_value: float) -> int:
        stats = self._episode_buy_diagnostics if isinstance(self._episode_buy_diagnostics, dict) else {}
        if not stats:
            stats = self._new_buy_execution_summary()
            self._episode_buy_diagnostics = stats
        requested = float(max(0.0, float(requested_value or 0.0)))
        rows = stats.get("requests") if isinstance(stats.get("requests"), list) else None
        if rows is None:
            rows = []
            stats["requests"] = rows
        rows.append(
            {
                "requested_value": float(requested),
                "executed_value": 0.0,
                "first_pass_requested_shares": 0.0,
                "first_pass_executed_shares": 0.0,
                "lot_size_adjusted": False,
                "lot_size_blocked": False,
                "reallocation_fill_count": 0,
                "reallocated_value": 0.0,
            }
        )
        return int(len(rows) - 1)

    def _record_buy_execution_first_pass(
        self,
        *,
        request_index: int,
        requested_shares: float,
        executed_shares: float,
        executed_value: float,
    ) -> None:
        stats = self._episode_buy_diagnostics if isinstance(self._episode_buy_diagnostics, dict) else {}
        rows = stats.get("requests") if isinstance(stats.get("requests"), list) else []
        if not (0 <= int(request_index) < len(rows)):
            return
        row = rows[int(request_index)] if isinstance(rows[int(request_index)], dict) else {}
        requested = float(max(0.0, float(requested_shares or 0.0)))
        executed_qty = float(max(0.0, float(executed_shares or 0.0)))
        executed_amt = float(max(0.0, float(executed_value or 0.0)))
        row["executed_value"] = float(row.get("executed_value") or 0.0) + float(executed_amt)
        row["first_pass_requested_shares"] = float(requested)
        row["first_pass_executed_shares"] = float(executed_qty)
        if requested > 0.0 and executed_qty > 0.0 and abs(executed_qty - requested) > 1e-9:
            row["lot_size_adjusted"] = True
        lot = int(max(1, int(_A_SHARE_BUY_LOT_SIZE)))
        if requested > 0.0 and executed_qty <= 0.0 and requested < float(lot):
            row["lot_size_blocked"] = True
        rows[int(request_index)] = dict(row)

    def _record_buy_execution_reallocation(
        self,
        *,
        request_index: int,
        executed_shares: float,
        executed_value: float,
    ) -> None:
        stats = self._episode_buy_diagnostics if isinstance(self._episode_buy_diagnostics, dict) else {}
        rows = stats.get("requests") if isinstance(stats.get("requests"), list) else []
        if not (0 <= int(request_index) < len(rows)):
            return
        row = rows[int(request_index)] if isinstance(rows[int(request_index)], dict) else {}
        executed_qty = float(max(0.0, float(executed_shares or 0.0)))
        executed_amt = float(max(0.0, float(executed_value or 0.0)))
        if executed_qty <= 0.0 or executed_amt <= 0.0:
            return
        row["executed_value"] = float(row.get("executed_value") or 0.0) + float(executed_amt)
        row["reallocation_fill_count"] = int(row.get("reallocation_fill_count") or 0) + 1
        row["reallocated_value"] = float(row.get("reallocated_value") or 0.0) + float(executed_amt)
        row["lot_size_blocked"] = False
        rows[int(request_index)] = dict(row)

    def _record_bucket_action_diagnostic(
        self,
        *,
        bucket_id: int,
        target_position_ratio: float,
    ) -> None:
        if not self._uses_bucket_action_space():
            return
        stats = self._episode_bucket_diagnostics if isinstance(self._episode_bucket_diagnostics, dict) else {}
        if not stats:
            stats = self._new_bucket_action_summary()
            self._episode_bucket_diagnostics = stats
        bucket_idx = int(max(0, min(int(bucket_id or 0), int(len(self._target_buckets) - 1))))
        counts = stats.get("bucket_action_counts") if isinstance(stats.get("bucket_action_counts"), dict) else {}
        if not counts:
            counts = {
                f"bucket_{idx}": 0
                for idx in range(int(len(self._target_buckets)))
            }
            stats["bucket_action_counts"] = counts
        key = f"bucket_{bucket_idx}"
        counts[key] = int(counts.get(key, 0) or 0) + 1
        stats["bucket_action_total"] = int(stats.get("bucket_action_total") or 0) + 1
        stats["target_bucket_id_sum"] = float(stats.get("target_bucket_id_sum") or 0.0) + float(bucket_idx)
        stats["target_position_ratio_sum"] = float(stats.get("target_position_ratio_sum") or 0.0) + float(
            max(0.0, float(target_position_ratio or 0.0))
        )

    def _round_down_buy_shares_to_lot_size(self, raw_shares: float) -> float:
        shares = float(max(0.0, float(raw_shares or 0.0)))
        lot = int(max(1, int(_A_SHARE_BUY_LOT_SIZE)))
        return float(int(shares // lot) * lot)

    def _build_tradability_market_snapshot(
        self,
        *,
        symbol: str,
        current_step: int,
        for_trade: bool,
    ) -> pd.DataFrame:
        sym = str(symbol)
        env = self._get_or_create_symbol_env(sym)
        data = getattr(env, "data", None)
        if data is None or len(getattr(data, "index", [])) <= 0:
            return pd.DataFrame()
        offset = int(self._window_size) if bool(for_trade) else int(self._window_size) - 1
        idx = max(0, min(int(current_step) + int(offset), int(len(data.index)) - 1))
        try:
            row = data.iloc[idx]
        except Exception:
            return pd.DataFrame()
        bar_date = self._get_step_date(env=env, current_step=int(current_step), for_trade=bool(for_trade))
        payload = {
            "symbol": sym,
            "bar_date": pd.Timestamp(bar_date).strftime("%Y%m%d") if bar_date is not None else "",
            "open": float(row.get("open", 0.0) or 0.0),
            "high": float(row.get("high", 0.0) or 0.0),
            "low": float(row.get("low", 0.0) or 0.0),
            "close": float(row.get("close", 0.0) or 0.0),
            "volume": float(row.get("volume", 0.0) or 0.0),
        }
        return pd.DataFrame([payload]).set_index("symbol")

    def _check_symbol_tradability(
        self,
        *,
        symbol: str,
        side: str,
        current_step: int,
        current_date: pd.Timestamp | None,
        for_trade: bool,
    ) -> dict[str, Any]:
        dt = pd.Timestamp(current_date).strftime("%Y%m%d") if current_date is not None else ""
        snapshot = self._build_tradability_market_snapshot(
            symbol=str(symbol),
            current_step=int(current_step),
            for_trade=bool(for_trade),
        )
        suspended: set[str] | None = None
        stk_limit: dict[str, dict[str, float]] | None = None
        if dt:
            try:
                suspended = load_suspend_snapshot(dt)
            except Exception:
                suspended = None
            try:
                stk_limit = load_stk_limit_snapshot(dt)
            except Exception:
                stk_limit = None
        result = check_tradability_from_snapshot(
            symbol=str(symbol),
            as_of_date=str(dt),
            market_snapshot=snapshot,
            suspended=suspended,
            stk_limit=stk_limit,
            side=str(side),
            price_field="close",
            require_bar_date_match=True,
        )
        return {
            "is_tradable": bool(getattr(result, "is_tradable", True)),
            "reasons": list(getattr(result, "reasons", []) or []),
            "details": dict(getattr(result, "details", {}) or {}),
        }

    def _build_sell_execution_summary(self) -> dict[str, Any]:
        stats = dict(self._episode_sell_diagnostics or {})

        def _mean(sum_key: str, count_key: str) -> float | None:
            try:
                count = int(stats.get(count_key) or 0)
                if count <= 0:
                    return None
                return float(float(stats.get(sum_key) or 0.0) / float(count))
            except Exception:
                return None

        return {
            "sell_trade_count": int(stats.get("sell_trade_count") or 0),
            "by_signal": {
                "stop_loss": int(stats.get("sell_stop_loss_count") or 0),
                "take_profit": int(stats.get("sell_take_profit_count") or 0),
                "rebalance": int(stats.get("sell_rebalance_count") or 0),
            },
            "sell_profit_trade_count": int(stats.get("sell_profit_trade_count") or 0),
            "sell_loss_trade_count": int(stats.get("sell_loss_trade_count") or 0),
            "sell_flat_trade_count": int(stats.get("sell_flat_trade_count") or 0),
            "trade_win_rate": (
                float(int(stats.get("sell_profit_trade_count") or 0)) / float(int(stats.get("sell_trade_count") or 0))
                if int(stats.get("sell_trade_count") or 0) > 0
                else None
            ),
            "realized_pnl_ratio_mean": _mean("sell_realized_pnl_ratio_sum", "sell_realized_pnl_ratio_count"),
            "stop_loss_realized_pnl_ratio_mean": _mean(
                "sell_stop_loss_realized_pnl_ratio_sum",
                "sell_stop_loss_realized_pnl_ratio_count",
            ),
            "take_profit_realized_pnl_ratio_mean": _mean(
                "sell_take_profit_realized_pnl_ratio_sum",
                "sell_take_profit_realized_pnl_ratio_count",
            ),
            "rebalance_realized_pnl_ratio_mean": _mean(
                "sell_rebalance_realized_pnl_ratio_sum",
                "sell_rebalance_realized_pnl_ratio_count",
            ),
        }

    def _record_sell_execution_diagnostic(self, *, signal: str, pnl_ratio: float) -> None:
        stats = self._episode_sell_diagnostics if isinstance(self._episode_sell_diagnostics, dict) else {}
        if not stats:
            stats = self._new_sell_execution_summary()
            self._episode_sell_diagnostics = stats
        signal0 = str(signal or "hold").strip().lower()
        bucket = "rebalance"
        if signal0 == "stop_loss":
            bucket = "stop_loss"
        elif signal0 == "take_profit":
            bucket = "take_profit"
        stats["sell_trade_count"] = int(stats.get("sell_trade_count") or 0) + 1
        if float(pnl_ratio) > 0.0:
            stats["sell_profit_trade_count"] = int(stats.get("sell_profit_trade_count") or 0) + 1
        elif float(pnl_ratio) < 0.0:
            stats["sell_loss_trade_count"] = int(stats.get("sell_loss_trade_count") or 0) + 1
        else:
            stats["sell_flat_trade_count"] = int(stats.get("sell_flat_trade_count") or 0) + 1
        stats["sell_realized_pnl_ratio_sum"] = float(stats.get("sell_realized_pnl_ratio_sum") or 0.0) + float(pnl_ratio)
        stats["sell_realized_pnl_ratio_count"] = int(stats.get("sell_realized_pnl_ratio_count") or 0) + 1
        count_key = f"sell_{bucket}_count"
        sum_key = f"sell_{bucket}_realized_pnl_ratio_sum"
        ratio_count_key = f"sell_{bucket}_realized_pnl_ratio_count"
        stats[count_key] = int(stats.get(count_key) or 0) + 1
        stats[sum_key] = float(stats.get(sum_key) or 0.0) + float(pnl_ratio)
        stats[ratio_count_key] = int(stats.get(ratio_count_key) or 0) + 1

    def _build_symbol_env(self, symbol: str) -> Any:
        env = _instantiate_with_supported_kwargs(
            self._trading_env_cls,
            data=self._symbol_to_df[str(symbol)],
            window_size=self._window_size,
            initial_balance=self._initial_balance,
            trader_id=self._trader_id,
            risk_manager=self._risk_manager,
            enable_dynamic_risk_scaling=not self._disable_dynamic_risk_scaling,
            enable_fundamental=bool(self._enable_fundamental),
            enable_sector_features=bool(self._enable_sector_features),
            enable_sector_weak_moneyflow_features=bool(self._enable_sector_weak_moneyflow_features),
            enable_cyq_features=bool(self._enable_cyq_features),
            enable_market_env_features=bool(self._enable_market_env_features),
            enable_market_env_probe_features=bool(self._enable_market_env_probe_features),
            enable_stock_behavior_features=bool(self._enable_stock_behavior_features),
            fundamental_analyzer=self._fundamental_analyzer if self._enable_fundamental else None,
            reward_mode=self._reward_mode,
            turnover_penalty_coef=float(self._turnover_penalty_coef),
            invalid_action_penalty=float(self._invalid_action_penalty),
            state_standardization_mode=self._state_standardization_mode,
        )
        env = self._refresh_symbol_env_runtime_state(env)
        return self._prepare_symbol_env_fast_views(env)

    def _get_or_create_symbol_env(self, symbol: str) -> Any:
        sym = str(symbol)
        env = self._env_cache.get(sym)
        if env is None:
            env = self._build_symbol_env(sym)
            self._env_cache[sym] = env
        env = self._refresh_symbol_env_runtime_state(env)
        return self._prepare_symbol_env_fast_views(env)

    def _prepare_symbol_env_fast_views(self, env: Any) -> Any:
        if bool(getattr(env, "_seat_fast_views_ready", False)):
            return env
        data = getattr(env, "data", None)
        close_values = None
        date_values = None
        try:
            if data is not None and "close" in getattr(data, "columns", []):
                close_values = np.asarray(data["close"], dtype=np.float32).reshape(-1)
        except Exception:
            close_values = None
        try:
            if data is not None and "date" in getattr(data, "columns", []):
                raw_dates = pd.to_datetime(data["date"], errors="coerce")
            else:
                raw_dates = pd.to_datetime(getattr(data, "index", []), errors="coerce")
            date_values = [
                (pd.Timestamp(item) if not pd.isna(item) else None)
                for item in list(raw_dates)
            ]
        except Exception:
            date_values = None
        try:
            setattr(env, "_seat_cached_close_values", close_values)
            setattr(env, "_seat_cached_date_values", date_values)
            setattr(env, "_seat_fast_views_ready", True)
        except Exception:
            pass
        return env

    def _clear_runtime_observation_caches(self) -> None:
        self._market_state_cache.clear()
        self._step_price_cache.clear()
        self._step_date_cache.clear()

    def _select_active_symbols(self, *, seed: int | None = None, options: dict[str, Any] | None = None) -> list[str]:
        options = options if isinstance(options, dict) else {}
        fixed = options.get("fixed_active_symbols")
        if isinstance(fixed, (list, tuple)):
            normalized = [str(x).strip() for x in fixed if str(x).strip() in self._symbol_to_df]
            deduped = list(dict.fromkeys(normalized))
            if deduped:
                return deduped[: int(self._seat_symbol_count)]
        if len(self._symbols) <= int(self._seat_symbol_count):
            return list(self._symbols)
        rng = np.random.default_rng(int(seed)) if seed is not None else self._rng
        idx = rng.choice(len(self._symbols), size=int(self._seat_symbol_count), replace=False)
        return [self._symbols[int(i)] for i in np.asarray(idx).reshape(-1).tolist()]

    def _get_step_price(self, *, env: Any, current_step: int, for_trade: bool) -> float:
        env = self._prepare_symbol_env_fast_views(env)
        offset = int(self._window_size) if bool(for_trade) else int(self._window_size) - 1
        idx = max(0, min(int(current_step) + int(offset), int(len(env.data)) - 1))
        cache_key = (id(env), int(idx), bool(for_trade))
        cached = self._step_price_cache.get(cache_key)
        if cached is not None:
            return float(cached)
        try:
            close_values = getattr(env, "_seat_cached_close_values", None)
            if isinstance(close_values, np.ndarray) and int(idx) < int(len(close_values)):
                out = float(close_values[int(idx)] or 0.0)
            else:
                out = float(env.data.iloc[idx]["close"])
            self._step_price_cache[cache_key] = float(out)
            return float(out)
        except Exception:
            return 0.0

    def _get_step_date(self, *, env: Any, current_step: int, for_trade: bool) -> pd.Timestamp | None:
        env = self._prepare_symbol_env_fast_views(env)
        offset = int(self._window_size) if bool(for_trade) else int(self._window_size) - 1
        data = getattr(env, "data", None)
        if data is None:
            return None
        idx = max(0, min(int(current_step) + int(offset), int(len(data.index)) - 1))
        cache_key = (id(env), int(idx), bool(for_trade))
        if cache_key in self._step_date_cache:
            return self._step_date_cache.get(cache_key)
        try:
            date_values = getattr(env, "_seat_cached_date_values", None)
            out_ts: pd.Timestamp | None = None
            if isinstance(date_values, list) and int(idx) < len(date_values):
                raw = date_values[int(idx)]
                out_ts = pd.Timestamp(raw) if raw is not None else None
            elif "date" in getattr(data, "columns", []):
                out = data.iloc[idx]["date"]
                out_ts = pd.Timestamp(out)
            else:
                out = data.index[idx]
                if isinstance(out, (pd.Timestamp, np.datetime64, datetime, date, str)):
                    out_ts = pd.Timestamp(out)
            self._step_date_cache[cache_key] = out_ts
            return out_ts
        except Exception:
            return None

    def _get_total_portfolio_value(self, *, current_step: int, for_trade: bool) -> float:
        total = float(self._balance)
        for sym in self._active_symbols:
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            if shares <= 0.0:
                continue
            env = self._get_or_create_symbol_env(sym)
            total += float(shares * self._get_step_price(env=env, current_step=current_step, for_trade=for_trade))
        return float(max(0.0, total))

    def _build_symbol_block(
        self,
        *,
        symbol: str,
        env: Any,
        current_step: int,
        cash: float,
        total_portfolio_value: float,
        symbol_view: dict[str, Any] | None = None,
    ) -> np.ndarray:
        cache_key = (str(symbol), int(max(0, current_step)))
        market_state = self._market_state_cache.get(cache_key)
        if market_state is None:
            try:
                env.current_step = int(max(0, current_step))
                env.balance = float(self._initial_balance)
                env.shares_held = 0.0
                state = np.asarray(env._get_state(), dtype=np.float32)
            except Exception:
                state = np.zeros(int(self._per_symbol_obs_dim or 0), dtype=np.float32)
            market_state = (
                state[:-self._portfolio_feature_count] if state.size >= self._portfolio_feature_count else state
            ).astype(np.float32, copy=False)
            self._market_state_cache[cache_key] = market_state.copy()
        view = dict(symbol_view or {})
        close0 = float(view.get("current_price") or 0.0) if view else self._get_step_price(env=env, current_step=current_step, for_trade=False)
        shares = float(view.get("shares") or 0.0) if view else float(self._positions.get(str(symbol), 0.0) or 0.0)
        runtime_risk_meta = (
            dict(view.get("runtime_risk_meta") or {})
            if view
            else _extract_runtime_risk_meta_from_env(env)
        )
        max_position_size = float(runtime_risk_meta.get("max_position_size") or 0.8)
        portfolio_state = self._build_portfolio_observation_features(
            cash=float(cash),
            shares_held=float(shares),
            close0=float(close0),
            max_position_size=float(max_position_size),
            total_portfolio_value=float(total_portfolio_value),
        )
        slot_position_context = (
            self._build_slot_position_context_features_from_view(
                symbol_view=view,
                total_portfolio_value=float(total_portfolio_value),
            )
            if view
            else self._build_slot_position_context_features(
                symbol=str(symbol),
                current_step=int(current_step),
                total_portfolio_value=float(total_portfolio_value),
                for_trade=False,
            )
        )
        return np.concatenate(
            [
                market_state,
                np.asarray(portfolio_state, dtype=np.float32),
                np.asarray(slot_position_context, dtype=np.float32),
            ]
        ).astype(np.float32)

    def _build_slot_position_context_features_from_view(
        self,
        *,
        symbol_view: dict[str, Any],
        total_portfolio_value: float,
    ) -> np.ndarray:
        view = dict(symbol_view or {})
        shares = float(view.get("shares") or 0.0)
        if shares <= 0.0:
            return np.zeros(len(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES), dtype=np.float32)
        current_price = float(view.get("current_price") or 0.0)
        if current_price <= 0.0:
            return np.zeros(len(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES), dtype=np.float32)
        sellable_shares = float(view.get("sellable_shares") or 0.0)
        locked_shares = float(view.get("locked_shares") or 0.0)
        pv = float(max(0.0, float(total_portfolio_value or 0.0)))
        sellable_position_ratio = float((sellable_shares * current_price) / pv) if pv > 0.0 else 0.0
        locked_position_ratio = float((locked_shares * current_price) / pv) if pv > 0.0 else 0.0
        unrealized_pnl_ratio = float(view.get("pnl_ratio") or 0.0)
        signal = str(view.get("signal") or "hold")
        stop_loss_progress_ratio = float(view.get("stop_loss_progress_ratio") or 0.0)
        take_profit_progress_ratio = float(view.get("take_profit_progress_ratio") or 0.0)
        return np.asarray(
            [
                float(max(0.0, min(1.0, sellable_position_ratio))),
                float(max(0.0, min(1.0, locked_position_ratio))),
                float(unrealized_pnl_ratio),
                float(1.0 if str(signal) == "stop_loss" else 0.0),
                float(1.0 if str(signal) == "take_profit" else 0.0),
                float(stop_loss_progress_ratio),
                float(take_profit_progress_ratio),
            ],
            dtype=np.float32,
        )

    def _build_slot_position_context_features(
        self,
        *,
        symbol: str,
        current_step: int,
        total_portfolio_value: float,
        for_trade: bool,
    ) -> np.ndarray:
        sym = str(symbol)
        shares = float(self._positions.get(sym, 0.0) or 0.0)
        if shares <= 0.0:
            return np.zeros(len(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES), dtype=np.float32)
        env = self._get_or_create_symbol_env(sym)
        current_price = self._get_step_price(env=env, current_step=int(current_step), for_trade=bool(for_trade))
        current_date = self._get_step_date(env=env, current_step=int(current_step), for_trade=bool(for_trade))
        if current_price <= 0.0:
            return np.zeros(len(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES), dtype=np.float32)
        sellable_shares = self._get_sellable_shares(
            symbol=sym,
            current_date=pd.Timestamp(current_date) if current_date is not None else None,
        )
        locked_shares = float(max(0.0, shares - sellable_shares))
        pv = float(max(0.0, float(total_portfolio_value or 0.0)))
        sellable_position_ratio = float((sellable_shares * current_price) / pv) if pv > 0.0 else 0.0
        locked_position_ratio = float((locked_shares * current_price) / pv) if pv > 0.0 else 0.0
        avg_cost = float(self._avg_costs.get(sym, 0.0) or 0.0)
        unrealized_pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost)) if avg_cost > 0.0 else 0.0
        signal = "hold"
        stop_loss_progress_ratio = 0.0
        take_profit_progress_ratio = 0.0
        if avg_cost > 0.0:
            signal, _ = self._risk_manager.check_stop_loss_take_profit(
                asset_id=str(sym),
                entry_price=float(avg_cost),
                current_price=float(current_price),
            )
            env_risk_params = dict(getattr(env, "risk_params", {}) or {})
            stop_loss_threshold = self._resolve_symbol_risk_threshold(
                symbol=str(sym),
                env_risk_params=env_risk_params,
                key="stop_loss_threshold",
                default=0.05,
            )
            take_profit_threshold = self._resolve_symbol_risk_threshold(
                symbol=str(sym),
                env_risk_params=env_risk_params,
                key="take_profit_threshold",
                default=0.1,
            )
            if stop_loss_threshold > 0.0:
                stop_loss_progress_ratio = float(
                    max(0.0, min(2.0, max(0.0, -float(unrealized_pnl_ratio)) / float(stop_loss_threshold)))
                )
            if take_profit_threshold > 0.0:
                take_profit_progress_ratio = float(
                    max(0.0, min(2.0, max(0.0, float(unrealized_pnl_ratio)) / float(take_profit_threshold)))
                )
        return np.asarray(
            [
                float(max(0.0, min(1.0, sellable_position_ratio))),
                float(max(0.0, min(1.0, locked_position_ratio))),
                float(unrealized_pnl_ratio),
                float(1.0 if str(signal) == "stop_loss" else 0.0),
                float(1.0 if str(signal) == "take_profit" else 0.0),
                float(stop_loss_progress_ratio),
                float(take_profit_progress_ratio),
            ],
            dtype=np.float32,
        )

    def _build_live_risk_pressure_summary(
        self,
        *,
        current_step: int,
        for_trade: bool,
    ) -> dict[str, Any]:
        return self._build_live_risk_pressure_summary_from_symbol_views(
            self._collect_state_symbol_views(
                current_step=int(current_step),
                for_trade=bool(for_trade),
            )
        )

    def _collect_state_symbol_views(
        self,
        *,
        current_step: int,
        for_trade: bool,
    ) -> list[dict[str, Any]]:
        total_pv = self._get_total_portfolio_value(current_step=int(current_step), for_trade=bool(for_trade))
        views: list[dict[str, Any]] = []
        for sym in self._active_symbols[: int(self._seat_symbol_count)]:
            env = self._get_or_create_symbol_env(sym)
            current_price = self._get_step_price(env=env, current_step=int(current_step), for_trade=bool(for_trade))
            current_date = self._get_step_date(env=env, current_step=int(current_step), for_trade=bool(for_trade))
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            avg_cost = float(self._avg_costs.get(sym, 0.0) or 0.0)
            runtime_risk_meta = dict(_extract_runtime_risk_meta_from_env(env) or {})
            current_position_value = float(max(0.0, shares * current_price)) if current_price > 0.0 else 0.0
            sellable_shares = 0.0
            locked_shares = 0.0
            signal = "hold"
            pnl_ratio = 0.0
            stop_loss_progress_ratio = 0.0
            take_profit_progress_ratio = 0.0
            if shares > 0.0 and current_price > 0.0:
                sellable_shares = self._get_sellable_shares(
                    symbol=str(sym),
                    current_date=pd.Timestamp(current_date) if current_date is not None else None,
                )
                locked_shares = float(max(0.0, shares - sellable_shares))
            if shares > 0.0 and avg_cost > 0.0 and current_price > 0.0:
                signal, _signal_price = self._risk_manager.check_stop_loss_take_profit(
                    asset_id=str(sym),
                    entry_price=float(avg_cost),
                    current_price=float(current_price),
                )
                pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost))
                env_risk_params = dict(getattr(env, "risk_params", {}) or {})
                stop_loss_threshold = self._resolve_symbol_risk_threshold(
                    symbol=str(sym),
                    env_risk_params=env_risk_params,
                    key="stop_loss_threshold",
                    default=0.05,
                )
                take_profit_threshold = self._resolve_symbol_risk_threshold(
                    symbol=str(sym),
                    env_risk_params=env_risk_params,
                    key="take_profit_threshold",
                    default=0.1,
                )
                if stop_loss_threshold > 0.0:
                    stop_loss_progress_ratio = float(
                        max(0.0, min(2.0, max(0.0, -float(pnl_ratio)) / float(stop_loss_threshold)))
                    )
                if take_profit_threshold > 0.0:
                    take_profit_progress_ratio = float(
                        max(0.0, min(2.0, max(0.0, float(pnl_ratio)) / float(take_profit_threshold)))
                    )
            views.append(
                {
                    "symbol": str(sym),
                    "env": env,
                    "current_step": int(current_step),
                    "for_trade": bool(for_trade),
                    "total_portfolio_value": float(total_pv),
                    "current_price": float(current_price),
                    "current_date": current_date,
                    "shares": float(shares),
                    "avg_cost": float(avg_cost),
                    "current_position_value": float(current_position_value),
                    "sellable_shares": float(sellable_shares),
                    "locked_shares": float(locked_shares),
                    "signal": str(signal),
                    "pnl_ratio": float(pnl_ratio),
                    "stop_loss_progress_ratio": float(stop_loss_progress_ratio),
                    "take_profit_progress_ratio": float(take_profit_progress_ratio),
                    "runtime_risk_meta": dict(runtime_risk_meta),
                }
            )
        return views

    def _build_live_risk_pressure_summary_from_symbol_views(
        self,
        symbol_views: list[dict[str, Any]],
    ) -> dict[str, Any]:
        per_symbol: dict[str, Any] = {}
        stop_loss_count = 0
        take_profit_count = 0
        for view in list(symbol_views or []):
            sym = str(view.get("symbol") or "")
            shares = float(view.get("shares") or 0.0)
            avg_cost = float(view.get("avg_cost") or 0.0)
            if shares <= 0.0 or avg_cost <= 0.0:
                continue
            current_price = float(view.get("current_price") or 0.0)
            if current_price <= 0.0:
                continue
            signal = str(view.get("signal") or "hold")
            pnl_ratio = float(view.get("pnl_ratio") or 0.0)
            per_symbol[str(sym)] = {
                "signal": str(signal),
                "avg_cost": float(avg_cost),
                "current_price": float(current_price),
                "pnl_ratio": float(pnl_ratio),
            }
            if str(signal) == "stop_loss":
                stop_loss_count += 1
            elif str(signal) == "take_profit":
                take_profit_count += 1
        return {
            "stop_loss_count": int(stop_loss_count),
            "take_profit_count": int(take_profit_count),
            "per_symbol": dict(per_symbol),
        }

    def _build_state(self) -> np.ndarray:
        symbol_views = self._collect_state_symbol_views(
            current_step=int(self._current_step),
            for_trade=False,
        )
        total_pv = float(symbol_views[0].get("total_portfolio_value") or 0.0) if symbol_views else 0.0
        blocks: list[np.ndarray] = []
        for view in symbol_views:
            sym = str(view.get("symbol") or "")
            env = view.get("env")
            blocks.append(
                self._build_symbol_block(
                    symbol=sym,
                    env=env,
                    current_step=int(self._current_step),
                    cash=float(self._balance),
                    total_portfolio_value=float(total_pv),
                    symbol_view=view,
                )
            )
        zero_block = np.zeros(int(self._per_symbol_obs_dim), dtype=np.float32)
        while len(blocks) < int(self._seat_symbol_count):
            blocks.append(zero_block.copy())
        position_value = float(max(0.0, total_pv - float(self._balance)))
        cash_ratio = float(self._balance / total_pv) if total_pv > 0.0 else 1.0
        total_position_ratio = float(position_value / total_pv) if total_pv > 0.0 else 0.0
        holding_count = int(sum(1 for view in symbol_views if float(view.get("shares") or 0.0) > 0.0))
        tradable_slots = int(sum(1 for view in symbol_views if float(view.get("current_price") or 0.0) > 0.0))
        seat_sellable_value = 0.0
        seat_locked_value = 0.0
        seat_position_values = [
            float(view.get("current_position_value") or 0.0)
            for view in symbol_views
            if float(view.get("current_position_value") or 0.0) > 0.0
        ]
        for view in symbol_views:
            current_price = float(view.get("current_price") or 0.0)
            if current_price <= 0.0:
                continue
            seat_sellable_value += float(max(0.0, float(view.get("sellable_shares") or 0.0) * current_price))
            seat_locked_value += float(max(0.0, float(view.get("locked_shares") or 0.0) * current_price))
        seat_sellable_position_ratio = float(seat_sellable_value / total_pv) if total_pv > 0.0 else 0.0
        seat_locked_position_ratio = float(seat_locked_value / total_pv) if total_pv > 0.0 else 0.0
        seat_top_position_ratio = float(max(seat_position_values) / total_pv) if total_pv > 0.0 and seat_position_values else 0.0
        if position_value > 0.0 and seat_position_values:
            seat_position_concentration_hhi = float(
                sum((float(v) / float(position_value)) ** 2 for v in seat_position_values if float(v) > 0.0)
            )
        else:
            seat_position_concentration_hhi = 0.0
        live_risk_pressure_summary = self._build_live_risk_pressure_summary_from_symbol_views(
            symbol_views
        )
        live_buy_side_risk_controls = self._build_buy_side_risk_controls(
            risk_pressure_summary=dict(live_risk_pressure_summary),
            buy_request_count=int(self._seat_symbol_count),
        )
        stop_loss_pressure_ratio = float(
            min(1.0, float(live_risk_pressure_summary.get("stop_loss_count") or 0) / float(max(1, self._seat_symbol_count)))
        )
        take_profit_pressure_ratio = float(
            min(1.0, float(live_risk_pressure_summary.get("take_profit_count") or 0) / float(max(1, self._seat_symbol_count)))
        )
        cash_reserve_hint_ratio = float(min(1.0, max(0.0, float(live_buy_side_risk_controls.get("cash_reserve_ratio") or 0.0))))
        cash_reserve_surplus_ratio = float(max(0.0, min(1.0, cash_ratio - cash_reserve_hint_ratio)))
        cash_reserve_gap_ratio = float(max(0.0, min(1.0, cash_reserve_hint_ratio - cash_ratio)))
        seat_summary = np.asarray(
            [
                float(max(0.0, min(1.0, cash_ratio))),
                float(max(0.0, min(1.0, total_position_ratio))),
                float(max(0.0, min(1.0, float(holding_count) / float(max(1, self._seat_symbol_count))))),
                float(max(0.0, min(1.0, float(tradable_slots) / float(max(1, self._seat_symbol_count))))),
                float(max(0.0, min(1.0, seat_sellable_position_ratio))),
                float(max(0.0, min(1.0, seat_locked_position_ratio))),
                float(max(0.0, min(1.0, seat_top_position_ratio))),
                float(max(0.0, min(1.0, seat_position_concentration_hhi))),
                float(stop_loss_pressure_ratio),
                float(take_profit_pressure_ratio),
                float(cash_reserve_hint_ratio),
                float(cash_reserve_surplus_ratio),
                float(cash_reserve_gap_ratio),
            ],
            dtype=np.float32,
        )
        return np.concatenate([*blocks, seat_summary]).astype(np.float32)

    def _build_holding_style_summary_from_symbol_views(
        self,
        symbol_views: list[dict[str, Any]],
    ) -> dict[str, Any]:
        holding_count = int(sum(1 for view in symbol_views if float(view.get("shares") or 0.0) > 0.0))
        position_value = float(
            sum(
                float(view.get("current_position_value") or 0.0)
                for view in symbol_views
                if float(view.get("current_position_value") or 0.0) > 0.0
            )
        )
        seat_position_values = [
            float(view.get("current_position_value") or 0.0)
            for view in symbol_views
            if float(view.get("current_position_value") or 0.0) > 0.0
        ]
        if position_value > 0.0 and seat_position_values:
            concentration_hhi = float(
                sum((float(value) / float(position_value)) ** 2 for value in seat_position_values if float(value) > 0.0)
            )
        else:
            concentration_hhi = 0.0
        pref_min = self._preferred_holding_count_min
        pref_max = self._preferred_holding_count_max
        below = max(0, int(pref_min) - int(holding_count)) if pref_min is not None else 0
        above = max(0, int(holding_count) - int(pref_max)) if pref_max is not None else 0
        distance = int(below + above)
        distance_ratio = float(distance / float(max(1, self._seat_symbol_count)))
        penalty = float(self._holding_count_penalty_coef) * float(distance_ratio)
        if pref_min is None and pref_max is None:
            band_status = "unconfigured"
            penalty = 0.0
        elif below > 0:
            band_status = "below_min"
        elif above > 0:
            band_status = "above_max"
        else:
            band_status = "within_band"
        return {
            "configured": bool(pref_min is not None or pref_max is not None),
            "preferred_holding_count_min": pref_min,
            "preferred_holding_count_max": pref_max,
            "current_holding_count": int(holding_count),
            "holding_count_distance": int(distance),
            "holding_count_distance_ratio": float(distance_ratio),
            "holding_count_penalty_coef": float(self._holding_count_penalty_coef),
            "holding_count_penalty": float(max(0.0, penalty)),
            "band_status": str(band_status),
            "seat_position_concentration_hhi": float(concentration_hhi),
            "seat_symbol_count": int(self._seat_symbol_count),
        }

    def reset(self, seed: int | None = None, options: dict[str, Any] | None = None):
        super().reset(seed=seed)
        self._episode_count += 1
        self._clear_runtime_observation_caches()
        self._active_symbols = self._select_active_symbols(seed=seed, options=options)
        self._last_active_symbols_snapshot = list(self._active_symbols)
        self._balance = float(self._initial_balance)
        self._positions = {sym: 0.0 for sym in self._active_symbols}
        self._avg_costs = {sym: 0.0 for sym in self._active_symbols}
        self._purchase_dates = {sym: [] for sym in self._active_symbols}
        self._current_step = 0
        self._performance_history = []
        self._episode_buy_diagnostics = self._new_buy_execution_summary()
        self._episode_bucket_diagnostics = self._new_bucket_action_summary()
        self._episode_sell_diagnostics = self._new_sell_execution_summary()
        self._episode_risk_response_diagnostics = self._new_risk_response_summary()
        self._episode_cash_reserve_diagnostics = self._new_cash_reserve_summary()
        self._last_holding_style_summary = {}
        self._last_risk_pressure_summary = {}
        self._last_risk_pressure_reward_adjustment_raw = 0.0
        self._last_risk_pressure_reward_adjustment = 0.0
        self._episode_max_steps = max(
            1,
            min(
                int(max(1, len(self._get_or_create_symbol_env(sym).data) - int(self._window_size)))
                for sym in self._active_symbols
            ),
        )
        return self._build_state(), {
            "symbols": list(self._active_symbols),
            "episode": int(self._episode_count),
            "env_family": _SEAT_ENV_FAMILY_ID,
            "action_space_family": str(self._action_space_family),
        }

    def _record_trade(self, *, trades: list[dict[str, Any]], side: str, symbol: str, executed: bool, **kwargs: Any) -> None:
        payload = {"action": str(side), "symbol": str(symbol), "attempted": True, "executed": bool(executed)}
        payload.update(kwargs)
        trades.append(payload)

    def _build_risk_pressure_summary(
        self,
        *,
        slot_action_plans: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], float]:
        per_symbol: dict[str, Any] = {}
        stop_loss_count = 0
        take_profit_count = 0
        reward_adjustment = 0.0
        for slot_idx, sym in enumerate(self._active_symbols[: int(self._seat_symbol_count)]):
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            avg_cost = float(self._avg_costs.get(sym, 0.0) or 0.0)
            if shares <= 0.0 or avg_cost <= 0.0:
                continue
            env = self._get_or_create_symbol_env(sym)
            current_price = self._get_step_price(env=env, current_step=int(self._current_step), for_trade=True)
            if current_price <= 0.0:
                continue
            signal, _signal_price = self._risk_manager.check_stop_loss_take_profit(
                asset_id=str(sym),
                entry_price=float(avg_cost),
                current_price=float(current_price),
            )
            pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost)) if avg_cost > 0.0 else 0.0
            action_plan = dict(slot_action_plans[slot_idx] or {}) if slot_idx < len(slot_action_plans) else {}
            slot_kind = str(action_plan.get("slot_action_kind") or "hold")
            current_position_ratio_raw = action_plan.get("current_position_ratio")
            current_position_ratio = float(
                0.0 if current_position_ratio_raw is None else current_position_ratio_raw
            )
            target_position_ratio_raw = action_plan.get("target_position_ratio")
            target_position_ratio = float(
                current_position_ratio if target_position_ratio_raw is None else target_position_ratio_raw
            )
            if current_position_ratio > 0.0:
                de_risk_ratio = float(
                    max(
                        0.0,
                        min(1.0, (float(current_position_ratio) - float(target_position_ratio)) / float(current_position_ratio)),
                    )
                )
            else:
                de_risk_ratio = 0.0
            if slot_kind == "sell":
                response_quality = "de_risking"
            elif slot_kind == "hold":
                response_quality = "holding_risk"
            else:
                response_quality = "adding_risk"
            per_symbol[str(sym)] = {
                "signal": str(signal),
                "avg_cost": float(avg_cost),
                "current_price": float(current_price),
                "pnl_ratio": float(pnl_ratio),
                "slot_action_kind": str(slot_kind),
                "current_position_ratio": float(current_position_ratio),
                "target_position_ratio": float(target_position_ratio),
                "de_risk_ratio": float(de_risk_ratio),
                "response_quality": str(response_quality),
            }
            if str(signal) == "stop_loss":
                stop_loss_count += 1
                if slot_kind == "sell":
                    reward_adjustment += float(0.0004 + 0.0011 * de_risk_ratio)
                elif slot_kind == "hold":
                    reward_adjustment -= 0.0012
                else:
                    reward_adjustment -= 0.0018
            elif str(signal) == "take_profit":
                take_profit_count += 1
                if slot_kind == "sell":
                    reward_adjustment += float(0.0001 + 0.00035 * de_risk_ratio)
                elif slot_kind == "hold":
                    reward_adjustment -= 0.00015
                else:
                    reward_adjustment -= 0.00035
        return (
            {
                "stop_loss_count": int(stop_loss_count),
                "take_profit_count": int(take_profit_count),
                "per_symbol": dict(per_symbol),
            },
            float(reward_adjustment),
        )

    def _build_sell_priority_sort_key(
        self,
        *,
        signal: str,
        pnl_ratio: float,
        desired_sell_value: float,
    ) -> tuple[int, float, float]:
        signal0 = str(signal or "hold")
        if signal0 == "stop_loss":
            return (0, float(pnl_ratio), -float(desired_sell_value))
        if signal0 == "take_profit":
            return (1, -float(pnl_ratio), -float(desired_sell_value))
        return (2, -abs(float(pnl_ratio)), -float(desired_sell_value))

    def _build_buy_side_risk_controls(
        self,
        *,
        risk_pressure_summary: dict[str, Any],
        buy_request_count: int,
    ) -> dict[str, float]:
        if int(buy_request_count) <= 0:
            return {
                "stop_loss_count": float(int((risk_pressure_summary or {}).get("stop_loss_count") or 0)),
                "take_profit_count": float(int((risk_pressure_summary or {}).get("take_profit_count") or 0)),
                "cash_reserve_ratio": 0.0,
                "buy_scale_cap_hint": 1.0,
            }
        seat_n = float(max(1, int(self._seat_symbol_count)))
        stop_loss_count = float(int((risk_pressure_summary or {}).get("stop_loss_count") or 0))
        take_profit_count = float(int((risk_pressure_summary or {}).get("take_profit_count") or 0))
        stop_loss_ratio = float(stop_loss_count / seat_n)
        take_profit_ratio = float(take_profit_count / seat_n)
        cash_reserve_ratio = float(min(0.75, 0.50 * stop_loss_ratio + 0.20 * take_profit_ratio))
        if stop_loss_count > 0.0:
            cash_reserve_ratio = float(max(cash_reserve_ratio, 0.20))
        elif take_profit_count > 0.0:
            cash_reserve_ratio = float(max(cash_reserve_ratio, 0.05))
        return {
            "stop_loss_count": float(stop_loss_count),
            "take_profit_count": float(take_profit_count),
            "cash_reserve_ratio": float(cash_reserve_ratio),
            "buy_scale_cap_hint": float(max(0.0, 1.0 - cash_reserve_ratio)),
        }

    def step(self, action):
        bucket_actions: list[int] = []
        continuous_target_position_ratios_raw: list[float] = []
        if self._uses_bucket_action_space():
            bucket_actions = _normalize_action_ids(
                action,
                expected_len=int(self._seat_symbol_count),
                max_action_id=int(len(self._target_buckets) - 1),
            )
        else:
            continuous_target_position_ratios_raw = _normalize_target_position_ratios(
                action,
                expected_len=int(self._seat_symbol_count),
            )
        self._current_step += 1
        done = bool(self._current_step >= int(self._episode_max_steps))
        trades: list[dict[str, Any]] = []
        invalid_count = 0
        turnover_value = 0.0
        slot_action_plans: list[dict[str, Any]] = [
            {
                "slot_action_kind": "hold",
                "target_bucket_id": None,
                "current_position_ratio": 0.0,
                "target_position_ratio": 0.0,
                "target_position_ratio_raw": 0.0,
            }
            for _ in range(int(self._seat_symbol_count))
        ]
        buy_requests: list[dict[str, Any]] = []
        sell_requests: list[dict[str, Any]] = []

        def _current_trade_price(sym: str) -> tuple[Any, float, pd.Timestamp | None]:
            env0 = self._get_or_create_symbol_env(sym)
            px0 = self._get_step_price(env=env0, current_step=int(self._current_step), for_trade=True)
            dt0 = self._get_step_date(env=env0, current_step=int(self._current_step), for_trade=True)
            return env0, float(px0), dt0

        total_pv_for_trade = self._get_total_portfolio_value(current_step=int(self._current_step), for_trade=True)
        for slot_idx, sym in enumerate(self._active_symbols[: int(self._seat_symbol_count)]):
            env, current_price, current_date = _current_trade_price(sym)
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            total_pv = float(total_pv_for_trade)
            current_position_value = float(shares * current_price) if current_price > 0.0 else 0.0
            current_position_ratio = float(current_position_value / total_pv) if total_pv > 0.0 else 0.0
            runtime_risk_meta = _extract_runtime_risk_meta_from_env(env)
            max_position_size = float(runtime_risk_meta.get("max_position_size") or 0.8)
            target_bucket_id: int | None = None
            if self._uses_bucket_action_space():
                action_bucket_id = int(bucket_actions[slot_idx]) if slot_idx < len(bucket_actions) else 0
                target_bucket_id = int(action_bucket_id)
                target_position_ratio_raw = float(
                    self._target_buckets[max(0, min(action_bucket_id, len(self._target_buckets) - 1))]
                )
            else:
                target_position_ratio_raw = float(
                    continuous_target_position_ratios_raw[slot_idx]
                    if slot_idx < len(continuous_target_position_ratios_raw)
                    else 0.0
                )
            desired_target_ratio = float(max_position_size) * float(target_position_ratio_raw)
            ratio_delta = float(desired_target_ratio - current_position_ratio)
            if ratio_delta > 1e-6:
                slot_kind = "buy"
            elif ratio_delta < -1e-6:
                slot_kind = "sell"
            else:
                slot_kind = "hold"
            if slot_idx < len(slot_action_plans):
                slot_action_plans[slot_idx] = {
                    "slot_action_kind": str(slot_kind),
                    "target_bucket_id": target_bucket_id,
                    "current_position_ratio": float(current_position_ratio),
                    "target_position_ratio": float(desired_target_ratio),
                    "target_position_ratio_raw": float(target_position_ratio_raw),
                }
            if target_bucket_id is not None:
                self._record_bucket_action_diagnostic(
                    bucket_id=int(target_bucket_id),
                    target_position_ratio=float(desired_target_ratio),
                )
            for pass_side in ("sell", "buy"):
                if pass_side == "sell" and slot_kind != "sell":
                    continue
                if pass_side == "buy" and slot_kind != "buy":
                    continue
                if current_price <= 0.0:
                    invalid_count += 1
                    self._record_trade(
                        trades=trades,
                        side=pass_side,
                        symbol=sym,
                        executed=False,
                        reason="invalid_price",
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                    )
                    continue
                if pass_side == "sell":
                    if shares <= 0.0:
                        invalid_count += 1
                        self._record_trade(
                            trades=trades,
                            side="sell",
                            symbol=sym,
                            executed=False,
                            reason="no_position",
                            slot_index=int(slot_idx),
                            target_bucket_id=target_bucket_id,
                            target_position_ratio=float(desired_target_ratio),
                        )
                        continue
                    tradability = self._check_symbol_tradability(
                        symbol=str(sym),
                        side="sell",
                        current_step=int(self._current_step),
                        current_date=pd.Timestamp(current_date) if current_date is not None else None,
                        for_trade=True,
                    )
                    if not bool(tradability.get("is_tradable", True)):
                        invalid_count += 1
                        reasons = list(tradability.get("reasons") or [])
                        self._record_trade(
                            trades=trades,
                            side="sell",
                            symbol=sym,
                            executed=False,
                            reason=str(reasons[0] if reasons else "tradability_blocked"),
                            slot_index=int(slot_idx),
                            target_bucket_id=target_bucket_id,
                            target_position_ratio=float(desired_target_ratio),
                            tradability_reasons=list(reasons),
                            tradability_details=dict(tradability.get("details") or {}),
                        )
                        continue
                    sellable_shares = self._get_sellable_shares(
                        symbol=str(sym),
                        current_date=pd.Timestamp(current_date) if current_date is not None else None,
                    )
                    if sellable_shares <= 0.0:
                        invalid_count += 1
                        self._record_trade(
                            trades=trades,
                            side="sell",
                            symbol=sym,
                            executed=False,
                            reason="t_plus_1_blocked",
                            slot_index=int(slot_idx),
                            target_bucket_id=target_bucket_id,
                            target_position_ratio=float(desired_target_ratio),
                        )
                        continue
                    desired_sell_value = float(max(0.0, current_position_value - total_pv * desired_target_ratio))
                    trade_value = float(min(current_position_value, desired_sell_value, sellable_shares * current_price))
                    if trade_value <= 0.0:
                        continue
                    avg_cost = float(self._avg_costs.get(sym, 0.0) or 0.0)
                    signal, _ = self._risk_manager.check_stop_loss_take_profit(
                        asset_id=str(sym),
                        entry_price=float(avg_cost),
                        current_price=float(current_price),
                    ) if avg_cost > 0.0 else ("hold", float(current_price))
                    pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost)) if avg_cost > 0.0 else 0.0
                    sell_requests.append(
                        {
                            "symbol": str(sym),
                            "slot_index": int(slot_idx),
                            "target_bucket_id": target_bucket_id,
                            "target_position_ratio": float(desired_target_ratio),
                            "trade_value": float(trade_value),
                            "current_price": float(current_price),
                            "shares": float(shares),
                            "sellable_shares": float(sellable_shares),
                            "current_date": pd.Timestamp(current_date) if current_date is not None else None,
                            "signal": str(signal),
                            "pnl_ratio": float(pnl_ratio),
                            "priority_key": self._build_sell_priority_sort_key(
                                signal=str(signal),
                                pnl_ratio=float(pnl_ratio),
                                desired_sell_value=float(trade_value),
                            ),
                        }
                    )
                    continue
                target_value_to_buy = float(max(0.0, total_pv * max(0.0, ratio_delta)))
                if ratio_delta <= 0.0:
                    invalid_count += 1
                    self._record_trade(
                        trades=trades,
                        side="buy",
                        symbol=sym,
                        executed=False,
                        reason="max_position_reached",
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                    )
                    continue
                if target_value_to_buy <= 0.0:
                    invalid_count += 1
                    self._record_trade(
                        trades=trades,
                        side="buy",
                        symbol=sym,
                        executed=False,
                        reason="no_cash",
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                    )
                    continue
                tradability = self._check_symbol_tradability(
                    symbol=str(sym),
                    side="buy",
                    current_step=int(self._current_step),
                    current_date=pd.Timestamp(current_date) if current_date is not None else None,
                    for_trade=True,
                )
                if not bool(tradability.get("is_tradable", True)):
                    invalid_count += 1
                    reasons = list(tradability.get("reasons") or [])
                    self._record_trade(
                        trades=trades,
                        side="buy",
                        symbol=sym,
                        executed=False,
                        reason=str(reasons[0] if reasons else "tradability_blocked"),
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                        tradability_reasons=list(reasons),
                        tradability_details=dict(tradability.get("details") or {}),
                    )
                    continue
                buy_requests.append(
                    {
                        "symbol": str(sym),
                        "slot_index": int(slot_idx),
                        "target_bucket_id": target_bucket_id,
                        "target_position_ratio": float(desired_target_ratio),
                        "requested_value": float(target_value_to_buy),
                        "current_price": float(current_price),
                        "current_date": pd.Timestamp(current_date) if current_date is not None else None,
                        "buy_diag_index": int(
                            self._record_buy_execution_request(requested_value=float(target_value_to_buy))
                        ),
                    }
                )

        pre_execution_risk_response_summary, _ = self._build_risk_pressure_summary(
            slot_action_plans=list(slot_action_plans),
        )
        self._record_risk_response_from_pressure_summary(
            risk_pressure_summary=dict(pre_execution_risk_response_summary),
        )

        sell_requests_sorted = sorted(
            list(sell_requests),
            key=lambda item: tuple(item.get("priority_key") or (9, 0.0, 0.0)),
        )
        for sell_rank, req in enumerate(sell_requests_sorted):
            sym = str(req.get("symbol") or "")
            current_price = float(req.get("current_price") or 0.0)
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            sellable_shares = float(req.get("sellable_shares") or 0.0)
            current_date = req.get("current_date")
            trade_value = float(
                min(float(req.get("trade_value") or 0.0), float(shares * current_price), float(sellable_shares * current_price))
            )
            if current_price <= 0.0 or shares <= 0.0 or trade_value <= 0.0 or sellable_shares <= 0.0:
                continue
            requested_shares_to_sell = float(min(shares, sellable_shares, trade_value / current_price))
            shares_to_sell = self._consume_sellable_lots(
                symbol=str(sym),
                shares_to_sell=float(requested_shares_to_sell),
                current_date=pd.Timestamp(current_date) if current_date is not None else None,
            )
            if shares_to_sell <= 0.0:
                continue
            trade_value = float(shares_to_sell * current_price)
            self._balance += trade_value
            turnover_value += abs(trade_value)
            self._positions[sym] = float(max(0.0, shares - shares_to_sell))
            if float(self._positions.get(sym, 0.0) or 0.0) <= 1e-12:
                self._positions[sym] = 0.0
                self._avg_costs[sym] = 0.0
                self._purchase_dates[sym] = []
            self._record_trade(
                trades=trades,
                side="sell",
                symbol=sym,
                executed=True,
                shares=float(shares_to_sell),
                price=float(current_price),
                value=float(trade_value),
                slot_index=int(req.get("slot_index") or 0),
                target_bucket_id=req.get("target_bucket_id"),
                target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                sellable_shares=float(sellable_shares),
                sell_priority_signal=str(req.get("signal") or "hold"),
                sell_priority_rank=int(sell_rank),
                sell_priority_key=list(req.get("priority_key") or []),
                realized_pnl_ratio=float(req.get("pnl_ratio") or 0.0),
            )
            self._record_sell_execution_diagnostic(
                signal=str(req.get("signal") or "hold"),
                pnl_ratio=float(req.get("pnl_ratio") or 0.0),
            )

        total_requested_buy_value = float(
            sum(float(item.get("requested_value") or 0.0) for item in buy_requests)
        )
        base_allocation_scale = (
            float(min(1.0, float(self._balance) / total_requested_buy_value))
            if total_requested_buy_value > 0.0
            else 0.0
        )
        pre_buy_risk_pressure_summary, _pre_buy_reward_adjustment = self._build_risk_pressure_summary(
            slot_action_plans=list(slot_action_plans),
        )
        buy_side_risk_controls = self._build_buy_side_risk_controls(
            risk_pressure_summary=dict(pre_buy_risk_pressure_summary),
            buy_request_count=int(len(buy_requests)),
        )
        self._record_cash_reserve_diagnostic(buy_side_risk_controls if isinstance(buy_side_risk_controls, dict) else {})
        risk_cash_reserve_ratio = float(buy_side_risk_controls.get("cash_reserve_ratio") or 0.0)
        risk_buy_scale_cap_hint = float(buy_side_risk_controls.get("buy_scale_cap_hint") or 1.0)
        allocation_scale = float(base_allocation_scale)
        pre_buy_balance = float(self._balance)
        reserved_cash_target = float(pre_buy_balance * risk_cash_reserve_ratio)
        for req in buy_requests:
            sym = str(req.get("symbol") or "")
            current_price = float(req.get("current_price") or 0.0)
            requested_value = float(req.get("requested_value") or 0.0)
            buy_diag_index = int(req.get("buy_diag_index") or 0)
            value_to_buy = float(min(self._balance, requested_value * allocation_scale))
            requested_shares = float(value_to_buy / current_price) if current_price > 0.0 else 0.0
            shares_to_buy = self._round_down_buy_shares_to_lot_size(requested_shares)
            executed_buy_value = float(shares_to_buy * current_price) if shares_to_buy > 0.0 and current_price > 0.0 else 0.0
            if current_price <= 0.0 or value_to_buy <= 0.0:
                self._record_buy_execution_first_pass(
                    request_index=int(buy_diag_index),
                    requested_shares=float(requested_shares),
                    executed_shares=0.0,
                    executed_value=0.0,
                )
                invalid_count += 1
                self._record_trade(
                    trades=trades,
                    side="buy",
                    symbol=sym,
                    executed=False,
                    reason="no_cash" if value_to_buy <= 0.0 else "invalid_price",
                    slot_index=int(req.get("slot_index") or 0),
                    target_bucket_id=req.get("target_bucket_id"),
                    target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                    requested_buy_value=float(requested_value),
                    base_allocation_scale=float(base_allocation_scale),
                    allocation_scale=float(allocation_scale),
                    risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
                )
                continue
            if shares_to_buy <= 0.0 or executed_buy_value <= 0.0:
                self._record_buy_execution_first_pass(
                    request_index=int(buy_diag_index),
                    requested_shares=float(requested_shares),
                    executed_shares=0.0,
                    executed_value=0.0,
                )
                invalid_count += 1
                self._record_trade(
                    trades=trades,
                    side="buy",
                    symbol=sym,
                    executed=False,
                    reason="lot_size_blocked",
                    slot_index=int(req.get("slot_index") or 0),
                    target_bucket_id=req.get("target_bucket_id"),
                    target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                    requested_buy_value=float(requested_value),
                    requested_buy_shares=float(requested_shares),
                    buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
                    base_allocation_scale=float(base_allocation_scale),
                    allocation_scale=float(allocation_scale),
                    risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
                )
                continue
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            self._balance -= float(executed_buy_value)
            old_position_value = float(shares * float(self._avg_costs.get(sym, 0.0) or 0.0))
            self._positions[sym] = float(shares + shares_to_buy)
            total_shares = float(self._positions[sym] or 0.0)
            if total_shares > 0.0:
                self._avg_costs[sym] = float((old_position_value + float(executed_buy_value)) / total_shares)
            current_date = req.get("current_date")
            if current_date is not None:
                self._purchase_dates.setdefault(sym, []).append((pd.Timestamp(current_date), float(shares_to_buy)))
            turnover_value += abs(float(executed_buy_value))
            self._record_buy_execution_first_pass(
                request_index=int(buy_diag_index),
                requested_shares=float(requested_shares),
                executed_shares=float(shares_to_buy),
                executed_value=float(executed_buy_value),
            )
            self._record_trade(
                trades=trades,
                side="buy",
                symbol=sym,
                executed=True,
                shares=float(shares_to_buy),
                price=float(current_price),
                value=float(executed_buy_value),
                slot_index=int(req.get("slot_index") or 0),
                target_bucket_id=req.get("target_bucket_id"),
                target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                requested_buy_value=float(requested_value),
                requested_buy_shares=float(requested_shares),
                buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
                base_allocation_scale=float(base_allocation_scale),
                allocation_scale=float(allocation_scale),
                risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
            )

        lot_size = int(max(1, int(_A_SHARE_BUY_LOT_SIZE)))
        buy_reallocation_rank = 0
        while self._balance > 0.0 and buy_requests:
            candidates: list[dict[str, Any]] = []
            for req in buy_requests:
                current_price = float(req.get("current_price") or 0.0)
                requested_value = float(req.get("requested_value") or 0.0)
                buy_diag_index = int(req.get("buy_diag_index") or 0)
                if current_price <= 0.0:
                    continue
                lot_value = float(current_price * float(lot_size))
                if lot_value <= 0.0 or lot_value > float(self._balance) + 1e-9:
                    continue
                stats = self._episode_buy_diagnostics if isinstance(self._episode_buy_diagnostics, dict) else {}
                rows = stats.get("requests") if isinstance(stats.get("requests"), list) else []
                row = rows[buy_diag_index] if 0 <= buy_diag_index < len(rows) and isinstance(rows[buy_diag_index], dict) else {}
                executed_value = float(row.get("executed_value") or 0.0) if isinstance(row, dict) else 0.0
                remaining_value = float(max(0.0, requested_value - executed_value))
                if remaining_value + 1e-9 < lot_value:
                    continue
                candidates.append(
                    {
                        "request": req,
                        "lot_value": float(lot_value),
                        "remaining_value": float(remaining_value),
                        "buy_diag_index": int(buy_diag_index),
                    }
                )
            if not candidates:
                break
            chosen = sorted(
                candidates,
                key=lambda item: (
                    -float(item.get("remaining_value") or 0.0),
                    -float(item.get("lot_value") or 0.0),
                    int((item.get("request") or {}).get("slot_index") or 0),
                    str((item.get("request") or {}).get("symbol") or ""),
                ),
            )[0]
            req = chosen.get("request") if isinstance(chosen.get("request"), dict) else {}
            sym = str(req.get("symbol") or "")
            current_price = float(req.get("current_price") or 0.0)
            lot_value = float(chosen.get("lot_value") or 0.0)
            if not sym or current_price <= 0.0 or lot_value <= 0.0 or lot_value > float(self._balance) + 1e-9:
                break
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            shares_to_buy = float(lot_size)
            self._balance -= float(lot_value)
            old_position_value = float(shares * float(self._avg_costs.get(sym, 0.0) or 0.0))
            self._positions[sym] = float(shares + shares_to_buy)
            total_shares = float(self._positions[sym] or 0.0)
            if total_shares > 0.0:
                self._avg_costs[sym] = float((old_position_value + float(lot_value)) / total_shares)
            current_date = req.get("current_date")
            if current_date is not None:
                self._purchase_dates.setdefault(sym, []).append((pd.Timestamp(current_date), float(shares_to_buy)))
            turnover_value += abs(float(lot_value))
            self._record_buy_execution_reallocation(
                request_index=int(chosen.get("buy_diag_index") or 0),
                executed_shares=float(shares_to_buy),
                executed_value=float(lot_value),
            )
            self._record_trade(
                trades=trades,
                side="buy",
                symbol=sym,
                executed=True,
                shares=float(shares_to_buy),
                price=float(current_price),
                value=float(lot_value),
                slot_index=int(req.get("slot_index") or 0),
                target_bucket_id=req.get("target_bucket_id"),
                target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                requested_buy_value=float(req.get("requested_value") or 0.0),
                requested_buy_shares=float(float(req.get("requested_value") or 0.0) / float(current_price)),
                buy_lot_size=int(lot_size),
                base_allocation_scale=float(base_allocation_scale),
                allocation_scale=float(allocation_scale),
                risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
                buy_reallocation_fill=True,
                buy_reallocation_rank=int(buy_reallocation_rank),
            )
            buy_reallocation_rank += 1

        portfolio_value = self._get_total_portfolio_value(current_step=int(self._current_step), for_trade=True)
        self._performance_history.append(float(portfolio_value))
        pv_prev = (
            float(self._performance_history[-2])
            if len(self._performance_history) > 1
            else float(self._initial_balance)
        )
        pv_curr = float(portfolio_value)
        mode = _normalize_reward_mode(self._reward_mode)
        if mode in (RL_REWARD_MODE_FORMAL, RL_REWARD_MODE_NET_FEE, RL_REWARD_MODE_LOG_RETURN):
            eps = 1e-12
            reward = float(np.log(max(pv_curr, eps) / max(pv_prev, eps)))
        else:
            daily_return = (pv_curr / (pv_prev if pv_prev != 0.0 else 1.0)) - 1.0
            volatility = float(np.std(self._performance_history)) if len(self._performance_history) > 1 else 0.0
            reward = float(daily_return / (volatility + 1e-6))
        estimated_fee_value = 0.0
        estimated_fee_ratio = 0.0
        fee_reward_model = "disabled"
        if mode == RL_REWARD_MODE_NET_FEE and pv_prev > 0.0:
            estimated_fee_value = float(_estimate_executed_trade_fees_reward(trades))
            estimated_fee_ratio = float(estimated_fee_value / pv_prev)
            fee_reward_model = "broker_min5_v1"
            reward -= float(estimated_fee_ratio)
        if float(self._turnover_penalty_coef) > 0.0 and pv_prev > 0.0:
            reward -= float(self._turnover_penalty_coef) * float(turnover_value / pv_prev)
        if float(self._invalid_action_penalty) > 0.0 and int(invalid_count) > 0:
            reward -= float(self._invalid_action_penalty) * float(invalid_count)
        risk_pressure_summary, risk_pressure_reward_adjustment_raw = self._build_risk_pressure_summary(
            slot_action_plans=list(slot_action_plans),
        )
        risk_pressure_reward_adjustment = float(
            float(risk_pressure_reward_adjustment_raw) * float(self._risk_pressure_reward_scale)
        )
        self._last_risk_pressure_summary = dict(risk_pressure_summary)
        self._last_risk_pressure_reward_adjustment_raw = float(risk_pressure_reward_adjustment_raw)
        self._last_risk_pressure_reward_adjustment = float(risk_pressure_reward_adjustment)
        reward += float(risk_pressure_reward_adjustment)
        holding_style_summary = self._build_holding_style_summary_from_symbol_views(
            self._collect_state_symbol_views(current_step=int(self._current_step), for_trade=False)
        )
        self._last_holding_style_summary = dict(holding_style_summary)
        holding_count_penalty = float(holding_style_summary.get("holding_count_penalty") or 0.0)
        if holding_count_penalty > 0.0:
            reward -= float(holding_count_penalty)

        if done:
            self._balance = float(portfolio_value)
            for sym in list(self._positions.keys()):
                self._positions[sym] = 0.0
                self._avg_costs[sym] = 0.0
                self._purchase_dates[sym] = []

        info: dict[str, Any] = {
            "symbols": list(self._active_symbols),
            "trades": list(trades),
            "trade_count": int(len(trades)),
            "invalid_action_count": int(invalid_count),
            "turnover_value": float(turnover_value),
            "estimated_fee_value": float(estimated_fee_value),
            "estimated_fee_ratio": float(estimated_fee_ratio),
            "fee_reward_model": str(fee_reward_model),
            "env_family": _SEAT_ENV_FAMILY_ID,
            "action_space_family": str(self._action_space_family),
            "slot_action_kinds": [
                str((item or {}).get("slot_action_kind") or "hold")
                for item in slot_action_plans[: int(self._seat_symbol_count)]
            ],
            "slot_target_bucket_ids": (
                [
                    int((item or {}).get("target_bucket_id"))
                    for item in slot_action_plans[: int(self._seat_symbol_count)]
                    if (item or {}).get("target_bucket_id") is not None
                ]
                if self._uses_bucket_action_space()
                else []
            ),
            "slot_target_position_ratios": [
                float((item or {}).get("target_position_ratio") or 0.0)
                for item in slot_action_plans[: int(self._seat_symbol_count)]
            ],
            "slot_target_position_ratio_raws": [
                float((item or {}).get("target_position_ratio_raw") or 0.0)
                for item in slot_action_plans[: int(self._seat_symbol_count)]
            ],
            "slot_current_position_ratios": [
                float((item or {}).get("current_position_ratio") or 0.0)
                for item in slot_action_plans[: int(self._seat_symbol_count)]
            ],
            "buy_allocation_scale": float(allocation_scale),
            "buy_base_allocation_scale": float(base_allocation_scale),
            "buy_request_count": int(len(buy_requests)),
            "buy_execution_summary": dict(self._build_buy_execution_summary()),
            "buy_side_risk_controls": {
                "cash_reserve_ratio": float(risk_cash_reserve_ratio),
                "buy_scale_cap_hint": float(risk_buy_scale_cap_hint),
                "reserved_cash_target": float(reserved_cash_target),
                "deployable_cash_target_hint": float(max(0.0, pre_buy_balance - reserved_cash_target)),
                "stop_loss_count": int(buy_side_risk_controls.get("stop_loss_count") or 0.0),
                "take_profit_count": int(buy_side_risk_controls.get("take_profit_count") or 0.0),
                "mode": "diagnostic_only",
            },
            "sell_priority_summary": {
                "sell_request_count": int(len(sell_requests_sorted)),
                "ordered_symbols": [str(item.get("symbol") or "") for item in sell_requests_sorted],
                "ordered_signals": [str(item.get("signal") or "hold") for item in sell_requests_sorted],
            },
            "sell_execution_summary": dict(self._build_sell_execution_summary()),
            "risk_pressure_summary": dict(risk_pressure_summary),
            "risk_response_summary": dict(self._build_risk_response_summary()),
            "risk_manager_runtime_state": dict(self._build_runtime_risk_manager_state_summary()),
            "risk_pressure_reward_scale": float(self._risk_pressure_reward_scale),
            "risk_pressure_reward_adjustment_raw": float(risk_pressure_reward_adjustment_raw),
            "risk_pressure_reward_adjustment": float(risk_pressure_reward_adjustment),
            "holding_style_summary": dict(holding_style_summary),
            "holding_count_penalty": float(holding_count_penalty),
        }
        bucket_action_summary = self._build_bucket_action_summary()
        if isinstance(bucket_action_summary, dict) and bucket_action_summary:
            info["bucket_action_summary"] = dict(bucket_action_summary)
        if done:
            info["episode_metrics"] = dict(self.get_performance_metrics())
        return self._build_state(), float(reward), bool(done), False, info

    def get_performance_metrics(self) -> dict[str, float]:
        if not self._performance_history:
            return {
                "max_drawdown": 0.0,
                "profitability": 0.0,
                "risk_adjusted_return": 0.0,
                "win_rate": 0.0,
            }
        returns = pd.Series(self._performance_history).pct_change().dropna()
        profitability = (float(self._performance_history[-1]) / float(self._initial_balance)) - 1.0
        sharpe_ratio = (
            returns.mean() / (returns.std() + 1e-6) * np.sqrt(252) if returns.std() > 0 else 0.0
        )
        cumulative = pd.Series(self._performance_history)
        peak = cumulative.cummax()
        drawdown = (cumulative - peak) / peak
        max_drawdown = float(drawdown.min()) if not drawdown.empty else 0.0
        win_rate = float((returns > 0).sum() / len(returns)) if len(returns) > 0 else 0.0
        buy_summary = self._build_buy_execution_summary()
        bucket_summary = self._build_bucket_action_summary()
        sell_summary = self._build_sell_execution_summary()
        risk_response_summary = self._build_risk_response_summary()
        cash_reserve_summary = self._build_cash_reserve_summary()
        out = {
            "profitability": float(profitability),
            "risk_adjusted_return": float(sharpe_ratio),
            "max_drawdown": float(max_drawdown),
            "win_rate": float(win_rate),
            "positive_day_rate": float(win_rate),
            "trade_win_rate": (
                float(sell_summary.get("trade_win_rate"))
                if sell_summary.get("trade_win_rate") is not None
                else 0.0
            ),
            "buy_request_count": int(buy_summary.get("buy_request_count") or 0),
            "buy_trade_count": int(buy_summary.get("buy_trade_count") or 0),
            "buy_partial_fill_count": int(buy_summary.get("buy_partial_fill_count") or 0),
            "buy_zero_fill_count": int(buy_summary.get("buy_zero_fill_count") or 0),
            "buy_lot_size_adjusted_count": int(buy_summary.get("buy_lot_size_adjusted_count") or 0),
            "buy_lot_size_blocked_count": int(buy_summary.get("buy_lot_size_blocked_count") or 0),
            "buy_requested_value_total": buy_summary.get("requested_value_total"),
            "buy_executed_value_total": buy_summary.get("executed_value_total"),
            "buy_fill_ratio_total": buy_summary.get("fill_ratio_total"),
            "buy_execution_summary": dict(buy_summary),
            "cash_reserve_step_count": int(cash_reserve_summary.get("step_count") or 0),
            "cash_reserve_pressured_step_count": int(cash_reserve_summary.get("pressured_step_count") or 0),
            "cash_reserve_ratio_mean": cash_reserve_summary.get("cash_reserve_ratio_mean"),
            "reserved_cash_target_mean": cash_reserve_summary.get("reserved_cash_target_mean"),
            "deployable_cash_target_hint_mean": cash_reserve_summary.get("deployable_cash_target_hint_mean"),
            "cash_reserve_summary": dict(cash_reserve_summary),
            "sell_trade_count": int(sell_summary.get("sell_trade_count") or 0),
            "sell_stop_loss_count": int((sell_summary.get("by_signal") or {}).get("stop_loss") or 0),
            "sell_take_profit_count": int((sell_summary.get("by_signal") or {}).get("take_profit") or 0),
            "sell_rebalance_count": int((sell_summary.get("by_signal") or {}).get("rebalance") or 0),
            "sell_realized_pnl_ratio_mean": sell_summary.get("realized_pnl_ratio_mean"),
            "sell_stop_loss_realized_pnl_ratio_mean": sell_summary.get("stop_loss_realized_pnl_ratio_mean"),
            "sell_take_profit_realized_pnl_ratio_mean": sell_summary.get("take_profit_realized_pnl_ratio_mean"),
            "sell_rebalance_realized_pnl_ratio_mean": sell_summary.get("rebalance_realized_pnl_ratio_mean"),
            "sell_execution_summary": dict(sell_summary),
            "risk_response_summary": dict(risk_response_summary),
            "risk_manager_runtime_state": dict(self._build_runtime_risk_manager_state_summary()),
            "preferred_holding_count_min": self._preferred_holding_count_min,
            "preferred_holding_count_max": self._preferred_holding_count_max,
            "holding_count_penalty_coef": float(self._holding_count_penalty_coef),
            "holding_style_last_band_status": str((self._last_holding_style_summary or {}).get("band_status") or "unconfigured"),
            "holding_style_last_distance": int((self._last_holding_style_summary or {}).get("holding_count_distance") or 0),
            "holding_style_last_penalty": float((self._last_holding_style_summary or {}).get("holding_count_penalty") or 0.0),
            "holding_style_last_concentration_hhi": float((self._last_holding_style_summary or {}).get("seat_position_concentration_hhi") or 0.0),
            "risk_pressure_last_stop_loss_count": int((self._last_risk_pressure_summary or {}).get("stop_loss_count") or 0),
            "risk_pressure_last_take_profit_count": int((self._last_risk_pressure_summary or {}).get("take_profit_count") or 0),
            "risk_pressure_last_reward_adjustment_raw": float(self._last_risk_pressure_reward_adjustment_raw or 0.0),
            "risk_pressure_last_reward_adjustment": float(self._last_risk_pressure_reward_adjustment or 0.0),
        }
        if isinstance(bucket_summary, dict) and bucket_summary:
            out["bucket_action_summary"] = dict(bucket_summary)
        return out

    def _build_runtime_risk_manager_state_summary(self) -> dict[str, Any]:
        per_symbol: dict[str, Any] = {}
        has_error = False
        for sym in self._active_symbols[: int(self._seat_symbol_count)]:
            env = self._get_or_create_symbol_env(sym)
            row = _extract_runtime_risk_meta_from_env(env)
            payload = {
                "status": str(row.get("runtime_state_status") or "unknown"),
                "error": row.get("runtime_state_error"),
            }
            per_symbol[str(sym)] = payload
            if str(payload.get("status") or "") == "error":
                has_error = True
        return {
            "has_error": bool(has_error),
            "per_symbol": dict(per_symbol),
        }


def _normalize_vector_env_backend(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in _VECTOR_ENV_ALLOWED_BACKENDS:
        return raw
    return ""


def _normalize_vector_env_mode(value: Any, *, enabled_requested: bool) -> str:
    raw = str(value or "").strip().lower()
    if raw in _VECTOR_ENV_ALLOWED_MODES:
        return raw
    if enabled_requested:
        return "diagnostic_only"
    return "disabled"


def _resolve_vector_env_runtime_config(
    *,
    meta: dict[str, Any],
    env_family: str,
    enable_fundamental: bool,
    fundamental_analyzer: Any | None,
) -> dict[str, Any]:
    enabled_requested = bool(meta.get("vector_env_enabled", False))
    backend_requested_raw = str(meta.get("vector_env_backend") or "dummy").strip().lower() or "dummy"
    backend_requested = _normalize_vector_env_backend(backend_requested_raw)
    num_envs_requested = max(1, _safe_int(meta.get("vector_env_num_envs"), 1))
    mode = _normalize_vector_env_mode(meta.get("vector_env_mode"), enabled_requested=enabled_requested)
    family_effective = _normalize_env_family_id(env_family)

    cfg: dict[str, Any] = {
        "enabled_requested": bool(enabled_requested),
        "enabled_effective": False,
        "backend_requested": str(backend_requested_raw),
        "backend_effective": "disabled",
        "num_envs_requested": int(num_envs_requested),
        "num_envs_effective": 1,
        "mode": str(mode),
        "fallback_reason": "",
        "compatibility_status": "disabled_by_request",
    }
    if not enabled_requested or mode == "disabled":
        return cfg
    if not backend_requested:
        cfg["fallback_reason"] = "vector_env_backend_invalid"
        cfg["compatibility_status"] = "disabled_invalid_backend"
        return cfg
    if num_envs_requested <= 1:
        cfg["fallback_reason"] = "vector_env_num_envs_le_1"
        cfg["compatibility_status"] = "disabled_num_envs_le_1"
        return cfg
    if family_effective != _SEAT_ENV_FAMILY_ID:
        cfg["fallback_reason"] = "vector_env_phase_a_only_supports_seat_portfolio_v1"
        cfg["compatibility_status"] = "disabled_env_family_unsupported_phase_a"
        return cfg

    backend_effective = str(backend_requested)
    compatibility_status = f"enabled_{backend_effective}"
    fallback_reason = ""
    if backend_effective == "subproc" and (bool(enable_fundamental) or fundamental_analyzer is not None):
        backend_effective = "dummy"
        compatibility_status = "fallback_subproc_to_dummy_phase_a"
        fallback_reason = "subproc_backend_incompatible_with_fundamental_phase_a"

    cfg["enabled_effective"] = True
    cfg["backend_effective"] = str(backend_effective)
    cfg["num_envs_effective"] = int(num_envs_requested)
    cfg["fallback_reason"] = str(fallback_reason)
    cfg["compatibility_status"] = str(compatibility_status)
    return cfg


def _build_training_env_kwargs(
    *,
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    symbol_to_df: dict[str, pd.DataFrame],
    window_size: int,
    initial_balance: float,
    trader_id: str,
    seed: int,
    risk_params_override: dict[str, Any] | None = None,
    disable_dynamic_risk_scaling: bool = False,
    risk_manager: Any | None = None,
    enable_fundamental: bool = False,
    enable_sector_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_stock_behavior_features: bool = False,
    fundamental_analyzer: Any | None = None,
    fundamental_config: dict[str, Any] | None = None,
    reward_mode: str = RL_REWARD_MODE_FORMAL,
    turnover_penalty_coef: float = 0.0,
    invalid_action_penalty: float = 0.0,
    risk_pressure_reward_scale: float = 0.0,
    preferred_holding_count_min: int | None = None,
    preferred_holding_count_max: int | None = None,
    holding_count_penalty_coef: float = 0.0,
    target_position_buckets: list[float] | tuple[float, ...] | None = None,
    state_standardization_mode: str = "window",
) -> tuple[str, dict[str, Any]]:
    family = _normalize_env_family_id(env_family)
    kwargs = dict(
        symbol_to_df=dict(symbol_to_df or {}),
        window_size=int(window_size),
        initial_balance=float(initial_balance),
        trader_id=str(trader_id),
        seed=int(seed),
        risk_params_override=dict(risk_params_override or {}),
        disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
        risk_manager=risk_manager,
        enable_fundamental=bool(enable_fundamental),
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        fundamental_analyzer=fundamental_analyzer,
        fundamental_config=fundamental_config,
        reward_mode=_normalize_reward_mode(reward_mode),
        turnover_penalty_coef=float(turnover_penalty_coef or 0.0),
        invalid_action_penalty=float(invalid_action_penalty or 0.0),
        risk_pressure_reward_scale=float(risk_pressure_reward_scale or 0.0),
        target_position_buckets=target_position_buckets,
        state_standardization_mode=str(state_standardization_mode or "window"),
    )
    if family == _SEAT_ENV_FAMILY_ID:
        kwargs["seat_symbol_count"] = int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT)
        kwargs["action_space_family"] = action_space_family
        kwargs["preferred_holding_count_min"] = preferred_holding_count_min
        kwargs["preferred_holding_count_max"] = preferred_holding_count_max
        kwargs["holding_count_penalty_coef"] = float(holding_count_penalty_coef or 0.0)
    return str(family), kwargs


def _instantiate_training_env_from_factory_config(factory_config: dict[str, Any]) -> gym.Env:
    family = _normalize_env_family_id((factory_config or {}).get("env_family"))
    kwargs = dict((factory_config or {}).get("kwargs") or {})
    if family == _SEAT_ENV_FAMILY_ID:
        return _SeatPortfolioEnv(**kwargs)
    return _MultiSymbolTradingEnv(**kwargs)


def _build_training_env_factory_config(
    *,
    seed: int,
    env_family: str,
    kwargs: dict[str, Any],
) -> dict[str, Any]:
    payload = dict(kwargs or {})
    payload["seed"] = int(seed)
    return {
        "env_family": str(_normalize_env_family_id(env_family)),
        "kwargs": payload,
    }


def _build_training_env(
    *,
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    symbol_to_df: dict[str, pd.DataFrame],
    window_size: int,
    initial_balance: float,
    trader_id: str,
    seed: int,
    risk_params_override: dict[str, Any] | None = None,
    disable_dynamic_risk_scaling: bool = False,
    risk_manager: Any | None = None,
    enable_fundamental: bool = False,
    enable_sector_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_stock_behavior_features: bool = False,
    fundamental_analyzer: Any | None = None,
    fundamental_config: dict[str, Any] | None = None,
    reward_mode: str = RL_REWARD_MODE_FORMAL,
    turnover_penalty_coef: float = 0.0,
    invalid_action_penalty: float = 0.0,
    risk_pressure_reward_scale: float = 0.0,
    preferred_holding_count_min: int | None = None,
    preferred_holding_count_max: int | None = None,
    holding_count_penalty_coef: float = 0.0,
    target_position_buckets: list[float] | tuple[float, ...] | None = None,
    state_standardization_mode: str = "window",
) -> gym.Env:
    family, kwargs = _build_training_env_kwargs(
        env_family=env_family,
        seat_symbol_count=seat_symbol_count,
        action_space_family=action_space_family,
        symbol_to_df=symbol_to_df,
        window_size=window_size,
        initial_balance=initial_balance,
        trader_id=trader_id,
        seed=seed,
        risk_params_override=risk_params_override,
        disable_dynamic_risk_scaling=disable_dynamic_risk_scaling,
        risk_manager=risk_manager,
        enable_fundamental=enable_fundamental,
        enable_sector_features=enable_sector_features,
        enable_cyq_features=enable_cyq_features,
        enable_market_env_features=enable_market_env_features,
        enable_market_env_probe_features=enable_market_env_probe_features,
        enable_stock_behavior_features=enable_stock_behavior_features,
        fundamental_analyzer=fundamental_analyzer,
        fundamental_config=fundamental_config,
        reward_mode=reward_mode,
        turnover_penalty_coef=turnover_penalty_coef,
        invalid_action_penalty=invalid_action_penalty,
        risk_pressure_reward_scale=risk_pressure_reward_scale,
        preferred_holding_count_min=preferred_holding_count_min,
        preferred_holding_count_max=preferred_holding_count_max,
        holding_count_penalty_coef=holding_count_penalty_coef,
        target_position_buckets=target_position_buckets,
        state_standardization_mode=state_standardization_mode,
    )
    return _instantiate_training_env_from_factory_config(
        _build_training_env_factory_config(
            seed=int(seed),
            env_family=str(family),
            kwargs=kwargs,
        )
    )


def _build_learning_env(
    *,
    vector_env_config: dict[str, Any] | None = None,
    **kwargs: Any,
) -> Any:
    cfg = dict(vector_env_config or {})
    enabled = bool(cfg.get("enabled_effective"))
    if not enabled:
        return _build_training_env(**kwargs)

    family, env_kwargs = _build_training_env_kwargs(**kwargs)
    backend = str(cfg.get("backend_effective") or "dummy").strip().lower() or "dummy"
    num_envs = max(1, int(cfg.get("num_envs_effective") or 1))
    base_seed = int(env_kwargs.get("seed") or kwargs.get("seed") or 0)
    env_fns = [
        partial(
            _instantiate_training_env_from_factory_config,
            _build_training_env_factory_config(
                seed=int(base_seed + idx),
                env_family=str(family),
                kwargs=env_kwargs,
            ),
        )
        for idx in range(int(num_envs))
    ]
    if backend == "subproc":
        return SubprocVecEnv(env_fns)
    return DummyVecEnv(env_fns)


def _build_action_space_runtime_consistency_entry(
    *,
    stage: str,
    action_space_identity: dict[str, Any],
    action_space: Any,
    env_family: str,
    seat_symbol_count: int,
    seat_target_position_buckets: list[float] | tuple[float, ...],
) -> dict[str, Any]:
    expected_family = str(action_space_identity.get("family") or "")
    actual_family = "unknown"
    actual_shape: list[int] = []
    bucket_count: int | None = None

    if isinstance(action_space, spaces.Box):
        actual_family = _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID
        actual_shape = [int(x) for x in tuple(getattr(action_space, "shape", ()) or ())]
    elif isinstance(action_space, spaces.MultiDiscrete):
        actual_family = _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID
        try:
            raw_nvec = getattr(action_space, "nvec", [])
            nvec = [int(x) for x in list(raw_nvec)]
        except Exception:
            nvec = []
        actual_shape = [int(len(nvec))]
        if nvec:
            bucket_count = int(nvec[0])
    elif isinstance(action_space, spaces.Discrete):
        actual_family = _LEGACY_ACTION_SPACE_FAMILY_ID
        actual_shape = [int(getattr(action_space, "n", 0) or 0)]

    status = "ok"
    if expected_family != actual_family:
        status = "mismatch"
    elif expected_family == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID and actual_shape != [int(seat_symbol_count)]:
        status = "mismatch"
    elif expected_family == _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID:
        expected_bucket_count = int(len(list(seat_target_position_buckets or [])))
        if actual_shape != [int(seat_symbol_count)] or int(bucket_count or 0) != int(expected_bucket_count):
            status = "mismatch"
    elif (
        _normalize_env_family_id(env_family) == _LEGACY_ENV_FAMILY_ID
        and expected_family == _LEGACY_ACTION_SPACE_FAMILY_ID
        and actual_shape != [3]
    ):
        status = "mismatch"

    return {
        "stage": str(stage),
        "source": "env.action_space",
        "status": str(status),
        "expected_action_space_family": str(expected_family),
        "actual_action_space_family": str(actual_family),
        "actual_action_space_shape": list(actual_shape),
        "seat_symbol_count": int(seat_symbol_count),
        "seat_target_bucket_count": int(len(list(seat_target_position_buckets or []))),
    }


def _assert_env_matches_action_space_identity(
    *,
    stage: str,
    action_space_identity: dict[str, Any],
    env: Any,
    env_family: str,
    seat_symbol_count: int,
    seat_target_position_buckets: list[float] | tuple[float, ...],
) -> dict[str, Any]:
    diag = _build_action_space_runtime_consistency_entry(
        stage=str(stage),
        action_space_identity=action_space_identity,
        action_space=getattr(env, "action_space", None),
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(seat_target_position_buckets or []),
    )
    if str(diag.get("status") or "") != "ok":
        raise RuntimeError(
            "action_space_contract_env_mismatch:"
            f"stage={stage}:"
            f"expected_action_space_family={diag.get('expected_action_space_family')}:"
            f"actual_action_space_family={diag.get('actual_action_space_family')}:"
            f"actual_action_space_shape={tuple(diag.get('actual_action_space_shape') or [])}"
        )
    return diag


class _MultiSymbolTradingEnv(gym.Env):
    """Episode-level symbol sampling wrapper around TradingEnv."""

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        *,
        symbol_to_df: dict[str, pd.DataFrame],
        window_size: int,
        initial_balance: float,
        trader_id: str,
        seed: int,
        risk_params_override: dict[str, Any] | None = None,
        # Training-only: freeze dynamic risk scaling to avoid early "no-trade collapse".
        # Default False keeps legacy semantics unchanged; caller can explicitly disable it.
        disable_dynamic_risk_scaling: bool = False,
        risk_manager: Any | None = None,
        enable_fundamental: bool = False,
        enable_sector_features: bool = False,
        enable_sector_weak_moneyflow_features: bool = False,
        enable_cyq_features: bool = False,
        enable_market_env_features: bool = False,
        enable_market_env_probe_features: bool = False,
        enable_stock_behavior_features: bool = False,
        fundamental_analyzer: Any | None = None,
        fundamental_config: dict[str, Any] | None = None,
        # Reward shaping knobs (training-domain only; see RL_REWARD_EVOLUTION_ARCHIVE).
        reward_mode: str = RL_REWARD_MODE_FORMAL,
        turnover_penalty_coef: float = 0.0,
        invalid_action_penalty: float = 0.0,
        risk_pressure_reward_scale: float = 0.0,
        target_position_buckets: list[float] | tuple[float, ...] | None = None,
        state_standardization_mode: str = "window",
    ) -> None:
        super().__init__()
        if not symbol_to_df:
            raise ValueError("symbol_to_df is empty")
        self._symbols = sorted(symbol_to_df.keys())
        self._symbol_to_df = symbol_to_df
        self._window_size = int(window_size)
        self._initial_balance = float(initial_balance)
        self._trader_id = str(trader_id)
        self._rng = np.random.default_rng(int(seed))
        self._risk_params_override = dict(risk_params_override or {})
        self._episode_count = 0
        self._risk_manager = risk_manager
        self._disable_dynamic_risk_scaling = bool(disable_dynamic_risk_scaling)
        self._reward_mode = _normalize_reward_mode(reward_mode)
        self._turnover_penalty_coef = float(turnover_penalty_coef or 0.0)
        self._invalid_action_penalty = float(invalid_action_penalty or 0.0)
        self._risk_pressure_reward_scale = float(max(0.0, float(risk_pressure_reward_scale or 0.0)))
        self._state_standardization_mode = str(state_standardization_mode or "window").strip() or "window"

        # Fundamental feature flag (训练域可选): 默认关闭以保持最小可用；由上游 job/schedule 显式启用。
        self._enable_fundamental = bool(enable_fundamental)
        self._enable_sector_features = bool(enable_sector_features)
        self._enable_sector_weak_moneyflow_features = bool(enable_sector_weak_moneyflow_features)
        self._enable_cyq_features = bool(enable_cyq_features)
        self._enable_market_env_features = bool(enable_market_env_features)
        self._enable_market_env_probe_features = bool(enable_market_env_probe_features)
        self._enable_stock_behavior_features = bool(enable_stock_behavior_features)
        (
            self._enable_fundamental,
            self._fundamental_analyzer,
            _disabled_reason,
            _resolution_mode,
        ) = _resolve_optional_fundamental_analyzer(
            enable_requested=bool(self._enable_fundamental),
            fundamental_analyzer=fundamental_analyzer,
            fundamental_config=fundamental_config,
        )

        from strategies.ai_traders.trader_stable_legacy_env import TradingEnv
        from strategies.risk.risk_manager import RiskManager
        self._risk_manager = self._risk_manager or RiskManager()
        self._trading_env_cls = TradingEnv
        self._env_cache: dict[str, Any] = {}

        sample_symbol = next(iter(self._symbols))
        env = self._get_or_create_symbol_env(sample_symbol)
        self._env = env
        self.observation_space = env.observation_space
        self.action_space = env.action_space
        self._current_symbol = self._symbols[0]

    def _refresh_symbol_env_runtime_state(self, env: Any) -> Any:
        env.risk_manager = self._risk_manager
        current_risk_params = dict(getattr(env, "risk_params", {}) or {})
        latest_risk_params, runtime_diag = self._resolve_runtime_risk_params(fallback=current_risk_params)
        env.risk_params = dict(latest_risk_params)
        env.risk_params.update(self._risk_params_override)
        env.risk_manager_runtime_state_status = str(runtime_diag.get("status") or "unknown")
        env.risk_manager_runtime_state_error = runtime_diag.get("error")
        return env

    def _resolve_runtime_risk_params(
        self,
        *,
        fallback: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        getter = getattr(self._risk_manager, "get_trader_risk_params", None)
        if not callable(getter):
            return dict(fallback), {
                "status": "error",
                "error": "missing_get_trader_risk_params",
            }
        try:
            latest_risk_params = getter(self._trader_id)
        except Exception as exc:
            return dict(fallback), {
                "status": "error",
                "error": str(exc),
            }
        if not isinstance(latest_risk_params, dict):
            return dict(fallback), {
                "status": "error",
                "error": "invalid_risk_params_payload",
            }
        return dict(latest_risk_params), {"status": "updated", "error": None}

    def _build_symbol_env(self, symbol: str) -> Any:
        df = self._symbol_to_df[str(symbol)]
        env = _instantiate_with_supported_kwargs(
            self._trading_env_cls,
            data=df,
            window_size=self._window_size,
            initial_balance=self._initial_balance,
            trader_id=self._trader_id,
            risk_manager=self._risk_manager,
            enable_dynamic_risk_scaling=not self._disable_dynamic_risk_scaling,
            enable_fundamental=bool(self._enable_fundamental),
            enable_sector_features=bool(self._enable_sector_features),
            enable_sector_weak_moneyflow_features=bool(self._enable_sector_weak_moneyflow_features),
            enable_cyq_features=bool(self._enable_cyq_features),
            enable_market_env_features=bool(self._enable_market_env_features),
            enable_market_env_probe_features=bool(self._enable_market_env_probe_features),
            enable_stock_behavior_features=bool(self._enable_stock_behavior_features),
            fundamental_analyzer=self._fundamental_analyzer if self._enable_fundamental else None,
            reward_mode=self._reward_mode,
            turnover_penalty_coef=float(self._turnover_penalty_coef),
            invalid_action_penalty=float(self._invalid_action_penalty),
            state_standardization_mode=self._state_standardization_mode,
        )
        return self._refresh_symbol_env_runtime_state(env)

    def _get_or_create_symbol_env(self, symbol: str) -> Any:
        sym = str(symbol)
        env = self._env_cache.get(sym)
        if env is None:
            env = self._build_symbol_env(sym)
            self._env_cache[sym] = env
        return self._refresh_symbol_env_runtime_state(env)

    def reset(self, seed: int | None = None, options: dict[str, Any] | None = None):
        _ = options
        self._episode_count += 1
        if seed is not None:
            idx = int(np.random.default_rng(int(seed)).integers(0, len(self._symbols)))
        else:
            idx = int(self._rng.integers(0, len(self._symbols)))
        sym = self._symbols[idx]
        self._current_symbol = sym
        env = self._get_or_create_symbol_env(sym)
        self._env = env
        obs, info = env.reset(seed=seed)
        info = dict(info or {})
        info["symbol"] = sym
        info["episode"] = int(self._episode_count)
        return obs, info

    def step(self, action):
        obs, reward, terminated, truncated, info = self._env.step(action)
        info = dict(info or {})
        info["symbol"] = self._current_symbol
        if bool(terminated) or bool(truncated):
            try:
                info["episode_metrics"] = dict(self._env.get_performance_metrics())
            except Exception as exc:
                info["episode_metrics"] = {
                    "status": "error",
                    "error": str(exc),
                }
        return obs, reward, terminated, truncated, info


def _select_algo(trader_type: str, meta: dict[str, Any] | None = None) -> tuple[type[BaseAlgorithm], dict[str, Any]]:
    tt = _normalize_trader_type(trader_type)
    algo_family_override = str(((meta or {}).get("algo_family_override") if isinstance(meta, dict) else "") or "").strip().lower()
    if tt == "opportunistic":
        algo_cfg: dict[str, Any] = {"gamma": 0.99, "ent_coef": 0.02}
        algo_cls = PPO
    elif tt == "explorer":
        algo_cls = A2C if algo_family_override == "a2c" else PPO
        algo_cfg = {"gamma": 0.99, "ent_coef": 0.03}
    elif tt == "trend":
        algo_cls = A2C if algo_family_override == "a2c" else PPO
        algo_cfg = {"gamma": 0.995, "ent_coef": 0.01}
    else:
        algo_cls = A2C if algo_family_override == "a2c" else PPO
        algo_cfg = {"gamma": 0.99, "ent_coef": 0.005}
    if isinstance(meta, dict):
        meta["algo_family_override"] = str(algo_family_override or "")
        meta["algo_family_effective"] = str(algo_cls.__name__).lower()

    overrides = (meta or {}).get("algo_overrides") if isinstance(meta, dict) else None
    overrides = overrides if isinstance(overrides, dict) else {}
    out = dict(algo_cfg)
    override_contract = _build_algo_override_contract(
        trader_type=tt,
        algo_cls=algo_cls,
        overrides=overrides,
    )

    def _reject_override(key: str, *, reason: str, requested_value: Any) -> None:
        override_contract["rejected_overrides"][str(key)] = {
            "requested_value": requested_value,
            "reason": str(reason),
        }

    for key, value in overrides.items():
        if str(key) not in _ALGO_OVERRIDE_ALLOWED_KEYS:
            _reject_override(str(key), reason="not_in_formal_allowlist", requested_value=value)

    if tt == "opportunistic" and algo_family_override and algo_family_override != "ppo":
        _reject_override(
            "algo_family_override",
            reason="opportunistic_locked_to_ppo",
            requested_value=algo_family_override,
        )

    def _apply_float_override(
        key: str,
        *,
        min_exclusive: float | None = None,
        min_inclusive: float | None = None,
        max_exclusive: float | None = None,
        max_inclusive: float | None = None,
    ) -> None:
        raw = overrides.get(key)
        if raw is None:
            return
        if key not in _ALGO_OVERRIDE_ALLOWED_KEYS:
            return
        try:
            val = float(raw)
        except Exception:
            _reject_override(key, reason="not_a_float", requested_value=raw)
            return
        if min_exclusive is not None and not (val > float(min_exclusive)):
            _reject_override(key, reason=f"must_be_gt_{min_exclusive}", requested_value=raw)
            return
        if min_inclusive is not None and not (val >= float(min_inclusive)):
            _reject_override(key, reason=f"must_be_gte_{min_inclusive}", requested_value=raw)
            return
        if max_exclusive is not None and not (val < float(max_exclusive)):
            _reject_override(key, reason=f"must_be_lt_{max_exclusive}", requested_value=raw)
            return
        if max_inclusive is not None and not (val <= float(max_inclusive)):
            _reject_override(key, reason=f"must_be_lte_{max_inclusive}", requested_value=raw)
            return
        out[key] = float(val)
        override_contract["accepted_overrides"][str(key)] = float(val)
        override_contract["accepted_keys"].append(str(key))

    def _apply_int_override(
        key: str,
        *,
        min_inclusive: int | None = None,
        max_inclusive: int | None = None,
    ) -> None:
        raw = overrides.get(key)
        if raw is None:
            return
        if key not in _ALGO_OVERRIDE_ALLOWED_KEYS:
            return
        try:
            val = int(raw)
        except Exception:
            _reject_override(key, reason="not_an_int", requested_value=raw)
            return
        if min_inclusive is not None and val < int(min_inclusive):
            _reject_override(key, reason=f"must_be_gte_{min_inclusive}", requested_value=raw)
            return
        if max_inclusive is not None and val > int(max_inclusive):
            _reject_override(key, reason=f"must_be_lte_{max_inclusive}", requested_value=raw)
            return
        out[key] = int(val)
        override_contract["accepted_overrides"][str(key)] = int(val)
        override_contract["accepted_keys"].append(str(key))

    _apply_float_override("gamma", min_exclusive=0.0, max_exclusive=1.0)
    _apply_float_override("ent_coef", min_inclusive=0.0, max_inclusive=1.0)
    _apply_float_override("learning_rate", min_exclusive=0.0, max_inclusive=1.0)
    _apply_float_override("gae_lambda", min_exclusive=0.0, max_inclusive=1.0)
    _apply_float_override("vf_coef", min_inclusive=0.0, max_inclusive=10.0)
    _apply_float_override("max_grad_norm", min_exclusive=0.0, max_inclusive=10.0)
    if algo_cls is PPO:
        _apply_float_override("clip_range", min_exclusive=0.0, max_exclusive=1.0)
    elif "clip_range" in overrides:
        _reject_override("clip_range", reason="algo_not_supported", requested_value=overrides.get("clip_range"))
    _apply_int_override("n_steps", min_inclusive=8, max_inclusive=8192)
    _apply_int_override("batch_size", min_inclusive=8, max_inclusive=8192)

    accepted_keys = sorted({str(x) for x in list(override_contract.get("accepted_keys") or []) if str(x)})
    override_contract["accepted_keys"] = accepted_keys
    if not overrides:
        override_contract["status"] = "no_overrides"
    elif accepted_keys and not (override_contract.get("rejected_overrides") or {}):
        override_contract["status"] = "all_accepted"
    elif accepted_keys:
        override_contract["status"] = "partially_rejected"
    else:
        override_contract["status"] = "all_rejected"
    override_contract["summary_line"] = (
        f"algo_overrides={override_contract['status']}"
        f"｜accepted={','.join(accepted_keys) if accepted_keys else '-'}"
        f"｜rejected={','.join(sorted((override_contract.get('rejected_overrides') or {}).keys())) if (override_contract.get('rejected_overrides') or {}) else '-'}"
    )
    if isinstance(meta, dict):
        meta["algo_override_contract"] = dict(override_contract)
        meta["algo_overrides_requested"] = dict(overrides)
        meta["algo_overrides_effective"] = dict(override_contract.get("accepted_overrides") or {})

    return algo_cls, out


def _default_fine_selection_priority_ratio(trader_type: str) -> float:
    tt = _normalize_trader_type(trader_type)
    if tt == "stable":
        return 0.45
    if tt == "trend":
        return 0.35
    if tt == "opportunistic":
        return 0.30
    if tt == "explorer":
        return 0.20
    return 0.35


def _default_fine_selection_min_ordered_count(trader_type: str, *, max_loaded: int) -> int:
    tt = _normalize_trader_type(trader_type)
    if tt == "stable":
        return min(int(max_loaded), 96)
    if tt == "trend":
        return min(int(max_loaded), 80)
    if tt == "opportunistic":
        return min(int(max_loaded), 64)
    if tt == "explorer":
        return min(int(max_loaded), 48)
    return min(int(max_loaded), 64)


def _resolve_fine_selection_policy(
    *,
    trader_type: str,
    meta: dict[str, Any],
    max_loaded: int,
) -> dict[str, Any]:
    raw_mode = str(meta.get("fine_selection_priority_mode") or "").strip().lower()
    allowed_modes = {
        "candidate_order_prefix_then_seeded_backfill",
        "seeded_shuffle_scan",
    }
    if raw_mode not in allowed_modes:
        raw_mode = "candidate_order_prefix_then_seeded_backfill"
    ratio_default = _default_fine_selection_priority_ratio(trader_type)
    ratio = float(meta.get("fine_selection_priority_ratio") if meta.get("fine_selection_priority_ratio") is not None else ratio_default)
    ratio = min(1.0, max(0.0, float(ratio)))
    min_count_default = _default_fine_selection_min_ordered_count(trader_type, max_loaded=int(max_loaded))
    min_ordered_count = max(0, _safe_int(meta.get("fine_selection_min_ordered_count"), int(min_count_default)))
    backfill_shuffle = bool(meta.get("fine_selection_backfill_shuffle", True))
    ordered_target = 0
    preserve_candidate_order = False
    if raw_mode == "candidate_order_prefix_then_seeded_backfill":
        preserve_candidate_order = True
        ordered_target = min(
            int(max_loaded),
            max(int(min_ordered_count), int(np.ceil(float(max_loaded) * float(ratio)))),
        )
    return {
        "mode": str(raw_mode),
        "preserve_candidate_order": bool(preserve_candidate_order),
        "priority_ratio": float(ratio),
        "min_ordered_count": int(min_ordered_count),
        "ordered_prefix_target": int(ordered_target),
        "backfill_shuffle": bool(backfill_shuffle),
        "max_loaded": int(max_loaded),
    }


def _build_trader_style_profile(
    *,
    trader_type: str,
    algo_cls: type[BaseAlgorithm],
    algo_cfg_effective: dict[str, Any],
    turnover_penalty_coef: float,
    continue_stage1_scale: float,
    continue_stage2_scale: float,
    buy_step_ratio: float,
    fine_selection_policy: dict[str, Any],
) -> dict[str, Any]:
    tt = _normalize_trader_type(trader_type)
    style_goal = {
        "stable": "偏稳健，优先控制回撤与无效换手",
        "trend": "偏趋势，优先在更清晰的主线里持续持有",
        "opportunistic": "偏机会，优先前排高赔率弹性，逆风更快降风险",
        "explorer": "偏修复探索，优先结构修复确认，不鼓励宽池乱试与高位追涨",
    }.get(tt, "未定义")
    turnover_bias = "high"
    if float(turnover_penalty_coef) <= 0.00005:
        turnover_bias = "low"
    elif float(turnover_penalty_coef) <= 0.00012:
        turnover_bias = "medium"
    ent_coef = float(algo_cfg_effective.get("ent_coef") or 0.0)
    exploration_bias = "low"
    if ent_coef >= 0.03:
        exploration_bias = "high"
    elif ent_coef >= 0.01:
        exploration_bias = "medium"
    return {
        "facts_only": True,
        "trader_type": str(tt),
        "style_goal": str(style_goal),
        "algo_class": str(getattr(algo_cls, "__name__", "unknown")),
        "algo_cfg_effective": dict(algo_cfg_effective),
        "turnover_penalty_coef": float(turnover_penalty_coef),
        "turnover_bias": str(turnover_bias),
        "exploration_bias": str(exploration_bias),
        "buy_step_ratio": float(buy_step_ratio),
        "continue_stage1_scale": float(continue_stage1_scale),
        "continue_stage2_scale": float(continue_stage2_scale),
        "stage1_pool_strategy": "broad_universe_shared",
        "stage2_pool_strategy": str(fine_selection_policy.get("mode") or ""),
        "stage2_preserve_candidate_order": bool(fine_selection_policy.get("preserve_candidate_order")),
        "stage2_priority_ratio": float(fine_selection_policy.get("priority_ratio") or 0.0),
        "stage2_min_ordered_count": int(fine_selection_policy.get("min_ordered_count") or 0),
        "stage2_backfill_shuffle": bool(fine_selection_policy.get("backfill_shuffle")),
    }


def _detach_env(model: BaseAlgorithm) -> None:
    # Default artifact store uses pickle; detach env refs to avoid serializing large OHLCV payloads.
    try:
        if hasattr(model, "env"):
            model.env = None  # type: ignore[attr-defined]
    except Exception:
        pass
    try:
        if hasattr(model, "_vec_normalize_env"):
            model._vec_normalize_env = None  # type: ignore[attr-defined]
    except Exception:
        pass


def _initialize_training_runtime_contract_metadata(
    meta: dict[str, Any],
) -> dict[str, Any]:
    observation_profile_diag = _resolve_observation_profile(meta)
    env_family_diag = _resolve_env_family(meta)
    meta["observation_profile"] = str(
        observation_profile_diag.get("observation_profile") or RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    )
    meta["observation_schema_version"] = str(
        observation_profile_diag.get("observation_schema_version")
        or meta.get("observation_profile")
        or RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    )
    observation_schema_lifecycle = get_rl_observation_schema_lifecycle(meta.get("observation_schema_version"))
    meta["observation_schema_lifecycle"] = str(observation_schema_lifecycle.get("lifecycle") or "unknown")
    meta["observation_schema_history_only"] = bool(observation_schema_lifecycle.get("history_only"))
    meta["observation_selector_source"] = str(observation_profile_diag.get("selector_source") or "observation_profile")
    meta["observation_profile_alias_status"] = str(observation_profile_diag.get("profile_alias_status") or "exact")
    meta["observation_profile_expected_switches"] = dict(observation_profile_diag.get("expected_switches") or {})
    meta["env_family"] = str(env_family_diag.get("env_family") or _LEGACY_ENV_FAMILY_ID)
    meta["seat_symbol_count"] = int(env_family_diag.get("seat_symbol_count") or _DEFAULT_SEAT_SYMBOL_COUNT)
    action_space_family_diag = _resolve_action_space_family(
        meta,
        env_family=str(meta.get("env_family") or _LEGACY_ENV_FAMILY_ID),
    )
    meta["action_space_family"] = str(
        action_space_family_diag.get("action_space_family") or _LEGACY_ACTION_SPACE_FAMILY_ID
    )
    return observation_profile_diag


@dataclass
class TraderRLTrainingRunManifest:
    run_id: str
    created_at_utc: str
    finished_at_utc: str | None
    status: str  # running | completed | failed
    trader_type: str
    as_of_date: str | None
    window_days: int
    seed: int
    git_commit: str | None
    trigger_source: str
    stages: dict[str, Any]
    selection: dict[str, Any]
    strategy_registry_snapshot: dict[str, Any]
    metrics: dict[str, Any]
    error: str | None
    metadata: dict[str, Any]
    warm_start: dict[str, Any]


def run_scheduled_trader_rl_training_job(
    *,
    trader_type: str,
    window_days: int | None = None,
    trigger_source: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    meta = dict(extra_metadata or {})
    observation_profile_diag = _initialize_training_runtime_contract_metadata(meta)
    pm = get_path_manager()
    runtime_dir = Path(str(meta.get("runtime_dir") or pm.get_runtime_dir()))
    # Prefer canonical PathManager raw root. Callers may override via meta["data_root"].
    raw_root = pm.get_data_dir("raw")
    default_symbol_dir = raw_root / "stock" / "stock_daily" / "symbol"
    data_root = Path(str(meta.get("data_root") or default_symbol_dir))
    data_root = _resolve_symbol_daily_dir(raw_or_symbol_dir=data_root)

    tt = _normalize_trader_type(trader_type)
    window = int(window_days) if window_days is not None else _safe_int(meta.get("window_days"), 365)
    trigger = str(trigger_source or meta.get("trigger_source") or "manual")
    _assert_formal_schedule_does_not_use_legacy_env_family(
        meta=meta,
        trigger=trigger,
    )
    seed = _safe_int(meta.get("seed"), 42)
    as_of_date = str(meta.get("as_of_date") or date.today().isoformat())

    max_broad = _safe_int(meta.get("max_broad_symbols"), 200)
    max_fine = _safe_int(meta.get("max_fine_symbols"), 300)
    stage1_steps = _safe_int(meta.get("stage1_timesteps"), 50_000)
    stage2_steps = _safe_int(meta.get("stage2_timesteps"), 20_000)
    window_size = _safe_int(meta.get("window_size"), 30)
    # 最小所需行数：至少覆盖 ma60 + window_size。缺失时 fallback 会扩窗到该行数（见 _load_ohlcv_df）。
    min_rows_required = _safe_int(meta.get("min_rows_required"), max(int(window_size) + 2, 70))
    eval_episodes = _safe_int(meta.get("eval_episodes"), 15)
    initial_balance = _safe_float(meta.get("initial_balance"), 100000.0)
    device = str(meta.get("device") or "cpu")
    meta.setdefault("schedule_mode", "formal")
    meta.setdefault("mode", str(meta.get("schedule_mode") or "formal"))
    env_family = str(meta.get("env_family") or _LEGACY_ENV_FAMILY_ID)
    seat_symbol_count = _safe_int(meta.get("seat_symbol_count"), _DEFAULT_SEAT_SYMBOL_COUNT)
    action_space_family = str(
        _normalize_action_space_family_id(meta.get("action_space_family"), env_family=env_family)
    )
    seat_target_position_buckets_eff = _normalize_seat_target_position_buckets(meta.get("seat_target_position_buckets"))
    disable_dynamic_risk_scaling = bool(meta.get("disable_dynamic_risk_scaling", False))
    # Persist effective training-env toggle for replayability (facts-only).
    meta.setdefault("disable_dynamic_risk_scaling", bool(disable_dynamic_risk_scaling))
    # Fundamental feature flag (训练域可选):
    # - Default OFF for manual runs to keep minimal verification loop stable.
    # - Schedules may explicitly enable it; in that case we must keep warm-start + RL env aligned
    #   on observation dim (fail-closed when analyzer init fails).
    enable_fundamental_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_fundamental", False)
    )
    enable_fundamental = bool(enable_fundamental_requested)
    fundamental_config = meta.get("fundamental_config")
    fundamental_config = fundamental_config if isinstance(fundamental_config, dict) else None
    (
        enable_fundamental,
        fundamental_analyzer,
        fundamental_disabled_reason,
        fundamental_resolution_mode,
    ) = _resolve_optional_fundamental_analyzer(
        enable_requested=bool(enable_fundamental),
        fundamental_analyzer=None,
        fundamental_config=fundamental_config,
    )

    # Persist the effective fundamental toggle into metadata for replayability (facts-only).
    meta.setdefault(
        "fundamental",
        _build_fundamental_runtime_metadata(
            enabled_requested=bool(enable_fundamental_requested),
            enabled_effective=bool(enable_fundamental),
            disabled_reason=fundamental_disabled_reason,
            resolution_mode=fundamental_resolution_mode,
        ),
    )

    # ── Sector features (SSOT: ths_member + ths_daily) ──
    # 业务语义：训练默认启用板块特征；Env 不负责读盘/下载，上游把列合并进 OHLCV DataFrame。
    enable_sector_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_sector_features", True)
    )
    enable_sector_features = bool(enable_sector_features_requested)
    enable_sector_weak_moneyflow_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_sector_weak_moneyflow_features", False)
    )
    enable_sector_weak_moneyflow_features = bool(enable_sector_weak_moneyflow_features_requested)
    sector_provider = None
    sector_disabled_reason: str | None = None
    sector_calibration_snapshot: dict[str, Any] | None = None
    if enable_sector_features:
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            from zservices.sector.sector_feature_provider import (
                SectorFeatureProvider,
                load_sector_env_calibration_snapshot,
            )

            sector_provider = SectorFeatureProvider(get_local_unified_data_manager())
            sector_calibration_snapshot = load_sector_env_calibration_snapshot()
        except Exception as exc:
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

    meta.setdefault(
        "sector_features",
        {
            "enabled_requested": bool(enable_sector_features_requested),
            "enabled_effective": bool(enable_sector_features),
            "disabled_reason": sector_disabled_reason,
            "coverage": {},
        },
    )
    if isinstance(sector_calibration_snapshot, dict):
        meta["sector_features"]["calibration"] = {
            "ready": bool(sector_calibration_snapshot.get("ready")),
            "status": str(sector_calibration_snapshot.get("status") or "default"),
            "reason": str(sector_calibration_snapshot.get("reason") or ""),
            "model_version_id": str(sector_calibration_snapshot.get("model_version_id") or ""),
            "artifact_path": str(sector_calibration_snapshot.get("artifact_path") or ""),
            "source": str(sector_calibration_snapshot.get("source") or ""),
        }
        meta["sector_env_calibration_ready"] = bool(sector_calibration_snapshot.get("ready"))
        meta["sector_env_calibration_status"] = str(sector_calibration_snapshot.get("status") or "default")
        meta["sector_env_model_version_id"] = str(sector_calibration_snapshot.get("model_version_id") or "")
        meta["sector_env_calibration_source"] = str(sector_calibration_snapshot.get("source") or "")
    else:
        meta["sector_env_calibration_ready"] = False
        meta["sector_env_calibration_status"] = "default"
        meta["sector_env_model_version_id"] = ""
        meta["sector_env_calibration_source"] = "runtime_data/sector_env_model_last.json"

    # ── CYQ features (SSOT: cyq_perf) ──
    enable_cyq_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_cyq_features", True)
    )
    enable_cyq_features = bool(enable_cyq_features_requested)
    cyq_provider = None
    cyq_disabled_reason: str | None = None
    if enable_cyq_features:
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            from zservices.providers.cyq_feature_provider import CyqFeatureProvider

            cyq_provider = CyqFeatureProvider(get_local_unified_data_manager())
        except Exception as exc:
            enable_cyq_features = False
            cyq_provider = None
            cyq_disabled_reason = f"cyq_provider_init_failed:{exc}"

    meta.setdefault(
        "cyq_features",
        {
            "enabled_requested": bool(enable_cyq_features_requested),
            "enabled_effective": bool(enable_cyq_features),
            "disabled_reason": cyq_disabled_reason,
            "coverage": {},
        },
    )

    # ── Stock behavior features (SSOT: derived/stock_behavior) ──
    enable_stock_behavior_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_stock_behavior_features", False)
    )
    enable_stock_behavior_features = bool(enable_stock_behavior_features_requested)
    stock_behavior_provider = None
    stock_behavior_disabled_reason: str | None = None
    if enable_stock_behavior_features:
        try:
            from zservices.providers.stock_behavior_provider import StockBehaviorProvider

            stock_behavior_provider = StockBehaviorProvider()
        except Exception as exc:
            enable_stock_behavior_features = False
            stock_behavior_provider = None
            stock_behavior_disabled_reason = f"stock_behavior_provider_init_failed:{exc}"

    meta.setdefault(
        "stock_behavior_features",
        {
            "enabled_requested": bool(enable_stock_behavior_features_requested),
            "enabled_effective": bool(enable_stock_behavior_features),
            "disabled_reason": stock_behavior_disabled_reason,
            "coverage": {},
        },
    )

    # ── Market environment features (SSOT: local index_daily + MarketEnvJudgeService index-only facts) ──
    enable_market_env_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_market_env_features", False)
    )
    enable_market_env_probe_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_market_env_probe_features", False)
    )
    enable_market_env_features = bool(enable_market_env_features_requested)
    enable_market_env_probe_features = bool(enable_market_env_probe_features_requested)
    market_env_service = None
    market_env_data_manager = None
    market_env_disabled_reason: str | None = None
    market_env_index_symbol = str(meta.get("market_env_index_symbol") or "000001.SH").strip() or "000001.SH"
    market_env_lookback_days = max(20, _safe_int(meta.get("market_env_lookback_days"), 120))
    if enable_market_env_features:
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            from zservices.market_env.market_env_judge_service import (
                MarketEnvJudgeService,
                ServiceConfig,
            )

            market_env_data_manager = get_local_unified_data_manager()
            market_env_service = MarketEnvJudgeService(config=ServiceConfig())
        except Exception as exc:
            enable_market_env_features = False
            enable_market_env_probe_features = False
            market_env_service = None
            market_env_data_manager = None
            market_env_disabled_reason = f"market_env_service_init_failed:{exc}"

    meta.setdefault(
        "market_env_features",
        {
            "enabled_requested": bool(enable_market_env_features_requested),
            "enabled_effective": bool(enable_market_env_features),
            "disabled_reason": market_env_disabled_reason,
            "index_symbol": str(market_env_index_symbol),
            "lookback_days": int(market_env_lookback_days),
            "coverage": {},
        },
    )
    meta.setdefault(
        "market_env_probe_features",
        {
            "enabled_requested": bool(enable_market_env_probe_features_requested),
            "enabled_effective": bool(enable_market_env_probe_features),
            "feature_names": [],
            "coverage": {},
        },
    )
    market_env_probe_feature_names: list[str] = []
    if enable_market_env_probe_features:
        try:
            from zservices.market_env.model_feature_contract import get_market_env_probe_feature_names

            market_env_probe_feature_names = [
                str(x) for x in get_market_env_probe_feature_names() if str(x).strip()
            ]
        except Exception:
            market_env_probe_feature_names = []
        meta["market_env_probe_features"]["feature_names"] = list(market_env_probe_feature_names)
    meta["market_env_model_version_id"] = ""
    meta["market_env_daily_facts_path"] = ""
    meta["market_env_daily_facts_trade_date_max"] = ""
    meta["market_env_feature_profile"] = ""
    meta["market_env_feature_count"] = 0
    observation_profile_effective_switches = {
        "enable_fundamental": bool(enable_fundamental),
        "enable_sector_features": bool(enable_sector_features),
        "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
        "enable_cyq_features": bool(enable_cyq_features),
        "enable_market_env_features": bool(enable_market_env_features),
        "enable_market_env_probe_features": bool(enable_market_env_probe_features),
        "enable_stock_behavior_features": bool(enable_stock_behavior_features),
    }
    observation_profile_status_parts: list[str] = []
    explicit_override_keys = list(observation_profile_diag.get("explicit_override_keys") or [])
    if explicit_override_keys:
        observation_profile_status_parts.append("explicit_flag_override")
    requested_switches = dict(observation_profile_diag.get("requested_switches") or {})
    ignored_compat_only_keys = list(observation_profile_diag.get("ignored_compat_only_keys") or [])
    if ignored_compat_only_keys:
        observation_profile_status_parts.append("compat_only_override_ignored")
    if observation_profile_effective_switches != requested_switches:
        observation_profile_status_parts.append("runtime_degraded")
    meta["observation_profile_effective_switches"] = dict(observation_profile_effective_switches)
    meta["observation_profile_effective"] = _build_observation_profile_effective_id(
        base_profile=str(meta.get("observation_profile") or RL_OBSERVATION_SCHEMA_VERSION_FORMAL),
        switches=observation_profile_effective_switches,
    )
    meta["observation_profile_status"] = (
        "__and__".join(observation_profile_status_parts)
        if observation_profile_status_parts
        else "exact"
    )
    if explicit_override_keys:
        meta["observation_profile_override_keys"] = list(explicit_override_keys)
    else:
        meta.pop("observation_profile_override_keys", None)
    if ignored_compat_only_keys:
        meta["observation_profile_ignored_compat_only_keys"] = list(ignored_compat_only_keys)
    else:
        meta.pop("observation_profile_ignored_compat_only_keys", None)

    # ── Reward + observation standardization (training-domain only; facts-only manifest) ──
    # Contract-first: persist "effective" values for replayability and to prevent brain-split.
    # Long-term boundary: formal reward may optimize economic outcomes, but must not
    # smuggle in runtime buy/sell/add/reduce rules that replace RL exploration.
    reward_mode_req = str(meta.get("reward_mode") or "").strip()
    try:
        reward_mode_eff = _normalize_reward_mode(reward_mode_req)
    except ValueError as exc:
        meta.setdefault("reward_mode_invalid_requested", reward_mode_req)
        return {
            "success": False,
            "error": str(exc),
            "trader_type": str(tt),
            "trigger_source": str(trigger),
            "as_of_date": str(as_of_date),
            "metadata": dict(meta),
        }

    turnover_penalty_coef_eff = max(0.0, _safe_float(meta.get("turnover_penalty_coef"), 0.0))
    invalid_action_penalty_eff = max(0.0, _safe_float(meta.get("invalid_action_penalty"), 0.0))
    preferred_holding_count_min_eff, preferred_holding_count_max_eff = _normalize_preferred_holding_count_band(
        seat_symbol_count=int(seat_symbol_count),
        preferred_min=meta.get("preferred_holding_count_min"),
        preferred_max=meta.get("preferred_holding_count_max"),
    )
    holding_count_penalty_coef_requested = max(0.0, _safe_float(meta.get("holding_count_penalty_coef"), 0.0))
    reward_shaping_guardrail_source = "unspecified"
    reward_shaping_guardrail_mode = ""
    for _mode_key in ("run_mode", "schedule_mode", "mode"):
        _mode_value = str(meta.get(_mode_key) or "").strip()
        if _mode_value:
            reward_shaping_guardrail_source = str(_mode_key)
            reward_shaping_guardrail_mode = str(_mode_value)
            break
    reward_shaping_guardrail_mode_low = str(reward_shaping_guardrail_mode).lower()
    risk_pressure_reward_scale_default = (
        _FORMAL_RISK_PRESSURE_REWARD_SCALE_CAP
        if reward_shaping_guardrail_mode_low == "formal"
        else 0.0
    )
    risk_pressure_reward_scale_requested = max(
        0.0,
        _safe_float(meta.get("risk_pressure_reward_scale"), risk_pressure_reward_scale_default),
    )
    if preferred_holding_count_min_eff is None and preferred_holding_count_max_eff is None:
        holding_count_penalty_coef_eff = 0.0
        meta["holding_count_penalty_status"] = "inactive_missing_preferred_band"
    else:
        holding_count_penalty_coef_eff = float(holding_count_penalty_coef_requested)
        if reward_shaping_guardrail_mode_low == "formal":
            formal_holding_cap = max(
                0.0,
                _safe_float(
                    meta.get("formal_holding_count_penalty_coef_cap"),
                    _FORMAL_HOLDING_COUNT_PENALTY_COEF_CAP,
                ),
            )
            holding_count_penalty_coef_eff = float(
                min(float(holding_count_penalty_coef_requested), float(formal_holding_cap))
            )
            meta["formal_holding_count_penalty_coef_cap"] = float(formal_holding_cap)
            if holding_count_penalty_coef_requested > float(formal_holding_cap):
                meta["holding_count_penalty_status"] = "clamped_to_formal_cap"
            else:
                meta["holding_count_penalty_status"] = "formal_within_cap"
        else:
            meta["holding_count_penalty_status"] = "non_formal_requested"
    reward_shaping_guardrail_status = "inactive"
    reward_shaping_guardrail_reason = "non_formal_mode"
    risk_pressure_reward_scale_eff = float(risk_pressure_reward_scale_requested)
    if reward_shaping_guardrail_mode_low == "formal":
        # In formal mode, weak runtime shaping is allowed only within a very small cap.
        # Goal: keep RL as the main learner, while letting risk signals provide a
        # light nudge against obviously dangerous add-risk behavior.
        formal_cap = max(
            0.0,
            _safe_float(
                meta.get("formal_risk_pressure_reward_scale_cap"),
                _FORMAL_RISK_PRESSURE_REWARD_SCALE_CAP,
            ),
        )
        risk_pressure_reward_scale_eff = float(
            min(float(risk_pressure_reward_scale_requested), float(formal_cap))
        )
        meta["formal_risk_pressure_reward_scale_cap"] = float(formal_cap)
        if risk_pressure_reward_scale_requested > float(formal_cap):
            reward_shaping_guardrail_status = "clamped_to_formal_cap"
            reward_shaping_guardrail_reason = "formal_training_caps_runtime_reward_shaping"
        elif risk_pressure_reward_scale_requested > 0.0:
            reward_shaping_guardrail_status = "formal_within_cap"
            reward_shaping_guardrail_reason = "formal_training_allows_weak_runtime_reward_shaping_with_cap"
        else:
            reward_shaping_guardrail_status = "formal_zero_requested"
            reward_shaping_guardrail_reason = "formal_training_zero_requested_runtime_reward_shaping"

    state_std_req = str(meta.get("state_standardization_mode") or "window").strip()
    state_std_low = state_std_req.lower()
    if state_std_low in ("global", "scaler", "global_scaler", "legacy"):
        state_std_eff = "global"
    else:
        # Default to per-window standardization to reduce look-ahead leakage risk.
        state_std_eff = "window"
        if state_std_low not in ("window", "rolling", "per_window"):
            meta.setdefault("state_standardization_mode_invalid_requested", state_std_req)

    meta["reward_mode"] = reward_mode_eff
    meta["turnover_penalty_coef"] = float(turnover_penalty_coef_eff)
    meta["invalid_action_penalty"] = float(invalid_action_penalty_eff)
    meta["preferred_holding_count_min"] = preferred_holding_count_min_eff
    meta["preferred_holding_count_max"] = preferred_holding_count_max_eff
    meta["holding_count_penalty_coef"] = float(holding_count_penalty_coef_eff)
    meta["holding_count_penalty_coef_requested"] = float(holding_count_penalty_coef_requested)
    meta["risk_pressure_reward_scale"] = float(risk_pressure_reward_scale_eff)
    meta["risk_pressure_reward_scale_requested"] = float(risk_pressure_reward_scale_requested)
    meta["risk_pressure_reward_scale_effective"] = float(risk_pressure_reward_scale_eff)
    meta["reward_shaping_guardrail_status"] = str(reward_shaping_guardrail_status)
    meta["reward_shaping_guardrail_reason"] = str(reward_shaping_guardrail_reason)
    meta["reward_shaping_guardrail_mode_source"] = str(reward_shaping_guardrail_source)
    meta["reward_shaping_guardrail_mode_value"] = str(reward_shaping_guardrail_mode)
    meta["seat_target_position_buckets"] = [float(x) for x in seat_target_position_buckets_eff]
    meta["seat_target_bucket_count"] = int(len(seat_target_position_buckets_eff))
    meta["state_standardization_mode"] = state_std_eff

    meta["reward_mode_effective"] = str(reward_mode_eff)
    meta["reward_params_effective"] = {
        "turnover_penalty_coef": float(turnover_penalty_coef_eff),
        "invalid_action_penalty": float(invalid_action_penalty_eff),
        "preferred_holding_count_min": preferred_holding_count_min_eff,
        "preferred_holding_count_max": preferred_holding_count_max_eff,
        "holding_count_penalty_coef": float(holding_count_penalty_coef_eff),
        "risk_pressure_reward_scale": float(risk_pressure_reward_scale_eff),
        "fee_reward_model": "broker_min5_v1" if _reward_mode_uses_rate_only_fee_reward(reward_mode_eff) else "disabled",
        "seat_target_position_buckets": [float(x) for x in seat_target_position_buckets_eff],
    }
    meta["state_standardization_mode_effective"] = str(state_std_eff)
    vector_env_config = _resolve_vector_env_runtime_config(
        meta=meta,
        env_family=str(env_family),
        enable_fundamental=bool(enable_fundamental),
        fundamental_analyzer=fundamental_analyzer,
    )
    meta["vector_env"] = dict(vector_env_config)
    meta["vector_env_consistency"] = {
        "observation_contract_check_passed": True,
        "action_space_contract_check_passed": True,
        "env_family": str(_normalize_env_family_id(env_family)),
        "action_space_family": str(action_space_family),
        "diagnostic_notes": [],
    }

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    pid = os.getpid()
    run_id = f"rl_{tt}_{ts}_{pid}"
    run_dir = runtime_dir / "training_runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    # Use a wall-clock timestamp for receipts/duration; keep ISO string for manifest/progress readability.
    started_at_dt = datetime.utcnow()
    started_at = _utc_now_iso()
    git_commit = _git_head()
    run_total_started = time.perf_counter()

    # Runtime-only progress (facts-only; not SSOT): avoid "长跑看不到进度/误判卡住"。
    progress_dir = runtime_dir / "tmp" / "rl_training_progress"
    progress_dir.mkdir(parents=True, exist_ok=True)
    progress_path = progress_dir / f"{run_id}.json"

    def _best_effort_write_progress(payload: dict[str, Any]) -> None:
        try:
            body = dict(payload or {})
            body.setdefault("facts_only", True)
            body.setdefault("run_id", run_id)
            body.setdefault("trader_type", tt)
            body.setdefault("as_of_date", as_of_date)
            body.setdefault("window_days", int(window))
            body.setdefault("progress_path", str(progress_path.as_posix()))
            body.setdefault("manifest_path", str((run_dir / "manifest.json").as_posix()))
            tmp = progress_path.with_suffix(progress_path.suffix + ".tmp")
            tmp.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            tmp.replace(progress_path)
        except Exception:
            pass

    runtime_timing: dict[str, Any] = {
        "schema_version": 1,
        "started_at_utc": started_at,
        "segments": {},
        "vector_env": {
            "env_build_sec": 0.0,
            "learn_wall_time_sec": 0.0,
            "steps_per_sec": None,
            "eval_wall_time_sec": 0.0,
            "baseline_compare_run_id": str(meta.get("compare_baseline_run_id") or ""),
            "stage_breakdown": {},
        },
    }
    meta["runtime_timing"] = runtime_timing

    def _record_timing(name: str, started_perf: float, **extra: Any) -> None:
        try:
            seg = {"seconds": float(max(0.0, time.perf_counter() - float(started_perf)))}
            if extra:
                seg.update({str(k): v for k, v in extra.items()})
            runtime_timing.setdefault("segments", {})[str(name)] = seg
            meta["runtime_timing"] = runtime_timing
        except Exception:
            pass

    def _set_timing_segment(name: str, seconds: float, **extra: Any) -> None:
        try:
            seg = {"seconds": float(max(0.0, float(seconds or 0.0)))}
            if extra:
                seg.update({str(k): v for k, v in extra.items()})
            runtime_timing.setdefault("segments", {})[str(name)] = seg
            meta["runtime_timing"] = runtime_timing
        except Exception:
            pass

    def _append_vector_env_note(note: str) -> None:
        try:
            node = meta.setdefault(
                "vector_env_consistency",
                {
                    "observation_contract_check_passed": True,
                    "action_space_contract_check_passed": True,
                    "env_family": str(_normalize_env_family_id(env_family)),
                    "action_space_family": str(action_space_family),
                    "diagnostic_notes": [],
                },
            )
            notes = node.setdefault("diagnostic_notes", [])
            if isinstance(notes, list) and str(note).strip():
                notes.append(str(note))
        except Exception:
            pass

    def _record_vector_env_stage(
        stage_name: str,
        *,
        build_sec: float | None = None,
        learn_sec: float | None = None,
        timesteps: int | None = None,
        env_obj: Any | None = None,
    ) -> None:
        try:
            node = runtime_timing.setdefault("vector_env", {})
            stage_breakdown = node.setdefault("stage_breakdown", {})
            stage_node = stage_breakdown.setdefault(str(stage_name), {})
            if build_sec is not None:
                stage_node["env_build_sec"] = float(build_sec)
                node["env_build_sec"] = float(node.get("env_build_sec") or 0.0) + float(build_sec)
            if learn_sec is not None:
                stage_node["learn_wall_time_sec"] = float(learn_sec)
                node["learn_wall_time_sec"] = float(node.get("learn_wall_time_sec") or 0.0) + float(learn_sec)
                if timesteps is not None and float(learn_sec) > 0.0:
                    stage_node["steps_per_sec"] = float(timesteps) / float(learn_sec)
            if env_obj is not None:
                stage_node["env_class"] = str(type(env_obj).__name__)
                stage_node["num_envs"] = int(getattr(env_obj, "num_envs", 1) or 1)
            meta["runtime_timing"] = runtime_timing
        except Exception:
            pass

    receipt_id = uuid.uuid4().hex[:12]
    best_effort_write_run_receipt(
        tool="rl_training_runtime",
        kind="trader_rl_training",
        stage="start",
        receipt_id=receipt_id,
        payload={
            "run_id": run_id,
            "trader_type": tt,
            "as_of_date": as_of_date,
            "window_days": int(window),
            "seed": int(seed),
            "device": device,
            "observation_profile": str(meta.get("observation_profile") or ""),
            "observation_profile_effective": str(meta.get("observation_profile_effective") or ""),
            "observation_profile_status": str(meta.get("observation_profile_status") or ""),
            "disable_dynamic_risk_scaling": bool(disable_dynamic_risk_scaling),
            "stage1_timesteps": int(stage1_steps),
            "stage2_timesteps": int(stage2_steps),
            "eval_episodes": int(eval_episodes),
            "enable_fundamental_requested": bool(enable_fundamental_requested),
            "enable_fundamental_effective": bool(enable_fundamental),
            "enable_market_env_features_requested": bool(enable_market_env_features_requested),
            "enable_market_env_features_effective": bool(enable_market_env_features),
            "enable_market_env_probe_features_requested": bool(enable_market_env_probe_features_requested),
            "enable_market_env_probe_features_effective": bool(enable_market_env_probe_features),
            "vector_env": dict(vector_env_config),
            "progress_path": str(progress_path.as_posix()),
            "manifest_path": str((run_dir / "manifest.json").as_posix()),
        },
    )
    _best_effort_write_progress(
        {
            "status": "running",
            "stage": "init",
            "started_at_utc": started_at,
            "progress_path": str(progress_path.as_posix()),
            "manifest_path": str((run_dir / "manifest.json").as_posix()),
            "stages": {
                "stage1": {"timesteps_total": int(stage1_steps), "timesteps_done": 0},
                "stage2": {"timesteps_total": int(stage2_steps), "timesteps_done": 0},
                "eval": {"episodes_total": int(eval_episodes), "episodes_done": 0},
            },
        }
    )

    strategy_snapshot: dict[str, Any] = {"active": [], "pending": []}
    try:
        from strategies.strategy_registry import StrategyStatus, get_registry

        reg = get_registry()
        active = reg.list_strategies(status=StrategyStatus.ACTIVE)
        pending = reg.list_strategies(status=StrategyStatus.PENDING)
        strategy_snapshot["active"] = [s.strategy_id for s in active]
        strategy_snapshot["pending"] = [s.strategy_id for s in pending]
        strategy_snapshot["registry_path"] = getattr(reg, "registry_path", None)
    except Exception as exc:  # pragma: no cover
        strategy_snapshot["error"] = str(exc)

    stock_pool_symbols = _load_universe_symbols_from_stock_pool()
    universe_symbols: list[str] = []
    universe_source = "unknown"
    if isinstance(meta.get("universe_symbols"), list):
        universe_symbols = [str(s).strip() for s in meta["universe_symbols"] if str(s).strip()]
        if universe_symbols:
            universe_source = "metadata.universe_symbols"
    if not universe_symbols:
        if stock_pool_symbols:
            universe_symbols = list(stock_pool_symbols)
            universe_source = "stock_pool_manager"
    if not universe_symbols:
        universe_symbols = _load_universe_symbols_from_local_daily_dir(data_root=data_root)
        if universe_symbols:
            universe_source = "local_daily_dir_fallback"

    candidate_path = meta.get("candidate_snapshot_path")
    candidate_snapshot_facts = _load_candidate_snapshot_facts(
        runtime_dir=runtime_dir,
        explicit_path=candidate_path,
    )
    candidate_symbols_full = _load_candidate_pool(runtime_dir=runtime_dir, trader_type=tt, explicit_path=candidate_path)
    pool_filters: dict[str, Any] = {}
    if stock_pool_symbols:
        universe_symbols, universe_formal_diag = _restrict_symbols_to_formal_universe(
            symbols=universe_symbols,
            allowed_symbols=stock_pool_symbols,
            label="universe_formal_stock_pool",
        )
        pool_filters["universe_formal_stock_pool"] = dict(universe_formal_diag)
        if str(universe_source).startswith("metadata.") and int(universe_formal_diag.get("removed_count") or 0) > 0:
            universe_source = "metadata.universe_symbols_restricted_to_stock_pool"
        candidate_symbols_full, candidate_formal_diag = _restrict_symbols_to_formal_universe(
            symbols=candidate_symbols_full,
            allowed_symbols=stock_pool_symbols,
            label="candidate_formal_stock_pool",
        )
        pool_filters["candidate_formal_stock_pool"] = dict(candidate_formal_diag)
    universe_symbols, universe_filter_diag = _filter_symbols_for_local_d1_features(
        symbols=universe_symbols,
        raw_root=raw_root,
        enable_cyq_features=bool(enable_cyq_features),
        label="universe",
    )
    pool_filters["universe"] = dict(universe_filter_diag)
    candidate_symbols_full, candidate_filter_diag = _filter_symbols_for_local_d1_features(
        symbols=candidate_symbols_full,
        raw_root=raw_root,
        enable_cyq_features=bool(enable_cyq_features),
        label="candidate",
    )
    pool_filters["candidate"] = dict(candidate_filter_diag)
    meta["selection_pool_filters"] = dict(pool_filters)
    selection_reuse_run_id = str(meta.get("selection_reuse_run_id") or "").strip()
    selection_artifact_hint = str(meta.get("selection_artifact_path") or "").strip()
    selection_mode = "sampled"
    selection_reuse_effective_path: Path | None = None
    selection_requested_holdout_symbols: list[str] = []
    selection_requested_broad_train_symbols: list[str] = []
    selection_requested_fine_symbols: list[str] = []
    fine_fallback_reason: str | None = None
    fine_selection_policy = _resolve_fine_selection_policy(
        trader_type=tt,
        meta=meta,
        max_loaded=int(max_fine),
    )
    meta["fine_selection_policy"] = dict(fine_selection_policy)
    session_ohlcv_cache: dict[tuple[str, str, int, str, int], pd.DataFrame | None] = {}
    session_ohlcv_cache_stats = {
        "status": "ready",
        "hits": 0,
        "misses": 0,
        "requested_symbols": 0,
        "cached_symbol_windows": 0,
    }
    meta["session_ohlcv_cache"] = session_ohlcv_cache_stats

    def _load_symbol_window_with_session_cache(sym: str) -> pd.DataFrame | None:
        session_ohlcv_cache_stats["requested_symbols"] = int(session_ohlcv_cache_stats["requested_symbols"]) + 1
        key = _build_ohlcv_session_cache_key(
            data_root=data_root,
            symbol=str(sym),
            window_days=int(window),
            as_of_date=as_of_date,
            min_rows_required=int(min_rows_required),
        )
        if key in session_ohlcv_cache:
            session_ohlcv_cache_stats["hits"] = int(session_ohlcv_cache_stats["hits"]) + 1
        else:
            session_ohlcv_cache_stats["misses"] = int(session_ohlcv_cache_stats["misses"]) + 1
        df = _load_ohlcv_df_via_session_cache(
            session_cache=session_ohlcv_cache,
            data_root=data_root,
            symbol=str(sym),
            window_days=int(window),
            as_of_date=as_of_date,
            min_rows_required=int(min_rows_required),
        )
        session_ohlcv_cache_stats["cached_symbol_windows"] = int(len(session_ohlcv_cache))
        return df

    def _resolve_selection_artifact_path() -> Path | None:
        if selection_artifact_hint:
            s = str(selection_artifact_hint).strip()
            if s.startswith("/app/"):
                s = s[len("/app/") :]
            p = Path(s)
            if not p.is_absolute():
                p = Path.cwd() / p
            return p
        if selection_reuse_run_id:
            return runtime_dir / "training_runs" / selection_reuse_run_id / "selection_symbols.json"
        return None

    def _pick_symbols_with_data(
        *,
        pool: list[str],
        max_loaded: int,
        seed0: int,
        preserve_candidate_order: bool = False,
        ordered_prefix_target: int = 0,
        backfill_shuffle: bool = True,
    ) -> tuple[list[str], dict[str, pd.DataFrame], dict[str, Any]]:
        ordered = list(dict.fromkeys(str(s).strip() for s in pool if str(s).strip()))
        if not ordered:
            return [], {}, {
                "pool_size": 0,
                "scanned": 0,
                "loaded": 0,
                "missing": 0,
                "invalid": 0,
                "too_short": 0,
                "priority_mode": "empty_pool",
                "preserve_candidate_order": bool(preserve_candidate_order),
                "ordered_prefix_target": int(ordered_prefix_target),
                "ordered_prefix_loaded": 0,
                "ordered_scan_count": 0,
                "backfill_shuffle": bool(backfill_shuffle),
                "backfill_used": False,
                "backfill_loaded": 0,
            }

        picked: list[str] = []
        loaded: dict[str, pd.DataFrame] = {}
        missing = 0
        invalid = 0
        too_short = 0
        scanned = 0

        def _try_load_symbol(sym: str) -> bool:
            nonlocal missing, invalid, too_short, scanned
            scanned += 1
            df = _load_symbol_window_with_session_cache(sym)
            if df is None:
                missing += 1
                return False
            if df.empty:
                invalid += 1
                return False
            if len(df) < int(min_rows_required):
                too_short += 1
                return False
            loaded[sym] = df
            picked.append(sym)
            return True

        ordered_prefix_loaded = 0
        ordered_scan_count = 0
        backfill_used = False
        backfill_loaded = 0
        priority_mode = "seeded_shuffle_scan"
        if bool(preserve_candidate_order):
            priority_mode = "candidate_order_prefix_then_seeded_backfill"
            ordered_prefix_target_eff = max(0, min(int(max_loaded), int(ordered_prefix_target)))
            if ordered_prefix_target_eff > 0:
                for sym in ordered:
                    if _try_load_symbol(sym):
                        ordered_prefix_loaded += 1
                    if len(loaded) >= int(ordered_prefix_target_eff):
                        break
                ordered_scan_count = int(scanned)
            remaining = [sym for sym in ordered if sym not in loaded]
            if len(loaded) < int(max_loaded) and remaining:
                backfill_used = True
                if bool(backfill_shuffle):
                    rng = np.random.default_rng(int(seed0))
                    perm = list(rng.permutation(len(remaining)))
                    remaining = [remaining[int(i)] for i in perm]
                for sym in remaining:
                    if _try_load_symbol(sym):
                        backfill_loaded += 1
                    if len(loaded) >= int(max_loaded):
                        break
        else:
            rng = np.random.default_rng(int(seed0))
            perm = list(rng.permutation(len(ordered)))
            for i in perm:
                sym = ordered[int(i)]
                _try_load_symbol(sym)
                if len(loaded) >= int(max_loaded):
                    break
        stats = {
            "pool_size": int(len(ordered)),
            "scanned": int(scanned),
            "loaded": int(len(loaded)),
            "missing": int(missing),
            "invalid": int(invalid),
            "too_short": int(too_short),
            "max_loaded": int(max_loaded),
            "priority_mode": str(priority_mode),
            "preserve_candidate_order": bool(preserve_candidate_order),
            "ordered_prefix_target": int(max(0, ordered_prefix_target)),
            "ordered_prefix_loaded": int(ordered_prefix_loaded),
            "ordered_scan_count": int(ordered_scan_count),
            "backfill_shuffle": bool(backfill_shuffle),
            "backfill_used": bool(backfill_used),
            "backfill_loaded": int(backfill_loaded),
        }
        return picked, loaded, stats

    def _load_fixed_symbols_with_data(*, symbols: list[str], label: str) -> tuple[list[str], dict[str, pd.DataFrame], dict[str, Any]]:
        ordered = [str(s).strip() for s in symbols if str(s).strip()]
        if not ordered:
            return [], {}, {"pool_size": 0, "loaded": 0, "missing": 0, "invalid": 0, "too_short": 0, "selection_mode": "reused_artifact"}
        picked: list[str] = []
        loaded: dict[str, pd.DataFrame] = {}
        missing_syms: list[str] = []
        invalid_syms: list[str] = []
        too_short_syms: list[str] = []
        for sym in ordered:
            df = _load_symbol_window_with_session_cache(sym)
            if df is None:
                missing_syms.append(sym)
                continue
            if df.empty:
                invalid_syms.append(sym)
                continue
            if len(df) < int(min_rows_required):
                too_short_syms.append(sym)
                continue
            loaded[sym] = df
            picked.append(sym)
        stats = {
            "pool_size": int(len(ordered)),
            "loaded": int(len(loaded)),
            "missing": int(len(missing_syms)),
            "invalid": int(len(invalid_syms)),
            "too_short": int(len(too_short_syms)),
            "selection_mode": "reused_artifact",
            "requested_symbols": int(len(ordered)),
            "missing_symbols_sample": list(missing_syms[:5]),
            "invalid_symbols_sample": list(invalid_syms[:5]),
            "too_short_symbols_sample": list(too_short_syms[:5]),
            "label": str(label),
        }
        if missing_syms or invalid_syms or too_short_syms:
            raise RuntimeError(f"{label}_fixed_selection_incomplete")
        return picked, loaded, stats

    selection_total_started = time.perf_counter()
    selection_artifact_obj: dict[str, Any] | None = None
    selection_reuse_effective_path = _resolve_selection_artifact_path()
    if selection_reuse_effective_path is not None:
        selection_artifact_obj = _read_json_dict(selection_reuse_effective_path)
        if not isinstance(selection_artifact_obj, dict):
            raise RuntimeError("selection_artifact_invalid")
        art_tt = str(selection_artifact_obj.get("trader_type") or "").strip().lower()
        if art_tt and art_tt != str(tt):
            raise RuntimeError("selection_artifact_trader_type_mismatch")
        selection_mode = "reused_artifact"
        selection_requested_holdout_symbols = [str(s).strip() for s in (selection_artifact_obj.get("holdout_symbols") or []) if str(s).strip()]
        selection_requested_broad_train_symbols = [str(s).strip() for s in (selection_artifact_obj.get("broad_train_symbols") or []) if str(s).strip()]
        selection_requested_fine_symbols = [str(s).strip() for s in (selection_artifact_obj.get("fine_symbols") or []) if str(s).strip()]
        broad_symbols_src = [str(s).strip() for s in (selection_artifact_obj.get("broad_symbols") or []) if str(s).strip()]
        if stock_pool_symbols:
            broad_symbols_src, reuse_broad_diag = _restrict_symbols_to_formal_universe(
                symbols=broad_symbols_src,
                allowed_symbols=stock_pool_symbols,
                label="reused_broad_formal_stock_pool",
            )
            pool_filters["reused_broad_formal_stock_pool"] = dict(reuse_broad_diag)
            selection_requested_holdout_symbols, reuse_holdout_diag = _restrict_symbols_to_formal_universe(
                symbols=selection_requested_holdout_symbols,
                allowed_symbols=stock_pool_symbols,
                label="reused_holdout_formal_stock_pool",
            )
            pool_filters["reused_holdout_formal_stock_pool"] = dict(reuse_holdout_diag)
            selection_requested_broad_train_symbols, reuse_broad_train_diag = _restrict_symbols_to_formal_universe(
                symbols=selection_requested_broad_train_symbols,
                allowed_symbols=stock_pool_symbols,
                label="reused_broad_train_formal_stock_pool",
            )
            pool_filters["reused_broad_train_formal_stock_pool"] = dict(reuse_broad_train_diag)
            selection_requested_fine_symbols, reuse_fine_diag = _restrict_symbols_to_formal_universe(
                symbols=selection_requested_fine_symbols,
                allowed_symbols=stock_pool_symbols,
                label="reused_fine_formal_stock_pool",
            )
            pool_filters["reused_fine_formal_stock_pool"] = dict(reuse_fine_diag)
        if not broad_symbols_src:
            raise RuntimeError("selection_artifact_missing_broad_symbols")
        broad_symbols, broad_map, broad_stats = _load_fixed_symbols_with_data(symbols=broad_symbols_src, label="broad")
    else:
        broad_symbols, broad_map, broad_stats = _pick_symbols_with_data(pool=universe_symbols, max_loaded=max_broad, seed0=seed)
    _record_timing(
        "selection_broad_load",
        selection_total_started,
        selection_mode=str(selection_mode),
        broad_loaded=int(len(broad_map)),
    )
    if not broad_map:
        raise RuntimeError("no_broad_ohlcv_loaded")

    # ── Attach sector features to OHLCV (training-domain; SSOT local-only) ──
    # Note: do this BEFORE building train/holdout splits so all maps share the same enriched DataFrames.
    if enable_sector_features and sector_provider is not None:
        sector_attach_started = time.perf_counter()
        try:
            min_dt = min(df.index.min() for df in broad_map.values() if isinstance(df.index, pd.DatetimeIndex))
            max_dt = max(df.index.max() for df in broad_map.values() if isinstance(df.index, pd.DatetimeIndex))
            start_s = pd.Timestamp(min_dt).strftime("%Y%m%d")
            end_s = pd.Timestamp(max_dt).strftime("%Y%m%d")
            sector_provider.prepare_range(start_date=start_s, end_date=end_s, member_date=end_s)

            member_snapshot_fallback_used = False
            member_snapshot_earliest_anchor_used = False
            member_snapshot_requested_date = ""
            member_snapshot_effective_date = ""
            try:
                diag = sector_provider.diagnostics() if hasattr(sector_provider, "diagnostics") else {}
                diag = diag if isinstance(diag, dict) else {}
                member_snapshot_fallback_used = bool(diag.get("member_snapshot_fallback_used", False))
                member_snapshot_earliest_anchor_used = bool(diag.get("member_snapshot_earliest_anchor_used", False))
                member_snapshot_requested_date = str(diag.get("member_snapshot_requested_date") or "")
                member_snapshot_effective_date = str(diag.get("member_snapshot_effective_date") or "")
            except Exception:
                member_snapshot_fallback_used = False
                member_snapshot_earliest_anchor_used = False
                member_snapshot_requested_date = ""
                member_snapshot_effective_date = ""

            pct_nonnull = 0
            to_nonnull = 0
            heat_nonnull = 0
            breadth_nonnull = 0
            total_rows = 0
            for sym, df in list(broad_map.items()):
                df2 = sector_provider.attach_sector_features_to_stock_df(stock_df=df, con_code=str(sym), member_date=end_s)
                broad_map[sym] = df2
                if not df2.empty:
                    total_rows += int(len(df2))
                    if "sector_pct_change" in df2.columns:
                        pct_nonnull += int(df2["sector_pct_change"].notna().sum())
                    if "sector_turnover_rate" in df2.columns:
                        to_nonnull += int(df2["sector_turnover_rate"].notna().sum())
                    if "sector_heat_strength" in df2.columns:
                        heat_nonnull += int(df2["sector_heat_strength"].notna().sum())
                    if "sector_breadth_ratio" in df2.columns:
                        breadth_nonnull += int(df2["sector_breadth_ratio"].notna().sum())
            meta.setdefault("sector_features", {}).setdefault("coverage", {})
            meta["sector_features"]["coverage"].update(
                {
                    "range_start": start_s,
                    "range_end": end_s,
                    "member_snapshot_date": end_s,
                    "member_snapshot_fallback_used": bool(member_snapshot_fallback_used),
                    "member_snapshot_earliest_anchor_used": bool(member_snapshot_earliest_anchor_used),
                    "member_snapshot_requested_date": str(member_snapshot_requested_date or ""),
                    "member_snapshot_effective_date": str(member_snapshot_effective_date or ""),
                    "member_snapshot_policy": "earliest_anchor_or_fail_open_to_latest_if_missing",
                    "rows_total": int(total_rows),
                    "pct_change_nonnull_ratio": float(pct_nonnull / total_rows) if total_rows > 0 else 0.0,
                    "turnover_rate_nonnull_ratio": float(to_nonnull / total_rows) if total_rows > 0 else 0.0,
                    "sector_heat_strength_nonnull_ratio": float(heat_nonnull / total_rows) if total_rows > 0 else 0.0,
                    "sector_breadth_ratio_nonnull_ratio": float(breadth_nonnull / total_rows) if total_rows > 0 else 0.0,
                }
            )
        except Exception as exc:
            meta.setdefault("sector_features", {}).setdefault("coverage", {})
            meta["sector_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            _record_timing("broad_sector_attach", sector_attach_started, rows=int(sum(len(df) for df in broad_map.values())))

    if enable_cyq_features and cyq_provider is not None:
        cyq_attach_started = time.perf_counter()
        try:
            winner_nonnull = 0
            cost50_nonnull = 0
            band_nonnull = 0
            ratio_nonnull = 0
            total_rows = 0
            for sym, df in list(broad_map.items()):
                df2 = cyq_provider.attach_cyq_features_to_stock_df(stock_df=df, symbol=str(sym))
                broad_map[sym] = df2
                if not df2.empty:
                    total_rows += int(len(df2))
                    if "cyq_winner_rate" in df2.columns:
                        winner_nonnull += int(df2["cyq_winner_rate"].notna().sum())
                    if "cyq_cost_50pct" in df2.columns:
                        cost50_nonnull += int(df2["cyq_cost_50pct"].notna().sum())
                    if "cyq_cost_band_width" in df2.columns:
                        band_nonnull += int(df2["cyq_cost_band_width"].notna().sum())
                    if "cyq_price_to_cost50" in df2.columns:
                        ratio_nonnull += int(df2["cyq_price_to_cost50"].notna().sum())
            meta.setdefault("cyq_features", {}).setdefault("coverage", {})
            meta["cyq_features"]["coverage"].update(
                {
                    "rows_total": int(total_rows),
                    "winner_rate_nonnull_ratio": float(winner_nonnull / total_rows) if total_rows > 0 else 0.0,
                    "cost_50pct_nonnull_ratio": float(cost50_nonnull / total_rows) if total_rows > 0 else 0.0,
                    "cost_band_width_nonnull_ratio": float(band_nonnull / total_rows) if total_rows > 0 else 0.0,
                    "price_to_cost50_nonnull_ratio": float(ratio_nonnull / total_rows) if total_rows > 0 else 0.0,
                }
            )
        except Exception as exc:
            meta.setdefault("cyq_features", {}).setdefault("coverage", {})
            meta["cyq_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            _record_timing("broad_cyq_attach", cyq_attach_started, rows=int(sum(len(df) for df in broad_map.values())))

    market_env_feature_frame: pd.DataFrame | None = None
    if enable_market_env_features and market_env_service is not None and market_env_data_manager is not None:
        broad_market_env_started = time.perf_counter()
        try:
            market_env_preflight = _build_market_env_preflight_summary(
                symbol_map=broad_map,
                index_symbol=str(market_env_index_symbol),
                lookback_days=int(market_env_lookback_days),
            )
            meta.setdefault("market_env_features", {})["preflight"] = dict(market_env_preflight)
            meta["market_env_model_version_id"] = str(market_env_preflight.get("model_version_id") or "")
            meta["market_env_daily_facts_path"] = str(market_env_preflight.get("data_path") or "")
            meta["market_env_daily_facts_trade_date_max"] = str(
                market_env_preflight.get("cache_trade_date_max") or ""
            )
            meta["market_env_feature_profile"] = str(market_env_preflight.get("feature_profile") or "")
            meta["market_env_feature_count"] = int(market_env_preflight.get("feature_count") or 0)
            market_env_feature_frame, frame_diag = _build_market_env_feature_frame_for_symbol_map(
                symbol_map=broad_map,
                data_manager=market_env_data_manager,
                market_env_service=market_env_service,
                index_symbol=str(market_env_index_symbol),
                lookback_days=int(market_env_lookback_days),
            )
            if market_env_feature_frame.empty:
                meta.setdefault("market_env_features", {}).setdefault("coverage", {}).update(dict(frame_diag))
                raise RuntimeError(str(frame_diag.get("reason") or "market_env_feature_frame_empty"))
            broad_map, attach_diag = _attach_market_env_feature_frame_to_symbol_map(
                symbol_map=broad_map,
                market_env_frame=market_env_feature_frame,
                probe_feature_names=list(market_env_probe_feature_names),
            )
            meta.setdefault("market_env_features", {}).setdefault("coverage", {}).update(
                {
                    **dict(frame_diag),
                    **dict(attach_diag),
                }
            )
            meta.setdefault("market_env_probe_features", {}).setdefault("coverage", {}).update(
                {
                    "rows_total": int(attach_diag.get("rows_total") or 0),
                    "probe_nonnull_ratio": float(attach_diag.get("probe_nonnull_ratio") or 0.0),
                }
            )
            preflight_meta = _reconcile_market_env_preflight_effective_state(
                preflight=meta.setdefault("market_env_features", {}).setdefault("preflight", {}),
                frame_diag=dict(frame_diag),
            )
            meta.setdefault("market_env_features", {})["preflight"] = dict(preflight_meta)
            if str(frame_diag.get("cache_source") or "") == "market_env_daily_facts":
                meta["market_env_daily_facts_path"] = str(frame_diag.get("path") or meta.get("market_env_daily_facts_path") or "")
                meta["market_env_daily_facts_trade_date_max"] = str(
                    frame_diag.get("trade_date_max")
                    or frame_diag.get("feature_trade_date_max")
                    or meta.get("market_env_daily_facts_trade_date_max")
                    or ""
                )
        except Exception as exc:
            meta.setdefault("market_env_features", {}).setdefault("coverage", {})
            meta["market_env_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            _record_timing(
                "broad_market_env_attach",
                broad_market_env_started,
                rows=int(sum(len(df) for df in broad_map.values())),
            )

    if enable_stock_behavior_features and stock_behavior_provider is not None:
        broad_stock_behavior_started = time.perf_counter()
        try:
            amplitude_nonnull = 0
            spike_nonnull = 0
            skew_nonnull = 0
            crash_nonnull = 0
            gap_nonnull = 0
            total_rows = 0
            for sym, df in list(broad_map.items()):
                df2 = stock_behavior_provider.attach_stock_behavior_features_to_stock_df(
                    stock_df=df,
                    symbol=str(sym),
                )
                broad_map[sym] = df2
                if not df2.empty:
                    total_rows += int(len(df2))
                    if "amplitude_mean_20d" in df2.columns:
                        amplitude_nonnull += int(df2["amplitude_mean_20d"].notna().sum())
                    if "turnover_spike_freq_20d" in df2.columns:
                        spike_nonnull += int(df2["turnover_spike_freq_20d"].notna().sum())
                    if "return_skew_20d" in df2.columns:
                        skew_nonnull += int(df2["return_skew_20d"].notna().sum())
                    if "crash_tail_ratio_20d" in df2.columns:
                        crash_nonnull += int(df2["crash_tail_ratio_20d"].notna().sum())
                    if "gap_up_freq_20d" in df2.columns:
                        gap_nonnull += int(df2["gap_up_freq_20d"].notna().sum())
            meta.setdefault("stock_behavior_features", {}).setdefault("coverage", {}).update(
                {
                    "rows_total": int(total_rows),
                    "amplitude_mean_20d_nonnull_ratio": float(amplitude_nonnull / total_rows) if total_rows > 0 else 0.0,
                    "turnover_spike_freq_20d_nonnull_ratio": float(spike_nonnull / total_rows) if total_rows > 0 else 0.0,
                    "return_skew_20d_nonnull_ratio": float(skew_nonnull / total_rows) if total_rows > 0 else 0.0,
                    "crash_tail_ratio_20d_nonnull_ratio": float(crash_nonnull / total_rows) if total_rows > 0 else 0.0,
                    "gap_up_freq_20d_nonnull_ratio": float(gap_nonnull / total_rows) if total_rows > 0 else 0.0,
                }
            )
        except Exception as exc:
            meta.setdefault("stock_behavior_features", {}).setdefault("coverage", {})
            meta["stock_behavior_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            _record_timing(
                "broad_stock_behavior_attach",
                broad_stock_behavior_started,
                rows=int(sum(len(df) for df in broad_map.values())),
            )

    if selection_mode == "reused_artifact":
        holdout_symbols = list(selection_requested_holdout_symbols)
        broad_train_symbols = list(selection_requested_broad_train_symbols)
        if holdout_symbols and any(sym not in broad_map for sym in holdout_symbols):
            raise RuntimeError("selection_artifact_holdout_symbols_missing")
        if broad_train_symbols and any(sym not in broad_map for sym in broad_train_symbols):
            raise RuntimeError("selection_artifact_broad_train_symbols_missing")
        holdout_map = {s: broad_map[s] for s in holdout_symbols if s in broad_map}
        broad_train_map = {s: broad_map[s] for s in broad_train_symbols if s in broad_map}
        if not broad_train_map:
            broad_train_symbols = [s for s in broad_symbols if s not in set(holdout_symbols)]
            broad_train_map = {s: broad_map[s] for s in broad_train_symbols if s in broad_map}
        if not broad_train_map:
            broad_train_symbols = list(broad_symbols)
            broad_train_map = dict(broad_map)
        if selection_requested_fine_symbols:
            fine_load_started = time.perf_counter()
            fine_symbols, fine_map, fine_stats = _load_fixed_symbols_with_data(symbols=selection_requested_fine_symbols, label="fine")
            _record_timing("fine_load", fine_load_started, selection_mode=str(selection_mode), fine_loaded=int(len(fine_map)))
        else:
            fine_fallback_reason = "selection_artifact_missing_fine_symbols_fallback_to_broad"
            fine_symbols = list(broad_symbols)
            fine_map = dict(broad_map)
            fine_stats = dict(broad_stats)
    else:
        split_result = _split_broad_symbols_for_training(
            broad_symbols=list(broad_symbols),
            broad_map=dict(broad_map),
            seed=int(seed),
            holdout_ratio=_BROAD_HOLDOUT_RATIO,
        )
        holdout_symbols = list(split_result.get("holdout_symbols") or [])
        holdout_map = dict(split_result.get("holdout_map") or {})
        broad_train_symbols = list(split_result.get("broad_train_symbols") or [])
        broad_train_map = dict(split_result.get("broad_train_map") or {})

        if candidate_symbols_full:
            fine_load_started = time.perf_counter()
            fine_symbols, fine_map, fine_stats = _pick_symbols_with_data(
                pool=candidate_symbols_full,
                max_loaded=max_fine,
                seed0=seed + 1,
                preserve_candidate_order=bool(fine_selection_policy.get("preserve_candidate_order")),
                ordered_prefix_target=int(fine_selection_policy.get("ordered_prefix_target") or 0),
                backfill_shuffle=bool(fine_selection_policy.get("backfill_shuffle", True)),
            )
            _record_timing("fine_load", fine_load_started, selection_mode=str(selection_mode), fine_loaded=int(len(fine_map)))
        else:
            fine_symbols, fine_map, fine_stats = ([], {}, {"pool_size": 0, "scanned": 0, "loaded": 0})
            fine_fallback_reason = "candidate_pool_missing_or_empty"

        if not fine_map:
            fine_fallback_reason = fine_fallback_reason or "no_fine_ohlcv_loaded_fallback_to_broad"
            fine_symbols = list(broad_symbols)
            fine_map = dict(broad_map)
            fine_stats = dict(broad_stats)

    if selection_mode != "reused_artifact" and enable_sector_features and sector_provider is not None and fine_map:
        fine_sector_started = time.perf_counter()
        try:
            end_s = str(as_of_date or "").replace("-", "")
            if not (len(end_s) == 8 and end_s.isdigit()):
                end_s = str(meta.get("sector_features", {}).get("coverage", {}).get("range_end") or "")
            if not (len(end_s) == 8 and end_s.isdigit()):
                end_s = pd.Timestamp(max(df.index.max() for df in fine_map.values())).strftime("%Y%m%d")
            for sym, df in list(fine_map.items()):
                fine_map[sym] = sector_provider.attach_sector_features_to_stock_df(stock_df=df, con_code=str(sym), member_date=end_s)
        except Exception:
            pass
        finally:
            _record_timing("fine_sector_attach", fine_sector_started, selection_mode=str(selection_mode), rows=int(sum(len(df) for df in fine_map.values())))
    elif selection_mode == "reused_artifact" and enable_sector_features and sector_provider is not None and fine_map:
        fine_sector_started = time.perf_counter()
        try:
            end_s = str(as_of_date or "").replace("-", "")
            if not (len(end_s) == 8 and end_s.isdigit()):
                end_s = str(meta.get("sector_features", {}).get("coverage", {}).get("range_end") or "")
            if not (len(end_s) == 8 and end_s.isdigit()):
                end_s = pd.Timestamp(max(df.index.max() for df in fine_map.values())).strftime("%Y%m%d")
            for sym, df in list(fine_map.items()):
                fine_map[sym] = sector_provider.attach_sector_features_to_stock_df(stock_df=df, con_code=str(sym), member_date=end_s)
        except Exception:
            pass
        finally:
            _record_timing("fine_sector_attach", fine_sector_started, selection_mode=str(selection_mode), rows=int(sum(len(df) for df in fine_map.values())))

    if selection_mode != "reused_artifact" and enable_cyq_features and cyq_provider is not None and fine_map:
        fine_cyq_started = time.perf_counter()
        try:
            for sym, df in list(fine_map.items()):
                fine_map[sym] = cyq_provider.attach_cyq_features_to_stock_df(stock_df=df, symbol=str(sym))
        except Exception:
            pass
        finally:
            _record_timing("fine_cyq_attach", fine_cyq_started, selection_mode=str(selection_mode), rows=int(sum(len(df) for df in fine_map.values())))
    elif selection_mode == "reused_artifact" and enable_cyq_features and cyq_provider is not None and fine_map:
        fine_cyq_started = time.perf_counter()
        try:
            for sym, df in list(fine_map.items()):
                fine_map[sym] = cyq_provider.attach_cyq_features_to_stock_df(stock_df=df, symbol=str(sym))
        except Exception:
            pass
        finally:
            _record_timing("fine_cyq_attach", fine_cyq_started, selection_mode=str(selection_mode), rows=int(sum(len(df) for df in fine_map.values())))

    if enable_market_env_features and market_env_service is not None and market_env_data_manager is not None and fine_map:
        fine_market_env_started = time.perf_counter()
        try:
            fine_frame = market_env_feature_frame
            fine_frame_diag: dict[str, Any] = {"reused_broad_frame": False}
            valid_fine_frames = [
                df for df in fine_map.values() if isinstance(df, pd.DataFrame) and not df.empty
            ]
            fine_min_dt = (
                min(pd.Timestamp(df.index.min()).normalize() for df in valid_fine_frames if isinstance(df.index, pd.DatetimeIndex))
                if valid_fine_frames
                else None
            )
            fine_max_dt = (
                max(pd.Timestamp(df.index.max()).normalize() for df in valid_fine_frames if isinstance(df.index, pd.DatetimeIndex))
                if valid_fine_frames
                else None
            )
            if (
                fine_frame is not None
                and not fine_frame.empty
                and fine_min_dt is not None
                and fine_max_dt is not None
                and pd.Timestamp(fine_frame.index.min()).normalize() <= fine_min_dt
                and pd.Timestamp(fine_frame.index.max()).normalize() >= fine_max_dt
            ):
                fine_frame_diag["reused_broad_frame"] = True
            else:
                fine_frame, fine_frame_diag = _build_market_env_feature_frame_for_symbol_map(
                    symbol_map=fine_map,
                    data_manager=market_env_data_manager,
                    market_env_service=market_env_service,
                    index_symbol=str(market_env_index_symbol),
                    lookback_days=int(market_env_lookback_days),
                )
            if fine_frame is None or fine_frame.empty:
                raise RuntimeError(str(fine_frame_diag.get("reason") or "fine_market_env_feature_frame_empty"))
            fine_map, fine_attach_diag = _attach_market_env_feature_frame_to_symbol_map(
                symbol_map=fine_map,
                market_env_frame=fine_frame,
                probe_feature_names=list(market_env_probe_feature_names),
            )
            meta.setdefault("market_env_features", {}).setdefault("coverage", {}).update(
                {
                    "fine_reused_broad_frame": bool(fine_frame_diag.get("reused_broad_frame", False)),
                    "fine_rows_total": int(fine_attach_diag.get("rows_total") or 0),
                    "fine_confidence_nonnull_ratio": float(fine_attach_diag.get("confidence_nonnull_ratio") or 0.0),
                }
            )
            meta.setdefault("market_env_probe_features", {}).setdefault("coverage", {}).update(
                {
                    "fine_rows_total": int(fine_attach_diag.get("rows_total") or 0),
                    "fine_probe_nonnull_ratio": float(fine_attach_diag.get("probe_nonnull_ratio") or 0.0),
                }
            )
        except Exception as exc:
            meta.setdefault("market_env_features", {}).setdefault("coverage", {})
            meta["market_env_features"]["coverage"]["fine_attach_error"] = str(exc)
        finally:
            _record_timing(
                "fine_market_env_attach",
                fine_market_env_started,
                selection_mode=str(selection_mode),
                rows=int(sum(len(df) for df in fine_map.values())),
            )

    if enable_stock_behavior_features and stock_behavior_provider is not None and fine_map:
        fine_stock_behavior_started = time.perf_counter()
        try:
            for sym, df in list(fine_map.items()):
                fine_map[sym] = stock_behavior_provider.attach_stock_behavior_features_to_stock_df(
                    stock_df=df,
                    symbol=str(sym),
                )
        except Exception as exc:
            meta.setdefault("stock_behavior_features", {}).setdefault("coverage", {})
            meta["stock_behavior_features"]["coverage"]["fine_attach_error"] = str(exc)
        finally:
            _record_timing(
                "fine_stock_behavior_attach",
                fine_stock_behavior_started,
                selection_mode=str(selection_mode),
                rows=int(sum(len(df) for df in fine_map.values())),
            )

    observation_preflight = None
    if enable_sector_features or enable_cyq_features:
        preflight_started = time.perf_counter()
        try:
            from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

            obs_symbols = sorted(set([str(s) for s in list(broad_symbols) + list(fine_symbols) if str(s).strip()]))
            observation_preflight = run_d1_observation_preflight(
                symbols=obs_symbols,
                as_of_date=str(as_of_date),
                write_report=True,
            )
            meta["observation_preflight"] = dict(observation_preflight)
            if str(observation_preflight.get("status") or "").strip().lower() != "success":
                raise RuntimeError(
                    "d1_observation_preflight_blocked:"
                    f"{observation_preflight.get('reason') or 'unknown'}"
                )
            meta["latest_complete_trade_date"] = str(observation_preflight.get("latest_complete_trade_date") or "")
        except Exception as exc:
            if not isinstance(meta.get("observation_preflight"), dict):
                meta["observation_preflight"] = {
                    "status": "blocked",
                    "reason": f"preflight_error:{exc}",
                    "facts_only": True,
                }
            raise
        finally:
            _record_timing("observation_preflight", preflight_started, selection_mode=str(selection_mode))
    _record_timing(
        "selection_and_data_prep_total",
        selection_total_started,
        selection_mode=str(selection_mode),
        broad_count=int(len(broad_symbols)),
        fine_count=int(len(fine_symbols)),
    )

    selection_artifact_path = run_dir / "selection_symbols.json"
    selection_artifact_payload = {
        "schema_version": 1,
        "run_id": run_id,
        "trader_type": tt,
        "as_of_date": as_of_date,
        "seed": int(seed),
        "selection_mode": selection_mode,
        "selection_reuse_run_id": selection_reuse_run_id or None,
        "selection_reuse_artifact_path": (str(selection_reuse_effective_path.as_posix()) if selection_reuse_effective_path is not None else None),
        "fine_selection_policy": dict(fine_selection_policy),
        "holdout_ratio": float(_BROAD_HOLDOUT_RATIO),
        "holdout_strategy": _BROAD_HOLDOUT_STRATEGY,
        "broad_symbols": list(broad_symbols),
        "broad_train_symbols": list(broad_train_symbols),
        "holdout_symbols": list(holdout_symbols),
        "fine_symbols": list(fine_symbols),
    }
    selection_artifact_path.write_text(json.dumps(selection_artifact_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    meta["selection_artifact_path"] = str(selection_artifact_path.as_posix())
    meta["selection_control"] = {
        "mode": selection_mode,
        "selection_reuse_run_id": selection_reuse_run_id or None,
        "selection_reuse_artifact_path": (str(selection_reuse_effective_path.as_posix()) if selection_reuse_effective_path is not None else None),
        "fine_selection_policy": dict(fine_selection_policy),
    }

    selection_fact = {
        "data_root": str(data_root.as_posix()),
        "data_layout": "raw/stock/stock_daily/symbol/*_stock_daily.csv (trade_date)",
        "enable_fundamental": bool(enable_fundamental),
        "enable_sector_features": bool(enable_sector_features),
        "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
        "enable_cyq_features": bool(enable_cyq_features),
        "enable_market_env_features": bool(enable_market_env_features),
        "enable_market_env_probe_features": bool(enable_market_env_probe_features),
        "enable_stock_behavior_features": bool(enable_stock_behavior_features),
        "universe_source": universe_source,
        "universe_symbol_count": int(len(universe_symbols)),
        "candidate_symbol_count": int(len(candidate_symbols_full)),
        "broad_symbol_count": int(len(broad_symbols)),
        "broad_train_count": int(len(broad_train_map)),
        "holdout_count": int(len(holdout_map)),
        "holdout_ratio": float(_BROAD_HOLDOUT_RATIO),
        "holdout_strategy": _BROAD_HOLDOUT_STRATEGY,
        "fine_symbol_count": int(len(fine_symbols)),
        "broad_symbols_hash": _hash_symbols(broad_symbols),
        "fine_symbols_hash": _hash_symbols(fine_symbols),
        "broad_data_stats": broad_stats,
        "fine_data_stats": fine_stats,
        "candidate_snapshot_path": str(candidate_snapshot_facts.get("candidate_snapshot_path") or ""),
        "candidate_snapshot_name": str(candidate_snapshot_facts.get("candidate_snapshot_name") or ""),
        "candidate_snapshot_as_of_date": str(candidate_snapshot_facts.get("candidate_snapshot_as_of_date") or ""),
        "candidate_snapshot_requested_traders": list(
            candidate_snapshot_facts.get("candidate_snapshot_requested_traders") or []
        ),
        "candidate_snapshot_trader_counts": dict(
            candidate_snapshot_facts.get("candidate_snapshot_trader_counts") or {}
        ),
        "candidate_snapshot_history_suffix": str(
            candidate_snapshot_facts.get("candidate_snapshot_history_suffix") or ""
        ),
        "candidate_snapshot_is_partial": bool(
            candidate_snapshot_facts.get("candidate_snapshot_is_partial")
        ),
        "candidate_generation_version_id": str(
            candidate_snapshot_facts.get("candidate_generation_version_id") or ""
        ),
        "fine_fallback_reason": fine_fallback_reason,
        "selection_mode": selection_mode,
        "selection_reuse_run_id": selection_reuse_run_id or None,
        "selection_artifact_path": str(selection_artifact_path.as_posix()),
        "fine_selection_policy": dict(fine_selection_policy),
        "sampling": {
            "seed": int(seed),
            "max_broad_symbols": int(max_broad),
            "max_fine_symbols": int(max_fine),
        },
    }
    try:
        from zservices.training.stock_selection_quality_service import load_latest_trader_quality_manifest_summary

        meta["upstream_candidate_quality_summary"] = load_latest_trader_quality_manifest_summary(
            runtime_dir=runtime_dir,
            trader_type=str(tt),
            as_of_date=str(as_of_date or ""),
        )
    except Exception as exc:
        meta["upstream_candidate_quality_summary"] = {
            "status": "error",
            "trader_type": str(tt),
            "source_path": str((Path(runtime_dir) / "stock_selection_quality_last.json").as_posix()),
            "error": str(exc),
        }
    curriculum_plan = _build_curriculum_window_plan(
        meta=meta,
        window_days=int(window),
        min_rows_required=int(min_rows_required),
    )
    broad_train_map_effective, broad_curriculum_stats = _clip_symbol_map_to_recent_window(
        broad_train_map,
        keep_days=int(curriculum_plan.get("long_cycle_window_days") or window),
        min_rows_required=int(min_rows_required),
    )
    fine_map_effective, fine_curriculum_stats = _clip_symbol_map_to_recent_window(
        fine_map,
        keep_days=int(curriculum_plan.get("recent_adaptation_window_days") or window),
        min_rows_required=int(min_rows_required),
    )
    holdout_map_effective, holdout_curriculum_stats = _clip_symbol_map_to_recent_window(
        holdout_map if holdout_map else fine_map_effective,
        keep_days=int(curriculum_plan.get("current_market_window_days") or window),
        min_rows_required=int(min_rows_required),
    )
    if not fine_map_effective:
        fine_map_effective = dict(fine_map)
    if not broad_train_map_effective:
        broad_train_map_effective = dict(broad_train_map)
    if not holdout_map_effective:
        holdout_map_effective = dict(holdout_map if holdout_map else fine_map_effective)
    curriculum_plan["effective_stats"] = {
        "broad": dict(broad_curriculum_stats),
        "fine": dict(fine_curriculum_stats),
        "eval": dict(holdout_curriculum_stats),
    }
    meta["curriculum_window_plan"] = dict(curriculum_plan)
    observation_contract = _build_runtime_observation_contract(
        enable_fundamental=bool(enable_fundamental),
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(seat_target_position_buckets_eff),
    )
    meta["observation_contract"] = dict(observation_contract)
    meta["observation_schema_version"] = str(observation_contract.get("schema_version") or "")
    meta["feature_set_id"] = str(observation_contract.get("feature_set_id") or "")
    meta["observation_builder_id"] = str(observation_contract.get("observation_builder_id") or _OBS_BUILDER_ID)
    meta["env_family_effective"] = str(observation_contract.get("env_family") or env_family)
    meta["seat_symbol_count_effective"] = int(observation_contract.get("seat_symbol_count") or seat_symbol_count)
    meta["seat_target_position_buckets_effective"] = list(observation_contract.get("seat_target_position_buckets") or [])
    meta["seat_target_bucket_count_effective"] = int(observation_contract.get("seat_target_bucket_count") or 0)
    meta["observation_runtime_consistency"] = {
        "status": "pending",
        "failure_reason": None,
        "entries": [],
    }
    action_space_identity = _build_action_space_identity(
        env_family=str(observation_contract.get("env_family") or env_family),
        action_space_family=str(action_space_family),
        target_position_buckets=list(observation_contract.get("seat_target_position_buckets") or []),
    )
    meta["action_space_family"] = str(action_space_identity.get("family") or "")
    meta["action_space_version"] = str(action_space_identity.get("version") or "")
    meta["action_space_projection_mode"] = str(action_space_identity.get("projection_mode") or "")

    manifest = TraderRLTrainingRunManifest(
        run_id=run_id,
        created_at_utc=started_at,
        finished_at_utc=None,
        status="running",
        trader_type=tt,
        as_of_date=as_of_date,
        window_days=int(window),
        seed=int(seed),
        git_commit=git_commit,
        trigger_source=trigger,
        stages={},
        selection=selection_fact,
        strategy_registry_snapshot=strategy_snapshot,
        metrics={},
        error=None,
        metadata=meta,
        warm_start={
            "enabled": False,
            "source": "none",
            "disabled_reason": "not_evaluated_yet",
        },
    )
    (run_dir / "manifest.json").write_text(
        json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    history_path = runtime_dir / "training_history.json"
    env1: Any | None = None
    env2: Any | None = None

    try:
        algo_cls, algo_cfg = _select_algo(tt, meta=meta)
        compare_cfg = _resolve_compare_config(meta)
        compatibility_signature = _build_model_compatibility_signature(
            trader_type=tt,
            observation_contract=observation_contract,
            action_space_identity=action_space_identity,
            algo_cls=algo_cls,
            policy_arch="MlpPolicy",
        )
        meta["policy_arch"] = "MlpPolicy"
        meta["model_compatibility_signature"] = dict(compatibility_signature)
        store = ModelArtifactStore()
        disable_incumbent_resolution = bool(meta.get("disable_incumbent_resolution", False))
        if bool(disable_incumbent_resolution):
            incumbent_candidate, incumbent_source = (None, "disabled_by_metadata")
        else:
            incumbent_candidate, incumbent_source = _resolve_incumbent_candidate(
                store=store,
                runtime_dir=runtime_dir,
                trader_type=tt,
                required_signature=compatibility_signature,
                compare_cfg=compare_cfg,
            )
        forced_continue_candidate, forced_continue_source = _resolve_forced_continue_candidate(
            meta=meta,
            required_signature=compatibility_signature,
        )
        if isinstance(forced_continue_candidate, dict):
            incumbent_candidate = dict(forced_continue_candidate)
            incumbent_source = str(forced_continue_source or "forced_continue_artifact")
        optimization_context = _resolve_optimization_context(
            meta=meta,
            trader_type=tt,
            as_of_date=as_of_date,
            incumbent_candidate=incumbent_candidate,
            incumbent_source=incumbent_source,
        )
        meta["optimization_context"] = dict(optimization_context)
        meta["optimization_lane"] = str(optimization_context.get("optimization_lane") or "baseline")
        meta["optimization_pack_id"] = str(optimization_context.get("optimization_pack_id") or "")
        meta["compare_baseline_run_id"] = str(optimization_context.get("compare_baseline_run_id") or "")
        meta["compare_baseline_artifact_id"] = str(optimization_context.get("compare_baseline_artifact_id") or "")
        meta["compare_baseline_manifest_path"] = str(optimization_context.get("compare_baseline_manifest_path") or "")
        meta["compare_baseline_source"] = str(optimization_context.get("compare_baseline_source") or "none")
        meta["optimization_summary_line"] = str(optimization_context.get("optimization_summary_line") or "")
        meta["selection_reuse_run_id"] = optimization_context.get("selection_reuse_run_id")
        meta["selection_reuse_required"] = bool(optimization_context.get("selection_reuse_required"))
        meta["selection_reuse_summary_line"] = str(optimization_context.get("selection_reuse_summary_line") or "")
        incumbent_artifact_id_before_run = (
            str((incumbent_candidate or {}).get("artifact_id") or "").strip() if isinstance(incumbent_candidate, dict) else ""
        )
        disable_incumbent_continue = bool(meta.get("disable_incumbent_continue", False))
        registry_write_enabled = bool(meta.get("registry_write_enabled", True))
        shadow_reset_policy = _resolve_shadow_reset_policy(
            history_path=history_path,
            trader_type=tt,
            incumbent_candidate=incumbent_candidate,
            current_fine_symbols=list(fine_symbols),
            meta=meta,
        )
        continue_lr_scale = max(0.01, _safe_float(meta.get("continue_lr_scale"), 0.2))
        continue_stage1_scale = max(0.0, _safe_float(meta.get("continue_stage1_scale"), 0.3))
        continue_stage2_scale = max(0.0, _safe_float(meta.get("continue_stage2_scale"), 1.0))
        cold_start_stage1_steps = max(1, _safe_int(meta.get("cold_start_stage1_timesteps"), int(stage1_steps)))
        cold_start_stage2_steps = max(1, _safe_int(meta.get("cold_start_stage2_timesteps"), int(stage2_steps)))
        shadow_reset_stage1_steps = max(
            1,
            _safe_int(
                meta.get("shadow_reset_stage1_timesteps"),
                max(int(stage1_steps), int(round(float(stage1_steps) * 1.5))),
            ),
        )
        shadow_reset_stage2_steps = max(
            1,
            _safe_int(
                meta.get("shadow_reset_stage2_timesteps"),
                max(int(stage2_steps), int(round(float(stage2_steps) * 1.5))),
            ),
        )
        stage1_steps_requested = int(stage1_steps)
        stage2_steps_requested = int(stage2_steps)
        training_mode = "scratch"
        parent_artifact_id: str | None = None
        parent_trader_type: str | None = None
        self_bootstrap: dict[str, Any] = {
            "enabled": False,
            "source": "none",
            "candidate_source": str(incumbent_source),
            "candidate_found": bool(incumbent_artifact_id_before_run),
            "continue_lr_scale": float(continue_lr_scale),
            "continue_stage1_scale": float(continue_stage1_scale),
            "continue_stage2_scale": float(continue_stage2_scale),
        }
        stable_shadow_reset_guard = {
            "applicable": bool(str(tt) == "stable" and bool(incumbent_artifact_id_before_run)),
            "explicit_opt_in": bool(meta.get("allow_stable_shadow_reset", False)),
            "blocked": False,
            "reason": "",
            "shadow_reset_reasons": list(shadow_reset_policy.get("reasons") or []),
        }
        algo_cfg_effective = dict(algo_cfg)
        if bool(shadow_reset_policy.get("triggered")):
            if bool(stable_shadow_reset_guard.get("applicable")) and not bool(
                stable_shadow_reset_guard.get("explicit_opt_in")
            ):
                stable_shadow_reset_guard["blocked"] = True
                stable_shadow_reset_guard["reason"] = "stable_shadow_reset_requires_explicit_opt_in"
                self_bootstrap["disabled_reason"] = "stable_shadow_reset_requires_explicit_opt_in"
                meta["stable_shadow_reset_guard"] = dict(stable_shadow_reset_guard)
                manifest.metadata = dict(meta)
                raise RuntimeError(
                    "stable_shadow_reset_requires_explicit_opt_in:"
                    " stable has compatible incumbent; "
                    "set allow_stable_shadow_reset=true only for explicit diagnostic runs"
                )
            training_mode = "shadow_reset_candidate"
            stage1_steps = int(shadow_reset_stage1_steps)
            stage2_steps = int(shadow_reset_stage2_steps)
            self_bootstrap["disabled_reason"] = "shadow_reset_candidate_forced_scratch"
            self_bootstrap["shadow_reset_reasons"] = list(shadow_reset_policy.get("reasons") or [])
        elif incumbent_artifact_id_before_run:
            if bool(disable_incumbent_continue):
                training_mode = "scratch_no_continue"
                stage1_steps = int(cold_start_stage1_steps)
                stage2_steps = int(cold_start_stage2_steps)
                self_bootstrap["disabled_reason"] = "incumbent_continue_disabled"
                self_bootstrap["candidate_source"] = str(incumbent_source)
            else:
                training_mode = "self_bootstrap_continue"
                parent_artifact_id = str(incumbent_artifact_id_before_run)
                parent_trader_type = str(((incumbent_candidate or {}).get("signature") or {}).get("trader_type") or tt)
                base_lr = float(algo_cfg_effective.get("learning_rate") or _default_algo_learning_rate(algo_cls))
                algo_cfg_effective["learning_rate"] = float(base_lr * continue_lr_scale)
                stage1_steps = max(1, int(round(float(stage1_steps_requested) * float(continue_stage1_scale))))
                stage2_steps = max(1, int(round(float(stage2_steps_requested) * float(continue_stage2_scale))))
                self_bootstrap["enabled"] = True
                self_bootstrap["source"] = "incumbent_registry_or_best_eligible"
                self_bootstrap["parent_artifact_id"] = str(parent_artifact_id)
                self_bootstrap["incumbent_compare_score"] = float((incumbent_candidate or {}).get("compare_score") or 0.0)
        else:
            stage1_steps = int(cold_start_stage1_steps)
            stage2_steps = int(cold_start_stage2_steps)
            self_bootstrap["disabled_reason"] = "no_compatible_incumbent"

        meta["training_mode"] = str(training_mode)
        meta["parent_artifact_id"] = str(parent_artifact_id or "")
        meta["parent_trader_type"] = str(parent_trader_type or "")
        meta["incumbent_artifact_id_before_run"] = str(incumbent_artifact_id_before_run or "")
        meta["incumbent_candidate_source"] = str(incumbent_source)
        meta["continue_lr_scale"] = float(continue_lr_scale)
        meta["continue_stage1_scale"] = float(continue_stage1_scale)
        meta["continue_stage2_scale"] = float(continue_stage2_scale)
        meta["shadow_reset_stage1_timesteps_effective"] = int(shadow_reset_stage1_steps)
        meta["shadow_reset_stage2_timesteps_effective"] = int(shadow_reset_stage2_steps)
        meta["stage1_timesteps_requested"] = int(stage1_steps_requested)
        meta["stage2_timesteps_requested"] = int(stage2_steps_requested)
        meta["stage1_timesteps_effective"] = int(stage1_steps)
        meta["stage2_timesteps_effective"] = int(stage2_steps)
        meta["cold_start_stage1_timesteps_effective"] = int(cold_start_stage1_steps)
        meta["cold_start_stage2_timesteps_effective"] = int(cold_start_stage2_steps)
        meta["compare_config_effective"] = dict(_build_compare_formula_payload(compare_cfg))
        meta["stable_shadow_reset_guard"] = dict(stable_shadow_reset_guard)
        meta["self_bootstrap"] = dict(self_bootstrap)
        meta["shadow_reset_policy"] = dict(shadow_reset_policy)
        meta["disable_incumbent_continue"] = bool(disable_incumbent_continue)
        meta["disable_incumbent_resolution"] = bool(disable_incumbent_resolution)
        meta["registry_write_enabled"] = bool(registry_write_enabled)
        meta["training_budget_effective"] = {
            "training_mode": str(training_mode),
            "scratch": {
                "stage1_timesteps": int(cold_start_stage1_steps),
                "stage2_timesteps": int(cold_start_stage2_steps),
            },
            "self_bootstrap_continue": {
                "stage1_scale": float(continue_stage1_scale),
                "stage2_scale": float(continue_stage2_scale),
                "continue_lr_scale": float(continue_lr_scale),
            },
            "shadow_reset_candidate": {
                "stage1_timesteps": int(shadow_reset_stage1_steps),
                "stage2_timesteps": int(shadow_reset_stage2_steps),
            },
        }
        meta["algo_cfg_effective"] = dict(algo_cfg_effective)
        manifest.metadata = dict(meta)
        (run_dir / "manifest.json").write_text(
            json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        overall_total = int(stage1_steps) + int(stage2_steps)
        _best_effort_write_progress(
            {
                "status": "running",
                "stage": "init",
                "updated_at_utc": _utc_now_iso(),
                "training_mode": str(training_mode),
                "overall": {
                    "timesteps_total": int(overall_total),
                    "timesteps_done": 0,
                    "percent": 0.0,
                },
                "stages": {
                    "stage1": {"timesteps_total": int(stage1_steps), "timesteps_done": 0},
                    "stage2": {"timesteps_total": int(stage2_steps), "timesteps_done": 0},
                    "eval": {"episodes_total": int(eval_episodes), "episodes_done": 0},
                },
            }
        )
        risk_params_override: dict[str, Any] = {"buy_step_ratio": 0.15}
        if tt == "stable":
            risk_params_override["buy_step_ratio"] = 0.10
        elif tt == "opportunistic":
            risk_params_override["buy_step_ratio"] = 0.16
        elif tt == "trend":
            risk_params_override["buy_step_ratio"] = 0.15
        elif tt == "explorer":
            risk_params_override["buy_step_ratio"] = 0.18
        trader_style_profile = _build_trader_style_profile(
            trader_type=tt,
            algo_cls=algo_cls,
            algo_cfg_effective=algo_cfg_effective,
            turnover_penalty_coef=float(turnover_penalty_coef_eff),
            continue_stage1_scale=float(continue_stage1_scale),
            continue_stage2_scale=float(continue_stage2_scale),
            buy_step_ratio=float(risk_params_override.get("buy_step_ratio") or 0.15),
            fine_selection_policy=dict(fine_selection_policy),
        )
        meta["trader_style_profile"] = dict(trader_style_profile)
        manifest.metadata = dict(meta)
        (run_dir / "manifest.json").write_text(
            json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        env1_build_started = time.perf_counter()
        env1 = _build_learning_env(
            vector_env_config=vector_env_config,
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            action_space_family=str(action_space_family),
            symbol_to_df=broad_train_map_effective,
            window_size=window_size,
            initial_balance=initial_balance,
            trader_id=f"{tt}_rl_trainer",
            seed=seed,
            risk_params_override=risk_params_override,
            disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
            enable_fundamental=enable_fundamental,
            enable_sector_features=bool(enable_sector_features),
            enable_cyq_features=bool(enable_cyq_features),
            enable_market_env_features=bool(enable_market_env_features),
            enable_market_env_probe_features=bool(enable_market_env_probe_features),
            enable_stock_behavior_features=bool(enable_stock_behavior_features),
            fundamental_analyzer=fundamental_analyzer,
            fundamental_config=fundamental_config,
            reward_mode=reward_mode_eff,
            turnover_penalty_coef=float(turnover_penalty_coef_eff),
            invalid_action_penalty=float(invalid_action_penalty_eff),
            risk_pressure_reward_scale=float(risk_pressure_reward_scale_eff),
            preferred_holding_count_min=preferred_holding_count_min_eff,
            preferred_holding_count_max=preferred_holding_count_max_eff,
            holding_count_penalty_coef=float(holding_count_penalty_coef_eff),
            target_position_buckets=list(seat_target_position_buckets_eff),
            state_standardization_mode=state_std_eff,
        )
        _record_vector_env_stage(
            "stage1",
            build_sec=float(max(0.0, time.perf_counter() - env1_build_started)),
            env_obj=env1,
        )
        env1_consistency = _assert_env_matches_observation_contract(
            stage="stage1_train_env",
            observation_contract=observation_contract,
            env=env1,
        )
        env1_action_consistency = _assert_env_matches_action_space_identity(
            stage="stage1_train_env",
            action_space_identity=action_space_identity,
            env=env1,
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            seat_target_position_buckets=list(seat_target_position_buckets_eff),
        )
        observation_runtime_consistency = meta.setdefault(
            "observation_runtime_consistency",
            {"status": "pending", "failure_reason": None, "entries": []},
        )
        observation_runtime_consistency.setdefault("entries", []).append(dict(env1_consistency))
        observation_runtime_consistency["status"] = "ok"
        vector_env_consistency = meta.setdefault(
            "vector_env_consistency",
            {
                "observation_contract_check_passed": True,
                "action_space_contract_check_passed": True,
                "env_family": str(_normalize_env_family_id(env_family)),
                "action_space_family": str(action_space_family),
                "diagnostic_notes": [],
            },
        )
        vector_env_consistency["observation_contract_check_passed"] = bool(
            vector_env_consistency.get("observation_contract_check_passed", True)
        ) and str(env1_consistency.get("status") or "") == "ok"
        vector_env_consistency["action_space_contract_check_passed"] = bool(
            vector_env_consistency.get("action_space_contract_check_passed", True)
        ) and str(env1_action_consistency.get("status") or "") == "ok"
        _append_vector_env_note(
            f"stage1_env={type(env1).__name__}:num_envs={int(getattr(env1, 'num_envs', 1) or 1)}"
        )
        model: BaseAlgorithm | None = None

        warm_start: dict[str, Any] = {
            "enabled": False,
            "source": "none",
            "disabled_reason": "removed_from_mainline",
            "obs_builder_id": _OBS_BUILDER_ID,
        }
        warm_start_started = time.perf_counter()
        if training_mode == "self_bootstrap_continue" and parent_artifact_id:
            try:
                incumbent_model = store.load_model(artifact_id=str(parent_artifact_id))
                if not isinstance(incumbent_model, algo_cls):
                    raise RuntimeError(
                        f"incumbent_algo_mismatch:{type(incumbent_model).__name__}!={algo_cls.__name__}"
                    )
                model = algo_cls("MlpPolicy", env1, verbose=0, seed=seed, device=device, **algo_cfg_effective)
                _copy_policy_state(incumbent_model, model)
                self_bootstrap["load_status"] = "loaded"
            except Exception as exc:
                training_mode = "scratch"
                meta["training_mode"] = str(training_mode)
                meta["self_bootstrap_fallback_reason"] = f"incumbent_load_failed:{exc}"
                self_bootstrap["enabled"] = False
                self_bootstrap["load_status"] = "failed"
                self_bootstrap["fallback_reason"] = f"incumbent_load_failed:{exc}"
                stage1_steps = int(cold_start_stage1_steps)
                stage2_steps = int(cold_start_stage2_steps)
                algo_cfg_effective = dict(algo_cfg)
                meta["stage1_timesteps_effective"] = int(stage1_steps)
                meta["stage2_timesteps_effective"] = int(stage2_steps)
                meta["algo_cfg_effective"] = dict(algo_cfg_effective)
                meta["training_budget_effective"] = {
                    **dict(meta.get("training_budget_effective") or {}),
                    "training_mode": str(training_mode),
                }
                manifest.metadata = dict(meta)
                overall_total = int(stage1_steps) + int(stage2_steps)
                _best_effort_write_progress(
                    {
                        "status": "running",
                        "stage": "init",
                        "updated_at_utc": _utc_now_iso(),
                        "training_mode": str(training_mode),
                        "overall": {
                            "timesteps_total": int(overall_total),
                            "timesteps_done": 0,
                            "percent": 0.0,
                        },
                        "stages": {
                            "stage1": {"timesteps_total": int(stage1_steps), "timesteps_done": 0},
                            "stage2": {"timesteps_total": int(stage2_steps), "timesteps_done": 0},
                            "eval": {"episodes_total": int(eval_episodes), "episodes_done": 0},
                        },
                    }
                )
                model = None
        if model is None:
            model = algo_cls("MlpPolicy", env1, verbose=0, seed=seed, device=device, **algo_cfg_effective)

        _record_timing(
            "warm_start_total",
            warm_start_started,
            enabled=bool(warm_start.get("enabled")),
            source=str(warm_start.get("source") or "none"),
            training_mode=str(training_mode),
            parent_artifact_id=str(parent_artifact_id or ""),
        )

        # Persist warm-start facts early (avoid losing evidence on later failures).
        manifest.warm_start = dict(warm_start)
        manifest.metadata = dict(meta)
        (run_dir / "manifest.json").write_text(
            json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        # Stage progress callback (facts-only): does not affect training semantics.
        try:
            from stable_baselines3.common.callbacks import BaseCallback
        except Exception:  # pragma: no cover - SB3 already required; keep defensive
            BaseCallback = object  # type: ignore

        class _ProgressCallback(BaseCallback):  # type: ignore[misc]
            def __init__(self, *, stage: str, stage_total: int, overall_total: int, base_offset: int = 0) -> None:
                super().__init__()
                self._stage = str(stage)
                self._stage_total = int(stage_total)
                self._overall_total = int(overall_total)
                self._base_offset = int(base_offset)
                self._t0 = datetime.utcnow()
                self._step_counter = 0
                self._write_count = 0
                self._write_wall_time_sec = 0.0

            def _write(self) -> None:
                write_started = time.perf_counter()
                try:
                    done_overall = int(getattr(self, "num_timesteps", 0) or 0)
                    if self._overall_total > 0:
                        done_overall = min(done_overall, self._overall_total)
                    done_stage = max(0, int(done_overall) - int(self._base_offset))
                    if self._stage_total > 0:
                        done_stage = min(done_stage, self._stage_total)
                    pct_overall = (
                        float(done_overall) / float(self._overall_total) * 100.0 if self._overall_total > 0 else None
                    )
                    pct_stage = float(done_stage) / float(self._stage_total) * 100.0 if self._stage_total > 0 else None
                    elapsed = (datetime.utcnow() - self._t0).total_seconds()
                    eta_sec = None
                    if elapsed > 0 and done_stage > 0 and self._stage_total > 0:
                        avg = elapsed / float(done_stage)
                        eta_sec = int(avg * float(max(0, int(self._stage_total) - int(done_stage))))
                    _best_effort_write_progress(
                        {
                            "status": "running",
                            "stage": str(self._stage),
                            "updated_at_utc": _utc_now_iso(),
                            "overall": {
                                "timesteps_total": int(self._overall_total),
                                "timesteps_done": int(done_overall),
                                "percent": pct_overall,
                            },
                            "stage_progress": {
                                "timesteps_total": int(self._stage_total),
                                "timesteps_done": int(done_stage),
                                "percent": pct_stage,
                                "eta_sec": eta_sec,
                            },
                        }
                    )
                except Exception:
                    pass
                finally:
                    self._write_count += 1
                    self._write_wall_time_sec += float(max(0.0, time.perf_counter() - write_started))

            def timing_summary(self) -> dict[str, Any]:
                return {
                    "write_count": int(self._write_count),
                    "write_wall_time_sec": float(max(0.0, self._write_wall_time_sec)),
                    "write_every_steps": 256,
                }

            def _on_training_start(self) -> None:
                self._write()

            def _on_step(self) -> bool:
                # Throttle writes to reduce I/O; still human-friendly.
                self._step_counter += 1
                if self._step_counter >= 256:
                    self._step_counter = 0
                    self._write()
                return True

            def _on_training_end(self) -> None:
                self._write()

        overall_total = int(stage1_steps) + int(stage2_steps)
        _best_effort_write_progress({"status": "running", "stage": "stage1", "updated_at_utc": _utc_now_iso()})
        stage1_started = time.perf_counter()
        stage1_progress_callback = _ProgressCallback(
            stage="stage1",
            stage_total=int(stage1_steps),
            overall_total=overall_total,
            base_offset=0,
        )
        model.learn(
            total_timesteps=int(stage1_steps),
            callback=stage1_progress_callback,
        )
        stage1_learn_sec = float(max(0.0, time.perf_counter() - stage1_started))
        _record_timing("stage1_learn", stage1_started, timesteps=int(stage1_steps), selection_mode=str(selection_mode))
        stage1_progress_timing = stage1_progress_callback.timing_summary()
        _set_timing_segment(
            "stage1_progress_write",
            float(stage1_progress_timing.get("write_wall_time_sec") or 0.0),
            write_count=int(stage1_progress_timing.get("write_count") or 0),
            write_every_steps=int(stage1_progress_timing.get("write_every_steps") or 256),
        )
        _record_vector_env_stage(
            "stage1",
            learn_sec=stage1_learn_sec,
            timesteps=int(stage1_steps),
            env_obj=env1,
        )

        env2_build_started = time.perf_counter()
        env2 = _build_learning_env(
            vector_env_config=vector_env_config,
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            action_space_family=str(action_space_family),
            symbol_to_df=fine_map_effective,
            window_size=window_size,
            initial_balance=initial_balance,
            trader_id=f"{tt}_rl_trainer",
            seed=seed + 7,
            risk_params_override=risk_params_override,
            disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
            enable_fundamental=enable_fundamental,
            enable_sector_features=bool(enable_sector_features),
            enable_cyq_features=bool(enable_cyq_features),
            enable_market_env_features=bool(enable_market_env_features),
            enable_market_env_probe_features=bool(enable_market_env_probe_features),
            enable_stock_behavior_features=bool(enable_stock_behavior_features),
            fundamental_analyzer=fundamental_analyzer,
            fundamental_config=fundamental_config,
            reward_mode=reward_mode_eff,
            turnover_penalty_coef=float(turnover_penalty_coef_eff),
            invalid_action_penalty=float(invalid_action_penalty_eff),
            risk_pressure_reward_scale=float(risk_pressure_reward_scale_eff),
            preferred_holding_count_min=preferred_holding_count_min_eff,
            preferred_holding_count_max=preferred_holding_count_max_eff,
            holding_count_penalty_coef=float(holding_count_penalty_coef_eff),
            target_position_buckets=list(seat_target_position_buckets_eff),
            state_standardization_mode=state_std_eff,
        )
        _record_timing(
            "stage2_env_build",
            env2_build_started,
            selection_mode=str(selection_mode),
            env_class=str(type(env2).__name__),
            vector_env_num_envs=int(getattr(env2, "num_envs", 1) or 1),
        )
        _record_vector_env_stage(
            "stage2",
            build_sec=float(max(0.0, time.perf_counter() - env2_build_started)),
            env_obj=env2,
        )
        stage2_contract_check_started = time.perf_counter()
        env2_consistency = _assert_env_matches_observation_contract(
            stage="stage2_train_env",
            observation_contract=observation_contract,
            env=env2,
        )
        env2_action_consistency = _assert_env_matches_action_space_identity(
            stage="stage2_train_env",
            action_space_identity=action_space_identity,
            env=env2,
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            seat_target_position_buckets=list(seat_target_position_buckets_eff),
        )
        _record_timing(
            "stage2_contract_checks",
            stage2_contract_check_started,
            selection_mode=str(selection_mode),
        )
        observation_runtime_consistency = meta.setdefault(
            "observation_runtime_consistency",
            {"status": "pending", "failure_reason": None, "entries": []},
        )
        observation_runtime_consistency.setdefault("entries", []).append(dict(env2_consistency))
        observation_runtime_consistency["status"] = "ok"
        vector_env_consistency = meta.setdefault(
            "vector_env_consistency",
            {
                "observation_contract_check_passed": True,
                "action_space_contract_check_passed": True,
                "env_family": str(_normalize_env_family_id(env_family)),
                "action_space_family": str(action_space_family),
                "diagnostic_notes": [],
            },
        )
        vector_env_consistency["observation_contract_check_passed"] = bool(
            vector_env_consistency.get("observation_contract_check_passed", True)
        ) and str(env2_consistency.get("status") or "") == "ok"
        vector_env_consistency["action_space_contract_check_passed"] = bool(
            vector_env_consistency.get("action_space_contract_check_passed", True)
        ) and str(env2_action_consistency.get("status") or "") == "ok"
        _append_vector_env_note(
            f"stage2_env={type(env2).__name__}:num_envs={int(getattr(env2, 'num_envs', 1) or 1)}"
        )
        stage2_set_env_started = time.perf_counter()
        model.set_env(env2)
        _record_timing(
            "stage2_set_env",
            stage2_set_env_started,
            selection_mode=str(selection_mode),
            env_class=str(type(env2).__name__),
            vector_env_num_envs=int(getattr(env2, "num_envs", 1) or 1),
        )
        _best_effort_write_progress({"status": "running", "stage": "stage2", "updated_at_utc": _utc_now_iso()})
        stage2_started = time.perf_counter()
        stage2_progress_callback = _ProgressCallback(
            stage="stage2",
            stage_total=int(stage2_steps),
            overall_total=overall_total,
            base_offset=int(stage1_steps),
        )
        model.learn(
            total_timesteps=int(stage2_steps),
            reset_num_timesteps=False,
            callback=stage2_progress_callback,
        )
        stage2_learn_sec = float(max(0.0, time.perf_counter() - stage2_started))
        _record_timing("stage2_learn", stage2_started, timesteps=int(stage2_steps), selection_mode=str(selection_mode))
        stage2_progress_timing = stage2_progress_callback.timing_summary()
        _set_timing_segment(
            "stage2_progress_write",
            float(stage2_progress_timing.get("write_wall_time_sec") or 0.0),
            write_count=int(stage2_progress_timing.get("write_count") or 0),
            write_every_steps=int(stage2_progress_timing.get("write_every_steps") or 256),
        )
        _record_vector_env_stage(
            "stage2",
            learn_sec=stage2_learn_sec,
            timesteps=int(stage2_steps),
            env_obj=env2,
        )

        def _eval_once(seed0: int) -> dict[str, Any]:
            eval_symbol_map = holdout_map_effective if holdout_map_effective else fine_map_effective
            env_eval = _build_training_env(
                env_family=str(env_family),
                seat_symbol_count=int(seat_symbol_count),
                action_space_family=str(action_space_family),
                symbol_to_df=eval_symbol_map,
                window_size=window_size,
                initial_balance=initial_balance,
                trader_id=f"{tt}_rl_trainer",
                seed=seed0,
                risk_params_override=risk_params_override,
                disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
                enable_fundamental=enable_fundamental,
                enable_sector_features=bool(enable_sector_features),
                enable_cyq_features=bool(enable_cyq_features),
                enable_market_env_features=bool(enable_market_env_features),
                enable_market_env_probe_features=bool(enable_market_env_probe_features),
                enable_stock_behavior_features=bool(enable_stock_behavior_features),
                fundamental_analyzer=fundamental_analyzer,
                fundamental_config=fundamental_config,
                reward_mode=reward_mode_eff,
                turnover_penalty_coef=float(turnover_penalty_coef_eff),
                invalid_action_penalty=float(invalid_action_penalty_eff),
                risk_pressure_reward_scale=float(risk_pressure_reward_scale_eff),
                preferred_holding_count_min=preferred_holding_count_min_eff,
                preferred_holding_count_max=preferred_holding_count_max_eff,
                holding_count_penalty_coef=float(holding_count_penalty_coef_eff),
                target_position_buckets=list(seat_target_position_buckets_eff),
                state_standardization_mode=state_std_eff,
            )
            env_eval_consistency = _assert_env_matches_observation_contract(
                stage="eval_env",
                observation_contract=observation_contract,
                env=env_eval,
            )
            env_eval_action_consistency = _assert_env_matches_action_space_identity(
                stage="eval_env",
                action_space_identity=action_space_identity,
                env=env_eval,
                env_family=str(env_family),
                seat_symbol_count=int(seat_symbol_count),
                seat_target_position_buckets=list(seat_target_position_buckets_eff),
            )
            observation_runtime_consistency = meta.setdefault(
                "observation_runtime_consistency",
                {"status": "pending", "failure_reason": None, "entries": []},
            )
            observation_runtime_consistency.setdefault("entries", []).append(dict(env_eval_consistency))
            observation_runtime_consistency["status"] = "ok"
            vector_env_consistency = meta.setdefault(
                "vector_env_consistency",
                {
                    "observation_contract_check_passed": True,
                    "action_space_contract_check_passed": True,
                    "env_family": str(_normalize_env_family_id(env_family)),
                    "action_space_family": str(action_space_family),
                    "diagnostic_notes": [],
                },
            )
            vector_env_consistency["observation_contract_check_passed"] = bool(
                vector_env_consistency.get("observation_contract_check_passed", True)
            ) and str(env_eval_consistency.get("status") or "") == "ok"
            vector_env_consistency["action_space_contract_check_passed"] = bool(
                vector_env_consistency.get("action_space_contract_check_passed", True)
            ) and str(env_eval_action_consistency.get("status") or "") == "ok"
            metrics_list: list[dict[str, Any]] = []
            # Facts-only diagnostics: action distribution and a "hold collapse" hint.
            # This does NOT change training semantics; it only helps answer "是不是全 HOLD 导致收益全 0".
            action_counts = {0: 0, 1: 0, 2: 0, "other": 0}
            episodes_with_non_hold = 0
            symbols_touched: set[str] = set()
            symbols_traded: set[str] = set()
            episodes_with_executed_trade = 0
            bucket_action_counts: dict[str, int] = {
                f"bucket_{idx}": 0
                for idx in range(int(len(seat_target_position_buckets_eff)))
            }
            bucket_action_total = 0
            bucket_target_bucket_id_sum = 0.0
            bucket_target_position_ratio_sum = 0.0
            continuous_action_count = 0
            continuous_boundary_hit_count = 0
            continuous_lower_boundary_hit_count = 0
            continuous_upper_boundary_hit_count = 0
            continuous_target_position_ratio_sum = 0.0
            continuous_target_position_delta_abs_sum = 0.0
            # Trade execution diagnostics (facts-only):
            # - action=BUY doesn't mean it actually bought (may be blocked by max_position/cash/etc.)
            # - action=SELL may be blocked by T+1 or "no position"
            trade_diag: dict[str, Any] = {
                "buy": {"attempts": 0, "executed": 0, "blocked": 0, "block_reasons": {}},
                "sell": {"attempts": 0, "executed": 0, "blocked": 0, "block_reasons": {}},
            }
            # Cost diagnostics (facts-only):
            # - RL env 当前使用 turnover_proxy 作为成本 proxy；这里额外给一个“真实费用模型”的对照估算，
            #   用于回答“如果按 A 股较真实费率扣费，会不会把收益吃没”。
            # - 仅诊断落盘，不影响训练/评估语义。
            _fee_assumptions_rate_only = build_a_share_rate_only_fee_assumptions()
            _fee_assumptions_reward = build_a_share_reward_fee_assumptions()
            fee_diag: dict[str, Any] = {
                # Training/eval env cost semantics snapshot (facts-only).
                # Keep these fields close to fee diagnostics so later adding slippage/order lifecycle
                # metrics does not require hunting across metadata.
                "env_cost_proxy": {
                    # Built via contract helper (Contract First): avoid ad-hoc dict shapes drifting.
                    **build_env_cost_proxy_snapshot(
                        reward_mode_effective=str(reward_mode_eff),
                        turnover_penalty_coef=float(turnover_penalty_coef_eff),
                        invalid_action_penalty=float(invalid_action_penalty_eff),
                        slippage_model="none",
                        notes=_build_env_cost_proxy_notes(reward_mode=reward_mode_eff),
                    )
                },
                # Facts-only: explicit “slippage enabled?” flag to avoid misreading fee-only as “with slippage”.
                "slippage_model_enabled": False,
                "fee_model": {"model_name": "RealisticFeeModel", "notes": "estimated from executed trades in env.step(info['trade'])"},
                "assumptions": {
                    # NOTE: env 允许 fractional shares；真实市场成交最小单位/最低佣金可能导致更高费用。
                    # 为避免 min_commission 对小额/分数股交易夸大，我们同时给出“min_commission=0”与“默认 min_commission”两套估算。
                    "commission": float(_fee_assumptions_reward["commission"]),
                    "stamp_duty_rate": float(_fee_assumptions_rate_only["stamp_duty_rate"]),
                    "transfer_fee_rate": float(_fee_assumptions_rate_only["transfer_fee_rate"]),
                    "min_commission_rate_only": float(_fee_assumptions_rate_only["min_commission"]),
                    "min_commission_default": float(_fee_assumptions_reward["min_commission"]),
                    "reward_fee_model": str(_fee_assumptions_reward["model_name"]),
                    "notes": "facts-only estimate; RL env reward uses broker-like min commission; slippage still disabled",
                },
                "executed": {
                    "count_buy": 0,
                    "count_sell": 0,
                    "count_total": 0,
                    "notional_buy": 0.0,
                    "notional_sell": 0.0,
                    "notional_total": 0.0,
                },
                "estimated_fees_abs": {
                    "rate_only_min0": 0.0,
                    "realistic_with_min_commission": 0.0,
                },
                "status": "initializing",
                "errors": [],
            }
            _fee_model_rate_only = None
            _fee_model_with_min = None
            _order_cls = None
            _trade_cls = None
            _dt = None
            try:
                # zcore 执行模型仅用于诊断估算，不改变训练语义。
                import datetime as _dt

                from zcore.execution.paper_trading import PaperTradingOrder, PaperTradingTrade
                from zcore.execution.realistic_fee_model import RealisticFeeModel

                _fee_model_rate_only = RealisticFeeModel(
                    config={
                        "commission": float(fee_diag["assumptions"]["commission"]),
                        "min_commission": float(fee_diag["assumptions"]["min_commission_rate_only"]),
                        "stamp_duty_rate": float(fee_diag["assumptions"]["stamp_duty_rate"]),
                        "transfer_fee_rate": float(fee_diag["assumptions"]["transfer_fee_rate"]),
                    }
                )
                _fee_model_with_min = RealisticFeeModel(
                    config={
                        "commission": float(fee_diag["assumptions"]["commission"]),
                        "min_commission": float(fee_diag["assumptions"]["min_commission_default"]),
                        "stamp_duty_rate": float(fee_diag["assumptions"]["stamp_duty_rate"]),
                        "transfer_fee_rate": float(fee_diag["assumptions"]["transfer_fee_rate"]),
                    }
                )
                fee_diag["fee_model"]["rate_only_min0"] = _fee_model_rate_only.to_dict()
                fee_diag["fee_model"]["realistic_with_min_commission"] = _fee_model_with_min.to_dict()
                _order_cls = PaperTradingOrder
                _trade_cls = PaperTradingTrade
                fee_diag["_impl"] = {
                    "order_cls": f"{PaperTradingOrder.__module__}.{PaperTradingOrder.__name__}",
                    "trade_cls": f"{PaperTradingTrade.__module__}.{PaperTradingTrade.__name__}",
                    "execution_time_source": "utc_now",
                }
                fee_diag["status"] = "ready"
            except Exception as exc:
                # best-effort only; never break eval for diagnostics.
                _fee_model_rate_only = None
                _fee_model_with_min = None
                _order_cls = None
                _trade_cls = None
                _dt = None
                fee_diag["status"] = "degraded"
                fee_diag["errors"] = [str(exc)]

            def _bump_block_reason(side: str, reason: str) -> None:
                try:
                    side0 = str(side)
                    r0 = str(reason or "unknown")
                    node = trade_diag.get(side0)
                    if not isinstance(node, dict):
                        return
                    br = node.get("block_reasons")
                    if not isinstance(br, dict):
                        return
                    br[r0] = int(br.get(r0, 0) or 0) + 1
                except Exception:
                    return

            def _record_bucket_action_usage(
                slot_bucket_ids: Any,
                slot_target_position_ratios: Any,
            ) -> None:
                nonlocal bucket_action_total, bucket_target_bucket_id_sum, bucket_target_position_ratio_sum
                if str(action_space_family) != _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID:
                    return
                if not isinstance(slot_bucket_ids, list) or not slot_bucket_ids:
                    return
                ratios = slot_target_position_ratios if isinstance(slot_target_position_ratios, list) else []
                bucket_n = int(max(1, len(seat_target_position_buckets_eff)))
                for idx, raw_bucket_id in enumerate(slot_bucket_ids):
                    try:
                        bucket_id = int(raw_bucket_id)
                    except Exception:
                        continue
                    bucket_id = int(max(0, min(bucket_id, bucket_n - 1)))
                    key = f"bucket_{bucket_id}"
                    bucket_action_counts[key] = int(bucket_action_counts.get(key, 0) or 0) + 1
                    bucket_action_total += 1
                    bucket_target_bucket_id_sum += float(bucket_id)
                    try:
                        ratio = float(ratios[idx]) if idx < len(ratios) else 0.0
                    except Exception:
                        ratio = 0.0
                    bucket_target_position_ratio_sum += float(max(0.0, ratio))

            def _build_bucket_action_usage_summary() -> dict[str, Any] | None:
                if str(env_family) != _SEAT_ENV_FAMILY_ID or str(action_space_family) != _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID:
                    return None
                counts = {
                    f"bucket_{idx}": int(bucket_action_counts.get(f"bucket_{idx}", 0) or 0)
                    for idx in range(int(len(seat_target_position_buckets_eff)))
                }
                total = int(bucket_action_total or 0)
                if total <= 0:
                    total = int(sum(int(v or 0) for v in counts.values()))
                rates = {
                    key: (float(value) / float(total) if total > 0 else 0.0)
                    for key, value in counts.items()
                }
                last_bucket_key = f"bucket_{max(0, int(len(seat_target_position_buckets_eff)) - 1)}"
                zero_bucket_count = int(counts.get("bucket_0", 0) or 0)
                top_bucket_count = int(counts.get(last_bucket_key, 0) or 0)
                edge_bucket_count = int(zero_bucket_count + (top_bucket_count if last_bucket_key != "bucket_0" else 0))
                edge_bucket_rate = float(edge_bucket_count / total) if total > 0 else None
                distinct_bucket_count = int(sum(1 for value in counts.values() if int(value or 0) > 0))
                saturation_min_total = int(max(8, len(seat_target_position_buckets_eff)))
                return {
                    "configured_bucket_count": int(len(seat_target_position_buckets_eff)),
                    "configured_target_position_buckets": [float(x) for x in seat_target_position_buckets_eff],
                    "bucket_action_counts": dict(counts),
                    "bucket_action_rates": dict(rates),
                    "bucket_action_total": int(total),
                    "zero_bucket_rate": float(rates.get("bucket_0", 0.0) or 0.0) if total > 0 else None,
                    "top_bucket_rate": float(rates.get(last_bucket_key, 0.0) or 0.0) if total > 0 else None,
                    "edge_bucket_rate": edge_bucket_rate,
                    "non_edge_bucket_rate": (
                        float(max(0.0, 1.0 - float(edge_bucket_rate or 0.0)))
                        if total > 0
                        else None
                    ),
                    "distinct_bucket_count": int(distinct_bucket_count),
                    "avg_target_bucket_id": (
                        float(bucket_target_bucket_id_sum) / float(total)
                        if total > 0
                        else None
                    ),
                    "avg_target_position_ratio": (
                        float(bucket_target_position_ratio_sum) / float(total)
                        if total > 0
                        else None
                    ),
                    "bucket_saturation_suspected": bool(
                        total >= saturation_min_total
                        and float(edge_bucket_rate or 0.0) >= 0.85
                        and int(distinct_bucket_count) <= 2
                    ),
                }

            def _record_continuous_action_usage(
                slot_target_position_ratio_raws: Any,
                slot_target_position_ratios: Any,
                slot_current_position_ratios: Any,
            ) -> None:
                nonlocal continuous_action_count
                nonlocal continuous_boundary_hit_count
                nonlocal continuous_lower_boundary_hit_count
                nonlocal continuous_upper_boundary_hit_count
                nonlocal continuous_target_position_ratio_sum
                nonlocal continuous_target_position_delta_abs_sum
                if str(action_space_family) != _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
                    return
                raws = slot_target_position_ratio_raws if isinstance(slot_target_position_ratio_raws, list) else []
                ratios = slot_target_position_ratios if isinstance(slot_target_position_ratios, list) else []
                currents = slot_current_position_ratios if isinstance(slot_current_position_ratios, list) else []
                slot_n = max(len(raws), len(ratios), len(currents))
                for idx in range(int(slot_n)):
                    try:
                        ratio_raw = float(raws[idx]) if idx < len(raws) else 0.0
                    except Exception:
                        ratio_raw = 0.0
                    try:
                        target_ratio = float(ratios[idx]) if idx < len(ratios) else 0.0
                    except Exception:
                        target_ratio = 0.0
                    try:
                        current_ratio = float(currents[idx]) if idx < len(currents) else 0.0
                    except Exception:
                        current_ratio = 0.0
                    continuous_action_count += 1
                    continuous_target_position_ratio_sum += float(max(0.0, target_ratio))
                    continuous_target_position_delta_abs_sum += float(abs(target_ratio - current_ratio))
                    if ratio_raw <= float(_CONTINUOUS_ACTION_EDGE_EPSILON):
                        continuous_boundary_hit_count += 1
                        continuous_lower_boundary_hit_count += 1
                    elif ratio_raw >= float(1.0 - _CONTINUOUS_ACTION_EDGE_EPSILON):
                        continuous_boundary_hit_count += 1
                        continuous_upper_boundary_hit_count += 1

            def _build_continuous_action_usage_summary() -> dict[str, Any] | None:
                if str(env_family) != _SEAT_ENV_FAMILY_ID or str(action_space_family) != _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
                    return None
                total = int(continuous_action_count or 0)
                if total <= 0:
                    return {
                        "action_count": 0,
                        "boundary_hit_rate": None,
                        "lower_boundary_hit_rate": None,
                        "upper_boundary_hit_rate": None,
                        "non_boundary_rate": None,
                        "avg_target_position_ratio": None,
                        "avg_target_position_delta_abs": None,
                    }
                return {
                    "action_count": int(total),
                    "boundary_hit_rate": float(continuous_boundary_hit_count) / float(total),
                    "lower_boundary_hit_rate": float(continuous_lower_boundary_hit_count) / float(total),
                    "upper_boundary_hit_rate": float(continuous_upper_boundary_hit_count) / float(total),
                    "non_boundary_rate": float(
                        max(
                            0.0,
                            1.0
                            - (
                                float(continuous_lower_boundary_hit_count + continuous_upper_boundary_hit_count)
                                / float(total)
                            ),
                        )
                    ),
                    "avg_target_position_ratio": float(continuous_target_position_ratio_sum) / float(total),
                    "avg_target_position_delta_abs": float(continuous_target_position_delta_abs_sum) / float(total),
                }

            def _safe_build_bucket_action_usage_summary() -> tuple[dict[str, Any] | None, dict[str, Any]]:
                if str(env_family) != _SEAT_ENV_FAMILY_ID:
                    return None, {
                        "status": "not_applicable",
                        "errors": [],
                        "notes": [f"env_family={env_family}"],
                    }
                if str(action_space_family) != _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID:
                    return None, {
                        "status": "not_applicable",
                        "errors": [],
                        "notes": [f"action_space_family={action_space_family}"],
                    }
                try:
                    payload = _build_bucket_action_usage_summary()
                except Exception as exc:
                    return None, {
                        "status": "error",
                        "errors": [f"bucket_action_usage_summary_build_failed:{exc}"],
                        "notes": [],
                    }
                if isinstance(payload, dict):
                    return payload, {"status": "ready", "errors": [], "notes": []}
                return None, {
                    "status": "error",
                    "errors": ["bucket_action_usage_summary_missing"],
                    "notes": [],
                }

            def _safe_build_continuous_action_usage_summary() -> tuple[dict[str, Any] | None, dict[str, Any]]:
                if str(env_family) != _SEAT_ENV_FAMILY_ID:
                    return None, {
                        "status": "not_applicable",
                        "errors": [],
                        "notes": [f"env_family={env_family}"],
                    }
                if str(action_space_family) != _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
                    return None, {
                        "status": "not_applicable",
                        "errors": [],
                        "notes": [f"action_space_family={action_space_family}"],
                    }
                try:
                    payload = _build_continuous_action_usage_summary()
                except Exception as exc:
                    return None, {
                        "status": "error",
                        "errors": [f"continuous_action_usage_summary_build_failed:{exc}"],
                        "notes": [],
                    }
                if isinstance(payload, dict):
                    return payload, {"status": "ready", "errors": [], "notes": []}
                return None, {
                    "status": "error",
                    "errors": ["continuous_action_usage_summary_missing"],
                    "notes": [],
                }

            def _safe_build_action_space_summary(
                *,
                bucket_action_usage: dict[str, Any] | None,
                continuous_action_usage: dict[str, Any] | None,
            ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
                try:
                    payload = _build_action_space_identity(
                        env_family=str(env_family),
                        action_space_family=str(action_space_family),
                        target_position_buckets=list(seat_target_position_buckets_eff),
                        bucket_action_usage=bucket_action_usage if isinstance(bucket_action_usage, dict) else {},
                        continuous_action_usage=(
                            continuous_action_usage if isinstance(continuous_action_usage, dict) else {}
                        ),
                    )
                except Exception as exc:
                    return None, {
                        "status": "error",
                        "errors": [f"action_space_summary_build_failed:{exc}"],
                        "notes": [],
                    }
                if isinstance(payload, dict):
                    return payload, {"status": "ready", "errors": [], "notes": []}
                return None, {
                    "status": "error",
                    "errors": ["action_space_summary_missing"],
                    "notes": [],
                }

            def _build_action_diagnostics_payload(
                *,
                total_steps: int,
                hold_rate: float,
                buy_rate: float,
                sell_rate: float,
                collapse_action: str,
            ) -> dict[str, Any]:
                bucket_action_usage, bucket_diag_state = _safe_build_bucket_action_usage_summary()
                continuous_action_usage, continuous_diag_state = _safe_build_continuous_action_usage_summary()
                action_space_summary, action_space_diag_state = _safe_build_action_space_summary(
                    bucket_action_usage=bucket_action_usage,
                    continuous_action_usage=continuous_action_usage,
                )
                component_states = {
                    "bucket_action_usage": dict(bucket_diag_state),
                    "continuous_action_usage": dict(continuous_diag_state),
                    "action_space_summary": dict(action_space_diag_state),
                }
                errors: list[str] = []
                notes: list[str] = []
                applicable_statuses: list[str] = []
                for state in component_states.values():
                    errors.extend([str(x) for x in list(state.get("errors") or []) if str(x)])
                    notes.extend([str(x) for x in list(state.get("notes") or []) if str(x)])
                    status0 = str(state.get("status") or "")
                    if status0 and status0 != "not_applicable":
                        applicable_statuses.append(status0)
                overall_status = (
                    "degraded"
                    if errors or any(status0 != "ready" for status0 in applicable_statuses)
                    else "ready"
                )
                action_diagnostics = {
                    "status": str(overall_status),
                    "errors": list(errors),
                    "notes": list(notes),
                    "diagnostics_state": {
                        "status": str(overall_status),
                        "components": dict(component_states),
                        "errors": list(errors),
                        "notes": list(notes),
                    },
                    "action_counts": dict(action_counts),
                    "action_rates": {"hold": hold_rate, "buy": buy_rate, "sell": sell_rate},
                    "trade_execution": dict(trade_diag),
                    "symbol_diagnostics": {
                        "symbols_touched": sorted(symbols_touched),
                        "symbols_traded": sorted(symbols_traded),
                        "episodes_with_executed_trade": int(episodes_with_executed_trade),
                    },
                    "total_steps": int(total_steps),
                    "episodes_with_non_hold": int(episodes_with_non_hold),
                    "episodes_total": int(eval_episodes),
                    "hold_collapse_suspected": bool(hold_rate >= 0.98),
                    "action_collapse_suspected": bool(max(hold_rate, buy_rate, sell_rate) >= 0.98),
                    "action_collapse_action": str(collapse_action),
                }
                if isinstance(bucket_action_usage, dict):
                    action_diagnostics["bucket_action_usage"] = dict(bucket_action_usage)
                if isinstance(continuous_action_usage, dict):
                    action_diagnostics["continuous_action_usage"] = dict(continuous_action_usage)
                if isinstance(action_space_summary, dict):
                    action_diagnostics["action_space_summary"] = dict(action_space_summary)
                return action_diagnostics
            for i in range(int(eval_episodes)):
                obs, _info = env_eval.reset(seed=seed0 + i)
                sym = ""
                if isinstance(_info, dict):
                    sym0 = _info.get("symbol")
                    sym = str(sym0).strip() if sym0 is not None else ""
                    syms0 = _info.get("symbols")
                    if isinstance(syms0, (list, tuple)):
                        for sx in syms0:
                            if str(sx).strip():
                                symbols_touched.add(str(sx).strip())
                if sym:
                    symbols_touched.add(sym)
                done = False
                ep_non_hold = False
                ep_executed_trade = False
                while not done:
                    action, _ = model.predict(obs, deterministic=True)
                    action_ids = _normalize_action_ids(
                        action,
                        max_action_id=(
                            int(len(_SEAT_TARGET_POSITION_BUCKETS) - 1)
                            if str(env_family) == _SEAT_ENV_FAMILY_ID
                            else 2
                        ),
                    )
                    obs, _reward, terminated, truncated, info = env_eval.step(action)
                    # Collect per-step trade execution facts (if env provides them).
                    if isinstance(info, dict):
                        slot_kinds = info.get("slot_action_kinds")
                        if isinstance(slot_kinds, list) and slot_kinds:
                            for kind in slot_kinds:
                                kind0 = str(kind or "").strip().lower()
                                if kind0 == "buy":
                                    action_counts[1] = int(action_counts.get(1, 0) or 0) + 1
                                elif kind0 == "sell":
                                    action_counts[2] = int(action_counts.get(2, 0) or 0) + 1
                                else:
                                    action_counts[0] = int(action_counts.get(0, 0) or 0) + 1
                            if any(str(kind or "").strip().lower() != "hold" for kind in slot_kinds):
                                ep_non_hold = True
                        else:
                            for a_int in action_ids:
                                if a_int in (0, 1, 2):
                                    action_counts[a_int] = int(action_counts.get(a_int, 0) or 0) + 1
                                else:
                                    action_counts["other"] = int(action_counts.get("other", 0) or 0) + 1
                            if any(int(a0) != 0 for a0 in action_ids):
                                ep_non_hold = True
                        _record_bucket_action_usage(
                            info.get("slot_target_bucket_ids"),
                            info.get("slot_target_position_ratios"),
                        )
                        _record_continuous_action_usage(
                            info.get("slot_target_position_ratio_raws"),
                            info.get("slot_target_position_ratios"),
                            info.get("slot_current_position_ratios"),
                        )
                        syms1 = info.get("symbols")
                        if isinstance(syms1, (list, tuple)):
                            for sx in syms1:
                                if str(sx).strip():
                                    symbols_touched.add(str(sx).strip())
                        trade_items: list[dict[str, Any]] = []
                        t = info.get("trade")
                        if isinstance(t, dict):
                            trade_items.append(dict(t))
                        t_list = info.get("trades")
                        if isinstance(t_list, list):
                            trade_items.extend([dict(x) for x in t_list if isinstance(x, dict)])
                        for t in trade_items:
                            side = t.get("action")
                            if side in ("buy", "sell"):
                                node = trade_diag.get(str(side))
                                if isinstance(node, dict):
                                    node["attempts"] = int(node.get("attempts", 0) or 0) + 1
                                    executed = bool(t.get("executed", False))
                                    sym_trade = str(t.get("symbol") or sym or "").strip()
                                    if executed:
                                        node["executed"] = int(node.get("executed", 0) or 0) + 1
                                        ep_executed_trade = True
                                        if sym_trade:
                                            symbols_traded.add(sym_trade)
                                        # Best-effort: estimate realistic fees from executed trades.
                                        try:
                                            qty = float(t.get("shares") or 0.0)
                                            px = float(t.get("price") or 0.0)
                                            value = float(t.get("value") or (qty * px))
                                            if qty > 0.0 and px > 0.0 and value > 0.0:
                                                ex = fee_diag.get("executed") if isinstance(fee_diag.get("executed"), dict) else {}
                                                if isinstance(ex, dict):
                                                    if str(side) == "buy":
                                                        ex["count_buy"] = int(ex.get("count_buy", 0) or 0) + 1
                                                        ex["notional_buy"] = float(ex.get("notional_buy", 0.0) or 0.0) + value
                                                    else:
                                                        ex["count_sell"] = int(ex.get("count_sell", 0) or 0) + 1
                                                        ex["notional_sell"] = float(ex.get("notional_sell", 0.0) or 0.0) + value
                                                    ex["count_total"] = int(ex.get("count_total", 0) or 0) + 1
                                                    ex["notional_total"] = float(ex.get("notional_total", 0.0) or 0.0) + value

                                                if (
                                                    _fee_model_rate_only is not None
                                                    and _fee_model_with_min is not None
                                                    and _order_cls is not None
                                                    and _trade_cls is not None
                                                    and _dt is not None
                                                    and sym_trade
                                                ):
                                                    # Build PaperTrading trade objects for fee model calculation (facts-only).
                                                    order = _order_cls(
                                                        asset_id=str(sym_trade),
                                                        quantity=float(qty),
                                                        limit_price=float(px),
                                                        order_type="market",
                                                        side=str(side),
                                                        timestamp=_dt.datetime.utcnow(),
                                                    )
                                                    tr = _trade_cls(
                                                        order=order,
                                                        executed_quantity=float(qty),
                                                        executed_price=float(px),
                                                        execution_time=_dt.datetime.utcnow(),
                                                    )
                                                    fees0 = float(_fee_model_rate_only.calculate_fee(tr))
                                                    fees1 = float(_fee_model_with_min.calculate_fee(tr))
                                                    fee_abs = fee_diag.get("estimated_fees_abs") if isinstance(fee_diag.get("estimated_fees_abs"), dict) else {}
                                                    if isinstance(fee_abs, dict):
                                                        fee_abs["rate_only_min0"] = float(fee_abs.get("rate_only_min0", 0.0) or 0.0) + fees0
                                                        fee_abs["realistic_with_min_commission"] = float(fee_abs.get("realistic_with_min_commission", 0.0) or 0.0) + fees1
                                        except Exception:
                                            # diagnostics only
                                            pass
                                    else:
                                        node["blocked"] = int(node.get("blocked", 0) or 0) + 1
                                        _bump_block_reason(str(side), str(t.get("reason") or "unknown"))
                    done = bool(terminated) or bool(truncated)
                    if done:
                        m = info.get("episode_metrics") if isinstance(info, dict) else None
                        if isinstance(m, dict):
                            # Keep per-episode raw metrics for future extensibility (facts-only):
                            # - small N (eval_episodes) so storage is bounded
                            # - enables later adding new evaluation metrics without re-running training
                            m2 = dict(m)
                            if sym:
                                m2.setdefault("symbol", str(sym))
                            metrics_list.append(m2)
                        if ep_non_hold:
                            episodes_with_non_hold += 1
                        if ep_executed_trade:
                            episodes_with_executed_trade += 1
            if not metrics_list:
                total_steps = int(action_counts.get(0, 0) or 0) + int(action_counts.get(1, 0) or 0) + int(action_counts.get(2, 0) or 0)
                total_steps += int(action_counts.get("other", 0) or 0)
                hold_rate = float(action_counts.get(0, 0) or 0) / float(max(1, total_steps))
                buy_rate = float(action_counts.get(1, 0) or 0) / float(max(1, total_steps))
                sell_rate = float(action_counts.get(2, 0) or 0) / float(max(1, total_steps))
                # 更通用的崩塌检测（人话：模型几乎只输出某一个动作）。
                # 诊断用途，不改变训练语义。
                max_rate = float(max(hold_rate, buy_rate, sell_rate))
                if max_rate == hold_rate:
                    collapse_action = "hold"
                elif max_rate == buy_rate:
                    collapse_action = "buy"
                else:
                    collapse_action = "sell"
                action_diagnostics = _build_action_diagnostics_payload(
                    total_steps=int(total_steps),
                    hold_rate=float(hold_rate),
                    buy_rate=float(buy_rate),
                    sell_rate=float(sell_rate),
                    collapse_action=str(collapse_action),
                )
                return {
                    "episodes": int(eval_episodes),
                    "collected": 0,
                    "risk_response_diagnostics": {
                        "by_signal": {
                            "stop_loss": {
                                "seen_count_total": 0,
                                "de_risking_count_total": 0,
                                "holding_risk_count_total": 0,
                                "adding_risk_count_total": 0,
                                "de_risk_rate": None,
                                "adding_risk_rate": None,
                                "avg_de_risk_ratio": None,
                            },
                            "take_profit": {
                                "seen_count_total": 0,
                                "de_risking_count_total": 0,
                                "holding_risk_count_total": 0,
                                "adding_risk_count_total": 0,
                                "de_risk_rate": None,
                                "adding_risk_rate": None,
                                "avg_de_risk_ratio": None,
                            },
                        }
                    },
                    "action_diagnostics": action_diagnostics,
                }

            def _mean(key: str) -> float | None:
                vals = []
                for m in metrics_list:
                    v = m.get(key)
                    if v is None:
                        continue
                    try:
                        vals.append(float(v))
                    except Exception:
                        continue
                return float(np.mean(vals)) if vals else None

            def _build_eval_risk_response_diagnostics() -> dict[str, Any]:
                by_signal: dict[str, Any] = {}
                for signal in ("stop_loss", "take_profit"):
                    seen_total = 0
                    de_risking_total = 0
                    holding_total = 0
                    adding_total = 0
                    avg_ratio_weighted_sum = 0.0
                    avg_ratio_weighted_count = 0
                    for m in metrics_list:
                        payload = m.get("risk_response_summary") if isinstance(m.get("risk_response_summary"), dict) else {}
                        nodes = payload.get("by_signal") if isinstance(payload.get("by_signal"), dict) else {}
                        row = nodes.get(signal) if isinstance(nodes.get(signal), dict) else {}
                        if not row:
                            continue
                        seen = int(row.get("seen_count") or 0)
                        de_risking = int(row.get("de_risking_count") or 0)
                        holding = int(row.get("holding_risk_count") or 0)
                        adding = int(row.get("adding_risk_count") or 0)
                        seen_total += int(seen)
                        de_risking_total += int(de_risking)
                        holding_total += int(holding)
                        adding_total += int(adding)
                        avg_ratio = row.get("avg_de_risk_ratio")
                        try:
                            avg_ratio0 = float(avg_ratio) if avg_ratio is not None else None
                        except Exception:
                            avg_ratio0 = None
                        if avg_ratio0 is not None and seen > 0:
                            avg_ratio_weighted_sum += float(avg_ratio0) * float(seen)
                            avg_ratio_weighted_count += int(seen)
                    by_signal[signal] = {
                        "seen_count_total": int(seen_total),
                        "de_risking_count_total": int(de_risking_total),
                        "holding_risk_count_total": int(holding_total),
                        "adding_risk_count_total": int(adding_total),
                        "de_risk_rate": (
                            float(de_risking_total) / float(seen_total)
                            if seen_total > 0
                            else None
                        ),
                        "adding_risk_rate": (
                            float(adding_total) / float(seen_total)
                            if seen_total > 0
                            else None
                        ),
                        "avg_de_risk_ratio": (
                            float(avg_ratio_weighted_sum) / float(avg_ratio_weighted_count)
                            if avg_ratio_weighted_count > 0
                            else None
                        ),
                    }
                return {
                    "by_signal": dict(by_signal),
                }

            total_steps = int(action_counts.get(0, 0) or 0) + int(action_counts.get(1, 0) or 0) + int(action_counts.get(2, 0) or 0)
            total_steps += int(action_counts.get("other", 0) or 0)
            hold_rate = float(action_counts.get(0, 0) or 0) / float(max(1, total_steps))
            buy_rate = float(action_counts.get(1, 0) or 0) / float(max(1, total_steps))
            sell_rate = float(action_counts.get(2, 0) or 0) / float(max(1, total_steps))
            # 更通用的崩塌检测（人话：模型几乎只输出某一个动作）。
            # 诊断用途，不改变训练语义。
            max_rate = float(max(hold_rate, buy_rate, sell_rate))
            if max_rate == hold_rate:
                collapse_action = "hold"
            elif max_rate == buy_rate:
                collapse_action = "buy"
            else:
                collapse_action = "sell"
            # Finalize cost diagnostics (facts-only): add ratios for easier reading.
            try:
                ex = fee_diag.get("executed") if isinstance(fee_diag.get("executed"), dict) else {}
                fee_abs = fee_diag.get("estimated_fees_abs") if isinstance(fee_diag.get("estimated_fees_abs"), dict) else {}
                notional_total = float(ex.get("notional_total", 0.0) or 0.0) if isinstance(ex, dict) else 0.0
                if notional_total > 0.0 and isinstance(fee_abs, dict):
                    fee_diag["estimated_fees_ratio_of_notional"] = {
                        "rate_only_min0": float(fee_abs.get("rate_only_min0", 0.0) or 0.0) / notional_total,
                        "realistic_with_min_commission": float(fee_abs.get("realistic_with_min_commission", 0.0) or 0.0) / notional_total,
                    }

                # Estimate fee impact on profitability (facts-only):
                # - profitability_mean is per-episode (TradingEnv profitability=(final/initial - 1))
                # - fees are aggregated across all episodes; use avg per episode for a comparable scale.
                # This is an approximation because RL env uses fractional shares; use it as a warning signal.
                n_ep = max(1, int(eval_episodes))
                ib = float(initial_balance or 0.0)
                if ib > 0.0 and isinstance(fee_abs, dict):
                    avg_fee_min0 = float(fee_abs.get("rate_only_min0", 0.0) or 0.0) / float(n_ep)
                    avg_fee_min5 = float(fee_abs.get("realistic_with_min_commission", 0.0) or 0.0) / float(n_ep)
                    fee_diag["estimated_fee_impact_on_profitability"] = {
                        "notes": "approx: avg_fees_per_episode / initial_balance",
                        "rate_only_min0": float(avg_fee_min0) / float(ib),
                        "realistic_with_min_commission": float(avg_fee_min5) / float(ib),
                    }
            except Exception as exc:
                errors = fee_diag.get("errors") if isinstance(fee_diag.get("errors"), list) else []
                errors.append(str(exc))
                fee_diag["errors"] = errors
                if str(fee_diag.get("status") or "") == "ready":
                    fee_diag["status"] = "degraded"
            prof_mean = _mean("profitability")
            net_prof: dict[str, Any] = {
                "rate_only_min0": None,
                "realistic_with_min_commission": None,
                "notes": "approx: profitability_mean - (avg_fees_per_episode / initial_balance)",
            }
            try:
                imp = fee_diag.get("estimated_fee_impact_on_profitability") if isinstance(fee_diag.get("estimated_fee_impact_on_profitability"), dict) else {}
                if isinstance(imp, dict) and isinstance(prof_mean, (int, float)):
                    a = imp.get("rate_only_min0")
                    b = imp.get("realistic_with_min_commission")
                    if isinstance(a, (int, float)):
                        net_prof["rate_only_min0"] = float(prof_mean) - float(a)
                    if isinstance(b, (int, float)):
                        net_prof["realistic_with_min_commission"] = float(prof_mean) - float(b)
            except Exception as exc:
                errors = fee_diag.get("errors") if isinstance(fee_diag.get("errors"), list) else []
                errors.append(str(exc))
                fee_diag["errors"] = errors
                if str(fee_diag.get("status") or "") == "ready":
                    fee_diag["status"] = "degraded"
            action_diagnostics = _build_action_diagnostics_payload(
                total_steps=int(total_steps),
                hold_rate=float(hold_rate),
                buy_rate=float(buy_rate),
                sell_rate=float(sell_rate),
                collapse_action=str(collapse_action),
            )
            risk_response_diagnostics = _build_eval_risk_response_diagnostics()

            try:
                env_eval.close()
            except Exception:
                pass
            return {
                "schema_version": 1,
                "episodes": int(eval_episodes),
                "collected": int(len(metrics_list)),
                "profitability_mean": prof_mean,
                # Facts-only: net-of-fee rough estimates (diagnostics only; do NOT affect training semantics).
                "profitability_after_fee_estimate": net_prof,
                "max_drawdown_mean": _mean("max_drawdown"),
                "risk_adjusted_return_mean": _mean("risk_adjusted_return"),
                "win_rate_mean": _mean("win_rate"),
                "positive_day_rate_mean": (
                    _mean("positive_day_rate") if _mean("positive_day_rate") is not None else _mean("win_rate")
                ),
                "trade_win_rate_mean": _mean("trade_win_rate"),
                "buy_execution_diagnostics": {
                    "buy_request_count_mean": _mean("buy_request_count"),
                    "buy_trade_count_mean": _mean("buy_trade_count"),
                    "buy_partial_fill_count_mean": _mean("buy_partial_fill_count"),
                    "buy_zero_fill_count_mean": _mean("buy_zero_fill_count"),
                    "buy_lot_size_adjusted_count_mean": _mean("buy_lot_size_adjusted_count"),
                    "buy_lot_size_blocked_count_mean": _mean("buy_lot_size_blocked_count"),
                    "buy_reallocation_fill_count_mean": _mean("buy_reallocation_fill_count"),
                    "buy_reallocated_value_total_mean": _mean("buy_reallocated_value_total"),
                    "buy_requested_value_total_mean": _mean("buy_requested_value_total"),
                    "buy_executed_value_total_mean": _mean("buy_executed_value_total"),
                    "buy_fill_ratio_total_mean": _mean("buy_fill_ratio_total"),
                },
                "cash_reserve_diagnostics": {
                    "cash_reserve_step_count_mean": _mean("cash_reserve_step_count"),
                    "cash_reserve_pressured_step_count_mean": _mean("cash_reserve_pressured_step_count"),
                    "cash_reserve_ratio_mean": _mean("cash_reserve_ratio_mean"),
                    "reserved_cash_target_mean": _mean("reserved_cash_target_mean"),
                    "deployable_cash_target_hint_mean": _mean("deployable_cash_target_hint_mean"),
                },
                "sell_execution_diagnostics": {
                    "sell_trade_count_mean": _mean("sell_trade_count"),
                    "sell_stop_loss_count_mean": _mean("sell_stop_loss_count"),
                    "sell_take_profit_count_mean": _mean("sell_take_profit_count"),
                    "sell_rebalance_count_mean": _mean("sell_rebalance_count"),
                    "sell_profit_trade_count_mean": _mean("sell_profit_trade_count"),
                    "sell_loss_trade_count_mean": _mean("sell_loss_trade_count"),
                    "sell_flat_trade_count_mean": _mean("sell_flat_trade_count"),
                    "trade_win_rate_mean": _mean("trade_win_rate"),
                    "sell_realized_pnl_ratio_mean": _mean("sell_realized_pnl_ratio_mean"),
                    "sell_stop_loss_realized_pnl_ratio_mean": _mean("sell_stop_loss_realized_pnl_ratio_mean"),
                    "sell_take_profit_realized_pnl_ratio_mean": _mean("sell_take_profit_realized_pnl_ratio_mean"),
                    "sell_rebalance_realized_pnl_ratio_mean": _mean("sell_rebalance_realized_pnl_ratio_mean"),
                },
                # facts-only: raw per-episode metrics for future metrics extension / diagnostics.
                "episode_metrics": list(metrics_list),
                "risk_response_diagnostics": dict(risk_response_diagnostics),
                "cost_diagnostics": dict(fee_diag),
                "action_diagnostics": action_diagnostics,
            }

        _best_effort_write_progress({"status": "running", "stage": "eval", "updated_at_utc": _utc_now_iso()})
        eval_started = time.perf_counter()
        eval_metrics = _eval_once(seed + 99)
        eval_total_sec = float(max(0.0, time.perf_counter() - eval_started))
        _record_timing("eval_total", eval_started, episodes=int(eval_episodes), selection_mode=str(selection_mode))
        try:
            runtime_timing.setdefault("vector_env", {})["eval_wall_time_sec"] = float(eval_total_sec)
            meta["runtime_timing"] = runtime_timing
        except Exception:
            pass
        if bool(vector_env_config.get("enabled_effective")):
            _append_vector_env_note("eval_env_kept_single_env_for_contract_stability")

        # Phase 1 minimal landing: reward decomposition report (facts-only).
        # Note: this is diagnostics-only; MUST NOT affect training semantics.
        reward_decomposition_report: dict[str, Any] | None = None
        try:
            ad0 = eval_metrics.get("action_diagnostics") if isinstance(eval_metrics, dict) else None
            ad0 = ad0 if isinstance(ad0, dict) else {}
            ad0_state = ad0.get("diagnostics_state") if isinstance(ad0.get("diagnostics_state"), dict) else {}
            te0 = ad0.get("trade_execution") if isinstance(ad0, dict) else None
            te0 = te0 if isinstance(te0, dict) else {}
            cost_diag0 = eval_metrics.get("cost_diagnostics") if isinstance(eval_metrics.get("cost_diagnostics"), dict) else {}
            cost_diag_status = str(cost_diag0.get("status") or ("missing" if not cost_diag0 else "ready"))
            action_diag_status = str(ad0_state.get("status") or ad0.get("status") or ("missing" if not ad0 else "ready"))
            reward_report_notes: list[str] = []
            if cost_diag_status not in {"ready", "not_applicable"}:
                reward_report_notes.append(f"cost_diagnostics_status={cost_diag_status}")
            if action_diag_status not in {"ready", "not_applicable"}:
                reward_report_notes.append(f"action_diagnostics_status={action_diag_status}")
            reward_decomposition_report = {
                "facts_only": True,
                "status": ("degraded" if reward_report_notes else "ready"),
                "computed_at_utc": _utc_now_iso(),
                "reward_mode_effective": str(reward_mode_eff),
                "state_standardization_mode_effective": str(state_std_eff),
                "notes": list(reward_report_notes),
                "diagnostics_state": {
                    "cost_diagnostics_status": str(cost_diag_status),
                    "action_diagnostics_status": str(action_diag_status),
                },
                "cost_proxy": {
                    # Proxy only (Phase 0/1): counts are based on executed trades, not notional amounts.
                    "turnover_proxy": {
                        "executed_total": int((te0.get("buy") or {}).get("executed", 0) or 0)
                        + int((te0.get("sell") or {}).get("executed", 0) or 0),
                        "coef": float(turnover_penalty_coef_eff),
                    },
                    "fee_proxy": {
                        "enabled": bool(_reward_mode_uses_rate_only_fee_reward(reward_mode_eff)),
                        "model": "rate_only_min0" if _reward_mode_uses_rate_only_fee_reward(reward_mode_eff) else "disabled",
                    },
                    "invalid_action": {
                        # NOTE: invalid_action_penalty 在 TradingEnv 里会作用于“attempted 且未 executed”的动作，
                        # 这里的统计只能基于 eval 的 trade_execution（facts-only），因此给出粗略计数。
                        "blocked_total": int((te0.get("buy") or {}).get("blocked", 0) or 0)
                        + int((te0.get("sell") or {}).get("blocked", 0) or 0),
                        "sell_no_position_count": int(((te0.get("sell") or {}).get("block_reasons") or {}).get("no_position", 0) or 0),
                        "coef": float(invalid_action_penalty_eff),
                    },
                },
                "eval_summary": {
                    "profitability_mean": float(eval_metrics.get("profitability_mean") or 0.0),
                    "risk_adjusted_return_mean": float(eval_metrics.get("risk_adjusted_return_mean") or 0.0),
                    "max_drawdown_mean": float(eval_metrics.get("max_drawdown_mean") or 0.0),
                    "win_rate_mean": float(eval_metrics.get("win_rate_mean") or 0.0),
                    "positive_day_rate_mean": float(
                        eval_metrics.get("positive_day_rate_mean")
                        if eval_metrics.get("positive_day_rate_mean") is not None
                        else (eval_metrics.get("win_rate_mean") or 0.0)
                    ),
                    "trade_win_rate_mean": float(eval_metrics.get("trade_win_rate_mean") or 0.0),
                    "episodes": int(eval_metrics.get("episodes") or 0),
                    "collected": int(eval_metrics.get("collected") or 0),
                },
                # Gate-aligned metrics (facts-only):
                # RL eval currently exposes `risk_adjusted_return_mean` (Sharpe-like) rather than a separate "sharpe_ratio".
                # Record the mapping here so "reward vs gate" decisions are explainable and do not depend on memory.
                "gate_aligned_metrics": {
                    "profitability_mean": float(eval_metrics.get("profitability_mean") or 0.0),
                    "risk_adjusted_return_mean": float(eval_metrics.get("risk_adjusted_return_mean") or 0.0),
                    "max_drawdown_mean": float(eval_metrics.get("max_drawdown_mean") or 0.0),
                    "positive_day_rate_mean": float(
                        eval_metrics.get("positive_day_rate_mean")
                        if eval_metrics.get("positive_day_rate_mean") is not None
                        else (eval_metrics.get("win_rate_mean") or 0.0)
                    ),
                    "trade_win_rate_mean": float(eval_metrics.get("trade_win_rate_mean") or 0.0),
                    "notes": "facts-only: risk_adjusted_return_mean is Sharpe-like; used as gate-aligned proxy",
                },
                "realistic_cost_estimate": eval_metrics.get("cost_diagnostics") if isinstance(eval_metrics, dict) else None,
                "limits": {
                    "note": "Phase1 minimal report: based on eval metrics + trade_execution counts; not a full per-step reward component trace.",
                },
            }
        except Exception as exc:
            reward_decomposition_report = {
                "facts_only": True,
                "status": "error",
                "computed_at_utc": _utc_now_iso(),
                "error": str(exc),
            }
        manifest.metadata["reward_decomposition_report"] = dict(reward_decomposition_report or {})

        reward_knob_influence_audit: dict[str, Any] | None = None
        try:
            reward_report0 = dict(reward_decomposition_report or {}) if isinstance(reward_decomposition_report, dict) else {}
            reward_params0 = meta.get("reward_params_effective") if isinstance(meta.get("reward_params_effective"), dict) else {}
            algo_cfg0 = meta.get("algo_cfg_effective") if isinstance(meta.get("algo_cfg_effective"), dict) else {}
            cost_proxy0 = reward_report0.get("cost_proxy") if isinstance(reward_report0.get("cost_proxy"), dict) else {}
            turnover_proxy0 = cost_proxy0.get("turnover_proxy") if isinstance(cost_proxy0.get("turnover_proxy"), dict) else {}
            invalid_proxy0 = cost_proxy0.get("invalid_action") if isinstance(cost_proxy0.get("invalid_action"), dict) else {}
            episode_metrics0 = eval_metrics.get("episode_metrics") if isinstance(eval_metrics.get("episode_metrics"), list) else []
            risk_response0 = eval_metrics.get("risk_response_diagnostics") if isinstance(eval_metrics.get("risk_response_diagnostics"), dict) else {}

            def _episode_metric_mean(metric_key: str) -> float | None:
                vals: list[float] = []
                for row in episode_metrics0:
                    if not isinstance(row, dict):
                        continue
                    try:
                        val = row.get(metric_key)
                        if val is None:
                            continue
                        vals.append(float(val))
                    except Exception:
                        continue
                return float(np.mean(vals)) if vals else None

            def _approx_ratio(value: float | None, *, anchor_abs: float) -> float | None:
                if value is None:
                    return None
                if not np.isfinite(anchor_abs) or float(anchor_abs) <= 1e-9:
                    return None
                return float(value) / float(anchor_abs)

            def _fmt_ratio(value: float | None) -> str:
                if value is None:
                    return "-"
                try:
                    return f"{float(value):.3f}x"
                except Exception:
                    return "-"

            profitability_mean_anchor = float(eval_metrics.get("profitability_mean") or 0.0)
            profitability_mean_abs = float(abs(profitability_mean_anchor))
            ent_coef_eff = float(algo_cfg0.get("ent_coef") or 0.0)
            turnover_proxy_estimate = float(turnover_proxy0.get("executed_total") or 0.0) * float(
                turnover_proxy0.get("coef") or 0.0
            )
            invalid_action_proxy_estimate = float(invalid_proxy0.get("blocked_total") or 0.0) * float(
                invalid_proxy0.get("coef") or 0.0
            )
            holding_penalty_last_mean = _episode_metric_mean("holding_style_last_penalty")
            risk_pressure_last_reward_adjustment_mean = _episode_metric_mean("risk_pressure_last_reward_adjustment")
            risk_pressure_last_reward_adjustment_raw_mean = _episode_metric_mean("risk_pressure_last_reward_adjustment_raw")
            risk_pressure_last_stop_loss_count_mean = _episode_metric_mean("risk_pressure_last_stop_loss_count")
            risk_pressure_last_take_profit_count_mean = _episode_metric_mean("risk_pressure_last_take_profit_count")

            ratio_payload = {
                "turnover_proxy_estimate_vs_profitability_abs": _approx_ratio(
                    turnover_proxy_estimate,
                    anchor_abs=profitability_mean_abs,
                ),
                "invalid_action_proxy_estimate_vs_profitability_abs": _approx_ratio(
                    invalid_action_proxy_estimate,
                    anchor_abs=profitability_mean_abs,
                ),
                "holding_count_penalty_last_mean_vs_profitability_abs": _approx_ratio(
                    holding_penalty_last_mean,
                    anchor_abs=profitability_mean_abs,
                ),
                "risk_pressure_last_reward_adjustment_mean_vs_profitability_abs": _approx_ratio(
                    risk_pressure_last_reward_adjustment_mean,
                    anchor_abs=profitability_mean_abs,
                ),
            }
            limitations = [
                "近似影响占比审计：锚点使用 |profitability_mean|，用于回答“旋钮大概打到多大力度”，不是逐步精确 reward 分解。",
                "turnover / invalid_action 基于现有 proxy 统计，不代表真实逐步奖励轨迹。",
                "holding_count / risk_pressure 当前优先使用 episode 末端近似值与行为激活强度，不得误读成逐步精确占比。",
            ]
            if profitability_mean_abs <= 1e-9:
                limitations.append("profitability_mean 过小，relative ratio 可能为空或参考价值有限。")
            reward_report_status = str(reward_report0.get("status") or "ready")
            reward_knob_influence_audit = {
                "facts_only": True,
                "status": ("degraded" if reward_report_status in {"degraded", "error"} else "ready"),
                "computed_at_utc": _utc_now_iso(),
                "summary_line": (
                    "anchor=|profitability_mean| "
                    f"turnover~{_fmt_ratio(ratio_payload.get('turnover_proxy_estimate_vs_profitability_abs'))} "
                    f"invalid~{_fmt_ratio(ratio_payload.get('invalid_action_proxy_estimate_vs_profitability_abs'))} "
                    f"holding_last~{_fmt_ratio(ratio_payload.get('holding_count_penalty_last_mean_vs_profitability_abs'))} "
                    f"risk_last~{_fmt_ratio(ratio_payload.get('risk_pressure_last_reward_adjustment_mean_vs_profitability_abs'))} "
                    f"ent={ent_coef_eff:.4f}"
                ),
                "anchor_metric": {
                    "name": "profitability_mean_abs",
                    "profitability_mean": float(profitability_mean_anchor),
                    "anchor_abs": float(profitability_mean_abs),
                    "episodes": int(eval_metrics.get("episodes") or 0),
                    "collected": int(eval_metrics.get("collected") or 0),
                },
                "knob_snapshot": {
                    "ent_coef": float(ent_coef_eff),
                    "turnover_penalty_coef": float(reward_params0.get("turnover_penalty_coef") or 0.0),
                    "invalid_action_penalty": float(reward_params0.get("invalid_action_penalty") or 0.0),
                    "holding_count_penalty_coef": float(reward_params0.get("holding_count_penalty_coef") or 0.0),
                    "risk_pressure_reward_scale": float(reward_params0.get("risk_pressure_reward_scale") or 0.0),
                },
                "influence_estimates": {
                    "turnover_proxy_estimate": float(turnover_proxy_estimate),
                    "invalid_action_proxy_estimate": float(invalid_action_proxy_estimate),
                    "holding_count_penalty_last_mean": (
                        float(holding_penalty_last_mean) if holding_penalty_last_mean is not None else None
                    ),
                    "risk_pressure_last_reward_adjustment_mean": (
                        float(risk_pressure_last_reward_adjustment_mean)
                        if risk_pressure_last_reward_adjustment_mean is not None
                        else None
                    ),
                    "risk_pressure_last_reward_adjustment_raw_mean": (
                        float(risk_pressure_last_reward_adjustment_raw_mean)
                        if risk_pressure_last_reward_adjustment_raw_mean is not None
                        else None
                    ),
                    "risk_pressure_last_stop_loss_count_mean": (
                        float(risk_pressure_last_stop_loss_count_mean)
                        if risk_pressure_last_stop_loss_count_mean is not None
                        else None
                    ),
                    "risk_pressure_last_take_profit_count_mean": (
                        float(risk_pressure_last_take_profit_count_mean)
                        if risk_pressure_last_take_profit_count_mean is not None
                        else None
                    ),
                    "risk_response_activity": dict(risk_response0),
                },
                "relative_ratio_vs_profitability_abs": dict(ratio_payload),
                "limitations": list(limitations),
            }
        except Exception as exc:
            reward_knob_influence_audit = {
                "facts_only": True,
                "status": "error",
                "computed_at_utc": _utc_now_iso(),
                "error": str(exc),
                "limitations": [
                    "reward_knob_influence_audit 生成失败；请先检查 reward_decomposition_report / episode_metrics 是否完整。"
                ],
            }
        manifest.metadata["reward_knob_influence_audit"] = dict(reward_knob_influence_audit or {})

        # ── Quality gate ──────────────────────────────────────────────
        _MIN_PROFITABILITY = 0.001  # 至少 0.1% 收益
        _MIN_WIN_RATE = 0.01  # 至少 1% 胜率
        _prof = float(eval_metrics.get("profitability_mean") or 0)
        _wr = float(eval_metrics.get("win_rate_mean") or 0)
        quality_reasons: list[str] = []
        if _prof < _MIN_PROFITABILITY:
            quality_reasons.append("profitability_below_min")
        if _wr < _MIN_WIN_RATE:
            quality_reasons.append("win_rate_below_min")
        quality_passed = _prof >= _MIN_PROFITABILITY and _wr >= _MIN_WIN_RATE

        # ── Evidence/data-vintage gate (facts-only; does NOT change training semantics) ──
        # Rationale (人话): THS_MEMBER 常见只有“最新快照”。当发生 fallback 时，板块成分口径是近似的，
        # 可能引入“未来成分泄漏到过去”的评估偏差。因此我们必须把该事实写入证据，并默认不作为晋升证据。
        _sector_cov = (meta.get("sector_features") or {}).get("coverage") if isinstance(meta.get("sector_features"), dict) else {}
        _sector_cov = _sector_cov if isinstance(_sector_cov, dict) else {}
        member_snapshot_fallback_used = bool(_sector_cov.get("member_snapshot_fallback_used", False))
        member_snapshot_earliest_anchor_used = bool(_sector_cov.get("member_snapshot_earliest_anchor_used", False))
        evidence_reasons: list[str] = []
        if member_snapshot_fallback_used:
            evidence_reasons.append("sector_member_snapshot_fallback_used")
        if member_snapshot_earliest_anchor_used:
            evidence_reasons.append("sector_member_snapshot_earliest_anchor_used")
        evidence_gate = {
            "facts_only": True,
            "passed": (not evidence_reasons),
            "reasons": list(evidence_reasons),
        }
        if member_snapshot_fallback_used:
            logger.warning(
                "板块成分口径发生 fallback（member_snapshot_fallback_used=true）："
                "本次训练的板块特征使用了“最新可用快照”近似历史成分；"
                "为避免误导晋升/结论，本次结果应标记为近似口径（facts-only）。"
            )
        if member_snapshot_earliest_anchor_used:
            logger.warning(
                "板块成分口径发生 earliest-anchor（member_snapshot_earliest_anchor_used=true）："
                "目标窗口早于本地最早 ths_member 快照，当前已固定锚定到最早可用快照；"
                "该结果可用于排障/观察，但默认不作为发布级晋升证据。"
            )
        if not quality_passed:
            logger.warning(
                "模型质量门禁未通过 (profitability=%.6f, win_rate=%.6f)，"
                "模型仍保存但标记为 staging，不会被 Expert 加载",
                _prof,
                _wr,
            )

        positive_day_rate_mean = float(
            eval_metrics.get("positive_day_rate_mean")
            if eval_metrics.get("positive_day_rate_mean") is not None
            else _wr
        )
        trade_win_rate_mean = float(eval_metrics.get("trade_win_rate_mean") or 0.0)
        quality_gate_payload = {
            "passed": quality_passed,
            "reasons": list(quality_reasons),
            "profitability_mean": _prof,
            "win_rate_mean": _wr,
            "win_rate_metric_name": "positive_day_rate",
            "positive_day_rate_mean": positive_day_rate_mean,
            "trade_win_rate_mean": trade_win_rate_mean,
            "thresholds": {
                "min_profitability": _MIN_PROFITABILITY,
                "min_win_rate": _MIN_WIN_RATE,
            },
        }

        model_key = f"trader_rl_{tt}_{as_of_date}_{run_id}"
        challenger_compare_summary = _build_eval_compare_summary(
            eval_metrics=eval_metrics,
            quality_passed=bool(quality_passed),
            evidence_gate=dict(evidence_gate),
        )
        challenger_compare_score = _compute_compare_score(challenger_compare_summary, compare_cfg)
        promotion_decision = _evaluate_promotion_decision(
            challenger_artifact_id=str(model_key),
            challenger_summary=challenger_compare_summary,
            incumbent_candidate=incumbent_candidate,
            compare_cfg=compare_cfg,
        )
        if str(training_mode) == "shadow_reset_candidate":
            shadow_would_promote = bool(promotion_decision.get("promoted"))
            shadow_original = dict(promotion_decision)
            promotion_decision = {
                **dict(promotion_decision),
                "decision": "keep_incumbent",
                "promoted": False,
                "reason": "shadow_reset_candidate_observation_only",
                "decision_reasons": ["shadow_reset_candidate_observation_only"],
                "shadow_candidate_would_promote": bool(shadow_would_promote),
                "shadow_candidate_original_decision": dict(shadow_original),
            }
        bootstrap_incumbent_decision = _evaluate_bootstrap_incumbent_decision(
            incumbent_candidate=incumbent_candidate,
            incumbent_source=str(incumbent_source or ""),
            promotion_decision=promotion_decision,
            challenger_summary=challenger_compare_summary,
            evidence_gate=dict(evidence_gate),
            training_mode=str(training_mode),
            meta=meta,
        )
        bootstrap_registry_path = _build_bootstrap_incumbent_registry_path(runtime_dir)
        promotion_decision["compare_window"] = {
            "as_of_date": str(as_of_date),
            "window_days": int(window),
            "selection_mode": str(selection_mode),
            "curriculum_window_plan": dict(curriculum_plan),
        }
        _detach_env(model)
        artifact_save_started = time.perf_counter()
        artifact_id = store.save_model(
            model_key=model_key,
            model_obj=model,
            metadata={
                "trainer": "trader_rl_runtime",
                "trader_type": tt,
                "run_id": run_id,
                "as_of_date": as_of_date,
                "window_days": int(window),
                "seed": int(seed),
                "stage": "broad_then_fine",
                "algo": algo_cls.__name__,
                "algo_cfg": dict(algo_cfg_effective),
                "broad_stats": broad_stats,
                "fine_stats": fine_stats,
                "manifest_path": str((run_dir / "manifest.json").as_posix()),
                "training_mode": str(training_mode),
                "parent_artifact_id": str(parent_artifact_id or ""),
                "parent_trader_type": str(parent_trader_type or ""),
                "incumbent_artifact_id_before_run": str(incumbent_artifact_id_before_run or ""),
                "optimization_context": dict(optimization_context),
                "optimization_lane": str(optimization_context.get("optimization_lane") or "baseline"),
                "optimization_pack_id": str(optimization_context.get("optimization_pack_id") or ""),
                "compare_baseline_run_id": str(optimization_context.get("compare_baseline_run_id") or ""),
                "compare_baseline_artifact_id": str(optimization_context.get("compare_baseline_artifact_id") or ""),
                "compare_baseline_source": str(optimization_context.get("compare_baseline_source") or "none"),
                "optimization_summary_line": str(optimization_context.get("optimization_summary_line") or ""),
                "selection_reuse_run_id": optimization_context.get("selection_reuse_run_id"),
                "selection_reuse_required": bool(optimization_context.get("selection_reuse_required")),
                "selection_reuse_summary_line": str(optimization_context.get("selection_reuse_summary_line") or ""),
                "model_compatibility_signature": dict(compatibility_signature),
                "shadow_reset_policy": dict(shadow_reset_policy),
                "training_budget_effective": dict(meta.get("training_budget_effective") or {}),
                "curriculum_window_plan": dict(curriculum_plan),
                "compare_summary": dict(challenger_compare_summary),
                "compare_score": float(challenger_compare_score),
                "compare_score_formula": dict(_build_compare_formula_payload(compare_cfg)),
                "promotion_decision": dict(promotion_decision),
                "quality_gate": dict(quality_gate_payload),
                "evidence_gate": dict(evidence_gate),
                "warm_start": dict(getattr(manifest, "warm_start", {}) or {}),
                "disable_incumbent_resolution": bool(disable_incumbent_resolution),
            },
        )
        _record_timing("artifact_save", artifact_save_started)
        promotion_decision["challenger_artifact_id"] = str(artifact_id)
        bootstrap_incumbent_decision["challenger_artifact_id"] = str(artifact_id)

        learning_fields_shadow_path = run_dir / "learning_fields_shadow.json"
        learning_fields_shadow_summary: dict[str, Any]
        shadow_started = time.perf_counter()
        try:
            shadow_symbol_map = fine_map if fine_map else (holdout_map if holdout_map else broad_train_map)
            ready_for_learned_fields = bool(quality_passed and bool(evidence_gate.get("passed")))
            blocked_reasons: list[str] = []
            if not bool(quality_passed):
                blocked_reasons.append("quality_gate_failed")
            if not bool(evidence_gate.get("passed")):
                blocked_reasons.extend([str(x) for x in list(evidence_gate.get("reasons") or []) if str(x)])
                if not blocked_reasons:
                    blocked_reasons.append("evidence_gate_failed")
            learning_fields_shadow_summary = _build_learning_fields_shadow_artifact(
                model=model,
                symbol_to_df=dict(fine_map_effective if fine_map_effective else shadow_symbol_map or {}),
                trader_type=str(tt),
                run_id=str(run_id),
                as_of_date=as_of_date,
                manifest_path=run_dir / "manifest.json",
                out_path=learning_fields_shadow_path,
                artifact_id=str(artifact_id),
                initial_balance=float(initial_balance),
                window_size=int(window_size),
                risk_params_override=dict(risk_params_override or {}),
                disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
                enable_fundamental=bool(enable_fundamental),
                enable_sector_features=bool(enable_sector_features),
                enable_cyq_features=bool(enable_cyq_features),
                enable_market_env_features=bool(enable_market_env_features),
                enable_market_env_probe_features=bool(enable_market_env_probe_features),
                enable_stock_behavior_features=bool(enable_stock_behavior_features),
                fundamental_analyzer=fundamental_analyzer,
                fundamental_config=fundamental_config,
                state_standardization_mode=str(state_std_eff),
                ready_for_learned_fields=bool(ready_for_learned_fields),
                blocked_reasons=list(blocked_reasons),
                env_family=str(env_family),
                seat_symbol_count=int(seat_symbol_count),
                action_space_family=str(action_space_family),
                seat_target_position_buckets=list(seat_target_position_buckets_eff),
            )
        except Exception as exc:
            learning_fields_shadow_summary = {
                "status": "error",
                "path": str(learning_fields_shadow_path.as_posix()),
                "symbol_count": 0,
                "ready_for_learned_fields": False,
                "error": str(exc),
            }
        _record_timing(
            "learning_fields_shadow",
            shadow_started,
            status=str((learning_fields_shadow_summary or {}).get("status") or "unknown"),
        )
        if str((learning_fields_shadow_summary or {}).get("status") or "") == "error":
            meta["learning_fields_shadow"] = dict(learning_fields_shadow_summary or {})
            manifest.metadata = dict(meta)
            raise RuntimeError(
                "learning_fields_shadow_build_failed:"
                f"{str((learning_fields_shadow_summary or {}).get('error') or 'unknown_error')}"
            )

        manifest.status = "completed"
        manifest.finished_at_utc = _utc_now_iso()
        manifest.stages = {
            "stage1": {"timesteps": int(stage1_steps), "broad_stats": broad_stats},
            "stage2": {"timesteps": int(stage2_steps), "fine_stats": fine_stats},
            "artifact": {"model_key": model_key, "artifact_id": str(artifact_id)},
        }
        manifest.metrics = {
            "eval": eval_metrics,
            "quality_gate": dict(quality_gate_payload),
            # Facts-only: used for promotion evidence / interpretation; does not affect training itself.
            "evidence_gate": dict(evidence_gate),
            "compare": {
                "challenger_summary": dict(challenger_compare_summary),
                "challenger_score": float(challenger_compare_score),
                "incumbent_candidate": dict(incumbent_candidate or {}) if isinstance(incumbent_candidate, dict) else None,
                "optimization_context": dict(optimization_context),
                "promotion_decision": dict(promotion_decision),
            },
        }
        _record_timing("total_runtime", run_total_started)
        try:
            vector_timing = runtime_timing.setdefault("vector_env", {})
            total_learn_sec = float(vector_timing.get("learn_wall_time_sec") or 0.0)
            total_learn_steps = int(stage1_steps) + int(stage2_steps)
            vector_timing["baseline_compare_run_id"] = str(meta.get("compare_baseline_run_id") or "")
            vector_timing["steps_per_sec"] = (
                float(total_learn_steps) / float(total_learn_sec) if total_learn_sec > 0.0 else None
            )
            meta["runtime_timing"] = runtime_timing
        except Exception:
            pass
        manifest.metadata["learned_fields_artifact_path"] = str(learning_fields_shadow_path.as_posix())
        manifest.metadata["learning_fields_shadow"] = dict(learning_fields_shadow_summary or {})
        observation_runtime_consistency = manifest.metadata.get("observation_runtime_consistency")
        if isinstance(observation_runtime_consistency, dict):
            observation_runtime_consistency["status"] = "ok"
            observation_runtime_consistency["failure_reason"] = None
        manifest.metadata["training_mode"] = str(training_mode)
        manifest.metadata["parent_artifact_id"] = str(parent_artifact_id or "")
        manifest.metadata["parent_trader_type"] = str(parent_trader_type or "")
        manifest.metadata["incumbent_artifact_id_before_run"] = str(incumbent_artifact_id_before_run or "")
        manifest.metadata["optimization_context"] = dict(optimization_context)
        manifest.metadata["optimization_lane"] = str(optimization_context.get("optimization_lane") or "baseline")
        manifest.metadata["optimization_pack_id"] = str(optimization_context.get("optimization_pack_id") or "")
        manifest.metadata["compare_baseline_run_id"] = str(optimization_context.get("compare_baseline_run_id") or "")
        manifest.metadata["compare_baseline_artifact_id"] = str(optimization_context.get("compare_baseline_artifact_id") or "")
        manifest.metadata["compare_baseline_manifest_path"] = str(
            optimization_context.get("compare_baseline_manifest_path") or ""
        )
        manifest.metadata["compare_baseline_source"] = str(optimization_context.get("compare_baseline_source") or "none")
        manifest.metadata["optimization_summary_line"] = str(optimization_context.get("optimization_summary_line") or "")
        manifest.metadata["selection_reuse_run_id"] = optimization_context.get("selection_reuse_run_id")
        manifest.metadata["selection_reuse_required"] = bool(optimization_context.get("selection_reuse_required"))
        manifest.metadata["selection_reuse_summary_line"] = str(
            optimization_context.get("selection_reuse_summary_line") or ""
        )
        manifest.metadata["model_compatibility_signature"] = dict(compatibility_signature)
        manifest.metadata["compare_summary"] = dict(challenger_compare_summary)
        manifest.metadata["compare_score"] = float(challenger_compare_score)
        manifest.metadata["promotion_decision"] = dict(promotion_decision)
        manifest.metadata["bootstrap_incumbent_decision"] = dict(bootstrap_incumbent_decision)
        manifest.metadata["disable_incumbent_resolution"] = bool(disable_incumbent_resolution)
        meta["optimization_context"] = dict(optimization_context)
        meta["optimization_lane"] = str(optimization_context.get("optimization_lane") or "baseline")
        meta["optimization_pack_id"] = str(optimization_context.get("optimization_pack_id") or "")
        meta["compare_baseline_run_id"] = str(optimization_context.get("compare_baseline_run_id") or "")
        meta["compare_baseline_artifact_id"] = str(optimization_context.get("compare_baseline_artifact_id") or "")
        meta["compare_baseline_manifest_path"] = str(optimization_context.get("compare_baseline_manifest_path") or "")
        meta["compare_baseline_source"] = str(optimization_context.get("compare_baseline_source") or "none")
        meta["optimization_summary_line"] = str(optimization_context.get("optimization_summary_line") or "")
        meta["selection_reuse_run_id"] = optimization_context.get("selection_reuse_run_id")
        meta["selection_reuse_required"] = bool(optimization_context.get("selection_reuse_required"))
        meta["selection_reuse_summary_line"] = str(optimization_context.get("selection_reuse_summary_line") or "")
        meta["compare_summary"] = dict(challenger_compare_summary)
        meta["compare_score"] = float(challenger_compare_score)
        meta["promotion_decision"] = dict(promotion_decision)
        meta["bootstrap_incumbent_decision"] = dict(bootstrap_incumbent_decision)
        meta["disable_incumbent_resolution"] = bool(disable_incumbent_resolution)
        registry_write_gate = _evaluate_registry_write_gate(
            promotion_decision=dict(promotion_decision),
            challenger_summary=dict(challenger_compare_summary),
        )
        manifest.metadata["registry_write_gate"] = dict(registry_write_gate)
        meta["registry_write_gate"] = dict(registry_write_gate)
        registry_path = _build_incumbent_registry_path(runtime_dir)
        if bool(registry_write_enabled) and bool(registry_write_gate.get("allowed")):
            registry_lock = _acquire_runtime_process_lock_with_retry(
                path=_build_incumbent_registry_lock_path(runtime_dir)
            )
            try:
                registry_payload = _load_incumbent_registry(registry_path)
                incumbents = registry_payload.get("incumbents") if isinstance(registry_payload.get("incumbents"), dict) else {}
                incumbents[str(tt)] = {
                    "artifact_id": str(artifact_id),
                    "trader_type": str(tt),
                    "as_of_date": str(as_of_date),
                    "manifest_path": str((run_dir / "manifest.json").as_posix()),
                    "signature": dict(compatibility_signature),
                    "summary": dict(challenger_compare_summary),
                    "compare_score": float(challenger_compare_score),
                    "promotion_decision": dict(promotion_decision),
                    "updated_at_utc": str(manifest.finished_at_utc or _utc_now_iso()),
                }
                registry_payload["incumbents"] = dict(incumbents)
                registry_payload["updated_at_utc"] = str(manifest.finished_at_utc or _utc_now_iso())
                _write_incumbent_registry(registry_path, registry_payload)
            finally:
                try:
                    registry_lock.release()
                except Exception:
                    pass
            manifest.metadata["incumbent_registry_path"] = str(registry_path.as_posix())
            meta["incumbent_registry_path"] = str(registry_path.as_posix())
            bootstrap_lock = _acquire_runtime_process_lock_with_retry(
                path=_build_bootstrap_incumbent_registry_lock_path(runtime_dir)
            )
            try:
                bootstrap_payload = _load_bootstrap_incumbent_registry(bootstrap_registry_path)
                bootstrap_incumbents = (
                    bootstrap_payload.get("incumbents") if isinstance(bootstrap_payload.get("incumbents"), dict) else {}
                )
                if str(tt) in bootstrap_incumbents:
                    bootstrap_incumbents.pop(str(tt), None)
                    bootstrap_payload["incumbents"] = dict(bootstrap_incumbents)
                    bootstrap_payload["updated_at_utc"] = str(manifest.finished_at_utc or _utc_now_iso())
                    _write_bootstrap_incumbent_registry(bootstrap_registry_path, bootstrap_payload)
            finally:
                try:
                    bootstrap_lock.release()
                except Exception:
                    pass
        else:
            skipped = True
            skip_reason = (
                "registry_write_disabled"
                if not bool(registry_write_enabled)
                else str(registry_write_gate.get("reason") or "registry_write_gate_blocked")
            )
            manifest.metadata["registry_write_skipped"] = bool(skipped)
            meta["registry_write_skipped"] = bool(skipped)
            manifest.metadata["registry_write_skip_reason"] = str(skip_reason)
            meta["registry_write_skip_reason"] = str(skip_reason)
            manifest.metadata["bootstrap_incumbent_registry_path"] = str(bootstrap_registry_path.as_posix())
            meta["bootstrap_incumbent_registry_path"] = str(bootstrap_registry_path.as_posix())
            if bool(registry_write_enabled):
                _emit_registry_write_gate_audit(
                    trader_type=str(tt),
                    artifact_id=str(artifact_id),
                    promotion_decision=dict(promotion_decision),
                    challenger_summary=dict(challenger_compare_summary),
                    registry_write_gate=dict(registry_write_gate),
                )
        snapshot_sync_result: dict[str, Any] | None = None
        if bool(registry_write_enabled) and bool(registry_write_gate.get("allowed")):
            try:
                snapshot_sync_result = sync_rl_serving_model_snapshots_for_trader(
                    trader_type=str(tt),
                    runtime_dir=runtime_dir,
                )
            except Exception as exc:
                snapshot_sync_result = {
                    "status": "error",
                    "reason": str(exc),
                    "trader_type": str(tt),
                }
        elif bool(registry_write_enabled):
            snapshot_sync_result = {
                "status": "skipped",
                "reason": str(registry_write_gate.get("reason") or "registry_write_gate_blocked"),
                "trader_type": str(tt),
            }
        else:
            snapshot_sync_result = {
                "status": "skipped",
                "reason": "registry_write_disabled",
                "trader_type": str(tt),
            }
        if isinstance(snapshot_sync_result, dict) and snapshot_sync_result:
            manifest.metadata["serving_model_snapshots"] = dict(snapshot_sync_result)
            meta["serving_model_snapshots"] = dict(snapshot_sync_result)
        (run_dir / "manifest.json").write_text(
            json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        hist_entry = {
            "timestamp": manifest.finished_at_utc,
            "status": "completed",
            "trainer": "trader_rl_runtime",
            "trader_type": tt,
            "window_days": int(window),
            "as_of_date": as_of_date,
            "run_id": run_id,
            "run_dir": str(run_dir.as_posix()),
            "manifest_path": str((run_dir / "manifest.json").as_posix()),
            "artifact_id": str(artifact_id),
            "metrics": {"eval": eval_metrics, "compare": {"promotion_decision": dict(promotion_decision)}},
            "selection": selection_fact,
            "metadata": meta,
        }
        _append_history(history_path=history_path, entry=hist_entry)

        finished_at_utc = manifest.finished_at_utc
        duration_sec: int | None = None
        try:
            duration_sec = int(max(0.0, (datetime.utcnow() - started_at_dt).total_seconds()))
        except Exception:
            duration_sec = None

        best_effort_write_run_receipt(
            tool="rl_training_runtime",
            kind="trader_rl_training",
            stage="finish",
            receipt_id=receipt_id,
            payload={
                "run_id": run_id,
                "trader_type": tt,
                "status": "completed",
                "started_at_utc": started_at,
                "finished_at_utc": finished_at_utc,
                "duration_sec": duration_sec,
                "manifest_path": str((run_dir / "manifest.json").as_posix()),
                "artifact_id": str(artifact_id),
                "quality_gate_passed": bool(quality_passed),
                "evidence_gate": dict(evidence_gate),
                "eval": dict(eval_metrics or {}),
                "promotion_decision": dict(promotion_decision),
                "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
                "progress_path": str(progress_path.as_posix()),
            },
        )
        overall_total = int(stage1_steps) + int(stage2_steps)
        _best_effort_write_progress(
            {
                "status": "finished",
                "stage": "completed",
                "started_at_utc": started_at,
                "finished_at_utc": finished_at_utc,
                "duration_sec": duration_sec,
                "overall": {
                    "timesteps_total": int(overall_total),
                    "timesteps_done": int(overall_total),
                    "percent": 100.0,
                },
                # Keep `stage_progress` populated after finishing so `show_rl_training_progress.py`
                # still prints meaningful totals instead of 0/0 (未知).
                "stage_progress": {
                    "timesteps_total": int(overall_total),
                    "timesteps_done": int(overall_total),
                    "percent": 100.0,
                    "eta_sec": 0,
                },
                "stages": {
                    "stage1": {"timesteps_total": int(stage1_steps), "timesteps_done": int(stage1_steps)},
                    "stage2": {"timesteps_total": int(stage2_steps), "timesteps_done": int(stage2_steps)},
                    "eval": {"episodes_total": int(eval_episodes), "episodes_done": int(eval_episodes)},
                },
                "artifact_id": str(artifact_id),
                "quality_gate_passed": bool(quality_passed),
                "evidence_gate": dict(evidence_gate),
                "promotion_decision": dict(promotion_decision),
                "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
            }
        )
        return {
            "success": True,
            "run_id": run_id,
            "trader_type": tt,
            "artifact_id": str(artifact_id),
            "manifest_path": str((run_dir / "manifest.json").as_posix()),
            "history_path": str(history_path.as_posix()),
            "metrics": {"eval": eval_metrics},
            "evidence_gate": dict(evidence_gate),
            "promotion_decision": dict(promotion_decision),
            "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
        }

    except Exception as exc:
        observation_runtime_consistency = meta.setdefault(
            "observation_runtime_consistency",
            {"status": "pending", "failure_reason": None, "entries": []},
        )
        if isinstance(observation_runtime_consistency, dict):
            observation_runtime_consistency["status"] = "failed"
            observation_runtime_consistency["failure_reason"] = str(exc)
        runtime_timing["failed_at_utc"] = _utc_now_iso()
        _record_timing("total_runtime", run_total_started)
        manifest.status = "failed"
        manifest.finished_at_utc = _utc_now_iso()
        manifest.error = str(exc)
        manifest.metadata = dict(meta)
        (run_dir / "manifest.json").write_text(
            json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        hist_entry = {
            "timestamp": manifest.finished_at_utc,
            "status": "failed",
            "trainer": "trader_rl_runtime",
            "trader_type": tt,
            "window_days": int(window),
            "as_of_date": as_of_date,
            "run_id": run_id,
            "run_dir": str(run_dir.as_posix()),
            "manifest_path": str((run_dir / "manifest.json").as_posix()),
            "error": str(exc),
            "selection": selection_fact,
            "metadata": meta,
        }
        try:
            _append_history(history_path=history_path, entry=hist_entry)
        except Exception:
            pass
        finished_at_utc = manifest.finished_at_utc
        duration_sec: int | None = None
        try:
            duration_sec = int(max(0.0, (datetime.utcnow() - started_at_dt).total_seconds()))
        except Exception:
            duration_sec = None

        best_effort_write_run_receipt(
            tool="rl_training_runtime",
            kind="trader_rl_training",
            stage="exception",
            receipt_id=receipt_id,
            payload={
                "run_id": run_id,
                "trader_type": tt,
                "status": "failed",
                "started_at_utc": started_at,
                "finished_at_utc": finished_at_utc,
                "duration_sec": duration_sec,
                "error": str(exc),
                "manifest_path": str((run_dir / "manifest.json").as_posix()),
                "progress_path": str(progress_path.as_posix()),
            },
        )
        overall_total = int(stage1_steps) + int(stage2_steps)
        _best_effort_write_progress(
            {
                "status": "failed",
                "stage": "exception",
                "started_at_utc": started_at,
                "finished_at_utc": finished_at_utc,
                "duration_sec": duration_sec,
                "overall": {
                    "timesteps_total": int(overall_total),
                    "timesteps_done": None,
                    "percent": None,
                },
                "stage_progress": {
                    "timesteps_total": None,
                    "timesteps_done": None,
                    "percent": None,
                    "eta_sec": None,
                },
                "error": str(exc),
            }
        )
        return {
            "success": False,
            "error": str(exc),
            "run_id": run_id,
            "trader_type": tt,
            "manifest_path": str((run_dir / "manifest.json").as_posix()),
            "history_path": str(history_path.as_posix()),
        }
    finally:
        seen_env_ids: set[int] = set()
        for env_obj in (env1, env2):
            if env_obj is None:
                continue
            env_id = id(env_obj)
            if env_id in seen_env_ids:
                continue
            seen_env_ids.add(env_id)
            try:
                env_obj.close()
            except Exception:
                pass


__all__ = ["run_scheduled_trader_rl_training_job", "TraderRLTrainingRunManifest"]
