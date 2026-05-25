"""
文件路径：tools/show_stock_selection_quality_summary.py
文件名：show_stock_selection_quality_summary.py
文件职责：
- 读取最新 `runtime_data/stock_selection_quality_last.json`；
- 以命令行友好的方式输出 ICIR / 选股质量摘要；
- 只读展示，不重算、不修改任何交易或训练产物。
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any


def _resolve_snapshot_path(explicit_path: str | None) -> Path:
    if explicit_path:
        return Path(str(explicit_path)).expanduser()
    return Path("/app/runtime_data/stock_selection_quality_last.json")


def _load_snapshot(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        payload = json.loads(raw) if raw.strip() else None
        return payload if isinstance(payload, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _resolve_repair_report_path(explicit_path: str | None) -> Path:
    if explicit_path:
        return Path(str(explicit_path)).expanduser()
    return Path("/app/runtime_data/stock_selector_quality_repair_last.json")


def _resolve_shared_dataset_cache_root(repair_payload: dict[str, Any] | None) -> Path:
    payload = repair_payload if isinstance(repair_payload, dict) else {}
    retrain_result = payload.get("retrain_result") if isinstance(payload.get("retrain_result"), dict) else {}
    shared_reuse = (
        retrain_result.get("shared_dataset_build_reuse")
        if isinstance(retrain_result.get("shared_dataset_build_reuse"), dict)
        else {}
    )
    cache_root = str(shared_reuse.get("cache_root") or "").strip()
    if cache_root:
        return Path(cache_root).expanduser()
    env_root = str(os.getenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", "") or "").strip()
    if env_root:
        return Path(env_root).expanduser()
    return Path("/tmp/selector_quality_repair/shared_dataset_build_cache")


def _collect_shared_dataset_cache_summary(repair_payload: dict[str, Any] | None) -> dict[str, Any]:
    payload = repair_payload if isinstance(repair_payload, dict) else {}
    cache_root = _resolve_shared_dataset_cache_root(payload)
    rows: list[dict[str, Any]] = []
    total_bytes = 0
    if cache_root.exists() and cache_root.is_dir():
        def _mtime(path: Path) -> float:
            try:
                return float(path.stat().st_mtime)
            except OSError:
                return 0.0

        for item in sorted(cache_root.iterdir(), key=_mtime, reverse=True):
            if not item.is_dir():
                continue
            item_bytes = 0
            try:
                for root, _dirs, files in os.walk(item):
                    for file_name in files:
                        file_path = Path(root) / file_name
                        try:
                            item_bytes += int(file_path.stat().st_size)
                        except OSError:
                            continue
            except OSError:
                continue
            total_bytes += int(item_bytes)
            rows.append(
                {
                    "cache_key": str(item.name),
                    "size_bytes": int(item_bytes),
                }
            )
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    retention = payload.get("paired_control_retention") if isinstance(payload.get("paired_control_retention"), dict) else {}
    return {
        "cache_root": str(cache_root.as_posix()),
        "keep_run_count": int(
            inputs.get("paired_control_history_keep_runs")
            or retention.get("keep_run_count")
            or 0
        ),
        "cache_dir_count": int(len(rows)),
        "total_size_bytes": int(total_bytes),
        "rows": rows[:6],
        "pruned_shared_dataset_cache_dirs": list(retention.get("pruned_shared_dataset_cache_dirs") or []),
        "kept_paired_control_run_ids": list(retention.get("kept_paired_control_run_ids") or []),
    }


def _format_bytes(size_bytes: Any) -> str:
    try:
        value = float(size_bytes or 0.0)
    except (TypeError, ValueError, OverflowError):
        value = 0.0
    units = ["B", "KB", "MB", "GB", "TB"]
    unit_index = 0
    while value >= 1024.0 and unit_index < len(units) - 1:
        value /= 1024.0
        unit_index += 1
    return f"{value:.2f}{units[unit_index]}"


def _sorted_horizon_keys(rank_ic: dict[str, Any], payload: dict[str, Any]) -> list[str]:
    explicit = [f"{int(x)}d" for x in list(payload.get("canonical_horizons_days") or []) if str(x).strip()]
    seen: set[str] = set()
    ordered: list[str] = []
    for key in explicit + list(rank_ic.keys()):
        text = str(key or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        ordered.append(text)

    def _sort_key(text: str) -> tuple[int, str]:
        digits = "".join(ch for ch in text if ch.isdigit())
        return (int(digits or 0), text)

    return sorted(ordered, key=_sort_key)


def _build_source_note(payload: dict[str, Any], available_horizons: list[str]) -> list[str]:
    source = str(payload.get("source") or "").strip()
    execution_mode = str(payload.get("execution_mode") or "").strip()
    canonical_horizons = [f"{int(x)}d" for x in list(payload.get("canonical_horizons_days") or []) if str(x).strip()]
    missing_horizons = [key for key in canonical_horizons if key not in set(available_horizons)]
    notes = [f"source: {source}", f"execution_mode: {execution_mode}"]
    if source == "candidate_history_live_scores":
        notes.append("source_hint: 这份 latest 更贴近线上最近候选排序质量，不等于训练域全特征解释。")
    elif source in {"training_manifest_full_features", "ssot_cross_section_ranker_groups"}:
        notes.append("source_hint: 这份 latest 更适合看训练域全特征解释，不等于线上最近候选质量。")
    if missing_horizons:
        notes.append(
            "horizon_hint: latest 暂缺 "
            + ", ".join(missing_horizons)
            + "；通常表示未来收益窗口未走满、sample_days 不足，不表示该 horizon 被废弃。"
        )
    return notes


def _build_adopt_priority_notes() -> list[str]:
    return [
        "adopt_priority_weighted: 先看按 trader 风格加权的 5d/10d/20d/60d topk_avg_return（人话：是否按这个 trader 的赚钱节奏真正兑现）",
        "adopt_priority_breadth: 再看前排整体宽口径，如 pred_top20pct_vs_equal_weight_group_mean（人话：前排整体是否持续优于组内等权）",
        "adopt_priority_gate: 同时看 profitability_gate / mean_cand_minus_eq_ret（人话：候选池整体是否明显喂错题；轻微偏弱只做软扣分）",
        "adopt_priority_soft: 对 stable/trend 重点补看 20d/60d，对 opportunistic/explorer 重点补看 5d/10d（人话：不同 trader 用不同节奏看真钱）",
        "adopt_priority_observe_only: 1d/3d 只看异常，不作为正式 adopt 主判断",
        "adopt_priority_sorting: rank_ic / decile_spread 只做辅助解释，不能单独支持 adopt",
    ]


def _print_acceptance_summary(repair_payload: dict[str, Any] | None, *, trader_filter: str | None = None) -> None:
    payload = repair_payload if isinstance(repair_payload, dict) else {}
    acceptance_summary = payload.get("acceptance_summary") if isinstance(payload.get("acceptance_summary"), dict) else {}
    acceptance_protocol = payload.get("acceptance_protocol") if isinstance(payload.get("acceptance_protocol"), dict) else {}
    weighted_layer = acceptance_summary.get("weighted_money_layer") if isinstance(acceptance_summary.get("weighted_money_layer"), dict) else {}
    final_score_layer = acceptance_summary.get("final_score_layer") if isinstance(acceptance_summary.get("final_score_layer"), dict) else {}
    trader_rows = weighted_layer.get("by_trader") if isinstance(weighted_layer.get("by_trader"), list) else []
    final_score_rows = final_score_layer.get("by_trader") if isinstance(final_score_layer.get("by_trader"), list) else []
    if not acceptance_summary and not acceptance_protocol:
        return
    print("selector_acceptance:")
    if acceptance_protocol:
        print(
            " acceptance_protocol:"
            f" version={str(acceptance_protocol.get('version') or '')}"
            f" summary={str(acceptance_protocol.get('summary_line') or '')}"
        )
    if acceptance_summary:
        print(
            " acceptance_summary:"
            f" status={str(acceptance_summary.get('status') or '')}"
            f" summary={str(acceptance_summary.get('summary_line') or '')}"
        )
    if final_score_layer:
        print(
            " acceptance_final_score:"
            f" status={str(final_score_layer.get('status') or '')}"
            f" overall_mean_score={float(final_score_layer.get('overall_mean_score') or 0.0):.4f}"
            f" summary={str(final_score_layer.get('summary_line') or '')}"
        )
        for row in final_score_rows:
            if not isinstance(row, dict):
                continue
            trader_type = str(row.get("trader_type") or "").strip()
            if trader_filter and trader_type != str(trader_filter).strip():
                continue
            rank = row.get("rank")
            rank_text = str(rank) if rank is not None else "NA"
            print(
                f" final_score[{trader_type}]:"
                f" rank={rank_text}"
                f" total_score={float(row.get('weighted_total_score') or 0.0):.4f}"
                f" weighted_top10={float(row.get('weighted_top10_avg_return') or 0.0):.4f}"
                f" pool_status={str(row.get('pool_status') or '')}"
            )
    if not trader_rows:
        return
    selected_trader = str(trader_filter or "").strip()
    for row in trader_rows:
        if not isinstance(row, dict):
            continue
        trader_type = str(row.get("trader_type") or "").strip()
        if selected_trader and trader_type != selected_trader:
            continue
        weighted_money_layer = row.get("weighted_money_layer") if isinstance(row.get("weighted_money_layer"), dict) else {}
        breadth_layer = row.get("breadth_layer") if isinstance(row.get("breadth_layer"), dict) else {}
        pool_health_layer = row.get("pool_health_layer") if isinstance(row.get("pool_health_layer"), dict) else {}
        print(
            f" acceptance[{trader_type}]:"
            f" weighted_top10={float(weighted_money_layer.get('weighted_top10_avg_return') or 0.0):.4f}"
            f" total_score={float(row.get('weighted_total_score') or 0.0):.4f}"
            f" weighted_status={str(weighted_money_layer.get('status') or '')}"
            f" breadth_status={str(breadth_layer.get('status') or '')}"
            f" pool_status={str(pool_health_layer.get('status') or '')}"
        )


def _print_scope_summary(repair_payload: dict[str, Any] | None, *, trader_filter: str | None = None) -> None:
    payload = repair_payload if isinstance(repair_payload, dict) else {}
    if not payload:
        return
    paired_control_plan = payload.get("paired_control_plan") if isinstance(payload.get("paired_control_plan"), dict) else {}
    reference_classification = (
        payload.get("reference_classification") if isinstance(payload.get("reference_classification"), dict) else {}
    )
    retrain_result = payload.get("retrain_result") if isinstance(payload.get("retrain_result"), dict) else {}
    training_parameter_snapshot = (
        retrain_result.get("training_parameter_snapshot")
        if isinstance(retrain_result.get("training_parameter_snapshot"), dict)
        else {}
    )
    feature_scope_by_trader = (
        retrain_result.get("feature_scope_by_trader")
        if isinstance(retrain_result.get("feature_scope_by_trader"), dict)
        else training_parameter_snapshot.get("feature_scope_by_trader")
        if isinstance(training_parameter_snapshot.get("feature_scope_by_trader"), dict)
        else {}
    )
    feature_scope_details_by_trader = (
        retrain_result.get("feature_scope_details_by_trader")
        if isinstance(retrain_result.get("feature_scope_details_by_trader"), dict)
        else training_parameter_snapshot.get("feature_scope_details_by_trader")
        if isinstance(training_parameter_snapshot.get("feature_scope_details_by_trader"), dict)
        else {}
    )
    scope_decision_note = str(
        (
            (payload.get("inputs") or {}).get("retrain_effective_feature_scope_spec_by_trader", {}).get("scope_decision_note")
            if isinstance((payload.get("inputs") or {}).get("retrain_effective_feature_scope_spec_by_trader"), dict)
            else ""
        )
        or (training_parameter_snapshot.get("scope_decision_note") if isinstance(training_parameter_snapshot, dict) else "")
        or ""
    ).strip()
    scope_evidence_run_ids = (
        training_parameter_snapshot.get("scope_evidence_run_ids")
        if isinstance(training_parameter_snapshot.get("scope_evidence_run_ids"), list)
        else []
    )
    if not feature_scope_by_trader and not paired_control_plan:
        return
    print("selector_scope:")
    print(
        " scope_context:"
        f" reference_kind={str(reference_classification.get('reference_kind') or '')}"
        f" paired_control_role={str(paired_control_plan.get('paired_control_role') or '')}"
        f" paired_control_run_id={str(paired_control_plan.get('paired_control_run_id') or '')}"
    )
    if scope_decision_note:
        print(f" scope_decision_note: {scope_decision_note}")
    if scope_evidence_run_ids:
        print(" scope_evidence_run_ids: " + ", ".join(str(item) for item in scope_evidence_run_ids if str(item).strip()))
    selected_trader = str(trader_filter or "").strip()
    for trader_type, scope_id in feature_scope_by_trader.items():
        trader_text = str(trader_type or "").strip()
        if selected_trader and trader_text != selected_trader:
            continue
        detail = feature_scope_details_by_trader.get(trader_text) if isinstance(feature_scope_details_by_trader, dict) else {}
        detail = detail if isinstance(detail, dict) else {}
        print(
            f" scope[{trader_text}]:"
            f" scope_id={str(scope_id or '')}"
            f" excluded_groups={len(list(detail.get('excluded_feature_groups') or []))}"
            f" excluded_features={len(list(detail.get('excluded_features') or []))}"
            f" fit_reason={str(detail.get('fit_reason') or '')}"
            f" expected_money={str(detail.get('expected_money_improvement') or '')}"
            f" risk_guardrail={str(detail.get('risk_guardrail') or '')}"
        )


def _print_cache_summary(repair_payload: dict[str, Any] | None) -> None:
    payload = repair_payload if isinstance(repair_payload, dict) else {}
    if not payload:
        return
    cache_summary = _collect_shared_dataset_cache_summary(payload)
    print("shared_dataset_cache:")
    print(
        " cache_summary:"
        f" keep_runs={int(cache_summary.get('keep_run_count') or 0)}"
        f" dir_count={int(cache_summary.get('cache_dir_count') or 0)}"
        f" total_size={_format_bytes(cache_summary.get('total_size_bytes') or 0)}"
        f" cache_root={str(cache_summary.get('cache_root') or '')}"
    )
    kept_run_ids = [str(item) for item in list(cache_summary.get("kept_paired_control_run_ids") or []) if str(item).strip()]
    if kept_run_ids:
        print(" cache_kept_runs: " + ", ".join(kept_run_ids))
    pruned_dirs = [str(item) for item in list(cache_summary.get("pruned_shared_dataset_cache_dirs") or []) if str(item).strip()]
    if pruned_dirs:
        print(" cache_pruned_dirs: " + ", ".join(pruned_dirs))
    for row in list(cache_summary.get("rows") or []):
        if not isinstance(row, dict):
            continue
        print(
            f" cache[{str(row.get('cache_key') or '')}]:"
            f" size={_format_bytes(row.get('size_bytes') or 0)}"
        )


def _print_text_summary(
    payload: dict[str, Any],
    *,
    trader_filter: str | None = None,
    repair_payload: dict[str, Any] | None = None,
) -> None:
    by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    traders = [str(trader_filter)] if trader_filter and str(trader_filter) in by_trader else list(by_trader.keys())
    horizon_key_map = {}
    for trader_payload in by_trader.values():
        if not isinstance(trader_payload, dict):
            continue
        rank_map = trader_payload.get("rank_ic_by_horizon") if isinstance(trader_payload.get("rank_ic_by_horizon"), dict) else {}
        for horizon, summary in rank_map.items():
            if not isinstance(summary, dict):
                continue
            if int(summary.get("sample_days") or 0) <= 0:
                continue
            horizon_key_map[str(horizon)] = {}
    available_horizons = _sorted_horizon_keys(horizon_key_map, {"canonical_horizons_days": []})

    print(f"as_of_date: {str(payload.get('as_of_date') or '')}")
    print(f"window: {str(payload.get('window_start') or '')} -> {str(payload.get('window_end') or '')}")
    print(f"feature_set_version: {str(payload.get('feature_set_version') or '')}")
    print(f"label_family_version: {str(payload.get('label_family_version') or '')}")
    print(f"training_profile_id: {str(payload.get('training_profile_id') or '')}")
    for line in _build_source_note(payload, available_horizons):
        print(line)
    for line in _build_adopt_priority_notes():
        print(line)
    _print_acceptance_summary(repair_payload, trader_filter=trader_filter)
    _print_scope_summary(repair_payload, trader_filter=trader_filter)
    _print_cache_summary(repair_payload)

    if not traders:
        print("no trader rows")
        return

    for trader in traders:
        trader_payload = by_trader.get(trader) if isinstance(by_trader.get(trader), dict) else {}
        pool = trader_payload.get("candidate_pool_stats") if isinstance(trader_payload.get("candidate_pool_stats"), dict) else {}
        rank_ic = trader_payload.get("rank_ic_by_horizon") if isinstance(trader_payload.get("rank_ic_by_horizon"), dict) else {}
        topk = trader_payload.get("topk_quality_by_horizon") if isinstance(trader_payload.get("topk_quality_by_horizon"), dict) else {}
        print("")
        print(f"[{trader}]")
        print(
            "candidate_pool:"
            f" avg={float(pool.get('avg_candidate_count') or 0.0):.2f}"
            f" min={int(pool.get('min_candidate_count') or 0)}"
            f" max={int(pool.get('max_candidate_count') or 0)}"
            f" coverage_days={int(pool.get('coverage_days') or 0)}"
        )
        for horizon_key in _sorted_horizon_keys(rank_ic, payload):
            ic_payload = rank_ic.get(horizon_key) if isinstance(rank_ic.get(horizon_key), dict) else {}
            topk_payload = topk.get(horizon_key) if isinstance(topk.get(horizon_key), dict) else {}
            print(
                f"{horizon_key}:"
                f" rank_ic_mean={float(ic_payload.get('rank_ic_mean') or 0.0):.4f}"
                f" ic_ir={float(ic_payload.get('ic_ir') or 0.0):.4f}"
                f" positive_rate={float(ic_payload.get('positive_rate') or 0.0):.2%}"
                f" sample_days={int(ic_payload.get('sample_days') or 0)}"
                f" topk_avg_return={float(topk_payload.get('avg_return') or 0.0):.4f}"
                f" topk_q10={float(topk_payload.get('q10_return') or 0.0):.4f}"
                f" topk_max_loss={float(topk_payload.get('max_loss') or 0.0):.4f}"
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="显示最新 ICIR / 选股质量摘要（只读）")
    parser.add_argument("--path", default="", help="可选：指定快照路径")
    parser.add_argument("--repair-report-path", default="", help="可选：指定 selector 修复报告路径")
    parser.add_argument("--trader", default="", help="可选：只看某个 trader")
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出原始 JSON")
    args = parser.parse_args()

    snapshot_path = _resolve_snapshot_path(args.path or None)
    payload = _load_snapshot(snapshot_path)
    repair_report_path = _resolve_repair_report_path(args.repair_report_path or None)
    repair_payload = _load_snapshot(repair_report_path)
    if not isinstance(payload, dict):
        print(f"snapshot_missing: {snapshot_path.as_posix()}")
        return 1

    if bool(args.as_json):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    _print_text_summary(
        payload,
        trader_filter=(args.trader or None),
        repair_payload=repair_payload,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
