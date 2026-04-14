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
    except Exception:
        return None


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
        "adopt_priority_hard: 先看 20d/60d topk_avg_return（人话：拿一段时间后是否真的更赚钱）",
        "adopt_priority_gate: 同时看 profitability_gate / mean_cand_minus_eq_ret（人话：候选池整体是否持续跑赢等权瞎买）",
        "adopt_priority_soft: 再看 5d/10d topk_avg_return（人话：观察短中期有没有明显副作用）",
        "adopt_priority_observe_only: 1d/3d 只看异常，不作为正式 adopt 主判断",
        "adopt_priority_sorting: rank_ic / decile_spread 只做辅助解释，不能单独支持 adopt",
    ]


def _print_text_summary(payload: dict[str, Any], *, trader_filter: str | None = None) -> None:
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
    parser.add_argument("--trader", default="", help="可选：只看某个 trader")
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出原始 JSON")
    args = parser.parse_args()

    snapshot_path = _resolve_snapshot_path(args.path or None)
    payload = _load_snapshot(snapshot_path)
    if not isinstance(payload, dict):
        print(f"snapshot_missing: {snapshot_path.as_posix()}")
        return 1

    if bool(args.as_json):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    _print_text_summary(payload, trader_filter=(args.trader or None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
