"""
文件路径：tools/diagnostics/train_market_env_shadow_dry_run.py
文件名：train_market_env_shadow_dry_run.py
文件职责：
- 显式运行 MarketEnv shadow training dry-run；
- 只写 runtime_data/tmp/market_env_shadow_training/ 隔离产物；
- 不更新正式训练 history、模型 registry、daily facts 或 active pointer。
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from zservices.market_env.model_feature_contract import (
    MARKET_ENV_ACTIVE_FEATURE_PROFILE,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW,
)
from zservices.market_env.training_runtime import run_market_env_shadow_training_dry_run


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="运行 MarketEnv 隔离 shadow training dry-run")
    parser.add_argument("--index-symbols", nargs="*", default=None)
    parser.add_argument("--window-days", type=int, default=730)
    parser.add_argument("--as-of-date", default=None)
    parser.add_argument(
        "--output-root",
        default="runtime_data/tmp/market_env_shadow_training",
        help="shadow 训练输出根目录，默认 runtime_data/tmp/market_env_shadow_training",
    )
    parser.add_argument("--num-epochs", type=int, default=1)
    parser.add_argument("--early-stopping-patience", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--model-feature-profile",
        default=MARKET_ENV_ACTIVE_FEATURE_PROFILE,
        choices=[
            MARKET_ENV_ACTIVE_FEATURE_PROFILE,
            MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW,
        ],
        help="shadow 训练特征口径；默认正式 active profile，候选 profile 只允许写 tmp shadow 产物。",
    )
    parser.add_argument(
        "--candidate-objective",
        default=None,
        choices=[
            None,
            "probability_flatness_penalty_v1",
            "rsi_5d_change_feature_slimming_v1",
            "direction_axis_kline_label_mapping_v1",
        ],
        help="显式 shadow-only 候选目标；不填则复用普通 dry-run。",
    )
    parser.add_argument(
        "--candidate-boundary-repeat",
        type=int,
        default=1,
        help="候选边界样本重复次数，仅 candidate-objective 打开时生效。",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    result = run_market_env_shadow_training_dry_run(
        window_days=int(args.window_days),
        index_universe=args.index_symbols,
        as_of_date=args.as_of_date,
        output_root=str(args.output_root),
        trigger_source="diagnostics_shadow_dry_run",
        extra_metadata={
            "num_epochs": int(args.num_epochs),
            "early_stopping_patience": int(args.early_stopping_patience),
            "seed": int(args.seed),
            "cli": "tools/diagnostics/train_market_env_shadow_dry_run.py",
            "model_feature_profile": str(args.model_feature_profile),
            "candidate_objective": args.candidate_objective,
            "candidate_boundary_repeat": int(args.candidate_boundary_repeat),
        },
    )
    short: dict[str, Any] = {
        "success": result.get("success"),
        "status": result.get("status"),
        "job_id": result.get("job_id"),
        "version_id": result.get("version_id"),
        "run_dir": result.get("run_dir"),
        "manifest_path": result.get("manifest_path"),
        "model_path": result.get("model_path"),
        "formal_latest_written": result.get("formal_latest_written"),
        "formal_history_written": result.get("formal_history_written"),
        "active_pointer_updated": result.get("active_pointer_updated"),
        "daily_facts_written": result.get("daily_facts_written"),
        "error": result.get("error"),
    }
    print(json.dumps(short, ensure_ascii=False, indent=2))
    return 0 if bool(result.get("success")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
