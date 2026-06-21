"""
文件路径：tools/build_stock_selection_quality_snapshot.py
文件名：build_stock_selection_quality_snapshot.py
文件职责：
- 统一生成 `ICIR / 选股质量` 快照的正式 CLI 入口；
- 支持 `candidate_history_live` 与 `training_manifest` 两种来源；
- 统一落盘到 `runtime_data/stock_selection_quality_history/`，并可选择是否刷新 latest。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import config.path_manager as _path_manager


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成 ICIR / 选股质量快照（正式入口）")
    parser.add_argument(
        "--source",
        default="candidate_history_live",
        choices=("candidate_history_live", "training_manifest"),
        help="快照来源：candidate_history_live（推荐，快）或 training_manifest（全特征解释）。",
    )
    parser.add_argument("--as-of-date", default="", help="可选：截至日期（YYYY-MM-DD）")
    parser.add_argument("--manifest-path", default="", help="仅 training_manifest 使用：指定 manifest 路径")
    parser.add_argument(
        "--trader-types",
        default="",
        help="可选：逗号分隔，只生成指定 trader；training_manifest 更常用。",
    )
    parser.add_argument("--topk", type=int, default=10, help="TopK 统计口径")
    parser.add_argument("--job-id", default="", help="可选：自定义 quality_run_id")
    parser.add_argument(
        "--history-only",
        action="store_true",
        help="只写 history，不覆盖 runtime_data/stock_selection_quality_last.json",
    )
    return parser


def _split_csv(text: str) -> list[str]:
    return [item.strip().lower() for item in str(text or "").split(",") if item.strip()]


def main() -> int:
    args = _build_parser().parse_args()

    from zservices.training.stock_selection_factor_governance_service import (
        generate_stock_selection_factor_governance,
    )
    from zservices.training.stock_selection_quality_regime_slice_service import (
        generate_stock_selection_quality_regime_slice,
    )
    from zservices.training.stock_selection_quality_service import (
        build_stock_selection_quality_snapshot_from_candidate_history,
        build_stock_selection_quality_snapshot_from_training_manifest,
        build_trader_quality_manifest_summary,
        persist_stock_selection_quality_snapshot,
    )
    from zservices.training.stock_selection_quality_weekly_rollup_service import (
        generate_stock_selection_quality_weekly_rollup,
    )

    pm = _path_manager.get_path_manager()
    runtime_dir = Path(pm.get_runtime_dir())
    source = str(args.source or "").strip()
    job_id = str(args.job_id or "").strip()

    if source == "candidate_history_live":
        snapshot = build_stock_selection_quality_snapshot_from_candidate_history(
            runtime_dir=runtime_dir,
            as_of_date=(args.as_of_date or None),
            topk=int(args.topk),
            quality_run_id=(job_id or "candidate_history_live_scores"),
        )
    else:
        snapshot = build_stock_selection_quality_snapshot_from_training_manifest(
            runtime_dir=runtime_dir,
            manifest_path=(Path(str(args.manifest_path)) if str(args.manifest_path or "").strip() else None),
            trader_types=_split_csv(args.trader_types),
            topk=int(args.topk),
            quality_run_id=(job_id or ""),
        )

    paths = persist_stock_selection_quality_snapshot(
        runtime_dir=runtime_dir,
        snapshot=snapshot,
        update_last=(not bool(args.history_only)),
    )
    payload = snapshot.to_dict()
    summary = {
        trader: build_trader_quality_manifest_summary(
            snapshot,
            trader_type=str(trader),
            source_path=str(paths.get("last_path") or paths.get("history_path") or ""),
        )
        for trader in sorted((payload.get("by_trader") or {}).keys())
    }
    out = {
        "source": source,
        "history_only": bool(args.history_only),
        "last_path": str(paths.get("last_path") or ""),
        "history_path": str(paths.get("history_path") or ""),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "window_start": str(payload.get("window_start") or ""),
        "window_end": str(payload.get("window_end") or ""),
        "execution_mode": str(payload.get("execution_mode") or ""),
        "snapshot_source": str(payload.get("source") or ""),
        "traders": summary,
    }
    weekly_rollup = generate_stock_selection_quality_weekly_rollup(runtime_dir=runtime_dir, write=True)
    out["weekly_rollup_status"] = str(weekly_rollup.get("status") or "")
    out["weekly_rollup_path"] = str((runtime_dir / "stock_selection_quality_weekly_rollup_last.json").as_posix())
    regime_slice = generate_stock_selection_quality_regime_slice(runtime_dir=runtime_dir, write=True)
    out["regime_slice_status"] = str(regime_slice.get("status") or "")
    out["regime_slice_path"] = str((runtime_dir / "stock_selection_quality_regime_slice_last.json").as_posix())
    factor_governance = generate_stock_selection_factor_governance(runtime_dir=runtime_dir, write=True)
    out["factor_governance_status"] = str(factor_governance.get("status") or "")
    out["factor_governance_path"] = str((runtime_dir / "stock_selection_factor_governance_last.json").as_posix())
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
