"""
文件路径：zservices/training/moe_training_runtime.py
文件名：moe_training_runtime.py
主要功能/职责：调度器 MoE 训练任务的 canonical 入口（同时产出“监督学习 baseline”的真实训练工件）。

约束：
- 严禁任何模拟/假数据进入训练样本、评估与落盘事实；
- 缺数据要么丢弃样本并计数，要么 fail-fast（明确错误）；
- 落盘仅写入轻量 manifest/history（不写入大体量中间数据）。
"""

from __future__ import annotations

import json
import logging
import math
import pickle
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
import time

import numpy as np
import pandas as pd

from config.path_manager import get_path_manager
from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_DESIGN_VERSION,
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION,
    STOCK_SELECTION_SUPERVISED_DESIGN_VERSION,
    STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION,
    STOCK_SELECTION_SUPERVISED_LABEL_VERSION,
)
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from share.utils.stock_selection_supervised_features import (
    build_supervised_features,
    build_open_to_open_return_label,
    get_default_lgbm_ranker_label_spec,
)
from share.utils.stock_selection_features_v2 import build_stock_selection_features_v2

logger = logging.getLogger(__name__)


def _emit_lgbm_ranker_progress(payload: dict[str, Any]) -> None:
    try:
        print("lgbm_ranker_progress", json.dumps(payload, ensure_ascii=False, sort_keys=True), flush=True)
    except Exception:
        return


@dataclass(frozen=True)
class _SelectionSample:
    as_of_date: str
    trader_type: str
    symbol: str
    used_moe: bool
    trace_id: str | None


def run_scheduled_moe_training_job(
    *,
    window_days: int | None = None,
    trigger_source: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """调度器入口：每周运行一次（或手动触发）。

    返回 dict 以兼容 scheduler_training_mixin 的 metadata 落盘与日志。
    """
    meta = dict(extra_metadata or {})
    window = int(window_days) if window_days is not None else 90
    trigger = str(trigger_source or "manual")

    pm = get_path_manager()
    runtime_dir = pm.get_runtime_dir()
    model_dir = pm.get_model_dir()

    job_id = meta.get("trace_id") or meta.get("workflow_id") or _new_job_id()
    now = datetime.now()
    as_of_date = str(meta.get("as_of_date") or date.today().isoformat())

    selection_samples, sample_stats = _load_selection_samples(
        runtime_dir=runtime_dir,
        window_days=window,
    )

    # 监督学习 baseline（真实标签/真实特征）
    sl_result = _train_supervised_baseline_models(
        samples=selection_samples,
        model_dir=model_dir,
        as_of_date=as_of_date,
        job_id=str(job_id),
    )
    lgbm_result_ssot = _train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=as_of_date,
        job_id=str(job_id),
    )
    lgbm_result_sel_hist = {"success": False, "error": "skipped(ssot_success)", "models": []}
    lgbm_result = lgbm_result_ssot
    # Fallback only when SSOT training is unavailable (e.g. missing snapshots).
    if not bool(lgbm_result_ssot.get("success")):
        lgbm_result_sel_hist = _train_lgbm_ranker_models_from_selection_history(
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            as_of_date=as_of_date,
            job_id=str(job_id),
            window_days=window,
        )
        lgbm_result = lgbm_result_sel_hist

    history_entry: dict[str, Any] = {
        "timestamp": now.isoformat(),
        "as_of_date": as_of_date,
        "job_id": str(job_id),
        "window_days": window,
        "trigger_source": trigger,
        "selection_record_count": int(sample_stats.get("selection_record_count", 0) or 0),
        "unique_symbols": int(sample_stats.get("unique_symbols", 0) or 0),
        "by_trader_counts": sample_stats.get("by_trader_counts", {}),
        "supervised": sl_result,
        "lgbm_ranker": lgbm_result,
        "lgbm_ranker_ssot": lgbm_result_ssot,
        "lgbm_ranker_selection_history": lgbm_result_sel_hist,
        "metadata": meta,
    }

    _append_history(runtime_dir=runtime_dir, entry=history_entry)

    ok = bool(sl_result.get("success"))
    ok = bool(sl_result.get("success")) and bool(lgbm_result.get("success"))
    error = str(sl_result.get("error") or "") if not bool(sl_result.get("success")) else str(lgbm_result.get("error") or "")
    return {
        "success": ok,
        "error": error if not ok else "",
        "window_days": window,
        "selection_record_count": history_entry["selection_record_count"],
        "sample_count": int(sl_result.get("total_samples", 0) or 0),
        "job_id": str(job_id),
        "as_of_date": as_of_date,
        "trigger_source": trigger,
        "history_path": str((_history_path(runtime_dir)).as_posix()),
        "supervised_models": sl_result.get("models", []),
        "lgbm_ranker_models": lgbm_result.get("models", []),
    }


def _try_get_local_stock_daily_max_date_yyyymmdd(*, runtime_dir: Path) -> str | None:
    """Best-effort derive max_date_global from local preflight SSOT; fallback to scanning snapshot filenames."""
    p = Path(runtime_dir) / "local_market_data_preflight_last.json"
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                mx = raw.get("max_date_global")
                if isinstance(mx, str) and len(mx) >= 8 and mx[:8].isdigit():
                    return mx[:8]
        except Exception:
            pass

    # Fallback: scan raw daily snapshot dir (facts-only; local filesystem only).
    try:
        pm = get_path_manager()
        raw_root = pm.get_data_dir("raw")
        daily_dir = Path(raw_root) / "stock" / "stock_daily" / "daily"
        if not daily_dir.exists():
            return None
        snaps = sorted([p for p in daily_dir.glob("*_stock_daily.csv") if p.name[:8].isdigit()], key=lambda x: x.name)
        if not snaps:
            return None
        return snaps[-1].name[:8]
    except Exception:
        return None


def _train_lgbm_ranker_models_from_ssot_daily_snapshots(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    job_id: str,
    trader_types: list[str] | None = None,
    risk_adjusted_label: bool = False,
    risk_adjusted_epsilon: float = 0.005,
    industry_neutral_label: bool = True,
) -> dict[str, Any]:
    """从 stock_daily/daily SSOT 重建历史截面，按 K7 切分训练 LGBMRanker（阶段一）。"""
    try:
        from lightgbm.sklearn import LGBMRanker
    except Exception as exc:  # pragma: no cover
        return {"success": False, "error": f"lightgbm_unavailable:{exc}", "models": []}

    try:
        from share.contracts.stock_selection_feature_supply_registry import get_stock_selection_feature_supply_registry
        from zservices.data.stock_behavior_runtime import (
            STOCK_BEHAVIOR_FEATURE_COLUMNS,
            ensure_stock_behavior_range_ready,
        )
        from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
            SharedTraderDatasetRequest,
            SSOTRankerDatasetConfig,
            build_ssot_ranker_datasets_shared_scan,
            evaluate_new_feature_coverage_gate,
        )
    except Exception as exc:
        return {"success": False, "error": f"dataset_service_unavailable:{exc}", "models": []}

    # 成本口径（SSOT）：优先读取统一配置 config.backtest，避免训练/回测口径漂移。
    try:
        from config.unified_config_v2 import get_backtest_config

        bt = get_backtest_config()
        commission = float(bt.commission)
        slippage = float(bt.slippage)
        cost_source = "ssot(config.backtest)"
    except Exception:
        commission = 0.0
        slippage = 0.0
        cost_source = "fallback(0)"

    entry_delay_days = 1
    # B1: per-trader horizon（对齐持仓语义；可被自进化校准工作项进一步优化）
    # 军师决策（fix-xuangu-2 实验）：stable 从 20 降到 12，用更接近“周调仓B”节奏的标签去训练，
    # 观察 stable 的 LGBM 在 deep backtest 上是否改善。
    TRADER_HORIZON = {"stable": 12, "trend": 10, "opportunistic": 5, "explorer": 5}
    target_encoding = "per_group_quantile_0_4"
    # 阶段 B（fix-ml-1）：默认训练 v5。
    # 人话：在 v4 基础上，正式把股性、市场环境、风险收益结构接进 LGBM 主链。
    design_version = STOCK_SELECTION_LGBM_DESIGN_VERSION
    feature_set_version = STOCK_SELECTION_LGBM_FEATURE_SET_VERSION
    label_family_version = STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION
    feature_cols = [
        # v2 (OHLCV)
        "atr_20d",
        "avg_amount_60d",
        "avg_volume_60d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "volatility_20d",
        # A1: fundamental (daily_basic snapshot)
        "pe_ttm",
        "pb",
        "ps_ttm",
        "dv_ttm",
        "turnover_rate_f",
        "total_mv_log",
        "circ_mv_log",
        # A2: industry
        "industry_code",
        # A3: margin
        "margin_balance_ratio",
        "margin_buy_chg_5d",
        # A4: fina_indicator (quarterly PIT)
        "roe",
        "gross_margin",
        "debt_to_assets",
        "ocf_to_or",
        "current_ratio",
        # v5: 趋势结构 / 风险收益比
        "ma_spread_5_20",
        "ma_spread_20_60",
        "trend_persistence_10d",
        "pullback_from_20d_high",
        "upside_capture_5d",
        "downside_capture_5d",
        "mfe_5d",
        "mae_5d",
        "profit_loss_asymmetry_5d",
        # v5: 板块热度 / 资金热度
        "sector_pct_change",
        "sector_turnover_rate",
        "sector_count",
        "industry_net_amount",
        "industry_net_amount_rate",
        "concept_net_amount",
        "concept_net_amount_rate",
        "sector_heat_level_code",
        "sector_heat_strength",
        "sector_heat_persistence",
        "sector_breadth_ratio",
        "sector_concentration_hhi",
        "industry_moneyflow_strength",
        "concept_moneyflow_strength",
        # v5: 市场阶段
        "market_environment_code",
        "market_env_confidence",
        "market_risk_level_code",
        "market_trend_direction_code",
        "market_trend_strength",
        "market_volatility_state_code",
        # v5: 股性
        "amplitude_mean_20d",
        "gap_up_freq_20d",
        "limit_up_like_freq_60d",
        "long_upper_shadow_freq_20d",
        "long_lower_shadow_freq_20d",
        "turnover_spike_freq_20d",
        "return_skew_20d",
        "crash_tail_ratio_20d",
    ]
    # fix-xuangu-2 DoD: "新增特征非 NaN 覆盖率门禁" uses v2 as the baseline reference.
    _BASE_V2_FEATURE_COLS = (
        "atr_20d",
        "avg_amount_60d",
        "avg_volume_60d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "volatility_20d",
    )
    _MIN_NEW_FEATURE_NON_NAN_RATIO = 0.50

    # Default trader types for the ranker training task (stage-1 scope).
    if trader_types is None:
        trader_types = ["stable", "trend", "opportunistic", "explorer"]
    trader_types = [str(x).lower().strip() for x in list(trader_types or []) if str(x).strip()]
    # Dedup but keep order deterministic.
    seen: set[str] = set()
    uniq_trader_types: list[str] = []
    for x in trader_types:
        if x in seen:
            continue
        seen.add(x)
        uniq_trader_types.append(x)
    trader_types = uniq_trader_types or ["stable"]

    mx = _try_get_local_stock_daily_max_date_yyyymmdd(runtime_dir=runtime_dir)
    if mx is None:
        return {"success": False, "error": "local_max_date_unknown", "models": []}

    out_dir = model_dir / "stock_selection_lgbm_ranker"
    out_dir.mkdir(parents=True, exist_ok=True)
    total_traders = int(len(trader_types))
    total_started_at = time.time()
    feature_supply_registry = get_stock_selection_feature_supply_registry(
        feature_set_version=feature_set_version,
    )

    trader_runtime_specs: dict[str, dict[str, Any]] = {}
    shared_requests: list[SharedTraderDatasetRequest] = []
    for tt in list(trader_types):
        tt = str(tt or "").lower().strip() or "stable"
        horizon_days = int(TRADER_HORIZON.get(tt, 5))
        label_spec = get_default_lgbm_ranker_label_spec(
            trader_type=tt,
            horizon_days=int(horizon_days),
            industry_neutral_label=bool(industry_neutral_label),
            epsilon=float(risk_adjusted_epsilon),
        )
        label_version = str(label_spec.get("label_version") or f"label_v6_raw_return_v1_h{horizon_days}")
        label_family = str(label_spec.get("label_family") or "raw_return_v1")
        label_epsilon = float(label_spec.get("label_epsilon") or risk_adjusted_epsilon)
        tail_risk_threshold = float(label_spec.get("tail_risk_threshold") or 0.08)

        # Gate TS1: embargo derived from max forward horizon / holding period.
        embargo_days = int(entry_delay_days + horizon_days)

        # K7 windows (month-based) + test end clamped to local max date.
        cfg = SSOTRankerDatasetConfig(
            label_version=label_version,
            label_family=label_family,
            entry_delay_days=entry_delay_days,
            horizon_days=horizon_days,
            commission=float(commission),
            slippage=float(slippage),
            risk_adjusted_label=bool(risk_adjusted_label),
            risk_adjusted_epsilon=float(label_epsilon),
            industry_neutral_label=bool(label_spec.get("industry_neutral_label", industry_neutral_label)),
            tail_risk_threshold=float(tail_risk_threshold),
            feature_set_version=feature_set_version,
            feature_cols=tuple(feature_cols),
            train_month_start=202211,
            train_month_end=202410,
            val_month_start=202411,
            val_month_end=202510,
            test_month_start=202511,
            test_month_end=int(mx[:6]),
            embargo_trading_days=int(embargo_days),
            start_yyyymmdd="20221101",
            end_yyyymmdd=str(mx),
        )
        trader_runtime_specs[tt] = {
            "cfg": cfg,
            "label_version": label_version,
            "label_family": label_family,
            "label_epsilon": float(label_epsilon),
            "tail_risk_threshold": float(tail_risk_threshold),
            "horizon_days": int(horizon_days),
            "label_spec": dict(label_spec),
        }
        shared_requests.append(
            SharedTraderDatasetRequest(
                trader_type=str(tt),
                cfg=cfg,
                encode_relevance=_encode_rank_labels_0_4,
            )
        )

    stock_behavior_feature_set = set(STOCK_BEHAVIOR_FEATURE_COLUMNS)
    stock_behavior_preflight: dict[str, Any] = {}
    if any(str(col) in stock_behavior_feature_set for col in feature_cols):
        range_start = min(str(spec["cfg"].start_yyyymmdd) for spec in trader_runtime_specs.values())
        range_end = max(str(spec["cfg"].end_yyyymmdd) for spec in trader_runtime_specs.values())
        _emit_lgbm_ranker_progress(
            {
                "job_id": str(job_id),
                "as_of_date": str(as_of_date),
                "trader_type": "shared",
                "trader_index": 0,
                "trader_total": int(total_traders),
                "phase": "stock_behavior_preflight_start",
                "phase_progress_pct": 0.0,
                "overall_progress_pct_est": 0.0,
                "elapsed_min": 0.0,
                "eta_min_est": None,
                "required_start_date": str(range_start),
                "required_end_date": str(range_end),
            }
        )
        stock_behavior_preflight = ensure_stock_behavior_range_ready(
            start_date=str(range_start),
            end_date=str(range_end),
            allow_refresh=True,
            refresh_reason="lgbm_training_preflight",
        )
        _emit_lgbm_ranker_progress(
            {
                "job_id": str(job_id),
                "as_of_date": str(as_of_date),
                "trader_type": "shared",
                "trader_index": 0,
                "trader_total": int(total_traders),
                "phase": "stock_behavior_preflight_done",
                "phase_progress_pct": 100.0,
                "overall_progress_pct_est": 2.0,
                "elapsed_min": round(float(max(0.0, time.time() - total_started_at) / 60.0), 2),
                "eta_min_est": None,
                "required_start_date": str(range_start),
                "required_end_date": str(range_end),
                "expected_days": int(stock_behavior_preflight.get("expected_days") or 0),
                "ready_days": int(stock_behavior_preflight.get("ready_days") or 0),
                "missing_days": int(stock_behavior_preflight.get("missing_days") or 0),
                "refreshed_days": int(stock_behavior_preflight.get("refreshed_days") or 0),
            }
        )
        if not bool(stock_behavior_preflight.get("success")):
            return {
                "success": False,
                "error": "stock_behavior_preflight_failed",
                "models": [],
                "design_version": design_version,
                "feature_set_version": feature_set_version,
                "label_family_version": label_family_version,
                "stock_behavior_preflight": dict(stock_behavior_preflight),
            }

    def _shared_progress_cb(evt: dict[str, Any]) -> None:
        phase_pct = float(evt.get("phase_progress_pct") or 0.0)
        total_elapsed = max(0.0, float(time.time() - total_started_at))
        overall_completion = max(0.0, min(0.70, float(phase_pct / 100.0 * 0.70)))
        total_eta = (
            float(total_elapsed / overall_completion * (1.0 - overall_completion))
            if overall_completion > 1e-6
            else None
        )
        _emit_lgbm_ranker_progress(
            {
                "job_id": str(job_id),
                "as_of_date": str(as_of_date),
                "trader_type": "shared",
                "trader_index": 0,
                "trader_total": int(total_traders),
                "phase": str(evt.get("phase") or "shared_dataset_build"),
                "snapshot_day_index": int(evt.get("snapshot_day_index") or 0),
                "snapshot_day_total": int(evt.get("snapshot_day_total") or 0),
                "snapshot_date": str(evt.get("snapshot_date") or ""),
                "groups_emitted": int(evt.get("groups_emitted") or 0),
                "phase_progress_pct": round(float(phase_pct), 2),
                "overall_progress_pct_est": round(float(overall_completion * 100.0), 2),
                "elapsed_min": round(float(total_elapsed / 60.0), 2),
                "eta_min_est": round(float(total_eta / 60.0), 2) if total_eta is not None else None,
            }
        )

    _emit_lgbm_ranker_progress(
        {
            "job_id": str(job_id),
            "as_of_date": str(as_of_date),
            "trader_type": "shared",
            "trader_index": 0,
            "trader_total": int(total_traders),
            "phase": "shared_dataset_build_start",
            "phase_progress_pct": 0.0,
            "overall_progress_pct_est": 0.0,
            "elapsed_min": 0.0,
            "eta_min_est": None,
        }
    )
    shared_parts_by_trader, shared_stats_by_trader = build_ssot_ranker_datasets_shared_scan(
        requests=shared_requests,
        progress_callback=_shared_progress_cb,
    )

    def _train_one(*, trader_type: str, trader_index: int) -> tuple[dict[str, Any], dict[str, Any] | None]:
        tt = str(trader_type or "").lower().strip() or "stable"
        trader_started_at = time.time()
        spec = dict(trader_runtime_specs.get(tt) or {})
        cfg = spec.get("cfg")
        label_version = str(spec.get("label_version") or "")
        label_family = str(spec.get("label_family") or "raw_return_v1")
        label_epsilon = float(spec.get("label_epsilon") or risk_adjusted_epsilon)
        tail_risk_threshold = float(spec.get("tail_risk_threshold") or 0.08)
        horizon_days = int(spec.get("horizon_days") or TRADER_HORIZON.get(tt, 5))
        label_spec = dict(spec.get("label_spec") or {})
        ds_stats = shared_stats_by_trader.get(tt)
        shared_parts = dict(shared_parts_by_trader.get(tt) or {})
        parts_X = shared_parts.get("parts_X") if isinstance(shared_parts.get("parts_X"), dict) else {"train": [], "val": [], "test": []}
        parts_y = shared_parts.get("parts_y") if isinstance(shared_parts.get("parts_y"), dict) else {"train": [], "val": [], "test": []}
        group_sizes = shared_parts.get("group_sizes") if isinstance(shared_parts.get("group_sizes"), dict) else {"train": [], "val": [], "test": []}
        if not bool((ds_stats or {}).get("success", True)):
            return (
                {
                    "trader_type": tt,
                    "success": False,
                    "error": str((ds_stats or {}).get("error") or "dataset_build_failed"),
                    "label_version": label_version,
                    "label_family": label_family,
                    "horizon_days": int(horizon_days),
                },
                ds_stats if isinstance(ds_stats, dict) else None,
            )

        if not group_sizes["train"] or not group_sizes["val"]:
            return (
                {
                    "trader_type": tt,
                    "success": False,
                    "error": "insufficient_groups_for_split",
                    "label_version": label_version,
                    "label_family": label_family,
                    "horizon_days": int(horizon_days),
                    "train_group_count": int(len(group_sizes["train"])),
                    "val_group_count": int(len(group_sizes["val"])),
                    "test_group_count": int(len(group_sizes["test"])),
                },
                ds_stats if isinstance(ds_stats, dict) else None,
            )

        X_train = np.vstack(parts_X["train"]).astype(float, copy=False)
        y_train = np.concatenate(parts_y["train"]).astype(int, copy=False)
        g_train = list(group_sizes["train"])

        X_val = np.vstack(parts_X["val"]).astype(float, copy=False)
        y_val = np.concatenate(parts_y["val"]).astype(int, copy=False)
        g_val = list(group_sizes["val"])

        # Data quality gate (fix-xuangu-2): new features must have enough coverage,
        # otherwise the training signal is dominated by missing values.
        try:
            dq_train = evaluate_new_feature_coverage_gate(
                X=X_train,
                feature_cols=tuple(cfg.feature_cols),
                base_feature_cols=tuple(_BASE_V2_FEATURE_COLS),
                min_non_nan_ratio=float(_MIN_NEW_FEATURE_NON_NAN_RATIO),
                feature_supply_registry=feature_supply_registry,
            )
            dq_val = evaluate_new_feature_coverage_gate(
                X=X_val,
                feature_cols=tuple(cfg.feature_cols),
                base_feature_cols=tuple(_BASE_V2_FEATURE_COLS),
                min_non_nan_ratio=float(_MIN_NEW_FEATURE_NON_NAN_RATIO),
                feature_supply_registry=feature_supply_registry,
            )
            data_quality = {"train": dict(dq_train), "val": dict(dq_val)}
        except Exception as exc:
            data_quality = {"error": f"data_quality_gate_eval_failed:{exc}"}

        # Fail-fast on train split (the model is trained on train; train coverage is the hard requirement).
        if isinstance(data_quality, dict) and isinstance(data_quality.get("train"), dict):
            if not bool(data_quality["train"].get("passed", False)):
                return (
                    {
                        "trader_type": tt,
                        "success": False,
                        "error": "data_quality_gate_failed:new_features_insufficient_coverage",
                        "label_version": label_version,
                        "label_family": label_family,
                        "horizon_days": int(horizon_days),
                        "train_group_count": int(len(g_train)),
                        "val_group_count": int(len(g_val)),
                        "test_group_count": int(len(group_sizes["test"])),
                        "data_quality": dict(data_quality),
                    },
                    ds_stats if isinstance(ds_stats, dict) else None,
                )

        fit_started_at = time.time()
        total_elapsed_before_fit = max(0.0, float(fit_started_at - total_started_at))
        fit_start_completion = 0.70 + (float(trader_index) - 1.0) / max(1.0, float(total_traders)) * 0.25
        fit_start_completion = max(0.0, min(0.999, fit_start_completion))
        fit_start_eta = (
            float(total_elapsed_before_fit / fit_start_completion * (1.0 - fit_start_completion))
            if fit_start_completion > 1e-6
            else None
        )
        _emit_lgbm_ranker_progress(
            {
                "job_id": str(job_id),
                "as_of_date": str(as_of_date),
                "trader_type": str(tt),
                "trader_index": int(trader_index),
                "trader_total": int(total_traders),
                "phase": "model_fit_start",
                "phase_progress_pct": 0.0,
                "overall_progress_pct_est": round(float(fit_start_completion * 100.0), 2),
                "elapsed_min": round(float(total_elapsed_before_fit / 60.0), 2),
                "eta_min_est": round(float(fit_start_eta / 60.0), 2) if fit_start_eta is not None else None,
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
            }
        )
        model = LGBMRanker(
            objective="lambdarank",
            n_estimators=400,
            learning_rate=0.05,
            num_leaves=63,
            subsample=0.9,
            colsample_bytree=0.9,
            random_state=42,
        )
        model.fit(
            X_train,
            y_train,
            group=g_train,
            eval_set=[(X_val, y_val)],
            eval_group=[g_val],
            eval_at=[5, 10],
        )
        fit_elapsed = max(0.0, float(time.time() - fit_started_at))
        total_elapsed_after_fit = max(0.0, float(time.time() - total_started_at))
        fit_done_completion = 0.70 + float(trader_index) / max(1.0, float(total_traders)) * 0.25
        fit_done_completion = max(0.0, min(0.999, fit_done_completion))
        fit_done_eta = (
            float(total_elapsed_after_fit / fit_done_completion * (1.0 - fit_done_completion))
            if fit_done_completion > 1e-6
            else None
        )
        _emit_lgbm_ranker_progress(
            {
                "job_id": str(job_id),
                "as_of_date": str(as_of_date),
                "trader_type": str(tt),
                "trader_index": int(trader_index),
                "trader_total": int(total_traders),
                "phase": "model_fit_done",
                "phase_progress_pct": 100.0,
                "overall_progress_pct_est": round(float(fit_done_completion * 100.0), 2),
                "elapsed_min": round(float(total_elapsed_after_fit / 60.0), 2),
                "eta_min_est": round(float(fit_done_eta / 60.0), 2) if fit_done_eta is not None else None,
                "fit_elapsed_min": round(float(fit_elapsed / 60.0), 2),
            }
        )

        # 可执行排序质量指标（SSOT）：优先取 LightGBM 训练过程的 ndcg@10；拿不到再回退为自算。
        ranking_metrics: dict[str, Any] = {}
        try:
            ev = getattr(model, "evals_result_", None) or {}
            v0 = (ev or {}).get("valid_0") or (ev or {}).get("eval") or {}
            ndcg10 = None
            for k in ("ndcg@10", "ndcg@10.0"):
                if k in v0 and isinstance(v0.get(k), list) and v0.get(k):
                    ndcg10 = float(v0[k][-1])
                    break
            if ndcg10 is not None:
                ranking_metrics["val_ndcg@10"] = float(ndcg10)
                ranking_metrics["source"] = "lightgbm.evals_result_"
        except Exception:
            ranking_metrics = {}
        if "val_ndcg@10" not in ranking_metrics:
            try:
                scores = model.predict(X_val)

                def _ndcg_at_k(rels: list[int], preds: list[float], k: int = 10) -> float:
                    order = list(sorted(range(len(preds)), key=lambda i: float(preds[i]), reverse=True))
                    k2 = int(min(max(1, k), len(order)))
                    dcg = 0.0
                    for rank, i in enumerate(order[:k2], start=1):
                        dcg += (2.0 ** float(rels[i]) - 1.0) / math.log2(float(rank) + 1.0)
                    ideal = sorted([float(r) for r in rels], reverse=True)
                    idcg = 0.0
                    for rank, r in enumerate(ideal[:k2], start=1):
                        idcg += (2.0 ** float(r) - 1.0) / math.log2(float(rank) + 1.0)
                    return float(dcg / idcg) if idcg > 0.0 else 0.0

                idx = 0
                ndcgs: list[float] = []
                for sz in g_val:
                    sz2 = int(sz)
                    rels = [int(x) for x in y_val[idx : idx + sz2].tolist()]
                    preds = [float(x) for x in scores[idx : idx + sz2].tolist()]
                    ndcgs.append(_ndcg_at_k(rels, preds, k=10))
                    idx += sz2
                ranking_metrics["val_ndcg@10"] = float(sum(ndcgs) / max(1, len(ndcgs)))
                ranking_metrics["source"] = "self_calc(pred+group)"
            except Exception:
                pass

        model_path = out_dir / f"{tt}__{job_id}.pkl"
        with model_path.open("wb") as f:
            pickle.dump(
                {
                    "model": model,
                    "trader_type": tt,
                    "feature_cols": list(cfg.feature_cols),
                    "design_version": design_version,
                    "feature_set_version": feature_set_version,
                    "label_family_version": label_family_version,
                    "industry_code_map": (ds_stats or {}).get("industry_code_map", {}),
                    "trained_at": datetime.now().isoformat(),
                    "label_version": label_version,
                    "label_family": label_family,
                    "risk_adjusted_label": bool(risk_adjusted_label),
                    "risk_adjusted_epsilon": float(label_epsilon),
                    "tail_risk_threshold": float(tail_risk_threshold),
                    "entry_delay_days": entry_delay_days,
                    "horizon_days": horizon_days,
                    "commission": commission,
                    "slippage": slippage,
                    "cost_model_source": cost_source,
                    "target_encoding": target_encoding,
                    "group_key": "as_of_date",
                    "dataset_source": "ssot_stock_daily_daily_snapshots",
                    "train_group_count": int(len(g_train)),
                    "val_group_count": int(len(g_val)),
                    "test_group_count": int(len(group_sizes["test"])),
                    "ranking_metrics": dict(ranking_metrics),
                    "data_quality": dict(data_quality) if isinstance(data_quality, dict) else {},
                },
                f,
            )

        return (
            {
                "trader_type": tt,
                "success": True,
                "error": "",
                "model_path": str(model_path.as_posix()),
                "label_version": label_version,
                "label_family": label_family,
                "risk_adjusted_label": bool(risk_adjusted_label),
                "risk_adjusted_epsilon": float(label_epsilon),
                "industry_neutral_label": bool(label_spec.get("industry_neutral_label", industry_neutral_label)),
                "tail_risk_threshold": float(tail_risk_threshold),
                "entry_delay_days": entry_delay_days,
                "horizon_days": horizon_days,
                "commission": commission,
                "slippage": slippage,
                "cost_model_source": cost_source,
                "target_encoding": target_encoding,
                "group_key": "as_of_date",
                "design_version": design_version,
                "label_family_version": label_family_version,
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
                "test_group_count": int(len(group_sizes["test"])),
                "dataset_source": "ssot_stock_daily_daily_snapshots",
                "ranking_metrics": dict(ranking_metrics),
                "data_quality": dict(data_quality) if isinstance(data_quality, dict) else {},
            },
            ds_stats if isinstance(ds_stats, dict) else None,
        )

    models: list[dict[str, Any]] = []
    ds_by_trader: dict[str, Any] = {}
    for idx, tt in enumerate(list(trader_types), start=1):
        m, ds_stats = _train_one(trader_type=str(tt), trader_index=int(idx))
        models.append(dict(m))
        if isinstance(ds_stats, dict):
            ds_by_trader[str(tt)] = ds_stats

    manifest_dir = Path(runtime_dir) / "stock_selection_lgbm_ranker"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{as_of_date}_lgbm_ranker_manifest__{job_id}.json"
    manifest_path.write_text(
        json.dumps(
            {
                "timestamp": datetime.now().isoformat(),
                "as_of_date": as_of_date,
                "job_id": job_id,
                "design_version": design_version,
                "feature_set_version": feature_set_version,
                "label_family_version": label_family_version,
                "feature_cols": list(feature_cols),
                "risk_adjusted_label": bool(risk_adjusted_label),
                "risk_adjusted_epsilon": float(risk_adjusted_epsilon),
                "industry_neutral_label": bool(industry_neutral_label),
                "stock_behavior_preflight": dict(stock_behavior_preflight),
                "label_family_by_trader": {
                    str(m.get("trader_type") or ""): str(m.get("label_family") or "")
                    for m in models
                    if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
                },
                "trader_types": list(trader_types),
                "training_env_ready": True,
                "training_env_status": "ready",
                "label_version_by_trader": {
                    str(m.get("trader_type") or ""): str(m.get("label_version") or "")
                    for m in models
                    if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
                },
                "horizon_days_by_trader": {
                    str(m.get("trader_type") or ""): int(m.get("horizon_days"))
                    for m in models
                    if isinstance(m, dict)
                    and str(m.get("trader_type") or "").strip()
                    and m.get("horizon_days") is not None
                },
                "models": models,
                "dataset_stats_by_trader": ds_by_trader,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    ok = [m for m in models if bool(m.get("success"))]
    err = [m for m in models if not bool(m.get("success"))]
    # Facts-only: treat "any_success" as success to avoid incorrectly triggering fallback training.
    return {
        "success": bool(ok),
        "error": "" if (bool(ok) and not bool(err)) else ("partial_failure" if ok else "all_failed"),
        "models": models,
        "manifest_path": str(manifest_path.as_posix()),
        "design_version": design_version,
        "feature_set_version": feature_set_version,
        "label_family_version": label_family_version,
        "dataset_stats_by_trader": ds_by_trader,
        "stock_behavior_preflight": dict(stock_behavior_preflight),
    }


def _history_path(runtime_dir: Path) -> Path:
    return runtime_dir / "moe_training_history.json"


def _append_history(*, runtime_dir: Path, entry: dict[str, Any]) -> None:
    path = _history_path(runtime_dir)
    path.parent.mkdir(parents=True, exist_ok=True)

    history: list[dict[str, Any]] = []
    if path.exists():
        try:
            history_raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(history_raw, list):
                history = [x for x in history_raw if isinstance(x, dict)]
        except Exception:
            history = []

    history.append(entry)
    # 控制体积：保留最近 100 条
    if len(history) > 100:
        history = history[-100:]

    path.write_text(
        json.dumps(history, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _new_job_id() -> str:
    return datetime.now().strftime("moe_train_%Y%m%d_%H%M%S")


def _iter_selection_snapshot_paths(runtime_dir: Path) -> list[Path]:
    # runtime_data/stock_selection_history + cache/runtime_data/stock_selection_history
    runtime_history = runtime_dir / "stock_selection_history"
    cache_history = runtime_dir.parent / "cache" / "runtime_data" / "stock_selection_history"

    paths: list[Path] = []
    for base in (runtime_history, cache_history):
        if base.exists() and base.is_dir():
            paths.extend(sorted(base.glob("*_stock_selection_by_trader.json")))

    # 去重（同名双写）
    seen: set[str] = set()
    uniq: list[Path] = []
    for p in paths:
        key = p.name
        if key in seen:
            continue
        seen.add(key)
        uniq.append(p)
    return uniq


def _load_selection_samples(*, runtime_dir: Path, window_days: int) -> tuple[list[_SelectionSample], dict[str, Any]]:
    """从历史快照中构造训练样本列表（仅使用真实落盘的选股结果）。"""
    cutoff = date.today() - timedelta(days=int(window_days))

    samples: list[_SelectionSample] = []
    by_trader_counts: dict[str, int] = {}
    symbols: set[str] = set()

    for path in _iter_selection_snapshot_paths(runtime_dir):
        # 文件名以 YYYY-MM-DD_ 开头
        as_of = path.name.split("_", 1)[0]
        try:
            as_of_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
        except Exception:
            continue
        if as_of_dt < cutoff:
            continue

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue

        if not isinstance(payload, dict):
            continue
        by_trader = payload.get("stock_selection_by_trader")
        if not isinstance(by_trader, dict):
            continue

        for trader_type, item in by_trader.items():
            tt = str(trader_type).lower()
            if not isinstance(item, dict):
                continue
            selected = item.get("selected_symbols")
            if not isinstance(selected, list):
                continue
            used_moe = bool(item.get("used_moe", False))
            trace_id = item.get("trace_id")
            trace_id_str = str(trace_id) if trace_id is not None else None

            for sym in selected:
                symbol = str(sym).strip()
                if not symbol:
                    continue
                samples.append(
                    _SelectionSample(
                        as_of_date=as_of,
                        trader_type=tt,
                        symbol=symbol,
                        used_moe=used_moe,
                        trace_id=trace_id_str,
                    )
                )
                symbols.add(symbol)
                by_trader_counts[tt] = by_trader_counts.get(tt, 0) + 1

    stats = {
        "selection_record_count": len(samples),
        "unique_symbols": len(symbols),
        "by_trader_counts": by_trader_counts,
    }
    return samples, stats


def _normalise_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    work = df.copy()
    if "symbol" in work.columns:
        # 上游可能返回多标的，尽力保持单标的数据由调用方过滤；此处不强制过滤
        work["symbol"] = work["symbol"].astype(str)
    if "date" in work.columns:
        work["date"] = pd.to_datetime(work["date"], errors="coerce")
        work = work.dropna(subset=["date"]).set_index("date")
    elif "trade_date" in work.columns:
        work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
        work = work.dropna(subset=["trade_date"]).set_index("trade_date")
    elif "timestamp" in work.columns:
        work["timestamp"] = pd.to_datetime(work["timestamp"], errors="coerce")
        work = work.dropna(subset=["timestamp"]).set_index("timestamp")
    else:
        if not isinstance(work.index, pd.DatetimeIndex):
            return pd.DataFrame()

    try:
        work.index = pd.to_datetime(work.index, errors="coerce").normalize()
        work = work[~work.index.isna()]
    except Exception:
        return pd.DataFrame()

    for col in ("close", "volume"):
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")

    work = work.dropna(subset=["close"])
    work = work.sort_index()
    return work


def _build_features_and_label(
    *,
    symbol: str,
    as_of_date: str,
    horizon_days: int,
    lookback_days: int,
    commission: float,
    slippage: float,
) -> tuple[dict[str, float], float] | None:
    """从真实行情构造 (features, label)。返回 None 表示缺数据应丢弃。"""
    mgr = get_local_unified_data_manager()
    base_dt = datetime.strptime(as_of_date, "%Y-%m-%d").date()
    start = (base_dt - timedelta(days=lookback_days + 20)).isoformat()
    end = (base_dt + timedelta(days=horizon_days + 30)).isoformat()

    raw = mgr.get_stock_data(symbol=symbol, start_date=start, end_date=end)
    if not isinstance(raw, pd.DataFrame) or raw.empty:
        return None
    feats = build_supervised_features(ohlcv_df=raw, as_of_date=as_of_date)
    if feats is None:
        return None
    # SSOT label (stage-1): executable open->open (T+1 entry).
    y = build_open_to_open_return_label(
        ohlcv_df=raw,
        as_of_date=as_of_date,
        entry_delay_days=1,
        horizon_days=int(horizon_days),
        commission=float(commission),
        slippage=float(slippage),
    )
    if y is None:
        return None
    return feats, float(y)


def _train_supervised_baseline_models(
    *,
    samples: list[_SelectionSample],
    model_dir: Path,
    as_of_date: str,
    job_id: str,
) -> dict[str, Any]:
    """训练每个 trader_type 一套可解释 baseline（Ridge）。"""
    if not samples:
        return {"success": False, "error": "no_selection_samples", "models": []}

    try:
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except Exception as exc:  # pragma: no cover
        return {"success": False, "error": f"sklearn_unavailable:{exc}", "models": []}

    # 成本口径（长期 SSOT）：优先读取统一配置 config.backtest，避免训练/回测口径漂移。
    try:
        from config.unified_config_v2 import get_backtest_config

        bt = get_backtest_config()
        commission = float(bt.commission)
        slippage = float(bt.slippage)
    except Exception:
        # 保持训练可运行：异常时回退为 0 成本（并在训练产物里暴露口径问题）。
        commission = 0.0
        slippage = 0.0
    horizon_days = 5
    lookback_days = 90

    by_trader: dict[str, list[_SelectionSample]] = {}
    for s in samples:
        by_trader.setdefault(s.trader_type, []).append(s)

    trained: list[dict[str, Any]] = []
    total_samples = 0

    for trader_type, items in sorted(by_trader.items()):
        rows: list[dict[str, Any]] = []
        y_list: list[float] = []

        drop_reasons: dict[str, int] = {}
        for it in items:
            built = _build_features_and_label(
                symbol=it.symbol,
                as_of_date=it.as_of_date,
                horizon_days=horizon_days,
                lookback_days=lookback_days,
                commission=commission,
                slippage=slippage,
            )
            if built is None:
                drop_reasons["missing_data"] = drop_reasons.get("missing_data", 0) + 1
                continue
            feats, y = built
            row = dict(feats)
            row["as_of_date"] = it.as_of_date
            row["symbol"] = it.symbol
            rows.append(row)
            y_list.append(float(y))

        if not rows:
            trained.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "no_trainable_rows",
                    "drop_reasons": drop_reasons,
                }
            )
            continue

        df = pd.DataFrame(rows)
        # 时间切分：最后 20% 作为验证
        df = df.sort_values(["as_of_date", "symbol"], ascending=[True, True])
        y_arr = np.asarray(y_list, dtype=float)

        feature_cols = ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d"]
        X = df[feature_cols].to_numpy(dtype=float)
        if X.shape[0] != y_arr.shape[0]:
            trained.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "shape_mismatch",
                    "row_count": int(X.shape[0]),
                    "label_count": int(y_arr.shape[0]),
                }
            )
            continue

        n = int(X.shape[0])
        split = max(1, int(n * 0.8))
        X_train, y_train = X[:split], y_arr[:split]
        X_val, y_val = X[split:], y_arr[split:]

        pipe = Pipeline(
            steps=[
                ("scaler", StandardScaler(with_mean=True, with_std=True)),
                ("model", Ridge(alpha=1.0)),
            ]
        )
        pipe.fit(X_train, y_train)

        # 评估（轻量）
        y_pred = pipe.predict(X_val) if len(y_val) > 0 else np.asarray([], dtype=float)
        r2 = float(np.corrcoef(y_val, y_pred)[0, 1] ** 2) if len(y_val) >= 2 else 0.0

        out_dir = model_dir / "stock_selection_supervised"
        out_dir.mkdir(parents=True, exist_ok=True)
        model_path = out_dir / f"{trader_type}__{job_id}.pkl"
        with model_path.open("wb") as f:
            pickle.dump(
                {
                    "pipeline": pipe,
                    "feature_cols": feature_cols,
                    "trained_at": datetime.now().isoformat(),
                    "trader_type": trader_type,
                    "horizon_days": horizon_days,
                    "commission": commission,
                    "slippage": slippage,
                },
                f,
            )

        trained.append(
            {
                "trader_type": trader_type,
                "success": True,
                "row_count": int(n),
                "train_count": int(len(y_train)),
                "val_count": int(len(y_val)),
                "r2_proxy": float(r2),
                "feature_cols": feature_cols,
                "model_path": str(model_path.as_posix()),
                "drop_reasons": drop_reasons,
            }
        )
        total_samples += int(n)

    # 写入轻量 manifest（便于回放/审计）
    pm = get_path_manager()
    runtime_dir = pm.get_runtime_dir()
    manifest_dir = runtime_dir / "stock_selection_supervised"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{as_of_date}_supervised_manifest__{job_id}.json"
    manifest_path.write_text(
        json.dumps(
            {
                "timestamp": datetime.now().isoformat(),
                "as_of_date": as_of_date,
                "job_id": job_id,
                "design_version": STOCK_SELECTION_SUPERVISED_DESIGN_VERSION,
                "feature_set_version": STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION,
                "label_version": STOCK_SELECTION_SUPERVISED_LABEL_VERSION,
                "horizon_days": horizon_days,
                "commission": commission,
                "slippage": slippage,
                "total_samples": total_samples,
                "models": trained,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    any_ok = any(bool(m.get("success")) for m in trained)
    return {
        "success": any_ok,
        "error": "" if any_ok else "no_models_trained",
        "total_samples": total_samples,
        "manifest_path": str(manifest_path.as_posix()),
        "models": trained,
    }


def _encode_rank_labels_0_4(vals: list[float]) -> list[int]:
    """Encode float labels into integer bins [0..4] preserving ordering.

    Motivation: LightGBM Ranker (lambdarank) requires integer relevance labels.
    We intentionally keep the bin count small to avoid having to configure label_gain.
    """
    n = int(len(vals))
    if n <= 0:
        return []
    if n == 1:
        return [0]
    # Stable tie-breaking: rank by (value, original_index).
    order = sorted(range(n), key=lambda i: (float(vals[i]), int(i)))
    out = [0] * n
    denom = float(max(1, n - 1))
    for rank_pos, idx in enumerate(order):
        q = float(rank_pos) / denom  # 0..1
        out[idx] = int(min(4, max(0, int(q * 4.0 + 1e-9))))
    return out


def _train_lgbm_ranker_models_from_selection_history(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    job_id: str,
    window_days: int,
) -> dict[str, Any]:
    """从 stock_selection_history 快照训练 LGBMRanker（截面排序，按交易日分组）。"""
    try:
        from lightgbm.sklearn import LGBMRanker
    except Exception as exc:  # pragma: no cover
        return {"success": False, "error": f"lightgbm_unavailable:{exc}", "models": []}

    # 成本口径（SSOT）：优先读取统一配置 config.backtest，避免训练/回测口径漂移。
    try:
        from config.unified_config_v2 import get_backtest_config

        bt = get_backtest_config()
        commission = float(bt.commission)
        slippage = float(bt.slippage)
    except Exception:
        commission = 0.0
        slippage = 0.0

    entry_delay_days = 1
    horizon_days = 5
    label_version = "label_v2_open_open_h5"
    # LightGBM ranking objective expects integer relevance labels (>=0).
    # We compute float returns (open->open, net of costs) as the "true" label,
    # then encode per-day (group) into small integer bins [0..4] (facts-only encoding).
    target_encoding = "per_group_quantile_0_4"

    # 近似 embargo（按 group 数做薄保护；更严格的 purged split/embargo 口径见 `MY/fix-xuangu-2-archived-20260217.md` 的 K7 说明）
    embargo_groups = int(entry_delay_days + horizon_days)

    cutoff = date.today() - timedelta(days=int(window_days))
    mgr = get_local_unified_data_manager()

    # --- Build groups by as_of_date (each day is one query group) ---
    groups: list[tuple[str, list[str]]] = []
    for path in _iter_selection_snapshot_paths(runtime_dir):
        as_of = path.name.split("_", 1)[0]
        try:
            as_of_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
        except Exception:
            continue
        if as_of_dt < cutoff:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        cand = payload.get("candidate_universe_tradable") or payload.get("candidate_universe")
        if not isinstance(cand, list):
            continue
        syms = [str(x).strip() for x in cand if str(x).strip()]
        if len(syms) < 2:
            continue
        groups.append((as_of, syms[:200]))  # cap for tractability

    if not groups:
        return {"success": False, "error": "no_candidate_universe_groups", "models": []}

    groups.sort(key=lambda x: x[0])

    rows: list[dict[str, Any]] = []
    y_list: list[int] = []
    group_sizes: list[int] = []
    drop_reasons: dict[str, int] = {}

    for as_of, syms in groups:
        n0 = 0
        tmp_rows: list[dict[str, Any]] = []
        tmp_y_float: list[float] = []
        base_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
        start = (base_dt - timedelta(days=120)).isoformat()
        end = (base_dt + timedelta(days=horizon_days + entry_delay_days + 30)).isoformat()

        for sym in syms:
            try:
                raw = mgr.get_stock_data(symbol=str(sym), start_date=start, end_date=end)
            except Exception:
                raw = None
            if raw is None or getattr(raw, "empty", True):
                drop_reasons["missing_data"] = drop_reasons.get("missing_data", 0) + 1
                continue

            feats = build_stock_selection_features_v2(ohlcv_df=raw, as_of_date=as_of)
            if feats is None:
                drop_reasons["missing_features"] = drop_reasons.get("missing_features", 0) + 1
                continue

            y = build_open_to_open_return_label(
                ohlcv_df=raw,
                as_of_date=as_of,
                entry_delay_days=entry_delay_days,
                horizon_days=horizon_days,
                commission=float(commission),
                slippage=float(slippage),
            )
            if y is None:
                drop_reasons["missing_label"] = drop_reasons.get("missing_label", 0) + 1
                continue

            row = dict(feats)
            row["as_of_date"] = as_of
            row["symbol"] = str(sym)
            tmp_rows.append(row)
            tmp_y_float.append(float(y))
            n0 += 1

        # Ranker needs group size >= 2
        if n0 >= 2:
            rows.extend(tmp_rows)
            y_list.extend(_encode_rank_labels_0_4(tmp_y_float))
            group_sizes.append(int(n0))
        else:
            drop_reasons["group_too_small"] = drop_reasons.get("group_too_small", 0) + 1

    if not group_sizes:
        return {"success": False, "error": "no_trainable_groups", "models": [], "drop_reasons": drop_reasons}

    df = pd.DataFrame(rows)
    y_arr = np.asarray(y_list, dtype=int)

    feature_cols = sorted([c for c in df.columns if c not in {"as_of_date", "symbol"}])
    X_all = df[feature_cols].to_numpy(dtype=float)
    if X_all.shape[0] != y_arr.shape[0]:
        return {"success": False, "error": "shape_mismatch", "models": []}

    n_groups = int(len(group_sizes))
    split = max(1, int(n_groups * 0.8))
    train_groups = max(0, split - embargo_groups)
    if train_groups <= 0:
        train_groups = max(1, split)
    if split >= n_groups:
        split = max(1, n_groups - 1)

    # cumulative offsets
    offsets = [0]
    for g in group_sizes:
        offsets.append(offsets[-1] + int(g))

    train_end = offsets[train_groups]
    val_start = offsets[split]
    val_end = offsets[-1]

    X_train = X_all[:train_end]
    y_train = y_arr[:train_end]
    g_train = group_sizes[:train_groups]

    X_val = X_all[val_start:val_end]
    y_val = y_arr[val_start:val_end]
    g_val = group_sizes[split:]

    if len(g_train) < 1 or len(g_val) < 1:
        return {"success": False, "error": "insufficient_groups_for_split", "models": [], "group_count": n_groups}

    model = LGBMRanker(
        objective="lambdarank",
        n_estimators=300,
        learning_rate=0.05,
        num_leaves=63,
        subsample=0.9,
        colsample_bytree=0.9,
        random_state=42,
    )
    # LightGBM sklearn API signature varies across versions; do not pass unsupported kwargs (e.g. verbose).
    # We keep eval_set so training can early-diagnose obvious issues, but rely on default logging behavior.
    model.fit(
        X_train,
        y_train,
        group=g_train,
        eval_set=[(X_val, y_val)],
        eval_group=[g_val],
        eval_at=[5, 10],
    )

    out_dir = model_dir / "stock_selection_lgbm_ranker"
    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = out_dir / f"default__{job_id}.pkl"
    with model_path.open("wb") as f:
        pickle.dump(
            {
                "model": model,
                "feature_cols": feature_cols,
                "trained_at": datetime.now().isoformat(),
                "label_version": label_version,
                "entry_delay_days": entry_delay_days,
                "horizon_days": horizon_days,
                "commission": commission,
                "slippage": slippage,
                "target_encoding": target_encoding,
                "group_key": "as_of_date",
                "group_count": int(n_groups),
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
                "drop_reasons": drop_reasons,
            },
            f,
        )

    manifest_dir = runtime_dir / "stock_selection_lgbm_ranker"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{as_of_date}_lgbm_ranker_manifest__{job_id}.json"
    manifest_path.write_text(
        json.dumps(
            {
                "timestamp": datetime.now().isoformat(),
                "as_of_date": as_of_date,
                "job_id": job_id,
                "training_env_ready": True,
                "training_env_status": "ready",
                "label_version": label_version,
                "entry_delay_days": entry_delay_days,
                "horizon_days": horizon_days,
                "commission": commission,
                "slippage": slippage,
                "target_encoding": target_encoding,
                "group_key": "as_of_date",
                "group_count": int(n_groups),
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
                "feature_cols": feature_cols,
                "model_path": str(model_path.as_posix()),
                "drop_reasons": drop_reasons,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    return {
        "success": True,
        "error": "",
        "models": [
            {
                "trader_type": "default",
                "success": True,
                "model_path": str(model_path.as_posix()),
                "label_version": label_version,
                "feature_cols": feature_cols,
                "group_key": "as_of_date",
                "group_count": int(n_groups),
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
                "drop_reasons": drop_reasons,
            }
        ],
        "manifest_path": str(manifest_path.as_posix()),
    }
