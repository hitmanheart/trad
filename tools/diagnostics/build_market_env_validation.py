#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_market_env_validation.py
文件名：build_market_env_validation.py
文件职责：
- 统一生成 MarketEnv 验证闭环报告（facts-only）；
- 输出 `runtime_data/market_env_validation_last.json`（+ history）；
- 供 Docker 内定向验证与后续周度治理接入复用。
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from zservices.market_env.validation_report_service import (
    ValidationConfig,
    generate_market_env_validation_report,
)


def _short(payload: dict[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    divergence = payload.get("multi_index_divergence") if isinstance(payload.get("multi_index_divergence"), dict) else {}
    return {
        "status": payload.get("status"),
        "run_id": payload.get("run_id"),
        "summary": {
            "index_count_requested": summary.get("index_count_requested"),
            "index_count_ready": summary.get("index_count_ready"),
            "as_of_date_max": summary.get("as_of_date_max"),
            "semantic_agreement_rate_mean": summary.get("semantic_agreement_rate_mean"),
            "turn_capture_rate_mean": summary.get("turn_capture_rate_mean"),
            "low_confidence_rate_mean": summary.get("low_confidence_rate_mean"),
            "multi_index_divergence_rate_mean": summary.get("multi_index_divergence_rate_mean"),
        },
        "multi_index_divergence": {
            "status": divergence.get("status"),
            "common_trade_dates": divergence.get("common_trade_dates"),
            "pairwise_divergence_top": divergence.get("pairwise_divergence_top"),
        },
        "recommendations": payload.get("recommendations"),
        "artifacts": payload.get("artifacts"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--index-symbols", nargs="*", default=None, help="可选：指定指数代码列表，默认读取 daily_facts pointer 里的全部指数。")
    parser.add_argument(
        "--low-confidence-threshold",
        type=float,
        default=float(ValidationConfig().low_confidence_threshold),
    )
    parser.add_argument("--turn-tolerance-days", type=int, default=5)
    parser.add_argument(
        "--pointer-path",
        default=None,
        help="可选：读取指定 daily_facts pointer，适合候选 profile 只读验证。",
    )
    parser.add_argument("--no-write", action="store_true", help="只在 stdout 输出，不写 latest/history。")
    args = parser.parse_args()

    config = ValidationConfig(
        low_confidence_threshold=float(args.low_confidence_threshold),
        turn_tolerance_days=int(args.turn_tolerance_days),
    )
    payload = generate_market_env_validation_report(
        index_symbols=args.index_symbols,
        write=not bool(args.no_write),
        config=config,
        pointer_path=args.pointer_path,
    )
    print(json.dumps(_short(payload), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
