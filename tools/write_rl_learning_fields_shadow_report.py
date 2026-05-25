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
from typing import Any

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "tmp/rl_learning_fields_shadow_report_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "tmp/rl_learning_fields_shadow_report_history"
TOP_DELTA_SYMBOL_LIMIT = 5
LOCAL_TARGET_FIELD = "local_intended_target_position_before_position_sizing"
LOCAL_URGENCY_FIELD = "local_urgency_before_rebalance_scheduler"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _read_json(path: Path) -> dict[str, Any] | None:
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


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _host_path_from_container_path(s: str) -> Path:
    p = str(s or "").strip()
    if p.startswith("/app/"):
        p = p[len("/app/"):]
    return Path(p)


def _manifest_sort_key(manifest: dict[str, Any]) -> str:
    as_of = str(manifest.get("as_of_date") or "").strip()
    finished = str(manifest.get("finished_at_utc") or "").strip()
    return f"{as_of}|{finished}"


def _manifest_run_mode(manifest: dict[str, Any]) -> str:
    meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    homo = meta.get("homogeneity_report") if isinstance(meta.get("homogeneity_report"), dict) else {}
    for value in (
        homo.get("mode"),
        meta.get("schedule_mode"),
        meta.get("mode"),
    ):
        s = str(value or "").strip().lower()
        if s:
            return s
    return ""


def _shadow_artifact_path(manifest_path: Path, manifest: dict[str, Any]) -> Path | None:
    meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    hint = str(meta.get("learned_fields_artifact_path") or "").strip() if isinstance(meta, dict) else ""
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


def _selection_signature(selection: dict[str, Any]) -> dict[str, Any]:
    sel = selection if isinstance(selection, dict) else {}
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


def _design_signature(manifest: dict[str, Any]) -> dict[str, Any]:
    meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    sector_features = meta.get("sector_features") if isinstance(meta.get("sector_features"), dict) else {}
    coverage = sector_features.get("coverage") if isinstance(sector_features.get("coverage"), dict) else {}
    fundamental = meta.get("fundamental") if isinstance(meta.get("fundamental"), dict) else {}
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


def _build_fundamental_runtime_summary(run: dict[str, Any]) -> str:
    design = run.get("design_signature") if isinstance(run.get("design_signature"), dict) else {}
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


def _same_keys(a: dict[str, Any], b: dict[str, Any], keys: list[str]) -> bool:
    return all(a.get(k) == b.get(k) for k in keys)


def _zero_diff_context_flags(compare: dict[str, Any]) -> list[str]:
    if int(compare.get("action_changed_count") or 0) != 0:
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


def _eval_action_profile(manifest: dict[str, Any]) -> dict[str, Any]:
    metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
    evalm = metrics.get("eval") if isinstance(metrics.get("eval"), dict) else {}
    ad = evalm.get("action_diagnostics") if isinstance(evalm.get("action_diagnostics"), dict) else {}
    rates = ad.get("action_rates") if isinstance(ad.get("action_rates"), dict) else {}
    trade_execution = ad.get("trade_execution") if isinstance(ad.get("trade_execution"), dict) else {}
    bucket_action_usage = ad.get("bucket_action_usage") if isinstance(ad.get("bucket_action_usage"), dict) else {}
    action_space_summary = ad.get("action_space_summary") if isinstance(ad.get("action_space_summary"), dict) else {}
    risk_response_diagnostics = (
        evalm.get("risk_response_diagnostics")
        if isinstance(evalm.get("risk_response_diagnostics"), dict)
        else {}
    )
    buy_execution_diagnostics = (
        evalm.get("buy_execution_diagnostics")
        if isinstance(evalm.get("buy_execution_diagnostics"), dict)
        else {}
    )
    cash_reserve_diagnostics = (
        evalm.get("cash_reserve_diagnostics")
        if isinstance(evalm.get("cash_reserve_diagnostics"), dict)
        else {}
    )
    sell_execution_diagnostics = (
        evalm.get("sell_execution_diagnostics")
        if isinstance(evalm.get("sell_execution_diagnostics"), dict)
        else {}
    )
    return {
        "hold_rate": rates.get("hold"),
        "buy_rate": rates.get("buy"),
        "sell_rate": rates.get("sell"),
        "episodes_total": ad.get("episodes_total"),
        "episodes_with_non_hold": ad.get("episodes_with_non_hold"),
        "episodes_with_executed_trade": ((ad.get("symbol_diagnostics") or {}).get("episodes_with_executed_trade") if isinstance(ad.get("symbol_diagnostics"), dict) else None),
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



def _warm_start_profile(manifest: dict[str, Any]) -> dict[str, Any]:
    warm = manifest.get("warm_start") if isinstance(manifest.get("warm_start"), dict) else {}
    imitation = warm.get("imitation_metrics") if isinstance(warm.get("imitation_metrics"), dict) else {}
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


def _symbol_rows(shadow_obj: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    syms = shadow_obj.get("symbols") if isinstance(shadow_obj.get("symbols"), dict) else {}
    for sym, row in syms.items():
        if not isinstance(row, dict):
            continue
        try:
            out[str(sym)] = {
                "action_name": str(row.get("action_name") or ""),
                LOCAL_TARGET_FIELD: float(row.get(LOCAL_TARGET_FIELD) or 0.0),
                LOCAL_URGENCY_FIELD: float(row.get(LOCAL_URGENCY_FIELD) or 0.0),
            }
        except (TypeError, ValueError, OverflowError):
            continue
    return out


def _summarize_shadow_run(run: dict[str, Any]) -> dict[str, Any]:
    rows = run.get("rows") if isinstance(run.get("rows"), dict) else {}
    items = list(rows.items())
    action_mix = Counter(str(v.get("action_name") or "") for _, v in items)
    targets = [float(v.get(LOCAL_TARGET_FIELD) or 0.0) for _, v in items]
    urgencies = [float(v.get(LOCAL_URGENCY_FIELD) or 0.0) for _, v in items]
    selection = run.get("selection") if isinstance(run.get("selection"), dict) else {}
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
        "selection_signature": run.get("selection_signature") if isinstance(run.get("selection_signature"), dict) else {},
        "design_signature": run.get("design_signature") if isinstance(run.get("design_signature"), dict) else {},
        "eval_action_profile": run.get("eval_action_profile") if isinstance(run.get("eval_action_profile"), dict) else {},
        "warm_start_profile": run.get("warm_start_profile") if isinstance(run.get("warm_start_profile"), dict) else {},
    }


def _try_float(v: Any) -> float | None:
    try:
        if v is None:
            return None
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _humanize_feature_set_id(feature_set_id: Any) -> str:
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
    observation_schema_version: Any,
    feature_set_id: Any,
    latest_complete_trade_date: Any,
    latest_date_based_complete_trade_date: Any = None,
    observation_latest_complete_trade_date_resolution_status: Any = None,
    observation_cyq_suspend_exempt_symbol_count: Any = None,
    observation_cyq_suspend_exempt_symbols_sample: Any = None,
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
    suspend_exempt_count = int(observation_cyq_suspend_exempt_symbol_count or 0)
    suspend_exempt_sample = [
        str(x).strip()
        for x in (observation_cyq_suspend_exempt_symbols_sample or [])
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


def _append_note(base_note: Any, extra_note: Any) -> str:
    parts = [str(x).strip() for x in [base_note, extra_note] if str(x).strip()]
    return "；".join(parts)


def _build_bucket_action_usage_note(bucket_usage: dict[str, Any] | None) -> str:
    raw = bucket_usage if isinstance(bucket_usage, dict) else {}
    configured_bucket_count = int(raw.get("configured_bucket_count") or 0)
    distinct_bucket_count = int(raw.get("distinct_bucket_count") or 0)
    if configured_bucket_count <= 0 or distinct_bucket_count <= 0:
        return ""
    try:
        edge_bucket_rate = float(raw.get("edge_bucket_rate") or 0.0)
    except (TypeError, ValueError, OverflowError):
        edge_bucket_rate = 0.0
    try:
        avg_target_position_ratio = float(raw.get("avg_target_position_ratio") or 0.0)
    except (TypeError, ValueError, OverflowError):
        avg_target_position_ratio = 0.0
    counts = raw.get("bucket_action_counts") if isinstance(raw.get("bucket_action_counts"), dict) else {}
    dominant_bucket = None
    if isinstance(counts, dict):
        ordered = sorted(
            [(str(k), int(v or 0)) for k, v in counts.items() if str(k).strip() and int(v or 0) > 0],
            key=lambda kv: (-int(kv[1]), str(kv[0])),
        )
        dominant_bucket = ordered[0][0] if ordered else None
    status_text = "疑似桶位已贴边" if bool(raw.get("bucket_saturation_suspected")) else "暂未见明显桶位贴边"
    dominant_text = f"主用={dominant_bucket}" if dominant_bucket else "主用桶未识别"
    return (
        f"动作桶={configured_bucket_count}档｜边缘桶占比={edge_bucket_rate * 100.0:.1f}%｜"
        f"已用档位={distinct_bucket_count}｜平均目标仓位={avg_target_position_ratio * 100.0:.1f}%｜"
        f"{dominant_text}｜{status_text}"
    )


def _build_action_space_note(action_space_summary: dict[str, Any] | None) -> str:
    raw = action_space_summary if isinstance(action_space_summary, dict) else {}
    summary_line = str(raw.get("summary_line") or "").strip()
    if summary_line:
        return summary_line
    family = str(raw.get("family") or "").strip()
    version = str(raw.get("version") or "").strip()
    projection_mode = str(raw.get("projection_mode") or "").strip()
    if family and version and projection_mode:
        return f"动作空间={family}({version})｜投影={projection_mode}"
    return ""


def _build_risk_response_note(risk_response: dict[str, Any] | None) -> str:
    raw = risk_response if isinstance(risk_response, dict) else {}
    by_signal = raw.get("by_signal") if isinstance(raw.get("by_signal"), dict) else {}
    rows: list[str] = []
    for signal, label in (("stop_loss", "止损"), ("take_profit", "止盈")):
        node = by_signal.get(signal) if isinstance(by_signal.get(signal), dict) else {}
        seen = int(node.get("seen_count_total") or 0)
        if seen <= 0:
            continue
        de_risk_rate = _try_float(node.get("de_risk_rate"))
        adding_risk_rate = _try_float(node.get("adding_risk_rate"))
        avg_de_risk_ratio = _try_float(node.get("avg_de_risk_ratio"))
        bits = [f"{label}响应={seen}次"]
        if de_risk_rate is not None:
            bits.append(f"主动降仓={float(de_risk_rate) * 100.0:.1f}%")
        if adding_risk_rate is not None:
            bits.append(f"逆势加仓={float(adding_risk_rate) * 100.0:.1f}%")
        if avg_de_risk_ratio is not None:
            bits.append(f"平均降仓={float(avg_de_risk_ratio) * 100.0:.1f}%")
        rows.append("｜".join(bits))
    return "；".join(rows)


def _build_buy_execution_note(buy_execution: dict[str, Any] | None) -> str:
    raw = buy_execution if isinstance(buy_execution, dict) else {}
    request_count = _try_float(raw.get("buy_request_count_mean"))
    trade_count = _try_float(raw.get("buy_trade_count_mean"))
    partial_fill_count = _try_float(raw.get("buy_partial_fill_count_mean"))
    fill_ratio = _try_float(raw.get("buy_fill_ratio_total_mean"))
    reallocation_fill_count = _try_float(raw.get("buy_reallocation_fill_count_mean"))
    reallocated_value_total = _try_float(raw.get("buy_reallocated_value_total_mean"))
    if (request_count or 0.0) <= 0.0:
        return ""
    bits: list[str] = []
    if fill_ratio is not None:
        bits.append(f"买入满足率={float(fill_ratio) * 100.0:.1f}%")
    if trade_count is not None and request_count is not None and request_count > 0.0:
        bits.append(f"成交请求={float(trade_count):.1f}/{float(request_count):.1f}")
    if partial_fill_count is not None and partial_fill_count > 0.0:
        bits.append(f"部分成交均值={float(partial_fill_count):.1f}")
    if (reallocation_fill_count or 0.0) > 0.0 and (reallocated_value_total or 0.0) > 0.0:
        bits.append(f"二次回填={float(reallocation_fill_count):.1f}次")
        bits.append(f"回填金额={float(reallocated_value_total):.1f}")
    return "｜".join(bits)


def _build_cash_reserve_note(cash_reserve: dict[str, Any] | None) -> str:
    raw = cash_reserve if isinstance(cash_reserve, dict) else {}
    cash_reserve_ratio = _try_float(raw.get("cash_reserve_ratio_mean"))
    reserved_cash_target = _try_float(raw.get("reserved_cash_target_mean"))
    deployable_cash_target_hint = _try_float(raw.get("deployable_cash_target_hint_mean"))
    pressured_step_count = _try_float(raw.get("cash_reserve_pressured_step_count_mean"))
    if (cash_reserve_ratio or 0.0) <= 0.0 and (pressured_step_count or 0.0) <= 0.0:
        return ""
    bits: list[str] = []
    if cash_reserve_ratio is not None:
        bits.append(f"现金保留提示={float(cash_reserve_ratio) * 100.0:.1f}%")
    if reserved_cash_target is not None:
        bits.append(f"目标留现={float(reserved_cash_target):.1f}")
    if deployable_cash_target_hint is not None:
        bits.append(f"可动用提示={float(deployable_cash_target_hint):.1f}")
    if pressured_step_count is not None and pressured_step_count > 0.0:
        bits.append(f"留现压力步数={float(pressured_step_count):.1f}")
    return "｜".join(bits)


def _build_sell_execution_note(sell_execution: dict[str, Any] | None) -> str:
    raw = sell_execution if isinstance(sell_execution, dict) else {}
    trade_count = _try_float(raw.get("sell_trade_count_mean"))
    stop_loss_count = _try_float(raw.get("sell_stop_loss_count_mean"))
    take_profit_count = _try_float(raw.get("sell_take_profit_count_mean"))
    rebalance_count = _try_float(raw.get("sell_rebalance_count_mean"))
    realized_pnl = _try_float(raw.get("sell_realized_pnl_ratio_mean"))
    if (trade_count or 0.0) <= 0.0:
        return ""
    bits: list[str] = [f"卖出执行={float(trade_count):.1f}笔"]
    signal_bits: list[str] = []
    if (stop_loss_count or 0.0) > 0.0:
        signal_bits.append(f"止损={float(stop_loss_count):.1f}")
    if (take_profit_count or 0.0) > 0.0:
        signal_bits.append(f"止盈={float(take_profit_count):.1f}")
    if (rebalance_count or 0.0) > 0.0:
        signal_bits.append(f"调仓={float(rebalance_count):.1f}")
    if signal_bits:
        bits.append("信号=" + "/".join(signal_bits))
    if realized_pnl is not None:
        bits.append(f"平均已实现盈亏={float(realized_pnl) * 100.0:.1f}%")
    return "｜".join(bits)


def _build_overall_observation_note(summary_by_trader: dict[str, Any]) -> str:
    observations: list[str] = []
    for node in (summary_by_trader or {}).values():
        if not isinstance(node, dict):
            continue
        latest = node.get("latest") if isinstance(node.get("latest"), dict) else {}
        summary = str(latest.get("observation_summary") or "").strip()
        if summary:
            observations.append(summary)
    if not observations:
        return ""
    unique_values = sorted(set(observations))
    if len(unique_values) == 1:
        return unique_values[0]
    return f"当前 shadow 验收输入配方出现 {len(unique_values)} 套，请不要把不同 observation 结果混读"



def _cross_seed_check_status(compare: dict[str, Any]) -> str:
    if not isinstance(compare, dict):
        return "insufficient_history"
    if str(compare.get("status") or "") != "ok":
        return "insufficient_history"
    if int(compare.get("action_changed_count") or 0) > 0:
        return "changed_actions"
    return "unchanged_actions"



def _build_trader_business_readout(stage: str, claim_boundary: str) -> dict[str, Any]:
    if stage == "no_ready_shadow_run":
        return {
            "facts_only": True,
            "headline": "尚无可用 shadow 验收",
            "claim_boundary": "当前最多只能作为研究观察，不能宣称 RL 已具备可卖出交易能力",
            "next_focus": "先补 formal ready run 与最小 shadow 证据",
        }
    if stage == "insufficient_training_evidence":
        return {
            "facts_only": True,
            "headline": "训练证据不足，暂不能做最小 shadow 验收",
            "claim_boundary": "当前最多只能作为研究观察，不能宣称 RL 已学会目标仓位或卖出",
            "next_focus": "先补足 episodes、symbol 覆盖与非塌缩动作分布",
        }
    if stage == "shadow_target_position_only":
        return {
            "facts_only": True,
            "headline": "最小目标仓位闭环已跑通，但卖出证据仍不足",
            "claim_boundary": "当前最多只能宣称已读出目标仓位意图，不能宣称已具备成熟卖出或止盈止损能力",
            "next_focus": "继续补 shadow sell 分布与 eval 卖出执行证据",
        }
    if stage == "shadow_sell_path_observed":
        return {
            "facts_only": True,
            "headline": "已观察到卖出路径，但仍未到成熟交易员验收",
            "claim_boundary": "当前最多只能宣称已出现 shadow+eval 卖出路径，不能等价夸大为成熟交易员验收通过",
            "next_focus": "继续做 baseline/offline_eval 验收，确认扣费后净收益与换手解释性",
        }
    return {
        "facts_only": True,
        "headline": str(stage or "unknown"),
        "claim_boundary": str(claim_boundary or "unknown"),
        "next_focus": "继续补充业务证据后再更新验收口径",
    }



def _build_overall_business_readout(*, traders_total: int, ready_count: int, sell_path_count: int) -> dict[str, Any]:
    if traders_total <= 0:
        return {
            "facts_only": True,
            "headline": "报告中暂无 trader 验收数据",
            "claim_boundary": "当前最多只能作为研究观察，不能宣称学习层已接通",
            "next_focus": "先补 shadow 报告输入与 formal ready run",
        }
    if ready_count <= 0:
        return {
            "facts_only": True,
            "headline": "尚无 trader 达到最小 shadow 验收",
            "claim_boundary": "当前团队层最多只能作为研究观察，不能宣称 RL 学习层已具备可交易价值",
            "next_focus": "先补 formal ready run、episodes 与 symbol 覆盖证据",
        }
    if sell_path_count <= 0:
        return {
            "facts_only": True,
            "headline": "已有最小 shadow 闭环，但卖出路径证据整体仍不足",
            "claim_boundary": "当前团队层最多只能宣称目标仓位意图已可验证，不能宣称已具备成熟卖出能力",
            "next_focus": "优先补 shadow sell 分布与 eval 卖出执行证据",
        }
    if sell_path_count < traders_total:
        return {
            "facts_only": True,
            "headline": "部分 trader 已观察到卖出路径，团队验收仍未完成",
            "claim_boundary": "当前只能按 trader 分开宣称能力，不能把少数 trader 的卖出证据外推到全队",
            "next_focus": "先补齐卖出证据缺口的 trader，再做 baseline 业务验收",
        }
    return {
        "facts_only": True,
        "headline": "报告内 trader 均已观察到卖出路径",
        "claim_boundary": "当前也仍只是卖出路径证据，不等于成熟交易员已业务验收通过",
        "next_focus": "继续做 baseline/offline_eval 与成本后收益验收",
    }



def _business_acceptance_summary_for_trader(node: dict[str, Any]) -> dict[str, Any]:
    latest = node.get("latest") if isinstance(node.get("latest"), dict) else {}
    cross_seed = node.get("stability_vs_previous_distinct_seed") if isinstance(node.get("stability_vs_previous_distinct_seed"), dict) else {}
    reasons: list[str] = []
    if not latest:
        stage = "no_ready_shadow_run"
        claim_boundary = "research_observation_only"
        return {
            "facts_only": True,
            "stage": str(stage),
            "claim_boundary": str(claim_boundary),
            "training_evidence_sufficient_for_shadow_verify": False,
            "shadow_sell_distribution_observed": False,
            "eval_sell_execution_observed": False,
            "cross_seed_check_status": _cross_seed_check_status(cross_seed),
            "reasons": ["no_ready_shadow_run"],
            "business_readout": _build_trader_business_readout(stage, claim_boundary),
        }

    eval_profile = latest.get("eval_action_profile") if isinstance(latest.get("eval_action_profile"), dict) else {}
    action_mix = latest.get("action_mix") if isinstance(latest.get("action_mix"), dict) else {}
    action_space_summary = (
        eval_profile.get("action_space_summary")
        if isinstance(eval_profile.get("action_space_summary"), dict)
        else {}
    )
    bucket_usage = eval_profile.get("bucket_action_usage") if isinstance(eval_profile.get("bucket_action_usage"), dict) else {}
    risk_response = (
        eval_profile.get("risk_response_diagnostics")
        if isinstance(eval_profile.get("risk_response_diagnostics"), dict)
        else {}
    )
    buy_execution = (
        eval_profile.get("buy_execution_diagnostics")
        if isinstance(eval_profile.get("buy_execution_diagnostics"), dict)
        else {}
    )
    cash_reserve = (
        eval_profile.get("cash_reserve_diagnostics")
        if isinstance(eval_profile.get("cash_reserve_diagnostics"), dict)
        else {}
    )
    sell_execution = (
        eval_profile.get("sell_execution_diagnostics")
        if isinstance(eval_profile.get("sell_execution_diagnostics"), dict)
        else {}
    )
    episodes_total = int(eval_profile.get("episodes_total") or 0)
    symbol_count = int(latest.get("symbol_count") or 0)
    hold_collapse = bool(eval_profile.get("hold_collapse_suspected")) or bool(eval_profile.get("action_collapse_suspected"))
    shadow_sell_distribution_observed = int(action_mix.get("sell") or 0) > 0
    eval_sell_execution_observed = float(_try_float(eval_profile.get("sell_rate")) or 0.0) > 0.0
    shadow_snapshot_sell_missing_only = bool(eval_sell_execution_observed and not shadow_sell_distribution_observed)
    training_ready = episodes_total >= 6 and symbol_count > 0 and not hold_collapse

    if episodes_total < 6:
        reasons.append("eval_episodes_insufficient")
    if symbol_count <= 0:
        reasons.append("shadow_symbol_count_zero")
    if hold_collapse:
        reasons.append("action_collapse_suspected")
    if not shadow_sell_distribution_observed:
        reasons.append("shadow_sell_distribution_missing")
    if not eval_sell_execution_observed:
        reasons.append("eval_sell_execution_missing")

    if not training_ready:
        stage = "insufficient_training_evidence"
        claim_boundary = "research_observation_only"
    elif shadow_sell_distribution_observed and eval_sell_execution_observed:
        stage = "shadow_sell_path_observed"
        claim_boundary = "shadow_sell_path_observed_not_full_trader_acceptance"
    else:
        stage = "shadow_target_position_only"
        claim_boundary = "minimum_shadow_closed_loop_only"

    business_readout = _build_trader_business_readout(stage, claim_boundary)
    if stage == "shadow_target_position_only" and shadow_snapshot_sell_missing_only:
        business_readout = dict(business_readout)
        business_readout["note"] = (
            "当前 learning_fields_shadow 只记录 latest snapshot，且由 env.reset() 后的空仓视角生成；"
            "shadow 未出现 sell，不等于训练期完全不会卖。"
        )
    observation_summary = str(latest.get("observation_summary") or "").strip()
    if observation_summary:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), observation_summary)
    action_space_note = _build_action_space_note(action_space_summary if isinstance(action_space_summary, dict) else {})
    if action_space_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), action_space_note)
    bucket_note = _build_bucket_action_usage_note(bucket_usage if isinstance(bucket_usage, dict) else {})
    if bucket_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), bucket_note)
    risk_response_note = _build_risk_response_note(risk_response if isinstance(risk_response, dict) else {})
    if risk_response_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), risk_response_note)
    buy_execution_note = _build_buy_execution_note(buy_execution if isinstance(buy_execution, dict) else {})
    if buy_execution_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), buy_execution_note)
    cash_reserve_note = _build_cash_reserve_note(cash_reserve if isinstance(cash_reserve, dict) else {})
    if cash_reserve_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), cash_reserve_note)
    sell_execution_note = _build_sell_execution_note(sell_execution if isinstance(sell_execution, dict) else {})
    if sell_execution_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), sell_execution_note)

    risk_by_signal = risk_response.get("by_signal") if isinstance(risk_response.get("by_signal"), dict) else {}
    stop_loss_response = risk_by_signal.get("stop_loss") if isinstance(risk_by_signal.get("stop_loss"), dict) else {}
    take_profit_response = risk_by_signal.get("take_profit") if isinstance(risk_by_signal.get("take_profit"), dict) else {}

    return {
        "facts_only": True,
        "stage": str(stage),
        "claim_boundary": str(claim_boundary),
        "training_evidence_sufficient_for_shadow_verify": bool(training_ready),
        "shadow_sell_distribution_observed": bool(shadow_sell_distribution_observed),
        "eval_sell_execution_observed": bool(eval_sell_execution_observed),
        "shadow_snapshot_sell_missing_only": bool(shadow_snapshot_sell_missing_only),
        "action_space_found": bool(action_space_note),
        "action_space_summary_line": action_space_note or None,
        "bucket_action_usage_found": bool(int(bucket_usage.get("configured_bucket_count") or 0) > 0) if isinstance(bucket_usage, dict) else False,
        "bucket_saturation_suspected": bool(bucket_usage.get("bucket_saturation_suspected")) if isinstance(bucket_usage, dict) else False,
        "bucket_configured_count": int(bucket_usage.get("configured_bucket_count") or 0) if isinstance(bucket_usage, dict) else 0,
        "bucket_distinct_bucket_count": int(bucket_usage.get("distinct_bucket_count") or 0) if isinstance(bucket_usage, dict) else 0,
        "bucket_edge_rate": _try_float(bucket_usage.get("edge_bucket_rate")) if isinstance(bucket_usage, dict) else None,
        "bucket_action_usage_note": bucket_note or None,
        "risk_response_observed": bool(risk_response_note),
        "risk_response_summary_line": risk_response_note or None,
        "buy_execution_observed": bool(buy_execution_note),
        "buy_execution_summary_line": buy_execution_note or None,
        "buy_reallocation_observed": bool((_try_float(buy_execution.get("buy_reallocation_fill_count_mean")) or 0.0) > 0.0),
        "buy_fill_ratio_total_mean": _try_float(buy_execution.get("buy_fill_ratio_total_mean")) if isinstance(buy_execution, dict) else None,
        "buy_reallocation_fill_count_mean": _try_float(buy_execution.get("buy_reallocation_fill_count_mean")) if isinstance(buy_execution, dict) else None,
        "buy_reallocated_value_total_mean": _try_float(buy_execution.get("buy_reallocated_value_total_mean")) if isinstance(buy_execution, dict) else None,
        "cash_reserve_observed": bool(cash_reserve_note),
        "cash_reserve_summary_line": cash_reserve_note or None,
        "cash_reserve_ratio_mean": _try_float(cash_reserve.get("cash_reserve_ratio_mean")) if isinstance(cash_reserve, dict) else None,
        "reserved_cash_target_mean": _try_float(cash_reserve.get("reserved_cash_target_mean")) if isinstance(cash_reserve, dict) else None,
        "deployable_cash_target_hint_mean": _try_float(cash_reserve.get("deployable_cash_target_hint_mean")) if isinstance(cash_reserve, dict) else None,
        "sell_execution_observed": bool(sell_execution_note),
        "sell_execution_summary_line": sell_execution_note or None,
        "stop_loss_seen_count": int(stop_loss_response.get("seen_count_total") or 0) if isinstance(stop_loss_response, dict) else 0,
        "stop_loss_de_risk_rate": _try_float(stop_loss_response.get("de_risk_rate")) if isinstance(stop_loss_response, dict) else None,
        "stop_loss_adding_risk_rate": _try_float(stop_loss_response.get("adding_risk_rate")) if isinstance(stop_loss_response, dict) else None,
        "take_profit_seen_count": int(take_profit_response.get("seen_count_total") or 0) if isinstance(take_profit_response, dict) else 0,
        "take_profit_de_risk_rate": _try_float(take_profit_response.get("de_risk_rate")) if isinstance(take_profit_response, dict) else None,
        "take_profit_adding_risk_rate": _try_float(take_profit_response.get("adding_risk_rate")) if isinstance(take_profit_response, dict) else None,
        "cross_seed_check_status": _cross_seed_check_status(cross_seed),
        "reasons": list(reasons),
        "business_readout": business_readout,
    }



def _business_acceptance_summary_report(summary_by_trader: dict[str, Any]) -> dict[str, Any]:
    by_trader: dict[str, Any] = {}
    traders_total = 0
    ready_count = 0
    sell_path_count = 0
    bucket_saturation_count = 0
    risk_response_count = 0
    buy_reallocation_count = 0
    cash_reserve_count = 0
    traders_with_bucket_saturation_suspected: list[str] = []
    traders_with_risk_response_observed: list[str] = []
    traders_with_buy_reallocation_observed: list[str] = []
    traders_with_cash_reserve_observed: list[str] = []
    traders_with_stop_loss_adding_risk: list[str] = []
    traders_missing_sell_side_evidence: list[str] = []
    traders_with_training_evidence_gap: list[str] = []
    traders_with_eval_sell_but_shadow_snapshot_missing: list[str] = []
    for trader_type, node in (summary_by_trader or {}).items():
        tt = str(trader_type)
        item = _business_acceptance_summary_for_trader(node if isinstance(node, dict) else {})
        by_trader[tt] = item
        traders_total += 1
        if bool(item.get("training_evidence_sufficient_for_shadow_verify")):
            ready_count += 1
        else:
            traders_with_training_evidence_gap.append(tt)
        if str(item.get("stage") or "") == "shadow_sell_path_observed":
            sell_path_count += 1
        else:
            traders_missing_sell_side_evidence.append(tt)
            if bool(item.get("shadow_snapshot_sell_missing_only")):
                traders_with_eval_sell_but_shadow_snapshot_missing.append(tt)
        if bool(item.get("bucket_saturation_suspected")):
            bucket_saturation_count += 1
            traders_with_bucket_saturation_suspected.append(tt)
        if bool(item.get("risk_response_observed")):
            risk_response_count += 1
            traders_with_risk_response_observed.append(tt)
        if bool(item.get("buy_reallocation_observed")):
            buy_reallocation_count += 1
            traders_with_buy_reallocation_observed.append(tt)
        if bool(item.get("cash_reserve_observed")):
            cash_reserve_count += 1
            traders_with_cash_reserve_observed.append(tt)
        if float(_try_float(item.get("stop_loss_adding_risk_rate")) or 0.0) > 0.0:
            traders_with_stop_loss_adding_risk.append(tt)

    out = {
        "facts_only": True,
        "traders_total": int(traders_total),
        "traders_ready_for_min_shadow_verify": int(ready_count),
        "traders_with_shadow_sell_path_observed": int(sell_path_count),
        "traders_with_risk_response_observed": list(traders_with_risk_response_observed),
        "traders_with_risk_response_observed_count": int(risk_response_count),
        "traders_with_buy_reallocation_observed": list(traders_with_buy_reallocation_observed),
        "traders_with_buy_reallocation_observed_count": int(buy_reallocation_count),
        "traders_with_cash_reserve_observed": list(traders_with_cash_reserve_observed),
        "traders_with_cash_reserve_observed_count": int(cash_reserve_count),
        "traders_with_stop_loss_adding_risk": list(traders_with_stop_loss_adding_risk),
        "traders_with_stop_loss_adding_risk_count": int(len(traders_with_stop_loss_adding_risk)),
        "traders_with_bucket_saturation_suspected": list(traders_with_bucket_saturation_suspected),
        "traders_with_bucket_saturation_suspected_count": int(bucket_saturation_count),
        "traders_missing_sell_side_evidence": list(traders_missing_sell_side_evidence),
        "traders_with_eval_sell_but_shadow_snapshot_missing": list(traders_with_eval_sell_but_shadow_snapshot_missing),
        "traders_with_eval_sell_but_shadow_snapshot_missing_count": int(len(traders_with_eval_sell_but_shadow_snapshot_missing)),
        "traders_with_training_evidence_gap": list(traders_with_training_evidence_gap),
        "by_trader": by_trader,
        "business_readout": _build_overall_business_readout(
            traders_total=int(traders_total),
            ready_count=int(ready_count),
            sell_path_count=int(sell_path_count),
        ),
    }
    observation_note = _build_overall_observation_note(summary_by_trader)
    if observation_note:
        business_readout = out.get("business_readout") if isinstance(out.get("business_readout"), dict) else {}
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), observation_note)
        out["business_readout"] = business_readout
    if traders_with_eval_sell_but_shadow_snapshot_missing:
        readout = out.get("business_readout") if isinstance(out.get("business_readout"), dict) else {}
        if readout:
            readout = dict(readout)
            readout["note"] = _append_note(
                readout.get("note"),
                f"其中 {len(traders_with_eval_sell_but_shadow_snapshot_missing)} 个 trader 已观察到 eval 卖出执行，"
                "但 latest shadow snapshot 仍未出现 sell；这更像 snapshot 口径偏保守，不能直接等价为完全不会卖。"
            )
            out["business_readout"] = readout
    if traders_with_bucket_saturation_suspected:
        readout = out.get("business_readout") if isinstance(out.get("business_readout"), dict) else {}
        if readout:
            readout = dict(readout)
            readout["note"] = _append_note(
                readout.get("note"),
                f"疑似桶位贴边的 trader={','.join(traders_with_bucket_saturation_suspected)}；可优先评估是否进入 D1-V2 更细桶位。",
            )
            out["business_readout"] = readout
    if traders_with_stop_loss_adding_risk:
        readout = out.get("business_readout") if isinstance(out.get("business_readout"), dict) else {}
        if readout:
            readout = dict(readout)
            readout["note"] = _append_note(
                readout.get("note"),
                f"止损压力下仍出现逆势加仓的 trader={','.join(traders_with_stop_loss_adding_risk)}；需优先复核风险响应质量。",
            )
            out["business_readout"] = readout
    return out


def _previous_distinct_as_of(runs: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not runs:
        return None
    latest_as_of = str((runs[0] or {}).get("as_of_date") or "").strip()
    for run in runs[1:]:
        if str((run or {}).get("as_of_date") or "").strip() != latest_as_of:
            return run
    return None


def _previous_distinct_seed(runs: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not runs:
        return None
    latest_seed = (runs[0] or {}).get("seed")
    for run in runs[1:]:
        if (run or {}).get("seed") != latest_seed:
            return run
    return None


def _compare_runs(latest: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any]:
    rows_a = latest.get("rows") if isinstance(latest.get("rows"), dict) else {}
    rows_b = previous.get("rows") if isinstance(previous.get("rows"), dict) else {}
    syms_a = set(rows_a.keys())
    syms_b = set(rows_b.keys())
    overlap = sorted(syms_a & syms_b)
    selection_a = latest.get("selection_signature") if isinstance(latest.get("selection_signature"), dict) else {}
    selection_b = previous.get("selection_signature") if isinstance(previous.get("selection_signature"), dict) else {}
    design_a = latest.get("design_signature") if isinstance(latest.get("design_signature"), dict) else {}
    design_b = previous.get("design_signature") if isinstance(previous.get("design_signature"), dict) else {}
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
    abs_target = []
    abs_urgency = []
    action_changed = 0
    transition_mix = Counter()
    top_target_candidates: list[dict[str, Any]] = []
    top_urgency_candidates: list[dict[str, Any]] = []
    for sym in overlap:
        a = rows_a[sym]
        b = rows_b[sym]
        latest_action = str(a.get("action_name") or "")
        previous_action = str(b.get("action_name") or "")
        delta_target = abs(float(a.get(LOCAL_TARGET_FIELD) or 0.0) - float(b.get(LOCAL_TARGET_FIELD) or 0.0))
        delta_urgency = abs(float(a.get(LOCAL_URGENCY_FIELD) or 0.0) - float(b.get(LOCAL_URGENCY_FIELD) or 0.0))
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
                "previous_target": round(float(b.get(LOCAL_TARGET_FIELD) or 0.0), 6),
                "latest_target": round(float(a.get(LOCAL_TARGET_FIELD) or 0.0), 6),
                "abs_delta_target": round(float(delta_target), 6),
            })
        if delta_urgency > 0.0:
            top_urgency_candidates.append({
                "symbol": str(sym),
                "previous_action_name": previous_action,
                "latest_action_name": latest_action,
                "previous_urgency": round(float(b.get(LOCAL_URGENCY_FIELD) or 0.0), 6),
                "latest_urgency": round(float(a.get(LOCAL_URGENCY_FIELD) or 0.0), 6),
                "abs_delta_urgency": round(float(delta_urgency), 6),
            })
    top_target = sorted(top_target_candidates, key=lambda item: (-float(item.get("abs_delta_target") or 0.0), str(item.get("symbol") or "")))[:TOP_DELTA_SYMBOL_LIMIT]
    top_urgency = sorted(top_urgency_candidates, key=lambda item: (-float(item.get("abs_delta_urgency") or 0.0), str(item.get("symbol") or "")))[:TOP_DELTA_SYMBOL_LIMIT]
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


def _compare_traders(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    rows_a = a.get("rows") if isinstance(a.get("rows"), dict) else {}
    rows_b = b.get("rows") if isinstance(b.get("rows"), dict) else {}
    overlap = sorted(set(rows_a.keys()) & set(rows_b.keys()))
    if not overlap:
        return {
            "status": "no_overlap",
            "left_run_id": a.get("run_id"),
            "right_run_id": b.get("run_id"),
            "overlap_count": 0,
        }
    abs_target = []
    abs_urgency = []
    pair_mix = Counter()
    for sym in overlap:
        ra = rows_a[sym]
        rb = rows_b[sym]
        abs_target.append(abs(float(ra.get(LOCAL_TARGET_FIELD) or 0.0) - float(rb.get(LOCAL_TARGET_FIELD) or 0.0)))
        abs_urgency.append(abs(float(ra.get(LOCAL_URGENCY_FIELD) or 0.0) - float(rb.get(LOCAL_URGENCY_FIELD) or 0.0)))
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


def _blocked_run_summary(manifest_path: Path, manifest: dict[str, Any], run_mode: str) -> dict[str, Any]:
    metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
    quality_gate = metrics.get("quality_gate") if isinstance(metrics.get("quality_gate"), dict) else {}
    evidence_gate = metrics.get("evidence_gate") if isinstance(metrics.get("evidence_gate"), dict) else {}
    evalm = metrics.get("eval") if isinstance(metrics.get("eval"), dict) else {}
    reasons: list[str] = []
    if not bool(quality_gate.get("passed")):
        reasons.append("quality_gate_failed")
        reasons.extend([str(x) for x in (quality_gate.get("reasons") or []) if str(x).strip()])
    if not bool(evidence_gate.get("passed")):
        reasons.extend([str(x) for x in (evidence_gate.get("reasons") or []) if str(x).strip()])
        if not any(str(x).strip() for x in (evidence_gate.get("reasons") or [])):
            reasons.append("evidence_gate_failed")
    return {
        "run_id": str(manifest.get("run_id") or "").strip(),
        "run_mode": run_mode,
        "seed": manifest.get("seed", (manifest.get("metadata") or {}).get("seed") if isinstance(manifest.get("metadata"), dict) else None),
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
) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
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
        metrics = manifest.get('metrics') if isinstance(manifest.get('metrics'), dict) else {}
        quality_gate = metrics.get('quality_gate') if isinstance(metrics.get('quality_gate'), dict) else {}
        evidence_gate = metrics.get('evidence_gate') if isinstance(metrics.get('evidence_gate'), dict) else {}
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
) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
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
        metrics = manifest.get('metrics') if isinstance(manifest.get('metrics'), dict) else {}
        quality_gate = metrics.get('quality_gate') if isinstance(metrics.get('quality_gate'), dict) else {}
        evidence_gate = metrics.get('evidence_gate') if isinstance(metrics.get('evidence_gate'), dict) else {}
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
        selection = manifest.get('selection') if isinstance(manifest.get('selection'), dict) else {}
        meta = manifest.get('metadata') if isinstance(manifest.get('metadata'), dict) else {}
        observation_preflight = meta.get('observation_preflight') if isinstance(meta.get('observation_preflight'), dict) else {}
        runs.append({
            'trader_type': str(trader_type),
            'run_id': str(manifest.get('run_id') or '').strip(),
            'run_mode': run_mode,
            'seed': manifest.get('seed', meta.get('seed') if isinstance(meta, dict) else None),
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
            'observation_cyq_suspend_exempt_symbol_count': int(observation_preflight.get('cyq_suspend_exempt_symbol_count') or 0),
            'observation_cyq_suspend_exempt_symbols_sample': list(observation_preflight.get('cyq_suspend_exempt_symbols_sample') or []),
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
) -> dict[str, Any]:
    summary_by_trader: dict[str, Any] = {}
    latest_runs: list[dict[str, Any]] = []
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
                    'symbol_count': len(r.get('rows') or {}),
                }
                for r in runs
            ],
        }
        node['business_acceptance_summary'] = _business_acceptance_summary_for_trader(node)
        summary_by_trader[str(tt)] = node
        if isinstance(latest, dict):
            latest_runs.append(latest)

    cross_trader: dict[str, Any] = {}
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


def _print_summary(report: dict[str, Any]) -> None:
    sbt = report.get('summary_by_trader') if isinstance(report.get('summary_by_trader'), dict) else {}
    print(f"generated_at={report.get('generated_at_utc')}")
    for tt, node in sbt.items():
        if not isinstance(node, dict):
            continue
        latest = node.get('latest') if isinstance(node.get('latest'), dict) else {}
        stab = node.get('stability_vs_previous') if isinstance(node.get('stability_vs_previous'), dict) else {}
        stab_distinct = node.get('stability_vs_previous_distinct_as_of') if isinstance(node.get('stability_vs_previous_distinct_as_of'), dict) else {}
        stab_seed = node.get('stability_vs_previous_distinct_seed') if isinstance(node.get('stability_vs_previous_distinct_seed'), dict) else {}
        mix = latest.get('action_mix') if isinstance(latest.get('action_mix'), dict) else {}
        mix_s = ",".join(f"{k}:{v}" for k, v in sorted(mix.items())) if mix else '-'
        verify = node.get('business_acceptance_summary') if isinstance(node.get('business_acceptance_summary'), dict) else {}
        print(
            f"trader={tt} ready_runs={node.get('ready_run_count')} blocked_runs={node.get('blocked_run_count')} latest_run={latest.get('run_id') or '-'} "
            f"mode={latest.get('run_mode') or '-'} seed={latest.get('seed')} symbols={latest.get('symbol_count') or '-'} action_mix={mix_s} "
            f"avg_target={latest.get('avg_target')} avg_urgency={latest.get('avg_urgency')} "
            f"stability={stab.get('status')} overlap={stab.get('overlap_count') if isinstance(stab, dict) else '-'} "
            f"cross_window={stab_distinct.get('status')} cross_window_overlap={stab_distinct.get('overlap_count') if isinstance(stab_distinct, dict) else '-'} "
            f"cross_seed={stab_seed.get('status')} cross_seed_overlap={stab_seed.get('overlap_count') if isinstance(stab_seed, dict) else '-'} "
            f"verify_stage={verify.get('stage') or '-'} claim={verify.get('claim_boundary') or '-'}"
        )
    cross = report.get('cross_trader') if isinstance(report.get('cross_trader'), dict) else {}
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
