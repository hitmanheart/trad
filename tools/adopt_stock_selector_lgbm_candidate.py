"""
文件路径：tools/adopt_stock_selector_lgbm_candidate.py
文件名：adopt_stock_selector_lgbm_candidate.py
文件职责：把指定或最新的 LGBMRanker manifest 人工 adopt 为当前选股主链配置，并固定各 trader 的模型路径。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from zservices.trading.stock_selector_config_registry import get_stock_selector_config_registry


def _resolve_manifest_path(manifest_path: str | None) -> Path:
    if isinstance(manifest_path, str) and manifest_path.strip():
        path = Path(manifest_path.strip())
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"manifest_not_found:{path.as_posix()}")
        return path

    base = Path("runtime_data") / "stock_selection_lgbm_ranker"
    candidates = sorted(base.glob("*_lgbm_ranker_manifest__*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        raise FileNotFoundError("manifest_not_found:runtime_data/stock_selection_lgbm_ranker")
    return candidates[0]


def _load_manifest(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("invalid_manifest:not_dict")
    return raw


def main() -> int:
    parser = argparse.ArgumentParser(description="Adopt LGBMRanker manifest into stock selector registry.")
    parser.add_argument("--manifest-path", default="", help="指定 manifest 文件；为空则自动取最新。")
    parser.add_argument("--env-tag", default="global", help="registry env_tag。默认 global。")
    parser.add_argument("--version-id", default="", help="可选：手工指定 version_id。")
    parser.add_argument("--note", default="", help="可选：记录本次 adopt 备注。")
    args = parser.parse_args()

    manifest_file = _resolve_manifest_path(args.manifest_path)
    manifest = _load_manifest(manifest_file)
    registry = get_stock_selector_config_registry(bootstrap=True)
    current = registry.adopt_lgbm_ranker_manifest(
        env_tag=str(args.env_tag or "global"),
        manifest=manifest,
        manifest_path=manifest_file.as_posix(),
        version_id=(str(args.version_id).strip() or None),
        note=(str(args.note).strip() or None),
    )
    print(
        json.dumps(
            {
                "success": True,
                "manifest_path": manifest_file.as_posix(),
                "current": current,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
