"""
文件路径：tools/diagnostics/read_market_env_shadow_training.py
文件名：read_market_env_shadow_training.py
文件职责：
- 只读比较 MarketEnv shadow training 产物和当前正式 MarketEnv 上下文；
- 判断是否具备继续 shadow validation 的基本条件；
- 不加载 shadow model 到正式推理，不刷新 daily facts，不改 active pointer。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from zservices.market_env.training_runtime import build_market_env_shadow_training_readout


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="读取 MarketEnv shadow training readout")
    parser.add_argument(
        "--manifest-path",
        default="runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json",
    )
    parser.add_argument("--output-path", default=None, help="可选：把 readout 写入指定 tmp 路径")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = build_market_env_shadow_training_readout(manifest_path=args.manifest_path)
    if args.output_path:
        out_path = Path(str(args.output_path))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
