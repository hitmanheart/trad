#!/usr/bin/env python3
"""
文件路径：tools/train_stock_selection_lgbm_ranker_ssot_p0.py
文件名：train_stock_selection_lgbm_ranker_ssot_p0.py
文件职责：
- 用“只读本地 SSOT 快照”的方式训练阶段一的 LGBMRanker（截面排序选股模型）。
- 目标是为 SL vs LGBM 的周度对比提供一个“样本量足够大”的 LGBM 基线，避免因 candidate_history 太短而看不出差异。

设计约束（反脑裂）：
- 训练逻辑复用 SSOT：zservices/training/moe_training_runtime.py 内的实现；
- 输出模型与 manifest 落盘到 SSOT 约定目录（models/stock_selection_lgbm_ranker + runtime_data/stock_selection_lgbm_ranker）；
- 不改生产配置；不隐式下载数据。

用法（容器内）：
  docker compose exec -T app sh -lc "python tools/train_stock_selection_lgbm_ranker_ssot_p0.py --as-of-date 2026-02-11"
"""

from __future__ import annotations

import argparse
import json
from datetime import date


def main() -> int:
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
    args = ap.parse_args()

    # Import inside main to keep tool import surface minimal.
    from config.path_manager import get_path_manager
    from zservices.training.moe_training_runtime import _new_job_id, _train_lgbm_ranker_models_from_ssot_daily_snapshots

    pm = get_path_manager()
    runtime_dir = pm.get_runtime_dir()
    model_dir = pm.get_model_dir()

    as_of = str(args.as_of_date).strip() or date.today().isoformat()
    job_id = str(args.job_id).strip() or f"p0_lgbm_ssot__{_new_job_id()}"
    trader_types = [x.strip().lower() for x in str(args.trader_types or "").split(",") if x.strip()]
    risk_adj = str(args.risk_adjusted_label or "true").strip().lower() not in {"0", "false", "no", "off"}
    ind_neu = str(args.industry_neutral_label or "true").strip().lower() not in {"0", "false", "no", "off"}

    res = _train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=as_of,
        job_id=job_id,
        trader_types=list(trader_types),
        risk_adjusted_label=bool(risk_adj),
        industry_neutral_label=bool(ind_neu),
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
        "trader_types": list(trader_types),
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
