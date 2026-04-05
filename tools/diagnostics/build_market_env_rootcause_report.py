#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_market_env_rootcause_report.py
文件名：build_market_env_rootcause_report.py
文件职责：
- 统一生成 MarketEnv `V2 vs V4` 根因诊断报告；
- 输出 `runtime_data/market_env_rootcause_last.json`（+ history）；
- 供 Docker 内只读复盘“为什么 V4 没赢”。
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from zservices.market_env.market_env_rootcause_report_service import (
    RootcauseConfig,
    generate_market_env_rootcause_report,
)


def _short(payload: dict[str, Any]) -> dict[str, Any]:
    compare = payload.get("compare_profiles") if isinstance(payload.get("compare_profiles"), dict) else {}
    cluster = payload.get("cluster_quality_comparison") if isinstance(payload.get("cluster_quality_comparison"), dict) else {}
    ablation = payload.get("feature_ablation_comparison") if isinstance(payload.get("feature_ablation_comparison"), dict) else {}
    return {
        "status": payload.get("status"),
        "run_id": payload.get("run_id"),
        "compare_profiles": {
            "left_profile": compare.get("left_profile"),
            "right_profile": compare.get("right_profile"),
            "left_summary": compare.get("left_summary"),
            "right_summary": compare.get("right_summary"),
        },
        "cluster_quality_delta": cluster.get("delta_right_minus_left"),
        "feature_ablation_top_suspects": ablation.get("top_suspects"),
        "recommendations": payload.get("recommendations"),
        "artifacts": payload.get("artifacts"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--left-profile", default="index_core_v2")
    parser.add_argument("--right-profile", default="index_core_v4")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args()

    payload = generate_market_env_rootcause_report(
        write=not bool(args.no_write),
        config=RootcauseConfig(
            left_profile=str(args.left_profile),
            right_profile=str(args.right_profile),
        ),
    )
    print(json.dumps(_short(payload), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
