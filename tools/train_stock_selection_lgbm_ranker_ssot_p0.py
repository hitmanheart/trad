#!/usr/bin/env python3
"""
文件路径：tools/train_stock_selection_lgbm_ranker_ssot_p0.py
文件名：train_stock_selection_lgbm_ranker_ssot_p0.py
文件职责：
- 用“只读本地 SSOT 快照”的方式训练阶段一的 LGBMRanker（截面排序选股模型）。
- 目标是为 SL vs LGBM 的周度对比提供一个“样本量足够大”的 LGBM 基线，避免因 candidate_history 太短而看不出差异。

设计约束（反脑裂）：
- 训练逻辑复用 SSOT：zservices/training/lgbm_training_runtime.py 内的实现；
- 输出模型与 manifest 落盘到 SSOT 约定目录（models/stock_selection_lgbm_ranker + runtime_data/stock_selection_lgbm_ranker）；
- 不改生产配置；不隐式下载数据。

用法（容器内，当前正式可跑口径）：
  docker compose exec -T scheduler sh -lc "cd /app && python tools/train_stock_selection_lgbm_ranker_ssot_p0.py --as-of-date 2026-02-11"

说明：
- 当前这条 `LGBM` 训练主链会先做 `stock_behavior` 区间 preflight，并可能补写 `trad_data/unified/derived/stock_behavior/`；
- 因此当前正式可跑容器应是 `scheduler`：它既有 `lightgbm`，又能写派生层；
- `scheduler_iofast` 目前更适合纯只读长跑；若后续把 `stock_behavior` preflight 与训练彻底拆开，再考虑把纯训练段迁回 `scheduler_iofast`。
"""

from __future__ import annotations

import argparse
import json
from datetime import date


def _as_bool(value: str | bool | None) -> bool:
    return str(value or "false").strip().lower() not in {"0", "false", "no", "off"}


def _split_csv(text: str) -> list[str]:
    return [x.strip().lower() for x in str(text or "").split(",") if x.strip()]


def main() -> int:
    from share.contracts.model_version_contracts import (
        STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED,
        STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE,
        STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED,
        STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS,
        STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX,
        STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN,
        STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS,
        STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS,
        STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS,
        STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
        validate_stock_selection_lgbm_formal_recipe,
    )

    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of-date", type=str, default="")
    ap.add_argument("--job-id", type=str, default="")
    ap.add_argument(
        "--trader-types",
        type=str,
        default="stable,trend,opportunistic",
        help="逗号分隔：stable,trend,opportunistic,explorer",
    )
    ap.add_argument("--risk-adjusted-label", type=str, default="true", help="true/false")
    ap.add_argument("--industry-neutral-label", type=str, default="true", help="true/false")
    ap.add_argument("--train-window-months", type=int, default=int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS))
    ap.add_argument("--val-window-months", type=int, default=int(STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS))
    ap.add_argument("--test-window-months", type=int, default=int(STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS))
    ap.add_argument(
        "--sample-time-decay-enabled",
        type=str,
        default="true" if bool(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED) else "false",
        help="true/false",
    )
    ap.add_argument(
        "--sample-time-decay-half-life-days",
        type=int,
        default=int(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS),
    )
    ap.add_argument(
        "--sample-time-decay-weight-min",
        type=float,
        default=float(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN),
    )
    ap.add_argument(
        "--sample-time-decay-weight-max",
        type=float,
        default=float(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX),
    )
    ap.add_argument(
        "--market-state-weight-enabled",
        type=str,
        default="true" if bool(STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED) else "false",
        help="true/false",
    )
    ap.add_argument(
        "--market-state-weight-profile",
        type=str,
        default=str(STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE),
    )
    ap.add_argument(
        "--training-profile-id",
        type=str,
        default="",
        help="留痕 ID；留空时按 contracts 默认值或按当前参数自动派生。",
    )
    ap.add_argument("--exclude-feature-groups", type=str, default="", help="可选：逗号分隔 source_provider 组名，用于 one-out/shrink 对照重训")
    ap.add_argument("--exclude-features", type=str, default="", help="可选：逗号分隔 feature_name，用于更细粒度 shrink 对照")
    ap.add_argument(
        "--new-feature-coverage-gate-mode",
        type=str,
        default="strict",
        help="新增特征覆盖率门模式：strict=正式硬门；repair_soft_drop=实验链路软降级并自动剔除空覆盖因子",
    )
    args = ap.parse_args()

    # Import inside main to keep tool import surface minimal.
    from config.path_manager import get_path_manager
    from zservices.training.lgbm_training_runtime import (
        _new_lgbm_job_id,
        _train_lgbm_ranker_models_from_ssot_daily_snapshots,
    )

    pm = get_path_manager()
    runtime_dir = pm.get_runtime_dir()
    model_dir = pm.get_model_dir()

    as_of = str(args.as_of_date).strip() or date.today().isoformat()
    job_id = str(args.job_id).strip() or f"p0_lgbm_ssot__{_new_lgbm_job_id()}"
    trader_types = _split_csv(args.trader_types)
    excluded_feature_groups = _split_csv(args.exclude_feature_groups)
    excluded_features = _split_csv(args.exclude_features)
    risk_adj = _as_bool(args.risk_adjusted_label or "true")
    ind_neu = _as_bool(args.industry_neutral_label or "true")
    sample_time_decay_enabled = _as_bool(args.sample_time_decay_enabled)
    market_state_weight_enabled = _as_bool(args.market_state_weight_enabled)
    training_profile_id = str(args.training_profile_id or "").strip() or None
    recipe_deviation = validate_stock_selection_lgbm_formal_recipe(
        {
            "train_window_months": int(args.train_window_months),
            "val_window_months": int(args.val_window_months),
            "test_window_months": int(args.test_window_months),
            "feature_warmup_trading_days": 80,
            "sample_time_decay_half_life_days": int(args.sample_time_decay_half_life_days),
            "training_profile_id": training_profile_id or STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
        }
    )
    if recipe_deviation:
        ap.error(recipe_deviation)

    res = _train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=as_of,
        job_id=job_id,
        trader_types=list(trader_types),
        risk_adjusted_label=bool(risk_adj),
        industry_neutral_label=bool(ind_neu),
        train_window_months=int(args.train_window_months),
        val_window_months=int(args.val_window_months),
        test_window_months=int(args.test_window_months),
        sample_time_decay_enabled=bool(sample_time_decay_enabled),
        sample_time_decay_half_life_days=int(args.sample_time_decay_half_life_days),
        sample_time_decay_weight_min=float(args.sample_time_decay_weight_min),
        sample_time_decay_weight_max=float(args.sample_time_decay_weight_max),
        market_state_weight_enabled=bool(market_state_weight_enabled),
        market_state_weight_profile=str(args.market_state_weight_profile or ""),
        training_profile_id=training_profile_id,
        excluded_feature_groups=list(excluded_feature_groups),
        excluded_features=list(excluded_features),
        new_feature_coverage_gate_mode=str(args.new_feature_coverage_gate_mode or "strict"),
    )

    # Print a compact, decision-friendly summary (avoid dumping full dataset_stats).
    models = res.get("models") if isinstance(res, dict) else None
    mlist = [x for x in (models or []) if isinstance(x, dict)] if isinstance(models, list) else []
    out = {
        "success": bool(res.get("success")) if isinstance(res, dict) else False,
        "error": str(res.get("error") or "") if isinstance(res, dict) else "unknown_error",
        "as_of_date": as_of,
        "job_id": job_id,
        "design_version": res.get("design_version") if isinstance(res, dict) else None,
        "feature_set_version": res.get("feature_set_version") if isinstance(res, dict) else None,
        "label_family_version": res.get("label_family_version") if isinstance(res, dict) else None,
        "training_profile_id": res.get("training_profile_id") if isinstance(res, dict) else None,
        "training_profile_source": res.get("training_profile_source") if isinstance(res, dict) else None,
        "training_parameter_snapshot": res.get("training_parameter_snapshot") if isinstance(res, dict) else None,
        "trader_types": list(trader_types),
        "excluded_feature_groups": list(excluded_feature_groups),
        "excluded_features": list(excluded_features),
        "new_feature_coverage_gate_mode": str(args.new_feature_coverage_gate_mode or "strict"),
        "risk_adjusted_label": bool(risk_adj),
        "industry_neutral_label": bool(ind_neu),
        "models": [
            {
                "trader_type": m.get("trader_type"),
                "success": bool(m.get("success")),
                "error": m.get("error"),
                "label_version": m.get("label_version"),
                "horizon_days": m.get("horizon_days"),
                "train_group_count": m.get("train_group_count"),
                "val_group_count": m.get("val_group_count"),
                "test_group_count": m.get("test_group_count"),
                "model_path": m.get("model_path"),
                "ranking_metrics": m.get("ranking_metrics"),
            }
            for m in mlist
        ],
        "manifest_path": res.get("manifest_path") if isinstance(res, dict) else None,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
