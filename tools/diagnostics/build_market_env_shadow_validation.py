"""
文件路径：tools/diagnostics/build_market_env_shadow_validation.py
文件名：build_market_env_shadow_validation.py
文件职责：
- 构建 MarketEnv shadow model no-write 验证对照；
- 只写 runtime_data/tmp/market_env_shadow_training/validation 下的 shadow daily facts；
- 不刷新正式 daily facts，不改 active pointer，不接交易链。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from zservices.market_env.training_runtime import build_market_env_shadow_validation_report


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="构建 MarketEnv shadow validation no-write 对照")
    parser.add_argument(
        "--manifest-path",
        default="runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json",
    )
    parser.add_argument(
        "--output-root",
        default="runtime_data/tmp/market_env_shadow_training/validation",
    )
    parser.add_argument("--index-symbols", nargs="*", default=None)
    parser.add_argument("--as-of-date", default=None)
    parser.add_argument("--lookback-days", type=int, default=120)
    parser.add_argument("--output-path", default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = build_market_env_shadow_validation_report(
        manifest_path=args.manifest_path,
        output_root=args.output_root,
        index_symbols=args.index_symbols,
        as_of_date=args.as_of_date,
        lookback_days=int(args.lookback_days),
    )
    if args.output_path:
        out_path = Path(str(args.output_path))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
