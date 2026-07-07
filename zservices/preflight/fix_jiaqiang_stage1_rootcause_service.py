"""
文件路径：zservices/preflight/fix_jiaqiang_stage1_rootcause_service.py
文件名：fix_jiaqiang_stage1_rootcause_service.py
文件职责：
- 读取 RL 职责迁移阶段 1 所需的正式只读证据；
- 生成"现有机制边界 + 根因前置复核 + 阶段 2 分流建议"的统一只读报告；
- 不重算第二套收益，不改正式 latest，不触发训练或 adopt。
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping, cast

from zservices.trading.trading_plan_generation_service import (
    compute_team_signal_homogeneity,
)
from zservices.trading.trading_plan_generation_shared import (
    resolve_workflow_visible_formal_team_plan_path,
)
from zservices.trading.trading_plan_offline_evaluation_service import (
    _load_account_epoch,
    _resolve_epoch_reset_day,
)

DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_REPORTS_ROOT = Path("reports") / "trader_plans"
DEFAULT_HISTORY_KEEP = 10
_RUNTIME_TMP_DIR = "tmp"
_RUNTIME_REVIEW_DIR = "review"
_FORMAL_TRADER_TYPES = ("stable", "trend", "opportunistic", "explorer")
_TRADER_WINDOW_WEIGHTS: dict[str, dict[str, float]] = {
    "stable": {"5d": 0.05, "10d": 0.15, "20d": 0.40, "60d": 0.40},
    "trend": {"5d": 0.10, "10d": 0.25, "20d": 0.40, "60d": 0.25},
    "opportunistic": {"5d": 0.40, "10d": 0.35, "20d": 0.20, "60d": 0.05},
    "explorer": {"5d": 0.25, "10d": 0.35, "20d": 0.30, "60d": 0.10},
}
_TRADER_CORE_HORIZONS: dict[str, list[str]] = {
    "stable": ["20d", "60d"],
    "trend": ["10d", "20d", "60d"],
    "opportunistic": ["5d", "10d"],
    "explorer": ["10d", "20d"],
}

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
JsonDictBySymbol = dict[str, JsonDict]
JsonDictByTrader = dict[str, JsonDict]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return _safe_dict(payload) if isinstance(payload, dict) else None


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _safe_dict(raw: object) -> JsonDict:
    return {str(key): value for key, value in raw.items()} if isinstance(raw, dict) else {}


def _safe_list(raw: object) -> list[object]:
    return list(raw) if isinstance(raw, list) else []


def _safe_int(raw: object, default: int = 0) -> int:
    if not isinstance(raw, (str, bytes, bytearray, int, float)):
        return default
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
        return default


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _iter_workflow_visible_formal_plan_paths(
    reports_root: Path,
    *,
    min_as_of_date: str | None = None,
) -> list[Path]:
    if not reports_root.exists() or not reports_root.is_dir():
        return []
    out: list[Path] = []
    min_day = str(min_as_of_date or "").strip()
    for day_dir in sorted((p for p in reports_root.iterdir() if p.is_dir()), key=lambda p: p.name):
        day = str(day_dir.name or "").strip()
        if len(day) != 10:
            continue
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            continue
        if min_day and day < min_day:
            continue
        resolved = resolve_workflow_visible_formal_team_plan_path(day_dir)
        if resolved is not None:
            out.append(resolved)
    return out


def _signal_map_from_plan_payload(payload: Mapping[str, object]) -> JsonDictBySymbol:
    signals = payload.get("signals")
    out: JsonDictBySymbol = {}
    if isinstance(signals, list):
        for row in signals:
            if isinstance(row, dict):
                symbol = str(row.get("symbol") or "").strip()
                if symbol:
                    out[symbol] = dict(row)
            elif isinstance(row, str) and row.strip():
                out[row.strip()] = {"symbol": row.strip()}
    elif isinstance(signals, dict):
        for key, value in signals.items():
            symbol = str((value or {}).get("symbol") if isinstance(value, dict) else key).strip()
            if symbol:
                out[symbol] = dict(value) if isinstance(value, dict) else {"symbol": symbol}
    return out


def _reconstruct_signal_homogeneity_from_per_trader_plans(day_dir: Path) -> JsonDict | None:
    per_trader_signals: dict[str, JsonDictBySymbol] = {}
    source_paths: dict[str, str] = {}
    for trader_type in _FORMAL_TRADER_TYPES:
        path = day_dir / f"trading_plan_{trader_type}.json"
        payload = _try_read_json(path)
        if not isinstance(payload, dict):
            return None
        per_trader_signals[str(trader_type)] = _signal_map_from_plan_payload(payload)
        source_paths[str(trader_type)] = path.as_posix()

    consensus_count_by_symbol: dict[str, int] = {}
    for signal_map in per_trader_signals.values():
        for symbol in signal_map.keys():
            consensus_count_by_symbol[str(symbol)] = int(consensus_count_by_symbol.get(str(symbol), 0) + 1)

    ranked = [
        (symbol, 0.0, int(count), 0.0)
        for symbol, count in sorted(consensus_count_by_symbol.items())
    ]
    chosen = sorted(consensus_count_by_symbol.keys())
    reconstructed = compute_team_signal_homogeneity(
        per_trader_signals=cast(Any, per_trader_signals),
        ranked=ranked,
        chosen=chosen,
    )
    reconstructed["source"] = "reconstructed_from_per_trader_plans"
    reconstructed["source_scope"] = "same_day_per_trader_plans"
    reconstructed["source_plan_paths"] = source_paths
    return reconstructed


def _with_reconstructed_signal_homogeneity_if_needed(
    *,
    readonly_plan_path: Path,
    payload: Mapping[str, object],
) -> JsonDict:
    diag = _safe_dict(payload.get("diagnostics"))
    signal_h = _safe_dict(diag.get("signal_homogeneity"))
    if _safe_int(signal_h.get("trader_count")) >= int(len(_FORMAL_TRADER_TYPES)):
        return dict(payload)
    reconstructed = _reconstruct_signal_homogeneity_from_per_trader_plans(readonly_plan_path.parent)
    if not isinstance(reconstructed, dict):
        return dict(payload)
    copied = dict(payload)
    copied_diag = dict(diag)
    copied_diag["signal_homogeneity"] = reconstructed
    copied["diagnostics"] = copied_diag
    return copied


def _plan_candidate_sort_key(path: Path) -> tuple[Any, float, str]:
    try:
        mtime = float(path.stat().st_mtime)
    except OSError:
        mtime = 0.0
    return (
        _safe_iso_date(str(path.parent.name or "")) or datetime.min.date(),
        mtime,
        path.as_posix(),
    )


def _latest_plan_with_signal_homogeneity(
    reports_root: Path,
    *,
    runtime_root: Path | None = None,
) -> tuple[JsonDict | None, str]:
    candidates = sorted(
        _iter_workflow_visible_formal_plan_paths(
            reports_root,
            min_as_of_date=_resolve_epoch_reset_day(_load_account_epoch(runtime_root=runtime_root)),
        ),
        key=_plan_candidate_sort_key,
        reverse=True,
    )
    for path in candidates:
        payload = _try_read_json(path)
        if not isinstance(payload, dict):
            continue
        payload = _with_reconstructed_signal_homogeneity_if_needed(readonly_plan_path=path, payload=payload)
        diag = _safe_dict(payload.get("diagnostics"))
        if isinstance(diag.get("signal_homogeneity"), dict):
            return payload, path.as_posix()
    return None, ""


def _collect_signal_homogeneity_history(
    reports_root: Path,
    *,
    runtime_root: Path | None = None,
    keep: int = 24,
) -> JsonRows:
    rows: JsonRows = []
    candidates = sorted(
        _iter_workflow_visible_formal_plan_paths(
            reports_root,
            min_as_of_date=_resolve_epoch_reset_day(_load_account_epoch(runtime_root=runtime_root)),
        ),
        key=_plan_candidate_sort_key,
        reverse=True,
    )
    for path in candidates:
        payload = _try_read_json(path)
        if not isinstance(payload, dict):
            continue
        payload = _with_reconstructed_signal_homogeneity_if_needed(readonly_plan_path=path, payload=payload)
        diag = _safe_dict(payload.get("diagnostics"))
        signal_h = _safe_dict(diag.get("signal_homogeneity"))
        if not signal_h:
            continue
        rows.append(
            {
                "as_of_date": str(path.parent.name or ""),
                "path": path.as_posix(),
                "trader_count": _safe_int(signal_h.get("trader_count")),
                "avg_pairwise_jaccard": _safe_float_or_none(signal_h.get("avg_pairwise_jaccard")),
                "max_pairwise_jaccard": _safe_dict(signal_h.get("max_pairwise_jaccard")),
                "consensus_count_stats": _safe_dict(signal_h.get("consensus_count_stats")),
                "symbol_count_by_trader": _safe_dict(signal_h.get("symbol_count_by_trader")),
                "total_symbol_count": _signal_symbol_count_total(signal_h),
                "source": str(signal_h.get("source") or "formal_team_plan_diagnostics"),
                "source_scope": str(signal_h.get("source_scope") or "official_team_plan"),
                "source_plan_paths": (
                    signal_h.get("source_plan_paths")
                    if isinstance(signal_h.get("source_plan_paths"), dict)
                    else {}
                ),
            }
        )
        if len(rows) >= int(max(1, keep)):
            break
    return rows


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(sum(float(v) for v in values) / float(len(values)))


def _safe_float_or_none(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def _safe_float(value: object, default: float = 0.0) -> float:
    out = _safe_float_or_none(value)
    return float(default) if out is None else float(out)


def _weighted_metric_from_map(metric_map: Mapping[str, object], weights: dict[str, float]) -> float | None:
    weighted_sum = 0.0
    weight_sum = 0.0
    for horizon, weight in dict(weights or {}).items():
        value = _safe_float_or_none(metric_map.get(str(horizon)))
        if value is None:
            continue
        weighted_sum += float(value) * float(weight)
        weight_sum += float(weight)
    if weight_sum <= 0.0:
        return None
    return float(weighted_sum / weight_sum)


def _signal_symbol_count_total(signal_h: Mapping[str, object]) -> int:
    counts = _safe_dict(signal_h.get("symbol_count_by_trader"))
    total = 0
    for value in counts.values():
        if isinstance(value, (int, float)):
            total += int(value)
    return int(total)


def _safe_iso_date(value: str) -> date | None:
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except ValueError:
        return None


def _search_text_refs(repo_root: Path, pattern: str, *, limit: int = 8) -> list[str]:
    refs: list[str] = []
    search_roots = [
        repo_root / "README.md",
        repo_root / "docs",
        repo_root / "tools",
        repo_root / "zservices",
        repo_root / "tests",
        repo_root / "strategies",
    ]
    for root in search_roots:
        if root.is_file():
            paths = [root]
        elif root.exists():
            paths = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in {".py", ".md", ".json"}]
        else:
            continue
        for path in paths:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if pattern not in text:
                continue
            rel = path.relative_to(repo_root).as_posix()
            refs.append(rel)
            if len(refs) >= limit:
                return refs
    return refs


def _build_selector_money_first_summary(
    *,
    by_trader: Mapping[str, object],
    selector_repair: Mapping[str, object] | None,
) -> JsonDict:
    selector_repair_payload = _safe_dict(selector_repair)
    protocol = _safe_dict(selector_repair_payload.get("acceptance_protocol"))
    repair_summary = _safe_dict(selector_repair_payload.get("acceptance_summary"))
    window_weights_by_trader = _safe_dict(protocol.get("window_weights_by_trader")) or _TRADER_WINDOW_WEIGHTS
    core_horizons_by_trader = _safe_dict(protocol.get("core_horizons_by_trader")) or _TRADER_CORE_HORIZONS

    rows: JsonRows = []
    for trader_type in _FORMAL_TRADER_TYPES:
        payload = _safe_dict(by_trader.get(trader_type))
        topk_map = _safe_dict(payload.get("topk_quality_by_horizon"))
        rank_map = _safe_dict(payload.get("rank_ic_by_horizon"))
        decile_map = _safe_dict(payload.get("decile_spread_by_horizon"))
        weights_raw = _safe_dict(window_weights_by_trader.get(trader_type))
        weights: dict[str, float] = {}
        for key, value in (weights_raw or _TRADER_WINDOW_WEIGHTS.get(trader_type, {})).items():
            weight = _safe_float_or_none(value)
            if weight is not None:
                weights[str(key)] = float(weight)
        top10_by_horizon: dict[str, float] = {}
        rank_ic_by_horizon: dict[str, float] = {}
        decile_spread_by_horizon: dict[str, float] = {}
        sample_days_by_horizon: dict[str, int] = {}
        for horizon in ("5d", "10d", "20d", "60d"):
            topk_payload = _safe_dict(topk_map.get(horizon))
            rank_payload = _safe_dict(rank_map.get(horizon))
            decile_payload = _safe_dict(decile_map.get(horizon))
            topk_avg = _safe_float_or_none(topk_payload.get("avg_return"))
            if topk_avg is not None:
                top10_by_horizon[horizon] = float(topk_avg)
            rank_ic = _safe_float_or_none(rank_payload.get("rank_ic_mean"))
            if rank_ic is not None:
                rank_ic_by_horizon[horizon] = float(rank_ic)
            decile_spread = _safe_float_or_none(decile_payload.get("spread"))
            if decile_spread is not None:
                decile_spread_by_horizon[horizon] = float(decile_spread)
            sample_days_by_horizon[horizon] = _safe_int(rank_payload.get("sample_days"))

        weighted_top10 = _weighted_metric_from_map(top10_by_horizon, weights)
        weighted_rank_ic = _weighted_metric_from_map(rank_ic_by_horizon, weights)
        rows.append(
            {
                "trader_type": trader_type,
                "window_weights": dict(weights),
                "core_horizons": [
                    str(item or "")
                    for item in (
                        _safe_list(core_horizons_by_trader.get(trader_type))
                        or list(_TRADER_CORE_HORIZONS.get(trader_type, []))
                    )
                    if str(item or "").strip()
                ],
                "weighted_top10_avg_return": weighted_top10,
                "weighted_rank_ic_mean": weighted_rank_ic,
                "top10_avg_return_by_horizon": dict(top10_by_horizon),
                "rank_ic_by_horizon": dict(rank_ic_by_horizon),
                "decile_spread_by_horizon": dict(decile_spread_by_horizon),
                "sample_days_by_horizon": dict(sample_days_by_horizon),
                "status": (
                    "positive_or_flat"
                    if weighted_top10 is not None and weighted_top10 >= 0.0
                    else ("negative" if weighted_top10 is not None else "missing")
                ),
            }
        )

    scored_rows = [row for row in rows if row.get("weighted_top10_avg_return") is not None]
    scored_rows.sort(key=lambda row: _safe_float(row.get("weighted_top10_avg_return")), reverse=True)
    best = dict(scored_rows[0]) if scored_rows else {}
    worst = dict(scored_rows[-1]) if scored_rows else {}
    negative_count = len(
        [
            row
            for row in scored_rows
            if _safe_float(row.get("weighted_top10_avg_return")) < 0.0
        ]
    )
    status = (
        "missing"
        if not scored_rows
        else "mixed"
        if 0 < negative_count < len(scored_rows)
        else "negative"
        if negative_count == len(scored_rows)
        else "positive_or_flat"
    )
    summary_line = (
        f"selector_money_first_v2: best={best.get('trader_type')}({_safe_float(best.get('weighted_top10_avg_return')):+.4f})；"
        f"worst={worst.get('trader_type')}({_safe_float(worst.get('weighted_top10_avg_return')):+.4f})；"
        "按 trader 风格权重先看 5d/10d/20d/60d 真钱层，再看整体 profitability_gate。"
        if scored_rows
        else "selector_money_first_v2: 缺少可计算的 per-trader 多周期真钱层。"
    )
    return {
        "policy_version": str(protocol.get("version") or "selector_money_first_v2"),
        "status": status,
        "summary_line": summary_line,
        "source": "stock_selection_quality_last + stock_selector_quality_repair_last.acceptance_protocol",
        "repair_acceptance_status": str(repair_summary.get("status") or ""),
        "repair_acceptance_summary_line": str(repair_summary.get("summary_line") or ""),
        "window_weights_by_trader": dict(window_weights_by_trader or {}),
        "core_horizons_by_trader": dict(core_horizons_by_trader or {}),
        "by_trader": rows,
        "ranking_by_weighted_top10": [str(row.get("trader_type") or "") for row in scored_rows],
        "best_trader": best,
        "worst_trader": worst,
    }


def _build_quality_section(
    *,
    quality: Mapping[str, object] | None,
    promotion: Mapping[str, object] | None,
    factor_matrix: Mapping[str, object] | None,
    weekly_rollup: Mapping[str, object] | None = None,
    regime_slice: Mapping[str, object] | None = None,
    selector_repair: Mapping[str, object] | None = None,
) -> JsonDict:
    quality_payload = _safe_dict(quality)
    promotion_payload = _safe_dict(promotion)
    factor_matrix_payload = _safe_dict(factor_matrix)
    weekly_rollup_payload = _safe_dict(weekly_rollup)
    regime_slice_payload = _safe_dict(regime_slice)
    by_trader = _safe_dict(quality_payload.get("by_trader"))
    rank_ic_by_trader: dict[str, JsonDict] = {}
    for trader_type, payload in by_trader.items():
        rank_map = _safe_dict(_safe_dict(payload).get("rank_ic_by_horizon"))
        rank_ic_by_trader[str(trader_type)] = {
            horizon: _safe_dict(rank_map.get(horizon)).get("rank_ic_mean")
            for horizon in ("5d", "10d", "20d", "60d")
        }

    selector_money_first = _build_selector_money_first_summary(
        by_trader=by_trader,
        selector_repair=selector_repair,
    )
    gate = _safe_dict(promotion_payload.get("profitability_gate"))
    current_prod = _safe_dict(factor_matrix_payload.get("current_production"))
    weekly_summary = _safe_dict(weekly_rollup_payload.get("summary"))
    regime_summary = _safe_dict(regime_slice_payload.get("summary"))
    regime_rows = _safe_list(regime_slice_payload.get("slice_rows"))

    regime_best_by_trader: dict[str, JsonDict] = {}
    for trader_type in sorted(by_trader.keys()):
        rows = [
            row for row in regime_rows
            if isinstance(row, dict) and str(row.get("trader_type") or "") == str(trader_type)
        ]
        preferred = [row for row in rows if str(row.get("horizon") or "") == "20d"] or [row for row in rows if str(row.get("horizon") or "") == "10d"] or rows
        valid = [row for row in preferred if isinstance(row.get("ic_ir"), (int, float))]
        if not valid:
            continue
        best = max(valid, key=lambda item: float(item.get("ic_ir") or 0.0))
        worst = min(valid, key=lambda item: float(item.get("ic_ir") or 0.0))
        regime_best_by_trader[str(trader_type)] = {
            "best_slice_kind": str(best.get("slice_kind") or ""),
            "best_slice_value": str(best.get("slice_value") or ""),
            "best_ic_ir": float(best.get("ic_ir") or 0.0),
            "worst_slice_kind": str(worst.get("slice_kind") or ""),
            "worst_slice_value": str(worst.get("slice_value") or ""),
            "worst_ic_ir": float(worst.get("ic_ir") or 0.0),
        }
    money_first_rows = _safe_list(selector_money_first.get("by_trader"))
    money_first_by_trader = {
        str(row.get("trader_type") or ""): row
        for row in money_first_rows
        if isinstance(row, dict) and str(row.get("trader_type") or "").strip()
    }
    profitability_tail_summary_by_horizon: dict[str, JsonDict] = {}
    gate_by_horizon = _safe_dict(gate.get("by_horizon"))
    for horizon, horizon_payload in gate_by_horizon.items():
        payload = _safe_dict(horizon_payload)
        tail_diag = _safe_dict(payload.get("tail_diagnostics"))
        weakest = _safe_list(tail_diag.get("weakest_traders"))
        profitability_tail_summary_by_horizon[str(horizon)] = {
            "tail_mean_cand_minus_eq_ret": tail_diag.get("tail_mean_cand_minus_eq_ret"),
            "tail_window_ends": [
                str(item or "")
                for item in _safe_list(tail_diag.get("tail_window_ends"))
                if str(item or "").strip()
            ],
            "weakest_traders": [
                {
                    "trader_type": str(row.get("trader_type") or ""),
                    "mean_cand_minus_eq_ret": row.get("mean_cand_minus_eq_ret"),
                    "negative_weeks": _safe_int(row.get("negative_weeks")),
                    "weeks_used": _safe_int(row.get("weeks_used")),
                }
                for row in weakest[:4]
                if isinstance(row, dict)
            ],
        }
    upstream_selection_rootcause = {
        "status": "ready" if profitability_tail_summary_by_horizon else "missing",
        "summary_line": (
            "已上浮 promotion tail 拖后腿 trader："
            + "；".join(
                [
                    f"{horizon}d={','.join([str(_safe_dict(row).get('trader_type') or '') for row in _safe_list(payload.get('weakest_traders')) if str(_safe_dict(row).get('trader_type') or '')]) or '-'}"
                    for horizon, payload in profitability_tail_summary_by_horizon.items()
                ]
            )
            if profitability_tail_summary_by_horizon
            else "缺少 promotion tail rootcause"
        ),
        "by_horizon": dict(profitability_tail_summary_by_horizon),
    }
    tail_rows_by_trader: dict[str, JsonRows] = {}
    for horizon, payload in profitability_tail_summary_by_horizon.items():
        weakest_rows = _safe_list(payload.get("weakest_traders"))
        for row in weakest_rows:
            if not isinstance(row, dict):
                continue
            trader_type = str(row.get("trader_type") or "").strip()
            if not trader_type:
                continue
            copied = dict(row)
            copied["horizon"] = str(horizon)
            tail_rows_by_trader.setdefault(trader_type, []).append(copied)

    priority_rows: JsonRows = []
    tier_rank = {"high": 0, "medium": 1, "observe": 2}
    all_traders = sorted(
        {
            *[str(key) for key in by_trader.keys()],
            *[str(key) for key in money_first_by_trader.keys()],
            *_FORMAL_TRADER_TYPES,
        }
    )
    for trader_type in all_traders:
        tail_weakest_rows: JsonRows = list(tail_rows_by_trader.get(trader_type, []))
        blocking_horizons = sorted(
            {
                str(row.get("horizon") or "")
                for row in tail_weakest_rows
                if str(row.get("horizon") or "").strip()
            },
            key=lambda item: (int(item) if str(item).isdigit() else 9999, str(item)),
        )
        blocking_horizon_labels = [f"{h}d" if str(h).isdigit() else str(h) for h in blocking_horizons]
        tail_negative_signal_count = int(len(blocking_horizons))
        tail_negative_weeks = 0
        for row in tail_weakest_rows:
            tail_negative_weeks += _safe_int(row.get("negative_weeks"))
        avg_tail_cand_minus_eq = _mean(
            [
                _safe_float(row.get("mean_cand_minus_eq_ret"))
                for row in tail_weakest_rows
                if _safe_float_or_none(row.get("mean_cand_minus_eq_ret")) is not None
            ]
        )
        money_row = money_first_by_trader.get(trader_type) if isinstance(money_first_by_trader.get(trader_type), dict) else {}
        weighted_top10_avg_return = _safe_float_or_none((money_row or {}).get("weighted_top10_avg_return"))
        weighted_rank_ic_mean = _safe_float_or_none((money_row or {}).get("weighted_rank_ic_mean"))
        if tail_negative_signal_count >= 2:
            priority_tier = "high"
        elif tail_negative_signal_count == 1:
            priority_tier = "medium"
        else:
            priority_tier = "observe"
        reason_parts: list[str] = []
        if tail_negative_signal_count >= 2:
            reason_parts.append(f"同时出现在 {','.join(blocking_horizon_labels)} promotion tail")
        elif tail_negative_signal_count == 1:
            reason_parts.append(f"出现在 {blocking_horizon_labels[0]} promotion tail")
        else:
            reason_parts.append("当前不在 promotion tail weakest traders")
        if weighted_top10_avg_return is None:
            reason_parts.append("selector_money_first_v2 缺少加权真钱层")
        elif weighted_top10_avg_return < 0.0:
            reason_parts.append(f"selector_money_first_v2 加权真钱层为负({weighted_top10_avg_return:+.4f})")
        else:
            reason_parts.append(f"selector_money_first_v2 加权真钱层为正({weighted_top10_avg_return:+.4f})")
        regime_hint = regime_best_by_trader.get(trader_type) if isinstance(regime_best_by_trader.get(trader_type), dict) else {}
        priority_rows.append(
            {
                "trader_type": trader_type,
                "priority_tier": priority_tier,
                "blocking_horizons": blocking_horizon_labels,
                "tail_negative_signal_count": tail_negative_signal_count,
                "tail_negative_weeks": tail_negative_weeks,
                "avg_tail_cand_minus_eq_ret": avg_tail_cand_minus_eq,
                "weighted_top10_avg_return": weighted_top10_avg_return,
                "weighted_rank_ic_mean": weighted_rank_ic_mean,
                "money_first_status": str((money_row or {}).get("status") or "missing"),
                "reason": "；".join(reason_parts),
                "next_focus": (
                    "优先做该 trader 的 feature_scope / 弱因子修订配对实验"
                    if priority_tier == "high"
                    else "单线修复并继续观察是否扩散到更多 horizon"
                    if priority_tier == "medium"
                    else "暂不抢占主修复顺位，保留观察与证据冻结"
                ),
                "best_regime_hint": (
                    {
                        "slice_kind": str(regime_hint.get("best_slice_kind") or ""),
                        "slice_value": str(regime_hint.get("best_slice_value") or ""),
                        "best_ic_ir": _safe_float_or_none(regime_hint.get("best_ic_ir")),
                    }
                    if regime_hint
                    else {}
                ),
            }
        )
    priority_rows.sort(
        key=lambda row: (
            tier_rank.get(str(row.get("priority_tier") or "observe"), 9),
            -_safe_int(row.get("tail_negative_signal_count")),
            _safe_float(row.get("weighted_top10_avg_return"), 999.0),
            str(row.get("trader_type") or ""),
        )
    )
    tier_groups: dict[str, list[str]] = {"high": [], "medium": [], "observe": []}
    for row in priority_rows:
        tier_groups.setdefault(str(row.get("priority_tier") or "observe"), []).append(str(row.get("trader_type") or ""))
    summary_parts: list[str] = []
    if tier_groups["high"]:
        summary_parts.append(f"先修={'/'.join([item for item in tier_groups['high'] if item])}")
    if tier_groups["medium"]:
        summary_parts.append(f"次修={'/'.join([item for item in tier_groups['medium'] if item])}")
    if tier_groups["observe"]:
        summary_parts.append(f"观察={'/'.join([item for item in tier_groups['observe'] if item])}")
    upstream_selection_repair_priority = {
        "status": "ready" if priority_rows else "missing",
        "summary_line": "；".join(summary_parts) if summary_parts else "缺少 upstream selection repair priority",
        "priority_rows": priority_rows,
        "priority_rule": "同现 20d/60d weakest_traders=high；单 horizon=medium；其余=observe；同 tier 内按加权真钱层更差者优先。",
    }
    return {
        "stock_selection_quality_generated_at": str(quality_payload.get("generated_at") or ""),
        "stock_selection_window_end": str(quality_payload.get("window_end") or ""),
        "profitability_gate_status": str(gate.get("status") or ""),
        "profitability_gate_reason": str(gate.get("reason") or ""),
        "profitability_gate_core_horizons": sorted([str(k) for k in _safe_dict(gate.get("by_horizon"))]),
        "profitability_tail_summary_by_horizon": dict(profitability_tail_summary_by_horizon),
        "upstream_selection_rootcause": upstream_selection_rootcause,
        "upstream_selection_repair_priority": upstream_selection_repair_priority,
        "rank_ic_by_trader": rank_ic_by_trader,
        "selector_money_first_v2": selector_money_first,
        "current_selector_version": str(current_prod.get("version_id") or ""),
        "feature_scope_by_trader": _safe_dict(current_prod.get("feature_scope_by_trader")),
        "pending_factor_review_count": len(_safe_list(factor_matrix_payload.get("pending_review_experiments"))),
        "weekly_rollup_status": str(weekly_rollup_payload.get("status") or ""),
        "weekly_rollup_as_of_date": str(weekly_rollup_payload.get("as_of_date") or ""),
        "weekly_rollup_lane_snapshot_counts": _safe_dict(weekly_summary.get("lane_snapshot_counts")),
        "weekly_rollup_lane_week_counts": _safe_dict(weekly_summary.get("lane_week_counts")),
        "regime_slice_status": str(regime_slice_payload.get("status") or ""),
        "regime_slice_as_of_date": str(regime_slice_payload.get("as_of_date") or ""),
        "regime_slice_row_count": _safe_int(regime_summary.get("slice_row_count")),
        "regime_slice_best_by_trader": regime_best_by_trader,
    }


def _build_posterior_step_c_review(posterior_diag: Mapping[str, object]) -> JsonDict:
    windows_used = _safe_int(posterior_diag.get("windows_used"))
    traders_ready_count = _safe_int(posterior_diag.get("traders_ready_count"))
    min_windows_required = 12
    min_traders_required = 4
    blocking_reasons: list[str] = []
    if windows_used < min_windows_required:
        blocking_reasons.append("project_windows_below_minimum")
    if traders_ready_count < min_traders_required:
        blocking_reasons.append("trader_ready_count_below_minimum")
    ready = not blocking_reasons
    return {
        "ready": bool(ready),
        "reason": "" if ready else ",".join(blocking_reasons),
        "summary_line": (
            f"Step C posterior 评审已满足项目级最小样本：windows_used={windows_used}，traders_ready_count={traders_ready_count}。"
            if ready
            else f"Step C posterior 评审仍未满足项目级最小样本：windows_used={windows_used}/{min_windows_required}，traders_ready_count={traders_ready_count}/{min_traders_required}。"
        ),
        "min_windows_required": int(min_windows_required),
        "min_traders_required": int(min_traders_required),
        "windows_used": int(windows_used),
        "traders_ready_count": int(traders_ready_count),
        "blocking_reasons": blocking_reasons,
    }


def _build_homogeneity_section(
    *,
    homogeneity: Mapping[str, object] | None,
    latest_plan: Mapping[str, object] | None,
    latest_plan_path: str,
    signal_homogeneity_history: JsonRows | None = None,
) -> JsonDict:
    homogeneity_payload = _safe_dict(homogeneity)
    summary = _safe_dict(homogeneity_payload.get("summary"))
    training_audit = _safe_dict(summary.get("training_schedule_profile_audit"))
    compare_audit = _safe_dict(summary.get("compare_score_weight_audit"))
    signal_h: JsonDict = {}
    if isinstance(latest_plan, dict):
        diag = _safe_dict(latest_plan.get("diagnostics"))
        signal_h = _safe_dict(diag.get("signal_homogeneity"))
    signal_source = str(signal_h.get("source") or "formal_team_plan_diagnostics") if signal_h else ""
    history = list(signal_homogeneity_history or [])
    avg_jaccards = [
        value
        for row in history
        for value in [_safe_float_or_none(row.get("avg_pairwise_jaccard"))]
        if value is not None
    ]
    full_trader_rows = [row for row in history if _safe_int(row.get("trader_count")) >= 4]
    informative_full_trader_rows = [
        row for row in full_trader_rows
        if _safe_int(row.get("total_symbol_count")) > 0
    ]
    latest_full_trader = None
    if full_trader_rows:
        latest_full_trader = max(
            full_trader_rows,
            key=lambda row: (
                _safe_iso_date(str(row.get("as_of_date") or "")) or datetime.min.date(),
                str(row.get("path") or ""),
            ),
        )
    latest_informative_full_trader = None
    if informative_full_trader_rows:
        latest_informative_full_trader = max(
            informative_full_trader_rows,
            key=lambda row: (
                _safe_iso_date(str(row.get("as_of_date") or "")) or datetime.min.date(),
                str(row.get("path") or ""),
            ),
        )
    all_history_dates = [
        d
        for d in [_safe_iso_date(str(row.get("as_of_date") or "")) for row in history]
        if d is not None
    ]
    latest_any_date = max(all_history_dates) if all_history_dates else None
    latest_full_date = _safe_iso_date(str((latest_full_trader or {}).get("as_of_date") or ""))
    latest_informative_full_date = _safe_iso_date(str((latest_informative_full_trader or {}).get("as_of_date") or ""))
    full_trader_age_days = (
        int((latest_any_date - latest_full_date).days)
        if latest_any_date is not None and latest_full_date is not None
        else None
    )
    informative_full_trader_age_days = (
        int((latest_any_date - latest_informative_full_date).days)
        if latest_any_date is not None and latest_informative_full_date is not None
        else None
    )
    history_summary = {
        "sample_count": int(len(history)),
        "full_trader_sample_count": int(len(full_trader_rows)),
        "informative_full_trader_sample_count": int(len(informative_full_trader_rows)),
        "avg_pairwise_jaccard_mean": _mean(avg_jaccards),
        "latest_full_trader_sample_path": str((latest_full_trader or {}).get("path") or ""),
        "latest_full_trader_sample_as_of_date": str((latest_full_trader or {}).get("as_of_date") or ""),
        "latest_full_trader_sample_age_days_vs_latest_signal": full_trader_age_days,
        "latest_full_trader_sample": dict(latest_full_trader or {}),
        "latest_informative_full_trader_sample_path": str((latest_informative_full_trader or {}).get("path") or ""),
        "latest_informative_full_trader_sample_as_of_date": str((latest_informative_full_trader or {}).get("as_of_date") or ""),
        "latest_informative_full_trader_sample_age_days_vs_latest_signal": informative_full_trader_age_days,
        "latest_informative_full_trader_sample": dict(latest_informative_full_trader or {}),
        "status": (
            "historical_ready"
            if len(informative_full_trader_rows) >= 3
            and (informative_full_trader_age_days is None or informative_full_trader_age_days <= 60)
            else "historical_stale"
            if len(informative_full_trader_rows) >= 3
            else "full_trader_samples_without_symbols"
            if len(full_trader_rows) >= 1 and len(informative_full_trader_rows) == 0
            else "insufficient_full_trader_history"
            if history
            else "missing"
        ),
    }
    latest_signal_symbol_count = _signal_symbol_count_total(signal_h) if signal_h else 0
    latest_signal_full_ready = _safe_int(signal_h.get("trader_count")) >= int(len(_FORMAL_TRADER_TYPES))
    latest_informative_full_trader_payload = _safe_dict(latest_informative_full_trader)
    latest_informative_avg_jaccard = _safe_float_or_none(
        latest_informative_full_trader_payload.get("avg_pairwise_jaccard")
    )
    latest_informative_summary = {
        "available": bool(latest_informative_full_trader),
        "as_of_date": str(latest_informative_full_trader_payload.get("as_of_date") or ""),
        "path": str(latest_informative_full_trader_payload.get("path") or ""),
        "source": str(latest_informative_full_trader_payload.get("source") or ""),
        "avg_pairwise_jaccard": latest_informative_avg_jaccard,
        "max_pairwise_jaccard": _safe_dict(latest_informative_full_trader_payload.get("max_pairwise_jaccard")),
        "consensus_count_stats": _safe_dict(latest_informative_full_trader_payload.get("consensus_count_stats")),
        "symbol_count_by_trader": _safe_dict(latest_informative_full_trader_payload.get("symbol_count_by_trader")),
        "total_symbol_count": _safe_int(latest_informative_full_trader_payload.get("total_symbol_count")),
        "age_days_vs_latest_signal": informative_full_trader_age_days,
    }
    trader_style_divergence_facts = {
        "official_latest_path": latest_plan_path,
        "official_latest_full_trader_ready": latest_signal_full_ready,
        "official_latest_informative": bool(latest_signal_full_ready and latest_signal_symbol_count > 0),
        "official_latest_symbol_count_total": latest_signal_symbol_count,
        "latest_informative_signal_sample": latest_informative_summary,
        "rl_behavior_divergence_alert_level": str(summary.get("divergence_alert_level") or ""),
        "rl_behavior_research_gate_status": str(summary.get("research_gate_status") or ""),
        "rl_behavior_research_gate_summary_line": str(summary.get("research_gate_summary_line") or ""),
        "review_focus": (
            "observe_latest_official_sample"
            if bool(latest_signal_full_ready and latest_signal_symbol_count > 0)
            else "wait_next_official_signal"
            if bool(latest_informative_full_trader)
            else "collect_more_full_trader_samples"
        ),
    }
    divergence_readiness_reasons: list[str] = []
    if not latest_signal_full_ready:
        divergence_readiness_reasons.append("official_latest_not_full_trader_ready")
    if latest_signal_full_ready and latest_signal_symbol_count <= 0:
        divergence_readiness_reasons.append("official_latest_sample_without_symbols")
    if bool(latest_informative_full_trader) and _safe_int(latest_informative_summary.get("total_symbol_count")) <= 1:
        divergence_readiness_reasons.append("latest_informative_sample_too_thin")
    if str(summary.get("research_gate_status") or "") and str(summary.get("research_gate_status") or "") != "pass":
        divergence_readiness_reasons.append("rl_behavior_divergence_not_ready")
    divergence_readiness_status = (
        "ready_on_latest_official_sample"
        if bool(latest_signal_full_ready and latest_signal_symbol_count > 0)
        else "blocked_latest_official_sample_without_symbols"
        if bool(latest_signal_full_ready)
        else "blocked_latest_official_not_full_trader_ready"
        if bool(latest_informative_full_trader)
        else "insufficient_signal_samples"
    )
    divergence_readiness_summary_line = (
        f"可直接复核 latest official 样本：latest symbol_count_total={latest_signal_symbol_count}。"
        if divergence_readiness_status == "ready_on_latest_official_sample"
        else (
            "latest official 当前无票可比；最近一次 informative 样本只作为历史参考，"
            f"不作为当前复核依据：{latest_informative_summary.get('as_of_date') or '-'}。"
        )
        if divergence_readiness_status == "blocked_latest_official_sample_without_symbols"
        else (
            "latest official 尚未覆盖全 Trader；最近一次 informative 样本只作为历史参考，"
            f"不作为当前复核依据：{latest_informative_summary.get('as_of_date') or '-'}。"
        )
        if divergence_readiness_status == "blocked_latest_official_not_full_trader_ready"
        else "当前还缺少可用于 trader 风格差异复核的 full-trader 信号样本。"
    )
    trader_style_divergence_review_readiness = {
        "status": divergence_readiness_status,
        "summary_line": divergence_readiness_summary_line,
        "blocking_reasons": divergence_readiness_reasons,
        "next_focus": str(trader_style_divergence_facts.get("review_focus") or ""),
        "official_latest_full_trader_ready": bool(latest_signal_full_ready),
        "official_latest_informative": bool(latest_signal_full_ready and latest_signal_symbol_count > 0),
        "official_latest_symbol_count_total": int(latest_signal_symbol_count),
        "latest_informative_sample_available": bool(latest_informative_full_trader),
        "latest_informative_sample_role": "historical_reference_only",
        "latest_informative_sample_as_of_date": str(latest_informative_summary.get("as_of_date") or ""),
        "latest_informative_sample_total_symbol_count": _safe_int(latest_informative_summary.get("total_symbol_count")),
    }
    return {
        "rl_training_homogeneity_as_of_date": str(homogeneity_payload.get("as_of_date") or ""),
        "divergence_alert_level": str(summary.get("divergence_alert_level") or ""),
        "research_gate_status": str(summary.get("research_gate_status") or ""),
        "research_gate_summary_line": str(summary.get("research_gate_summary_line") or ""),
        "training_schedule_profile_audit": training_audit,
        "compare_score_weight_audit": compare_audit,
        "latest_signal_homogeneity_path": latest_plan_path,
        "latest_signal_homogeneity_source": signal_source,
        "latest_signal_homogeneity_full_trader_ready": latest_signal_full_ready,
        "latest_signal_homogeneity_symbol_count_total": latest_signal_symbol_count,
        "latest_signal_homogeneity_informative": bool(latest_signal_full_ready and latest_signal_symbol_count > 0),
        "latest_informative_signal_homogeneity_summary": latest_informative_summary,
        "trader_style_divergence_facts": trader_style_divergence_facts,
        "trader_style_divergence_review_readiness": trader_style_divergence_review_readiness,
        "latest_signal_homogeneity": signal_h,
        "signal_homogeneity_history_summary": history_summary,
    }


def _build_downstream_section(
    *,
    offline_eval: Mapping[str, object] | None,
    promotion: Mapping[str, object] | None,
    profit_path: Mapping[str, object] | None,
    seat_budget: Mapping[str, object] | None,
    posterior: Mapping[str, object] | None,
    mode_policy: Mapping[str, object] | None,
    team_policy: Mapping[str, object] | None,
) -> JsonDict:
    offline_eval_payload = _safe_dict(offline_eval)
    promotion_payload = _safe_dict(promotion)
    profit_path_payload = _safe_dict(profit_path)
    seat_budget_payload = _safe_dict(seat_budget)
    posterior_payload = _safe_dict(posterior)
    mode_policy_payload = _safe_dict(mode_policy)
    team_policy_payload = _safe_dict(team_policy)
    profit_results = _safe_dict(profit_path_payload.get("results"))
    profit_summary = _safe_dict(profit_path_payload.get("summary"))
    seat_summary = _safe_dict(profit_results.get("seat_capacity_pressure"))
    behavior_watch = _safe_dict(profit_results.get("behavior_quality_watch"))
    loss_layer_summary = _safe_dict(profit_results.get("loss_layer_summary"))
    return {
        "offline_eval_window_end": str(offline_eval_payload.get("window_end") or ""),
        "promotion_generated_at": str(promotion_payload.get("generated_at") or ""),
        "promotion_recommendation": _safe_dict(promotion_payload.get("recommendation")),
        "profit_path_generated_at": str(profit_path_payload.get("generated_at") or ""),
        "profit_path_summary": profit_summary,
        "profit_path_aggregate": _safe_dict(profit_path_payload.get("aggregate")),
        "loss_layer_summary": loss_layer_summary,
        "seat_capacity_pressure": seat_summary,
        "behavior_quality_watch": behavior_watch,
        "seat_budget_reason": str(seat_budget_payload.get("reason") or ""),
        "seat_budget_apply_mode_effective": str(seat_budget_payload.get("apply_mode_effective") or ""),
        "seat_budget_evidence_source_summary": _safe_dict(seat_budget_payload.get("evidence_source_summary")),
        "posterior_diagnostics": _safe_dict(posterior_payload.get("diagnostics")),
        "mode_policy_decision": _safe_dict(mode_policy_payload.get("decision")),
        "mode_policy_diagnostics": _safe_dict(mode_policy_payload.get("diagnostics")),
        "team_policy_status": str(team_policy_payload.get("status") or ""),
        "team_policy_generated_at": str(team_policy_payload.get("generated_at") or ""),
    }


def _build_boundary_section(repo_root: Path) -> JsonDict:
    return {
        "unified_evaluation_center_boundary": {
            "status": "entry_contract_backtest_facts_only",
            "summary": "统一评估中心仍应只负责统一入口、统一契约、统一回测事实，不生成第二套赚钱裁决。",
            "contract_refs": [
                "docs/howto/evaluation_entrypoints.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "tests/backtest/test_unified_backtest_metrics_convergence.py",
                "tests/backtest/test_unified_backtest_engine_facts_contract.py",
                "tests/unit/test_no_new_direct_backtest_entrypoints.py",
            ],
            "search_hits": {
                "UnifiedTrainingEvaluator": _search_text_refs(repo_root, "UnifiedTrainingEvaluator"),
                "EvaluationResult": _search_text_refs(repo_root, "EvaluationResult"),
                "profitability_gate": _search_text_refs(repo_root, "profitability_gate"),
                "seat_budget": _search_text_refs(repo_root, "seat_budget"),
                "reentry_governance": _search_text_refs(repo_root, "reentry_governance"),
            },
        },
        "profitability_gate_boundary": {
            "status": "gate_and_promotion_only",
            "summary": "profitability_gate 继续负责整体股票池健康提示与晋级证据，不负责替代 per-trader 因子实验或新建 trader posterior 主链。",
            "contract_refs": [
                "README.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "runtime_data/promotion_evidence_last.json",
            ],
            "search_hits": {
                "profitability_gate": _search_text_refs(repo_root, "profitability_gate"),
                "position_sizing_posterior": _search_text_refs(repo_root, "position_sizing_posterior"),
                "stock_selector_factor_matrix": _search_text_refs(repo_root, "stock_selector_factor_matrix"),
            },
        },
        "seat_reentry_boundary": {
            "status": "execution_governance_only",
            "summary": "seat_budget / reentry governance 继续负责正式执行约束与座位治理，不替代上游选股修复，也不扩成第二排序或第二晋级中心。",
            "contract_refs": [
                "README.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "runtime_data/team_seat_budget_last.json",
            ],
            "search_hits": {
                "seat_budget": _search_text_refs(repo_root, "seat_budget"),
                "reentry_governance": _search_text_refs(repo_root, "reentry_governance"),
                "capped_reentry": _search_text_refs(repo_root, "capped_reentry"),
            },
        },
    }


def _build_stage2_split(
    *,
    quality_section: Mapping[str, object],
    homogeneity_section: Mapping[str, object],
    downstream_section: Mapping[str, object],
) -> JsonDict:
    gate_fail = str(quality_section.get("profitability_gate_status") or "") == "fail"
    posterior_diag = _safe_dict(downstream_section.get("posterior_diagnostics"))
    posterior_ready = bool(posterior_diag.get("ready_for_governed_enforce"))
    seat_summary = _safe_dict(downstream_section.get("seat_capacity_pressure"))
    seat_block = str(_safe_dict(seat_summary.get("team_budget_summary")).get("reason") or "") == "ok"
    behavior_watch = _safe_dict(downstream_section.get("behavior_quality_watch"))
    blockers = _safe_list(behavior_watch.get("blockers"))
    homogeneity_line = str(homogeneity_section.get("research_gate_summary_line") or "")
    money_first = _safe_dict(quality_section.get("selector_money_first_v2"))

    if gate_fail:
        return {
            "decision": "prefer_3B_supervised",
            "primary_evidence": [
                f"selector_money_first_v2={money_first.get('status')}:{money_first.get('summary_line')}",
                f"profitability_gate={quality_section.get('profitability_gate_status')}:{quality_section.get('profitability_gate_reason')}",
                f"current_selector_version={quality_section.get('current_selector_version')}",
                f"training_homogeneity={homogeneity_line}",
                f"behavior_blockers={blockers}",
            ],
            "rejected_option_reason": "posterior 当前仍是 insufficient_posterior_data；阶段 3B 必须先按 trader 风格权重看 5d/10d/20d/60d 真钱层，再决定修哪类题库；若先做 3A，更像在放大或解释弱输入。",
            "required_validation_class": "A/B 先行；3B 正式实现前至少补到 D/E 类",
            "stop_condition": "若后续 selector_money_first_v2、stock_selection_quality、per-trader 质量切片与 profit_path 不能继续支持“上游更弱或题库需修”结论，则退回 hold_for_more_evidence。",
        }
    if posterior_ready and seat_block:
        mode_policy_decision = _safe_dict(downstream_section.get("mode_policy_decision"))
        return {
            "decision": "prefer_3A_bayes_kelly",
            "primary_evidence": [
                f"posterior_ready={posterior_diag.get('ready_for_governed_enforce')}",
                f"mode_policy={mode_policy_decision.get('mode_selected')}",
            ],
            "rejected_option_reason": "上游候选质量当前未显示为主阻断，先补仓位可信度与调仓证据更省心。",
            "required_validation_class": "D/E",
            "stop_condition": "若 posterior 证据重新退化为 insufficient 或与 promotion/profit_path 冲突，则暂停 3A。",
        }
    return {
        "decision": "hold_for_more_evidence",
        "primary_evidence": [
            f"selector_money_first_v2={money_first.get('status')}",
            f"profitability_gate={quality_section.get('profitability_gate_status')}",
            f"posterior_ready={posterior_diag.get('ready_for_governed_enforce')}",
            f"behavior_blockers={blockers}",
        ],
        "rejected_option_reason": "当前证据同时指向上游弱题库、seat/风险约束、posterior 数据不足；直接进入 3A/3B 任一正式实现都容易误归因。",
        "required_validation_class": "A/B/C",
        "stop_condition": "补齐阶段 1 只读根因复核后，再决定 3A/3B 顺序。",
    }


def _build_rl_closure_readiness(
    *,
    quality_section: Mapping[str, object],
    homogeneity_section: Mapping[str, object],
    downstream_section: Mapping[str, object],
) -> JsonDict:
    posterior_diag = _safe_dict(downstream_section.get("posterior_diagnostics"))
    behavior_watch = _safe_dict(downstream_section.get("behavior_quality_watch"))
    blockers = _safe_list(behavior_watch.get("blockers"))
    gate_status = str(quality_section.get("profitability_gate_status") or "")
    homogeneity_status = str(homogeneity_section.get("research_gate_status") or "")
    posterior_step_c_review = _build_posterior_step_c_review(posterior_diag)
    ready = (
        gate_status == "pass"
        and bool(posterior_step_c_review.get("ready"))
        and homogeneity_status == "pass"
        and not blockers
    )
    return {
        "schema_version": "rl_closure_readiness_v0",
        "status": "ready_for_shadow_replay" if ready else "not_ready",
        "formal_mainline_change_allowed": False,
        "step_c_review_ready": bool(ready),
        "reason": "prerequisites_ready_for_shadow_only" if ready else "upstream_or_posterior_or_behavior_evidence_not_ready",
        "must_hold_before_reward_project": [
            "上游股票池不再持续弱于等权基线",
            "trader 风格差异与 selector 个性化输入已有稳定证据",
            "posterior / Team Gate / seat 约束已能解释主要损耗",
            "影子回放证明 RL 收口不会误伤赚钱能力",
        ],
        "current_evidence": {
            "profitability_gate_status": gate_status,
            "profitability_gate_reason": str(quality_section.get("profitability_gate_reason") or ""),
            "profitability_gate_core_horizons": [
                str(item or "")
                for item in _safe_list(quality_section.get("profitability_gate_core_horizons"))
                if str(item or "")
            ],
            "upstream_selection_rootcause": _safe_dict(quality_section.get("upstream_selection_rootcause")),
            "profitability_tail_summary_by_horizon": _safe_dict(
                quality_section.get("profitability_tail_summary_by_horizon")
            ),
            "homogeneity_research_gate_status": homogeneity_status,
            "posterior_ready_for_governed_enforce": bool(posterior_diag.get("ready_for_governed_enforce")),
            "posterior_step_c_review_ready": bool(posterior_step_c_review.get("ready")),
            "posterior_step_c_review_reason": str(posterior_step_c_review.get("reason") or ""),
            "posterior_step_c_review_summary_line": str(posterior_step_c_review.get("summary_line") or ""),
            "posterior_reason": str(posterior_diag.get("reason") or ""),
            "posterior_windows_used": _safe_int(posterior_diag.get("windows_used")),
            "posterior_traders_ready_count": _safe_int(posterior_diag.get("traders_ready_count")),
            "behavior_blockers": blockers,
        },
        "rl_feedback_policy": "readonly_shadow_only",
    }


def _build_deferred_candidate_review() -> JsonDict:
    rows = [
        {
            "key": "scarcity_value_score",
            "decision": "defer",
            "why": "crowding 是否真有赚钱信息还没被同窗口回放证明，不能直接变成排序或门禁。",
            "entry_condition": "先有只读 crowding/scarcity 分窗口有效性报告，再申请 C/D 类 shadow。",
        },
        {
            "key": "replacement_advantage_score",
            "decision": "defer",
            "why": "当前已有 reentry governance、seat budget 和 order builder 风险约束；直接新增 replacement gate 会形成第二执行裁决。",
            "entry_condition": "先证明现有执行约束仍解释不了损耗，再做只读 replacement 机会成本报告。",
        },
        {
            "key": "bandit_shadow",
            "decision": "defer",
            "why": "Team Gate 已有 off|shadow|apply 地基，先把现有 compare 和解释字段做厚，比另起 Bandit 更省心。",
            "entry_condition": "Team Gate compare 连续显示权重治理仍不足，且不与 promotion_evidence / profit_path 冲突。",
        },
        {
            "key": "imitation_learning",
            "decision": "defer",
            "why": "老师动作样本还没有被固定赚钱证据验证；现在做会学到噪声动作。",
            "entry_condition": "先形成稳定、可追溯、已验证赚钱的老师动作样本。",
        },
        {
            "key": "execution_intelligence",
            "decision": "defer",
            "why": "阶段 1 尚未证明执行层是主损耗来源；过早增强执行智能会掩盖上游选股和中游治理问题。",
            "entry_condition": "上游与 posterior 已稳定，但 profit_path 仍显示执行约束是主损耗。",
        },
    ]
    return {
        "schema_version": "deferred_candidate_review_v0",
        "status": "all_deferred",
        "formal_change_allowed": False,
        "rows": rows,
    }


def generate_fix_jiaqiang_stage1_rootcause_report(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    reports_root: Path = DEFAULT_REPORTS_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> JsonDict:
    repo_root = input_root.parent
    review_root = output_root / _RUNTIME_REVIEW_DIR
    out_last = review_root / "fix_jiaqiang_stage1_rootcause_last.json"
    hist_dir = review_root / "fix_jiaqiang_stage1_rootcause_history"

    quality = _try_read_json(input_root / "stock_selection_quality_last.json")
    homogeneity = _try_read_json(input_root / "tmp" / "rl_training_homogeneity_last.json")
    offline_eval = _try_read_json(input_root / "trading_plan_offline_eval_last.json")
    promotion = _try_read_json(input_root / "promotion_evidence_last.json")
    profit_path = _try_read_json(input_root / "profit_path_diagnostics_last.json")
    team_policy = _try_read_json(input_root / "market_env_trader_weight_policy_last.json")
    posterior = _try_read_json(input_root / "position_sizing_posterior_last.json")
    mode_policy = _try_read_json(input_root / "position_sizing_mode_policy_last.json")
    seat_budget = _try_read_json(input_root / "team_seat_budget_last.json")
    factor_matrix = _try_read_json(input_root / "stock_selector_factor_matrix.json")
    weekly_rollup = _try_read_json(input_root / "stock_selection_quality_weekly_rollup_last.json")
    regime_slice = _try_read_json(input_root / "stock_selection_quality_regime_slice_last.json")
    selector_repair = _try_read_json(input_root / "stock_selector_quality_repair_last.json")
    latest_plan, latest_plan_path = _latest_plan_with_signal_homogeneity(
        reports_root,
        runtime_root=input_root,
    )
    signal_homogeneity_history = _collect_signal_homogeneity_history(
        reports_root,
        runtime_root=input_root,
    )

    quality_section = _build_quality_section(
        quality=quality,
        promotion=promotion,
        factor_matrix=factor_matrix,
        weekly_rollup=weekly_rollup,
        regime_slice=regime_slice,
        selector_repair=selector_repair,
    )
    homogeneity_section = _build_homogeneity_section(
        homogeneity=homogeneity,
        latest_plan=latest_plan,
        latest_plan_path=latest_plan_path,
        signal_homogeneity_history=signal_homogeneity_history,
    )
    downstream_section = _build_downstream_section(
        offline_eval=offline_eval,
        promotion=promotion,
        profit_path=profit_path,
        seat_budget=seat_budget,
        posterior=posterior,
        mode_policy=mode_policy,
        team_policy=team_policy,
    )
    boundary_section = _build_boundary_section(repo_root)
    stage2_split = _build_stage2_split(
        quality_section=quality_section,
        homogeneity_section=homogeneity_section,
        downstream_section=downstream_section,
    )
    rl_closure_readiness = _build_rl_closure_readiness(
        quality_section=quality_section,
        homogeneity_section=homogeneity_section,
        downstream_section=downstream_section,
    )
    deferred_candidate_review = _build_deferred_candidate_review()
    selector_money_first_summary = _safe_dict(quality_section.get("selector_money_first_v2"))
    posterior_diagnostics_summary = _safe_dict(_safe_dict(posterior).get("diagnostics"))
    homogeneity_history_summary = _safe_dict(
        homogeneity_section.get("signal_homogeneity_history_summary")
    )

    confirmed_facts = [
        {
            "id": "upstream_candidate_pool_still_weak",
            "status": "confirmed",
            "summary": f"selector_money_first_v2 当前为 `{selector_money_first_summary.get('status') or ''}`；promotion_evidence 的 profitability_gate 当前为 `{quality_section.get('profitability_gate_status')}`，原因 `{quality_section.get('profitability_gate_reason')}`。阶段 3B 必须先按 trader 风格权重看 5d/10d/20d/60d 真钱层，再判断整体股票池健康。",
            "sources": [
                "runtime_data/promotion_evidence_last.json",
                "runtime_data/stock_selection_quality_last.json",
                "runtime_data/stock_selector_quality_repair_last.json",
            ],
        },
        {
            "id": "trend_per_trader_scope_already_produced_first_gain",
            "status": "confirmed",
            "summary": "fix-rl-3 已把 trend 个性因子正式写入 selector registry，说明“按 trader 区分上游题目”不是空想，至少已有一条生产样例成立。",
            "sources": [
                "runtime_data/stock_selector_factor_matrix.json",
                "runtime_data/stock_selector_registry__global.json",
                "fix-rl-3.md",
            ],
        },
        {
            "id": "posterior_chain_not_ready_to_be_primary_fix",
            "status": "confirmed",
            "summary": f"position_sizing_posterior 当前 diagnostics=`{posterior_diagnostics_summary.get('reason') or ''}`，还没 ready_for_governed_enforce；现在先做 3A 风险较高。",
            "sources": [
                "runtime_data/position_sizing_posterior_last.json",
                "runtime_data/position_sizing_mode_policy_last.json",
            ],
        },
        {
            "id": "seat_and_global_risk_pressure_are_real",
            "status": "confirmed",
            "summary": "profit_path_diagnostics 与 team_seat_budget 都显示全局风险阻断、seat 冻结和 same_symbol crowding 正在吃掉计划空间，这是真实利润损耗层，不应忽略。",
            "sources": [
                "runtime_data/profit_path_diagnostics_last.json",
                "runtime_data/team_seat_budget_last.json",
            ],
        },
        {
            "id": "unified_evaluation_center_boundary_should_not_expand",
            "status": "confirmed",
            "summary": "统一评估中心当前仍应只保留统一入口、统一契约、统一回测事实；阶段 1 不应把它扩成第二报告中心或第二晋级裁决中心。",
            "sources": [
                "docs/howto/evaluation_entrypoints.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "tests/backtest/test_unified_backtest_metrics_convergence.py",
            ],
        },
    ]
    latest_signal_h = _safe_dict(homogeneity_section.get("latest_signal_homogeneity"))
    latest_signal_full_ready = _safe_int(latest_signal_h.get("trader_count")) >= int(len(_FORMAL_TRADER_TYPES))
    latest_signal_informative = bool(homogeneity_section.get("latest_signal_homogeneity_informative"))
    if latest_signal_informative:
        confirmed_facts.append(
            {
                "id": "signal_homogeneity_latest_full_trader_sample_ready",
                "status": "confirmed",
                "summary": f"latest signal_homogeneity 已具备 `{latest_signal_h.get('trader_count')}` 个 trader 样本，来源 `{homogeneity_section.get('latest_signal_homogeneity_source')}`；可以用于阶段 1 判断 trader 选票是否同质。",
                "sources": [
                    str(homogeneity_section.get("latest_signal_homogeneity_path") or ""),
                ],
            }
        )

    high_priority_hypotheses = [
        {
            "id": "supervised_should_still_be_first_fix_lane",
            "status": "high_priority_hypothesis",
            "summary": "当前更像“先把股票池和 trader 题目修好”，再做仓位可信度放大；修题库时必须使用 selector_money_first_v2 的 per-trader 多周期权重，不能只拿 20d/60d 粗判。",
            "sources": [
                "runtime_data/promotion_evidence_last.json",
                "runtime_data/stock_selector_factor_matrix.json",
                "runtime_data/profit_path_diagnostics_last.json",
                "runtime_data/stock_selector_quality_repair_last.json",
            ],
        },
        {
            "id": "team_gate_and_seat_pressure_need_read_only_explanation_first",
            "status": "high_priority_hypothesis",
            "summary": "Team Gate / seat / reentry 当前更适合先补只读解释和边界复核，而不是直接再加新 gate。",
            "sources": [
                "runtime_data/team_seat_budget_last.json",
                "runtime_data/profit_path_diagnostics_last.json",
                "runtime_data/market_env_trader_weight_policy_last.json",
            ],
        },
    ]

    insufficient_evidence = [
        {
            "id": "team_value_add_latest_total_return_missing",
            "status": "insufficient_evidence",
            "summary": "当前 profit_path_diagnostics headline 明确提示 team 窗口存在但缺少 total_return；因此不能仅凭这份 latest 断言 Team Gate 已增益或已伤害。",
            "sources": [
                "runtime_data/profit_path_diagnostics_last.json",
            ],
        },
    ]
    if not latest_signal_full_ready:
        insufficient_evidence.insert(
            0,
            {
                "id": "signal_homogeneity_latest_sample_too_thin",
                "status": "insufficient_evidence",
                "summary": "当前 latest trading_plan 的 signal_homogeneity 不能单独代表 4 trader 是否同质；现在已补历史聚合，但若 full-trader 样本仍不足，也只能保留为待补证据。",
                "sources": list(
                    dict.fromkeys(
                        [
                            path
                            for path in [
                                latest_plan_path,
                                str(homogeneity_history_summary.get("latest_full_trader_sample_path") or ""),
                            ]
                            if path
                        ]
                    )
                ),
            },
        )
    elif not latest_signal_informative:
        insufficient_evidence.insert(
            0,
            {
                "id": "signal_homogeneity_latest_sample_without_symbols",
                "status": "insufficient_evidence",
                "summary": f"latest signal_homogeneity 虽然已有 `{latest_signal_h.get('trader_count')}` 个 trader 结构，但 `symbol_count_total={homogeneity_section.get('latest_signal_homogeneity_symbol_count_total')}`；这只能说明今天四个计划文件齐了，不能判断 4 个 trader 是否真正分化选票。",
                "sources": [
                    str(homogeneity_section.get("latest_signal_homogeneity_path") or ""),
                ],
            },
        )

    report = {
        "schema_version": "fix_jiaqiang_stage1_rootcause_v1",
        "generated_at": _utc_now_iso(),
        "facts_only": True,
        "read_only": True,
        "status": "ok",
        "summary": {
            "headline": "阶段 1 当前更适合先走监督学习增强/上游题库修复，再继续补只读归因，不宜先把 3A 当第一主修线。",
            "stage2_split_decision": str(stage2_split.get("decision") or ""),
            "claim_boundary": "本报告只做阶段 1 根因复核与阶段 2 分流输入，不宣称已经提升收益。",
            "next_focus": "继续补只读根因归因、统一评估边界复核和下游执行边界说明；3B 读板先看 selector_money_first_v2 的 5d/10d/20d/60d trader 风格加权真钱层，正式收益判断仍看 offline_eval / promotion_evidence。",
        },
        "quality_section": quality_section,
        "homogeneity_section": homogeneity_section,
        "downstream_section": downstream_section,
        "boundary_section": boundary_section,
        "confirmed_facts": confirmed_facts,
        "high_priority_hypotheses": high_priority_hypotheses,
        "insufficient_evidence": insufficient_evidence,
        "stage2_split": stage2_split,
        "rl_closure_readiness": rl_closure_readiness,
        "deferred_candidate_review": deferred_candidate_review,
        "reuse_extend_not_do": {
            "reuse": [
                "score_return_calibration -> position_sizing_posterior -> position_sizing_mode_policy",
                "profit_path_diagnostics",
                "stock_selection_quality / stock_selector_factor_matrix",
                "MarketEnv->Trader 权重 policy（正式 guarded apply；off/shadow/apply 仅隔离 compare）",
            ],
            "extend": [
                "profit_path_diagnostics 只读分层损耗字段",
                "style_fit / held_action_score 状态核对与契约草案",
                "Team Gate / seat / reentry 的解释字段",
            ],
            "not_do_now": [
                "不新建第二 posterior 主链",
                "不把旧启发式 style_fit 或缺监督证据的 style_fit 推进正式排序",
                "不把 scarcity/replacement 直接推进正式门禁",
                "不把统一评估中心扩成第二赚钱结论中心",
            ],
        },
        "source_refs": {
            "stock_selection_quality_last": (input_root / "stock_selection_quality_last.json").as_posix() if quality else None,
            "stock_selection_quality_weekly_rollup_last": (input_root / "stock_selection_quality_weekly_rollup_last.json").as_posix() if weekly_rollup else None,
            "stock_selection_quality_regime_slice_last": (input_root / "stock_selection_quality_regime_slice_last.json").as_posix() if regime_slice else None,
            "rl_training_homogeneity_last": (input_root / _RUNTIME_TMP_DIR / "rl_training_homogeneity_last.json").as_posix() if homogeneity else None,
            "trading_plan_offline_eval_last": (input_root / "trading_plan_offline_eval_last.json").as_posix() if offline_eval else None,
            "promotion_evidence_last": (input_root / "promotion_evidence_last.json").as_posix() if promotion else None,
            "profit_path_diagnostics_last": (input_root / "profit_path_diagnostics_last.json").as_posix() if profit_path else None,
            "team_seat_budget_last": (input_root / "team_seat_budget_last.json").as_posix() if seat_budget else None,
            "position_sizing_posterior_last": (input_root / "position_sizing_posterior_last.json").as_posix() if posterior else None,
            "position_sizing_mode_policy_last": (input_root / "position_sizing_mode_policy_last.json").as_posix() if mode_policy else None,
            "market_env_trader_weight_policy_last": (input_root / "market_env_trader_weight_policy_last.json").as_posix() if team_policy else None,
            "stock_selector_factor_matrix": (input_root / "stock_selector_factor_matrix.json").as_posix() if factor_matrix else None,
            "stock_selector_quality_repair_last": (input_root / "stock_selector_quality_repair_last.json").as_posix() if selector_repair else None,
            "latest_signal_homogeneity_plan": latest_plan_path or None,
            "status_checklist_doc": "docs/architecture/FIX_JIAQIANG_STAGE1_STATUS_CHECKLIST.md",
            "fix_plan_doc": "docs/architecture/RL_MAINLINE_GUIDE.md",
        },
    }

    if write:
        hist_dir.mkdir(parents=True, exist_ok=True)
        out_last.parent.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        hist_path = hist_dir / f"{timestamp}_fix_jiaqiang_stage1_rootcause.json"
        _safe_write_json(hist_path, report)
        _safe_write_json(out_last, report)
        _prune_history(hist_dir, history_keep)
        report["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_path": hist_path.as_posix(),
            "history_dir": hist_dir.as_posix(),
        }
        _safe_write_json(out_last, report)

    return report
