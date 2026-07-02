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

JsonDict = dict[str, object]


def _resolve_snapshot_path(explicit_path: str | None) -> Path:
    if explicit_path:
        return Path(str(explicit_path)).expanduser()
    return Path("/app/runtime_data/stock_selection_quality_last.json")


def _load_snapshot(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        payload = json.loads(raw) if raw.strip() else None
        return payload if isinstance(payload, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _as_int(value: object) -> int:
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
            return 0
    return 0


def _as_float(value: object) -> float:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return 0.0
    return 0.0


def _resolve_repair_report_path(explicit_path: str | None) -> Path:
    if explicit_path:
        return Path(str(explicit_path)).expanduser()
    return Path("/app/runtime_data/stock_selector_quality_repair_last.json")


def _resolve_shared_dataset_cache_root(repair_payload: JsonDict | None) -> Path:
    payload = repair_payload if isinstance(repair_payload, dict) else {}
    retrain_result = _as_dict(payload.get("retrain_result"))
    shared_reuse = _as_dict(retrain_result.get("shared_dataset_build_reuse"))
    cache_root = str(shared_reuse.get("cache_root") or "").strip()
    if cache_root:
        return Path(cache_root).expanduser()
    env_root = str(os.getenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", "") or "").strip()
    if env_root:
        return Path(env_root).expanduser()
    return Path("/tmp/selector_quality_repair/shared_dataset_build_cache")


def _collect_shared_dataset_cache_summary(repair_payload: JsonDict | None) -> JsonDict:
    payload = repair_payload if isinstance(repair_payload, dict) else {}
    cache_root = _resolve_shared_dataset_cache_root(payload)
    rows: list[JsonDict] = []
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
    inputs = _as_dict(payload.get("inputs"))
    retention = _as_dict(payload.get("paired_control_retention"))
    return {
        "cache_root": str(cache_root.as_posix()),
        "keep_run_count": _as_int(
            inputs.get("paired_control_history_keep_runs")
            or retention.get("keep_run_count")
            or 0
        ),
        "cache_dir_count": int(len(rows)),
        "total_size_bytes": int(total_bytes),
        "rows": rows[:6],
        "pruned_shared_dataset_cache_dirs": _as_list(retention.get("pruned_shared_dataset_cache_dirs")),
        "kept_paired_control_run_ids": _as_list(retention.get("kept_paired_control_run_ids")),
    }


def _format_bytes(size_bytes: object) -> str:
    value = _as_float(size_bytes)
    units = ["B", "KB", "MB", "GB", "TB"]
    unit_index = 0
    while value >= 1024.0 and unit_index < len(units) - 1:
        value /= 1024.0
        unit_index += 1
    return f"{value:.2f}{units[unit_index]}"


def _sorted_horizon_keys(rank_ic: JsonDict, payload: JsonDict) -> list[str]:
    explicit = [f"{_as_int(x)}d" for x in _as_list(payload.get("canonical_horizons_days")) if str(x).strip()]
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


def _build_source_note(payload: JsonDict, available_horizons: list[str]) -> list[str]:
    source = str(payload.get("source") or "").strip()
    execution_mode = str(payload.get("execution_mode") or "").strip()
    canonical_horizons = [
        f"{_as_int(x)}d" for x in _as_list(payload.get("canonical_horizons_days")) if str(x).strip()
    ]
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


def _print_acceptance_summary(repair_payload: JsonDict | None, *, trader_filter: str | None = None) -> None:
    payload = repair_payload if isinstance(repair_payload, dict) else {}
    acceptance_summary = _as_dict(payload.get("acceptance_summary"))
    acceptance_protocol = _as_dict(payload.get("acceptance_protocol"))
    weighted_layer = _as_dict(acceptance_summary.get("weighted_money_layer"))
    final_score_layer = _as_dict(acceptance_summary.get("final_score_layer"))
    trader_rows = _as_list(weighted_layer.get("by_trader"))
    final_score_rows = _as_list(final_score_layer.get("by_trader"))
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
            f" overall_mean_score={_as_float(final_score_layer.get('overall_mean_score')):.4f}"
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
                f" total_score={_as_float(row.get('weighted_total_score')):.4f}"
                f" weighted_top10={_as_float(row.get('weighted_top10_avg_return')):.4f}"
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
        weighted_money_layer = _as_dict(row.get("weighted_money_layer"))
        breadth_layer = _as_dict(row.get("breadth_layer"))
        pool_health_layer = _as_dict(row.get("pool_health_layer"))
        print(
            f" acceptance[{trader_type}]:"
            f" weighted_top10={_as_float(weighted_money_layer.get('weighted_top10_avg_return')):.4f}"
            f" total_score={_as_float(row.get('weighted_total_score')):.4f}"
            f" weighted_status={str(weighted_money_layer.get('status') or '')}"
            f" breadth_status={str(breadth_layer.get('status') or '')}"
            f" pool_status={str(pool_health_layer.get('status') or '')}"
        )


def _print_scope_summary(repair_payload: dict[str, Any] | None, *, trader_filter: str | None = None) -> None:
    payload = repair_payload if isinstance(repair_payload, dict) else {}
    if not payload:
        return
    paired_control_plan = _as_dict(payload.get("paired_control_plan"))
    reference_classification = _as_dict(payload.get("reference_classification"))
    retrain_result = _as_dict(payload.get("retrain_result"))
    training_parameter_snapshot = _as_dict(retrain_result.get("training_parameter_snapshot"))
    feature_scope_by_trader = _as_dict(retrain_result.get("feature_scope_by_trader"))
    if not feature_scope_by_trader:
        feature_scope_by_trader = _as_dict(training_parameter_snapshot.get("feature_scope_by_trader"))
    feature_scope_details_by_trader = _as_dict(retrain_result.get("feature_scope_details_by_trader"))
    if not feature_scope_details_by_trader:
        feature_scope_details_by_trader = _as_dict(training_parameter_snapshot.get("feature_scope_details_by_trader"))
    inputs = _as_dict(payload.get("inputs"))
    effective_feature_scope_spec = _as_dict(inputs.get("retrain_effective_feature_scope_spec_by_trader"))
    scope_decision_note = str(
        effective_feature_scope_spec.get("scope_decision_note")
        or training_parameter_snapshot.get("scope_decision_note")
        or ""
    ).strip()
    scope_evidence_run_ids = _as_list(training_parameter_snapshot.get("scope_evidence_run_ids"))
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
        detail = _as_dict(feature_scope_details_by_trader.get(trader_text))
        print(
            f" scope[{trader_text}]:"
            f" scope_id={str(scope_id or '')}"
            f" excluded_groups={len(_as_list(detail.get('excluded_feature_groups')))}"
            f" excluded_features={len(_as_list(detail.get('excluded_features')))}"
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
        f" keep_runs={_as_int(cache_summary.get('keep_run_count'))}"
        f" dir_count={_as_int(cache_summary.get('cache_dir_count'))}"
        f" total_size={_format_bytes(cache_summary.get('total_size_bytes') or 0)}"
        f" cache_root={str(cache_summary.get('cache_root') or '')}"
    )
    kept_run_ids = [str(item) for item in _as_list(cache_summary.get("kept_paired_control_run_ids")) if str(item).strip()]
    if kept_run_ids:
        print(" cache_kept_runs: " + ", ".join(kept_run_ids))
    pruned_dirs = [str(item) for item in _as_list(cache_summary.get("pruned_shared_dataset_cache_dirs")) if str(item).strip()]
    if pruned_dirs:
        print(" cache_pruned_dirs: " + ", ".join(pruned_dirs))
    for row in _as_list(cache_summary.get("rows")):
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
    by_trader = _as_dict(payload.get("by_trader"))
    traders = [str(trader_filter)] if trader_filter and str(trader_filter) in by_trader else list(by_trader.keys())
    horizon_key_map: dict[str, Any] = {}
    for trader_payload in by_trader.values():
        if not isinstance(trader_payload, dict):
            continue
        rank_map = _as_dict(trader_payload.get("rank_ic_by_horizon"))
        for horizon, summary in rank_map.items():
            if not isinstance(summary, dict):
                continue
            if _as_int(summary.get("sample_days")) <= 0:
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
        trader_payload = _as_dict(by_trader.get(trader))
        pool = _as_dict(trader_payload.get("candidate_pool_stats"))
        rank_ic = _as_dict(trader_payload.get("rank_ic_by_horizon"))
        topk = _as_dict(trader_payload.get("topk_quality_by_horizon"))
        print("")
        print(f"[{trader}]")
        print(
            "candidate_pool:"
            f" avg={_as_float(pool.get('avg_candidate_count')):.2f}"
            f" min={_as_int(pool.get('min_candidate_count'))}"
            f" max={_as_int(pool.get('max_candidate_count'))}"
            f" coverage_days={_as_int(pool.get('coverage_days'))}"
        )
        for horizon_key in _sorted_horizon_keys(rank_ic, payload):
            ic_payload = _as_dict(rank_ic.get(horizon_key))
            topk_payload = _as_dict(topk.get(horizon_key))
            print(
                f"{horizon_key}:"
                f" rank_ic_mean={_as_float(ic_payload.get('rank_ic_mean')):.4f}"
                f" ic_ir={_as_float(ic_payload.get('ic_ir')):.4f}"
                f" positive_rate={_as_float(ic_payload.get('positive_rate')):.2%}"
                f" sample_days={_as_int(ic_payload.get('sample_days'))}"
                f" topk_avg_return={_as_float(topk_payload.get('avg_return')):.4f}"
                f" topk_q10={_as_float(topk_payload.get('q10_return')):.4f}"
                f" topk_max_loss={_as_float(topk_payload.get('max_loss')):.4f}"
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
