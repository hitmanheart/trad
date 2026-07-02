#!/usr/bin/env python3
"""
文件路径：tools/write_rl_learning_fields_shadow_report.py
文件名：write_rl_learning_fields_shadow_report.py
文件职责：
- 读取 `runtime_data/training_runs/*/manifest.json` 与 `learning_fields_shadow.json`，生成 `stable / trend / opportunistic / explorer` 的 shadow 覆盖率/稳定性 facts-only 报告。

我们想做什么（目标）：
- 用同一份真实训练产物，直接回答“覆盖多少 symbol、动作是否单边、同 symbol 的 local target/local urgency 是否乱跳、不同 trader 是否有风格差异”。

为什么要做（贴近炒股赚钱）：
- 如果学习建议覆盖太少、或者同一只票一会儿 10% 仓一会儿 40% 仓，真实交易里就容易频繁换仓、手续费吃利润；
- 如果不同 trader 最后给出的学习建议几乎一样，那就谈不上真正的风格互补。

做完如何判断有没有用（验收）：
- 报告必须能给出：每个 trader 最近可用 run 数、最新 run 的 symbol 覆盖、动作分布、local target/local urgency 摘要、与上一次可用 run 的稳定性对比；
- 若有多个 trader，还必须给出跨 trader 的最新 run 差异摘要。
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from tools.rl_learning_fields_shadow_report_business_helpers import (
    build_business_acceptance_summary_for_trader as _business_acceptance_summary_for_trader,
    build_business_acceptance_summary_report as _business_acceptance_summary_report,
)

JsonDict = dict[str, object]
JsonDictMap = dict[str, JsonDict]

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "tmp/rl_learning_fields_shadow_report_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "tmp/rl_learning_fields_shadow_report_history"
TOP_DELTA_SYMBOL_LIMIT = 5
LOCAL_TARGET_FIELD = "local_intended_target_position_before_position_sizing"
LOCAL_URGENCY_FIELD = "local_urgency_before_rebalance_scheduler"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _safe_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _safe_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except (ValueError, OverflowError):
            return None
    return None


def _float_or_zero(value: object) -> float:
    parsed = _safe_float(value)
    return 0.0 if parsed is None else parsed


def _safe_int(value: object) -> int:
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


def _safe_write_json(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _host_path_from_container_path(s: str) -> Path:
    p = str(s or "").strip()
    if p.startswith("/app/"):
        p = p[len("/app/"):]
    return Path(p)


def _manifest_sort_key(manifest: JsonDict) -> str:
    as_of = str(manifest.get("as_of_date") or "").strip()
    finished = str(manifest.get("finished_at_utc") or "").strip()
    return f"{as_of}|{finished}"


def _manifest_run_mode(manifest: JsonDict) -> str:
    meta = _safe_dict(manifest.get("metadata"))
    homo = _safe_dict(meta.get("homogeneity_report"))
    for value in (
        homo.get("mode"),
        meta.get("schedule_mode"),
        meta.get("mode"),
    ):
        s = str(value or "").strip().lower()
        if s:
            return s
    return ""


def _shadow_artifact_path(manifest_path: Path, manifest: JsonDict) -> Path | None:
    meta = _safe_dict(manifest.get("metadata"))
    hint = str(meta.get("learned_fields_artifact_path") or "").strip()
    p = Path(hint) if hint else (manifest_path.parent / "learning_fields_shadow.json")
    if hint.startswith("/app/") and not p.exists():
        fallback = manifest_path.parent / "learning_fields_shadow.json"
        if fallback.exists():
            return fallback
        host = _host_path_from_container_path(hint)
        return host if host.exists() else fallback
    if p.is_absolute() and not p.exists():
        fallback = manifest_path.parent / "learning_fields_shadow.json"
        if fallback.exists():
            return fallback
    if not p.is_absolute():
        p = Path.cwd() / p
    return p if p.exists() else None


def _selection_signature(selection: JsonDict) -> JsonDict:
    sel = _safe_dict(selection)
    candidate_path = str(sel.get("candidate_snapshot_path") or "").strip()
    return {
        "broad_symbols_hash": str(sel.get("broad_symbols_hash") or "").strip() or None,
        "fine_symbols_hash": str(sel.get("fine_symbols_hash") or "").strip() or None,
        "broad_symbol_count": sel.get("broad_symbol_count"),
        "fine_symbol_count": sel.get("fine_symbol_count"),
        "holdout_count": sel.get("holdout_count"),
        "candidate_snapshot_path": candidate_path or None,
        "candidate_snapshot_name": (Path(candidate_path).name if candidate_path else None),
        "universe_source": str(sel.get("universe_source") or "").strip() or None,
    }


def _design_signature(manifest: JsonDict) -> JsonDict:
    meta = _safe_dict(manifest.get("metadata"))
    sector_features = _safe_dict(meta.get("sector_features"))
    coverage = _safe_dict(sector_features.get("coverage"))
    fundamental = _safe_dict(meta.get("fundamental"))
    return {
        "window_days": meta.get("window_days", manifest.get("window_days")),
        "eval_episodes": meta.get("eval_episodes"),
        "reward_mode_effective": str(meta.get("reward_mode_effective") or meta.get("reward_mode") or "").strip() or None,
        "turnover_penalty_coef": meta.get("turnover_penalty_coef"),
        "invalid_action_penalty": meta.get("invalid_action_penalty"),
        "state_standardization_mode_effective": str(meta.get("state_standardization_mode_effective") or meta.get("state_standardization_mode") or "").strip() or None,
        "enable_fundamental": bool(meta.get("enable_fundamental")),
        "fundamental_enabled_requested": bool(fundamental.get("enabled_requested")),
        "fundamental_enabled_effective": bool(fundamental.get("enabled_effective")),
        "fundamental_mode": str(fundamental.get("mode") or "").strip() or None,
        "fundamental_compatibility_boundary": str(fundamental.get("compatibility_boundary") or "").strip() or None,
        "fundamental_formal_mainline_dependency": str(fundamental.get("formal_mainline_dependency") or "").strip() or None,
        "sector_member_snapshot_fallback_used": bool(coverage.get("member_snapshot_fallback_used", False)),
    }


def _build_fundamental_runtime_summary(run: JsonDict) -> str:
    design = _safe_dict(run.get("design_signature"))
    req = bool(design.get("fundamental_enabled_requested"))
    eff = bool(design.get("fundamental_enabled_effective"))
    mode = str(design.get("fundamental_mode") or "disabled_by_request").strip() or "disabled_by_request"
    boundary = str(design.get("fundamental_compatibility_boundary") or "-").strip() or "-"
    dep = str(design.get("fundamental_formal_mainline_dependency") or "-").strip() or "-"
    return (
        f"req={1 if req else 0}"
        f" eff={1 if eff else 0}"
        f" mode={mode}"
        f" boundary={boundary}"
        f" dep={dep}"
    )


def _same_keys(a: JsonDict, b: JsonDict, keys: list[str]) -> bool:
    return all(a.get(k) == b.get(k) for k in keys)


def _zero_diff_context_flags(compare: JsonDict) -> list[str]:
    if _safe_int(compare.get("action_changed_count")) != 0:
        return []
    flags: list[str] = []
    if bool(compare.get("same_selection_signature")):
        flags.append("same_selection_signature")
    if bool(compare.get("same_design_signature")):
        flags.append("same_design_signature")
    if bool(compare.get("same_seed")):
        flags.append("same_seed")
    if bool(compare.get("same_as_of_date")):
        flags.append("same_as_of_date")
    return flags


def _eval_action_profile(manifest: JsonDict) -> JsonDict:
    metrics = _safe_dict(manifest.get("metrics"))
    evalm = _safe_dict(metrics.get("eval"))
    ad = _safe_dict(evalm.get("action_diagnostics"))
    rates = _safe_dict(ad.get("action_rates"))
    trade_execution = _safe_dict(ad.get("trade_execution"))
    bucket_action_usage = _safe_dict(ad.get("bucket_action_usage"))
    action_space_summary = _safe_dict(ad.get("action_space_summary"))
    risk_response_diagnostics = _safe_dict(evalm.get("risk_response_diagnostics"))
    buy_execution_diagnostics = _safe_dict(evalm.get("buy_execution_diagnostics"))
    cash_reserve_diagnostics = _safe_dict(evalm.get("cash_reserve_diagnostics"))
    sell_execution_diagnostics = _safe_dict(evalm.get("sell_execution_diagnostics"))
    symbol_diagnostics = _safe_dict(ad.get("symbol_diagnostics"))
    return {
        "hold_rate": rates.get("hold"),
        "buy_rate": rates.get("buy"),
        "sell_rate": rates.get("sell"),
        "episodes_total": ad.get("episodes_total"),
        "episodes_with_non_hold": ad.get("episodes_with_non_hold"),
        "episodes_with_executed_trade": symbol_diagnostics.get("episodes_with_executed_trade"),
        "hold_collapse_suspected": bool(ad.get("hold_collapse_suspected", False)),
        "action_collapse_suspected": bool(ad.get("action_collapse_suspected", False)),
        "action_collapse_action": str(ad.get("action_collapse_action") or "") or None,
        "trade_execution": trade_execution,
        "action_space_summary": action_space_summary,
        "bucket_action_usage": bucket_action_usage,
        "risk_response_diagnostics": risk_response_diagnostics,
        "buy_execution_diagnostics": buy_execution_diagnostics,
        "cash_reserve_diagnostics": cash_reserve_diagnostics,
        "sell_execution_diagnostics": sell_execution_diagnostics,
    }



def _warm_start_profile(manifest: JsonDict) -> JsonDict:
    warm = _safe_dict(manifest.get("warm_start"))
    imitation = _safe_dict(warm.get("imitation_metrics"))
    return {
        "enabled": bool(warm.get("enabled", False)),
        "source": str(warm.get("source") or "") or None,
        "strategy_id": str(warm.get("strategy_id") or "") or None,
        "teacher_source_used": str(warm.get("teacher_source_used") or "") or None,
        "n_samples": imitation.get("n_samples"),
        "teacher_hold_rate": imitation.get("teacher_hold_rate"),
        "teacher_buy_rate": imitation.get("teacher_buy_rate"),
        "teacher_sell_rate": imitation.get("teacher_sell_rate"),
        "pred_hold_rate": imitation.get("pred_hold_rate"),
        "pred_buy_rate": imitation.get("pred_buy_rate"),
        "pred_sell_rate": imitation.get("pred_sell_rate"),
        "action_acc_overall": imitation.get("action_acc_overall"),
        "action_acc_non_hold": imitation.get("action_acc_non_hold"),
        "rolled_back": imitation.get("rolled_back"),
        "failed_reason": imitation.get("failed_reason"),
    }


def _symbol_rows(shadow_obj: JsonDict) -> JsonDictMap:
    out: JsonDictMap = {}
    syms = _safe_dict(shadow_obj.get("symbols"))
    for sym, row in syms.items():
        if not isinstance(row, dict):
            continue
        row_dict = _safe_dict(row)
        try:
            out[str(sym)] = {
                "action_name": str(row_dict.get("action_name") or ""),
                LOCAL_TARGET_FIELD: _float_or_zero(row_dict.get(LOCAL_TARGET_FIELD)),
                LOCAL_URGENCY_FIELD: _float_or_zero(row_dict.get(LOCAL_URGENCY_FIELD)),
            }
        except (TypeError, ValueError, OverflowError):
            continue
    return out


def _summarize_shadow_run(run: JsonDict) -> JsonDict:
    rows = _safe_dict(run.get("rows"))
    items = list(rows.items())
    row_items = [(key, _safe_dict(value)) for key, value in items]
    action_mix: Counter[str] = Counter(str(v.get("action_name") or "") for _, v in row_items)
    targets = [_float_or_zero(v.get(LOCAL_TARGET_FIELD)) for _, v in row_items]
    urgencies = [_float_or_zero(v.get(LOCAL_URGENCY_FIELD)) for _, v in row_items]
    selection = _safe_dict(run.get("selection"))
    fine_symbol_count = selection.get("fine_symbol_count")
    broad_symbol_count = selection.get("broad_symbol_count")
    symbol_count = len(items)
    return {
        "run_id": run.get("run_id"),
        "run_mode": run.get("run_mode"),
        "seed": run.get("seed"),
        "as_of_date": run.get("as_of_date"),
        "finished_at_utc": run.get("finished_at_utc"),
        "manifest_path": run.get("manifest_path"),
        "shadow_path": run.get("shadow_path"),
        "symbol_count": symbol_count,
        "broad_symbol_count": broad_symbol_count,
        "fine_symbol_count": fine_symbol_count,
        "coverage_vs_fine": (round(symbol_count / float(fine_symbol_count), 4) if isinstance(fine_symbol_count, (int, float)) and float(fine_symbol_count) > 0 else None),
        "coverage_vs_broad": (round(symbol_count / float(broad_symbol_count), 4) if isinstance(broad_symbol_count, (int, float)) and float(broad_symbol_count) > 0 else None),
        "action_mix": dict(action_mix),
        "avg_target": (round(sum(targets) / len(targets), 6) if targets else None),
        "min_target": (round(min(targets), 6) if targets else None),
        "max_target": (round(max(targets), 6) if targets else None),
        "avg_urgency": (round(sum(urgencies) / len(urgencies), 6) if urgencies else None),
        "min_urgency": (round(min(urgencies), 6) if urgencies else None),
        "max_urgency": (round(max(urgencies), 6) if urgencies else None),
        "observation_schema_version": str(run.get("observation_schema_version") or "").strip() or None,
        "feature_set_id": str(run.get("feature_set_id") or "").strip() or None,
        "observation_builder_id": str(run.get("observation_builder_id") or "").strip() or None,
        "latest_complete_trade_date": str(run.get("latest_complete_trade_date") or "").strip() or None,
        "observation_summary": _build_observation_summary(
            observation_schema_version=run.get("observation_schema_version"),
            feature_set_id=run.get("feature_set_id"),
            latest_complete_trade_date=run.get("latest_complete_trade_date"),
            latest_date_based_complete_trade_date=run.get("latest_date_based_complete_trade_date"),
            observation_latest_complete_trade_date_resolution_status=run.get("observation_latest_complete_trade_date_resolution_status"),
            observation_cyq_suspend_exempt_symbol_count=run.get("observation_cyq_suspend_exempt_symbol_count"),
            observation_cyq_suspend_exempt_symbols_sample=run.get("observation_cyq_suspend_exempt_symbols_sample"),
        )
        or None,
        "fundamental_runtime_summary": _build_fundamental_runtime_summary(run) or None,
        "selection_signature": _safe_dict(run.get("selection_signature")),
        "design_signature": _safe_dict(run.get("design_signature")),
        "eval_action_profile": _safe_dict(run.get("eval_action_profile")),
        "warm_start_profile": _safe_dict(run.get("warm_start_profile")),
    }


def _humanize_feature_set_id(feature_set_id: object) -> str:
    raw = str(feature_set_id or "").strip()
    if not raw:
        return ""
    bits = raw.split("__")
    if not bits:
        return raw
    label_parts: list[str] = [bits[0]]
    named_counts: dict[str, str] = {}
    for bit in bits[1:]:
        s = str(bit or "").strip()
        if not s:
            continue
        for prefix in ("tech", "fund", "sector", "cyq", "portfolio"):
            if s.startswith(prefix):
                named_counts[prefix] = s[len(prefix):]
                break
    if named_counts.get("sector") is not None:
        label_parts.append(f"板块{named_counts.get('sector')}")
    if named_counts.get("cyq") is not None:
        label_parts.append(f"筹码{named_counts.get('cyq')}")
    if named_counts.get("portfolio") is not None:
        label_parts.append(f"仓位{named_counts.get('portfolio')}")
    return " / ".join([str(x) for x in label_parts if str(x)])


def _build_observation_summary(
    *,
    observation_schema_version: object,
    feature_set_id: object,
    latest_complete_trade_date: object,
    latest_date_based_complete_trade_date: object = None,
    observation_latest_complete_trade_date_resolution_status: object = None,
    observation_cyq_suspend_exempt_symbol_count: object = None,
    observation_cyq_suspend_exempt_symbols_sample: object = None,
) -> str:
    schema = str(observation_schema_version or "").strip()
    feature_set = str(feature_set_id or "").strip()
    latest_trade_date = str(latest_complete_trade_date or "").strip()
    if not schema and not feature_set:
        return ""
    feature_label = _humanize_feature_set_id(feature_set) if feature_set else ""
    if schema and feature_label:
        summary = f"输入配方={schema}（{feature_label}）"
    elif schema:
        summary = f"输入配方={schema}"
    else:
        summary = f"输入配方={feature_label}"
    if latest_trade_date:
        summary += f"｜齐日={latest_trade_date}"
    latest_date_based_trade_date = str(latest_date_based_complete_trade_date or "").strip()
    resolution_status = str(observation_latest_complete_trade_date_resolution_status or "").strip().lower()
    suspend_exempt_count = _safe_int(observation_cyq_suspend_exempt_symbol_count)
    suspend_exempt_sample = [
        str(x).strip()
        for x in _safe_list(observation_cyq_suspend_exempt_symbols_sample)
        if str(x).strip()
    ]
    notes: list[str] = []
    if latest_trade_date and latest_date_based_trade_date and latest_trade_date != latest_date_based_trade_date:
        notes.append(f"日期快照齐日={latest_date_based_trade_date}")
        notes.append(f"筹码对齐后回退到={latest_trade_date}")
    if suspend_exempt_count > 0 and resolution_status in {"", "exact_date_based_with_suspend_exemption", "exact_date_based"}:
        note = f"停牌豁免={suspend_exempt_count}只"
        if suspend_exempt_sample:
            note += f"（样本={','.join(suspend_exempt_sample[:3])}）"
        notes.append(note)
    if notes:
        summary += "｜" + "；".join(notes)
    return summary


def _previous_distinct_as_of(runs: list[JsonDict]) -> JsonDict | None:
    if not runs:
        return None
    latest_as_of = str((runs[0] or {}).get("as_of_date") or "").strip()
    for run in runs[1:]:
        if str((run or {}).get("as_of_date") or "").strip() != latest_as_of:
            return run
    return None


def _previous_distinct_seed(runs: list[JsonDict]) -> JsonDict | None:
    if not runs:
        return None
    latest_seed = (runs[0] or {}).get("seed")
    for run in runs[1:]:
        if (run or {}).get("seed") != latest_seed:
            return run
    return None


def _compare_runs(latest: JsonDict, previous: JsonDict) -> JsonDict:
    rows_a = _safe_dict(latest.get("rows"))
    rows_b = _safe_dict(previous.get("rows"))
    syms_a = set(rows_a.keys())
    syms_b = set(rows_b.keys())
    overlap = sorted(syms_a & syms_b)
    selection_a = _safe_dict(latest.get("selection_signature"))
    selection_b = _safe_dict(previous.get("selection_signature"))
    design_a = _safe_dict(latest.get("design_signature"))
    design_b = _safe_dict(previous.get("design_signature"))
    out = {
        "status": "ok",
        "latest_run_id": latest.get("run_id"),
        "previous_run_id": previous.get("run_id"),
        "latest_seed": latest.get("seed"),
        "previous_seed": previous.get("seed"),
        "same_seed": latest.get("seed") == previous.get("seed"),
        "same_as_of_date": str(latest.get("as_of_date") or "") == str(previous.get("as_of_date") or ""),
        "same_selection_signature": _same_keys(
            selection_a,
            selection_b,
            [
                "broad_symbols_hash",
                "fine_symbols_hash",
                "broad_symbol_count",
                "fine_symbol_count",
                "holdout_count",
                "candidate_snapshot_name",
                "universe_source",
            ],
        ),
        "same_design_signature": _same_keys(
            design_a,
            design_b,
            [
                "window_days",
                "eval_episodes",
                "reward_mode_effective",
                "turnover_penalty_coef",
                "invalid_action_penalty",
                "state_standardization_mode_effective",
                "enable_fundamental",
                "fundamental_enabled_requested",
                "fundamental_enabled_effective",
                "fundamental_mode",
                "fundamental_compatibility_boundary",
                "fundamental_formal_mainline_dependency",
                "sector_member_snapshot_fallback_used",
            ],
        ),
        "selection_signature_latest": selection_a,
        "selection_signature_previous": selection_b,
        "design_signature_latest": design_a,
        "design_signature_previous": design_b,
    }
    if not overlap:
        out.update({
            "status": "no_overlap",
            "overlap_count": 0,
            "action_transition_mix_previous_to_latest": {},
            "top_delta_target_symbols": [],
            "top_delta_urgency_symbols": [],
        })
        return out
    abs_target: list[float] = []
    abs_urgency: list[float] = []
    action_changed = 0
    transition_mix: Counter[str] = Counter()
    top_target_candidates: list[JsonDict] = []
    top_urgency_candidates: list[JsonDict] = []
    for sym in overlap:
        a = _safe_dict(rows_a.get(sym))
        b = _safe_dict(rows_b.get(sym))
        latest_action = str(a.get("action_name") or "")
        previous_action = str(b.get("action_name") or "")
        delta_target = abs(_float_or_zero(a.get(LOCAL_TARGET_FIELD)) - _float_or_zero(b.get(LOCAL_TARGET_FIELD)))
        delta_urgency = abs(_float_or_zero(a.get(LOCAL_URGENCY_FIELD)) - _float_or_zero(b.get(LOCAL_URGENCY_FIELD)))
        abs_target.append(delta_target)
        abs_urgency.append(delta_urgency)
        transition_mix[f"{previous_action}__{latest_action}"] += 1
        if latest_action != previous_action:
            action_changed += 1
        if delta_target > 0.0:
            top_target_candidates.append({
                "symbol": str(sym),
                "previous_action_name": previous_action,
                "latest_action_name": latest_action,
                "previous_target": round(_float_or_zero(b.get(LOCAL_TARGET_FIELD)), 6),
                "latest_target": round(_float_or_zero(a.get(LOCAL_TARGET_FIELD)), 6),
                "abs_delta_target": round(float(delta_target), 6),
            })
        if delta_urgency > 0.0:
            top_urgency_candidates.append({
                "symbol": str(sym),
                "previous_action_name": previous_action,
                "latest_action_name": latest_action,
                "previous_urgency": round(_float_or_zero(b.get(LOCAL_URGENCY_FIELD)), 6),
                "latest_urgency": round(_float_or_zero(a.get(LOCAL_URGENCY_FIELD)), 6),
                "abs_delta_urgency": round(float(delta_urgency), 6),
            })
    top_target = sorted(
        top_target_candidates,
        key=lambda item: (-_float_or_zero(item.get("abs_delta_target")), str(item.get("symbol") or "")),
    )[:TOP_DELTA_SYMBOL_LIMIT]
    top_urgency = sorted(
        top_urgency_candidates,
        key=lambda item: (-_float_or_zero(item.get("abs_delta_urgency")), str(item.get("symbol") or "")),
    )[:TOP_DELTA_SYMBOL_LIMIT]
    out.update({
        "overlap_count": len(overlap),
        "latest_only_count": len(syms_a - syms_b),
        "previous_only_count": len(syms_b - syms_a),
        "action_changed_count": action_changed,
        "avg_abs_delta_target": round(sum(abs_target) / len(abs_target), 6),
        "max_abs_delta_target": round(max(abs_target), 6),
        "avg_abs_delta_urgency": round(sum(abs_urgency) / len(abs_urgency), 6),
        "max_abs_delta_urgency": round(max(abs_urgency), 6),
        "action_transition_mix_previous_to_latest": dict(transition_mix),
        "top_delta_target_symbols": top_target,
        "top_delta_urgency_symbols": top_urgency,
    })
    out["zero_diff_context_flags"] = _zero_diff_context_flags(out)
    return out


def _compare_traders(a: JsonDict, b: JsonDict) -> JsonDict:
    rows_a = _safe_dict(a.get("rows"))
    rows_b = _safe_dict(b.get("rows"))
    overlap = sorted(set(rows_a.keys()) & set(rows_b.keys()))
    if not overlap:
        return {
            "status": "no_overlap",
            "left_run_id": a.get("run_id"),
            "right_run_id": b.get("run_id"),
            "overlap_count": 0,
        }
    abs_target: list[float] = []
    abs_urgency: list[float] = []
    pair_mix: Counter[str] = Counter()
    for sym in overlap:
        ra = _safe_dict(rows_a.get(sym))
        rb = _safe_dict(rows_b.get(sym))
        abs_target.append(abs(_float_or_zero(ra.get(LOCAL_TARGET_FIELD)) - _float_or_zero(rb.get(LOCAL_TARGET_FIELD))))
        abs_urgency.append(abs(_float_or_zero(ra.get(LOCAL_URGENCY_FIELD)) - _float_or_zero(rb.get(LOCAL_URGENCY_FIELD))))
        pair_mix[f"{str(ra.get('action_name') or '')}__{str(rb.get('action_name') or '')}"] += 1
    return {
        "status": "ok",
        "left_trader": a.get("trader_type"),
        "right_trader": b.get("trader_type"),
        "left_run_id": a.get("run_id"),
        "right_run_id": b.get("run_id"),
        "same_as_of_date": str(a.get("as_of_date") or "") == str(b.get("as_of_date") or ""),
        "overlap_count": len(overlap),
        "avg_abs_target_gap": round(sum(abs_target) / len(abs_target), 6),
        "max_abs_target_gap": round(max(abs_target), 6),
        "avg_abs_urgency_gap": round(sum(abs_urgency) / len(abs_urgency), 6),
        "max_abs_urgency_gap": round(max(abs_urgency), 6),
        "action_pair_mix": dict(pair_mix),
    }


def _blocked_run_summary(manifest_path: Path, manifest: JsonDict, run_mode: str) -> JsonDict:
    metrics = _safe_dict(manifest.get("metrics"))
    quality_gate = _safe_dict(metrics.get("quality_gate"))
    evidence_gate = _safe_dict(metrics.get("evidence_gate"))
    evalm = _safe_dict(metrics.get("eval"))
    metadata = _safe_dict(manifest.get("metadata"))
    reasons: list[str] = []
    if not bool(quality_gate.get("passed")):
        reasons.append("quality_gate_failed")
        reasons.extend([str(x) for x in _safe_list(quality_gate.get("reasons")) if str(x).strip()])
    if not bool(evidence_gate.get("passed")):
        evidence_reasons = [str(x) for x in _safe_list(evidence_gate.get("reasons")) if str(x).strip()]
        reasons.extend(evidence_reasons)
        if not evidence_reasons:
            reasons.append("evidence_gate_failed")
    return {
        "run_id": str(manifest.get("run_id") or "").strip(),
        "run_mode": run_mode,
        "seed": manifest.get("seed", metadata.get("seed")),
        "as_of_date": str(manifest.get("as_of_date") or "").strip(),
        "finished_at_utc": str(manifest.get("finished_at_utc") or "").strip(),
        "manifest_path": str(manifest_path.as_posix()),
        "quality_gate_passed": bool(quality_gate.get("passed")),
        "evidence_gate_passed": bool(evidence_gate.get("passed")),
        "blocked_reasons": reasons,
        "profitability_mean": evalm.get("profitability_mean"),
        "win_rate_mean": evalm.get("win_rate_mean"),
        "max_drawdown_mean": evalm.get("max_drawdown_mean"),
    }


def _collect_blocked_runs(
    training_runs_root: Path,
    trader_type: str,
    max_runs: int,
    allowed_run_modes: set[str] | None,
) -> list[JsonDict]:
    runs: list[JsonDict] = []
    for manifest_path in training_runs_root.glob('*/manifest.json'):
        manifest = _read_json(manifest_path)
        if not isinstance(manifest, dict):
            continue
        if str(manifest.get('status') or '') != 'completed':
            continue
        if str(manifest.get('trader_type') or '') != str(trader_type):
            continue
        run_mode = _manifest_run_mode(manifest)
        if allowed_run_modes is not None and run_mode not in allowed_run_modes:
            continue
        metrics = _safe_dict(manifest.get('metrics'))
        quality_gate = _safe_dict(metrics.get('quality_gate'))
        evidence_gate = _safe_dict(metrics.get('evidence_gate'))
        if bool(quality_gate.get('passed')) and bool(evidence_gate.get('passed')):
            continue
        runs.append(_blocked_run_summary(manifest_path, manifest, run_mode))
    runs.sort(key=lambda x: f"{x.get('as_of_date') or ''}|{x.get('finished_at_utc') or ''}", reverse=True)
    return runs[: max(1, int(max_runs))]


def _collect_ready_runs(
    training_runs_root: Path,
    trader_type: str,
    max_runs: int,
    allowed_run_modes: set[str] | None,
) -> list[JsonDict]:
    runs: list[JsonDict] = []
    for manifest_path in training_runs_root.glob('*/manifest.json'):
        manifest = _read_json(manifest_path)
        if not isinstance(manifest, dict):
            continue
        if str(manifest.get('status') or '') != 'completed':
            continue
        if str(manifest.get('trader_type') or '') != str(trader_type):
            continue
        run_mode = _manifest_run_mode(manifest)
        if allowed_run_modes is not None and run_mode not in allowed_run_modes:
            continue
        metrics = _safe_dict(manifest.get('metrics'))
        quality_gate = _safe_dict(metrics.get('quality_gate'))
        evidence_gate = _safe_dict(metrics.get('evidence_gate'))
        if not bool(quality_gate.get('passed')):
            continue
        if not bool(evidence_gate.get('passed')):
            continue
        shadow_path = _shadow_artifact_path(manifest_path, manifest)
        if shadow_path is None:
            continue
        shadow_obj = _read_json(shadow_path)
        if not isinstance(shadow_obj, dict):
            continue
        if str(shadow_obj.get('mode') or '') != 'shadow':
            continue
        if str(shadow_obj.get('trader_type') or '') not in {'', str(trader_type)}:
            continue
        if not bool(shadow_obj.get('ready_for_learned_fields')):
            continue
        selection = _safe_dict(manifest.get('selection'))
        meta = _safe_dict(manifest.get('metadata'))
        observation_preflight = _safe_dict(meta.get('observation_preflight'))
        runs.append({
            'trader_type': str(trader_type),
            'run_id': str(manifest.get('run_id') or '').strip(),
            'run_mode': run_mode,
            'seed': manifest.get('seed', meta.get('seed')),
            'as_of_date': str(manifest.get('as_of_date') or '').strip(),
            'finished_at_utc': str(manifest.get('finished_at_utc') or '').strip(),
            'manifest_path': str(manifest_path.as_posix()),
            'shadow_path': str(shadow_path.as_posix()),
            'selection': selection,
            'selection_signature': _selection_signature(selection),
            'design_signature': _design_signature(manifest),
            'eval_action_profile': _eval_action_profile(manifest),
            'warm_start_profile': _warm_start_profile(manifest),
            'observation_schema_version': str(meta.get('observation_schema_version') or '').strip(),
            'feature_set_id': str(meta.get('feature_set_id') or '').strip(),
            'observation_builder_id': str(meta.get('observation_builder_id') or '').strip(),
            'latest_complete_trade_date': str(meta.get('latest_complete_trade_date') or '').strip(),
            'latest_date_based_complete_trade_date': str(observation_preflight.get('latest_date_based_complete_trade_date') or '').strip(),
            'observation_latest_complete_trade_date_resolution_status': str(observation_preflight.get('latest_complete_trade_date_resolution_status') or '').strip(),
            'observation_cyq_suspend_exempt_symbol_count': _safe_int(observation_preflight.get('cyq_suspend_exempt_symbol_count')),
            'observation_cyq_suspend_exempt_symbols_sample': _safe_list(observation_preflight.get('cyq_suspend_exempt_symbols_sample')),
            'rows': _symbol_rows(shadow_obj),
        })
    runs.sort(key=lambda x: f"{x.get('as_of_date') or ''}|{x.get('finished_at_utc') or ''}", reverse=True)
    return runs[: max(1, int(max_runs))]


def build_shadow_report(
    *,
    training_runs_root: Path,
    trader_types: list[str],
    max_runs_per_trader: int,
    allowed_run_modes: list[str] | None = None,
) -> JsonDict:
    summary_by_trader: JsonDict = {}
    latest_runs: list[JsonDict] = []
    effective_allowed_run_modes = allowed_run_modes if allowed_run_modes is not None else ["formal"]
    allowed_mode_set = {str(x).strip().lower() for x in effective_allowed_run_modes if str(x).strip()} or None
    for tt in trader_types:
        runs = _collect_ready_runs(
            training_runs_root=training_runs_root,
            trader_type=tt,
            max_runs=max_runs_per_trader,
            allowed_run_modes=allowed_mode_set,
        )
        blocked_runs = _collect_blocked_runs(
            training_runs_root=training_runs_root,
            trader_type=tt,
            max_runs=max_runs_per_trader,
            allowed_run_modes=allowed_mode_set,
        )
        latest = runs[0] if runs else None
        previous = runs[1] if len(runs) > 1 else None
        previous_distinct_as_of = _previous_distinct_as_of(runs)
        previous_distinct_seed = _previous_distinct_seed(runs)
        node = {
            'ready_run_count': len(runs),
            'blocked_run_count': len(blocked_runs),
            'blocked_recent_runs': blocked_runs,
            'latest': (_summarize_shadow_run(latest) if isinstance(latest, dict) else None),
            'stability_vs_previous': (_compare_runs(latest, previous) if isinstance(latest, dict) and isinstance(previous, dict) else {'status': 'insufficient_history'}),
            'stability_vs_previous_distinct_as_of': (
                _compare_runs(latest, previous_distinct_as_of)
                if isinstance(latest, dict) and isinstance(previous_distinct_as_of, dict)
                else {'status': 'insufficient_history'}
            ),
            'stability_vs_previous_distinct_seed': (
                _compare_runs(latest, previous_distinct_seed)
                if isinstance(latest, dict) and isinstance(previous_distinct_seed, dict)
                else {'status': 'insufficient_history'}
            ),
            'recent_runs': [
                {
                    'run_id': r.get('run_id'),
                    'run_mode': r.get('run_mode'),
                    'seed': r.get('seed'),
                    'as_of_date': r.get('as_of_date'),
                    'finished_at_utc': r.get('finished_at_utc'),
                    'symbol_count': len(_safe_dict(r.get('rows'))),
                }
                for r in runs
            ],
        }
        node['business_acceptance_summary'] = _business_acceptance_summary_for_trader(node)
        summary_by_trader[str(tt)] = node
        if isinstance(latest, dict):
            latest_runs.append(latest)

    cross_trader: JsonDict = {}
    for i in range(len(latest_runs)):
        for j in range(i + 1, len(latest_runs)):
            a = latest_runs[i]
            b = latest_runs[j]
            key = f"{a.get('trader_type')}__{b.get('trader_type')}"
            cross_trader[key] = _compare_traders(a, b)

    return {
        'schema_version': 1,
        'facts_only': True,
        'generated_at_utc': _utc_now_iso(),
        'inputs': {
            'training_runs_root': str(training_runs_root.as_posix()),
            'trader_types': list(trader_types),
            'max_runs_per_trader': int(max_runs_per_trader),
            'allowed_run_modes': sorted(allowed_mode_set) if isinstance(allowed_mode_set, set) else None,
        },
        'summary_by_trader': summary_by_trader,
        'business_acceptance_summary': _business_acceptance_summary_report(summary_by_trader),
        'cross_trader': cross_trader,
    }


def _print_summary(report: JsonDict) -> None:
    sbt = _safe_dict(report.get('summary_by_trader'))
    print(f"generated_at={report.get('generated_at_utc')}")
    for tt, node in sbt.items():
        if not isinstance(node, dict):
            continue
        node_dict = _safe_dict(node)
        latest = _safe_dict(node_dict.get('latest'))
        stab = _safe_dict(node_dict.get('stability_vs_previous'))
        stab_distinct = _safe_dict(node_dict.get('stability_vs_previous_distinct_as_of'))
        stab_seed = _safe_dict(node_dict.get('stability_vs_previous_distinct_seed'))
        mix = _safe_dict(latest.get('action_mix'))
        mix_s = ",".join(f"{k}:{v}" for k, v in sorted(mix.items())) if mix else '-'
        verify = _safe_dict(node_dict.get('business_acceptance_summary'))
        print(
            f"trader={tt} ready_runs={node_dict.get('ready_run_count')} blocked_runs={node_dict.get('blocked_run_count')} latest_run={latest.get('run_id') or '-'} "
            f"mode={latest.get('run_mode') or '-'} seed={latest.get('seed')} symbols={latest.get('symbol_count') or '-'} action_mix={mix_s} "
            f"avg_target={latest.get('avg_target')} avg_urgency={latest.get('avg_urgency')} "
            f"stability={stab.get('status')} overlap={stab.get('overlap_count')} "
            f"cross_window={stab_distinct.get('status')} cross_window_overlap={stab_distinct.get('overlap_count')} "
            f"cross_seed={stab_seed.get('status')} cross_seed_overlap={stab_seed.get('overlap_count')} "
            f"verify_stage={verify.get('stage') or '-'} claim={verify.get('claim_boundary') or '-'}"
        )
    cross = _safe_dict(report.get('cross_trader'))
    for key, node in cross.items():
        if not isinstance(node, dict):
            continue
        print(
            f"cross={key} status={node.get('status')} overlap={node.get('overlap_count')} "
            f"target_gap={node.get('avg_abs_target_gap')} urgency_gap={node.get('avg_abs_urgency_gap')}"
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--training-runs-root', default='runtime_data/training_runs')
    ap.add_argument('--trader-types', default='stable,trend,opportunistic,explorer')
    ap.add_argument('--max-runs-per-trader', type=int, default=5)
    ap.add_argument('--allowed-run-modes', default='formal')
    ap.add_argument('--out-last', default=str(OUT_LAST).replace('\\', '/'))
    ap.add_argument('--out-hist-dir', default=str(OUT_HIST_DIR).replace('\\', '/'))
    ap.add_argument('--print-json', action='store_true')
    args = ap.parse_args()

    trader_types = [x.strip() for x in str(args.trader_types or '').split(',') if x.strip()]
    if not trader_types:
        raise SystemExit('trader_types_empty')

    allowed_run_modes = [x.strip().lower() for x in str(args.allowed_run_modes or '').split(',') if x.strip()]

    report = build_shadow_report(
        training_runs_root=Path(str(args.training_runs_root)),
        trader_types=trader_types,
        max_runs_per_trader=int(args.max_runs_per_trader),
        allowed_run_modes=allowed_run_modes,
    )
    ts = datetime.now(tz=timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out_last = Path(str(args.out_last))
    out_hist = Path(str(args.out_hist_dir)) / f"{ts}_rl_learning_fields_shadow_report.json"
    _safe_write_json(out_last, report)
    _safe_write_json(out_hist, report)
    report['artifacts'] = {
        'out_last_path': str(out_last.as_posix()),
        'out_hist_path': str(out_hist.as_posix()),
    }
    _safe_write_json(out_last, report)
    _safe_write_json(out_hist, report)
    if bool(args.print_json):
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_summary(report)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
