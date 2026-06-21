#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_theme_structure_forward_validation.py
文件名：build_theme_structure_forward_validation.py
文件职责：生成主线结构批次4 safe 段 research-only 历史后验验证摘要（5/10/20 forward return + drawdown）。
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.preflight.research_replay_sandbox.index_service import (
    THEME_FORWARD_VALIDATION_DEFAULT_HISTORY_KEEP as DEFAULT_HISTORY_KEEP,
    THEME_FORWARD_VALIDATION_DEFAULT_HORIZONS as DEFAULT_HORIZONS,
    THEME_FORWARD_VALIDATION_DEFAULT_INDEX_DAILY_PATH as DEFAULT_INDEX_DAILY_PATH,
    THEME_FORWARD_VALIDATION_DEFAULT_INPUT_ROOT as DEFAULT_INPUT_ROOT,
    THEME_FORWARD_VALIDATION_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    THEME_FORWARD_VALIDATION_DEFAULT_RAW_ROOT as DEFAULT_RAW_ROOT,
    generate_theme_structure_forward_validation,
)


def _parse_csv_ints(value: str, *, default: list[int]) -> list[int]:
    out: list[int] = []
    for part in str(value or "").split(","):
        item = part.strip()
        if not item:
            continue
        try:
            parsed = int(item)
        except ValueError:
            continue
        if parsed > 0:
            out.append(parsed)
    return out or list(default)


def _parse_csv_strings(value: str) -> list[str]:
    out: list[str] = []
    for part in str(value or "").split(","):
        item = part.strip()
        if item:
            out.append(item)
    return out


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成主线结构批次4 safe 段后验验证摘要")
    parser.add_argument("--as-of-start", default="", help="起始日期 YYYY-MM-DD 或 YYYYMMDD")
    parser.add_argument("--as-of-end", default="", help="结束日期 YYYY-MM-DD 或 YYYYMMDD")
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT), help="runtime 输入根目录")
    parser.add_argument("--raw-root", default=str(DEFAULT_RAW_ROOT), help="sector 原始数据根目录")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录")
    parser.add_argument("--index-daily-path", default=str(DEFAULT_INDEX_DAILY_PATH), help="指数日线 CSV 路径")
    parser.add_argument(
        "--index-symbols",
        default="",
        help="逗号分隔指数代码；非空时按同目录下 <symbol>_daily.csv 逐个做代理对照",
    )
    parser.add_argument("--member-window-segment", default="safe", help="默认 safe")
    parser.add_argument("--horizons", default="5,10,20", help="future horizon，逗号分隔")
    parser.add_argument("--min-samples-5d", type=int, default=5, help="5日窗口最小样本")
    parser.add_argument("--min-samples-10d", type=int, default=8, help="10日窗口最小样本")
    parser.add_argument("--min-samples-20d", type=int, default=12, help="20日窗口最小样本")
    parser.add_argument("--required-5d-pair-passes", type=int, default=2, help="5日窗口最少通过状态对数量")
    parser.add_argument(
        "--blocking-samples-preview-limit",
        type=int,
        default=20,
        help="每个阻塞状态对最多输出多少条样本明细（按日期倒序）",
    )
    parser.add_argument(
        "--representative-status-filter",
        default="all",
        choices=["all", "lhs", "rhs"],
        help="代表日期按状态侧筛选：all=全部，lhs=只取 pair 左侧状态，rhs=只取 pair 右侧状态",
    )
    parser.add_argument(
        "--blocking-samples-export-json",
        default="",
        help="可选：把 blocking pair 样本明细导出为 json（research-only）",
    )
    parser.add_argument(
        "--print-phase5b-readiness-only",
        action="store_true",
        help="仅打印 phase5b_readiness 摘要，其他明细输出静默（不影响 JSON 导出）",
    )
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP, help="写盘时历史保留份数")
    parser.add_argument("--no-write", action="store_true", help="只打印摘要，不写 latest/history")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    readiness_only = bool(args.print_phase5b_readiness_only)

    def _emit(message: str, *, force: bool = False) -> None:
        if force or not readiness_only:
            print(message)

    base_index_path = Path(args.index_daily_path)
    symbols = _parse_csv_strings(str(args.index_symbols or ""))
    if symbols:
        run_items = [(symbol, base_index_path.parent / f"{symbol}_daily.csv") for symbol in symbols]
    else:
        run_items = [(base_index_path.stem.replace("_daily", ""), base_index_path)]

    pass_count = 0
    total_count = 0
    representative_filter = str(args.representative_status_filter or "all").strip().lower() or "all"
    export_rows: dict[str, Any] = {
        "schema_version": "theme_structure_blocking_samples_export_v1",
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "research_only": True,
        "no_behavior_change": True,
        "member_window_segment": str(args.member_window_segment or "safe"),
        "representative_status_filter": representative_filter,
        "horizons": _parse_csv_ints(str(args.horizons or ""), default=list(DEFAULT_HORIZONS)),
        "required_5d_pair_passes": int(args.required_5d_pair_passes),
        "min_samples_5d": int(args.min_samples_5d),
        "min_samples_10d": int(args.min_samples_10d),
        "min_samples_20d": int(args.min_samples_20d),
        "as_of_start": str(args.as_of_start or "").strip() or None,
        "as_of_end": str(args.as_of_end or "").strip() or None,
        "by_index": {},
        "cli_args_digest": {
            "member_window_segment": str(args.member_window_segment or "safe"),
            "representative_status_filter": representative_filter,
            "horizons": _parse_csv_ints(str(args.horizons or ""), default=list(DEFAULT_HORIZONS)),
            "required_5d_pair_passes": int(args.required_5d_pair_passes),
            "min_samples_5d": int(args.min_samples_5d),
            "min_samples_10d": int(args.min_samples_10d),
            "min_samples_20d": int(args.min_samples_20d),
            "blocking_samples_preview_limit": int(args.blocking_samples_preview_limit),
            "index_symbols": symbols,
            "no_write": bool(args.no_write),
        },
    }
    for symbol, idx_path in run_items:
        payload = generate_theme_structure_forward_validation(
            as_of_start=str(args.as_of_start or "").strip() or None,
            as_of_end=str(args.as_of_end or "").strip() or None,
            input_root=Path(args.input_root),
            raw_root=Path(args.raw_root),
            output_root=Path(args.output_root),
            index_daily_path=idx_path,
            member_window_segment=str(args.member_window_segment or "safe"),
            horizons=_parse_csv_ints(str(args.horizons or ""), default=list(DEFAULT_HORIZONS)),
            min_samples_5d=int(args.min_samples_5d),
            min_samples_10d=int(args.min_samples_10d),
            min_samples_20d=int(args.min_samples_20d),
            required_5d_pair_passes=int(args.required_5d_pair_passes),
            blocking_samples_preview_limit=int(args.blocking_samples_preview_limit),
            write=not bool(args.no_write),
            history_keep=int(args.history_keep),
        )
        status_counts = _as_dict(payload.get("status_counts"))
        acceptance = _as_dict(payload.get("acceptance_5d"))
        degradation = _as_dict(payload.get("degradation_summary"))
        _emit(f"[{symbol}] status {str(payload.get('status') or '')}")
        _emit(f"[{symbol}] member_window_segment {str(payload.get('member_window_segment') or '')}")
        _emit(f"[{symbol}] samples {int(sum(int(v or 0) for v in status_counts.values()))}")
        _emit(f"[{symbol}] status_counts {dict(status_counts)}")
        _emit(
            f"[{symbol}] acceptance_5d "
            f"passed={bool(acceptance.get('passed'))} "
            f"direction_not_against_pairs={int(acceptance.get('direction_not_against_pairs') or 0)} "
            f"required={int(acceptance.get('required_pair_passes') or 0)}"
        )
        _emit(
            f"[{symbol}] degradation "
            f"status={str(degradation.get('status') or '')} "
            f"next_action={str(degradation.get('next_action') or '')} "
            f"insufficient_pairs={int(acceptance.get('insufficient_sample_pairs') or 0)} "
            f"direction_against_pairs={int(acceptance.get('direction_against_pairs') or 0)}"
        )
        blocking_pairs = acceptance.get("blocking_pairs") if isinstance(acceptance.get("blocking_pairs"), list) else []
        for idx, item in enumerate(blocking_pairs[:2], start=1):
            row = item if isinstance(item, dict) else {}
            _emit(
                f"[{symbol}] blocking_pair_{idx} "
                f"pair={str(row.get('pair') or '')} "
                f"reason={str(row.get('reason') or '')} "
                f"action={str(row.get('recommended_action') or '')}"
            )
        preview = (
            acceptance.get("blocking_pair_samples_preview")
            if isinstance(acceptance.get("blocking_pair_samples_preview"), dict)
            else {}
        )
        for pair_name, pair_payload in list(preview.items())[:2]:
            pair_data = pair_payload if isinstance(pair_payload, dict) else {}
            rows = pair_data.get("rows") if isinstance(pair_data.get("rows"), list) else []
            _emit(
                f"[{symbol}] blocking_pair_preview "
                f"pair={str(pair_name)} "
                f"horizon={str(pair_data.get('horizon') or '')} "
                f"rows={int(len(rows))}"
            )
            for ridx, sample in enumerate(rows[:3], start=1):
                sample_row = sample if isinstance(sample, dict) else {}
                _emit(
                    f"[{symbol}] blocking_pair_preview_row_{ridx} "
                    f"pair={str(pair_name)} "
                    f"as_of_date={str(sample_row.get('as_of_date') or '')} "
                    f"status={str(sample_row.get('status') or '')} "
                    f"future_return={sample_row.get('future_return')} "
                    f"future_max_drawdown={sample_row.get('future_max_drawdown')}"
                )
        artifacts = _as_dict(payload.get("artifacts"))
        if artifacts:
            _emit(f"[{symbol}] wrote {str(artifacts.get('last_path') or '')}")
        export_rows["by_index"][str(symbol)] = {
            "index_daily_path": str(idx_path),
            "status": str(payload.get("status") or ""),
            "acceptance_5d": acceptance,
            "degradation_summary": degradation,
            "status_counts": status_counts,
        }
        total_count += 1
        if bool(acceptance.get("passed")):
            pass_count += 1

    blocking_counter: dict[str, dict[str, Any]] = {}
    pair_dates_by_index: dict[str, dict[str, list[str]]] = {}
    for symbol, item in (export_rows.get("by_index") or {}).items():
        payload = item if isinstance(item, dict) else {}
        acceptance = payload.get("acceptance_5d") if isinstance(payload.get("acceptance_5d"), dict) else {}
        preview = (
            acceptance.get("blocking_pair_samples_preview")
            if isinstance(acceptance.get("blocking_pair_samples_preview"), dict)
            else {}
        )
        for pair_name, pair_payload in preview.items():
            row_holder = pair_payload if isinstance(pair_payload, dict) else {}
            rows = row_holder.get("rows") if isinstance(row_holder.get("rows"), list) else []
            lhs_status, rhs_status = "", ""
            if "_vs_" in str(pair_name):
                lhs_status, rhs_status = str(pair_name).split("_vs_", 1)
            dates = []
            for raw in rows:
                row = raw if isinstance(raw, dict) else {}
                as_of_date = str(row.get("as_of_date") or "").strip()
                if not as_of_date:
                    continue
                row_status = str(row.get("status") or "").strip()
                if representative_filter == "lhs" and lhs_status and row_status != lhs_status:
                    continue
                if representative_filter == "rhs" and rhs_status and row_status != rhs_status:
                    continue
                dates.append(as_of_date)
            if not dates:
                continue
            pair_dates_by_index.setdefault(str(pair_name), {})[str(symbol)] = dates
        for pair_row in acceptance.get("blocking_pairs") or []:
            row = pair_row if isinstance(pair_row, dict) else {}
            pair_key = str(row.get("pair") or "").strip()
            if not pair_key:
                continue
            reason = str(row.get("reason") or "").strip()
            rec = blocking_counter.setdefault(
                pair_key,
                {
                    "pair": pair_key,
                    "blocking_count": 0,
                    "reasons": {},
                    "indexes": [],
                },
            )
            rec["blocking_count"] = int(rec.get("blocking_count") or 0) + 1
            reasons = rec.get("reasons") if isinstance(rec.get("reasons"), dict) else {}
            reasons[reason] = int(reasons.get(reason) or 0) + 1
            rec["reasons"] = reasons
            indexes = rec.get("indexes") if isinstance(rec.get("indexes"), list) else []
            if str(symbol) not in indexes:
                indexes.append(str(symbol))
            rec["indexes"] = indexes
    blocking_pairs_ranked = sorted(
        list(blocking_counter.values()),
        key=lambda x: int(x.get("blocking_count") or 0),
        reverse=True,
    )
    for row in blocking_pairs_ranked:
        pair_key = str(row.get("pair") or "")
        date_map = pair_dates_by_index.get(pair_key) if isinstance(pair_dates_by_index.get(pair_key), dict) else {}
        representative_dates: list[dict[str, Any]] = []
        for idx_symbol, dates in sorted(date_map.items(), key=lambda x: x[0]):
            unique_dates = []
            for d in dates:
                if d not in unique_dates:
                    unique_dates.append(d)
            representative_dates.append(
                {
                    "index": str(idx_symbol),
                    "dates": unique_dates[:2],
                }
            )
        row["representative_dates"] = representative_dates

    if total_count > 1:
        _emit(f"multi_index_summary passed={pass_count}/{total_count}")
    export_rows["multi_index_summary"] = {
        "passed": pass_count,
        "total": total_count,
    }
    top_blocking_pair: dict[str, Any] | None = None
    if blocking_pairs_ranked:
        top = blocking_pairs_ranked[0]
        top_blocking_pair = {
            "pair": str(top.get("pair") or ""),
            "blocking_count": int(top.get("blocking_count") or 0),
        }
        _emit(
            "top_blocking_pair "
            f"pair={str(top.get('pair') or '')} "
            f"blocking_count={int(top.get('blocking_count') or 0)}"
        )
    export_rows["top_blocking_pair"] = top_blocking_pair
    phase5b_ready = False
    phase5b_reason = ""
    phase5b_next_action = ""
    if total_count <= 0:
        phase5b_reason = "no_index_runs"
        phase5b_next_action = "recheck_index_inputs_then_rerun"
    elif pass_count < total_count:
        phase5b_reason = "insufficient_index_passes"
        phase5b_next_action = "collect_more_safe_samples_then_rerun"
    elif blocking_pairs_ranked:
        phase5b_reason = "blocking_pairs_remaining"
        phase5b_next_action = "resolve_blocking_pairs_then_rerun"
    else:
        phase5b_ready = True
        phase5b_reason = "all_indexes_passed_without_blocking_pairs"
        phase5b_next_action = "can_prepare_phase5b_selector_candidate_contract_draft"
    phase5b_readiness = {
        "status": "ready" if phase5b_ready else "blocked",
        "ready": phase5b_ready,
        "reason": phase5b_reason,
        "next_action": phase5b_next_action,
        "multi_index_passed": pass_count,
        "multi_index_total": total_count,
        "required_5d_pair_passes": int(args.required_5d_pair_passes),
        "blocking_pair_count": int(len(blocking_pairs_ranked)),
        "top_blocking_pair": top_blocking_pair,
    }
    export_rows["phase5b_readiness"] = phase5b_readiness
    _emit(
        "phase5b_readiness "
        f"ready={phase5b_readiness['ready']} "
        f"reason={phase5b_readiness['reason']} "
        f"next_action={phase5b_readiness['next_action']}",
        force=True,
    )
    export_json = str(args.blocking_samples_export_json or "").strip()
    if export_json:
        export_rows["blocking_pairs_ranked"] = blocking_pairs_ranked
        out_path = Path(export_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(export_rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _emit(f"blocking_samples_export {out_path.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
