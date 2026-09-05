"""
文件路径：tools/build_sector_moneyflow_feature_research.py
文件名：build_sector_moneyflow_feature_research.py
文件职责：
- 统一生成"板块资金流候选字段"research-only 研究快照；
- 复用 ICIR 同口径统计，对旧弱字段与新候选字段做第一层科学筛选；
- 统一落盘 latest/history，避免后续继续临时拼研究脚本。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import config.path_manager as _path_manager

JsonDict = dict[str, object]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成板块资金流候选字段 research-only 研究快照")
    parser.add_argument("--as-of-date", default="", help="可选：截至日期（YYYY-MM-DD）")
    parser.add_argument(
        "--include-splits",
        default="val,test",
        help="可选：逗号分隔的数据分片，默认 val,test",
    )
    parser.add_argument("--topk", type=int, default=10, help="TopK 统计口径")
    parser.add_argument(
        "--history-only",
        action="store_true",
        help="只写 history，不覆盖 runtime_data/sector_moneyflow_feature_research_last.json",
    )
    return parser


def _split_csv(text: str) -> tuple[str, ...]:
    return tuple(item.strip().lower() for item in str(text or "").split(",") if item.strip())


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _as_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _build_status_counts(snapshot: JsonDict) -> dict[str, int]:
    counts: dict[str, int] = {}
    features = _as_dict(snapshot.get("features"))
    for payload in features.values():
        screening = _as_dict(_as_dict(payload).get("screening"))
        status = str(screening.get("status") or "unknown")
        counts[status] = int(counts.get(status, 0)) + 1
    return dict(sorted(counts.items()))


def main() -> int:
    args = _build_parser().parse_args()

    from zservices.training.sector_moneyflow_feature_research_service import (
        build_sector_moneyflow_feature_research_snapshot,
        persist_sector_moneyflow_feature_research_snapshot,
    )

    pm = _path_manager.get_path_manager()
    runtime_dir = Path(pm.get_runtime_dir())
    include_splits = _split_csv(args.include_splits) or ("val", "test")
    snapshot = build_sector_moneyflow_feature_research_snapshot(
        as_of_date=(args.as_of_date or None),
        include_splits=include_splits,
        topk=int(args.topk),
    )
    paths = persist_sector_moneyflow_feature_research_snapshot(
        runtime_dir=runtime_dir,
        snapshot=snapshot,
        history_only=bool(args.history_only),
    )
    out = {
        "as_of_date": str(snapshot.get("as_of_date") or ""),
        "history_only": bool(args.history_only),
        "include_splits": list(include_splits),
        "topk": int(args.topk),
        "research_run_id": str(snapshot.get("research_run_id") or ""),
        "last_path": str(paths.get("last_path") or ""),
        "history_path": str(paths.get("history_path") or ""),
        "group_days_total": _as_int(_as_dict(snapshot.get("window_summary")).get("group_days_total")),
        "screening_status_counts": _build_status_counts(snapshot),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
